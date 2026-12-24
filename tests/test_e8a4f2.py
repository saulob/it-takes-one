"""E8A4F2: the Winter Village ice wall and big wheel and the magnet pads (logs 069 to 071). The shipped cannon, wheel, pad, perch, station and
companion rules run as AngelScript (as_subset) against the original aim, perch, rotation and launch constants; runtime is tested manually.
"""
import math
import re
import unittest
from types import SimpleNamespace as NS

import as_subset as subset
import test_a9d4e7 as town
from test_c9e4b7 import Named, nothing
from test_spaced_out_sidescroller import added, body, original, source

V = subset.Vector
STAGE, CANNON, CLIMB = "ItoStageCapability.as", "ItoSnowCannon.as", "ItoSnowCannonCapability.as"
WHEEL, RIDE, PERCH, ROUTE, CROSS = "ItoBigWheel.as", "ItoBigWheelCapability.as", "ItoPerch.as", "ItoPadRoute.as", "ItoPadRouteCapability.as"
ENUMS = {**town.ENUMS, **subset.enums(source(WHEEL), "enum EMagnetPolarity { Plus_Red, Minus_Blue }", "enum EHazeActivationPointDistanceType { Visible, Targetable, Selectable }")}
PLACE = {name.split("::")[1]: value for name, value in ENUMS.items() if name.startswith("EItoWheelPlace::")}
SKIPPED = ("Setup", "ShouldActivate", "ShouldDeactivate")
GRAVITY = 2940.0
polar, flat = town.polar, town.flat


class Angles(town.Angles):
    Sqrt = staticmethod(math.sqrt)


def rules(file, own, names=None, scope=None):
    text = source(file)
    text = text[text.index(f"namespace {own}\n"):]
    if names is None:
        names = town.functions(text[:text.index("// ------------------------------------------------------------------ live")], 1)
    return subset.load(text, names, subset.Names(own, ENUMS), {"FMath": Angles, "int": int, **(scope or {})})[0]


def crane_scope():
    return {"ItoCrane": NS(BearingOf=town.RULES["BearingOf"], Polar=town.RULES["Polar"], Town="Town")}


SHOT = rules(CANNON, "ItoSnowCannon", scope={**crane_scope(), "FItoPadChain": lambda: subset.Struct(End=V(), Goal=1, Links=0)})
TURN = rules(WHEEL, "ItoBigWheel")
PADS = rules(ROUTE, "ItoPadRoute")
SHOT_DATA, TURN_DATA, PAD_DATA = (subset.constants(source(name)) for name in (CANNON, WHEEL, ROUTE))


def offsets(pads):
    return subset.Array(pad.ActorLocation for pad in pads)


class Stage(town.Session):
    """The session of A9D4E7 with perches: a pad holds a character while the shipped perch rules keep it there."""

    def __init__(self, human, automatic):
        super().__init__(human, automatic)
        self.hold, self.perches = None, NS(May=self.perch(), Cody=self.perch())
        text = source(PERCH)
        self.perch_rules = rules(PERCH, "ItoPerch", [name for name in town.functions(text[text.index("namespace ItoPerch\n"):], 1) if name != "Describe"],
                                 {**self.base(), "UItoPerchState": NS(Get=lambda: self.perches), "ItoAssist": NS(HoldsPosition=self.station["HoldsPosition"]),
                                  "FItoPerch": self.perch, "Game": self.game()})
        for player in self.players.values():
            player.press, player.pad, player.aim = False, None, None
            player.movement = NS(IsGrounded=lambda p=player: p.mode == "ground", DownHit=NS(Actor=None), StopMovement=nothing, Velocity=V())
            player.SetPreActivatePoint = lambda point, _, p=player: setattr(p, "aim", point)
            player.RemovePreActivatePoint = lambda *_, p=player: setattr(p, "aim", None)

    @staticmethod
    def perch():
        return subset.Struct(Pad=None, HeldAt=-100.0, ReleasedAt=-100.0, bKept=False)

    def game(self):
        return NS(GetMay=lambda: self.players["May"], GetCody=lambda: self.players["Cody"], IsInLoadingScreen=lambda: False)

    def stage_scope(self):
        scope = self.scope()
        scope["ItoCompanionMove"].Hold = lambda _, action: setattr(self, "hold", self.now)
        scope["FMath"], scope["Game"], scope["ItoPerch"] = Angles, self.game(), NS(Describe=nothing, **self.perch_rules)
        scope["ItoSnowGlobe"] = NS(MagnetOf=lambda p: p.magnet)
        scope["UHazeMovementComponent"] = NS(Get=lambda p: p.movement)
        scope["UMagneticPlayerComponent"] = NS(Get=lambda p: p)
        scope.update(crane_scope())
        around, _ = subset.load(source(STAGE), ["Around", "AroundLeft"], subset.Names("ItoStage", ENUMS), scope)
        scope["ItoStage"] = NS(**around)
        return scope

    def load_stage(self, file, scope):
        stage, text = (re.sub(r'\bn"', '"', source(name)) for name in (STAGE, file))
        stage, text = stage[stage.index("class UItoStageCapability"):], text[text.index("class UIto"):]
        start = {**town.members(stage), **town.members(text), "MoveOwner": subset.Text("Stage"), "Aimed": None, "AimedBy": None, "NextPad": None, "SteadySpot": V(), "OperatorSpot": V(),
                 **subset.constants(stage), **subset.constants(text), **scope}
        names = [name for name in town.functions(stage, 1) + town.functions(text, 1) if name not in SKIPPED]
        self.instances = {who: subset.load(stage + "\n" + text, list(dict.fromkeys(names)), subset.Names("", ENUMS), {**start, "Player": player})[0] for who, player in self.players.items()}

    def make_pad(self, name, red, at, out):
        pad = Named(name, Polarity=ENUMS["EMagnetPolarity::Plus_Red"] if red else ENUMS["EMagnetPolarity::Minus_Blue"], ActorLocation=at, ActorForwardVector=out, loaded=True, bHidden=False)
        pad.MagneticCompMay, pad.MagneticCompCody = NS(pad=pad, bPadIsActive=True, boost=False), NS(pad=pad, bPadIsActive=True, boost=False)
        pad.ItoServe = lambda player, boost: setattr(pad.MagneticCompCody if player.cody else pad.MagneticCompMay, "boost", boost)
        return pad

    def take(self, player, pad):
        player.pad, player.mode, player.velocity = pad, "perch", V()
        self.perch_rules["NoteOn"](player, pad)

    def leave(self, player):
        pad, player.pad, player.mode = player.pad, None, "air"
        self.perch_rules["NoteOff"](player)
        return pad

    def keep_perches(self):
        """The patched original: the character's own button, the kept perch, or the original release."""
        for player in self.players.values():
            if player.pad is None:
                continue
            let_go = player is self.companion and self.perch_rules["IsLetGo"](player)
            if not let_go and (self.perch_rules["Keeps"](player, player.press) or player.press):
                player.ActorLocation = player.pad.ActorLocation + player.pad.ActorForwardVector * 60.0
                continue
            self.released(player, self.leave(player))

    def pressing(self, player):
        """A fresh companion press of the pad button on what it aims at."""
        if self.intent is None or player is not self.companion or not self.intent.press or player.aim is None:
            return None
        self.intent.press = None
        return player.aim


class IceWall(Stage):
    """The cannon at the origin with its original aim, a wall of ice along the ledges, and pads that stick where a shot strikes."""

    LAND = 900.0

    def __init__(self, human="May", automatic=True, misses=0):
        super().__init__(human, automatic)
        self.misses, self.shots, self.fired_at, self.cocked_at, self.next, self.got = misses, [], -10.0, None, 0, 0
        self.bell = Named("TownBell_IceWall", bHasChimed=False)
        self.pads = subset.Array(self.make_pad(f"Pad{i}", True, V(), V(1, 0, 0)) for i in range(20))
        for pad in self.pads:
            pad.MagneticCompMay.bPadIsActive = False
        self.cannon = Named("BP_SnowCannon9", loaded=True, IsActorBeingDestroyed=lambda: False, ActorLocation=V(), ProjectileSpeed=12500.0, ProjectileGravity=4000.0, ContainedBasePads=self.pads, bActivated=False,
                            ControllingPlayer=None, bThumperCocked=False, bInCooldown=False, bValidAimTarget=False, Crosshair=NS(WorldLocation=V()), ActorRotation=NS(Yaw=280.0),
                            YawConstraints=NS(Min=-112.0, Max=82.0), MagneticComponent=NS(GetDistance=lambda _: 1666.67))
        self.state = NS(Cannon=self.cannon, StartPad=None, Bell=self.bell, Clapper=NS(WorldLocation=V(-7461, 8392, 5147)), bEngaged=False, bComplete=False, bDismissed=False, bAssisted=False,
                        Reached=0, Support=V(), bHasTarget=False, Target=V(), Try=0, Shots=0, Confirmed=0, Missed=0, LastImpact=V(), ShotAt=-100.0, Step=subset.Text(""), Goal=V(),
                        LastMove="none", Outcome="none")
        self.players["May"].ActorLocation = SHOT["Ledge"](0)
        self.players["Cody"].ActorLocation = V(900, 900, -500)
        scope = self.stage_scope()
        live = rules(CANNON, "ItoSnowCannon", ["IsEngaged", "CarriesClimber", "ActivePads", "LedgeName"],
                     {**self.base(), "UItoSnowCannonState": NS(Get=lambda: self.state), "ItoPerch": NS(**self.perch_rules)})
        self.rules = NS(**{**SHOT_DATA, **SHOT, **live, "Resolve": lambda state: self.cannon.loaded, "StrikesIce": self.strikes})
        self.load_stage(CLIMB, {**scope, "ItoSnowCannon": self.rules, "UItoSnowCannonState": NS(Get=lambda: self.state)})

    # -- the original cannon

    def wall(self, bearing):
        """Flat distance of the ice from the cannon at a bearing: along the measured ledges."""
        ledges = [SHOT["Ledge"](i) for i in range(4)]
        for a, b in zip(ledges, ledges[1:]):
            start = town.RULES["BearingOf"](a)
            turn, at = Angles.FindDeltaAngleDegrees(start, town.RULES["BearingOf"](b)), Angles.FindDeltaAngleDegrees(start, bearing)
            if min(0, turn) - 1 <= at <= max(0, turn) + 1:
                return Angles.Lerp(a.Size2D(), b.Size2D(), at / turn)
        return None

    def strikes(self, state, spot, impact):
        pitch, bearing = SHOT["PitchTo"](spot.Size2D(), spot.Z, 12500.0, 4000.0), town.RULES["BearingOf"](spot)
        if not SHOT["CanPitch"](pitch) or not SHOT["CanTurnTo"](bearing, 280.0, -112.0, 82.0) or self.wall(bearing) is None:
            return False
        impact.X, impact.Y, impact.Z = spot.X, spot.Y, spot.Z
        return True

    def aim(self, cody):
        """The original aim: pitch from the operator's distance, yaw away from the operator."""
        offset = cody.ActorLocation
        far = max((offset - V(0, 0, -500)).Size(), 900.0)
        share = max(0.0, min(1.0, (far - 700.0) / (1666.67 - 700.0)))
        pitch, bearing = math.radians(-5.0 + 45.0 * share), math.degrees(math.atan2(-offset.Y, -offset.X))
        radius = self.wall(bearing)
        if radius is None:
            return None
        flight = radius / (math.cos(pitch) * 12500.0)
        return polar(bearing, radius, math.sin(pitch) * 12500.0 * flight - 2000.0 * flight * flight)

    def work_cannon(self):
        cody, cannon = self.players["Cody"], self.cannon
        held = cody.press if cody is self.human else self.hold is not None and self.now - self.hold < 0.1 and cody.aim is not None
        cannon.bInCooldown = self.now - self.fired_at < 0.95
        if held and cody.mode == "ground" and cody.ActorLocation.Size() < 1800:
            if not cannon.bActivated:
                self.cocked_at = self.now + 0.5
            cannon.bActivated, cannon.ControllingPlayer, cannon.bThumperCocked = True, cody, self.now >= self.cocked_at
            sight = self.aim(cody)
            cannon.bValidAimTarget = sight is not None
            if sight is not None:
                cannon.Crosshair.WorldLocation = sight
            return
        if cannon.bActivated and cannon.bThumperCocked and not cannon.bInCooldown:
            self.fire(cannon.Crosshair.WorldLocation)
        cannon.bActivated, cannon.bThumperCocked, cannon.ControllingPlayer = False, False, None

    def fire(self, at):
        self.fired_at = self.now
        self.shots.append((self.now, at))
        if len(self.shots) > self.misses:
            self.stick_pad(at)

    def stick_pad(self, at):
        pad = self.pads[self.next % 20]
        self.next += 1
        pad.ActorLocation, pad.ActorForwardVector = at, flat(at).GetSafeNormal() * -1.0
        pad.MagneticCompMay.bPadIsActive = True

    def active(self):
        return [pad for pad in self.pads if pad.MagneticCompMay.bPadIsActive]

    # -- the climb

    def released(self, player, pad):
        player.velocity = pad.ActorForwardVector * 600.0 + V(0, 0, 900)

    def floor_at(self, at):
        if flat(at).Size() < 2500:
            return -500.0
        for index in range(5):
            ledge = SHOT["Ledge"](index)
            if flat(ledge - at).Size() < self.LAND:
                return ledge.Z
        if at.X < -8000 and -2000 < at.Y < 8500:
            return Angles.Lerp(3128.0, 3342.0, max(0.0, min(1.0, (at.Y + 1213.0) / 8800.0)))
        return None

    def trace_floor(self, top, bottom, *rest):
        height = self.floor_at(V(top.X, top.Y))
        if height is None or not bottom.Z <= height <= top.Z:
            return False
        rest[4].bBlockingHit, rest[4].ImpactNormal, rest[4].ImpactPoint = True, V(0, 0, 1), V(top.X, top.Y, height)
        return True

    def move(self, player):
        if player.mode == "perch":
            return
        at = player.ActorLocation + self.stick(player) * 800.0 * self.dt
        if player.mode == "ground":
            height = self.floor_at(at)
            if height is not None:
                player.ActorLocation = V(at.X, at.Y, height)
            return
        player.velocity = player.velocity - V(0, 0, GRAVITY * self.dt)
        at = at + player.velocity * self.dt
        height = self.floor_at(at)
        if height is not None and player.ActorLocation.Z >= height - 5 and at.Z <= height:
            player.mode, at = "ground", V(at.X, at.Y, height)
        player.ActorLocation = at

    def ring(self):
        may = self.players["May"]
        wants = may is self.companion and self.is_wanted(may)
        if may.magnet is self.bell and not wants and self.pulled > 1:
            self.bell.bHasChimed = True
        self.pulled = getattr(self, "pulled", 0.0) + self.dt if wants else 0.0
        may.magnet = self.bell if wants else None

    def tick(self):
        self.work_cannon()
        may = self.players["May"]
        aimed = self.pressing(may)
        if aimed is not None and may.mode != "perch" and aimed.bPadIsActive and aimed.pad.ActorLocation.Distance(may.ActorLocation) < 3600:
            self.take(may, aimed.pad)
        self.keep_perches()
        for player in self.players.values():
            self.move(player)
            player.movement.Velocity = player.velocity
        self.ring()
        self.instances[self.human.who]["TickActive"](self.dt)
        self.now += self.dt

    def play_may(self):
        """A human May: to the pad in reach that brings her closest to the next ledge, then onto that ledge."""
        may = self.players["May"]
        if self.got >= 3 or self.now - getattr(self, "hop", -10) < 1.5:
            return
        goal = SHOT["Ledge"](self.got + 1)
        if may.pad is not None and SHOT["LeapsTo"](may.pad.ActorLocation, goal):
            self.leave(may)
            may.press, may.mode, may.ActorLocation, self.hop, self.got = False, "ground", goal, self.now, self.got + 1
            return
        best = SHOT["BestPad"](offsets(self.active()), may.ActorLocation, SHOT["Over"](self.got + 1), 3400.0)
        if best >= 0:
            self.hop, may.press = self.now, True
            self.take(may, self.active()[best])

    def trace(self):
        may, cody = self.players["May"], self.players["Cody"]
        return (f"\n{self.state.Step} reached {self.state.Reached}, May {may.mode} ({may.ActorLocation.X:.0f}, {may.ActorLocation.Y:.0f}, {may.ActorLocation.Z:.0f}), Cody {cody.mode} "
                f"({cody.ActorLocation.X:.0f}, {cody.ActorLocation.Y:.0f}, {cody.ActorLocation.Z:.0f}), shots {len(self.shots)}, "
                f"teleports {[(who, round(at.X), round(at.Y), round(at.Z)) for who, at in self.teleports]}\n" + "\n".join(self.log[-16:]))


class CannonTests(unittest.TestCase):
    """Cody is the companion: the cannon of logs 069 to 071 that nobody worked for a human May."""

    def climb(self, wall, seconds=200):
        for _ in range(int(seconds / wall.dt)):
            wall.play_may()
            wall.tick()
            if wall.got >= 3:
                return True
        return False

    def test_may_at_the_foot_is_enough_and_passing_by_is_not(self):
        wall = IceWall()
        wall.players["May"].ActorLocation = V(2400, 0, -500)
        wall.run(3)
        self.assertFalse(wall.state.bEngaged, "the village around the cannon starts nothing")
        wall.players["May"].ActorLocation = SHOT["Ledge"](0)
        wall.run(0.3)
        self.assertFalse(wall.state.bEngaged)
        wall.run(0.5)
        self.assertTrue(wall.state.bEngaged and not wall.shots, "no shot was needed to start it")
        self.assertTrue(wall.keeps_place(wall.players["Cody"]), "Smart Follow, regroup and recall leave him there")
        self.assertTrue(wall.run(20, lambda: wall.state.Confirmed >= 1), wall.trace())

    def test_cody_builds_a_reachable_way_for_the_whole_climb(self):
        wall = IceWall()
        self.assertTrue(self.climb(wall), wall.trace())
        self.assertEqual(wall.teleports, [], wall.trace())
        self.assertEqual(wall.state.Missed, 0, wall.trace())
        shots = [at for _, at in wall.shots]
        for index, at in enumerate(shots):
            self.assertTrue(all(at.Distance(other) > SHOT_DATA["PadGap"] * 0.6 for other in shots[:index]), "no two pads on one spot")
        for (before, _), (after, _) in zip(wall.shots, wall.shots[1:]):
            self.assertGreaterEqual(after - before, 0.95, "the original cadence")
        self.assertLess(flat(wall.players["Cody"].ActorLocation).Size(), 1800, "he never leaves the cannon")
        for step in ("Approaching Cannon", "Aiming Cannon", "Building Path", "Waiting for Climber"):
            self.assertIn(step, wall.steps)

    def test_he_keeps_a_few_pads_ahead_and_stays_however_long_she_waits(self):
        wall = IceWall()
        wall.run(90)
        self.assertEqual(wall.state.Step, "Waiting for Climber", wall.trace())
        self.assertLessEqual(len(wall.shots), SHOT_DATA["Ahead"] + 1, "no volley")
        self.assertTrue(wall.keeps_place(wall.players["Cody"]))
        self.assertTrue(all(at.Distance(wall.players["May"].ActorLocation) > 400 for _, at in wall.shots), "never at May")

    def test_pads_already_on_the_wall_are_used(self):
        wall = IceWall()
        goal, at = SHOT["Ledge"](1), SHOT["Ledge"](0)
        while not SHOT["LeapsTo"](at, goal):
            at = SHOT["Advance"](at, goal, 2000.0)
            wall.stick_pad(at)
        wall.run(15)
        first = wall.shots[0][1] if wall.shots else SHOT["Ledge"](2)
        self.assertLess(first.Distance(SHOT["Ledge"](2)), first.Distance(SHOT["Ledge"](0)), "the first leg is already built" + wall.trace())

    def test_a_miss_is_tried_again_somewhere_else(self):
        wall = IceWall(misses=2)
        self.assertTrue(wall.run(60, lambda: wall.state.Confirmed >= 1), wall.trace())
        self.assertEqual((len(wall.shots), wall.state.Missed), (3, 2), wall.trace())
        self.assertGreater(wall.shots[0][1].Distance(wall.shots[2][1]), 200)

    def test_off_means_no_shot_but_the_places_are_kept(self):
        wall = IceWall(automatic=False)
        wall.run(20)
        self.assertTrue(wall.state.bEngaged and wall.keeps_place(wall.players["Cody"]))
        self.assertEqual((wall.shots, wall.teleports, wall.intent), ([], [], None))
        wall.window = True
        self.assertTrue(wall.run(30, lambda: wall.state.Confirmed >= 1), "Assist Puzzle asks for it once")

    def test_a_switch_keeps_pads_places_and_progress(self):
        wall = IceWall()
        self.assertTrue(wall.run(40, lambda: wall.state.Confirmed >= 2), wall.trace())
        may, pad = wall.players["May"], wall.active()[0]
        wall.take(may, pad)
        may.press = True
        wall.run(1)
        before = [p.ActorLocation for p in wall.active()]
        may.press, wall.automatic = False, False
        wall.switch()
        wall.run(10)
        self.assertEqual((may.mode, may.pad), ("perch", pad), "she hangs on without the human's finger on the button")
        self.assertEqual([p.ActorLocation for p in wall.active()], before)
        wall.switch()
        wall.run(3)
        self.assertEqual(may.mode, "perch", "and still hangs when the human is back")
        may.press = True
        wall.run(0.2)
        may.press = False
        wall.run(0.2)
        self.assertNotEqual(may.mode, "perch", "until the human's own button, as in the original")
        self.assertTrue(wall.state.bEngaged)

    def test_the_command_the_bell_a_cutscene_and_an_unload_end_it(self):
        for end in ("recall", "bell", "cutscene", "unload", "leave"):
            wall = IceWall()
            wall.run(2)
            self.assertTrue(wall.state.bEngaged)
            if end == "recall":
                wall.recall = True
            elif end == "bell":
                wall.bell.bHasChimed = True
            elif end == "cutscene":
                wall.human.bIsControlledByCutscene = True
            elif end == "unload":
                wall.cannon.loaded = False
            else:
                wall.human.ActorLocation, wall.floor_at = V(9000, 9000, -500), lambda at: -500.0
            wall.run(8)
            self.assertFalse(wall.state.bEngaged, end)
            self.assertIsNone(wall.station["SeparatedPuzzle"](), end)
            self.assertFalse(wall.station["HoldsPosition"](wall.companion), end + ": Smart Follow resumes")

    def test_a_death_pauses_it(self):
        wall = IceWall()
        wall.run(2)
        wall.players["May"].dead = True
        wall.run(0.5)
        shots = len(wall.shots)
        wall.run(5)
        self.assertEqual((len(wall.shots), wall.intent), (shots, None))
        self.assertTrue(wall.state.bEngaged)

    def test_any_frame_rate(self):
        for rate in (30, 144):
            wall = IceWall()
            wall.dt = 1 / rate
            self.assertTrue(self.climb(wall), f"{rate} fps {wall.trace()}")


class ClimberTests(unittest.TestCase):
    """May is the companion and the human Cody fires."""

    def serve(self, wall, until, seconds=240):
        """The human Cody: one pad after the other along the wall."""
        for _ in range(int(seconds / wall.dt)):
            state = wall.state
            if state.bEngaged and wall.now - wall.fired_at > 3:
                chain = SHOT["ChainFrom"](offsets(wall.active()), state.Support, state.Reached)
                if chain.Goal <= 3 and chain.Links < 2:
                    wall.fire(SHOT["Advance"](chain.End, SHOT["Ledge"](chain.Goal), 2000.0))
            wall.tick()
            if until():
                return True
        return False

    def start(self):
        wall = IceWall("Cody")
        wall.human.press = True
        wall.run(0.2)
        wall.human.press = False
        self.assertTrue(wall.state.bEngaged, "taking the cannon starts it")
        return wall

    def test_may_climbs_to_the_bell(self):
        wall = self.start()
        self.assertTrue(self.serve(wall, lambda: wall.bell.bHasChimed), wall.trace())
        self.assertEqual(wall.teleports, [], wall.trace())
        wall.run(0.1)
        self.assertEqual(str(wall.state.Outcome), "its bell chimed")
        self.assertFalse(wall.station["HoldsPosition"](wall.players["May"]))
        for step in ("Waiting for Pads", "Climbing Ice Wall", "Reaching Bell"):
            self.assertIn(step, wall.steps)

    def test_she_waits_on_her_pad_until_the_next_one_is_in_reach(self):
        wall, may = self.start(), None
        may = wall.players["May"]
        wall.fire(SHOT["Advance"](SHOT["Ledge"](0), SHOT["Ledge"](1), 2000.0))
        self.assertTrue(wall.run(10, lambda: may.mode == "perch"), wall.trace())
        wall.run(60)
        self.assertEqual((may.mode, wall.state.Step), ("perch", "Waiting for Pads"), wall.trace())
        self.assertEqual(wall.teleports, [], "nothing but pads takes her further")

    def test_no_leap_over_a_gap_she_cannot_reach(self):
        far = subset.Array([SHOT["Ledge"](0) + V(0, 0, 4000)])
        self.assertEqual(SHOT["BestPad"](far, SHOT["Ledge"](0), SHOT["Ledge"](1), SHOT_DATA["ClimbReach"]), -1)


class AimTests(unittest.TestCase):
    def test_every_stand_reproduces_its_shot_through_the_original_aim(self):
        wall = IceWall()
        stand, checked = wall.instances["May"]["StandOf"], 0
        for index in range(3):
            at = SHOT["Ledge"](index)
            for _ in range(6):
                at = SHOT["Advance"](at, SHOT["Ledge"](index + 1), 2000.0)
                if not wall.strikes(None, at, V()):
                    continue
                cody = NS(ActorLocation=stand(wall.state, at, 0.0))
                self.assertLess(cody.ActorLocation.Size2D(), 1667)
                self.assertLess(wall.aim(cody).Distance(at), 500, f"{index}: {at.X:.0f}, {at.Y:.0f}, {at.Z:.0f}")
                checked += 1
        self.assertGreaterEqual(checked, 9)

    def test_the_constants_are_the_game_s(self):
        vertical = original("Cake/LevelSpecific/SnowGlobe/Magnetic/SnowCannon/SnowCannonVerticalAimCapability.as")
        for line in ("float MaxPitchRotation = 5.f;", "float MinPitchRotation = -40.f;", "float MinDistance = 700.f;", "Player.MovementWorldUp * 500", ", 900.f)"):
            self.assertIn(line, vertical)


class BigWheel(Stage):
    """The wheel around the origin: its pads 1550 uu out, and both levers with the original sign-only force, friction and free rotation."""

    LOWER, UPPER = V(1996, 2088, -2209), V(-1183, 1061, 2793)
    LOW, HIGH, TOP = -2172.0, 2747.0, 1560.0

    def __init__(self, human="Cody", automatic=True, launches=True):
        super().__init__(human, automatic)
        self.launches, self.value, self.velocity, self.boosts = launches, 0.0, 0.0, 0
        self.wheel = Named("BP_SnowGlobe_BigWheel_Wheel_Red", ActorLocation=V(), loaded=True, IsActorBeingDestroyed=lambda: False)
        self.rotation, self.levers = NS(Value=0.0, Velocity=0.0, Friction=3.0), {}
        for name, at, red in (("Lower", self.LOWER, False), ("Upper", self.UPPER, True)):
            lever = Named(f"Lever{name}", ActorLocation=at, loaded=True)
            lever.magnet = NS(WorldLocation=V(), HasOppositePolarity=lambda p, r=red: p.cody != r)
            self.levers[name] = lever
        self.blue, self.red = self.make_pad("BP_PerchAndBoostPlatform10", False, V(), V()), self.make_pad("BP_PerchAndBoostPlatform11", True, V(), V())
        self.state = NS(Wheel=self.wheel, LowerLever=self.levers["Lower"], UpperLever=self.levers["Upper"], BluePad=self.blue, RedPad=self.red, Rotor=NS(Rotation=self.rotation),
                        bEngaged=False, bComplete=False, bDismissed=False, bAssisted=False, May=PLACE["Below"], Cody=PLACE["Below"], bCompanionOperates=False, bTurning=False, Wanted=0.0,
                        Step=subset.Text(""), Goal=V(), LastMove="none", Outcome="none")
        for player in self.players.values():
            player.ActorLocation, player.lever = V(1200, 1400, self.LOW), None
        self.turn_pads()
        scope = self.stage_scope()
        live = rules(WHEEL, "ItoBigWheel", ["IsEngaged", "CarriesRider", "WheelPad", "PerchPad", "LeverNear", "IsBeside", "PlaceName"],
                     {**self.base(), "UItoBigWheelState": NS(Get=lambda: self.state), "ItoPerch": NS(**self.perch_rules), "ItoSnowGlobe": NS(MagnetOf=lambda p: p.magnet)})
        self.rules = NS(**{**TURN_DATA, **TURN, **live, "Resolve": lambda state: self.wheel.loaded})
        self.load_stage(RIDE, {**scope, "ItoBigWheel": self.rules, "UItoBigWheelState": NS(Get=lambda: self.state), "UMagnetGenericComponent": NS(Get=lambda lever: lever.magnet)})

    def set(self, value):
        self.value, self.velocity = value, 0.0
        self.turn_pads()

    def turn_pads(self):
        angle = math.radians(self.value)
        up = V(math.sin(angle) * 0.6828, math.sin(angle) * 0.7306, math.cos(angle))
        self.blue.ActorLocation, self.blue.ActorForwardVector = up * 1550.0, up
        self.red.ActorLocation, self.red.ActorForwardVector = up * -1550.0, up * -1.0
        for lever in self.levers.values():
            lever.magnet.WorldLocation = lever.ActorLocation + polar(self.value - 90.0, 520.0)

    def drive(self):
        force = 0.0
        for player in self.players.values():
            lever = player.lever
            if player is self.companion:
                lever = next((each for each in self.levers.values() if self.is_wanted(player) and self.wanted[1] is each.magnet), None)
            player.magnet = lever
            if lever is None:
                continue
            arm = town.RULES["BearingOf"](lever.magnet.WorldLocation - lever.ActorLocation)
            side = Angles.Sign(Angles.FindDeltaAngleDegrees(arm, town.RULES["BearingOf"](player.ActorLocation - lever.ActorLocation)))
            force += 160.0 * side * (1 if lever.magnet.HasOppositePolarity(player) else -1)
        self.velocity = (self.velocity + force * self.dt) * math.exp(-3.0 * self.dt)
        self.value += self.velocity * self.dt
        self.rotation.Value, self.rotation.Velocity = self.value, self.velocity
        self.turn_pads()

    def floor_at(self, at):
        if flat(at - self.UPPER).Size() < 1000 and at.Z > 2300:
            return self.HIGH
        if flat(at).Size() < 900 and at.Z > 1000 and abs(math.sin(math.radians(self.value))) < 0.35:
            return self.TOP
        return self.LOW if flat(at - self.LOWER).Size() < 2200 else None

    def trace_floor(self, top, bottom, *rest):
        height = self.floor_at(V(top.X, top.Y, top.Z))
        if height is None or not bottom.Z <= height <= top.Z:
            return False
        rest[4].bBlockingHit, rest[4].ImpactNormal, rest[4].ImpactPoint = True, V(0, 0, 1), V(top.X, top.Y, height)
        return True

    def released(self, player, pad):
        if pad.ActorForwardVector.Z > 0.85:
            player.mode, player.ActorLocation = "ground", V(pad.ActorLocation.X, pad.ActorLocation.Y, self.TOP)

    def use_pad(self, player, pad, boost):
        away = player.ActorLocation - pad.ActorLocation
        if away.DotProduct(pad.ActorForwardVector) < 0:
            return
        if not boost and away.Size() < 2500:
            self.take(player, pad)
        elif boost and away.Size() < 400 and pad.ActorForwardVector.Z > 0.85 and self.launches:
            player.mode, player.velocity, self.boosts = "air", V(0, 0, 3600), self.boosts + 1

    def move(self, player):
        if player.mode == "perch":
            return
        at = player.ActorLocation + self.stick(player) * 800.0 * self.dt
        if player.mode == "ground":
            height = self.floor_at(at)
            if height is not None and abs(height - at.Z) < 130:
                player.ActorLocation = V(at.X, at.Y, height)
            elif height is not None:
                player.mode = "air"
            return
        player.velocity = player.velocity - V(0, 0, GRAVITY * self.dt)
        at, height = at + player.velocity * self.dt, self.floor_at(player.ActorLocation)
        if player.velocity.Z < 0 and height is not None and player.ActorLocation.Z >= height - 60 and at.Z <= height:
            player.mode, player.velocity, at = "ground", V(), V(at.X, at.Y, height)
        player.ActorLocation = at

    def tick(self):
        self.drive()
        aimed = self.pressing(self.companion)
        if aimed is not None and self.companion.mode == "ground":
            self.use_pad(self.companion, aimed.pad, aimed.boost)
        self.keep_perches()
        for player in self.players.values():
            self.move(player)
            player.movement.Velocity = player.velocity
        self.instances[self.human.who]["TickActive"](self.dt)
        self.now += self.dt

    def board(self, player):
        """What the human does under the wheel: presses on the pad of the other color while it is down."""
        player.ActorLocation, player.mode, player.press = V(813, 1172, self.LOW), "ground", True
        self.use_pad(player, self.blue if player.cody else self.red, False)

    def off(self, wanted):
        return abs(Angles.FindDeltaAngleDegrees(self.value, wanted))

    def trace(self):
        def where(p):
            return f"{p.mode} ({p.ActorLocation.X:.0f}, {p.ActorLocation.Y:.0f}, {p.ActorLocation.Z:.0f})"

        return (f"\n{self.state.Step}, wheel {self.value:.1f} at {self.velocity:.1f}/s wanted {self.state.Wanted}, May {where(self.players['May'])}, Cody {where(self.players['Cody'])}, "
                f"teleports {len(self.teleports)}\n" + "\n".join(self.log[-14:]))


class WheelTests(unittest.TestCase):
    def test_every_operator_brings_the_passenger_s_pad_to_the_top_and_holds_it_there(self):
        for human, top in (("May", 180.0), ("Cody", 0.0)):
            wheel = BigWheel(human)
            wheel.set(180.0 - top)
            wheel.board(wheel.human)
            self.assertEqual(wheel.human.mode, "perch")
            self.assertTrue(wheel.run(60, lambda: wheel.off(top) < 10 and abs(wheel.velocity) < 5), human + wheel.trace())
            self.assertIs(wheel.human.pad, wheel.red if human == "May" else wheel.blue)
            wheel.run(30)
            self.assertLess(wheel.off(top), 10, "it stands still for as long as the passenger needs")
            self.assertEqual((wheel.teleports, wheel.state.Step), ([], "Holding Wheel"), wheel.trace())
            self.assertIsNone(wheel.companion.magnet, "nobody keeps pushing")
            self.assertTrue(wheel.keeps_place(wheel.companion))
            self.assertIn("Operating Wheel", wheel.steps)

    def test_it_turns_the_short_way_and_stops(self):
        wheel = BigWheel("May")
        wheel.board(wheel.human)
        turned, before = 0.0, wheel.value
        for _ in range(int(60 / wheel.dt)):
            wheel.tick()
            turned, before = turned + abs(wheel.value - before), wheel.value
        self.assertLess(turned, 270, wheel.trace())

    def test_a_human_off_its_pad_gets_the_pad_of_its_own_color(self):
        wheel = BigWheel("May")
        wheel.board(wheel.human)
        self.assertTrue(wheel.run(60, lambda: wheel.state.Step == "Holding Wheel"), wheel.trace())
        wheel.human.press = False
        wheel.run(0.2)
        self.assertEqual(wheel.state.May, PLACE["Atop"])
        wheel.move = lambda player, move=wheel.move: None if player is wheel.human else move(player)
        wheel.human.ActorLocation = V(700, 0, wheel.TOP)
        self.assertTrue(wheel.run(60, lambda: wheel.off(0.0) < 10 and abs(wheel.velocity) < 5), wheel.trace())

    def test_the_companion_rides_steps_off_and_is_launched_to_the_upper_deck(self):
        for human in ("May", "Cody"):
            wheel = BigWheel(human)
            rider, who = wheel.companion, wheel.companion.who
            down, top = (180.0, 0.0) if rider.cody else (0.0, 180.0)
            wheel.set(down)
            wheel.human.ActorLocation, wheel.human.lever = wheel.LOWER + V(0, -700, 37), wheel.levers["Lower"]
            wheel.run(0.1)
            wheel.human.lever = None
            self.assertTrue(wheel.state.bEngaged)
            wheel.set(down)
            self.assertTrue(wheel.run(40, lambda: rider.mode == "perch"), wheel.trace())
            self.assertIs(rider.pad, wheel.blue if rider.cody else wheel.red)
            wheel.run(5)
            self.assertEqual((rider.mode, wheel.state.Step), ("perch", "Riding Wheel"), "no step off before the top")
            while wheel.off(top) > 0.5:
                wheel.set(wheel.value + Angles.Clamp(Angles.FindDeltaAngleDegrees(wheel.value, top), -1.0, 1.0))
                wheel.tick()
                self.assertTrue(rider.mode == "perch" or wheel.off(top) < 20)
            self.assertTrue(wheel.run(30, lambda: getattr(wheel.state, who) == PLACE["Upper"]), wheel.trace())
            self.assertEqual((wheel.teleports, wheel.boosts), ([], 1), wheel.trace())
            self.assertTrue(wheel.state.bEngaged, "the other one is still below")
            for step in ("Approaching Wheel", "Boarding Wheel", "Riding Wheel", "Waiting for Exit", "Magnetic Launch", "Disembarking"):
                self.assertIn(step, wheel.steps)

    def test_up_there_the_companion_turns_the_upper_lever_for_the_human(self):
        wheel = BigWheel("Cody")
        may, used = wheel.companion, []
        may.ActorLocation = V(-700, 900, wheel.HIGH)
        wheel.set(180.0)
        wheel.board(wheel.human)
        for _ in range(int(60 / wheel.dt)):
            wheel.tick()
            used.append(may.magnet)
            if wheel.state.Step == "Holding Wheel":
                break
        self.assertIn(wheel.levers["Upper"], used, wheel.trace())
        self.assertNotIn(wheel.levers["Lower"], used)
        wheel.run(3)
        self.assertLess(wheel.off(0.0), 10)
        self.assertEqual(wheel.teleports, [])

    def test_a_switch_keeps_the_rider_the_angle_and_the_place(self):
        wheel = BigWheel("May")
        may = wheel.players["May"]
        wheel.board(may)
        self.assertTrue(wheel.run(30, lambda: 60 < wheel.value % 360 < 300), wheel.trace())
        may.press, wheel.automatic = False, False
        wheel.switch()
        wheel.run(5)
        at = wheel.value
        wheel.run(20)
        self.assertEqual(may.mode, "perch", "events #01211, #02027 and #02172: she no longer drops when the human leaves her")
        self.assertAlmostEqual(wheel.value, at, places=2, msg="the wheel stays where it was")
        self.assertTrue(wheel.keeps_place(may), "no regroup takes her off the wheel")
        self.assertTrue(wheel.rules.CarriesRider(may))
        self.assertEqual(wheel.teleports, [])
        wheel.switch()
        wheel.run(2)
        self.assertEqual(may.mode, "perch")

    def test_automatic_off_turns_nothing(self):
        wheel = BigWheel("May", automatic=False)
        wheel.board(wheel.human)
        wheel.run(20)
        self.assertEqual((wheel.value, wheel.teleports), (0.0, []))
        self.assertTrue(wheel.state.bEngaged)

    def test_both_up_the_command_a_cutscene_and_an_unload_end_it(self):
        for end in ("both", "recall", "cutscene", "unload"):
            wheel = BigWheel("May")
            wheel.board(wheel.human)
            wheel.run(1)
            self.assertTrue(wheel.state.bEngaged)
            if end == "both":
                wheel.leave(wheel.human)
                for player in wheel.players.values():
                    player.press, player.mode, player.ActorLocation = False, "ground", V(-700, 900, wheel.HIGH)
            elif end == "recall":
                wheel.recall = True
            elif end == "cutscene":
                wheel.human.bIsControlledByCutscene = True
            else:
                wheel.wheel.loaded = False
            wheel.run(1)
            self.assertFalse(wheel.state.bEngaged, end)
            self.assertIsNone(wheel.station["SeparatedPuzzle"](), end)
            self.assertFalse(wheel.station["HoldsPosition"](wheel.companion), end)

    def test_launches_that_never_carry_end_in_a_placement_on_the_upper_deck(self):
        wheel = BigWheel("Cody", launches=False)
        may = wheel.companion
        wheel.state.bEngaged = True
        wheel.set(180.0)
        wheel.take(may, wheel.red)
        self.assertTrue(wheel.run(60, lambda: wheel.state.May == PLACE["Upper"]), wheel.trace())
        self.assertEqual(len(wheel.teleports), 1)

    def test_any_frame_rate(self):
        for rate in (30, 144):
            wheel = BigWheel("May")
            wheel.dt = 1 / rate
            wheel.board(wheel.human)
            self.assertTrue(wheel.run(60, lambda: wheel.state.Step == "Holding Wheel"), f"{rate} {wheel.trace()}")
            wheel.run(3)
            self.assertLess(wheel.off(180.0), 10)

    def test_the_operator_s_side_always_turns_the_short_way(self):
        self.assertEqual([TURN["TopFor"](red) for red in (False, True)], [0.0, 180.0])
        for value in range(15, 360, 30):
            for wanted in (0.0, 180.0):
                for opposite in (True, False):
                    side = Angles.Sign(Angles.FindDeltaAngleDegrees(40.0, TURN["OperatorBearing"](40.0, value, wanted, opposite))) * (1 if opposite else -1)
                    self.assertEqual(side, Angles.Sign(Angles.FindDeltaAngleDegrees(value, wanted)), (value, wanted, opposite))


class RouteTests(unittest.TestCase):
    """The flipping pads of the forest and the pads before a regroup."""

    def test_the_flipping_pads_turn_only_for_the_pad_that_rests_the_wrong_way(self):
        # (wanted up, up now, turned now): the red pad rests up, the blue one rests down.
        for up, now, turned, needs in ((True, False, False, True), (True, True, True, True), (False, False, False, False), (False, False, True, True),
                                       (False, True, False, True), (True, True, False, False), (True, False, True, False), (False, True, True, False)):
            self.assertEqual(PADS["NeedsTurn"](up, now, turned), needs, (up, now, turned))

    def test_a_pad_is_taken_only_for_what_it_does(self):
        self.assertTrue(PADS["Launches"](True, 1.0, 500, 0, 1500, 900))
        for case in ((False, 1.0, 500, 0, 1500, 900), (True, 0.2, 500, 0, 1500, 900), (True, 1.0, 5000, 0, 1500, 900), (True, 1.0, 500, 900, 1500, 900), (True, 1.0, 500, 0, 1500, 0)):
            self.assertFalse(PADS["Launches"](*case), case)
        self.assertTrue(PADS["Pulls"](False, 100, 1800, 700))
        for case in ((True, 100, 1800, 700), (False, -100, 1800, 700), (False, 100, 2600, 700), (False, 100, 1800, 100)):
            self.assertFalse(PADS["Pulls"](*case), case)

    def test_it_leaves_a_moving_pad_at_its_nearest(self):
        self.assertFalse(PADS["LeavesMoving"](2000, 2000, 2100))
        self.assertFalse(PADS["LeavesMoving"](1500, 1500, 2100))
        self.assertTrue(PADS["LeavesMoving"](1650, 1500, 2100))

    def test_smart_follow_asks_the_pads_before_it_regroups(self):
        watch = body(source("ItoCompanionCapability.as"), "void WatchProgress(")
        self.assertLess(watch.index("ItoPadRoute::Takes(Player, Human)"), watch.index("MoveTo(Target"))


class Flipper(Stage):
    """The flipper: red pad up and blue pad down at rest, turned 180 degrees while its magnet is pushed."""

    def __init__(self, human):
        super().__init__(human, True)
        self.turner, self.value = Named("BP_SnowGlobe_Forest_MagnetFlipper_2", ActorLocation=V(), loaded=True, IsActorBeingDestroyed=lambda: False), 0.0
        self.magnet, self.rotation = NS(), NS(Value=0.0, Velocity=0.0, UpperBound=180.0)
        self.blue, self.red = self.make_pad("FlipperBlue", False, V(), V()), self.make_pad("FlipperRed", True, V(), V())
        self.turn()
        self.state = NS(Pads=subset.Array([self.blue, self.red]), ListedAt=0.0, Pad=None, Turner=None, bCrossing=False, bTurning=False, AskedAt=-100.0, StartedAt=-100.0, FailedAt=-100.0,
                        Step=subset.Text(""), Goal=V(), LastMove="none", Outcome="none")
        for player in self.players.values():
            player.ActorLocation, player.turns = V(300, 0, -1140), False
        scope, quiet = self.stage_scope(), NS(IsEngaged=lambda: False)
        live = rules(ROUTE, "ItoPadRoute", ["FacingOf", "IsOwnPole", "PerchOn", "PadToward", "IsRunning", "Takes", "CarriesRider"],
                     {**self.base(), **PAD_DATA, **PADS, "UItoPadRouteState": NS(Get=lambda: self.state), "ItoPerch": NS(**self.perch_rules), "Pads": lambda s: s.Pads,
                      "TurnerOf": self.turner_of, "ItoSnowCannon": quiet, "ItoBigWheel": quiet})
        self.rules = NS(**{**PAD_DATA, **PADS, **live, "Pads": lambda s: s.Pads, "TurnerOf": self.turner_of})
        scope["ItoMagnetCoop"].__dict__.update(Reaches=lambda *_: True, RotorAxis=lambda _: V(0, 1, 0), Push=lambda opposite, along: 1.0, WeakPush=0.15)
        self.magnet.__dict__.update(WorldLocation=V(), HasOppositePolarity=lambda _: True)
        self.load_stage(CROSS, {**scope, "ItoPadRoute": self.rules, "UItoPadRouteState": NS(Get=lambda: self.state), "BIG_NUMBER": 1e30, "ItoSnowCannon": quiet, "ItoBigWheel": quiet,
                                "USnowGlobeMagnetRotatingComponent": NS(Get=lambda _: NS(Rotation=self.rotation, WorldLocation=V(), InfluenceMagnets=subset.Array([self.magnet])))})

    def turner_of(self, thing):
        return self.turner if thing is not None and any(thing is part for part in (self.blue, self.red, self.turner)) else None

    def turn(self):
        out = V(-0.64, 0, -0.77) if self.value < 90 else V(0.64, 0, 0.77)
        self.blue.ActorLocation, self.blue.ActorForwardVector = out * 120.0, out
        self.red.ActorLocation, self.red.ActorForwardVector = out * -120.0, out * -1.0

    def released(self, player, pad):
        player.velocity = V(1300, 0, 3300)

    def tick(self):
        for player in self.players.values():
            turns = self.is_wanted(player) and self.wanted[1] is self.magnet if player is self.companion else player.turns
            player.magnet = self.turner if turns and player.mode == "ground" else None
        before = self.value
        self.value = max(0.0, min(180.0, before + (90.0 if any(p.magnet is self.turner for p in self.players.values()) else -90.0) * self.dt))
        self.rotation.Value, self.rotation.Velocity = self.value, (self.value - before) / self.dt
        self.turn()
        aimed = self.pressing(self.companion)
        if aimed is not None and self.companion.mode == "ground" and (self.companion.ActorLocation - aimed.pad.ActorLocation).DotProduct(aimed.pad.ActorForwardVector) > 0:
            self.take(self.companion, aimed.pad)
        self.keep_perches()
        for player in self.players.values():
            if player.mode == "air":
                player.velocity = player.velocity - V(0, 0, GRAVITY * self.dt)
                player.ActorLocation = player.ActorLocation + player.velocity * self.dt
                if player.velocity.Z < 0 and player.ActorLocation.Z < (1500 if player.ActorLocation.X > 1200 else -1140):
                    player.mode, player.velocity = "ground", V()
            if player.mode != "perch":
                player.ActorLocation = player.ActorLocation + self.stick(player) * 800.0 * self.dt
            player.movement.Velocity = player.velocity
        self.instances[self.human.who]["TickActive"](self.dt)
        self.now += self.dt


class FlipperTests(unittest.TestCase):
    def test_the_companion_holds_the_turn_for_a_human_cody_on_the_blue_pad(self):
        flipper = Flipper("Cody")
        cody = flipper.human
        cody.press = True
        flipper.take(cody, flipper.blue)
        self.assertTrue(flipper.run(10, lambda: flipper.value > 175), flipper.log)
        flipper.run(20)
        self.assertGreater(flipper.value, 175, "kept turned until he jumps off")
        self.assertEqual((flipper.state.Step, flipper.teleports), ("Holding Wheel", []))
        cody.press = False
        flipper.run(0.1)
        cody.ActorLocation, cody.mode = V(2500, 0, 1500), "ground"
        flipper.run(5)
        self.assertEqual((flipper.value, flipper.state.bTurning), (0.0, False))
        self.assertIsNone(flipper.station["SeparatedPuzzle"]())

    def test_a_human_may_below_gets_the_red_pad_down_and_is_then_let_up(self):
        flipper = Flipper("May")
        may = flipper.human
        self.assertTrue(flipper.run(10, lambda: flipper.value > 175), "the red pad rests up, out of her reach")
        may.press = True
        flipper.take(may, flipper.red)
        self.assertTrue(flipper.run(10, lambda: flipper.value < 5), flipper.log)
        flipper.run(5)
        self.assertEqual(may.mode, "perch")
        self.assertGreater(flipper.red.ActorForwardVector.Z, 0.7)

    def test_the_companion_rides_when_the_human_turns(self):
        flipper = Flipper("May")
        may, cody = flipper.human, flipper.companion
        may.ActorLocation, may.turns = V(2500, 0, 1500), True
        flipper.run(0.5)
        self.assertTrue(flipper.state.bCrossing, flipper.log)
        may.turns = False
        self.assertTrue(flipper.run(15, lambda: cody.mode == "perch"), flipper.log)
        self.assertIs(cody.pad, flipper.blue)
        flipper.run(6)
        self.assertEqual(cody.mode, "perch", "he hangs on until she turns it")
        may.turns = True
        self.assertTrue(flipper.run(15, lambda: cody.mode == "ground"), flipper.log)
        self.assertGreater(cody.ActorLocation.X, 1200, "off the turned pad toward her")
        self.assertEqual(flipper.teleports, [])
        flipper.run(1)
        self.assertFalse(flipper.state.bCrossing, flipper.log)
        self.assertFalse(flipper.station["HoldsPosition"](cody))


class PerchTests(unittest.TestCase):
    def test_a_companion_s_perch_lasts_while_something_holds_it_and_a_human_s_on_its_own_button(self):
        stays = rules(PERCH, "ItoPerch", ["Stays"])["Stays"]
        for (companion, held, released, kept, presses), expected in (((True, True, False, False, False), True), ((True, False, False, False, False), False),
                                                                     ((True, True, True, False, False), False), ((False, True, False, False, False), False),
                                                                     ((False, False, False, True, False), True), ((False, False, False, True, True), False)):
            self.assertEqual(stays(companion, held, released, kept, presses), expected)

    def test_the_original_release_stays_for_two_players(self):
        keeps = rules(PERCH, "ItoPerch", ["Keeps"], {"ItoSolo": NS(IsSessionActive=lambda: False)})["Keeps"]
        self.assertFalse(keeps(None, False))
        patch = added("Cake/LevelSpecific/SnowGlobe/Magnetic/Launching/PlayerMagnetLaunchPerchCapability.as")
        self.assertIn("ItoSolo::IsCompanion(Player) && ItoPerch::IsLetGo(Player)", patch)

    def test_left_on_a_pad_the_character_keeps_it(self):
        station = source("ItoStation.as")
        step = body(station, "FString PuzzleStep(")
        self.assertLess(step.index("ItoPerch::PadOf(Left)"), step.index("ItoMagnetCoop::CarrierOf(Floor)"))
        self.assertIn("Kind == PerchKind && ItoPerch::PadOf(Holder) != Anchor", body(station, "FString Ended("))

    def test_hanging_or_climbing_is_never_a_fall(self):
        text = source("ItoCompanionCapability.as")
        for signature in ("FString InvalidPhysicalState(", "bool FallingDuringTask("):
            self.assertIn("CarriedByPuzzle()", body(text, signature))
        carried = body(text, "bool CarriedByPuzzle(")
        for part in ("ItoPerch::PadOf", "ItoSnowCannon::CarriesClimber", "ItoBigWheel::CarriesRider", "ItoPadRoute::CarriesRider", "ItoCrane::CarriesClimber",
                     "ItoWallClimb::CarriesClimber", "ItoVortex::CarriesRider", "ItoRailHooks::CarriesRider", "ItoCabin::CarriesRider", "ItoPassage::CarriesRider", "ItoIceMeet::CarriesRider", "ItoWindWalk::CarriesRider", "ItoIceRun::CarriesRider", "ItoSecondHand::CarriesLauncher"):
            self.assertIn(part, carried)


HAND, WORK = "ItoSecondHand.as", "ItoSecondHandCapability.as"


class Hands(Angles):
    Acos = staticmethod(math.acos)
    Square = staticmethod(lambda value: value * value)


def turned(vector, degrees, axis):
    angle = math.radians(degrees)
    return vector * math.cos(angle) + axis.CrossProduct(vector) * math.sin(angle) + axis * (axis.DotProduct(vector) * (1 - math.cos(angle)))

V.RotateAngleAxis = turned
HELP = rules(HAND, "ItoSecondHand", ["ScrewWay", "ForceFrom", "StandFor", "WalkEnd", "Window", "NearestWindow", "AngleBetween", "TurnTo", "Orbit",
    "IsGateLever", "OtherLever", "IsLeverReady", "LeverWay", "StandUnder", "WallSpot", "OnOtherSides"], {"FMath": Hands, **crane_scope()})
HELP_DATA = subset.constants(source(HAND))


class Helper(Stage):
    """Open water or a flat deck: both characters swim straight at 900 uu/s and hold a magnet while they ask for it in reach."""

    def __init__(self, human="Cody", automatic=True):
        super().__init__(human, automatic)
        self.water = {"May": True, "Cody": True}
        self.state = NS(Target=None, Step=subset.Text(""), Outcome="none", Bridge=None, Button=None, ResolvedAt=-100.0, WallSince=-100.0, bWall=False)
        self.gate, self.bells, self.shut = NS(Use=0, Mechanism=None, Magnet=None, open=False, share=0.0), [], False
        self.walls_up, self.levers = [], []
        scope, idle = self.stage_scope(), NS(IsEngaged=lambda: False, CarriesRider=lambda _: False)
        scope["ItoMagnetCoop"].__dict__.update(
            Accepts=lambda magnet, player: magnet.who in ("Both", player.who), MechanismOf=lambda _: None, IsOpen=lambda: self.gate.open, ShareTo=lambda *_: self.gate.share,
            Reaches=lambda magnet, player: magnet.WorldLocation.Distance(player.ActorLocation) < magnet.reach, InsideCore=lambda wet, away: not wet and away < 7500.0,
            ClassNameOf=lambda actor: getattr(actor, "kind", ""), Sibling=lambda _, name: next((lever for lever in self.levers if lever.Name.ToString() == name), None), RotorAxis=lambda rotor: rotor.axis)
        scope["ItoCompanionMove"].Pound = lambda *_: self.pound()
        scope["ItoCrane"] = NS(**{**vars(scope["ItoCrane"]), "IsEngaged": lambda: False})
        hand = NS(**{**HELP_DATA, **HELP, "Family": "SecondHand", "FindBridge": lambda state: state.Bridge is not None})
        self.load_stage(WORK, {**scope, "FMath": Hands, "ItoSecondHand": hand, "UItoSecondHandState": NS(Get=lambda: self.state), "UItoMagnetCoopState": NS(Get=lambda: self.gate),
            "ItoSnowCannon": idle, "ItoBigWheel": idle, "ItoPadRoute": idle, "ItoSwim": NS(InWater=lambda p: self.water[p.who], Clear=lambda *_: not self.shut, Target=lambda _, human: human.ActorLocation),
            "UMagnetGenericComponent": NS(Get=lambda actor: actor.clapper), "Gameplay": NS(GetAllActorsOfClass=lambda kind, found: found.extend(self.walls_up if kind == "wall" else self.bells)), "ATownBell": NS(StaticClass=nothing),
            "Cast": lambda kind, thing: thing if kind != "AMagneticWrenchActor" or hasattr(thing, "RedMagnet") else None, "Wrench": None, "Bells": subset.Array(), "Walls": subset.Array(), "HumanLever": None,
            "USnowGlobeMagnetRotatingComponent": NS(Get=lambda lever: lever.rotor), "AMagneticPlayerAttractionBreakableObstacle": NS(StaticClass=lambda: "wall"),
            "UMagneticPlayerAttractionComponent": NS(Get=lambda player: player.pull), "EMagneticPlayerAttractionState": NS(Inactive=0, Charging=1, Launching=2, Perching=3, LeavingPerch=4, DoubleLaunchStun=5)})

    def magnet(self, name, who, at, reach=2500.0, red=False):
        magnet = NS(name=name, who=who, WorldLocation=at, reach=reach, red=red)
        magnet.IsInfluencedBy = lambda player: player.grip is magnet
        magnet.HasOppositePolarity = lambda player: magnet.red != player.cody
        return magnet

    def pound(self):
        pass

    def grips(self, magnets):
        for player in self.players.values():
            asked = getattr(player, "holds", None) if player is self.human else self.wanted[1] if self.is_wanted(player) else None
            held = next((magnet for magnet in magnets if magnet is asked and magnet.WorldLocation.Distance(player.ActorLocation) < magnet.reach), None)
            player.grip, player.magnet = held, held.owner if held is not None else None

    def swim(self):
        intent, player = self.intent, self.companion
        if intent is None or self.now - intent.at > 0.3:
            return
        way = intent.goal - player.ActorLocation
        if not self.water[player.who]:
            way = flat(way)
        if way.Size() > intent.arrive:
            player.ActorLocation = player.ActorLocation + way.GetSafeNormal() * min(900.0 * self.dt, way.Size())


class Nut(Helper):
    """A wrench on its nut with the original accelerations and friction, or free with a steady pull."""

    def __init__(self, human, blue, attached=True):
        super().__init__(human)
        self.tool = Named("Wrench", ActorLocation=V(), bDisableMovement=False, bIsAttachedToNut=attached, ActiveNut=NS(ActorUpVector=V(0, 0, 1)) if attached else None)
        self.tool.BlueMagnet, self.tool.RedMagnet = self.magnet("blue", "Both", V(900)), self.magnet("red", "Both", V(-900), red=True)
        self.tool.BlueMagnet.owner = self.tool.RedMagnet.owner = self.tool
        self.angle, self.speed, self.both = 0.0, 0.0, 0.0
        self.human.holds = self.tool.BlueMagnet if blue else self.tool.RedMagnet
        self.companion.ActorLocation = V(0, -1500, 0)
        self.lead()

    def lead(self):
        """The human keeps ahead of its end, or pulls the free wrench along +Y."""
        end = self.human.holds
        way = HELP["ScrewWay"](end.WorldLocation - self.tool.ActorLocation, V(0, 0, 1)) if self.tool.bIsAttachedToNut else V(0, 1, 0)
        self.human.ActorLocation = HELP["StandFor"](end.WorldLocation, way, end.HasOppositePolarity(self.human))

    def tick(self):
        ends, torque = (self.tool.BlueMagnet, self.tool.RedMagnet), 0
        self.grips(ends)
        for player in self.players.values():
            end = player.grip
            if end is None:
                continue
            force = HELP["ForceFrom"](end.WorldLocation, player.ActorLocation, end.HasOppositePolarity(player))
            turn = (end.WorldLocation - self.tool.ActorLocation).CrossProduct(force).Z
            torque += (turn > 0) - (turn < 0)
            if not self.tool.bIsAttachedToNut:
                self.tool.ActorLocation = self.tool.ActorLocation + force * 300.0 * self.dt
        two = all(any(player.grip is end for player in self.players.values()) for end in ends)
        self.both += self.dt if two else 0.0
        if self.tool.bIsAttachedToNut:
            self.speed += (torque * (40.0 if two else 80.0) - self.speed * 2.0) * self.dt
            self.angle = max(0.0, self.angle + self.speed * self.dt)
        arm = polar(self.angle, 900.0)
        self.tool.BlueMagnet.WorldLocation, self.tool.RedMagnet.WorldLocation = self.tool.ActorLocation + arm, self.tool.ActorLocation - arm
        self.lead()
        self.swim()
        self.instances[self.human.who]["TickActive"](self.dt)
        self.now += self.dt


class NutTests(unittest.TestCase):
    def test_the_companion_turns_the_other_end_with_the_human_from_either_end(self):
        for human in ("Cody", "May"):
            for blue in (True, False):
                nut = Nut(human, blue)
                nut.run(15)
                self.assertGreater(nut.both, 11.0, (human, blue, nut.log))
                self.assertGreater(nut.angle, 400.0, (human, blue, "two real ends never work against each other"))
                self.assertEqual((nut.state.Step, nut.teleports), ("Turning Nut", []))

    def test_it_pulls_the_free_wrench_where_the_human_pulls(self):
        nut = Nut("May", False, attached=False)
        nut.run(5)
        self.assertGreater(nut.tool.ActorLocation.Y, 1500.0)
        self.assertLess(abs(nut.tool.ActorLocation.X), 400.0)
        self.assertEqual(nut.state.Step, "Carrying Wrench")

    def test_it_lets_go_with_the_human_and_smart_follow_gets_it_back(self):
        nut = Nut("Cody", True)
        nut.run(5)
        nut.human.holds = None
        nut.lead = lambda: None
        nut.run(0.2)
        self.assertEqual(nut.state.Step, "Turning Nut", "a short release is no end")
        nut.run(3)
        self.assertIsNone(nut.companion.magnet)
        self.assertFalse(nut.station["HoldsPosition"](nut.companion))
        self.assertIsNone(nut.station["SeparatedPuzzle"]())

    def test_without_automatic_companion_the_human_keeps_the_solo_rule(self):
        nut = Nut("Cody", True)
        nut.automatic = False
        nut.run(5)
        self.assertEqual((nut.both, nut.state.Step), (0.0, ""))
        self.assertGreater(nut.angle, 100.0)


class Deck(Helper):
    """A bell deck: only the companion's color moves the clapper, which rings after a second of pulling."""

    def __init__(self, human, name, who, away=900.0):
        super().__init__(human)
        self.water = {"May": False, "Cody": False}
        self.bell = Named(name, bHasChimed=False)
        self.bell.clapper = self.magnet("clapper", who, V(away, 0, 600), red=who == "May")
        self.bell.clapper.owner, self.bells, self.pulled = self.bell, [self.bell], 0.0

    def tick(self):
        self.grips([self.bell.clapper])
        self.pulled = self.pulled + self.dt if self.companion.grip is not None else 0.0
        self.bell.bHasChimed = self.bell.bHasChimed or self.pulled > 1.0
        self.instances[self.human.who]["TickActive"](self.dt)
        self.now += self.dt


class BellTests(unittest.TestCase):
    def test_the_passenger_rings_the_bell_of_its_own_color_and_is_free_again(self):
        for human, name, who in (("Cody", "TownBell_Entry", "May"), ("May", "TownBell_BigWheel", "Cody")):
            deck = Deck(human, name, who)
            self.assertTrue(deck.run(5, lambda: deck.bell.bHasChimed), deck.log)
            deck.run(1.5)
            self.assertEqual((deck.companion.magnet, deck.state.Step), (None, ""))
            self.assertIsNone(deck.station["SeparatedPuzzle"]())

    def test_the_human_s_own_bell_a_far_one_and_the_crane_s_are_left_alone(self):
        for deck in (Deck("May", "TownBell_Entry", "May"), Deck("Cody", "TownBell_Entry", "May", away=6000.0), Deck("May", "TownBell_Crane", "Cody"), Deck("Cody", "TownBell_IceWall", "May")):
            deck.run(3)
            self.assertFalse(deck.bell.bHasChimed)
            self.assertEqual(deck.state.Step, "")


class Core(Helper):
    """The bridge with its original torque and drag and its two far-reaching magnets."""

    POWER, DRAG = 5.0, 3.0

    def __init__(self, human):
        super().__init__(human)
        self.water["Cody"] = False
        self.yaw, self.pitch, self.spin, self.tilt = 0.0, 21.0, 0.0, 0.0
        self.bridge = Named("BP_SnowGlobe_GyroBridge_2", BridgePivot=NS(WorldLocation=V()), loaded=True)
        self.ends = [self.magnet("near", "May", V(), 10000.0, True), self.magnet("far", "May", V(), 10000.0, True)]
        for end in self.ends:
            end.owner = self.bridge
        self.bridge.MagnetComponents = subset.Array(self.ends)
        self.pounded, self.aboard, self.steepest, self.closest = False, False, 0.0, 1e9
        self.button = Named("GroundPoundButton_1", ActorLocation=V(-1464, 5889, 1839), IsButtonGroundPounded=lambda: self.pounded)
        self.state.Bridge, self.state.Button = self.bridge, self.button
        self.gate.__dict__.update(Use=ENUMS["EItoMagnetUse::Gate"], Mechanism=Named("Gate", ActorLocation=V(3341, -4524, 709), IsActorBeingDestroyed=lambda: False), open=True)
        self.players["May"].ActorLocation = HELP["Window"](0) * 1.4
        self.players["Cody"].ActorLocation = HELP["Window"](0)
        self.pose()

    def pose(self):
        level, tilt, pivot = polar(self.yaw, 1.0), math.radians(self.pitch), self.bridge.BridgePivot
        pivot.ForwardVector = level * math.cos(tilt) + V(0, 0, math.sin(tilt))
        pivot.UpVector = level * -math.sin(tilt) + V(0, 0, math.cos(tilt))
        self.ends[0].WorldLocation, self.ends[1].WorldLocation = pivot.ForwardVector * 3220.0, pivot.ForwardVector * -3220.0

    def point(self, window, pitch):
        at = HELP["Window"](window)
        self.yaw, self.pitch = math.degrees(math.atan2(at.Y, at.X)), pitch
        self.pose()

    def board(self, on=True):
        self.aboard = on
        self.players["Cody"].movement.DownHit.Actor = self.bridge if on else None

    def turn(self):
        may, spin, tilt = self.players["May"], 0.0, 0.0
        if may.grip is not None:
            force = (may.ActorLocation - may.grip.WorldLocation).GetSafeNormal() * self.POWER
            torque = force.CrossProduct(may.grip.WorldLocation.GetSafeNormal() * -1.0)
            spin, tilt = torque.Z, -torque.DotProduct(polar(self.yaw + 90.0, 1.0))
        self.spin += (math.degrees(spin) - self.spin * self.DRAG) * self.dt
        self.tilt += (math.degrees(tilt) - self.tilt * self.DRAG) * self.dt
        before = self.bridge.BridgePivot.ForwardVector
        self.yaw, self.pitch = self.yaw + self.spin * self.dt, self.pitch + self.tilt * self.dt
        self.pose()
        if self.aboard:
            self.steepest = max(self.steepest, abs(self.pitch))
            self.players["Cody"].ActorLocation = self.players["Cody"].ActorLocation + (self.bridge.BridgePivot.ForwardVector - before) * 3000.0

    def walk(self):
        pass

    def tick(self):
        self.grips(self.ends)
        self.turn()
        self.swim()
        self.closest = min(self.closest, self.players["May"].ActorLocation.Size())
        self.walk()
        self.instances[self.human.who]["TickActive"](self.dt)
        self.now += self.dt

    def off(self, window):
        return HELP["AngleBetween"](self.bridge.BridgePivot.ForwardVector, HELP["Window"](window))


class Crossing(Core):
    """A companion Cody: he steps onto the near end, rides it and leaves it only where the bridge meets the last window."""

    def __init__(self):
        super().__init__("May")
        self.pounds = 0

    def walk(self):
        cody, tip = self.players["Cody"], self.bridge.BridgePivot.ForwardVector * 3000.0
        if not self.aboard and cody.ActorLocation.Size2D() < 3400.0 and flat(cody.ActorLocation - tip).Size() < 150.0:
            self.board()
        elif self.aboard and cody.ActorLocation.Size2D() > 3400.0:
            self.board(False)

    def pound(self):
        self.pounds += 1
        self.pounded = flat(self.players["Cody"].ActorLocation - self.button.ActorLocation).Size() < 150.0


class CoreBridgeTests(unittest.TestCase):
    def test_companion_may_brings_the_bridge_to_cody_and_carries_him_to_the_last_window(self):
        core = Core("Cody")
        self.assertTrue(core.run(60, lambda: core.state.Step == "Waiting for Partner" and core.off(0) < 8), (core.yaw, core.pitch, core.log))
        core.run(5)
        self.assertLess(core.off(0), 12.0, "it rests there while he walks on")
        self.assertIsNone(core.players["May"].magnet)
        core.players["Cody"].ActorLocation = core.bridge.BridgePivot.ForwardVector * 3000.0
        core.board()
        self.assertTrue(core.run(90, lambda: core.state.Step == "Waiting for Partner" and core.off(2) < 8), (core.yaw, core.pitch, core.log))
        self.assertLess(core.steepest, 42.0, "never too steep to stand on")
        self.assertGreater(core.closest, 3500.0, "she goes around the core, not through it")
        self.assertEqual(core.teleports, [])

    def test_nothing_turns_before_cody_is_inside_after_the_button_or_without_the_option(self):
        for change in (lambda c: c.water.update(Cody=True), lambda c: setattr(c, "pounded", True), lambda c: setattr(c, "automatic", False)):
            core = Core("Cody")
            change(core)
            core.run(5)
            self.assertEqual((core.state.Step, core.yaw), ("", 0.0))

    def test_companion_cody_waits_boards_rides_and_pounds_the_button(self):
        core = Crossing()
        cody = core.players["Cody"]
        core.run(2)
        self.assertEqual(core.state.Step, "Waiting for Bridge")
        self.assertLess(cody.ActorLocation.Distance(HELP["Window"](0)), 1.0)
        core.point(0, 12.0)
        self.assertTrue(core.run(5, lambda: core.aboard), core.log)
        core.run(3)
        self.assertEqual((core.state.Step, core.aboard), ("Riding Bridge", True))
        core.point(2, 32.0)
        cody.ActorLocation = core.bridge.BridgePivot.ForwardVector * 3000.0
        self.assertTrue(core.run(10, lambda: core.pounded), (core.state.Step, vars(cody.ActorLocation), core.log))
        self.assertEqual((core.pounds, core.teleports), (1, []))

    def test_companion_cody_goes_through_the_gate_only_while_the_human_holds_it_open(self):
        core = Crossing()
        core.water["Cody"] = True
        cody, start = core.players["Cody"], core.gate.Mechanism.ActorLocation + V(900, -900, 900)
        cody.ActorLocation, core.gate.Magnet = start, NS(IsInfluencedBy=lambda p: not p.cody and core.gate.share > 0)
        core.run(2)
        self.assertEqual(cody.ActorLocation.Distance(start), 0.0)
        core.gate.share = 1.0
        self.assertTrue(core.run(10, lambda: cody.ActorLocation.Distance(HELP["Window"](0)) < 120), core.log)
        self.assertTrue(core.station["HoldsPosition"](cody))

    def test_the_walkway_changes_ends_when_the_bridge_is_upside_down(self):
        self.assertEqual(HELP["WalkEnd"](V(1), V(0, 0, 1)).X, 1.0)
        self.assertEqual(HELP["WalkEnd"](V(1), V(0, 0, -1)).X, -1.0)


class CourseTests(unittest.TestCase):
    def test_the_grapple_partner_serves_the_snow_globe_too(self):
        course = subset.load(source("ItoSwingAssist.as"), ["InCourse"], subset.Names("ItoSwingAssist", ENUMS), {"System": NS(GetPathName=lambda owner: owner)})[0]["InCourse"]
        for path, expected in (("/Game/Maps/SnowGlobe/Forest/SnowGlobe_Forest_BP", True), ("/Game/Maps/Clockwork/LowerTower/A", True), ("/Game/Maps/Tree/B", False)):
            self.assertEqual(course(NS(Owner=subset.Text(path))), expected)
        self.assertFalse(course(None))


class LeftoverTests(unittest.TestCase):
    """What finished puzzles left behind in logs 069 to 071."""

    def test_a_finished_mechanism_is_reported_as_past(self):
        close = body(source("ItoMagnetCoopCapability.as"), "void CloseMechanism(")
        self.assertLess(close.index("SetPhase(State, Phase, Why);"), close.index("State.Mechanism = nullptr;"))
        self.assertIn("State.Released = Why;", close)
        self.assertIn('(IsOpen() ? "; phase " : "; last puzzle ended ")', body(source("ItoMagnetCoop.as"), "FString Describe("))

    def test_dino_land_needs_a_crane(self):
        text, found, clock = source("ItoDinoLand.as"), [], NS(now=0.0)
        state = NS(Crane=None, CraneSoughtAt=-100.0)
        has = subset.load(text, ["HasCranes"], subset.Names("ItoDinoLand", ENUMS), {"System": NS(IsValid=lambda a: a is not None), "Time": NS(GetRealTimeSeconds=lambda: clock.now), "ADinoCrane": NS(StaticClass=nothing),
                                                                                  "Gameplay": NS(GetAllActorsOfClass=lambda _, cranes: cranes.extend(found))})[0]["HasCranes"]
        self.assertFalse(has(state), "a spline lock in the Snow Globe is no platform section")
        found.append(Named("DinoCrane"))
        clock.now = 4.0
        self.assertTrue(has(state))
        self.assertIn("if (!HasCranes(State) ||", body(text, "int DriveSection("))

    def test_the_report_names_the_new_puzzles(self):
        report = source("ItoReport.as")
        for field in ('"snow_cannon", ItoSnowCannon::Describe()', '"big_wheel", ItoBigWheel::Describe()', '"magnet_pads", ItoPadRoute::Describe()', '"second_hand", ItoSecondHand::Describe()'):
            self.assertIn(field, report)

    def test_the_capabilities_are_registered(self):
        player = added("Vino/Characters/PlayerCharacter.as")
        for name in ("ItoSnowCannonCapability", "ItoBigWheelCapability", "ItoPadRouteCapability", "ItoSecondHandCapability"):
            self.assertEqual(len(re.findall(f'AddCapability\\(n"{name}"\\)', player)), 1)


if __name__ == "__main__":
    unittest.main()
