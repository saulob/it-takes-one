"""build.ps1 end to end on a synthetic install. The game executable is replaced by a harmless PowerShell command."""
import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

from helpers import ROOT, TARGET_SCRIPT, SyntheticSetup, common, isolated_dir, prepare_game, tree_digest

PWSH = shutil.which("pwsh") or shutil.which("powershell")
BUILD = ROOT / "tools" / "build.ps1"
# The real `as_compile check`, approval cache included; only the game's compile is replaced.
STAND_IN_COMPILER = r'''
import json, os, sys
from pathlib import Path
sys.path.insert(0, os.environ["ITO_TEST_TOOLS"])
import as_compile as ac
plan = json.loads(Path(os.environ["ITO_FAKE_COMPILE"]).read_text(encoding="utf-8"))

def compile_tree(*args, **kwargs):
    with open(plan["calls"], "a", encoding="utf-8") as calls:
        calls.write("compile\n")
    if plan["code"] is None:
        raise RuntimeError("the compiler crashed")
    return ac.Verdict(plan["code"], plan["summary"], plan["lines"])

ac.resolve_exe = lambda prepared: (ac.Probe("stand-in", 0, 0, 0, 0, 0, 0, 0, []), "stand-in compiler")
ac.compile_tree = compile_tree
sys.exit(ac.main(sys.argv[1:]))
'''


class BuildCliTests(unittest.TestCase):
    def setUp(self):
        self._dir = isolated_dir("buildcli")
        self.root = self._dir.__enter__()
        self.setup = SyntheticSetup(self.root)
        self.profiles = self.root / "profiles.json"
        common.write_json(self.profiles, self.setup.profiles)
        self.logs = self.root / "logs"
        self.saves = self.root / "saves"
        (self.saves / "Saved" / "SaveGames").mkdir(parents=True)
        (self.saves / "Settings.Nuts").write_bytes(b"save")
        self.sentinel = self.root / "started.txt"
        self.original = tree_digest(self.setup.game)
        self.children = []
        self.compiler = self.root / "stand_in_compiler.py"
        self.compiler.write_text(STAND_IN_COMPILER, encoding="utf-8")
        self.calls = self.root / "compiles.txt"
        self.verdict()
        self.setup.__enter__()

    def tearDown(self):
        for child in self.children:
            child.kill()
            child.wait()
        try:
            self.assertEqual(tree_digest(self.setup.game), self.original, "the synthetic original install changed")
        finally:
            self.setup.__exit__(None, None, None)
            self._dir.__exit__(None, None, None)

    def env(self):
        return {**os.environ, "ITO_PROFILES": str(self.profiles), "ITO_MOD": str(self.setup.mod), "ITO_SAVE_DIR": str(self.saves),
                "ITO_TEST_TOOLS": str(ROOT / "tools"), "ITO_FAKE_COMPILE": str(self.root / "compile_plan.json")}

    def verdict(self, code=0, summary="compiled: 3 modules, no errors", lines=()):
        common.write_json(self.root / "compile_plan.json",
                          {"code": code, "summary": summary, "lines": list(lines), "calls": str(self.calls)})

    def compiles(self):
        return len(self.calls.read_text(encoding="utf-8").splitlines()) if self.calls.is_file() else 0

    def build_log_text(self):
        return sorted((self.logs / "build").glob("build_*.log"))[-1].read_text(encoding="utf-8-sig")

    def build(self, *extra, run=False, command=None):
        arguments = [PWSH, "-NoProfile", "-NonInteractive", "-File", str(BUILD), "-Game", str(self.setup.game),
                     "-Prepared", str(self.setup.out), "-LogDirectory", str(self.logs)]
        if run:
            arguments += ["-RunGame", "-Compiler", str(self.compiler), "-Executable", PWSH, "-EngineArguments", "-NoProfile", "-NonInteractive", "-Command",
                          command or f"Set-Content -LiteralPath '{self.sentinel}' started"]
        arguments += list(extra)
        return subprocess.run(arguments, env=self.env(), capture_output=True, text=True, timeout=180, stdin=subprocess.DEVNULL)

    def session_logs(self):
        return sorted(p.name for p in self.logs.glob("it_takes_one_*.log")) if self.logs.is_dir() else []

    def test_build_without_run_never_starts_the_game(self):
        first = self.build()
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertIn("==> Checking game installation", first.stdout)
        self.assertIn("Prepared game: complete", first.stdout)
        second = self.build()
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertIn("==> Prepared game: current", second.stdout)
        self.assertIn("0 added, 0 updated, 0 restored, 0 removed", second.stdout)
        self.assertEqual(self.session_logs(), [])
        self.assertFalse(self.sentinel.exists())
        self.assertEqual(sorted(p.name for p in (self.logs / "build").glob("build_*.log")), ["build_001.log", "build_002.log"])
        self.assertEqual(prepare_game.verify(self.setup.game, self.setup.out), [])

    def test_compile_only_needs_a_known_executable_and_never_runs_an_unknown_one(self):
        result = self.build("-CompileOnly")
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn("==> Compiling the scripts with the game's AngelScript compiler (headless)", result.stdout)
        self.assertIn("no compile probe for this executable", result.stdout)
        self.assertFalse((self.setup.out.parent / ".ito_compile").exists())
        self.assertEqual(self.session_logs(), [])
        both = self.build("-CompileOnly", run=True)
        self.assertEqual(both.returncode, 2, both.stdout + both.stderr)
        self.assertFalse(self.sentinel.exists())

    def test_run_starts_the_executable_and_propagates_its_exit_code(self):
        result = self.build(run=True, command="exit 7")
        self.assertEqual(result.returncode, 7, result.stdout + result.stderr)
        self.assertIn("==> Launching It Takes One", result.stdout)
        self.assertEqual(self.session_logs(), ["it_takes_one_001.log"])
        self.assertIn("game exited with code 7", (self.logs / "it_takes_one_001.log").read_text(encoding="utf-8"))
        again = self.build(run=True)
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertIn("==> Prepared game: current", again.stdout)
        self.assertTrue(self.sentinel.exists())
        self.assertEqual(self.session_logs(), ["it_takes_one_001.log", "it_takes_one_002.log"])

    def test_run_imports_the_events_the_game_exported(self):
        events = self.saves / "Saved" / "SaveGames"
        (events / "ito_00001_Menu_old.sav").write_bytes(b"left over")
        os.utime(events / "ito_00001_Menu_old.sav", (1_000_000_000, 1_000_000_000))
        command = f"Set-Content -LiteralPath '{events}\\ito_00002_CharacterSelect_human_confirmed_Cody.sav' x"
        result = self.build(run=True, command=command)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        log = (self.logs / "it_takes_one_001.log").read_text(encoding="utf-8")
        self.assertIn("[ItTakesOne] [CharacterSelect] #00002 human confirmed Cody", log)
        self.assertEqual(list(events.glob("ito_*.sav")), [])
        self.assertTrue((self.logs / "ito_events" / "it_takes_one_001" / "ito_00002_CharacterSelect_human_confirmed_Cody.sav").is_file())
        self.assertTrue((self.logs / "ito_events" / "before_it_takes_one_001" / "ito_00001_Menu_old.sav").is_file())

    def test_compile_errors_and_missing_verdicts_block_the_run(self):
        error = "mod/Script/ItTakesOne/ItoSolo.as(216,30): error: Can't implicitly convert"
        cases = (("errors", 1, "compile failed: 1 errors", [error], 1),
                 ("no verdict", 3, "no verdict: the compile did not finish", [], 3),
                 ("crash", None, "", [], 3),
                 ("exit 0 without a verdict", 0, "nothing was decided", [], 3))
        for name, code, summary, lines, expected in cases:
            with self.subTest(name):
                self.verdict(code, summary, lines)
                result = self.build(run=True)
                self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
                self.assertIn("the game was not started", result.stdout)
                self.assertNotIn("==> Launching", result.stdout)
                log = self.build_log_text()
                for line in (*lines, summary or "RuntimeError: the compiler crashed", f"failure, exit code {expected}"):
                    self.assertIn(line, log)
                self.assertFalse(self.sentinel.exists())
                self.assertEqual(self.session_logs(), [])
        self.assertEqual(self.compiles(), len(cases))

    def test_run_reuses_an_approval_until_an_input_changes(self):
        warning = "mod/Script/ItTakesOne/ItoSolo.as(9,2): warning: hides a property"
        self.verdict(lines=[warning])
        for expected_compiles in (1, 1):
            result = self.build(run=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn(warning, result.stdout)
            self.assertIn(warning, self.build_log_text())
            self.assertEqual(self.compiles(), expected_compiles)
        self.assertIn("the compiler was not started", result.stdout)
        forced = self.build("-CompileOnly", "-Compiler", str(self.compiler))
        self.assertEqual(forced.returncode, 0, forced.stdout + forced.stderr)
        self.assertEqual(self.compiles(), 2)
        script = self.setup.mod / "Script" / "ItTakesOne" / "ItoLog.as"
        script.write_text(script.read_text(encoding="utf-8") + "\n// changed\n", encoding="utf-8")
        self.sentinel.unlink()
        self.verdict(1, "compile failed: 1 errors", ["ItoLog.as(1,1): error: x"])
        for expected_compiles in (3, 4):
            result = self.build(run=True)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertEqual(self.compiles(), expected_compiles)
        self.assertFalse(self.sentinel.exists())

    def test_a_stand_in_compiler_never_approves_the_real_game(self):
        result = self.build("-RunGame", "-Compiler", str(self.compiler))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(self.compiles(), 0)

    def test_a_failed_preparation_prevents_the_run(self):
        self.assertEqual(self.build().returncode, 0)
        manifest = common.read_json(self.setup.mod / "manifest.json")
        manifest["patches"][0]["patched_sha256"] = "0" * 64
        common.write_json(self.setup.mod / "manifest.json", manifest)
        before = tree_digest(self.setup.out)
        result = self.build(run=True)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("the game was not started", result.stdout)
        self.assertFalse(self.sentinel.exists())
        self.assertEqual(self.session_logs(), [])
        self.assertEqual(tree_digest(self.setup.out), before)
        self.assertEqual(prepare_game.read_marker(self.setup.out)["state"], "ready")

    def test_a_version_the_patches_do_not_fit_prevents_the_run(self):
        self.assertEqual(self.build().returncode, 0)
        (self.setup.game / "Nuts/Script" / TARGET_SCRIPT).write_bytes(b"class AExampleButton\r\n{\r\n\tint Other;\r\n}\r\n")
        self.original = tree_digest(self.setup.game)
        result = self.build(run=True)
        self.assertEqual(result.returncode, 3, result.stdout)
        self.assertFalse(self.sentinel.exists())
        self.assertEqual(self.session_logs(), [])

    def test_an_open_game_blocks_every_change_and_is_not_stopped(self):
        self.assertEqual(self.build().returncode, 0)
        probe = self.setup.out / "Nuts" / "Binaries" / "Win64" / "probe.exe"
        shutil.copy2(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "PING.EXE", probe)
        child = subprocess.Popen([str(probe), "-n", "60", "127.0.0.1"], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
        self.children.append(child)
        script = self.setup.mod / "Script" / "ItTakesOne" / "ItoLog.as"
        script.write_text(script.read_text(encoding="utf-8") + "\n// changed\n", encoding="utf-8")
        before = tree_digest(self.setup.out)
        for run in (False, True):
            with self.subTest(run=run):
                result = self.build(run=run)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("already running", result.stdout)
                self.assertEqual(tree_digest(self.setup.out), before)
        self.assertIsNone(child.poll())
        self.assertFalse(self.sentinel.exists())
        child.kill()
        child.wait()
        os.remove(probe)
        self.assertEqual(self.build().returncode, 0)

    def test_settings_arguments_reach_the_prepared_config(self):
        result = self.build("-Solo", "2", "-Scope", "0", "-CutsceneSkip", "0", "-Character", "cody", "-Follow", "1500")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        settings = prepare_game.read_marker(self.setup.out)["settings"]
        self.assertEqual((settings["solo"], settings["scope"], settings["cutscene_skip"], settings["preferred_character"], settings["companion_follow"]),
                         (2, 0, 0, 2, 1500))
        follow = self.build("-Solo", "2", "-Scope", "0", "-CutsceneSkip", "0", "-Character", "cody", "-Follow", "1500")
        self.assertIn("==> Prepared game: current", follow.stdout)
        changed = self.build()
        self.assertIn("1 updated", changed.stdout)


if __name__ == "__main__":
    unittest.main()
