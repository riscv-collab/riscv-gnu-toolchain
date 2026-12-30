"""How much memory the build can use."""

import os

GIB = 1 << 30


def cgroup_limits(root="/"):
    """The memory limits of this process, such as those of a container."""
    try:
        with open(os.path.join(root, "proc/self/cgroup")) as file:
            path = next(line.rstrip("\n")[len("0::/"):] for line in file
                        if line.startswith("0::/"))
    except (OSError, StopIteration):
        return []
    top = os.path.join(root, "sys/fs/cgroup")
    group = os.path.join(top, path)
    limits = []
    while True:
        try:
            with open(os.path.join(group, "memory.max")) as file:
                limits.append(int(file.read()))
        except (OSError, ValueError):
            pass  # No such file, or "max".
        if len(group) <= len(top) + 1:
            return limits
        group = os.path.dirname(group)


def usable_memory():
    """In bytes, or None if unknown."""
    try:
        total = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    except (OSError, ValueError):
        return None
    return min([total, *cgroup_limits()])


def job_limit(per_job, memory):
    """How many jobs fit into memory, at least one.  Empty if unknown."""
    return str(max(1, memory // per_job)) if memory else ""
