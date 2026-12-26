"""The start of the game as its log tells it, and sessions whose processes do not end as they should.

The timeline runs on a stand-in for the process and a clock of its own; the rest on Python processes without a window, each with a limited life.
"""
import argparse
import ctypes
import dataclasses
import os
import re
import struct
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import ROOT, isolated_dir, simulated_session
from launcher_setup import LauncherCase, backend
from report_setup import shown_report

import compile_dialog
import overlay
import processes
import session
import start_watch
from start_watch import Window, Work

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
GAME = Window(1, "UnrealWindow", "It Takes Two  ", True, False, 1920, 1080)
MENU = "main menu state 0 -> 1 (1 title, 2 menu, 3 chapters, 4 characters)"
# Leaves a program open that holds one stream of the game, until its file is taken away or half a minute has passed.
STAY = "import os,sys,time; end=time.time()+30\nwhile os.path.exists(sys.argv[1]) and time.time()<end: time.sleep(0.05)"
LEAVE = ("import os,subprocess,sys; print('to the end', flush=True); os.set_inheritable({kept_back}, False); "
         "subprocess.Popen([sys.executable,'-I','-c',{stay!r},sys.argv[1]], stdin=subprocess.DEVNULL, creationflags=0x08000000 if sys.platform == 'win32' else 0, close_fds=False, "
         "**{{('stdout','stderr')[{kept_back}-1]: subprocess.DEVNULL}})")


class Log:
    def __init__(self):
        self.lines = []

    def write(self, line, echo=False):
        self.lines.append(line)

    def session(self, text):
        self.write(f"[session] {text}")

    def text(self):
        return "\n".join(self.lines)


class FakeProbe:
    sees_windows = True

    def __init__(self):
        self.shown, self.loaded, self.texts, self.done, self.closed = [], set(), [], Work(0, 0, 0, 0), False

    def windows(self):
        return list(self.shown)

    def libraries(self):
        return set(self.loaded)

    def dialog_texts(self):
        return self.texts

    def work(self):
        return self.done

    def close(self):
        self.closed = True


class TimelineTests(unittest.TestCase):
    def setUp(self):
        self._dir = isolated_dir("timeline")
        self.saves = self._dir.__enter__() / "ItTakesTwo"
        self.addCleanup(self._dir.__exit__, None, None, None)
        self.saves.mkdir()
        (self.saves / "SaveData.Nuts").write_bytes(b"old")
        os.utime(self.saves / "SaveData.Nuts", (1_000_000_000, 1_000_000_000))
        self.now, self.log, self.probe = 0.0, Log(), FakeProbe()
        self.watch = start_watch.StartWatch(self.log, self.probe, self.saves, clock=lambda: self.now)

    def run_to(self, seconds, step=0.5, cpu=0.0, read=0):
        """Half-second polls while the process computes `cpu` seconds a second and reads `read` bytes a second."""
        while self.now < seconds:
            self.now += step
            done = self.probe.done
            self.probe.done = Work(done.cpu + cpu * step, 1 << 30, done.read + int(read * step), done.written)
            self.watch.poll()

    def beats(self):
        return [line for line in self.log.lines if "still starting" in line]

    def test_a_normal_start_is_a_list_of_facts_in_order(self):
        self.run_to(3, cpu=1)
        self.watch.mark("pak", "the mod's pak was opened", quiet=True)
        self.probe.loaded = {"kernel32.dll", "physx3_x64.dll"}
        self.run_to(6, cpu=1)
        self.probe.shown = [GAME]
        self.probe.loaded |= {"libscepad.dll"}
        self.run_to(9, cpu=1)
        self.watch.event("Menu", MENU)
        self.run_to(300, cpu=1)
        self.watch.mark("end", "the game ended with code 0", quiet=True)
        self.watch.finish()
        text = self.log.text()
        timeline = next(line for line in self.log.lines if "start timeline" in line)
        places = [timeline.index(part) for part in ("the mod's pak was opened", "physics library", "first visible window: 'It Takes Two'", "first event of the mod: Menu",
                                                    "the main menu is open", "ended with code 0")]
        self.assertEqual(places, sorted(places))
        self.assertNotIn("never seen", text)
        self.assertEqual(self.beats(), [], "nothing periodic once the mod has spoken")
        self.assertTrue(self.probe.closed)

    def test_a_slow_start_says_what_the_process_does_and_never_that_it_failed(self):
        self.run_to(30, cpu=0.98)
        self.assertIn("computing: processor 9.8 s of the last 10 s", self.beats()[1])
        self.run_to(60, read=80 << 20)
        self.assertIn("reading files", self.beats()[-1])
        self.run_to(120)
        self.assertIn("waiting, nearly no work", self.beats()[-1])
        self.run_to(3000, step=1)
        self.assertLessEqual(len(self.beats()), 17, "a long start may not fill the log")
        self.assertIn("last step seen: none", self.beats()[-1])
        for word in ("error", "failed", "timeout"):
            self.assertNotIn(word, self.log.text().lower())

    def test_what_was_never_seen_is_named(self):
        self.watch.mark("pak", "the mod's pak was opened", quiet=True)
        self.run_to(20)
        self.probe.shown = [GAME]
        self.run_to(25)
        self.watch.finish()
        self.assertIn("never seen: the main menu, an event of the mod; last step seen: first visible window", self.log.text())

    def test_another_first_event_confirms_the_mod_but_not_the_menu(self):
        self.watch.event("View", "x")
        self.watch.finish()
        self.assertIn("first event of the mod: View", self.log.text())
        self.assertIn("never seen: a visible window, the main menu;", self.log.text())

    def test_a_window_that_does_not_respond(self):
        self.probe.shown = [GAME]
        self.run_to(5)
        self.probe.shown = [Window(1, "UnrealWindow", "It Takes Two  ", True, True, 1920, 1080)]
        self.run_to(20, cpu=1)
        self.assertEqual(self.log.text().count("does not respond"), 1)
        self.assertIn("window not responding", self.beats()[-1])
        self.probe.shown = [GAME]
        self.run_to(21)
        self.assertRegex(self.log.text(), r"the window responds again after 15\.\d s")
        self.probe.shown = []
        self.run_to(22)
        self.assertIn("the last visible window closed: 'It Takes Two'", self.log.text())
        self.probe.shown = [Window(2, "UnrealWindow", "It Takes Two  ", True, True, 1920, 1080)]
        self.run_to(30)
        self.watch.finish()
        self.assertRegex(self.log.text(), r"had not responded for 7\.\d s when the game ended")

    def show(self, **changes):
        self.probe.shown = [dataclasses.replace(GAME, **changes)]

    def test_where_the_window_stands_is_written_when_it_changes(self):
        for at, changes, place in ((2, {}, "behind another window"), (4, {"minimized": True}, "minimized"), (6, {"in_front": True}, "in front"),
                                   (8, {"on_screen": False}, "outside every screen")):
            self.show(**changes)
            self.run_to(at)
            self.assertEqual(self.log.text().count(f"the window is {place}"), 1, place)

    def test_a_splash_and_an_exchanged_window_are_told_apart_from_the_game(self):
        splash = Window(7, "SplashScreenClass", "Loading", True, False, 600, 300)
        self.probe.shown = [splash]
        self.run_to(2)
        self.probe.shown = [splash, GAME]
        self.run_to(3)
        self.probe.shown = [GAME]
        self.run_to(4)
        self.assertIn("a window of the start closed and another one stays: 'Loading'", self.log.text())
        self.assertNotIn("the last visible window closed", self.log.text())

    def test_the_opening_video_is_followed_with_what_the_window_did(self):
        movie, playing = self.saves / "opening.mp4", []
        self.probe.uses = lambda path: path == movie and bool(playing)
        self.watch = start_watch.StartWatch(self.log, self.probe, self.saves, clock=lambda: self.now, movie=movie)
        self.show(minimized=True, hung=True)
        self.run_to(2)
        playing.append(1)
        self.run_to(6)
        self.show(in_front=True)
        self.run_to(14)
        playing.clear()
        self.run_to(16)
        self.assertIn("the opening video was opened; the window is minimized and does not respond", self.log.text())
        self.assertRegex(self.log.text(), r"the opening video was closed after 12\.\d s; the window is in front")
        self.watch.finish()
        self.assertNotRegex(self.log.text(), r"never seen: [^;]*the opening video")

    def test_an_opening_video_never_opened_is_named(self):
        self.probe.uses = lambda _path: False
        self.watch = start_watch.StartWatch(self.log, self.probe, self.saves, clock=lambda: self.now, movie=self.saves / "opening.mp4")
        self.run_to(5)
        self.watch.finish()
        self.assertRegex(self.log.text(), r"never seen: .*the opening video")

    def test_message_boxes_are_written_down_once_with_their_text(self):
        self.probe.shown = [Window(9, compile_dialog.DIALOG_CLASS, "Fatal", True, False, 400, 200)]
        self.probe.texts = ["Fatal", "The graphics device was lost\nD3D11", f"{compile_dialog.MARKER}: x"]
        self.run_to(3)
        self.assertEqual(self.log.text().count("[message box] The graphics device was lost"), 1)
        self.assertNotIn(compile_dialog.MARKER, self.log.text())

    def test_hidden_and_unnamed_windows_do_not_count_as_visible(self):
        self.probe.shown = [Window(3, "IME", "Default IME", False, False), Window(4, "GDI+", "", False, False)]
        self.run_to(1)
        self.watch.finish()
        self.assertIn("hidden window: 'Default IME' (IME, 0x0)", self.log.text())
        self.assertIn("never seen: a visible window", self.log.text())

    def test_the_files_the_game_wrote_have_their_own_time_and_none_of_the_mods_events(self):
        config = self.saves / "Saved" / "Config" / "WindowsNoEditor"
        config.mkdir(parents=True)
        (self.saves / "Saved" / "SaveGames").mkdir()
        (self.saves / "Saved" / "SaveGames" / "itp_00001_01_01_View_x.sav").write_bytes(b"")
        for number in range(40):
            (config / f"{number}.ini").write_bytes(b"")
            os.utime(config / f"{number}.ini", (self.watch.started + 4, self.watch.started + 4))
        self.run_to(2.5)
        self.watch.finish()
        self.assertEqual(self.log.text().count("[session] start +4.0 s"), 1)
        self.assertIn("the game wrote Saved/Config/WindowsNoEditor/", self.log.text())
        for part in ("SaveGames", "SaveData"):
            self.assertNotIn(part, self.log.text())

    def test_a_process_that_cannot_be_watched_is_said_once_and_holds_nothing_up(self):
        self.probe.windows = mock.Mock(side_effect=OSError(5, "denied"))
        self.run_to(30)
        self.assertEqual(self.log.text().count("cannot be watched"), 1)
        self.probe.windows = lambda: []
        self.probe.work = lambda: None
        self.run_to(60)
        self.assertIn("its work cannot be read", self.log.text())


def movie(seconds, version=0):
    times = struct.pack(">QQIQ" if version else ">IIII", 0, 0, 1000, round(seconds * 1000))
    return b"\0\0\0\x08mdat" + b"\0\0\0\x6cmvhd" + bytes([version, 0, 0, 0]) + times + bytes(80)


class OpeningVideoTests(unittest.TestCase):
    def test_a_copy_without_the_real_video_is_named(self):
        with isolated_dir("movie") as folder:
            path = folder / "opening.mp4"
            self.assertIn("has none", start_watch.movie_fact(path))
            for version in (0, 1):
                path.write_bytes(movie(12.8, version))
                self.assertAlmostEqual(start_watch.movie_seconds(path), 12.8)
                self.assertNotIn("too short", start_watch.movie_fact(path))
                path.write_bytes(movie(0.9, version))
                self.assertIn("too short to be the original one", start_watch.movie_fact(path))
            path.write_bytes(b"no video")
            self.assertIn("unknown length", start_watch.movie_fact(path))


@unittest.skipUnless(os.name == "nt", "windows need Windows")
class WindowOptionTests(unittest.TestCase):
    def program(self, folder, subsystem):
        head = bytearray(512)
        head[:2], head[60:64], head[128:132], head[220:222] = b"MZ", struct.pack("<I", 128), b"PE\0\0", struct.pack("<H", subsystem)
        path = folder / f"program{subsystem}.exe"
        path.write_bytes(head)
        return path

    def test_the_games_window_is_shown_normally_and_only_consoles_are_kept_away(self):
        with isolated_dir("options") as folder:
            for subsystem, flags in ((2, 0), (3, session.CREATE_NO_WINDOW)):
                chosen, startup = session.window_options(str(self.program(folder, subsystem)))
                self.assertEqual((chosen, startup.wShowWindow), (flags, 1))
                self.assertTrue(startup.dwFlags & subprocess.STARTF_USESHOWWINDOW)

    def test_nothing_asks_the_game_to_leave_out_its_opening(self):
        skipping = [argument for argument in overlay.LAUNCH_ARGUMENTS if re.search("movie|splash|intro|skip|nullrhi|unattended|minimi", argument, re.I)]
        self.assertEqual(skipping, [])


class GfnLogTests(unittest.TestCase):
    def test_only_the_lines_of_this_session_are_added(self):
        with isolated_dir("gfn") as root:
            path = root / start_watch.GFN_LOG
            path.parent.mkdir(parents=True)
            started = time.time()
            now = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(started + 5))
            path.write_text(f"2020-01-01T10:00:00.000[E] old\n{now}.334[E] GfnRuntimeBootstrap.c:554  Could not get MessageBus interface\n\n", encoding="utf-8")
            log = Log()
            self.assertEqual(start_watch.import_gfn_log(log, root, started), 1)
            self.assertIn("[E] GfnRuntimeBootstrap.c:554  Could not get MessageBus interface", log.text(), "an error stays an error")
            self.assertNotIn("old", log.text())
            self.assertTrue(path.is_file())
            os.utime(path, (1, 1))
            self.assertEqual(start_watch.import_gfn_log(Log(), root, started), 0)
            self.assertEqual(start_watch.import_gfn_log(Log(), root / "nothing", started), 0)

    @unittest.skipUnless(sys.platform == "win32", "needs Windows")
    def test_the_library_can_create_its_folder_in_the_games_profile(self):
        """The call NVIDIA's library makes, with the slash it uses: it fails with error 3 where the folder above is missing."""
        create = ctypes.WinDLL("shell32").SHCreateDirectoryExW
        create.argtypes = (ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_void_p)
        with isolated_dir("gfn") as root:
            bare = str(root / "bare").replace("/", "\\")
            os.mkdir(bare)
            self.assertEqual(create(None, bare + "/NVIDIA Corporation/GfnRuntimeSdk", None), 3)
            layout = backend.Layout(root / "launcher")
            backend.create_profile(layout)
            local = str(layout.home / "AppData" / "Local").replace("/", "\\")
            self.assertEqual(create(None, local + "/NVIDIA Corporation/GfnRuntimeSdk", None), 0)
            self.assertTrue((layout.home / "AppData/Local/NVIDIA Corporation/GfnRuntimeSdk").is_dir())


@unittest.skipUnless(sys.platform == "win32", "needs Windows")
class EnvironmentTests(LauncherCase):
    def facts(self, **variables):
        with mock.patch.dict(os.environ, variables):
            environment = backend.child_environment(self.layout)
            return environment, "\n".join(backend.environment_facts(self.layout, environment))

    def test_a_complete_environment(self):
        backend.create_profile(self.layout)
        environment, facts = self.facts()
        self.assertEqual((environment["TEMP"], environment["TMP"]), (os.environ["TEMP"], os.environ["TMP"]))
        self.assertIn("the launcher's own profile, complete", facts)
        self.assertEqual(facts.count("the one of Windows, usable"), 2)
        self.assertNotIn(str(self.temp), facts)

    def test_a_missing_or_unwritable_temp_folder_is_replaced_by_one_of_the_launcher(self):
        backend.create_profile(self.layout)
        own = str(self.layout.home / "AppData" / "Local" / "Temp")
        environment, facts = self.facts(TEMP=str(self.temp / "gone"))
        self.assertEqual((environment["TEMP"], environment["TMP"]), (own, os.environ["TMP"]))
        self.assertIn("TEMP: the launcher's own, because the one of Windows is missing, usable", facts)
        folder = self.temp / "locked"
        folder.mkdir()
        real = backend.tempfile.TemporaryFile

        def refuse(dir):
            if Path(dir) == folder:
                raise PermissionError(13, "Access is denied", str(dir), 5)
            return real(dir=dir)

        with mock.patch.object(backend.tempfile, "TemporaryFile", refuse):
            environment, facts = self.facts(TMP=str(folder))
        self.assertEqual(environment["TMP"], own)
        self.assertIn("TMP: the launcher's own, because the one of Windows is not writable, PermissionError (WinError 5), usable", facts)

    def test_an_incomplete_profile_is_named(self):
        _environment, facts = self.facts()
        self.assertIn("without AppData/Local/NVIDIA Corporation", facts)

    def test_the_facts_are_in_the_session_log_and_the_bug_report(self):
        self.install()
        self.protect()
        self.assertEqual(backend.play(self.layout, self.log, Path(sys.executable), ["-I", "-c", "pass"]), 0)
        text = shown_report(self.layout, "it_takes_one_001.log")
        for part in ("environment TEMP: ", "the launcher's own profile, complete", "start timeline: ", "never seen: a visible window, the main menu, an event of the mod"):
            self.assertIn(part, text)
        self.assertNotIn(str(self.layout.root), text)


# Windows counts processor time in steps of 15.6 ms: work a test reads back has to be far longer than one.
WORK_SECONDS = 0.25


def compute(seconds):
    began = time.process_time()
    while time.process_time() - began < seconds:
        pass


class ProbeTests(unittest.TestCase):
    def test_a_process_without_windows_is_read_and_goes_on(self):
        code = ("import sys,time; end=time.time()+20; print('x', flush=True)\n"
                "while time.time()<end and sys.stdin.read(1):\n"
                " began=time.process_time()\n"
                f" while time.process_time()-began<{WORK_SECONDS} and time.time()<end: sum(range(100000))\n"
                " print('y', flush=True)")
        with subprocess.Popen([sys.executable, "-I", "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, creationflags=NO_WINDOW) as process:
            process.stdout.readline()
            probe = start_watch.Probe(process.pid)
            waiting = probe.work()
            compute(WORK_SECONDS)
            before = probe.work()
            self.assertLess(before.cpu - waiting.cpu, WORK_SECONDS / 2, "a process waiting for input shows no work")
            process.stdin.write(b"1")
            process.stdin.flush()
            process.stdout.readline()
            after = probe.work()
            self.assertGreater(after.cpu - before.cpu, WORK_SECONDS / 2, "a working process shows its work")
            self.assertGreater(after.memory, 1 << 20)
            self.assertTrue(probe.libraries() & {"kernel32.dll", "libc.so.6", "libc-2.31.so"}, probe.libraries())
            self.assertEqual([window for window in probe.windows() if window.visible], [])
            self.assertIsNone(process.poll())
            process.stdin.close()
            process.wait(20)
            self.assertEqual(probe.windows(), [])
            probe.close()
            self.assertIsNone(probe.work())

    def test_a_process_that_does_not_exist(self):
        probe = start_watch.Probe(0)
        self.assertEqual((probe.work(), probe.libraries(), probe.windows()), (None, set(), []))


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self._dir = isolated_dir("lifecycle")
        self.root = self._dir.__enter__()
        self.addCleanup(self._dir.__exit__, None, None, None)
        self.saves = self.root / "Local" / "ItTakesTwo"
        (self.saves / "Saved" / "SaveGames").mkdir(parents=True)
        (self.saves / "SaveData.Nuts").write_bytes(b"campaign")
        self.alive = self.root / "alive"
        self.number = 0

    def session(self, code, *arguments):
        self.number += 1
        log = self.root / "logs" / f"it_takes_one_{self.number:03d}.log"
        log.parent.mkdir(exist_ok=True)
        log.write_bytes(b"")
        args = argparse.Namespace(log=str(log), save_dir=str(self.saves), exe=sys.executable, abslog=False, arguments=["-I", "-c", code, *arguments])
        began = time.monotonic()
        with mock.patch.object(session, "SessionLog", lambda path: SESSION_LOG(path, echo=None)):
            outcome = session.run(args)
        return outcome, log.read_text(encoding="utf-8"), time.monotonic() - began

    @unittest.skipUnless(sys.platform == "win32", "Proton's prefix tells what was left open, see test_linux_launch.py")
    def test_a_program_that_keeps_an_output_open_holds_nobody_up(self):
        before = processes.descendants(os.getpid(), 0)
        for stream, kept_back in (("stdout", 2), ("stderr", 1), ("stdout", 2)):
            with self.subTest(stream=stream):
                self.alive.write_bytes(b"")
                outcome, text, seconds = self.session(LEAVE.format(kept_back=kept_back, stay=STAY), str(self.alive))
                self.assertEqual(outcome.code, 0)
                self.assertLess(seconds, 10)
                self.assertIn("[stdout] to the end", text)
                self.assertRegex(text, rf"\[session\] {stream} of the game stayed open for 3 s after its end")
                self.assertRegex(text, r"left open by the game, not stopped: \S+ \(PID \d+\)")
                self.assertIn("result: ", text.splitlines()[-1])
                self.alive.unlink()
        end = time.monotonic() + 10
        while (threads := [thread for thread in threading.enumerate() if thread._target is session.pump]) and time.monotonic() < end:
            time.sleep(0.05)
        self.assertEqual(threads, [], "a reader outlived the program it read")
        while (left := set(processes.descendants(os.getpid(), 0)) - set(before)) and time.monotonic() < end:
            time.sleep(0.05)
        self.assertEqual(left, set())

    def test_an_ordinary_end_waits_for_nothing(self):
        for code, expected in (("print('x')", 0), ("raise SystemExit(9)", 9), ("import os; os._exit(-1073741819)", -1073741819)):
            with self.subTest(code):
                outcome, text, seconds = self.session(code)
                whole = 0xFFFFFFFF if sys.platform == "win32" else 0xFF
                self.assertEqual(outcome.code & whole, expected & whole)
                self.assertLess(seconds, 3)
                self.assertNotIn("stayed open", text)
                self.assertNotIn("left open", text)
        self.assertEqual((self.saves / "SaveData.Nuts").read_bytes(), b"campaign")

    @unittest.skipUnless(sys.platform == "win32", "counts the handles of Windows")
    def test_sessions_leave_no_handles_behind(self):
        count, own = ctypes.c_ulong(), ctypes.WinDLL("kernel32").GetCurrentProcess
        own.restype = ctypes.c_void_p

        def handles():
            ctypes.WinDLL("kernel32").GetProcessHandleCount(ctypes.c_void_p(own()), ctypes.byref(count))
            return count.value

        self.session("pass")
        before = handles()
        for _ in range(8):
            self.session("print('x')")
        self.assertLessEqual(handles() - before, 4)

    def test_a_killed_helper_leaves_its_log_and_the_game(self):
        self.alive.write_bytes(b"")
        log = self.root / "logs" / "it_takes_one_001.log"
        log.parent.mkdir()
        log.write_bytes(b"")
        helper = subprocess.Popen([sys.executable, "-I", "-B", str(ROOT / "tools" / "session.py"), "run", "--log", str(log), "--save-dir", str(self.saves), "--exe", sys.executable,
                                   "--", "-I", "-c", STAY, str(self.alive)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
        end = time.monotonic() + 15
        while "process created, PID " not in log.read_text(encoding="utf-8") and time.monotonic() < end:
            time.sleep(0.05)
        text = log.read_text(encoding="utf-8")
        pid = int(text.split("process created, PID ")[1].split(",")[0])
        helper.kill()
        helper.wait(10)
        self.assertIn(pid, processes.executables(), "the game ended with the helper")
        self.assertIn("starting ", text)
        self.alive.unlink()
        while pid in processes.executables() and time.monotonic() < end + 10:
            time.sleep(0.05)
        self.assertNotIn(pid, processes.executables())
        self.assertEqual((self.saves / "SaveData.Nuts").read_bytes(), b"campaign")

    def test_the_helper_ends_by_itself_when_the_window_is_gone(self):
        """Both ends of its pipes are closed while the game runs, as when the launcher is closed or dies."""
        done = self.root / "done"
        driver = (f"import sys; sys.path.insert(0, {str(ROOT / 'tools')!r}); import launcher_backend as b, time, pathlib\n"
                  "def play(layout, log, now=False):\n"
                  "    b.emit('started', pid=1)\n"
                  "    time.sleep(1.0)\n"
                  "    for _ in range(3000): b.emit('game', stage='x' * 200); print('y' * 200)\n"
                  f"    pathlib.Path({str(done)!r}).write_text('all of it')\n"
                  f"b.play = play; b.check_root = lambda layout: None; raise SystemExit(b.main(['play', '--root', {str(self.root)!r}]))")
        for close_input_first in (True, False):
            with self.subTest(close_input_first=close_input_first):
                helper = subprocess.Popen([sys.executable, "-I", "-B", "-c", driver], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
                said = iter(helper.stdout.readline, b"")
                self.assertTrue(any(b"started" in line for line in said), "the helper ended before it started the game")
                for pipe in (helper.stdin, helper.stdout) if close_input_first else (helper.stdout, helper.stdin):
                    pipe.close()
                self.assertEqual(helper.wait(15), 0)
                self.assertEqual(done.read_text(), "all of it")
                done.unlink()

    def test_exit_code_0_proves_nothing(self):
        with isolated_dir("simulated") as root:
            outcome, text = simulated_session(root)
            self.assertEqual((outcome.code, outcome.state), (0, session.UNPROVEN))
            self.assertIn(f"never seen: {'a visible window, ' if sys.platform == 'win32' else ''}the main menu, an event of the mod", text)


SESSION_LOG = session.SessionLog

if __name__ == "__main__":
    unittest.main()
