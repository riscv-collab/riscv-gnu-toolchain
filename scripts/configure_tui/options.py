"""The options of configure, and how a configuration file names them.

scripts/configure/ decides what the options do. The settings here are a
dictionary with the options that are given, under their names in a configuration
file, and the text that configure gets for each. test_config_file.py checks that
this list has the same options as configure.
"""

import os
from collections import OrderedDict

from configure.errors import Error
from configure.options import Arguments, key_of, switch_off
from configure.settings import TARGETS


FLAG, TEXT, PATH, LIST = "flag", "text", "path", "list"


class Option:
    def __init__(self, name, option, kind, separator=None, choices=()):
        self.name = name
        self.option = option
        self.kind = kind
        self.separator = separator
        self.choices = choices

    def argument(self, value):
        """Return the argument of configure for a value."""
        if self.kind == FLAG and value == "yes":
            return self.option
        if value == "no" and self.option != "--prefix":
            return switch_off(self.option)
        return "%s=%s" % (self.option, value)

    def check(self, value):
        """Return the value, if it can be one of this option."""
        choices = ("yes", "no") if self.kind == FLAG else self.choices
        if choices and value not in choices + ("no",):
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


def _enable(*names, **kwargs):
    return [Option("enable_" + name.replace("-", "_"), "--enable-" + name,
                   FLAG, **kwargs) for name in names]


def _with(name, kind=TEXT, **kwargs):
    return Option(name.replace("-", "_"), "--with-" + name, kind, **kwargs)


GROUPS = [
    ("Target", [
        Option("target", None, TEXT, choices=TARGETS),
        Option("prefix", "--prefix", PATH),
        _with("cpu"),
        _with("arch", LIST, separator="_"),
        _with("abi"),
        _with("tune"),
        _with("cmodel"),
        _with("endian", choices=("little", "big")),
    ]),
    ("Multilib",
     _enable("multilib") + [
         _with("multilib-generator", LIST, separator=";"),
         _with("extra-multilib-test", LIST, separator=";"),
     ]),
    ("What to build", [
        _with("components", LIST, separator=","),
        _with("prebuilt-toolchain", PATH),
        _with("languages", LIST, separator=","),
    ] + _enable("gdb", "llvm", "libsanitizer", "default-pie", "debug-info",
                "gcc-checking", "bootstrap") + [
        _with("target-cflags"),
        _with("target-cxxflags"),
    ]),
    ("Tests", [
        _with("sim", choices=("qemu", "spike", "gdb")),
        _with("prebuilt-qemu", PATH),
        _with("prebuilt-dejagnu", PATH),
    ] + _enable("qemu-system")),
    ("The host", [
        _with("host-toolchain", choices=("pixi",)),
        _with("host-libs", choices=("static", "system")),
        _with("host-libs-dir", PATH),
        _with("host"),
        _with("system-zlib", FLAG),
        _with("guile"),
    ] + _enable("strip", "host-gcc", "host-static-libs")),
    ("Source directories", [
        Option("src." + name.replace("-", "_"), "--with-%s-src" % name, PATH)
        for name in ["gcc", "binutils", "newlib", "picolibc", "glibc", "musl",
                     "uclibc", "gdb", "qemu", "spike", "pk", "llvm", "dejagnu",
                     "linux-headers"]]),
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
