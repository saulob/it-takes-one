#!/usr/bin/env python3
"""Summarizes the UE crash folders written during a game session (read-only).

The shipping build writes no log file; its crash reporter keeps the fatal error text in
CrashContext.runtime-xml, which is the only engine-side diagnostic available.
"""
from __future__ import annotations

import argparse
import re
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

FIELDS = ("CrashType", "ErrorMessage", "SecondsSinceStart", "CommandLine", "EngineVersion", "BuildVersion")
CONTEXT = "CrashContext.runtime-xml"
MINIDUMP = "UE4Minidump.dmp"
FRAMES = 12
FRAME = re.compile(r"^\s*(\S+)\s+0x[0-9a-fA-F]+\s*\+\s*([0-9a-fA-F]+)\s*$")
EXCEPTION_STREAM = 6
MODULE_STREAM = 4
ACCESS = {0: "reading", 1: "writing", 8: "executing"}


def summarize(folder: Path) -> dict[str, str]:
    context = Path(folder) / CONTEXT
    if not context.is_file():
        return {}
    root = ET.parse(context).getroot()
    properties = root.find("RuntimeProperties")
    summary = {}
    for name in FIELDS:
        element = properties.find(name) if properties is not None else None
        if element is not None and (element.text or "").strip():
            summary[name] = " ".join((element.text or "").split())
    return summary


def frames(folder: Path, limit: int = FRAMES) -> list[str]:
    """The crashing thread's frames as module+RVA, which stay valid across ASLR and match a disassembly of the same exe."""
    context = Path(folder) / CONTEXT
    if not context.is_file():
        return []
    element = ET.parse(context).getroot().find("RuntimeProperties/PCallStack")
    found = []
    for line in (element.text or "").splitlines() if element is not None else []:
        match = FRAME.match(line)
        if match:
            found.append(f"{match.group(1)}+0x{int(match.group(2), 16):x}")
    return found[:limit]


def fault(dump: Path) -> dict[str, str] | None:
    """The faulting instruction as module+RVA and the access of an access violation, from the minidump's exception stream."""
    try:
        data = Path(dump).read_bytes()
        if data[:4] != b"MDMP":
            return None
        count, directory = struct.unpack_from("<II", data, 8)
        streams = {}
        for index in range(count):
            kind, _size, offset = struct.unpack_from("<III", data, directory + 12 * index)
            streams.setdefault(kind, offset)
        if EXCEPTION_STREAM not in streams or MODULE_STREAM not in streams:
            return None
        record = streams[EXCEPTION_STREAM] + 8
        code, _flags, _nested, address, parameters = struct.unpack_from("<IIQQI", data, record)
        info = struct.unpack_from(f"<{min(parameters, 15)}Q", data, record + 32)
        found = {"code": f"0x{code:08x}", "instruction": f"0x{address:x}"}
        modules = streams[MODULE_STREAM]
        for index in range(struct.unpack_from("<I", data, modules)[0]):
            base, size, _sum, _stamp, name_at = struct.unpack_from("<QIIII", data, modules + 4 + 108 * index)
            if base <= address < base + size:
                length = struct.unpack_from("<I", data, name_at)[0]
                name = data[name_at + 4:name_at + 4 + length].decode("utf-16-le").replace("\\", "/").rsplit("/", 1)[-1]
                found["instruction"] = f"{name.rsplit('.', 1)[0]}+0x{address - base:x}"
                break
        if code == 0xC0000005 and len(info) >= 2:
            found["access"] = ACCESS.get(info[0], f"access {info[0]}")
            found["address"] = f"0x{info[1]:016x}"
        return found
    except (OSError, struct.error, UnicodeDecodeError):
        return None


def is_gameplay_crash(summary: dict[str, str]) -> bool:
    """A native fault (not an assert or fatal error) after start-up: a crash during play, not a script compile failure."""
    return summary.get("CrashType") == "Crash" and "EXCEPTION_" in summary.get("ErrorMessage", "")


def describe(folder: Path, summary: dict[str, str]) -> list[str]:
    lines = []
    if is_gameplay_crash(summary):
        seconds = summary.get("SecondsSinceStart", "?")
        lines.append(f"gameplay crash: native fault {seconds} s after start, not a compile error; the mod events just before it show what ran")
    dump = Path(folder) / MINIDUMP
    if dump.is_file():
        lines.append(f"minidump: {dump} ({dump.stat().st_size} bytes, thread stacks only; read it, never move or edit it)")
        found = fault(dump)
        if found and "address" in found:
            lines.append(f"fault: {found['access']} {found['address']} at {found['instruction']}")
    lines += [f"frame {index}: {frame}" for index, frame in enumerate(frames(folder))]
    return lines


def new_folders(crash_root: Path, known: set[str]) -> list[Path]:
    root = Path(crash_root)
    if not root.is_dir():
        return []
    return sorted(p for p in root.iterdir() if p.is_dir() and p.name not in known)


def format_lines(folder: Path, summary: dict[str, str]) -> list[str]:
    lines = [f"[crash] {folder}"]
    lines += [f"[crash] {name}: {value}" for name, value in summary.items()]
    lines += [f"[crash] {line}" for line in describe(folder, summary)]
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("crash_root", type=Path)
    parser.add_argument("--known", nargs="*", default=[], help="crash folder names that existed before the session")
    args = parser.parse_args(argv)
    found = 0
    for folder in new_folders(args.crash_root, set(args.known)):
        summary = summarize(folder)
        if summary:
            found += 1
            print("\n".join(format_lines(folder, summary)))
    return 0 if found else 1


if __name__ == "__main__":
    sys.exit(main())
