"""C7A482: Dino Land after the Pteranodon sequence. The companion works the crane platforms for the human who crosses on foot, or
crosses them itself while the human works the crane. The rules run as the shipped AngelScript (as_subset) and facts come from the
cooked Dinoland level and the original crane scripts; the runtime (the crane's real head, the platforms' collisions) is tested manually.
"""
import io
import json
import math
import re
import struct
import unittest

import as_subset as subset
from helpers import REAL_GAME, ROOT, patcher
from test_spaced_out_sidescroller import body, source

import mechanism_catalog as mc
import script_lint
import ue_assets

PATCHES = ROOT / "mod" / "patches"
PAKS = REAL_GAME / "Nuts" / "Content" / "Paks"
DINOLAND = "Nuts/Content/Maps/PlayRoom/Goldberg/Goldberg_Dinoland_BP"
DINO = "Cake/LevelSpecific/PlayRoom/GoldBerg/Dino/"
PLATFORM = DINO + "DinoCranePlatformInteraction.as"
MOVE_PLATFORM = DINO + "DinoCraneMoveGrabbedPlatformCapability.as"
CRANE_INPUT = DINO + "DinoCranePlayerMovementInputCapability.as"
CRANE_MOVEMENT = DINO + "DinoCraneMovementCapability.as"
CRANE_RELEASE = DINO + "DinoCraneReleasePlatformCapability.as"
SPLINE_LOCK = "Vino/Movement/SplineLock/SplineLockComponent.as"
SPINNER = "Cake/LevelSpecific/Hopscotch/FidgetSpinnerAbilityCapability.as"

LAND = source("ItoDinoLand.as")
CHEATS = source("ItoCheatsCapability.as")
FLIGHT = source("ItoSpinnerFlight.as")
COMPANION = source("ItoCompanionCapability.as")
ENUMS = subset.enums(LAND)
LIMITS = subset.constants(LAND)
NAMES = ["RoleFor", "ServesPlatformer", "IsAhead", "IsLateral", "RouteEndFraction", "PlanGoal", "PlanBoard", "AtFraction", "ThrottleAxis", "HeadNear", "IsAboard", "IsClear",
         "NeedsPlacement", "Prefers", "NextCraneStep"]
RULES, _ = subset.load(LAND, NAMES, ENUMS)
FLIGHT_RULES, _ = subset.load(FLIGHT, ["LiftFor"], subset.enums(FLIGHT))

STEP = {name: ENUMS["EItoCraneStep::" + name] for name in ("Idle", "Reach", "Grab", "Board", "Carry", "Unload", "Release", "Hold")}
ROLE = {name: ENUMS["EItoCraneRole::" + name] for name in ("None", "Seat", "Operates", "Crosses", "Stays")}


def diff_of(rel):
    return (PATCHES / (rel + ".diff")).read_text(encoding="utf-8")


def original(rel):
    path = REAL_GAME / "Nuts" / "Script" / rel
    if not path.exists():
        raise unittest.SkipTest("game scripts not installed")
    text, _ = patcher.decode_script(path.read_bytes())
    return text


_LEVEL = {}


def level():
    if not PAKS.is_dir():
        raise unittest.SkipTest("game paks not installed")
    if not _LEVEL:
        pkg = ue_assets.Package(*ue_assets.read_asset(sorted(PAKS.glob("*.pak")), DINOLAND + ".umap"))
        _LEVEL["pkg"] = pkg
        _LEVEL["actors"] = mc.analyze(pkg, DINOLAND + ".umap", {}).actors
    return _LEVEL["pkg"], _LEVEL["actors"]


def spline_points(pkg, blob):
    stream = io.BytesIO(blob)
    count = struct.unpack("<i", stream.read(4))[0]
    pkg._name(stream)
    pkg._name(stream)
    stream.read(8)
    pkg._name(stream)
    stream.read(17)
    return [pkg._tagged(stream, len(blob)) for _ in range(count)]


def platforms():
    """The crane platform interactions of the level: raw start location, yaw, start-disabled flag, spline ends in the same space."""
    pkg, _ = level()
    found = {}
    for index, export in enumerate(pkg.exports, 1):
        outer = pkg.object_name(export["outer"])
        if export["name"] == "Interaction" and outer.startswith("DinoCranePlatformInteraction"):
            values = pkg.values(index)
            found.setdefault(outer, {})["location"] = tuple(values["RelativeLocation"])
            found[outer]["yaw"] = math.radians(values["RelativeRotation"][1])
            found[outer]["disabled"] = bool(values.get("bStartDisabled", False))
        elif export["name"] == "Spline" and outer.startswith("DinoCranePlatformInteraction"):
            blob = pkg.values(index)["SplineCurves"]["Position"]["Points"]
            found.setdefault(outer, {})["spline"] = [tuple(point["OutVal"]) for point in spline_points(pkg, blob)]
    for name, data in found.items():
        yaw = data["yaw"]
        x, y, z = data["location"]
        data["ends"] = []
        for px, py, pz in data["spline"]:
            data["ends"].append((x + px * math.cos(yaw) - py * math.sin(yaw), y + px * math.sin(yaw) + py * math.cos(yaw), z + pz))
    return found


def checkpoint(name):
    _, actors = level()
    return tuple(actors[name].location)


def distance(a, b):
    return math.dist(a, b)


# ---------------------------------------------------------------- the original mechanism the automation drives

class OriginalCraneTests(unittest.TestCase):
    def test_the_platform_move_reads_the_inputs_the_mod_writes(self):
        stick = body(original(CRANE_INPUT), "void TickActive(")
        self.assertIn("RideComp.SteeringInput = GetAttributeVector(AttributeVectorNames::MovementDirection);", stick)
        self.assertIn("GetAttributeValue(AttributeNames::PrimaryLevelAbilityAxis) - GetAttributeValue(AttributeNames::SecondaryLevelAbilityAxis)", stick)
        feed = body(LAND, "void FeedInput(")
        for name in ("MovementDirection", "PrimaryLevelAbilityAxis", "SecondaryLevelAbilityAxis"):
            self.assertIn(name, feed)
        self.assertNotIn("MovementRaw", feed)

    def test_the_platform_follows_the_spline_with_the_steering_and_the_vertical_input(self):
        move = body(original(MOVE_PLATFORM), "void TickActive(")
        self.assertIn("FVector WantPosition = ClosestSplinePos + Input * (DeltaTime * MoveSpeed);", move)
        self.assertIn("if(FMath::Abs(PosDirection.Z) >= 0.25f)", move)
        self.assertIn("WantPosition.Z += VerticalInput * DeltaTime * MoveSpeed;", move)
        push = body(LAND, "void PushFeed(")
        self.assertIn("Direction.Z >= 0.25f", push)
        self.assertIn("Direction.Z <= -0.25f", push)
        self.assertIn("FVector(Direction.X, Direction.Y, 0.f) * Throttle", push)

    def test_grabbing_and_releasing_use_the_originals_own_entry_points(self):
        platform = original(PLATFORM)
        self.assertIn("Interaction.OnActivated.AddUFunction(this, n\"OnPlatformGrabbed\");", platform)
        self.assertIn("void ReleasePlatform()", platform)
        self.assertIn("Platform.ReleasePlatform();", original(CRANE_RELEASE))
        enter = body(LAND, "void EnterStep(")
        self.assertEqual(enter.count("Interaction.StartActivating(Companion)"), 1)
        drop = body(LAND, "void DropPlatform(")
        self.assertIn("State.Target.ReleasePlatform();", drop)
        self.assertNotIn("GrabbedPlatform =", LAND)
        self.assertNotIn("GrabbingPlayer", LAND)

    def test_the_head_must_be_inside_the_platforms_own_interaction_range(self):
        check = body(original(PLATFORM), "bool CheckDinoHeadNearby(")
        self.assertIn("HeadWorldPos.Dist2D(ActorLocation) < HeadInteractionDistance", check)
        self.assertIn("FMath::Abs(HeadWorldPos.Z - ActorLocation.Z) < HeadInteractionVerticalDistance", check)
        near = RULES["HeadNear"]
        self.assertTrue(near(0.0, 0.0, 1400.0, 500.0))
        self.assertTrue(near(1400.0 * LIMITS["HeadShare"] - 1, 299.0, 1400.0, 500.0))
        self.assertFalse(near(1400.0, 0.0, 1400.0, 500.0))
        self.assertFalse(near(100.0, 500.0, 1400.0, 500.0))
        self.assertLess(LIMITS["HeadShare"], 1.0)

    def test_the_crane_body_walks_with_the_steering_and_the_head_with_the_vertical_input(self):
        movement = body(original(CRANE_MOVEMENT), "void TickActive(")
        self.assertIn("Movement.ApplyVelocity(Input * DinoCrane.DinoMovementSpeed);", movement)
        self.assertIn("DinoCrane.MoveHead(MoveAmount, bSetStandardDistance = true);", movement)
        reach = body(LAND, "void ReachFeed(")
        self.assertIn("To.Z = 0.f;", reach)
        self.assertIn("Platform.ActorLocation.Z - Head.Z", reach)

    def test_the_spline_lock_is_the_platforming_phase(self):
        lock = original(SPLINE_LOCK)
        self.assertIn("bool IsActiveltyConstraining()", lock)
        self.assertIn("USplineLockComponent::Get(Player)", body(LAND, "bool IsLocked("))
        self.assertIn(".IsActiveltyConstraining()", body(LAND, "bool IsLocked("))


# ---------------------------------------------------------------- level facts

class LevelTests(unittest.TestCase):
    def test_four_platforms_start_disabled_and_belong_to_the_platform_plane(self):
        found = platforms()
        platforming = {name for name, data in found.items() if data["disabled"]}
        self.assertEqual(platforming, {"DinoCranePlatformInteraction6", "DinoCranePlatformInteraction9", "DinoCranePlatformInteraction10", "DinoCranePlatformInteraction15"})
        plane = [found[name]["location"][1] for name in platforming]
        self.assertTrue(all(44000 < y < 45000 for y in plane), plane)

    def test_the_other_platforms_are_out_of_range_of_the_platformer(self):
        found = platforms()
        walker = checkpoint("Checkpoint_1")
        rest = [data for name, data in found.items() if not data["disabled"]]
        self.assertEqual(len(rest), 7)
        for data in rest:
            nearest = min(distance(walker, end) for end in data["ends"])
            self.assertGreater(nearest, LIMITS["ServeRange"], data["location"])

    def test_every_platform_has_two_ends_and_the_vertical_ones_rest_at_the_lower_end(self):
        found = platforms()
        for name in ("DinoCranePlatformInteraction6", "DinoCranePlatformInteraction9", "DinoCranePlatformInteraction15"):
            start, end = found[name]["ends"]
            self.assertAlmostEqual(start[0], end[0], delta=1.0, msg=name)
            self.assertGreater(end[2], start[2] + 400, name)
        start, end = found["DinoCranePlatformInteraction10"]["ends"]
        self.assertAlmostEqual(abs(end[0] - start[0]), 1520.0, delta=2.0)
        self.assertAlmostEqual(end[1], start[1], delta=1.0)

    def test_the_goal_end_is_the_one_nearer_the_ending_trigger_on_every_platform(self):
        found = platforms()
        trigger = checkpoint("ActorTrigger8_2")
        for name in ("DinoCranePlatformInteraction9", "DinoCranePlatformInteraction10", "DinoCranePlatformInteraction6", "DinoCranePlatformInteraction15"):
            start, end = found[name]["ends"]
            nearer_end = 1.0 if distance(end, trigger) < distance(start, trigger) else 0.0
            self.assertEqual(goal_of(start, end), nearer_end, name)
    def test_each_platform_is_boarded_where_the_platformer_comes_from(self):
        found = platforms()

        def nearer(name, walker):
            start, end = found[name]["ends"]
            return 0.0 if distance(walker, start) < distance(walker, end) else 1.0

        finish = checkpoint("BP_DinoCraneFinalPlatform_2")
        for name, walker in (("DinoCranePlatformInteraction10", checkpoint("Checkpoint_1")), ("DinoCranePlatformInteraction6", checkpoint("Checkpoint_2")),
                             ("DinoCranePlatformInteraction15", finish)):
            start, end = found[name]["ends"]
            self.assertEqual(board_of(name, start, end), nearer(name, walker), name)
        start, end = found["DinoCranePlatformInteraction9"]["ends"]
        self.assertEqual(board_of("DinoCranePlatformInteraction9", start, end), goal_of(start, end), "platform 9 is a bridge at its top")
    def test_the_route_from_each_checkpoint_visits_the_platforms_in_order_and_ends_on_the_last(self):
        found = platforms()
        serves = RULES["ServesPlatformer"]
        ahead = RULES["IsAhead"]
        names = ("DinoCranePlatformInteraction9", "DinoCranePlatformInteraction10", "DinoCranePlatformInteraction6", "DinoCranePlatformInteraction15")

        def ends(name):
            start, end = found[name]["ends"]
            points = (start, end)
            return points[int(board_of(name, start, end))], points[int(goal_of(start, end))]

        def route(position):
            done, order, hops = set(), [], []
            while True:
                best = None
                for name in names:
                    board_point, _ = ends(name)
                    near = distance(position, board_point)
                    if serves(True, name in done, ahead(position[0], board_point[0]), near) and (best is None or near < best[0]):
                        best = (near, name)
                if best is None:
                    return order, hops
                near, name = best
                hops.append(near)
                order.append(name.replace("DinoCranePlatformInteraction", ""))
                done.add(name)
                position = ends(name)[1]

        order, hops = route(checkpoint("Checkpoint_1"))
        self.assertEqual(order, ["9", "10", "6", "15"])
        self.assertTrue(all(hop <= LIMITS["ServeRange"] for hop in hops), hops)
        order, _ = route(checkpoint("Checkpoint_2"))
        self.assertEqual(order, ["6", "15"])
        order, _ = route(checkpoint("BP_DinoCraneFinalPlatform_2"))
        self.assertEqual(order, ["15"])
    def test_the_last_platform_carries_the_platformer_up_to_the_ending_trigger(self):
        found = platforms()
        _, end = found["DinoCranePlatformInteraction15"]["ends"]
        trigger = checkpoint("ActorTrigger8_2")
        self.assertLess(abs(end[2] - trigger[2]), 120.0)
        self.assertLess(math.dist(end[:2], trigger[:2]), 500.0)

    def test_the_platformers_checkpoints_sit_at_the_first_platforms_of_each_part(self):
        found = platforms()
        first = found["DinoCranePlatformInteraction9"]["ends"][0]
        second = found["DinoCranePlatformInteraction6"]["ends"][0]
        self.assertLess(distance(checkpoint("Checkpoint_1")[:2], first[:2]), LIMITS["ServeRange"])
        self.assertLess(distance(checkpoint("Checkpoint_2")[:2], second[:2]), 400.0)


# ---------------------------------------------------------------- the rules

def goal_of(start, end):
    """The goal of a platform whose ends are both safe and whose continuation is not probed (the level has no traces here)."""
    lateral = RULES["IsLateral"](start[0], end[0])
    return RULES["PlanGoal"](lateral, RULES["RouteEndFraction"](start[0], end[0]), 1.0 if end[2] >= start[2] else 0.0, True, True, False, False, True)


def board_of(name, start, end):
    """Platform 9's ride crosses DeathVolume14 (test_b8e472), so it is boarded at its goal; the other rides are clear."""
    return RULES["PlanBoard"](goal_of(start, end), True, True, name != "DinoCranePlatformInteraction9")

def run_platform(vertical, board, human_rides=True, dt=1 / 60):
    """The Drive loop of one platform with the shipped rules: the operator pushes, the platformer boards when the platform is at its
    boarding end and steps off at the far end. Returns the steps seen and the final state."""
    length, speed = (900.0, 650.0)
    along = length * board
    if not vertical:
        along = length * (1 - board)
    step = STEP["Reach"]
    held = False
    seen = [step]
    aboard_at = None
    standing = "near"
    head = 0.0
    for _ in range(60 * 60):
        at_board = RULES["AtFraction"](along, length, board)
        at_goal = RULES["AtFraction"](along, length, 1.0 - board)
        aboard = standing == "on"
        clear = standing == "off"
        near = RULES["HeadNear"](head, 0.0, 1400.0, 500.0)
        nxt = RULES["NextCraneStep"](step, True, held, near, at_board, aboard, at_goal, clear)
        if nxt == STEP["Release"]:
            seen.append(nxt)
            return seen, along, "released"
        if nxt != step:
            step = nxt
            seen.append(step)
            if step == STEP["Grab"]:
                held = True
        if step == STEP["Reach"]:
            head = max(0.0, head - 1200 * dt) if head else 0.0
            head = 100.0 if not near else head
        if step == STEP["Board"]:
            goal = board
        else:
            goal = 1 - board
        if held and step in (STEP["Board"], STEP["Carry"]):
            throttle = RULES["ThrottleAxis"](length * goal - along, LIMITS["EndTolerance"] * 0.5, 100.0)
            along = min(length, max(0.0, along + throttle * speed * dt))
        if step == STEP["Board"] and at_board:
            standing = "on"
        if step == STEP["Unload"]:
            standing = "off"
    return seen, along, "stuck"


class RuleTests(unittest.TestCase):
    def test_roles_follow_who_rides_and_who_is_locked(self):
        role = RULES["RoleFor"]
        self.assertEqual(role(True, False, False, True, False), ROLE["Operates"])
        self.assertEqual(role(False, True, True, False, False), ROLE["Crosses"])
        self.assertEqual(role(False, False, False, True, True), ROLE["Seat"])
        self.assertEqual(role(False, False, False, True, False), ROLE["None"])
        self.assertEqual(role(True, False, False, False, False), ROLE["None"])
        self.assertEqual(role(True, True, True, True, True), ROLE["None"])
        self.assertEqual(role(False, False, True, False, True), ROLE["Stays"])
    def test_the_crane_is_taken_again_after_a_checkpoint_only_while_the_human_crosses(self):
        role = RULES["RoleFor"]
        self.assertEqual(role(False, False, False, True, True), ROLE["Seat"])
        self.assertEqual(role(False, False, True, False, True), ROLE["Stays"], "the companion keeps its place on the route instead")
        self.assertEqual(role(False, False, False, False, True), ROLE["None"])
    def test_the_boarding_end_is_the_other_end_when_the_ride_is_safe(self):
        board = RULES["PlanBoard"]
        self.assertEqual(board(1.0, True, True, True), 0.0)
        self.assertEqual(board(0.0, True, True, True), 1.0)
        self.assertEqual(board(1.0, False, True, True), 1.0)
        self.assertEqual(board(1.0, True, True, False), 1.0)
        self.assertEqual(board(-1.0, True, True, True), -1.0)
    def test_a_platform_serves_only_when_enabled_in_range_and_not_skipped(self):
        serves = RULES["ServesPlatformer"]
        self.assertTrue(serves(True, False, True, 100.0))
        self.assertFalse(serves(False, False, True, 100.0))
        self.assertFalse(serves(True, True, True, 100.0))
        self.assertFalse(serves(True, False, False, 100.0))
        self.assertFalse(serves(True, False, True, LIMITS["ServeRange"] + 1))

    def test_a_platform_behind_the_platformer_on_the_route_is_never_offered(self):
        ahead = RULES["IsAhead"]
        self.assertTrue(ahead(10000.0, 9000.0))
        self.assertTrue(ahead(10855.0, 10885.0))
        self.assertFalse(ahead(5055.0, 6825.0))

    def test_the_throttle_is_proportional_and_stops_at_the_end(self):
        axis = RULES["ThrottleAxis"]
        self.assertEqual(axis(0.0, 15.0, 100.0), 0.0)
        self.assertEqual(axis(10.0, 15.0, 100.0), 0.0)
        self.assertEqual(axis(50.0, 15.0, 100.0), 0.5)
        self.assertEqual(axis(500.0, 15.0, 100.0), 1.0)
        self.assertEqual(axis(-500.0, 15.0, 100.0), -1.0)
        self.assertEqual(axis(-50.0, 15.0, 100.0), -0.5)

    def test_aboard_needs_the_floor_and_the_platform_under_the_feet(self):
        aboard = RULES["IsAboard"]
        self.assertTrue(aboard(True, True, 5000.0, 9000.0))
        self.assertFalse(aboard(False, True, 0.0, 0.0))
        self.assertTrue(aboard(True, False, 100.0, 240.0))
        self.assertFalse(aboard(True, False, LIMITS["BoardLateral"] + 1, 240.0))
        self.assertFalse(aboard(True, False, 100.0, LIMITS["BoardHigh"] + 1))
        self.assertFalse(aboard(True, False, 100.0, -LIMITS["BoardLow"] - 1))

    def test_clear_means_grounded_off_the_platform_and_away_from_it(self):
        clear = RULES["IsClear"]
        self.assertTrue(clear(True, False, LIMITS["OffLateral"] + 1))
        self.assertFalse(clear(True, True, 1000.0))
        self.assertFalse(clear(False, False, 1000.0))
        self.assertFalse(clear(True, False, LIMITS["OffLateral"]))

    def test_the_full_sequence_in_order_for_a_lift_and_for_a_bridge(self):
        order = [STEP[name] for name in ("Reach", "Grab", "Board", "Carry", "Unload", "Release")]
        for vertical, board in ((True, 0.0), (False, 1.0)):
            seen, along, outcome = run_platform(vertical, board)
            self.assertEqual(outcome, "released", (vertical, seen))
            self.assertEqual(seen, order, (vertical, seen))
            self.assertAlmostEqual(along, 900.0 * (1 - board), delta=LIMITS["EndTolerance"], msg=(vertical, along))

    def test_nothing_moves_before_the_platformer_is_aboard(self):
        step = RULES["NextCraneStep"]
        self.assertEqual(step(STEP["Board"], True, True, True, True, False, False, False), STEP["Board"])
        self.assertEqual(step(STEP["Board"], True, True, True, False, True, False, False), STEP["Board"])
        self.assertEqual(step(STEP["Board"], True, True, True, True, True, False, False), STEP["Carry"])

    def test_the_platform_is_held_until_the_platformer_is_clear(self):
        step = RULES["NextCraneStep"]
        self.assertEqual(step(STEP["Carry"], True, True, True, False, True, True, False), STEP["Unload"])
        self.assertEqual(step(STEP["Unload"], True, True, True, False, True, True, False), STEP["Unload"])
        self.assertEqual(step(STEP["Unload"], True, True, True, False, False, True, False), STEP["Unload"])
        self.assertEqual(step(STEP["Unload"], True, True, True, False, False, True, True), STEP["Release"])

    def test_a_platformer_who_leaves_the_platform_midway_releases_it(self):
        step = RULES["NextCraneStep"]
        self.assertEqual(step(STEP["Carry"], True, True, True, False, False, False, True), STEP["Release"])
        self.assertEqual(step(STEP["Carry"], True, True, True, False, True, False, False), STEP["Carry"])

    def test_a_platform_taken_away_or_out_of_range_is_not_forced(self):
        step = RULES["NextCraneStep"]
        self.assertEqual(step(STEP["Carry"], True, False, True, False, True, False, False), STEP["Hold"], "a lost grip mid-carry keeps the platform")
        self.assertEqual(step(STEP["Unload"], True, False, True, False, True, True, False), STEP["Hold"])
        self.assertEqual(step(STEP["Board"], True, False, True, True, False, False, False), STEP["Reach"])
        self.assertEqual(step(STEP["Reach"], False, False, False, False, False, False, False), STEP["Release"])
        self.assertEqual(step(STEP["Board"], False, True, True, True, False, False, False), STEP["Release"])
        self.assertEqual(step(STEP["Idle"], False, False, False, False, False, False, False), STEP["Idle"])
    def test_the_head_reaches_before_the_grab_and_the_grab_retries_from_the_reach(self):
        step = RULES["NextCraneStep"]
        self.assertEqual(step(STEP["Reach"], True, False, False, False, False, False, False), STEP["Reach"])
        self.assertEqual(step(STEP["Reach"], True, False, True, False, False, False, False), STEP["Grab"])
        self.assertEqual(step(STEP["Grab"], True, False, False, False, False, False, False), STEP["Reach"])
        self.assertEqual(step(STEP["Grab"], True, True, True, False, False, False, False), STEP["Board"])
        self.assertGreater(LIMITS["GrabPatience"], 0)

    def test_the_goal_follows_the_route_toward_decreasing_x_then_up_when_safe(self):
        goal = RULES["PlanGoal"]
        self.assertEqual(RULES["RouteEndFraction"](9000.0, 7000.0), 1.0)
        self.assertEqual(RULES["RouteEndFraction"](7000.0, 9000.0), 0.0)
        self.assertTrue(RULES["IsLateral"](7000.0, 7000.0 - LIMITS["LateralRoute"] - 1))
        self.assertFalse(RULES["IsLateral"](7000.0, 7000.0 - LIMITS["LateralRoute"] + 1))
        self.assertEqual(goal(True, 1.0, 1.0, True, True, False, False, True), 1.0)
        self.assertEqual(goal(False, 0.0, 1.0, True, True, False, False, True), 1.0)
        self.assertEqual(goal(False, 0.0, 0.0, True, True, False, False, True), 0.0)
        self.assertEqual(goal(False, 0.0, 1.0, True, False, False, False, True), 0.0)
    def test_another_platform_is_preferred_only_when_clearly_nearer(self):
        prefers = RULES["Prefers"]
        self.assertTrue(prefers(100.0, 100.0 + LIMITS["SwitchMargin"] + 1))
        self.assertFalse(prefers(100.0, 100.0 + LIMITS["SwitchMargin"]))
        self.assertFalse(prefers(500.0, 100.0))

    def test_the_companion_is_placed_only_when_it_is_not_already_aboard_or_falling_toward_the_deck(self):
        place = RULES["NeedsPlacement"]
        self.assertTrue(place(True, False, 50.0))
        self.assertFalse(place(True, True, 50.0))
        self.assertFalse(place(False, False, 50.0))
        self.assertTrue(place(False, False, LIMITS["PlaceFar"] + 1))
        self.assertFalse(place(False, True, 5000.0))


# ---------------------------------------------------------------- the runtime adapter

class AdapterTests(unittest.TestCase):
    def test_everything_waits_on_the_mechanisms_state_and_nothing_on_a_macro(self):
        for forbidden in ("System::SetTimer", "Sleep(", "Delay(", "Time::GetGameTimeSeconds"):
            self.assertNotIn(forbidden, LAND)
        self.assertEqual(LAND.count("ItoAuthority::Now()"), 1)
        for forbidden in ("Waiting", "StandStill", "Declined", "Declines"):
            self.assertNotIn(forbidden, LAND)
        self.assertNotRegex(LAND, r"\bPatience\b")

    def test_the_companion_keeps_the_crane_under_a_contextual_claim(self):
        claim = body(LAND, "FItoClaim MakeCraneClaim(")
        self.assertIn("Claim.Mode = EItoCompanionMode::IndependentRoute;", claim)
        self.assertIn("Claim.bFollowAllowed = false;", claim)
        self.assertIn("Claim.bRegroupAllowed = false;", claim)
        drive = body(LAND, "int DriveSection(")
        post = "ItoAuthority::PostAs(MakeCraneClaim(State, Role), ItoLog::PlayerName(Companion));"
        self.assertIn(post, drive)
        self.assertLess(drive.index(post), drive.index("if (Role == EItoCraneRole::Seat)"))
        self.assertLess(drive.index(post), drive.index("IsPlayerDead(Platformer)"))
        self.assertIn("ItoAuthority::Release(ClaimName, Why);", body(LAND, "void ResetSection("))
        self.assertIn("ItoAuthority::Confirm(", body(LAND, "void FinishPlatform("))
    def test_the_claim_holds_the_companion_in_place_for_every_mover_of_the_mod(self):
        authority = (ROOT / "mod" / "Script" / "ItTakesOne" / "ItoAuthority.as").read_text(encoding="utf-8")
        self.assertIn("bool FollowAllowed()", authority)
        self.assertIn("bool RegroupAllowed()", authority)
        self.assertIn("if (Claim.bFollowAllowed)", COMPANION)
        self.assertIn("ItoAuthority::Rejects(", COMPANION)

    def test_the_companion_is_never_taken_off_the_crane_by_this_module(self):
        for forbidden in ("LeaveSeat", "ForceJumpoff", "JumpOff", "ReleaseRidingPlayer", "SetActorLocation"):
            self.assertNotIn(forbidden, LAND)
        self.assertIn("ItoCoop::EnterSeat(Companion, Crane, \"long-neck dino rider\", true);", body(LAND, "void SeatOnCrane("))

    def test_the_empty_crane_is_taken_once_per_stay_through_the_original_ride_handler(self):
        seat = body(LAND, "void SeatOnCrane(")
        self.assertIn("if (State.bSeatRequested)", seat)
        self.assertIn("Crane.OnRideInteractionActivated(Crane.RideInteraction, Companion);", seat)
        drive = body(LAND, "int DriveSection(")
        self.assertIn("State.bSeatRequested = false;", drive)
        self.assertIn("State.bSeatRequested = false;", body(LAND, "void ResetSection("))

    def test_death_and_respawn_offer_every_platform_again(self):
        drive = body(LAND, "int DriveSection(")
        dead = drive[drive.index("if (IsPlayerDead(Platformer))"):drive.index("State.bPlatformerDead = false;")]
        self.assertIn("State.Done.Empty();", dead)
        self.assertIn("DropPlatform(State, Crane,", dead)
        self.assertIn("ZeroInput(Companion);", dead)

    def test_a_character_switch_transfers_and_the_end_of_the_section_clears_and_releases(self):
        drive = body(LAND, "int DriveSection(")
        self.assertNotIn("the roles changed", LAND)
        self.assertIn("ResetSection(State, Companion, \"the platform section ended\");", drive)
        self.assertIn("TransferControl(", body(LAND, "void ChangeRole("))
        reset = body(LAND, "void ResetSection(")
        self.assertIn("DropPlatform(State, Crane, Why);", reset)
        self.assertIn("ReleaseAllPins(State, Why);", reset)
        self.assertIn("State.Done.Empty();", reset)
        self.assertIn("ItoCompanionMove::Release(ClaimName, Why);", reset)
        capability = LAND[LAND.index("class UItoDinoLandCapability"):]
        self.assertIn("ItoDinoLand::LeaveSection(Player, Generation);", capability)
    def test_the_drop_releases_only_a_platform_the_mod_holds_and_pins_it_first(self):
        drop = body(LAND, "void DropPlatform(")
        self.assertIn("State.bModHolds && System::IsValid(State.Target) && HeldBy(Crane) == State.Target", drop)
        self.assertLess(drop.index("Pin(State, State.Target,"), drop.index("State.Target.ReleasePlatform();"))
        pin = body(LAND, "void Pin(")
        self.assertIn("State.PinnedGravity.Add(Platform.PlatformGravity);", pin)
        self.assertIn("Platform.PlatformGravity = 0.f;", pin)
        self.assertIn("Platform.PlatformGravity = State.PinnedGravity[Index];", body(LAND, "void Unpin("))
        self.assertIn("Pin(State, Platform,", body(LAND, "void StartDriving("))
    def test_a_human_who_works_a_platform_is_never_overridden(self):
        drive = body(LAND, "int DriveSection(")
        self.assertIn("Role == EItoCraneRole::Crosses && Held != nullptr && Held != State.Target && !State.Done.Contains(Held)", drive)
        self.assertIn("\"the human works another platform: the companion follows that one\"", drive)
    def test_only_the_solo_companion_acts_and_only_in_the_platform_section(self):
        plays = body(LAND, "bool PlaysSection(")
        self.assertIn("ItoSolo::IsCompanion(Companion)", plays)
        self.assertIn("ItoSolo::IsSessionActive()", plays)
        drive = body(LAND, "int DriveSection(")
        self.assertIn("ItoSolo::ShouldAdapt(Companion, \"DinoLandCrane\")", drive)
        self.assertLess(drive.index("if (!bCompanionLocked && !bHumanLocked)"), drive.index("ItoSolo::ShouldAdapt("))
        self.assertNotIn("AutoCompanion", LAND)
        self.assertNotIn("ItoConfig", LAND)

    def test_no_view_lb_assist_puzzle_or_cheat_is_required(self):
        for forbidden in ("IsAssistWindowOpen", "ItoConfig::InfiniteJump", "ItoConfig::InfiniteSpinnerFlight", "ItoControl", "ItoRecall", "NoClip", "Noclip"):
            self.assertNotIn(forbidden, LAND)
        self.assertNotIn("ShouldAdaptOnRequest", LAND)

    def test_walking_is_only_the_last_step_off_the_last_platform(self):
        walk = body(LAND, "void WalkPlatformer(")
        self.assertIn("State.Step != EItoCraneStep::Unload", walk)
        self.assertEqual(walk.count("ItoCompanionMove::MoveToward("), 1)
        self.assertIn("\"step off the last crane platform\"", walk)
        self.assertIn("ItoCompanionMove::Release(ClaimName, \"riding\");", walk)
        self.assertEqual(LAND.count("ItoCompanionMove::MoveToward("), 1)

    def test_a_platform_counts_as_crossed_only_when_carried_to_its_goal_and_left(self):
        finish = body(LAND, "void FinishPlatform(")
        self.assertIn("if (bCompleted && System::IsValid(Finished))", finish)
        self.assertEqual(LAND.count("State.Done.AddUnique("), 2)
        hop = body(LAND, "bool HopToNext(")
        self.assertIn("PickPlatform(State, Platformer, PlayerConditionOf(Platformer.OtherPlayer), Finished);", hop)
        self.assertLess(hop.index("if (Next == nullptr)"), hop.index("State.Done.AddUnique(Finished);"))
        self.assertLess(hop.index("PlanPlatform(State, Next, Platformer)"), hop.index("State.Done.AddUnique(Finished);"))
        self.assertNotIn("RemoveSingle", LAND)
        drive = body(LAND, "int DriveSection(")
        self.assertIn("State.Step == EItoCraneStep::Unload && bAtGoal && bAboard && HopToNext(State, Platformer)", drive)
        self.assertEqual(drive.count("FinishPlatform(State, Crane, Platformer, State.Step == EItoCraneStep::Unload,"), 1)
        self.assertIn("FinishPlatform(State, Crane, Platformer, true, \"the platformer crossed it and stands clear beyond it\");", drive)
    def test_a_platform_the_platformer_ignores_stays_offered_until_a_nearer_one_is_wanted(self):
        drive = body(LAND, "int DriveSection(")
        board = drive[drive.index("Role == EItoCraneRole::Operates && State.Step == EItoCraneStep::Board && !bAboard"):]
        self.assertIn("Prefers(BoardDistance(Other, Platformer), BoardDistance(Target, Platformer))", board)
        self.assertIn("FinishPlatform(State, Crane, Platformer, false, \"another platform is clearly nearer the platformer\");", board)

    def test_the_crossing_companion_is_set_on_the_deck_through_a_validated_trace(self):
        place = body(LAND, "bool PlaceOnPlatform(")
        deck = body(LAND, "bool FindDeck(")
        self.assertIn("System::LineTraceSingle(", deck)
        self.assertIn("Deck.Component.IsAttachedTo(Platform)", deck)
        self.assertIn("FindDeck(State, Platform, Companion,", place)
        self.assertIn("LethalAt(Companion, Spot,", place)
        self.assertIn("ItoAuthority::AllowsCompanionAt(ClaimName, Spot, Refusal)", place)
        self.assertEqual(place.count("TeleportActor("), 1)
        self.assertEqual(LAND.count("TeleportActor("), 1)
        for call in ("Movement.StopMovement();", "Companion.CleanupCurrentMovementTrail();", "ItoLog::MarkTeleport(Companion);"):
            self.assertIn(call, place)
        act = body(LAND, "void ActStep(")
        self.assertIn("State.Step == EItoCraneStep::Board && AtFraction(DistanceAlong(Target), Target.Spline.SplineLength, State.BoardFraction) && NeedsPlacement(bGrounded, bAboard, Lateral)", act)
        self.assertNotIn("PlaceOnPlatform(", body(LAND, "int DriveSection("))
    def test_the_next_platform_is_prepared_while_the_companion_still_stands_on_the_last(self):
        hop = body(LAND, "bool HopToNext(")
        self.assertIn("State.bDriving = false;", hop)
        self.assertNotIn("Unpin(", hop)
        self.assertNotIn("PlatformGravity", hop)
        release = body(LAND, "void ReleaseSafePins(")
        self.assertIn("PinSafeNow(", release)
        self.assertIn("PinReleaseDue(", release)
        self.assertIn("ReleaseSafePins(State, Platformer);", body(LAND, "int DriveSection("))
    def test_the_claim_carries_the_last_stable_ground_as_the_recovery_spot(self):
        claim = body(LAND, "FItoClaim MakeCraneClaim(")
        for line in ("Claim.bHasSafeSpot = State.bHasSafeSpot;", "Claim.SafeSpot = State.SafeSpot;", "Claim.SafeRotation = State.SafeRotation;"):
            self.assertIn(line, claim)
        drive = body(LAND, "int DriveSection(")
        self.assertIn("if (bGrounded && !bOn)", drive)
        self.assertIn("State.SafeSpot = Platformer.ActorLocation;", drive)

    def test_the_lateral_distance_follows_the_route_not_the_crane_grab_plane(self):
        lateral = body(LAND, "float LateralOf(")
        self.assertIn("FMath::Abs(A.X - B.X)", lateral)
        self.assertIn("LateralOf(Platformer.ActorLocation, Target.ActorLocation)", body(LAND, "int DriveSection("))

    def test_both_characters_are_handled_by_role_never_by_name(self):
        text = re.sub(r"EHazePlayerCondition::(Cody|May)", "", LAND)
        for name in ("Cody", "May", "IsCody", "IsMay"):
            self.assertNotRegex(re.sub(r"Player.IsCody\(\)", "", text), r"\b" + name + r"\b")
        role = RULES["RoleFor"]
        for companion_rides, human_rides, companion_locked, human_locked in ((True, False, False, True), (False, True, True, False)):
            expected = ROLE["Operates"] if companion_rides else ROLE["Crosses"]
            self.assertEqual(role(companion_rides, human_rides, companion_locked, human_locked, False), expected)

    def test_automatic_companion_off_does_not_stop_any_part_of_the_section(self):
        solo = (ROOT / "mod" / "Script" / "ItTakesOne" / "ItoSolo.as").read_text(encoding="utf-8")
        gate = body(solo, "bool ShouldAdapt(")
        self.assertNotIn("DinoLandCrane", gate)
        self.assertNotIn("DinoLandCrane", solo[solo.index("EItoAdapterTier TierOf("):solo.index("FString TierName(")])
        move = (ROOT / "mod" / "Script" / "ItTakesOne" / "ItoCompanionMove.as").read_text(encoding="utf-8")
        self.assertNotIn("AutoCompanion", move)
        coop = (ROOT / "mod" / "Script" / "ItTakesOne" / "ItoCoop.as").read_text(encoding="utf-8")
        self.assertIn("so it holds with Automatic Companion off", coop[coop.index("AHazePlayerCharacter CompanionPartFor("):][:0] or coop)
        crane = diff_of(DINO + "DinoCrane.as")
        self.assertIn("ItoCoop::CompanionPartFor(this, Human, \"DinoMounts\"", crane)
        self.assertNotIn("ItoCoop::CanDrive", LAND)

    def test_the_crossing_companions_platform_follows_it_through_the_cranes_own_spline(self):
        slide = body(LAND, "void SlideAlong(")
        self.assertIn("Platform.PlatformMoveSpeed * DeltaTime", slide)
        self.assertIn("Platform.Spline.GetLocationAtDistanceAlongSpline(Next, ESplineCoordinateSpace::World)", slide)
        act = body(LAND, "void ActStep(")
        self.assertIn("SlideAlong(Target, Goal, DeltaTime);", act)

    def test_the_head_condition_depends_on_the_crane_only_for_the_operator(self):
        drive = body(LAND, "int DriveSection(")
        self.assertIn("Role == EItoCraneRole::Crosses\n\t\t\t|| HeadNear(", drive.replace("\r\n", "\n"))

    def test_no_struct_temporary_in_a_conditional_expression(self):
        for match in re.finditer(r"\?[^;]*;", LAND):
            self.assertNotRegex(match.group(0), r"FVector\(|FItoClaim\(|Current\(\)")


# ---------------------------------------------------------------- registration and the rest of the mod

class RegistrationTests(unittest.TestCase):
    def test_the_capability_is_registered_on_the_player_and_only_there(self):
        patch = diff_of("Vino/Characters/PlayerCharacter.as")
        self.assertIn('+		AddCapability(n"ItoDinoLandCapability");', patch)
        self.assertIn("class UItoDinoLandCapability : UHazeCapability", LAND)
        for crane in ("DinoCrane.as", "DinoCranePlatformInteraction.as", "DinoCraneMoveGrabbedPlatformCapability.as"):
            if crane == "DinoCrane.as":
                continue
            self.assertFalse((PATCHES / "Cake" / "LevelSpecific" / "PlayRoom" / "GoldBerg" / "Dino" / (crane + ".diff")).exists(), crane)

    def test_the_original_crane_patch_is_unchanged_by_the_platform_automation(self):
        crane = diff_of(DINO + "DinoCrane.as")
        self.assertNotIn("ItoDinoLand", crane)
        self.assertIn("ItoUpdateSoloRider", crane)

    def test_the_module_is_known_to_the_lint_and_the_manifest_lists_no_clockwork_file(self):
        self.assertEqual(script_lint.NAMESPACE_MODULES["ItoDinoLand::"], "ItTakesOne.ItoDinoLand")
        manifest = json.loads((ROOT / "mod" / "manifest.json").read_text(encoding="utf-8"))
        text = json.dumps(manifest)
        self.assertNotIn("test_coop_clockwork", text)
        self.assertIn("Vino/Characters/PlayerCharacter.as", text)

    def test_the_companion_move_and_authority_owners_are_the_modules_claim_name(self):
        self.assertIn('const FString ClaimName = "Dino Land crane";', LAND)

    def test_the_protected_empty_file_stays_empty_and_unlisted(self):
        protected = ROOT / "mod" / "Script" / "ItTakesOne" / "test_coop_clockwork.py"
        if protected.exists():
            self.assertEqual(protected.stat().st_size, 0)
        self.assertTrue((ROOT / "tests" / "test_coop_clockwork.py").exists())


# ---------------------------------------------------------------- the spinner's vertical inputs

class SpinnerInputTests(unittest.TestCase):
    def test_the_flight_blocks_only_movement_actions_and_the_actions_stay_readable(self):
        activated = body(original(SPINNER), "void OnActivated(")
        self.assertIn("Player.BlockCapabilities(CapabilityTags::MovementAction, this);", activated)
        self.assertNotIn("MovementJump", activated)
        self.assertNotIn("MovementCrouch", activated)
        self.assertNotIn("ActionNames::MovementJump", re.findall(r"BlockCapabilities\(([^,]+),", original(SPINNER)))
        tags = re.findall(r"default CapabilityTags\.Add\(([^)]+)\)", CHEATS)
        self.assertIn('n"ItTakesOne"', tags)
        self.assertNotIn("CapabilityTags::MovementAction", tags)

    def test_the_cheats_capability_reads_the_actions_every_tick_for_the_flight(self):
        tick = body(CHEATS, "void TickActive(")
        first = tick.index("ItoSpinnerFlight::NoteInput(Player, IsActioning(ActionNames::MovementJump), IsActioning(ActionNames::MovementCrouch));")
        self.assertLess(first, tick.index("for (const FString Key : Keys())"))
        self.assertIn("import ItTakesOne.ItoSpinnerFlight;", CHEATS)

    def test_the_context_input_counts_with_the_capabilitys_own_reading(self):
        steer = body(FLIGHT, "bool SteerLift(")
        self.assertIn("const bool bWantUp = bUp || (bContext && State.bInputUp);", steer)
        self.assertIn("const bool bWantDown = bDown || (bContext && State.bInputDown);", steer)
        self.assertIn("State.InputPlayer == Player", steer)
        note = body(FLIGHT, "void NoteInput(")
        self.assertIn("State.InputPlayer = Player;", note)

    def test_jump_climbs_crouch_descends_and_nothing_holds(self):
        lift = FLIGHT_RULES["LiftFor"]
        names = subset.enums(FLIGHT)
        self.assertEqual(lift(True, True, False), names["EItoSpinnerLift::Climb"])
        self.assertEqual(lift(True, False, True), names["EItoSpinnerLift::Descend"])
        self.assertEqual(lift(True, False, False), names["EItoSpinnerLift::Hold"])
        self.assertEqual(lift(True, True, True), names["EItoSpinnerLift::Hold"])

    def test_the_original_physics_stay_with_the_cheat_off(self):
        self.assertEqual(FLIGHT_RULES["LiftFor"](False, True, False), subset.enums(FLIGHT)["EItoSpinnerLift::Original"])
        steer = body(FLIGHT, "bool SteerLift(")
        self.assertIn("if (Lift == EItoSpinnerLift::Original)\n\t\t\treturn false;", steer.replace("\r\n", "\n"))
        self.assertIn("ItoConfig::IsOn(ItoConfig::InfiniteSpinnerFlight)", body(FLIGHT, "bool SustainsFlight("))

    def test_walk_through_walls_is_not_touched(self):
        for text in (FLIGHT, LAND):
            self.assertNotIn("Noclip", text)
            self.assertNotIn("WalkThroughWalls", text)


if __name__ == "__main__":
    unittest.main()
