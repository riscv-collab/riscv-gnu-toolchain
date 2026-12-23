"""Exit codes follow env(1) and timeout(1)."""

EXIT_TIMEOUT = 124
EXIT_FAILURE = 125
EXIT_CANNOT_RUN = 126
EXIT_NOT_FOUND = 127


class Error(Exception):
    """An error of riscv-exec itself, not of the program it runs."""

    def __init__(self, message, code=EXIT_FAILURE):
        super().__init__(message)
        self.code = code


class NotRiscvError(Error):
    """The file is not a RISC-V ELF file."""

    def __init__(self, message):
        super().__init__(message, EXIT_CANNOT_RUN)
