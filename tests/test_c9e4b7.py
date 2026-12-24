"""C9E4B7: the Cuckoo Clock's final boss and the companion's follow speed (log 066, ITO-SYCRH4, ITO-ADU9RU, ITO-6NSQKJ,
ITO-Q5SDZF). The shipped rules run as AngelScript (as_subset) inside small models of each phase; runtime is tested manually.
"""
import math
import re
import unittest
from types import SimpleNamespace as NS

import as_subset as subset
from test_spaced_out_sidescroller import added, body, diff_of, original, patched, source

MODULE = "ItoClockBoss.as"
EVENTS = "Cake/LevelSpecific/Clockwork/Actors/LastBoss/Events/"
FIRST = EVENTS + "ExplosionEvent/ClockworkLastBossFirstExplosionActor.as"
SECOND = EVENTS + "ExplosionEvent/ClockworkLastBossSecondExplosionActor.as"
PACE = EVENTS + "ExplosionEvent/ClockworkLastBossMayExplosionCapability.as"
BOMB = EVENTS + "RecordCrusherEvent/ClockworkLastBossRecordBomb.as"
PLAYER = "Vino/Characters/PlayerCharacter.as"
ACTIONS = {"ETimeControlPlayerAction::Nothing": 0, "ETimeControlPlayerAction::ReverseTime": 1, "ETimeControlPlayerAction::ProgressTime": 2}
PHASES = {"EClockworkPendulumPhase::None": 0, "EClockworkPendulumPhase::DestroyOuterRing": 1, "EClockworkPendulumPhase::DestroyInnerRing": 2}
NOTHING, REVERSE, PROGRESS = 0, 1, 2
V = subset.Vector


class Maths:
    Max, Min, Abs = staticmethod(max), staticmethod(min), staticmethod(abs)
    FloorToInt, CeilToInt = staticmethod(math.floor), staticmethod(math.ceil)

    @staticmethod
    def Clamp(value, low, high):
        return max(low, min(high, value))

    @staticmethod
    def Lerp(a, b, alpha):
        return a + (b - a) * alpha

    @staticmethod
    def FInterpTo(current, target, dt, speed):
        return current + (target - current) * min(1.0, dt * speed)


class Named:
    def __init__(self, name, **fields):
        self.Name = NS(ToString=lambda: subset.Text(name))
        self.__dict__.update(fields)


def nothing(*_):
    return None


def run(file, own, names, scope=None, extra=None):
    text = source(file)
    values = subset.Names(own, {**subset.enums(text), **ACTIONS, **PHASES, **(extra or {})})
    base = {"FMath": Maths, "System": NS(IsValid=lambda thing: thing is not None), "BIG_NUMBER": 1e30, "ItoLog": NS(
        PlayerName=lambda player: "Cody" if player is not None and getattr(player, "cody", False) else "May", Info=nothing, Limited=nothing,
        Location=lambda spot: "spot")}
    return subset.load(text, names, values, {**base, **(scope or {})})


def constant(file, name):
    return float(re.search(r"const (?:float|int) " + name + r" = (-?[\d.]+)f?;", source(file)).group(1))


# --- Adaptive companion speed ------------------------------------------------------------------------------------------

class Follow:
    """The companion walks a straight line after the human with the production factor and hysteresis."""

    def __init__(self, human_speed, near=350.0, start=350.0, human_sprints=False):
        self.calls, _ = run("ItoCompanionMove.as", "ItoCompanionMove", ["FollowFactor"])
        self.near, self.human_speed = near, human_speed
        self.human, self.own, self.factor, self.walking = start, 0.0, 1.0, False
        self.sprint_at = constant("ItoCompanionCapability.as", "SprintDistance")
        self.walk, self.sprint = 800.0, 1300.0
        self.peak = self.worst = 0.0
        self.overtakes = 0

    def step(self, moving, dt=1 / 60):
        self.human += self.human_speed * dt if moving else 0.0
        gap = self.human - self.own
        self.walking = gap > self.near if not self.walking else gap > self.near * 0.6
        if self.walking:
            sprints = gap > self.sprint_at or (gap > self.near and moving and self.human_speed > self.walk * 1.35)
            base = self.sprint if sprints else self.walk
            wanted = self.calls["FollowFactor"](gap, self.near, self.sprint_at, self.human_speed if moving else 0.0, base)
            self.factor = Maths.FInterpTo(self.factor, wanted, dt, 3.0)
            self.own += base * self.factor * dt
            self.peak = max(self.peak, base * self.factor)
        self.overtakes += self.own > self.human
        self.worst = max(self.worst, gap)
        return self.human - self.own


class SpeedTests(unittest.TestCase):
    def factor(self, *args):
        return run("ItoCompanionMove.as", "ItoCompanionMove", ["FollowFactor"])[0]["FollowFactor"](*args)

    def test_a_quarter_faster_once_left_behind_and_normal_beside_the_human(self):
        self.assertEqual(self.factor(300.0, 350.0, 1100.0, 0.0, 800.0), 1.0)
        self.assertAlmostEqual(self.factor(700.0, 350.0, 1100.0, 0.0, 800.0), 1.25)

    def test_the_factor_grows_with_the_gap_and_is_bounded(self):
        factors = [self.factor(d, 350.0, 1100.0, 0.0, 1300.0) for d in range(0, 6000, 50)]
        self.assertEqual(factors, sorted(factors))
        self.assertAlmostEqual(factors[-1], constant("ItoCompanionMove.as", "CatchUpFactor"))
        self.assertEqual(self.factor(5000.0, 350.0, 1100.0, 99999.0, 800.0), constant("ItoCompanionMove.as", "FactorLimit"))

    def test_it_keeps_up_at_every_human_speed_without_overtaking(self):
        for speed in (800.0, 1300.0, 1600.0, 2600.0):
            follow = Follow(speed)
            for _ in range(60 * 30):
                gap = follow.step(True)
            self.assertLess(gap, 1700.0, speed)
            self.assertEqual(follow.overtakes, 0, speed)
            for _ in range(60 * 8):
                gap = follow.step(False)
            self.assertEqual(follow.overtakes, 0, speed)
            self.assertLess(gap, 350.0, speed)

    def test_a_far_companion_catches_up_sooner_than_at_the_original_speed(self):
        follow, plain, seconds = Follow(800.0, start=2500.0), 2500.0, 0.0
        while follow.step(True) > 400.0 and seconds < 60.0:
            plain -= ((1300.0 if plain > follow.sprint_at else 800.0) - 800.0) / 60
            seconds += 1 / 60
        self.assertLess(seconds, 7.0)
        self.assertGreater(plain, 1000.0, "the original walk never closes the last stretch")

    def test_only_the_follow_is_faster(self):
        text = source("ItoCompanionMove.as")
        self.assertIn("float SpeedFactor = 1.f, float Remaining = -1.f)", text)
        speed = body(source("ItoCompanionCapability.as"), "float SpeedFor(")
        self.assertIn("!ItoCastleChase::IsActive()", speed)
        self.assertIn("ItoCompanionMove::NormalFactor", speed)
        self.assertNotIn("FollowFactor", source(MODULE))
        self.assertIn("ClearSpeedLayer();", body(text, "void OnDeactivated("))

    def test_the_stick_eases_by_the_distance_to_the_human_not_to_the_next_path_point(self):
        tick = body(source("ItoCompanionMove.as"), "void TickActive(")
        self.assertIn("State.Remaining", tick)
        self.assertIn("SpeedFor(Distance, Near, bSprint, DeltaTime), Distance);", source("ItoCompanionCapability.as"))


# --- Temporary platforms -----------------------------------------------------------------------------------------------

class PlatformTests(unittest.TestCase):
    def wait(self, mine, theirs, destination, edge=True, steps=1, dt=0.5):
        movement = NS(IsGrounded=lambda: True, DownHit=NS(Actor=mine))
        log = {"released": [], "watched": 0}

        def watched(*_):
            log["watched"] += 1
        calls, names = run("ItoCompanionCapability.as", "ItoCompanion", ["WaitsForPlatform"], {
            "Player": NS(ActorLocation=V(), MovementWorldUp=V(0, 0, 1)), "UHazeMovementComponent": NS(Get=lambda _: movement), "PlatformWait": 0.0,
            "StuckTime": 1.0, "FollowOwner": "Follow", "SetFollowMode": nothing, "WatchProgress": watched, "IsEdgeAhead": lambda _: edge,
            "Math": NS(ConstrainVectorToPlane=lambda o, _: NS(Size=o.Size2D)), "ItoAssist": NS(NoteActivity=nothing),
            "ItoCompanionMove": NS(Release=lambda _, why: log["released"].append(str(why))),
            "ItoCompanionTrail": NS(IsStillMoving=lambda floor: floor is not None and floor.moving)})
        for _ in range(steps):
            waits = calls["WaitsForPlatform"](None, destination, theirs, 1, dt)
        return waits, log

    def test_it_waits_for_the_next_platform_and_goes_on_once_it_stopped(self):
        mine, theirs = Named("Platform2", moving=False), Named("Platform3", moving=True)
        waits, log = self.wait(mine, theirs, V(600, 0, 0))
        self.assertTrue(waits)
        self.assertIn("waiting for Platform3", log["released"][0])
        theirs.moving = False
        self.assertFalse(self.wait(mine, theirs, V(600, 0, 0))[0])

    def test_it_rides_its_own_platform_until_it_stops(self):
        waits, log = self.wait(Named("Platform2", moving=True), Named("Platform3", moving=False), V(600, 0, 0))
        self.assertTrue(waits)
        self.assertIn("riding Platform2", log["released"][0])

    def test_log_066_step_of_284_uu_is_waited_for_then_handed_to_the_recovery(self):
        mine, theirs = Named("RoomBuilderBlock17", moving=False), Named("MovingPlatform3", moving=False)
        waits, log = self.wait(mine, theirs, V(300, 0, 284), steps=4)
        self.assertTrue(waits)
        self.assertEqual(log["watched"], 0)
        _, log = self.wait(mine, theirs, V(300, 0, 284), steps=12)
        self.assertGreater(log["watched"], 0, "the bounded wait hands over to the automatic regroup")
        self.assertFalse(self.wait(mine, theirs, V(300, 0, 244))[0], "a reachable step is jumped")

    def test_stale_points_and_removed_platforms_are_refused(self):
        text = source("ItoCompanionCapability.as")
        self.assertIn("!IsTakenAway(Floor)", body(text, "bool IsUsableFloor("))
        self.assertIn("Point.Part.WorldTransform.TransformPosition(Point.OnPart)", body(text, "void Update(FItoTrailPoint& Point)"))
        self.assertIn("bShouldLerpToRemoveActor", body(text, "bool IsTakenAway("))


# --- Interactive sequence and switching --------------------------------------------------------------------------------

class SequenceWorld:
    def __init__(self):
        self.now = 10.0
        self.explosion = Named("DS_Clockwork_UpperClocktower_LastBoss_Explosion_2")
        self.cody, self.may = self.character(True), self.character(False)
        self.cody.OtherPlayer, self.may.OtherPlayer = self.may, self.cody
        self.state = NS(Sequence=None, PostedAt=-100.0, FallAt=-100.0, Purpose="")
        state_class = NS(Get=lambda: self.state)
        self.rules, names = run("ItoInteractiveSequence.as", "ItoInteractiveSequence",
            ["Now", "IsPosted", "IsInside", "IsPlayable", "FramesBoth", "PostPlayable", "PostScriptedFall", "IsScriptedFall"], {
                "UItoInteractiveState": state_class, "Time": NS(GetGameTimeSeconds=lambda: self.now), "ItoSolo": NS(IsSessionActive=lambda: True),
                "Game": NS(GetMay=lambda: self.may, GetCody=lambda: self.cody)})
        control = NS(bSwitchPending=False, LastSwitch=-100.0)
        self.control, _ = run("ItoControl.as", "ItoControl", ["SwitchRefusal"], {
            "ItoContext": NS(CarriedByPlatform=lambda _: False), "UItoControlState": NS(Get=lambda: control), "Now": lambda: self.now,
            "Game": NS(IsInLoadingScreen=lambda: False), "Gameplay": NS(IsGamePaused=lambda: False), "ItoInteractiveSequence": NS(**self.rules),
            "IsPlayerDead": lambda player: player.dead, "ItoChaseRestart": NS(Pending=lambda: False), "ItoAttic": NS(SwitchRefusal=lambda _: subset.Text("")), "ItoAssist": NS(CurrentFamily=lambda: subset.Text(""), IsBusy=lambda: False,
            Describe=lambda: subset.Text(""))})

    def character(self, cody):
        player = NS(cody=cody, sequence=None, bIsControlledByCutscene=False, dead=False, HasControl=lambda: True)
        player.GetActiveLevelSequenceActor = lambda: player.sequence
        return player

    def hold(self, player, sequence):
        player.sequence, player.bIsControlledByCutscene = sequence, sequence is not None

    def refusal(self, player):
        return str(self.control["SwitchRefusal"](player))


class SwitchTests(unittest.TestCase):
    def test_ito_q5sdzf_switching_works_while_cody_scrubs_the_explosion(self):
        world = SequenceWorld()
        world.hold(world.cody, world.explosion)
        self.assertEqual(world.refusal(world.cody), "a cutscene controls the players", "log 066 before the explosion announced itself")
        world.rules["PostPlayable"](world.explosion, "Cody rebuilds")
        self.assertEqual(world.refusal(world.cody), "")
        self.assertEqual(world.refusal(world.may), "")

    def test_real_cutscenes_stay_protected(self):
        world = SequenceWorld()
        world.rules["PostPlayable"](world.explosion, "Cody rebuilds")
        cinematic = Named("CS_UpperTower_Ending")
        world.hold(world.cody, world.explosion)
        world.hold(world.may, cinematic)
        self.assertEqual(world.refusal(world.cody), "a cutscene controls the players")
        world.hold(world.cody, cinematic)
        self.assertEqual(world.refusal(world.cody), "a cutscene controls the players")

    def test_the_permission_lapses_with_the_sequence(self):
        world = SequenceWorld()
        world.hold(world.cody, world.explosion)
        world.rules["PostPlayable"](world.explosion, "Cody rebuilds")
        world.now += 1.0
        self.assertEqual(world.refusal(world.cody), "a cutscene controls the players")

    def test_death_still_refuses_and_both_inside_is_playable(self):
        world = SequenceWorld()
        world.hold(world.cody, world.explosion)
        world.hold(world.may, world.explosion)
        world.rules["PostPlayable"](world.explosion, "the final push")
        self.assertEqual(world.refusal(world.may), "")
        self.assertTrue(world.rules["FramesBoth"]())
        world.may.dead = True
        self.assertEqual(world.refusal(world.cody), "a character is dead or respawning")

    def test_the_scripted_free_fall_is_no_void(self):
        world = SequenceWorld()
        self.assertFalse(world.rules["IsScriptedFall"]())
        world.rules["PostScriptedFall"]()
        self.assertTrue(world.rules["IsScriptedFall"]())
        world.now += 1.0
        self.assertFalse(world.rules["IsScriptedFall"]())
        guard = body(source("ItoGravity.as"), "bool IsInVoid(")
        self.assertLess(guard.index("ItoInteractiveSequence::IsScriptedFall()"), guard.index("LineTraceSingle"))
        self.assertIn("ItoInteractiveSequence::PostScriptedFall();", body(source(MODULE), "void TickActive("))

    def test_both_explosion_actors_announce_only_the_sequence_cody_is_in(self):
        for rel in (FIRST, SECOND):
            code = added(rel)
            self.assertIn("bScrubEnabled && ItoSolo::IsSessionActive() && Game::GetCody().GetActiveLevelSequenceActor() == ExplosionSeq", code)
            self.assertIn("ItoInteractiveSequence::PostPlayable(ExplosionSeq,", code)


# --- The explosion (the route itself is covered by test_d8b4f1) ---------------------------------------------------------

class CrossingTests(unittest.TestCase):
    def test_a_switch_gives_time_back(self):
        release = body(source(MODULE), "void ReleaseParts(")
        self.assertIn("State.Explosion.TimeComp.ForcedPlayerAction = ETimeControlPlayerAction::Nothing;", release)
        self.assertIn("EndPhase(State,", body(source(MODULE), "void OnDeactivated("))
        self.assertIn("ReleaseParts(State, Why);", body(source(MODULE), "void EndPhase("))

    def test_the_last_landing_stays_with_the_original_event(self):
        for forbidden in ("LandedOnDebrisEvent", "PlayerLandedOnDebris", "SequencePlayer", "ManuallySetPointInTime", "SetPointInTime("):
            self.assertNotIn(forbidden, source(MODULE))

    def test_companion_may_moves_at_the_pace_of_a_pushed_stick(self):
        code = added(PACE)
        self.assertIn('ItoSolo::IsCompanion(Player) && ItoCompanionMove::IsMoving("ClockBoss")', code)
        self.assertIn("ModifyActorTimeDilation(Player, 0.5f, this, false);", code)
        self.assertNotIn("MoveToward", code)


# --- Rewind Smasher clocks ---------------------------------------------------------------------------------------------

class Arena:
    """Four clocks around the centre; a bomb locks where its runner stands and marks the clock it covers."""
    RADIUS, RUN, SPEED = 450.0, 2.0, 1300.0

    def __init__(self, spots=((1500, 0), (0, 1500), (-1500, 0), (0, -1500))):
        self.faces = subset.Array(Named(f"ClockFace_{i}", bClockIsDestroyed=False, DestroyClockCollision=NS(WorldLocation=V(*s)))
                                  for i, s in enumerate(spots))
        self.human = Named("Cody", cody=True, ActorLocation=V(), ActorVelocity=V())
        self.companion = Named("May", cody=False, ActorLocation=V(100, 0), ActorVelocity=V())
        self.human.OtherPlayer, self.companion.OtherPlayer = self.companion, self.human
        self.confirmed = []
        self.state = NS(Crusher=NS(ClockFaceArray=self.faces), Clock=None, FailedClocks=subset.Array(), Marked=0, Bombs=subset.Array())
        self.calls, _ = run(MODULE, "ItoClockBoss", ["FlatDistance", "ClockSpot", "ClocksLeft", "HumanClock", "ChooseClock", "StartLoop", "NoteMarked", "UnderBomb"], {
            "Player": self.human, "NoteBoss": nothing, "ActorName": lambda a: "none" if a is None else str(a.Name.ToString()),
            "ItoAuthority": NS(Confirm=lambda text: self.confirmed.append(str(text)))})

    def loop(self, human_clock, companion_slow=1.0):
        """One loop: both run, both bombs lock and smash, then the rewind puts both back."""
        start = self.human.ActorLocation, self.companion.ActorLocation
        self.calls["StartLoop"](self.state)
        chosen = set()
        for _ in range(int(self.RUN * 30)):
            for runner, face, speed in ((self.human, human_clock, self.SPEED), (self.companion, self.state.Clock, self.SPEED * companion_slow)):
                if face is None:
                    runner.ActorVelocity = V()
                    continue
                way = face.DestroyClockCollision.WorldLocation - runner.ActorLocation
                step = min(way.Size2D(), speed / 30)
                runner.ActorVelocity = way.GetSafeNormal2D() * (speed if step > 1 else 0.0)
                runner.ActorLocation = runner.ActorLocation + way.GetSafeNormal2D() * step
            self.calls["ChooseClock"](self.state, self.companion)
            chosen.add(self.state.Clock)
        for runner in (self.human, self.companion):
            for face in self.faces:
                if (face.DestroyClockCollision.WorldLocation - runner.ActorLocation).Size2D() < self.RADIUS:
                    face.bClockIsDestroyed = True
        self.calls["NoteMarked"](self.state, self.calls["ClocksLeft"](self.state))
        self.human.ActorLocation, self.companion.ActorLocation = start
        return chosen


class SmasherTests(unittest.TestCase):
    def test_ito_6nsqkj_the_companion_marks_its_own_clocks_and_leaves_the_last_to_the_human(self):
        arena = Arena()
        loops = 0
        while arena.calls["ClocksLeft"](arena.state) and loops < 8:
            mine = next(face for face in arena.faces if not face.bClockIsDestroyed)
            left = arena.calls["ClocksLeft"](arena.state)
            chosen = arena.loop(mine)
            loops += 1
            self.assertLessEqual(left - arena.calls["ClocksLeft"](arena.state), 2, "never more than one clock a character")
            if left > 1:
                self.assertIsNot(list(chosen - {None})[-1], mine)
        self.assertEqual(arena.calls["ClocksLeft"](arena.state), 0)
        self.assertLessEqual(loops, 3)
        self.assertEqual(len(arena.confirmed), arena.state.Marked)
        self.assertGreaterEqual(arena.state.Marked, 1)

    def test_the_last_clock_is_the_humans(self):
        arena = Arena()
        for face in arena.faces[1:]:
            face.bClockIsDestroyed = True
        self.assertEqual(arena.loop(None), {None})
        self.assertEqual((arena.calls["ClocksLeft"](arena.state), arena.confirmed), (1, []))

    def test_it_changes_to_another_clock_when_the_human_takes_its_own(self):
        arena = Arena()
        arena.human.ActorLocation = V(0, 1000)
        arena.companion.ActorLocation = V(1000, 0)
        arena.calls["ChooseClock"](arena.state, arena.companion)
        self.assertIs(arena.state.Clock, arena.faces[0])
        arena.human.ActorLocation = V(1300, 0)
        arena.calls["ChooseClock"](arena.state, arena.companion)
        self.assertIsNot(arena.state.Clock, arena.faces[0])

    def test_a_clock_it_could_not_mark_is_not_confirmed_and_another_is_preferred(self):
        arena = Arena()
        arena.human.ActorLocation = V(-1500, 0)
        arena.loop(arena.faces[2], companion_slow=0.1)
        failed = arena.state.Clock
        self.assertFalse(failed.bClockIsDestroyed)
        self.assertEqual(arena.confirmed, [])
        arena.calls["StartLoop"](arena.state)
        arena.calls["ChooseClock"](arena.state, arena.companion)
        self.assertIsNot(arena.state.Clock, failed)

    def test_it_leaves_the_shadow_of_a_locked_smasher(self):
        arena = Arena()
        bomb = NS(ActorLocation=V(), CapsuleCollision=NS(ScaledCapsuleRadius=400.0), following=True, left=1.4)
        bomb.ItoIsFollowing, bomb.ItoTimeToSmash = lambda: bomb.following, lambda: bomb.left
        arena.state.Bombs.Add(bomb)
        under = arena.calls["UnderBomb"]
        escape = constant(MODULE, "EscapeTime")
        self.assertFalse(under(arena.state, V(300, 0), 140.0, escape), "its own following bomb is led, not fled")
        bomb.following = False
        self.assertTrue(under(arena.state, V(300, 0), 140.0, escape))
        self.assertFalse(under(arena.state, V(700, 0), 140.0, escape))
        bomb.left = -1.0
        self.assertFalse(under(arena.state, V(300, 0), 140.0, escape))

    def test_no_clock_is_destroyed_by_the_module(self):
        for forbidden in ("NetDestroyClockFace", "bClockIsDestroyed = ", "DestroyedClockFaces", "ClockFaceDestroyed", "StopCrusherGameplay", "OverlapCheck"):
            self.assertNotIn(forbidden, source(MODULE))
        self.assertNotIn("NetDestroyClockFace", added(BOMB))


# --- Pendulums ---------------------------------------------------------------------------------------------------------

class PendulumTests(unittest.TestCase):
    def setUp(self):
        self.calls, _ = run(MODULE, "ItoClockBoss", ["FlatDistance", "LaneHalfWidth", "InLane", "IsFalling", "NextRing", "PendulumsDone", "PendulumCost"])

        def pendulum(index, y):
            box = NS(ScaledBoxExtent=V(400, 150, 900), ForwardVector=V(1, 0, 0), RightVector=V(0, 1, 0), UpVector=V(0, 0, 1))
            one = NS(PendulumIndex=index, ActorLocation=V(0, y), ActorRightVector=V(0, 1, 0), BoxCollision=box, playing=False)
            one.SwingPendulumTimeline = NS(IsPlaying=lambda: one.playing)
            return one
        self.pendulums = subset.Array(pendulum(i, -1000 + 500 * i) for i in range(5))
        self.smashers = subset.Array(NS(ActorLocation=V(x, y), bShouldTickTimer=False) for x in (-1000, 0, 1000) for y in (-1000, 0, 1000))
        swing = NS(Phase=0, PendulumNumbers=subset.Array([1, 3]))
        self.event = NS(bEventIsActive=True, PendulumArray=self.pendulums, Sequence=NS(Sequence=subset.Array([swing, swing])), PendulumSequenceIndex=0,
            SmasherArray=self.smashers, bSmashTimerActive=False, bSmasherReadyToSpawn=False, SmashAmount=0)
        self.state = NS(Pendulums=self.event, Smashers=self.smashers)
        self.human, self.companion = NS(ActorLocation=V(0, 900)), NS(ActorLocation=V(0, -500))

    def best(self):
        spots = [V(x, y) for x in range(-1000, 1001, 250) for y in range(-1000, 1001, 250)]
        return min(spots, key=lambda spot: self.calls["PendulumCost"](self.state, spot, self.companion, self.human))

    def test_the_chosen_tile_is_out_of_every_playing_lane(self):
        self.pendulums[1].playing = self.pendulums[3].playing = True
        spot = self.best()
        for one in (self.pendulums[1], self.pendulums[3]):
            self.assertFalse(self.calls["InLane"](one, spot, 100.0))

    def test_it_leaves_the_tiles_a_smasher_falls_on_and_the_next_ring(self):
        self.smashers[4].bShouldTickTimer = True
        spot = self.best()
        self.assertGreater((spot - self.smashers[4].ActorLocation).Size2D(), 699.0)
        self.smashers[4].bShouldTickTimer = False
        self.event.bSmashTimerActive, self.event.SmashAmount = True, 8
        spot = self.best()
        self.assertGreaterEqual(min((spot - s.ActorLocation).Size2D() for s in self.smashers[:8]), 300.0)

    def test_it_keeps_away_from_the_human(self):
        self.companion.ActorLocation = self.human.ActorLocation
        self.assertGreater((self.best() - self.human.ActorLocation).Size2D(), constant(MODULE, "HumanSpace"))

    def test_the_phase_ends_only_after_the_last_smasher_landed(self):
        self.assertFalse(self.calls["PendulumsDone"](self.state))
        self.event.PendulumSequenceIndex, self.event.SmasherArray = 2, subset.Array()
        self.smashers[0].bShouldTickTimer = True
        self.assertFalse(self.calls["PendulumsDone"](self.state))
        self.smashers[0].bShouldTickTimer = False
        self.assertTrue(self.calls["PendulumsDone"](self.state))
        self.event.bEventIsActive = False
        self.assertTrue(self.calls["PendulumsDone"](self.state))


# --- The couple, phases, restart and unload ----------------------------------------------------------------------------

class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.text = source(MODULE)

    def detect(self, **wanted):
        character = lambda: NS(bIsControlledByCutscene=False, GetActiveLevelSequenceActor=lambda: None, IsAnyCapabilityActive=lambda _: wanted.get("sprint", False))
        state = NS(FreeFall=NS(bEventTimerActive=wanted.get("fall", False), bPreRewindTimerActive=False, bRewindTimerActive=False), bRuns=False,
            Finale=NS(ExplosionSeq="second", bScrubEnabled=wanted.get("finale", False)), Crusher=NS(IsActorTickEnabled=lambda: wanted.get("crusher", False)), BridgeAt=-100.0)
        names = re.search(r"enum EItoClockBossPhase\s*\{([^}]*)\}", self.text).group(1).replace(",", " ").split()
        text = self.text.replace('n"ClockworkLastBossSprintCapability"', '"Sprint"')
        calls, _ = subset.load(text, ["Detect"], subset.Names("ItoClockBoss", subset.enums(self.text)), {
            "System": NS(IsValid=lambda thing: thing is not None), "InRealCutscene": lambda _: wanted.get("cutscene", False), "Player": character(),
            "ItoInteractiveSequence": NS(IsPosted=lambda: "sequence" in wanted), "UItoInteractiveState": NS(Get=lambda: NS(Sequence=wanted.get("sequence"))),
            "PendulumsDone": lambda _: not wanted.get("pendulums", False), "Cast": lambda _, floor: floor, "FloorOf": lambda _: wanted.get("floor"), "Now": lambda: 50.0})
        return names[calls["Detect"](state, character())]

    def test_every_phase_is_recognised_from_the_game_state(self):
        for wanted, phase in (({}, "Idle"), ({"floor": object()}, "Bridge"), ({"pendulums": True}, "Pendulums"), ({"fall": True, "pendulums": True}, "FreeFall"),
                              ({"crusher": True}, "Smashers"), ({"sequence": "first"}, "Explosion"), ({"sequence": "second", "finale": True}, "FinalScrub"),
                              ({"sprint": True}, "Sprint"), ({"cutscene": True, "crusher": True, "sprint": True}, "Idle"),
                              ({"cutscene": True, "fall": True}, "FreeFall")):
            self.assertEqual(self.detect(**wanted), phase, wanted)

    def test_unload_restart_and_switch_release_everything(self):
        tick = body(self.text, "void TickActive(")
        self.assertIn('EndPhase(State, "the boss room is not loaded");', tick)
        release = body(self.text, "void ReleaseParts(")
        self.assertIn("ItoCompanionMove::Release(ItoClockBoss::BossOwner, Why);", release)
        self.assertIn("ItoAuthority::Release(ItoClockBoss::BossOwner, Why);", release)
        self.assertIn("ForgetRoom(State);", body(self.text, "bool RoomLoaded("))
        self.assertIn("ForgetCrossing(State);", body(self.text, "void ForgetRoom("))
        self.assertIn("DeactivateCameraByInstigator(this);", body(self.text, "void ShareCamera("))

    def test_recoveries_are_rate_limited(self):
        state = NS(bHasSafe=True, RecoveredAt=-100.0, bRecover=False, RecoverWhy="", Recoveries=0, Safe=V())
        clock = NS(now=0.0)
        calls, _ = run(MODULE, "ItoClockBoss", ["Recover"], {"Now": lambda: clock.now, "NoteBoss": nothing})
        while clock.now < 3.2:
            calls["Recover"](state, "a fall")
            clock.now += 1 / 30
        self.assertEqual(state.Recoveries, 3)

    def test_it_acts_only_in_a_solo_session_with_the_companion_on(self):
        self.assertIn("!ItoSolo::IsHuman(Player)", body(self.text, "EHazeNetworkActivation ShouldActivate("))
        tick = body(self.text, "void TickActive(")
        self.assertIn("ItoConfig::IsOn(ItoConfig::AutoCompanion) || ItoAssist::IsAssistWindowOpen()", tick)
        self.assertIn('AddCapability(n"ItoClockBossCapability");', added(PLAYER))

    def test_the_report_names_the_boss_state_and_the_switch_refusal(self):
        report = source("ItoReport.as")
        for field in ('"clock_boss", ItoClockBoss::Describe()', '"sequence", ItoInteractiveSequence::Describe()', '"switch_refusal"'):
            self.assertIn(field, report)


class PatchTests(unittest.TestCase):
    def test_the_original_code_survives(self):
        for rel in (FIRST, SECOND, PACE, BOMB):
            kept = [line for line in original(rel).splitlines() if line.strip()]
            lines = iter(patched(rel).splitlines())
            self.assertTrue(all(any(line == other for other in lines) for line in kept), rel)

    def test_bomb_times_follow_the_original_states(self):
        text = patched(BOMB)
        names = subset.Names("None", subset.enums(original(BOMB)))
        scope = {"ItoSolo": NS(IsSessionActive=lambda: True), "FollowDuration": 2.0, "SmashDelayDuration": 0.5, "SmashDuration": 1.0}
        for state, timer, expected in (("Following", 0.5, 3.0), ("WaitingForSmash", 0.2, 1.3), ("Smashing", 0.25, 0.75), ("WaitingForReverse", 0.0, -1.0)):
            calls, _ = subset.load(text, ["ItoTimeToSmash"], names, {**scope, "State": names[f"EClockworkRecordBombState::{state}"], "StateTimer": timer})
            self.assertAlmostEqual(calls["ItoTimeToSmash"](), expected)

    def test_multiplayer_is_untouched(self):
        self.assertIn("ItoSolo::IsSessionActive()", diff_of(BOMB))
        self.assertIn("!ItoSolo::IsSessionActive()", body(source("ItoInteractiveSequence.as"), "void PostPlayable("))


if __name__ == "__main__":
    unittest.main()
