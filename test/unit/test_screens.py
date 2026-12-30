"""Use the screens of configure-tui with the mouse, without a terminal.

These need Textual, which scripts/configure_tui/requirements.txt names.
"""

import asyncio
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from configure.errors import Error  # noqa: E402
from configure_tui import textual_setup  # noqa: E402

if not textual_setup.is_usable():
    raise unittest.SkipTest("needs Textual")

from configure_tui.config_file import read_file  # noqa: E402
from configure_tui.options import OPTIONS, to_args  # noqa: E402
from configure_tui.rules import usable  # noqa: E402
from configure_tui.screens import (PAGES, ConfigureApp,  # noqa: E402
                                   Edit, Paste, Problems, Review, Row,
                                   Start)
from textual.widgets import (Checkbox, DataTable, Input,  # noqa: E402
                             Label, RadioButton, RadioSet, Select)

CONFIGURE = str(ROOT / "configure")


class ScreensTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(str(self.dir))

        # The screens choose pixi on this system, and look for it in PATH.
        tools = tempfile.TemporaryDirectory()
        self.addCleanup(tools.cleanup)
        pixi = Path(tools.name, "pixi")
        pixi.write_text("")
        pixi.chmod(0o755)
        for patch in (
                mock.patch("platform.system", return_value="Linux"),
                mock.patch("platform.machine", return_value="x86_64"),
                mock.patch.dict(os.environ, PATH="%s:%s" % (
                    tools.name, os.environ["PATH"]))):
            patch.start()
            self.addCleanup(patch.stop)

    async def asyncSetUp(self):
        # The debug mode of these tests makes the screens slow.
        asyncio.get_running_loop().set_debug(False)

    def start(self, settings=None, old=None, size=(100, 40)):
        self.app = ConfigureApp(str(ROOT), settings)
        self.app.old = old
        return self.app.run_test(size=size)

    async def click(self, *selectors):
        for selector in selectors:
            await self.pilot.pause()
            target = self.app.screen.query_one(selector)
            target.scroll_visible(animate=False)
            # A button does not take a second click right after the first.
            while target.has_class("-active"):
                await self.pilot.pause(0.05)
            await self.pilot.pause()
            self.assertTrue(await self.pilot.click(target), selector)
        await self.pilot.pause()

    async def type(self, selector, text):
        self.app.screen.query_one(selector, Input).value = text
        await self.pilot.pause()

    def args(self):
        return to_args(self.app.current())

    def text(self, selector):
        return str(self.app.screen.query_one(selector).render())

    async def test_from_a_preset_to_make(self):
        async with self.start() as self.pilot:
            await self.click("#preset-linux", "#nav-isa", "#ext-zbb",
                             "#ext-zba", "#nav-components",
                             "#row-enable_gdb Checkbox")
            self.assertEqual(self.args(), [
                "--enable-linux", "--with-arch=rv64gc_zba_zbb",
                "--disable-gdb", "--with-host-toolchain=pixi",
                "--without-system-zlib"])
            self.assertIn("●", self.text("#nav-isa Label"))
            self.assertNotIn("●", self.text("#nav-host Label"))
            await self.click("#review", "#make")
        self.assertEqual(self.app.return_value, (
            True, "%s --enable-linux --with-arch=rv64gc_zba_zbb --disable-gdb "
            "--with-host-toolchain=pixi --without-system-zlib && make -j%d" % (CONFIGURE, os.cpu_count())))

    async def test_small_terminal(self):
        async with self.start(size=(80, 24)) as self.pilot:
            await self.click("#preset-bare-metal", "#nav-advanced",
                             "#row-enable_debug_info Checkbox", "#review",
                             "#print")
        self.assertEqual(self.app.return_value,
                         (False, CONFIGURE + " --enable-newlib "
                                             "--with-host-toolchain=pixi "
                                             "--without-system-zlib "
                                             "--enable-debug-info"))

    async def test_problems_are_below_their_option(self):
        async with self.start({"prefix": "/proc/x"}) as self.pilot:
            await self.pilot.pause()

            def shown():
                return [(p.row.option.name, str(p.render()))
                        for p in self.app.screen.query(Problems) if p.display]
            self.assertIn("!", self.text("#nav-target Label"))
            self.assertEqual(shown(), [
                ("prefix", "! You cannot write to /proc/x")])
            row = self.app.screen.query_one("#row-prefix")
            below = next(p for p in self.app.screen.query(Problems)
                         if p.row is row)
            self.assertEqual(below.region.y, row.region.bottom)
            await self.type("#row-prefix Input", str(self.dir))
            self.assertEqual(shown(), [])
            await self.type("#row-arch Input", "x")
            self.assertEqual(shown(), [
                ("arch", "✗ This is not an arch string: x")])

    async def test_change_the_defaults(self):
        async with self.start() as self.pilot:
            await self.click("#preset-linux", "#nav-host")
            row = self.app.screen.query_one("#row-host_toolchain")
            tools, pixi = row.query(RadioButton)
            self.assertTrue(pixi.value)
            tools.value = True
            await self.click("#row-system_zlib Checkbox")
            self.assertEqual(self.args(), ["--enable-linux"])

    async def test_every_option_has_a_row(self):
        async with self.start({"target": "linux"}):
            names = [row.option.name for row in self.app.screen.query(Row)]
            self.assertEqual(sorted(names), sorted([*OPTIONS, "extra"]))

    async def test_shows_settings_without_changing_them(self):
        defaults, others = {}, {}
        for name, option in OPTIONS.items():
            values = [value for value, _ in option.choices if value]
            if option.kind == "flag":
                values = ["no", "yes"]
            defaults[name] = (values or ["/a b"])[0]
            others[name] = (values or ["no"])[-1]
            if option.other_values:
                others[name] = "x"
        for settings in (defaults, others):
            async with self.start(settings) as pilot:
                await pilot.pause()
                self.assertEqual(self.app.settings, settings)
                self.assertEqual(self.app.current(), usable(settings))

    async def test_build_directory_with_old_steps(self):
        (self.dir / "stamps").mkdir()
        (self.dir / "stamps/build-gcc").touch()
        old = {"target": "linux", "enable_multilib": "yes"}
        async with self.start(old=old) as self.pilot:
            await self.click("#old")
            await self.pick("musl")
            await self.click("#nav-multilib")
            row = self.app.screen.query_one("#row-enable_multilib", Row)
            self.assertTrue(row.disabled)
            self.assertIn("one arch", str(row.query_one(".reason",
                                                        Label).render()))
            self.assertIn("!", self.text("#nav-multilib Label"))
            await self.click("#review")
            self.assertEqual(self.text("#changes"),
                             "- --enable-linux\n- --enable-multilib\n"
                             "+ --enable-musl")
            await self.click("#configure")
        self.assertEqual(self.app.return_value, (
            True, "make clean && %s --enable-musl" % CONFIGURE))

    async def pick(self, name):
        button = next(b for b in self.app.screen.query("RadioButton")
                      if b.name == name)
        await self.pilot.click(button)
        await self.pilot.pause()

    async def test_keep_old_steps(self):
        (self.dir / "stamps").mkdir()
        (self.dir / "stamps/build-gcc").touch()
        async with self.start({"target": "musl"}, {}) as self.pilot:
            await self.click("#review", "#clean", "#configure")
        self.assertEqual(self.app.return_value,
                         (True, CONFIGURE + " --enable-musl"))

    async def test_profile(self):
        async with self.start({"arch": "rv32gc_zba"}) as self.pilot:
            await self.click("#nav-isa")
            self.app.screen.query_one("#base", Select).value = "rva23u64"
            await self.pilot.pause()
            self.assertEqual(self.args(), ["--with-arch=rva23u64_zba"])
            self.app.screen.query_one("#base", Select).value = "rv64gc"
            await self.pilot.pause()
            self.assertEqual(self.args(), ["--with-arch=rv64gc_zba"])

    async def test_cpu(self):
        async with self.start({"arch": "rv32gc"}) as self.pilot:
            await self.click("#nav-isa")
            screen = self.app.screen
            screen.query_one("#row-cpu Select").value = "sifive-x280"
            await self.pilot.pause()
            self.assertEqual(self.args(), ["--with-cpu=sifive-x280"])
            self.assertEqual(screen.query_one("#vlen").value, "zvl512b")
            self.assertTrue(screen.query_one("#ext-zvfh").value)
            self.assertIn("rv64imafdcv_",
                          screen.query_one("#row-arch Input").placeholder)
            await self.click("#ext-zbs")
            self.assertEqual(self.args(), [
                "--with-cpu=sifive-x280",
                "--with-arch=rv64imafdcv_zfh_zba_zbb_zbs_zvfh_zvl512b"])
            await self.click("#ext-zbs")
            self.assertEqual(self.args(), ["--with-cpu=sifive-x280"])

    async def test_vlen(self):
        async with self.start({"arch": "rv64gcv_zvl128b"}) as self.pilot:
            await self.click("#nav-isa")
            vlen = self.app.screen.query_one("#vlen")
            self.assertEqual(self.app.screen.query_one("#base").value,
                             "rv64gcv")
            self.assertEqual(vlen.value, "zvl128b")
            vlen.value = "zvl1024b"
            await self.pilot.pause()
            self.assertEqual(self.args(), ["--with-arch=rv64gcv_zvl1024b"])
            vlen.value = ""
            await self.pilot.pause()
            self.assertEqual(self.args(), ["--with-arch=rv64gcv"])

    async def test_typed_arch(self):
        async with self.start({"target": "linux"}) as self.pilot:
            await self.click("#nav-isa")
            await self.type("#row-arch Input", "rv32imac_zbb1p0")
            screen = self.app.screen
            self.assertTrue(screen.query_one("#ext-zbb", Checkbox).value)
            self.assertEqual(screen.query_one("#base", Select).value,
                             "rv32imac")
            await self.type("#row-arch Input", "x")
            self.assertIn("✗", self.text("#nav-isa Label"))
            await self.click("#review")
            self.assertTrue(self.app.screen.query_one("#make").disabled)

    async def test_multilib_list(self):
        row = "#row-multilib_generator "
        settings = {"multilib_generator": "rv64gc-lp64d-rv64g-"}
        async with self.start(settings) as self.pilot:
            await self.click("#nav-multilib", row + "#add", "#ok")
            self.assertIn("not an arch string", self.text("#error"))
            await self.type("#arch", "rv32imac")
            await self.click("#ok")
            self.assertEqual(self.app.settings["multilib_generator"],
                             "rv64gc-lp64d-rv64g-;rv32imac-ilp32--")
            await self.click(row + "#change")
            await self.type("#arch", "rv64gcv")
            self.app.screen.query_one("#abi", Select).value = "lp64"
            await self.click("#ok")
            self.assertEqual(self.app.settings["multilib_generator"],
                             "rv64gcv-lp64-rv64g-;rv32imac-ilp32--")
            await self.click(row + "#remove", row + "#remove")
            self.assertNotIn("multilib_generator", self.app.settings)

    async def test_extra_multilib_test_list(self):
        row = "#row-extra_multilib_test "
        settings = {"extra_multilib_test": "rv64gcv-lp64d:--param=a=b"}
        async with self.start(settings) as self.pilot:
            await self.click("#nav-multilib", row + "#change")
            await self.type("#arch", "rv64gcv_zba")
            await self.click("#ok", row + "#add")
            await self.type("#arch", "rv64gc_zbb")
            await self.click("#ok")
            self.assertEqual(self.app.settings["extra_multilib_test"],
                             "rv64gcv_zba-lp64d:--param=a=b;rv64gc_zbb-lp64d")

    async def test_components(self):
        async with self.start({"target": "linux"}) as self.pilot:
            row = "#row-components"
            await self.click("#nav-components")
            self.assertTrue(self.app.screen.query_one(row).disabled)
            await self.click("#row-prebuilt_toolchain #browse")
            await self.type("#path", str(self.dir))
            await self.click("#ok")
            for name in ("gcc", "binutils"):
                await self.pilot.click(next(
                    box for box in self.app.screen.query(row + " Checkbox")
                    if box.name == name))
                await self.pilot.pause()
            # This would come from the prebuilt toolchain without an option.
            await self.click("#nav-advanced",
                             "#row-enable_default_pie Checkbox",
                             "#row-enable_default_pie Checkbox")
            self.assertEqual(self.args(), [
                "--enable-linux", "--with-prebuilt-toolchain=%s" % self.dir,
                "--with-components=binutils,gcc", "--disable-default-pie"])

    async def test_paste(self):
        async with self.start() as self.pilot:
            await self.click("#paste", "#ok")
            self.assertIn("no configure command", self.text("#error"))
            self.app.screen.query_one("#text").text = \
                "CC='gcc -m64' ../configure --enable-musl --quiet && make"
            await self.click("#ok")
            self.assertIsInstance(self.app.screen, Edit)
            self.assertEqual(self.args(), ["--enable-musl", "--quiet",
                                           "CC=gcc -m64"])

    async def test_other_arguments(self):
        async with self.start({"target": "linux"}) as self.pilot:
            await self.click("#nav-advanced")
            for text in ["--with-arch=rv64gc", "--with-x", "'"]:
                await self.type("#row-extra Input", text)
                self.assertIn("✗", self.text("#nav-advanced Label"))
            await self.click("#save")
            self.assertIsInstance(self.app.screen, Edit)
            await self.type("#row-extra Input", "CC='a b' ")
            self.assertEqual(self.args(), ["--enable-linux", "CC=a b"])

    async def test_save(self):
        path = self.dir / "toolchain.json5"
        path.write_text("// notes")
        async with self.start({"target": "linux",
                               "prefix": str(self.dir)}) as self.pilot:
            await self.click("#save")
            self.assertEqual(self.app.screen.query_one("#file", Input).value,
                             "toolchain-2.json5")
            await self.type("#file", "toolchain.json5")
            await self.click("#ok")
            self.assertIn("comments would be lost", self.text("#error"))
            self.assertEqual(path.read_text(), "// notes")
            await self.click("#ok")
            self.assertIsInstance(self.app.screen, Edit)
        self.assertEqual(read_file(str(path)),
                         {"target": "linux", "prefix": str(self.dir)})

    async def test_go_back(self):
        async with self.start({"target": "linux"}) as self.pilot:
            await self.pick("musl")
            await self.click("#review", "#back")
            await self.pilot.press("escape")
            await self.click("#cancel")
            self.assertEqual(self.args(), ["--enable-musl"])
            await self.pilot.press("escape")
            await self.click("#ok")
            self.assertIsInstance(self.app.screen, Start)

    async def test_start_with_the_arrow_keys(self):
        async with self.start(old={"target": "musl"}) as self.pilot:
            await self.pilot.press("down", "up", "enter")
            await self.pilot.pause()
            self.assertEqual(self.args(), ["--enable-musl"])
            await self.pilot.press("escape", "down", "enter")
            await self.pilot.pause()
            self.assertIsInstance(self.app.screen, Edit)
            self.assertEqual(self.app.settings,
                             dict(read_file(self.app.presets[0]),
                                  host_toolchain="pixi", system_zlib="no"))
            await self.pilot.press("escape", *["down"] * 9, "enter")
            await self.pilot.pause()
            self.assertIsInstance(self.app.screen, Paste)

    async def press(self, *keys):
        await self.pilot.press(*keys)
        await self.pilot.pause()

    async def reach_all(self, name, right=1):
        """Down, and some times right, must reach all widgets of a page.

        Without right, one in each line is enough.
        """
        settings = {"target": "linux", "multilib_generator":
                    "rv32imac-ilp32--;rv64gc-lp64d--",
                    "extra_multilib_test": "rv64gcv-lp64d"}
        async with self.start(settings, size=(80, 24)) as self.pilot:
            nav = self.app.screen.query_one("#nav")
            index = [page for page, _, _ in PAGES].index(name)
            await self.press(*["down"] * index, "right")
            page = self.app.screen.query_one("#" + name)
            expected = set(page.stops())
            lines = {w: w.region.y for w in expected}
            seen = set()
            while self.app.focused in expected:
                first = self.app.focused
                seen.add(first)
                for _ in range(right):
                    if not isinstance(first, (RadioSet, DataTable)):
                        await self.pilot.press("end", "right")
                        seen.add(self.app.focused)
                first.focus()
                await self.press("down")
            if right:
                self.assertEqual(seen, expected)
            else:
                self.assertEqual({lines[w] for w in seen}, set(lines.values()))
            self.assertEqual(self.app.focused.id, "copy")
            await self.press("up")
            self.assertIn(self.app.focused, expected)
            for _ in range(4):
                if self.app.focused is not nav:
                    await self.press("home", "left")
            self.assertIs(self.app.focused, nav)
            self.assertEqual(nav.index, index)
            self.assertEqual(self.app.settings, settings)

    async def test_arrow_keys_target(self):
        await self.reach_all("target")

    async def test_arrow_keys_isa(self):
        await self.reach_all("isa", 0)

    async def test_arrow_keys_in_a_grid(self):
        async with self.start({"target": "newlib"},
                              size=(80, 24)) as self.pilot:
            await self.press("down")
            self.app.screen.query_one("#ext-zba").focus()
            for key, name in [("right", "zbb"), ("right", "zbc"),
                              ("right", "zbc"), ("down", "zbs"),
                              ("up", "zba")]:
                await self.press(key)
                self.assertEqual(self.app.focused.id, "ext-" + name)
            await self.press("space", "left")
            self.assertEqual(self.app.focused.id, "nav")
            self.assertEqual(self.args(), ["--enable-newlib",
                                           "--with-arch=rv64gc_zba"])

    async def test_arrow_keys_multilib(self):
        await self.reach_all("multilib", 2)

    async def test_arrow_keys_components(self):
        await self.reach_all("components")

    async def test_only_arrow_keys_and_enter(self):
        async with self.start({"target": "linux"}) as self.pilot:
            await self.press("enter", "down", "enter")
            self.assertEqual(self.args(), ["--enable-musl"])
            await self.press("left", "down", "right", "down")
            self.assertIs(self.app.focused, self.app.screen.query_one(
                "#row-arch Input"))
            await self.press(*"rv64gc", "left", "left", "right", "x")
            self.assertEqual(self.app.focused.value, "rv64gxc")

    async def test_keyboard(self):
        async with self.start({"target": "linux"}) as self.pilot:
            await self.pilot.press("down", "tab", "tab", "down")
            await self.pilot.press("f2")
            await self.pilot.pause()
            self.assertIsInstance(self.app.screen, Review)


class SetupTest(unittest.TestCase):
    def test_does_not_install_without_a_yes(self):
        with mock.patch.object(textual_setup, "is_usable", lambda: False), \
                mock.patch.object(textual_setup, "_works", lambda _: False), \
                mock.patch.object(textual_setup, "_run") as run, \
                mock.patch("sys.stdout", io.StringIO()) as out, \
                mock.patch("sys.stdin", io.StringIO("n\n")):
            with self.assertRaises(Error):
                textual_setup.need_textual("configure-tui", [])
        self.assertIn("Install it in ./configure-tui-venv?", out.getvalue())
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
