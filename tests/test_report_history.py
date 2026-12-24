"""My reports: what is kept on this PC, how a check changes it, and what survives damage, closing and an unavailable service."""
import json
import multiprocessing
import unittest

from report_setup import CLOCK, ReportCase

import bug_report
import report_history
from report_service import ServiceError


def add_reports(folder, first):
    history = report_history.History(folder)
    for number in range(first, first + 5):
        history.add({"ticket": f"ITB-AAAA{'ABCDEFGHJK'[number]}A", "receipt": f"{number:064x}", "submitted_at": number + 1, "status": "new"}, f"{number:064x}")


class HistoryTests(ReportCase):
    def setUp(self):
        super().setUp()
        self.session(1)

    def test_a_report_is_remembered_after_the_launcher_closes(self):
        ticket = self.submit(description="First line\nsecond line, é ✓")
        self.flow().sources()
        row = self.sent("sent")[0]
        self.assertEqual((row["ticket"], row["description"], row["mod"], row["status"], row["unseen"]), (ticket, "First line\nsecond line, é ✓", "0.1.0", "new", 0))
        self.assertTrue(row["submitted"] and row["updated"] and row["game"])

    def test_receipts_and_keys_are_kept_here_and_never_shown(self):
        ticket = self.submit()
        stored = self.history()["reports"][0]
        self.assertRegex(stored["receipt"], "^[0-9a-f]{64}$")
        for name in ("sources", "refresh"):
            getattr(self.flow(), name)()
            self.assertNotIn(stored["receipt"], str(self.events))
        self.flow().read(ticket)
        self.assertNotIn(stored["receipt"], str(self.events))

    def test_a_status_and_a_reply_are_new_until_they_are_opened(self):
        ticket = self.submit()
        self.flow().refresh()
        self.assertEqual(self.sent("sent")[0]["unseen"], 0)
        self.service.answers[ticket] = {"status": "investigating", "status_updated_at": CLOCK * 1000 + 60_000, "player_message": "Which puzzle?"}
        self.flow().refresh()
        row = self.sent("sent")[0]
        self.assertEqual((row["status_text"], row["message"], row["unseen"], row["new_message"]), ("Investigating", "Which puzzle?", 1, 1))
        self.assertNotEqual(row["updated"], row["submitted"])
        self.flow().seen(ticket)
        self.flow().refresh()
        self.assertEqual((self.sent("sent")[0]["unseen"], self.sent("sent")[0]["new_message"]), (0, 0))

    def test_a_fixed_report_names_the_version(self):
        ticket = self.submit()
        self.service.answers[ticket] = {"status": "fixed", "status_updated_at": 5, "fixed_version": "0.2.0", "player_message": "Thank you."}
        self.flow().refresh()
        self.assertEqual((self.sent("sent")[0]["status_text"], self.sent("sent")[0]["fixed"]), ("Fixed", "0.2.0"))

    def test_an_unavailable_service_keeps_what_was_known(self):
        ticket = self.submit()
        self.service.answers[ticket] = {"status": "investigating"}
        self.flow().refresh()
        before = self.history()
        self.service.fail["statuses"] = [ServiceError("offline", uncertain=True)]
        with self.assertRaises(ServiceError):
            self.flow().refresh()
        self.assertEqual(self.history(), before)

    def test_a_report_removed_online_stays_here_marked(self):
        ticket = self.submit()
        self.service.answers[ticket] = None
        self.flow().refresh()
        self.assertEqual((self.sent("sent")[0]["unavailable"], self.sent("sent")[0]["status"]), (1, "new"))
        del self.service.answers[ticket]
        self.flow().refresh()
        self.assertEqual(self.sent("sent")[0]["unavailable"], 0)

    def test_what_was_sent_is_read_from_the_service(self):
        ticket = self.submit()
        self.flow().read(ticket)
        self.assertEqual(self.sent("content")[0]["text"], bug_report.preview(self.service.filed[0]))

    def test_removing_a_report_touches_only_that_one(self):
        first = self.submit()
        self.session(2)
        second = self.submit("it_takes_one_002.log")
        self.flow().forget(first)
        self.assertEqual([row["ticket"] for row in self.history()["reports"]], [second])
        for unknown in (first, "", "../x", "ITB-ZZZZZZ"):
            with self.assertRaises(bug_report.ReportError):
                self.flow().forget(unknown)

    def test_a_check_with_nothing_sent_asks_nothing(self):
        self.flow().refresh()
        self.assertEqual(self.service.calls, [])

    def test_a_damaged_list_is_set_aside(self):
        self.submit()
        path = self.flow().history.path
        for number, content in enumerate(('{"reports": [', '[]', '{"reports": 5}'), 1):
            path.write_text(content, encoding="utf-8")
            self.assertEqual(self.history()["reports"], [])
            self.assertEqual(path.with_name(f"{path.name}.damaged{number}").read_text(encoding="utf-8"), content)

    def test_rows_that_cannot_be_reports_are_left_out(self):
        ticket = self.submit()
        path = self.flow().history.path
        data = json.loads(path.read_text(encoding="utf-8"))
        data["reports"] += [{}, 5, {"ticket": "ITB-AAAAAB"}, {**data["reports"][0], "ticket": "../../x"}]
        data["reports"][0].update(status="unheard", unseen="yes", submitted_at="5", dump={"folder": 5})
        data["unconfirmed"] = [5, {"keys": {}}, {"keys": {"request_key": "x", "receipt": "y"}, "report": {}}]
        path.write_text(json.dumps(data), encoding="utf-8")
        read = self.history()
        self.assertEqual([row["ticket"] for row in read["reports"]], [ticket])
        self.assertEqual((read["reports"][0]["status"], read["reports"][0]["submitted_at"], read["reports"][0]["dump"], read["unconfirmed"]), ("new", 0, None, []))
        self.flow().sources()

    def test_the_newest_fifty_are_kept(self):
        history = self.flow().history
        for number in range(report_history.MOST_REPORTS + 3):
            history.add({"ticket": f"ITB-AA{'ABCDEFGHJK'[number // 10]}{'ABCDEFGHJK'[number % 10]}AA", "receipt": "a" * 64, "submitted_at": number + 1, "status": "new"}, "b" * 64)
        kept = [row["submitted_at"] for row in self.history()["reports"]]
        self.assertEqual(kept, list(range(report_history.MOST_REPORTS + 3, 3, -1)))

    def test_two_launchers_do_not_lose_each_others_reports(self):
        context = multiprocessing.get_context("spawn")
        workers = [context.Process(target=add_reports, args=(self.layout.user, first)) for first in (0, 5)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(20)
            self.assertEqual(worker.exitcode, 0)
        self.assertEqual(len(self.history()["reports"]), 10)

    def test_the_launchers_number_stays_the_same_and_says_nothing(self):
        first = self.flow().history.client_id()
        self.assertEqual(first, self.flow().history.client_id())
        self.assertRegex(first, "^[0-9a-f]{64}$")
        self.flow().history.client_path.write_text("damaged", encoding="ascii")
        self.assertNotEqual(first, self.flow().history.client_id())


if __name__ == "__main__":
    unittest.main()
