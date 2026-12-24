"""The Bug Report page's logs and the report made of them, on synthetic folders: which logs are listed, what belongs to one session, the
preview against what is sent. Nothing is sent here."""
import datetime
import inspect
import os
import re
import subprocess
import sys
import unittest
from unittest import mock

from helpers import ROOT, isolated_dir
from report_setup import DESCRIPTION, ReportCase, crash_lines

import bug_report
import launcher_backend as backend


class SourceTests(ReportCase):
    def names(self, **options):
        self.flow(**options).sources()
        return [row["name"] for row in self.sent("log")]

    def test_the_newest_come_first_with_what_the_page_shows(self):
        for number in range(1, 8):
            self.session(number, age=100 - number)
        self.write("it_takes_one_abc.log", "x")
        self.assertEqual(self.names(), [f"it_takes_one_{number:03d}.log" for number in (7, 6, 5, 4, 3)])
        rows = self.sent("log")
        self.assertEqual([row["marker"] for row in rows], ["Last gameplay"] + ["Gameplay session"] * 4)
        self.assertRegex(rows[0]["written"], r"^\d{4}-\d\d-\d\d \d\d:\d\d$")
        self.assertRegex(rows[0]["size"], r"^\d+ KB$")

    def test_the_session_of_this_opening_and_the_one_being_played_are_marked(self):
        self.session(1, age=5000, started="2027-01-15 03:00:00")
        self.session(2, age=10, started="2027-01-15 05:00:00")
        self.write("launcher_window.log", "2027-01-15 02:00:00.000 window 77: opening, mod 0.1.0\n2027-01-15 04:00:00.000 window 77: opening, mod 0.1.0\n")
        self.flow().sources(77)
        self.assertEqual([row["marker"] for row in self.sent("log")], ["Current launcher session", "Gameplay session"])
        self.write("it_takes_one_003.log", "[session] It Takes One 0.1.0, profile p\n[session] started 2027-01-15 06:00:00 -0300, launcher log launcher_009.log\n", age=-3600)
        self.flow(playing=True).sources(77)
        self.assertEqual(self.sent("log")[0]["marker"], "Playing now")

    def test_without_logs_the_list_is_empty(self):
        self.assertEqual(self.names(), [])
        self.logs.rmdir()
        self.assertEqual(self.names(), [])

    def test_an_attempt_without_a_game_process_is_listed_by_its_launcher_log(self):
        self.session(1, age=100, launcher=1)
        self.write("launcher_001.log", "2027-01-15 05:00:00 error: the game ended with exit code 3\n")
        self.write("launcher_002.log", "2027-01-15 06:00:00 opened again\n")
        self.write("launcher_003.log", "2027-01-15 07:00:00 error: Not enough free space.\n", age=-5)
        self.assertEqual(self.names(), ["launcher_003.log", "it_takes_one_001.log"])
        self.assertEqual(self.sent("log")[0]["marker"], "Problem before the game started")

    def window_log(self, *lines, days=0):
        stamp = f"{datetime.datetime.now() - datetime.timedelta(days=days):%Y-%m-%d %H:%M:%S}.123"
        self.write("launcher_window.log", "".join(f"{stamp} window 7: {line}\n" for line in lines))

    def test_a_failed_update_of_the_launcher_can_be_reported_without_a_game(self):
        self.session(1, age=50)
        self.write("launcher_002.log", "2027-01-15 06:00:00 opened\n", age=5)
        self.window_log("Update downloaded and verified: 0.2.0", "Update helper started",
                        "previous update: cannot put back C:\\Users\\Mariana\\It Takes One\\app\\x.py", "previous update: exit code: 8")
        self.assertEqual(self.names(), ["launcher_002.log", "it_takes_one_001.log"])
        self.assertEqual(self.sent("log")[0]["marker"], "Update problem")
        text = self.prepare("launcher_002.log")["text"]
        self.assertIn("UPDATE OF THE LAUNCHER  launcher_window.log", text)
        self.assertIn("previous update: exit code: 8", text)
        self.assertRegex(text, r"Problem type +installation")
        self.assertNotIn("Mariana", text)
        self.assertNotIn("UPDATE OF THE LAUNCHER", self.prepare("it_takes_one_001.log")["text"])

    def test_an_update_that_worked_or_is_long_past_is_no_problem(self):
        self.session(1, age=50)
        self.write("launcher_002.log", "2027-01-15 06:00:00 opened\n", age=5)
        failed = "Update error: The download does not match its checksum."
        for lines, days in (([failed, "Update downloaded and verified: 0.2.0"], 0), ([failed, "Update helper started"], 0),
                            (["Update check failed: offline"], 0), ([failed], 30)):
            with self.subTest(lines):
                self.window_log(*lines, days=days)
                self.assertNotIn("Update problem", self.names() and [entry["marker"] for entry in self.sent("log")])

    def test_with_no_session_at_all_the_launcher_logs_can_be_chosen(self):
        for number in range(1, 6):
            self.write(f"launcher_{number:03d}.log", "2027-01-15 06:00:00 opened\n", age=10 - number)
        self.assertEqual(self.names(), ["launcher_005.log", "launcher_004.log", "launcher_003.log"])
        self.assertIn("LAUNCHER LOG  launcher_005.log", self.prepare("launcher_005.log")["text"])

    def test_only_listed_logs_can_be_reported(self):
        self.session(1)
        (self.root / "secret.txt").write_text("secret", encoding="utf-8")
        for name in ("..\\secret.txt", "../secret.txt", str(self.root / "secret.txt"), "it_takes_one_404.log", "launcher_window.log", ""):
            with self.assertRaises(bug_report.ReportError, msg=name):
                self.prepare(name)

    @unittest.skipUnless(sys.platform == "win32", "junctions are a Windows feature")
    def test_linked_folders_are_not_followed(self):
        with isolated_dir("elsewhere") as elsewhere:
            (elsewhere / "ITO-AAAAAA").mkdir()
            (elsewhere / "ITO-AAAAAA" / "ITO-AAAAAA.txt").write_text("x", encoding="utf-8")
            (elsewhere / "it_takes_one_001.log").write_text("x", encoding="utf-8")
            linked = self.root / "linked"
            for link, count in ((self.logs / "puzzle_reports", lambda: len(bug_report.puzzle_reports(self.logs))), (linked, lambda: len(bug_report.sources(linked, self.layout.saves)))):
                subprocess.run(["cmd", "/c", "mklink", "/J", *(str(path).replace("/", "\\") for path in (link, elsewhere))], check=True, capture_output=True, timeout=30)
                try:
                    self.assertEqual(count(), 0)
                finally:
                    os.rmdir(link)


class DescriptionTests(ReportCase):
    def test_it_needs_ten_characters_and_takes_five_hundred(self):
        self.session(1)
        for text, message in (("", "minimum 10"), ("   short \n ", "minimum 10"), ("x" * 501, "maximum 500")):
            with self.assertRaisesRegex(bug_report.ReportError, message):
                self.prepare(description=text)
        for text in ("1234567890", "é" * 500, "linha um\r\nlinha dois\tcom tabulação ✓"):
            self.prepare(description=text)
            self.assertEqual(self.flow().history.draft()["payload"]["description"], text.replace("\r\n", "\n"))


class ContentTests(ReportCase):
    def payload(self, *arguments, **options):
        self.prepare(*arguments, **options)
        return self.flow().history.draft()["payload"]

    def test_the_session_is_described_by_its_own_log(self):
        self.session(1)
        self.write("launcher_window.log", "2027-01-15 04:59:00.1 window 7: opening, mod 0.1.0\n2027-01-15 04:59:01.1 window 7: 2D interface: renderer requested direct3d11, selected direct3d11\n"
                   "2027-01-15 04:59:01.2 window 7: window 1350x850, display scale 1.25 (120 DPI)\n")
        payload = self.payload()
        for name, part in (("mod_version", "0.1.0"), ("game_version", "Version 1.0.0.1 (March 2021)"), ("game_build", "Steam build 26237470"), ("game_profile", "win-2021-02-19"),
                           ("compatibility", "rules 5, patches: total 291, applied 291, variants 5, failed 0"), ("overlay", "426 files"), ("scripts", "prepared 2b6894d56265"),
                           ("start_times", "main menu 16.6 s"), ("settings", '"solo":1'), ("window_state", "the window is in front"), ("character", "Cody"),
                           ("companion", "mode Wait -> Follow"), ("last_events", "[Companion] #00062"), ("outcome", "mod load confirmed"), ("exit_code", "0"),
                           ("dpi", "1.25 (120 DPI)"), ("renderer", "direct3d11"), ("problem_type", "companion"), ("log_file", "it_takes_one_001.log"), ("log_clipped", "no")):
            self.assertIn(part, payload[name], name)
        self.assertEqual(payload["crash"], "")
        self.assertTrue(payload["operating_system"])

    def test_sessions_are_never_mixed(self):
        self.session(1, age=3600, launcher=1, started="2027-01-15 04:00:00")
        self.session(2, launcher=1, started="2027-01-15 05:00:00")
        self.write("launcher_001.log", "\n".join(["2027-01-15 03:59:00 It Takes One launcher, mod 0.1.0", "2027-01-15 04:00:00 ready to start after 1 s, session log it_takes_one_001.log", "2027-01-15 04:00:01 FIRSTGAME",
                                                  "2027-01-15 04:30:00 session it_takes_one_001.log: mod load confirmed", "2027-01-15 04:59:00 BETWEEN",
                                                  "2027-01-15 05:00:00 ready to start after 1 s, session log it_takes_one_002.log", "2027-01-15 05:00:01 SECONDGAME"]))
        self.write("launcher_window.log", "2027-01-15 04:00:05.1 window 7: FIRSTWINDOW\n2027-01-15 05:00:05.1 window 7: SECONDWINDOW\n")
        self.f5("ITO-AAAAAA", 1)
        second = self.payload("it_takes_one_002.log")["log_text"]
        for part in ("SECONDGAME", "BETWEEN", "in session 2", "It Takes One launcher"):
            self.assertIn(part, second)
        for part in ("FIRSTGAME", "in session 1", "FIRSTWINDOW", "ITO-AAAAAA"):
            self.assertNotIn(part, second)
        first = self.payload("it_takes_one_001.log")["log_text"]
        self.assertIn("FIRSTGAME", first)
        self.assertNotIn("SECONDGAME", first)
        with self.assertRaises(bug_report.ReportError):
            self.prepare("it_takes_one_002.log", f5="ITO-AAAAAA")

    def test_a_failed_attempt_brings_the_diagnostics_it_names(self):
        self.write("game_version_001.log", "refused patch: Rice/Example.as\n")
        self.write("game_version_002.log", "another attempt\n")
        self.write("launcher_050.log", "2027-01-15 05:00:00 version diagnostic: game_version_001.log\n2027-01-15 05:00:01 error: Could not install the mod. It has a version nobody recorded.\n")
        self.write("launcher_helper.log", "python could not start\n")
        payload = self.payload("launcher_050.log")
        self.assertIn("refused patch: Rice/Example.as", payload["log_text"])
        self.assertIn("python could not start", payload["log_text"])
        self.assertNotIn("another attempt", payload["log_text"])
        self.assertEqual(payload["problem_type"], "compatibility")

    def test_the_problem_is_named_by_the_logs(self):
        for number, (text, expected) in enumerate((("Administrator permission required. This game is", "startup"), ("Steam installation not found.", "detection"),
                                                   ("Not enough free space: 1 MB needed", "installation"), ("The game was updated.", "compatibility"), ("Preparing scripts stopped", "script_cache")), 1):
            self.write(f"launcher_{number:03d}.log", f"2027-01-15 05:00:00 error: {text}\n", age=-number)
            self.assertEqual(self.payload(f"launcher_{number:03d}.log")["problem_type"], expected, text)
        quiet = "It just does not work."
        for number, (options, expected) in enumerate((({"result": "process not created"}, "startup"), ({"result": "engine start confirmed, mod load not confirmed"}, "black_screen"),
                                                      ({"crash": crash_lines()}, "crash"), ({"extra": "[session] the window had not responded for 40.0 s when the game ended\n"}, "freeze"),
                                                      ({"extra": "[script-compile] Error\n"}, "script_cache"), ({}, "gameplay")), 1):
            self.session(number, age=-10 - number, **options)
            self.assertEqual(self.payload(f"it_takes_one_{number:03d}.log", quiet)["problem_type"], expected, options)

    def test_a_long_log_keeps_its_start_and_its_end_within_the_limit(self):
        self.session(1, extra="".join(f"line {number} é{'x' * 80}\n" for number in range(30_000)))
        self.write("launcher_001.log", "2027-01-15 05:00:00 ready to start, session log it_takes_one_001.log\n" + "2027-01-15 05:00:00 noise\n" * 5000)
        payload = self.payload()
        self.assertLessEqual(len(payload["log_text"].encode()), bug_report.MOST_LOG_BYTES)
        self.assertGreater(len(payload["log_text"].encode()), bug_report.MOST_LOG_BYTES * 0.9)
        self.assertEqual(payload["log_clipped"], "yes")
        for part in ("[session] It Takes One 0.1.0", "line 29999 ", "lines left out", "[session] result: mod load confirmed"):
            self.assertIn(part, payload["log_text"])

    def test_every_field_fits_what_the_service_accepts(self):
        """The limits of both sides are read from both sides."""
        reports = (ROOT / "server/it-takes-one-bug-reports/src/reports.js").read_text(encoding="utf-8")
        served = {name: int(limit) for name, limit in re.findall(r"(\w+): \(msg\) => (?:optionalText|matching)\(msg, '\w+', (?:[^,()]+, )?(\d+)\)", reports)}
        for name, limit in bug_report.LIMITS.items():
            self.assertEqual(served[name], limit, name)
        types = set(re.findall(r"'(\w+)'", re.search(r"PROBLEM_TYPES = \[(.*?)\]", reports, re.S)[1]))
        given = re.findall(r'return "(\w+)"', inspect.getsource(bug_report.problem_type))
        self.assertLessEqual({*given, *(name for name, _words in bug_report.TYPES)}, types)
        self.session(1, extra="[ItTakesOne] [Puzzle] #00070 " + "p" * 3000 + "\n", crash="\n".join(f"[crash] frame {number}: {'f' * 100}" for number in range(200)))
        payload = self.payload()
        for name, limit in bug_report.LIMITS.items():
            self.assertLessEqual(len(payload[name]), limit, name)
            self.assertEqual(payload[name], payload[name].strip())


class DraftTests(ReportCase):
    def test_the_preview_shows_every_field_that_is_sent(self):
        self.session(1, crash=crash_lines())
        self.f5("ITO-AAAAAA", 1)
        self.crash()
        text = self.prepare(f5="ITO-AAAAAA", attach=True)["text"]
        payload = self.flow().history.draft()["payload"]
        self.assertEqual(set(payload) - {"description", "log_text", "dump_file", "dump_bytes"}, set(bug_report.LABELS))
        for name, value in payload.items():
            for line in str(value).split("\n"):
                self.assertIn(line, text, name)

    def test_what_is_sent_is_the_draft_even_when_the_log_grew(self):
        path = self.session(1)
        shown = self.prepare()
        with path.open("a", encoding="utf-8") as handle:
            handle.write("[session] WRITTEN LATER\n")
        self.flow().send(shown["digest"])
        self.assertEqual(bug_report.preview(self.service.filed[0]), shown["text"])
        self.assertNotIn("WRITTEN LATER", str(self.service.filed[0]))

    def test_a_new_description_keeps_the_log_that_was_previewed(self):
        path = self.session(1)
        first = self.prepare()
        path.write_text("[session] REPLACED\n", encoding="utf-8")
        kept = self.prepare(description="Another description of it.", keep=first["digest"])
        self.assertNotIn("REPLACED", kept["text"])
        self.assertIn("Another description of it.", kept["text"])
        self.assertIn("REPLACED", self.prepare(description="Another description of it.")["text"])

    def test_a_draft_that_changed_on_disk_is_not_sent(self):
        self.session(1)
        shown = self.prepare()
        history = self.flow().history
        draft = history.draft()
        draft["payload"]["log_text"] += "\nadded"
        history.keep_draft(draft)
        with self.assertRaisesRegex(bug_report.ReportError, "changed after"):
            self.flow().send(shown["digest"])
        with self.assertRaises(bug_report.ReportError):
            self.flow().send("0" * 64)
        self.assertEqual(self.service.filed, [])

    def test_an_unsent_draft_comes_back_with_the_page(self):
        self.session(1)
        self.prepare()
        self.flow().sources()
        self.assertEqual(self.sent("draft"), [{"description": DESCRIPTION, "log": "it_takes_one_001.log", "f5": "", "dump": 0, "unconfirmed": 0}])


class CommandLineTests(ReportCase):
    def run_program(self, *arguments):
        done = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/launcher_backend.py"), *arguments, "--root", str(self.root)], capture_output=True, encoding="utf-8", timeout=30,
                              stdin=subprocess.DEVNULL)
        return done.returncode, done.stdout.splitlines()

    def test_the_real_program_answers_with_one_line_per_event(self):
        self.session(1)
        code, lines = self.run_program("report-prepare", "--source=it_takes_one_001.log", "--text=--root is\nmy 100% text é")
        self.assertEqual((code, [line.split("\t")[1] for line in lines]), (0, ["prepared", "result"]), lines)
        self.assertIn("--root is%0Amy 100%25 text é", lines[0])
        code, lines = self.run_program("report-prepare", "--source=it_takes_one_404.log", "--text=" + DESCRIPTION)
        self.assertEqual(code, backend.EXIT_FAIL)
        self.assertIn("kind=report", lines[-1])

    def test_an_unexpected_error_still_answers(self):
        with mock.patch.object(backend.report_flow, "ReportFlow", side_effect=RuntimeError("boom")), mock.patch.object(backend, "emit", self._emit), \
                mock.patch.object(sys, "stdout", mock.Mock()):
            self.assertEqual(backend.main(["report-sources", "--root", str(self.root)]), backend.EXIT_FAIL)
        self.assertEqual(self.sent("result")[0]["ok"], 0)


if __name__ == "__main__":
    unittest.main()
