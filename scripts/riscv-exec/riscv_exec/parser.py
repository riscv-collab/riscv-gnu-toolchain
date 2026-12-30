"""Parse the options in front of the program."""

import argparse
import sys

from .backends import NAMES
from .errors import EXIT_FAILURE

DESCRIPTION = """\
Run a RISC-V program.  The CPU has the extensions that the ELF attributes of
the program list."""

EPILOG = """\
environment:
  RISCV_EXEC_ARGS           more options, put in front of the others
  RISCV_EXEC_BACKEND        default of --backend
  RISCV_EXEC_SIMULATOR_DIR  default of --simulator-dir
  RISC_V_SYSROOT            default of --sysroot
  PK_PATH                   directory of pk32 and pk64, for spike

The exit code is that of the program, or 124 after a timeout, 125 for a bad
option, 126 if the program cannot run and 127 if a file is not found."""


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(EXIT_FAILURE, "riscv-exec: %s\n" % message)

    def _parse_optional(self, arg_string):
        # Before Python 3.8, allow_abbrev=False also turns off -Wq,ARG.
        if sys.version_info < (3, 8) and arg_string[:2] == "-W" != arg_string:
            return self._option_string_actions["-W"], "-W", arg_string[2:]
        return super()._parse_optional(arg_string)


def _wrapper_option(text):
    kind, sep, value = text.partition(",")
    if kind != "q" or not sep:
        raise argparse.ArgumentTypeError("only -Wq,ARG is supported")
    return value


def _seconds(text):
    try:
        value = float(text)
    except ValueError:
        value = 0
    if not 0 < value < float("inf"):
        raise argparse.ArgumentTypeError("'%s' is not a time" % text)
    return value


def _assignment(text):
    if not text.partition("=")[0] or "=" not in text:
        raise argparse.ArgumentTypeError("'%s' is not VAR=VALUE" % text)
    return text


def parse(argv, options):
    """Store the options in OPTIONS and return the command to run."""
    parser = _Parser(
        prog="riscv-exec", description=DESCRIPTION, epilog=EPILOG,
        usage="%(prog)s [options] PROGRAM [ARG ...]", allow_abbrev=False,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    add = parser.add_argument
    add("--backend", choices=NAMES, help="how to run it (default: qemu)")
    add("--simulator-dir", metavar="DIR",
        help="where QEMU or spike is (default: search PATH)")
    add("--arch", help="use this arch string or profile, not the ELF one")
    add("--fallback-arch", metavar="ARCH",
        help="use this arch string or profile if the ELF file has none")
    add("--no-zicclsm", dest="zicclsm", action="store_false",
        help="do not add Zicclsm (misaligned accesses) to the arch string")
    add("--cpu", help="use this QEMU -cpu or spike --isa value as it is")
    add("--sysroot", metavar="DIR", help="where the target libraries are")
    add("--timeout", type=_seconds, metavar="SECONDS",
        help="stop the program after this time")
    add("--gdb", metavar="PORT", help="wait for GDB on this port")
    add("--strace", action="store_true", help="log the system calls")
    add("--plugin", action="append", metavar="FILE[,ARG=VALUE]",
        help="load a QEMU plugin; can be repeated")
    add("--env", action="append", type=_assignment, metavar="VAR=VALUE",
        help="set a variable for the program only; can be repeated")
    add("--strict", action="store_true",
        help="fail if the simulator does not support an extension")
    add("--print-cmd", action="store_true",
        help="print the command, do not run it")
    add("--glibc-wrapper", action="store_true",
        help="act as the test-wrapper of the glibc testsuite")
    add("-W", dest="wq", action="append", type=_wrapper_option,
        metavar="q,ARG", help="pass ARG to QEMU")
    add("command", nargs=argparse.REMAINDER, help=argparse.SUPPRESS)
    parser.parse_args(argv, options)
    command = options.command
    if command[:1] == ["--"]:
        command = command[1:]
    if not command:
        parser.error("no program to run")
    return command
