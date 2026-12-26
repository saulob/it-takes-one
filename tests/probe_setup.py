"""What the tests with launcher/tests/proton_probe.cpp in the game's place share on Windows and through Proton: one PLAY of the launcher's backend
and what has to be true of it on both."""
import json
import os
import re
import shutil
import unittest
from pathlib import Path
from unittest import mock

from helpers import install_profile
from launcher_setup import backend, originals

PROGRAM = Path(os.environ.get("ITO_PROTON_PROBE") or "missing")
OTHER_PROGRAM = "Outro programa.exe"
REPORT = "ITO-PRBE23"
NAMES = ("USERPROFILE LOCALAPPDATA APPDATA TEMP HOME PATH WINEPREFIX LD_LIBRARY_PATH LD_PRELOAD PYTHONHOME PYTHONPATH APPDIR APPIMAGE ARGV0 OWD STEAM_COMPAT_DATA_PATH STEAM_COMPAT_CLIENT_INSTALL_PATH "
         "STEAM_COMPAT_INSTALL_PATH STEAM_COMPAT_LIBRARY_PATHS STEAM_COMPAT_APP_ID SteamAppId SteamGameId PROTON_LOG PROTON_LOG_DIR SteamVirtualGamepadInfo SDL_GAMECONTROLLER_IGNORE_DEVICES "
         "GAMESCOPE_WAYLAND_DISPLAY").split()
# The whole start in small, and in the times of a real one.
QUICK = {"seconds": 2.5, "beat": 0.25, "config": 0.1, "mod": 0.3, "confirm": 1.2, "check": 1.9, "save": 2.0, "update": 2.2}
MINUTE = {"seconds": 60, "beat": 1, "config": 5, "mod": 10, "confirm": 15, "check": 20, "save": 30, "update": 45}


_told = [""]


def progress(text: str) -> None:
    if text != _told[0]:
        _told[0] = text
        print(f"@@ito-now {text}", flush=True)


class ProbeRuns(unittest.TestCase):
    """Goes before a LauncherCase. `play()` is the launcher's own."""

    platform = "Windows"
    maxDiff = None

    def put_probe(self):
        shutil.copyfile(PROGRAM, self.game / install_profile.EXE)
        shutil.copyfile(PROGRAM, (self.game / install_profile.EXE).with_name(OTHER_PROGRAM))
        self.record_file = self.temp / "record.jsonl"
        with mock.patch.object(backend, "optimize_start"):
            self.install()
        self.sent_arguments = []

    def record_name(self) -> str:
        return str(self.record_file)

    def session_text(self, number=1):
        return (self.layout.logs / f"it_takes_one_{number:03d}.log").read_text(encoding="utf-8")

    def record(self) -> list[dict]:
        return [json.loads(line) for line in self.record_file.read_text(encoding="utf-8").splitlines()] if self.record_file.is_file() else []

    def told(self, event, role=None) -> list[dict]:
        record = self.record()
        roles = {line["pid"]: line["role"] for line in record if line["event"] == "start"}
        return [line for line in record if line["event"] == event and (role is None or roles.get(line["pid"]) == role)]

    def play(self):
        return backend.play(self.layout, self.log, now=True)

    def go(self, title: str, plan: dict, variables: dict | None = None):
        """One PLAY: (exit code or the error for the player, text of its session log)."""
        self.record_file.unlink(missing_ok=True)
        environment = {"ITO_PROBE_PLAN": ";".join(f"{name}={value}" for name, value in {"names": ",".join(NAMES), **plan}.items()), "ITO_PROBE_RECORD": self.record_name(), **(variables or {})}
        number, real = len(list(self.layout.logs.glob("it_takes_one_*.log"))) + 1, backend.session.run

        def run(args):
            launch, command = args.launch, args.launch.command
            launch.command = lambda program, arguments: self.sent_arguments.append(list(arguments)) or command(program, arguments)
            return real(args)
        try:
            with mock.patch.dict(os.environ, environment), mock.patch.object(backend.session, "run", run):
                result = self.play()
        except backend.LauncherError as error:
            result = error
        if not (self.layout.logs / f"it_takes_one_{number:03d}.log").is_file():
            raise AssertionError(f"no session began: {result} {getattr(result, 'details', '')}")
        text = self.session_text(number)
        end = next((line["code"] for line in self.told("end", "main")), "none")
        print(f"{title}: the program of Windows ended with {end}, the launcher saw {re.search(r'exited with code (.+?) at ', text)[1]}; {len(self.told('beat'))} heartbeats", flush=True)
        return result, text

    # --------------------------------------------------------------------------------------------- what has to be true

    def check_started(self):
        starts = self.told("start", "main")
        self.assertEqual(len(starts), 1, "the program of Windows did not start once")
        return starts[0]

    def check_alive(self, seconds: float, beat: float):
        """By the program's own monotonic clocks and by its heartbeats, not by what the launcher or Proton say."""
        self.check_started()
        ends, beats = self.told("end", "main"), [line["seconds"] for line in self.told("beat", "main")]
        self.assertTrue(ends, "the program of Windows never ended by itself")
        self.assertGreaterEqual(ends[0]["seconds"], seconds, "the program of Windows ended too early")
        ticks = (ends[0]["tick"] - self.told("start", "main")[0]["tick"]) / 1000
        self.assertAlmostEqual(ticks, ends[0]["seconds"], delta=0.5, msg="the two clocks of Windows disagree")
        self.assertGreaterEqual(len(beats), int(seconds / beat) - 1, "heartbeats are missing")
        self.assertLess(max(after - before for before, after in zip(beats, [*beats[1:], ends[0]["seconds"]])), beat + 1.5, "heartbeats are missing")

    def check_arguments(self):
        start = self.check_started()
        self.assertTrue(self.sent_arguments[-1], "the launcher sent no arguments")
        self.assertEqual(start["arguments"], self.sent_arguments[-1], "an argument did not arrive as it was sent")
        users = [argument for argument in start["arguments"] if argument.startswith("-UserDir=")]
        self.assertEqual(len(users), 1, "-UserDir is missing")
        self.assertTrue(any(argument.startswith("-ABSLOG=") for argument in start["arguments"]), "-ABSLOG is missing")

    def check_saves(self, same=True):
        """The files the program wrote through Windows are the files of the launcher's own folder."""
        written, = self.told("save", "main")
        self.assertEqual((written["error"], written["campaign_error"]), (0, 0), "a save could not be written")
        self.assertEqual((self.layout.saves / "SaveData.Nuts").read_bytes(), b"campaign of the probe", "-UserDir led to another folder")
        self.assertTrue((self.layout.saves / "Saved/SaveGames/ProbeSlot.sav").is_file(), "-UserDir led to another folder")
        self.assertEqual(written["same_through_known_folder"], same, "the known folder of Windows is another place than -UserDir")

    def check_sentinels(self):
        self.assertEqual(originals(self.saves), self.before[1], "an original save changed")

    def check_log(self, text: str):
        """Every event the program says it sent is in the session log, in its order."""
        sent = [line["name"] for line in self.told("mod_event", "main")]
        logged = re.findall(r"^\[ItTakesOne\] \[(\w+)\] #(\d{5}) ", text, re.M)
        self.assertEqual([name.split()[0] for name in sent], [category for category, _number in logged], "the log is incomplete")
        self.assertEqual([int(number) for _category, number in logged], list(range(1, len(sent) + 1)), "the log is incomplete")
        if any(argument.startswith("-ABSLOG=") for argument in self.sent_arguments[-1]) and self.told("config", "main"):
            self.assertIn("[engine] LogInit: Display: the probe writes in place of the engine", text, "the log is incomplete")

    def check_confirmed(self, text: str):
        self.assertIn("mod load evidence after", text, "the mod did not confirm its load")
        self.assertIn("the mod ran from scripts: source", text, "the mod did not confirm its load")
        self.assertTrue(self.told("confirmed", "main")[0]["backend_took_the_first_event"], "the backend did not answer the program")

    def check_whole_session(self, result, text: str, plan: dict):
        """An ordinary session from its start to a normal end."""
        self.check_alive(plan["seconds"], plan["beat"])
        self.check_arguments()
        self.check_saves()
        self.assertEqual(result, 0, "the session did not end well")
        self.check_confirmed(text)
        self.check_log(text)
        self.check_sentinels()
        config, check, update = (self.told(event, "main")[0] for event in ("config", "check", "update"))
        self.assertEqual((config["error"], config["temp_error"], config["temp"], config["any_case"]), (0, 0, "temporary", True))
        self.assertEqual((check["settings_whole"], check["backend_took_the_events"]), (True, True))
        self.assertEqual((update["first"], update["second"], update["moved"]), ("first", "second", True), "a save did not keep what was written")
        report = self.layout.logs / "puzzle_reports" / REPORT
        self.assertEqual(sorted(path.name for path in report.iterdir()), [f"{REPORT}.json", f"{REPORT}.png", f"{REPORT}.txt"])
        for part in ("result: mod load confirmed", "problem area: none", "exit code 0", "the main menu is open", "1 line(s) consolidated above"):
            self.assertIn(part, text)

    def check_failure(self, result, text: str, code: int, confirmed: bool, seconds: float):
        """A start that ended badly is told as that, with its time, its code and what the mod had said."""
        self.assertNotEqual(result, 0, "a failed start was told as a good one")
        self.assertNotIn("result: mod load confirmed", text, "a failed start was told as a good one")
        self.assertRegex(text, rf"game exited with code {code}\b", "the exit code is lost")
        self.assertRegex(text, rf"result: .*exit code {code}\b", "the exit code is lost")
        self.assertEqual("mod load evidence after" in text, confirmed, "whether the mod had answered is told wrongly")
        self.assertGreaterEqual(self.told("end", "main")[0]["seconds"], seconds, "the program of Windows ended too early")
        self.check_log(text)
        self.check_sentinels()

    def check_next_start(self, runs: int, torn: bool, slot: str):
        """After a failure the next start works and finds what the one before left whole."""
        result, text = self.go(f"{self.platform} | the next start", QUICK)
        self.assertEqual(result, 0, "the next start failed")
        self.assertNotIn("[recovered]", text, "the next start holds events of the last one")
        config, = self.told("config", "main")
        self.assertEqual((config["existed"], config["torn"], config["slot"]), (True, torn, slot), "the next start did not find what the last one left")
        self.assertIn(f"Runs={runs}", (self.layout.saves / "Saved/Config/WindowsNoEditor/GameUserSettings.ini").read_text(encoding="utf-8"))
        self.check_log(text)


__all__ = ["MINUTE", "NAMES", "OTHER_PROGRAM", "PROGRAM", "ProbeRuns", "QUICK", "REPORT", "backend", "install_profile", "originals", "progress"]
