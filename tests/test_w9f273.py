"""W9F273: Walk Through Walls (No Clip), the fixed umbrella beam, the pinball's success and failure, and room-aware regroup.

Mirrors follow the patched rules and are pinned to their source lines; level pins read the cooked Space Station levels and log
pins read it_takes_one_039.log when present. Runtime is tested manually.
"""
import math
import re
import unittest

from helpers import LOGS, ROOT
from test_campaign_simplification import blueprint
from test_spaced_out_sidescroller import PAKS, body, diff_of, patched, placed, source

import ue_assets

LOG_039 = LOGS / "it_takes_one_039.log"
STATION = "Nuts/Content/Maps/PlayRoom/Spacestation/"
BOWL = STATION + "SpaceStation_Bowl_BP.umap"
BOWL_GEO = STATION + "SpaceStation_Bowl_Geo.umap"
BOWL_OFFSET = -50000.0
SPACE = "Cake/LevelSpecific/PlayRoom/SpaceStation/"
TERMINAL = SPACE + "TractorBeamTerminal.as"
BEAM_MOVE = SPACE + "TractorBeamMovementCapability.as"
LASER = SPACE + "LaserWall.as"
PINBALL = SPACE + "SpacePinball/SpacePinball.as"
PINBALL_CONTROL = SPACE + "SpacePinball/SpacePinballControlCapability.as"
PLAYER = "Vino/Characters/PlayerCharacter.as"
NOCLIP = source("ItoNoclip.as")
COMPANION = source("ItoCompanionCapability.as")
RECALL = source("ItoRecall.as")


def constant(text, name):
    return float(re.search(r"const (?:float|int) " + name + r" = (-?[\d.]+)f?;", text).group(1))


def log_lines():
    if not LOG_039.is_file():
        raise unittest.SkipTest("log 039 not present")
    return LOG_039.read_text(encoding="utf-8", errors="replace").splitlines()


def logged(line, label):
    match = re.search(label + r" \((-?\d+), (-?\d+), (-?\d+)\)", line)
    return tuple(float(v) for v in match.groups()) if match else None


def in_log_space(location):
    return (location[0], location[1], location[2] + BOWL_OFFSET)


# ---------------------------------------------------------------- vectors

def add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def mul(a, k):
    return tuple(x * k for x in a)


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def size(a):
    return math.sqrt(dot(a, a))


def plane(a, up):
    return sub(a, mul(up, dot(a, up)))


# ---------------------------------------------------------------- Walk Through Walls solver mirror

SOLVER = body(NOCLIP, "class UItoWalkThroughWallsSolver")
MIN_STEP = constant(SOLVER, "MinStep")
VOID_DEPTH = constant(SOLVER, "VoidDepth")
GROUND_SLACK = constant(SOLVER, "GroundSlack")
KEPT_SHARE = constant(SOLVER, "KeptShare")
MIN_LATERAL = constant(SOLVER, "MinLateral")
DRIFT_SLACK = constant(SOLVER, "DriftSlack")
STEP_UP = 40.0


class World:
    """Floors and walls in a frame where `up` is the character's gravity up. Each wall is a solid block whose top is walkable;
    a ray that starts inside a wall reports start-penetration, as the engine does for simple collision."""

    def __init__(self, up, floors=(), walls=(), ceilings=()):
        self.up = up
        side = (1.0, 0.0, 0.0) if abs(up[0]) < 0.9 else (0.0, 1.0, 0.0)
        self.forward = plane(side, up)
        self.forward = mul(self.forward, 1.0 / size(self.forward))
        self.floors, self.walls, self.ceilings = floors, walls, ceilings

    def point(self, along, height):
        return add(mul(self.forward, along), mul(self.up, height))

    def coords(self, location):
        return dot(location, self.forward), dot(location, self.up)

    def probe(self, feet):
        along, height = self.coords(feet)
        start = height + max(STEP_UP, MIN_STEP)
        for low, high, bottom, top in self.walls:
            if low <= along <= high and bottom < start < top:
                return "Solid", None
        surfaces = [h for low, high, h in self.floors if low <= along <= high]
        surfaces += [top for low, high, bottom, top in self.walls if low <= along <= high]
        below = [h for h in surfaces if start - max(STEP_UP, MIN_STEP) - VOID_DEPTH <= h <= start]
        if not below:
            return "Nothing", None
        return "Floor", self.point(along, max(below))

    def ceiling_fraction(self, head, rise):
        along, height = self.coords(head)
        hits = [(h - height) / rise for low, high, h in self.ceilings if low <= along <= high and height <= h <= height + rise]
        return min(hits) if hits else None

    def original(self, location, delta):
        """What the default resolver gives for a lateral move: stopped at the first wall face, the floor followed."""
        along, height = self.coords(location)
        step = plane(delta, self.up)
        forward = dot(step, self.forward)
        target = along + forward
        for low, high, bottom, top in self.walls:
            if bottom < height + max(STEP_UP, MIN_STEP) < top and forward > 0 and along < low <= target:
                target = low - 1.0
        return sub(self.point(target, height), self.point(along, height))


def decide(delta, moved, up):
    """UItoWalkThroughWallsSolver::CollisionCheckDelta: 'original', 'walk' or 'hold'."""
    wanted, got = plane(delta, up), plane(moved, up)
    rise = dot(moved, up)
    if size(wanted) >= MIN_LATERAL:
        direction = mul(wanted, 1.0 / size(wanted))
        progress = dot(got, direction)
        drift = size(sub(got, mul(direction, progress)))
        if progress < KEPT_SHARE * size(wanted) - max(0.0, rise):
            return "walk"
        if drift > DRIFT_SLACK + 0.1 * size(wanted):
            return "walk"
        return "original"
    if size(got) > DRIFT_SLACK + max(0.0, -dot(delta, up)):
        return "hold"
    return "original"


def walk_through(world, location, delta, was_grounded, leaving_ground=False, last_floor=None, height=176.0, along=None):
    """UItoWalkThroughWallsSolver::WalkThrough: (new location, grounded), or None when it refuses (nothing below)."""
    up, step = world.up, max(STEP_UP, MIN_STEP)
    rise = dot(delta, up)
    along = plane(delta, up) if along is None else along
    base = add(location, along)
    probe, floor = world.probe(base)
    if probe == "Nothing":
        return None
    grounded = False
    if rise > 0 and (leaving_ground or not was_grounded):
        head = add(base, mul(up, height))
        fraction = world.ceiling_fraction(head, rise)
        lift = rise if fraction is None else max(0.0, rise * fraction - 1.0)
    elif probe == "Floor":
        floor_offset = dot(sub(floor, base), up)
        lift = floor_offset if was_grounded and floor_offset >= -step else max(rise, floor_offset)
        grounded = lift <= floor_offset + GROUND_SLACK
    else:
        held = min(0.0, dot(sub(last_floor, base), up)) if last_floor is not None else 0.0
        lift = held if was_grounded else max(rise, held)
        grounded = last_floor is not None and lift <= held + GROUND_SLACK
    return add(base, mul(up, lift)), grounded


def solve(world, location, delta, was_grounded=True, leaving_ground=False, last_floor=None):
    """One query: the original result first, the walk-through only when the original blocked or pushed the move."""
    moved = world.original(location, delta)
    mode = decide(delta, moved, world.up)
    if mode == "original":
        return add(location, moved), mode
    result = walk_through(world, location, delta, was_grounded, leaving_ground, last_floor,
                          along=(0.0, 0.0, 0.0) if mode == "hold" else None)
    if result is None:
        return add(location, moved), "rejected"
    return result[0], mode


GRAVITIES = {"normal": (0.0, 0.0, 1.0), "lateral": (0.0, -1.0, 0.0), "inverted": (0.0, 0.0, -1.0)}


class WalkThroughWallsSolverTests(unittest.TestCase):
    def test_mirror_follows_the_solver(self):
        check = body(SOLVER, "FCollisionSolverOutput CollisionCheckDelta(")
        for line in ("FCollisionSolverOutput Original = Super::CollisionCheckDelta(MoveQuery);",
                     "const FVector Wanted = MoveQuery.Delta.ConstrainToPlane(Up);",
                     "const FVector Got = Original.PhysicalMove.MovedDelta.ConstrainToPlane(Up);",
                     "if (Wanted.Size() >= MinLateral)",
                     "if (Progress < KeptShare * Wanted.Size() - FMath::Max(0.f, Rise))",
                     "else if (Drift > DriftSlack + 0.1f * Wanted.Size())",
                     "else if (Got.Size() > DriftSlack + FMath::Max(0.f, -MoveQuery.Delta.DotProduct(Up)))",
                     "Along = FVector::ZeroVector;", "return Original;"):
            self.assertIn(line, check)
        self.assertLess(check.index("if (Why.IsEmpty())"), check.index("WalkThrough(MoveQuery, Along, Output, Support)"))
        walk = body(SOLVER, "bool WalkThrough(")
        for line in ("if (Probe == EItoFloorProbe::NothingBelow)", "return false;",
                     "if (Rise > 0.f && (bLeaving || !bWasGrounded))", "Lift = ClampToCeiling(Base, Rise);",
                     "else if (Probe == EItoFloorProbe::FloorBelow)",
                     "Lift = bWasGrounded && FloorOffset >= -StepHeight() ? FloorOffset : FMath::Max(Rise, FloorOffset);",
                     "bGrounded = Lift <= FloorOffset + GroundSlack;", "Lift = bWasGrounded ? Held : FMath::Max(Rise, Held);",
                     "Output.PhysicalMove.MovedDelta = Along + Up * Lift;", "Output.PhysicsState.PushData = FPlatformPushData();"):
            self.assertIn(line, walk)
        self.assertIn("class UItoWalkThroughWallsSolver : UDefaultCharacterCollisionSolver", NOCLIP)
        for override in ("void ProcessImpact(", "void HandleSweepWasStartPenetrating(", "PreProcessImpact("):
            self.assertNotIn(override, SOLVER, "the original resolver runs untouched first")

    def test_the_original_result_is_kept_whenever_it_moved_as_asked(self):
        for name, up in GRAVITIES.items():
            with self.subTest(gravity=name):
                side = plane((1.0, 1.0, 1.0), up)
                side = mul(side, 1.0 / size(side))
                self.assertEqual(decide(mul(side, 10.0), mul(side, 10.0), up), "original", "free floor")
                ramp = add(mul(side, 7.1), mul(up, 7.1))
                self.assertEqual(decide(mul(side, 10.0), ramp, up), "original", "a 45 degree ramp keeps its length")
                self.assertEqual(decide(mul(side, 10.0), add(mul(side, 10.0), mul(up, 30.0)), up), "original", "a step-up")
                self.assertEqual(decide(add(mul(side, 10.0), mul(up, 25.0)), add(mul(side, 10.0), mul(up, 25.0)), up), "original", "a jump")
                self.assertEqual(decide(mul(up, -20.0), add(mul(side, 12.0), mul(up, -15.0)), up), "original", "sliding down a steep slope")
                self.assertEqual(decide(mul(side, 10.0), mul(side, 0.5), up), "walk", "blocked by a wall")
                other = (up[1] * side[2] - up[2] * side[1], up[2] * side[0] - up[0] * side[2], up[0] * side[1] - up[1] * side[0])
                self.assertEqual(decide(mul(side, 10.0), add(mul(side, 9.5), mul(other, 4.0)), up), "walk", "redirected along a round pillow")
                self.assertEqual(decide(mul(side, 10.0), mul(side, -6.0), up), "walk", "pushed back by depenetration")
                self.assertEqual(decide(mul(up, -1.0), mul(side, 30.0), up), "hold", "standing inside: the push out is refused")
                self.assertEqual(decide((0.0, 0.0, 0.0), (0.0, 0.0, 0.0), up), "original")

    def test_walking_through_a_wall_keeps_the_floor_height_in_every_gravity(self):
        for name, up in GRAVITIES.items():
            with self.subTest(gravity=name):
                world = World(up, floors=[(-1000, 1000, 0.0)], walls=[(100, 300, -50, 400)])
                here, floor = world.point(90, 0.0), world.point(0, 0.0)
                modes = set()
                for _ in range(40):
                    delta = mul(world.forward, 10.0)
                    here, mode = solve(world, here, delta, last_floor=floor)
                    modes.add(mode)
                    self.assertAlmostEqual(world.coords(here)[1], 0.0, places=3, msg="no rise, no sink")
                self.assertGreater(world.coords(here)[0], 300, "out on the far side")
                self.assertEqual(modes, {"original", "walk"})

    def test_no_flight_holding_inside_a_wall_never_floats_or_sinks(self):
        world = World(GRAVITIES["normal"], floors=[(-1000, 1000, 0.0)], walls=[(-500, 500, -50, 1000)])
        here = world.point(0, 0.0)
        for frame in range(120):
            delta = add(mul(world.forward, 6.0 if frame % 2 else -6.0), (0.0, 0.0, -3.0))
            here, grounded = walk_through(world, here, delta, True, last_floor=world.point(0, 0.0))
            self.assertTrue(grounded)
            self.assertEqual(world.coords(here)[1], 0.0)
        for token in ("SetActorEnableCollision", "BlockCapabilities", "MovementJump", "MovementCrouch", "MovementSprint",
                      "GetPlayerViewRotation", "Flying", "IsFlying", "SetVelocity(FVector::UpVector", "SetCollisionEnabled",
                      "SetCollisionResponseToChannel", "IgnoreActorWhenMoving"):
            self.assertNotIn(token, NOCLIP)

    def test_ramps_and_stairs_follow_the_floor_within_one_step(self):
        step = max(STEP_UP, MIN_STEP)
        up = GRAVITIES["normal"]
        for name, far_height, expected in (("ramp up", 15.0, 15.0), ("stair down", -18.0, -18.0), ("stair up", step - 1, step - 1)):
            with self.subTest(name):
                world = World(up, floors=[(-1000, 205, 0.0), (205, 1000, far_height)], walls=[(100, 200, -50, 400)])
                here, grounded = walk_through(world, world.point(199, 0.0), mul(world.forward, 10.0), True, last_floor=world.point(0, 0.0))
                self.assertTrue(grounded)
                self.assertAlmostEqual(world.coords(here)[1], expected, places=3)

    def test_a_higher_wall_top_or_a_deep_drop_holds_the_height(self):
        up = GRAVITIES["normal"]
        tall = World(up, floors=[(-1000, 1000, 0.0)], walls=[(100, 400, -50, 120)])
        here, grounded = walk_through(tall, tall.point(150, 0.0), mul(tall.forward, 10.0), True, last_floor=tall.point(0, 0.0))
        self.assertEqual((round(tall.coords(here)[1], 3), grounded), (0.0, True), "the wall's top is not ground to climb")
        pit = World(up, floors=[(-1000, 200, 0.0), (200, 1000, -900.0)], walls=[(100, 400, -1000, 400)])
        here, grounded = walk_through(pit, pit.point(199, 0.0), mul(pit.forward, 10.0), True, last_floor=pit.point(0, 0.0))
        self.assertEqual((round(pit.coords(here)[1], 3), grounded), (0.0, True), "inside the wall the floor height holds")

    def test_the_void_is_never_entered(self):
        world = World(GRAVITIES["normal"], floors=[(-1000, 200, 0.0)], walls=[(150, 205, -50, 400)])
        self.assertIsNone(walk_through(world, world.point(199, 0.0), mul(world.forward, 10.0), True, last_floor=world.point(0, 0.0)))
        here, mode = solve(world, world.point(140, 0.0), mul(world.forward, 70.0), last_floor=world.point(0, 0.0))
        self.assertEqual(mode, "rejected")
        self.assertLess(world.coords(here)[0], 150, "the original stop is kept at the world's edge")

    def test_jumping_inside_a_wall_rises_stops_at_a_ceiling_and_falls_back_to_the_floor(self):
        up = GRAVITIES["normal"]
        world = World(up, floors=[(-1000, 1000, 0.0)], walls=[(-500, 500, -50, 2000)], ceilings=[(-1000, 1000, 400.0)])
        here = world.point(0, 0.0)
        floor = world.point(0, 0.0)
        here, grounded = walk_through(world, here, mul(up, 30.0), was_grounded=True, leaving_ground=True, last_floor=floor)
        self.assertEqual((world.coords(here)[1], grounded), (30.0, False))
        here, _ = walk_through(world, world.point(0, 200.0), mul(up, 100.0), False, last_floor=floor, height=176.0)
        self.assertLessEqual(world.coords(here)[1] + 176.0, 400.0, "the head stops under the ceiling")
        here = world.point(0, 60.0)
        for _ in range(10):
            here, grounded = walk_through(world, here, mul(up, -20.0), False, last_floor=floor)
        self.assertEqual((round(world.coords(here)[1], 3), grounded), (0.0, True), "lands at the last floor, never below")

    def test_movement_speed_scales_only_the_walk(self):
        up = GRAVITIES["lateral"]
        world = World(up, floors=[(-5000, 5000, 0.0)], walls=[(-5000, 5000, -50, 400)])
        for factor in (1.0, 1.5, 2.0, 3.0):
            here, _ = walk_through(world, world.point(0, 0.0), add(mul(world.forward, 10.0 * factor), mul(up, -2.0)), True, last_floor=world.point(0, 0.0))
            self.assertAlmostEqual(world.coords(here)[0], 10.0 * factor)
            self.assertAlmostEqual(world.coords(here)[1], 0.0)

    def test_infinite_jump_and_the_original_buttons_stay_independent(self):
        self.assertNotIn("Noclip", source("ItoCheatsCapability.as"))
        for token in ("InfiniteJump", "ActionNames::", "IsActioning("):
            self.assertNotIn(token, NOCLIP)


# ---------------------------------------------------------------- Walk Through Walls capability

CAPABILITY = body(NOCLIP, "class UItoNoclipCapability")


def settle(free, nearby, safe, enable, up):
    """UItoNoclipCapability::Settle: (spot, source)."""
    if free("here"):
        return "here", "where it stands"
    if nearby is not None:
        return nearby, "the nearest free floor"
    if safe is not None and dot(up, safe[1]) > 0.9 and free(safe[0]):
        return safe[0], "the last proven safe position"
    if dot(up, enable[1]) > 0.9 and free(enable[0]):
        return enable[0], "where walking through walls began"
    return None, "stays where it is"


def watch(events, fall_drop, stuck_limit, max_recoveries):
    """UItoNoclipCapability::Watch over (dt, drop, grounded, blocked) samples: the recoveries made and whether it gave up."""
    stuck, recoveries = 0.0, 0
    for dt, drop, grounded, blocked in events:
        stuck = stuck + dt if blocked else 0.0
        problem = (not grounded and drop > fall_drop) or stuck > stuck_limit
        if not problem:
            continue
        recoveries += 1
        if recoveries > max_recoveries:
            return recoveries - 1, True
        stuck = 0.0
    return recoveries, False


class WalkThroughWallsCapabilityTests(unittest.TestCase):
    def test_menu_label_default_off_and_reset(self):
        config = source("ItoConfig.as")
        self.assertIn('Config.Options.Add(Toggle("MOVEMENT", Noclip, "Walk Through Walls (No Clip)", 0));', config)
        self.assertNotIn('"Noclip", 0)', config)
        self.assertIn("SetValue(Option.Key, Option.Default, Source);", body(config, "void ResetToDefaults("))
        template = (ROOT / "mod" / "templates" / "ItoBuildConfig.as.in").read_text(encoding="utf-8")
        line = next(l for l in template.splitlines() if "CVar_ItoNoclip" in l)
        self.assertIn('("ItTakesOne.Noclip", 0,', line)
        self.assertNotIn("flies", line)

    def test_only_the_solver_changes_and_only_over_the_default_one(self):
        use = body(CAPABILITY, "void UseWallSolver(")
        self.assertIn("MoveComp.GetCurrentCollisionSolverType(Control, Remote);", use)
        self.assertIn("if (Control != UDefaultCharacterCollisionSolver::StaticClass())", use)
        self.assertIn("MoveComp.UseCollisionSolver(UItoWalkThroughWallsSolver::StaticClass(), Remote);", use)
        restore = body(CAPABILITY, "void RestoreSolver(")
        self.assertIn("if (Control != UItoWalkThroughWallsSolver::StaticClass())", restore)
        self.assertIn("UseCollisionSolver(SavedControl != nullptr ? SavedControl : UDefaultCharacterCollisionSolver::StaticClass(), Remote)", restore)
        self.assertIn("RestoreSolver();", body(CAPABILITY, "void PreTick("), "put back also when another capability restored it later")
        self.assertIn("RestoreSolver();", body(CAPABILITY, "void OnDeactivated("))

    def test_human_only_suspended_while_the_game_owns_the_character(self):
        for signature in ("EHazeNetworkActivation ShouldActivate(", "EHazeNetworkDeactivation ShouldDeactivate("):
            gate = body(CAPABILITY, signature)
            for token in ("ItoSolo::IsHuman(Player)", "ItoConfig::IsOn(ItoConfig::Noclip)", "ItoNoclip::Suspension(Player)"):
                self.assertIn(token, gate)
        suspension = body(NOCLIP, "FString Suspension(")
        for token in ("Game::IsInLoadingScreen()", "bIsControlledByCutscene", "IsPlayerDead(Player)", "GetAttachParentActor()"):
            self.assertIn(token, suspension)
        self.assertIn("AddCapability(UItoNoclipCapability::StaticClass());", patched(PLAYER))

    def test_switch_settles_the_old_human_and_suspension_does_not(self):
        off = body(CAPABILITY, "void OnDeactivated(")
        self.assertIn('"control switched to the other character"', off)
        self.assertLess(off.index("if (!Suspended.IsEmpty())"), off.index("Settle(Why);"))

    def test_turning_it_off_inside_a_wall(self):
        order = body(CAPABILITY, "void Settle(")
        self.assertLess(order.index("IsFreeSpot(From, Up)"), order.index("FindNearby(From, Up, Spot)"))
        self.assertLess(order.index("FindNearby(From, Up, Spot)"), order.index("TakeFallback(Spot, Source)"))
        self.assertIn("MoveComp.SetVelocity(FVector::ZeroVector);", body(CAPABILITY, "void Place("))
        up = (0.0, 0.0, 1.0)
        inside = lambda spot: spot != "here"
        self.assertEqual(settle(lambda s: True, None, None, ("enable", up), up), ("here", "where it stands"))
        self.assertEqual(settle(inside, "beside", ("safe", up), ("enable", up), up)[1], "the nearest free floor")
        self.assertEqual(settle(inside, None, ("safe", up), ("enable", up), up)[1], "the last proven safe position")
        self.assertEqual(settle(inside, None, ("safe", (0.0, -1.0, 0.0)), ("enable", up), up)[1], "where walking through walls began",
                         "a safe position of another gravity is not used")
        self.assertEqual(settle(lambda s: False, None, ("safe", up), ("enable", up), up), (None, "stays where it is"))
        fallback = body(CAPABILITY, "bool TakeFallback(")
        self.assertLess(fallback.index("SafeSpot"), fallback.index("EnableSpot"))

    def test_recovery_after_turning_it_off(self):
        fall, stuck, tries = constant(CAPABILITY, "FallDrop"), constant(CAPABILITY, "StuckLimit"), int(constant(CAPABILITY, "MaxRecoveries"))
        self.assertEqual((fall, stuck, tries), (300.0, 0.75, 2))
        self.assertEqual(watch([(0.1, 50.0, False, False)] * 5, fall, stuck, tries), (0, False), "a short drop is a normal step")
        self.assertEqual(watch([(0.1, 400.0, False, False)], fall, stuck, tries), (1, False))
        self.assertEqual(watch([(0.1, 0.0, True, True)] * 9, fall, stuck, tries), (1, False), "stuck for 0.8 s")
        self.assertEqual(watch([(0.1, 400.0, False, False)] * 4, fall, stuck, tries), (2, True), "gives up after two")
        source_watch = body(CAPABILITY, "void Watch(")
        self.assertIn("if (!MoveComp.IsGrounded() && Drop > FallDrop)", source_watch)
        self.assertIn("else if (StuckTime > StuckLimit)", source_watch)
        self.assertIn("if (++Recoveries > MaxRecoveries || !TakeFallback(Spot, Source))", source_watch)

    def test_nearby_search_uses_the_current_gravity_plane(self):
        nearby = body(CAPABILITY, "bool FindNearby(")
        self.assertIn("Side.RotateAngleAxis(Step * 45.f, Up)", nearby)
        free = body(CAPABILITY, "bool IsFreeSpot(")
        self.assertIn("Floor.ImpactNormal.DotProduct(Up) > 0.7f", free)
        self.assertNotIn("FVector(0.f, 0.f,", CAPABILITY)

    def test_no_flight_residue_anywhere(self):
        scripts = ROOT / "mod" / "Script" / "ItTakesOne"
        for path in scripts.glob("*.as"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("ItoNoclip::IsFlying", text, path.name)
            self.assertNotIn("flies with noclip", text, path.name)
        self.assertNotIn("ItoNoclip", source("ItoGravity.as"))
        self.assertIn("Time = IsInVoid(Player) ? Time + DeltaTime : 0.f;", body(source("ItoGravity.as"), "void WatchVoid("))
        self.assertNotIn("ItoNoclip", COMPANION)


# ---------------------------------------------------------------- umbrella beam

def umbrella_markers():
    if not PAKS.is_dir():
        raise unittest.SkipTest("game paks not installed")
    found = {}
    for level in (BOWL, BOWL_GEO):
        package = ue_assets.Package(*ue_assets.read_asset(sorted(PAKS.glob("*.pak")), level))
        actors = placed(level)
        for index, export in enumerate(package.exports, 1):
            try:
                values = package.values(index)
            except Exception:
                continue
            mesh = values.get("StaticMesh")
            if isinstance(mesh, str) and mesh.endswith("UmbrellaBeam_Marker_01.UmbrellaBeam_Marker_01"):
                owner = package.path(export["outer"]).split(".")[-1]
                axes, _, location = actors[owner][2]
                found[owner] = (tuple(location), tuple(axes[2]))
    return found


TERMINAL_SOURCE = None


def terminal():
    global TERMINAL_SOURCE
    if TERMINAL_SOURCE is None:
        TERMINAL_SOURCE = patched(TERMINAL)
    return TERMINAL_SOURCE


def stands_on(markers, location, gravity, grounded, speed, radius, height, still):
    if not grounded or speed > still:
        return None
    for name, (spot, up) in markers.items():
        offset = sub(location, spot)
        if dot(gravity, up) > 0.9 and abs(dot(offset, up)) < height and size(plane(offset, up)) < radius:
            return name
    return None


def goal_for(markers, origin):
    others = [(math.dist(spot, markers[origin][0]), name) for name, (spot, _) in markers.items() if name != origin]
    return min(others)[1] if others else None


def bezier(p0, p1, p2, p3, alpha):
    rest = 1 - alpha
    return tuple(a * rest ** 3 + b * 3 * rest * rest * alpha + c * 3 * rest * alpha * alpha + d * alpha ** 3 for a, b, c, d in zip(p0, p1, p2, p3))


class UmbrellaBeamTests(unittest.TestCase):
    def test_the_two_real_platforms(self):
        markers = umbrella_markers()
        self.assertEqual(set(markers), {"Crosshair_Pirateship_01_45", "Crosshair_Pirateship_3"})
        origin, goal = markers["Crosshair_Pirateship_01_45"], markers["Crosshair_Pirateship_3"]
        self.assertLess(math.dist(origin[0], (-34230, 40250, 25451)), 2)
        self.assertLess(math.dist(goal[0], (-35434, 40597, 28268)), 2)
        for spot, up in markers.values():
            self.assertGreater(dot(up, (0.0, -1.0, 0.0)), 0.99, "both lie on May's gravity-path walls")
        beam = placed(BOWL)["BP_TractorBeamTerminal_2"][2][2]
        self.assertLess(math.dist(beam, (-38200, 39850, 25055)), 2)
        for spot, _ in markers.values():
            self.assertLess(math.dist(spot, beam), 4120 + 3750, "inside the beam's reach")
        checkpoint = placed(BOWL)["Checkpoint_9"][2][2]
        self.assertLess(math.dist(checkpoint, goal[0]), 500, "the destination is the route's next checkpoint")

    def test_automatic_capture_on_the_origin_for_whoever_stands_there(self):
        markers = umbrella_markers()
        src = terminal()
        radius, height, still = constant(src, "ItoMarkerRadius"), constant(src, "ItoMarkerHeight"), constant(src, "ItoStillSpeed")
        origin = markers["Crosshair_Pirateship_01_45"]
        on_it = add(origin[0], mul(origin[1], 2.0))
        wall_gravity = origin[1]
        self.assertEqual(stands_on(markers, on_it, wall_gravity, True, 0.0, radius, height, still), "Crosshair_Pirateship_01_45")
        self.assertIsNone(stands_on(markers, on_it, wall_gravity, True, 600.0, radius, height, still), "still running")
        self.assertIsNone(stands_on(markers, on_it, wall_gravity, False, 0.0, radius, height, still), "airborne")
        self.assertIsNone(stands_on(markers, add(on_it, (0, 0, 600)), wall_gravity, True, 0.0, radius, height, still))
        self.assertIsNone(stands_on(markers, on_it, (0.0, 0.0, 1.0), True, 0.0, radius, height, still), "another gravity is not on it")
        self.assertEqual(goal_for(markers, "Crosshair_Pirateship_01_45"), "Crosshair_Pirateship_3")
        self.assertEqual(goal_for(markers, "Crosshair_Pirateship_3"), "Crosshair_Pirateship_01_45")
        stands = body(src, "AActor ItoStandsOn(")
        for token in ("Player.MovementWorldUp.DotProduct(Up) > 0.9f", "FMath::Abs(Offset.DotProduct(Up)) < ItoMarkerHeight",
                      "Math::ConstrainVectorToPlane(Offset, Up).Size() < ItoMarkerRadius", "Move.Velocity.Size() > ItoStillSpeed"):
            self.assertIn(token, stands)
        self.assertNotIn("IsMay()", body(src, "void ItoTickAuto("))
        self.assertNotIn("IsCody()", body(src, "void ItoTickAuto("))

    def test_full_transport_and_automatic_release_on_the_destination(self):
        markers = umbrella_markers()
        src = terminal()
        lift, drop, speed, reach = (constant(src, n) for n in ("ItoLift", "ItoDrop", "ItoSpeed", "ItoLandReach"))
        (a, a_up), (b, b_up) = markers["Crosshair_Pirateship_01_45"], markers["Crosshair_Pirateship_3"]
        p0 = add(a, mul(a_up, 2.0))
        p1, p3 = add(p0, mul(a_up, lift)), add(b, mul(b_up, drop))
        p2 = add(p3, mul(b_up, lift))
        travel = min(max(math.dist(p0, p3) / speed, 2.5), 8.0)
        self.assertTrue(2.5 <= travel <= 8.0)
        self.assertEqual(bezier(p0, p1, p2, p3, 0.0), p0)
        self.assertLess(math.dist(bezier(p0, p1, p2, p3, 1.0), p3), 1e-6)
        start = sub(bezier(p0, p1, p2, p3, 0.02), p0)
        self.assertGreater(dot(start, a_up) / size(start), 0.9, "leaves its platform along the platform's up")
        end = sub(p3, bezier(p0, p1, p2, p3, 0.98))
        self.assertLess(dot(end, b_up) / size(end), -0.9, "comes down onto the destination along its up")
        self.assertLess(math.dist(p3, b), reach, "the release spot counts as landed")
        eased = [a * a * (3 - 2 * a) for a in (i / 20 for i in range(21))]
        self.assertEqual(eased, sorted(eased))
        catch = body(src, "void ItoCatch(")
        for token in ("ItoPath1 = ItoPath0 + FromUp * ItoLift;", "ItoPath3 = ItoGoal.ActorLocation + ToUp * ItoDrop;", "ItoPath2 = ItoPath3 + ToUp * ItoLift;",
                      "FMath::Clamp(ItoPath0.Distance(ItoPath3) / ItoSpeed, 2.5f, 8.f)"):
            self.assertIn(token, catch)
        stop = body(src, "void ItoStopAuto(")
        self.assertIn("Rider.SetActorLocation(bArrived ? ItoPath3 : ItoPath0);", stop, "never left in the air")
        self.assertIn('Rider.SetCapabilityActionState(n"TractorBeam", EHazeActionState::Inactive);', stop)
        self.assertIn("Move.StopMovement();", stop)

    def test_no_terminal_operator_no_aiming_and_no_companion(self):
        src = terminal()
        start = body(src, "void ItoStartAuto(")
        for token in ("ControllingTractorBeam", "ActivateCamera", "ControllingPlayer", "SetCollisionEnabled(ECollisionEnabled::QueryOnly)"):
            self.assertNotIn(token, start)
        self.assertIn('Human.SetCapabilityActionState(n"TractorBeam", EHazeActionState::Active);', start)
        self.assertIn("ItoAim(Human.ActorCenterLocation);", start)
        tick = body(src, "void ItoTickAuto(")
        self.assertIn('ItoCoop::Simplifies(this, "TractorBeam")', tick)
        self.assertNotIn("OtherPlayer", tick)
        self.assertNotIn("Vino.Checkpoints.Checkpoint", src, "no checkpoint-proximity targeting")
        self.assertIn("TractorBeam.ItoCatch(Player);", patched(BEAM_MOVE))

    def test_the_companion_regroups_at_the_destination_and_the_route_continues(self):
        src = terminal()
        landing = body(src, "void ItoWatchLanding(")
        self.assertIn('ItoRecall::Request("the umbrella beam crossing to " + ItoGoal.Name.ToString(), true);', landing)
        self.assertIn("Rider.MovementWorldUp.DotProduct(ItoGoal.ActorUpVector) > 0.9f", landing)
        self.assertIn("InteractionPoint.EnableAfterFullSyncPoint(n\"Used\");", body(src, "void ItoStopAuto("))
        walls = placed(BOWL)
        for name, where in (("BP_LaserWall4", (-39790, 39693, 26500)), ("BP_LaserWall5", (-39790, 39248, 26500))):
            self.assertLess(math.dist(walls[name][2][2], where), 2)
        laser = patched(LASER)
        self.assertIn("ItoStepAside();", laser, "Cody's laser-wall route keeps its existing adaptation")


# ---------------------------------------------------------------- pinball

class PinballTests(unittest.TestCase):
    def test_the_level_success_sequence_ends_with_the_designed_death(self):
        finished = blueprint(BOWL, "Timeline_2__FinishedFunc")
        order = [next(i for i, line in enumerate(finished) if token in line)
                 for token in ("OpenDoors()", "DestroyBall()", "BindOnPlayerRespawnedEvent", "DisableForPlayer", "SetPinballCompleted()")]
        self.assertEqual(order, sorted(order))
        self.assertTrue(any("VLerp(PinballSuccessStartLoc()" in line for line in blueprint(BOWL, "Timeline_2__UpdateFunc")))

    def test_log_039_runs_both_succeeded(self):
        actors = placed(BOWL)
        target = in_log_space(actors["Actor_PinballSuccessTarget"][2][2])
        after, start = in_log_space(actors["Checkpoint17_0"][2][2]), in_log_space(actors["Checkpoint_2"][2][2])
        lines = log_lines()
        deaths = [logged(l, "Cody died at") for l in lines if "[Health]" in l and "Cody died at" in l]
        respawns = [logged(l, "Cody respawned at") for l in lines if "[Health]" in l and "Cody respawned at" in l]
        at_receiver = [d for d in deaths if math.dist(d, target) < 5]
        self.assertEqual(len(at_receiver), 2, "both deaths are the ball destroyed in the receiver")
        post = [r for r in respawns if math.dist(r, after) < 200]
        self.assertEqual(len(post), 2)
        for r in post:
            self.assertLess(math.dist(r, after), math.dist(r, start), "respawned past the pinball, not at its start")

    def test_distinct_events(self):
        ball = patched(PINBALL)
        for function, event in (("void StartMoving(", "LAUNCHED"), ("void ResetBall(", "RESET"), ("void Crumb_TriggerSuccess(", "RECEIVER REACHED"),
                                ("void Crumb_CrashBall(", "FAILED"), ("void SetPinballCompleted(", "SUCCESS CONFIRMED")):
            self.assertIn('ItoNote("' + event + '"', body(ball, function))
        self.assertIn('"PINBALL " + Event + ": " + Detail', body(ball, "void ItoNote("))
        crash = body(patched(PINBALL_CONTROL), "void PinballCrashed(")
        self.assertIn("TargetPinball.bCompleted ?", crash)
        self.assertLess(crash.index('ItoNote("RIDER RELEASED"'), crash.index("KillPlayer(Player);"))
        self.assertIn('ItoNote("RIDER RELEASED"', body(patched(PINBALL_CONTROL), "void OnDeactivated("))

    def test_no_switch_and_no_infinite_health_dependency(self):
        for rel in (PINBALL, PINBALL_CONTROL):
            added = diff_of(rel)
            for token in ("ItoControl::", "InfiniteHealth", "ItoCheats"):
                self.assertNotIn(token, added)
        self.assertIn("designed deaths still do", source("ItoCheatsCapability.as"))


# ---------------------------------------------------------------- regroup and Recall

def room_of_path(path):
    if not path.startswith("/Game/Maps/"):
        return ""
    package = path.split(".", 1)[0]
    if package.endswith("_BP"):
        return package[:-3]
    if package.endswith("_Geo"):
        return package[:-4]
    return ""


def in_human_area(place_room, location, human, room, reach, slack):
    apart = math.dist(location, human)
    if apart > reach:
        return False
    return apart <= slack or not room or not place_room or place_room == room


def arrival_problem(companion, human, target, up, companion_room, human_room, grounded=True, blocked=False, dead=False, attached=False):
    if dead:
        return "died"
    if attached:
        return "attached"
    if dot(companion["up"], up) < 0.9:
        return "gravity"
    if math.dist(companion["at"], target) > constant(RECALL, "ArrivalDrift"):
        return "drift"
    if math.dist(companion["at"], human) > constant(RECALL, "ArrivalReach"):
        return "far"
    if companion_room and human_room and companion_room != human_room:
        return "room"
    if not grounded:
        return "floor"
    if blocked:
        return "capsule"
    return ""


class RegroupTests(unittest.TestCase):
    def test_room_of_path_mirror_and_log_paths(self):
        self.assertIn("return ItoStation::RoomOfPath(Path);", body(COMPANION, "FString RoomOfPath("))
        trail = body(source("ItoStation.as"), "FString RoomOfPath(")
        for token in ('Path.StartsWith("/Game/Maps/")', 'Package.EndsWith("_BP")', "Package.LeftChop(3)", 'Package.EndsWith("_Geo")', "Package.LeftChop(4)"):
            self.assertIn(token, trail)
        paths = set(re.findall(r"(/Game/Maps/PlayRoom/Spacestation/[A-Za-z_0-9]+\.[A-Za-z_0-9]+:PersistentLevel\.[A-Za-z_0-9]+)", "\n".join(log_lines())))
        rooms = {room_of_path(p) for p in paths}
        self.assertIn("/Game/Maps/PlayRoom/Spacestation/SpaceStation_Bowl", rooms)
        bowl = [p for p in paths if "SpaceStation_Bowl_BP." in p][0]
        geo = [p for p in paths if "SpaceStation_Bowl_Geo." in p][0]
        self.assertEqual(room_of_path(bowl), room_of_path(geo), "a room's Blueprint and geometry levels are one room")
        self.assertNotEqual(room_of_path(bowl), room_of_path("/Game/Maps/PlayRoom/Spacestation/Spacestation_Hub_BP.Spacestation_Hub_BP:PersistentLevel.X"))
        self.assertEqual(room_of_path("/Game/Maps/PlayRoom/Spacestation/Spacestation_Audio.Spacestation_Audio:PersistentLevel.Musictrigger_Spacebowl"), "")

    def test_checkpoints_of_other_rooms_are_refused(self):
        area = body(COMPANION, "bool InHumanArea(")
        self.assertIn("if (Apart > ItoGravity::CheckpointReach)", area)
        self.assertIn("return Apart <= RoomSlack || Room.IsEmpty() || PlaceRoom.IsEmpty() || PlaceRoom == Room;", area)
        self.assertIn("if (!InHumanArea(Checkpoint, OutLocation))", body(COMPANION, "bool IsOwnCheckpoint("))
        reach, slack = constant(source("ItoGravity.as"), "CheckpointReach"), constant(COMPANION, "RoomSlack")
        line = next(l for l in log_lines() if "#01256 " in l)
        destination = logged(line, "to")
        human = logged(next(l for l in log_lines() if "#01295 " in l), "moved from")
        self.assertFalse(in_human_area("", destination, human, "/Game/Maps/PlayRoom/Spacestation/SpaceStation_Bowl", reach, slack), "#01256 regroup is refused")
        bowl = "/Game/Maps/PlayRoom/Spacestation/SpaceStation_Bowl"
        checkpoints = [in_log_space(t[2]) for name, (cls, v, t) in placed(BOWL).items() if "Checkpoint" in cls]
        self.assertTrue(any(in_human_area(bowl, c, human, bowl, reach, slack) for c in checkpoints), "the human's room offers its own")
        self.assertGreater(min(math.dist(c, destination) for c in checkpoints), 50000, "#01256 went to another room")
        self.assertFalse(in_human_area("/Game/Maps/PlayRoom/Spacestation/Spacestation_Hub", add(human, (6000, 0, 0)), human, bowl, reach, slack))
        self.assertTrue(in_human_area("/Game/Maps/PlayRoom/Spacestation/Spacestation_Hub", add(human, (3000, 0, 0)), human, bowl, reach, slack),
                        "a door's other side close by stays usable")

    def test_a_switch_is_not_a_teleport(self):
        activated = body(COMPANION, "void OnActivated(")
        for token in ("bHasHumanLocation = false;", 'TransitionReason = "";', "Arrival.bActive = false;"):
            self.assertIn(token, activated)
        line = next(l for l in log_lines() if "#01292 " in l)
        self.assertIn("regroup after a teleport of 59182 uu", line, "log 039: the stale human position of the earlier role")

    def test_intermediate_portal_positions_wait_for_the_final_arrival(self):
        self.assertIn("return !TransitionReason.IsEmpty();", body(COMPANION, "bool AwaitingArrival("))
        for function in ("void TickActive(", "void RegroupOnOwnSide("):
            self.assertIn("AwaitingArrival()", body(COMPANION, function), function)
        self.assertIn("left 57829 uu behind the human", next(l for l in log_lines() if "#01020 " in l))

    def test_recall_confirms_the_arrival(self):
        step = body(COMPANION, "void StepRecall(")
        self.assertIn("ConfirmArrival(Human, Recall);", step)
        self.assertNotIn("Finish(", step[step.index("MoveToOwnSurface"):], "a teleport is not yet a success")
        confirm = body(COMPANION, "void ConfirmArrival(")
        self.assertIn("ItoRecall::ArrivalProblem(", confirm)
        self.assertIn("ItoRecall::ArrivalTries", confirm)
        problem = body(RECALL, "FString ArrivalProblem(")
        order = [problem.index(t) for t in ("IsPlayerDead(Companion)", "GetAttachParentActor()", "Arrival.Up", "ArrivalDrift", "ArrivalReach",
                                            "CompanionRoom != HumanRoom", "IsGrounded()", "CapsuleBlocked(")]
        self.assertEqual(order, sorted(order))
        human = (0.0, 0.0, 0.0)
        wall = {"at": (100.0, 0.0, 0.0), "up": (0.0, -1.0, 0.0)}
        self.assertEqual(arrival_problem(wall, human, (100.0, 0.0, 0.0), (0.0, -1.0, 0.0), "R", "R"), "")
        self.assertEqual(arrival_problem(wall, human, (100.0, 0.0, 0.0), (0.0, 0.0, 1.0), "R", "R"), "gravity", "different gravities need the mechanism's own point")
        self.assertEqual(arrival_problem(wall, human, (100.0, 400.0, 0.0), (0.0, -1.0, 0.0), "R", "R"), "drift")
        self.assertEqual(arrival_problem(wall, human, (100.0, 0.0, 0.0), (0.0, -1.0, 0.0), "Hub", "Bowl"), "room")
        self.assertEqual(arrival_problem(wall, human, (100.0, 0.0, 0.0), (0.0, -1.0, 0.0), "R", "R", grounded=False), "floor")
        self.assertEqual(arrival_problem(wall, human, (100.0, 0.0, 0.0), (0.0, -1.0, 0.0), "R", "R", blocked=True), "capsule")

    def test_the_umbrella_crossing_requests_the_regroup(self):
        self.assertIn("ItoRecall::Request(", body(terminal(), "void ItoWatchLanding("))


if __name__ == "__main__":
    unittest.main()
