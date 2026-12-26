"""Breaks the corrections of issue 2 on purpose, in a copy, and expects their own tests to notice."""
import concurrent.futures
import os
import shutil
import subprocess
import sys
import unittest

from helpers import ROOT, isolated_dir
from worker_setup import HIDDEN

HOLD, HOSE, CONTEXT, REPORT, HUD, MENU = (f"mod/Script/ItTakesOne/{name}.as" for name in ("ItoPistonHold", "ItoHoseAssist", "ItoContext", "ItoReport", "ItoHud", "ItoMenu"))
PISTON = "mod/patches/Cake/LevelSpecific/Shed/Vacuum/PistonLauncher.as.diff"
# (what is broken, file, text, replacement)
MUTATIONS = (
    ("the piston stops at the unreachable height again", HOLD, "return FMath::Min(FMath::Max(Wanted, LowestClimb), RideHeight);", "return RideHeight;"),
    ("the climb height is out of a double jump's reach", HOLD, "const float ClimbShare = 0.74f;", "const float ClimbShare = 1.05f;"),
    ("the second stage never comes, so the intake is out of reach", HOLD, "if (!State.bBoarded && State.OnTopTime >= ItoPistonHold::BoardTime)", "if (false)"),
    ("the piston comes down by itself", HOLD, "State.OffTopTime = !bOnTop && HasLeftTop(Piston) ?", "State.OffTopTime = true ?"),
    ("a fall leaves the piston out of reach", HOLD, "else if (State.bBoarded && State.OffTopTime >= ItoPistonHold::LeaveTopTime)", "else if (false)"),
    ("a player in the air counts as standing on it", HOLD, "State.OnTopTime = bOnTop ? State.OnTopTime + DeltaTime : 0.f;", "State.OnTopTime += DeltaTime;"),
    ("a second pound restarts the raised piston", PISTON, "+\t\tif (bItoHoldRaised)", "+\t\tif (bItoLowering)"),
    ("the piston passes its climb height", PISTON, "!bPlateau && Current < ItoHoldHeight)", "!bPlateau)"),
    ("an aim that falls short counts as a landing", HOSE, "return BestError <= Tolerance;", "return true;"),
    ("the first pitch inside the tolerance is taken", HOSE, "\t\t\tif (!bReachable)\n\t\t\t\tcontinue;", "\t\t\tif (!bReachable || BestError <= Tolerance)\n\t\t\t\tcontinue;"),
    ("an unvalidated aim reads as a clear flight", HOSE, "if (!Stage.bValidated)", "if (Stage.Hose != nullptr)"),
    ("the raised nozzle is forgotten", HOSE, "if (RiderOf(Candidate, End) == nullptr && RaisedNozzles.Find(", "if (RiderOf(Candidate, End) != nullptr && RaisedNozzles.Find("),
    ("the nozzle's limit ends the ride", HOSE, "if (Stage == nullptr && bPistonRide)", "if (Stage == nullptr && !bPistonRide)"),
    ("the first section clears the report's fields", CONTEXT, "if (State.Section.IsEmpty())\n", "if (State.HoseState.IsEmpty())\n"),
    ("the last failure is lost", CONTEXT, "State.HosePlan = \"\";\n", "State.HosePlan = \"\";\n\t\tState.LastFailure = \"\";\n"),
    ("the oldest events come first", CONTEXT, "for (int Index = List.Num() - 1; Index >= 0; --Index)", "for (int Index = 0; Index < List.Num(); ++Index)"),
    ("an empty field looks filled in", REPORT, "return Value.IsEmpty() ? Otherwise : Value;", "return Value;"),
    ("a second capture starts during the first", REPORT, "\t\tif (State.Stage != EItoReportStage::Idle)\n\t\t{\n\t\t\tItoLog::Info(\"Report\", \"report request from \"",
     "\t\tif (State.Stage == EItoReportStage::Capturing && State.Id.IsEmpty())\n\t\t{\n\t\t\tItoLog::Info(\"Report\", \"report request from \""),
    ("a missing screenshot is a full success", REPORT, "Notify(State, \"Bug report captured without a screenshot\", LauncherLine, Id);", "Notify(State, \"Bug report captured\", LauncherLine, Id);"),
    ("an aborted capture claims success", REPORT, "Notify(State, \"Unable to capture bug report\", \"Reason: \" + Why, \"\");\n\t}", "Notify(State, \"Bug report captured\", LauncherLine, State.Id);\n\t}"),
    ("the paused menu gets into the picture", REPORT, "State.Stage = bFromMenu ? EItoReportStage::WaitingForGame : EItoReportStage::WaitingForHud;", "State.Stage = EItoReportStage::Capturing;"),
    ("a message of the mod gets into the picture", HUD, "return !ItoReport::IsBusy() && (", "return ("),
    ("the capture leaves the menu open", MENU, "CloseMenu(\"Capture Bug Report\");", "CloseMenu(\"\" + Selected);"),
    ("the menu captures on the press, so the held F5 reaches the game", MENU, "\t\t\tbReportDown = true;\n", "\t\t\tCaptureReport(\"F5\");\n"),
    ("a confirm right after opening captures a report", MENU, "if (Rows[Index].Kind == EItoMenuRow::Option)\n\t\t\t\treturn Index;", "if (Rows[Index].Action == EItoMenuAction::Report)\n\t\t\t\treturn Index;"),
    ("the capture takes the key of another action", "mod/input/WindowsInput.ini", "Key=F5", "Key=F6"),
)
WORKERS = 2


class MutationTests(unittest.TestCase):
    maxDiff = None

    @staticmethod
    def copy(base, number):
        root = base / f"copy{number}"
        (base / f"temp{number}").mkdir()
        shutil.copytree(ROOT / "config", root / "config", ignore=shutil.ignore_patterns("local.json"))
        shutil.copytree(ROOT / "mod", root / "mod")
        for folder in ("tools", "tests"):
            shutil.copytree(ROOT / folder, root / folder, ignore=lambda path, names: [name for name in names if not name.endswith(".py")])
        return root

    @staticmethod
    def run_tests(root):
        temp = str(root.with_name(root.name.replace("copy", "temp")))
        try:
            done = subprocess.run([sys.executable, "-I", "-B", "-u", str(root / "tests/run.py"), "test_issue_2"], cwd=root, env={**os.environ, "TEMP": temp, "TMP": temp, "TMPDIR": temp},
                                  capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, stdin=subprocess.DEVNULL, **HIDDEN)
        except subprocess.TimeoutExpired:
            return 0, "the tests took over 30 s"
        return done.returncode, done.stdout + done.stderr

    def survivors(self, root, mutations):
        code, output = self.run_tests(root)
        if code or "skipped=" in output:
            return [f"the tests do not pass in the unbroken copy\n{output[-1500:]}"]
        found = []
        for title, file, old, new in mutations:
            path = root / file
            good = path.read_text(encoding="utf-8")
            if good.count(old) != 1:
                found.append(f"{title}: its text is there {good.count(old)} times in {file}")
                continue
            path.write_text(good.replace(old, new), encoding="utf-8", newline="\n")
            code, output = self.run_tests(root)
            path.write_text(good, encoding="utf-8", newline="\n")
            if code == 0 or "Error: Failed to import" in output or "outside the subset" in output:
                found.append(f"{title}: not noticed\n{output[-600:]}")
        return found

    def test_every_break_is_noticed(self):
        with isolated_dir("issue2_mutations") as base, concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
            work = [pool.submit(self.survivors, self.copy(base, number), MUTATIONS[number::WORKERS]) for number in range(WORKERS)]
            problems = [problem for job in work for problem in job.result()]
        print(f"counterproofs: {len(MUTATIONS) - len(problems)} of {len(MUTATIONS)} detected")
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
