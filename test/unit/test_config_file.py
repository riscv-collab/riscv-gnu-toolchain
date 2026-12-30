"""Unit tests for configure-tui and its configuration files."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "test/golden")]

import golden  # noqa: E402
from configure.errors import Error  # noqa: E402
from configure.options import OPTIONS as CONFIGURE_OPTIONS  # noqa: E402
from configure.settings import TARGETS  # noqa: E402
from configure_tui import json5  # noqa: E402
from configure_tui.config_file import (read_file, to_text,  # noqa: E402
                                       write_file)
from configure_tui.options import (NOT_LISTED, OPTIONS,  # noqa: E402
                                   from_args, from_data, merge, to_args)

EXAMPLE = """\
// A toolchain for GCC work
{
  target: 'linux', /* glibc */
  prefix: "tc",
  "arch": ["rv64gcv", "zba"],
  tune: "rocket",
  enable_llvm: true,
  enable_gdb: false,
  languages: ["c", "c++"],
  guile: false,
  src: { gcc: "../gcc", },
  env: { CC: "gcc -m64" },
}
"""
EXAMPLE_ARGS = [
    "--enable-linux", "--prefix=/x/y/tc", "--with-arch=rv64gcv_zba",
    "--with-tune=rocket", "--with-languages=c,c++", "--disable-gdb",
    "--enable-llvm", "--without-guile", "--with-gcc-src=/x/gcc", "CC=gcc -m64"]


class Json5Test(unittest.TestCase):
    def test_values(self):
        for text, value in [
                ("{}", {}), ("[1, 2.5, -3,]", [1, 2.5, -3]),
                ("{a: true, 'b-c': null, \"d\": [[]]}",
                 {"a": True, "b-c": None, "d": [[]]}),
                (r"""['it\'s "x"', "it's \"x\"", "\u0041\n//"]""",
                 ['it\'s "x"', 'it\'s "x"', "A\n//"]),
                ("/* a\n */ [ // b\n ] // c", [])]:
            with self.subTest(text):
                self.assertEqual(json5.loads(text), value)

    def test_errors(self):
        for text, message in [
                ("", "1:1: expected a value"),
                ("{\n  a: rv64gc,\n}", "2:6: expected a value: use quotes"),
                ("{a: 1 b: 2}", "1:7: expected ',' or '}'"),
                ("{a: 1,\n a: 2}", "2:2: a is given twice"),
                ("{a 1}", "1:4: expected ':'"), ("{a:1,,}", "1:6: expected a"),
                ("[1", "1:3: expected ','"), ("'a\n'", "1:1: this string"),
                (r"'\q'", "1:1: bad character"), ("/* a", "1:1: expected"),
                ("1.2.3", "1:1: expected"), ("{} x", "1:4: expected the end")]:
            with self.subTest(text), self.assertRaises(Error) as caught:
                json5.loads(text, "f")
            self.assertIn("f:" + message, str(caught.exception))


class OptionsTest(unittest.TestCase):
    def test_same_options_as_configure(self):
        ours = {option.option for option in OPTIONS.values() if option.option}
        ours |= {"--enable-" + target for target in TARGETS}
        ours |= set(NOT_LISTED)
        self.assertEqual(ours - {"--prefix"},
                         {option.on for option in CONFIGURE_OPTIONS.values()})

    def test_example(self):
        settings = from_data(json5.loads(EXAMPLE), "/x/y")
        self.assertEqual(to_args(settings), EXAMPLE_ARGS)

    def test_golden_configurations(self):
        """What a file has gives the same settings as the options."""
        for name, (args, _) in golden.CONFIGS.items():
            with self.subTest(name):
                settings = from_args(args, "/x/y")
                self.assertEqual(from_args(to_args(settings), "/"), settings)
                text = to_text(settings)
                self.assertEqual(from_data(json5.loads(text), "/"), settings)

    def test_all_settings(self):
        settings = {"env": {"CC": "a 'b' \"c\""},
                    "configure_args": ["--with-isa-spec=2.2", "--quiet"]}
        for name, option in OPTIONS.items():
            settings[name] = (option.choices or ("/x y",))[0]
            if option.kind == "flag":
                settings[name] = "no"
        self.assertEqual(from_data(json5.loads(to_text(settings)), "/"),
                         settings)
        self.assertEqual(from_args(to_args(settings), "/"), settings)

    def test_from_args(self):
        for args, settings in [
                (["--enable-musl", "--enable-linux"], {"target": "linux"}),
                (["--disable-linux"], {"target": "newlib"}),
                (["--with-isa_spec=2.2"],
                 {"configure_args": ["--with-isa-spec=2.2"]}),
                (["--enable-llvm=no"], {"enable_llvm": "no"}),
                (["--with_host_libs=static"], {"host_libs": "static"}),
                (["--prefix", "a"], {"prefix": "/x/a"}),
                (["-prefix=/b"], {"prefix": "/b"}),
                (["--without-system-zlib"], {"system_zlib": "no"})]:
            with self.subTest(args):
                self.assertEqual(from_args(args, "/x"), settings)

    def test_errors(self):
        for data, message in [
                ([], "expected an object"), ({"a": 1}, "unknown setting: a"),
                ({"src": {"a": "b"}}, "unknown setting: src.a"),
                ({"src": "b"}, "src must be"),
                ({"enable_gdb": "no"}, "enable_gdb must be true or false"),
                ({"arch": [1]}, "arch must be a list of strings"),
                ({"arch": True}, "arch must be"), ({"abi": None}, "abi must be"),
                ({"target": "glibc"}, "target cannot be glibc, only native, "),
                ({"env": {"CC": 1}}, "env must be"),
                ({"configure_args": "a"}, "configure_args must be")]:
            with self.subTest(data), self.assertRaises(Error) as caught:
                from_data(data, "/")
            self.assertIn(message, str(caught.exception))
        for arg in ["--with-foo", "--enable-gbd", "riscv64", "--prefix",
                    "--enable-llvm=maybe"]:
            with self.subTest(arg), self.assertRaises(Error):
                from_args([arg], "/")

    def test_merge(self):
        self.assertEqual(
            merge({"arch": "a", "abi": "b", "env": {"CC": "c", "CXX": "d"}},
                  {"arch": "e", "env": {"CC": "f"}}),
            {"arch": "e", "abi": "b", "env": {"CC": "f", "CXX": "d"}})


class CommandTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()
        self.file = self.dir / "a.json5"

    def run_tui(self, *args, status=0):
        run = subprocess.run([str(ROOT / "configure-tui"), *args],
                             cwd=str(self.dir), stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, universal_newlines=True)
        self.assertEqual(run.returncode, status, run.stdout)
        return run.stdout

    def test_print(self):
        self.file.write_text(EXAMPLE)
        out = self.run_tui("a.json5", "--print", "--with-arch=rv32gc")
        self.assertTrue(out.startswith("%s/configure --enable-linux " % ROOT))
        self.assertIn(" --prefix=%s/tc --with-arch=rv32gc " % self.dir, out)
        self.assertTrue(out.endswith(" 'CC=gcc -m64'\n"))

    def test_errors(self):
        self.file.write_text("{\n  arhc: 'rv64gc' }")
        out = self.run_tui("a.json5", "--print", status=1)
        self.assertEqual(out, "configure-tui: error: a.json5: "
                              "unknown setting: arhc\n")
        self.assertIn("nothing to do", self.run_tui("a.json5", status=1))
        self.assertIn("cannot read b", self.run_tui("b", "--print", status=1))
        self.assertIn("is not configured", self.run_tui(".", "--print",
                                                        status=1))

    def test_does_not_write_over_a_file(self):
        self.file.write_text("// notes")
        self.run_tui("--save", "a.json5", "--enable-linux", status=1)
        self.assertEqual(self.file.read_text(), "// notes")

    def test_write_file(self):
        settings = {"arch": "rv64gc" + "_zvl128b" * 30, "prefix": "/i"}
        write_file(str(self.file), settings)
        self.assertEqual(read_file(str(self.file)), settings)

    def test_run_and_read_the_build_directory(self):
        self.file.write_text("""{ target: "musl", prefix: "it's here",
            host_libs: "system", arch: ["rv64gc", "zba"] }""")
        self.run_tui("a.json5", "--run")
        settings = (self.dir / "config.mk").read_text()
        self.assertIn("\nDEFAULT_TARGET := musl\n", settings)
        self.assertIn("--with-arch=rv64gc_zba\n", settings)
        self.assertEqual(self.run_tui(".", "--print"),
                         self.run_tui("a.json5", "--print"))

        self.assertNotIn("make clean", self.run_tui(".", "--run",
                                                    "--with-abi=lp64"))
        (self.dir / "stamps").mkdir()
        (self.dir / "stamps/build-musl-linux").touch()
        self.assertNotIn("make clean", self.run_tui(".", "--run"))
        self.assertIn("make clean", self.run_tui(".", "--run",
                                                 "--with-abi=lp64d"))
        self.assertIn("--with-abi=lp64d", self.run_tui(".", "--print"))


if __name__ == "__main__":
    unittest.main()
