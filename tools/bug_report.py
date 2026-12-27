"""What a bug report holds: the log the player chose with the diagnostics of the same session, and what is known of that session.

Everything passes the privacy filter before it is shown. Saves, screenshots, scripts and game files are never read; a crash dump is only
measured here and sent as it is when the player attaches it.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import crash_report  # noqa: E402
import linux_facts  # noqa: E402
import session  # noqa: E402
import start_times  # noqa: E402
from common import MOD_VERSION, is_link  # noqa: E402
from report_privacy import Scrubber  # noqa: E402

SESSION_LOG = re.compile(r"^it_takes_one_\d{3,}\.log$")
LAUNCHER_LOG = re.compile(r"^launcher_\d{3,}\.log$")
VERSION_LOG = re.compile(r"^game_version_\d{3,}\.log$")
HELPER_LOG = "launcher_helper.log"  # written by the window when a command of the launcher could not answer
WINDOW_LOG = "launcher_window.log"  # what the window did, opening after opening
NAMED_VERSION_LOG = re.compile(r"\bgame_version_\d{3,}\.log\b")
# What the updater writes in the window log. A helper that failed is told as "previous update" by the next opening.
UPDATE_LINE = re.compile(r" window \d+: (?:Update |previous update: )")
UPDATE_FAILED = re.compile(r" window \d+: (?:Update error: |previous update: )")
UPDATE_WORKED = re.compile(r" window \d+: Update (?:helper started|downloaded and verified: )")
UPDATE_DAYS = datetime.timedelta(days=7)
UPDATE_LINES = 150
NAMED_LAUNCHER_LOG = re.compile(r"^\[session\] started .*?launcher log (launcher_\d{3,}\.log)", re.M)
CRASH_FOLDER = re.compile(r"^UE4CC-[\w-]{1,120}$")
STAMP = re.compile(r"^(\d{4}-\d\d-\d\d [\d:]{8})")
SHORTEST_DESCRIPTION, LONGEST_DESCRIPTION = 10, 500
MOST_SESSIONS, MOST_LAUNCHER_LOGS, MOST_F5 = 5, 3, 5
MOST_LOG_BYTES = 64 * 1024
SECTION_BYTES = {"f5": 12 * 1024, "launcher": 10 * 1024, "version": 8 * 1024, "window": 4 * 1024, "helper": 2 * 1024, "update": 12 * 1024}
HEAD_LINES = 40  # who and what: versions, fingerprints and settings
READ_BYTES = 512 * 1024
SMALLEST_DUMP, LARGEST_DUMP = 32, 8 * 1024 * 1024
NEAR = datetime.timedelta(seconds=30)
LIMITS = {"mod_version": 32, "build": 96, "game_version": 96, "game_build": 96, "game_profile": 64, "compatibility": 320, "overlay": 240, "scripts": 320, "settings": 480,
          "start_times": 480, "operating_system": 96, "cpu": 128, "gpu": 240, "ram": 32, "resolution": 96, "dpi": 48, "renderer": 160, "window_state": 240, "chapter": 96,
          "checkpoint": 160, "character": 96, "companion": 320, "puzzle": 320, "last_events": 1600, "outcome": 160, "exit_code": 64, "crash": 6000}
LABELS = {"mod_version": "Mod version", "launcher_version": "Launcher version", "build": "Launcher build", "game_version": "Game version", "game_build": "Game build",
          "game_profile": "Script profile", "compatibility": "Script compatibility", "overlay": "Mod files", "scripts": "Script cache", "start_times": "Start times",
          "settings": "Mod settings", "operating_system": "Operating system", "cpu": "Processor", "gpu": "Graphics", "ram": "Memory", "resolution": "Resolution",
          "dpi": "Display scale", "renderer": "Launcher renderer", "window_state": "Game window", "chapter": "Chapter", "checkpoint": "Checkpoint", "character": "Character",
          "companion": "Companion", "puzzle": "Puzzle", "f5_report": "F5 report", "last_events": "Last events", "outcome": "Session result", "exit_code": "Exit code",
          "crash": "Crash information", "problem_type": "Problem type", "log_file": "Log file", "log_clipped": "Log shortened"}


class ReportError(ValueError):
    """The message is shown to the player."""


@dataclass
class Source:
    path: Path
    game: bool  # a session of the game, or a launcher log of an attempt without one
    marker: str
    crash: bool = False
    dump: "Dump | None" = None
    update: bool = False  # the last update of the launcher failed: its log goes along


@dataclass
class Dump:
    folder: str
    bytes: int


@dataclass
class PuzzleReport:
    id: str
    folder: Path
    session: str  # the session log it was taken in
    facts: dict

    def fact(self, name: str) -> str:
        value = self.facts.get(name, "")
        return "" if str(value).lower() in ("none", "none identified") else str(value)


def _files(folder: Path, pattern: re.Pattern) -> list[Path]:
    """Regular files of a real folder, newest first."""
    if is_link(folder) or not folder.is_dir():
        return []
    found = [path for path in folder.iterdir() if pattern.match(path.name) and path.is_file() and not is_link(path)]
    return sorted(found, key=lambda path: (path.stat().st_mtime_ns, path.name), reverse=True)


def _own_file(path: Path) -> bool:
    return path.is_file() and not is_link(path) and not is_link(path.parent)


def written(path: Path) -> str:
    return f"{datetime.datetime.fromtimestamp(path.stat().st_mtime):%Y-%m-%d %H:%M}"


def size_text(count: int) -> str:
    return f"{count} bytes" if count < 1024 else f"{count / 1024:.0f} KB" if count < 1024 ** 2 else f"{count / 1024 ** 2:.1f} MB"


def read_text(path: Path) -> str:
    """The start and the end of a log; a long session is not read whole."""
    with open(path, "rb") as handle:
        size = os.fstat(handle.fileno()).st_size
        if size <= 2 * READ_BYTES:
            return handle.read().decode("utf-8", "replace")
        head = handle.read(READ_BYTES).rpartition(b"\n")[0]
        handle.seek(size - READ_BYTES)
        tail = handle.read().partition(b"\n")[2]
    return (head + b"\n[...]\n" + tail).decode("utf-8", "replace")


def _beginning(path: Path) -> str:
    with open(path, "rb") as handle:
        return handle.read(4096).decode("utf-8", "replace")


def excerpt(text: str, room: int) -> tuple[str, bool]:
    """The first lines and as many of the last as fit in `room` bytes, and whether lines were left out."""
    if len(text.encode()) <= room:
        return text, False
    lines = text.split("\n")
    room -= 40  # the note of what is missing
    head, tail, half = [], [], room // 2
    for line in lines[:HEAD_LINES]:
        if room - len(line.encode()) - 1 < half:
            break
        room -= len(line.encode()) + 1
        head.append(line)
    for line in reversed(lines[len(head):]):
        room -= len(line.encode()) + 1
        if room < 0:
            break
        tail.append(line)
    return "\n".join([*head, f"[... {len(lines) - len(head) - len(tail)} lines left out ...]", *reversed(tail)]), True


def puzzle_reports(logs: Path) -> list[PuzzleReport]:
    """The reports F5 made in the game, newest first."""
    root = logs / session.REPORTS
    if is_link(logs) or is_link(root) or not root.is_dir():
        return []
    folders = [folder for folder in root.iterdir() if session.REPORT_ID.match(folder.name) and not is_link(folder) and _own_file(folder / f"{folder.name}.txt")]
    folders.sort(key=lambda folder: ((folder / f"{folder.name}.txt").stat().st_mtime_ns, folder.name), reverse=True)
    found = []
    for folder in folders:
        data = {}
        try:
            if _own_file(folder / f"{folder.name}.json"):
                data = json.loads((folder / f"{folder.name}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        data = data if isinstance(data, dict) else {}
        named = re.search(r"\((it_takes_one_\d{3,}\.log)\)", read_text(folder / f"{folder.name}.txt")[:1024])
        facts = data.get("context") if isinstance(data.get("context"), dict) else {}
        found.append(PuzzleReport(folder.name, folder, named[1] if named else "", facts))
    return found


def crash_dump(saves: Path, text: str) -> Dump | None:
    """The minidump the session log names, looked for only among the game's own crash reports."""
    for name in reversed(re.findall(r"^\[crash\] minidump: .*?([^\\/\r\n]+)[\\/]" + re.escape(crash_report.MINIDUMP) + r" \(", text, re.M)):
        path = dump_path(saves, name)
        if path is not None:
            size = path.stat().st_size
            with open(path, "rb") as handle:
                if handle.read(4) == b"MDMP" and SMALLEST_DUMP <= size <= LARGEST_DUMP:
                    return Dump(name, size)
    return None


def dump_path(saves: Path, folder: str) -> Path | None:
    crashes = saves / "Saved" / "Crashes"
    path = crashes / folder / crash_report.MINIDUMP
    return path if CRASH_FOLDER.match(folder) and not is_link(crashes) and _own_file(path) else None


def _started(text: str) -> datetime.datetime | None:
    match = re.search(r"^\[session\] started (\d{4}-\d\d-\d\d [\d:]{8})", text, re.M)
    return datetime.datetime.fromisoformat(match[1]) if match else None


def opened_at(logs: Path, window_pid: int) -> datetime.datetime | None:
    """When the launcher window that asks was opened, from its own log."""
    path = logs / WINDOW_LOG
    if is_link(logs) or not _own_file(path):
        return None
    found = re.findall(rf"^(\S+ \S+?)(?:\.\d+)? window {window_pid}: opening", read_text(path), re.M)
    return datetime.datetime.fromisoformat(found[-1]) if found else None


def update_problem(logs: Path) -> bool:
    """Whether the last thing the window log tells about an update, not long ago, is a failure."""
    path = logs / WINDOW_LOG
    if is_link(logs) or not _own_file(path):
        return False
    for line in reversed(read_text(path).splitlines()):
        if UPDATE_WORKED.search(line):
            return False
        if UPDATE_FAILED.search(line):
            stamp = STAMP.match(line)
            return stamp is not None and datetime.datetime.now() - datetime.datetime.fromisoformat(stamp[1]) < UPDATE_DAYS
    return False


def sources(logs: Path, saves: Path, playing: bool = False, opened: datetime.datetime | None = None) -> list[Source]:
    """The logs a report can be about, newest first: the last sessions of the game, those F5 was used in, and the attempts that never had
    a game process."""
    every = _files(logs, SESSION_LOG)
    with_f5 = {report.session for report in puzzle_reports(logs)[:MOST_F5]}
    chosen = every[:MOST_SESSIONS] + [path for path in every[MOST_SESSIONS:] if path.name in with_f5]
    found = []
    for path in chosen:
        text = read_text(path)
        started = _started(text)
        newest = path == every[0]
        marker = ("Playing now" if newest and playing and "\n[session] result: " not in text else "Current launcher session" if opened and started and started >= opened else
                  "Last gameplay" if newest else "Gameplay session")
        found.append(Source(path, True, marker, "\n[crash] " in text, crash_dump(saves, text)))
    launched = {match[1] for path in every if (match := NAMED_LAUNCHER_LOG.search(_beginning(path)))}
    alone = [path for path in _files(logs, LAUNCHER_LOG) if path.name not in launched]
    failed = [path for path in alone if re.search(r"^\S+ \S+ error: ", read_text(path), re.M)]
    for path in (failed or ([] if found else alone))[:MOST_LAUNCHER_LOGS]:
        found.append(Source(path, False, "Problem before the game started" if path in failed else "Launcher only"))
    if update_problem(logs) and (launcher := _files(logs, LAUNCHER_LOG)[:1]):
        listed = next((source for source in found if source.path == launcher[0]), None)
        if listed is None:
            found.append(listed := Source(launcher[0], False, ""))
        listed.update = True
        if listed.path not in failed:
            listed.marker = "Update problem"
    return sorted(found, key=lambda source: source.path.stat().st_mtime_ns, reverse=True)


def _launcher_part(text: str, name: str) -> str:
    """The lines of a launcher log that belong to one session of the game: from the end of the one before to the start of the next."""
    lines = text.splitlines()
    own = next((index for index, line in enumerate(lines) if f"session log {name}" in line), None)
    if own is None:
        return text
    ends = [index for index, line in enumerate(lines[:own]) if re.search(r" session it_takes_one_\d+\.log: ", line)]
    starts = [index for index, line in enumerate(lines[own + 1:], own + 1) if re.search(r" session log it_takes_one_\d+\.log", line)]
    first = ends[-1] + 1 if ends else 0
    return "\n".join([*lines[:1 if first else 0], *lines[first:starts[0] if starts else len(lines)]])


def _between(text: str, first: datetime.datetime, last: datetime.datetime) -> str:
    kept = []
    for line in text.splitlines():
        stamp = STAMP.match(line)
        if stamp and first <= datetime.datetime.fromisoformat(stamp[1]) <= last:
            kept.append(line)
    return "\n".join(kept)


def related(logs: Path, path: Path, text: str) -> list[tuple[str, str, str]]:
    """(kind, title, text) of what else was written about the same session, and only about it."""
    found = []
    closed = datetime.datetime.fromtimestamp(path.stat().st_mtime)
    if SESSION_LOG.match(path.name):
        began = _started(text)
        named = NAMED_LAUNCHER_LOG.search(text[:READ_BYTES])
        launcher = logs / named[1] if named else None
        if launcher is not None and _own_file(launcher):
            part = _launcher_part(read_text(launcher), path.name)
            found.append(("launcher", f"LAUNCHER LOG  {launcher.name}", part))
    else:
        part = text
        stamp = STAMP.match(text)
        began = datetime.datetime.fromisoformat(stamp[1]) if stamp else None
    names = dict.fromkeys(NAMED_VERSION_LOG.findall("\n".join([text, *[body for _kind, _title, body in found]])))
    for name in list(names)[-2:]:
        if _own_file(logs / name):
            found.append(("version", f"GAME VERSION  {name}", read_text(logs / name)))
    if began is not None:
        window, helper = logs / WINDOW_LOG, logs / HELPER_LOG
        if _own_file(window) and (lines := _between(read_text(window), began - NEAR, closed + NEAR)):
            found.append(("window", f"LAUNCHER WINDOW  {WINDOW_LOG}", lines))
        if _own_file(helper) and began - NEAR <= datetime.datetime.fromtimestamp(helper.stat().st_mtime) <= closed + NEAR:
            found.append(("helper", f"LAUNCHER HELPER  {HELPER_LOG}", read_text(helper)))
    return found


def system_facts() -> dict[str, str]:
    if sys.platform != "win32":
        return linux_facts.system_facts()
    import ctypes
    import winreg

    def value(path: str, name: str) -> str:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
                return str(winreg.QueryValueEx(key, name)[0]).strip()
        except OSError:
            return ""

    version = sys.getwindowsversion()
    facts = {"operating_system": f"Windows {11 if version.build >= 22000 else version.major} (build {version.build})",
             "cpu": value(r"HARDWARE\DESCRIPTION\System\CentralProcessor\0", "ProcessorNameString")}

    class MemoryStatus(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(name, ctypes.c_ulonglong) for name in "abcdefg"]

    memory = MemoryStatus(length=ctypes.sizeof(MemoryStatus))
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):
        facts["ram"] = f"{memory.a / 1024 ** 3:.0f} GB"
    cards, seen = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}", {}
    for index in range(16):
        card = f"{cards}\\{index:04d}"
        if name := value(card, "DriverDesc"):
            seen.setdefault(name, value(card, "DriverVersion") or "unknown")
    facts["gpu"] = "; ".join(f"{name}, driver {driver}" for name, driver in seen.items())
    mode = ctypes.create_string_buffer(220)  # DEVMODEW: its size at 68, the pixels at 172 and 176, the frequency at 184
    mode[68:70] = (220).to_bytes(2, "little")
    if ctypes.windll.user32.EnumDisplaySettingsW(None, -1, mode):
        width, height, rate = (int.from_bytes(mode[at:at + 4], "little") for at in (172, 176, 184))
        facts["resolution"] = f"{width}x{height}, {rate} Hz"
    return facts


def installed_facts(state: dict | None) -> dict[str, str]:
    """What is installed now, for a log that says nothing of it because no game was started."""
    if state is None:
        return {}
    build = state.get("steam_buildid")
    return {"mod_version": state["mod_version"], "game_version": state["version"], "game_build": f"Steam build {build}" if build else "", "game_profile": state["profile"],
            "compatibility": _patches(state.get("rules", ""), state.get("patches"))}


def launcher_facts(text: str) -> dict[str, str]:
    """What the launcher log says of the attempt that failed, when nothing is installed or running to ask."""
    failures = [match.end() for match in re.finditer(r"^\S+ \S+ error: .*$", text, re.M)]
    text = text[:failures[-1]] if failures else text
    facts = {"mod_version": _last(text, r"^\S+ \S+ It Takes One launcher, mod ([^,\s]+),")}
    if version := re.findall(r"^\S+ \S+   version: (.+?), profile ([^,\s]+), chosen by", text, re.M):
        facts["game_version"], facts["game_profile"] = version[-1]
    if build := re.findall(r"^\S+ \S+   Steam build: (\S+?), EA version: (.+)", text, re.M):
        number, ea = build[-1]
        facts["game_build"] = f"Steam build {number}" if number != "none" else f"EA version {ea.strip()}"
    rules, counts = _last(text, r"^\S+ \S+   compatibility rules (\S+)"), _last(text, r"^\S+ \S+   patches: (\d+ total, .+)")
    problems = [line.strip() for line in re.findall(r"^\S+ \S+   ((?:patch does not fit|API is missing|API changed|original script [a-z ]+):.+)", text, re.M)]
    facts["compatibility"] = "; ".join(part for part in (rules and f"rules {rules}", counts and f"patches: {counts}", *dict.fromkeys(problems)) if part)
    return {name: value for name, value in facts.items() if value}


def _patches(rules: object, patches: object) -> str:
    counts = ", ".join(f"{name} {count}" for name, count in patches.items()) if isinstance(patches, dict) else ""
    return ", ".join(part for part in (f"rules {rules}" if rules else "", f"patches: {counts}" if counts else "") if part)


def _last(text: str, pattern: str) -> str:
    found = re.findall(pattern, text, re.M)
    return found[-1].strip() if found else ""


def session_facts(path: Path, text: str) -> dict[str, str]:
    """What the session log says about the session itself."""
    facts = {"mod_version": _last(text, r"^\[session\] It Takes One ([^,\s]+)"), "game_profile": _last(text, r"^\[session\] It Takes One \S+ profile ([^,]+)"),
             "game_version": _last(text, r"^\[session\] version: (.+?), profile"), "overlay": _last(text, r"^\[session\] mod .*?, (\d+ files, \d+ bytes, sha256 [0-9a-f]+)"),
             "settings": _last(text, r"^\[session\] settings (.+)"), "outcome": _last(text, r"^\[session\] result: (.+?), session"),
             "exit_code": _last(text, r"^\[session\] result: .*exit code (.+)"), "window_state": _last(text, r"^\[session\] start \+\S+ s: (.*window.*)")}
    build = re.search(r"^\[session\] Steam build: (\S+?), EA version: (.+)", text, re.M)
    if build:
        facts["game_build"] = f"Steam build {build[1]}" if build[1] != "none" else f"EA version {build[2]}"
    rules = re.search(r"^\[session\] compatibility rules (.+?), patches (\{.*\})", text, re.M)
    if rules:
        try:
            facts["compatibility"] = _patches(rules[1], json.loads(rules[2]))
        except ValueError:
            pass
    scripts = dict.fromkeys([_last(text, r"^\[session\] game scripts: (.+)"), _last(text, r"^\[session\] prepared scripts: (rejected, .+)"),
                             _last(text, r"^\[session\] the mod ran from scripts: (.+)") and "confirmed by the mod",
                             _last(text, r"^\[session\] prepared scripts: (NOT loaded .+)")])
    facts["scripts"] = "; ".join(part for part in scripts if part)
    try:
        facts["start_times"] = start_times.summary(start_times.parse(path))[0].removeprefix("start times, ")
    except OSError:
        pass
    if hung := _last(text, r"^\[session\] (the window had not responded for .+)"):
        facts["window_state"] = hung
    events = re.findall(r"^\[ItTakesOne\] (\[(\w+)\] .+)$", text, re.M)
    if not _last(text, r"^\[session\] (no new UE crash report)"):
        facts["crash"] = "\n".join(re.findall(r"^\[crash\] (.+)$", text, re.M))
    facts["last_events"] = "\n".join(line for line, category in events if category not in ("Report", "Cheats"))
    for name, category in (("companion", "Companion"), ("puzzle", "Puzzle"), ("checkpoint", "Level")):
        facts[name] = next((line.partition(" #")[2].partition(" ")[2] for line, found in reversed(events) if found == category), "")
    roles = [match for line, category in events if category == "Session" and (match := re.search(r"(\w+) role: human", line))]
    facts["character"] = roles[-1][1] if roles else ""
    return facts


def window_facts(window: str, began: datetime.datetime | None) -> dict[str, str]:
    """The launcher window's own renderer and scale, as it was opened for this session."""
    lines = [line for line in window.splitlines() if (stamp := STAMP.match(line)) and (began is None or datetime.datetime.fromisoformat(stamp[1]) <= began + NEAR)]
    text = "\n".join(lines)
    return {"renderer": _last(text, r"window \d+: (?:2D interface: )(.+)"), "dpi": _last(text, r"display scale ([\d.]+ \(\d+ DPI\))")}


TYPES = (("saves", r"\bsave|backup"), ("controls", r"\bcontrol(?:ler|s)?\b|keyboard|gamepad|joystick|controle|teclado"), ("companion", r"companion|companheir"),
         ("puzzle", r"puzzle|stuck|quebra-cabe"))


def problem_type(game: bool, text: str, facts: dict, f5: PuzzleReport | None, description: str, update: bool = False) -> str:
    """The kind of problem by what the logs show, and by the player's words only when they show none."""
    if not game:
        failure = " ".join(re.findall(r"^\S+ \S+ error: (.+)", text, re.M)[-1:]).lower()
        for name, words in (("startup", "administrator|start the game|denied access to the game|while it was starting"), ("script_cache", "script"), ("saves", "save"),
                            ("detection", "steam installation|executable not found|choose a folder"), ("compatibility", "updated|version|patch"), ("installation", ".")):
            if re.search(words, failure):
                return name
        return "installation" if update else "other"
    if re.search(r"^\[script-compile\]|the mod scripts did not compile|prepared scripts dropped", text, re.M):
        return "script_cache"
    if facts.get("crash"):
        return "crash"
    outcome = facts.get("outcome", "")
    if outcome in (session.NOT_CREATED, session.NEVER_APPEARED, session.TIMED_OUT, session.START_FAILED, session.UNPROVEN):
        return "startup"
    if "had not responded" in facts.get("window_state", ""):
        return "freeze"
    if outcome == session.CRASHED:
        return "crash"
    if outcome == session.ENGINE_CONFIRMED:
        return "black_screen"
    if f5 is not None and f5.fact("puzzle"):
        return "puzzle"
    return next((name for name, words in TYPES if re.search(words, description, re.I)), "gameplay")


def _cut(value: str, limit: int, tail: bool = False) -> str:
    if len(value) <= limit:
        return value.strip()
    return (value[-limit:].partition("\n")[2] or value[-limit:]).strip() if tail else value[:limit - 3].strip() + "..."


def check_description(description: str) -> str:
    text = "\n".join("".join(char if char == "\t" or char.isprintable() else " " for char in line) for line in re.split(r"\r\n|\r|\n", description)).strip()
    if len(text) < SHORTEST_DESCRIPTION:
        raise ReportError(f"Please describe the problem, minimum {SHORTEST_DESCRIPTION} characters.")
    if len(text) > LONGEST_DESCRIPTION:
        raise ReportError(f"The description is too long, maximum {LONGEST_DESCRIPTION} characters.")
    return text


def describe(scrubber: Scrubber, description: str) -> str:
    """The player's own words, filtered as well; a placeholder may make them longer than they were."""
    text = _cut(scrubber.text(check_description(description)), LONGEST_DESCRIPTION)
    if len(text) < SHORTEST_DESCRIPTION:
        raise ReportError("The description only has private data, which is not sent. Please describe the problem in other words.")
    return text


def package(logs: Path, saves: Path, scrubber: Scrubber, source: Source, f5: PuzzleReport | None, description: str, state: dict | None, attach: bool) -> dict:
    """The report exactly as it will be sent, without the keys of this PC."""
    raw = read_text(source.path)
    began = _started(raw) if source.game else None
    parts = related(logs, source.path, raw)
    said = session_facts(source.path, raw) if source.game else launcher_facts(raw)
    facts = {**({} if source.game else installed_facts(state)), **{name: value for name, value in said.items() if value}}
    window = logs / WINDOW_LOG
    if _own_file(window):
        facts.update(window_facts(read_text(window), began))
    facts.update(system_facts())
    if f5 is not None:
        facts.update({name: value for name, value in (("chapter", f5.fact("chapter")), ("checkpoint", f5.fact("checkpoint") or f5.fact("section")), ("puzzle", f5.fact("puzzle")),
                                                      ("character", f5.fact("human").split(" ")[0]), ("companion", f5.fact("companion"))) if value})
    facts["build"] = f"python {sys.version_info.major}.{sys.version_info.minor}, {'installed' if state is not None else 'mod not installed'}"
    told = "\n".join([raw, *[body for kind, _title, body in parts if kind == "launcher"]])
    payload = {"description": describe(scrubber, description), "problem_type": problem_type(source.game, told, facts, f5, description, source.update), "launcher_version": MOD_VERSION}
    for name, limit in LIMITS.items():
        value = scrubber.text(facts.get(name, "")).replace("\t", " ")
        payload[name] = _cut(value, limit, tail=name in ("last_events",))
    payload["operating_system"] = payload["operating_system"].replace("\n", " ") or "unknown"
    payload["f5_report"] = f5.id if f5 is not None else ""
    if f5 is not None:
        parts.insert(0, ("f5", f"GAMEPLAY REPORT (F5)  {f5.id}", read_text(f5.folder / f"{f5.id}.txt")))
    if source.update:
        lines = [line for line in read_text(logs / WINDOW_LOG).splitlines() if UPDATE_LINE.search(line)]
        parts.insert(0, ("update", f"UPDATE OF THE LAUNCHER  {WINDOW_LOG}", "\n".join(lines[-UPDATE_LINES:])))
    room, clipped, sections = MOST_LOG_BYTES, False, []
    for kind, title, body in parts:
        body, cut = excerpt(scrubber.text(body), SECTION_BYTES[kind])
        clipped = clipped or cut
        sections.append(f"\n\n===== {scrubber.line(title)} =====\n{body}")
        room -= len(sections[-1].encode())
    title = f"===== {'GAME SESSION LOG' if source.game else 'LAUNCHER LOG'}  {source.path.name} ====="
    body, cut = excerpt(scrubber.text(raw), room - len(title) - 1)
    payload.update(log_file=source.path.name, log_clipped="yes" if clipped or cut else "no", log_text=f"{title}\n{body}{''.join(sections)}")
    if attach and source.dump is not None:
        payload.update(dump_file=f"{source.path.stem}.dmp", dump_bytes=source.dump.bytes)
    return payload


def digest(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def preview(payload: dict) -> str:
    """Every field that is sent, for the player to read."""
    lines = ["DESCRIPTION", payload["description"], "", "DETAILS"]
    width = max(map(len, LABELS.values()))
    for name, label in LABELS.items():
        value = str(payload.get(name, ""))
        if value:
            lines.append(f"{label:<{width}}  " + value.replace("\n", "\n" + " " * (width + 2)))
    if "dump_file" in payload:
        lines += ["", "ATTACHED CRASH REPORT", f"{payload['dump_file']}, {payload['dump_bytes']} bytes. It is a binary file and is sent as it is, without the privacy filter."]
    lines += ["", "SENT WITH IT", "A random number of this launcher, used only to limit how many reports are sent, and a random key with which only this PC can read the answers.",
              "", "DIAGNOSTICS", payload["log_text"]]
    return "\n".join(lines)
