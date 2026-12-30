"""What differs between the C libraries that the toolchain can use."""

from collections import namedtuple

Libc = namedtuple("Libc", [
    "name",         # as in "make <name>"
    "var",          # prefix of its *_CC_FOR_TARGET variables in the Makefile
    "linux",        # runs on Linux, with a sysroot
    "languages",    # default languages of the final GCC
    "multilib",     # Makefile variable with the multilib flags of GCC
    "sanitizer",    # libsanitizer can be built
    "stage1_sysroot",   # the first GCC knows the sysroot (Linux only)
    "stage1",       # more flags for the first GCC
    "stage2",       # more flags for the final GCC
])

LIBCS = [
    Libc("newlib", "NEWLIB", linux=False, languages='"c,c++"',
         multilib="GCC_MULTILIB_FLAGS", sanitizer=False, stage1_sysroot=False,
         stage1=["--disable-tls"],
         stage2=["--disable-shared", "--enable-tls"]),
    Libc("picolibc", "PICOLIBC", linux=False, languages='"c,c++"',
         multilib=None, sanitizer=False, stage1_sysroot=False,
         stage1=["--enable-tls", "--with-picolibc"],
         stage2=["--disable-shared", "--enable-tls", "--with-picolibc"]),
    Libc("linux", "GLIBC", linux=True, languages='"c,c++,fortran"',
         multilib="MULTILIB_FLAGS", sanitizer=True, stage1_sysroot=True,
         stage1=["--enable-tls", "--with-newlib"],
         stage2=["--enable-shared", "--enable-tls"]),
    # No libsanitizer for now:
    # https://github.com/google/sanitizers/issues/1080
    Libc("musl", "MUSL", linux=True, languages='"c,c++"',
         multilib=None, sanitizer=False, stage1_sysroot=False,
         stage1=["--enable-tls"],
         stage2=["--enable-shared", "--enable-tls"]),
    Libc("uclibc", "UCLIBC", linux=True, languages='"c,c++"',
         multilib=None, sanitizer=False, stage1_sysroot=False,
         stage1=["--enable-tls"],
         stage2=["--disable-shared", "--enable-tls"]),
]
