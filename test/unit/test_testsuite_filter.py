#!/usr/bin/env python3
"""Tests for scripts/testsuite-filter."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "testsuite-filter"
TARGET = "Running target riscv-sim/-march=rv64gc/-mabi=lp64d/-mcmodel=medlow\n"


class FilterTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def run_filter(self, tool="gcc", allow="", **sums):
        files = []
        for name, text in sums.items():
            path = self.dir / f"{name}.sum"
            path.write_text(text)
            files.append(str(path))
        allowlist = self.dir / "allowlist" / tool
        allowlist.mkdir(parents=True, exist_ok=True)
        (allowlist / "common.log").write_text(allow)
        return subprocess.run(
            [sys.executable, SCRIPT, tool, "glibc", allowlist.parent,
             ",".join(files)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    def check(self, code, text, run):
        self.assertEqual(run.returncode, code, run.stdout)
        self.assertIn(text, run.stdout)
        self.assertNotIn("Traceback", run.stdout)

    def test_pass(self):
        self.check(0, "Summary", self.run_filter(gcc=TARGET + "PASS: a.c\n"))

    def test_unexpected_fail(self):
        self.check(1, "FAIL: a.c execution test", self.run_filter(
            gcc=TARGET + "PASS: b.c\nFAIL: a.c execution test\n"))

    def test_allowed_fail(self):
        self.check(0, "Summary", self.run_filter(
            gcc=TARGET + "FAIL: a.c execution test\n", allow="FAIL: a.c\n"))

    def test_no_sum_file(self):
        self.check(1, "No .sum file", self.run_filter())

    def test_no_result(self):
        self.check(1, "No test result for riscv-sim",
                   self.run_filter(gcc=TARGET))

    def test_one_tool_without_result(self):
        self.check(0, "Summary", self.run_filter(
            gcc=TARGET + "PASS: a.c\n", gfortran=TARGET))

    def test_error_before_target(self):
        self.check(1, "ERROR: tcl error", self.run_filter(
            gcc="ERROR: tcl error\n" + TARGET + "PASS: a.c\n"))

    def test_error_without_target(self):
        self.check(1, "ERROR: no board", self.run_filter(
            gcc="ERROR: no board\n"))

    def test_gdb(self):
        run = self.run_filter("gdb", gdb=TARGET + "FAIL: gdb.base/a.exp: x\n")
        self.check(1, "FAIL: gdb.base/a.exp: x", run)
        run = self.run_filter("gdb", gdb=TARGET + "FAIL: gdb.base/a.exp: x\n",
                              allow="FAIL: gdb.base/a.exp: x\n")
        self.check(0, "Summary of gdb", run)


if __name__ == "__main__":
    unittest.main()
