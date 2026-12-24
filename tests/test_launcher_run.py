"""build.ps1 -Run waits for the launcher and for nothing it leaves open. The launcher is a copy of cmd.exe without a window; the real one is never opened."""
import os
import re
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path

from helpers import ROOT, isolated_dir

import processes

PWSH = shutil.which("pwsh")
WINDOWS_POWERSHELL = Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
SHELLS = [shell for shell in (PWSH, str(WINDOWS_POWERSHELL) if WINDOWS_POWERSHELL.is_file() else None) if shell]
NO_WINDOW = 0x08000000
# Stays open until the test takes its file away, and never longer than half a minute.
STAY = "import os,sys,time\nopen(sys.argv[1], 'w').write(str(os.getpid()))\nend = time.time() + 30\nwhile os.path.exists(sys.argv[1]) and time.time() < end: time.sleep(0.05)\n"


@unittest.skipUnless(sys.platform == "win32" and SHELLS, "needs PowerShell on Windows")
class LauncherRunTests(unittest.TestCase):
    def setUp(self):
        self._dir = isolated_dir("launcher_run")
        self.temp = self._dir.__enter__()
        self.addCleanup(self._dir.__exit__, None, None, None)
        self.folder = self.temp / "It Takes One [x]"
        self.folder.mkdir()
        self.launcher = self.folder / "it_takes_one.exe"
        shutil.copyfile(Path(os.environ["SystemRoot"]) / "System32" / "cmd.exe", self.launcher)
        self.stay, self.alive = self.temp / "stay.py", self.temp / "alive.txt"
        self.stay.write_text(STAY, encoding="utf-8")
        self.build_log = self.temp / "build_001.log"
        self.build_log.write_text("Result:    success, exit code 0\n", encoding="utf-8")
        self.window_log = self.folder / "logs" / "launcher_window.log"
        self.addCleanup(self.end_descendant)

    def end_descendant(self):
        pid = self.descendant()
        self.alive.unlink(missing_ok=True)
        end = time.monotonic() + 10
        while pid and pid in processes.executables() and time.monotonic() < end:
            time.sleep(0.05)
        self.assertNotIn(pid, processes.executables(), "the stand-in descendant stayed open")

    def descendant(self) -> int:
        return int(self.alive.read_text() or 0) if self.alive.is_file() else 0

    def start(self, shell, command, script=None):
        """A PowerShell whose output goes to files, so that nothing but its own end is waited for."""
        batch = self.temp / "launcher.cmd"
        batch.write_text(f"@echo off\n{command}\n", encoding="ascii")
        script = script or "exit (Start-ItoLauncher '{launcher}' @('{log}') @('/d', '/c', '\"{batch}\"'))"
        # cmd.exe would take a / in its own path for an option; MSYS2's Python joins with it.
        script = script.format(**{name: str(path).replace("/", "\\") for name, path in (("launcher", self.launcher), ("log", self.build_log), ("batch", batch))})
        code = f". '{ROOT / 'tools' / '_common.ps1'}'; . '{ROOT / 'tools' / '_launcher_build.ps1'}'; {script}"
        self.output = self.temp / "output.txt"
        with open(self.output, "wb") as output:
            return subprocess.Popen([shell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", code], stdin=subprocess.DEVNULL, stdout=output,
                                    stderr=subprocess.STDOUT, creationflags=NO_WINDOW)

    def leave_open(self, then):
        return f'start "" /b "{sys.executable}" -I "{self.stay}" "{self.alive}" >nul 2>&1 <nul\n:wait\nif not exist "{self.alive}" goto wait\n{then}'

    def text(self):
        return self.output.read_bytes().decode("utf-8", "replace")

    def check_record(self, shell_pid=None):
        for log in (self.build_log, self.window_log):
            text = log.read_text(encoding="utf-8")
            self.assertRegex(text, r"(?m)^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3} build\.ps1: run: launcher opened, PID \d+$", log.name)
            self.assertRegex(text, r"run: launcher closed after \d+\.\d s, exit code 7\b", log.name)
        self.assertTrue(self.build_log.read_text(encoding="utf-8").startswith("Result:    success"))

    def test_a_program_the_launcher_left_open_does_not_hold_the_terminal(self):
        for shell in SHELLS:
            with self.subTest(shell=Path(shell).name):
                began = time.monotonic()
                process = self.start(shell, self.leave_open("exit 7"))
                self.assertEqual(process.wait(timeout=25), 7, self.text())
                self.assertLess(time.monotonic() - began, 20)
                pid = self.descendant()
                self.assertIn(pid, processes.executables(), "the descendant was stopped with the launcher")
                self.check_record()
                self.assertRegex(self.window_log.read_text(encoding="utf-8"), rf"run: still open and not waited for: .*\(PID {pid}\)")
                self.end_descendant()

    def test_the_launcher_itself_is_waited_for(self):
        released = self.temp / "release"
        process = self.start(SHELLS[0], f':wait\nping -n 2 127.0.0.1 >nul\nif not exist "{released}" goto wait\nexit 7')
        end = time.monotonic() + 20
        while time.monotonic() < end and not (self.window_log.is_file() and "launcher opened" in self.window_log.read_text(encoding="utf-8")):
            time.sleep(0.05)
        time.sleep(1.5)
        self.assertIsNone(process.poll(), self.text())
        self.assertNotIn("launcher closed", self.window_log.read_text(encoding="utf-8"))
        released.write_text("")
        self.assertEqual(process.wait(timeout=20), 7, self.text())
        self.check_record()
        self.assertNotIn("still open", self.window_log.read_text(encoding="utf-8"))

    def test_exit_codes_reach_the_shell(self):
        for code in (0, 1, 3):
            with self.subTest(code=code):
                process = self.start(SHELLS[0], f"exit {code}")
                self.assertEqual(process.wait(timeout=25), code, self.text())
                self.assertIn(f"exit code {code}", self.build_log.read_text(encoding="utf-8").splitlines()[-1])

    def test_an_interrupted_wait_is_written_down_and_stops_nothing(self):
        script = ("$other = [powershell]::Create(); $null = $other.AddScript(\". '" + str(ROOT / "tools" / "_common.ps1") + "'; . '" + str(ROOT / "tools" / "_launcher_build.ps1") +
                  "'; Start-ItoLauncher '{launcher}' @('{log}') @('/d', '/c', '`\"{batch}`\"')\"); $null = $other.BeginInvoke(); "
                  "$end = (Get-Date).AddSeconds(15); while (-not (Test-Path -LiteralPath '" + str(self.alive) + "') -and (Get-Date) -lt $end) {{ Start-Sleep -Milliseconds 50 }}; "
                  "$other.Stop(); exit 0")
        # The launcher is the one that stays here: it waits for its own descendant.
        process = self.start(SHELLS[0], f'"{sys.executable}" -I "{self.stay}" "{self.alive}" >nul 2>&1 <nul', script)
        self.assertEqual(process.wait(timeout=25), 0, self.text())
        text = self.window_log.read_text(encoding="utf-8")
        found = re.search(r"run: the wait was interrupted; the launcher \(PID (\d+)\) was not stopped", text)
        self.assertTrue(found, text + self.text())
        self.assertIn(int(found[1]), processes.executables())
        self.assertNotIn("launcher closed", text)

    def test_a_launcher_that_cannot_start_is_an_error_in_the_record(self):
        self.launcher.unlink()
        process = self.start(SHELLS[0], "exit 0")
        self.assertNotEqual(process.wait(timeout=25), 0)
        self.assertIn("run: the launcher did not start", self.build_log.read_text(encoding="utf-8"))

    def test_the_wait_is_for_one_process_and_the_run_follows_the_result_of_the_build(self):
        script = (ROOT / "tools" / "_launcher_build.ps1").read_text(encoding="utf-8")
        body = script[script.index("function Start-ItoLauncher"):script.index("# Builds it_takes_one.exe")]
        self.assertNotRegex(body, r"-Wait\b|Wait = |Stop-Process|taskkill|\.Kill\(")
        build = (ROOT / "tools" / "build.ps1").read_text(encoding="utf-8")
        self.assertLess(build.index("Stop-ItoBuildLog 0\n    if (-not $Run)"), build.index("Start-ItoLauncher $launcher $buildLog"))


if __name__ == "__main__":
    unittest.main()
