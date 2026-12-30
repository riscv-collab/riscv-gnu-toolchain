# riscv-exec

Run a RISC-V program on QEMU user mode emulation, on spike with the proxy
kernel, or directly on a RISC-V host. It needs only Python 3.

    riscv-exec ./a.out                          # Use QEMU.
    riscv-exec --backend=spike ./a.out          # Use spike.
    riscv-exec --arch=rv64gcv_zvl512b ./a.out   # Use another ISA or VLEN.
    riscv-exec --print-cmd ./a.out              # Show the QEMU command.
    RISCV_EXEC_ARGS=--timeout=60 make check-gcc # Add options from outside.

`riscv-exec --help` lists all options.

## Extensions

The CPU has the extensions in the ELF arch attribute of the program, or in
`--arch`, and Zicclsm unless `--no-zicclsm` is given. If the simulator does not
support one of them, `riscv-exec` warns and runs the program without it, or
fails with `--strict`. A program without the attribute is an error, unless
`--arch` or `--fallback-arch` is given.

`make build-sim` installs the list of supported extensions with the simulator.
Without that list, the copy in `riscv_exec/` is used. Update the copy with
`update-extensions` after a change of the QEMU or spike version.

On spike, programs without the A or C extension do not work, because the proxy
kernel needs both.

## Development

To add a backend, see `riscv_exec/backends/__init__.py`. To run the tests, which
need no simulator:

    python3 -m unittest discover tests
