#!/usr/bin/env python3
"""Record the commands that each build configuration runs, and compare them.

The real configure script and the real build run from start to end, but on
fake source trees and fake tools. The fakes only log how they were called, so
a full run takes seconds and does not depend on the host or the submodules.

Usage:
  golden.py                  compare every configuration with its golden file
  golden.py linux musl       compare only these
  golden.py --update [...]   rewrite the golden files
"""

import argparse
import difflib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent

CHECK = ["check-gcc", "check-binutils", "check-gdb", "check-dhrystone"]

PREBUILT = "--with-prebuilt-toolchain=../prebuilt"
# The build must take these over from the GCC of the prebuilt toolchain.
PREBUILT_GCC = """#!/bin/sh
echo "Configured with: /x/configure --with-arch=rv64imac --with-abi=lp64 \
--with-tune=rocket '--with-specs=%{!mcmodel*:-mcmodel=medany}' \
--enable-default-pie --disable-multilib" >&2
"""

# A host GCC for --enable-native. It also makes programs for the real host.
NATIVE_GCC = """#!/bin/sh
case "$*" in
  -dumpmachine) echo riscv64-linux-gnu ;;
  -dumpversion) echo 1 ;;
  -v) echo "Configured with: ../src/configure --with-pkgversion='x y' \
--enable-default-pie --with-abi=lp64d --with-tune=x --with-arch=rv64gcv" >&2 ;;
  *) exec "%s" "$@" ;;
esac
"""

REBUILD = ["rebuild-binutils", "rebuild-gcc", "rebuild-libc"]

# name -> (configure options, make goals). The default here is
# --with-host-libs=system, because the static ones need a download.
CONFIGS = {
    "newlib": ([], ["all", *CHECK, "check-gcc-newlib-nano",
                    "check-smoke"]),
    "newlib-multilib": (["--enable-multilib"], ["all", "check-gcc"]),
    "newlib-multilib-generator": (
        ["--with-multilib-generator=rv32imac-ilp32--;rv64gc-lp64d--",
         "--with-cmodel=medany"], ["all"]),
    "newlib-rv32e": (["--with-arch=rv32emac"], ["all"]),
    "newlib-big-endian": (["--with-endian=big"], ["all"]),
    "newlib-spike": (["--with-sim=spike", "--enable-multilib"],
                     ["all", "check-gcc", "check-smoke"]),
    "newlib-llvm": (["--enable-llvm"], ["all"]),
    "linux": (["--enable-linux"], ["all", *CHECK, "check-glibc-linux",
                                    "check-smoke"]),
    "linux-multilib": (["--enable-linux", "--enable-multilib"],
                       ["all", "check-gcc"]),
    "linux-rv32": (["--enable-linux", "--with-arch=rv32gc"], ["all"]),
    "linux-llvm": (["--enable-linux", "--enable-llvm"], ["all"]),
    "linux-native": (["--enable-linux"], ["linux-native"]),
    "linux-options": (
        ["--enable-linux", "--disable-gdb", "--enable-strip",
         "--enable-debug-info", "--enable-default-pie", "--enable-host-gcc",
         "--enable-gcc-checking", "--enable-libsanitizer",
         "--enable-qemu-system", "--without-system-zlib", "--with-guile=no",
         "--with-tune=rocket", "--with-isa-spec=2.2", "--with-cmodel=medany",
         "--with-languages=c,c++", "--with-target-cflags=-DC_FLAG",
         "--with-target-cxxflags=-DCXX_FLAG",
         "--with-extra-multilib-test=rv64gcv-lp64d"],
        ["all", "check-gcc", "build-sim"]),
    "musl": (["--enable-musl"], ["all", "check-smoke"]),
    "musl-llvm": (["--enable-musl", "--enable-llvm"], ["all"]),
    "uclibc": (["--enable-uclibc"], ["all", "check-smoke"]),
    "picolibc": (["--enable-picolibc"], ["all", "check-smoke"]),
    "native": (["--enable-native"], ["all", "check-gcc", "check-binutils",
                                     "check-smoke"]),
    "native-gcc": (["--enable-native", "--with-components=gcc",
                    "--enable-bootstrap", "--with-host-libs=static"],
                   ["all"]),
    "newlib-static-host-libs": (
        ["--with-host-libs=static", "--enable-llvm"], ["all", "build-sim"]),
    "linux-prebuilt-tests": (
        ["--enable-linux", "--with-prebuilt-qemu=../testtools",
         "--with-prebuilt-dejagnu=../testtools"],
        ["all", "build-sim", "check-gcc", "check-binutils"]),
    "linux-rebuild": (
        ["--enable-linux", "--enable-llvm"],
        ["all", "build-sim", *REBUILD, "rebuild-gdb", "rebuild-llvm",
         "rebuild-qemu"]),
    "newlib-rebuild": ([], ["all", *REBUILD]),
    "picolibc-rebuild": (["--enable-picolibc"], ["all", *REBUILD]),
    "newlib-prebuilt": ([PREBUILT, "--with-components=gcc"],
                        ["all", "check-gcc"]),
    "linux-prebuilt": (["--enable-linux", PREBUILT,
                        "--with-components=binutils,libc,qemu"], ["all"]),
    "musl-prebuilt": (["--enable-musl", PREBUILT,
                       "--with-components=gcc,llvm"], ["all"]),
}

SOURCES = ["gcc", "binutils", "newlib", "picolibc", "glibc", "musl", "uclibc",
           "gdb", "qemu", "spike", "pk", "llvm", "dejagnu"]

# Make variables passed to every build, to keep the log independent of -j and
# to log the smoke test instead of running it.
MAKE_VARS = ["LLVM_PARALLEL_JOBS=4", "SMOKE=smoke.py"]
HOST_LIBS = ["gmp", "zlib", "libffi", "pcre2", "mpfr", "mpc", "isl", "zstd",
             "expat", "ncurses", "dtc", "glib", "libslirp"]


# Environment that the build sets for a step, logged when not empty.
ENV_VARS = ["CC", "CXX", "CFLAGS", "CXXFLAGS", "ASFLAGS", "CC_FOR_TARGET",
            "AR", "NM", "RANLIB", "STRIP", "CC_FOR_BUILD", "CXX_FOR_BUILD",
            "BUILD_CC", "O", "ARCH", "PREFIX", "CROSS_COMPILE", "UCLIBC_EXTRA_CFLAGS",
            "UCLIBC_EXTRA_CPPFLAGS", "RISC_V_SYSROOT",
            "RISCV_EXEC_SIMULATOR_DIR", "PK_PATH"]

# One fake program for all tools. It acts by the name it is called with.
FAKE_TOOL = r'''#!/bin/bash
name=$(basename "$0")
log() {
  {
    echo "@ $PWD"
    echo "$name"
    for v in @ENV_VARS@; do [ -z "${!v}" ] || echo "  env $v=${!v}"; done
    for a in "$@"; do echo "  $a"; done
  } >> "@LOG@"
}
case "$name" in
  configure)
    log "$@"
    # The sub-make logs its goals and variables when it reads this file.
    cat > Makefile <<'EOF'
$(file >>@LOG@,@ $(CURDIR))
$(file >>@LOG@,make)
$(foreach g,$(MAKECMDGOALS),$(file >>@LOG@,  $(g)))
$(foreach v,RISC_V_SYSROOT RISCV_EXEC_SIMULATOR_DIR PK_PATH,$(if $($(v)),$(file >>@LOG@,  env $(v)=$($(v)))))
$(if $(value MAKEOVERRIDES),$(file >>@LOG@,  $(MAKEOVERRIDES)))
.DEFAULT: ; @:
all: ; @:
EOF
    touch pk ;;
  ninja)
    log "$@"
    while [ "$1" != -C ]; do shift; done
    mkdir -p "$2/lib/@TUPLE@"
    touch "$2/lib/@TUPLE@/"{libc++,libunwind}.so ;;
  meson)
    log "$@"
    while [ "$1" != --cross-file ]; do shift; done
    sed 's/^/  cross /' "$2" >> "@LOG@" ;;
  *-gcc)
    case "$*" in
      --print-multi-lib) echo ".;" ;;
      *) log "$@"; exit 1 ;;   # Stops check-dhrystone after one compile.
    esac ;;
  *) log "$@" ;;
esac
'''

FAKE_UCLIBC_MAKEFILE = r'''
$(file >>@LOG@,@ uclibc source)
$(file >>@LOG@,make)
$(foreach g,$(MAKECMDGOALS),$(file >>@LOG@,  $(g)))
$(foreach v,@ENV_VARS@,$(if $($(v)),$(if $(filter environment,$(origin $(v))),$(file >>@LOG@,  env $(v)=$($(v))))))
olddefconfig: ; @sed 's/^/  config /' $(O)/.config >> @LOG@
install:
	@mkdir -p $(O)/lib $(PREFIX)/usr/lib
	@touch $(O)/lib/libc.so $(O)/lib/libc.so.1 $(PREFIX)/usr/lib/crt1.o
'''


def write(path, text, executable=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    if executable:
        path.chmod(0o755)


def setup(work, tuples):
    """Create the fake sources, tools and installed files under WORK."""
    def fill(text):
        return (text.replace("@LOG@", str(work / "log"))
                .replace("@ENV_VARS@", " ".join(ENV_VARS))
                .replace("@TUPLE@", tuples))

    tool = fill(FAKE_TOOL)
    for name in SOURCES:
        write(work / "src" / name / "configure", tool, executable=True)
    write(work / "src/uclibc/Makefile", fill(FAKE_UCLIBC_MAKEFILE))
    write(work / "src/linux-headers/include/linux/version.h", "")
    # What scripts/riscv-exec/update-extensions reads.
    names = [f"zfake{c}" for c in "abcdefghij"]
    write(work / "src/qemu/target/riscv/cpu.c", "".join(
        f'MULTI_EXT_CFG_BOOL("{n}", ext_{n}, false),\n' for n in names))
    write(work / "src/spike/disasm/isa_parser.cc", "".join(
        f'if (ext_str == "{n}") {{}}\n' for n in names))
    for name in ["cmake", "ninja", "meson", "smoke.py"]:
        write(work / "tools" / name, tool, executable=True)

    # Real tools, at the same path on every host.
    for name in ["gcc", "g++", "ar", "nm", "ranlib", "strip", "python3"]:
        write(work / "tools" / name,
              f'#!/bin/sh\nexec "{shutil.which(name)}" "$@"\n',
              executable=True)

    # A fixed commit, so that the GCC package version is stable.
    git_env = {"PATH": os.environ["PATH"], "HOME": str(work),
               "GIT_CONFIG_NOSYSTEM": "1"}
    for role in ["AUTHOR", "COMMITTER"]:
        git_env.update({f"GIT_{role}_NAME": "golden",
                        f"GIT_{role}_EMAIL": "golden@example.com",
                        f"GIT_{role}_DATE": "2000-01-01T00:00:00Z"})
    gcc = work / "src/gcc"
    for cmd in (["init", "-q"], ["commit", "-q", "--allow-empty", "-m", "x"]):
        subprocess.run(["git", "-C", gcc, *cmd], env=git_env, check=True)
    (gcc / ".git/info/exclude").write_text("*\n")

    prebuilt = work / "prebuilt"
    write(prebuilt / f"bin/{tuples}-gcc", PREBUILT_GCC, executable=True)
    for name in ["bin/qemu-riscv64", "share/riscv-exec/qemu-extensions.txt",
                 "bin/runtest", f"lib/gcc/{tuples}/1/old", "lib/clang/1/old",
                 "copied"]:
        write(prebuilt / name, "")

    for name in ["qemu-riscv64", "runtest"]:
        write(work / "testtools/bin" / name, tool, executable=True)

    # The build must not download the host libraries.
    for name in ["check-write-permission", *(
            f"build-host-lib-{lib}" for lib in HOST_LIBS)]:
        write(work / "build/stamps" / name, "")
    write(work / "tools/pkg-config", tool, executable=True)

    # Files that the build copies from its own install and build trees.
    prefix = work / "prefix"
    for lib in ["libc.a", "libm.a", "libg.a", "libgloss.a", "crt0.o"]:
        write(work / "build/install-newlib-nano" / tuples / "lib" / lib, "")
    write(work / "build/install-newlib-nano" / tuples / "include/newlib.h", "")
    (prefix / "sysroot").mkdir(parents=True)
    if "musl" in tuples:
        lib = prefix / "sysroot/lib"
        lib.mkdir()
        (lib / "ld-musl-fake.so.1").symlink_to(lib / "libc.so")
    (prefix / tuples / "lib").mkdir(parents=True)
    (prefix / tuples / "bin").mkdir(parents=True)
    for xlen in ["32", "64"]:
        for osname in ["elf", "linux-gnu"]:
            write(prefix / f"bin/riscv{xlen}-unknown-{osname}-gcc", tool,
                  executable=True)
    if tuples.endswith("-elf"):
        # Newlib asks the compiler for its multilibs.
        write(prefix / f"bin/{tuples}-gcc", tool, executable=True)


def target_tuple(options):
    text = " ".join(options)
    osname = next((o for o in ["linux", "musl", "uclibc"]
                   if f"--enable-{o}" in options), "elf")
    osname = {"linux": "linux-gnu", "musl": "linux-musl",
              "uclibc": "linux-uclibc"}.get(osname, osname)
    xlen = "32" if "--with-arch=rv32" in text else "64"
    endian = "be" if "--with-endian=big" in options else ""
    return f"riscv{xlen}{endian}-unknown-{osname}"


def normalize(text, work):
    for path, name in [(work / "prefix", "<prefix>"), (work / "src", "<src>"),
                       (work / "build", "<build>"), (work, "<work>"),
                       (ROOT, "<root>")]:
        text = text.replace(str(path), name)
    text = re.sub(r"<work>/tmp\.\w+", "<tmp>", text)
    lines = []
    for line in text.splitlines():
        for var in MAKE_VARS:
            line = line.replace(var, "")
        # Spaces between flags come from empty variables and mean nothing.
        indent = "  " if line.startswith("  ") else ""
        line = indent + " ".join(line.split())
        if line.strip():
            lines.append(line + "\n")
    return "".join(lines)


def steps(text):
    """Group the log by directory, so that the order of unrelated steps does
    not matter. The order inside one directory is kept."""
    groups = {}
    for block in re.split(r"^@ ", text, flags=re.M)[1:]:
        where, _, body = block.partition("\n")
        groups.setdefault(where, []).append(body)
    return "".join(f"[{w}]\n" + "".join(b) + "\n"
                   for w, b in sorted(groups.items()))


def installed(prefix):
    """List the installed files, with the target of each symlink."""
    lines = []
    for path in sorted(prefix.rglob("*")):
        if path.is_symlink():
            lines.append(f"{path} -> {os.readlink(path)}\n")
        elif path.is_file():
            lines.append(f"{path}\n")
    return "".join(lines)


def record(name):
    options, goals = CONFIGS[name]
    with tempfile.TemporaryDirectory(prefix="golden-") as tmp:
        work = Path(tmp).resolve()
        if ROOT in work.parents:
            # The build would take the fake sources for submodules.
            raise RuntimeError("set TMPDIR to a directory outside the repo")
        setup(work, target_tuple(options))
        if "--enable-native" in options:
            write(work / "tools/gcc", NATIVE_GCC % shutil.which("gcc"),
                  executable=True)
            shutil.copy(work / "tools/gcc", work / "prefix/bin/gcc")
            for tool in ["as", "ld"]:
                (work / "tools" / tool).symlink_to(shutil.which(tool))
        build = work / "build"
        # Nothing else from the caller's environment may reach the build.
        env = {"HOME": str(work), "LC_ALL": "C", "TMPDIR": str(work),
               # The default depends on the memory of the host.
               "FLANG_PARALLEL_COMPILE_JOBS": "2",
               "PATH": f"{work}/tools:/usr/local/bin:/usr/bin:/bin"}
        srcs = [f"--with-{s}-src={work}/src/{s}" for s in SOURCES]
        srcs.append(f"--with-linux-headers-src={work}/src/linux-headers/include")
        make = shutil.which("gmake") or "make"
        for cmd in ([ROOT / "configure", f"--prefix={work}/prefix", *srcs,
                     "--with-host-libs=system", *options],
                    [make, *MAKE_VARS, *goals]):
            run = subprocess.run(cmd, cwd=build, env=env, text=True,
                                 stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT,
                                 stdin=subprocess.DEVNULL)
            if run.returncode:
                tail = "\n".join(run.stdout.splitlines()[-15:])
                raise RuntimeError(f"{name}: {cmd[0]} failed\n{tail}")
            warning = re.search(r"^\S+:\d+: warning: .*", run.stdout, re.M)
            if warning:
                raise RuntimeError(f"{name}: {warning[0]}")
        log = normalize((work / "log").read_text(), work)
        files = normalize(installed(work / "prefix"), work)
    head = "".join(" ".join(["#", tool, *words]) + "\n"
                   for tool, words in [("configure", options), ("make", goals)])
    return head + "\n" + steps(log) + "[installed files]\n" + files


def main():
    parser = argparse.ArgumentParser(
        description="Compare the commands of each build configuration with "
                    "the recorded ones.")
    parser.add_argument("--update", action="store_true",
                        help="rewrite the golden files")
    parser.add_argument("names", nargs="*", metavar="NAME",
                        help="configurations (default: all)")
    args = parser.parse_args()
    unknown = set(args.names) - set(CONFIGS)
    if unknown:
        parser.error(f"unknown: {', '.join(sorted(unknown))}; "
                     f"known: {', '.join(CONFIGS)}")
    names = args.names or list(CONFIGS)

    def attempt(name):
        try:
            return record(name), None
        except RuntimeError as err:
            return None, str(err)

    failed = False
    with ThreadPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
        for name, (text, error) in zip(names, pool.map(attempt, names)):
            path = HERE / f"{name}.txt"
            if error:
                print(f"ERROR {error}")
                failed = True
            elif args.update:
                path.write_text(text)
                print(f"wrote {path.name}")
            else:
                old = path.read_text() if path.exists() else ""
                print(("ok    " if old == text else "DIFF  ") + name)
                if old != text:
                    failed = True
                    sys.stdout.writelines(difflib.unified_diff(
                        old.splitlines(True), text.splitlines(True),
                        path.name, "now"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
