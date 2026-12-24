"""F8C2D6: the Snow Globe solo co-op (log 069, ITO-RFMWFL). The shipped magnet co-op, magnet hold, station, recall and swim rules
run as AngelScript (as_subset) on the measured suspended platform; runtime is tested manually.
"""
import math
import re
import unittest
from types import SimpleNamespace as NS

import as_subset as subset
from test_c9e4b7 import Maths, Named, nothing
from test_spaced_out_sidescroller import added, body, source

V = subset.Vector
V.Rotation = lambda self: self
COOP, CAPABILITY = "ItoMagnetCoop.as", "ItoMagnetCoopCapability.as"
ENUMS = subset.enums(source(COOP), source("ItoAssist.as"), "enum ESnowGlobeMagnetRotatingSpringType { Constant, Gravity }",
                     "enum ESnowGlobeMagnetForceType { ThreeDimensional, TwoDimensional, OneDimensional }", "enum EHazePlayer { May, Cody, MAX }",
                     "enum ESnowGlobeForestCatapultState { Idle, Cocked, Launching }",
                     "enum EHazeActivationPointDistanceType { Visible, Targetable, Selectable }",
                     "enum EHazeActivationPointActivatorType { None, May, Cody, Both }", "enum EMagnetPolarity { Plus_Red, Minus_Blue }",
                     "enum ESwimmingState { Inactive, Swimming, Dash, Breach, BreachDive, Surface, SurfaceDive, SurfaceJump, Stream, Vortex, VortexDash }")
USE = {name.split("::")[1]: value for name, value in ENUMS.items() if name.startswith("EItoMagnetUse::")}
ROLE = {name.split("::")[1]: value for name, value in ENUMS.items() if name.startswith("EItoMagnetRole::")}
PURE = ["UseOf", "CarriesBoth", "PulleyOf", "FloorOf", "HeightOf", "Push", "NeededPush", "Useful", "Opposes", "Progress", "Arrived", "Across", "GoalIsHigh",
        "OpenSign", "InsideCore", "PastGate", "NeedsGate", "GateRole", "RoleFor", "HoldEndFor", "RoleName", "UseName", "ActivityFor", "PauseEnd", "PhaseName"]
LIVE = ["ClassNameOf", "IsOpen", "WantedMagnet", "HoldEnded", "NoteKept", "CarriesOver", "Value", "Velocity", "Rest", "EndValue", "SetBanks", "PushOf", "PushAt", "Needed",
        "InRange", "Reaches", "Accepts", "HeldBy", "MagnetFor", "Want", "Serves", "ShareTo", "ShareSpeed", "PolarityName", "OwnMagnet", "KeepsOwnSide"]
STEPS = ["OnActivated", "TickActive", "FloorUnder", "TrackBoth", "TrackSide", "Rides", "InCrate", "RememberStand", "SideFor", "Discover", "InHand", "Carrying", "Open",
         "CloseMechanism", "NewPress", "WatchCommand", "StepRide", "LeftBehind", "StaysOpen", "ReasonFor", "StepHold", "HandOver", "IsAutomatic", "SetHoldEnd",
         "SetRole", "MarkApart", "Keep", "Announce", "Operate", "StopOperating", "TakeMagnetPlace", "GoAboard", "StepOff", "StandSpot", "Approach", "RescuedOnOwnSide",
         "StepLaunch", "AfterLaunch", "GyroPuzzle", "FindCore", "InCore", "AtGate", "PastTheGate", "StepGate", "OpenedHandle", "SwimToMagnet", "StepPair",
         "Interrupt", "SetPhase", "StepClimb", "WentOn", "HoldsElsewhere"]
STATION = ["HoldPosition", "LeavePosition", "HoldsPosition", "NoteSeparation", "EndSeparation", "SeparatedPuzzle", "SeparationName", "RequestLetGo", "ShouldLetGo"]

RULES = subset.load(source(COOP), PURE, subset.Names("ItoMagnetCoop", ENUMS), {"FMath": Maths})[0]

# The suspended platform as placed in SnowGlobe_Forest_BP: blue magnet, 1640 uu arm, -45..25 degrees, force 90 against a gravity of 100.
PIVOT, ARM, LOW, HIGH, FORCE, WEIGHT, FRICTION = -19799.0, 1640.0, -45.0, 25.0, 90.0, 100.0, 0.5
NEAR_EDGE, FAR_EDGE, HALF = -19590.0, -20900.0, 190.0
MAY_AT, CODY_AT, LANDING = -18692.0, -19560.0, FAR_EDGE - 350.0
FALL, JUMP, RUN = 2940.0, 1300.0, 900.0


def side():
    return subset.Struct(bRiding=False, bAcross=False, bBoardedAcross=False, bServed=False, bGrounded=False, bHasSafe=False, Safe=V(), SafeFloor=None)


class World:
    """The gap, the platform's own physics, both magnets through the patched hold rule, and the ordinary follow when nothing keeps the companion."""

    def __init__(self, human="Cody", automatic=True, class_name="BP_SnowGlobe_Forest_LogSwing_C"):
        self.now, self.dt, self.automatic, self.window, self.recall = 100.0, 1.0 / 60.0, automatic, False, False
        self.lease, self.family = None, subset.Text("")
        self.messages, self.activities, self.teleports, self.log, self.conflict_time = [], [], [], [], 0.0
        self.rotation = NS(Value=0.0, Velocity=0.0, LowerBound=LOW, UpperBound=HIGH)
        self.ground = Named("Ground", Class="Ground")
        self.swing = Named("BP_SnowGlobe_Forest_LogSwing", Class=class_name, ActorLocation=V(PIVOT, 0, ARM), IsActorBeingDestroyed=lambda: False,
                           GetActorBounds=self.bounds)
        self.players = {who: self.character(who, x) for who, x in (("May", MAY_AT), ("Cody", CODY_AT))}
        self.players["May"].OtherPlayer, self.players["Cody"].OtherPlayer = self.players["Cody"], self.players["May"]
        self.magnet = NS(Polarity=ENUMS["EMagnetPolarity::Minus_Blue"], bIsDisabled=False, DisabledForObjects=subset.Array(),
                         ValidationType=ENUMS["EHazeActivationPointActivatorType::Both"], WorldLocation=self.spot(0.0), IsInfluencedBy=lambda p: p.magnet,
                         HasOppositePolarity=lambda mine: mine.player.IsCody(), GetDistance=lambda kind: 8000.0 if kind == 0 else 4000.0)
        self.state = NS(Mechanism=None, Platform=None, Use=0, Magnet=None, Rotor=None, Rail=None, May=side(), Cody=side(), Bank=V(), Toward=V(), Travel=0.0,
                        bFarIsHigh=True, bAsked=False, bHasLanding=False, Landing=V(), RideComponent=None, RideLocal=V(), Role=0, Reason="", WantedBy=None,
                        Wanted=None, WantedAt=-100.0, KeptBy=None, HoldEnd=subset.Text(""), HoldEndAt=-100.0, Released="", LastRecovery="none", Magnets=subset.Array(), Phase=0, PhaseWhy=subset.Text(""), PhaseAt=-100.0,
                        Gone=None, GoneAt=V(), GoneReach=0.0)
        self.assist = NS(StationOwner=2, StationAnchor=None, StationAnchorName="", StationWhy="", bStationChosen=False, StationKind="", StationShort="",
                         StationSince=0.0, StationSpot=V(), StationReach=0.0, Separated=None, SeparatedName="", SeparatedSeen=-100.0, LetGoPlayer=2, LetGoRequested=-100.0)
        self.globe, self.next_mechanism = NS(MayMagnet=None, CodyMagnet=None), None
        self.human = self.players[human]
        self.load()

    def character(self, who, x):
        player = Named(who, who=who, cody=who == "Cody", ActorLocation=V(x, 0, 0), vz=0.0, mode="ground", magnet=False, press=False, goal=None, jump=False, dead=False,
                       bIsControlledByCutscene=False, MovementWorldUp=V(0, 0, 1), ActorRotation=None)
        player.IsMay, player.IsCody = lambda: who == "May", lambda: who == "Cody"
        player.TeleportActor = lambda spot, _: self.teleport(player, spot)
        player.CleanupCurrentMovementTrail = nothing
        player.MeshOffsetComponent = NS(ResetRotationWithTime=nothing)
        player.movement = NS(IsGrounded=lambda: player.mode != "air", DownHit=NS(Actor=self.ground, Component=None), StopMovement=nothing, Velocity=V())
        return player

    @property
    def companion(self):
        return self.human.OtherPlayer

    def teleport(self, player, spot):
        self.teleports.append((player.who, spot.X))
        player.ActorLocation, player.vz, player.mode = V(spot.X, spot.Y, spot.Z), 0.0, "ground"

    def load(self):
        log = NS(Info=lambda kind, text: self.log.append(str(text)), Limited=nothing, PlayerName=lambda p: subset.Text(p.who),
                 Describe=lambda a: a.Name.ToString(), Location=lambda s: subset.Text(f"{s.X:.0f}"), MarkTeleport=nothing)
        solo = NS(IsHuman=lambda p: p is self.human, IsCompanion=lambda p: p is self.companion, IsSessionActive=lambda: True, GetCompanion=lambda: self.companion,
                  ShouldAdapt=lambda *_: True)
        base = {"FMath": Maths, "System": NS(IsValid=lambda thing: thing is not None, GetDisplayName=subset.Text), "ItoLog": log, "ItoSolo": solo,
                "Time": NS(GetGameTimeSeconds=lambda: self.now, GetRealTimeSeconds=lambda: self.now), "Cast": lambda _, thing: thing, "int": int, "float": float}
        calls, _ = subset.load(source(COOP), PURE + LIVE, subset.Names("ItoMagnetCoop", ENUMS), {**base, "Motion": lambda _: self.tangent(), "ItoAssist": NS(SeparatedPuzzle=lambda: self.station["SeparatedPuzzle"](),
                ShouldLetGo=lambda p: self.station["ShouldLetGo"](p)),
            "EndLocation": lambda _, high: self.spot(HIGH if high else LOW), "UItoMagnetCoopState": NS(Get=lambda: self.state),
            "UMagneticPlayerComponent": NS(Get=lambda p: NS(WorldLocation=p.ActorLocation + V(0, 0, 90), player=p))})
        coop = NS(**{**subset.constants(source(COOP)), **calls, "Family": subset.Text("MagnetCoop"), "Motion": lambda _: self.tangent(), "Resolve": self.resolve, "Sibling": lambda *_: None,
                     "MechanismOf": lambda floor: self.swing if floor is self.swing else None})
        self.coop = coop
        self.station, _ = subset.load(source("ItoAssist.as"), STATION, subset.Names("ItoAssist", ENUMS), {**base, "UItoAssistState": NS(Get=lambda: self.assist),
            "Now": lambda: self.now, "StationStep": "Step", "StationReachOf": lambda *_: 0.0, "StationAnchor": lambda: self.assist.StationAnchor,
            "CharacterOf": lambda p: 1 if p.cody else 0})
        assist = NS(**self.station, Owns=lambda what: self.lease is what, CurrentFamily=lambda: self.family, TakeReleaseRequest=lambda _: False, Acquire=self.acquire,
                    Release=self.release, SetPhase=nothing, AcceptAssist=nothing, ReportMechanism=nothing, PendingAssist=lambda: 0, IsAssistWindowOpen=lambda: self.window,
                    NoteActivity=lambda text: self.activities.append(str(text)))
        self.snow, _ = subset.load(source("ItoSnowGlobe.as"), ["KeepsMagnet", "MagnetOf", "WantedMagnet"], subset.Names("ItoSnowGlobe", ENUMS),
            {**base, "ItoMagnetCoop": coop, "ItoAssist": assist, "UItoSnowGlobeState": NS(Get=lambda: self.globe)})
        move = NS(MoveToward=lambda _, why, goal, sprint, arrive: setattr(self.companion, "goal", goal), Jump=lambda *_: setattr(self.companion, "jump", True),
                  Release=lambda *_: setattr(self.companion, "goal", None))
        scope = {**base, "ItoMagnetCoop": coop, "ItoAssist": assist, "ItoSnowGlobe": NS(**self.snow), "ItoCompanionMove": move, "MoveOwner": subset.Text("MagnetCoop"),
            "UItoMagnetCoopState": NS(Get=lambda: self.state), "UHazeMovementComponent": NS(Get=lambda p: p.movement), "IsPlayerDead": lambda p: p.dead,
            "ActionNames": NS(PrimaryLevelAbility="magnet", Cancel="cancel"), "Game": NS(IsInLoadingScreen=lambda: False),
            "ItoCoopTask": NS(Ready=lambda p: not p.dead, Fail=lambda text: self.messages.append(str(text))), "ItoRecall": NS(IsPending=lambda: self.recall),
            "ItoConfig": NS(IsOn=lambda _: self.automatic, AutoCompanion="AutoCompanion"), "ItoStation": NS(SeparatedKind="Separated"),
            "ItoCrane": self.crane(), "ItoPadRoute": NS(IsRunning=lambda: False), "ItoRailHooks": NS(Runs=lambda _: False), "ItoPassage": NS(Runs=lambda _: False), "LetGoAt": -100.0, "ItoSwingAssist": NS(PointOf=lambda _: None, IsSwinging=lambda _: False), "ClimbedCrane": lambda _: None, "EdgeAhead": self.edge, "SearchLanding": self.search,
            "Math": NS(ConstrainVectorToPlane=lambda vector, _: V(vector.X, vector.Y, 0)), "GroundAt": self.ground_at, "ForestLevel": "Forest", "PlacedIn": lambda level, name: self.placed(str(name)), "CoreLevel": "Core",
            "CoreGate": None, "Core": None, "CoreButton": None, "CoreResolvedAt": -100.0, "ItoSwim": NS(InWater=self.in_water, Clear=lambda *_: True), "WalkTo": lambda *_: False,
            "ItoAuthority": NS(AllowsCompanionAt=lambda *_: True, NoteRecovery=nothing), "JumpedAt": -100.0,
            "FString": subset.Text, "Into": lambda out, spot: out.__dict__.update(vars(spot))}
        # The subset hands vectors over by reference, so a whole assignment to an out parameter becomes a copy into it.
        text = re.sub(r"OutSpot = (.+);", r"Into(OutSpot, \1);", source(CAPABILITY))
        self.instances = {who: subset.load(text, STEPS, subset.Names("", ENUMS), {**scope, "Player": player,
            "IsActioning": lambda action, p=player: action == "magnet" and p is self.human and p.press})[0] for who, player in self.players.items()}
        self.instances[self.human.who]["OnActivated"](None)

    def crane(self):
        return NS(ActiveCrane=lambda: None, IsEngaged=lambda: False, Pulls=lambda: False, PullReason=lambda: subset.Text(""), Outcome=lambda: subset.Text("none"),
                  IsComplete=lambda: False)

    def resolve(self, state, _):
        state.Magnet, state.Magnets, state.Rail = self.magnet, subset.Array([self.magnet]), None
        state.Rotor = NS(Rotation=self.rotation, TargetRotation=0.0, MagnetForce=FORCE, SpringForce=WEIGHT,
                         SpringType=ENUMS["ESnowGlobeMagnetRotatingSpringType::Gravity"], ForceType=ENUMS["ESnowGlobeMagnetForceType::ThreeDimensional"])
        return True

    def acquire(self, mechanism, family, *_):
        self.lease, self.family = mechanism, family
        return True

    def release(self, *_):
        self.lease, self.family = None, subset.Text("")

    def placed(self, name):
        return self.next_mechanism if "MagnetCart" in name else None

    def in_water(self, _):
        return False

    # -- the place

    def spot(self, angle):
        return V(PIVOT + ARM * math.sin(math.radians(angle)), 0, ARM - ARM * math.cos(math.radians(angle)))

    def tangent(self):
        angle = math.radians(self.rotation.Value)
        return V(math.cos(angle), 0, math.sin(angle))

    def has_floor(self, x):
        return x >= NEAR_EDGE or x <= FAR_EDGE

    def edge(self, player, offset):
        ahead = player.ActorLocation.X + (90.0 if offset.X > 0 else -90.0)
        if player.mode == "ride":
            return abs(ahead - self.spot(self.rotation.Value).X) > HALF
        return not self.has_floor(ahead)

    def ground_at(self, player, near, out):
        spot = self.spot(self.rotation.Value)
        if abs(near.X - spot.X) > HALF:
            return None
        out.X, out.Y, out.Z = near.X, 0.0, spot.Z
        return self.swing

    def bounds(self, _, origin, extent):
        origin.X, origin.Z, extent.X = self.spot(self.rotation.Value).X, self.spot(self.rotation.Value).Z, HALF

    def search(self, state, player, across, out):
        for distance in range(150, 901, 150):
            x = player.ActorLocation.X + (distance if across else -distance)
            if self.has_floor(x):
                out.X, out.Y, out.Z = x, 0.0, 0.0
                return True
        return False

    # -- one frame

    def swing_step(self):
        force = 0.0
        for player in self.players.values():
            if player.magnet:
                push = (player.ActorLocation + V(0, 0, 90) - self.magnet.WorldLocation).GetSafeNormal().DotProduct(self.tangent())
                force += FORCE * (push if player.cody else -push)
        if all(p.magnet for p in self.players.values()):
            self.conflict_time += self.dt
        pull = WEIGHT * math.sin(math.radians(self.rotation.Value))
        self.rotation.Velocity = (self.rotation.Velocity + (force - pull) * self.dt) * math.exp(-FRICTION * self.dt)
        self.rotation.Value = max(LOW, min(HIGH, self.rotation.Value + self.rotation.Velocity * self.dt))

    def move(self, player, carried):
        was, spot = player.ActorLocation, self.spot(self.rotation.Value)
        if player.mode == "ride":
            player.ActorLocation = player.ActorLocation + carried
        if player.goal is not None:
            away = player.goal.X - player.ActorLocation.X
            player.ActorLocation = player.ActorLocation + V(max(-RUN * self.dt, min(RUN * self.dt, away)) if abs(away) > 20 else 0.0)
        if player.jump and player.mode != "air":
            player.mode, player.vz = "air", JUMP
        player.jump = False
        x = player.ActorLocation.X
        if (player.mode == "ride" and abs(x - spot.X) > HALF) or (player.mode == "ground" and not self.has_floor(x)):
            player.mode, player.vz = "air", 0.0
        if player.mode == "air":
            player.vz -= FALL * self.dt
            player.ActorLocation = player.ActorLocation + V(0, 0, player.vz * self.dt)
            z = player.ActorLocation.Z
            if player.vz < 0 and abs(x - spot.X) <= HALF and z <= spot.Z + 5 and was.Z >= spot.Z - 60:
                player.mode, player.ActorLocation = "ride", V(x, 0, spot.Z)
            elif player.vz < 0 and self.has_floor(x) and z <= 0 and was.Z >= -20:
                player.mode, player.ActorLocation = "ground", V(x, 0, 0)
        player.movement.Velocity = V(0, 0, player.vz if player.mode == "air" else 0.0)
        hit = player.movement.DownHit
        hit.Actor = {"ground": self.ground, "ride": self.swing, "air": None}[player.mode]
        hit.Component = NS(WorldTransform=NS(InverseTransformPosition=lambda p: p - self.spot(self.rotation.Value),
                                             TransformPosition=lambda p: p + self.spot(self.rotation.Value)))

    def hold_magnets(self):
        """PlayerGenericMagnetCapability with its patch: input, the wanted magnet, or the hold rule."""
        for player in self.players.values():
            reach = player.ActorLocation.Distance(self.magnet.WorldLocation) < (8000 if player.magnet else 4000)
            pressed = player is self.human and player.press
            stays = self.snow["KeepsMagnet"](player, self.swing) if player.magnet and not pressed else self.snow["WantedMagnet"](player) is not None
            player.magnet = reach and not player.dead and (pressed or stays)
            setattr(self.globe, "CodyMagnet" if player.cody else "MayMagnet", self.swing if player.magnet else None)

    def tick(self):
        before = self.spot(self.rotation.Value)
        self.swing_step()
        self.magnet.WorldLocation = self.spot(self.rotation.Value)
        for player in self.players.values():
            self.move(player, self.magnet.WorldLocation - before)
        self.hold_magnets()
        self.instances[self.human.who]["TickActive"](self.dt)
        if not self.is_kept():
            self.follow()
        self.now += self.dt

    def is_kept(self):
        return self.station["HoldsPosition"](self.companion) or self.companion.goal is not None or self.lease is not None

    def follow(self):
        """Smart Follow: straight to the human, off a platform too, as in events #00716 and #00866."""
        away = self.human.ActorLocation.X - self.companion.ActorLocation.X
        if abs(away) > 350:
            self.companion.ActorLocation = self.companion.ActorLocation + V(math.copysign(RUN * self.dt, away))

    def run(self, seconds, until=None):
        for _ in range(int(seconds / self.dt)):
            self.tick()
            if until is not None and until():
                return True
        return until is None

    def switch(self):
        self.human.press = False
        self.human = self.companion
        for player in self.players.values():
            player.goal = None
        self.instances[self.human.who]["OnActivated"](None)

    def board(self, player):
        self.run(0.2)
        self.run(30, lambda: abs(self.rotation.Value) < 4 and abs(self.rotation.Velocity) < 8)
        player.goal, player.jump = V(self.spot(self.rotation.Value).X), True
        assert self.run(3.0, lambda: player.mode == "ride"), vars(player.ActorLocation)
        player.goal = None

    def leave(self, player, x):
        player.goal, player.jump = V(x), True
        assert self.run(3.0, lambda: player.mode == "ground" and abs(player.ActorLocation.X - x) < 25), vars(player.ActorLocation)
        player.goal = None

    def across(self, who):
        return self.players[who].mode == "ground" and self.players[who].ActorLocation.X <= FAR_EDGE

    def trace(self):
        return "\n".join(self.log[-12:] + self.messages[-2:]) + "\n" + ", ".join(f"{p.who} {p.mode} {p.ActorLocation.X:.0f}/{p.ActorLocation.Z:.0f} magnet {p.magnet}"
            for p in self.players.values()) + f", platform {self.rotation.Value:.1f}"


class PlatformTests(unittest.TestCase):
    def test_automatic_the_companion_carries_the_human_and_then_crosses_itself(self):
        world = World("Cody")
        cody, may = world.players["Cody"], world.players["May"]
        world.board(cody)
        self.assertTrue(world.run(20, lambda: world.rotation.Value < -36), world.trace())
        self.assertTrue(may.magnet)
        self.assertEqual(world.state.Role, ROLE["Operator"])
        world.run(5)
        self.assertEqual(cody.mode, "ride")
        self.assertLess(world.rotation.Value, -32, "the platform stays at the far side until Cody is off")
        world.leave(cody, LANDING)
        self.assertTrue(world.run(2, lambda: not may.magnet), world.trace())
        world.run(1)
        self.assertGreater(may.ActorLocation.X, NEAR_EDGE - 1)
        self.assertTrue(world.run(25, lambda: may.mode == "ride"), world.trace())
        cody.press = True
        self.assertTrue(world.run(25, lambda: world.across("May")), world.trace())
        cody.press = False
        self.assertTrue(world.run(3, lambda: world.state.Mechanism is None), world.trace())
        world.run(2)
        self.assertFalse(world.station["HoldsPosition"](world.companion))
        self.assertIsNone(world.station["SeparatedPuzzle"]())
        self.assertFalse(may.magnet or cody.magnet)
        self.assertEqual(world.teleports, [])

    def test_manual_the_human_places_cody_and_works_both_magnets(self):
        world = World("Cody", automatic=False)
        cody, may = world.players["Cody"], world.players["May"]
        world.board(cody)
        world.run(0.5)
        world.switch()
        world.run(4)
        self.assertEqual(cody.mode, "ride", "the passenger stays on the platform, however long")
        self.assertTrue(world.station["HoldsPosition"](cody))
        may.press = True
        self.assertTrue(world.run(20, lambda: world.rotation.Value < -36), world.trace())
        world.run(3)
        self.assertEqual(cody.mode, "ride", "without Automatic Companion it steps off only when the human plays it")
        world.switch()
        world.run(3)
        self.assertTrue(may.magnet, "the switch keeps May's magnet on")
        self.assertLess(world.rotation.Value, -32)
        world.leave(cody, LANDING)
        self.assertTrue(world.run(2, lambda: not may.magnet), world.trace())
        world.run(3)
        self.assertGreater(may.ActorLocation.X, NEAR_EDGE, "May waits on her own side")
        self.assertTrue(world.station["HoldsPosition"](may))

    def test_a_switch_in_the_middle_of_the_transport_keeps_everything(self):
        world = World("Cody")
        cody, may = world.players["Cody"], world.players["May"]
        world.board(cody)
        self.assertTrue(world.run(20, lambda: world.rotation.Value < -15), world.trace())
        for _ in range(4):
            world.switch()
            world.run(0.12)
            self.assertEqual(cody.mode, "ride")
            self.assertTrue(may.magnet, world.trace())
        self.assertIs(world.human, cody)
        self.assertTrue(world.run(20, lambda: world.rotation.Value < -36), world.trace())

    def test_the_companion_steps_off_only_at_the_far_side_and_waits_there(self):
        world = World("Cody")
        cody, may = world.players["Cody"], world.players["May"]
        world.board(cody)
        world.switch()
        may.press = True
        left_at = []
        world.run(25, lambda: (cody.mode != "ride" and left_at.append(world.rotation.Value) is None) and world.across("Cody"))
        self.assertTrue(world.across("Cody"), world.trace())
        self.assertLess(left_at[0], -25)
        may.press = False
        world.run(4)
        self.assertTrue(world.across("Cody"), world.trace())
        self.assertEqual(world.state.Role, ROLE["WaitingAtDestination"])

    def test_the_two_magnets_never_fight_from_one_bank(self):
        world = World("Cody")
        cody, may = world.players["Cody"], world.players["May"]
        may.ActorLocation = V(MAY_AT + 300)
        world.run(0.1)
        world.switch()
        may.press = True
        world.run(1)
        world.switch()
        self.assertTrue(may.magnet)
        cody.press = True
        world.run(0.5)
        before = world.conflict_time
        world.run(4)
        self.assertLess(world.conflict_time - before, 0.1, world.trace())
        self.assertTrue(cody.magnet)

    def test_the_companion_command_frees_it_and_the_next_use_takes_it_back(self):
        world = World("Cody")
        cody, may = world.players["Cody"], world.players["May"]
        world.board(cody)
        self.assertTrue(world.run(20, lambda: may.magnet), world.trace())
        world.recall = True
        world.run(0.2)
        self.assertIsNone(world.lease)
        self.assertIsNone(world.station["SeparatedPuzzle"]())
        world.recall = False
        self.assertTrue(world.run(3, lambda: not may.magnet), world.trace())
        may.ActorLocation = V(MAY_AT)
        world.run(3)
        world.leave(cody, NEAR_EDGE + 200)
        world.board(cody)
        self.assertTrue(world.run(10, lambda: may.magnet), world.trace())

    def test_a_death_and_respawn_resume_the_crossing(self):
        world = World("Cody")
        cody, may = world.players["Cody"], world.players["May"]
        world.board(cody)
        self.assertTrue(world.run(20, lambda: may.magnet), world.trace())
        cody.dead = True
        world.run(2)
        self.assertIsNotNone(world.station["SeparatedPuzzle"]())
        cody.dead, cody.mode, cody.ActorLocation = False, "ground", V(CODY_AT)
        self.assertTrue(world.run(4, lambda: not may.magnet), world.trace())
        world.run(3)
        world.board(cody)
        self.assertTrue(world.run(20, lambda: world.rotation.Value < -36), world.trace())

    def test_a_companion_that_misses_the_platform_returns_to_its_own_side(self):
        world = World("Cody")
        cody, may = world.players["Cody"], world.players["May"]
        world.board(cody)
        self.assertTrue(world.run(20, lambda: world.rotation.Value < -36), world.trace())
        world.leave(cody, LANDING)
        may.mode, may.vz, may.ActorLocation = "air", -1500.0, V(PIVOT - 300, 0, -900)
        world.run(0.1)
        self.assertEqual([who for who, _ in world.teleports], ["May"])
        self.assertGreater(world.teleports[0][1], NEAR_EDGE)

    def test_the_model_drops_a_passenger_that_nobody_keeps(self):
        world = World("Cody", automatic=False)
        world.board(world.players["Cody"])
        world.is_kept = lambda: False
        world.switch()
        world.players["May"].ActorLocation = V(MAY_AT)
        self.assertTrue(world.run(3, lambda: world.players["Cody"].mode == "air"), "the report's own failure")


class Catapult(World):
    """SnowGlobeForestCatapult: 280 toward the beam, -320 while pulled, 680 more while launching; letting go while cocked launches."""

    def __init__(self, human):
        super().__init__(human, class_name="BP_SnowGlobeForestCatapult_C")
        self.swing.__dict__.update(State=0, PlayerInCrate=None, LaunchedPlayer=None, ActorLocation=V(PIVOT), CrateCollision=NS(WorldLocation=V(PIVOT)))
        self.next_mechanism = Named("BP_SnowGlobe_Forest_MagnetCart_2", Class="BP_SnowGlobe_Forest_MagnetCart_C", ActorLocation=V(PIVOT - 4000))
        self.rotation.Value, self.launches, self.pulled = -5.0, [], False

    def spot(self, angle):
        return V(PIVOT)

    def swing_step(self):
        crate, pull = self.swing, any(p.magnet for p in self.players.values())
        crate.PlayerInCrate = next((p for p in self.players.values() if p.mode == "ride"), None)
        if self.pulled and not pull and crate.State == 1:
            crate.State, crate.LaunchedPlayer = 2, crate.PlayerInCrate
            self.launches.append(crate.LaunchedPlayer and crate.LaunchedPlayer.who)
        self.pulled = pull
        force = 280 + (680 if crate.State == 2 else 0) - (320 if pull else 0)
        self.rotation.Velocity = (self.rotation.Velocity + force * self.dt) * math.exp(-1.2 * self.dt)
        self.rotation.Value += self.rotation.Velocity * self.dt
        if self.rotation.Value <= -85:
            self.rotation.Value, self.rotation.Velocity = -85.0, abs(self.rotation.Velocity) * 0.35
            crate.State = 1 if pull else crate.State
        elif self.rotation.Value >= 0:
            self.rotation.Value, self.rotation.Velocity = 0.0, 0.0
            if crate.LaunchedPlayer is not None:
                crate.LaunchedPlayer.mode, crate.LaunchedPlayer.ActorLocation = "ground", V(FAR_EDGE - 2500)
                crate.PlayerInCrate = None
            crate.State, crate.LaunchedPlayer = 0, None

    def follow(self):
        pass


class CatapultTests(unittest.TestCase):
    def check_chain(self, world, launched):
        self.assertEqual(world.launches, [launched], world.trace())
        self.assertEqual(world.state.Mechanism, world.next_mechanism, "the other character's way is the cart")
        sides = {"May": world.state.May, "Cody": world.state.Cody}
        self.assertTrue(sides.pop(launched).bAcross)
        self.assertFalse(sides.popitem()[1].bAcross)

    def test_the_companion_cocks_it_under_the_human_and_lets_go(self):
        world = Catapult("May")
        world.players["May"].ActorLocation = V(CODY_AT)
        world.board(world.players["May"])
        self.assertTrue(world.run(20, lambda: world.state.Mechanism is world.next_mechanism), world.trace())
        self.check_chain(world, "May")
        self.assertFalse(world.players["Cody"].magnet)

    def test_standing_on_the_frame_outside_the_crate_is_no_use(self):
        world = Catapult("May")
        world.players["May"].movement.DownHit.Actor = world.swing
        world.swing_step = nothing
        world.move = nothing
        world.run(0.5)
        self.assertIsNone(world.state.Mechanism)
        self.assertEqual(world.log, [])

    def test_the_human_pulls_and_the_companion_boards(self):
        world = Catapult("Cody")
        cody, may = world.players["Cody"], world.players["May"]
        cody.ActorLocation, may.ActorLocation = V(MAY_AT), V(CODY_AT)
        world.run(0.2)
        cody.press = True
        self.assertTrue(world.run(20, lambda: may.mode == "ride" and world.swing.State == 1), world.trace())
        world.run(3)
        self.assertEqual(world.launches, [], "only the human's release launches")
        cody.press = False
        self.assertTrue(world.run(10, lambda: world.state.Mechanism is world.next_mechanism), world.trace())
        self.check_chain(world, "May")


class Core(World):
    """The gyro core as placed: the gate at x 0 springs shut below its May-only red magnet, the bridge stands 6500 uu inside, water fills the rest."""

    HANDLE, SHUT, REACH = 2350.0, 700.0, 2000.0

    def __init__(self, human, automatic=True):
        self.rail = NS(Distance=NS(Value=0.0, Velocity=0.0, LowerBound=0.0, UpperBound=1227.0), SpringDistance=0.0, MagnetForce=3000.0, SpringForce=1500.0,
                       SpringType=ENUMS["ESnowGlobeMagnetRotatingSpringType::Constant"], ForceType=ENUMS["ESnowGlobeMagnetForceType::OneDimensional"])
        super().__init__(human, automatic, "BP_SnowGlobe_GyroGate_C")
        self.swing.ActorLocation = V()
        self.bridge, self.button = Named("BP_SnowGlobe_GyroBridge_2", Class="BP_SnowGlobe_GyroBridge_C", ActorLocation=V(6500)), NS(pounded=False)
        self.button.IsButtonGroundPounded = lambda: self.button.pounded
        self.magnet.HasOppositePolarity = lambda mine: mine.player.IsMay()
        self.magnet.ValidationType = ENUMS["EHazeActivationPointActivatorType::May"]
        self.magnet.GetDistance = lambda _: self.REACH
        for player in self.players.values():
            player.ActorLocation = V(-2000 if player.cody else -2300)

    def resolve(self, state, _):
        state.Magnet, state.Magnets, state.Rail, state.Rotor = self.magnet, subset.Array([self.magnet]), self.rail, None
        return True

    def placed(self, name):
        return {"BP_SnowGlobe_GyroGate_2": self.swing, "BP_SnowGlobe_GyroBridge_2": self.bridge, "GroundPoundButton_1": self.button}.get(name)

    def in_water(self, player):
        return player.ActorLocation.X < -1200 or player.ActorLocation.Z > 1000

    def spot(self, _):
        return V(0, 0, self.HANDLE + self.rail.Distance.Value)

    def tangent(self):
        return V(0, 0, 1)

    def swing_step(self):
        may = self.players["May"]
        pull = may.magnet and may.ActorLocation.Z > self.magnet.WorldLocation.Z
        self.rail.Distance.Value = max(0.0, min(1227.0, self.rail.Distance.Value + (900 if pull else -900) * self.dt))

    def hold_magnets(self):
        super().hold_magnets()
        may = self.players["May"]
        if may.ActorLocation.Distance(self.magnet.WorldLocation) > self.REACH:
            may.magnet = False

    def move(self, player, carried):
        if player.goal is not None:
            away = player.goal - player.ActorLocation
            after = player.ActorLocation + away.GetSafeNormal() * min(RUN * self.dt, away.Size())
            if player.ActorLocation.X < 0 <= after.X and after.Z < 1000 and self.rail.Distance.Value < self.SHUT:
                after = player.ActorLocation
            player.ActorLocation = after
        player.movement.DownHit.Actor = self.ground if not self.in_water(player) and player.mode != "air" else None
        player.movement.IsGrounded = lambda: player.mode != "air" and not self.in_water(player)

    def through(self, cody):
        cody.goal = V(1200)
        assert self.run(20, lambda: cody.ActorLocation.X > 1100), self.trace()
        cody.goal = None


class CoreTests(unittest.TestCase):
    def test_automatic_may_opens_the_gate_and_stays_in_the_water(self):
        world = Core("Cody")
        cody, may = world.players["Cody"], world.players["May"]
        self.assertTrue(world.run(10, lambda: may.magnet), world.trace())
        self.assertEqual(world.state.Role, ROLE["Operator"])
        self.assertTrue(world.run(5, lambda: world.rail.Distance.Value == 1227), world.trace())
        world.run(3)
        self.assertEqual(world.rail.Distance.Value, 1227, "fully open, no hunting around her height")
        world.through(cody)
        self.assertTrue(world.run(3, lambda: not may.magnet and world.rail.Distance.Value == 0), world.trace())
        world.run(8)
        self.assertTrue(world.in_water(may) and world.station["HoldsPosition"](may), "she works the core from outside, however long")
        world.button.pounded = True
        world.run(0.2)
        self.assertIsNone(world.state.Mechanism)
        self.assertFalse(world.station["HoldsPosition"](may))
        self.assertEqual(world.teleports, [])

    def test_manual_the_switch_keeps_her_magnet_until_cody_is_through_and_then_his_place(self):
        world = Core("May", automatic=False)
        cody, may = world.players["Cody"], world.players["May"]
        may.ActorLocation = V(0, 0, 4100)
        may.press = True
        self.assertTrue(world.run(5, lambda: world.rail.Distance.Value > 1200), world.trace())
        world.switch()
        world.run(4)
        self.assertTrue(may.magnet)
        world.through(cody)
        self.assertTrue(world.run(2, lambda: not may.magnet), world.trace())
        world.switch()
        world.run(8)
        self.assertGreater(cody.ActorLocation.X, 1000, "Cody stays inside while May turns the bridge")
        self.assertTrue(world.station["HoldsPosition"](cody))

    def test_without_the_automatic_companion_nobody_takes_the_magnet(self):
        world = Core("Cody", automatic=False)
        world.run(5)
        self.assertFalse(world.players["May"].magnet)

    def test_a_companion_that_falls_inside_returns_inside(self):
        world = Core("May")
        cody, may = world.players["Cody"], world.players["May"]
        cody.ActorLocation, may.ActorLocation = V(1200), V(0, 0, 4500)
        world.run(0.2)
        self.assertTrue(world.coop.KeepsOwnSide())
        cody.mode, cody.ActorLocation, cody.movement.Velocity = "air", V(3000, 0, -900), V(0, 0, -1500)
        world.run(0.05)
        self.assertEqual(world.teleports, [("Cody", 1200)])

    def test_the_command_frees_her(self):
        world = Core("Cody")
        self.assertTrue(world.run(10, lambda: world.players["May"].magnet), world.trace())
        world.recall = True
        world.run(0.2)
        self.assertIsNone(world.station["SeparatedPuzzle"]())
        self.assertIsNone(world.lease)

    def test_both_outside_is_no_puzzle(self):
        world = Core("May")
        world.run(1)
        self.assertIsNone(world.state.Mechanism)


class Lock(World):
    """The cabin lock: a blue magnet for Cody, a red one for May, broken after a second with both on."""

    def __init__(self, human, automatic=True):
        super().__init__(human, automatic, "BP_FallingMountainHouse_C")
        self.own = {who: NS(Polarity=0, bIsDisabled=False, DisabledForObjects=subset.Array(), WorldLocation=V(CODY_AT),
                            ValidationType=ENUMS["EHazeActivationPointActivatorType::" + who], GetDistance=lambda _: 3500.0,
                            IsInfluencedBy=lambda p, who=who: p.magnet and p.who == who) for who in ("May", "Cody")}
        self.swing.GetComponentsByClass = lambda out: out.extend(self.own.values())
        self.together = 0.0

    def swing_step(self):
        self.together = self.together + self.dt if all(p.magnet and p.mode == "ground" for p in self.players.values()) else 0.0
        if self.together > 1.0:
            for magnet in self.own.values():
                magnet.bIsDisabled = True

    def hold_magnets(self):
        if any(magnet.bIsDisabled for magnet in self.own.values()):
            for player in self.players.values():
                player.magnet = False
            return
        super().hold_magnets()


class LockTests(unittest.TestCase):
    def test_the_companion_takes_its_own_magnet_beside_the_human(self):
        for human in ("May", "Cody"):
            world = Lock(human)
            world.run(1)
            self.assertFalse(world.companion.magnet, "only the human starts it")
            world.human.press = True
            self.assertTrue(world.run(3, lambda: world.own["May"].bIsDisabled), world.trace())
            world.run(0.1)
            self.assertIsNone(world.state.Mechanism)
            self.assertIsNone(world.lease)

    def test_letting_go_early_frees_both(self):
        world = Lock("May")
        world.human.press = True
        world.run(0.4)
        self.assertTrue(world.companion.magnet)
        world.human.press = False
        world.run(0.3)
        self.assertFalse(world.companion.magnet)
        self.assertIsNone(world.state.Mechanism)

    def test_manual_each_character_holds_its_own_across_the_switch(self):
        world = Lock("May", automatic=False)
        world.human.press = True
        world.run(0.5)
        self.assertFalse(world.companion.magnet)
        world.switch()
        world.run(2)
        self.assertTrue(world.players["May"].magnet)
        world.human.press = True
        self.assertTrue(world.run(3, lambda: world.own["May"].bIsDisabled), world.trace())


class ProgressTests(unittest.TestCase):
    """Three level scripts save and stream the next part only once two different players have entered their trigger."""

    def enters(self, name, human=True, session=True):
        counted = subset.load(added("Peanuts/Triggers/PlayerTrigger.as").replace("private ", ""), ["ItoCountsForBoth"], subset.Names("", {}), {"Name": Named(name).Name, "this": None, "System": NS(GetPathName=lambda _: subset.Text("/Game/Maps/SnowGlobe/Town/Town_BP")),
            "ItoSolo": NS(IsHuman=lambda _: human, ShouldAdapt=lambda *_: session), "ItoLog": NS(Info=nothing, Describe=lambda _: "trigger")})[0]
        return counted["ItoCountsForBoth"](None)

    def test_the_human_counts_for_both_on_the_three_progress_points_only(self):
        for name in ("ProgressPoint_TownGate", "ProgressPoint_LevelStream_Cave", "ProgressPoint_LevelStream_Collapse"):
            self.assertTrue(self.enters(name))
            self.assertFalse(self.enters(name, human=False))
            self.assertFalse(self.enters(name, session=False))
        self.assertFalse(self.enters("ProgressPoint_IceCaveSkating"))


class PassageTests(unittest.TestCase):
    """The same world with a class that only has to be kept open."""

    def held(self):
        world = World("Cody", class_name="BP_SnowGlobe_Forest_Bridge_C")
        world.players["Cody"].press = True
        world.run(1)
        world.switch()
        return world

    def test_a_held_passage_stays_open_after_the_switch_until_the_command(self):
        world = self.held()
        cody = world.players["Cody"]
        self.assertEqual(world.state.Use, USE["Passage"])
        world.run(8)
        self.assertTrue(cody.magnet, "no time limit closes it")
        world.station["RequestLetGo"](cody)
        world.run(0.5)
        self.assertFalse(cody.magnet)
        self.assertIsNone(world.state.Mechanism)

    def test_an_opposite_push_of_the_human_releases_the_companion(self):
        world = self.held()
        world.run(1)
        world.human.press = True
        world.run(0.5)
        self.assertFalse(world.players["Cody"].magnet)
        self.assertTrue(world.players["May"].magnet)


class RuleTests(unittest.TestCase):
    def test_poles(self):
        push = RULES["Push"]
        self.assertEqual((push(True, 1.0), push(False, 1.0)), (1.0, -1.0))
        self.assertTrue(RULES["Opposes"](push(True, 0.8), push(False, 0.8)), "different poles on one bank cancel out")
        self.assertFalse(RULES["Opposes"](push(True, 0.8), push(False, -0.8)), "different poles on both banks add up")

    def test_the_spring_decides_how_much_push_a_mechanism_needs(self):
        need = RULES["NeededPush"]
        self.assertAlmostEqual(need(500.0, 400.0, True, False), 0.6)
        self.assertAlmostEqual(need(350.0, 100.0, True, False), 100 / 350)
        self.assertAlmostEqual(need(500.0, 400.0, True, True), 0.15)
        self.assertAlmostEqual(need(90.0, 100.0, False, False), 0.15)

    def test_roles_are_exclusive(self):
        role = RULES["RoleFor"]
        self.assertEqual(role(True, False, True, False, False, True, False, False, False), ROLE["Operator"])
        self.assertEqual(role(True, True, False, False, False, True, False, False, True), ROLE["Passenger"])
        self.assertEqual(role(True, True, False, True, False, True, False, False, True), ROLE["Disembarking"])
        self.assertEqual(role(False, True, False, True, False, True, False, False, True), ROLE["Passenger"])
        self.assertEqual(role(True, False, False, False, False, False, True, False, True), ROLE["Boarding"])
        self.assertEqual(role(False, False, False, False, False, False, True, False, True), ROLE["WaitingAtOrigin"])
        self.assertEqual(role(True, False, False, False, False, False, False, True, False), ROLE["WaitingAtDestination"])
        self.assertEqual(role(False, False, True, False, True, False, False, False, False), ROLE["Holding"])
        self.assertEqual(role(True, False, False, False, False, False, False, True, True), ROLE["None"])

    def test_a_hold_ends_by_its_function_only(self):
        end = RULES["HoldEndFor"]
        self.assertEqual(end(USE["Ride"], False, False, False, False, False), "")
        self.assertIn("landed", end(USE["Ride"], False, False, True, False, False))
        self.assertIn("cocked", end(USE["Launch"], True, False, True, False, False))
        self.assertIn("fight", end(USE["Passage"], False, False, False, True, False))
        self.assertIn("other side", end(USE["Passage"], False, False, False, False, True))
        self.assertEqual(end(USE["Climb"], True, False, True, False, True), "", "a crane wall is never let go by itself under the climber")

    def test_crossed_has_hysteresis(self):
        across = RULES["Across"]
        self.assertEqual([across(False, 500, 1160), across(False, 700, 1160), across(True, 400, 1160), across(True, 200, 1160)], [False, True, True, False])

    def test_arrival_needs_the_end_or_a_platform_at_rest_near_it(self):
        arrived = RULES["Arrived"]
        self.assertEqual([arrived(0.9, 0.5), arrived(0.7, 0.3), arrived(0.7, 0.01), arrived(0.3, 0.0)], [True, False, True, False])

    def test_every_mandatory_mechanism_has_its_use(self):
        expected = {"BP_SnowGlobe_Forest_LogSwing_C": "Ride", "BP_SnowGlobe_Forest_MagnetCart_C": "Ride", "BP_SnowGlobe_StatuePulley_C": "Ride",
            "BP_SnowGlobe_LiftPulley_C": "Ride", "BP_SwingPulley_C": "Ride", "BP_SnowGlobe_Forest_Door_C": "Passage", "BP_SnowGlobe_Forest_FlipPlatform_C": "Passage",
            "BP_SnowGlobe_Forest_FlipDoor_C": "Passage", "BP_SnowGlobe_Forest_Bridge_C": "Passage", "BP_SnowGlobe_Forest_MagnetFlipper_C": "Passage",
            "BP_SnowGlobe_Forest_LogRotate_C": "Passage", "BP_SnowGlobeForestCatapult_C": "Launch", "BP_SnowGlobe_Crane_C": "Climb", "BP_SnowGlobe_GyroGate_C": "Gate", "BP_FallingMountainHouse_C": "Pair", "BP_SnowGlobe_LakeLever_C": "None"}
        for name, use in expected.items():
            self.assertEqual(RULES["UseOf"](name), USE[use], name)
        self.assertEqual([name for name in expected if RULES["CarriesBoth"](name)], ["BP_SnowGlobe_Forest_LogSwing_C", "BP_SnowGlobe_Forest_MagnetCart_C"])
        for floor in ("BP_SnowGlobe_HangingStatue_2", "BP_SnowGlobe_LiftPlatform_2"):
            self.assertEqual(RULES["FloorOf"](RULES["PulleyOf"](floor)), floor)

    def test_the_side_a_passage_opens_to(self):
        sign = RULES["OpenSign"]
        self.assertEqual([sign(0, 0, 0, 70), sign(0, 0, -2, 90), sign(-40, 0, -360, 360), sign(0, 0, -360, 360)], [1.0, 1.0, -1.0, 0.0])


class RecallTests(unittest.TestCase):
    def switch_answers(self, separated, same):
        new, old, done = Named("May"), Named("Cody"), []
        calls, _ = subset.load(source("ItoRecall.as"), ["SwitchAnswers"], subset.Names("ItoRecall", {}), {"Finish": lambda _, why: done.append(str(why)),
            "ItoAssist": NS(SeparatedPuzzle=lambda: separated, SeparationName=lambda: subset.Text("transport")), "ItoLog": NS(PlayerName=lambda p: p.Name.ToString())})
        return calls["SwitchAnswers"](NS(Companion=new if same else old), new), done

    def test_a_pending_recall_never_undoes_a_crossing_after_the_switch(self):
        self.assertEqual(self.switch_answers(None, False), (False, []))
        self.assertEqual(self.switch_answers(object(), True), (False, []), "the command for the same companion still works")
        answered, done = self.switch_answers(object(), False)
        self.assertTrue(answered)
        self.assertIn("keeps its place", done[0])
        step = body(source("ItoCompanionCapability.as"), "void StepRecall(")
        self.assertLess(step.index("SwitchAnswers"), step.index("Retarget("))


class SwimTests(unittest.TestCase):
    def setUp(self):
        self.state = NS(Points=subset.Array(), Best=1e30, StuckTime=0.0, ShoreTime=0.0, LastRegroup="")
        self.wall, self.swim = (lambda a, b: False), {}
        names = ["InWater", "AtSurface", "Steers", "Dives", "SpeedFor", "ClimbsOut", "Furthest", "IsSpot", "Forget", "Record", "Target", "Restart", "IsStuck", "RegroupSpot"]
        self.calls, _ = subset.load(source("ItoSwimFollow.as"), names, subset.Names("ItoSwim", ENUMS),
            {"UItoSwimState": NS(Get=lambda: self.state), "USnowGlobeSwimmingComponent": NS(Get=lambda p: self.swim.get(p.who)), "FMath": Maths, "BIG_NUMBER": 1e30,
             "Clear": lambda _, a, b: not self.wall(a, b)})

    def swimmer(self, who, spot, state="Swimming"):
        self.swim[who] = NS(bIsInWater=True, bVortexActive=state == "Vortex", SwimmingState=ENUMS["ESwimmingState::" + state], IsSwimmingActive=lambda: True)
        return NS(who=who, ActorLocation=spot, MovementWorldUp=V(0, 0, 1))

    def test_it_takes_the_humans_way_around_a_wall_in_three_dimensions(self):
        human, companion = self.swimmer("May", V()), self.swimmer("Cody", V(-300))
        for spot in [V(0, 0, -150 * i) for i in range(10)] + [V(150 * i, 0, -1350) for i in range(1, 8)]:
            human.ActorLocation = spot
            self.calls["Record"](human)

        def through(a, b):
            """A wall at x = 100 open only below -1200."""
            if (a.X - 100) * (b.X - 100) >= 0:
                return False
            share = (100 - a.X) / (b.X - a.X)
            return a.Z + (b.Z - a.Z) * share > -1200

        self.wall = through
        for _ in range(400):
            step = self.calls["Target"](companion, human) - companion.ActorLocation
            after = companion.ActorLocation + step.GetSafeNormal() * min(22.0, step.Size())
            self.assertFalse(through(companion.ActorLocation, after))
            companion.ActorLocation = after
            if after.Distance(human.ActorLocation) < 200:
                return
        self.fail(f"never arrived: {vars(companion.ActorLocation)}")

    def test_it_regroups_only_on_the_swum_path_in_reach_of_the_human(self):
        human, companion = self.swimmer("May", V()), self.swimmer("Cody", V(-9000))
        self.assertFalse(self.calls["RegroupSpot"](companion, human, V(), ""))
        for i in range(90):
            human.ActorLocation = V(160 * i)
            self.calls["Record"](human)
        self.assertEqual(len(self.state.Points), 64)
        self.assertTrue(self.calls["RegroupSpot"](companion, human, V(), ""))
        self.wall = lambda a, b: True
        self.assertFalse(self.calls["RegroupSpot"](companion, human, V(), ""))
        self.assertEqual([self.calls["IsSpot"](d, True, True) for d in (100, 400, 1800, 2500)], [False, True, True, False])

    def test_a_vortex_is_neither_steered_nor_recorded(self):
        human = self.swimmer("May", V(), "Vortex")
        self.assertFalse(self.calls["Steers"](human))
        self.calls["Record"](human)
        self.assertEqual(self.state.Points, [])

    def test_it_matches_a_dashing_human_only_when_left_behind(self):
        speed = self.calls["SpeedFor"]
        self.assertEqual(speed(1300.0, 1800.0, 400.0, 2200.0), 1300.0)
        self.assertAlmostEqual(speed(1300.0, 1800.0, 1500.0, 2200.0), 2070.0)
        self.assertEqual(speed(1300.0, 2200.0, 1500.0, 2200.0), 2200.0)
        self.assertAlmostEqual(speed(1300.0, 1300.0, 1500.0, 2200.0), 1495.0)

    def test_surface_presses(self):
        self.assertEqual([self.calls["Dives"](*a) for a in ((True, -600.0), (True, -100.0), (False, -600.0))], [True, False, False])
        self.assertEqual([self.calls["ClimbsOut"](*a) for a in ((True, 120.0, 300.0), (False, 120.0, 300.0), (True, 120.0, 900.0))], [True, False, False])

    def test_no_progress_is_stuck_and_a_farther_goal_is_not(self):
        self.assertFalse(any(self.calls["IsStuck"](1000.0 - 20 * i, 0.1) for i in range(45)))
        self.assertTrue(any(self.calls["IsStuck"](100.0, 0.1) for _ in range(60)))
        self.assertFalse(self.calls["IsStuck"](900.0, 0.1))

    def test_swimming_is_no_fall(self):
        text = source("ItoCompanionCapability.as")
        for function in ("FString InvalidPhysicalState(", "bool FallingDuringTask(", "void RecoverInsideClaim("):
            self.assertIn("ItoSwim::InWater(Player)", body(text, function))


class WiringTests(unittest.TestCase):
    def test_the_station_keeps_a_magnet_holder_and_a_rider_before_the_roles_change(self):
        step = body(source("ItoStation.as"), "FString PuzzleStep(")
        self.assertLess(step.index("ItoAssist::SeparatedPuzzle()"), step.index("ItoSnowGlobe::MagnetOf(Left)"))
        self.assertIn("ItoMagnetCoop::CarrierOf(Floor)", step)

    def test_original_multiplayer_is_untouched(self):
        self.assertIn("ItoSolo::IsSessionActive() && ItoSnowGlobe::KeepsMagnet(", added("Cake/LevelSpecific/SnowGlobe/Magnetic/PlayerGenericMagnetCapability.as"))
        self.assertIn("!ItoSolo::IsCompanion(Player)", body(source(COOP), "UMagnetGenericComponent WantedMagnet("))
        self.assertIn('AddCapability(n"ItoMagnetCoopCapability")', added("Vino/Characters/PlayerCharacter.as"))
        self.assertIn("ItoSolo::IsHuman(Player)", body(source(CAPABILITY), "EHazeNetworkActivation ShouldActivate("))

    def test_the_report_names_the_puzzle_state(self):
        report = source("ItoReport.as")
        self.assertIn('Field(Id, "magnet_coop", ItoMagnetCoop::Describe());', report)
        self.assertIn('Field(Id, "swimming", ItoSwim::Describe());', report)


if __name__ == "__main__":
    unittest.main()
