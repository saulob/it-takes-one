"""Goal-driven companion tasks (ItoCoopTask), task ownership rules and the C8F527 adaptations.

A Python mirror reproduces the task lifecycle (posting, lease, approach, placement, confirmation, lapse); source pins check
that the AngelScript module, the adapters that post needs, the Magnet Hold ownership fixes and the telemetry keep those
rules. Engine behaviour is tested manually in game.
"""
import unittest

from helpers import REAL_GAME, ROOT, patcher

SCRIPTS = ROOT / "mod" / "Script" / "ItTakesOne"
PATCHES = ROOT / "mod" / "patches"
VALVE = "Cake/LevelSpecific/PlayRoom/SpaceStation/SizeBasedValve.as"
SCALE = "Cake/LevelSpecific/PlayRoom/SpaceStation/SpaceBalanceScales.as"
ATTRACTION = "Cake/LevelSpecific/SnowGlobe/Magnetic/PlayerAttraction/Capabilities/MagneticPlayerAttractionCapability.as"
PLAYER = "Vino/Characters/PlayerCharacter.as"
TILT = "Cake/LevelSpecific/Shed/Awakening/DynamicActors/TiltingPlanksActor.as"
END_PLANK = "Cake/LevelSpecific/Shed/Grindsection/EndgatePlank.as"
CRANE_ROTATION = "Cake/LevelSpecific/PlayRoom/Castle/Courtyard/CastleCourtyardCraneRotationCapability.as"
CRANE_HEIGHT = "Cake/LevelSpecific/PlayRoom/Castle/Courtyard/CastleCourtyardCraneHeightCapability.as"
GATES = ("ItoSolo::IsHuman", "ItoSolo::IsCompanion", "ItoSolo::ShouldAdapt", "ItoCoop::HumanOf", "ItoCoop::HumanCountsForBoth",
         "ItoCoop::CompanionFor", "ItoCoop::CompanionPartFor")


def source(name):
    return (SCRIPTS / name).read_text(encoding="utf-8")


def diff_of(rel):
    return (PATCHES / (rel + ".diff")).read_text(encoding="utf-8")


def original(rel):
    path = REAL_GAME / "Nuts" / "Script" / rel
    if not path.exists():
        raise unittest.SkipTest("game scripts not installed")
    text, _ = patcher.decode_script(path.read_bytes())
    return text


def patched(rel):
    return patcher.apply(original(rel), diff_of(rel))


def added(rel):
    return "\n".join(line for hunk in patcher.parse(diff_of(rel)) for line in hunk.added)


def body(text, signature):
    start = text.index(signature)
    depth, i = 0, text.index("{", start)
    while True:
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
        i += 1


class Lease:
    """ItoAssist's single lease: one owner mechanism, automatic tasks refused while busy or when Automatic Companion is off."""

    def __init__(self):
        self.mechanism = None
        self.user_task = False

    def acquire(self, mechanism, auto_on, granted=False):
        if not auto_on and not granted:
            return False
        if self.mechanism is not None and self.mechanism != mechanism:
            return False
        self.mechanism = mechanism
        return True

    def release(self):
        self.mechanism = None


class TaskMirror:
    """Mirror of ItoCoopTask.Post and UItoCoopTaskCapability.Step: lapse 1 s, linger 0.75 s after a confirmation,
    placement once when the walk stalls or the station is a climb away, one mechanism at a time."""
    LAPSE, LINGER, WALK_BUDGET, STALL, CLIMB = 1.0, 0.75, 8.0, 3.0, 250.0

    def __init__(self, lease, auto_on=True):
        self.lease, self.auto_on = lease, auto_on
        self.need = None
        self.active = None
        self.arrived = self.confirmed = self.placed = False
        self.confirmed_at = self.walk_start = 0.0
        self.outcome = ""
        self.failure = ""

    def fresh(self, need, now):
        return need is not None and now - need["posted"] < self.LAPSE

    def post(self, now, mechanism, station):
        if self.fresh(self.active, now) and self.active["mechanism"] != mechanism:
            return False
        if self.need and self.need["mechanism"] != mechanism and now - self.need["posted"] < 0.1:
            return False
        self.need = {"mechanism": mechanism, "station": station, "posted": now}
        if self.active and self.active["mechanism"] == mechanism:
            self.active["posted"] = now
        return self.active is not None and self.arrived

    def confirm(self, now, mechanism):
        if self.active and self.active["mechanism"] == mechanism and not self.confirmed:
            self.confirmed, self.confirmed_at = True, now

    def tick(self, now, distance, rise=0.0, assist=False):
        if self.active is None:
            if not self.fresh(self.need, now):
                return "idle"
            if not self.auto_on and not assist:
                self.failure = "Automatic Companion is off"
                return "waiting"
            if not self.lease.acquire(self.need["mechanism"], self.auto_on, granted=assist):
                return "busy"
            self.active = dict(self.need)
            self.arrived = self.confirmed = self.placed = False
            self.walk_start = now
            return "started"
        if self.lease.mechanism != self.active["mechanism"]:
            return self.finish("lease ended")
        if self.confirmed:
            if now - self.confirmed_at >= self.LINGER:
                self.lease.release()
                return self.finish("done")
            return "completing"
        if not self.fresh(self.active, now):
            self.lease.release()
            return self.finish("no longer needed")
        if distance <= 150 and abs(rise) < self.CLIMB:
            self.arrived = True
            return "holding"
        self.arrived = False
        if not self.placed and (abs(rise) >= self.CLIMB or now - self.walk_start > self.WALK_BUDGET):
            self.placed = True
            return "placed"
        return "walking"

    def finish(self, outcome):
        self.outcome = outcome
        self.active = None
        self.arrived = self.confirmed = False
        return outcome


class TaskLifecycleTests(unittest.TestCase):
    def test_a_posted_need_takes_the_lease_walks_holds_and_releases_after_the_confirmed_effect(self):
        lease = Lease()
        task = TaskMirror(lease)
        task.post(0.0, "valve", (0, 0, 0))
        self.assertEqual(task.tick(0.0, 900), "started")
        self.assertEqual(lease.mechanism, "valve")
        self.assertEqual(task.tick(0.1, 900), "walking")
        task.post(0.5, "valve", (0, 0, 0))
        self.assertEqual(task.tick(0.6, 100), "holding")
        self.assertTrue(task.post(0.7, "valve", (0, 0, 0)), "the adapter sees the companion at its station")
        task.confirm(0.8, "valve")
        self.assertEqual(task.tick(1.0, 100), "completing")
        self.assertEqual(task.tick(1.6, 100), "done")
        self.assertIsNone(lease.mechanism, "follow resumes only after the confirmed effect")

    def test_a_need_that_stops_being_posted_lapses_without_a_confirmation(self):
        lease = Lease()
        task = TaskMirror(lease)
        task.post(0.0, "scale", (0, 0, 0))
        task.tick(0.0, 50)
        self.assertEqual(task.tick(0.5, 50), "holding")
        self.assertEqual(task.tick(1.2, 50), "no longer needed")
        self.assertIsNone(lease.mechanism)

    def test_a_far_or_raised_station_places_the_companion_once(self):
        lease = Lease()
        task = TaskMirror(lease)
        task.post(0.0, "board", (0, 0, 1900))
        task.tick(0.0, 2000, rise=1900)
        task.post(0.1, "board", (0, 0, 1900))
        self.assertEqual(task.tick(0.1, 2000, rise=1900), "placed")
        task.post(0.2, "board", (0, 0, 1900))
        self.assertEqual(task.tick(0.2, 2000, rise=1900), "walking", "placement is tried once per task")

    def test_one_mechanism_at_a_time(self):
        lease = Lease()
        task = TaskMirror(lease)
        task.post(0.0, "valve", (0, 0, 0))
        task.tick(0.0, 500)
        self.assertFalse(task.post(0.05, "scale", (0, 0, 0)))
        self.assertEqual(task.need["mechanism"], "valve")

    def test_automatic_companion_off_waits_for_assist_puzzle(self):
        lease = Lease()
        task = TaskMirror(lease, auto_on=False)
        task.post(0.0, "valve", (0, 0, 0))
        self.assertEqual(task.tick(0.0, 500), "waiting")
        self.assertIsNone(lease.mechanism, "manual control is kept")
        self.assertEqual(task.tick(0.1, 500, assist=True), "started")

    def test_a_lease_taken_away_ends_the_task(self):
        lease = Lease()
        task = TaskMirror(lease)
        task.post(0.0, "valve", (0, 0, 0))
        task.tick(0.0, 500)
        lease.release()
        self.assertEqual(task.tick(0.1, 500), "lease ended")


class CoopTaskModuleTests(unittest.TestCase):
    TEXT = source("ItoCoopTask.as")

    def test_posting_is_solo_gated_and_keeps_one_mechanism(self):
        post = body(self.TEXT, "bool Post(")
        self.assertIn("!ItoSolo::IsSessionActive() || !ItoSolo::ShouldAdapt(Mechanism, Family)", post)
        self.assertIn("(IsFresh(State.Active) && State.Active.Mechanism != Mechanism)", post)
        self.assertIn("return IsAtStation(Mechanism);", post)

    def test_the_task_uses_the_shared_lease_and_answers_assist_puzzle(self):
        start = body(self.TEXT, "void Start(")
        self.assertIn("ItoAssist::Acquire(State.Need.Mechanism, State.Need.Family", start)
        self.assertIn("ItoAssist::GrantAssist();", start)
        self.assertIn("ItoAssist::AcceptAssist(State.Need.Family", start)
        self.assertIn("Smart Follow suspended", start)
        tick = body(self.TEXT, "void TickActive(")
        self.assertIn("!ItoConfig::IsOn(ItoConfig::AutoCompanion) && ItoAssist::PendingAssist() == 0", tick)
        self.assertIn("ItoAssist::IsUserTask()", tick, "a hold the human left is never replaced")

    def test_completion_needs_a_confirmed_effect(self):
        step = body(self.TEXT, "void Step(")
        self.assertIn("if (State.bConfirmed)", step)
        self.assertIn("LingerAfterConfirm", step)
        self.assertIn("no effect was confirmed", step)
        self.assertIn("IsPlayerDead(Player) || IsPlayerDead(Player.OtherPlayer)", step, "death pauses the task without ending it")
        confirm = body(self.TEXT, "void Confirm(")
        self.assertIn("EItoAssistPhase::Completing", confirm)

    def test_placement_moves_only_the_companion_onto_a_checked_floor(self):
        place = body(self.TEXT, "void Place(")
        self.assertIn("Player.TeleportActor(Spot", place)
        self.assertNotIn("OtherPlayer.Teleport", self.TEXT)
        self.assertNotIn("Human.Teleport", self.TEXT)
        spot = body(self.TEXT, "bool StationSpot(")
        for check in ("ImpactNormal.DotProduct(Up) < 0.7f", "Contains(\"Death\")", "SphereTraceSingle"):
            self.assertIn(check, spot)

    def test_a_role_switch_ends_the_task(self):
        self.assertIn("the companion role moved to the other character", body(self.TEXT, "void OnDeactivated("))
        self.assertIn("ItoSolo::IsCompanion(Player)", body(self.TEXT, "EHazeNetworkDeactivation ShouldDeactivate()"))

    def test_the_capability_is_registered_on_both_players(self):
        diff = diff_of(PLAYER)
        self.assertIn("+import ItTakesOne.ItoCoopTask;", diff)
        self.assertIn("+		AddCapability(UItoCoopTaskCapability::StaticClass());", diff)

    def test_follow_and_distance_recovery_stay_out_while_a_task_holds_the_lease(self):
        companion = source("ItoCompanionCapability.as")
        tick = body(companion, "void TickActive(")
        busy = tick.index("if (bBusy || !CanReposition(Human))")
        self.assertLess(busy, tick.index("FollowHuman(Human, DeltaTime)"))
        self.assertLess(busy, tick.index("TakeHumanGravityWhenLeft(Human, DeltaTime)"))
        self.assertLess(busy, tick.index("FarTime += DeltaTime;"))


class SpacedOutTaskTests(unittest.TestCase):
    def test_the_valve_posts_the_companion_part_for_either_human(self):
        text = patched(VALVE)
        assign = body(text, "void ItoAssignTask()")
        self.assertIn('ItoCoop::HumanOf(this, "SizeBasedValve")', assign)
        self.assertIn('"turns the valve (the Large Cody\'s part)"', assign)
        self.assertIn("EnterInteraction.WorldLocation", assign)
        self.assertIn('"stands on the spring board"', assign)
        self.assertIn("Board, 90.f", assign)
        self.assertIn('ItoCoopTask::Confirm(this, "the spring board launched May")', assign)
        self.assertIn("Now - ItoLaunchedAt < 10.f", assign, "a confirmed launch is not followed by a new task at once")
        self.assertIn("ItoAssignTask();\n		if (!bInteracting && Game::GetCody().HasControl() && !ItoWindsForMay(DeltaTime))", text)

    def test_the_springboard_still_launches_only_may_through_its_own_trace(self):
        board = original("Cake/LevelSpecific/PlayRoom/SpaceStation/SpaceSpringBoard.as")
        self.assertIn("if (Hit.Actor == Game::GetMay() && !bMayLaunchedThisReset)", board)
        self.assertFalse((PATCHES / "Cake/LevelSpecific/PlayRoom/SpaceStation/SpaceSpringBoard.as.diff").exists())

    def test_the_scale_sends_the_companion_to_the_other_plate(self):
        text = patched(SCALE)
        assign = body(text, "void ItoAssignTask()")
        self.assertIn("UStaticMeshComponent Other = bOnLeft ? ScalePlatformRight : ScalePlatformLeft;", assign)
        self.assertIn("Other.WorldLocation, 300.f", assign)
        self.assertIn("if (bItoTilted && ItoCoopTask::IsActive(this))", assign)
        self.assertIn("DesiredPitch = ItoSoloPitch(DesiredPitch);\n		ItoAssignTask();", text)

    def test_patches_stay_extension_only_and_gated(self):
        for rel in (VALVE, SCALE, ATTRACTION, TILT, END_PLANK, CRANE_ROTATION, CRANE_HEIGHT):
            self.assertEqual(patcher.is_extension_only(diff_of(rel)), [], rel)
            self.assertTrue(any(gate in added(rel) for gate in GATES), rel)


class MagnetOwnershipTests(unittest.TestCase):
    CONTROL = source("ItoControl.as")
    ASSIST = source("ItoAssist.as")

    def test_the_human_magnet_launch_keeps_the_companion_as_its_anchor(self):
        text = patched(ATTRACTION)
        keep, post = body(text, "void ItoKeepAnchor()"), body(text, "void ItoPostAnchor(")
        self.assertIn("!ItoSolo::IsHuman(PlayerOwner)", keep)
        self.assertIn('ItoCoopTask::Post(Anchor, "MagnetAnchor"', post)
        self.assertIn("Anchor.ActorLocation, 400.f, false", post, "the anchor stays where it is, never placed elsewhere")
        self.assertIn("ItoKeepAnchor();\n		switch(MagneticPlayerAttraction.AttractionState)", text)
        self.assertNotIn("ItoCoopTask::Confirm(", body(text, "void OnDeactivated("), "letting go is no arrival")
        landing = body(text, "void ItoWatchLanding()")
        self.assertLess(landing.index("IsGrounded()"), landing.index("ItoCoopTask::Confirm(Anchor"))

    def test_a_hold_is_never_refused_by_the_automatic_backoff(self):
        acquire = body(self.ASSIST, "bool Acquire(")
        self.assertIn("if (Mode == EItoAssistMode::Auto && !bGranted && Path == State.BackoffMechanism", acquire)

    def test_a_held_magnet_ends_a_competing_automatic_task_and_ignores_distance(self):
        keep = body(self.CONTROL, "void KeepHolding(")
        self.assertIn("const bool bMagnet = Held == ItoSnowGlobe::HeldMagnet(Player);", keep)
        self.assertIn("if (bMagnet && ItoAssist::IsBusy() && !ItoAssist::Owns(Held) && !ItoAssist::IsUserTask())", keep)
        self.assertIn("FarTime = !bMagnet && Human != nullptr", keep)

    def test_follow_never_walks_a_companion_out_of_a_hold(self):
        reposition = body(source("ItoCompanionCapability.as"), "bool CanReposition(")
        self.assertIn('ItoControl::HeldMechanism(Player, GetAttributeObject(n"DoubleInteraction")) != nullptr', reposition)

    def test_assist_puzzle_never_clears_a_hold(self):
        bypass = body(source("ItoCoopBypass.as"), "void AnswerAssist()")
        self.assertLess(bypass.index("if (ItoAssist::IsUserTask() && ItoAssist::CurrentMechanism() != Mechanism)"),
                        bypass.index("ItoAssist::ForceClear(\"Assist Puzzle: the current puzzle is \""))
        self.assertIn("if (Evident != nullptr && ItoAssist::IsBusy() && !ItoAssist::IsUserTask())", source("ItoHoseAssist.as"))


class TelemetryTests(unittest.TestCase):
    def test_the_hud_shows_goals_awaited_condition_follow_state_and_result(self):
        hud = source("ItoHud.as")
        self.assertIn("const FString Goal = ItoCoopTask::CompanionGoal();", body(hud, "FString Action("), "the compact overlay shows the companion goal as its action")
        self.assertIn("!Context.AssistFailure.IsEmpty() ? Context.AssistFailure : ItoCoopTask::Failure()", hud)
        self.assertIn('"; waiting for " + Awaited()', body(source("ItoCoopTask.as"), "FString Summary("), "goals and the awaited condition stay in the F5 report")

    def test_the_report_records_the_task(self):
        report = source("ItoReport.as")
        for field in ('"coop_task"', '"coop_task_result"', '"coop_task_failure"', '"smart_follow"'):
            self.assertIn(field, report)

    def test_a_posted_need_identifies_the_puzzle(self):
        identify = body(source("ItoPuzzle.as"), "bool Identify(")
        self.assertIn("ItoCoopTask::PostedMechanism(PostedFamily)", identify)
        self.assertIn("Out.Evidence = EItoPuzzleEvidence::Task;", identify)
        self.assertIn('return "suspended by " + ItoAssist::CurrentFamily();', body(source("ItoPuzzle.as"), "FString FollowState()"))


class ShedAndCastleTests(unittest.TestCase):
    def test_the_companion_never_weighs_a_tilting_plank(self):
        land = body(patched(TILT), "void LandOnPlatform(")
        self.assertLess(land.index('ItoSolo::IsCompanion(Player) && ItoSolo::ShouldAdapt(this, "TiltingPlank")'), land.index("OverlappingPlayers.Add(Player);"))

    def test_the_companion_is_never_locked_to_the_end_plank_spline(self):
        overlap = body(patched(END_PLANK), "void TriggeredOnBeginOverlap(")
        self.assertLess(overlap.index('ItoSolo::IsCompanion(Player) && ItoSolo::ShouldAdapt(this, "EndGatePlank")'),
                        overlap.index("StartSplineLockMovementWithLerp(Player, Settings);"))
        self.assertNotIn("StopSplineLockMovement", original(END_PLANK), "the original never undoes the lock")

    def test_a_lone_crane_rider_works_the_empty_seat_axis(self):
        rotation = patched(CRANE_ROTATION)
        height = patched(CRANE_HEIGHT)
        drive_height = body(rotation, "void ItoDriveHeight(")
        self.assertIn("Crane.PlayerControllingHeight != nullptr", drive_height)
        self.assertIn('ItoCoop::HumanCountsForBoth(Crane, Player, "CourtyardCrane")', drive_height)
        self.assertIn("Crane.ConstraintSettings.MinimumLength, Crane.ConstraintSettings.MaximumLength", drive_height)
        drive_rotation = body(height, "void ItoDriveRotation(")
        self.assertIn("Crane.PlayerRotatingCrane != nullptr", drive_rotation)
        self.assertIn("FMath::Clamp(NewTargetYaw, -Crane.MaximumRotation, 0.f)", drive_rotation)
        self.assertEqual(rotation.count("UFUNCTION(BlueprintOverride)\n	void TickActive"), 1)
        self.assertEqual(height.count("UFUNCTION(BlueprintOverride)\n	void TickActive"), 1)


if __name__ == "__main__":
    unittest.main()
