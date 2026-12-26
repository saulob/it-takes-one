"""The launcher's own start of the game with a real Proton in its real container. Steam, the library and the game are made up in a temporary folder;
the program in the game's place is launcher/tests/proton_probe.cpp, which writes down what Windows, here Wine, tells it."""
import os
import shutil
import struct
import subprocess
import threading
import time
import unittest
from pathlib import Path

import proton_env
from linux_setup import FakeSteam, LinuxCase, ON_LINUX, backend, install_profile, linux_processes, proton, vdf, wait_until, write
from probe_setup import PROGRAM, ProbeRuns, progress

GE, RUNTIME = "GE-Proton11-19", "SteamLinuxRuntime_4"
SESSION = ("DISPLAY", "WAYLAND_DISPLAY", "PULSE_SERVER", "PIPEWIRE_REMOTE")
LAUNCHER_ONLY = "PYTHONHOME PYTHONPATH APPDIR APPIMAGE ARGV0 OWD".split()
POINTER = 1500  # bytes the X pointer alone lights up, with room to spare


def why_not() -> str:
    """Why nothing can run through the real Proton here, or an empty text."""
    if not ON_LINUX:
        return "Proton exists on Linux only"
    if not PROGRAM.is_file():
        return "ito-proton-probe.exe is not compiled"
    try:
        for name in (GE, RUNTIME):
            proton_env.prepare(name, allowed=False, say=lambda _line: None)
    except proton_env.Problem as problem:
        return str(problem)
    if any(name in os.environ for name in SESSION):
        return "a screen or sound of this session could be reached"
    return "" if shutil.which("Xvfb") else "Xvfb, the screen that exists in memory only, is not here"


class Screen:
    """A screen in memory. Proton does not end without one, and what a player would have seen can be told from its picture."""

    def __init__(self, folder: Path):
        self.picture = folder / "Xvfb_screen0"
        # WSL keeps the folder of the sockets read-only, so Xvfb cannot look for a free number itself.
        for number in range(100 + os.getpid() % 800, 1000):
            self.name = f":{number}"
            self.process = subprocess.Popen(["Xvfb", self.name, "-br", "-screen", "0", "800x600x24", "-nolisten", "tcp", "-fbdir", str(folder)], stdin=subprocess.DEVNULL,
                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if wait_until(lambda: self.process.poll() is not None or self.listening(number), 10) and self.process.poll() is None:
                return
            self.close()
        raise RuntimeError("no screen in memory")

    def listening(self, number: int) -> bool:
        return self.picture.is_file() and f"@/tmp/.X11-unix/X{number}\n" in Path("/proc/net/unix").read_text()

    def lit(self) -> int:
        """Bytes of the picture that are not black."""
        data = self.picture.read_bytes()
        header = struct.unpack(">25I", data[:100])
        pixels = data[header[0] + header[19] * 12:]
        return len(pixels) - pixels.count(0)

    def close(self):
        self.process.terminate()
        self.process.wait()


class RealSteam(FakeSteam):
    """The made-up Steam with the real compatibility tools behind links, as players link a tool kept on another drive."""

    def add_real(self, library):
        apps = self.add_library(library) / "steamapps"
        runtime = apps / "common" / RUNTIME
        runtime.symlink_to(proton_env.folder_of(RUNTIME), target_is_directory=True)
        write(apps / "appmanifest_4183110.acf", vdf("AppState", {"appid": "4183110", "installdir": RUNTIME}))
        tool = self.folder / "compatibilitytools.d" / GE
        tool.parent.mkdir(parents=True)
        tool.symlink_to(proton_env.folder_of(GE), target_is_directory=True)
        self.choose(game=f"{GE}-x86_64")
        return runtime, tool


class Watch(threading.Thread):
    """Looks at the system from beside the launcher while it runs: which processes are the program of Windows, and whose they are."""

    def __init__(self, screen: Screen, data: Path, folder: Path, title: str, seconds: float):
        super().__init__(daemon=True)
        self.data, self.folder, self.title, self.seconds = data, os.path.realpath(folder), title, seconds
        self.over = threading.Event()
        self.seen: dict[int, dict] = {}
        self.screen, self.session = screen, set()
        self.most_lit = 0
        self.names: set[str] = set()
        self.beside: set[str] = set()  # of them, those that ran at the same time as the program
        self.shown_by: list[str] = []

    def programs(self, inside: list[int]) -> list[int]:
        """Told by the file that runs, apart from how the launcher tells the game."""
        return [pid for pid in inside if (path := linux_processes.executable(pid)) and os.path.realpath(path).startswith(self.folder + "/")]

    def look(self, pid: int) -> dict:
        root = linux_processes.PROC / str(pid)
        maps = {line.split(maxsplit=5)[5] for line in linux_processes._read(pid, "maps").decode("utf-8", "replace").splitlines() if len(line.split(maxsplit=5)) == 6}
        try:
            system = (root / "root/etc/os-release").read_text(encoding="utf-8", errors="replace")
        except OSError:
            system = ""
        return {"program": linux_processes.argv(pid)[0], "loader": os.path.realpath(root / "exe") if os.path.lexists(root / "exe") else "", "maps": maps, "system": system,
                "mounts": os.readlink(root / "ns/mnt"), "environment": linux_processes.variables(pid)}

    def run(self):
        began = None
        while not self.over.wait(0.25):
            now = time.clock_gettime(time.CLOCK_MONOTONIC_RAW)  # the other clock of WSL is some percent too slow
            if (lit := self.screen.lit()) > max(self.most_lit, POINTER):
                self.shown_by = sorted(self.names)
            self.most_lit = max(self.most_lit, lit)
            for pid in (inside := linux_processes.in_prefix(self.data)):
                self.names.add(linux_processes.name(pid))
            programs = self.programs(inside)
            if programs:
                self.beside |= {linux_processes.name(pid) for pid in inside}
            for pid in programs:
                began = began or now
                known = self.seen.get(pid, {})
                try:
                    if len(known.get("maps", ())) < 10 or now - known["first"] < 2:
                        known = {"first": now, **known, **self.look(pid)}
                except OSError:
                    continue
                self.seen[pid] = {**known, "last": now}
                self.session |= {name for name in SESSION if known["environment"].get(name, self.screen.name) != self.screen.name}
            if began:
                progress(f"{self.title} | {min(now - began, self.seconds):.0f}/{self.seconds:.0f} s")


@unittest.skipIf(why_not(), why_not())
class ProtonCase(ProbeRuns, LinuxCase):
    """One launcher folder, one library and one prefix for each test."""

    platform = "Proton real"
    timing = {}

    def add_tools(self):
        self.steam.__class__ = RealSteam
        self.runtime, self.proton = self.steam.add_real(self.temp / "microSD ção (2)")

    def setUp(self):
        super().setUp()
        for name in ("XDG_CACHE_HOME", "XDG_CONFIG_HOME"):
            os.environ.pop(name, None)  # LinuxCase puts the environment back; the player's folders are those of the made-up home
        self.put_probe()
        self.steam.open()
        (self.temp / "screen").mkdir()
        self.screen = Screen(self.temp / "screen")
        self.addCleanup(self.screen.close)
        self.protect()

    def record_name(self):
        return "\\\\?\\unix" + str(self.record_file).replace("/", "\\")

    def go(self, title, plan, variables=None):
        self.watch = Watch(self.screen, self.data, self.game, title, plan["seconds"])
        self.watch.start()
        try:
            return super().go(title, plan, {"DISPLAY": self.screen.name, **(variables or {})})
        finally:
            self.watch.over.set()
            self.watch.join()
            self.assertEqual(self.watch.session, set(), "the screen or sound of this session could be reached")
            self.assertLess(self.watch.most_lit, POINTER, f"a window was opened while these ran: {self.watch.shown_by}")

    def main_process(self) -> dict:
        """What was seen from Linux of the game's process that lived longest."""
        self.assertTrue(self.watch.seen, "no process of the program was seen in the launcher's prefix")
        return max(self.watch.seen.values(), key=lambda seen: seen["last"] - seen["first"])

    def check_proton(self):
        """The program ran in the Wine of the chosen Proton, which Proton itself had started in the container of Steam."""
        start, seen, tool = self.check_started(), self.main_process(), os.path.realpath(self.proton)
        self.assertTrue(start["wine"] and Path(seen["loader"]).name.startswith("wine"), f"the program did not run in Wine, but in {seen['loader']}")
        self.assertIn("steam.exe", self.watch.beside, "Proton's own start of the program was left out")
        self.assertTrue(seen["loader"].startswith(tool + "/files/"), f"another Wine than the one of the chosen Proton: {seen['loader']}")
        self.assertIn(f"{tool}/files/lib/wine/x86_64-unix/ntdll.so", seen["maps"], "another Wine than the one of the chosen Proton")
        self.assertIn("ID=steamrt", seen["system"], "the program did not run in the container of Steam")
        self.assertIn('VERSION_ID="4"', seen["system"], "the program did not run in the container of Steam")
        self.assertNotEqual(seen["mounts"], os.readlink("/proc/self/ns/mnt"), "the program did not run in the container of Steam")
        self.assertTrue((self.data / "tracked_files").is_file() and (self.data / "config_info").is_file(), "Proton did not make the prefix")
        self.assertEqual(os.path.realpath(seen["environment"]["WINEPREFIX"]), str(self.data / "pfx"), "the program ran in another prefix")

    def check_places(self):
        """Windows names and Linux files, compared by the files."""
        folders = self.check_started()["folders"]
        self.assertTrue(os.path.samefile(folders["UserDir"]["linux"] or "/", self.layout.saves), "-UserDir leads to another folder")
        self.assertTrue(os.path.samefile(folders["LocalAppData"]["linux"], self.data / "pfx" / proton.LOCAL), "Local AppData is not the one of the launcher's prefix")
        self.assertTrue(os.path.samefile(folders["Program"]["linux"], self.game / install_profile.EXE))
        self.assertTrue(os.path.samefile(folders["Working"]["linux"], (self.game / install_profile.EXE).parent))
        for name in ("RoamingAppData", "LocalAppDataLow", "Documents", "SavedGames", "Profile", "Temp"):
            self.assertTrue(Path(os.path.realpath(folders[name]["linux"])).is_relative_to(os.path.realpath(self.data)), f"{name} lies outside the launcher's prefix: {folders[name]}")

    def check_environment(self, image: Path, kept: dict):
        """Nothing of the AppImage mounted at `image` reached the game, and what Steam and Gamescope set did."""
        start, seen = self.check_started(), self.main_process()
        self.assertEqual([name for name in LAUNCHER_ONLY if name in seen["environment"] or name in start["variables"]], [], "a variable of the launcher reached the game")
        self.assertEqual([name for name, value in seen["environment"].items() if str(image) in value], [], "a folder of the launcher reached the game")
        self.assertEqual([path for path in seen["maps"] if path.startswith(str(image))], [], "a library of the launcher was loaded")
        self.assertEqual({name: start["variables"].get(name) for name in kept}, kept)

    def check_ended_in_time(self, result, text: str):
        """A game that never appears is given up and leaves nothing running."""
        self.assertIn("did not start in time", getattr(result, "message", ""), "the limit of time was ignored")
        self.assertIn("result: the game did not start in time", text)
        self.assertEqual(linux_processes.in_prefix(self.data), [], "what was started is still running")

    def check_nothing_left(self, seconds=15.0):
        """Wine's own services end by themselves some seconds after the last program."""
        self.assertTrue(wait_until(lambda: not linux_processes.in_prefix(self.data), seconds),
                        f"processes were left running: {[linux_processes.name(pid) for pid in linux_processes.in_prefix(self.data)]}")


__all__ = ["GE", "ProtonCase", "RUNTIME", "Screen", "backend", "install_profile", "linux_processes", "progress", "proton", "proton_env", "wait_until", "why_not", "write"]
