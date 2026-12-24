"""Snow Globe solo adaptations: wrench, double pull (shared Vino), ski lift, cable car, moving ice, bobsled, magnet ice walls,
door lock, counterweight, Magnet Hold-on-switch and companion hazards. Python mirrors reproduce the original two-player rules
with the solo change; patch pins check gates, the original paths and extension-only diffs. Engine behavior is tested manually.
"""
import math
import unittest

from helpers import REAL_GAME, ROOT, patcher
import script_lint

PATCHES = ROOT / "mod" / "patches"
SG = "Cake/LevelSpecific/SnowGlobe/"
WRENCH = SG + "Swimming/UnderwaterMechanics/Wrench/MagneticWrenchActor.as"
NUT = SG + "Swimming/UnderwaterMechanics/Wrench/MagneticWrenchNutAttachCapability.as"
PULL = "Vino/DoublePull/DoublePullComponent.as"
PULL_INPUT = "Vino/DoublePull/PlayerDoublePullSplineCapability.as"
REQUIRE = SG + "WindWalk/WindWalkDoublePullRequireTriggerCapability.as"
START = SG + "WindWalk/DoublePull/WindWalkDoublePullStartTrigger.as"
SKILIFT = SG + "SkiLift/PlayerSkiLiftBarInteractionCapability.as"
CABLECAR = SG + "Village/CableCar.as"
MOVINGICE = SG + "Mountain/MovingIce.as"
SLED = SG + "Boatsled/Boatsled.as"
MPA = SG + "Magnetic/PlayerAttraction/Capabilities/MagneticPlayerAttractionCapability.as"
DOORLOCK = SG + "Magnetic/TownDoorLock/TownDoorLock.as"
DELIVERY = SG + "PackageDelivery/PackageDeliveryInteraction.as"
CONTROLLER = SG + "Magnetic/PlayerMagnetControllerCapability.as"
GENERIC = SG + "Magnetic/PlayerGenericMagnetCapability.as"
CANNON = SG + "Magnetic/SnowCannon/SnowCannonActor.as"
WIND = SG + "WindWalk/WindWalkComponent.as"
FISH = SG + "Swimming/AI/AnglerFish/Behaviours/FishBehaviourComponent.as"
SLIDE = SG + "Magnetic/SnowCannon/MagneticSnowCannonIceSlideCapability.as"
SAW = "Vino/LevelSpecific/Snowglobe/SnowGlobeForestSawTree.as"
ALL = (WRENCH, NUT, PULL, PULL_INPUT, REQUIRE, START, SKILIFT, CABLECAR, MOVINGICE, SLED, MPA, DOORLOCK, DELIVERY, CONTROLLER,
       GENERIC, CANNON, WIND, FISH, SLIDE, SAW)
MODULE = ROOT / "mod" / "Script" / "ItTakesOne" / "ItoSnowGlobe.as"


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


class PatchHygieneTests(unittest.TestCase):
    def test_every_patch_is_extension_only_and_gated(self):
        for rel in ALL:
            self.assertEqual(patcher.is_extension_only(diff_of(rel)), [], rel)
            self.assertEqual(script_lint.gate_problems(rel, diff_of(rel)), [], rel)

    @unittest.skipUnless((REAL_GAME / "Nuts" / "Script").is_dir(), "game scripts not installed")
    def test_every_patch_applies_to_the_original(self):
        for rel in ALL:
            original, _ = patcher.decode_script((REAL_GAME / "Nuts" / "Script" / rel).read_bytes())
            patched = patcher.apply(original, diff_of(rel))
            self.assertIn("ItTakesOne.", patched, rel)

    def test_no_completion_shortcuts_or_health_writes(self):
        forbidden = ("OnUnlocked.Broadcast", "CompletedDoublePull", "OnCompleteDoublePull", "OnBothPlayersStoppedSledding",
                     "LeaveBothPlayersStoppedCrumb", "OnSkiLiftExitEvent", "StartCableCar", "StartMoving", ".Break(",
                     "NetSmashBreakableObstacle", "KillPlayer", "Health", "CompleteScrew", "CompletedGift")
        for rel in ALL:
            code = script_lint.strip_code(added(rel))
            for token in forbidden:
                self.assertNotIn(token, code, f"{rel}: {token}")


def nut_acceleration(red, blue, solo, both=40.0, single=0.0):
    """Mirror of ApplyNutRotationSpeedForMagnet over both ends: each influenced end adds its torque sign times the rate."""
    one_end = solo and (red != 0) != (blue != 0)
    rate = both if (red != 0 and blue != 0) or one_end else single
    if one_end:
        rate *= 2.0
    return sum((1 if t > 0 else -1 if t < 0 else 0) * rate for t in (red, blue))


class WrenchTests(unittest.TestCase):
    def test_one_human_end_turns_the_nut_like_two_players(self):
        self.assertEqual(nut_acceleration(1, 0, solo=True), nut_acceleration(1, 1, solo=False))
        self.assertEqual(nut_acceleration(0, 1, solo=True), 80.0)
        self.assertEqual(nut_acceleration(1, 0, solo=False), 0.0)
        self.assertEqual(nut_acceleration(1, 1, solo=True), 80.0)
        self.assertEqual(nut_acceleration(-1, 0, solo=True), -80.0)

    def test_patch(self):
        text = hunk_text(WRENCH)
        self.assertIn("bool AreBothPlayersActive()\n\t{\n\t\tif (ItoOneEndCountsForBoth())\n\t\t\treturn true;\n\t\treturn\n", text)
        rule = body(text, "bool ItoOneEndCountsForBoth(")
        self.assertIn("(RedMagnet.GetInfluencerNum() > 0) == (BlueMagnet.GetInfluencerNum() > 0)", rule)
        self.assertIn('ItoCoop::HumanCountsForBoth(this, Human, "MagneticWrench")', rule)
        self.assertIn("Settings.AttachAcceleration_Single;\n\t\tif (ItoSolo::IsSessionActive() && Wrench.ItoOneEndCountsForBoth())\n"
                      "\t\t\tAcceleration *= 2.f;\n\t\tNutRotationSpeed += TorqueDirection * Acceleration * DeltaTime;", hunk_text(NUT))


def pull_activates(inputs, interacting):
    """Mirror of UDoublePullSplineCapability.ShouldActivate: both players in and both inputs valid."""
    return all(interacting.values()) and all(abs(v) >= 0.5 for v in inputs.values())


class DoublePullTests(unittest.TestCase):
    def test_the_human_input_drives_both_handles(self):
        inputs, interacting = {"May": 1.0, "Cody": 0.0}, {"May": True, "Cody": False}
        self.assertFalse(pull_activates(inputs, interacting))
        interacting["Cody"] = True
        inputs["Cody"] = inputs["May"]
        self.assertTrue(pull_activates(inputs, interacting))
        inputs["May"] = inputs["Cody"] = 0.0
        self.assertFalse(pull_activates(inputs, interacting))

    def test_companion_enters_through_the_original_entry(self):
        text = hunk_text(PULL)
        self.assertIn("LockPlayerIntoTrigger(Trigger, Player);\n\t\tItoPullWithHuman(Trigger, Player, false);", text)
        self.assertIn("OnBothPlayersEnteredDoublePull.Broadcast();\n\t\tItoPullWithHuman(Trigger, Player, true);", text)
        enter = body(text, "private void ItoPullWithHuman(")
        self.assertIn('ItoCoop::CompanionPartFor(Owner, Player, "DoublePull"', enter)
        self.assertIn("EnterDoublePull(Other, Companion);", enter)
        self.assertIn("LockPlayerIntoTrigger(Other, Companion);", enter)
        self.assertIn('ItoCoop::EnterSeat(Companion, Owner, "double pull");', enter)
        self.assertNotIn("OnBothPlayersEnteredDoublePull", enter)
        cancel = body(text, "private void ItoCancelWithHuman(")
        self.assertIn("PerformCancel(Player.OtherPlayer);", cancel)
        self.assertIn("ItoCoop::LeaveSeat(Player);", text)

    def test_companion_input_mirrors_the_human(self):
        text = hunk_text(PULL_INPUT)
        self.assertIn("if (ItoSolo::IsCompanion(Player))\n\t\t\t\tItoUseHumanPull(DoublePull, MovementDirection);\n"
                      "\t\t\tDoublePull.SetPlayerInputDirection(Player, MovementDirection);", text)
        mirror = body(text, "void ItoUseHumanPull(")
        self.assertIn('ItoCoop::HumanCountsForBoth(DoublePull.Owner, Human, "DoublePull")', mirror)
        self.assertIn("Direction = DoublePull.PullState[Human].SyncPullInput.Value;", mirror)

    def test_wind_walk_magnet_and_start_zone_follow_the_real_state(self):
        text = hunk_text(REQUIRE)
        self.assertIn("if(ItoHumanHoldsMagnet())\n\t\t\treturn EHazeNetworkActivation::DontActivate;\n\t\tif(IsActioning(ActionNames::PrimaryLevelAbility))", text)
        self.assertIn("if(ItoHumanHoldsMagnet())\n\t\t\treturn EHazeNetworkDeactivation::DeactivateFromControl;\n\t\tif(IsActioning(WindWalkTags::MagnetActivated))", text)
        holds = body(text, "bool ItoHumanHoldsMagnet()")
        self.assertIn("ItoSolo::IsCompanion(PlayerOwner)", holds)
        self.assertIn("Human.IsAnyCapabilityActive(WindWalkTags::WindWalkDoublePullRequireTrigger)", holds)
        start = hunk_text(START)
        recheck = body(start, "void ItoOnEnterDoublePull(")
        self.assertIn("DoublePullComponent.AreBothPlayersInteracting()", recheck)
        self.assertIn("OnPlayersEntered();", recheck)
        self.assertNotIn("bIsInStartZone = true", added(START))


class BothPressTests(unittest.TestCase):
    def test_ski_lift_bar_is_held_by_the_companion_with_the_human_as_fallback(self):
        interacting = {"May"}
        self.assertFalse({"May", "Cody"} <= interacting)
        interacting.add("Cody")
        self.assertTrue({"May", "Cody"} <= interacting)
        text = hunk_text(SKILIFT)
        self.assertIn("if(!ItoAnswersPartner())\n\t\tif(!IsActioning(ActionNames::InteractionTrigger))", text)
        answers = body(text, "bool ItoAnswersPartner(")
        self.assertIn("ItoCoop::CanDrive(PlayerOwner, ", answers)
        self.assertIn('PlayerOwner.OtherPlayer.IsAnyCapabilityActive(n"SnowglobeSkiLiftBarInteraction")', answers)
        alone = body(text, "bool ItoHoldsAlone(")
        self.assertLess(alone.index("SkiLift.BothPlayersAreInteracting()"), alone.index("ItoCoop::HumanCountsForBoth("))
        self.assertIn("ActiveDuration < TargetTimestamp - HoldDuration + ItoPartnerGrace", alone)
        self.assertIn("if (ItoHoldsAlone())\n\t\t\t\t\tSkiLift.StartInteracting(PlayerOwner.OtherPlayer.Player);", text)
        self.assertIn("SkiLift.StopInteracting(PlayerOwner.OtherPlayer.Player);", text)

    def test_cable_car_and_moving_ice(self):
        self.assertIn('if ((bCodyOverlaps && bMayOverlaps) || (Overlapped && ItoCoop::HumanCountsForBoth(this, Player, "CableCar")))', hunk_text(CABLECAR))
        self.assertIn('|| ItoCoop::HumanCountsForBoth(this, Player, "MovingIce"))', hunk_text(MOVINGICE))


class BobsledTests(unittest.TestCase):
    def test_companion_boards_the_other_sled_through_its_interaction(self):
        text = hunk_text(SLED)
        self.assertIn("OnBoatsledInteractionStarted.Broadcast();\n\t\tItoSeatCompanion(PlayerCharacter);", text)
        seat = body(text, "void ItoSeatCompanion(")
        self.assertIn('ItoCoop::EnterSeat(PlayerCharacter, this, "bobsled", true);', seat)
        self.assertIn('ItoCoop::CompanionPartFor(this, PlayerCharacter, "Bobsled"', seat)
        self.assertIn("OtherBoatsled.PlayerCanInteract(OtherBoatsled.InteractionComponent, Companion)", seat)
        self.assertIn("OtherBoatsled.InteractionComponent.StartActivating(Companion);", seat)


class IceWallTests(unittest.TestCase):
    def test_human_perched_on_the_wall_marks_both_ready_then_the_original_smash_runs(self):
        text = hunk_text(MPA)
        self.assertIn("if(ItoSmashesAlone())\n\t\t{\n\t\t\tMagneticPlayerAttraction.bIsReadyToSmashBreakable = true;\n"
                      "\t\t\tOtherPlayerMagneticPlayerAttraction.bIsReadyToSmashBreakable = true;\n\t\t}\n"
                      "\t\tif(MagneticPlayerAttraction.bIsReadyToSmashBreakable && OtherPlayerMagneticPlayerAttraction.bIsReadyToSmashBreakable)\n"
                      "\t\t{\n\t\t\tMagneticPlayerAttraction.NetSmashBreakableObstacle(", text)
        alone = body(text, "bool ItoSmashesAlone(")
        self.assertIn("MagneticPlayerAttraction.IsPerchingOnObstacle()", alone)
        self.assertIn('"MagnetIceWall"', alone)


def door_unlocks(frames, solo, dt=0.25):
    """Mirror of ATownDoorLock.Tick with the solo latch: frames list (red aligned, blue aligned) per tick."""
    latched, timer = {"red": False, "blue": False}, 0.0
    for red, blue in frames:
        if solo:
            latched["red"] |= red
            latched["blue"] |= blue
            red, blue = red or latched["red"], blue or latched["blue"]
        timer = timer + dt if red and blue else 0.0
        if timer > 1.0:
            return True
    return False


class MagnetHoldTests(unittest.TestCase):
    def test_door_lock_pins_latch_once_aligned_only_in_solo(self):
        one_after_other = [(True, False)] * 3 + [(False, False)] * 3 + [(False, True)] * 2 + [(False, False)] * 5
        self.assertTrue(door_unlocks(one_after_other, solo=True))
        self.assertFalse(door_unlocks(one_after_other, solo=False))
        self.assertTrue(door_unlocks([(True, True)] * 6, solo=False))
        text = hunk_text(DOORLOCK)
        self.assertIn("\t\t\tbRedPinIsAligned = true;\n\t\t}\n\t\tItoLatchAlignedPins();\n", text)
        latch = body(text, "void ItoLatchAlignedPins(")
        self.assertIn('ItoCoop::HumanCountsForBoth(this, ItoSolo::GetHuman(), "TownDoorLock")', latch)

    def test_counterweight_stays_at_the_end_with_the_original_block_until_the_delivery_ends(self):
        text = hunk_text(DELIVERY)
        self.assertIn('EnableInteraction(n"CounterWeight");\n\t\t\tItoLatchWeight();', text)
        self.assertIn('CounterWeightActor.UnblockCapabilities(n"CounterWeight", this);\n\t\t\tItoReleaseWeight();', text)
        self.assertIn('CounterWeightActor.BlockCapabilities(n"CounterWeight", RootComponent);', body(text, "void ItoLatchWeight("))
        self.assertIn('CounterWeightActor.UnblockCapabilities(n"CounterWeight", RootComponent);', body(text, "void ItoReleaseWeight("))

    def test_companion_keeps_a_held_generic_magnet_after_a_switch(self):
        self.assertIn("if(!IsActioning(ActionNames::PrimaryLevelAbility)) if (!(ItoSolo::IsCompanion(PlayerOwner) && ItoKeepsGenericMagnet()))\n"
                      "\t\t\treturn EHazeNetworkDeactivation::DeactivateFromControl;", hunk_text(CONTROLLER))
        self.assertIn("Cast<UMagnetGenericComponent>(ActiveMagnet) != nullptr", body(hunk_text(CONTROLLER), "bool ItoKeepsGenericMagnet()"))
        generic = hunk_text(GENERIC)
        self.assertIn("if(!IsActioning(ActionNames::PrimaryLevelAbility)) if (!(ItoSolo::IsSessionActive() && "
                      "ItoSnowGlobe::KeepsMagnet(Player, ActivatedMagnet.Owner)))\n\t\t\treturn EHazeNetworkDeactivation::DeactivateUsingCrumb;\n"
                      "\n\t\tif(ActivatedMagnet.bIsDisabled)", generic)
        self.assertIn("ItoSnowGlobe::NoteMagnet(Player, ActivatedMagnet.Owner);", generic)
        self.assertIn("PlayerMagnetComp.DeactivateMagnetLockon(this);\n\t\tItoSnowGlobe::NoteMagnet(Player, nullptr);", generic)
        module = MODULE.read_text(encoding="utf-8")
        keeps = body(module, "bool KeepsMagnet(")
        for gate in ("ItoSolo::IsCompanion(Player)", "ItoAssist::ShouldLetGo(Player)", 'ItoSolo::ShouldAdapt(Mechanism, "MagnetHold")'):
            self.assertIn(gate, keeps)
        self.assertIn("ItoSolo::IsCompanion(Player)", body(module, "UObject HeldMagnet("))

    def test_snow_cannon_reports_its_adapter(self):
        self.assertIn('ItoAssist::ReportMechanism(this, "SnowCannonClimb", "SnowCannonClimb",', hunk_text(CANNON))

    def test_cannon_pads_stay_where_they_hit_only_in_solo(self):
        text = hunk_text(SLIDE)
        self.assertIn('RotateTowardsSurface(HitResult);\n\t\t// Solo: one human cannot fire and climb at once, so a pad stays where it hit the ice wall.\n'
                      '\t\tif (ItoSolo::ShouldAdapt(Owner, "SnowCannonClimb"))\n\t\t\treturn;\n\n\t\t// Calculate move delta', text)
        self.assertNotIn("AddActorWorldOffset", added(SLIDE))


class MagnetIceWallLaunchTests(unittest.TestCase):
    def test_a_launch_without_a_wall_between_is_sent_at_a_visible_wall(self):
        text = hunk_text(MPA)
        self.assertIn("if(ItoLaunchesAtWall(BreakableObstacle, HitLocation, HitNormal))\n\t\t\t\t{\n"
                      "\t\t\t\t\tMagneticPlayerAttraction.NetSetBreakableObstacleParams(BreakableObstacle, HitLocation, HitNormal);\n"
                      "\t\t\t\t\tNetSetLaunchState(EMagneticPlayerAttractionLaunchType::SingleLaunchFail);\n\t\t\t\t\treturn;", text)
        self.assertIn("// Do normal single launch\n\t\t\t\tNetSetLaunchState(EMagneticPlayerAttractionLaunchType::SingleLaunch);", text)
        launches = body(text, "bool ItoLaunchesAtWall(")
        self.assertLess(launches.index("if (!ItoSolo::IsHuman(PlayerOwner))"), launches.index("GetAllActorsOfClass"))
        for rule in ("Obstacle.BreakableComponent.Broken", "GetDistance(EHazeActivationPointDistanceType::Selectable)",
                     "HitResult.Actor != Obstacle", 'ItoCoop::HumanCountsForBoth(Obstacle, PlayerOwner, "MagnetIceWall")'):
            self.assertIn(rule, launches)


class SawStroke:
    """ASnowGlobeForestSawTree.ItoAddReturnStroke on a saw between -180 and 180."""

    def __init__(self):
        self.position, self.stroke, self.cut = 0.0, 0.0, False

    def tick(self, human_force=0.0, others=0, solo=True):
        force = human_force
        if not solo or self.cut:
            self.stroke = 0.0
        elif human_force or others:
            if others or not human_force:
                self.stroke = 0.0
            elif abs(human_force) > 0.1:
                self.stroke = -math.copysign(1.0, human_force)
        elif self.stroke and not ((self.stroke < 0 and self.position <= -180) or (self.stroke > 0 and self.position >= 180)):
            force += self.stroke
        else:
            self.stroke = 0.0
        self.position = max(-180.0, min(180.0, self.position + force * 40.0))
        return force


class TimberSawTests(unittest.TestCase):
    def test_release_draws_the_saw_back_to_the_other_bound_then_stops(self):
        saw = SawStroke()
        for _ in range(10):
            saw.tick(human_force=1.0)
        self.assertEqual(saw.position, 180.0)
        for _ in range(20):
            saw.tick()
        self.assertEqual((saw.position, saw.stroke), (-180.0, 0.0))
        self.assertEqual(saw.tick(), 0.0)

    def test_a_second_player_or_coop_or_a_cut_tree_keeps_the_original(self):
        saw = SawStroke()
        saw.tick(human_force=1.0, others=1)
        self.assertEqual(saw.stroke, 0.0)
        saw.tick(human_force=1.0, solo=False)
        self.assertEqual(saw.tick(solo=False), 0.0)
        saw.cut = True
        saw.tick(human_force=1.0)
        self.assertEqual(saw.tick(), 0.0)

    def test_patch_matches_the_mirror(self):
        text = hunk_text(SAW)
        self.assertIn("ApplyMagnetForces(BlueMagnet, PositionForce, RotationForce);\n\t\tItoAddReturnStroke(PositionForce);\n", text)
        stroke = body(text, "void ItoAddReturnStroke(")
        for rule in ('ItoCoop::HumanOf(this, "TimberSaw")', "bTreeIsCut", "RedMagnet.GetInfluencingPlayers(RedPullers);",
                     "ItoReturnStroke = -FMath::Sign(PositionForce);", 'ItoCoop::HumanCountsForBoth(this, Human, "TimberSaw")',
                     "SawPosition.HasHitLowerBound()", "SawPosition.HasHitUpperBound()", "PositionForce += ItoReturnStroke;"):
            self.assertIn(rule, stroke)
        self.assertEqual(stroke.count("PositionForce +="), 1)
        self.assertNotIn("SawTotalDisplacement", stroke)


class CompanionHazardTests(unittest.TestCase):
    def test_wind_and_angler_fish_ignore_only_the_companion(self):
        self.assertIn("FVector TargetForce = GetWindForce();\n\t\tif (ItoSolo::IsCompanion(Player) && ItoSolo::ShouldAdapt(Owner, \"WindWalkCompanion\"))\n"
                      "\t\t\tTargetForce = FVector::ZeroVector;", hunk_text(WIND))
        self.assertIn("if (ItoSolo::IsCompanion(PlayerTarget) && ItoSolo::ShouldAdapt(Owner, \"AnglerFishCompanion\"))\n\t\t\treturn false;",
                      hunk_text(FISH))


if __name__ == "__main__":
    unittest.main()
