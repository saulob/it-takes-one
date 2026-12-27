#!/usr/bin/env python3
"""Makes the archive of a release from a folder tools/package_launcher.py put together, and checks it as an installed launcher does.

Only what app/files.txt names goes into the archive, so nothing of an installation, a build or the game can end up in it.
"""
from __future__ import annotations

import argparse
import itertools
import re
import sys
import zipfile
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import MOD_VERSION, ROOT, has_reparse_point, sha256_of  # noqa: E402
from package_launcher import EXE, FILES, PLATFORM, UPDATER  # noqa: E402

DIST = ROOT / "dist"
STAGING = ROOT / "build" / "release"
LIST = f"app/{FILES}"
UPDATE_CONFIG = ROOT / "launcher" / "src" / "update_config.cpp"
# %TEMP%\ito-update-<pid>-<time>\staging\ comes before each path while an update is prepared, and Windows stops at 260.
MAX_PATH = 160
NAME = re.compile(r"[ !#-)+-.0-9;=@-\[\]-}]+")
# As launcher/updater/update_paths.cpp protects them.
REFUSED = (".pak", ".sig", ".sav", ".log", ".dmp", ".pdb", ".pyc", ".cache", ".bak", ".tmp", ".part", ".pending", ".lock", ".corrupt")
RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", re.IGNORECASE)
PROGRAMS = (".exe", ".dll", ".pyd")
SCRIPTS = "app/mod/Script/ItTakesOne/"
APP_TYPES = (".as", ".diff", ".in", ".ini", ".json", ".png", ".py", ".txt")
PRIVATE = {
    "a personal folder": re.compile(rb"[a-z]:[\\/]+users[\\/]+[^\\/\s\"'<>|*?%$()\[\]{}]", re.IGNORECASE),
    "a credential": re.compile(rb"gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|_TOKEN\s*=\s*[\"']?[A-Za-z0-9+/_-]{24,}"),
    "a service of a test": re.compile(rb"https?://(?:127\.0\.0\.1|localhost):\d", re.IGNORECASE),
    "a debug trace": re.compile(rb"DEBUG_SAULO|renderdoc", re.IGNORECASE),
}
MAX_CONTEXT = 6  # three unchanged lines on each side of a change
STAMP = (2020, 1, 1, 0, 0, 0)


class ReleaseError(Exception):
    pass


def package_name(version: str = MOD_VERSION) -> str:
    return f"ItTakesOne-v{version}-{PLATFORM}"


def check_name(name: str) -> None:
    parts = PurePosixPath(name).parts
    if len(name) > MAX_PATH:
        raise ReleaseError(f"the path is longer than {MAX_PATH} characters: {name}")
    if "/".join(parts) != name or ".." in parts or not all(NAME.fullmatch(part) and part[-1] not in ". " and not RESERVED.fullmatch(part) for part in parts) or re.search(r"~\d", name):
        raise ReleaseError(f"an update refuses this name: {name}")
    if name not in (EXE, UPDATER) and parts[0] not in ("app", "runtime") or name.lower().endswith(REFUSED):
        raise ReleaseError(f"this file does not belong to a release: {name}")


def forms(data: bytes, program: bool):
    """The bytes as they are and, for a program, its UTF-16 text, which may start at an odd address."""
    yield data
    if program:
        for start in (0, 1):
            yield data[start:].decode("utf-16-le", "replace").encode("ascii", "replace")


def check_content(name: str, data: bytes) -> None:
    """Refuses what a listed file must not carry: private data, tests, and files of the game under another name."""
    inside_app, program = name.startswith("app/"), name.lower().endswith(PROGRAMS)
    if inside_app and not name.endswith(APP_TYPES) or name.endswith(".as") and not name.startswith(SCRIPTS):
        raise ReleaseError(f"this file does not belong to a release: {name}")
    if data[:2] == b"MZ" and not program or data[:4] in (b"MDMP", b"\xc1\x83\x2a\x9e") or data[-44:-40] == b"\xe1\x12\x6f\x5a" or data[-204:-200] == b"\xe1\x12\x6f\x5a":
        raise ReleaseError(f"a program, a crash dump or a file of the game under another name: {name}")
    if name.endswith(".diff"):
        unchanged = max((len(list(lines)) for same, lines in itertools.groupby(data.split(b"\n"), lambda line: line.startswith(b" ")) if same), default=0)
        if unchanged > MAX_CONTEXT:
            raise ReleaseError(f"{unchanged} unchanged lines of an original script in a row: {name}")
    own = str(ROOT).lower().encode("utf-8", "replace")
    for text in forms(data, program):
        what = next((what for what, pattern in PRIVATE.items() if pattern.search(text)), "")
        if not what and own in text.lower().replace(b"/", b"\\").replace(b"\\\\", b"\\"):
            what = "the folder of the project"
        if what:
            raise ReleaseError(f"{what} in {name}")


def required_files() -> list[str]:
    """What the installed launcher asks of an update, read from its own configuration."""
    body = re.search(r"required_staged_files\s*=\s*\{([^}]*)\}", UPDATE_CONFIG.read_text(encoding="utf-8"))
    if not body:
        raise ReleaseError(f"no required_staged_files in {UPDATE_CONFIG}")
    names = {"kReleaseExecutable": EXE}
    return [names.get(item, item.strip('"')) for item in (part.strip() for part in body[1].split(",")) if item]


def read_list(text: str) -> list[str]:
    names = text.splitlines()
    if not text.endswith("\n") or LIST not in names:
        raise ReleaseError(f"{LIST} is not the list of a package")
    for name in names:
        check_name(name)
    if len({name.lower() for name in names}) != len(names):
        raise ReleaseError(f"{LIST} names a file twice")
    missing = [name for name in required_files() if name not in names]
    if missing:
        raise ReleaseError(f"the release has no {', '.join(missing)}")
    return names


def build(folder: Path, out: Path, version: str = MOD_VERSION) -> Path:
    listed = folder / LIST
    if not listed.is_file():
        raise ReleaseError(f"{folder} was not made by tools/package_launcher.py")
    names = read_list(listed.read_text(encoding="ascii"))
    out.mkdir(parents=True, exist_ok=True)
    archive = out / f"{package_name(version)}.zip"
    # Beside the folder, so that nothing unfinished is ever in `out`.
    partial = folder.parent / (archive.name + ".new")
    checksum = folder.parent / (archive.name + ".sha256.new")
    try:
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as package:
            for name in sorted(names):
                source = folder / name
                if has_reparse_point(source) or not source.is_file():
                    raise ReleaseError(f"missing or a link: {source}")
                entry = zipfile.ZipInfo(name, STAMP)
                entry.compress_type = zipfile.ZIP_DEFLATED
                entry.external_attr = 0o100644 << 16
                package.writestr(entry, source.read_bytes())
        check(partial)
        checksum.write_text(f"{sha256_of(partial)}  {archive.name}\n", encoding="ascii", newline="\n")
        partial.replace(archive)
        checksum.replace(archive.with_name(archive.name + ".sha256"))
    finally:
        partial.unlink(missing_ok=True)
        checksum.unlink(missing_ok=True)
    return archive


def migrate(staging: Path = STAGING, dist: Path = DIST) -> tuple[list[str], list[str]]:
    """(moved, problems) of the archives earlier releases left in the staging folder; nothing in `dist` is ever replaced."""
    moved, problems = [], []
    for archive in sorted(staging.glob("ItTakesOne-v*-windows-x64.zip")):
        pair = [archive, archive.with_name(archive.name + ".sha256")]
        if not pair[1].is_file() or pair[1].read_text(encoding="ascii", errors="replace").split() != [sha256_of(archive), archive.name]:
            problems.append(f"does not match its checksum, left where it is: {archive.name}")
            continue
        differing = [path.name for path in pair if (dist / path.name).exists() and not ((dist / path.name).is_file() and sha256_of(dist / path.name) == sha256_of(path))]
        if differing:
            problems.append(f"a different file is already in dist, both are kept: {', '.join(differing)}")
            continue
        dist.mkdir(parents=True, exist_ok=True)
        for path in pair:
            if (dist / path.name).exists():
                path.unlink()
            else:
                path.rename(dist / path.name)
            moved.append(path.name)
    return moved, problems


def check(archive: Path) -> int:
    """The number of files: exactly the listed ones, each readable and with nothing private in it."""
    with zipfile.ZipFile(archive) as package:
        inside = package.namelist()
        if LIST not in inside:
            raise ReleaseError(f"the archive has no {LIST}")
        names = read_list(package.read(LIST).decode("ascii"))
        if sorted(inside) != sorted(names):
            raise ReleaseError(f"the archive and its list differ: {', '.join(sorted(set(inside) ^ set(names))[:5])}")
        for name in names:
            try:
                data = package.read(name)
            except zipfile.BadZipFile:
                raise ReleaseError(f"damaged in the archive: {name}") from None
            check_content(name, data)
    return len(names)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("build", help="make the archive and its checksum")
    make.add_argument("--folder", type=Path, required=True)
    make.add_argument("--out", type=Path, required=True)
    make.add_argument("--version", default=MOD_VERSION)
    verify = commands.add_parser("check", help="check an archive")
    verify.add_argument("archive", type=Path)
    commands.add_parser("migrate", help="move the archives of earlier releases from build/release to dist")
    args = parser.parse_args(argv)
    try:
        if args.command == "migrate":
            moved, problems = migrate()
            print("\n".join([f"moved to dist: {name}" for name in moved] + [f"error: {problem}" for problem in problems]))
            return 1 if problems else 0
        archive = build(args.folder, args.out, args.version) if args.command == "build" else args.archive
        count = check(archive)
    except (ReleaseError, OSError, ValueError, zipfile.BadZipFile) as error:
        print(f"error: {error}")
        return 1
    print(f"{archive} ({count} files, {archive.stat().st_size} bytes, SHA-256 {sha256_of(archive)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
