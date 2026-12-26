"""PLAY on Linux with the launcher's real code from the backend to the processes: the stand-in for Proton makes a prefix and a process that has
the name Wine would give the game. No real game, Steam or Proton is started."""
import os
import re
import signal
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import linux_setup
from launcher_setup import originals
from linux_setup import EVENT, LinuxCase, backend, install_profile, linux_processes, proton, steam_library, wait_until, write

SECRET = "PYTHONHOME PYTHONPATH APPDIR APPIMAGE ARGV0 OWD WINEPREFIX WINEDLLPATH LD_LIBRARY_PATH USERPROFILE LOCALAPPDATA".split()


class PlayCase(LinuxCase):
    def setUp(self):
        super().setUp()
        with mock.patch.object(backend, "optimize_start"):
            self.install()
        self.steam.open()
        self.protect()

    def before_mod(self, kind="start"):
        return self.refused_play(kind)


class StartTests(PlayCase):
    def test_a_session_with_the_mod(self):
        self.plan_game(EVENT + "import time; time.sleep(0.6)")
        self.assertEqual(self.play(), 0)
        text = self.session_text()
        for part in ("method: Proton 9.0 (proton-9.0), the newest one installed, Steam names none", "container: SteamLinuxRuntime_sniper", "Steam: installed in the system, open",
                     "prefix: the launcher's own", "the game's process appeared", "mod load evidence", "game exited with code 0",
                     "problem area: none, the game ran with the mod and was closed", "result: mod load confirmed", "backed up 2 save file(s)", "environment system: ", "the main menu is open"):
            self.assertIn(part, text)
        self.assertEqual(self.sent("started")[0]["log"].name, "it_takes_one_001.log")

    def test_the_game_gets_every_argument_and_its_own_folders(self):
        self.play_quietly()
        call, = self.calls()
        self.assertEqual(call["program"], str(self.game / install_profile.EXE))
        self.assertEqual(call["verb"], "waitforexitandrun")
        self.assertEqual(call["cwd"], str((self.game / install_profile.EXE).parent))
        self.assertEqual(call["arguments"], ["-ABSLOG=C:\\users\\steamuser\\AppData\\Local\\ItTakesOneLogs\\.ito_staging\\it_takes_one_001\\engine.log", "-as-ignore-precompiled-data",
                                             "-UserDir=C:\\users\\steamuser\\AppData\\Local\\ItTakesTwo"])
        container = Path(f"{self.plan}.container").read_text(encoding="utf-8").splitlines()
        self.assertIn("--verb=waitforexitandrun", container)

    def play_quietly(self):
        try:
            return self.play()
        except backend.LauncherError as error:
            return error

    def test_arguments_with_spaces_and_signs_arrive_whole(self):
        with mock.patch.object(backend.overlay, "LAUNCH_ARGUMENTS", ["-a=b c", "-quote=\"x\"", "-shell=$(id);`id` & '", "-ü=ção", ""]):
            self.play_quietly()
        self.assertEqual(self.calls()[0]["arguments"][1:-1], ["-a=b c", "-quote=\"x\"", "-shell=$(id);`id` & '", "-ü=ção", ""])

    def test_nothing_of_the_launcher_reaches_the_game(self):
        image = self.temp / "mount"
        contaminated = {"PYTHONHOME": f"{image}/usr", "PYTHONPATH": f"{image}/app", "APPDIR": str(image), "APPIMAGE": "/x/It.AppImage", "ARGV0": "It", "OWD": "/x", "WINEPREFIX": "/original/pfx",
                        "WINEDLLPATH": "/x", "LD_LIBRARY_PATH": f"{image}/usr/lib/compat:{image}/usr/lib", "LD_PRELOAD": f"{image}/x.so:/steam/gameoverlayrenderer.so", "USERPROFILE": "C:\\x",
                        "LOCALAPPDATA": "C:\\y", "STEAM_COMPAT_DATA_PATH": "/original", "SteamVirtualGamepadInfo": "/tmp/pads", "GAMESCOPE_WAYLAND_DISPLAY": "gamescope-0",
                        "SDL_GAMECONTROLLER_IGNORE_DEVICES": "0x1", "PROTON_LOG": "1", "SteamGameId": "999"}
        with mock.patch.dict(os.environ, contaminated):
            self.play_quietly()
        seen = self.calls()[0]["environment"]
        self.assertEqual([name for name in SECRET if name in seen], [])
        self.assertEqual(seen["LD_PRELOAD"], "/steam/gameoverlayrenderer.so")
        for name in ("SteamVirtualGamepadInfo", "GAMESCOPE_WAYLAND_DISPLAY", "SDL_GAMECONTROLLER_IGNORE_DEVICES", "PROTON_LOG"):
            self.assertEqual(seen[name], contaminated[name])
        self.assertEqual((seen["SteamAppId"], seen["SteamGameId"]), ("1426210", "1426210"))
        self.assertEqual(seen["STEAM_COMPAT_DATA_PATH"], str(self.data))
        self.assertEqual(seen["STEAM_COMPAT_CLIENT_INSTALL_PATH"], str(self.library))
        self.assertEqual(seen["STEAM_COMPAT_INSTALL_PATH"], str(self.game))

    def test_the_prefix_of_steam_is_only_read_and_the_own_one_is_kept(self):
        before = originals(self.library / "steamapps" / "compatdata")
        self.play_quietly()
        first = (self.data / "pfx/user.reg").stat().st_ino
        write(self.data / "pfx/drive_c/kept.txt", "x")
        self.play_quietly()
        self.assertEqual((self.data / "pfx/user.reg").stat().st_ino, first)
        self.assertTrue((self.data / "pfx/drive_c/kept.txt").is_file())
        self.assertEqual(originals(self.library / "steamapps" / "compatdata"), before)
        self.assertEqual(len(self.calls(prefix=True)) - len(self.calls()), 1, "the prefix is made once")

    def test_a_card_without_links_keeps_the_prefix_in_the_players_data_folder(self):
        real = os.symlink

        def refuse(source, target, *args, **kwargs):
            if str(target).startswith(str(self.root)):
                raise PermissionError(1, "Operation not permitted")
            return real(source, target, *args, **kwargs)
        with mock.patch.object(os, "symlink", refuse):
            folder = proton.prefix_folder(self.root)
        self.assertTrue(folder.is_relative_to(self.home / ".local/share/ItTakesOne"), folder)
        self.assertEqual(proton.prefix_folder(self.root), self.data)


class FollowTests(PlayCase):
    def test_the_game_is_followed_after_the_program_that_started_it_ended(self):
        self.plan_game("import time; time.sleep(1.2); " + EVENT + "time.sleep(0.8)", detached=True)
        self.assertEqual(self.play(), 0)
        self.assertGreater(float(re.search(r"game exited with code 0 at \S+ after (\d+\.\d) s", self.session_text())[1]), 1.9)
        self.assertIn("result: mod load confirmed", self.session_text())

    def test_a_starter_that_stays_behind_does_not_hold_the_session(self):
        self.plan_game(EVENT + "import time; time.sleep(0.3)", linger=30)
        began = time.monotonic()
        self.assertEqual(self.play(), 0)
        self.assertLess(time.monotonic() - began, 12)
        text = self.session_text()
        self.assertIn("the program that started it did not; it is no longer waited for", text)
        self.assertIn("left open by the game, not stopped", text)
        # What stayed belongs to the launcher's prefix and would hold up the next start.
        self.plan_game(EVENT + "import time; time.sleep(0.3)")
        self.assertEqual(self.play(), 0)
        self.assertIn("an earlier start left in the launcher's prefix were ended", self.log_text())

    def goes_on(self, seconds, before=""):
        """The game's first process starts another program of its folder and ends with 9."""
        other = "Z:" + str((self.game / install_profile.EXE).with_name("Other.exe")).replace("/", "\\")
        self.plan_game(f"import subprocess, time; {before}subprocess.Popen([{other!r}, '-S', '-c', 'import time; time.sleep({seconds})'], executable=os.readlink('/proc/self/exe'), start_new_session=True); time.sleep(0.8); sys.exit(9)")

    def test_a_first_process_that_hands_over_to_the_game(self):
        """Proton tells the code of the first one only, which says nothing about the game."""
        self.goes_on(3, EVENT)
        self.assertEqual(self.play(), 0)
        text = self.session_text()
        self.assertRegex(text, r"the game's process ended, PID \d+, [01]\.\d s after")
        self.assertRegex(text, r"another process of the game's folder goes on, PID \d+")
        self.assertRegex(text, r"container: .+ \(3\.0\.20260101\.1\)")
        self.assertIn("exit code unknown, the game's first process ended with 9 and another one went on", text)
        self.assertGreater(float(re.search(r"game exited with code .+ after (\d+\.\d) s", text)[1]), 2.8)

    def test_a_helper_that_ends_right_after_the_game_hides_no_error(self):
        self.goes_on(1.1, EVENT)
        with self.assertRaises(backend.LauncherError):
            self.play()
        self.assertIn("exit code 9", self.session_text())
        self.assertIn("Proton passes on the lowest 8 bits of an exit code only", self.session_text())

    def test_proton_that_ends_before_the_game(self):
        self.plan_game(proton_only=3)
        error = self.before_mod()
        self.assertIn("Proton ended before the game started", error.message)
        self.assertIn("problem area: the compatibility tool, it ended before the game's process appeared", self.session_text())
        self.assertIn("result: the game's process never appeared", self.session_text())

    def test_proton_that_never_makes_the_game(self):
        self.plan_game(proton_only=3, proton_seconds=60)
        with mock.patch.object(backend.session, "APPEAR_SECONDS", 1.0):
            error = self.before_mod()
        self.assertIn("did not start in time", error.message)
        self.assertEqual(linux_processes.in_prefix(self.data), [], "what was started is ended")

    def test_an_early_end_before_the_title_screen(self):
        self.plan_game("import time; time.sleep(1); sys.exit(3)")
        error = self.before_mod()
        self.assertRegex(error.message, r"The game closed with an error after \d+ seconds before the mod answered")
        text = self.session_text()
        self.assertRegex(text, r"last step seen: the game's process appeared, PID \d+ \(\+\d")
        self.assertIn("exit code 3", text)

    def test_an_early_end_without_an_error(self):
        self.plan_game("import time; time.sleep(0.5)")
        self.assertRegex(self.before_mod().message, r"The game closed after \d+ seconds, before the mod answered")

    def test_a_crash_report_is_a_crash_whatever_the_exit_code(self):
        report = ("import pathlib; folder = pathlib.Path(BASE, 'ItTakesTwo/Saved/Crashes/UE4CC-Windows-1_0000'); folder.mkdir(parents=True); "
                  "(folder / 'CrashContext.runtime-xml').write_text('<FGenericCrashContext><RuntimeProperties><CrashType>Crash</CrashType><ErrorMessage>Access violation</ErrorMessage>"
                  "</RuntimeProperties></FGenericCrashContext>'); import time; time.sleep(0.4); sys.exit(0)")
        self.plan_game(report)
        self.before_mod()
        text = self.session_text()
        self.assertIn("result: crash", text)
        self.assertIn("Access violation", text)
        self.assertIn("problem area: the game, it crashed", text)

    def test_another_game_and_another_prefix_are_not_touched(self):
        other = subprocess.Popen(["Z:\\games\\ItTakesTwo.exe", "-S", "-c", "import time; time.sleep(60)"], executable=sys.executable,
                                 env={**os.environ, "PYTHONHOME": sys.base_prefix, "STEAM_COMPAT_DATA_PATH": str(self.library / "steamapps/compatdata/1426210")})
        self.addCleanup(lambda: (other.kill(), other.wait()))
        self.plan_game(proton_only=3, proton_seconds=60)
        with mock.patch.object(backend.session, "APPEAR_SECONDS", 1.0):
            self.before_mod()
        self.assertIsNone(other.poll())
        self.assertIsNone(self.steam.process.poll())
        self.assertEqual(linux_processes.programs(self.game / install_profile.EXE, self.data), [])

    def test_the_game_steam_started_is_seen(self):
        prefix = self.library / "steamapps/compatdata/1426210/pfx"
        (prefix / "dosdevices").mkdir()
        (prefix / "dosdevices/z:").symlink_to("/")
        name = "Z:" + str(self.game / install_profile.EXE).replace("/", "\\")
        other = subprocess.Popen([name, "-S", "-c", "import time; time.sleep(60)"], executable=sys.executable,
                                 env={**os.environ, "PYTHONHOME": sys.base_prefix, "STEAM_COMPAT_DATA_PATH": str(prefix.parent)})
        self.before = None
        self.addCleanup(lambda: (other.kill(), other.wait()))
        self.assertTrue(wait_until(lambda: backend.processes.running_under(self.game) == [other.pid]))
        self.before_mod("running")
        self.assertEqual(self.calls(), [])


class RefusalTests(PlayCase):
    def test_steam_that_is_closed(self):
        self.steam.close()
        self.assertIn("Steam is not running", self.before_mod("steam_closed").message)
        self.assertEqual(self.calls(prefix=True), [], "nothing is started")

    def test_a_copy_outside_steam_does_not_need_it_open(self):
        self.steam.close()
        self.before = None
        (self.library / "steamapps/appmanifest_1426210.acf").unlink()
        self.plan_game(EVENT + "import time; time.sleep(0.3)")
        with mock.patch.object(backend, "ready_game", return_value=self.game):
            self.assertEqual(self.play(), 0)

    def test_proton_or_its_container_that_is_not_there(self):
        self.before = None
        self.steam.choose(game="proton_8")
        self.assertIn("proton_8, chosen in Steam for this game, is not installed", self.before_mod("proton").message)
        self.steam.choose()
        (self.library / "steamapps/appmanifest_1628350.acf").unlink()
        self.assertIn("Steam Linux Runtime 3.0", self.before_mod("proton").message)

    def test_a_prefix_that_cannot_be_made(self):
        self.plan_game(no_prefix=True, says="pressure-vessel: the reason")
        error = self.before_mod("proton")
        self.assertIn("could not prepare the game's Windows folder", error.message)
        self.assertIn("Proton: pressure-vessel: the reason", error.details)
        self.assertEqual(self.calls(), [])

    def test_a_proton_that_cannot_be_run(self):
        self.before = None
        (self.runtime / "_v2-entry-point").chmod(0o644)
        self.assertIn("could not be started", self.before_mod("proton").message)

    def test_a_drive_that_is_not_connected(self):
        self.before = None
        (self.library / "steamapps/common").rename(self.library / "steamapps/away")
        self.assertIn("Connect its drive", self.before_mod("missing_game").message)

    def test_an_incomplete_installation_of_the_game(self):
        self.before = None
        (self.game / install_profile.EXE).unlink()
        self.assertEqual(self.before_mod("missing_game").message, "Game executable not found.")


class SaveTests(PlayCase):
    """The original campaign is compared byte for byte after every test (LauncherCase.protect)."""

    WRITE = "import pathlib; p = pathlib.Path(BASE, 'ItTakesTwo/SaveData.Nuts'); p.write_bytes(b'mod campaign'); " + EVENT + "import time; time.sleep(0.3)"

    def test_what_the_game_writes_stays_in_the_launchers_folder(self):
        self.assertEqual((self.layout.saves / "SaveData.Nuts").read_bytes(), b"original campaign", "the first installation starts from a copy")
        self.plan_game(self.WRITE)
        self.assertEqual(self.play(), 0)
        self.assertEqual((self.layout.saves / "SaveData.Nuts").read_bytes(), b"mod campaign")
        self.assertEqual((self.original / "SaveData.Nuts").read_bytes(), b"original campaign")
        self.assertNotIn("original saves changed", self.log_text())

    def test_a_link_that_was_changed_is_put_right_before_the_start(self):
        self.plan_game(self.WRITE)
        self.play()
        link = self.data / "pfx" / proton.LOCAL / "ItTakesTwo"
        link.unlink()
        link.symlink_to(self.original, target_is_directory=True)
        self.assertEqual(self.play(), 0)
        self.assertEqual(os.path.realpath(link), str(self.layout.saves))

    def test_a_folder_with_saves_in_place_of_the_link_stops_the_start(self):
        self.plan_game(self.WRITE)
        self.play()
        link = self.data / "pfx" / proton.LOCAL / "ItTakesTwo"
        link.unlink()
        write(link / "SaveData.Nuts", "somebody's")
        self.assertIn("would not be kept in the launcher's folder", self.before_mod("saves").message)
        self.assertEqual((link / "SaveData.Nuts").read_text(), "somebody's")

    def test_a_prefix_with_another_local_folder_stops_the_start(self):
        self.plan_game(self.WRITE)
        self.play()
        started = len(self.calls())
        registry = self.data / "pfx/user.reg"
        good = registry.read_text(encoding="utf-8")
        for value in ("Z:\\\\home\\\\player\\\\saves", "D:\\\\x", "%APPDATA%"):
            registry.write_text(good.replace("\"Local AppData\"=str(2):\"%USERPROFILE%\\\\AppData\\\\Local\"", f"\"Local AppData\"=str(2):\"{value}\""), encoding="utf-8")
            self.assertNotEqual(registry.read_text(encoding="utf-8"), good)
            self.assertIn("would not keep the mod's saves apart", self.before_mod("saves").message)
        self.assertEqual(len(self.calls()), started)

    def test_a_change_of_the_original_saves_is_said(self):
        self.before = None
        self.plan_game(f"import pathlib; pathlib.Path({str(self.original)!r}, 'SaveData.Nuts').write_bytes(b'cloud'); " + EVENT + "import time; time.sleep(0.3)")
        self.play()
        self.assertIn("1 file(s) of the original saves changed", self.log_text())

    def test_the_saves_survive_another_launcher_a_reinstallation_and_a_moved_folder(self):
        self.plan_game(self.WRITE)
        self.play()
        with mock.patch.object(backend, "optimize_start"):
            self.install(explicit=True)
        self.assertEqual((self.layout.saves / "SaveData.Nuts").read_bytes(), b"mod campaign")
        moved = self.temp / "Outro lugar ü"
        self.root.rename(moved)
        self.root, self.layout = moved, backend.Layout(moved)
        self.data = moved / "user/proton"
        self.log = backend.Log(backend.reserve_log(self.layout.logs, "launcher"))
        self.assertEqual(self.play(), 0)
        self.assertEqual(os.path.realpath(self.data / "pfx" / proton.LOCAL / "ItTakesTwo"), str(self.layout.saves))
        self.assertEqual((self.layout.saves / "SaveData.Nuts").read_bytes(), b"mod campaign")


class PathTests(PlayCase):
    def test_paths_follow_the_drives_of_the_prefix(self):
        launch = proton.prepare(self.root, self.game, {"ItTakesTwo": self.layout.saves}, lambda _line: None)
        (self.data / "pfx/dosdevices/s:").symlink_to(self.library)
        self.assertEqual(launch.path(self.layout.saves / "Saved"), "C:\\users\\steamuser\\AppData\\Local\\ItTakesTwo\\Saved")
        self.assertEqual(launch.path(self.game / "Nuts/Ação x"), "S:\\steamapps\\common\\ItTakesTwo\\Nuts\\Ação x")
        self.assertEqual(launch.path(self.data / "pfx/drive_c/windows"), "C:\\windows")
        (self.data / "pfx/dosdevices/z:").unlink()
        with self.assertRaises(proton.Unavailable):
            launch.path(Path("/etc/hosts"))
        self.assertEqual(linux_processes.to_linux("S:\\steamapps\\common", linux_processes.drives(self.data / "pfx")), str(self.library / "steamapps/common"))


class SessionTests(PlayCase):
    def test_two_starts_at_once_and_an_interrupted_launcher(self):
        self.plan_game(EVENT + "import time; time.sleep(1.5)")
        ended = []
        first = threading.Thread(target=lambda: ended.append(self.play()))
        first.start()
        self.assertTrue(wait_until(lambda: linux_processes.programs(self.game / install_profile.EXE, self.data)))
        self.assertTrue(backend.is_busy(self.layout))
        with self.assertRaises(backend.LauncherError) as caught:
            backend.play(backend.Layout(self.root), self.log, now=True)
        self.assertEqual(caught.exception.kind, "busy")
        first.join()
        self.assertEqual(ended, [0])
        self.assertFalse(backend.is_busy(self.layout))

    def test_the_game_goes_on_when_the_helper_is_gone(self):
        self.plan_game("import time; time.sleep(6)")
        # The stand-in game is not one the shipped manifest describes, so the look at its files is left out in the helper.
        code = (f"import sys; sys.path.insert(0, {str(Path(backend.__file__).parent)!r}); from pathlib import Path; import launcher_backend as backend; "
                f"backend.ready_game = lambda *_args: Path({str(self.game)!r}); sys.exit(backend.main(['play', '--now', '--root', {str(self.root)!r}]))")
        helper = subprocess.Popen([sys.executable, "-B", "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.assertTrue(wait_until(lambda: linux_processes.programs(self.game / install_profile.EXE, self.data)) or helper.kill() or self.fail(helper.communicate()[0]))
        game, = linux_processes.programs(self.game / install_profile.EXE, self.data)
        helper.send_signal(signal.SIGKILL)
        helper.communicate()
        self.assertTrue(linux_processes.alive(game))
        linux_processes.end(lambda: linux_processes.in_prefix(self.data))


class CheckTests(PlayCase):
    def test_what_the_terminal_shows(self):
        self.steam.choose(game="proton_9")
        self.before = None
        backend.check(self.layout, self.log)
        text = "\n".join(values["text"] for values in self.sent("fact"))
        for part in ("Proton: Proton 9.0 (proton-9.0), chosen in Steam for this game", "container: SteamLinuxRuntime_sniper", "Steam client: open", "device: ", "launcher: version"):
            self.assertIn(part, text)
        self.assertNotIn("/player/", text)
        self.assertEqual(self.calls(prefix=True), [])


del LinuxCase, linux_setup, steam_library

if __name__ == "__main__":
    unittest.main()
