"""What differs between the C libraries that the toolchain can use."""

from collections import namedtuple

Libc = namedtuple("Libc", [
    "name",         # as in "make <name>"
    "var",          # prefix of its *_CC_FOR_TARGET variables in the Makefile
    "linux",        # runs on Linux, with a sysroot
])

# Picolibc has the same tuple as newlib and uses its binutils and GDB.
LIBCS = [
    Libc("newlib", "NEWLIB", linux=False),
    Libc("linux", "GLIBC", linux=True),
    Libc("musl", "MUSL", linux=True),
    Libc("uclibc", "UCLIBC", linux=True),
]
