"""Issue 2: the vacuum platform the human can climb, the hose planner at its real pitch limit, and the bug report with its menu entry.

The scripts' own functions run here through as_subset with stand-ins for the engine; the flights use the level's own numbers. Nothing here
proves how the engine renders or moves anything, which is validated in game.
"""
import json
import math
import re
import unittest
from types import SimpleNamespace

from as_subset import Array, Names, Struct, Text, Vector, constants, enums, load
from helpers import ROOT, isolated_dir

import bug_report
import session
from test_control import solve

SCRIPTS = ROOT / "mod" / "Script" / "ItTakesOne"
PATCH = ROOT / "mod" / "patches" / "Cake" / "LevelSpecific" / "Shed" / "Vacuum" / "PistonLauncher.as.diff"


def script(name):
    return (SCRIPTS / f"{name}.as").read_text(encoding="utf-8")


HOLD, HOSE, CONTEXT, REPORT = script("ItoPistonHold"), script("ItoHoseAssist"), script("ItoContext"), script("ItoReport")
HUD, MENU, CONTROL = script("ItoHud"), script("ItoMenu"), script("ItoControl")
PISTON = "\n".join(line[1:] for line in PATCH.read_text(encoding="utf-8").splitlines() if line.startswith("+") and not line.startswith("+++"))

# Session 019 (ITO-RAW3MF) and ITB-AB8HCT: the same piston, held at the original top.
REST_TOP, FLOOR, REPORTED_HEIGHT = -38605.0, -38600.0, 800.0
GRAVITY, JUMP, AIR_JUMP = 5978.0, 1300.0, 1620.0
HOLD_VALUES = constants(HOLD)


class Thing:
    """An engine object: fields set by keyword, shared by reference."""

    def __init__(self, **fields):
        for name, value in fields.items():
            setattr(self, name, value)

    def __setattr__(self, name, value):
        super().__setattr__(name, Text(value) if isinstance(value, str) else value)


class Quiet:
    """Any call on it does nothing."""
    def __getattr__(self, _name):
        return lambda *args: ""


FMath = SimpleNamespace(
    Min=min, Max=max, Abs=abs, Sqrt=math.sqrt, Sin=math.sin, Cos=math.cos, FloorToFloat=lambda v: float(math.floor(v)), RoundToInt=lambda v: math.floor(v + 0.5),
    Clamp=lambda v, low, high: max(low, min(high, v)), DegreesToRadians=math.radians)
Named = lambda name: SimpleNamespace(Name=Text(name), ToString=lambda: Text(name))
Log = SimpleNamespace(YesNo=lambda value: Text("yes" if value else "no"), Info=lambda *a: None, Warning=lambda *a: None, Limited=lambda *a: None)


def run(text, own, names, **scope):
    return load(text, names, Names(own, enums(text)), {"FMath": FMath, "ItoLog": Log, **scope})


# ---------------------------------------------------------------- platform

RULES, _ = run(HOLD, "ItoPistonHold", ["SingleJumpRise", "DoubleJumpRise", "ClimbHeightFor"])
SINGLE, DOUBLE = RULES["SingleJumpRise"](JUMP, GRAVITY), RULES["DoubleJumpRise"](JUMP, AIR_JUMP, GRAVITY)


def climb_height(ride=800.0):
    return RULES["ClimbHeightFor"](DOUBLE, REST_TOP - FLOOR, ride)


def simulated_double(second, fps):
    """The game's jump stepped as its capabilities do, the air jump pressed `second` seconds after the first."""
    dt, speed, height, best, time, jumped = 1.0 / fps, JUMP, 0.0, 0.0, 0.0, False
    while speed > 0.0 or not jumped:
        if not jumped and time >= second:
            speed, jumped = AIR_JUMP, True
        held = not jumped and time < HOLD_VALUES["JumpHoldTime"]
        speed -= GRAVITY * (HOLD_VALUES["JumpHoldGravity"] if held else 1.0) * dt
        height += speed * dt
        best, time = max(best, height), time + dt
    return best


class PlatformHeightTests(unittest.TestCase):
    def test_the_reported_height_is_out_of_reach_of_both_characters(self):
        gap = REST_TOP + REPORTED_HEIGHT - FLOOR
        self.assertEqual(gap, 795.0)
        self.assertAlmostEqual(SINGLE, 323.0, delta=2.0)
        self.assertAlmostEqual(DOUBLE, 542.6, delta=2.0)
        self.assertGreater(gap, DOUBLE + 250.0)

    def test_the_climb_height_leaves_room_for_an_ordinary_double_jump(self):
        height = climb_height()
        gap = REST_TOP + height - FLOOR
        self.assertEqual(height, 395.0 if DOUBLE * 0.74 < 400.0 else 405.0)
        self.assertGreater(gap, SINGLE, "it is still a platform to climb, not a step")
        self.assertGreaterEqual(DOUBLE - gap, 0.2 * DOUBLE)
        for fps in (30, 60, 144):
            comfortable = [second / 100.0 for second in range(18, 56) if simulated_double(second / 100.0, fps) > gap + 20.0]
            self.assertGreaterEqual(comfortable[-1] - comfortable[0], 0.25, f"a wide window for the second jump at {fps} fps")

    def test_it_never_exceeds_the_ride_height_nor_reaches_a_player_at_the_base(self):
        self.assertEqual(climb_height(390.0), 390.0)
        self.assertEqual(RULES["ClimbHeightFor"](100.0, 0.0, 800.0), HOLD_VALUES["LowestClimb"])
        self.assertGreater(HOLD_VALUES["LowestClimb"] - 200.0, 181.0, "the piston's squish volume ends 200 uu under its top, a player's head is 181 uu up")

    def test_the_intake_needs_the_second_stage(self):
        """The suction capsule of the intake, from the level: its lowest reach against a double jump from the edge of the top."""
        attach, along = (96617.67, 58530.02, -37718.58), (0.0142828, 0.7522785, 0.6586904)
        near, far = ([attach[k] + along[k] * (500.0 + side * 530.0) for k in range(3)] for side in (-1, 1))

        def closest(height, second):
            dt, speed, x, z, time, jumped, best = 1 / 60, JUMP, 0.0, 0.0, 0.0, False, 1e9
            while z > -height:
                if not jumped and time >= second:
                    speed, jumped = AIR_JUMP, True
                speed -= GRAVITY * (0.15 if not jumped and time < 0.175 else 1.0) * dt
                z, x, time = z + speed * dt, x + 800.0 * dt, time + dt
                for body in (30.0, 88.0, 146.0):
                    point = (96625.0, 59560.0 - x, REST_TOP + height + z + body)
                    seg = [far[k] - near[k] for k in range(3)]
                    alpha = max(0.0, min(1.0, sum((point[k] - near[k]) * seg[k] for k in range(3)) / sum(c * c for c in seg)))
                    best = min(best, math.dist(point, [near[k] + seg[k] * alpha for k in range(3)]))
            return best
        timings = [second / 100.0 for second in range(18, 60, 4)]
        reached = {height: sum(closest(height, second) <= 100.0 for second in timings) for height in (climb_height(), 800.0)}
        self.assertEqual(reached[800.0], len(timings))
        self.assertLess(reached[climb_height()], len(timings) / 2)

    def test_the_jump_height_option_does_not_raise_it(self):
        measure = HOLD[HOLD.index("void MeasureClimb("):HOLD.index("FString Stage(")]
        self.assertIn("Jump.FloorJumpImpulse / Factor, Jump.AirJumpImpulse / Factor, Gravity", measure)
        self.assertIn("FMath::Sqrt(ItoConfig::Factor(ItoConfig::JumpHeight))", measure)


CURVE = ((0.0, 0.0), (0.75, 1.0), (1.75, 1.0), (2.5, 0.0))  # of the original piston's timeline


class Timeline:
    def __init__(self):
        self.time, self.playing, self.back, self.update = 0.0, False, False, None

    def GetValue(self):
        for (t0, v0), (t1, v1) in zip(CURVE, CURVE[1:]):
            if self.time <= t1:
                return v0 + (v1 - v0) * (self.time - t0) / (t1 - t0)
        return 0.0

    def IsPlaying(self):
        return self.playing

    def IsReversed(self):
        return self.back

    def Stop(self):
        self.playing = False

    def Play(self):
        self.playing, self.back = True, False

    def Reverse(self):
        self.playing, self.back = True, True

    def PlayFromStart(self):
        self.time = 0.0
        self.Play()

    def tick(self, dt):
        if not self.playing:
            return
        self.time += -dt if self.back else dt
        if not 0.0 < self.time < 2.5:
            self.time, self.playing = max(0.0, min(2.5, self.time)), False
        self.update(self.GetValue())


class Piston:
    """The patched piston: its own functions on a stand-in timeline."""

    def __init__(self):
        timeline, root = Timeline(), SimpleNamespace(RelativeLocation=Vector())
        self.PistonMesh, self.ActorLocation = None, Vector(0, 0, REST_TOP)

        def update(value):
            root.RelativeLocation = Vector(0, 0, 800.0 * value)
        timeline.update = update
        functions, self.scope = run(PISTON, "", ["ItoRequestHold", "ItoMoveHold", "ItoHoldIfRaised", "ItoReleaseHold", "ItoHeight"],
                                    LaunchTimeLike=timeline, PistonRoot=root, UpdateLaunch=update, ItoSolo=SimpleNamespace(ShouldAdapt=lambda *a: True), this=self,
                                    bItoHoldRaised=False, bItoHeld=False, bItoStoppedRising=False, bItoLowering=False, ItoHoldHeight=800.0)
        self.__dict__.update(functions)
        self.Name = Named("BP_PistonLauncher_2")

    def __getattr__(self, name):
        try:
            return self.__dict__["scope"][name]
        except KeyError:
            raise AttributeError(name) from None

    def pound(self):
        if not self.bItoHoldRaised:
            self.LaunchTimeLike.PlayFromStart()


class World:
    """The hold capability's stage rules on the patched piston, with a human whose floor is given."""

    def __init__(self, character="May", ride=800.0):
        self.now, self.floor, self.dead, self.grounded, self.z, self.heights = 0.0, "button", False, True, FLOOR + 72.0, []
        world = self

        class Player:
            Name = character
            ActorLocation = property(lambda _: Vector(0, 0, world.z))
        self.piston, self.player, self.events = Piston(), Player(), []
        self.State = Thing(Piston=self.piston, ClimbHeight=climb_height(ride), RideHeight=ride, bBoarded=False, OnTopTime=0.0, OffTopTime=0.0, RequestedAt=0.0,
                           HoldReason="", FloorZ=FLOOR, JumpReach=SINGLE, DoubleJumpReach=DOUBLE, Hose=None, LastRelease="")
        movement = SimpleNamespace(IsGrounded=lambda: self.grounded and not self.dead)
        self.rules, _ = run(HOLD, "ItoPistonHold", ["UpdateStage", "HasLeftTop", "MoveStage", "Stage", "Describe", "DescribeReach"],
                            Player=self.player, IsPlayerDead=lambda _p: self.dead, PistonUnder=lambda _p: self.piston if self.floor == "piston" and movement.IsGrounded() else None,
                            TopSurfaceZ=lambda p: REST_TOP + p.ItoHeight(), UHazeMovementComponent=SimpleNamespace(Get=lambda _p: movement),
                            UItoPistonHoldState=SimpleNamespace(Get=lambda: self.State), Time=SimpleNamespace(GetRealTimeSeconds=lambda: self.now),
                            ItoContext=SimpleNamespace(NoteEvent=self.events.append))
        self.piston.pound()
        self.piston.ItoRequestHold(self.State.ClimbHeight)

    def run(self, seconds, fps=60):
        for _ in range(round(seconds * fps)):
            self.now += 1.0 / fps
            self.piston.LaunchTimeLike.tick(1.0 / fps)
            self.piston.ItoHoldIfRaised()
            self.rules["UpdateStage"](self.State, 1.0 / fps)
            if self.floor == "piston":
                self.z = REST_TOP + self.piston.ItoHeight()
            self.heights.append(self.piston.ItoHeight())
        return self.piston.ItoHeight()

    def stand(self, floor, z=FLOOR):
        self.floor, self.z, self.grounded = floor, z, True


class PlatformStageTests(unittest.TestCase):
    def test_the_button_first_then_the_climb_then_the_ride(self):
        for character in ("May", "Cody"):
            for fps in (20, 60, 144):
                world = World(character)
                self.assertEqual(world.run(2.0, fps), climb_height(), (character, fps))
                self.assertLess(max(world.heights), climb_height() + 800.0 / 0.75 / fps + 1e-6, "it never passes the climb height on its way")
                world.stand("piston")
                self.assertEqual(world.run(2.0, fps), 800.0)
                self.assertEqual(world.run(5.0, fps), 800.0)

    def test_it_waits_ten_minutes_at_either_height(self):
        world = World()
        world.run(2.0)
        world.stand("floor")
        self.assertEqual(world.run(600.0, 10), climb_height())
        world.stand("piston")
        world.run(2.0)
        self.assertEqual(world.run(600.0, 10), 800.0)

    def test_standing_beside_it_or_jumping_over_it_does_not_lift_it(self):
        world = World()
        world.run(2.0)
        for floor, z, grounded in (("floor", FLOOR, True), ("hose", REST_TOP + climb_height(), True), ("piston", REST_TOP + climb_height() + 40.0, False)):
            world.stand(floor, z)
            world.grounded = grounded
            self.assertEqual(world.run(5.0), climb_height(), floor)

    def test_a_touch_shorter_than_a_landing_does_not_lift_it(self):
        world = World()
        world.run(2.0)
        world.stand("piston")
        world.run(0.2)
        world.stand("floor")
        self.assertEqual(world.run(2.0), climb_height())

    def test_a_fall_after_the_ride_height_can_be_tried_again(self):
        world = World()
        world.run(2.0)
        for _attempt in range(3):
            world.stand("piston")
            self.assertEqual(world.run(2.0), 800.0)
            world.stand("floor")
            self.assertEqual(world.run(1.0), 800.0, "not at once: the human may only have stumbled")
            self.assertEqual(world.run(3.0), climb_height())

    def test_jumping_or_riding_the_hose_keeps_it_up(self):
        world = World()
        world.run(2.0)
        world.stand("piston")
        world.run(2.0)
        world.floor, world.grounded = "air", False
        self.assertEqual(world.run(20.0), 800.0)
        world.stand("hose", REST_TOP + 800.0)
        self.assertEqual(world.run(20.0), 800.0, "standing on the intake beside it is not leaving")

    def test_a_death_on_top_waits_for_the_respawned_human(self):
        world = World()
        world.run(2.0)
        world.stand("piston")
        world.run(2.0)
        world.dead = True
        self.assertEqual(world.run(5.0), 800.0)
        world.dead = False
        world.stand("floor")
        self.assertEqual(world.run(4.0), climb_height())

    def test_a_second_pound_changes_nothing(self):
        world = World()
        world.run(0.2)
        world.piston.pound()
        world.run(2.0)
        world.piston.pound()
        self.assertEqual(world.run(1.0), climb_height())
        self.assertIn("if (bItoHoldRaised)\n\t\t{\n\t\t\tItoLog::Info(", PISTON)

    def test_a_frozen_frame_never_throws_a_player_up(self):
        world = World()
        world.piston.LaunchTimeLike.tick(1.2)
        world.piston.ItoHoldIfRaised()
        self.assertEqual(world.run(3.0), climb_height(), "past the climb height it travels back")
        world.stand("piston")
        world.run(2.0)
        world.stand("floor")
        world.run(1.6)
        world.piston.LaunchTimeLike.tick(1.2)
        self.assertEqual(world.piston.ItoHeight(), 0.0)
        before = len(world.heights)
        self.assertEqual(world.run(3.0), climb_height())
        steps = [b - a for a, b in zip(world.heights[before:], world.heights[before + 1:])]
        self.assertLess(max(steps), 800.0 / 0.75 / 60.0 + 1e-6)

    def test_released_after_progress_it_goes_down_by_its_own_timeline(self):
        world = World()
        world.run(2.0)
        world.piston.ItoReleaseHold()
        world.State.bBoarded = False
        for _ in range(180):
            world.piston.LaunchTimeLike.tick(1 / 60)
        self.assertEqual(world.piston.ItoHeight(), 0.0)

    def test_a_ride_height_within_reach_uses_one_stage(self):
        world = World(ride=390.0)
        world.run(2.0)
        world.stand("piston")
        self.assertEqual(world.run(3.0), 390.0)
        self.assertEqual(world.events, [])

    def test_a_character_switch_keeps_the_hold_for_the_new_human(self):
        released, active = [], [True]
        functions, _ = run(HOLD, "ItoPistonHold", ["OnDeactivated"], UItoPistonHoldState=SimpleNamespace(Get=lambda: Thing(Piston=object())),
                           ItoSolo=SimpleNamespace(IsSessionActive=lambda: active[0]), Release=lambda _s, why: released.append(why))
        functions["OnDeactivated"](None)
        self.assertEqual(released, [])
        active[0] = False
        functions["OnDeactivated"](None)
        self.assertEqual(len(released), 1)
        for name in ("ItoRecall", "ItoAssist", "ItoPuzzle"):
            self.assertNotIn("ItoPistonHold::Release", script(name), "neither Recall nor Assist Puzzle lowers the piston")

    def test_the_platform_first_flow_keeps_the_original_lift(self):
        lift = script("ItoPistonLift")
        self.assertIn("if (ItoPistonHold::IsHeld(Under))\n\t\t\treturn;", lift)
        self.assertIn("Button.ItoPressForCompanion(Companion)", lift)
        self.assertNotIn("ItoRequestHold", lift, "the companion's press plays the whole original rise")
        self.assertIn("!ItoSolo::IsHuman(Player)", CONTEXT[CONTEXT.index("void NoteInteraction("):][:400], "only the human's own pound starts the hold")

    def test_nothing_cheats_the_human_up(self):
        for text in (HOLD, PISTON):
            for forbidden in ("Teleport", "SetActorLocation", "AddImpulse", "SetGravity", "SetFloorJumpImpulse", "SetAirJumpImpulse", "SetCollisionEnabled"):
                self.assertNotIn(forbidden, text)


# ---------------------------------------------------------------- hose

def shipped_solve():
    """ItoHoseAim::SolvePitch itself; its reference parameters become fields of one object."""
    start = HOSE.index("\tbool SolvePitch(")
    text = HOSE[:HOSE.index("class UItoHoseCandidate")]
    source = HOSE[start:HOSE.index("\n\tFVector PointAt(")]
    changed = source
    for old, new in (("float& OutPitch, float& OutRange", "UObject Out"), ("bool bReachable = false;", "UObject Reach = NewReach();"), ("!bReachable", "!Reach.Value"),
                     (", bReachable)", ", Reach)"), ("OutPitch =", "Out.Pitch ="), ("OutRange =", "Out.Range =")):
        if changed.count(old) != 1:
            raise AssertionError(f"SolvePitch changed: {old}")
        changed = changed.replace(old, new)
    text = text.replace(source, changed).replace("bool& bOutReachable", "UObject Reach").replace("bOutReachable", "Reach.Value")
    functions, _ = run(text, "ItoHoseAim", ["Range", "PlayerVerticalSpeed", "SolvePitch"], BIG_NUMBER=1e30, NewReach=lambda: SimpleNamespace(Value=False))

    def call(needed, height, ceiling=75.0):
        out = SimpleNamespace(Pitch=0.0, Range=0.0)
        found = functions["SolvePitch"](needed, height, 300.0, 4300.0, 2600.0, GRAVITY, out, ceiling)
        return found, out.Pitch, out.Range
    return call


SOLVE = shipped_solve()
OBJECTIVE = (101174.95, 59270.22, 11672.0)
RESTING, RAISED = (97686.65, 59286.73, 11500.0), (97568.0, 59257.0, 11867.0)  # the free nozzle, and held at its limit of 48 degrees


def needed(attach, target=OBJECTIVE):
    return math.dist(attach[:2], target[:2]), target[2] - attach[2]


class HosePitchTests(unittest.TestCase):
    def test_the_first_plan_aims_at_the_landing_and_not_short_of_it(self):
        """Within the tolerance the reported plan was 53 degrees, whose flight ended up to 270 uu short, on the face of the deck."""
        found, pitch, flown = SOLVE(*needed(RESTING))
        self.assertTrue(found)
        self.assertGreater(pitch, 56.0)
        self.assertLess(abs(flown - needed(RESTING)[0]), 30.0)

    def test_at_the_observed_limit_the_objective_itself_is_out_of_reach(self):
        found, pitch, flown = SOLVE(*needed(RAISED), 48.0)
        self.assertFalse(found, "an aim that falls short is never called a landing")
        self.assertAlmostEqual(pitch, 48.0, places=3)
        self.assertGreater(needed(RAISED)[0] - flown, 288.0)

    def test_a_nearer_arrival_is_planned_under_the_limit(self):
        found, pitch, flown = SOLVE(*needed(RAISED, (101014.95, 59270.0, 11672.0)), 48.0)
        self.assertTrue(found)
        self.assertLessEqual(pitch, 48.0 + 1e-6)

    def test_the_pitch_is_the_best_one_and_the_planner_mirror_agrees(self):
        for distance in range(600, 4000, 170):
            for height in (-900.0, -200.0, 172.0, 450.0):
                for ceiling in (75.0, 48.0):
                    found, pitch, _ = SOLVE(distance, height, ceiling)
                    mirror = solve(distance, height, ceiling, 4300.0, 2600.0, GRAVITY, 300.0)
                    self.assertEqual(found, mirror is not None, (distance, height, ceiling))
                    if found:
                        self.assertAlmostEqual(pitch, mirror, places=4)

    def test_no_limit_is_written_into_the_script(self):
        self.assertEqual(constants(HOSE)["MaxPitch"], 75.0)
        self.assertNotRegex(HOSE, r"\b4[789](?:\.\d*)?f\b")


class HoseTaskTests(unittest.TestCase):
    def nozzle(self, rider, raised=RAISED):
        point = SimpleNamespace(WorldLocation=Vector(*RESTING))
        remembered = SimpleNamespace(Find=lambda key, out: raised is not None and out.__dict__.update(vars(Vector(*raised))) is None)
        functions, _ = run(HOSE, "", ["LaunchBaseOf"], RiderOf=lambda *a: rider, RaisedNozzles=remembered, NozzleKey=lambda *a: "k", AttachmentOf=lambda *a: point)
        return functions["LaunchBaseOf"](None, 0)

    def test_the_plan_starts_where_the_nozzle_launches(self):
        self.assertAlmostEqual(self.nozzle(None).Z, RAISED[2], msg="a free nozzle that was raised before")
        self.assertAlmostEqual(self.nozzle(None, raised=None).Z, RESTING[2])
        self.assertAlmostEqual(self.nozzle(object()).Z, RESTING[2], msg="a held one is where it is")

    def plan(self, validated, ceiling=48.0, issue=""):
        stage = Thing(Hose=None, Exhaust=0, Pitch=48.0, Range=3286.0, Needed=3606.0, bValidated=validated, Walk=160.0, Point=Vector(*OBJECTIVE),
                        Target=SimpleNamespace(ActorLocation=Vector(*OBJECTIVE)), Row=SimpleNamespace(Target=Text("BP_GroundPoundButton5_14")))
        flat = SimpleNamespace(ConstrainVectorToPlane=lambda vector, normal: vector.ConstrainToPlane(normal))
        functions, _ = run(HOSE, "", ["PlanText"], PitchCeilingOf=lambda *a: ceiling, PlanIssue=Text(issue), Math=flat, ItoHoseAim=SimpleNamespace(MaxPitch=75.0))
        return functions["PlanText"](stage)

    def test_an_alternative_aim_is_never_reported_as_a_clear_flight(self):
        text = self.plan(False, issue="16 with a blocked flight")
        self.assertIn("alternative aim without a validated landing", text)
        self.assertIn("-320 uu off the objective", text)
        self.assertIn("observed at 48", text)
        self.assertIn("16 with a blocked flight", text)
        self.assertNotIn("flight clear", text)
        self.assertIn("validated landing, capsule-swept flight clear", self.plan(True, 75.0))
        self.assertIn("not observed yet", self.plan(True, 75.0))
        direct = HOSE[HOSE.index("UItoHoseCandidate DirectStage("):HOSE.index("bool StartHoldIfHeld(")]
        self.assertIn("Found.bValidated = false;", direct)

    def stall(self, piston_ride, replanned, direct):
        class Map(dict):
            Add = dict.__setitem__

        class Plans:
            Empty = staticmethod(lambda: None)
        stage = lambda name: SimpleNamespace(name=name, Target=None, Point=Vector(), Pitch=48.0)
        done, failures = [], []
        hose = SimpleNamespace(ItoAssistStick=SimpleNamespace(Y=1.0), Name=Named("hose"))
        scope = dict(Task=1, Current=stage("first"), bHumanEntered=False, Hose=hose, CeilingWatch=0.0, CeilingPitch=48.0, PitchCeilings=Map(), RaisedNozzles=Map(),
                     Plans=Plans, Exhaust=0, NozzleKey=lambda *a: "k", AttachmentOf=lambda *a: SimpleNamespace(WorldLocation=Vector(*RAISED)), bPistonRide=piston_ride,
                     StageCandidate=lambda *a: stage("replanned") if replanned else None, DirectStage=lambda *a: stage("direct") if direct else None,
                     StageText=lambda s: s.name, PlanText=lambda s: s.name, FinishTask=lambda why, failed: done.append((why, failed)), PlanIssue="", TargetActor=None,
                     TargetPoint=None, bAimSettled=True, RangeIntegral=1.0, ItoContext=SimpleNamespace(NoteFailure=failures.append))
        scope["Current"].Pitch = 61.0
        functions, state = run(HOSE, "", ["WatchPitchCeiling"], **scope)
        for _ in range(70):
            functions["WatchPitchCeiling"](48.0, 1 / 60)
        return state, done, failures

    def test_a_nozzle_at_its_limit_replans_and_remembers_where_it_is(self):
        state, done, failures = self.stall(True, True, True)
        self.assertEqual((state["Current"].name, done, failures), ("replanned", [], []))
        self.assertEqual(state["PitchCeilings"], {"k": 48.0})
        self.assertAlmostEqual(state["RaisedNozzles"]["k"].Z, RAISED[2])
        self.assertFalse(state["bAimSettled"])

    def test_without_a_landing_the_ride_keeps_the_hose_and_says_why(self):
        state, done, failures = self.stall(True, False, True)
        self.assertEqual((state["Current"].name, done), ("direct", []))
        self.assertIn("no validated landing at its pitch limit 48", failures[0])
        _, done, _ = self.stall(False, False, True)
        self.assertEqual(done, [("no safe landing within the hose's pitch limit", True)], "any other hose keeps the safety stop")
        _, done, _ = self.stall(True, False, False)
        self.assertEqual(done, [("no safe landing within the hose's pitch limit", True)])

    def test_the_real_landing_decides_the_crossing(self):
        finish = HOSE[HOSE.index("void FinishTask("):]
        self.assertIn("const bool bCrossed = bLanded && !bFailure;", finish)
        landing = HOSE[HOSE.index("void FinishLanding("):HOSE.index("bool WalkConnects(")]
        self.assertIn('NoteFlight("landed: " + Where);', landing)
        self.assertIn('FinishTask(Where + "; off target, the stage stays open", true);', landing)
        self.assertIn("Miss <= LandingRadius && FMath::Abs(Drop) <= LandingHeight", landing)

    def test_the_flight_keeps_entrance_exit_and_landing_apart(self):
        said = []
        functions, _ = run(HOSE, "", ["NoteFlight"], FlightText=Text(""), ItoContext=SimpleNamespace(Stamp=lambda: Text("[9 s]"), SetHoseFlight=said.append))
        for text, new in (("entered the intake", True), ("left the nozzle", False), ("landed", False), ("entered the intake", True)):
            functions["NoteFlight"](text, new)
        self.assertEqual(said[2], "[9 s] entered the intake; left the nozzle; landed")
        self.assertEqual(said[3], "[9 s] entered the intake")

    def test_a_lost_lease_ends_the_ride_and_the_piston_asks_again(self):
        self.assertIn('FinishTask("the assist lease was taken over", true);', HOSE)
        asked, state = [], Thing(Hose=object(), bRideActive=False, RideRequest=None, bCrossed=False, RideEndedAt=0.0, Piston=SimpleNamespace(ActorLocation=Vector()), Rides=1)
        clock = SimpleNamespace(now=1.0)
        functions, _ = run(HOLD, "ItoPistonHold", ["UpdateRide"], RequestRide=lambda s, why: asked.append(why), Time=SimpleNamespace(GetRealTimeSeconds=lambda: clock.now),
                           IsPlayerDead=lambda p: False, Player=SimpleNamespace(ActorLocation=Vector()))
        functions["UpdateRide"](state, 0.1)
        self.assertEqual(asked, [])
        clock.now = 3.5
        functions["UpdateRide"](state, 0.1)
        self.assertEqual(len(asked), 1)

    def test_the_human_can_still_steer_by_hand(self):
        remote = HOSE[HOSE.index("void UpdateRemote("):HOSE.index("void UpdateHandOffMount(")]
        self.assertIn("bManual = true;", remote)
        self.assertIn("if (IsKeptTask() || bManual ||", HOSE[HOSE.index("void Steer("):])


# ---------------------------------------------------------------- report

def context():
    clock = SimpleNamespace(now=100.0)
    empty = {name: "" for name in re.findall(r"^\tFString (\w+) = ", CONTEXT, re.M)}
    state = Thing(**empty, History=Array(), Events=Array(), Rejections=Array(), CombatEvents=Array(), Buttons=Array(), CrossingPlatform=None, bPlatformMoving=False,
                  HeldPiston=None, Revision=0, AssistFailureAt=-100.0, StuckAt=-100.0)
    functions, _ = run(CONTEXT, "ItoContext", ["Now", "Stamp", "Push", "Changed", "NoteEvent", "EnterSection", "NoteFailure", "SetAssistResult", "JoinRecent", "SetPiston", "SetHose",
                                               "SetHosePlan", "SetAction", "IsCapturing", "RequestCapture", "TakeCaptureRequest", "SetReport", "ExpireAssistFailure"],
                       UItoContextState=SimpleNamespace(Get=lambda: state), Time=SimpleNamespace(GetRealTimeSeconds=lambda: clock.now))
    return state, functions, clock


class ContextTests(unittest.TestCase):
    def test_the_first_known_section_keeps_what_is_going_on(self):
        """ITO-RAW3MF: with the debug HUD off, F5 itself entered the first section and cleared the fields it was about to write."""
        state, rules, _ = context()
        rules["SetPiston"](object(), "held at the climb height 405")
        rules["SetHose"]("companion holds the exhaust")
        rules["SetHosePlan"]("planned pitch 48")
        rules["SetAction"]("aim the exhaust", "Holding", "front end held by the companion", "button")
        rules["EnterSection"]("Vacuum")
        self.assertEqual((state.Section, state.PistonState, state.HoseState, state.HosePlan, state.RequestedAction),
                         ("Vacuum", "held at the climb height 405", "companion holds the exhaust", "planned pitch 48", "aim the exhaust"))
        rules["EnterSection"]("Main Hammer")
        self.assertEqual((state.PistonState, state.HosePlan, state.RequestedAction), ("", "", ""))
        self.assertEqual(len(state.History), 1)

    def test_the_section_is_followed_with_the_hud_off_and_never_while_writing(self):
        calls = []
        clock = SimpleNamespace(now=0.0)
        functions, _ = run(HUD, "ItoHud", ["TrackPlace"], PlaceChecked=-100.0, Time=SimpleNamespace(GetRealTimeSeconds=lambda: clock.now),
                           ItoPuzzle=SimpleNamespace(CurrentProgress=lambda: SimpleNamespace(Section="Vacuum")), ItoContext=SimpleNamespace(EnterSection=calls.append))
        for _ in range(120):
            clock.now += 1 / 60
            functions["TrackPlace"]()
        self.assertTrue(3 <= len(calls) <= 5, "a few times a second at most")
        tick = HUD[HUD.index("void Tick(FGeometry"):HUD.index("void TrackPlace(")]
        self.assertLess(tick.index("TrackPlace();"), tick.index("bShown = bShow;"))
        self.assertNotIn("EnterSection", REPORT)

    def test_the_last_failure_survives_a_new_assist_and_a_new_section(self):
        state, rules, clock = context()
        rules["EnterSection"]("Vacuum")
        rules["SetAssistResult"]("no assistance", "the hose is held")
        clock.now = 140.0
        rules["SetAssistResult"]("requested", "")
        rules["ExpireAssistFailure"]()
        rules["EnterSection"]("Main Hammer")
        self.assertEqual(state.AssistFailure, "")
        self.assertEqual(state.LastFailure, "[100 s] Vacuum: the hose is held")

    def test_recent_events_come_first_and_whole(self):
        _, rules, _ = context()
        entries = Array(Text(f"[{n} s] event number {n} " + "x" * 40) for n in range(24))
        text = rules["JoinRecent"](entries, " || ", 600)
        self.assertLessEqual(len(text), 600)
        self.assertTrue(text.startswith("[23 s]"))
        self.assertTrue(all(part.endswith("x" * 40) for part in text.split(" || ")))
        self.assertEqual(rules["JoinRecent"](Array(), " || ", 600), "")


class DiagnosticTests(unittest.TestCase):
    def facts(self):
        world = World()
        world.run(2.0)
        world.State.HoldReason = "waits at a height the human can jump onto"
        plan = HoseTaskTests().plan(False, issue="16 with a blocked flight")
        return world, {"piston": world.rules["Describe"](world.player), "piston_reach": world.rules["DescribeReach"](), "hose_plan": plan}

    def test_an_active_piston_reports_its_measures(self):
        world, facts = self.facts()
        height = int(climb_height())
        for part in (f"held at the climb height; height {height}", "ride 800", "original maximum 800", "human stands on it no", "timeline playing no", "hold reason: waits"):
            self.assertIn(part, facts["piston"])
        for part in (f"floor z {int(FLOOR)}", f"gap {height - 5}", f"double {int(DOUBLE)}", f"to the ride height {800 - height}", "margin"):
            self.assertIn(part, facts["piston_reach"])
        world.State.Piston = None
        self.assertIn("inactive", world.rules["Describe"](world.player))
        self.assertEqual(world.rules["DescribeReach"](), "inactive")

    def test_every_field_of_the_report_says_when_it_has_nothing(self):
        write = REPORT[REPORT.index("void WriteContext("):REPORT.index("void StartCapture(")]
        for key in ("last_failure", "hose", "hose_plan", "hose_flight", "crossing", "recovery", "history", "requested_action", "current_action", "interaction_state", "target",
                    "assist_result", "assist_failure", "jumps"):
            self.assertRegex(write, rf'Field\(Id, "{key}", Known\(', key)
        self.assertIn('Field(Id, "piston", ItoPistonHold::Describe(Human));', write)
        self.assertIn('Field(Id, "piston_reach", ItoPistonHold::DescribeReach());', write)
        self.assertIn('Field(Id, "events", ItoContext::JoinRecent(Context.Events, " || ", ValueLimit));', write)
        known, _ = run(REPORT, "ItoReport", ["Known"])
        self.assertEqual((known["Known"]("", "inactive"), known["Known"]("up", "inactive")), ("inactive", "up"))

    def test_a_long_value_is_cut_at_the_limit(self):
        lines = []
        one_line = r'Value.Replace("\r", " ").Replace("\n", " | ")'
        self.assertIn(one_line, REPORT)
        functions, scope = run(REPORT.replace(one_line, "Value"), "ItoReport", ["Field"], ItoLog=SimpleNamespace(Info=lambda _c, text: lines.append(text)))
        functions["Field"]("ITO-ABC234", "hose", "x" * 5000)
        self.assertEqual(len(lines[0]), len("ITO-ABC234 hose=") + scope["ValueLimit"] + 3)

    def test_the_facts_reach_the_json_and_the_text_unfiltered(self):
        _, facts = self.facts()
        with isolated_dir("issue2") as root:
            logs = root / "logs"
            logs.mkdir()
            log_path = logs / "it_takes_one_019.log"
            log_path.write_text("[session] It Takes One 0.1.0, profile x\n", encoding="utf-8")
            writer = session.ReportWriter(SimpleNamespace(session=lambda _t: None), log_path, root / "save")
            for number, (key, value) in enumerate([*facts.items(), ("end", "screenshot failed x")], 1):
                text = f"ITO-ABC234 {key}={value}"
                parts = {i + 1: text[i * 110:(i + 1) * 110] for i in range((len(text) + 109) // 110)}
                writer.feed(session.Event(number, "Report", len(parts), parts))
            folder = logs / "puzzle_reports" / "ITO-ABC234"
            data = json.loads((folder / "ITO-ABC234.json").read_text(encoding="utf-8"))["context"]
            self.assertEqual({key: data[key] for key in facts}, facts, "nothing in them is taken for private data")
            text = (folder / "ITO-ABC234.txt").read_text(encoding="utf-8")
            for key, value in facts.items():
                self.assertIn(f"  {key}: {value}", text)
            self.assertEqual([report.id for report in bug_report.puzzle_reports(logs)], ["ITO-ABC234"])

    def test_a_report_of_the_first_release_is_still_read(self):
        with isolated_dir("issue2") as root:
            folder = root / "puzzle_reports" / "ITO-DEF567"
            folder.mkdir(parents=True)
            (folder / "ITO-DEF567.txt").write_text("Puzzle report ITO-DEF567\ncreated now, session it_takes_one_019 (it_takes_one_019.log)\n", encoding="utf-8")
            (folder / "ITO-DEF567.json").write_text(json.dumps({"id": "ITO-DEF567", "context": {"section": "Vacuum", "piston": ""}}), encoding="utf-8")
            report, = bug_report.puzzle_reports(root)
            self.assertEqual((report.id, report.session, report.facts["section"]), ("ITO-DEF567", "it_takes_one_019.log", "Vacuum"))

    def test_the_input_line_names_the_device_and_whether_it_reaches_the_human(self):
        human = object()
        for device, routed, expected in ((1, human, "gamepad 1 reaches the controlled character yes"), (-1, human, "keyboard reaches the controlled character yes"),
                                         (1, object(), "gamepad 1 reaches the controlled character no"), (-2, None, "no input device found for the human")):
            functions, _ = run(CONTROL, "ItoControl", ["ControllerReport"], PhysicalControllerId=lambda: device, RoutedPlayer=lambda: routed,
                               ItoSolo=SimpleNamespace(GetHuman=lambda: human), NoController=-2, KeyboardId=-1)
            self.assertEqual(functions["ControllerReport"](), expected)
        self.assertNotIn("player controller", CONTROL)


# ---------------------------------------------------------------- menu and capture

class Game:
    """The report's state machine, the menu's input and what the HUD draws, one frame at a time; every frame drawn is kept."""

    def __init__(self, over_pause=False, debug_hud=False):
        self.now, self.frame, self.menu_open, self.paused, self.loading, self.shots, self.written = 10.0, 0, False, False, False, [], 0
        self.debug_hud, self.over_pause, self.shot_file, self.confirmed, self.ends, self.pictures = debug_hud, over_pause, True, [], [], []
        self.context, self.notes, _clock = context()
        self.state = Thing(Stage=0, Id="", Source="", RequestedAt=0.0, RequestFrame=0, ShotAt=0.0, SavedDelegate=-1, Ids=Array(), NoticeTitle="", NoticeText="", NoticeId="",
                           NoticeUntil=-1.0)
        time = SimpleNamespace(GetRealTimeSeconds=lambda: self.now, GetFrameNumber=lambda: self.frame)
        self.ito_context = SimpleNamespace(**{name: self.notes[name] for name in ("SetReport", "NoteEvent", "RequestCapture", "TakeCaptureRequest", "IsCapturing")},
                                           NoteButton=lambda *a: None)
        self.report, _ = run(REPORT, "ItoReport", ["IsBusy", "Refusal", "Notify", "HasNotice", "Abort", "Request", "Finish", "Tick"], Time=time, ItoContext=self.ito_context,
                             UItoReportState=SimpleNamespace(Get=lambda: self.state), NewId=lambda s: Text(f"ITO-AAAAA{len(s.Ids) + 2}"),
                             ItoSolo=SimpleNamespace(GetHuman=lambda: self, IsSessionActive=lambda: True), Game=SimpleNamespace(IsInLoadingScreen=lambda: self.loading),
                             Gameplay=SimpleNamespace(IsGamePaused=lambda: self.paused), StartCapture=self.capture, ShotFile=lambda _id: Text("x.png" if self.shots and self.shot_file else ""),
                             Field=lambda _id, key, value: self.ends.append(value), Console=Quiet())
        self.hud, _ = run(HUD, "ItoHud", ["ShowsMessages"], ItoReport=SimpleNamespace(**self.report), HiddenWhy=Text(""))
        self.log = []
        keys = {name: Text(name) for name in ("Enter", "Virtual_Accept", "Gamepad_FaceButton_Bottom", "Escape", "Virtual_Back", "Gamepad_FaceButton_Right", "Gamepad_Special_Right",
                                              "Up", "Down", "Left", "Right", "Gamepad_DPad_Up", "Gamepad_DPad_Down", "Gamepad_DPad_Left", "Gamepad_DPad_Right")}
        names = Names("", enums(MENU))
        rules, _ = load(MENU, ["IsSelectable", "NextSelectable", "FirstSelectable"], Names("ItoMenu", enums(MENU)), {})
        self.rows = Array(Struct(Kind=kind, Action=action, Key=key, Text=text) for kind, action, key, text in self.layout())
        self.menu, self.fields = load(MENU, ["Move", "Activate", "CaptureReport", "IsAccept", "IsBack", "OnKeyDown", "OnKeyUp"], names, {
            "EKeys": SimpleNamespace(**keys), "FEventReply": SimpleNamespace(Handled=lambda: "handled", Unhandled=lambda: "game"), "ItoContext": self.ito_context, "ItoLog": Log,
            "ItoMenu": SimpleNamespace(**rules, IsOpeningPress=lambda _k: False, IgnoresStick=lambda *a: False, OpenedAt=lambda: 0.0, KeyReleased=lambda _k: None),
            "Time": time, "Rows": self.rows, "Selected": rules["FirstSelectable"](self.rows), "bOverPause": over_pause, "Notice": Text(""), "bReportDown": False,
            "bAcceptDown": False, "bBackDown": False, "CloseMenu": self.close, "Change": lambda d: self.log.append(("change", d)), "ChangeSource": lambda: Text(""),
            "ItoConfig": Quiet()})

    @staticmethod
    def layout():
        kinds = enums(MENU)
        row = lambda kind, action, text, key="": (kinds[f"EItoMenuRow::{kind}"], kinds[f"EItoMenuAction::{action}"], key, text)
        section = MENU[MENU.index("void AddSection("):MENU.index("TArray<FItoMenuRow> Layout(")]
        rows = [row("Header", "Nothing", "ACTION SHORTCUTS")]
        for info, label, action in re.findall(r'(AddShortcut|AddRow)\(Rows, (?:EItoMenuRow::Action, )?"([^"]+)", (?:"", )?EItoMenuAction::(\w+)', section[:section.index("return;")]):
            rows.append(row("Info" if info == "AddShortcut" else "Action", action, label))
        return rows + [row("Option", "Nothing", "Infinite Jump", "InfiniteJump"), row("Action", "Reset", "Reset to Defaults"), row("Action", "Close", "Close Menu")]

    def open(self):
        self.menu_open = self.paused = True

    def close(self, why):
        self.log.append(("close", str(why)))
        self.menu_open, self.paused = False, self.over_pause

    def capture(self, state):
        self.shots.append((str(state.Id), self.menu_open, self.paused, self.hud["ShowsMessages"]()))
        state.ShotAt, state.Stage = self.now, enums(REPORT)["EItoReportStage::Capturing"]

    def key(self, name, repeats=0):
        event = lambda repeat: SimpleNamespace(Key=Text(name), IsRepeat=lambda: repeat)
        self.menu["OnKeyDown"](None, event(False))
        for _ in range(repeats):
            self.menu["OnKeyDown"](None, event(True))
        return self.menu["OnKeyUp"](None, event(False))

    def frames(self, count):
        for _ in range(count):
            self.now, self.frame = self.now + 1 / 60, self.frame + 1
            asked = self.notes["TakeCaptureRequest"]()
            if asked:
                self.report["Request"](asked, True)
            self.report["Tick"]()

    def notice(self):
        return (str(self.state.NoticeTitle), str(self.state.NoticeText), str(self.state.NoticeId)) if self.report["HasNotice"]() and self.hud["ShowsMessages"]() else None


LAUNCHER_LINE = "Open the launcher after playing to review and send your report."


class CaptureTests(unittest.TestCase):
    def test_f5_in_play(self):
        game = Game()
        game.report["Request"]("F5 (keyboard)")
        self.assertIsNone(game.notice())
        game.frames(30)
        self.assertEqual(game.shots, [("ITO-AAAAA2", False, False, False)], "no menu, no pause and no message in the picture")
        self.assertEqual(game.notice(), ("Bug report captured", LAUNCHER_LINE, "ITO-AAAAA2"))

    def test_every_way_out_of_the_menu_captures_the_game_and_not_the_menu(self):
        for key, repeats in (("Enter", 0), ("Gamepad_FaceButton_Bottom", 0), ("Gamepad_FaceButton_Bottom", 40), ("Virtual_Accept", 0), ("F5", 0), ("F5", 40)):
            game = Game()
            game.open()
            if key != "F5":
                game.key("Up")
            game.key(key, repeats)
            self.assertEqual(game.log, [("close", "Capture Bug Report")], (key, repeats))
            game.frames(400)
            self.assertEqual(game.shots, [("ITO-AAAAA2", False, False, False)], (key, repeats))
            self.assertEqual(len(game.ends), 1)

    def test_nothing_happens_before_the_button_is_released(self):
        for name in ("Gamepad_FaceButton_Bottom", "Enter", "F5"):
            game = Game()
            game.open()
            game.key("Up")
            event = SimpleNamespace(Key=Text(name), IsRepeat=lambda: False)
            game.menu["OnKeyDown"](None, event)
            game.frames(60)
            self.assertTrue(game.menu_open, "the game never sees the press, so nobody jumps and F5 asks only once")
            self.assertEqual(game.menu["OnKeyUp"](None, event), "handled")
            self.assertFalse(game.menu_open)

    def test_the_mouse_click_runs_the_same_action(self):
        up = MENU[MENU.index("FEventReply OnMouseButtonUp("):]
        self.assertIn('Activate("mouse");', up)
        self.assertIn("Row != ClickRow", up)
        game = Game()
        game.open()
        game.fields["Selected"] = next(i for i, row in enumerate(game.rows) if row.Text == "Capture Bug Report")
        game.menu["Activate"]("mouse")
        game.frames(60)
        self.assertEqual(len(game.shots), 1)

    def test_a_confirm_right_after_opening_captures_nothing(self):
        game = Game()
        game.open()
        game.key("Gamepad_FaceButton_Bottom")
        game.frames(60)
        self.assertEqual((game.shots, game.log), ([], [("change", 1)]))

    def test_the_other_rows_stay_and_only_f5_belongs_to_the_capture(self):
        labels = [str(row.Text) for row in Game().rows]
        self.assertEqual(labels, ["ACTION SHORTCUTS", "Recall Companion", "Switch Character", "Assist Puzzle", "Capture Bug Report", "Infinite Jump", "Reset to Defaults", "Close Menu"])
        ini = (ROOT / "mod/input/WindowsInput.ini").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r'ActionName="ItoReportKey"[^)]*Key=(\w+)', ini), ["F5"], "no direct controller button that play could need")

    def test_a_second_request_while_one_runs_is_ignored(self):
        game = Game()
        game.shot_file = False
        for _ in range(5):
            game.report["Request"]("F5 (keyboard)")
            game.frames(12)
        self.assertEqual(len(game.shots), 1)

    def test_a_missing_picture_is_a_partial_result(self):
        game = Game()
        game.shot_file = False
        game.report["Request"]("F5 (keyboard)")
        game.frames(60)
        self.assertIsNone(game.notice(), "no success before the outcome is known")
        game.frames(360)
        self.assertEqual(game.notice(), ("Bug report captured without a screenshot", LAUNCHER_LINE, "ITO-AAAAA2"))
        self.assertIn("screenshot failed", game.ends[0])

    def test_a_failure_says_so_and_names_no_report(self):
        game = Game()
        game.loading = True
        game.report["Request"]("F5 (keyboard)")
        self.assertEqual(game.notice(), ("Unable to capture bug report", "Reason: loading screen", ""))
        game = Game()
        game.open()
        game.key("F5")
        game.frames(3)
        game.paused = True
        game.frames(30)
        self.assertEqual((game.notice()[0], game.shots), ("Unable to capture bug report", []), "a pause menu opened in between is not photographed")
        self.assertFalse(game.notes["IsCapturing"]())

    def test_over_the_pause_menu_it_explains_instead_of_capturing_the_pause(self):
        game = Game(over_pause=True)
        game.open()
        game.key("F5")
        game.frames(200)
        self.assertEqual((game.shots, game.menu_open), ([], True))
        self.assertIn("close the pause menu first", game.fields["Notice"])

    def test_the_message_ends_by_itself_and_never_enters_the_next_picture(self):
        game = Game()
        game.report["Request"]("F5 (keyboard)")
        game.frames(30)
        self.assertIsNotNone(game.notice())
        game.report["Request"]("F5 (keyboard)")
        game.frames(30)
        self.assertEqual([shot[3] for shot in game.shots], [False, False])
        self.assertEqual(game.notice()[2], "ITO-AAAAA3")
        game.frames(int(60 * 4.1))
        self.assertIsNone(game.notice())

    def test_the_menu_cannot_open_into_the_picture(self):
        state, rules, _ = context()
        rules["SetReport"]("ITO-AAAAA2", "capturing")
        self.assertTrue(rules["IsCapturing"]())
        rules["SetReport"]("ITO-AAAAA2", "saved")
        self.assertFalse(rules["IsCapturing"]())
        self.assertIn("if (ItoContext::IsCapturing())", MENU[MENU.index("FString Refusal("):MENU.index("void Open(")])

    def test_the_debug_hud_shows_for_the_picture_only(self):
        tick = HUD[HUD.index("void Tick(FGeometry"):HUD.index("void TrackPlace(")]
        self.assertIn("(bEnable || ItoReport::IsBusy()) && Why.IsEmpty()", tick)
        game = Game()
        game.report["Request"]("F5 (keyboard)")
        self.assertTrue(game.report["IsBusy"]())
        game.frames(60)
        self.assertFalse(game.report["IsBusy"]())

    def test_the_message_takes_no_focus_and_does_not_pause(self):
        paint = HUD[HUD.index("float NoticeWidth("):HUD.index("void OnPaint(")]
        self.assertNotIn("Focus", paint)
        self.assertNotIn("SetGamePaused", HUD)

    def test_nothing_is_sent_from_the_game(self):
        for text in (REPORT, MENU, HUD):
            for word in ("http", "Report sent", "report sent", "LaunchURL", "SendReport"):
                self.assertNotIn(word, text)


if __name__ == "__main__":
    unittest.main()
