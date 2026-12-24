"""Softlock prevention: the Spaced Out crossing platform, the held-death guard, gravity-aware regroup
and the companion never standing between the human and legitimate progress.

A Python mirror reproduces the platform's original two-player rule with the solo change; pins check the gates and the
original calls. Engine behavior is validated manually in game.
"""
import re
import unittest

from helpers import REAL_GAME, ROOT, patcher

SCRIPTS = ROOT / "mod" / "Script" / "ItTakesOne"
PATCHES = ROOT / "mod" / "patches"
PLATFORM = "Cake/LevelSpecific/PlayRoom/SpaceStation/SpaceSideScrollerPlatform.as"
TRACTOR = "Cake/LevelSpecific/PlayRoom/SpaceStation/TractorBeamTerminal.as"
NUMBER = "Cake/LevelSpecific/Hopscotch/NumberPlatform.as"
BEAM_MOVE = "Cake/LevelSpecific/PlayRoom/SpaceStation/TractorBeamMovementCapability.as"
BEAM_CONTROL = "Cake/LevelSpecific/PlayRoom/SpaceStation/ControlTractorBeamCapability.as"
PINBALL = "Cake/LevelSpecific/PlayRoom/SpaceStation/SpacePinball/"
LASER = "Cake/LevelSpecific/PlayRoom/SpaceStation/LaserWall.as"
DOUBLE = "Vino/Interactions/DoubleInteractionActor.as"


def source(name):
    return (SCRIPTS / name).read_text(encoding="utf-8")


def diff_of(rel):
    return (PATCHES / (rel + ".diff")).read_text(encoding="utf-8")


def removed(rel):
    return [line for hunk in patcher.parse(diff_of(rel)) for line in hunk.removed]


def hunk_text(rel):
    return "\n".join(line[1:] for line in diff_of(rel).splitlines() if line[:1] in (" ", "+") and not line.startswith("+++"))


def original(rel):
    path = REAL_GAME / "Nuts" / "Script" / rel
    if not path.exists():
        raise unittest.SkipTest("game scripts not installed")
    text, _ = patcher.decode_script(path.read_bytes())
    return text.replace("\r\n", "\n")


def patched(rel):
    return patcher.apply(original(rel), diff_of(rel))


def body(text, signature):
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


class Platform:
    """Mirror of SpaceSideScrollerPlatform with the solo change: the human's death alone takes the original return."""

    def __init__(self, solo, automatic=True):
        self.solo, self.automatic = solo, automatic
        self.crossing = self.respawn_blocked = self.resetting = False
        self.dead = set()
        self.passenger = None
        self.start_doors_open = self.interaction_enabled = True
        self.end_doors_open = True
        self.returns = 0

    def start(self, human="May"):
        self.interaction_enabled = False
        self.respawn_blocked = True
        self.dead.clear()
        self.start_doors_open = False
        if self.solo:
            self.crossing = True
            if self.automatic:
                self.passenger = "Cody" if human == "May" else "May"

    def died(self, player, human="May"):
        self.dead.add(player)
        if self.crossing:
            if player == human and self.respawn_blocked and not self.resetting:
                self.both_died()
            return
        if {"Cody", "May"} <= self.dead:
            self.both_died()

    def both_died(self):
        self.respawn_blocked = False
        self.resetting = True
        self.returns += 1

    def finish(self):
        moving_back = self.resetting
        if self.crossing:
            self.passenger = None
            if not moving_back:
                self.crossing = False
        if moving_back:
            self.resetting = False
            self.start_doors_open = True
            self.interaction_enabled = True
            self.crossing = False
        else:
            self.end_doors_open = False
            self.respawn_blocked = False


class SpacedOutPlatformTests(unittest.TestCase):
    def test_coop_rule_is_unchanged_two_deaths_return_the_platform(self):
        coop = Platform(solo=False)
        coop.start()
        coop.died("May")
        self.assertEqual(coop.returns, 0, "one death in co-op lets the partner finish")
        coop.died("Cody")
        self.assertEqual(coop.returns, 1)

    def test_human_death_alone_returns_the_platform_and_reopens_the_start(self):
        for human, companion in (("May", "Cody"), ("Cody", "May")):
            with self.subTest(human=human):
                solo = Platform(solo=True)
                solo.start(human)
                self.assertEqual(solo.passenger, companion)
                solo.died(human, human)
                self.assertEqual(solo.returns, 1, "the invulnerable companion's death never comes")
                self.assertFalse(solo.respawn_blocked)
                solo.finish()
                self.assertTrue(solo.start_doors_open)
                self.assertTrue(solo.interaction_enabled)
                self.assertIsNone(solo.passenger)

    def test_arrival_releases_the_companion_and_closes_only_the_far_doors(self):
        solo = Platform(solo=True)
        solo.start("Cody")
        solo.finish()
        self.assertIsNone(solo.passenger)
        self.assertFalse(solo.crossing)
        self.assertFalse(solo.end_doors_open)
        self.assertFalse(solo.respawn_blocked)

    def test_automatic_companion_off_seats_nobody_but_still_returns_on_the_human_death(self):
        solo = Platform(solo=True, automatic=False)
        solo.start("May")
        self.assertIsNone(solo.passenger)
        solo.died("May")
        self.assertEqual(solo.returns, 1)

    def test_patch_extends_the_original_and_never_removes_a_line(self):
        self.assertEqual(removed(PLATFORM), [])

    def test_solo_branch_reuses_the_original_return_and_reset(self):
        text = patched(PLATFORM)
        died = body(text, "void PlayerDied(")
        self.assertIn("ItoSolo::IsHuman(Player) && bRespawnBlocked && !bResetting", died)
        self.assertLess(died.index("if (bItoCrossing)"), died.index("if (bCodyDied && bMayDied)"))
        failure = body(text, "bool ItoCheckFailure(")
        self.assertIn("NetBothPlayersDied();", failure, "the dead-human check also covers deaths the delegate missed")
        self.assertIn("IsPlayerDead(Human)", failure)
        finish = body(text, "void FinishMovePlatform(")
        self.assertLess(finish.index("ItoCheckFailure()"), finish.index("NetFinishMovePlatform(bResetting)"),
                        "a human dead at arrival returns instead of closing the far doors")
        self.assertIn('DoubleInteraction.Enable(n"PlatformMoving");', body(text, "void LeversFullyReset("))
        for forbidden in ("OpenDoor();\n\t\t\tItoReleasePassenger", "Save::", "SetCompleted", "Kill", "DamagePlayer"):
            self.assertNotIn(forbidden, "\n".join(line for hunk in patcher.parse(diff_of(PLATFORM)) for line in hunk.added))

    def test_the_companion_rides_its_own_lever_in_its_own_gravity(self):
        seat = body(hunk_text(PLATFORM), "void ItoSeatPassenger(")
        self.assertIn("UInteractionComponent Grip = DoubleInteraction.LeftInteraction;", seat)
        self.assertIn("Grip = DoubleInteraction.RightInteraction;", seat)
        self.assertIn('SetCapabilityAttributeVector(n"ForcedWorldUp", FVector(0.f, 0.f, -1.f))', seat)
        self.assertIn("AttachToComponent(PlatformRoot", seat)
        start = body(patched(PLATFORM), "void DoubleInteractionCompleted(")
        self.assertIn('ItoCoop::CanDrive(Passenger, this, "SpaceSideScrollerPlatform")', start)
        self.assertIn("BlockCapabilities(CapabilityTags::Movement, this)", start)
        boots = original("Cake/LevelSpecific/PlayRoom/SpaceStation/GravityBoots/GravityBootsCapability.as")
        self.assertIn('n"ForcedWorldUp"', boots, "the attribute the original boots consume")
        self.assertIn("MovementWorldUp.Equals(FVector(0.f, 0.f, -1.f), 0.1f)", original(PLATFORM), "May's lever needs inverted gravity")

    def test_release_on_switch_cutscene_unload_and_end_play(self):
        text = hunk_text(PLATFORM)
        tick = body(text, "void Tick(")
        self.assertIn("!ItoSolo::IsCompanion(ItoPassenger) || ItoPassenger.bIsControlledByCutscene", tick)
        release = body(text, "void ItoReleasePassenger(")
        self.assertIn("UnblockCapabilities(CapabilityTags::Movement, this)", release)
        end = body(text, "void EndPlay(")
        for token in ("ItoReleasePassenger();", 'UnblockCapabilities(n"Respawn", this)', "RemoveCustomWorldCalculator(this)",
                      'ItoContext::PlatformPhase(nullptr, "", false)'):
            self.assertIn(token, end)

    def test_smart_follow_recall_and_switch_never_pull_the_passenger_off(self):
        companion = source("ItoCompanionCapability.as")
        tick = body(companion, "void TickActive(")
        self.assertLess(tick.index("if (ItoContext::RidingPlatform())"), tick.index("FollowHuman(Human, DeltaTime)"))
        self.assertLess(tick.index("if (ItoContext::RidingPlatform())"), tick.index("Recover(Human, Invalid)"))
        self.assertIn("ItoContext::CarriedByPlatform(Companion)", body(source("ItoRecall.as"), "FString Blocker("))
        refusal = body(source("ItoControl.as"), "FString SwitchRefusal(")
        self.assertIn("ItoContext::CarriedByPlatform(To)", refusal)
        self.assertNotIn("RidingPlatform()", refusal, "with Automatic Companion off nobody is seated and switching stays manual")
        carried = body(source("ItoContext.as"), "bool CarriedByPlatform(")
        self.assertIn("Player.GetAttachParentActor() == State.CrossingPlatform", carried)

    def test_protection_is_permanent_outside_real_cutscenes(self):
        companion = source("ItoCompanionCapability.as")
        self.assertIn("AddPlayerInvulnerability(Player, this);", body(companion, "void OnActivated("))
        self.assertNotIn("InfiniteHealth", body(companion, "EHazeNetworkActivation ShouldActivate("))
        tick = body(companion, "void TickActive(")
        self.assertLess(tick.index("Player.GetActiveLevelSequenceActor() != nullptr"), tick.index("FollowHuman(Human, DeltaTime)"),
                        "a sequence moves the companion, not the follow")

    def test_report_names_the_platform_and_the_recovery(self):
        self.assertIn('Field(Id, "recovery", Context.Recovery);', source("ItoReport.as"))
        self.assertIn('NoteRecovery(this, "both players dead (original return rule)"', hunk_text(PLATFORM))
        self.assertIn("Context.CrossingPlatform", body(source("ItoPuzzle.as"), "Identify("))


class HeldDeathGuardTests(unittest.TestCase):
    GUARD = source("ItoRespawnGuard.as")

    def test_only_a_held_human_death_with_a_living_companion_qualifies(self):
        held = body(self.GUARD, "FString HeldDeath(")
        for token in ("ItoSolo::IsHuman(Human)", "Game::IsInLoadingScreen()", "IsPlayerDead(Companion)", "bIsControlledByCutscene",
                      "GetActiveLevelSequenceActor()", "Progress::Menu_CanMinigameRestart()", "Health.AreDeathEffectsFinished()",
                      "Respawn.bIsGameOver", "Respawn.bIsRespawning", "Health.IsBeingForcedAlive()", "!Respawn.bRespawnBlocked"):
            self.assertIn(token, held)

    def test_grace_then_one_original_game_over(self):
        update = body(self.GUARD, "void Update(")
        self.assertIn("if (State.HeldFor < Grace)", update)
        self.assertLess(update.index("State.bTriggered = true;"), update.index("TriggerPlayersGameOver();"))
        self.assertEqual(update.count("TriggerPlayersGameOver();"), 1)
        self.assertIn("State.bTriggered = false;", update, "a later held death is guarded again")
        self.assertGreaterEqual(float(self.GUARD.split("const float Grace = ")[1].split("f;")[0]), 5.0,
                                "longer than every original timed respawn block")

    def test_mirror_of_the_guard(self):
        def run(frames, held_until):
            held, triggered, overs = 0.0, False, 0
            for frame in range(frames):
                if frame >= held_until:
                    held, triggered = 0.0, False
                    continue
                if triggered:
                    continue
                held += 0.1
                if held >= 8.0:
                    triggered, overs = True, overs + 1
            return overs
        self.assertEqual(run(200, 50), 0, "the game resolves a 5 s hold itself")
        self.assertEqual(run(200, 200), 1)

    def test_runs_only_for_the_human_without_scans(self):
        monitor = source("ItoPlayerMonitorCapability.as")
        self.assertIn("if (ItoSolo::IsHuman(Player))\n\t\t{\n\t\t\tItoRespawnGuard::Update(Player, DeltaTime);", monitor)
        for scan in ("GetAllActorsOfClass", "TActorIterator", "GetAllActors"):
            self.assertNotIn(scan, self.GUARD)

    def test_game_over_restarts_from_the_original_checkpoint(self):
        statics = original("Vino/PlayerHealth/PlayerHealthStatics.as")
        self.assertIn("void TriggerPlayersGameOver(", statics)
        self.assertIn("Save::RestartFromLatestSave()", original("Vino/PlayerHealth/PlayerGameOverCapability.as"))

    def test_dead_pair_cancels_a_waiting_double_interaction(self):
        text = hunk_text(DOUBLE)
        cancel = body(text, "bool ItoCancelDeadPair(")
        self.assertIn("CancelInteraction(Participant);", cancel)
        self.assertIn("!IsPlayerDead(Human) && !IsPlayerDead(Human.OtherPlayer)", cancel)


class GravityTests(unittest.TestCase):
    COMPANION = source("ItoCompanionCapability.as")

    def test_heights_follow_the_companion_gravity(self):
        self.assertIn("return Offset.DotProduct(Player.MovementWorldUp);", body(self.COMPANION, "float Above("))
        for name in ("bool FallingDuringTask(", "FString InvalidPhysicalState("):
            self.assertNotIn("ActorLocation.Z", body(self.COMPANION, name))

    def test_left_behind_on_another_surface_takes_the_human_world_up(self):
        tick = body(self.COMPANION, "void TickActive(")
        self.assertLess(tick.index("if (!SharesGravity(Human))"), tick.index("FollowHuman(Human, DeltaTime)"))
        regroup = body(self.COMPANION, "void TakeHumanGravityWhenLeft(")
        self.assertIn("!ItoGravity::HasBoots(Player)", regroup, "only gravity boots can change it")
        self.assertIn('ItoGravity::Apply(Player, Human.MovementWorldUp, "Smart Follow"', regroup)
        self.assertIn('SetCapabilityAttributeVector(n"ForcedWorldUp", Target)', body(source("ItoGravity.as"), "bool Apply("))
        self.assertIn("FarTime < FarTimeBeforeTeleport || Cooldown > 0.f", regroup)

    def test_recall_and_walk_stay_on_the_gravity_plane(self):
        self.assertIn("Math::ConstrainVectorToPlane(Offset, Companion.MovementWorldUp)", body(source("ItoRecall.as"), "bool IsNear("))
        self.assertIn('StopWalking("different gravity surfaces", "Wait");', self.COMPANION)
        self.assertIn("Math::ConstrainVectorToPlane(ToTarget, Player.MovementWorldUp)", source("ItoCompanionMove.as"))

    def test_last_resort_lands_behind_a_grounded_human_on_real_floor(self):
        recover = body(self.COMPANION, "void Recover(")
        self.assertIn("HumanMovement.IsGrounded() && HasFloorBelow(Behind, BesideReason)", recover)
        self.assertLess(recover.index("MoveTo(OwnLanding"), recover.index("HasFloorBelow(Behind"))


class SharedMovementTests(unittest.TestCase):
    def test_glider_mirror_is_logged_once_per_flight(self):
        coop = source("ItoCoop.as")
        axis = body(coop, "float GliderAxis(")
        self.assertLess(axis.index("State.bGliderMirrorNoted = true;"), axis.index("return State.GliderInput;"))
        self.assertIn("State.bGliderMirrorNoted = false;", body(coop, "void EndGlider("))

    def test_tractor_beam_operates_itself_for_a_human_rider(self):
        terminal = patched(TRACTOR)
        self.assertIn("\t\tItoTickAuto(DeltaTime);", body(terminal, "void Tick("))
        tick = body(terminal, "void ItoTickAuto(")
        self.assertIn('ItoCoop::Simplifies(this, "TractorBeam")', tick)
        self.assertIn("bItoAutoArmed && ItoAutoWaited >= ItoSettle", tick)
        start = body(terminal, "void ItoStartAuto(")
        for token in ('InteractionPoint.Disable(n"Used");', "bTractorBeamActive = true;", "TractorBeamEffect.Activate();", "OnTractorBeamActivated.Broadcast();"):
            self.assertIn(token, start)
        stop = body(terminal, "void ItoStopAuto(")
        for token in ("TractorBeamCapsule.SetCollisionEnabled(ECollisionEnabled::NoCollision);", "OnTractorBeamDeactivated.Broadcast();",
                      'InteractionPoint.EnableAfterFullSyncPoint(n"Used");', "bTractorBeamActive = false;"):
            self.assertIn(token, stop)
        added = hunk_text(TRACTOR)
        self.assertNotIn("CompanionFor", added, "the companion never walks to the terminal")
        self.assertNotIn("StartActivating", added)
        self.assertNotIn("SetCollisionEnabled(ECollisionEnabled::QueryOnly)", start, "the capsule stays off: nobody else is caught")

    def test_tractor_beam_carries_the_rider_between_its_umbrella_platforms(self):
        terminal = patched(TRACTOR)
        markers = body(terminal, "void ItoFindMarkers(")
        for token in ("Gameplay::GetAllActorsOfClass(AHazeProp::StaticClass(), Props);", 'Mesh.StaticMesh.Name != n"UmbrellaBeam_Marker_01"',
                      "Prop.ActorLocation.Distance(Pivot) > Reach"):
            self.assertIn(token, markers)
        carry = body(terminal, "void ItoCarry(")
        for token in ("ItoCatchTime", "ItoPathAt(Alpha * Alpha * (3.f - 2.f * Alpha))", "ItoAim(Rider.ActorCenterLocation);", "ItoStopAuto("):
            self.assertIn(token, carry)
        self.assertIn("FMath::Clamp(SyncYawComp.Value + FRotator::NormalizeAxis(TargetYaw - AxisYaw), YawRange.X, YawRange.Y)", body(terminal, "void ItoAim("))
        self.assertIn("PitchRange.X, PitchRange.Y)", body(terminal, "void ItoAim("))
        self.assertNotIn("ACheckpoint", hunk_text(TRACTOR), "no checkpoint-proximity targeting")
        self.assertIsNone(re.search(r"FVector\(-?\d{3,}", hunk_text(TRACTOR)), "no invented world coordinates")

    def test_tractor_beam_rider_is_carried_and_nobody_steers(self):
        move = "\n".join(line for hunk in patcher.parse(diff_of(BEAM_MOVE)) for line in hunk.added)
        self.assertIn("if (ItoSolo::IsHuman(Player) && TractorBeam.ItoCarries(Player))", move)
        self.assertIn("TractorBeam.ItoCatch(Player);", move)
        for token in ("ItoRiderInput", "LeftStickRaw", "RotateTower("):
            self.assertNotIn(token, move + hunk_text(TRACTOR))
        control = "\n".join(line for hunk in patcher.parse(diff_of(BEAM_CONTROL)) for line in hunk.added)
        self.assertIn("if (ItoSolo::IsCompanion(Player) && ItoAssist::ShouldLetGo(Player))", control)
        for rel in (BEAM_MOVE, BEAM_CONTROL, TRACTOR, LASER):
            self.assertEqual(removed(rel), [], rel)

    def test_laser_walls_of_the_beam_plate_step_aside_for_the_human(self):
        wall = patched(LASER)
        self.assertIn("\t\tItoStepAside();", body(wall, "void Tick("))
        self.assertIn("if (ItoKeepAside())\n\t\t\treturn;", body(wall, "void ActivateLaserWall("))
        self.assertIn("bItoSteppedAside = false;", body(wall, "void DeactivateLaserWall("), "a real plate press takes over")
        near = body(wall, "bool ItoHumanNear(")
        self.assertIn('ItoCoop::Simplifies(this, "LaserWall")', near)
        self.assertIn("Game::IsInLoadingScreen()", near)
        step = body(wall, "void ItoStepAside(")
        self.assertLess(step.index("ItoHumanNear(ItoPassReach)"), step.index("!ItoHumanNear(ItoReturnReach)"))
        self.assertIn("ActivateLaserWall();", step, "the original activation brings the walls back")

    def test_pinball_either_human_starts_it_and_the_other_part_is_automatic(self):
        spring = "\n".join(line for hunk in patcher.parse(diff_of(PINBALL + "SpacePinballSpring.as")) for line in hunk.added)
        self.assertIn('ItoCoop::CompanionFor(this, Game::GetCody(), "Pinball", "May takes the exposed spring and launches the ball", false) == May', spring)
        self.assertIn("InteractionComp.StartActivating(May);", spring)
        launch = body(patched(PINBALL + "SpacePinballControlSpringCapability.as"), "bool ItoLaunches(")
        self.assertIn("ItoSolo::IsCompanion(Player)", launch)
        self.assertIn('ItoCoop::Simplifies(TargetSpring, "Pinball")', launch)
        seat = body(patched(PINBALL + "SpacePinball.as"), "void ItoSeatCody(")
        self.assertIn("NetPutCodyInBall();", seat)
        self.assertIn('ItoCoop::HumanOf(this, "Pinball")', seat)
        release = body(patched(PINBALL + "SpacePinballControlSpringCapability.as"), "void ReleaseBall(")
        self.assertIn("TargetSpring == nullptr || (ItoSolo::IsSessionActive() &&", release, "co-op keeps the original release")

    def test_pinball_ball_runs_itself_to_the_receiver_through_the_walls(self):
        ball = patched(PINBALL + "SpacePinball.as")
        self.assertIn('return bControlled && SuccessTrigger != nullptr && ItoCoop::Simplifies(this, "Pinball");', body(ball, "bool ItoAutoRun("))
        self.assertIn("SuccessTrigger.ActorLocation - ActorLocation", body(ball, "float ItoSteer("))
        passing = body(ball, "bool ItoPassThrough(")
        self.assertIn("MoveComp.StartIgnoringActor(Obstacle);", passing, "only the ball ignores the wall; no global collision change")
        self.assertIn("MoveComp.DownHit.Actor == Obstacle", passing, "the floor keeps carrying the ball")
        self.assertIn("MoveComp.StopIgnoringActor(Obstacle);", body(ball, "void ItoClearPassed("))
        control = "\n".join(line for hunk in patcher.parse(diff_of(PINBALL + "SpacePinballControlCapability.as")) for line in hunk.added)
        self.assertNotIn("ItoBallInput", control)
        self.assertNotIn("CanDrive", control, "nobody steers the solo ball")

    def test_pinball_reset_and_release_use_the_original_paths(self):
        ball = patched(PINBALL + "SpacePinball.as")
        self.assertIn("ItoStalledFor < 2.f", body(ball, "bool ItoStalled("))
        self.assertIn('FHazeCrumbDelegate(this, n"Crumb_CrashBall")', ball)
        eject = body(ball, "void ItoEject(")
        self.assertIn("TargetSpring.BallCrashed();", eject)
        self.assertIn("TargetSpring.StartReturningToStart();", eject)
        control = patched(PINBALL + "SpacePinballControlCapability.as")
        self.assertIn("ItoSolo::IsCompanion(Player) && TargetPinball != nullptr && !TargetPinball.bMoving && ItoAssist::ShouldLetGo(Player)",
                      body(control, "EHazeNetworkDeactivation ShouldDeactivate("))
        self.assertIn("if (!ItoCoop::TakeOriginalDeath(Player, TargetPinball, Why))\n\t\t\tKillPlayer(Player);", body(control, "void PinballCrashed("))

    def test_number_platform_never_calls_its_handlers_and_holds_before_counting(self):
        code = "\n".join(line for hunk in patcher.parse(diff_of(NUMBER)) for line in hunk.added)
        for handler in ("PlayerLeftActor(", "PlayerLandedOnActor("):
            self.assertNotIn(handler, code, "a global event of the same name shadows the member")
        text = hunk_text(NUMBER)
        self.assertIn("{\t\t\n\t\tif (bItoHeld)\n\t\t\treturn;\n\t\tAmountOfPlayersOnButton++;", text)
        self.assertIn("{\n\t\tif (bItoHeld)\n\t\t{\n\t\t\tClearPOI();\n\t\t\treturn;\n\t\t}\n\t\tAmountOfPlayersOnButton--;", text)

    def test_automatic_companion_off_keeps_manual_play(self):
        drive = body(source("ItoCoop.as"), "bool CanDrive(")
        self.assertIn("ItoConfig::IsOn(ItoConfig::AutoCompanion) || ItoAssist::IsAssistWindowOpen()", drive)


if __name__ == "__main__":
    unittest.main()
