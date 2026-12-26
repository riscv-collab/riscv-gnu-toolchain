"""Run the commands of one build step."""

import signal
import subprocess
import sys
from pathlib import Path

from config import PREFIX


class StepError(Exception):
    def __init__(self, status):
        super().__init__("failed with status %d" % status)
        self.status = status


def make_options(environ):
    """Return the single letter options that make was called with."""
    words = environ.get("MAKEFLAGS", "").split()
    if words and not words[0].startswith("-") and "=" not in words[0]:
        return set(words[0])
    return set()


def join_flags(command, flags):
    """Put each flag on its own line, and leave out the empty ones."""
    return " \\\n\t".join([command, *filter(None, flags)])


class Runner:
    """Runs commands for the step NAME, whose build directory is NAME too.
    With REBUILD, use the build directory as it is: do not set it up again."""

    def __init__(self, name, make, environ, rebuild=False):
        options = make_options(environ)
        self.name = name
        self.dry_run = "n" in options
        self.silent = "s" in options and not self.dry_run
        self.rebuild = rebuild
        self._make = make
        self._env = {k: v for k, v in environ.items()
                     if not k.startswith(PREFIX)}

    def sh(self, command):
        """Print a shell command and run it."""
        if not self.silent:
            print(command, flush=True)
        if self.dry_run:
            return
        # The jobserver of make needs its file descriptors.
        child = subprocess.Popen(["/bin/sh", "-c", command], env=self._env,
                                 close_fds=False)
        # make sends SIGTERM only to this process.
        old = signal.signal(signal.SIGTERM, lambda *_: child.terminate())
        try:
            status = child.wait()
        except KeyboardInterrupt:
            # Ctrl+C goes to the child as well: let it finish first.
            child.wait()
            raise
        finally:
            signal.signal(signal.SIGTERM, old)
        if status:
            raise StepError(status if status > 0 else 128 - status)

    def setup(self, command):
        """Run a command that only a new build directory needs."""
        if not self.rebuild:
            self.sh(command)

    def new_dir(self):
        """Start with an empty build directory."""
        self.setup("rm -rf %s && mkdir %s" % (self.name, self.name))

    def configure(self, src, flags, env=""):
        """Run SRC/configure in the build directory.  FLAGS and ENV are shell
        text; empty flags are left out."""
        command = (env + " " + src + "/configure").strip()
        self.setup("cd %s && %s" % (self.name, join_flags(command, flags)))

    def write(self, name, text):
        """Write a file in a new build directory."""
        if self.rebuild:
            return
        path = Path(self.name, name)
        if not self.silent:
            print("write %s:\n%s" % (path, text), flush=True)
        if not self.dry_run:
            path.write_text(text)

    def cmake(self, cmake, src, flags, env=""):
        """Run CMAKE for SRC in the build directory."""
        command = (env + " " + cmake + " " + src).strip()
        self.setup("cd %s && %s" % (self.name, join_flags(command, flags)))

    def make(self, *args, prefix=""):
        """Run make in the build directory."""
        self.sh(prefix + " ".join([self._make, "-C", self.name, *args]))

    def make_install(self, install_target):
        self.make()
        self.make(install_target)


def run_step(stamp, step, make, environ):
    """Run STEP(runner) and create the file STAMP.  Return the exit status."""
    options = make_options(environ)
    stamp = Path(stamp)
    if "q" in options:
        return 1
    if "t" not in options:
        runner = Runner(stamp.name, make, environ)
        if not runner.dry_run and stamp.exists():
            stamp.unlink()
        try:
            step(runner)
        except StepError as error:
            print("%s: %s" % (stamp.name, error), file=sys.stderr)
            return error.status
        if runner.dry_run:
            return 0
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.touch()
    return 0


def rebuild_step(stamp, step, make, environ):
    """Run STEP(runner) again in its build directory.  Return the exit status.
    The stamp keeps its date, so that make does not run the later steps."""
    options = make_options(environ)
    if "q" in options:
        return 1
    if "t" in options:
        return 0
    stamp = Path(stamp)
    if not stamp.exists():
        print("%s was not built here yet" % stamp.name, file=sys.stderr)
        return 1
    try:
        step(Runner(stamp.name, make, environ, rebuild=True))
    except StepError as error:
        print("%s: %s" % (stamp.name, error), file=sys.stderr)
        return error.status
    return 0
