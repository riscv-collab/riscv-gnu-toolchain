#!/usr/bin/env python3
"""Check that the host programs in a directory only need the libraries of glibc.

Everything else must be linked statically, so that the programs also run on
other systems. A run path must not leave the directory.

Usage: check-host-binaries.py [option]... DIR
"""

import argparse
import fnmatch
import os
import re
import subprocess
import sys
from pathlib import Path

C_LIBRARIES = re.compile(
    r"(ld-linux.*|lib(c|m|dl|rt|pthread|util|resolv))\.so\.\d+$"
    r"|(ld64|libc\.musl-).*\.so\.\d+$")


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


def problems(dump, path, top, glibc=None, allow=()):
    """Yield what is wrong in the output of readelf -l -d -V for PATH."""
    run_path = []
    for paths in re.findall(r"\((?:RPATH|RUNPATH)\).*\[(.*)\]", dump):
        for item in paths.split(":"):
            real = os.path.normpath(
                re.sub(r"\$(ORIGIN|\{ORIGIN\})", str(path.parent), item))
            run_path.append(Path(real))
            if real != str(top) and not real.startswith(str(top) + os.sep):
                yield "run path outside the directory: %s" % item
    if "INTERP" not in dump:
        # A library can need another one that is installed next to it.
        run_path.append(path.parent)
    for name in re.findall(r"\(NEEDED\).*\[(.*)\]", dump):
        if not (C_LIBRARIES.match(name)
                or any((where / name).exists() for where in run_path)
                or any(fnmatch.fnmatch(name, pattern) for pattern in allow)):
            yield "needs %s" % name
    if glibc:
        # A library can also define such versions, in another section.
        needs = dump.partition("Version needs section")[2]
        needed = set(re.findall(r"Name: GLIBC_([\d.]+)", needs))
        for item in sorted(needed, key=version):
            if version(item) > version(glibc):
                yield "needs glibc %s" % item


def main():
    parser = argparse.ArgumentParser(
        description="Check that host programs only need the libraries of "
                    "glibc.")
    parser.add_argument("--glibc", metavar="VERSION",
                        help="the newest glibc version to allow")
    parser.add_argument("--allow", action="append", default=[],
                        metavar="PATTERN",
                        help="another library to allow, such as 'libpython3*'")
    parser.add_argument("--newer", type=Path, metavar="FILE",
                        help="only check programs that are newer than FILE")
    parser.add_argument("dir", type=Path)
    args = parser.parse_args()

    top = args.dir.resolve()
    machine = elf_machine(Path(sys.executable).resolve())
    oldest = args.newer.stat().st_mtime if args.newer else 0
    files = [path for path in sorted(top.rglob("*"))
             if path.is_file() and not path.is_symlink()
             and path.stat().st_mtime >= oldest
             and elf_machine(path) == machine]
    bad = 0
    for path in files:
        dump = subprocess.run(["readelf", "-W", "-l", "-d", "-V", str(path)],
                              check=True, stdout=subprocess.PIPE,
                              universal_newlines=True,
                              env={**os.environ, "LC_ALL": "C"}).stdout
        for problem in problems(dump, path, top, args.glibc, args.allow):
            print("%s: %s" % (path.relative_to(top), problem))
            bad += 1
    print("%d host programs, %d problems" % (len(files), bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
