"""The crash report's file: offered only for its session, sent only when asked, whole or not at all."""
import unittest
from unittest import mock

from report_setup import CRASH, ReportCase, crash_lines

import bug_report
import report_flow
from report_service import CHUNK_BYTES, ServiceError


class CrashReportTests(ReportCase):
    def setUp(self):
        super().setUp()
        self.session(1, crash=crash_lines())
        self.path = self.crash()
        self.data = self.path.read_bytes()

    def test_it_is_offered_with_its_name_and_size(self):
        self.flow().sources()
        self.assertEqual((self.sent("log")[0]["crash"], self.sent("log")[0]["dump"], self.sent("log")[0]["dump_size"]), (1, "it_takes_one_001.dmp", bug_report.size_text(len(self.data))))

    def test_it_stays_here_unless_asked_for(self):
        self.submit()
        self.assertEqual((self.service.dumps, "dump_file" in self.service.filed[0]), ({}, False))
        self.assertIn("EXCEPTION_ACCESS_VIOLATION", self.service.filed[0]["crash"])

    def test_it_follows_the_report_in_pieces_and_whole(self):
        ticket = self.submit(attach=True)
        self.assertEqual((self.service.filed[0]["dump_file"], self.service.filed[0]["dump_bytes"]), ("it_takes_one_001.dmp", len(self.data)))
        self.assertEqual(self.service.dumps[ticket], self.data)
        self.assertEqual([call[1] for call in self.service.calls if call[0] == "dump_chunk"], list(range(0, len(self.data), CHUNK_BYTES)))
        self.assertEqual((self.sent("dump"), self.sent("sent")[0]["dump"]), ([{"ok": 1}], 0))
        self.assertEqual(self.path.read_bytes(), self.data)

    def test_the_preview_names_it(self):
        self.assertIn("it_takes_one_001.dmp", self.prepare(attach=True)["text"])
        self.assertNotIn("it_takes_one_001.dmp", self.prepare()["text"])

    def test_a_break_continues_where_the_service_stopped(self):
        self.service.fail["dump_chunk"] = [None, ServiceError("offline", uncertain=True)]
        ticket = self.submit(attach=True)
        self.assertEqual(self.service.dumps[ticket], self.data)
        self.assertEqual([call[0] for call in self.service.calls].count("dump_start"), 2)

    def test_a_file_that_cannot_follow_is_offered_again_and_the_report_stays(self):
        self.service.fail["dump_start"] = [ServiceError("offline", uncertain=True)] * report_flow.UPLOAD_ATTEMPTS
        ticket = self.submit(attach=True)
        self.assertEqual((self.sent("dump")[0]["ok"], self.sent("sent")[0]["dump"]), (0, 1))
        self.flow().retry_dump(ticket)
        self.assertEqual((self.service.dumps[ticket], len(self.service.filed), self.sent("sent")[0]["dump"]), (self.data, 1, 0))
        with self.assertRaises(bug_report.ReportError):
            self.flow().retry_dump(ticket)

    def test_a_refusal_or_a_cancel_is_not_tried_again(self):
        for kind in ("refused", "cancelled"):
            self.service.calls.clear()
            self.service.fail["dump_start"] = [ServiceError(kind, uncertain=kind == "cancelled")]
            self.submit(attach=True, description=f"The game closed by itself, {kind}.")
            self.assertEqual([call[0] for call in self.service.calls].count("dump_start"), 1)

    def test_a_file_changed_after_the_preview_is_not_sent(self):
        for change in (lambda: self.path.write_bytes(self.data[:-1] + b"X"), self.path.unlink):
            digest = self.prepare(attach=True, description=f"The game closed by itself {change}."[:60])["digest"]
            change()
            self.service.dumps.clear()
            self.flow().send(digest)
            self.assertEqual((self.service.dumps, self.sent("dump")[0]["ok"]), ({}, 0))
            self.path.write_bytes(self.data)

    def test_a_service_that_miscounts_is_stopped(self):
        with mock.patch.object(self.service, "dump_chunk", lambda _claim, offset, _data: {"stored": offset}):
            self.submit(attach=True)
        self.assertEqual(self.sent("dump")[0]["ok"], 0)

    def test_only_a_real_dump_of_this_session_is_offered(self):
        other = CRASH.replace("0123", "9999", 1)
        self.crash(other)
        self.session(2)
        self.session(3, crash=crash_lines(other))
        self.flow().sources()
        self.assertEqual({row["name"]: bool(row["dump"]) for row in self.sent("log")}, {"it_takes_one_001.log": True, "it_takes_one_002.log": False, "it_takes_one_003.log": True})
        with self.assertRaises(bug_report.ReportError):
            self.prepare("it_takes_one_002.log", attach=True)
        for content in (b"", b"MDMP", b"not a dump" * 100):
            self.path.write_bytes(content)
            with self.assertRaises(bug_report.ReportError):
                self.prepare(attach=True)
        self.path.write_bytes(self.data)
        with mock.patch.object(bug_report, "LARGEST_DUMP", len(self.data) - 1), self.assertRaises(bug_report.ReportError):
            self.prepare(attach=True)

    def test_a_name_in_the_log_cannot_lead_elsewhere(self):
        outside = self.layout.saves / "Saved" / "UE4Minidump.dmp"
        outside.write_bytes(self.data)
        for folder in ("..", "..\\..\\Saved", "UE4CC-Windows-x\\..\\..", "C:"):
            self.session(1, crash=crash_lines(folder))
            with self.assertRaises(bug_report.ReportError):
                self.prepare(attach=True)


if __name__ == "__main__":
    unittest.main()
