"""The steps of the Bug Report page: list the logs, make the draft the player previews, send exactly that draft, and follow the reports sent.

A draft is written down when it is made. Sending never reads a log again: what leaves is what the draft holds, checked by its digest. Before a
request leaves, its keys are written down too, so a report that arrived without its answer is found again instead of being sent twice.
"""
from __future__ import annotations

import hashlib
import os
import secrets
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bug_report  # noqa: E402
import report_http  # noqa: E402
from bug_report import ReportError  # noqa: E402
from common import MOD_VERSION  # noqa: E402
from report_history import History, claim, local_time  # noqa: E402
from report_privacy import Scrubber  # noqa: E402
from report_service import AWAITING_TEST, CHUNK_BYTES, STATUSES, TICKET, Service, ServiceError  # noqa: E402

UPLOAD_ATTEMPTS = 3
RETRY_SECONDS = 1.0
ANSWERS = ("fixed", "not_fixed")
READ_FIELDS = tuple(bug_report.LABELS)


class ReportFlow:
    """`state` is what is installed, or None; `games` the known folders of the game."""

    def __init__(self, layout, emit, state: dict | None = None, games=(), playing: bool = False, cancel: report_http.Cancel | None = None, service=None):
        self.logs, self.saves, self.root = layout.logs, layout.saves, layout.root
        self.emit, self.state, self.playing, self.cancel = emit, state, playing, cancel
        self.history = History(layout.user)
        self.scrubber = Scrubber(layout.root, games=games)
        self._service = service

    @property
    def service(self) -> Service:
        if self._service is None:
            self._service = Service(self.cancel)
        return self._service

    # The page's lists

    def sources(self, window_pid: int = 0) -> None:
        opened = bug_report.opened_at(self.logs, window_pid) if window_pid else None
        found = bug_report.sources(self.logs, self.saves, self.playing, opened)
        for source in found:
            self.emit("log", name=source.path.name, written=bug_report.written(source.path), size=bug_report.size_text(source.path.stat().st_size), marker=source.marker,
                      game=int(source.game), crash=int(source.crash), dump=f"{source.path.stem}.dmp" if source.dump else "",
                      dump_size=bug_report.size_text(source.dump.bytes) if source.dump else "")
        listed = {source.path.name for source in found}
        for report in bug_report.puzzle_reports(self.logs):
            if report.session in listed:
                self.emit("f5", id=report.id, session=report.session, written=bug_report.written(report.folder / f"{report.id}.txt"),
                          chapter=self.scrubber.line(report.fact("chapter")), checkpoint=self.scrubber.line(report.fact("checkpoint") or report.fact("section")))
        data = self.history.read()
        self.show(data)
        if (draft := self.history.draft()) is not None:
            payload = draft["payload"]
            self.emit("draft", description=payload.get("description", ""), log=payload.get("log_file", ""), f5=payload.get("f5_report", ""),
                      dump=int("dump_file" in payload), unconfirmed=int(any(row["keys"] == draft.get("keys") for row in data["unconfirmed"])))

    def show(self, data: dict) -> None:
        for report in data["reports"]:
            self.emit("sent", ticket=report["ticket"], submitted=local_time(report["submitted_at"]), updated=local_time(report["updated_at"]), description=report["description"],
                      log=report["log_file"], mod=report["mod_version"], game=report["game_version"], f5=report["f5_report"], status=report["status"],
                      status_text=STATUSES[report["status"]], fixed=report["fixed_version"], message=report["player_message"], feedback=report["feedback"],
                      unseen=int(report["unseen"]), new_message=int(report["message_unseen"]), unavailable=int(report["unavailable"]), dump=int(report["dump"] is not None))

    # One report

    def _source(self, name: str) -> bug_report.Source:
        source = next((source for source in bug_report.sources(self.logs, self.saves, self.playing) if source.path.name == name), None)
        if source is None:
            raise ReportError("This log is not available any more. Choose another one.")
        return source

    def prepare(self, name: str, description: str, f5: str = "", attach: bool = False, keep: str = "") -> None:
        """`keep` names the draft whose log is used again, when only the description or the attachment changed."""
        bug_report.check_description(description)
        before = self.history.draft()
        source = self._source(name)
        report = next((report for report in bug_report.puzzle_reports(self.logs) if report.id == f5 and report.session == name), None)
        if f5 and report is None:
            raise ReportError("This gameplay report is not available any more. Choose another one.")
        if attach and source.dump is None:
            raise ReportError("The crash report of this session is not available any more.")
        same = before is not None and keep and before.get("digest") == keep and (before["payload"].get("log_file"), before["payload"].get("f5_report")) == (name, f5)
        if same:
            payload = {field: value for field, value in before["payload"].items() if field not in ("dump_file", "dump_bytes")}
            payload["description"] = bug_report.describe(self.scrubber, description)
            if attach:
                payload.update(dump_file=f"{source.path.stem}.dmp", dump_bytes=source.dump.bytes)
        else:
            payload = bug_report.package(self.logs, self.saves, self.scrubber, source, report, description, self.state, attach)
        digest = bug_report.digest(payload)
        if before is None or before.get("digest") != digest:
            dump = {"folder": source.dump.folder, "bytes": source.dump.bytes, "sha256": self._dump_hash(source.dump.folder)} if attach else None
            self.history.keep_draft({"digest": digest, "payload": payload, "dump": dump, "keys": {"request_key": secrets.token_hex(32), "receipt": secrets.token_hex(32)}})
        self.emit("prepared", digest=digest, text=bug_report.preview(payload), log=name, clipped=int(payload["log_clipped"] == "yes"))

    def _dump_hash(self, folder: str) -> str:
        path = bug_report.dump_path(self.saves, folder)
        return hashlib.sha256(path.read_bytes()).hexdigest() if path is not None else ""

    def send(self, digest: str) -> None:
        with self.history.sending:
            draft = self.history.draft()
            if draft is None or draft.get("digest") != digest or bug_report.digest(draft["payload"]) != digest:
                raise ReportError("The report changed after it was prepared. Open the preview again.")
            payload, keys = draft["payload"], draft["keys"]
            self.emit("sending", phase="report")
            if self._settle(payload, keys["request_key"]):
                self.history.forget_draft()
                return
            entry = {name: payload.get(name, "") for name in ("description", "log_file", "mod_version", "game_version", "game_build", "f5_report")}
            entry["dump"] = draft["dump"]
            self.history.expect(keys, entry)
            try:
                answer = self.service.file(payload, {"client_id": self.history.client_id(), **keys})
            except ServiceError as error:
                if not error.uncertain:
                    self.history.give_up(keys["request_key"])
                raise
            report = self._filed(entry, keys, answer)
            self.history.forget_draft()
            if draft["dump"] is not None:
                self._upload(report)
            self.show(self.history.read())

    def _filed(self, entry: dict, keys: dict, answer: dict, announce: bool = True) -> dict:
        report = {**entry, "ticket": answer["ticket"], "receipt": keys["receipt"], "submitted_at": answer["submitted_at"], "updated_at": answer["submitted_at"], "status": "new"}
        self.history.add(report, keys["request_key"])
        if announce:
            self.emit("filed", ticket=report["ticket"])
        return report

    def _settle(self, payload: dict, request_key: str) -> bool:
        """Looks up earlier requests that got no answer. True when one of them was about the same log, so nothing more is sent."""
        repeated = False
        for row in self.history.read()["unconfirmed"]:
            if row["keys"]["request_key"] == request_key:
                continue
            answer = self.service.find(row["keys"])
            if answer is None:
                self.history.give_up(row["keys"]["request_key"])
                continue
            same = (row["report"].get("log_file"), row["report"].get("f5_report")) == (payload["log_file"], payload["f5_report"])
            # The page reads "filed" as this send's success.
            report = self._filed(row["report"], row["keys"], answer, announce=same)
            if same:
                repeated = True
                self.emit("note", text="An earlier try had already arrived, with the description it had then. No second report was sent.")
                if report["dump"] is not None:
                    self._upload(report)
        if repeated:
            self.show(self.history.read())
        return repeated

    # The crash report's file

    def _upload(self, report: dict) -> None:
        """A report stays sent when its file cannot follow; the file is offered again in My reports."""
        try:
            self._upload_dump(claim(report), report["dump"])
        except (ServiceError, ReportError, OSError) as error:
            self.emit("dump", ok=0, message=getattr(error, "message", str(error)))
            return
        self.history.update(report["ticket"], dump=None)
        self.emit("dump", ok=1)

    def _upload_dump(self, own: dict, dump: dict) -> None:
        path = bug_report.dump_path(self.saves, dump["folder"])
        data = path.read_bytes() if path is not None else b""
        if len(data) != dump["bytes"] or hashlib.sha256(data).hexdigest() != dump["sha256"]:
            raise ReportError("The crash report file is gone or changed, so it was not sent.")
        for attempt in range(1, UPLOAD_ATTEMPTS + 1):
            try:
                stored = self.service.dump_start(own)
                at = self._offset(stored, len(data))
                while at < len(data):
                    self.emit("sending", phase="dump", done=at, total=len(data))
                    at = self._offset(self.service.dump_chunk(own, at, data[at:at + CHUNK_BYTES]), len(data), at)
                self.service.dump_end(own)
                return
            except ServiceError as error:
                if not error.uncertain and error.kind != "limit" or error.kind == report_http.CANCELLED or attempt == UPLOAD_ATTEMPTS:
                    raise
                time.sleep(RETRY_SECONDS * attempt)

    @staticmethod
    def _offset(answer: dict, size: int, after: int = -1) -> int:
        stored = answer.get("stored")
        if type(stored) is not int or not after < stored <= size:
            raise ServiceError("invalid", "stored")
        return stored

    def retry_dump(self, ticket: str) -> None:
        report = self._report(ticket)
        if report["dump"] is None:
            raise ReportError("This report has no crash report waiting to be sent.")
        with self.history.sending:
            self._upload(report)
        self.show(self.history.read())

    # Reports already sent

    def _report(self, ticket: str) -> dict:
        report = next((report for report in self.history.read()["reports"] if report["ticket"] == ticket), None) if TICKET.match(ticket) else None
        if report is None:
            raise ReportError("This report is not in the list of this PC.")
        return report

    def _find_lost(self) -> None:
        """Reports that arrived without their answer. One being sent right now is left alone."""
        try:
            with self.history.sending:
                draft = self.history.draft() or {}
                for row in self.history.read()["unconfirmed"]:
                    answer = self.service.find(row["keys"])
                    if answer is None:
                        self.history.give_up(row["keys"]["request_key"])
                        continue
                    self._filed(row["report"], row["keys"], answer)
                    if row["keys"] == draft.get("keys"):
                        self.history.forget_draft()
        except BlockingIOError:
            pass

    def refresh(self) -> None:
        self._find_lost()
        reports = self.history.read()["reports"]
        found = self.service.statuses([claim(report) for report in reports]) if reports else {}
        asked = {report["ticket"] for report in reports}

        def work(data: dict) -> None:
            for report in data["reports"]:
                if report["ticket"] in asked:
                    self._apply(report, found.get(report["ticket"]))
        self.show(self.history.change(work))

    @staticmethod
    def _apply(report: dict, row: dict | None) -> None:
        if row is None:
            report["unavailable"] = True
            return
        updated = row.get("status_updated_at")
        fresh = {"status": row["status"], "updated_at": updated if type(updated) is int else report["updated_at"], "fixed_version": str(row.get("fixed_version") or ""),
                 "player_message": str(row.get("player_message") or "")}
        if fresh["player_message"] and fresh["player_message"] != report["player_message"]:
            report["message_unseen"] = True
        if any(fresh[name] != report[name] for name in ("status", "fixed_version", "player_message")) or fresh["status"] == AWAITING_TEST and fresh["updated_at"] != report["updated_at"]:
            report["unseen"] = True
        report.update(fresh, unavailable=False, feedback=str(row.get("test_feedback") or "") if fresh["status"] == AWAITING_TEST else "")

    def seen(self, ticket: str) -> None:
        self._report(ticket)
        self.show(self.history.update(ticket, unseen=False, message_unseen=False))

    def forget(self, ticket: str) -> None:
        self._report(ticket)

        def work(data: dict) -> None:
            data["reports"] = [report for report in data["reports"] if report["ticket"] != ticket]
        self.show(self.history.change(work))

    def feedback(self, ticket: str, answer: str) -> None:
        report = self._report(ticket)
        if answer not in ANSWERS:
            raise ReportError("Unknown answer.")
        build = (report["game_build"] or report["game_version"])[:96]
        self.service.feedback(claim(report), report["updated_at"], answer, build.strip())
        self.show(self.history.update(ticket, feedback=answer, unseen=False))

    def read(self, ticket: str) -> None:
        """What was sent, as the service keeps it."""
        report = self.service.read(claim(self._report(ticket)))
        payload = {name: report.get(name) if isinstance(report.get(name), str) else "" for name in ("description", "log_text", *READ_FIELDS)}
        self.emit("content", ticket=ticket, text=bug_report.preview(payload))


def window_pid() -> int:
    return os.getppid()
