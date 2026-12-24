#!/usr/bin/env python3
"""Persistent cache for what the API checker derives from the original scripts.

Every entry is stored with its full key and used only when the key matches exactly. Keys hash the checker's own
sources and everything the derivation reads; a missing, stale or unreadable entry is simply rebuilt. Entries are
grouped by game folder: a group whose folder no longer exists (a test install) is dropped, and each kind keeps its
newest few entries per group. ITO_CACHE moves the folder (default %LOCALAPPDATA%\\ItTakesOne\\cache\\api_check);
ITO_CACHE=off disables it.
"""
from __future__ import annotations

import functools
import hashlib
import json
import os
import pickle
import sys
from pathlib import Path

VERSION = 1
SOURCES = ("api_check.py", "api_model.py", "call_check.py", "type_check.py", "script_lint.py", "check_cache.py")
KEEP = 6
INDEX = "groups.json"
_memory: dict[tuple[str, str], bytes] = {}


def folder() -> Path | None:
    value = os.environ.get("ITO_CACHE", "")
    if value.lower() == "off":
        return None
    if value:
        root = Path(value)
    elif os.environ.get("LOCALAPPDATA"):
        root = Path(os.environ["LOCALAPPDATA"]) / "ItTakesOne" / "cache" / "api_check"
    else:
        return None
    root = root.resolve()
    repository = Path(__file__).resolve().parents[1]
    if root == repository or repository in root.parents or root in repository.parents or root == Path(root.anchor):
        return None
    return root


@functools.lru_cache(maxsize=1)
def checker() -> str:
    digest = hashlib.sha256(f"{VERSION} {sys.version_info[0]}.{sys.version_info[1]}\n".encode())
    here = Path(__file__).resolve().parent
    for name in SOURCES:
        digest.update(hashlib.sha256((here / name).read_bytes()).digest())
    return digest.hexdigest()


def key(*parts: str | bytes) -> str:
    digest = hashlib.sha256(checker().encode())
    for part in parts:
        digest.update(part if isinstance(part, bytes) else part.encode("utf-8", "surrogatepass"))
        digest.update(b"\0")
    return digest.hexdigest()


def text_digest(texts: dict[str, str]) -> str:
    digest = hashlib.sha256()
    for rel in sorted(texts):
        digest.update(rel.encode())
        digest.update(b"\0")
        digest.update(hashlib.sha256(texts[rel].encode("utf-8", "surrogatepass")).digest())
    return digest.hexdigest()


def group_of(game: Path) -> str:
    return hashlib.sha256(str(Path(game).resolve()).lower().encode()).hexdigest()[:12]


def _path(root: Path, kind: str, game: Path, value_key: str) -> Path:
    return root / f"{kind}-{group_of(game)}-{value_key[:40]}.pickle"


def load(kind: str, value_key: str, game: Path):
    """A fresh copy of the stored value, or None."""
    root = folder()
    if root is None:
        return None
    path = _path(root, kind, game, value_key)
    data = _memory.get((str(path), value_key))
    if data is None:
        try:
            data = path.read_bytes()
        except OSError:
            return None
    try:
        stored_key, value = pickle.loads(data)
    except Exception:  # noqa: BLE001 - any unreadable entry is a miss
        return None
    if stored_key != value_key:
        return None
    _memory[(str(path), value_key)] = data
    return value


def store(kind: str, value_key: str, game: Path, value) -> None:
    root = folder()
    if root is None:
        return
    data = pickle.dumps((value_key, value), protocol=pickle.HIGHEST_PROTOCOL)
    path = _path(root, kind, game, value_key)
    _memory[(str(path), value_key)] = data
    try:
        root.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        temporary.write_bytes(data)
        os.replace(temporary, path)
        _prune(root, kind, game, path)
    except OSError:
        pass


def _prune(root: Path, kind: str, game: Path, current: Path) -> None:
    index_path = root / INDEX
    try:
        groups = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        groups = {}
    groups[group_of(game)] = str(Path(game).resolve())
    for group, location in list(groups.items()):
        if not Path(location).is_dir():
            for entry in root.glob(f"*-{group}-*.pickle"):
                entry.unlink()
            del groups[group]
    others = [p for p in root.glob(f"{kind}-{group_of(game)}-*.pickle") if p.name != current.name]
    for entry in sorted(others, key=lambda p: p.stat().st_mtime_ns, reverse=True)[KEEP - 1:]:
        entry.unlink()
    temporary = index_path.with_name(f"{INDEX}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(groups, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(temporary, index_path)
