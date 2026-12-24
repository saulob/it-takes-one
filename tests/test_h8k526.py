"""H8K526: Hopscotch in solo. Number platforms hold what they raised for the attempt, one colored button lays every board of
its set, the cooperative crushing cubes over the grind rails lift when the human starts the attempt (G6BS8W), and the companion
waits on stable ground during these
crossings. The rules run as the shipped AngelScript functions (as_subset); level facts come from the cooked Hopscotch_BP and
log 044 when present. Runtime is tested manually.
"""
import math
import re
import unittest

import as_subset as subset
from helpers import REAL_GAME, ROOT, patcher
from test_j8e364 import session_log
from test_spaced_out_sidescroller import body, source

import mechanism_catalog as mc
import script_lint
import ue_assets

PATCHES = ROOT / "mod" / "patches"
PAKS = REAL_GAME / "Nuts" / "Content" / "Paks"
LEVEL = "Nuts/Content/Maps/PlayRoom/Hopscotch/Hopscotch_BP.umap"
H = "Cake/LevelSpecific/Hopscotch/"
NUMBER = H + "NumberPlatform.as"
MANAGER = H + "FlippingPlatformsManager.as"
GRIND = H + "HopscotchGrindCheckActor.as"
CRUSHING = H + "CrushingNumberCubes.as"
BUTTON = "Vino/Buttons/GroundPoundButton.as"

HOPSCOTCH = source("ItoHopscotch.as")
COMPANION = source("ItoCompanionCapability.as")
RECALL = source("ItoRecall.as")
STEPS = subset.enums(HOPSCOTCH)
RULES, _ = subset.load(HOPSCOTCH, ["CubeRises", "CubeRaised", "ObstacleOpen", "BoardTraversable", "TraversalStep",
                                   "JumpStartsCrossing"], STEPS)
LIMITS = subset.constants(HOPSCOTCH)
PIECES = ("BP_HopscotchNumberCube_C", "BP_HopscotchFlippingBoardgamePlatform_C", "BP_HopscotchCrushingNumberCubes_C")
LEVEL_OFFSET_Z = -50000.0

# Distance (uu) from each crushing cube of Hopscotch_BP to each grind rail it hangs near, from the rails' spline points.
LATERAL = {
    "BP_GrindSpline3": {"10": 639, "11": 381, "12": 697, "7": 393, "8": 659, "9": 692},
    "BP_GrindSpline4": {"10": 305, "11": 644, "12": 1158, "7": 626, "8": 298, "9": 1140},
    "BP_GrindSpline10": {"10": 1149, "11": 643, "12": 334, "13_5": 288, "14": 653, "2": 634, "3_13": 349, "4": 388, "5": 784,
                         "6_20": 621, "7": 629, "8": 1137, "9": 322, "_9": 291},
    "BP_GrindSpline11": {"13_5": 622, "14": 394, "15": 333, "16": 746, "17": 618, "18": 290, "2": 324, "3_13": 422, "4": 707,
                         "5": 396, "6_20": 289, "_9": 632},
    "BP_GrindSpline5": {"15": 838, "16": 305, "17": 357, "18": 665},
    "BP_GrindSpline6": {"19": 330, "14": 1355, "4": 1350},
}


def step(name):
    return STEPS["EItoTraversalStep::" + name]


def diff_of(rel):
    return (PATCHES / (rel + ".diff")).read_text(encoding="utf-8")


def added(rel):
    return "\n".join(line for hunk in patcher.parse(diff_of(rel)) for line in hunk.added)


def original(rel):
    path = REAL_GAME / "Nuts" / "Script" / rel
    if not path.exists():
        raise unittest.SkipTest("game scripts not installed")
    text, _ = patcher.decode_script(path.read_bytes())
    return text


def patched(rel):
    return patcher.apply(original(rel), diff_of(rel))


_LEVEL = []


def level():
    if not PAKS.is_dir():
        raise unittest.SkipTest("game paks not installed")
    if not _LEVEL:
        package = ue_assets.Package(*ue_assets.read_asset(sorted(PAKS.glob("*.pak")), LEVEL))
        _LEVEL.append(mc.analyze(package, LEVEL, {}))
    return _LEVEL[0]


def short(path):
    return path.rsplit(".", 1)[-1]


# The BP_HopscotchCrushingNumberCubes class default is Hopscotch01 (test_vc2vpr reads it from the Blueprint).
def number_of(actor):
    default = "EHopScotchNumber::Hopscotch01" if actor.cls == "BP_HopscotchCrushingNumberCubes_C" else "EHopScotchNumber::Hopscotch00"
    return actor.values.get("HopscotchNumber", default).split("::")[-1]


class RuleTests(unittest.TestCase):
    def test_cubes_rise_by_the_platforms_own_gate(self):
        for hidden in (False, True):
            for visible in (False, True):
                for same in (False, True):
                    self.assertEqual(RULES["CubeRises"](hidden, visible, same), hidden or (visible and same))

    def test_a_raised_cube_is_active_at_its_final_position_with_collision(self):
        self.assertTrue(RULES["CubeRaised"](True, 0.0, True))
        self.assertTrue(RULES["CubeRaised"](True, LIMITS["RaisedTolerance"], True))
        self.assertFalse(RULES["CubeRaised"](True, 40.0, True))
        self.assertFalse(RULES["CubeRaised"](True, 0.0, False))
        self.assertFalse(RULES["CubeRaised"](False, 0.0, True))
        self.assertTrue(RULES["ObstacleOpen"](True, 0.5))
        self.assertFalse(RULES["ObstacleOpen"](True, 250.0))
        self.assertFalse(RULES["ObstacleOpen"](False, 0.0))

    def test_the_flip_end_is_traversable_and_the_rest_pose_is_not(self):
        text = original(H + "FlippingBoardgamePlatform.as")
        pitch = float(re.search(r"TargetRotation = FRotator\(([\d.]+)f?, 0\.f, 0\.f\);", text).group(1))
        self.assertIn("MeshRoot.SetRelativeRotation(TargetRotation);", text)
        self.assertTrue(RULES["BoardTraversable"](pitch))
        self.assertTrue(RULES["BoardTraversable"](pitch - 0.01))
        self.assertFalse(RULES["BoardTraversable"](0.0))
        self.assertFalse(RULES["BoardTraversable"](45.0))

    def test_a_crossing_holds_while_the_human_is_on_pieces_and_ends_after_settling_on_stable_ground(self):
        rule = RULES["TraversalStep"]
        self.assertEqual(rule(False, False, True, 5.0), step("Idle"))
        self.assertEqual(rule(False, True, False, 0.0), step("Hold"))
        self.assertEqual(rule(True, True, False, 0.0), step("Hold"))
        self.assertEqual(rule(True, False, False, 0.0), step("Hold"))
        self.assertEqual(rule(True, False, True, LIMITS["ArrivalSettle"] / 2), step("Hold"))
        self.assertEqual(rule(True, False, True, LIMITS["ArrivalSettle"]), step("Release"))

    def test_a_long_jump_from_hopscotch_ground_starts_a_crossing_once(self):
        rule = RULES["JumpStartsCrossing"]
        self.assertTrue(rule(False, LIMITS["AirborneStart"], True))
        self.assertFalse(rule(False, LIMITS["AirborneStart"] / 2, True))
        self.assertFalse(rule(False, 3.0, False))
        self.assertFalse(rule(True, 3.0, True))


class NumberPlatformModel:
    """The patched landed/left handlers and the reload restore, with the visit's memory of held numbers."""

    def __init__(self, name, memory, solo=True):
        self.name, self.memory, self.solo = name, memory, solo
        self.count, self.raised, self.held = 0, False, False

    def land(self):
        if self.held:
            return
        self.count += 1
        if self.count == 1:
            self.raised = True
            self.hold()

    def leave(self):
        if self.held:
            return
        self.count -= 1
        if self.count == 0:
            self.raised = False

    def hold(self):
        if self.solo and not self.held:
            self.held = True
            self.memory.add(self.name)

    def restore(self):
        if not self.held and self.count == 0 and self.solo and self.name in self.memory:
            self.count, self.raised = 1, True
            self.hold()


class NumberPlatformTests(unittest.TestCase):
    def test_numbers_add_up_and_stay_raised_whoever_leaves(self):
        memory = set()
        five, four, six = (NumberPlatformModel(n, memory) for n in ("5", "4", "6"))
        five.land()
        five.leave()
        four.land()
        four.land()
        four.leave()
        four.leave()
        six.land()
        self.assertTrue(five.raised and four.raised and six.raised)
        self.assertEqual(memory, {"5", "4", "6"})

    def test_death_keeps_the_actors_and_a_checkpoint_reload_raises_the_held_numbers_again(self):
        memory = set()
        five = NumberPlatformModel("5", memory)
        five.land()
        five.leave()
        reloaded, untouched = NumberPlatformModel("5", memory), NumberPlatformModel("8", memory)
        reloaded.restore()
        untouched.restore()
        self.assertTrue(reloaded.raised and reloaded.held)
        self.assertFalse(untouched.raised)

    def test_co_op_is_unchanged(self):
        coop = NumberPlatformModel("5", set(), solo=False)
        coop.land()
        coop.leave()
        self.assertFalse(coop.raised)

    def test_the_restore_repeats_the_landing_calls_through_the_original_net_functions(self):
        text = patched(NUMBER)
        landed = body(original(NUMBER), "void PlayerLandedOnActor(")
        restore = body(text, "void ItoRestoreHeld(")
        calls = set(re.findall(r"\w+\.Net\w+\(\);", landed))
        self.assertEqual(calls, {"FlippingPlatform.NetFlipPlatform();", "CrushingCube.NetLiftCube();", "CardboardCube.NetActivateCube();"})
        for call in calls:
            self.assertIn(call, restore)
        self.assertLess(restore.index("ItoHopscotch::WasHeld(this)"), restore.index("AmountOfPlayersOnButton = 1;"))
        self.assertIn('System::SetTimer(this, n"ItoRestoreHeld", 0.5f, false);', body(text, "void BeginPlay("))

    def test_raised_means_the_original_timeline_end_and_collision(self):
        cube = original(H + "NumberCube.as")
        self.assertIn("MeshRoot.SetRelativeLocation(FVector(0,0,0));", cube)
        confirm = body(patched(NUMBER), "void ItoConfirmRaised(")
        self.assertIn("Cube.MeshRoot.RelativeLocation.Size()", confirm)
        self.assertIn("Cube.Cube.IsCollisionEnabled()", confirm)
        self.assertIn("ItoHopscotch::CrushingOpen(CrushingCube)", confirm)
        self.assertIn("ItoAuthority::Confirm(Result);", confirm)


class Button:
    def __init__(self, disabled):
        self.disabled = disabled
        self.pressed = disabled


class BoardSet:
    """Hopscotch_BP's colored set: the level binds each button's pound to FlipPlatform and its reset to ReversePlatform, and
    FlippingPlatformsManager resets the other two buttons; solo lays every board through each button's own pound."""

    def __init__(self, order, boards, start_disabled, start_flipped, solo):
        self.order, self.boards, self.solo = order, boards, solo
        self.buttons = {name: Button(name in start_disabled) for name in order}
        self.flat = {board: board in start_flipped for board in boards.values()}
        self.laying = self.laid = False

    def pound(self, name):
        button = self.buttons[name]
        if button.pressed or button.disabled:
            return
        button.pressed = True
        self.started(name)

    def press_for_companion(self, name):
        button = self.buttons[name]
        if button.pressed or button.disabled:
            return False
        button.pressed = True
        self.started(name)
        return True

    def started(self, name):
        self.flat[self.boards[name]] = True
        if self.solo:
            if self.laying or self.laid:
                return
            self.laying = True
            for other in self.order:
                self.press_for_companion(other)
            self.laying, self.laid = False, True
            return
        for other in self.order:
            if other != name and self.buttons[other].pressed:
                self.buttons[other].pressed = self.buttons[other].disabled = False
                self.flat[self.boards[other]] = False


class FlippingBoardTests(unittest.TestCase):
    def facts(self):
        lvl = level()
        manager = lvl.actors["FlippingPlatformsManager1"]
        order = [short(path) for path in manager.values["GroundPoundButtonArray"]]
        boards = {button: target for button, target, method in mc.button_actions(lvl) if method == "FlipPlatform" and button in order}
        reverse = {event.actor: effect.target for event in lvl.events if event.actor in order and event.delegate == "OnButtonReset"
                   for effect in event.effects if effect.member == "ReversePlatform"}
        disabled = {name for name in order if lvl.actors[name].values.get("bStartDisabled")}
        flipped = {name for name in boards.values() if lvl.actors[name].values.get("bStartFlipped")}
        return order, boards, reverse, disabled, flipped

    def test_the_level_pairs_each_colored_button_with_its_board(self):
        order, boards, reverse, disabled, flipped = self.facts()
        self.assertEqual(order, ["BP_GroundPoundButton3", "BP_GroundPoundButton2", "BP_GroundPoundButton_2"])
        self.assertEqual(boards, {"BP_GroundPoundButton2": "BP_HopscotchFlippingBoardgamePlatform2",
                                  "BP_GroundPoundButton3": "BP_HopscotchFlippingBoardgamePlatform_2",
                                  "BP_GroundPoundButton_2": "BP_HopscotchFlippingBoardgamePlatform3"})
        self.assertEqual(reverse, boards)
        self.assertEqual(disabled, {"BP_GroundPoundButton_2"})
        self.assertEqual(flipped, {"BP_HopscotchFlippingBoardgamePlatform3"})

    def test_co_op_keeps_one_board_flat_and_solo_lays_the_whole_set_with_one_pound(self):
        order, boards, _, disabled, flipped = self.facts()
        for first in ("BP_GroundPoundButton3", "BP_GroundPoundButton2"):
            coop = BoardSet(order, boards, disabled, flipped, solo=False)
            coop.pound(first)
            self.assertEqual([b for b, f in coop.flat.items() if f], [boards[first]])
            solo = BoardSet(order, boards, disabled, flipped, solo=True)
            solo.pound(first)
            self.assertTrue(all(solo.flat.values()), first)
            for again in order * 2:
                solo.pound(again)
            self.assertTrue(all(solo.flat.values()))
            self.assertTrue(all(button.pressed for button in solo.buttons.values()))

    def test_log_044_shows_the_resets_that_turned_boards_back_up(self):
        lines = session_log("044")
        pounds = [line for line in lines if "ground pound received on BP_GroundPoundButton_C" in line]
        names = [re.search(r"'(BP_GroundPoundButton\w*)'", line).group(1) for line in pounds[:3]]
        self.assertEqual(names, ["BP_GroundPoundButton3", "BP_GroundPoundButton2", "BP_GroundPoundButton_2"])
        self.assertIn("disabled no", pounds[2])
        self.assertTrue(all("auto reset no" in line for line in pounds[:3]))
        alone = {m.group(1) for line in lines for m in [re.search(r"no companion press: (\w+) is not part of a registered two-player pair", line)] if m}
        self.assertEqual(alone, set(names))

    def test_patch_lays_before_any_reset_and_never_resets_or_reverses(self):
        text = patched(MANAGER)
        for handler in ("Button00GroundPounded", "Button01GroundPounded", "Button02GroundPounded"):
            code = body(text, "void " + handler + "(")
            self.assertLess(code.index("if (ItoLayAll(Player))\n\t\t\treturn;"), code.index("ResetButton();"))
        code = added(MANAGER)
        for forbidden in ("ResetButton", "ReversePlatform", "FlipPlatform()", "bStartFlipped", "SetRelativeRotation"):
            self.assertNotIn(forbidden, code)
        lay = body(text, "void ItoLay(")
        self.assertLess(lay.index("bItoLaying = true;"), lay.index("Button.ItoPressForCompanion(Player);"))
        self.assertIn("!Button.ItoCanBePressedForCompanion()", lay)
        gate = body(text, "bool ItoLayAll(")
        self.assertLess(gate.index('ItoSolo::ShouldAdapt(this, "FlippingPlatforms")'), gate.index("ItoLay(Player"))
        restore = body(text, "void ItoRestoreLaid(")
        self.assertIn("ItoHopscotch::WasHeld(this)", restore)
        confirm = body(text, "void ItoConfirmLaid(")
        self.assertIn('ItoMechanisms::TargetCalledBy(Button, "FlipPlatform")', confirm)
        self.assertIn("Board.Mesh.IsCollisionEnabled()", confirm)

    def test_the_companion_press_is_the_original_pound_and_refuses_a_pressed_or_disabled_button(self):
        text = patched(BUTTON)
        self.assertIn("return !bIsDisabled && !bVisualStatePressed;", body(text, "bool ItoCanBePressedForCompanion("))
        press = body(text, "bool ItoPressForCompanion(")
        self.assertIn("NetControlPounded(Companion, (ControlPressedId + 1));", press)


class GrindTests(unittest.TestCase):
    def test_the_cubes_hang_where_the_table_says_and_only_two_cows_and_a_bear_lack_a_tile(self):
        lvl = level()
        cubes = {n: a for n, a in lvl.actors.items() if a.cls == "BP_HopscotchCrushingNumberCubes_C"}
        self.assertEqual({n.replace("BP_HopscotchCrushingNumberCubes", "") for n in cubes}, {c for d in LATERAL.values() for c in d})
        lifted = set()
        for actor in lvl.actors.values():
            for path in actor.values.get("CrushingCubesToActivate", []) if "NumberPlatform" in actor.cls else []:
                cube = short(path)
                if number_of(cubes[cube]) == number_of(actor):
                    lifted.add(cube)
        self.assertEqual({n for n, a in cubes.items() if number_of(a) == "Hopscotch00"}, set())
        self.assertEqual(set(cubes) - lifted, {"BP_HopscotchCrushingNumberCubes9", "BP_HopscotchCrushingNumberCubes15",
                                               "BP_HopscotchCrushingNumberCubes17"})

    def test_the_lift_kills_nobody_once_activated(self):
        text = original(H + "CrushingNumberCubes.as")
        self.assertIn("if (!bActivated && ActivationCounter == 0)\n        {\n            bActivated = true;", text)
        self.assertEqual(text.count("!bActivated)\n\t\t\t\tKillPlayer(Player, DeathEffect);"), 2)

    def test_the_tiles_leave_cubes_unlisted_so_the_whole_sequence_is_held_open(self):
        lvl = level()
        cubes = {n: a for n, a in lvl.actors.items() if a.cls == "BP_HopscotchCrushingNumberCubes_C"}
        tiles = {n: a for n, a in lvl.actors.items() if "NumberPlatform" in a.cls and a.values.get("CrushingCubesToActivate")}
        listed = {}
        for name, tile in tiles.items():
            for path in tile.values["CrushingCubesToActivate"]:
                listed.setdefault(short(path), set()).add(name)
        self.assertEqual(len(cubes), 19)
        self.assertEqual(len(listed), 16)
        self.assertEqual(set(cubes) - set(listed), {"BP_HopscotchCrushingNumberCubes" + n for n in ("9", "15", "17")})
        self.assertEqual(listed["BP_HopscotchCrushingNumberCubes19"], {"BP_HopscotchPsycadelicNumberPlatform13"})
        self.assertEqual(min(LATERAL["BP_GrindSpline6"], key=LATERAL["BP_GrindSpline6"].get), "19")

    def test_log_045_shows_the_old_lookahead_lifting_unlisted_cubes_and_cube_19_waiting_for_tile_9(self):
        lines = session_log("045")
        opened = [m.group(1) for l in lines for m in [re.search(r"row opened through LiftCube: (BP_HopscotchCrushingNumberCubes\w+) \(animal \d, no tile lifts it", l)] if m]
        self.assertEqual(set(opened), {"BP_HopscotchCrushingNumberCubes" + n for n in ("9", "15", "17")})
        tile9 = next(i for i, l in enumerate(lines) if "number 9 activated by" in l and "BP_HopscotchPsycadelicNumberPlatform13" in l)
        report = next(i for i, l in enumerate(lines) if "ITO-G6BS8W requested" in l)
        self.assertLess(report, tile9)

    def test_patch_holds_every_cube_of_the_level_open_from_the_attempt_start_through_the_original_lift(self):
        text = patched(GRIND)
        begin = body(text, "void BeginPlay(")
        self.assertIn('System::SetTimer(this, n"ItoOpenRailObstacles", 0.1f, true);', begin)
        self.assertIn("ItoResetStage();", begin)
        run = body(text, "void ItoOpenRailObstacles(")
        self.assertLess(run.index('ItoSolo::ShouldAdapt(this, "GrindSection")'), run.index("ItoPrepareRoute(Human, Start);"))
        self.assertIn("if (Rail != ItoRail)\n\t\t\tItoChangeRail(Human, Rail);", run)
        self.assertLess(run.index("ItoPrepareRoute(Human, Start);"), run.index("ItoKeepOpen();"))
        start = body(text, "FString ItoAttemptStart(")
        self.assertIn("if (Rail != nullptr)", start)
        self.assertIn("Cast<ANumberPlatform>(ItoHopscotch::GroundOf(Human))", start)
        self.assertIn("Tile.CrushingCubesToActivate.Num() == 0", start)
        prepare = body(text, "void ItoPrepareRoute(")
        self.assertIn("Gameplay::GetAllActorsOfClass(ACrushingNumberCubes::StaticClass(), Found);", prepare)
        self.assertIn("Cube.GetLevel() != GetLevel()", prepare)
        self.assertIn("Cube.ItoHoldOpen();", prepare)
        for gone in ("CooperativeCube", "ItoCooperative", "Lookahead", "HopscotchNumber == ", "Distance(Cube", "Spline.FindDistance"):
            self.assertNotIn(gone, text)
        keep = body(text, "void ItoKeepOpen(")
        self.assertLess(keep.index("(Cube.bActivated && Cube.bItoHeldOpen)"), keep.index("Cube.ItoHoldOpen();"))
        code = added(GRIND)
        for forbidden in ("TeleportActor", "SetActorLocation", "SetCollisionEnabled", "SetCollisionResponse", "KillPlayer", "Time::",
                          "NetCrushCube", "CrushCube(", "ActivateProgressPoint", "PrepareProgressPoint"):
            self.assertNotIn(forbidden, code)


class CompanionTests(unittest.TestCase):
    def test_the_crossing_claim_comes_before_smart_follow_and_cuts_the_trail(self):
        tick = body(COMPANION, "void TickActive(")
        self.assertLess(tick.index("ItoHopscotch::WatchTraversal(Human, Player, DeltaTime)"), tick.index("FollowContextualClaim(Human, DeltaTime)"))
        begin = body(COMPANION, "void BeginHopscotchCrossing(")
        self.assertIn('InvalidateTrail("the human started a Hopscotch crossing");', begin)
        self.assertIn("Crossing = ", begin)
        self.assertIn("!ItoConfig::IsOn(ItoConfig::SmartFollow)", begin)

    def test_pieces_are_never_trail_landing_or_regroup_floors(self):
        self.assertIn("!ItoHopscotch::IsTraversalSurface(Floor)", body(COMPANION, "bool IsUsableFloor("))
        spot = body(RECALL, "bool ValidateSpot(")
        self.assertLess(spot.index("ItoHopscotch::IsTraversalSurface(Ground.Actor)"), spot.index("GetScaledCapsuleHalfHeight()"))

    def test_the_claim_suspends_follow_and_regroup_and_keeps_a_stable_safe_spot(self):
        claim = body(HOPSCOTCH, "FItoClaim MakeClaim(")
        for needed in ("Claim.bFollowAllowed = false;", "Claim.bRegroupAllowed = false;", "Claim.Mode = EItoCompanionMode::IndependentRoute;",
                       "Claim.SafeSpot = State.SafeSpot;"):
            self.assertIn(needed, claim)
        start = body(HOPSCOTCH, "void Start(")
        self.assertIn("!IsTraversalSurface(CompanionFloor)", start)
        finish = body(HOPSCOTCH, "void Finish(")
        self.assertLess(finish.index("ItoAuthority::Confirm("), finish.index("ItoAuthority::Release(Owner"))
        watch = body(HOPSCOTCH, "bool WatchTraversal(")
        self.assertLess(watch.index("!ItoSolo::IsSessionActive() || Game::IsInLoadingScreen()"), watch.index("ItoAuthority::Post("))
        self.assertIn('ItoAuthority::Release(Owner, "loading or no solo session");', watch)
        self.assertLess(watch.index("JumpStartsCrossing("), watch.index("NearPieces(State, At)"))

    def test_log_044_falls_began_while_smart_follow_walked_near_hopscotch_pieces(self):
        lines = session_log("044")
        lvl = level()
        pieces = [(a.location[0], a.location[1], a.location[2] + LEVEL_OFFSET_Z) for a in lvl.actors.values() if a.cls in PIECES]
        self.assertGreater(len(pieces), 100)
        falls = []
        for index, line in enumerate(lines):
            if "invalid physical state: falling" not in line or "invalid physical state: falling" in lines[index - 1]:
                continue
            walked = any("companion starts to Follow" in l or "companion switches from Follow" in l for l in lines[max(0, index - 15):index])
            human = next(re.search(r"human \w+ at \((-?\d+), (-?\d+), (-?\d+)\)", l) for l in lines[index:index + 40]
                         if re.search(r"human \w+ at \(", l))
            where = tuple(float(v) for v in human.groups())
            falls.append((walked, min(math.dist(where, piece) for piece in pieces)))
        recovered = {int(m.group(1)) for l in lines for m in [re.search(r"recovery from falling (\d+) uu below", l)] if m}
        self.assertTrue({3014, 6313, 7410, 9253, 11524} <= recovered)
        self.assertGreaterEqual(len(falls), 10)
        self.assertTrue(all(walked for walked, _ in falls))
        self.assertLess(max(distance for _, distance in falls), LIMITS["PieceReach"])


class HygieneTests(unittest.TestCase):
    PATCHED = (NUMBER, MANAGER, GRIND, CRUSHING)

    def test_patches_apply_extension_only_and_gated(self):
        families = {NUMBER: "NumberPlatform", MANAGER: "FlippingPlatforms", GRIND: "GrindSection", CRUSHING: "GrindSection"}
        for rel in self.PATCHED:
            self.assertEqual(patcher.is_extension_only(diff_of(rel)), [], rel)
            self.assertIn('ItoSolo::ShouldAdapt(this, "' + families[rel] + '")', added(rel))
            self.assertIn("import ItTakesOne.", patched(rel))

    def test_nothing_depends_on_cheats_assist_puzzle_automatic_companion_or_a_character(self):
        for code in [HOPSCOTCH] + [added(rel) for rel in self.PATCHED]:
            for forbidden in ("ItoConfig::", "ItoAssist::", "ItoCoop::CanDrive", "Game::GetCody()", "Game::GetMay()", "ShouldAdaptOnRequest"):
                self.assertNotIn(forbidden, code)

    def test_no_temporary_inside_a_conditional(self):
        sources = {path.name: path.read_text(encoding="utf-8") for path in (ROOT / "mod/Script/ItTakesOne").glob("*.as")}
        functions = script_lint.struct_returning_functions(sources)
        self.assertEqual(script_lint.conditional_temporary_problems("ItoHopscotch.as", HOPSCOTCH, functions), [])
        code = "\n".join(re.sub(r"//.*", "", line) for line in HOPSCOTCH.splitlines())
        self.assertEqual(re.findall(r"^.*\?.*$", code, re.M), [])
        for rel in self.PATCHED:
            self.assertNotIn("?", added(rel), rel)

    def test_saves_and_progress_are_never_written(self):
        death_volume = "import Vino.Checkpoints.Volumes.DeathVolume;"
        for code in [HOPSCOTCH] + [added(rel) for rel in self.PATCHED]:
            for forbidden in ("SaveGame", "Save::", "SaveAtProgressPoint", "ActivateProgressPoint", "PrepareProgressPoint", "Checkpoint"):
                self.assertNotIn(forbidden, code.replace(death_volume, ""), "only the death volume class is imported from the checkpoint folder")
        # The grind exit only reads the active point the level's own trigger set.
        reads = [line for rel in self.PATCHED for line in added(rel).splitlines() if "ProgressPoint" in line]
        self.assertEqual([line.strip() for line in reads], ["const FString Active = Progress::DebugGetActiveProgressPoint();"])


if __name__ == "__main__":
    unittest.main()
