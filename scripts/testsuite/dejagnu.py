"""Read the .sum files that DejaGnu writes."""

import re
from pathlib import Path


# Results that a clean test run does not have.  UNRESOLVED is one of them: a
# test gets it when, for example, the program to run could not be built.
UNEXPECTED = {"FAIL", "XPASS", "KPASS", "UNRESOLVED", "ERROR"}
NOT_RUN = {"UNSUPPORTED", "UNTESTED"}
EXPECTED = {"PASS", "XFAIL", "KFAIL"}

RESULT = re.compile("(%s): +(.*)" % "|".join(UNEXPECTED | NOT_RUN | EXPECTED))
# Settings of the board in a target name do not change what is tested.
BOARD_SETTING = re.compile(r"/gdb:[^/=]*=[^/]*")
TOOL = re.compile(r"\s+=== (\S+) tests ===$")
# DejaGnu adds the bug number to a name only for some results.
BUG_NUMBER = re.compile(r"\s*\t\(PRMS:? .*\)$")
# The errors of GDB can hold the path of a file in its source tree.
TESTSUITE_DIR = re.compile(r"/\S*/gdb/testsuite/")

# The parallel gdb tests leave one .sum file for each test in these, next to
# the merged gdb.sum.
PARTIAL_RESULTS = {"outputs", "racy_outputs"}


class SumError(Exception):
    """The .sum files cannot be used."""


def parse_result(line):
    """Return (status, test name), or None if LINE is not a result."""
    match = RESULT.match(line)
    return match and (match.group(1), TESTSUITE_DIR.sub(
        "", BUG_NUMBER.sub("", match.group(2))))


def read_sum(path):
    """Return the tool, and {target: [(status, test name)]} in file order."""
    tool = path.stem
    targets = {}
    results = early = []
    with open(path, encoding="utf-8", errors="backslashreplace") as file:
        for line in file:
            line = line.rstrip()
            result = parse_result(line)
            if result:
                results.append(result)
            elif line.startswith("Running target "):
                target = BOARD_SETTING.sub("", line.split(" ", 2)[2])
                results = targets.setdefault(target, [])
                # Errors before the first target, such as a broken board file.
                results += early
                early = []
            elif TOOL.match(line):
                tool = TOOL.match(line).group(1)
    if early:
        targets[""] = early
    return tool, targets


def find_sums(directory):
    """Return the .sum files below DIRECTORY, without partial ones."""
    return sorted(path for path in directory.rglob("*.sum")
                  if not PARTIAL_RESULTS.intersection(
                      path.relative_to(directory).parts))


def load(path):
    """Return {(tool, target): results} for a .sum file or a directory.

    A directory may hold several files of one tool, such as the gcc.sum of a
    newlib and of a Linux build.  Their path is then used instead of the tool.
    """
    path = Path(path)
    files = find_sums(path) if path.is_dir() else [path]
    if not files:
        raise SumError("%s: no .sum file" % path)
    try:
        sums = [(file, *read_sum(file)) for file in files]
    except OSError as error:
        raise SumError("%s: %s" % (error.filename, error.strerror)) from error
    tools = [tool for _, tool, _ in sums]
    runs = {}
    for file, tool, targets in sums:
        if tools.count(tool) > 1:
            tool = str(file.relative_to(path))
        for target, results in targets.items():
            runs[tool, target] = results
    if not any(runs.values()):
        raise SumError("%s: no test result" % path)
    return runs
