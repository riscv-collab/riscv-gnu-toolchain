import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


FILTER = Path(__file__).resolve().parents[2] / "scripts" / "testsuite-filter"
TARGET = "Running target riscv-sim/-march=rv32i/-mabi=ilp32\n"


class TestsuiteFilterTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def run_filter(self, *args, tool="binutils"):
        return subprocess.run(
            [sys.executable, str(FILTER), tool, "newlib", str(self.root), *args],
            stdout=subprocess.PIPE, universal_newlines=True)

    def test_missing_summary_argument(self):
        result = self.run_filter()
        self.assertEqual(result.returncode, 1)
        self.assertIn("<testsuite.sum>", result.stdout)

    def test_passing_summary(self):
        summary = self.root / "ld.sum"
        summary.write_text(TARGET + "PASS: first\n\n\t\t=== ld Summary ===\n")
        self.assertEqual(self.run_filter(str(summary)).returncode, 0)

    def test_repeated_target(self):
        summary = self.root / "ld.sum"
        summary.write_text(TARGET + "FAIL: first\n" + TARGET + "PASS: second\n")
        result = self.run_filter(str(summary))
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAIL: first", result.stdout)

    def test_same_tool_in_two_directories(self):
        first = self.root / "ld.sum"
        second = self.root / "other" / "ld.sum"
        second.parent.mkdir()
        first.write_text(TARGET + "FAIL: first\n")
        second.write_text(TARGET + "PASS: second\n")
        result = self.run_filter(str(first) + "," + str(second))
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAIL: first", result.stdout)

    def test_gcc_counts_for_repeated_target(self):
        allowlist = self.root / "gcc" / "common.log"
        allowlist.parent.mkdir()
        allowlist.write_text("FAIL: known.c\n")
        summary = self.root / "gcc.sum"
        summary.write_text(TARGET + "FAIL: known.c -O1\nFAIL: test.c -O1\n"
                           + TARGET + "FAIL: test.c -O2\n")
        result = self.run_filter(str(summary), tool="gcc")
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("known.c", result.stdout)
        self.assertRegex(result.stdout, r"\|\s+2 / \s*1 \|")


if __name__ == "__main__":
    unittest.main()
