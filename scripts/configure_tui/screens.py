"""The screens of configure-tui: start, edit and review."""

import os
import re
import shlex

from textual import on
from textual.app import App
from textual.binding import Binding
from textual.containers import (Horizontal, HorizontalGroup, ItemGrid,
                                Vertical, VerticalScroll)
from textual.content import Content
from textual.screen import ModalScreen, Screen
from textual.widgets import (Button, ContentSwitcher, DirectoryTree, Footer,
                             Input, Label, ListItem, ListView, Static,
                             TextArea)
from textual.widgets import Checkbox as TextualCheckbox
from textual.widgets import DataTable as TextualDataTable
from textual.widgets import RadioButton as TextualRadioButton
from textual.widgets import RadioSet as TextualRadioSet
from textual.widgets import Select as TextualSelect

from configure.errors import Error
from configure.settings import default_abi

from .command import configure_command, from_command, has_old_steps, quote
from .config_file import read_build, read_file, write_file
from .options import (CPUS, ENV, FLAG, GROUPS, LIST, OPTIONS, OTHER, PATH, TEXT,
                      Option, from_args, full_path, to_args)
from .rules import (EXTENSIONS, VERSION, VLENS, arch_of, blocked,
                    is_native, is_on, items, problems, split_arch,
                    switch_extension, switch_vlen, usable, vlen_of,
                    with_defaults)

# What the user types for the settings that have no option of their own.
EXTRA = Option("extra", None, TEXT, "Other arguments",
               "Anything else for configure, as in a shell, such as "
               "CC=\"ccache gcc\".")

PAGES = [(title.split()[0].lower(), title,
          options + [EXTRA] if title == "Advanced" else options)
         for title, options in GROUPS]
PAGE_OF = {option.name: page for page, _, options in PAGES
           for option in options}

# What the lists of arch and ABI pairs have at the end of a new item.
TABLES = {"multilib_generator": "--", "extra_multilib_test": ""}

# With these, configure uses the setting of the toolchain to start from, or
# of the system GCC, if there is no option.
INHERITED = ("enable_multilib", "enable_default_pie")

BASES = ("rv64gc", "rv64gcv", "rv64i", "rv64im", "rv64ima", "rv64imc",
         "rv64imac", "rv64imafc", "rv32gc", "rv32gcv", "rv32i", "rv32im",
         "rv32ima", "rv32imc", "rv32imac", "rv32imafc", "rv32e", "rv32emac")
PROFILES = ("rva20u64", "rva22u64", "rva23u64", "rvb23u64")

POINT = ("Point at an option, or move to it with the arrow keys, to see what "
         "it does.")

# For what would use these keys itself, such as to scroll.
MOVE = {key: Binding(key, "screen.move('%s')" % key, show=False)
        for key in ("up", "down", "left", "right")}


class Checkbox(TextualCheckbox):
    """Show the state with the character too, not only with the color."""
    BUTTON_INNER = property(lambda self: "X" if self.value else " ")


class RadioButton(TextualRadioButton):
    BUTTON_INNER = property(lambda self: "●" if self.value else " ")


class RadioSet(TextualRadioSet):
    """The arrow keys leave it at both ends."""
    BINDINGS = [MOVE["left"], MOVE["right"]]

    def on_focus(self):
        """Start at the button that is on, not at the first one."""
        for _ in self.query(RadioButton):
            if self.pressed_button is None or \
                    self.pressed_button.has_class("-selected"):
                break
            super().action_next_button()

    def _leave(self, direction, end):
        buttons = [b for b in self.query(RadioButton) if not b.disabled]
        if not buttons[end].has_class("-selected"):
            return False
        self.screen.action_move(direction)
        return True

    def action_previous_button(self):
        if not self._leave("up", 0):
            super().action_previous_button()

    def action_next_button(self):
        if not self._leave("down", -1):
            super().action_next_button()


class Select(TextualSelect):
    """Enter opens it, the arrow keys do not."""
    BINDINGS = [MOVE["up"], MOVE["down"]]


class DataTable(TextualDataTable):
    """The arrow keys leave it at both ends."""
    BINDINGS = [MOVE["left"], MOVE["right"]]

    def action_cursor_up(self):
        if self.cursor_row <= 0:
            self.screen.action_move("up")
        else:
            super().action_cursor_up()

    def action_cursor_down(self):
        if self.cursor_row >= self.row_count - 1:
            self.screen.action_move("down")
        else:
            super().action_cursor_down()


class TextInput(Input):
    """Left and right leave it at both ends of the text."""

    def action_cursor_left(self, select=False):
        if not select and self.selection.is_empty and \
                self.cursor_position == 0:
            self.screen.action_move("left")
        else:
            super().action_cursor_left(select)

    def action_cursor_right(self, select=False):
        if not select and self.selection.is_empty and self.cursor_at_end:
            self.screen.action_move("right")
        else:
            super().action_cursor_right(select)


class Page(VerticalScroll):
    BINDINGS = list(MOVE.values())

    def stops(self):
        """Return what can have the focus. A closed list has no region."""
        return [w for w in self.query("*") if w.focusable and w.region]


def mark(is_error):
    return ("✗", "$error") if is_error else ("!", "$warning")


class Dialog(ModalScreen):
    """A title, some widgets, and buttons. OK gives what result() returns."""

    BINDINGS = [("escape", "dismiss(None)", "Cancel")]
    TITLE_TEXT = ""
    OK = "OK"

    def fields(self):
        return ()

    def result(self):
        return True

    def compose(self):
        with Vertical(classes="dialog"):
            yield Label(self.TITLE_TEXT, classes="title")
            yield from self.fields()
            yield Static("", id="error", markup=False)
            with HorizontalGroup(classes="buttons"):
                yield Button("Cancel", id="cancel")
                yield Button(self.OK, id="ok", variant="primary")

    @on(Input.Submitted)
    @on(Button.Pressed, "#ok")
    def accept(self):
        try:
            self.dismiss(self.result())
        except Error as error:
            self.query_one("#error", Static).update(str(error))

    @on(Button.Pressed, "#cancel")
    def cancel(self):
        self.dismiss(None)


class Ask(Dialog):
    def __init__(self, question, ok):
        self.TITLE_TEXT, self.OK = question, ok
        super().__init__()


class Paste(Dialog):
    TITLE_TEXT = "Paste a configure command"
    OK = "Use it"

    def fields(self):
        yield TextArea(id="text")

    def result(self):
        return from_command(self.query_one(TextArea).text, os.getcwd())


class SaveAs(Dialog):
    TITLE_TEXT = "Save the settings as"
    OK = "Save"

    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.known = None

    def fields(self):
        number, name = 1, "toolchain.json5"
        while os.path.exists(name):
            number += 1
            name = "toolchain-%d.json5" % number
        yield Input(name, id="file")

    def result(self):
        name = self.query_one("#file", Input).value.strip()
        path = full_path(name, os.getcwd())
        if not name:
            raise Error("Type a name")
        if os.path.exists(path) and self.known != path:
            self.known = path
            self.query_one("#ok", Button).label = "Write over it"
            raise Error("This file exists. Its comments would be lost.")
        write_file(path, self.settings, overwrite=self.known == path)
        return path

    @on(Input.Changed)
    def changed(self):
        self.known = None
        self.query_one("#ok", Button).label = self.OK


class Directories(DirectoryTree):
    def filter_paths(self, paths):
        return [path for path in paths if path.is_dir()
                and not path.name.startswith(".")]


class Browse(Dialog):
    TITLE_TEXT = "Choose a directory"
    OK = "Use it"

    def __init__(self, path):
        super().__init__()
        path = full_path(path, os.getcwd())
        while not os.path.isdir(path):
            path = os.path.dirname(path)
        self.path = path

    def fields(self):
        yield Input(self.path, id="path")
        yield Button("Up", id="up", compact=True)
        yield Directories(self.path)

    @on(DirectoryTree.DirectorySelected)
    def selected(self, event):
        self.query_one("#path", Input).value = str(event.path)

    @on(Button.Pressed, "#up")
    def up(self):
        tree = self.query_one(Directories)
        tree.path = os.path.dirname(str(tree.path))
        self.query_one("#path", Input).value = str(tree.path)

    def result(self):
        return self.query_one("#path", Input).value.strip()


def split_item(item):
    """Return the arch, the ABI and the rest of an item in a multilib list."""
    if item.startswith("--"):
        return item, "", ""
    arch, _, rest = item.partition("-")
    abi = re.match("[^-:]*", rest).group()
    return arch, abi, rest[len(abi):]


class EditMultilib(Dialog):
    """An arch and an ABI. What an item has after these stays."""

    TITLE_TEXT = "Arch and ABI"

    def __init__(self, item, rest):
        super().__init__()
        self.arch, self.abi, self.rest = \
            split_item(item) if item else ("", "", rest)

    def fields(self):
        yield Input(self.arch, id="arch", placeholder="Such as rv32imac_zba")
        names = [name for name, _ in OPTIONS["abi"].choices if name]
        if self.abi and self.abi not in names:
            names.append(self.abi)
        yield Select([("ABI from the arch", "")] + [(n, n) for n in names],
                     value=self.abi, allow_blank=False, id="abi")

    def result(self):
        arch = self.query_one("#arch", Input).value.strip()
        if arch.startswith("--") and arch == self.arch:
            return arch
        if not re.match("rv(32|64|[abi][0-9])[a-z0-9_]*$", arch):
            raise Error("This is not an arch string: " + (arch or "(empty)"))
        abi = self.query_one("#abi", Select).value or default_abi(arch)
        return "%s-%s%s" % (arch, abi, self.rest)


class Row(HorizontalGroup):
    """One option: its label, and what changes it."""

    def __init__(self, option):
        self.option = option
        if option.kind == FLAG:
            kind = "flag"
        elif option.name in TABLES:
            kind = "table"
        elif option.choices:
            kind = "many" if option.kind == LIST else "choice"
        else:
            kind = "text"
        super().__init__(id="row-" + option.name.replace(".", "-"),
                         classes="row " + kind)

    def compose(self):
        option, value = self.option, self.app.shown(self.option)
        if self.has_class("flag"):
            yield Checkbox(option.label, value == "yes", compact=True)
            yield Label("", classes="reason")
            return
        yield Label(option.label, classes="label")
        if self.has_class("table"):
            with Vertical():
                yield DataTable(cursor_type="row")
                with HorizontalGroup(classes="buttons"):
                    yield Button("Add", id="add", compact=True)
                    yield Button("Change", id="change", compact=True)
                    yield Button("Remove", id="remove", compact=True)
        elif self.has_class("many"):
            names = [name for name, _ in option.choices]
            chosen = items(self.app.settings, option.name)
            with ItemGrid(min_column_width=13, classes="grid"):
                for name in names + [n for n in chosen if n not in names]:
                    yield Checkbox(name, name in chosen, name=name,
                                   compact=True)
        elif option.other_values or len(option.choices) > 8:
            choices = [(text, key) for key, text in option.choices]
            if value not in dict(option.choices):
                choices.append((value, value))
            yield Select(choices, value=value, allow_blank=False,
                         compact=True)
        elif option.choices:
            with RadioSet(compact=True):
                for key, text in option.choices:
                    yield RadioButton(
                        text, key == value, name=key,
                        disabled=key == "native" and any(
                            name == "target" for _, name, _ in problems(
                                {"target": key})))
        else:
            hint = "(%s)" % option.default if option.default else ""
            yield TextInput(value, compact=True, placeholder=hint)
            if option.kind == PATH:
                yield Button("Browse", id="browse", compact=True)
        yield Label("", classes="reason")

    def on_mount(self):
        for table in self.query(DataTable):
            table.add_columns("Arch", "ABI")

    def update(self, reason):
        """Show the settings, and why this cannot be used, if so."""
        self.disabled = reason is not None
        self.query_one(".reason", Label).update(reason or "")
        value = self.app.shown(self.option)
        with self.prevent(Input.Changed, Select.Changed):
            # Not for all widgets: only these change with other options.
            for box in self.query(Input):
                if box.value != value:
                    box.value = value
                if self.option.name == "arch":
                    box.placeholder = "(%s)" % arch_of(
                        dict(self.app.settings, arch=""))
            for select in self.query(Select):
                select.value = value
        for table in self.query(DataTable):
            row = table.cursor_row
            table.clear()
            for item in items(self.app.settings, self.option.name):
                arch, abi, rest = split_item(item)
                table.add_row(arch, abi + rest if rest.strip("-") else abi)
            table.move_cursor(row=min(row, max(table.row_count - 1, 0)))
            for name in ("#change", "#remove"):
                self.query_one(name).disabled = not table.row_count

    def change(self, value):
        self.app.change(self.option, value)

    @on(Checkbox.Changed)
    def checked(self, event):
        event.stop()
        if self.has_class("flag"):
            self.change("yes" if event.value else "no")
        else:
            self.change(self.option.separator.join(
                box.name for box in self.query(Checkbox) if box.value))

    @on(RadioSet.Changed)
    def picked(self, event):
        event.stop()
        self.change(event.pressed.name)

    @on(Input.Changed)
    @on(Select.Changed)
    def entered(self, event):
        event.stop()
        self.change(event.value)

    @on(Button.Pressed, "#browse")
    def browse(self, event):
        event.stop()

        def done(path):
            if path:
                self.query_one(Input).value = path
        self.app.push_screen(Browse(self.query_one(Input).value), done)

    @on(Button.Pressed, "#add")
    @on(Button.Pressed, "#change")
    @on(DataTable.RowSelected)
    def edit_item(self, event):
        event.stop()
        found = items(self.app.settings, self.option.name)
        row = self.query_one(DataTable).cursor_row
        if isinstance(event, Button.Pressed) and event.button.id == "add":
            row = len(found)

        def done(item):
            if item:
                found[row:row + 1] = [item]
                self.change(self.option.separator.join(found))
        self.app.push_screen(EditMultilib(
            found[row] if row < len(found) else "",
            TABLES[self.option.name]), done)

    @on(Button.Pressed, "#remove")
    def remove_item(self, event):
        event.stop()
        found = items(self.app.settings, self.option.name)
        del found[self.query_one(DataTable).cursor_row]
        self.change(self.option.separator.join(found))

    def on_enter(self):
        self.screen.show_help(self.option)

    def on_descendant_focus(self):
        self.screen.show_help(self.option)


class Problems(Label):
    """What is wrong with an option, below its row."""

    def __init__(self, row):
        super().__init__("", classes="problems")
        self.row, self.found = row, []

    def show(self, found):
        """Show pairs of whether it is an error, and the text."""
        if found == self.found:
            return
        self.found = found
        lines = [Content.assemble(mark(is_error), " ", text)
                 for is_error, text in found]
        self.update(Content("\n").join(lines))
        for widget in (self, self.row):
            widget.set_class(bool(found), "-found")


class ArchParts(Vertical):
    """The base and the extensions of the arch string."""

    def lists(self):
        """Return the values of the two lists."""
        base, names = split_arch(arch_of(self.app.settings))
        return (base if base in BASES + PROFILES else "",
                vlen_of([VERSION.sub("", name) for name in names]))

    def compose(self):
        # A list goes back to its first value when it is mounted.
        base, vlen = self.lists()
        with HorizontalGroup(classes="row"):
            yield Label("Base", classes="label")
            yield Select(
                [("(another one)", "")] + [(name, name) for name in BASES] +
                [(name + " (profile)", name) for name in PROFILES],
                value=base, allow_blank=False, compact=True, id="base")
        for title, names in EXTENSIONS:
            yield Label(title, classes="section")
            if title == "Vector":
                with HorizontalGroup(classes="row"):
                    yield Label("VLEN, at least", classes="label")
                    yield Select([("(no zvl*b)", "")] + [
                        ("%s (%s)" % (name[3:-1], name), name)
                        for name in VLENS], value=vlen, allow_blank=False,
                        compact=True, id="vlen")
            with ItemGrid(min_column_width=16, classes="grid"):
                for name in names:
                    yield Checkbox(name, name=name, compact=True,
                                   id="ext-" + name)

    def change(self, arch):
        cpu = CPUS.get(self.app.settings.get("cpu"), "")
        if set(arch.split("_")) == set(cpu.split("_")):
            arch = ""
        self.app.change(OPTIONS["arch"], arch)

    def update(self):
        _, names = split_arch(arch_of(self.app.settings))
        names = [VERSION.sub("", name) for name in names]
        base, vlen = self.lists()
        with self.prevent(Checkbox.Changed, Select.Changed):
            for box in self.query(Checkbox):
                box.value = box.name in names
            self.query_one("#base", Select).value = base
            self.query_one("#vlen", Select).value = vlen

    @on(Select.Changed, "#vlen")
    def vlen_changed(self, event):
        event.stop()
        if event.value != self.lists()[1]:
            self.change(switch_vlen(arch_of(self.app.settings), event.value))

    def on_descendant_focus(self):
        self.screen.show_help(OPTIONS["arch"])

    @on(Select.Changed, "#base")
    def base_changed(self, event):
        event.stop()
        base, names = split_arch(arch_of(self.app.settings))
        if not event.value or event.value == base:
            return
        # The old ABI may not fit.
        self.app.settings.pop("abi", None)
        self.change("_".join([event.value] + names))

    @on(Checkbox.Changed)
    def extension_changed(self, event):
        event.stop()
        self.change(switch_extension(arch_of(self.app.settings),
                                     event.checkbox.name, event.value))


class Choice(ListItem):
    """One line of the start screen. Without settings, ask for a command."""

    def __init__(self, title, text, settings=None, **kwargs):
        super().__init__(Label(title, classes="name"),
                         Label(text, classes="text", markup=False), **kwargs)
        self.settings = settings


class Start(Screen):
    BINDINGS = [("q", "app.quit", "Quit")]

    def compose(self):
        yield Label("RISC-V GNU toolchain", classes="title")
        yield Label("Start from (up, down and Enter, or click)",
                    classes="hint")
        yield ListView(*self.choices(), id="start")
        yield Footer()

    def choices(self):
        if self.app.old is not None:
            yield Choice("Current settings",
                         quote(to_args(self.app.old)) or "(only defaults)",
                         self.app.old, id="old")
        for path in self.app.presets:
            with open(path, encoding="utf-8") as file:
                title, text = [file.readline().strip("/ \n")
                               for _ in range(2)]
            name = os.path.basename(path)[:-len(".json5")]
            yield Choice(title, text, with_defaults(read_file(path)),
                         id="preset-" + name)
        yield Choice("Paste a command", "./configure --with-...", id="paste")

    @on(ListView.Selected)
    def start_from(self, event):
        def done(settings):
            if settings is not None:
                self.app.edit(settings)
        if event.item.settings is None:
            self.app.push_screen(Paste(), done)
        else:
            done(event.item.settings)


class Edit(Screen):
    BINDINGS = [("f2", "review", "Review"), ("ctrl+s", "app.save", "Save"),
                ("ctrl+y", "copy", "Copy the command"),
                ("escape", "back", "Back"), *MOVE.values()]

    def compose(self):
        with Horizontal(id="body"):
            yield ListView(*(ListItem(Label(title), id="nav-" + page)
                             for page, title, _ in PAGES), id="nav")
            with ContentSwitcher(initial=PAGES[0][0], id="pages"):
                for page, title, options in PAGES:
                    with Page(id=page, can_focus=False):
                        yield Label(title, classes="title")
                        for option in options:
                            row = Row(option)
                            yield row
                            yield Problems(row)
                        if page == "isa":
                            yield ArchParts()
            with VerticalScroll(id="help", can_focus=False):
                yield Static(POINT)
        with HorizontalGroup(id="bottom"):
            with VerticalScroll(id="command", can_focus=False):
                yield Static(markup=False)
            yield Button("Copy", id="copy")
            yield Button("Save", id="save")
            yield Button("Review", id="review", variant="primary")
        yield Footer()

    helped = None

    def on_mount(self):
        self.update()

    def show_help(self, option):
        name = option.option or ""
        if option.name == "target":
            name = "--enable-" + self.app.shown(option)
        # Each update is a new layout, which makes the arrow keys slow.
        if self.helped != name + option.label:
            self.helped = name + option.label
            self.query_one("#help Static", Static).update(Content.assemble(
                (option.label, "bold"), "  ", (name, "$accent"), "\n",
                option.help))

    def update(self):
        reasons = blocked(self.app.settings)
        for row in self.query(Row):
            row.update(reasons.get(row.option.name))
        self.query_one(ArchParts).update()
        marks = {}
        for name in OPTIONS.keys() | {EXTRA.name}:
            if self.app.settings.get(name) != self.app.first.get(name):
                marks[PAGE_OF[name]] = ("●", "$success")
        # Errors come first, and must stay.
        found = {}
        for is_error, name, text in reversed(self.app.problems()):
            marks[PAGE_OF[name]] = mark(is_error)
            # A row that is turned off shows the reason itself.
            if name not in reasons:
                found.setdefault(name, []).insert(0, (is_error, text))
        for label in self.query(Problems):
            label.show(found.get(label.row.option.name, []))
        for page, title, _ in PAGES:
            self.query_one("#nav-%s Label" % page, Label).update(
                Content.assemble(title, " ", marks.get(page, "")))
        self.query_one("#command Static", Static).update(
            "$ " + self.app.command())

    def action_move(self, direction):
        """Move the focus to the nearest widget in this direction."""
        now, nav = self.focused, self.query_one("#nav")
        page = self.query_one("#" + self.query_one("#pages").current)
        options = page.stops()
        buttons = list(self.query("#bottom Button"))
        if now is None or now is nav:
            found = options[:1] if direction == "right" else [nav]
        else:
            x, y = now.region.offset
            sign = 1 if direction in ("down", "right") else -1
            near = []
            for widget in buttons if now in buttons else options:
                dx, dy = widget.region.x - x, widget.region.y - y
                if direction in ("up", "down"):
                    if dy * sign > 0:
                        near.append((abs(dy), abs(dx), widget))
                elif dy == 0 and dx * sign > 0:
                    near.append((abs(dx), 0, widget))
            found = [w for _, _, w in sorted(near, key=lambda n: n[:2])]
            if not found and direction == "left":
                found = [nav]
            elif not found and direction == "down" and now not in buttons:
                found = buttons
            elif not found and direction == "up" and now in buttons:
                found = options[-1:]
        if found:
            found[0].focus()

    @on(ListView.Selected)
    def enter_page(self):
        self.action_move("right")

    @on(ListView.Highlighted)
    def go(self, event):
        self.query_one("#pages").current = event.item.id[len("nav-"):]
        self.helped = None
        self.query_one("#help Static", Static).update(POINT)

    @on(Button.Pressed, "#copy")
    def action_copy(self):
        self.app.copy_to_clipboard(self.app.command())
        self.notify("Copied")

    @on(Button.Pressed, "#save")
    def save(self):
        self.app.action_save()

    @on(Button.Pressed, "#review")
    def action_review(self):
        self.app.push_screen(Review())

    def action_back(self):
        def done(leave):
            if leave:
                self.app.pop_screen()
        if self.app.settings == self.app.first:
            done(True)
        else:
            self.app.push_screen(Ask("Go back and lose your changes?",
                                     "Lose them"), done)


class Review(Screen):
    BINDINGS = [("escape", "app.pop_screen", "Back"),
                ("ctrl+s", "app.save", "Save"),
                Binding("left", "app.focus_previous", show=False),
                Binding("right", "app.focus_next", show=False)]

    def compose(self):
        settings = self.app.current()
        args = to_args(settings)
        found = self.app.problems()
        with VerticalScroll():
            yield Label("Review", classes="title")
            yield Static(" \\\n    ".join(
                map(shlex.quote, configure_command(self.app.root, settings))),
                         classes="box", markup=False)
            for is_error, name, text in found:
                yield Static(Content.assemble(
                    mark(is_error), " ", dict(
                        (page, title) for page, title, _ in PAGES
                    )[PAGE_OF[name]], ": ", text), classes="problem")
            old = None if self.app.old is None else to_args(self.app.old)
            if old is not None and old != args:
                yield Label("Changes in this build directory",
                            classes="section")
                yield Static(Content("\n").join(
                    [Content.styled("- " + arg, "$error")
                     for arg in old if arg not in args] +
                    [Content.styled("+ " + arg, "$success")
                     for arg in args if arg not in old]), id="changes")
            if has_old_steps(settings):
                yield Static(Content.assemble(
                    mark(False), " make does not build finished steps again. "
                    "They keep the old settings until you clean this "
                    "directory."), classes="problem")
                yield Checkbox("Run make clean first. This keeps what is "
                               "installed.", True, compact=True, id="clean")
        with HorizontalGroup(classes="buttons"):
            has_error = any(is_error for is_error, _, _ in found)
            yield Button("Back", id="back")
            yield Button("Save", id="save")
            yield Button("Only print", id="print")
            yield Button("Configure", id="configure", variant="primary",
                         disabled=has_error)
            yield Button("Configure and make", id="make", variant="success",
                         disabled=has_error)
        yield Footer()

    @on(Button.Pressed)
    def pressed(self, event):
        action = event.button.id
        if action == "back":
            self.app.pop_screen()
        elif action == "save":
            self.app.action_save()
        elif action == "print" and self.app.can_read_extra():
            self.app.exit((False, self.app.command()))
        elif action in ("configure", "make"):
            commands = [self.app.command()]
            if any(box.value for box in self.query("#clean")):
                commands.insert(0, "make clean")
            if action == "make":
                commands.append("make -j%d" % (os.cpu_count() or 1))
            self.app.exit((True, " && ".join(commands)))


class ConfigureApp(App):
    """Returns whether to run a command, and the command."""

    TITLE = "riscv-gnu-toolchain"
    CSS_PATH = "screens.tcss"
    ENABLE_COMMAND_PALETTE = False
    HORIZONTAL_BREAKPOINTS = [(0, "-narrow"), (95, "-normal")]

    def __init__(self, root, settings=None):
        super().__init__()
        self.root = root
        self.given = settings
        self.settings, self.first = {}, {}
        directory = os.path.join(root, "configs")
        self.presets = [os.path.join(directory, name)
                        for name in sorted(os.listdir(directory))
                        if name.endswith(".json5")]
        self.old, self.old_error = None, None
        if os.path.exists("config.mk"):
            try:
                self.old = read_build(".")
            except Error as error:
                self.old_error = str(error)

    def on_mount(self):
        self.push_screen(Start())
        if self.old_error:
            self.notify(self.old_error, severity="warning", markup=False)
        if self.given:
            self.edit(self.given)

    def edit(self, settings):
        """Show these settings on the edit screen."""
        settings = dict(settings)
        extra = settings.pop(OTHER, []) + [
            "%s=%s" % item for item in sorted(settings.pop(ENV, {}).items())]
        if extra:
            settings[EXTRA.name] = quote(extra)
        self.settings, self.first = settings, dict(settings)
        self.push_screen(Edit())

    def shown(self, option):
        """Return the value that the widget of an option has."""
        shows_default = option.kind == FLAG or option.choices
        return self.settings.get(
            option.name, option.default if shows_default else "")

    def change(self, option, value):
        if value == self.shown(option):
            return
        if option.name == "cpu":
            # These would win over the CPU.
            self.settings.pop("arch", None)
            self.settings.pop("abi", None)
        inherited = option.name in INHERITED and (
            is_native(self.settings) or
            is_on(self.settings, "prebuilt_toolchain"))
        is_default = value == "" or value == option.default and (
            option.kind == FLAG or option.choices)
        if is_default and not inherited:
            self.settings.pop(option.name, None)
        else:
            self.settings[option.name] = value
        for screen in self.screen_stack:
            if isinstance(screen, Edit):
                screen.update()

    def _extra(self):
        """Return the settings that the user typed as arguments."""
        try:
            extra = from_args(shlex.split(self.settings.get(EXTRA.name, "")),
                              os.getcwd())
        except ValueError as error:
            raise Error(str(error)) from None
        for name in extra:
            if name in OPTIONS:
                raise Error("%s is on the page %s" % (
                    OPTIONS[name].option or "the target", dict(
                        (page, title) for page, title, _ in PAGES
                    )[PAGE_OF[name]]))
        return extra

    def can_read_extra(self):
        """Do not print or save settings without what the user typed."""
        try:
            self._extra()
            return True
        except Error as error:
            self.notify("Other arguments: %s" % error, severity="error",
                        markup=False)
            return False

    def current(self):
        """Return the settings for configure."""
        settings = {}
        for name, value in usable(self.settings).items():
            value = value.strip()
            if name == EXTRA.name or not value:
                continue
            if OPTIONS[name].kind == PATH and value not in ("yes", "no"):
                value = full_path(value, os.getcwd())
            settings[name] = value
        try:
            settings.update(self._extra())
        except Error:
            pass
        return settings

    def problems(self):
        found = problems(dict(self.settings, **self.current()))
        try:
            self._extra()
        except Error as error:
            found.insert(0, (True, EXTRA.name,
                             "Other arguments: %s" % error))
        return found

    def command(self):
        return quote(configure_command(self.root, self.current()))

    def action_save(self):
        if not self.can_read_extra():
            return

        def done(path):
            if path:
                self.notify("Saved " + path, markup=False)
        self.push_screen(SaveAs(self.current()), done)
