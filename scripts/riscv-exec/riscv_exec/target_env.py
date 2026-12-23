"""Changes to the environment of the program."""

import os


def changes(options):
    """Return a dict of name to new value, or to None to unset it."""
    result = dict.fromkeys(os.environ) if options.clear_env else {}
    result.update(dict.fromkeys(options.unset_env))
    for item in options.env:
        name, _, value = item.partition("=")
        result[name] = value
    return result


def apply(options):
    """Change the environment of this process."""
    for name, value in changes(options).items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value
