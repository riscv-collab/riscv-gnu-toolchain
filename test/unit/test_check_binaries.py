"""Tests for scripts/host-toolchain/check-binaries.py."""

import importlib.util
import struct
import tempfile
import unittest
from pathlib import Path

SCRIPT = (Path(__file__).resolve().parents[2] / "scripts" / "host-toolchain"
          / "check-binaries.py")
SPEC = importlib.util.spec_from_file_location("check_binaries", str(SCRIPT))
check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check)

TOP = Path("/opt/tc")


def problems(dump, own=()):
    return list(check.problems(dump, TOP / "bin" / "x", TOP, "2.17", own))


class CheckBinariesTest(unittest.TestCase):
    def test_good(self):
        self.assertEqual(problems("""
 0x01 (NEEDED)  Shared library: [libm.so.6]
 0x01 (NEEDED)  Shared library: [libc.so.6]
 0x01 (NEEDED)  Shared library: [ld-linux-x86-64.so.2]
 0x1d (RUNPATH) Library runpath: [$ORIGIN/../lib:/opt/tc/lib]
Version definition section '.gnu.version_d' contains 1 entry:
  0x0134: Rev: 1  Flags: none  Index: 10  Cnt: 1  Name: GLIBC_2.34
Version needs section '.gnu.version_r' contains 1 entry:
  0x0020:   Name: GLIBC_2.2.5  Flags: none  Version: 3
  0x0030:   Name: GLIBC_2.17  Flags: none  Version: 2
"""), [])

    def test_library_of_the_host(self):
        dump = " 0x01 (NEEDED)  Shared library: [libz.so.1]\n"
        self.assertEqual(problems(dump), ["needs libz.so.1"])
        self.assertEqual(problems(dump, {"libz.so.1"}), [])

    def test_run_path(self):
        for path in ["/env/lib", "$ORIGIN/../../lib", "/opt/tc2/lib"]:
            dump = " 0x0f (RPATH)  Library rpath: [%s]\n" % path
            self.assertEqual(problems(dump),
                             ["run path outside the directory: " + path])

    def test_new_glibc(self):
        dump = ("Version needs section '.gnu.version_r' contains 1 entry:\n"
                "  0x0020:   Name: GLIBC_2.4  Flags: none  Version: 3\n"
                "  0x0030:   Name: GLIBC_2.34  Flags: none  Version: 2\n")
        self.assertEqual(problems(dump), ["needs glibc 2.34"])

    def test_machine(self):
        def machine(kind, order="<", data=1):
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp, "x")
                path.write_bytes(b"\x7fELF\x02" + bytes([data]) + bytes(10)
                                 + struct.pack(order + "HH", kind, 62))
                return check.elf_machine(path)
        self.assertEqual(machine(2), 62)
        self.assertEqual(machine(3, ">", 2), 62)
        # An object file is not a program.
        self.assertIsNone(machine(1))


if __name__ == "__main__":
    unittest.main()
