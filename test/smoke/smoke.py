#!/usr/bin/env python3
"""Check that a toolchain can build programs that run.

Build a few small programs with each multilib of the compiler and run them:
static and dynamic for Linux, with the normal and the nano library for newlib.
A native compiler uses the C library of the system, which may not have a static
version, so there only the libraries of GCC are linked statically.
The programs stay in the output directory.

Usage: smoke.py --libc=newlib --cc=riscv64-unknown-elf-gcc \\
           --run=.../riscv-exec --out=DIR
"""

import argparse
import os
import shlex
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXPECTED = "smoke ok"
TIMEOUT = 60
MAX_LINES = 20

LINUX_MODES = {"dynamic": [], "static": ["-static"]}
# How to link a program for each C library.
MODES = {
    "newlib": {"normal": [], "nano": ["--specs=nano.specs"]},
    "linux": LINUX_MODES,
    "native": {"dynamic": [],
               "static-gcc": ["-static-libgcc", "-static-libstdc++"]},
    "musl": LINUX_MODES,
    "uclibc": LINUX_MODES,
    # The default memory layout is too small for a C++ program.
    "picolibc": {"semihost": ["--oslib=semihost", "--crt0=semihost",
                              "-Wl,--defsym=__flash_size=0x400000",
                              "-Wl,--defsym=__ram_size=0x400000"]},
}

# The startup code of picolibc needs machine mode, so its programs do not run
# on the user mode simulators.
BUILD_ONLY = {"picolibc"}

# (C library, mode, program) -> why it does not work yet.  Remove the entry
# when it is fixed: a program that works in spite of it is an error too.
KNOWN_FAILURES = {
    ("newlib", "nano", "cxx.cc"):
        "libstdc++ needs wide character functions that newlib-nano omits",
    ("uclibc", "dynamic", "thread.c"): "LinuxThreads does not work",
    ("uclibc", "static", "thread.c"): "LinuxThreads does not work",
}


def parse_multilibs(text):
    """Return {name: options} from the output of gcc --print-multi-lib."""
    multilibs = {}
    for line in text.split():
        directory, _, options = line.partition(";")
        name = "default" if directory == "." else directory
        multilibs[name] = ["-" + o for o in options.split("@") if o]
    return multilibs


def query(cc, option):
    return subprocess.run([cc, option], stdout=subprocess.PIPE, check=True,
                          universal_newlines=True).stdout.strip()


def run(command):
    """Run COMMAND.  Return what went wrong, or None, and its output."""
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=TIMEOUT,
                              universal_newlines=True, errors="replace")
    except subprocess.TimeoutExpired as error:
        output = error.stdout or b""
        return "timeout", output.decode(errors="replace")
    except OSError as error:
        return str(error), ""
    if done.returncode:
        return "exit status %d" % done.returncode, done.stdout
    return None, done.stdout


def try_program(build, execute):
    """Build a program, and run it unless EXECUTE is None.

    Return None if it works, or else a report.
    """
    for step, command in (("build", build), ("run", execute)):
        if command is None:
            continue
        problem, output = run(command)
        if step == "run" and not problem and output.strip() != EXPECTED:
            problem = "wrong output"
        if problem:
            lines = output.splitlines()
            if len(lines) > MAX_LINES:
                lines[MAX_LINES:] = ["(%d more lines)"
                                     % (len(lines) - MAX_LINES)]
            return "%s: %s\n  %s\n%s" % (
                step, problem, " ".join(map(shlex.quote, command)),
                "".join("  | %s\n" % line for line in lines))
    return None


def check(name, build, execute, known):
    """Return the result of one program and the text to print.

    KNOWN says why the program is expected to fail, or is None.
    """
    report = try_program(build, execute)
    if known:
        result = "XFAIL" if report else "XPASS"
        return result, "%s: %s: %s\n" % (result, name, known)
    if report:
        return "FAIL", "FAIL: %s: %s" % (name, report)
    return "PASS", "PASS: %s\n" % name


def find_cases(args):
    """Return the arguments of check() for each program to try."""
    cxx = args.cc[:-len("gcc")] + "g++"
    sources = [(args.cc, "c.c", ["-lm"]), (cxx, "cxx.cc", [])]
    if "dynamic" in MODES[args.libc]:
        sources.append((args.cc, "thread.c", ["-pthread"]))

    cases = []
    multilibs = parse_multilibs(query(args.cc, "--print-multi-lib"))
    for multilib, options in multilibs.items():
        for mode, link in MODES[args.libc].items():
            directory = args.out / multilib / mode
            directory.mkdir(parents=True, exist_ok=True)
            for compiler, source, libs in sources:
                program = str(directory / Path(source).stem)
                execute = shlex.split(args.run) + [program, "arg"]
                cases.append((
                    "%s %s %s" % (multilib, mode, source),
                    [compiler, *options, *link, "-O2", str(HERE / source),
                     "-o", program, *libs],
                    None if args.libc in BUILD_ONLY else execute,
                    KNOWN_FAILURES.get((args.libc, mode, source))))
    return cases


def main():
    parser = argparse.ArgumentParser(
        description="Build and run small programs with each multilib.")
    parser.add_argument("--libc", required=True, choices=sorted(MODES))
    parser.add_argument("--cc", required=True, help="the C compiler, *gcc")
    parser.add_argument("--run", required=True,
                        help="command that runs a RISC-V program")
    parser.add_argument("--out", required=True, type=Path,
                        help="directory for the programs")
    args = parser.parse_args()

    cases = find_cases(args)
    count = Counter()
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        for result, text in pool.map(lambda case: check(*case), cases):
            sys.stdout.write(text)
            count[result] += 1
    print("%s: %s%s" % (args.libc, ", ".join(
        "%d %s" % (count[r], r) for r in sorted(count)) or "nothing to test",
        " (only built, not run)" if args.libc in BUILD_ONLY else ""))
    return 1 if count["FAIL"] or count["XPASS"] or not cases else 0


if __name__ == "__main__":
    sys.exit(main())
