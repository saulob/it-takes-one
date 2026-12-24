#!/usr/bin/env python3
"""Access to the game's cooked assets: pak v11 index, zlib entries, package exports and tagged properties.

Used to check facts the mod relies on (which level actors exist, their overridden properties, the names a level script
references) against the installed game, which is only read. `write_pak` builds the small uncompressed pak the prepared
install adds, in the layout of the game's own paks.
"""
from __future__ import annotations

import hashlib
import io
import struct
import zlib
from pathlib import Path

PAK_MAGIC = 0x5A6F12E1
PAK_VERSION = 11
FNV64_OFFSET = 0xCBF29CE484222325
FNV64_PRIME = 0x100000001B3


def _string(stream) -> str:
    size = struct.unpack("<i", stream.read(4))[0]
    if size == 0:
        return ""
    if size < 0:
        return stream.read(-size * 2).decode("utf-16-le").rstrip("\0")
    return stream.read(size).decode("latin-1").rstrip("\0")


class Pak:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.handle = open(self.path, "rb")
        try:
            self._read_index()
        except BaseException:
            self.handle.close()
            raise

    def _read_index(self):
        handle = self.handle
        handle.seek(-(16 + 1 + 4 + 4 + 8 + 8 + 20 + 5 * 32), 2)
        handle.read(16)
        encrypted = handle.read(1)[0]
        magic, version, index_offset, index_size = struct.unpack("<IIqq", handle.read(24))
        if magic != PAK_MAGIC or version != PAK_VERSION or encrypted:
            raise ValueError(f"unsupported pak {self.path.name}: magic {magic:#x}, version {version}, encrypted index {encrypted}")
        handle.read(20)
        self.compression = [handle.read(32).split(b"\0")[0].decode() for _ in range(5)]
        handle.seek(index_offset)
        index = io.BytesIO(handle.read(index_size))
        mount = _string(index)
        index.read(12)
        if struct.unpack("<i", index.read(4))[0]:
            index.read(36)
        if not struct.unpack("<i", index.read(4))[0]:
            raise ValueError(f"{self.path.name} has no full directory index")
        directory_offset, directory_size = struct.unpack("<qq", index.read(16))
        index.read(20)
        self.encoded = index.read(struct.unpack("<i", index.read(4))[0])
        handle.seek(directory_offset)
        directory = io.BytesIO(handle.read(directory_size))
        self.files: dict[str, int] = {}
        for _ in range(struct.unpack("<i", directory.read(4))[0]):
            folder = _string(directory)
            for _ in range(struct.unpack("<i", directory.read(4))[0]):
                name = _string(directory)
                self.files[(mount + folder + name).replace("../../../", "")] = struct.unpack("<i", directory.read(4))[0]

    def close(self) -> None:
        self.handle.close()

    def _entry(self, offset: int):
        data, position = self.encoded, offset + 4
        flags = struct.unpack_from("<I", data, offset)[0]

        def read(small: bool) -> int:
            nonlocal position
            fmt, size = ("<I", 4) if small else ("<Q", 8)
            value = struct.unpack_from(fmt, data, position)[0]
            position += size
            return value

        if flags & 0x3F == 0x3F:
            read(True)
        start = read(bool(flags & (1 << 31)))
        uncompressed = read(bool(flags & (1 << 30)))
        method = (flags >> 23) & 0x3F
        size = read(bool(flags & (1 << 29))) if method else uncompressed
        encrypted = (flags >> 22) & 1
        count = (flags >> 6) & 0xFFFF
        header = 53 + (4 + 16 * count if method else 0)
        blocks = []
        if count == 1 and not encrypted:
            blocks.append((header, header + size))
        else:
            cursor = header
            for _ in range(count):
                block = read(True)
                blocks.append((cursor, cursor + block))
                cursor += block
        if encrypted:
            raise ValueError("encrypted pak entry")
        return start, uncompressed, method, blocks

    def read(self, name: str) -> bytes:
        start, uncompressed, method, blocks = self._entry(self.files[name])
        if not method:
            self.handle.seek(start + 53)
            return self.handle.read(uncompressed)
        if self.compression[method - 1].lower() != "zlib":
            raise ValueError(f"unsupported compression {self.compression[method - 1]}")
        out = bytearray()
        for begin, end in blocks:
            self.handle.seek(start + begin)
            out += zlib.decompress(self.handle.read(end - begin))
        return bytes(out)


def path_hash(path: str, seed: int) -> int:
    """FPakFile::HashPath for v11: FNV-1a 64 of the lowercase UTF-16 path relative to the mount, seeded offset basis."""
    value = (FNV64_OFFSET + seed) & 0xFFFFFFFFFFFFFFFF
    for byte in path.lower().encode("utf-16-le"):
        value = ((value ^ byte) * FNV64_PRIME) & 0xFFFFFFFFFFFFFFFF
    return value


def _fstring(text: str) -> bytes:
    data = text.encode("ascii") + b"\0"
    return struct.pack("<i", len(data)) + data


def write_pak(files: dict[str, bytes], mount: str = "../../../", seed: int = 0) -> bytes:
    """Uncompressed, unencrypted v11 pak with both indexes, as the game's own paks carry them; paths relative to `mount`."""
    out = bytearray()
    encoded = bytearray()
    locations: dict[str, int] = {}
    for path, data in sorted(files.items()):
        if len(data) >= 1 << 32 or len(out) >= 1 << 32:
            raise ValueError("write_pak only writes entries with 32-bit offsets and sizes")
        locations[path] = len(encoded)
        encoded += struct.pack("<III", 0xE0000000, len(out), len(data))
        out += struct.pack("<qqqI", 0, len(data), len(data), 0) + hashlib.sha1(data).digest() + struct.pack("<BI", 0, 0)
        out += data
    folders: dict[str, dict[str, int]] = {"/": {}}
    for path, location in locations.items():
        folder, _, name = path.rpartition("/")
        folder = folder + "/" if folder else "/"
        folders.setdefault(folder, {})[name] = location
        parts = folder.strip("/").split("/")
        for depth in range(1, len(parts)):
            folders.setdefault("/".join(parts[:depth]) + "/", {})
    directory = bytearray(struct.pack("<i", len(folders)))
    for folder, names in folders.items():
        directory += _fstring(folder) + struct.pack("<i", len(names))
        for name, location in names.items():
            directory += _fstring(name) + struct.pack("<i", location)
    hashed = bytearray(struct.pack("<i", len(locations)))
    for path, location in locations.items():
        hashed += struct.pack("<Qi", path_hash(path, seed), location)
    hashed += struct.pack("<i", 0)
    index_offset = len(out)
    primary_size = len(_fstring(mount)) + 12 + 4 + 36 + 4 + 36 + 4 + len(encoded) + 4
    hash_offset = index_offset + primary_size
    directory_offset = hash_offset + len(hashed)
    primary = (_fstring(mount) + struct.pack("<iQ", len(locations), seed)
               + struct.pack("<iqq", 1, hash_offset, len(hashed)) + hashlib.sha1(hashed).digest()
               + struct.pack("<iqq", 1, directory_offset, len(directory)) + hashlib.sha1(directory).digest()
               + struct.pack("<i", len(encoded)) + bytes(encoded) + struct.pack("<i", 0))
    assert len(primary) == primary_size
    out += primary + hashed + directory
    out += bytes(16) + b"\0" + struct.pack("<IIqq", PAK_MAGIC, PAK_VERSION, index_offset, len(primary)) + hashlib.sha1(primary).digest()
    out += b"Zlib".ljust(32, b"\0") + bytes(4 * 32)
    return bytes(out)


def mounted(folder: Path) -> list[Path]:
    """The paks of a folder, the one whose files the engine takes first coming first."""
    def priority(path: Path) -> int:
        if not path.stem.endswith("_P"):
            return 0
        _, underscore, number = path.stem[:-2].rpartition("_")
        return 1 + (int(number) if underscore and number.isdigit() else 0)

    return sorted(folder.glob("*.pak"), key=lambda path: (-priority(path), path.name))


def read_asset(paks: list[Path], package: str) -> tuple[bytes, bytes]:
    """Header and export data of a package such as Nuts/Content/Maps/Shed/Awakening/Awakening_BP.umap."""
    stem = package.rsplit(".", 1)[0]
    for path in paks:
        pak = Pak(path)
        try:
            if package in pak.files:
                return pak.read(package), pak.read(stem + ".uexp")
        finally:
            pak.close()
    raise FileNotFoundError(package)


class Package:
    def __init__(self, header: bytes, exports: bytes):
        self.data = header + exports
        stream = io.BytesIO(header)
        _tag, legacy = struct.unpack("<Ii", stream.read(8))
        if legacy != -4:
            stream.read(4)
        stream.read(8)
        stream.read(20 * struct.unpack("<i", stream.read(4))[0])
        stream.read(4)
        _string(stream)
        stream.read(4)
        name_count, name_offset = struct.unpack("<ii", stream.read(8))
        stream.read(8)
        export_count, export_offset, import_count, import_offset = struct.unpack("<iiii", stream.read(16))
        stream.seek(name_offset)
        self.names = []
        for _ in range(name_count):
            self.names.append(_string(stream))
            stream.read(4)
        stream.seek(import_offset)
        self.imports = []
        for _ in range(import_count):
            stream.read(8)
            class_name = self._name(stream)
            outer = struct.unpack("<i", stream.read(4))[0]
            self.imports.append({"class": class_name, "outer": outer, "name": self._name(stream)})
        stream.seek(export_offset)
        self.exports = []
        for _ in range(export_count):
            class_index, super_index, _template, outer = struct.unpack("<iiii", stream.read(16))
            name = self._name(stream)
            _flags, size, offset = struct.unpack("<Iqq", stream.read(20))
            stream.read(60)
            self.exports.append({"class": class_index, "super": super_index, "outer": outer, "name": name, "size": size, "offset": offset})

    def _name(self, stream) -> str:
        index, number = struct.unpack("<ii", stream.read(8))
        return self.names[index] if number == 0 else f"{self.names[index]}_{number - 1}"

    def object_name(self, index: int) -> str:
        if index == 0:
            return "None"
        return self.imports[-index - 1]["name"] if index < 0 else self.exports[index - 1]["name"]

    def path(self, index: int) -> str:
        parts = []
        while index:
            entry = self.imports[-index - 1] if index < 0 else self.exports[index - 1]
            parts.append(entry["name"])
            index = entry["outer"]
        return ".".join(reversed(parts))

    def exports_of_class(self, class_name: str) -> list[int]:
        return [i for i, export in enumerate(self.exports, 1) if self.object_name(export["class"]) == class_name]

    def properties(self, index: int) -> dict[str, object]:
        """Top-level tagged properties of an export: bools, floats, ints and object references are decoded."""
        export = self.exports[index - 1]
        stream = io.BytesIO(self.data)
        stream.seek(export["offset"])
        end = export["offset"] + export["size"]
        result: dict[str, object] = {}
        while stream.tell() < end:
            name = self._name(stream)
            if name == "None":
                break
            kind = self._name(stream)
            size, _array_index = struct.unpack("<ii", stream.read(8))
            value: object = None
            if kind == "StructProperty":
                self._name(stream)
                stream.read(16)
            elif kind == "BoolProperty":
                value = bool(stream.read(1)[0])
            elif kind in ("ByteProperty", "EnumProperty", "ArrayProperty", "SetProperty"):
                self._name(stream)
            elif kind == "MapProperty":
                self._name(stream)
                self._name(stream)
            if stream.read(1)[0]:
                stream.read(16)
            raw = stream.read(size)
            if kind == "FloatProperty":
                value = struct.unpack("<f", raw)[0]
            elif kind == "IntProperty":
                value = struct.unpack("<i", raw)[0]
            elif kind == "ObjectProperty" and size == 4:
                value = self.path(struct.unpack("<i", raw)[0])
            elif value is None:
                value = raw
            result[name] = value
        return result

    def values(self, index: int) -> dict[str, object]:
        """All tagged properties of an export, decoded: structs, enums, object arrays and delegate bindings included."""
        export = self.exports[index - 1]
        stream = io.BytesIO(self.data)
        stream.seek(export["offset"])
        return self._tagged(stream, export["offset"] + export["size"])

    def _tagged(self, stream, end: int) -> dict[str, object]:
        result: dict[str, object] = {}
        while stream.tell() < end:
            name = self._name(stream)
            if name == "None":
                break
            kind = self._name(stream)
            size, array_index = struct.unpack("<ii", stream.read(8))
            extra = None
            if kind == "StructProperty":
                extra = self._name(stream)
                stream.read(16)
            elif kind == "BoolProperty":
                extra = bool(stream.read(1)[0])
            elif kind in ("ByteProperty", "EnumProperty", "ArrayProperty", "SetProperty"):
                extra = self._name(stream)
            elif kind == "MapProperty":
                extra = (self._name(stream), self._name(stream))
            if stream.read(1)[0]:
                stream.read(16)
            start = stream.tell()
            value = self._value(stream, kind, extra, size)
            stream.seek(start + size)
            result[name if array_index == 0 else f"{name}[{array_index}]"] = value
        return result

    NATIVE_STRUCTS = {"Vector": "<3f", "Rotator": "<3f", "Vector2D": "<2f", "Quat": "<4f", "LinearColor": "<4f",
                      "IntPoint": "<2i", "Color": "<4B", "Guid": "<4I"}

    def _value(self, stream, kind: str, extra, size: int):
        if kind == "BoolProperty":
            return extra
        if kind == "FloatProperty":
            return struct.unpack("<f", stream.read(4))[0]
        if kind == "IntProperty":
            return struct.unpack("<i", stream.read(4))[0]
        if kind in ("ObjectProperty", "ClassProperty", "WeakObjectProperty", "InterfaceProperty"):
            return self.path(struct.unpack("<i", stream.read(4))[0])
        if kind == "NameProperty":
            return self._name(stream)
        if kind == "StrProperty":
            return _string(stream)
        if kind in ("ByteProperty", "EnumProperty"):
            return self._name(stream) if extra != "None" else stream.read(1)[0]
        if kind == "StructProperty":
            fmt = self.NATIVE_STRUCTS.get(extra)
            if fmt is not None:
                return struct.unpack(fmt, stream.read(struct.calcsize(fmt)))
            if extra == "Box":
                return struct.unpack("<6f", stream.read(24))
            start = stream.tell()
            try:
                return self._tagged(stream, start + size)
            except (IndexError, struct.error, UnicodeDecodeError):
                # A struct with its own binary serializer: keep its bytes.
                stream.seek(start)
                return stream.read(size)
        if kind in ("MulticastInlineDelegateProperty", "MulticastSparseDelegateProperty", "MulticastDelegateProperty"):
            count = struct.unpack("<i", stream.read(4))[0]
            return [(self.path(struct.unpack("<i", stream.read(4))[0]), self._name(stream)) for _ in range(count)]
        if kind == "ArrayProperty" and extra in ("ObjectProperty", "NameProperty", "FloatProperty", "IntProperty"):
            count = struct.unpack("<i", stream.read(4))[0]
            return [self._value(stream, extra, None, 0) for _ in range(count)]
        return stream.read(size)
