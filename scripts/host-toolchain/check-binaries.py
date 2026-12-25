#!/usr/bin/env python3
"""Check that the host programs in a directory run on old systems.

A program may need only the libraries of glibc, up to a given version, and must
not have a run path that leaves the directory.

Usage: check-binaries.py [--glibc 2.17] DIR
"""

import argparse
import os
import platform
import re
import subprocess
import sys
from pathlib import Path

# e_machine of the host programs.
MACHINES = {"x86_64": 62, "aarch64": 183}

GLIBC_LIBRARIES = re.compile(
    r"(ld-linux.*|lib(c|m|dl|rt|pthread|util|resolv))\.so\.\d+$")


def elf_machine(path):
    """Return e_machine of an executable or a shared library, or None."""
    with path.open("rb") as file:
        header = file.read(20)
    if len(header) < 20 or header[:4] != b"\x7fELF":
        return None
    order = "little" if header[5] == 1 else "big"
    if int.from_bytes(header[16:18], order) not in (2, 3):
        return None
    return int.from_bytes(header[18:20], order)


def version(text):
    return tuple(int(part) for part in text.split("."))


def problems(dump, path, top, glibc, own_libraries):
    """Yield what is wrong in the output of readelf -d -V for PATH."""
    for paths in re.findall(r"\((?:RPATH|RUNPATH)\).*\[(.*)\]", dump):
        for item in paths.split(":"):
            real = os.path.normpath(
                re.sub(r"\$(ORIGIN|\{ORIGIN\})", str(path.parent), item))
            if real != str(top) and not real.startswith(str(top) + os.sep):
                yield "run path outside the directory: %s" % item
    for name in re.findall(r"\(NEEDED\).*\[(.*)\]", dump):
        if name not in own_libraries and not GLIBC_LIBRARIES.match(name):
            yield "needs %s" % name
    # A library can also define such versions, in another section.
    needs = dump.partition("Version needs section")[2]
    needed = set(re.findall(r"Name: GLIBC_([\d.]+)", needs))
    for item in sorted(needed, key=version):
        if version(item) > version(glibc):
            yield "needs glibc %s" % item


def main():
    parser = argparse.ArgumentParser(
        description="Check that host programs run on old systems.")
    parser.add_argument("--glibc", default="2.17",
                        help="the newest glibc version to allow")
    parser.add_argument("dir", type=Path)
    args = parser.parse_args()

    top = args.dir.resolve()
    machine = MACHINES.get(platform.machine())
    if machine is None:
        sys.exit("unknown host: " + platform.machine())
    files = [path for path in sorted(top.rglob("*"))
             if path.is_file() and not path.is_symlink()
             and elf_machine(path) == machine]
    if not files:
        sys.exit("no host programs in %s" % top)
    own_libraries = {link.name for file in files
                     for link in file.parent.glob("*.so*")}
    bad = 0
    for path in files:
        dump = subprocess.run(["readelf", "-W", "-d", "-V", str(path)],
                              check=True, stdout=subprocess.PIPE,
                              universal_newlines=True,
                              env={**os.environ, "LC_ALL": "C"}).stdout
        for problem in problems(dump, path, top, args.glibc, own_libraries):
            print("%s: %s" % (path.relative_to(top), problem))
            bad += 1
    print("%d host programs, %d problems" % (len(files), bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
