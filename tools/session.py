#!/usr/bin/env python3
"""Runs one game session and appends everything it produces to the session log it_takes_one_NNN.log.

stdout and stderr are read from the process while it runs, the mod's events (SaveGameToSlot files) are imported as
they appear, and the engine log, when the build writes one, goes through a staging folder that is emptied into the
session log. Leftovers of an interrupted session are imported into the next one instead of being lost.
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
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
import compile_dialog  # noqa: E402
import crash_report  # noqa: E402
import game_launch  # noqa: E402
import processes  # noqa: E402
import start_diagnosis  # noqa: E402
import start_times  # noqa: E402
import start_watch  # noqa: E402
from game_launch import CREATE_NO_WINDOW, window_options  # noqa: E402, F401

ESCAPES = "-d_u:c/s'q\"Q[b]B#h!e?x+p*a<l>g|v%r;m&n@t{o}C\\k$D~w^y`G"
DECODE = {ESCAPES[i + 1]: ESCAPES[i] for i in range(0, len(ESCAPES), 2)}
EVENT = re.compile(r"^itp_(\d{5})_(\d{2})_(\d{2})_([A-Za-z]{1,16})_([A-Za-z0-9_.=,()-]*)\.sav$")
LEGACY_EVENT = re.compile(r"^ito_(\d{5})_([A-Za-z-]{1,16})_([A-Za-z0-9_.=,()-]*)\.sav$")
EVENT_SESSION = re.compile(r"(?:before_)?it_takes_one_(\d{3,})")
DUPLICATE = re.compile(r"\.dup\d+(?=\.sav$)")
KEPT_EVENT_SESSIONS = 5
STAGED_SESSION = re.compile(r"^it_takes_one_(\d{3,})$")
STAGED_FILES = {"engine.log"}
STAGING = ".ito_staging"
POLL_SECONDS = 0.5
RESTART_SECONDS = 5.0  # how long a game that closed without a sign of the mod is looked for again
QUICK_SECONDS = 60.0
APPEAR_SECONDS = 300.0  # for the game's process to appear when another one makes it
HANDOVER_SECONDS = 3.0  # between the end of that one and the game
LINGER_SECONDS = 20.0  # for that one to end after the game
MOST_OUTPUT_LINES = 4000
OUTPUT_SECONDS = 3.0  # for the last output of a game that ended; a program it left open may keep the pipe for as long as it likes

# What a session is known to have done. An exit code of 0 proves none of it.
NOT_CREATED = "process not created"
NEVER_APPEARED = "the game's process never appeared"
TIMED_OUT = "the game did not start in time"
START_FAILED = "start failed"
CRASHED = "crash"
CLOSED_WITH_ERROR = "closed with an error"
MOD_CONFIRMED = "mod load confirmed"
ENGINE_CONFIRMED = "engine start confirmed, mod load not confirmed"
UNPROVEN = "not enough evidence that the engine started"
INTERRUPTED = "launcher interrupted"
# Whose problem it is, for whoever reads the log.
AREAS = {NOT_CREATED: "the launcher or the system, no process was made", NEVER_APPEARED: "the compatibility tool, it ended before the game's process appeared",
         TIMED_OUT: "the compatibility tool, it never made the game's process", START_FAILED: "the game, it closed before it did anything", CRASHED: "the game, it crashed",
         CLOSED_WITH_ERROR: "the game, it closed with an error", MOD_CONFIRMED: "none, the game ran with the mod and was closed",
         ENGINE_CONFIRMED: "the mod, the game ran without a sign of it", UNPROVEN: "unknown, the game closed without a trace", INTERRUPTED: "the launcher, it stopped following the game"}
SCRIPT_ORIGIN = re.compile(r"; scripts: (source|prepared [0-9a-f]{12})$")  # what the mod says about the scripts it runs from
REPORT_ID = re.compile(r"^ITO-[A-HJ-NP-Z2-9]{6}$")
REPORT_FIELD = re.compile(r"^(ITO-[A-HJ-NP-Z2-9]{6}) ([a-z_]+)=(.*)$", re.S)
REPORTS = "puzzle_reports"
REPORT_LOG_LINES = 80
# Lines that may carry an account id or a secret never reach a report.
PRIVATE = re.compile(r"steam\s*_?id|7656119\d{10}|password|passwd|token|secret|auth|e-?mail|@[a-z0-9-]+\.[a-z]", re.I)

REDACTIONS = (
    (re.compile(r"7656119\d{10}"), "<steam id>"),
    (re.compile(r"([\\/](?:Users|home|media)[\\/]+)[^\\/:*?\"<>|\r\n]+", re.I), r"\1<user>"),
    (re.compile(r"(\bLogInit: (?:Computer|User): |\b(?:User ?Name|RunAs User|Computer ?Name|Machine ?(?:Name|Id)|Login ?Id|EpicAccountId)\s*[=:]\s*)[^\s,;]+", re.I), r"\1<hidden>"),
    (re.compile(r"[\w.+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"), "<e-mail>"),
    (re.compile(r"\b((?:access|auth|session|refresh)?[_-]?(?:token|ticket|password|passwd|secret))(\s*[=:]\s*)[^\s,;]+", re.I), r"\1\2<hidden>"),
)


def redact(text: str) -> str:
    """The line without the account id, the user name, e-mail addresses and credentials; the rest stays readable."""
    for pattern, replacement in REDACTIONS:
        text = pattern.sub(replacement, text)
    return text


def decode(text: str) -> str:
    out, i = [], 0
    while i < len(text):
        char = text[i]
        if char == "_":
            out.append(" ")
        elif char == "-" and i + 1 < len(text):
            i += 1
            out.append(DECODE.get(text[i], "?"))
        else:
            out.append(char)
        i += 1
    return "".join(out)


def encode(text: str) -> str:
    """Python mirror of UItoTelemetry.Encode, for the tests."""
    allowed = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.=,()")
    table = {ESCAPES[i]: ESCAPES[i + 1] for i in range(0, len(ESCAPES), 2)}
    return "".join("_" if c == " " else c if c in allowed else "-" + table.get(c, "z") for c in text)


@dataclass
class Event:
    sequence: int
    category: str
    total: int
    parts: dict[int, str] = field(default_factory=dict)
    files: list[Path] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return len(self.parts) == self.total

    def line(self, prefix: str = "") -> str:
        text = "".join(self.parts.get(k, "") for k in range(1, self.total + 1))
        missing = "" if self.complete else f" [incomplete: {len(self.parts)} of {self.total} parts]"
        return f"{prefix}[ItTakesOne] [{self.category}] #{self.sequence:05d} {text}{missing}"


def parse_event(name: str) -> tuple[int, int, int, str, str] | None:
    """(sequence, part, total, category, text) of an event file name, or None for any other file."""
    match = EVENT.match(name)
    if match:
        sequence, part, total, category, text = match.groups()
        if not 1 <= int(part) <= int(total):
            return None
        return int(sequence), int(part), int(total), category, decode(text)
    match = LEGACY_EVENT.match(name)
    if match:
        sequence, category, text = match.groups()
        return int(sequence), 1, 1, category, text.replace("_", " ")
    return None


class SessionLog:
    """Appends to the reserved session log; every line is flushed so a crash or kill loses nothing written."""

    def __init__(self, path: Path, echo=print):
        self.handle = open(path, "a", encoding="utf-8", newline="")
        self.lock = threading.Lock()
        self.echo = echo

    def write(self, line: str, echo: bool = False) -> None:
        line = redact(line)
        with self.lock:
            if self.handle.closed:  # output of a program the game left open
                return
            self.handle.write(line.rstrip("\r\n") + "\r\n")
            self.handle.flush()
        if echo and self.echo:
            self.echo(line)

    def session(self, text: str) -> None:
        self.write(f"[session] {text}", echo=True)

    def close(self) -> None:
        with self.lock:
            self.handle.close()


def _long_path(path: Path) -> str:
    text = str(path)
    if os.name == "nt" and len(text) >= 240 and not text.startswith("\\\\?\\"):
        # Extended-length paths take backslashes only; MSYS2's Python joins with '/'.
        return "\\\\?\\" + text.replace("/", "\\")
    return text


def _same_bytes(first: Path, second: Path) -> bool:
    with open(_long_path(first), "rb") as a, open(_long_path(second), "rb") as b:
        while True:
            chunk = a.read(65536)
            if chunk != b.read(65536):
                return False
            if not chunk:
                return True


def _reason(error: OSError) -> str:
    winerror = getattr(error, "winerror", None)
    code = f"WinError {winerror}" if winerror else f"errno {error.errno}"
    return f"{type(error).__name__} ({code}): {error.strerror or error}"


def archive_event_file(path: Path, event_dir: Path, target: Path) -> Path:
    """Copies one protocol event file into the archive, verifies the copy, then removes the original.

    The save folder and the archive are usually on different volumes, so a rename is not enough. Only files directly
    in the event folder whose names follow the event protocol are touched; an existing archived file is never replaced.
    """
    path = Path(path)
    if parse_event(path.name) is None or path.parent.resolve() != Path(event_dir).resolve() or path.is_symlink():
        raise ValueError(f"not a mod event file of {event_dir}: {path}")
    target.mkdir(parents=True, exist_ok=True)
    destination = target / path.name
    if destination.exists() and _same_bytes(path, destination):
        os.remove(_long_path(path))
        return destination
    counter = 1
    while destination.exists():
        destination = target / f"{path.stem}.dup{counter}{path.suffix}"
        counter += 1
    partial = destination.with_name(destination.name + ".partial")
    shutil.copy2(_long_path(path), _long_path(partial))
    if not _same_bytes(path, partial):
        os.remove(_long_path(partial))
        raise OSError(5, "archived copy differs from the original")
    os.replace(_long_path(partial), _long_path(destination))
    os.remove(_long_path(path))
    return destination


class EventImporter:
    """Moves event files out of the save folder into the session archive once their line is in the log."""

    def __init__(self, log: SessionLog, event_dir: Path, archive: Path, stale_archive: Path, started: float, on_event=None):
        self.log, self.event_dir, self.archive, self.stale_archive = log, Path(event_dir), Path(archive), Path(stale_archive)
        self.started = started
        self.on_event = on_event
        self.events: dict[tuple[bool, int], Event] = {}
        self.seen: set[tuple[str, int, int]] = set()
        self.imported = 0
        self.recovered = 0
        self.archived = 0
        self.unmoved: list[Path] = []
        self.failures: dict[Path, str] = {}

    def scan(self) -> None:
        if not self.event_dir.is_dir():
            return
        for path in sorted(self.event_dir.iterdir()):
            parsed = parse_event(path.name)
            if parsed is None or not path.is_file():
                continue
            info = path.stat()
            # The game rewrites a slot with the same name in a later session; the stamp tells the two files apart.
            key = (path.name, info.st_mtime_ns, info.st_size)
            if key in self.seen:
                continue
            sequence, part, total, category, text = parsed
            stale = info.st_mtime < self.started - 2
            event = self.events.setdefault((stale, sequence), Event(sequence, category, total))
            if total != event.total or part in event.parts:
                continue
            event.parts[part] = text
            event.files.append(path)
            self.seen.add(key)

    def emit(self, final: bool = False) -> None:
        for key in sorted(self.events, key=lambda k: (not k[0], k[1])):
            event = self.events[key]
            if not (event.complete or final):
                continue
            stale = key[0]
            self.log.write(event.line("[recovered] " if stale else ""))
            if self.on_event is not None:
                self.on_event(event)
            if stale:
                self.recovered += 1
            else:
                self.imported += 1
            self.move(event.files, self.stale_archive if stale else self.archive)
            del self.events[key]
        self.retry_moves()

    def move(self, files: list[Path], target: Path) -> None:
        for path in files:
            try:
                archive_event_file(path, self.event_dir, target)
                self.archived += 1
                self.failures.pop(path, None)
            except (OSError, ValueError) as error:
                if not path.exists():
                    self.failures.pop(path, None)
                    continue
                self.failures[path] = _reason(error) if isinstance(error, OSError) else str(error)
                self.unmoved.append(path)

    def retry_moves(self) -> None:
        pending, self.unmoved = self.unmoved, []
        for path in pending:
            if not path.exists():
                self.failures.pop(path, None)
                continue
            target = self.stale_archive if path.stat().st_mtime < self.started - 2 else self.archive
            self.move([path], target)

    def failure_summary(self) -> list[str]:
        """One line per distinct cause, with a count and an example, instead of one warning per file."""
        groups: dict[str, list[Path]] = {}
        for path in self.unmoved:
            groups.setdefault(self.failures.get(path, "unknown cause"), []).append(path)
        return [f"{len(paths)} event file(s) could not be archived and stay in place ({reason}); first: {paths[0]}"
                for reason, paths in sorted(groups.items())]

    def poll(self) -> None:
        self.scan()
        self.emit()


def prune_events(root: Path, keep: int = KEPT_EVENT_SESSIONS) -> int:
    """Removes the archived event files of all but the newest sessions; the session logs keep their text. Anything else stays."""
    root = Path(root)
    if not root.is_dir() or common.has_reparse_point(root):
        return 0
    folders: dict[int, list[Path]] = {}
    for folder in root.iterdir():
        match = EVENT_SESSION.fullmatch(folder.name)
        if match and folder.is_dir() and not common.has_reparse_point(folder):
            folders.setdefault(int(match[1]), []).append(folder)
    removed = 0
    for number in sorted(folders)[:-keep]:
        for folder in folders[number]:
            files = list(folder.iterdir())
            own = [path for path in files if parse_event(DUPLICATE.sub("", path.name)) and path.is_file() and not path.is_symlink()]
            for path in own:
                os.remove(_long_path(path))
            removed += len(own)
            if len(own) == len(files):
                folder.rmdir()
    return removed


def safe_child(root: Path, name: str) -> Path:
    """root/name, refused unless it is a direct, non-link child of a real root folder."""
    root = Path(root).resolve()
    if not name or name in (".", "..") or "/" in name or "\\" in name:
        raise ValueError(f"unsafe name: {name!r}")
    child = root / name
    if child.resolve().parent != root or os.path.islink(child):
        raise ValueError(f"unsafe location: {child}")
    return child


def is_private(line: str) -> bool:
    return bool(PRIVATE.search(line))


class ReportWriter:
    """Builds puzzle_reports/<id>/<id>.{json,txt,png} from the game's "Report" events and its screenshot.

    The screenshot is moved out of the game's screenshot folder with a verified copy; nothing is overwritten and only
    files named after the report id are touched. Lines that could identify the player are left out.
    """

    def __init__(self, log: SessionLog, log_path: Path, save_dir: Path, now=datetime.datetime.now):
        self.log, self.log_path, self.save_dir, self.now = log, Path(log_path), Path(save_dir), now
        self.pending: dict[str, list[tuple[str, str]]] = {}
        self.written: list[Path] = []
        self.failed: list[str] = []

    def feed(self, event: Event) -> None:
        if event.category != "Report":
            return
        match = REPORT_FIELD.match("".join(event.parts.get(k, "") for k in range(1, event.total + 1)))
        if not match:
            return
        report_id, key, value = match.groups()
        self.pending.setdefault(report_id, []).append((key, value))
        if key == "end":
            self.finish(report_id)

    def finalize(self) -> None:
        for report_id in list(self.pending):
            self.finish(report_id)

    def screenshot_candidates(self, report_id: str, reported: str) -> list[Path]:
        names = {f"{report_id}.png", f"{report_id}00000.png"}
        folder = self.save_dir / "Saved" / "Screenshots" / "WindowsNoEditor"
        found = [folder / name for name in sorted(names)]
        path = reported.strip()
        # Under Proton the game tells a Windows path, which is no place here; the usual folder is the same one.
        if path and Path(path).is_absolute() and Path(path).name in names:
            found.insert(0, Path(path))
        return found

    def header(self) -> dict:
        info = {"session": self.log_path.stem, "log": self.log_path.name, "mod_version": "", "fingerprint": []}
        try:
            with open(self.log_path, encoding="utf-8", errors="replace") as handle:
                for number, line in enumerate(handle):
                    if number > 60:
                        break
                    line = line.rstrip("\r\n")
                    if line.startswith("[session] It Takes One "):
                        info["mod_version"] = line[len("[session] It Takes One "):].split(",")[0]
                    elif line.startswith("[session] fingerprint ") and not is_private(line):
                        info["fingerprint"].append(line[len("[session] fingerprint "):])
        except OSError:
            pass
        return info

    def recent_log(self, report_id: str) -> list[str]:
        lines: list[str] = []
        try:
            with open(self.log_path, encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    line = line.rstrip("\r\n")
                    if "[ItTakesOne]" in line and "[Report]" not in line and not is_private(line):
                        lines.append(line)
                        if len(lines) > REPORT_LOG_LINES * 4:
                            del lines[:REPORT_LOG_LINES * 3]
        except OSError:
            pass
        return lines[-REPORT_LOG_LINES:]

    def move_screenshot(self, source: Path, target: Path) -> None:
        if os.path.islink(source) or not source.is_file():
            raise OSError(2, f"not a regular file: {source}")
        partial = target.with_name(target.name + ".partial")
        shutil.copy2(_long_path(source), _long_path(partial))
        if not _same_bytes(source, partial):
            os.remove(_long_path(partial))
            raise OSError(5, "copied screenshot differs from the original")
        os.replace(_long_path(partial), _long_path(target))
        try:
            os.remove(_long_path(source))
        except OSError as error:
            self.log.session(f"report screenshot copied, original kept ({_reason(error)}): {source}")

    def finish(self, report_id: str) -> None:
        fields = self.pending.pop(report_id, [])
        if not REPORT_ID.match(report_id):
            return
        values: dict[str, object] = {}
        for key, value in fields:
            if is_private(value):
                value = "[left out: possible personal data]"
            value = redact(value)
            if key in values:
                previous = values[key]
                values[key] = (previous if isinstance(previous, list) else [previous]) + [value]
            else:
                values[key] = value
        end = str(values.get("end", ""))
        complete = "end" in values
        try:
            root = Path(self.log_path.parent) / REPORTS
            if os.path.islink(root):
                raise ValueError(f"unsafe reports folder: {root}")
            root.mkdir(exist_ok=True)
            folder = safe_child(root, report_id)
            if folder.exists():
                raise FileExistsError(f"{folder} already exists; left untouched")
            folder.mkdir()
            png = folder / f"{report_id}.png"
            shot_error = ""
            moved = None
            for candidate in self.screenshot_candidates(report_id, end.split(" ok ", 1)[1] if " ok " in end else ""):
                if candidate.is_file():
                    try:
                        self.move_screenshot(candidate, png)
                        moved = candidate
                        break
                    except OSError as error:
                        shot_error = _reason(error)
            screenshot = {"status": "ok" if moved else "missing", "file": png.name if moved else None, "game": end,
                          "error": shot_error or (None if moved else "no screenshot file named after the report was found")}
            screenshot = {name: redact(text) if isinstance(text, str) else text for name, text in screenshot.items()}
            data = {"id": report_id, "created": self.now().astimezone().isoformat(timespec="seconds"), **self.header(),
                    "complete": complete, "screenshot": screenshot, "context": values, "recent_log": self.recent_log(report_id)}
            (folder / f"{report_id}.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            (folder / f"{report_id}.txt").write_text(render_report_text(data), encoding="utf-8")
            missing = [name for name in (f"{report_id}.json", f"{report_id}.txt") if not (folder / name).is_file() or (folder / name).stat().st_size == 0]
            if missing:
                raise OSError(5, f"not written: {', '.join(missing)}")
            self.written.append(folder)
            shot = f"screenshot {png.name}" if moved else f"NO screenshot ({screenshot['error']})"
            self.log.session(f"puzzle report {report_id} written to {folder}: {report_id}.json, {report_id}.txt, {shot}"
                             + ("" if complete else "; incomplete, the game did not finish it"))
        except (OSError, ValueError) as error:
            self.failed.append(report_id)
            reason = _reason(error) if isinstance(error, OSError) and not isinstance(error, FileExistsError) else str(error)
            self.log.session(f"puzzle report {report_id} could not be written: {reason}")


def render_report_text(data: dict) -> str:
    lines = [f"Puzzle report {data['id']}", f"created {data['created']}, session {data['session']} ({data['log']}), mod {data['mod_version']}",
             f"screenshot: {data['screenshot']['status']}" + (f" ({data['screenshot']['error']})" if data['screenshot']['error'] else ""),
             "" if data["complete"] else "INCOMPLETE: the game did not finish this report", "", "Install fingerprint:"]
    lines += [f"  {entry}" for entry in data["fingerprint"]] + ["", "Context:"]
    for key, value in data["context"].items():
        for item in value if isinstance(value, list) else [value]:
            lines.append(f"  {key}: {item}")
    lines += ["", "Recent mod log:"] + [f"  {line}" for line in data["recent_log"]]
    return "\n".join(line for line in lines if line is not None) + "\n"


def staging_root(log_dir: Path) -> Path:
    root = (Path(log_dir) / STAGING).resolve()
    if root.parent != Path(log_dir).resolve() or os.path.islink(root):
        raise ValueError(f"unsafe staging folder: {root}")
    return root


def drain_staged(log: SessionLog, folder: Path, root: Path, label: str) -> None:
    """Appends the staged files of one session to the log, then deletes exactly those files and the empty folder."""
    folder = Path(folder).resolve()
    if folder.parent != root or not STAGED_SESSION.match(folder.name) or os.path.islink(folder) or not folder.is_dir():
        log.session(f"staging folder left untouched (unexpected location): {folder}")
        return
    for path in sorted(folder.iterdir()):
        if path.name not in STAGED_FILES or not path.is_file() or path.is_symlink():
            log.session(f"staging entry left untouched (not created by the launcher): {path}")
            continue
        with open(path, encoding="utf-8", errors="replace") as handle:
            count = 0
            for line in handle:
                log.write(f"[{label}] {line}")
                count += 1
        log.session(f"{path.name} of {folder.name}: {count} line(s) consolidated above")
        os.remove(path)
    try:
        folder.rmdir()
    except OSError:
        log.session(f"staging folder kept, it is not empty: {folder}")


def recover_staging(log: SessionLog, root: Path, current: str) -> None:
    if not root.is_dir():
        return
    for folder in sorted(root.iterdir()):
        if folder.name != current and folder.is_dir():
            log.session(f"recovering the staging files of interrupted session {folder.name}")
            drain_staged(log, folder, root, f"recovered {folder.name}")


def pump(stream, log: SessionLog, label: str, counter: dict) -> None:
    for raw in iter(stream.readline, b""):
        counter[label] += 1
        if counter[label] <= MOST_OUTPUT_LINES:
            log.write(f"[{label}] {raw.decode('utf-8', errors='replace').rstrip()}")
        elif counter[label] == MOST_OUTPUT_LINES + 1:
            log.session(f"{label} of the game goes on; more than {MOST_OUTPUT_LINES} lines are not written down")
    stream.close()


def left_open(pid: int, since: float, launch: game_launch.Direct | None = None) -> str:
    return ", ".join(f"{name} (PID {child})" for child, name in sorted((launch or game_launch.Direct()).left_open(pid, since).items()))


def finish_output(log: SessionLog, readers: list[tuple[str, threading.Thread]], pid: int, since: float, launch: game_launch.Direct | None = None) -> None:
    """Waits for the last output of the ended game. Reading goes on beside it while another program holds the pipe, and holds nobody up."""
    until = time.monotonic() + OUTPUT_SECONDS
    for _label, reader in readers:
        reader.join(timeout=max(until - time.monotonic(), 0))
    open_labels = [label for label, reader in readers if reader.is_alive()]
    try:
        others = left_open(pid, since, launch)
    except OSError as error:
        others = f"unknown ({_reason(error)})"
    if open_labels:
        log.session(f"{' and '.join(open_labels)} of the game stayed open for {OUTPUT_SECONDS:.0f} s after its end, held by a program it started; no longer waited for")
    if others:
        log.session(f"left open by the game, not stopped: {others}")


def exit_text(code: int) -> str:
    return f"{code} (0x{code & 0xFFFFFFFF:08X})" if code < 0 or code > 255 else str(code)


@dataclass
class Outcome:
    code: int = 1
    state: str = NOT_CREATED
    error: str = ""  # of Windows, when there was no process
    winerror: int = 0
    elevation: str = ""  # a key of start_diagnosis.CAUSES
    admin_scopes: tuple = ()
    seconds: float = 0.0
    restarted: bool = False  # the game closed and somebody else started it again
    events: int = 0
    scripts: str = ""  # where the mod said its scripts came from
    crash_reports: int = 0
    last_step: str = ""  # the last thing seen of the start
    game_seconds: float = 0.0  # how long the game's own processes were seen, when another one made them
    first_code: int | None = None  # of the game's first process, when it went on in another one, whose own code nobody can read

    def code_text(self) -> str:
        return exit_text(self.code) if self.first_code is None else f"unknown, the game's first process ended with {exit_text(self.first_code)} and another one went on"


class Evidence:
    """What shows that the engine ran and that it took the mod."""

    def __init__(self, save_dir: Path, pak: Path | None):
        self.config, self.pak = Path(save_dir) / "Saved" / "Config", pak
        self.pak_user = 0
        self.lines: list[str] = []
        self.before = self.settings()

    def settings(self) -> dict[Path, int]:
        return {path: path.stat().st_mtime_ns for path in self.config.rglob("*.ini")} if self.config.is_dir() else {}

    def poll(self) -> None:
        if self.pak is not None and not self.pak_user:
            self.pak_user = next(iter(processes.file_users(self.pak)), 0)

    def collect(self, events: int, engine_log: bool, crashes: int) -> None:
        written = self.settings().items() - self.before.items()
        self.lines = [text for found, text in (
            (events, f"{events} mod event(s)"), (self.pak_user, f"the mod's pak was open in PID {self.pak_user}"), (engine_log, "the engine wrote a log"),
            (written, f"the engine wrote {len(written)} settings file(s)"), (crashes, f"{crashes} engine crash report(s)")) if found]


def classify(code: int, events: int, evidence: Evidence, crashes: int) -> str:
    if crashes or code & 0xF0000000 == 0xC0000000:
        return CRASHED
    if code:
        return CLOSED_WITH_ERROR if evidence.lines else START_FAILED
    return MOD_CONFIRMED if events else ENGINE_CONFIRMED if evidence.lines else UNPROVEN


def say_scripts(log: SessionLog, origin: str, expected: str) -> None:
    """`origin` is a constant inside the scripts that run, so the mod can only say it when the engine loaded those."""
    log.session(f"the mod ran from scripts: {origin}")
    if expected:
        log.session("prepared scripts: loaded by the engine, confirmed by the mod" if origin == expected else f"prepared scripts: NOT loaded by the engine, {expected} was expected")


def run(args: argparse.Namespace) -> Outcome:
    log_path = Path(args.log).resolve()
    log_dir = log_path.parent
    name = log_path.stem
    log = SessionLog(log_path)
    root = staging_root(log_dir)
    staged = root / name
    event_dir = Path(args.save_dir) / "Saved" / "SaveGames"
    crash_root = Path(args.save_dir) / "Saved" / "Crashes"
    number = name.rsplit("_", 1)[-1]
    known_crashes = {p.name for p in crash_root.iterdir() if p.is_dir()} if crash_root.is_dir() else set()
    started = time.time()
    puzzle_reports = ReportWriter(log, log_path, Path(args.save_dir))
    launch = getattr(args, "launch", None) or game_launch.Direct(getattr(args, "environment", None))

    def on_event(event: Event) -> None:
        puzzle_reports.feed(event)
        if watcher is not None:
            text = "".join(event.parts.get(k, "") for k in range(1, event.total + 1))
            if event.category == "Startup" and (origin := SCRIPT_ORIGIN.search(text)):
                outcome.scripts = origin[1]
                say_scripts(log, origin[1], getattr(args, "scripts", ""))
            watcher.event(event.category, text)

    importer = EventImporter(log, event_dir, log_dir / "ito_events" / name, log_dir / "ito_events" / f"before_{name}", started, on_event)
    compile_errors = compile_dialog.CompileErrors(log)
    evidence = Evidence(Path(args.save_dir), getattr(args, "pak", None))
    counts = {"stdout": 0, "stderr": 0}
    outcome = Outcome()
    process, creating, level, scopes, watcher = None, False, "", (), None
    seen: set[str] = set()

    def reached(stage: str, text: str) -> None:
        if stage in seen:
            return
        seen.add(stage)
        log.session(text)
        if getattr(args, "on_stage", None):
            args.on_stage(stage)

    try:
        recover_staging(log, root, name)
        importer.scan()
        importer.emit()
        if importer.recovered:
            log.session(f"{importer.recovered} event(s) left by an earlier session were recovered above and archived in {importer.stale_archive}")

        engine_arguments = list(args.arguments)
        if args.abslog:
            staged.mkdir(parents=True, exist_ok=True)
            engine_arguments = [f"-ABSLOG={launch.path(staged / 'engine.log')}"] + engine_arguments
        command = launch.command(args.exe, engine_arguments)
        folder = str(Path(args.exe).parent)
        log.session(f"starting {subprocess.list2cmdline(command)}")
        log.session(f"working folder {folder}")
        for fact in launch.facts(args.exe):
            log.session(fact)
        if not launch.indirect:
            level, scopes = start_diagnosis.manifest_level(args.exe), start_diagnosis.admin_scopes(args.exe)
            log.session(f"manifest execution level: {level or 'not available'}")
            log.session(f"compatibility setting run as administrator: {start_diagnosis.scope_text(scopes) or 'not set'}")
        began, created, creating = time.monotonic(), time.time(), True
        process = subprocess.Popen(command, cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, env=launch.environment, **launch.options(args.exe))
        log.session(f"process created, PID {process.pid}, after {time.monotonic() - began:.2f} s")
        if (waited := processes.seconds_since_start()) is not None and getattr(args, "from_play", False):
            log.session(f"process created {waited:.2f} s after PLAY")
        if getattr(args, "on_start", None):
            args.on_start(process.pid)
        watcher = start_watch.StartWatch(log, start_watch.Probe(process.pid), Path(args.save_dir), movie=getattr(args, "movie", None))
        readers = [(label, threading.Thread(target=pump, args=(stream, log, label, counts), daemon=True))
                   for stream, label in ((process.stdout, "stdout"), (process.stderr, "stderr"))]
        for _label, reader in readers:
            reader.start()

        def watch(pid: int) -> None:
            importer.poll()
            watcher.poll()
            compile_errors.poll(pid)
            evidence.poll()
            after = f"after {time.monotonic() - began:.1f} s"
            if evidence.pak_user:
                watcher.mark("pak", "the mod's pak was opened", quiet=True)
            if evidence.pak_user or importer.imported:
                sign = f"the mod's pak is open in PID {evidence.pak_user}" if evidence.pak_user else "a mod event arrived"
                reached("scripts", f"engine start evidence {after}: {sign}")
            if importer.imported:
                reached("running", f"mod load evidence {after}: first mod event imported")
            time.sleep(POLL_SECONDS)

        def follow_game() -> None:
            """Until the game ends, whatever the process that was to make it does. That one may end first, or stay behind."""
            game, gone, ended = 0, None, None
            since, handed_over = 0.0, False
            while True:
                now = time.monotonic()
                if game and not launch.alive(game):
                    outcome.game_seconds += now - since
                    log.session(f"the game's process ended, PID {game}, {now - since:.1f} s after it was first seen")
                    # What ends right after the game was a helper of it, not the game.
                    if handed_over and now - since >= HANDOVER_SECONDS:
                        outcome.first_code = 0
                    game = 0
                if not game and (game := next(iter(launch.running()), 0)):
                    watcher.follow(start_watch.Probe(game))
                    if handed_over := "process" in seen:
                        log.session(f"another process of the game's folder goes on, PID {game}")
                    seen.add("process")
                    watcher.mark("process", f"the game's process appeared, PID {game}")
                    since = now
                gone = None if game else gone or now
                if ended is None and process.poll() is not None:
                    ended = now
                if game:
                    watch(game)
                    continue
                if "process" not in seen:
                    for key, text in launch.steps():
                        watcher.mark(key, text)
                    if ended is None and now - began > APPEAR_SECONDS:
                        outcome.state = TIMED_OUT
                        log.session(f"the game's process did not appear within {APPEAR_SECONDS:.0f} s; what was started is ended")
                        launch.stop()
                        return
                if ended is not None and now - max(ended, gone) > HANDOVER_SECONDS:
                    return
                if ended is None and "process" in seen and now - gone > LINGER_SECONDS:
                    log.session(f"the game ended {LINGER_SECONDS:.0f} s ago and the program that started it did not; it is no longer waited for")
                    return
                watch(process.pid)

        if launch.indirect:
            follow_game()
        while not launch.indirect and process.poll() is None:
            watch(process.pid)
        outcome.code = process.returncode or 0
        if outcome.first_code is not None:
            outcome.first_code, outcome.code = outcome.code, 0
        outcome.seconds = time.monotonic() - began
        outcome.last_step = watcher.last_step()
        log.session(f"game exited with code {outcome.code_text()} at {datetime.datetime.now():%H:%M:%S}, after {outcome.seconds:.1f} s")
        if fact := launch.code_fact(outcome.first_code or outcome.code):
            log.session(fact)
        watcher.mark("end", f"the game ended with code {outcome.code_text()}", quiet=True)
        finish_output(log, readers, process.pid, created - 1, launch)
        importer.poll()
        if getattr(args, "follow", False) and outcome.seconds < QUICK_SECONDS and not importer.imported and not evidence.pak_user:
            until = time.monotonic() + RESTART_SECONDS
            while not (found := processes.running_file(Path(args.exe))) and time.monotonic() < until:
                time.sleep(POLL_SECONDS)
            if found:
                outcome.restarted = True
                log.session(f"the game runs again as PID {found[0]}, which the launcher did not start; waiting for it to close")
                watcher.follow(start_watch.Probe(found[0]))
                while processes.running_file(Path(args.exe)):
                    watch(found[0])
    except KeyboardInterrupt:
        pid = process.pid if process is not None else "none"
        log.session(f"launcher interrupted while the game was running (PID {pid}); the game was not stopped, events written "
                    "later are recovered by the next session")
        outcome.code = 130
    except OSError as error:
        outcome.error = _reason(error)
        log.session(f"{'launcher error' if process else 'the game process could not be created'}: {outcome.error}")
        if creating and process is None:
            outcome.winerror = getattr(error, "winerror", None) or 0
            if outcome.winerror == start_diagnosis.ERROR_ELEVATION_REQUIRED:
                outcome.elevation, outcome.admin_scopes = start_diagnosis.elevation_cause(scopes, level, getattr(args, "environment", None)), scopes
                log.session(f"administrator permission required: {start_diagnosis.CAUSES[outcome.elevation]}; "
                            "the game is not elevated and no Windows setting is changed")
    except Exception as error:  # noqa: BLE001 - every launcher failure still ends in the session log
        outcome.error = f"{type(error).__name__}: {error}"
        log.session(f"launcher error: {outcome.error}")
    finally:
        code = outcome.code
        importer.scan()
        importer.emit(final=True)
        if watcher is not None:
            watcher.finish()
            start_watch.import_gfn_log(log, launch.local_data(Path(args.save_dir)), started)
        puzzle_reports.finalize()
        log.session(f"stdout {counts['stdout']} line(s), stderr {counts['stderr']} line(s), consolidated above")
        if importer.imported:
            log.session(f"{importer.imported} mod event(s) imported; {importer.archived} raw event file(s) archived in {importer.archive}")
        else:
            log.session(f"no mod event file appeared in {event_dir}")
        importer.retry_moves()
        for line in importer.failure_summary():
            log.session(line)
        engine_log = (staged / "engine.log").is_file()
        if staged.is_dir():
            drain_staged(log, staged, root, "engine")
        if args.abslog and not engine_log:
            log.session("the engine wrote no log file; this build provides no engine log" if process is not None
                        else "the game did not start; there is no engine log")
        try:
            if root.is_dir() and not any(root.iterdir()):
                root.rmdir()
        except OSError:
            pass
        reports = 0
        gameplay_crash = False
        for folder in crash_report.new_folders(crash_root, known_crashes):
            summary = crash_report.summarize(folder)
            if summary:
                compile_errors.explain(summary.get("ErrorMessage", ""))
                reports += 1
                gameplay_crash = gameplay_crash or crash_report.is_gameplay_crash(summary)
                for line in crash_report.format_lines(folder, summary):
                    log.write(line, echo=True)
        if not reports:
            log.session("no new UE crash report")
        if code not in (0, 130) and gameplay_crash:
            log.session("nonzero exit after a gameplay crash (see the [crash] lines above); scripts had compiled and were running")
        elif process is not None and not outcome.error and code not in (0, 130) and not compile_errors.captured:
            log.session(f"nonzero exit: AngelScript compile errors are written to no file; if the game showed them, {compile_dialog.SAVE_BY_HAND}")
        outcome.events, outcome.crash_reports = importer.imported, reports
        if getattr(args, "scripts", "") and process is not None and not outcome.scripts:
            log.session("prepared scripts: not confirmed, the mod did not say which scripts it ran from")
        if watcher is not None:
            try:
                for line in start_times.report(log_path, processes.system_uptime()):
                    log.session(line)
            except (OSError, ValueError) as error:
                log.session(f"start times cannot be read: {error}")
        evidence.collect(importer.imported, engine_log, reports)
        if process is not None:
            if code == 130 or outcome.error:
                outcome.state = INTERRUPTED
            elif launch.indirect and outcome.state != TIMED_OUT and "process" not in seen and not (importer.imported or evidence.lines or reports):
                outcome.state = NEVER_APPEARED
            elif outcome.state != TIMED_OUT:
                outcome.state = classify(code, importer.imported, evidence, reports)
        log.session(f"evidence: {'; '.join(evidence.lines) or 'none'}")
        log.session(f"problem area: {AREAS[outcome.state]}" + (f"; last step seen: {outcome.last_step}" if outcome.last_step and outcome.state != MOD_CONFIRMED else ""))
        log.session(f"result: {outcome.state}, session {number}, " + (outcome.error or f"exit code {outcome.code_text()}"))
        log.close()
    return outcome


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    start = sub.add_parser("run", help="start the game and write the session log")
    start.add_argument("--log", required=True, help="the reserved it_takes_one_NNN.log, already holding the header")
    start.add_argument("--save-dir", required=True, help="%%LOCALAPPDATA%%\\ItTakesTwo or its test stand-in")
    start.add_argument("--exe", required=True)
    start.add_argument("--abslog", action="store_true", help="pass -ABSLOG pointing at the session's staging folder")
    start.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.arguments[:1] == ["--"]:
        args.arguments = args.arguments[1:]
    return run(args).code


if __name__ == "__main__":
    sys.exit(main())
