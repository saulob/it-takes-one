"""What a Linux program or library says of itself: the machine, the loader, the libraries it needs and their versions. Reads on every system."""
from __future__ import annotations

import re
import struct
from dataclasses import dataclass, field

X86_64 = 62
EXECUTABLE, LIBRARY = 2, 3
DYNAMIC, INTERPRETER, LOAD = 2, 3, 1
NEEDED, STRINGS, SONAME, RPATH, RUNPATH, VERSIONS, VERSION_COUNT = 1, 5, 14, 15, 29, 0x6FFFFFFE, 0x6FFFFFFF


class ElfError(ValueError):
    pass


@dataclass
class Elf:
    machine: int
    kind: int
    interpreter: str = ""
    soname: str = ""
    rpath: list[str] = field(default_factory=list)
    runpath: list[str] = field(default_factory=list)
    needed: list[str] = field(default_factory=list)
    versions: dict[str, list[str]] = field(default_factory=dict)  # by library
    sections: dict[str, tuple[int, int]] = field(default_factory=dict)  # file offset and size


def is_elf(data: bytes) -> bool:
    return data[:4] == b"\x7fELF"


def version_key(text: str) -> tuple[int, ...]:
    return tuple(int(number) for number in re.findall(r"\d+", text))


def newest(elf: Elf, family: str) -> str:
    """The newest version of GLIBC, GLIBCXX, CXXABI or GCC without which the loader refuses the file."""
    found = [name.removeprefix(family + "_") for names in elf.versions.values() for name in names if re.fullmatch(rf"{family}_\d[\d.]*", name)]
    return max(found, key=version_key, default="")


def _text(data: bytes, start: int) -> str:
    return data[start:data.index(b"\0", start)].decode("utf-8", "replace")


def read(data: bytes) -> Elf:
    try:
        return _read(data)
    except (struct.error, ValueError, IndexError) as error:
        raise ElfError(f"not a readable 64-bit ELF: {error}") from None


def _read(data: bytes) -> Elf:
    if not is_elf(data) or data[4:6] != b"\x02\x01":
        raise ElfError("not a 64-bit little-endian ELF")
    kind, machine, _version, _entry, programs, sections, _flags, _size, program_size, program_count, section_size, section_count, names = struct.unpack_from("<HHIQQQIHHHHHH", data, 16)
    elf = Elf(machine, kind)
    segments = [struct.unpack_from("<IIQQQQQQ", data, programs + index * program_size) for index in range(program_count)]
    if section_count:
        headers = [struct.unpack_from("<IIQQQQ", data, sections + index * section_size) for index in range(section_count)]
        elf.sections = {_text(data, headers[names][4] + header[0]): (header[4], header[5]) for header in headers[1:]}

    def offset(address: int) -> int:
        for segment, _flags, start, base, _physical, size, *_rest in segments:
            if segment == LOAD and base <= address < base + size:
                return address - base + start
        raise ElfError(f"address {address:#x} is in no segment")

    for segment, _flags, start, *_rest in segments:
        if segment == INTERPRETER:
            elf.interpreter = _text(data, start)
    dynamic = next((segment for segment in segments if segment[0] == DYNAMIC), None)
    if dynamic is None:
        return elf
    entries = [struct.unpack_from("<QQ", data, position) for position in range(dynamic[2], dynamic[2] + dynamic[5], 16)]
    single = dict(entries)
    strings = offset(single[STRINGS])
    elf.needed = [_text(data, strings + value) for tag, value in entries if tag == NEEDED]
    elf.soname = _text(data, strings + single[SONAME]) if SONAME in single else ""
    elf.rpath = _text(data, strings + single[RPATH]).split(":") if RPATH in single else []
    elf.runpath = _text(data, strings + single[RUNPATH]).split(":") if RUNPATH in single else []
    position = offset(single[VERSIONS]) if VERSIONS in single else 0
    for _index in range(single.get(VERSION_COUNT, 0)):
        _version, count, library, first, following = struct.unpack_from("<HHIII", data, position)
        entry, found = position + first, elf.versions.setdefault(_text(data, strings + library), [])
        for _number in range(count):
            _hash, _flags, _other, name, step = struct.unpack_from("<IHHII", data, entry)
            found.append(_text(data, strings + name))
            entry += step
        position += following
    return elf
