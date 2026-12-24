"""Run a command with a time limit."""

import os
import resource
import signal
import subprocess
import sys

from .errors import EXIT_CANNOT_RUN, EXIT_TIMEOUT, Error


def run(command, seconds):
    """Run COMMAND and exit in the same way as it does."""
    # A new session lets us kill its children too, but takes away the terminal.
    new_session = not os.isatty(0)
    process = None
    early = []

    def forward(number, _):
        if process is None:
            early.append(number)
        elif new_session or number not in (signal.SIGINT, signal.SIGQUIT):
            process.send_signal(number)
        # Else it is Ctrl+C or Ctrl+\, which the terminal sends to both.

    for number in (signal.SIGINT, signal.SIGQUIT, signal.SIGTERM,
                   signal.SIGHUP):
        if signal.getsignal(number) != signal.SIG_IGN:
            signal.signal(number, forward)
    try:
        process = subprocess.Popen(command, start_new_session=new_session)
    except OSError as error:
        raise Error("%s: %s" % (command[0], error.strerror),
                    EXIT_CANNOT_RUN) from None
    try:
        for number in early:
            process.send_signal(number)
        code = process.wait(seconds)
    except subprocess.TimeoutExpired:
        raise Error("timeout after %g seconds" % seconds,
                    EXIT_TIMEOUT) from None
    finally:
        if process.returncode is None:
            if new_session:
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
            process.wait()
    if code < 0:
        # Die from the same signal, without a second core file.
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        if code != -signal.SIGKILL:
            signal.signal(-code, signal.SIG_DFL)
        os.kill(os.getpid(), -code)
    sys.exit(code)
