"""Read the lists of known failures.  See test/allowlist/README.md."""

import re
import shlex
import sys
from pathlib import Path

from dejagnu import UNEXPECTED, parse_result

# riscv-exec has the parser for arch strings and the list of profiles.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "riscv-exec"))

from riscv_exec import isa  # noqa: E402
from riscv_exec.errors import Error as ArchError  # noqa: E402


LIBCS = {"glibc", "musl", "newlib", "newlib-nano", "picolibc", "uclibc"}
HEADER = re.compile(r"\[([^]]*)\](.*)")
CONDITION = re.compile(r"(libc|xlen|abi|ext|pie)(!?=)([a-z0-9,-]+)$")
UNTIL = re.compile(r"\d{4}-(0[1-9]|1[0-2])$")


class AllowlistError(Exception):
    """The allowlist, or the target to check with it, is not valid."""


class Config:
    """What the conditions of an allowlist are checked against."""

    def __init__(self, libc, target, arch=None, abi=None, pie=False):
        """TARGET is the DejaGnu name, such as board/-march=rv64gc/-mabi=lp64d.

        ARCH, ABI and PIE are the defaults of the compiler.
        """
        options = {"-march": arch, "-mabi": abi} if arch else {}
        options.update(part.split("=", 1) for part in target.split("/")
                       if "=" in part)
        if "-march" not in options:
            raise AllowlistError("target '%s' has no -march" % target)
        try:
            # The S profiles only add extensions for supervisor mode.
            parsed = isa.parse(re.sub(r"^(rv[ab]\d+)s64", r"\1u64",
                                      options["-march"]))
        except ArchError as error:
            raise AllowlistError(
                "target '%s': %s" % (target, error)) from error
        self.values = {
            "libc": {libc},
            "xlen": {str(parsed.xlen)},
            "abi": {options.get("-mabi")},
            "ext": {parsed.base, *parsed.extensions},
            "pie": {"yes" if pie else "no"},
        }


class Section:
    """A header line, and the results below it."""

    def __init__(self, header):
        match = HEADER.match(header)
        if not match:
            raise ValueError("expected '[conditions]'")
        self.title = "[%s]" % match.group(1)
        self.conditions = [self._condition(text)
                           for text in match.group(1).split()]
        self.reason = self.bug = self.until = ""
        self.flaky = False
        for word in shlex.split(match.group(2)):
            key, _, value = word.partition("=")
            if word == "flaky":
                self.flaky = True
            elif key in ("reason", "bug", "until") and value:
                setattr(self, key, value)
            else:
                raise ValueError("unknown note '%s'" % word)
        if self.until and not UNTIL.match(self.until):
            raise ValueError("'until' must be YYYY-MM")
        self.results = []

    @staticmethod
    def _condition(text):
        match = CONDITION.match(text)
        if not match:
            raise ValueError("bad condition '%s'" % text)
        key, operator, values = match.groups()
        values = set(values.split(","))
        known = {"libc": LIBCS, "xlen": {"32", "64"},
                 "pie": {"yes", "no"}}.get(key, values)
        if "" in values or not values <= known:
            raise ValueError("bad value in '%s'" % text)
        return key, operator == "=", values

    def applies(self, config):
        return all(bool(values & config.values[key]) == wanted
                   for key, wanted, values in self.conditions)

    def expired(self, month):
        """MONTH is the current one, as YYYY-MM."""
        return bool(self.until) and self.until < month


def read_allowlist(path):
    """Return the sections of the file PATH."""
    sections = []
    with open(path, encoding="utf-8") as file:
        for number, line in enumerate(file, 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                if line.startswith("["):
                    sections.append(Section(line))
                    continue
                result = parse_result(line)
                if not result or result[0] not in UNEXPECTED:
                    raise ValueError("expected '[conditions]' or 'FAIL: name'")
                if not sections:
                    raise ValueError("a '[conditions]' line must come first")
                sections[-1].results.append(result)
            except ValueError as error:
                raise AllowlistError(
                    "%s:%d: %s" % (path, number, error)) from error
    return sections


def first_word(name):
    """The test file.  Results of GDB have a colon after it."""
    return name.split(" ", 1)[0].rstrip(":")


class Matcher:
    """Find the entries of SECTIONS that cover a result.

    With PREFIX, an entry covers all results of a test that start with it:
    "FAIL: a.c" covers "FAIL: a.c execution test", but not "FAIL: a.cc".
    Without it, only the name of an .exp file covers all results of the file.
    """

    def __init__(self, sections, prefix):
        self.prefix = prefix
        self.entries = {}
        for section in sections:
            for status, name in section.results:
                self.entries.setdefault(first_word(name), []).append(
                    (section, status, name))

    def covering(self, name):
        """Return the entries for the test NAME, with any status."""
        return [entry for entry in self.entries.get(first_word(name), [])
                if name == entry[2]
                or (self.prefix and name.startswith(entry[2]))
                or (entry[2].endswith(".exp")
                    and name.startswith(entry[2] + ": "))]
