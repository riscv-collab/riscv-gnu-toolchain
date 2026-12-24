"""QEMU user mode emulation."""

import os

from .. import extensions, target_env
from ..errors import EXIT_CANNOT_RUN, Error
from ..report import missing_extensions

OPTIONS = {"cpu", "env", "gdb", "plugin", "strace", "sysroot", "wq"}

# The host loader and QEMU itself read these.
_HOST_PREFIXES = ("LD_", "GLIBC_TUNABLES", "QEMU_")


def build_command(program, args, elf, isa, options):
    if elf.big_endian:
        raise Error("%s: QEMU cannot run big-endian programs" % program,
                    EXIT_CANNOT_RUN)
    qemu = extensions.find_simulator("qemu-riscv%d" % elf.xlen, options)

    cpu = options.cpu or cpu_option(isa, extensions.load("qemu", qemu),
                                    options)
    # Some C libraries reject the release of an old host kernel.
    command = [qemu, "-r", "5.10", "-cpu", cpu]
    if options.sysroot:
        command += ["-L", options.sysroot]
    if options.gdb:
        command += ["-g", options.gdb]
    if options.strace:
        command.append("-strace")
    for plugin in options.plugin:
        command += ["-plugin", plugin]
    command += _env_options(options)
    command += options.wq
    return command + [program] + args


def cpu_option(isa, supported, options):
    """Return the -cpu value for ISA."""
    known, missing = isa.split(supported)
    missing_extensions("QEMU", missing, options.strict)

    cpu = ["rv%d%s" % (isa.xlen, isa.base)]
    if isa.vlen:
        cpu.append("vlen=%d" % isa.vlen)
        # QEMU's default ELEN is 64, too much for Zve32*.
        if isa.elen < 64:
            cpu.append("elen=%d" % isa.elen)
        # Fill agnostic elements with ones, to find more bugs.
        cpu += ["rvv_ta_all_1s=true", "rvv_ma_all_1s=true"]
    if "zicfiss" in known:
        # QEMU wants S mode for shadow stacks, even in user mode emulation.
        cpu += ["u=true", "s=true"]
    cpu += [name + "=true" for name in known]
    return ",".join(cpu)


def _env_options(options):
    changes = target_env.changes(options)
    command = []
    unset = [name for name, value in changes.items()
             if value is None and name in os.environ]
    if unset:
        command += ["-U", ",".join(unset)]
    for name, value in changes.items():
        if value is None:
            continue
        # -E splits its value at commas, so use it only where it is needed.
        if name.startswith(_HOST_PREFIXES) and "," not in value:
            command += ["-E", "%s=%s" % (name, value)]
        else:
            os.environ[name] = value
    return command
