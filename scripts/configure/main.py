"""Configure the build of the toolchain in the current directory.

This writes the Makefile, and config.log with the details of the checks.
"""

import os
import platform
import re
import shlex
import sys

# The other modules are in the package "configure".
sys.path[0] = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

from configure.errors import Error  # noqa: E402
from configure.host import Host  # noqa: E402
from configure.options import (Arguments, check_prefix,  # noqa: E402
                               help_text)
from configure.settings import configure  # noqa: E402

# When these come from the environment, the command in the Makefile has them.
VARIABLES = ("CC", "CFLAGS", "CPPFLAGS", "LDFLAGS", "LIBS", "PYTHON3",
             "GAWK", "GSED", "CURL", "WGET", "FTP")

# The files to make from FILE.in in the source directory.
FILES = ("Makefile", "scripts/wrapper/awk/awk", "scripts/wrapper/sed/sed")

HEADER = """\
# Written by this command, which make runs again when configure changed:
# %s

"""


def working_directory():
    """Return the current directory as the shell of the user calls it."""
    path = os.environ.get("PWD", "")
    if os.path.isabs(path) and os.path.exists(path) and \
            os.path.samefile(path, "."):
        return os.path.normpath(path)
    return os.getcwd()


def write_from_template(name, srcdir, settings, header=""):
    """Replace each @x@ in the template."""
    template = os.path.join(srcdir, name + ".in")
    with open(template, encoding="utf-8") as file:
        text = file.read()
    text = re.sub("@([A-Za-z_]+)@", lambda match: settings[match.group(1)],
                  text)
    os.makedirs(os.path.dirname(name) or ".", exist_ok=True)
    with open(name, "w", encoding="utf-8") as file:
        file.write(header + text)
    if name != "Makefile":
        os.chmod(name, 0o755)


def command_line(script, args):
    """Return the command that configures this directory again."""
    if not os.path.dirname(script):
        script = os.path.join(".", script)
    command = " ".join(map(shlex.quote, [script, *args]))
    if "\n" in command:
        raise Error("an argument or variable has a line break: " + command)
    return command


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
    settings = configure(arguments.values, host)
    settings.update({"prefix": prefix, "top_srcdir": top_srcdir,
                     "abs_top_srcdir": srcdir, "abs_top_builddir": builddir})
    log.write("\nSettings:\n")
    for name, value in sorted(settings.items()):
        log.write("  %s=%s\n" % (name, value))
    for name in FILES:
        host.say("creating " + name)
        write_from_template(name, srcdir, settings,
                            HEADER % command if name == "Makefile" else "")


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
