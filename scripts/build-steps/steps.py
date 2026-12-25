"""The commands of each build step."""

from functools import partial

from libcs import LIBCS


def target_flags(config, libc, sysroot=True):
    """What all tools for LIBC start with."""
    return [
        "--target=" + target_tuple(config, libc),
        config.CONFIGURE_HOST,
        "--prefix=" + config.INSTALL_DIR,
        libc.linux and sysroot and "--with-sysroot=" + config.SYSROOT,
    ]


def native_flags(config):
    """What the tools that run on the target start with."""
    return [
        "--host=" + config.LINUX_TUPLE,
        "--target=" + config.LINUX_TUPLE,
        config.CONFIGURE_HOST,
        "--prefix=" + config.INSTALL_DIR + "/native",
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
        *native_flags(config),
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


def get_prerequisites(run, config):
    """Let GCC build its own GMP, MPFR, MPC and ISL."""
    run.sh("cd %s && if test -f contrib/download_prerequisites; then "
           "./contrib/download_prerequisites; fi" % config.GCC_SRCDIR)


def get_host_prerequisites(run, config):
    """The same, but only when the host does not have them."""
    if config.NEED_GCC_EXTERNAL_LIBRARIES == "true":
        get_prerequisites(run, config)


def gcc_common_flags(config):
    """What every GCC that makes code for RISC-V gets."""
    return [
        "--disable-libmudflap",
        "--disable-libssp",
        "--disable-libquadmath",
        "--disable-nls",
        config.GCC_CHECKING_FLAGS,
        config.WITH_ABI,
        config.WITH_ARCH,
        config.WITH_TUNE,
        config.WITH_ISA_SPEC,
    ]


def gcc_cross_flags(config, libc):
    """What both stages of the cross compiler get."""
    optimize = "-O2" if libc.linux else "-Os"
    if libc.linux:
        flags = ["--disable-bootstrap", config.ENABLE_DEFAULT_PIE]
    else:
        flags = [
            "--with-newlib",
            "--with-sysroot=%s/%s" % (config.INSTALL_DIR,
                                      target_tuple(config, libc)),
            "--disable-threads",
            "--disable-libgomp",
            "--disable-tm-clone-registry",
        ]
    return [
        *flags,
        config.WITH_SYSTEM_ZLIB,
        "--src=" + config.gccsrcdir,
        *gcc_common_flags(config),
        getattr(config, libc.multilib) if libc.multilib
        else "--disable-multilib",
        config.HOST_STATIC_LIB_FLAGS,
        # The flags of the user come last, so that they win.
        config.GCC_EXTRA_CONFIGURE_FLAGS,
        'CFLAGS_FOR_TARGET="%s %s"' % (optimize, config.CFLAGS_FOR_TARGET),
        'CXXFLAGS_FOR_TARGET="%s %s"' % (optimize, config.CXXFLAGS_FOR_TARGET),
    ]


def gcc_stage1(run, config, libc):
    """A compiler without a C library, to build the C library with."""
    get_host_prerequisites(run, config)
    if libc.linux:
        flags = [
            "--enable-languages=c",
            "--without-headers",
            "--disable-threads",
            "--disable-libatomic",
            "--disable-libgomp",
        ]
        # The libraries of Linux need libgcc.
        goals = ["all-gcc", config.INSTALL_TARGET + "-gcc",
                 "all-target-libgcc", "install-target-libgcc"]
    else:
        flags = ["--enable-languages=c,c++"]
        goals = ["all-gcc", config.INSTALL_TARGET + "-gcc"]
    run.new_dir()
    run.configure(config.GCC_SRCDIR, [
        *target_flags(config, libc, sysroot=libc.stage1_sysroot),
        "--disable-shared",
        *flags,
        *libc.stage1,
        *gcc_cross_flags(config, libc),
    ])
    for goal in goals:
        run.make(*["inhibit-libc=true"] * libc.linux, goal)


def gcc_stage2(run, config, libc):
    """The final cross compiler."""
    if libc.linux:
        flags = [config.ENABLE_LIBSANITIZER if libc.sanitizer
                 else "--disable-libsanitizer"]
    else:
        flags = ["--with-native-system-header-dir=/include"]
    run.new_dir()
    run.configure(config.GCC_SRCDIR, [
        *target_flags(config, libc),
        '--with-pkgversion="%s"' % config.GCCPKGVER,
        "--enable-languages=" + (config.ENABLED_LANGUAGES or libc.languages),
        *flags,
        *libc.stage2,
        config.GCC_WITH_SPECS,
        *gcc_cross_flags(config, libc),
    ])
    run.make_install(config.INSTALL_TARGET)
    if libc.linux:
        copy_target_libs(run, config, libc)


def copy_target_libs(run, config, libc):
    run.sh("cp -a %s/%s/lib* %s" % (config.INSTALL_DIR,
                                    target_tuple(config, libc),
                                    config.SYSROOT))


def gcc_native(run, config, libc):
    """A GCC that runs on the target."""
    get_prerequisites(run, config)
    run.new_dir()
    run.configure(config.GCC_SRCDIR, [
        *native_flags(config),
        "--without-system-zlib",
        "--enable-shared",
        "--enable-tls",
        "--enable-languages=" + (config.ENABLED_LANGUAGES or libc.languages),
        "--disable-bootstrap",
        "--with-native-system-header-dir=%s/native/include"
        % config.INSTALL_DIR,
        config.MULTILIB_FLAGS,
        *gcc_common_flags(config),
        config.GCC_EXTRA_CONFIGURE_FLAGS,
    ])
    run.make_install(config.INSTALL_TARGET)
    copy_target_libs(run, config, libc)


def gcc_host(run, config):
    """A GCC for the host, to check GCC itself for warnings."""
    get_host_prerequisites(run, config)
    run.new_dir()
    run.configure(config.GCC_SRCDIR, [
        "--prefix=" + config.builddir + "/install-host-gcc",
        config.WITH_SYSTEM_ZLIB,
        "--enable-languages=c,c++",
        "--disable-bootstrap",
        "--disable-multilib",
    ])
    run.make_install(config.INSTALL_TARGET)


def install_extensions(run, config, simulator, src):
    """Tell scripts/riscv-exec which extensions the simulator supports."""
    share = config.INSTALL_DIR + "/share/riscv-exec"
    run.sh("mkdir -p " + share)
    run.sh("%s/scripts/riscv-exec/update-extensions %s %s "
           "> %s/%s-extensions.txt" % (config.srcdir, simulator, src, share,
                                       simulator))


def qemu(run, config):
    run.new_dir()
    run.configure(config.QEMU_SRCDIR, [
        "--prefix=" + config.INSTALL_DIR,
        "--target-list=" + config.QEMU_TARGETS,
        "--interp-prefix=" + config.INSTALL_DIR + "/sysroot",
        config.QEMU_EXTRA_CONFIGURE_FLAGS,
        "--python=python3",
    ])
    run.make_install("install")
    install_extensions(run, config, "qemu", config.QEMU_SRCDIR)


def spike(run, config):
    run.new_dir()
    run.configure(config.SPIKE_SRCDIR, ["--prefix=" + config.INSTALL_DIR])
    run.make_install("install")
    install_extensions(run, config, "spike", config.SPIKE_SRCDIR)


def pk(run, config, xlen, abi):
    """The proxy kernel, which spike needs to run a program."""
    run.new_dir()
    run.configure(config.PK_SRCDIR, [
        "--prefix=" + config.INSTALL_DIR,
        "--host=" + config.NEWLIB_TUPLE,
        "--with-arch=rv%sgc" % xlen,
        "--with-abi=" + abi,
    ])
    run.make()
    run.sh("cp %s/pk %s/%s/bin/pk%s" % (run.name, config.INSTALL_DIR,
                                        config.NEWLIB_TUPLE, xlen))


def dejagnu(run, config):
    run.new_dir()
    run.configure(config.DEJAGNU_SRCDIR, ["--prefix=" + config.INSTALL_DIR])
    run.make_install("install")


# The name of a step is the name of its stamp and of its build directory.
STEPS = {
    "build-binutils-linux-native": binutils_native,
    "install-host-gcc": gcc_host,
    "build-qemu": qemu,
    "build-spike": spike,
    "build-pk32": partial(pk, xlen="32", abi="ilp32f"),
    "build-pk64": partial(pk, xlen="64", abi="lp64d"),
    "build-dejagnu": dejagnu,
}
for _libc in LIBCS:
    STEPS["build-gcc-%s-stage1" % _libc.name] = partial(gcc_stage1, libc=_libc)
    STEPS["build-gcc-%s-stage2" % _libc.name] = partial(gcc_stage2, libc=_libc)
    if _libc.name == "linux":
        STEPS["build-gcc-linux-native"] = partial(gcc_native, libc=_libc)
    # Picolibc has the same tuple as newlib and uses its binutils and GDB.
    if _libc.name != "picolibc":
        STEPS["build-binutils-" + _libc.name] = partial(binutils, libc=_libc)
        STEPS["build-gdb-" + _libc.name] = partial(gdb, libc=_libc)
