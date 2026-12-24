"""E9B4D7: HoldPosition for the companion, mechanism release apart from recall, the Gates of Time launch pad, clone steps and lamp plates."""
from __future__ import annotations

import re
import unittest

from helpers import ROOT  # noqa: F401

import script_lint  # noqa: E402
from test_spaced_out_sidescroller import added, body, patched, source

TIME = "Cake/LevelSpecific/Clockwork/TimeControlMechanic/TimeControlComponent.as"
PLATE = "Vino/PressurePlate/PressurePlate.as"

# Cooked Clockwork_Tutorial_BP: the three lamp plates of BP_ClockTownIntro_PuzzleManager_2 (x, y).
LAMP_PLATES = {
    "BP_PressurePlate10_2": (-468983.0, 124616.0),
    "BP_PressurePlate11": (-471213.0, 124515.0),
    "BP_PressurePlate12": (-469811.0, 120385.0),
}
# BP_ClockTownIntro_PuzzleManager DeactivateLight: a lamp goes out 0.95 s after its plate is left.
LAMP_GRACE = 0.95


def constant(text, name):
    return float(re.search(r"const float " + name + r" = (-?[\d.]+)f;", text).group(1))


def assist():
    return source("ItoAssist.as")


def capability():
    return source("ItoCompanionCapability.as")


class StationStateTests(unittest.TestCase):
    def test_a_station_keeps_the_place_like_a_hold_lease(self):
        keeps = body(assist(), "bool KeepsPlace(")
        self.assertIn("(IsBusy() && State.Mode == EItoAssistMode::Hold)", keeps)
        self.assertIn("HoldsPosition(ItoSolo::GetCompanion())", keeps)

    def test_a_station_ends_when_its_holder_is_controlled_or_its_anchor_unloads(self):
        holds = body(assist(), "bool HoldsPosition(")
        self.assertIn("if (!ItoSolo::IsCompanion(Player))", holds)
        self.assertIn("is the controlled character now", holds)
        self.assertIn("!System::IsValid(State.StationAnchor)", holds)
        self.assertIn("Anchor.IsActorBeingDestroyed()", holds)

    def test_the_station_is_separate_from_the_task_lease(self):
        hold = body(assist(), "void HoldPosition(")
        for word in ("State.Mechanism", "State.Mode =", "State.Phase =", "Acquire("):
            self.assertNotIn(word, hold)
        leave = body(assist(), "void LeavePosition(")
        self.assertIn("State.StationOwner = EHazePlayer::MAX;", leave)
        self.assertIn("State.StationAnchor = nullptr;", leave)
        self.assertNotIn("ForceClear", leave)

    def test_overlay_states(self):
        activity = body(assist(), "FString Activity(")
        for state in ('"Holding Time"', '"Waiting for Partner"', '"Holding Position"', '"Riding Platform"', '"Following"'):
            self.assertIn(state, activity)
        patch = patched(TIME)
        for state in ('"Waiting for Launch: ', '"Waiting for Clone: ', '"Holding Time: '):
            self.assertIn(state, patch)


class StationCompanionTests(unittest.TestCase):
    def test_the_station_runs_after_real_recovery_and_before_doors_combat_and_follow(self):
        tick = body(capability(), "void TickActive(")
        invalid = tick.index("if (!Invalid.IsEmpty())")
        station = tick.index("if (HoldStation(Human, DeltaTime))")
        self.assertLess(invalid, station)
        self.assertLess(station, tick.index("if (AssistDoor(Human, DeltaTime))"))
        recover = tick[invalid:station]
        self.assertIn("ItoAssist::LeavePosition(", recover)
        self.assertLess(recover.index("ItoAssist::LeavePosition("), recover.index("Recover(Human, Invalid);"))

    def test_holding_stops_walking_and_publishes_no_follow(self):
        hold = body(capability(), "bool HoldStation(")
        self.assertIn('StopWalking("holding position: " + ItoAssist::DescribeStation(), "Station");', hold)
        self.assertIn("ItoAuthority::PublishOwner(EItoCompanionMode::Puzzle,", hold)
        self.assertIn("FarTime = 0.f;", hold)
        for word in ("ItoRecall::Request", "Teleport", "SetActorLocation", "StartWalking", "Jump"):
            self.assertNotIn(word, hold)

    def test_station_end_reasons(self):
        end = body(capability(), "FString StationEnd(")
        self.assertIn("IsPlayerDead(Player)", end)
        self.assertIn("ItoAssist::StationDrift(Player)", end)
        self.assertIn("Human.bIsControlledByCutscene", end)
        self.assertIn("!ItoAssist::StationChosen() && !bSeparated && !ItoConfig::IsOn(ItoConfig::AutoCompanion)", end)
        self.assertIn("StationAway < StationAwayLimit", end)
        self.assertNotIn("Since", end)

    def test_section_loading_and_cutscene_end_the_station(self):
        text = capability()
        self.assertIn('ItoAssist::LeavePosition("the human reached " + NewSection);', body(text, "void TrackSection("))
        self.assertIn("Game::IsInLoadingScreen() && ItoAssist::HoldsPosition(Player)", text)
        self.assertIn("Player.bIsControlledByCutscene && ItoAssist::HoldsPosition(Player)", text)

    def test_the_automatic_regroup_is_refused_while_holding_position(self):
        step = body(capability(), "void StepTransition(")
        self.assertIn("if (ItoAssist::KeepsPlace())", step)
        self.assertIn("ItoAssist::DescribeStation()", step)

    def test_manual_recall_releases_the_station(self):
        recall = source("ItoRecall.as")
        release = recall.index("ItoAssist::RequestRelease();")
        self.assertIn("ItoAssist::LeavePosition(", recall[release:release + 200])


class LeaveBehindTests(unittest.TestCase):
    def test_the_switch_leaves_the_character_at_its_step_before_the_swap(self):
        switch = body(source("ItoControl.as"), "void RequestSwitch(")
        keep = switch.index("KeepTimeControl(From);")
        leave = switch.index("ItoStation::LeaveBehind(From);")
        self.assertLess(keep, leave)
        self.assertLess(leave, switch.index('System::ExecuteConsoleCommand("Haze.SwapControllers");'))

    def test_puzzle_step_context(self):
        step = body(source("ItoStation.as"), "FString PuzzleStep(")
        order = ["TimeSupport(Floor)", "Cast<APressurePlate>(Floor)", "TimeComp.GetLockedOnComponent()", "Sequence.IsCloneActive()",
                 "ItoMechanisms::NearestCoop("]
        positions = [step.index(word) for word in order]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("Move.IsGrounded()", step)

    def test_the_station_module_moves_nothing(self):
        text = source("ItoStation.as")
        for word in ("SetActorLocation", "Teleport", "ItoRecall", "ForceClear", "NetSetActorOnPlate"):
            self.assertNotIn(word, text)
        self.assertEqual(script_lint.NAMESPACE_MODULES["ItoStation::"], "ItTakesOne.ItoStation")


class TimeReleaseTests(unittest.TestCase):
    def test_the_rest_runs_first_and_a_switch_to_cody_hands_the_object_over(self):
        solo = body(patched(TIME), "private void ItoTickSoloHold(")
        self.assertTrue(solo.lstrip("{\n\t").startswith("ItoTickRest();"))
        hand = solo.index("ItoHandToHuman();")
        self.assertLess(solo.index("ItoTickKept();"), hand)
        self.assertLess(hand, solo.index("ItoHoldBlocker()"))
        transfer = body(patched(TIME), "private void ItoHandToHuman(")
        self.assertIn("ItoHeld.ForcedPlayerAction = ETimeControlPlayerAction::Nothing;", transfer)
        self.assertIn("bItoTransfer = true;", transfer)
        self.assertIn("ItoHandBackAt = Now;", transfer)
        kept = body(patched(TIME), "private void ItoTickKept(")
        self.assertIn("(bItoTransfer ? ItoTransferGrace : ItoHandBackGrace)", kept)

    def test_a_step_release_keeps_cody_at_his_station(self):
        step = body(patched(TIME), "private void ItoReleaseForStep(")
        self.assertIn("ItoRelease(Why);", step)
        self.assertIn("ItoAssist::HoldPosition(PlayerOwner, Held.Owner,", step)
        self.assertIn("!ItoSolo::IsCompanion(PlayerOwner)", step)
        solo = body(patched(TIME), "private void ItoTickSoloHold(")
        self.assertIn('else if (Why == "the human May no longer needs it")\n\t\t\t\tItoReleaseForStep(Why, false, 0.f);', solo)

    def test_ending_releases_still_free_cody(self):
        solo = body(patched(TIME), "private void ItoTickSoloHold(")
        self.assertIn("else\n\t\t\t\tItoRelease(Why);", solo)
        reason = body(patched(TIME), "FString ItoHeldReleaseReason(")
        for why in ("the time hold lost its task", "the level took over Cody's time control", "the object can no longer be time controlled"):
            self.assertIn(why, reason)

    def test_hysteresis(self):
        reason = body(patched(TIME), "FString ItoHeldReleaseReason(")
        self.assertIn("!ItoMayNear(ItoHeld, ItoHeld.ItoNearRadius * ItoNearHysteresis)", reason)
        self.assertEqual(constant(patched(TIME), "ItoNearHysteresis"), 2.5)

    def test_release_clears_the_step_flags(self):
        release = body(patched(TIME), "private void ItoRelease(")
        for flag in ("bItoTransfer = false;", "bItoLaunching = false;", "ItoOnPadSince = -1.f;"):
            self.assertIn(flag, release)
        self.assertIn("if (System::IsValid(Held))\n\t\t\tHeld.bItoSpringFire = false;", release)

    def test_the_patch_moves_no_character_and_sets_no_point(self):
        for word in ("SetActorLocation", "TeleportActor", "ManuallySetPointInTime", "SetPlaybackPosition", "ActivateClone", "PlaceClone"):
            self.assertNotIn(word, added(TIME))


class LaunchPadTests(unittest.TestCase):
    def test_the_pad_is_recognized_by_its_placed_name(self):
        pad = body(patched(TIME), "bool ItoIsLaunchPad(")
        self.assertIn('Own.StartsWith("BP_WeightAndLaunchPad")', pad)
        drive = body(patched(TIME), "private void ItoDriveHeld(")
        self.assertLess(drive.index("if (ItoIsLaunchPad(ItoHeld))"), drive.index("ItoReachedUseful(ItoHeld)"))
        kept = body(patched(TIME), "private void ItoTickKept(")
        self.assertIn("ItoDrivePad(ETimeControlPlayerAction::Nothing);", kept)

    def test_arming_needs_may_grounded_on_the_pad(self):
        arm = body(patched(TIME), "ETimeControlPlayerAction ItoArmPad(")
        self.assertIn("Pad.ItoNeedOf(May) < ItoStandingNeed", arm)
        self.assertIn("Now - ItoOnPadSince < ItoLaunchSettle", arm)
        self.assertIn("bItoLaunching = true;", arm)

    def test_launch_model(self):
        """Headless mirror of ItoDrivePad/ItoArmPad: one launch only after May has settled, then a rest."""
        text = patched(TIME)
        settle, arm, fired, rest = (constant(text, name) for name in ("ItoLaunchSettle", "ItoLaunchArmPoint", "ItoLaunchFiredPoint", "ItoLaunchCooldown"))

        def run(on_pad_at, speed=1.0, dt=0.05, until=12.0):
            point, launching, since, launches, rested_until, held = 1.0, False, -1.0, [], -1.0, True
            t = 0.0
            while t < until:
                standing = on_pad_at(t)
                if not held and t >= rested_until and standing:
                    held = True
                if held:
                    if launching and point >= fired:
                        launches.append(t)
                        held, launching, since, rested_until = False, False, -1.0, t + rest
                    elif launching:
                        point = min(1.0, point + speed * dt)
                    elif point > arm:
                        point = max(0.0, point - speed * dt)
                    elif not standing:
                        since = -1.0
                    else:
                        since = t if since < 0 else since
                        if t - since >= settle:
                            launching = True
                t += dt
            return launches

        self.assertEqual(run(lambda t: False), [])
        self.assertEqual(run(lambda t: 1.0 <= t < 1.2), [])
        launches = run(lambda t: t >= 1.5 and t < 3.0)
        self.assertEqual(len(launches), 1)
        self.assertGreaterEqual(launches[0], 1.5 + settle)
        self.assertEqual(len(run(lambda t: t >= 1.5)), 2)
        twice = run(lambda t: t >= 1.5)
        self.assertGreaterEqual(twice[1] - twice[0], rest)


class CloneStepTests(unittest.TestCase):
    def test_only_the_clone_puzzles_release_on_a_placed_clone(self):
        step = body(patched(TIME), "bool ItoIsCloneStep(")
        self.assertIn('Own.StartsWith("BP_TimeControllablePlatformAndWheel")', step)
        self.assertIn('Own.StartsWith("BP_TimeControlElevator")', step)
        rest = body(patched(TIME), "private void ItoTickRest(")
        self.assertIn("const bool bPlaced = bClone && !bItoCloneWasActive;", rest)
        self.assertIn("ItoIsCloneStep(ItoHeld) && ItoMayNear(ItoHeld, ItoCloneNear)", rest)
        self.assertIn(", true, 0.f);", rest)

    def test_the_object_waits_until_the_clone_is_used(self):
        rest = body(patched(TIME), "private void ItoTickRest(")
        self.assertIn('else if (bItoCloneWait && !bClone)\n\t\t\tEnded = "May used or removed her clone";', rest)
        self.assertIn("!ItoMayNear(ItoRested, ItoCloneLeft)", rest)
        resting = body(patched(TIME), "bool ItoResting(")
        self.assertIn("return bItoCloneWait || Time::GetGameTimeSeconds() < ItoRestedUntil;", resting)
        offer = body(patched(TIME), "void ItoOffer(")
        self.assertLess(offer.index("ItoHeldNeed = Need;"), offer.index("if (ItoResting(ActorTimeComp))"))

    def test_clone_state_comes_from_mays_own_component(self):
        clone = body(patched(TIME), "bool ItoMayCloneActive(")
        self.assertIn("UTimeControlSequenceComponent::Get(PlayerOwner.OtherPlayer)", clone)
        self.assertIn("Sequence.IsCloneActive()", clone)

    def test_clone_cycle_model(self):
        """Hold, clone placed (release, wait), clone used (free), offered again (hold): the bird and lift sequence."""
        events = ["offer", "clone_on", "offer", "offer", "clone_off", "offer"]
        held, wait, was, log = False, False, False, []
        for event in events:
            clone = {"clone_on": True, "clone_off": False}.get(event, was)
            if clone and not was and held:
                held, wait = False, True
                log.append("release")
            was = clone
            if wait and not clone:
                wait = False
                log.append("free")
            if event == "offer" and not held and not wait:
                held = True
                log.append("hold")
        self.assertEqual(log, ["hold", "release", "free", "hold"])


class LampPlateTests(unittest.TestCase):
    def test_the_lamp_plates_are_found_in_the_tutorial_only(self):
        trio = body(patched(PLATE), "void ItoFindTrio(")
        self.assertIn('Contains("/Clockwork_Tutorial_BP.")', trio)
        self.assertIn('ItoMechanisms::LevelActor(this, "BP_PressurePlate11")', trio)
        names = body(patched(PLATE), "TArray<FString> ItoTrioNames(")
        for name in LAMP_PLATES:
            self.assertIn('"' + name + '"', names)

    def test_the_companion_holds_the_plate_farthest_from_the_human(self):
        pick = body(patched(PLATE), "void ItoPickTrioPlate(")
        self.assertIn("Plate != HumanPlate && Distance > Farthest", pick)
        tick = body(patched(PLATE), "void ItoTickTrio(")
        self.assertIn('ItoCoopTask::Post(ItoTrioHeld, "ClockworkTrioPlates"', tick)
        self.assertIn("ItoTrioHeld.ItoHoldForCompanion(Companion, true)", tick)
        end = body(patched(PLATE), "void ItoEndTrio(")
        self.assertIn("Held.NetSetActorOnPlate(ItoTrioPresser, false);", end)

    def test_the_latch_stands_in_for_the_clone_for_a_human_cody_only(self):
        latch = body(patched(PLATE), "bool ItoTrioLatch(")
        self.assertIn("!Leaving.IsCody() || !ItoSolo::IsHuman(Leaving)", latch)
        self.assertIn("ItoTrioLeader.ItoTrioHeld == this || ItoTrioLeader.ItoTrioPresser == nullptr", latch)
        leave = body(patched(PLATE), "void NetSetActorOnPlate(")
        self.assertIn("if (ActorsOnPlate.Num() == 0 && ItoTrioLatch(ImpactingActor))\n\t\t\t\treturn;", leave)

    def test_lamp_model(self):
        """Headless lamp manager: all three lamps lit at once, each lamp lit until 0.95 s after its plate is left."""
        names = list(LAMP_PLATES)

        def farthest(human_plate):
            hx, hy = LAMP_PLATES[human_plate]
            return max((n for n in names if n != human_plate), key=lambda n: (LAMP_PLATES[n][0] - hx) ** 2 + (LAMP_PLATES[n][1] - hy) ** 2)

        def solved(presses, latch=False):
            # presses: plate -> list of (on, off) intervals; a latched plate stays pressed until the end
            def lit(plate, t):
                for on, off in presses.get(plate, []):
                    if on <= t and (latch and plate in latch or t <= off + LAMP_GRACE):
                        return True
                return False
            return any(all(lit(p, step / 20.0) for p in names) for step in range(0, 400))

        companion = farthest("BP_PressurePlate11")
        self.assertEqual(companion, "BP_PressurePlate12")
        others = [n for n in names if n not in ("BP_PressurePlate11", companion)]
        self.assertEqual(others, ["BP_PressurePlate10_2"])
        hold = [(0.0, 99.0)]
        cody_run = {companion: hold, "BP_PressurePlate11": [(1.0, 2.0)], "BP_PressurePlate10_2": [(8.0, 9.0)]}
        self.assertFalse(solved(cody_run))
        self.assertTrue(solved(cody_run, latch={"BP_PressurePlate11"}))
        may_clone = {companion: hold, "BP_PressurePlate11": [(1.0, 2.0), (9.3, 12.0)], "BP_PressurePlate10_2": [(8.0, 9.0)]}
        self.assertTrue(solved(may_clone))


class DiagnosticsTests(unittest.TestCase):
    def test_overlay_and_report_fields(self):
        hud = source("ItoHud.as")
        self.assertIn('Result.Add("Mode: " + ItoPuzzle::Short(ItoAssist::Activity(ItoContext::RidingPlatform()), 36)', hud)
        report = source("ItoReport.as")
        self.assertIn('Field(Id, "companion state", ItoAssist::Activity(ItoContext::RidingPlatform()));', report)
        self.assertIn('Field(Id, "station", ItoAssist::DescribeStation());', report)

    def test_no_per_frame_logs(self):
        hold = body(capability(), "bool HoldStation(")
        self.assertNotIn("ItoLog::", hold)
        self.assertNotIn("ItoLog::", body(assist(), "void NoteActivity("))


class DefaultsTests(unittest.TestCase):
    def test_defaults_stay(self):
        config = source("ItoConfig.as")
        self.assertNotIn('"Automatic Companion"', config.split("UItoConfigState State(")[1])
        self.assertIn("bool AutomationOn(int Stored, bool bDevelopment)", config)
        self.assertIn('Toggle("MOVEMENT", Noclip, "Walk Through Walls (No Clip)", 0)', config)
        self.assertIn('Toggle("PLAYER", InfiniteHealth, "Infinite Health", 0)', config)


if __name__ == "__main__":
    unittest.main()
