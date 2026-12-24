"""The gameplay reports made with F5 in a bug report: named by place, tied to their own session, and only sent when chosen."""
import unittest

from report_setup import ReportCase

import bug_report


class GameplayReportTests(ReportCase):
    def setUp(self):
        super().setUp()
        self.session(1, age=100)
        self.session(2)
        self.f5("ITO-AAAAAA", 1, age=110)
        self.f5("ITO-BBBBBB", 2, age=20, chapter="The Tree", checkpoint="Wasp nest")
        self.f5("ITO-CCCCCC", 2, age=10, checkpoint="")

    def test_the_page_names_each_one_by_its_place_newest_first(self):
        self.flow().sources()
        self.assertEqual([(row["id"], row["session"], row["chapter"], row["checkpoint"]) for row in self.sent("f5")],
                         [("ITO-CCCCCC", "it_takes_one_002.log", "The Shed", "Vacuum"), ("ITO-BBBBBB", "it_takes_one_002.log", "The Tree", "Wasp nest"),
                          ("ITO-AAAAAA", "it_takes_one_001.log", "The Shed", "Fuse boxes")])

    def test_the_chosen_one_is_in_the_report_and_no_other(self):
        self.submit("it_takes_one_002.log", f5="ITO-BBBBBB")
        payload = self.service.filed[0]
        self.assertEqual((payload["f5_report"], payload["chapter"], payload["checkpoint"]), ("ITO-BBBBBB", "The Tree", "Wasp nest"))
        self.assertIn("facts of ITO-BBBBBB", payload["log_text"])
        for other in ("ITO-AAAAAA", "ITO-CCCCCC"):
            self.assertNotIn(f"facts of {other}", payload["log_text"])

    def test_none_is_sent_unless_it_was_chosen(self):
        self.submit("it_takes_one_002.log")
        self.assertEqual(self.service.filed[0]["f5_report"], "")
        self.assertNotIn("facts of", self.service.filed[0]["log_text"])

    def test_one_of_another_session_or_unknown_is_refused(self):
        for name in ("ITO-AAAAAA", "ITO-ZZZZZZ", "..\\ITO-BBBBBB"):
            with self.assertRaises(bug_report.ReportError):
                self.prepare("it_takes_one_002.log", f5=name)

    def test_one_without_its_session_log_is_not_offered(self):
        self.f5("ITO-DDDDDD", 9)
        self.flow().sources()
        self.assertNotIn("ITO-DDDDDD", str(self.sent("f5")))

    def test_a_report_with_a_damaged_description_file_still_works(self):
        folder = self.logs / "puzzle_reports" / "ITO-CCCCCC"
        for content in ("{", "[]", '{"context": 5}'):
            (folder / "ITO-CCCCCC.json").write_text(content, encoding="utf-8")
            self.flow().sources()
            self.assertEqual(self.sent("f5")[0]["id"], "ITO-CCCCCC")
            self.assertIn("facts of ITO-CCCCCC", self.prepare("it_takes_one_002.log", f5="ITO-CCCCCC")["text"])

    def test_choosing_another_one_changes_the_draft(self):
        first = self.prepare("it_takes_one_002.log", f5="ITO-BBBBBB")["digest"]
        second = self.prepare("it_takes_one_002.log", f5="ITO-CCCCCC", keep=first)
        self.assertIn("facts of ITO-CCCCCC", second["text"])
        self.assertNotIn("facts of ITO-BBBBBB", second["text"])

    def test_the_files_of_the_game_stay_as_they_were(self):
        folder = self.logs / "puzzle_reports"
        before = {path: path.read_bytes() for path in folder.rglob("*") if path.is_file()}
        self.submit("it_takes_one_002.log", f5="ITO-BBBBBB")
        self.assertEqual(before, {path: path.read_bytes() for path in folder.rglob("*") if path.is_file()})


if __name__ == "__main__":
    unittest.main()
