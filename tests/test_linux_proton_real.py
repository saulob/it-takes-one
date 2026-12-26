"""The launcher's own PLAY with a real GE-Proton in the real Steam Linux Runtime. The program in the game's place is a real program of Windows;
the game, Steam and their folders are never touched. The lengths of time are real ones."""
import os
import unittest
from pathlib import Path
from unittest import mock

from probe_setup import MINUTE, OTHER_PROGRAM, QUICK
from proton_setup import ProtonCase, backend, proton, write


class RuntimeTests(ProtonCase):
    def test_sixty_seconds(self):
        result, text = self.go("Proton real | Runtime stability", MINUTE)
        self.check_proton()
        self.check_whole_session(result, text, MINUTE)
        self.check_places()
        seen = self.main_process()
        self.assertGreaterEqual(seen["last"] - seen["first"], 59, "Linux saw the process for a shorter time")
        self.assertRegex(text, r"the game's process ended, PID \d+, (5[5-9]|6\d)\.\d s after")
        self.check_nothing_left()
        print(f"seen from Linux for {seen['last'] - seen['first']:.1f} s, {Path(seen['loader']).name} of {self.proton.name}, prefix {(self.data / 'version').read_text().strip()}", flush=True)


class CrashTests(ProtonCase):
    def test_an_error_after_twenty_seconds_before_the_mod(self):
        result, text = self.go("Proton real | Error before the mod", {"seconds": 20, "beat": 1, "config": 2, "tear": 15, "end": 3})
        self.check_proton()
        self.check_failure(result, text, 3, False, 20)
        self.assertRegex(result.message, r"closed with an error after (1[89]|2[01]) seconds before the mod answered")
        self.assertRegex(text, r"the game's process ended, PID \d+, (1[89]|2[01])\.\d s after")
        self.assertIn("problem area: the game, it closed with an error", text)
        self.check_nothing_left()
        self.check_next_start(2, True, "")
        self.check_nothing_left()

    def test_an_exception_after_twenty_seconds_after_the_mod(self):
        result, text = self.go("Proton real | Exception after the mod", {"seconds": 20, "beat": 1, "config": 2, "mod": 3, "confirm": 5, "save": 8, "end": "exception"})
        self.check_proton()
        # Linux keeps 8 bits of 0xC0000005, which the log has to say.
        self.check_failure(result, text, 5, True, 20)
        self.assertRegex(result.message, r"closed with an error after (1[89]|2[01]) seconds\. ")
        self.assertIn("an access violation (0xC0000005) also arrives as 5", text)
        self.check_nothing_left()
        self.check_next_start(2, False, "first")


class ProcessTests(ProtonCase):
    def test_a_first_process_that_ends_after_making_the_game(self):
        """The game goes on under another name for twenty seconds; the first one ends with an error of its own."""
        plan = {**MINUTE, "seconds": 20, "config": 1, "mod": 3, "confirm": 5, "check": 7, "save": 8, "update": 10, "role": "bootstrap", "program": OTHER_PROGRAM, "bootstrap": 2, "bootstrap_code": 9}
        result, text = self.go("Proton real | Intermediate process", plan)
        self.check_proton()
        self.check_whole_session(result, text.replace("exit code unknown", "exit code 0 unknown"), plan)
        self.assertRegex(text, r"another process of the game's folder goes on, PID \d+")
        self.assertIn("result: mod load confirmed, session 001, exit code unknown, the game's first process ended with 9 and another one went on", text)
        self.assertEqual(self.told("end", "bootstrap")[0]["code"], 9)
        self.check_nothing_left()

    def test_a_helper_of_the_game_that_outlives_it_hides_no_error(self):
        result, text = self.go("Proton real | Helper process", {**QUICK, "seconds": 4, "child": 1, "helper": 5, "end": 3})
        self.check_failure(result, text, 3, True, 4)
        self.check_nothing_left()

    def test_a_game_that_does_not_appear_in_time_is_ended(self):
        with mock.patch.object(backend.session, "APPEAR_SECONDS", 0.5):
            result, text = self.go("Proton real | No answer", {"seconds": 60, "beat": 1})
        self.check_ended_in_time(result, text)
        self.assertEqual(self.go("Proton real | the start after it", QUICK)[0], 0)

    def test_a_game_without_a_sign_of_life_is_told_as_waiting(self):
        self.go("Proton real | Silent", {"seconds": 24, "beat": 1, "silent": 1})
        text = self.session_text()
        self.assertRegex(text, r"start \+\d+ s: still starting, waiting, nearly no work")
        self.assertEqual(len(self.told("beat")), 1)

    def test_only_the_launchers_own_processes_are_ended(self):
        other = proton.Prefix(self.temp / "another prefix")
        outside = proton.subprocess.Popen(["sleep", "300"], env={**os.environ, "STEAM_COMPAT_DATA_PATH": str(other.data)}, stdin=proton.subprocess.DEVNULL)
        self.addCleanup(lambda: (outside.kill(), outside.wait()))
        self.go("Proton real | Another session", {**QUICK, "seconds": 1})
        self.check_nothing_left()
        self.assertIsNone(outside.poll())


class PathTests(ProtonCase):
    """A Steam folder that is a link to a drive whose names need care, and a launcher folder of the same kind."""

    library_name = "mnt/Cartão d'Água (2) & 日本 100% " + "nome comprido " * 6 + "fim/Steam"
    root_name = "It Takes One d'Ação (ü) 日本 & [x] " + "pasta comprida " * 4 + "fim"

    def add_tools(self):
        super().add_tools()
        linked = self.home / ".local/share/Steam"
        linked.parent.mkdir(parents=True)
        linked.symlink_to(self.library, target_is_directory=True)

    def test_every_argument_and_folder_arrives_whole(self):
        extra = ["-a=b c", "-quote=\"x\" y", "-end=\\", "-shell=$(id);`id` & '", "-ü=ção 日本", "-empty="]
        with mock.patch.object(backend.overlay, "LAUNCH_ARGUMENTS", extra):
            result, text = self.go("Proton real | Paths", QUICK)
        self.check_proton()
        self.check_whole_session(result, text, QUICK)
        self.check_places()
        start = self.told("start")[0]
        self.assertEqual(start["arguments"][1:-1], extra)
        self.assertTrue(start["folders"]["Program"]["windows"].endswith("\\Nuts\\Binaries\\Win64\\ItTakesTwo.exe"))
        self.check_nothing_left()


class IsolationTests(ProtonCase):
    def test_nothing_of_the_launcher_reaches_the_game_and_nothing_of_steam_is_lost(self):
        """The library planted in the AppImage's folder is no library: with it on the search path nothing of Proton would start."""
        image, logs = self.temp / "mount", self.temp / "proton logs"
        for name in ("libz.so.1", "libfreetype.so.6", "libpython3.13.so.1.0", "libc.so.6", "preload.so"):
            write(image / "usr/lib" / name, "not a library")
        logs.mkdir()
        before = sorted(image.rglob("*"))
        kept = {"SteamVirtualGamepadInfo": "/tmp/pads", "SDL_GAMECONTROLLER_IGNORE_DEVICES": "0x1", "GAMESCOPE_WAYLAND_DISPLAY": "gamescope-0", "PROTON_LOG": "1", "PROTON_LOG_DIR": str(logs)}
        planted = {"PYTHONHOME": f"{image}/usr", "PYTHONPATH": f"{image}/app", "APPDIR": str(image), "APPIMAGE": "/x/It.AppImage", "ARGV0": "It", "OWD": "/x", "WINEPREFIX": str(self.temp / "other/pfx"),
                   "LD_LIBRARY_PATH": f"{image}/usr/lib", "LD_PRELOAD": f"{image}/usr/lib/preload.so", "PATH": f"{image}/usr/bin:{os.environ['PATH']}", "STEAM_COMPAT_DATA_PATH": str(self.temp / "other")}
        result, text = self.go("Proton real | AppImage environment", QUICK, {**planted, **kept})
        self.check_proton()
        self.check_whole_session(result, text, QUICK)
        self.check_environment(image, kept)
        start = self.told("start")[0]
        own = {"STEAM_COMPAT_DATA_PATH": self.data, "STEAM_COMPAT_CLIENT_INSTALL_PATH": self.library, "STEAM_COMPAT_INSTALL_PATH": self.game, "STEAM_COMPAT_LIBRARY_PATHS": self.library / "steamapps",
               "STEAM_COMPAT_APP_ID": "1426210", "SteamAppId": "1426210", "SteamGameId": "1426210"}
        self.assertEqual({name: start["variables"].get(name) for name in own}, {name: str(value) for name, value in own.items()})
        self.assertIn("ItTakesTwo.exe", (logs / "steam-1426210.log").read_text(encoding="utf-8", errors="replace"), "PROTON_LOG was lost")
        self.assertFalse((self.temp / "other").exists(), "the foreign prefix was used")
        self.assertEqual(sorted(image.rglob("*")), before, "something was written into the mounted AppImage")

    def test_saves_stay_in_the_launchers_folder_through_an_end_a_crash_and_a_new_start(self):
        def outside():
            """Everything around the launcher's folder, the tools apart, which unpack themselves."""
            skipped = (self.root, self.home / ".cache", self.runtime.parent, self.proton.parent, self.temp / "screen", self.record_file)
            return sorted(str(path.relative_to(self.temp)) for path in self.temp.rglob("*") if not any(path == one or path.is_relative_to(one) for one in skipped))
        before = outside()
        result, text = self.go("Proton real | Saves", QUICK)
        self.check_whole_session(result, text, QUICK)
        self.check_places()
        self.go("Proton real | Crash with saves", {**QUICK, "tear": 2.3, "end": "exception"})
        self.check_sentinels()
        self.check_next_start(3, True, "second")
        self.assertEqual([path for path in outside() if path not in before], [], "something was written outside the launcher's folder")
        backups = [path for path in (self.layout.logs / "save_backups").rglob("SaveData.Nuts")]
        self.assertEqual([path.name for path in (self.home / ".cache").iterdir()], ["protonfixes"], "only the cache of GE-Proton itself belongs there")
        self.assertTrue(any(path.read_bytes() == b"campaign of the probe" for path in backups), "the campaign has no backup")

    def test_what_a_program_may_not_do_is_an_error_and_no_crash(self):
        result, _text = self.go("Proton real | Refused writes", {**QUICK, "deny": 0.5})
        self.assertEqual(result, 0)
        denied, = self.told("deny")
        self.assertEqual((denied["missing_folder"], denied["existing_file"]), (3, 80), "ERROR_PATH_NOT_FOUND and ERROR_FILE_EXISTS")


if __name__ == "__main__":
    unittest.main()
