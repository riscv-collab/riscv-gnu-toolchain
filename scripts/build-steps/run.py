#!/usr/bin/env python3
"""Run one build step.  Only for use by the Makefile, which decides when a
step must run and passes the settings in the environment."""

import os
import sys
from functools import partial
from pathlib import Path

from config import Config, ConfigError
from runner import rebuild_step, run_step
from steps import find_step


def main():
    args = sys.argv[1:]
    rebuild = args[:1] == ["--rebuild"]
    if rebuild:
        args.pop(0)
    if len(args) != 1:
        sys.exit("usage: run.py [--rebuild] stamps/<step>")
    stamp = args[0]
    step = find_step(Path(stamp).name)
    if not step:
        sys.exit("run.py: unknown step: " + stamp)
    config = Config(os.environ)
    try:
        if Path(stamp).name in config.COPIED_STEPS.split():
            return run_step(stamp, lambda run: None, config.MAKE, os.environ)
        run = rebuild_step if rebuild else run_step
        return run(stamp, partial(step, config=config), config.MAKE,
                   os.environ)
    except (ConfigError, OSError) as error:
        sys.exit("run.py: %s: %s" % (stamp, error))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
