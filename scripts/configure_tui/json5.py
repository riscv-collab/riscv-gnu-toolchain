"""Read the part of JSON5 that a configuration needs, as Python has no parser.

This is JSON with comments, trailing commas, names without quotes, and strings
in single quotes.
"""

import json
import re

from configure.errors import Error


_SPACE = re.compile(r"(?:\s+|//[^\n]*|/\*.*?\*/)*", re.S)
_NAME = re.compile(r"[A-Za-z_$][\w$]*")
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?(?![\w.])")
_STRING = re.compile(r'"((?:[^"\\\n]|\\.)*)"' r"|'((?:[^'\\\n]|\\.)*)'")
_ESCAPE = re.compile(r'\\(u[0-9A-Fa-f]{4}|.)|"')
_WORDS = {"true": True, "false": False, "null": None}


class _Parser:
    def __init__(self, text, path):
        self.text = text
        self.path = path
        self.pos = 0

    def fail(self, message, pos=None):
        before = self.text[:self.pos if pos is None else pos]
        line = before.count("\n") + 1
        column = len(before) - (before.rfind("\n") + 1) + 1
        raise Error("%s:%d:%d: %s" % (self.path, line, column, message))

    def peek(self):
        """Skip spaces and comments, and return the next character."""
        self.pos = _SPACE.match(self.text, self.pos).end()
        return self.text[self.pos:self.pos + 1]

    def match(self, regex):
        found = regex.match(self.text, self.pos)
        if found:
            self.pos = found.end()
        return found

    def string(self):
        start = self.pos
        found = self.match(_STRING)
        if not found:
            self.fail("this string has no end")
        body = found.group(1) if found.group(1) is not None else found.group(2)

        def to_json(escape):
            if escape.group() == '"':
                return '\\"'
            return "'" if escape.group(1) == "'" else escape.group()
        try:
            return json.loads('"%s"' % _ESCAPE.sub(to_json, body))
        except ValueError:
            self.fail("bad character or escape in this string", start)

    def items(self, end):
        """Stop at each item of a list or an object."""
        self.pos += 1
        while self.peek() != end:
            yield
            if self.peek() == ",":
                self.pos += 1
            elif self.peek() != end:
                self.fail("expected ',' or '%s'" % end)
        self.pos += 1

    def member(self, result):
        start = self.pos
        if self.peek() in ("'", '"'):
            name = self.string()
        else:
            found = self.match(_NAME)
            if not found:
                self.fail("expected a name")
            name = found.group()
        if name in result:
            self.fail("%s is given twice" % name, start)
        if self.peek() != ":":
            self.fail("expected ':'")
        self.pos += 1
        result[name] = self.value()

    def value(self):
        char = self.peek()
        if char == "{":
            result = {}
            for _ in self.items("}"):
                self.member(result)
            return result
        if char == "[":
            return [self.value() for _ in self.items("]")]
        if char in ("'", '"'):
            return self.string()
        number = self.match(_NUMBER)
        if number:
            return json.loads(number.group())
        start = self.pos
        word = self.match(_NAME)
        if word and word.group() in _WORDS:
            return _WORDS[word.group()]
        self.fail("expected a value" + (": use quotes for a string" if word
                                        else ""), start)


def loads(text, path="<string>"):
    parser = _Parser(text, path)
    value = parser.value()
    if parser.peek():
        parser.fail("expected the end of the file")
    return value
