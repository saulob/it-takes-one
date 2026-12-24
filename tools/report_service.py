"""The bug report service as the launcher speaks to it. Nothing here holds a credential: a report is opened with its own receipt, which only
this PC has."""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import report_http  # noqa: E402
from common import MOD_VERSION  # noqa: E402

ENDPOINT = "https://it-takes-one-bug-report.saulobenigno.workers.dev"
OVERRIDE = "ITO_BUG_REPORT_URL"  # for development: a service on this PC
USER_AGENT = f"it-takes-one-launcher/{MOD_VERSION}"
TICKET = re.compile(r"^ITB-[A-HJ-NP-Z2-9]{6}$")
SECRET = re.compile(r"^[0-9a-f]{64}$")
STATUSES = {"new": "New", "investigating": "Investigating", "awaiting_player_test": "Awaiting your test", "fixed": "Fixed", "cannot_reproduce": "Cannot reproduce",
            "duplicate": "Duplicate", "not_a_bug": "Not a bug", "closed": "Closed"}
AWAITING_TEST = "awaiting_player_test"
STATUS_BATCH = 50
CHUNK_BYTES = 64 * 1024
CHUNK_HEADER = b"DI\x01\x01"
MESSAGES = {
    report_http.UNREACHABLE: "Cannot reach the online service. Check your internet connection and try again.",
    report_http.TIMEOUT: "The online service did not answer in time. Try again.",
    report_http.CERTIFICATE: "A secure connection to the online service was not possible. Check the date and time of this PC and try again.",
    report_http.CANCELLED: "Sending was cancelled.",
    "report_hourly_limit": "Too many reports were sent recently. Try again in an hour.",
    "report_daily_limit": "The daily report limit was reached. Try again tomorrow.",
    "limit": "The online service is receiving too many requests. Try again in a few minutes.",
    "too_large": "The report is too large for the online service.",
    "refused": "The report was not accepted by the online service.",
    "not_found": "The online service no longer has this report.",
    "unavailable": "The online service is not available now. Try again later.",
    "invalid": "The online service gave an answer that could not be understood. Try again later.",
    "stale_request": "This report changed in the meantime. Refresh and answer again.",
    "already_answered": "This report was already answered.",
}


class ServiceError(Exception):
    """`uncertain`: the service may have done what was asked although its answer did not arrive."""

    def __init__(self, kind: str, detail: str = "", uncertain: bool = False):
        super().__init__(MESSAGES[kind])
        self.kind, self.message, self.detail, self.uncertain = kind, MESSAGES[kind], detail, uncertain


def endpoint(environment=os.environ) -> str:
    chosen = environment.get(OVERRIDE, "").rstrip("/")
    if not chosen:
        return ENDPOINT
    address = urllib.parse.urlsplit(chosen)
    if address.scheme != "http" or address.hostname not in ("127.0.0.1", "localhost") or address.path:
        raise ValueError(f"{OVERRIDE} may only name a service on this PC")
    return chosen


class Service:
    def __init__(self, cancel: report_http.Cancel | None = None, post=report_http.post):
        self.url, self.cancel, self._post = endpoint(), cancel, post

    def _ask(self, path: str, body: bytes, headers: dict[str, str]) -> dict:
        try:
            reply = self._post(self.url + path, {"User-Agent": USER_AGENT, "Accept": "application/json", **headers}, body, self.cancel)
        except report_http.RequestError as error:
            raise ServiceError(error.kind, str(error), uncertain=True) from None
        try:
            answer = json.loads(reply.body)
        except ValueError:
            answer = None
        if not isinstance(answer, dict):
            raise ServiceError("unavailable" if reply.status >= 500 else "invalid", f"HTTP {reply.status}", uncertain=True)
        if reply.status in (200, 201):
            return answer
        code = str(answer.get("error", ""))
        detail = f"HTTP {reply.status} {code} {answer.get('detail', '')}".strip()
        if reply.status >= 500:
            raise ServiceError("unavailable", detail, uncertain=True)
        kind = code if code in MESSAGES else {404: "not_found", 409: "stale_request", 413: "too_large", 429: "limit"}.get(reply.status, "refused")
        raise ServiceError(kind, detail)

    def _json(self, path: str, value: dict) -> dict:
        return self._ask(path, json.dumps(value, ensure_ascii=False).encode(), {"Content-Type": "application/json"})

    def file(self, payload: dict, keys: dict) -> dict:
        return self._filed(self._json("/v1/reports", {**payload, **keys}))

    def find(self, keys: dict) -> dict | None:
        """The report of an earlier request whose answer never arrived, or None when the request never did."""
        try:
            return self._filed(self._json("/v1/reports/find", {name: keys[name] for name in ("request_key", "receipt")}))
        except ServiceError as error:
            if error.kind == "not_found":
                return None
            raise

    @staticmethod
    def _filed(answer: dict) -> dict:
        if not TICKET.match(str(answer.get("ticket", ""))) or not isinstance(answer.get("submitted_at"), int):
            raise ServiceError("invalid", "no report id", uncertain=True)
        return answer

    def statuses(self, claims: list[dict]) -> dict[str, dict]:
        found = {}
        for start in range(0, len(claims), STATUS_BATCH):
            rows = self._json("/v1/reports/status", {"reports": claims[start:start + STATUS_BATCH]}).get("reports")
            if not isinstance(rows, list) or not all(isinstance(row, dict) and row.get("status") in STATUSES for row in rows):
                raise ServiceError("invalid", "status")
            found.update({row.get("ticket"): row for row in rows})
        return found

    def read(self, claim: dict) -> dict:
        report = self._json("/v1/reports/read", claim).get("report")
        if not isinstance(report, dict):
            raise ServiceError("invalid", "report")
        return report

    def feedback(self, claim: dict, revision: int, result: str, game_build: str) -> None:
        self._json("/v1/reports/feedback", {**claim, "revision": revision, "result": result, "launcher_version": MOD_VERSION, "game_build": game_build})

    def dump_start(self, claim: dict) -> dict:
        return self._json("/v1/reports/dump/start", claim)

    def dump_chunk(self, claim: dict, offset: int, data: bytes) -> dict:
        return self._ask("/v1/reports/dump/chunk", CHUNK_HEADER + data, {"Content-Type": "application/octet-stream", "X-ITO-Ticket": claim["ticket"],
                                                                         "X-ITO-Receipt": claim["receipt"], "X-ITO-Dump-Offset": str(offset)})

    def dump_end(self, claim: dict) -> dict:
        return self._json("/v1/reports/dump/end", claim)
