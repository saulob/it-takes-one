"""Cuckoo Clock (Clockwork) solo adapters: the companion Cody's time hold for a human May, the final explosion scrub, the
May-only actions a human Cody needs, both-player counters, the bull boss and the companion hazards. Python mirrors
reproduce the original rules with the solo change; patch pins check gates, the original paths and extension-only diffs.
Engine behavior is tested manually.
"""
import unittest

from helpers import REAL_GAME, ROOT, patcher

PATCHES = ROOT / "mod" / "patches"
CW = "Cake/LevelSpecific/Clockwork/"
ACTOR_TIME = CW + "TimeControlMechanic/TimeControlActorComponent.as"
CODY_TIME = CW + "TimeControlMechanic/TimeControlComponent.as"
DISABLE = CW + "TimeControlMechanic/TimeControlActorDisableVolume.as"
SECOND = CW + "Actors/LastBoss/Events/ExplosionEvent/ClockworkLastBossSecondExplosionActor.as"
WALK = CW + "Actors/LastBoss/Events/ExplosionEvent/ClockworkLastBossMayExplosionCapability.as"
LEVER = CW + "LeaveCloneMechanic/TeleportableThreeShotInteraction.as"
BOX = CW + "Actors/Clocktower/PushableClockBox.as"
BUCKET = CW + "Actors/Clocktower/LeakingWaterbucket.as"
CRANE = CW + "Actors/Clocktower/WellCrane.as"
LAUNCHER = CW + "Actors/Clocktower/ClockworkLauncherBase.as"
LOCK = CW + "ClockTown/ClockTownDrawBridgeLock.as"
BRIDGE = CW + "ClockTown/ClockTownDrawBridge.as"
OVERLAP = CW + "Actors/LastBoss/ClockworkLastBossOverlapActor.as"
GRIND = CW + "Actors/LastBoss/Events/SprintingEvent/ClockworkLastBossJumpToGrindInteraction.as"
BULL = CW + "BullMiniBoss/ClockworkBullBoss.as"
CHARGE = CW + "BullMiniBoss/CapabilityBull/ClockworkBullBossChargeCapability.as"
PILLAR = CW + "BullMiniBoss/ClockworkBullBossCenterPillar.as"
EATER = CW + "Actors/Forest/PocketWatchEater.as"
EVIL_BIRD = CW + "Actors/LowerClocktower/ClockworkEvilBird.as"
RETRACT = CW + "Actors/LowerClocktower/ClockworkRetractingLever.as"
ALL = (ACTOR_TIME, CODY_TIME, DISABLE, SECOND, WALK, LEVER, BOX, BUCKET, CRANE, LAUNCHER, LOCK, BRIDGE, OVERLAP, GRIND, BULL,
       CHARGE, PILLAR, EATER, EVIL_BIRD, RETRACT)
GATES = ("ItoSolo::IsHuman", "ItoSolo::IsCompanion", "ItoSolo::ShouldAdapt", "ItoSolo::IsSessionActive",
         "ItoCoop::CompanionFor", "ItoCoop::CompanionPartFor", "ItoCoop::HumanCountsForBoth", "ItoCoop::HumanOf", "ItoCoop::Simplifies")


def diff_of(rel):
    return (PATCHES / (rel + ".diff")).read_text(encoding="utf-8")


def added(rel):
    return "\n".join(line for hunk in patcher.parse(diff_of(rel)) for line in hunk.added)


def hunk_text(rel):
    return "\n".join(line[1:] for line in diff_of(rel).splitlines() if line[:1] in (" ", "+") and not line.startswith("+++"))


def body(text, signature):
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


# --- Time hold mirrors -------------------------------------------------------------------------------------------------

def drift_speed(progression=False, reverse=False, only_when_controlled=False, increase=0.0):
    """Mirror of UTimeControlActorComponent.ItoDriftSpeed (TickPointInTime negates the value for reverse)."""
    if only_when_controlled:
        return 0.0
    return increase if progression else -increase if reverse else 0.0


def useful_target(useful_point=-1.0, progression=False, reverse=False, only_when_controlled=False, increase=0.0, start=0.0,
                  spring=False, fire=False):
    """Mirror of UTimeControlActorComponent.ItoUsefulTarget."""
    if useful_point >= 0.0:
        return min(max(useful_point, 0.0), 1.0)
    drift = drift_speed(progression, reverse, only_when_controlled, increase)
    if drift != 0.0:
        away = 0.0 if drift > 0.0 else 1.0
        return 1.0 - away if spring and fire else away
    return 1.0 if start < 0.5 else 0.0


def need_of(standing, distance, requested=False, near_radius=1000.0):
    """Mirror of UTimeControlActorComponent.ItoNeedOf."""
    if standing:
        return 3.0
    if requested:
        return 2.0 if distance <= 10000.0 else 0.0
    if near_radius <= 0.0 or distance > near_radius:
        return 0.0
    return 1.0 + 0.5 * (1.0 - distance / near_radius)


def reached(point, target, tolerance=0.02):
    """Mirror of UTimeControlComponent.ItoReachedUseful."""
    if target <= 0.0:
        return point <= 0.0
    if target >= 1.0:
        return point >= 1.0
    return abs(point - target) <= tolerance


def drive(point, target):
    """Mirror of ItoDriveHeld: the forced action, or Nothing (the zero stick then holds time)."""
    if reached(point, target):
        return "Nothing"
    return "ProgressTime" if point < target else "ReverseTime"


def tick_point(point, action, controlled, speed=1.0, drift=0.0, only_when_controlled=False, suspended=False, dt=0.1):
    """Mirror of TickPointInTime: forced or stick action, else the constant drift when the original rule allows it."""
    if action == "ProgressTime":
        velocity = speed
    elif action == "ReverseTime":
        velocity = -speed
    elif controlled == only_when_controlled and not suspended:
        velocity = drift
    else:
        velocity = 0.0
    return min(max(point + velocity * dt, 0.0), 1.0)


class Arbiter:
    """Mirror of ItoOffer + ItoHeldReleaseReason: one held object, switched only for a clearly greater need."""

    def __init__(self):
        self.held, self.held_need, self.held_seen = None, 0.0, -100.0
        self.candidate, self.candidate_need, self.candidate_at = None, 0.0, -100.0

    def offer(self, comp, need, now):
        if comp == self.held:
            self.held_seen, self.held_need = now, need
            return
        if comp == self.candidate or self.candidate is None or now - self.candidate_at > 0.6 or need > self.candidate_need:
            self.candidate, self.candidate_need, self.candidate_at = comp, need, now

    def tick(self, now):
        if self.held is not None:
            if now - self.held_seen > 1.5:
                self.held = None
                return "released: left"
            if self.candidate is not None and now - self.candidate_at <= 0.6 and self.candidate_need >= self.held_need + 1.0:
                self.held = None
                return "released: switch"
            return "holding"
        if self.candidate is not None and now - self.candidate_at <= 0.6:
            self.held, self.held_need, self.held_seen = self.candidate, self.candidate_need, now
            self.candidate = None
            return "acquired"
        self.candidate = None
        return "idle"


class TimeHoldRuleTests(unittest.TestCase):
    def test_useful_point_opposes_the_drift_then_the_start(self):
        self.assertEqual(useful_target(progression=True, increase=0.5, start=1.0), 0.0)
        self.assertEqual(useful_target(reverse=True, increase=0.5, start=0.0), 1.0)
        self.assertEqual(useful_target(start=0.0), 1.0)
        self.assertEqual(useful_target(start=1.0), 0.0)
        self.assertEqual(useful_target(progression=True, increase=0.5, only_when_controlled=True, start=0.0), 1.0)
        self.assertEqual(useful_target(useful_point=0.42, progression=True, increase=0.5), 0.42)

    def test_reverse_objects_with_a_negative_value_drift_forward(self):
        self.assertEqual(drift_speed(reverse=True, increase=-0.11), 0.11)
        self.assertEqual(useful_target(reverse=True, increase=-0.11, start=1.0), 0.0, "cage spinning platform")
        self.assertEqual(useful_target(reverse=True, increase=0.5, start=0.0), 1.0)

    def test_a_held_spring_alternates_ends_so_the_rider_is_launched(self):
        point, fire, crossed = 0.5, False, 0
        for _ in range(600):
            target = useful_target(progression=True, increase=10.0, spring=True, fire=fire)
            if reached(point, target):
                fire = not fire
                continue
            before = point
            point = tick_point(point, drive(point, target), controlled=True, speed=0.1)
            crossed += before < 0.9 <= point
        self.assertGreaterEqual(crossed, 2, "the piston passes its 0.9 launch edge on each cycle")

    def test_spring_rule_matches_the_patch(self):
        actor = hunk_text(ACTOR_TIME)
        spring = body(actor, "bool ItoIsSpring(")
        for token in ("ItoUsefulPoint < 0.f", "ItoNearRadius == ItoDefaultNearRadius", "!bItoRequested", "bForceFullyAdvance",
                      "bForceFullyReverse", "ItoDriftSpeed() != 0.f"):
            self.assertIn(token, spring)
        self.assertIn("return -ConstantIncreaseValue;", body(actor, "float ItoDriftSpeed("))
        cody = hunk_text(CODY_TIME)
        self.assertIn("if (ItoReachedUseful(ItoHeld) && ItoHeldNeed >= ItoStandingNeed && ItoHeld.ItoIsSpring())\n"
                      "\t\t\tItoHeld.bItoSpringFire = !ItoHeld.bItoSpringFire;", cody)
        self.assertIn("Candidate.bItoSpringFire = false;", cody)
        self.assertIn("if (System::IsValid(Held))\n\t\t\tHeld.bItoSpringFire = false;", cody)

    def test_need_prefers_standing_then_requests_then_nearness(self):
        self.assertEqual(need_of(True, 5000.0), 3.0)
        self.assertEqual(need_of(False, 8000.0, requested=True), 2.0)
        self.assertEqual(need_of(False, 12000.0, requested=True), 0.0)
        self.assertGreater(need_of(False, 100.0), need_of(False, 900.0))
        self.assertEqual(need_of(False, 1100.0), 0.0)
        self.assertEqual(need_of(False, 10.0, near_radius=0.0), 0.0)

    def test_held_drifting_platform_reaches_its_useful_end_and_stays(self):
        point, target = 1.0, useful_target(progression=True, increase=0.5, start=1.0)
        for _ in range(30):
            point = tick_point(point, drive(point, target), controlled=True, drift=0.5)
        self.assertEqual(point, 0.0)
        for _ in range(30):
            point = tick_point(point, drive(point, target), controlled=True, drift=0.5)
        self.assertEqual(point, 0.0, "a controlled hold stops the drift")
        released = tick_point(point, "Nothing", controlled=False, drift=0.5)
        self.assertGreater(released, 0.0, "the original drift resumes once released")

    def test_middle_point_is_held_within_tolerance(self):
        point = 0.0
        for _ in range(100):
            point = tick_point(point, drive(point, 0.5), controlled=True, speed=0.1)
        self.assertTrue(reached(point, 0.5))

    def test_one_object_at_a_time_and_switch_only_for_greater_need(self):
        arbiter = Arbiter()
        arbiter.offer("near", need_of(False, 500.0), 0.0)
        self.assertEqual(arbiter.tick(0.0), "acquired")
        arbiter.offer("near", need_of(False, 500.0), 0.2)
        arbiter.offer("other", need_of(False, 300.0), 0.2)
        self.assertEqual(arbiter.tick(0.2), "holding")
        arbiter.offer("near", need_of(False, 500.0), 0.4)
        arbiter.offer("floor", need_of(True, 0.0), 0.4)
        self.assertEqual(arbiter.tick(0.4), "released: switch")
        self.assertEqual(arbiter.tick(0.5), "acquired")
        self.assertEqual(arbiter.held, "floor")
        self.assertEqual(arbiter.tick(2.5), "released: left")

    def test_bucket_does_not_leak_while_the_human_carries_it(self):
        water = lambda point: 1.0 - point
        carried = uncarried = 0.0
        for _ in range(20):
            carried = tick_point(carried, "Nothing", controlled=False, drift=0.25, suspended=True)
            uncarried = tick_point(uncarried, "Nothing", controlled=False, drift=0.25)
        self.assertEqual(water(carried), 1.0)
        self.assertAlmostEqual(water(uncarried), 0.5)

    def test_launcher_pulls_back_then_fires_through_the_threshold(self):
        useful, point, launches, launched = 0.0, 1.0, 0, True
        for _ in range(80):
            point = tick_point(point, drive(point, useful), controlled=True, speed=1.0)
            if point >= 0.42 and not launched:
                launches, launched = launches + 1, True
            if point <= 0.1:
                launched = False
                useful = 1.0
            elif point >= 1.0:
                useful = 0.0
        self.assertGreaterEqual(launches, 2)


class TimeHoldPatchTests(unittest.TestCase):
    def test_every_master_component_offers_itself_through_one_imported_function(self):
        text = hunk_text(ACTOR_TIME)
        self.assertIn('import void ItoOfferSoloHold(UTimeControlActorComponent, float) from '
                      '"Cake.LevelSpecific.Clockwork.TimeControlMechanic.TimeControlComponent";', text)
        self.assertIn("TickPointInTime(DeltaTime);\n\t\t\tItoProposeSoloHold();", text)
        propose = body(text, "private void ItoProposeSoloHold(")
        for check in ("ItoSolo::IsSessionActive()", "ItoSolo::IsHuman(May)", "IsTimeControlDisabled()", "bItoDriftSuspended"):
            self.assertIn(check, propose)
        self.assertIn("Movement.DownHit.Actor", body(text, "float ItoNeedOf("))
        self.assertIn("&& !bItoDriftSuspended", text)

    def test_cody_forces_through_the_original_forced_time_control(self):
        text = hunk_text(CODY_TIME)
        acquire = body(text, "private void ItoAcquire(")
        self.assertIn('ItoCoop::CompanionFor(Candidate.Owner, PlayerOwner.OtherPlayer, "ClockworkTimeHold"', acquire)
        self.assertIn("SetTimeControlForcedActive(PlayerOwner, Candidate.Owner);", acquire)
        self.assertIn('ItoCoop::EnterSeat(PlayerOwner, Candidate.Owner, "time control");', acquire)
        self.assertIn("ForcedTimeControlComponent == nullptr && !IsTimeControlActive()", body(text, "private void ItoTickSoloHold("))
        self.assertIn("ItoHeld.ForcedPlayerAction = Wanted;", body(text, "private void ItoDriveHeld("))
        release = body(text, "private void ItoRelease(")
        self.assertIn("if (ForcedTimeControlComponent == Held)", release)
        self.assertIn("SetTimeControlForcedActive(PlayerOwner, nullptr);", release)
        self.assertIn("ItoCoop::LeaveSeat(PlayerOwner);", release)
        blocker = body(text, "FString ItoHoldBlocker(")
        for check in ("ItoSolo::IsCompanion(PlayerOwner)", "ItoSolo::IsHuman(PlayerOwner.OtherPlayer)", "ItoConfig::AutoCompanion"):
            self.assertIn(check, blocker)
        self.assertIn("ForcedTimeControlComponent != ItoHeld", body(text, "FString ItoHeldReleaseReason("))
        self.assertIn("ItoTickSoloHold();\n\t\tauto TargetComponent = GetCurrentTargetComponent();", text)

    def test_hold_never_scrubs_directly(self):
        for rel in (ACTOR_TIME, CODY_TIME, CRANE, LOCK, LAUNCHER, PILLAR):
            self.assertNotIn("ManuallySetPointInTime", added(rel), rel)
            self.assertNotIn("ActivateTimeControl", added(rel), rel)

    def test_owner_data_for_the_crane_the_lock_and_the_launcher(self):
        crane = body(hunk_text(CRANE), "private void ItoUpdateSoloRequest(")
        self.assertIn("BucketAttached != nullptr", crane)
        self.assertIn("(bWaterWasFilled ? 0.f : 1.f)", crane)
        self.assertIn('ItoSolo::ShouldAdapt(this, "ClockworkTimeHold")', crane)
        lock = body(hunk_text(LOCK), "private void ItoLockOnceAllLowered(")
        self.assertIn("!CurBridge.bLowered", lock)
        self.assertIn("TimeControlComp.ItoNearRadius = 0.f;", lock)
        self.assertIn("FullyReversed();", lock, "K7E482: the lock closes through its own fully reversed handler")
        for forbidden in ("PermanentlyLock(", "LockBridge(", "bItoRequested"):
            self.assertNotIn(forbidden, added(LOCK))
        launcher = hunk_text(LAUNCHER)
        self.assertIn("bLaunched = false;\n\t\tItoNextUsefulPoint(Time);", launcher)
        self.assertNotIn("OnLaunch(", added(LAUNCHER))
        self.assertIn("TimeComponent.ItoNearRadius = ItoArenaRadius;", hunk_text(PILLAR))

    def test_bucket_rule_is_a_counter_rule_on_the_carrier(self):
        text = hunk_text(BUCKET)
        self.assertIn("TimeControl.bItoDriftSuspended = ItoHumanCarries();", text)
        self.assertIn('ItoCoop::HumanCountsForBoth(this, PlayerHoldingBucket, "ClockworkBucket")', body(text, "bool ItoHumanCarries("))
        self.assertNotIn("ManuallySetPointInTime", added(BUCKET))

    def test_disable_volume_ignores_only_the_companion(self):
        text = hunk_text(DISABLE)
        self.assertEqual(text.count("if (ItoIgnoresCompanion(OtherActor))\n\t\t\treturn;"), 1)
        self.assertIn("if (!BlockingActors.Contains(OtherActor) && ItoIgnoresCompanion(OtherActor))", text)
        ignore = body(text, "private bool ItoIgnoresCompanion(")
        self.assertIn('ItoSolo::IsCompanion(Player) || !ItoSolo::ShouldAdapt(this, "ClockworkCompanionHazard")', ignore)


# --- Final explosion ---------------------------------------------------------------------------------------------------

class FinalExplosionTests(unittest.TestCase):
    def test_companion_cody_progresses_to_the_end(self):
        point = 0.0
        for _ in range(40):
            action = "ProgressTime" if point < 1.0 else "Nothing"
            point = tick_point(point, action, controlled=True, speed=0.5)
        self.assertEqual(point, 1.0, "TimeChange stops the scrub at 1")

    def test_patch(self):
        text = hunk_text(SECOND)
        self.assertIn("if (bScrubEnabled)\n\t\t\tItoProgressForCompanion();", text)
        progress = body(text, "private void ItoProgressForCompanion(")
        self.assertIn("ItoSolo::IsCompanion(Cody)", progress)
        self.assertIn('ItoSolo::ShouldAdapt(this, "ClockworkFinalScrub")', progress)
        self.assertIn("ItoConfig::IsOn(ItoConfig::AutoCompanion)", progress)
        self.assertIn("TimeComp.ForcedPlayerAction = ETimeControlPlayerAction::ProgressTime;", progress)
        for forbidden in ("SequencePlayer.Stop", "bScrubEnabled = false", "ManuallySetPointInTime"):
            self.assertNotIn(forbidden, added(SECOND))


# --- May-only actions for a human Cody ---------------------------------------------------------------------------------

class MayOnlyTests(unittest.TestCase):
    def test_lever_pull_leaves_the_timing_door_to_may_without_seating_the_companion(self):
        text = hunk_text(LEVER)
        self.assertIn("Super::OnTriggerComponentActivated(Trigger, Player);\n\t\tItoWatchPull(Player);", text)
        self.assertNotIn("ButtonPressed(Human", text)
        for gone in ("ItoHandOver", "EnterSeat", "TeleportActor"):
            self.assertNotIn(gone, text)

    def test_push_box_is_revalidated_for_cody(self):
        text = hunk_text(BOX)
        let = body(text, "private void ItoLetCodyPush(")
        self.assertIn('ItoSolo::ShouldAdapt(this, "ClockworkPushBox")', let)
        self.assertIn('InteractionPoint.EnableForPlayer(Game::GetCody(), n"Cody");', let)
        self.assertIn("Capability::AddPlayerCapabilityRequest(PushCapability.Get(), EHazeSelectPlayer::Cody);", let)
        self.assertIn("if (bItoCodyCanPush)\n\t\t\tCapability::RemovePlayerCapabilityRequest(PushCapability.Get(), EHazeSelectPlayer::Cody);", text)
        self.assertNotIn("NetReachedEnd", added(BOX))
        self.assertNotIn("ManuallySetPointInTime", added(BOX))

    def test_explosion_walk_belongs_to_the_boss_module_alone(self):
        pace = body(hunk_text(WALK), "void ItoPaceCompanion(")
        self.assertIn('ItoSolo::IsCompanion(Player) && ItoCompanionMove::IsMoving("ClockBoss")', pace)
        self.assertNotIn("MoveToward", added(WALK))
        crossing = body((ROOT / "mod/Script/ItTakesOne/ItoClockBoss.as").read_text(encoding="utf-8"), "void TickCrossing(")
        self.assertIn("ItoClockBoss::NextSpot(State, Goal)", crossing)
        self.assertIn("ItoCompanionMove::Jump(", crossing)

    def test_evil_bird_is_reported_without_an_adapter(self):
        code = added(EVIL_BIRD)
        self.assertIn('ItoAssist::ReportMechanism(this, "ClockworkEvilBirdBeak", "none"', code)
        self.assertNotIn("SwingPointAttached(", code)
        self.assertNotIn("Broadcast", code)

    def test_retracting_lever_retracts_three_times_slower_for_a_human_cody(self):
        def open_time(scale):
            pull, t = 1.0, 0.0
            while pull > 0.0:
                pull -= 0.1 * 0.3
                pull += 0.1 * 0.3 * (1.0 - scale)
                t += 0.1
            return t
        self.assertAlmostEqual(open_time(1.0 / 3.0) / open_time(1.0), 3.0, delta=0.15)
        text = hunk_text(RETRACT)
        self.assertIn("PullAmount -= DeltaTime * 0.3f;\n\t\t\tPullAmount += ItoSlowedRetraction(DeltaTime);", text)
        slowed = body(text, "private float ItoSlowedRetraction(")
        self.assertIn('ItoCoop::HumanOf(this, "ClockworkRetractingLever")', slowed)
        self.assertIn("!Human.IsCody()", slowed)


# --- Both-player counters ----------------------------------------------------------------------------------------------

def overlap_triggers(players, solo, human="May"):
    """Mirror of NetTriggerPlayer with bBothPlayersMustTrigger and the solo rule."""
    return len(set(players)) == 2 or (solo and human in players)


def bridges_both_down(run_time, lowered_time, lower_duration=1.0):
    """Two bridges pounded one after the other: are both still down when the lock can be reversed?"""
    first_rises = lower_duration + lowered_time
    second_down = run_time + lower_duration
    return second_down + run_time < first_rises


class CounterTests(unittest.TestCase):
    def test_last_boss_box_counts_the_human_for_both(self):
        self.assertTrue(overlap_triggers(["May"], solo=True))
        self.assertFalse(overlap_triggers(["May"], solo=False))
        self.assertTrue(overlap_triggers(["May", "Cody"], solo=False))
        text = hunk_text(OVERLAP)
        self.assertIn("\t\t\t{\n\t\t\t\tNetTriggerEvents();\n\t\t\t}\n\t\t\telse if (HasControl() && ItoHumanCountsForBoth())\n"
                      "\t\t\t{\n\t\t\t\tNetTriggerEvents();\n\t\t\t}", text)
        both = body(text, "private bool ItoHumanCountsForBoth(")
        self.assertIn("PlayersThatHaveTriggered.Contains(Human)", both)
        self.assertIn('ItoCoop::HumanCountsForBoth(this, Human, "ClockworkLastBossOverlap")', both)

    def test_draw_bridges_stay_down_long_enough_for_one_player(self):
        self.assertFalse(bridges_both_down(run_time=3.0, lowered_time=4.0))
        self.assertTrue(bridges_both_down(run_time=3.0, lowered_time=15.0))
        text = hunk_text(BRIDGE)
        self.assertEqual(text.count('RaiseTimerHandle = System::SetTimer(this, n"RaiseBridge", LoweredTime, false);\n\t\tItoExtendLowered();'), 2)
        extend = body(text, "private void ItoExtendLowered(")
        self.assertIn('ItoCoop::HumanOf(this, "ClockworkDrawBridge")', extend)
        self.assertIn("System::ClearAndInvalidateTimerHandle(RaiseTimerHandle);", extend)
        self.assertNotIn("PermanentlyLock", added(BRIDGE))

    def test_companion_jumps_to_the_grind_through_the_same_jump_to(self):
        text = hunk_text(GRIND)
        self.assertIn("JumpTo::ActivateJumpTo(Player, JumpData, DestinationEvents);\n\t\tItoQueueCompanionJump(Player);", text)
        self.assertIn('ItoCoop::CompanionPartFor(this, Player, "ClockworkJumpToGrind"', body(text, "private void ItoQueueCompanionJump("))
        jump = body(text, "void ItoCompanionJump(")
        self.assertIn('DestinationEvents.OnDestinationReached.BindUFunction(this, n"JumpToReached");', jump)
        self.assertIn("JumpTo::ActivateJumpTo(ItoCompanion, JumpData, DestinationEvents);", jump)
        self.assertNotIn("OnClockJumpToReached.Broadcast", added(GRIND))


# --- Bull boss ---------------------------------------------------------------------------------------------------------

def bull_rush(bait_dodges, in_window, pillar_ahead):
    """Mirror of the charge with a human Cody as bait: a dodge in the escape window turns the rush forward, as May's
    teleport does; a hit without iframes is an impact with the bait."""
    state = "RushingMay"
    if bait_dodges and in_window:
        state = "RushingForward"
    elif not bait_dodges:
        return "ImpactWithBait"
    return "ImpactWithPillar" if pillar_ahead else "ImpactWithWall"


class BullTests(unittest.TestCase):
    def test_dodge_in_the_window_sends_the_charge_into_the_pillar(self):
        self.assertEqual(bull_rush(True, True, True), "ImpactWithPillar")
        self.assertEqual(bull_rush(False, True, True), "ImpactWithBait")
        self.assertEqual(bull_rush(True, False, False), "ImpactWithWall")

    def test_bull_rules_are_computed_in_its_tick_and_read_by_const_targeting(self):
        text = hunk_text(BULL)
        self.assertIn("if (bItoIgnoreCompanion && ItoSolo::IsCompanion(PlayerToTest))\n\t\t\treturn false;", text)
        rules = body(text, "private void ItoUpdateSoloRules(")
        self.assertIn('ItoSolo::ShouldAdapt(this, "ClockworkBullBoss")', rules)
        self.assertIn("bItoCodyBaits = bAdapted && ItoSolo::IsHuman(Game::GetCody());", rules)
        self.assertIn("ItoUpdateSoloRules();\n\t\tif(Time::GetGameTimeSeconds() >= RotationBlockTime)", text)

    def test_charge_uses_the_human_cody_as_bait_and_keeps_may_otherwise(self):
        text = hunk_text(CHARGE)
        self.assertIn("if (BullOwner.bItoCodyBaits)\n\t\t\treturn ItoCodyCanBait();\n\n\t\tif(BullOwner.CurrentTargetPlayer != Game::GetMay()", text)
        self.assertIn("if (BullOwner.bItoCodyBaits)\n\t\t\tBullOwner.SetPlayerTargetFromControl(Game::GetCody());\n\t\telse\n"
                      "\t\tBullOwner.SetPlayerTargetFromControl(Game::GetMay());", text)
        self.assertIn("CustomTarget = Game::GetMay().ActorLocation;\n\t\t\t\tif (BullOwner.bItoCodyBaits)\n"
                      "\t\t\t\t\tCustomTarget = Game::GetCody().ActorLocation;", text)
        dodged = body(text, "void ItoCodyDodged(")
        self.assertIn("BullOwner.bValidEscapeWindowIsActive", dodged)
        self.assertIn("BullOwner.ChangeChargeState(EBullBossChargeStateType::RushingForward);", dodged)
        self.assertIn("BullOwner.TriggerDamageStartCollisionWithPlayer(BullOwner.CollisionData[int(EBullBossDamageInstigatorType::Head)], "
                      "Game::GetCody(), true);", text)
        code = added(CHARGE) + added(BULL)
        for forbidden in ("ImpactWithPillar", "CenterPillar.OnChargeImpact", "PillarStatus", "StopFight", "SetWantToChargeStatus",
                          "bPlayerWantsBullToCharge ="):
            self.assertNotIn(forbidden, code)


# --- Hazards and shared checks ------------------------------------------------------------------------------------------

class HazardTests(unittest.TestCase):
    def test_watch_eater_ignores_the_companion(self):
        text = hunk_text(EATER)
        self.assertIn("if (Player != nullptr && Player.HasControl() && PlayersInEater == 0 && !ItoIgnoresCompanion(Player))", text)
        self.assertIn('ItoSolo::ShouldAdapt(this, "ClockworkCompanionHazard")', body(text, "private bool ItoIgnoresCompanion("))


class SharedPatchTests(unittest.TestCase):
    def test_every_patch_is_gated_and_extension_only(self):
        for rel in ALL:
            diff = diff_of(rel)
            self.assertEqual(patcher.is_extension_only(diff), [], rel)
            code = added(rel)
            self.assertTrue(any(gate in code for gate in GATES), rel)

    def test_no_completion_event_or_health_write_is_added(self):
        forbidden = ("SetHealth", "HealthComp", "DamagePlayerHealth", "KillPlayer", "OnBridgeMended", "OpenDoorsTimeline",
                     "BothBirdsAtPerches", "InteractedWithCouple", "DoorUnlockedEvent", "ReachedEndLoc")
        for rel in ALL:
            code = added(rel)
            for word in forbidden:
                self.assertNotIn(word, code, f"{rel}: {word}")

    @unittest.skipUnless((REAL_GAME / "Nuts" / "Script").is_dir(), "game scripts not installed")
    def test_every_patch_applies_to_the_original(self):
        for rel in ALL:
            original, _ = patcher.decode_script((REAL_GAME / "Nuts" / "Script" / rel).read_bytes())
            patched = patcher.apply(original, diff_of(rel))
            self.assertIn("import ItTakesOne.", patched, rel)


if __name__ == "__main__":
    unittest.main()


class FlyingBombCoreTests(unittest.TestCase):
    CORE = CW + "FlyingBomb/FlyingBombCoreHitbox.as"
    EXPLODE = CW + "FlyingBomb/FlyingBombExplodeCapability.as"

    @staticmethod
    def extra_hits(max_health, taken_before, factor):
        taken = taken_before + 1
        remaining = round(max_health) - taken
        if remaining <= 0:
            return 0
        return min(remaining, max(0, round(factor) - 1))

    def test_extra_hits_never_pass_the_blueprint_health(self):
        self.assertEqual(self.extra_hits(3, 0, 1), 0)
        self.assertEqual(self.extra_hits(3, 0, 2), 1)
        self.assertEqual(self.extra_hits(3, 0, 100), 2)
        self.assertEqual(self.extra_hits(3, 2, 100), 0, "the last hit is the original one")

    def test_patch_keeps_the_original_broadcast_and_counts_only_in_solo(self):
        for rel in (self.CORE, self.EXPLODE):
            self.assertEqual(patcher.is_extension_only(diff_of(rel)), [], rel)
        explode = hunk_text(self.EXPLODE)
        self.assertLess(explode.index("ResponseComp.OnHitByFlingBomb.Broadcast(Bomb.ActorLocation, Bomb.LastHeldPlayer);\n\t\t\t\tItoScaleCoreHit("),
                        explode.index("void ItoScaleCoreHit("))
        rule = body(explode, "void ItoScaleCoreHit(")
        self.assertIn('ItoDamage::Scale(1.f, Core, float(Remaining + 1), "flying bomb core")', rule)
        self.assertIn("FMath::Min(Remaining,", rule)
        left = body(hunk_text(self.CORE), "int ItoHitsLeftAfterHit(")
        self.assertLess(left.index("!ItoSolo::IsSessionActive()"), left.index("ItoHitsTaken += 1;"))


class BirdCrashTests(unittest.TestCase):
    FLYING = CW + "Bird/ClockworkBirdFlyingCapability.as"

    def test_infinite_health_turns_a_wall_crash_into_a_landing(self):
        self.assertEqual(patcher.is_extension_only(diff_of(self.FLYING)), [])
        text = hunk_text(self.FLYING)
        self.assertIn('if (ItoVehicleHealth::PreventsCrash(Bird, "clockwork bird", "wall hit"))', text)
        self.assertIn("Bird.bIsDead = true;", text)

