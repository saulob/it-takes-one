"""C7E4B9: strategic HoldPosition, Clockwork lamp plates and symbol buttons, compact debug overlay with complete F5 reports."""
from __future__ import annotations

import math
import re
import unittest

from helpers import ROOT  # noqa: F401

from test_e9b4d7 import LAMP_GRACE, LAMP_PLATES, constant
from test_spaced_out_sidescroller import added, body, original, patched, source

TIME = "Cake/LevelSpecific/Clockwork/TimeControlMechanic/TimeControlComponent.as"
PLATE = "Vino/PressurePlate/PressurePlate.as"
SYMBOLS = "Cake/LevelSpecific/Clockwork/Actors/Forest/SymbolButtonsPuzzleManager.as"

REFERENCE_HEIGHT = 1080.0


def capability():
    return source("ItoCompanionCapability.as")


def station_end():
    return body(capability(), "FString StationEnd(")


class StrategicStationTests(unittest.TestCase):
    def test_distance_never_ends_a_strategic_station(self):
        end = station_end()
        strategic = end.index("if (ItoAssist::StationIsStrategic())")
        self.assertLess(strategic, end.index("const float Reach"), "the 3000/8000 uu reach applies only after the strategic exemption")
        self.assertIn("StationAway = 0.f;\n\t\t\treturn \"\";", end[strategic:end.index("const float Reach")])

    def test_only_a_plain_time_step_is_not_strategic(self):
        assist = source("ItoAssist.as")
        self.assertIn("return HasStation() && StationKind() != StationStep;", body(assist, "bool StationIsStrategic("))
        self.assertIn('const FString StationStep = "TimeStep";', assist)

    def test_real_completion_is_checked_before_the_exemption(self):
        end = station_end()
        self.assertLess(end.index("ItoStation::Ended(Player)"), end.index("if (ItoAssist::StationIsStrategic())"))
        ended = body(source("ItoStation.as"), "FString Ended(")
        for event in ("!CloneActive(Holder)", "Plate.ItoPuzzleSolved()", "Time.IsTimeControlDisabled()"):
            self.assertIn(event, ended)

    def test_standing_still_or_task_walking_is_not_a_launch(self):
        end = station_end()
        self.assertIn("if (Move != nullptr && !Move.IsGrounded())\n\t\t\tbStationAirborne = true;", end)
        self.assertIn("if (bStationAirborne && Carried > StationCarried && !bSeparated)", end)
        hold = body(capability(), "bool HoldStation(")
        self.assertEqual(hold.count("bStationAirborne = false;"), 2, "the flag resets when the station ends or is gone")

    def test_emergency_recovery_still_ends_it(self):
        end = station_end()
        for token in ("IsPlayerDead(Player)", "Human.bIsControlledByCutscene"):
            self.assertIn(token, end)
        self.assertIn("ItoAssist::LeavePosition(\"recall request \"", source("ItoRecall.as"), "LB/F6 still releases the station")

    def test_owner_text_is_stable(self):
        owner = body(source("ItoAssist.as"), "FString DescribeStationOwner(")
        self.assertNotIn("Now()", owner, "no elapsed seconds, so the Authority log does not repeat every second")
        self.assertIn("ItoAuthority::PublishOwner(EItoCompanionMode::Puzzle, ItoAssist::DescribeStationOwner(), false, !ItoAssist::StationIsStrategic(), \"\");",
                      capability())

    def test_smart_follow_is_not_suspended_chapter_wide(self):
        self.assertNotIn("SmartFollow", station_end())
        self.assertNotIn("Clockwork", station_end())

    def test_a_time_step_release_keeps_codys_button(self):
        release = body(patched(TIME), "void ItoReleaseForStep(")
        guard = release.index("if (!ItoAssist::StationIsStrategic())")
        self.assertLess(guard, release.index("ItoAssist::HoldPosition(PlayerOwner, Held.Owner"))

    def test_the_kind_is_kept_when_a_step_refreshes_the_same_anchor(self):
        hold = body(source("ItoAssist.as"), "void HoldPosition(")
        self.assertIn("if (!bSame || Kind != StationStep)\n\t\t\tState.StationKind = Kind;", hold)


def nearest(point, plates):
    return min(math.dist(point, xy) for xy in plates.values())


class LampPlateTests(unittest.TestCase):
    def test_the_reach_is_to_the_nearest_lamp_plate(self):
        code = added(PLATE)
        self.assertIn("if (ItoTrioDistance(Human) > ItoTrioReach)", code)
        self.assertIn("ItoTrioLeader.ItoTrioDistance(Human) < ItoTrioReach", code)
        self.assertNotIn("Human.ActorLocation.Distance(ActorLocation) > ItoTrioReach", code)

    def test_may_on_plate_12_is_inside_the_puzzle(self):
        reach = constant(added(PLATE), "ItoTrioReach")
        may = LAMP_PLATES["BP_PressurePlate12"]
        self.assertGreater(math.dist(may, LAMP_PLATES["BP_PressurePlate11"]), reach, "log 058: the leader-plate distance flip-flopped")
        self.assertLess(nearest(may, LAMP_PLATES), reach)

    def test_the_companion_keeps_the_plate_it_stands_on(self):
        pick = body(patched(PLATE), "void ItoPickTrioPlate(")
        self.assertLess(pick.index("ItoTrioPlateOf(Companion)"), pick.index("for (APressurePlate Plate : ItoTrio)"))
        self.assertIn("if (Own != nullptr && Own != HumanPlate)", pick)

    def test_lamps_count_while_still_lit(self):
        code = patched(PLATE)
        grace = constant(code, "ItoLampGrace")
        self.assertLess(grace, LAMP_GRACE, "a lamp counted here is still lit in the level")
        self.assertIn("ItoReleasedAt = Time::GetGameTimeSeconds();", body(code, "void DeactivatePressurePlate("))
        self.assertIn("ItoTrio[0].ItoLampLit() && ItoTrio[1].ItoLampLit() && ItoTrio[2].ItoLampLit()", body(code, "void ItoTickTrio("))

    def test_the_clone_route_is_detected(self):
        grace = constant(patched(PLATE), "ItoLampGrace")

        def lit(intervals, t):
            return any(on <= t <= off + grace for on, off in intervals)

        # May's clone on 11 left at 9.3 s, May runs to 10_2 (8-9 s gone), Cody holds 12 throughout.
        presses = {"BP_PressurePlate11": [(1.0, 9.3)], "BP_PressurePlate10_2": [(9.6, 12.0)], "BP_PressurePlate12": [(0.0, 20.0)]}
        moments = [t / 10 for t in range(0, 200)]
        self.assertTrue(any(all(lit(p, t) for p in presses.values()) for t in moments))
        late = dict(presses, **{"BP_PressurePlate10_2": [(10.5, 12.0)]})
        self.assertFalse(any(all(lit(p, t) for p in late.values()) for t in moments), "never claimed when a lamp is already out")

    def test_solved_reports_the_real_puzzle(self):
        solved = body(patched(PLATE), "bool ItoPuzzleSolved(")
        self.assertIn("return ItoTrioLeader.bItoTrioSolved;", solved)
        self.assertIn("return bItoPairSolved;", solved)


class SymbolButtonTests(unittest.TestCase):
    def test_never_completed_by_the_mod(self):
        # The separated-puzzle behaviour that replaced the first-pound wait is covered by test_a8d6f3.
        code = patched(SYMBOLS)
        self.assertEqual(code.count("bPuzzleDone = true;"), original(SYMBOLS).count("bPuzzleDone = true;"))
        self.assertNotIn("bPuzzleDone =", added(SYMBOLS))


def overlay():
    return body(source("ItoHud.as"), "TArray<FString> BuildLines(")


class CompactOverlayTests(unittest.TestCase):
    def test_only_the_requested_fields(self):
        lines = overlay()
        labels = re.findall(r'Result\.Add\("([A-Za-z ]+): "', lines)
        self.assertEqual(labels, ["Human", "Puzzle", "Mechanism", "Adapter", "Mode", "Action", "Combat", "Vehicle", "Failure", "Report"])
        for gone in ("Chapter", "Smart Follow", "Task State", "Goals", "Requested Aim", "Jumps", "Health", "Spinner", "Button", "Status",
                     "ItoAuthority::Describe", "ItoGravity", "Location", "GetPathName"):
            self.assertNotIn(gone, lines)

    def test_optional_fields_only_when_relevant(self):
        lines = overlay()
        for label in ("Mechanism", "Adapter", "Action", "Combat", "Vehicle", "Failure", "Report"):
            add = lines.index(f'Result.Add("{label}: "')
            self.assertTrue(lines[:add].rstrip().endswith(")"), f"{label} is behind a condition")
            self.assertIn("if (", lines[:add].rsplit("\n", 2)[-2], label)

    def test_under_fifteen_percent_of_the_screen(self):
        hud = source("ItoHud.as")
        line = float(re.search(r"return ([\d.]+)f \* ItoText::Unit\(Size\);", body(hud, "float LineHeight(")).group(1))
        # Inside a puzzle the overlay never shows Combat and Vehicle; Failure is the rare extra line.
        puzzle_lines = len(re.findall(r"Result\.Add\(", overlay())) - 2
        height = puzzle_lines * line + 10 + 10
        self.assertLess(height / REFERENCE_HEIGHT, 0.15)
        self.assertIn("const int Width = 56;", hud)

    def test_adapter_and_place_are_short(self):
        hud = source("ItoHud.as")
        self.assertIn('Marks.Add(":");', body(hud, "TArray<FString> AdapterMarks("))
        self.assertIn("ItoPuzzle::Short(Checkpoint, 28)", body(hud, "FString PlaceLine("))


class ReportTests(unittest.TestCase):
    def test_the_detail_moved_from_the_overlay_is_in_f5(self):
        report = body(source("ItoReport.as"), "void WriteContext(")
        for field in ("requested_action", "current_action", "interaction_state", "target", "aim", "assist_result", "assist_failure",
                      "jumps", "health", "spinner", "combat_state", "authority", "gravity", "station_kind", "status", "used",
                      "station", "companion state", "smart_follow", "coop_task", "hammer_nail", "vehicle_assist", "combat", "nearby",
                      "history", "recovery"):
            self.assertIn(f'Field(Id, "{field}"', report)

    def test_full_paths_and_classes_stay_in_the_report(self):
        report = body(source("ItoReport.as"), "void WriteContext(")
        self.assertIn("System::GetPathName(Actor.Class)", report)
        self.assertIn('Field(Id, "mechanism", ItoLog::Describe(Puzzle.Mechanism));', report)


if __name__ == "__main__":
    unittest.main()
