"""Messages to the user."""

import sys

from .errors import EXIT_CANNOT_RUN, Error


def warn(message):
    print("riscv-exec: warning: " + message, file=sys.stderr, flush=True)


def missing_extensions(simulator, names, strict):
    """Report the extensions NAMES that SIMULATOR does not support."""
    if not names:
        return
    message = "%s does not support %s" % (simulator, ", ".join(names))
    if strict:
        raise Error(message, EXIT_CANNOT_RUN)
    warn(message)
