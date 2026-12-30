"""Look for the tools and the libraries of the host."""

import os
import shlex
import subprocess
import tempfile

from .errors import Error


class Host:
    """The machine that builds the toolchain. log is a file for the details."""

    def __init__(self, env, log, quiet=False):
        self.env = env
        self.log = log
        self.quiet = quiet
        self.has_compiler = False

    def say(self, text, end="\n"):
        self.log.write(text + end)
        if not self.quiet:
            print(text, end=end, flush=True)

    def warn(self, text):
        self.log.write("warning: %s\n" % text)
        print("configure: warning: " + text, flush=True)

    def run(self, command):
        """Run the command, and return its status and its output."""
        self.log.write("$ %s\n" % " ".join(map(shlex.quote, command)))
        try:
            run = subprocess.run(command, env=self.env,
                                 stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT)
        except OSError as error:
            status, output = 127, str(error) + "\n"
        else:
            status = run.returncode
            output = run.stdout.decode("utf-8", "replace")
        self.log.write(output)
        if status:
            self.log.write("exit status %d\n" % status)
        return status, output

    def call(self, command):
        """Run a command that shows its output, and return its status."""
        self.log.write("$ %s\n" % " ".join(map(shlex.quote, command)))
        self.log.flush()
        return subprocess.call(command, env=self.env,
                               stdin=subprocess.DEVNULL)

    def flags(self, name):
        """Return the words of a variable such as CC or LDFLAGS."""
        return shlex.split(self.env.get(name, ""))

    def _paths(self, names):
        """Find programs. The order in PATH counts more than in NAMES."""
        for directory in self.env.get("PATH", os.defpath).split(os.pathsep):
            for name in names:
                path = os.path.join(self.env["PWD"], directory, name)
                if os.path.isfile(path) and os.access(path, os.X_OK):
                    yield path

    def find(self, variable, names, is_gnu=False):
        """Return the path of a program, or None.

        The user can set the variable to choose another one. is_gnu is for a
        program that must come from GNU.
        """
        self.say("checking for %s%s... " % ("GNU " if is_gnu else "",
                                            names[0]), end="")
        path = self.env.get(variable) or next(
            (path for path in self._paths(names)
             if not is_gnu or "GNU" in self.run([path, "--version"])[1]), None)
        self.say(path or "no")
        return path

    def which(self, name):
        """Return the path of a program, or an empty string."""
        return next(self._paths([name]), "")

    def absolute(self, command):
        """Return the command with absolute paths, whatever PATH is later. It
        can have more than one program, such as "ccache gcc"."""
        def path_of(word):
            if word.startswith("-") or os.path.isabs(word):
                return word
            if "/" in word:
                return os.path.join(self.env["PWD"], word)
            return self.which(word) or word
        return " ".join(map(path_of, command.split()))

    def compile(self, source, libs=()):
        """Tell if the C compiler can build a program."""
        with tempfile.TemporaryDirectory(prefix="conftest-", dir=".") as tmp:
            file = os.path.join(tmp, "conftest.c")
            with open(file, "w") as output:
                output.write(source)
            self.log.write(source)
            return self.run(
                self.flags("CC") + self.flags("CPPFLAGS")
                + self.flags("CFLAGS") + self.flags("LDFLAGS")
                + ["-o", os.path.join(tmp, "conftest"), file, *libs]
                + self.flags("LIBS"))[0] == 0

    def find_compiler(self):
        """Set CC, and check that it works."""
        if self.has_compiler:
            return
        self.has_compiler = True
        self.say("checking for the C compiler... ", end="")
        if not self.env.get("CC"):
            self.env["CC"] = next(
                (name for name in ("gcc", "cc", "clang")
                 if self.which(name)), "")
        self.say(self.env["CC"] or "no")
        if not self.env["CC"]:
            raise Error("no C compiler found. Set CC to use another one")
        if not self.compile("int main(void) { return 0; }\n"):
            raise Error("the C compiler %s cannot build programs. See "
                        "config.log for the details" % self.env["CC"])
        self.env["CC"] = self.absolute(self.env["CC"])

    def tool(self, variable, names):
        """Return the command for a tool of the build. If it is not there, it
        only matters for the parts that need it."""
        return self.absolute(self.find(variable, names) or names[0])

    def has_libraries(self, libraries):
        """Tell if all libraries are there. LIBRARIES has pairs of a library
        and a function. Each library can need those before it."""
        libs = []
        found_all = True
        for library, function in libraries:
            self.say("checking for %s in -l%s... " % (function, library),
                     end="")
            found = self.compile("char %s(void);\n"
                                 "int main(void) { return %s(); }\n"
                                 % (function, function),
                                 ["-l" + library, *libs])
            self.say("yes" if found else "no")
            if found:
                libs.insert(0, "-l" + library)
            found_all = found_all and found
        return found_all
