"""The commands that build each C library."""

import re
import shlex
from os.path import realpath

from host_tools import host_env
from runner import join_flags


def target_env(config, cc, cxx, flags=""):
    """The compilers and flags for a library that has no --target option."""
    return " ".join([
        'CC="%s"' % join(cc, flags),
        'CXX="%s"' % cxx,
        'CFLAGS="%s"' % join(config.CFLAGS_FOR_TARGET, "-O2", flags),
        'CXXFLAGS="%s"' % join(config.CXXFLAGS_FOR_TARGET, "-O2", flags),
        'ASFLAGS="%s"' % join(config.ASFLAGS_FOR_TARGET, flags),
    ])


def join(*words):
    return " ".join(filter(None, words))


def install_in_sysroot(run, config, *args):
    """The multilibs are built in parallel, but installed one by one."""
    run.make("install", *args, prefix="flock %s/.lock " % config.SYSROOT)


def newlib_build(run, config, prefix, optimize, flags):
    optimize += " -ffunction-sections -fdata-sections "
    run.new_dir()
    run.configure(config.NEWLIB_SRCDIR, [
        "--target=" + config.NEWLIB_TUPLE,
        config.CONFIGURE_HOST,
        "--prefix=" + prefix,
        *flags,
        'CFLAGS_FOR_TARGET="%s"' % (optimize + config.CFLAGS_FOR_TARGET),
        'CXXFLAGS_FOR_TARGET="%s"' % (optimize + config.CXXFLAGS_FOR_TARGET),
        config.NEWLIB_TARGET_FLAGS,
    ], env=host_env(config))
    run.make_install("install")


def newlib(run, config):
    newlib_build(run, config, config.INSTALL_DIR, "-O2 -D_POSIX_MODE", [
        "--enable-newlib-io-long-double",
        "--enable-newlib-io-long-long",
        "--enable-newlib-io-c99-formats",
        "--enable-newlib-register-fini",
    ])


def nano_dir(config):
    return config.builddir + "/install-newlib-nano"


def newlib_nano(run, config):
    newlib_build(run, config, nano_dir(config), "-Os", [
        "--enable-newlib-reent-small",
        "--disable-newlib-fvwrite-in-streamio",
        "--disable-newlib-fseek-optimization",
        "--disable-newlib-wide-orient",
        "--enable-newlib-nano-malloc",
        "--disable-newlib-unbuf-stream-opt",
        "--enable-lite-exit",
        "--enable-newlib-global-atexit",
        "--enable-newlib-nano-formatted-io",
        "--disable-newlib-supplied-syscalls",
        "--disable-nls",
    ])


def merge_newlib_nano(run, config):
    """Copy the nano libraries and newlib.h next to those of newlib."""
    nano = nano_dir(config) + "/" + config.NEWLIB_TUPLE
    dest = config.INSTALL_DIR + "/" + config.NEWLIB_TUPLE
    run.sh("""set -e; multilibs=$(%s --print-multi-lib)
for multilib in $multilibs; do
  from=%s/lib/${multilib%%%%;*}
  to=%s/lib/${multilib%%%%;*}
  for lib in libc libm libg libgloss; do
    cp $from/$lib.a $to/${lib}_nano.a
  done
  cp $from/crt0.o $to/crt0.o
done""" % (config.NEWLIB_CC_FOR_TARGET, nano, dest))
    run.sh("mkdir -p %s/include/newlib-nano" % dest)
    run.sh("cp %s/include/newlib.h %s/include/newlib-nano/newlib.h"
           % (nano, dest))


def picolibc(run, config):
    prefix = config.INSTALL_DIR + "/" + config.PICOLIBC_TUPLE
    run.new_dir()
    run.write("cross.txt", picolibc_cross_file(
        config.PICOLIBC_TUPLE, config.INSTALL_DIR,
        shlex.split(config.CFLAGS_FOR_TARGET)))
    run.setup(join_flags("%s setup %s %s" % (config.MESON, run.name,
                                             config.PICOLIBC_SRCDIR), [
        "--cross-file %s/cross.txt" % run.name,
        "--buildtype=minsize",
        "--prefix=" + prefix,
        "-Dincludedir=include",
        "-Dlibdir=lib",
        "-Dsysroot-install=true",
        "-Dsystem-libc=true",
        "-Dtests=false",
        config.PICOLIBC_TARGET_FLAGS,
    ]))
    run.sh("%s -C %s install" % (config.NINJA, run.name))


def picolibc_cross_file(triple, install_dir, cflags):
    """Meson reads the toolchain from a file."""
    cpu = "riscv32" if triple.startswith("riscv32") else "riscv64"
    endian = "big" if "be-" in triple else "little"
    # The first two are what the cross files of picolibc use.
    args = ", ".join("'%s'" % flag
                     for flag in ["-msave-restore", "-fno-common", *cflags])
    tool = install_dir + "/bin/" + triple
    return f"""\
[binaries]
c = ['{tool}-gcc', '-nostdlib']
cpp = ['{tool}-g++', '-nostdlib']
ar = '{tool}-ar'
as = '{tool}-as'
nm = '{tool}-nm'
strip = '{tool}-strip'
[host_machine]
system = 'unknown'
cpu_family = '{cpu}'
cpu = '{cpu}'
endian = '{endian}'
[properties]
c_args = [{args}]
cpp_args = [{args}]
skip_sanity_check = true
"""


def linux_headers(run, config):
    run.sh("mkdir -p %s/usr/" % config.SYSROOT)
    run.sh("cp -a %s %s/usr/" % (config.LINUX_HEADERS_SRCDIR, config.SYSROOT))


def install_headers(run, config, src, triple, cc):
    """Install only the headers of glibc or musl."""
    run.new_dir()
    run.configure(src, [
        "--host=" + triple,
        "--prefix=%s/usr" % config.SYSROOT,
        "--enable-shared",
        "--with-headers=" + config.LINUX_HEADERS_SRCDIR,
        "--disable-multilib",
        "--enable-kernel=3.0.0",
    ], env='CC="%s" BUILD_CC="%s"' % (cc, config.BUILD_CC))
    run.make("install-headers")


def glibc_headers(run, config):
    install_headers(run, config, config.GLIBC_SRCDIR, config.LINUX_TUPLE,
                    config.GLIBC_CC_FOR_TARGET)


def glibc(run, config, name):
    """Build glibc for one multilib.  NAME is from GLIBC_BUILD_NAMES.  Without
    --enable-multilib there is only the default one, and it needs no flags."""
    xlen, suffix, flags = config.XLEN, "", ""
    if config.MULTILIB_FLAGS == "--enable-multilib":
        multilibs = dict(zip(config.GLIBC_BUILD_NAMES.split(),
                             config.GLIBC_MULTILIB_NAMES.split()))
        arch, abi = multilibs[name].split("-")[:2]
        # A profile has its XLEN at the end: rva23u64_zacas.
        xlen = re.match(r"rv(?:[iab]\d+[us])?(\d+)", arch).group(1)
        suffix = "%s/%s" % (xlen, abi)
        flags = "-march=%s -mabi=%s" % (arch, abi)
    run.new_dir()
    run.configure(config.GLIBC_SRCDIR, [
        "--host=riscv%s%s-unknown-linux-gnu" % (xlen, config.ENDIAN_POSTFIX),
        "--prefix=/usr",
        "--disable-werror",
        "--enable-shared",
        "--enable-obsolete-rpc",
        "--with-headers=" + config.LINUX_HEADERS_SRCDIR,
        config.MULTILIB_FLAGS,
        "--enable-kernel=3.0.0",
        config.GLIBC_TARGET_FLAGS,
        "--libdir=/usr/lib" + suffix,
        "libc_cv_slibdir=/lib" + suffix,
        "libc_cv_rtlddir=/lib",
    ], env='BUILD_CC="%s" ' % config.BUILD_CC + target_env(
        config, config.GLIBC_CC_FOR_TARGET,
        "this-is-not-the-compiler-youre-looking-for", flags))
    run.make()
    install_in_sysroot(run, config, "install_root=" + config.SYSROOT)


def musl_headers(run, config):
    install_headers(run, config, config.MUSL_SRCDIR, config.MUSL_TUPLE,
                    config.MUSL_CC_FOR_TARGET)


def musl(run, config):
    run.new_dir()
    run.configure(config.MUSL_SRCDIR, [
        "--host=" + config.MUSL_TUPLE,
        "--prefix=" + config.SYSROOT,
        "--syslibdir=%s/lib" % config.SYSROOT,
        "--disable-werror",
        "--enable-shared",
        config.MUSL_TARGET_FLAGS,
    ], env=target_env(config, config.MUSL_CC_FOR_TARGET,
                      config.MUSL_CXX_FOR_TARGET))
    run.make()
    install_in_sysroot(run, config)
    # The loader is an absolute link to libc.so. Make it relative, so that the
    # toolchain can be moved.
    run.sh("find %s/lib -name 'ld-musl-*' -exec ln -sf libc.so {} \\;"
           % config.SYSROOT)


def uclibc(run, config):
    run.new_dir()
    run.write(".config", f"""\
# ARCH_USE_MMU is not set
UCLIBC_HAS_LINUXTHREADS=y
DO_C99_MATH=y
UCLIBC_HAS_UTMPX=y
UCLIBC_SUSV3_LEGACY=y
UCLIBC_SUSV3_LEGACY_MACROS=y
UCLIBC_SUSV4_LEGACY=y
UCLIBC_HAS_RESOLVER_SUPPORT=y
KERNEL_HEADERS="{config.LINUX_HEADERS_SRCDIR}"
RUNTIME_PREFIX="/"
DEVEL_PREFIX="/usr"
""")
    env = [
        'O="%s"' % realpath(run.name),
        "ARCH=riscv" + config.XLEN,
        "CROSS_COMPILE=%s-" % config.UCLIBC_TUPLE,
    ]
    make = '%s -C %s HOSTCC="%s" ' % (config.MAKE, config.UCLIBC_SRCDIR,
                                      config.BUILD_CC)
    run.sh(join_flags(env[0], [*env[1:], make + "olddefconfig"]))
    run.sh(join_flags(env[0], [
        *env[1:],
        "PREFIX=" + config.SYSROOT,
        'UCLIBC_EXTRA_CFLAGS="%s"' % config.CFLAGS_FOR_TARGET,
        'UCLIBC_EXTRA_CPPFLAGS="%s"' % config.CXXFLAGS_FOR_TARGET,
        make + "install",
    ]))
    lib = config.SYSROOT + "/usr/lib/"
    run.sh("cp -a %s/lib/*.so %s/lib/*.so.* %s" % (run.name, run.name, lib))
    run.sh("ln -f %scrt1.o %sScrt1.o" % (lib, lib))


LIBC_STEPS = {
    "build-linux-headers": linux_headers,
    "build-newlib": newlib,
    "build-newlib-nano": newlib_nano,
    "merge-newlib-nano": merge_newlib_nano,
    "build-picolibc": picolibc,
    "build-glibc-linux-headers": glibc_headers,
    "build-musl-linux-headers": musl_headers,
    "build-musl-linux": musl,
    "build-uclibc-linux": uclibc,
}
GLIBC_PREFIX = "build-glibc-linux-"
