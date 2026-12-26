"""Piston Launcher (BP_PistonLauncher_2, red button BP_GroundPoundButton6_17, hose BP_VacuumHose_PistonLauncher) held up
after the human's own ground pound while the companion takes the hose exhaust, and the rotating chandelier
(VacuumChandelier_2 / BP_VacuumHose_WeatherVane) slowed to 60% in solo.

The mirrors follow the original timeline and tick rules as the scripts read them; engine behaviour is validated in game.
"""
from __future__ import annotations

import re
import sys
import math
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

SCRIPTS = ROOT / "mod" / "Script" / "ItTakesOne"
PATCHES = ROOT / "mod" / "patches"
HOLD = (SCRIPTS / "ItoPistonHold.as").read_text(encoding="utf-8")
HOSE = (SCRIPTS / "ItoHoseAssist.as").read_text(encoding="utf-8")
LIFT = (SCRIPTS / "ItoPistonLift.as").read_text(encoding="utf-8")
SOLO = (SCRIPTS / "ItoSolo.as").read_text(encoding="utf-8")
PISTON_DIFF = (PATCHES / "Cake" / "LevelSpecific" / "Shed" / "Vacuum" / "PistonLauncher.as.diff").read_text(encoding="utf-8")
CHANDELIER_DIFF = (PATCHES / "Cake" / "LevelSpecific" / "Shed" / "Vacuum" / "VacuumChandelier.as.diff").read_text(encoding="utf-8")
POUND_DIFF = (PATCHES / "Vino" / "Buttons" / "GroundPoundButton.as.diff").read_text(encoding="utf-8")
PLAYER_DIFF = (PATCHES / "Vino" / "Characters" / "PlayerCharacter.as.diff").read_text(encoding="utf-8")
MANIFEST = (ROOT / "mod" / "manifest.json").read_text(encoding="utf-8")


def body(text, signature):
    start = text.index(signature)
    open_at = text.index("{", start)
    depth = 0
    for index in range(open_at, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[open_at:index + 1]
    raise ValueError(signature)


def added(diff):
    return "\n".join(line[1:] for line in diff.splitlines() if line.startswith("+") and not line.startswith("+++"))


# The piston's own timeline curve as cooked in BP_PistonLauncher: (time, value) keys, linear.
CURVE = ((0.0, 0.0), (0.75, 1.0), (1.75, 1.0), (2.5, 0.0))


def curve(t):
    for (t0, v0), (t1, v1) in zip(CURVE, CURVE[1:]):
        if t <= t1:
            return v0 + (v1 - v0) * (t - t0) / (t1 - t0)
    return CURVE[-1][1]


class Piston:
    """ActivatePiston, the timeline tick and the patch's hold, move and release, at a fixed step."""

    def __init__(self, hold_height=800.0):
        self.time, self.playing, self.reversed = 0.0, False, False
        self.hold_raised, self.held, self.stopped_rising = False, False, False
        self.hold_height = hold_height
        self.lowering = False
        self.shown = None

    def activate(self):
        if self.hold_raised:
            return
        self.time, self.playing, self.reversed, self.shown = 0.0, True, False, None

    def tick(self, dt):
        if self.playing:
            if self.reversed:
                self.time = max(self.time - dt, 0.0)
                if self.time <= 0.0:
                    self.playing = False
            else:
                self.time = min(self.time + dt, CURVE[-1][0])
                if self.time >= CURVE[-1][0]:
                    self.playing = False
            self.shown = None
        self.hold_if_raised()

    def hold_if_raised(self):
        if not self.hold_raised or self.held:
            return
        if self.lowering and not self.playing:
            self.lowering, self.playing, self.reversed = False, True, False
            return
        if not self.playing or self.reversed != self.lowering:
            return
        plateau = curve(self.time) >= 0.999
        if plateau and not self.lowering and self.hold_height < 799.0:
            self.lowering = self.reversed = True
            return
        height = 800.0 * curve(self.time)
        if height > self.hold_height if self.lowering else not plateau and height < self.hold_height:
            return
        self.playing, self.held, self.lowering = False, True, False
        self.stopped_rising = not plateau or self.hold_height < 799.0
        self.shown = self.hold_height

    def move(self, height):
        if not self.held:
            return
        self.lowering = self.reversed = height < self.hold_height
        self.hold_height, self.held, self.playing = height, False, True

    def release(self):
        was = self.held
        self.hold_raised = self.held = self.lowering = False
        if was:
            self.playing = True
            self.reversed = self.stopped_rising
        self.stopped_rising = False

    @property
    def height(self):
        return self.shown if self.shown is not None else 800.0 * curve(self.time)


class PistonMirrorTests(unittest.TestCase):
    def run_for(self, piston, seconds, dt=1 / 60):
        heights = []
        for _ in range(int(round(seconds / dt))):
            piston.tick(dt)
            heights.append(piston.height)
        return heights

    def test_without_the_hold_the_piston_rises_and_comes_back_down(self):
        piston = Piston()
        piston.activate()
        self.run_for(piston, 1.0)
        self.assertAlmostEqual(piston.height, 800.0)
        self.run_for(piston, 2.0)
        self.assertEqual(piston.height, 0.0)

    def test_held_it_stays_at_its_height_for_as_long_as_needed(self):
        for height in (800.0, 750.0, 705.0, 500.0):
            piston = Piston(height)
            piston.activate()
            piston.hold_raised = True
            heights = self.run_for(piston, 60.0)
            self.assertTrue(piston.held)
            self.assertFalse(piston.playing, "the timeline is stopped, not frozen every frame")
            self.assertEqual(piston.height, height)
            self.assertLessEqual(max(heights), 800.0)
            self.assertEqual(heights[-3000:], [height] * 3000)

    def test_below_the_top_it_never_reaches_the_original_top(self):
        piston = Piston(705.0)
        piston.activate()
        piston.hold_raised = True
        heights = self.run_for(piston, 5.0)
        self.assertLess(max(heights), 705.0 + 800.0 / 0.75 / 60.0 + 1e-6, "at most one frame of rise past the hold height before it is set")

    def test_a_second_pound_while_held_does_not_restart_it(self):
        piston = Piston(705.0)
        piston.activate()
        piston.hold_raised = True
        self.run_for(piston, 2.0)
        piston.activate()
        self.run_for(piston, 0.1)
        self.assertEqual(piston.height, 705.0)

    def test_release_plays_the_original_descent(self):
        piston = Piston()
        piston.activate()
        piston.hold_raised = True
        self.run_for(piston, 5.0)
        piston.release()
        self.run_for(piston, 1.5)
        self.assertLess(piston.height, 800.0)
        self.run_for(piston, 1.5)
        self.assertEqual(piston.height, 0.0)
        self.assertFalse(piston.playing)

    def test_release_below_the_top_plays_the_rise_backwards(self):
        piston = Piston(705.0)
        piston.activate()
        piston.hold_raised = True
        self.run_for(piston, 5.0)
        piston.release()
        heights = self.run_for(piston, 1.0)
        self.assertEqual(piston.height, 0.0)
        self.assertLess(max(heights), 705.0 + 800.0 / 0.75 / 60.0 + 1e-6, "no climb to the original top on the way down")
        self.assertEqual(heights, sorted(heights, reverse=True))

    def test_release_before_the_hold_height_changes_nothing(self):
        piston = Piston(705.0)
        piston.activate()
        piston.hold_raised = True
        self.run_for(piston, 0.3)
        piston.release()
        self.run_for(piston, 3.0)
        self.assertEqual(piston.height, 0.0)

    def test_the_hold_catches_its_height_even_at_low_frame_rates(self):
        for fps in (15, 30, 60, 144):
            for height in (800.0, 705.0):
                piston = Piston(height)
                piston.activate()
                piston.hold_raised = True
                self.run_for(piston, 3.0, 1 / fps)
                self.assertTrue(piston.held, (fps, height))
                self.assertEqual(piston.height, height)


def segment_distance(point, start, end):
    seg = [e - s for s, e in zip(start, end)]
    length2 = sum(c * c for c in seg)
    rel = [p - s for p, s in zip(point, start)]
    alpha = max(0.0, min(1.0, sum(a * b for a, b in zip(rel, seg)) / length2)) if length2 > 0 else 0.0
    closest = [s + c * alpha for s, c in zip(start, seg)]
    return math.dist(point, closest)


def hold_height(piston, axis_start, axis_end, suction_radius, human_radius, human_half_height, top=800.0, lowering=300.0, step=5.0, clearance=30.0):
    """Mirror of ItoPistonHold::HoldHeight."""
    needed = suction_radius + human_radius + clearance
    height = top
    while height >= top - lowering:
        feet = (piston[0], piston[1], piston[2] + height)
        gap = min(segment_distance((feet[0], feet[1], feet[2] + human_radius + (2 * human_half_height - 2 * human_radius) * s / 8.0), axis_start, axis_end)
                  for s in range(9))
        if gap >= needed:
            return height
        height -= step
    return top


class HoldHeightTests(unittest.TestCase):
    def test_report_rm66jp_geometry_gives_a_lower_hold(self):
        """The intake axis 185 uu above the top, across the human: the original top left the human inside the suction."""
        axis = ((-600.0, 0.0, 985.0), (600.0, 0.0, 985.0))
        height = hold_height((0.0, 0.0, 0.0), *axis, suction_radius=70.0, human_radius=30.0, human_half_height=88.0)
        self.assertLess(height, 800.0)
        self.assertGreaterEqual(height, 500.0)
        self.assertEqual(height, 705.0)

    def test_a_clear_top_and_an_unreachable_one_keep_800(self):
        far = ((-600.0, 3000.0, 985.0), (600.0, 3000.0, 985.0))
        self.assertEqual(hold_height((0.0, 0.0, 0.0), *far, suction_radius=70.0, human_radius=30.0, human_half_height=88.0), 800.0)
        through = ((0.0, 0.0, 0.0), (0.0, 0.0, 2000.0))
        self.assertEqual(hold_height((0.0, 0.0, 0.0), *through, suction_radius=70.0, human_radius=30.0, human_half_height=88.0), 800.0,
                         "never more than the lowering limit; the evidence says why")

    def test_the_script_matches_the_mirror(self):
        for constant in ("const float LiftHeight = 800.f;", "const float MaxLowering = 300.f;", "const float HeightStep = 5.f;", "const float SuctionClearance = 30.f;"):
            self.assertIn(constant, HOLD)
        height = body(HOLD, "float HoldHeight(")
        self.assertIn("Hose.FrontVacuumMode == EVacuumMode::Blow ? Hose.BackCapsule : Hose.FrontCapsule", height, "the sucking end's own capsule")
        self.assertIn("Suction.UpVector * FMath::Max(Suction.ScaledCapsuleHalfHeight - Suction.ScaledCapsuleRadius, 0.f)", height)
        self.assertIn("const float Needed = Suction.ScaledCapsuleRadius + HumanRadius + SuctionClearance;", height)
        self.assertIn("for (float Height = LiftHeight; Height >= LiftHeight - MaxLowering; Height -= HeightStep)", height)
        self.assertIn("for (int Sample = 0; Sample <= 8; ++Sample)", height)
        self.assertIn("return LiftHeight;", height)
        check = body(HOLD, "void CheckActivation(")
        self.assertIn("State.RideHeight = ItoPistonHold::HoldHeight(Piston, State.Hose, Player, HeightEvidence);\n\t\tItoPistonHold::MeasureClimb(State, Player);", check)
        self.assertIn('" climb height " + int(State.ClimbHeight) + ", ride height " + int(State.RideHeight) + " (original top "', check)


class PistonPatchTests(unittest.TestCase):
    def test_extension_only_and_gated(self):
        self.assertFalse([l for l in PISTON_DIFF.splitlines() if l.startswith("-") and not l.startswith("---")])
        request = body(PISTON_DIFF.replace("\n+", "\n"), "bool ItoRequestHold(")
        self.assertIn('if (!ItoSolo::ShouldAdapt(this, "PistonHold"))', request)
        self.assertIn("ItoHoldHeight = FMath::Clamp(Height, 0.f, 800.f);", request)
        for name in ("PistonLauncher", "VacuumChandelier"):
            self.assertIn(f'"patch": "patches/Cake/LevelSpecific/Shed/Vacuum/{name}.as.diff"', MANIFEST)

    def test_hold_stops_the_original_timeline_at_its_height(self):
        code = added(PISTON_DIFF)
        hold = body(code, "bool ItoHoldIfRaised(")
        self.assertIn("!LaunchTimeLike.IsPlaying() || LaunchTimeLike.IsReversed() != bItoLowering", hold)
        self.assertIn("const bool bPlateau = LaunchTimeLike.GetValue() >= 0.999f;", hold)
        self.assertIn("if (bItoLowering ? Current > ItoHoldHeight : !bPlateau && Current < ItoHoldHeight)\n\t\t\treturn false;", hold)
        self.assertIn("LaunchTimeLike.Stop();", hold)
        self.assertIn("bItoStoppedRising = !bPlateau || ItoHoldHeight < 799.f;", hold)
        self.assertIn("UpdateLaunch(ItoHoldHeight / 800.f);", hold)
        release = body(code, "void ItoReleaseHold(")
        self.assertIn("if (bItoStoppedRising)\n\t\t\tLaunchTimeLike.Reverse();\n\t\telse\n\t\t\tLaunchTimeLike.Play();", release)
        self.assertIn("if (bItoHoldRaised)", code)
        for forbidden in ("SetActorEnableCollision", "SetCollisionEnabled", "SetActorLocation", "TeleportTo", "SetActorTickEnabled"):
            self.assertNotIn(forbidden, code)

    def test_the_press_task_leaves_a_held_piston_alone(self):
        self.assertIn("if (ItoPistonHold::IsHeld(Under))\n\t\t\treturn;", LIFT.replace("\r\n", "\n"))


class PistonCapabilityTests(unittest.TestCase):
    def test_only_a_legitimate_pound_by_the_human_activates_it(self):
        self.assertIn('ItoContext::NoteInteraction(Player, this, "ground pound");', POUND_DIFF)
        check = body(HOLD, "void CheckActivation(")
        self.assertIn('Context.InteractionKind != "ground pound"', check)
        self.assertIn("ItoPistonHold::ActivationWindow", check)
        self.assertIn('ItoSolo::ShouldAdapt(Piston, "PistonHold")', check)
        self.assertIn('Row.Method != "ActivatePiston"', body(HOLD, "APistonLauncher PistonActivatedBy("), "the catalog says the button fires the piston")
        self.assertIn("Piston.ItoRequestHold(State.ClimbHeight);", check)
        self.assertIn('RequestRide(State, "the red button was pounded");', check, "no walk-to-button task and no View, LB or D-pad")

    def test_the_human_capability_is_added_and_solo_only(self):
        self.assertIn('+		AddCapability(n"ItoPistonHoldCapability");', PLAYER_DIFF)
        capability = body(HOLD, "class UItoPistonHoldCapability")
        self.assertIn("if (!ItoSolo::IsHuman(Player))", capability)
        self.assertIn('ItoPistonHold::Release(State, "the solo session ended; original behaviour restored");', capability)
        self.assertIn('return EItoAdapterTier::Family;', body(SOLO, "EItoAdapterTier TierOf("))
        self.assertIn('Adaptation == "PistonHold" || Adaptation == "ChandelierSpeed"', SOLO)

    def test_every_way_out_releases_the_hold(self):
        tick = body(HOLD, "void TickActive(")
        self.assertIn('"the piston unloaded with its level"', tick)
        self.assertIn('"the piston was disabled by its level"', tick)
        update = body(HOLD, "void UpdateHold(")
        for why in ('"the piston was not activated"', '"puzzle progressed"', '"the human left the puzzle, "'):
            self.assertIn(why, update)
        self.assertIn('"the human activated another piston"', body(HOLD, "void CheckActivation("))
        release = body(HOLD, "void Release(")
        self.assertIn("State.Piston.ItoReleaseHold();", release)
        self.assertIn("ItoContext::SetPiston(nullptr, \"\");", release)

    def test_the_puzzle_is_done_when_the_next_stage_reverses_the_hose(self):
        self.assertIn("return (Hose.FrontVacuumMode == EVacuumMode::Blow) != bFrontBlowsAtStart;", body(HOLD, "bool IsReversed("))
        self.assertIn('ItoContext::NoteCompleted("Piston Launcher (', body(HOLD, "void UpdateHold("))

    def test_respawn_and_failed_rides_ask_again(self):
        ride = body(HOLD, "void UpdateRide(")
        self.assertIn("State.bCrossed", ride)
        self.assertIn("ItoPistonHold::RideRetryDelay || IsPlayerDead(Player)", ride)
        self.assertIn("RequestRide(State,", ride)

    def test_automatic_companion_off_keeps_the_hold_but_not_the_ride(self):
        request = body(HOLD, "void RequestRide(")
        self.assertIn("if (!ItoConfig::IsOn(ItoConfig::AutoCompanion))", request)
        self.assertLess(request.index("AutoCompanion"), request.index("State.RideRequest = State.Hose;"))


class HoseRideTests(unittest.TestCase):
    def test_a_ride_request_takes_over_a_kept_task_or_the_weather_vane(self):
        """Report ITO-RM66JP: after the switch the held exhaust became a kept task and the ride request waited forever."""
        tick = body(HOSE, "void TickActive(")
        self.assertIn("if (Hose != nullptr && ItoPistonHold::HasRideRequest())\n\t\t\tTakeRideOver();", tick)
        self.assertIn("AVacuumHoseActor Ride = ItoPistonHold::TakeRideRequest();", tick)
        self.assertIn("StartPistonRide(Ride);", tick)
        take = body(HOSE, "void TakeRideOver(")
        self.assertIn("ConvertToRide(", take)
        self.assertIn("FinishTask(", take, "a kept or vane task elsewhere ends safely first")
        convert = body(HOSE, "ConvertToRide(FString Why")
        self.assertIn("Task = EItoHoseTask::Traversal;", convert)
        self.assertIn("ItoPistonHold::RideStarted(", convert)

    def test_planned_landing_then_direct_aim_then_a_reasoned_refusal(self):
        start = body(HOSE, "bool StartPistonRide(")
        self.assertLess(start.index("StageCandidate(Candidate, false, Planned)"), start.index("DirectStage(Candidate, Reason)"))
        self.assertIn("ItoPistonHold::RideRefused(Candidate,", start)
        self.assertIn("bPistonRide = true;", start)
        self.assertIn("ItoPistonHold::RideStarted(Candidate,", start)
        direct = body(HOSE, "UItoHoseCandidate DirectStage(")
        self.assertIn("IsConsumed(Candidate, Row, Target, Done)", direct)
        self.assertIn("ItoHoseAim::SolvePitch(", direct)

    def test_the_ride_waits_for_the_human_and_reports_the_crossing(self):
        self.assertIn("bPistonRide ? PistonRideTimeout : TaskTimeout", HOSE)
        self.assertIn("const float PistonRideTimeout = 120.f;", HOSE)
        finish = HOSE[HOSE.index("const bool bWasPistonRide = bPistonRide;"):]
        self.assertIn("const bool bCrossed = bLanded && !bFailure;", finish)
        self.assertIn("ItoPistonHold::RideFinished(Finished, Outcome, bCrossed);", finish)


class ChandelierTests(unittest.TestCase):
    def test_extension_only_compensation_with_the_original_step_intact(self):
        self.assertFalse([l for l in CHANDELIER_DIFF.splitlines() if l.startswith("-") and not l.startswith("---")])
        self.assertIn("\n \t\t\t\tAddActorLocalRotation(FRotator(0.f, CurrentRotationRate, 0.f));", CHANDELIER_DIFF, "the original step is a kept context line")
        code = added(CHANDELIER_DIFF)
        self.assertIn("AddActorLocalRotation(FRotator(0.f, CurrentRotationRate * (ItoStepScale - 1.f), 0.f), false, ItoHit, false);", code)
        self.assertIn("const float ItoSoloRotationScale = 0.6f;", code)
        self.assertIn('ItoSolo::ShouldAdapt(this, "ChandelierSpeed") ? ItoSoloRotationScale : 1.f', code)
        for forbidden in ("SetGlobalTimeDilation", "CustomTimeDilation", "DesiredRotationRate =", "CurrentRotationRate ="):
            self.assertNotIn(forbidden, code, "the original rates, interpolation and world time stay untouched")

    def test_the_net_turn_is_60_percent_and_never_accumulates(self):
        def run(scale, ticks=600, desired=1.2, dt=1 / 60):
            current, yaw = 0.0, 0.0
            for _ in range(ticks):
                current += (desired - current) * min(dt * 2.0, 1.0)
                if current > 0:
                    yaw += current
                    if scale < 1:
                        yaw += current * (scale - 1)
            return yaw, current
        original, rate_a = run(1.0)
        solo, rate_b = run(0.6)
        self.assertAlmostEqual(solo / original, 0.6)
        self.assertEqual(rate_a, rate_b, "the rate itself is never scaled, so nothing compounds")
        self.assertGreater(solo, 0, "same direction")

    def test_restored_outside_solo_and_logged(self):
        code = added(CHANDELIER_DIFF)
        scale = body(code, "float ItoRotationScale(")
        self.assertIn("if (Now - ItoScaleChecked >= 1.f)", scale, "rechecked, not cached forever")
        self.assertIn("original rotation rate", scale)
        self.assertIn("applied", scale)
        self.assertIn('"Weather Vane / Rotating Chandelier "', scale)
        self.assertIn("if (ItoStepScale < 1.f)", code, "scale 1 outside solo runs only the original step")


if __name__ == "__main__":
    unittest.main()
