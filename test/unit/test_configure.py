"""Unit tests for configure and for what the Makefile tells other scripts."""

import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

FAKE_GCC = """#!/bin/sh
echo "Configured with: /x/configure --with-arch=rv64gc --with-abi=lp64d" >&2
"""

# The system GCC for --enable-native. It also makes programs for the real host.
NATIVE_GCC = """#!/bin/sh
case "$*" in
  -dumpmachine) echo riscv64-linux-gnu ;;
  -v) echo "Configured with: /x/configure --with-arch=rv64gcv_zicond \\
--with-abi=lp64d %s" >&2 ;;
  *) exec "%s" "$@" ;;
esac
"""


class ConfigureTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name, "build")
        self.dir.mkdir()

    def run_in_dir(self, *command):
        run = subprocess.run(command, cwd=str(self.dir),
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             universal_newlines=True)
        self.assertEqual(run.returncode, 0, run.stdout)
        return run.stdout

    def configure(self, *options):
        self.run_in_dir(str(ROOT / "configure"), "--prefix=%s/i" % self.dir,
                        "--with-host-libs=system", *options)


class PrebuiltDejagnuTest(ConfigureTest):
    def test_arguments(self):
        runtest = self.dir.parent / "tools/bin/runtest"
        runtest.parent.mkdir(parents=True)
        runtest.write_text('#!/bin/sh\nprintf "<%s>" "$0" "$@"\n')
        runtest.chmod(0o755)
        self.configure("--with-prebuilt-dejagnu=../tools")
        self.assertEqual(
            self.run_in_dir("prebuilt-dejagnu/runtest", "--tool", "a b"),
            "<%s><--tool><a b>" % runtest.resolve())


class ArchTest(ConfigureTest):
    def results(self, *all_options):
        """Return the arch, the ABI and the tune option for each."""
        def run(options):
            with tempfile.TemporaryDirectory(dir=str(self.dir)) as build:
                subprocess.run([str(ROOT / "configure"), *options], cwd=build,
                               stdout=subprocess.PIPE, check=True)
                text = Path(build, "config.mk").read_text()
            return " ".join(re.findall(
                r"^WITH_(?:ARCH|ABI|TUNE) \?= --with-\w+=(.*)", text, re.M))
        with ThreadPoolExecutor(8) as pool:
            return list(pool.map(run, all_options))

    def test_default_abi(self):
        cases = [("rv64imac_zicond", "lp64"), ("rv32imc_zbkb_xfd", "ilp32"),
                 ("rv64gc_zba", "lp64d"), ("rv32i_m_a_f_d", "ilp32d"),
                 ("rva23u64_zvkng", "lp64d")]
        self.assertEqual(
            self.results(*(["--with-arch=" + arch] for arch, _ in cases)),
            [" ".join(case) for case in cases])

    def test_cpu(self):
        self.assertEqual(self.results(
            ["--with-cpu=sifive-u74"],
            ["--with-cpu=sifive-e21", "--with-tune=size"],
            ["--with-cpu=sifive-u74", "--with-arch=rv64imac_zba"]), [
                "rv64imafdc lp64d sifive-u74",
                "rv32imac ilp32 size",
                "rv64imac_zba lp64 sifive-u74"])

    def test_unknown_cpu(self):
        run = subprocess.run([str(ROOT / "configure"), "--with-cpu=sifive.u74"],
                             cwd=str(self.dir), stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, universal_newlines=True)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("unknown CPU: sifive.u74", run.stderr)


class LongArchTest(ConfigureTest):
    ARCH = "rv64gc" + "_zvl128b" * 30

    def plan(self, *options):
        """Return the commands, and check the length of the glibc names."""
        self.configure("--enable-linux", "--with-arch=" + self.ARCH, *options)
        commands = self.run_in_dir("make", "-n", "linux")
        names = re.findall(r"stamps/(build-glibc-linux-\S+)", commands)
        self.assertGreater(len(names), 1)
        self.assertLess(max(map(len, names)), 256)
        return commands

    def test_short_names(self):
        self.plan()

    def test_multilib_generator_gets_the_real_arch(self):
        commands = self.plan("--with-multilib-generator=rv64gc-lp64d--")
        self.assertIn("-march=%s -mabi=lp64d" % self.ARCH, commands)


class SourceDateTest(ConfigureTest):
    def test_new_date_does_not_build_again(self):
        srcs = [self.dir.parent / name for name in ["binutils", "gcc", "glibc"]]
        for src in srcs:
            src.mkdir()
        self.configure("--enable-linux", *["--with-%s-src=%s" % (src.name, src)
                                           for src in srcs])
        stamps = ["stamps/build-gcc-linux-stage%d" % n for n in (1, 2)]
        (self.dir / "stamps").mkdir()
        # Mark all steps as done, without running them.
        self.run_in_dir("make", "-t", *stamps)
        later = time.time() + 100
        for src in srcs:
            os.utime(str(src), (later, later))
        self.run_in_dir("make", "-q", *stamps)


class RebuildTest(ConfigureTest):
    def rebuild(self, component):
        run = subprocess.run(["make", "rebuild-" + component],
                             cwd=str(self.dir), stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, universal_newlines=True)
        return run.returncode, run.stdout

    def test_not_built(self):
        self.configure("--disable-gdb")
        status, out = self.rebuild("gdb")
        self.assertNotEqual(status, 0)
        self.assertIn("This configuration does not build gdb", out)
        status, out = self.rebuild("gcc")
        self.assertNotEqual(status, 0)
        self.assertIn("build-gcc-newlib-stage2 was not built here yet", out)

    def test_copied_qemu(self):
        old = self.dir.parent / "old"
        gcc = old / "bin/riscv64-unknown-elf-gcc"
        extensions = old / "share/riscv-exec/qemu-extensions.txt"
        for path in [gcc, old / "bin/qemu-riscv64", extensions]:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(FAKE_GCC)
            path.chmod(0o755)
        self.configure("--with-prebuilt-toolchain=../old",
                       "--with-components=gcc")
        status, out = self.rebuild("qemu")
        self.assertNotEqual(status, 0)
        self.assertIn("This configuration does not build qemu", out)

    def test_later_steps_do_not_run(self):
        self.configure()
        stamp = self.dir / "stamps/build-binutils-newlib"
        stamp.parent.mkdir()
        stamp.touch()
        os.utime(str(stamp), (1000, 1000))
        build = self.dir / stamp.name
        build.mkdir()
        (build / "Makefile").write_text("all install:; @echo run $@\n")
        status, out = self.rebuild("binutils")
        self.assertEqual(status, 0, out)
        self.assertIn("run all", out)
        self.assertIn("run install", out)
        self.assertEqual(stamp.stat().st_mtime, 1000)


class NativeReportTest(ConfigureTest):
    def report(self, option, test):
        """Return the output of "make report-gcc" when only TEST failed."""
        gcc = self.dir.parent / "gcc"
        gcc.write_text(NATIVE_GCC % (option, shutil.which("gcc")))
        gcc.chmod(0o755)
        src = self.dir.parent / "src"
        src.mkdir(exist_ok=True)
        self.configure("--enable-native", "--with-components=gcc",
                       "--with-gcc-src=%s" % src,
                       "--with-dejagnu-src=%s" % src,
                       "CC=%s" % gcc)
        (self.dir / "stamps").mkdir(exist_ok=True)
        self.run_in_dir("make", "-t", "stamps/check-gcc-native")
        results = self.dir / "build-gcc-native/gcc/testsuite/gcc/gcc.sum"
        results.parent.mkdir(parents=True, exist_ok=True)
        results.write_text("Running target unix\nFAIL: gcc.target/riscv/%s "
                           "-O2 (test for excess errors)\n" % test)
        return subprocess.run(["make", "report-gcc"], cwd=str(self.dir),
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              universal_newlines=True)

    def test_known_failures_use_the_defaults_of_gcc(self):
        for option, test, known in (
                ("--enable-default-pie", "pr122147.c", True),
                ("--disable-default-pie", "pr122147.c", False),
                ("--disable-default-pie", "pr105314.c", True),
                ("--enable-default-pie", "new.c", False)):
            with self.subTest(option=option, test=test):
                run = self.report(option, test)
                self.assertIn("Summary of gcc testsuite", run.stdout)
                self.assertEqual(run.returncode == 0, known, run.stdout)


class ListBuildDirsTest(ConfigureTest):
    def list_dirs(self, *options):
        self.configure(*options)
        return self.run_in_dir("make", "-s", "--no-print-directory",
                               "list-build-dirs").splitlines()

    def test_linux(self):
        self.assertEqual(self.list_dirs("--enable-linux"), [
            "binutils linux build-binutils-linux",
            "gcc linux build-gcc-linux-stage2",
            "libc linux build-glibc-linux-rv64gc-lp64d",
            "gdb linux build-gdb-linux"])

    def test_newlib(self):
        self.assertEqual(self.list_dirs("--disable-gdb"), [
            "binutils newlib build-binutils-newlib",
            "gcc newlib build-gcc-newlib-stage2",
            "libc newlib build-newlib",
            "libc newlib build-newlib-nano"])

    def test_picolibc(self):
        self.assertEqual(self.list_dirs("--enable-picolibc"), [
            "binutils picolibc build-binutils-newlib",
            "gcc picolibc build-gcc-picolibc-stage2",
            "libc picolibc build-picolibc",
            "gdb picolibc build-gdb-newlib"])

    def test_only_what_is_built(self):
        gcc = self.dir.parent / "old/bin/riscv64-unknown-linux-gnu-gcc"
        gcc.parent.mkdir(parents=True)
        gcc.write_text(FAKE_GCC)
        gcc.chmod(0o755)
        self.assertEqual(self.list_dirs(
            "--enable-linux", "--with-prebuilt-toolchain=../old",
            "--with-components=gcc,libc"), [
                "gcc linux build-gcc-linux-stage2",
                "libc linux build-glibc-linux-rv64gc-lp64d"])


if __name__ == "__main__":
    unittest.main()
