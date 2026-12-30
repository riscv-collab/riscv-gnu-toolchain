"""The options of configure, and how a configuration file names them.

scripts/configure/ decides what the options do. The settings here are a
dictionary with the options that are given, under their names in a configuration
file, and the text that configure gets for each. test_config_file.py checks that
this list has the same options as configure.
"""

import os
from collections import OrderedDict

from configure.defaults import read_cpus
from configure.errors import Error
from configure.options import Arguments, key_of, switch_off
from configure.settings import TARGETS


FLAG, TEXT, PATH, LIST = "flag", "text", "path", "list"


class Option:
    """One option of configure.

    default is what configure uses without the option, as a text to show.
    choices are pairs of a value and a text to show. With other_values, the
    option also takes more than these.
    """

    def __init__(self, name, option, kind, label, help, default="",
                 separator=None, choices=(), other_values=False):
        self.name = name
        self.option = option
        self.kind = kind
        self.label = label
        self.help = help
        self.default = default
        self.separator = separator
        self.choices = choices
        self.other_values = other_values

    def argument(self, value):
        """Return the argument of configure for a value."""
        if self.kind == FLAG and value == "yes":
            return self.option
        if value == "no" and self.option != "--prefix":
            return switch_off(self.option)
        return "%s=%s" % (self.option, value)

    def check(self, value):
        """Return the value, if it can be one of this option."""
        choices = ("yes", "no") if self.kind == FLAG else tuple(
            choice for choice, _ in self.choices)
        if choices and not self.other_values and \
                value not in choices + ("no",):
            raise Error("%s cannot be %s, only %s" % (
                self.name, value or "empty", ", ".join(choices)))
        return value

    def from_data(self, data, directory):
        """Return the value for what a configuration file has."""
        if self.kind == FLAG:
            if not isinstance(data, bool):
                raise Error("%s must be true or false" % self.name)
            return "yes" if data else "no"
        if data is False:
            return "no"
        if self.kind == LIST and isinstance(data, list) and \
                all(isinstance(item, str) for item in data):
            data = self.separator.join(data)
        if isinstance(data, bool) or not isinstance(data, (str, int, float)):
            raise Error("%s must be %s" % (
                self.name, "a list of strings" if self.kind == LIST
                else "a string"))
        value = str(data)
        if self.kind == PATH:
            value = full_path(value, directory)
        return self.check(value)

    def to_data(self, value):
        """The opposite of from_data."""
        if self.kind == FLAG:
            return value == "yes"
        if value == "no":
            return False
        if self.kind == LIST and self.separator in value:
            return value.split(self.separator)
        return value


def full_path(value, directory):
    return os.path.normpath(os.path.join(directory, os.path.expanduser(value)))


def _enable(name, label, help, default="no"):
    return Option("enable_" + name.replace("-", "_"), "--enable-" + name,
                  FLAG, label, help, default)


def _with(name, label, help, default="", kind=TEXT, **kwargs):
    return Option(name.replace("-", "_"), "--with-" + name, kind, label, help,
                  default, **kwargs)


def _source(name, label):
    return Option("src." + name.replace("-", "_"), "--with-%s-src" % name,
                  PATH, label, "Your own source directory, instead of the one "
                  "that comes with this repository.", "the submodule")


# The arch string of each CPU that --with-cpu knows.
CPUS = read_cpus(os.path.join(os.path.dirname(__file__), "../.."))

# Each group is a page of the screens, and a part of a configuration file.
GROUPS = [
    ("Target", [
        Option("target", None, TEXT, "Toolchain for",
               "The system that your programs run on, and its C library.",
               "newlib", choices=(
                   ("newlib", "Bare metal, newlib"),
                   ("picolibc", "Bare metal, picolibc"),
                   ("linux", "Linux, glibc"),
                   ("musl", "Linux, musl"),
                   ("uclibc", "Linux, uClibc-ng"),
                   ("native", "This RISC-V machine"))),
        Option("prefix", "--prefix", PATH, "Install to",
               "make installs the toolchain here while it builds, so you need "
               "to have write access.", "/usr/local"),
        _with("endian", "Byte order", "The byte order of the target.",
              "little", choices=(("little", "Little endian"),
                                 ("big", "Big endian"))),
    ]),
    ("ISA and ABI", [
        _with("cpu", "CPU",
              "Take the arch and the tune option from this CPU. The arch "
              "string is then only necessary to change something.",
              choices=(("", "Any"),) + tuple((name, name) for name in CPUS)),
        _with("arch", "Arch string",
              "The default -march, and what the libraries are built for. Type "
              "it, or put it together below. It wins over the arch of the "
              "CPU.", "rv64gc", LIST, separator="_"),
        _with("abi", "ABI", "The default -mabi.", other_values=True, choices=(
            ("", "From the arch"), ("lp64d", "lp64d"), ("lp64f", "lp64f"),
            ("lp64", "lp64"), ("ilp32d", "ilp32d"), ("ilp32f", "ilp32f"),
            ("ilp32", "ilp32"), ("ilp32e", "ilp32e"))),
    ]),
    ("Multilib", [
        _enable("multilib", "Build the standard set",
                "Build the libraries for more than one arch and ABI. It takes "
                "longer: for Linux it builds glibc five times."),
        _with("multilib-generator", "Your own set",
              "Build the libraries for each arch and ABI in this list. Only "
              "for newlib.", kind=LIST, separator=";"),
        _with("extra-multilib-test", "Also test with",
              "More arch and ABI pairs for make check, such as "
              "rv64gcv-lp64d;rv64gc_zba-lp64d. They must work with the "
              "libraries that you build.", kind=LIST, separator=";"),
    ]),
    ("Components", [
        _enable("llvm", "LLVM: clang and lld",
                "Build LLVM next to GCC. It needs much more time, memory and "
                "disk space."),
        _enable("gdb", "GDB", "Build the debugger.", "yes"),
        _enable("libsanitizer", "Sanitizers",
                "Build libsanitizer. It only supports rv64 Linux with glibc."),
        _with("languages", "GCC languages",
              "What GCC compiles, such as c,c++,fortran. Without this, glibc "
              "and native toolchains have Fortran, and the others do not.",
              "c,c++ and maybe fortran", LIST, separator=","),
        _with("prebuilt-toolchain", "Start from",
              "Copy the toolchain in this directory to the install directory, "
              "and build only some components over it. The arch, multilib and "
              "PIE settings come from it, unless you change them.",
              "build everything", PATH),
        _with("components", "Build only",
              "What to build over the prebuilt toolchain, or for this "
              "machine.", kind=LIST, separator=",", other_values=True,
              choices=tuple((name, name) for name in (
                  "binutils", "gcc", "libc", "gdb", "llvm", "qemu", "spike"))),
        _enable("bootstrap", "Bootstrap GCC",
                "Build GCC again with itself. It takes about three times "
                "longer."),
    ]),
    ("Testing", [
        _with("sim", "Simulator", "What make check runs the programs with.",
              "qemu", choices=(("qemu", "QEMU"), ("spike", "Spike"),
                               ("gdb", "The one in GDB"))),
        _with("prebuilt-qemu", "Use the QEMU in",
              "Run bin/qemu-riscv64 and bin/qemu-riscv32 in this directory, "
              "instead of building QEMU.", "build QEMU", PATH),
        _with("prebuilt-dejagnu", "Use the DejaGnu in",
              "Run bin/runtest in this directory, instead of building "
              "DejaGnu.", "build DejaGnu", PATH),
        _enable("qemu-system", "QEMU for whole systems",
                "Also build qemu-system-riscv64 and qemu-system-riscv32."),
    ]),
    ("Host", [
        _with("host-toolchain", "Build with",
              "pixi downloads a compiler and the build tools. The toolchain "
              "then runs on any Linux with glibc 2.17 or later.", "no",
              choices=(("no", "The tools of this machine"),
                       ("pixi", "Tools from pixi"))),
        _with("host-libs", "Host libraries",
              "Where GMP, MPFR and others come from. Static ones are built "
              "here, and the toolchain then runs without them. They are the "
              "default on Linux.",
              choices=(("", "Default"), ("static", "Build static ones"),
                       ("system", "Those of this machine"))),
        _with("host-libs-dir", "Share them in",
              "Keep the static host libraries here, so that other build "
              "directories do not build them again.", "the build directory",
              PATH),
        _enable("strip", "Strip the installed programs",
                "The toolchain gets much smaller, but you cannot debug it."),
        _with("host", "Runs on",
              "Build a toolchain that runs on another system, such as "
              "x86_64-w64-mingw32.", "this machine"),
        _enable("host-gcc", "Build a host GCC first",
                "Build GCC for this machine, and the toolchain with it."),
        _enable("host-static-libs", "Link GMP and others statically",
                "Use the static libraries of this machine, where it has "
                "them."),
        _with("system-zlib", "Zlib from outside GCC",
              "Without this, GCC uses the copy of zlib in its sources.",
              "yes", FLAG),
        _with("guile", "Guile for GDB", "The Guile that GDB uses, or no.",
              "what GDB finds"),
    ]),
    ("Sources", [
        _source("gcc", "GCC"),
        _source("binutils", "Binutils"),
        _source("gdb", "GDB"),
        _source("llvm", "LLVM"),
        _source("glibc", "glibc"),
        _source("newlib", "newlib"),
        _source("musl", "musl"),
        _source("uclibc", "uClibc-ng"),
        _source("picolibc", "picolibc"),
        _source("linux-headers", "Linux headers"),
        _source("qemu", "QEMU"),
        _source("spike", "Spike"),
        _source("pk", "pk"),
        _source("dejagnu", "DejaGnu"),
    ]),
    ("Advanced", [
        _with("cmodel", "Code model", "The default -mcmodel of GCC.",
              other_values=True, choices=(
                  ("", "Default"), ("medlow", "medlow"), ("medany", "medany"),
                  ("large", "large"))),
        _with("tune", "Tune for",
              "The default -mtune of GCC, such as sifive-7-series.",
              "the default of GCC"),
        _enable("default-pie", "PIE by default",
                "GCC makes position independent programs by default."),
        _enable("gcc-checking", "GCC internal checks",
                "For work on GCC itself. It makes GCC very slow."),
        _enable("debug-info", "Libraries with debug info",
                "Build the C library and libgcc with -g."),
        _with("target-cflags", "C flags of libraries",
              "More flags to compile the target libraries with."),
        _with("target-cxxflags", "C++ flags of libraries",
              "More flags to compile the C++ target libraries with."),
    ]),
]

OPTIONS = OrderedDict((option.name, option)
                      for _, options in GROUPS for option in options)

# For everything else that configure takes: variables such as CC, --quiet, and
# NOT_LISTED, which few people need.
ENV = "env"
OTHER = "configure_args"
NOT_LISTED = ("--with-isa-spec",)

_BY_KEY = {key_of(option.option): option for option in OPTIONS.values()
           if option.option}


def from_args(args, directory):
    """Return the settings that arguments of configure give."""
    arguments = Arguments(args)
    settings, targets, other = {}, {}, []
    if arguments.prefix:
        settings["prefix"] = full_path(arguments.prefix, directory)
    for key, value in arguments.values.items():
        if value is None:
            continue
        name = key.replace("enable_", "", 1)
        if name in TARGETS:
            targets[name] = value
        elif key in _BY_KEY:
            option = _BY_KEY[key]
            if option.kind == PATH and value != "no":
                value = full_path(value, directory)
            settings[option.name] = option.check(value)
        else:
            other += ["%s=%s" % (name, value) for name in NOT_LISTED
                      if key_of(name) == key]
    if targets:
        settings["target"] = next(
            (name for name in TARGETS if targets.get(name) == "yes"), "newlib")
    if arguments.variables:
        settings[ENV] = dict(arguments.variables)
    if arguments.quiet:
        other.append("--quiet")
    if other:
        settings[OTHER] = other
    return settings


def to_args(settings):
    """Return the arguments of configure for the settings."""
    args = []
    for name, option in OPTIONS.items():
        if name not in settings:
            continue
        if name == "target":
            args.append("--enable-" + settings[name])
        else:
            args.append(option.argument(settings[name]))
    env = settings.get(ENV, {})
    return args + settings.get(OTHER, []) + \
        ["%s=%s" % item for item in sorted(env.items())]


def merge(settings, changes):
    """Return the settings with the changes on top."""
    result = dict(settings, **changes)
    if ENV in settings and ENV in changes:
        result[ENV] = dict(settings[ENV], **changes[ENV])
    if OTHER in settings and OTHER in changes:
        result[OTHER] = settings[OTHER] + changes[OTHER]
    return result


def _strings(name, data, kind):
    items = data.values() if isinstance(data, dict) else data
    if not isinstance(data, kind) or \
            not all(isinstance(item, str) for item in items):
        raise Error("%s must be %s of strings" % (
            name, "an object" if kind is dict else "a list"))
    return data


def from_data(data, directory):
    """Return the settings that a configuration file gives.

    Its paths are relative to its directory.
    """
    if not isinstance(data, dict):
        raise Error("expected an object: { ... }")
    data = dict(data)
    src = data.pop("src", {})
    if not isinstance(src, dict):
        raise Error("src must be an object, such as { gcc: \"~/gcc\" }")
    data.update(("src." + name, value) for name, value in src.items())
    settings = {}
    for name, value in data.items():
        if name == ENV:
            settings[name] = _strings(name, value, dict)
        elif name == OTHER:
            settings[name] = _strings(name, value, list)
        elif name in OPTIONS:
            settings[name] = OPTIONS[name].from_data(value, directory)
        else:
            raise Error("unknown setting: " + name)
    return settings
