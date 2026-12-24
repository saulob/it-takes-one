"""What the launcher remembers of bug reports, in user/: the reports sent from this PC with their private receipts, the ones whose answer never
arrived, and the draft that was previewed."""
from __future__ import annotations

import datetime
import json
import os
import secrets
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import is_link, write_json  # noqa: E402
from report_service import SECRET, STATUSES, TICKET  # noqa: E402

VERSION = 1
MOST_REPORTS = 50
MOST_UNCONFIRMED = 5
LOCK_SECONDS = 10.0
TEXTS = ("description", "log_file", "mod_version", "game_version", "game_build", "status", "fixed_version", "player_message", "feedback", "f5_report")


class FileLock:
    """Held across processes; the system releases it when its process ends."""

    def __init__(self, path: Path, wait: float = LOCK_SECONDS):
        self.path, self.wait, self.handle = path, wait, None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        until = time.monotonic() + self.wait
        while True:
            handle = open(self.path, "a+b")
            try:
                self._lock(handle)
                self.handle = handle
                return self
            except OSError:
                handle.close()
                if time.monotonic() >= until:
                    raise BlockingIOError(f"in use: {self.path.name}") from None
                time.sleep(0.05)

    def __exit__(self, *_exc):
        self._lock(self.handle, release=True)
        self.handle.close()

    @staticmethod
    def _lock(handle, release: bool = False) -> None:
        if sys.platform == "win32":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK if release else msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_UN if release else fcntl.LOCK_EX | fcntl.LOCK_NB)


def _report(row: object) -> dict | None:
    """A stored report with every field in its type, or None when it cannot be one."""
    if not isinstance(row, dict) or not TICKET.match(str(row.get("ticket"))) or not SECRET.match(str(row.get("receipt"))):
        return None
    known = {name: str(row.get(name) or "") for name in TEXTS}
    if known["status"] not in STATUSES:
        known["status"] = "new"
    numbers = {name: row[name] if type(row.get(name)) is int else 0 for name in ("submitted_at", "updated_at")}
    marks = {name: bool(row.get(name)) for name in ("unseen", "message_unseen", "unavailable")}
    dump = row.get("dump")
    dump = dump if isinstance(dump, dict) and all(isinstance(dump.get(name), kind) for name, kind in (("folder", str), ("bytes", int), ("sha256", str))) else None
    return {"ticket": row["ticket"], "receipt": row["receipt"], **numbers, **known, **marks, "dump": dump}


def claim(report: dict) -> dict:
    return {"ticket": report["ticket"], "receipt": report["receipt"]}


class History:
    def __init__(self, user: Path):
        self.path = user / "bug_reports.json"
        self.draft_path = user / "bug_report_draft.json"
        self.client_path = user / "bug_report_client_id"
        self.sending = FileLock(user / "bug_report_sending.lock", wait=0)
        self._lock_path = user / "bug_reports.lock"

    def lock(self) -> FileLock:
        return FileLock(self._lock_path)

    def read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or not isinstance(data.get("reports"), list):
                raise ValueError("not a list of reports")
        except FileNotFoundError:
            data = {}
        except ValueError:
            self._set_aside()
            data = {}
        unconfirmed = [row for row in data.get("unconfirmed") or [] if isinstance(row, dict) and isinstance(row.get("keys"), dict) and isinstance(row.get("report"), dict)
                       and all(SECRET.match(str(row["keys"].get(name))) for name in ("request_key", "receipt"))]
        return {"version": VERSION, "reports": [row for row in map(_report, data.get("reports", [])) if row], "unconfirmed": unconfirmed}

    def _set_aside(self) -> None:
        """A damaged list is kept beside the new one, never overwritten."""
        for number in range(1, 100):
            aside = self.path.with_name(f"{self.path.name}.damaged{number}")
            if not aside.exists():
                os.replace(self.path, aside)
                return

    def change(self, work) -> dict:
        """`work` changes the data read under the lock; the file is replaced in one step."""
        with self.lock():
            data = self.read()
            work(data)
            data["reports"] = sorted(data["reports"], key=lambda row: row["submitted_at"], reverse=True)[:MOST_REPORTS]
            data["unconfirmed"] = data["unconfirmed"][-MOST_UNCONFIRMED:]
            write_json(self.path, data)
            return data

    def update(self, ticket: str, **values: object) -> dict:
        def work(data: dict) -> None:
            for row in data["reports"]:
                if row["ticket"] == ticket:
                    row.update(values)
        return self.change(work)

    def add(self, report: dict, request_key: str) -> dict:
        def work(data: dict) -> None:
            data["reports"] = [row for row in data["reports"] if row["ticket"] != report["ticket"]] + [report]
            data["unconfirmed"] = [row for row in data["unconfirmed"] if row["keys"]["request_key"] != request_key]
        return self.change(work)

    def expect(self, keys: dict, report: dict) -> None:
        """Written before a request leaves, so a report that arrives without its answer is found again."""
        def work(data: dict) -> None:
            data["unconfirmed"] = [row for row in data["unconfirmed"] if row["keys"]["request_key"] != keys["request_key"]] + [{"keys": keys, "report": report}]
        self.change(work)

    def give_up(self, request_key: str) -> None:
        def work(data: dict) -> None:
            data["unconfirmed"] = [row for row in data["unconfirmed"] if row["keys"]["request_key"] != request_key]
        self.change(work)

    def client_id(self) -> str:
        """A random number of this launcher, for the service's limits only."""
        with self.lock():
            try:
                known = self.client_path.read_text(encoding="ascii").strip()
                if SECRET.match(known):
                    return known
            except (OSError, ValueError):
                pass
            made = secrets.token_hex(32)
            self.client_path.write_text(made + "\n", encoding="ascii")
            return made

    def draft(self) -> dict | None:
        try:
            draft = json.loads(self.draft_path.read_text(encoding="utf-8"))
            return draft if isinstance(draft, dict) and isinstance(draft.get("payload"), dict) and not is_link(self.draft_path) else None
        except (OSError, ValueError):
            return None

    def keep_draft(self, draft: dict) -> None:
        write_json(self.draft_path, draft)

    def forget_draft(self) -> None:
        self.draft_path.unlink(missing_ok=True)


def local_time(milliseconds: int) -> str:
    return f"{datetime.datetime.fromtimestamp(milliseconds / 1000):%Y-%m-%d %H:%M}" if milliseconds else ""
