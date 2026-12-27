"""tools/test.ps1: the sets, the selection and what counts as passed, failed or skipped. No group is run here."""
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import ROOT, isolated_dir

import as_compile
import processes

PWSH = shutil.which("pwsh") or shutil.which("powershell")
RUNNER = ROOT / "tools" / "test.ps1"
SETS = ("campaign-smoke", "campaign-regression", "companion-core", "checkpoint-recovery", "camera-control", "patch-integrity", "save-safety", "versions", "launcher-all", "bug-report-all", "updater-all", "itb-ne4nad", "linux-all", "release-all")
STEPS = re.findall(r"@\{ Name = '([\w-]+)'; Title = .*?\n?.*?Invoke-(?:UnitModule '(\w+)'|Python|LauncherPageTests|CompiledTests|Linux)", RUNNER.read_text(encoding="utf-8"))
LINUX_WORDS = {name: re.findall(r"'([^']+)'", words) for name, words in re.findall(r"Invoke-Linux '([\w-]+)' @\(([^)]*)\)", RUNNER.read_text(encoding="utf-8"))}
COMPILES = ("real-compile", "overlay-compile", "engine-prepare", "version-compile")
PROTON = ("linux-proton-setup", "proton-probe-windows", "linux-proton-runtime-60s", "linux-proton-startup-20s-crash", "linux-proton-processes", "linux-proton-isolation",
          "linux-proton-counterproofs-start", "linux-proton-counterproofs-session")
NAMED = ("linux-real-installs", "linux-appimage-final", *PROTON)
NAMES = [name for name, _ in STEPS if name not in COMPILES + NAMED]
LINUX = [name for name in NAMES if name.startswith("linux-")]


def powershell(code):
    script = f"Set-StrictMode -Version Latest; $ErrorActionPreference = 'Stop'; . '{ROOT / 'tools' / '_test_groups.ps1'}'; {code}"
    result = subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)
    if result.returncode:
        raise AssertionError(result.stdout + result.stderr)
    return json.loads(result.stdout)


def runner(*arguments):
    return subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-File", str(RUNNER), *arguments], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)


def windows(path):
    """As PowerShell writes it, also when this Python joins paths with /."""
    return str(path).replace("/", "\\")


def quoted(names):
    return "@(" + ", ".join(f"'{name}'" for name in names) + ")"


@unittest.skipUnless(PWSH, "PowerShell is not available")
class SelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cases = {name: [name] for name in SETS} | {"both": ["companion-core", "checkpoint-recovery"], "comma": ["companion-core,recall"], "wild": ["coop-*"],
                                                  "typo": ["recall", "campain-smoke"], "all": [], "old": ["patch*", "companion-*"]}
        cls.selected = powershell(f"$known = {quoted(NAMES)}; @{{ " + "; ".join(
            f"'{key}' = Select-ItoGroups $known {quoted(value)}" for key, value in cases.items()) + " } | ConvertTo-Json -Depth 5")

    def names(self, case):
        return self.selected[case]["Names"]

    def test_every_set_selects_known_groups_once(self):
        for name in SETS:
            with self.subTest(name):
                chosen = self.names(name)
                self.assertGreaterEqual(len(chosen), 3)
                self.assertEqual(len(chosen), len(set(chosen)))
                self.assertLessEqual(set(chosen), set(NAMES))
                self.assertNotIn(name, NAMES, "a set never shares its name with a group")

    def test_overlapping_sets_run_each_group_once_in_the_order_of_the_runner(self):
        both = self.names("both")
        self.assertEqual(both, [name for name in NAMES if name in set(self.names("companion-core")) | set(self.names("checkpoint-recovery"))])
        self.assertEqual(self.names("comma"), self.names("companion-core"))

    def test_patterns_still_select_groups_and_a_typo_is_reported(self):
        self.assertEqual(self.names("wild"), [name for name in NAMES if name.startswith("coop-")])
        self.assertEqual(self.names("old"), ["patcher", "companion-rules", "patch-compatibility", "companion-autonomy"], "a wildcard of an older command selects no set")
        self.assertEqual(self.names("all"), NAMES)
        self.assertEqual(self.selected["typo"]["Unmatched"], ["campain-smoke"])

    def test_the_regression_covers_every_test_of_the_campaign_matrix(self):
        groups = {module: name for name, module in STEPS if module}
        matrix = (ROOT / "docs" / "CAMPAIGN_MATRIX.md").read_text(encoding="utf-8")
        named = {groups[module] for module in re.findall(r"\| `(test_\w+)\.\w+` \|", matrix)}
        self.assertGreater(len(named), 20)
        self.assertLessEqual(named, set(self.names("campaign-regression")))

    def test_game_folders_repeat_only_the_groups_about_the_game(self):
        steps = "@(" + ", ".join(f"@{{ Name = '{name}'; Title = '{name}'; Run = {{ }} }}" for name in ("campaign-parity", "recall", "patch-compatibility")) + ")"
        expanded = powershell(f"$steps = {steps}; @{{ " + "; ".join(
            f"'{key}' = @(Expand-ItoGames $steps {quoted(games)} | ForEach-Object {{ $_.Name + '=' + $(if ($_.ContainsKey('Game')) {{ $_.Game }}) }})"
            for key, games in {"none": [], "one": ["A"], "two": ["A", "B"]}.items()) + " } | ConvertTo-Json -Depth 4")
        self.assertEqual(expanded["none"], ["campaign-parity=", "recall=", "patch-compatibility="])
        self.assertEqual(expanded["one"], ["campaign-parity=A", "recall=A", "patch-compatibility=A"])
        self.assertEqual(expanded["two"], ["campaign-parity@1=A", "campaign-parity@2=B", "recall@1=A", "recall@2=B", "patch-compatibility=A"])

    def test_no_set_compiles_or_builds(self):
        self.assertLessEqual(set(COMPILES), {name for name, _ in STEPS})
        self.assertFalse(set(COMPILES) & set(powershell(f"Get-ItoSetGroups 'campaign-regression' {quoted([*NAMES, *COMPILES])} | ConvertTo-Json")))
        for name in SETS:
            light = {"build-cli", "compile-harness"} if name != "release-all" else set()
            self.assertFalse({*COMPILES, *light} & set(self.names(name)), name)

    def test_the_release_sets_are_every_group_split_by_who_compiles(self):
        both = powershell(f"$known = {quoted([*NAMES, *COMPILES])}; @{{ all = Get-ItoSetGroups 'release-all' $known; compile = Get-ItoSetGroups 'release-compile' $known }} | ConvertTo-Json")
        self.assertEqual((both["all"], sorted(both["compile"])), (NAMES, sorted(COMPILES)))

    def test_a_release_set_names_the_versions_and_folders_it_lacks(self):
        profiles = json.loads((ROOT / "config" / "profiles.json").read_text(encoding="utf-8"))["profiles"]
        self.assertEqual(len(profiles), 5)
        listed = "@(" + ", ".join(f"[pscustomobject]@{{ id = '{item['id']}'; label = '{item['label']}' }}" for item in profiles) + ")"

        def folders(found):
            return "@(" + ", ".join(f"@{{ Folder = 'f{number}'; Profile = '{profile}'; Compatible = ${str(fits).lower()}; Info = @('folder', 'mod: why') }}"
                                    for number, (profile, fits) in enumerate(found)) + ")"
        ids, labels = [item["id"] for item in profiles], [item["label"] for item in profiles]
        cases = {"none": [], "steam": [(ids[0], True)], "all": [(name, True) for name in ids], "extra": [(ids[0], True), *[(name, True) for name in ids]],
                 "misfit": [*[(name, True) for name in ids[1:]], (ids[0], False)]}
        gaps = powershell(f"$p = {listed}; @{{ " + "; ".join(f"{name} = Get-ItoVersionGaps {folders(found)} $p" for name, found in cases.items()) + " } | ConvertTo-Json -Depth 4")
        self.assertEqual({name: gap["Missing"] for name, gap in gaps.items()}, {"none": labels, "steam": labels[1:], "all": [], "extra": [], "misfit": labels[:1]})
        self.assertEqual({name: gap["Refused"] for name, gap in gaps.items() if gap["Refused"]}, {"misfit": ["f4: mod: why"]})

    def test_folders_with_the_same_files_are_one_version_checked_once(self):
        folders = [("One", "a"), ("One", "a"), ("Two", "b"), ("One", "a"), ("unidentified", ""), ("unidentified", "")]
        given = ", ".join(f"@{{ Name = '{name}'; Content = '{content}' }}" for name, content in folders)
        joined = powershell(f"@(Join-ItoVersions @({given}) | ForEach-Object {{ $_.Name + '=' + $_.SameAs }}) | ConvertTo-Json")
        self.assertEqual(joined, ["One=", "One #2=One", "Two=", "One #3=One", "unidentified=", "unidentified #2="])

    def test_an_issue_selects_its_own_groups_and_repeats_only_the_version_checks(self):
        steps = "@(" + ", ".join(f"@{{ Name = '{name}'; Title = ''; Run = {{ }} }}" for name in ("menu", "api-compatibility")) + ")"
        found = powershell(f"$known = {quoted(NAMES)}; $issue = $script:ItoIssues[2]; $once = @($known | Where-Object {{ $_ -notin $issue.PerVersion }}); "
                           "$bad = @(foreach ($value in '9999', 'x', '2;3') { try { Get-ItoIssueNumbers $value; 'accepted' } catch { $_.Exception.Message } }); "
                           "@{ numbers = @(Get-ItoIssueNumbers '2,2'); groups = $issue.Groups; bad = $bad; "
                           f"names = @(Expand-ItoGames {steps} @('A', 'B') $once | ForEach-Object {{ $_.Name }}); "
                           "proofs = @(Get-ItoCounterproofs 'OK', 'counterproofs: 25 of 26 detected') } | ConvertTo-Json -Depth 4")
        self.assertEqual(found["numbers"], [2])
        self.assertLessEqual(set(found["groups"]), set(NAMES))
        self.assertTrue({"issue-2", "issue-2-mutations", "piston-hold", "menu"} <= set(found["groups"]))
        self.assertIn("issue 9999 has no tests of its own", found["bad"][0])
        self.assertTrue(all("not '" in text for text in found["bad"][1:]))
        self.assertEqual(found["names"], ["menu", "api-compatibility@1", "api-compatibility@2"])
        self.assertEqual(found["proofs"], [{"Detected": 25, "Total": 26}])

    def test_an_issue_refuses_a_filter_and_an_unknown_number_before_any_test(self):
        for arguments, message in ((("-Issue", "2", "-Filter", "menu"), "cannot be combined"), (("-Issue", "9999"), "no tests of its own")):
            result = runner(*arguments)
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertIn(message, result.stdout)

    def test_every_test_module_belongs_to_a_group(self):
        modules = {path.stem for path in (ROOT / "tests").glob("test_*.py")}
        linux = {word.partition(".")[0] for words in LINUX_WORDS.values() for word in words if word.startswith("test_")}
        # Run on Windows by a Linux group, which first asks the Linux host for the command they start.
        beside = {"test_linux_parity", "test_itb_ne4nad_linux"}
        self.assertEqual(modules - {module for _, module in STEPS} - linux - beside, set())
        for module in beside:
            self.assertIn(f"Invoke-UnitModule '{module}'", RUNNER.read_text(encoding="utf-8"))

    def test_every_linux_group_asks_for_tests_of_its_own_and_no_class_is_left_out(self):
        self.assertEqual(sorted(LINUX_WORDS), sorted(name for name in (*LINUX, *NAMED) if name.startswith("linux-")))
        self.assertEqual({name for name, words in LINUX_WORDS.items() if words[0] == "proton"}, {name for name in PROTON if name.startswith("linux-")} - {"linux-proton-setup"})
        self.assertEqual([name for name, words in LINUX_WORDS.items() if words[0] == "proton-setup"], ["linux-proton-setup"])
        asked = [word for words in LINUX_WORDS.values() for word in words if word.startswith("test_")]
        self.assertEqual(len(asked), len(set(asked)))
        for path in (ROOT / "tests").glob("test_linux_*.py"):
            named = {word.partition(".")[2] for word in asked if word.startswith(f"{path.stem}.")}
            if named:
                source = path.read_text(encoding="utf-8")
                self.assertEqual(named, set(re.findall(r"^class (\w+Tests)\(", source, re.M)), path.name)
        programs = [tuple(words[1:]) for words in LINUX_WORDS.values() if words[0] == "program"]
        self.assertEqual(sorted(programs), [("ito-launcher-tests", "--bug-report"), ("ito-launcher-tests", "--deck"), ("ito-launcher-tests", "--launcher"), ("ito-launcher-tests", "--updates"),
                                            ("ito-linux-tests", "--launcher"), ("ito-linux-tests", "--updates")])

    def test_the_linux_issue_takes_both_systems_and_builds_first(self):
        found = powershell("@{ issue = $script:ItoIssues[1]; second = [bool]$script:ItoIssues[2]['Build']; linux = $script:ItoLinuxGroups; named = $script:ItoNamedGroups } | ConvertTo-Json -Depth 4")
        self.assertTrue(found["issue"]["Build"])
        self.assertFalse(found["second"])
        self.assertEqual((sorted(found["linux"]), sorted(found["named"])), (sorted(LINUX), sorted(NAMED)))
        self.assertLessEqual({*LINUX, "launcher-ui", "launcher-deck", "updater-install", "multiversion"}, set(found["issue"]["Groups"]))
        self.assertLessEqual(set(found["issue"]["Groups"]), set(NAMES))
        self.assertFalse(set(NAMED) & set(found["issue"]["Groups"]))

    def test_the_real_proton_is_a_set_of_its_own_and_in_no_other(self):
        found = powershell(f"$every = {quoted([*NAMES, *COMPILES, *NAMED])}; $sets = @{{}}; foreach ($set in $script:ItoGroupSets.Keys) {{ $sets[$set] = @(Get-ItoSetGroups $set $every) }}; $sets | ConvertTo-Json -Depth 4")
        self.assertEqual(sorted(found["linux-proton-real"]), sorted(PROTON))
        self.assertEqual({name for name, groups in found.items() if set(groups) & set(NAMED)}, {"linux-proton-real"})

    def test_what_was_proved_is_told_for_each_way_of_starting(self):
        suites = "; ".join(f"New-ItoSuite '{name}' '{name}' '' '' $null" for name in ("launcher", "linux-ui", "linux-game-launch", "linux-proton-setup", "linux-proton-runtime-60s", "linux-proton-isolation"))
        runner_file = ROOT / "tools" / "_test_runner.ps1"
        found = powershell(f". '{runner_file}'; $s = @({suites}); foreach ($one in $s) {{ $one.State = 'PASS' }}; $all = @(Get-ItoEvidenceLines $s); $s[4].State = 'BLOCKED'; "
                           "@{ all = $all; blocked = @(Get-ItoEvidenceLines $s); setup = @(Get-ItoEvidenceLines @($s[3])) } | ConvertTo-Json -Depth 4")
        lines = {key: dict(re.split(r":\s+", line, maxsplit=1) for line in value) for key, value in found.items()}
        self.assertEqual([lines["all"][kind] for kind in ("Windows native", "Linux native", "Proton, stand-in", "GE-Proton, real", "Steam Linux Runtime, real")],
                         ["passed, 1 suite(s)"] * 3 + ["passed, 2 suite(s)"] * 2)
        self.assertEqual(lines["blocked"]["GE-Proton, real"], "1 of 2 suites passed; linux-proton-runtime-60s BLOCKED")
        self.assertEqual(lines["setup"]["GE-Proton, real"], "not in this run", "a download proves nothing about a start")
        for kind in ("Official Proton, real", "Steam client, real", "Steam Deck hardware"):
            self.assertTrue(all(value[kind].startswith("not executed") for value in lines.values()))

    def test_no_module_runs_in_two_groups_and_no_name_is_used_twice(self):
        modules = [module for _, module in STEPS if module]
        self.assertEqual((len(NAMES), len(modules)), (len(set(NAMES)), len(set(modules))))


@unittest.skipUnless(PWSH, "PowerShell is not available")
class ResultTests(unittest.TestCase):
    OUTPUTS = {
        "pass": (0, ["test_a (m.T.test_a) ... ok", "Ran 1 test in 0.1s", "OK"]),
        "partial": (0, ["test_a (m.T.test_a) ... ok", "test_b (m.T.test_b) ... skipped 'game not installed'", "Ran 2 tests in 0.1s", "OK (skipped=1)"]),
        "skip": (0, ["test_b (m.T.test_b) ... skipped 'game not installed'", "Ran 1 test in 0.1s", "OK (skipped=1)"]),
        "class_skip": (0, ["setUpClass (m.T) ... skipped 'log 049 not available'", "Ran 0 tests in 0.0s", "NO TESTS RAN (skipped=1)"]),
        "empty": (0, ["Ran 0 tests in 0.0s", "NO TESTS RAN"]),
        "fail": (1, ["test_a (m.T.test_a) ... FAIL", "test_b (m.T.test_b) ... skipped \"it's missing\"", "Ran 2 tests in 0.1s", "FAILED (failures=1, skipped=1)"]),
        "silent": (0, [""]), "broken": (5, []), "all_skipped_by_subtest": (0, ["test_a (m.T.test_a) ... ok", "Ran 1 test in 0.1s", "OK (skipped=3)"]),
        "lint": (0, ["lint ok"])}

    @classmethod
    def setUpClass(cls):
        def lines(output):
            return "@(" + ", ".join("'" + line.replace("'", "''") + "'" for line in output) + ")"
        parts = "; ".join(f"'{name}' = Get-ItoGroupResult {lines(output)} {code}" for name, (code, output) in cls.OUTPUTS.items())
        cls.results = powershell(f"$r = @{{ {parts} }}; $codes = @{{ passed = Get-ItoTestExitCode @($r.pass, $r.skip); failed = Get-ItoTestExitCode @($r.pass, $r.fail); "
                                 "nothing = Get-ItoTestExitCode @($r.skip, $r.class_skip); mixed = Get-ItoTestExitCode @($r.skip, $r.partial, $r.pass); all = Get-ItoTestExitCode @($r.skip, $r.pass, $r.partial, $r.fail); "
                                 "failskip = Get-ItoTestExitCode @($r.fail, $r.skip); none = Get-ItoTestExitCode @() }; foreach ($n in @($r.Keys)) { $r[$n] | Add-Member Name $n }; "
                                 "@{ results = $r; codes = $codes; missing = @(Get-ItoMissing @($r.pass, $r.partial, $r.skip, $r.class_skip)) } | ConvertTo-Json -Depth 6")

    def test_skipped_is_never_passed_and_an_empty_group_fails(self):
        status = {name: result["Status"] for name, result in self.results["results"].items()}
        self.assertEqual(status, {"pass": "pass", "partial": "pass", "skip": "skip", "class_skip": "skip", "empty": "fail", "fail": "fail", "lint": "pass",
                                  "silent": "fail", "broken": "fail", "all_skipped_by_subtest": "pass"})

    def test_skipped_tests_keep_their_name_and_reason(self):
        results = self.results["results"]
        self.assertEqual((results["partial"]["Ran"], results["partial"]["Skipped"]), (2, 1))
        self.assertEqual(results["partial"]["Skips"], [{"Test": "test_b (m.T.test_b)", "Reason": "game not installed"}])
        self.assertEqual(results["class_skip"]["Skips"][0]["Reason"], "log 049 not available")
        self.assertEqual((results["fail"]["Skipped"], results["fail"]["Skips"][0]["Reason"]), (1, "it's missing"))

    def test_missing_dependencies_are_named_with_the_groups_they_affect(self):
        self.assertEqual(self.results["missing"], ["game not installed (2 skipped in partial, skip)", "log 049 not available (1 skipped in class_skip)"])

    def test_exit_codes(self):
        self.assertEqual(self.results["codes"], {"passed": 0, "failed": 1, "nothing": 3, "mixed": 0, "all": 1, "failskip": 1, "none": 3})


# The failed checks of run_074, as the launcher tests printed them.
RUN_074_CHECK = ('  FAILED launcher_tests.cpp:1590: BodyOverflow().x == 0.0f && (!reports || stage.report.loading() == '
                 '(scene.name == std::string_view("report-loading")))')
UI_TEST = "bug report: the page at 100, 150 and 225 percent without a window"
RUN_074_OUTPUT = ["bug report: the description", "bug report: the description ... ok (0 ms)", UI_TEST, *[RUN_074_CHECK] * 14, f"{UI_TEST} ... FAIL (13375 ms)",
                  "bug report: keyboard only", "bug report: keyboard only ... ok (1328 ms)", "Ran 8 tests", "FAILED"]
CASE_CHECK = "  FAILED launcher_tests.cpp:1606: the page scrolls sideways: expected 0 px, found 0.5 px"
CASE_OUTPUT = [UI_TEST, f"{CASE_CHECK} [page report 2430x1643 at 225%]", f"{CASE_CHECK} [page report-empty 2025x1260 at 225%]", f"{UI_TEST} ... FAIL (9 ms)",
               "Ran 1 tests", "FAILED"]


# The two failing suites of run_077, as they were printed.
RUN_077_HELPER = """update from 0.1.0 to 0.1.1
locked file: complete rollback
locked obsolete file: complete rollback
refused jobs
  player settings
  logs
  bug report receipts
  a mod pak
  parent folder
  absolute path
  launcher missing from the manifest
  FAIL launcher\\tests\\update_helper_tests.cpp:453  RunToEnd(s) == 4
  FAIL launcher\\tests\\update_helper_tests.cpp:459  log.find("exit code: 4") != std::string::npos
  restart outside the installation
concurrent update refused
helper killed during replacement: recovery from the installation
recovery that cannot be handed over
recovery refused while the installation is being updated
launcher and helper agree on their arguments
helper DLL search
current directory leaves the DLL search
208 checks, 2 failures""".split("\n")
BANNER_TEST = "update: the banner at 100, 150 and 225 percent without a window"
BANNER_CHECK = ("  FAILED launcher_tests.cpp:2105: box.Min.x >= 0.0f && box.Max.x <= static_cast<float>(screen.width) "
                "&& box.Min.y >= 0.0f && box.Max.y <= header")
BANNER_CASES = [f"update banner v0.2.0 {screen}" for screen in ("1080x730 at 100%", "1620x1095 at 150%", "900x560 at 100%", "1350x850 at 150%", "2025x1260 at 225%")]
RUN_077_BANNER = [BANNER_TEST, *[f"{BANNER_CHECK} [{case}]" for case in BANNER_CASES], f"{BANNER_TEST} ... FAIL (1828 ms)",
                  "update: by keyboard, and a download that fails", "update: by keyboard, and a download that fails ... ok (719 ms)", "Ran 2 tests", "FAILED"]
# What the banner test prints for the overflow of run_079.
OVERFLOW_CASE = ("update banner, available after a failed update 2430x1643 at 225%: room 1426.0x152.0, needs 1440.0x152.5, over 14.0x0.5 "
                 "(the vertical scrollbar takes width); banner x 940.0..2380.0 y 41.0..193.0, header 238.2, name ends 471.8")
# What the helper's tests print now for the first of those failures.
HELPER_OUTPUT = ["refused jobs", "  launcher missing from the manifest",
                 "  FAILED update_helper_tests.cpp:454: the helper's exit code [launcher missing from the manifest: expected 4, found 7]",
                 "    helper log: install result: Could not start the program (2).", "refused jobs ... FAIL (900 ms)", "Ran 11 tests", "FAILED"]


SYNTHETIC = '''
import os, subprocess, sys, tempfile, time
from pathlib import Path
mode, shared = sys.argv[1], Path(sys.argv[2])
for stream in (sys.stdout, sys.stderr):
    stream.reconfigure(encoding="utf-8")
def passed():
    print("test_a (m.T.test_a) ... ok\\nRan 1 test in 0.1s\\nOK")
print("temp=" + tempfile.gettempdir(), flush=True)
print("game=" + os.environ.get("ITO_GAME", ""), flush=True)
if mode == "pass":
    print("to stderr \\u00fc", file=sys.stderr)
    passed()
elif mode.startswith("meet"):
    (shared / mode).touch()
    other = shared / ("meet_b" if mode == "meet_a" else "meet_a")
    deadline = time.monotonic() + 20
    while not other.exists():
        if time.monotonic() > deadline:
            sys.exit("the other suite never ran at the same time")
        time.sleep(0.05)
    passed()
elif mode == "fail":
    print("FAIL: test_a (m.T.test_a)\\nAssertionError: 1 != 2\\nRan 1 test\\nFAILED (failures=1)", file=sys.stderr)
    sys.exit(1)
elif mode == "checks":
    sys.stdout.write((shared.parent / "checks.txt").read_text(encoding="utf-8"))
    sys.exit(1)
elif mode == "skip":
    print("test_a (m.T.test_a) ... skipped 'game not installed'\\nRan 1 test\\nOK (skipped=1)")
elif mode == "folders":
    print("result of A: INSTALLED 291 patches\\nresult of B: FAILED AssertionError: 1 != 2\\nFAIL: test_a (m.T.test_a)\\nAssertionError: 1 != 2\\nRan 1 test\\nFAILED (failures=1)")
    sys.exit(1)
elif mode == "undecided":
    print("result: no verdict: the breakpoint was never hit")
    sys.exit(3)
elif mode == "refused":
    print("result: compile failed: 2 errors")
    sys.exit(1)
elif mode == "prepared":
    print("result of A: COMPILED 100 bytes\\nresult of B: NOT SUPPORTED the program cannot be read")
    passed()
elif mode == "needs":
    print("BLOCKED: no Proton here")
    sys.exit(3)
elif mode == "long":
    print("test_a (m.T.test_a) ... @@ito-now Proton real | Runtime stability | 23/60 s\\n@@ito-now Proton real | Runtime stability | 24/60 s\\nok\\nRan 1 test in 0.1s\\nOK")
elif mode == "crash":
    os._exit(-1073741819)
elif mode in ("source", "huge", "traceback", "two", "unicode"):
    import unittest
    SOURCE = "".join(f"line_{n} = 'padding of a source file'\\n" for n in range(1000))

    def nested(depth):
        if depth:
            nested(depth - 1)
        else:
            raise ValueError("\\n".join(f"message line {n}" for n in range(300)))

    class source(unittest.TestCase):
        def test_hint(self):
            self.assertIn("elif wanted:", SOURCE)

    class huge(unittest.TestCase):
        def test_huge(self):
            raise AssertionError("x" * 100000)

    class traceback(unittest.TestCase):
        def test_chained(self):
            try:
                1 / 0
            except ZeroDivisionError:
                raise RuntimeError("raised while handling")

        def test_deep(self):
            nested(30)

    class two(unittest.TestCase):
        def test_first(self):
            self.assertEqual(1, 2)

        def test_second(self):
            self.assertTrue(False, "the second reason")

    class unicode(unittest.TestCase):
        def test_ação(self):
            self.fail("não encontrado ✓ 中文 😀 " * 40)

    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(globals()[mode]))
    sys.exit(0 if result.wasSuccessful() else 1)
elif mode == "residue":
    Path(tempfile.gettempdir(), "left").touch()
    passed()
elif mode == "hang":
    child = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(60)"])
    (shared / "child.pid").write_text(str(child.pid))
    print("started", flush=True)
    time.sleep(60)
'''

HARNESS = '''
param([string]$Spec)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
foreach ($name in '_common', '_progress', '_test_groups', '_test_history', '_test_runner', '_test_report') { . (Join-Path '@TOOLS@' "$name.ps1") }
$plan = [IO.File]::ReadAllText($Spec) | ConvertFrom-Json
$suites = @(foreach ($item in $plan.suites) {
        $command = [pscustomobject]@{ File = $plan.python; Arguments = @('-I', '-B', '-u', $plan.script, $item.mode, $plan.shared); PathPrefix = ''; Blocked = $item.blocked }
        if ($item.mode -eq 'broken') { $command = $null }
        New-ItoSuite $item.name ($item.name -replace '@.*$', '') $item.version 'Synthetic' $command @{ ITO_GAME = $item.version } '' $item.limit $item.alone $item.gate
    })
$versions = @($plan.versions | ForEach-Object {
        $version = @{ Info = @("folder $($_.Name)") }
        $_.PSObject.Properties | ForEach-Object { $version[$_.Name] = $_.Value }
        $version
    })
$run = Invoke-ItoTestRun $suites $plan.root $plan.jobs $versions 'synthetic command' 'Synthetic validation'
exit $run.ExitCode
'''


def suite(name, mode, version="", limit=60, alone=False, gate=False, blocked=""):
    return {"name": name, "mode": mode, "version": version, "limit": limit, "alone": alone, "gate": gate, "blocked": blocked}


class Synthetic:
    def __init__(self, folder):
        self.folder = folder
        self.root = folder / "logs"
        self.script = folder / "synthetic.py"
        self.script.write_text(SYNTHETIC, encoding="utf-8")
        self.harness = folder / "harness.ps1"
        self.harness.write_text(HARNESS.replace("@TOOLS@", str(ROOT / "tools")), encoding="utf-8")
        self.temp = folder / "temp"
        self.temp.mkdir()
        self.count = 0

    def spec(self, suites, jobs=1, versions=()):
        self.count += 1
        shared = self.folder / f"shared{self.count}"
        shared.mkdir()
        path = self.folder / f"spec{self.count}.json"
        path.write_text(json.dumps({"python": sys.executable, "script": str(self.script), "shared": str(shared), "root": str(self.root),
                                    "jobs": jobs, "suites": suites,
                                    "versions": [item if isinstance(item, dict) else {"Name": item} for item in versions]}), encoding="utf-8")
        return path, shared

    def command(self, spec):
        return [PWSH, "-NoProfile", "-NonInteractive", "-File", str(self.harness), str(spec)]

    def environment(self):
        return dict(os.environ, TMP=str(self.temp), TEMP=str(self.temp), ITO_PROGRESS_ANIMATE="0")

    def run(self, suites, jobs=1, versions=()):
        spec, shared = self.spec(suites, jobs, versions)
        result = subprocess.run(self.command(spec), capture_output=True, text=True, timeout=90, env=self.environment(), stdin=subprocess.DEVNULL)
        return result, self.latest(), shared

    def latest(self):
        return sorted(self.root.glob("run_*"))[-1]


def summary(run):
    data = json.loads((run / "summary.json").read_text(encoding="utf-8-sig"))
    data["by_name"] = {item["name"]: item for item in data["suites"]}
    return data


def wait_until(condition, seconds=20):
    deadline = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError("condition not met in time")
        time.sleep(0.1)


@unittest.skipUnless(PWSH and os.name == "nt", "Windows PowerShell is not available")
class RunTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = isolated_dir("runner")
        folder = directory.__enter__()
        cls.addClassCleanup(directory.__exit__, None, None, None)
        cls.synthetic = Synthetic(folder)
        suites = [suite("meet@1", "meet_a", "v1"), suite("meet@2", "meet_b", "v2"), suite("good@1", "pass", "v1"), suite("good@2", "pass", "v2"),
                  suite("bad", "fail", "v2"), suite("absent", "skip", "v1"), suite("crashes", "crash"), suite("leaves", "residue"),
                  suite("hangs", "hang", limit=4), suite("unbuilt", "pass", blocked="not compiled"), suite("after", "pass", "v1")]
        cls.result, cls.folder, cls.shared = cls.synthetic.run(suites, jobs=3, versions=("v1", "v2"))
        cls.summary = summary(cls.folder)

    def status(self, name):
        return self.summary["by_name"][name]["status"]

    def log(self, name):
        return Path(self.summary["by_name"][name]["log"]).read_text(encoding="utf-8")

    def test_every_status_is_counted_apart_and_one_failure_stops_nothing(self):
        expected = {"meet@1": "PASS", "meet@2": "PASS", "good@1": "PASS", "good@2": "PASS", "bad": "FAIL", "absent": "SKIPPED", "crashes": "CRASHED",
                    "leaves": "FAIL", "hangs": "TIMEOUT", "unbuilt": "BLOCKED", "after": "PASS"}
        self.assertEqual({name: self.status(name) for name in expected}, expected, self.result.stdout + self.result.stderr)
        self.assertEqual((self.result.returncode, self.summary["result"]), (1, "FAILED"))
        for line in ("Test suites: 11", "Passed: 5", "Failed: 2", "Crashed: 1", "Timed out: 1", "Blocked: 1", "Skipped: 1", "Not run: 0"):
            self.assertIn(line, self.result.stdout)

    def test_a_failure_names_the_suite_version_reason_code_error_and_log(self):
        report = (self.folder / "summary.txt").read_text(encoding="utf-8-sig")
        block = report[report.index("\nbad\n") + 1:].split("\n\n")[0]
        for text in ("Affected versions: 1", "Test: test_a", "Reason: AssertionError: 1 != 2", "Exit code: 1", "Log (v2): ", "bad_v2.log"):
            self.assertIn(text, block)
        for name, text in (("leaves", "Reason: test residue left in "), ("hangs", "Reason: TIMEOUT: no result within 4 s"), ("crashes", "Status: CRASHED")):
            self.assertIn(text, report[report.index(f"\n{name}\n"):].split("\n\n")[0])

    def test_each_version_has_its_own_result(self):
        report = (self.folder / "summary.txt").read_text(encoding="utf-8-sig")
        self.assertIn("v1: PASSED (3 of 4 suites passed)", report)
        self.assertIn("v2: FAILED (2 of 3 suites passed)", report)

    def test_equal_folders_share_one_result_and_a_compile_names_its_engine(self):
        versions = [{"Name": "v1", "Main": True, "SameAs": ""}, {"Name": "v1 #2", "Main": True, "SameAs": "v1"}, {"Name": "v2", "Main": False, "SameAs": ""},
                    {"Name": "v3", "Main": False, "SameAs": ""}]
        suites = [suite("good@1", "pass", "v1"), suite("good@2", "pass", "v2"), suite("good@3", "pass", "v3"), suite("real-compile", "pass"), suite("version-compile", "pass", "v2")]
        result, folder, _shared = self.synthetic.run(suites, jobs=2, versions=versions)
        report = (folder / "summary.txt").read_text(encoding="utf-8-sig")
        for line in ("Versions: 3", "Installations: 4", "v1 #2: PASSED (1 of 1 suites passed, on v1)"):
            self.assertIn(line, result.stdout)
        blocks = {text.split(":")[0]: text for text in re.split(r"\n  (?=v)", report[report.index("VERSIONS"):])}
        self.assertIn("v1 #2: PASSED (1 of 1 suites passed, on v1)", blocks["v1 #2"])
        self.assertIn("same scripts, bindings and paks as v1", blocks["v1 #2"])
        for name in ("v1", "v1 #2"):
            self.assertIn("engine compile: COMPILED, by this version's own engine", blocks[name])
        self.assertIn("engine compile: COMPILED, by the main version's engine and bindings; this version's executable was not started", blocks["v2"])
        self.assertIn("engine compile: not run", blocks["v3"])

    def test_each_folder_and_each_compile_has_its_own_word(self):
        versions = [{"Name": "v1", "Folder": "A", "SameAs": ""}, {"Name": "v1 #2", "Folder": "B", "SameAs": "v1"}]
        suites = [suite("real-installs", "folders"), suite("real-compile", "undecided"), suite("overlay-compile", "refused"), suite("engine-prepare", "prepared"),
                  suite("version-compile", "pass", "v2", blocked="no engine")]
        _result, folder, _shared = self.synthetic.run(suites, jobs=2, versions=versions)
        report, data = (folder / "summary.txt").read_text(encoding="utf-8-sig"), summary(folder)
        self.assertEqual([item["results"] for item in data["versions"]],
                         [["real-installs: INSTALLED 291 patches", "engine-prepare: COMPILED 100 bytes"],
                          ["real-installs: FAILED AssertionError: 1 != 2", "engine-prepare: NOT SUPPORTED the program cannot be read"]])
        self.assertEqual(data["compilation"], ["real-compile: INCONCLUSIVE", "overlay-compile: FAILED", "engine-prepare: COMPILED where supported", "version-compile [v2]: NOT EXECUTED"])
        for line in ("      real-installs: FAILED AssertionError: 1 != 2", "  overlay-compile: FAILED", "  version-compile [v2]: NOT EXECUTED"):
            self.assertIn(f"\n{line}\n", report)

    def test_numbered_logs_keep_stdout_stderr_command_and_environment(self):
        self.assertEqual(self.folder.name, "run_001")
        text = self.log("good@2")
        for part in ("to stderr ü", "test_a (m.T.test_a) ... ok", "game=v2", "> ", "ITO_GAME=v2", "time limit 60 s", "PASS after"):
            self.assertIn(part, text)
        whole = (self.folder / "validation.log").read_text(encoding="utf-8")
        self.assertIn("[good@2] to stderr ü", whole)
        self.assertIn("Command: synthetic command", whole)

    def test_suites_run_at_the_same_time_with_their_own_temp_folders(self):
        folders = {name: re.search(r"^temp=(.+)$", self.log(name), re.M).group(1) for name in ("meet@1", "meet@2", "good@1", "good@2")}
        self.assertEqual(len(set(folders.values())), 4)
        self.assertEqual([name for name, folder in folders.items() if Path(folder).exists()], [])

    def test_a_time_limit_ends_the_whole_process_tree(self):
        child = int((self.shared / "child.pid").read_text())
        wait_until(lambda: child not in processes.executables(), 10)
        self.assertIn("TIMEOUT: no result within 4 s", self.log("hangs"))

    def test_a_cancelled_run_keeps_partial_results_and_leaves_no_process(self):
        spec, shared = self.synthetic.spec([suite("first", "pass"), suite("stuck", "hang"), suite("never", "pass")])
        runner_process = subprocess.Popen(self.synthetic.command(spec), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                                          env=self.synthetic.environment())
        try:
            wait_until(lambda: (shared / "child.pid").is_file() and (shared / "child.pid").read_text())
            child = int((shared / "child.pid").read_text())
        finally:
            runner_process.kill()
            runner_process.wait(10)
        wait_until(lambda: child not in processes.executables(), 10)
        data = summary(self.synthetic.latest())
        self.assertEqual(data["result"], "RUNNING")
        self.assertEqual(data["by_name"]["first"]["status"], "PASS")

    def test_stopping_the_pipeline_as_ctrl_c_does_writes_a_cancelled_summary(self):
        spec, shared = self.synthetic.spec([suite("first", "pass"), suite("stuck", "hang"), suite("never", "pass")])
        script = ("$ps = [PowerShell]::Create().AddScript('param($h, $s) & $h $s').AddArgument('" + str(self.synthetic.harness) + "').AddArgument('" + str(spec) + "');"
                  "$null = $ps.BeginInvoke(); $clock = [Diagnostics.Stopwatch]::StartNew();"
                  "while (-not (Test-Path -LiteralPath '" + str(shared / "child.pid") + "') -and $clock.Elapsed.TotalSeconds -lt 30) { Start-Sleep -Milliseconds 100 };"
                  "$ps.Stop(); $ps.Dispose()")
        subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True, timeout=60,
                       env=self.synthetic.environment(), stdin=subprocess.DEVNULL)
        data = summary(self.synthetic.latest())
        self.assertEqual(data["result"], "CANCELLED")
        self.assertEqual([item["status"] for item in data["suites"]], ["PASS", "CANCELLED", "NOT RUN"])
        child = int((shared / "child.pid").read_text())
        wait_until(lambda: child not in processes.executables(), 10)

    def test_a_failed_gate_blocks_the_rest(self):
        result, folder, _ = self.synthetic.run([suite("gate", "fail", gate=True), suite("dependent", "pass")], jobs=2)
        self.assertEqual([item["status"] for item in summary(folder)["suites"]], ["FAIL", "BLOCKED"], result.stdout)
        self.assertEqual(result.returncode, 1)

    def test_a_suite_that_finds_nothing_to_run_with_is_blocked_and_what_it_is_at_stays_out_of_the_log(self):
        result, folder, _ = self.synthetic.run([suite("needs", "needs"), suite("long", "long")])
        found = summary(folder)
        self.assertEqual((found["result"], result.returncode), ("INCOMPLETE", 3), result.stdout)
        self.assertEqual((found["by_name"]["needs"]["status"], found["by_name"]["needs"]["reason"]), ("BLOCKED", "no Proton here"))
        self.assertEqual(found["by_name"]["long"]["status"], "PASS")
        log = (folder / "validation.log").read_text(encoding="utf-8")
        self.assertNotIn("@@ito-now", log)
        self.assertNotIn("23/60 s", log)
        self.assertIn("test_a (m.T.test_a) ... ", log)

    def test_exit_codes_of_passed_incomplete_and_nothing_verified(self):
        for suites, code, state in (([suite("good", "pass")], 0, "PASSED"), ([suite("good", "pass"), suite("unbuilt", "pass", blocked="x")], 3, "INCOMPLETE"),
                                    ([suite("absent", "skip")], 3, "INCOMPLETE")):
            result, folder, _ = self.synthetic.run(suites)
            self.assertEqual((result.returncode, summary(folder)["result"]), (code, state), result.stdout + result.stderr)


@unittest.skipUnless(PWSH and os.name == "nt", "Windows PowerShell is not available")
class ReportTests(unittest.TestCase):
    """What a failing run puts on the terminal, and that the logs keep what it leaves out."""
    VERSIONS = ("v1", "v2", "v3", "v4", "v5")

    @classmethod
    def setUpClass(cls):
        directory = isolated_dir("report")
        folder = directory.__enter__()
        cls.addClassCleanup(directory.__exit__, None, None, None)
        cls.synthetic = Synthetic(folder)
        suites = [suite(f"same@{number}", "source", version) for number, version in enumerate(cls.VERSIONS, 1)]
        suites += [suite(mode, mode, "v1") for mode in ("huge", "traceback", "two", "unicode")] + [suite("fine", "pass", "v2")]
        cls.result, cls.folder, _ = cls.synthetic.run(suites, jobs=3, versions=cls.VERSIONS)
        cls.shown = cls.result.stdout
        cls.summary = summary(cls.folder)

    def block(self, name, text=None):
        text = self.shown if text is None else text
        return text[text.index(f"\n{name}\n") + 1:].split("\n\n")[0]

    def log(self, name):
        return Path(self.summary["by_name"][name]["log"]).read_text(encoding="utf-8")

    def test_a_source_file_and_a_huge_message_stay_out_of_the_terminal(self):
        self.assertLess(len(self.shown), 8000, self.shown)
        self.assertLess(max(map(len, self.shown.splitlines())), 320)
        for text in ("padding of a source file", "x" * 300, "message line 7", "Traceback (most recent call last):"):
            self.assertNotIn(text, self.shown)
        self.assertIn("Reason: AssertionError: 'elif wanted:' not found in (long value, see the log)", self.block("same"))
        self.assertRegex(self.block("huge"), r"Reason: AssertionError: x{100,}\.\.\.")

    def test_the_logs_keep_everything(self):
        whole = (self.folder / "validation.log").read_text(encoding="utf-8")
        for name, text in (("same@5", "line_999 = "), ("huge", "x" * 100000), ("traceback", "message line 299"), ("traceback", "ZeroDivisionError"),
                           ("unicode", "não encontrado ✓ 中文 😀")):
            self.assertIn(text, self.log(name))
            self.assertIn(text, whole)

    def test_the_same_failure_in_five_versions_is_told_once(self):
        block = self.block("same")
        self.assertEqual(self.shown.count("Test: test_hint"), 1)
        self.assertIn("Affected versions: 5", block)
        for number, version in enumerate(self.VERSIONS, 1):
            self.assertIn(f"Log ({version}): {self.summary['by_name'][f'same@{number}']['log']}", block)

    def test_different_failures_of_one_suite_are_told_apart(self):
        shown = self.shown[self.shown.index("FAILURES"):]
        for text in ("Test: test_first", "Reason: AssertionError: 1 != 2", "Test: test_second", "Reason: AssertionError: False is not true : the second reason",
                     "Test: test_chained", "Reason: RuntimeError: raised while handling", "Test: test_deep", "Reason: ValueError: message line 0"):
            self.assertIn(text, shown)
        self.assertNotIn("Reason: ZeroDivisionError", shown)

    def test_unicode_reaches_the_reports(self):
        report = (self.folder / "summary.txt").read_text(encoding="utf-8-sig")
        self.assertIn("Test: test_ação", self.block("unicode", report))
        self.assertIn("Reason: AssertionError: não encontrado ✓ 中文 😀", self.block("unicode", report))
        failure = self.summary["by_name"]["unicode"]["failures"][0]
        self.assertEqual((failure["test"], len(failure["reason"]) <= 200), ("test_ação", True))

    def test_the_summary_is_compact_and_ends_with_where_the_logs_are(self):
        self.assertEqual((self.result.returncode, self.summary["result"]), (1, "FAILED"))
        end = self.shown[self.shown.index("VALIDATION FAILED"):]
        for line in ("Versions: 5", "Installations: 5", "Test suites: 10", "Passed: 1", "Failed: 9", "Blocked: 0", "Skipped: 0", "Duration: "):
            self.assertIn(line, end)
        self.assertEqual(self.shown.rstrip().splitlines()[-5:], ["SUMMARY", windows(self.folder / "summary.txt"), "", "FULL LOG", windows(self.folder / "validation.log")])

    def test_an_error_of_the_runner_is_logged_and_said(self):
        result, folder, _ = self.synthetic.run([suite("good", "pass"), suite("broken", "broken")])
        self.assertEqual((result.returncode, summary(folder)["result"]), (1, "FAILED"), result.stdout + result.stderr)
        self.assertIn("Runner error: ", result.stdout)
        self.assertIn("RUNNER ERROR: ", (folder / "validation.log").read_text(encoding="utf-8"))
        self.assertEqual(result.stdout.rstrip().splitlines()[-1], windows(folder / "validation.log"))

    def test_a_failed_build_keeps_its_whole_output_and_shows_little_of_it(self):
        tools = str(ROOT / "tools")
        code = (f"Set-StrictMode -Version Latest; $ErrorActionPreference = 'Stop'; foreach ($n in '_common', '_test_report') {{ . (Join-Path '{tools}' \"$n.ps1\") }};"
                "$kept = New-Object System.Collections.Generic.List[string];"
                "try { Invoke-ItoLoggedBuild { 1..200 | ForEach-Object { Write-Host \"line $_\" }; Write-Host ('y' * 50000); throw 'does not compile' } $kept }"
                "catch { [Console]::WriteLine(\"$($_.Exception.Message): $($kept.Count) lines, longest $(($kept | Measure-Object Length -Maximum).Maximum)\") }")
        result = subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-Command", code], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)
        lines = result.stdout.splitlines()
        self.assertEqual(lines[-1], "does not compile: 201 lines, longest 50000", result.stderr)
        self.assertEqual((len(lines), lines[0], lines[79]), (81, "line 1", "line 80"))

    def test_a_cut_never_leaves_half_a_character(self):
        tools = str(ROOT / "tools")
        cut = powershell(f". '{tools}\\_test_report.ps1'; ConvertTo-Json (Limit-ItoText (('a' * 196) + [char]::ConvertFromUtf32(0x1F600) + 'bbbbbbbb'))")
        self.assertEqual(cut, "a" * 196 + "...")


COMPILE_OUTPUT = r"""probe steam-26237470 verified (10 instruction signatures)
mechanism catalog: made with the project for these paks, which were not opened

== the mod in the pak only
result: no verdict: FileNotFoundError: [WinError 2] The system cannot find the file specified: 'E:\\x\\.ito_compile\\stage_z4oaw5s9\\Nuts\\Content\\Paks\\ItTakesOne_100_P.pak'""".splitlines()


@unittest.skipUnless(PWSH, "PowerShell is not available")
class CompileFailureTests(unittest.TestCase):
    def reasons(self, *lines):
        with isolated_dir("verdicts") as folder:
            path = folder / "output.txt"
            path.write_text("\n".join(lines), encoding="utf-8")
            tools = ROOT / "tools"
            return powershell(f". '{tools}\\_common.ps1'; . '{tools}\\_test_report.ps1'; "
                              f"ConvertTo-Json @(Get-ItoFailures @(Get-Content -LiteralPath '{path}') | ForEach-Object Reason)")

    def test_the_run_048_output_is_one_failure_without_its_messages(self):
        reasons = self.reasons(*COMPILE_OUTPUT)
        self.assertEqual(len(reasons), 1, reasons)
        self.assertRegex(reasons[0], r"^result: no verdict: FileNotFoundError")

    def test_a_run_without_a_verdict_comes_before_compile_errors_and_is_told_once(self):
        reasons = self.reasons("result a: compile failed: 2 errors", "result b: no verdict: gone", "result b: no verdict: gone")
        self.assertEqual(reasons, ["result b: no verdict: gone"])

    def test_expected_errors_of_a_passing_set_are_not_causes(self):
        reasons = self.reasons("result D fixtures: compile failed: 10 errors", "regression: A ok, B FAILED, C ok, D ok")
        self.assertEqual(reasons, ["regression: A ok, B FAILED, C ok, D ok"])
        reasons = self.reasons("result an error planted: compile failed: 1 errors", "overlay: complete compile ok, precedence FAILED")
        self.assertEqual(reasons, ["overlay: complete compile ok, precedence FAILED"])
        self.assertEqual(self.reasons("result v: compile failed: 3 errors"), ["result v: compile failed: 3 errors"])

    def test_messages_and_headings_are_never_the_cause(self):
        reasons = self.reasons("mechanism catalog: made with the project", "== the mod in the pak only", "something went wrong", "== last heading")
        self.assertEqual(reasons, ["no error line, the output ends with: something went wrong"])


@unittest.skipUnless(PWSH, "PowerShell is not available")
class LauncherCheckTests(unittest.TestCase):
    def failures(self, lines):
        with isolated_dir("checks") as folder:
            path = folder / "output.txt"
            path.write_text("\n".join(lines), encoding="utf-8")
            tools = ROOT / "tools"
            found = powershell(f". '{tools}\\_common.ps1'; . '{tools}\\_test_report.ps1'; "
                               f"ConvertTo-Json -Depth 4 @{{ all = @(Get-ItoFailures @(Get-Content -LiteralPath '{path}')) }}")
            return found["all"]

    def test_the_run_074_output_names_the_test_and_the_check(self):
        (failure,) = self.failures(RUN_074_OUTPUT)
        self.assertEqual(failure["Test"], f"{UI_TEST} (14 failed checks)")
        self.assertTrue(failure["Reason"].startswith("launcher_tests.cpp:1590: BodyOverflow().x == 0.0f"), failure)
        self.assertNotIn("output ends with", failure["Reason"])

    def test_the_cases_of_one_check_are_one_failure_that_lists_them(self):
        (failure,) = self.failures(CASE_OUTPUT)
        self.assertEqual(failure["Reason"], CASE_CHECK.strip().removeprefix("FAILED "))
        self.assertEqual(failure["Cases"], ["page report 2430x1643 at 225%", "page report-empty 2025x1260 at 225%"])

    def test_every_failed_test_and_one_that_never_ended_are_told_apart(self):
        found = self.failures(["a", "  FAILED f.cpp:1: x == 1", "a ... FAIL (1 ms)", "b", "b ... FAIL (1 ms)", "c", "c ... ok (1 ms)", "d"])
        self.assertEqual([(failure["Test"], failure["Reason"]) for failure in found],
                         [("b", "the test failed without saying which check"), ("d", "the output ends during this test"), ("a", "f.cpp:1: x == 1")])

    def test_the_run_077_helper_output_names_the_test_and_both_checks(self):
        found = self.failures(RUN_077_HELPER)
        self.assertEqual([(failure["Test"], failure["Reason"]) for failure in found],
                         [("refused jobs", "launcher\\tests\\update_helper_tests.cpp:453  RunToEnd(s) == 4"),
                          ("refused jobs", 'launcher\\tests\\update_helper_tests.cpp:459  log.find("exit code: 4") != std::string::npos')])

    def test_the_run_077_banner_output_is_one_failure_with_its_five_sizes(self):
        (failure,) = self.failures(RUN_077_BANNER)
        self.assertEqual((failure["Test"], failure["Cases"]), (f"{BANNER_TEST} (5 failed checks)", BANNER_CASES))
        self.assertTrue(failure["Reason"].startswith("launcher_tests.cpp:2105: box.Min.x >= 0.0f"), failure)

    def test_a_banner_overflow_keeps_the_state_the_size_and_both_overflows(self):
        (failure,) = self.failures([BANNER_TEST, f"  FAILED launcher_tests.cpp:2138: fits_width [{OVERFLOW_CASE}]", f"{BANNER_TEST} ... FAIL (9 ms)", "Ran 1 tests"])
        (case,) = failure["Cases"]
        for part in ("available after a failed update", "2430x1643 at 225%", "room 1426.0x152.0", "needs 1440.0x152.5", "over 14.0x0.5"):
            self.assertIn(part, case)

    def test_the_expected_and_the_found_value_are_kept_with_the_case(self):
        (failure,) = self.failures(HELPER_OUTPUT)
        self.assertEqual((failure["Test"], failure["Reason"], failure["Cases"]),
                         ("refused jobs", "update_helper_tests.cpp:454: the helper's exit code", ["launcher missing from the manifest: expected 4, found 7"]))

    @unittest.skipUnless(os.name == "nt", "needs Windows")
    def test_the_summaries_tell_both_causes_of_the_run_077_helper_output(self):
        with isolated_dir("checks_run") as folder:
            synthetic = Synthetic(folder)
            (folder / "checks.txt").write_text("\n".join(RUN_077_HELPER) + "\n", encoding="utf-8")
            result, run, _shared = synthetic.run([suite("updater-install", "checks")])
            written = (run / "summary.txt").read_text(encoding="utf-8-sig")
            for text in (result.stdout, written):
                for part in ("Test: refused jobs", "update_helper_tests.cpp:453", "update_helper_tests.cpp:459", "suites\\updater-install.log"):
                    self.assertIn(part, text)
                self.assertNotIn("output ends with", text)
            self.assertEqual(len(summary(run)["by_name"]["updater-install"]["failures"]), 2)

    @unittest.skipUnless(os.name == "nt", "needs Windows")
    def test_the_summaries_keep_the_test_the_cause_the_cases_and_the_log(self):
        with isolated_dir("checks_run") as folder:
            synthetic = Synthetic(folder)
            (folder / "checks.txt").write_text("\n".join(CASE_OUTPUT) + "\n", encoding="utf-8")
            result, run, _shared = synthetic.run([suite("launcher", "checks")])
            written = (run / "summary.txt").read_text(encoding="utf-8-sig")
            for text in (result.stdout, written):
                for part in (f"Test: {UI_TEST} (2 failed checks)", "expected 0 px, found 0.5 px", "Cases (2): page report 2430x1643 at 225%", "suites\\launcher.log"):
                    self.assertIn(part, text)
                self.assertNotIn("output ends with", text)
            (failure,) = summary(run)["by_name"]["launcher"]["failures"]
            self.assertEqual((failure["reason"].split(": ", 1)[1], len(failure["cases"])), ("the page scrolls sideways: expected 0 px, found 0.5 px", 2))


@unittest.skipUnless(PWSH, "PowerShell is not available")
class EstimateTests(unittest.TestCase):
    def test_history_keeps_recent_passes_and_the_eta_waits_for_enough_of_it(self):
        with isolated_dir("history") as folder:
            path = folder / "timings.json"
            tools = str(ROOT / "tools")
            code = (f"foreach ($n in '_progress', '_test_history', '_test_runner') {{ . (Join-Path '{tools}' \"$n.ps1\") }};"
                    f"$p = '{path}'; foreach ($s in 100, 1, 2, 3, 4, 5, 6, 7, 8) {{ Save-ItoSample $p (Get-ItoHistoryKey 1 'a' 'v1') $s }};"
                    "$h = Read-ItoHistory $p;"
                    "function Run($suites, $jobs) { [pscustomobject]@{ Suites = $suites; Jobs = $jobs; Running = (New-Object System.Collections.Generic.List[object]) } };"
                    "function Suite($estimate, $alone) { [pscustomobject]@{ State = 'PENDING'; Estimate = $estimate; Alone = $alone; Gate = $false } };"
                    "@{ own = Get-ItoEstimate $h 1 'a' 'v1'; other = Get-ItoEstimate $h 4 'a' 'v1'; version = Get-ItoEstimate $h 1 'a' 'v2';"
                    "unknown = Get-ItoEta (Run @((Suite 10 $false), (Suite $null $false)) 1);"
                    "serial = Get-ItoEta (Run @((Suite 10 $false), (Suite 20 $false)) 1);"
                    "parallel = Get-ItoEta (Run @((Suite 30 $false), (Suite 20 $false), (Suite 10 $false), (Suite 5 $true)) 2) } | ConvertTo-Json")
            values = powershell(code)
        self.assertEqual(values["own"], 4.5)
        self.assertEqual(values["other"], 4.5)
        self.assertIsNone(values["version"])
        self.assertIsNone(values["unknown"])
        self.assertEqual((values["serial"], values["parallel"]), (30, 35))

    def test_the_panel_counts_the_selected_suites(self):
        tools = str(ROOT / "tools")
        code = (f"foreach ($n in '_progress', '_test_runner') {{ . (Join-Path '{tools}' \"$n.ps1\") }};"
                "$states = @('PASS') * 3 + @('FAIL', 'SKIPPED') + @('PENDING') * 5;"
                "$suites = @($states | ForEach-Object { [pscustomobject]@{ State = $_; Estimate = $null; Alone = $false; Gate = $false } });"
                "$run = [pscustomobject]@{ Suites = $suites; Jobs = 1; Running = (New-Object System.Collections.Generic.List[object]); Clock = [Diagnostics.Stopwatch]::StartNew() };"
                "ConvertTo-Json @(Get-ItoProgressLines $run)")
        lines = powershell(code)
        self.assertTrue(lines[0].endswith("] 50%"), lines[0])
        self.assertEqual(lines[4:6], ["Completed: 5/10", "Passed: 3 | Failed: 1 | Skipped: 1 | Not run: 5"])
        self.assertEqual(lines[7], "ETA: Calculating")


    def test_the_panel_names_the_platforms(self):
        tools = str(ROOT / "tools")
        code = (f"foreach ($n in '_common', '_progress', '_test_runner', '_linux_tests') {{ . (Join-Path '{tools}' \"$n.ps1\") }};"
                "$suites = @('patcher', 'linux-proton' | ForEach-Object { New-ItoSuite $_ $_ '' 'Tools' $null });"
                "$run = [pscustomobject]@{ Suites = $suites; Jobs = 2; Running = (New-Object System.Collections.Generic.List[object]); Clock = [Diagnostics.Stopwatch]::StartNew() };"
                "foreach ($suite in $suites) { $run.Running.Add(@{ Suite = $suite; Step = $null; Activity = ''; Clock = [Diagnostics.Stopwatch]::StartNew() }) };"
                "@{ panel = (Get-ItoProgressLines $run)[1]; path = ConvertTo-ItoWslPath 'S:\\Meus jogos\\x.AppImage' } | ConvertTo-Json")
        self.assertEqual(powershell(code), {"panel": "Platform: Linux, Windows | Stage: Tools", "path": "/mnt/s/Meus jogos/x.AppImage"})

    def test_a_running_suite_moves_the_percent_and_says_what_it_does(self):
        tools = str(ROOT / "tools")
        printed = io.StringIO()
        with mock.patch.dict(os.environ, {"ITO_TEST_STEPS": "1"}), contextlib.redirect_stdout(printed):
            as_compile.print_step(2, 4, as_compile.SET_TITLES["C"])
        code = (f"foreach ($n in '_common', '_progress', '_test_runner') {{ . (Join-Path '{tools}' \"$n.ps1\") }};"
                "function Suite($state, $estimate) { [pscustomobject]@{ Name = 'real-compile'; Stage = 's'; Platform = 'Windows'; Version = ''; State = $state; Estimate = $estimate } };"
                "function Look($estimate, $seconds, $lines) {"
                " $suite = Suite 'RUNNING' $estimate;"
                " $job = @{ Suite = $suite; Step = $null; Activity = ''; Clock = [pscustomobject]@{ Elapsed = [timespan]::FromSeconds($seconds) } };"
                " foreach ($line in $lines) { Set-ItoActivity $job $line };"
                " $run = [pscustomobject]@{ Suites = @($suite); Jobs = 1; Running = (New-Object System.Collections.Generic.List[object]); Clock = [Diagnostics.Stopwatch]::StartNew() };"
                " $run.Running.Add($job); Get-ItoProgressLines $run };"
                f"$step = '{printed.getvalue().strip()}';"
                "@{ timed = @(Look 400 100 @()); stepped = @(Look 400 100 @($step, '  still compiling (61 s)'));"
                " late = @(Look 400 900 @($step)); unknown = @(Look $null 100 @($step)) } | ConvertTo-Json -Depth 4")
        seen = powershell(code)
        self.assertEqual({name: lines[0].split("] ")[1] for name, lines in seen.items()}, {"timed": "25%", "stepped": "50%", "late": "75%", "unknown": "50%"})
        self.assertEqual(seen["stepped"][8], "Now: real-compile: step 3/4 C current sources | still compiling (61 s)")
        self.assertEqual(len(seen["timed"]), 8)


@unittest.skipUnless(PWSH, "PowerShell is not available")
class CommandTests(unittest.TestCase):
    def test_list_shows_groups_and_sets_and_runs_nothing(self):
        result = runner("-List")
        self.assertEqual(result.returncode, 0, result.stderr)
        listed = [line.split()[0] for line in result.stdout.splitlines() if line.strip()]
        self.assertEqual([name for name in listed if name in NAMES], NAMES)
        self.assertEqual([name for name in listed if name in SETS], list(SETS))
        self.assertEqual([name for name in listed if name in NAMED], list(NAMED))
        self.assertNotIn("==>", result.stdout)

    def test_a_platform_without_groups_of_the_selection_runs_nothing(self):
        for platform, name in (("linux", "patcher"), ("windows", "linux-proton")):
            result = runner("-Platform", platform, "-Filter", name)
            self.assertEqual((result.returncode, result.stdout.strip()), (2, f"nothing of this selection runs on {platform}"))

    def test_without_wsl_the_linux_suites_are_blocked_and_never_passed(self):
        with isolated_dir("nowsl") as folder:
            path = os.pathsep.join(entry for entry in os.environ["PATH"].split(os.pathsep) if entry and not (Path(entry) / "wsl.exe").exists())
            result = subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-File", str(RUNNER), "-Filter", "linux-proton,linux-parity", "-LogDirectory", str(folder)], capture_output=True, text=True,
                                    timeout=30, stdin=subprocess.DEVNULL, env=dict(os.environ, PATH=path, ITO_GAME=str(folder / "none")))
            self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
            for line in ("VALIDATION INCOMPLETE", "Linux: 0 passed, 0 failed, 2 blocked, 0 skipped, 0 not run, 0 tests", "WSL is not installed"):
                self.assertIn(line, result.stdout)
            self.assertRegex(result.stdout.rstrip().splitlines()[-1], r"^Log: .+validation[.]log$")

    def test_a_release_set_without_every_version_runs_nothing(self):
        with isolated_dir("release") as folder:
            environment = dict(os.environ, ITO_GAME=str(folder / "none"))
            result = subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-File", str(RUNNER), "-Filter", "release-all", "-LogDirectory", str(folder)],
                                    capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL, env=environment)
            self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
            self.assertIn("release-all: nothing was run", result.stdout)
            self.assertEqual(result.stdout.count("  missing: "), 5)
            self.assertEqual(list(folder.glob("validation/run_*")), [])

    def test_the_games_compiler_is_started_only_when_asked(self):
        for name in ("release-compile", "real-compile", "engine-prepare"):
            result = runner("-Filter", name)
            self.assertEqual(result.returncode, 2, result.stdout)
            self.assertIn("add -RealCompile", result.stdout)

    def test_more_than_four_jobs_are_refused_before_any_group(self):
        result = runner("-Jobs", "5", "-Filter", "script-lint")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("logs:", result.stdout)

    def test_an_error_before_any_suite_is_logged_in_a_run_of_its_own(self):
        with isolated_dir("early") as folder:
            result = runner("-Game", str(folder / "no such folder"), "-LogDirectory", str(folder), "-Filter", "script-lint")
            log = folder / "validation" / "run_001" / "validation.log"
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("Runner error: ", result.stdout)
            self.assertIn("RUNNER ERROR: ", log.read_text(encoding="utf-8"))
            self.assertEqual(result.stdout.rstrip().splitlines()[-1], f"Log: {windows(log)}")

    def test_a_filter_with_an_unknown_name_stops_before_any_group(self):
        for value in ("nothing-like-this", "script-lint,nothing-like-this"):
            result = runner("-Filter", value)
            self.assertEqual(result.returncode, 2, result.stdout)
            self.assertIn("no group matches: nothing-like-this", result.stdout)
            self.assertNotIn("==>", result.stdout)


if __name__ == "__main__":
    unittest.main()
