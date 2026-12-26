"""Puzzle reports: ids, one report per request, the screenshot through the engine's Shot command, and the files the
session launcher writes under <logs>/puzzle_reports/<id>/. Filesystem tests run only in isolated temp folders."""
from __future__ import annotations

import json
import random
import re
import sys
import unittest
from pathlib import Path

from helpers import isolated_dir

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import session  # noqa: E402

SCRIPTS = ROOT / "mod" / "Script" / "ItTakesOne"
REPORT = (SCRIPTS / "ItoReport.as").read_text(encoding="utf-8")
LOG = (SCRIPTS / "ItoLog.as").read_text(encoding="utf-8")
HUD = (SCRIPTS / "ItoHud.as").read_text(encoding="utf-8")
INPUT_INI = (ROOT / "mod" / "input" / "WindowsInput.ini").read_text(encoding="utf-8")


def body(text, signature):
    start = text.index(signature)
    open_at = text.index("{", start)
    depth = 0
    for index in range(open_at, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[open_at:index + 1]
    raise ValueError(signature)


def constant(name):
    return re.search(rf'const FString {name} = "([^"]*)";', REPORT).group(1)


class IdTests(unittest.TestCase):
    def test_ids_match_the_launcher_pattern(self):
        alphabet, prefix = constant("Alphabet"), constant("Prefix")
        self.assertEqual((alphabet, prefix), ("ABCDEFGHJKLMNPQRSTUVWXYZ23456789", "ITO-"))
        self.assertFalse(set("01IO") & set(alphabet))
        rng = random.Random(7)
        ids = {prefix + "".join(rng.choice(alphabet) for _ in range(6)) for _ in range(500)}
        self.assertTrue(all(session.REPORT_ID.match(i) for i in ids))
        for bad in ("ITO-ABC12", "ITO-ABCDE0", "ito-ABCDEF", "ITO-ABCDEFG", "ITO-../../x"):
            self.assertIsNone(session.REPORT_ID.match(bad))

    def test_ids_are_unique_within_the_session(self):
        new = body(REPORT, "FString NewId(")
        self.assertIn("if (!State.Ids.Contains(Id))", new)
        self.assertIn("State.Ids.Add(State.Id);", body(REPORT, "bool Request("))


class RequestTests(unittest.TestCase):
    def test_one_report_per_request_never_queued(self):
        request = body(REPORT, "bool Request(")
        self.assertLess(request.index("if (State.Stage != EItoReportStage::Idle)"), request.index("State.Id = NewId(State);"))
        self.assertIn("is still being captured", request)

    def test_refused_outside_solo_loading_and_pause(self):
        refusal = body(REPORT, "FString Refusal(")
        for token in ("ItoSolo::IsSessionActive()", "Game::IsInLoadingScreen()", "Gameplay::IsGamePaused()"):
            self.assertIn(token, refusal)
        self.assertIn('Notify(State, "Unable to capture bug report", "Reason: " + Why, "");', body(REPORT, "bool Request("))

    def test_f5_reaches_the_report_on_both_paths(self):
        self.assertIn('ActionName="ItoReportKey",bShift=False,bCtrl=False,bAlt=False,bCmd=False,Key=F5', INPUT_INI)
        self.assertIn('ItoReport::Request(Key + " (" + Device + ")");', body(HUD, "bool Press("))


class CaptureTests(unittest.TestCase):
    def test_the_hud_and_id_are_on_screen_before_the_shot(self):
        request = body(REPORT, "bool Request(")
        self.assertIn('ItoContext::SetReport(State.Id, "capturing");', request)
        self.assertIn("State.Stage = bFromMenu ? EItoReportStage::WaitingForGame : EItoReportStage::WaitingForHud;", request)
        tick = body(REPORT, "void Tick(")
        self.assertIn("Now - State.RequestedAt >= HudSettle && int(Time::GetFrameNumber()) - State.RequestFrame >= HudFrames", tick)
        self.assertNotIn("Delay", tick, "waits across ticks without blocking the game thread")

    def test_the_engine_shot_command_captures_the_game_window_with_ui(self):
        start = body(REPORT, "void StartCapture(")
        self.assertIn('"Shot -showui -nosuffix filename=" + State.Id', start)
        self.assertIn("System::ExecuteConsoleCommand(Command);", start)
        self.assertIn("Console::SetConsoleVariableInt(DelegateVariable, 0);", start)
        self.assertIn("Console::SetConsoleVariableInt(DelegateVariable, State.SavedDelegate);", body(REPORT, "void Finish("), "restored")
        self.assertLess(start.index("WriteContext(State);"), start.index("ExecuteConsoleCommand"))

    def test_the_file_is_checked_and_a_failure_keeps_the_report(self):
        self.assertIn("Paths::FileExists(Directory + Id + \".png\")", body(REPORT, "FString ShotFile("))
        tick = body(REPORT, "void Tick(")
        self.assertIn("Now - State.ShotAt > ShotTimeout", tick)
        finish = body(REPORT, "void Finish(")
        self.assertIn('Field(Id, "end", "screenshot failed " + Detail);', finish)
        self.assertIn('"saved without screenshot"', finish)
        self.assertIn('"Bug report captured without a screenshot"', finish)
        self.assertIn("State.Stage = EItoReportStage::Idle;", finish)

    def test_context_fields(self):
        write = body(REPORT, "void WriteContext(")
        for key in ("begin", "clock", "chapter", "section", "checkpoint", "level", "active_levels", "human", "companion", "routing", "puzzle",
                    "mechanism", "adapter", "last_interaction", "buttons", "rejected", "last_completed", "piston", "hose", "crossing", "task",
                    "config", "adapters", "nearby", "without_adapter", "events"):
            self.assertIn(f'"{key}"', write)
        self.assertIn("Text = Text.Left(ValueLimit)", body(REPORT, "void Field("))

    def test_report_events_survive_a_full_event_budget(self):
        self.assertIn('Sequence >= MaxEvents + (CategoryName == "Report" ? ReportReserve : 0)', LOG)


class FakeLog:
    def __init__(self):
        self.lines = []

    def session(self, text):
        self.lines.append(text)


def event(text, sequence=1):
    parts = {i + 1: text[i * 110:(i + 1) * 110] for i in range((len(text) + 109) // 110)}
    return session.Event(sequence, "Report", len(parts), parts)


class WriterTests(unittest.TestCase):
    ID = "ITO-ABC234"

    def setup_dirs(self, root):
        logs = root / "logs"
        logs.mkdir()
        log_path = logs / "it_takes_one_022.log"
        log_path.write_text("[session] It Takes One 1.2.3, profile x\n[session] fingerprint exe sha256 abc\n"
                            "[ItTakesOne] [Hud] #00001 debug HUD shown\n[stderr] SteamID 76561190000000000 logged on\n"
                            "[ItTakesOne] [Input] #00002 token=xyz\n", encoding="utf-8")
        shots = root / "save" / "Saved" / "Screenshots" / "WindowsNoEditor"
        shots.mkdir(parents=True)
        return logs, log_path, shots

    def feed(self, writer, fields):
        for number, (key, value) in enumerate(fields, 1):
            writer.feed(event(f"{self.ID} {key}={value}", number))

    def test_json_txt_and_png_are_written_and_the_shot_moved(self):
        with isolated_dir("report") as root:
            logs, log_path, shots = self.setup_dirs(root)
            (shots / f"{self.ID}.png").write_bytes(b"\x89PNG fake")
            log = FakeLog()
            writer = session.ReportWriter(log, log_path, root / "save")
            self.feed(writer, [("begin", "source F5 (keyboard)"), ("puzzle", "Piston Launcher (held)"), ("nearby", "a"), ("nearby", "b"),
                               ("end", f"screenshot ok {shots / (self.ID + '.png')}")])
            folder = logs / "puzzle_reports" / self.ID
            self.assertEqual(sorted(p.name for p in folder.iterdir()), [f"{self.ID}.json", f"{self.ID}.png", f"{self.ID}.txt"])
            self.assertFalse((shots / f"{self.ID}.png").exists(), "moved, not copied")
            data = json.loads((folder / f"{self.ID}.json").read_text(encoding="utf-8"))
            self.assertEqual((data["id"], data["complete"], data["screenshot"]["status"], data["mod_version"]), (self.ID, True, "ok", "1.2.3"))
            self.assertEqual(data["context"]["nearby"], ["a", "b"])
            self.assertEqual(data["fingerprint"], ["exe sha256 abc"])
            self.assertTrue(any("debug HUD shown" in line for line in data["recent_log"]))
            text = (folder / f"{self.ID}.txt").read_text(encoding="utf-8")
            self.assertIn(f"Puzzle report {self.ID}", text)
            self.assertTrue(any(f"puzzle report {self.ID} written" in line for line in log.lines))

    def test_private_lines_never_reach_a_report(self):
        with isolated_dir("report") as root:
            logs, log_path, _ = self.setup_dirs(root)
            writer = session.ReportWriter(FakeLog(), log_path, root / "save")
            self.feed(writer, [("routing", "user mail me@example.com"), ("end", "screenshot failed none")])
            folder = logs / "puzzle_reports" / self.ID
            everything = "".join(p.read_text(encoding="utf-8") for p in folder.iterdir())
            for secret in ("76561190000000000", "token=xyz", "me@example.com"):
                self.assertNotIn(secret, everything)

    def test_a_path_in_a_report_does_not_show_the_windows_user(self):
        with isolated_dir("report") as root:
            logs, log_path, _ = self.setup_dirs(root)
            writer = session.ReportWriter(FakeLog(), log_path, root / "save")
            self.feed(writer, [("shot", "C:\\Users\\Some Player\\AppData\\x.png"), ("end", "screenshot ok C:\\Users\\Some Player\\AppData\\x.png")])
            everything = "".join(p.read_text(encoding="utf-8") for p in (logs / "puzzle_reports" / self.ID).iterdir())
            self.assertNotIn("Some Player", everything)
            self.assertIn("AppData", everything)

    def test_missing_screenshot_keeps_the_report(self):
        with isolated_dir("report") as root:
            logs, log_path, _ = self.setup_dirs(root)
            log = FakeLog()
            writer = session.ReportWriter(log, log_path, root / "save")
            self.feed(writer, [("begin", "x"), ("end", "screenshot failed no file after 6 s")])
            folder = logs / "puzzle_reports" / self.ID
            data = json.loads((folder / f"{self.ID}.json").read_text(encoding="utf-8"))
            self.assertEqual(data["screenshot"]["status"], "missing")
            self.assertFalse((folder / f"{self.ID}.png").exists())
            self.assertTrue(any("NO screenshot" in line for line in log.lines))

    def test_an_unfinished_report_is_written_at_the_end_marked_incomplete(self):
        with isolated_dir("report") as root:
            logs, log_path, _ = self.setup_dirs(root)
            writer = session.ReportWriter(FakeLog(), log_path, root / "save")
            self.feed(writer, [("begin", "x")])
            self.assertFalse((logs / "puzzle_reports").exists())
            writer.finalize()
            data = json.loads((logs / "puzzle_reports" / self.ID / f"{self.ID}.json").read_text(encoding="utf-8"))
            self.assertFalse(data["complete"])

    def test_an_existing_report_is_never_overwritten(self):
        with isolated_dir("report") as root:
            logs, log_path, _ = self.setup_dirs(root)
            folder = logs / "puzzle_reports" / self.ID
            folder.mkdir(parents=True)
            (folder / "keep.txt").write_text("mine", encoding="utf-8")
            log = FakeLog()
            writer = session.ReportWriter(log, log_path, root / "save")
            self.feed(writer, [("end", "screenshot failed x")])
            self.assertEqual([p.name for p in folder.iterdir()], ["keep.txt"])
            self.assertEqual(writer.failed, [self.ID])
            self.assertTrue(any("could not be written" in line for line in log.lines))

    def test_a_screenshot_reported_elsewhere_or_misnamed_is_not_taken(self):
        with isolated_dir("report") as root:
            logs, log_path, shots = self.setup_dirs(root)
            other = root / "elsewhere.png"
            other.write_bytes(b"not ours")
            writer = session.ReportWriter(FakeLog(), log_path, root / "save")
            self.feed(writer, [("end", f"screenshot ok {other}")])
            self.assertTrue(other.exists())
            self.assertFalse((logs / "puzzle_reports" / self.ID / f"{self.ID}.png").exists())

    def test_ids_and_events_from_other_categories_are_ignored(self):
        with isolated_dir("report") as root:
            logs, log_path, _ = self.setup_dirs(root)
            writer = session.ReportWriter(FakeLog(), log_path, root / "save")
            writer.feed(session.Event(1, "Hud", 1, {1: f"{self.ID} end=screenshot ok x"}))
            writer.feed(event("ITO-../../x end=screenshot ok x"))
            writer.finalize()
            self.assertFalse((logs / "puzzle_reports").exists())

    def test_safe_child_refusals(self):
        with isolated_dir("report") as root:
            for name in ("", ".", "..", "a/b", "a\\b"):
                with self.assertRaises(ValueError):
                    session.safe_child(root, name)
            self.assertEqual(session.safe_child(root, self.ID), root.resolve() / self.ID)


if __name__ == "__main__":
    unittest.main()
