import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


WRAPPER = Path(__file__).resolve().parents[2] / "scripts" / "wrapper"


class SimWrapperTest(unittest.TestCase):
    def test_every_name_uses_its_simulator(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("qemu-riscv64", "spike"):
                (root / name).write_text("#!/bin/sh\n")
                (root / name).chmod(0o755)
            # An ELF header without sections is enough.
            header = b"\x7fELF\x02\x01\x01".ljust(18, b"\0") + b"\xf3"
            (root / "a.out").write_bytes(header.ljust(64, b"\0"))
            for sim, program in (("qemu", "qemu-riscv64"), ("spike", "spike")):
                names = ["riscv%s-unknown-%s-run" % (xlen, os_name)
                         for xlen in (32, 64)
                         for os_name in ("elf", "linux-gnu")]
                for name in names:
                    with self.subTest(sim=sim, name=name):
                        env = dict(os.environ, PATH=str(root))
                        output = subprocess.check_output(
                            [sys.executable, str(WRAPPER / sim / name),
                             "--print-cmd", "--arch=rv64i",
                             str(root / "a.out")],
                            env=env, stderr=subprocess.DEVNULL,
                            universal_newlines=True)
                        self.assertTrue(
                            output.startswith(str(root / program) + " "))


if __name__ == "__main__":
    unittest.main()
