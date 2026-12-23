"""Read the few ELF fields needed to choose a CPU."""

import struct

from .errors import EXIT_CANNOT_RUN, EXIT_NOT_FOUND, Error, NotRiscvError

EM_RISCV = 243
# Both the section type and the segment type have this value.
RISCV_ATTRIBUTES = 0x70000003
TAG_FILE = 1
TAG_ARCH = 5


class ElfInfo:
    """XLEN, byte order and arch string (None if missing) of a program."""

    def __init__(self, xlen, big_endian, arch):
        self.xlen = xlen
        self.big_endian = big_endian
        self.arch = arch


def read_elf(path):
    """Return the ElfInfo of the RISC-V program at PATH."""
    try:
        with open(path, "rb") as file:
            return _read(file, path)
    except FileNotFoundError:
        raise Error("%s: no such file" % path, EXIT_NOT_FOUND) from None
    except OSError as error:
        raise Error("%s: %s" % (path, error.strerror),
                    EXIT_CANNOT_RUN) from None
    except (struct.error, IndexError, ValueError):
        raise NotRiscvError("%s: broken ELF file" % path) from None


def _read(file, path):
    header = file.read(64)
    if header[:4] != b"\x7fELF":
        raise NotRiscvError("%s: not an ELF file" % path)
    is_64 = header[4] == 2
    order = ">" if header[5] == 2 else "<"
    if struct.unpack_from(order + "H", header, 18)[0] != EM_RISCV:
        raise NotRiscvError("%s: not a RISC-V program" % path)

    # Offset and count of the two header tables, then the format of an entry
    # as type, offset and size.
    if is_64:
        phoff, shoff = struct.unpack_from(order + "QQ", header, 32)
        phentsize, phnum, shentsize, shnum = \
            struct.unpack_from(order + "HHHH", header, 54)
        segment, section = "I4xQ16xQ", "4xI16xQQ"
    else:
        phoff, shoff = struct.unpack_from(order + "II", header, 28)
        phentsize, phnum, shentsize, shnum = \
            struct.unpack_from(order + "HHHH", header, 42)
        segment, section = "II8xI", "4xI8xII"

    arch = None
    for offset, entsize, count, entry in ((phoff, phentsize, phnum, segment),
                                          (shoff, shentsize, shnum, section)):
        if arch or not offset or not count:
            continue
        file.seek(offset)
        table = file.read(entsize * count)
        for i in range(count):
            kind, start, size = \
                struct.unpack_from(order + entry, table, i * entsize)
            if kind == RISCV_ATTRIBUTES:
                file.seek(start)
                arch = read_arch(file.read(size), order)
                break
    return ElfInfo(64 if is_64 else 32, order == ">", arch)


def read_arch(data, order="<"):
    """Return Tag_RISCV_arch from the content of .riscv.attributes."""
    if data[:1] != b"A":
        return None
    pos = 1
    while pos < len(data):
        length = struct.unpack_from(order + "I", data, pos)[0]
        if length < 4:
            raise ValueError("bad attribute length")
        end = pos + length
        vendor_end = data.index(b"\0", pos + 4)
        if data[pos + 4:vendor_end] == b"riscv":
            arch = _read_vendor(data, vendor_end + 1, end, order)
            if arch:
                return arch
        pos = end
    return None


def _read_vendor(data, pos, end, order):
    while pos < end:
        start = pos
        tag, pos = _uleb128(data, pos)
        size = struct.unpack_from(order + "I", data, pos)[0]
        if size < 5:
            raise ValueError("bad attribute length")
        pos += 4
        while tag == TAG_FILE and pos < start + size:
            attribute, pos = _uleb128(data, pos)
            # Odd tags hold a string, even tags a number.
            if attribute % 2:
                string_end = data.index(b"\0", pos)
                if attribute == TAG_ARCH:
                    return data[pos:string_end].decode("ascii")
                pos = string_end + 1
            else:
                _, pos = _uleb128(data, pos)
        pos = start + size
    return None


def _uleb128(data, pos):
    value = shift = 0
    while True:
        byte = data[pos]
        pos += 1
        value |= (byte & 0x7f) << shift
        shift += 7
        if byte < 0x80:
            return value, pos
