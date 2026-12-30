import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


COMPARE = (Path(__file__).resolve().parents[2]
           / "scripts" / "testsuite" / "compare.py")
RV32 = "riscv-sim/-march=rv32gc"
RV64 = "riscv-sim/-march=rv64gc"


def sum_text(*lines, target=RV64, tool="gcc"):
    return "\n".join(["\t\t=== %s tests ===" % tool, "",
                      "Running target " + target, *lines, "",
                      "\t\t=== %s Summary ===" % tool, ""])


class CompareTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def run_compare(self, old, new, *options):
        done = subprocess.run(
            [sys.executable, str(COMPARE), *options, str(self.root / old),
             str(self.root / new)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            universal_newlines=True)
        self.assertNotIn("Traceback", done.stdout)
        return done.returncode, done.stdout

    def compare(self, old, new, *options):
        """Compare two lists of result lines, or two texts."""
        for name, results in (("old.sum", old), ("new.sum", new)):
            if not isinstance(results, str):
                results = sum_text(*results)
            self.write(name, results)
        return self.run_compare("old.sum", "new.sum", *options)

    def check(self, old, new, status, *expected):
        result, output = self.compare(old, new)
        self.assertEqual(result, status, output)
        for text in expected:
            self.assertIn(text, output)

    def test_no_change(self):
        lines = ["PASS: a.c", "FAIL: b.c", "XFAIL: c.c", "UNSUPPORTED: d.c"]
        self.check(lines, lines, 0, "Total: 1 still failing\n")

    def test_board_settings_are_not_part_of_the_target(self):
        board = RV64 + "/gdb:sim,options=--fallback-arch=rv64gc"
        self.check(sum_text("PASS: a.c"),
                   sum_text("FAIL: a.c", target=board), 1, "a.c")
        self.check(sum_text("PASS: a.c"),
                   sum_text("PASS: a.c", target=board), 0)

    def test_new_failures(self):
        for status in ("FAIL", "UNRESOLVED", "XPASS", "KPASS", "ERROR"):
            with self.subTest(status):
                self.check(["PASS: a.c"], [status + ": a.c"], 1,
                           "PASS -> %s: a.c\n" % status)
        self.check(["PASS: a.c"], ["PASS: a.c", "FAIL: b.c"], 1,
                   "none -> FAIL: b.c\n")
        self.check(["XFAIL: a.c"], ["XPASS: a.c"], 1, "Total: 1 new failures")

    def test_fixed(self):
        self.check(["FAIL: a.c"], ["PASS: a.c"], 0, "Fixed (1):",
                   "FAIL -> PASS: a.c\n")

    def test_no_longer_run(self):
        old = ["PASS: a.c", "PASS: b.c", "FAIL: c.c", "PASS: d.c"]
        new = ["UNSUPPORTED: a.c", "PASS: d.c"]
        self.check(old, new, 0, "PASS -> UNSUPPORTED: a.c\n",
                   "PASS -> none: b.c\n", "FAIL -> none: c.c\n",
                   "Total: 3 no longer run\n")
        self.assertEqual(self.compare(old, new, "--strict")[0], 1)

    def test_new_tests_are_counted(self):
        self.check(["UNTESTED: a.c"], ["PASS: a.c", "PASS: b.c"], 0,
                   "Total: 2 new tests\n")

    def test_same_name(self):
        self.check(["PASS: a.c", "FAIL: a.c"], ["FAIL: a.c", "PASS: a.c"], 0,
                   "Total: 1 still failing\n")
        self.check(["PASS: a.c", "PASS: a.c"], ["PASS: a.c", "FAIL: a.c"], 1,
                   "Total: 1 new failures\n")

    def test_names(self):
        self.check(["PASS: a.C std::x  -O2", "PASS: a.C std::y"],
                   ["PASS: a.C std::x  -O2", "FAIL: a.C std::y"], 1,
                   "PASS -> FAIL: a.C std::y\n")
        self.check(["KFAIL: a.exp: x \t(PRMS: gdb/1)"], ["PASS: a.exp: x"], 0,
                   "Total: no change\n")

    def test_targets_are_separate(self):
        old = sum_text("PASS: a.c", target=RV32) + sum_text("FAIL: a.c")
        new = sum_text("FAIL: a.c", target=RV32) + sum_text("FAIL: a.c")
        self.check(old, new, 1,
                   "=== gcc %s ===\n\nNew failures (1):" % RV32,
                   "=== gcc %s ===\n\nTotal: 1 still failing" % RV64)

    def test_target_in_one_run_only(self):
        both = sum_text("PASS: a.c")
        other = sum_text("FAIL: a.c", target=RV32)
        self.check(both, both + other, 0,
                   "Only in NEW: gcc %s, 1 results, 1 unexpected" % RV32)
        self.check(both + other, both, 0,
                   "Only in OLD: gcc %s, 1 results" % RV32)
        self.assertEqual(self.compare(both + other, both, "--strict")[0], 1)
        self.check(both, other, 2, "no target in common", RV32, RV64)

    def test_error_before_the_first_target(self):
        self.check(["PASS: a.c"], "ERROR: no board\n" + sum_text("PASS: a.c"),
                   1, "none -> ERROR: no board\n")
        self.check(["PASS: a.c"], "\t\t=== gcc tests ===\nERROR: no board\n",
                   1, "none -> ERROR: no board\n", "Only in OLD: gcc " + RV64)

    def test_nothing_to_compare(self):
        self.check(["PASS: a.c"], [], 2, "new.sum: no test result")
        (self.root / "empty").mkdir()
        for name, text in (("empty", "no .sum file"),
                           ("missing.sum", "No such file")):
            status, output = self.run_compare("old.sum", name)
            self.assertEqual(status, 2)
            self.assertIn(text, output)

    def test_long_list(self):
        old = ["PASS: %d.c" % i for i in range(25)]
        new = ["FAIL: %d.c" % i for i in range(25)]
        self.check(old, new, 1, "FAIL: 19.c\n  ... and 5 more, use --all")
        output = self.compare(old, new, "--all")[1]
        self.assertIn("FAIL: 24.c\n", output)
        self.assertNotIn("more", output)

    def test_directories(self):
        for run, status in (("old", "PASS"), ("new", "FAIL")):
            self.write(run + "/gcc/gcc.sum", sum_text("PASS: a.c"))
            self.write(run + "/gcc1/gcc.sum.sep", sum_text("FAIL: a.c"))
            self.write(run + "/g++/g++.sum",
                       sum_text(status + ": a.C", tool="g++"))
            self.write(run + "/gdb.sum", sum_text("PASS: x", tool="gdb"))
            self.write(run + "/outputs/x/gdb.sum",
                       sum_text("PASS: x", tool="gdb"))
        status, output = self.run_compare("old", "new")
        self.assertEqual(status, 1, output)
        self.assertIn("=== gcc %s ===\n\nTotal: no change" % RV64, output)
        self.assertIn("=== g++ %s ===\n\nNew failures (1):" % RV64, output)
        self.assertIn("=== gdb %s ===\n\nTotal: no change" % RV64, output)

    def test_same_tool_twice_in_a_directory(self):
        for run, status in (("old", "PASS"), ("new", "FAIL")):
            self.write(run + "/newlib/gcc.sum", sum_text("PASS: a.c"))
            self.write(run + "/linux/gcc.sum", sum_text(status + ": a.c"))
        status, output = self.run_compare("old", "new")
        self.assertEqual(status, 1, output)
        self.assertIn("=== newlib/gcc.sum %s ===\n\nTotal: no change" % RV64,
                      output)
        self.assertIn("=== linux/gcc.sum %s ===\n\nNew failures (1):" % RV64,
                      output)


if __name__ == "__main__":
    unittest.main()
