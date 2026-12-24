"""Play and the backend's command line. The game is replaced by a console program without a window; the real one is never started."""
import ast
import io
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import ROOT, install_profile
from launcher_setup import LauncherCase, backend
from report_setup import shown_report

import start_diagnosis

BACKEND = ROOT / "tools" / "launcher_backend.py"
PING = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "PING.EXE"
RECORD = ("import json,os,sys; json.dump({k: os.environ.get(k) for k in ('USERPROFILE','LOCALAPPDATA','APPDATA','SteamAppId','SteamGameId')}, "
          "open(sys.argv[1], 'w'))")


@unittest.skipUnless(sys.platform == "win32", "needs Windows")
class PlayTests(LauncherCase):
    def play(self, code="", *arguments):
        """A copy of nothing: Python stands in for the game and records what it was given."""
        return backend.play(self.layout, self.log, Path(sys.executable), ["-I", "-c", code, *arguments])

    def refused_play(self, kind, **kwargs):
        with self.assertRaises(backend.LauncherError) as caught:
            backend.play(self.layout, self.log, **kwargs)
        self.assertEqual(caught.exception.kind, kind)
        return caught.exception

    def test_a_session_runs_isolated_and_is_logged(self):
        self.install()
        self.protect()
        record = self.temp / "record.json"
        self.assertEqual(self.play(RECORD, str(record)), 0)
        seen = json.loads(record.read_text())
        self.assertEqual(seen["USERPROFILE"], str(self.root / "user"))
        self.assertEqual(seen["LOCALAPPDATA"], str(self.root / "user" / "AppData" / "Local"))
        self.assertEqual((seen["SteamAppId"], seen["SteamGameId"]), ("1426210", "1426210"))
        self.assertEqual(self.sent("started")[0]["log"].name, "it_takes_one_001.log")
        text = (self.layout.logs / "it_takes_one_001.log").read_text(encoding="utf-8")
        for part in ("[session] It Takes One", "backed up 2 save file(s)", "game exited with code 0", "working folder ", "process created, PID ", "version: Steam build 26237470, profile test-profile",
                     f"launcher log {self.log.path.name}", "evidence: ", "result: "):
            self.assertIn(part, text)
        self.assertEqual((self.layout.logs / "save_backups/it_takes_one_001/SaveData.Nuts").read_bytes(), b"original campaign")
        self.play("pass")
        self.assertTrue((self.layout.logs / "it_takes_one_002.log").is_file())

    def test_the_raw_events_of_old_sessions_do_not_pile_up(self):
        self.install()
        archive = self.layout.logs / "ito_events"
        for number in range(101, 108):
            (archive / f"it_takes_one_{number}").mkdir(parents=True)
            (archive / f"it_takes_one_{number}" / "itp_00001_01_01_Menu_x.sav").write_bytes(b"")
        self.play("pass")
        self.assertEqual(sorted(path.name for path in archive.iterdir()), [f"it_takes_one_{number}" for number in range(103, 108)])
        with mock.patch.object(backend.session, "prune_events", side_effect=PermissionError(13, "in use")):
            self.assertEqual(self.play("pass"), 0)
        self.assertIn("old event files stay", self.log.path.read_text(encoding="utf-8"))

    def test_the_original_executable_runs_in_place_with_the_mod_from_the_launchers_folder(self):
        self.install()
        self.protect()
        with mock.patch.object(backend.session, "run", side_effect=lambda args: (args.on_start(7), backend.session.Outcome(0, backend.session.MOD_CONFIRMED))[1]) as run:
            backend.play(self.layout, self.log)
        args = run.call_args.args[0]
        self.assertEqual(args.exe, str(self.game / install_profile.EXE))
        self.assertEqual((args.save_dir, args.abslog, args.follow, args.pak), (str(self.layout.saves), True, True, self.layout.overlay.pak))
        self.assertEqual(args.arguments, ["-as-ignore-precompiled-data", f"-UserDir={self.layout.saves}"])
        self.assertTrue(self.layout.overlay.pak.is_relative_to(self.layout.saves / "Saved" / "Paks"))

    def test_a_real_process_from_the_original_folder(self):
        shutil.copyfile(PING, self.game / install_profile.EXE)
        self.install()
        self.protect()
        real, seen = subprocess.Popen, []
        with mock.patch.object(backend.session.subprocess, "Popen", side_effect=lambda command, **kwargs: (seen.append((command, kwargs.get("cwd"))), real(command, **kwargs))[1]):
            self.assertEqual(backend.play(self.layout, self.log), 1)
        self.assertIn("error: the game ended with exit code 1", self.log_text())
        command, cwd = next(entry for entry in seen if entry[0][0].endswith("ItTakesTwo.exe"))
        self.assertEqual(cwd, str((self.game / install_profile.EXE).parent))
        self.assertTrue(command[1].startswith("-ABSLOG=" + str(self.layout.logs)))
        self.assertEqual(command[2:], ["-as-ignore-precompiled-data", f"-UserDir={self.layout.saves}"])
        self.assertEqual([entry for entry in seen if entry[0][0] != command[0] and Path(entry[0][0]).name.lower() not in ("python.exe", "python3.exe")], [], "nothing else is started")
        self.assertNotIn("steam_appid.txt", [path.name for path in (self.game / install_profile.EXE).parent.iterdir()])

    def test_little_of_the_game_is_read_before_it_starts(self):
        for number in range(300):
            (self.game / f"Nuts/Script/Vino/Extra{number}.as").write_bytes(b"class AExtra\r\n{\r\n}\r\n")
        self.install()
        opened, real = [], open

        def watch(path, *args, **kwargs):
            opened.append(str(path).replace("\\", "/"))
            return real(path, *args, **kwargs)
        with mock.patch("builtins.open", watch), mock.patch.object(backend.session, "run", return_value=backend.session.Outcome(0, backend.session.UNPROVEN)):
            backend.play(self.layout, self.log)
        found = {path for path in opened if path.startswith(str(self.game).replace("\\", "/"))}
        self.assertLess(len(found), 5, found)
        self.assertEqual([path for path in opened if path.endswith((".as", ".pak"))], [])

    def test_the_answers_of_a_session(self):
        """What the window is told and what the logs keep, for each way a session can end."""
        config = "import os, pathlib; f = pathlib.Path(os.environ['LOCALAPPDATA'], 'ItTakesTwo/Saved/Config/x.ini'); f.parent.mkdir(parents=True, exist_ok=True); f.write_text('x'); "
        self.install()
        states = backend.session
        for number, (code, failed, state) in enumerate((("pass", False, states.UNPROVEN), (config, False, states.ENGINE_CONFIRMED), ("raise SystemExit(5)", True, states.START_FAILED),
                                                        (config + "raise SystemExit(5)", True, states.CLOSED_WITH_ERROR), ("import os; os._exit(-1073741819)", True, states.CRASHED)), 1):
            with self.subTest(state):
                for path in (self.layout.saves / "Saved/Config").glob("*.ini"):
                    os.utime(path, (1, 1))
                before = self.log_text().count("error: the game ended")
                self.assertEqual(self.play(code) != 0, failed)
                self.assertEqual(self.log_text().count("error: the game ended") - before, int(failed), "the window stays as it was; the log has it")
                text = (self.layout.logs / f"it_takes_one_{number:03d}.log").read_text(encoding="utf-8")
                self.assertIn(f"result: {state}, session {number:03d}", text)
                self.assertIn(f"it_takes_one_{number:03d}.log: {state}", self.log_text())

    def test_the_error_of_windows_is_kept_when_there_is_no_process(self):
        self.install()
        self.protect()
        for error, kind, message in ((PermissionError(13, "Access is denied", "x", 5), "start", "Windows denied access to the game."),
                                     (OSError(22, "The requested operation requires elevation", "x", 740), "admin", "Windows requires administrator permission")):
            with self.subTest(error.winerror), mock.patch.object(backend.session.subprocess, "Popen", side_effect=error), mock.patch.object(backend, "saves_are_isolated", return_value=True):
                failure = self.refused_play(kind)
            self.assertTrue(failure.message.startswith(message), failure.message)
            self.assertIn(f"WinError {error.winerror}", failure.details[0])
        text = (self.layout.logs / "it_takes_one_002.log").read_text(encoding="utf-8")
        for part in ("the game process could not be created", "WinError 740", backend.session.NOT_CREATED, "ItTakesTwo.exe", "working folder"):
            self.assertIn(part, text)
        self.assertEqual(self.sent("started"), [])

    def test_a_program_windows_cannot_run(self):
        self.install()
        self.assertIn("WinError", self.refused_play("start").details[0])

    def test_playing_never_changes_the_installation(self):
        self.install()
        (self.setup.mod / "Script/ItTakesOne/ItoNew.as").write_text("// new\n")
        before = self.layout.overlay.pak.read_bytes(), self.layout.overlay.state.read_bytes()
        with mock.patch.object(backend, "build", side_effect=AssertionError("installed again")):
            self.assertEqual(self.play("pass"), 0)
        self.assertEqual((self.layout.overlay.pak.read_bytes(), self.layout.overlay.state.read_bytes()), before)

    def test_a_game_that_cannot_start(self):
        self.install()
        self.refused_play("missing_game", executable=self.temp / "missing.exe")
        self.assertEqual(self.sent("started"), [])

    def test_not_installed_damaged_or_already_running(self):
        self.refused_play("not_installed")
        self.install()
        with mock.patch.object(backend.processes, "running_under", return_value=[99]):
            self.refused_play("running")
        with backend.Lock(self.layout):
            self.refused_play("busy")
        self.layout.overlay.pak.write_bytes(b"damaged")
        self.refused_play("damaged")
        self.layout.overlay.pak.unlink()
        self.refused_play("damaged")
        self.assertFalse((self.layout.logs / "it_takes_one_001.log").exists())

    def test_the_original_already_running_blocks_play_and_is_never_stopped(self):
        exe = self.game / install_profile.EXE
        shutil.copyfile(PING, exe)
        self.install()
        process = subprocess.Popen([str(exe), "-n", "30", "127.0.0.1"], stdout=subprocess.DEVNULL, creationflags=0x08000000)
        try:
            self.assertIn(str(process.pid), self.refused_play("running").details[0])
            self.events.clear()
            backend.status(self.layout, self.log)
            self.assertEqual(self.sent("source")[0]["running"], 1)
            self.assertIsNone(process.poll())
        finally:
            process.kill()
            process.wait(10)
        for _attempt in range(50):
            if not backend.processes.running_under(self.game):
                break
            time.sleep(0.1)

    def test_play_is_refused_when_windows_would_not_separate_the_saves(self):
        self.install()
        self.assertTrue(backend.saves_are_isolated(self.layout))
        with mock.patch.object(backend, "PROBE", "print(ascii('C:\\\\\\\\Users\\\\\\\\x'))"):
            self.refused_play("saves")
        self.assertFalse((self.layout.logs / "it_takes_one_001.log").exists())

    def test_a_backup_never_replaces_another(self):
        self.install()
        lines = []
        for _run in range(2):
            backend.backup_saves(self.layout, Path("it_takes_one_001.log"), lines.append)
        self.assertEqual(sorted(path.name for path in (self.layout.logs / "save_backups").iterdir()), ["it_takes_one_001", "it_takes_one_001_2"])


def elevation_required():
    return OSError(22, "The requested operation requires elevation", "x", 740)


@unittest.skipUnless(sys.platform == "win32", "needs Windows")
class StartFailureTests(LauncherCase):
    """Windows refuses to create the process. The refusal and the settings are simulated; nothing is started or elevated."""

    def setUp(self):
        super().setUp()
        self.install()
        self.protect()
        self.exe = self.game / install_profile.EXE

    def start_refused(self, error, layers=(), level="asInvoker"):
        calls = []

        def refuse(command, **_kwargs):
            calls.append(command)
            raise error
        with mock.patch.object(backend.session.subprocess, "Popen", refuse), mock.patch.object(backend, "saves_are_isolated", return_value=True), \
                mock.patch.object(start_diagnosis, "read_layers", return_value=list(layers)), mock.patch.object(start_diagnosis, "manifest_level", return_value=level), \
                self.assertRaises(backend.LauncherError) as caught:
            backend.play(self.layout, self.log)
        self.assertEqual(len(calls), 1, "one try, never a second or an elevated one")
        return caught.exception

    def session_log(self, number=1):
        return (self.layout.logs / f"it_takes_one_{number:03d}.log").read_text(encoding="utf-8")

    def test_the_administrator_setting_is_named_and_the_player_told_how_to_turn_it_off(self):
        failure = self.start_refused(elevation_required(), [("user", "RUNASADMIN")])
        self.assertEqual((failure.kind, failure.fields), ("admin_setting", {"path": self.exe, "all_users": 0}))
        self.assertEqual(failure.message, "Administrator permission required. This game is configured to run as administrator. "
                                          "To keep your mod saves separate, disable this setting.")
        text = self.session_log()
        for part in ("method: CreateProcess", "manifest execution level: asInvoker", "compatibility setting run as administrator: this user", "working folder ",
                     "starting ", "WinError 740", "requires elevation", "Run this program as an administrator is set", "no Windows setting is changed",
                     "the game did not start; there is no engine log", backend.session.NOT_CREATED):
            self.assertIn(part, text)
        for absent in ("this build provides no engine log", "process created, PID", "compiling", "compile errors", "engine start evidence"):
            self.assertNotIn(absent, text)
        self.assertEqual((self.sent("started"), self.sent("game")), ([], []))
        self.assertIn("cause: Run this program as an administrator is set for this executable (this user)", failure.details)
        self.assertNotIn("exit code", self.log_text().split("session it_takes_one_001.log:")[1].splitlines()[0])

    def test_the_setting_for_all_users_needs_its_own_step(self):
        failure = self.start_refused(elevation_required(), [("user", "~ RUNASADMIN HIGHDPIAWARE"), ("machine", "RUNASADMIN")])
        self.assertEqual((failure.kind, failure.fields["all_users"]), ("admin_setting", 1))
        self.assertIn("this user, all users", self.session_log())

    def test_other_causes_are_named_as_they_are(self):
        other = self.start_refused(elevation_required(), [("user", "HIGHDPIAWARE")])
        self.assertEqual(other.kind, "admin")
        self.assertIn("found no setting", other.message)
        manifest = self.start_refused(elevation_required(), [("user", "RUNASADMIN")], "requireAdministrator")
        self.assertEqual(manifest.kind, "admin")
        self.assertIn("Its executable asks for it.", manifest.message)
        with mock.patch.dict(os.environ, {"__COMPAT_LAYER": "RunAsAdmin"}):
            inherited = self.start_refused(elevation_required())
        self.assertEqual(inherited.kind, "admin")
        self.assertIn("started with a setting", inherited.message)
        self.assertIn("__COMPAT_LAYER", self.session_log(3))
        for failure in (other, manifest, inherited):
            self.assertTrue(failure.message.startswith("Windows requires administrator permission to start this game. "))
            self.assertIn("Steam version", failure.message)

    def test_each_error_of_windows_has_its_own_message(self):
        for code, kind, message in ((5, "start", "Windows denied access to the game."), (2, "missing_game", "Game executable not found."),
                                    (3, "missing_game", "Game executable not found."), (193, "start", "Could not start the game. Windows reported error 193")):
            with self.subTest(code):
                failure = self.start_refused(OSError(22, "refused", "x", code))
                self.assertEqual(failure.kind, kind)
                self.assertTrue(failure.message.startswith(message), failure.message)

    def test_an_executable_removed_before_play_is_never_started(self):
        self.before = None
        self.exe.unlink()
        with mock.patch.object(backend.session.subprocess, "Popen", side_effect=AssertionError("started")):
            self.refused_play_is("missing_game")

    def refused_play_is(self, kind):
        with self.assertRaises(backend.LauncherError) as caught:
            backend.play(self.layout, self.log)
        self.assertEqual(caught.exception.kind, kind)

    def test_a_failure_before_the_process_is_not_taken_for_a_refusal_of_windows(self):
        with mock.patch.object(backend, "saves_are_isolated", return_value=True), mock.patch.object(backend.session, "recover_staging", side_effect=PermissionError(13, "denied", "x", 5)), \
                mock.patch.object(backend.session.subprocess, "Popen", side_effect=AssertionError("started")), self.assertRaises(backend.LauncherError) as caught:
            backend.play(self.layout, self.log)
        self.assertEqual((caught.exception.kind, caught.exception.message), ("start", "Could not start the game."))

    def test_the_bug_report_has_the_diagnosis_and_no_folder_of_the_player(self):
        self.start_refused(elevation_required(), [("user", "RUNASADMIN")])
        text = shown_report(self.layout, "it_takes_one_001.log")
        for part in ("WinError 740", "manifest execution level: asInvoker", "compatibility setting run as administrator: this user", "administrator permission required: Run this program"):
            self.assertIn(part, text)
        self.assertNotIn(str(self.layout.root), text)

    def test_stages_follow_the_evidence_of_the_game(self):
        event = ("import os, pathlib, time; f = pathlib.Path(os.environ['LOCALAPPDATA'], 'ItTakesTwo/Saved/SaveGames/itp_00001_01_01_View_x.sav'); "
                 "f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(b''); time.sleep(2)")
        backend.play(self.layout, self.log, Path(sys.executable), ["-I", "-c", event])
        self.assertEqual([values["stage"] for values in self.sent("game")], ["scripts", "running"])
        text = self.session_log()
        for part in ("process created, PID ", "engine start evidence after ", "mod load evidence after ", "compatibility setting run as administrator: not set"):
            self.assertIn(part, text)
        self.events.clear()
        backend.play(self.layout, self.log, Path(sys.executable), ["-I", "-c", "pass"])
        self.assertEqual(self.sent("game"), [], "no stage without a sign of the engine")
        self.assertNotIn("engine start evidence", self.session_log(2))


@unittest.skipUnless(sys.platform == "win32", "needs Windows")
class DiagnosisTests(unittest.TestCase):
    """Only reads Windows's own programs and registry."""

    def test_the_manifest_is_read_without_running_the_program(self):
        system = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
        self.assertEqual(start_diagnosis.manifest_level(system / "msconfig.exe"), "requireAdministrator")
        self.assertEqual(start_diagnosis.manifest_level(system / "mmc.exe"), "highestAvailable")
        self.assertEqual(start_diagnosis.manifest_level(system / "missing.exe"), "")
        self.assertEqual(start_diagnosis.manifest_level(Path(__file__)), "")

    def test_a_program_nobody_configured_has_no_setting(self):
        self.assertEqual(start_diagnosis.admin_scopes(Path(__file__).with_name("nobody.exe")), ())


@unittest.skipUnless(sys.platform == "win32", "needs Windows")
class CommandTests(LauncherCase):
    def command(self, *arguments, text=""):
        environment = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(BACKEND), *arguments, "--root", str(self.root)], input=text, capture_output=True,
                                encoding="utf-8", timeout=60, env=environment, creationflags=0x08000000)
        events = [line.split("\t")[1:] for line in result.stdout.splitlines() if line.startswith("@ito\t")]
        return result, [(fields[0], dict(field.split("=", 1) for field in fields[1:])) for fields in events]

    def test_a_refused_folder_through_the_command_line(self):
        folder = self.root.parent / "not a game \u00fc"
        folder.mkdir()
        # The temp folder of a test is longer than a real launcher folder may be, which `status` and the changing commands check.
        result, events = self.command("detect", "--game", str(folder))
        self.assertEqual((result.returncode, events[-1][1]["kind"]), (1, "not_game"), result.stdout + result.stderr)
        log = Path(dict(events)["log"]["path"])
        self.assertEqual(log.parent, self.layout.logs)
        self.assertIn("error: ", log.read_text(encoding="utf-8"))

    def test_the_commands_are_separate(self):
        source = ast.parse(BACKEND.read_text(encoding="utf-8"))
        called = {node.name: {call.func.id for call in ast.walk(node) if isinstance(call, ast.Call) and isinstance(call.func, ast.Name)}
                  for node in source.body if isinstance(node, ast.FunctionDef)}

        def reaches(name, seen):
            for other in called.get(name, set()) - seen:
                seen.add(other)
                reaches(other, seen)
            return seen
        changing = {"install", "update", "build", "cleanup", "create_profile", "seed_saves"}
        for name in ("status", "detect"):
            self.assertFalse(reaches(name, set()) & (changing | {"play"}), name)
        self.assertFalse(reaches("status", set()) & {"detect", "discover", "identify", "choose"})
        self.assertFalse(reaches("play", set()) & (changing - {"create_profile"}))

    def test_failures_are_one_result_event_with_a_message(self):
        result, events = self.command("install", "--game", str(self.temp / "missing"))
        self.assertEqual(result.returncode, 1)
        self.assertEqual((events[-1][0], events[-1][1]["ok"]), ("result", "0"))
        self.assertTrue(events[-1][1]["message"])
        self.assertEqual(self.command("install")[0].returncode, 2)

    def test_the_log_argument_stays_in_the_log_folder(self):
        for path in (self.game / "steam_appid.txt", self.root / "logs" / "it_takes_one_001.log"):
            self.assertEqual(self.command("detect", "--game", str(self.game), "--log", str(path))[1][-1][1]["message"], "Internal error: unexpected log file.")
        self.assertNotIn("log", dict(self.command("detect", "--game", str(self.temp / "x"), "--log", str(self.log.path))[1]))

    def test_a_steam_installation_that_is_gone_is_said_as_such(self):
        # In this process: a command of its own would stop at the length of the test's folder first.
        with mock.patch.object(sys, "stdout", io.TextIOWrapper(io.BytesIO())), mock.patch.object(backend, "watch_input"):
            code = backend.main(["install", "--root", str(self.root), "--game", str(self.temp / "gone"), "--steam"])
        self.assertEqual((code, self.sent("result")[-1]["kind"]), (1, "steam_moved"))

    def test_values_survive_the_protocol(self):
        self.assertEqual(backend.escape("a\tb%\r\nc"), "a%09b%25%0D%0Ac")

    def test_a_closed_window_does_not_stop_the_output(self):
        read, write = os.pipe()
        os.close(read)
        with os.fdopen(write, "w", buffering=1) as stream:
            quiet = backend.QuietStream(stream)
            for _line in range(3):
                quiet.write("x\n")
                quiet.flush()
            try:
                stream.close()
            except OSError:
                pass


if __name__ == "__main__":
    unittest.main()
