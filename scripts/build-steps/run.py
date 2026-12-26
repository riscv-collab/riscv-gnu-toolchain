#!/usr/bin/env python3
"""Run one build step.  Only for use by the Makefile, which decides when a
step must run and passes the settings in the environment."""

import os
import sys
from functools import partial
from pathlib import Path

from config import Config, ConfigError
from runner import run_step
from steps import find_step


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: run.py stamps/<step>")
    stamp = sys.argv[1]
    step = find_step(Path(stamp).name)
    if not step:
        sys.exit("run.py: unknown step: " + stamp)
    config = Config(os.environ)
    try:
        if Path(stamp).name in config.COPIED_STEPS.split():
            return run_step(stamp, lambda run: None, config.MAKE, os.environ)
        return run_step(stamp, partial(step, config=config), config.MAKE,
                        os.environ)
    except (ConfigError, OSError) as error:
        sys.exit("run.py: %s: %s" % (stamp, error))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
