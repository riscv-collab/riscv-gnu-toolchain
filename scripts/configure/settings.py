"""Turn the options into the settings of the build."""

import hashlib
import os
import platform
import re
import shutil
import zlib
from collections import OrderedDict

from .defaults import use_cpu, use_native, use_prebuilt
from .errors import Error
from .options import OPTIONS

# When more than one is enabled, the first one in this list counts.
TARGETS = ("native", "linux", "musl", "uclibc", "picolibc", "newlib")

STANDARD_MULTILIBS = {
    "GLIBC": "rv32imac-ilp32 rv32gc-ilp32d rv64imac-lp64 rv64gc-lp64d",
    "NEWLIB": "rv32i-ilp32 rv32iac-ilp32 rv32im-ilp32 rv32imac-ilp32 "
              "rv32imafc-ilp32f rv64imac-lp64 rv64gc-lp64d",
}

PROFILE_ABIS = {"32": ("ilp32", "ilp32f", "ilp32d"),
                "64": ("lp64", "lp64f", "lp64d")}


HOST_TOOLS = OrderedDict([
    ("CXX", ["g++", "c++", "clang++"]), ("AR", ["ar"]), ("NM", ["nm"]),
    ("RANLIB", ["ranlib"]), ("STRIP", ["strip"])])


class Values(dict):
    """The values of the options that are given."""

    def is_on(self, name):
        return self.get(name) == "yes"

    def text(self, name, default=""):
        """The value of an option that is given and not turned off."""
        value = self.get(name)
        return default if value in (None, "no") else value

    def default_to(self, name, value):
        """Set an option that is not given."""
        if value and not self.get(name):
            self[name] = value

    def argument(self, name, default):
        """The argument that turns the option on or off."""
        return OPTIONS[name].argument(self.get(name) or default)


def default_abi(arch):
    """Return the ABI that fits best to the arch string or profile."""
    base = arch.split("_")[0]
    if re.match(r"rvi.*u32$", base):
        return "ilp32"
    if re.match(r"rvi.*u64$", base):
        return "lp64"
    if re.match(r"rv[ab].*[us]64$", base):
        return "lp64d"
    # Only the single letters count: zicond has a d too.
    letters = re.sub("_[zsx][^_]*", "", arch)
    for pattern, abi in (("rv64(g|.*d)", "lp64d"), ("rv64.*f", "lp64f"),
                         ("rv64", "lp64"), ("rv32e", "ilp32e"),
                         ("rv32(g|.*d)", "ilp32d"), ("rv32.*f", "ilp32f"),
                         ("rv32", "ilp32")):
        if re.search(pattern, letters):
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


def link_host_static_libs(host):
    """Make a directory with only the static libraries of the host, so that
    the linker cannot take the shared ones. Return the options for GCC."""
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
            flags.append("--with-%s-lib=%s" % (name, directory))
        else:
            host.warn("%s not found, %s will be linked dynamically" % (
                file, name))
    return " ".join(flags)


def target_settings(options, target, prebuilt_abi):
    """What the toolchain makes programs for."""
    arch = options.get("with_arch") or "rv64gc"
    abi = options.get("with_abi") or default_abi(arch)
    check_abi(arch, abi)
    endian = options.text("with_endian", "little")
    # A native GCC has the default of GCC.
    cmodel = options.text("with_cmodel",
                          "" if target == "native" else "medlow")
    tune = options.text("with_tune")
    isa_spec = options.text("with_isa_spec", "20191213")

    generator = options.text("with_multilib_generator")
    multilib = options.is_on("enable_multilib")
    if (multilib or generator) and target in ("musl", "uclibc", "picolibc"):
        # They build GCC and the library for one arch only.
        raise Error("multilib is not supported for the %s toolchain" % target)
    if prebuilt_abi not in ("", abi) and not multilib and not generator:
        raise Error("the prebuilt toolchain uses the ABI %s, not %s" % (
            prebuilt_abi, abi))
    multilibs = dict(STANDARD_MULTILIBS)
    if endian == "little":
        # There is no support for vectors on big-endian systems yet.
        multilibs["GLIBC"] += " rv64gcv-lp64d"
    if not multilib:
        multilibs = dict.fromkeys(multilibs, "%s-%s" % (arch, abi))
    build_names = multilibs["GLIBC"]
    if not multilib and len(arch) > 200:
        # The directories and stamps of glibc have these names. A file name
        # can have 255 characters at most, and a list of all extensions can
        # be longer.
        build_names = "long-arch-%d-%s" % (zlib.crc32(arch.encode()), abi)

    return [
        ("WITH_ARCH", "--with-arch=" + arch),
        ("WITH_ABI", "--with-abi=" + abi),
        ("WITH_TUNE", tune and "--with-tune=" + tune),
        ("WITH_ISA_SPEC", "--with-isa-spec=" + isa_spec),
        ("ENDIAN", endian),
        ("CMODEL", cmodel),
        ("GCC_WITH_SPECS", "--with-specs='%%{!mcmodel*:-mcmodel=%s}'"
                           % cmodel if cmodel else ""),
        ("TARGET_CFLAGS", options.text("with_target_cflags")),
        ("TARGET_CXXFLAGS", options.text("with_target_cxxflags")),
        ("MULTILIB_FLAGS", "--enable-multilib" if multilib or generator
                           else "--disable-multilib"),
        ("MULTILIB_GEN", generator),
        ("GLIBC_MULTILIB_NAMES", multilibs["GLIBC"]),
        ("GLIBC_BUILD_NAMES", build_names),
        ("NEWLIB_MULTILIB_NAMES", multilibs["NEWLIB"]),
        ("EXTRA_MULTILIB_TEST", options.text("with_extra_multilib_test")),
    ]


def component_settings(options, target):
    """What to build, and how."""
    if options.is_on("enable_llvm") and target in ("uclibc", "picolibc"):
        # There is no build of the Clang runtimes for them.
        raise Error("LLVM is not supported for the %s toolchain" % target)
    checking = ""
    if options.text("with_endian") == "big":
        # FIXME: the self-tests of stage 1 fail for big-endian without RVV.
        checking = "--enable-checking=no --disable-stage1-checking"
    elif options.is_on("enable_gcc_checking"):
        checking = "--enable-checking"
    qemu_targets = "riscv64-linux-user,riscv32-linux-user"
    if options.is_on("enable_qemu_system"):
        qemu_targets += ",riscv64-softmmu,riscv32-softmmu"
    if options.is_on("enable_bootstrap") and target != "native":
        raise Error("--enable-bootstrap needs --enable-native")
    host = options.text("with_host")
    guile = options.get("with_guile")

    return [
        ("DEFAULT_TARGET", target),
        ("SIM", options.text("with_sim", "qemu")),
        ("ENABLE_GDB", options.get("enable_gdb") or "yes"),
        ("ENABLE_LLVM", options.get("enable_llvm") or "no"),
        ("ENABLE_HOST_GCC", options.get("enable_host_gcc") or "no"),
        ("ENABLED_LANGUAGES", options.text("with_languages")),
        ("ENABLE_LIBSANITIZER", options.argument("enable_libsanitizer", "no")),
        ("ENABLE_DEFAULT_PIE", options.argument("enable_default_pie", "no")),
        ("ENABLE_BOOTSTRAP", options.argument("enable_bootstrap", "no")),
        ("GCC_CHECKING_FLAGS", checking),
        ("WITH_SYSTEM_ZLIB", options.argument("with_system_zlib", "yes")),
        ("WITH_GUILE", "--with-guile=" + guile if guile else ""),
        ("QEMU_TARGETS", qemu_targets),
        ("CONFIGURE_HOST", host and "--host=" + host),
        ("DEBUG_INFO", "-g" if options.is_on("enable_debug_info") else ""),
        ("INSTALL_TARGET", "install-strip" if options.is_on("enable_strip")
                           else "install"),
    ]


def find_programs(directory, names):
    """Return DIRECTORY/bin, which must have one of the programs."""
    path = os.path.abspath(os.path.join(directory, "bin"))
    if not any(os.access(os.path.join(path, name), os.X_OK)
               for name in names):
        raise Error("no %s in %s" % (
            " or ".join("bin/" + name for name in names), directory))
    return path


def test_settings(options, host, components):
    """The programs for the tests that are not built."""
    qemu = options.text("with_prebuilt_qemu")
    if qemu:
        qemu = os.path.realpath(
            find_programs(qemu, ("qemu-riscv64", "qemu-riscv32")))
        if options.is_on("enable_qemu_system"):
            raise Error("--enable-qemu-system does not work with "
                        "--with-prebuilt-qemu")
        if "qemu" in components:
            raise Error("--with-prebuilt-qemu does not work with qemu in "
                        "--with-components")
    dejagnu = options.text("with_prebuilt_dejagnu")
    if dejagnu:
        runtest = os.path.join(find_programs(dejagnu, ("runtest",)),
                               "runtest")
        # A directory with only runtest, because the other programs next to
        # it, such as those in /usr/bin, must not come first in PATH.
        dejagnu = os.path.join(host.env["PWD"], "prebuilt-dejagnu")
        shutil.rmtree(dejagnu, ignore_errors=True)
        os.mkdir(dejagnu)
        script = os.path.join(dejagnu, "runtest")
        with open(script, "w", encoding="utf-8") as file:
            file.write('#!/bin/sh\nexec "%s" "$@"\n' % runtest)
        os.chmod(script, 0o755)
    return [("PREBUILT_QEMU", qemu), ("PREBUILT_DEJAGNU", dejagnu)]


def source_settings(options, srcdir):
    """The directories of the sources."""
    submodules = {"uclibc": "uclibc-ng",
                  "linux_headers": "linux-headers/include"}
    for key in OPTIONS:
        match = re.match("with_(.*)_src$", key)
        if match:
            name = match.group(1)
            default = os.path.join(srcdir, submodules.get(name, name))
            yield name.upper() + "_SRCDIR", options.text(key, default)


def host_libs_dir(host, shared, srcdir, compiler):
    """Return the directory for the libraries of the host programs. A shared
    directory has one subdirectory for each compiler of the host and each
    version of the build scripts. compiler tells the compilers apart."""
    if not shared:
        return os.path.join(host.env["PWD"], "install-host-libs")
    key = hashlib.sha256((compiler + platform.machine()).encode())
    for name in ("build-steps/host_libs.py", "host-libs/wrap.sh"):
        with open(os.path.join(srcdir, "scripts", name), "rb") as file:
            key.update(file.read())
    return os.path.join(shared, key.hexdigest()[:16])


def describe_compiler(host, tools):
    """Return a text that is different for each compiler and C library."""
    return "".join(host.run(command)[1] for command in (
        ["echo", tools["CC"], tools["CXX"]],
        [*tools["CC"].split(), "--version"],
        [*tools["CXX"].split(), "--version"],
        ["getconf", "GNU_LIBC_VERSION"]))


def install_host_toolchain(host, srcdir, libs_dir):
    """Install the tools, and let the checks after this find them. Return the
    directories for PATH."""
    directory = os.path.join(host.env["PWD"], "host-toolchain")
    host.say("installing the host toolchain in " + directory)
    script = os.path.join(srcdir, "scripts/host-toolchain/setup.sh")
    if host.call([script, directory, libs_dir]) != 0:
        raise Error("could not install the host toolchain")
    path = ":".join(os.path.join(directory, name)
                    for name in ("pkg-config", "bin", ".pixi/envs/tools/bin"))
    host.env["PATH"] = path + ":" + host.env.get("PATH", os.defpath)
    # Settings for another compiler do not fit this one.
    for name in ("AR", "CC", "CFLAGS", "CPPFLAGS", "CXX", "CXXFLAGS",
                 "LDFLAGS", "LIBS", "NM", "RANLIB", "STRIP"):
        host.env.pop(name, None)
    return path


def choose_host_libs(options, toolchain):
    """Return static or system."""
    libs = options.get("with_host_libs")
    if libs == "system" and toolchain:
        raise Error("--with-host-toolchain needs --with-host-libs=static")
    # These bring their own host compiler or libraries.
    if platform.system() != "Linux" or options.text("with_host") or \
            options.is_on("enable_host_gcc") or \
            options.is_on("enable_host_static_libs"):
        if libs == "static":
            raise Error("--with-host-libs=static needs a Linux host, and does "
                        "not work with --with-host, --enable-host-gcc or "
                        "--enable-host-static-libs")
        return "system"
    return libs or "static"


def wrap_compilers(host, srcdir, libs_dir, tools):
    """Make compilers that find the libraries of the build first. Change them
    in tools, and return the directory of their pkg-config."""
    directory = os.path.join(host.env["PWD"], "host-tools")
    script = os.path.join(srcdir, "scripts/host-libs/wrap.sh")
    if host.call([script, directory, libs_dir, host.which("pkg-config"),
                  tools["CC"], tools["CXX"]]) != 0:
        raise Error("could not set up the host libraries")
    tools["CC"] = os.path.join(directory, "bin/gcc")
    tools["CXX"] = os.path.join(directory, "bin/g++")
    return os.path.join(directory, "pkg-config")


def find_fetcher(host):
    """Return a command that writes the file of a URL to its output."""
    for name, arguments in (("curl", "-L -o - --ftp-pasv --retry 10"),
                            ("wget", "-O -"), ("ftp", "-o - -p")):
        path = host.find(name.upper(), [name])
        if path:
            return path + " " + arguments
    raise Error("curl, wget or ftp is needed")


def host_settings(options, host, srcdir):
    """The tools of the host."""
    toolchain = options.text("with_host_toolchain")
    if toolchain and (options.is_on("enable_host_gcc")
                      or options.is_on("enable_host_static_libs")
                      or options.text("with_host")):
        raise Error("--with-host-toolchain does not work with "
                    "--enable-host-gcc, --enable-host-static-libs or "
                    "--with-host")
    libs = choose_host_libs(options, toolchain)
    shared_dir = options.text("with_host_libs_dir")
    if shared_dir:
        if libs == "system":
            raise Error("--with-host-libs-dir needs --with-host-libs=static")
        os.makedirs(shared_dir, exist_ok=True)
        shared_dir = os.path.realpath(shared_dir)
    toolchain_path = ""
    if toolchain:
        with open(os.path.join(srcdir, "scripts/host-toolchain/pixi.lock"),
                  encoding="utf-8") as file:
            libs_dir = host_libs_dir(host, shared_dir, srcdir, file.read())
        toolchain_path = install_host_toolchain(host, srcdir, libs_dir)

    host.find_compiler()
    if not host.find("BASH", ["bash"]):
        raise Error("bash is needed")
    awk = host.find("GAWK", ["gawk", "awk"], is_gnu=True)
    sed = host.find("GSED", ["gsed", "sed"], is_gnu=True)
    if not awk or not sed:
        raise Error("GNU %s is needed" % ("sed" if awk else "awk"))
    has_libraries = libs == "static" or host.has_libraries([
        ("gmp", "__gmpz_init"), ("mpfr", "mpfr_init"), ("mpc", "mpc_init2")])
    fetcher = find_fetcher(host)
    tools = OrderedDict([("CC", host.env["CC"])])
    for name, names in HOST_TOOLS.items():
        tools[name] = host.tool(name, names)
    others = [(name, host.tool(name, [name.lower()]))
              for name in ("CMAKE", "MESON", "NINJA", "PYTHON3")]
    static_libs = link_host_static_libs(host) \
        if options.is_on("enable_host_static_libs") else ""

    # The same tools for the machine that runs the toolchain.
    host_tools = OrderedDict(tools)
    prefix = options.text("with_host")
    if prefix:
        names = dict(HOST_TOOLS, CC=["gcc"])
        host_tools = OrderedDict(
            (name, host.which("%s-%s" % (prefix, names[name][0])))
            for name in tools)
    if not toolchain:
        libs_dir = host_libs_dir(host, shared_dir, srcdir,
                                 describe_compiler(host, tools))
    pkg_config_dir = ""
    if libs == "static" and not toolchain:
        pkg_config_dir = wrap_compilers(host, srcdir, libs_dir, host_tools)

    return [
        ("HOST_TOOLCHAIN", toolchain),
        ("HOST_TOOLCHAIN_PATH", toolchain_path),
        ("WITH_HOST_LIBS", libs),
        ("HOST_LIBS_DIR", libs_dir),
        ("HOST_LIBS_SHARED_DIR", shared_dir),
        ("HOST_PKG_CONFIG_DIR", pkg_config_dir),
        ("BUILD_CC", tools["CC"]),
        ("BUILD_CXX", tools["CXX"]),
        *others,
        *(("HOST_" + name, path) for name, path in host_tools.items()),
        ("AWK", awk),
        ("SED", sed),
        ("FETCHER", fetcher),
        # GCC has a script to download these, if any is missing.
        ("NEED_GCC_EXTERNAL_LIBRARIES", "false" if has_libraries else "true"),
        ("HOST_STATIC_LIB_FLAGS", static_libs),
    ]


def configure(options, host, srcdir, prefix):
    """Check the options and the host, and return the variables of config.mk.

    options is the values of an Arguments object.
    """
    options = Values(options)
    if not options.get("with_arch", "rv64gc"):
        # Do not build for another arch when a variable of a script is empty.
        raise Error("--with-arch needs an ISA string or a profile")
    target = next((name for name in TARGETS
                   if options.is_on("enable_" + name)), "newlib")
    use_cpu(options, srcdir)
    prebuilt = prebuilt_abi = ""
    native_tools = ["", ""]
    if target == "native":
        components, native_tools = use_native(options, host)
    else:
        prebuilt, components, prebuilt_abi = use_prebuilt(
            options, host, target, prefix)
    settings = OrderedDict([("PREBUILT_TOOLCHAIN", prebuilt),
                            ("COMPONENTS", " ".join(components)),
                            ("NATIVE_AS", native_tools[0]),
                            ("NATIVE_LD", native_tools[1])])
    settings.update(component_settings(options, target))
    settings.update(target_settings(options, target, prebuilt_abi))
    settings.update(test_settings(options, host, components))
    settings.update(source_settings(options, srcdir))
    # The last ones, since these checks take longer.
    settings.update(host_settings(options, host, srcdir))
    return settings
