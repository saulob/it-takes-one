"""Sending a report: the requests, every failure the player can meet, no report sent twice, and what stays when sending fails."""
import http.server
import json
import threading
import time
import unittest
from unittest import mock

from report_setup import DESCRIPTION, ReportCase

import bug_report
import launcher_backend as backend
import report_http
import report_service
from report_service import Service, ServiceError

KEYS = {"client_id": "a" * 64, "request_key": "b" * 64, "receipt": "c" * 64}
CLAIM = {"ticket": "ITB-AAAAAA", "receipt": "c" * 64}


class Answering:
    """A web server on this PC that gives one prepared answer and keeps the requests."""

    def __init__(self, status=201, body=b'{"ticket":"ITB-AAAAAA","submitted_at":5}', wait=0.0, headers=(), cut=False):
        self.requests, self.release = [], threading.Event()
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                content = self.rfile.read(int(self.headers["Content-Length"]))
                outer.requests.append((self.path, dict(self.headers), content))
                if wait:
                    outer.release.wait(wait)
                try:
                    self.send_response(status)
                    for name, value in headers:
                        self.send_header(name, value)
                    self.send_header("Content-Length", str(len(body) + (50 if cut else 0)))
                    self.end_headers()
                    self.wfile.write(body)
                except OSError:
                    pass

            def log_message(self, *_arguments):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True

    def __enter__(self):
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.patch = mock.patch.object(report_service, "ENDPOINT", f"http://127.0.0.1:{self.server.server_port}")
        self.patch.start()
        return self

    def __exit__(self, *_exc):
        self.release.set()
        self.patch.stop()
        self.server.shutdown()
        self.server.server_close()


class RequestTests(unittest.TestCase):
    def failure(self, work, **answer):
        with Answering(**answer), self.assertRaises(ServiceError) as raised:
            work(Service())
        return raised.exception

    def test_a_report_leaves_as_json_with_its_keys_and_nothing_about_the_pc(self):
        payload = {"description": "Descrição com é ✓", "log_text": "a\nb"}
        with Answering() as server:
            self.assertEqual(Service().file(payload, KEYS)["ticket"], "ITB-AAAAAA")
        path, headers, body = server.requests[0]
        self.assertEqual((path, json.loads(body)), ("/v1/reports", {**payload, **KEYS}))
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertLessEqual({name.lower() for name in headers}, {"host", "user-agent", "accept", "content-type", "content-length", "connection", "accept-encoding"})
        self.assertRegex(headers["User-Agent"], r"^it-takes-one-launcher/[\d.]+$")

    def test_each_refusal_has_its_own_message(self):
        for status, code, kind, uncertain in ((400, "bad_request", "refused", False), (401, "", "refused", False), (403, "origin_not_allowed", "refused", False), (404, "not_found", "not_found", False),
                                              (413, "too_large", "too_large", False), (429, "report_hourly_limit", "report_hourly_limit", False), (429, "report_daily_limit", "report_daily_limit", False),
                                              (429, "", "limit", False), (500, "x", "unavailable", True), (502, "unavailable", "unavailable", True), (503, "x", "unavailable", True)):
            error = self.failure(lambda service: service.file({}, KEYS), status=status, body=json.dumps({"error": code}).encode())
            self.assertEqual((error.kind, error.uncertain), (kind, uncertain), (status, code))
            self.assertTrue(error.message.endswith("."))

    def test_answers_that_make_no_sense_are_not_success(self):
        for body in (b"", b"<html>blocked</html>", b"[]", b'{"ticket":"X"}', b'{"ticket":"ITB-AAAAAA"}', b'{"ticket":"ITB-AAAAAA","submitted_at":"5"}'):
            error = self.failure(lambda service: service.file({}, KEYS), body=body)
            self.assertEqual((error.kind, error.uncertain), ("invalid", True), body)
        self.assertEqual(self.failure(lambda service: service.file({}, KEYS), status=503, body=b"<html>").kind, "unavailable")
        self.assertEqual(self.failure(lambda service: service.statuses([CLAIM]), status=200, body=b'{"reports":[{"status":"odd"}]}').kind, "invalid")

    def test_a_redirect_is_not_followed(self):
        with Answering() as other:
            target = f"http://127.0.0.1:{other.server.server_port}/v1/reports"
            self.failure(lambda service: service.file({}, KEYS), status=307, body=b"{}", headers=[("Location", target)])
            self.assertEqual(other.requests, [])

    def test_no_connection_a_cut_answer_and_a_huge_one(self):
        with mock.patch.object(report_service, "ENDPOINT", "http://127.0.0.1:9"), self.assertRaises(ServiceError) as raised:
            Service().file({}, KEYS)
        self.assertEqual((raised.exception.kind, raised.exception.uncertain), ("offline", True))
        self.assertIn(self.failure(lambda service: service.file({}, KEYS), body=b'{"ticket":"ITB-AA', cut=True).kind, ("offline", "invalid"))
        self.assertEqual(self.failure(lambda service: service.file({}, KEYS), body=b" " * (report_http.MOST_REPLY_BYTES + 1)).kind, "offline")

    def test_a_service_that_does_not_answer_is_left(self):
        with mock.patch.object(report_http, "RECEIVE_SECONDS", 1):
            began = time.monotonic()
            error = self.failure(lambda service: service.file({}, KEYS), wait=8)
        self.assertEqual((error.kind, error.uncertain), ("timeout", True))
        self.assertLess(time.monotonic() - began, 6)

    def test_cancelling_ends_a_request_that_waits(self):
        cancel = report_http.Cancel()
        with Answering(wait=8):
            timer = threading.Timer(0.5, cancel)
            timer.start()
            began = time.monotonic()
            with self.assertRaises(ServiceError) as raised:
                Service(cancel).file({}, KEYS)
            timer.join()
        self.assertEqual((raised.exception.kind, raised.exception.uncertain), ("cancelled", True))
        self.assertLess(time.monotonic() - began, 5)
        with self.assertRaises(ServiceError):
            Service(cancel).file({}, KEYS)

    def test_the_address_is_the_projects_own_and_can_only_be_replaced_by_this_pc(self):
        self.assertEqual(report_service.endpoint({}), "https://it-takes-one-bug-report.saulobenigno.workers.dev")
        self.assertEqual(report_service.endpoint({report_service.OVERRIDE: "http://127.0.0.1:8787/"}), "http://127.0.0.1:8787")
        for address in ("https://elsewhere.example", "http://elsewhere.example", "http://127.0.0.1.example:80", "http://127.0.0.1/x", "file:///c:/x"):
            with self.assertRaises(ValueError):
                report_service.endpoint({report_service.OVERRIDE: address})


class SendingTests(ReportCase):
    def attempt(self, digest):
        with self.assertRaises(ServiceError) as raised:
            self.flow().send(digest)
        return raised.exception

    def test_a_report_that_arrived_is_in_the_list_with_its_id(self):
        self.session(1)
        ticket = self.submit()
        self.assertEqual([event for event, _values in self.events if event != "sent"], ["sending", "filed"])
        row = self.sent("sent")[0]
        self.assertEqual((row["ticket"], row["description"], row["status_text"], row["log"]), (ticket, DESCRIPTION, "New", "it_takes_one_001.log"))
        self.assertIsNone(self.flow().history.draft())

    def test_a_lost_answer_does_not_make_a_second_report(self):
        self.session(1)
        digest = self.prepare()["digest"]
        self.service.lost = True
        self.assertTrue(self.attempt(digest).uncertain)
        self.assertEqual(self.history()["reports"], [])
        self.flow().send(digest)
        self.assertEqual((len(self.service.filed), len(self.history()["reports"]), self.history()["unconfirmed"]), (1, 1, []))

    def test_commands_about_one_report_answer_the_whole_list(self):
        self.session(1)
        self.session(2)
        first = self.submit("it_takes_one_001.log")
        second = self.submit("it_takes_one_002.log")
        self.flow().seen(first)
        self.assertEqual({row["ticket"] for row in self.sent("sent")}, {first, second})
        self.flow().forget(first)
        self.assertEqual([row["ticket"] for row in self.sent("sent")], [second])

    def test_after_a_lost_answer_an_edited_report_is_not_sent_again(self):
        self.session(1)
        digest = self.prepare()["digest"]
        self.service.lost = True
        self.attempt(digest)
        self.flow().send(self.prepare(description="Written again, differently.", keep=digest)["digest"])
        self.assertEqual(len(self.service.filed), 1)
        self.assertIn("already arrived", self.sent("note")[0]["text"])
        self.assertEqual(self.history()["reports"][0]["description"], DESCRIPTION)

    def test_a_failure_before_arriving_can_be_edited_and_sent_once(self):
        self.session(1)
        self.service.fail["file"] = [ServiceError("offline", uncertain=True)]
        self.attempt(digest := self.prepare()["digest"])
        self.flow().send(self.prepare(description="Written again, differently.", keep=digest)["digest"])
        self.assertEqual([report["description"] for report in self.service.filed], ["Written again, differently."])
        self.assertEqual((len(self.history()["reports"]), self.history()["unconfirmed"]), (1, []))

    def test_a_report_of_another_log_is_sent_although_an_earlier_one_was_found(self):
        self.session(1)
        self.session(2)
        self.service.lost = True
        self.attempt(self.prepare("it_takes_one_001.log")["digest"])
        self.submit("it_takes_one_002.log")
        self.assertEqual({report["log_file"] for report in self.history()["reports"]}, {"it_takes_one_001.log", "it_takes_one_002.log"})

    def test_an_older_report_found_on_the_way_is_not_taken_for_this_one(self):
        self.session(1)
        self.session(2)
        self.service.lost = True
        self.attempt(self.prepare("it_takes_one_001.log")["digest"])
        digest = self.prepare("it_takes_one_002.log")["digest"]
        self.service.fail["file"] = [ServiceError("offline", uncertain=True)]
        self.attempt(digest)
        self.assertEqual(self.sent("filed"), [])
        self.assertEqual([report["log_file"] for report in self.history()["reports"]], ["it_takes_one_001.log"])

    def test_a_launcher_that_was_killed_finds_its_report_on_the_next_check(self):
        self.session(1)
        self.service.lost = True
        self.attempt(self.prepare()["digest"])
        self.flow().refresh()
        self.assertEqual([row["ticket"] for row in self.sent("sent")], ["ITB-AAAAAA"])
        self.assertIsNone(self.flow().history.draft())

    def test_a_refusal_keeps_the_draft_and_promises_nothing(self):
        self.session(1)
        self.service.fail["file"] = [ServiceError("report_hourly_limit")]
        self.attempt(digest := self.prepare()["digest"])
        self.assertEqual(self.history(), {"version": 1, "reports": [], "unconfirmed": []})
        self.assertEqual(self.flow().history.draft()["digest"], digest)

    def test_two_sendings_at_once_are_one(self):
        self.session(1)
        digest = self.prepare()["digest"]
        with self.flow().history.sending, self.assertRaises(BlockingIOError):
            self.flow().send(digest)
        self.flow().send(digest)
        with self.assertRaises(bug_report.ReportError):
            self.flow().send(digest)
        self.assertEqual(len(self.service.filed), 1)

    def test_a_check_leaves_a_report_being_sent_alone(self):
        self.session(1)
        self.service.fail["file"] = [ServiceError("timeout", uncertain=True)]
        self.attempt(self.prepare()["digest"])
        with self.flow().history.sending:
            self.flow().refresh()
        self.assertEqual(len(self.history()["unconfirmed"]), 1)

    def test_the_command_tells_the_window_what_failed(self):
        self.session(1)
        digest = self.prepare()["digest"]

        def command():
            with mock.patch.object(backend, "emit", self._emit), mock.patch.object(backend.sys, "stdout", mock.Mock()), mock.patch.object(backend, "watch_cancel"):
                return backend.main(["report-send", f"--digest={digest}", "--root", str(self.root)])

        self.assertEqual(command(), backend.EXIT_FAIL)
        self.assertEqual((self.sent("result")[0]["kind"], self.sent("result")[0]["message"]), ("offline", report_service.MESSAGES["offline"]))
        with self.flow().history.sending:
            command()
            self.assertEqual(self.sent("result")[-1]["kind"], "busy")


if __name__ == "__main__":
    unittest.main()
