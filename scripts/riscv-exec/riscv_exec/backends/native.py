"""Run the program directly, on a RISC-V host."""

import os

from .. import target_env

OPTIONS = {"env"}


def build_command(program, args, elf, isa, options):
    target_env.apply(options)
    # Do not search PATH, the same as the simulators.
    if not os.path.dirname(program):
        program = os.path.join(".", program)
    return [program] + args
