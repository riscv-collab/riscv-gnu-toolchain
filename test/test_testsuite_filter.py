import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


FILTER = Path(__file__).resolve().parents[1] / "scripts" / "testsuite-filter"
TARGET = "Running target riscv-sim/-march=rv32i/-mabi=ilp32\n"


class TestsuiteFilterTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def run_filter(self, *args):
        return subprocess.run(
            [sys.executable, str(FILTER), "binutils", "newlib", str(self.root), *args],
            stdout=subprocess.PIPE, universal_newlines=True)

    def test_missing_summary_argument(self):
        result = self.run_filter()
        self.assertEqual(result.returncode, 1)
        self.assertIn("<testsuite.sum>", result.stdout)

    def test_passing_summary(self):
        summary = self.root / "ld.sum"
        summary.write_text(TARGET + "PASS: first\n\n\t\t=== ld Summary ===\n")
        self.assertEqual(self.run_filter(str(summary)).returncode, 0)


if __name__ == "__main__":
    unittest.main()
