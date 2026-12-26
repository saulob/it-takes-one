"""The mod as one pak in the player's own Saved folder, over an original game that is only read.

The engine mounts <user folder>/Saved/Paks, and a `_P` pak comes before a loose file of the same path, so the pak holds only the
patched scripts, the mod's own ones, its input mappings, the title screen's logo and, as they are, the game's other scripts: the engine
reads every script at each start, and one file is read many times faster than thousands of small ones.
"""
from __future__ import annotations

import json
import os
import re
import struct
import sys
import time
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_versions  # noqa: E402
import mechanism_catalog  # noqa: E402
import patcher  # noqa: E402
import prepare_game as pg  # noqa: E402
import processes  # noqa: E402
import progress  # noqa: E402
import script_cache  # noqa: E402
import title_screen  # noqa: E402
import ue_assets  # noqa: E402
from common import MOD_VERSION, ROOT, is_link, read_json, sha256_bytes, sha256_of, write_json  # noqa: E402
from install_profile import BINDS, EXE, EXIT_INCOMPATIBLE, PRECOMPILED, SCRIPT_DIR  # noqa: E402

PAK_NAME = Path(pg.INPUT_PAK).name
LEGACY_PAK_NAME = Path(pg.LEGACY_PAK).name
PAK_FOLDER = "Nuts/Content/Paks"
SCHEMA = 1
# Without it the engine would load the original's precompiled scripts and never look at the patched sources.
LAUNCH_ARGUMENTS = ("-as-ignore-precompiled-data",)
WORK_MARKER = ".ito_work"
REMOVED = "removed"  # from here on an interrupted removal is finished instead of undone
CHUNK = 256 * 1024
SCRIPT_SOURCES = ("Script", "templates", "patches", "variants", "catalogs")  # of mod/
# What turns mod/ into the pak.
MAKERS = ("overlay.py", "patcher.py", "prepare_game.py", "title_screen.py", "ue_assets.py", "ue_kismet.py", "mechanism_catalog.py", "game_versions.py")
ORIGINAL_CACHE = f"{SCRIPT_DIR}/{PRECOMPILED[0]}"  # made from the scripts, so an update of any of them changes it


def mod_digest() -> str:
    """Identity of the mod files this copy of the tools carries; the packaged launcher has it written down."""
    try:
        written = read_json(ROOT / "config" / "mod.json").get("digest")
    except (OSError, ValueError, AttributeError):
        written = None
    return written if isinstance(written, str) and written else compute_mod_digest()


def compute_mod_digest() -> str:
    """<what the scripts are made from>.<the other files of mod/ and the tools that make the pak>. A new version number alone changes
    neither, so an update of the launcher makes no pak and no scripts again."""
    scripts, others = [], []
    # The order Windows gives paths, on every system, so that both name the same mod alike.
    for path in sorted(pg.MOD.rglob("*"), key=lambda path: [part.lower() for part in path.parts]):
        if path.is_file() and "__pycache__" not in path.parts:
            rel = path.relative_to(pg.MOD)
            (scripts if rel.parts[0] in SCRIPT_SOURCES else others).append(f"{rel.as_posix()}\0{_file_identity(path)}")
    others += [sha256_bytes((Path(__file__).parent / name).read_bytes().replace(b"\r\n", b"\n")) for name in MAKERS]
    return ".".join(sha256_bytes("\n".join(part).encode()) for part in (scripts, others))


def _file_identity(path: Path) -> str:
    if path != pg.MOD / "manifest.json":
        return sha256_of(path)
    manifest = {key: value for key, value in read_json(path).items() if key != "mod_version"}
    return sha256_bytes(json.dumps(manifest, sort_keys=True).encode())


def scripts_of(digest: object) -> str:
    """The part of a digest that prepared scripts depend on."""
    return str(digest).partition(".")[0]


def installed_version(state: dict) -> str:
    """An installation this version would make again byte for byte is of this version, whichever made it."""
    return MOD_VERSION if state["mod"] == mod_digest() else state["mod_version"]


# ------------------------------------------------------------------------------------------------ mechanism catalog

def catalog_generator() -> str:
    """Identity of the code that reads the levels, the same in every checkout."""
    folder = Path(mechanism_catalog.__file__).parent
    sources = [(folder / name).read_bytes().replace(b"\r\n", b"\n") for name in ("mechanism_catalog.py", "ue_kismet.py", "ue_assets.py")]
    return sha256_bytes(b"\0".join([str(mechanism_catalog.GENERATOR_VERSION).encode(), *sources]))


def catalog_file() -> Path:
    return pg.MOD / "catalogs" / "mechanisms.json"


def prebuilt_catalog(content: str) -> str | None:
    """The catalog made with the project, for content it was made from; other content has its levels read."""
    try:
        data = read_json(catalog_file())
    except (OSError, ValueError):
        return None
    if data.get("generator") != catalog_generator() or content not in data.get("content", {}).values():
        return None
    return "\n".join(data["module"])


def catalog(game: Path, cache: Path, log=print) -> str:
    content = game_versions.pak_key(game)
    text = prebuilt_catalog(content)
    if text is not None:
        log("mechanism catalog: made with the project for these paks, which were not opened")
        return text
    progress.current.stage("Reading game levels")
    cache.parent.mkdir(parents=True, exist_ok=True)
    text = mechanism_catalog.cached_module(game, cache, log=log, tick=progress.current.tick)
    # Named after the content instead of file times, so that the same levels give the same script.
    return re.sub(r'return "[0-9a-f]{16}";', f'return "{content[:16]}";', text, count=1)


def export_catalog(games: list[Path], log=print) -> Path:
    """One catalog for every given version; they have to give the same rows."""
    modules, content = {}, {}
    for game in games:
        text = mechanism_catalog.cached_module(game, None, log=log)
        modules.setdefault(re.sub(r'return "[0-9a-f]{16}";', "", text, count=1), text)
        content[game_versions.identify(game)["profile"]] = game_versions.pak_key(game)
    if len(modules) != 1:
        raise pg.PrepareError("these versions do not share one mechanism catalog")
    path = catalog_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json(path, {"generator": catalog_generator(), "content": content, "module": next(iter(modules.values())).split("\n")})
    return path


# ----------------------------------------------------------------------------------------------------------- content

def compose(game: Path, settings: dict, profile: str, catalog_text: str, patched: dict[str, bytes] | None = None) -> dict[str, bytes]:
    """Everything the mod changes or adds, by the path the game knows it under. `patched` are the scripts of an examination just made."""
    manifest = pg.load_manifest()
    if patched is None:
        patched, report = pg.patch_all(game, manifest)
        if report["failed"]:
            raise pg.PrepareError("; ".join(report["failed"]), EXIT_INCOMPATIBLE)
    files = dict(patched)
    scripts = {**pg.mod_scripts(), pg.CATALOG_SCRIPT: catalog_text, pg.CONFIG_SCRIPT: pg.render_config(settings, profile, scripts_of(mod_digest())[:12])}
    progress.current.stage("Adding mod files", len(scripts))
    for rel, text in scripts.items():
        files[rel] = patcher.encode_script(text, "\r\n")
        progress.current.tick()
    files[pg.INPUT_CONFIG] = (pg.MOD / "input" / "WindowsInput.ini").read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    try:
        files.update(title_screen.textures(game, pg.MOD, manifest))
    except title_screen.TextureError as error:
        raise pg.PrepareError(f"title screen: {error}", EXIT_INCOMPATIBLE)
    return files


def script_sizes(game: Path) -> dict[str, int]:
    found, pending = {}, [game / SCRIPT_DIR]
    while pending:
        folder = pending.pop()
        with os.scandir(folder) as entries:
            for entry in sorted(entries, key=lambda item: item.name):
                if entry.is_dir(follow_symlinks=False):
                    pending.append(Path(entry.path))
                elif entry.name.lower().endswith(".as"):
                    found[Path(entry.path).relative_to(game).as_posix()] = entry.stat().st_size
    return found


def other_scripts(game: Path, files: dict[str, bytes], kept: dict[str, bytes]) -> dict[str, bytes]:
    """The scripts of the game that the mod does not change. `kept` are the ones of an installation of this same game."""
    if kept:
        return {rel: data for rel, data in kept.items() if rel not in files}
    names = [rel for rel in script_sizes(game) if rel not in files]
    progress.current.stage("Reading game scripts", len(names))
    found = {}
    for rel in names:
        found[rel] = (game / rel).read_bytes()
        progress.current.tick()
    progress.current.end()
    return found


def combined(digests: dict[str, str]) -> str:
    return sha256_bytes("".join(f"{rel}\0{digest}\n" for rel, digest in sorted(digests.items())).encode())


def engine(game: Path) -> list[int]:
    """What decides whether scripts prepared for one copy of the game fit another."""
    original = game / ORIGINAL_CACHE
    return [*script_cache.executable_facts(game / EXE), original.stat().st_size if original.is_file() else 0]


def expected_size(game: Path) -> int:
    """An upper estimate of the pak before it is made."""
    manifest = pg.load_manifest()
    originals = sum(script_sizes(game).values())
    own = sum(path.stat().st_size for path in pg.MOD.rglob("*") if path.is_file())
    return originals + 2 * own + title_screen.expected_size(pg.MOD, manifest)


# ------------------------------------------------------------------------------------------------------ original game

def tracked(game: Path) -> dict[str, list[int]]:
    """Size and time of the only files of the original the installation depends on: the patched scripts, the bindings, the paks and the
    precompiled scripts, which stand for all the others."""
    found = {}
    for rel in [BINDS, ORIGINAL_CACHE, *[f"{PAK_FOLDER}/{path.name}" for path in sorted((game / PAK_FOLDER).glob("*.pak"))], *[entry["path"] for entry in pg.load_manifest()["patches"]]]:
        try:
            stat = os.stat(game / rel)
        except OSError:
            continue
        found[rel] = [stat.st_size, stat.st_mtime_ns]
    return found


def original_changes(state: dict, now: dict[str, list[int]]) -> list[str]:
    """What a game update changed since the installation. An earlier launcher recorded every file of the game; only these count."""
    recorded = state.get("tracked")
    if recorded is None:
        everything = state.get("original", {})
        recorded = {rel: stat for rel, stat in everything.items() if rel in now or rel.startswith(PAK_FOLDER + "/")}
    lines = [f"{'changed' if rel in now else 'missing'}: {rel}" for rel, stat in recorded.items() if now.get(rel) != stat]
    return lines + [f"new: {rel}" for rel in now if rel not in recorded and rel != ORIGINAL_CACHE]


def is_ours(pak: Path) -> bool:
    """Whether a pak holds the mod's own scripts; another mod's file may have the same name."""
    if is_link(pak) or not pak.is_file():
        return False
    try:
        content = ue_assets.Pak(pak)
    except (OSError, ValueError, struct.error, IndexError, UnicodeDecodeError):
        return False
    try:
        return any(rel.startswith(pg.MOD_SCRIPT_DIR + "/") for rel in content.files)
    finally:
        content.close()


# ----------------------------------------------------------------------------------------------------- installed files

class Overlay:
    """The pak and the state that describes it. Both are replaced together or not at all."""

    def __init__(self, user: Path, saves: Path):
        self.pak = saves / "Saved" / "Paks" / PAK_NAME
        self.legacy_pak = self.pak.with_name(LEGACY_PAK_NAME)
        self.state = user / "install.json"
        self.work = user / ".install"
        self.old_pak, self.old_state = self.work / "old.pak", self.work / "old.json"
        self.old_legacy = self.work / "old_legacy.pak"
        self.new_pak, self.new_state = self.work / "new.pak", self.work / "new.json"

    def read(self) -> dict | None:
        """What is installed, as recorded; the pak itself is not opened."""
        try:
            data = read_json(self.state)
        except (OSError, ValueError):
            return None
        valid = isinstance(data, dict) and data.get("tool") == pg.TOOL and data.get("schema") == SCHEMA and data.get("state") == "ready"
        return data if valid else None

    def problems(self, state: dict) -> list[str]:
        """The pak is read again only when its time is not the recorded one."""
        if not self.pak.is_file():
            return [f"missing {self.pak.name}"]
        stat, recorded = self.pak.stat(), state["pak"]
        if stat.st_size == recorded["size"] and (stat.st_mtime_ns == recorded.get("time") or sha256_of(self.pak) == recorded["sha256"]):
            return []
        return [f"changed {self.pak.name}"]

    def patched(self, state: dict | None, game: Path) -> dict[str, tuple[bytes, str]]:
        """The patched scripts of the pak that patching this game again would give byte for byte, each with the digest of its original."""
        if state is None or self.problems(state):
            return {}
        sources, then, now = state.get("sources", {}), state.get("tracked", {}), tracked(game)
        wanted = {}
        for entry in pg.load_manifest()["patches"]:
            rel = entry["path"]
            if rel in sources and rel in now and then.get(rel) == now[rel]:
                form = patcher.for_original(entry, sources[rel])
                if form["original_sha256"] == sources[rel] and form["patched_sha256"] == state["files"].get(rel):
                    wanted[rel] = form["patched_sha256"]
        found = {}
        pak = ue_assets.Pak(self.pak) if wanted else None
        try:
            for rel, digest in wanted.items():
                data = pak.read(rel) if rel in pak.files else b""
                if sha256_bytes(data) == digest:
                    found[rel] = data, sources[rel]
        finally:
            if pak:
                pak.close()
        return found

    def originals(self, state: dict | None, game: Path) -> dict[str, bytes]:
        """The game's unchanged scripts out of the pak, when the game still has the same ones."""
        if state is None or "originals" not in state or self.problems(state):
            return {}
        now = tracked(game)
        if ORIGINAL_CACHE not in now or state.get("tracked", {}).get(ORIGINAL_CACHE) != now[ORIGINAL_CACHE]:
            return {}
        pak = ue_assets.Pak(self.pak)
        try:
            found = {rel: pak.read(rel) for rel in sorted(pak.files) if rel not in state["files"]}
        finally:
            pak.close()
        if combined({rel: sha256_bytes(data) for rel, data in found.items()}) != state["originals"]["sha256"]:
            return {}
        manifest = {entry["path"] for entry in pg.load_manifest()["patches"]}
        for rel in state["files"]:
            if rel.endswith(".as") and not rel.startswith(pg.MOD_SCRIPT_DIR + "/") and rel not in manifest and (game / rel).is_file():
                found[rel] = (game / rel).read_bytes()
        return found

    def users(self) -> list[int]:
        """Processes that have the mod open."""
        return sorted({pid for path in (self.pak, self.legacy_pak) if path.is_file() for pid in processes.file_users(path)})

    def remove(self, fault=None) -> list[str]:
        """Takes the pak, the one under the earlier name when it is the mod's, and the state away together; the names of what was removed.
        Nothing else in their folders is touched. `fault` is a test hook."""
        step = fault or (lambda _name: None)
        paks = [(path, kept) for path, kept in ((self.pak, self.old_pak), (self.legacy_pak, self.old_legacy)) if path.is_file()]
        paks = [(path, kept) for path, kept in paks if path == self.pak or is_ours(path)]
        self.work.mkdir(parents=True)
        try:
            (self.work / WORK_MARKER).write_text(pg.TOOL, encoding="utf-8")
            for path, kept in paks:
                os.replace(path, kept)
                step(f"{path.name} taken")
            if self.state.exists():
                os.replace(self.state, self.old_state)
            step("state taken")
            os.replace(self.work / WORK_MARKER, self.work / REMOVED)
        except BaseException:
            self.recover()
            raise
        step("removed")
        try:
            self._drop_work()
        except OSError:
            pass  # recover finishes it
        return [path.name for path, _kept in paks]

    def recover(self, log=print) -> None:
        """Finishes with the last complete installation after a replacement or a removal was cut short."""
        if not self.work.is_dir() or is_link(self.work):
            return
        if (self.work / REMOVED).is_file():
            log("recovered: the removal was finished")
            self._drop_work()
            return
        if self.old_legacy.is_file() and not self.legacy_pak.exists():
            os.replace(self.old_legacy, self.legacy_pak)
        state = self.read()
        if state is None or self.problems(state):
            if self.old_state.is_file():
                os.replace(self.old_state, self.state)
            if self.old_pak.is_file():
                os.replace(self.old_pak, self.pak)
                log("recovered: the previous installation was restored")
            elif self.read() is None:
                self.pak.unlink(missing_ok=True)
        self._drop_work()

    def _drop_work(self) -> None:
        for path in (self.new_pak, self.new_state, self.old_pak, self.old_legacy, self.old_state, self.work / REMOVED, self.work / WORK_MARKER):
            path.unlink(missing_ok=True)
        self.work.rmdir()

    def replace(self, files: dict[str, bytes], state: dict, before_swap=None, fault=None, originals: dict[str, bytes] | None = None, began: float | None = None) -> dict:
        """Writes the pak beside the current one, reads it back and swaps both files. `originals` are the game's own scripts, carried
        unchanged. `before_swap` runs when nothing can be cancelled any more; `fault` is a test hook; `began` is when the work on the pak did."""
        began = time.monotonic() if began is None else began
        step = fault or (lambda _name: None)
        before = self.read()
        intact = before is not None and not self.problems(before)
        digests = {rel: sha256_bytes(data) for rel, data in files.items()}
        known = before["files"] if before else {}
        summary = {"files": len(files), "bytes": sum(map(len, files.values())), "added": len(digests.keys() - known.keys()),
                   "updated": sum(rel in known and known[rel] != digest for rel, digest in digests.items()), "removed": len(known.keys() - digests.keys())}
        carried = {rel: sha256_bytes(data) for rel, data in (originals or {}).items()}
        data = ue_assets.write_pak({**(originals or {}), **files}, seed=zlib.crc32(PAK_NAME.encode()))
        self.work.mkdir(parents=True)
        try:
            (self.work / WORK_MARKER).write_text(pg.TOOL, encoding="utf-8")
            keep = intact and before["pak"]["sha256"] == sha256_bytes(data)
            if not keep:
                self._write_pak(data, {**carried, **digests})
            step("written")
            state = {"tool": pg.TOOL, "schema": SCHEMA, "state": "ready", **state, "files": digests,
                     "originals": {"files": len(carried), "bytes": sum(map(len, (originals or {}).values())), "sha256": combined(carried)},
                     "pak": {"size": len(data), "sha256": sha256_bytes(data), "time": (self.pak if keep else self.new_pak).stat().st_mtime_ns,
                             "seconds": round(time.monotonic() - began, 2)}}
            write_json(self.new_state, state)
            progress.current.check()
            if before_swap is not None:
                before_swap()
            if keep:
                os.replace(self.new_state, self.state)
            else:
                self.pak.parent.mkdir(parents=True, exist_ok=True)
                legacy = is_ours(self.legacy_pak)
                previous = self.pak if self.pak.exists() else self.legacy_pak if legacy else None
                if previous:
                    os.replace(previous, self.old_pak)
                step("old pak kept")
                if self.state.exists():
                    os.replace(self.state, self.old_state)
                step("old state kept")
                os.replace(self.new_pak, self.pak)
                step("new pak in place")
                os.replace(self.new_state, self.state)
                if legacy:
                    self.legacy_pak.unlink(missing_ok=True)
            step("complete")
        except BaseException:
            self.recover()
            raise
        self._drop_work()
        return {**summary, "mode": "unchanged" if keep else "update" if before else "full", "pak": len(data)}

    def _write_pak(self, data: bytes, digests: dict[str, str]) -> None:
        progress.current.stage("Writing the mod", size=len(data))
        with open(self.new_pak, "wb") as handle:
            for start in range(0, len(data), CHUNK):
                chunk = data[start:start + CHUNK]
                handle.write(chunk)
                progress.current.data(len(chunk))
            handle.flush()
            os.fsync(handle.fileno())
        progress.current.stage("Checking the installation", len(digests))
        pak = ue_assets.Pak(self.new_pak)
        try:
            if pak.files.keys() != digests.keys():
                raise pg.PrepareError("the written pak does not list every file")
            for rel, digest in digests.items():
                if sha256_bytes(pak.read(rel)) != digest:
                    raise pg.PrepareError(f"the written pak differs: {rel}")
                progress.current.tick()
        finally:
            pak.close()
        progress.current.end()


def main(argv: list[str] | None = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description="Makes the mechanism catalog that ships with the mod from one install of every known version.")
    parser.add_argument("--export-catalog", type=Path, metavar="GAME", nargs="+", required=True, help="original game folders, only read")
    print(f"wrote {export_catalog(parser.parse_args(argv).export_catalog)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
