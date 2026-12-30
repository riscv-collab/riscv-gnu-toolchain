# Known failures

`gcc.txt`, `binutils.txt` and `gdb.txt` list the failures that `make report`
accepts. A missing file is an empty list. `scripts/testsuite/report.py` reads
them:

    scripts/testsuite/report.py gcc glibc build-gcc-linux-stage2/gcc/testsuite

## Format

```text
# A comment.
[libc=glibc abi=ilp32d,lp64d]  reason="Fails now and then"  flaky
FAIL: gcc.dg/tree-prof/time-profiler-2.c

[xlen=32 ext=v]  bug=PR12345  until=2027-06
FAIL: gcc.target/riscv/rvv/foo.c
UNRESOLVED: gcc.target/riscv/rvv/foo.c
```

A `[conditions]` line holds for all results below it, up to the next one. Copy
the results from the output of `report.py`. For GCC, the test name is enough: it
covers all results of that test with the same status. For the other tools, the
whole line must match, but for GDB, `FAIL: gdb.reverse/until-reverse.exp`
covers all failures of that file.

A test can be in several sections. One that applies is enough.

## Conditions

| Condition | Value |
|-----------|-------|
| `libc`    | `glibc`, `musl`, `newlib`, `newlib-nano`, `picolibc`, `uclibc` |
| `xlen`    | `32`, `64` |
| `abi`     | such as `lp64d` |
| `ext`     | an extension in `-march` |
| `pie`     | `yes` if the compiler makes PIE by default, or `no` |

All conditions of a section must hold. A comma means "or", and `!=` means "none
of these":

| Section             | Applies to |
|---------------------|------------|
| `[]`                | everything |
| `[ext=zba,zbb]`     | Zba or Zbb |
| `[ext=zba ext=zbb]` | Zba and Zbb |
| `[ext!=v]`          | no V |
| `[xlen=32 ext=v]`   | rv32 with V |

- Profiles such as `rva23u64` are expanded, and so is `g`. Other implied
  extensions are not: `[ext=zve64d]` does not apply to `rv64gcv`. Write
  `[ext=v,zve64d]` for both.
- With `--enable-native`, `libc` is `glibc`, and the other values are the
  defaults of the compiler.
- `newlib` does not include `newlib-nano`.

## Notes

All of them are optional, and none of them changes the verdict:

- `reason="..."` and `bug=...` say why the tests fail.
- `until=YYYY-MM` prints a reminder after that month.
- `flaky` is for tests that pass sometimes. The report lists entries that did
  not fail in a run, so that they can be removed, but not the flaky ones.
