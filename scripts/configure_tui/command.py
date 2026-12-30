"""Shell commands: read one that runs configure, and make the ones to run."""

import os
import re
import shlex

from configure.errors import Error

from .config_file import read_build
from .options import from_args, to_args


def quote(words):
    return " ".join(map(shlex.quote, words))


def configure_command(root, settings):
    """Return the configure command to run in the current directory."""
    here = os.path.realpath(".") == os.path.realpath(root)
    return [os.path.join("." if here else root, "configure")] + \
        to_args(settings)


def from_command(text, directory):
    """Return the settings of a command that somebody copied from a shell."""
    lexer = shlex.shlex(text.replace("\\\n", " "), posix=True,
                        punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        words = list(lexer)
    except ValueError as error:
        raise Error("cannot read this command: %s" % error) from None
    if words[:1] in (["$"], ["#"]):
        del words[0]
    start = [i for i, word in enumerate(words)
             if os.path.basename(word) == "configure"]
    if start:
        # Variables can come before the command.
        first = start[0]
        while first and re.match(r"[A-Za-z_]\w*=", words[first - 1]):
            first -= 1
        words = words[first:start[0]] + words[start[0] + 1:]
    elif not words or not words[0].startswith("-"):
        raise Error("there is no configure command here")
    end = [i for i, word in enumerate(words)
           if re.match(r"[();<>|&]+$|#", word)]
    if end:
        words = words[:end[0]]
    return from_args([os.path.expandvars(word) for word in words], directory)


def has_old_steps(settings):
    """Whether this directory has steps that make did with other settings.

    make does not do these again, because it does not look at the options.
    """
    if not os.path.isdir("stamps") or not os.listdir("stamps"):
        return False
    try:
        return to_args(read_build(".")) != to_args(settings)
    except Error:
        return True
