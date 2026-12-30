"""Turn the options into the settings of the build."""

import os
import re
import shutil

from .errors import Error
from .options import OPTIONS

# When more than one is enabled, the first one in this list counts.
TARGETS = ("linux", "musl", "uclibc", "picolibc", "newlib")

STANDARD_MULTILIBS = {
    "glibc": "rv32imac-ilp32 rv32gc-ilp32d rv64imac-lp64 rv64gc-lp64d",
    "newlib": "rv32i-ilp32 rv32iac-ilp32 rv32im-ilp32 rv32imac-ilp32 "
              "rv32imafc-ilp32f rv64imac-lp64 rv64gc-lp64d",
}

PROFILE_ABIS = {"32": ("ilp32", "ilp32f", "ilp32d"),
                "64": ("lp64", "lp64f", "lp64d")}


def is_set(value):
    """For an option with a value: tell if it is given and not turned off."""
    return value not in (None, "no")


def default_abi(arch):
    """Return the ABI that fits best to the arch string or profile."""
    base = arch.split("_")[0]
    if re.match(r"rvi.*u32$", base):
        return "ilp32"
    if re.match(r"rvi.*u64$", base):
        return "lp64"
    if re.match(r"rv[ab].*[us]64$", base):
        return "lp64d"
    for pattern, abi in (("rv64(g|.*d)", "lp64d"), ("rv64.*f", "lp64f"),
                         ("rv64", "lp64"), ("rv32e", "ilp32e"),
                         ("rv32(g|.*d)", "ilp32d"), ("rv32.*f", "ilp32f"),
                         ("rv32", "ilp32")):
        if re.search(pattern, arch):
            return abi
    raise Error("unknown arch: " + arch)


def check_abi(arch, abi):
    """Check the ABI for a profile. GCC does this for the other arches."""
    profile = arch.split("_")[0]
    match = re.match(r"rv(?:i.*u|[ab].*[us])(32|64)$", profile)
    if match and abi not in PROFILE_ABIS[match.group(1)]:
        raise Error("the ABI %s does not work with the profile %s in "
                    "--with-arch=%s: use %s" % (
                        abi, profile, arch,
                        ", ".join(PROFILE_ABIS[match.group(1)])))


def find_fetcher(host):
    """Return the command that prints the file at a URL."""
    for name, options in (("curl", "-L -o - --ftp-pasv --retry 10"),
                          ("wget", "-O -"), ("ftp", "-o - -p")):
        path = host.find(name.upper(), [name])
        if path:
            return "%s %s" % (path, options)
    raise Error("curl, wget or ftp is needed")


def link_host_static_libs(host):
    """Make a directory with only the static libraries of the host, so that
    the linker cannot take the shared ones, and the options for GCC."""
    directory = os.path.join(host.env["PWD"], "host-static-libs")
    shutil.rmtree("host-static-libs", ignore_errors=True)
    os.mkdir("host-static-libs")
    flags = []
    for name in ("gmp", "mpfr", "mpc", "isl"):
        file = "lib%s.a" % name
        path = host.run(host.flags("CC") + ["--print-file-name=" + file])[1]
        path = path.strip()
        if os.path.isabs(path):
            os.symlink(path, os.path.join("host-static-libs", file))
            flags.append("HOST_STATIC_LIB_FLAGS += --with-%s-lib=%s\n" % (
                name, directory))
        else:
            host.warn("%s not found, %s will be linked dynamically" % (
                file, name))
    with open("host-static-libs/gcc-flags.mk", "w") as output:
        output.writelines(flags)
    return directory


def configure(options, host):
    """Check the options and the host, and return the settings.

    OPTIONS is the values of an Arguments object.
    """
    def is_on(name):
        return options.get(name) == "yes"

    def either(name, yes, no):
        return yes if is_on(name) else no

    target = next((name for name in TARGETS if is_on("enable_" + name)),
                  "newlib")
    settings = {"default_target": target}

    arch = options.get("with_arch", "rv64gc")
    if not arch:
        # Do not build for another arch when a variable of a script is empty.
        raise Error("--with-arch needs an ISA string or a profile")
    abi = options.get("with_abi") or default_abi(arch)
    check_abi(arch, abi)
    endian = options.get("with_endian") or "little"
    settings.update({
        "WITH_ARCH": "--with-arch=" + arch,
        "WITH_ABI": "--with-abi=" + abi,
        "WITH_TUNE": "", "WITH_ISA_SPEC": "--with-isa-spec=" + (
            options.get("with_isa_spec") or "20191213"),
        "WITH_SIM": options.get("with_sim") or "qemu",
        "WITH_LANGUAGES": options.get("with_languages") or "",
        "endian": endian})
    if is_set(options.get("with_tune")):
        settings["WITH_TUNE"] = "--with-tune=" + options["with_tune"]

    generator = options.get("with_multilib_generator")
    multilib = is_on("enable_multilib")
    if multilib or is_set(generator):
        if target in ("musl", "uclibc", "picolibc"):
            # They build GCC and the library for one arch only.
            raise Error("multilib is not supported for the %s toolchain"
                        % target)
        settings["multilib_flags"] = "--enable-multilib"
    else:
        settings["multilib_flags"] = "--disable-multilib"
    settings["multilib_gen"] = generator if is_set(generator) else ""
    extra = options.get("with_extra_multilib_test")
    settings["extra_multilib_test"] = extra if is_set(extra) else ""
    for libc, names in STANDARD_MULTILIBS.items():
        # There is no support for vectors on big-endian systems yet.
        if libc == "glibc" and endian == "little":
            names += " rv64gcv-lp64d"
        settings[libc + "_multilib_names"] = \
            names if multilib else "%s-%s" % (arch, abi)

    # FIXME: the self-tests of stage 1 fail for big-endian without RVV.
    settings["gcc_checking"] = \
        "--enable-checking=no --disable-stage1-checking" \
        if endian == "big" else either(
            "enable_gcc_checking", "--enable-checking", "")
    cmodel = options.get("with_cmodel")
    cmodel = "-mcmodel=" + (cmodel if is_set(cmodel) else "medlow")
    settings["cmodel"] = cmodel
    settings["gcc_with_specs"] = "--with-specs='%%{!mcmodel*:%s}'" % cmodel
    settings["target_cflags"] = options.get("with_target_cflags") or ""
    settings["target_cxxflags"] = options.get("with_target_cxxflags") or ""

    if is_on("enable_llvm") and target in ("uclibc", "picolibc"):
        # There is no build of the Clang runtimes for them.
        raise Error("LLVM is not supported for the %s toolchain" % target)
    for name in ("enable_default_pie", "enable_llvm", "enable_host_gcc",
                 "enable_libsanitizer"):
        settings[name] = OPTIONS[name].on if is_on(name) else \
            OPTIONS[name].on.replace("--enable", "--disable")
    settings["enable_gdb"] = "--disable-gdb" \
        if options.get("enable_gdb") == "no" else "--enable-gdb"
    settings["debug_info"] = either("enable_debug_info", "-g", "")
    settings["install_target"] = either("enable_strip", "install-strip",
                                        "install")
    settings["enable_strip_qemu"] = either("enable_strip", "-Dstrip=true", "")
    settings["qemu_targets"] = "riscv64-linux-user,riscv32-linux-user" + \
        either("enable_qemu_system", ",riscv64-softmmu,riscv32-softmmu", "")

    settings["configure_host"] = "--host=" + options["with_host"] \
        if options.get("with_host") else ""
    settings["with_system_zlib"] = "--without-system-zlib" \
        if options.get("with_system_zlib") == "no" else "--with-system-zlib"
    settings["with_guile"] = "--with-guile=" + options["with_guile"] \
        if options.get("with_guile") else ""

    for name in OPTIONS:
        match = re.match("with_(.*)_src$", name)
        if match:
            submodule = {"uclibc": "uclibc-ng", "linux_headers":
                         "linux-headers/include"}.get(*[match.group(1)] * 2)
            settings[name] = options.get(name) or "$(srcdir)/" + submodule

    # The checks of the host come last, since they take longer.
    host.find_compiler()
    if not host.find("BASH", ["bash"]):
        raise Error("bash is needed")
    for variable, names in (("GAWK", ["gawk", "awk"]),
                            ("GSED", ["gsed", "sed"])):
        settings[variable] = host.find(variable, names, is_gnu=True)
        if not settings[variable]:
            raise Error("GNU %s is needed" % names[-1])
    settings["NEED_GCC_EXTERNAL_LIBRARIES"] = \
        "false" if host.has_libraries([
            ("gmp", "__gmpz_init"), ("mpfr", "mpfr_init"),
            ("mpc", "mpc_init2")]) else "true"
    settings["FETCHER"] = find_fetcher(host)
    settings["host_static_libs"] = "no"
    settings["host_static_lib_dir"] = ""
    if is_on("enable_host_static_libs"):
        settings["host_static_libs"] = "yes"
        settings["host_static_lib_dir"] = link_host_static_libs(host)
    return settings
