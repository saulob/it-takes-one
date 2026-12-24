"""B7E4D9: the final run of the Cuckoo Clock (log 068, ITO-6PSXBM, ITO-GP4VYJ). The shipped state machine runs as AngelScript
(as_subset) on the measured course (clock_sprint) against a model of the level's own events; runtime is tested manually.
"""
import math
import unittest
from types import SimpleNamespace as NS

import as_subset as subset
import clock_sprint as course
from test_c7a482 import spline_points
from test_c9e4b7 import MODULE, V, Maths, Named, nothing, run
from test_spaced_out_sidescroller import PAKS, body, original, source, ue_assets

LEVEL = "Nuts/Content/Maps/Clockwork/UpperTower/Clockwork_ClockTowerLastBoss_BP.umap"
GRINDING = "Vino/Movement/Grinding/"
STEPS = subset.enums(source(MODULE))
RULES = ["FlatDistance", "EndingAt", "HasEnded", "EndingTriggerOf", "IsOnRail", "IsGrappling", "RailStart", "EndingAlong", "EndingPoint", "GrapplePoint",
         "RunStepName", "WatchRun", "WatchEnding", "BeginEnding", "ConfirmEnding", "ForgetRun", "TrackRunner", "LaneOf", "RailThrough", "RunnerStep",
         "ChangeRunStep", "TickSprint", "RunLane", "TakeRail", "IsRunSpot", "FindRunSpot", "RecoverRunner", "StartPlacing", "KeepPlacing",
         "NeedsLastResort", "PlaceInEnding", "Recover", "HasFallen", "InRealCutscene", "Detect"]
SPRINT, IDLE = STEPS["EItoClockBossPhase::Sprint"], STEPS["EItoClockBossPhase::Idle"]
RUN, GRIND, GRAVITY = 1300.0, 2400.0, 2940.0


def step(name):
    return STEPS["EItoSprintStep::" + name]


class Path:
    """UHazeSplineComponent on a flat polyline."""

    def __init__(self, points, z):
        self.points, self.z, self.starts = points, z, [0.0]
        for a, b in zip(points, points[1:]):
            self.starts.append(self.starts[-1] + math.dist(a, b))
        self.SplineLength = self.starts[-1]

    def GetLocationAtDistanceAlongSpline(self, along, _=None):
        along = max(0.0, min(self.SplineLength, along))
        i = max(k for k, start in enumerate(self.starts[:-1]) if start <= along)
        a, b = self.points[i], self.points[i + 1]
        share = (along - self.starts[i]) / math.dist(a, b)
        return V(a[0] + (b[0] - a[0]) * share, a[1] + (b[1] - a[1]) * share, self.z)

    def GetDistanceAlongSplineAtWorldLocation(self, spot):
        best = (1e30, 0.0)
        for start, a, b in zip(self.starts, self.points, self.points[1:]):
            length = math.dist(a, b)
            share = max(0.0, min(1.0, ((spot.X - a[0]) * (b[0] - a[0]) + (spot.Y - a[1]) * (b[1] - a[1])) / length ** 2))
            away = math.dist((spot.X, spot.Y), (a[0] + (b[0] - a[0]) * share, a[1] + (b[1] - a[1]) * share))
            best = min(best, (away, start + share * length))
        return best[1]


class World:
    """The level: two lanes, two rails, two ending triggers, the 24 s limit and the sequences. The mod only sees the originals."""

    def __init__(self, human="May", human_ends_at=12.0, fps=60, faults=()):
        self.now, self.start, self.dt, self.faults = 100.0, 100.0, 1.0 / fps, set(faults)
        self.paths = {who: Path(course.LANES[who], course.FLOOR + 400) for who in course.LANES}
        self.rails = {who: Named(f"Grindspline_{who}", Spline=Path(course.RAILS[who], course.RAIL_Z), bGrindingAllowed=True) for who in course.RAILS}
        self.triggers = {who: Named(f"Play{who}EndingTrigger", ActorLocation=V(*course.TRIGGERS[who])) for who in course.TRIGGERS}
        self.fired, self.endings, self.ended, self.restarts, self.chapter = set(), {}, set(), 0, False
        self.notes, self.claims, self.teleports, self.grapples, self.refused_grapples, self.steps = [], [], [], [], 0, []
        self.goal, self.jump, self.blocked = None, False, []
        self.players = {who: self.character(who) for who in ("May", "Cody")}
        self.players["May"].OtherPlayer, self.players["Cody"].OtherPlayer = self.players["Cody"], self.players["May"]
        self.human_ends_at = human_ends_at
        self.solo = NS(Sequence=None, PostedAt=-100.0, FallAt=-100.0, Purpose="", Solo=None, Star=None, SoloAt=-100.0)
        self.state = NS(Phase=IDLE, bRuns=False, RunStartedAt=-1.0, Runner=None, Rail=None, MayEnding=self.triggers["May"], CodyEnding=self.triggers["Cody"],
            MayEndingAt=-1.0, CodyEndingAt=-1.0, bMayEnded=False, bCodyEnded=False, bFinished=False, RunStep=step("Sprinting"), StepAt=-100.0, bRailed=False,
            GrappleAt=-100.0, GrappleTries=0, BestLane=0.0, LaneProgressAt=-100.0, bPlacing=False, bPlacedOnLane=False, PlacedAlong=0.0,
            FailedSpots=subset.Array(), RunFailures=0, LastResorts=0, bHasSafe=False, Safe=V(), RecoveredAt=-100.0, bRecover=False, RecoverWhy="", Recoveries=0,
            Progress="", BridgeAt=-100.0, FreeFall=None, Finale=None, Crusher=NS(IsActorTickEnabled=lambda: False),
            Lanes=subset.Array(NS(SplineComp=self.paths[who], Player=self.players[who]) for who in self.paths), Rails=subset.Array(self.rails.values()))
        self.take(human)
        self.freeze = None

    def character(self, who):
        x, y = course.CHECKPOINTS[who]
        player = Named(who, who=who, cody=who == "Cody", ActorLocation=V(x, y, course.FLOOR), mode="ground", vz=0.0, air=False, sequence=None,
            bIsControlledByCutscene=False, rail=None, along=0.0, target=None)
        player.IsMay = lambda: not player.cody
        player.GetActiveLevelSequenceActor = lambda: player.sequence
        player.GetAttachParentActor = lambda: None
        player.IsAnyCapabilityActive = lambda _: who not in self.fired and not self.chapter
        return player

    def take(self, human):
        """The human controls `human`; the capability runs on it."""
        self.human, self.companion = self.players[human], self.players["Cody" if human == "May" else "May"]
        scope = {
            "Player": self.human, "Now": lambda: self.now, "Game": NS(GetMay=lambda: self.players["May"], GetCody=lambda: self.players["Cody"]),
            "NoteBoss": lambda _, text: self.notes.append(str(text)), "ItoAuthority": NS(Confirm=nothing), "EItoCompanionMode": NS(BossSequence=0),
            "Claim": self.claim, "Stay": lambda _: setattr(self, "goal", None), "IsGrounded": lambda p: p.mode == "ground", "FHitResult": lambda: NS(),
            "UUserGrindComponent": NS(Get=lambda p: NS(HasActiveGrindSpline=lambda: p.mode == "grind", HasTargetGrindSpline=lambda: p.mode == "grapple")),
            "UHazeMovementComponent": NS(Get=lambda p: NS(IsGrounded=lambda: p.mode == "ground", Velocity=V(0, 0, p.vz))),
            "ESplineCoordinateSpace": NS(World=0), "FloorAt": self.floor_at, "HasMargin": self.has_margin, "FloorAhead": self.floor_ahead,
            "ItoRecall": NS(CapsuleBlocked=lambda _, spot, *rest: any(spot.Distance(b) < 60 for b in self.blocked)),
            "ItoCompanionMove": NS(MoveToward=lambda _, why, goal, sprint, arrive: setattr(self, "goal", goal), Jump=lambda *_: setattr(self, "jump", True)),
            "ForceGrappleToDistanceAlongGrindSpline": self.grapple, "PendulumsDone": lambda _: True, "FloorOf": lambda _: None, "Cast": lambda _, thing: thing,
            "FMath": Maths, "int": int, "BossOwner": "ClockBoss"}
        sequence, _ = run("ItoInteractiveSequence.as", "ItoInteractiveSequence", ["Now", "IsPosted", "IsInside", "IsPlayable", "PostSolo", "IsInSolo", "LeavesFree"], {
            "UItoInteractiveState": NS(Get=lambda: self.solo), "Time": NS(GetGameTimeSeconds=lambda: self.now), "ItoSolo": NS(IsSessionActive=lambda: True)})
        self.sequence = sequence
        text = source(MODULE).replace("n\"ClockworkLastBossSprintCapability\"", "\"Sprint\"")
        values = subset.Names("ItoClockBoss", subset.enums(text))
        base = {"System": NS(IsValid=lambda thing: thing is not None), "ItoInteractiveSequence": NS(**sequence), "UItoInteractiveState": NS(Get=lambda: self.solo),
            "ItoLog": NS(PlayerName=lambda p: subset.Text(p.who), Limited=nothing, Location=lambda s: subset.Text(f"({s.X:.0f}, {s.Y:.0f}, {s.Z:.0f})"))}
        self.calls, _ = subset.load(text, RULES, values, {**base, **scope})

    # -- what the script can see of the course

    def lane_floor(self, who, along):
        return any(a <= along <= b for a, b in course.FLOORS[who])

    def lane_at(self, spot):
        for who, path in self.paths.items():
            along = path.GetDistanceAlongSplineAtWorldLocation(spot)
            on = path.GetLocationAtDistanceAlongSpline(along)
            if math.dist((on.X, on.Y), (spot.X, spot.Y)) < 400:
                return who, along
        return None, 0.0

    def floor_under(self, spot):
        who, along = self.lane_at(spot)
        return who is not None and self.lane_floor(who, along)

    def floor_at(self, _, spot, up, down, out):
        if not self.floor_under(spot) or not spot.Z - down <= course.FLOOR <= spot.Z + up:
            return False
        out.X, out.Y, out.Z = spot.X, spot.Y, course.FLOOR
        return True

    def has_margin(self, _, spot):
        who, along = self.lane_at(spot)
        return self.lane_floor(who, along - 120) and self.lane_floor(who, along + 120)

    def floor_ahead(self, walker, goal, distance):
        here, flat = walker.ActorLocation, math.dist((walker.ActorLocation.X, walker.ActorLocation.Y), (goal.X, goal.Y)) or 1.0
        return self.floor_under(V(here.X + (goal.X - here.X) / flat * distance, here.Y + (goal.Y - here.Y) / flat * distance, here.Z))

    def claim(self, state, mode, name, task, objective):
        self.claims.append((str(name), state.bRecover and state.bHasSafe))

    def grapple(self, player, rail, along):
        self.grapples.append((player.who, along, player.mode))
        if "refused grapples" in self.faults and self.refused_grapples < 4:
            self.refused_grapples += 1
            return
        player.mode, player.rail, player.target = "grapple", rail, along

    # -- the level

    def enter(self, player, trigger):
        if trigger in self.fired:
            return
        self.fired.add(trigger)
        sequence = Named(f"EV_Clockwork_UpperClocktower_LastBoss_{trigger}EndingPlatform_{5 if trigger == 'May' else 2}")
        self.endings[trigger] = (self.now, sequence)
        star = self.players[trigger]
        star.mode, star.vz, star.bIsControlledByCutscene = "held", 0.0, True
        for other in self.players.values():
            other.sequence = sequence

    def inside(self, who, spot):
        x, y, z = course.TRIGGERS[who]
        yaw = math.radians(course.TRIGGER_YAW[who])
        across = (spot.X - x) * math.cos(yaw) + (spot.Y - y) * math.sin(yaw)
        along = -(spot.X - x) * math.sin(yaw) + (spot.Y - y) * math.cos(yaw)
        half = course.TRIGGER_HALF[who]
        return abs(across) < half[0] + 40 and abs(along) < half[1] and abs(spot.Z + 90 - z) < half[2] + 90

    def play_sequences(self):
        for who, (at, sequence) in list(self.endings.items()):
            if self.now - at < course.ENDING or who in self.ended:
                continue
            self.ended.add(who)
            star = self.players[who]
            star.bIsControlledByCutscene = False
            star.ActorLocation = V(-167070, star.ActorLocation.Y, course.FLOOR + 520)
            for other in self.players.values():
                if other.sequence is sequence:
                    other.sequence = None
            if len(self.ended) == 2 and not self.chapter:
                self.chapter = True
                ending = Named("CS_ClockWork_UpperTower_EndingRewind_2")
                for other in self.players.values():
                    other.sequence, other.bIsControlledByCutscene = ending, True
        if self.now - self.start > course.LIMIT and not self.chapter:
            self.restarts += 1

    def move(self, player):
        dt = self.dt
        if player.mode == "grapple":
            goal = player.rail.Spline.GetLocationAtDistanceAlongSpline(player.target)
            away = player.ActorLocation.Distance(goal)
            if away < 3000 * dt:
                player.mode, player.along, player.ActorLocation = "grind", player.target, goal
            else:
                player.ActorLocation = player.ActorLocation + (goal - player.ActorLocation) * (3000 * dt / away)
        elif player.mode == "grind":
            before = player.along
            player.along += GRIND * dt
            player.ActorLocation = player.rail.Spline.GetLocationAtDistanceAlongSpline(player.along)
            passes = [who for who in course.TRIGGERS if self.inside(who, player.ActorLocation)]
            if passes and not ("missed trigger" in self.faults and not self.teleports):
                self.enter(player, passes[0])
            elif player.along >= player.rail.Spline.SplineLength:
                player.mode, player.vz = "air", 0.0
            self.assert_forward = player.along > before
        elif player.mode in ("ground", "air"):
            if player is self.companion and self.goal is not None and self.freeze is None:
                flat = self.goal - player.ActorLocation
                size = flat.Size2D()
                if size > 40:
                    player.ActorLocation = player.ActorLocation + V(flat.X, flat.Y) * (RUN * dt / size)
                if player.mode == "ground" and self.jump:
                    player.mode, player.vz, player.air = "air", 1300.0, True
            if player.mode == "ground" and not self.floor_under(player.ActorLocation):
                player.mode, player.vz = "air", 0.0
            if player.mode == "air":
                if player.air and player.vz <= 420:
                    player.air, player.vz = False, 1620.0
                was = player.ActorLocation.Z
                player.vz -= GRAVITY * dt
                player.ActorLocation = player.ActorLocation + V(0, 0, player.vz * dt)
                if was >= course.FLOOR - 1 >= player.ActorLocation.Z - 1 and player.vz < 0 and self.floor_under(player.ActorLocation):
                    player.mode, player.vz = "ground", 0.0
                    player.ActorLocation.Z = course.FLOOR
                for who in course.TRIGGERS:
                    if self.inside(who, player.ActorLocation):
                        self.enter(player, who)
                        break
        self.jump = False if player is self.companion else self.jump

    def recover(self):
        """RecoverInsideClaim of the companion capability: never inside a cutscene or a sequence that is not only the human's."""
        if not self.claims or not self.claims[-1][1] or self.companion.bIsControlledByCutscene:
            return
        if self.companion.sequence is not None and not self.sequence["LeavesFree"](self.companion):
            return
        self.companion.ActorLocation = V(self.state.Safe.X, self.state.Safe.Y, self.state.Safe.Z)
        self.companion.mode, self.companion.vz = ("ground" if self.floor_under(self.companion.ActorLocation) and self.state.Safe.Z < course.FLOOR + 5 else "air"), 0.0
        self.teleports.append((self.now - self.start, self.state.Safe, self.state.bPlacedOnLane))

    def tick(self):
        state = self.state
        self.calls["WatchRun"](state, self.companion)
        phase = self.calls["Detect"](state, self.companion)
        self.goal = None
        state.Phase = phase
        state.bRecover = False
        if phase == SPRINT:
            self.calls["TickSprint"](state, self.companion)
            if not self.steps or self.steps[-1] != state.RunStep:
                self.steps.append(state.RunStep)
        self.recover()
        self.move(self.companion)
        if self.human_ends_at is not None and self.now - self.start >= self.human_ends_at:
            self.enter(self.human, self.human.who)
        self.play_sequences()
        self.now += self.dt

    def play(self, seconds=30.0):
        while self.now - self.start < seconds and not self.restarts:
            self.tick()
            if self.chapter:
                for _ in range(5):
                    self.tick()
                return self
        return self

    def names(self):
        return [next(k for k, v in STEPS.items() if k.startswith("EItoSprintStep::") and v == s).split("::")[1] for s in self.steps]


class RunTests(unittest.TestCase):
    def completes(self, world):
        world.play()
        self.assertTrue(world.chapter, (world.names(), world.notes[-6:], world.teleports))
        self.assertEqual(world.restarts, 0)
        self.assertTrue(world.state.bFinished)
        self.assertEqual(world.fired, {"May", "Cody"})
        return world

    def test_both_characters_complete_it_as_companion_without_any_recovery(self):
        for human in ("May", "Cody"):
            for fps in (30, 60, 144):
                with self.subTest(human=human, fps=fps):
                    world = self.completes(World(human, 12.0, fps))
                    self.assertEqual(world.teleports, [])
                    self.assertEqual(len(world.grapples), 1, "one grapple, no loop")
                    self.assertEqual(world.names()[:4], ["Sprinting", "ApproachingRail", "Grappling", "Grinding"])
                    order = [name for name in world.names() if name in ("Landing", "FinalInteraction", "WaitingForPartner", "Completed")]
                    self.assertEqual(order[0], "Landing")
                    self.assertEqual(len(set(world.names())), len(world.names()), "no step is ever repeated")

    def test_the_companion_runs_only_its_own_lane_and_rail(self):
        for human, other in (("May", "Cody"), ("Cody", "May")):
            world = self.completes(World(human))
            self.assertEqual({who for who, _, _ in world.grapples}, {other})
            self.assertIs(world.state.Rail, world.rails[other])

    def test_the_grapple_waits_for_the_rail_and_lands_before_the_trigger(self):
        world = self.completes(World())
        _, along, mode = world.grapples[0]
        rail = world.rails["Cody"].Spline
        self.assertEqual(mode, "ground")
        self.assertLess(along, rail.GetDistanceAlongSplineAtWorldLocation(V(*course.TRIGGERS["Cody"])) - 1000)

    def test_human_first_and_companion_first(self):
        early = self.completes(World("May", 8.0))
        self.assertLess(early.endings["May"][0], early.endings["Cody"][0])
        late = World("May", 18.5)
        while late.now - late.start < 18.0:
            late.tick()
        self.assertEqual(late.names()[-3:], ["Landing", "FinalInteraction", "WaitingForPartner"])
        self.assertEqual(late.ended, {"Cody"})
        waiting = late.players["Cody"].ActorLocation
        self.assertEqual(late.state.RunStep, step("WaitingForPartner"))
        self.assertIsNone(late.goal, "a character that arrived is never walked away again")
        self.completes(late)
        self.assertEqual(waiting.Distance(late.players["Cody"].ActorLocation), 0.0)

    def test_without_the_human_the_chapter_never_completes(self):
        world = World("May", None).play()
        self.assertFalse(world.chapter)
        self.assertEqual(world.state.LastResorts, 0, "the companion's place is given only once the human did its own part")
        self.assertEqual(world.restarts, 1, "the game's own time limit stays")


class RecoveryTests(unittest.TestCase):
    completes = RunTests.completes

    def test_refused_grapples_are_bounded_and_recovered_on_the_lane(self):
        world = self.completes(World("Cody", 12.0, faults=["refused grapples"]))
        times = len(world.grapples)
        self.assertLessEqual(times, 6)

    def test_a_missed_trigger_is_noticed_and_run_again(self):
        world = self.completes(World("May", 12.0, faults=["missed trigger"]))
        self.assertIn("RailExit", world.names())
        self.assertGreaterEqual(len(world.teleports), 1)

    def test_ito_gp4vyj_a_companion_beyond_its_trigger_comes_back(self):
        world = World("May", 9.0)
        world.companion.ActorLocation, world.companion.mode = V(-166675, -415024, course.FLOOR - 400), "air"
        self.completes(world)
        self.assertTrue(world.teleports)
        entry = world.paths["Cody"].GetDistanceAlongSplineAtWorldLocation(V(*course.RAILS["Cody"][0], 0))
        for _, spot, on_lane in world.teleports:
            if on_lane:
                who, along = world.lane_at(spot)
                self.assertEqual(who, "Cody")
                self.assertLessEqual(along, entry)
                self.assertTrue(world.has_margin(None, spot))

    def test_ito_6psxbm_an_arrived_cody_keeps_its_place_through_a_switch(self):
        world = World("Cody", 6.0)
        world.players["May"].ActorLocation, world.players["May"].mode, world.freeze = V(-156693, -392000, course.FLOOR), "ground", True
        while not world.state.bCodyEnded:
            world.tick()
        self.assertIn("Cody", world.ended)
        place = world.players["Cody"].ActorLocation
        world.take("May")
        world.human_ends_at, world.freeze = world.now - world.start + 3.0, None
        self.completes(world)
        self.assertEqual(place.Distance(world.players["Cody"].ActorLocation), 0.0)
        self.assertNotIn("Cody", {who for who, _, _ in world.grapples})

    def test_a_stuck_companion_is_put_into_its_own_trigger_only_after_the_human(self):
        world = World("May", 12.0)
        world.freeze = True
        self.completes(world)
        last = [t for t in world.teleports if not t[2]]
        self.assertTrue(last)
        self.assertGreater(last[0][0], 12.0)
        self.assertTrue(world.inside("Cody", last[0][1]))
        self.assertGreaterEqual(world.state.LastResorts, 1)

    def test_the_last_resort_meets_the_time_limit_for_a_late_human(self):
        world = World("Cody", 18.0)
        world.freeze = True
        self.completes(world)

    def test_failed_and_blocked_spots_are_not_used(self):
        world = World("May", None)
        path = world.paths["Cody"]
        state, companion = world.state, world.companion
        world.calls["TrackRunner"](state, companion)
        state.BestLane = 5400.0
        spot = V()
        first = world.calls["FindRunSpot"](state, companion, path, 13500.0, spot)
        self.assertGreater(first, 6100.0, "past the gap")
        state.FailedSpots.Add(V(spot.X, spot.Y, spot.Z))
        second = world.calls["FindRunSpot"](state, companion, path, 13500.0, V())
        self.assertGreater(second, first)
        at = path.GetLocationAtDistanceAlongSpline(second)
        world.blocked.append(V(at.X, at.Y, course.FLOOR))
        self.assertGreater(world.calls["FindRunSpot"](state, companion, path, 13500.0, V()), second)
        state.BestLane = 1e6
        self.assertLessEqual(world.calls["FindRunSpot"](state, companion, path, 12700.0, V()), 12700.0)

    def test_ground_contact_lost_on_the_rail_never_restarts_the_run(self):
        world = World("May", None)
        while world.companion.mode != "grind":
            world.tick()
        world.tick()
        self.assertTrue(world.state.bRailed)
        seen = set()
        while "Cody" not in world.fired:
            world.tick()
            seen.add(world.state.RunStep)
        self.assertTrue(seen <= {step("Grinding"), step("RailExit"), step("Landing")}, seen)


class LifecycleTests(unittest.TestCase):
    def test_the_partners_ending_does_not_stop_the_run(self):
        world = World("May", 3.0)
        while not world.endings:
            world.tick()
        before = world.companion.ActorLocation
        for _ in range(30):
            world.tick()
            self.assertEqual(world.state.Phase, SPRINT)
        self.assertGreater(before.Distance(world.companion.ActorLocation), 300)
        self.assertTrue(world.sequence["LeavesFree"](world.companion))
        self.assertFalse(world.sequence["LeavesFree"](world.human))

    def test_a_restart_forgets_the_run(self):
        world = World("May", 5.0)
        while not world.state.bMayEnded:
            world.tick()
        landing = Named("CS_Clockwork_UpperClocktower_LastBoss_LandAfterExplosion_2")
        for player in world.players.values():
            player.sequence, player.bIsControlledByCutscene = landing, True
        world.tick()
        self.assertEqual((world.state.bMayEnded, world.state.MayEndingAt, world.state.Phase, world.state.Runner), (False, -1.0, IDLE, None))

    def test_unload_and_loading_screens_forget_it_too(self):
        tick = body(source(MODULE), "void TickActive(")
        guard = tick[:tick.index("WatchCrossing(State);")]
        self.assertIn("Game::IsInLoadingScreen() || !RoomLoaded(State)", guard)
        self.assertIn("ForgetRun(State);", guard)
        self.assertIn("ForgetRun(State);", body(source(MODULE), "void ForgetRoom("))

    def test_outside_a_solo_session_nothing_is_posted(self):
        state = NS(Solo=None, Star=None, SoloAt=-100.0)
        calls, _ = run("ItoInteractiveSequence.as", "ItoInteractiveSequence", ["Now", "PostSolo"], {"UItoInteractiveState": NS(Get=lambda: state),
            "Time": NS(GetGameTimeSeconds=lambda: 1.0), "ItoSolo": NS(IsSessionActive=lambda: False)})
        calls["PostSolo"](object(), object())
        self.assertIsNone(state.Solo)
        self.assertIn("!ItoSolo::IsHuman(Player)", body(source(MODULE), "EHazeNetworkActivation ShouldActivate("))

    def test_switching_stays_refused_and_the_humans_view_stays_whole(self):
        self.assertNotIn("LeavesFree", source("ItoControl.as"))
        view = body(source("ItoSoloViewCapability.as"), "bool IsInCutscene(")
        self.assertLess(view.index("LeavesFree(Player)"), view.index("bIsControlledByCutscene"))

    def test_the_mod_never_completes_the_chapter_itself(self):
        code = source(MODULE)
        for forbidden in ("ActivateProgressPoint", "RestartFromLatestSave", "PlayLevelSequence", "Couple1Interacted", "Couple2Interacted", "OnPlayerEnter.Broadcast",
                          "ActorBeginOverlap", "EnterTrigger", "SkipSequence", "InteractedWithCouple"):
            self.assertNotIn(forbidden, code)

    def test_the_report_shows_the_run(self):
        text = body(source(MODULE), "FString DescribeRun(")
        for part in ("RunStepName(State.RunStep)", "rail entry", "ending May", "State.RunFailures", "chapter ending"):
            self.assertIn(part, text)


class OriginalTests(unittest.TestCase):
    def test_the_grapple_and_grind_states_come_from_the_originals(self):
        user = original(GRINDING + "UserGrindComponent.as")
        self.assertIn("bool HasTargetGrindSpline() const", user)
        self.assertIn("ResetTargetGrindSpline();", body(user, "void StartGrinding(FGrindSplineData GrindSplineData"))
        self.assertIn("if (GrindComp.HasActiveGrindSpline())", original(GRINDING + "GrindStatics.as"))

    def test_the_measured_course_is_the_levels(self):
        if not PAKS.is_dir():
            self.skipTest("game paks not installed")
        package = ue_assets.Package(*ue_assets.read_asset(sorted(PAKS.glob("*.pak")), LEVEL))
        index = {package.path(i).split("PersistentLevel.")[-1]: i for i in range(1, len(package.exports) + 1)}
        rails = {"May": "Grindspline_1", "Cody": "Grindspline_2"}
        for who, name in rails.items():
            values = package.values(index[name + ".Spline"])
            x, y, z = values["RelativeLocation"]
            yaw = math.radians(values["RelativeRotation"][1])
            points = [p["OutVal"] for p in spline_points(package, values["SplineCurves"]["Position"]["Points"])]
            for (px, py, _), (mx, my) in zip(points, course.RAILS[who], strict=True):
                self.assertLess(math.dist((x + px * math.cos(yaw) - py * math.sin(yaw), y + px * math.sin(yaw) + py * math.cos(yaw)), (mx, my)), 2.0)
            brush = package.values(index[f"Play{who}EndingTrigger.BrushComponent0"])
            self.assertEqual(tuple(brush["RelativeLocation"]), course.TRIGGERS[who])


if __name__ == "__main__":
    unittest.main()
