"""Run a command with a time limit."""

import os
import resource
import signal
import subprocess
import sys
import time

from .errors import EXIT_CANNOT_RUN, EXIT_TIMEOUT, Error

# Signals that a terminal sends to all programs in the foreground.
KEYS = (signal.SIGINT, signal.SIGQUIT, signal.SIGTSTP)


def wait(process, seconds, new_session):
    """Wait for PROCESS and pass signals on to it."""
    if not hasattr(signal, "sigtimedwait"):
        return process.wait(seconds)  # macOS: only the handlers of run().
    send = os.killpg if new_session else os.kill
    end = time.monotonic() + seconds
    numbers = {number for number in KEYS + (signal.SIGTERM, signal.SIGHUP)
               if signal.getsignal(number) != signal.SIG_IGN}
    numbers.add(signal.SIGCHLD)
    old = signal.pthread_sigmask(signal.SIG_BLOCK, numbers)
    try:
        while process.poll() is None:
            info = signal.sigtimedwait(numbers,
                                       max(0, end - time.monotonic()))
            if info is None:
                raise subprocess.TimeoutExpired(process.args, seconds)
            number = info.si_signo
            # The code is above 0 for a key.  The process got that one too,
            # unless it is in its own session.
            missed = new_session or info.si_code <= 0
            if number == signal.SIGTSTP:
                # Not SIGTSTP: the kernel drops it in the new session.
                if missed:
                    send(process.pid, signal.SIGSTOP)
                os.kill(os.getpid(), signal.SIGSTOP)
                send(process.pid, signal.SIGCONT)
            elif number != signal.SIGCHLD and (missed or number not in KEYS):
                os.kill(process.pid, number)
        return process.returncode
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, old)


def run(command, seconds):
    """Run COMMAND and exit in the same way as it does."""
    # A new session lets us kill its children too, but takes away the terminal.
    new_session = not os.isatty(0)
    process = None
    early = []

    # For signals that arrive before or after wait().
    def forward(number, _):
        if process is None:
            early.append(number)
        elif new_session or number not in KEYS:
            process.send_signal(number)

    signal.signal(signal.SIGCHLD, signal.SIG_DFL)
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
        code = wait(process, seconds, new_session)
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
