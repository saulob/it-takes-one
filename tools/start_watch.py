"""What shows from outside how far the game got: its windows, the libraries it loaded, its work and the files it wrote.

Everything is only read, twice a second at most: nothing is injected, focused, closed or ended. A time is written down when a fact was
seen, never because time passed; the periodic lines say what the process did since the last one.
"""
from __future__ import annotations

import ctypes
import datetime
import os
import re
import struct
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import compile_dialog
import linux_processes
import processes

PROCESS_QUERY_INFORMATION, PROCESS_VM_READ, PROCESS_QUERY_LIMITED_INFORMATION = 0x0400, 0x0010, 0x1000
ALL_MODULES = 3
# Libraries every version loads only when it needs them, so that each one is a step of the start.
LIBRARIES = {"gfsdk_aftermath_lib.x64.dll": "the graphics library of NVIDIA", "physx3_x64.dll": "the physics library",
             "xaudio2_9redist.dll": "the sound library", "mfplat.dll": "the video library", "libscepad.dll": "the controller library"}
HEARTBEATS = (10, 20, 30, 45, 60, 90, 120, 180, 240, 300, 420, 600)  # seconds; then every LAST_HEARTBEAT
LAST_HEARTBEAT = 600
MOVIE_HEADER_BYTES = 1 << 20
SHORT_MOVIE = 3.0  # seconds
SLOW_SECONDS = 2.0  # between two looks at libraries and files
CALM_SECONDS = 5.0  # between two looks at the windows once the mod has spoken
MOST_FILES = 12
MOST_PLACES = 40
GAME_WINDOW = "UnrealWindow"
BUSY_SHARE = 0.2  # of one processor core
READING_BYTES = 1 << 20
IGNORED = re.compile(r"^Saved/(?:SaveGames|Paks|Screenshots)/", re.I)
EVENT_MENU = re.compile(r"^main menu")
GFN_LOG = Path("NVIDIA Corporation") / "GfnRuntimeSdk" / "GfnRuntimeSdk.log"
MOST_GFN_LINES = 200


@dataclass(frozen=True)
class Window:
    handle: int
    kind: str
    title: str
    visible: bool
    hung: bool
    width: int = 0
    height: int = 0
    minimized: bool = False
    on_screen: bool = True
    in_front: bool = False

    def place(self) -> str:
        if self.minimized:
            return "minimized"
        if not self.on_screen:
            return "outside every screen"
        return "in front" if self.in_front else "behind another window"

    def text(self) -> str:
        return f"'{self.title.strip()}' ({self.kind}, {self.width}x{self.height})"


@dataclass(frozen=True)
class Work:
    cpu: float  # seconds
    memory: int
    read: int
    written: int


class Probe:
    """One process seen from outside. Without the right to look it answers nothing. Windows are seen on Windows only: other systems have no
    way to list them that works in every session."""

    sees_windows = sys.platform == "win32"

    def __init__(self, pid: int):
        self.pid, self.handle, self.kernel = pid, None, None
        if sys.platform != "win32":
            return
        from ctypes import wintypes
        self.kernel = kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes, kernel.OpenProcess.restype = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD), wintypes.HANDLE
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        kernel.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.c_void_p,) * 4
        kernel.GetProcessIoCounters.argtypes = (wintypes.HANDLE, ctypes.c_void_p)
        kernel.K32GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD)
        kernel.K32EnumProcessModulesEx.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.DWORD)
        kernel.K32GetModuleBaseNameW.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.LPWSTR, wintypes.DWORD)
        self.handle = (kernel.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, pid)
                       or kernel.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid) or None)

    def close(self) -> None:
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None

    def work(self) -> Work | None:
        if sys.platform != "win32":
            seen = linux_processes.work(self.pid)
            return Work(*seen) if seen else None
        if not self.handle:
            return None
        times, counters = (ctypes.c_ulonglong * 4)(), (ctypes.c_ulonglong * 6)()
        memory = (ctypes.c_size_t * 9)()
        address = ctypes.addressof(times)
        if not self.kernel.GetProcessTimes(self.handle, address, address + 8, address + 16, address + 24):
            return None
        ctypes.cast(memory, ctypes.POINTER(ctypes.c_ulong))[0] = ctypes.sizeof(memory)
        self.kernel.GetProcessIoCounters(self.handle, counters)
        self.kernel.K32GetProcessMemoryInfo(self.handle, memory, ctypes.sizeof(memory))
        return Work((times[2] + times[3]) / 1e7, memory[2], counters[3], counters[4])

    def libraries(self) -> set[str]:
        """Lower-case names of the libraries loaded now."""
        if sys.platform != "win32":
            return linux_processes.libraries(self.pid)
        if not self.handle:
            return set()
        modules, needed = (ctypes.c_void_p * 1024)(), ctypes.c_ulong()
        if not self.kernel.K32EnumProcessModulesEx(self.handle, modules, ctypes.sizeof(modules), ctypes.byref(needed), ALL_MODULES):
            return set()
        found, name = set(), ctypes.create_unicode_buffer(260)
        for module in modules[:min(needed.value // ctypes.sizeof(ctypes.c_void_p), len(modules))]:
            if self.kernel.K32GetModuleBaseNameW(self.handle, module, name, len(name)):
                found.add(name.value.lower())
        return found

    def windows(self) -> list[Window]:
        if sys.platform != "win32":
            return []
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32")
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.GetClassNameW.argtypes = user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.c_void_p]
        user32.IsWindowVisible.argtypes = user32.IsHungAppWindow.argtypes = user32.IsIconic.argtypes = [wintypes.HWND]
        user32.MonitorFromWindow.argtypes, user32.MonitorFromWindow.restype = [wintypes.HWND, wintypes.DWORD], wintypes.HMONITOR
        user32.GetForegroundWindow.restype = wintypes.HWND
        front = user32.GetForegroundWindow()
        found: list[Window] = []

        def top_level(window, _) -> bool:
            owner = wintypes.DWORD()
            user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
            if owner.value == self.pid:
                kind, title, rect = ctypes.create_unicode_buffer(64), ctypes.create_unicode_buffer(128), (wintypes.LONG * 4)()
                user32.GetClassNameW(window, kind, len(kind))
                user32.GetWindowTextW(window, title, len(title))
                user32.GetWindowRect(window, rect)
                found.append(Window(window or 0, kind.value, title.value, bool(user32.IsWindowVisible(window)), bool(user32.IsHungAppWindow(window)),
                                    rect[2] - rect[0], rect[3] - rect[1], bool(user32.IsIconic(window)), bool(user32.MonitorFromWindow(window, 0)), window == front))
            return True

        user32.EnumWindows(callback_type(top_level), 0)
        return found

    def uses(self, path: Path) -> bool:
        return self.pid in processes.file_users(path)

    def dialog_texts(self) -> list[str]:
        return compile_dialog.window_texts(self.pid)


def _size(count: int) -> str:
    return f"{count / (1 << 30):.1f} GB" if count >= 1 << 30 else f"{count / (1 << 20):.0f} MB"


class StartWatch:
    """The timeline of one start. `log` is a session.SessionLog; `clock` counts seconds and `wall` tells the time of day."""

    def __init__(self, log, probe: Probe, save_dir: Path, clock=time.monotonic, wall=time.time, movie: Path | None = None):
        self.log, self.probe, self.save_dir, self.clock, self.wall = log, probe, Path(save_dir), clock, wall
        self.began, self.started = clock(), wall()
        self.marks: list[tuple[float, str]] = []
        self.keys: set[str] = set()
        self.confirmed = False
        self.shown: dict[int, Window] = {}
        self.hung_since: float | None = None
        self.next_windows = self.next_slow = 0.0
        self.beats = 0
        self.last_work: tuple[float, Work] | None = None
        self.files = self.written()
        self.failure = ""
        self.place, self.places = "", 0
        self.movie, self.movie_since = movie, None

    def elapsed(self) -> float:
        return self.clock() - self.began

    def follow(self, probe: Probe) -> None:
        """Another process of the same game took over."""
        self.probe.close()
        self.probe, self.shown, self.last_work, self.hung_since = probe, {}, None, None

    def mark(self, key: str, text: str, at: float | None = None, quiet: bool = False) -> None:
        """A fact, written down once with the time it was seen or, for a file, the time it was written. `quiet` ones have a line of their own."""
        if key in self.keys:
            return
        self.keys.add(key)
        at = self.elapsed() if at is None else at
        self.marks.append((at, text))
        if quiet:
            return
        stamp = datetime.datetime.fromtimestamp(self.started + at)
        self.log.session(f"start +{at:.1f} s ({stamp:%H:%M:%S}): {text}")

    def event(self, category: str, text: str) -> None:
        """An event of the mod, which proves that its scripts compiled and run."""
        self.mark("event", f"first event of the mod: {category}")
        self.confirmed = True
        if category == "Menu" and EVENT_MENU.match(text):
            self.mark("menu", "the main menu is open")

    def written(self) -> dict[str, float]:
        found = {}
        if self.save_dir.is_dir():
            for path in self.save_dir.rglob("*"):
                rel = path.relative_to(self.save_dir).as_posix()
                try:
                    if not IGNORED.match(rel) and path.is_file():
                        found[rel] = path.stat().st_mtime
                except OSError:
                    continue
        return found

    def poll(self) -> None:
        now = self.elapsed()
        try:
            if now >= self.next_windows:
                self.next_windows = now + (CALM_SECONDS if self.confirmed else 0)
                self.look_at_windows(now)
                self.look_at_movie(now)
            if self.confirmed:
                return
            if now >= self.next_slow:
                self.next_slow = now + SLOW_SECONDS
                self.look_at_files()
                missing = [name for name in LIBRARIES if name not in self.keys]
                for name in missing and sorted(self.probe.libraries().intersection(missing)):
                    self.mark(name, f"{LIBRARIES[name]} was loaded ({name})")
            due = HEARTBEATS[self.beats] if self.beats < len(HEARTBEATS) else HEARTBEATS[-1] + LAST_HEARTBEAT * (self.beats - len(HEARTBEATS) + 1)
            if now >= due:
                self.beats += 1
                self.heartbeat(now)
        except (OSError, ValueError, ctypes.ArgumentError) as error:
            if not self.failure:
                self.failure = f"{type(error).__name__}: {error}"
                self.log.session(f"the game cannot be watched while it starts: {self.failure}")

    def look_at_windows(self, now: float) -> None:
        windows = {window.handle: window for window in self.probe.windows()}
        for handle, window in windows.items():
            before = self.shown.get(handle)
            if window.visible and not (before and before.visible):
                first = "visible" not in self.keys
                self.mark("visible" if first else f"window {window.kind} {window.title}", f"{'first visible' if first else 'visible'} window: {window.text()}")
                if window.kind == compile_dialog.DIALOG_CLASS:
                    self.dialog(window)
            elif before is None and window.title.strip():
                self.mark(f"hidden {window.kind} {window.title}", f"hidden window: {window.text()}")
        gone = [window for handle, window in self.shown.items() if window.visible and handle not in windows]
        if gone and not any(window.visible for window in windows.values()):
            self.log.session(f"start +{now:.1f} s: the last visible window closed: {gone[0].text()}")
        elif gone:
            self.mark(f"replaced {gone[0].kind}", f"a window of the start closed and another one stays: {gone[0].text()}")
        hung = [window for window in windows.values() if window.visible and window.hung]
        if hung and self.hung_since is None:
            self.hung_since = now
            self.log.session(f"start +{now:.1f} s: {hung[0].text()} does not respond; the game is busy or stuck")
        elif not hung and self.hung_since is not None:
            self.log.session(f"start +{now:.1f} s: the window responds again after {now - self.hung_since:.1f} s")
            self.hung_since = None
        self.shown = windows
        self.look_at_place(now)

    def look_at_place(self, now: float) -> None:
        """Where the largest window stands, each time that changes."""
        window = max((window for window in self.shown.values() if window.visible), key=lambda window: (window.kind == GAME_WINDOW, window.width * window.height), default=None)
        place = window.place() if window else ""
        if place and place != self.place:
            self.places += 1
            if self.places <= MOST_PLACES:
                self.log.session(f"start +{now:.1f} s: the window is {place}")
        self.place = place

    def look_at_movie(self, now: float) -> None:
        """The game's opening video, played by the engine itself while its file is open."""
        if self.movie is None or "movie closed" in self.keys:
            return
        playing = self.probe.uses(self.movie)
        window = f"the window is {self.place}" if self.place else "no window is visible" if self.probe.sees_windows else "windows are not observed on this system"
        if self.hung_since is not None:
            window += " and does not respond"
        if playing and self.movie_since is None:
            self.movie_since = now
            self.mark("movie", f"the opening video was opened; {window}")
        elif not playing and self.movie_since is not None:
            self.mark("movie closed", f"the opening video was closed after {now - self.movie_since:.1f} s; {window}")

    def dialog(self, window: Window) -> None:
        self.log.session(f"the game shows a message box: {window.text()}")
        for text in self.probe.dialog_texts():
            if compile_dialog.MARKER not in text:  # those are written down with the compile errors
                for line in text.splitlines():
                    self.log.write(f"[message box] {line}")

    def look_at_files(self) -> None:
        current = self.written()
        changed = {rel: stamp for rel, stamp in current.items() if self.files.get(rel) != stamp and stamp >= self.started - 2}
        self.files = current
        for rel, stamp in sorted(changed.items(), key=lambda item: item[1]):
            group = "/".join(rel.split("/")[:3])
            if len([key for key in self.keys if key.startswith("file ")]) < MOST_FILES:
                self.mark(f"file {group}", f"the game wrote {rel}", max(stamp - self.started, 0.0))

    def heartbeat(self, now: float) -> None:
        work = self.probe.work()
        visible = [window for window in self.shown.values() if window.visible]
        window = "windows are not observed on this system" if not self.probe.sees_windows else "no window" if not self.shown else "no visible window" if not visible else f"window {'not responding' if self.hung_since is not None else 'responding'}"
        if work is None:
            self.log.session(f"start +{now:.0f} s: still starting, {window}; its work cannot be read")
            return
        then, before = self.last_work or (0.0, Work(0.0, 0, 0, 0))
        self.last_work = now, work
        span, cpu, read, written = max(now - then, 0.001), work.cpu - before.cpu, work.read - before.read, work.written - before.written
        doing = "computing" if cpu >= BUSY_SHARE * span else "reading files" if read >= READING_BYTES else "waiting, nearly no work"
        self.log.session(f"start +{now:.0f} s: still starting, {doing}: processor {cpu:.1f} s of the last {span:.0f} s ({work.cpu:.0f} s in all), read {_size(read)}, "
                         f"wrote {_size(written)}, memory {_size(work.memory)}, {window}; last step seen: {self.last_step()}")

    def in_order(self) -> list[tuple[float, str]]:
        return sorted(self.marks, key=lambda mark: mark[0])

    def last_step(self) -> str:
        if not self.marks:
            return "none"
        at, text = self.in_order()[-1]
        return f"{text} (+{at:.1f} s)"

    def finish(self) -> None:
        """What the start got to and what was never seen, for the end of the log."""
        try:
            self.look_at_files()
        except OSError:
            pass
        self.log.session("start timeline: " + ("; ".join(f"+{at:.1f} s {text}" for at, text in self.in_order()) or "nothing was seen"))
        missing = [text for key, text in (("visible", "a visible window"), ("menu", "the main menu"), ("event", "an event of the mod")) if key not in self.keys and (key != "visible" or self.probe.sees_windows)]
        if self.movie is not None and "movie" not in self.keys:
            missing.append("the opening video")
        if missing:
            self.log.session(f"never seen: {', '.join(missing)}; last step seen: {self.last_step()}")
        if self.hung_since is not None:
            self.log.session(f"the window had not responded for {self.elapsed() - self.hung_since:.1f} s when the game ended")
        self.probe.close()


def movie_seconds(path: Path) -> float | None:
    """How long an MP4 file plays, from its movie header."""
    size = path.stat().st_size
    with open(path, "rb") as handle:
        for start in dict.fromkeys((0, max(size - MOVIE_HEADER_BYTES, 0))):
            handle.seek(start)
            data = handle.read(MOVIE_HEADER_BYTES)
            at = data.find(b"mvhd")
            if at < 0 or len(data) < at + 36:
                continue
            scale, length = struct.unpack_from(">IQ", data, at + 24) if data[at + 4] == 1 else struct.unpack_from(">II", data, at + 16)
            return length / scale if scale else None
    return None


def movie_fact(path: Path) -> str:
    """The opening video this installation has. A copy whose video was exchanged for an empty one shows nothing, whoever starts it."""
    try:
        size, seconds = path.stat().st_size, movie_seconds(path)
    except OSError:
        return "opening video: this installation has none"
    fact = f"opening video {path.name}: {size} bytes, {'unknown length' if seconds is None else f'{seconds:.1f} s'}"
    return fact + ("; too short to be the original one, so this installation shows no opening" if seconds is not None and seconds < SHORT_MOVIE else "")


def import_gfn_log(log, local: Path, started: float) -> int:
    """NVIDIA's library inside the game keeps its own log in Local AppData; its lines of this session are added to the session log."""
    path = local / GFN_LOG
    try:
        if os.path.islink(path) or not path.is_file() or path.stat().st_mtime < started - 2:
            return 0
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as error:
        log.session(f"the log of NVIDIA's library cannot be read: {error}")
        return 0
    since = f"{datetime.datetime.fromtimestamp(started - 1):%Y-%m-%dT%H:%M:%S}"
    lines = [line for line in lines if line.strip() and not (re.match(r"\d{4}-\d\d-\d\dT", line) and line[:19] < since)]
    for line in lines[-MOST_GFN_LINES:]:
        log.write(f"[gfn] {line}")
    if lines:
        log.session(f"{path.name}: {len(lines)} line(s) of NVIDIA's library inside the game" + (f", the last {MOST_GFN_LINES}" if len(lines) > MOST_GFN_LINES else "") + " consolidated above")
    return len(lines)
