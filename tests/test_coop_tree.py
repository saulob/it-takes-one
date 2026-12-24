"""The Tree solo adaptations: catfish ride, match-only mechanisms (rocket spinners, boat water gates), sap ovens, the
bottle-room save point, the tin-can door and the Damage Multiplier on glider squirrels and wasp spawners.

Python mirrors follow the script rules; patch pins check gates, the original paths and extension-only diffs. Engine behavior
is validated manually in game.
"""
import unittest
from types import SimpleNamespace

import as_subset as subset
from as_subset import Vector
from helpers import REAL_GAME, ROOT, patcher

PATCHES = ROOT / "mod" / "patches"
SCRIPTS = ROOT / "mod" / "Script" / "ItTakesOne"
ORIGINAL = REAL_GAME / "Nuts" / "Script"
TREE = ORIGINAL / "Cake" / "LevelSpecific" / "Tree"
SAP = (SCRIPTS / "ItoSapMatch.as").read_text(encoding="utf-8")
CAPABILITY = SAP[SAP.index("class UItoSapMatchCapability"):]
DOUBLE = (PATCHES / "Vino" / "Interactions" / "DoubleInteractionActor.as.diff").read_text(encoding="utf-8")

CATFISH = "Cake/LevelSpecific/Tree/DarkRoom/FlyingAnimalRide.as"
GLIDER = "Cake/LevelSpecific/Tree/GliderSquirrel/GliderSquirrel.as"
SPAWNER = "Cake/LevelSpecific/Tree/Wasps/Spawning/WaspSpawner.as"
SLIDE = "Cake/LevelSpecific/Tree/Swarm/Encounters/Slide/SwarmSlideDisableCollision.as"
FLAK = "Cake/FlyingMachine/FlyingMachineFlakProjectile.as"
TREE_PATCHES = (CATFISH, GLIDER, SPAWNER, SLIDE, FLAK)
FORBIDDEN = ("StartPath()", "NetSetFullyOpen", "OnFullyOpen.Broadcast", "SaveAtProgressPoint", "ActivateProgressPoint", "StartPathEvent.Broadcast",
             "bCodyIsOnTheAnimal = true", "bMayIsOnTheAnimal = true", "bBothPlayersOnAnimal = true")


def diff_of(rel):
    return (PATCHES / (rel + ".diff")).read_text(encoding="utf-8")


def added(rel):
    return "\n".join(line for hunk in patcher.parse(diff_of(rel)) for line in hunk.added)


def patched(rel):
    text, _ = patcher.decode_script((ORIGINAL / rel).read_bytes())
    return patcher.apply(text, diff_of(rel)).replace("\r\n", "\n")


def body(text, signature):
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


def catfish(phase, human_on, companion_on, riding, companion_riding, near, grounded, since_board, auto=True):
    """Mirror of ItoKeepCompanionAboard: (seat kept, teleport). phase: idle loop (before StartPath) or ride."""
    ride_active = phase == "ride" and riding is not None
    boarding = phase == "idle" and human_on
    companion = (ride_active or boarding) and auto
    if not companion:
        return (ride_active or boarding, False)
    aboard = (companion_riding and near) if ride_active else companion_on
    stands = riding if ride_active else human_on
    return True, not aboard and bool(stands) and grounded and since_board >= 2.0


def glider_health(health, factor):
    """Mirror of the GliderSquirrel.HandleHit patch: the original 1 per hit, plus the scaled extra, never less."""
    extra = max(0, round(1.0 * factor) - 1) if factor > 1 else 0
    return health - 1 - extra


def spawner_health(health, damage, factor):
    scaled = damage * factor if factor > 1 and damage > 0 else damage
    return health - (damage if scaled == damage else scaled)


class PatchTests(unittest.TestCase):
    def test_patches_are_extension_only_gated_and_import_last(self):
        for rel in TREE_PATCHES:
            diff = diff_of(rel)
            self.assertEqual(patcher.is_extension_only(diff), [], rel)
            text = added(rel)
            self.assertTrue(any(gate in text for gate in ("ItoCoop::HumanOf", "ItoCoop::CompanionFor", "ItoCoop::CompanionPartFor", "ItoCoop::HumanCountsForBoth", "ItoDamage::Scale")), rel)
            for token in FORBIDDEN:
                self.assertNotIn(token, text, rel)

    @unittest.skipUnless((TREE / "DarkRoom" / "FlyingAnimalRide.as").is_file(), "game scripts not installed")
    def test_patches_apply_to_the_installed_scripts(self):
        for rel in TREE_PATCHES:
            text = patched(rel)
            imports = [line for line in text.splitlines() if line.startswith("import ")]
            self.assertTrue(imports[-1].startswith("import ItTakesOne."), rel)


class CatfishTests(unittest.TestCase):
    def test_boarding_puts_the_companion_on_the_fish_only_while_the_human_stands_on_it(self):
        self.assertEqual(catfish("idle", True, False, None, False, False, True, 5.0), (True, True))
        self.assertEqual(catfish("idle", True, True, None, False, False, True, 5.0), (True, False), "its own overlap already counts")
        self.assertEqual(catfish("idle", False, False, None, False, False, True, 5.0), (False, False), "the human is not on the fish")
        self.assertEqual(catfish("idle", True, False, None, False, False, False, 5.0), (True, False), "the human is jumping")
        self.assertEqual(catfish("idle", True, False, None, False, False, True, 0.5), (True, False), "one try every 2 s")
        self.assertEqual(catfish("idle", True, False, None, False, False, True, 5.0, auto=False), (True, False))

    def test_during_the_ride_a_fallen_companion_is_put_back_beside_the_riding_human(self):
        self.assertEqual(catfish("ride", True, True, True, True, True, True, 5.0), (True, False))
        self.assertEqual(catfish("ride", True, False, True, False, False, True, 5.0), (True, True))
        self.assertEqual(catfish("ride", True, True, True, True, False, True, 5.0), (True, True), "left far behind")
        self.assertEqual(catfish("ride", False, False, False, False, False, True, 5.0), (True, False), "the human fell: wait for his respawn")
        self.assertEqual(catfish("ride", False, False, None, False, False, True, 5.0), (False, False), "the ride ended: the seat is left")

    def test_the_patch_uses_the_original_overlap_and_start_path(self):
        text = added(CATFISH)
        aboard = body(patched(CATFISH), "void ItoKeepCompanionAboard(")
        self.assertIn('ItoCoop::HumanOf(this, "CatfishRide")', aboard)
        self.assertIn('ItoCoop::CompanionPartFor(this, Human, "CatfishRide"', aboard)
        self.assertIn('ItoCoop::EnterSeat(Companion, this, "catfish rider");', aboard)
        self.assertIn("ItoCoop::LeaveSeat(ItoRider);", aboard)
        self.assertIn("Companion.TeleportActor(Spot, Human.ActorRotation);", aboard)
        self.assertIn("UHazeMovementComponent::Get(Human).IsGrounded()", aboard)
        self.assertIn("bTransitioningToPath && (RidingPlayers.Num() > 0 || FallenPlayers.Num() > 0)", aboard, "PlayersLeaveAnimalRide ends it")
        self.assertIn("Time::GetGameTimeSeconds() - ItoBoardAt < 2.f", aboard)
        self.assertNotIn("KillPlayer", text)
        self.assertNotIn("ApplyViewSizeOverride", text, "the view request is left to the lead")
        tick = body(patched(CATFISH), "void Tick(float DeltaTime)")
        self.assertLess(tick.index("if (CurrentSpline == nullptr)"), tick.index("ItoKeepCompanionAboard();"), "background fish are skipped")
        self.assertLess(tick.index("ItoKeepCompanionAboard();"), tick.index("CheckPlayerFallDeath(RidingPlayers[i], CenterLocation);"))

    @unittest.skipUnless((TREE / "DarkRoom" / "FlyingAnimalRide.as").is_file(), "game scripts not installed")
    def test_the_original_ride_rules_exist(self):
        ride = (TREE / "DarkRoom" / "FlyingAnimalRide.as").read_text(encoding="utf-8")
        self.assertIn("RidingPlayers = Game::GetPlayers();", ride)
        self.assertIn("KillPlayerAndFindCheckpoint(Player);", body(ride, "void CheckFallenPlayerBackOnTop("))
        self.assertIn("bCodyIsOnTheAnimal = false;", body(ride, "void PlayersLeaveAnimalRide("))


class MatchMechanismTests(unittest.TestCase):
    def test_a_match_mechanism_needs_no_sap_and_is_no_enemy_or_consumer(self):
        rule = body(SAP, "bool IsMatchMechanism(")
        for token in ("UMatchHitResponseComponent::Get(Actor)", "IsConsumer(Actor)", "MassOn(Actor) > 0.f", "!FamilyOf(Actor).IsEmpty()",
                      "Cast<ALandscape>(Actor) != nullptr", "Cast<ASapBatch>(Actor) != nullptr", "Cast<AHazePlayerCharacter>(Actor) != nullptr"):
            self.assertIn(token, rule)
        names = body(SAP, "bool IsNamedMatchMechanism(")
        for name in ("Spinner", "RotatingWall", "PotLidLift", "SapLiftCart", "SplinePhysics"):
            self.assertIn(f'"{name}"', names)
        self.assertNotIn('"WaterGate"', names, "a match on the gate itself does nothing: only its spinner opens it")

    def test_human_cody_gets_gates_on_the_boat_and_spinners_when_he_waits(self):
        best = body(SAP, "bool BestMatchMechanism(")
        self.assertIn('NearestMatchMechanism(State, Human, Boat.ActorLocation, BoatGateReach, false, "WaterGate_Spinner")', best)
        self.assertIn("Now() - State.IdleSince >= IdleWait", best)
        watch = body(CAPABILITY, "void WatchCody(")
        self.assertLess(watch.index("BestConsumer"), watch.index("BestMatchMechanism"), "enemies, sap and lanterns come first")
        self.assertIn('ItoSolo::ShouldAdapt(Mechanism.Enemy, "SapMatch")', watch)
        self.assertIn("State.IdleSince = ItoSapMatch::Now();", watch)
        self.assertNotIn("BestMatchMechanism", body(CAPABILITY, "void WatchMayAim("), "a human May shoots her own matches")

    def test_the_match_is_the_crossbows_own_shot_and_repeats_slowly(self):
        strike = body(CAPABILITY, "void StartStrike(")
        self.assertIn("ItoSapMatch::WatchAnyHit(State, Target.Enemy);", strike)
        self.assertIn('Response.OnNonStickyHit.AddUFunction(State, n"ItoOnMatchHit");', body(SAP, "void WatchAnyHit("))
        update = body(CAPABILITY, "void UpdateStrike(")
        self.assertIn("ItoSapMatch::Now() + ItoSapMatch::MechanismRepeat", update)
        self.assertIn("Crossbow.ShootMatch(Data);", body(CAPABILITY, "void FireMatch("))

    def test_assist_puzzle_shoots_the_mechanism_in_view_or_nearest(self):
        assist = body(CAPABILITY, "void AssistPuzzle(")
        self.assertLess(assist.index("MatchMechanismInView(Seen)"), assist.index("ItoSapMatch::BestIgnition(State, Player, Companion(), true, Target)"))
        self.assertIn("ItoSapMatch::NearestMatchMechanism(State, Player, Player.ActorLocation, ItoSapMatch::ManualReach, false, \"\")", assist)
        request = body(CAPABILITY, "void StrikeOnRequest(")
        self.assertIn('ItoSolo::ShouldAdaptOnRequest(Target.Enemy, "SapMatch")', request)
        self.assertIn("EItoAssistMode::Manual", request)
        self.assertIn("ItoSapMatch::IsMatchMechanism(Actor)", body(CAPABILITY, "AActor MatchMechanismInView("))


class OvenTests(unittest.TestCase):
    def test_ovens_count_as_consumers_by_their_bound_consume_events(self):
        consumer = body(SAP, "bool IsConsumer(")
        self.assertIn("ConsumeComponent(Actor) != nullptr || (Sap.OnSapConsumed.IsBound() && Match.OnConsumed.IsBound())", consumer)
        self.assertIn("OutTarget.Aim = StrikeComponent(Actor);", body(SAP, "bool BestConsumer("), "an oven without a tagged part is still aimed at")
        kind = body(SAP, "FString MechanismKind(")
        self.assertLess(kind.index("IsConsumer(Actor)"), kind.index("IsWeight(Actor)"), "an oven also binds OnMassAdded; it is lit like a lantern")

    @unittest.skipUnless((ORIGINAL / "Cake" / "Weapons" / "Sap" / "SapManager.as").is_file(), "game scripts not installed")
    def test_consumed_sap_only_comes_through_the_consume_tag(self):
        manager = (ORIGINAL / "Cake" / "Weapons" / "Sap" / "SapManager.as").read_text(encoding="utf-8")
        self.assertIn('if (Target.Component.HasTag(n"TreeProjectileConsume"))', manager)
        self.assertIn("(ovens, traps in beetle fight, etc.)", manager)


class BottleRoom:
    """RegroupAtProgressPoint as shipped, with a trigger box, a floor and the companion authority faked."""

    def __init__(self, source=SAP, companion_inside=False, floor=True, allowed=True, attached=None, task=0, grounded=True, adapts=True):
        self.moves, self.asked, self.floor, self.allowed = [], [], floor, allowed
        self.inside = {"human": True, "companion": companion_inside}
        world = self

        class Companion:
            ActorLocation = Vector(-4000, 0, 0)

            def GetAttachParentActor(self):
                return attached

            def TeleportActor(self, spot, _rotation):
                world.moves.append(spot)
                self.ActorLocation = spot

            def CleanupCurrentMovementTrail(self):
                pass

        self.human = SimpleNamespace(ActorLocation=Vector(1000, 200, 50), ActorForwardVector=Vector(1, 0, 0), ActorRightVector=Vector(0, 1, 0),
                                     ActorRotation=SimpleNamespace(Yaw=0.0))
        self.companion = Companion()
        trigger = SimpleNamespace(Name=SimpleNamespace(ToString=lambda: subset.Text("BP_ProgressPoint_Bottles_2")),
                                  IsOverlappingActor=lambda who: self.inside["human" if who is self.human else "companion"])
        self.state = SimpleNamespace(RegroupAt=-100.0, RegroupTries=0, Task=task)
        self.scope = {
            "Now": lambda: 12.0, "MaxRegroupTries": 2, "FHitResult": lambda: SimpleNamespace(bBlockingHit=False), "FString": subset.Text,
            "FRotator": lambda *_: None, "APlayerTrigger": SimpleNamespace(StaticClass=lambda: None),
            "Gameplay": SimpleNamespace(GetAllActorsOfClass=lambda _, out: out.Add(trigger)),
            "ItoCoop": SimpleNamespace(CompanionPartFor=lambda *_: self.companion if adapts else None),
            "UHazeMovementComponent": SimpleNamespace(Get=lambda _: SimpleNamespace(IsGrounded=lambda: grounded, StopMovement=lambda: None)),
            "System": SimpleNamespace(LineTraceSingle=self.trace), "ItoAuthority": SimpleNamespace(AllowsCompanionAt=self.allows),
            "ETraceTypeQuery": SimpleNamespace(Visibility=0), "EDrawDebugTrace": SimpleNamespace(**{"None": 0}),
            "ItoLog": SimpleNamespace(MarkTeleport=lambda _: None, Info=lambda *_: None, Location=lambda _: subset.Text("there"), Describe=lambda _: subset.Text("trigger"))}
        text = source.replace("EDrawDebugTrace::None", "0")
        names = subset.Names("ItoSapMatch", {"EItoSapMatchTask::None": "0"})
        self.run, _ = subset.load(text, ["RegroupAtProgressPoint"], names, self.scope)

    def trace(self, _start, _end, _query, _complex, _ignore, _draw, hit, _self):
        hit.bBlockingHit = self.floor

    def allows(self, _who, spot, _refusal):
        self.asked.append(spot)
        return self.allowed

    def tick(self):
        self.run["RegroupAtProgressPoint"](self.state, self.human)
        return self


class CheckpointTests(unittest.TestCase):
    def test_the_companion_joins_the_human_inside_the_bottle_trigger(self):
        room = BottleRoom().tick()
        self.assertEqual(len(room.moves), 1)
        gap = room.moves[0].Distance(room.human.ActorLocation)
        self.assertTrue(0 < gap <= 150, "beside the human and never on the same spot")

    def test_it_never_lands_without_a_floor_or_against_the_authority(self):
        room = BottleRoom(floor=False).tick()
        self.assertEqual((room.moves, room.asked), ([], []))
        refused = BottleRoom(allowed=False).tick()
        self.assertEqual((refused.moves, len(refused.asked)), ([], 1))

    def test_it_leaves_a_companion_that_is_in_place_busy_attached_or_not_adapted(self):
        for case in ({"companion_inside": True}, {"attached": object()}, {"task": 1}, {"grounded": False}, {"adapts": False}):
            with self.subTest(case):
                self.assertEqual(BottleRoom(**case).tick().moves, [])

    def test_a_spot_outside_the_trigger_is_not_retried_forever_and_leaving_the_room_starts_over(self):
        room = BottleRoom()
        for _ in range(5):
            room.tick()
        self.assertEqual(len(room.moves), 2)
        room.inside["human"] = False
        room.tick()
        room.inside["human"] = True
        self.assertEqual(len(room.tick().moves), 3)

    def test_the_cases_catch_the_guards_being_dropped(self):
        blind = SAP.replace("if (!Floor.bBlockingHit || !ItoAuthority::AllowsCompanionAt(", "if (!ItoAuthority::AllowsCompanionAt(")
        self.assertNotEqual(blind, SAP)
        self.assertEqual(len(BottleRoom(blind, floor=False).tick().moves), 1)

    def test_the_save_point_itself_is_never_called(self):
        regroup = body(SAP, "void RegroupAtProgressPoint(")
        for token in ("SaveAtProgressPoint", "ActivateProgressPoint", "OnPlayerEnter.Broadcast"):
            self.assertNotIn(token, regroup, "the trigger's own overlap counts the companion")
        self.assertIn("ItoSapMatch::Now() - State.RegroupAt >= ItoSapMatch::DiscoverInterval", body(CAPABILITY, "void TickActive("))


class TinCanDoorTests(unittest.TestCase):
    @unittest.skipUnless((ORIGINAL / "Vino" / "Interactions" / "DoubleInteractionJumpTo.as").is_file(), "game scripts not installed")
    def test_the_generic_join_reaches_the_ready_events_that_grab_the_handles(self):
        jump = (ORIGINAL / "Vino" / "Interactions" / "DoubleInteractionJumpTo.as").read_text(encoding="utf-8")
        self.assertIn("class ADoubleInteractionJumpTo : ADoubleInteractionActor", jump)
        self.assertIn("StartAnimation(Cast<AHazePlayerCharacter>(Actor));", jump)
        actor = (ORIGINAL / "Vino" / "Interactions" / "DoubleInteractionActor.as").read_text(encoding="utf-8")
        self.assertIn("OnLeftOrRightInteractionReady(UsedInteraction, Player);", body(actor, "void StartAnimation("))
        complete = body(actor, "void CheckForInteractionComplete(")
        self.assertIn("if (bPreventInteractionFromCompleting)", complete, "it only blocks completion, not the ready events")
        self.assertIn("OnInteractionUsed(CompanionInteraction, Companion);", DOUBLE, "the companion takes the other side through the same path")
        door = (TREE / "Approach" / "DoubleHangActor.as").read_text(encoding="utf-8")
        self.assertIn("if(bCodyHanging && bMayHanging)", door)


class DamageTests(unittest.TestCase):
    def test_glider_squirrel_never_loses_less_than_the_original_hit(self):
        for factor in (1, 2, 3, 5, 10, 100):
            self.assertLessEqual(glider_health(7, factor), 6)
        self.assertEqual(glider_health(7, 1), 6)
        self.assertEqual(glider_health(7, 3), 4)
        text = added(GLIDER)
        self.assertIn('FMath::Max(0, FMath::RoundToInt(ItoDamage::Scale(1.f, this, Health, "glider squirrel")) - 1)', text)
        handle = body(patched(GLIDER), "void HandleHit(")
        self.assertLess(handle.index("if (IsDead())"), handle.index("ItoDamage::Scale"), "a dead squirrel is never scaled")
        self.assertLess(handle.index("Health--;"), handle.index("Health -= ItoExtraDamage;"))

    def test_wasp_spawner_applies_the_scaled_damage_once(self):
        self.assertEqual(spawner_health(25.0, 5.0, 1), 20.0)
        self.assertEqual(spawner_health(25.0, 5.0, 3), 10.0)
        take = body(patched(SPAWNER), "void TakeDamage(float Damage)")
        self.assertIn('const float ItoScaled = ItoDamage::Scale(Damage, this, Health, "wasp spawner");', take)
        self.assertIn("if (ItoScaled == Damage)\n\t\t\tHealth -= Damage;\n\t\telse\n\t\t\tHealth -= ItoScaled;", take)
        self.assertEqual(take.count("ItoDamage::Scale("), 1)

    def test_player_damage_is_never_scaled(self):
        for rel in TREE_PATCHES:
            self.assertNotIn("DamagePlayerHealth", added(rel))
            self.assertNotIn("Player", rel)


if __name__ == "__main__":
    unittest.main()


class SwarmSlideTests(unittest.TestCase):
    def test_the_human_leaving_counts_for_both_before_the_original_check(self):
        text = patched(SLIDE)
        leave = body(text, "void LeaveTrigger(")
        call = leave.index("ItoHumanLeavesForBoth(Actor);")
        self.assertLess(leave.index("\t\t\tbHasLeftVolume_Cody = true;"), call)
        self.assertLess(call, leave.index("if(bHasLeftVolume_Cody && bHasLeftVolume_May)"))
        rule = body(text, "void ItoHumanLeavesForBoth(")
        self.assertLess(rule.index('ItoCoop::HumanCountsForBoth(Owner, Player, "SwarmSlide")'), rule.index("bHasLeftVolume_May = true;"))


class SquirrelTurretDamageTests(unittest.TestCase):
    def test_extra_flak_hits_only_for_turrets_and_capped(self):
        text = patched(FLAK)
        trigger = body(text, "void NetTriggerHit(")
        self.assertLess(trigger.index("Hittable.OnHit.Broadcast(this, HitComponent);"), trigger.index("ItoScaleTurretHit(HitActor, Hittable, HitComponent);"))
        rule = body(text, "void ItoScaleTurretHit(")
        for token in ("!ItoSolo::IsSessionActive()", 'Contains("BP_SquirrelTurret")', 'ItoDamage::Scale(1.f, HitActor, -1.f, "squirrel turret")',
                      "FMath::Min(ItoTurretMaxExtraHits,"):
            self.assertIn(token, rule)
        self.assertIn("const int ItoTurretMaxExtraHits = 9;", text)
        for factor, extra in ((1, 0), (2, 1), (5, 4), (100, 9)):
            self.assertEqual(min(9, max(0, round(factor) - 1)), extra)

