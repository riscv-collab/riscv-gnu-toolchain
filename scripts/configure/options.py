"""The options of configure, and how the command line gives them."""

import difflib
import os
import re
import textwrap
from collections import OrderedDict

from .errors import Error


class Option:
    """One --enable or --with option.

    name is as in the help, so it can start with --disable or --without. With
    a metavar the option takes a value, and only one of the choices if there
    are any. "also" has yes and no, if such an option can also be turned on
    without a value, and off.
    """

    def __init__(self, name, metavar, help, choices=(), also=()):
        self.name = name
        self.metavar = metavar
        self.help = help
        self.choices = choices
        self.also = also
        self.on, _ = switch_on(name)
        self.key = key_of(self.on)

    def argument(self, value):
        """Return the argument for yes or no, also for other scripts."""
        return self.on if value == "yes" else switch_off(self.on)

    def check(self, value, arg):
        """Return the value that ARG gives, or None if it is empty or
        "default", which is the same as without the option."""
        if not self.metavar:
            if value not in ("yes", "no"):
                raise Error("%s: the value can only be yes or no" % arg)
        elif value == "default":
            return None
        elif value in self.also:
            pass
        elif value == "yes" and not self.choices:
            raise Error("%s needs a value: %s=%s" % (
                arg, self.on, self.metavar))
        elif value == "no" and "=" not in arg:
            raise Error("%s: this option cannot be turned off" % arg)
        elif value and self.choices and value not in self.choices:
            raise Error("%s: the value can only be %s" % (
                arg, ", ".join(self.choices)))
        return value or None


def switch_on(name):
    """Return --enable-x for --disable-x, --with-x for --without-x, and if
    the name was one of these."""
    on = re.sub("^--disable-", "--enable-", re.sub("^--without-", "--with-",
                                                   name))
    return on, on != name


def switch_off(name):
    return re.sub("^--enable-", "--disable-", re.sub("^--with-", "--without-",
                                                     name))


def key_of(name):
    """--with-target-cflags and --with-target_cflags are the same option."""
    return name.lstrip("-").replace("-", "_")


def flag(name, help):
    return Option(name, None, help)


def value(name, metavar, help, **kwargs):
    return Option(name, metavar, help, **kwargs)


def source(name):
    return value("--with-%s-src" % name, "DIR",
                 "directory of the %s sources [the one here]" % name)


GROUPS = [
    ("Default target of make", [
        flag("--enable-newlib", "bare metal with newlib, the default"),
        flag("--enable-linux", "Linux with glibc"),
        flag("--enable-musl", "Linux with musl"),
        flag("--enable-uclibc", "Linux with uClibc-ng"),
        flag("--enable-picolibc", "bare metal with picolibc"),
        flag("--enable-native",
             "tools that run on this RISC-V Linux machine and make programs "
             "for it. They use its C library, and also everything else that "
             "--with-components does not list"),
    ]),
    ("ISA and ABI", [
        value("--with-arch", "ISA|PROFILE",
              "default RISC-V ISA string or profile [rv64gc]"),
        value("--with-abi", "ABI",
              "default RISC-V ABI [what fits to the arch, such as lp64d]"),
        value("--with-cpu", "CPU",
              "build for this CPU: sets the defaults of --with-arch and "
              "--with-tune. scripts/cpus.txt has the names", also=("no",)),
        value("--with-tune", "CPU",
              "default CPU to tune for [the default of GCC]",
              also=("no",)),
        value("--with-isa-spec", "VERSION",
              "default version of the ISA spec: 2.2, 20190608 or 20191213 "
              "[20191213]"),
        value("--with-endian", "ENDIAN",
              "byte order of the target: little or big [little]",
              choices=("little", "big")),
        value("--with-cmodel", "CMODEL",
              "default code model. It is set in the driver of GCC and, "
              "unless --with-multilib-generator has --cmodel, also in "
              "CFLAGS_FOR_TARGET [medlow]", also=("no",)),
    ]),
    ("Multilib", [
        flag("--enable-multilib",
             "build the libraries for a standard set of RV32 and RV64 arches"),
        value("--with-multilib-generator", "CONFIG",
              "build the libraries for the arches in CONFIG, which has the "
              "format of the multilib-generator script of GCC. Only for "
              "newlib", also=("no",)),
        value("--with-extra-multilib-test", "LIST",
              "also run the tests for each <arch>-<abi> in LIST, such as "
              "\"rv64gcv-lp64;rv64gcv_zba-lp64\". They must work with the "
              "libraries that are built", also=("no",)),
    ]),
    ("Components", [
        flag("--disable-gdb", "do not build GDB"),
        flag("--enable-llvm", "build LLVM, with Clang and LLD"),
        value("--with-languages", "LIST",
              "languages of GCC [c,c++,fortran for Linux with glibc, or "
              "else c,c++]"),
        flag("--enable-libsanitizer",
             "build libsanitizer, which only supports rv64"),
        flag("--enable-default-pie",
             "let the GCC for Linux make PIE programs by default"),
        flag("--enable-bootstrap",
             "with --enable-native, build GCC with itself"),
        flag("--enable-gcc-checking",
             "enable the internal checks of GCC. They make it very slow, and "
             "are for GCC developers"),
        value("--with-guile", "GUILE", "the Guile that GDB uses, or no",
              also=("yes", "no")),
        flag("--enable-debug-info",
             "build the C library and libgcc with debug information"),
        value("--with-target-cflags", "FLAGS",
              "more C flags for the target libraries"),
        value("--with-target-cxxflags", "FLAGS",
              "more C++ flags for the target libraries"),
    ]),
    ("Prebuilt toolchain", [
        value("--with-prebuilt-toolchain", "DIR",
              "copy the toolchain in DIR to the prefix, and build only what "
              "--with-components lists. Options such as --with-arch default "
              "to those of the prebuilt GCC"),
        value("--with-components", "LIST",
              "what to build over the prebuilt toolchain, or with "
              "--enable-native, such as gcc or binutils,gcc. LIST can have "
              "binutils, gcc, libc, gdb, llvm, qemu and spike. Only the first "
              "two and gdb work with --enable-native, and are its default"),
    ]),
    ("Tests", [
        value("--with-sim", "SIM",
              "simulator for the tests: qemu, spike or gdb [qemu]",
              choices=("qemu", "spike", "gdb")),
        flag("--enable-qemu-system",
             "also build QEMU for the emulation of whole systems"),
    ]),
    ("Prebuilt test tools", [
        value("--with-prebuilt-qemu", "DIR",
              "run the tests with DIR/bin/qemu-riscv64 and qemu-riscv32, "
              "instead of building QEMU", also=("no",)),
        value("--with-prebuilt-dejagnu", "DIR",
              "run the tests with DIR/bin/runtest, instead of building "
              "DejaGnu", also=("no",)),
    ]),
    ("Host", [
        value("--with-host-toolchain", "NAME",
              "get the host compiler and the build tools with pixi, not from "
              "the host. The toolchain then runs on any Linux with glibc 2.17 "
              "or later", choices=("pixi",), also=("no",)),
        value("--with-host", "TUPLE",
              "build tools that run on TUPLE, such as x86_64-w64-mingw32"),
        value("--with-host-libs", "KIND",
              "static builds the libraries that the host programs use, such "
              "as GMP, and links them statically. system uses those of the "
              "host [static on Linux]", choices=("static", "system")),
        value("--with-host-libs-dir", "DIR",
              "keep the libraries of --with-host-libs=static and their "
              "downloads in DIR, to share them with other build directories "
              "[the build directory]", also=("no",)),
        flag("--enable-host-gcc",
             "build a GCC for the host first, and the toolchain with it"),
        flag("--enable-host-static-libs",
             "link the GMP, MPFR, MPC and ISL of the host statically"),
        flag("--without-system-zlib",
             "use the copy of zlib in the sources of GCC"),
        flag("--enable-strip", "strip the programs when they are installed"),
    ]),
    ("Sources", [source(name) for name in (
        "gcc", "binutils", "newlib", "picolibc", "glibc", "musl", "uclibc",
        "linux-headers", "gdb", "qemu", "spike", "pk", "llvm", "dejagnu")]),
]

OPTIONS = OrderedDict((option.key, option)
                      for _, options in GROUPS for option in options)

VARIABLE = re.compile(r"([A-Za-z_]\w*)=(.*)", re.S)


class Arguments:
    """The command line of configure.

    values has the options that are given, under names such as enable_llvm and
    with_arch, with yes and no for those that are turned on and off.
    """

    def __init__(self, args):
        self.values = {}
        self.variables = OrderedDict()
        self.prefix = None
        self.help = self.version = self.quiet = False
        unknown = []
        args = list(args)
        while args:
            arg = args.pop(0)
            variable = VARIABLE.match(arg)
            if variable:
                self.variables[variable.group(1)] = variable.group(2)
                continue
            name, equals, text = arg.partition("=")
            # GNU programs take a single - as well.
            if re.match("-[A-Za-z]{2}", name):
                name = "-" + name
            if name == "--prefix":
                if not equals:
                    if not args:
                        raise Error("%s needs a value" % name)
                    text = args.pop(0)
                self.prefix = text
            elif name in ("--help", "-h"):
                self.help = True
            elif name in ("--version", "-V"):
                self.version = True
            elif name in ("--quiet", "--silent", "-q"):
                self.quiet = True
            elif not self._option(arg, name, text if equals else None):
                unknown.append(arg)
        if unknown:
            raise Error("\n".join(map(_unknown, unknown)))

    def _option(self, arg, name, text):
        name, off = switch_on(name.replace("_", "-"))
        if not re.match("--(enable|with)-.", name):
            return False
        if text is None:
            text = "no" if off else "yes"
        elif off:
            return False
        key = key_of(name)
        if key not in OPTIONS:
            return False
        self.values[key] = OPTIONS[key].check(text, arg)
        return True


def _unknown(arg):
    """Return the message for an unknown option, with a similar one."""
    name, off = switch_on(arg.partition("=")[0].replace("_", "-"))
    bare = re.sub("^-*(enable|with)-", "", name)
    names = {re.sub("^--(enable|with)-", "", option.on): option
             for option in OPTIONS.values()}
    message = "unknown option: " + arg
    if not arg.startswith("-"):
        return message
    if "--prefix".startswith(name) and len(name) > 2:
        return message + ". Did you mean --prefix?"
    for match in difflib.get_close_matches(bare, names, 1, 0.75):
        similar = names[match].on
        if off:
            similar = switch_off(similar)
        message += ". Did you mean %s?" % similar
    return message


def check_prefix(prefix):
    """Return the prefix without slashes at its end."""
    prefix = prefix or "/usr/local"
    if not os.path.isabs(prefix):
        raise Error("--prefix must be an absolute path, not \"%s\"" % prefix)
    return prefix.rstrip("/") or "/"


def help_text():
    lines = ["Usage: configure [OPTION]... [VARIABLE=VALUE]...", "",
             "Configure the build of the RISC-V toolchain in the current "
             "directory.", ""]

    def add(name, text):
        text = textwrap.wrap(text, 52, break_on_hyphens=False)
        if len(name) > 23:
            lines.append("  " + name)
            name = ""
        lines.extend("  %-24s%s" % (name if i == 0 else "", line)
                     for i, line in enumerate(text))

    add("-h, --help", "show this help")
    add("-q, --quiet", "do not print what is checked")
    add("--prefix=DIR", "install the toolchain in DIR [/usr/local]")
    for title, options in GROUPS:
        lines += ["", title + ":"]
        for option in options:
            add(option.name + ("=" + option.metavar if option.metavar else ""),
                option.help)
    lines += ["", "--enable-X and --with-X also have the forms --disable-X "
              "and --without-X.", "",
              "Variables:"]
    add("CC", "C compiler of the host")
    add("CPPFLAGS, LDFLAGS", "flags to find the libraries of the host")
    return "\n".join(lines) + "\n"
