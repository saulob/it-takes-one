"""What the launcher's tools answer to the same input on this system, as one line of JSON after `parity `. tests/test_linux_parity.py compares
the answers of Windows and Linux; the names of folders are taken out, everything else has to be equal."""
import contextlib
import io
import json
import os
import re
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helpers import ROOT, common, isolated_dir, simulated_session  # noqa: E402
from launcher_setup import LauncherCase, backend  # noqa: E402
from linux_setup import ON_LINUX, LinuxCase  # noqa: E402
import report_setup  # noqa: E402

import bug_report  # noqa: E402
import game_versions  # noqa: E402
import package_launcher  # noqa: E402
import report_privacy  # noqa: E402
import ue_assets  # noqa: E402

TEXTS = ("Could not start the game. Run as administrator is off.", "token ghp_abcdefghijklmnopqrstuvwxyz0123456789 sent to maria.silva@example.com from 192.168.1.20",
         "C:\\Users\\Maria\\AppData\\Local\\ItTakesTwo and /home/maria/.local/share/Steam/steamapps/common/ItTakesTwo", "user 76561198000000000 played Nuts/Script/Cake/Shed.as")
VOLATILE = re.compile(r"^(time|seconds|free|mtime|created|installed_at|when|started|pid|log|space)$")


class Facts(LinuxCase if ON_LINUX else LauncherCase):
    def runTest(self):
        """Used by hand, for its fixtures only."""

    def plain(self, value):
        if isinstance(value, dict):
            return {key: "" if VOLATILE.match(str(key)) else self.plain(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.plain(item) for item in value]
        if not isinstance(value, (str, Path)):
            return value
        text = str(value).replace("C:\\users\\steamuser\\AppData\\Local\\ItTakesTwo", "<saves>")
        for name, folder in (("saves", self.layout.saves), ("game", self.game), ("root", self.root), ("library", self.library), ("temp", self.temp)):
            text = text.replace(str(folder), f"<{name}>")
        text = re.sub(r"\b\d{4}-\d\d-\d\d[ T]\d\d:\d\d:\d\d\b", "<time>", text)
        return text.replace("\\", "/") if "<" in text else text

    def answers(self, action):
        """The events of one command and how it ended, as the window is told."""
        self.events.clear()
        try:
            action()
            end = "ok"
        except backend.LauncherError as error:
            end = [error.kind, self.plain(error.message)]
        return {"events": [[name, self.plain(values)] for name, values in self.events if name != "progress"], "end": end}

    def pak(self):
        pak = ue_assets.Pak(self.layout.overlay.pak)
        try:
            return {rel: common.sha256_bytes(pak.read(rel)) for rel in sorted(pak.files)}
        finally:
            pak.close()

    def arguments(self):
        with mock.patch.object(backend.session, "run", side_effect=lambda args: (args.on_start(7), backend.session.Outcome(0, backend.session.MOD_CONFIRMED, seconds=90.0, events=3))[1]) as run:
            backend.play(self.layout, self.log, now=True)
        return self.plain(run.call_args.args[0].arguments)

    def gather(self):
        detect = lambda: backend.detect(self.layout, self.log, registry=lambda: [str(self.library)])
        facts = {"nothing installed": self.answers(lambda: backend.status(self.layout, self.log)), "detection": self.answers(detect),
                 "no Steam": self.answers(lambda: backend.detect(self.layout, self.log, registry=lambda: [])),
                 "identity": self.plain({key: value for key, value in game_versions.inspect(self.game).items() if key != "folder"})}
        with mock.patch.object(backend, "optimize_start"):
            facts["installation"] = self.answers(lambda: self.install())
            facts["mod pak"] = self.pak()
            facts["pak bytes"] = common.sha256_of(self.layout.overlay.pak)
            facts["installed"] = self.answers(lambda: backend.status(self.layout, self.log))
            facts["installation again"] = self.answers(lambda: self.install())
        facts["arguments of the game"] = self.arguments()
        campaign = self.layout.saves / "SaveData.Nuts"
        facts["campaign of the mod"] = campaign.read_bytes().decode()
        campaign.write_bytes(b"played")
        facts["removal"] = self.answers(lambda: backend.uninstall(self.layout, self.log))
        facts["campaign after the removal"] = [campaign.read_bytes().decode(), (self.saves / "SaveData.Nuts").read_bytes().decode()]
        empty = self.temp / "empty"
        empty.mkdir()
        facts["a folder without the game"] = self.answers(lambda: self.install(empty))
        (self.game / "Nuts/Script/Binds.Cache").unlink()
        facts["an incomplete game"] = self.answers(lambda: self.install())
        return facts


def installed_facts():
    case = Facts()
    case.setUp()
    try:
        if ON_LINUX:
            case.steam.open()
        return case.gather()
    finally:
        case.doCleanups()
        case.tearDown()


def session_facts():
    """How each way a session can end is judged."""
    found = {}
    for name, options in {"closed": {"events": 2}, "closed without the mod": {}, "error": {"code": 3}, "access violation": {"code": 0xC0000005}, "crash": {"code": 3, "events": 1, "crash": "Assertion failed"}}.items():
        with isolated_dir("parity") as folder:
            outcome, text = simulated_session(folder, **options)
        found[name] = [outcome.state, outcome.code, [line for line in text.splitlines() if line.startswith(("[session] result:", "[session] problem area:"))]]
    return found


def report_facts():
    """The whole report about the same logs. The system it was made on is told apart by design."""
    case = report_setup.ReportCase()
    case.setUp()
    try:
        with mock.patch.dict(os.environ, report_setup.PERSON), mock.patch.object(bug_report, "system_facts", lambda: {"operating_system": "the system"}):
            log = case.layout.logs / "it_takes_one_001.log"
            log.write_text(report_setup.session_text(1), encoding="utf-8")
            text = report_setup.shown_report(case.layout, log.name)
            scrubber = report_privacy.Scrubber(Path("/data/It Takes One"), report_setup.PERSON)
            return {"preview": re.sub(r"python 3\.\d+", "python 3", text).splitlines(), "privacy": [scrubber.text(line) for line in TEXTS], "limits": bug_report.LIMITS}
    finally:
        case.doCleanups()
        case.tearDown()


def command_facts():
    """The command line the window uses, and what a wrong one is answered with."""
    help_text, wrong = io.StringIO(), io.StringIO()
    with mock.patch.dict(os.environ, {"COLUMNS": "200"}), contextlib.redirect_stdout(help_text), contextlib.suppress(SystemExit):
        backend.main(["--help"])
    with contextlib.redirect_stderr(wrong):
        try:
            backend.main(["fly"])
            code = 0
        except SystemExit as error:
            code = error.code
    return {"help": help_text.getvalue().replace("usage: parity_facts.py", "usage: launcher_backend.py").splitlines(), "unknown command": code, "exit codes": [backend.EXIT_OK, backend.EXIT_FAIL, backend.EXIT_CANCELLED],
            "events": sorted(set(re.findall(r'\bemit\("([\w-]+)"', (ROOT / "tools/launcher_backend.py").read_text(encoding="utf-8"))))}


def package_facts():
    """What the player gets beside the program: the tools, the mod and its settings. Both packages are filled by the same function."""
    with isolated_dir("package") as folder:
        packed = os.environ.get("ITO_TEST_APPDIR")
        app = Path(packed) / "usr/share/it-takes-one/app" if packed else folder
        if not packed:
            package_launcher.fill_app(folder, [])
        return {part: {path.relative_to(app).as_posix(): common.sha256_of(path) for path in sorted((app / part).rglob("*")) if path.is_file()} for part in ("tools", "mod", "config")}


def version_facts():
    profiles = json.loads((ROOT / "config/profiles.json").read_bytes())["profiles"]
    return {"known": [[profile["id"], profile["label"], profile["binds_sha256"]] for profile in profiles], "mod": common.MOD_VERSION}


if __name__ == "__main__":
    with contextlib.redirect_stdout(io.StringIO()):
        facts = {"launcher": installed_facts(), "sessions": session_facts(), "reports": report_facts(), "commands": command_facts(), "package": package_facts(), "versions": version_facts()}
    sys.stdout.reconfigure(encoding="utf-8")
    print("parity " + json.dumps(facts, sort_keys=True, default=str))
