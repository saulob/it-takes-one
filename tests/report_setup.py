"""Synthetic logs, F5 reports and crash reports of a launcher folder, and a stand-in for the online service. Nothing real is read or sent."""
import datetime
import json
import os
import unittest
from unittest import mock

from helpers import isolated_dir

import bug_report
import launcher_backend as backend
import report_flow
import report_service

PERSON = {"USERNAME": "Mariana", "COMPUTERNAME": "QUARTO-PC", "USERDOMAIN": "QUARTO-PC", "USERPROFILE": "C:\\Users\\Mariana", "HOME": "C:\\Users\\Mariana"}
GAME = "E:\\Mariana's Games\\It Takes Two"
CLOCK = int(datetime.datetime(2027, 1, 15, 5).timestamp())
DESCRIPTION = "The companion stopped at the second fuse box."
CRASH = "UE4CC-Windows-0123456789ABCDEF0123456789ABCDEF_0000"


def session_text(number, started="2027-01-15 05:00:00", launcher=1, extra="", result="mod load confirmed", crash=""):
    return (f"[session] It Takes One 0.1.0, profile win-2021-02-19, Steam build 26237470\n"
            f"[session] started {started} -0300, launcher log launcher_{launcher:03d}.log, installed by launcher_001.log\n"
            "[session] version: Version 1.0.0.1 (March 2021), profile win-2021-02-19, chosen by Nuts/Script/Binds.Cache sha256 00\n"
            "[session] Steam build: 26237470, EA version: 1.0.0.1\n"
            '[session] compatibility rules 5, patches {"total": 291, "applied": 291, "variants": 5, "failed": 0}\n'
            f"[session] mod {GAME}\\user\\ItTakesOne_100_P.pak (2027-01-15 04:59:00), 426 files, 53607677 bytes, sha256 {'d' * 64}\n"
            '[session] settings {"solo":1}\n'
            "[session] game scripts: prepared 2b6894d56265\n"
            f'[session] starting "{GAME}\\Nuts\\Binaries\\Win64\\ItTakesTwo.exe" -UserDir=C:\\Users\\Mariana\\It Takes One\\user\n'
            "[session] start +1.9 s (05:00:02): first visible window: 'It Takes Two' (UnrealWindow, 1296x759)\n"
            "[session] start +7.3 s: the window is in front\n"
            "[session] start +16.6 s (05:00:17): the main menu is open\n"
            "[ItTakesOne] [Session] #00061 Cody role: human (solo setting 1, session 1, scope 1)\n"
            f"[ItTakesOne] [Companion] #00062 mode Wait -> Follow in session {number}\n"
            f"{extra}{crash or '[session] no new UE crash report'}\n"
            f"[session] result: {result}, session {number:03d}, exit code 0\n")


def crash_lines(folder=CRASH):
    return (f"[crash] C:\\Users\\Mariana\\user\\Saved\\Crashes\\{folder}\n[crash] CrashType: Crash\n[crash] ErrorMessage: EXCEPTION_ACCESS_VIOLATION reading\n"
            f"[crash] minidump: C:\\Users\\Mariana\\user\\Saved\\Crashes\\{folder}\\UE4Minidump.dmp (2048 bytes, thread stacks only; read it, never move or edit it)")


def shown_report(layout, name=None):
    """What the player would read before sending the report about this log, or about the newest one."""
    name = name or bug_report.sources(layout.logs, layout.saves)[0].path.name
    events = []
    report_flow.ReportFlow(layout, lambda event, **values: events.append((event, values))).prepare(name, DESCRIPTION)
    return next(values["text"] for event, values in events if event == "prepared")


class FakeService:
    """The service as report_flow uses it. `fail` holds errors to raise, by method; `lost` files a report and loses the answer."""

    def __init__(self):
        self.filed, self.by_key, self.answers, self.dumps, self.calls = [], {}, {}, {}, []
        self.fail, self.lost, self.now = {}, False, CLOCK * 1000

    def _call(self, name, *arguments):
        self.calls.append((name, *arguments))
        errors = self.fail.get(name)
        if errors:
            error = errors.pop(0)
            if error is not None:
                raise error

    def file(self, payload, keys):
        self._call("file", payload)
        if keys["request_key"] not in self.by_key:
            self.filed.append(payload)
            self.by_key[keys["request_key"]] = {"ticket": f"ITB-AAAAA{'ABCDEFGH'[len(self.filed) - 1]}", "submitted_at": self.now, "receipt": keys["receipt"]}
        if self.lost:
            self.lost = False
            raise report_service.ServiceError("timeout", uncertain=True)
        return self.by_key[keys["request_key"]]

    def find(self, keys):
        self._call("find")
        return self.by_key.get(keys["request_key"])

    def statuses(self, claims):
        self._call("statuses", claims)
        return {claim["ticket"]: {"ticket": claim["ticket"], "status": "new", "status_updated_at": self.now, **self.answers.get(claim["ticket"], {})}
                for claim in claims if self.answers.get(claim["ticket"], {}) is not None}

    def feedback(self, claim, revision, result, game_build):
        self._call("feedback", claim["ticket"], revision, result, game_build)

    def read(self, claim):
        self._call("read", claim["ticket"])
        return self.filed[-1]

    def dump_start(self, claim):
        self._call("dump_start")
        return {"stored": len(self.dumps.setdefault(claim["ticket"], b""))}

    def dump_chunk(self, claim, offset, data):
        self._call("dump_chunk", offset)
        assert offset == len(self.dumps[claim["ticket"]])
        self.dumps[claim["ticket"]] += data
        return {"stored": len(self.dumps[claim["ticket"]])}

    def dump_end(self, claim):
        self._call("dump_end")
        return {"complete": True}


class ReportCase(unittest.TestCase):
    def setUp(self):
        directory = isolated_dir("report")
        self.root = directory.__enter__() / "It Takes One"
        self.addCleanup(directory.__exit__, None, None, None)
        self.root.mkdir()
        self.layout = backend.Layout(self.root)
        self.logs = self.layout.logs
        self.logs.mkdir()
        for patch in (mock.patch.dict(os.environ, PERSON), mock.patch.object(report_service, "ENDPOINT", "http://127.0.0.1:9"), mock.patch.object(report_flow, "RETRY_SECONDS", 0)):
            patch.start()
            self.addCleanup(patch.stop)
        os.environ.pop(report_service.OVERRIDE, None)
        self.service, self.events = FakeService(), []

    def flow(self, **options):
        self.events.clear()
        return report_flow.ReportFlow(self.layout, self._emit, options.pop("state", None), games=options.pop("games", (GAME,)), service=options.pop("service", self.service), **options)

    def _emit(self, event, **values):
        self.events.append((event, values))

    def sent(self, event):
        return [values for name, values in self.events if name == event]

    def write(self, name, text, age=0):
        path = self.logs / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        os.utime(path, (CLOCK - age, CLOCK - age))
        return path

    def session(self, number, age=0, **options):
        return self.write(f"it_takes_one_{number:03d}.log", session_text(number, **options), age)

    def f5(self, report_id, number, age=0, **context):
        context = {"chapter": "The Shed", "section": "Vacuum", "checkpoint": "Fuse boxes", "human": "May at (1, 2, 3)", "companion": "Cody at (4, 5, 6)", "puzzle": "Fuse box (catalog: near)",
                   **context}
        folder = self.logs / "puzzle_reports" / report_id
        folder.mkdir(parents=True)
        (folder / f"{report_id}.json").write_text(json.dumps({"id": report_id, "session": f"it_takes_one_{number:03d}", "context": context}), encoding="utf-8")
        (folder / f"{report_id}.png").write_bytes(b"picture bytes")
        path = folder / f"{report_id}.txt"
        path.write_text(f"Puzzle report {report_id}\ncreated now, session it_takes_one_{number:03d} (it_takes_one_{number:03d}.log)\nfacts of {report_id}\n", encoding="utf-8")
        os.utime(path, (CLOCK - age, CLOCK - age))

    def crash(self, folder=CRASH, data=None):
        path = self.layout.saves / "Saved" / "Crashes" / folder / "UE4Minidump.dmp"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"MDMP" + bytes(range(256)) * 700 if data is None else data)
        return path

    def prepare(self, name="it_takes_one_001.log", description=DESCRIPTION, **options):
        self.flow().prepare(name, description, **options)
        return self.sent("prepared")[-1]

    def submit(self, name="it_takes_one_001.log", description=DESCRIPTION, **options):
        """Prepares and sends; returns the id."""
        digest = self.prepare(name, description, **options)["digest"]
        self.flow().send(digest)
        return self.sent("filed")[-1]["ticket"]

    def history(self):
        return self.flow().history.read()
