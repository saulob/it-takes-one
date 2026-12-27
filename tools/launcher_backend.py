#!/usr/bin/env python3
"""Work behind the launcher window: finds the game, installs the mod beside it and runs the original with the mod.

Every command prints events the window reads, one per line, tab separated: @ito <event> key=value...
The original game is only read, also while it is played. All writing stays under the launcher's own folder:
  user/  the mod (one pak), its prepared scripts (another), its saves and settings      logs/  numbered logs
Commands never call one another: `status` reads this folder and, with nothing installed, the version of the folder chosen last, `detect`
Steam's own lists or the chosen folder, and `install`, `update` and `uninstall` alone change the installation. `install` and `update` end by
having the game prepare the mod's scripts once, without a window; `play` asks for an `update` when that is still to be done. Beside an
installation `detect` also notes the Steam copy it found. The `report-` commands are the Bug Report page (report_flow.py): they write only the
list of the reports sent and the draft, both in user/, and only `report-send`, `report-dump`, `report-refresh`, `report-feedback` and
`report-read` use the network.
Exit codes: 0 ok, 1 failure, 2 usage, 4 cancelled.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bug_report  # noqa: E402
import fast_start  # noqa: E402
import game_discovery  # noqa: E402
import game_launch  # noqa: E402
import game_versions  # noqa: E402
import install_profile  # noqa: E402
import linux_facts  # noqa: E402
import overlay  # noqa: E402
import prepare_game as pg  # noqa: E402
import processes  # noqa: E402
import progress  # noqa: E402
import proton  # noqa: E402
import report_flow  # noqa: E402
import report_http  # noqa: E402
import report_service  # noqa: E402
import script_cache  # noqa: E402
import session  # noqa: E402
import start_diagnosis  # noqa: E402
import start_watch  # noqa: E402
import steam_library  # noqa: E402
import tls_authorities  # noqa: E402
from common import MOD_VERSION, ROOT, assert_safe_target, is_link, overlaps, read_json, write_json  # noqa: E402

EXIT_OK, EXIT_FAIL, EXIT_USAGE, EXIT_CANCELLED = 0, 1, 2, 4
PREFIX = "@ito"
MIB = 1024 ** 2
SPACE_MARGIN = 64 * MIB  # logs, save backups and the caches the game writes
# The mod's event files have names of up to LONGEST_EVENT_NAME characters under user/, and the game has no long path support.
# Under Proton the game sees them below a folder of its prefix, whatever the launcher's own is.
ON_WINDOWS = sys.platform == "win32"
SYSTEM = "Windows" if ON_WINDOWS else "The system"
MAX_ROOT = 64 if ON_WINDOWS else 1000
LONGEST_EVENT_NAME = 147
# NVIDIA's library inside the game creates its log folder only when the one above it is there, as it is in the profile of a player.
PROFILE_FOLDERS = ("AppData/Local/NVIDIA Corporation", "AppData/Local/Temp", "AppData/LocalLow", "AppData/Roaming", "Documents", "Saved Games")
PLAYER_SETTINGS = {"debug_hud": 0}
OPENING_VIDEO = "Nuts/Content/Movies/splash_itt_1080p60hq.mp4"  # StartupMovies of every version
UP_TO_DATE = "Already up to date"
MOST_EVIDENCE = 20
REPORT_COMMANDS = ("report-sources", "report-prepare", "report-send", "report-dump", "report-refresh", "report-seen", "report-forget", "report-feedback", "report-read")
LOG_NAME = re.compile(r"^launcher_\d+\.log$")
ADMIN_REASONS = {"manifest": "Its executable asks for it.", "environment": "The launcher was started with a setting that asks for it.",
                 "unknown": "The launcher found no setting that explains why."}


class LauncherError(Exception):
    """`message` is shown to the player; `details` are the technical lines behind it, for the log."""

    def __init__(self, message: str, *details: str, kind: str = "failed", **fields: object):
        super().__init__(message)
        self.message, self.details, self.kind = message, [str(line) for line in details if line], kind
        self.fields = fields  # more values for the window


def escape(value: object) -> str:
    return str(value).replace("%", "%25").replace("\t", "%09").replace("\r", "%0D").replace("\n", "%0A")


def emit(event: str, **values: object) -> None:
    fields = [f"{key}={escape(value)}" for key, value in values.items() if value is not None]
    try:
        sys.stdout.write("\t".join([PREFIX, event, *fields]) + "\n")
        sys.stdout.flush()
    except (OSError, ValueError):
        pass  # the window was closed; the work goes on


class QuietStream:
    """Standard output that may lose its reader: a session outlives the launcher window."""

    def __init__(self, stream):
        self.stream = stream

    def write(self, text: str) -> int:
        try:
            return self.stream.write(text)
        except (OSError, ValueError):
            return len(text)

    def flush(self) -> None:
        try:
            self.stream.flush()
        except (OSError, ValueError):
            pass


class Layout:
    def __init__(self, root: Path):
        self.root = Path(os.path.realpath(root))
        self.user = self.root / "user"
        self.config = self.user / "launcher.json"
        self.catalog = self.user / "mechanisms.json"
        self.lock = self.user / "launcher.lock"
        self.logs = self.root / "logs"
        self.home = self.user
        self.saves = self.home / "AppData" / "Local" / "ItTakesTwo"
        self.overlay = overlay.Overlay(self.home, self.saves)
        self.fast = fast_start.FastStart(self.home, self.saves)


def reserve_log(folder: Path, name: str) -> Path:
    """An exclusive <name>_NNN.log, numbered like New-ItoNumberedLog of tools/_common.ps1: a number is never used twice."""
    folder.mkdir(parents=True, exist_ok=True)
    sequence = folder / f".{name}_log_sequence"
    pattern = re.compile(rf"^{re.escape(name)}_(\d+)\.log$")
    for _attempt in range(1000):
        last = max([int(match.group(1)) for match in map(pattern.match, os.listdir(folder)) if match], default=0)
        try:
            last = max(last, int(sequence.read_text(encoding="utf-8").strip()))
        except (OSError, ValueError):
            pass
        path = folder / f"{name}_{last + 1:03d}.log"
        try:
            path.open("x").close()
        except FileExistsError:
            continue
        sequence.write_text(str(last + 1), encoding="utf-8")
        return path
    raise LauncherError("The log folder cannot be used.", str(folder))


class Log:
    def __init__(self, path: Path):
        self.path = path

    def write(self, text: str) -> None:
        stamp = f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}"
        with open(self.path, "a", encoding="utf-8", newline="") as handle:
            for line in str(text).splitlines() or [""]:
                handle.write(f"{stamp} {session.redact(line)}\r\n")


class Lock:
    """Held while the installation is changed or the game runs; the system releases it when the process ends."""

    def __init__(self, layout: Layout):
        self.path = layout.lock
        self.handle = None

    @staticmethod
    def _hold(handle, hold: bool) -> None:
        if ON_WINDOWS:
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK if hold else msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB if hold else fcntl.LOCK_UN)

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(self.path, "a+b")
        try:
            self._hold(handle, True)
        except OSError:
            handle.close()
            return False
        self.handle = handle
        return True

    def __enter__(self):
        if not self.acquire():
            raise LauncherError("Another operation is still running. Wait for it to finish, or close the game.", kind="busy")
        return self

    def __exit__(self, *_exc):
        if self.handle:
            self._hold(self.handle, False)
            self.handle.close()
            self.handle = None


class Reporter(progress.Progress):
    """Real counts of the current stage: files done and, while copying, bytes."""

    def __init__(self, log: Log, cancelled=None, clock=time.monotonic):
        super().__init__(cancelled=cancelled, clock=clock)
        self.log = log
        self.total = self.size = self.bytes = 0
        self.label, self.began = "", clock()

    def _send(self, force: bool = False) -> None:
        now = self._clock()
        if force or now - self._emitted_at >= self._interval:
            self._emitted_at = now
            emit("progress", stage=self.label, done=self._done, total=self.total or 0, bytes=self.bytes, size=self.size or 0)

    def stage(self, label: str, total: int | None = None, size: int | None = None) -> None:
        super().stage(label, total, size)
        self.label, self.total, self.size, self.bytes, self.began = label, total, size, 0, self._clock()
        self.log.write(f"stage: {label}" + (f", {total} item(s)" if total else "") + (f", {size} bytes" if size else ""))
        self._send(force=True)

    def data(self, count: int) -> None:
        super().data(count)
        self.bytes += count
        self._send()

    def tick(self, count: int = 1) -> None:
        super().tick(count)
        self._send()

    def end(self) -> None:
        if self._open:
            self._send(force=True)
            self.log.write(f"stage done: {self.label}, {self._done} item(s), {self._clock() - self.began:.2f} s")
        super().end()


def load_config(layout: Layout) -> dict:
    try:
        data = read_json(layout.config)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_source(layout: Layout, source: Path) -> None:
    write_json(layout.config, {**load_config(layout), "source": str(source)})


def same_folder(first: object, second: object) -> bool:
    return bool(first and second) and os.path.normcase(os.path.normpath(str(first))) == os.path.normcase(os.path.normpath(str(second)))


def known_steam(layout: Layout) -> dict | None:
    """The Steam installation seen last, as written down; whoever uses it checks it again."""
    steam = load_config(layout).get("steam")
    if not isinstance(steam, dict) or not isinstance(steam.get("path"), str) or not steam["path"]:
        return None
    return {"path": steam["path"], "buildid": str(steam.get("buildid") or "")}


def save_steam(layout: Layout, path: object, buildid: str) -> None:
    write_json(layout.config, {**load_config(layout), "steam": {"path": os.path.realpath(str(path)), "buildid": buildid or ""}})


def forget_steam(layout: Layout) -> None:
    config = load_config(layout)
    if config.pop("steam", None) is not None:
        write_json(layout.config, config)


def check_root(layout: Layout) -> None:
    if len(str(layout.root)) > MAX_ROOT:
        raise LauncherError(f"The launcher's folder path is too long. Move it to a shorter one, up to {MAX_ROOT} characters.",
                            f"{len(str(layout.root))} characters: {layout.root}", kind="location")
    try:
        assert_safe_target(layout.user, protected=[], label="installation")
    except ValueError as error:
        raise LauncherError("The mod cannot be installed in this location. Move the launcher to a normal folder.", str(error), kind="location")
    # assert_safe_target sees the resolved path, so a link below the launcher's folder has to be looked for here.
    for folder in (layout.logs, layout.overlay.work, layout.fast.stage, layout.fast.folder, *[layout.home / rel for rel in PROFILE_FOLDERS], layout.saves / "Saved" / "SaveGames",
                   layout.saves / "Saved" / "Config", layout.overlay.pak.parent):
        for part in [folder, *folder.parents]:
            if part == layout.root:
                break
            if is_link(part):
                raise LauncherError("A folder of the launcher is a link to another place. Remove the link and try again.", str(part), kind="location")


def check_source(layout: Layout, source: Path) -> None:
    for own in (layout.root, ROOT):
        if overlaps(source, own):
            raise LauncherError("The original game and the launcher must be in separate folders.", f"game: {source}", f"launcher: {own}", kind="location")


def write_diagnostic(layout: Layout, report: dict, log: Log) -> None:
    """A numbered file of its own for a version nobody recorded or that needs an adaptation: enough to support it from a report."""
    path = reserve_log(layout.logs, "game_version")
    text = "\n".join(session.redact(line) for line in game_versions.diagnostic(report).splitlines())
    path.write_text(f"launcher log: {log.path.name}\n{text}\n", encoding="utf-8")
    log.write(f"version diagnostic: {path.name}")


def choose(layout: Layout, folder: Path) -> Path:
    """The complete copy of the game a folder is, or is inside of."""
    if not str(folder).strip() or not Path(folder).is_absolute():
        raise LauncherError("Choose a folder.", kind="not_game")
    game = Path(os.path.realpath(game_versions.locate(folder)))
    check_source(layout, game)
    unusable = game_versions.structure(game)
    if unusable:
        raise LauncherError(unusable["reason"], unusable["game"], *unusable["problems"], kind=unusable["kind"])
    return game


def identify(layout: Layout, game: Path, log: Log) -> dict:
    began = time.monotonic()
    identity = game_versions.identify(game)
    log.write(f"identified {game} in {time.monotonic() - began:.2f} s")
    for line in game_versions.identity_lines(identity):
        log.write(f"  {line}")
    return identity


def needed_space(layout: Layout, game: Path) -> int:
    """Bytes the installation writes: the pak twice while the old one is kept, and the first copy of the saves."""
    source = None if any(layout.saves.glob("*.Nuts")) else original_saves(game)
    saves = sum(path.stat().st_size for path in source.rglob("*") if path.is_file()) if source is not None and source.is_dir() else 0
    prefix = 0 if ON_WINDOWS or (layout.user / "proton" / "pfx").is_dir() else proton.PREFIX_SPACE
    return 2 * overlay.expected_size(game) + saves + SPACE_MARGIN + prefix


def free_space(layout: Layout) -> int:
    folder = layout.root
    while not folder.exists():
        folder = folder.parent
    return shutil.disk_usage(folder).free


def real_saves() -> Path | None:
    base = os.environ.get("LOCALAPPDATA")
    return Path(base) / "ItTakesTwo" if base else None


def original_saves(game: Path) -> Path | None:
    return real_saves() if ON_WINDOWS else proton.original_saves(game)


def saves_signature(folder: Path | None) -> dict[str, tuple[int, int]]:
    """Names, sizes and times of the player's own saves, to tell whether something wrote there while the mod ran."""
    files = folder.rglob("*") if folder is not None and folder.is_dir() else []
    return {path.relative_to(folder).as_posix(): (info.st_size, info.st_mtime_ns) for path in files if path.is_file() and (info := path.stat())}


def create_profile(layout: Layout) -> None:
    assert_safe_target(layout.home, protected=[], label="saves")
    for rel in PROFILE_FOLDERS:
        (layout.home / rel).mkdir(parents=True, exist_ok=True)
    layout.saves.mkdir(parents=True, exist_ok=True)


def seed_saves(layout: Layout, original: Path | None, log: Log) -> None:
    """Starts the mod's own saves from a copy of the player's, once. Anything already there is never replaced."""
    if any(layout.saves.glob("*.Nuts")):
        log.write("saves: the mod's own saves were kept")
        return
    found = sorted(original.glob("*.Nuts")) if original and original.is_dir() and not overlaps(original, layout.saves) else []
    if not found:
        log.write("saves: no original save to start from")
        return
    temporaries = [layout.saves / f"{source.name}.copy" for source in found]
    for source, temporary in zip(found, temporaries):
        temporary.unlink(missing_ok=True)
        shutil.copyfile(source, temporary)
    config, settings = original / "Saved" / "Config", layout.saves / "Saved" / "Config"
    if config.is_dir() and not settings.exists():
        partial = settings.with_name("Config.copy")
        shutil.copytree(config, partial, copy_function=shutil.copyfile, dirs_exist_ok=True)
        partial.replace(settings)
    # Last, because a save in place means that this was done.
    for source, temporary in zip(found, temporaries):
        temporary.replace(layout.saves / source.name)
    log.write(f"saves: {len(found)} file(s) copied from the original game, which keeps its own")


def usable_folder(folder: str | None) -> str:
    """Why a program could not keep its temporary files there, or an empty text."""
    if not folder:
        return "not set"
    if not os.path.isdir(folder):
        return "missing"
    try:
        with tempfile.TemporaryFile(dir=folder):
            return ""
    except OSError as error:
        return f"not writable, {type(error).__name__} (WinError {getattr(error, 'winerror', None) or error.errno})"


def child_environment(layout: Layout) -> dict:
    """The game keeps its saves in the user's Local AppData folder, which Windows derives from USERPROFILE. The two Steam values
    are the ones Steam itself sets: they mean nothing to a version without the Steam API, and the others would otherwise start again
    without the mod's arguments."""
    environment = dict(os.environ)
    for name in [name for name in environment if name.upper() in ("USERPROFILE", "LOCALAPPDATA", "APPDATA", "STEAMAPPID", "STEAMGAMEID")]:
        del environment[name]
    environment.update(USERPROFILE=str(layout.home), LOCALAPPDATA=str(layout.home / "AppData" / "Local"),
                       APPDATA=str(layout.home / "AppData" / "Roaming"), SteamAppId=steam_library.APP_ID, SteamGameId=steam_library.APP_ID)
    for name in ("TEMP", "TMP"):
        if usable_folder(environment.get(name)):
            environment[name] = str(layout.home / "AppData" / "Local" / "Temp")
    return environment


def environment_facts(layout: Layout, environment: dict) -> list[str]:
    """What the game gets from the launcher and what is wrong with it, without naming folders of the player."""
    missing = [rel for rel in PROFILE_FOLDERS if not (layout.home / rel).is_dir()]
    facts = [f"USERPROFILE, LOCALAPPDATA, APPDATA: the launcher's own profile, {'without ' + ', '.join(missing) if missing else 'complete'}"]
    for name in ("TEMP", "TMP"):
        value, before = environment.get(name), os.environ.get(name)
        whose = "the one of Windows" if value == before else f"the launcher's own, because the one of Windows is {usable_folder(before)}"
        facts.append(f"{name}: {whose}, {usable_folder(value) or 'usable'}")
    entries = [entry.strip('"') for entry in environment.get("PATH", "").split(os.pathsep) if entry]
    facts.append(f"PATH: {len(entries)} entries, {sum(not os.path.isdir(entry) for entry in entries)} of folders that do not exist")
    facts.append(f"longest name of a file the mod writes: {len(str(layout.saves / 'Saved' / 'SaveGames')) + 1 + LONGEST_EVENT_NAME} of 259 characters")
    return facts


PROBE = """import ctypes, uuid
path = ctypes.c_wchar_p()
folder = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID('F1B32785-6FBA-4FCF-9D55-7B8E7F157091').bytes_le)
code = ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(folder), 0, None, ctypes.byref(path))
print(ascii(path.value) if code == 0 else '')"""


def saves_are_isolated(layout: Layout) -> bool:
    """Asks Windows, in a child process with the game's environment, where the saves would go."""
    result = subprocess.run([sys.executable, "-I", "-B", "-c", PROBE], env=child_environment(layout), stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=30, creationflags=session.CREATE_NO_WINDOW)
    try:
        import ast
        answer = ast.literal_eval(result.stdout.strip())
    except (ValueError, SyntaxError):
        return False
    return isinstance(answer, str) and os.path.normcase(os.path.realpath(answer)) == os.path.normcase(str(layout.home / "AppData" / "Local"))


def assert_not_running(game: Path) -> None:
    open_games = processes.running_under(game)
    if open_games:
        raise LauncherError("It Takes Two is running. Close it first.", f"PID {', '.join(map(str, open_games))}", kind="running")


def default_settings() -> dict:
    return {**pg.load_profiles()["defaults"]["settings"], **PLAYER_SETTINGS}


def kept_settings(before: dict) -> dict:
    """The settings of an installation, with the ones this version adds."""
    return {**default_settings(), **before["settings"]}


def build(layout: Layout, game: Path, identity: dict, patched: dict, patches: dict, settings: dict, log: Log, fault=None,
          kept: dict[str, bytes] | None = None) -> dict:
    """Makes the mod's pak from the original and puts it in place. Needs the lock. `kept` are the game's other scripts when they are at hand."""
    needed, free = needed_space(layout, game), free_space(layout)
    log.write(f"space: {needed} bytes needed, {free} free")
    if needed > free:
        raise LauncherError(f"Not enough free space: {needed / MIB:.0f} MB needed, {free / MIB:.0f} MB available.", kind="space")
    began = time.monotonic()
    text = overlay.catalog(game, layout.catalog, log.write)
    files = overlay.compose(game, settings, identity["profile"], text, patched)
    originals = overlay.other_scripts(game, files, kept or {})

    def prepare_user() -> None:
        create_profile(layout)
        seed_saves(layout, original_saves(game), log)

    summary = {key: value if isinstance(value, int) else len(value) for key, value in patches.items() if key not in ("originals", "sources")}
    done = layout.overlay.replace(files, {
        **{key: identity[key] for key in ("profile", "steam_buildid", "fingerprints", "version", "known")}, "game": str(game), "mod_version": MOD_VERSION,
        "mod": overlay.mod_digest(), "rules": game_versions.RULES, "patches": summary, "settings": settings, "log": log.path.name,
        "installed_at": f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}", "tracked": overlay.tracked(game),
        "engine": overlay.engine(game), "sources": {rel: digest for rel, digest in patches["sources"].items()}}, prepare_user, fault, originals, began)
    log.write("installation complete: " + json.dumps(done))
    return done


def work_needed(layout: Layout, state: dict | None, game: Path, explicit: bool) -> tuple[str, list[str]]:
    """(why the mod has to be made again, or UP_TO_DATE; what shows it)."""
    if state is None:
        return "First installation", []
    if not same_folder(state["game"], game):
        return "Game installation changed", [f"from {state['game']}"]
    if explicit:
        return "Explicit reinstall", []
    problems = layout.overlay.problems(state)
    if problems:
        return "Missing overlay" if not layout.overlay.pak.is_file() else "Damaged overlay", problems
    changes = overlay.original_changes(state, overlay.tracked(game))
    if changes:
        return "Game content changed", changes
    digest = overlay.mod_digest()
    if state["mod"] != digest:
        return "Mod content changed", [f"installed {state['mod'][:12]}, now {digest[:12]}"]
    if "sources" not in state or "engine" not in state:
        return "Installed by an earlier launcher", []
    if state["engine"] != overlay.engine(game):
        return "Game content changed", [f"changed: {install_profile.EXE}"]
    return UP_TO_DATE, []


def put_in_place(layout: Layout, folder: Path, log: Log, wanted, cancelled, fault, explicit: bool = False) -> dict:
    """Installs the mod for the game in `folder`; `wanted` gives the settings from the ones of the installation before. Nothing is made
    again without a reason, and `explicit`, the player's own request, uses nothing of the installation before."""
    check_root(layout)
    began = time.monotonic()
    with Lock(layout):
        saved, progress.current = progress.current, Reporter(log, cancelled)
        try:
            layout.overlay.recover(log.write)
            game = choose(layout, folder)
            identity = identify(layout, game, log)
            previous = layout.overlay.read()
            settings = wanted(previous)
            reason, evidence = work_needed(layout, previous, game, explicit)
            if reason == UP_TO_DATE and settings != previous["settings"]:
                reason = "Settings changed"
            if reason == UP_TO_DATE and identity["version"] != previous["version"]:
                reason, evidence = "Game content changed", [f"{previous['version']}, now {identity['version']}"]
            log.write(f"preparation: {reason}")
            for line in evidence[:MOST_EVIDENCE]:
                log.write(f"  {line}")
            emit("preparing", reason=reason)
            if reason == UP_TO_DATE:
                save_source(layout, game)
                optimize_start(layout, game, log)
                return {"files": len(previous["files"]), "added": 0, "updated": 0, "removed": 0, "mode": "unchanged", "pak": previous["pak"]["size"]}
            progress.current.stage("Installing the mod")
            fresh = explicit or reason == "Game installation changed"
            kept = {} if fresh else layout.overlay.patched(previous, game)
            others = {} if fresh else layout.overlay.originals(previous, game)
            patched, report = game_versions.examine(game, identity, kept)
            log.write(f"  compatibility rules {game_versions.RULES}")
            for line in game_versions.report_lines(report):
                log.write(f"  {line}")
            if not identity["known"] or not report["compatible"]:
                write_diagnostic(layout, report, log)
            if not report["compatible"]:
                raise LauncherError(f"Could not install the mod. {game_versions.reason(report)}", *report["problems"], kind="unknown")
            done = build(layout, game, identity, patched, report["patches"], settings, log, fault, others)
            save_source(layout, game)
            if identity["steam_buildid"]:
                save_steam(layout, game, identity["steam_buildid"])
            elif previous and previous.get("steam_buildid"):
                save_steam(layout, previous["game"], previous["steam_buildid"])
            log.write(f"installed in {time.monotonic() - began:.2f} s, pak {'kept, its content is the same' if done['mode'] == 'unchanged' else 'written'}")
            optimize_start(layout, game, log, explicit)
            return done
        except (pg.PrepareError, OSError) as error:
            if isinstance(error, PermissionError):
                raise
            raise LauncherError("Could not install the mod.", f"{type(error).__name__}: {error}")
        finally:
            progress.current = saved


def install(layout: Layout, folder: Path, log: Log, cancelled=None, fault=None, explicit: bool = False) -> dict:
    def wanted(before: dict | None) -> dict:
        return {**default_settings(), **(before["settings"] if before else {}), **PLAYER_SETTINGS}
    return put_in_place(layout, folder, log, wanted, cancelled, fault, explicit)


def compatibility(layout: Layout, game: Path, links: dict[str, Path], log: Log) -> proton.Launch:
    """Proton ready to start a program that finds these folders in its Local AppData."""
    try:
        return proton.prepare(layout.root, game, links, log.write, needs_steam=bool(install_profile.steam_buildid(game)))
    except proton.Unavailable as error:
        raise LauncherError(error.message, *error.details, kind=error.kind) from None


def hidden_launch(layout: Layout, game: Path, home: Path, log: Log) -> game_launch.Direct:
    stage = types.SimpleNamespace(home=home, saves=home / "AppData" / "Local" / "ItTakesTwo")
    create_profile(stage)
    if not ON_WINDOWS:
        try:
            return compatibility(layout, game, {proton.SAVES: stage.saves, fast_start.STAGE_LINK: home.parent / "User"}, log)
        except LauncherError as error:
            raise fast_start.PreparationError("; ".join([error.message, *error.details])) from None
    if not saves_are_isolated(stage):
        raise fast_start.PreparationError("Windows would not keep the hidden run apart from the player's folders")
    return game_launch.Direct(child_environment(stage))


def game_launcher(layout: Layout, game: Path, log: Log) -> game_launch.Direct:
    """How this start of the game is made, only once it is certain that the mod's saves stay apart from the original ones."""
    if not ON_WINDOWS:
        return compatibility(layout, game, {proton.SAVES: layout.saves, proton.LOGS: layout.logs}, log)
    if not saves_are_isolated(layout):
        raise LauncherError("Could not start the game. Windows would not keep the mod's saves apart from the original ones.",
                            "Local AppData is set to a fixed folder for this Windows user", kind="saves")
    return game_launch.Direct(child_environment(layout))


def prepare_scripts(layout: Layout, game: Path, log: Log, repair: bool) -> None:
    state = layout.overlay.read()
    for line in layout.fast.settle(state, repair):
        log.write(line)
    layout.fast.clean()
    reason = layout.fast.wanted(state, free_space(layout))
    if not reason:
        prepared, why = layout.fast.status(state)
        log.write("prepared scripts: up to date" if prepared == fast_start.READY else f"prepared scripts: {prepared}, not tried again, {why}")
        return
    if open_games := processes.running_under(game):
        log.write(f"prepared scripts: left for the next PLAY, the game is running (PID {', '.join(map(str, open_games))})")
        return
    if not ON_WINDOWS:
        try:
            compatibility(layout, game, {}, log)
        except LauncherError as error:
            # Not a failure of these scripts: Steam may only be closed.
            log.write("; ".join([f"prepared scripts: left for the next PLAY, {error.message}", *error.details]))
            return
    log.write(f"prepared scripts: to be made, {reason}")
    emit("optimizing")
    needed, free = fast_start.needed_space(game, layout.overlay.pak), free_space(layout)
    log.write(f"space: {needed} bytes needed for a moment, {free} free")
    if needed > free:
        reason = f"not enough free space, {needed / MIB:.0f} MB needed for a moment, {free / MIB:.0f} MB available"
        layout.fast.record(state, fast_start.NO_SPACE, reason, needed=needed)
        log.write(f"prepared scripts: {reason}")
        return
    done = layout.fast.prepare(state, layout.overlay.pak, game, lambda home: hidden_launch(layout, game, home, log), log.write, reason)
    log.write(f"prepared scripts: made in {done['seconds']:.2f} s, {done['bytes']} bytes")


def optimize_start(layout: Layout, game: Path, log: Log, repair: bool = False) -> None:
    """Has the game compile the installed scripts once, without a window, for every later start. The mod is installed and complete before
    this and stays so whatever happens here: without the result the game compiles its scripts at the start. Needs the lock."""
    try:
        try:
            prepare_scripts(layout, game, log, repair)
        except script_cache.Unsupported as error:
            log.write(f"prepared scripts: not possible with this version of the game, {error}; the game compiles them at each start")
        except (fast_start.PreparationError, OSError, ValueError) as error:
            log.write(f"prepared scripts: failed, {error}; the game compiles them at each start")
        progress.current.stage("Finishing installation")
        progress.current.end()
    except progress.Cancelled:
        log.write("prepared scripts: cancelled by the user; the mod is installed and the next PLAY prepares them")


def uninstall(layout: Layout, log: Log, fault=None) -> None:
    """Takes away what the installation made and nothing else. The game's folder is remembered, so that installing again needs no search."""
    check_root(layout)
    with Lock(layout):
        layout.overlay.recover(log.write)
        state = layout.overlay.read()
        if state is None and not layout.overlay.pak.is_file():
            raise LauncherError("The mod is not installed.", kind="not_installed")
        if state is not None and Path(state["game"]).is_dir():
            assert_not_running(Path(state["game"]))
        users = layout.overlay.users() or (processes.file_users(layout.fast.pak) if layout.fast.pak.is_file() else [])
        if users:
            raise LauncherError("The mod is in use. Close the game first.", f"PID {', '.join(map(str, users))}", kind="running")
        if state is not None:
            save_source(layout, Path(state["game"]))
        try:
            removed = layout.overlay.remove(fault)
        except OSError as error:
            raise LauncherError("Could not remove the mod. It is still installed.", f"{type(error).__name__}: {error}")
        if layout.fast.remove():
            removed.append(layout.fast.pak.name)
        if not is_link(layout.catalog):
            layout.catalog.unlink(missing_ok=True)
        log.write(f"uninstalled: {', '.join(removed) or 'no pak was there'}; the game, saves, settings, backups and logs were kept")


def use_steam(layout: Layout, folder: Path, log: Log, cancelled=None, fault=None) -> dict:
    """Switches to the Steam installation found earlier, checked again now. What was installed stays when it cannot be used."""
    try:
        return install(layout, folder, log, cancelled, fault)
    except LauncherError as error:
        if error.kind not in ("not_game", "incomplete"):
            raise
        forget_steam(layout)
        raise LauncherError("Steam installation not found. It was moved, removed or is incomplete; use Detect Steam.",
                            error.message, *error.details, kind="steam_moved")


def installed_game(state: dict) -> Path:
    game = Path(state["game"])
    if not (game / install_profile.EXE).is_file():
        if not ON_WINDOWS and not game.parent.is_dir():
            raise LauncherError("The folder of the game is not available. Connect its drive, then try again.", str(game), kind="missing_game")
        raise LauncherError("Game executable not found.", str(game), kind="missing_game")
    return game


def update(layout: Layout, log: Log, cancelled=None, fault=None) -> dict:
    """Brings newer mod files, or a game that an update changed, into the installation there is."""
    state = layout.overlay.read()
    if state is None:
        raise LauncherError("The mod is not installed.", kind="not_installed")
    return put_in_place(layout, installed_game(state), log, kept_settings, cancelled, fault)


def is_busy(layout: Layout) -> bool:
    """Whether another command holds the lock, without making the file."""
    if not layout.lock.is_file():
        return False
    lock = Lock(layout)
    if not lock.acquire():
        return True
    lock.__exit__()
    return False


def version_of(source: str) -> str:
    """The version in the folder chosen last, before the mod is installed for it; empty when the game is no longer there."""
    if not source or game_versions.structure(Path(source)) is not None:
        return ""
    return game_versions.identify(Path(source))["version"]


def status(layout: Layout, log: Log) -> None:
    """The state the window opens with. No Steam file is read and nothing is written. The game is looked at only while nothing is
    installed for it, to name the version of the folder chosen last."""
    check_root(layout)
    state = layout.overlay.read()
    source = (state or {}).get("game") or load_config(layout).get("source") or ""
    if state is not None:
        outdated = state["mod"] != overlay.mod_digest() or state["settings"] != kept_settings(state)
        version = overlay.installed_version(state)
        emit("installed", mod=version, version=state["version"], buildid=state["steam_buildid"] or "", mod_outdated=int(outdated))
        log.write(f"installed: mod {version}, {state['version']}, profile {state['profile']}{', newer mod files available' if outdated else ''}")
    steam = known_steam(layout)
    if steam:
        emit("steam", **steam, in_use=int(same_folder(steam["path"], (state or {}).get("game"))))
    emit("folders", **{name: folder if folder.is_dir() else "" for name, folder in
                       (("mod", layout.overlay.pak.parent), ("saves", layout.saves), ("logs", layout.logs))})
    emit("source", path=source, version="" if state is not None else version_of(source), busy=int(is_busy(layout)), running=len(processes.running_under(Path(source))) if source else 0)


def discover(layout: Layout, log: Log, folder: Path) -> None:
    """Names every complete copy of the game in the chosen folder. A single one that cannot be used is also the failure shown."""
    if not str(folder).strip() or not Path(folder).is_absolute():
        raise LauncherError("Choose a folder.", kind="not_game")
    folder = Path(os.path.realpath(folder))
    own = (layout.root, ROOT)
    for path in own:
        if folder == path or path in folder.parents:
            check_source(layout, folder)
    found = game_discovery.search(folder, own)
    for line in found.lines():
        log.write(line)
    if not found.roots:
        failure = found.failure()
        raise LauncherError(failure["reason"], failure["game"], *failure["problems"], kind=failure["kind"])
    for game in found.roots:
        identity = identify(layout, game, log)
        emit("candidate", path=game, buildid=identity["steam_buildid"] or "", version=identity["version"], problem="")


def detect(layout: Layout, log: Log, folder: Path | None = None, registry=steam_library.read_registry) -> None:
    """Names the installs Steam lists, from Steam's own text files, or the ones in a chosen folder."""
    if folder is not None:
        discover(layout, log, folder)
        return
    installs, notes = steam_library.find_installs(registry)
    for note in notes:
        log.write(f"steam: {note}")
    state, usable = layout.overlay.read(), None
    for found in installs:
        problem = found.problem
        if not problem:
            rejected = game_versions.structure(found.path)
            problem = rejected["reason"] if rejected else ""
        log.write(f"steam: {found.path}, build {found.buildid or 'unknown'}, manifests {found.manifests or 'none'}{', ' + problem if problem else ''}")
        if not problem and usable is None:
            usable = found
        emit("candidate", path=found.path, buildid=found.buildid, version=f"Steam build {found.buildid}" if found.buildid else "", problem=problem,
             in_use=int(same_folder(os.path.realpath(found.path), (state or {}).get("game"))))
    # Kept only beside an installation, where the window offers to switch to it.
    if state is not None:
        check_root(layout)
        if usable:
            save_steam(layout, usable.path, usable.buildid)
        else:
            forget_steam(layout)


def report(layout: Layout, args: argparse.Namespace) -> None:
    """One command of the Bug Report page."""
    cancel = report_http.Cancel()
    if args.command in ("report-send", "report-dump"):
        # A launcher that closes lets the sending finish; only the player's Cancel stops it.
        threading.Thread(target=watch_cancel, args=(cancel,), daemon=True).start()
    state = layout.overlay.read()
    if state is not None:
        state = {**state, "mod_version": overlay.installed_version(state)}
    games = [(state or {}).get("game"), load_config(layout).get("source"), (known_steam(layout) or {}).get("path")]
    flow = report_flow.ReportFlow(layout, emit, state, games, is_busy(layout), cancel)
    commands = {
        "report-sources": lambda: flow.sources(report_flow.window_pid()),
        "report-prepare": lambda: flow.prepare(args.source, args.text, args.f5, args.dump, args.keep),
        "report-send": lambda: flow.send(args.digest),
        "report-dump": lambda: flow.retry_dump(args.ticket),
        "report-refresh": flow.refresh,
        "report-seen": lambda: flow.seen(args.ticket),
        "report-forget": lambda: flow.forget(args.ticket),
        "report-feedback": lambda: flow.feedback(args.ticket, args.answer),
        "report-read": lambda: flow.read(args.ticket),
    }
    try:
        commands[args.command]()
    except bug_report.ReportError as error:
        raise LauncherError(str(error), kind="report") from None
    except report_service.ServiceError as error:
        raise LauncherError(error.message, error.detail, kind=error.kind) from None
    except BlockingIOError as error:
        raise LauncherError("Another report is still being sent. Wait a moment and try again.", str(error), kind="busy") from None


def backup_saves(layout: Layout, log_path: Path, line) -> None:
    saves = sorted(layout.saves.glob("*.Nuts"))
    if not saves:
        line(f"[session] no save files found in {layout.saves}")
        return
    base = layout.logs / "save_backups" / log_path.stem
    target, copy = base, 2
    while target.exists():
        target, copy = base.with_name(f"{base.name}_{copy}"), copy + 1
    target.mkdir(parents=True)
    for save in saves:
        shutil.copy2(save, target / save.name)
    line(f"[session] backed up {len(saves)} save file(s) to {target}")


def ready_game(layout: Layout, state: dict) -> Path:
    """The original the mod was installed for. Only the few files the mod depends on are looked at, by size and time."""
    game = installed_game(state)
    check_source(layout, game)
    changes = overlay.original_changes(state, overlay.tracked(game))
    if changes:
        raise LauncherError("The game was updated. The mod has to be installed again.", *changes[:40], kind="game_changed")
    problems = layout.overlay.problems(state)
    if problems:
        raise LauncherError("The mod files are damaged. The mod has to be installed again.", *problems, kind="damaged")
    return game


def start_failure(outcome: session.Outcome, executable: Path, details: list[str]) -> LauncherError:
    """What the player is told when Windows did not create the game's process."""
    code = outcome.winerror
    if code == start_diagnosis.ERROR_ELEVATION_REQUIRED:
        cause, scopes = outcome.elevation or "unknown", start_diagnosis.scope_text(outcome.admin_scopes)
        details = [*details, f"cause: {start_diagnosis.CAUSES[cause]}{f' ({scopes})' if scopes else ''}"]
        if cause == "compatibility":
            return LauncherError("Administrator permission required. This game is configured to run as administrator. "
                                 "To keep your mod saves separate, disable this setting.", *details, kind="admin_setting",
                                 path=executable, all_users=int("machine" in outcome.admin_scopes))
        return LauncherError(f"Windows requires administrator permission to start this game. {ADMIN_REASONS[cause]} To keep your mod saves "
                             "separate, the launcher does not run the game as administrator; choose another installation, such as the Steam version.",
                             *details, kind="admin", path=executable)
    if code in (start_diagnosis.ERROR_FILE_NOT_FOUND, start_diagnosis.ERROR_PATH_NOT_FOUND):
        return LauncherError("Game executable not found.", *details, kind="missing_game", path=executable)
    if code == start_diagnosis.ERROR_ACCESS_DENIED:
        return LauncherError(f"{SYSTEM} denied access to the game. Check that your antivirus or the folder's permissions let ItTakesTwo.exe run.",
                             *details, kind="start", path=executable)
    reason = f" Windows reported error {code}; the log has the details." if code else "" if ON_WINDOWS else " The compatibility tool of Steam could not be run."
    return LauncherError(f"Could not start the game.{reason}", *details, kind="start", path=executable)


def without_mod(outcome: session.Outcome, details: list[str]) -> LauncherError | None:
    """Under Proton nothing tells the player why the game closed, so the window does. None after an ordinary session."""
    ran = outcome.game_seconds or outcome.seconds
    if outcome.state == session.NEVER_APPEARED:
        return LauncherError("Proton ended before the game started. Start It Takes Two once from Steam, then close it and try again.", *details, kind="start")
    if outcome.state == session.TIMED_OUT:
        return LauncherError("The game did not start in time. Close Steam, open it again and press PLAY.", *details, kind="start")
    if outcome.state == session.CRASHED or outcome.code and outcome.state != session.INTERRUPTED:
        reached = "" if outcome.events else " before the mod answered"
        return LauncherError(f"The game closed with an error after {ran:.0f} seconds{reached}. The Bug Report page has the log of this session.", *details, kind="start")
    if outcome.state == session.UNPROVEN or not outcome.events and outcome.seconds < session.QUICK_SECONDS:
        return LauncherError(f"The game closed after {ran:.0f} seconds, before the mod answered. The Bug Report page has the log of this session.", *details, kind="start")
    return None


def scripts_facts(layout: Layout, usable: bool, why: str) -> list[str]:
    """What this start of the game does about its scripts, and what the installation spent on them once."""
    data, pak = layout.fast.read(), (layout.overlay.read() or {}).get("pak", {})
    facts = [f"game scripts: {data['origin'] if usable else f'compiled by the game at this start, {why}'}"]
    if usable:
        facts += [f"prepared scripts: found, made {data['made']} because {data['why']}, {data['pak']['size']} bytes",
                  "prepared scripts: compatible with this program, its bindings and the installed mod",
                  "prepared scripts: used again, the engine confirmed them before" if data.get("confirmed") else "prepared scripts: used for the first time"]
    else:
        facts += [f"prepared scripts: rejected, {why}" if data else f"prepared scripts: none, {why}", "conventional compilation is used"]
    if "seconds" in pak:
        facts.append(f"one-time cost, mod pak: {pak['seconds']:.1f} s")
    if timings := data.get("timings"):
        facts.append(f"one-time cost, prepared scripts: {sum(timings.values()):.1f} s ({', '.join(f'{name} {seconds:.1f} s' for name, seconds in timings.items())})")
    return facts


def play(layout: Layout, log: Log, executable: Path | None = None, arguments: list[str] | None = None, now: bool = False) -> int:
    """Starts the game with the mod. Unless told to start `now`, it first asks for an update that prepares the scripts, when they need it."""
    check_root(layout)
    began = time.monotonic()
    with Lock(layout):
        layout.overlay.recover(log.write)
        state = layout.overlay.read()
        if state is None:
            raise LauncherError("The mod is not installed.", kind="not_installed")
        game = ready_game(layout, state)
        assert_not_running(game)
        if not now and (reason := layout.fast.wanted(state, free_space(layout))):
            raise LauncherError("The game has to be prepared first.", reason, kind="unprepared")
        create_profile(layout)
        launch = game_launcher(layout, game, log)
        path = reserve_log(layout.logs, "it_takes_one")
        header = session.SessionLog(path)
        now = datetime.datetime.now().astimezone()
        header.write(f"[session] It Takes One {overlay.installed_version(state)}, profile {state['profile']}, Steam build {state['steam_buildid'] or 'none'}")
        header.write(f"[session] started {now:%Y-%m-%d %H:%M:%S} {now:%z}, launcher log {log.path.name}, installed by {state.get('log', 'an earlier launcher')}")
        for line in game_versions.identity_lines(identify(layout, game, log)):
            header.write(f"[session] {line}")
        header.write(f"[session] compatibility rules {state.get('rules', 'of an earlier launcher')}, patches {json.dumps(state.get('patches', {}))}")
        header.write(f"[session] mod {layout.overlay.pak} ({state['installed_at']}), {len(state['files'])} files, {state['pak']['size']} bytes, sha256 {state['pak']['sha256']}")
        for rel, digest in state["fingerprints"].items():
            header.write(f"[session] fingerprint {rel} {digest}")
        header.write(f"[session] settings {json.dumps(state['settings'], separators=(',', ':'))}")
        movie = game / OPENING_VIDEO
        header.write(f"[session] {start_watch.movie_fact(movie)}")
        layout.fast.clean()
        checking = time.monotonic()
        fast, why = layout.fast.usable(state, game)
        header.write(f"[session] prepared scripts: checked in {time.monotonic() - checking:.3f} s")
        for fact in scripts_facts(layout, fast, why):
            header.write(f"[session] {fact}")
        emit("scripts", ready=int(fast))
        log.write("game scripts: prepared before" if fast else f"game scripts: compiled at this start, {why}")
        backup_saves(layout, path, header.write)
        for fact in environment_facts(layout, launch.environment) if ON_WINDOWS else linux_facts.lines(MOD_VERSION):
            header.write(f"[session] environment {fact}")
        header.close()
        untouched = original_saves(game)
        before = saves_signature(untouched)
        log.write(f"ready to start after {time.monotonic() - began:.2f} s, session log {path.name}")

        def on_start(pid: int) -> None:
            log.write(f"game started, PID {pid}")
            emit("started", pid=pid, log=path)

        options = [*([] if fast else overlay.LAUNCH_ARGUMENTS), f"-UserDir={launch.path(layout.saves)}"] if executable is None else list(arguments or [])
        program = executable or game / install_profile.EXE
        outcome = session.run(argparse.Namespace(log=str(path), save_dir=str(layout.saves), exe=str(program), pak=layout.overlay.pak, abslog=executable is None,
                                                 follow=executable is None, arguments=options, launch=launch, on_start=on_start,
                                                 movie=movie if movie.is_file() else None, scripts=layout.fast.read()["origin"] if fast else "", from_play=True,
                                                 on_stage=lambda stage: emit("game", stage=stage)))
        try:
            session.prune_events(layout.logs / "ito_events")
        except OSError as error:
            log.write(f"old event files stay: {error}")
        changed = {name for name, _value in before.items() ^ saves_signature(untouched).items()}
        if changed:
            log.write(f"warning: {len(changed)} file(s) of the original saves changed while the mod ran; the mod does not write there, another copy of the game or Steam's cloud may have")
        code = outcome.code_text()
        if outcome.state == session.NOT_CREATED:
            log.write(f"session {path.name}: {outcome.state}, {outcome.error or 'unknown error'}")
        else:
            log.write(f"session {path.name}: {outcome.state}, exit code {code}, {outcome.seconds:.0f} s{', ' + outcome.error if outcome.error else ''}")
        if outcome.scripts:
            log.write(f"the mod ran from scripts: {outcome.scripts}")
        details = [outcome.error or f"exit code {code}", f"{outcome.state}; see {path.name} in the logs folder"]
        if outcome.restarted and outcome.state != session.MOD_CONFIRMED:
            raise LauncherError("Could not start the game with the mod. The game closed and started again by itself.", *details, kind="start")
        if outcome.state == session.NOT_CREATED:
            raise start_failure(outcome, program, details)
        refused = ""
        if fast and outcome.state != session.INTERRUPTED:
            refused = layout.fast.judge(outcome.scripts, outcome.events, outcome.code, outcome.seconds, outcome.crash_reports > 0)
        if refused:
            log.write(f"prepared scripts dropped: {refused}")
            if not outcome.events:
                raise LauncherError("The game closed while it was starting. Press PLAY to start it again.", refused, *details, kind="scripts")
        if launch.indirect and (failure := without_mod(outcome, details)):
            raise failure
        if outcome.code != 0:
            # The game or Windows has told the player already; the line lets the bug report find the attempt.
            log.write(f"error: the game ended with {details[0]}; {details[1]}")
        return outcome.code


def check(layout: Layout, log: Log) -> None:
    """What a start needs, looked at without starting anything, for a terminal."""
    facts = [f"folder: {layout.root}", f"space: {free_space(layout) / MIB:.0f} MB free"]
    if not ON_WINDOWS:
        facts += linux_facts.lines(MOD_VERSION)
        facts.append(f"certificates: {next(iter(tls_authorities.files()), 'none')}")
        source = (layout.overlay.read() or {}).get("game") or load_config(layout).get("source") or (known_steam(layout) or {}).get("path")
        steams = proton.steam_folders()
        facts += [f"Steam: {path}{', Flatpak' if steam_library.is_flatpak(path) else ''}" for path in steams] or ["Steam: not found"]
        try:
            steam, libraries = proton.steam_of(Path(source or "/"), steams)
            tool = proton.select(steam, libraries)
            runtime = proton.runtime_of(tool, libraries)
            facts.append(f"Steam client: {'open' if proton.steam_process(steam) else 'closed'}")
            facts += [f"Proton: {tool.name} ({tool.version()}), {tool.why}", f"container: {runtime.name if runtime else 'none'}"]
        except (proton.Unavailable, OSError, ValueError) as error:
            facts.append(f"Proton: {error}")
    for fact in facts:
        log.write(fact)
        emit("fact", text=session.redact(fact))


def watch_input(cancelled: threading.Event, closing_cancels: bool = True) -> None:
    """The window asks to stop with a line and, for work that changes something, by closing the pipe."""
    try:
        while data := os.read(0, 256):
            if b"cancel" in data:
                cancelled.set()
                return
    except OSError:
        pass
    if closing_cancels:
        cancelled.set()


def watch_cancel(cancel: report_http.Cancel) -> None:
    asked = threading.Event()
    watch_input(asked, closing_cancels=False)
    if asked.is_set():
        cancel()


def open_log(layout: Layout, chosen: Path | None) -> Log:
    if chosen is not None:
        path = Path(os.path.realpath(chosen))
        if path.parent != layout.logs or not LOG_NAME.match(path.name) or not path.is_file():
            raise LauncherError("Internal error: unexpected log file.")
        return Log(path)
    log = Log(reserve_log(layout.logs, "launcher"))
    log.write(f"It Takes One launcher, mod {MOD_VERSION}, folder {layout.root}")
    emit("log", path=log.path)
    return log


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["check", "status", "detect", "install", "update", "uninstall", "play", *REPORT_COMMANDS])
    parser.add_argument("--root", type=Path, default=ROOT.parent)
    parser.add_argument("--game", type=Path)
    parser.add_argument("--steam", action="store_true", help="install: --game is the Steam installation found earlier")
    parser.add_argument("--reinstall", action="store_true", help="install: make everything again, also what did not change")
    parser.add_argument("--now", action="store_true", help="play: start without preparing anything first")
    parser.add_argument("--log", type=Path, help="the launcher log to continue")
    parser.add_argument("--source", default="", help="report-prepare: the log the report is about")
    parser.add_argument("--text", default="", help="report-prepare: the player's description")
    parser.add_argument("--f5", default="", help="report-prepare: an F5 report of the same session")
    parser.add_argument("--dump", action="store_true", help="report-prepare: attach the crash report of the session")
    parser.add_argument("--keep", default="", help="report-prepare: the digest of the draft whose log is used again")
    parser.add_argument("--digest", default="", help="report-send: the draft to send")
    parser.add_argument("--ticket", default="", help="report-*: a report sent from this PC")
    parser.add_argument("--answer", default="", choices=["", *report_flow.ANSWERS], help="report-feedback: the player's answer")
    args = parser.parse_args(argv)
    if args.command == "install" and args.game is None:
        parser.error("--game is required")
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", newline="\n")
    sys.stdout = QuietStream(sys.stdout)
    layout = Layout(args.root)
    log = None
    try:
        if args.command in REPORT_COMMANDS:
            report(layout, args)
            emit("result", ok=1)
            return EXIT_OK
        log = open_log(layout, args.log)
        if args.command in ("install", "update", "detect"):
            cancelled = threading.Event()
            threading.Thread(target=watch_input, args=(cancelled, args.command != "detect"), daemon=True).start()
        if args.command == "check":
            check(layout, log)
        elif args.command == "status":
            status(layout, log)
        elif args.command == "detect":
            saved, progress.current = progress.current, Reporter(log, cancelled.is_set)
            try:
                detect(layout, log, args.game)
            finally:
                progress.current = saved
        elif args.command == "install":
            if args.steam:
                use_steam(layout, args.game, log, cancelled.is_set)
            else:
                install(layout, args.game, log, cancelled.is_set, explicit=args.reinstall)
        elif args.command == "update":
            update(layout, log, cancelled.is_set)
        elif args.command == "uninstall":
            uninstall(layout, log)
        else:
            play(layout, log, now=args.now)
        emit("result", ok=1)
        return EXIT_OK
    except progress.Cancelled:
        log.write("cancelled by the user")
        emit("result", ok=0, kind="cancelled", message="Search cancelled." if args.command == "detect" else "Installation cancelled.")
        return EXIT_CANCELLED
    except LauncherError as error:
        failure = error
    except PermissionError as error:
        failure = LauncherError(f"{SYSTEM} denied access to a file. Move the launcher to a folder you can write to.", str(error), kind="access")
    except (pg.PrepareError, OSError, ValueError) as error:
        failure = LauncherError("The operation failed.", f"{type(error).__name__}: {error}")
    except Exception as error:  # noqa: BLE001 - the window always gets an answer and the log the reason
        failure = LauncherError("Unexpected error.", f"{type(error).__name__}: {error}")
    if log is not None:
        log.write(f"error: {failure.message}")
        for line in failure.details:
            log.write(f"  {line}")
    emit("result", ok=0, kind=failure.kind, message=failure.message, details=session.redact("\n".join(failure.details)), **failure.fields)
    return EXIT_FAIL


if __name__ == "__main__":
    sys.exit(main())
