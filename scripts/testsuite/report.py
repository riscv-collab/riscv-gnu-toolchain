#!/usr/bin/env python3
"""Report the unexpected results of a DejaGnu test run.

PATH is a .sum file, or a directory to search for them.  Failures listed in
the allowlist are left out.  The exit status is 1 if any other test fails or
no test ran, and 2 if the results cannot be checked.
"""

import argparse
import sys
from datetime import date
from functools import partial
from pathlib import Path

from allowlist import (LIBCS, AllowlistError, Config, Matcher, first_word,
                       read_allowlist)
from dejagnu import EXPECTED, UNEXPECTED, SumError, find_sums, read_sum


ALLOWLIST = Path(__file__).resolve().parents[2] / "test" / "allowlist"
MAX_LINES = 20


def load(paths):
    """Return {target: {tool: results}} for all .sum files in PATHS."""
    targets = {}
    for path in map(Path, paths):
        for file in find_sums(path) if path.is_dir() else [path]:
            try:
                tool, runs = read_sum(file)
            except OSError as error:
                raise SumError("%s: %s" % (file, error.strerror)) from error
            for target, results in runs.items():
                tools = targets.setdefault(target, {})
                tools.setdefault(tool, []).extend(results)
    if not targets:
        raise SumError("no test result in %s: the tests did not run"
                       % ", ".join(paths))
    return targets


def check(results, matcher):
    """Return the unexpected results, and the used and the passing entries."""
    unexpected = []
    used = set()
    passing = set()
    for status, name in results:
        entries = matcher.covering(name)
        if status in EXPECTED:
            passing.update(entries)
        elif status in UNEXPECTED:
            allowed = [entry for entry in entries if entry[1] == status]
            used.update(allowed)
            if not allowed:
                unexpected.append((status, name))
    return unexpected, used, passing


def print_notes(sections, used, passing):
    """Print what should be cleaned up.  This never changes the verdict."""
    month = date.today().strftime("%Y-%m")
    for section in sections:
        if section.expired(month):
            print("Expired in %s: %s %s" % (
                section.until, section.title, section.bug or section.reason))
    stale = [entry for section in sections if not section.flaky
             for entry in dict.fromkeys(
                 (section, *result) for result in section.results)
             if entry in passing and entry not in used]
    if stale:
        print("\nAllowed, but did not fail in this run (%d):" % len(stale))
        for section, status, name in stale[:MAX_LINES]:
            print("  %s: %s  %s" % (status, name, section.title))
        if len(stale) > MAX_LINES:
            print("  ... and %d more" % (len(stale) - MAX_LINES))


def print_summary(tool, table):
    """TABLE is {target: {tool: unexpected results}}."""
    columns = list(dict.fromkeys(name for row in table.values()
                                 for name in row))
    print("\n========= Summary of %s testsuite =========" % tool)
    print("Unexpected results / tests that have them\n")
    print(" | ".join("%13s" % name for name in columns) + " | target")
    for target, row in table.items():
        cells = []
        for name in columns:
            cell = "-"
            if name in row:
                tests = {first_word(test) for _, test in row[name]}
                cell = "%d / %d" % (len(row[name]), len(tests))
            cells.append("%13s" % cell)
        print(" | ".join(cells) + " | " + target)


def report(tool, targets, sections, config_for):
    """Print the report, and tell if there is nothing unexpected.

    CONFIG_FOR makes a Config from the name of a target.
    """
    table = {}
    active = []
    used = set()
    passing = set()
    empty = []
    for target, tools in targets.items():
        # Errors outside of any target: the tests did not start.
        applicable = []
        if target:
            config = config_for(target)
            applicable = [s for s in sections if s.applies(config)]
        active += applicable
        # A GCC test gives several results, and one entry covers them all.
        matcher = Matcher(applicable, prefix=tool == "gcc")
        row = table[target or "no target"] = {}
        for name, results in tools.items():
            row[name], tool_used, tool_passing = check(results, matcher)
            used |= tool_used
            passing |= tool_passing
            if row[name]:
                print("\t\t=== %s: Unexpected results for %s ==="
                      % (name, target or "no target"))
                for result in row[name]:
                    print("%s: %s" % result)
        # One tool may have no test to run, for example with RUNTESTFLAGS.
        if all(status == "ERROR" for results in tools.values()
               for status, _ in results):
            empty.append(target or "no target")
    print_summary(tool, table)
    print_notes([s for s in sections if s in active], used, passing)
    for target in empty:
        print("No test result for %s" % target)
    return not empty and not any(
        results for row in table.values() for results in row.values())


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("tool", choices=("gcc", "binutils", "gdb"))
    parser.add_argument("libc", choices=sorted(LIBCS))
    parser.add_argument("paths", metavar="PATH", nargs="+")
    parser.add_argument("--allowlist", type=Path, metavar="FILE",
                        help="use FILE, not test/allowlist/<tool>.txt")
    parser.add_argument("--arch", help="the default -march of the compiler, "
                        "for targets without one")
    parser.add_argument("--abi", help="the default -mabi, used with --arch")
    parser.add_argument("--default-pie", action="store_true",
                        help="the compiler makes PIE by default")
    args = parser.parse_args()
    path = args.allowlist or ALLOWLIST / (args.tool + ".txt")
    try:
        sections = []
        if args.allowlist or path.exists():
            sections = read_allowlist(path)
        passed = report(
            args.tool, load(args.paths), sections,
            partial(Config, args.libc, arch=args.arch, abi=args.abi,
                    pie=args.default_pie))
    except (AllowlistError, SumError) as error:
        print("error: %s" % error, file=sys.stderr)
        return 2
    except OSError as error:
        print("error: %s: %s" % (error.filename, error.strerror),
              file=sys.stderr)
        return 2
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
