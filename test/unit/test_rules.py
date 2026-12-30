"""Check the rules of configure-tui against what configure really does."""

import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from configure_tui.config_file import read_file  # noqa: E402
from configure_tui.options import CPUS, to_args  # noqa: E402
from configure_tui.rules import (RULES, blocked,  # noqa: E402
                                 problems, switch_extension, switch_vlen,
                                 usable, with_defaults)

# Makes programs for this machine, but says that it is a RISC-V one.
RISCV_GCC = """#!/bin/sh
case "$*" in
  -dumpmachine) echo riscv64-linux-gnu ;;
  *) exec %s "$@" ;;
esac
""" % shutil.which("gcc")

# Installs what scripts/host-toolchain/setup.sh looks for.
PIXI = """#!/bin/sh
cd "$(dirname "$5")"
mkdir -p .pixi/envs/tools/bin .pixi/envs/compiler/bin \\
  .pixi/envs/compiler/lib/gcc/x/1
touch .pixi/envs/compiler/lib/gcc/x/1/builtin.specs
ln -sf %s .pixi/envs/compiler/bin/x-conda-linux-gnu-gcc
ln -sf %s .pixi/envs/compiler/bin/x-conda-linux-gnu-g++
touch .pixi/envs/tools/bin/pkg-config.bin
""" % (shutil.which("gcc"), shutil.which("g++"))

# Settings for each rule, in the same order, and the error of configure.
MULTILIB = {"enable_multilib": "yes"}
GENERATOR = {"multilib_generator": "rv32i-ilp32--"}
LLVM = {"enable_llvm": "yes"}
PIXI_ON = {"host_toolchain": "pixi"}
NOT_NATIVE = "--enable-native does not work with "
NOT_PIXI = "--with-host-toolchain does not work with "
RULE_CASES = [
    [(dict(native, target="native"), NOT_NATIVE) for native in (
        {"prebuilt_toolchain": "/"}, {"host": "x"}, MULTILIB, GENERATOR,
        LLVM)],
    [({"enable_bootstrap": "yes"}, "needs --enable-native")],
    [(dict(change, target=target), "multilib is not supported for the")
     for target in ("musl", "uclibc", "picolibc")
     for change in (MULTILIB, GENERATOR)],
    [(dict(LLVM, target=target), "LLVM is not supported for the")
     for target in ("uclibc", "picolibc")],
    # configure takes this, but does not build libsanitizer.
    [(dict(target, enable_libsanitizer="yes"), "") for target in (
        {}, {"target": "newlib"}, {"target": "picolibc"},
        {"target": "musl"}, {"target": "uclibc"})],
    [({"components": "gcc"}, "--with-components needs")],
    [({"prebuilt_qemu": "TMP", "components": "gcc,qemu",
       "prebuilt_toolchain": "TMP"}, "does not work with qemu in")],
    [({"prebuilt_qemu": "TMP", "enable_qemu_system": "yes"},
      "does not work with --with-prebuilt-qemu")],
    [(dict(PIXI_ON, **change), NOT_PIXI) for change in (
        {"host": "x"}, {"enable_host_gcc": "yes"},
        {"enable_host_static_libs": "yes"})],
    [(dict(PIXI_ON, host_libs="system"), "needs --with-host-libs=static")],
    [(dict(change, host_libs="static"), "--with-host-libs=static needs")
     for change in ({"host": "x"}, {"enable_host_gcc": "yes"},
                    {"enable_host_static_libs": "yes"})],
    [(dict(change, host_libs_dir="TMP/libs"), "needs --with-host-libs=static")
     for change in ({"host_libs": "system"}, {"enable_host_gcc": "yes"})],
]

# Settings, the option with the problem, and the error of configure.
ERROR_CASES = [
    ({"arch": "rva23u64_zacas", "abi": "ilp32"}, "abi",
     "does not work with the profile rva23u64"),
    ({"arch": "rvi20u32", "abi": "lp64"}, "abi",
     "does not work with the profile rvi20u32"),
    ({"arch": "rva20u32"}, "arch", "unknown arch"),
    ({"arch": "x"}, "arch", "unknown arch"),
    ({"prebuilt_toolchain": "/none", "components": "gcc"},
     "prebuilt_toolchain", "not a directory: /none"),
    ({"prebuilt_toolchain": "TMP", "components": "gcc", "prefix": "TMP/i"},
     "prefix", "--prefix must be outside"),
    ({"prebuilt_toolchain": "TMP"}, "components", "needs --with-components"),
    ({"prebuilt_toolchain": "TMP", "components": "gcc,x"}, "components",
     "unknown component: x"),
    ({"prebuilt_toolchain": "TMP", "components": "llvm", "target": "uclibc"},
     "components", "LLVM is not supported for the uclibc"),
    ({"target": "native", "components": "gcc,libc"}, "components",
     "cannot build this component: libc"),
    ({"prebuilt_qemu": "/none"}, "prebuilt_qemu", "no bin/qemu-riscv64"),
    ({"prebuilt_dejagnu": "/none"}, "prebuilt_dejagnu", "no bin/runtest"),
]


def errors(settings, machine="riscv64"):
    return [name for error, name, _ in problems(settings, machine) if error]


class RulesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()
        for name, text in [("native/gcc", RISCV_GCC), ("tools/pixi", PIXI),
                           ("bin/qemu-riscv64", ""),
                           ("bin/riscv64-unknown-elf-gcc", "#!/bin/sh\n"),
                           ("bin/riscv64-unknown-linux-uclibc-gcc",
                            "#!/bin/sh\n")]:
            path = self.dir / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(text)
            path.chmod(0o755)
        path = "%s:%s" % (self.dir / "tools", os.environ["PATH"])
        patch = mock.patch.dict(os.environ, PATH=path)
        patch.start()
        self.addCleanup(patch.stop)

    def fill(self, settings):
        return {name: value.replace("TMP", str(self.dir))
                for name, value in settings.items()}

    def configure(self, settings):
        """Return the error of configure, or nothing."""
        env = dict(os.environ)
        if settings.get("target") == "native":
            env["CC"] = str(self.dir / "native/gcc")
        with tempfile.TemporaryDirectory(dir=str(self.dir)) as build:
            run = subprocess.run(
                [str(ROOT / "configure")] + to_args(settings), cwd=build,
                env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                universal_newlines=True, timeout=100)
        found = re.search("configure: error: .*", run.stdout)
        if run.returncode:
            return found.group() if found else run.stdout
        return ""

    def configure_all(self, all_settings):
        with ThreadPoolExecutor(8) as pool:
            return list(pool.map(self.configure, all_settings))

    @unittest.skipUnless(platform.system() == "Linux", "needs Linux")
    def test_rules(self):
        """configure rejects what the rules do, and takes what is left."""
        self.assertEqual(len(RULE_CASES), len(RULES))
        cases = []
        for (names, _, reason), examples in zip(RULES, RULE_CASES):
            seen = set()
            for settings, message in examples:
                settings = self.fill(settings)
                found = [name for name in settings
                         if blocked(settings).get(name) == reason]
                with self.subTest(settings):
                    self.assertEqual(len(found), 1)
                    self.assertIn(found[0], names)
                seen.update(found)
                cases.append((settings, message))
            self.assertEqual(seen, set(names))
        rejected = self.configure_all(settings for settings, _ in cases)
        for (settings, message), error in zip(cases, rejected):
            with self.subTest(settings):
                self.assertIn(message, error)
        left = [usable(settings) for settings, _ in cases]
        # This one has no GCC in the toolchain to start from.
        left = [settings for settings in left if not errors(settings)]
        for settings, error in zip(left, self.configure_all(left)):
            with self.subTest(settings):
                self.assertEqual(error, "")

    def test_errors(self):
        all_settings = [self.fill(settings) for settings, _, _ in ERROR_CASES]
        for (_, name, message), settings, error in zip(
                ERROR_CASES, all_settings, self.configure_all(all_settings)):
            with self.subTest(settings):
                self.assertEqual(errors(settings), [name])
                self.assertIn(message, error)

    def test_native_needs_riscv(self):
        self.assertEqual(errors({"target": "native"}, "x86_64"), ["target"])
        self.assertEqual(errors({"target": "native"}), [])

    def test_no_pixi(self):
        with mock.patch("shutil.which", return_value=None):
            self.assertEqual(errors(PIXI_ON), ["host_toolchain"])
            self.assertEqual(errors({}), [])

    def test_defaults(self):
        for system, machine, value in [
                ("Linux", "x86_64", "pixi"), ("Linux", "aarch64", "pixi"),
                ("Linux", "riscv64", None), ("Darwin", "x86_64", None)]:
            with self.subTest((system, machine)), \
                    mock.patch("platform.system", return_value=system), \
                    mock.patch("platform.machine", return_value=machine):
                self.assertEqual(with_defaults({}).get("host_toolchain"),
                                 value)
                own = {"host_toolchain": "no", "system_zlib": "yes"}
                self.assertEqual(with_defaults(own), own)
                self.assertEqual(with_defaults({})["system_zlib"], "no")

    def test_warnings(self):
        writable = {"prefix": str(self.dir / "a/b")}
        self.assertEqual(problems(writable), [])
        for settings, name in [
                ({"prefix": "/proc/x"}, "prefix"),
                ({"arch": "rv64gc_zba1p0_zfoo"}, "arch"),
                ({"arch": "rv64gc_zvl128b"}, "arch"),
                ({"arch": "rva23u64_zvl8192b"}, "arch"),
                ({"arch": "rv64gc_zcmp"}, "arch"),
                ({"arch": "rv32gc_zfinx"}, "arch"),
                ({"arch": "rv64gc_zilsd"}, "arch"),
                ({"arch": "rv32gc_supm"}, "arch"),
                ({"cpu": "sifive-e21", "abi": "lp64"}, "abi"),
                ({"arch": "rv32gc", "abi": "lp64"}, "abi"),
                ({"target": "linux", "arch": "rv32gc",
                  "enable_libsanitizer": "yes"}, "enable_libsanitizer"),
                ({"enable_libsanitizer": "yes"}, "enable_libsanitizer"),
                ({"target": "linux", "multilib_generator": "a-b--"},
                 "multilib_generator"),
                ({"src.gcc": "/none"}, "src.gcc"),
                ({"target": "musl", "enable_multilib": "yes"},
                 "enable_multilib")]:
            with self.subTest(settings):
                found = problems(dict(writable, **settings))
                self.assertEqual([f[:2] for f in found], [(False, name)])
        self.assertEqual(problems(dict(writable, target="musl",
                                       enable_multilib="no")), [])

    def test_switch_extension(self):
        for arch, name, on, result in [
                ("rv64gc", "zba", True, "rv64gc_zba"),
                ("rv64gc_zba_zvfh_xfoo", "zbb", True,
                 "rv64gc_zba_zbb_zvfh_xfoo"),
                ("rv64gc_zba", "zicond", True, "rv64gc_zicond_zba"),
                ("rv64gc_zba_zbb", "zba", False, "rv64gc_zbb"),
                ("rv64gc_zba1p0", "zba", False, "rv64gc")]:
            with self.subTest(arch=arch, name=name):
                self.assertEqual(switch_extension(arch, name, on), result)

    def test_switch_vlen(self):
        for arch, vlen, result in [
                ("rv64gcv_zba", "zvl256b", "rv64gcv_zba_zvl256b"),
                ("rv64gcv_zvl64b_zvl256b_zvbb", "zvl128b",
                 "rv64gcv_zvbb_zvl128b"),
                ("rv64gcv_zvl256b1p0", "", "rv64gcv")]:
            with self.subTest(arch=arch, vlen=vlen):
                self.assertEqual(switch_vlen(arch, vlen), result)

    def test_cpus(self):
        """Nothing to complain about in the arch of each CPU."""
        writable = {"prefix": str(self.dir / "a")}
        for cpu, arch in CPUS.items():
            with self.subTest(cpu):
                self.assertEqual(problems(dict(writable, arch=arch)), [
                    found for found in problems(dict(writable, arch=arch))
                    if "Not in the list" in found[2] and "_x" in arch])

    def test_configs(self):
        """The files in configs/ have no conflicts."""
        files = sorted((ROOT / "configs").glob("*.json5"))
        self.assertTrue(files)
        for path in files:
            with self.subTest(path.name):
                self.assertRegex(path.read_text(), r"\A// .+\n// .+\n\{\n")
                settings = read_file(str(path))
                self.assertEqual(blocked(settings).keys() & settings.keys(),
                                 set())
                # The user must change this directory.
                if "prebuilt_toolchain" in settings:
                    continue
                self.assertEqual(errors(settings), [])
                self.assertEqual(self.configure(settings), "")


if __name__ == "__main__":
    unittest.main()
