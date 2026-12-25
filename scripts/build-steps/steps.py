"""The commands of each build step."""

from functools import partial

from libcs import LIBCS


def target_flags(config, libc):
    """What all tools for LIBC start with."""
    return [
        "--target=" + target_tuple(config, libc),
        config.CONFIGURE_HOST,
        "--prefix=" + config.INSTALL_DIR,
        libc.linux and "--with-sysroot=" + config.SYSROOT,
    ]


def target_tuple(config, libc):
    return getattr(config, libc.name.upper() + "_TUPLE")


def cc_for_target(config, libc):
    """The testsuites of ld and GDB need CC_FOR_TARGET at configure time."""
    return "CC_FOR_TARGET=" + getattr(config, libc.var + "_CC_FOR_TARGET")


def binutils_flags(config, linux, extra):
    return [
        "--enable-plugins",
        linux and config.MULTILIB_FLAGS,
        config.WITH_GUILE,
        "--disable-werror",
        linux and "--disable-nls",
        extra,
        "--disable-gdb",
        "--disable-sim",
        "--disable-libdecnumber",
        "--disable-readline",
        config.WITH_ABI,
        config.WITH_ARCH,
        config.WITH_ISA_SPEC,
    ]


def binutils(run, config, libc):
    run.new_dir()
    run.configure(config.BINUTILS_SRCDIR, [
        *target_flags(config, libc),
        *binutils_flags(config, libc.linux, config.BINUTILS_TARGET_FLAGS),
    ], env=cc_for_target(config, libc))
    run.make_install(config.INSTALL_TARGET)


def binutils_native(run, config):
    """Binutils that run on the target."""
    run.new_dir()
    run.configure(config.BINUTILS_SRCDIR, [
        "--host=" + config.LINUX_TUPLE,
        "--target=" + config.LINUX_TUPLE,
        config.CONFIGURE_HOST,
        "--prefix=" + config.INSTALL_DIR + "/native",
        *binutils_flags(config, True, config.BINUTILS_NATIVE_FLAGS),
    ])
    run.make_install(config.INSTALL_TARGET)


def gdb(run, config, libc):
    run.new_dir()
    run.configure(config.GDB_SRCDIR, [
        *target_flags(config, libc),
        libc.linux and config.MULTILIB_FLAGS,
        config.WITH_GUILE,
        "--disable-werror",
        libc.linux and "--disable-nls",
        config.GDB_TARGET_FLAGS,
        "--enable-gdb",
        "--disable-gas",
        "--disable-binutils",
        "--disable-ld",
        "--disable-gold",
        "--disable-gprof",
        "--disable-gprofng",
    ], env=cc_for_target(config, libc))
    run.make_install(config.INSTALL_TARGET)


# The name of a step is the name of its stamp and of its build directory.
STEPS = {"build-binutils-linux-native": binutils_native}
for _libc in LIBCS:
    STEPS["build-binutils-" + _libc.name] = partial(binutils, libc=_libc)
    STEPS["build-gdb-" + _libc.name] = partial(gdb, libc=_libc)
