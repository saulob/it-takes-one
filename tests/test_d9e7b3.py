"""D9E7B3: the Cuckoo Clock moving walls with either character as the human (logs 063 and 065). The shipped wall adapter, companion
climb and box rules run as AngelScript (as_subset) on the placed geometry and the original jump constants; runtime is tested manually.
"""
import re
import unittest
from types import SimpleNamespace as NS

import as_subset as subset
import test_b6e9c4 as course
import test_e8a4f2 as full
from test_c9e4b7 import Named
from test_spaced_out_sidescroller import added, body, diff_of, patched, placed, source

V, Box, RADIUS = subset.Vector, course.Box, course.RADIUS
TIME = "Cake/LevelSpecific/Clockwork/TimeControlMechanic/TimeControlComponent.as"
BOX = "Cake/LevelSpecific/Clockwork/Actors/Clocktower/PushableClockBox.as"
PUSH = "Cake/LevelSpecific/Clockwork/Actors/Clocktower/PushableClockBoxCapability.as"
TOWER = "Nuts/Content/Maps/Clockwork/LowerTower/Clockwork_ClockTowerLower_"
RULES, LOOP = "ItoMovingWalls.as", "ItoMovingWallsCapability.as"
CENTRE, FLOOR, UPPER = V(-2245, -67550, -22150), -24137.0, -20036.0
ACTIONS = {"ETimeControlPlayerAction::Nothing": 0, "ETimeControlPlayerAction::ReverseTime": -1, "ETimeControlPlayerAction::ProgressTime": 1}
WALLS = ("ItoIsWallPair", "ItoWallName", "ItoTickWalls", "ItoEnterWalls", "ItoLeaveWalls", "ItoWallsLeft", "ItoWallHeight", "ItoWallsReached", "ItoTrackClimb",
         "ItoEndFlight", "ItoNoteClimb", "ItoWallPoint", "ItoWallGap", "ItoDriveWalls")
# x and y ranges of the upper glass floor, from the placed walkways and their 1500 uu tiles.
TILES = [((-6250, -3250), (-68300, -66800)), ((-6250, -3250), (-71600, -70100)), ((-1410, 1600), (-68300, -66800)), ((-1410, 1600), (-71600, -70100)),
         ((-6050, -4550), (-70090, -68290)), ((-280, 1220), (-70090, -68290)), ((-3250, -1390), (-71610, -70110)), ((-3840, -840), (-73100, -71600))]


class Corridor(course.Course):
    """The time-controlled pair: point 1 brings the left wall in, point 0 the right one, the full travel takes 0.2 s."""

    MODULE, OWN, LOOP, LIVE = RULES, "ItoMovingWalls", LOOP, ("NoteWalls", "NoteLift", "PushesLift", "Describe")

    def __init__(self, human="Cody", react=0.25, pushes=True, hangs=True, **options):
        self.react, self.pushes, self.hangs, self.locked, self.point, self.aimed, self.seen, self.contacts, self.rides = react, pushes, hangs, False, 1.0, -1, -100.0, [], False
        super().__init__(human, **options)
        scope = {**self.stage_scope(), **self.more(), "UHazeMovementComponent": NS(Get=lambda p: p.movement), "UItoMovingWallsState": NS(Get=lambda: self.state), "ItoMovingWalls": self.rules}
        members = dict(re.findall(r"^\t(?:int|float) (ItoWall\w+) = (0)(?:\.f)?;$", patched(TIME), re.M))
        self.adapter, self.held = subset.load(patched(TIME), WALLS, subset.Names("", {**full.ENUMS, **ACTIONS}), {
            **scope, **{name: 0 for name in members}, "ItoWallState": subset.Text(), "ItoWallWait": subset.Text(), "ItoWallRecovery": subset.Text(), "ItoWallResult": subset.Text(),
            "ItoSeparatedKind": subset.Text("Separated"), "ItoWalls": None, "ItoHeld": None, "bItoKept": False, "PlayerOwner": self.players["Cody"],
            "GetLockedOnComponent": lambda: self.pair if self.locked else None, "ItoOffer": self.offer, "ItoRelease": self.let_go,
            "ItoCoopTask": NS(Confirm=lambda *_: self.log.append("confirmed")), })
        if not self.human.cody:
            self.offer(self.pair, 2.0)
        self.watch = NS(GetLockedOnComponent=lambda: self.pair if self.locked else None)

    def base(self):
        found = super().base()
        found["ItoSolo"].GetCompanion = lambda: self.companion
        return found

    def scope(self):
        found = super().scope()
        found["ItoAssist"].StationIsStrategic = lambda: self.assist.StationOwner != 2 and self.assist.StationKind != "TimeStep"
        return found

    def offer(self, pair, _):
        """The hold of a companion Cody, taken at once as the original forced time control."""
        self.held["ItoHeld"], self.locked = pair, True

    def let_go(self, _):
        self.held["ItoHeld"], self.locked, self.pair.ForcedPlayerAction = None, False, 0

    def build(self):
        lower = Box((-8000, -76000, FLOOR - 200), (4000, -60000, FLOOR))
        self.sides = [Box((0, 0, 0), (0, 0, 0)), Box((0, 0, 0), (0, 0, 0))]
        self.boxes = [lower, *self.sides, *(Box((x[0], y[0], UPPER - 230), (x[1], y[1], UPPER)) for x, y in TILES)]
        self.left, self.right = NS(WorldLocation=V()), NS(WorldLocation=V())
        self.walls_actor = Named("BP_TimeControlWallJumpWall5_5", ActorLocation=CENTRE, ActorForwardVector=V(1, 0, 0), loaded=True, IsActorBeingDestroyed=lambda: False)
        self.pair = NS(Owner=self.walls_actor, GetPointInTime=lambda: self.point, bCanBeTimeControlled=True, IsTimeControlDisabled=lambda: False, ForcedPlayerAction=0, loaded=True)
        spot = NS(WorldLocation=V(-2400, -71469, UPPER), StartActivating=self.start_push)
        self.lift = Named("BP_PushableClockBox_2", ActorForwardVector=V(0, 1, 0), InteractionPoint=spot, PlayerPushing=False, bReachedEnd=False, at=0.0, pusher=None,
                          loaded=True, IsActorBeingDestroyed=lambda: False)
        self.state.Lift = self.lift
        self.slide_walls()
        for player in self.players.values():
            player.slide = NS(IsSliding=lambda p=player: p.mode == "slide", ActiveWallJumpVolumes=subset.Array(["volume"]), NormalPointingAwayFromWall=V(), ActiveWallHit=NS(Component=NS(Owner=self.walls_actor)))
            player.grab = NS(IsCurrentState=lambda state, p=player: state == "hang" and p.mode == "hang")
            player.IsPlayerDead = lambda p=player: p.dead
            player.jumps = 0
        self.players["May"].ActorLocation, self.players["Cody"].ActorLocation = V(-2213, -66004, FLOOR), V(-2100, -66981, FLOOR)
        self.locked = self.human.cody

    def slide_walls(self):
        left, right = CENTRE.X - 950 + 580 * self.point, CENTRE.X + 200 + 590 * self.point
        for side, origin, near, far in ((self.sides[0], left, -677, 167), (self.sides[1], right, -167, 677)):
            side.low, side.high = V(origin + near, CENTRE.Y - 429, CENTRE.Z - 2015), V(origin + far, CENTRE.Y + 429, CENTRE.Z + 2039)
        self.left.WorldLocation, self.right.WorldLocation = V(left, CENTRE.Y, CENTRE.Z), V(right, CENTRE.Y, CENTRE.Z)

    def more(self):
        return {"UCharacterWallSlideComponent": NS(Get=lambda p: p.slide), "ULedgeGrabComponent": NS(Get=lambda p: p.grab), "ELedgeGrabStates": NS(Hang="hang"), "ItoMovingWallSlideSettings": "slow",
                "UTimeControlComponent": NS(Get=lambda p: self.watch if p.cody else None), "USceneComponent": NS(Get=lambda _, name: self.left if name == "LeftWall" else self.right)}

    def start_push(self, player):
        near = V(player.ActorLocation.X, player.ActorLocation.Y).Distance(V(-2400, -71469))
        if near < 700 and not self.lift.PlayerPushing and not self.lift.bReachedEnd:
            self.lift.PlayerPushing, self.lift.pusher, player.mode = True, player, "push"

    # -- one frame

    def play(self):
        self.watch.ItoWalls = self.held["ItoWalls"]
        for player in self.players.values():
            player.movement.DownHit.Actor = self.walls_actor if any(side.over(player.ActorLocation) and abs(player.ActorLocation.Z - side.high.Z) < 5 for side in self.sides) else None
        self.adapter["ItoTickWalls"]()
        self.watch.ItoWalls = self.held["ItoWalls"]
        action = 0
        if self.held["ItoHeld"] is not None:
            self.adapter["ItoDriveWalls"]()
            action = self.pair.ForcedPlayerAction
        elif self.human.cody and self.locked:
            action = self.scrub()
        if not self.human.cody:
            self.climb_as_human()
        before = (self.left.WorldLocation.X, self.right.WorldLocation.X)
        self.point = min(1.0, max(0.0, self.point + action * 5.0 * self.dt if self.locked else self.point + 5.0 * self.dt))
        self.slide_walls()
        for player in self.players.values():
            if player.mode == "slide":
                player.ActorLocation = player.ActorLocation + V((self.left if player.wall.X > 0 else self.right).WorldLocation.X - before[0 if player.wall.X > 0 else 1])
        if self.lift.PlayerPushing:
            if self.lift.pusher is self.human or self.rules.PushesLift(self.lift.pusher):
                self.lift.at += 0.05 * self.dt
            if self.lift.at >= 0.16:
                self.lift.bReachedEnd, self.lift.PlayerPushing, self.lift.pusher.mode = True, False, "ground"
        if self.rides and self.lift.bReachedEnd and self.human.ActorLocation.Z < UPPER:
            self.human.scripted, self.human.ActorLocation = True, V(-2400, -69046, self.human.ActorLocation.Z + 600 * self.dt)

    def scrub(self):
        """A human Cody: sees which wall May heads for and, after his reaction time, holds the stick until it is in."""
        may = self.players["May"]
        flies = may.mode == "air" and abs(may.velocity.X) > 400
        side = (1 if may.velocity.X > 0 else -1) if flies else (-1 if may.wall.X > 0 else 1) if may.mode == "slide" else self.aimed
        if side != self.aimed:
            self.aimed, self.seen = side, self.now
        return 0 if not self.pushes or self.now - self.seen < self.react else -self.aimed

    def climb_as_human(self):
        may = self.human
        if may.ActorLocation.Z > CENTRE.Z + 1900 and may.mode == "ground":
            may.goal = NS(goal=V(CENTRE.X + (-1300 if may.ActorLocation.X < CENTRE.X else 1300), CENTRE.Y, 0), arrive=20.0, glide=False, jump=2 if self.held["ItoWalls"] is not None else 0, wall=False)
        elif may.mode == "ground":
            may.goal = NS(goal=V(CENTRE.X + 600, CENTRE.Y, 0) if abs(may.ActorLocation.Y - CENTRE.Y) < 60 else V(CENTRE.X + 200, CENTRE.Y, 0), arrive=20.0, glide=False,
                          jump=1 if abs(may.ActorLocation.Y - CENTRE.Y) < 60 else 0, wall=False)
        elif may.mode == "slide":
            may.goal = NS(goal=may.ActorLocation + may.wall * 1500, arrive=20.0, glide=False, jump=0, wall=self.now - may.touched > 0.15)

    def touch(self, player, normal):
        super().touch(player, normal)
        side = next((side for side in self.sides if side.over(player.ActorLocation, RADIUS + 1) and side.high.Z > player.ActorLocation.Z + 46), None)
        if side is None:
            return
        if self.hangs and side.high.Z - player.ActorLocation.Z < 170 and player.velocity.Z < 400:
            player.mode, player.wall, player.velocity, player.lip = "hang", normal, V(), side
        elif abs(normal.X) > 0.5 and player.velocity.Z < 250:
            player.mode, player.wall, player.slide.NormalPointingAwayFromWall, player.velocity, player.touched = "slide", normal, normal, V(), self.now
            self.contacts.append((-1 if normal.X > 0 else 1, round(self.point, 2)))

    def step(self, player):
        if player.mode == "push":
            return
        if player.mode == "slide":
            intent = self.intent if player is self.companion else player.goal
            if intent is not None and intent.wall:
                intent.wall = False
                player.jumps += 1
                player.mode, player.velocity = "air", player.wall * course.WALL_AWAY + V(0, 0, course.WALL_UP)
                return
            player.ActorLocation = player.ActorLocation - V(0, 0, (10.0 if player.settings else 150.0) * self.dt)
            if player.ActorLocation.Z <= FLOOR + 2:
                player.mode = "ground"
            return
        if player.mode == "hang":
            if player is self.human or self.pressed(player, "jump"):
                player.mode, player.ActorLocation = "ground", V(player.ActorLocation.X, player.ActorLocation.Y, player.lip.high.Z) - player.wall * 120.0
            return
        super().step(player)

    def up(self):
        may = self.players["May"]
        return may.mode == "ground" and abs(may.ActorLocation.Z - UPPER) < 5

    def down(self):
        return self.lift.bReachedEnd


class ClimbTests(unittest.TestCase):
    def test_companion_may_climbs_while_the_human_cody_moves_the_walls(self):
        for react in (0.0, 0.2, 0.35):
            for hangs in (True, False):
                with self.subTest(react=react, hangs=hangs):
                    stage = Corridor(react=react, hangs=hangs)
                    self.assertTrue(stage.run(60, stage.up), stage.trace())
                    self.assertGreaterEqual(stage.players["May"].jumps, 6)
                    self.assertEqual(stage.placed, [], "no step of the climb is a teleport")
                    self.assertFalse(stage.players["May"].settings, "the slow slide ends with the climb")

    def test_human_may_climbs_while_the_companion_cody_moves_the_walls(self):
        stage = Corridor("May")
        self.assertTrue(stage.run(60, stage.up), stage.trace())
        self.assertGreaterEqual(stage.human.jumps, 6)
        self.assertTrue(all(point > 0.8 if side < 0 else point < 0.7 for side, point in stage.contacts), f"Cody brought in every wall she reached: {stage.contacts}")
        stage.run(0.1)
        self.assertIn("confirmed", stage.log)
        self.assertEqual((stage.placed, stage.state.Step), ([], ""), "nothing of the companion's climb touches the human")

    def test_without_codys_pushes_she_waits_on_the_wall(self):
        stage = Corridor(pushes=False)
        self.assertFalse(stage.run(20, stage.up))
        self.assertLessEqual(stage.players["May"].jumps, 1, "one crossing, then his turn")
        self.assertEqual(stage.state.Step, "Waiting for Cody")
        self.assertEqual(stage.placed, [])
        stage.pushes = True
        self.assertTrue(stage.run(60, stage.up), "his next push takes her on" + stage.trace())

    def test_she_does_not_start_until_he_holds_the_walls(self):
        stage = Corridor()
        stage.run(0.5)
        stage.locked = False
        stage.run(6)
        self.assertEqual((stage.players["May"].jumps, stage.state.Step), (0, "Waiting for Cody"))
        stage.locked = True
        self.assertTrue(stage.run(60, stage.up), stage.trace())

    def test_a_fall_starts_the_climb_again(self):
        stage = Corridor()
        may = stage.players["May"]
        self.assertTrue(stage.run(30, lambda: may.jumps >= 3), stage.trace())
        may.mode, may.velocity, may.ActorLocation = "ground", V(), V(-2245, -67300, FLOOR)
        stage.run(1)
        self.assertEqual(stage.state.Misses, 1)
        self.assertTrue(stage.run(60, stage.up), stage.trace())

    def test_death_switch_recall_unload_and_the_option_leave_nothing_behind(self):
        changes = {"death": lambda s: s.kill(s.players["May"]), "recall": lambda s: setattr(s, "recall", True), "loading": lambda s: setattr(s, "loading", True),
                   "unloaded": lambda s: setattr(s.walls_actor, "loaded", False), "option": lambda s: setattr(s, "automatic", False), "switch": lambda s: s.switch()}
        for name, change in changes.items():
            with self.subTest(name):
                stage = Corridor()
                may = stage.players["May"]
                self.assertTrue(stage.run(30, lambda: may.jumps >= 3), stage.trace())
                change(stage)
                if name != "switch":
                    stage.run(0.1)
                self.assertFalse(may.settings, "the original slide speed is back")
                self.assertTrue(stage.intent is None or stage.now - stage.intent.at > 0.05)
                if name not in ("death",):
                    self.assertEqual(stage.state.Step, "")

    def test_original_multiplayer_and_a_human_may_never_enter_the_companion_climb(self):
        stage = Corridor(solo=False)
        stage.run(3)
        self.assertEqual((stage.state.Step, stage.intent), ("", None))
        activate = body(source(LOOP), "EHazeNetworkActivation ShouldActivate(")
        self.assertIn("!Player.IsCody() || !ItoSolo::IsHuman(Player)", activate)


class LiftTests(unittest.TestCase):
    """The box May pushes down is Cody's way up; without it a human Cody stayed in the corridor."""

    def test_the_whole_step_ends_with_both_upstairs(self):
        stage = Corridor()
        stage.rides = True
        self.assertTrue(stage.run(60, stage.up), stage.trace())
        self.assertTrue(stage.run(60, stage.down), stage.trace())
        self.assertEqual(stage.placed, [], "she walks round the pit" + stage.trace())
        self.assertIn("May: Pushing Box (down to Cody)", stage.log)
        self.assertTrue(stage.run(20, lambda: stage.state.Step == ""), stage.trace())
        self.assertIn("same floor", str(stage.state.Outcome))
        self.assertIsNone(stage.station["SeparatedPuzzle"](), "Smart Follow has her again")
        self.assertFalse(stage.state.bPushing)

    def test_both_sides_of_the_pit_lead_to_the_box(self):
        for x in (-3600, -900):
            stage = Corridor()
            stage.state.Walls, stage.locked = stage.walls_actor, False
            stage.players["May"].ActorLocation = V(x, -67500, UPPER)
            self.assertTrue(stage.run(60, stage.down), stage.trace())
            self.assertEqual(stage.placed, [])

    def test_a_push_the_human_may_began_is_finished_after_a_switch(self):
        stage = Corridor("May")
        may = stage.human
        stage.state.Walls = stage.walls_actor
        stage.let_go("the climb is over")
        may.ActorLocation = V(-2400, -71300, UPPER)
        stage.start_push(may)
        stage.run(1)
        self.assertGreater(stage.lift.at, 0.0)
        stage.switch()
        stage.locked = False
        self.assertTrue(stage.run(20, stage.down), stage.trace())

    def test_she_waits_upstairs_until_he_is_up(self):
        stage = Corridor()
        self.assertTrue(stage.run(90, stage.down), stage.trace())
        stage.run(5)
        self.assertEqual(stage.state.Step, "Waiting for Cody")
        self.assertIsNotNone(stage.station["SeparatedPuzzle"]())
        stage.switch()
        self.assertEqual((stage.state.Step, stage.state.bPushing), ("", False))
        self.assertIsNone(stage.station["SeparatedPuzzle"]())

    def test_only_her_own_push_gets_the_stick(self):
        stage = Corridor()
        self.assertFalse(stage.rules.PushesLift(stage.players["May"]))
        stage.state.bPushing = True
        self.assertTrue(stage.rules.PushesLift(stage.players["May"]))
        self.assertFalse(stage.rules.PushesLift(stage.players["Cody"]), "the human keeps his own stick")

    def test_the_box_is_offered_only_while_cody_is_under_the_floor(self):
        rules = full.rules(RULES, "ItoMovingWalls")
        upstairs, below = V(-3500, -67550, UPPER), V(-2245, -69000, FLOOR)
        self.assertTrue(rules["NeedsLift"](upstairs, below, CENTRE, 4500.0))
        self.assertFalse(rules["NeedsLift"](upstairs, upstairs, CENTRE, 4500.0))
        self.assertFalse(rules["NeedsLift"](below, below, CENTRE, 4500.0))
        self.assertFalse(rules["NeedsLift"](upstairs, V(-2245, -91000, FLOOR), CENTRE, 4500.0), "he left the corridor")


class PatchTests(unittest.TestCase):
    def test_the_originals_are_only_extended(self):
        self.assertIn("ItoMovingWalls::NoteLift(this);", added(BOX))
        self.assertIn("ItoMovingWalls::NoteWalls(Pair.Owner);", body(patched(TIME), "private void ItoEnterWalls("))
        push = patched(PUSH)
        self.assertLess(push.index("GetAttributeVector(AttributeVectorNames::MovementRaw)"), push.index("ItoSolo::IsCompanion(Player) && ItoMovingWalls::PushesLift(Player)"))
        self.assertLess(push.index("ItoMovingWalls::PushesLift(Player)"), push.index("UpdatePushDirection(Input)"))
        self.assertNotIn("\n-", diff_of(PUSH).split("@@", 1)[1])

    def test_the_capability_runs_on_both_players(self):
        self.assertIn('AddCapability(n"ItoMovingWallsCapability");', added("Vino/Characters/PlayerCharacter.as"))


class CookedTests(unittest.TestCase):
    def test_the_model_uses_the_placed_corridor(self):
        actors = placed(TOWER + "WallJumpCorridor_BP.umap")
        self.assertEqual([round(v) for v in actors["BP_TimeControlWallJumpWall5_5"][2][2]], [-2245, -67550, 27850])
        axes, _, at = actors["BP_PushableClockBox_2"][2]
        self.assertEqual([round(v) for v in at], [-2400, -71100, 29950])
        self.assertEqual([round(v) for v in axes[0]], [0, 1, 0])
        floors = placed(TOWER + "MovingWallJumpCorridor_Geo.umap")
        for name, spot in (("GlassWalkway_01_5", (-6050, -69190)), ("GlassWalkway_2", (-280, -69190)), ("BP_PropArray178", (-3250, -47750)), ("BP_PropArray216", (-2320, -70110))):
            self.assertEqual(tuple(round(v) for v in floors[name][2][2][:2]), spot)


if __name__ == "__main__":
    unittest.main()
