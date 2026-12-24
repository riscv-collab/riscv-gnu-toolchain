"""One module for each way to run a program.

A backend module has:

  OPTIONS          names of the optional features (see cli.py) it supports
  build_command()  return the command as a list; the first item is a path

build_command(program, args, elf, isa, options) may change os.environ.  ISA is
None if options.cpu is set and the program has no arch attribute.
"""

import importlib

NAMES = ("qemu", "spike", "native")


def load(name):
    """Import only the backend that is used, to start fast."""
    return importlib.import_module("." + name, __name__)
