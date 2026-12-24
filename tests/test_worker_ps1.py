"""tools/worker.ps1 on a copy of the repository, with an npx that only writes down what it was asked."""
import os
import shutil
import subprocess
import sys
import unittest

from helpers import ROOT, isolated_dir
from worker_setup import HIDDEN, SERVER

SHELL = shutil.which("pwsh") or shutil.which("powershell")


@unittest.skipUnless(sys.platform == "win32" and SHELL, "PowerShell on Windows is needed")
class WorkerScriptTests(unittest.TestCase):
    def setUp(self):
        directory = isolated_dir("worker_ps1")
        self.root = directory.__enter__()
        self.addCleanup(directory.__exit__, None, None, None)
        (self.root / "tools").mkdir()
        shutil.copy2(ROOT / "tools/worker.ps1", self.root / "tools")
        self.server = self.root / "server" / SERVER.name
        shutil.copytree(SERVER, self.server, ignore=shutil.ignore_patterns("node_modules", ".wrangler"))
        self.programs, self.asked = self.root / "programs", self.root / "asked.txt"
        self.programs.mkdir()
        (self.programs / "node.cmd").write_text("@echo v22.13.0\r\n", encoding="ascii")
        (self.programs / "npx.cmd").write_text(f'@echo %cd%^|%*>"{self.asked}"\r\n@exit /b %ITO_FAKE_CODE%\r\n', encoding="ascii")

    def run_script(self, *arguments, code=0):
        system = os.environ["SystemRoot"]
        environment = {**os.environ, "PATH": f"{self.programs};{system}\\System32;{system}", "ITO_FAKE_CODE": str(code)}
        return subprocess.run([SHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(self.root / "tools/worker.ps1"), *arguments], env=environment,
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, stdin=subprocess.DEVNULL, **HIDDEN)

    def test_each_option_asks_wrangler_for_one_thing_in_the_workers_folder(self):
        for option, expected in (((), "deploy"), (("-DryRun",), "deploy --dry-run"), (("-Status",), "deployments status"), (("-Logs",), "tail it-takes-one-bug-report")):
            done = self.run_script(*option)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            folder, _, asked = self.asked.read_text(encoding="utf-8", errors="replace").strip().rpartition("|")
            self.assertEqual((os.path.basename(folder), asked), (SERVER.name, f"--no-install wrangler {expected}"))

    def test_a_check_runs_nothing(self):
        self.assertEqual(self.run_script("-Check").returncode, 0)
        self.assertFalse(self.asked.exists())

    def test_a_failure_of_wrangler_is_passed_on(self):
        done = self.run_script("-DryRun", code=7)
        self.assertEqual(done.returncode, 7)
        self.assertNotIn("Worker bundle checked", done.stdout)

    def test_a_damaged_configuration_or_a_missing_module_stops_before_wrangler(self):
        config = self.server / "wrangler.toml"
        good = config.read_text(encoding="utf-8")
        for old, new in (('name = "it-takes-one-bug-report"', 'name = "other"'), ('"7301"', '"SET_UNIQUE"'), ('tag = "v1"', 'tag = "v2"'), ('name = "REPORTS"', 'name = "X"'),
                         ("src/worker.js", "src/none.js"), ('name = "REPORT_LIMITER"', 'name = "X"')):
            self.assertIn(old, good)
            config.write_text(good.replace(old, new), encoding="utf-8")
            self.assertEqual(self.run_script().returncode, 1, new)
        config.write_text(good, encoding="utf-8")
        (self.server / "src/stats.js").unlink()
        self.assertEqual(self.run_script().returncode, 1)
        self.assertFalse(self.asked.exists())

    def test_it_never_signs_in_installs_or_touches_a_secret(self):
        code = [line for line in (ROOT / "tools/worker.ps1").read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("#")]
        self.assertNotRegex("\n".join(code), r"(?i)wrangler login|npm install|npm ci|'secret'|api_token")
        for name in ("tools/build.ps1", "tools/_launcher_build.ps1", "tools/package_launcher.py"):
            self.assertNotIn("worker.ps1", (ROOT / name).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
