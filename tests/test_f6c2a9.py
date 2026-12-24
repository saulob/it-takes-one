"""F6C2A9: Cody keeps the time hold through a switch to May; the tutorial levers are pulled together; May walks through the blink door."""
from __future__ import annotations

import re
import unittest

from helpers import patcher

from test_campaign_simplification import run_door
from test_spaced_out_sidescroller import added, body, diff_of, original, patched, source

TIME = "Cake/LevelSpecific/Clockwork/TimeControlMechanic/TimeControlComponent.as"
CAPABILITY = "Cake/LevelSpecific/Clockwork/TimeControlMechanic/CharacterTimeControlCapability.as"
LEVER = "Cake/LevelSpecific/Clockwork/LeaveCloneMechanic/TeleportableThreeShotInteraction.as"

# Cooked Castle_Dungeon_BP / _Geo, level space: BP_CastleDoor15's pivot, the bars, the two doorways the route uses.
DOOR = (4113.0, 26527.0)
BARS_X, BARS_Y = (4094.0, 4985.0), (26297.0, 26350.0)
DOORWAY_WEST = ((3960.0, 4137.0), (26376.0, 26964.0))
DOORWAY_SOUTH = ((3910.0, 4098.0), (25529.0, 26121.0))


def waypoints():
    route = body(source("ItoCastleDoors.as"), "bool BlinkDoorRoute(")
    return [(DOOR[0] + float(x), DOOR[1] + float(y)) for x, y in re.findall(r"AddWaypoint\(OutRoute, Origin, (-?[\d.]+)f, (-?[\d.]+)f, Height\)", route)]


def inside(point, box):
    (x0, x1), (y0, y1) = box
    return x0 <= point[0] <= x1 and y0 <= point[1] <= y1


class TimeHoldSwitchTests(unittest.TestCase):
    def test_the_original_capability_never_deactivates_while_forced(self):
        should = body(original(CAPABILITY), "EHazeNetworkDeactivation ShouldDeactivate(")
        self.assertIn("if (TimeComp.ForcedTimeControlComponent != nullptr)\n\t\t\treturn EHazeNetworkDeactivation::DontDeactivate;",
                      should.replace("\r\n", "\n"))

    def test_the_hold_is_forced_before_the_controller_swap(self):
        switch = body(source("ItoControl.as"), "void RequestSwitch(")
        self.assertLess(switch.index("KeepTimeControl(From);"), switch.index('System::ExecuteConsoleCommand("Haze.SwapControllers");'))
        keep = body(source("ItoControl.as"), "void KeepTimeControl(")
        self.assertIn("if (!From.IsCody())", keep)
        self.assertIn("if (TimeComp != nullptr && TimeComp.IsTimeControlActive())\n\t\t\tTimeComp.ItoKeepForSwitch();", keep)

    def test_the_switch_keeps_the_humans_object_point_and_place(self):
        self.assertEqual(patcher.is_extension_only(diff_of(TIME)), [])
        keep = body(patched(TIME), "bool ItoKeepForSwitch(")
        self.assertIn("UTimeControlActorComponent LockedOn = GetLockedOnComponent();", keep)
        self.assertIn('ItoSolo::ShouldAdapt(LockedOn.Owner, "ClockworkTimeHold")', keep)
        self.assertIn("ItoKeptPoint = LockedOn.GetPointInTime();", keep)
        self.assertIn("ItoKeptSpot = PlayerOwner.ActorLocation;", keep)
        self.assertIn("ForcedTimeControlComponent = LockedOn;", keep)
        self.assertNotIn("ForcedPlayerAction", keep)
        for word in ("ManuallySetPointInTime", "ActivateTimeControl(", "SetActorLocation", "TeleportActor"):
            self.assertNotIn(word, added(TIME))

    def test_the_kept_hold_runs_before_the_solo_hold_and_takes_no_seat(self):
        solo = body(patched(TIME), "private void ItoTickSoloHold(")
        self.assertTrue(solo.lstrip("{\n\t").startswith("ItoTickRest();\n\t\tif (bItoKept)\n\t\t{\n\t\t\tItoTickKept();\n\t\t\treturn;"))
        kept = body(patched(TIME), "private void ItoTickKept(") + body(patched(TIME), "private void ItoTakeKeptLease(")
        self.assertNotIn("EnterSeat", kept)
        self.assertIn("EItoAssistMode::Hold", kept)
        self.assertNotIn("Drive(", kept, "a kept hold has no locomotion-progress or need timeout")

    def test_it_ends_only_on_the_listed_reasons(self):
        text = patched(TIME)
        reasons = body(text, "FString ItoKeptReleaseReason(")
        for check in ("!ItoSolo::IsSessionActive()", "IsActorBeingDestroyed()", "ForcedTimeControlComponent != ItoHeld", "IsTimeControlDisabled()",
                      "Game::IsInLoadingScreen()", "PlayerOwner.IsPlayerDead() || PlayerOwner.bIsControlledByCutscene", "Moved > ItoKeptDrift"):
            self.assertIn(check, reasons)
        kept = body(text, "private void ItoTickKept(")
        self.assertIn('ItoRelease("control handed back to the human Cody");', kept)
        self.assertIn("ItoAssist::TakeReleaseRequest(ItoHeld.Owner)", kept)

    def test_release_drops_only_the_forced_control_and_the_lease(self):
        release = body(patched(TIME), "private void ItoRelease(")
        self.assertIn("if (ForcedTimeControlComponent == Held)", release)
        self.assertIn("if (!bKept && bValid)\n\t\t\t\tHeld.ForcedPlayerAction = ETimeControlPlayerAction::Nothing;", release)
        self.assertIn("SetTimeControlForcedActive(PlayerOwner, nullptr);", release)
        self.assertIn("ItoAssist::ModeOf(Held.Owner) == EItoAssistMode::Hold)\n\t\t\tItoAssist::Release(Held.Owner, Why);", release)


class KeptPlaceTests(unittest.TestCase):
    def test_a_hold_lease_keeps_its_place(self):
        keeps = body(source("ItoAssist.as"), "bool KeepsPlace(")
        self.assertIn("(IsBusy() && State.Mode == EItoAssistMode::Hold)", keeps)

    def test_the_automatic_regroup_after_a_move_is_refused_while_kept(self):
        step = body(source("ItoCompanionCapability.as"), "void StepTransition(")
        refuse = step.index("if (ItoAssist::KeepsPlace())")
        self.assertLess(step.index("Apart < TransitionReach"), refuse)
        self.assertLess(step.index("return;", refuse), step.index("ItoAuthority::Rejects(", refuse))

    def test_the_section_is_not_carried_over_from_the_last_stint(self):
        activated = body(source("ItoCompanionCapability.as"), "void OnActivated(")
        self.assertIn('Section = "";', activated)
        self.assertIn("Passage.Empty();", activated)

    def test_the_overlay_shows_the_held_position(self):
        hud = source("ItoHud.as")
        self.assertIn("if (ItoAssist::HasStation())\n\t\t\treturn ItoAssist::StationReason();", hud)
        self.assertIn('return bRiding ? "Holding Position (Riding Platform)" : "Holding Position";', source("ItoAssist.as"))


class LeverPairTests(unittest.TestCase):
    def test_the_companion_pulls_the_other_lever_through_its_own_trigger(self):
        text = patched(LEVER)
        self.assertIn('OnMHTick.AddUFunction(this, n"ItoOnHolds");', body(text, "private void ItoWatchPull("))
        holds = body(text, "void ItoOnHolds(")
        self.assertIn("Partner.TriggerComponent.StartActivating(Companion);", holds)
        self.assertIn("ItoCoop::CanDoPart(Companion, Partner, ItoFamily)", holds)
        self.assertIn("if (Partner.ActivePlayer != nullptr)\n\t\t\treturn;", holds)
        partner = body(text, "ATeleportableThreeShotInteraction ItoFindPartner(")
        self.assertIn("Lever == this || Lever.GetLevel() != GetLevel()", partner)
        for word in ("TeleportActor", "EnterSeat", "NetCancelThreeShots", "SetTimer"):
            self.assertNotIn(word, added(LEVER))

    def test_both_let_go_and_the_press_stays_mays(self):
        text = patched(LEVER)
        let_go = body(text, "void ItoOnLetGo(")
        self.assertIn("ItoReleaseCompanionPull();", let_go)
        self.assertNotIn("ItoPressDoorButton", text)
        release = body(text, "void ItoReleaseCompanionPull(")
        self.assertIn("!ItoSolo::IsCompanion(Partner.ActivePlayer)", release)
        self.assertIn("EndThreeShotAnimation(Partner.CurrentAnimation);", release)
        self.assertIn("void EndThreeShotAnimation(UThreeShotAnimation AnimationHandle)", original("Vino/Animations/ThreeShotAnimation.as"))

    def test_the_door_opens_once_when_both_let_go_and_the_button_is_pressed(self):
        pair = [(0.5, lambda d, t: d.lever(t, 1, True)), (2.0, lambda d, t: d.lever(t, 2, True)),
                (4.0, lambda d, t: d.lever(t, 2, False)), (4.0, lambda d, t: d.lever(t, 1, False))]
        self.assertFalse(run_door(pair), "letting go closes the door without the press")
        self.assertTrue(run_door(pair + [(4.0, lambda d, t: d.button(t))]))
        self.assertTrue(run_door(pair[:2] + [(4.0, lambda d, t: d.lever(t, 1, False)), (4.0, lambda d, t: d.button(t))]),
                        "May's press still opens it when the companion never reached its lever")


class BlinkDoorPassageTests(unittest.TestCase):
    def test_the_route_goes_through_the_doorways_and_never_across_the_bars(self):
        route = waypoints()
        self.assertEqual(len(route), 7)
        self.assertGreater(route[0][1], BARS_Y[1])
        self.assertLess(route[-1][1], BARS_Y[0])
        self.assertTrue(any(inside(p, DOORWAY_WEST) for p in route))
        self.assertTrue(any(inside(p, DOORWAY_SOUTH) for p in route))
        for a, b in zip(route, route[1:]):
            crosses = min(a[1], b[1]) <= BARS_Y[1] and max(a[1], b[1]) >= BARS_Y[0]
            if crosses:
                self.assertTrue(max(a[0], b[0]) < BARS_X[0], f"{a}->{b} crosses the bars")

    def test_only_the_plates_own_event_opens_the_way(self):
        door = body(source("ItoCastleDoors.as"), "AActor OpenBlinkDoor(")
        self.assertIn('DungeonActor("BlockingVolume_CodyBlinkDoor")', door)
        self.assertIn("GetCollisionEnabled() == ECollisionEnabled::NoCollision", door)

    def test_the_passage_is_validated_and_keeps_the_regroup_fallback(self):
        text = source("ItoCompanionCapability.as")
        self.assertIn("if (ItoConfig::IsOn(ItoConfig::SmartFollow) && FollowPassage(Human, DeltaTime))", body(text, "void TickActive("))
        follow = body(text, "bool FollowPassage(")
        self.assertIn("ItoCastleDoors::BlinkDoorHolds(Human)", follow)
        self.assertIn("WatchProgress(Human, Destination,", follow)
        start = body(text, "bool StartPassage(")
        self.assertIn("PassageClear(", start)
        self.assertIn("EndPassage(Why);", body(text, "void StopWalking("))
        for word in ("TeleportActor", "SetActorLocation"):
            self.assertNotIn(word, follow + start)


class DefaultsTests(unittest.TestCase):
    def test_defaults_stay(self):
        config = source("ItoConfig.as")
        self.assertNotIn('"Automatic Companion"', config.split("UItoConfigState State(")[1])
        self.assertIn("bool AutomationOn(int Stored, bool bDevelopment)", config)
        self.assertIn('Toggle("MOVEMENT", Noclip, "Walk Through Walls (No Clip)", 0)', config)
        self.assertIn('Toggle("PLAYER", InfiniteHealth, "Infinite Health", 0)', config)
        self.assertIn('Values(100, 150, 200, 300), 100, "x", 100)', config)


if __name__ == "__main__":
    unittest.main()
