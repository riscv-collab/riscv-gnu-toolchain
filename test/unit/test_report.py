import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "scripts" / "testsuite" / "report.py"
sys.path.insert(0, str(REPORT.parent))

from allowlist import (AllowlistError, Config, Section,  # noqa: E402
                       read_allowlist)


def target(arch="rv64gc", abi="lp64d"):
    return "Running target riscv-sim/-march=%s/-mabi=%s/-mcmodel=medlow\n" % (
        arch, abi)


TARGET = target()


class SectionTest(unittest.TestCase):
    def check(self, header, arch, applies, libc="glibc", abi="lp64d"):
        config = Config(libc, "riscv-sim/-march=%s/-mabi=%s" % (arch, abi))
        with self.subTest(header=header, arch=arch):
            self.assertEqual(Section(header).applies(config), applies)

    def test_extensions(self):
        archs = ("rv64gc", "rv64gcv", "rv64gc_zba", "rv64gc_zba_zbb",
                 "rv32imac")
        for header, expected in (
                ("[]", "11111"),
                ("[ext=v]", "01000"),
                ("[ext!=v]", "10111"),
                ("[ext=zba,zbb]", "00110"),
                ("[ext=zba ext=zbb]", "00010"),
                ("[ext!=zbb,v]", "10101"),
                ("[ext=d]", "11110"),
                ("[ext=i]", "11111"),
                ("[xlen=32 ext=c]", "00001"),
                ("[xlen=64 ext=c ext!=zba]", "11000"),
                ("[ext=zve64d]", "00000")):
            for arch, applies in zip(archs, expected):
                self.check(header, arch, applies == "1")

    def test_profiles(self):
        self.check("[ext=v]", "rva23u64", True)
        self.check("[xlen=64 ext=zba ext=zbb]", "rva23u64", True)
        self.check("[ext=v]", "rva22u64", False)
        self.check("[ext=v]", "rva22u64_v", True)
        self.check("[xlen=32 ext!=m]", "rvi20u32", True)
        self.check("[xlen=64 ext=v ext=zacas]", "rva23s64_zacas", True)

    def test_libc_and_abi(self):
        self.check("[libc=glibc,musl abi=lp64d]", "rv64gc", True)
        self.check("[libc=glibc abi=lp64]", "rv64gc", False)
        self.check("[libc!=glibc]", "rv64gc", False)
        self.check("[libc=newlib]", "rv64gc", False, libc="newlib-nano")

    def test_defaults_of_the_compiler(self):
        config = Config("glibc", "unix", arch="rv64gc_zicond", abi="lp64d",
                        pie=True)
        self.assertTrue(Section("[ext=zicond abi=lp64d pie=yes]").applies(
            config))
        # The options of the target win.
        config = Config("glibc", "sim/-march=rv32imac/-mabi=ilp32",
                        arch="rv64gc", abi="lp64d")
        self.assertTrue(Section("[xlen=32 abi=ilp32 ext!=d pie=no]").applies(
            config))

    def test_target_without_abi(self):
        config = Config("glibc", "riscv-sim/-march=rv64gc")
        self.assertTrue(Section("[xlen=64]").applies(config))
        self.assertFalse(Section("[abi=lp64d]").applies(config))

    def test_notes(self):
        section = Section('[]  reason="two words"  bug=PR1  until=2027-06 '
                          "flaky")
        self.assertEqual((section.reason, section.bug, section.flaky),
                         ("two words", "PR1", True))
        self.assertFalse(section.expired("2027-06"))
        self.assertTrue(section.expired("2027-07"))

    def test_bad_header(self):
        for header in ("[libc=glbic]", "[xlen=128]", "[pie=maybe]", "[ext]", "[ext=]",
                       "[ext=a,,b]", "[arch=rv64gc]", "[ext=v", "[] todo",
                       "[] until=2027", "[] until=2027-13", '[] reason="a'):
            with self.subTest(header), self.assertRaises(ValueError):
                Section(header)

    def test_bad_target(self):
        for name in ("riscv-sim", "riscv-sim/-mabi=lp64d",
                     "riscv-sim/-march=rva99u64/-mabi=lp64d"):
            with self.subTest(name), self.assertRaises(AllowlistError):
                Config("glibc", name)

    def test_files_in_the_repository(self):
        for path in (ROOT / "test" / "allowlist").glob("*.txt"):
            self.assertTrue(read_allowlist(path))


class ReportTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def run_report(self, allow="", tool="gcc", libc="glibc", **sums):
        for name, text in sums.items():
            path = self.root / "build" / name / (name + ".sum")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        (self.root / "build").mkdir(exist_ok=True)
        allowlist = self.root / "allowlist.txt"
        allowlist.write_text(allow)
        done = subprocess.run(
            [sys.executable, str(REPORT), "--allowlist", str(allowlist), tool,
             libc, str(self.root / "build")],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            universal_newlines=True)
        self.assertNotIn("Traceback", done.stdout)
        return done.returncode, done.stdout

    def check(self, code, text, run):
        self.assertEqual(run[0], code, run[1])
        self.assertIn(text, run[1])

    def test_pass(self):
        self.check(0, "Summary", self.run_report(gcc=TARGET + "PASS: a.c\n"))

    def test_unexpected_results(self):
        for status in ("FAIL", "XPASS", "KPASS", "UNRESOLVED", "ERROR"):
            line = status + ": a.c execution test"
            self.check(1, line, self.run_report(
                gcc=TARGET + "PASS: b.c\n" + line + "\n"))

    def test_gcc_entry_covers_the_test(self):
        allow = "[]\nFAIL: a.c\n"
        self.check(0, "Summary", self.run_report(
            allow, gcc=TARGET + "FAIL: a.c -O1\nFAIL: a.c -O2\n"))
        self.check(1, "FAIL: a.cc", self.run_report(
            allow, gcc=TARGET + "FAIL: a.cc -O1\n"))
        self.check(1, "UNRESOLVED: a.c", self.run_report(
            allow, gcc=TARGET + "UNRESOLVED: a.c -O1\n"))

    def test_other_tools_need_the_whole_line(self):
        summary = TARGET + "FAIL: gdb.base/a.exp: x\n"
        self.check(0, "Summary of gdb", self.run_report(
            "[]\nFAIL: gdb.base/a.exp: x\n", tool="gdb", gdb=summary))
        self.check(1, "FAIL: gdb.base/a.exp: x", self.run_report(
            "[]\nFAIL: gdb.base/a.exp:\n", tool="gdb", gdb=summary))

    def test_gdb_entry_for_a_file(self):
        allow = "[]\nFAIL: gdb.base/a.exp\n"
        self.check(0, "Summary of gdb", self.run_report(
            allow, tool="gdb", gdb=TARGET + "FAIL: gdb.base/a.exp: x\n"
            "FAIL: gdb.base/a.exp: y: z\n"))
        self.check(1, "UNRESOLVED: gdb.base/a.exp: x", self.run_report(
            allow, tool="gdb", gdb=TARGET + "UNRESOLVED: gdb.base/a.exp: x\n"))
        self.check(1, "FAIL: gdb.base/aa.exp: x", self.run_report(
            allow, tool="gdb", gdb=TARGET + "FAIL: gdb.base/aa.exp: x\n"))

    def test_gdb_error_with_a_path(self):
        self.check(0, "Summary of gdb", self.run_report(
            "[]\nERROR: Undefined command \"source gdb.cp/a.py\".\n",
            tool="gdb", gdb=TARGET + "PASS: gdb.cp/b.exp: x\nERROR: Undefined command "
            "\"source /src/gdb/gdb/testsuite/gdb.cp/a.py\".\n"))

    def test_condition_for_each_target(self):
        code, output = self.run_report(
            "[xlen=32]\nFAIL: a.c\n",
            gcc=target("rv32gc", "ilp32d") + "FAIL: a.c -O1\n"
            + TARGET + "FAIL: a.c -O2\n")
        self.assertEqual(code, 1)
        self.assertNotIn("FAIL: a.c -O1", output)
        self.assertIn("FAIL: a.c -O2", output)

    def test_counts_for_repeated_target(self):
        self.check(1, "2 / 1 |", self.run_report(
            gcc=TARGET + "FAIL: a.c -O1\n" + TARGET + "FAIL: a.c -O2\n"))

    def test_partial_gdb_results(self):
        partial = self.root / "build" / "outputs" / "gdb.sum"
        partial.parent.mkdir(parents=True)
        partial.write_text(TARGET + "FAIL: a.exp\n")
        self.check(1, "1 / 1 |", self.run_report(
            tool="gdb", gdb=TARGET + "FAIL: a.exp\n"))

    def test_nothing_ran(self):
        self.check(2, "the tests did not run", self.run_report())
        self.check(1, "No test result for riscv-sim",
                   self.run_report(gcc=TARGET))

    def test_one_tool_without_result(self):
        self.check(0, "Summary", self.run_report(
            gcc=TARGET + "PASS: a.c\n", gfortran=TARGET))

    def test_errors_outside_of_a_target(self):
        self.check(1, "ERROR: tcl error", self.run_report(
            gcc="ERROR: tcl error\n" + TARGET + "PASS: a.c\n"))
        self.check(1, "ERROR: no board", self.run_report(
            gcc="ERROR: no board\n"))

    def test_entry_that_no_longer_fails(self):
        hint = "did not fail in this run"
        summary = TARGET + "PASS: a.c -O1\n"
        self.check(0, hint, self.run_report("[]\nFAIL: a.c\n", gcc=summary))
        for allow in ("[] flaky\nFAIL: a.c\n",         # Passes sometimes.
                      "[]\nFAIL: b.c\n",               # Did not run.
                      "[libc=newlib]\nFAIL: a.c\n"):   # Another libc.
            code, output = self.run_report(allow, gcc=summary)
            self.assertEqual(code, 0)
            self.assertNotIn(hint, output)
        # It still fails on one of the targets.
        code, output = self.run_report(
            "[]\nFAIL: a.c\n",
            gcc=summary + target("rv32gc", "ilp32d") + "FAIL: a.c -O1\n")
        self.assertEqual(code, 0)
        self.assertNotIn(hint, output)

    def test_expired(self):
        summary = TARGET + "FAIL: a.c\n"
        self.check(0, "Expired in 2020-01: [] PR1", self.run_report(
            "[] bug=PR1 until=2020-01\nFAIL: a.c\n", gcc=summary))

    def test_bad_allowlist(self):
        for allow in ("FAIL: a.c\n", "[]\na.c\n", "[]\nPASS: a.c\n"):
            self.check(2, "allowlist.txt:", self.run_report(
                allow, gcc=TARGET + "PASS: a.c\n"))


if __name__ == "__main__":
    unittest.main()
