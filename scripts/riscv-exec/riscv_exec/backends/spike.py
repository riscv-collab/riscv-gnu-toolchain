"""Spike with the proxy kernel, for bare-metal programs."""

import os

from .. import extensions
from ..errors import EXIT_CANNOT_RUN, Error
from ..report import missing_extensions

OPTIONS = {"cpu"}

# Spike wants the single letters in this order.
_LETTERS = "mafdqcbpv"


def build_command(program, args, elf, isa, options):
    if elf.big_endian:
        raise Error("%s: spike cannot run big-endian programs" % program,
                    EXIT_CANNOT_RUN)
    spike = extensions.find_simulator("spike", options)

    # Without PK_PATH, spike looks for the name in its own directories.
    kernel = os.path.join(os.environ.get("PK_PATH", ""), "pk%d" % elf.xlen)
    string = options.cpu or isa_option(isa, extensions.load("spike", spike),
                                       options)
    return [spike, "--isa=" + string, kernel, program] + args


def isa_option(isa, supported, options):
    """Return the --isa value for ISA."""
    # Spike knows every Zve* and takes VLEN from Zvl*.
    supported = supported | {n for n in isa.extensions if n.startswith("zve")}
    known, missing = isa.split(supported)
    missing_extensions("spike", missing, options.strict)

    letters = sorted((n for n in known if len(n) == 1), key=_LETTERS.index)
    names = [n for n in known if len(n) > 1]
    if isa.vlen:
        names.append("zvl%db" % isa.vlen)
    base = "rv%d%s%s" % (isa.xlen, isa.base, "".join(letters))
    return "_".join([base] + names)
