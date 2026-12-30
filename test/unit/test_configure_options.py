"""Unit tests for the options of configure."""

import os
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from configure.errors import Error  # noqa: E402
from configure.options import (GROUPS, OPTIONS, Arguments,  # noqa: E402
                               check_prefix, help_text)
from configure.settings import check_abi, default_abi  # noqa: E402


class ArgumentsTest(unittest.TestCase):
    def test_forms(self):
        for args, values in [
                (["--enable-llvm"], {"enable_llvm": "yes"}),
                (["-enable-llvm=no"], {"enable_llvm": "no"}),
                (["--enable-gdb", "--disable-gdb"], {"enable_gdb": "no"}),
                (["--without-system-zlib"], {"with_system_zlib": "no"}),
                (["--without-tune"], {"with_tune": "no"}),
                (["--with-guile"], {"with_guile": "yes"}),
                (["--with-target_cflags=-O1 -DA=b"],
                 {"with_target_cflags": "-O1 -DA=b"}),
                (["--with-abi="], {"with_abi": None}),
                (["--with-abi=default"], {"with_abi": None}),
                (["--with-gcc-src=/a", "--with-gcc-src=default"],
                 {"with_gcc_src": None})]:
            with self.subTest(args):
                self.assertEqual(Arguments(args).values, values)

    def test_prefix_and_variables(self):
        arguments = Arguments(["--prefix", "/a", "CC=gcc -m64", "X=a=b"])
        self.assertEqual(arguments.prefix, "/a")
        self.assertEqual(dict(arguments.variables),
                         {"CC": "gcc -m64", "X": "a=b"})
        self.assertEqual(check_prefix("/a//"), "/a")
        with self.assertRaises(Error):
            check_prefix("a")

    def test_errors(self):
        for arg, message in [
                ("--enable-lvm", "--enable-lvm. Did you mean --enable-llvm?"),
                ("--disable-lvm", "Did you mean --disable-llvm?"),
                ("--enable-arch=rv64gc", "Did you mean --with-arch?"),
                ("--with-something", "unknown option: --with-something"),
                ("--pre=/x", "Did you mean --prefix?"),
                ("--foo", "unknown option: --foo"),
                ("--libdir=/l", "unknown option: --libdir=/l"),
                ("--disable-option-checking", "unknown option"),
                ("riscv64", "unknown option: riscv64"),
                ("--disable-llvm=yes", "unknown option"),
                ("--enable-llvm=maybe", "can only be yes or no"),
                ("--with-sim=x", "can only be qemu, spike, gdb"),
                ("--with-arch", "--with-arch needs a value: --with-arch=ISA"),
                ("--without-arch", "cannot be turned off"),
                ("--prefix", "--prefix needs a value")]:
            with self.subTest(arg), self.assertRaises(Error) as caught:
                Arguments([arg])
            self.assertIn(message, str(caught.exception))
        with self.assertRaises(Error) as caught:
            Arguments(["--foo", "--bar"])
        self.assertEqual(len(str(caught.exception).splitlines()), 2)

    def test_help(self):
        text = help_text()
        self.assertLessEqual(max(map(len, text.splitlines())), 79)
        for _, options in GROUPS:
            for option in options:
                self.assertRegex(text, r"(?m)^  %s\b" % option.name)
        self.assertEqual(sum(len(options) for _, options in GROUPS),
                         len(OPTIONS))


class AbiTest(unittest.TestCase):
    def test_default(self):
        for arch, abi in [
                ("rv64gc", "lp64d"), ("rv64imafd", "lp64d"),
                ("rv64imaf", "lp64f"), ("rv64i", "lp64"),
                ("rv32emac", "ilp32e"), ("rv32g", "ilp32d"),
                ("rv32imafc", "ilp32f"), ("rv32imac", "ilp32"),
                ("rv64imac_zicond", "lp64"), ("rv32i_m_a_f_d", "ilp32d"),
                ("rva23u64_zacas", "lp64d"), ("rvb23s64", "lp64d"),
                ("rvi20u64", "lp64"), ("rvi20u32", "ilp32")]:
            with self.subTest(arch):
                self.assertEqual(default_abi(arch), abi)
                check_abi(arch, abi)
        for arch in ["foo", "rva20u32"]:
            with self.subTest(arch), self.assertRaises(Error):
                default_abi(arch)

    def test_profile(self):
        check_abi("rva23u64", "lp64")
        for arch, abi in [("rva23u64_v", "ilp32"), ("rvi20u32", "lp64")]:
            with self.subTest(arch), self.assertRaises(Error):
                check_abi(arch, abi)


class RunTest(unittest.TestCase):
    """Run the real script."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve() / "build"
        self.dir.mkdir()
        self.env = dict(os.environ, PWD=str(self.dir))

    def run_in_dir(self, *command, status=0):
        run = subprocess.run(command, cwd=str(self.dir), env=self.env,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             universal_newlines=True)
        self.assertEqual(run.returncode, status, run.stdout)
        return run.stdout

    def test_command(self):
        """config.mk has the command that made it."""
        self.env["CC"] = "gcc -g"
        self.run_in_dir(str(ROOT / "configure"), "--prefix=/x",
                        "--with-host-libs=system",
                        "--with-target-cflags=-DA='b c'")
        del self.env["CC"]
        makefile = self.dir / "config.mk"
        text = makefile.read_text()
        command = text.splitlines()[1]
        self.assertEqual(shlex.split(command), [
            "#", str(ROOT / "configure"), "--prefix=/x",
            "--with-host-libs=system",
            "--with-target-cflags=-DA='b c'", "CC=gcc -g"])
        makefile.write_text("")
        self.run_in_dir("sh", "-c", command[2:])
        self.assertEqual(makefile.read_text(), text)

    def test_make_configures_again(self):
        self.run_in_dir(str(ROOT / "configure"), "--with-host-libs=system")
        makefile = self.dir / "config.mk"
        os.utime(str(makefile), (1000, 1000))
        self.assertIn("config.mk", self.run_in_dir("make", "install"))
        self.assertGreater(makefile.stat().st_mtime, time.time() - 1000)
        self.assertNotIn("config.mk", self.run_in_dir("make", "install"))

    def test_relative_path(self):
        """The path stays relative, for msys2."""
        os.symlink(str(ROOT), str(self.dir.parent / "src"))
        for command in [["../src/configure"], ["sh", "../src/configure"]]:
            self.run_in_dir(*command, "--with-host-libs=system")
            text = (self.dir / "config.mk").read_text()
            self.assertIn("\ntop_srcdir := ../src\n", text)
            self.assertIn("srcdir := %s\n" % (self.dir.parent / "src"), text)

    def test_special_characters(self):
        flags = "-DA='$B#c' -DD=\\\"e\\\""
        self.run_in_dir(str(ROOT / "configure"),
                        "--with-host-libs=system",
                        "--with-target-cflags=" + flags)
        (self.dir / "show.mk").write_text(
            "include config.mk\n$(info $(TARGET_CFLAGS))\nall:;@:\n")
        self.assertEqual(self.run_in_dir("make", "-f", "show.mk", "all"),
                         flags + "\n")

    def test_errors(self):
        for args, message in [
                (["--enable-lvm"], "error: unknown option: --enable-lvm"),
                (["CC=/none"], "C compiler /none cannot build programs"),
                (["--with-arch="], "--with-arch needs an ISA string"),
                (["--with-cpu=sifive-x280", "--with-arch="],
                 "--with-arch needs an ISA string"),
                (["--with-arch=default"], "--with-arch needs an ISA string"),
                (["CC=gcc\n-g"], "has a line break"),
                (["--enable-musl", "--enable-multilib"],
                 "multilib is not supported for the musl toolchain"),
                (["--enable-uclibc", "--enable-llvm"],
                 "LLVM is not supported for the uclibc toolchain")]:
            with self.subTest(args):
                self.assertIn(message, self.run_in_dir(
                    str(ROOT / "configure"), *args, status=1))
        self.assertFalse((self.dir / "Makefile").exists())


if __name__ == "__main__":
    unittest.main()
