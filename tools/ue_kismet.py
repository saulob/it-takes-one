#!/usr/bin/env python3
"""Read-only Kismet (Blueprint) bytecode reader for cooked UE 4.26 functions.

Decodes the statements of a function export, follows the execution flow of an event from its ubergraph entry point,
and reports the calls made on level actors. Only what the bytecode states is reported: object constants, called
functions and literal arguments.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

# Serialized object pointers take 4 bytes on disk and 8 in memory; names 8 and 12; field paths vary on disk and take 8.
POINTER_MEMORY = 8
NAME_MEMORY = 12

END_TOKENS = {0x16: "EndFunctionParms", 0x30: "EndStructConst", 0x32: "EndArray", 0x3A: "EndSet", 0x3C: "EndMap",
              0x3E: "EndSetConst", 0x40: "EndMapConst", 0x66: "EndArrayConst"}


class BytecodeError(ValueError):
    pass


@dataclass
class Expr:
    op: int
    offset: int
    name: str = ""
    value: object = None
    children: list = field(default_factory=list)
    target: int = -1


class Reader:
    def __init__(self, package, data: bytes):
        self.package = package
        self.data = data
        self.pos = 0
        self.mem = 0

    def raw(self, fmt: str, memory: int | None = None):
        size = struct.calcsize(fmt)
        value = struct.unpack_from(fmt, self.data, self.pos)
        self.pos += size
        self.mem += size if memory is None else memory
        return value[0] if len(value) == 1 else value

    def u8(self):
        return self.raw("<B")

    def u16(self):
        return self.raw("<H")

    def u32(self):
        return self.raw("<I")

    def i32(self):
        return self.raw("<i")

    def pointer(self) -> str:
        index = self.raw("<i", POINTER_MEMORY)
        return self.package.path(index) if index else "None"

    def name(self) -> str:
        index, number = self.raw("<ii", NAME_MEMORY)
        base = self.package.names[index]
        return base if number == 0 else f"{base}_{number - 1}"

    def field_path(self) -> str:
        start = self.mem
        count = self.raw("<i", 0)
        parts = []
        for _ in range(count):
            index, number = self.raw("<ii", 0)
            parts.append(self.package.names[index] if number == 0 else f"{self.package.names[index]}_{number - 1}")
        self.raw("<i", 0)
        self.mem = start + POINTER_MEMORY
        return ".".join(parts)

    def cstring(self, wide: bool) -> str:
        unit = 2 if wide else 1
        end = self.pos
        while self.data[end:end + unit] != b"\0" * unit:
            end += unit
        text = self.data[self.pos:end].decode("utf-16-le" if wide else "latin-1")
        length = end + unit - self.pos
        self.pos += length
        self.mem += length
        return text

    def expr(self) -> Expr:
        offset = self.mem
        op = self.u8()
        node = Expr(op, offset)
        if op in END_TOKENS:
            node.name = END_TOKENS[op]
        elif op in (0x00, 0x01, 0x02, 0x48, 0x6C, 0x33):
            node.name = self.field_path()
        elif op in (0x04, 0x4F, 0x4E, 0x51, 0x6D, 0x67, 0x5D):
            node.children = [self.expr()]
        elif op in (0x06, 0x4C, 0x5B):
            node.target = self.u32()
        elif op == 0x07:
            node.target = self.u32()
            node.children = [self.expr()]
        elif op == 0x09:
            self.u16()
            self.u8()
            node.children = [self.expr()]
        elif op == 0x0F:
            node.name = self.field_path()
            node.children = [self.expr(), self.expr()]
        elif op in (0x12, 0x19, 0x1A):
            context = self.expr()
            self.u32()
            self.field_path()
            node.children = [context, self.expr()]
        elif op in (0x13, 0x2E, 0x52, 0x54, 0x55):
            node.name = self.pointer()
            node.children = [self.expr()]
        elif op in (0x14, 0x5F, 0x60, 0x44, 0x43, 0x5C, 0x62, 0x6B):
            node.children = [self.expr(), self.expr()]
        elif op in (0x64, 0x42):
            node.name = self.field_path()
            node.children = [self.expr()]
        elif op == 0x18:
            self.u32()
            node.children = [self.expr()]
        elif op in (0x1B, 0x45):
            node.name = self.name()
            node.children = self.until(0x16)
        elif op in (0x1C, 0x46, 0x68):
            node.name = self.pointer()
            node.children = self.until(0x16)
        elif op == 0x63:
            node.name = self.pointer()
            node.children = [self.expr()] + self.until(0x16)
        elif op == 0x1D:
            node.value = self.i32()
        elif op == 0x1E:
            node.value = self.raw("<f")
        elif op in (0x1F, 0x34):
            node.value = self.cstring(op == 0x34)
        elif op == 0x20:
            node.value = self.pointer()
        elif op in (0x21, 0x4B):
            node.value = self.name()
        elif op in (0x22, 0x23):
            node.value = self.raw("<3f")
        elif op == 0x2B:
            self.raw("<10f")
        elif op in (0x24, 0x2C):
            node.value = self.u8()
        elif op in (0x35, 0x36):
            node.value = self.raw("<q")
        elif op == 0x29:
            kind = self.u8()
            if kind in (2, 3):
                node.children = [self.expr()]
            elif kind == 1:
                node.children = [self.expr(), self.expr(), self.expr()]
            elif kind == 4:
                self.pointer()
                node.children = [self.expr(), self.expr()]
        elif op == 0x38:
            self.u8()
            node.children = [self.expr()]
        elif op == 0x2F:
            node.name = self.pointer()
            self.i32()
            node.children = self.until(0x30)
        elif op == 0x31:
            node.children = [self.expr()] + self.until(0x32)
        elif op == 0x39:
            target = self.expr()
            self.i32()
            node.children = [target] + self.until(0x3A)
        elif op == 0x3B:
            target = self.expr()
            self.i32()
            node.children = [target] + self.until(0x3C)
        elif op == 0x65:
            self.field_path()
            self.i32()
            node.children = self.until(0x66)
        elif op == 0x3D:
            self.field_path()
            self.i32()
            node.children = self.until(0x3E)
        elif op == 0x3F:
            self.field_path()
            self.field_path()
            self.i32()
            node.children = self.until(0x40)
        elif op == 0x61:
            node.name = self.name()
            node.children = [self.expr(), self.expr()]
        elif op == 0x69:
            cases = self.u16()
            self.u32()
            node.children = [self.expr()]
            for _ in range(cases):
                node.children.append(self.expr())
                self.u32()
                node.children.append(self.expr())
            node.children.append(self.expr())
        elif op == 0x6A:
            if self.u8() == 4:
                self.name()
        elif op in (0x0B, 0x15, 0x17, 0x25, 0x26, 0x27, 0x28, 0x2A, 0x2D, 0x4D, 0x50, 0x53, 0x5A, 0x5E, 0x4A):
            pass
        else:
            raise BytecodeError(f"unknown opcode {op:#04x} at memory offset {offset}")
        return node

    def until(self, end: int) -> list[Expr]:
        items = []
        while True:
            item = self.expr()
            if item.op == end:
                return items
            items.append(item)


def decode(package, data: bytes) -> list[Expr]:
    reader = Reader(package, data)
    statements = []
    while reader.pos < len(data):
        statement = reader.expr()
        statements.append(statement)
        if statement.op == 0x53:
            break
    if reader.pos != len(data):
        raise BytecodeError(f"bytecode ends at {reader.pos} of {len(data)}")
    return statements


def script_candidates(export_bytes: bytes):
    """Possible (start, disk size) of a function's bytecode: a (memory size, disk size) pair whose bytes end in EX_EndOfScript."""
    for offset in range(0, len(export_bytes) - 8):
        memory, disk = struct.unpack_from("<ii", export_bytes, offset)
        if disk <= 0 or memory <= 0 or offset + 8 + disk > len(export_bytes):
            continue
        if export_bytes[offset + 8 + disk - 1] == 0x53 and len(export_bytes) - (offset + 8 + disk) <= 32:
            yield offset + 8, disk


def function_statements(package, index: int) -> list[Expr]:
    export = package.exports[index - 1]
    data = package.data[export["offset"]:export["offset"] + export["size"]]
    for start, size in script_candidates(data):
        try:
            return decode(package, data[start:start + size])
        except (BytecodeError, IndexError, struct.error, UnicodeDecodeError):
            continue
    raise BytecodeError(f"no decodable bytecode in {export['name']}")


def walk(node: Expr):
    yield node
    for child in node.children:
        yield from walk(child)


def ubergraph_entry(statements: list[Expr]) -> tuple[str, int] | None:
    """The (ubergraph, entry offset) an event stub jumps into."""
    for statement in statements:
        for node in walk(statement):
            if node.op in (0x1C, 0x46) and node.name.split(".")[-1].startswith("ExecuteUbergraph") and node.children:
                argument = node.children[0]
                if argument.op == 0x1D:
                    return node.name.split(".")[-1], argument.value
    return None


def reachable(statements: list[Expr], entry: int) -> list[Expr]:
    """Statements an event can run, in offset order: jumps, branches, sequences and latent resumes are followed."""
    by_offset = {statement.offset: i for i, statement in enumerate(statements)}
    seen: set[int] = set()
    pending = [entry]
    while pending:
        start = pending.pop()
        if start not in by_offset:
            continue
        i = by_offset[start]
        while i < len(statements) and statements[i].offset not in seen:
            statement = statements[i]
            seen.add(statement.offset)
            for node in walk(statement):
                if node.op == 0x5B:
                    pending.append(node.target)
            if statement.op == 0x06:
                pending.append(statement.target)
                break
            if statement.op == 0x07:
                pending.append(statement.target)
            elif statement.op == 0x4C:
                pending.append(statement.target)
            elif statement.op in (0x04, 0x53, 0x4D, 0x4E):
                break
            i += 1
    return [statement for statement in statements if statement.offset in seen]
