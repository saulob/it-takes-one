"""A8D6F3: separated Clockwork puzzle (clock symbols), automatic recall that never outranks a kept position, May's clone teleport."""
from __future__ import annotations

import math
import re
import unittest

from helpers import ROOT  # noqa: F401

from test_spaced_out_sidescroller import added, body, original, patched, placed, source

SYMBOLS = "Cake/LevelSpecific/Clockwork/Actors/Forest/SymbolButtonsPuzzleManager.as"
TIME = "Cake/LevelSpecific/Clockwork/TimeControlMechanic/TimeControlComponent.as"
LEVEL = "Nuts/Content/Maps/Clockwork/Outside/Clockwork_Forest_RightPuzzle_BP.umap"
CORRECT_ORDER = [1, 4, 5, 3, 2, 6]
BUTTONS = ["BP_GroundPoundButton4_2", "BP_GroundPoundButton5", "BP_GroundPoundButton6", "BP_GroundPoundButton7", "BP_GroundPoundButton8",
           "BP_GroundPoundButton9"]

# Log 059 (ITO-ZADQ74), x and y.
MAY_BEFORE_TELEPORT = (-447782, -2317)    # #00330
MAY_AFTER_TELEPORT = (-447891, -6741)     # #00330
MAY_AT_REPORT = (-448278, -9885)          # #00375
CODY_STATION = (-447811, -1556)           # #00337
CODY_RECALLED_INSIDE = (-447970, -8414)   # #00348
BUTTON_AREA = (-445287, 1027)             # VOBarkPlayerTrigger8_2 over the symbol buttons


def constant(text, name):
    return float(re.search(r"const float " + name + r" = ([\d.]+)f;", text).group(1))


def flat(a, b):
    return math.dist(a, b)


class Geometry:
    """The patch's inside/area rule on the cooked clock positions."""

    def __init__(self):
        acts = placed(LEVEL)
        clocks = [acts[f"Clock{i}"][2][2][:2] for i in range(1, 7)]
        self.center = (sum(c[0] for c in clocks) / 6, sum(c[1] for c in clocks) / 6)
        radius = max(flat(c, self.center) for c in clocks)
        code = patched(SYMBOLS)
        self.inside = radius * constant(code, "ItoInsideScale")
        self.area = radius * constant(code, "ItoAreaScale")

    def is_inside(self, point):
        return flat(point, self.center) < self.inside

    def in_area(self, point):
        return flat(point, self.center) <= self.area


class LevelDataTests(unittest.TestCase):
    def test_the_level_wires_the_puzzle_as_the_patch_assumes(self):
        acts = placed(LEVEL)
        manager = acts["BP_ButtonOrderPuzzle_2"][1]
        self.assertEqual(manager["CorrectOrder"], CORRECT_ORDER)
        self.assertEqual(len(manager["Clocks"]), 6)
        for index, name in enumerate(BUTTONS, start=1):
            props = acts[name][1]
            self.assertEqual(props["ButtonIndex"], index, name)
            self.assertTrue(str(props["Manager"]).endswith("BP_ButtonOrderPuzzle_2"), name)
        code = patched(SYMBOLS)
        self.assertEqual(re.findall(r'Names\.Add\("(\w+)"\);', body(code, "void ItoMeasure(")), BUTTONS)

    def test_log_059_positions_fall_on_the_right_side(self):
        g = Geometry()
        self.assertFalse(g.is_inside(MAY_BEFORE_TELEPORT))
        self.assertTrue(g.is_inside(MAY_AFTER_TELEPORT), "May's clone teleport lands inside the clock room")
        self.assertTrue(g.is_inside(MAY_AT_REPORT))
        self.assertFalse(g.is_inside(CODY_STATION), "Cody's station at the rubble is outside")
        self.assertTrue(g.is_inside(CODY_RECALLED_INSIDE), "the old recall put Cody inside with May")
        for point in (MAY_BEFORE_TELEPORT, CODY_STATION, BUTTON_AREA):
            self.assertTrue(g.in_area(point), "the puzzle is recognised from the preparation on")
        self.assertFalse(g.is_inside(BUTTON_AREA))


def automatic_refusal(keeps_place, separated):
    if keeps_place:
        return "the companion keeps its position"
    if separated:
        return "the separated puzzle keeps the characters apart"
    return ""


class RecallModel:
    """Mirror of ItoRecall: automatic requests are refused or dropped while a position or a separated puzzle holds."""

    def __init__(self):
        self.pending = False
        self.automatic = False
        self.log = []

    def request(self, automatic, keeps_place, separated):
        refusal = automatic_refusal(keeps_place, separated) if automatic else ""
        if refusal:
            self.log.append("refused: " + refusal)
            return
        self.pending, self.automatic = True, automatic

    def step(self, keeps_place, separated, station):
        if not self.pending:
            return station
        if self.automatic and automatic_refusal(keeps_place, separated):
            self.pending = False
            self.log.append("cancelled")
            return station
        self.pending = False
        return None if not self.automatic or station is None else station


class Log059SequenceTests(unittest.TestCase):
    def test_the_new_order_keeps_cody_outside(self):
        g = Geometry()
        recall = RecallModel()
        separated = g.in_area(MAY_BEFORE_TELEPORT) or g.in_area(CODY_STATION)
        # The clone teleport is no transition, but even a regroup request is refused while the separated puzzle is active.
        recall.request(automatic=True, keeps_place=False, separated=separated)
        self.assertFalse(recall.pending)
        # A request that predates the separation is dropped before it can release the station created afterwards.
        recall = RecallModel()
        recall.request(automatic=True, keeps_place=False, separated=False)
        self.assertTrue(recall.pending)
        station = "Separated at BP_ButtonOrderPuzzle_2"
        self.assertEqual(recall.step(keeps_place=True, separated=True, station=station), station)
        self.assertEqual(recall.log, ["cancelled"])

    def test_a_manual_recall_still_releases(self):
        recall = RecallModel()
        recall.request(automatic=False, keeps_place=True, separated=True)
        self.assertTrue(recall.pending)
        self.assertIsNone(recall.step(keeps_place=True, separated=True, station="Separated"))


class RecallCodeTests(unittest.TestCase):
    def recall(self):
        return source("ItoRecall.as")

    def test_automatic_and_manual_are_distinct(self):
        code = self.recall()
        self.assertIn("void Request(FString Source, bool bMeet, bool bAutomatic = false)", code)
        self.assertIn('ItoRecall::Request("regroup after " + Reason, true, true);', source("ItoCompanionCapability.as"))
        for manual in ("ItoHud.as", "ItoMenu.as", "ItoControl.as"):
            self.assertNotIn(", true, true)", "\n".join(line for line in source(manual).splitlines() if "ItoRecall::Request(" in line), manual)

    def test_refused_at_request_with_a_logged_reason(self):
        request = body(self.recall(), "void Request(")
        self.assertIn("const FString Refusal = bAutomatic ? AutomaticRefusal() : \"\";", request)
        self.assertIn('"automatic recall from " + Source + " refused: " + Refusal', request)
        self.assertIn('"automatic recall from " + Source + " accepted: no kept position and no separated puzzle"', request)
        refusal = body(self.recall(), "FString AutomaticRefusal(")
        self.assertIn("ItoAssist::KeepsPlace()", refusal)
        self.assertIn("ItoAssist::SeparationName()", refusal)

    def test_revalidated_while_pending_and_before_the_teleport(self):
        step = body(source("ItoCompanionCapability.as"), "void StepRecall(")
        first = step.index('ItoRecall::DropsAutomatic(Recall, "while it waited")')
        self.assertLess(first, step.index("ItoRecall::Blocker(Player, Human)"))
        self.assertLess(first, step.index("ItoRecall::Released(Recall, Player, Held)"))
        last = step.index('ItoRecall::DropsAutomatic(Recall, "before the teleport")')
        self.assertLess(step.index("RecallDestination(Human, Target, Up, Why)"), last)
        self.assertLess(last, step.index('ItoAuthority::AllowsCompanionAt("Recall"'))

    def test_an_automatic_release_never_leaves_the_position(self):
        released = body(self.recall(), "bool Released(")
        self.assertIn("if (!State.bAutomatic)\n\t\t\t\tItoAssist::LeavePosition(", released)


class CloneTeleportTests(unittest.TestCase):
    def test_mays_clone_teleport_is_no_portal(self):
        cap = source("ItoCompanionCapability.as")
        watch = body(cap, "void WatchHuman(")
        self.assertLess(watch.index("if (bCloneTeleport)"), watch.index('NoteTransition("a teleport of "'))
        clone = body(cap, "bool HumanCloneTeleport(")
        self.assertIn("Sequence.bIsCurrentlyTeleporting || (bHumanCloneWasActive && !bActive)", clone)

    def test_other_teleports_still_regroup(self):
        watch = body(source("ItoCompanionCapability.as"), "void WatchHuman(")
        self.assertIn('NoteTransition("a teleport of " + int(Location.Distance(LastHumanLocation)) + " uu (portal, streaming or checkpoint)");', watch)


class SeparationTests(unittest.TestCase):
    def station(self):
        return source("ItoStation.as")

    def test_one_inside_one_outside_holds_the_companion_where_it_is(self):
        sep = body(self.station(), "void Separate(")
        self.assertIn("if (bCompanionInside == (HumanAt < Inside) || IsPlayerDead(Companion))", sep)
        self.assertIn("false, SeparatedKind);", sep)
        self.assertIn("WaitingInside", sep)
        self.assertIn("WaitingOutside", sep)
        self.assertIn("ItoAssist::NoteSeparation(Puzzle, Name);", sep)

    def test_the_kind_is_strategic_and_survives_drift_distance_and_auto_off(self):
        self.assertIn('const FString SeparatedKind = "Separated";', self.station())
        end = body(source("ItoCompanionCapability.as"), "FString StationEnd(")
        self.assertIn("bStationAirborne && Carried > StationCarried && !bSeparated", end)
        self.assertIn("!ItoAssist::StationChosen() && !bSeparated && !ItoConfig::IsOn(ItoConfig::AutoCompanion)", end)
        self.assertIn("return HasStation() && StationKind() != StationStep;", body(source("ItoAssist.as"), "bool StationIsStrategic("))

    def test_a_switch_keeps_both_sides(self):
        step = body(self.station(), "FString PuzzleStep(")
        self.assertLess(step.index("ItoAssist::SeparatedPuzzle()"), step.index("TimeSupport(Floor)"), "the room itself is May's station, no object needed")
        self.assertIn("OutKind = SeparatedKind;", step)

    def test_released_on_completion_unload_or_restart(self):
        self.assertIn('if (Kind == SeparatedKind && ItoAssist::SeparatedPuzzle() != Anchor)', body(self.station(), "FString Ended("))
        lapse = body(source("ItoAssist.as"), "UObject SeparatedPuzzle(")
        self.assertIn("Time::GetGameTimeSeconds() - State.SeparatedSeen > SeparationLapse", lapse, "game time: a pause does not end it")
        end = body(source("ItoAssist.as"), "void EndSeparation(")
        self.assertIn("if (StationAnchor() == Puzzle)\n\t\t\tLeavePosition(Why);", end)
        check = body(patched(SYMBOLS), "void CheckCorrectButton(")
        self.assertLess(check.index("ItoStation::EndSeparate(this"), check.index("PuzzleDone();"))

    def test_a_time_step_never_overwrites_it(self):
        self.assertIn("if (!ItoAssist::StationIsStrategic())", body(patched(TIME), "void ItoReleaseForStep("))


class OperateButtonsTests(unittest.TestCase):
    def operate(self):
        return body(patched(SYMBOLS), "void ItoOperateButtons(")

    def test_only_outside_with_the_human_inside_and_automatic_companion_on(self):
        op = self.operate()
        for gate in ("ItoConfig::IsOn(ItoConfig::AutoCompanion)", "ItoStation::Flat(Human, ItoCenter) >= ItoInside",
                     "ItoStation::Flat(Companion, ItoCenter) < ItoInside", "ItoButtons.Num() != 6"):
            self.assertIn(gate, op)

    def test_the_order_comes_from_the_manager_state(self):
        op = self.operate()
        self.assertIn("const int Index = CorrectOrder[CheckNumber] - 1;", op)
        self.assertLess(op.index("ItoCoopTask::Post(Button"), op.index("ItoPoundButton(Companion, Button, Now, bStart);"))
        # B8F4E2: confirmed by the manager's own CheckNumber change, read after the press (tests/test_b8f4e2.py).
        self.assertIn("ItoCoopTask::Confirm(ItoPressed", body(patched(SYMBOLS), "void ItoNoteProgress("))

    def test_order_model(self):
        # The manager's own CheckCorrectButton, fed the button the companion picks from CheckNumber.
        check_number, done, pressed = 0, False, []
        while not done:
            button = CORRECT_ORDER[check_number]
            pressed.append(button)
            if button == CORRECT_ORDER[0]:
                check_number = 1
            elif CORRECT_ORDER[check_number] == button:
                check_number += 1
                done = check_number == len(CORRECT_ORDER)
        self.assertEqual(pressed, CORRECT_ORDER)

    def test_switch_progress_is_the_managers(self):
        self.assertNotRegex(added(SYMBOLS), r"CheckNumber\s*(=[^=]|\+\+|--)", "the mod never writes the order progress")
        self.assertEqual(patched(SYMBOLS).count("bPuzzleDone = true;"), original(SYMBOLS).count("bPuzzleDone = true;"))

    def test_ticks_with_a_timer_the_blueprint_does_not_override(self):
        code = patched(SYMBOLS)
        self.assertIn('System::SetTimer(this, n"ItoTickSeparation", ItoTick, true);', body(code, "void BeginPlay("))
        self.assertIn("!ItoSolo::IsSessionActive()", body(code, "void ItoTickSeparation("), "the original multiplayer is untouched")


class OverlayTests(unittest.TestCase):
    def test_puzzle_and_action_names(self):
        hud = source("ItoHud.as")
        self.assertIn("ItoAssist::SeparationName()", body(hud, "FString PuzzleName("))
        self.assertIn('"Operating Buttons: pound "', patched(SYMBOLS))
        self.assertIn('const FString WaitingInside = "Waiting Inside";', source("ItoStation.as"))
        self.assertIn('Field(Id, "separated_puzzle", ItoAssist::SeparationName());', source("ItoReport.as"))


if __name__ == "__main__":
    unittest.main()
