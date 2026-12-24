"""A9D4E7: the autonomous Snow Globe co-op (log 070, ITO-LWXM9N, ITO-G2R978). The shipped crane, saw, magnet, station and companion rules
run as AngelScript (as_subset) on the placed geometry and the original jump, slide, boost and magnet constants; runtime is tested manually.
"""
import math
import re
import unittest
from types import SimpleNamespace as NS

import as_subset as subset
import test_f8c2d6 as coop
from test_c9e4b7 import Maths, Named, nothing
from test_spaced_out_sidescroller import added, body, source

V = subset.Vector
CRANE, CLIMB, SAW, SAWING = "ItoCrane.as", "ItoCraneCapability.as", "ItoSaw.as", "ItoSawCapability.as"
ENUMS = {**coop.ENUMS, **subset.enums(source(CRANE), source(SAW), "enum EDrawDebugTrace { None }", "enum ETraceTypeQuery { Visibility }")}
STAND = {name.split("::")[1]: value for name, value in ENUMS.items() if name.startswith("EItoCraneStand::")}
WALL = {name.split("::")[1]: value for name, value in ENUMS.items() if name.startswith("EItoCraneWall::")}
TURN = {name.split("::")[1]: value for name, value in ENUMS.items() if name.startswith("EItoSawTurn::")}
GRAVITY, FLOOR_JUMP, AIR_JUMP, WALL_AWAY, WALL_UP = 2940.0, 1300.0, 1620.0, 950.0, 1450.0
AIR_SPEED, AIR_LERP, RUN, BOOST = 800.0, 2500.0, 800.0, 6000.0


class Angles(Maths):
    Atan2, Cos, Sin = staticmethod(math.atan2), staticmethod(math.cos), staticmethod(math.sin)
    DegreesToRadians, RadiansToDegrees = staticmethod(math.radians), staticmethod(math.degrees)

    @staticmethod
    def FindDeltaAngleDegrees(a, b):
        return (b - a + 180.0) % 360.0 - 180.0

    @staticmethod
    def Sign(value):
        return (value > 0) - (value < 0)


def functions(text, indent):
    return re.findall(r"^\t{%d}(?:[\w<>]+) (\w+)\([^)]*\)(?: const)?$" % indent, text, re.M)


def members(text):
    """The plain members of a capability class with the values they start with."""
    found = {}
    found.update({name: subset.Text(value) for name, value in re.findall(r'^\tconst FString (\w+) = "([^"]*)";$', text, re.M)})
    for kind, name, value in re.findall(r"^\t(bool|float|int|E\w+|FString) (\w+) = ([^;]+);$", text, re.M):
        found[name] = subset.Text("") if kind == "FString" else ENUMS[value] if "::" in value else {"true": True, "false": False}.get(value, value)
        if isinstance(found[name], str) and kind in ("float", "int"):
            found[name] = float(value.rstrip("f")) if kind == "float" else int(value)
    return found


def crane_rules(scope=None, live=()):
    text = source(CRANE)
    rules = text[text.index("namespace ItoCrane\n"):text.index("live puzzle")]
    return subset.load(text, functions(rules, 1) + list(live), subset.Names("ItoCrane", ENUMS), {"FMath": Angles, "int": int, **(scope or {})})[0]


RULES = crane_rules()
DATA = subset.constants(source(CRANE))


def polar(bearing, radius, height=0.0):
    return V(math.cos(math.radians(bearing)) * radius, math.sin(math.radians(bearing)) * radius, height)


def flat(vector):
    return V(vector.X, vector.Y)


class Session:
    """Two characters, the real station, separation and let-go rules, and the companion's intents."""

    def __init__(self, human, automatic):
        self.now, self.dt, self.automatic, self.window, self.recall, self.pending = 100.0, 1 / 60, automatic, False, False, 0
        self.log, self.steps, self.teleports, self.intent, self.wanted = [], [], [], None, None
        self.assist = NS(StationOwner=2, StationAnchor=None, StationAnchorName="", StationWhy="", bStationChosen=False, StationKind="", StationShort="", StationSince=0.0,
                         StationSpot=V(), StationReach=0.0, Separated=None, SeparatedName="", SeparatedSeen=-100.0, LetGoPlayer=2, LetGoRequested=-100.0, StationReleased="")
        self.players = {who: self.character(who) for who in ("May", "Cody")}
        self.players["May"].OtherPlayer, self.players["Cody"].OtherPlayer = self.players["Cody"], self.players["May"]
        self.human = self.players[human]
        self.station, _ = subset.load(source("ItoAssist.as"), coop.STATION, subset.Names("ItoAssist", ENUMS), {**self.base(), "UItoAssistState": NS(Get=lambda: self.assist),
            "Now": lambda: self.now, "StationStep": "Step", "StationReachOf": lambda *_: 0.0, "StationAnchor": lambda: self.assist.StationAnchor, "CharacterOf": lambda p: 1 if p.cody else 0})

    def character(self, who):
        player = Named(who, who=who, cody=who == "Cody", ActorLocation=V(), velocity=V(), mode="ground", magnet=None, dead=False, bIsControlledByCutscene=False,
                       MovementWorldUp=V(0, 0, 1), goal=None, aimed=False, settings=False, stopped=0)
        player.IsMay, player.IsCody = lambda: who == "May", lambda: who == "Cody"
        player.TeleportActor = lambda spot, _: self.teleport(player, spot)
        player.CleanupCurrentMovementTrail = nothing
        player.MeshOffsetComponent = NS(ResetRotationWithTime=nothing)
        player.SetPreActivatePoint = lambda *_: setattr(player, "aimed", True)
        player.RemovePreActivatePoint = lambda *_: setattr(player, "aimed", False)
        player.ApplySettings = lambda *_: setattr(player, "settings", True)
        player.ClearSettingsByInstigator = lambda *_: setattr(player, "settings", False)
        return player

    @property
    def companion(self):
        return self.human.OtherPlayer

    def teleport(self, player, spot):
        self.teleports.append((player.who, spot))
        player.ActorLocation, player.velocity, player.mode, player.vz = V(spot.X, spot.Y, spot.Z), V(), "ground", 0.0

    def base(self):
        log = NS(Info=lambda kind, text: self.log.append(str(text)), Limited=nothing, PlayerName=lambda p: subset.Text(p.who), Describe=lambda a: a.Name.ToString(),
                 Location=lambda s: subset.Text(f"({s.X:.0f}, {s.Y:.0f}, {s.Z:.0f})"), MarkTeleport=nothing, YesNo=lambda yes: subset.Text("yes" if yes else "no"))
        return {"FMath": Angles, "System": NS(IsValid=lambda thing: thing is not None and getattr(thing, "loaded", True), LineTraceSingle=lambda *hit: self.trace_floor(*hit)), "ItoLog": log,
                "ItoSolo": NS(IsHuman=lambda p: p is self.human, IsCompanion=lambda p: p is self.companion, ShouldAdapt=lambda *_: True, IsSessionActive=lambda: True),
                "Time": NS(GetGameTimeSeconds=lambda: self.now, GetRealTimeSeconds=lambda: self.now), "int": int, "float": float, "Cast": lambda _, thing: thing, "this": "capability", "FHitResult": lambda: NS(),
                "FString": subset.Text, "Math": NS(ConstrainVectorToPlane=lambda vector, _: V(vector.X, vector.Y, 0))}

    def move_api(self):
        def fresh(owner, why, goal, *_, glide=False):
            kept = self.intent if self.intent is not None and self.intent.jump else None
            self.intent = NS(goal=goal, at=self.now, arrive=_[1] if len(_) > 1 else 80.0, glide=glide, jump=kept.jump if kept else 0, wall=False, press=None)

        def ask(**what):
            if self.intent is not None:
                self.intent.__dict__.update(what)

        return NS(MoveToward=fresh, Glide=lambda owner, why, goal: fresh(owner, why, goal, glide=True), Jump=lambda _, double, why: ask(jump=2 if double else 1),
                  WallJump=lambda *_: ask(wall=True), Press=lambda _, action, seconds: ask(press=seconds), Release=lambda *_: setattr(self, "intent", None))

    def scope(self):
        def want(player, magnet):
            self.wanted = (player, magnet, self.now)

        return {**self.base(), "ItoAssist": NS(**self.station, PendingAssist=lambda: self.pending, IsAssistWindowOpen=lambda: self.window, NoteActivity=self.steps.append),
                "ItoConfig": NS(IsOn=lambda _: self.automatic, AutoCompanion="AutoCompanion"), "ItoStation": NS(SeparatedKind="Separated"),
                "ItoRecall": NS(IsPending=lambda: self.recall, WalkableNormal=0.7), "ItoCoopTask": NS(Ready=lambda p: not p.dead),
                "ItoCompanionMove": self.move_api(), "ItoMagnetCoop": NS(Want=want), "Game": NS(IsInLoadingScreen=lambda: False),
                "ItoAuthority": NS(AllowsCompanionAt=lambda *_: True, NoteRecovery=nothing), "ActionNames": NS(PrimaryLevelAbility="magnet")}

    def is_wanted(self, player):
        return self.wanted is not None and self.wanted[0] is player and self.now - self.wanted[2] <= 0.5 and not self.station["ShouldLetGo"](player)

    def keeps_place(self, player):
        return self.station["HoldsPosition"](player) and self.station["SeparatedPuzzle"]() is not None

    def stick(self, player):
        intent = self.intent if player is self.companion else player.goal
        if intent is None or (player is self.companion and self.now - intent.at > 0.3):
            return V()
        away = flat(intent.goal - player.ActorLocation)
        if intent.glide and player.mode != "ground":
            return GLIDE(away, flat(player.velocity))
        return away.GetSafeNormal() * max(0.35, min(1.0, away.Size() / 250.0)) if away.Size() > intent.arrive else V()

    def switch(self):
        self.human = self.companion
        self.intent = None
        for player in self.players.values():
            player.goal = None
        self.instances[self.human.OtherPlayer.who]["OnDeactivated"](None)
        self.instances[self.human.who]["OnActivated"](None)

    def run(self, seconds, until=None):
        for _ in range(int(seconds / self.dt)):
            self.tick()
            if until is not None and until():
                return True
        return until is None

    def load(self, file, scope, names=None):
        text = source(file)
        start = members(text[text.index("class U"):])
        names = names or functions(text, 1)
        self.instances = {who: subset.load(text, names, subset.Names("", ENUMS), {**start, **scope, "Player": player})[0] for who, player in self.players.items()}


GLIDE = subset.load(source("ItoCompanionMove.as"), ["GlideStick"], subset.Names("ItoCompanionMove", {}), {"FMath": Angles})[0]["GlideStick"]


class Town(Session):
    """Winter Village around the crane's root: green walls 2877 uu out at 39 and -52.4 degrees, the hanging wall 2357 uu out, the arm above it, the tower's ramps."""

    FACES = {"Tower": (39.0, 2877.0, -23.0, 1195.0, 450.0), "House": (-52.4, 2877.0, -23.0, 2035.8, 500.0)}
    HANGING, RADIUS = 2357.0, 40.0

    def __init__(self, human="May", automatic=True, jumps=True):
        super().__init__(human, automatic)
        self.jumps, self.reached, self.contacts, self.wants_at, self.boosts = jumps, [], [], [], 0
        self.crane, self.pad_actor = Named("BP_SnowGlobe_Crane_2", ActorLocation=V(), IsActorBeingDestroyed=lambda: False), Named("BP_PerchAndBoostPlatform_2", Polarity=0, MagneticCompCody=NS(Polarity=1))
        self.bell = Named("TownBell_Crane", bHasChimed=False)
        self.rotation = NS(Value=0.0, Velocity=0.0, UpperBound=45.0, LowerBound=-45.0)
        self.state = NS(Crane=self.crane, Pad=self.pad_actor, Bell=self.bell, Clapper=NS(WorldLocation=V(3800, 3150, 6700)), Rotor=NS(Rotation=self.rotation), bEngaged=False,
                        bComplete=False, bDismissed=False, bAssisted=False, Reached=STAND["Ground"], Stand=0, bRiding=False, Wall=0, JumpedFrom=0, Tries=0, PullAt=-100.0,
                        PullWhy=subset.Text(""), Step=subset.Text(""), Goal=V(), LastMove="none", LastRecovery="none", Outcome="none")
        start = {"May": polar(170, 2500, -23), "Cody": polar(20, 2300, -23)}
        for who, player in self.players.items():
            player.ActorLocation, player.sliding, player.until, player.vz, player.floor, player.jumping, player.charge = start[who], None, 0.0, 0.0, "town", -1.0, None
            player.movement = NS(IsGrounded=lambda p=player: p.mode == "ground", DownHit=NS(Actor=None), StopMovement=lambda p=player: setattr(p, "stopped", p.stopped + 1),
                                 Velocity=V())
            player.slide = NS(IsSliding=lambda p=player: p.mode == "slide", ActiveWallHit=NS(Component=None))
            player.press = False
        scope = self.scope()
        live = crane_rules({**self.base(), "UItoCraneState": NS(Get=lambda: self.state), "Game": NS(GetCody=lambda: self.players["Cody"])},
                           ["IsEngaged", "IsComplete", "ActiveCrane", "CarriesClimber", "Pulls", "PullReason", "Outcome", "IsPlaced", "Heading", "HoldsOn", "Describe"])
        self.rules = NS(**{**DATA, **live, "Resolve": lambda state: getattr(self.crane, "loaded", True)})
        self.load(CLIMB, {**scope, "ItoCrane": self.rules, "UItoCraneState": NS(Get=lambda: self.state), "ItoCraneSlideSettings": "slow",
                          "ItoSnowGlobe": NS(MagnetOf=lambda p: p.magnet), "UHazeMovementComponent": NS(Get=lambda p: p.movement),
                          "UCharacterWallSlideComponent": NS(Get=lambda p: p.slide)},
                  [name for name in functions(source(CLIMB), 1) if name not in ("Setup", "ShouldActivate", "ShouldDeactivate")])

    # -- the place

    def arm(self):
        return self.rotation.Value - 8.03

    def pad(self):
        return polar(self.arm(), 1904.0, 2494.8)

    def ramp(self, at):
        """The ramp under a point: the nearest stretch of the measured way up near its height."""
        best, nearest = None, 320.0
        if not self.ramps and flat(at - RULES["TowerPoint"](0)).Size() > 200:
            return None
        for index in range(DATA["TowerPoints"] - 1):
            a, b = RULES["TowerPoint"](index), RULES["TowerPoint"](index + 1)
            way = flat(b - a)
            share = max(0.0, min(1.0, flat(at - a).DotProduct(way) / way.DotProduct(way)))
            height, aside = a.Z + (b.Z - a.Z) * share, flat(at - (a + (b - a) * share)).Size()
            if aside < nearest and abs(height - at.Z) < 250:
                best, nearest = height, aside
        return best

    def floors(self, at):
        """(height, name) of everything walkable under or over a point."""
        found = [(-23.0, "ground")]
        for name, (bearing, radius, _, top, width) in self.FACES.items():
            out = polar(bearing, 1.0)
            along, side = at.DotProduct(out), at.X * out.Y - at.Y * out.X
            if radius <= along <= 3700 and abs(side) < width:
                found.append((1179.8, "balcony") if name == "Tower" else (2035.8, "roof"))
        out = polar(self.arm(), 1.0)
        if -950 <= at.DotProduct(out) <= 2560 and abs(at.X * out.Y - at.Y * out.X) < 150:
            found.append((2494.8, "arm"))
        if flat(at - RULES["SpotOf"](STAND["Deck"], 0.0)).Size() < 1300:
            found.append((6453.8, "deck"))
        if (height := self.ramp(at)) is not None and height < 6440:
            found.append((height, "ramp"))
        return found

    def trace_floor(self, top, bottom, *rest):
        floor = rest[4]
        heights = [height for height, _ in self.floors(V(top.X, top.Y, (top.Z + bottom.Z) / 2)) if bottom.Z <= height <= top.Z]
        if not heights:
            return False
        floor.bBlockingHit, floor.ImpactNormal, floor.ImpactPoint = True, V(0, 0, 1), V(top.X, top.Y, max(heights))
        return True

    # -- one frame

    def turn_crane(self):
        may = self.players["May"]
        if self.human is may:
            holds = may.press
        else:
            holds = self.rules.Pulls()
        may.magnet = self.crane if holds and not may.dead else None
        force = 0.0
        if may.magnet is self.crane:
            bearing = self.arm() + 180.0
            pull = (may.ActorLocation + V(0, 0, 90) - polar(bearing, 704.0, 1791.0)).GetSafeNormal()
            force = 300.0 * pull.DotProduct(polar(bearing + 90.0, 1.0))
        before = self.rotation.Value
        self.rotation.Velocity = (self.rotation.Velocity + force * self.dt) * math.exp(-2.3 * self.dt)
        self.rotation.Value += self.rotation.Velocity * self.dt
        if abs(self.rotation.Value) > 45.0:
            self.rotation.Value, self.rotation.Velocity = math.copysign(45.0, self.rotation.Value), self.rotation.Velocity * -0.3
        return self.rotation.Value - before

    def walls(self):
        yield "Crane", self.arm(), self.HANGING + self.RADIUS, 300.0, 2420.0, 260.0, -1.0
        for name, (bearing, radius, low, top, width) in self.FACES.items():
            yield name, bearing, radius - self.RADIUS, low, top, width, 1.0

    def meet_walls(self, player, before, at):
        for name, bearing, face, low, top, width, side in self.walls():
            out = polar(bearing, 1.0)
            was, now = before.DotProduct(out), at.DotProduct(out)
            if not low <= at.Z < top or abs(at.X * out.Y - at.Y * out.X) > width or (was - face) * side > 1.0 or (now - face) * side < 0.0:
                continue
            at = at - out * (now - face)
            into = out * side
            speed = player.velocity.DotProduct(into)
            if speed > 0:
                player.velocity = player.velocity - into * speed
            if player.velocity.Z < 250 and self.stick(player).DotProduct(into) > 0.5:
                player.mode, player.sliding, player.velocity = "slide", (name, into), V()
                self.contacts.append((name, round(at.Z)))
        return at

    def land(self, player, before, at):
        for height, name in self.floors(at):
            if player.velocity.Z <= 0 and before.Z >= height - 12 and at.Z <= height:
                player.mode, player.velocity, player.vz = "ground", V(), 0.0
                self.stand_on(player, name)
                return V(at.X, at.Y, height)
        return at

    def stand_on(self, player, name):
        player.floor = name
        if player.cody and (not self.reached or self.reached[-1] != name):
            self.reached.append(name)

    def jump(self, player):
        intent = self.intent if player is self.companion else player.goal
        if intent is None or not intent.jump:
            return
        if player.mode == "ground":
            player.mode, player.jumping = "air", self.now if intent.jump == 2 else -1.0
            player.velocity = self.stick(player) * RUN + V(0, 0, FLOOR_JUMP)
            intent.jump = 0

    def charge(self, player):
        intent = self.intent if player is self.companion else None
        if intent is not None and intent.press and player.aimed and player.mode == "ground" and flat(player.ActorLocation - self.pad()).Size() < 150 and player.charge is None:
            player.charge = self.now + 0.35
        if player.charge is not None and self.now >= player.charge:
            player.charge, player.mode, player.velocity = None, "boost", V(0, 0, BOOST)
            self.boosts += 1

    def fly(self, player):
        before, stick = player.ActorLocation, self.stick(player)
        if player.mode == "boost":
            reach = max(0.0, 1.5 - player.velocity.Z / AIR_LERP)
            player.velocity = player.velocity + (stick.GetSafeNormal() * AIR_LERP * reach - V(0, 0, GRAVITY)) * self.dt
            if player.velocity.Z <= 0:
                player.mode = "air"
        else:
            if player.jumping > 0 and self.now - player.jumping > 0.3:
                player.velocity, player.jumping = V(player.velocity.X, player.velocity.Y, AIR_JUMP), -1.0
            if self.now >= player.until:
                change = stick * AIR_SPEED - flat(player.velocity)
                player.velocity = player.velocity + change.GetSafeNormal() * min(change.Size(), AIR_LERP * self.dt)
            player.velocity = player.velocity - V(0, 0, GRAVITY * self.dt)
        at = before + player.velocity * self.dt
        at = self.meet_walls(player, before, at)
        player.ActorLocation = self.land(player, before, at) if player.mode != "slide" else at

    def slide(self, player):
        name, into = player.sliding
        player.ActorLocation = player.ActorLocation - V(0, 0, (10.0 if player.settings else 150.0) * self.dt)
        intent = self.intent if player is self.companion else player.goal
        if name == "Crane":
            player.sliding = (name, polar(self.arm(), -1.0))
            into = player.sliding[1]
        if intent is not None and getattr(intent, "wall", False):
            intent.wall = False
            if self.jumps and self.stick(player).DotProduct(into) < 0.5:
                player.mode, player.velocity, player.until = "air", into * -WALL_AWAY + V(0, 0, WALL_UP), self.now + 0.4
        if player.mode == "slide" and player.ActorLocation.Z <= -23:
            player.mode, player.floor, player.ActorLocation = "ground", "ground", V(player.ActorLocation.X, player.ActorLocation.Y, -23)

    def walk(self, player):
        before = player.ActorLocation
        at = before + self.stick(player) * RUN * self.dt
        at = self.meet_walls(player, before, at)
        if player.mode == "slide":
            player.mode = "ground"
        near = [(height, name) for height, name in self.floors(at) if abs(height - at.Z) < 120]
        if not near:
            player.mode, player.ActorLocation = "air", at
            return
        height, name = min(near, key=lambda f: abs(f[0] - at.Z))
        self.stand_on(player, name)
        player.ActorLocation = V(at.X, at.Y, height)

    def tick(self):
        turned = self.turn_crane()
        self.pad_actor.ActorLocation = self.pad()
        for player in self.players.values():
            if (player.mode == "ground" and player.floor == "arm") or (player.mode == "slide" and player.sliding[0] == "Crane"):
                at, angle = player.ActorLocation, math.radians(turned)
                player.ActorLocation = V(at.X * math.cos(angle) - at.Y * math.sin(angle), at.X * math.sin(angle) + at.Y * math.cos(angle), at.Z)
            if player.dead:
                continue
            self.charge(player)
            self.jump(player)
            {"ground": self.walk, "slide": self.slide, "air": self.fly, "boost": self.fly}[player.mode](player)
            hit = player.movement.DownHit
            hit.Actor = (self.crane if player.floor == "arm" else Named("floor")) if player.mode == "ground" else None
            player.movement.Velocity = player.velocity
            player.slide.ActiveWallHit.Component = NS(Owner=self.crane if player.sliding[0] == "Crane" else None) if player.mode == "slide" else None
        self.ring()
        self.instances[self.human.who]["TickActive"](self.dt)
        self.now += self.dt

    def ring(self):
        """The clapper follows Cody's magnet; the bell chimes once it swings back from a real pull."""
        cody = self.players["Cody"]
        holds = cody.mode == "ground" and (self.is_wanted(cody) if cody is self.companion else cody.press)
        if holds:
            self.wants_at.append(cody.floor)
        if cody.magnet is self.bell and not holds and self.pulled > 0.5:
            self.bell.bHasChimed = True
        self.pulled = getattr(self, "pulled", 0.0) + self.dt if holds else 0.0
        cody.magnet = self.bell if holds else None

    # -- a human at the crane or on the walls

    def work(self, upper):
        """The human May walks to the side of the crane that turns the wall there and pulls until it is in place."""
        may = self.players["May"]
        may.ActorLocation = polar(258, 2700, -23) if upper else polar(116, 2400, -23)
        may.press = abs(self.rotation.Value - (45.0 if upper else -45.0)) > 0.5 or abs(self.rotation.Velocity) > 2

    def play_may(self):
        """What a player does by sight: the wall to the tower until Cody hangs on it above the balcony, to the house until he is on the arm."""
        cody = self.players["Cody"]
        up = not ("balcony" in self.reached and (cody.floor == "roof" or (cody.mode == "slide" and cody.sliding[0] != "Tower") or self.riding) and cody.floor not in ("arm", "ramp", "deck"))
        self.riding = (self.riding or (cody.mode == "slide" and cody.sliding[0] == "Crane" and "balcony" in self.reached)) and cody.floor not in ("arm", "ramp", "deck")
        self.work(up)

    riding, ramps = False, True

    def climb(self, seconds, until):
        for _ in range(int(seconds / self.dt)):
            if self.human.IsMay():
                self.play_may()
            self.tick()
            if until():
                return True
        return False

    def trace(self):
        cody = self.players["Cody"]
        return (f"\n{self.reached} {cody.mode}/{cody.floor} at {cody.ActorLocation.X:.0f}, {cody.ActorLocation.Y:.0f}, {cody.ActorLocation.Z:.0f}, crane {self.rotation.Value:.1f}, "
                f"contacts {self.contacts[-8:]}\n" + "\n".join(self.log[-14:]))

    def put(self, player, stand, z=None):
        spot = RULES["SpotOf"](STAND[stand], self.rotation.Value)
        player.ActorLocation, player.velocity, player.mode = V(spot.X, spot.Y, spot.Z if z is None else z), V(), "ground"
        player.floor = {"Ground": "ground", "Balcony": "balcony", "Roof": "roof", "Arm": "arm", "Tower": "ramp", "Deck": "deck"}[stand]

    def hang(self, player, z=1500.0):
        player.ActorLocation, player.velocity, player.mode, player.sliding = polar(self.arm(), self.HANGING + self.RADIUS, z), V(), "slide", ("Crane", polar(self.arm(), -1.0))
        player.goal = None


class ClimbTests(unittest.TestCase):
    """Cody is the companion and the human turns the crane, as in events #06281 to #06826."""

    def test_cody_climbs_from_the_ground_to_the_bell(self):
        town = Town("May")
        town.work(True)
        town.run(0.2)
        self.assertTrue(town.state.bEngaged, "turning the crane starts the climb")
        self.assertTrue(town.climb(150, lambda: town.bell.bHasChimed), town.trace())
        self.assertEqual(town.teleports, [], town.trace())
        stages = [name for name in ("balcony", "roof", "arm", "ramp", "deck") if name in town.reached]
        self.assertEqual(stages, ["balcony", "roof", "arm", "ramp", "deck"])
        self.assertEqual(sorted(stages, key=town.reached.index), stages, "in the order of the original climb")
        self.assertEqual({name for name, _ in town.contacts}, {"Tower", "Crane", "House"})
        self.assertEqual(town.boosts, 1, "one launch from the pad on the arm")
        self.assertEqual(set(town.wants_at), {"deck"}, "the clapper is pulled only from the bell deck")
        town.run(0.2)
        self.assertIsNone(town.station["SeparatedPuzzle"]())
        self.assertFalse(town.station["HoldsPosition"](town.companion), "Smart Follow resumes after the real end")
        self.assertIn("its bell chimed", town.log[-3] + town.log[-2] + town.log[-1])
        for step in ("Approaching Crane", "Waiting for Wall", "Climbing", "Riding Wall", "Magnetic Launch", "Reaching Bell"):
            self.assertIn(step, town.steps)

    def test_he_waits_at_the_foot_while_the_wall_is_away(self):
        town = Town("May")
        town.work(False)
        town.climb = None
        town.run(3)
        town.players["May"].press = False
        town.run(12)
        cody = town.players["Cody"]
        self.assertEqual((cody.mode, town.contacts, town.state.Step), ("ground", [], "Waiting for Wall"), town.trace())
        self.assertLess(flat(cody.ActorLocation - RULES["SpotOf"](STAND["Ground"], 0.0)).Size(), 120)

    def test_he_stays_on_the_moving_wall_until_it_stands_at_the_house(self):
        town = Town("May")
        cody = town.players["Cody"]
        town.put(cody, "Balcony")
        town.work(True)
        self.assertTrue(town.run(20, lambda: cody.mode == "slide"), town.trace())
        town.players["May"].press = False
        height = cody.ActorLocation.Z
        town.run(8)
        self.assertEqual((cody.mode, cody.sliding[0], town.state.Step), ("slide", "Crane", "Riding Wall"), town.trace())
        self.assertLess(height - cody.ActorLocation.Z, 120, "the slow slide keeps enough wall for the turn")
        bearing = math.degrees(math.atan2(cody.ActorLocation.Y, cody.ActorLocation.X))
        while town.rotation.Value > -20:
            town.work(False)
            town.tick()
            self.assertEqual(cody.mode, "slide", "never off a wall on its way")
        turned = bearing - math.degrees(math.atan2(cody.ActorLocation.Y, cody.ActorLocation.X))
        self.assertGreater(turned, 60, "the wall carries him along")
        self.assertEqual(town.teleports, [])

    def test_on_a_safe_stand_he_waits_for_the_crane_however_long(self):
        for stand, turned, step in (("Balcony", -45.0, "Waiting for Wall"), ("Roof", 45.0, "Waiting for Wall"), ("Arm", -45.0, "Waiting for Wall")):
            town = Town("May")
            town.rotation.Value = turned
            town.put(town.players["Cody"], stand)
            town.run(30)
            self.assertEqual(town.players["Cody"].mode, "ground", town.trace())
            self.assertEqual(town.state.Reached, STAND[stand], town.trace())
            self.assertEqual(town.state.Step, step)
            self.assertTrue(town.keeps_place(town.players["Cody"]))
            self.assertEqual((town.teleports, town.boosts), ([], 0))

    def test_the_launch_needs_the_arm_at_the_tower_and_lands_on_its_ramps(self):
        town = Town("May")
        cody = town.players["Cody"]
        town.rotation.Value = 0.0
        town.put(cody, "Arm")
        town.run(5)
        self.assertEqual(town.boosts, 0)
        self.assertTrue(town.climb(30, lambda: "ramp" in town.reached), town.trace())
        self.assertEqual((town.boosts, town.teleports), (1, []))
        self.assertFalse(cody.aimed, "the pad's aim is given back after the launch")

    def test_a_fall_returns_him_to_the_last_stand_and_never_to_may(self):
        town = Town("May")
        cody, may = town.players["Cody"], town.players["May"]
        town.rotation.Value = -45.0
        town.put(cody, "Roof")
        town.run(1)
        town.put(cody, "Ground")
        town.run(2)
        self.assertEqual([who for who, _ in town.teleports], ["Cody"], town.trace())
        self.assertLess(town.teleports[0][1].Distance(RULES["SpotOf"](STAND["Roof"], 0.0)), 5)
        self.assertGreater(town.teleports[0][1].Distance(may.ActorLocation), 2000)
        self.assertGreaterEqual(town.state.Reached, STAND["Roof"])

    def test_walls_that_never_hold_him_end_in_the_assist_once_the_crane_stands_right(self):
        town = Town("May", jumps=False)
        cody = town.players["Cody"]
        town.work(True)
        self.assertTrue(town.climb(90, lambda: town.teleports), town.trace())
        self.assertEqual(town.state.Tries, RULES_TRIES)
        self.assertLess(town.teleports[0][1].Distance(RULES["SpotOf"](STAND["Balcony"], 0.0)), 5, "one stage further, not the whole climb")
        self.assertTrue(town.rules.IsPlaced(town.state, True))
        town = Town("May", jumps=False)
        town.work(False)
        town.run(40)
        self.assertEqual(town.teleports, [], "never ahead of the human's own part")

    def test_a_stand_that_cannot_be_found_again_is_climbed_again(self):
        town = Town("May")
        cody = town.players["Cody"]
        town.rotation.Value = 45.0
        town.put(cody, "Roof")
        town.run(0.2)
        town.trace_floor = lambda *_: False
        town.put(cody, "Ground")
        town.run(6)
        self.assertLess(town.state.Reached, STAND["Roof"])
        self.assertTrue(town.run(20, lambda: "balcony" in town.reached), town.trace())

    def test_ramps_that_drop_him_end_in_the_assist_too(self):
        town = Town("May")
        cody = town.players["Cody"]
        town.rotation.Value = 45.0
        town.put(cody, "Tower")
        town.run(0.1)
        town.ramps = False
        self.assertTrue(town.run(40, lambda: cody.floor == "deck"), town.trace())
        self.assertEqual([round(spot.Z) for _, spot in town.teleports], [4117, 4117, 4117, 6454], "back on the ramps a few times first")
        self.assertFalse(town.bell.bHasChimed, "the bell is still rung by his own magnet")

    def test_a_recall_is_only_the_players_own_command(self):
        town = Town("May")
        cody, may = town.players["Cody"], town.players["May"]
        town.put(cody, "Balcony")
        town.run(1)
        may.ActorLocation = V(-9000, 3000, -23)
        town.run(15)
        self.assertTrue(town.state.bEngaged and town.keeps_place(cody), "distance never ends a climb in progress")
        self.assertEqual(town.teleports, [])
        town.recall = True
        town.run(0.1)
        self.assertFalse(town.state.bEngaged)
        self.assertIsNone(town.station["SeparatedPuzzle"]())
        town.recall = False
        town.run(5)
        self.assertFalse(town.state.bEngaged, "called off until the human uses the crane again")
        town.work(True)
        town.run(0.1)
        self.assertTrue(town.state.bEngaged)

    def test_a_death_and_a_restart(self):
        town = Town("May")
        cody = town.players["Cody"]
        town.work(True)
        self.assertTrue(town.climb(40, lambda: "balcony" in town.reached), town.trace())
        cody.dead = True
        town.run(3)
        self.assertIsNone(town.intent)
        self.assertTrue(town.keeps_place(cody))
        cody.dead = False
        town.put(cody, "Ground")
        town.run(2)
        self.assertGreaterEqual(town.state.Reached, STAND["Balcony"], "a respawn keeps the stage")
        self.assertGreater(cody.ActorLocation.Z, 1000)
        town.crane.loaded = False
        town.run(0.1)
        self.assertEqual((town.state.bEngaged, town.state.Reached, str(town.state.Outcome)), (False, STAND["Ground"], "the crane was unloaded"))
        town.crane.loaded = True
        town.put(cody, "Ground")
        town.rotation.Value = 0.0
        town.work(True)
        town.run(1)
        self.assertEqual(town.state.Reached, STAND["Ground"], "a restarted level starts the climb again")

    def test_the_report_names_where_the_climb_is(self):
        town = Town("May")
        town.put(town.players["Cody"], "Balcony")
        town.work(True)
        self.assertTrue(town.run(20, lambda: town.players["Cody"].mode == "slide"), town.trace())
        town.run(0.1)
        line = town.rules.Describe()
        for part in ("reached the tower's balcony", "wall the crane's hanging wall, next the house's wall", "uu away and", "crane at ", "needed at the house", "last move", "last recovery"):
            self.assertIn(part, line)


RULES_TRIES = DATA["TriesBeforePlacing"]


class OperatorTests(unittest.TestCase):
    """The human is Cody and May, the companion, works the crane."""

    def test_may_turns_the_crane_for_every_stage(self):
        town = Town("Cody")
        cody, may = town.players["Cody"], town.players["May"]
        town.put(cody, "Ground")
        self.assertTrue(town.run(40, lambda: town.rules.IsPlaced(town.state, True)), town.trace())
        self.assertIsNone(None if town.state.bEngaged else "not engaged")
        town.run(4)
        self.assertEqual(town.state.Step, "Waiting for Partner")
        town.put(cody, "Balcony")
        town.run(10)
        self.assertTrue(town.rules.IsPlaced(town.state, True), "the wall stays at the tower while Cody stands on the balcony")
        self.assertTrue(80 < math.degrees(math.atan2(may.ActorLocation.Y, may.ActorLocation.X)) < 130, "she already walked to her other side")
        self.assertIsNone(may.magnet)
        town.hang(cody)
        self.assertTrue(town.run(20, lambda: town.rules.IsPlaced(town.state, False)), town.trace())
        self.assertEqual(cody.mode, "slide", "turned with Cody on the wall")
        town.put(cody, "Roof")
        town.run(8)
        self.assertTrue(town.rules.IsPlaced(town.state, False))
        town.put(cody, "Arm")
        self.assertTrue(town.run(60, lambda: town.rules.IsPlaced(town.state, True)), town.trace())
        self.assertEqual(cody.floor, "arm", "the launch pad comes to the tower with him")
        town.put(cody, "Tower")
        town.run(5)
        self.assertTrue(town.state.bEngaged and town.keeps_place(may))
        town.put(cody, "Deck")
        cody.press = True
        town.run(1)
        cody.press = False
        town.run(0.2)
        self.assertTrue(town.state.bComplete)
        self.assertIsNone(town.station["SeparatedPuzzle"]())
        self.assertEqual(town.teleports, [], town.trace())
        self.assertIn("Repositioning Crane", town.steps)

    def test_she_does_not_pull_from_a_side_that_turns_it_the_wrong_way(self):
        for bearing in range(0, 360, 5):
            spot = polar(bearing, 2500, 0)
            for upper in (True, False):
                if not RULES["PullsFrom"](upper, RULES["BearingOf"](spot), 2500.0):
                    continue
                for value in range(-45, 46, 5):
                    magnet = value - 8.03 + 180.0
                    turn = (spot - polar(magnet, 704.0, 1791.0)).GetSafeNormal().DotProduct(polar(magnet + 90.0, 1.0))
                    self.assertGreater(turn if upper else -turn, 0.05, (bearing, upper, value))

    def test_she_walks_around_the_crane_and_not_through_it(self):
        here, goal = polar(258, 2716), RULES["PullSpot"](False, 0.0)
        for _ in range(60):
            step = RULES["RingWay"](here, goal)
            here = here + (step - here).GetSafeNormal() * min(200.0, (step - here).Size())
            self.assertGreater(here.Size2D(), 2200)
        self.assertLess(here.Distance(goal), 1)

    def test_off_she_only_does_what_the_human_does(self):
        town = Town("Cody", automatic=False)
        town.put(town.players["Cody"], "Balcony")
        before = town.players["May"].ActorLocation
        town.run(15)
        self.assertEqual((town.rotation.Value, town.players["May"].ActorLocation.Distance(before), town.players["May"].magnet), (0.0, 0.0, None))


class SwitchTests(unittest.TestCase):
    def test_both_characters_by_hand_through_the_ride(self):
        town = Town("May", automatic=False)
        cody, may = town.players["Cody"], town.players["May"]
        town.rotation.Value = 45.0
        town.put(cody, "Balcony")
        town.run(1)
        town.switch()
        town.hang(cody)
        town.run(0.2)
        town.switch()
        self.assertIs(town.human, may)
        while town.rotation.Value > -44.5:
            town.work(False)
            town.tick()
            self.assertEqual(cody.mode, "slide", "he stays on the wall while the human May turns it")
        may.press = False
        town.run(10)
        self.assertEqual(cody.mode, "slide", "without Automatic Companion he waits for the human, however long")
        self.assertTrue(town.keeps_place(cody))
        town.switch()
        town.run(0.5)
        self.assertEqual(cody.mode, "slide")
        self.assertTrue(town.keeps_place(may))
        self.assertEqual((town.teleports, town.boosts), ([], 0))

    def test_a_switch_in_the_middle_keeps_the_stage_and_goes_on(self):
        town = Town("May")
        cody = town.players["Cody"]
        town.work(True)
        self.assertTrue(town.climb(60, lambda: "balcony" in town.reached and cody.mode == "slide" and cody.sliding[0] == "Crane"), town.trace())
        town.players["May"].press = False
        town.switch()
        self.assertTrue(town.run(30, lambda: town.rules.IsPlaced(town.state, False)), "May goes on with the turn the human began" + town.trace())
        self.assertEqual((cody.mode, town.state.Reached), ("slide", STAND["Balcony"]))
        town.switch()
        self.assertTrue(town.climb(100, lambda: town.bell.bHasChimed), town.trace())
        self.assertEqual(town.teleports, [])

    def test_a_switch_in_the_air_keeps_the_flight(self):
        town = Town("Cody")
        cody = town.players["Cody"]
        town.rotation.Value = 45.0
        cody.ActorLocation, cody.mode, cody.velocity, cody.until = polar(38, 2600, 700), "air", polar(38, -WALL_AWAY, 400.0), town.now + 0.4
        town.state.Stand, town.state.Reached = STAND["Ground"], STAND["Ground"]
        town.players["May"].press = True
        town.tick()
        before = cody.velocity
        town.switch()
        town.tick()
        self.assertEqual((round(cody.velocity.X), round(cody.velocity.Y)), (round(before.X), round(before.Y)))
        self.assertAlmostEqual(cody.velocity.Z, before.Z - GRAVITY * town.dt)
        self.assertEqual((town.teleports, cody.stopped), ([], 0))
        self.assertTrue(town.run(2, lambda: cody.mode == "slide"), town.trace())

    def test_the_human_climbs_down_by_choice_but_a_companion_keeps_the_stage(self):
        after = RULES["ReachedAfter"]
        self.assertEqual(after(STAND["Roof"], STAND["Ground"], True, 1.0), STAND["Ground"])
        self.assertEqual(after(STAND["Roof"], STAND["Ground"], True, 0.1), STAND["Roof"])
        self.assertEqual(after(STAND["Roof"], STAND["Ground"], False, 5.0), STAND["Roof"])
        self.assertEqual(after(STAND["Balcony"], STAND["Roof"], False, 0.0), STAND["Roof"])


class CraneMagnetTests(unittest.TestCase):
    """ItoMagnetCoop holds the crane's magnet for May only while the climb asks for it, and stays open in between."""

    class World(coop.World):
        def __init__(self, human="Cody"):
            self.engaged, self.pulls, self.done = True, False, False
            super().__init__(human, class_name="BP_SnowGlobe_Crane_C")
            self.players["May"].ActorLocation = V(coop.MAY_AT)

        def crane(self):
            return NS(ActiveCrane=lambda: self.swing if self.engaged else None, IsEngaged=lambda: self.engaged, Pulls=lambda: self.pulls,
                      PullReason=lambda: subset.Text("May turns the hanging wall"), Outcome=lambda: subset.Text("its bell chimed"), IsComplete=lambda: self.done)

        def move(self, player, carried):
            pass

        def follow(self):
            pass

    def test_the_magnet_comes_and_goes_with_the_stages(self):
        world = self.World()
        world.human.press = True
        world.run(0.5)
        world.human.press = False
        may = world.players["May"]
        for pulls in (True, False, True, False):
            world.pulls = pulls
            world.run(2)
            self.assertEqual(may.magnet, pulls, world.trace())
            self.assertIsNotNone(world.state.Mechanism, "a free magnet is no finished crane")
        world.engaged, world.done = False, True
        world.run(0.5)
        self.assertIsNone(world.state.Mechanism)
        self.assertEqual(world.state.Phase, ENUMS["EItoMagnetPhase::Complete"])


class InterruptionTests(unittest.TestCase):
    """321 "nobody holds its magnet" and 82 "nobody rides it" of log 070 were pauses, not endings."""

    def lifecycle(self, world):
        return [line for line in world.log if "BP_SnowGlobe" in line or "done" in line or "recogn" in line or "complete" in line or "abandon" in line]

    def test_a_magnet_let_go_and_taken_again_is_one_puzzle(self):
        world = coop.World("Cody", automatic=False, class_name="BP_SnowGlobe_Forest_Bridge_C")
        cody = world.players["Cody"]
        for _ in range(25):
            cody.press = True
            world.run(0.3)
            self.assertIs(world.state.Mechanism, world.swing)
            cody.press = False
            world.run(0.3)
            self.assertIs(world.state.Mechanism, world.swing, "a magnet free for a moment ends nothing")
        self.assertEqual(world.state.Phase, ENUMS["EItoMagnetPhase::Interrupted"])
        self.assertLess(len(world.log), 60, "\n".join(world.log[-10:]))

    def test_a_platform_empty_for_a_while_keeps_its_passengers_and_roles(self):
        world = coop.World("Cody", automatic=False)
        cody = world.players["Cody"]
        world.board(cody)
        world.run(0.5)
        world.leave(cody, coop.NEAR_EDGE + 200)
        for _ in range(10):
            world.run(1)
            self.assertIs(world.state.Mechanism, world.swing, world.trace())
        world.board(cody)
        self.assertTrue(world.state.Cody.bRiding)
        self.assertEqual(world.teleports, [])

    def test_a_companion_left_on_the_platform_does_not_reopen_it_every_frame(self):
        world = coop.World("Cody", automatic=False)
        cody, may = world.players["Cody"], world.players["May"]
        world.board(cody)
        world.run(0.3)
        world.switch()
        may.ActorLocation = V(coop.FAR_EDGE - 9000)
        before = len(world.log)
        world.run(6)
        self.assertLess(len(world.log) - before, 8, "\n".join(world.log[before:before + 12]))

    def test_the_end_of_a_pause(self):
        end = coop.RULES["PauseEnd"]
        self.assertEqual(end(False, False, 999.0, 0.0), "", "time alone ends no puzzle")
        self.assertIn("command", end(True, False, 0.1, 0.0))
        self.assertIn("went on", end(False, True, 0.1, 0.0))
        self.assertEqual(end(False, False, 0.1, 0.15), "")
        self.assertIn("both", end(False, False, 0.2, 0.15))


class SawWorld(Session):
    """The forest saw: 9000 uu/s2 per pull, friction 12, 180 uu each way, 6000 uu of cut; the shipped return stroke of the TimberSaw patch runs on it."""

    AXIS = V(0.161, -0.987)

    def __init__(self, human="Cody", automatic=True, blocked=False):
        super().__init__(human, automatic)
        self.blocked, self.value, self.together, self.cut_time = blocked, 0.0, 0.0, None
        both = ENUMS["EHazeActivationPointActivatorType::Both"]
        magnet = lambda red, at: NS(red=red, WorldLocation=at, ForwardVector=self.AXIS, ValidationType=both, IsInfluencedBy=lambda p, red=red: p.magnet is not None and p.magnet.red == red,
                                    HasOppositePolarity=lambda mine, red=red: mine.player.cody != red, GetInfluencingPlayers=lambda out, red=red: out.extend(
                                        p for p in self.players.values() if p.magnet is not None and p.magnet.red == red))
        self.position = NS(Value=0.0, Velocity=0.0, LowerBound=-180.0, UpperBound=180.0)
        self.position.HasHitLowerBound, self.position.HasHitUpperBound = lambda: self.position.Value <= -180.0, lambda: self.position.Value >= 180.0
        self.tree = Named("BP_SnowGlobeForestSawTree_2", ActorLocation=V(), IsActorBeingDestroyed=lambda: False, RedMagnet=magnet(True, V(541, -231)), BlueMagnet=magnet(False, V(528, 113)), SawPosition=self.position,
                          bTreeIsCut=False, SawTotalDisplacement=0.0, CuttingDisplacementGoal=6000.0)
        self.state = NS(Tree=self.tree, bEngaged=False, bDismissed=False, bFallback=False, bAssisted=False, HumanStroke=0.0, Pulls=0, Step=subset.Text(""), LastMove="none", Outcome="none")
        for who, at in (("May", V(396, 657, -60)), ("Cody", V(673, -776, -28))):
            player = self.players[who]
            player.home, player.press, player.magnet = at, False, None
            player.ActorLocation = at if who == human else V(700, -500 if who == "May" else 500, -40)
        reach = lambda magnet_, p: p.ActorLocation.Distance(magnet_.WorldLocation) < 4000
        self.accepts = {"May": True, "Cody": True}
        text = source(SAW)
        names = [name for name in functions(text[text.index("namespace ItoSaw\n"):], 1) if name != "Resolve"]
        player_magnet = NS(Get=lambda p: NS(WorldLocation=p.ActorLocation + V(0, 0, 90), player=p))
        scope = self.scope()
        scope["ItoMagnetCoop"].Accepts, scope["ItoMagnetCoop"].Reaches = lambda magnet_, p: self.accepts[p.who], reach
        saw, _ = subset.load(text, names, subset.Names("ItoSaw", ENUMS), {**scope, "UItoSawState": NS(Get=lambda: self.state), "UMagneticPlayerComponent": player_magnet})
        self.rules = NS(**{**subset.constants(text), **saw, "Resolve": lambda _: getattr(self.tree, "loaded", True)})
        self.load(SAWING, {**scope, "ItoSaw": self.rules, "UItoSawState": NS(Get=lambda: self.state)},
                  [name for name in functions(source(SAWING), 1) if name not in ("Setup", "ShouldActivate", "ShouldDeactivate")])
        stroke = subset.function_text(added("Vino/LevelSpecific/Snowglobe/SnowGlobeForestSawTree.as"), "ItoAddReturnStroke").replace("float& ", "float ")
        head, tail = stroke.split("{", 1)
        self.force = NS(Value=0.0)
        self.stroke = {"ItoReturnStroke": 0.0, "bTreeIsCut": False, "RedMagnet": self.tree.RedMagnet, "BlueMagnet": self.tree.BlueMagnet, "SawPosition": self.position, "FMath": Angles,
                       "ItoCoop": NS(HumanOf=lambda *_: self.human, HumanCountsForBoth=lambda *_: True), "this": self.tree}
        _, self.patch = subset.load(head + "{" + re.sub(r"\bPositionForce\b", "PositionForce.Value", tail), ["ItoAddReturnStroke"], subset.Names("", {}), self.stroke)

    def trace_floor(self, *_):
        return False

    def tick(self):
        stops = {}
        for player in self.players.values():
            if player is self.human:
                player.magnet = self.best(player) if player.press and not self.tree.bTreeIsCut else player.magnet if player.magnet is not None and player.kept else None
                player.kept = False if player.press else getattr(player, "kept", False)
            else:
                holds = self.is_wanted(player) or (player.magnet is not None and not self.station["ShouldLetGo"](player))
                player.magnet = (player.magnet or self.wanted[1]) if holds else None
                if not self.blocked:
                    player.ActorLocation = player.ActorLocation + self.stick(player) * RUN * self.dt
                    stops[player.who] = player.ActorLocation
        self.force.Value = sum(self.rules.StrokeOf(p.magnet, p) for p in self.players.values() if p.magnet is not None)
        if all(p.magnet is not None for p in self.players.values()):
            self.together += self.dt
        self.patch["bTreeIsCut"] = self.tree.bTreeIsCut
        self.patch["ItoAddReturnStroke"](self.force)
        self.position.Velocity = (self.position.Velocity + self.force.Value * 9000.0 * self.dt) * math.exp(-12.0 * self.dt)
        before = self.position.Value
        self.position.Value = max(-180.0, min(180.0, before + self.position.Velocity * self.dt))
        if abs(self.position.Value) == 180.0:
            self.position.Velocity = 0.0
        self.tree.SawTotalDisplacement += abs(self.position.Velocity) * self.dt
        self.tree.bTreeIsCut = self.tree.bTreeIsCut or self.tree.SawTotalDisplacement > 6000.0
        self.instances[self.human.who]["TickActive"](self.dt)
        self.now += self.dt

    def best(self, player):
        """The pole that attracts the character, as a player takes it."""
        return self.tree.BlueMagnet if player.cody else self.tree.RedMagnet

    def saw(self, strokes, pull=0.7, rest=0.8, until=lambda: False):
        for _ in range(strokes):
            self.human.press = True
            self.run(pull)
            self.human.press = False
            if self.run(rest, until) and until():
                return


class SawTests(unittest.TestCase):
    def test_the_companion_takes_the_other_side_and_answers_every_stroke(self):
        for human in ("Cody", "May"):
            world = SawWorld(human)
            world.run(5)
            other = world.companion
            self.assertLess(flat(other.ActorLocation - other.home).Size(), 230, world.log)
            self.assertEqual((world.state.Step, world.state.Pulls), ("Waiting for Partner", 0), "it waits for the human to start")
            world.saw(6)
            self.assertGreaterEqual(world.state.Pulls, 5, world.log)
            self.assertIn("Sawing", world.steps)
            self.assertLess(world.together, 0.2, "two pulls at once cancel out")
            self.assertTrue(world.keeps_place(other))

    def test_its_pull_stops_at_the_end_of_the_saw(self):
        world = SawWorld("Cody")
        world.run(5)
        world.saw(1, rest=0.2)
        self.assertIsNotNone(world.companion.magnet)
        self.assertTrue(world.run(3, lambda: world.companion.magnet is None), world.log)
        self.assertLess(abs(abs(world.position.Value) - 180), 10)
        world.run(5)
        self.assertIsNone(world.companion.magnet, "no second stroke before the human's next one")

    def test_the_tree_falls_by_turns_and_the_companion_follows_again(self):
        world = SawWorld("Cody")
        world.run(4)
        world.saw(40, until=lambda: world.tree.bTreeIsCut)
        self.assertTrue(world.tree.bTreeIsCut)
        world.run(1.5)
        self.assertIsNone(world.companion.magnet)
        self.assertFalse(world.station["HoldsPosition"](world.companion))
        self.assertIsNone(world.station["SeparatedPuzzle"]())
        self.assertEqual(str(world.state.Outcome), "the tree is cut")

    def test_a_companion_that_cannot_reach_its_side_leaves_the_solo_return_stroke(self):
        world = SawWorld("Cody", blocked=True)
        world.companion.ActorLocation = V(-600, -900)
        world.run(12)
        self.assertTrue(world.state.bFallback)
        self.assertIsNone(world.station["SeparatedPuzzle"]())
        world.saw(40, until=lambda: world.tree.bTreeIsCut)
        self.assertTrue(world.tree.bTreeIsCut, "one player still cuts it")
        self.assertEqual(world.state.Pulls, 0)

    def test_magnets_it_cannot_take_leave_the_solo_return_stroke_too(self):
        world = SawWorld("Cody")
        world.accepts["May"] = False
        world.run(4)
        world.saw(40, until=lambda: world.tree.bTreeIsCut)
        self.assertTrue(world.tree.bTreeIsCut)
        self.assertEqual(world.state.Pulls, 0)

    def test_off_nobody_is_driven_and_a_magnet_left_on_gives_way(self):
        world = SawWorld("Cody", automatic=False)
        cody, may = world.players["Cody"], world.players["May"]
        before = may.ActorLocation
        world.run(5)
        self.assertEqual(may.ActorLocation.Distance(before), 0.0)
        self.assertFalse(world.state.bEngaged)
        cody.press = True
        world.run(0.7)
        cody.press = False
        world.switch()
        world.run(3)
        self.assertIsNotNone(cody.magnet, "the switch keeps his magnet")
        may.ActorLocation, may.press = may.home, True
        world.run(0.6)
        self.assertIsNone(cody.magnet, "it lets go instead of cancelling the human's stroke")
        self.assertLess(world.position.Value, 0.0)

    def test_the_command_and_leaving_end_it(self):
        world = SawWorld("Cody")
        world.run(4)
        world.recall = True
        world.run(0.1)
        world.recall = False
        self.assertFalse(world.state.bEngaged)
        world.run(3)
        self.assertFalse(world.state.bEngaged, "called off while the human stays")
        world.human.ActorLocation = V(5000)
        world.run(4)
        world.human.ActorLocation = world.human.home
        world.run(2)
        self.assertTrue(world.state.bEngaged)
        world.human.ActorLocation = V(5000)
        world.run(4)
        self.assertFalse(world.state.bEngaged)

    def test_it_walks_around_the_blade(self):
        world = SawWorld("Cody")
        way, goal = world.rules.WayTo, world.rules.SideSpot(True)
        here = V(673, -776)
        for _ in range(200):
            step = flat(way(here, goal) - here)
            here = here + step.GetSafeNormal() * min(20.0, step.Size())
            self.assertFalse(abs(here.X - 535) < 200 and -260 < here.Y < 140, (here.X, here.Y))
        self.assertLess(flat(here - goal).Size(), 1)


TOWN, FOREST = "/Game/Maps/SnowGlobe/Town/SnowGlobe_Town", "/Game/Maps/SnowGlobe/Forest/SnowGlobe_Forest"
LOADED = {TOWN + tail for tail in ("_BP", "_Geo", "_Backdrop_Geo", "_Intro_Geo", "_WallSlideCranePackage_BP", "_BigWheelPackage_BP")}
LOADED |= {FOREST + tail for tail in ("_BP", "_Geo", "_TownGate_BP", "_TownGate_Geo")}


class PlaceTests(unittest.TestCase):
    """Event #06816: the crane's station ended because the human stepped onto the town's backdrop."""

    def station(self, loaded=LOADED):
        found = lambda _, path: object() if str(path).split(".")[0] in loaded and str(path).split(".")[1] == str(path).split(".")[0].rsplit("/", 1)[1] else None
        rooms = lambda floor: subset.Text(floor or "")
        calls, _ = subset.load(source("ItoStation.as"), ["IsLevelLoaded", "PlaceOf", "SamePlace", "MovedOn"], subset.Names("ItoStation", ENUMS), {"FindObject": found, "RoomOf": rooms, "ESearchDir": NS(FromEnd="ESearchDir::FromEnd"),
            "PlaceDepth": 4, "AreaReach": 1500.0, "UHazeMovementComponent": NS(Get=lambda p: NS(IsGrounded=lambda: True, DownHit=NS(Actor=p.floor)))})
        return calls

    def moved(self, anchor, floor, loaded=LOADED):
        human = NS(floor=floor, ActorLocation=V(-11018, 30344, 54681))
        return str(self.station(loaded)["MovedOn"](NS(OtherPlayer=human, ActorLocation=V(-12000, 34800, 55600)), anchor))

    def test_the_sublevels_of_the_town_are_one_place(self):
        crane = TOWN + "_WallSlideCranePackage"
        for floor in (TOWN, TOWN + "_Backdrop", TOWN + "_Intro", TOWN + "_BigWheelPackage"):
            self.assertEqual(self.moved(crane, floor), "", floor)
            self.assertEqual(self.moved(floor, crane), "", floor)

    def test_a_real_move_still_ends_the_position(self):
        self.assertIn("moved on", self.moved(FOREST, FOREST + "_TownGate"))
        self.assertIn("moved on", self.moved(FOREST, TOWN + "_Backdrop"))
        self.assertIn("moved on", self.moved(TOWN + "_WallSlideCranePackage", "/Game/Maps/SnowGlobe/Lake/SnowGlobe_Lake"))

    def test_an_unloaded_town_leaves_only_the_names(self):
        self.assertIn("moved on", self.moved(TOWN + "_WallSlideCranePackage", TOWN + "_Backdrop", loaded=set()))

    def test_other_chapters_keep_their_rooms(self):
        loaded = {"/Game/Maps/PlayRoom/SpaceStation/SpaceStation_" + room + kind for room in ("Bowl", "Laser") for kind in ("_BP", "_Geo")}
        bowl, laser = ("/Game/Maps/PlayRoom/SpaceStation/SpaceStation_" + room for room in ("Bowl", "Laser"))
        self.assertIn("moved on", self.moved(bowl, laser, loaded))


class ProtectionTests(unittest.TestCase):
    """Events #06636 to #06640 and #06822 to #06826: a companion on a wall or kept on a high stand is not lost."""

    def companion(self, sliding=False, climber=False, separated=True, at=V(-10920, 30976, 54395), landing=V(-10900, 30900, 54900), velocity=V(0, 0, -150)):
        player = NS(ActorLocation=at, MovementWorldUp=V(0, 0, 1), GetAttachParentActor=lambda: None)
        V.SizeSquared = lambda self: self.DotProduct(self)
        text = source("ItoCompanionCapability.as").replace("\r\n", "\n")
        cleared = []
        calls, scope = subset.load(text, ["RegroupHold", "KeptApart", "DepthOfFall", "OnWall", "CarriedByPuzzle", "FallingDuringTask", "FallsShort", "InvalidPhysicalState"], subset.Names("", ENUMS), {
            "Player": player, "int": int, "OwnLanding": NS(Location=landing, Floor=object()), "Above": lambda a, b: a.Z - b.Z, "LastStand": landing, "bTemporaryGround": False,
            "UHazeMovementComponent": NS(Get=lambda _: NS(IsGrounded=lambda: False, Velocity=velocity)), "UCharacterWallSlideComponent": NS(Get=lambda _: NS(IsSliding=lambda: sliding)),
            "ItoMagnetCoop": NS(KeepsOwnSide=lambda: False), "ItoSwim": NS(InWater=lambda _: False), "ItoVehicles": NS(IsSeated=lambda _: False), "ItoStation": NS(SeparatedKind="Separated"),
            "ItoCrane": NS(CarriesClimber=lambda _: climber), "ItoPerch": NS(PadOf=lambda _: None), "ItoSnowCannon": NS(CarriesClimber=lambda _: False), "ItoBigWheel": NS(CarriesRider=lambda _: False), "ItoSecondHand": NS(CarriesLauncher=lambda _: False),
            "ItoPadRoute": NS(CarriesRider=lambda _: False), "AirborneTime": 0.0, "ItoWallClimb": NS(CarriesClimber=lambda _: False),
            **{module: NS(CarriesRider=lambda _: False) for module in ("ItoVortex", "ItoRailHooks", "ItoCabin", "ItoPassage", "ItoIceMeet", "ItoWindWalk", "ItoIceRun", "ItoLeafWalk")},
            "ItoGardenPlant": NS(IsTransformed=lambda _: False), "ItoMoleChase": NS(RidesStuckMole=lambda _: False, IsRunning=lambda: False), "ItoMicrophoneChase": NS(RidesRail=lambda _: False),
            "ItoAssist": NS(HoldsPosition=lambda _: separated, StationKind=lambda: "Separated", ForceClear=lambda why, _: cleared.append(why), Describe=lambda: subset.Text("the climb"))})
        return calls, cleared

    def invalid(self, seconds=20, human=V(-11018, 30344, 54681), **state):
        calls, _ = self.companion(**state)
        found = ""
        for _ in range(int(seconds * 10)):
            found = found or str(calls["InvalidPhysicalState"](NS(ActorLocation=human), 0.1))
        return found

    def test_a_companion_on_a_wall_is_not_regrouped(self):
        calls, _ = self.companion(sliding=True)
        self.assertIn("slides on a wall", calls["RegroupHold"](True, False, 0.0, calls["OnWall"]()))
        self.assertEqual(calls["RegroupHold"](True, False, 0.0), "")
        self.assertEqual(self.invalid(sliding=True, separated=False), "")

    def test_the_climber_is_judged_by_the_climb_alone(self):
        self.assertEqual(self.invalid(climber=True), "")
        self.assertNotEqual(self.invalid(climber=False, separated=False), "", "anyone else in the air that long is")

    def test_a_kept_companion_is_measured_from_its_own_stand(self):
        human = V(-11018, 30344, 59000)
        calls, cleared = self.companion()
        self.assertFalse(calls["FallingDuringTask"](NS(ActorLocation=human)))
        calls, cleared = self.companion(separated=False)
        self.assertTrue(calls["FallingDuringTask"](NS(ActorLocation=human)))
        self.assertEqual(len(cleared), 1)
        self.assertEqual(self.invalid(seconds=0.2, human=human), "")
        self.assertIn("falling", self.invalid(seconds=0.2, human=human, separated=False))


class WiringTests(unittest.TestCase):
    def test_both_run_on_the_human_of_a_solo_session_only(self):
        player = added("Vino/Characters/PlayerCharacter.as")
        for file, name in ((CLIMB, "ItoCraneCapability"), (SAWING, "ItoSawCapability")):
            self.assertIn(f'AddCapability(n"{name}")', player)
            for human, answer in ((True, "ActivateLocal"), (False, "DontActivate")):
                calls, _ = subset.load(source(file), ["ShouldActivate"], subset.Names("", {}), {"Player": None, "ItoSolo": NS(IsHuman=lambda _, human=human: human),
                    "EHazeNetworkActivation": NS(DontActivate="DontActivate", ActivateLocal="ActivateLocal")})
                self.assertIn(answer, str(calls["ShouldActivate"]()))
        self.assertIn("IsSessionActive()", body(source("ItoSolo.as"), "bool IsHuman("))

    def test_the_report_has_the_new_fields(self):
        report = source("ItoReport.as")
        for field in ("crane", "timber_saw", "station_release", "puzzle_context"):
            self.assertIn(f'Field(Id, "{field}", ', report)


if __name__ == "__main__":
    unittest.main()
