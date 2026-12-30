"""The command line of configure-tui."""

import os
import shlex
import sys

from configure.errors import Error

from .config_file import read_build, read_file, write_file
from .options import from_args, merge, to_args

USAGE = """\
usage: configure-tui [SOURCE] ACTION... [CONFIGURE OPTION]...

Run configure with the settings of a file. SOURCE is a JSON5 file, or a build
directory, for the settings that it has now. Options of configure, such as
--with-arch=rv64gcv, come on top of these settings.

Actions:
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
    if not actions:
        raise Error("nothing to do: use --print, --save or --run")
    return source, actions, options


def warn_old_steps(args):
    """make does not look at the options of the steps that it has done."""
    if not os.path.isdir("stamps") or not os.listdir("stamps"):
        return
    try:
        same = to_args(read_build(".")) == args
    except Error:
        same = False
    if not same:
        print("configure-tui: warning: the settings of this build directory "
              "change, but make\ndoes not build finished steps again. Run "
              "\"make clean\" to build all with the new settings.",
              file=sys.stderr)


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
        args = to_args(settings)
        configure = os.path.join(
            "." if os.path.realpath(".") == root else root, "configure")
        if "--save" in actions:
            write_file(actions["--save"], settings)
        if "--print" in actions:
            print(" ".join(map(shlex.quote, [configure] + args)))
        if "--run" in actions:
            warn_old_steps(args)
            sys.stdout.flush()
            sys.stderr.flush()
            os.execv(configure, [configure] + args)
    except Error as error:
        print("configure-tui: error: %s" % error, file=sys.stderr)
        return 1
    return 0
