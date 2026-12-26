import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SMOKE = Path(__file__).resolve().parents[1] / "smoke" / "smoke.py"

# Writes a "program" that holds the compiler options.
FAKE_GCC = """#!/bin/sh
if [ "$1" = --print-multi-lib ]; then printf '%s'; exit; fi
all="$*"
case "$all" in *BAD_BUILD*) seq 100; exit 1 ;; esac
while [ "$1" != -o ]; do shift; done
echo "$all" > "$2"
"""
FAKE_RUN = """#!/bin/sh
[ "$2" = arg ] || exit 9
if grep -q -e '%s' "$1"; then echo oops; exit %d; fi
echo smoke ok
"""


class SmokeTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def smoke(self, libc, multilibs=".;\\n", bad="NOTHING", status=1):
        """Run smoke.py.  Programs with BAD in their options fail."""
        for name, text in (("x-gcc", FAKE_GCC % multilibs),
                           ("x-g++", FAKE_GCC % multilibs),
                           ("run", FAKE_RUN % (bad, status))):
            path = self.root / name
            path.write_text(text)
            path.chmod(0o755)
        done = subprocess.run(
            [sys.executable, str(SMOKE), "--libc=" + libc,
             "--cc=%s/x-gcc" % self.root, "--run=%s/run" % self.root,
             "--out=%s/out" % self.root],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            universal_newlines=True)
        return done.returncode, done.stdout

    def test_pass(self):
        status, output = self.smoke("linux")
        self.assertEqual(status, 0, output)
        self.assertIn("PASS: default static thread.c\n", output)
        self.assertIn("linux: 6 PASS\n", output)

    def test_native(self):
        status, output = self.smoke("native", bad="-static ")
        self.assertEqual(status, 0, output)
        self.assertIn("native: 6 PASS\n", output)

    def test_every_multilib(self):
        status, output = self.smoke(
            "linux", ".;\\nlib32/ilp32;@march=rv32imac@mabi=ilp32\\n")
        self.assertEqual(status, 0, output)
        self.assertIn("linux: 12 PASS\n", output)
        options = (self.root / "out/lib32/ilp32/static/cxx").read_text()
        self.assertIn("-march=rv32imac -mabi=ilp32 -static", options)

    def test_exit_status(self):
        status, output = self.smoke("linux", bad="-static .*thread")
        self.assertEqual(status, 1)
        self.assertIn("FAIL: default static thread.c: run: exit status 1\n",
                      output)
        self.assertIn("  | oops\n", output)
        self.assertIn("linux: 1 FAIL, 5 PASS\n", output)

    def test_wrong_output(self):
        status, output = self.smoke("linux", bad="-static .*thread", status=0)
        self.assertEqual(status, 1)
        self.assertIn("thread.c: run: wrong output\n", output)

    def test_build_failure_is_cut(self):
        status, output = self.smoke("linux", ".;@BAD_BUILD\\n")
        self.assertEqual(status, 1)
        self.assertIn("c.c: build: exit status 1\n", output)
        self.assertIn("  | 20\n  | (80 more lines)\n", output)
        self.assertNotIn("  | 21\n", output)

    def test_known_failure(self):
        status, output = self.smoke("newlib", bad="nano.*cxx")
        self.assertEqual(status, 0, output)
        self.assertIn("XFAIL: default nano cxx.cc: ", output)

    def test_fixed_known_failure(self):
        status, output = self.smoke("newlib")
        self.assertEqual(status, 1)
        self.assertIn("XPASS: default nano cxx.cc: ", output)

    def test_picolibc_is_only_built(self):
        status, output = self.smoke("picolibc", bad=".")
        self.assertEqual(status, 0, output)
        self.assertIn("picolibc: 2 PASS (only built, not run)\n", output)
        self.assertEqual(self.smoke("picolibc", ".;@BAD_BUILD\\n")[0], 1)

    def test_nothing_to_test(self):
        status, output = self.smoke("linux", multilibs="")
        self.assertEqual(status, 1)
        self.assertIn("nothing to test", output)


if __name__ == "__main__":
    unittest.main()
