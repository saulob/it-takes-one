"""Campaign audit A8E593: the Spaced Out balance scale and size-based valve, the placed cooperative mechanism catalog behind the Debug HUD and the
Puzzle Report, the F10 menu without a checkpoint restart, and recovery after the pause menu's own restart.
Python mirrors reproduce the original weight rule with the solo change; pins check the gates and the original calls.
Runtime is tested manually.
"""
import math
import re
import unittest

from helpers import REAL_GAME, ROOT, patcher

import mechanism_catalog as mc
import ue_assets

SCRIPTS = ROOT / "mod" / "Script" / "ItTakesOne"
PATCHES = ROOT / "mod" / "patches"
SCALE = "Cake/LevelSpecific/PlayRoom/SpaceStation/SpaceBalanceScales.as"
PAKS = REAL_GAME / "Nuts" / "Content" / "Paks"
ROCKET = "Nuts/Content/Maps/PlayRoom/Spacestation/SpaceStation_Rocket_BP.umap"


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
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


# ---------------------------------------------------------------- balance scale mirror

PITCH_PER_PLAYER = 8.0
WEIGHT = {"Small": 0.1, "Medium": 1.0, "Large": 6.0}
BOUND = 52.0
HOLD = 3.0


class Player:
    def __init__(self, name, size="Medium", up=1.0, dead=False):
        self.name, self.size, self.up, self.dead = name, size, up, dead


def two_player_pitch(left, right):
    """ASpaceBalanceScales.Tick, both loops, as in the original."""
    desired_left = 0.0
    for player in left:
        desired_left = (desired_left - (PITCH_PER_PLAYER * player.up) * WEIGHT[player.size]) * player.up
    desired_right = 0.0
    for player in right:
        desired_right = desired_right + (PITCH_PER_PLAYER * player.up) * WEIGHT[player.size]
    return desired_left + desired_right


class SoloScale:
    """ItoSoloPitch of the patch."""

    def __init__(self, auto_companion=True):
        self.held = False
        self.until = 0.0
        self.counterweight_right = False
        self.auto_companion = auto_companion
        self.assist_window = False

    def pitch(self, left, right, human, now):
        original_pitch = two_player_pitch(left, right)
        if human is None or human.dead or WEIGHT[human.size] > WEIGHT["Medium"]:
            self.held = False
            return original_pitch
        on_left, on_right = human in left, human in right
        if on_left != on_right:
            joined = self.auto_companion or self.assist_window
            if not joined and not self.held:
                return original_pitch
            self.held = True
            self.counterweight_right = on_left
            self.until = now + HOLD
        elif not self.held or now > self.until:
            self.held = False
            return original_pitch
        counterweight = PITCH_PER_PLAYER * WEIGHT["Large"]
        pitch = counterweight if self.counterweight_right else -counterweight
        if on_left:
            pitch -= PITCH_PER_PLAYER * WEIGHT[human.size]
        if on_right:
            pitch += PITCH_PER_PLAYER * human.up * WEIGHT[human.size]
        return pitch


def clamp(pitch):
    return max(-BOUND, min(BOUND, pitch))


class BalanceScaleRuleTests(unittest.TestCase):
    def setUp(self):
        self.cody, self.may = Player("Cody"), Player("May")

    def test_two_player_reference_lifts_the_rider_with_a_large_cody(self):
        self.cody.size = "Large"
        self.assertEqual(two_player_pitch([self.cody], [self.may]), -40.0)
        self.assertEqual(two_player_pitch([self.may], [self.cody]), 40.0)
        self.cody.size = "Medium"
        self.assertEqual(two_player_pitch([self.cody], [self.may]), 0.0, "two medium players balance the scale")

    def test_human_may_rides_as_if_a_large_cody_stood_on_the_other_plate(self):
        scale = SoloScale()
        self.cody.size = "Large"
        reference = two_player_pitch([self.cody], [self.may])
        self.cody.size = "Medium"
        self.assertEqual(scale.pitch([], [self.may], self.may, 0.0), reference)
        self.assertEqual(scale.pitch([self.may], [], self.may, 0.0), -reference)

    def test_human_cody_rides_medium_or_small(self):
        scale = SoloScale()
        self.assertEqual(scale.pitch([], [self.cody], self.cody, 0.0), -40.0)
        self.cody.size = "Small"
        self.assertAlmostEqual(scale.pitch([], [self.cody], self.cody, 0.0), -47.2)

    def test_a_large_human_is_the_counterweight_and_keeps_the_original_rule(self):
        scale = SoloScale()
        self.cody.size = "Large"
        self.assertEqual(scale.pitch([self.cody], [], self.cody, 0.0), two_player_pitch([self.cody], []))
        self.assertEqual(scale.pitch([self.cody], [self.may], self.cody, 0.0), -40.0, "the companion on the far plate rides")

    def test_the_companion_on_any_plate_never_lowers_the_human(self):
        scale = SoloScale()
        alone = scale.pitch([], [self.may], self.may, 0.0)
        self.assertEqual(scale.pitch([], [self.may, self.cody], self.may, 0.1), alone)
        self.assertEqual(scale.pitch([self.cody], [self.may], self.may, 0.2), alone)

    def test_the_lift_stays_while_the_human_jumps_off_then_returns_to_rest(self):
        scale = SoloScale()
        scale.pitch([], [self.may], self.may, 10.0)
        self.assertEqual(scale.pitch([], [], self.may, 12.9), -48.0, "the counterweight stays, as a Large Cody would")
        self.assertEqual(scale.pitch([], [], self.may, 13.1), 0.0, "an empty scale returns to level")

    def test_death_or_no_human_falls_back_to_the_original_rule(self):
        scale = SoloScale()
        scale.pitch([], [self.may], self.may, 0.0)
        self.may.dead = True
        self.assertEqual(scale.pitch([], [self.may], self.may, 0.5), two_player_pitch([], [self.may]))
        self.assertFalse(scale.held, "a respawned human starts a new lift")
        self.assertEqual(scale.pitch([], [], None, 0.6), 0.0)

    def test_automatic_companion_off_waits_for_assist_then_keeps_the_lift(self):
        scale = SoloScale(auto_companion=False)
        self.assertEqual(scale.pitch([], [self.may], self.may, 0.0), 8.0, "original rule without a request")
        scale.assist_window = True
        self.assertEqual(scale.pitch([], [self.may], self.may, 1.0), -40.0)
        scale.assist_window = False
        self.assertEqual(scale.pitch([], [self.may], self.may, 30.0), -40.0, "kept while the human stays on the plate")

    def test_inverted_may_under_a_plate_stays_inside_the_bounds(self):
        scale = SoloScale()
        self.may.up = -1.0
        self.assertEqual(clamp(scale.pitch([], [self.may], self.may, 0.0)), -BOUND)
        self.assertEqual(scale.pitch([], [self.may], self.may, 0.0), two_player_pitch([], [self.may]) - 48.0)


class BalanceScalePatchTests(unittest.TestCase):
    def test_patch_is_extension_only_and_gated(self):
        self.assertEqual(patcher.is_extension_only(diff_of(SCALE)), [])
        text = added(SCALE)
        self.assertIn('ItoCoop::HumanOf(this, "BalanceScales")', text)
        self.assertIn('ItoCoop::CompanionPartFor(this, Human, "BalanceScales"', text)

    def test_mirror_matches_the_patched_function(self):
        function = body(patched(SCALE), "float ItoSoloPitch(")
        for statement in ("GetPlayerSizeWeightMultiplier(Human) > CharacterSizeWeightMultiplierValues.Medium",
                          "PlayersOnLeftPlatform.Contains(Human) && ItoIsOver(Human, ScalePlatformLeft)",
                          "PlayersOnRightPlatform.Contains(Human) && ItoIsOver(Human, ScalePlatformRight)",
                          "ItoCounterweightUntil = Now + 3.f;", "bItoCounterweightRight = bOnLeft;",
                          "if (!bJoined && !bItoCounterweight)", "else if (!bItoCounterweight || Now > ItoCounterweightUntil)",
                          "PitchPerPlayer * CharacterSizeWeightMultiplierValues.Large",
                          "Pitch -= PitchPerPlayer * GetPlayerSizeWeightMultiplier(Human);",
                          "Pitch += PitchPerPlayer * Human.MovementWorldUp.Z * GetPlayerSizeWeightMultiplier(Human);"):
            self.assertIn(statement, function)
        self.assertEqual(HOLD, 3.0)

    def test_solo_pitch_feeds_the_original_spring_before_it_moves(self):
        tick = body(patched(SCALE), "void Tick(")
        self.assertLess(tick.index("DesiredPitch = ItoSoloPitch(DesiredPitch);"), tick.index("PhysValue.SpringTowards(DesiredPitch, 8.f);"))
        self.assertIn("default CharacterSizeWeightMultiplierValues.Large = 6.f;", original(SCALE))
        self.assertIn("default PhysValue.UpperBound = 52.f;", original(SCALE))

    def test_plates_and_state_are_never_written(self):
        text = added(SCALE)
        for forbidden in ("PlayersOnLeftPlatform.Add", "PlayersOnRightPlatform.Add", "PhysValue.Value =", "SetRelativeRotation", "Remove("):
            self.assertNotIn(forbidden, text)


class BalanceScaleGeometryTests(unittest.TestCase):
    def test_the_lifted_plate_reaches_the_conductor_ledge(self):
        if not PAKS.is_dir():
            raise unittest.SkipTest("game paks not installed")
        package = ue_assets.Package(*ue_assets.read_asset(sorted(PAKS.glob("*.pak")), ROCKET))
        transforms = mc.Transforms(package)
        placed = {}
        for i, export in enumerate(package.exports, 1):
            if package.object_name(export["outer"]) == "PersistentLevel" and export["name"] in ("BP_SpaceBalanceScales_2", "BP_SpaceConductor6_8"):
                placed[export["name"]] = transforms.of(package.values(i)["RootComponent"])
        axes, scale, location = placed["BP_SpaceBalanceScales_2"]
        arm = 1500.0 * scale[1]
        lifted = location[2] + arm * math.sin(math.radians(40.0))
        ledge = placed["BP_SpaceConductor6_8"][2][2]
        self.assertLess(abs(lifted - ledge), 400.0, "a medium rider with the Large counterweight reaches the conductor ledge")
        self.assertLess(location[2] + arm * math.sin(math.radians(8.0)), ledge - 1000.0, "without the counterweight it does not")


# ---------------------------------------------------------------- Spaced Out green station: size-based valve

VALVE = "Cake/LevelSpecific/PlayRoom/SpaceStation/SizeBasedValve.as"
BOARD = "Cake/LevelSpecific/PlayRoom/SpaceStation/SpaceSpringBoard.as"
MAX_VALUE, INCREASE, DECAY = 50.0, 10.0, 225.0


class SoloValve:
    """ASizeBasedValve.Tick with ItoWindsForMay, and the board's launch on release."""

    def __init__(self, auto_companion=True, tension=1.0):
        self.value, self.release_at, self.resetting, self.launches = 0.0, 0.0, False, []
        self.auto_companion, self.assist, self.tension = auto_companion, False, tension

    def winds(self, may_human, on_board, now, dt):
        if self.resetting or not on_board:
            self.release_at = 0.0
            return False
        if not may_human or (not self.auto_companion and not self.assist):
            return False
        target = MAX_VALUE * self.tension
        self.value = min(self.value + INCREASE * dt, target)
        if self.value < target:
            return True
        if self.release_at == 0.0:
            self.release_at = now + 0.5
        if now < self.release_at:
            return True
        self.release_at = 0.0
        if self.value != 0.0:
            self.resetting = True
            self.launches.append(6000.0 * self.value / MAX_VALUE)
        return False

    def tick(self, now, dt, may_human=True, on_board=True, cody_turning=False):
        if not cody_turning and not self.winds(may_human, on_board, now, dt):
            self.value = max(self.value - DECAY * dt, 0.0)
        if self.resetting and self.value == 0.0:
            self.resetting = False


def run(valve, seconds, **state):
    now, dt = 0.0, 1.0 / 30.0
    while now < seconds:
        now += dt
        valve.tick(now, dt, **state)
    return valve


class SizeBasedValveRuleTests(unittest.TestCase):
    def test_human_may_on_the_board_is_launched_at_full_force(self):
        valve = run(SoloValve(), 6.0)
        self.assertEqual(valve.launches, [6000.0])

    def test_the_valve_drains_after_the_launch_and_rewinds_only_while_she_stays(self):
        valve = run(SoloValve(), 12.0)
        self.assertEqual(valve.launches, [6000.0, 6000.0])
        self.assertEqual(run(SoloValve(), 12.0, on_board=False).launches, [])

    def test_leaving_the_board_drains_the_valve_without_a_launch(self):
        valve = run(SoloValve(), 3.0)
        self.assertGreater(valve.value, 0.0)
        run(valve, 1.0, on_board=False)
        self.assertEqual((valve.value, valve.launches), (0.0, []))

    def test_a_human_cody_turns_the_valve_himself(self):
        self.assertEqual(run(SoloValve(), 6.0, may_human=False).launches, [])

    def test_automatic_companion_off_waits_for_assist(self):
        valve = run(SoloValve(auto_companion=False), 6.0)
        self.assertEqual(valve.launches, [])
        valve.assist = True
        self.assertEqual(run(valve, 6.0).launches, [6000.0])


class SizeBasedValvePatchTests(unittest.TestCase):
    def test_patch_is_extension_only_and_gated(self):
        self.assertEqual(patcher.is_extension_only(diff_of(VALVE)), [])
        self.assertIn('ItoCoop::CompanionPartFor(this, May, "SizeBasedValve"', added(VALVE))

    def test_mirror_matches_the_patched_valve(self):
        text = patched(VALVE)
        tick = body(text, "void Tick(")
        self.assertIn("if (!bInteracting && Game::GetCody().HasControl() && !ItoWindsForMay(DeltaTime))", tick)
        self.assertIn("SyncComponent.Value = FMath::FInterpConstantTo(SyncComponent.Value, 0.f, DeltaTime, 225.f);", tick)
        winds = body(text, "bool ItoWindsForMay(")
        for statement in ("TargetSpringBoard == nullptr || TargetSpringBoard.bResetting", "if (!ItoIsOnBoard(May))",
                          "ItoTension >= 0.f && Now - ItoOffBoardSince < ItoBoardGrace && !May.IsPlayerDead()",
                          "const float Target = MaxValue * ItoTension;",
                          "FMath::FInterpConstantTo(SyncComponent.Value, Target, DeltaTime, IncreaseValueSpeed)",
                          "ItoReleaseAt = Now + 0.5f;", "bValveReleased = true;", "TargetSpringBoard.ValveReleased();"):
            self.assertIn(statement, winds)
        board = original(BOARD)
        self.assertIn("LaunchAlpha = CurrentTension;", board)
        self.assertIn("if (Hit.Actor == Game::GetMay() && !bMayLaunchedThisReset)", board)
        self.assertIn("float LaunchForce = FMath::Lerp(0.f, 6000.f, LaunchAlpha);", board)

    def test_the_human_must_stand_on_the_board_alive(self):
        on_board = body(patched(VALVE), "bool ItoIsOnBoard(")
        self.assertIn("May.IsPlayerDead()", on_board)
        self.assertIn("TargetSpringBoard.BoardMesh.WorldLocation", on_board)

    def test_the_original_release_path_is_untouched(self):
        self.assertIn("TargetSpringBoard.ValveReleased();", body(original(VALVE), "void NetReleaseValve("))
        self.assertNotIn("NetReleaseValve", added(VALVE))

    def test_placed_valve_values_match_the_mirror(self):
        if not PAKS.is_dir():
            raise unittest.SkipTest("game paks not installed")
        package = ue_assets.Package(*ue_assets.read_asset(sorted(PAKS.glob("*.pak")),
                                    "Nuts/Content/Blueprints/LevelSpecific/PlayRoom/SpaceStation/SideScroller/BP_SizeBasedValve.uasset"))
        defaults = next(package.values(i) for i, e in enumerate(package.exports, 1) if e["name"] == "Default__BP_SizeBasedValve_C")
        self.assertEqual((defaults["MaxValue"], defaults["IncreaseValueSpeed"]), (MAX_VALUE, INCREASE))


# ---------------------------------------------------------------- Rose's Room and Music partners

PILLOW = "Cake/LevelSpecific/Hopscotch/SwapPillow.as"
UFO = "Cake/LevelSpecific/PlayRoom/SpaceStation/MoonBaboonFight/ControlUFOCapability.as"
VOLUME = "Cake/LevelSpecific/Music/LevelMechanics/Backstage/MassiveSpeaker/MassiveSpeakerVolumeControl.as"
VOLUME_PLAYER = "Cake/LevelSpecific/Music/LevelMechanics/Backstage/MassiveSpeaker/MassiveSpeakerVolumeControlPlayerCapability.as"
EAT = "Cake/LevelSpecific/Music/LevelMechanics/Backstage/SilentRoom/Capabilities/MurderMicrophoneEatPlayerCapability.as"
LASER = "Cake/LevelSpecific/Music/LevelMechanics/Backstage/StudioAPuzzle/StudioALaser.as"
PARTNER_PATCHES = (PILLOW, UFO, VOLUME, VOLUME_PLAYER, EAT, LASER, VALVE)


class Pillows:
    """ASwapPillow with ItoLatch and ItoReleaseOlderLatches: flipped while stood on or while the human's newest latch."""

    def __init__(self, count):
        self.on, self.latched, self.time, self.now = [0] * count, [False] * count, [0.0] * count, 0.0

    def land(self, index):
        self.now += 1.0
        self.on[index] += 1
        self.latched[index] = False
        newest = max((i for i in range(len(self.on)) if self.latched[i]), key=lambda i: self.time[i], default=None)
        for i in range(len(self.on)):
            if self.latched[i] and i != newest:
                self.latched[i] = False

    def leave(self, index):
        self.now += 1.0
        self.on[index] -= 1
        if self.on[index] == 0:
            self.latched[index], self.time[index] = True, self.now

    def flipped(self):
        return [i for i in range(len(self.on)) if self.on[i] or self.latched[i]]


class PartnerPatchTests(unittest.TestCase):
    def test_patches_are_extension_only(self):
        for rel in PARTNER_PATCHES:
            self.assertEqual(patcher.is_extension_only(diff_of(rel)), [], rel)

    def test_at_most_two_pillows_stay_flipped_as_with_two_players(self):
        pillows = Pillows(4)
        pillows.land(0)
        pillows.leave(0)
        pillows.land(1)
        self.assertEqual(pillows.flipped(), [0, 1])
        pillows.leave(1)
        pillows.land(2)
        self.assertEqual(pillows.flipped(), [1, 2])
        pillows.leave(2)
        pillows.land(1)
        self.assertEqual(pillows.flipped(), [1, 2])

    def test_pillow_patch_matches_the_mirror(self):
        text = patched(PILLOW)
        leave = body(text, "void PlayerLeftActor(")
        self.assertLess(leave.index("ItoLatch(Player)"), leave.index("SwapTimeline.Reverse();"))
        self.assertIn('ItoCoop::HumanCountsForBoth(this, Player, "SwapPillow")', body(text, "bool ItoLatch("))
        older = body(text, "void ItoReleaseOlderLatches(")
        self.assertLess(older.index("ItoSolo::IsHuman(Player)"), older.index("Gameplay::GetAllActorsOfClass(ASwapPillow::StaticClass(), Pillows);"))
        release = body(text, "void ItoRelease()")
        self.assertIn("if (AmountOfPlayersOnPlatform != 0 || !bCanBeChanged)", release)
        self.assertIn("ConnectedSwapPillow.SwapTimeline.Reverse();", release)

    def test_companion_may_steers_the_ufo_toward_the_baboon_for_a_human_cody(self):
        text = patched(UFO)
        pilot = body(text, "FVector ItoCompanionPilot(")
        self.assertIn('!ItoSolo::IsCompanion(Player) || ItoCoop::HumanOf(UfoActor, "MoonBaboonArcade") != Game::GetCody()', pilot)
        self.assertIn("ItoConfig::IsOn(ItoConfig::AutoCompanion) || ItoAssist::IsAssistWindowOpen()", pilot)
        self.assertIn("FVector Steer = FVector(Local.Y, Local.X, 0.f);", pilot)
        movement = original("Cake/LevelSpecific/PlayRoom/SpaceStation/MoonBaboonFight/UFOMovementCapability.as")
        self.assertIn("(Owner.ActorForwardVector * LerpedPlayerMovementInput.Y * 3000.f) + (Owner.ActorRightVector * LerpedPlayerMovementInput.X * 3000.f)", movement)
        self.assertIn("ItoCoop::LeaveSeat(Player);", text)

    def test_massive_speaker_volume_for_both_humans(self):
        volume = patched(VOLUME)
        self.assertLess(body(volume, "void OnInteractionActivated(").index("if (ItoHandToCompanion(Player))"),
                        body(volume, "void OnInteractionActivated(").index("PushingPlayer = Player;"))
        hand = body(volume, "bool ItoHandToCompanion(")
        self.assertIn('ItoCoop::CompanionPartFor(this, Player, "MassiveSpeakerVolume"', hand)
        self.assertIn("Interaction.StartActivating(Pusher);", hand)
        sings = body(volume, "void ItoCompanionSings(")
        self.assertIn("GetProgressPercentage() <= 0.9f", sings)
        self.assertIn("Microphone.SongReaction.PowerfulSongImpact(Info);", sings)
        player = patched(VOLUME_PLAYER)
        self.assertIn("return VolumeController.ActorForwardVector;", body(player, "FVector ItoCompanionPush("))
        self.assertIn("!ItoCoop::IsAvailable(Human) || Human.ActorLocation.Distance(VolumeController.ActorLocation) > 6000.f",
                      body(player, "bool ItoCompanionReleases("))

    def test_studio_hazards_spare_only_what_cannot_be_played_alone(self):
        eat = patched(EAT)
        self.assertLess(body(eat, "private void StartEatingPlayer(").index("if (ItoSparesCompanion())"),
                        body(eat, "private void StartEatingPlayer(").index("EGodMode GodMode = GetGodMode(Player);"))
        self.assertIn('!ItoSolo::IsCompanion(Player) || !ItoSolo::ShouldAdapt(Snake, "CompanionHazardGuard")', body(eat, "bool ItoSparesCompanion("))
        laser = patched(LASER)
        self.assertIn("if(IntersectsWithPlayer(Game::GetMay()) && LaserLength >= 10.f && !ItoShieldCoversMay()", laser)
        self.assertIn('return !bShouldMove && ItoCoop::HumanCountsForBoth(this, Game::GetMay(), "CymbalShieldCover");', laser)


# ---------------------------------------------------------------- placed cooperative mechanisms

class CoopCatalogTests(unittest.TestCase):
    MECHANISMS = source("ItoMechanisms.as")
    PUZZLE = source("ItoPuzzle.as")
    REPORT = source("ItoReport.as")

    def test_every_class_of_the_table_is_a_real_script_class(self):
        root = REAL_GAME / "Nuts" / "Script"
        if not root.is_dir():
            raise unittest.SkipTest("game scripts not installed")
        text = "\n".join(path.read_text(encoding="utf-8", errors="replace") for path in root.rglob("*.as") if "ItTakesOne" not in path.parts)
        missing = [name for name in mc.COOP_CLASSES if not re.search(r"\bclass [AU]?" + name + r"\b", text)]
        self.assertEqual(missing, [])

    def test_every_entry_names_a_dependency_and_an_adaptation(self):
        for name, (dependency, adaptation) in mc.COOP_CLASSES.items():
            self.assertTrue(dependency and adaptation, name)
            self.assertNotIn('"', dependency + adaptation)

    def test_blueprint_parents_resolve_to_the_script_class(self):
        class Package:
            def __init__(self, imports, exports):
                self.imports, self.exports = imports, exports

            def object_name(self, index):
                return self.imports[-index - 1]["name"] if index < 0 else self.exports[index - 1]["name"]

        level = Package([{"name": "/Game/BP/BP_Child", "outer": 0}, {"name": "BP_Child_C", "outer": -1}], [])
        child = Package([{"name": "/Game/BP/BP_Parent", "outer": 0}, {"name": "BP_Parent_C", "outer": -1}],
                        [{"name": "BP_Child_C", "super": -2}])
        parent = Package([{"name": "/Script/Angelscript", "outer": 0}, {"name": "SpaceBalanceScales", "outer": -1}],
                         [{"name": "BP_Parent_C", "super": -2}])
        packages = {"Nuts/Content/BP/BP_Child.uasset": child, "Nuts/Content/BP/BP_Parent.uasset": parent}

        class Pak:
            def read(self, path):
                return path

        ancestors = mc.ScriptAncestors({path: Pak() for path in packages})
        original_package = ue_assets.Package
        ue_assets.Package = lambda header, _exports: packages[header]
        try:
            self.assertEqual(ancestors.of(level, -2), "SpaceBalanceScales")
        finally:
            ue_assets.Package = original_package

    def test_the_real_scale_is_catalogued(self):
        if not PAKS.is_dir():
            raise unittest.SkipTest("game paks not installed")
        catalog = mc.Catalog("test")
        paks = [ue_assets.Pak(path) for path in sorted(PAKS.glob("*.pak"))]
        try:
            mc.coop_catalog(paks, ["SpaceStation_Rocket_BP"], catalog)
        finally:
            for pak in paks:
                pak.close()
        self.assertIn(("/Game/Maps/PlayRoom/Spacestation/SpaceStation_Rocket_BP", "BP_SpaceBalanceScales_2", "SpaceBalanceScales"), catalog.coops)

    def test_rendered_rows_are_loaded_and_resolved_by_placement(self):
        text = mc.render(mc.example())
        self.assertIn('Rows.Add(CoopRow("/Game/Maps/Example/Example_BP", "Scale_N", "SpaceBalanceScales"));', text)
        self.assertIn("Rows.Add(CoopClassRow(\"SpaceBalanceScales\"", text)
        self.assertIn("ItoMechanismCatalog::CoopMechanisms(State.Coops);", self.MECHANISMS)
        self.assertIn("ItoMechanismCatalog::CoopClasses(State.CoopClasses);", self.MECHANISMS)
        resolve = body(self.MECHANISMS, "void ResolveCoops(")
        self.assertIn("FindObject(nullptr, PlacedPath(Row.Level, Row.Actor))", resolve)
        self.assertIn("Now - State.CoopResolvedAt < 3.f", resolve)

    def test_hud_and_report_name_a_known_mechanism_instead_of_none(self):
        identify = body(self.PUZZLE, "bool Identify(")
        self.assertLess(identify.index("AActor Near = Nearby(Human);"), identify.index("ItoMechanisms::NearestCoop(Human.ActorLocation, NearbyReach, NearbyHeight, Coop, SectionHint(CurrentProgress().Checkpoint))"))
        self.assertIn("ItoMechanisms::CoopOf(Mechanism, Coop)", body(self.PUZZLE, "FString AdapterOf("))
        self.assertIn('Line.Contains("; solo: none")', self.REPORT)
        self.assertIn('"known_mechanism"', self.REPORT)
        self.assertIn('"; solo: " + Class.Adaptation', body(self.MECHANISMS, "void CoopAround("))
        self.assertIn('return "mechanism without adapter";', body(self.PUZZLE, "FString Status("))


# ---------------------------------------------------------------- F10 menu and recovery

class MenuWithoutRestartTests(unittest.TestCase):
    MENU = source("ItoMenu.as")

    def test_the_f10_menu_has_no_checkpoint_restart(self):
        for forbidden in ("Restart", "Menu_CheckpointRestart", "PendingCheckpoint", "bConfirmRestart", "CheckpointId"):
            self.assertNotIn(forbidden, self.MENU)
        actions = re.findall(r'AddRow\(Rows, EItoMenuRow::Action, "([^"]+)"', self.MENU)
        self.assertEqual(actions, ["Reset to Defaults", "Close Menu"], "the shortcut rows are informational")

    def test_the_pause_menu_keeps_its_own_restart(self):
        self.assertIn("Progress::Menu_CheckpointRestart();", original("Rice/PauseMenu/PauseMenu.as"))

    def test_the_held_death_guard_is_kept(self):
        guard = source("ItoRespawnGuard.as")
        self.assertIn("TriggerPlayersGameOver", guard)
        self.assertIn("const float Grace = 8.f;", guard)


class RestartRecoveryTests(unittest.TestCase):
    def test_a_task_on_a_mechanism_unloaded_by_a_restart_ends(self):
        busy = body(source("ItoAssist.as"), "bool IsBusy(")
        self.assertIn("if (!System::IsValid(State.Mechanism))", busy)

    def test_the_crossing_platform_releases_the_companion_when_its_level_unloads(self):
        text = added("Cake/LevelSpecific/PlayRoom/SpaceStation/SpaceSideScrollerPlatform.as")
        end_play = body(text, "void EndPlay(")
        self.assertIn("ItoReleasePassenger();", end_play)
        self.assertIn('Rider.UnblockCapabilities(n"Respawn", this);', end_play)

    def test_every_patch_that_blocks_or_attaches_also_releases(self):
        for path in PATCHES.rglob("*.diff"):
            text = "\n".join(line for line in path.read_text(encoding="utf-8").splitlines() if line.startswith("+"))
            blocks = len(re.findall(r"[^n]BlockCapabilities\(|AttachToComponent\(|AttachToActor\(", text))
            if blocks:
                self.assertTrue(re.search(r"UnblockCapabilities\(|DetachFromActor\(", text), path.name)


if __name__ == "__main__":
    unittest.main()
