"""Looks for complete copies of the game below a folder the player chose. Lists folders only: no game file is opened or hashed here."""
from __future__ import annotations

import os
import re
import sys
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_versions  # noqa: E402
import prepare_game as pg  # noqa: E402
import progress  # noqa: E402
from common import overlaps  # noqa: E402
from install_profile import EXE, SCRIPT_DIR  # noqa: E402

MAX_DEPTH = 8
MAX_FOLDERS = 50_000
MAX_SECONDS = 60.0
KEPT_LINES = 40
GAME_FOLDERS = {"nuts", "engine"}
SYSTEM_FOLDERS = {"$recycle.bin", "system volume information", "windows"}
ARCHIVES = {".7z", ".arc", ".bin", ".cab", ".iso", ".rar", ".zip"}
INSTALLER = re.compile(r"^(setup|install|unins).*\.exe$|\.msi$", re.I)
NAME_SURROGATE = 0x20000000  # the reparse tags that lead to another place, unlike those of cloud or compressed files
INNER_PATHS = ("Nuts", "Nuts/Binaries", pg.EXE_DIR, EXE, SCRIPT_DIR, "Nuts/Content", game_versions.PAKS)


@dataclass
class Search:
    folder: Path
    roots: list[Path] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)  # as game_versions.structure returns them
    links: list[str] = field(default_factory=list)
    unreadable: list[str] = field(default_factory=list)
    folders: int = 0
    seconds: float = 0.0
    archives: int = 0
    installers: int = 0
    stopped: str = ""  # why some folders were not looked at

    def lines(self) -> list[str]:
        found = [f"search: {self.folder}", f"search: {self.folders} folder(s) in {self.seconds:.2f} s, {len(self.roots) + len(self.rejected)} candidate(s), "
                 f"{len(self.roots)} complete, {len(self.rejected)} rejected, {self.archives} archive(s), {self.installers} installer(s)"]
        if self.stopped:
            found.append(f"search: stopped early, {self.stopped}")
        found += [f"complete: {path}" for path in self.roots]
        for report in self.rejected[:KEPT_LINES]:
            found += [f"rejected: {report['game']}: {report['reason']}", *[f"  {problem}" for problem in report["problems"]]]
        found += [f"link not followed: {path}" for path in self.links[:KEPT_LINES]]
        return found + [f"not readable: {line}" for line in self.unreadable[:KEPT_LINES]]

    def failure(self) -> dict:
        """Why nothing usable was found, in the form of game_versions.structure."""
        details = [line for report in self.rejected[:KEPT_LINES] for line in (report["game"], report["reason"], *report["problems"])]
        if self.stopped:
            return game_versions.rejected(self.folder, "not_game", "Game executable not found. Choose a folder closer to the game.", self.stopped, *details)
        if len(self.rejected) == 1:
            return self.rejected[0]
        if self.rejected:
            return game_versions.rejected(self.folder, "incomplete", "Required game files are missing.", *details)
        return game_versions.structure(self.folder) or game_versions.rejected(self.folder, "not_game", "Game executable not found.")


def _leads_elsewhere(entry: os.DirEntry) -> bool:
    return entry.is_symlink() or bool(getattr(entry.stat(follow_symlinks=False), "st_reparse_tag", 0) & NAME_SURROGATE)


def _is_candidate(folder: Path) -> bool:
    binaries = folder / pg.EXE_DIR
    return (folder / SCRIPT_DIR).is_dir() or (folder / game_versions.PAKS).is_dir() or binaries.is_dir() and any(binaries.glob("ItTakesTwo*.exe"))


def _judge(folder: Path, own: tuple[Path, ...]) -> dict | None:
    real = {os.path.realpath(folder / rel) for rel in ("", *INNER_PATHS)}
    if any(overlaps(Path(place), path) for place in real for path in own):
        return game_versions.rejected(folder, "location", "The original game and the launcher must be in separate folders.")
    return game_versions.structure(folder)


def search(folder: Path, own: tuple[Path, ...] = (), clock=time.monotonic) -> Search:
    """Breadth first, so copies near the chosen folder come before the limits do. `own` are the launcher's folders."""
    found = Search(Path(folder))
    started = clock()
    skipped = {os.path.normcase(str(path)) for path in own}
    progress.current.stage("Searching folders")
    queue = deque([(str(folder), 0)])
    while queue:
        if found.folders >= MAX_FOLDERS or clock() - started > MAX_SECONDS:
            found.stopped = f"after {found.folders} folders and {clock() - started:.0f} s"
            break
        current, depth = queue.popleft()
        progress.current.tick()
        found.folders += 1
        inner: list[tuple[str, str]] = []
        loose = has_nuts = False
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    name = entry.name.lower()
                    if _leads_elsewhere(entry):
                        found.links.append(entry.path)
                        has_nuts |= name == "nuts"
                    elif entry.is_dir(follow_symlinks=False):
                        inner.append((name, entry.path))
                        has_nuts |= name == "nuts"
                    else:
                        loose |= name == Path(EXE).name.lower()
                        found.archives += os.path.splitext(name)[1] in ARCHIVES
                        found.installers += INSTALLER.search(name) is not None
        except OSError as error:
            found.unreadable.append(f"{current}: {error.strerror or error}")
            continue
        path = Path(current)
        if has_nuts and _is_candidate(path):
            report = _judge(path, own)
            found.roots.append(path) if report is None else found.rejected.append(report)
            inner = [item for item in inner if item[0] not in GAME_FOLDERS]
        elif loose:
            found.rejected.append(game_versions.rejected(path, "incomplete", "Required game files are missing.",
                                                         *[f"missing {rel}" for rel in game_versions.missing_parts(path)]))
        if path == Path(path.anchor):
            inner = [item for item in inner if item[0] not in SYSTEM_FOLDERS]
        inner = [item for item in inner if os.path.normcase(item[1]) not in skipped]
        if depth < MAX_DEPTH:
            queue.extend((child, depth + 1) for _name, child in sorted(inner))
        elif inner and not found.roots:
            found.unreadable.append(f"{current}: deeper than {MAX_DEPTH} folders")
    progress.current.end()
    if not found.roots and not found.stopped:
        # The player may have chosen a folder inside the game.
        around = game_versions.locate(folder)
        if around != Path(folder) and _judge(around, own) is None:
            found.roots.append(around)
    found.seconds = clock() - started
    return found
