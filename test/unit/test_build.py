"""Tests for how scripts/build-steps runs a step.  The commands of each step are
covered by test/golden."""

import hashlib
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

BUILD = Path(__file__).resolve().parents[2] / "scripts" / "build-steps"
sys.path.insert(0, str(BUILD))

from config import Config, ConfigError  # noqa: E402
from host_libs import GNU, GNU_MIRROR, fetch  # noqa: E402
from memory import GIB, cgroup_limits, job_limit  # noqa: E402
from runner import Runner, StepError, make_options  # noqa: E402

# A makefile that runs one step, given as Python code, the way scripts/build.mk does.
MAKEFILE = """
export RGT_MAKE = $(MAKE)
export RGT_SECRET = x
stamps/build-x:
\t+%s step.py $@
""" % sys.executable

STEP = """
import os, sys
sys.path.insert(0, %r)
from runner import run_step
def step(run):
    run.new_dir()
    run.sh('''%s''')
sys.exit(run_step(sys.argv[1], step, os.environ["RGT_MAKE"], os.environ))
"""


class StepTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.stamp = self.dir / "stamps" / "build-x"
        (self.dir / "Makefile").write_text(MAKEFILE)

    def start(self, command, *args):
        (self.dir / "step.py").write_text(STEP % (str(BUILD), command))
        env = {k: v for k, v in os.environ.items()
               if k not in ("MAKEFLAGS", "MFLAGS", "MAKELEVEL")}
        return subprocess.Popen(["make", *args, "stamps/build-x"],
                                cwd=self.dir, env=env, universal_newlines=True,
                                stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT)

    def make(self, command, *args):
        child = self.start(command, *args)
        return child.communicate(timeout=60)[0], child.returncode

    def test_success(self):
        out, status = self.make("touch build-x/ran")
        self.assertEqual(status, 0, out)
        self.assertIn("touch build-x/ran", out)
        self.assertTrue(self.stamp.exists())
        self.assertTrue((self.dir / "build-x/ran").exists())

    def test_failure_leaves_no_stamp(self):
        out, status = self.make("exit 3")
        self.assertEqual(status, 2)
        self.assertIn("build-x: failed with status 3", out)
        self.assertFalse(self.stamp.exists())

    def test_settings_do_not_reach_the_build(self):
        out, status = self.make("env | grep ^RGT_ && exit 1; true")
        self.assertEqual(status, 0, out)

    def test_dry_run(self):
        out, status = self.make("touch build-x/ran", "-n")
        self.assertEqual(status, 0, out)
        self.assertIn("touch build-x/ran", out)
        self.assertFalse((self.dir / "build-x").exists())
        self.assertFalse(self.stamp.exists())

    def test_touch(self):
        out, status = self.make("touch build-x/ran", "-t")
        self.assertEqual(status, 0, out)
        self.assertTrue(self.stamp.exists())
        self.assertFalse((self.dir / "build-x").exists())

    def test_question(self):
        self.assertNotEqual(self.make("touch build-x/ran", "-q")[1], 0)
        self.assertFalse((self.dir / "build-x").exists())

    def test_silent(self):
        out, status = self.make("true build-x", "-s")
        self.assertEqual((out, status), ("", 0))

    def test_jobserver(self):
        # Without it, the inner make warns and runs one job at a time.
        (self.dir / "inner.mk").write_text(
            "all: a b\n"
            "a: ; @touch ran-a; for i in 1 2 3 4 5 6 7 8 9 10; do "
            "[ -e ran-b ] && exit; sleep 1; done; exit 1\n"
            "b: ; @touch ran-b\n")
        out, status = self.make("make -f inner.mk", "-j2")
        self.assertEqual(status, 0, out)
        self.assertNotIn("jobserver", out)

    def test_sigterm_stops_the_command(self):
        child = self.start("echo $$ > pid; exec sleep 60")
        pid = self.dir / "pid"
        for _ in range(100):
            if pid.exists() and pid.read_text():
                break
            time.sleep(0.1)
        child.send_signal(signal.SIGTERM)
        child.communicate(timeout=30)
        self.assertFalse(self.stamp.exists())
        with self.assertRaises(ProcessLookupError):
            os.kill(int(pid.read_text()), 0)


class FetchTest(unittest.TestCase):
    def fetch(self, script, data=b"good"):
        with tempfile.TemporaryDirectory() as tmp:
            fetcher = Path(tmp, "fetch")
            fetcher.write_text("#!/bin/sh\necho $1 >> %s/log\n%s\n"
                               % (tmp, script))
            fetcher.chmod(0o755)
            config = Config({"RGT_builddir": tmp,
                             "RGT_FETCHER": str(fetcher)})
            run = Runner("x", "make", {"MAKEFLAGS": "s"})
            try:
                path = fetch(run, config, GNU + "/x.tar",
                             hashlib.sha256(data).hexdigest())
                self.assertEqual(path.read_bytes(), data)
            finally:
                self.log = Path(tmp, "log").read_text().split()

    def test_first_try(self):
        self.fetch("printf good")
        self.assertEqual(self.log, [GNU_MIRROR + "/x.tar"])

    def test_other_server(self):
        for bad in ["exit 56", "printf bad"]:
            self.fetch("case $1 in *kernel*) %s;; *) printf good;; esac"
                       % bad)
            self.assertEqual(self.log, [GNU_MIRROR + "/x.tar",
                                        GNU + "/x.tar"])

    def test_wrong_file(self):
        with self.assertRaises(StepError):
            self.fetch("printf bad")
        self.assertEqual(len(self.log), 3)


class ConfigTest(unittest.TestCase):
    def test_values(self):
        config = Config({"RGT_A": " --x 'y z' ", "B": "1"})
        self.assertEqual(config.A, "--x 'y z'")
        with self.assertRaisesRegex(ConfigError, "BUILD_VARS"):
            config.B

    def test_make_options(self):
        for flags, expected in [("", ""), ("ns -j4 -- A=b", "ns"),
                                (" -j4", ""), ("A=n", ""), ("-- A=n", ""),
                                ("--no-print-directory", "")]:
            self.assertEqual(make_options({"MAKEFLAGS": flags}),
                             set(expected), flags)


class MemoryTest(unittest.TestCase):
    def test_job_limit(self):
        for memory, jobs in [(184 * GIB, "46"), (15 * GIB, "3"), (GIB, "1"),
                             (None, "")]:
            self.assertEqual(job_limit(4 * GIB, memory), jobs)

    def test_cgroup_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(cgroup_limits(tmp), [])
            (root / "proc/self").mkdir(parents=True)
            group = root / "sys/fs/cgroup/a.slice/b"
            group.mkdir(parents=True)
            (group / "memory.max").write_text("max\n")
            (group.parent / "memory.max").write_text("8192\n")
            for path, limits in [("/a.slice/b", [8192]), ("/a.slice", [8192]),
                                 ("/", [])]:
                (root / "proc/self/cgroup").write_text("0::%s\n" % path)
                self.assertEqual(cgroup_limits(tmp), limits, path)
            # A container sees its own group at the top.
            (root / "sys/fs/cgroup/memory.max").write_text("4096\n")
            self.assertEqual(cgroup_limits(tmp), [4096])


if __name__ == "__main__":
    unittest.main()
