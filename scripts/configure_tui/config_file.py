"""Read and write a configuration file, and read a build directory."""

import json
import os
import shlex

from configure.errors import Error

from . import json5
from .options import ENV, GROUPS, OTHER, from_args, from_data


def read_file(path):
    try:
        with open(path, encoding="utf-8") as file:
            text = file.read()
    except (OSError, UnicodeDecodeError) as error:
        raise Error("cannot read %s: %s" % (path, error)) from None
    data = json5.loads(text, path)
    try:
        return from_data(data, os.path.dirname(os.path.abspath(path)))
    except Error as error:
        raise Error("%s: %s" % (path, error)) from None


def read_build(directory):
    """Return the settings that a build directory was configured with."""
    path = os.path.join(directory, "config.mk")
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as file:
            command = file.read().splitlines()[1]
        # The first two words are "#" and the path of configure.
        args = shlex.split(command)[2:]
    except FileNotFoundError:
        raise Error("%s is not configured: it has no config.mk"
                    % directory) from None
    except (OSError, IndexError, ValueError) as error:
        raise Error("cannot read the command in %s: %s"
                    % (path, error)) from None
    return from_args(args, os.path.abspath(directory))


def _format(value, indent):
    if isinstance(value, list) and len(json.dumps(value)) > 70:
        inner = indent + "  "
        return "[\n%s%s]" % ("".join("%s%s,\n" % (inner, json.dumps(item))
                                     for item in value), indent)
    return json.dumps(value)


def to_text(settings):
    """Return the text of a configuration file."""
    lines = []
    for title, options in GROUPS:
        options = [o for o in options if o.name in settings]
        if not options:
            continue
        nested = options[0].name.startswith("src.")
        indent = "    " if nested else "  "
        lines += ["", "  // " + title]
        if nested:
            lines.append("  src: {")
        for option in options:
            lines.append("%s%s: %s," % (
                indent, option.name.split(".")[-1],
                _format(option.to_data(settings[option.name]), indent)))
        if nested:
            lines.append("  },")
    if ENV in settings or OTHER in settings:
        lines += ["", "  // More arguments of configure"]
    if ENV in settings:
        lines += ["  env: {"] + [
            "    %s: %s," % (name, json.dumps(value))
            for name, value in sorted(settings[ENV].items())] + ["  },"]
    if OTHER in settings:
        lines.append("  %s: %s," % (OTHER, _format(settings[OTHER], "  ")))
    return "\n".join(["{"] + lines[1:] + ["}", ""])


def write_file(path, settings, overwrite=False):
    """Write a new file: writing over one would lose its comments."""
    try:
        with open(path, "w" if overwrite else "x", encoding="utf-8") as file:
            file.write(to_text(settings))
    except OSError as error:
        raise Error("cannot write %s: %s" % (path, error)) from None
