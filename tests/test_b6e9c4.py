"""B6E9C4: the companion crosses the last Snow Globe passages by itself. The shipped wall climb, vortex, rail hook, cabin, key, ski-lift,
gate lever and ice wall rules run as AngelScript (as_subset) on the placed geometry and the original movement constants; runtime is tested manually.
"""
import math
import re
import unittest
from types import SimpleNamespace as NS

import as_subset as subset
import test_a9d4e7 as town
import test_e8a4f2 as full
from test_c9e4b7 import Named, nothing
from test_spaced_out_sidescroller import added, body, original, patched, source

V = subset.Vector
V.Yaw = property(lambda self: math.degrees(math.atan2(self.Y, self.X)))
SHAFT, CLIMB = "ItoWallClimb.as", "ItoWallClimbCapability.as"
TRAIL, CROSS = "ItoVortex.as", "ItoVortexCapability.as"
HOOKS, RIDE = "ItoRailHooks.as", "ItoRailHooksCapability.as"
CABIN, BOARD = "ItoCabin.as", "ItoCabinCapability.as"
TURNS, TAKE = "ItoPassage.as", "ItoPassageCapability.as"
MEET, LAUNCH = "ItoIceMeet.as", "ItoIceMeetCapability.as"
KEY, WINDUP = "Cake/LevelSpecific/Clockwork/Windup/WindupKeyActor.as", "Cake/Interactions/Windup/WindupActor.as"
BAR = "Cake/LevelSpecific/SnowGlobe/SkiLift/PlayerSkiLiftBarInteractionCapability.as"
VORTEX = "Vino/Movement/Capabilities/Swimming/Vortex/SwimmingVortexSettings.as"
full.ENUMS.update(subset.enums(source(TRAIL), source(HOOKS), source(CABIN), source(TURNS), source(MEET)))
ENUMS = full.ENUMS
NODE, STAGE, PHASE = ({name.split("::")[1]: value for name, value in ENUMS.items() if name.startswith(kind)} for kind in ("EItoVortexNode::", "EItoHookStage::", "EItoCabinPhase::"))
GRAVITY, RUN, AIR_LERP, RADIUS = 2940.0, 800.0, 2500.0, 40.0
FLOOR_JUMP, AIR_JUMP, WALL_AWAY, WALL_UP = 1300.0, 1620.0, 950.0, 1450.0
flat = town.flat
FRAME = V(0, 0, -50000)  # where the game streams the forest and the mountain, measured against log 073


def W(x, y, z):
    """A place of the level file in the running level."""
    return V(x, y, z) + FRAME


def shared(file):
    """The shared state of a module with the values its class declares."""
    text = re.search(r"^class UIto\w+State : UObjectTickable\n\{(.*?)^\}", source(file), re.M | re.S).group(1)
    state = NS()
    for kind, name, value in re.findall(r"^\t([\w<>]+) (\w+)(?: = ([^;]+))?;$", text, re.M):
        if kind.startswith("TArray"):
            found = subset.Array()
        elif kind == "FVector":
            found = V()
        elif kind == "FString":
            found = subset.Text(value.strip('"'))
        elif value in ("", "nullptr"):
            found = None
        else:
            found = {"true": True, "false": False}.get(value, ENUMS.get(value))
            found = (float(value.rstrip("f")) if kind == "float" else int(value)) if found is None else found
        setattr(state, name, found)
    return state


class Box:
    """A solid block of the level: its top carries, its sides stop."""

    def __init__(self, low, high):
        self.low, self.high = V(*low), V(*high)

    def over(self, at, grow=0.0):
        return self.low.X - grow < at.X < self.high.X + grow and self.low.Y - grow < at.Y < self.high.Y + grow

    def hit(self, start, end):
        """(share of the way, normal) of the first face a segment enters."""
        near, normal, far = 0.0, None, 1.0
        for axis in "XYZ":
            a, way = getattr(start, axis), getattr(end, axis) - getattr(start, axis)
            low, high = getattr(self.low, axis), getattr(self.high, axis)
            if abs(way) < 1e-9:
                if not low < a < high:
                    return None
                continue
            first, last = sorted(((low - a) / way, (high - a) / way))
            if first > near:
                near, normal = first, V(**{axis.lower(): -1.0 if way > 0 else 1.0})
            far = min(far, last)
        return (near, normal) if normal is not None and near < far else None


class Course(full.Stage):
    """Two characters over blocks, with the original run, double jump and air control. Speed scales them all, as the Movement Speed cheat does."""

    MODULE = OWN = LOOP = ""
    LIVE = ()

    def __init__(self, human="May", automatic=True, speed=1.0, solo=True):
        super().__init__(human, automatic)
        self.speed, self.solo, self.loading, self.busy, self.boxes, self.placed = speed, solo, False, False, [], []
        self.state = shared(self.MODULE)
        for player in self.players.values():
            player.charge = False
            player.again, player.wall, player.point, player.ActorRotation, player.CapsuleComponent = False, None, None, NS(Yaw=0.0), NS(WorldLocation=V())
            player.ActorForwardVector, player.ActorRightVector = V(1, 0, 0), V(0, 1, 0)
        if hasattr(self.state, "Frame"):
            self.state.Frame = FRAME
        self.build()
        scope = {**self.stage_scope(), **self.more()}
        text = source(self.MODULE)
        self.rules = NS(**{**subset.constants(text), **{name: subset.Text(value) for name, value in re.findall(r'const FString (\w+) = "([^"]*)";', text)},
                           **full.rules(self.MODULE, self.OWN, scope={**scope, f"U{self.OWN}State": NS(Get=lambda: self.state)})})
        live = {**scope, **vars(self.rules), f"U{self.OWN}State": NS(Get=lambda: self.state), **self.stubs()}
        self.rules.__dict__.update(self.stubs())
        self.rules.__dict__.update(full.rules(self.MODULE, self.OWN, list(self.LIVE), live))
        self.load_stage(self.LOOP, {**scope, self.OWN: self.rules, f"U{self.OWN}State": NS(Get=lambda: self.state)})
        for thing in [*vars(self.state).values(), getattr(self, "volume", None)]:
            if isinstance(thing, Named):
                thing.IsActorBeingDestroyed = lambda: False
        self.state.Name, self.state.IsActorBeingDestroyed = NS(ToString=lambda: subset.Text("state")), lambda: False
        self.instances[self.human.who]["OnActivated"](None)

    def build(self):
        raise NotImplementedError

    def more(self):
        return {}

    def stubs(self):
        return {"Resolve": lambda state, *_: True}

    def base(self):
        found = super().base()
        found["ItoSolo"] = NS(IsHuman=lambda p: self.solo and p is self.human, IsCompanion=lambda p: self.solo and p is self.companion, ShouldAdapt=lambda *_: self.solo, IsSessionActive=lambda: self.solo)
        return found

    def scope(self):
        scope = super().scope()
        scope["ItoAssist"].__dict__.update(IsBusy=lambda: self.busy)
        scope["ItoMechanisms"] = NS(FrameOf=self.frame_of)
        move = scope["ItoCompanionMove"]

        def ask(**what):
            if self.intent is not None:
                self.intent.__dict__.update(what)

        move.Press = lambda _, action, seconds: ask(press=str(action))
        move.AirJump = lambda _: ask(again=True)
        move.Ride = lambda _, rise, turn: ask(rise=rise, turn=turn)
        scope["ActionNames"] = NS(PrimaryLevelAbility="magnet", MovementJump="jump", MovementDash="dash", SwingJump="swing jump")
        scope["BIG_NUMBER"], scope["Grappler"] = 1e30, None
        scope["ItoSwim"] = NS(InWater=lambda p: p.mode in ("swim", "pillar", "dash"), InVortex=lambda p: p.mode in ("pillar", "dash"), Steers=lambda p: p.mode == "swim")
        scope["ItoSwingAssist"] = NS(IsSwinging=lambda p: p.point is not None, PointOf=lambda p: p.point, CanTake=self.can_take, JumpsWell=JUMPS["JumpsWell"], SpotUnder=self.spot_under)
        scope["USwingingComponent"] = NS(Get=lambda p: p.swing)
        return scope

    def stage_scope(self):
        scope = super().stage_scope()
        scope["ItoCrane"].IsEngaged = lambda: False
        for player in self.players.values():
            player.swing = NS(ItoAssignedPoint=None, GetSwingAnglePercentage=lambda p=player: abs(getattr(p, "angle", 0.0)) / 60.0)
        return scope

    def frame_of(self, level, actor, placed, out):
        out.X, out.Y, out.Z = FRAME.X, FRAME.Y, FRAME.Z
        return True

    def game(self):
        return NS(GetMay=lambda: self.players["May"], GetCody=lambda: self.players["Cody"], IsInLoadingScreen=lambda: self.loading)

    def can_take(self, player, point, _):
        return player.mode != "swing" and (player.ActorLocation + V(0, 0, 88)).Distance(point.WorldLocation) < 1300

    def spot_under(self, player, point, _, spot):
        at = point.WorldLocation - V(0, 0, 900)
        spot.X, spot.Y, spot.Z = at.X, at.Y, at.Z
        return True

    def teleport(self, player, spot):
        super().teleport(player, spot)
        player.wall = player.point = None
        self.placed.append((player.who, self.state.Step, round(spot.Z)))

    # -- the level

    def trace_floor(self, top, bottom, *rest):
        best = min((hit for hit in (box.hit(top, bottom) for box in self.boxes) if hit), key=lambda hit: hit[0], default=None)
        if best is None:
            return False
        rest[4].bBlockingHit, rest[4].ImpactNormal, rest[4].ImpactPoint = True, best[1], top + (bottom - top) * best[0]
        return True

    def floor(self, at, under=60.0):
        """The highest floor not more than a step over the feet."""
        return max((box.high.Z for box in self.boxes if box.over(at) and box.high.Z <= at.Z + under), default=None)

    def walls(self, at):
        """The character pushed out of every wall it entered, and the normal of the last one."""
        normal = None
        for box in self.boxes:
            if box.high.Z < at.Z + 46 or box.low.Z > at.Z + 170 or not box.over(at, RADIUS):
                continue
            ways = [(at.X - (box.low.X - RADIUS), V(-1, 0, 0)), ((box.high.X + RADIUS) - at.X, V(1, 0, 0)), (at.Y - (box.low.Y - RADIUS), V(0, -1, 0)), ((box.high.Y + RADIUS) - at.Y, V(0, 1, 0))]
            depth, normal = min(ways, key=lambda way: way[0])
            at = at + normal * depth
        return at, normal

    # -- one frame

    def wish(self, player):
        return self.stick(player) * RUN * self.speed

    def leap(self, player):
        intent = self.intent if player is self.companion else player.goal
        if intent is None or not intent.jump:
            return
        if player.mode == "ground":
            player.mode, player.again = "air", intent.jump == 2
            player.velocity = self.wish(player) + V(0, 0, FLOOR_JUMP)
        intent.jump = 0

    def pressed(self, player, action):
        intent = self.intent if player is self.companion else None
        if intent is None or intent.press != action:
            return False
        intent.press = None
        return True

    def step(self, player):
        self.leap(player)
        if player.mode == "ground":
            at, _ = self.walls(player.ActorLocation + self.wish(player) * self.dt)
            height = self.floor(at)
            if height is None or height < at.Z - 60:
                player.mode, player.again, player.velocity = "air", False, self.wish(player)
            else:
                at.Z = height
            player.ActorLocation = at
        elif player.mode == "air":
            self.fall(player)

    def fall(self, player):
        if player.charge and player is self.companion and getattr(self.intent, "again", False):
            player.again, player.charge = True, False
        if player.again and player.velocity.Z <= 0:
            player.again, player.velocity = False, V(player.velocity.X, player.velocity.Y, AIR_JUMP)
        side, wish = flat(player.velocity), self.wish(player)
        if wish.Size() > 0:
            kept = (wish.GetSafeNormal().DotProduct(side.GetSafeNormal()) + 1.0) * 0.5
            wish = wish + wish.GetSafeNormal() * max(0.0, side.Size() - wish.Size()) * kept
        gap = wish - side
        side = side + gap.GetSafeNormal() * min(gap.Size(), AIR_LERP * self.dt) if wish.Size() > 0 else side
        player.velocity = V(side.X, side.Y, player.velocity.Z - GRAVITY * self.dt)
        before = player.ActorLocation
        at = before + player.velocity * self.dt
        height = self.floor(before, 5.0)
        if height is not None and player.velocity.Z <= 0 and at.Z <= height:
            player.mode, player.velocity, player.ActorLocation = "ground", V(), V(at.X, at.Y, height)
            return
        player.ActorLocation, normal = self.walls(at)
        if normal is not None:
            self.touch(player, normal)

    def touch(self, player, normal):
        player.velocity = player.velocity - normal * min(0.0, player.velocity.DotProduct(normal))

    def respawn(self, player, at):
        player.dead, player.mode, player.ActorLocation, player.velocity, player.wall, player.point = False, "ground", at, V(), None, None

    def kill(self, player):
        player.dead, player.velocity = True, V()

    def tick(self):
        self.play()
        for player in self.players.values():
            if not player.dead and not getattr(player, "scripted", False):
                self.step(player)
            player.movement.Velocity = player.velocity
            player.ActorVelocity = player.velocity
            player.CapsuleComponent.WorldLocation = player.ActorLocation + V(0, 0, 88)
        self.world()
        if self.solo:
            self.instances[self.human.who]["TickActive"](self.dt)
        self.now += self.dt

    def play(self):
        pass

    def world(self):
        pass

    def trace(self):
        at = {who: f"{p.mode} ({p.ActorLocation.X:.0f}, {p.ActorLocation.Y:.0f}, {p.ActorLocation.Z:.0f})" for who, p in self.players.items()}
        return f"\n{self.state.Step or 'idle'}; {at}; placed {self.placed}\n" + "\n".join(self.log[-18:])


JUMPS = subset.load(source("ItoSwingAssist.as"), ["JumpsWell", "NoteApproach"], subset.Names("ItoSwingAssist", ENUMS), {"Now": lambda: 100.0})[0]


# ------------------------------------------------------------------ the wall jump past the wooden door

class Shaft(Course):
    """The forest shaft `WallJumpVolume_1` (SnowGlobe_Forest): two walls 503 uu apart, floor at 9926, ledge over the lower one at 11447."""

    MODULE, OWN, LOOP, LIVE = SHAFT, "ItoWallClimb", CLIMB, ("CarriesClimber",)
    FOOT, LEDGE = V(-68304, -56640, 9926), V(-68304, -57150, 11447)

    def build(self):
        self.boxes = [Box((-69500, -60000, 9000), (-66000, -50000, 9926)), Box((-69500, -56387, 9000), (-67900, -55800, 12150)), Box((-69500, -58164, 9000), (-67900, -56890, 11447))]
        self.volume, self.slides, self.climb_at, self.up_at = Named("WallJumpVolume_1"), 0, self.now + 0.5, self.now + 5.0
        for player in self.players.values():
            player.ActorLocation = V(-67500, -56640, 9926)
            player.slide = NS(IsSliding=lambda p=player: p.mode == "slide", ActiveWallJumpVolumes=subset.Array(), NormalPointingAwayFromWall=V())
            player.grab = NS(IsCurrentState=lambda state, p=player: state == "hang" and p.mode == "hang")
        self.human.ActorLocation, self.human.scripted = V(self.FOOT.X, self.FOOT.Y, 9926), True

    def more(self):
        return {"UCharacterWallSlideComponent": NS(Get=lambda p: p.slide), "ULedgeGrabComponent": NS(Get=lambda p: p.grab), "ELedgeGrabStates": NS(Hang="hang"), "ItoShaftSlideSettings": "slow",
                "LastStand": V()}

    def play(self):
        human = self.human
        if not getattr(human, "scripted", False) or human.dead:
            return
        if self.climb_at <= self.now < self.up_at:
            human.mode, human.slide.ActiveWallJumpVolumes = "slide", subset.Array([self.volume])
            human.ActorLocation = V(-68304, -56430, 10100 + 1200 * (self.now - self.climb_at) / (self.up_at - self.climb_at))
        elif self.now >= self.up_at:
            human.mode, human.ActorLocation = "ground", V(self.LEDGE.X, self.LEDGE.Y, self.LEDGE.Z)

    def touch(self, player, normal):
        super().touch(player, normal)
        box = next(box for box in self.boxes if box.over(player.ActorLocation, RADIUS + 1) and box.high.Z > player.ActorLocation.Z + 46)
        if box.high.Z - player.ActorLocation.Z < 170 and box.high.Z < 11500 and player.velocity.Z < 400:
            player.mode, player.wall, player.velocity = "hang", normal, V()
        elif player.velocity.Z < 250 and self.stick(player).DotProduct(normal) < -0.5:
            player.mode, player.wall, player.slide.NormalPointingAwayFromWall, player.velocity = "slide", normal, normal, V()
            self.slides += 1

    def step(self, player):
        if player.mode == "slide":
            intent = self.intent
            if intent is not None and intent.wall:
                intent.wall = False
                player.mode, player.velocity = "air", player.wall * WALL_AWAY + V(0, 0, WALL_UP)
                return
            player.ActorLocation = player.ActorLocation - V(0, 0, (10.0 if player.settings else 300.0) * self.dt)
            if self.floor(player.ActorLocation) is not None and player.ActorLocation.Z <= self.floor(player.ActorLocation) + 2:
                player.mode = "ground"
            return
        if player.mode == "hang":
            if self.pressed(player, "jump"):
                player.mode, player.ActorLocation = "ground", V(player.ActorLocation.X, player.ActorLocation.Y, 11447) - player.wall * 120.0
            return
        super().step(player)

    def up(self):
        player = self.companion
        return player.mode == "ground" and player.ActorLocation.Z > 11400 and not self.state.bClimbing


class WallJumpTests(unittest.TestCase):
    """Past the wooden door the companion used to be regrouped once the human was up."""

    def test_the_companion_climbs_with_its_own_wall_jumps(self):
        for human in ("May", "Cody"):
            for speed in (1.0, 3.0):
                shaft = Shaft(human, speed=speed)
                self.assertTrue(shaft.run(30, shaft.up), shaft.trace())
                self.assertEqual(shaft.placed, [], shaft.trace())
                self.assertGreaterEqual(shaft.slides, 2, "confirmed wall contacts")
                self.assertGreaterEqual(sum("Wall Jumping" in line for line in shaft.log), 1)
                self.assertFalse(shaft.companion.settings, "the slow slide ends with the climb")
                self.assertIn("stands on the ledge", str(shaft.state.Outcome))
                self.assertIsNone(shaft.station["SeparatedPuzzle"](), "Smart Follow has the companion again")

    def test_it_follows_while_the_human_still_climbs(self):
        shaft = Shaft()
        shaft.up_at = shaft.now + 60
        self.assertTrue(shaft.run(12, lambda: shaft.companion.ActorLocation.Z > 11000), shaft.trace())
        self.assertFalse(shaft.state.bHasLedge)
        self.assertTrue(shaft.rules.CarriesClimber(shaft.companion), "no other rule judges its height")

    def test_three_falls_end_on_the_ledge_and_not_before(self):
        shaft = Shaft()
        strong = globals()["WALL_UP"]
        try:
            globals()["WALL_UP"] = 0.0
            self.assertTrue(shaft.run(60, shaft.up), shaft.trace())
        finally:
            globals()["WALL_UP"] = strong
        self.assertEqual([who for who, _, _ in shaft.placed], ["Cody"], shaft.trace())
        self.assertGreater(len([line for line in shaft.log if "fell back" in line]) + (shaft.state.Falls >= 3), 0)

    def test_death_restart_unload_and_the_option(self):
        shaft = Shaft()
        self.assertTrue(shaft.run(12, lambda: shaft.companion.ActorLocation.Z > 10600), shaft.trace())
        shaft.kill(shaft.companion)
        shaft.run(0.5)
        self.assertFalse(shaft.state.bClimbing)
        shaft.respawn(shaft.companion, V(-67500, -56640, 9926))
        self.assertTrue(shaft.run(30, shaft.up), "it climbs again after its respawn" + shaft.trace())
        for change in (lambda s: setattr(s.human, "bIsControlledByCutscene", True), lambda s: setattr(s, "loading", True), lambda s: setattr(s.volume, "loaded", False), lambda s: s.kill(s.human)):
            shaft = Shaft()
            self.assertTrue(shaft.run(12, lambda: shaft.companion.ActorLocation.Z > 10600), shaft.trace())
            change(shaft)
            shaft.run(0.2)
            self.assertFalse(shaft.state.bClimbing)
            self.assertFalse(shaft.state.bHasFoot, "nothing is kept from a shaft that ended")
            self.assertFalse(shaft.companion.settings)
        for off in (Shaft(automatic=False), Shaft(solo=False)):
            off.run(12)
            self.assertFalse(off.state.bClimbing)
            self.assertIsNone(off.intent)

    def test_a_switch_in_the_middle_leaves_both_free(self):
        shaft = Shaft()
        self.assertTrue(shaft.run(12, lambda: shaft.companion.ActorLocation.Z > 10600), shaft.trace())
        climber = shaft.companion
        height = climber.ActorLocation.Z
        shaft.switch()
        self.assertFalse(shaft.state.bClimbing)
        self.assertFalse(climber.settings, "the new human slides at the original speed")
        self.assertEqual(climber.ActorLocation.Z, height, "the switch moves nobody")
        self.assertIsNone(shaft.station["SeparatedPuzzle"]())

    def test_the_rules_on_the_other_shafts(self):
        rules = full.rules(SHAFT, "ItoWallClimb")
        self.assertTrue(rules["IsClimb"](V(98206, -15266, 8884), V(96330, -15778, 10545)), "the ice cave")
        self.assertFalse(rules["IsClimb"](V(), V(0, 0, 300)))
        self.assertTrue(rules["IsWallPair"](V(0, 1, 0), V(0, -1, 0), 503))
        self.assertFalse(rules["IsWallPair"](V(0, 1, 0), V(1, 0, 0), 503))
        self.assertFalse(rules["IsWallPair"](V(0, 1, 0), V(0, -1, 0), 1500))


# ------------------------------------------------------------------ the vortex pillars

class Pillars(Course):
    """The lake's course from SafeLanding3 over BP_Vortex3, 4, 10, 11, 12 and 13 to SafeLanding_1, with the original pillar and dash."""

    MODULE, OWN, LOOP = TRAIL, "ItoVortex", CROSS
    LIVE = ("PillarOf", "LowestIn", "HighestIn", "AfterSwing", "IsRunning", "CarriesRider")
    AT = {"BP_Vortex3": (103153, 8548, 6258), "BP_Vortex4": (109475, 7050, 5308), "BP_Vortex10": (108853, -327, 4503), "BP_Vortex11": (106368, -5432, 6058),
          "BP_Vortex12": (102293, -3587, 5298), "BP_Vortex13": (100898, -9302, 6758)}
    START, GOAL = V(101600, 8600, 9725), V(99200, -15200, 9340)
    SWIM = 900.0

    def build(self):
        self.settings = NS(**subset.constants(original(VORTEX)), DashDirection=V(1, 0, 0.1).GetSafeNormal())
        self.pillars = subset.Array(Named(name, ActorLocation=V(*at), CapsuleComp=NS(WorldLocation=V(at[0], at[1], at[2] + 2260), GetScaledCapsuleHalfHeight=lambda: 3600.0)) for name, at in self.AT.items())
        self.boxes = [Box((97000, 7600, 9000), (101800, 9800, 9725)), Box((97000, -17500, 8600), (100400, -14700, 9340))]
        self.hold, self.node, self.node_at, self.every, self.rides, self.last = None, 0, self.now, 5.0, [], 99
        for player in self.players.values():
            player.ActorLocation, player.dashed, player.SwimState = V(101000, 8600, 9725), 0.0, "none"
            player.swim = NS(bVortexActive=False, SwimmingState="none", SwimmingScore=0)
        self.human.scripted = True

    def more(self):
        return {"FSwimmingVortexSettings": lambda: self.settings, "FItoVortexNode": lambda: subset.Struct(Kind=0, Pillar=None, Point=None, Arrived=V(), Left=V()), "Pillars": lambda _: self.pillars,
                "USnowGlobeSwimmingComponent": NS(Get=lambda p: p.swim), "ESwimmingState": NS(VortexDash="dash", Vortex="pillar")}

    def stubs(self):
        return {**super().stubs(), "Pillars": lambda _: self.pillars}

    def play(self):
        """A human who crosses without looking back, one stop every few seconds."""
        human = self.human
        if not getattr(human, "scripted", False):
            return
        if self.now - self.node_at > self.every and self.node < min(7, self.last):
            self.node, self.node_at = self.node + 1, self.now
        if self.node in (0, 7):
            human.mode, spot = "ground", self.START if self.node == 0 else self.GOAL
        else:
            human.mode, spot = "pillar", V(*self.AT[list(self.AT)[self.node - 1]]) + V(0, 0, 4000)
        human.ActorLocation = V(spot.X, spot.Y, spot.Z)

    def pillar_at(self, at):
        return next((p for p in self.pillars if flat(p.ActorLocation - at).Size() < 400 and abs(at.Z - p.CapsuleComp.WorldLocation.Z) < 3600), None)

    def world(self):
        if not len(self.pillars):
            return
        for player in self.players.values():
            player.swim.bVortexActive = player.mode == "pillar"
            player.swim.SwimmingState = player.mode if player.mode in ("pillar", "dash") else "none"
            player.swim.SwimmingScore = 2 if player.mode == "pillar" and player.ActorLocation.Z < self.rules.LowestIn(self.pillar_at(player.ActorLocation)) - 150 else 0

    def enter(self, player):
        pillar = self.pillar_at(player.ActorLocation)
        if pillar is None or (player.mode == "dash" and self.now - player.dashed < 0.7):
            return False
        player.mode, player.velocity, player.again = "pillar", V(), False
        if player is self.companion:
            self.rides.append(pillar.Name.ToString())
        return True

    def step(self, player):
        if player.mode == "pillar":
            self.swirl(player)
        elif player.mode == "dash":
            self.dash(player)
        elif player.mode == "swim":
            intent = self.intent
            if intent is not None and self.now - intent.at < 0.3:
                player.ActorLocation = player.ActorLocation + (intent.goal - player.ActorLocation).GetSafeNormal() * self.SWIM * self.speed * self.dt
            self.enter(player)
        else:
            if player.mode == "air" and self.pressed(player, "dash"):
                player.velocity = self.stick(player) * 1600.0
            super().step(player)
            if player.mode == "air" and not self.enter(player) and player.ActorLocation.Z < 4000:
                player.mode = "swim"

    def swirl(self, player):
        if not len(self.pillars):
            return
        pillar, intent = self.pillar_at(player.ActorLocation), self.intent
        fresh = intent is not None and self.now - intent.at < 0.3
        rise, turn = (getattr(intent, "rise", 0.0), getattr(intent, "turn", 0.0)) if fresh else (0.0, 0.0)
        stick = RISE["RiseStick"](rise)
        speed = player.velocity.Z + (stick * self.settings.VerticalAcceleration - self.settings.VerticalDrag * player.velocity.Z) * self.dt
        player.velocity = V(0, 0, speed)
        center, height = pillar.ActorLocation, pillar.CapsuleComp.WorldLocation.Z
        at = player.ActorLocation + (flat(center) - flat(player.ActorLocation)) * min(1.0, self.settings.VortexStiffness * self.dt)
        player.ActorLocation = V(at.X, at.Y, max(height - 3590, min(height + 3590, at.Z + speed * self.dt)))
        player.ActorRotation.Yaw += turn * self.settings.RotationRate * self.dt
        if self.pressed(player, "dash") and player.swim.SwimmingScore <= 1:
            player.mode, player.dashed, self.lost = "dash", self.now, 0.0
            player.way = town.polar(player.ActorRotation.Yaw, 1.0)
            player.velocity = V()

    def dash(self, player):
        age, s = self.now - player.dashed, self.settings
        if age < s.DashAnticipationTime:
            player.ActorLocation = player.ActorLocation - player.way * (s.DashAnticipationDistanceFromCenter / s.DashAnticipationTime * self.dt)
            return
        if player.velocity.IsZero():
            player.velocity = (player.way * s.DashDirection.X + V(0, 0, s.DashDirection.Z)) * s.DashImpulse
        player.velocity = player.velocity * (1.0 - s.DashDragStrength * self.dt) - V(0, 0, s.DashGravityStrength * min((age - s.DashAnticipationTime) / s.DashGravityLerpTimer, 1.0) * self.dt)
        before, player.ActorLocation = player.ActorLocation, player.ActorLocation + player.velocity * self.dt
        height = self.floor(before, 5.0)
        if height is not None and player.ActorLocation.Z <= height:
            player.mode, player.velocity, player.ActorLocation = "ground", V(), V(player.ActorLocation.X, player.ActorLocation.Y, height)
        elif not self.enter(player) and player.ActorLocation.Z < 4000:
            player.mode = "swim"

    def dash_drop(self, distance):
        """How much lower the simulated original dash is after Distance uu in the open."""
        rider = self.companion
        start = V(0, 0, 50000)
        rider.mode, rider.dashed, rider.way, rider.velocity, rider.ActorLocation = "dash", self.now, V(1, 0, 0), V(), V(0, 0, 50000)
        while rider.ActorLocation.X < distance:
            self.now += self.dt
            self.dash(rider)
        return start.Z - rider.ActorLocation.Z

    def across(self):
        return self.companion.mode == "ground" and self.companion.ActorLocation.Y < -14000 and not self.state.bCrossing


RISE = subset.load(source("ItoCompanionMove.as"), ["RiseStick"], subset.Names("ItoCompanionMove", {}), {"FMath": full.Angles, **subset.constants(source("ItoCompanionMove.as"))})[0]


class VortexTests(unittest.TestCase):
    """Past the fans the companion used to be regrouped behind the last pillar."""

    def test_the_companion_takes_every_pillar_to_the_far_landing(self):
        for human, speed in (("May", 1.0), ("Cody", 3.0)):
            lake = Pillars(human, speed=speed)
            self.assertTrue(lake.run(150, lake.across), lake.trace())
            self.assertEqual(lake.placed, [], lake.trace())
            self.assertEqual(list(dict.fromkeys(lake.rides)), list(lake.AT), "pillar by pillar, each with its own dash")
            self.assertGreaterEqual(lake.state.Dashes, 6)
            self.assertIsNone(lake.station["SeparatedPuzzle"]())

    def test_the_aimed_height_lands_where_the_original_dash_does(self):
        rules = Pillars().rules
        drops = [rules.DropOver(distance) for distance in (2000.0, 4000.0, 6000.0, 7600.0)]
        self.assertLess(max(drops[:2]), 0, "the dash rises first")
        self.assertEqual(drops[1:], sorted(drops[1:]))
        for distance, drop in ((4000.0, drops[1]), (6000.0, drops[2])):
            self.assertLess(abs(Pillars().dash_drop(distance) - drop), 150, f"the original dash over {distance:.0f} uu")
        self.assertEqual(rules.DashHeight(0.0, 4000.0, 5000.0, 12000.0), 5000.0, "never under the water at the pillar's foot")

    def test_it_waits_in_the_humans_pillar(self):
        lake = Pillars()
        lake.last = 2
        lake.run(60)
        self.assertEqual(lake.companion.mode, "pillar", lake.trace())
        self.assertEqual(lake.rides[-1], "BP_Vortex4")
        self.assertLess(abs(lake.companion.ActorLocation.Z - lake.human.ActorLocation.Z), 400)
        self.assertEqual(lake.placed, [])

    def test_a_missed_dash_swims_back_into_a_pillar(self):
        lake = Pillars()
        self.assertTrue(lake.run(60, lambda: lake.companion.mode == "dash"), lake.trace())
        lake.companion.mode, lake.companion.ActorLocation, lake.companion.velocity = "swim", V(105500, 8000, 3900), V()
        self.assertTrue(lake.run(150, lake.across), lake.trace())
        self.assertEqual(lake.placed, [], lake.trace())

    def test_a_dash_that_never_works_moves_one_pillar_only(self):
        lake = Pillars()
        lake.settings.DashImpulse = 1.0
        self.assertTrue(lake.run(120, lambda: lake.placed), lake.trace())
        spot = next(at for who, at in lake.teleports)
        self.assertLess(flat(spot - lake.pillars[1].ActorLocation).Size(), 10, "the next pillar, not the human")

    def test_switch_death_unload_and_the_option(self):
        lake = Pillars()
        self.assertTrue(lake.run(60, lambda: lake.rides[-1:] == ["BP_Vortex4"]), lake.trace())
        rider, at = lake.companion, lake.companion.ActorLocation
        lake.switch()
        self.assertFalse(lake.state.bCrossing)
        self.assertEqual(len(lake.state.Trail), 0, "the trail belonged to the other human")
        self.assertLess(rider.ActorLocation.Distance(at), 1)
        for change in (lambda s: s.kill(s.companion), lambda s: setattr(s, "loading", True), lambda s: s.pillars.Empty(), lambda s: setattr(s, "automatic", False), lambda s: setattr(s, "recall", True)):
            lake = Pillars()
            self.assertTrue(lake.run(60, lambda: lake.state.bCrossing), lake.trace())
            change(lake)
            lake.run(0.1)
            self.assertFalse(lake.state.bCrossing)
            self.assertIsNone(lake.station["SeparatedPuzzle"]())
        for off in (Pillars(automatic=False), Pillars(solo=False)):
            off.run(20)
            self.assertFalse(off.state.bCrossing)

    def test_a_grapple_point_leads_into_the_pillars(self):
        lake = Pillars()
        point = Named("BP_SwingPoint12", WorldLocation=V(89325, -7412, 10501))
        for kind, pillar, swing in ((NODE["Swing"], None, point), (NODE["Pillar"], lake.pillars[0], None)):
            lake.state.Trail.Add(subset.Struct(Kind=kind, Pillar=pillar, Point=swing, Arrived=V(), Left=V()))
        goal = V()
        lake.rules.__dict__.update(full.rules(TRAIL, "ItoVortex", ["IndexOfPoint"], {}))
        found = full.rules(TRAIL, "ItoVortex", ["AfterSwing"], {**lake.more(), **vars(lake.rules), **lake.base(), "UItoVortexState": NS(Get=lambda: lake.state)})["AfterSwing"]
        self.assertTrue(found(point, goal))
        self.assertFalse(found(Named("BP_SwingPoint17"), goal))
        self.assertIn("ItoVortex::AfterSwing(Mine, Goal)", body(source("ItoSwingAssist.as"), "void Swing("))

    def test_the_stick_drives_the_original_pillar(self):
        self.assertEqual(RISE["RiseStick"](0.0), 0.0)
        self.assertGreater(RISE["RiseStick"](0.1), 0.5, "over the original dead zone")
        self.assertEqual(RISE["RiseStick"](-1.0), -1.0)
        step = body(source("ItoCompanionMove.as"), "void StepVortex(")
        self.assertIn("SetCapabilityAttributeVector(AttributeVectorNames::MovementRaw", step)


# ------------------------------------------------------------------ the two rail hooks

class Hanging(Course):
    """A course with grapple points."""

    ROPE, rode, weak = 900.0, (), False

    def step(self, player):
        if player.mode == "swing":
            self.swing(player)
            return
        if player.mode == "air" and self.pressed(player, "SwingAttach") and player.swing.ItoAssignedPoint is not None:
            player.mode, player.point, player.swung, player.velocity = "swing", player.swing.ItoAssignedPoint, 0.0, V()
            player.swing.ItoAssignedPoint = None
            self.rode = [*self.rode, *([player.point.actor.Name.ToString()] if list(self.rode[-1:]) != [player.point.actor.Name.ToString()] else [])]
            return
        super().step(player)

    def swing(self, player):
        """A rope from the point: it swings wider toward the stick, up to 60 degrees, and the jump keeps the original 1800 to 2200 uu/s."""
        player.swung += self.dt
        way, reach = self.stick(player).GetSafeNormal(), min(1.0, 0.4 + player.swung * 0.3) * 60.0
        turn = math.sqrt(GRAVITY / self.ROPE)
        player.angle = reach * math.sin(turn * player.swung)
        speed = math.radians(reach) * turn * math.cos(turn * player.swung) * self.ROPE
        angle = math.radians(player.angle)
        along = V(math.cos(angle) * way.X, math.cos(angle) * way.Y, math.sin(angle))
        player.ActorLocation = player.point.WorldLocation + way * (math.sin(angle) * self.ROPE) - V(0, 0, math.cos(angle) * self.ROPE)
        player.velocity = along * speed
        if self.pressed(player, "swing jump"):
            player.mode, player.point, player.again, player.charge = "air", None, False, True
            player.velocity = V(0, 0, 0) if self.weak else player.velocity.GetSafeNormal() * max(1800.0, min(2200.0, player.velocity.Size()))


class Cave(Hanging):
    """The chasm of SnowGlobe_Mountain_Cave_BP: BP_SwingPulley3 and BP_SwingPulley_2 on their rails, the catwalk over them, the ledge and the platform."""

    MODULE, OWN, LOOP = HOOKS, "ItoRailHooks", RIDE
    LIVE = ("RailFor", "EndOf", "EndIsHigh", "IsAtEnd", "IsEngaged", "Runs", "CarriesRider", "StageName")
    RAILS = (((99207, -39471, -11140), (97190, -41509, -11140)), ((96157, -43795, -11140), (95890, -46030, -11140)))
    PULL, DRAG = 1400.0, 1.2

    def __init__(self, human="Cody", attracts=True, **options):
        self.attracts = attracts
        super().__init__(human, **options)

    def build(self):
        self.hooks, self.human_goal, self.rode, self.missed, self.weak = [], None, [], 0, False
        for index, (near, far) in enumerate(self.RAILS):
            near, far = W(*near), W(*far)
            length = near.Distance(far)
            actor = Named(("BP_SwingPulley3", "BP_SwingPulley_2")[index])
            rail = NS(near=near, way=(far - near).GetSafeNormal(), ForwardVector=(far - near).GetSafeNormal(), Distance=NS(Value=0.0 if index == 0 else length, LowerBound=0.0, UpperBound=length, Velocity=0.0))
            rail.SplineComp = NS(GetLocationAtDistanceAlongSpline=lambda along, _, r=rail: r.near + r.way * along)
            magnet = NS(WorldLocation=V(), HasOppositePolarity=lambda _: self.attracts, Owner=actor)
            rail.InfluenceMagnets = subset.Array([magnet])
            point = Named(actor.Name.ToString(), Owner=actor, WorldLocation=V(), actor=actor, swing=0.0)
            self.hooks.append(NS(actor=actor, rail=rail, magnet=magnet, point=point))
        first, second = self.hooks
        self.state.First, self.state.Second, self.state.FirstRail, self.state.SecondRail = first.actor, second.actor, first.rail, second.rail
        self.state.FirstPoint, self.state.SecondPoint = first.point, second.point
        self.place_hooks()
        for player in self.players.values():
            player.ActorLocation, player.press, player.angle, player.swung = W(101100, -37900, -11780), False, 0.0, 0.0

    def more(self):
        return {"ESplineCoordinateSpace": NS(World=0), "ItoMagnetCoop": NS(Want=self.want, Accepts=lambda _, p: p.IsMay(), Reaches=lambda m, p: m.WorldLocation.Distance(p.ActorLocation) < 2000)}

    def want(self, player, magnet):
        self.wanted = (player, magnet, self.now)

    def teleport(self, player, spot):
        super().teleport(player, spot)
        if self.floor(spot, 5.0) is None:
            player.mode = "air"

    def place_hooks(self):
        for hook in self.hooks:
            at = hook.rail.near + hook.rail.way * hook.rail.Distance.Value
            hook.magnet.WorldLocation, hook.point.WorldLocation = at, at

    # -- floors

    def floor(self, at, under=60.0):
        found = []
        near = self.rules.OnRoute(self.rules.AlongRoute(at)) if hasattr(self, "rules") else None
        if near is not None and flat(at - near).Size() < 300:
            found.append(near.Z)
        brink, start = W(100800, -38400, -11928), W(101200, -37600, -11719)
        way = start - brink
        share = max(0.0, min(1.0, (at - brink).DotProduct(way) / way.DotProduct(way)))
        if flat(at - (brink + way * share)).Size() < 600 and flat(at - brink).DotProduct(flat(way).GetSafeNormal()) > -150:
            found.append(brink.Z + way.Z * share)
        if flat(at - V(95600, -47600)).Size() < 1500:
            found.append(-12225.0 + FRAME.Z)
        return max((z for z in found if z <= at.Z + max(under, 140.0)), default=None)

    def trace_floor(self, top, bottom, *rest):
        height = self.floor(V(top.X, top.Y, top.Z), 0.0)
        if height is None or height < bottom.Z:
            return False
        rest[4].bBlockingHit, rest[4].ImpactNormal, rest[4].ImpactPoint = True, V(0, 0, 1), V(top.X, top.Y, height)
        return True

    def walls(self, at):
        return at, None

    # -- one frame

    def world(self):
        may = self.players["May"]
        self.pull_hooks(may)
        self.place_hooks()
        for player in self.players.values():
            if player.ActorLocation.Z < FRAME.Z - 13800 and not player.dead:
                self.kill(player)

    def pull_hooks(self, may):
        held = None
        if may is self.companion:
            if self.is_wanted(may):
                held = next((h for h in self.hooks if h.magnet is self.wanted[1]), None)
        elif may.press:
            held = min(self.hooks, key=lambda h: h.magnet.WorldLocation.Distance(may.ActorLocation))
        if held is not None and held.magnet.WorldLocation.Distance(may.ActorLocation) > 2000:
            held = None
        may.magnet = held.actor if held is not None else None
        for hook in self.hooks:
            rail, force = hook.rail, 0.0
            if hook is held:
                force = self.rules.PullAlong(may.ActorLocation, hook.magnet.WorldLocation, rail.way, self.attracts) * self.PULL
            speed = rail.Distance.Velocity + (force - self.DRAG * rail.Distance.Velocity) * self.dt
            value = rail.Distance.Value + speed * self.dt
            stopped = not rail.Distance.LowerBound < value < rail.Distance.UpperBound
            rail.Distance.Value, rail.Distance.Velocity = max(rail.Distance.LowerBound, min(rail.Distance.UpperBound, value)), 0.0 if stopped else speed

    def play(self):
        for player in self.players.values():
            player.goal = None
        if self.human_goal is not None:
            self.human_goal(self.human)

    def both_across(self):
        return all(p.mode == "ground" and self.rules.OnPlatform(p.ActorLocation) for p in self.players.values())

    # -- a human at either part

    def cody_crosses(self, cody):
        first, second = self.hooks
        aim = NS(arrive=40.0, at=self.now, glide=False, jump=0, wall=False, press=None, goal=None)
        if cody.mode == "ground":
            if self.rules.OnPlatform(cody.ActorLocation):
                return
            near = flat(cody.ActorLocation - self.rules.Brink()).Size() < 150
            aim.goal = first.point.WorldLocation if near else self.rules.Brink()
            ready = first.point.WorldLocation.Distance(cody.ActorLocation) < 2200 and abs(first.rail.Distance.Velocity) < 60
            if near and not ready:
                return
            aim.jump = 2 if near else 0
            cody.goal = aim
            return
        target = self.rules.Platform() if cody.point is second.point or self.rode[-1:] == ["BP_SwingPulley_2"] else (second if self.rode[-1:] == ["BP_SwingPulley3"] else first).point.WorldLocation
        aim.goal = target
        cody.goal = aim
        if cody.mode == "air":
            hook = None if target.Distance(self.rules.Platform()) < 1 else second if self.rode[-1:] == ["BP_SwingPulley3"] else first
            if hook is not None and self.can_take(cody, hook.point, None):
                cody.mode, cody.point, cody.swung = "swing", hook.point, 0.0
                self.rode.append(hook.actor.Name.ToString())
        elif cody.mode == "swing":
            hook = next(h for h in self.hooks if h.point is cody.point)
            close = flat(target - hook.point.WorldLocation).Size() < (2700 if hook is first else 2300) and abs(second.rail.Distance.Velocity) < 60
            to = flat(target - cody.ActorLocation)
            if close and abs(hook.rail.Distance.Velocity) < 60 and cody.swung > 1 and abs(cody.angle) > 39 and JUMPS["JumpsWell"](cody.velocity, V(0, 0, 1), to, abs(cody.angle) / 60.0):
                cody.mode, cody.point = "air", None
                cody.velocity = cody.velocity.GetSafeNormal() * max(1800.0, min(2200.0, cody.velocity.Size()))

    def may_pulls(self, may):
        """A human May on the catwalk: at the place with the best pull for the hook Cody needs."""
        if self.rules.OnPlatform(may.ActorLocation) and may.mode == "ground":
            may.press = False
            return
        stage = self.state.Stage
        aim = NS(arrive=40.0, at=self.now, glide=False, jump=0, wall=False, press=None, goal=None)
        here = self.rules.AlongRoute(may.ActorLocation)
        if stage == STAGE["Landed"]:
            may.press = False
            aim.goal = self.rules.Platform() if here > 14.8 or may.mode == "air" else self.rules.OnRoute(self.rules.NextAlong(here, 15.0))
            may.goal = aim
            return
        hook = self.rules.HookToMove(stage, self.rules.IsAtEnd(self.state.FirstRail, True)) or 1
        rail, magnet = self.hooks[hook - 1].rail, self.hooks[hook - 1].magnet
        across = self.rules.MovesAcross(stage, hook)
        if self.rules.IsAtEnd(rail, across):
            may.press = False
            return
        way = rail.way if self.rules.EndIsHigh(rail, across) else rail.way * -1.0
        may.press = magnet.WorldLocation.Distance(may.ActorLocation) < 2000 and self.rules.PullAlong(may.ActorLocation, magnet.WorldLocation, way, self.attracts) > 0.2
        if not may.press:
            there = self.rules.StandFor(magnet.WorldLocation, self.rules.EndOf(rail, self.rules.EndIsHigh(rail, across)), way, self.attracts, here)
            aim.goal = self.rules.OnRoute(self.rules.NextAlong(here, there if there >= 0 else 10.0))
            may.goal = aim


class RailHookTests(unittest.TestCase):
    """Only May's magnet moves the hooks, so she used to be regrouped once Cody was across."""

    def test_companion_may_pulls_both_hooks_and_walks_over(self):
        for speed in (1.0, 3.0):
            cave = Cave("Cody", speed=speed)
            cave.human_goal = cave.cody_crosses
            self.assertTrue(cave.run(150, cave.both_across), cave.trace())
            self.assertEqual(cave.rode, ["BP_SwingPulley3", "BP_SwingPulley_2"])
            self.assertEqual(cave.placed, [], "May walks the catwalk and drops onto the platform" + cave.trace())
            cave.run(0.2)
            self.assertTrue(cave.state.bComplete)
            self.assertFalse(cave.state.bEngaged)
            self.assertIsNone(cave.station["SeparatedPuzzle"]())

    def test_companion_cody_rides_both_hooks_for_a_human_may(self):
        cave = Cave("May")
        cave.players["May"].ActorLocation = W(98900, -38120, -10788)
        cave.human_goal = cave.may_pulls
        self.assertTrue(cave.run(150, cave.both_across), cave.trace())
        self.assertEqual(cave.rode, ["BP_SwingPulley3", "BP_SwingPulley_2"], cave.trace())
        self.assertEqual(cave.placed, [], cave.trace())

    def test_a_switch_on_the_first_hook_keeps_the_crossing(self):
        cave = Cave("Cody")
        cave.human_goal = cave.cody_crosses
        self.assertTrue(cave.run(80, lambda: cave.players["Cody"].mode == "swing" and cave.players["Cody"].swung > 0.5), cave.trace())
        cave.switch()
        cave.human_goal = cave.may_pulls
        self.assertEqual(cave.players["Cody"].mode, "swing", "he still hangs there")
        self.assertTrue(cave.run(150, cave.both_across), cave.trace())
        self.assertEqual(cave.placed, [], cave.trace())

    def test_a_missed_jump_returns_under_the_same_hook(self):
        cave = Cave("May")
        cave.players["May"].ActorLocation = W(98900, -38120, -10788)
        cave.human_goal, cave.weak = cave.may_pulls, True
        self.assertTrue(cave.run(100, lambda: cave.placed), cave.trace())
        at = cave.teleports[0][1]
        self.assertLess(flat(at - cave.hooks[0].point.WorldLocation).Size(), 100, "not back at the ledge and not at the human")
        cave.weak = False
        self.assertTrue(cave.run(150, cave.both_across), cave.trace())
        self.assertEqual(len(cave.placed), 1, cave.trace())

    def test_pulling_a_hook_from_beside_the_catwalk_is_enough(self):
        cave = Cave("May")
        cave.human.ActorLocation, cave.human.scripted = W(99483, -38437, -10790), True
        cave.run(2)
        self.assertFalse(cave.state.bEngaged)
        cave.players["May"].press = True
        self.assertTrue(cave.run(2, lambda: cave.state.bEngaged), cave.trace())

    def test_the_other_magnet_rule_leaves_the_hooks_alone(self):
        cave = Cave("Cody")
        self.assertFalse(cave.rules.Runs(cave.state.First))
        cave.run(1.5)
        self.assertTrue(cave.rules.Runs(cave.state.First))
        self.assertFalse(cave.rules.Runs(Named("BP_SnowGlobe_Crane_2")))
        text = source("ItoMagnetCoopCapability.as")
        self.assertIn("!ItoRailHooks::Runs(Held)", body(text, "AActor InHand("))
        self.assertIn("ItoRailHooks::Runs(State.Mechanism)", body(text, "void TickActive("))

    def test_a_place_to_stand_exists_for_every_move(self):
        cave = Cave("Cody")
        for attracts in (True, False):
            for hook in cave.hooks:
                for across in (True, False):
                    way = hook.rail.way if across else hook.rail.way * -1.0
                    for share in (0.0, 0.3, 0.6, 0.85):
                        along = hook.rail.Distance.UpperBound * (share if across else 1 - share)
                        at = hook.rail.near + hook.rail.way * along
                        there = cave.rules.StandFor(at, hook.rail.near + hook.rail.way * (hook.rail.Distance.UpperBound if across else 0.0), way, attracts, 8.0)
                        self.assertGreaterEqual(there, 7.0, (attracts, hook.actor.Name.ToString(), across, share))
                        self.assertGreater(cave.rules.PullAlong(cave.rules.OnRoute(there), at, way, attracts), 0.2)

    def test_death_unload_option_and_coop(self):
        for change in (lambda s: setattr(s, "loading", True), lambda s: setattr(s, "automatic", False), lambda s: s.kill(s.human), lambda s: setattr(s, "recall", True)):
            cave = Cave("Cody")
            cave.human_goal = cave.cody_crosses
            self.assertTrue(cave.run(20, lambda: cave.state.bEngaged), cave.trace())
            change(cave)
            cave.run(0.1)
            self.assertFalse(cave.state.bEngaged)
            self.assertIsNone(cave.station["SeparatedPuzzle"]())
        for off in (Cave("Cody", automatic=False), Cave("Cody", solo=False)):
            off.run(5)
            self.assertFalse(off.state.bEngaged)
        cave = Cave("Cody")
        cave.human_goal = cave.cody_crosses
        self.assertTrue(cave.run(80, lambda: cave.players["Cody"].mode == "swing"), cave.trace())
        cave.kill(cave.human)
        cave.run(1)
        cave.respawn(cave.human, W(101100, -37900, -11780))
        cave.rode.clear()
        self.assertTrue(cave.run(150, cave.both_across), "a new try after the death" + cave.trace())


# ------------------------------------------------------------------ the cable car and the core lift

class Cabin(Course):
    """The cable car over its station (lever (-33637, 28138, 760), 1000 uu/s along its cable) or the lake's lift, with a Smart Follow that walks."""

    MODULE, OWN, LOOP, LIVE = CABIN, "ItoCabin", BOARD, ("IsMoving", "Contains", "SpotAwayFrom", "CarriesRider")
    KEY = {"car": V(-33637, 28138, 760), "lift": V(55261, 36299, -9921)}
    WAY = (V(-64025, 69120, 22001) - V(-33637, 28138, 2606)).GetSafeNormal()

    def __init__(self, kind="car", **options):
        self.kind = kind
        super().__init__(**options)

    def build(self):
        key = self.KEY[self.kind]
        self.follows, self.winding, self.wound, self.length, self.went, self.outside = True, False, 0.0, 12000.0, 0.0, 0
        handles = subset.Array(NS(at=at, GetMovementDestination=lambda at=at: NS(Location=self.lever.ActorLocation + at)) for at in (V(180, 120, -135), V(180, -120, -135), V(-180, 120, -135), V(-180, -120, -135)))
        self.lever = Named("BP_SnowGlobe_WindUpLever_2", ActorLocation=key, AllInteractions=handles, ItoHumanSince=-1.0, IsFinished=lambda: self.wound >= 180.0)
        self.car = Named("CableCar", bIsActive=False)
        self.state.Lever, self.state.Car, self.state.Lift = self.lever, self.car if self.kind == "car" else None, None if self.kind == "car" else Named("BP_SnowGlobe_LakeElevator_2")
        self.floor_z = key.Z - 135
        self.ground = Box((key.X - 3000, key.Y - 3000, self.floor_z - 500), (key.X + 3000, key.Y + 3000, self.floor_z))
        self.deck = Box((key.X - 600, key.Y - 600, self.floor_z - 20), (key.X + 600, key.Y + 600, self.floor_z))
        self.boxes = [self.ground, self.deck]
        self.human.ActorLocation, self.companion.ActorLocation = V(key.X + 180, key.Y + 120, self.floor_z), V(key.X + 1800, key.Y, self.floor_z)

    def more(self):
        return {"ItoCoopTask": NS(Ready=lambda p: not p.dead, IsActive=lambda _: self.lever.ItoHumanSince >= 0)}

    def play(self):
        companion = self.companion
        self.lever.ItoHumanSince = self.now if self.winding and not self.lever.IsFinished() else -1.0
        seated = self.lever.ItoHumanSince >= 0 and self.automatic
        if seated:
            spot = self.lever.AllInteractions[3].GetMovementDestination().Location
            away = flat(spot - companion.ActorLocation)
            companion.ActorLocation = companion.ActorLocation + away.GetSafeNormal() * min(away.Size(), 800 * self.dt)
            if away.Size() < 5:
                self.wound += 50 * self.dt
        elif self.follows and self.intent is None and not companion.dead and not self.keeps_place(companion):
            away = flat(self.human.ActorLocation - companion.ActorLocation)
            if away.Size() > 250:
                at = companion.ActorLocation + away.GetSafeNormal() * 800 * self.speed * self.dt
                companion.ActorLocation = V(at.X, at.Y, companion.ActorLocation.Z)

    def world(self):
        if self.kind != "car":
            return
        self.car.bIsActive = self.lever.IsFinished() and self.went < self.length
        if not self.car.bIsActive:
            return
        step = self.WAY * 1000.0 * self.dt
        riders = [p for p in self.players.values() if self.deck.over(p.ActorLocation) and abs(p.ActorLocation.Z - self.deck.high.Z) < 100]
        self.went += 1000.0 * self.dt
        self.lever.ActorLocation = self.lever.ActorLocation + step
        self.deck.low, self.deck.high = self.deck.low + step, self.deck.high + step
        for player in riders:
            player.ActorLocation = player.ActorLocation + step
        self.outside += self.companion not in riders

    def aboard(self):
        return self.rules.Contains(self.state, self.companion.ActorLocation)


class CabinTests(unittest.TestCase):
    """The human inside used to count for both and the companion could stay behind."""

    def test_the_companion_boards_rides_and_leaves_the_cable_car(self):
        for human in ("May", "Cody"):
            cabin = Cabin(human=human)
            self.assertTrue(cabin.run(6, cabin.aboard), cabin.trace())
            cabin.run(2)
            self.assertLess(abs(cabin.companion.ActorLocation.Distance(cabin.state.Goal)), 300, "on its own side of the key")
            cabin.winding = True
            self.assertTrue(cabin.run(10, lambda: cabin.car.bIsActive), cabin.trace())
            while cabin.car.bIsActive:
                cabin.tick()
                self.assertTrue(cabin.aboard(), cabin.trace())
                self.assertTrue(cabin.rules.CarriesRider(cabin.companion) or cabin.went < 100 or not cabin.car.bIsActive)
            cabin.run(0.1)
            self.assertEqual(cabin.placed, [], "it walked in and never had to be placed")
            self.assertEqual(cabin.outside, 0)
            self.assertEqual(cabin.state.Phase, PHASE["None"], "free to walk out with the human")
            self.assertIsNone(cabin.station["SeparatedPuzzle"]())

    def test_a_car_that_leaves_without_it_takes_it_along(self):
        cabin = Cabin()
        cabin.follows = False
        cabin.wound = 180.0
        self.assertTrue(cabin.run(3, cabin.aboard), cabin.trace())
        self.assertEqual(len(cabin.placed), 1, cabin.trace())
        self.assertTrue(cabin.run(20, lambda: not cabin.car.bIsActive), cabin.trace())
        self.assertTrue(cabin.aboard())
        self.assertEqual(len(cabin.placed), 1)

    def test_no_way_through_the_door_is_the_last_resort(self):
        cabin = Cabin()
        cabin.follows = False
        cabin.run(5)
        self.assertEqual(cabin.placed, [], "navigation has its time first")
        self.assertTrue(cabin.run(4, cabin.aboard), cabin.trace())

    def test_the_lift_keeps_it_until_the_game_moves_both_on(self):
        for speed in (1.0, 3.0):
            cabin = Cabin("lift", speed=speed)
            self.assertTrue(cabin.run(6, cabin.aboard), cabin.trace())
            cabin.winding = True
            self.assertTrue(cabin.run(10, lambda: cabin.state.Phase == PHASE["Closed"]), cabin.trace())
            cabin.run(5)
            self.assertTrue(cabin.aboard())
            self.assertTrue(cabin.station["HoldsPosition"](cabin.companion), "Smart Follow cannot take it out")
            self.assertEqual(cabin.placed, [])
            cabin.human.bIsControlledByCutscene = True
            cabin.run(0.1)
            self.assertEqual(cabin.state.Phase, PHASE["None"], "the original sequence has it now")
            self.assertIsNone(cabin.station["SeparatedPuzzle"]())

    def test_switch_death_unload_option_and_coop(self):
        cabin = Cabin()
        self.assertTrue(cabin.run(6, cabin.aboard), cabin.trace())
        cabin.wound = 180.0
        cabin.run(3)
        cabin.switch()
        cabin.run(3)
        self.assertTrue(cabin.aboard(), "the former human rides on")
        self.assertEqual(cabin.placed, [])
        self.assertEqual(cabin.state.Phase, PHASE["Riding"])
        for change in (lambda s: s.kill(s.human), lambda s: setattr(s, "loading", True), lambda s: setattr(s, "automatic", False)):
            cabin = Cabin()
            self.assertTrue(cabin.run(6, cabin.aboard), cabin.trace())
            change(cabin)
            cabin.run(0.1)
            self.assertEqual(cabin.state.Phase, PHASE["None"])
        for off in (Cabin(automatic=False), Cabin(solo=False)):
            off.wound = 180.0
            off.run(2)
            self.assertEqual(off.state.Phase, PHASE["None"])
            self.assertEqual(off.placed, [])

    def test_the_key_waits_for_a_companion_on_its_way(self):
        text = patched(KEY)
        coming = body(text, "bool ItoCompanionComing()").join(["bool ItoCompanionComing()\n", ""])
        source_text = "\n".join("\t" + line if not line.startswith("\t") else line for line in coming.splitlines())
        clock = NS(now=100.0)
        companion = object()
        scope = {"ItoSolo": NS(GetHuman=lambda: object(), GetCompanion=lambda: companion), "ItoCoop": NS(IsAvailable=lambda _: clock.free), "ItoFreeHandle": lambda _: clock.handle,
                 "ItoAssist": NS(IsBusy=lambda: clock.busy, Owns=lambda _: False), "this": "key", "Time": NS(GetGameTimeSeconds=lambda: clock.now), "ItoRetryAt": 0.0, "ItoHumanSince": 100.0,
                 "ItoComingBudget": subset.constants(text)["ItoComingBudget"]}
        call = subset.load(source_text, ["ItoCompanionComing"], subset.Names("", ENUMS), scope)[0]["ItoCompanionComing"]
        clock.free, clock.handle, clock.busy = True, 2, False
        self.assertTrue(call())
        clock.now = 109.0
        self.assertFalse(call(), "the key still turns for a lone human after the wait")
        clock.now = 101.0
        for field, value in (("free", False), ("handle", -1), ("busy", True)):
            kept = getattr(clock, field)
            setattr(clock, field, value)
            self.assertFalse(call(), field)
            setattr(clock, field, kept)
        mirror = body(patched(WINDUP), "private void ItoMirrorWindInput(")
        self.assertLess(mirror.index("ItoCompanionComing()"), mirror.index("CurrentWindInput = HumanData.CurrentWindInput;"))


# ------------------------------------------------------------------ the ski-lift bar

class Lift:
    """ASkiLift and one bar capability per character, with the shipped solo conditions."""

    def __init__(self, human="May", automatic=True, solo=True, arrives=True):
        text = patched(BAR).replace("private bool", "bool")
        self.now, self.dt, self.hands, self.raised, self.alone, self.automatic, self.arrives = 0.0, 1 / 60, set(), None, 0, automatic, arrives
        self.bars = {who: NS(who=who, active=False, at=0.0, state="none", until=0.0, press=False, Player=who) for who in ("May", "Cody")}
        self.human = self.bars[human]
        data = subset.constants(text)
        lift = NS(BothPlayersAreInteracting=lambda: len(self.hands) == 2)
        self.data = data
        self.calls = {}
        for who, bar in self.bars.items():
            bar.OtherPlayer = self.bars["Cody" if who == "May" else "May"]
            bar.IsAnyCapabilityActive = lambda name, b=bar: b.active
            scope = {**data, "PlayerOwner": bar, "SkiLift": lift, "GetAttributeObject": lambda _: lift,
                     "ItoSolo": NS(IsHuman=lambda p: solo and p is self.human),
                     "ItoCoop": NS(CanDrive=lambda p, *_: solo and self.automatic and p is self.human.OtherPlayer, HumanCountsForBoth=lambda _, p, __: solo and p is self.human)}
            text_of = text.replace('n"', '"')
            self.calls[who] = subset.load(text_of, ["ItoAnswersPartner", "ItoHoldsAlone"], subset.Names("", ENUMS), scope)

    def tick(self):
        for who, bar in self.bars.items():
            calls, scope = self.calls[who]
            if not bar.active:
                answers = calls["ItoAnswersPartner"]() and self.arrives
                if answers or bar.press:
                    bar.active, bar.at, bar.state, bar.press = True, self.now, "in", False
                continue
            age = self.now - bar.at
            scope["ActiveDuration"], scope["TargetTimestamp"] = age, bar.until
            if bar.state == "in" and age >= self.data["BlendInTime"]:
                bar.state, bar.until = "hold", age + self.data["HoldDuration"]
                self.hands.add(who)
            elif bar.state == "hold":
                if calls["ItoHoldsAlone"]():
                    self.alone += 1
                    self.hands |= {"May", "Cody"}
                if len(self.hands) == 2:
                    self.raised = self.now
                    return
                if age >= bar.until:
                    self.hands.discard(who)
                    if bar is self.human:
                        self.hands.clear()
                    bar.active, bar.state = False, "none"
        self.now += self.dt

    def run(self, seconds):
        while self.now < seconds and self.raised is None:
            self.tick()
        return self.raised is not None


class SkiLiftTests(unittest.TestCase):
    """One press of the human used to lift the bar for both."""

    def test_the_companion_lifts_its_own_side(self):
        for human in ("May", "Cody"):
            lift = Lift(human)
            self.assertFalse(lift.run(1.0), "nobody lifts it before the human")
            lift.human.press = True
            self.assertTrue(lift.run(4.0))
            self.assertTrue(lift.human.OtherPlayer.active, "its own hold, through the original interaction")
            self.assertEqual(lift.alone, 0, "the human is not counted twice")

    def test_the_fallback_needs_a_companion_that_cannot_answer(self):
        for options, wait in (({"automatic": False}, 0.1), ({"arrives": False}, 0.4)):
            lift = Lift(**options)
            lift.human.press = True
            self.assertTrue(lift.run(3.0), options)
            self.assertGreater(lift.alone, 0)
            self.assertGreaterEqual(lift.raised, 0.2 + (0.5 if wait == 0.4 else 0.0))

    def test_coop_keeps_the_original_pair(self):
        lift = Lift(solo=False)
        lift.bars["May"].press = True
        self.assertFalse(lift.run(3.0), "one player alone never lifts it")
        lift.bars["May"].press = lift.bars["Cody"].press = True
        self.assertTrue(lift.run(6.0))

    def test_the_rules_sit_in_the_original_interaction(self):
        text = patched(BAR)
        should = body(text, "EHazeNetworkActivation ShouldActivate()")
        self.assertIn("if(!ItoAnswersPartner())\n\t\tif(!IsActioning(ActionNames::InteractionTrigger))\n\t\t\treturn EHazeNetworkActivation::DontActivate;", should)
        tick = body(text, "void TickActive(")
        self.assertLess(tick.index("ItoHoldsAlone()"), tick.index("SkiLift.BothPlayersAreInteracting()"))
        self.assertNotIn("SkiLift.StartInteracting(PlayerOwner.Player);\n\t\t\t\t\tif", tick)


# ------------------------------------------------------------------ grapples, registration, protection

def rotated(arm, axis, degrees):
    """FQuat(axis, angle) on a vector."""
    turn = math.radians(degrees)
    return arm * math.cos(turn) + axis.CrossProduct(arm) * math.sin(turn) + axis * (axis.DotProduct(arm) * (1 - math.cos(turn)))


class Pair(full.Helper):
    """The second hand with the session's word on whether solo rules apply."""

    adapts = True

    def base(self):
        scope = super().base()
        scope["ItoSolo"].ShouldAdapt = lambda *_: self.adapts
        return scope


class Gate(Pair):
    """Two placed levers with their original axis, bound and force: 800 of magnet against 500 of spring, one color each."""

    # name: kind, pivot, axis, magnet at rest, ready bound
    LEVERS = {
        "Cave": (("BP_SnowGlobe_TownDoorLever_2", V(-8107, 5527, 3375), V(0, -1, 0), V(454, -106, -42), -50.0), ("BP_SnowGlobe_TownDoorLever2_5", V(-8225, 5536, 3374), V(0, -1, 0), V(-454, -105, 41), 50.0)),
        "Town": (("BP_SnowGlobe_TownDoorLever_2", V(-25925, 7673, 2004), V(0.31, -0.95, 0), V(464, 40, -42), -50.0), ("BP_SnowGlobe_TownDoorLever2_5", V(-26035, 7636, 2002), V(-0.31, 0.95, 0), V(-464, -40, -42), -50.0)),
        "Core": (("BP_SnowGlobe_Lever_2", V(56743, 40537, -5935), V(-0.18, -0.19, 0.97), V(-267, 348, 20), -80.0), ("BP_SnowGlobe_Lever2", V(58873, 38881, -5861), V(0.23, 0.21, -0.95), V(371, -231, 36), -80.0)),
        "Octopus": (("BP_SnowGlobe_Lever3", V(55395, -3035, -13900), V(-0.01, 0.09, 1), V(-413, 149, -16), -80.0), ("BP_SnowGlobe_Lever4", V(58100, -3041, -13857), V(0.04, -0.07, -1), V(401, 181, 2), -80.0))}
    LANDED = ("Cave", "Town")

    def __init__(self, gate, human, red_first, pace=900.0, aside=300.0):
        super().__init__(human)
        self.wet, self.pace, self.open, self.wrong = gate not in self.LANDED, pace, False, 0.0
        self.water = {"May": self.wet, "Cody": self.wet}
        kind = "BP_SnowGlobe_LakeLever_C" if self.wet else "BP_SnowGlobe_TownDoorLever_C"
        for index, (name, pivot, axis, arm, bound) in enumerate(self.LEVERS[gate]):
            lever = Named(name, ActorLocation=pivot, kind=kind, loaded=True, arm=arm)
            magnet = self.magnet(name, "Both", pivot + arm, reach=2000.0, red=red_first == (index == 0))
            magnet.owner, magnet.bIsDisabled, magnet.GetDistance = lever, False, lambda _: 2000.0
            lever.magnet, lever.rotor = magnet, NS(Rotation=NS(Value=0.0, Velocity=0.0, LowerBound=bound), TargetRotation=0.0, WorldLocation=pivot, axis=axis.GetSafeNormal(), InfluenceMagnets=subset.Array([magnet]))
            self.levers.append(lever)
        self.theirs = next(lever for lever in self.levers if lever.magnet.HasOppositePolarity(self.human))
        self.mine = next(lever for lever in self.levers if lever is not self.theirs)
        self.ground = min(lever.magnet.WorldLocation.Z for lever in self.levers) - 900.0
        self.human.ActorLocation = self.place(self.theirs, aside)
        self.companion.ActorLocation = self.human.ActorLocation + V(200, 150, 0)
        self.human.holds = self.theirs.magnet
        self.latched = False

    def place(self, lever, aside):
        """Where a player pulls a lever from: on the ground in front of it, or in the water on the side it has to go."""
        if self.wet:
            return full.HELP["StandFor"](lever.magnet.WorldLocation, self.way(lever), True)
        out = lever.rotor.axis if lever.rotor.axis.Y < 0 else lever.rotor.axis * -1.0
        at = lever.magnet.WorldLocation + out * aside
        return V(at.X, at.Y, self.ground)

    def way(self, lever):
        ready = lever.rotor.WorldLocation + rotated(lever.arm, lever.rotor.axis, lever.rotor.Rotation.LowerBound)
        return (ready - lever.rotor.WorldLocation - lever.arm).GetSafeNormal()

    def ready(self, lever):
        return abs(lever.rotor.Rotation.Value) > abs(lever.rotor.Rotation.LowerBound) - 3.0

    def tick(self):
        self.grips([lever.magnet for lever in self.levers if not lever.magnet.bIsDisabled])
        for lever in self.levers:
            rotor, turn = lever.rotor, lever.rotor.Rotation
            push = 0.0
            for player in self.players.values():
                if player.grip is lever.magnet:
                    force = full.HELP["ForceFrom"](lever.magnet.WorldLocation, player.ActorLocation, lever.magnet.HasOppositePolarity(player))
                    push += math.copysign(800.0, (lever.magnet.WorldLocation - rotor.WorldLocation).CrossProduct(force).DotProduct(rotor.axis))
            if lever is self.theirs and self.latched:
                continue
            spring = -math.copysign(min(500.0, abs(turn.Value) / self.dt), turn.Value) if turn.Value else 0.0
            turn.Velocity += (push + spring) * self.dt if push or turn.Value else 0.0
            turn.Value += turn.Velocity * self.dt
            if turn.Value * turn.LowerBound < 0.0:
                self.wrong = max(self.wrong, abs(turn.Value))
                turn.Value, turn.Velocity = 0.0, 0.0
            elif abs(turn.Value) > abs(turn.LowerBound):
                turn.Value, turn.Velocity = turn.LowerBound, 0.0
            lever.magnet.WorldLocation = rotor.WorldLocation + rotated(lever.arm, rotor.axis, turn.Value)
        if all(self.ready(lever) for lever in self.levers):
            self.open = True
            for lever in self.levers:
                lever.magnet.bIsDisabled = True
        before = self.companion.ActorLocation
        self.dt, kept = self.dt * self.pace / 900.0, self.dt
        self.swim()
        self.dt = kept
        if self.companion.dead:
            self.companion.ActorLocation = before
        self.instances[self.human.who]["TickActive"](self.dt)
        self.now += self.dt


class LeverTests(unittest.TestCase):
    """The two-lever gates: cave, town, core hatch and octopus door."""

    def gates(self, **how):
        for gate in Gate.LEVERS:
            for human in ("May", "Cody"):
                for red_first in (True, False):
                    yield (gate, human, red_first), Gate(gate, human, red_first, **how)

    def test_the_rules_point_every_placed_lever_at_its_ready_bound(self):
        for what, gate in self.gates():
            for lever in gate.levers:
                turn = lever.rotor.Rotation
                way = full.HELP["LeverWay"](lever.rotor.axis, lever.magnet.WorldLocation - lever.rotor.WorldLocation, turn.LowerBound > 0)
                self.assertGreater(way.DotProduct(gate.way(lever)), 0.5, (what, lever.Name.ToString()))
                other = full.HELP["OtherLever"](lever.Name.ToString())
                self.assertEqual(full.HELP["OtherLever"](other), lever.Name.ToString())
                self.assertIn(other, [each.Name.ToString() for each in gate.levers])

    def test_the_companion_takes_the_other_lever_and_the_gate_opens(self):
        for pace in (900.0, 2700.0):
            for what, gate in self.gates(pace=pace):
                self.assertTrue(gate.run(20, lambda: gate.open), (what, pace, gate.state.Step, gate.mine.rotor.Rotation.Value, gate.log))
                self.assertEqual((gate.teleports, gate.wrong), ([], 0.0), what)
                gate.human.holds = None
                gate.run(2)
                self.assertEqual((gate.state.Step, gate.state.Target, gate.companion.magnet), ("", None, None), what)
                self.assertFalse(gate.station["HoldsPosition"](gate.companion), what)

    def test_it_stays_on_the_human_s_side_of_a_gate_on_land(self):
        for aside in (250.0, 900.0):
            for what, gate in self.gates(aside=aside):
                if gate.wet:
                    continue
                out = gate.mine.rotor.axis
                side = (gate.human.ActorLocation - gate.mine.rotor.WorldLocation).DotProduct(out)
                gate.run(20, lambda: gate.open)
                self.assertTrue(gate.open, what)
                self.assertGreater((gate.companion.ActorLocation - gate.mine.rotor.WorldLocation).DotProduct(out) * side, 0.0, what)

    def test_a_switch_keeps_both_levers(self):
        for what, gate in self.gates():
            self.assertTrue(gate.run(15, lambda: gate.companion.magnet is gate.mine), what)
            gate.human.holds, gate.companion.holds = None, gate.mine.magnet
            place = gate.human.ActorLocation
            gate.switch()
            gate.theirs, gate.mine = gate.mine, gate.theirs
            self.assertTrue(gate.run(15, lambda: gate.open), (what, gate.log))
            self.assertEqual(gate.teleports, [])
            self.assertLess((gate.companion.ActorLocation - place).Size(), 1600.0, what)

    def test_a_short_release_is_no_end_and_a_long_one_frees_the_companion(self):
        gate = Gate("Cave", "May", False)
        self.assertTrue(gate.run(10, lambda: gate.companion.magnet is gate.mine))
        gate.human.holds = None
        gate.run(0.3)
        self.assertEqual(gate.state.Step, "Pulling Lever")
        gate.run(4)
        self.assertEqual((gate.state.Step, gate.companion.magnet, gate.open), ("", None, False))
        self.assertFalse(gate.station["HoldsPosition"](gate.companion))

    def test_a_latched_lever_still_asks_for_the_other(self):
        gate = Gate("Town", "Cody", True)
        turn = gate.theirs.rotor.Rotation
        gate.companion.ActorLocation = gate.companion.ActorLocation + gate.theirs.rotor.axis * 2500.0
        gate.run(0.1)
        turn.Value, gate.latched, gate.human.holds = turn.LowerBound, True, None
        self.assertTrue(gate.run(15, lambda: gate.open), gate.log)

    def test_off_coop_death_and_unload_leave_the_levers_alone(self):
        def off(gate):
            gate.automatic = False

        def coop(gate):
            gate.adapts = False

        def death(gate):
            gate.companion.dead = True

        def unload(gate):
            for lever in gate.levers:
                lever.loaded = False

        for change in (off, coop, death, unload):
            gate = Gate("Core", "May", True)
            change(gate)
            gate.run(6)
            self.assertEqual((gate.state.Step, gate.mine.rotor.Rotation.Value, gate.teleports), ("", 0.0, []), change.__name__)
        gate = Gate("Core", "May", True)
        gate.run(1.0)
        gate.companion.dead = True
        gate.run(1.0)
        self.assertEqual(gate.state.Step, "")
        gate.companion.dead = False
        self.assertTrue(gate.run(15, lambda: gate.open), "a respawn goes back to the lever")


class Wall(Pair):
    """The placed ice wall with the original player magnet: half a second of charge, 0.4 of flight, perch while held, smash with both."""

    AT, NORMAL, HALF = V(-22545, -128205, 9214), V(-0.47, 0.88, -0.07).GetSafeNormal(), 2100.0
    STARTS = V(-22925, -130030, 8957), V(-25160, -127119, 9047)
    IDLE, CHARGE, LAUNCH, PERCH, LEAVE, STUN = range(6)

    def __init__(self, human="May", near=0, automatic=True, pace=900.0):
        super().__init__(human, automatic)
        self.water, self.pace, self.alone, self.single = {"May": False, "Cody": False}, pace, False, 0
        self.wall = Named("MagneticPlayerAttractionBreakableObstacle1_1", ActorLocation=self.AT, ActorUpVector=self.NORMAL, loaded=True, BreakableComponent=NS(Broken=False))
        self.walls_up = [self.wall]
        for index, player in enumerate((self.human, self.companion)):
            player.ActorLocation = self.STARTS[index if near == 0 else 1 - index]
        for player in self.players.values():
            player.pull = NS(AttractionState=self.IDLE, GetDistance=lambda _: 2500.0)
            player.since, player.charged, player.perched, player.pressed = 0.0, False, False, False
        self.asks = False
        self.answers = subset.load(source("ItoSecondHand.as"), ["AnswersWall"], subset.Names("ItoSecondHand", ENUMS), {**self.base(), **full.HELP_DATA, "UItoSecondHandState": NS(Get=lambda: self.state)})[0]["AnswersWall"]

    def side(self, at):
        return (at - self.AT).DotProduct(flat(self.NORMAL))

    def lateral(self, at):
        return abs((at - self.AT).DotProduct(V(-self.NORMAL.Y, self.NORMAL.X, 0)))

    def trace_floor(self, top, bottom, *rest):
        rest[4].bBlockingHit, rest[4].ImpactNormal, rest[4].ImpactPoint = True, V(0, 0, 1), V(top.X, top.Y, 8957.0)
        return True

    def presses(self, player):
        if player is self.human:
            return self.asks
        return self.hold is not None and self.now - self.hold < 0.05 and player.aim is self.human.pull

    def state_of(self, player):
        """The launch of a character lives on the component of the other one."""
        return player.OtherPlayer.pull.AttractionState

    def enter(self, player, state):
        player.OtherPlayer.pull.AttractionState, player.since = state, self.now
        if state == self.IDLE:
            player.charged = player.perched = False

    def attract(self, player):
        other, down = player.OtherPlayer, self.presses(player)
        state, passed, fresh = self.state_of(player), self.now - player.since, down and not player.pressed
        player.pressed = down
        crosses = self.side(player.ActorLocation) * self.side(other.ActorLocation) < 0 and not self.wall.BreakableComponent.Broken
        if state == self.IDLE:
            if fresh and passed > 0.2 and player.ActorLocation.Distance(other.ActorLocation) < 4000.0 and not (other.charged and not other.perched):
                self.enter(player, self.CHARGE)
        elif state == self.CHARGE:
            if not player.charged:
                player.charged = passed >= 0.5
                if not player.charged and not down:
                    self.enter(player, self.IDLE)
            elif self.state_of(other) == self.CHARGE:
                if other.charged:
                    self.smash() if crosses else self.fail(player)
            elif crosses:
                self.enter(player, self.LAUNCH)
            else:
                self.fail(player)
        elif state == self.LAUNCH and passed >= 0.4:
            player.ActorLocation = self.AT + self.NORMAL * math.copysign(60.0, self.side(player.ActorLocation))
            player.perched = True
            self.enter(player, self.PERCH)
            player.perched = True
        elif state == self.PERCH:
            if not down and self.state_of(other) == self.IDLE:
                at = self.AT + flat(self.NORMAL) * math.copysign(700.0, self.side(player.ActorLocation))
                player.ActorLocation = V(at.X, at.Y, 8957.0)
                self.enter(player, self.IDLE)
            elif other.perched:
                self.smash()
            elif player is self.human and not self.answers():
                self.alone = True
                self.smash()
        elif state == self.STUN and passed > 1.0:
            self.enter(player, self.IDLE)

    def fail(self, player):
        self.single += 1
        self.enter(player, self.IDLE)

    def smash(self):
        self.wall.BreakableComponent.Broken = True
        for player in self.players.values():
            self.enter(player, self.STUN)

    def tick(self):
        for player in self.players.values():
            if not player.dead:
                self.attract(player)
        companion, before = self.companion, self.companion.ActorLocation
        if self.state_of(companion) == self.IDLE and not companion.dead:
            self.dt, kept = self.dt * self.pace / 900.0, self.dt
            self.swim()
            self.dt = kept
            after = companion.ActorLocation
            if not self.wall.BreakableComponent.Broken and self.side(before) * self.side(after) < 0 and self.lateral(after) < self.HALF:
                companion.ActorLocation = before
        self.instances[self.human.who]["TickActive"](self.dt)
        self.now += self.dt


class IceWallTests(unittest.TestCase):
    def test_it_walks_to_its_side_waits_there_and_launches_with_the_human(self):
        for human in ("May", "Cody"):
            for near in (0, 1):
                for pace in (900.0, 2700.0):
                    wall = Wall(human, near, pace=pace)
                    side = wall.side(wall.companion.ActorLocation)
                    wall.run(6)
                    self.assertEqual((wall.state.Step, wall.state_of(wall.companion)), ("Waiting at Ice Wall", wall.IDLE), (human, near, "nothing starts before the human does"))
                    self.assertGreater(wall.side(wall.companion.ActorLocation) * side, 0.0, "it never goes round the wall")
                    self.assertLess(abs(abs(wall.side(wall.companion.ActorLocation)) - 800.0), 200.0)
                    spot = wall.AT + flat(wall.NORMAL) * -math.copysign(900.0, side)
                    wall.human.ActorLocation, wall.asks = V(spot.X, spot.Y, 8957.0), True
                    self.assertTrue(wall.run(6, lambda: wall.wall.BreakableComponent.Broken), wall.log)
                    self.assertEqual((wall.alone, wall.single, wall.teleports), (False, 0, []), "both broke it together")
                    wall.asks = False
                    wall.run(2)
                    self.assertEqual((wall.state.Step, wall.state.WallSince, wall.companion.aim), ("", -100.0, None))
                    self.assertFalse(wall.station["HoldsPosition"](wall.companion), "Smart Follow has it again")

    def test_a_launch_before_it_is_in_place_is_answered(self):
        wall = Wall()
        wall.run(6)
        wall.asks = True
        spot = wall.AT - flat(wall.NORMAL) * 900.0
        wall.human.ActorLocation = V(spot.X, spot.Y, 8957.0)
        wall.companion.ActorLocation = wall.AT + flat(wall.NORMAL) * 1500.0
        self.assertTrue(wall.run(6, lambda: wall.wall.BreakableComponent.Broken))
        self.assertFalse(wall.alone)

    def test_a_companion_that_cannot_answer_leaves_the_solo_smash(self):
        wall = Wall()
        wall.run(6)
        wall.presses = lambda player: player is wall.human and wall.asks
        spot = wall.AT - flat(wall.NORMAL) * 900.0
        wall.human.ActorLocation, wall.asks = V(spot.X, spot.Y, 8957.0), True
        self.assertFalse(wall.run(4, lambda: wall.wall.BreakableComponent.Broken), "the companion gets its time first")
        self.assertTrue(wall.run(6, lambda: wall.wall.BreakableComponent.Broken))
        self.assertTrue(wall.alone)

    def test_both_on_one_side_automatic_off_and_coop_keep_the_earlier_rule(self):
        together, off, coop = Wall(), Wall(automatic=False), Wall()
        together.companion.ActorLocation = together.human.ActorLocation + V(200, 0, 0)
        coop.adapts = False
        for wall in (together, off, coop):
            before = wall.companion.ActorLocation
            wall.run(5)
            self.assertEqual((wall.state.Step, wall.answers()), ("", False))
            self.assertEqual((wall.companion.ActorLocation - before).Size(), 0.0)

    def test_a_switch_changes_who_waits(self):
        wall = Wall()
        wall.run(6)
        places = {who: wall.side(player.ActorLocation) for who, player in wall.players.items()}
        wall.switch()
        wall.run(5)
        self.assertEqual(wall.state.Step, "Waiting at Ice Wall")
        for who, player in wall.players.items():
            self.assertGreater(wall.side(player.ActorLocation) * places[who], 0.0, who)
        wall.asks = True
        self.assertTrue(wall.run(6, lambda: wall.wall.BreakableComponent.Broken), wall.log)
        self.assertFalse(wall.alone)

    def test_a_death_a_broken_wall_and_an_unload_end_it(self):
        wall = Wall()
        wall.run(3)
        wall.companion.dead = True
        wall.run(1)
        self.assertEqual(wall.state.Step, "")
        wall.companion.dead = False
        wall.companion.ActorLocation = wall.STARTS[1]
        wall.run(6)
        self.assertEqual(wall.state.Step, "Waiting at Ice Wall", "a respawn at the checkpoint goes back to its side")
        for end in ("broken", "unloaded"):
            wall = Wall()
            wall.run(3)
            if end == "broken":
                wall.wall.BreakableComponent.Broken = True
            else:
                wall.wall.loaded, wall.walls_up = False, []
            wall.run(3)
            self.assertEqual((wall.state.Step, wall.state.Target), ("", None), end)

    def test_the_original_attraction_lets_the_answer_through(self):
        text = patched("Cake/LevelSpecific/SnowGlobe/Magnetic/PlayerAttraction/Capabilities/MagneticPlayerAttractionCapability.as")
        self.assertIn("ItoSecondHand::WorksWall()", body(text, "void ItoKeepAnchor()"))
        self.assertIn("ItoSecondHand::AnswersWall()", body(text, "bool ItoSmashesAlone()"))
        self.assertIn("ItoSecondHand::CarriesLauncher(Player)", body(source("ItoCompanionCapability.as"), "bool CarriedByPuzzle("))


# ------------------------------------------------------------------ the forest passages

class Leaf:
    """One SnowGlobeMagnetRotatingComponent: its magnets and the boxes that block the Visibility line, in the frame the cooked level places."""

    def __init__(self, name, pivot, x, y, z, magnets, boxes, low, high, force, spring, reach, lean=0.0, full=False):
        self.x, self.y, self.z, self.boxes, self.force, self.spring, self.reach, self.lean, self.full = V(*x), V(*y), V(*z), boxes, force, spring, reach, lean, full
        self.actor = Named(name)
        self.WorldLocation, self.LocalRotationAxis, self.bIsDisabled = W(*pivot), V(0, 0, 1), False
        self.WorldTransform = NS(TransformVector=lambda _: self.z)
        self.Rotation = NS(Value=0.0, Velocity=0.0, LowerBound=low, UpperBound=high)
        self.spots, self.InfluenceMagnets = [V(*spot) for spot, _ in magnets], subset.Array()
        for _, red in magnets:
            self.InfluenceMagnets.append(NS(red=red, leaf=self, Owner=self.actor, bIsDisabled=False, DeactivationDistance=reach + (1500.0 if full else 500.0), WorldLocation=V(), HasOppositePolarity=lambda p, red=red: red != p.cody))
        self.place()

    def axes(self):
        turn = math.radians(self.Rotation.Value + self.lean)
        return self.x * math.cos(turn) + self.y * math.sin(turn), self.y * math.cos(turn) - self.x * math.sin(turn), self.z

    def out(self, spot):
        x, y, z = self.axes()
        return self.WorldLocation + x * spot.X + y * spot.Y + z * spot.Z

    def inside(self, at):
        away = at - self.WorldLocation
        return V(*(away.DotProduct(axis) for axis in self.axes()))

    def place(self):
        for magnet, spot in zip(self.InfluenceMagnets, self.spots):
            magnet.WorldLocation = self.out(spot)

    def sees(self, magnet, at):
        start, end = self.inside(magnet.WorldLocation), self.inside(at)
        return not any(box.hit(start, end) for box in self.boxes)

    def turn(self, pulls, dt):
        """The original tick: the sign of the cross product or all of it, against a constant spring or the log's gravity."""
        spin, total = self.Rotation, 0.0
        if self.bIsDisabled:
            return
        for magnet, player in pulls:
            arm, pull = (magnet.WorldLocation - self.WorldLocation), player.WorldLocation - magnet.WorldLocation
            arm, pull = (arm - self.z * arm.DotProduct(self.z)).GetSafeNormal(), pull.GetSafeNormal() * (1.0 if magnet.HasOppositePolarity(player) else -1.0)
            share = arm.CrossProduct(pull - self.z * pull.DotProduct(self.z)).DotProduct(self.z)
            total += self.force * (share if self.full else math.copysign(1.0, share))
        spring = self.spring * (abs(math.sin(math.radians(spin.Value))) if self.full else 1.0)
        if abs(spin.Value) > 0.01:
            total -= math.copysign(spring, spin.Value)
        spin.Velocity += (total - 1.2 * spin.Velocity) * dt
        spin.Value += spin.Velocity * dt
        if not spin.LowerBound < spin.Value < spin.UpperBound:
            spin.Value, spin.Velocity = max(spin.LowerBound, min(spin.UpperBound, spin.Value)), 0.0
        self.place()


def box(low, high):
    return Box(low, high)


BLOCKER = box((31, -22, 12), (669, 22, 1028))
RAILS = [box((-32, 8, -504), (501, 519, 503)), box((333, 14, 132), (1918, 525, 170))]
LEAVES = {
    "Gate": lambda: [Leaf("BP_SnowGlobe_Forest_Door_2", (-12895, -58969, 4162), (0.138, -0.99, 0), (0.99, 0.138, 0), (0, 0, 1), [((339, 25, 523), True), ((339, -25, 523), True)], [BLOCKER], -2.0, 90.0, 800.0, 750.0, 2000.0),
                     Leaf("BP_SnowGlobe_Forest_Door2_2", (-12720, -60232, 4162), (-0.133, 0.991, 0), (-0.991, -0.133, 0), (0, 0, 1), [((340, 25, 523), False)], [BLOCKER], -90.0, 2.0, 800.0, 750.0, 2000.0)],
    "Platform": lambda: [Leaf("BP_SnowGlobe_Forest_FlipPlatform", (-26575, -58323, 4793), (0, 0, 1), (0.588, 0.809, 0), (-0.809, 0.588, 0), [((1261, 0, 0), False)], [], 0.0, 90.0, 500.0, 400.0, 3000.0)],
    "MillDoor": lambda: [Leaf("BP_SnowGlobe_Forest_FlipDoor_2", (-47825, -74754, 8815), (0, 0, 1), (-0.719, 0.695, 0), (-0.695, -0.719, 0), [((641, -27.7, 0), False)], [box((-33, -27, -304), (1031, 71, 299))], -2.0, 81.5, 500.0, 400.0, 2000.0)],
    "Bridges": lambda: [Leaf("BP_SnowGlobe_Forest_Bridge2", (-70509, -54699, 12879), (0.9974, -0.0718, 0), (0.0718, 0.9974, 0), (0, 0, 1), [((2449.5, 250, -112), True)], RAILS, 0.0, 70.0, 350.0, 300.0, 3300.0, 20.0),
                        Leaf("BP_SnowGlobe_Forest_Bridge4", (-70635, -49636, 12880), (-0.9945, 0.105, 0), (-0.105, -0.9945, 0), (0, 0, 1), [((2449.5, 250, -112), False)], RAILS, 0.0, 70.0, 350.0, 300.0, 3300.0, 20.0)],
    "Log": lambda: [Leaf("BP_SnowGlobe_Forest_LogRotate_4", (-21586, -56927, 5095), (1, 0, 0), (0, 1, 0), (0, 0, 1), [((-1300, -51, -197), True)], [], -360.0, 360.0, 200.0, 150.0, 2000.0, full=True)],
}
KIND = {name.split("::")[1]: value for name, value in ENUMS.items() if name.startswith("EItoPassage::")}
SIDE = {name.split("::")[1]: value for name, value in ENUMS.items() if name.startswith("EItoPassageSide::")}


class Forest(Hanging):
    """One passage of SnowGlobe_Forest_BP on its measured floors, with a human who plays only its own half."""

    MODULE, OWN, LOOP, ROPE = TURNS, "ItoPassage", TAKE, 795.0
    LIVE = ("FirstName", "Framed", "KindAt", "IsEngaged", "Runs", "CarriesRider", "KindName")
    BEGIN = {"Gate": (-1300, 100, 40), "Platform": (-2500, 100, -133), "MillDoor": (-700, 50, 3), "Bridges": (-2900, -400, 45), "Log": (-900, 0, -1314)}

    def __init__(self, kind, human="May", **options):
        self.kind = kind
        super().__init__(human, **options)
        self.move(self.human, self.BEGIN[kind])
        self.move(self.companion, tuple(part + shift for part, shift in zip(self.BEGIN[kind], (-250, 100, 0))))

    def build(self):
        self.leaves, self.idle, self.shut = LEAVES[self.kind](), False, False
        self.point = NS(WorldLocation=V(), actor=self.leaves[0].actor) if self.kind == "Log" else None
        self.state.Resolved = KIND[self.kind]
        for player in self.players.values():
            player.press, player.angle, player.swung, player.over, player.held = False, 0.0, 0.0, False, None

    def stubs(self):
        def resolve(state, kind):
            if self.shut or kind != KIND[self.kind]:
                return False
            state.First, state.FirstLeaf, state.Point = self.leaves[0].actor, self.leaves[0], self.point
            state.Second, state.SecondLeaf = (self.leaves[1].actor, self.leaves[1]) if len(self.leaves) > 1 else (None, None)
            return True
        return {"Resolve": resolve}

    def more(self):
        return {"ItoMagnetCoop": NS(Want=self.want, Accepts=lambda *_: True, Reaches=lambda m, p: not m.leaf.bIsDisabled and m.WorldLocation.Distance(p.WorldLocation) < m.leaf.reach)}

    def want(self, player, magnet):
        self.wanted = (player, magnet, self.now)

    def move(self, player, place):
        player.ActorLocation = self.rules.Spot(KIND[self.kind], V(*place))
        player.WorldLocation = player.ActorLocation + V(0, 0, 90)

    def here(self, player):
        return self.rules.Local(KIND[self.kind], player.ActorLocation)

    def side(self, player):
        return self.rules.SideOf(KIND[self.kind], player.ActorLocation)

    def across(self, player):
        return player.mode == "ground" and self.side(player) == SIDE["Across"]

    def both_across(self):
        return all(self.across(player) for player in self.players.values())

    def share(self, index=0):
        return self.rules.OpenOf(self.leaves[index])

    # -- floors and walls

    def height(self, here):
        """The measured floor under a place, as a height from the passage's origin."""
        x, y = here.X, here.Y
        if self.kind == "Gate":
            return 40.0
        if self.kind == "Platform":
            if x < -2100:
                return -133.0
            return 60.0 if x > -50 else 48.0 if x > -1268 and abs(y) < 280 and self.share() > 0.95 else None
        if self.kind == "MillDoor":
            floor = 3.0 if x < 100 else min(148.0 + (x - 1000) * 0.13, -30.0 + (x - 100) * 0.2) if x < 1000 else 148.0 + (x - 1000) * 0.13
            return max(floor, 28.0 + x * 0.148) if 0 < x < 1031 and abs(y) < 300 and self.share() > 0.9 else floor
        if self.kind == "Bridges":
            if x < -2500:
                return None if x > -2780 and 100 < y < 560 else 45.0
            spot = self.leaves[0].inside(self.rules.Spot(KIND["Bridges"], here))
            return 35.0 if 0 < spot.X < 2550 and 10 < spot.Y < 520 else None
        if -2300 < x < -350 and -700 < y < 1600:
            return -1314.0
        return -450.0 if x > 300 and y < -1900 - (900 - x) * 0.6 else -450.0 if x > 1400 and y < -1300 else None

    def floor(self, at, under=60.0):
        here = self.rules.Local(KIND[self.kind], at)
        height = self.height(here)
        return None if height is None or height > here.Z + under else self.rules.Origin(KIND[self.kind]).Z + height

    def trace_floor(self, top, bottom, *rest):
        height = self.floor(top, 0.0)
        if height is None or height < bottom.Z:
            return False
        rest[4].bBlockingHit, rest[4].ImpactNormal, rest[4].ImpactPoint = True, V(0, 0, 1), V(top.X, top.Y, height)
        return True

    def walls(self, at):
        kind = KIND[self.kind]
        if self.kind == "Gate":
            for leaf in self.leaves:
                spot = leaf.inside(at)
                if -30 < spot.X < 680 and abs(spot.Y) < 70:
                    return leaf.out(V(spot.X, math.copysign(70, spot.Y), spot.Z)), leaf.axes()[1]
        here = self.rules.Local(kind, at)
        outer = abs(here.Y) > (610 if self.kind == "Gate" else 250)
        if self.kind in ("Gate", "MillDoor") and abs(here.X) < 45 and (outer or (self.kind == "MillDoor" and self.share() < 0.9)):
            return self.rules.Spot(kind, V(math.copysign(45, here.X), here.Y, here.Z)), self.rules.Way(kind)
        return at, None

    # -- one frame

    def magnet_of(self, player):
        """What the original magnet button holds: in reach, in sight, and not from the mechanism's own planks."""
        if player is self.companion:
            wish = [self.wanted[1]] if self.is_wanted(player) else []
        else:
            wish = [magnet for leaf in self.leaves for magnet in leaf.InfluenceMagnets] if player.press else []
        seen = [m for m in wish if not m.leaf.bIsDisabled and m.WorldLocation.Distance(player.WorldLocation) < (m.DeactivationDistance if player.held is m else m.leaf.reach) and m.leaf.sees(m, player.WorldLocation)]
        if self.kind in ("MillDoor", "Bridges") and player.mode == "ground" and self.side(player) == SIDE["Between"]:
            seen = [m for m in seen if m.leaf is not self.leaves[0]]
        return player.held if player.held in seen else min(seen, key=lambda m: m.WorldLocation.Distance(player.WorldLocation), default=None)

    def world(self):
        pulls = []
        for player in self.players.values():
            player.WorldLocation = player.ActorLocation + V(0, 0, 90)
            player.held = None if player.dead else self.magnet_of(player)
            player.magnet = player.held.leaf.actor if player.held is not None else None
            if player.held is not None:
                pulls.append((player.held, player))
        for leaf in self.leaves:
            leaf.turn([pull for pull in pulls if pull[0].leaf is leaf], self.dt)
        if self.point is not None:
            self.point.WorldLocation = self.leaves[0].out(V(1118, 88, -370))
        if self.kind == "Bridges" and min(self.share(0), self.share(1)) > 0.97:
            self.leaves[0].bIsDisabled = self.leaves[1].bIsDisabled = True
        if self.kind == "MillDoor":
            for player in self.players.values():
                self.lift(player)
        for player in self.players.values():
            if self.here(player).Z < -2600 and not player.dead:
                self.kill(player)

    def lift(self, player):
        """The rising door takes whoever is still over it back inside."""
        here, lean = self.here(player), self.leaves[0].Rotation.Value
        angle = math.degrees(math.atan2(here.X, max(1.0, here.Z)))
        if not 0 < here.X < 1031 or math.hypot(here.X, here.Z) > 1031 or abs(here.Y) > 300:
            player.over = False
        elif lean >= min(angle, 80.0) - 4:
            player.over = True
        elif player.over:
            self.move(player, (-100, here.Y, 3))
            player.mode, player.velocity, player.over = "ground", V(), False

    # -- the human

    def go(self, player, place, jump=False):
        player.goal = NS(arrive=40.0, at=self.now, glide=False, jump=2 if jump else 0, wall=False, press=None, goal=self.rules.Spot(KIND[self.kind], place))

    def play(self):
        human, partner = self.human, self.companion
        human.goal, human.press = None, False
        if not self.idle and not human.dead:
            getattr(self, "play_" + {"Bridges": "bridges", "Log": "log"}.get(self.kind, "leaf"))(human, partner)

    def play_leaf(self, human, partner):
        kind, may, mine, theirs = KIND[self.kind], not human.cody, self.side(human), self.side(partner)
        waits = theirs != SIDE["Across"]
        if waits and self.rules.Holds(kind, may, mine):
            place = self.rules.HoldPlace(kind, may, mine == SIDE["Start"])
            near = flat(human.ActorLocation - self.rules.Spot(kind, place)).Size() < 150
            turned = human.held is not None and human.held.leaf.Rotation
            stuck = turned and abs(turned.Value) < 3
            human.stuck = getattr(human, "stuck", 0.0) + self.dt if stuck else 0.0
            human.press = near and human.stuck < 1.5
            if not near:
                self.go(human, place)
            return
        if mine == SIDE["Across"] and human.mode == "ground":
            return
        held = next((index for index, leaf in enumerate(self.leaves) if partner.held is not None and partner.held.leaf is leaf), None)
        if mine == SIDE["Start"] and (held is None or self.share(held) < 0.95):
            return
        lane = -250.0 if held == 1 else 250.0
        entry, here = self.rules.EntryPlace(kind, lane), self.here(human)
        if mine == SIDE["Start"] and (here.X < entry.X - 120 or abs(here.Y - entry.Y) > 150):
            self.go(human, entry)
        else:
            self.go(human, self.rules.ExitPlace(kind, lane), human.mode == "ground" and self.rules.JumpsHere(kind, here.X))

    def play_bridges(self, human, partner):
        here = self.here(human)
        if not human.cody:
            place, human.press = self.rules.PullPlace(), self.share() > 0.72
        else:
            kept = partner.held is not None and self.share() > 0.72
            if not kept and here.X < -2530:
                place, human.press = self.rules.PushPlace(), here.Y > 700
            elif here.X < -2530 and flat(here - self.rules.BridgeEntry()).Size() > 150:
                place = self.rules.BridgeEntry()
            else:
                place = self.rules.BridgeEnd()
                human.press = flat(here - place).Size() < 200
        if flat(here - place).Size() > 60:
            self.go(human, self.rules.NextOnPlatform(here, place) if here.X < -2530 else place)

    def play_log(self, human, partner):
        here, log = self.here(human), self.leaves[0].Rotation
        if human.mode == "swing":
            goal = self.rules.Spot(KIND["Log"], self.rules.Plateau())
            self.go(human, self.rules.Plateau())
            to = flat(goal - human.ActorLocation)
            if flat(self.point.WorldLocation - goal).Size() < 1600 and abs(log.Velocity) < 20 and human.swung > 1 and abs(human.angle) > 39 and JUMPS["JumpsWell"](human.velocity, V(0, 0, 1), to, abs(human.angle) / 60.0):
                human.mode, human.point = "air", None
                human.velocity = human.velocity.GetSafeNormal() * max(1800.0, min(2200.0, human.velocity.Size()))
                human.left = True
            return
        left = getattr(human, "left", False)
        if human.mode == "air":
            if left:
                self.go(human, self.rules.Plateau())
            elif self.can_take(human, self.point, None):
                human.mode, human.point, human.swung = "swing", self.point, 0.0
            return
        if self.across(human):
            human.press = human.cody and partner.mode == "swing"
            self.go(human, self.rules.LogPush())
        elif partner.mode == "swing" and not human.cody:
            human.press = True
            self.go(human, self.rules.LogPull(human.held is not None))
        elif human.cody or self.across(partner):
            below = flat(here - self.rules.LogGrapple()).Size() < 100
            self.go(human, self.rules.LogGrapple())
            if below and abs(log.Value) < 10 and abs(log.Velocity) < 20:
                human.goal.goal, human.goal.jump = self.point.WorldLocation, 2


class PassageTests(unittest.TestCase):
    """One character keeps a passage open and the other crosses, then the other way round, without a switch."""

    def crosses(self, kind, human, **options):
        forest = Forest(kind, human, **options)
        done = (lambda: forest.leaves[0].bIsDisabled) if kind == "Bridges" else (lambda: forest.across(forest.companion)) if kind == "MillDoor" else forest.both_across
        self.assertTrue(forest.run(90, done), f"{kind} {human} {options}" + forest.trace())
        self.assertEqual(forest.placed, [], "no recovery is needed" + forest.trace())
        return forest

    def test_both_humans_cross_every_passage(self):
        for kind in LEAVES:
            for human in ("May", "Cody"):
                for speed in (1.0, 3.0):
                    with self.subTest(kind=kind, human=human, speed=speed):
                        forest = self.crosses(kind, human, speed=speed)
                        if kind == "MillDoor" and human == "May":
                            continue
                        forest.run(0.3)
                        self.assertEqual(forest.state.Kind, KIND["None"], forest.trace())
                        self.assertIsNone(forest.station["SeparatedPuzzle"](), "Smart Follow is back")

    def test_only_a_clear_line_turns_a_leaf(self):
        """The same boxes that make the game's players take these sides: Cody first on the bridge, May alone on the mill door."""
        forest = Forest("Bridges")
        red = forest.leaves[0]
        eye = lambda place: forest.rules.Spot(KIND["Bridges"], place) + V(0, 0, 90)
        self.assertFalse(red.sees(red.InfluenceMagnets[0], eye(forest.rules.PullPlace())) and red.InfluenceMagnets[0].WorldLocation.Distance(eye(forest.rules.PullPlace())) < red.reach)
        self.assertTrue(red.sees(red.InfluenceMagnets[0], eye(forest.rules.PushPlace())))
        red.Rotation.Value = 52.0
        red.place()
        self.assertTrue(red.sees(red.InfluenceMagnets[0], eye(forest.rules.PullPlace())))
        self.assertLess(red.InfluenceMagnets[0].WorldLocation.Distance(eye(forest.rules.PullPlace())), red.reach)
        for kind in ("Gate", "Platform", "MillDoor"):
            world = Forest(kind)
            for may in (True, False):
                for side in ("Start", "Across"):
                    place = world.rules.HoldPlace(KIND[kind], may, side == "Start")
                    if not world.rules.Holds(KIND[kind], may, SIDE[side]):
                        continue
                    leaf = world.leaves[1 if kind == "Gate" and may and side == "Across" else 0]
                    player = world.players["May" if may else "Cody"]
                    for share in (0.0, 0.25, 0.5, 0.75, 0.97):
                        leaf.Rotation.Value = share * (leaf.Rotation.UpperBound if leaf.Rotation.UpperBound > 10 else leaf.Rotation.LowerBound)
                        leaf.place()
                        world.move(player, (place.X, place.Y, place.Z))
                        magnet = world.rules.MagnetFor(leaf, player, False)
                        self.assertIsNotNone(magnet, (kind, may, side, share))
                        self.assertTrue(leaf.sees(magnet, player.WorldLocation), (kind, may, side, share))
        mill = Forest("MillDoor")
        mill.move(mill.players["Cody"], (1350, 0, 175))
        self.assertFalse(mill.leaves[0].sees(mill.leaves[0].InfluenceMagnets[0], mill.players["Cody"].WorldLocation), "nobody holds the mill door from the yard")

    def test_a_switch_in_the_middle_keeps_both_places(self):
        for kind in LEAVES:
            for human in ("May", "Cody"):
                with self.subTest(kind=kind, human=human):
                    forest = Forest(kind, human)
                    self.assertTrue(forest.run(30, lambda: forest.state.Kind == KIND[kind] and (forest.companion.held is not None or forest.state.bCrossing or forest.companion.mode == "swing")), forest.trace())
                    before = {who: V(p.ActorLocation.X, p.ActorLocation.Y, p.ActorLocation.Z) for who, p in forest.players.items()}
                    forest.switch()
                    self.assertEqual(forest.state.Kind, KIND["None"])
                    for who, at in before.items():
                        self.assertLess(at.Distance(forest.players[who].ActorLocation), 1.0)
                    done = (lambda: forest.leaves[0].bIsDisabled) if kind == "Bridges" else (lambda: forest.across(forest.companion)) if kind == "MillDoor" else forest.both_across
                    self.assertTrue(forest.run(120, done), forest.trace())

    def test_a_fall_returns_to_the_same_passage(self):
        for kind in ("Platform", "Bridges", "Log"):
            forest = Forest(kind, "Cody" if kind == "Platform" else "May")
            started = (lambda: forest.companion.mode == "air") if kind != "Bridges" else (lambda: forest.state.bCrossing and forest.here(forest.companion).X > -1500)
            self.assertTrue(forest.run(60, started), forest.trace())
            forest.companion.mode, forest.companion.point, forest.companion.velocity = "air", None, V()
            forest.move(forest.companion, (-1500 if kind != "Log" else 300, 0, -700 if kind != "Log" else -1800))
            forest.run(0.2)
            self.assertEqual(len(forest.placed), 1, forest.trace())
            self.assertEqual(forest.rules.SideOf(KIND[kind], forest.teleports[-1][1]), SIDE["Start"], kind)
            done = (lambda: forest.leaves[0].bIsDisabled) if kind == "Bridges" else forest.both_across
            self.assertTrue(forest.run(120, done), forest.trace())
            self.assertEqual(len(forest.placed), 1, forest.trace())

    def test_a_human_who_keeps_nothing_open_gets_the_regroup(self):
        forest = Forest("Platform", "May")
        self.assertTrue(forest.run(60, lambda: forest.across(forest.human)), forest.trace())
        forest.idle = True
        self.assertTrue(forest.run(20, lambda: forest.state.Kind == KIND["None"]), forest.trace())
        self.assertIn("keeps nothing open", forest.state.Outcome)
        forest.run(3)
        self.assertEqual(forest.state.Kind, KIND["None"], "it does not start over by itself")
        forest.idle = False
        self.assertTrue(forest.run(60, forest.both_across), "holding it again is enough" + forest.trace())

    def test_walking_away_ends_it(self):
        forest = Forest("Gate", "May")
        self.assertTrue(forest.run(20, lambda: forest.state.Kind == KIND["Gate"]), forest.trace())
        forest.idle = True
        forest.move(forest.human, (-2600, 0, 40))
        forest.run(3.5)
        self.assertEqual(forest.state.Kind, KIND["None"])
        self.assertIn("left", forest.state.Outcome)

    def test_death_unload_recall_option_and_coop(self):
        for kind in LEAVES:
            for change in (lambda s: setattr(s, "loading", True), lambda s: setattr(s, "shut", True), lambda s: setattr(s, "automatic", False), lambda s: s.kill(s.human), lambda s: s.kill(s.companion), lambda s: setattr(s, "recall", True)):
                forest = Forest(kind, "Cody")
                self.assertTrue(forest.run(20, lambda: forest.state.Kind == KIND[kind]), forest.trace())
                change(forest)
                forest.run(0.1)
                self.assertEqual(forest.state.Kind, KIND["None"])
                self.assertIsNone(forest.station["SeparatedPuzzle"]())
            for off in (Forest(kind, automatic=False), Forest(kind, solo=False)):
                off.run(5)
                self.assertEqual(off.state.Kind, KIND["None"])
                self.assertIsNone(off.companion.magnet)
        forest = Forest("Gate", "Cody")
        self.assertTrue(forest.run(20, lambda: forest.companion.held is not None), forest.trace())
        forest.kill(forest.human)
        forest.run(1)
        forest.respawn(forest.human, forest.rules.Spot(KIND["Gate"], V(-1300, 100, 40)))
        self.assertTrue(forest.run(60, forest.both_across), "a new try after the death" + forest.trace())

    def test_the_other_magnet_rule_leaves_the_passage_alone(self):
        forest = Forest("Gate", "May")
        self.assertFalse(forest.rules.Runs(forest.leaves[0].actor))
        forest.run(1.5)
        self.assertTrue(forest.rules.Runs(forest.leaves[0].actor) and forest.rules.Runs(forest.leaves[1].actor))
        self.assertFalse(forest.rules.Runs(Named("BP_SnowGlobe_Crane_2")))
        text = source("ItoMagnetCoopCapability.as")
        for place in ("AActor InHand(", "void TickActive(", "AActor Carrying("):
            self.assertIn("ItoPassage::Runs(", body(text, place))
        live = source(TURNS)
        for kind, leaves in LEAVES.items():
            for leaf in leaves():
                self.assertIn(f'"{leaf.actor.Name.ToString()}"', live)


class IceCave(Course):
    """The frozen bowl of SnowGlobe_Mountain_PlayerAttraction_BP, the two ledges over it and the island between them, with the original double launch."""

    MODULE, OWN, LOOP = MEET, "ItoIceMeet", LAUNCH
    LIVE = ("IsEngaged", "CarriesRider", "SideName", "Takes", "Describe")
    IDLE, CHARGE, LAUNCHING, PERCH, LEAVE, STUN = range(6)
    # (low corner, high corner, floor) of the measured ground; the ramp and the bowl are the functions below.
    GROUND = (((-26800, -108200), (-24000, -105800), 12230), ((-25600, -109900), (-24350, -108450), 12350), ((-25000, -111250), (-22500, -110350), 12480),
              ((-25600, -113500), (-20500, -111250), 12420), ((-21500, -111600), (-20250, -110700), None), ((-19650, -112100), (-16300, -108200), 12240),
              ((-21950, -108450), (-19750, -106050), 12250), ((-21200, -127400), (-14800, -122700), 10600), ((-15850, -119250), (-12300, -115600), 9750))

    def build(self):
        self.state.Goal, self.shut, self.asks, self.single = Named("PlayerTrigger_ReachedSync"), False, False, 0
        self.want_side, self.blocked = "Left", False
        for player in self.players.values():
            player.pull = NS(AttractionState=self.IDLE, GetDistance=lambda _: 7000.0, WorldLocation=V())
            player.since, player.charged, player.down, player.waits = 0.0, False, False, False
        for player, x in ((self.human, -23000), (self.companion, -22600)):
            player.ActorLocation = W(x, -112700, 12420)
            player.ActorCenterLocation = player.ActorLocation

    def stubs(self):
        return {"Resolve": lambda state, _: not self.shut}

    def more(self):
        return {"UMagneticPlayerAttractionComponent": NS(Get=lambda p: p.pull),
                "EMagneticPlayerAttractionState": NS(Inactive=self.IDLE, Charging=self.CHARGE, Launching=self.LAUNCHING, Perching=self.PERCH, LeavingPerch=self.LEAVE, DoubleLaunchStun=self.STUN)}

    def floor(self, at, under=60.0):
        best = None
        for (x0, y0), (x1, y1), height in self.GROUND:
            if x0 <= at.X <= x1 and y0 <= at.Y <= y1:
                height = 12050 + (at.X + 21500) / 1250 * 250 if height is None else height
                height += FRAME.Z
                if height <= at.Z + under and (best is None or height > best):
                    best = height
        return best

    def trace_floor(self, top, bottom, *rest):
        if abs(top.X - bottom.X) > 1:
            return self.blocked
        height = self.floor(top, 0.0)
        if height is None or height < bottom.Z:
            return False
        rest[4].bBlockingHit, rest[4].ImpactNormal, rest[4].ImpactPoint = True, V(0, 0, 1), V(top.X, top.Y, height)
        return True

    def walls(self, at):
        return at, None

    def side(self, player):
        return self.rules.LedgeAt(player.ActorLocation)

    def on_island(self, player):
        return player.mode == "ground" and self.rules.OnIsland(player.ActorLocation)

    def both(self):
        return all(self.on_island(player) for player in self.players.values())

    def attraction(self, player):
        return player.OtherPlayer.pull.AttractionState

    def enter(self, player, state):
        player.OtherPlayer.pull.AttractionState, player.since = state, self.now
        if state in (self.IDLE, self.STUN):
            player.charged = player.waits = False

    def pulls(self, player):
        if player is self.human:
            return self.asks
        return self.hold is not None and self.now - self.hold < 0.05 and player.aim is self.human.pull

    def launch(self, player):
        other, down = player.OtherPlayer, self.pulls(player)
        state, passed, fresh = self.attraction(player), self.now - player.since, down and not player.down
        player.down = down
        if state == self.IDLE:
            if fresh and player.mode == "ground" and player.ActorLocation.Distance(other.ActorLocation) < 7000 and not other.charged:
                self.enter(player, self.CHARGE)
                player.mode, player.velocity = "launch", V()
        elif state == self.CHARGE:
            player.charged = player.charged or passed >= 0.5
            if not player.charged:
                if not down:
                    self.enter(player, self.IDLE)
                    player.mode = "air"
            elif self.attraction(other) != self.CHARGE:
                self.single += 1
                player.ActorLocation = other.ActorLocation + V(0, 0, 180)
                self.enter(player, self.PERCH)
            elif other.charged:
                middle = (player.ActorLocation + other.ActorLocation) * 0.5
                for who in (player, other):
                    way = flat(who.ActorLocation - middle).GetSafeNormal()
                    who.ActorLocation = middle + way * 80 + V(0, 0, 60)
                    who.mode = "air"
                    self.enter(who, self.STUN)
        elif state == self.PERCH and not down:
            player.mode, player.velocity = "air", V(0, 0, 700)
            self.enter(player, self.LEAVE)
        elif state in (self.STUN, self.LEAVE) and (passed > 1.1 or (passed > 0.1 and player.mode == "ground")):
            self.enter(player, self.IDLE)

    def step(self, player):
        if player.mode != "launch":
            super().step(player)

    def world(self):
        for player in self.players.values():
            player.ActorCenterLocation = player.ActorLocation + V(0, 0, 90)
            if not player.dead:
                self.launch(player)
            if player.ActorLocation.Z < FRAME.Z + (10900 if player.ActorLocation.Y > -114000 else 9000) and not player.dead:
                self.kill(player)

    def play(self):
        human = self.human
        if human.mode == "air" and human.goal is not None:
            human.goal.at, human.goal.jump = self.now, 0
            return
        human.goal = None
        if human.mode != "ground" or self.want_side is None or self.on_island(human):
            return
        side = NS(Left=1, Right=2).__dict__[self.want_side]
        assert side == ENUMS["EItoIceSide::" + self.want_side]
        stand = self.rules.LaunchSpot(side, 0)
        if flat(stand - human.ActorLocation).Size() < 60:
            return
        after = self.rules.NextStep(self.rules.AlongRoute(human.ActorLocation), side)
        goal = stand if after in (0, 11) else self.rules.Node(after)
        human.goal = NS(arrive=40.0, at=self.now, glide=False, jump=2 if self.rules.JumpsTo(after, side) else 0, wall=False, press=None, goal=goal)


class IceMeetTests(unittest.TestCase):
    """The island between the ledges needs both launches; the companion used to stand there as an anchor and never launched."""

    def ready(self, human="May", side="Left", **options):
        cave = IceCave(human, **options)
        cave.want_side = side
        self.assertTrue(cave.run(60, lambda: cave.state.bReady), f"{human} {side} {options}" + cave.trace())
        return cave

    def test_the_companion_takes_the_other_ledge_and_both_meet(self):
        for human in ("May", "Cody"):
            for side in ("Left", "Right"):
                for speed in (1.0, 3.0):
                    with self.subTest(human=human, side=side, speed=speed):
                        cave = self.ready(human, side, speed=speed)
                        self.assertEqual(cave.placed, [], "it goes there itself" + cave.trace())
                        self.assertEqual(cave.side(cave.companion), cave.rules.Opposite(cave.side(cave.human)))
                        cave.asks = True
                        self.assertTrue(cave.run(5, cave.both), cave.trace())
                        self.assertEqual(cave.single, 0)
                        cave.asks = False
                        cave.run(0.3)
                        self.assertFalse(cave.state.bEngaged)
                        self.assertIsNone(cave.station["SeparatedPuzzle"](), "Smart Follow is back")

    def test_it_starts_from_the_same_ledge_as_the_human(self):
        cave = IceCave("May")
        cave.want_side = "Right"
        for player, shift in ((cave.human, 0), (cave.companion, 250)):
            player.ActorLocation = W(-18725 + shift, -108875 - shift, 12240)
        self.assertTrue(cave.run(60, lambda: cave.state.bReady), cave.trace())
        self.assertEqual(cave.placed, [], cave.trace())

    def test_a_switch_keeps_both_ledges(self):
        cave = self.ready()
        before = {who: V(p.ActorLocation.X, p.ActorLocation.Y, p.ActorLocation.Z) for who, p in cave.players.items()}
        cave.want_side = None
        cave.switch()
        self.assertTrue(cave.run(10, lambda: cave.state.bReady), cave.trace())
        for who, at in before.items():
            self.assertLess(at.Distance(cave.players[who].ActorLocation), 1.0)
        cave.asks = True
        self.assertTrue(cave.run(5, cave.both), cave.trace())

    def test_automatic_off_answers_only_from_the_ledge_it_was_left_on(self):
        cave = IceCave("May", automatic=False)
        self.assertFalse(cave.run(20, lambda: cave.state.bEngaged), "nobody walks by itself")
        cave.companion.ActorLocation = W(-18725, -108875, 12240)
        self.assertTrue(cave.run(5, lambda: cave.state.bReady), cave.trace())
        cave.asks = True
        self.assertTrue(cave.run(5, cave.both), cave.trace())

    def test_no_launch_without_a_line_or_away_from_the_island(self):
        cave = IceCave("May")
        cave.blocked = True
        self.assertFalse(cave.run(40, lambda: cave.state.bReady))
        self.assertEqual(cave.state.Step, "Waiting for Partner", cave.trace())
        cave.blocked = False
        self.assertTrue(cave.run(10, lambda: cave.state.bReady), cave.trace())
        meets = cave.rules.MeetsOverIsland
        self.assertTrue(meets(W(-24125, -107000, 12250), W(-18725, -108875, 12275)))
        self.assertFalse(meets(W(-26500, -107000, 12250), W(-18725, -108875, 12275)))

    def test_a_fall_returns_to_the_last_place_before_the_gap(self):
        cave = IceCave("May")
        self.assertTrue(cave.run(30, lambda: cave.state.bEngaged), cave.trace())
        cave.companion.ActorLocation, cave.companion.mode, cave.companion.velocity = W(-20000, -110900, 11600), "air", V()
        cave.run(0.2)
        self.assertEqual(len(cave.placed), 1, cave.trace())
        self.assertLess(flat(cave.teleports[-1][1] - cave.rules.Node(8)).Size(), 50)
        self.assertTrue(cave.run(60, lambda: cave.state.bReady), cave.trace())
        self.assertEqual(len(cave.placed), 1)

    def test_death_unload_recall_and_coop(self):
        for change in (lambda s: setattr(s, "loading", True), lambda s: setattr(s, "shut", True), lambda s: s.kill(s.human), lambda s: s.kill(s.companion), lambda s: setattr(s, "recall", True)):
            cave = self.ready()
            change(cave)
            cave.run(0.1)
            self.assertFalse(cave.state.bEngaged)
            self.assertIsNone(cave.station["SeparatedPuzzle"]())
        cave = IceCave("May", solo=False)
        cave.run(20)
        self.assertFalse(cave.state.bEngaged)

    def over_the_first_gap(self, human="May", **options):
        cave = IceCave(human, **options)
        cave.want_side = None
        cave.human.ActorLocation, cave.companion.ActorLocation = W(-14200, -118900, 9750), W(-15600, -122900, 10600)
        cave.run(0.1)
        return cave

    def test_the_companion_launches_to_the_human_over_a_gap(self):
        for human in ("May", "Cody"):
            for speed in (1.0, 3.0):
                cave = self.over_the_first_gap(human, speed=speed)
                self.assertTrue(cave.rules.Takes(cave.companion, cave.human))
                self.assertTrue(cave.run(8, lambda: "its own launch" in cave.state.Outcome), cave.trace())
                self.assertLess(flat(cave.companion.ActorLocation - cave.human.ActorLocation).Size(), 700, cave.trace())
                self.assertEqual(cave.placed, [])
                self.assertIsNone(cave.station["SeparatedPuzzle"]())

    def test_a_gap_without_a_line_is_left_to_the_regroup(self):
        cave = self.over_the_first_gap()
        cave.blocked = True
        self.assertTrue(cave.rules.Takes(cave.companion, cave.human))
        cave.run(0.2)
        self.assertFalse(cave.state.bCrossing)
        self.assertFalse(cave.rules.Takes(cave.companion, cave.human), "Smart Follow regroups it now")
        for options in (dict(automatic=False), dict(solo=False)):
            cave = self.over_the_first_gap(**options)
            cave.rules.Takes(cave.companion, cave.human)
            cave.run(1)
            self.assertFalse(cave.state.bCrossing)
        cave = self.over_the_first_gap()
        cave.rules.Takes(cave.companion, cave.human)
        cave.run(0.4)
        self.assertTrue(cave.state.bCrossing)
        cave.switch()
        self.assertFalse(cave.state.bCrossing)
        self.assertIn("ItoPadRoute::Takes(Player, Human) || ItoIceMeet::Takes(Player, Human)", body(source("ItoCompanionCapability.as"), "void WatchProgress("))

    def test_the_anchor_rules_step_aside(self):
        capability = patched("Cake/LevelSpecific/SnowGlobe/Magnetic/PlayerAttraction/Capabilities/MagneticPlayerAttractionCapability.as")
        self.assertIn("|| ItoIceMeet::CarriesRider(PlayerOwner.OtherPlayer)", body(capability, "void ItoKeepAnchor()"))
        probe = body(source("ItoSnowGlobe.as"), "void ProbeGap(")
        self.assertLess(probe.index("if (Ledge != EItoIceSide::None"), probe.index("FindShelf("))
        self.assertLess(probe.index("Now - State.FoundSince < AnchorPatience"), probe.index("ItoCoopTask::Post("), "placing it across is the last resort")


class SharedTests(unittest.TestCase):
    def test_the_swing_jump_needs_the_rising_half_toward_the_goal(self):
        jumps, goal = JUMPS["JumpsWell"], V(2000, 0, 0)
        self.assertTrue(jumps(V(1200, 0, 600), V(0, 0, 1), goal, 0.6))
        for velocity, share in ((V(1200, 0, -600), 0.6), (V(-1200, 0, 600), 0.6), (V(300, 1200, 600), 0.6), (V(1200, 0, 600), 0.2)):
            self.assertFalse(jumps(velocity, V(0, 0, 1), goal, share))

    def test_a_companion_on_its_way_is_not_recovered(self):
        state = NS(NearestGap=-1.0, UnreachableSince=90.0)
        JUMPS["NoteApproach"](state, 3000.0)
        self.assertEqual(state.UnreachableSince, 100.0)
        state.UnreachableSince = 95.0
        JUMPS["NoteApproach"](state, 2990.0)
        self.assertEqual(state.UnreachableSince, 95.0, "standing still is no progress")
        JUMPS["NoteApproach"](state, 2500.0)
        self.assertEqual((state.NearestGap, state.UnreachableSince), (2500.0, 100.0))

    def test_registered_once_and_reported(self):
        player, report = added("Vino/Characters/PlayerCharacter.as"), source("ItoReport.as")
        for module, field in (("ItoWallClimb", "wall_climb"), ("ItoVortex", "vortex_pillars"), ("ItoRailHooks", "rail_hooks"), ("ItoCabin", "cabin"), ("ItoPassage", "forest_passages"), ("ItoIceMeet", "ice_meet"), ("ItoWindWalk", "wind_walk")):
            self.assertEqual(len(re.findall(rf'AddCapability\(n"{module}Capability"\)', player)), 1)
            self.assertIn(f'Field(Id, "{field}", {module}::Describe());', report)

    def test_solo_only_and_no_level_shortcuts(self):
        for file in (CLIMB, CROSS, RIDE, BOARD, TAKE, LAUNCH):
            text = source(file)
            self.assertIn(": UItoStageCapability", text)
            self.assertIn("ItoSolo::ShouldAdapt(", text)
            self.assertIn("ItoConfig::IsOn(ItoConfig::AutoCompanion)", text)
            for word in ("TriggerPlayersGameOver", "ProgressPoint", "KillPlayer", "OnPlayerTriggered", "StartPuzzle"):
                self.assertNotIn(word, text)
        self.assertIn("ItoSolo::IsHuman(Player)", body(source("ItoStageCapability.as"), "EHazeNetworkActivation ShouldActivate()"))


if __name__ == "__main__":
    unittest.main()
