#!/usr/bin/env python3
"""Compare the results of two DejaGnu test runs.

OLD and NEW are .sum files, or directories to search for them, such as the
build directory of GCC.  The exit status is 1 when a test fails in NEW that
did not fail in OLD, and 2 when the results cannot be compared.
"""

import argparse
import sys
from collections import Counter
from itertools import zip_longest

from dejagnu import EXPECTED, NOT_RUN, UNEXPECTED, SumError, load


MAX_LINES = 20

NEW_FAILURE = "new failures"
FIXED = "fixed"
LOST = "no longer run"
ADDED = "new tests"
STILL_FAILING = "still failing"
LISTED = (NEW_FAILURE, FIXED, LOST)


def classify(old, new):
    """Return the kind of a change, or None if it does not matter.

    OLD or NEW is None when the test is not in that run.
    """
    if new in UNEXPECTED:
        return STILL_FAILING if old in UNEXPECTED else NEW_FAILURE
    if new in EXPECTED:
        if old in UNEXPECTED:
            return FIXED
        return None if old in EXPECTED else ADDED
    return None if old is None or old in NOT_RUN else LOST


def group_by_name(results):
    names = {}
    for status, name in results:
        names.setdefault(name, []).append(status)
    return names


def compare(old_results, new_results):
    """Return {kind: [(old status, new status, test name)]}."""
    old_names = group_by_name(old_results)
    new_names = group_by_name(new_results)
    changes = {}
    for name in {**new_names, **old_names}:
        old = Counter(old_names.get(name, []))
        new = Counter(new_names.get(name, []))
        # Several tests can share a name, and their order is not stable, so
        # pair the equal results first.
        same = old & new
        pairs = [(status, status) for status in same.elements()]
        pairs += zip_longest((old - same).elements(), (new - same).elements())
        for pair in pairs:
            changes.setdefault(classify(*pair), []).append((*pair, name))
    changes.pop(None, None)
    return changes


def print_run(title, changes, max_lines):
    print("=== %s ===" % title)
    for kind in LISTED:
        lines = changes.get(kind, [])
        if not lines:
            continue
        print("\n%s (%d):" % (kind.capitalize(), len(lines)))
        for old, new, name in lines[:max_lines]:
            print("  %s -> %s: %s" % (old or "none", new or "none", name))
        if max_lines is not None and len(lines) > max_lines:
            print("  ... and %d more, use --all to see them"
                  % (len(lines) - max_lines))
    counts = ["%d %s" % (len(changes[kind]), kind)
              for kind in (*LISTED, ADDED, STILL_FAILING) if kind in changes]
    print("\nTotal: %s\n" % (", ".join(counts) or "no change"))


def title(run):
    return " ".join(run).strip()


def compare_runs(old, new, max_lines):
    """Print all changes, and return the kinds that were found."""
    # Errors outside of any target mean that the tests did not start.
    for run in new:
        if run[1] == "":
            old.setdefault(run, [])
    common = [run for run in new if run in old]
    if not common:
        raise SumError("OLD and NEW have no target in common\n  OLD: %s\n"
                       "  NEW: %s" % ("\n       ".join(map(title, old)),
                                      "\n       ".join(map(title, new))))
    found = set()
    for run in common:
        changes = compare(old[run], new[run])
        print_run(title(run), changes, max_lines)
        found.update(changes)
    for run in old:
        if run not in new:
            print("Only in OLD: %s, %d results" % (title(run), len(old[run])))
            found.add(LOST)
    for run in new:
        if run not in old:
            failures = sum(status in UNEXPECTED for status, _ in new[run])
            print("Only in NEW: %s, %d results, %d unexpected"
                  % (title(run), len(new[run]), failures))
    return found


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("old", metavar="OLD")
    parser.add_argument("new", metavar="NEW")
    parser.add_argument("--all", action="store_true",
                        help="list all changes, not only the first %d of "
                             "each kind" % MAX_LINES)
    parser.add_argument("--strict", action="store_true",
                        help="also fail when a test is no longer run")
    args = parser.parse_args()
    try:
        found = compare_runs(load(args.old), load(args.new),
                             None if args.all else MAX_LINES)
    except SumError as error:
        print("error: %s" % error, file=sys.stderr)
        return 2
    return int(NEW_FAILURE in found or (args.strict and LOST in found))


if __name__ == "__main__":
    sys.exit(main())
