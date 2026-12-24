"""B7E4C9: the frog pond (log 079, ITO-3CAX9R). The shipped steering, trail and plate rules run through as_subset on the placed level with the
numbers of the original frog and of the plate Blueprint. Runtime is tested manually."""
import itertools
import math
import re
import sys
import unittest
from types import SimpleNamespace as NS

import as_subset as subset
from helpers import REAL_GAME, ROOT
import test_c8f5d2 as pond
from test_c8f5d2 import module
from test_spaced_out_sidescroller import body, original, patched, source

PAKS_ROOT = REAL_GAME / "Nuts/Content/Paks"
V = subset.Vector
GARDEN = "Cake/LevelSpecific/Garden/"
FROG = GARDEN + "JumpingFrog/JumpingFrog.as"
SCALE = GARDEN + "LevelActors/FrogPond/FrogPondScaleActor.as"
SHIFT = V(0, 0, -50000)
PLATES = [(-12204, 11478), (-8966, 18488), (-16336, 13195), (-12983, 20428), (-20493, 15043), (-17313, 22438)]
PRESS, PLATE = 679.0, 1000.0
DT = 1 / 30
UP = V(0, 0, 1)

TRAIL = ["OnFloor", "FromFloor", "StepPlace", "MakeStep", "Add", "KeepSafe", "SafePlace", "IsSunk", "Clear", "Restart", "Record", "LeapsAhead", "StandsOn", "GoalDrift", "FollowTrail", "Lead", "IsLed",
         "LeadsTo", "EndLead", "LastLeaderPlace", "MoveSafe", "FirstStep", "DropStep", "StepsLeft", "IsFarBehind"]
PADS = ["Offset", "Along", "Across", "Entry", "Exit", "SortPads", "Find", "PadUnder", "Runs", "UpdateDone", "NotePressed", "HopToPad", "Next", "FallPlace", "HoldsPressed"]


def trail_rules(clock):
    state = NS(Steps=subset.Array(), Route=subset.Array(), RouteOwner=None, RouteAt=-100.0, Under=None, bLeapt=False, GoalFloor=None, GoalAt=V(), GoalSeen=-100.0, SafeFloor=None, SafeHeight=0.0, WetAt=-1.0, WaitedAt=-1.0, Leader=None, LeaderAt=V(),
               GroundAt=V(), GroundFloor=None, GroundUp=UP, bGround=False, bAir=False, bAhead=False, Safe=V(), SafeUp=UP, bSafe=False, Falls=0, Nearest=-1.0, NearestAt=-100.0,
               LeapAt=-100.0, FellAt=-100.0, TickedAt=-100.0, Step="")
    rules, space = module(
        "ItoMountTrail.as", TRAIL, "ItoMountTrail", ("UItoMountTrailState", state),
        {"Time": NS(GetGameTimeSeconds=lambda: clock.now), "FItoTrailStep": lambda: subset.Struct(bLeap=False, Gap=0.0, Rise=0.0)},
        [("FVector LeaderAt, FVector& OutWay, bool& bOutLeap, FVector& OutPlace, FVector& OutUp)", "FVector LeaderAt)")])
    return rules, space, state


class Frog:
    """The original frog in numbers: 800 on the ground, 1500 forward at take-off, 3000 at most in the air, apex 2160, 1.8 s back to the same height."""
    WALK, LAUNCH, AIR, ACCELERATION, RISE, GRAVITY = 800.0, 1500.0, 3000.0, 3000.0, 4800.0, 5333.0

    def __init__(self, world, at, trail, space, pads=None, padspace=None, padstate=None):
        self.world, self.at, self.velocity, self.grounded, self.jump, self.input = world, at, V(), True, None, V()
        self.recovered, self.jumps, self.phases = [], 0, []
        frog = self
        text = patched(FROG).replace(
            "ItoOnDeadlyGround(), LeaderAt, Way, bLeap, Place, Up);", "ItoOnDeadlyGround(), LeaderAt);\n		Way = Trail().Way;\n		bLeap = Trail().Leap;\n		Place = Trail().Place;").replace(
            "ItoFishPads::Next(ActorLocation, bLeap, bPlace);", "ItoFishPads::Next(ActorLocation);\n			bLeap = Pads().Leap;\n			bPlace = Pads().Place;")
        self.move = NS(IsGrounded=lambda: frog.grounded, DownHit=None, StopMovement=lambda: setattr(frog, "velocity", V()))
        scope = {
            "this": self, "FrogMoveComp": self.move, "ItoOnDeadlyGround": lambda: frog.deadly(), "ItoSteeredFrame": -2, "ItoInput": V(), "ItoLeapAt": -100.0, "bJumping": False, "bCharging": False,
            "ItoMountTrail": trail, "ItoFishPads": pads, "UItoFishPadsState": NS(Get=lambda: padstate), "UItoMountTrailState": NS(Get=lambda: world.trail_state),
            "Trail": lambda: NS(Way=space["OutWay"], Leap=space["bOutLeap"], Place=space.get("OutPlace")),
            "Pads": lambda: NS(Leap=padspace["bOutLeap"], Place=padspace["bOutPlace"]),
            "Time": NS(GetGameTimeSeconds=lambda: world.now, GetFrameNumber=lambda: world.frame), "int": int, "FVector2D": lambda x, y: V(x, y),
            "MovementSettings": NS(MaxJumpInputTime=0.7), "GetActorRotation": lambda: None, "TeleportActor": lambda place, _: frog.teleport(place),
            "SetCapabilityAttributeVector": lambda _, way: setattr(frog, "jump", way),
            "ItoAssist": NS(SetPhase=lambda _, phase, why: frog.phases.append(phase)), "EItoAssistPhase": NS(Holding="holding", Engaging="engaging"),
            "ItoFrogPond": NS(Recovered=lambda why, at: frog.recovered.append(str(why)), Jumped=lambda: setattr(frog, "jumps", frog.jumps + 1))}
        self.calls, self.space = subset.load(text, ["ItoIsSteered", "ItoSteer", "ItoCrossPads"], subset.Names("Own", {}), scope)
        self.refresh()

    ActorLocation = property(lambda self: self.at)

    def refresh(self):
        self.space["ActorLocation"] = self.at
        self.move.Velocity = self.velocity
        self.move.DownHit = NS(Component=self.world.component(self.at) if self.grounded else None)

    def teleport(self, place):
        self.at, self.velocity, self.grounded, self.jump = V(place.X, place.Y, place.Z - 20), V(), True, None
        self.refresh()

    def deadly(self):
        return self.grounded and self.world.deadly(self.at)

    def read_input(self):
        """The rider's capability: the steering only counts while it is fresh."""
        self.input = self.space["ItoInput"] if self.calls["ItoIsSteered"]() else V()

    def physics(self):
        way = V(self.input.X, self.input.Y)
        if self.grounded:
            self.velocity = way * self.WALK
            if self.jump is not None:
                self.velocity, self.grounded, self.space["bJumping"] = self.jump.GetSafeNormal() * self.LAUNCH + V(0, 0, self.RISE), False, True
            self.jump = None
        else:
            flat = V(self.velocity.X, self.velocity.Y)
            speed, heading = flat.Size(), flat.GetSafeNormal()
            amount = way.DotProduct(heading) if speed > 1 else way.Size()
            if amount > 0.025:
                speed, heading = min(self.AIR, speed + self.ACCELERATION * amount * DT), way.GetSafeNormal()
            elif amount < 0:
                speed = max(0.0, speed + self.ACCELERATION * amount * DT)
            flat = heading * speed
            self.velocity = V(flat.X, flat.Y, self.velocity.Z - self.GRAVITY * DT)
        before = self.at.Z
        self.at = self.at + self.velocity * DT
        floor = self.world.height(self.at)
        if self.grounded:
            if floor > self.at.Z - 700:
                self.at.Z = floor
            else:
                self.grounded = False
        elif self.velocity.Z < 0 and self.at.Z <= floor and before >= floor - 60:
            self.at.Z, self.grounded, self.space["bJumping"] = floor, True, False
        elif self.at.Z <= self.world.WATER:
            self.at.Z, self.grounded, self.space["bJumping"] = self.world.WATER, True, False
        self.refresh()


class Fountains:
    """The six plates as placed. Blueprint timing: a pressed button takes 0.5 s, 1.2 s later the next plate clears in 1 s; a left one silts up the next
    plate over 5 s and kills from 0.8 on."""
    WATER = 7500.0 - 50000
    FAR = 12600.0  # log 081: still water at 12450

    def __init__(self, lane, order=("human", "partner", "capability"), wiped=False, finish=True):
        self.finish = finish
        self.now, self.frame, self.order, self.wiped, self.lane = 100.0, 500, order, wiped, lane
        self.mud, self.held, self.free, self.finished = [0.0] + [1.0] * 5, [0.0] * 6, [9.0] * 6, False
        pads = subset.Array(NS(ActorLocation=V(x, y, 7685) + SHIFT) for x, y in PLATES)
        self.state = NS(Pads=pads, ScanAt=1e9, HumanPad=-1, HumanLane=1, bHumanPast=False, bDone=False, DoneAt=-100.0, BlockedAt=-1.0, RanAt=-100.0, Goal=V(), Standing=-1, Target=-1,
                        Confirmed=-1, Step="")
        self.pressed = []
        self.pads, self.padspace = module(
            "ItoFishPads.as", PADS, "ItoFishPads", ("UItoFishPadsState", self.state),
            {"Time": NS(GetRealTimeSeconds=lambda: self.now, GetGameTimeSeconds=lambda: self.now), "IsClean": lambda pad: self.mud[pad] < 0.8, "IsPressed": self.is_down,
             "ItoLog": NS(Info=lambda _, text: self.pressed.append(int(text.split()[1])) if text.startswith("plate ") else None)},
            [("FVector Return, bool& bOutLeap, bool& bOutPlace)", "FVector Return)"), ("bool Next(FVector Here, bool& bOutLeap, bool& bOutPlace)", "bool Next(FVector Here)"),
             (", bOutLeap, bOutPlace);", ");")])
        self.trail, self.space, self.trail_state = trail_rules(self)
        self.entry, self.exit = [self.pads.Entry(i) for i in (0, 1)], [self.pads.Exit(i) for i in (0, 1)]
        self.human = Frog(self, V(self.entry[lane].X, self.entry[lane].Y, self.entry[lane].Z), self.trail, self.space)
        self.frog = Frog(self, V(self.human.at.X + 500, self.human.at.Y + 300, self.human.at.Z), self.trail, self.space, self.pads, self.padspace, self.state)
        self.deaths, self.wet, self.dead_until, self.hold_until, self.flying = 0, 0, 0.0, 0.0, None

    def is_down(self, pad):
        return self.held[pad] > 0.5 or self.finished

    def plate(self, at):
        return next((i for i, (x, y) in enumerate(PLATES) if math.hypot(at.X - x, at.Y - y) < PLATE), -1)

    def height(self, at):
        if self.plate(at) >= 0:
            return 7685.0 - 50000
        along = self.pads.Along(at)
        return 8200.0 - 50000 if along < -2900 else 8485.0 - 50000 if along > self.FAR else self.WATER

    def deadly(self, at):
        pad = self.plate(at)
        return self.mud[pad] >= 0.8 if pad >= 0 else self.height(at) == self.WATER

    def component(self, at):
        return None

    def buttons(self):
        for pad, (x, y) in enumerate(PLATES):
            on = any(f.grounded and not f.deadly() and math.hypot(f.at.X - x, f.at.Y - y) < PRESS for f in (self.human, self.frog))
            self.held[pad], self.free[pad] = (self.held[pad] + DT, 0.0) if on else (0.0, self.free[pad] + DT)
            self.finished = self.finished or (pad == 5 and self.held[pad] > 0.5)
            if pad < 5:
                clear, fill = self.held[pad] > 1.7 or self.finished, self.free[pad] > 1.7
                self.mud[pad + 1] = max(0.0, self.mud[pad + 1] - DT) if clear else min(1.0, self.mud[pad + 1] + DT / 5) if fill else self.mud[pad + 1]

    def play(self):
        """The human: keeps to one row, jumps 0.4 s after the next plate is clean, straight at its middle."""
        human = self.human
        human.input = V()
        if self.now < self.dead_until:
            return
        if human.deadly():
            self.deaths, self.dead_until = self.deaths + 1, self.now + 2.0
            human.teleport(self.entry[self.lane] + V(0, 0, 20))
            return
        if not human.grounded:
            if self.flying is not None:
                offset = self.flying - human.at
                wanted = V(offset.X, offset.Y) - V(human.velocity.X, human.velocity.Y) * 0.3
                human.input = wanted / max(350.0, wanted.Size())
            return
        pad = self.plate(human.at)
        if self.pads.Along(human.at) > self.FAR:
            return
        offset = self.entry[self.lane] - human.at
        if pad < 0 and offset.Size2D() > 300:
            human.input = offset.GetSafeNormal2D()
            return
        ahead = pad + 2 if pad >= 0 else self.lane
        goal = self.exit[self.lane] if ahead > 5 else self.state.Pads[ahead].ActorLocation
        ready = (self.finished or pad == 5) if ahead > 5 else self.mud[ahead] < 0.8
        self.hold_until = self.hold_until if ready else self.now + 0.4
        if ready and self.now > self.hold_until and self.now - 100 > 1:
            self.flying, human.jump = goal, V(goal.X - human.at.X, goal.Y - human.at.Y).GetSafeNormal()

    def tick(self):
        self.frame += 1
        self.buttons()
        self.play()
        for who in self.order:
            if who == "human" and self.now >= self.dead_until:
                self.pair()
            elif who == "partner" and self.wiped:
                self.frog.space["ItoSteeredFrame"] = -2
            elif who == "capability":
                self.frog.read_input()
        self.wet += self.frog.deadly()
        self.human.physics()
        self.frog.physics()
        self.now += DT

    def pair(self):
        """ItoPairRide of the human's frog."""
        pads = self.pads.Runs(self.human.at, self.human.grounded, self.frog.at) or (self.finish and self.trail.IsLed(self.frog) and not self.frog.grounded)
        if not pads:
            self.trail.EndLead()
        if not pads or self.state.bHumanPast:
            self.trail.Record(self.human, self.human.at, None, UP, self.human.grounded, self.human.deadly(), self.frog.at)
        if pads:
            self.frog.calls["ItoCrossPads"]()
        else:
            self.frog.calls["ItoSteer"](self.human.at)

    def across(self):
        return min(self.pads.Along(self.human.at), self.pads.Along(self.frog.at)) > self.FAR and self.human.grounded and self.frog.grounded

    def run(self, seconds, each=lambda world: None):
        start = self.now
        while self.now - start < seconds and not self.across():
            each(self)
            self.tick()
        return self


class SteeringTests(unittest.TestCase):
    ORDERS = list(itertools.permutations(("human", "partner", "capability")))

    def test_without_the_steering_the_jump_ends_where_log_079_shows_it(self):
        """#00387 and #00388: May's frog left (-7866, 10294) for plate 1 and fell at (-10399, 10985), 2625 uu away."""
        world = Fountains(1, wiped=True)
        world.frog.teleport(world.entry[0] + V(0, 0, 20))
        while world.frog.grounded:
            world.tick()
        start = V(world.frog.at.X, world.frog.at.Y)
        while not world.frog.grounded:
            world.tick()
        logged = math.dist((-7866, 10294), (-10399, 10985))
        self.assertAlmostEqual(logged, 2625, delta=5)
        self.assertLess(abs(world.frog.at.Dist2D(start) - logged), 350)
        self.assertTrue(world.frog.deadly(), "in the mud short of the plate")

    def test_the_steering_reaches_the_rider_in_every_tick_order(self):
        for order in self.ORDERS:
            for lane in (0, 1):
                world = Fountains(lane, order).run(60)
                self.assertTrue(world.across(), (order, lane, world.state.Step))
                self.assertEqual((world.deaths, world.wet, world.frog.recovered), (0, 0, []), (order, lane))
                self.assertEqual(world.frog.jumps, 4)

    def test_old_steering_is_never_used(self):
        world = Fountains(1)
        frog = world.frog
        frog.space["ItoSteeredFrame"], frog.space["ItoInput"] = world.frame - 1, V(1)
        frog.read_input()
        self.assertEqual(frog.input.X, 1.0)
        world.frame += 1
        frog.read_input()
        self.assertEqual(frog.input.X, 0.0)
        self.assertNotIn("bItoSteered", patched(FROG))
        self.assertIn("RideComponent.Frog.ItoIsSteered()", patched(GARDEN + "JumpingFrog/JumpingFrogPlayerRideCapability.as"))

    def test_a_jump_goes_on_while_the_human_dies(self):
        pair = body(patched(FROG), "void ItoPairRide()")
        dying = pair[pair.index("if (bDying)"):]
        self.assertLess(dying.index("ItoPartner.ItoIsSteered() && !ItoPartner.FrogMoveComp.IsGrounded()"), dying.index("return;"))


class PlateTests(unittest.TestCase):
    def test_every_plate_of_the_companions_row_is_confirmed_by_its_button(self):
        for lane, row in ((0, [2, 4, 6]), (1, [1, 3, 5])):
            world = Fountains(lane).run(60)
            self.assertEqual(world.pressed, row)
            self.assertIn("holding", world.frog.phases, "the task leaves the engaging phase on a pressed plate")

    def test_a_landing_beside_the_button_is_corrected_and_not_taken_for_a_press(self):
        for side in (V(850, 0), V(0, -900), V(-700, -600)):
            world = Fountains(1)
            plate = world.state.Pads[0].ActorLocation
            world.frog.teleport(plate + side + V(0, 0, 20))
            world.tick()
            self.assertEqual((world.state.Confirmed, world.state.Step), (-1, "Moving onto the middle of plate 1"))
            self.assertFalse(world.pads.HoldsPressed())
            for _ in range(int(1.5 / DT)):
                world.tick()
            self.assertEqual(world.state.Confirmed, 0, side)

    def test_a_plate_counts_only_at_the_end_of_its_buttons_way(self):
        limit = float(re.search(r"const float ButtonDown = (-?[\d.]+)f;", source("ItoFishPads.as")).group(1))
        self.assertTrue(-170 - 50 < limit < -170 - 0.9 * 50, "the Blueprint acts when its timeline has finished, not on the way down")

    def test_the_human_on_the_last_plate_is_waited_for_and_no_seventh_plate_is_looked_for(self):
        world = Fountains(1)
        world.play = lambda: setattr(world.human, "input", V())
        world.mud = [0.0] * 6
        world.human.teleport(world.state.Pads[5].ActorLocation + V(0, 0, 20))
        world.frog.teleport(world.state.Pads[4].ActorLocation + V(0, 0, 20))
        for _ in range(10):
            world.tick()
        self.assertEqual((world.state.bDone, world.state.Target), (False, 4))
        for _ in range(int(3 / DT)):
            world.tick()
        self.assertTrue(world.state.bDone)
        self.assertGreater(world.pads.Along(world.frog.at), world.FAR)

    def test_the_human_beside_its_button_is_told_apart_from_a_plate_not_washed_yet(self):
        world = Fountains(0)
        world.play = lambda: setattr(world.human, "input", V())
        world.human.teleport(world.state.Pads[2].ActorLocation + V(850, 0, 20))
        world.mud[1], world.mud[2] = 0.0, 0.0
        world.frog.teleport(world.state.Pads[1].ActorLocation + V(0, 0, 20))
        for _ in range(5):
            world.tick()
        self.assertEqual(world.state.Step, "Waiting for the human to press plate 3")

    def test_after_the_humans_fall_the_companion_comes_back_and_both_get_across(self):
        for lane in (0, 1):
            for plate in (lane, lane + 2):
                fallen = []

                def drown(world):
                    if not fallen and world.human.grounded and world.plate(world.human.at) == plate:
                        fallen.append(world.now)
                        world.dead_until = world.now + 2.0
                        world.human.teleport(world.entry[world.lane] + V(0, 0, 20))
                world = Fountains(lane).run(150, drown)
                self.assertTrue(fallen and world.across(), (lane, plate, world.state.Step, world.trail_state.Step))

    def test_a_slow_human_loses_the_plate_and_the_pair_still_recovers(self):
        world = Fountains(0)
        asleep = []

        def nap(w):
            if not asleep and w.human.grounded and w.plate(w.human.at) == 2:
                asleep.append(w.now)
            if asleep and w.now - asleep[0] < 12:
                w.hold_until = w.now + 0.4
        world.run(150, nap)
        self.assertTrue(world.across(), world.state.Step)

    def test_a_switch_on_the_plates_hands_the_rows_over(self):
        for lane in (0, 1):
            for when in (3.0, 9.0):
                switched = []

                def switch(w):
                    if not switched and w.now - 100 > when and w.human.grounded and w.frog.grounded:
                        w.human.at, w.frog.at = w.frog.at, w.human.at
                        w.human.refresh()
                        w.frog.refresh()
                        w.trail_state.RouteOwner = w.human
                        w.lane = 1 - w.lane
                        switched.append(1)
                world = Fountains(lane).run(150, switch)
                self.assertTrue(switched and world.across(), (lane, when, world.state.Step, world.trail_state.Step))

    def test_a_silted_plate_is_no_place_to_come_back_to(self):
        world = Fountains(1)
        first, third = (world.state.Pads[i].ActorLocation for i in (0, 2))
        self.assertLess(world.pads.FallPlace(first).Distance(first), 1)
        self.assertLess(world.pads.FallPlace(third).Distance(world.entry[0]), 1)
        self.assertLess(world.pads.FallPlace(world.entry[1]).Distance(world.entry[1]), 1)

    def test_the_last_jump_is_not_turned_to_the_humans_shore(self):
        """Log 081 #00187-#00194: Cody left plate 5 for his shore and fell 2700 uu to the side, toward the human's."""
        def play(finish):
            world = Fountains(1, finish=finish)
            runs, world.pads.Runs = world.pads.Runs, lambda *at: runs(*at) and not (world.plate(world.human.at) < 0 and world.pads.Along(world.frog.at) > 9500)
            return world.run(90)
        self.assertGreater(play(False).wet, 0)
        world = play(True)
        self.assertEqual((world.across(), world.wet, world.frog.recovered), (True, 0, []))
        self.assertIn("|| (ItoMountTrail::IsLed(ItoPartner) && !ItoPartner.FrogMoveComp.IsGrounded());", body(patched(FROG), "void ItoPairRide()"))

    def test_the_shore_does_not_freeze_the_frog_near_its_entry(self):
        """The trail stopped 420 short of a goal the plates wanted within 400."""
        for away in (395, 405, 415, 425, 460):
            world = Fountains(1)
            world.play = lambda: None
            world.frog.teleport(world.entry[0] + V(away, 0, 20))
            for _ in range(int(6 / DT)):
                world.tick()
            self.assertEqual(world.state.Standing, 0, away)


class Platform:
    """A component that moves while its actor stands still."""

    def __init__(self, at, half=700.0):
        self.at, self.half = at, half
        self.WorldTransform = NS(TransformPosition=lambda p: self.at + p, InverseTransformPosition=lambda p: p - self.at)


class Stretch:
    """Two frogs on platforms over water, the companion on the shipped trail and steering."""
    WATER = 0.0

    def __init__(self, platforms, at):
        self.now, self.frame, self.platforms = 100.0, 500, platforms
        self.trail, self.space, self.trail_state = trail_rules(self)
        self.leader = NS(name="human frog")
        self.frog = Frog(self, at, self.trail, self.space)
        self.wet, self.steps = 0, []

    def carry(self, platform, step):
        """The movement component goes along with the ground it stands on."""
        if self.frog.grounded and self.under(self.frog.at) is platform:
            self.frog.at = self.frog.at + step
            self.frog.refresh()
        platform.at = platform.at + step

    def under(self, at):
        return next((p for p in self.platforms if abs(at.X - p.at.X) < p.half and abs(at.Y - p.at.Y) < p.half and p.at.Z > self.WATER), None)

    def component(self, at):
        return self.under(at)

    def height(self, at):
        found = self.under(at)
        return found.at.Z if found else self.WATER

    def deadly(self, at):
        return self.under(at) is None

    def record(self, at, grounded=True):
        self.trail.Record(self.leader, at, self.under(at) if grounded else None, UP, grounded, False, self.frog.at)

    def tick(self, human):
        self.frame += 1
        self.record(human)
        self.frog.calls["ItoSteer"](human)
        self.frog.read_input()
        self.wet += self.frog.deadly()
        self.frog.physics()
        self.now += DT
        if not self.steps or self.steps[-1] != self.trail_state.Step:
            self.steps.append(self.trail_state.Step)

    def ride(self, stops):
        """The human's own way: on foot on a platform, through the air over a gap."""
        at = stops[0]
        self.record(at)
        for stop in stops[1:]:
            for part in range(1, 8):
                self.record(at + (stop - at) * (part / 8) + V(0, 0, 900), False)
            self.record(stop)
            at = stop
        return at

    def follow(self, human, seconds, each=lambda: None):
        until = self.now + seconds
        while self.now < until:
            each()
            at = human() if callable(human) else human
            self.tick(at)
            if self.frog.grounded and not self.frog.deadly() and self.frog.at.Distance(at) < 500:
                return True
        return False


class PlatformTests(unittest.TestCase):
    def test_the_way_is_kept_on_the_moving_part_not_on_the_actor(self):
        pair = body(patched(FROG), "void ItoPairRide()")
        self.assertIn("FrogMoveComp.DownHit.Component", pair)
        self.assertNotIn("DownHit.Actor", pair)
        self.assertIn("MeshComp.SetRelativeLocation(", original(GARDEN + "LevelActors/FrogPond/FrogPondSinkingPlatforms.as"), "the actor of a sinking platform never moves")
        self.assertIn("ScaleBaseMesh.AddLocalRotation(", original(SCALE), "the scale turns under a still actor")

    def test_a_safe_place_moves_with_its_platform(self):
        """Log 079 #00311-#00322: put back where the turning scale had been, the frog fell into the water every second."""
        away, near = Platform(V(0, 0, 1000)), Platform(V(3400, 0, 1000))
        world = Stretch([away, near], V(0, 0, 1000))
        world.trail.Lead(world.frog, subset.Array(), False, away)
        away.at = V(-500, 2600, 1000)
        self.assertLess(world.trail.SafePlace().Distance(away.at), 1)
        world.frog.teleport(V(1500, 1500, 20))
        world.frog.calls["ItoSteer"](V())
        self.assertLess(world.frog.at.Distance(away.at), 60)
        self.assertFalse(world.frog.deadly())

    def test_sinking_platforms_are_left_in_time(self):
        """300 a second down with a frog on it, 600 back up; the climbs between them are the placed ones."""
        places = [V(0, 0, 1084), V(3627, 0, 2234), V(7255, 0, 3091), V(10737, 0, 4078)]
        platforms = [Platform(V(p.X, p.Y, p.Z), 800) for p in places]
        world = Stretch(platforms, V(-300, 0, 1084))
        human = world.ride(places)

        def sink():
            for platform, home in zip(platforms, places):
                on = world.frog.grounded and world.under(world.frog.at) is platform
                platform.at.Z = platform.at.Z - 300 * DT if on else min(home.Z, platform.at.Z + 600 * DT)
        self.assertTrue(world.follow(human, 40, sink), (world.steps, world.frog.at.X))
        self.assertEqual((world.frog.recovered, world.wet), ([], 0))

    def test_frogger_platforms_are_waited_for_and_met(self):
        """600 a second, as placed; the platforms start again at the head of their stream."""
        shore, end = Platform(V(0, 0, 900), 900), Platform(V(7600, 0, 900), 900)
        stream = Platform(V(3800, -2000, 900), 650)
        world = Stretch([shore, stream, end], V(0, -200, 900))
        human = world.ride([V(0, 0, 900), V(3800, -2000, 900), V(7600, 0, 900)])
        stream.at.Y = 3500

        def flow():
            if stream.at.Y < 6000:
                world.carry(stream, V(0, 600 * DT, 0))
            else:
                stream.at = V(3800, -6000, 900)
        self.assertTrue(world.follow(human, 60, flow), (world.steps, world.frog.at.X))
        self.assertIn("Waiting for the platform", world.steps)
        self.assertEqual(world.wet, 0)

    def test_the_raised_side_of_the_scale_is_waited_for(self):
        scale, ledge = Platform(V(0, 0, 2600)), Platform(V(3000, 0, 4000))
        world = Stretch([scale, ledge], V(0, 100, 2600))
        human = world.ride([V(0, 0, 2600), V(3000, 0, 4000)])
        scale.at.Z = 1000
        world.frog.teleport(V(0, 100, 1020))
        self.assertFalse(world.follow(human, 5))
        self.assertEqual((world.trail_state.Step, world.frog.jumps), ("Waiting for the platform", 0))

        def raise_scale():
            scale.at.Z = min(2600, scale.at.Z + 400 * DT)
        self.assertTrue(world.follow(human, 8, raise_scale), world.steps)
        self.assertEqual((world.wet, world.frog.recovered), (0, []))

    def test_only_a_gap_no_frog_can_jump_places_the_companion_at_once(self):
        for gap, placed in ((4900, []), (7000, ["Placed across a gap no original jump covers"])):
            world = Stretch([Platform(V(0, 0, 900)), Platform(V(gap, 0, 900))], V(0, 100, 900))
            human = world.ride([V(0, 0, 900), V(gap, 0, 900)])
            self.assertTrue(world.follow(human, 8), (gap, world.steps))
            self.assertEqual((world.frog.recovered, world.wet), (placed, 0), gap)

    def test_a_place_that_does_not_hold_is_given_up_for_the_next_one(self):
        world = Stretch([Platform(V(9000, 0, 900))], V(0, 0, 0))
        world.record(V(9000, 0, 900))
        world.trail.KeepSafe(world.trail_state, V(0, 0, 900), None, UP)
        world.trail_state.Steps[:] = [world.trail.MakeStep(V(x, 0, 900), None, UP, True, 1500.0, 0.0) for x in (1500, 3000, 9000)]
        self.assertTrue(world.follow(V(9000, 0, 900), 40), (world.steps, world.frog.recovered))

    def test_a_long_way_on_foot_is_run_and_a_jump_is_walked_up_to(self):
        world = Stretch([Platform(V(0, 0, 900), 20000)], V(0, 0, 900))
        for x in range(0, 3000, 230):
            world.record(V(x, 0, 900))
        self.assertTrue(world.trail.IsFarBehind())
        world.trail_state.Steps[3].bLeap = True
        self.assertFalse(world.trail.IsFarBehind())
        self.assertIn("OwningFrog.ItoHurries()", body(patched(FROG), "float GetMoveSpeed("))

    def test_the_humans_way_past_the_plates_is_recorded_while_the_companion_still_crosses(self):
        pair = body(patched(FROG), "void ItoPairRide()")
        self.assertIn("if (!bPads || UItoFishPadsState::Get().bHumanPast)\n			ItoMountTrail::Record(this", pair)
        world = Stretch([Platform(V(0, 0, 900), 20000)], V(-1000, 0, 900))
        world.trail.Lead(world.frog, subset.Array([V(-5000, 0, 900)]), True, None)
        for x in range(0, 1500, 230):
            world.record(V(x, 0, 900))
        self.assertEqual((world.trail.StepsLeft(), len(world.trail_state.Steps) > 4), (1, True))
        world.trail.EndLead()
        self.assertGreater(world.trail.StepsLeft(), 4)


class ScaleTests(unittest.TestCase):
    def roll(self, right, left):
        rider, partner = NS(name="human"), NS(name="companion")
        rider.OtherPlayer = partner
        found, space = subset.load(patched(SCALE).replace("for(", "for ("), ["CalculateTargetRotation"], subset.Names("Own", {}), {
            "this": None, "DesiredRoll": 0.0, "RollPerFrog": 20.0, "FrogsOnRightWeight": subset.Array(right), "FrogsOnLeftWeight": subset.Array(left),
            "ItoCoop": NS(HumanOf=lambda *_: rider), "GetJumpingFrog": lambda who: who.name})
        found["CalculateTargetRotation"]()
        return space["DesiredRoll"]

    def test_the_side_of_the_human_rises_and_later_the_side_of_the_companion(self):
        self.assertEqual(self.roll(["human"], []), -20.0)
        self.assertEqual(self.roll([], ["human", "companion"]), 20.0)
        self.assertEqual(self.roll(["companion"], []), -20.0, "the human already went up")
        self.assertEqual(self.roll([], ["companion"]), 20.0)
        self.assertEqual(self.roll(["companion"], ["human"]), 20.0, "the human's side goes first")
        self.assertEqual(self.roll([], []), 0.0)


class SeatTests(unittest.TestCase):
    def test_a_frog_rider_left_by_a_switch_gets_no_station(self):
        """ITO-3CAX9R: Cody kept a Context station at May's frog."""
        holds = []
        scope = {
            "ItoGardenPlant": NS(IsSneakyBush=lambda _: False), "ItoJoy": NS(IsFight=lambda: False), "ItoAttic": NS(IsBusy=lambda: False), "ItoSolo": NS(IsSessionActive=lambda: True), "IsPlayerDead": lambda _: False,
            "UObject": lambda: None,
            "ItoCoop": NS(SeatOf=lambda *_: "frog rider", FrogRider="frog rider"), "ItoLog": NS(Info=lambda *_: None, PlayerName=lambda _: "Cody", Location=lambda _: ""),
            "ItoAssist": NS(SeparatedPuzzle=lambda: self.fail("a rider looks for no puzzle step"), HoldPosition=lambda *a: holds.append(a), LeavePosition=lambda _: holds.append("left"))}
        calls, _ = subset.load(source("ItoStation.as").replace("UObject Anchor;", "UObject Anchor = None;"), ["PuzzleStep", "LeaveBehind"], subset.Names("ItoStation", {}), scope)
        calls["LeaveBehind"](NS(OtherPlayer="may", ActorLocation=V()))
        self.assertEqual(holds, ["left"])

    def test_both_riders_are_seated_so_no_hold_task_and_no_recall_wait_on_the_frogs(self):
        text = patched(FROG)
        pair = body(text, "void ItoPairRide()")
        self.assertLess(pair.index("ItoSeat(MountedPlayer);"), pair.index("ItoCoop::CanDrive(Rider"))
        self.assertIn("Rider.GetAttachParentActor() == this", body(text, "void ItoSeat("))
        self.assertIn("ItoCoop::LeaveSeat(MountedPlayer, this);", text)
        recall = source("ItoRecall.as")
        values = subset.enums(source("ItoCoop.as"), recall)
        seated, _ = subset.load(recall, ["SeatedRule"], values)
        self.assertEqual(seated["SeatedRule"](True, True, False, False), values["EItoSeatedRecall::SeparateVehicles"], "a pending regroup ends without a teleport")

    def test_the_vehicle_panel_leaves_the_fields_to_the_frogs(self):
        publish = body(source("ItoVehicles.as"), "void Publish(")
        self.assertLess(publish.index("ItoCoop::FrogRider"), publish.index("ItoVehicleAssist::Set("))


class DismountTests(unittest.TestCase):
    """The human got off at the frog stand first: the companion rides on into the area where the original lets it off."""

    def test_the_stand_and_the_crown_are_found_from_their_own_height_only(self):
        exits = subset.Array(NS(ActorLocation=V(*p) + SHIFT) for p in ((4294, 28990, 15875), (10492, 29530, 21430)))
        rules, space = module("ItoFountain.as", ["DismountPlace"], "ItoFountain", ("UItoFountainState", NS(Exits=exits)), {"Find": lambda _: True},
                              [("bool DismountPlace(FVector At, FVector& OutPlace)", "bool DismountPlace(FVector At)")])
        self.assertTrue(rules.DismountPlace(V(3100, 28700, 15300) + SHIFT))
        self.assertIs(space["OutPlace"], exits[0].ActorLocation)
        self.assertTrue(rules.DismountPlace(V(11500, 30000, 20900) + SHIFT))
        self.assertIs(space["OutPlace"], exits[1].ActorLocation)
        self.assertFalse(rules.DismountPlace(V(4294, 28990, 21000) + SHIFT))
        self.assertFalse(rules.DismountPlace(V(-2200, 32265, 19045) + SHIFT))

    def test_the_companion_finishes_the_way_and_heads_for_the_stand(self):
        text = patched(FROG).replace("ItoFountain::DismountPlace(ActorLocation, Exit);", "ItoFountain::DismountPlace(ActorLocation);")
        for near, steps, leader, want in ((True, 3, "human", ["head"]), (False, 3, "human", ["steer"]), (False, 0, "human", []), (True, 3, "own", [])):
            done = []
            found, _ = subset.load(text, ["ItoRideBehind"], subset.Names("Own", {}), {
                "this": "own", "MountedPlayer": "cody", "ActorLocation": V(), "ItoCoop": NS(CanDrive=lambda *_: True), "ItoCoopTask": NS(Drive=lambda *_: True),
                "UItoMountTrailState": NS(Get=lambda: NS(Leader=leader)), "ItoMountTrail": NS(EndLead=lambda: None, StepsLeft=lambda: steps, LastLeaderPlace=lambda: V()),
                "ItoFountain": NS(DismountPlace=lambda _: near), "FrogMoveComp": NS(IsGrounded=lambda: True), "ItoOnDeadlyGround": lambda: False,
                "ItoHead": lambda _: done.append("head"), "ItoSteer": lambda _: done.append("steer")})
            found["ItoRideBehind"]()
            self.assertEqual(done, want, (near, steps, leader))

    def test_it_never_gets_off_before_the_human_or_over_the_plates(self):
        text = patched(GARDEN + "JumpingFrog/JumpingFrogDismountCapability.as")
        self.assertIn("!RideComponent.Frog.bItoCrossing && (Player.IsMay() || GetJumpingFrog(Player.OtherPlayer) == nullptr)", text)


class Raised:
    """The seven plates of the main fountain as placed. Blueprint timing: up 650 in 2 s while the hole is hit by water, 2 s of rest after it, down in 2 s.
    The second plate rises by itself. The water level of the holes never moves."""
    WATER, SHORE = 0.0, V(4753, 28096, 15347)

    def __init__(self, human_cody, keep=True, pause=0.4, walk=1.5):
        self.now, self.frame, self.keep, self.pause, self.walk, self.human_cody = 100.0, 500, keep, pause, walk, human_cody
        self.plates = subset.Array(NS(ActorLocation=V(*p), part=Platform(V(*p), 1000)) for p in pond.FountainTests.PLATES)
        self.holes = subset.Array(self.hole(i, V(*p)) for i, p in enumerate(pond.FountainTests.HOLES))
        self.height_of, self.dry_since = [0.0, 650.0] + [0.0] * 5, [-9.0] * 7
        crown = NS(ActorLocation=pond.FountainTests.CROWN, Completed=False)
        self.state = NS(Crown=crown, Holes=self.holes, Plates=self.plates, Door=None, Elevator=None, ScanAt=1e9, bCrossing=False, Under=-1, UnderAt=-100.0, bAloft=False, SplitAt=-100.0)
        self.rules, self.out = module(
            "ItoFountain.as", ["Find", "Middle", "IsOnCrown", "IsInside", "InsidePlace", "WaterPart", "PlateTop", "HeightOf", "PlateUnder", "CanWater", "IsNextHole", "HoldUp", "KeepPlates", "NextPlate",
                               "IsSplit", "PlateLine", "Describe"], "ItoFountain", ("UItoFountainState", self.state),
            {"Time": NS(GetRealTimeSeconds=lambda: self.now, GetGameTimeSeconds=lambda: self.now), "Game": NS(GetMay=lambda: "may"), "UWaterHoseImpactComponent": NS(Get=lambda hole: hole),
             "USceneComponent": NS(Get=lambda plate, _: plate.part)}, [("FVector MayAt, FVector& OutPlace, bool& bOutReady)", "FVector MayAt)")])
        self.trail, self.space, self.trail_state = trail_rules(self)
        self.frog = Frog(self, V(self.SHORE.X, self.SHORE.Y, self.SHORE.Z), self.trail, self.space)
        self.may, self.job, self.job_at, self.deaths, self.ready_at, self.flying, self.lines = self.rules.InsidePlace(), -1, 0.0, 0, None, None, set()
        text = patched(FROG).replace("ItoFountain::NextPlate(ActorLocation, Human.ActorLocation, Plate, bReady);", "ItoFountain::NextPlate(ActorLocation, Human.ActorLocation);\n		Plate = Next().Place;\n		bReady = Next().Ready;")
        self.alone, self.own = subset.load(text, ["ItoRideAlone"], subset.Names("Own", {}), {
            "this": self.frog, "MountedPlayer": NS(OtherPlayer=NS(ActorLocation=self.may)), "GetJumpingFrog": lambda _: None, "bDying": False, "bItoCrossing": False, "ItoShow": lambda _: None,
            "ItoLog": NS(PlayerName=lambda _: "May", Info=lambda *_: None), "ItoFountain": self.rules, "ItoCoopTask": NS(Drive=lambda *_: True), "ItoMountTrail": self.trail, "FrogMoveComp": self.frog.move,
            "ItoOnDeadlyGround": self.frog.deadly, "ItoSteer": self.frog.calls["ItoSteer"], "ItoRideToExit": lambda _: True, "ItoRideBehind": lambda: None,
            "Next": lambda: NS(Place=self.out.get("OutPlace"), Ready=self.out.get("bOutReady", False))})

    def hole(self, index, at):
        part = NS(ActorLocation=at, bBeeingHitByWater=False, left=0.0, CurrentWaterLevel=0.0, PlayerCanValidate=lambda _: index != 1)
        def hit(seconds):
            part.left, part.bBeeingHitByWater = seconds, True
        part.BeginHitByWater = hit
        return part

    def under(self, at):
        return next((i for i, p in enumerate(self.plates) if p.ActorLocation.Dist2D(at) < 1000), -1)

    def component(self, at):
        index = self.under(at)
        return self.plates[index].part if index >= 0 else None

    def height(self, at):
        if at.Dist2D(self.rules.Middle()) < 3000:
            return 20300.0
        if at.Dist2D(self.SHORE) < 1500:
            return self.SHORE.Z
        index = self.under(at)
        nearest = min(self.plates, key=lambda p: p.ActorLocation.Dist2D(at)).ActorLocation.Z + 288
        return max(nearest, self.plates[index].part.at.Z + 75) if index >= 0 else nearest

    def deadly(self, at):
        index = self.under(at)
        if at.Dist2D(self.rules.Middle()) < 3000 or at.Dist2D(self.SHORE) < 1500:
            return False
        return index < 0 or self.height_of[index] < 288

    def water(self):
        for i, hole in enumerate(self.holes):
            hole.left -= DT
            if hole.bBeeingHitByWater and hole.left <= 0:
                hole.bBeeingHitByWater, self.dry_since[i] = False, self.now
            up = i == 1 or hole.bBeeingHitByWater
            if up or self.now - self.dry_since[i] > 2:
                self.height_of[i] = min(650.0, max(0.0, self.height_of[i] + (325 if up else -325) * DT))
            step = V(0, 0, self.plates[i].ActorLocation.Z + self.height_of[i] - self.plates[i].part.at.Z)
            if self.frog.grounded and self.under(self.frog.at) == i:
                self.frog.at = self.frog.at + step
            self.plates[i].part.at = self.plates[i].part.at + step
            self.plates[i].part.WorldLocation = self.plates[i].part.at

    def may_waters(self):
        """The hose goes on once she stands at the hole the rule names."""
        wanted = next((i for i, hole in enumerate(self.holes) if self.rules.CanWater(i) and self.rules.IsNextHole(hole, self.frog.at)), -1)
        if wanted != self.job:
            self.job, self.job_at = wanted, self.now
        if wanted >= 0 and self.now - self.job_at > self.walk:
            self.holes[wanted].BeginHitByWater(0.2)

    def cody_jumps(self):
        frog = self.frog
        frog.input = V()
        if frog.deadly():
            self.deaths += 1
            frog.teleport(self.SHORE + V(0, 0, 20))
            return
        if not frog.grounded:
            offset = self.flying - frog.at
            wanted = V(offset.X, offset.Y) - V(frog.velocity.X, frog.velocity.Y) * 0.3
            frog.input = wanted / max(350.0, wanted.Size())
            return
        ahead = self.under(frog.at) + 1
        up = ahead == 7 or self.height_of[ahead] > 640
        self.ready_at = (self.ready_at or self.now) if up else None
        if self.ready_at and self.now - self.ready_at > self.pause:
            middle = self.rules.Middle()
            self.flying = self.plates[ahead].ActorLocation if ahead < 7 else middle + (self.plates[6].ActorLocation - middle).GetSafeNormal2D() * 1900
            frog.jump, self.ready_at = V(self.flying.X - frog.at.X, self.flying.Y - frog.at.Y).GetSafeNormal(), None

    def tick(self):
        self.frame += 1
        self.water()
        self.frog.refresh()
        if self.keep:
            self.rules.KeepPlates(self.frog.at, self.may)
            self.lines.add(str(self.rules.Describe()))
        self.may_waters()
        if self.human_cody:
            self.cody_jumps()
        else:
            self.deaths += self.frog.deadly()
            self.own["ActorLocation"] = self.frog.at
            self.alone["ItoRideAlone"]()
            self.frog.read_input()
        self.frog.physics()
        self.now += DT

    def on_top(self):
        return self.frog.grounded and self.rules.IsOnCrown(self.frog.at)

    def run(self, seconds):
        until = self.now + seconds
        while self.now < until and not self.on_top():
            self.tick()
        return self


class MainFountainTests(unittest.TestCase):
    """ITO-VCK7TX (log 081): Cody died four times over the third plate while May was on her way to the next hole."""

    def test_without_the_kept_plate_a_human_who_takes_his_time_sinks(self):
        world = Raised(True, keep=False, pause=3.0, walk=3.0).run(90)
        self.assertGreater(world.deaths, 0)

    def test_the_human_cody_gets_up_at_any_pace(self):
        for pause, walk in itertools.product((0.4, 3.0, 9.0), (0.5, 3.0)):
            world = Raised(True, pause=pause, walk=walk).run(160)
            self.assertEqual((world.on_top(), world.deaths), (True, 0), (pause, walk, str(world.rules.Describe())))

    def test_the_companion_cody_jumps_as_soon_as_the_human_mays_plate_is_up(self):
        for walk in (0.5, 3.0, 9.0):
            world = Raised(False, walk=walk).run(160)
            self.assertEqual((world.on_top(), world.deaths, world.frog.recovered), (True, 0, []), (walk, str(world.rules.Describe()), world.trail_state.Step))
            self.assertEqual(world.frog.jumps, 8)

    def test_a_switch_on_any_plate_hands_the_ride_over(self):
        world = Raised(True, pause=1.0)
        while world.under(world.frog.at) != 3 or not world.frog.grounded:
            world.tick()
        world.human_cody = False
        world.run(90)
        self.assertEqual((world.on_top(), world.deaths), (True, 0))

    def test_no_plate_is_kept_up_that_nobody_needs(self):
        world = Raised(True, pause=2.0).run(160)
        self.assertEqual([round(h) for h in world.height_of[:5]], [0, 650, 0, 0, 0])
        world.may = V(4000, 29000, 15300)
        self.assertFalse(world.rules.KeepPlates(world.plates[3].ActorLocation, world.may), "May is outside")

    def test_the_report_names_plates_and_water(self):
        lines = " | ".join(Raised(True).run(160).lines)
        for part in ("Cody's frog on the shore, next plate 1 down (dry) of 7", "Cody's frog on plate 1 up (watered), next plate 2 up (rises by itself) of 7", "jumping from plate 3",
                     "on plate 7 up (watered), next the crown"):
            self.assertIn(part, lines)

    def test_water_on_a_hole_counts_as_progress(self):
        """The level of a hole never fills: May went to the next place after 4 s and the plate sank."""
        water = body(source("ItoGarden.as"), "void Water(float Now)")
        self.assertIn("if (Comp.FillSpeed <= 0.f && Comp.bBeeingHitByWater && Tries < SpotTries)\n			ProgressAt = Now;", water)

    def test_the_pair_is_kept_apart_for_either_human(self):
        pair = body(patched(FROG), "void ItoPairRide()")
        self.assertLess(pair.index("ItoKeepPlates();"), pair.index("ItoRideAlone();"))
        keep = body(patched(FROG), "void ItoKeepPlates()")
        self.assertIn("ItoAssist::NoteSeparation(UItoFountainState::Get().Crown", keep)
        self.assertIn("bIsMaysFrog || !ItoSolo::ShouldAdapt(", keep)

    def test_the_companion_does_not_stand_on_a_frog_to_hold_the_vine(self):
        self.assertIn("Cast<AHazeCharacter>(Ground.Actor) != nullptr)", body(source("ItoGarden.as"), "bool FindSpot("))
        self.assertIn("class AJumpingFrog : AHazeCharacter", original(FROG))


class DiagnosticsTests(unittest.TestCase):
    NAMES = ["MakeStretch", "Stretches", "Current", "PuzzleName", "Jumped", "Recovered", "Show", "Describe"]

    def panel(self, point="Garden_FrogPond_BP Frogger", pads=False):
        self.now, self.logged, self.fields, self.counted, self.pads, self.plates = 10.0, [], {}, [], pads, subset.Text("")
        state = NS(ShownAt=-100.0, Mounts="", Ground="", Step="", Title="", Recovery="none", Plates="", Jumps=0, Recoveries=0)
        step = NS(Step="Holding plate 1")
        assist = NS(Set=lambda key, value: self.fields.__setitem__(key, str(value)), Count=self.counted.append, Vehicle="Vehicle", Pilot="Pilot", Autopilot="Autopilot", Obstacle="Obstacle",
                    Target="Target", Objective="Objective")
        rules, _ = module("ItoFrogPond.as", self.NAMES, "ItoFrogPond", ("UItoFrogPondState", state), {
            "Time": NS(GetGameTimeSeconds=lambda: self.now), "FItoPondStretch": subset.Struct, "Progress": NS(DebugGetActiveProgressPoint=lambda: subset.Text(point)),
            "ItoFishPads": NS(IsRunning=lambda: self.pads, Describe=lambda: "fish fountains: " + step.Step, Plates=lambda: "on plate 1, target 1, confirmed down 1"),
            "ItoFountain": NS(Describe=lambda: self.plates), "UItoFishPadsState": NS(Get=lambda: step), "UItoMountTrailState": NS(Get=lambda: NS(Step="Jumping")), "ItoMountTrail": NS(StepsLeft=lambda: 4), "ItoVehicleAssist": assist,
            "ItoLog": NS(Info=lambda _, text: self.logged.append(str(text)), Location=lambda at: "(1, 2, 3)")}, [("TArray<FItoPondStretch> Stretches()", "FString Stretches()")])
        return rules, state, step

    def test_the_report_names_the_puzzle_and_not_the_frog(self):
        for point, title in (("Fish Fountain Puzzle", "Fish Fountains"), ("Scale Puzzle", "Frog Scale"), ("Sinking Puzzle", "Sinking Platforms"), ("Main Fountain Puzzle", "Main Fountain"),
                             ("Top of Main Fountain", "Fountain Bulb"), ("Greenhouse Window Puzzle", "Greenhouse Window"), ("Intro", "Frogs")):
            rules, _, _ = self.panel(point)
            self.assertEqual(rules.PuzzleName(), "Frog Pond: " + title)
        rules, _, _ = self.panel("Frogger", pads=True)
        self.assertEqual(rules.PuzzleName(), "Frog Pond: Fish Fountains", "on the plates before the checkpoint is saved")
        self.assertIn("return ItoFrogPond::PuzzleName();", body(source("ItoPuzzle.as"), "FString NameOf("))
        self.assertIn("ItoFrogPond::Describe()", body(source("ItoGardenForms.as"), "FString Report()"))

    def test_the_fields_answer_what_the_companion_does_and_why(self):
        rules, _, step = self.panel("Fish Fountain Puzzle", pads=True)
        rules.Recovered("Back to the last safe place", V())
        rules.Jumped()
        rules.Show("May (human) on M, Cody (companion) on C", "on safe ground")
        self.assertEqual((self.fields["Vehicle"], self.fields["Autopilot"], self.counted), ("Frog Pond: Fish Fountains", "Holding plate 1", ["recovery", "jump"]))
        self.assertIn("confirmed down 1", self.fields["Target"])
        self.assertIn("MainFountainProgressTrigger", self.fields["Objective"])
        text = rules.Describe()
        for part in ("May (human) on M", "Cody (companion) on C", "Holding plate 1", "on safe ground", "jumps 1", "recoveries 1", "Back to the last safe place at", "advances with"):
            self.assertIn(part, text)
        self.now += 5
        self.assertEqual(rules.Describe(), "", "nothing stale after the ride")

    def test_the_log_follows_transitions_and_not_frames(self):
        rules, _, step = self.panel("Fish Fountain Puzzle", pads=True)
        for frame in range(600):
            if frame == 300:
                step.Step = "Jumping to plate 3"
            rules.Show("mounts", "on safe ground")
            self.now += DT
        self.assertEqual(len(self.logged), 3, self.logged)

    def test_the_plate_line_names_rows_plates_and_presses(self):
        pads = source("ItoFishPads.as")
        for part in ("companion plates 2, 4, 6; human plates 1, 3, 5", "confirmed down ", "target ", "; human on plate ", "; washed "):
            self.assertIn(part, pads)


@unittest.skipUnless(PAKS_ROOT.is_dir(), "game not installed")
class LevelTests(unittest.TestCase):
    """The installed game: the names and numbers the rules rest on."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT / "tools"))
        import ue_assets
        paks = sorted(PAKS_ROOT.glob("*.pak"))
        load = lambda path: ue_assets.Package(*ue_assets.read_asset(paks, path))
        cls.levels = {name: load(f"Nuts/Content/Maps/Garden/FrogPond/{name}.umap") for name in ("Garden_FrogPond_BP", "Garden_FrogPond_FountainPuzzle_BP", "Garden_FrogPond_GreenhouseWindowPuzzle")}
        cls.hole = load("Nuts/Content/Blueprints/LevelSpecific/Garden/LevelActors/FrogPond/BP_FrogPond_FountainPlatformWaterHole.uasset")
        cls.raised = load("Nuts/Content/Blueprints/LevelSpecific/Garden/LevelActors/FrogPond/BP_FrogPond_FountainPlatform.uasset")
        cls.fountain = load("Nuts/Content/Blueprints/LevelSpecific/Garden/LevelActors/FrogPond/BP_ButtonActivatedFountain.uasset")

    def test_every_stretch_and_its_trigger_exist_in_the_level_scripts(self):
        names = {item["name"] for package in self.levels.values() for item in package.exports}
        table = body(source("ItoFrogPond.as"), "TArray<FItoPondStretch> Stretches()") + body(source("ItoFrogPond.as"), "FItoPondStretch Current()")
        points = re.findall(r'MakeStretch\("([^"]+)", "([^"]+)", "([^"]+)"\)', table)
        self.assertEqual(len(points), 10)
        for point, _, advance in points:
            self.assertIn(point + "__ProgressPoint", names, point)
            for trigger in re.findall(r"\w+Trigger\w*", advance):
                self.assertIn(trigger, names, trigger)

    def test_the_plates_have_the_button_the_press_is_read_from(self):
        found = {item["name"]: index + 1 for index, item in enumerate(self.fountain.exports)}
        button = self.fountain.values(found["Button_GEN_VARIABLE"])
        self.assertAlmostEqual(button["RelativeLocation"][2], -170, delta=0.1)
        defaults = self.fountain.values(found["Default__BP_ButtonActivatedFountain_C"])
        self.assertEqual((defaults["PressedHeightDelta"], defaults["FillTime"], defaults["Clear Time"]), (-50.0, 5.0, 1.0))
        self.assertAlmostEqual(defaults["WhenToGetDangerous"], 0.8, places=3)
        self.assertAlmostEqual(defaults["WaterImpactDisableDelay"], 1.2, places=3)

    def test_the_level_places_six_plates_and_two_dismount_places(self):
        package = self.levels["Garden_FrogPond_BP"]
        self.assertEqual(len(package.exports_of_class("BP_ButtonActivatedFountain_C")), 6)
        self.assertEqual(len(package.exports_of_class("BP_JumpingFrogDismountTrigger_C")), 2)

    def test_each_hole_raises_the_plate_of_the_same_height_rank(self):
        package = self.levels["Garden_FrogPond_FountainPuzzle_BP"]
        values = {package.path(index): package.values(index) for index in range(1, len(package.exports) + 1) if package.path(index).count(".") <= 3}
        height = lambda path: values[values[path]["RootComponent"]]["RelativeLocation"][2]
        holes = sorted((path for path, found in values.items() if "Platform" in found and "FountainPlatformWaterHole" in path.split(".")[-1]), key=height)
        plates = sorted((path for path, found in values.items() if "NiagaraWaterBeamComp" in found and path.count(".") == 2), key=height)
        self.assertEqual(len(plates), 7)
        self.assertEqual([values[path]["Platform"] for path in holes], plates)
        self.assertEqual([bool(values[path].get("RiseAutomatically")) for path in plates], [False, True] + [False] * 5)

    def test_a_hole_never_fills_and_the_plate_has_the_part_that_rises(self):
        part = next(self.hole.values(i) for i, item in enumerate(self.hole.exports, 1) if item["name"] == "WaterHoseImpactComponent_GEN_VARIABLE")
        self.assertEqual((part["FillSpeed"], part["DecaySpeed"]), (0.0, 0.0))
        self.assertIn("Platform_GEN_VARIABLE", [item["name"] for item in self.raised.exports])
        self.assertIn('USceneComponent::Get(Plate, n"Platform")', source("ItoFountain.as"))


class Handles:
    """The shipped window handles and the shipped task lease: who holds a side, what the companion is busy with, frame by frame."""

    def __init__(self, human="Cody"):
        self.now, self.log, self.waiting, self.ticking = 100.0, [], False, False
        self.people = {name: NS(name=name, bIsControlledByCutscene=False, dead=False, parent=None, GetAttachParentActor=None, OtherPlayer=None) for name in ("May", "Cody")}
        for name, other in (("May", "Cody"), ("Cody", "May")):
            person = self.people[name]
            person.OtherPlayer, person.GetAttachParentActor = self.people[other], (lambda person=person: person.parent)
        self.human, self.companion = self.people[human], self.people[human].OtherPlayer
        self.state = NS(JoinTarget=None, JoinSince=-100.0, JoinSeen=-100.0, bJoinCleared=False, JoinBlockedAt=-100.0)
        self.task, self.asked = None, False
        assist = source("ItoAssist.as")
        lease, _ = subset.load(assist[assist.index("namespace ItoAssist\n"):], ["IsJoinPending", "NoteJoinBlocked", "IsFreeToJoin", "MakeRoomForJoin", "EndJoin"], subset.Names("ItoAssist", {}), {
            "UItoAssistState": NS(Get=lambda: self.state), "Now": lambda: self.now, "IsBusy": lambda: self.task is not None, "Describe": lambda: self.task, "RequestRelease": self.ask,
            "RequestLetGo": lambda _: None, "ForceClear": self.clear, "ItoLog": NS(Info=lambda *_: None, Describe=lambda _: "window")})
        self.assist = NS(**lease, ReportMechanism=lambda *_: None, HoldsPosition=lambda _: False, SeparatedPuzzle=lambda: None)
        self.sides = {id(person): None for person in self.people.values()}
        outer = self

        class Sides:
            def __getitem__(self, person):
                return outer.sides[id(person)]

        self.actor, _ = subset.load(patched("Vino/Interactions/DoubleInteractionActor.as"), ["ItoWaitsForPartner", "ItoKeepWaiting", "ItoTickPendingJoin", "ItoTakeOtherSide", "ItoJoinCompanion"],
                                    subset.Names("Own", {}), {
            "ActiveInteractions": Sides(), "bWaitingForComplete": False, "bTurnOffTickWhenNotWaiting": True, "ItoJoinAfter": 0.0, "ItoCompanionWait": 0.0, "this": self,
            "LeftInteraction": "left", "RightInteraction": "right", "ItoAssist": self.assist, "Game": NS(GetMay=lambda: self.people["May"], GetCody=lambda: self.people["Cody"], IsInLoadingScreen=lambda: False),
            "Time": NS(GetRealTimeSeconds=lambda: self.now), "ItoMinigames": NS(MinigameAt=lambda *_: None), "ItoConfig": NS(IsOn=lambda _: True, AutoCompanion=0),
            "ItoSolo": NS(IsSessionActive=lambda: True, GetHuman=lambda: self.human, ShouldAdapt=lambda *_: True, ReportPending=lambda _, why: self.log.append(str(why))),
            "ItoLog": NS(Info=lambda *_: None, PlayerName=lambda who: who.name, Describe=lambda _: "window"), "IsPlayerDead": lambda who: who.dead,
            "SetActorTickEnabled": self.tick_on, "OnInteractionUsed": lambda side, who: self.sides.__setitem__(id(who), side)})

    def tick_on(self, on):
        self.ticking = on

    def ask(self):
        self.asked = True

    def clear(self, _):
        self.task = None

    def use(self, side="left"):
        self.sides[id(self.human)] = side
        self.actor["ItoTakeOtherSide"](side, self.human)
        self.actor["ItoKeepWaiting"]()

    def run(self, seconds, each=lambda: None):
        for _ in range(int(seconds / DT)):
            self.now += DT
            each()
            if self.ticking:
                self.actor["ItoTickPendingJoin"]()
                self.ticking = False
                self.actor["ItoKeepWaiting"]()

    def joined(self):
        return self.sides[id(self.companion)]


class DoubleHandleTests(unittest.TestCase):
    """Log 082, ITO-9VLFBZ: Cody holds the greenhouse window and May goes on watering a flower that never fills."""

    def test_a_free_companion_takes_the_other_side_at_once(self):
        for human in ("May", "Cody"):
            for side, other in (("left", "right"), ("right", "left")):
                handles = Handles(human)
                handles.use(side)
                self.assertEqual(handles.joined(), other)
                self.assertFalse(handles.ticking)

    def test_a_busy_companion_leaves_its_task_and_comes(self):
        for human in ("May", "Cody"):
            handles = Handles(human)
            handles.task = "GardenAbilityWater"
            handles.use()
            self.assertIsNone(handles.joined())
            self.assertTrue(handles.ticking and handles.asked and handles.assist.IsJoinPending())
            handles.run(3)
            self.assertEqual(handles.joined(), "right", human)
            self.assertFalse(handles.assist.IsJoinPending())

    def test_a_dead_companion_comes_after_its_respawn(self):
        handles = Handles()
        handles.companion.dead = True
        handles.use()
        handles.run(4)
        self.assertIsNone(handles.joined())
        handles.companion.dead = False
        handles.run(0.2)
        self.assertEqual(handles.joined(), "right")

    def test_cody_leaves_the_plant_before_he_takes_the_handle(self):
        handles = Handles("May")
        handles.assist.NoteJoinBlocked()
        handles.use()
        handles.run(2, handles.assist.NoteJoinBlocked)
        self.assertIsNone(handles.joined())
        handles.run(1)
        self.assertEqual(handles.joined(), "right")

    def test_a_rider_arrives_and_gets_off_first(self):
        handles = Handles()
        handles.task, handles.companion.parent = "FrogRide", "frog"
        handles.use()
        handles.run(6)
        self.assertEqual((handles.task, handles.joined()), ("FrogRide", None))
        handles.task = handles.companion.parent = None
        handles.run(0.2)
        self.assertEqual(handles.joined(), "right")

    def test_a_human_who_lets_go_is_not_joined(self):
        handles = Handles()
        handles.task = "GardenAbilityWater"
        handles.use()
        handles.sides[id(handles.human)] = None
        handles.run(3)
        self.assertIsNone(handles.joined())
        self.assertFalse(handles.ticking)
        self.assertFalse(handles.assist.IsJoinPending())

    def test_no_automatic_task_starts_while_the_human_waits(self):
        acquire = body(source("ItoAssist.as"), "bool Acquire(")
        self.assertIn("if (Mode == EItoAssistMode::Auto && IsJoinPending() && State.JoinTarget != Mechanism)\n\t\t\treturn false;", acquire)
        tick = body(source("ItoGarden.as"), "void TickActive(")
        self.assertLess(tick.index("if (StayInJoy() || YieldsToJoin())"), tick.index("IsHeldBack(Human)"))
        self.assertIn("ItoGardenPlant::AskToLeave(Plants.CurrentPlant);", body(source("ItoGarden.as"), "bool YieldsToJoin("))
        self.assertIn("if (!ItoAssist::IsFreeToJoin())", patched("Vino/Interactions/DoubleInteractComponent.as"))


class ClimbTests(unittest.TestCase):
    """The flowers above the window climb, with May on the planks at -30813."""

    def climb(self):
        self.left = []
        self.cody = NS(at=V(50484, 9889, -33000), grounded=True)
        edits = source("ItoGarden.as")
        for name in ("bClimbed", "ClimbedSince"):
            edits = edits.replace(f"\t{name} = ", f"\tOwn.{name} = ")
        self.own = NS(bClimbed=False, ClimbedSince=-1.0)
        text = edits.replace("ClimbedSince < 0.f", "Own.ClimbedSince < 0.f").replace("Now - ClimbedSince", "Now - Own.ClimbedSince").replace("if (bClimbed && ItoAssist", "if (Own.bClimbed && ItoAssist")
        found, _ = subset.load(text, ["NoteClimb"], subset.Names("Local", {}), {
            "Own": self.own, "Player": NS(IsMay=lambda: True, ActorLocation=V(49444, 9039, -30813)), "HumanLocation": lambda human: human.at, "Cast": lambda _, thing: thing,
            "UHazeMovementComponent": NS(Get=lambda human: NS(IsGrounded=lambda: human.grounded)), "IsEndless": lambda actor: actor == "flower",
            "ItoAssist": NS(HoldsPosition=lambda _: not self.left, StationAnchor=lambda: "flower", LeavePosition=self.left.append)})
        self.now = 10.0

        def run(seconds):
            for _ in range(int(seconds / DT)):
                self.now += DT
                found["NoteClimb"](self.cody, self.now)
        return run

    def test_the_watering_lasts_until_the_human_stands_at_her_height(self):
        run = self.climb()
        run(5)
        self.assertFalse(self.own.bClimbed, "he stands on a lily far below")
        self.cody.at, self.cody.grounded = V(50848, 7613, -30700), False
        run(5)
        self.assertFalse(self.own.bClimbed, "he swings: the flower still holds the swing")
        self.cody.at, self.cody.grounded = V(51489, 5194, -30803), True
        run(1.5)
        self.assertTrue(self.own.bClimbed)
        self.assertEqual(len(self.left), 1, "the position by the flower ends as well")
        self.cody.grounded = False
        run(1)
        self.assertTrue(self.own.bClimbed, "a hop at the window changes nothing")
        self.cody.at = V(50484, 9889, -33000)
        run(0.1)
        self.assertFalse(self.own.bClimbed, "he fell back: the climb starts again")


class SprayerSoilTests(unittest.TestCase):
    """Log 082, ITO-G39LBX: Cody was sent to the pivot of the soil, 390 uu under the earth, and fell for ever."""
    PIVOT, EARTH = V(-12078.6, 13405.9, 50807), 51202.0

    def surface(self, covered=lambda point: False):
        mesh = NS(WorldLocation=self.PIVOT)

        def trace(start, end, *_):
            over = abs(start.X - self.PIVOT.X) < 1060 and abs(start.Y - self.PIVOT.Y) < 1376
            hit = over and start.Z > self.EARTH > end.Z
            space["Hit"] = NS(bBlockingHit=hit, Component="paving" if covered(start) else mesh, ImpactPoint=V(start.X, start.Y, self.EARTH))
            return hit
        text = source("ItoGardenForms.as").replace("System::GetComponentBounds(Soil.SoilMesh, Origin, Extent, Radius);", "Origin = Bounds.Origin;\n\t\tExtent = Bounds.Extent;").replace(
            "\t\tFHitResult Hit;\n\t\tif (!System::LineTraceSingle(FVector(Point.X", "\t\tif (!System::LineTraceSingle(FVector(Point.X").replace("EDrawDebugTrace::None", "0").replace(
            "FVector Point, FVector& OutTop)", "FVector Point)").replace("\t\tOutTop = Hit.ImpactPoint;", "\t\tOut.Top = Hit.ImpactPoint;")
        found, space = subset.load(text[text.index("namespace ItoGardenForms\n"):], ["SoilSurface"], subset.Names("Own", {}), {
            "System": NS(LineTraceSingle=trace), "Bounds": NS(Origin=V(-12071, 13403, 51196), Extent=V(1060, 1376, 6.5)), "Game": NS(GetMay=lambda: 1, GetCody=lambda: 2),
            "ETraceTypeQuery": NS(Visibility=0), "Hit": None, "Out": NS(Top=None)})
        return (lambda x, y: found["SoilSurface"](NS(SoilMesh=mesh), None, V(x, y, 0))), space

    def test_the_entry_is_on_the_earth_and_never_on_covered_or_outside_places(self):
        find, space = self.surface(lambda point: point.Y < 12200)
        self.assertTrue(find(-12460, 12600))
        self.assertEqual(space["Out"].Top.Z, self.EARTH)
        self.assertFalse(find(-12460, 12064), "paving covers this edge")
        self.assertFalse(find(-20000, 12600))

    def test_a_sprayer_under_the_earth_is_put_back_on_it(self):
        state = NS(bFooting=False, FootingAt=-100.0, Footing=V())
        plant = NS(ActorLocation=V(-12460, 12600, self.EARTH), MovementComp=NS(StopMovement=lambda: None))
        plant.SetActorLocation = lambda place: setattr(plant, "ActorLocation", place)
        over = lambda: abs(plant.ActorLocation.X - self.PIVOT.X) < 1060

        def surface(_soil, _plant, point, top=None):
            space["Top"] = V(point.X, point.Y, self.EARTH)
            return over()
        text = source("ItoGardenForms.as").replace("SoilSurface(Soil, Plant, Here, Top);", "SoilSurface(Soil, Plant, Here);\n\t\tTop = Found();", 1)
        found, space = subset.load(text[text.index("namespace ItoGardenForms\n"):], ["KeepOnSoil"], subset.Names("Own", {}), {
            "SoilSurface": surface, "Found": lambda: space["Top"], "ItoLog": NS(Warning=lambda *_: None, Location=lambda _: "")})
        keep = lambda now: found["KeepOnSoil"](state, plant, None, now)
        keep(10.0)
        self.assertTrue(state.bFooting)
        plant.ActorLocation = V(-12460, 12600, 50816)
        keep(10.3)
        self.assertEqual(plant.ActorLocation.Z, self.EARTH)
        plant.ActorLocation = V(-9000, 12600, 48620)
        keep(10.6)
        self.assertEqual((plant.ActorLocation.X, plant.ActorLocation.Z), (-12460, self.EARTH), "fallen past the edge: back to the last place")
        plant.ActorLocation = V(-12500, 12600, self.EARTH + 5)
        keep(10.9)
        self.assertEqual(plant.ActorLocation.X, -12500, "on the earth it is left alone")

    def test_the_landing_is_never_applied_from_below_and_the_place_stays_the_same(self):
        garden = source("ItoGarden.as")
        enter = body(garden, "void EnterBed(")
        self.assertLess(enter.index("Player.ActorLocation.Z < Soil.Z - 60.f"), enter.index("Bed.SoilComp.GroundPounded(Player);"))
        entry = body(garden, "bool WashedEntry(")
        self.assertNotIn("SoilMesh.WorldLocation.Z", entry)
        self.assertLess(entry.index("OutEntry = EntryPlace;"), entry.index("NextUnsown("), "the place does not walk along with May")
        self.assertIn("HumanLocation(Human).Z < Soil.SoilMesh.WorldLocation.Z - 300.f", body(garden, "bool IsPaintJob("))
        self.assertIn("KeepOnSoil(State, Plant, Colors.ActiveSoil, Now);", body(source("ItoGardenForms.as"), "bool SteerSeeds("))

    def test_the_place_is_kept_off_the_rim(self):
        found, _ = subset.load(source("ItoGarden.as"), ["InsideArea"], subset.Names("Own", {}), {"FMath": NS(Max=max, Clamp=lambda x, low, high: min(max(x, low), high))})
        place = found["InsideArea"](V(-12460, 12064, 0), self.PIVOT, V(1056, 1375, 409))
        self.assertEqual((place.X, round(place.Y)), (-12460, 12181))


if __name__ == "__main__":
    unittest.main()
