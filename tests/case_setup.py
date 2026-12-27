"""For report ITB-NE4NAD: a case-sensitive folder on both systems, the released 0.2.0 tools, and a small replica of real game
folders that keeps the names of the files as they are on disk. The real folders are only read."""
import io
import json
import os
import subprocess
import sys
import tarfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import ROOT, common, install_profile

import game_versions
import prepare_game
import title_screen
import ue_assets

RELEASED = "v0.2.0"
HIDDEN = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
SCRIPTS = install_profile.SCRIPT_DIR
PAKS = game_versions.PAKS
PRECOMPILED = f"{SCRIPTS}/{install_profile.PRECOMPILED[0]}"
HEAD = 4096


def told_apart(folder: Path) -> bool:
    lower, upper = folder / "case-probe", folder / "CASE-PROBE"
    lower.write_bytes(b"")
    upper.write_bytes(b"")
    distinct = len(os.listdir(folder)) == 2
    lower.unlink()
    upper.unlink(missing_ok=True)
    return distinct


def sensitive(folder: Path) -> Path:
    """A new empty folder whose names differ by case, as on the Steam Deck; Windows has the property per folder."""
    folder.mkdir(parents=True)
    if sys.platform == "win32":
        subprocess.run(["fsutil.exe", "file", "setCaseSensitiveInfo", str(folder), "enable"], capture_output=True, timeout=30, stdin=subprocess.DEVNULL, **HIDDEN)
    if not told_apart(folder):
        if sys.platform != "win32":
            raise AssertionError(f"the file system of the Linux tests does not tell names apart by case: {folder}")
        raise unittest.SkipTest("Windows cannot make a case-sensitive folder here")
    return folder


def released_archive() -> bytes:
    done = subprocess.run(["git", "-C", str(ROOT), "archive", "--format=tar", RELEASED, "tools", "config", "mod"], capture_output=True, timeout=120, stdin=subprocess.DEVNULL, **HIDDEN)
    if done.returncode:
        raise unittest.SkipTest(f"the released {RELEASED} is not in this checkout")
    return done.stdout


def released(target: Path) -> Path:
    """The tools, mod and catalog of the released 0.2.0 in `target`; on Linux they come with the replicas."""
    ready, bundle = os.environ.get("ITO_ITB_RELEASE"), os.environ.get("ITO_ITB_BUNDLE")
    if ready:
        return Path(ready)
    if bundle:
        with tarfile.open(bundle) as archive:
            archive.extractall(target, members=[member for member in archive.getmembers() if member.name.startswith("release/")], filter="data")
        return target / "release"
    with tarfile.open(fileobj=io.BytesIO(released_archive())) as archive:
        archive.extractall(target, filter="data")
    return target


# ---------------------------------------------------------------------------------------------------------------- replica

class Recorded:
    """The ranges of a file that the installer reads."""

    def __init__(self, path, ranges: list):
        self.handle, self.ranges = open(path, "rb"), ranges

    def read(self, size=-1):
        offset = self.handle.tell()
        data = self.handle.read(size)
        self.ranges.append((offset, data))
        return data

    def __getattr__(self, name):
        return getattr(self.handle, name)

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.handle.close()


def pak_ranges(game: Path) -> dict[str, list]:
    found: dict[str, list] = {}

    def recording(path, *_args, **_kwargs):
        return Recorded(path, found.setdefault(Path(path).name, []))

    with mock.patch.object(ue_assets, "open", recording, create=True), mock.patch.object(game_versions, "open", recording, create=True):
        game_versions.pak_key(game)
        title_screen.textures(game, prepare_game.MOD, prepare_game.load_manifest())
    return found


def script_files(game: Path) -> list[str]:
    """As the directory entries spell them, never as a catalog or an import does."""
    found = []
    for folder, _dirs, names in os.walk(game / SCRIPTS):
        found += [(Path(folder) / name).relative_to(game).as_posix() for name in names if name.endswith(".as") or name.startswith("Binds.")]
    return sorted(found)


def add(archive: tarfile.TarFile, name: str, data: bytes) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    archive.addfile(info, io.BytesIO(data))


def pack(games: list[Path], out: Path) -> None:
    """One archive with every file of the replicas once, so that the Linux side reads it in one go instead of thousands of files
    through the mount of a Windows drive."""
    stored: set[str] = set()
    described = []
    with tarfile.open(out, "w") as archive:
        def blob(data: bytes) -> str:
            digest = common.sha256_bytes(data)
            if digest not in stored:
                stored.add(digest)
                add(archive, f"blobs/{digest}", data)
            return digest

        for game in games:
            whole = script_files(game) + [rel for rel in (game_versions.EA_METADATA,) if (game / rel).is_file()]
            with open(game / install_profile.EXE, "rb") as handle:
                head = handle.read(HEAD)
            sparse = {install_profile.EXE: [(game / install_profile.EXE).stat().st_size, [[0, blob(head)]]]}
            if (game / PRECOMPILED).is_file():
                sparse[PRECOMPILED] = [(game / PRECOMPILED).stat().st_size, []]
            ranges = pak_ranges(game)
            for path in sorted((game / PAKS).glob("*.pak")):
                sparse[f"{PAKS}/{path.name}"] = [path.stat().st_size, [[offset, blob(data)] for offset, data in ranges.get(path.name, [])]]
            described.append({"profile": install_profile.detect(game)["profile"], "steam_buildid": install_profile.steam_buildid(game),
                              "files": {rel: blob((game / rel).read_bytes()) for rel in whole}, "sparse": sparse})
        add(archive, "replicas.json", json.dumps(described).encode())
        with tarfile.open(fileobj=io.BytesIO(released_archive())) as release:
            for member in release.getmembers():
                if member.isfile():
                    add(archive, f"release/{member.name}", release.extractfile(member).read())


def steam_library(library: Path, buildid: str) -> None:
    """What Steam writes beside an installed game."""
    (library / "steamapps").mkdir(parents=True, exist_ok=True)
    (library / "steamapps/libraryfolders.vdf").write_text(f'"libraryfolders"\n{{\n\t"0"\n\t{{\n\t\t"path"\t\t"{library}"\n\t}}\n}}\n', encoding="utf-8")
    (library / "steamapps/appmanifest_1426210.acf").write_text(
        f'"AppState"\n{{\n\t"appid"\t\t"1426210"\n\t"installdir"\t\t"ItTakesTwo"\n\t"StateFlags"\t\t"4"\n\t"buildid"\t\t"{buildid}"\n}}\n', encoding="utf-8")


def unpack(bundle: Path, target: Path) -> list[Path]:
    """The game folders on the case-sensitive file system of `target`; a Steam version lies in a Steam library."""
    if not told_apart(target):
        raise AssertionError(f"the file system of the replicas does not tell names apart by case: {target}")
    with tarfile.open(bundle) as archive:
        archive.extractall(target / "unpacked", filter="data")
    unpacked = target / "unpacked"
    games = []
    for number, item in enumerate(json.loads((unpacked / "replicas.json").read_bytes())):
        if item["steam_buildid"]:
            library = target / "home/player/.local/share/Steam"
            game = library / "steamapps/common/ItTakesTwo"
            steam_library(library, item["steam_buildid"])
        else:
            game = target / f"games/{number}/It Takes Two"
        for rel, digest in item["files"].items():
            (game / rel).parent.mkdir(parents=True, exist_ok=True)
            os.link(unpacked / "blobs" / digest, game / rel)
        for rel, (size, parts) in item["sparse"].items():
            (game / rel).parent.mkdir(parents=True, exist_ok=True)
            with open(game / rel, "wb") as handle:
                handle.truncate(size)
                for offset, digest in parts:
                    handle.seek(offset)
                    handle.write((unpacked / "blobs" / digest).read_bytes())
        games.append(game)
    return games
