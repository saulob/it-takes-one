"""Progress events, the console bar, real-time output and clean logs. Synthetic installs in isolated temp folders only."""
import json
import os
import re
import shutil
import subprocess
import sys
import time
import unittest
from unittest import mock

from helpers import ROOT, SyntheticSetup, common, isolated_dir, make_profiles, prepare_game, tree_digest

import progress
import update_game

PWSH = shutil.which("pwsh") or shutil.which("powershell")
BUILD = ROOT / "tools" / "build.ps1"
PROGRESS_PS1 = ROOT / "tools" / "_progress.ps1"
EXTRA_SCRIPTS = 120


def events_of(lines):
    stages = []
    for line in lines:
        text = line[len(progress.PREFIX):]
        stage = re.fullmatch(r"stage total=(\d+|-) label=(.*)", text)
        if stage:
            stages.append({"label": stage.group(2), "total": stage.group(1), "done": 0})
        elif text.startswith("end done="):
            stages[-1]["done"] = int(text.split("=")[1])
    return stages


class ReporterTests(unittest.TestCase):
    def test_disabled_reporter_writes_nothing(self):
        quiet = progress.Progress(None)
        quiet.stage("x", 3)
        quiet.tick(3)
        quiet.end()
        self.assertFalse(quiet.enabled)

    def test_ticks_are_throttled_and_the_count_stays_exact(self):
        lines = []
        now = [0.0]
        reporter = progress.Progress(lines.append, clock=lambda: now[0], interval=0.1)
        reporter.stage("Verifying prepared files", 1000)
        for _ in range(1000):
            reporter.tick()
        self.assertEqual(len(lines), 1)
        for step in range(5):
            now[0] += 0.2
            reporter.tick()
        reporter.end()
        self.assertEqual(len(lines), 1 + 5 + 1)
        self.assertEqual(lines[-1], f"{progress.PREFIX}end done=1005")

    def test_events_are_single_plain_lines(self):
        lines = []
        reporter = progress.Progress(lines.append, interval=0)
        reporter.stage("A label", None)
        reporter.tick(2)
        reporter.stage("Another", 4)
        reporter.end()
        self.assertEqual(lines[0], f"{progress.PREFIX}stage total=- label=A label")
        self.assertEqual(lines[2], f"{progress.PREFIX}end done=2")
        for line in lines:
            self.assertTrue(line.startswith(progress.PREFIX))
            self.assertNotIn("\r", line)

    def test_events_reach_the_reader_while_the_process_is_still_running(self):
        code = ("import sys, time; sys.path.insert(0, sys.argv[1]); import progress; "
                "progress.current.stage('Verifying prepared files', 10); time.sleep(4)")
        started = time.monotonic()
        child = subprocess.Popen([sys.executable, "-I", "-c", code, str(ROOT / "tools")], stdout=subprocess.PIPE, text=True,
                                 env={**os.environ, "ITO_PROGRESS": "1"})
        try:
            first = child.stdout.readline()
            arrived = time.monotonic() - started
            self.assertIsNone(child.poll(), "the child had already exited")
        finally:
            child.kill()
            child.wait()
            child.stdout.close()
        self.assertTrue(first.startswith(progress.PREFIX + "stage total=10"), first)
        self.assertLess(arrived, 3.0)


class UpdateEventTests(unittest.TestCase):
    def setUp(self):
        self._dir = isolated_dir("progress")
        self.root = self._dir.__enter__()
        self.setup = SyntheticSetup(self.root)
        for index in range(EXTRA_SCRIPTS):
            path = self.setup.game / f"Nuts/Script/Gen/Script{index}.as"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(f"class UGen{index}\r\n{{\r\n}}\r\n".encode())
        self.setup.profiles = make_profiles(self.setup.game)
        self.setup.__enter__()
        self.original = tree_digest(self.setup.game)

    def tearDown(self):
        try:
            self.assertEqual(tree_digest(self.setup.game), self.original, "the synthetic original install changed")
        finally:
            self.setup.__exit__(None, None, None)
            self._dir.__exit__(None, None, None)

    def run_update(self):
        lines, log = [], []
        constant = progress.Progress(lines.append, clock=lambda: 0.0)
        with mock.patch.object(progress, "current", constant):
            result = update_game.update(self.setup.game, self.setup.out, self.setup.settings, log=log.append)
            constant.end()
        return result, events_of(lines), log, lines

    def test_a_full_preparation_reports_every_stage_with_real_totals(self):
        result, stages, _log, lines = self.run_update()
        labels = [stage["label"] for stage in stages]
        for label in ("Scanning game files", "Copying files and creating hardlinks", "Applying patches", "Adding mod files",
                      "Recording checksums"):
            self.assertIn(label, labels)
        copy = next(stage for stage in stages if stage["label"].startswith("Copying"))
        self.assertEqual(copy["total"], str(copy["done"]))
        self.assertEqual(int(copy["total"]), len(update_game.scan(self.setup.game)))
        patches = next(stage for stage in stages if stage["label"] == "Applying patches")
        self.assertEqual((patches["total"], patches["done"]), ("1", 1))
        self.assertLess(len(lines), 60, "one event per file would be hundreds of lines")
        for stage in stages:
            if stage["total"] != "-":
                self.assertEqual(stage["done"], int(stage["total"]), stage["label"])

    def test_an_unchanged_folder_says_so_before_the_final_summary(self):
        self.run_update()
        _result, stages, log, _lines = self.run_update()
        verifying = next(stage for stage in stages if stage["label"] == "Verifying prepared files")
        self.assertEqual(verifying["done"], int(verifying["total"]))
        self.assertGreater(int(verifying["total"]), EXTRA_SCRIPTS)
        self.assertIn("==> Prepared game is already up to date; nothing to change", log)
        self.assertLess(log.index("==> Prepared game is already up to date; nothing to change"),
                        next(i for i, line in enumerate(log) if line.startswith("==> Prepared game: current")))
        self.assertNotIn("Applying incremental update", [stage["label"] for stage in stages])

    def test_a_changed_script_reports_the_staging_and_the_update(self):
        self.run_update()
        script = self.setup.mod / "Script" / "ItTakesOne" / "ItoLog.as"
        script.write_text(script.read_text(encoding="utf-8") + "\n// changed\n", encoding="utf-8")
        _result, stages, _log, _lines = self.run_update()
        applied = next(stage for stage in stages if stage["label"] == "Applying incremental update")
        self.assertEqual((applied["total"], applied["done"]), ("1", 1))
        self.assertTrue(any(stage["label"] == "Staging changed files" for stage in stages))

    def test_the_game_check_is_not_a_stage_that_goes_through_the_files(self):
        _result, stages, _log, _lines = self.run_update()
        self.assertEqual([stage["label"] for stage in stages if stage["label"].startswith(("Identifying", "Verifying fingerprints"))], [])


def run_powershell(script: str, **env) -> subprocess.CompletedProcess:
    return subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True, timeout=60,
                          env={**os.environ, **env}, stdin=subprocess.DEVNULL)


class BarTests(unittest.TestCase):
    def render(self, interactive: bool, lines: list[str]) -> dict:
        feed = "; ".join(f"[void](Receive-ItoProgress $p '{line}')" for line in lines)
        script = (f". '{PROGRESS_PS1}'; $script:console = New-Object Collections.Generic.List[string]; "
                  "$script:log = New-Object Collections.Generic.List[string]; "
                  f"$p = New-ItoProgress ${str(interactive).lower()} {{ param($t) $script:console.Add($t) }} {{ param($t) $script:log.Add($t) }}; "
                  f"{feed}; "
                  "@{ console = @($script:console); log = @($script:log) } | ConvertTo-Json -Compress -Depth 3")
        result = run_powershell(script)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def test_the_percentage_and_counts_come_from_the_events(self):
        script = (f". '{PROGRESS_PS1}'; "
                  "$s = [pscustomobject]@{ Label = 'Verifying prepared files'; Total = 200; Done = 50 }; Format-ProgressLine $s 0; "
                  "$s.Total = $null; $s.Done = 7; Format-ProgressLine $s 0")
        result = run_powershell(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        known, unknown = result.stdout.splitlines()
        self.assertIn(" 25%", known)
        self.assertIn("50 / 200", known)
        self.assertIn("[######------------------]", known)
        self.assertNotIn("%", unknown)
        self.assertIn("7 files", unknown)

    def test_interactive_ticks_redraw_one_line_and_the_log_gets_one_line_per_stage(self):
        events = [f"{progress.PREFIX}stage total=100 label=Verifying prepared files"]
        events += [f"{progress.PREFIX}tick done={n}" for n in range(1, 101)]
        events += [f"{progress.PREFIX}end done=100"]
        out = self.render(True, events)
        self.assertGreaterEqual(len(out["console"]), 2)
        self.assertTrue(all(chunk.startswith("\r") for chunk in out["console"]))
        self.assertEqual(len(out["log"]), 1)
        self.assertRegex(out["log"][0], r"^    Verifying prepared files: 100 / 100 in \d+\.\ds$")
        self.assertNotIn("\r", out["log"][0])

    def test_plain_mode_prints_a_start_line_and_a_finish_line_without_control_characters(self):
        events = [f"{progress.PREFIX}stage total=100 label=Applying patches"]
        events += [f"{progress.PREFIX}tick done={n}" for n in range(1, 101)]
        events += [f"{progress.PREFIX}end done=100"]
        out = self.render(False, events)
        self.assertEqual(out["console"], [])
        self.assertEqual(len(out["log"]), 2)
        self.assertEqual(out["log"][0], "    Applying patches (100 items)")
        for line in out["log"]:
            self.assertNotRegex(line, r"[\r\x00-\x08]")


class BuildCliProgressTests(unittest.TestCase):
    def setUp(self):
        self._dir = isolated_dir("progresscli")
        self.root = self._dir.__enter__()
        self.setup = SyntheticSetup(self.root)
        self.profiles = self.root / "profiles.json"
        common.write_json(self.profiles, self.setup.profiles)
        self.logs = self.root / "logs"
        self.original = tree_digest(self.setup.game)
        self.setup.__enter__()

    def tearDown(self):
        try:
            self.assertEqual(tree_digest(self.setup.game), self.original, "the synthetic original install changed")
        finally:
            self.setup.__exit__(None, None, None)
            self._dir.__exit__(None, None, None)

    def build(self, animate: str):
        env = {**os.environ, "ITO_PROFILES": str(self.profiles), "ITO_MOD": str(self.setup.mod), "ITO_PROGRESS_ANIMATE": animate}
        return subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-File", str(BUILD), "-Game", str(self.setup.game),
                               "-Prepared", str(self.setup.out), "-LogDirectory", str(self.logs)],
                              env=env, capture_output=True, timeout=180, stdin=subprocess.DEVNULL)

    def latest_log(self) -> str:
        text = sorted((self.logs / "build").glob("build_*.log"))[-1].read_text(encoding="utf-8", errors="replace")
        return text.replace("\r\n", "\n")

    def assertCleanLog(self, text: str):
        self.assertNotIn("\r", text)
        self.assertNotIn(progress.PREFIX.strip(), text)
        self.assertNotRegex(text, r"\[#*-+#*\]")

    def test_plain_output_names_every_stage_and_the_log_is_clean(self):
        result = self.build("0")
        result.stdout = result.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n")
        self.assertEqual(result.returncode, 0, result.stdout)
        for text in ("Scanning game files", "Copying files and creating hardlinks: ", "Applying patches: 1 / 1",
                     "Recording checksums: ", "Final verification: ", "Prepared game: complete"):
            self.assertIn(text, result.stdout)
        self.assertNotIn(progress.PREFIX.strip(), result.stdout)
        self.assertNotIn("\r", result.stdout)
        log = self.latest_log()
        self.assertIn("Copying files and creating hardlinks: ", log)
        self.assertCleanLog(log)
        self.assertEqual(sorted(p.name for p in (self.logs / "build").glob("build_*.log")), ["build_001.log"])

    def test_the_animated_bar_stays_out_of_the_log(self):
        result = self.build("1")
        result.stdout = result.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("\r", result.stdout)
        self.assertRegex(result.stdout, r"\[#*-*\] +\d+%")
        self.assertNotIn(progress.PREFIX.strip(), result.stdout)
        log = self.latest_log()
        self.assertIn("Applying patches: 1 / 1", log)
        self.assertCleanLog(log)

    def test_an_unchanged_folder_reports_it_and_proceeds(self):
        self.assertEqual(self.build("0").returncode, 0)
        result = self.build("0")
        result.stdout = result.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("Prepared game is already up to date; nothing to change", result.stdout)
        self.assertLess(result.stdout.index("already up to date"), result.stdout.index("Files: 0 added"))
        self.assertEqual(prepare_game.verify(self.setup.game, self.setup.out), [])


if __name__ == "__main__":
    unittest.main()
