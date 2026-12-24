"""The bug report service on this PC only: its own Node tests, and a running copy for the launcher's side. Production is never spoken to."""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import unittest
import urllib.error
import urllib.request

from helpers import ROOT

SERVER = ROOT / "server" / "it-takes-one-bug-reports"
TOKEN = "synthetic-admin-token-for-tests-only"
HIDDEN = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}


def node() -> str:
    """Skips the test without a Node.js that has node:sqlite."""
    program = shutil.which("node")
    version = subprocess.run([program, "--version"], capture_output=True, text=True, timeout=20, **HIDDEN).stdout if program else ""
    match = re.match(r"v(\d+)\.(\d+)", version)
    if not match or (int(match[1]), int(match[2])) < (22, 13):
        raise unittest.SkipTest("Node.js 22.13 or newer is needed for the bug report service")
    return program


def run_node_tests(case: unittest.TestCase, name: str) -> None:
    done = subprocess.run([node(), "--no-warnings", "--test", "--test-reporter=spec", f"tests/{name}.test.js"], cwd=SERVER, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=60, stdin=subprocess.DEVNULL, **HIDDEN)
    print(done.stdout)
    case.assertEqual(done.returncode, 0, done.stdout + done.stderr)
    passed = re.search(r"pass (\d+)", done.stdout)
    case.assertTrue(passed and int(passed[1]), "no test ran")


class LocalWorker:
    """node local/server.js on a free port. It ends with this process, whatever happens."""

    def __init__(self, database, token=TOKEN):
        environment = {**os.environ, "ITO_BUG_REPORT_ADMIN_TOKEN": token}
        self.process = subprocess.Popen([node(), "--no-warnings", "local/server.js", "--port", "0", "--db", str(database)], cwd=SERVER, env=environment, stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, **HIDDEN)
        watchdog = threading.Timer(20, self.process.kill)
        watchdog.start()
        line = self.process.stdout.readline()
        watchdog.cancel()
        self.url = line.strip().removeprefix("listening on ")
        if not re.fullmatch(r"http://127\.0\.0\.1:\d+", self.url):
            self.stop()
            raise AssertionError(f"the local service did not start: {line!r}")

    def stop(self) -> None:
        if self.process.stdin.closed:
            return
        self.process.stdin.close()
        try:
            self.process.wait(10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(10)
        self.process.stdout.close()

    def admin(self, path, method="GET", body=None, token=TOKEN):
        """(status, answer) of the dashboard's API."""
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        data = None if body is None else json.dumps(body).encode()
        if data is not None:
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(f"{self.url}/admin{path}", data=data, method=method, headers=headers)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(request, timeout=10) as answer:
                status, content = answer.status, answer.read()
        except urllib.error.HTTPError as error:
            with error:
                status, content = error.code, error.read()
        try:
            return status, json.loads(content)
        except ValueError:
            return status, content
