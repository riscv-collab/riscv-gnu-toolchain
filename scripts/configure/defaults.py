"""Defaults for options that come from another GCC."""

import glob
import os
import re

from .errors import Error


def configured_with(output, name):
    """Return the value of an option of a GCC, from the output of gcc -v."""
    match = re.search(r"^Configured with:.* '*--%s=([^ '\n]*)" % name, output,
                      re.M)
    return match.group(1) if match else ""


def use_prebuilt(options, host, target, prefix):
    """Check --with-prebuilt-toolchain and --with-components, and let options
    default to those of the prebuilt GCC, since what is built must fit to the
    rest. Return the directory, the components, and the ABI of this GCC."""
    prebuilt = options.text("with_prebuilt_toolchain")
    components = options.text("with_components").replace(",", " ").split()
    if not prebuilt:
        if components:
            raise Error("--with-components needs --with-prebuilt-toolchain")
        return "", [], ""
    if not components:
        raise Error("--with-prebuilt-toolchain needs --with-components")
    if not os.path.isdir(prebuilt):
        raise Error("not a directory: " + prebuilt)
    prebuilt = os.path.realpath(prebuilt)
    if (os.path.realpath(prefix) + "/").startswith(prebuilt + "/"):
        raise Error("--prefix must be outside the prebuilt toolchain")

    for component in components:
        if component not in ("binutils", "gcc", "libc", "gdb", "llvm", "qemu",
                             "spike"):
            raise Error("unknown component: " + component)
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
