"""Command line of riscv-exec."""

import os
import sys

from . import backends, isa
from .elf import read_elf
from .errors import (
    EXIT_CANNOT_RUN,
    EXIT_NOT_FOUND,
    Error,
    NotRiscvError,
)


class Options:
    """Default options.  The parser is slow to load, so most runs skip it."""

    def __init__(self, backend):
        self.backend = backend
        self.simulator_dir = os.environ.get("RISCV_EXEC_SIMULATOR_DIR")
        self.arch = None
        self.fallback_arch = None
        self.zicclsm = True
        self.cpu = None
        self.sysroot = None
        self.gdb = None
        self.strace = False
        self.plugin = []
        self.wq = []
        self.env = []
        self.unset_env = []
        self.clear_env = False
        self.timeout = None
        self.strict = False
        self.print_cmd = False
        self.glibc_wrapper = False


def parse_command_line(argv, default_backend):
    """Return the Options and the command to run."""
    options = Options(os.environ.get("RISCV_EXEC_BACKEND", default_backend))
    extra = os.environ.get("RISCV_EXEC_ARGS")
    if extra:
        import shlex
        argv = shlex.split(extra) + argv
    if not argv or argv[0].startswith("-"):
        from .parser import parse
        argv = parse(argv, options)
    return options, argv


def split_env_command(command, options):
    """Handle the "env" that glibc puts in front of a test program."""
    if command[0] != "env":
        return command
    pos = 1
    while pos < len(command):
        word = command[pos]
        if word == "-i":
            options.clear_env = True
        elif word == "-u":
            pos += 1
            options.unset_env += command[pos:pos + 1]
        elif "=" in word and not word.startswith("-"):
            options.env.append(word)
        else:
            break
        pos += 1
    if pos >= len(command):
        raise Error("no program after 'env'")
    return command[pos:]


def build_command(command, options):
    """Return the command that runs COMMAND, with a path as first item."""
    if options.backend not in backends.NAMES:
        raise Error("unknown backend '%s'" % options.backend)
    if options.glibc_wrapper:
        command = split_env_command(command, options)
    if options.sysroot is None:
        # The glibc tests use the new libraries, and QEMU's redirection of
        # paths to the sysroot breaks some of them.  "/" turns it off.
        options.sysroot = ("/" if options.glibc_wrapper
                           else os.environ.get("RISC_V_SYSROOT"))
    program, args = command[0], command[1:]
    try:
        elf = read_elf(program)
    except Error as error:
        # The glibc tests also run host tools, such as cp, in this way.
        if options.glibc_wrapper and (isinstance(error, NotRiscvError)
                                      or error.code == EXIT_NOT_FOUND):
            return host_command(command, options)
        raise

    arch = options.arch or elf.arch or options.fallback_arch
    program_isa = None
    if arch:
        program_isa = isa.parse(arch)
        if program_isa.xlen != elf.xlen:
            raise Error("%s: arch '%s' does not match an ELF%d file"
                        % (program, arch, elf.xlen), EXIT_CANNOT_RUN)
        if options.zicclsm and "zicclsm" not in program_isa.extensions:
            program_isa.extensions.append("zicclsm")
    elif not options.cpu and options.backend != "native":
        raise Error("%s: no arch attribute, use --arch" % program,
                    EXIT_CANNOT_RUN)

    backend = backends.load(options.backend)
    unset = Options(None)
    for name in ("cpu", "env", "gdb", "plugin", "strace", "wq"):
        if (getattr(options, name) != getattr(unset, name)
                and name not in backend.OPTIONS):
            raise Error("the %s backend does not support --%s"
                        % (options.backend, name))
    return backend.build_command(program, args, elf, program_isa, options)


def host_command(command, options):
    from . import extensions, target_env
    target_env.apply(options)
    program = command[0]
    path = (program if os.path.dirname(program)
            else extensions.find_program(program))
    if not path or not os.path.exists(path):
        raise Error("%s: not found" % program, EXIT_NOT_FOUND)
    return [path] + command[1:]


def undo_python_changes():
    """Give the program the environment and signals that we were given."""
    import _signal
    # Python ignores these two.
    _signal.signal(_signal.SIGPIPE, _signal.SIG_DFL)
    _signal.signal(_signal.SIGXFSZ, _signal.SIG_DFL)
    # Python sets LC_CTYPE when the locale is C (PEP 538).
    if os.environ.get("LC_CTYPE") in ("C.UTF-8", "C.utf8", "UTF-8"):
        try:
            with open("/proc/self/environ", "rb") as file:
                original = file.read().split(b"\0")
        except OSError:
            return
        if not any(item.startswith(b"LC_CTYPE=") for item in original):
            del os.environ["LC_CTYPE"]


def keep_terminal_open():
    """Leave the simulator one more descriptor of the terminal.

    newlib closes stdout before it exits.  Without this, that closes the
    terminal, and DejaGnu then kills the simulator with SIGHUP.
    """
    for number in (1, 2, 0):
        if os.isatty(number):
            os.set_inheritable(os.dup(number), True)
            return


def main(argv=None, backend="qemu"):
    """Run the program.  Does not return."""
    try:
        undo_python_changes()
        options, command = parse_command_line(
            sys.argv[1:] if argv is None else argv, backend)
        command = build_command(command, options)
        if options.print_cmd:
            import shlex
            print(" ".join(map(shlex.quote, command)))
            sys.exit(0)
        if options.timeout:
            from .timeout import run
            run(command, options.timeout)
        keep_terminal_open()
        try:
            os.execv(command[0], command)
        except OSError as error:
            raise Error("%s: %s" % (command[0], error.strerror),
                        EXIT_CANNOT_RUN) from None
    except Error as error:
        print("riscv-exec: %s" % error, file=sys.stderr)
        sys.exit(error.code)
