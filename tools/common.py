#!/usr/bin/env python3
"""Shared paths, hashing and fail-closed filesystem helpers for the tools."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MOD_VERSION = "0.1.0"


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def copy_file(source: Path, target: Path, on_data=None) -> str:
    """Copies content, times and attributes, and returns the SHA-256 of what was read. `on_data` gets each block's size
    and may raise to stop."""
    digest = hashlib.sha256()
    copied = 0
    with Path(source).open("rb") as reader, Path(target).open("xb") as writer:
        while chunk := reader.read(4 * 1024 * 1024):
            digest.update(chunk)
            writer.write(chunk)
            copied += len(chunk)
            if on_data is not None:
                on_data(len(chunk))
    shutil.copystat(source, target)
    if copied != os.stat(source).st_size or copied != os.stat(target).st_size:
        raise OSError(f"incomplete copy of {source}")
    return digest.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_json(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path: Path, value: object) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, indent=2, sort_keys=False) + "\n"
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)


def load_profiles() -> dict:
    return read_json(os.environ.get("ITO_PROFILES") or ROOT / "config" / "profiles.json")


def is_within(path: Path, parent: Path) -> bool:
    resolved = Path(path).resolve()
    root = Path(parent).resolve()
    return resolved != root and root in resolved.parents


def overlaps(a: Path, b: Path) -> bool:
    a, b = Path(a).resolve(), Path(b).resolve()
    return a == b or a in b.parents or b in a.parents


def has_reparse_point(path: Path) -> bool:
    current = Path(path).absolute()
    for part in [current, *current.parents]:
        if part.exists() and (part.is_symlink() or _is_junction(part)):
            return True
    return False


def _is_junction(path: Path) -> bool:
    try:
        return getattr(os.lstat(path), "st_reparse_tag", 0) == 0xA0000003  # IO_REPARSE_TAG_MOUNT_POINT; os.path.isjunction needs Python 3.12
    except OSError:
        return False


def is_link(path: Path) -> bool:
    return os.path.islink(path) or _is_junction(path)


def is_read_only(path: Path) -> bool:
    return not os.lstat(path).st_mode & stat.S_IWRITE


def _shared_read_only(path: Path) -> bool:
    return is_read_only(path) and os.lstat(path).st_nlink > 1


def unlink_own(path: Path) -> None:
    """Removes one name of a file. Windows refuses a read-only one, and that flag belongs to every hard link of the file,
    so it is cleared only on a file without another name."""
    if not os.path.islink(path) and is_read_only(path):
        if _shared_read_only(path):
            raise PermissionError(f"read-only file shared with another folder, left untouched: {path}")
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    os.unlink(path)


def remove_own_tree(folder: Path, last: str | None = None) -> None:
    """Deletes a folder the tools made; the file `last` (its marker) goes at the end, so an interrupted removal can be
    repeated. A link, a junction or a read-only file shared with another folder stops it before anything is deleted."""
    folder = Path(folder)
    for current, dirs, names in os.walk(folder):
        for name in dirs:
            if is_link(Path(current) / name):
                raise ValueError(f"refusing to remove {folder}: contains a link or junction at {Path(current) / name}")
        for name in names:
            if _shared_read_only(Path(current) / name):
                raise ValueError(f"refusing to remove {folder}: {Path(current) / name} is read-only and shared with another folder")
    for current, dirs, names in os.walk(folder, topdown=False):
        for name in names:
            if Path(current) != folder or name != last:
                unlink_own(Path(current) / name)
        for name in dirs:
            os.rmdir(Path(current) / name)
    if last is not None and (folder / last).exists():
        unlink_own(folder / last)
    os.rmdir(folder)


def assert_safe_target(path: Path, *, protected: list[Path], label: str) -> Path:
    """Canonical absolute path for a directory the tools may create or replace.

    Fails closed for empty, relative, '.', '..', drive roots, the repository and its
    ancestors, .git, .claude, reparse points and anything overlapping a protected tree.
    """
    raw = str(path) if path is not None else ""
    if not raw.strip():
        raise ValueError(f"{label}: empty path")
    candidate = Path(raw)
    if not candidate.is_absolute():
        raise ValueError(f"{label}: path must be absolute: {raw}")
    if any(part in {".", ".."} for part in candidate.parts):
        raise ValueError(f"{label}: '.' and '..' are not allowed: {raw}")
    resolved = candidate.resolve()
    if resolved == Path(resolved.anchor):
        raise ValueError(f"{label}: refusing a drive root: {resolved}")
    if any(part.lower() in {".git", ".claude"} for part in resolved.parts):
        raise ValueError(f"{label}: refusing .git/.claude: {resolved}")
    if overlaps(resolved, ROOT):
        raise ValueError(f"{label}: refusing the repository, its contents or an ancestor: {resolved}")
    if resolved in {Path.home().resolve()} or resolved in Path.home().resolve().parents:
        raise ValueError(f"{label}: refusing the home directory or an ancestor: {resolved}")
    for other in protected:
        if overlaps(resolved, other):
            raise ValueError(f"{label}: overlaps protected tree {Path(other).resolve()}: {resolved}")
    if has_reparse_point(resolved):
        raise ValueError(f"{label}: refusing a path through a link or junction: {resolved}")
    return resolved


def safe_rmtree(path: Path, temporary_root: Path) -> None:
    """Remove a directory only when it is strictly inside a temp root."""
    resolved = Path(path).resolve()
    root = Path(temporary_root).resolve()
    forbidden = {Path(resolved.anchor).resolve(), Path.cwd().resolve(), ROOT.resolve(), Path.home().resolve()}
    if resolved in forbidden or resolved.name in {".", "..", ".git", ".claude"}:
        raise ValueError(f"refusing to remove protected path: {resolved}")
    if overlaps(resolved, ROOT):
        raise ValueError(f"refusing to remove the repository or an ancestor: {resolved}")
    if root not in resolved.parents:
        raise ValueError(f"refusing to remove outside temp root: {resolved}")
    if not resolved.is_dir() or has_reparse_point(resolved):
        raise ValueError(f"not a plain directory: {resolved}")
    shutil.rmtree(resolved)
