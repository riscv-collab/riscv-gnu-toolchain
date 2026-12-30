"""Tests of riscv-exec.  They need no RISC-V tools: the simulators are fake."""

import contextlib
import os
import pty
import signal
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

TOP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOP))

from riscv_exec import isa  # noqa: E402
from riscv_exec.elf import read_elf  # noqa: E402
from riscv_exec.errors import Error  # noqa: E402
from riscv_exec.extensions import scan_source  # noqa: E402

PRINT_ARGS = "printf '%s\\n' \"$@\""


def attributes(arch, order="<"):
    """Return .riscv.attributes with a stack align, ARCH and unaligned tag."""
    body = b"\x04\x10" + b"\x05" + arch.encode() + b"\0" + b"\x06\x01"
    body = b"\x01" + struct.pack(order + "I", len(body) + 5) + body
    body = b"riscv\0" + body
    return b"A" + struct.pack(order + "I", len(body) + 4) + body


def elf(arch, xlen=64, order="<", segment=False, machine=243):
    """Return an ELF file that has only headers and attributes."""
    data = attributes(arch, order) if arch else b""
    start = 64
    table = start + len(data)
    kind = 0x70000003 if arch else 0
    ident = b"\x7fELF" + bytes([xlen // 32, 2 if order == ">" else 1, 1])
    ident = ident.ljust(16, b"\0")
    offsets = (table, 0) if segment else (0, table)
    counts = (1, 0) if segment else (0, 1)
    word = "Q" if xlen == 64 else "I"
    entsize = (56, 64) if xlen == 64 else (32, 40)
    header = ident + struct.pack(
        order + "HHI" + word * 3 + "I6H", 2, machine, 1, 0, *offsets, 0,
        start, entsize[0], counts[0], entsize[1], counts[1], 0)
    size = len(data)
    if segment and xlen == 64:
        entry = struct.pack(order + "IIQQQQQQ", kind, 4, start, 0, 0, size,
                            0, 1)
    elif segment:
        entry = struct.pack(order + "8I", kind, start, 0, 0, size, 0, 4, 1)
    else:
        entry = struct.pack(order + "II" + word * 4 + "II" + word * 2,
                            0, kind, 0, 0, start, size, 0, 0, 1, 0)
    return header.ljust(start, b"\0") + data + entry


class IsaTest(unittest.TestCase):
    def check(self, arch, names, vlen=0, elen=0):
        parsed = isa.parse(arch)
        self.assertEqual(parsed.extensions, names.split())
        self.assertEqual((parsed.vlen, parsed.elen), (vlen, elen))
        return parsed

    def test_attribute(self):
        self.check("rv64i2p1_m2p0_a2p1_f2p2_d2p2_c2p0_zicsr2p0_zifencei2p0",
                   "m a f d c zicsr zifencei")

    def test_short_forms(self):
        self.check("rv64gc", "m a f d zicsr zifencei c")
        self.check("RV32IMACZba_zbb", "m a c zba zbb")
        self.check("rv64imafdc", "m a f d c zicsr")
        self.assertEqual(self.check("rv32emc", "m c").base, "e")

    def test_old_base_has_zicsr(self):
        self.check("rv32i2p0_m2p0", "zicsr zifencei m")

    def test_digits_in_names(self):
        self.check("rv64i2p1_za64rs1p0_zic64b1p0_zvknha1p0_xsfvcp1p0",
                   "za64rs zic64b zvknha xsfvcp")

    def test_vector(self):
        self.check("rv64iv", "v", 128, 64)
        self.check("rv64iv_zvl256b1p0", "v zvl256b", 256, 64)
        self.check("rv32i_zve32x1p0_zvl32b1p0", "zve32x zvl32b", 32, 32)
        self.check("rv32i_zve32x_zvl128b", "zve32x zvl128b", 128, 32)

    def test_q(self):
        self.check("rv64i2p1_f2p2_d2p2_q2p2", "f d q zicsr")

    def test_profile(self):
        self.assertIn("v", isa.parse("rva23u64").extensions)
        self.assertIn("zvkng", isa.parse("rva23u64_zvkng").extensions)
        for profile in isa.PROFILES:
            isa.parse(profile)

    def test_bad(self):
        for arch in ("", "x86", "rv64", "rv64m", "rv64i-", "rv64i_zba-1",
                     "rva99u64"):
            with self.subTest(arch), self.assertRaises(Error):
                isa.parse(arch)

    def test_split(self):
        parsed = isa.parse("rv64ima_zicclsm_svinval_h_zvl128b_zfoo")
        self.assertEqual(parsed.split({"m"}), (["m"], ["a", "zfoo"]))


class RunTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.env = {
            "PATH": "%s:%s" % (self.bin, os.environ["PATH"]),
            "HOME": str(self.root), "SHELL": "/bin/sh", "LC_ALL": "C"}

    def program(self, arch="rv64i2p1_m2p0", name="a.out", **kwargs):
        path = self.root / name
        path.write_bytes(elf(arch, **kwargs))
        path.chmod(0o755)
        return str(path)

    def fake(self, name, script=PRINT_ARGS):
        path = self.bin / name
        path.write_text("#!/bin/sh\n" + script + "\n")
        path.chmod(0o755)

    def run_exec(self, *args, script="riscv-exec", **env):
        return subprocess.run(
            [sys.executable, str(TOP / script), *args], cwd=str(self.root),
            env=dict(self.env, **env), stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
            universal_newlines=True, timeout=60)

    def cpu(self, arch, *options, xlen=64):
        """Return the -cpu value for ARCH."""
        self.fake("qemu-riscv%d" % xlen)
        result = self.run_exec(*options, self.program(arch, xlen=xlen))
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        return lines[lines.index("-cpu") + 1]

    def test_elf_layouts(self):
        for xlen in (32, 64):
            for order in "<>":
                for segment in (False, True):
                    with self.subTest(xlen=xlen, order=order, segment=segment):
                        info = read_elf(self.program(
                            "rv%di2p1" % xlen, xlen=xlen, order=order,
                            segment=segment))
                        self.assertEqual(
                            (info.xlen, info.big_endian, info.arch),
                            (xlen, order == ">", "rv%di2p1" % xlen))

    def test_broken_elf(self):
        data = elf("rv64i2p1")
        path = self.root / "broken"
        for size in range(len(data)):
            path.write_bytes(data[:size])
            with contextlib.suppress(Error):
                read_elf(str(path))

    def test_qemu_command(self):
        self.fake("qemu-riscv64")
        program = self.program(name="with space")
        result = self.run_exec("-Wq,-d,in_asm", "--strace", "--gdb=1234",
                               program, "a b", "--", "-x",
                               RISC_V_SYSROOT="/sys root")
        self.assertEqual(result.stdout.splitlines(), [
            "-r", "5.10", "-cpu", "rv64i,m=true", "-L", "/sys root",
            "-g", "1234", "-strace", "-d,in_asm", program, "a b", "--", "-x"])
        self.assertEqual(result.stderr, "")

    def test_qemu_cpu(self):
        self.assertEqual(self.cpu("rv32e1p9_c2p0", xlen=32), "rv32e,c=true")
        self.assertEqual(
            self.cpu("rv64i2p1_v1p0_zvl256b1p0"),
            "rv64i,vlen=256,rvv_ta_all_1s=true,rvv_ma_all_1s=true,v=true")
        self.assertEqual(
            self.cpu("rv32i2p1_zve32x1p0", xlen=32),
            "rv32i,vlen=32,elen=32,rvv_ta_all_1s=true,rvv_ma_all_1s=true,"
            "zve32x=true")
        self.assertIn("vlen=512,",
                      self.cpu("rv64i_v", "--arch=rv64iv_zvl512b"))
        self.assertEqual(self.cpu("rv64i", "--arch=rv64im"), "rv64i,m=true")
        self.assertEqual(self.cpu("rv64i", "--fallback-arch=rv64im"), "rv64i")
        self.assertEqual(self.cpu("rv64i", "--cpu=max"), "max")

    def test_no_attribute(self):
        self.fake("qemu-riscv64")
        program = self.program(None)
        result = self.run_exec(program)
        self.assertEqual(result.returncode, 126)
        self.assertEqual(result.stdout, "")
        self.assertIn("no arch attribute, use --arch", result.stderr)
        for option, cpu in (("--arch=rv64im", "rv64i,m=true"),
                            ("--fallback-arch=rv64im", "rv64i,m=true"),
                            ("--cpu=max", "max")):
            result = self.run_exec(option, program)
            self.assertIn("-cpu\n%s\n" % cpu, result.stdout)
            self.assertEqual(result.stderr, "")

    def test_missing_extension(self):
        self.fake("qemu-riscv64")
        program = self.program("rv64i2p1_xfoo1p0_zfoo1p0_zicclsm1p0")
        result = self.run_exec(program)
        self.assertEqual(result.returncode, 0)
        self.assertIn("QEMU does not support xfoo, zfoo\n", result.stderr)
        self.assertEqual(self.run_exec("--strict", program).returncode, 126)

    def test_installed_extension_list(self):
        directory = self.root / "share" / "riscv-exec"
        directory.mkdir(parents=True)
        (directory / "qemu-extensions.txt").write_text("# comment\nzfoo\n")
        self.assertEqual(self.cpu("rv64i2p1_m2p0_zfoo1p0"), "rv64i,zfoo=true")

    def test_simulator_dir(self):
        self.fake("qemu-riscv64", "echo from PATH")
        other = self.root / "other tools" / "bin"
        other.mkdir(parents=True)
        program = self.program("rv64i2p1_zfoo1p0")
        option = "--simulator-dir=%s" % other
        # There is no fallback to PATH.
        result = self.run_exec(option, program)
        self.assertEqual(result.returncode, 127)
        self.assertIn("qemu-riscv64: not found in %s\n" % other,
                      result.stderr)

        for name in ("qemu-riscv64", "spike"):
            (other / name).write_text("#!/bin/sh\necho $0 $*\n")
            (other / name).chmod(0o755)
        lists = other.parent / "share" / "riscv-exec"
        lists.mkdir(parents=True)
        (lists / "qemu-extensions.txt").write_text("zfoo\n")
        for args, env in (((option,), {}),
                          ((), {"RISCV_EXEC_SIMULATOR_DIR": str(other)}),
                          ((option,), {"RISCV_EXEC_SIMULATOR_DIR": "/no"})):
            with self.subTest(args=args, env=env):
                result = self.run_exec(*args, program, **env)
                self.assertTrue(result.stdout.startswith(str(other)))
                self.assertIn("rv64i,zfoo=true", result.stdout)
        result = self.run_exec(option, "--backend=spike", program)
        self.assertTrue(result.stdout.startswith(str(other / "spike")))
        result = self.run_exec(program, RISCV_EXEC_SIMULATOR_DIR="")
        self.assertEqual(result.stdout, "from PATH\n")

    def test_errors(self):
        text = self.root / "text"
        text.write_text("hello")
        good = self.program()
        for args, code, message in (
                ((good,), 127, "qemu-riscv64: not found in PATH"),
                (("missing",), 127, "missing: no such file"),
                ((str(text),), 126, "not an ELF file"),
                ((str(self.root),), 126, "Is a directory"),
                ((self.program(None, name="x86", machine=62),), 126,
                 "not a RISC-V program"),
                (("--arch=rv32i", good), 126, "does not match"),
                ((self.program(name="be", order=">"),), 126, "big-endian"),
                (("--foo", good), 125, "--foo"),
                (("--env=FOO", good), 125, "VAR=VALUE"),
                (("--timeout=-1", good), 125, "'-1' is not a time"),
                (("--timeout=x", good), 125, "'x' is not a time"),
                (("-Wl,foo", good), 125, "only -Wq,ARG"),
                (("--backend=spike", "--strace", good), 125, "--strace"),
                ((), 125, "no program to run")):
            with self.subTest(args):
                result = self.run_exec(*args, PATH=str(self.bin))
                self.assertEqual(result.returncode, code)
                self.assertRegex(result.stderr, r"^riscv-exec: [^\n]*\n$")
                self.assertIn(message, result.stderr)

    def test_print_cmd(self):
        self.fake("qemu-riscv64", "exit 1")
        result = self.run_exec("--print-cmd", self.program(), "a b")
        self.assertEqual(result.returncode, 0)
        self.assertRegex(result.stdout, r"^/.*/qemu-riscv64 .* 'a b'\n$")

    def test_options_from_environment(self):
        self.fake("qemu-riscv64")
        result = self.run_exec("--cpu=two", self.program(),
                               RISCV_EXEC_ARGS="--cpu=one -Wq,-x")
        self.assertIn("-cpu\ntwo\n", result.stdout)
        self.assertIn("-x\n", result.stdout)

    def test_exit_status(self):
        self.fake("qemu-riscv64", "exit 7")
        program = self.program()
        self.assertEqual(self.run_exec(program).returncode, 7)
        self.assertEqual(self.run_exec("--timeout=50", program).returncode, 7)
        self.fake("qemu-riscv64", "kill -SEGV $$")
        for options in ((), ("--timeout=50",)):
            self.assertEqual(self.run_exec(*options, program).returncode,
                             -signal.SIGSEGV)

    def test_timeout_kills_children(self):
        self.fake("qemu-riscv64", "sleep 50 & echo $!; wait")
        result = self.run_exec("--timeout=0.5", self.program())
        self.assertEqual(result.returncode, 124)
        self.assertIn("timeout after 0.5 seconds", result.stderr)
        # The pipe is closed, so the child is gone too.
        self.assertTrue(result.stdout.strip().isdigit())

    def test_timeout_passes_signals_on(self):
        # The sleep lets riscv-exec see that the program has started.
        self.fake("qemu-riscv64",
                  "trap 'n=$((n+1))' INT TERM; sleep 0.3; echo ready; "
                  "while [ -z \"$n\" ]; do sleep 0.1; done; "
                  "sleep 0.3; exit $((40 + n))")
        command = [str(TOP / "riscv-exec"), "--timeout=20", self.program()]
        for number in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(number), subprocess.Popen(
                    command, stdin=subprocess.DEVNULL, env=self.env,
                    stdout=subprocess.PIPE) as process:
                process.stdout.readline()
                process.send_signal(number)
                self.assertEqual(process.wait(), 41)

        for name in ("Ctrl+C", "kill"):
            with self.subTest(name):
                pid, terminal = pty.fork()
                if pid == 0:
                    os.execve(command[0], command, self.env)
                output = b""
                while b"ready" not in output:
                    output += os.read(terminal, 1024)
                if name == "kill":
                    os.kill(pid, signal.SIGINT)
                else:
                    os.write(terminal, b"\x03")
                status = os.waitpid(pid, 0)[1]
                os.close(terminal)
                self.assertEqual(status, 41 << 8)

    def test_timeout_stops_the_program(self):
        self.fake("qemu-riscv64", "sleep 0.3; echo $$; exec sleep 50")
        command = [str(TOP / "riscv-exec"), "--timeout=20", self.program()]

        def stopped(pid):
            for _ in range(20):
                if subprocess.check_output(["ps", "-o", "stat=", "-p",
                                            str(int(pid))])[:1] == b"T":
                    return True
                time.sleep(0.05)
            return False

        with subprocess.Popen(command, stdin=subprocess.DEVNULL, env=self.env,
                              stdout=subprocess.PIPE) as process:
            pid = process.stdout.readline()
            process.send_signal(signal.SIGTSTP)
            status = os.waitpid(process.pid, os.WUNTRACED)[1]
            both = os.WIFSTOPPED(status) and stopped(pid)
            process.send_signal(signal.SIGCONT)
            process.send_signal(signal.SIGTERM)
        self.assertTrue(both)
        self.assertEqual(process.returncode, -signal.SIGTERM)

    def test_timeout_keeps_the_signal(self):
        for number in (signal.SIGKILL, signal.SIGSEGV):
            self.fake("qemu-riscv64", "kill -%d $$" % number)
            result = self.run_exec("--timeout=20", self.program())
            self.assertEqual((result.returncode, result.stderr),
                             (-number, ""))

    def test_signals_and_locale_are_clean(self):
        self.fake("qemu-riscv64",
                  'grep SigIgn /proc/self/status; echo "[$LC_CTYPE]"')
        command = [sys.executable, str(TOP / "riscv-exec"), self.program()]
        result = subprocess.run(
            command, env={"PATH": self.env["PATH"], "HOME": "/"},
            stdout=subprocess.PIPE, universal_newlines=True,
            preexec_fn=lambda: signal.signal(signal.SIGPIPE, signal.SIG_DFL))
        ignored, locale = result.stdout.splitlines()
        ignored = int(ignored.split()[1], 16)
        for number in (signal.SIGPIPE, signal.SIGXFSZ):
            self.assertFalse(ignored >> (number - 1) & 1, number)
        self.assertEqual(locale, "[]")

    def test_terminal_stays_open(self):
        # A newlib program closes these before it exits.
        self.fake("qemu-riscv64", "exec <&- >&- 2>&-; sleep 0.3; exit 7")
        command = [str(TOP / "riscv-exec"), self.program()]
        pid, terminal = pty.fork()
        if pid == 0:
            os.execve(command[0], command, self.env)
        with contextlib.suppress(OSError):
            while os.read(terminal, 1024):
                pass
        os.close(terminal)
        self.assertEqual(os.waitpid(pid, 0)[1], 7 << 8)

    def test_program_environment(self):
        self.fake("qemu-riscv64", PRINT_ARGS + '; echo "A=$A"')
        result = self.run_exec("--env=LD_LIBRARY_PATH=/lib", "--env=A=1,2",
                               self.program())
        self.assertIn("-E\nLD_LIBRARY_PATH=/lib\n", result.stdout)
        self.assertIn("A=1,2\n", result.stdout)

    def test_glibc_wrapper(self):
        self.fake("qemu-riscv64", PRINT_ARGS + '; echo "A=$A"')
        program = self.program()
        result = self.run_exec(
            "--glibc-wrapper", "env", "-i", "-u", "B", "A=x",
            "LD_PRELOAD=p.so", program, "C=1", B="b", RISC_V_SYSROOT="/sys")
        lines = result.stdout.splitlines()
        self.assertEqual(lines[lines.index("-L") + 1], "/")
        self.assertEqual(
            set(lines[lines.index("-U") + 1].split(",")) & {"PATH", "B", "A"},
            {"PATH", "B"})
        self.assertIn("-E\nLD_PRELOAD=p.so\n%s\nC=1\nA=x\n" % program,
                      result.stdout)

    def test_glibc_wrapper_runs_host_tools(self):
        result = self.run_exec("--glibc-wrapper", "env", "A=x", "sh", "-c",
                               "echo $A")
        self.assertEqual(result.stdout, "x\n")
        self.assertEqual(
            self.run_exec("--glibc-wrapper", "no-such-tool").returncode, 127)

    def test_spike(self):
        self.fake("spike")
        program = self.program("rv64i2p1_m2p0_c2p0_v1p0_zicsr2p0_zve64d1p0"
                               "_zvl256b1p0_xfoo1p0")
        result = self.run_exec("--backend=spike", program, "x",
                               PK_PATH="/pk")
        self.assertEqual(result.stdout.splitlines(), [
            "--isa=rv64imcv_zicsr_zve64d_zicclsm_zvl256b", "/pk/pk64",
            program, "x"])
        self.assertIn("spike does not support xfoo", result.stderr)

    def test_zicclsm(self):
        self.fake("spike")
        for arch, option, expected in (
                ("rv64i", (), "rv64i_zicclsm"),
                ("rv64i", ("--no-zicclsm",), "rv64i"),
                ("rv64i_zicclsm", (), "rv64i_zicclsm"),
                ("rv64i_zicclsm", ("--no-zicclsm",), "rv64i_zicclsm")):
            with self.subTest(arch=arch, option=option):
                result = self.run_exec("--backend=spike", *option,
                                       self.program(arch))
                self.assertIn("--isa=%s\n" % expected, result.stdout)

    def test_native(self):
        # The fake program cannot run, so look at the command only.
        self.program()
        result = self.run_exec("--backend=native", "--print-cmd", "a.out",
                               "x")
        self.assertEqual(result.stdout, "./a.out x\n")

    def test_no_slow_imports(self):
        self.fake("qemu-riscv64")
        code = ("import sys; sys.path.insert(0, %r); import os\n"
                "from riscv_exec.cli import main\n"
                "os.execv = lambda *a: print(*sorted(sys.modules))\n"
                "main([%r])" % (str(TOP), self.program()))
        result = subprocess.run([sys.executable, "-c", code], env=self.env,
                                stdout=subprocess.PIPE,
                                universal_newlines=True)
        modules = set(result.stdout.split())
        self.assertIn("riscv_exec.backends.qemu", modules)
        self.assertFalse(modules & {"argparse", "subprocess", "shlex"})


class ScanSourceTest(unittest.TestCase):
    def scan(self, simulator, name, text):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, name)
            path.parent.mkdir(parents=True)
            path.write_text(text)
            return scan_source(simulator, directory)

    def test_qemu(self):
        names = ["zba", "zbb", "zbc", "zbs", "zca", "zcb", "zcd", "zce"]
        text = "".join('MULTI_EXT_CFG_BOOL("%s", ext_%s, false),\n' % (n, n)
                       for n in names + ["sstc", "x-svukte"])
        text += "".join('    MISA_EXT_INFO(RV%s, "%s", "text"),\n'
                        % (n.upper(), n) for n in "imaghsu")
        self.assertEqual(self.scan("qemu", "target/riscv/cpu.c", text),
                         sorted(names + ["m", "a"]))

    def test_spike(self):
        names = ["zba", "zbb", "zbc", "zbs", "zca", "zcb", "zcd", "zce"]
        text = "".join('} else if (ext_str == "%s") {\n' % n
                       for n in names + ["svinval"])
        text += 'const char* all_subsets = "mavh";\n'
        self.assertEqual(self.scan("spike", "disasm/isa_parser.cc", text),
                         sorted(names + ["m", "a", "v"]))

    def test_nothing_found(self):
        with self.assertRaises(Error):
            self.scan("qemu", "target/riscv/cpu.c", "")


if __name__ == "__main__":
    unittest.main()
