"""Rose's Room part B (Goldberg: Train Station, Dino Land, Pirates Ahoy; Circus): solo adaptations.

Python mirrors reproduce the original rules with the solo change (pull sum, balance board physics, wheel angle, dino
seating); patch pins check the gates, the original entry paths and that nothing original is dropped. Runtime behaviour
is tested manually in the game.
"""
import math
import unittest

from helpers import REAL_GAME, ROOT, patcher

import script_lint

PATCHES = ROOT / "mod" / "patches"
GAME_SCRIPT = REAL_GAME / "Nuts" / "Script"
P = "Cake/LevelSpecific/PlayRoom/"
CRANE = P + "GoldBerg/Dino/DinoCrane.as"
SLAM = P + "GoldBerg/HeadButtingDino.as"
CANNON = P + "Circus/Cannon/CannonToShootMarbleActor.as"
CANNON_CAP = P + "Circus/Cannon/CannonCapability.as"
SLING = P + "Circus/SlingShot/SlingShot.as"
MONO = P + "GoldBerg/SlackLineMonoWheel.as"
BOARD_CAP = P + "GoldBerg/SlackLineBalanceBoardCapability.as"
TRAPEZE = P + "Circus/Trapeze/TrapezeActor.as"
LAUNCHER = P + "Circus/Trapeze/Capabilities/TrapezeMarbleCatchLauncherCapability.as"
CATCHER_THROW = P + "Circus/Trapeze/Capabilities/TrapezeCatcherThrowCapability.as"
SWING = P + "Circus/Trapeze/Capabilities/TrapezeSwingCapability.as"
WHEEL = P + "Circus/HamsterWheelActor.as"
WHEEL_CAP = P + "Circus/HamsterWheelCapability.as"
CHIMNEY = P + "GoldBerg/TrainStation/ChimneyTeleporter/ChimneyTeleporter.as"
CANNONBALL = P + "GoldBerg/Pirate/CannonBallDamageableComponent.as"
CART = (P + "GoldBerg/RailCart/RailPumpCart.as", P + "GoldBerg/RailCart/Capabilities/Pump/RailPumpCartPumpCapability.as",
        P + "GoldBerg/RailCart/User/RailPumpCartUserLeaveCapability.as")
CHAPTER = (CRANE, SLAM, CANNON, CANNON_CAP, SLING, MONO, BOARD_CAP, TRAPEZE, LAUNCHER, CATCHER_THROW, SWING, WHEEL, WHEEL_CAP,
           CHIMNEY, CANNONBALL) + CART
FAMILIES = ("DinoMounts", "CircusCannon", "SlingShot", "SlacklineBalance", "TrapezeRelay", "HamsterWheel", "ChimneyTeleporter")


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


class PatchShapeTests(unittest.TestCase):
    def test_every_patch_is_extension_only_and_gated(self):
        for rel in CHAPTER:
            diff = diff_of(rel)
            self.assertEqual(patcher.is_extension_only(diff), [], rel)
            self.assertEqual(script_lint.gate_problems(rel, diff), [], rel)
            self.assertIn("import ItTakesOne.", added(rel), rel)

    @unittest.skipUnless(GAME_SCRIPT.is_dir(), "game scripts not installed")
    def test_patches_apply_and_keep_braces_and_imports(self):
        known = {p.relative_to(REAL_GAME).as_posix() for p in GAME_SCRIPT.rglob("*.as")}
        known |= {f"Nuts/Script/ItTakesOne/{p.name}" for p in (ROOT / "mod" / "Script" / "ItTakesOne").glob("*.as")}
        for rel in CHAPTER:
            original, _ = patcher.decode_script((GAME_SCRIPT / rel).read_bytes())
            patched = patcher.apply(original, diff_of(rel))
            self.assertEqual(script_lint.balance_problems(rel, patched), [], rel)
            self.assertEqual(script_lint.import_problems(f"Nuts/Script/{rel}", patched, known), [], rel)

    @unittest.skipUnless(GAME_SCRIPT.is_dir(), "game scripts not installed")
    def test_api_check_finds_nothing_in_this_chapter(self):
        import api_check
        chapter = tuple(f"Nuts/Script/{rel}" for rel in CHAPTER)
        self.assertEqual([p for p in api_check.check(REAL_GAME) if p.startswith(chapter)], [])

    def test_no_completion_event_kill_or_health_write(self):
        forbidden = ("OnSuccess.Broadcast", "NetShoot(", "OnMarbleFlyingTowardsReceptacle", "TrapezeSectionCleared(", "PuzzleComplete",
                     "KillPlayer", "NetReachedEnd", "SetBikeReachedEnd", "CurrentHealth =", "Health = ", "OnBothPlayersSwingingEvent",
                     "AddPlayerInvulnerability", "BlockCapabilities(n\"CanDie\"")
        for rel in CHAPTER:
            code = added(rel)
            for token in forbidden:
                self.assertNotIn(token, code, f"{rel}: {token}")

    def test_new_members_use_the_ito_prefix(self):
        for rel in CHAPTER:
            for line in added(rel).splitlines():
                stripped = line.strip()
                if stripped.startswith(("void ", "bool ", "float ", "private void ", "AHazePlayerCharacter ", "bool b")) and "(" in stripped \
                        and stripped.endswith((")", ") const")):
                    name = stripped.split("(")[0].split()[-1]
                    self.assertTrue(name.startswith("Ito"), f"{rel}: {name}")


class DinoState:
    """Mirror of the two Dino Land mounts with the solo seating: the level's pen trigger (do-once) or a checkpoint puts a
    player on the slam dino; the crane is ridden through its interaction."""

    def __init__(self, solo=True, auto=True):
        self.solo, self.auto = solo, auto
        self.slam_rider, self.crane_rider = None, None
        self.slam_ever_ridden, self.offered = False, False

    def jump_on_dino(self, player):
        if self.solo and self.slam_rider not in (None, player):
            return False
        self.slam_rider, self.slam_ever_ridden = player, True
        return True

    def ride_crane(self, player, human):
        self.crane_rider = player
        if self.solo and self.auto and player == human and not self.slam_ever_ridden and self.slam_rider is None:
            self.jump_on_dino(other(player))

    def crane_tick(self, human):
        if not self.solo or self.slam_rider != human:
            self.offered = False
            return
        if self.auto and not self.offered and self.crane_rider is None:
            self.offered = True
            self.crane_rider = other(human)


def other(player):
    return "Cody" if player == "May" else "May"


class DinoTests(unittest.TestCase):
    def test_human_on_the_slam_dino_gets_the_companion_on_the_crane_once(self):
        for human in ("May", "Cody"):
            dino = DinoState()
            dino.jump_on_dino(human)
            dino.crane_tick(human)
            self.assertEqual(dino.crane_rider, other(human))
            dino.crane_rider = None
            dino.crane_tick(human)
            self.assertIsNone(dino.crane_rider, "the crane is offered once per mount, a level release is not fought")

    def test_human_on_the_crane_gets_the_companion_on_a_never_ridden_slam_dino(self):
        for human in ("May", "Cody"):
            dino = DinoState()
            dino.ride_crane(human, human)
            self.assertEqual(dino.slam_rider, other(human))
            self.assertFalse(dino.jump_on_dino(human), "the pen trigger later cannot put a second rider on the dino")
            ridden = DinoState()
            ridden.slam_ever_ridden = True
            ridden.ride_crane(human, human)
            self.assertIsNone(ridden.slam_rider, "after platforming the dino is not re-ridden")

    def test_coop_and_auto_companion_off_keep_the_original_rules(self):
        dino = DinoState(solo=False)
        dino.jump_on_dino("May")
        dino.crane_tick("May")
        self.assertIsNone(dino.crane_rider)
        self.assertTrue(dino.jump_on_dino("Cody"))
        off = DinoState(auto=False)
        off.ride_crane("May", "May")
        self.assertIsNone(off.slam_rider)

    def test_crane_patch(self):
        text = hunk_text(CRANE)
        self.assertIn('import void ItoSeatCompanionOnSlamDino(AHazePlayerCharacter Human) from "Cake.LevelSpecific.PlayRoom.GoldBerg.HeadButtingDino";', text)
        self.assertIn("EatOtherPlayerInteraction.Enable(n\"NobodyOnDino\");\n\n\t\tif (ItoSolo::IsHuman(Player))\n\t\t\tItoSeatCompanionOnSlamDino(Player);", text)
        self.assertIn("void Tick(float DeltaTime)\n\t{\n\t\tItoUpdateSoloRider();", text)
        rider = body(text, "void ItoUpdateSoloRider(")
        self.assertIn('ItoCoop::HumanOf(this, "DinoMounts")', rider)
        self.assertIn('Human.IsAnyCapabilityActive(n"RidingHeadbuttingDino")', rider)
        self.assertIn("RideInteraction.IsDisabledForAnyReason(", rider)
        self.assertIn('ItoCoop::CompanionPartFor(this, Human, "DinoMounts"', rider)
        self.assertIn("OnRideInteractionActivated(RideInteraction, Companion);", rider)
        self.assertIn('ItoCoop::EnterSeat(Companion, this, "long-neck dino rider", true);', rider)

    def test_slam_dino_patch(self):
        text = hunk_text(SLAM)
        self.assertIn("void JumpOnDino(AHazePlayerCharacter Player, bool bShouldSnap)\n\t{\n\t\tif (ItoRiderTaken(Player))\n\t\t\treturn;", text)
        taken = body(text, "bool ItoRiderTaken(")
        self.assertIn("ItoSolo::IsSessionActive()", taken)
        self.assertIn('RidingPlayer.IsAnyCapabilityActive(n"RidingHeadbuttingDino")', taken)
        seat = body(text, "void ItoSeatCompanionOnSlamDino(")
        self.assertIn("Dino.bJumpedOn || Dino.RidingPlayer != nullptr", seat)
        self.assertIn('ItoCoop::CompanionPartFor(Dino, Human, "DinoMounts"', seat)
        self.assertIn("Dino.JumpOnDino(Companion, true);", seat)
        self.assertIn("Gameplay::GetAllActorsOfClass(AHeadButtingDino::StaticClass(), Actors);", seat)
        self.assertIn("void Tick(float DeltaTime)\n\t{\n\t\tItoTrackCompanionSeat();", text)
        self.assertIn("ItoCoop::EnterSeat(RidingPlayer, this, \"slam dino rider\", true);", body(text, "void ItoTrackCompanionSeat("))


def cannon_fires(is_human, in_mh, ready, quitting, being_shot, pressed, interacting_is_human, companion):
    """Mirror of UCannonCapability.TickActive + ItoShootForCompanion: the human inside fires through ShootCannon."""
    if not in_mh or not is_human or quitting or being_shot or not pressed:
        return False
    return interacting_is_human and ready and companion


class CannonTests(unittest.TestCase):
    def test_human_inside_fires_only_when_the_cannon_is_ready(self):
        self.assertTrue(cannon_fires(True, True, True, False, False, True, True, True))
        self.assertFalse(cannon_fires(True, True, False, False, False, True, True, True), "enter animation not done")
        self.assertFalse(cannon_fires(True, True, True, True, False, True, True, True), "leaving the cannon")
        self.assertFalse(cannon_fires(True, True, True, False, True, True, True, True), "already flying")
        self.assertFalse(cannon_fires(False, True, True, False, False, True, True, True), "a companion inside never fires itself")
        self.assertFalse(cannon_fires(True, True, True, False, False, True, True, False), "Automatic Companion off")

    def test_patch_uses_the_original_shoot_handler(self):
        text = hunk_text(CANNON)
        shoot = body(text, "void ItoShootForCompanion(")
        self.assertIn("InteractingPlayer != Occupant || !bPlayerReadyToBeShot", shoot)
        self.assertIn('ItoCoop::CompanionPartFor(this, Occupant, "CircusCannon"', shoot)
        self.assertIn("ShootCannon(ShootCannonInteraction, Companion);", shoot)
        cap = hunk_text(CANNON_CAP)
        self.assertIn("CheckIfShouldDeactive();\n\t\tif (ItoSolo::IsHuman(Player) && !bHasQuit)\n\t\t\tCannonComponent.CannonActor.ItoHoldFuse(Player);"
                      "\n\t\tif (ItoSolo::IsHuman(Player) && !bHasQuit && !CannonComponent.bIsBeeingShot", cap)
        self.assertIn("WasActionStarted(ActionNames::InteractionTrigger) || WasActionStarted(ActionNames::WeaponFire)", cap)
        self.assertIn("CannonComponent.CannonActor.ItoShootForCompanion(Player);", cap)
        for code in (added(CANNON), added(CANNON_CAP)):
            self.assertNotIn("SetPlayerBeeingShotByCannon", code)
            self.assertNotIn("OnShootCannon.Broadcast", code)


def pull_amount(left, right):
    """ASlingShotActor.GetPullAmount; the handle goes to the two-player position only above 1.1."""
    return left + right


class SlingShotTests(unittest.TestCase):
    def test_human_pull_counts_for_both_handles(self):
        for pull in (0.6, 0.8, 1.0):
            self.assertGreater(pull_amount(pull, pull), 1.1)
        self.assertLessEqual(pull_amount(1.0, 0.0), 1.1, "one handle alone never reaches the shot position")
        self.assertLessEqual(pull_amount(0.5, 0.5), 1.1, "a weak pull stays weak, as two players pulling weakly")

    def test_patch(self):
        text = hunk_text(SLING)
        self.assertIn("void InteractedLeft(UInteractionComponent Component, AHazePlayerCharacter Player)\n\t{\n\t\tItoSeatCompanion(Player, false);", text)
        self.assertIn("void InteractedRight(UInteractionComponent Component, AHazePlayerCharacter Player)\n\t{\n\t\tItoSeatCompanion(Player, true);", text)
        seat = body(text, "void ItoSeatCompanion(")
        self.assertIn('ItoCoop::CompanionPartFor(this, Player, "SlingShot"', seat)
        self.assertIn("FreeHandle.IsDisabledForAnyReason(", seat)
        self.assertIn("InteractedLeft(InteractionLeft, Companion);", seat)
        self.assertIn("InteractedRight(InteractionRight, Companion);", seat)
        mirror = body(text, "void ItoMirrorPull(")
        self.assertIn('ItoCoop::HumanCountsForBoth(this, Human, "SlingShot")', mirror)
        self.assertIn("RightPlayerMoveDirectionSync.Value = HumanPull;", mirror)
        self.assertIn("LeftPlayerMoveDirectionSync.Value = HumanPull;", mirror)
        self.assertIn("ItoMirrorPull(Direction, Player);\n\t}", text)
        release = body(text, "void ItoReleaseCompanion(")
        self.assertIn('Companion.SetCapabilityActionState(n"ShootMarble", EHazeActionState::Active);', release)


def balance_input(offset, velocity, roll, reached_end):
    """Mirror of USlacklineBalanceBoardCapability.ItoAutoBalanceInput (board axis = actor right)."""
    if reached_end:
        return 1.0
    target = max(-0.6, min(0.6, offset * 0.005 + velocity * 0.1))
    return max(-1.0, min(1.0, (roll - target) * 5.0))


def run_board(fps, offset=0.0, velocity=0.0, roll=0.0, roll_velocity=0.0, end_at=None, seconds=15.0):
    """Mirror of ASlackLineBalanceBoard.CalcRollAlpha + SetBallLocation + CalcBallOffsetFromCenter (RandomRollVelocity is
    never set, so there is no drift); returns 'held', 'fail' or 'success'."""
    dt, t = 1.0 / fps, 0.0
    while t < seconds:
        reached = end_at is not None and t >= end_at
        desired = balance_input(offset, velocity, roll, reached)
        if abs(desired) < 0.2:
            roll_velocity += (0.0 - roll_velocity) * dt * 10.0
        else:
            roll_velocity += dt * desired * 0.15
        roll = max(-1.0, min(1.0, roll - roll_velocity))
        if roll in (1.0, -1.0):
            roll_velocity = 0.0
        velocity = (velocity - roll * 6.0 * dt) * math.pow(0.5, dt)
        offset += velocity
        t += dt
        if abs(offset) > 180.0:
            return "success" if offset > 0 and reached else "fail"
    return "held"


class BalanceBoardTests(unittest.TestCase):
    DISTURBANCES = [(0, 0, 0, 0), (100, 0, 0, 0), (-120, 0, 0, 0), (0, 3, 0, 0), (0, -3, 0, 0), (50, 1, 0.3, 0.01),
                    (-50, -1, -0.4, -0.01), (0, 0, 0.6, 0.02)]

    def test_companion_keeps_the_marble_on_the_board_at_any_frame_rate(self):
        for fps in (30, 60, 120, 144):
            for case in self.DISTURBANCES:
                self.assertEqual(run_board(fps, *case), "held", (fps, case))

    def test_companion_tips_right_only_after_the_end(self):
        for fps in (30, 60, 144):
            self.assertEqual(run_board(fps, end_at=1.0), "success", fps)
            self.assertEqual(run_board(fps, end_at=None), "held", fps)

    def test_without_input_the_board_does_not_drift(self):
        self.assertEqual(balance_input(0.0, 0.0, 0.0, False), 0.0)

    def test_patch(self):
        mono = hunk_text(MONO)
        self.assertIn("MonowheelMeshComponent.AddLocomotionAsset(MonowheelLocomotionStateMachineAsset, this);\n\t\tItoSeatCompanionOnBoard(Player);", mono)
        seat = body(mono, "void ItoSeatCompanionOnBoard(")
        self.assertIn('ItoCoop::CompanionPartFor(this, Rider, "SlacklineBalance"', seat)
        self.assertIn("OnBalancingInteraction(BalancingInteraction, Companion);", seat)
        self.assertIn('ItoCoop::EnterSeat(Companion, Rider, "balance board", true);', seat)
        cap = hunk_text(BOARD_CAP)
        self.assertIn("BalanceBoard.SetBalanceInput(MoveInput);\n\t\tItoAutoBalance();", cap)
        auto = body(cap, "void ItoAutoBalance(")
        self.assertIn("ItoSolo::IsCompanion(Player)", auto)
        self.assertIn('ItoCoop::CompanionPartFor(MonoWheel, Player.OtherPlayer, "SlacklineBalance"', auto)
        controller = body(cap, "float ItoAutoBalanceInput(")
        self.assertIn("Offset * 0.005f + BalanceBoard.BallVelocity * 0.1f, -0.6f, 0.6f", controller)
        self.assertIn("(BalanceBoard.RollAlpha - TargetRoll) * 5.f", controller)
        self.assertIn("BallAxis.DotProduct(BalanceBoard.ActorRightVector) >= 0.f ? 1.f : -1.f", controller)


def auto_catch(companion, swinging, has_marble, just_threw, just_caught, catching, catch_due, catchable, other_has):
    """Mirror of ItoAutoCatch: the launcher's TickActive condition without the button press; catch_due is ItoCircus::CatchDue."""
    if not companion or just_caught or catching or other_has:
        return False
    return swinging and not has_marble and not just_threw and catch_due and catchable


class TrapezeTests(unittest.TestCase):
    def test_companion_catches_only_inside_the_original_gate(self):
        self.assertTrue(auto_catch(True, True, False, False, False, False, True, True, False))
        self.assertFalse(auto_catch(True, True, False, False, False, False, False, True, False), "not approaching inside the catch window")
        self.assertFalse(auto_catch(True, True, False, False, False, False, True, False, False), "marble not catchable")
        self.assertFalse(auto_catch(True, True, True, False, False, False, True, True, False), "already holding")
        self.assertFalse(auto_catch(False, True, False, False, False, False, True, True, False), "the human presses the button")

    def test_patch(self):
        actor = hunk_text(TRAPEZE)
        self.assertIn("void Tick(float DeltaSeconds)\n\t{\n\t\tItoTick();", actor)
        tick = body(actor, "void ItoTick()")
        self.assertIn("bIsCatchingEnd || OtherTrapeze == nullptr || Marble == nullptr", tick)
        self.assertIn('ItoCoop::CompanionPartFor(this, Human, "TrapezeRelay"', tick)
        self.assertIn("ItoSeatCompanion(Companion, OtherTrapeze);", tick)
        seat = body(actor, "void ItoSeatCompanion(")
        self.assertIn("ItoSeatBlock(Trapeze, Mount, Companion)", seat)
        self.assertIn("UInteractionComponent Mount = ItoHolds(Companion) ? Trapeze.PickupInteractionComponent : Trapeze.InteractionComponent;", seat)
        self.assertIn("Mount.StartActivating(Companion);", seat)
        self.assertIn("Trapeze.OnPlayerInteractionStarted(Mount, Companion);", seat)
        launcher = hunk_text(LAUNCHER)
        catch = body(launcher, "void ItoAutoCatch(")
        self.assertIn("ItoCircus::CatchDue(Marble.IsAirborne(), Marble.IsFlyingTowardsDispenser(), Marble.IsPickedUp()", catch)
        self.assertIn("!Marble.CanBePickedUpFromTrapeze()", catch)
        self.assertIn("TrapezeComponent.bStartCatching = true;", catch)
        throw = hunk_text(CATCHER_THROW)
        self.assertIn("else if (ItoAutoThrow())\n\t\t{\n\t\t\tStartThrowAnimation(true);", throw)
        self.assertIn("TrapezeComponent.DispenserIsWithinThrowRange()", body(throw, "bool ItoAutoThrow("))
        swing = hunk_text(SWING)
        self.assertIn("SwingForceMagnitudeSyncComponent.Value = GetNormalCameraTrapezeInput();\n\t\tItoCompanionSwing();", swing)
        self.assertIn("if (ItoHumanLeftTrapezes())\n\t\t\treturn EHazeNetworkDeactivation::DeactivateFromControl;", swing)
        self.assertIn("bool ItoHumanLeftTrapezes() const", swing)


def wheel_angle(angle, speed, occupied, dt, seconds, held=False):
    """Mirror of AHamsterWheelActor.Tick: an occupied wheel with no input keeps its angle; an empty one turns to 90
    unless the solo hold keeps it."""
    for _ in range(int(seconds / dt)):
        if occupied:
            angle = max(38.0, min(180.0, angle + speed * dt))
            speed += (0.0 - speed) * dt * 2.0
        elif not held:
            angle = max(38.0, min(180.0, angle + (90.0 - angle) * dt * 0.25))
    return angle


class HamsterWheelTests(unittest.TestCase):
    def test_an_empty_solo_wheel_keeps_the_human_angle_without_the_companion(self):
        self.assertAlmostEqual(wheel_angle(170.0, 0.0, False, 1 / 60, 120.0, held=True), 170.0)
        self.assertLess(wheel_angle(170.0, 0.0, False, 1 / 60, 30.0), 100.0, "co-op: the empty wheel still turns back")

    def test_patch(self):
        actor = hunk_text(WHEEL)
        self.assertIn("else if (ItoHoldsAngle())\n\t\t{\n\t\t\tUpdateWheelBlueprint(DeltaTime);\n\t\t}\n\t\telse\n\t\t{\n\t\t\tRotateWheelToUpposition(DeltaTime);", actor)
        hold = body(actor, "bool ItoHoldsAngle(")
        self.assertIn('HasBeenInteractedOnce && ItoCoop::Simplifies(this, "HamsterWheel")', hold)
        for gone in ("ItoCompanionTakesWheel", "CompanionFor", "EnterSeat", "OnInteracted(HamsterWheelInteraction, Companion)"):
            self.assertNotIn(gone, added(WHEEL), "the companion takes the other wheel, never the human's")
        self.assertIn("Other.OnInteracted(Other.HamsterWheelInteraction, Companion);", added(WHEEL))
        cap = hunk_text(WHEEL_CAP)
        self.assertIn("if (ItoHumanMovedOn() || (ItoSolo::IsCompanion(Player) && CurrentWheel != nullptr && CurrentWheel.ItoCompanionLeaves(Player)))"
                      "\n\t\t    return EHazeNetworkDeactivation::DeactivateFromControl;", cap)
        self.assertIn("> 6000.f", body(cap, "bool ItoHumanMovedOn() const"))


class ChimneyAndDamageTests(unittest.TestCase):
    def test_chimney_sends_the_companion_to_the_original_exit(self):
        text = hunk_text(CHIMNEY)
        self.assertIn("LinkedChimney.OpenForPlayer();\n\t\tItoQueueCompanion(Player);", text)
        queue = body(text, "void ItoQueueCompanion(")
        self.assertIn('ItoCoop::CompanionPartFor(this, Player, "ChimneyTeleporter"', queue)
        self.assertIn("ItoCoop::SeatOf(Companion, Seat).IsEmpty()", queue)
        teleport = body(text, "void ItoTeleportCompanion(")
        self.assertIn("Companion.TeleportActor(TeleportPosition.ActorLocation, TeleportPosition.ActorRotation);", teleport)
        self.assertIn("UFUNCTION()\n\tvoid ItoTeleportCompanion()", text)

    def test_only_player_cannonballs_are_multiplied(self):
        text = hunk_text(CANNONBALL)
        self.assertIn("if (ItoFinalDamage == DamageAmount)\n\t\t\tCurrentHealth -= DamageAmount;\n\t\telse\n\t\t\tCurrentHealth -= ItoFinalDamage;", text)
        scale = body(text, "float ItoScaledDamage(")
        self.assertIn("PlayerGivingDamage == nullptr || !ItoSolo::IsSessionActive()", scale)
        self.assertIn('ItoDamage::Scale(DamageAmount, Owner, CurrentHealth, "Cannonball")', scale)


class FamilyTests(unittest.TestCase):
    def test_families_are_named_consistently(self):
        code = "\n".join(added(rel) for rel in CHAPTER)
        for family in FAMILIES:
            self.assertIn(f'"{family}"', code, family)


if __name__ == "__main__":
    unittest.main()
