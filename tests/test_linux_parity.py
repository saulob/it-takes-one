"""The same input on Windows and on Linux: what the launcher answers, installs, starts, removes and reports has to be the same."""
import json
import os
import subprocess
import sys
import unittest

from helpers import ROOT

# The words for wsl.exe that ask the Linux host of this run for its facts, as tools/test.ps1 gives them.
ASK = json.loads(os.environ.get("ITO_LINUX_FACTS", "[]"))
HIDDEN = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}


def facts_of(command):
    done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, stdin=subprocess.DEVNULL, **HIDDEN)
    found = [line for line in done.stdout.splitlines() if line.startswith("parity ")]
    if done.returncode or len(found) != 1:
        raise AssertionError(f"no facts, exit code {done.returncode}\n{(done.stdout + done.stderr)[-3000:]}")
    return json.loads(found[0].removeprefix("parity "))


@unittest.skipUnless(ASK and sys.platform == "win32", "the Linux half of tools/test.ps1 is needed")
class ParityTests(unittest.TestCase):
    maxDiff = 4000

    @classmethod
    def setUpClass(cls):
        cls.windows = facts_of([sys.executable, "-I", "-B", str(ROOT / "tests/parity_facts.py")])
        cls.linux = facts_of(["wsl.exe", *ASK])

    def same(self, part, names=None):
        windows, linux = self.windows[part], self.linux[part]
        self.assertEqual(sorted(windows), sorted(linux), part)
        for name in names or windows:
            with self.subTest(part=part, name=name):
                self.assertTrue(windows[name], "nothing was compared")
                self.assertEqual(linux[name], windows[name])

    def test_detection_installation_start_and_removal(self):
        self.same("launcher")
        self.assertEqual(self.windows["launcher"]["installation"]["end"], "ok")
        self.assertEqual(self.windows["launcher"]["campaign after the removal"], ["played", "original campaign"])

    def test_the_results_of_a_session(self):
        self.same("sessions")

    def test_reports_and_what_is_left_out_of_them(self):
        self.same("reports")

    def test_the_commands_of_the_window(self):
        self.same("commands")

    def test_the_tools_the_mod_and_its_settings_of_both_packages(self):
        self.same("package")

    def test_the_versions_of_the_game(self):
        self.same("versions")
        self.assertEqual(len(self.windows["versions"]["known"]), 5)


if __name__ == "__main__":
    unittest.main()
