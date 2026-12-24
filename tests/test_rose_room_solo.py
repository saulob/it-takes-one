"""Rose's Room (D7A482, B4E792): plasma ball ride and state-driven Moon Baboon phases for a human May, the Hopscotch dungeon levers, the Dungeon Crawler's ability crossings, fire
platforms and drawbridge, and the Spaced Out planets station (drawers, dangling planet) and weight mechanisms. Production patches
are read as applied to the original scripts; level pins read the placed instances and the level scripts the walkthrough shows.
Runtime is tested manually.
"""
import math
import re
import unittest

from helpers import patcher

import mechanism_catalog as mc
import ue_assets
from test_spaced_out_sidescroller import PAKS, added, body, diff_of, original, patched, placed

DUNGEON = "Nuts/Content/Maps/PlayRoom/Dungeon/Castle_Dungeon_BP.umap"
PLANETS = "Nuts/Content/Maps/PlayRoom/Spacestation/SpaceStation_Planets_BP.umap"
BOSS_LEVEL = "Nuts/Content/Maps/PlayRoom/Spacestation/SpaceStation_MoonBaboon_BP.umap"
HUB = "Nuts/Content/Maps/PlayRoom/Spacestation/Spacestation_Hub_BP.umap"
ROCKET = "Nuts/Content/Maps/PlayRoom/Spacestation/SpaceStation_Rocket_BP.umap"
PLASMA_LEVEL = "Nuts/Content/Maps/PlayRoom/Spacestation/SpaceStation_PlasmaBall_BP.umap"
LAUNCH_BOARD = "Nuts/Content/Maps/PlayRoom/Spacestation/SpaceStation_LaunchBoard_BP.umap"
HOPSCOTCH_DUNGEON = "Nuts/Content/Maps/PlayRoom/Hopscotch/Hopscotch_Dungeon_BP.umap"
KALEIDOSCOPE_LEVEL = "Nuts/Content/Maps/PlayRoom/Hopscotch/Kaleidoscope_BP.umap"
PLATE = "Vino/PressurePlate/PressurePlate.as"
TUTORIAL = "Cake/LevelSpecific/PlayRoom/Castle/CastlePlayer/CastleAbilityTutorialVolume.as"
FIRE = "Cake/LevelSpecific/PlayRoom/Castle/CastleLevelScripts/CastleFirePlatform.as"
FREEZABLE = "Cake/LevelSpecific/PlayRoom/Castle/CastleEnemy/CastleFreezableComponent.as"
BALL = "Cake/LevelSpecific/PlayRoom/SpaceStation/PlasmaBall.as"
BOSS = "Cake/LevelSpecific/PlayRoom/SpaceStation/MoonBaboonFight/MoonBaboonBoss.as"
LIFT = "Cake/LevelSpecific/PlayRoom/SpaceStation/MoonBaboonFight/LiftUFOCapability.as"
SPINNER = "Cake/LevelSpecific/PlayRoom/SpaceStation/MoonBaboonFight/MoonBaboonLaserSpinner.as"
DUNGEON_MANAGER = "Cake/LevelSpecific/Hopscotch/HopscotchDungeon/HopscotchDungeonTimedPlatformsManager.as"
KALEIDOSCOPE_TOWER = "Cake/LevelSpecific/Hopscotch/RotatingKaleidoscope.as"
DRAWER = "Cake/LevelSpecific/PlayRoom/SpaceStation/GroundPoundSpaceDrawer.as"
PLANET = "Cake/LevelSpecific/PlayRoom/SpaceStation/DanglingPlanet.as"
WEIGHT_BUTTON = "Cake/LevelSpecific/PlayRoom/SpaceStation/WeightBasedGroundPoundButton.as"
WEIGHT_PLATFORM = "Cake/LevelSpecific/PlayRoom/SpaceStation/SpaceWeightBasedPlatform.as"
ALL = (PLATE, TUTORIAL, FIRE, BALL, BOSS, DRAWER, PLANET, WEIGHT_BUTTON, WEIGHT_PLATFORM)


def constant(rel, name):
    return float(re.search(r"const float " + name + r" = ([0-9.]+)f;", added(rel)).group(1))


def location(level, name):
    return placed(level)[name][2][2]


def short(path):
    return str(path).rsplit(".", 1)[-1]


_SCRIPTS = {}


def level_script(level):
    if not PAKS.is_dir():
        raise unittest.SkipTest("game paks not installed")
    if level not in _SCRIPTS:
        package = ue_assets.Package(*ue_assets.read_asset(sorted(PAKS.glob("*.pak")), level))
        _SCRIPTS[level] = mc.LevelScript(package, level.rsplit("/", 1)[-1].rsplit(".", 1)[0])
    return _SCRIPTS[level]


def bound_effects(level, actor, event):
    script = level_script(level)
    found = [name for name in script.functions if f"__{actor}_K2Node" in name and event in name]
    if not found:
        raise AssertionError(f"{actor} {event} not bound in {level}")
    return [(effect.target, effect.member) for name in found for effect in script.effects(name)]


class PatchShapeTests(unittest.TestCase):
    def test_every_patch_is_extension_only(self):
        for rel in ALL:
            self.assertEqual(patcher.is_extension_only(diff_of(rel)), [], rel)


class PressurePlateCompanionTests(unittest.TestCase):
    def test_companion_press_steps_on_and_off_a_sticky_plate_through_the_original_path(self):
        text = patched(PLATE)
        press = body(text, "bool ItoPressForCompanion(")
        self.assertIn("!bSticky || bActiveControl || ActorsOnPlate.Num() != 0 || !ItoHoldForCompanion(Companion, true)", press)
        self.assertIn("ItoHoldForCompanion(Companion, false);", press)
        hold = body(text, "bool ItoHoldForCompanion(")
        self.assertIn("ActorsOnPlate.Contains(Companion) == bHold", hold)
        self.assertIn("NetSetActorOnPlate(Companion, bHold);", hold)
        plate = original(PLATE)
        self.assertIn("if (!bSticky)\n\t\t\t\t\tMovePlateTimeLike.Reverse();", body(plate, "void NetSetActorOnPlate("))
        self.assertIn("bActiveControl && !bSticky", body(plate, "void DeactivatePressurePlate("))

    def test_the_human_latch_stays_limited_to_power_cores_and_pipe_plates(self):
        plate = patched(PLATE)
        self.assertIn("!ItoHasLatchAnchor()", body(plate, "bool ItoLatchForHuman("))
        self.assertIn("ItoPowerCore != nullptr ? ItoPowerCore : ItoPipe", body(plate, "bool ItoHasLatchAnchor("))
        self.assertIn('Own.StartsWith("BP_PressurePlate_")', body(plate, "void ItoFindSoloRole("))


class DungeonCrossingTests(unittest.TestCase):
    """Walkthrough 2:29:17 (Cody blinks through the bars onto the door plate) and 2:29:32 (May dashes over the lava to the fireball plate)."""

    def plate_across(self, volume):
        level = placed(DUNGEON)
        values = level[volume][1]
        target = location(DUNGEON, short(values["TutorialLocation"]))
        origin = location(DUNGEON, volume)
        across = [t - o for t, o in zip(target, origin)]
        best, best_distance = None, constant(TUTORIAL, "ItoPlateReach")
        for name, (cls, plate_values, transform) in level.items():
            if cls != "BP_PressurePlate_C" or not plate_values.get("bSticky"):
                continue
            plate = transform[2]
            ahead = sum((p - o) * a for p, o, a in zip(plate, origin, across)) > 0
            distance = math.dist(plate, target)
            if ahead and distance < best_distance:
                best, best_distance = name, distance
        return best

    def test_each_traversal_tutorial_finds_the_plate_its_ability_reaches(self):
        level = placed(DUNGEON)
        tutorials = {name: values for name, (cls, values, _) in level.items() if cls == "CastleAbilityTutorialVolume"}
        jumps = {name for name, values in tutorials.items() if values.get("ActionName") == "MovementJump"}
        self.assertEqual(jumps, {"Tutorial_CodyBlink", "Tutorial_MayDash"})
        self.assertEqual(tutorials["Tutorial_CodyFreeze"].get("ActionName"), "CastleAbilityPrimary")
        self.assertEqual(tutorials["Tutorial_CodyBlink"].get("PlayerColor"), "EHazePlayer::Cody")
        self.assertIsNone(tutorials["Tutorial_MayDash"].get("PlayerColor"), "the default colour is May")
        self.assertEqual(self.plate_across("Tutorial_CodyBlink"), "BP_PressurePlate_CodyBlinkDoor")
        self.assertEqual(self.plate_across("Tutorial_MayDash"), "BP_PressurePlate_ActivateFireball")

    def test_the_plates_open_the_door_and_release_the_fireball(self):
        self.assertIn(("BP_CastleDoor15", "OpenDoor"), bound_effects(DUNGEON, "BP_PressurePlate_CodyBlinkDoor", "OnPressurePlateActivated"))
        self.assertIn(("BP_Castle_FirePlatform2_2", "StartFireballLoop"),
                      bound_effects(DUNGEON, "BP_PressurePlate_ActivateFireball", "OnPressurePlateActivated"))

    def test_the_crossing_runs_for_the_other_character_only_and_polls_overlap(self):
        text = patched(TUTORIAL)
        watch = body(text, "void ItoWatchCrossing(")
        for statement in ('ItoCoop::HumanOf(this, "CastleAbilityCrossing")', "Human.Player == PlayerColor", "!IsOverlappingActor(Human)",
                          'ItoCoop::CompanionPartFor(this, Human, "CastleAbilityCrossing"', "Plate.ItoPressForCompanion(Companion);"):
            self.assertIn(statement, watch)
        self.assertIn('if (ActionName == n"MovementJump")\n\t\t\tSystem::SetTimer(this, n"ItoWatchCrossing", 1.f, true);', body(text, "void BeginPlay("))
        self.assertEqual(placed(DUNGEON)["Tutorial_CodyBlink"][1].get("bTriggerForMay"), False,
                         "May never enters Cody's tutorial through the trigger, hence the overlap poll")


class FirePlatformTests(unittest.TestCase):
    """Walkthrough 2:34:00-2:34:50: Cody's ice freezes the fireballs into the platforms both cross the lava on."""

    def test_companion_cody_freezes_through_the_original_freeze_path(self):
        text = patched(FIRE)
        freeze = body(text, "void ItoFreezeForMay(")
        for statement in ("!Cody.HasControl()", "bFrozen && FreezeDurationCurrent > ItoRefreezeAt", "!bFrozen && !PlatformMovement.IsPlaying()",
                          "Transform.TransformPosition(EndLocation)) > ItoFreezeReach",
                          'ItoCoop::CompanionPartFor(this, May, "CastleFirePlatform"', "FreezableComponent.HitFreezableActor(Cody);"):
            self.assertIn(statement, freeze)
        self.assertIn("ItoFreezeForMay();", body(text, "void Tick("))
        self.assertIn('FreezableComponent.OnFreeze.AddUFunction(this, n"FreezePlatform");', body(original(FIRE), "void BeginPlay("))
        self.assertIn("ResponsibleFreezer.HasControl()", body(original(FREEZABLE), "void HitFreezableActor("))
        self.assertLess(constant(FIRE, "ItoRefreezeAt"), 4.0, "refreezes before the original 4 s thaw")

    def test_every_lava_field_platform_has_a_neighbour_inside_the_freeze_reach(self):
        level = placed(DUNGEON)
        platforms = [t[2] for cls, _, t in level.values() if cls == "BP_Castle_FirePlatform_C"]
        self.assertEqual(len(platforms), 54)
        reach = constant(FIRE, "ItoFreezeReach")
        field = [p for p in platforms if p[1] < 13000]
        self.assertGreater(len(field), 40)
        for p in field:
            self.assertLess(min(math.dist(p[:2], q[:2]) for q in field if q is not p), reach)


class DrawbridgeTests(unittest.TestCase):
    """Walkthrough 2:30:34-2:30:48: the plate that lowers the drawbridge; solo it stays down once pressed."""

    def test_only_this_plate_lowers_and_raises_the_bridge(self):
        level = placed(DUNGEON)
        self.assertIn("BP_PressurePlate_2", level)
        self.assertFalse(level["BP_PressurePlate_2"][1].get("bSticky"))
        effects = bound_effects(DUNGEON, "BP_PressurePlate_2", "OnPressurePlate")
        self.assertIn(("BP_CastleDrawbridge_2", "LowerBridge"), effects)
        self.assertIn(("BP_CastleDrawbridge_2", "RaiseBridge"), effects)


class PlasmaBallRideTests(unittest.TestCase):
    """Walkthrough 21:48-23:36: Cody rolls the plasma ball under May to the wall below the button; at 23:12 May keeps running on top."""

    def test_the_ride_is_gated_to_the_human_may_and_left_to_a_human_cody(self):
        ride = body(patched(BALL), "void ItoRollForMay(")
        self.assertIn('bInteracting || !Game::GetCody().HasControl() || !ItoCoop::HumanCountsForBoth(this, May, "PlasmaBallRide")', ride)
        self.assertLess(ride.index("ItoRideTrail.Empty();"), ride.index("FVector Desired"))

    def test_the_ball_moves_at_the_original_pushing_speed_with_a_sweep(self):
        ride = body(patched(BALL), "void ItoRollForMay(")
        for statement in ("MovementDirection * MaximumPushingPower * DeltaTime", "AddActorWorldOffset(MovementDelta, true, HitResult, false);",
                          "if (HitResult.bBlockingHit)\n\t\t\treturn;", "SmoothSyncVectorComp.SetValue(ActorLocation);",
                          "May.ActorLocation.Z < Ball.Z", "ItoReturnDelay"):
            self.assertIn(statement, ride)
        self.assertNotIn("TeleportActor", ride)
        self.assertNotIn("SetActorLocation", added(BALL))

    def test_the_ball_rolls_away_from_mays_steps_so_its_turning_top_recentres_her(self):
        source = original(BALL)
        self.assertIn('default PlasmaBallMesh.CollisionProfileName = n"BlockOnlyPlayerCharacter";', source)
        self.assertIn("FRotator(-CurrentPlayerInput.X, 0.f, CurrentPlayerInput.Y) * MaximumRotationRate * DeltaTime", source)
        radius = float(re.search(r"default RootComp.SphereRadius = ([0-9.]+)f;", source).group(1))
        spin = float(re.search(r"float MaximumRotationRate = ([0-9.]+)f;", source).group(1))
        speed = float(re.search(r"float MaximumPushingPower = ([0-9.]+)f;", source).group(1))
        self.assertGreater(math.radians(spin) * radius, speed, "the top surface outruns the ball, so riding it carries May along the roll")
        ride = body(patched(BALL), "void ItoRollForMay(")
        self.assertIn("FRotator(-MovementDirection.X, 0.f, MovementDirection.Y) * MaximumRotationRate * DeltaTime", ride)
        self.assertIn("Desired = ToMay.GetSafeNormal() * -FMath::Clamp((ToMay.Size() - ItoRideCentre) / ItoRideLean, 0.f, 1.f);", ride)

    def test_a_level_reset_or_the_door_button_discards_the_trail(self):
        moved = [(e.target, e.member) for e in level_script(PLASMA_LEVEL).effects("SetPlasmaBallStationCompleted")]
        self.assertIn(("BP_PlasmaBall_2", "K2_SetActorLocation"), moved)
        ride = body(patched(BALL), "void ItoRollForMay(")
        self.assertLess(ride.index("if (Ball.Distance(ItoRideLast) > ItoTrailStep)\n\t\t\tItoRideTrail.Empty();"), ride.index("bInteracting ||"))
        self.assertIn("AddActorWorldOffset(MovementDelta, true, HitResult, false);\n\t\tItoRideLast = ActorLocation;", ride)
        [(_, pressed)] = placed(PLASMA_LEVEL)["BP_OneShotButton_PlasmaBallDoor"][1]["OnButtonPressed"]
        self.assertIn(("BP_PlasmaBallProgressDoor_2", "OpenDoors"), [(e.target, e.member) for e in level_script(PLASMA_LEVEL).effects(pressed)])
        self.assertIn('ItoTrailButton.OnButtonPressed.AddUFunction(this, n"ItoDropTrail");', body(patched(BALL), "void ItoWatchDoorButton("))
        self.assertIn("ItoRideTrail.Empty();", body(patched(BALL), "void ItoDropTrail("))

    def test_the_return_never_rolls_onto_may_and_completion_stays_with_the_level(self):
        source = original(BALL)
        radius = float(re.search(r"default RootComp.SphereRadius = ([0-9.]+)f;", source).group(1))
        self.assertGreater(constant(BALL, "ItoReturnClearance"), radius)
        ride = body(patched(BALL), "void ItoRollForMay(")
        self.assertIn("else if (ToMay.Size() > ItoReturnClearance || ToMay.DotProduct(ToCrumb) <= 0.f)", ride)
        self.assertNotIn("OnButtonPressed.Broadcast", ride)
        self.assertIn("!bInteracting", body(patched(BALL), "void ItoPressDoorButtonForMay("))

    def test_landing_and_leaving_track_may_only(self):
        text = added(BALL)
        self.assertIn("bItoMayOnBall = true;", text)
        self.assertIn("ItoMayOffSince = Time::GetGameTimeSeconds();", text)
        self.assertIn("ItoRollForMay(DeltaTime);", body(patched(BALL), "void Tick("))


class MoonBaboonTests(unittest.TestCase):
    """Walkthrough 57:50-58:20 (lift and rip), 1:00:40 (Cody enters the UFO) and 1:01-1:03 (Cody runs the interior while May dodges the
    final spinners outside)."""

    def test_the_lift_for_a_human_may_goes_above_the_original_threshold(self):
        threshold = float(re.search(r"if \(LiftValue >= ([0-9.]+)f\)\s+Ufo\.EnableLaserGunInteraction\(\);", original(LIFT)).group(1))
        self.assertGreater(constant(BOSS, "ItoLiftValue"), threshold)
        text = patched(BOSS)
        lift = body(text, "void ItoCompanionLifts(")
        for statement in ('GrabInteraction.Disable(n"Held");', "LiftSyncComp.SetValue(ItoLiftValue);", "EnableLaserGunInteraction();",
                          'ItoCoop::CompanionPartFor(this, Game::GetMay(), "MoonBaboonLift"'):
            self.assertIn(statement, lift)
        self.assertIn('ItoCoop::HumanOf(this, "MoonBaboonLift") == Game::GetMay()', body(text, "void EnableGrabInteraction("))

    def test_entry_waits_only_for_the_states_the_original_entry_checks(self):
        source = original(BOSS)
        self.assertIn("!bCodyEnteredUfo && bRocketPhaseCompleted", body(source, "void EnterUFO("))
        completed = body(source, "void HitByRocket(")
        self.assertIn("bRocketPhaseCompleted = true;", completed)
        self.assertIn("bBossStunned = true;", completed)
        self.assertIn("bBossStunned = false;", body(source, "void EnterUFOJumpToFinished("))
        text = patched(BOSS)
        watch = body(text, "void ItoWatchUFO(")
        self.assertIn("if (bRocketPhaseCompleted && bBossStunned && !bCodyEnteredUfo)", watch)
        self.assertIn("NetCodyEnteredUFO();", watch)
        self.assertIn('System::SetTimer(this, n"ItoWatchUFO", ItoUfoPoll, true);', body(text, "void BeginPlay("))

    def test_no_duration_gates_the_ufo_phases_for_fast_or_slow_players(self):
        lines = added(BOSS)
        self.assertEqual(set(re.findall(r"const float (\w+) =", lines)), {"ItoLiftDelay", "ItoLiftValue", "ItoUfoPoll", "ItoInteriorReach"})
        self.assertEqual(set(re.findall(r'System::SetTimer\(this, n"(\w+)"', lines)), {"ItoWatchUFO", "ItoCompanionLifts", "ItoCompanionRips"})
        self.assertNotIn("ItoEntryDelay", lines)
        self.assertNotIn("ItoInteriorTime", lines)
        watch = body(patched(BOSS), "void ItoWatchUFO(")
        for gate in ('ItoCoop::HumanOf(this, "MoonBaboonEnterUFO") != May', "!ItoReady(May)", "!ItoReady(Cody)", "bItoEjected"):
            self.assertIn(gate, watch)
        self.assertIn("Player.GetActiveLevelSequenceActor() == nullptr", body(patched(BOSS), "bool ItoReady("))

    def test_the_eject_waits_for_every_final_spinner_respawned_after_the_entry(self):
        spawned = {e.target for e in level_script(BOSS_LEVEL).effects("StartFinalLaserSpinnerSection") if e.member == "SpawnLaserSpinner"}
        spinners = {name for name, (cls, _, _) in placed(BOSS_LEVEL).items() if cls == "BP_MoonBaboonLaserSpinner_C"}
        self.assertEqual(len(spinners), 4)
        self.assertEqual(spawned, spinners)
        spinner = original(SPINNER)
        self.assertIn("bFullySpawned = false;", body(spinner, "void SpawnLaserSpinner("))
        self.assertIn("if (CurLaserLength >= MaximumLaserLength && !bFullySpawned)", body(spinner, "void Tick("))
        growth = float(re.search(r"LaserLengthMultiplier = ([0-9.]+)f;", body(spinner, "void SpawnLaserSpinner(")).group(1))
        longest = float(re.search(r"float MaximumLaserLength = ([0-9.]+)f;", spinner).group(1))
        self.assertGreater(longest / growth, 2 * constant(BOSS, "ItoUfoPoll"), "a respawn stays visible for several polls")
        text = patched(BOSS)
        self.assertIn("ItoRearmWave();", body(text, "void EnterUFOJumpToFinished("))
        watch = body(text, "void ItoWatchUFO(")
        self.assertIn("bWaveUp && ItoEject.ActorLocation.Distance(Cody.ActorLocation) < ItoInteriorReach", watch)
        self.assertIn("ItoEject.IsButtonGroundPounded() || ItoEject.ItoPressForCompanion(Cody)", watch)

    def test_interior_save_triggers_only_save_so_the_final_wave_is_the_last(self):
        for section in ("Pedal", "Crusher", "ElectricWall"):
            self.assertEqual(bound_effects(BOSS_LEVEL, f"PlayerTrigger_UFOSave_{section}", "PlayerTriggerEvent"), [])
        self.assertIn(("BP_MoonBaboonBoss_2", "UfoPhaseFinished"), bound_effects(BOSS_LEVEL, "GroundPoundButton_1", "OnButtonGroundPoundCompleted"))

    def test_the_named_eject_button_tells_the_interior_from_the_arena(self):
        level = placed(BOSS_LEVEL)
        eject = location(BOSS_LEVEL, "GroundPoundButton_MoonBaboonEject")
        self.assertIn('"GroundPoundButton_MoonBaboonEject"', body(patched(BOSS), "bool ItoFindInterior("))
        reach = constant(BOSS, "ItoInteriorReach")
        interior = [name for name in level if name.startswith("Checkpoint_UFO")]
        self.assertEqual(len(interior), 4)
        for name in interior:
            self.assertLess(math.dist(location(BOSS_LEVEL, name), eject), reach, name)
        for name in ("Checkpoint_MoonBaboonMain", "BP_MoonBaboonFloor_3"):
            self.assertGreater(math.dist(location(BOSS_LEVEL, name), eject), 10 * reach, name)


class HopscotchDungeonTests(unittest.TestCase):
    """Walkthrough 1:24:30-1:26:30: one holds a lever while the other crosses; the door needs both door levers."""

    def test_the_door_reads_two_levers_and_no_plate_is_placed(self):
        level = placed(HOPSCOTCH_DUNGEON)
        self.assertFalse([name for name, (cls, _, _) in level.items() if "PressurePlate" in cls])
        manager = [values for cls, values, _ in level.values() if cls == "BP_HopscotchDungeonTimedPlatformsManager_C"]
        self.assertEqual(len(manager), 1)
        for side in ("LeftDoorOpenLever", "RightDoorOpenLever"):
            self.assertIn(short(manager[0][side]), level)
        self.assertIn("ItoLink(LeftDoorOpenLever, RightDoorOpenLever);", patched(DUNGEON_MANAGER))

    def test_the_platform_levers_return_slowly_enough_to_cross_after_letting_go(self):
        level = placed(HOPSCOTCH_DUNGEON)
        manager = next(values for cls, values, _ in level.values() if cls == "BP_HopscotchDungeonTimedPlatformsManager_C")
        for side in ("LeftLever", "RightLever"):
            lever = level[short(manager[side])][1]
            self.assertTrue(lever["bAutoReturnToNeutral"])
            self.assertGreater(1.0 / lever["ReturnToNeutralSpeed"], 30.0, side)


class PlayableAloneTests(unittest.TestCase):
    """Rows marked playable alone in B4E792, read from the scripts and placements."""

    def test_breakable_bounce_pads_feed_no_level_event(self):
        for level in (ROCKET, LAUNCH_BOARD):
            pads = [values for cls, values, _ in placed(level).values() if cls == "BP_BreakableBouncePad_C"]
            self.assertTrue(pads, level)
            for values in pads:
                self.assertFalse(values.get("bAlwaysBreak", False))
                self.assertFalse([key for key, value in values.items() if isinstance(value, list) and value and isinstance(value[0], tuple)])

    def test_kaleidoscope_towers_turn_back_unless_the_companion_holds_them(self):
        source = original(KALEIDOSCOPE_TOWER)
        self.assertIn("CurrentYaw = FMath::Clamp(YawToApply, 0., 180.f);", body(source, "void RotateKaleidoscope("))
        self.assertIn("if (!bInteractedWith && CurrentYaw > 0.f)", body(source, "void Tick("))
        self.assertIn("ItoHoldFor(Leaving);", body(patched(KALEIDOSCOPE_TOWER), "void StoppedInteracting("))
        towers = [name for name, (cls, _, _) in placed(KALEIDOSCOPE_LEVEL).items() if "RotatingKaleidoscope" in cls]
        self.assertEqual(len(towers), 3)


class PlanetsStationTests(unittest.TestCase):
    """Walkthrough 17:15-17:34 (May rides the dangling planet Cody punches) and 18:05-19:40 (May pounds the drawer backs, Cody climbs)."""

    def test_drawers_step_out_for_the_row_beside_cody_and_the_next_one_only(self):
        level = placed(PLANETS)
        drawers = [(name, t) for name, (cls, _, t) in level.items() if cls == "BP_GroundPoundSpaceDrawer_C"]
        self.assertEqual(len(drawers), 14)
        rows = sorted({round(t[2][2]) for _, t in drawers})
        columns = sorted({round(t[2][0]) for _, t in drawers})
        self.assertEqual(len(rows), 7)
        self.assertEqual(len(columns), 2)
        reach = constant(DRAWER, "ItoStepReach")
        spacing = rows[1] - rows[0]
        self.assertLess(spacing, reach)
        self.assertGreater(2 * spacing, reach)
        self.assertGreater(columns[1] - columns[0], reach)
        for _, t in drawers:
            self.assertEqual(tuple(round(a, 2) for a in t[0][0]), (0.0, -1.0, 0.0), "drawers step out toward Cody's side")

    def test_companion_may_pounds_through_the_button_press(self):
        text = patched(DRAWER)
        push = body(text, "void ItoPushForCody(")
        for statement in ("bReturning", "Cody.ActorLocation.Distance(Step) > ItoStepReach", "!Button.ItoCanBePressedForCompanion()",
                          'ItoCoop::CompanionPartFor(this, Cody, "SpaceDrawerStep"', "Button.ItoPressForCompanion(Companion);"):
            self.assertIn(statement, push)
        self.assertIn('Button.OnButtonGroundPoundStarted.AddUFunction(this, n"ButtonPounded");', original(DRAWER))
        self.assertIn("OnButtonGroundPoundStarted.Broadcast(Player);", body(original("Vino/Buttons/GroundPoundButton.as"), "void NetControlPounded("))

    def test_the_dangling_planet_gets_the_large_punch_for_a_human_may(self):
        text = patched(PLANET)
        hit = body(text, "void ItoCompanionHits(")
        for statement in ("!bItoMayOn || !May.HasControl()", 'ItoCoop::CompanionPartFor(this, May, "DanglingPlanetRide"', "SwingPhysValue.AddImpulse(120.f);",
                          'InteractionPoint.Disable(n"Swinging");', "May.ViewRotation.Vector()", "bHit = true;"):
            self.assertIn(statement, hit)
        self.assertIn("SwingPhysValue.AddImpulse(120.f);", body(original(PLANET), "void OnPlanetHit("))
        self.assertIn("InteractionPoint.SetExclusiveForPlayer(EHazePlayer::Cody);", original(PLANET))
        self.assertEqual(sum(cls == "BP_DanglingPlanet_C" for cls, _, _ in placed(PLANETS).values()), 2)


class WeightMechanismTests(unittest.TestCase):
    def test_a_human_mays_pound_counts_as_the_large_pound(self):
        text = patched(WEIGHT_BUTTON)
        self.assertIn('Player.IsMay() && ItoCoop::HumanCountsForBoth(this, Player, "WeightBasedGroundPoundButton")', body(text, "bool ItoPoundCountsAsLarge("))
        pound = body(text, "void ButtonGroundPounded(")
        self.assertIn("if (ChangeSizeComp != nullptr || bItoCountsAsLarge)", pound)
        self.assertIn("if (bItoCountsAsLarge || ChangeSizeComp.CurrentSize == ECharacterSize::Large)", pound)

    def test_the_weight_buttons_extend_the_hub_ramp_and_lift_the_rocket_cage(self):
        self.assertIn(("HazeCameraVolume10_2", "Enable"), bound_effects(HUB, "BP_WeightBasedGroundPoundButton_2", "WeightBasedGroundPoundButtonEvent"))
        self.assertTrue(any(target == "Generator_Cage_01_8" for target, _ in
                            bound_effects(ROCKET, "BP_WeightBasedGroundPoundButton2_2", "WeightBasedGroundPoundButtonEvent")))

    def test_the_weight_platform_loads_the_large_weight_for_a_lone_may_and_releases_it(self):
        text = patched(WEIGHT_PLATFORM)
        load = body(text, "void ItoLoadForMay(")
        self.assertIn("!bMayOnBoard || bCodyOnBoard || bItoLargeWeight", load)
        self.assertIn('ItoCoop::CompanionPartFor(this, Game::GetMay(), "SpaceWeightBasedPlatform"', load)
        self.assertIn("bItoLargeWeight = false;", body(text, "void ItoUnloadForMay("))
        tick = body(text, "void Tick(")
        self.assertIn("if (bItoLargeWeight)\n\t\t{\n\t\t\tPhysValue.AddAcceleration(-3200.f);\n\t\t\tSpringTarget -= 950.f;", tick)
        self.assertIn("PhysValue.AddAcceleration(-3200.f);", body(original(WEIGHT_PLATFORM), "void Tick("))


if __name__ == "__main__":
    unittest.main()
