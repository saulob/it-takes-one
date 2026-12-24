"""Sap and match on Tree mechanisms and rides: orange balls on the boat, lanterns, beetle arena grates, sap weights,
shield wasps and the beetle mount.

Python mirrors follow the script rules; engine behavior is validated manually in game.
"""
import re
import unittest

from helpers import REAL_GAME, ROOT

SCRIPTS = ROOT / "mod" / "Script" / "ItTakesOne"
ORIGINAL = REAL_GAME / "Nuts" / "Script"
TREE = ORIGINAL / "Cake" / "LevelSpecific" / "Tree"
SAP = (SCRIPTS / "ItoSapMatch.as").read_text(encoding="utf-8")
REPORT = (SCRIPTS / "ItoReport.as").read_text(encoding="utf-8")
CAPABILITY = SAP[SAP.index("class UItoSapMatchCapability"):]

MATCH_SPEED = 10000.0
CONFIRM_MARGIN = 0.8
SHOT_INTERVAL = 0.4
MAX_SHOTS = 3
CONSUME_SETTLE = 0.6


def body(text, signature):
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


def best_threat(balls, guarded, reach=7000.0):
    """Mirror of BestThreat: the orange ball or ride wasp nearest the boat or mount."""
    best, chosen = reach, None
    for name, position in balls:
        distance = abs(position - guarded)
        if distance < best:
            best, chosen = distance, name
    return chosen


def lead(position, velocity, distance):
    """Mirror of the AimAt lead on a moving orange ball."""
    return position + velocity * (distance / MATCH_SPEED)


class Shooter:
    """Mirror of Retry: one shot in flight at a time, a miss is logged once, three misses back off."""

    def __init__(self, distance):
        self.flight = distance / MATCH_SPEED
        self.shots, self.logged, self.shot_at, self.logs, self.backoff = 0, 0, -100.0, [], False

    def tick(self, now, can_fire=True):
        if self.backoff:
            return
        if self.shots > 0 and now - self.shot_at < self.flight + CONFIRM_MARGIN:
            return
        if self.shots > self.logged:
            self.logged = self.shots
            self.logs.append(f"impact not confirmed: match {self.shots}")
        if self.shots >= MAX_SHOTS:
            self.backoff = True
            return
        if (now - self.shot_at >= SHOT_INTERVAL or self.shots == 0) and can_fire:
            self.shots += 1
            self.shot_at = now


def consumer_ready(hits, quiet, manual=False):
    """Mirror of BestConsumer: only sap the human put in, and only once the human stopped adding it."""
    return hits > 0 and (manual or quiet >= CONSUME_SETTLE)


def gone(valid, alive, disabled, hit_since_shot):
    """Mirror of ItoSapMatch::Gone."""
    if not valid:
        return "defeated" if hit_since_shot else "unloaded"
    if not alive or (disabled and hit_since_shot):
        return "defeated"
    return "disabled by the level" if disabled else ""


class BoatTests(unittest.TestCase):
    def test_the_ball_nearest_the_boat_goes_first(self):
        self.assertEqual(best_threat([("far", 5000), ("near", 800), ("behind", -1200)], 0), "near")
        self.assertIsNone(best_threat([("out", 9000)], 0))
        threat = body(SAP, "bool BestThreat(")
        self.assertIn("AActor Guarded = Human.GetAttachParentActor();", threat)
        self.assertIn("Guarded = NearestBoat(Human.ActorLocation, BoatReach);", threat)
        self.assertIn('Kinds[Index] != "orange ball" && Kinds[Index] != "ride wasp"', threat)

    def test_orange_balls_are_found_by_class_not_by_team(self):
        enemies = body(SAP, "void Enemies(")
        self.assertIn('AddClass(ATreeWaterLarva::StaticClass(), "orange ball", OutEnemies, OutFamilies);', enemies)
        self.assertIn('AddClass(ATreeBeetleRidingEnemy::StaticClass(), "ride wasp", OutEnemies, OutFamilies);', enemies)
        self.assertIn("return Ball.bCanMove && !Ball.bHasExploded;", body(SAP, "bool IsThreat("), "a ball waiting to respawn is not a target")

    def test_the_shot_leads_a_moving_ball(self):
        self.assertEqual(lead(1000.0, 500.0, 2000.0), 1100.0)
        self.assertIn("OutPoint += Ball.Velocity * (Start.Distance(OutPoint) / ItoSapMatch::MatchSpeed);", body(SAP, "bool AimAt("))

    def test_a_hit_is_confirmed_by_the_balls_own_match_event(self):
        self.assertIn('Response.OnStickyHit.AddUFunction(State, n"ItoOnMatchHit");', body(SAP, "void WatchStrikeHits("))
        strike = body(SAP, "void UpdateStrike(")
        self.assertIn("ItoSapMatch::WasHitSince(State, State.Enemy, State.TaskStart)", strike)
        self.assertIn('Gone == "defeated"', strike)

    @unittest.skipUnless((TREE / "Boat" / "TreeWaterLarva.as").is_file(), "game scripts not installed")
    def test_the_original_ball_explodes_from_one_match(self):
        larva = (TREE / "Boat" / "TreeWaterLarva.as").read_text(encoding="utf-8")
        self.assertIn('MatchHitResponseComponent.OnStickyHit.AddUFunction(this, n"OnMatchHit");', larva)
        self.assertIn("Explode()", body(larva, "void OnMatchHit("))
        enemy = (TREE / "BeetleRiding" / "TreeBeetleRidingEnemy.as").read_text(encoding="utf-8")
        self.assertIn('MatchHitResponseComponent.OnStickyHit.AddUFunction(this, n"OnMatchHit");', enemy)

    def test_the_water_is_never_a_target(self):
        self.assertIn("Cast<ALandscape>(Actor) == nullptr", body(SAP, "bool IsConsumer("))

    def test_a_human_may_on_the_boat_gets_sap_on_the_nearest_ball(self):
        threat = body(CAPABILITY, "AActor BoatThreatToSap(")
        self.assertIn("ItoSapMatch::NearestBoat(Player.ActorLocation, ItoSapMatch::BoatReach) == nullptr", threat)
        self.assertIn("Threat.Mass > 0.f", threat, "a ball already sapped is left to her match")
        self.assertIn("Target = BoatThreatToSap(Family, Point);", body(CAPABILITY, "void WatchMayAim("))


class SeatTests(unittest.TestCase):
    def test_the_companion_never_leaves_the_boat_or_the_mount(self):
        self.assertIn("Companion.GetAttachParentActor() == nullptr && NearestBoat(Companion.ActorLocation, BoatReach) == nullptr",
                      body(SAP, "bool CanReposition("))
        for function in ("void WaitForShield(", "void LostSight(", "void FireSap("):
            text = body(CAPABILITY, function)
            for move in re.finditer(r"ItoCompanionMove::MoveToward\(", text):
                self.assertIn("CanReposition", text[:move.start()], function)
        self.assertIn("May.GetAttachParentActor() == nullptr", body(CAPABILITY, "void FireMatch("), "a seated May is never turned")
        self.assertIn("Cody.GetAttachParentActor() == nullptr", body(CAPABILITY, "void FireSap("))

    def test_riding_is_not_a_blocker_but_other_attachments_are(self):
        blocked = body(SAP, "FString Blocked(")
        self.assertIn("if (Seat != nullptr && !IsRideVehicle(Seat))", blocked)
        self.assertIn("Cast<ATreeBeetleRidingBeetle>(Actor) != nullptr || Cast<ATreeBoat>(Actor) != nullptr", body(SAP, "bool IsRideVehicle("))

    def test_no_switch_and_no_input_from_the_player(self):
        for token in ("ItoControl::", "SwapPlayers", "SetPlayerInput", "ItoSwitch"):
            self.assertNotIn(token, SAP)

    def test_the_mount_keeps_its_roles(self):
        self.assertIn('Family == "ride wasp"', body(CAPABILITY, "bool NeedsSap("), "a ride wasp dies from a match alone")
        tick = body(CAPABILITY, "void TickActive(")
        self.assertIn("if (Player.IsCody())\n\t\t\tWatchCody(State);\n\t\telse\n\t\t\tWatchMayAim(State);", tick, "the human Cody drives, May shoots")


class LanternAndGrateTests(unittest.TestCase):
    def test_may_lights_only_what_the_human_filled_and_stopped_filling(self):
        self.assertTrue(consumer_ready(10, 0.7))
        self.assertTrue(consumer_ready(3, 0.7), "partly filled is lit once Cody stops")
        self.assertFalse(consumer_ready(6, 0.2), "Cody is still filling it")
        self.assertFalse(consumer_ready(0, 99.0), "never by proximity alone")
        self.assertTrue(consumer_ready(1, 0.0, manual=True))
        consumer = body(SAP, "bool BestConsumer(")
        self.assertIn("ConsumedHits(State, Actor) <= 0", consumer)
        self.assertIn("!bManual && ConsumedQuiet(State, Actor) < ConsumeSettleTime", consumer)

    def test_consumed_sap_is_seen_through_the_response_events(self):
        track = body(SAP, "void Track(")
        self.assertIn('USapResponseComponent::Get(Actor).OnSapConsumed.AddUFunction(State, n"ItoOnSapConsumed");', track)
        self.assertIn('UMatchHitResponseComponent::Get(Actor).OnConsumed.AddUFunction(State, n"ItoOnMatchConsumed");', track)
        self.assertIn("State.Bound.Contains(Actor)", track, "bound once per actor")
        lit = body(SAP, "void ItoOnMatchConsumed(")
        self.assertIn("ConsumedHits.Remove(Id);", lit, "a lit lantern starts empty again")
        discover = body(SAP, "void Discover(")
        self.assertIn("Track(State, Wielder.AimTarget.Actor);", discover)
        self.assertIn("AExplosiveGrate::StaticClass()", discover)

    def test_a_human_may_gets_the_lantern_filled(self):
        self.assertIn("return ItoSapMatch::ConsumedHits(State, Target) < ItoSapMatch::ConsumeFull;", body(CAPABILITY, "bool NeedsSap("))
        self.assertIn("ItoSapMatch::MaxConsumeShots", body(CAPABILITY, "void UpdateSap("))
        self.assertIn('Target.Component.HasTag(n"TreeProjectileConsume")', body(CAPABILITY, "bool Sticks("))

    def test_the_grate_waits_for_the_boss(self):
        consumer = body(SAP, "bool BestConsumer(")
        self.assertIn("!bManual && Cast<AExplosiveGrate>(Actor) != nullptr && !BossOverGrate(Actor, Distance / MatchSpeed, Why)", consumer)
        over = body(SAP, "bool BossOverGrate(")
        self.assertIn('Part.GetName() == "ExpolsionReachCollision"', over)
        self.assertIn("Boss.ActorLocation + Boss.GetActorVelocity() * FlightTime", over, "where the boss will be when the match lands")

    @unittest.skipUnless((TREE / "Beetle" / "ExplosiveGrate.as").is_file(), "game scripts not installed")
    def test_the_original_grate_hurts_the_beetle_through_its_damage_path(self):
        self.assertIn("class AExplosiveGrate", (TREE / "Beetle" / "ExplosiveGrate.as").read_text(encoding="utf-8"))
        beetle = (TREE / "Beetle" / "Health" / "BeetleHealthComponent.as").read_text(encoding="utf-8")
        self.assertIn("OnSapExplosionProximity", beetle)
        self.assertIn("void TakeDamage(", beetle, "the Damage Multiplier choke point")

    def test_the_beetle_boss_is_lit_from_the_sap_under_it(self):
        self.assertIn("IsUnderBeetle(Batch, Found[Beetle])", body(SAP, "bool BestIgnition("))
        self.assertIn("Blocker != Target && Blocker != State.Enemy", body(CAPABILITY, "bool HasClearLine("), "the boss standing on its sap is no blocker")


class WeightTests(unittest.TestCase):
    def test_sap_weights_are_never_lit_or_fed_automatically(self):
        self.assertIn("UTreePhysicsComponent::Get(Actor) != nullptr", body(SAP, "bool IsWeight("))
        self.assertIn("if (Response == nullptr || IsWeight(Actor))\n\t\t\treturn false;", body(SAP, "bool IsExplosive("))
        kind = body(SAP, "FString MechanismKind(")
        self.assertLess(kind.index("IsWeight(Actor)"), kind.index("IsExplosive(Actor)"))
        self.assertIn('Family == "sap weight" || Family == "sap mechanism"', body(CAPABILITY, "bool NeedsSap("))
        self.assertIn("else if (Owner != nullptr && IsExplosive(Owner))", body(SAP, "bool BestIgnition("))
        self.assertNotIn("MechanismIgnition", body(CAPABILITY, "void WatchCody("))
        self.assertIn("MechanismIgnition(State, Target)", body(CAPABILITY, "void AssistPuzzle("), "only on the player's request")


class ShieldTests(unittest.TestCase):
    def test_the_shield_wasps_own_rule_decides(self):
        allows = body(SAP, "bool ShieldAllows(")
        self.assertIn("return bMatch ? Shield.IsMatchable() : Shield.IsSappable();", allows)
        self.assertIn("if (!ShieldAllows(Candidate.Enemy, true) && !bManual)", body(SAP, "bool BestIgnition("))
        self.assertIn("WaitForShield(State, true);", body(CAPABILITY, "void UpdateIgnite("))
        self.assertIn("WaitForShield(State, false);", body(CAPABILITY, "void UpdateSap("))
        wait = body(CAPABILITY, "void WaitForShield(")
        self.assertIn("ItoSapMatch::Now() - State.WaitSince < ItoSapMatch::ShieldWait", wait)
        self.assertIn("State.Backoff.Add(", wait)

    @unittest.skipUnless((TREE / "Wasps" / "AIShieldWasp.as").is_file(), "game scripts not installed")
    def test_the_original_rules_exist(self):
        shield = (TREE / "Wasps" / "AIShieldWasp.as").read_text(encoding="utf-8")
        self.assertIn("bool IsMatchable()", shield)
        self.assertIn("bool IsSappable()", shield)


class TelemetryTests(unittest.TestCase):
    def test_a_miss_is_logged_once_per_shot(self):
        shooter = Shooter(3000.0)
        now = 0.0
        while now < 20.0:
            shooter.tick(now, can_fire=int(now * 60) % 7 != 0)
            now += 1.0 / 60.0
        self.assertEqual(shooter.shots, MAX_SHOTS)
        self.assertEqual(len(shooter.logs), MAX_SHOTS, shooter.logs)
        self.assertTrue(shooter.backoff)
        retry = body(CAPABILITY, "bool Retry(")
        self.assertIn("if (State.Shots > State.MissLogged)", retry)
        self.assertIn("State.MissLogged = State.Shots;", retry)

    def test_defeated_unloaded_and_disabled_are_told_apart(self):
        self.assertEqual(gone(False, False, False, True), "defeated")
        self.assertEqual(gone(False, False, False, False), "unloaded")
        self.assertEqual(gone(True, True, True, False), "disabled by the level")
        self.assertEqual(gone(True, True, True, True), "defeated")
        self.assertEqual(gone(True, False, False, False), "defeated")
        self.assertEqual(gone(True, True, False, False), "")
        text = body(SAP, "FString Gone(")
        for token in ('"defeated"', '"unloaded"', '"disabled by the level"'):
            self.assertIn(token, text)

    def test_automatic_companion_off_stops_the_assist_only(self):
        tick = body(CAPABILITY, "void TickActive(")
        self.assertLess(tick.index("!ItoConfig::IsOn(ItoConfig::AutoCompanion)"), tick.index("WatchCody(State);"))
        self.assertIn("State.Mode == EItoAssistMode::Auto && !ItoConfig::IsOn(ItoConfig::AutoCompanion)", body(CAPABILITY, "void UpdateTask("))
        cheats = (SCRIPTS / "ItoCheatsCapability.as").read_text(encoding="utf-8")
        self.assertNotIn("AutoCompanion", cheats)

    def test_reports_carry_the_context(self):
        self.assertIn('Field(Id, "combat_context", ItoSapMatch::Context(Human));', REPORT)
        context = body(SAP, "FString Context(")
        for token in ("riding the beetle mount ", "on the boat ", "orange ball(s) active", "beetle boss ", "sap hit(s)"):
            self.assertIn(token, context)
        self.assertIn("ignition confirmed", body(CAPABILITY, "void UpdateStrike("))


if __name__ == "__main__":
    unittest.main()
