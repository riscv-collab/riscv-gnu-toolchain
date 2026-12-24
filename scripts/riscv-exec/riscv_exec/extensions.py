"""Lists of the extensions that a simulator supports.

A list has one name per line.  The build writes one next to each simulator it
installs.  The copies in this directory are for simulators without a list.
"""

import os
import re

from .errors import EXIT_NOT_FOUND, Error
from .isa import NO_INSTRUCTIONS


def find_program(name):
    """Return the path of the program NAME in PATH, or None."""
    for directory in os.environ.get("PATH", os.defpath).split(os.pathsep):
        path = os.path.join(directory or ".", name)
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def find_simulator(name, options):
    """Return the path of the simulator NAME, or raise an Error."""
    directory = options.simulator_dir
    if not directory:
        path = find_program(name)
    else:
        path = os.path.join(directory, name)
        if not (os.path.isfile(path) and os.access(path, os.X_OK)):
            path = None
    if not path:
        raise Error("%s: not found in %s" % (name, directory or "PATH"),
                    EXIT_NOT_FOUND)
    return path


def load(simulator, program):
    """Return the extensions of SIMULATOR ("qemu" or "spike") at PROGRAM."""
    name = simulator + "-extensions.txt"
    prefix = os.path.dirname(os.path.dirname(os.path.abspath(program)))
    installed = os.path.join(prefix, "share", "riscv-exec", name)
    bundled = os.path.join(os.path.dirname(__file__), name)
    path = installed if os.path.exists(installed) else bundled
    with open(path) as file:
        return {line.strip() for line in file if not line.startswith("#")}


def scan_source(simulator, source):
    """Return the sorted extension names in the SOURCE tree of SIMULATOR."""
    if simulator == "qemu":
        path = os.path.join(source, "target", "riscv", "cpu.c")
        pattern = r'(?:MULTI_EXT_CFG_BOOL\(|MISA_EXT_INFO\(\w+,\s*)"(\w+)"'
    else:
        path = os.path.join(source, "disasm", "isa_parser.cc")
        pattern = r'ext_str == "(\w+)"'
    try:
        with open(path) as file:
            text = file.read()
    except OSError as error:
        raise Error("%s: %s" % (path, error.strerror)) from None
    names = set(re.findall(pattern, text))
    if simulator == "qemu":
        # QEMU has these in its tables, but some have no switch.
        names -= NO_INSTRUCTIONS
    else:
        letters = re.search(r'all_subsets = "(\w+)"', text)
        names |= set(letters.group(1) if letters else "")
    # Leave out the base, "g", and what only matters to privileged code.
    names = {n for n in names if n[0] not in "siegu" and n != "h"}
    if len(names) < 10:
        raise Error("%s: cannot find the extensions" % path)
    return sorted(names)
