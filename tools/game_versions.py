"""Tells which It Takes Two version a folder holds and whether the mod's patches fit it. The folder is only read.

Three separate steps, each reading only what it needs: `structure` looks at names and sizes, `identify` reads the native bindings, and
`examine` patches the originals the mod changes, which is also what an installation uses.
"""
from __future__ import annotations

import ctypes
import datetime
import os
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import api_surface  # noqa: E402
import install_profile  # noqa: E402
import prepare_game as pg  # noqa: E402
from common import read_json, sha256_bytes  # noqa: E402
from install_profile import BINDS, EXE, SCRIPT_DIR  # noqa: E402

RULES = 6  # written in every diagnostic, so that a log says which checks it comes from
PAKS = "Nuts/Content/Paks"
INNER_FOLDERS = 4
EA_METADATA = "__Installer/installerdata.xml"
PAK_FOOTER = 221  # UE 4.26: ends with the offset, size and SHA-1 of the pak's table of contents
INVENTORY = ("", pg.EXE_DIR, SCRIPT_DIR, PAKS)
INVENTORY_LINES = 80


# ------------------------------------------------------------------------------------------------------------- structure

def locate(folder: Path) -> Path:
    """The game folder, also when a folder inside it was chosen."""
    folder = Path(folder)
    for candidate in [folder, *list(folder.parents)[:INNER_FOLDERS]]:
        if (candidate / EXE).is_file():
            return candidate
    return folder


def rejected(game: Path, kind: str, reason: str, *problems: str) -> dict:
    return {"game": str(game), "kind": kind, "reason": reason, "problems": list(problems)}


def missing_parts(game: Path) -> list[str]:
    """The parts without which a folder is no installed game."""
    missing = [] if (game / EXE).is_file() else [EXE]
    if not (game / SCRIPT_DIR).is_dir():
        missing.append(SCRIPT_DIR)
    elif not (game / BINDS).is_file():
        missing.append(BINDS)
    if not any(path.stat().st_size for path in (game / PAKS).glob("*.pak")):
        missing.append(f"{PAKS}/*.pak")
    return missing


def in_other_case(game: Path) -> str:
    """The first part of the way to the executable that is there under a name in another case, which only Windows takes for the same."""
    folder = game
    for part in Path(EXE).parts:
        if not (folder / part).exists():
            names = [name for name in os.listdir(folder) if name.lower() == part.lower()] if folder.is_dir() else []
            return f"{names[0]} instead of {part}" if names else ""
        folder /= part
    return ""


def structure(game: Path) -> dict | None:
    """Why the folder cannot be a complete copy of the game, or None. No file is opened."""
    if not game.is_dir():
        return rejected(game, "not_game", "The folder does not exist.")
    absent = [f"missing {rel}" for rel in missing_parts(game)]
    if not (game / EXE).is_file():
        if other := in_other_case(game):
            return rejected(game, "incomplete", "The files of this copy have names in another case, which Linux does not take for the game's. Copy the game again.", f"found {other}")
        if not (game / "Nuts").is_dir():
            with os.scandir(game) as entries:
                empty = next(entries, None) is None
            return rejected(game, "not_game", "The folder is empty." if empty else "Game executable not found.", *absent)
        binaries = game / pg.EXE_DIR
        others = sorted(path.name for path in binaries.glob("*.exe")) if binaries.is_dir() else []
        return rejected(game, "incomplete", "Game executable not found.", *absent, *[f"other executable: {name}" for name in others])
    if pg.read_marker(game) is not None or (game / pg.MOD_SCRIPT_DIR).exists() or any((game / rel).exists() for rel in pg.MOD_PAKS):
        return rejected(game, "mod_folder", "This folder already contains the mod. Choose the original game folder.")
    if absent:
        return rejected(game, "incomplete", "Required game files are missing.", *absent)
    return None


# -------------------------------------------------------------------------------------------------------- identification

def ea_version(game: Path) -> str:
    """What the EA installer's own metadata calls this version; a name only."""
    try:
        with open(game / EA_METADATA, "rb") as handle:
            match = re.search(rb'<gameVersion\s+version="([\d.]{1,32})"', handle.read(64 * 1024))
    except OSError:
        return ""
    return match[1].decode() if match else ""


def linked(path: Path) -> str:
    """When the executable was linked, as its header says (UTC); it names a build and proves nothing about the file."""
    try:
        with open(path, "rb") as handle:
            head = handle.read(4096)
        offset = struct.unpack_from("<I", head, 60)[0]
        if head[:2] != b"MZ" or head[offset:offset + 4] != b"PE\0\0":
            return ""
        stamp = struct.unpack_from("<I", head, offset + 8)[0]
    except (OSError, struct.error):
        return ""
    return datetime.datetime.fromtimestamp(stamp, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def file_version(path: Path) -> str:
    """The version resource of an executable, without running it."""
    if sys.platform != "win32":
        return ""
    library = ctypes.WinDLL("version")
    size = library.GetFileVersionInfoSizeW(str(path), None)
    data = ctypes.create_string_buffer(size)
    value, length = ctypes.c_void_p(), ctypes.c_uint()
    if not size or not library.GetFileVersionInfoW(str(path), 0, size, data) or \
            not library.VerQueryValueW(data, "\\", ctypes.byref(value), ctypes.byref(length)) or length.value < 52:
        return ""
    numbers = struct.unpack("<13I", ctypes.string_at(value.value, 52))
    return ".".join(str(part) for number in numbers[2:4] for part in (number >> 16, number & 0xFFFF))


def pak_key(game: Path) -> str:
    """Identity of the game's content: the names, sizes and closing records of its paks. The paks themselves are not read."""
    parts = []
    for path in sorted((game / PAKS).glob("*.pak")):
        size = path.stat().st_size
        with open(path, "rb") as handle:
            handle.seek(max(size - PAK_FOOTER, 0))
            parts += [path.name, str(size), sha256_bytes(handle.read())]
    return sha256_bytes("\0".join(parts).encode())


def identify(game: Path) -> dict:
    """The version of a complete copy, from its native bindings and the names its platform gives it."""
    profiles = pg.load_profiles()
    found = install_profile.detect(game, profiles)
    profile = next((profile for profile in profiles["profiles"] if profile["id"] == found["profile"]), {})
    build, ea, date = found["steam_buildid"], ea_version(game), linked(game / EXE)
    digest = found["binds_sha256"][:12]
    label = f"Steam build {build}" if build else profile.get("label") or (f"Version {ea}" if ea else f"Version of {date[:10]}" if date else "Unknown version")
    return {"game": str(game), "known": bool(profile), "profile": found["profile"] or f"unknown-{digest}", "version": label,
            "steam_buildid": build, "ea_version": ea, "exe_linked": date, "exe_version": file_version(game / EXE), "exe_size": (game / EXE).stat().st_size,
            "fingerprints": found["fingerprints"]}


# --------------------------------------------------------------------------------------------------------- compatibility

def absent_original(game: Path, rel: str) -> tuple[str, str, str]:
    """Why a script to patch is not at its path; only a case-sensitive folder can hold it under another one."""
    try:
        other = api_surface.locate_script(game, rel)
    except api_surface.AmbiguousScript as error:
        return "ambiguous", rel, ", ".join(error.paths)
    return ("case", rel, other.relative_to(game).as_posix()) if other else ("missing", rel, "")


def examine(game: Path, identity: dict, kept: dict[str, tuple[bytes, str]] | None = None) -> tuple[dict[str, bytes], dict]:
    """(patched scripts, report). The report's `problems` name each part of the mod that needs a change for this version. `kept`: see
    prepare_game.patch_all."""
    files, patches = pg.patch_all(game, pg.load_manifest(), kept)
    surface = read_json(api_surface.SURFACE)
    missing, changed = api_surface.differences(surface, game / BINDS)
    report = {**identity, "patches": patches, "apis": {"missing": missing, "changed": changed}}
    report["scripts_changed"], troubles, report["scripts_renamed"] = api_surface.check_scripts(surface, game)
    report["script_troubles"] = troubles
    report["patches_gone"] = [absent_original(game, line.split(":", 1)[0]) for line in patches["failed"] if line.endswith(": the original script is missing")]
    report["scripts_renamed"] += [f"{rel} is {other}" for kind, rel, other in report["patches_gone"] if kind == "case"]
    report["scripts_missing"] = [api_surface.trouble_name(trouble) for trouble in troubles]
    report["problems"] = [*[f"patch does not fit: {line}" for line in patches["failed"]], *[f"API is missing: {name}" for name in report["apis"]["missing"]],
                          *[f"API changed: {line}" for line in report["apis"]["changed"]], *[api_surface.trouble_line(trouble) for trouble in troubles]]
    report["compatible"] = not report["problems"]
    return files, report


FILE_TROUBLES = {"missing": "is missing from the game folder. Verify the game files, then try again.",
                 "case": "is in the game folder only under a name in another case. Verify the game files, then try again.",
                 "ambiguous": "is in the game folder more than once, under names that differ only in case. Remove the extra copy.",
                 "unreadable": "could not be read. Check the permissions of the game folder."}


def reason(report: dict) -> str:
    """The first part that needs an adaptation, for the player; the log has all of them."""
    if report["compatible"]:
        return ""
    patches, apis, troubles, gone = report["patches"]["failed"], report["apis"], report["script_troubles"], report["patches_gone"]
    if len(gone) == len(patches) and not apis["missing"] and not apis["changed"] and all(kind in FILE_TROUBLES for kind, _rel, _detail in [*gone, *troubles]):
        kind, rel, _detail = [*gone, *troubles][0]
        return f"{rel.rsplit('/', 1)[-1]} {FILE_TROUBLES[kind]}"
    names = [line.split(":", 1)[0].rsplit("/", 1)[-1] for line in [*patches, *[rel for _kind, rel, _detail in troubles]]] + [line.split(":", 1)[0] for line in [*apis["missing"], *apis["changed"]]]
    names = list(dict.fromkeys(names))
    return f"{names[0]}{f' and {len(names) - 1} more' if len(names) > 1 else ''} changed in this version of the game."


def inspect(folder: Path) -> dict:
    """The whole answer for one folder, as an installation would find it, without installing."""
    game = Path(os.path.realpath(locate(folder)))
    unusable = structure(game)
    if unusable:
        return {**unusable, "compatible": False, "profile": None, "version": ""}
    identity = identify(game)
    _files, report = examine(game, identity)
    content = [identity["fingerprints"][BINDS], pak_key(game), report["patches"]["originals"]]
    return {**report, "kind": "ok" if report["compatible"] else "unknown", "reason": reason(report), "content": sha256_bytes("\0".join(content).encode())}


# ------------------------------------------------------------------------------------------------------------------ logs

def inventory(game: Path) -> list[str]:
    """Names and sizes of the files beside the executable, the scripts' caches and the paks; no content."""
    lines = []
    for rel in INVENTORY:
        folder = game / rel
        for path in sorted(folder.iterdir()) if folder.is_dir() else []:
            if path.is_file():
                lines.append(f"{path.relative_to(game).as_posix()}: {path.stat().st_size} bytes")
            elif not rel:
                lines.append(f"{path.name}/")
    return lines[:INVENTORY_LINES]


def identity_lines(identity: dict) -> list[str]:
    return [f"version: {identity['version']}, profile {identity['profile']}, chosen by {BINDS} sha256 {identity['fingerprints'][BINDS]}"
            f"{'' if identity['known'] else ', which no known version has'}",
            f"Steam build: {identity['steam_buildid'] or 'none'}, EA version: {identity['ea_version'] or 'none'}",
            f"{EXE}: {identity['exe_size']} bytes, version {identity['exe_version'] or 'unknown'}, linked {identity['exe_linked'] or 'unknown'}"]


def report_lines(report: dict) -> list[str]:
    patches = report["patches"]
    return [f"patches: {patches['total']} total, {patches['applied']} applied, {patches['reused']} of them already made, {len(patches['variants'])} in the form for another version, "
            f"{len(patches['adapted'])} placed by context, {len(patches['failed'])} refused",
            *[f"patch form: {line}" for line in patches["variants"]], *[f"patch placed: {line}" for line in patches["adapted"]],
            *[f"original script differs from every known version: {rel}" for rel in report["scripts_changed"]],
            *[f"original script under a name in another case: {line}" for line in report["scripts_renamed"]], *report["problems"]]


def diagnostic(report: dict) -> str:
    """What a developer needs to support this version: no account, no user name, only names, sizes and the lines a patch looked for."""
    lines = ["It Takes One - game version diagnostic", f"mod version: {pg.MOD_VERSION}, compatibility rules: {RULES}",
             f"result: {'compatible' if report['compatible'] else 'needs an adaptation'}", *identity_lines(report), *report_lines(report), "", "files:", *inventory(Path(report["game"]))]
    return "\r\n".join(lines) + "\r\n"
