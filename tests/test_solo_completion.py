"""Solo completion (V8C396): the Cuckoo Clock crusher room facts, the guardian statue keys, the Snow Globe super magnet pads,
the Shed drill jump and the Rose's Room seats that no longer wait for Automatic Companion or Assist Puzzle.

Level and Blueprint pins read the cooked game; mirrors follow the original rules with the solo change. Runtime is tested manually.
"""
import math
import unittest

from helpers import ROOT, patcher

import mechanism_catalog as mc
import ue_assets
from test_campaign_simplification import PAKS, blueprint, effects, level, require_game
from test_spaced_out_sidescroller import body, diff_of, original, patched, placed

LOWER_TOWER = "Nuts/Content/Maps/Clockwork/LowerTower/"
CRUSHER_ROOM = LOWER_TOWER + "Clockwork_ClockTowerLower_CrushingTrapRoom_BP.umap"
MINI_BOSS = LOWER_TOWER + "Clockwork_ClockTowerMiniBossRoom_BP.umap"
CRUSHER_WALL = "Nuts/Content/Blueprints/LevelSpecific/Clockwork/Actors/LowerTower/BP_CrusherWall.uasset"
CRUSHER_MESH = "Nuts/Content/Environment/Props/Fantasy/Clock/Mechanical/TrapRoom_Crusher_01.uasset"
STATUE = "Nuts/Content/Blueprints/LevelSpecific/Clockwork/Actors/LowerTower/BP_ClockStatue.uasset"
HAMSTER_WHEEL = "Nuts/Content/Blueprints/LevelSpecific/PlayRoom/Goldberg/Circus/HamsterWheel/BP_HamsterWheel.uasset"
PAD_MAPS = {
    "Nuts/Content/Maps/SnowGlobe/Mountain/SnowGlobe_Mountain_PlayerAttraction_BP.umap": 2,
    "Nuts/Content/Maps/SnowGlobe/Town/SnowGlobe_Town_IceWallPackage_BP.umap": 3,
}
BUTTON = "Vino/Buttons/OneShotButton.as"
LEVER = "Cake/LevelSpecific/Clockwork/LeaveCloneMechanic/TeleportableThreeShotInteraction.as"
WINDUP = "Cake/Interactions/Windup/WindupActor.as"
PAD = "Cake/LevelSpecific/SnowGlobe/Magnetic/Launching/MagnetBasePad.as"
DRILL = "Cake/LevelSpecific/Shed/Awakening/DrillCapability.as"
P = "Cake/LevelSpecific/PlayRoom/"
ROSE_SEATS = {
    P + "PillowFort/TechDoubleInteract/TVHackingRemote.as": "TVHacking",
    P + "Circus/SlingShot/SlingShot.as": "SlingShot",
    P + "Circus/Trapeze/TrapezeActor.as": "TrapezeRelay",
    P + "GoldBerg/RailCart/RailPumpCart.as": "RailPumpCart",
    P + "GoldBerg/Dino/DinoCrane.as": "DinoMounts",
    P + "GoldBerg/HeadButtingDino.as": "DinoMounts",
    P + "Circus/Cannon/CannonToShootMarbleActor.as": "CircusCannon",
}
WHEEL = P + "Circus/HamsterWheelActor.as"
KALEIDO = "Cake/LevelSpecific/Hopscotch/KaleidoscopeTopInteraction.as"
PATCHES = (LEVER, PAD, DRILL, WHEEL, KALEIDO) + tuple(ROSE_SEATS)

_PACKAGES = {}


def package(path):
    require_game()
    if path not in _PACKAGES:
        _PACKAGES[path] = ue_assets.Package(*ue_assets.read_asset(sorted(PAKS.glob("*.pak")), path))
    return _PACKAGES[path]


def component(path, actor, name):
    """Level-space (axes, scale, location) of one placed actor's component."""
    pkg = package(path)
    suffix = f".PersistentLevel.{actor}.{name}"
    return mc.Transforms(pkg).of(next(p for p in (pkg.path(i) for i in range(1, len(pkg.exports) + 1)) if p.endswith(suffix)))


def export_values(path, name):
    pkg = package(path)
    return next(pkg.values(i) for i in range(1, len(pkg.exports) + 1) if pkg.exports[i - 1]["name"] == name)


def mesh_bounds(path):
    pkg = package(path)
    return next(pkg.values(i)["ExtendedBounds"] for i in range(1, len(pkg.exports) + 1)
                if pkg.object_name(pkg.exports[i - 1]["class"]) == "StaticMesh")


def rotate(axes, v):
    return tuple(sum(v[j] * axes[j][k] for j in range(3)) for k in range(3))


def yaw_axes(yaw):
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    return ((c, s, 0.0), (-s, c, 0.0), (0.0, 0.0, 1.0))


# ---------------------------------------------------------------- Cuckoo Clock crusher room (35:15-36:20)

class Crusher:
    """BP_CrusherWall from the cooked level: the timeline moves its Cube from relative Y -1500 to 3000 toward the static Box1."""

    def __init__(self):
        axes, _, root = placed(CRUSHER_ROOM)["TrapRoom_Crusher_2"][2]
        self.axes, self.root = axes, root
        self.stop = component(CRUSHER_ROOM, "TrapRoom_Crusher_2", "Box1")[2]
        self.button = placed(CRUSHER_ROOM)["BP_ClockworkOneShotButton_2"][2][2]
        bounds = mesh_bounds(CRUSHER_MESH)
        yaw = export_values(CRUSHER_WALL, "Cube_GEN_VARIABLE")["RelativeRotation"][1]
        cube_axes = [rotate(axes, row) for row in yaw_axes(yaw)]
        self.mesh_origin = rotate(cube_axes, bounds["Origin"])
        self.extent = tuple(sum(abs(cube_axes[j][k]) * bounds["BoxExtent"][j] for j in range(3)) for k in range(3))

    def origin(self, relative_y):
        return tuple(r + o + m for r, o, m in zip(self.root, rotate(self.axes, (0.0, relative_y, 0.0)), self.mesh_origin))


class CrusherButtonTests(unittest.TestCase):
    def test_the_level_lowers_the_floor_from_the_button_the_wall_starts_beyond(self):
        self.assertIn(("BP_CrusherRoomFloor_2", "LowerTheFloor"), effects(CRUSHER_ROOM, "BP_ClockworkOneShotButton_2", "OnOneShotActivated"))
        self.assertIn(("BP_LowerCrusherRoomElevator_2", "StartElevator"), effects(CRUSHER_ROOM, "BP_WindupKey7", "OnWindupFinishedEvent"))
        update = "\n".join(blueprint(CRUSHER_WALL, "CrushShit__UpdateFunc"))
        self.assertIn("VLerp(=(0.0, -1500.0, 0.0)(), =(0.0, 3000.0, 0.0)()", update)
        self.assertIn("(Cube(), /Script/Engine.SceneComponent.K2_SetRelativeLocation(CallFunc_VLerp_ReturnValue()", update)
        crusher = Crusher()
        self.assertAlmostEqual(crusher.extent[1], 140.25, delta=0.5, msg="the wall is thin along its travel")
        start, end = crusher.origin(-1500.0), crusher.origin(3000.0)
        self.assertGreater(start[1] - crusher.extent[1], crusher.button[1], "the wall starts beyond the button")
        self.assertLess(end[1], crusher.stop[1] + crusher.extent[1])

    def test_the_button_stays_mays_own_press(self):
        self.assertFalse((ROOT / "mod" / "patches" / (BUTTON + ".diff")).exists(), "F4C8A2: no press for May's clone behind the wall")
        self.assertIn('OnOneShotActivated.AddUFunction(this, n"InteractionActivated");', original(BUTTON))


# ---------------------------------------------------------------- guardian statue (36:20-38:00)

def statue(rotation_alpha, key_alpha):
    """BP_ClockStatue: the windup key is blocked (0..119) unless the rotation key is within 0.06 of 1; past 0.36 of the
    windup key the rotation key is held at 170..190."""
    return {"key_blocked": not abs(rotation_alpha - 1.0) <= 0.06, "rotation_locked": key_alpha > 0.36}


class GuardianStatueTests(unittest.TestCase):
    def test_the_level_and_blueprint_wire_two_windup_keys(self):
        self.assertIn(("ClockStatue_2", "RotateStatue"), effects(MINI_BOSS, "BP_WindupKey4_2", "OnWindupUpdateValueEvent"))
        self.assertIn(("ClockStatue_2", "LowerKey"), effects(MINI_BOSS, "BP_WindupKey5", "OnWindupUpdateValueEvent"))
        self.assertIn(("BP_KeyRoomDoor_2", "SetActorHiddenInGame"), effects(MINI_BOSS, "BP_WindupKey5", "OnWindupFinishedEvent"))
        self.assertEqual({placed(MINI_BOSS)[n][0] for n in ("BP_WindupKey4_2", "BP_WindupKey5")}, {"BP_WindupKey_C"})
        rotate_fn = "\n".join(blueprint(STATUE, "RotateStatue"))
        self.assertIn("NearlyEqual_FloatFloat(K2Node_CustomEvent_Alpha_1(), =1.0(), =0.05999999865889549())", rotate_fn)
        self.assertIn("(WindUpKey(), RemoveWindupLock(='Block'()))", rotate_fn)
        self.assertIn("(WindUpKey(), AddWindupAmountLock(='Block'(), =0.0(), =119.0()))", rotate_fn)
        lower = "\n".join(blueprint(STATUE, "LowerKey"))
        self.assertIn("(RotationKey(), AddWindupAmountLock(='Block'(), =170.0(), =190.0()))", lower)

    def test_one_player_turns_the_statue_then_lowers_the_key(self):
        self.assertTrue(statue(0.5, 0.0)["key_blocked"])
        self.assertFalse(statue(0.97, 0.0)["key_blocked"], "a released windup keeps its amount, so the statue stays aligned")
        self.assertTrue(statue(0.97, 0.5)["rotation_locked"])

    def test_both_keys_turn_for_one_player_through_the_windup_mirror(self):
        text = patched(WINDUP)
        mirror = body(text, "private void ItoMirrorWindInput(")
        self.assertIn('ItoSolo::ShouldAdapt(this, "WindupKey")', mirror)
        self.assertIn("PlayerData[int(Companion.Player)].CurrentWindInput = HumanData.CurrentWindInput;", mirror)
        self.assertIn("PlayerData[0].CurrentWindInput == PlayerData[1].CurrentWindInput", original(WINDUP))


# ---------------------------------------------------------------- Snow Globe super magnet pads

def pad_polarity(pad, human, distance, boost_distance, boosting):
    """Mirror of AMagnetBasePad.ItoServeHuman: the human's own component boosts within reach (25 % more while boosting) and
    pulls in from farther away; boost needs the human's polarity, perch the opposite one."""
    reach = boost_distance * 1.25 if boosting else boost_distance
    if distance <= reach:
        return human
    return "Minus_Blue" if human == "Plus_Red" else "Plus_Red"


class SuperMagnetPadTests(unittest.TestCase):
    def test_the_pads_are_placed_with_their_own_polarity(self):
        for path, count in PAD_MAPS.items():
            pads = {n: v for n, (cls, v, _) in placed(path).items() if cls == "BP_PerchAndBoostPlatform_C"}
            self.assertEqual(len(pads), count, path)
            self.assertTrue(any("Polarity" in v for v in pads.values()), path)
        source = original(PAD)
        self.assertIn("float BoostActivationDistance = 400.f;", source)
        self.assertIn("ActivationDistanceCody = BoostActivationDistance;", source)

    def test_one_character_boosts_near_and_perches_from_afar(self):
        for human in ("Plus_Red", "Minus_Blue"):
            self.assertEqual(pad_polarity("Plus_Red", human, 300.0, 400.0, False), human, "boost needs equal polarity")
            self.assertNotEqual(pad_polarity("Plus_Red", human, 1500.0, 400.0, False), human, "perch needs the opposite")
            self.assertEqual(pad_polarity("Plus_Red", human, 450.0, 400.0, True), human, "no flicker at the edge")

    def test_the_patch_changes_only_the_humans_component(self):
        pad = patched(PAD)
        human = body(pad, "void ItoServeHuman(")
        self.assertIn("ItoServe(Human, Wanted == HumanMagnet.Polarity);", human)
        serve = human + body(pad, "void ItoServe(")
        for pin in ("if (Human == nullptr || bShotByCannon)", "HumanMagnet.GetActivatedMagnet() != nullptr",
                    "Human.IsCody() ? MagneticCompCody : MagneticCompMay", 'ItoCoop::Simplifies(this, "SuperMagnetPad")',
                    "BoostActivationDistance * 1.25f", "EMagnetPolarity Wanted = Polarity;",
                    "FMath::Max(Reach * 4.f, 4000.f)", "FMath::Max(Reach * 2.f, 2000.f)",
                    "Player.IsCody() ? MagneticCompCody : MagneticCompMay",
                    "BoostAffordability.SetRenderedForPlayer(Player, bBoostRole);"):
            self.assertIn(pin, serve)
        self.assertNotRegex(serve, r"Magnet\.Polarity\s*=[^=]", "the character's polarity stays")
        for gone in ("OverridePolarity(", "Human.OtherPlayer", "SetPolarity"):
            self.assertNotIn(gone, serve, "the character's polarity and other magnets stay untouched")


# ---------------------------------------------------------------- Shed drill

class DrillTests(unittest.TestCase):
    def test_the_humans_jump_counts_for_both_with_automatic_companion_off(self):
        follow = body(patched(DRILL), "bool ItoFollowsHumanOff(")
        self.assertIn('return ItoCoop::HumanCountsForBoth(Drill, Human, "DrillJump");', follow)
        self.assertNotIn("CompanionFor", follow)


# ---------------------------------------------------------------- Rose's Room seats

class RoseRoomSeatTests(unittest.TestCase):
    def test_a_seat_through_the_original_interaction_is_part_of_the_rule(self):
        coop = (ROOT / "mod" / "Script" / "ItTakesOne" / "ItoCoop.as").read_text(encoding="utf-8")
        part = body(coop, "AHazePlayerCharacter CompanionPartFor(")
        self.assertIn("ItoAssist::IsBusy() && !ItoAssist::Owns(Mechanism)", part)
        self.assertIn("AHazePlayerCharacter Companion = CompanionFor(Mechanism, Player, Family, Note, false);", part)
        self.assertIn("if (Companion != nullptr && !ItoConfig::IsOn(ItoConfig::AutoCompanion) && ItoAssist::IsAssistWindowOpen())\n\t\t\tItoAssist::AcceptAssist(Family, Mechanism, Note);", part)
        self.assertEqual(part.count("AutoCompanion"), 1, "Automatic Companion only decides whether an open request is accepted")
        follow = body(coop, "bool CanDoPart(")
        self.assertNotIn("AutoCompanion", follow)
        self.assertIn("CanDoPart(Player, Mechanism, Family) &&", body(coop, "bool CanDrive("))
        for rel, family in ((P + "GoldBerg/TrainStation/ChimneyTeleporter/ChimneyTeleporter.as", "ChimneyTeleporter"),
                            ("Cake/LevelSpecific/Clockwork/Actors/LastBoss/Events/SprintingEvent/ClockworkLastBossJumpToGrindInteraction.as", "ClockworkJumpToGrind")):
            text = patched(rel)
            self.assertIn(f'ItoCoop::CompanionPartFor(this, Player, "{family}"', text, rel)
            self.assertIn('ItoCoop::CanDoPart(', text, rel)
            self.assertNotIn("CanDrive", text, rel)

    def test_every_listed_dependency_seats_or_counts_without_assist_puzzle(self):
        for rel, family in ROSE_SEATS.items():
            added = "\n".join(line[1:] for line in diff_of(rel).splitlines() if line.startswith("+") and not line.startswith("+++"))
            self.assertIn("ItoCoop::CompanionPartFor(", added, rel)
            self.assertIn(f'"{family}"', added, rel)
            self.assertNotIn("ItoCoop::CompanionFor(", added, rel)

    def test_seats_are_released_through_the_original_paths(self):
        tv = patched(P + "PillowFort/TechDoubleInteract/TVHackingRemote.as")
        self.assertIn("SetCapabilityActionState(Other.bIsLeftInteraction ? n\"InteractingLeftTV\" : n\"InteractingRightTV\", EHazeActionState::Inactive);",
                      body(tv, "void ItoReleaseCompanion("))
        self.assertIn("ItoCoop::LeaveSeat(Companion);", body(patched(P + "Circus/SlingShot/SlingShot.as"), "void ItoReleaseCompanion("))
        self.assertIn("ItoCoop::LeaveSeat(PlayerCharacter, this);", patched(P + "Circus/Trapeze/TrapezeActor.as"), "only the trapeze it sits on frees the seat")
        leave = patched(P + "GoldBerg/RailCart/User/RailPumpCartUserLeaveCapability.as")
        self.assertIn('ItoCoop::CompanionFor(LeftCart, Player, "RailPumpCart", "the companion leaves the cart with the human", false)', leave)

    def test_an_empty_hamster_wheel_keeps_the_humans_angle(self):
        text = patched(WHEEL)
        self.assertIn('return HasBeenInteractedOnce && ItoCoop::Simplifies(this, "HamsterWheel");', body(text, "bool ItoHoldsAngle("))
        tick = body(text, "void Tick(")
        self.assertIn("else if (ItoHoldsAngle())\n\t\t{\n\t\t\tUpdateWheelBlueprint(DeltaTime);", tick)
        lock = "\n".join(blueprint(HAMSTER_WHEEL, "UpdateWheelBlueprint"))
        self.assertIn("SetCapabilityAttributeObject(LockedEggMarble(), ='LockInPlaceComponent'(), Sphere())", lock,
                      "the marble lock at either end lives in UpdateWheelBlueprint, so the held wheel keeps calling it")
        self.assertNotIn("EnterSeat", text)

    def test_the_kaleidoscope_turns_for_the_humans_handle_alone(self):
        text = patched(KALEIDO)
        self.assertIn("ItoCountHumanAsBoth(Player);", body(text, "void InteractionCompActivated("))
        self.assertIn('ItoCoop::HumanCountsForBoth(this, Player, "Kaleidoscope")', body(text, "void ItoCountHumanAsBoth("))
        self.assertIn("bBothPlayersInteracting = true;", body(original(KALEIDO), "void BothPlayersInteracting("))
        self.assertNotIn("CompanionPartFor", text)
        self.assertNotIn("EnterSeat", text)


class SharedPatchTests(unittest.TestCase):
    def test_patches_are_extension_only(self):
        for rel in PATCHES:
            self.assertEqual(patcher.is_extension_only(diff_of(rel)), [], rel)

    def test_no_new_cheat_or_save_path(self):
        for rel in (LEVER, PAD, WHEEL):
            text = patched(rel)
            for word in ("ItoNoclip", "ItoCheats", "SaveGame", "KillPlayer", "TeleportActor"):
                self.assertNotIn(word, text, f"{rel}: {word}")


if __name__ == "__main__":
    unittest.main()
