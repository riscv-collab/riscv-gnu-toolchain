RISC-V GNU Compiler Toolchain
=============================

This is the RISC-V C and C++ cross-compiler. It can build a bare-metal
ELF toolchain (using Newlib or Picolibc) or a Linux-ELF toolchain
(using glibc, musl, or uClibc).

###  Getting the sources

This repository uses submodules, but submodules will fetch automatically on demand,
so `--recursive` or `git submodule update --init --recursive` is not needed.

    $ git clone https://github.com/riscv/riscv-gnu-toolchain

**Warning: git clone takes around 6.65 GB of disk and download size**

### Prerequisites

Several standard packages are needed to build the toolchain.

On Ubuntu, executing the following command should suffice:

    $ sudo apt-get install curl python3 python3-pip python3-tomli libmpc-dev libmpfr-dev libgmp-dev gawk build-essential bison flex texinfo gperf libtool patchutils bc zlib1g-dev libexpat-dev meson ninja-build git cmake libglib2.0-dev expect device-tree-compiler libslirp-dev libzstd-dev libncurses-dev

On Fedora/CentOS/RHEL OS, executing the following command should suffice:

    $ sudo yum install python3 libmpc-devel mpfr-devel gmp-devel gawk  bison flex texinfo patchutils gcc gcc-c++ zlib-devel expat-devel libslirp-devel ncurses-devel meson ninja-build cmake dtc

On Arch Linux, executing the following command should suffice:

    $ sudo pacman -Syu curl python3 libmpc mpfr gmp base-devel texinfo gperf patchutils bc zlib expat libslirp ncurses meson ninja cmake

Also available for Arch users on the AUR: [https://aur.archlinux.org/packages/riscv-gnu-toolchain-bin](https://aur.archlinux.org/packages/riscv-gnu-toolchain-bin)

On macOS, you can use [Homebrew](http://brew.sh) to install the dependencies:

    $ brew install python3 gawk gnu-sed make gmp mpfr libmpc isl zlib expat texinfo flock libslirp ncurses meson ninja cmake bison m4 wget

When executing the instructions in this README, please use `gmake` instead of `make` to use the newly installed version of make.
To build the glibc (Linux) on macOS, you will need to build within a case-sensitive file
system.  The simplest approach is to create and mount a new disk image with
a case sensitive format.  Make sure that the mount point does not contain spaces. This is not necessary to build newlib or gcc itself on macOS.

This process will start by downloading about 200 MiB of upstream sources, then
will patch, build, and install the toolchain.  If a local cache of the
upstream sources exists in $(DISTDIR), it will be used; the default location
is /var/cache/distfiles.  Your computer will need about 8 GiB of disk space to
complete the process.

### Installation

Pick an install path that is writeable — say `/opt/riscv` — and add
`/opt/riscv/bin` to your `PATH`.  Then configure:

    ./configure --prefix=/opt/riscv

and build the C library you want:

| C library      | build           |
| -------------- | --------------- |
| Newlib         | `make`          |
| Picolibc       | `make picolibc` |
| Linux (glibc)  | `make linux`    |
| Linux (musl)   | `make musl`     |
| Linux (uClibc) | `make uclibc`   |

You should now be able to use, e.g., `riscv64-unknown-elf-gcc` and its
cousins.  The bare-metal (Newlib, Picolibc) tools are prefixed
`riscv64-unknown-elf-`, the Linux tools `riscv64-unknown-linux-{gnu,musl,uclibc}-`.

A plain `make` builds the default target, which is Newlib.  To make a
different libc the default — so that `make` on its own builds it — configure
with `--enable-newlib`, `--enable-linux`, `--enable-musl`, `--enable-uclibc`
or `--enable-picolibc`.

The build defaults to targeting RV64GC (64-bit), even on a 32-bit build
environment.  To build a 32-bit toolchain, pass the arch and ABI, e.g.:

    ./configure --prefix=/opt/riscv --with-arch=rv32gc --with-abi=ilp32d

Or name the CPU, one of those in `scripts/cpus.txt`:

    ./configure --prefix=/opt/riscv --with-cpu=sifive-u74

This sets the arch, the ABI and `--with-tune`. Each of these options can still
be given, and then wins.

Supported architectures are rv32i or rv64i plus standard extensions (a)tomics,
(m)ultiplication and division, (f)loat, (d)ouble, or (g)eneral for MAFD.

Supported ABIs are ilp32 (32-bit soft-float), ilp32d (32-bit hard-float),
ilp32f (32-bit with single-precision in registers and double in memory, niche
use only), lp64 lp64f lp64d (same but with 64-bit long and pointers).

### Build with RISC-V Profiles

The top-level `--with-arch` option accepts RISC-V profile names and profile
strings combined with additional ISA extensions as the default architecture:

    ./configure --prefix=/opt/riscv --enable-linux --with-arch=rva20u64
    ./configure --prefix=/opt/riscv --enable-linux --with-arch=rva23u64
    ./configure --prefix=/opt/riscv --enable-linux --with-arch=rva23u64_zacas

If `--with-abi` is omitted, the ABI is inferred from the profile base. For
example, `rva20u64`, `rva22u64`, `rva23u64`, and `rva23u64_zacas` default to
`lp64d`.

### Installation (Newlib/Linux multilib)
Note: If you're planning to use an external library that replaces part of newlib (for example `libgloss-htif`), [read the FAQ](#ensuring-code-model-consistency).

### Choosing the options on screens

`configure-tui` shows the options of `configure` in the terminal, for use with
the mouse or the keyboard. Run it in the build directory:

    mkdir build && cd build
    ../configure-tui

Start from an example in `configs/`, from a `configure` command that you paste,
or from what the build directory has now. An example uses the
[host tools from pixi](#host-tools-from-pixi), where they are available, and the
copy of zlib in GCC. You can change both on the page Host.

The command is always visible, options that do not work together are turned off,
and at the end `configure` runs in the terminal as usual.

The screens need Python 3.9 or later and [Textual](https://textual.textualize.io).
Without Textual, `configure-tui` offers to install it in the build directory.
Nothing else needs it: `./configure` works as before.

### Configuration files

A long `configure` command is easier to read and to keep as a file:

    // toolchain.json5
    {
      target: "linux",
      prefix: "/opt/riscv",
      arch: ["rv64gcv", "zba", "zbb", "zbs"],
      languages: ["c", "c++"],
      enable_gdb: false,
      src: { gcc: "~/gcc" },
    }

`configure-tui` turns it into options of `configure`:

    ./configure-tui toolchain.json5             # open it on the screens
    ./configure-tui toolchain.json5 --print     # only show the command
    ./configure-tui toolchain.json5 --run       # run configure
    ./configure-tui toolchain.json5 --run --with-arch=rv64gc

The names are those of the options, without `--with-` and with `_` for `-`.
Options on the command line win over the file, and paths in the file are
relative to it. A later change to the file does nothing until you run
`configure-tui` again.

To make a file from options, or from a build directory, without the screens:

    ./configure-tui --enable-linux --with-arch=rv64gcv --save toolchain.json5
    ./configure-tui path/to/build --save toolchain.json5

### Host tools from pixi

On Linux (x86-64 and AArch64), [pixi](https://pixi.sh) can provide the host
compiler and the build tools, so the build does not depend on the packages of
your system. It only needs `pixi`, `make`, `git`, `curl` and a shell:

    ./configure --prefix=/opt/riscv --with-host-toolchain=pixi
    make

The toolchain then also runs on other systems with glibc 2.17 or later, such as
CentOS 7. The versions are in `scripts/host-toolchain/pixi.lock`, and everything is
installed in the build directory.

### Host libraries

On Linux, the build downloads and builds the libraries that the programs of the
toolchain use, such as GMP and zlib, and links them statically, together with
`libstdc++`. The programs then only need glibc. The build checks this at its
end for what it installed, and `make check-host-binaries` checks everything in
the prefix.

- GDB is built without Python, because that needs a shared library. To add it,
  use `make GDB_TARGET_FLAGS_EXTRA=--with-python=python3
  CHECK_HOST_BINARIES_FLAGS="--allow 'libpython3*'"`.
- `--with-host-libs-dir=DIR` keeps the libraries and their downloads in `DIR`.
  Other build directories with the same option and the same host compiler then
  use them, instead of building them again. Several builds can run at the same
  time. Do not remove `DIR` while a build uses it.
- `--with-host-libs=system` uses the libraries of the host instead. This is the
  default on other systems, and with `--with-host`, `--enable-host-gcc` or
  `--enable-host-static-libs`.

### Building only some components

With a toolchain that is already built, you can build only a part of it again,
such as GCC:

    ./configure --prefix=/opt/riscv-new --with-prebuilt-toolchain=/opt/riscv \
        --with-components=gcc
    make

This copies all of `/opt/riscv` to the prefix, and then builds and installs the
listed components over it. `/opt/riscv` itself does not change. The list can
have `binutils`, `gcc`, `libc`, `gdb`, `llvm`, `qemu` and `spike`, separated by
commas.

- Use the option for the C library as usual, such as `--enable-linux`. The
  target must be the same, such as `riscv64-unknown-linux-gnu`.
- The architecture, ABI, tuning, code model and multilibs default to those of
  the prebuilt GCC.
- Only the listed components are built. For example, a new C library does not
  build `libstdc++` again.
- `make check-gcc` and the like only work for the listed components. They use
  the QEMU and DejaGnu of the prebuilt toolchain, if it has them.

### Building on a RISC-V machine

On RISC-V Linux, `--enable-native` builds tools for the machine itself. They
use its C library and run its programs directly, without a simulator:

    ./configure --prefix=$HOME/tc --enable-native --with-components=gcc
    make
    make check-gcc

- The components are `binutils`, `gcc` and `gdb`, and by default all of them.
  GCC uses the assembler and the linker of the system, unless `binutils` is
  in the list. The programs have no prefix, such as `$HOME/tc/bin/gcc`.
- The architecture, ABI and default PIE are those of the system GCC. An older
  GCC may not know all of its extensions: then use `--with-arch`.
- `--enable-bootstrap` builds GCC with itself.
- `make check-gcc`, `make check-binutils` and `make check-gdb` run the tests of
  what was built. Use `make report-gcc` and so on to also list the failures
  that are not known.
  `make check-smoke` tries the installed GCC with a few small programs.

### Building a compiler that runs on RISC-V

With `--enable-linux`, `make linux-native` builds the cross toolchain, and with
it a second GCC and binutils that run on RISC-V Linux:

    ./configure --prefix=/opt/riscv --enable-linux
    make linux-native

They are in `/opt/riscv/native`, with their own copy of glibc and its headers in
`native/sysroot`. You can copy `native` to any directory of a RISC-V machine and
use `native/bin/gcc` there. That machine needs a glibc that is not older than
the one of the toolchain, both for GCC and for the programs that it builds.
Programs use the `libstdc++` or `libgfortran` of that machine. If it has none, or
an older one, set `LD_LIBRARY_PATH` to `native/lib`.

### Multilib

Add `--enable-multilib` to build runtime libraries for both 32-bit and
64-bit:

    ./configure --prefix=/opt/riscv --enable-multilib

The resulting compiler can target both 32-bit and 64-bit systems and
supports the most common `-march`/`-mabi` options, which can be seen with
the `--print-multi-lib` flag.

Multilib is only available for the Newlib and Linux/glibc toolchains; the
musl, uClibc and Picolibc toolchains build a single variant, and configuring
them with `--enable-multilib` is rejected.  Building them explicitly (e.g.
`make musl`) in a tree configured for multilib still yields a single
variant.

Linux toolchain has an additional option `--enable-default-pie` to control the
default PIE enablement for GCC, which is disable by default.

To customize the enabled languages, use option `--with-languages=`. For example,
if you want to enable `c,c++,fortran`, use `./configure --with-languages=c,c++,fortran`.
This option only takes effect for the GNU toolchain.

The toolchain has an option `--enable-strip` to control strip of host binaries,
strip is disabled by default.

Add `--enable-host-static-libs` to link the host GMP/MPFR/MPC/ISL libraries
statically into the installed GCC binaries, so the cross compiler does not
depend on the host's GMP/MPFR/MPC/ISL shared libraries:

    ./configure --prefix=/opt/riscv --enable-host-static-libs

Configure looks for `libgmp.a`/`libmpfr.a`/`libmpc.a`/`libisl.a` next to the
host compiler and symlinks them into `host-static-libs/`. A library that the
host does not have (for example `libisl.a` without the static package) is
skipped with a warning and stays linked dynamically.

### Installation (MacOS ARM)

First, ensure you have cloned the toolchain repository in a case-sensitive volume. 

Now source `macos.zsh` to setup the PATH variable so that the build scripts can use the tools from homebrew, which are needed to build the GNU toolchain.

Then, run configure with your desired flags - For example:
```
./configure --prefix=/Volumes/case-sensitive/opt/riscv --with-arch=rv64gc_zifencei --with-abi=lp64d --enable-linux --disable-gdb
```

Then, raise the limit of open files. Run: `ulimit -n 65536`

Builds on MacOS are highly specific to OS versions and the versions of the developer tools installed. We recommend running `make check-binutils` first, which will help surface a some of the more frequent build errors we've seen without having to start a full build.

If `make check-binutils` errors, check the [following documentation](./macos-build.md) for a list of common errors when building on MacOS and their solutions.

When `make check-binutils` finishes successfully, you run the build normally with `make` or `make linux`.

### Big Endian configuration

To build either cross-compiler with support for big endian targets, run the following command:

```
./configure --prefix=/opt/riscv --with-endian=big
make (target)
```

### Troubleshooting Build Problems

Builds work best if installing into an empty directory.  If you build a
hard-float toolchain and then try to build a soft-float toolchain with
the same --prefix directory, then the build scripts may get confused
and exit with a linker error complaining that hard float code can't be
linked with soft float code.  Removing the existing toolchain first, or
using a different prefix for the second build, avoids the problem.  It
is OK to build one newlib and one linux toolchain with the same prefix.
But you should avoid building two newlib or two linux toolchains with
the same prefix.

If building a linux toolchain on a MacOS system, or on a Windows system
using the Linux subsystem or cygwin, you must ensure that the filesystem
is case-sensitive.  A build on a case-insensitive filesystem will fail when
building glibc because \*.os and \*.oS files will clobber each other during
the build eventually resulting in confusing link errors.

CentOS (and RHEL) provide old GNU tools versions that may be too old to build
a RISC-V toolchain.  There is an alternate toolset provided that includes
current versions of the GNU tools.  This is the devtoolset provided as part
of the Software Collection service.  For more info, see the
[devtoolset-7](https://www.softwarecollections.org/en/scls/rhscl/devtoolset-7/)
URL.  There are various versions of the devtoolset that are available, so you
can also try other versions of it, but we have at least one report that
devtoolset-7 works.

### Advanced Options

There are a number of additional options that may be passed to
configure.  See './configure --help' for more details.

Also you can define extra flags to pass to specific projects: ```BINUTILS_NATIVE_FLAGS_EXTRA,
BINUTILS_TARGET_FLAGS_EXTRA, GCC_EXTRA_CONFIGURE_FLAGS, GDB_NATIVE_FLAGS_EXTRA,
GDB_TARGET_FLAGS_EXTRA, GLIBC_TARGET_FLAGS_EXTRA, NEWLIB_TARGET_FLAGS_EXTRA,
LLVM_EXTRA_CONFIGURE_FLAGS, LLVM_OPENMP_EXTRA_CONFIGURE_FLAGS,
QEMU_EXTRA_CONFIGURE_FLAGS```.
Example: ```GCC_EXTRA_CONFIGURE_FLAGS=--with-gmp=/opt/gmp make linux```

The build uses the host tools that configure finds, by absolute path, so a later
change of `PATH` does not change them. To choose the compiler, pass it to
configure: `./configure CC=gcc-13 CXX=g++-13`.

#### Set default ISA spec version

`--with-isa-spec=` can specify the default version of the RISC-V Unprivileged
(formerly User-Level) ISA specification.

Possible options are: `2.2`, `20190608` and `20191213`.

The default version is `20191213`.

More details about this option you can refer this post [RISC-V GNU toolchain bumping default ISA spec to 20191213](https://groups.google.com/a/groups.riscv.org/g/sw-dev/c/aE1ZeHHCYf4).

#### Build with customized multi-lib configure.

`--with-multilib-generator=` can specify what multilibs to build.  The argument
is a semicolon separated list of values, possibly consisting of a single value.
Currently only supported for riscv*-*-elf*.  The accepted values and meanings
are given below.

Every config is constructed with four components: architecture string, ABI,
reuse rule with architecture string and reuse rule with sub-extension.

Re-use part support expansion operator (*) to simplify the combination of
different sub-extensions, example 4 demonstrate how it uses and works.

Example 1: Add multi-lib support for rv32i with ilp32.
```
./configure --with-multilib-generator="rv32i-ilp32--"
```

Example 2: Add multi-lib support for rv32i with ilp32 and rv32imafd with ilp32.

```
./configure --with-multilib-generator="rv32i-ilp32--;rv32imafd-ilp32--"
```

Example 3: Add multi-lib support for rv32i with ilp32; rv32im with ilp32 and
rv32ic with ilp32 will reuse this multi-lib set.
```
./configure --with-multilib-generator="rv32i-ilp32-rv32im-c"
```

Example 4: Add multi-lib support for rv64ima with lp64; rv64imaf with lp64,
rv64imac with lp64 and rv64imafc with lp64 will reuse this multi-lib set.
```
./configure --with-multilib-generator="rv64ima-lp64--f*c"
```

#### Enabling QEMU System Targets

The `--enable-qemu-system` configuration flag allows you to include QEMU system emulation targets in addition to the default user-mode emulation.

- **Enabled targets**:
  - `riscv64-linux-user`
  - `riscv32-linux-user`
  - `riscv64-softmmu`
  - `riscv32-softmmu`

- **Default targets** (without this flag):
  - `riscv64-linux-user`
  - `riscv32-linux-user`

Use this option if you need full system emulation for RISC-V. Example configuration:

```bash
./configure --enable-qemu-system --prefix=/opt/riscv
make build-sim SIM=qemu
```

This flag is particularly useful for developers testing and emulating full RISC-V systems rather than just user-space applications.

### Test Suite

The Dejagnu test suite has been ported to RISC-V. This can be run with a
simulator for the elf and linux toolchains. The simulator can be selected
by the SIM variable in the Makefile, e.g. SIM=qemu, SIM=gdb, or SIM=spike
(experimental).In addition, the simulator can also be selected with the
configure time option `--with-sim=`.However, the testsuite allowlist is
only maintained for qemu.Other simulators might get extra failures.

The `make check` and `make report` targets are wired only for the Newlib
and Linux/glibc toolchains.

The build makes its own QEMU and DejaGnu for this. To use others, such as those
of another toolchain, give the directories that have `bin/qemu-riscv64` and
`bin/runtest`:

    ./configure --prefix=/opt/riscv --enable-linux \
        --with-prebuilt-qemu=/opt/test-tools --with-prebuilt-dejagnu=/usr

A QEMU that `make build-sim` did not install has no list of the extensions that
it supports. The list for the version in this repository is used then, so an
older one can fail to start.

`make -s list-build-dirs` prints where each component is built, to find the
results of its tests: one line for each, with the component, the C library and
the directory.

#### Smoke test

    make check-smoke

This builds a few small C and C++ programs with each multilib of the installed
toolchain, and runs them on the simulator. It takes seconds, once the simulator
is built, and works for every C library. The picolibc programs are only built.
Problems that we know about are listed in `test/smoke/smoke.py`, and show up as
`XFAIL`.

#### Tests of this repository

These check the build scripts themselves. They take a few seconds and need no
submodules and no toolchain:

    ./test/golden/golden.py              # commands that each configuration runs
    python3 -m unittest discover test/unit

After an intended change to `scripts/build.mk`, `scripts/configure/` or
`scripts/build-steps`, run `./test/golden/golden.py --update` and commit the
new files with the change.

The Makefile decides which steps to build, and `scripts/build-steps` holds the
commands of each step. `make -n` shows them.

#### Running one program

The testsuites run each program with
[scripts/riscv-exec](scripts/riscv-exec/README.md). It reads the extensions
that the program needs from the ELF file, and starts QEMU or spike with them.
You can use it on its own too:

    $ export PATH=$RISCV/bin:$PATH
    $ scripts/riscv-exec/riscv-exec --sysroot=$RISCV/sysroot ./a.out

#### Testing GCC

To test GCC, run the following commands:

    ./configure --prefix=$RISCV --disable-linux --with-arch=rv64ima # or --with-arch=rv32ima
    make newlib
    make report-newlib SIM=gdb # Run with gdb simulator

    ./configure --prefix=$RISCV
    make linux
    make report-linux SIM=qemu # Run with qemu

    ./configure --prefix=$RISCV --with-sim=spike
    make linux
    make report               # Run with spike

Note:
- spike only support rv64* bare-metal/elf toolchain.
- gdb simulator only support bare-metal/elf toolchain.

#### Selecting the tests to run in GCC's regression test suite

By default GCC will execute all tests of its regression test suite.
While running them in parallel (e.g. `make -j$(nproc) report`) will
significantly speed up the execution time on multi-processor systems,
the required time for executing all tests is usually too high for
typical development cycles. Therefore GCC allows to select the tests
that are being executed using the environment variable `RUNTESTFLAGS`.

To restrict a test run to only RISC-V specific tests
the following command can be used:

    RUNTESTFLAGS="riscv.exp" make report

To restrict a test run to only RISC-V specific tests with match the
pattern "zb*.c" and "sm*.c" the following command can be used:

    RUNTESTFLAGS="riscv.exp=zb*.c\ sm*.c" make report

#### Known failures

`make report` fails only for unexpected results. The known failures are in
[test/allowlist](test/allowlist/README.md), with the libc, ABI and extensions
that each one applies to.

#### Comparing two test runs

To see what a change does to the test results, keep the `.sum` files of a run
without it and compare:

    scripts/testsuite/compare.py OLD NEW

`OLD` and `NEW` are `.sum` files, or directories that hold them, such as the
build directory of GCC. The script lists the new failures, the tests that are
fixed and the ones that no longer run, separately for each multilib. The exit
status is 1 if there are new failures. With `--strict`, tests that no longer run
count too.

#### Testing GCC, Binutils, and glibc of a Linux toolchain

The default Makefile target to run toolchain tests is `report`.
This will run all tests of the GCC regression test suite.
Alternatively, the following command can be used to do the same:

    make check-gcc

The following command can be used to run the Binutils tests:

    make check-binutils

The command below can be used to run the glibc tests:

    make check-glibc-linux

##### Adding more arch/abi combination for testing without introducing multilib

`--with-extra-multilib-test` can be used when you want to test more combination
of arch/ABI, for example: built a linux toolchain with multilib with
`rv64gc/lp64d` and `rv64imac/lp64`, but you want to test more configuration like
`rv64gcv/lp64d` or `rv64gcv_zba/lp64d`, then you can use --with-extra-multilib-test
to specify that via `--with-extra-multilib-test="rv64gcv-lp64d;rv64gcv_zba-lp64d"`,
then the testing will run for `rv64gc/lp64d`, `rv64imac/lp64`, `rv64gcv/lp64d`
and `rv64gcv_zba/lp64d`.

`--with-extra-multilib-test` support bare-metal and linux toolchain and support
even multilib is disable, but the user must ensure extra multilib test
configuration can be work with existing lib/multilib, e.g. rv32gcv/ilp32 test
can't work if multilib didn't have any rv32 multilib.

`--with-extra-multilib-test` also support more complicated format to fit the
requirements of end-users. First of all, the argument is a list of test
configurations. Each test configuration are separated by `;`. For example:

  `rv64gcv-lp64d;rv64_zvl256b_zvfh-lp64d`

For each test configuration, it has two parts, aka required arch-abi part and
optional build flags. We leverage `:` to separate them with some restrictions.

  * arch-abi should be required and there must be only one at the begining of
    the test configuration.
  * build flags is a array-like flags after the arch-abi, there will be two
    ways to arrange them, aka AND, OR operation.
  * If you would like the flags in build flags array acts on arch-abi
    __simultaneously__, you can use `:` to separate them. For example:

   ```
   rv64gcv-lp64d:--param=riscv-autovec-lmul=dynamic:--param=riscv-autovec-preference=fixed-vlmax
   ```

   will be consider as one target board same as below:

   ```
   riscv-sim/-march=rv64gcv/-mabi=lp64d/-mcmodel=medlow/--param=riscv-autovec-lmul=dynamic/--param=riscv-autovec-preference=fixed-vlmax
   ```

  * If you would like the flags in build flags array acts on arch-abi
    __respectively__, you can use ',' to separate them. For example:

   ```
   rv64gcv-lp64d:--param=riscv-autovec-lmul=dynamic,--param=riscv-autovec-preference=fixed-vlmax
   ```

   will be consider as two target boards same as below:

   ```
   riscv-sim/-march=rv64gcv/-mabi=lp64d/-mcmodel=medlow/--param=riscv-autovec-preference=fixed-vlmax
   riscv-sim/-march=rv64gcv/-mabi=lp64d/-mcmodel=medlow/--param=riscv-autovec-lmul=dynamic
   ```

  * However, you can also leverage AND(`:`), OR(`,`) operator together but the
    OR(`,`) will always have the higher priority. For example:

   ```
   rv64gcv-lp64d:--param=riscv-autovec-lmul=dynamic:--param=riscv-autovec-preference=fixed-vlmax,--param=riscv-autovec-lmul=m2
   ```

   will be consider as tow target boars same as below:

   ```
   riscv-sim/-march=rv64gcv/-mabi=lp64d/-mcmodel=medlow/--param=riscv-autovec-lmul=dynamic/--param=riscv-autovec-preference=fixed-vlmax
   riscv-sim/-march=rv64gcv/-mabi=lp64d/-mcmodel=medlow/--param=riscv-autovec-lmul=m2
   ```

### LLVM / clang

LLVM can be used in combination with the RISC-V GNU Compiler Toolchain
to build RISC-V applications. To build LLVM with C and C++ support the
configure flag `--enable-llvm` can be used.

E.g. to build LLVM on top of a RV64 Linux toolchain the following commands
can be used:

```
./configure --prefix=$RISCV --enable-llvm --enable-linux
make
```

Note, that a combination of `--enable-llvm` and multilib configuration flags
is not supported.

The LLVM builds use the `Ninja` CMake generator by default. Set
`LLVM_GENERATOR="Unix Makefiles"` to use make instead:

```
make -j$(nproc) LLVM_GENERATOR="Unix Makefiles" all
```

Some Flang sources need a lot of memory to compile, so with `Ninja` the build
runs at most one Flang job for each 4 GiB of memory. Set
`FLANG_PARALLEL_COMPILE_JOBS` to choose another number.

Below are examples how to build a rv64gc Linux/newlib toolchain with LLVM support,
how to use it to build a C and a C++ application using clang, and how to
execute the generated binaries using QEMU.

Build Linux toolchain and run examples:

    # Build rv64gc toolchain with LLVM
    ./configure --prefix=$RISCV --enable-llvm --enable-linux --with-arch=rv64gc --with-abi=lp64d
    make -j$(nproc) all build-sim SIM=qemu
    # Build C application with clang
    $RISCV/bin/clang -march=rv64imafdc -o hello_world hello_world.c
    $RISCV/bin/qemu-riscv64 -L $RISCV/sysroot ./hello_world
    # Build C++ application with clang
    $RISCV/bin/clang++ -march=rv64imafdc -stdlib=libc++ -o hello_world_cpp hello_world_cpp.cxx
    $RISCV/bin/qemu-riscv64 -L $RISCV/sysroot ./hello_world_cpp

Build newlib toolchain and run examples (don't work with `--with-multilib-generator=`):

    # Build rv64gc bare-metal toolchain with LLVM
    ./configure --prefix=$RISCV --enable-llvm --disable-linux --with-arch=rv64gc --with-abi=lp64d
    make -j$(nproc) all build-sim SIM=qemu
    # Build C application with clang
    $RISCV/bin/clang -march=rv64imafdc -o hello_world hello_world.c
    $RISCV/bin/qemu-riscv64 -L $RISCV/sysroot ./hello_world
    # Build C++ application with clang using static link
    $RISCV/bin/clang++ -march=rv64imafdc -static -o hello_world_cpp hello_world_cpp.cxx
    $RISCV/bin/qemu-riscv64 -L $RISCV/sysroot ./hello_world_cpp

### Development

This section is only for developer or advanced user, or you want to build
toolchain with your own source tree.

#### Update Source Tree

`riscv-gnu-toolchain` contain stable but not latest source for each submodule,
in case you want to using latest development tree, you can use following command
to upgrade all submodule.

    git submodule update --remote

Or you can upgrade specific submodule only.

    git submodule update --remote <component>

For example, upgrade gcc only, you can using following command:

    git submodule update --remote gcc

#### Rebuild one component after a change

`make` does not look for changes in the sources. To build a component again in
its build directory and install it, use one of these:

    make rebuild-binutils
    make rebuild-gcc
    make rebuild-libc
    make rebuild-gdb
    make rebuild-llvm
    make rebuild-qemu

Only the files that changed are compiled, and no other component is built. GCC
does not compile its target libraries, such as libgcc, again because the
compiler changed. After a change to the configure options, or to build
everything that depends on a component, delete its stamp in `stamps/` and run
`make`.

#### How to Check Which Branch are Used for Specific submodule

The branch info has recorded in `.gitmodules` file, which can set or update via
`git submodule add -b` or `git submodule set-branch`.

However the only way to check which branch are using is to check `.gitmodules`
file, here is the example for `gcc`, it's using releases/gcc-12 branch, so
it will has a section named `gcc` and has a field `branch` is
`releases/gcc-12`.

```
[submodule "gcc"]
        path = gcc
        url = ../gcc.git
        branch = releases/gcc-12
```

#### Use Source Tree Other Than `riscv-gnu-toolchain`

`riscv-gnu-toolchain` also supports using out-of-tree source to build the toolchain.
There are several configure options for specifying the source tree of each
submodule/component.

For example, if you have GCC sources in `$HOME/gcc`, use `--with-gcc-src` to build the toolchain using those sources:

    ./configure ... --with-gcc-src=$HOME/gcc

Here is the list of configure options for specifying alternative sources for the various submodules/components:

    --with-binutils-src
    --with-dejagnu-src
    --with-gcc-src
    --with-gdb-src
    --with-glibc-src
    --with-linux-headers-src
    --with-llvm-src
    --with-musl-src
    --with-newlib-src
    --with-picolibc-src
    --with-pk-src
    --with-qemu-src
    --with-spike-src
    --with-uclibc-src

#### Build host GCC to check for compiler warnings

GCC contributions have to meet several requirements to qualify for upstream
inclusion.  Warning free compilation with a compiler build from the same
sources is among them.  The flag `--enable-host-gcc` does exaclty that:

* Initially a host GCC will be built
* This host GCC is then used to build the cross compiler
* The cross compiler will be built with `-Werror` to identify code issues

### FAQ
#### Ensuring Code Model Consistency
If parts of newlib are going to be replaced with an external library (such as with [libgloss-htif](https://github.com/ucb-bar/libgloss-htif) for Berkeley Host-Target Interface),
you should take care to ensure that both newlib and the external library are built using the same code model. For more information about RISC-V code models,
[read this SiFive blog article](https://www.sifive.com/blog/all-aboard-part-4-risc-v-code-models).

Errors that indicate a code model mismatch include "relocation overflow" or "relocation truncated" errors from the linker being unable to successfully relocate symbols in the executable.

By default, `riscv-gnu-toolchain` builds newlib with `-mcmodel=medlow`. You can use the alternative `medany` code model (as used in libgloss-htif) by passing `--with-cmodel=medany` to the configure script.
