"""What does not work together. configure has the last word on this.

test_rules.py runs configure to check that it rejects the same settings.
"""

import os
import platform
import re
import shutil

from configure.errors import Error
from configure.settings import check_abi, default_abi

from .options import CPUS, OPTIONS

PROFILE = re.compile(r"(?:rvi\d+u(?:32|64)|rv[ab]\d+[us]64)$")
VERSION = re.compile(r"\d+p\d+$")

# The extensions to choose from. These are all standard ones that
# GCC 16 and binutils 2.47 know, but for the single letters, and for zvl*b.
EXTENSIONS = (
    ("Bit manipulation", (
        "zba", "zbb", "zbc", "zbs")),
    ("Integer and system", (
        "zicond", "zmmul", "zicsr", "zifencei", "zicntr", "zihpm",
        "zihintntl", "zihintpause", "zilsd")),
    ("Floating point", (
        "zfa", "zfh", "zfhmin", "zfbfmin", "zfinx", "zdinx", "zhinx",
        "zhinxmin")),
    ("Vector", (
        "zve32x", "zve32f", "zve64x", "zve64f", "zve64d", "zvfh", "zvfhmin",
        "zvfbfmin", "zvfbfwma", "zvbb", "zvbc")),
    ("Code size", (
        "zca", "zcb", "zcd", "zce", "zcf", "zcmp", "zcmt", "zclsd")),
    ("Atomics and memory", (
        "zaamo", "zalrsc", "zabha", "zacas", "zawrs", "za64rs", "za128rs",
        "ztso", "zic64b", "ziccamoa", "ziccif", "zicclsm", "ziccrse")),
    ("Caches", ("zicbom", "zicbop", "zicboz")),
    ("Control flow", ("zicfilp", "zicfiss", "zimop", "zcmop")),
    ("Cryptography", (
        "zbkb", "zbkc", "zbkx", "zk", "zkn", "zknd", "zkne", "zknh", "zkr",
        "zks", "zksed", "zksh", "zkt")),
    ("Vector cryptography", (
        "zvkb", "zvkg", "zvkn", "zvknc", "zvkned", "zvkng", "zvknha",
        "zvknhb", "zvks", "zvksc", "zvksed", "zvksg", "zvksh", "zvkt")),
    ("Hypervisor", (
        "sha", "shcounterenw", "shgatpa", "shtvala", "shvsatpa", "shvstvala",
        "shvstvecd")),
    ("Supervisor", (
        "ssaia", "ssccptr", "sscofpmf", "sscounterenw", "sscsrind",
        "ssdbltrp", "ssnpm", "sspm", "ssstateen", "ssstrict", "sstc",
        "sstvala", "sstvecd", "ssu64xl", "supm", "svade", "svadu", "svbare",
        "svinval", "svnapot", "svpbmt", "svvptc")),
    ("Machine", (
        "sdtrig", "smaia", "smcntrpmf", "smcsrind", "smdbltrp", "smepmp",
        "smmpm", "smnpm", "smrnmi", "smstateen")),
)
# Each one includes those before it, so only one is necessary.
VLENS = tuple("zvl%db" % 2 ** n for n in range(5, 17))
KNOWN = {name for _, names in EXTENSIONS for name in names}.union(VLENS)


def is_on(settings, name):
    return settings.get(name, "no") not in ("no", "")


def is_native(settings):
    return settings.get("target") == "native"


def with_defaults(settings):
    """Return new settings with what the screens choose, unlike configure."""
    defaults = {"system_zlib": "no"}
    # The tools from pixi are only for these systems.
    if platform.system() == "Linux" and \
            platform.machine() in ("x86_64", "aarch64"):
        defaults["host_toolchain"] = "pixi"
    return dict(defaults, **settings)


def arch_of(settings):
    """Return the arch that configure uses."""
    return settings.get("arch") or CPUS.get(settings.get("cpu")) or "rv64gc"


def items(settings, name):
    """Return the items of an option that is a list."""
    if not is_on(settings, name):
        return []
    return [item for item in settings[name].split(OPTIONS[name].separator)
            if item]


def _own_host_compiler(settings):
    return any(is_on(settings, name) for name in (
        "host", "enable_host_gcc", "enable_host_static_libs"))


def _target_is(*targets):
    return lambda settings: settings.get("target") in targets


# Options that cannot be used, when, and why. A rule does not see options that
# the rules before it have turned off, so of two options that do not work
# together, the one that is not in a rule wins.
RULES = [
    (("prebuilt_toolchain", "host", "enable_multilib", "multilib_generator",
      "enable_llvm"), is_native, "not for a native build"),
    (("enable_bootstrap",), lambda s: not is_native(s),
     "only for a native build"),
    (("enable_multilib", "multilib_generator"),
     _target_is("musl", "uclibc", "picolibc"),
     "this C library is built for one arch only"),
    (("enable_llvm",), _target_is("uclibc", "picolibc"),
     "LLVM does not support this C library"),
    (("enable_libsanitizer",),
     lambda s: s.get("target") not in ("linux", "native"),
     "only for Linux with glibc"),
    (("components",),
     lambda s: not is_native(s) and not is_on(s, "prebuilt_toolchain"),
     "needs a toolchain to start from"),
    (("prebuilt_qemu",), lambda s: "qemu" in items(s, "components"),
     "QEMU is in the components to build"),
    (("enable_qemu_system",), lambda s: is_on(s, "prebuilt_qemu"),
     "does not build QEMU"),
    (("host", "enable_host_gcc", "enable_host_static_libs"),
     lambda s: is_on(s, "host_toolchain"), "not with the tools from pixi"),
    (("host_libs",), lambda s: is_on(s, "host_toolchain"),
     "always static with the tools from pixi"),
    (("host_libs",), _own_host_compiler,
     "not with your own host compiler or libraries"),
    (("host_libs_dir",),
     lambda s: s.get("host_libs") == "system" or _own_host_compiler(s),
     "only for static host libraries"),
]


def blocked(settings):
    """Return why options cannot be used now, for those that cannot."""
    reasons, left = {}, dict(settings)
    for names, applies, reason in RULES:
        if applies(left):
            for name in names:
                reasons.setdefault(name, reason)
                left.pop(name, None)
    return reasons


def usable(settings):
    """Return the settings without the options that cannot be used."""
    reasons = blocked(settings)
    return {name: value for name, value in settings.items()
            if name not in reasons}


def _can_write(path):
    while not os.path.exists(path) and path != os.path.dirname(path):
        path = os.path.dirname(path)
    return os.path.isdir(path) and os.access(path, os.W_OK)


def _is_inside(path, directory):
    path, directory = os.path.realpath(path), os.path.realpath(directory)
    return os.path.commonpath([path, directory]) == directory


def _has_program(directory, *names):
    return any(os.access(os.path.join(directory, "bin", name), os.X_OK)
               for name in names)


def _errors(settings, machine):
    """What configure rejects, other than options that do not fit together."""
    arch = settings["arch"] if "arch" in settings else arch_of(settings)
    if is_native(settings) and not machine.startswith("riscv"):
        yield "target", "A native build needs a RISC-V machine"
    if PROFILE.match(arch.split("_")[0]):
        try:
            check_abi(arch, settings.get("abi") or default_abi(arch))
        except Error:
            yield "abi", "The ABI %s does not fit the profile" % \
                settings["abi"]
    elif not re.match("rv(32|64)[a-z]", arch):
        yield "arch", "This is not an arch string: " + (arch or "(empty)")

    prebuilt = settings.get("prebuilt_toolchain")
    components = items(settings, "components")
    if is_on(settings, "prebuilt_toolchain"):
        if not os.path.isdir(prebuilt):
            yield "prebuilt_toolchain", "Not a directory: " + prebuilt
        elif _is_inside(settings.get("prefix", "/usr/local"), prebuilt):
            yield "prefix", "This must be outside the toolchain to start from"
        if not components:
            yield "components", "Choose what to build"
    known = ("binutils", "gcc", "gdb") if is_native(settings) else tuple(
        name for name, _ in OPTIONS["components"].choices)
    for name in components:
        if name not in known:
            yield "components", "Cannot build this component: " + name
        elif name == "llvm" and settings.get("target") in (
                "uclibc", "picolibc"):
            yield "components", "LLVM does not support this C library"

    for name, programs in (
            ("prebuilt_qemu", ("qemu-riscv64", "qemu-riscv32")),
            ("prebuilt_dejagnu", ("runtest",))):
        if is_on(settings, name) and \
                not _has_program(settings[name], *programs):
            yield name, "No bin/%s in %s" % (" or bin/".join(programs),
                                             settings[name])
    if is_on(settings, "host_toolchain") and not shutil.which("pixi"):
        yield "host_toolchain", "pixi is not installed. Get it from " \
            "https://pixi.sh, or use the tools of this machine"


def _letters(base):
    """Return the single letter extensions of the first part of an arch."""
    if PROFILE.match(base):
        return "i" if base.startswith("rvi") else \
            "imafdcv" if base.startswith("rva23") else "imafdc"
    return base[4:].replace("g", "imafd")


def _arch_warnings(arch):
    """What GCC or the assembler rejects later."""
    base, names = split_arch(arch)
    names = [VERSION.sub("", name) for name in names]
    letters = set(_letters(base)).union(n for n in names if len(n) == 1)

    def used(*which):
        return ", ".join(name for name in names if name in which)

    has_vector = "v" in letters or any(
        name.startswith("zv") and name not in VLENS + ("zvkt",)
        for name in names)
    vlen = vlen_of(names)
    if vlen and not has_vector:
        yield vlen + " needs v or one of zve*"
    if vlen and VLENS.index(vlen) > VLENS.index("zvl4096b"):
        yield "GCC 16 does not support more than zvl4096b"
    in_x = used("zfinx", "zdinx", "zhinx", "zhinxmin")
    if in_x and "f" in letters:
        yield "Not together with f: " + in_x
    push = used("zce", "zcmp", "zcmt")
    if push and {"c", "d"} <= letters:
        yield "Not together with c and d: " + push
    only_32 = used("zilsd", "zclsd", "zcf")
    if only_32 and "32" not in base:
        yield "Only for rv32: " + only_32
    only_64 = used("smmpm", "smnpm", "ssnpm", "sspm", "supm")
    if only_64 and "32" in base:
        yield "Only for rv64: " + only_64


def _warnings(settings):
    """What configure takes, but what the user may not want."""
    arch = arch_of(settings)
    abi = settings.get("abi", "")
    prefix = settings.get("prefix", "/usr/local")
    if not _can_write(prefix):
        yield "prefix", "You cannot write to " + prefix
    for text in _arch_warnings(arch):
        yield "arch", text
    unknown = [name for name in split_arch(settings.get("arch", ""))[1]
               if len(name) > 1 and VERSION.sub("", name) not in KNOWN]
    if unknown:
        yield "arch", "Not in the list below, so check that GCC knows: " + \
            ", ".join(unknown)
    if abi and ("32" in arch.split("_")[0]) != abi.startswith("ilp32"):
        yield "abi", "The ABI %s does not fit the arch %s" % (abi, arch)
    if is_on(settings, "enable_libsanitizer") and arch.startswith("rv32"):
        yield "enable_libsanitizer", "The sanitizers only support rv64"
    if is_on(settings, "multilib_generator") and \
            settings.get("target", "newlib") != "newlib":
        yield "multilib_generator", "Your own multilib set is only for newlib"
    for name, option in OPTIONS.items():
        if name.startswith("src.") and is_on(settings, name) and \
                not os.path.isdir(settings[name]):
            yield name, "%s: not a directory: %s" % (option.label,
                                                     settings[name])


def problems(settings, machine=platform.machine()):
    """Return (is an error, option, text) for what the user must look at."""
    reasons, left = blocked(settings), usable(settings)
    return [(True,) + found for found in _errors(left, machine)] + \
        [(False,) + found for found in _warnings(left)] + \
        [(False, name, "Left out: %s (%s)" % (OPTIONS[name].label, reason))
         for name, reason in reasons.items() if is_on(settings, name)]


def split_arch(arch):
    base, *names = arch.split("_")
    return base, [name for name in names if name]


def vlen_of(names):
    """Return the longest zvl*b, or nothing."""
    return max((name for name in names if name in VLENS), key=VLENS.index,
               default="")


def switch_vlen(arch, vlen):
    """Return the arch string with this zvl*b only, or without any."""
    base, names = split_arch(arch)
    arch = "_".join([base] + [name for name in names
                              if VERSION.sub("", name) not in VLENS])
    return switch_extension(arch, vlen, True) if vlen else arch


def _order(name):
    """The order of the ISA manual: Z, by the letter after it, S, then X."""
    letters = "imafdqlcbkjtpvnh"
    return ("zsx".find(name[0]),
            letters.find(name[1:2]) if name[0] == "z" else 0, name)


def switch_extension(arch, name, on):
    """Return the arch string with or without an extension."""
    base, names = split_arch(arch)
    names = [n for n in names if VERSION.sub("", n) != name]
    if on:
        after = [i for i, n in enumerate(names) if _order(n) > _order(name)]
        names.insert(after[0] if after else len(names), name)
    return "_".join([base] + names)
