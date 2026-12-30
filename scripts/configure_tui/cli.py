"""The command line of configure-tui."""

import os
import sys

from configure.errors import Error

from .command import configure_command, has_old_steps, quote
from .config_file import read_build, read_file, write_file
from .options import from_args, merge
from .textual_setup import need_textual

USAGE = """\
usage: configure-tui [SOURCE] [ACTION]... [CONFIGURE OPTION]...

Choose the options of configure on screens, and run it in the current
directory. SOURCE is a JSON5 file, or a build directory, for the settings that
it has now. Options of configure, such as --with-arch=rv64gcv, come on top of
these settings.

With an action, there are no screens:
  --print      print the configure command
  --save FILE  write the settings to a new JSON5 file
  --run        run configure in the current directory
"""


def parse(argv):
    """Return the source, the actions, and the options of configure."""
    argv = list(argv)
    source, actions, options = None, {}, []
    if argv and not argv[0].startswith("-") and "=" not in argv[0]:
        source = argv.pop(0)
    while argv:
        arg = argv.pop(0)
        if arg in ("--print", "--run"):
            actions[arg] = True
        elif arg == "--save" and argv:
            actions[arg] = argv.pop(0)
        elif arg.startswith("--save="):
            actions["--save"] = arg[len("--save="):]
        elif arg == "--save":
            raise Error("--save needs a file")
        else:
            options.append(arg)
    return source, actions, options


def use_screens(root, argv, settings):
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise Error("the screens need a terminal. Without one, use --print, "
                    "--save or --run")
    need_textual(os.path.join(root, "configure-tui"), argv)
    from .screens import ConfigureApp
    result = ConfigureApp(root, settings).run()
    if result is None:
        return
    run, command = result
    print(command)
    if run:
        sys.stdout.flush()
        os.execv("/bin/sh", ["sh", "-c", command])


def main(root, argv):
    if "-h" in argv or "--help" in argv:
        print(USAGE, end="")
        return 0
    try:
        source, actions, options = parse(argv)
        settings = {}
        if source is not None:
            settings = (read_build if os.path.isdir(source)
                        else read_file)(source)
        settings = merge(settings, from_args(options, os.getcwd()))
        if not actions:
            use_screens(root, argv, settings)
        if "--save" in actions:
            write_file(actions["--save"], settings)
        command = configure_command(root, settings)
        if "--print" in actions:
            print(quote(command))
        if "--run" in actions:
            if has_old_steps(settings):
                print("configure-tui: warning: the settings of this build "
                      "directory change, but make\ndoes not build finished "
                      "steps again. Run \"make clean\" to build all with the "
                      "new settings.", file=sys.stderr)
            sys.stdout.flush()
            sys.stderr.flush()
            os.execv(command[0], command)
    except Error as error:
        print("configure-tui: error: %s" % error, file=sys.stderr)
        return 1
    return 0
