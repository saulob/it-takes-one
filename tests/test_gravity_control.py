"""Spaced Out gravity (G8C241, logs 036 and 037, report ITO-9M3XEY): one contextual decision for May's gravity boots (manual command, task station, May's own checkpoints),
RT for a human May and D-pad up for the companion May while controlling Cody, Smart Follow, Recall and recovery that keep the surface
the puzzle needs, and the size-based valve station on the inverted spring board. Mirrors replay log 036 against the placed level;
runtime, controller and camera are tested manually.
"""
import math
import unittest

from helpers import ROOT
from test_spaced_out_sidescroller import BOARD, VALVE, body, checkpoints, original, patched, placed, source

CONTROL = source("ItoControl.as")
GRAVITY = source("ItoGravity.as")
COMPANION = source("ItoCompanionCapability.as")
TASK = source("ItoCoopTask.as")
RECALL = source("ItoRecall.as")
LEVEL_Z = -50000.0
REACH = 10000.0
CLIMB_HEIGHT = 250.0
NORMAL, INVERTED = 1, -1

# Log 036 positions (runtime coordinates).
LEFT_BEHIND_HUMAN = (41841.0, 9900.0, -36077.0)
LEFT_BEHIND_MAY = (37546.0, 9800.0, -35100.0)
RECALL_MAY = (42993.0, 9800.0, -35099.0)
RECALL_HUMAN = (43027.0, 9900.0, -37141.0)
RECALL_DESTINATION = (42844.0, 9716.0, -37143.0)
VALVE_HUMAN = (49884.0, 9900.0, -37039.0)
VALVE_COMPANION = (51006.0, 9800.0, -37042.0)
VALVE_STATION = (50790.0, 9825.0, -35550.0)


def runtime(location):
    return (location[0], location[1], location[2] + LEVEL_Z)


def distance(a, b):
    return math.dist(a, b)


def own_checkpoint_up(at, character="May"):
    """ItoGravity::OwnCheckpointUp: the nearest checkpoint only this character may use, within the reach."""
    best, up, found = REACH, 0, None
    for name, who, up_z, location in checkpoints():
        if who != character:
            continue
        gap = distance(runtime(location), at)
        if gap < best:
            best, up, found = gap, (NORMAL if up_z > 0 else INVERTED), name
    return up, found


def required(at, manual=0, task=0):
    """ItoGravity::Required: manual command, then the task station, then May's checkpoints."""
    if manual:
        return manual, "manual"
    if task:
        return task, "task"
    up, name = own_checkpoint_up(at)
    return up, name


def needs_own_surface(at, human_up, manual=0, task=0):
    up, _ = required(at, manual, task)
    return up != 0 and up != human_up


def old_follow_copies(shares, both_plane_locked):
    """The implementation of log 036: any companion left on another surface took the human's world up."""
    return not shares and not both_plane_locked


def new_follow_copies(at, human_up, shares, both_plane_locked, manual=0, task=0):
    return not shares and not needs_own_surface(at, human_up, manual, task) and not both_plane_locked


def toggle(current, surface_walkable, designed):
    """ItoGravity::Toggle: one press flips the axis, if a walkable designed surface waits there."""
    requested = -current
    if not surface_walkable:
        return current, "no surface"
    if not (designed or requested == NORMAL):
        return current, "not a gravity area"
    return requested, ""


class Placement:
    """UItoCoopTaskCapability::Place memory: the same rejection is not tried more than twice; a gravity change starts over."""
    LIMIT = 2

    def __init__(self):
        self.rejected, self.count, self.attempts = "", 0, 0

    def place(self, key, fits):
        if key == self.rejected and self.count >= self.LIMIT:
            return "not retried"
        self.attempts += 1
        if not fits:
            self.count = self.count + 1 if key == self.rejected else 1
            self.rejected = key
            return "rejected"
        self.rejected, self.count = "", 0
        return "placed"

    def reevaluate(self):
        self.rejected, self.count = "", 0


class LevelGravityTests(unittest.TestCase):
    def test_the_spring_board_hangs_from_the_ceiling(self):
        axes = placed()["BP_SpaceSpringBoard"][2][0]
        self.assertAlmostEqual(axes[2][2], -1.0, places=6)

    def test_valve_station_lies_on_the_ceiling_above_the_human(self):
        rise = VALVE_STATION[2] - VALVE_HUMAN[2]
        self.assertGreater(rise, CLIMB_HEIGHT)
        self.assertAlmostEqual(rise, 1489.0, delta=5.0)

    def test_may_is_inverted_through_the_side_scroller_and_normal_at_its_start(self):
        self.assertEqual(required(RECALL_MAY), (INVERTED, "Checkpoint29"))
        self.assertEqual(required(VALVE_STATION)[0], INVERTED)
        start_floor = runtime(placed()["Checkpoint32"][2][2])
        self.assertEqual(required(start_floor), (NORMAL, "Checkpoint32"))

    def test_respawn_effects_set_may_gravity_on_their_own(self):
        effects = {name: values.get("RespawnEffect", "") for name, (cls, values, _) in placed().items() if cls == "Checkpoint"}
        self.assertIn("RespawnEffect_ForceGravityBootsUpsideDown", effects["Checkpoint_1"])
        self.assertIn("RespawnEffect_ResetMayGravityBoots", effects["Checkpoint32"])

    def test_every_gap_between_may_checkpoints_is_within_reach(self):
        xs = sorted(location[0] for _, who, _, location in checkpoints() if who == "May" and location[0] > 24000.0)
        self.assertLess(max(b - a for a, b in zip(xs, xs[1:])) / 2.0, REACH)
        self.assertIn("const float CheckpointReach = 10000.f;", GRAVITY)


class Log036ReplayTests(unittest.TestCase):
    def test_00352_smart_follow_no_longer_copies_the_human_gravity(self):
        self.assertTrue(old_follow_copies(shares=False, both_plane_locked=False))
        self.assertTrue(needs_own_surface(LEFT_BEHIND_MAY, NORMAL))
        self.assertFalse(new_follow_copies(LEFT_BEHIND_MAY, NORMAL, shares=False, both_plane_locked=False))

    def test_00352_branch_regroups_on_its_own_side_before_any_copy(self):
        tick = body(COMPANION, "void TickActive(")
        branch = tick[tick.index("if (!SharesGravity(Human))"):]
        self.assertLess(branch.index("ItoGravity::NeedsOwnSurface(Player, Human, Need)"), branch.index("RegroupOnOwnSide(Human, DeltaTime);"))
        self.assertLess(branch.index("RegroupOnOwnSide(Human, DeltaTime);"), branch.index("TakeHumanGravityWhenLeft(Human, DeltaTime);"))
        copy = body(COMPANION, "void TakeHumanGravityWhenLeft(")
        self.assertNotIn("SetCapabilityAttributeVector", copy)
        self.assertIn('ItoGravity::Apply(Player, Human.MovementWorldUp, "Smart Follow"', copy)

    def test_00785_recall_keeps_may_on_her_inverted_surface(self):
        self.assertTrue(needs_own_surface(RECALL_MAY, NORMAL))
        self.assertLess(RECALL_DESTINATION[2] - RECALL_HUMAN[2], 200.0, "the old destination was the human's floor")
        best = min(((distance(runtime(loc), RECALL_HUMAN), name) for name, who, up, loc in checkpoints() if who == "May" and up < 0))
        self.assertEqual(best[1], "Checkpoint29")
        self.assertLess(best[0], REACH)

    def test_00785_recall_and_validation_use_the_requirement(self):
        destination = body(COMPANION, "FString RecallDestination(")
        self.assertLess(destination.index("ItoGravity::NeedsOwnSurface(Player, Human, Need)"), destination.index("FindMeetingPoint(Human, OutTarget, OutWhy)"))
        self.assertIn("NearestOwnCheckpoint(Human, ItoGravity::Required(Player), OutTarget, OwnWhy)", destination)
        self.assertIn("MoveToOwnSurface(Target, Up,", body(COMPANION, "void StepRecall("))
        self.assertIn("return ItoGravity::HasBoots(Player) || SharesGravity(Human) ? Human.MovementWorldUp : Player.MovementWorldUp;", body(COMPANION, "FVector MeetingUp("))
        self.assertIn("const FVector Up = MeetingUp(Human);", body(COMPANION, "bool FindMeetingPoint("))

    def test_01054_valve_task_posts_the_board_orientation(self):
        valve = patched(VALVE)
        self.assertIn("Board, 90.f, true, 10, false, TargetSpringBoard.ActorUpVector);", body(valve, "void ItoAssignTask("))
        self.assertIn("FVector StationUp = FVector::ZeroVector)", TASK)
        self.assertEqual(required(VALVE_COMPANION, task=INVERTED)[0], INVERTED)

    def test_01058_capsule_is_validated_on_the_board_side(self):
        spot = body(TASK, "bool StationSpot(")
        self.assertIn("bool StationSpot(FVector Station, FVector Up, FVector& OutSpot, FString& OutWhy) const", TASK)
        self.assertNotIn("Player.MovementWorldUp", spot)
        self.assertIn("StationSpot(State.Active.Station, Up, Spot, Reason)", body(TASK, "void Place("))
        board_up = placed()["BP_SpaceSpringBoard"][2][0][2][2]
        start_new = VALVE_STATION[2] + board_up * 300.0
        start_old = VALVE_STATION[2] + 300.0
        self.assertTrue(VALVE_HUMAN[2] < start_new < VALVE_STATION[2], "the trace starts in the open air under the board")
        self.assertGreater(start_old, VALVE_STATION[2], "the old trace started inside the ceiling")

    def test_01058_gravity_is_aligned_before_the_approach(self):
        step = body(TASK, "void Step(")
        self.assertLess(step.index("if (!AlignGravity(State))"), step.index("Approach(State);"))
        align = body(TASK, "bool AlignGravity(")
        for statement in ("ItoGravity::SurfaceToward(Player, Up, Surface)", 'ItoGravity::Apply(Player, Up, "CoopTask " + State.Active.Family',
                          "ItoGravity::RequireForTask(Player, Up, Station);", "Now - GravityAsked < GravityFall"):
            self.assertIn(statement, align)
        self.assertIn("ItoGravity::Apply(Player, Up, \"CoopTask \" + State.Active.Family, \"placed on the \"", body(TASK, "void Place("))

    def test_01125_the_same_rejected_placement_is_not_repeated(self):
        placement = Placement()
        key = "BP_SizeBasedValve_2|Normal"
        self.assertEqual([placement.place(key, False) for _ in range(4)], ["rejected", "rejected", "not retried", "not retried"])
        self.assertEqual(placement.attempts, 2)
        placement.reevaluate()
        self.assertEqual(placement.place("BP_SizeBasedValve_2|Inverted", True), "placed")
        place = body(TASK, "void Place(")
        self.assertIn("Key == Rejected && Rejections >= RejectionsBeforeGivingUp", place)
        self.assertIn("const int RejectionsBeforeGivingUp = 2;", TASK)
        self.assertIn('Rejected = "";', body(TASK, "void Reevaluate("))


class ManualControlTests(unittest.TestCase):
    def test_rt_toggles_only_a_human_may_wearing_boots(self):
        tick = body(CONTROL, "void TickControlled(")
        self.assertIn('if (Player.IsMay() && ItoControl::Has(State.Down, ItoControl::ButtonGravity) && !ItoControl::Has(Previous, ItoControl::ButtonGravity)\n\t\t\t&& ItoControl::GravityTakesRT(Player))', tick)
        self.assertIn('return ItoGravity::HasBoots(May) && May.GetAttachParentActor() == nullptr && !May.bIsControlledByCutscene;', body(CONTROL, 'bool GravityTakesRT('),
                      'an attached May (the pinball launcher) keeps RT for the original mechanism')
        self.assertIn('ItoGravity::Toggle(Player, "RT while controlling May");', tick)
        actions = body(CONTROL, "void ReportActions(")
        self.assertIn("if (Button == ItoControl::ButtonGravity && !ItoGravity::HasBoots(Player))", actions)
        self.assertIn("return State != nullptr && Player != nullptr && Player.IsMay() && Now() - State.MayBootsSeen < BootsLapse;", GRAVITY)
        self.assertIn("ItoGravity::NoteBoots(Player, UGravityBootsComponent::Get(Player) != nullptr);", source("ItoGravityBoots.as"))
        self.assertIn("ItoGravityBoots::Track(Player);\n\t\tReportActions();", body(CONTROL, "void TickActive("))

    def test_boots_seen_lapse_when_no_longer_reported(self):
        self.assertIn("State.MayBootsSeen = bWorn ? Now() : -100.f;", body(GRAVITY, "void NoteBoots("))
        self.assertIn("const float BootsLapse = 1.f;", GRAVITY)

    def test_rt_keeps_cody_size_change(self):
        self.assertIn("else if (Button == ButtonGravity)\n\t\t\tOutAction = ActionNames::PrimaryLevelAbility;", body(CONTROL, "bool NativeAction("))
        grow = original("Cake/LevelSpecific/PlayRoom/SpaceStation/ChangeSize/CharacterMediumSizeCapability.as")
        self.assertIn("WasActionStarted(ActionNames::PrimaryLevelAbility)", grow)
        self.assertNotIn("SetCapabilityActionState(ActionNames::PrimaryLevelAbility", CONTROL + GRAVITY)

    def test_dpad_up_toggles_the_companion_may_without_a_switch(self):
        tick = body(CONTROL, "void TickControlled(")
        self.assertIn("if (Player.IsCody() && ItoControl::GravityTakesDPadUp(Player.OtherPlayer))", tick)
        self.assertIn('ItoGravity::Toggle(Player.OtherPlayer, "D-pad up while controlling Cody");', tick)
        claim = body(CONTROL, "bool GravityTakesDPadUp(")
        self.assertIn("ItoGravity::HasBoots(Companion) && ItoSolo::IsCompanion(Companion) && !ItoAssist::HasRemoteTarget()", claim)
        self.assertNotIn("RequestSwitch", tick[tick.index("GravityTakesDPadUp"):tick.index("PublishRemote(Remote)")])

    def test_no_binding_conflict(self):
        tick = body(CONTROL, "void TickControlled(")
        self.assertIn("Remote = Remote & ~ItoControl::Bit(ItoControl::ButtonUp);", tick)
        self.assertLess(tick.index("Remote = Remote & ~ItoControl::Bit(ItoControl::ButtonUp);"), tick.index("PublishRemote(Remote);"))
        self.assertIn("View and D-pad up/left/right have none", CONTROL)
        ini = (ROOT / "mod" / "input" / "WindowsInput.ini").read_text(encoding="utf-8")
        self.assertNotIn("RightTrigger", ini, "RT stays the game's own action; no extra mapping")
        self.assertIn("const int ButtonGravity = 6;\n\tconst int ButtonCount = 7;", CONTROL)

    def test_each_press_flips_once_and_back(self):
        state, _ = toggle(NORMAL, True, True)
        self.assertEqual(state, INVERTED)
        state, _ = toggle(state, True, False)
        self.assertEqual(state, NORMAL, "returning to normal gravity needs no designed evidence")
        flip = body(GRAVITY, "bool Toggle(")
        self.assertIn("const FVector Requested = Previous * -1.f;", flip)
        self.assertIn("const FVector Previous = Axis(May.MovementWorldUp);", flip)

    def test_surface_is_validated_before_a_manual_inversion(self):
        self.assertEqual(toggle(NORMAL, False, True), (NORMAL, "no surface"))
        self.assertEqual(toggle(NORMAL, True, False), (NORMAL, "not a gravity area"))
        surface = body(GRAVITY, "FString SurfaceToward(")
        self.assertIn("Player.ActorLocation - NewUp * SurfaceReach", surface)
        self.assertIn("OutHit.ImpactNormal.DotProduct(NewUp) < WalkableNormal", surface)
        designed = body(GRAVITY, "bool IsDesignedSurface(")
        self.assertIn("Hit.Component.HasTag(ComponentTags::GravBootsWalkable)", designed)
        self.assertIn("Own.DotProduct(NewUp) > 0.98f", designed)

    def test_disabled_outside_compatible_areas(self):
        refusal = body(GRAVITY, "FString Incompatibility(")
        for reason in ('"May has no gravity boots here"', '"May is dead or respawning"', '"a cutscene controls May"', '"May is attached to "'):
            self.assertIn(reason, refusal)
        self.assertIn("if (Button == ItoControl::ButtonGravity && !ItoGravity::HasBoots(Player))\n\t\t\t\tcontinue;", CONTROL)
        for name in ("ItoConfig.as", "ItoMenu.as"):
            self.assertNotIn("Gravity", source(name), "no F10 option")

    def test_the_original_boots_carry_the_change(self):
        self.assertIn('Player.SetCapabilityAttributeVector(n"ForcedWorldUp", Target);', body(GRAVITY, "bool Apply("))
        boots = original("Cake/LevelSpecific/PlayRoom/SpaceStation/GravityBoots/GravityBootsCapability.as")
        self.assertIn('ConsumeAttribute(n"ForcedWorldUp", ForcedWorldUp)', boots)
        self.assertNotIn("SetActorRotation", GRAVITY)


class PriorityTests(unittest.TestCase):
    def test_manual_command_comes_first(self):
        self.assertEqual(required(RECALL_MAY, manual=NORMAL, task=INVERTED), (NORMAL, "manual"))
        decide = body(GRAVITY, "FVector Required(AHazePlayerCharacter Player, FString& OutSource)")
        self.assertLess(decide.index("State.ManualUp"), decide.index("State.TaskPosted"))
        self.assertLess(decide.index("State.TaskPosted"), decide.index("OwnCheckpointUp(Player, OutSource)"))

    def test_smart_follow_keeps_a_manual_inversion(self):
        self.assertFalse(new_follow_copies(LEFT_BEHIND_MAY, NORMAL, shares=False, both_plane_locked=False, manual=INVERTED))

    def test_a_task_waits_for_a_conflicting_manual_command(self):
        align = body(TASK, "bool AlignGravity(")
        self.assertIn("if (ItoGravity::IsManual() && Required.DotProduct(Up) < 0.98f)", align)

    def test_the_task_is_re_evaluated_after_a_manual_inversion(self):
        self.assertIn("State.Epoch += 1;", body(GRAVITY, "bool Toggle("))
        step = body(TASK, "void Step(")
        self.assertIn("if (SeenEpoch != ItoGravity::Epoch())\n\t\t\tReevaluate(State);", step)
        reevaluate = body(TASK, "void Reevaluate(")
        for statement in ("bPlaced = false;", "GravityAsked = -1.f;", "State.bArrived = false;"):
            self.assertIn(statement, reevaluate)

    def test_automatic_companion_off_is_not_required(self):
        self.assertNotIn("AutoCompanion", body(GRAVITY, "bool Toggle("))
        self.assertNotIn("AutoCompanion", body(CONTROL, "bool GravityTakesDPadUp("))


class RecoveryTests(unittest.TestCase):
    def test_recovery_after_a_fall_lands_on_its_own_surface(self):
        recover = body(COMPANION, "void Recover(")
        self.assertIn("ItoGravity::NeedsOwnSurface(Player, Human, Need) && NearestOwnCheckpoint(Human, ItoGravity::Required(Player), Target, OwnReason)", recover)
        self.assertLess(recover.index("NearestOwnCheckpoint"), recover.index("FindMeetingPoint(Human, Target, MeetingReason)"))
        self.assertIn('ItoGravity::Apply(Player, Up, "Recall"', body(COMPANION, "void MoveToOwnSurface("))

    def test_respawn_and_portal_end_a_manual_command(self):
        watch = body(GRAVITY, "void WatchMay(")
        self.assertIn('EndManual(State, "May died; her respawn sets the gravity of its checkpoint");', watch)
        self.assertIn('EndManual(State, "the game changed May\'s gravity to " + Name(Up));', watch)
        self.assertIn('EndManual(State, "May left the gravity boots area");', watch)
        portal = original("Cake/LevelSpecific/PlayRoom/SpaceStation/SpacePortal/SpacePortalTunnelCapability.as")
        self.assertIn('SetCapabilityActionState(n"ResetGravityBoots", EHazeActionState::Active)', portal)

    def test_a_character_switch_keeps_the_gravity_state(self):
        self.assertIn("ItoGravity::WatchMay(Player, DeltaTime);", body(CONTROL, "void TickActive("))
        self.assertNotIn("IsCompanion", body(GRAVITY, "FVector Required(AHazePlayerCharacter Player, FString& OutSource)"))
        self.assertIn("class UItoGravityState : UObjectTickable", GRAVITY)

    def test_own_checkpoints_follow_the_required_gravity(self):
        own = body(COMPANION, "bool IsOwnCheckpoint(")
        self.assertIn("Checkpoint.ActorUpVector.DotProduct(Up) < 0.9f", own)
        nearest = body(COMPANION, "bool NearestOwnCheckpoint(")
        self.assertIn("HasFloorBelow(Location, Why, nullptr, Up)", nearest)


class TelemetryTests(unittest.TestCase):
    def test_debug_hud_lines(self):
        lines = body(GRAVITY, "void Lines(")
        for label in ('"May Gravity: "', '"Gravity Control: "', '"Required Gravity: "', '"Gravity Source: "'):
            self.assertIn(label, lines)
        self.assertIn('(State.ManualUp.IsNearlyZero() ? "Automatic" : "Manual")', lines)
        self.assertIn("ItoGravity::Lines(Gravity);", source("ItoReport.as"))

    def test_presses_requests_and_results_are_logged_without_spam(self):
        flip = body(GRAVITY, "bool Toggle(")
        self.assertIn('Source + ": May gravity stays " + Name(Previous) + " (requested " + Name(Requested) + "): " + Refusal', flip)
        self.assertIn('"May gravity " + Name(Player.MovementWorldUp) + " -> requested " + Name(Target) + " by " + System', body(GRAVITY, "bool Apply("))
        watch = body(GRAVITY, "void WatchMay(")
        self.assertIn('(bDone ? "applied: " : "not applied: ")', watch)
        self.assertIn("Current != State.LastName", watch, "the game's own changes are logged once per orientation change")

    def test_launch_and_arrival_are_confirmed(self):
        valve = patched(VALVE)
        self.assertIn('"launch: the spring board threw May from "', body(valve, "void ItoWatchLaunch("))
        landing = body(valve, "void ItoWatchLanding(")
        self.assertIn('"arrival: May landed at "', landing)
        self.assertIn('"arrival not seen: May "', landing)
        board = original(BOARD)
        self.assertIn("bMayLaunchedThisReset", board)

    def test_human_may_keeps_the_automatic_valve(self):
        valve = patched(VALVE)
        self.assertIn("!ItoWindsForMay(DeltaTime)", valve)
        self.assertIn('"turns the valve (the Large Cody\'s part)"', body(valve, "void ItoAssignTask("))


# Log 037 and report ITO-9M3XEY (runtime coordinates).
COMPANION_CODY = (31240.0, 9900.0, -36539.0)
HUMAN_MAY = (32998.0, 9800.0, -36662.0)
FALLING_MAY_VELOCITY_Z = 10000.0
VOID_SPEED, VOID_TIME = 1500.0, 3.0


def gist(reason):
    """ItoRecall::Gist: the reason without its changing counts."""
    return "".join(c for c in reason if not c.isdigit())


def in_void(up_z, velocity_z, surface_below):
    return velocity_z * up_z < -VOID_SPEED and not surface_below


def valve_resets(timeline, grace):
    """ItoWindsForMay: how often the tension is computed again while May hops on the board (on, off seconds)."""
    resets, computed = 0, False
    for on, off in timeline:
        if not computed:
            computed, resets = True, resets + 1
        if off >= grace:
            computed = False
    return resets


class Log037ReplayTests(unittest.TestCase):
    def test_companion_cody_keeps_his_own_side(self):
        self.assertEqual(own_checkpoint_up(COMPANION_CODY, "Cody")[0], NORMAL)
        self.assertEqual(own_checkpoint_up(HUMAN_MAY, "May")[0], INVERTED)
        decide = body(GRAVITY, "FVector Required(AHazePlayerCharacter Player, FString& OutSource)")
        self.assertIn("if (HasBoots(Player) && !State.ManualUp.IsNearlyZero())", decide)
        self.assertIn("return OwnCheckpointUp(Player, OutSource);", decide)
        self.assertIn("State.CodyCheckpoints.Add(Checkpoint);", GRAVITY)

    def test_the_companion_walks_its_own_side_along_the_course(self):
        regroup = body(COMPANION, "void RegroupOnOwnSide(")
        self.assertIn("const float Gap = Axis.DotProduct(Human.ActorLocation - Player.ActorLocation);", regroup)
        self.assertNotIn("ActorLocation.Distance(", regroup, "progress is measured along the course, not as a 3D distance")
        self.assertLess(regroup.index("WalkOwnSide(Ahead, FMath::Abs(Gap));"), regroup.index("OwnSideCheckpoint("))
        walk = body(COMPANION, "void WalkOwnSide(")
        self.assertIn("IsEdgeAhead(Ahead * EdgeProbe) || IsBlockedAhead(Ahead * ObstacleProbe)", walk)

    def test_00366_no_regroup_back_to_an_earlier_checkpoint(self):
        regroup = body(COMPANION, "void RegroupOnOwnSide(")
        self.assertIn("if (Ahead.DotProduct(Course) < 0.f && FMath::Abs(Gap) < BackRegroup)", regroup)
        self.assertLess(regroup.index("Ahead.DotProduct(Course) < 0.f"), regroup.index("OwnSideCheckpoint("))
        self.assertIn("const float BackRegroup = 8000.f;", COMPANION)

    def test_recall_finds_a_spot_on_the_companion_path(self):
        self.assertTrue(needs_own_surface_for("Cody", COMPANION_CODY, INVERTED))
        destination = body(COMPANION, "FString RecallDestination(")
        self.assertLess(destination.index("ItoGravity::NeedsOwnSurface(Player, Human, Need)"), destination.index("FindMeetingPoint(Human, OutTarget, OutWhy)"))

    def test_rejections_are_logged_once(self):
        self.assertEqual(gist("no safe meeting point near the human (27 spot(s) rejected)"), gist("no safe meeting point near the human (41 spot(s) rejected)"))
        self.assertNotIn(".IsNumeric()", RECALL)

    def test_a_recall_follows_the_switch_and_always_releases_the_task(self):
        retarget = body(RECALL, "void Retarget(")
        self.assertIn("if (State.Companion == Companion)\n\t\t\treturn;", retarget)
        self.assertIn("State.Companion = Companion;", retarget)
        self.assertIn("State.Companion = ItoSolo::GetCompanion();", body(RECALL, "void Request("))
        step = body(COMPANION, "void StepRecall(")
        self.assertLess(step.index("ItoRecall::Retarget(Recall, Player)"), step.index("ItoRecall::Released("))
        self.assertNotIn("Obsolete", RECALL + step, "a short press never yields to a running task")
        released = body(RECALL, "bool Released(")
        self.assertIn("ItoAssist::RequestRelease();", released)
        self.assertIn("ItoAssist::ForceClear(", released)

    def test_recall_never_adds_assist_penalties(self):
        self.assertNotIn("TaskBackoff", RECALL)
        released = body(RECALL, "bool Released(")
        self.assertIn('ItoAssist::ForceClear("release requested: the task did not end by itself");', released)
        self.assertNotIn("TaskBackoff", body(COMPANION, "void StepRecall("))
        self.assertIn("const float PendingTimeout = 60.f;", RECALL)

    def test_short_recall_and_long_release_differ(self):
        command = body(CONTROL, "void HandleCommand(")
        self.assertIn("ItoRecall::Request(ItoControl::DeviceName(Player), false);", command)
        step = body(COMPANION, "void StepRecall(")
        self.assertIn('ItoRecall::Finish(Recall, "the companion is free; follow resumes without a teleport");', step)
        self.assertLess(step.index("ItoRecall::Released(Recall, Player, Held)"), step.index("if (!Recall.bMeet)"))


class VoidFallTests(unittest.TestCase):
    def test_9m3xey_human_may_falling_upward_is_out_of_bounds(self):
        self.assertTrue(in_void(-1.0, FALLING_MAY_VELOCITY_Z, surface_below=False))
        self.assertFalse(in_void(-1.0, FALLING_MAY_VELOCITY_Z, surface_below=True))
        self.assertFalse(in_void(1.0, FALLING_MAY_VELOCITY_Z, surface_below=False), "rising against her own gravity is no fall")
        void = body(GRAVITY, "bool IsInVoid(")
        self.assertIn("Movement.Velocity.DotProduct(Player.MovementWorldUp) > -VoidSpeed", void)
        self.assertIn("Player.ActorLocation - Player.MovementWorldUp * VoidDepth", void)

    def test_the_human_takes_the_original_death_and_respawn(self):
        watch = body(GRAVITY, "void WatchVoid(")
        self.assertIn("if (Time > VoidTime && CanPlayerBeKilled(Player))", watch)
        self.assertIn("KillPlayer(Player);", watch)
        self.assertIn("ItoGravity::WatchVoid(Player, DeltaTime);", body(CONTROL, "void TickActive("))
        kill = original("Vino/PlayerHealth/PlayerHealthStatics.as")
        self.assertIn("HealthComp.LeaveDeathCrumb(DeathEffect);", kill)

    def test_the_companion_recovers_at_its_reached_checkpoint_without_the_human(self):
        recover = body(COMPANION, "void Recover(")
        self.assertLess(recover.index("ReachedCheckpoint(Human, Target, ReachedUp)"), recover.index("FindMeetingPoint(Human, Target, MeetingReason)"))
        reached = body(COMPANION, "bool ReachedCheckpoint(")
        self.assertIn("!InHumanArea(Checkpoint, Spot) || !HasFloorBelow(Spot, Why, nullptr, Checkpoint.ActorUpVector)", reached)
        self.assertIn("if (Apart > ItoGravity::CheckpointReach)", body(COMPANION, "bool InHumanArea("))
        note = body(GRAVITY, "void NoteReached(")
        self.assertIn("Checkpoint.ActorUpVector.DotProduct(Player.MovementWorldUp) < 0.9f", note)
        self.assertIn("ItoGravity::NoteReached(Player);", body(CONTROL, "void TickActive("))
        self.assertIn('ItoGravity::Apply(Player, Up, "Recall"', body(COMPANION, "void MoveToOwnSurface("))


class HumanMayValveTests(unittest.TestCase):
    def test_hops_on_the_board_no_longer_reset_the_tension(self):
        hops = [(0.8, 0.5)] * 6
        self.assertEqual(valve_resets(hops, grace=0.0), 6, "log 037 #01249-#01295: one tension per landing")
        self.assertEqual(valve_resets(hops, grace=1.5), 1)
        winds = body(patched(VALVE), "bool ItoWindsForMay(")
        self.assertIn("if (ItoTension >= 0.f && Now - ItoOffBoardSince < ItoBoardGrace && !May.IsPlayerDead())\n\t\t\t\treturn true;", winds)

    def test_the_full_sequence_is_confirmed_by_the_mechanism(self):
        valve = patched(VALVE)
        self.assertIn('"valve released at " + int(ItoTension * 100.f)', body(valve, "bool ItoWindsForMay("))
        assign = body(valve, "void ItoAssignTask(")
        self.assertIn('ItoCoopTask::Confirm(this, "the spring board launched May");', assign)
        self.assertLess(assign.index("TargetSpringBoard.bMayLaunchedThisReset"), assign.index("ItoCoopTask::Post("))
        self.assertIn("if (Now - ItoLaunchedAt < 10.f)\n\t\t\treturn;", assign)
        self.assertNotIn("Confirm", body(valve, "float ItoLaunchTension("))


def needs_own_surface_for(character, at, human_up):
    up, _ = own_checkpoint_up(at, character)
    return up != 0 and up != human_up


if __name__ == "__main__":
    unittest.main()
