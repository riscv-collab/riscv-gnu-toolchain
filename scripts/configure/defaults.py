"""Defaults for options that come from another GCC."""

import glob
import os
import re
from collections import OrderedDict

from .errors import Error


def configured_with(output, name):
    """Return the value of an option of a GCC, from the output of gcc -v."""
    match = re.search(r"^Configured with:.* '*--%s=([^ '\n]*)" % name, output,
                      re.M)
    return match.group(1) if match else ""


def list_components(options, known):
    """Return the words of --with-components."""
    components = options.text("with_components").replace(",", " ").split()
    for component in components:
        if component not in known:
            raise Error(("--enable-native cannot build this component: "
                         if options.is_on("enable_native") else
                         "unknown component: ") + component)
    return components


def read_cpus(srcdir):
    """Return the arch of each CPU."""
    with open(os.path.join(srcdir, "scripts/cpus.txt"),
              encoding="utf-8") as file:
        return OrderedDict(line.split() for line in file
                           if line.strip() and not line.startswith("#"))


def use_cpu(options, srcdir):
    """Let --with-cpu set the arch and the tuning. This is not --with-cpu of
    GCC: that wins over --with-arch, does not set the tune option, and the
    other components do not have it."""
    cpu = options.text("with_cpu")
    if cpu:
        arch = read_cpus(srcdir).get(cpu)
        if not arch:
            raise Error("unknown CPU: %s. Use one in scripts/cpus.txt, or "
                        "--with-arch and --with-tune" % cpu)
        options.default_to("with_arch", arch)
        options.default_to("with_tune", cpu)


def use_native(options, host):
    """Check the options that --enable-native works with, and let some default
    to those of the GCC of this machine. Return the components, and the
    assembler and the linker of the machine if they are not built."""
    if options.text("with_prebuilt_toolchain"):
        raise Error("--enable-native does not work with "
                    "--with-prebuilt-toolchain")
    if options.text("with_host") or options.is_on("enable_multilib") or \
            options.text("with_multilib_generator") or \
            options.is_on("enable_llvm"):
        raise Error("--enable-native does not work with --with-host, multilib "
                    "or --enable-llvm")
    host.find_compiler()
    machine = host.run([*host.flags("CC"), "-dumpmachine"])[1]
    if not re.match("riscv.*-linux", machine):
        raise Error("--enable-native needs a RISC-V Linux machine")
    components = list_components(options, ("binutils", "gcc", "gdb"))
    if not components:
        components = ["binutils", "gcc"]
        if options.get("enable_gdb") != "no":
            components.append("gdb")

    # Not every host compiler is GCC.
    output = host.run([*host.flags("CC"), "-v"])[1]
    if not configured_with(output, "with-arch"):
        output = host.run(["gcc", "-v"])[1]
    if not options.get("with_arch"):
        options.default_to("with_arch", configured_with(output, "with-arch"))
        options.default_to("with_abi", configured_with(output, "with-abi"))
    if "--enable-default-pie" in output:
        options.default_to("enable_default_pie", "yes")

    tools = ["", ""]
    if "binutils" not in components:
        tools = [host.which("as"), host.which("ld")]
        if not all(tools):
            raise Error("this machine has no as or ld: add binutils to "
                        "--with-components")
    host.say("building %s for this machine (arch: %s, abi: %s, as: %s, "
             "ld: %s)" % (" ".join(components),
                          options.get("with_arch") or "default",
                          options.get("with_abi") or "default",
                          tools[0] or "new", tools[1] or "new"))
    return components, tools


def use_prebuilt(options, host, target, prefix):
    """Check --with-prebuilt-toolchain and --with-components, and let options
    default to those of the prebuilt GCC, since what is built must fit to the
    rest. Return the directory, the components, and the ABI of this GCC."""
    prebuilt = options.text("with_prebuilt_toolchain")
    components = list_components(options, ("binutils", "gcc", "libc", "gdb",
                                           "llvm", "qemu", "spike"))
    if not prebuilt:
        if components:
            raise Error("--with-components needs --with-prebuilt-toolchain or "
                        "--enable-native")
        return "", [], ""
    if not components:
        raise Error("--with-prebuilt-toolchain needs --with-components")
    if not os.path.isdir(prebuilt):
        raise Error("not a directory: " + prebuilt)
    prebuilt = os.path.realpath(prebuilt)
    if (os.path.realpath(prefix) + "/").startswith(prebuilt + "/"):
        raise Error("--prefix must be outside the prebuilt toolchain")

    # To ask for LLVM is to ask to build it.
    if "llvm" in components:
        options["enable_llvm"] = "yes"
    elif options.is_on("enable_llvm"):
        components.append("llvm")
    if "gdb" in components:
        options["enable_gdb"] = "yes"

    arch = options.get("with_arch")
    cpu = "riscv[36][24]" if not arch else \
        "riscv32" if re.match("rv32|rv.*u32", arch) else "riscv64"
    if options.get("with_endian") == "big":
        cpu += "be"
    system = {"linux": "linux-gnu", "musl": "linux-musl",
              "uclibc": "linux-uclibc"}.get(target, "elf")
    pattern = "%s-unknown-%s-gcc" % (cpu, system)
    found = glob.glob(os.path.join(glob.escape(prebuilt), "bin", pattern))
    if len(found) > 1:
        raise Error("the prebuilt toolchain has more than one GCC: use "
                    "--with-arch")
    status, output = host.run([*found, "-v"]) if found else (1, "")
    if status:
        raise Error("the prebuilt toolchain has no GCC that runs here: "
                    + os.path.join(prebuilt, "bin", pattern))

    abi = configured_with(output, "with-abi")
    if not arch:
        options.default_to("with_arch", configured_with(output, "with-arch"))
        options.default_to("with_abi", abi)
    options.default_to("with_tune", configured_with(output, "with-tune"))
    options.default_to("with_isa_spec",
                       configured_with(output, "with-isa-spec"))
    cmodel = re.search(r"^Configured with:.*:-mcmodel=([a-z]*)\}", output,
                       re.M)
    options.default_to("with_cmodel", cmodel and cmodel.group(1))
    if not options.get("enable_multilib") and \
            not options.get("with_multilib_generator"):
        generator = configured_with(output, "with-multilib-generator")
        options.default_to("with_multilib_generator", generator)
        if not generator and "--enable-multilib" in output:
            options["enable_multilib"] = "yes"
    if "--enable-default-pie" in output:
        options.default_to("enable_default_pie", "yes")
    host.say("building %s over %s (arch: %s, abi: %s)" % (
        " ".join(components), prebuilt, options.get("with_arch") or "default",
        options.get("with_abi") or "default"))
    return prebuilt, components, abi
