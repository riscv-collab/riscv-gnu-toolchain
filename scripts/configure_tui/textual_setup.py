"""Find Textual, which draws the screens, or offer to install it.

Only the screens need it: building a toolchain does not.
"""

import os
import subprocess
import sys

from configure.errors import Error


VENV = "configure-tui-venv"
REQUIREMENTS = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "requirements.txt")
OLDEST = (6, 5)


def is_usable():
    try:
        from importlib.metadata import version
        import textual  # noqa: F401
        return tuple(map(int, version("textual").split(".")[:2])) >= OLDEST
    except (ImportError, ValueError):
        return False


def _run(*command):
    try:
        return subprocess.call(command) == 0
    except OSError:
        return False


def _works(python):
    return os.path.exists(python) and _run(
        python, "-c", "import sys; sys.path.insert(0, sys.argv[1])\n"
        "from configure_tui.textual_setup import is_usable\n"
        "sys.exit(not is_usable())",
        os.path.dirname(os.path.dirname(REQUIREMENTS)))


def need_textual(program, argv):
    """Return if Textual is here. If not, run again with a Python that has it.
    """
    if is_usable():
        return
    if sys.version_info < (3, 9):
        raise Error("the screens need Python 3.9 or later, and this is %d.%d. "
                    "Run configure-tui with another python3, or use --print, "
                    "--save or --run" % sys.version_info[:2])
    python = os.path.abspath(os.path.join(VENV, "bin", "python"))
    if not _works(python):
        with open(REQUIREMENTS) as file:
            package = file.read().strip()
        print("The screens need the Python package %s, which is not "
              "installed.\nInstall it in ./%s? Nothing outside this "
              "directory changes. [Y/n] " % (package, VENV), end="")
        sys.stdout.flush()
        if sys.stdin.readline().strip().lower() not in ("", "y", "yes"):
            raise Error("the screens need Textual. Without it, use --print, "
                        "--save or --run, or configure itself")
        if not _run(sys.executable, "-m", "venv", VENV):
            raise Error("cannot make a virtual environment. On Debian and "
                        "Ubuntu, install python3-venv")
        if not _run(python, "-m", "pip", "install", "--quiet",
                    "--disable-pip-version-check", "-r", REQUIREMENTS) \
                or not _works(python):
            raise Error("cannot install " + package)
    sys.stdout.flush()
    os.execv(python, [python, program] + argv)
