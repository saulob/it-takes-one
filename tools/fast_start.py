"""Scripts prepared once, so that the game does not compile them at every start.

The launcher does it after an installation and when PLAY finds nothing usable. The game itself compiles the mod and writes the result, hidden, in
a folder of its own below the launcher's; script_cache completes and checks it. The result is a second local pak. Whatever does not fit or fails
leaves the start as it is without it: compiled by the game each time.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_launch  # noqa: E402
import overlay  # noqa: E402
import prepare_game as pg  # noqa: E402
import progress  # noqa: E402
import script_cache  # noqa: E402
import ue_assets  # noqa: E402
from common import assert_safe_target, copy_file, is_link, read_json, remove_own_tree, sha256_bytes, sha256_of, write_json  # noqa: E402
from install_profile import BINDS, EXE, SCRIPT_DIR  # noqa: E402

PAK_NAME = Path(pg.SCRIPTS_PAK).name
CACHE_PATH = f"{SCRIPT_DIR}/PrecompiledScript_Shipping.Cache"  # the engine looks for this name before the original's
SCHEMA = 2
FORMAT = 1  # raised when the way the scripts are prepared changes
STAGE_MARKER = ".ito_scripts"
ORIGIN = re.compile(r'(FString ScriptOrigin\(\)\s*\{\s*return ")source(";)')
# As a commandlet the game opens no window and no error message; -as-generate-precompiled-data makes it write the scripts and end.
ENGINE_ARGUMENTS = ("-run=AngelscriptTest", "-as-generate-precompiled-data", "-as-skip-threaded-initialize", "-NullRHI", "-NoSound", "-NoSplash", "-Unattended")
GENERATED_CODE = "AS_JITTED_CODE"  # C++ sources the engine writes beside the scripts, of no use here
TIMEOUT = 1200.0
SETTLED = 60.0  # the file is complete and the game still has not ended
POLL = 0.5
ROOM = 2 * 1024 ** 3  # for the generated sources
CHUNK = 1024 * 1024
UNCONFIRMED_SECONDS = 120.0
MOST_ATTEMPTS = 2  # of a preparation that was cut short and could not say why
MOST_KEPT = 4  # prepared scripts of other versions of the game
# Exit codes of a game that was ended from outside: Task Manager, a window that did not answer, the end of the Windows session.
ENDED_FROM_OUTSIDE = {0x1, 0xCFFFFFFF, 0xC000013A, 0x40010004, 137, 143}
STAGE_LINK = "ItTakesOneStage"  # under Proton, the name the hidden run finds its folder by
PROGRAMS = {".exe", ".com", ".bat", ".cmd", ".ps1", ".vbs", ".lnk"}
NONE, READY, STALE, FAILED, UNSUPPORTED, STARTED, NO_SPACE = "none", "ready", "stale", "failed", "unsupported", "started", "no space"


class PreparationError(Exception):
    """`reason` is for the player's log; the game goes on compiling its scripts at every start."""


def identity(installed: dict) -> str:
    """What the prepared scripts are made from; times, textures and documentation are not part of it."""
    scripts = {rel: digest for rel, digest in installed["files"].items() if rel.endswith(".as")}
    parts = [FORMAT, installed.get("engine"), installed["fingerprints"].get(BINDS), overlay.combined(scripts), installed.get("originals", {}).get("sha256")]
    if sys.platform != "win32":
        parts.append("proton")  # what the game wrote under the one system is not taken for the other
    return sha256_bytes(json.dumps(parts).encode())


class FastStart:
    def __init__(self, user: Path, saves: Path):
        self.pak = saves / "Saved" / "Paks" / PAK_NAME
        self.folder = user / "cache" / "angelscript"
        self.state, self.new_pak = self.folder / "state.json", self.folder / "new.tmp"
        self.kept = self.folder / "versions"
        self.stage = user / ".scripts"

    def read(self) -> dict:
        return read_state(self.state)

    def status(self, installed: dict) -> tuple[str, str]:
        """(state, why the game compiles its scripts at the start). Reads only the launcher's folder."""
        if "engine" not in installed:
            return STALE, "the mod was installed by an earlier launcher"
        data = self.read()
        if not data:
            return NONE, "no scripts were prepared"
        if data["key"] != identity(installed):
            return STALE, "the prepared scripts belong to another version of the game or of the mod"
        if data["state"] != READY:
            return data["state"], data.get("reason", "unknown")
        if not self.pak.is_file():
            return NONE, "the prepared scripts are missing"
        return (READY, "") if self.intact(data) else (NONE, "the prepared scripts are damaged")

    def intact(self, data: dict, read: bool = False) -> bool:
        """The pak is read again only when its time is not the recorded one, or when `read` asks for it."""
        try:
            stat, recorded = self.pak.stat(), data["pak"]
            return stat.st_size == recorded["size"] and ((not read and stat.st_mtime_ns == recorded["time"]) or sha256_of(self.pak) == recorded["sha256"])
        except (OSError, KeyError):
            return False

    def usable(self, installed: dict, game: Path) -> tuple[bool, str]:
        """Whether this start of the game can take the prepared scripts, or why not."""
        state, reason = self.status(installed)
        if state == READY and overlay.engine(game) != installed["engine"]:
            return False, "the game's program is not the one the scripts were prepared with"
        return state == READY, reason

    def wanted(self, installed: dict, free: int) -> str:
        """Why the scripts have to be prepared now, or an empty text. What failed for these scripts is not tried again by itself."""
        state, reason = self.status(installed)
        data = self.read()
        again = state in (NONE, STALE) or (state == STARTED and data["attempts"] < MOST_ATTEMPTS) or (state == NO_SPACE and free >= data["needed"])
        return reason if again else ""

    def settle(self, installed: dict, repair: bool = False) -> list[str]:
        """Makes the prepared scripts those of this installation, when there are any; the ones of another version of the game are kept for it.
        `repair` reads them again and forgets a failure. What was done, for the log."""
        done, data = [], self.read()
        if data and data["key"] != identity(installed):
            done.append(self._keep(data) if overlay.scripts_of(data.get("mod")) == overlay.scripts_of(installed["mod"]) else self._drop("they were made from other files of the mod"))
        elif repair and data and (data["state"] in (FAILED, STARTED, NO_SPACE) or (data["state"] == READY and not self.intact(data, read=True))):
            done.append(self._drop(data.get("reason") or "they are damaged"))
        self._prune(installed["mod"])
        kept = self.kept / f"{identity(installed)[:16]}.json"
        if not self.state.is_file() and read_state(kept).get("key") == identity(installed):
            self.pak.parent.mkdir(parents=True, exist_ok=True)
            if kept.with_suffix(".pak").is_file():
                os.replace(kept.with_suffix(".pak"), self.pak)
            os.replace(kept, self.state)
            done.append("prepared scripts: the ones kept for this version were taken back")
        return done

    def _drop(self, reason: str) -> str:
        self.state.unlink(missing_ok=True)
        self.pak.unlink(missing_ok=True)
        return f"prepared scripts: removed, {reason}"

    def _keep(self, data: dict) -> str:
        if data["state"] == STARTED or (data["state"] == READY and not self.intact(data)):
            return self._drop("they are not complete")
        self.kept.mkdir(parents=True, exist_ok=True)
        target = self.kept / f"{data['key'][:16]}.json"
        if self.pak.is_file():
            os.replace(self.pak, target.with_suffix(".pak"))
        os.replace(self.state, target)
        return "prepared scripts: kept for the version of the game they belong to"

    def _prune(self, mod: str) -> None:
        if not self.kept.is_dir() or is_link(self.kept):
            return
        states = sorted((path for path in self.kept.glob("*.json") if overlay.scripts_of(read_state(path).get("mod")) == overlay.scripts_of(mod)), key=lambda path: path.stat().st_mtime_ns, reverse=True)
        names = {path.stem for path in states[:MOST_KEPT]}
        for path in self.kept.iterdir():
            if path.suffix in (".json", ".pak", ".tmp") and path.stem not in names:
                path.unlink()

    def remove(self) -> bool:
        found = self.state.is_file() or self.pak.is_file() or self.kept.is_dir()
        self._drop("")
        self._prune("")
        self.new_pak.unlink(missing_ok=True)
        self.clean()
        for folder in (self.kept, self.folder, self.folder.parent):
            if folder.is_dir() and not is_link(folder) and not any(folder.iterdir()):
                folder.rmdir()
        return found

    def clean(self) -> str:
        """Removes the folder of a preparation, also of one that was cut short. What is in use stays for the next time, with its reason."""
        if not self.stage.is_dir() or is_link(self.stage) or not (self.stage / STAGE_MARKER).is_file():
            return ""
        paks = self.stage / overlay.PAK_FOLDER
        try:
            if is_link(paks):
                os.rmdir(paks) if sys.platform == "win32" else os.unlink(paks)  # the link, never what it leads to
            remove_own_tree(self.stage, STAGE_MARKER)
        except (OSError, ValueError) as error:
            return f"{type(error).__name__}: {error}"
        return ""

    def record(self, installed: dict, state: str, reason: str = "", **more: object) -> None:
        write_json(self.state, {"tool": pg.TOOL, "schema": SCHEMA, "key": identity(installed), "mod": installed["mod"], "state": state, "reason": reason, **more})

    # ------------------------------------------------------------------------------------------------- preparation

    def prepare(self, installed: dict, installed_pak: Path, game: Path, environment, log=print, why: str = "") -> dict:
        """Has the game compile the installed mod once and stores the result. `environment` tells how the game is started for a profile
        folder. Raises PreparationError or script_cache.Unsupported, both already recorded."""
        attempts = self.read().get("attempts", 0) if self.status(installed)[0] == STARTED else 0
        self._drop("")
        self.clean()
        timings: dict[str, float] = {}

        def timed(name: str, action):
            began = time.monotonic()
            result = action()
            timings[name] = round(time.monotonic() - began, 2)
            log(f"{name}: {timings[name]:.2f} s")
            return result

        try:
            if overlay.engine(game) != installed["engine"]:
                raise PreparationError("the game's program changed after the mod was installed")
            progress.current.stage("Preparing game scripts")
            original, native = timed("game's own scripts read", lambda: self._original(game))
            log("native references: " + ", ".join(f"{kind} {len(ids)}" for kind, ids in native.items()))
            origin = f"prepared {identity(installed)[:12]}"
            self.record(installed, STARTED, "the preparation was cut short", attempts=attempts + 1)
            timed("folder made", lambda: self._stage(installed_pak, game, origin))
            before = overlay.tracked(game)
            progress.current.stage("Preparing game scripts")
            generated = timed("scripts generated by the game", lambda: run_game(self.stage, environment(self.stage / "Home"), log))
            if overlay.tracked(game) != before:
                raise PreparationError("the original game changed during the preparation")
            progress.current.stage("Optimizing game startup")
            data = timed("scripts completed", lambda: self._complete(generated, original, native, log))
            timed("scripts checked", lambda: self._check(data, original, native, installed, origin))
            pak = timed("scripts stored", lambda: self._store(data))
            self.record(installed, READY, origin=origin, pak=pak, timings=timings, made=time.strftime("%Y-%m-%d %H:%M:%S"), why=why)
            return {"bytes": pak["size"], "seconds": sum(timings.values())}
        except script_cache.Unsupported as error:
            self.record(installed, UNSUPPORTED, str(error))
            raise
        except Exception as error:  # noqa: BLE001 - the mod is installed already and starts without this
            reason = f"{type(error).__name__}: {error}" if not isinstance(error, PreparationError) else str(error)
            self.pak.unlink(missing_ok=True)
            self.record(installed, FAILED, reason)
            raise PreparationError(reason)
        except progress.Cancelled:
            self._drop("")
            raise
        finally:
            self.new_pak.unlink(missing_ok=True)
            if left := self.clean():
                log(f"temporary files left for the next time: {left}")

    def _original(self, game: Path):
        path = game / overlay.ORIGINAL_CACHE
        if not path.is_file():
            raise script_cache.Unsupported("this copy of the game has no precompiled scripts")
        try:
            original = script_cache.parse(path.read_bytes())
        except script_cache.FormatError as error:
            raise script_cache.Unsupported(f"the game's precompiled scripts have another format ({error})")
        progress.current.check()
        return original, script_cache.native_references((game / EXE).read_bytes(), original)

    def _stage(self, installed_pak: Path, game: Path, origin: str) -> None:
        """A small copy of the game for this one run. Only the folder of its paks is a link, and the engine does not write there."""
        assert_safe_target(self.stage, protected=[game], label="script preparation")
        self.stage.mkdir()
        (self.stage / STAGE_MARKER).write_text(pg.TOOL, encoding="utf-8")
        sources = stage_files(game)
        progress.current.stage("Preparing game scripts", size=sum(source.stat().st_size for source in sources.values()))
        for rel, source in sources.items():
            target = self.stage / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            copy_file(source, target, progress.current.data)
        app_id = self.stage / Path(EXE).parent / "steam_appid.txt"
        if not app_id.exists():
            app_id.write_text(str(pg.load_profiles()["steam_appid"]), encoding="ascii")
        make_junction(game / overlay.PAK_FOLDER, self.stage / overlay.PAK_FOLDER)
        content = ue_assets.Pak(installed_pak)
        try:
            files = {rel: content.read(rel) for rel in content.files}
        finally:
            content.close()
        text, count = ORIGIN.subn(rf"\g<1>{origin}\g<2>", files[pg.CONFIG_SCRIPT].decode("utf-8"))
        if count != 1:
            raise PreparationError("the mod's scripts have no place for their origin")
        files[pg.CONFIG_SCRIPT] = text.encode("utf-8")
        target = self.stage / "User" / "Saved" / "Paks" / installed_pak.name
        target.parent.mkdir(parents=True)
        target.write_bytes(ue_assets.write_pak(files, seed=zlib.crc32(installed_pak.name.encode())))

    def _complete(self, generated: bytes, original, native, log) -> bytes:
        made = script_cache.parse(generated)
        log(f"generated: {len(made.modules)} scripts, {len(made.guids)} functions, {len(generated)} bytes")
        progress.current.check()
        return script_cache.complete(made, original, native)

    def _check(self, data: bytes, original, native, installed: dict, origin: str) -> None:
        progress.current.check()
        finished = script_cache.parse(data)
        scripts = [rel for rel in installed["files"] if rel.endswith(".as")]
        own = {script_cache.module_name(rel) for rel in scripts if rel.startswith(pg.MOD_SCRIPT_DIR + "/")}
        patched = {script_cache.module_name(rel) for rel in scripts} - own
        problems = script_cache.problems(finished, original, native, own, patched)
        if data.count(origin.encode()) == 0:
            problems.append("the result was not made from the installed mod")
        if problems:
            raise PreparationError("; ".join(problems))

    def _store(self, data: bytes) -> dict:
        pak = ue_assets.write_pak({CACHE_PATH: data}, seed=zlib.crc32(PAK_NAME.encode()))
        self.folder.mkdir(parents=True, exist_ok=True)
        progress.current.stage("Optimizing game startup", size=len(pak))
        with open(self.new_pak, "wb") as handle:
            for start in range(0, len(pak), CHUNK):
                handle.write(pak[start:start + CHUNK])
                progress.current.data(min(CHUNK, len(pak) - start))
            handle.flush()
            os.fsync(handle.fileno())
        digest = sha256_bytes(pak)
        if sha256_of(self.new_pak) != digest:
            raise PreparationError("the written script cache differs")
        self.pak.parent.mkdir(parents=True, exist_ok=True)
        os.replace(self.new_pak, self.pak)
        return {"size": len(pak), "time": self.pak.stat().st_mtime_ns, "sha256": digest}

    # ---------------------------------------------------------------------------------------------------- outcome

    def judge(self, scripts: str, events: int, code: int, seconds: float, crashed: bool = False) -> str:
        """After a start with the prepared scripts: why the next one compiles them again, or an empty text. `scripts` is what the mod
        itself said about where it was loaded from. A player who ends a start is no proof against them, unless it happens every time."""
        data = self.read()
        if data.get("state") != READY:
            return ""
        if scripts == data["origin"]:
            if not data.get("confirmed") or data.get("misses"):
                write_json(self.state, {**data, "confirmed": True, "misses": 0})
            return ""
        if events:
            reason = f"the game loaded other scripts ({scripts or 'unknown'})"
        elif code or seconds > UNCONFIRMED_SECONDS:
            misses = data.get("misses", 0) + 1
            ended = not crashed and code & 0xFFFFFFFF in ENDED_FROM_OUTSIDE and seconds <= UNCONFIRMED_SECONDS
            if (data.get("confirmed") or ended) and misses < 2:
                write_json(self.state, {**data, "misses": misses})
                return ""
            reason = f"the game did not reach the mod with the prepared scripts (exit code {code}, {seconds:.0f} s)"
        else:
            return ""
        self.pak.unlink(missing_ok=True)
        write_json(self.state, {key: value for key, value in {**data, "state": FAILED, "reason": reason}.items() if key != "pak"})
        return reason


def read_state(path: Path) -> dict:
    try:
        data = read_json(path)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) and data.get("tool") == pg.TOOL and data.get("schema") == SCHEMA and "key" in data and "state" in data else {}


def stage_files(game: Path) -> dict[str, Path]:
    """The files the engine needs beside the paks. The scripts come from the mod's pak, and no other program of the folder comes along."""
    found: dict[str, Path] = {}
    for top in ("Engine", "Nuts"):
        for current, dirs, names in os.walk(game / top):
            rel = Path(current).relative_to(game).as_posix()
            dirs[:] = sorted(name for name in dirs if not is_link(Path(current) / name) and f"{rel}/{name}" != overlay.PAK_FOLDER
                             and not (rel == "Nuts/Content" and name.startswith("Movies")) and rel != SCRIPT_DIR and f"{rel}/{name}" != "Nuts/Saved")
            for name in sorted(names):
                other = Path(name).suffix.lower() in PROGRAMS and f"{rel}/{name}" != EXE
                if not other and (rel != SCRIPT_DIR or name.startswith("Binds.")):
                    found[f"{rel}/{name}"] = Path(current) / name
    return found


def needed_space(game: Path, installed_pak: Path) -> int:
    copied = sum(source.stat().st_size for source in stage_files(game).values())
    original = game / overlay.ORIGINAL_CACHE
    return copied + installed_pak.stat().st_size + 3 * (original.stat().st_size if original.is_file() else 0) + ROOM


def make_junction(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform != "win32":
        os.symlink(source, target, target_is_directory=True)
        return
    import _winapi
    _winapi.CreateJunction(str(source), str(target))


def run_game(stage: Path, environment: "dict | game_launch.Direct", log=print, command: list[str] | None = None, timeout: float | None = None) -> bytes:
    """Runs the stage's copy of the game without a window until it has written its scripts. Neither it nor anything it starts
    outlives this call."""
    executable = stage / EXE
    launch = game_launch.of(environment)
    command = command or launch.command(executable, [*ENGINE_ARGUMENTS, f"-UserDir={launch.path(stage / 'User')}"])
    results = [stage / overlay.ORIGINAL_CACHE, stage / CACHE_PATH]
    code_folders = [stage / GENERATED_CODE, stage / "Nuts" / GENERATED_CODE, stage / Path(EXE).parent / GENERATED_CODE]
    log("starting " + subprocess.list2cmdline(command))
    began, limit = time.monotonic(), TIMEOUT if timeout is None else timeout
    building, size, since = False, -1, began
    with launch.group() as job:
        process = subprocess.Popen(command, cwd=executable.parent, env=launch.environment, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   **launch.hidden_options())
        job.add(process)
        while process.poll() is None:
            progress.current.check()
            now = time.monotonic()
            if now - began > limit:
                raise PreparationError(f"the game did not finish the scripts within {limit:.0f} s")
            if not building and any(folder.is_dir() for folder in code_folders):
                building = True
                log(f"scripts compiled after {now - began:.1f} s")
                progress.current.stage("Optimizing game startup")
            written = next((path.stat().st_size for path in results if path.is_file()), -1)
            if written != size:
                size, since = written, now
            elif size > 0 and now - since > SETTLED:
                log("the game wrote its scripts and did not end by itself")
                break
            time.sleep(POLL)
        code = process.poll()
    log(f"the game ended with {'no code' if code is None else f'code {code & 0xFFFFFFFF:#x}'} after {time.monotonic() - began:.1f} s")
    made = next((path for path in results if path.is_file()), None)
    if made is None:
        raise PreparationError(f"the game wrote no scripts (exit code {(code or 0) & 0xFFFFFFFF:#x})")
    return made.read_bytes()
