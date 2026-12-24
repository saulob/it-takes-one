"""Cooperative vehicles: seats, Hold, turret gunner, plane autopilot, plane fight, beetle driver, crash protection, telemetry.

Python mirrors follow the script rules (target choice, probe steering, gap jumps, lane avoidance, fight decisions, the
fight Damage Multiplier calibration, safe point choice). They show the rules behave as intended; engine behavior is
validated manually in game.
"""
import hashlib
import json
import math
import re
import unittest

from helpers import REAL_GAME, ROOT, patcher
import script_lint

MOD = ROOT / "mod"
SCRIPTS = MOD / "Script" / "ItTakesOne"
PATCHES = MOD / "patches"
ORIGINAL = REAL_GAME / "Nuts" / "Script"
MANIFEST = json.loads((MOD / "manifest.json").read_text(encoding="utf-8"))


def read(name):
    return (SCRIPTS / name).read_text(encoding="utf-8")


FLIGHT = read("ItoFlight.as")
MELEE = read("ItoMelee.as")
MELEE_HEALTH = read("ItoMeleeHealth.as")
BEETLE = read("ItoBeetleDrive.as")
VEHICLES = read("ItoVehicles.as")
HEALTH = read("ItoVehicleHealth.as")
ASSIST = read("ItoVehicleAssist.as")
CONTROL = read("ItoControl.as")
RECALL = read("ItoRecall.as")
COMPANION = read("ItoCompanionCapability.as")
HUD = read("ItoHud.as")
REPORT = read("ItoReport.as")
MENU = read("ItoMenu.as")
VIEW = read("ItoSoloViewCapability.as")

FATAL = "Cake/FlyingMachine/Capabilities/Machine/FlyingMachineFatalImpactCapability.as"
GLIDER = "Cake/FlyingMachine/Glider/Capabilities/GliderImpactCapability.as"
FIGHT_DAMAGE = "Cake/FlyingMachine/Melee/Capability/FlyingMachineMeleeApplyPendingDamageCapability.as"
MOUNT = "Cake/LevelSpecific/Tree/BeetleRiding/TreeBeetleRidingBeetle.as"
BOAT = "Cake/LevelSpecific/Tree/Boat/TreeBoat.as"
BIRD = "Cake/LevelSpecific/Clockwork/Bird/ClockworkBirdFlyingCapability.as"
PLAYER = "Vino/Characters/PlayerCharacter.as"
CRASH_PATCHES = {FATAL: "flying machine", GLIDER: "glider", MOUNT: "beetle mount", BOAT: "boat", BIRD: "clockwork bird"}


def body(text, signature):
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


def const(text, name):
    return float(re.search(rf"const (?:float|int) {name} = (-?[\d.]+)f?;", text).group(1))


def diff_of(rel):
    return (PATCHES / (rel + ".diff")).read_text(encoding="utf-8")


def added(rel):
    return [line.strip() for hunk in patcher.parse(diff_of(rel)) for line in hunk.added]


def patched(rel):
    text, _ = patcher.decode_script((ORIGINAL / rel).read_bytes())
    return patcher.apply(text, diff_of(rel)).replace("\r\n", "\n")


# ---------------------------------------------------------------- mirrors

SCAN_RANGE = const(FLIGHT, "ScanRange")
PATH_WIDTH = const(FLIGHT, "PathWidth")
THREAT_NEAR = const(FLIGHT, "ThreatNear")
SWITCH_MARGIN = const(FLIGHT, "SwitchMargin")


def score(kind, offset, forward=(1.0, 0.0, 0.0)):
    """ItoFlight::Score: kind is threat, straw or mechanism; offset from the plane."""
    distance = math.dist(offset, (0, 0, 0))
    if distance > SCAN_RANGE:
        return -1.0
    ahead = sum(a * b for a, b in zip(offset, forward))
    lateral = math.dist(offset, tuple(f * ahead for f in forward))
    on_path = ahead > 0 and lateral < PATH_WIDTH
    if kind == "threat":
        return distance * 0.5 if ahead > 0 or distance < THREAT_NEAR else -1.0
    if kind == "straw":
        return distance * 0.6 if on_path and distance < SCAN_RANGE * 0.5 else -1.0
    if ahead < distance * 0.3:
        return -1.0
    return distance * 0.6 if on_path else distance


def choose(candidates, current=None):
    """UItoTurretCapability::Choose with its switch hysteresis; candidates: name -> (kind, offset)."""
    best, best_score = None, -1.0
    for name, (kind, offset) in candidates.items():
        value = score(kind, offset)
        if value >= 0 and (best_score < 0 or value < best_score):
            best, best_score = name, value
    if best is None or best == current:
        return current
    if current is not None and current in candidates:
        now = score(*candidates[current])
        if now >= 0 and best_score > now * SWITCH_MARGIN:
            return current
    return best


def probe(clear, course_yaw=0.0, desired_yaw=0.0):
    """UItoAutopilotCapability::Probe on the yaw/pitch grid; clear(yaw, pitch) -> fraction of the look distance."""
    best, best_value = (0.0, 0.0), -100.0
    for yaw in (0.0, -12.0, 12.0, -28.0, 28.0, -48.0, 48.0):
        for pitch in (0.0, -12.0, 12.0, -28.0, 28.0):
            align = math.cos(math.radians(yaw - course_yaw)) * math.cos(math.radians(pitch))
            keep = math.cos(math.radians(yaw - desired_yaw)) * math.cos(math.radians(pitch))
            value = clear(yaw, pitch) * 3.0 + align * 1.5 + keep * 0.3 - abs(yaw) / 90.0 * 0.5 - abs(pitch) / 60.0 * 0.5
            if value > best_value:
                best, best_value = (yaw, pitch), value
    return best


def steer(yaw, pitch):
    return (max(-1.0, min(1.0, yaw / const(FLIGHT, "YawFullInput"))), max(-1.0, min(1.0, pitch / const(FLIGHT, "PitchFullInput"))))


def beetle_jump(grounded, coyote, jumping, gap, auto_jump, jumped_from_this, remaining=None, next_gap=False, next_auto=False, speed=3000.0):
    """UItoBeetleDriveCapability::JumpGaps."""
    if jumping or (not grounded and coyote <= 0):
        return False
    if gap and not auto_jump and not jumped_from_this:
        return True
    if not gap:
        lead = max(const(BEETLE, "MinJumpLead"), speed * const(BEETLE, "JumpLeadSeconds"))
        return next_gap and not next_auto and remaining < lead
    return False


def avoid(offset, hazards):
    """UItoBeetleDriveCapability::AvoidOffset: hazards as (ahead, lateral)."""
    nearest, target, found = const(BEETLE, "LookAhead"), 0.0, False
    for ahead, lateral in hazards:
        if ahead <= 0 or ahead >= nearest or abs(lateral - offset) > const(BEETLE, "ObstacleHalfWidth"):
            continue
        nearest, found = ahead, True
        step = const(BEETLE, "SideStep")
        target = lateral - step if lateral >= offset else lateral + step
    return target if found else 0.0


def fight(distance, opponent_state="Idle", facing_me=True, finish=False, blocked=False, grounded=True, dodge_ready=True, attack_ready=True):
    """UItoMeleeCapability::TickActive decision."""
    if blocked:
        return "wait"
    if not finish and opponent_state == "Attack" and facing_me and distance < const(MELEE, "DodgeReach") and dodge_ready and grounded:
        return "dodge"
    if distance > const(MELEE, "AttackReach"):
        return "approach"
    return "attack" if attack_ready else "hold"


class Calibration:
    """ItoMeleeHealth::ApplyMultiplier with a simulated fight multiplier."""

    def __init__(self, semantics="dealt", level=1.4):
        self.semantics, self.level, self.custom = semantics, level, None
        self.base = self.applied = 0.0
        self.factor, self.mismatches, self.rebases, self.gave_up = 1, 0, 0, False

    def loss(self, pending):
        multiplier = self.custom if self.custom is not None else self.level
        return pending * (multiplier if self.semantics == "dealt" else self.level)

    def use(self, factor):
        self.factor, self.applied, self.mismatches = factor, self.base * factor, 0
        self.custom = self.applied

    def hit(self, factor, pending=10.0):
        lost = self.loss(pending)
        if self.gave_up:
            return lost
        ratio = lost / pending
        tolerance = const(MELEE_HEALTH, "RatioTolerance")
        if self.applied <= 0:
            if factor > 1:
                self.base = ratio
                self.use(factor)
            return lost
        if factor != self.factor:
            self.use(factor)
            return lost
        if abs(ratio - self.applied) <= self.applied * tolerance:
            self.mismatches = 0
            return lost
        if abs(ratio - self.base) > self.base * tolerance and self.rebases < const(MELEE_HEALTH, "MaxRebases"):
            self.rebases += 1
            self.base = ratio
            self.use(factor)
            return lost
        self.mismatches += 1
        if self.mismatches >= const(MELEE_HEALTH, "MaxMismatches"):
            self.custom, self.gave_up = self.base, True
        return lost


def pick_safe(points, now, safe_age):
    """UItoVehicleHealthCapability::PickSafePoint: points as (vehicle, time), chronological."""
    out = None
    for vehicle, time in points:
        if vehicle != "beetle":
            continue
        if out is None or time <= now - safe_age:
            out = (vehicle, time)
    return out


# ---------------------------------------------------------------- tests

class TurretTests(unittest.TestCase):
    def test_near_threats_come_before_obstacles_and_mechanisms(self):
        targets = {"squirrel": ("threat", (5000, 800, 0)), "straw": ("straw", (9000, 200, 0)), "door": ("mechanism", (4000, 3000, 0))}
        self.assertEqual(choose(targets), "squirrel")
        targets["close straw"] = ("straw", (2500, 200, 0))
        self.assertEqual(choose(targets), "close straw", "an obstacle about to hit the plane comes first")

    def test_a_straw_on_the_flight_line_is_shot_but_not_one_off_the_path(self):
        self.assertEqual(choose({"straw": ("straw", (4000, 500, 0))}), "straw")
        self.assertIsNone(choose({"straw": ("straw", (4000, 6000, 0))}))
        self.assertIsNone(choose({"straw": ("straw", (-2000, 0, 0))}), "behind the plane")

    def test_a_threat_behind_is_shot_only_when_close(self):
        self.assertEqual(choose({"squirrel": ("threat", (-3000, 0, 0))}), "squirrel")
        self.assertIsNone(choose({"squirrel": ("threat", (-9000, 0, 0))}))

    def test_the_target_is_kept_until_a_clearly_better_one_appears(self):
        targets = {"a": ("mechanism", (8000, 0, 0)), "b": ("mechanism", (7000, 0, 0))}
        self.assertEqual(choose(targets, current="a"), "a")
        targets["c"] = ("threat", (6000, 0, 0))
        self.assertEqual(choose(targets, current="a"), "c")

    def test_the_original_turret_paths_are_used(self):
        tick = body(FLIGHT, "void TickActive(float DeltaTime)\n\t{\n\t\tAFlyingMachineTurret")
        for token in ("Gunner.TargetAimDirection = Direction;", "Gunner.AutoAimedTarget = UAutoAimTargetComponent::Get(Target);", "Turret.TurretForward",
                      "ItoFlight::FlakSpeed", "LineOfFire(Turret, Machine, Point)"):
            self.assertIn(token, tick)
        self.assertIn("ActionNames::WeaponFire, bFire ? EHazeActionState::Active : EHazeActionState::Inactive", body(FLIGHT, "void SetFire("))
        self.assertIn("ETraceTypeQuery::WeaponTrace", body(FLIGHT, "bool LineOfFire("), "the projectile's own trace channel")
        for forbidden in ("Sap", "Match", "SetHealth", "Health -=", "DestroyActor", "TeleportActor", "SetActorLocation", "View"):
            self.assertNotIn(forbidden, FLIGHT[FLIGHT.index("class UItoTurretCapability"):FLIGHT.index("class UItoAutopilotCapability")], forbidden)

    def test_impacts_and_destructions_are_confirmed(self):
        self.assertIn('Hittable.OnHit.AddUFunction(this, n"ItoOnFlakHit");', body(FLIGHT, "void Watch("))
        self.assertIn("void ItoOnFlakHit(AFlyingMachineFlakProjectile Projectile, UPrimitiveComponent HitComponent)", FLIGHT)
        gone = body(FLIGHT, "bool IsGone(")
        for token in ("IsActorBeingDestroyed()", "IsActorDisabled()", "Squirrel.IsDead()", "Straw.bIsLaunched"):
            self.assertIn(token, gone)
        self.assertIn('ItoVehicleAssist::Count("destroyed");', body(FLIGHT, "void CheckTarget("))
        self.assertIn("NoImpactLimit", body(FLIGHT, "void TickActive(float DeltaTime)\n\t{\n\t\tAFlyingMachineTurret"), "no endless fire without impacts")

    def test_only_the_companion_gunner_with_the_automatic_companion(self):
        can = body(FLIGHT, "bool CanAssist(")
        for token in ("ItoSolo::IsCompanion(Player)", "ItoConfig::IsOn(ItoConfig::AutoCompanion)", "bIsControlledByCutscene", "Game::IsInLoadingScreen()",
                      "ItoVehicles::Seat(Player, Vehicle) == Role"):
            self.assertIn(token, can)
        self.assertIn("ItoFlight::CanAssist(Player, ItoVehicles::Gunner)", FLIGHT)
        self.assertIn('SetFire(false, "assist ended");', body(FLIGHT, "void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)\n\t{\n\t\tSetFire"))


class AutopilotTests(unittest.TestCase):
    def test_open_sky_flies_straight(self):
        self.assertEqual(probe(lambda yaw, pitch: 1.0), (0.0, 0.0))

    def test_a_wall_ahead_is_steered_around_toward_the_open_side(self):
        clear = lambda yaw, pitch: 0.2 if yaw <= 12 else 1.0
        yaw, _ = probe(clear)
        self.assertGreater(yaw, 0.0)
        self.assertEqual(steer(yaw, 0.0)[0] > 0, True, "positive input turns right")

    def test_a_low_ceiling_pushes_the_nose_down(self):
        clear = lambda yaw, pitch: 0.1 if pitch >= 0 else 1.0
        self.assertLess(probe(clear)[1], 0.0)

    def test_the_course_bends_toward_the_next_trigger(self):
        yaw, _ = probe(lambda yaw, pitch: 1.0, course_yaw=30.0)
        self.assertGreater(yaw, 0.0)

    def test_it_writes_the_original_steering_attribute_without_teleport(self):
        pilot = FLIGHT[FLIGHT.index("class UItoAutopilotCapability"):]
        self.assertIn("Machine.SetCapabilityAttributeVector(FlyingMachineAttribute::SteerInput, Steer);", body(pilot, "void TickActive("))
        self.assertIn("default TickGroup = ECapabilityTickGroups::Input;", pilot)
        self.assertGreater(int(re.search(r"TickGroupOrder = (\d+);", pilot).group(1)), 99, "after the original pilot input (order 99)")
        for forbidden in ("SetActorLocation", "TeleportActor", "SetActorEnableCollision", "SetCollisionEnabled", "Checkpoint", "Speed ="):
            self.assertNotIn(forbidden, pilot, forbidden)
        self.assertIn("System::SphereTraceSingle(", body(pilot, "void Probe("))
        self.assertIn("AFlyingMachineTrigger::StaticClass()", body(pilot, "void FindObjective("))
        self.assertIn("FlyingMachineAttribute::SteerInput, FVector::ZeroVector", body(pilot, "void OnDeactivated("))


class FightTests(unittest.TestCase):
    def test_decisions(self):
        self.assertEqual(fight(900), "approach")
        self.assertEqual(fight(200), "attack")
        self.assertEqual(fight(300, opponent_state="Attack"), "dodge")
        self.assertEqual(fight(300, opponent_state="Attack", finish=True), "attack", "the finish is never dodged")
        self.assertEqual(fight(300, opponent_state="Attack", facing_me=False), "attack")
        self.assertEqual(fight(300, opponent_state="Attack", dodge_ready=False), "attack")
        self.assertEqual(fight(200, blocked=True), "wait", "grabbed or thrown: the fight owns the input")

    def test_attacks_and_dodges_use_the_fight_input_paths(self):
        attack = body(MELEE, "void Attack(")
        self.assertIn("Melee.GetFeatureOfClass(ULocomotionFeaturePlaneFightAttack::StaticClass())", attack)
        self.assertIn("Melee.PendingActivationData.ActionType = Action;", attack)
        self.assertIn("EHazeMeleeActionInputType::Punch", attack)
        self.assertIn("EHazeMeleeActionInputType::Kick", attack)
        dodge = body(MELEE, "void Dodge(")
        self.assertIn("UHazeLocomotionFeaturePlaneFightDodge::StaticClass()", dodge)
        self.assertIn("EHazeMeleeActionInputType::Reaction", dodge)
        cap = MELEE[MELEE.index("class UItoMeleeCapability"):]
        self.assertEqual(int(re.search(r"TickGroupOrder = (\d+);", cap).group(1)), 102, "after the fight's action input (101) clears the pending data")
        stick = MELEE[MELEE.index("class UItoMeleeStickCapability"):MELEE.index("class UItoMeleeCapability")]
        self.assertIn("AttributeVectorNames::MovementRaw", stick, "the stick the fight's own stick update reads")
        for forbidden in ("ResetHealth", "SetHealth", "SetCanTakeDamage", "ConsumePendingDamage", "KillPlayer", "DestroyActor", "TeleportActor"):
            self.assertNotIn(forbidden, MELEE, forbidden)

    def test_only_the_companion_fighter(self):
        can = body(MELEE, "bool CanFight(")
        for token in ("ItoSolo::IsCompanion(Player)", "ItoConfig::AutoCompanion", "ItoVehicles::Fighter"):
            self.assertIn(token, can)


class FightHealthTests(unittest.TestCase):
    def test_infinite_health_restores_only_players_after_the_original_hit(self):
        after = body(MELEE_HEALTH, "void AfterDamage(")
        self.assertIn("!ItoSolo::IsSessionActive()", after)
        self.assertIn("Cast<AHazePlayerCharacter>(Owner)", after)
        protect = body(MELEE_HEALTH, "void Protect(")
        self.assertIn("ItoConfig::IsOn(ItoConfig::InfiniteHealth)", protect)
        self.assertIn("Melee.ResetHealth();", protect)
        self.assertNotIn("ResetHealth", body(MELEE_HEALTH, "void NoteHit("), "the opponent's health is never touched")

    @unittest.skipUnless((ORIGINAL / FIGHT_DAMAGE).is_file(), "game scripts not installed")
    def test_the_fight_damage_patch_wraps_the_original_consume(self):
        text = patched(FIGHT_DAMAGE)
        before = text.index("ItoMeleeHealth::BeforeDamage(MeleeComponent)")
        consume = text.index("MeleeComponent.ConsumePendingDamage();")
        after = text.index("ItoMeleeHealth::AfterDamage(Owner, MeleeComponent, HealthBefore);")
        death = text.index("MeleeComponent.GetHealth() <= 0")
        self.assertLess(before, consume)
        self.assertLess(consume, after)
        self.assertLess(after, death, "a restored player never reaches the death state")
        for hunk in patcher.parse(diff_of(FIGHT_DAMAGE)):
            self.assertEqual(hunk.removed, [], "nothing original removed")

    def test_damage_multiplier_follows_the_dealt_damage(self):
        fight = Calibration("dealt", level=1.4)
        first = fight.hit(5)
        self.assertAlmostEqual(first, 14.0, msg="the first hit calibrates and is original")
        self.assertAlmostEqual(fight.hit(5), 70.0)
        self.assertFalse(fight.gave_up)

    def test_damage_multiplier_gives_up_when_the_multiplier_is_not_dealt_damage(self):
        fight = Calibration("received", level=1.4)
        for _ in range(4):
            fight.hit(5)
        self.assertTrue(fight.gave_up)
        self.assertAlmostEqual(fight.custom, 1.4, msg="the original multiplier is put back")

    def test_a_level_multiplier_change_becomes_the_new_base(self):
        fight = Calibration("dealt", level=1.4)
        fight.hit(2)
        fight.hit(2)
        fight.custom = 5.0
        fight.hit(2)
        self.assertAlmostEqual(fight.hit(2), 100.0)

    def test_damage_multiplier_one_is_original(self):
        fight = Calibration("dealt", level=1.4)
        for _ in range(3):
            self.assertAlmostEqual(fight.hit(1), 14.0)
        self.assertIsNone(fight.custom)


class BeetleTests(unittest.TestCase):
    def test_gap_jumps(self):
        self.assertTrue(beetle_jump(True, 0, False, gap=False, auto_jump=False, jumped_from_this=False, remaining=200, next_gap=True))
        self.assertFalse(beetle_jump(True, 0, False, gap=False, auto_jump=False, jumped_from_this=False, remaining=2000, next_gap=True), "not too early")
        self.assertFalse(beetle_jump(True, 0, False, gap=False, auto_jump=False, jumped_from_this=False, remaining=200, next_gap=True, next_auto=True),
                         "the beetle's auto jump handles it")
        self.assertTrue(beetle_jump(False, 0.2, False, gap=True, auto_jump=False, jumped_from_this=False), "late entry within the coyote time")
        self.assertFalse(beetle_jump(False, 0.2, False, gap=True, auto_jump=False, jumped_from_this=True), "one jump per gap")
        self.assertFalse(beetle_jump(False, 0.0, False, gap=False, auto_jump=False, jumped_from_this=False, remaining=100, next_gap=True), "airborne")
        self.assertFalse(beetle_jump(True, 0, True, gap=False, auto_jump=False, jumped_from_this=False, remaining=100, next_gap=True), "already jumping")

    def test_lane_avoidance(self):
        self.assertEqual(avoid(0.0, []), 0.0)
        self.assertLess(avoid(0.0, [(1500.0, 100.0)]), 0.0, "obstacle right of the beetle: pass on the left")
        self.assertGreater(avoid(0.0, [(1500.0, -100.0)]), 0.0)
        self.assertEqual(avoid(0.0, [(1500.0, 2000.0)]), 0.0, "another lane")
        self.assertEqual(avoid(0.0, [(-500.0, 0.0)]), 0.0, "behind")
        self.assertLess(avoid(0.0, [(3000.0, -100.0), (1000.0, 100.0)]), 0.0, "the nearest decides")

    def test_original_beetle_paths(self):
        tick = body(BEETLE, "void TickActive(")
        self.assertIn("Beetle.Turn(FVector(Input, 0.f, 0.f));", tick)
        self.assertIn("Beetle.Jump();", body(BEETLE, "void JumpGaps("))
        self.assertIn("Spline.GetNextSpline(NextOffset, Follower.bForwardDirection)", body(BEETLE, "void JumpGaps("))
        for forbidden in ("SetActorLocation", "TeleportActor", "SetDistanceAndOffset", "Health", "Collision"):
            self.assertNotIn(forbidden, BEETLE, forbidden)
        can = body(BEETLE, "bool CanDrive(")
        for token in ("ItoSolo::IsCompanion(Player)", "ItoConfig::AutoCompanion", "ItoVehicles::Driver", "bIsRunning", "!OutBeetle.bIsDead", "bCanBeControlled"):
            self.assertIn(token, can)

    def test_registered_on_the_players(self):
        text = "\n".join(added(PLAYER))
        for name in ("ItoTurretCapability", "ItoAutopilotCapability", "ItoMeleeStickCapability", "ItoMeleeCapability", "ItoBeetleDriveCapability"):
            self.assertIn(f'AddCapability(n"{name}");', text)


class SeatAndHoldTests(unittest.TestCase):
    def test_seat_roles(self):
        seat = body(VEHICLES, "FString Seat(")
        for token in ("UFlyingMachineMeleePlayerComponent", "GetCurrentTarget(Opponent)", "PilotComp.CurrentMachine.Pilot == Player", "GunnerComp.CurrentTurret",
                      "Riding.bIsOnBeetle", "Player.IsCody() ? Driver : Rider", "UFlyingMachineGliderUserComponent", "BoatComp.ActiveTreeBoat",
                      "UOnWheelBoatComponent"):
            self.assertIn(token, seat)

    def test_a_vehicle_seat_is_never_a_hold(self):
        held = body(CONTROL, "UObject HeldMechanism(")
        self.assertLess(held.index("DoubleInteraction != nullptr"), held.index("ItoVehicles::IsSeated(Player)"), "double interactions keep their Hold")
        self.assertIn("return nullptr;", held)
        self.assertIn("the vehicle adapter takes the role, no Hold task", CONTROL)

    def test_recall_and_follow_never_take_a_character_off_a_vehicle(self):
        self.assertIn("if (ItoVehicles::IsSeated(Companion) && !ItoVehicles::IsSeated(Human))", body(RECALL, "FString Blocker("))
        step = body(COMPANION, "void StepRecall(")
        self.assertLess(step.index("ItoRecall::Seated(Player, Human)"), step.index("ItoRecall::Released("), "a seated companion is never released")
        leave = body(RECALL, "bool LeaveInteraction(")
        self.assertLess(leave.index("ItoVehicles::IsSeated(Player)"), leave.index("ActionNames::Cancel"), "a seat is never cancelled")
        self.assertIn("ItoVehicles::IsSeated(Player) || ItoVehicles::IsSeated(Human)", body(COMPANION, "bool CanReposition("))

    def test_invalid_physical_state_is_not_logged_per_frame(self):
        recover = body(COMPANION, "void Recover(")
        self.assertIn('ItoLog::Limited("companion:invalid", 2.f,', recover, "log 031 hit the event cap with this warning")
        self.assertNotIn('ItoLog::Warning("Companion", "invalid physical state', COMPANION)


class CrashTests(unittest.TestCase):
    def test_prevention_is_off_without_the_cheat_and_in_cutscenes(self):
        prevents = body(HEALTH, "bool PreventsCrash(")
        self.assertTrue(prevents.lstrip("{ \t\n").startswith("if (!IsProtecting() || Vehicle == nullptr)"))
        self.assertIn("bIsControlledByCutscene", prevents, "scripted destructions in cutscenes stay")
        self.assertIn("return true;", prevents)
        self.assertIn("ItoSolo::IsSessionActive() && ItoConfig::IsOn(ItoConfig::InfiniteHealth)", body(HEALTH, "bool IsProtecting("))

    @unittest.skipUnless((ORIGINAL / FATAL).is_file(), "game scripts not installed")
    def test_each_crash_path_asks_first_and_keeps_the_original(self):
        machine = patched(FATAL)
        self.assertIn('&& !ItoVehicleHealth::PreventsCrash(Machine, "flying machine", "head-on collision"))', machine)
        self.assertIn("if (!CanPlayerBeKilled(Game::GetCody()))", machine, "the original god-mode gate stays first")
        glider = patched(GLIDER)
        self.assertEqual(glider.count('if (!ItoVehicleHealth::PreventsCrash(Glider, "glider", "fatal impact"))'), 3)
        self.assertEqual(glider.count("NetTriggerFatalImpact(Result);"), 3, "the fatal path still exists")
        self.assertIn("GliderComp.OnImpact.Broadcast(Result, HitDot);", glider, "a prevented crash still plays the impact and its push back")
        mount = patched(MOUNT)
        for call in ("void CrashInAir(", "void Fall("):
            self.assertIn('ItoVehicleHealth::PreventsCrash(this, "beetle mount"', body(mount, call))
        self.assertNotIn("PreventsCrash", body(mount, "void CrashOnGround("), "health zero is already absorbed")
        boat = patched(BOAT)
        self.assertIn('if (TreeBoatHealth > 0.f && ItoVehicleHealth::PreventsCrash(this, "boat", "crash destroy"))', body(boat, "void DestroyTreeBoat("))
        self.assertIn("OnTreeBoatDestroyed.Broadcast(this);", body(boat, "void DestroyTreeBoat("))

    def test_only_the_players_vehicles_are_protected(self):
        guarded = {entry["path"].split("Nuts/Script/", 1)[1] for entry in MANIFEST["patches"]
                   if "PreventsCrash" in (PATCHES / (entry["path"].split("Nuts/Script/", 1)[1] + ".diff")).read_text(encoding="utf-8")}
        self.assertEqual(guarded, set(CRASH_PATCHES))

    @unittest.skipUnless((ORIGINAL / FATAL).is_file(), "game scripts not installed")
    def test_patches_are_gated_and_pinned(self):
        for rel in list(CRASH_PATCHES) + [FIGHT_DAMAGE]:
            self.assertEqual(script_lint.gate_problems("Nuts/Script/" + rel, diff_of(rel)), [], rel)
            entry = next(e for e in MANIFEST["patches"] if e["path"] == "Nuts/Script/" + rel)
            original = (ORIGINAL / rel).read_bytes()
            self.assertEqual(hashlib.sha256(original).hexdigest(), entry["original_sha256"], rel)
            text, newline = patcher.decode_script(original)
            self.assertEqual(hashlib.sha256(patcher.encode_script(patcher.apply(text, diff_of(rel)), newline)).hexdigest(), entry["patched_sha256"], rel)

    def test_safe_point_is_from_before_the_crash(self):
        age = const(VEHICLES, "SafeAge")
        points = [("beetle", t) for t in (1.0, 1.25, 1.5, 1.75, 2.0, 2.25, 2.5)]
        self.assertEqual(pick_safe(points, now=2.6, safe_age=age), ("beetle", 1.0))
        self.assertEqual(pick_safe(points, now=3.6, safe_age=age), ("beetle", 2.0))
        self.assertEqual(pick_safe([("beetle", 3.5)], now=3.6, safe_age=age), ("beetle", 3.5), "the only point is better than none")
        self.assertIsNone(pick_safe([("boat", 1.0)], now=5.0, safe_age=age))

    def test_recovery_reuses_the_checkpoint_start_and_keeps_progress(self):
        beetle = body(VEHICLES, "void RecoverBeetle(")
        for token in ("Follower.SetDistanceAndOffset(Point.Distance, Point.Offset);", "Beetle.SetActorLocationAndRotation(", "ActivateSplineMovement(Position)"):
            self.assertIn(token, beetle)
        self.assertNotIn("StartBeetleRide", beetle, "the ride is not restarted")
        self.assertNotIn("Checkpoint", body(VEHICLES, "void Recover("))
        record = body(VEHICLES, "void RecordSafePoints(")
        self.assertIn("Follower.Spline.bIsGap", record, "never a point over a gap")
        self.assertIn("!Follower.bIsGrounded", record)
        boat = body(VEHICLES, "void RecoverBoat(")
        self.assertIn("Crew.TeleportActor(Crew.ActorLocation + Shift, Crew.ActorRotation);", boat, "the crew moves with the boat")
        self.assertIn("ItoLog::MarkTeleport(Crew);", boat)


class TelemetryTests(unittest.TestCase):
    def test_fields(self):
        fields = re.findall(r'const FString \w+ = "([^"]+)";', ASSIST[ASSIST.index("namespace ItoVehicleAssist"):])
        for field in ("Vehicle", "Pilot", "Gunner", "Camera", "Autopilot", "Next Objective", "Obstacle", "Target", "Fight", "Attack", "Impact", "Health",
                      "Fight Health", "Assist Failure"):
            self.assertIn(field, fields)

    def test_logged_on_change_only(self):
        setter = body(ASSIST, "void Set(")
        self.assertLess(setter.index("Old == Value"), setter.index("ItoLog::Limited("))

    def test_hud_and_report(self):
        self.assertIn('if (!Vehicle.IsEmpty())\n\t\t\tResult.Add("Vehicle: "', body(HUD, "TArray<FString> BuildLines()"), "vehicle shown only in a vehicle")
        for field in ('Field(Id, "vehicle_assist", ItoVehicleAssist::Report());', 'Field(Id, "vehicle_seats",'):
            self.assertIn(field, REPORT)
        self.assertIn("if (Value(Vehicle).IsEmpty())", body(ASSIST, "void Lines("), "no vehicle lines on foot")

    def test_no_new_menu_options(self):
        rows = MENU.replace("import ItTakesOne.ItoVehicles;", "").replace("ItoVehicles::IsCutscene(", "")
        for word in ("Turret", "Autopilot", "Beetle", "Melee", "Vehicle"):
            self.assertNotIn(word, rows)


if __name__ == "__main__":
    unittest.main()
