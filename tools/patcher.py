#!/usr/bin/env python3
"""Strict unified-diff application for the game's AngelScript files.

Patches are stored with LF line endings; game scripts use CRLF. A hunk applies only at its
recorded position with exact context. An original no patch was recorded for gets one only where each
hunk's lines stand at a single place; anything else is reported instead of guessed.
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

HUNK_HEADER = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


class PatchError(Exception):
    pass


@dataclass
class Hunk:
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    lines: list[str] = field(default_factory=list)

    @property
    def removed(self) -> list[str]:
        return [line[1:] for line in self.lines if line[:1] == "-"]

    @property
    def added(self) -> list[str]:
        return [line[1:] for line in self.lines if line[:1] == "+"]


def decode_script(data: bytes) -> tuple[str, str]:
    """Text with LF endings and the newline style found."""
    text = data.decode("utf-8")
    if text.startswith("﻿"):
        raise PatchError("byte order mark is not supported")
    newline = "\r\n" if "\r\n" in text else "\n"
    return text.replace("\r\n", "\n"), newline


def encode_script(text: str, newline: str) -> bytes:
    return text.replace("\n", newline).encode("utf-8")


def make_diff(original: str, patched: str, path: str) -> str:
    lines = difflib.unified_diff(
        original.splitlines(keepends=True), patched.splitlines(keepends=True),
        fromfile=f"a/{path}", tofile=f"b/{path}", n=3)
    return "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in lines)


def for_original(entry: dict, digest: str) -> dict:
    """The form of a manifest entry made for the original with this SHA-256; the entry itself when no variant is."""
    return next(({**entry, **variant} for variant in entry.get("variants", ()) if variant["original_sha256"] == digest), entry)


def parse(diff: str) -> list[Hunk]:
    hunks: list[Hunk] = []
    current: Hunk | None = None
    for raw in diff.split("\n"):
        if raw.startswith(("--- ", "+++ ")) and current is None:
            continue
        match = HUNK_HEADER.match(raw)
        if match:
            old_start, old_count, new_start, new_count = match.groups()
            current = Hunk(int(old_start), int(old_count or 1), int(new_start), int(new_count or 1))
            hunks.append(current)
            continue
        if current is None:
            if raw.strip():
                raise PatchError(f"unexpected line before the first hunk: {raw!r}")
            continue
        if raw.startswith("\\"):
            current.lines.append(raw)
        elif raw[:1] in {" ", "-", "+"}:
            current.lines.append(raw)
        elif raw == "":
            continue
        else:
            raise PatchError(f"malformed hunk line: {raw!r}")
    for hunk in hunks:
        old = sum(1 for line in hunk.lines if line[:1] in {" ", "-"})
        new = sum(1 for line in hunk.lines if line[:1] in {" ", "+"})
        if old != hunk.old_count or new != hunk.new_count:
            raise PatchError(f"hunk at -{hunk.old_start} has {old}/{new} lines, header says {hunk.old_count}/{hunk.new_count}")
    if not hunks:
        raise PatchError("patch has no hunks")
    return hunks


def _places(source: list[str], old: list[str]) -> list[int]:
    return [at for at, line in enumerate(source[:len(source) - len(old) + 1]) if line == old[0] and source[at:at + len(old)] == old]


def _nearest(source: list[str], old: list[str], expected: int) -> str:
    """The first line that is not where the hunk needs it, after the longest start of its lines the file has."""
    starts = [at for at, line in enumerate(source) if line == old[0]]
    if not starts:
        return f"expected {old[0]!r} near line {expected}, which the file does not have"

    def length(at: int) -> int:
        return next((count for count, line in enumerate(old) if at + count >= len(source) or source[at + count] != line), len(old))

    best = max(starts, key=lambda at: (length(at), -abs(at + 1 - expected)))
    count = length(best)
    found = source[best + count] if best + count < len(source) else "<end of file>"
    return f"expected {old[count]!r} at line {best + count + 1}, found {found!r}"


def relocate(text: str, diff: str) -> tuple[str, int]:
    """(patched text, hunks that moved) for an original the patch was not made from. Every hunk needs exactly one place that has all
    of its old lines, in the recorded order."""
    source = [line.rstrip("\n") for line in text.splitlines(keepends=True)]
    hunks, moved, cursor = parse(diff), 0, 0
    for index, hunk in enumerate(hunks):
        old = [line[1:] for line in hunk.lines if line[:1] in {" ", "-"}]
        places = _places(source, old) if old else []
        if not old or len(places) > 1:
            raise PatchError(f"hunk {index + 1} is ambiguous: its lines stand at {len(places)} places")
        if not places:
            raise PatchError(f"hunk {index + 1} has no place: {_nearest(source, old, hunk.old_start)}")
        if places[0] < cursor:
            raise PatchError(f"hunk {index + 1} stands before the previous one")
        cursor = places[0] + len(old)
        moved += hunk.old_start != places[0] + 1
        hunk.old_start = places[0] + 1
    return _apply(text, hunks), moved


def apply(text: str, diff: str) -> str:
    """Apply to LF text; raises PatchError unless every hunk matches exactly where recorded."""
    return _apply(text, parse(diff))


def _apply(text: str, hunks: list[Hunk]) -> str:
    source = text.splitlines(keepends=True)
    output: list[str] = []
    cursor = 0
    for index, hunk in enumerate(hunks):
        start = hunk.old_start - 1 if hunk.old_count else hunk.old_start
        if start < cursor:
            raise PatchError(f"hunk {index + 1} overlaps the previous one")
        output.extend(source[cursor:start])
        position = start
        pending_no_newline = False
        for line in hunk.lines:
            tag, body = line[:1], line[1:]
            if tag == "\\":
                if output and output[-1].endswith("\n") and pending_no_newline:
                    output[-1] = output[-1][:-1]
                continue
            pending_no_newline = tag in {" ", "+"}
            if tag in {" ", "-"}:
                if position >= len(source) or source[position].rstrip("\n") != body:
                    found = source[position].rstrip("\n") if position < len(source) else "<end of file>"
                    raise PatchError(f"hunk {index + 1} does not match line {position + 1}: expected {body!r}, found {found!r}")
                if tag == " ":
                    output.append(source[position])
                position += 1
            else:
                output.append(body + "\n")
        cursor = position
    output.extend(source[cursor:])
    return "".join(output)


def is_extension_only(diff: str) -> list[str]:
    """Removed lines whose statement does not survive inside an added line of the same hunk."""
    problems = []
    for hunk in parse(diff):
        added = [line.strip() for line in hunk.added]
        for removed in hunk.removed:
            statement = removed.strip().rstrip(";").strip()
            if statement.startswith("if (") and statement.endswith(")"):
                statement = statement[4:-1].strip()
            if statement and not any(statement in line for line in added):
                problems.append(removed.strip())
    return problems
