"""The commands of each build step."""

from functools import partial

from host_libs import HOST_LIB_STEPS
from host_tools import host_env, native_env, static_libs
from libc_steps import GLIBC_PREFIX, LIBC_STEPS, glibc
from libcs import LIBCS
from memory import GIB, job_limit, usable_memory
from runner import join_flags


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
        "--with-sysroot=%s/native/sysroot" % config.INSTALL_DIR,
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
    ], env=host_env(config) + " " + cc_for_target(config, libc))
    run.make_install(config.INSTALL_TARGET)


def binutils_native(run, config):
    """Binutils that run on the target."""
    run.new_dir()
    run.configure(config.BINUTILS_SRCDIR, [
        *native_flags(config),
        *binutils_flags(config, True, config.BINUTILS_NATIVE_FLAGS),
    ], env=native_env(config))
    run.make_install(config.INSTALL_TARGET)


# With --with-host-libs=static, the programs must not use what they find on the
# host. pkg-config only finds the static libraries; these are found without it.
NO_GDB_LIBS = ["--without-" + name for name in [
    "python", "guile", "babeltrace", "intel-pt", "lzma", "xxhash"]]
NO_QEMU_LIBS = ["--disable-" + name for name in [
    "auth-pam", "brlapi", "bzip2", "cap-ng", "gcrypt", "linux-aio", "lzfse",
    "lzo", "mpath", "numa", "rbd", "rdma", "sdl", "snappy", "vde", "xen"]]
NO_SPIKE_LIBS = ["--without-boost", "--without-boost-asio",
                 "--without-boost-regex", "ac_cv_lib_boost_system_main=no",
                 "ac_cv_lib_boost_regex_main=no"]


def gdb_flags(config, linux, extra):
    return [
        linux and config.MULTILIB_FLAGS,
        *(NO_GDB_LIBS if static_libs(config) else []),
        config.WITH_GUILE,
        "--disable-werror",
        linux and "--disable-nls",
        extra,
        "--enable-gdb",
        "--disable-gas",
        "--disable-binutils",
        "--disable-ld",
        "--disable-gold",
        "--disable-gprof",
        "--disable-gprofng",
    ]


def gdb(run, config, libc):
    run.new_dir()
    run.configure(config.GDB_SRCDIR, [
        *target_flags(config, libc),
        *gdb_flags(config, libc.linux, config.GDB_TARGET_FLAGS),
    ], env=host_env(config) + " " + cc_for_target(config, libc))
    run.make_install(config.INSTALL_TARGET)


def get_prerequisites(run, config):
    """Let GCC build its own GMP, MPFR, MPC and ISL."""
    run.setup("cd %s && if test -f contrib/download_prerequisites; then "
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
    ], env=host_env(config))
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
    ], env=host_env(config))
    run.make_install(config.INSTALL_TARGET)
    if libc.linux:
        copy_target_libs(run, config, libc)


def copy_target_libs(run, config, libc):
    run.sh("cp -a %s/%s/lib* %s" % (config.INSTALL_DIR,
                                    target_tuple(config, libc),
                                    config.SYSROOT))


def gcc_native(run, config, libc):
    """A GCC that runs on the target.  It has its own copy of the sysroot, so
    that <prefix>/native can be moved to another machine."""
    get_prerequisites(run, config)
    run.sh("set -e; cd %s; mkdir -p native; rm -rf native/sysroot; "
           "cp -a %s native/sysroot" % (config.INSTALL_DIR, config.SYSROOT))
    run.new_dir()
    run.configure(config.GCC_SRCDIR, [
        *native_flags(config),
        "--without-system-zlib",
        "--enable-shared",
        "--enable-tls",
        "--enable-languages=" + (config.ENABLED_LANGUAGES or libc.languages),
        "--disable-bootstrap",
        config.MULTILIB_FLAGS,
        *gcc_common_flags(config),
        config.GCC_EXTRA_CONFIGURE_FLAGS,
    ], env=native_env(config))
    run.make_install(config.INSTALL_TARGET)


def binutils_for_this_machine(run, config):
    run.new_dir()
    run.configure(config.BINUTILS_SRCDIR, [
        "--prefix=" + config.INSTALL_DIR,
        *binutils_flags(config, True, config.BINUTILS_NATIVE_FLAGS),
    ], env=this_machine_env(config))
    run.make_install(config.INSTALL_TARGET)


def gdb_for_this_machine(run, config):
    run.new_dir()
    run.configure(config.GDB_SRCDIR, [
        "--prefix=" + config.INSTALL_DIR,
        *gdb_flags(config, True, config.GDB_NATIVE_FLAGS),
    ], env=this_machine_env(config))
    run.make_install(config.INSTALL_TARGET)


def gcc_for_this_machine(run, config):
    """A GCC that uses the C library of the system."""
    get_host_prerequisites(run, config)
    if config.ENABLE_BOOTSTRAP == "--enable-bootstrap" and static_libs(config):
        # The later stages do not use the wrapper of the host compiler.
        libs = ["--with-%s=%s" % (lib, config.HOST_LIBS_DIR)
                for lib in ["gmp", "mpfr", "mpc", "isl", "zstd"]]
        libs.append("--without-system-zlib")
    else:
        libs = [config.WITH_SYSTEM_ZLIB]
    run.new_dir()
    run.configure(config.GCC_SRCDIR, [
        "--prefix=" + config.INSTALL_DIR,
        '--with-pkgversion="%s"' % config.GCCPKGVER,
        "--enable-languages=" + (config.ENABLED_LANGUAGES
                                 or '"c,c++,fortran"'),
        config.ENABLE_BOOTSTRAP,
        "--disable-multilib",
        config.NATIVE_AS and "--with-as=" + config.NATIVE_AS,
        config.NATIVE_LD and "--with-ld=" + config.NATIVE_LD,
        *libs,
        config.ENABLE_LIBSANITIZER,
        config.ENABLE_DEFAULT_PIE,
        config.GCC_WITH_SPECS,
        *gcc_common_flags(config),
        config.GCC_EXTRA_CONFIGURE_FLAGS,
    ], env=host_env(config))
    run.make_install(config.INSTALL_TARGET)
    link_native_libs(run, config)


def link_native_libs(run, config):
    """On RISC-V Linux, GCC does not search <prefix>/lib, where it installs
    libgcc_s and libstdc++.  Make a directory that it does search a link."""
    run.sh("""set -e; cd %s; tuple=$(bin/gcc -dumpmachine)
mkdir -p $tuple/lib/$tuple
ln -sfn ../../../lib $tuple/lib/$tuple/$(bin/gcc -dumpversion)"""
           % config.INSTALL_DIR)


def this_machine_env(config):
    """The tests use the compiler of the host without the static libraries."""
    return host_env(config) + ' CC_FOR_TARGET="%s"' % config.BUILD_CC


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
    ], env='CC="%s" CXX="%s"' % (config.BUILD_CC, config.BUILD_CXX))
    run.make_install(config.INSTALL_TARGET)


def llvm(run, config, libc):
    """Clang and LLD, and on Linux also the runtimes, Flang and OpenMP."""
    triple = target_tuple(config, libc)
    if libc.linux:
        merge_gcc_into_sysroot(run, config)
    run.new_dir()
    if libc.linux:
        run.setup("cd %s && ln -f -s %s sysroot" % (run.name, config.SYSROOT))
        flags = llvm_linux_flags(config, libc, triple)
    else:
        flags = ['-DLLVM_ENABLE_PROJECTS="llvm;clang;lld"']
    run.cmake(config.CMAKE, config.LLVM_SRCDIR + "/llvm", [
        '-G "%s"' % config.LLVM_GENERATOR,
        "-DCMAKE_INSTALL_PREFIX=" + config.INSTALL_DIR,
        "-DCMAKE_BUILD_TYPE=Release",
        "-DLLVM_TARGETS_TO_BUILD=RISCV",
        "-DLLVM_DEFAULT_TARGET_TRIPLE=" + triple,
        "-DLLVM_INSTALL_TOOLCHAIN_ONLY=On",
        "-DLLVM_BINUTILS_INCDIR=%s/include" % config.BINUTILS_SRCDIR,
        "-DLLVM_PARALLEL_LINK_JOBS=" + config.LLVM_PARALLEL_LINK_JOBS,
        *cmake_tools(config),
        *cmake_library_paths(config),
        *flags,
        config.LLVM_EXTRA_CONFIGURE_FLAGS,
    ], env='CC="%s" CXX="%s"' % (config.HOST_CC, config.HOST_CXX))
    tool = config.LLVM_BUILD_TOOL
    run.sh("%s %s" % (tool, run.name))
    run.sh("%s %s %s" % (tool, run.name,
                         config.INSTALL_TARGET.replace("-", "/")))
    in_bin = "cd %s/bin && " % config.INSTALL_DIR
    for program in ["clang", "clang++"]:
        run.sh(in_bin + "ln -s -f %s %s-%s" % (program, triple, program))
    if libc.linux:
        # OpenMP and Flang are only for riscv64.
        if config.XLEN == "64":
            openmp(run, config, triple)
            for program in ["flang", "flang-new"]:
                run.sh(in_bin + "if test -x %s; then ln -s -f %s %s-%s; fi"
                       % (program, program, triple, program))
        for lib in ["libc++", "libunwind"]:
            run.sh("cp %s/lib/%s/%s* %s/lib" % (run.name, triple, lib,
                                                config.SYSROOT))


def cmake_tools(config):
    """The tools that CMake does not take from the environment."""
    tools = {"AR": config.HOST_AR, "NM": config.HOST_NM,
             "RANLIB": config.HOST_RANLIB, "STRIP": config.HOST_STRIP}
    if config.LLVM_GENERATOR == "Ninja":
        tools["MAKE_PROGRAM"] = config.NINJA
    return ["-DCMAKE_%s=%s" % tool for tool in tools.items() if tool[1]] + [
        "-DPython3_EXECUTABLE=" + config.PYTHON3]


def cmake_library_paths(config):
    """Stop CMake from finding the libraries of the host."""
    if not static_libs(config):
        return []
    return ["-DCMAKE_FIND_ROOT_PATH=" + config.HOST_LIBS_DIR] + [
        "-DCMAKE_FIND_ROOT_PATH_MODE_%s=ONLY" % kind
        for kind in ["LIBRARY", "INCLUDE", "PACKAGE"]]


def merge_gcc_into_sysroot(run, config):
    """Clang ignores -DGCC_INSTALL_PREFIX when it has a -DDEFAULT_SYSROOT.
    Without the sysroot it does not find features.h, and without the GCC
    install directory it does not find libgcc.  So link one into the other."""
    run.sh("mkdir -p %s/lib/" % config.SYSROOT)
    run.sh("ln -s -f -n ../../lib/gcc %s/lib/gcc" % config.SYSROOT)


# The largest Flang sources need more than 3 GiB each to compile.
FLANG_JOB_MEMORY = 4 * GIB


def llvm_linux_flags(config, libc, triple):
    flang_jobs = (config.FLANG_PARALLEL_COMPILE_JOBS
                  or job_limit(FLANG_JOB_MEMORY, usable_memory()))
    projects = ["llvm", "clang", "lld", "polly"]
    if config.XLEN == "64":
        # The RISC-V codegen of Flang only implements riscv64.
        projects.append("flang")
    runtimes = "-DRUNTIMES_%s_" % triple
    return [
        '-DLLVM_ENABLE_PROJECTS="%s"' % ";".join(projects),
        '-DLLVM_ENABLE_RUNTIMES="compiler-rt;libcxx;libcxxabi;libunwind"',
        "-DDEFAULT_SYSROOT=../sysroot",
        "-DFLANG_PARALLEL_COMPILE_JOBS=" + flang_jobs,
        "-DLLVM_RUNTIME_TARGETS=" + triple,
        *[runtimes + flag for flag in libc.llvm_runtimes],
        '%sCMAKE_C_FLAGS="%s"' % (runtimes, config.LLVM_CFLAGS_FOR_TARGET),
        '%sCMAKE_CXX_FLAGS="%s"' % (runtimes, config.LLVM_CXXFLAGS_FOR_TARGET),
        '%sCMAKE_ASM_FLAGS="%s"' % (runtimes, config.LLVM_ASMFLAGS_FOR_TARGET),
        runtimes + "FLANG_RT_INCLUDE_TESTS=OFF",
    ]


def openmp(run, config, triple):
    """Build libomp twice, as a shared and as a static library."""
    for kind, shared in [("openmp-shared", "On"), ("openmp-static", "Off")]:
        build = run.name + "/" + kind
        run.setup("mkdir " + build)
        run.setup(join_flags("%s -S%s/runtimes -B%s" % (
            config.CMAKE, config.LLVM_SRCDIR, build), [
            '-G "%s"' % config.LLVM_GENERATOR,
            "-DLLVM_ENABLE_RUNTIMES=openmp",
            "-DLLVM_DEFAULT_TARGET_TRIPLE=" + triple,
            "-DCMAKE_INSTALL_PREFIX=" + config.SYSROOT,
            "-DCMAKE_C_COMPILER=" + config.LLVM_CC_FOR_TARGET,
            "-DCMAKE_CXX_COMPILER=" + config.LLVM_CXX_FOR_TARGET,
            '-DCMAKE_C_FLAGS="%s"' % config.LLVM_CFLAGS_FOR_TARGET,
            '-DCMAKE_CXX_FLAGS="%s"' % config.LLVM_CXXFLAGS_FOR_TARGET,
            '-DCMAKE_ASM_FLAGS="%s"' % config.LLVM_ASMFLAGS_FOR_TARGET,
            "-DOPENMP_ENABLE_LIBOMPTARGET=Off",
            "-DCMAKE_BUILD_TYPE=Release",
            "-DLIBOMP_ARCH=riscv64",
            "-DLIBOMP_HAVE_WARN_SHARED_TEXTREL_FLAG=On",
            "-DLIBOMP_HAVE_AS_NEEDED_FLAG=On",
            "-DLIBOMP_HAVE_VERSION_SCRIPT_FLAG=On",
            "-DLIBOMP_HAVE_STATIC_LIBGCC_FLAG=On",
            "-DLIBOMP_HAVE_Z_NOEXECSTACK_FLAG=On",
            "-DDISABLE_OMPD_GDB_PLUGIN=On",
            "-DLIBOMP_OMPD_GDB_SUPPORT=Off",
            "-DLIBOMP_ENABLE_SHARED=" + shared,
            config.LLVM_OPENMP_EXTRA_CONFIGURE_FLAGS,
        ]))
        run.sh("%s %s" % (config.LLVM_BUILD_TOOL, build))
        run.sh("%s %s install" % (config.LLVM_BUILD_TOOL, build))


def install_extensions(run, config, simulator, src):
    """Tell scripts/riscv-exec which extensions the simulator supports."""
    share = config.INSTALL_DIR + "/share/riscv-exec"
    run.sh("mkdir -p " + share)
    run.sh("%s %s/scripts/riscv-exec/update-extensions %s %s "
           "> %s/%s-extensions.txt" % (config.PYTHON3, config.srcdir, simulator, src, share,
                                       simulator))


def qemu(run, config):
    run.new_dir()
    run.configure(config.QEMU_SRCDIR, [
        "--prefix=" + config.INSTALL_DIR,
        "--target-list=" + config.QEMU_TARGETS,
        "--interp-prefix=" + config.INSTALL_DIR + "/sysroot",
        # For the headers of its old glibc.
        config.HOST_TOOLCHAIN and '--extra-cflags="-isystem '
        '%s/scripts/host-toolchain/qemu-include"' % config.srcdir,
        *(NO_QEMU_LIBS if static_libs(config) else []),
        config.QEMU_EXTRA_CONFIGURE_FLAGS,
        "--python=" + config.PYTHON3,
        "--ninja=" + config.NINJA,
        '--host-cc="%s"' % config.BUILD_CC,
    ], env=host_env(config))
    run.make_install("install")
    install_extensions(run, config, "qemu", config.QEMU_SRCDIR)


def spike(run, config):
    run.new_dir()
    run.configure(config.SPIKE_SRCDIR, [
        "--prefix=" + config.INSTALL_DIR,
        *(NO_SPIKE_LIBS if static_libs(config) else []),
    ], env=host_env(config))
    # Look for the extension libraries next to spike, also after a move.
    link = [r"'LINK=$(LD) -L. $(all-link-flags)"
            r" -Wl,-rpath,\$$$$ORIGIN/../lib'"] if static_libs(config) else []
    run.make(*link)
    run.make(*link, "install")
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
    run.configure(config.DEJAGNU_SRCDIR, ["--prefix=" + config.INSTALL_DIR],
                  env=host_env(config))
    run.make_install("install")


def copy_prebuilt(run, config):
    """Start with a copy of the prebuilt toolchain."""
    run.sh("cp -a %s/. %s/" % (config.PREBUILT_TOOLCHAIN, config.INSTALL_DIR))
    # The directories below have a version in their path.  An old one next to
    # the new one confuses Clang, which looks for the latest GCC.
    remove = []
    if "gcc" in config.COMPONENTS.split():
        remove += ["lib/gcc/" + config.TARGET_TUPLE,
                   "libexec/gcc/" + config.TARGET_TUPLE,
                   config.TARGET_TUPLE + "/include/c++"]
    if "llvm" in config.COMPONENTS.split():
        remove.append("lib/clang")
    for path in remove:
        run.sh("rm -rf %s/%s" % (config.INSTALL_DIR, path))


# The name of a step is the name of its stamp and of its build directory.
STEPS = {
    **LIBC_STEPS,
    **HOST_LIB_STEPS,
    "copy-prebuilt-toolchain": copy_prebuilt,
    "build-binutils-linux-native": binutils_native,
    "install-host-gcc": gcc_host,
    "build-binutils-native": binutils_for_this_machine,
    "build-gcc-native": gcc_for_this_machine,
    "build-gdb-native": gdb_for_this_machine,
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
    if _libc.llvm_runtimes is not None:
        STEPS["build-llvm-" + _libc.name] = partial(llvm, libc=_libc)
    # Picolibc has the same tuple as newlib and uses its binutils and GDB.
    if _libc.name != "picolibc":
        STEPS["build-binutils-" + _libc.name] = partial(binutils, libc=_libc)
        STEPS["build-gdb-" + _libc.name] = partial(gdb, libc=_libc)


def find_step(name):
    """Return the function for the step NAME, or None."""
    if name not in STEPS and name.startswith(GLIBC_PREFIX):
        return partial(glibc, multilib=name[len(GLIBC_PREFIX):])
    return STEPS.get(name)
