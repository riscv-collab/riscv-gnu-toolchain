"""Parse RISC-V arch strings."""

import re

from .errors import Error

_RVA20U64 = "rv64imafdc_zicsr_zicntr_ziccif_ziccrse_ziccamoa_zicclsm_za128rs"
_RVB_COMMON = ("_zicsr_zicntr_zihpm_ziccif_ziccrse_ziccamoa_zicclsm_zic64b"
               "_za64rs_zihintpause_zba_zbb_zbs_zicbom_zicbop_zicboz_zkt")
_RV23_COMMON = "_zihintntl_zicond_zimop_zcmop_zcb_zfa_zawrs"

# Only user mode matters here, so there are no S profiles.
PROFILES = {
    "rvi20u32": "rv32i",
    "rvi20u64": "rv64i",
    "rva20u64": _RVA20U64,
    "rva22u64": "rv64imafdc" + _RVB_COMMON + "_zfhmin",
    "rva23u64": "rv64imafdcbv" + _RVB_COMMON + _RV23_COMMON
                + "_zfhmin_zvfhmin_zvbb_zvkt_supm",
    "rvb23u64": "rv64imafdcb" + _RVB_COMMON + _RV23_COMMON,
}

# These add no instruction, so a simulator that does not know them can still
# run the program.
NO_INSTRUCTIONS = {"za128rs", "za64rs", "zic64b", "ziccamoa", "ziccif",
                   "zicclsm", "ziccrse", "zkt", "zvkt"}

_LETTER = re.compile(r"([a-z])(\d+(?:p\d+)?)?")
_NAME = re.compile(r"([a-z][a-z0-9]*?)(\d+(?:p\d+)?)?$")


class Isa:
    """XLEN, base ("i" or "e") and the other extensions, in string order."""

    def __init__(self, xlen, base, extensions):
        self.xlen = xlen
        self.base = base
        self.extensions = extensions

    @property
    def vlen(self):
        """The smallest VLEN that the arch string allows, 0 if no vector."""
        vlen = 0
        for name in self.extensions:
            if name == "v":
                vlen = max(vlen, 128)
            elif re.match(r"zvl\d+b$|zve\d+[xfd]$", name):
                vlen = max(vlen, int(name[3:-1]))
        return vlen

    @property
    def elen(self):
        """ELEN, 0 if no vector."""
        if any(n == "v" or n.startswith("zve64") for n in self.extensions):
            return 64
        return 32 if self.vlen else 0

    def split(self, supported):
        """Split the extensions into those in SUPPORTED and the missing ones.

        Extensions that a user mode program can do without are in neither.
        """
        known = [n for n in self.extensions if n in supported]
        missing = [n for n in self.extensions
                   if n not in supported and n not in NO_INSTRUCTIONS
                   and not is_privileged(n) and not n.startswith("zvl")]
        return known, missing


def is_privileged(name):
    """Tell if NAME is a supervisor, hypervisor or machine extension."""
    return name[0] in "sh"


def parse(arch):
    """Return the Isa for ARCH, an arch string or a profile."""
    text = arch.lower()
    profile, sep, rest = text.partition("_")
    if profile in PROFILES:
        text = PROFILES[profile] + sep + rest

    match = re.match(r"rv(32|64)([ieg])(\d+(?:p\d+)?)?", text)
    if not match:
        raise Error("bad arch string '%s'" % arch)
    xlen, base, version = match.groups()
    names = []
    if base == "g":
        base = "i"
        names += ["m", "a", "f", "d", "zicsr", "zifencei"]
    elif version and version.startswith("2p0") and base == "i":
        # Version 2.0 still had these two in the base.
        names += ["zicsr", "zifencei"]

    for token in text[match.end():].split("_"):
        pos = 0
        while pos < len(token):
            multi = token[pos] in "zsx"
            found = (_NAME if multi else _LETTER).match(token, pos)
            if not found:
                raise Error("bad arch string '%s'" % arch)
            names.append(found.group(1))
            pos = found.end()
    if "f" in names:
        names.append("zicsr")
    # A dict keeps the order and drops repeated names.
    return Isa(int(xlen), base, list(dict.fromkeys(names)))
