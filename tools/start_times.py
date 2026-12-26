"""How long a start of the game took, read back from its session log, beside earlier starts of the same program.

Only what the logs of real starts say is compared; a difference is given as measured, never put down to a single cause.
"""
from __future__ import annotations

import datetime
import re
import sys
from dataclasses import dataclass
from pathlib import Path

SESSION = re.compile(r"^it_takes_one_\d+\.log$")
STARTED = re.compile(r"^\[session\] started (\d{4}-\d\d-\d\d [\d:]{8})")
PROGRAM = re.compile(r"^\[session\] \S*ItTakesTwo\.exe: (\d+ bytes, .+)$")
COMMAND = re.compile(r'^\[session\] starting "?(.+?ItTakesTwo\.exe)"?(?: |$)', re.I)
AFTER_PLAY = re.compile(r"^\[session\] process created (\d+\.\d+) s after PLAY")
AT = r"^\[session\] start \+(\d+(?:\.\d+)?) s(?: \([\d:]+\))?: "
WINDOW, EVENT, MENU = (re.compile(AT + text) for text in (r"first visible window", r"first event of the mod", r"the main menu is open"))
MOVIE = re.compile(AT + r"the opening video was closed after (\d+\.\d+) s")
SILENT = re.compile(AT + r"the window responds again after (\d+\.\d+) s")
CONVENTIONAL = "-as-ignore-precompiled-data"
MOST_LINES = 20000  # the menu comes long before that
MOST_LOGS = 40
MOST_COMPARED = 3  # earlier starts of one kind
SYSTEM = "Windows" if sys.platform == "win32" else "Linux"


@dataclass
class Start:
    name: str
    started: str = ""
    program: str = ""  # what tells one version's executable from another's
    folder: str = ""
    prepared: bool = False
    after_play: float | None = None
    window: float | None = None
    movie: float | None = None
    silent: float = 0.0  # the longest time without an answer before the menu
    silent_total: float = 0.0
    event: float | None = None
    menu: float | None = None

    @property
    def kind(self) -> str:
        return "prepared scripts" if self.prepared else "scripts compiled at the start"


def parse(path: Path) -> Start:
    start = Start(path.name)
    with open(path, encoding="utf-8", errors="replace") as handle:
        for number, line in enumerate(handle):
            if start.menu is not None or number > MOST_LINES:
                break
            if not line.startswith("[session] "):
                continue
            line = line.rstrip()
            if match := STARTED.match(line):
                start.started = match[1]
            elif match := PROGRAM.match(line):
                start.program = match[1]
            elif match := COMMAND.match(line):
                start.folder, start.prepared = match[1].lower(), CONVENTIONAL not in line
            elif match := AFTER_PLAY.match(line):
                start.after_play = float(match[1])
            elif match := WINDOW.match(line):
                start.window = float(match[1])
            elif match := MOVIE.match(line):
                start.movie = float(match[2])
            elif match := SILENT.match(line):
                start.silent = max(start.silent, float(match[2]))
                start.silent_total = round(start.silent_total + float(match[2]), 1)
            elif match := EVENT.match(line):
                start.event = float(match[1])
            elif match := MENU.match(line):
                start.menu = float(match[1])
    return start


def earlier(current: Start, folder: Path) -> list[Start]:
    """Starts of the same program that reached the menu before this one, the newest first."""
    number = {path: int(re.search(r"\d+", path.stem)[0]) for path in folder.iterdir() if SESSION.match(path.name)}
    this = int(re.search(r"\d+", current.name)[0])
    found = []
    for path in sorted((path for path in number if number[path] < this), key=number.get, reverse=True)[:MOST_LOGS]:
        try:
            start = parse(path)
        except OSError:
            continue
        if start.program and start.program == current.program and start.menu is not None:
            found.append(start)
    return found


def seconds(value: float | None) -> str:
    return "not seen" if value is None else f"{value:.1f} s"


def difference(name: str, before: float | None, now: float | None) -> str:
    if before is None or now is None:
        return ""
    share = f", {(now - before) / before:+.0%}" if before else ""
    return f"{name} {before:.1f} s, now {now:.1f} s ({now - before:+.1f} s{share})"


def summary(start: Start) -> list[str]:
    total = start.after_play + start.menu if start.after_play is not None and start.menu is not None else None
    return [f"start times, {start.kind}: first window {seconds(start.window)}, opening video {seconds(start.movie)}, longest time without response "
            f"{start.silent:.1f} s ({start.silent_total:.1f} s in all), first event of the mod {seconds(start.event)}, main menu {seconds(start.menu)}, "
            f"main menu after PLAY {'not recorded' if total is None else seconds(total)}",
            f"loading the scripts: the engine reports no time of its own for it; it is part of the {start.silent:.1f} s without response"]


def conditions(current: Start, before: list[Start], uptime: float | None) -> str:
    facts = [] if uptime is None else [f"{SYSTEM} started {uptime / 60:.0f} min before"]
    try:
        gone = datetime.datetime.fromisoformat(current.started) - datetime.datetime.fromisoformat(before[0].started)
        facts.append(f"this program last reached its menu {gone.total_seconds() / 60:.0f} min before ({before[0].name})")
    except (IndexError, ValueError):
        facts.append("no earlier start of this program is on record")
    return "start conditions: " + ", ".join(facts)


def compare(current: Start, before: list[Start]) -> list[str]:
    if current.menu is None:
        return ["start times are not compared, the main menu was not seen"]
    lines = []
    for prepared in (False, True):
        group = sorted((start for start in before if start.prepared == prepared), key=lambda start: start.folder != current.folder)
        for start in group[:MOST_COMPARED]:
            parts = [difference("main menu", start.menu, current.menu), difference("longest time without response", start.silent, current.silent),
                     difference("opening video", start.movie, current.movie)]
            where = "the same installation" if start.folder == current.folder else "another copy of the same version"
            lines.append(f"compared with {start.name} ({start.kind}, {where}): " + "; ".join(part for part in parts if part))
    if not lines:
        return ["start times are not compared, no earlier start of this version reached the main menu"]
    return [*lines, f"these differences also hold what {SYSTEM} still had in memory, the disk and other programs, not only how the scripts were loaded"]


def report(path: Path, uptime: float | None = None) -> list[str]:
    current = parse(path)
    before = earlier(current, path.parent)
    return [*summary(current), conditions(current, before, uptime), *compare(current, before)]
