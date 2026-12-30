"""Configure the build of the toolchain in the current directory.

This writes the Makefile, config.mk with the settings for it, and config.log
with the details of the checks.
"""

import os
import platform
import shlex
import sys
from collections import OrderedDict

# The other modules are in the package "configure".
sys.path[0] = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

from configure.errors import Error  # noqa: E402
from configure.host import Host  # noqa: E402
from configure.options import (Arguments, check_prefix,  # noqa: E402
                               help_text)
from configure.settings import configure  # noqa: E402

# When these come from the environment, the command in config.mk has them.
VARIABLES = ("CC", "CXX", "AR", "NM", "RANLIB", "STRIP", "CFLAGS", "CPPFLAGS",
             "LDFLAGS", "LIBS", "CMAKE", "MESON", "NINJA", "PYTHON3", "GAWK",
             "GSED", "CURL", "WGET", "FTP")

# The user can also set these in the environment of make.
CAN_CHANGE = ("SIM", "WITH_ARCH", "WITH_ABI", "WITH_TUNE", "WITH_ISA_SPEC",
              "ENABLED_LANGUAGES", "ENABLE_LIBSANITIZER", "QEMU_TARGETS")

MAKEFILE = """\
# Written by configure.
include config.mk
include %s/scripts/build.mk
"""

# These go into PATH where awk and sed are not from GNU, such as on BSD.
WRAPPER = """\
#!/bin/sh
exec %s "$@"
"""


def working_directory():
    """Return the current directory as the shell of the user calls it."""
    path = os.environ.get("PWD", "")
    if os.path.isabs(path) and os.path.exists(path) and \
            os.path.samefile(path, "."):
        return os.path.normpath(path)
    return os.getcwd()


def write_file(name, text, mode=0o644):
    os.makedirs(os.path.dirname(name) or ".", exist_ok=True)
    with open(name, "w", encoding="utf-8",
              errors="surrogateescape") as file:
        file.write(text)
    os.chmod(name, mode)


def command_line(script, args):
    """Return the command that configures this directory again."""
    if not os.path.dirname(script):
        script = os.path.join(".", script)
    command = " ".join(map(shlex.quote, [script, *args]))
    if "\n" in command:
        raise Error("an argument or variable has a line break: " + command)
    return command


def config_mk(command, settings):
    """Return the settings as variables of make."""
    # build.mk and configure-tui read the command from the second line.
    lines = ["# Written by this command. Run configure again to change this.",
             "# " + command, ""]
    for name, value in settings.items():
        if "\n" in value or value.endswith("\\"):
            raise Error("%s cannot have a line break, or a \\ at the end: %s"
                        % (name, value))
        value = value.replace("$", "$$").replace("#", "\\#")
        lines.append(" ".join(
            [name, "?=" if name in CAN_CHANGE else ":=", value]).rstrip())
    return "\n".join(lines) + "\n"


def run(script, args, arguments, log):
    prefix = check_prefix(arguments.prefix)
    kept = ["%s=%s" % (name, os.environ[name]) for name in VARIABLES
            if name in os.environ and name not in arguments.variables]
    builddir = working_directory()
    env = dict(os.environ, **arguments.variables)
    env["PWD"] = builddir

    command = command_line(script, [*args, *kept])
    log.write("$ %s\n" % command)
    log.write("Python %s on %s\nPATH=%s\n\n" % (
        platform.python_version(), " ".join(platform.uname()),
        env.get("PATH")))
    host = Host(env, log, arguments.quiet)

    # Relative if configure was called like that: msys2 needs it.
    top_srcdir = os.path.dirname(script) or "."
    srcdir = os.path.normpath(os.path.join(builddir, top_srcdir))
    if not (os.path.isdir(srcdir) and os.path.samefile(srcdir, top_srcdir)):
        # The build directory is a link to somewhere else.
        srcdir = os.path.realpath(top_srcdir)
    settings = OrderedDict([
        ("srcdir", srcdir), ("top_srcdir", top_srcdir),
        ("builddir", builddir), ("INSTALL_DIR", prefix)])
    settings.update(configure(arguments.values, host, srcdir, prefix))
    text = config_mk(command, settings)
    log.write("\nconfig.mk:\n" + text)

    host.say("writing config.mk and Makefile")
    for name in ("awk", "sed"):
        write_file("scripts/wrapper/%s/%s" % (name, name), WRAPPER
                   % settings[name.upper()], 0o755)
    write_file("Makefile", MAKEFILE % srcdir)
    # The last one, since make configures again if it is old.
    write_file("config.mk", text)


def main(script, args):
    try:
        arguments = Arguments(args)
        if arguments.help:
            print(help_text(), end="")
            return 0
        if arguments.version:
            print("configure of riscv-gnu-toolchain")
            return 0
        with open("config.log", "w", encoding="utf-8",
                  errors="surrogateescape") as log:
            try:
                run(script, args, arguments, log)
            except Error as error:
                log.write("error: %s\n" % error)
                raise
    except (Error, OSError) as error:
        for line in str(error).splitlines():
            print("configure: error: " + line, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2:]))
