"""C8F5D2: the Garden chapter. The shipped rules run as AngelScript (as_subset) on the places of the original level; runtime is tested manually."""
import math
import re
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

import as_subset as subset
from helpers import REAL_GAME
from test_b6e9c4 import V
from test_spaced_out_sidescroller import body, patched, source

PLANT, WALK = "ItoGardenPlant.as", "ItoLeafWalk.as"
STALK = "Cake/LevelSpecific/Garden/ControllablePlants/Beanstalk/"
SHIFT = V(0, 0, -50000)
ACTIVE, SUBMERGING = 1, 2
ENUMS = {**subset.enums(source(PLANT)), "EBeanstalkState::Active": ACTIVE, "EBeanstalkState::Submerging": SUBMERGING}
DT = 1 / 30

# Cooked VegetablePatch geometry cut at the stalk's height: thorn volumes and the trellis around the gate.
THORNS = [[(10256, 9385), (10602, 8987), (10801, 8787), (11718, 9142), (11373, 9901)],
          [(7105, 12401), (7932, 12533), (8423, 12918), (8300, 13041), (7743, 12743)], [(7906, 15071), (8698, 14614), (8972, 15090), (8259, 15681)],
          [(6896, 13568), (7849, 13002), (8021, 13378), (7669, 13608), (7116, 13882)], [(8714, 14866), (8766, 14650), (9204, 14350), (9598, 14630), (8983, 15146)],
          [(4889, 14378), (4923, 13825), (5662, 13694), (6764, 13598), (6772, 13705), (6602, 14014)], [(3681, 14357), (4637, 14269), (4917, 14631), (3723, 14642)],
          [(4569, 16329), (5420, 15951), (5582, 16298), (4729, 16673)], [(5529, 16147), (6164, 15621), (6367, 15578), (6559, 16105), (6196, 17012)]]
WALLS = [((7938, 7450), (8700, 7900)), ((10655, 8719), (11041, 9217)), ((7889, 6556), (8366, 7502)), ((8425, 4476), (8636, 4955)), ((2940, 14638), (7025, 12832))]
GATE = ((8700, 7900), (10655, 8719))
BLOCKER = [(8565, 8257), (8890, 7694), (10492, 8619), (10168, 9182)]
SOILS = {"BP_SubmersibleSoil_Beanstalk3": (V(10963, 4529, 1452), [(10943, 4542), (10837, 4788), (10551, 5051), (10203, 5153)], 1801, 6500),
         "BP_SubmersibleSoil_Beanstalk4": (V(9138, 13426, 1554), [(9158, 13458), (8764, 13621), (8380, 13866)], 1755, 9500)}


def inside(shape, x, y, margin=0.0):
    hit, near = False, 1e9
    for (ax, ay), (bx, by) in zip(shape, shape[1:] + shape[:1]):
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            hit = not hit
        near = min(near, to_segment((x, y), (ax, ay), (bx, by)))
    return hit or near < margin


def to_segment(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return math.hypot(a[0] + t * dx - p[0], a[1] + t * dy - p[1])


class Garden:
    """A stalk that moves like the original (head steered by the stick, a pair 500 behind the tip, the fourth pair taking the first)
    driven by the shipped operator, and a May who jumps from leaf to leaf."""

    def __init__(self, soil, gate=False, may=None, speed=1.0, companion=True):
        at, emerge, height, longest = SOILS[soil]
        self.now, self.gate, self.speed, self.longest, self.companion = 100.0, gate, speed, longest, companion
        self.path = [V(x, y, height) + SHIFT for x, y in emerge]
        self.heading = (self.path[-1] - self.path[-2]).GetSafeNormal()
        self.soil = NS(ActorLocation=at + SHIFT, Name=NS(ToString=lambda: subset.Text(soil)))
        self.cody = NS(who="Cody")
        self.may = NS(who="May", ActorLocation=(may or at) + SHIFT, grounded=True, leaf=None, goal=None, lands=0.0, stood=0.0)
        self.cody.OtherPlayer, self.may.OtherPlayer = self.may, self.cody
        self.may.grounded = may is not HOOK
        self.confirmed, self.exited, self.can_act, self.asked, self.problems, self.spawned = "", False, True, False, [], []
        self.walks, self.removed = True, []
        self.stalk = NS(HeadRotationNode=NS(), LeafPairCollection=subset.Array(), CurrentState=ACTIVE, InputModifier=1.0, StopDistance=self.length(), BeanstalkMaxLength=longest,
                        LastLeafPairDistance=0.0, bIsStretching=False, ActivatingSoil=self.soil)
        self.stalk.HasEnoughDistanceToSpawnLeafPair = lambda: self.stalk.SplineLength - 750 > self.stalk.LastLeafPairDistance
        self.stalk.IsLeafPairBlocked = lambda: inside(BLOCKER, self.tip.X, self.tip.Y)
        self.state = subset.Struct(Thorns=subset.Array(), ThornsAt=1e9, Leaving=None, LeaveAt=-100.0, bRebuilding=False, AwaySince=-1.0, WorkedAt=-100.0, Step=0, Why="",
                                   MayLeaf=-1, Ahead=0, WayIndex=0, NextPoint=V())
        self.state.Thorns.extend(NS(EncompassesPoint=lambda p, m, s=shape: inside(s, p.X, p.Y, m)) for shape in THORNS)
        self.refresh()
        self.operate = self.rules()

    @property
    def tip(self):
        return self.path[-1]

    def length(self):
        return sum(a.Distance(b) for a, b in zip(self.path, self.path[1:]))

    def refresh(self):
        node = self.stalk.HeadRotationNode
        node.WorldLocation, node.ForwardVector, node.RightVector = self.tip, self.heading, V(-self.heading.Y, self.heading.X, 0)
        self.stalk.SplineLength = self.length()

    def behind(self, distance):
        for a, b in zip(self.path[::-1], self.path[-2::-1]):
            part = a.Distance(b)
            if part >= distance:
                return a + (b - a) * (distance / part)
            distance -= part
        return self.path[0]

    def walls(self):
        return WALLS if self.gate else WALLS + [GATE]

    def scales(self):
        """The original box test of both halves: the largest of 1.1, 0.8, 0.5, 0.2 that fits, times 0.9."""
        centre, right, found = self.behind(500), V(-self.heading.Y, self.heading.X, 0), []
        for sign in (-1, 1):
            fits = 0.0
            for scale in (1.1, 0.8, 0.5, 0.2):
                at = centre + right * (sign * 250 * scale)
                if all(to_segment((at.X, at.Y), *wall) > 200 * scale for wall in self.walls()):
                    fits = scale * 0.9
                    break
            found.append(fits)
        return found

    def sphere(self, start, end, radius, *rest):
        steps = [start + (end - start) * (i / 12) for i in range(13)]
        rest[4].bBlockingHit = any(to_segment((p.X, p.Y), *wall) < radius for p in steps for wall in self.walls())
        return rest[4].bBlockingHit

    def frame_of(self, *args):
        args[3].X, args[3].Y, args[3].Z = SHIFT.X, SHIFT.Y, SHIFT.Z
        return True

    def rules(self):
        text = source(PLANT)
        text = text[text.index("namespace ItoGardenPlant\n"):]
        for old, new in (("ABeanstalk Stalk, FVector& OutInput, float& OutGrowth, bool& bOutLeaf, bool& bOutExit)", "ABeanstalk Stalk)"),
                         ("if (Stalk.CanSpawnNewLeafPair(Left, Right))", "Left = Scales()[0];\n\t\t\tRight = Scales()[1];\n\t\t\tif (FMath::Max(Left, Right) > 0.f)"),
                         ("OutInput = FVector::ZeroVector", "OutInput = FVector(0.f, 0.f, 0.f)")):
            assert old in text, old
            text = text.replace(old, new)
        walk = lambda who: NS(IsGrounded=lambda: who.grounded, DownHit=NS(Actor=who.leaf))
        fmath = NS(Min=min, Max=max, Abs=abs, Clamp=lambda v, low, high: max(low, min(high, v)))
        scope = {"FMath": fmath, "int": int, "Scales": self.scales, "FHitResult": lambda: NS(bBlockingHit=False), "Cast": lambda _, thing: thing,
                 "Time": NS(GetRealTimeSeconds=lambda: self.now, GetGameTimeSeconds=lambda: self.now), "Game": NS(GetMay=lambda: self.may, GetCody=lambda: self.cody),
                 "System": NS(IsValid=lambda x: x is not None, SphereTraceSingle=self.sphere), "EDrawDebugTrace": NS(**{"None": 0}), "ETraceTypeQuery": NS(Visibility=0),
                 "ItoSolo": NS(IsCompanion=lambda p: self.companion and p is self.cody), "ItoCoopTask": NS(CanAct=lambda _: self.can_act, Confirm=lambda _, why: setattr(self, "confirmed", why)),
                 "ItoMechanisms": NS(FrameOf=self.frame_of, PlacedPath=lambda *_: ""), "FindObject": lambda *_: NS(bIsFinished=self.gate), "UHazeMovementComponent": NS(Get=walk),
                 "UItoGardenPlantState": NS(Get=lambda: self.state), **{name: subset.Text(value) for name, value in re.findall(r'const FString (\w+) = "([^"]*)";', text)},
                 "FirstPlaced": SOILS["BP_SubmersibleSoil_Beanstalk3"][0]}
        names = ["WayCount", "WayPoint", "Landing", "OnLanding", "LegFor", "NextIndex", "CanAdd", "LaysHere", "AheadOf", "AcceptsLeaf", "NeedsRebuild", "StepFor", "IsAskedToLeave", "Frame", "IsGateOpen", "LegOf",
                 "LeafUnder", "LeafIndex", "InThorns", "IsClear", "Heading", "ToNearestLeaf", "OperateStalk"]
        text = text.replace("EDrawDebugTrace::None", "EDrawDebugTrace::Off")
        scope["EDrawDebugTrace"] = NS(Off=0)
        found, self.space = subset.load(text, names, subset.Names("ItoGardenPlant", ENUMS), scope)
        self.rule = NS(**found)
        return found["OperateStalk"]

    def leaf(self):
        left, right = self.scales()
        if max(left, right) < 0.3:
            self.problems.append(f"a pair nobody can stand on at {self.behind(500).X:.0f}, {self.behind(500).Y:.0f}")
        pair = NS(ActorLocation=self.behind(500), solid=self.now + 1.0, scale=max(left, right))
        pairs = self.stalk.LeafPairCollection
        pairs.append(pair)
        self.spawned.append(pair)
        if len(pairs) > 3:
            self.drop(pairs.pop(0))
            self.stalk.LastLeafPairDistance = self.stalk.SplineLength - 500
        else:
            self.stalk.LastLeafPairDistance = self.stalk.SplineLength - 250

    def drop(self, pair):
        self.removed.append(pair)
        if pair in (self.may.leaf, self.may.goal):
            self.problems.append("the pair under May was taken away")

    def grow(self, turn, growth):
        step = 600 * DT * self.speed * growth
        if growth > 0:
            side = V(-self.heading.Y, self.heading.X, 0)
            self.heading = (self.heading + (self.heading + side * turn * abs(turn) - self.heading) * (2 * DT * self.speed)).GetSafeNormal()
            self.path.append(self.tip + self.heading * step)
            if any(inside(shape, self.tip.X, self.tip.Y) for shape in THORNS):
                self.problems.append(f"into the thorns at {self.tip.X:.0f}, {self.tip.Y:.0f}")
            if any(to_segment((self.tip.X, self.tip.Y), *wall) < 50 for wall in self.walls()):
                self.problems.append(f"into a wall at {self.tip.X:.0f}, {self.tip.Y:.0f}")
        elif growth < 0:
            while step < 0 and len(self.path) > 3:
                step += self.path[-1].Distance(self.path[-2])
                self.path.pop()
            self.heading = (self.path[-1] - self.path[-2]).GetSafeNormal()
            pairs = self.stalk.LeafPairCollection
            if pairs and self.tip.Distance(pairs[-1].ActorLocation) < 250:
                self.drop(pairs.pop())
                self.stalk.LastLeafPairDistance = 0.0 if not pairs else self.length() - self.tip.Distance(pairs[-1].ActorLocation)
            if self.stalk.CurrentState == SUBMERGING and len(self.path) <= 3:
                self.exited = True

    def cross(self):
        may = self.may
        if may.goal is not None:
            if self.now >= may.lands:
                may.grounded, may.ActorLocation = True, may.goal if isinstance(may.goal, subset.Vector) else may.goal.ActorLocation
                may.leaf, may.goal, may.stood = None if isinstance(may.goal, subset.Vector) else may.goal, None, self.now
            return
        if not self.walks or self.now - may.stood < 0.6 / self.speed:
            return
        pairs = self.stalk.LeafPairCollection
        index = pairs.index(may.leaf) if may.leaf in pairs else -1
        leg = self.rule.LegOf(self.soil, may)
        if leg < 0:
            return
        shore = self.rule.Landing(leg) + SHIFT
        reach = (shore - may.ActorLocation).Size2D() - {0: 1200, 1: 2000, 2: 850}[leg]
        if may.leaf is not None and index == len(pairs) - 1 and reach < 1100:
            may.goal = may.ActorLocation + (shore - may.ActorLocation).GetSafeNormal() * (reach + 150)
        else:
            far = 2700 if leg == 1 and index < 0 else 1100
            later = [p for p in pairs[index + 1:index + 2 if index >= 0 else None] if self.now > p.solid and p.ActorLocation.Distance(may.ActorLocation) < far]
            if not later:
                return
            may.goal = later[0]
        may.grounded, may.leaf, may.lands = False, None, self.now + 0.8

    def run(self, seconds, until=lambda world: False):
        for _ in range(int(seconds / DT)):
            self.refresh()
            if self.operate(self.cody, self.stalk):
                stick, growth = self.space["OutInput"], self.space["OutGrowth"]
                if self.space["bOutExit"] and self.stalk.CurrentState == ACTIVE:
                    self.stalk.CurrentState = SUBMERGING
                if self.space["bOutLeaf"] and self.stalk.HasEnoughDistanceToSpawnLeafPair():
                    self.leaf()
                self.grow(stick.X, growth)
            self.cross()
            self.now += DT
            if self.exited or until(self):
                return True
        return False

    def trace(self):
        place = lambda p: f"({p.X:.0f}, {p.Y:.0f})"
        return f"tip {place(self.tip)}, May {place(self.may.ActorLocation)}, leaf {self.state.MayLeaf}, step {self.state.Step}, {self.state.Why}, pairs {[place(p.ActorLocation) for p in self.stalk.LeafPairCollection]}, {self.problems[:4]}"


FIRST, SECOND = SOILS
HOOK = V(7121, 8257, 1900)


class BeanstalkTests(unittest.TestCase):
    def crosses(self, world, leg):
        self.assertTrue(world.run(150), world.trace())
        self.assertEqual(world.problems, [], world.trace())
        self.assertTrue(world.rule.OnLanding(leg, world.may.ActorLocation - SHIFT), world.trace())
        self.assertIn("landed off the leaves", world.confirmed)

    def test_first_trip_reaches_the_west_ledge_and_leaves_the_plant(self):
        for speed in (1.0, 2.0):
            self.crosses(Garden(FIRST, speed=speed), 0)

    def test_the_closed_gate_is_never_crossed(self):
        world = Garden(FIRST)
        self.crosses(world, 0)
        self.assertTrue(all(p.ActorLocation.Y < 7600 for p in world.spawned))
        self.assertEqual(world.rule.LegOf(world.soil, world.may), -1, "nothing more to grow until May opens the gate")

    def test_second_trip_goes_through_the_open_gate(self):
        for speed in (1.0, 2.0):
            self.crosses(Garden(FIRST, gate=True, may=HOOK, speed=speed), 1)

    def test_second_beanstalk_passes_the_root_tunnel(self):
        for speed in (1.0, 2.0):
            self.crosses(Garden(SECOND, gate=True, speed=speed), 2)

    def test_it_waits_with_its_pairs_while_may_stands_still(self):
        world = Garden(SECOND, gate=True)
        world.walks = False
        world.run(25)
        tip, count = world.tip, len(world.stalk.LeafPairCollection)
        self.assertGreaterEqual(count, 2, world.trace())
        world.run(10)
        self.assertLess(world.tip.Distance(tip), 5, world.trace())
        self.assertEqual(world.removed, [])

    def test_a_fall_brings_the_stalk_back_for_her(self):
        world = Garden(SECOND, gate=True)
        self.assertTrue(world.run(90, lambda w: w.may.leaf is not None and w.may.ActorLocation.X < 6600), world.trace())
        world.may.leaf, world.may.goal, world.may.grounded, world.may.ActorLocation = None, None, True, world.soil.ActorLocation
        self.crosses(world, 2)

    def test_a_switch_in_the_middle_keeps_the_stalk_and_goes_on(self):
        world = Garden(SECOND, gate=True, companion=False)
        world.grow(0.0, 0.0)
        for _ in range(60):
            world.grow(0.0, 1.0)
        world.refresh()
        world.leaf()
        before, pairs = world.length(), list(world.stalk.LeafPairCollection)
        self.assertFalse(world.operate(world.cody, world.stalk), "a human Cody keeps the original input")
        world.companion = True
        self.assertTrue(world.operate(world.cody, world.stalk))
        self.assertFalse(world.space["bOutExit"])
        self.assertEqual((world.length(), list(world.stalk.LeafPairCollection)), (before, pairs))
        self.crosses(world, 2)

    def test_the_command_waits_until_may_is_off_the_leaves(self):
        world = Garden(SECOND, gate=True)
        self.assertTrue(world.run(90, lambda w: w.may.leaf is not None), world.trace())
        world.walks, world.state.Leaving, world.state.LeaveAt = False, world.stalk, world.now
        world.operate(world.cody, world.stalk)
        self.assertFalse(world.space["bOutExit"])
        world.may.leaf, world.may.ActorLocation = None, world.soil.ActorLocation
        world.operate(world.cody, world.stalk)
        self.assertTrue(world.space["bOutExit"])

    def test_option_off_leaves_the_plant_to_the_player(self):
        world = Garden(FIRST)
        world.can_act = False
        self.assertFalse(world.operate(world.cody, world.stalk))


class LeafWalkTests(unittest.TestCase):
    def rules(self):
        text = source(WALK)
        return NS(**subset.load(text[text.index("namespace ItoLeafWalk\n"):], ["NextLeaf", "IsApart"], subset.Names("ItoLeafWalk", {}))[0])

    def test_she_takes_one_solid_leaf_at_a_time(self):
        rules, yes = self.rules(), [True, True, True]
        take = lambda held, far, usable: rules.NextLeaf(held, subset.Array(far), subset.Array(usable))
        self.assertEqual(take(-1, [500.0, 1200.0], [True, True]), 0)
        self.assertEqual(take(-1, [1500.0, 2300.0], [True, True]), -1, "no jump into the water")
        self.assertEqual(take(0, [0.0, 800.0, 1000.0], yes), 1)
        self.assertEqual(take(0, [0.0, 800.0, 700.0], [True, False, True]), -1, "a leaf still opening is waited for, never skipped")
        self.assertEqual(take(2, [2000.0, 900.0, 0.0], yes), -1, "never back")

    def test_she_stays_across_until_cody_joins(self):
        rules = self.rules()
        self.assertTrue(rules.IsApart(True, False, 5000.0))
        self.assertFalse(rules.IsApart(True, True, 5000.0))
        self.assertFalse(rules.IsApart(False, False, 5000.0))


class PlantOwnershipTests(unittest.TestCase):
    def test_a_plant_is_no_generic_hold_and_leaves_by_its_own_exit(self):
        held = body(source("ItoControl.as"), "UObject HeldMechanism(")
        self.assertLess(held.index("ItoGardenPlant::IsTransformed(Player)"), held.index("return Player.GetAttachParentActor();"))
        recall = body(source("ItoCompanionCapability.as"), "void StepRecall(")
        self.assertLess(recall.index("ItoGardenPlant::AskToLeave("), recall.index("ItoRecall::Released("))

    def test_the_persistent_map_is_no_section(self):
        text = source("ItoCompanionCapability.as")
        path = {"soil": "/Game/Maps/Garden/VegetablePatch/Garden_VegetablePatch_BP.X:PersistentLevel.A", "plant": "/Game/Maps/Main/Main_P.Main_P:PersistentLevel.BP_Beanstalk_C_2147469795"}
        scope = {"System": NS(GetPathName=lambda a: subset.Text(path[a]))}
        section = subset.load(text, ["SectionOf"], subset.Names("ItoCompanionTrail", {"ESearchDir::FromEnd": "'ESearchDir::FromEnd'"}), scope)[0]["SectionOf"]
        self.assertEqual(section("plant"), "")
        self.assertEqual(section("soil"), "/Game/Maps/Garden/VegetablePatch")

    def test_the_stalk_input_is_the_operators_only_for_a_companion(self):
        tick = patched(STALK + "BeanstalkPlayerInputCapability.as")
        self.assertIn("if (ItoSolo::IsCompanion(Player) && ItoGardenPlant::OperateStalk(", tick)
        self.assertLess(tick.index("OperateStalk("), tick.index("Beanstalk.UpdatePlayerInput(PlayerInput, MovementDirection"))


FMATH = NS(Min=min, Max=max, Abs=abs, Clamp=lambda v, low, high: max(low, min(high, v)))
ANY = NS(IsValid=lambda x: x is not None)
GARDEN = "Cake/LevelSpecific/Garden/"


def module(name, names, space, state, scope=None, edits=()):
    """Functions of one module on a shared state object; out parameters become globals of the returned scope."""
    text = source(name)
    for old, new in edits:
        assert old in text, old
        text = text.replace(old, new)
    text = text[text.index(f"namespace {space}\n"):]
    found, scoped = subset.load(text, names, subset.Names(space, {}), {
        "FMath": FMATH, "System": ANY, "int": int, "ItoLog": NS(Info=lambda *_: None), state[0]: NS(Get=lambda: state[1]), "Cast": lambda _, thing: thing, **(scope or {})})
    return NS(**found), scoped


class Pond:
    """The human's mount jumps from platform to platform; the companion's one is moved only by what the shipped trail asks for."""
    WALK, AIR, LIFT, FALL = 900.0, 1400.0, 1900.0, 3200.0

    def __init__(self, platforms):
        self.now, self.platforms = 50.0, platforms
        self.state = NS(Steps=subset.Array(), Route=subset.Array(), RouteOwner=None, RouteAt=-100.0, Under=None, bLeapt=False, GoalFloor=None, GoalAt=V(), GoalSeen=-100.0, SafeFloor=None, SafeHeight=0.0, WetAt=-1.0, WaitedAt=-1.0, Leader=None, LeaderAt=V(), GroundAt=V(), GroundFloor=None, GroundUp=V(0, 0, 1), bGround=False, bAir=False, bAhead=False,
                                   Safe=V(), SafeUp=V(0, 0, 1), bSafe=False, Falls=0, Nearest=-1.0, NearestAt=-100.0, LeapAt=-100.0, FellAt=-100.0, TickedAt=-100.0, Step="")
        self.trail, self.space = module(
            "ItoMountTrail.as", ["OnFloor", "FromFloor", "StepPlace", "MakeStep", "Add", "KeepSafe", "SafePlace", "IsSunk", "Clear", "Restart", "Record", "LeapsAhead", "StandsOn", "GoalDrift", "FollowTrail", "Lead", "IsLed", "LeadsTo", "EndLead",
                               "MoveSafe", "FirstStep", "DropStep", "StepsLeft", "IsFarBehind"], "ItoMountTrail", ("UItoMountTrailState", self.state),
            {"Time": NS(GetGameTimeSeconds=lambda: self.now), "FItoTrailStep": lambda: subset.Struct(bLeap=False, Gap=0.0, Rise=0.0)},
            [("FVector LeaderAt, FVector& OutWay, bool& bOutLeap, FVector& OutPlace, FVector& OutUp)", "FVector LeaderAt)")])
        self.leader, self.here, self.velocity, self.grounded = NS(), V(0, -400, 0), V(), True
        self.placed, self.leaps, self.wet = [], 0, 0

    def floor(self, at):
        return next((p for p in self.platforms if abs(at.X - p.at.X) < p.half and abs(at.Y - p.at.Y) < p.half), None)

    def record(self, at, grounded=True, deadly=False):
        self.trail.Record(self.leader, at, self.floor(at) if grounded else None, V(0, 0, 1), grounded, deadly, self.here)

    def step(self, human):
        deadly = self.grounded and self.floor(self.here) is None
        self.wet += deadly
        if self.trail.FollowTrail(self.here, V(0, 0, 1), self.velocity, self.grounded, deadly, human):
            self.here, self.velocity, self.grounded = self.space["OutPlace"], V(), True
            self.placed.append(self.state.Step)
        else:
            way = self.space["OutWay"]
            if self.grounded:
                self.velocity = way * self.WALK
                if self.space["bOutLeap"]:
                    self.leaps, self.grounded, self.velocity = self.leaps + 1, False, way * self.AIR + V(0, 0, self.LIFT)
            else:
                flat = self.velocity + way * (4000 * DT)
                flat.Z = 0
                flat = flat * min(1.0, self.AIR / max(flat.Size(), 1.0))
                self.velocity = V(flat.X, flat.Y, self.velocity.Z - self.FALL * DT)
            self.here = self.here + self.velocity * DT
            if not self.grounded and self.here.Z <= 0 and self.velocity.Z < 0:
                self.here, self.grounded = V(self.here.X, self.here.Y, 0), True
        for platform in self.platforms:
            platform.move(self)
        self.now += DT

    def human_path(self, stops):
        """Walks onto each stop; a gap is jumped in one second."""
        at = V()
        self.record(at)
        for stop in stops:
            while at.Dist2D(stop) > 60:
                way = (stop - at).GetSafeNormal()
                if self.floor(at + way * 60) is not None:
                    at = at + way * 30
                    self.record(at)
                else:
                    for _ in range(30):
                        at = at + (stop - at) * 0.2
                        self.record(at, grounded=False)
                        self.step(at)
                    at = stop
                    self.record(at)
                self.step(at)
        return at


def pad(x, y, half=500.0, move=lambda platform, pond: None):
    made = NS(at=V(x, y), half=half)
    made.WorldTransform = NS(TransformPosition=lambda p: p + made.at, InverseTransformPosition=lambda p: p - made.at)
    made.move = lambda pond: move(made, pond)
    return made


class MountTrailTests(unittest.TestCase):
    ROUTE = [(0, 0), (1500, 0), (3000, 300), (4400, -300)]

    def arrives(self, pond, human, seconds=20):
        for _ in range(int(seconds / DT)):
            pond.record(human)
            pond.step(human)
            if pond.here.Distance(human) < 450 and pond.grounded:
                return True
        return False

    def test_the_mount_makes_the_jumps_of_the_human_itself(self):
        pond = Pond([pad(*p) for p in self.ROUTE])
        human = pond.human_path([V(*p) for p in self.ROUTE[1:]])
        self.assertTrue(self.arrives(pond, human), (pond.here.X, pond.here.Y, pond.state.Step))
        self.assertEqual((pond.placed, pond.wet, pond.leaps), ([], 0, 3))

    def test_it_waits_for_a_platform_that_moved_away(self):
        far = [True]
        pond = Pond([pad(0, 0), pad(3600, 0, move=lambda platform, pond: setattr(platform, "at", V(3600 if far[0] else 1500, 0)))])
        pond.here = V(100, 0)
        pond.state.Leader, pond.state.TickedAt = pond.leader, pond.now
        pond.state.Steps.append(subset.Struct(Floor=pond.platforms[1], Local=V(), Up=V(0, 0, 1), bLeap=True, Gap=1500.0, Rise=0.0))
        for _ in range(int(5 / DT)):
            pond.step(pond.platforms[1].at)
        self.assertEqual((pond.state.Step, pond.leaps, pond.wet), ("Waiting for the platform", 0, 0))
        far[0] = False
        for _ in range(int(4 / DT)):
            pond.step(pond.platforms[1].at)
        self.assertGreater(pond.here.X, 1000)
        self.assertEqual((pond.placed, pond.wet), ([], 0))

    def test_failed_jumps_go_back_to_the_last_safe_place_before_any_placing(self):
        pond = Pond([pad(*p) for p in self.ROUTE[:2]])
        pond.state.bSafe, pond.state.Safe = True, V(100, 0, 0)
        for fall, place in ((1, (100, 0)), (2, (100, 0)), (3, (1500, 0))):
            pond.state.Steps[:] = [subset.Struct(Floor=None, Local=V(1500, 0), Up=V(0, 0, 1), bLeap=True, Gap=1500.0, Rise=0.0)]
            pond.now += 2
            self.assertTrue(pond.trail.FollowTrail(V(800, 0), V(0, 0, 1), V(), True, True, V(1500, 0)))
            at = pond.space["OutPlace"]
            self.assertEqual((at.X, at.Y), place, f"fall {fall}")

    def test_a_switch_starts_the_trail_of_the_new_rider(self):
        pond = Pond([pad(0, 0, 0, 2000)])
        pond.record(V(0, 0, 0))
        pond.record(V(600, 0, 0))
        self.assertGreater(pond.trail.StepsLeft(), 1)
        pond.leader, pond.here = NS(id=2), V(600, 0, 0)
        pond.record(V(0, -400, 0))
        self.assertEqual(pond.trail.StepsLeft(), 1, "nothing of the way the other mount already rode is left")

    def test_a_respawn_of_the_human_never_pulls_the_companion_back(self):
        pond = Pond([pad(*p) for p in self.ROUTE])
        human = pond.human_path([V(*p) for p in self.ROUTE[1:]])
        self.assertTrue(self.arrives(pond, human))
        ahead = pond.here
        for _ in range(int(5 / DT)):
            pond.record(V())
            pond.step(V())
        self.assertLess(pond.here.Distance(ahead), 60)
        self.assertEqual(pond.state.Step, "Waiting ahead for the human")


class SapWallTests(unittest.TestCase):
    """The texture of the wall laid flat: 20000 long, 8000 high; May's water opens strips that flow back."""

    def wall(self):
        self.now, self.washed = 10.0, {}
        curve = NS(ActorLocation=V(26872, -50020, 8146), TextureLocationToWorldLocation=lambda t: V(14000 + t.X * 20000, -57000, 4000 + t.Y * 8000),
                   WorldLocationToTextureLocation=lambda p: V(min(1, max(0, (p.X - 14000) / 20000)), min(1, max(0, (p.Z - 4000) / 8000)), min(1, abs(p.Y + 57000) / 500)))
        wall = NS(CurveSystem=curve, WaterImpact="water", CanStandOn=lambda p: self.now - self.washed.get(int((p.X - 14000) / 1000), -99) < 4)
        state = NS(Wall=wall, ScanAt=1e9, Stage=0, Goal=V(), Nearest=-1.0, NearestAt=-100.0, WashAt=-100.0, WashStep=0, bWashing=False, Step="")
        self.aimed = []
        rules, space = module(
            "ItoSapWall.as", ["MayPlace", "CodyPlace", "Find", "IsOnWall", "NextWashed", "CrossSap", "IsNearWall", "StopWash", "Wash", "IsSap"], "ItoSapWall", ("UItoSapWallState", state),
            {"Time": NS(GetGameTimeSeconds=lambda: self.now, GetRealTimeSeconds=lambda: self.now), "ItoGardenAim": NS(Aim=lambda *a: self.aimed.append(a[2]), Lower=lambda: None),
             "EItoGardenTool": NS(Hose=1), "ActionNames": NS(WeaponAim=1, WeaponFire=2), "EHazeActionState": NS(Active=1, Inactive=0)},
            [("FVector Up, FVector MayAt, FVector& OutWay, bool& bOutPlace, FVector& OutPlace)", "FVector Up, FVector MayAt)"),
             ("bool NextWashed(ACleanableSurface Wall, FVector Here, FVector& OutPlace)", "bool NextWashed(ACleanableSurface Wall, FVector Here)"),
             ("			if (!NextWashed(Wall, Here, State.Goal))\n", "			const bool bNext = NextWashed(Wall, Here);\n			if (bNext)\n				State.Goal = Washed();\n			if (!bNext)\n")])
        space["Washed"] = lambda: space["OutPlace"]
        return rules, space, state, wall, NS(SetCapabilityActionState=lambda *_: None)

    def test_cody_waits_for_the_water_and_crosses_to_the_far_end(self):
        rules, space, state, wall, _ = self.wall()
        may = rules.MayPlace(wall.CurveSystem.ActorLocation)
        here, waited = V(14100, -57000, 5600), False
        for tick in range(int(120 / DT)):
            if tick > 10 / DT:
                for strip in range(-1, 3):
                    self.washed[int((here.X - 14000) / 1000) + strip] = self.now
            self.assertTrue(rules.CrossSap(here, V(0, 0, 1), may))
            waited = waited or state.Step == "Waiting for May's water on the wall"
            self.assertFalse(space["bOutPlace"], state.Step)
            if state.Stage == 2 and tick < 10 / DT:
                self.assertEqual(space["OutWay"].Size(), 0, "no step onto sap")
            here = here + space["OutWay"] * (900 * DT)
            if state.Stage == 3:
                break
            self.now += DT
        self.assertTrue(waited)
        self.assertEqual(state.Stage, 3, state.Step)

    def test_may_washes_around_and_ahead_of_cody(self):
        rules, _, state, _, may = self.wall()
        cody = V(18000, -57000, 5600)
        for _ in range(90):
            self.assertTrue(rules.Wash(may, V(18000, -53500, 5600), cody))
            self.now += DT
        ahead = [p.X - cody.X for p in self.aimed]
        self.assertLess(min(ahead), 100)
        self.assertGreater(max(ahead), 2000)
        self.assertFalse(rules.Wash(may, V(18000, -50000, 5600), V(18000, -49000, 5600)), "nobody on the wall: the hose goes down")
        self.assertFalse(state.bWashing)


class FountainTests(unittest.TestCase):
    CROWN = V(11765, 30274, 20261)
    PLATES = [(6172, 24750, 15424), (10400, 22993, 16094), (14714, 24693, 16654), (16415, 29108, 17249), (14607, 33262, 17744), (10405, 35045, 18143), (6277, 33215, 18790)]
    HOLES = [(7770, 26349, 15775), (10413, 25255, 15875), (13055, 26349, 15975), (14150, 28992, 16075), (13055, 31635, 16175), (10413, 32730, 16275), (7770, 31635, 16375)]

    def fountain(self):
        self.now = 100.0
        actors = lambda places: subset.Array(NS(ActorLocation=V(*p), up=0.0, may=True, bBeeingHitByWater=False) for p in places)
        state = NS(Crown=NS(ActorLocation=self.CROWN, Completed=False), Door=None, Holes=actors(self.HOLES[::-1]), Plates=actors(self.PLATES[::2] + self.PLATES[1::2]),
                              Elevator=None, ScanAt=1e9, bCrossing=False, Under=-1, UnderAt=-100.0, bAloft=False, SplitAt=-100.0)
        rules, space = module(
            "ItoFountain.as", ["SortedByHeight", "Find", "Middle", "IsOnCrown", "IsInside", "InsidePlace", "PipePlace", "WaterPart", "PlateTop", "HeightOf", "PlateUnder", "CanWater", "IsNextHole", "NextPlate", "WaitsOnCrown"],
            "ItoFountain", ("UItoFountainState", state),
            {"Time": NS(GetRealTimeSeconds=lambda: 1.0, GetGameTimeSeconds=lambda: self.now), "Game": NS(GetMay=lambda: "may"),
             "UWaterHoseImpactComponent": NS(Get=lambda hole: NS(PlayerCanValidate=lambda _: hole.may)),
             "USceneComponent": NS(Get=lambda plate, _: NS(WorldLocation=plate.ActorLocation + V(0, 0, plate.up)))},
            [("FVector MayAt, FVector& OutPlace, bool& bOutReady)", "FVector MayAt)")])
        rules.SortedByHeight(state.Holes)
        rules.SortedByHeight(state.Plates)
        return rules, space, state

    def test_each_hole_belongs_to_the_plate_beside_it(self):
        _, _, state = self.fountain()
        for hole, plate in zip(state.Holes, state.Plates):
            self.assertIs(min(state.Plates, key=lambda p: p.ActorLocation.Dist2D(hole.ActorLocation)), plate)

    def test_may_waters_the_hole_ahead_of_the_frog_then_the_one_under_it(self):
        rules, _, state = self.fountain()
        wanted = lambda at: [i for i, hole in enumerate(state.Holes) if rules.IsNextHole(hole, at)]
        self.assertEqual(wanted(V(4000, 27500, 15000)), [0])
        state.Plates[2].up = 650
        self.assertEqual(wanted(state.Plates[2].ActorLocation), [3])
        self.assertEqual(wanted(state.Plates[4].ActorLocation), [3], "a plate still down carries nobody: the jump goes on")
        self.now += 3.1
        self.assertEqual(wanted(state.Plates[4].ActorLocation), [0])
        state.Holes[1].may, state.Plates[0].up, state.Plates[6].up = False, 650, 650
        self.assertEqual(wanted(state.Plates[0].ActorLocation), [0], "the second plate rises by itself")
        self.assertEqual(wanted(state.Plates[6].ActorLocation), [6], "the crown follows")
        self.assertEqual(wanted(V(10410, 28990, 20300)), [], "on top nothing is left to water")

    def test_codys_frog_goes_only_to_a_raised_plate_and_up_to_the_crown(self):
        rules, space, state = self.fountain()
        frog, may = V(4000, 27500, 15000), rules.InsidePlace()
        self.assertFalse(rules.NextPlate(frog, V(4000, 29000, 15300)), "May is still outside")
        for index, plate in enumerate(state.Plates):
            self.assertTrue(rules.NextPlate(frog, may))
            self.assertFalse(space["bOutReady"])
            plate.up = 400.0
            self.assertTrue(rules.NextPlate(frog, may))
            self.assertFalse(space["bOutReady"], "on its way up")
            plate.up = 650.0
            self.assertTrue(rules.NextPlate(frog, may))
            self.assertTrue(space["bOutReady"])
            self.assertEqual(space["OutPlace"].Z, plate.ActorLocation.Z + 650, "the goal is the raised top")
            frog = plate.ActorLocation
        self.assertTrue(rules.NextPlate(frog, may))
        top = space["OutPlace"]
        self.assertTrue(rules.IsOnCrown(top))
        self.assertFalse(rules.NextPlate(top, may))
        self.assertTrue(rules.WaitsOnCrown(top, may))
        self.assertFalse(rules.WaitsOnCrown(top, V(10400, 29500, 20300)))

    def test_the_pipe_leads_from_the_door_to_the_ring(self):
        rules, _, _ = self.fountain()
        here = V(5100, 29025, 15300)
        for _ in range(3):
            here = rules.PipePlace(here)
        self.assertTrue(rules.IsInside(here))


class ProgressTests(unittest.TestCase):
    """Checkpoints whose level script waits until May and Cody have both entered the trigger."""
    WALKED = {"Garden_VegetablePatch_BP": ["PlayerTrigger_5", "BeanStalkProgressTrigger", "BurrowerProgressTrigger", "GreenhouseWindowProgressTrigger"],
              "Garden_Shrubbery_BP": ["ProgressTriggerEnterlog", "ProgressTriggerSprinkler"], "Garden_FrogPond_FountainPuzzle_BP": ["GreenHouseWindowProgressTrigger"]}
    RIDDEN = ["LilypadProgressTrigger_3", "ScaleProgressTrigger", "SinkingPlatformsProgressTrigger", "FroggerProgressTrigger", "FishFountainProgressTrigger", "MainFountainProgressTrigger",
              "TopMainFountainProgressTrigger"]

    def counted(self, script, name, level, *args, human=True, adapt=True):
        text = patched("Peanuts/Triggers/" + script).replace("private ", "")
        found, _ = subset.load(text, ["ItoCountsForBoth"], subset.Names("Own", {}), {
            "Name": NS(ToString=lambda: subset.Text(name)), "this": None, "System": NS(GetPathName=lambda _: subset.Text("/Game/Maps/Garden/X/" + level + "." + name)),
            "ItoSolo": NS(IsHuman=lambda _: human, ShouldAdapt=lambda *_: adapt), "ItoLog": NS(Info=lambda *_: None, Describe=lambda _: "trigger")})
        return found["ItoCountsForBoth"](*args)

    def test_every_progress_point_on_foot_counts_the_human_for_both(self):
        for level, names in self.WALKED.items():
            for name in names:
                self.assertTrue(self.counted("PlayerTrigger.as", name, level, None), name)
                self.assertFalse(self.counted("PlayerTrigger.as", name, level, None, human=False), name)
                self.assertFalse(self.counted("PlayerTrigger.as", name, level, None, adapt=False), name)
        self.assertFalse(self.counted("PlayerTrigger.as", "PlayerTrigger_5", "Garden_Shrubbery_BP", None), "the common name means something else elsewhere")
        self.assertFalse(self.counted("PlayerTrigger.as", "ProgressTriggerSpinningLog", "Garden_Shrubbery_BP", None))

    def test_the_frog_pond_counts_the_human_on_foot_or_on_a_frog_only(self):
        frog, other = NS(id="human frog"), NS(id="companion frog")
        human = NS(GetAttachParentActor=lambda: frog)
        for name in self.RIDDEN:
            self.assertTrue(self.counted("ActorTrigger.as", name, "Garden_FrogPond_BP", frog, human), name)
            self.assertTrue(self.counted("ActorTrigger.as", name, "Garden_FrogPond_BP", human, human), name)
            self.assertFalse(self.counted("ActorTrigger.as", name, "Garden_FrogPond_BP", other, human), "the companion's frog alone moves no checkpoint")
            self.assertFalse(self.counted("ActorTrigger.as", name, "Garden_FrogPond_BP", frog, human, adapt=False), "co-op")
        self.assertFalse(self.counted("ActorTrigger.as", "ActorTriggerFrogDismountCustom", "Garden_FrogPond_BP", frog, human))

    def test_the_list_matches_the_level_scripts(self):
        """Read from the installed game: each listed trigger exists with its handler."""
        if not REAL_GAME.is_dir():
            self.skipTest("game not installed")
        sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))
        import ue_assets
        paks = sorted((REAL_GAME / "Nuts/Content/Paks").glob("*.pak"))
        folders = {"Garden_VegetablePatch_BP": "VegetablePatch", "Garden_Shrubbery_BP": "Shrubbery", "Garden_FrogPond_FountainPuzzle_BP": "FrogPond", "Garden_FrogPond_BP": "FrogPond"}
        for level, names in {**self.WALKED, "Garden_FrogPond_BP": self.RIDDEN}.items():
            header, exports = ue_assets.read_asset(paks, f"Nuts/Content/Maps/Garden/{folders[level]}/{level}.umap")
            known = [item["name"] for item in ue_assets.Package(header, exports).exports]
            for name in names:
                self.assertTrue(any(k.startswith(f"BndEvt__{name}_K2Node") for k in known), name)


PAST = 11300.0


class FishPadTests(unittest.TestCase):
    """The placed plates with the Blueprint's own timing: pressed, 1.2 s later the next plate is washed in 1 s; let go, 1.2 s later it silts up in 6 s."""
    PADS = [(-12204, 11478), (-8966, 18488), (-16336, 13195), (-12983, 20428), (-20493, 15043), (-17313, 22438)]
    SHIFT = V(0, 0, -50000)

    def pond(self):
        self.now, self.finished, self.mud = 100.0, False, [0.0] + [1.0] * 5
        self.washes, self.due = [False] * 6, [None] * 6
        pads = subset.Array(NS(ActorLocation=V(x, y, 7685) + self.SHIFT) for x, y in (self.PADS[i] for i in (4, 1, 3, 0, 5, 2)))
        state = NS(Pads=pads, ScanAt=1e9, HumanPad=-1, HumanLane=1, bHumanPast=False, bDone=False, DoneAt=-100.0, BlockedAt=-1.0, RanAt=-100.0, Goal=V(), Standing=-1, Target=-1, Confirmed=-1, Step="")
        self.down = [False] * 6
        rules, space = module("ItoFishPads.as", ["Offset", "Along", "Across", "Entry", "Exit", "SortPads", "Find", "PadUnder", "Runs", "UpdateDone", "NotePressed", "HopToPad", "Next"],
            "ItoFishPads", ("UItoFishPadsState", state),
            {"Time": NS(GetRealTimeSeconds=lambda: self.now, GetGameTimeSeconds=lambda: self.now), "IsClean": lambda pad: self.mud[pad] < 0.7, "IsPressed": lambda pad: self.down[pad]},
            [("FVector Return, bool& bOutLeap, bool& bOutPlace)", "FVector Return)"), ("bool Next(FVector Here, bool& bOutLeap, bool& bOutPlace)", "bool Next(FVector Here)"),
             (", bOutLeap, bOutPlace);", ");")])
        rules.SortPads(state.Pads)
        return rules, space, state

    def wash(self, pressed):
        self.down = list(pressed)
        for pad in range(6):
            on = pressed[pad] or self.finished
            if on != self.washes[pad] and self.due[pad] is None:
                self.due[pad] = self.now + 1.2
            elif on == self.washes[pad]:
                self.due[pad] = None
            if self.due[pad] is not None and self.now >= self.due[pad]:
                self.washes[pad], self.due[pad] = on, None
            if pad < 5:
                step = -DT if self.washes[pad] else DT / 6
                self.mud[pad + 1] = min(1.0, max(0.0, self.mud[pad + 1] + step))
        self.finished = self.finished or pressed[5]

    def ride(self, lane, seconds=90, spoil=None, switch_on=None):
        """Both frogs fly 1.6 s a jump. The human keeps to one row and jumps once the next plate is clean; spoil(t, human) may put it back."""
        rules, space, state = self.pond()
        place = lambda pad: V(*self.PADS[pad], 7685) + self.SHIFT
        human, frog = rules.Entry(lane) + V(50, 80), rules.Entry(lane) + V(600, 300)
        flights, leaps, placed, wet, switched = {}, [], 0, 0, False
        start = self.now
        while self.now - start < seconds:
            for who in list(flights):
                at, until = flights[who]
                if self.now >= until:
                    del flights[who]
                    human, frog = (at, frog) if who == "human" else (human, at)
                    pad = rules.PadUnder(at)
                    if pad >= 0 and self.mud[pad] >= 0.7:
                        wet += who == "frog"
                        human = rules.Entry(lane) if who == "human" else human
            on = [False] * 6
            for who, at in (("human", human), ("frog", frog)):
                if who not in flights and rules.PadUnder(at) >= 0:
                    on[rules.PadUnder(at)] = True
            self.wash(on)
            if spoil and "human" not in flights:
                human = spoil(self.now - start, human, rules) or human
            if switch_on is not None and not switched and not flights and rules.PadUnder(human) == switch_on:
                human, frog, lane, switched = frog, human, 1 - lane, True
            if "human" not in flights and self.now - start > 1:
                pad = rules.PadUnder(human)
                if rules.Along(human) < PAST:
                    ahead = pad + 2 if pad >= 0 else lane
                    if ahead > 5:
                        if self.finished or pad == 5:
                            flights["human"] = (rules.Exit(lane), self.now + 1.6)
                    elif self.mud[ahead] < 0.5:
                        flights["human"] = (place(ahead), self.now + 1.6)
            if rules.Runs(human, "human" not in flights, frog) and "frog" not in flights:
                go = rules.Next(frog)
                if space["bOutPlace"]:
                    placed, frog = placed + 1, state.Goal
                elif go and space["bOutLeap"]:
                    self.assertLess(frog.Dist2D(state.Goal), 4800, "no jump longer than the original ones")
                    leaps.append(rules.PadUnder(state.Goal))
                    flights["frog"] = (state.Goal, self.now + 1.6)
                elif go:
                    way = state.Goal - frog
                    frog = frog + way.GetSafeNormal() * min(way.Size(), 800 * DT)
            if min(rules.Along(human), rules.Along(frog)) > PAST and not flights:
                break
            self.now += DT
        return NS(rules=rules, state=state, human=human, frog=frog, leaps=leaps, placed=placed, wet=wet, switched=switched, time=self.now - start)

    def test_the_plates_are_kept_in_the_order_they_wash_each_other(self):
        _, _, state = self.pond()
        self.assertEqual([(p.ActorLocation.X, p.ActorLocation.Y) for p in state.Pads], self.PADS)

    def test_the_companion_takes_the_other_row_and_both_reach_the_far_shore(self):
        for lane, want in ((1, [0, 2, 4, -1]), (0, [1, 3, 5, -1])):
            run = self.ride(lane)
            self.assertGreater(run.rules.Along(run.human), PAST, run.state.Step)
            self.assertGreater(run.rules.Along(run.frog), PAST, run.state.Step)
            self.assertEqual((run.leaps, run.placed, run.wet), (want, 0, 0))
            self.assertLess(run.time, 60)

    def test_following_the_human_alone_never_gets_across(self):
        rules, _, _ = self.pond()
        for _ in range(int(60 / DT)):
            self.wash([True] + [False] * 5)
            self.now += DT
        self.assertLess(self.mud[1], 0.7)
        self.assertEqual(self.mud[2], 1.0, "two frogs on one plate never wash the second plate of their own row")

    def test_after_a_fall_the_companion_comes_back_for_the_human(self):
        for lane in (0, 1):
            fallen = []
            def fall(_, human, rules):
                if not fallen and rules.PadUnder(human) == lane + 2:
                    fallen.append(1)
                    return rules.Entry(lane)
            run = self.ride(lane, 120, fall)
            self.assertTrue(fallen)
            self.assertGreater(run.rules.Along(run.human), PAST, (lane, run.state.Step, run.leaps))
            self.assertGreater(run.rules.Along(run.frog), PAST, run.state.Step)

    def test_a_switch_between_the_plates_swaps_the_rows_and_goes_on(self):
        for lane in (0, 1):
            run = self.ride(lane, 120, switch_on=lane + 2)
            self.assertTrue(run.switched)
            self.assertGreater(run.rules.Along(run.human), PAST, (lane, run.state.Step, run.leaps))
            self.assertGreater(run.rules.Along(run.frog), PAST, (lane, run.state.Step, run.leaps))
            self.assertEqual((run.placed, run.wet), (0, 0))

    def test_the_human_may_change_the_row_on_the_shore(self):
        rules, space, state = self.pond()
        self.assertTrue(rules.Runs(rules.Entry(1), True, rules.Entry(0)))
        self.assertTrue(rules.Next(rules.Entry(0)))
        self.assertEqual(rules.PadUnder(state.Goal), 0)
        near = V(*self.PADS[0], 7685) + self.SHIFT
        rules.Runs(rules.Entry(0), True, near)
        self.assertTrue(rules.Next(near))
        self.assertTrue(space["bOutLeap"])
        self.assertLess(state.Goal.Distance(rules.Entry(0)), 1)
        self.assertTrue(rules.Next(rules.Entry(0)))
        self.assertFalse(space["bOutLeap"], "it rides along the shore")
        self.assertLess(state.Goal.Distance(rules.Entry(1)), 1)

    def test_away_from_the_pond_the_trail_is_followed(self):
        rules, _, _ = self.pond()
        for at in (V(20000, 12000, 9000), V(-9000, -20000, 700), V(-12204, 11478, 7685)):
            shift = self.SHIFT if at.X > -12204 else V()
            self.assertFalse(rules.Runs(at + shift, True, rules.Entry(0)), at)


class FormTests(unittest.TestCase):
    """The plants without a fixed route."""

    def forms(self, names, scope, edits):
        self.now = 10.0
        self.state = NS(Step="", Goal=V(), bGoal=False, ScanAt=-100.0, Nearest=0.0, NearestAt=-100.0, Blocked=subset.Array(), BlockedAt=-100.0, Target=None, Ground=None,
                                   GroundAt=-100.0, JumpAt=-100.0, DashAt=-100.0, ReleaseAt=-100.0, AboveSince=-1.0, Side=1.0)
        self.confirmed = []
        return module("ItoGardenForms.as", names, "ItoGardenForms", ("UItoGardenFormState", self.state), {
            "Time": NS(GetGameTimeSeconds=lambda: self.now, GetRealTimeSeconds=lambda: self.now), "ItoSolo": NS(IsCompanion=lambda who: who.companion),
            "ItoCoopTask": NS(CanAct=lambda _: True, Drive=lambda *_: True, Confirm=lambda _, why: self.confirmed.append(str(why))), **scope}, edits)

    def test_the_seed_sprayer_plants_every_washed_place_and_never_the_goo(self):
        size = 12
        cells = [NS(Color=NS(B=1.0 if index % size >= 8 else 0.0), bHasBeenPainted=False) for index in range(size * size)]
        place = lambda index: V((index % size) * 100.0, (index // size) * 100.0)
        plane = NS(CPUSideData=cells, ArrayLocationToWorldLocation=place)
        soil = NS(GetRectArea=lambda _: list(range(size * size)), bHasBeenFullyPlanted=False)
        rules, space = self.forms(
            ["IsUnsown", "IsBlocked", "NextUnsown", "SteerSeeds"], {"USeedSprayerWitherSimulationContainerComponent": NS(Get=lambda _: NS(ActiveSoil=soil, ColorSystem=plane))},
            [("FVector From, FVector& OutPoint)\n	{\n		const TArray<int>& Cells", "FVector From)\n	{\n		const int Cells"),
             ("State.bGoal = NextUnsown(State, Colors.ColorSystem, Colors.ActiveSoil, Here, State.Goal);",
              "State.bGoal = NextUnsown(State, Colors.ColorSystem, Colors.ActiveSoil, Here);\n			if (State.bGoal)\n				State.Goal = Found();"),
             ("ASeedSprayerPlant Plant, FVector& OutInput)", "ASeedSprayerPlant Plant)")])
        space["Found"] = lambda: space["OutPoint"]
        space["KeepOnSoil"] = lambda *_: None
        plant, cody = NS(ActorLocation=V(50, 50)), NS(companion=True)
        for _ in range(int(90 / DT)):
            self.assertTrue(rules.SteerSeeds(cody, plant))
            plant.ActorLocation = plant.ActorLocation + space["OutInput"] * (800 * DT)
            for index, cell in enumerate(cells):
                if cell.Color.B < 1.0 and place(index).Dist2D(plant.ActorLocation) < 80:
                    cell.bHasBeenPainted = True
            self.now += DT
        self.assertEqual(sum(not c.bHasBeenPainted for c in cells), 4 * size, "only the goo is left")
        self.assertEqual(self.state.Step, "Waiting for washed soil")
        self.assertFalse(rules.SteerSeeds(NS(companion=False), plant), "a human Cody keeps the stick")

    def tomato(self, goo):
        floor = NS(PaintablePlane=NS(QueryData=lambda p: NS(Color=NS(B=1.0 if goo(p) else 0.0))), ActorLocation=V(0, 0, 0))
        target = NS(ActorLocation=V(5000, 0), alive=True)
        rules, space = self.forms(
            ["IsGoo", "IsCleanWay", "CleanWay", "NearestClean", "NearestGoo", "DriveTomato"],
            {"GooFloor": lambda: floor, "IsDashable": lambda t: t is not None, "NextDashTarget": lambda _: target if target.alive else None},
            [("ATomato Tomato, FVector& OutInput, bool& bOutJump, bool& bOutDash)", "ATomato Tomato)"),
             ("FVector From, FVector& OutPoint)\n	{\n		if (IsGoo", "FVector From)\n	{\n		if (IsGoo")])
        return rules, space, floor, target

    def test_the_tomato_rolls_around_goo_jumps_what_is_left_and_dashes(self):
        rules, space, _, target = self.tomato(lambda p: 1500 < p.X < 2400 and p.Y > -500 or 3700 < p.X < 4200)
        cody = NS(companion=True, OtherPlayer=NS(ActorLocation=V(0, 500)))
        tomato = NS(ActorLocation=V(), bFinishedSpawning=True, IsInputBlocked=lambda: False, bIsJumping=False)
        dirty, dashes, jumped, air = 0, 0, 0, 0.0
        for _ in range(int(30 / DT)):
            self.assertTrue(rules.DriveTomato(cody, tomato))
            tomato.ActorLocation = tomato.ActorLocation + space["OutInput"] * ((2600 if air > 0 else 900) * DT)
            if space["bOutJump"]:
                air, jumped = 0.7, jumped + 1
            air -= DT
            tomato.bIsJumping = air > 0
            dirty += 1500 < tomato.ActorLocation.X < 2400 and tomato.ActorLocation.Y > -500
            dashes += space["bOutDash"]
            if tomato.ActorLocation.X > 4800:
                break
            self.now += DT
        self.assertGreater(tomato.ActorLocation.X, 4800)
        self.assertGreater(dashes, 0)
        self.assertGreater(jumped, 0)
        self.assertEqual(dirty, 0)
        target.alive, self.state.Target, self.state.ScanAt, tomato.ActorLocation, tomato.bIsJumping = False, None, -100.0, V(0, 0), False
        rules.DriveTomato(cody, tomato)
        self.assertEqual((space["OutInput"].Size(), self.state.Step), (0.0, "Waiting for a target"))

    def test_may_finds_the_goo_around_cody_for_her_hose(self):
        rules, space, floor, _ = self.tomato(lambda p: p.X > 800)
        self.assertTrue(rules.NearestGoo(floor, V(0, 0, 900)))
        self.assertGreater(space["OutPoint"].X, 800)
        self.assertEqual(space["OutPoint"].Z, 0.0)
        self.assertFalse(rules.NearestGoo(floor, V(-5000, 0)))

    def test_the_mushroom_lets_go_in_the_super_bounce_window_and_leaves_once_may_is_up(self):
        move = NS(IsGrounded=lambda: self.grounded)
        rules, space = self.forms(["DriveBounce"], {"UHazeMovementComponent": NS(Get=lambda _: move)}, [("ABouncyPlant Plant, float& OutFire)", "ABouncyPlant Plant)")])
        left = []
        plant = NS(ActivatingSoil="soil", ActorLocation=V(), TimeLeftForSuperBounce=0.0, CanExitPlant=lambda: True, IsDeactivating=lambda: False, ExitPlant=lambda: left.append(self.now))
        may = NS(ActorLocation=V())
        cody, self.grounded = NS(companion=True, OtherPlayer=may), True
        rules.DriveBounce(cody, plant)
        self.assertEqual(space["OutFire"], 1.0)
        plant.TimeLeftForSuperBounce = 0.37
        rules.DriveBounce(cody, plant)
        self.assertEqual(space["OutFire"], 0.0)
        plant.TimeLeftForSuperBounce, may.ActorLocation, self.grounded = 0.0, V(0, 0, 4200), False
        self.now += 2
        rules.DriveBounce(cody, plant)
        self.assertEqual(left, [], "never while she is in the air")
        self.grounded = True
        for _ in range(40):
            rules.DriveBounce(cody, plant)
            self.now += DT
        self.assertTrue(left)


class GardenJobTests(unittest.TestCase):
    """What the companion picks up, with the shipped rules of the capability."""

    def rules(self, names, **scope):
        fountain = NS(IsHole=lambda a: getattr(a, "hole", False), Find=lambda _: True, IsInside=lambda p: p.X < 100, IsOnCrown=lambda p: p.Z > 19000, IsNextHole=lambda a, at: a.next)
        cast = lambda kind, thing: thing if getattr(thing, "kind", "") == kind else None
        found, space = subset.load(source("ItoGarden.as"), names, subset.Names("Own", {}),
                                   {"FMath": FMATH, "System": ANY, "Cast": cast, "ItoFountain": fountain, "Player": NS(ActorLocation=V()), **scope})
        return NS(**found), space

    def test_water_goes_to_the_next_hole_and_to_flowers_above_the_climber(self):
        mounted = [False]
        rules, space = self.rules(["IsWaterJob"], NeedsWater=lambda comp: comp.dry, HumanLocation=lambda human: human.at, IsMounted=lambda: mounted[0],
                                  bClimbed=False, IsEndless=lambda actor: getattr(actor, "endless", False))
        target = lambda x, z=0.0, **more: NS(PlayerCanValidate=lambda _: True, dry=True, Owner=NS(GetActorLocation=lambda: V(x, 0, z), IsActorBeingDestroyed=lambda: False, **more))
        cody = NS(at=V())
        self.assertTrue(rules.IsWaterJob(target(2000), cody))
        self.assertFalse(rules.IsWaterJob(target(3000), cody))
        self.assertFalse(rules.IsWaterJob(target(1000, 5500), cody), "not from the ground")
        space["Player"].ActorLocation = V(0, 0, 4200)
        self.assertTrue(rules.IsWaterJob(target(1000, 5500), cody), "she stands on the ledge by the trellis")
        space["bClimbed"] = True
        self.assertFalse(rules.IsWaterJob(target(1000, 1300, endless=True), cody), "the climb is over: she comes to the human")
        self.assertTrue(rules.IsWaterJob(target(1000, 1300), cody), "a flower that fills up is still watered")
        self.assertTrue(rules.IsWaterJob(target(1000, 0, endless=True), cody), "a flower beside him still serves him")
        space["bClimbed"] = False
        mounted[0] = True
        self.assertTrue(rules.IsWaterJob(target(3500), cody), "from the spider")
        self.assertTrue(rules.IsWaterJob(target(3000, hole=True, next=True), cody))
        self.assertFalse(rules.IsWaterJob(target(3000, hole=True, next=False), cody))
        space["Player"].ActorLocation = V(500)
        self.assertFalse(rules.IsWaterJob(target(3000, hole=True, next=True), cody), "not through the wall of the fountain")

    def test_a_spider_ride_pauses_no_garden_job_and_every_other_task_does(self):
        assist = NS(IsBusy=lambda: True, CurrentFamily=lambda: subset.Text(self.family), IsAssistWindowOpen=lambda: False, IsAssistTask=lambda: False)
        rules, _ = self.rules(["IsMounted", "IsHeldBack"], ItoAssist=assist, Game=NS(IsInLoadingScreen=lambda: False), ItoConfig=NS(IsOn=lambda _: self.on, AutoCompanion=0),
                              ItoCoop=NS(IsAvailable=lambda _: True), IsHolding=lambda: False)
        self.on = True
        for self.family, held in (("SpiderRide", False), ("GardenAbilityVine", False), ("FrogRide", True), ("MagnetAnchor", True)):
            self.assertEqual(rules.IsHeldBack(None), held, self.family)
        self.on, self.family = False, "SpiderRide"
        self.assertTrue(rules.IsHeldBack(None), "Automatic Companion off")

    def test_the_wheel_and_the_crown_are_whipped_from_far_away(self):
        rules, space = self.rules(["ReachOfVine"], IsMounted=lambda: False)
        self.assertLess(V(18827, -49802, 7516).Distance(V(25353, -54761, 8189)), rules.ReachOfVine(NS(kind="AWhippableSapWheelActor")))
        crown = NS(kind="AFrogPondMainFountainWhippable")
        self.assertEqual(rules.ReachOfVine(crown), 1500.0)
        space["Player"].ActorLocation = V(10400, 29000, 20300)
        self.assertLess(V(9131, 27856, 15645).Distance(FountainTests.CROWN), rules.ReachOfVine(crown))

    def test_the_blueprint_only_mechanisms_of_the_chapter_are_known(self):
        text = source("ItoGarden.as")
        self.assertIn('Contains("RootBulb")', body(text, "void ScanRootBulbs("))
        self.assertIn("UItoFountainState::Get().Door", body(text, "void ScanTargets("))
        self.assertIn("ItoFountain::IsHole(Target)", body(text, "bool NeedsWater("))
        for family in ("GardenAbilitySeeds", "GardenAbilityBounce"):
            self.assertIn(family, body(text, "FString PlantFamily("))


class FlightTests(unittest.TestCase):
    def test_the_dandelion_goals_follow_the_soil_through_any_level_offset(self):
        text = patched(GARDEN + "ControllablePlants/Dandelion/Dandelion.as")
        for soil, landing in ((V(20207, -24724, 2220), V(16312, -19812, 3961)), (V(-2424, 8734, -6562), V(7376, 7190, -6589))):
            for shift in (-50000, 0, 50000):
                found, _ = subset.load(text, ["ItoPadsAhead", "ItoLanding"], subset.Names("Own", {}), {"ActivatingSoil": NS(ActorLocation=soil + V(0, 0, shift))})
                self.assertLess(found["ItoLanding"]().Distance(landing + V(0, 0, shift)), 1.0)


class MinigameTests(unittest.TestCase):
    def test_the_companion_swings_and_jumps_before_the_timer(self):
        text = patched(GARDEN + "MiniGames/Swings/GardenSwingPlayerSwingingCapability.as")
        clock, swing = [3.0], NS(Angle=0.0, CurrentAngle=10.0)
        player = NS(GetActualVelocity=lambda: V(1 if math.cos(clock[0] * 1.35) > 0 else -1))
        found, space = subset.load(text, ["ItoRises", "ItoJumps"], subset.Names("Own", {}), {
            "FMath": NS(Cos=math.cos), "System": NS(GetGameTimeInSeconds=lambda: clock[0]), "Player": player, "PlayerSwing": swing, "Swings": NS(ActorForwardVector=V(1)),
            "ItoSolo": NS(IsCompanion=lambda _: self.companion), "ActiveDuration": 0.0})
        self.companion, start, target, before = True, clock[0], 10.0, math.sin(clock[0] * 1.35)
        while not found["ItoJumps"]() and clock[0] - start < 20:
            clock[0] += DT
            space["ActiveDuration"] = clock[0] - start
            sine = math.sin(clock[0] * 1.35)
            force = (1 if found["ItoRises"]() else -1) * (-1 if sine < before else 1)
            target = max(10.0, min(60.0, target + force * DT * 12))
            swing.CurrentAngle += (target - swing.CurrentAngle) * DT
            swing.Angle, before = sine * swing.CurrentAngle, sine
        self.assertLess(clock[0] - start, 18)
        self.assertGreater(swing.CurrentAngle, 30, "the pumping builds the swing up")
        self.companion = False
        self.assertFalse(found["ItoJumps"](), "the human jumps with the button only")


class MountPatchTests(unittest.TestCase):
    def test_option_off_and_a_recall_stop_the_mounts_before_anything_moves(self):
        ride = patched("Cake/LevelSpecific/Garden/JumpingFrog/JumpingFrog.as")
        pair, alone = body(ride, "void ItoPairRide()"), body(ride, "void ItoRideAlone()")
        self.assertLess(pair.index('ItoCoop::CanDrive(Rider, this, "FrogRide")'), pair.index("ItoFishPads::Runs("))
        self.assertLess(pair.index("ItoCoopTask::Drive(ItoPartner"), pair.index("ItoPartner.ItoCrossPads()"))
        self.assertLess(alone.index("ItoCoopTask::Drive(this"), alone.index("ItoMountTrail::Lead("))
        self.assertIn('ItoCoop::CanDrive(Rider, this, "FrogRide")', body(ride, "void ItoCallRider()"))

    def test_the_mounts_move_through_their_original_input(self):
        ride = patched(GARDEN + "JumpingFrog/JumpingFrogPlayerRideCapability.as")
        self.assertLess(ride.index("GetAttributeVector2D(AttributeVectorNames::MovementDirection)"), ride.index("CurrentMovementInput = RideComponent.Frog.ItoInput;"))
        again = body(patched(GARDEN + "JumpingFrog/JumpingFrogPlayerJumpInputCapability.as"), "void PreTick(")
        self.assertLess(again.index("ItoSkate::JumpsAgain(Player)"), again.index("AddImpulse("), "only the human with Infinite Jump on")
        self.assertIn("!RideComponent.Frog.bJumping", again, "the jump from the ground stays the original one")
        frog = body(patched(GARDEN + "JumpingFrog/JumpingFrog.as"), "void ItoSteer(")
        self.assertIn('SetCapabilityAttributeVector(n"JumpingNextGen", Way);', frog)
        self.assertLess(frog.index("if (bPlace)"), frog.index("TeleportActor("), "placing it is only the trail's last resort")
        spider = patched(GARDEN + "WallWalkingAnimal/WallWalkingAnimal.as")
        self.assertIn("LaunchToCeiling(Ceiling);", body(spider, "bool ItoLaunch("))
        self.assertIn("AnimalComp.CurrentAnimal.ItoWay", patched(GARDEN + "WallWalkingAnimal/WallWalkingAnimalPlayerInputCapability.as"))


if __name__ == "__main__":
    unittest.main()
