"""Spaced Out (F6C829): in the green side-scroller the accordion ground-pound platforms, the companion's regroup on its own gravity side and
the size-based valve's launch tension; in the purple station the door button May reaches from the plasma ball and the cube she pushes up
the wall under Cody. Mirrors follow the original rules with the solo change and replay the co-op sequences of the Chapter 3
walkthrough; level pins read the placed instances. Runtime is tested manually.
"""
import math
import unittest

from helpers import REAL_GAME, ROOT, patcher

import mechanism_catalog as mc
import ue_assets

SCRIPTS = ROOT / "mod" / "Script" / "ItTakesOne"
PATCHES = ROOT / "mod" / "patches"
PAKS = REAL_GAME / "Nuts" / "Content" / "Paks"
LEVEL = "Nuts/Content/Maps/PlayRoom/Spacestation/SpaceStation_BalanceScales_BP.umap"
PURPLE = "Nuts/Content/Maps/PlayRoom/Spacestation/SpaceStation_PlasmaBall_BP.umap"
BALL = "Cake/LevelSpecific/PlayRoom/SpaceStation/PlasmaBall.as"
CUBE = "Cake/LevelSpecific/PlayRoom/SpaceStation/PushableSpaceBlock.as"
BUTTON = "Vino/Buttons/OneShotButton.as"
PLATFORM = "Cake/LevelSpecific/PlayRoom/SpaceStation/TwoSidedGroundPoundPlatform.as"
VALVE = "Cake/LevelSpecific/PlayRoom/SpaceStation/SizeBasedValve.as"
BOARD = "Cake/LevelSpecific/PlayRoom/SpaceStation/SpaceSpringBoard.as"
CAGE_REACH, OWN_SIDE_PLANE, OWN_SIDE_AHEAD, LANDING_SHARE, FULL_LAUNCH = 500.0, 80.0, 600.0, 0.7, 6000.0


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


_LEVELS = {}


def placed(level=LEVEL):
    """name -> (class, values, (axes, scale, location)) for the level's PersistentLevel actors."""
    if not PAKS.is_dir():
        raise unittest.SkipTest("game paks not installed")
    if level not in _LEVELS:
        package = ue_assets.Package(*ue_assets.read_asset(sorted(PAKS.glob("*.pak")), level))
        transforms = mc.Transforms(package)
        actors = _LEVELS[level] = {}
        for i, export in enumerate(package.exports, 1):
            if package.object_name(export["outer"]) != "PersistentLevel":
                continue
            values = package.values(i)
            try:
                transform = transforms.of(values["RootComponent"])
            except (KeyError, ValueError, TypeError):
                continue
            actors[export["name"]] = (package.object_name(export["class"]), values, transform)
    return _LEVELS[level]


# ---------------------------------------------------------------- accordion (TwoSidedGroundPoundPlatform)

class Platform:
    def __init__(self, x, at_top, extra=False):
        self.x, self.at_top, self.extra, self.pounder = x, at_top, extra, None


def counts_for_both(player, human, solo):
    return solo and player == human


def ground_pound(platforms, platform, player, human=None, solo=True, small=False):
    """Patched GroundPounded, then FinishMovePlatform once the move completes."""
    platform.pounder = player
    partner_side = platform.at_top if player == "May" else not platform.at_top
    if partner_side and counts_for_both(player, human, solo):
        return finish(platforms, platform, human, solo)
    if player == "May" and platform.at_top:
        return False
    if player == "Cody" and (not platform.at_top or small):
        return False
    return finish(platforms, platform, human, solo)


def finish(platforms, platform, human, solo):
    platform.at_top = not platform.at_top
    if platform.at_top and platform.pounder == "May" and counts_for_both("May", human, solo):
        platform.pounder = None
        for cage in platforms:
            if cage is not platform and cage.extra and cage.at_top and abs(cage.x - platform.x) <= CAGE_REACH:
                cage.at_top = False
    return True


def accordion():
    """The three placed platforms: P1 up, P2 down, P3 the up cage."""
    return [Platform(37720.0, True), Platform(38095.0, False), Platform(38470.0, True, extra=True)]


def passage_open(platforms):
    return [p.at_top for p in platforms] == [False, True, False]


class AccordionRuleTests(unittest.TestCase):
    def test_the_walkthrough_sequence_opens_the_passage_in_coop(self):
        platforms = accordion()
        p1, p2, p3 = platforms
        self.assertTrue(ground_pound(platforms, p1, "Cody", solo=False))
        self.assertTrue(ground_pound(platforms, p2, "May", solo=False))
        self.assertTrue(ground_pound(platforms, p3, "Cody", solo=False))
        self.assertTrue(passage_open(platforms))

    def test_each_platform_needs_the_other_character_in_coop(self):
        platforms = accordion()
        p1, p2, p3 = platforms
        self.assertFalse(ground_pound(platforms, p1, "May", solo=False))
        self.assertFalse(ground_pound(platforms, p2, "Cody", solo=False))
        self.assertFalse(ground_pound(platforms, p3, "May", solo=False))
        self.assertEqual([p.at_top for p in platforms], [True, False, True])

    def test_a_human_cody_opens_it_alone_in_the_walkthrough_order(self):
        platforms = accordion()
        for platform in platforms:
            self.assertTrue(ground_pound(platforms, platform, "Cody", human="Cody"))
        self.assertTrue(passage_open(platforms))

    def test_a_human_may_opens_it_alone_and_the_cage_follows_her_push(self):
        platforms = accordion()
        p1, p2, p3 = platforms
        self.assertTrue(ground_pound(platforms, p1, "May", human="May"))
        self.assertTrue(ground_pound(platforms, p2, "May", human="May"))
        self.assertFalse(p3.at_top, "Cody's pound of the cage while May's push carries him")
        self.assertTrue(passage_open(platforms))

    def test_the_companion_pounding_does_not_count_for_both(self):
        platforms = accordion()
        self.assertFalse(ground_pound(platforms, platforms[1], "Cody", human="May"))
        self.assertFalse(ground_pound(platforms, platforms[0], "May", human="Cody"))

    def test_a_small_cody_still_cannot_lower_a_raised_platform(self):
        platforms = accordion()
        self.assertFalse(ground_pound(platforms, platforms[0], "Cody", human="Cody", small=True))
        self.assertTrue(ground_pound(platforms, platforms[1], "Cody", human="Cody", small=True), "a push from below ignores Cody's size")


class AccordionPatchTests(unittest.TestCase):
    def test_patch_is_extension_only_and_gated(self):
        self.assertEqual(patcher.is_extension_only(diff_of(PLATFORM)), [])
        text = added(PLATFORM)
        self.assertEqual(text.count('ItoCoop::HumanCountsForBoth(this, Player, "TwoSidedGroundPound")'), 1)
        self.assertEqual(text.count('ItoCoop::HumanCountsForBoth(this, ItoPounder, "TwoSidedGroundPound")'), 1)

    def test_original_rules_match_the_mirror(self):
        pounded = body(original(PLATFORM), "void GroundPounded(")
        for statement in ("if (Player == Game::GetMay())", "if (bAtTop)\n\t\t\t\treturn;", "if (!bAtTop)\n\t\t\t\treturn;",
                          "ChangeSizeComp.CurrentSize == ECharacterSize::Small", "MovePlatformTimeLike.PlayFromStart();",
                          "OnGroundPounded.Broadcast();"):
            self.assertIn(statement, pounded)
        self.assertIn("bAtTop = !bAtTop;", body(original(PLATFORM), "void FinishMovePlatform("))

    def test_mirror_matches_the_patched_platform(self):
        text = patched(PLATFORM)
        pounded = body(text, "void GroundPounded(")
        self.assertLess(pounded.index("ItoPounder = Player;"), pounded.index("if (ItoPoundForPartner(Player))"))
        self.assertLess(pounded.index("if (ItoPoundForPartner(Player))"), pounded.index("if (Player == Game::GetMay())"))
        partner = body(text, "bool ItoPoundForPartner(")
        self.assertIn("const bool bPartnerSide = Player.IsMay() ? bAtTop : !bAtTop;", partner)
        self.assertIn("MovePlatformTimeLike.IsPlaying()", partner)
        finish_move = body(text, "void FinishMovePlatform(")
        self.assertLess(finish_move.index("bAtTop = !bAtTop;"), finish_move.index("ItoPoundCageForMay();"))
        cage = body(text, "void ItoPoundCageForMay(")
        for statement in ("!bAtTop || ItoPounder == nullptr || !ItoPounder.IsMay()", "Cage.bExtraPlatform && Cage.bAtTop",
                          "!Cage.MovePlatformTimeLike.IsPlaying()", "Cage.ActorLocation.Distance(ActorLocation) <= ItoCageReach", "Cage.ItoMove();"):
            self.assertIn(statement, cage)
        self.assertIn("const float ItoCageReach = 500.f;", text)
        move = body(text, "void ItoMove(")
        for statement in ("HazeAkComp.HazePostEvent(StartAudioEvent);", "MovePlatformTimeLike.PlayFromStart();", "OnGroundPounded.Broadcast();"):
            self.assertIn(statement, move)

    def test_platform_state_is_never_written_directly(self):
        text = added(PLATFORM)
        for forbidden in ("bAtTop =", "SetRelativeLocation", "PhysValue."):
            self.assertNotIn(forbidden, text)

    def test_placed_platforms_match_the_mirror(self):
        level = placed()
        expected = {"BP_TwoSidedGroundPoundPlatform_2": (37720.0, True, False),
                    "BP_TwoSidedGroundPoundPlatform2_2": (38095.0, False, False),
                    "BP_TwoSidedGroundPoundPlatform3": (38470.0, True, True)}
        for name, (x, at_top, extra) in expected.items():
            _, values, (_, _, location) = level[name]
            self.assertEqual((location[0], values.get("bAtTop", True), values.get("bExtraPlatform", False)), (x, at_top, extra), name)
        cage = level["BP_TwoSidedGroundPoundPlatform3"][2][2]
        self.assertLessEqual(abs(cage[0] - level["BP_TwoSidedGroundPoundPlatform2_2"][2][2][0]), CAGE_REACH)
        self.assertGreater(abs(cage[0] - level["BP_TwoSidedGroundPoundPlatform_2"][2][2][0]), CAGE_REACH - 200.0)


# ---------------------------------------------------------------- companion on its own gravity side

def checkpoints():
    """(name, character, up z, location) for every placed character checkpoint."""
    rows = []
    for name, (cls, values, (axes, _, location)) in placed().items():
        if cls != "Checkpoint":
            continue
        may, cody = values.get("bCanMayUse", True), values.get("bCanCodyUse", True)
        rows.append((name, "May" if may and not cody else "Cody" if cody and not may else "both", axes[2][2], location))
    return rows


def lane(character):
    return placed()["PlaneLockActor_" + character][2][2][1]


def own_side_checkpoint(character, up_z, at, human_x):
    """OwnSideCheckpoint along the side-scroller's X axis, the human ahead."""
    best, found = 0.0, None
    for name, who, checkpoint_up, location in checkpoints():
        if who == ("Cody" if character == "May" else "May"):
            continue
        if checkpoint_up * up_z < 0.9 or abs(location[1] - lane(character)) > OWN_SIDE_PLANE:
            continue
        progress = location[0] - at
        if progress <= best or progress > (human_x - at) + OWN_SIDE_AHEAD:
            continue
        best, found = progress, name
    return found


class OwnSideRegroupTests(unittest.TestCase):
    COMPANION = source("ItoCompanionCapability.as")

    def test_plane_locked_players_regroup_on_their_own_side(self):
        tick = body(self.COMPANION, "void TickActive(")
        branch = tick[tick.index("if (!SharesGravity(Human))"):]
        branch = branch[:branch.index("return;")]
        condition = "if (ItoGravity::NeedsOwnSurface(Player, Human, Need) || (IsPlaneLocked(Player) && IsPlaneLocked(Human)))"
        self.assertLess(branch.index(condition), branch.index("RegroupOnOwnSide(Human, DeltaTime);"))
        rest = tick[tick.index("if (!SharesGravity(Human))"):]
        self.assertLess(rest.index("RegroupOnOwnSide(Human, DeltaTime);"), rest.index("TakeHumanGravityWhenLeft(Human, DeltaTime);"))
        self.assertIn("Lock.IsActiveltyConstraining()", body(self.COMPANION, "bool IsPlaneLocked("))

    def test_the_regroup_never_forces_the_human_world_up(self):
        for name in ("void RegroupOnOwnSide(", "bool OwnSideCheckpoint("):
            self.assertNotIn("ForcedWorldUp", body(self.COMPANION, name))

    def test_regroup_waits_like_the_other_recoveries(self):
        regroup = body(self.COMPANION, "void RegroupOnOwnSide(")
        for statement in ("Player.MovementWorldUp.CrossProduct(Lock.Constraint.Plane.Normal)", "FMath::Abs(Gap) < OwnSideGap",
                          "FarTime < FarTimeBeforeTeleport || Cooldown > 0.f", "Cooldown = TeleportCooldown;", "MoveTo(Target,"):
            self.assertIn(statement, regroup)

    def test_mirror_matches_the_checkpoint_filter(self):
        choose = body(self.COMPANION, "bool OwnSideCheckpoint(")
        own = body(self.COMPANION, "bool IsOwnCheckpoint(")
        for statement in ("Player.IsMay() ? !Checkpoint.bCanMayUse : !Checkpoint.bCanCodyUse",
                          "Checkpoint.ActorUpVector.DotProduct(Up) < 0.9f",
                          "Lock == nullptr || FMath::Abs(Lock.Constraint.Plane.Normal.DotProduct(OutLocation - Lock.Constraint.Plane.Origin)) <= OwnSidePlane",
                          "Checkpoint.GetPositionForPlayer(Player)"):
            self.assertIn(statement, own)
        self.assertIn("IsOwnCheckpoint(Cast<ACheckpoint>(Actor), Up, Lock, Location, Rotation)", choose)
        self.assertIn("Progress <= Best || Progress > HumanProgress + OwnSideAhead || !HasFloorBelow(Location, Why, nullptr, Up)", choose)
        self.assertIn("OwnSideCheckpoint(Lock, Player.MovementWorldUp, Ahead, FMath::Abs(Gap), Target)", body(self.COMPANION, "void RegroupOnOwnSide("))
        for constant in ("const float OwnSidePlane = 80.f;", "const float OwnSideAhead = 600.f;"):
            self.assertIn(constant, self.COMPANION)

    def test_may_walks_the_undersides_by_design(self):
        inverted = [row for row in checkpoints() if row[1] == "May" and row[3][0] > 24090.0]
        self.assertGreaterEqual(len(inverted), 8)
        for name, _, up_z, location in inverted:
            self.assertAlmostEqual(up_z, -1.0, places=6, msg=name)
            self.assertLessEqual(abs(location[1] - lane("May")), OWN_SIDE_PLANE, name)
        for name, _, up_z, location in (row for row in checkpoints() if row[1] == "Cody" and row[3][0] > 24000.0):
            self.assertAlmostEqual(up_z, 1.0, places=6, msg=name)

    def test_companion_may_left_at_the_accordion_regroups_inverted_by_the_valve(self):
        self.assertEqual(own_side_checkpoint("May", -1.0, 37700.0, 48300.0), "Checkpoint16")

    def test_companion_cody_left_at_the_platform_regroups_by_the_double_box(self):
        self.assertEqual(own_side_checkpoint("Cody", 1.0, 29750.0, 51700.0), "Checkpoint25")

    def test_no_checkpoint_past_the_human_is_taken(self):
        self.assertEqual(own_side_checkpoint("May", -1.0, 37700.0, 40400.0), "Checkpoint24")
        self.assertIsNone(own_side_checkpoint("May", -1.0, 37700.0, 39000.0))

    def test_an_upright_companion_may_never_takes_an_inverted_checkpoint(self):
        self.assertIsNone(own_side_checkpoint("May", 1.0, 30000.0, 52000.0))


# ---------------------------------------------------------------- valve and inverted spring board

def apex(tension, gravity):
    speed = FULL_LAUNCH * tension
    return speed * speed / (2.0 * gravity)


def launch_tension(drop, gravity):
    return min(max(math.sqrt(2.0 * gravity * drop * LANDING_SHARE) / FULL_LAUNCH, 0.1), 1.0)


class SpringBoardLaunchTests(unittest.TestCase):
    def test_the_board_is_mounted_upside_down_above_the_death_volume(self):
        level = placed()
        axes, _, board = level["BP_SpaceSpringBoard"][2]
        self.assertAlmostEqual(axes[2][2], -1.0, places=6)
        death = level["DeathVolume23_5"][2][2]
        self.assertLess(abs(death[0] - board[0]), 100.0)
        self.assertGreater(board[2] - death[2], 1500.0)

    def test_a_full_launch_reaches_the_death_volume_and_the_computed_one_stops_short(self):
        level = placed()
        drop = level["BP_SpaceSpringBoard"][2][2][2] - level["DeathVolume23_5"][2][2][2]
        for gravity in (980.0, 2000.0, 3600.0, 6000.0):
            self.assertGreater(apex(1.0, gravity), drop, gravity)
            tension = launch_tension(drop, gravity)
            self.assertLess(tension, 1.0)
            self.assertAlmostEqual(apex(tension, gravity), drop * LANDING_SHARE, delta=1.0)

    def test_the_board_check_follows_the_board_up(self):
        on_board = body(patched(VALVE), "bool ItoIsOnBoard(")
        self.assertIn("const FVector Up = TargetSpringBoard.ActorUpVector;", on_board)
        self.assertIn("Math::ConstrainVectorToPlane(Offset, Up).Size() < 200.f", on_board)
        self.assertNotIn(".Z", on_board)

    def test_mirror_matches_the_patched_tension(self):
        text = patched(VALVE)
        tension = body(text, "float ItoLaunchTension(")
        for statement in ("const FVector Up = May.MovementWorldUp;", "May.ActorLocation + Up * 5000.f",
                          "Drop.DotProduct(Up) * ItoLandingShare", "FMath::Sqrt(2.f * Movement.GetGravityMagnitude() * Depth) / ItoFullLaunch, 0.1f, 1.f"):
            self.assertIn(statement, tension)
        self.assertIn("const float ItoFullLaunch = 6000.f;", text)
        self.assertIn("const float ItoLandingShare = 0.7f;", text)
        winds = body(text, "bool ItoWindsForMay(")
        self.assertLess(winds.index("ItoTension = -1.f;"), winds.index("ItoCoop::CompanionPartFor("))
        self.assertIn("if (ItoTension < 0.f)\n\t\t\tItoTension = ItoLaunchTension(May);", winds)

    def test_the_board_launches_along_may_up_from_the_release_tension(self):
        board = original(BOARD)
        self.assertIn("LaunchAlpha = CurrentTension;", board)
        self.assertIn("float LaunchForce = FMath::Lerp(0.f, 6000.f, LaunchAlpha);", board)
        self.assertIn("MovementWorldUp", body(board, "void LaunchMay("))



# ---------------------------------------------------------------- purple station: plasma ball door button and space cube

BUTTON_REACH, BUTTON_ABOVE, BUTTON_SEARCH = 1000.0, 400.0, 6000.0
CUBE_SPEED, CODY_WEIGHT, CLEAR_OF_CUBE = 400.0, 600.0, 300.0


class PlasmaBallButtonTests(unittest.TestCase):
    def test_patch_is_extension_only_and_gated(self):
        self.assertEqual(patcher.is_extension_only(diff_of(BALL)), [])
        self.assertIn('ItoCoop::HumanCountsForBoth(this, Game::GetCody(), "PlasmaBallDoorButton")', added(BALL))

    def test_the_button_is_pressed_through_its_own_used_state_and_event(self):
        text = patched(BALL)
        press = body(text, "void ItoPressDoorButtonForMay(")
        for statement in ("bItoDoorButtonPressed || !bInteracting", "Offset.Z < ItoButtonAbove",
                          "Math::ConstrainVectorToPlane(Offset, FVector::UpVector).Size() > ItoButtonReach",
                          "ItoDoorButton.DisableInteraction(n\"Used\");", "ItoDoorButton.OnButtonPressed.Broadcast();"):
            self.assertIn(statement, press)
        self.assertLess(press.index("bItoDoorButtonPressed = true;"), press.index("OnButtonPressed.Broadcast();"))
        find = body(text, "bool ItoFindDoorButton(")
        for statement in ("!Button.bSingleUse", "Button.ActorLocation.Z - Ball.Z < ItoButtonAbove", "float Best = ItoButtonSearch;"):
            self.assertIn(statement, find)
        self.assertIn("ItoPressDoorButtonForMay();", body(text, "void Tick("))
        button = original(BUTTON)
        self.assertIn('DisableInteraction(n"Used");', body(button, "void InteractionActivated("))
        self.assertIn("OnButtonPressed.Broadcast();", body(button, "void ButtonPressed("))

    def test_the_only_single_use_button_stands_on_the_wall_above_the_door(self):
        level = placed(PURPLE)
        buttons = [name for name, (cls, values, _) in level.items() if cls == "BP_OneShotButton_C" and values.get("bSingleUse")]
        self.assertEqual(buttons, ["BP_OneShotButton_PlasmaBallDoor"])
        button = level["BP_OneShotButton_PlasmaBallDoor"][2][2]
        door = level["BP_PlasmaBallProgressDoor_2"][2][2]
        ball = level["BP_PlasmaBall_2"][2][2]
        self.assertLess(math.dist(button[:2], door[:2]), 50.0)
        self.assertGreater(button[2] - door[2], 1000.0)
        self.assertGreaterEqual(button[2] - ball[2], BUTTON_ABOVE)
        self.assertLess(math.dist(button, ball), BUTTON_SEARCH)
        self.assertGreater(math.dist(button[:2], ball[:2]), BUTTON_REACH, "the ball starts away from the wall; Cody rolls it there")

    def test_the_level_opens_the_door_from_the_button_and_rolls_the_ball_to_its_end_only_on_skip(self):
        if not PAKS.is_dir():
            raise unittest.SkipTest("game paks not installed")
        header, exports = ue_assets.read_asset(sorted(PAKS.glob("*.pak")), PURPLE)
        for name in (b"BndEvt__BP_OneShotButton3_2", b"OpenDoors", b"ForceOpenDoors", b"Actor_PlasmaBallEndPosition", b"PlasmaBallFinished"):
            self.assertIn(name, header + exports)


class SpaceCube:
    """APushableSpaceBlock.Tick vertical motion with ItoPushForCody feeding May's push."""

    def __init__(self, rest=15050.0):
        self.rest, self.z, self.direction = rest, rest, 0.0

    def tick(self, dt, cody_on, cody_size, cody_clear, human_cody=True):
        push = 0.0
        if human_cody and cody_on:
            push = 1.0
        elif human_cody and self.z > self.rest + 10.0 and cody_clear:
            push = -1.0
        self.direction += (push * CUBE_SPEED - self.direction) * min(dt * 4.0, 1.0)
        self.direction -= CODY_WEIGHT * (cody_size if cody_on else 0.0)
        self.z = max(self.rest, self.z + self.direction * dt)


def ride(cube, seconds, **state):
    for _ in range(int(seconds * 30)):
        cube.tick(1.0 / 30.0, **state)
    return cube


class SpaceCubeTests(unittest.TestCase):
    def test_a_small_cody_riding_the_cube_is_carried_up_the_wall(self):
        self.assertGreater(ride(SpaceCube(), 3.0, cody_on=True, cody_size=0.0, cody_clear=False).z, 15050.0 + 800.0)

    def test_a_heavier_cody_still_sinks_it(self):
        self.assertEqual(ride(SpaceCube(), 3.0, cody_on=True, cody_size=1.0, cody_clear=False).z, 15050.0)

    def test_it_returns_to_rest_once_cody_is_off_and_clear(self):
        cube = ride(SpaceCube(), 3.0, cody_on=True, cody_size=0.0, cody_clear=False)
        high = cube.z
        self.assertGreaterEqual(ride(cube, 1.0, cody_on=False, cody_size=0.0, cody_clear=False).z, high, "never lowered onto Cody")
        self.assertEqual(ride(cube, 6.0, cody_on=False, cody_size=0.0, cody_clear=True).z, 15050.0)

    def test_nothing_moves_for_a_human_may(self):
        self.assertEqual(ride(SpaceCube(), 3.0, cody_on=True, cody_size=0.0, cody_clear=False, human_cody=False).z, 15050.0)

    def test_mirror_matches_the_patched_cube(self):
        self.assertEqual(patcher.is_extension_only(diff_of(CUBE)), [])
        text = patched(CUBE)
        push = body(text, "void ItoPushForCody(")
        for statement in ('ItoCoop::HumanCountsForBoth(this, Cody, "PushableSpaceBlock")', "if (bHuman && bCodyOnBlock)\n\t\t\tInput = FVector::UpVector;",
                          "CubeMesh.WorldLocation.Z > ItoRestHeight + 10.f", "> ItoClearOfCube", "Input = -FVector::UpVector;",
                          "UpdatePushDirection(Input);"):
            self.assertIn(statement, push)
        self.assertIn("const float ItoClearOfCube = 300.f;", text)
        tick = body(text, "void Tick(")
        self.assertLess(tick.index("ItoPushForCody();"), tick.index("if (Game::GetMay().HasControl())"))
        cube = original(CUBE)
        for statement in ("float MoveSpeed = 400.f;", "FVector CodySizeAdder = FVector(0.f, 0.f, -600.f * SizeMultiplier);",
                          "CurrentDirection = FMath::VInterpTo(CurrentDirection, MoveDelta, DeltaTime, 4.f);", "if (bCodyOnBlock)\n\t\t\t\tSizeMultiplier = CurrentCodySizeMultiplier;"):
            self.assertIn(statement, cube)
        self.assertIn("if (Game::GetMay().HasControl())\n\t\t\tCurrentPlayerInput = PlayerInput;", body(cube, "void UpdatePushDirection("))
        self.assertIn('InteractionPoint.DisableForPlayer(Game::GetCody(), n"Cody");', cube)

    def test_the_cube_hangs_on_the_wall_below_the_generator(self):
        level = placed(PURPLE)
        axes, _, cube = level["BP_PushableSpaceBlock_2"][2]
        self.assertAlmostEqual(axes[2][2], 0.0, places=5)
        self.assertGreater(level["BP_SpaceGenerator3_2"][2][2][2], cube[2])


if __name__ == "__main__":
    unittest.main()
