"""B8E472 (log 049, reports ITO-3DVCVK, ITO-3ETYYZ, ITO-PMFSCC and ITO-S9V4XT): Dino Land keeps the platforms through a
character switch and plans every hold from the level, the Hopscotch grind frees both routes by removing only the co-op fail-safe,
the drawing board is held by the companion and draws ONE once, and the F10 menu shows the real shortcuts and an X button.
Rules run as the shipped AngelScript (as_subset); level pins read the cooked levels and log pins read it_takes_one_049.log when
present. Runtime is tested manually.
"""
import math
import re
import struct
import unittest
from types import SimpleNamespace as NS

import as_subset as subset
from helpers import LOGS, REAL_GAME, ROOT, patcher
from test_spaced_out_sidescroller import body, source

import mechanism_catalog as mc
import script_lint
import test_c7a482 as dino
import test_g6bs8w as hop

LOG_049 = LOGS / "it_takes_one_049.log"
LEVEL_OFFSET = -50000.0
PATCHES = ROOT / "mod" / "patches"
GRIND = "Cake/LevelSpecific/Hopscotch/HopscotchGrindCheckActor.as"
TOY = "Cake/LevelSpecific/Music/LevelMechanics/Classic/SideContent/DrawingToy.as"
VALVE = "Vino/LevelSpecific/Garden/ValveTurnInteractionCapability.as"
DEATH_VOLUME = "Vino/Checkpoints/Volumes/DeathVolume.as"

LAND = source("ItoDinoLand.as")
AUTHORITY = source("ItoAuthority.as")
HOPSCOTCH = source("ItoHopscotch.as")
DRAWING = source("ItoDrawingToy.as")
MENU = source("ItoMenu.as")
CONTROL = source("ItoControl.as")
CONFIG = source("ItoConfig.as")

ENUMS = subset.enums(LAND)
LIMITS = subset.constants(LAND)
RULES, _ = subset.load(LAND, ["RoleFor", "IsLateral", "RouteEndFraction", "PlanGoal", "PlanBoard", "PressToward", "AtFraction", "HasPassed",
                              "PinSafeNow", "PinReleaseDue", "NextCraneStep", "HoldStep", "TransferStep"], ENUMS)
STEP = {name: ENUMS["EItoCraneStep::" + name] for name in ("Idle", "Reach", "Grab", "Board", "Carry", "Unload", "Release", "Hold")}
ROLE = {name: ENUMS["EItoCraneRole::" + name] for name in ("None", "Seat", "Operates", "Crosses", "Stays")}
AUTH, _ = subset.load(AUTHORITY, ["NewGeneration", "ReleasesGeneration"])
RAILS = {name: subset.Text(value) for name, value in re.findall(r'const FString (\w+Rail) = "([^"]+)";', HOPSCOTCH)}
GRIND_RULES, _ = subset.load(HOPSCOTCH, ["GrindRoute", "RouteName", "CompletesSecondRoute"], subset.enums(HOPSCOTCH), RAILS)
HOP_LIMITS = subset.constants(HOPSCOTCH)
DRAW, _ = subset.load(DRAWING, ["WaypointAcross", "WaypointUpward", "AxisToward", "WaypointReached", "CancelsDemo", "ValveComponent"])
DRAW_LIMITS = subset.constants(DRAWING)
MENU_ENUMS = {**subset.enums(MENU), "ItoConfig::InfiniteJump": "Text('InfiniteJump')"}
MENU_RULES, _ = subset.load(MENU, ["CommandXbox", "CommandPlayStation", "Shortcut"], MENU_ENUMS)
ACTION = {name: MENU_ENUMS["EItoMenuAction::" + name] for name in ("Nothing", "Recall", "Switch", "Assist", "Report", "Reset", "Close")}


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


def log_049():
    if not LOG_049.exists():
        raise unittest.SkipTest("log 049 not available")
    return LOG_049.read_text(encoding="utf-8", errors="replace")


def died(log, event):
    match = re.search(r"#" + event + r" \w+ died at \((-?\d+), (-?\d+), (-?\d+)\)", log)
    if match is None:
        raise AssertionError(f"death {event} not in log 049")
    return tuple(float(value) for value in match.groups())


def _convex_corners(blob):
    for offset in range(0, len(blob) - 96):
        values = struct.unpack_from("<24f", blob, offset)
        if all(math.isfinite(v) and abs(v) < 100000 for v in values) and sum(1 for v in values if abs(v) > 1.0) >= 18:
            return [values[i:i + 3] for i in range(0, 24, 3)]
    return None


def volume_distance(pkg, owner, level_point):
    """Distance from a level-space point to the brush box of a placed volume (0 inside), in the volume's own frame."""
    paths = {pkg.path(i): i for i in range(1, len(pkg.exports) + 1)}
    brush = next((p for p in paths if p.endswith("." + owner + ".BrushComponent0")), None)
    if brush is None:
        raise AssertionError(f"{owner} not in the level")
    values = pkg.values(paths[brush])
    location = values.get("RelativeLocation", (0, 0, 0))
    scale = values.get("RelativeScale3D", (1, 1, 1))
    axes = mc._axes(values.get("RelativeRotation", (0, 0, 0)))
    corners = _convex_corners(pkg.values(paths[brush + ".BodySetup_0"])["AggGeom"]["ConvexElems"])
    delta = [level_point[k] - location[k] for k in range(3)]
    local = [sum(delta[k] * axes[j][k] for k in range(3)) for j in range(3)]
    gaps = []
    for j in range(3):
        low = min(c[j] for c in corners) * scale[j]
        high = max(c[j] for c in corners) * scale[j]
        gaps.append(max(low - local[j], 0.0, local[j] - high))
    return math.sqrt(sum(g * g for g in gaps)), local


def to_level(world):
    return (world[0], world[1], world[2] - LEVEL_OFFSET)


# ---------------------------------------------------------------- Dino Land: the switch only transfers control

class DinoSwitchTests(unittest.TestCase):
    def test_log_049_shows_the_old_switch_dropping_platform_9(self):
        log = log_049()
        self.assertIn("#00374 View pressed", log)
        self.assertRegex(log, r"#00383 the crane still holds \S+ 'DinoCranePlatformInteraction9' .* with no step: released")
        self.assertRegex(log, r"#00493 the crane still holds \S+ 'DinoCranePlatformInteraction9' .* with no step: released")

    def test_a_role_change_transfers_control_and_never_resets_or_drops(self):
        change = body(LAND, "void ChangeRole(")
        self.assertIn("TransferControl(State, Companion, From, Role);", change)
        self.assertNotIn("ResetSection(", change)
        self.assertNotIn("DropPlatform(", change)
        transfer = body(LAND, "void TransferControl(")
        for call in ("ZeroInput(Companion);", "ZeroInput(Human);", "Pin(State, State.Target,", "TransferStep(To,"):
            self.assertIn(call, transfer)
        for forbidden in ("ReleasePlatform", "Done.Empty", "DropPlatform(", "ResetSection("):
            self.assertNotIn(forbidden, transfer)
        self.assertIn("nothing dropped", transfer)

    def test_the_crane_never_lets_go_of_a_platform_it_already_holds_after_a_switch(self):
        self.assertNotIn("with no step: released", LAND)
        self.assertEqual(LAND.count(".ReleasePlatform("), 1, "only DropPlatform releases the crane's grip")
        drop = body(LAND, "void DropPlatform(")
        self.assertLess(drop.index("Pin(State,"), drop.index(".ReleasePlatform("), "the platform is pinned before the grip opens")
        self.assertIn("State.bModHolds", drop)
        TransferStep = RULES["TransferStep"]
        self.assertEqual(TransferStep(ROLE["Operates"], True, True, False), STEP["Hold"])
        self.assertEqual(TransferStep(ROLE["Operates"], False, False, True), STEP["Hold"], "a platform the human left in the crane is adopted")
        self.assertEqual(TransferStep(ROLE["Operates"], True, False, False), STEP["Reach"])
        self.assertEqual(TransferStep(ROLE["Operates"], False, False, False), STEP["Idle"])
        self.assertEqual(TransferStep(ROLE["Crosses"], True, False, False), STEP["Hold"])
        self.assertEqual(TransferStep(ROLE["Crosses"], False, False, True), STEP["Hold"])
        self.assertEqual(TransferStep(ROLE["Crosses"], False, False, False), STEP["Idle"])

    def test_the_old_capabilitys_deactivation_cannot_release_the_new_owner(self):
        leave = body(LAND, "void LeaveSection(")
        self.assertIn("ItoAuthority::ReleaseGeneration(ClaimName, Generation,", leave)
        self.assertNotIn("DropPlatform(", leave)
        self.assertLess(leave.index("ResetSection("), leave.index("ZeroInput(Player);"), "only a session or level end resets the section")
        capability = LAND[LAND.index("class UItoDinoLandCapability"):]
        self.assertIn("ItoDinoLand::LeaveSection(Player, Generation);", capability)
        self.assertIn("ItoAuthority::PostAs(MakeCraneClaim(", body(LAND, "int DriveSection("))
        self.assertTrue(AUTH["ReleasesGeneration"]("Dino Land crane", 3, "Dino Land crane", 3))
        self.assertFalse(AUTH["ReleasesGeneration"]("Dino Land crane", 4, "Dino Land crane", 3), "a stale owner never frees the new claim")
        self.assertFalse(AUTH["ReleasesGeneration"]("Other", 3, "Dino Land crane", 3))
        self.assertFalse(AUTH["ReleasesGeneration"]("", 0, "", 0))
        self.assertTrue(AUTH["NewGeneration"](False, "", "May"))
        self.assertTrue(AUTH["NewGeneration"](True, "May", "Cody"), "the new companion's first post is a new generation")
        self.assertFalse(AUTH["NewGeneration"](True, "Cody", "Cody"))

    def test_a_held_platform_waits_for_the_platformer_and_moves_on_only_when_safe(self):
        hold = RULES["HoldStep"]
        self.assertEqual(hold(False, True, True, True, False, False, False), STEP["Reach"])
        self.assertEqual(hold(True, True, False, True, False, False, False), STEP["Hold"], "May keeps her support right after a switch")
        self.assertEqual(hold(True, True, True, True, False, False, False), STEP["Carry"])
        self.assertEqual(hold(True, True, False, False, False, False, False), STEP["Carry"], "an unsafe spot is left toward the goal at once")
        self.assertEqual(hold(True, True, False, True, True, False, False), STEP["Unload"])
        self.assertEqual(hold(True, False, False, True, False, True, False), STEP["Board"])
        self.assertEqual(hold(True, False, True, True, False, False, True), STEP["Board"])
        self.assertEqual(hold(True, False, False, True, False, False, False), STEP["Hold"])
        step = RULES["NextCraneStep"]
        self.assertEqual(step(STEP["Carry"], True, False, True, False, True, False, False), STEP["Hold"])
        self.assertEqual(step(STEP["Unload"], True, False, True, False, True, True, False), STEP["Hold"])

    def test_the_hold_presses_toward_the_spline_end_and_a_pin_needs_no_crane(self):
        self.assertEqual(RULES["PressToward"](1.0), 1.0)
        self.assertEqual(RULES["PressToward"](0.0), -1.0)
        self.assertEqual(LIMITS["EndTolerance"], 5.0, "a platform held 18 uu short of platform 9's top killed May (log 049 #01028)")
        self.assertFalse(RULES["AtFraction"](882.0, 900.0, 1.0))
        self.assertTrue(RULES["AtFraction"](897.0, 900.0, 1.0))
        pin = body(LAND, "void Pin(")
        self.assertIn("PlatformGravity = 0.f;", pin)
        self.assertTrue(RULES["PinSafeNow"](True, True, False, False, LIMITS["OffLateral"] + 1))
        self.assertFalse(RULES["PinSafeNow"](True, True, True, False, 1000.0))
        self.assertFalse(RULES["PinSafeNow"](True, False, False, False, 1000.0))
        self.assertFalse(RULES["PinSafeNow"](True, True, False, True, 1000.0))
        self.assertFalse(RULES["PinSafeNow"](False, True, False, False, 1000.0))
        self.assertFalse(RULES["PinReleaseDue"](LIMITS["SafeFrames"] - 1))
        self.assertTrue(RULES["PinReleaseDue"](LIMITS["SafeFrames"]))
        self.assertTrue(RULES["HasPassed"](10000.0, 10000.0 + LIMITS["OffLateral"] + 1))
        self.assertFalse(RULES["HasPassed"](10000.0, 10200.0))

    def test_the_checkpoint_start_gives_the_companion_its_own_claim(self):
        role = RULES["RoleFor"]
        self.assertEqual(role(False, False, True, False, False), ROLE["Stays"], "log 049 #00082-#00109: no claim let Smart Follow pull May off")
        self.assertEqual(role(False, False, True, False, True), ROLE["Stays"])
        self.assertEqual(role(False, False, False, True, True), ROLE["Seat"])
        self.assertEqual(role(True, False, False, True, False), ROLE["Operates"])
        self.assertEqual(role(False, True, True, False, False), ROLE["Crosses"])
        self.assertIn("keeps its place on the platform route", LAND)
        self.assertIn("KeepPlace(State, Companion);", body(LAND, "int DriveSection("))


# ---------------------------------------------------------------- Dino Land: every hold planned from the level

class DinoPlanTests(unittest.TestCase):
    def test_the_deck_trace_starts_on_the_platforms_own_deck_and_ignores_the_others(self):
        find = body(LAND, "bool FindDeck(")
        self.assertIn("DeckBounds(Platform,", find)
        self.assertIn("IgnoreAllPlatforms(State, Platform, Ignore);", find)
        self.assertIn("IsAttachedTo(Platform)", find)
        self.assertNotIn("+ 700", find)
        self.assertIn("PlaceOnPlatform", LAND)
        self.assertIn("FindDeck(State, Platform,", body(LAND, "bool PlaceOnPlatform("))

    def test_log_049_platform_10_was_hidden_under_platform_9(self):
        log = log_049()
        match = re.search(r"#00772 no deck of \S+ 'DinoCranePlatformInteraction10' .* found under \((-?\d+), (-?\d+), (-?\d+)\)", log)
        self.assertIsNotNone(match)
        x = float(match.group(1))
        found = dino.platforms()
        top9 = max(found["DinoCranePlatformInteraction9"]["ends"], key=lambda end: end[2])
        self.assertLess(abs(top9[0] - x), 460.0, "platform 9's deck spans the column the old trace started in")
        self.assertGreater(top9[2], float(match.group(3)) - LEVEL_OFFSET, "platform 9 stands above platform 10's deck")

    def test_lethal_spots_are_checked_against_the_death_volumes_the_level_places(self):
        self.assertIn("LethalSample(Player, Feet + FVector(0.f, 0.f, Rise), Types, Ignore, OutVolume)", body(LAND, "bool LethalAt("))
        sample = body(LAND, "bool LethalSample(")
        self.assertIn("System::SphereOverlapActors(", sample)
        self.assertIn("ADeathVolume::StaticClass()", sample)
        self.assertIn("InsideBounds(Volume, Sample, SampleRadius)", sample, "the bounds do not depend on the volume's collision channel")
        self.assertIn("Gameplay::GetAllActorsOfClass(ADeathVolume::StaticClass(), Volumes);", body(LAND, "void RefreshPlatforms("))
        kills = body(LAND, "bool KillsPlayer(")
        for token in ("Volume.bEnabled", "Volume.bKillsCody", "Volume.bKillsMay"):
            self.assertIn(token, kills)
        plan = body(LAND, "bool PlanPlatform(")
        self.assertIn("LethalAt(", plan)
        self.assertIn("OnwardAt(", plan)
        self.assertIn("PlanGoal(", plan)
        self.assertIn("no safe end: not served", plan)
        original_volume = original(DEATH_VOLUME)
        for token in ("bKillsCody", "bKillsMay", "void DisableDeathVolume()"):
            self.assertIn(token, original_volume)

    def test_log_049_deaths_on_platform_9_were_inside_death_volume_14(self):
        log = log_049()
        pkg, _ = dino.level()
        point = to_level(died(log, "01028"))
        gap, _ = volume_distance(pkg, "DeathVolume14", point)
        self.assertEqual(gap, 0.0, point)
        top9 = max(dino.platforms()["DinoCranePlatformInteraction9"]["ends"], key=lambda end: end[2])
        self.assertLess(abs(point[0] - top9[0]), 460.0, "May stood on platform 9's deck")

    def test_each_platform_goal_follows_its_ends_safety_and_continuation(self):
        goal, board = RULES["PlanGoal"], RULES["PlanBoard"]
        found = dino.platforms()
        start, end = found["DinoCranePlatformInteraction10"]["ends"]
        self.assertTrue(RULES["IsLateral"](start[0], end[0]))
        route_end = RULES["RouteEndFraction"](start[0], end[0])
        west = 0.0 if start[0] < end[0] else 1.0
        self.assertEqual(route_end, west)
        self.assertEqual(goal(True, route_end, 1.0, True, True, False, False, False), west)
        self.assertEqual(board(west, True, True, True), 1.0 - west)
        for name in ("DinoCranePlatformInteraction9", "DinoCranePlatformInteraction6", "DinoCranePlatformInteraction15"):
            start, end = found[name]["ends"]
            self.assertFalse(RULES["IsLateral"](start[0], end[0]), name)
            self.assertGreater(end[2], start[2], name)
        # Platform 9: only its top is safe, nothing continues within reach and the ride up crosses DeathVolume14: a bridge at the top.
        self.assertEqual(goal(False, 0.0, 1.0, False, True, False, False, True), 1.0)
        self.assertEqual(board(1.0, False, True, False), 1.0)
        self.assertEqual(board(1.0, True, True, False), 1.0, "a lethal ride makes it a bridge even when both ends are safe")
        # Platform 6: the onward probe from the top meets the thorns of DeathVolume9, the bottom continues, the platformer arrives
        # at the bottom (Checkpoint_2): it still lifts to the top.
        self.assertEqual(goal(False, 0.0, 1.0, True, True, True, False, True), 1.0)
        self.assertEqual(board(1.0, True, True, True), 0.0)
        # Platform 15 continues at its top.
        self.assertEqual(goal(False, 0.0, 1.0, True, True, False, True, True), 1.0)
        # A platformer who comes from above rides down to the only end that continues.
        self.assertEqual(goal(False, 0.0, 1.0, True, True, True, False, False), 0.0)
        self.assertEqual(goal(False, 0.0, 1.0, False, False, True, True, True), -1.0, "never held where it kills")
        self.assertEqual(goal(False, 0.0, 1.0, True, False, True, True, True), 0.0, "the higher end is no proof of safety")
        self.assertEqual(goal(True, 1.0, 1.0, False, False, False, False, False), -1.0)
        self.assertEqual(goal(True, 1.0, 1.0, True, False, False, False, False), 0.0, "the route end is no proof of safety")
        self.assertEqual(board(-1.0, True, True, True), -1.0)

    def test_the_level_places_the_kill_zones_the_plan_must_see(self):
        pkg, _ = dino.level()
        found = dino.platforms()
        top9 = max(found["DinoCranePlatformInteraction9"]["ends"], key=lambda end: end[2])
        bottom9 = min(found["DinoCranePlatformInteraction9"]["ends"], key=lambda end: end[2])
        ride = [(top9[0] - 300.0, top9[1] + 610.0, z) for z in range(int(bottom9[2]), int(top9[2]) + 145, 20)]
        self.assertTrue(any(volume_distance(pkg, "DeathVolume14", point)[0] == 0.0 for point in ride), "the ride up platform 9 crosses DeathVolume14")
        thorn = (5830.0, 45095.0, 7591.0)
        self.assertEqual(volume_distance(pkg, "DeathVolume9", thorn)[0], 0.0, "the thorns west of platform 6's top kill")
        path = body(LAND, "bool PathLethal(")
        self.assertIn("LethalAt(Player, Feet, BodyHeight + High.Z - Feet.Z, OutVolume)", path)
        self.assertIn("PathLethal(Platformer, Feet0, Feet1, PathVolume)", body(LAND, "bool PlanPlatform("))


# ---------------------------------------------------------------- Hopscotch: both grind routes

class GrindRouteTests(unittest.TestCase):
    def test_log_049_deaths_were_inside_the_co_op_fail_safe_volume(self):
        log = log_049()
        pkg = hop.package("Hopscotch_BP")
        for event in ("01423", "01461", "01538"):
            gap, _ = volume_distance(pkg, "DeathVolume_GrindSectionFailSafe", to_level(died(log, event)))
            self.assertLessEqual(gap, HOP_LIMITS["DeathReach"], event)

    def test_only_that_volume_is_removed_through_its_original_function(self):
        self.assertIn('const FString FailSafeVolume = "DeathVolume_GrindSectionFailSafe";', HOPSCOTCH)
        code = added(GRIND)
        open_fail_safe = body(code, "void ItoOpenFailSafe(")
        self.assertIn("ItoFailSafe.DisableDeathVolume();", open_fail_safe)
        self.assertEqual(code.count("DisableDeathVolume("), 1)
        self.assertNotIn("DisableGrinding", code, "the level's own removal handler also stops BP_GrindSpline4")
        self.assertNotIn("Trigger_RemoveGrindFailSafe", code)
        self.assertIn("Actor.Name.ToString() == ItoHopscotch::FailSafeVolume", code)
        for forbidden in ("InfiniteHealth", "Noclip", "SetActorEnableCollision(", "bKillsCody = false", "bKillsMay = false"):
            self.assertNotIn(forbidden, code)

    def test_the_routes_are_told_apart_by_rail(self):
        route = GRIND_RULES["GrindRoute"]
        self.assertEqual(route(0, "BP_GrindSpline4", 0.0), 1)
        self.assertEqual(route(0, "BP_GrindSpline5", 0.0), 2)
        self.assertEqual(route(0, "BP_GrindSpline11", HOP_LIMITS["CurtainX"] - 1), 2)
        self.assertEqual(route(1, "BP_GrindSpline11", HOP_LIMITS["CurtainX"] + 1), 1)
        self.assertEqual(route(2, "BP_GrindSpline6", 0.0), 2)
        self.assertIn("past the cow", GRIND_RULES["RouteName"](2))

    def test_the_second_route_finishes_the_section_for_the_companion_once(self):
        done = GRIND_RULES["CompletesSecondRoute"]
        self.assertTrue(done(True, False, True, False))
        self.assertFalse(done(True, False, True, True))
        self.assertFalse(done(True, True, True, False), "the station route keeps its own release")
        self.assertFalse(done(False, False, True, False))
        self.assertFalse(done(True, False, False, False))
        code = added(GRIND)
        watch = body(code, "void ItoWatchSecondRoute(")
        self.assertIn("ItoSectionDone.NetTriggerEnter(Companion);", watch)
        self.assertIn("bItoVirtualExit = true;", watch)
        self.assertIn("ItoHopscotch::CompletesSecondRoute(", watch)

    def test_deaths_on_the_grind_are_attributed_without_per_frame_logs(self):
        code = added(GRIND)
        self.assertIn("ItoHopscotch::DeathCause(Human, ItoAlive)", body(code, "void ItoWatchHealth("))
        cause = body(HOPSCOTCH, "FString DeathCause(")
        self.assertIn("System::SphereOverlapActors(", cause)
        self.assertIn("ADeathVolume::StaticClass()", cause)


# ---------------------------------------------------------------- the drawing board

class DrawingBoardTests(unittest.TestCase):
    def waypoints(self):
        return [(DRAW["WaypointAcross"](i), DRAW["WaypointUpward"](i)) for i in range(DRAW_LIMITS["Waypoints"])]

    def test_one_is_drawn_with_strokes_the_two_valves_can_make_together(self):
        points = self.waypoints()
        for a, b in zip(points, points[1:]):
            across, upward = abs(b[0] - a[0]), abs(b[1] - a[1])
            self.assertTrue(across == 0 or upward == 0 or abs(across - upward) < 1e-6, (a, b))
            self.assertNotEqual(a, b)
        for across, upward in points:
            self.assertTrue(0 < across < 100 and 0 < upward < 100)
        xs = [p[0] for p in points]
        self.assertAlmostEqual((min(xs) + max(xs)) / 2, 50.0, delta=1.0)
        self.assertEqual(len(points), 16)

    def test_the_pen_steps_toward_each_point_and_any_human_stick_cancels(self):
        self.assertEqual(DRAW["AxisToward"](10.0, 20.0), 1.0)
        self.assertEqual(DRAW["AxisToward"](20.0, 10.0), -1.0)
        self.assertEqual(DRAW["AxisToward"](20.1, 20.0), 0.0)
        self.assertTrue(DRAW["WaypointReached"](36.1, 36.4, 36.0, 36.5))
        self.assertFalse(DRAW["WaypointReached"](30.0, 36.5, 36.0, 36.5))
        self.assertTrue(DRAW["CancelsDemo"](0.5))
        self.assertFalse(DRAW["CancelsDemo"](0.1))
        self.assertEqual(DRAW["ValveComponent"](True, 1.0), 1.0)
        self.assertEqual(DRAW["ValveComponent"](False, 1.0), -1.0)

    def test_the_companion_takes_the_free_control_through_its_original_interaction(self):
        code = added(TOY)
        approach = body(code, "void ItoApproach(")
        for call in ("ItoCoop::CompanionPartFor(this, Human, \"DrawingToy\"", "ItoHopscotch::WalkCompanion(", "Free.EnterInteraction.StartActivating(Companion);",
                     "Free.EnterInteraction.OnTriggerComponentActivated(Free.EnterInteraction, Companion);"):
            self.assertIn(call, approach)
        self.assertIn("ItoHopscotch::PenStep(bHumanHolds, bCompanionHolds)", code)
        self.assertIn("Held.ForceEnd();", body(code, "void ItoLetGo("))
        self.assertIn("Smart Follow suspended", body(code, "void ItoDraw("))
        self.assertIn("ItoHopscotch::PostTask(\"Drawing board\"", body(code, "void ItoDraw("))
        patched = patcher.apply(original(TOY), diff_of(TOY))
        tick = body(patched, "void Tick(float DeltaSeconds)")
        self.assertTrue(tick.lstrip("{").lstrip().startswith("ItoTick(DeltaSeconds);"))

    def test_one_runs_once_per_session_and_the_human_then_draws_with_one_stick(self):
        code = added(TOY)
        draw = body(code, "void ItoDraw(")
        self.assertIn("if (!bItoOneDone && !bItoOneRunning)", draw)
        self.assertIn("ItoDrawingToy::SetFree(true);", draw)
        stop = body(code, "void ItoStopOne(")
        self.assertIn("bItoOneDone = true;", stop)
        self.assertIn("bItoOneDone = false;", body(code, "void ItoEndSession("))
        self.assertIn("ItoDrawingToy::CancelRequested()", body(code, "void ItoStepOne("))
        steer = body(DRAWING, "void SteerValve(")
        self.assertIn("State.bCancel = true;", steer)
        self.assertIn("InputDir = Shared;", steer)
        self.assertIn("ItoSolo::IsSessionActive()", steer)
        valve = added(VALVE)
        self.assertIn("ItoDrawingToy::SteerValve(PlayerOwner, InteractionActor, InputDir);", valve)
        self.assertIn("ItoDrawingToy::SteerValve", script_lint.GATED_ENTRY_POINTS)
        self.assertEqual(script_lint.NAMESPACE_MODULES["ItoDrawingToy::"], "ItTakesOne.ItoDrawingToy")

    def test_the_original_board_clears_through_its_flag_and_draws_wherever_the_pen_moves(self):
        toy = original(TOY)
        self.assertIn("bClearingPaint = true;", body(toy, "void ResetPaintablePlane("))
        self.assertIn("YCurrentValue = LeftInteraction.SyncComponent.Value - 50;", toy)
        self.assertIn("XCurrentValue = RightInteraction.SyncComponent.Value - 50;", toy)
        self.assertIn("if(LastDrawLocation != DrawLocation.GetWorldLocation())", toy)


# ---------------------------------------------------------------- the F10 menu

class MenuShortcutTests(unittest.TestCase):
    def test_shortcuts_come_from_the_real_bindings(self):
        shortcut = MENU_RULES["Shortcut"]
        self.assertEqual(shortcut(ACTION["Nothing"], True, 1, True), "", "no hotkey outside the actions")
        self.assertEqual(shortcut(ACTION["Report"], True, 1, True), "F5", "no direct controller button: the row itself is confirmed")
        self.assertEqual(shortcut(ACTION["Recall"], True, 1, True), "F6 / LB / L1")
        self.assertEqual(shortcut(ACTION["Recall"], True, 0, True), "F6")
        self.assertEqual(shortcut(ACTION["Switch"], True, 1, True), "F7 / View / Touchpad")
        self.assertEqual(shortcut(ACTION["Switch"], True, 1, False), "F7")
        self.assertEqual(shortcut(ACTION["Assist"], True, 2, True), "RB + View / R1 + Touchpad", "Assist Puzzle has no keyboard shortcut")
        self.assertEqual(shortcut(ACTION["Assist"], True, 0, True), "")
        self.assertEqual(shortcut(ACTION["Close"], True, 1, True), "F10 / Esc / B / Circle")
        self.assertEqual(shortcut(ACTION["Reset"], True, 1, True), "")
        self.assertIn("return CVar_ItoCompanionCommandKey.GetInt();", body(CONTROL, "int CommandSlot("))
        self.assertIn("return CVar_ItoSwitchCharacter.GetInt() != 0;", body(CONTROL, "bool ViewSwitches("))
        self.assertIn("ItoMenu::Shortcut(Row.Action, bGamepad, ItoControl::CommandSlot(), ItoControl::ViewSwitches())", MENU)
        ini = (ROOT / "mod" / "input" / "WindowsInput.ini").read_text(encoding="utf-8")
        for action, key in (("ItoRecallKey", "F6"), ("ItoViewKey", "F7"), ("ItoReportKey", "F5"), ("ItoMenuKey", "F10"),
                            ("ItoView", "Gamepad_Special_Left")):
            self.assertIn(f'ActionName="{action}",bShift=False,bCtrl=False,bAlt=False,bCmd=False,Key={key},', ini)

    def test_the_column_starts_at_one_x_small_and_discreet_beside_every_label(self):
        paint = body(MENU, "void PaintText(")
        self.assertEqual(paint.count("Write(Context, Row.Shortcut, ShortcutLeft(), "), 2)
        self.assertIn("return ShortcutRight() - ItoText::EstimateWidth(Close, ItoText::PointSize(ShortcutPoints, LayoutUnit()));",
                      body(MENU, "float ShortcutLeft("))
        self.assertIn("ShortcutPoints, Dim);", paint)
        const = {name: float(value) for name, value in re.findall(r"const float (\w+) = ([\d.]+)f;", MENU)}
        labels = re.findall(r'(?:Toggle|Choice)\("[A-Z]+", \w+, "([^"]+)"', CONFIG) + re.findall(r'AddRow\(Rows, EItoMenuRow::Action, "([^"]+)"', MENU)
        shortcuts = {"Recall Companion": "F6 / LS / L3", "Switch Character": "F7 / View / Touchpad",
                     "Assist Puzzle": "LS + View / L3 + Touchpad", "Close Menu": "F10 / Esc / B / Circle"}
        panel = const["PanelBaseWidth"]
        column = lambda text: len(text) * const["ShortcutPoints"] * 0.55
        start = panel - const["ValueColumn"] - const["ShortcutGap"] - column(shortcuts["Close Menu"])
        for label in labels:
            label_end = 40.0 + len(label) * 17 * 0.55
            self.assertLess(label_end, panel - const["ValueColumn"], label)
            if label in shortcuts:
                self.assertLess(label_end + 8.0, start, label)
                self.assertLess(start + column(shortcuts[label]), panel - const["ValueColumn"], label)
        self.assertIn("Infinite Spinner Flight (Hopscotch)", labels)

    def test_the_x_button_closes_through_the_close_menu_flow_and_takes_no_focus(self):
        up = body(MENU, "FEventReply OnMouseButtonUp(")
        self.assertIn('CloseMenu("X button");', up)
        activate = body(MENU, "void Activate(")
        self.assertIn("CloseMenu(Row.Text);", activate)
        self.assertIn("EItoMenuAction::Close", activate)
        self.assertIn("bCloseHover = IsOnClose(Position);", body(MENU, "FEventReply OnMouseMove("))
        self.assertIn("bCloseDown = bLeft && IsOnClose(Position);", body(MENU, "FEventReply OnMouseButtonDown("))
        self.assertNotIn("Close", body(MENU, "void Move("))
        self.assertNotIn("IsOnClose", body(MENU, "FEventReply OnKeyDown("))
        for close in ("EKeys::Escape", '"F10"', "EKeys::Gamepad_FaceButton_Right"):
            self.assertIn(close, body(MENU, "bool IsBack("))

    def test_the_x_button_sits_inside_the_panel_clear_of_the_title_at_every_scale(self):
        const = {name: float(value) for name, value in re.findall(r"const float (\w+) = ([\d.]+)f;", MENU)}
        left = 780.0 - const["CloseInset"] - const["CloseSize"]
        title_end = 28.0 + len("IT TAKES ONE") * 34 * 0.55
        subtitle_end = 30.0 + len("CHEATS & GAMEPLAY ASSIST") * 15 * 0.55
        self.assertGreater(left, max(title_end, subtitle_end) + 16.0)
        self.assertLess(const["CloseInset"] + const["CloseSize"], const["HeaderTop"], "above the first row")
        for dpi in (1.0, 1.5, 2.25):
            unit = min(1080 / dpi / 1080.0, 1920 / dpi / 1280.0)
            self.assertGreaterEqual(const["CloseSize"] * unit, 16.0, f"a clickable target at {dpi}x")


# ---------------------------------------------------------------- naming and documentation

class NamingTests(unittest.TestCase):
    def test_only_the_spinner_label_is_renamed(self):
        self.assertIn('Toggle("MOVEMENT", InfiniteSpinnerFlight, "Infinite Spinner Flight (Hopscotch)", 0)', CONFIG)
        self.assertIn('const FString InfiniteSpinnerFlight = "InfiniteSpinnerFlight";', CONFIG)
        self.assertIn('Toggle("MOVEMENT", Noclip, "Walk Through Walls (No Clip)", 0)', CONFIG)


if __name__ == "__main__":
    unittest.main()
