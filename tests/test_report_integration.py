"""The whole way with the real programs: the launcher's backend sends synthetic reports to the service on this PC, the dashboard answers, and
nothing is lost when either side restarts."""
import os
import subprocess
import sys
import unittest
import unittest.mock

from helpers import ROOT, isolated_dir
from report_setup import CRASH, DESCRIPTION, ReportCase, crash_lines
from worker_setup import HIDDEN, LocalWorker

import report_service


def parse(line):
    event, *fields = line.removeprefix("@ito\t").split("\t")
    values = {}
    for field in fields:
        key, _, value = field.partition("=")
        for code, char in (("%0A", "\n"), ("%0D", "\r"), ("%09", "\t"), ("%25", "%")):
            value = value.replace(code, char)
        values[key] = value
    return event, values


class IntegrationTests(ReportCase):
    def setUp(self):
        super().setUp()
        directory = isolated_dir("worker")
        self.database = directory.__enter__() / "reports.sqlite"
        self.addCleanup(directory.__exit__, None, None, None)
        self.start_worker()
        self.addCleanup(lambda: self.worker.stop())

    def start_worker(self):
        self.worker = LocalWorker(self.database)

    def run_backend(self, *arguments, url=None, ok=True):
        """One command of the real program, as the window starts it."""
        self.events.clear()
        environment = {**os.environ, report_service.OVERRIDE: url or self.worker.url}
        done = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools/launcher_backend.py"), *arguments, "--root", str(self.root)], env=environment, capture_output=True,
                              text=True, encoding="utf-8", timeout=30, stdin=subprocess.DEVNULL, **HIDDEN)
        self.events.extend(parse(line) for line in done.stdout.splitlines() if line.startswith("@ito\t"))
        self.assertEqual(self.sent("result")[-1]["ok"], str(int(ok)), done.stdout + done.stderr)
        return done

    def send(self, name="it_takes_one_001.log", description=DESCRIPTION, *options):
        self.run_backend("report-prepare", f"--source={name}", f"--text={description}", *options)
        prepared = self.sent("prepared")[0]
        self.run_backend("report-send", f"--digest={prepared['digest']}")
        return self.sent("filed")[0]["ticket"], prepared["text"]

    def test_from_the_launcher_to_the_dashboard_and_back(self):
        self.session(1, crash=crash_lines())
        self.f5("ITO-ABCDEF", 1)
        data = self.crash().read_bytes()
        description = "A caixa de fusíveis não liga ✓\nsecond line 100%"
        ticket, preview = self.send("it_takes_one_001.log", description, "--f5=ITO-ABCDEF", "--dump")
        self.assertEqual(self.sent("dump"), [{"ok": "1"}])

        status, listed = self.worker.admin("/api/reports")
        self.assertEqual((status, [row["ticket"] for row in listed["reports"]]), (200, [ticket]))
        stored = self.worker.admin(f"/api/reports/{ticket}")[1]
        self.assertEqual((stored["description"], stored["f5_report"], stored["chapter"], stored["log_file"]), (description, "ITO-ABCDEF", "The Shed", "it_takes_one_001.log"))
        self.assertIn(stored["log_text"], preview)
        self.assertNotIn("Mariana", str(stored))
        self.assertEqual(self.worker.admin(f"/api/reports/{ticket}/dump"), (200, data))
        self.run_backend("report-read", f"--ticket={ticket}")
        self.assertIn(stored["log_text"], self.sent("content")[0]["text"])

        change = {"status": "awaiting_player_test", "fixed_version": "", "player_message": "Please try 0.2.0."}
        self.assertEqual(self.worker.admin(f"/api/reports/{ticket}/status", "POST", change)[0], 200)
        self.run_backend("report-refresh")
        row = self.sent("sent")[0]
        self.assertEqual((row["status_text"], row["message"], row["feedback"], row["unseen"], row["new_message"]), ("Awaiting your test", "Please try 0.2.0.", "pending", "1", "1"))
        self.run_backend("report-feedback", f"--ticket={ticket}", "--answer=not_fixed")
        self.assertEqual(self.worker.admin(f"/api/reports/{ticket}")[1]["player_feedback"], "not_fixed")

        self.worker.stop()
        self.start_worker()
        self.assertEqual(self.worker.admin(f"/api/reports/{ticket}")[1]["player_feedback"], "not_fixed")
        self.run_backend("report-refresh")
        self.assertEqual((self.sent("sent")[0]["ticket"], self.sent("sent")[0]["feedback"]), (ticket, "not_fixed"))

        self.assertEqual(self.worker.admin(f"/api/reports/{ticket}", "DELETE")[0], 200)
        for part in ("", "/log", "/dump"):
            self.assertEqual(self.worker.admin(f"/api/reports/{ticket}{part}")[0], 404)
        self.assertEqual(self.worker.admin("/api/reports")[1]["reports"], [])
        self.run_backend("report-refresh")
        self.assertEqual((self.sent("sent")[0]["ticket"], self.sent("sent")[0]["unavailable"]), (ticket, "1"))
        self.run_backend("report-read", f"--ticket={ticket}", ok=False)
        self.assertEqual(self.sent("result")[0]["kind"], "not_found")

    def test_an_outage_keeps_the_report_until_it_is_sent_once(self):
        self.session(1)
        self.run_backend("report-prepare", "--source=it_takes_one_001.log", f"--text={DESCRIPTION}")
        digest = self.sent("prepared")[0]["digest"]
        address = self.worker.url
        self.worker.stop()
        self.run_backend("report-send", f"--digest={digest}", url=address, ok=False)
        self.assertEqual(self.sent("result")[0]["kind"], "offline")
        self.run_backend("report-sources", url=address)
        self.assertEqual((self.sent("draft")[0]["description"], self.sent("draft")[0]["log"]), (DESCRIPTION, "it_takes_one_001.log"))
        self.start_worker()
        self.run_backend("report-send", f"--digest={digest}")
        self.assertEqual(len(self.worker.admin("/api/reports")[1]["reports"]), 1)
        self.run_backend("report-send", f"--digest={digest}", ok=False)
        self.assertEqual(len(self.worker.admin("/api/reports")[1]["reports"]), 1)

    def test_the_hourly_limit_is_told_and_the_report_kept(self):
        self.session(1)
        for number in range(2):
            self.send(description=f"{DESCRIPTION} Report {number}.")
        self.run_backend("report-prepare", "--source=it_takes_one_001.log", f"--text={DESCRIPTION}")
        self.run_backend("report-send", f"--digest={self.sent('prepared')[0]['digest']}", ok=False)
        self.assertEqual((self.sent("result")[0]["kind"], self.sent("result")[0]["message"]), ("report_hourly_limit", report_service.MESSAGES["report_hourly_limit"]))
        self.assertEqual(self.flow().history.draft()["payload"]["description"], DESCRIPTION)

    def test_another_launcher_cannot_open_a_report(self):
        self.session(1)
        ticket, _preview = self.send()
        own = self.flow().history.read()["reports"][0]
        with unittest.mock.patch.object(report_service, "ENDPOINT", self.worker.url):
            service = report_service.Service()
            stranger = {"ticket": ticket, "receipt": "f" * 64}
            self.assertEqual(service.read({"ticket": ticket, "receipt": own["receipt"]})["description"], DESCRIPTION)
            for work in (lambda: service.read(stranger), lambda: service.feedback(stranger, own["submitted_at"], "fixed", ""), lambda: service.dump_start(stranger)):
                with self.assertRaises(report_service.ServiceError) as raised:
                    work()
                self.assertEqual(raised.exception.kind, "not_found")
            self.assertEqual(service.statuses([stranger]), {})

    def test_the_dashboard_needs_the_token(self):
        for token in ("", "wrong-token-of-enough-length"):
            for path in ("/api/reports", "/api/stats"):
                self.assertEqual(self.worker.admin(path, token=token)[0], 401)

    def test_an_unknown_crash_folder_is_never_sent(self):
        self.session(1, crash=crash_lines(CRASH.replace("0123", "7777", 1)))
        self.run_backend("report-prepare", "--source=it_takes_one_001.log", f"--text={DESCRIPTION}", "--dump", ok=False)
        self.assertEqual(self.worker.admin("/api/reports")[1]["reports"], [])


if __name__ == "__main__":
    unittest.main()
