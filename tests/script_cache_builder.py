"""Small precompiled script caches in the engine's format, a program with their native references, and a stand-in for the game that
compiles the scripts of the pak it was given."""
import hashlib
import struct
from contextlib import contextmanager
from unittest import mock

import helpers  # noqa: F401
import script_cache
import ue_assets

DT = bytes(script_cache.DATA_TYPE)
ORIGINAL_IDS = {"types": 0x212A00001000, "functions": 0x212A00002000, "globals": 0x212A00003000, "properties": 0x40000001}
PER_KIND = 3


def u32(*values):
    return struct.pack(f"<{len(values)}I", *values)


def u64(value):
    return struct.pack("<Q", value)


def text(value):
    data = value.encode()
    return u32(len(data)) + (data + b"\0" if data else b"")


def items(*entries):
    return u32(len(entries)) + b"".join(entries)


def guid(name):
    return hashlib.sha1(name.encode()).digest()[:16]


def function(name, body="", identity=None):
    code = body.encode().ljust(-(-len(body) // 4) * 4, b"\0")
    return b"".join([text(name), text(f"void {name}()"), DT, items(DT), items(text("Param")), u32(0), items(), u32(7),
                     u32(len(code) // 4), code, u32(1, 5), u32(0), u32(1), u64(9), u32(0), u32(0), u32(0), u32(0), u32(0), u32(1),
                     identity or guid(name), u32(0), u32(0), u32(1), text("Group"), items(), items(text("Tag")), u32(*[0, 1] * 8, 0)])


def prop(name, conditional):
    tail = u32(1) + items() + items(text("Meta")) + u32(*[0] * 8) + u32(int(conditional), 1) + (u32(77, 1) if conditional else b"") + u32(0, 0)
    return text(name) + DT + u32(1, 0) + tail


def script_class(module):
    return b"".join([text("U" + module), text("UObject"), u32(3, 4), items(prop("A", True), prop("B", False), text("C") + DT + u32(0, 0, 0)),
                     items(function(module + "::Method")), u32(0), u64(1), u64(2), items(), items(), u32(1), u64(3), items(function(module + "::Default")), u32(0),
                     u32(1), text(""), text("Super"), u32(1, 0, 1), text(""), text("x"), u32(0), items(), items(text("k")), text(""), text("")])


def module(name, source):
    parts = [text(name), items(function(name + "::Run", source)), items(script_class(name)), items(text("EKind") + text("") + items(text("One")) + u32(1, 0)),
             items(text("Global") + text("") + DT + u32(1) + function(name + "::Init")), items(text("FDone") + text("") + text("") + items(DT) + u32(0) + items() + DT),
             u64(int.from_bytes(hashlib.sha256(source.encode()).digest()[:8], "little")), items(), text(""), items(), items(), text(name.replace(".", "/") + ".as")]
    key = name.encode() + b"\0"
    return u32(len(key)) + key + b"".join(parts)


def type_entry(name, owner=""):
    return text(name) + text(owner) + text("") + items()


def function_entry(name, owner=""):
    return text(name) + text(owner) + text("AActor") + u32(0, 0, 0, 0) + u64(0) + items() + DT


def global_entry(name, owner=""):
    return text(name) + text(owner) + text("") + u32(0)


def cache(scripts, ids=ORIGINAL_IDS, shift=0, only=()):
    """`scripts` maps module names to source text; `ids` are the references of this one generation, all PER_KIND of each kind."""
    maps = []
    for kind, entry, plain in (("types", type_entry, "UFont"), ("functions", function_entry, "StaticClass"), ("globals", global_entry, "PI")):
        first = [u64(ids[kind] + shift) + entry(plain)]
        rest = [u64(ids[kind] + shift + 16 * index) + entry(f"Own{index}", next(iter(scripts))) for index in range(1, PER_KIND)]
        maps.append(items(*(first if kind in only else first + rest)))
        if kind != "globals":
            maps.append(items(u32(1) + u64(ids[kind] + shift)))
    maps.append(items(text("NAME_Example")))
    maps.append(items(*[u64(ids["properties"] + index) + text(f"P{index}") + u32(1) for index in range(PER_KIND)]))
    return u32(script_cache.IDENTIFIER) + items(*[module(name, source) for name, source in scripts.items()]) + b"".join(maps)


def program(ids=ORIGINAL_IDS, link_time=1, kinds=script_cache.KINDS, unreadable=0):
    """A minimal executable whose code registers the references the way the game's does."""
    code, base = bytearray(), 0x1000
    for number, kind in enumerate(kinds):
        target = 0x100000 + number * 0x100
        for index in range(PER_KIND):
            value = ids[kind] + (index if kind == "properties" else 16 * index)
            code += b"\xba" + struct.pack("<I", value) if value < 1 << 32 else b"\x48\xba" + u64(value)
            code += b"\x48\x8d\x0d" + u32(0) + b"\xe9"
            code += struct.pack("<i", target - (base + len(code) + 4)) + b"\xcc" * 3
        for _ in range(unreadable):
            code += b"\x90\x48\x8d\x0d" + u32(0) + b"\xe9"
            code += struct.pack("<i", target - (base + len(code) + 4))
    header = bytearray(0x200)
    header[:2] = b"MZ"
    header[0x3C:0x40] = u32(0x40)
    header[0x40:0x58] = b"PE\0\0" + struct.pack("<HHIIIHH", 0x8664, 1, link_time, 0, 0, 0x70, 0x22)
    header[0x58 + 56:0x58 + 60] = u32(0x200000)
    header[0xC8:0xF0] = b".text\0\0\0" + u32(len(code), base, len(code), 0x200, 0, 0, 0, 0x60000020)
    return bytes(header + code)


@contextmanager
def few_references():
    with mock.patch.object(script_cache, "FEWEST_REGISTRATIONS", PER_KIND):
        yield


def scripts_of(game):
    root = game / "Nuts/Script"
    return {path.relative_to(root).with_suffix("").as_posix().replace("/", "."): path.read_bytes().decode() for path in sorted(root.rglob("*.as"))}


def compile_stage(stage, only=(), change=lambda scripts: scripts):
    """What the engine does with -as-generate-precompiled-data: every script it sees, the pak's before a loose one."""
    scripts = scripts_of(stage)
    paks = list((stage / "User/Saved/Paks").glob("*.pak"))
    for path in paks:
        pak = ue_assets.Pak(path)
        try:
            scripts.update({script_cache.module_name(rel): pak.read(rel).decode("utf-8-sig") for rel in pak.files if rel.endswith(".as")})
        finally:
            pak.close()
    return cache(change(dict(sorted(scripts.items()))), shift=0x5000_0000_0000, only=only)
