"""The player's answer to a correction that waits for a test: Yes, fixed or No, still happening."""
import unittest

from report_setup import CLOCK, ReportCase

import bug_report
from report_service import ServiceError


class FeedbackTests(ReportCase):
    def setUp(self):
        super().setUp()
        self.session(1)
        self.ticket = self.submit()
        self.ask()

    def ask(self, revision=CLOCK * 1000 + 60_000, given="pending"):
        self.service.answers[self.ticket] = {"status": "awaiting_player_test", "status_updated_at": revision, "fixed_version": "0.2.0", "player_message": "Please test.",
                                             "test_feedback": given}
        self.flow().refresh()

    def test_the_question_appears_with_the_status(self):
        row = self.sent("sent")[0]
        self.assertEqual((row["status_text"], row["feedback"], row["unseen"]), ("Awaiting your test", "pending", 1))

    def test_an_answer_goes_with_the_status_it_answers_and_is_kept(self):
        for answer in ("fixed", "not_fixed"):
            with self.subTest(answer=answer):
                self.flow().feedback(self.ticket, answer)
                self.assertEqual(self.service.calls[-1][:4], ("feedback", self.ticket, CLOCK * 1000 + 60_000, answer))
                self.assertIn("26237470", self.service.calls[-1][4])
                self.flow().sources()
                self.assertEqual((self.sent("sent")[0]["feedback"], self.sent("sent")[0]["unseen"]), (answer, 0))

    def test_an_answer_that_was_not_taken_is_not_shown_as_given(self):
        for kind in ("offline", "stale_request", "not_found"):
            self.service.fail["feedback"] = [ServiceError(kind)]
            with self.assertRaises(ServiceError):
                self.flow().feedback(self.ticket, "fixed")
            self.assertEqual(self.history()["reports"][0]["feedback"], "pending")

    def test_a_new_request_asks_again(self):
        self.flow().feedback(self.ticket, "not_fixed")
        self.flow().seen(self.ticket)
        self.ask(CLOCK * 1000 + 120_000)
        self.assertEqual((self.sent("sent")[0]["feedback"], self.sent("sent")[0]["unseen"]), ("pending", 1))

    def test_the_answer_of_an_older_status_is_not_shown_for_the_next(self):
        self.flow().feedback(self.ticket, "fixed")
        self.service.answers[self.ticket] = {"status": "fixed", "status_updated_at": CLOCK * 1000 + 180_000, "test_feedback": ""}
        self.flow().refresh()
        self.assertEqual(self.sent("sent")[0]["feedback"], "")

    def test_only_the_two_answers_and_the_reports_of_this_pc(self):
        for ticket, answer in ((self.ticket, "maybe"), (self.ticket, ""), ("ITB-ZZZZZZ", "fixed")):
            with self.assertRaises(bug_report.ReportError):
                self.flow().feedback(ticket, answer)


if __name__ == "__main__":
    unittest.main()
