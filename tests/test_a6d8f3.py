"""A6D8F3: the companion's own part of the Garden mole chase, from the first run to Frog Pond.

The shipped AngelScript runs through as_subset with the engine faked. The shaft walls, trigger names and end conditions come from the
cooked level and are read again from the game when it is installed. Runtime is tested manually.
"""
import math
import re
import unittest
from functools import lru_cache
from types import SimpleNamespace as NS

import as_subset as subset
from as_subset import Vector as V
from helpers import REAL_GAME, ROOT
from test_coop_garden import body, patched
from test_f8c4a7 import CODY, MAY, ChaseWorld, source

GARDEN = "Cake/LevelSpecific/Garden/LevelActors/MoleTunnel/"
CHASE, COMPANION, CLIMB, CLIMB_RULES = (source(n) for n in ("ItoMoleChase.as", "ItoCompanionCapability.as", "ItoWallClimbCapability.as", "ItoWallClimb.as"))
LEVEL = "Nuts/Content/Maps/Garden/MoleTunnels/Garden_MoleTunnels_Chase_BP.umap"
PAKS = REAL_GAME / "Nuts" / "Content" / "Paks"
INSTALLED = (PAKS / "pakchunk0-WindowsNoEditor.pak").is_file()

# The wall jump shaft of the side view on the plane the characters are locked to: name, x range, z range.
SHAFT = {"Cube45": (-78289, -77989, -23631, -21226), "Cube35": (-77600, -77300, -22981, -21843), "Cube46": (-77600, -77300, -21926, -20805)}
SHAFT_FOOT = V(-77790, -84312, -23280)


def fmath():
    return NS(Max=max, Min=min, Abs=abs, Lerp=lambda a, b, t: a + (b - a) * t,
              EaseOut=lambda a, b, t, power: a + (b - a) * (1.0 - (1.0 - t) ** power),
              FInterpConstantTo=lambda now, to, dt, rate: to if abs(to - now) <= rate * dt else now + math.copysign(rate * dt, to - now))


def quiet_log():
    return NS(Info=lambda *a: None, Limited=lambda *a: None, Location=str, PlayerName=lambda p: p.name, Describe=lambda a: "mechanism")


@lru_cache(maxsize=1)
def level():
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    import ue_assets
    return ue_assets.Package(*ue_assets.read_asset(sorted(PAKS.glob("*.pak")), LEVEL))


class WallShaftTests(unittest.TestCase):
    """40:45: the right wall starts above the passage, so walls are not both at the foot."""

    def climb(self, functions):
        def trace(start, end, channel, complex_, ignore, draw, hit, own):
            step = V(end.X - start.X, end.Y - start.Y, end.Z - start.Z)
            best = None
            for x0, x1, z0, z1 in SHAFT.values():
                if abs(step.X) < 1e-6 or not z0 <= start.Z <= z1:
                    continue
                face, out = (x1, 1) if start.X > x1 else (x0, -1)
                along = (face - start.X) / step.X
                if 0 <= along <= 1 and abs(start.Y + step.Y * along + 84301) < 205 and (best is None or along < best[0]):
                    best = (along, V(face, start.Y + step.Y * along, start.Z), V(out, 0, 0))
            hit.bBlockingHit = best is not None
            if best:
                hit.ImpactPoint, hit.ImpactNormal = best[1], best[2]
            return best is not None

        rules, _ = subset.load(CLIMB_RULES, ["IsWallPair"], subset.Names("ItoWallClimb", {}), {})
        self.jumps = []
        scope = {
            **subset.constants(source("ItoStageCapability.as")),
            "Player": NS(), "FMath": fmath(), "ItoLog": quiet_log(), "BIG_NUMBER": 1e30, "FHitResult": lambda: NS(bBlockingHit=False), "State": None,
            "System": NS(LineTraceSingle=trace), "ItoWallClimb": NS(WideShaft=subset.constants(CLIMB_RULES)["WideShaft"], IsWallPair=rules["IsWallPair"]),
            "MoveOwner": "WallClimb", "SetSlowSlide": lambda *a: None, "SetStep": lambda *a: None, "ContactAt": -1.0, "StoodFor": 0.0, "JumpedAt": -100.0,
            "FlatDistance": lambda a, b: a.Dist2D(b), "WalkTo": lambda *a: None,
            "ItoCompanionMove": NS(MoveToward=lambda *a: None, Jump=lambda owner, double, reason: self.jumps.append(double)),
        }
        return subset.load(CLIMB, functions, subset.Names("", {"EDrawDebugTrace::None": 0, "ETraceTypeQuery::Visibility": 0}), scope)[0]

    def test_the_real_shaft_is_found_and_entered_from_the_wall_that_reaches_the_floor(self):
        calls = self.climb(["Probe", "FindWallsFrom", "StandsAtFoot", "FindWalls", "StepFoot"])
        state = NS(Foot=SHAFT_FOOT, bHasWalls=False, NearWall=V(), FarWall=V(), NearOut=V(), Jumps=0, Falls=0, Goal=V(), BestAt=0.0, Best=0.0)
        calls["StepFoot"](state, NS(name=CODY, ActorLocation=SHAFT_FOOT), 10.0)
        self.assertTrue(state.bHasWalls)
        self.assertEqual((round(state.NearWall.X), round(state.FarWall.X), state.NearOut.X), (-77989, -77600, 1.0))
        self.assertEqual(self.jumps, [True], "the far wall's height asks for a double jump")

    def test_the_foot_alone_has_no_pair(self):
        calls = self.climb(["Probe", "FindWallsFrom"])
        state = NS(Foot=SHAFT_FOOT, bHasWalls=False)
        self.assertFalse(calls["FindWallsFrom"](state, NS(ActorLocation=SHAFT_FOOT), SHAFT_FOOT + V(0, 0, 180)))

    @unittest.skipUnless(INSTALLED, "game not installed")
    def test_the_walls_are_the_levels_own(self):
        package = level()
        import mechanism_catalog
        transforms = mechanism_catalog.Transforms(package)
        found = {}
        for index in range(1, len(package.exports) + 1):
            path = package.path(index)
            name = path.split(".")[-2] if path.count(".") > 1 else ""
            if name not in SHAFT or path not in transforms.index or "Cube" not in str(package.values(index).get("StaticMesh")):
                continue
            axes, scale, at = transforms.of(path)
            spread = [sum(abs(scale[j] * axes[j][k]) * 50 for j in range(3)) for k in range(3)]
            found[name] = tuple(at[k] + side * spread[k] for k in (0, 2) for side in (-1, 1))
        self.assertEqual(set(found), set(SHAFT))
        for name, (x0, x1, z0, z1) in SHAFT.items():
            face = 1 if name == "Cube45" else 0
            self.assertAlmostEqual(found[name][face], (x0, x1)[face], delta=2, msg=name)
            self.assertAlmostEqual(found[name][2], z0, delta=2, msg=name)
            self.assertAlmostEqual(found[name][3], z1, delta=2, msg=name)


class ChaseRules:
    """ItoMoleChase with one companion, one human and the stuck mole."""

    def __init__(self, companion=CODY):
        self.now, self.pounds, self.jumps, self.goals, self.locks = 100.0, 0, 0, [], []
        self.bounce = NS(TargetMoveDistance=0.0, MaxDistanceBeforeFinalGroundPound=2350.0, GroundPoundMoveDistanceValue=200.0, IsFinished=lambda: False)
        self.movement = NS(IsGrounded=lambda: False, Velocity=V(0, 0, -500))
        self.planes = {}
        self.state = NS(Stuck=None, PoundedAt=-100.0, JumpedAt=-100.0, ApartSince=-1.0, Pounds=0, Lanes=0)
        self.companion = NS(name=companion, ActorLocation=V(-68800, -84312, -19000))
        self.human = NS(name=MAY if companion == CODY else CODY, ActorLocation=V(-68800, -84312, -19000))
        self.chase = NS(LastTick=100.0)
        self.scope = {
            "UItoMoleChaseState": NS(Get=lambda: self.state), "UItoChaseRestartState": NS(Get=lambda: self.chase),
            "ItoSolo": NS(IsSessionActive=lambda: True, IsCompanion=lambda p: p is self.companion),
            "Time": NS(GetRealTimeSeconds=lambda: self.now, GetGameTimeSeconds=lambda: self.now), "System": NS(IsValid=lambda a: a is not None),
            "UChasingMoleBounceComponent": NS(Get=lambda mole: self.bounce), "UHazeMovementComponent": NS(Get=lambda p: self.movement),
            "UPlaneLockUserComponent": NS(Get=lambda p: self.planes.get(p.name)), "USplineLockComponent": NS(Get=lambda p: None),
            "StopSplineLockMovement": lambda p: None, "StartPlaneLockMovement": self.lock, "ActionNames": NS(MovementGroundPound="pound"),
            "ItoLog": quiet_log(), "int": int,
            "ItoCompanionMove": NS(MoveToward=lambda owner, why, goal, *a: self.goals.append(goal), Jump=self.jump, Press=self.press),
        }
        names = ["IsRunning", "NoteStuckMole", "StuckMoleBounce", "LeavesPoundToHuman", "RidesStuckMole", "BounceOnMole", "KeepLane"]
        self.calls, _ = subset.load(CHASE, names, subset.Names("ItoMoleChase", {}), self.scope)

    def lock(self, player, plane):
        self.locks.append((player.name, plane))
        self.planes[player.name] = NS(IsActiveltyConstraining=lambda: True)

    def jump(self, *_):
        self.jumps += 1

    def press(self, owner, action, seconds):
        self.pounds += action == "pound"


class StuckMoleTests(unittest.TestCase):
    """40:05: both characters bounce on the mole stuck in the shaft and ground pound it down."""

    def setUp(self):
        self.rules = ChaseRules()
        self.mole = NS(ActorLocation=V(-68737, -84360, -19549), IsActorBeingDestroyed=lambda: False)

    def play(self, seconds):
        for _ in range(int(seconds * 10)):
            self.rules.now += 0.1
            self.rules.calls["BounceOnMole"](self.rules.companion, "Follow")

    def test_no_mole_no_bounce(self):
        self.assertFalse(self.rules.calls["RidesStuckMole"](self.rules.companion))
        self.assertFalse(self.rules.calls["BounceOnMole"](self.rules.companion, "Follow"))

    def test_it_stays_over_the_mole_and_pounds_while_falling(self):
        self.rules.calls["NoteStuckMole"](self.mole)
        self.assertTrue(self.rules.calls["RidesStuckMole"](self.rules.companion))
        self.assertFalse(self.rules.calls["RidesStuckMole"](self.rules.human), "the human's part stays the human's")
        self.play(2.0)
        self.assertIn(self.rules.pounds, (2, 3))
        self.assertEqual((self.rules.goals[-1].X, self.rules.goals[-1].Y), (-68737, -84360))
        self.rules.movement.Velocity = V(0, 0, 900)
        before = self.rules.pounds
        self.play(2.0)
        self.assertEqual(self.rules.pounds, before, "no pound on the way up")

    def test_the_last_pounds_stay_the_humans(self):
        self.rules.calls["NoteStuckMole"](self.mole)
        self.rules.bounce.TargetMoveDistance = 1950.0
        self.play(1.0)
        pounds = self.rules.pounds
        self.assertGreater(pounds, 0)
        for moved in (1951.0, 2150.0, 2350.0):
            self.rules.bounce.TargetMoveDistance = moved
            self.play(3.0)
        self.assertEqual(self.rules.pounds, pounds)

    def test_a_grounded_companion_jumps_back_on(self):
        self.rules.calls["NoteStuckMole"](self.mole)
        self.rules.movement.IsGrounded = lambda: True
        self.play(0.5)
        self.assertEqual((self.rules.jumps, self.rules.pounds), (1, 0))

    def test_the_freed_mole_ends_it(self):
        self.rules.calls["NoteStuckMole"](self.mole)
        self.rules.bounce.IsFinished = lambda: True
        self.assertFalse(self.rules.calls["RidesStuckMole"](self.rules.companion))

    def test_the_level_reports_the_mole_when_it_gets_stuck(self):
        text = patched(GARDEN + "ChasingMole.as")
        self.assertIn("ItoMoleChase::NoteStuckMole(this);", body(text, "void ActivateBouncyMole("))


class SideViewLaneTests(unittest.TestCase):
    def locked(self, plane):
        return NS(IsActiveltyConstraining=lambda: True, Constraint=NS(Plane=plane))

    def run_lane(self, rules, seconds):
        for _ in range(int(seconds * 10)):
            rules.now += 0.1
            rules.chase.LastTick = rules.now
            rules.calls["KeepLane"](rules.companion, rules.human)

    def test_a_companion_placed_past_the_trigger_takes_the_humans_plane_once(self):
        for companion in (CODY, MAY):
            rules = ChaseRules(companion)
            rules.planes[rules.human.name] = self.locked("side view")
            self.run_lane(rules, 0.8)
            self.assertEqual(rules.locks, [], "the level's own trigger gets its chance")
            self.run_lane(rules, 3.0)
            self.assertEqual(rules.locks, [(companion, "side view")])

    def test_outside_the_chase_or_without_a_human_lock_nothing_changes(self):
        rules = ChaseRules()
        self.run_lane(rules, 3.0)
        rules.planes[rules.human.name] = self.locked("side view")
        for _ in range(30):
            rules.now += 0.1
            rules.calls["KeepLane"](rules.companion, rules.human)
        self.assertEqual(rules.locks, [])


class GapTests(unittest.TestCase):
    """38:55-39:40: ravines and the stream, crossed with a double jump and, when it falls short, the air dash."""

    def companion(self, running, grounded=True):
        self.now, self.jumps, self.dashes = 100.0, [], 0
        me = V(0, 0, 0)

        def press(owner, action, seconds):
            self.dashes += action == "dash"

        scope = {
            "Player": NS(ActorLocation=me, MovementWorldUp=V(0, 0, 1)), "Math": NS(ConstrainVectorToPlane=lambda v, n: v.ConstrainToPlane(n)),
            "UHazeMovementComponent": NS(Get=lambda p: NS(IsGrounded=lambda: grounded)), "ItoMoleChase": NS(IsRunning=lambda: running),
            "bTemporaryGround": False, "IsEdgeAhead": lambda offset: True, "FMath": fmath(), "ItoLog": quiet_log(), "int": int,
            "ItoAssist": NS(Now=lambda: self.now), "JumpedAt": -100.0, "DashedAt": -100.0, "JumpedSerial": 0, "JumpAttempts": 0, "FollowOwner": "Follow",
            "ActionNames": NS(MovementDash="dash"),
            "ItoCompanionMove": NS(Jump=lambda owner, double, why: self.jumps.append(double), Press=press),
        }
        return subset.load(COMPANION, ["PlanJump", "TryJump", "DashOverGap"], subset.Names("", {}), scope)

    def test_the_long_gap_is_jumped_only_in_the_chase(self):
        for running, expected in ((True, [True]), (False, [])):
            calls, _ = self.companion(running)
            calls["PlanJump"](V(1300, 0, 0), True, 1)
            self.assertEqual(self.jumps, expected)

    def test_a_gap_the_human_walked_is_never_jumped(self):
        calls, _ = self.companion(True)
        calls["PlanJump"](V(1300, 0, 0), False, 1)
        self.assertEqual(self.jumps, [])

    def test_one_dash_per_jump_and_only_when_far(self):
        for destination, expected in ((V(1100, 0, 0), 1), (V(400, 0, 0), 0)):
            calls, scope = self.companion(True, grounded=False)
            scope["JumpedAt"] = 100.0
            for _ in range(20):
                self.now += 0.1
                calls["DashOverGap"](destination)
            self.assertEqual(self.dashes, expected)

    def test_no_dash_outside_the_chase(self):
        calls, scope = self.companion(False, grounded=False)
        scope["JumpedAt"], self.now = 100.0, 100.8
        calls["DashOverGap"](V(1100, 0, 0))
        self.assertEqual(self.dashes, 0)


class PaceTests(unittest.TestCase):
    def pace(self, gap, seconds=5.0, companion=CODY, solo=True, human_dead=False):
        text = patched(GARDEN + "MoleChaseManager.as")
        human = NS(name=MAY if companion == CODY else CODY, ActorLocation=V(0, 0, 0), IsPlayerDead=lambda: human_dead)
        me = NS(name=companion, ActorLocation=V(-gap, 0, 0), OtherPlayer=human)
        speeds = {"run": 800.0, "air": 800.0}
        scope = {
            "this": "manager", "FMath": fmath(), "PlayerBaseSpeed": 1000.0, "PlayerRubberBandingDistance": NS(Min=200.0, Max=1200.0), "PlayerRubberBandingSpeed": NS(Min=900.0, Max=1400.0),
            "ItoSolo": NS(GetCompanion=lambda: me, IsCompanion=lambda p: p is me, ShouldAdapt=lambda a, f: solo),
            "USprintSettings": NS(GetSettings=lambda p: NS(MoveSpeed=speeds["run"]), SetMoveSpeed=lambda p, value, by: speeds.update(run=value)),
            "UMovementSettings": NS(SetHorizontalAirSpeed=lambda p, value, by: speeds.update(air=value)),
        }
        calls, _ = subset.load(text, ["ItoOutOfRace", "ItoPaceCompanion"], subset.Names("", {}), scope)
        for _ in range(int(seconds * 10)):
            calls["ItoPaceCompanion"](0.1)
        return speeds

    def test_beside_the_human_it_runs_and_jumps_at_the_chase_speed(self):
        for companion in (CODY, MAY):
            self.assertEqual(self.pace(150, companion=companion), {"run": 1000.0, "air": 1000.0})

    def test_behind_it_catches_up_no_faster_than_the_original_limit(self):
        self.assertGreater(self.pace(700)["run"], 1000.0)
        self.assertEqual(self.pace(5000), {"run": 1400.0, "air": 1400.0})

    def test_coop_and_a_dead_human_keep_the_original(self):
        self.assertEqual(self.pace(5000, solo=False)["run"], 800.0)
        self.assertEqual(self.pace(5000, human_dead=True)["run"], 800.0)


class DoublePoundWorld:
    """The patched MoleTunnelDoubleGroundpound handler and partner step, with the original timers and window."""

    def __init__(self, human=MAY, solo=True, lands_after=0.9, arrives=True):
        self.text = patched(GARDEN + "MoleTunnelDoubleGroundpound.as")
        self.now, self.lands_after, self.arrives, self.landing = 100.0, lands_after, arrives, None
        self.confirmed, self.posts, self.own_pounds, self.lines = [], 0, 0, []
        players = {name: NS(name=name, IsMay=lambda n=name: n == MAY, IsCody=lambda n=name: n == CODY, IsPlayerDead=lambda: False,
                            PlayerHazeAkComp=NS(HazePostEvent=lambda e: None), ActorLocation=V(100, 0, 0)) for name in (MAY, CODY)}
        players[MAY].OtherPlayer, players[CODY].OtherPlayer = players[CODY], players[MAY]
        self.players, self.human, self.companion = players, players[human], players[human].OtherPlayer
        actor = NS(name="floor")
        log = quiet_log()
        log.Info = lambda tag, line: self.lines.append(line)
        scope = {
            "this": actor, "Name": NS(ToString=lambda: "BP_MoletunnelsDoubleGroundPound_2"), "ActorLocation": V(0, 0, 0), "ActorForwardVector": V(1, 0, 0),
            "ItoSolo": NS(IsSessionActive=lambda: solo, IsCompanion=lambda p: solo and p is self.companion, ShouldAdapt=lambda a, f: solo, GetHuman=lambda: self.human),
            "ItoLog": log, "ItoAssist": NS(ReportMechanism=lambda *a: None), "Time": NS(GetGameTimeSeconds=lambda: self.now),
            "ItoCoopTask": NS(Post=self.post, CanAct=lambda a: True, IsActive=lambda a: self.posts > 0 and not self.confirmed, Confirm=lambda a, why: self.confirmed.append(why)),
            "ItoCompanionMove": NS(MoveToward=lambda *a: None, Pound=self.pound, Release=lambda *a: None), "ItoMoveOwner": "DoubleGroundPound",
            "bItoMirroring": False, "bItoAnswering": False, "bItoStarted": False, "ItoPoundedAt": -100.0, "DoubleGroundPoundAmount": 0,
            "BothPlayersHasGroundPounded": False, "MayTimer": 0.0, "CodyTimer": 0.0, "SingleGroundPoundAudioEvent": None, "GroundPoundBlendValueCollision": 0, "GroundPoundBlendValue": 0,
            "DirtSplash": NS(Activate=lambda b: None), "System": NS(SetTimer=lambda *a: None),
        }
        self.calls, self.scope = subset.load(self.text, ["ItoNotePound", "ItoStation", "ItoMirrorPound", "ItoStepPartner", "WasGroundPounded"], subset.Names("", {}), scope)

    def post(self, *args):
        self.posts += 1
        self.station = args[5]
        return self.arrives

    def pound(self, *_):
        self.own_pounds += 1
        self.landing = self.now + self.lands_after

    def tick(self, seconds, dt=0.05):
        for _ in range(int(round(seconds / dt))):
            self.now += dt
            if self.landing is not None and self.now >= self.landing:
                self.landing = None
                self.calls["WasGroundPounded"](self.companion)
            self.calls["ItoStepPartner"]()
            self.scope["MayTimer"] -= dt
            self.scope["CodyTimer"] -= dt
            if self.scope["DoubleGroundPoundAmount"] == 0 and min(self.scope["MayTimer"], self.scope["CodyTimer"]) >= 0:
                self.scope["DoubleGroundPoundAmount"] = 1


class DoubleGroundPoundTests(unittest.TestCase):
    """39:52: the safe room's floor breaks when both characters ground pound it within two seconds."""

    def test_the_companion_pounds_by_itself_and_the_floor_breaks_once(self):
        for human in (MAY, CODY):
            world = DoublePoundWorld(human=human)
            world.tick(1.0)
            self.assertGreater(world.posts, 0, "it takes its place before the human pounds")
            self.assertLess(world.station.X, 0, "on the free half of the floor")
            self.assertEqual((world.own_pounds, world.scope["DoubleGroundPoundAmount"]), (0, 0), "it never starts it")
            world.calls["WasGroundPounded"](world.human)
            world.tick(3.0)
            self.assertEqual((world.own_pounds, world.scope["DoubleGroundPoundAmount"], len(world.confirmed)), (1, 1, 1))
            self.assertNotIn("counts for both", " ".join(world.lines))

    def test_the_humans_pound_counts_for_both_only_as_recovery(self):
        for options in ({"arrives": False}, {"lands_after": 60.0}):
            world = DoublePoundWorld(**options)
            world.tick(0.5)
            world.calls["WasGroundPounded"](world.human)
            world.tick(1.4)
            self.assertEqual(world.scope["DoubleGroundPoundAmount"], 0, "its own pound still has time")
            world.tick(0.5)
            self.assertEqual(world.scope["DoubleGroundPoundAmount"], 1)
            self.assertIn("counts for both", " ".join(world.lines))

    def test_coop_needs_two_real_pounds(self):
        world = DoublePoundWorld(solo=False)
        world.calls["WasGroundPounded"](world.human)
        world.tick(3.0)
        self.assertEqual((world.scope["DoubleGroundPoundAmount"], world.own_pounds, world.posts), (0, 0, 0))

    def test_the_original_tick_drives_the_partner(self):
        self.assertIn("ItoStepPartner();", body(DoublePoundWorld().text, "void Tick("))


class EndTriggerTests(unittest.TestCase):
    """41:14: PlayerTrigger24_2 ends the chase for any single character."""

    def trigger(self, name="PlayerTrigger24_2", path="/Game/Maps/Garden/MoleTunnels/Garden_MoleTunnels_Chase_BP.Garden_MoleTunnels_Chase_BP:PersistentLevel.X"):
        self.may, self.cody, self.entered, self.timers, self.inside = NS(name=MAY), NS(name=CODY), [], 0, True
        self.companion = self.cody

        def timer(*_):
            self.timers += 1

        scope = {
            "this": None, "Name": NS(ToString=lambda: subset.Text(name)), "ItoLog": quiet_log(),
            "ItoSolo": NS(IsCompanion=lambda p: p is self.companion),
            "System": NS(GetPathName=lambda a: subset.Text(path), SetTimer=timer), "ItoHeldBack": None, "IsOverlappingActor": lambda a: self.inside,
            "EnterTrigger": lambda a: self.entered.append(a.name),
        }
        text = patched("Peanuts/Triggers/PlayerTrigger.as")
        return subset.load(text, ["ItoWaitsForHuman", "ItoRetryHeldBack"], subset.Names("", {}), scope)[0]

    def test_the_companion_never_ends_the_chase_ahead_of_the_human(self):
        calls = self.trigger()
        self.assertTrue(calls["ItoWaitsForHuman"](self.cody))
        self.assertFalse(calls["ItoWaitsForHuman"](self.may))
        calls["ItoRetryHeldBack"]()
        self.assertEqual((self.entered, self.timers), ([], 2))

    def test_a_switch_inside_the_trigger_ends_it_once(self):
        calls = self.trigger()
        calls["ItoWaitsForHuman"](self.cody)
        self.companion = self.may
        calls["ItoRetryHeldBack"]()
        calls["ItoRetryHeldBack"]()
        self.assertEqual(self.entered, [CODY])

    def test_leaving_it_forgets_the_companion(self):
        calls = self.trigger()
        calls["ItoWaitsForHuman"](self.cody)
        self.inside = False
        calls["ItoRetryHeldBack"]()
        self.companion, self.inside = self.may, True
        calls["ItoRetryHeldBack"]()
        self.assertEqual(self.entered, [])

    def test_every_other_trigger_keeps_the_original_entry(self):
        for name, path in (("PlayerTrigger5_2", "Garden_MoleTunnels_Chase_BP"), ("PlayerTrigger24_2", "Garden_FrogPond_BP")):
            calls = self.trigger(name, path)
            self.assertFalse(calls["ItoWaitsForHuman"](self.cody))
        self.assertIn("ItoWaitsForHuman(Cast<AHazePlayerCharacter>(Actor))", body(patched("Peanuts/Triggers/PlayerTrigger.as"), "void EnterTrigger("))


class RestartRaceTests(unittest.TestCase):
    """The restart from the latest save is the last alternative; the original game over must not restart the same attempt again."""

    def test_the_request_is_withdrawn_before_the_restart_from_save(self):
        for human in (MAY, CODY):
            world = ChaseWorld(human=human, responds=False)
            world.kill_human()
            while not world.save_restarts:
                world.tick(seconds=0.5)
                self.assertLess(world.now, 200)
            self.assertEqual((world.withdrawn, world.armed), (1, False), "no request is left when the save restarts")
            self.assertEqual(world.companion_touched, [])

    def test_a_late_game_over_is_withdrawn_and_never_overlaps_the_restart(self):
        world = ChaseWorld(responds=False)
        world.kill_human()
        while not world.withdrawn:
            world.tick(seconds=0.5)
        world.game_over = True
        world.tick(seconds=0.5)
        self.assertEqual((world.save_restarts, world.game_over, world.withdrawn), (0, False, 2))
        world.tick(seconds=0.5, frames=20)
        self.assertEqual(world.save_restarts, 1)

    def test_loading_holds_every_clock(self):
        world = ChaseWorld(responds=False)
        world.kill_human()
        world.tick()
        world.loading = True
        world.tick(seconds=1.0, frames=120)
        self.assertEqual((world.game_overs, world.save_restarts, world.withdrawn), (1, 0, 0))

    def test_death_restart_switch_and_a_second_death_are_two_attempts_with_one_restart_each(self):
        world = ChaseWorld(human=MAY)
        for human in (MAY, CODY):
            world.human = human
            world.kill_human()
            world.tick(frames=30)
            world.revive_human()
            world.tick(frames=5)
        self.assertEqual((world.game_overs, world.state.Restarts, world.save_restarts), (2, 2, 0))


@unittest.skipUnless(INSTALLED, "game not installed")
class LevelBytecodeTests(unittest.TestCase):
    """The end of the chase as the cooked level script states it."""

    @classmethod
    def setUpClass(cls):
        package = level()
        import ue_kismet
        cls.kismet = ue_kismet
        graph = next(i for i, e in enumerate(package.exports, 1) if e["name"].startswith("ExecuteUbergraph"))
        cls.statements = ue_kismet.function_statements(package, graph)
        cls.entries = {}
        for index, export in enumerate(package.exports, 1):
            try:
                entry = ue_kismet.ubergraph_entry(ue_kismet.function_statements(package, index))
            except (ValueError, KeyError, IndexError):
                continue
            if entry:
                cls.entries[export["name"]] = entry[1]
        cls.names = {}
        for index, export in enumerate(package.exports, 1):
            kind = package.object_name(export["class"])
            if kind in ("PlayerTrigger", "ActorTrigger", "BothPlayerTrigger"):
                cls.names.setdefault(kind, []).append(export["name"])
                for key, value in package.values(index).items():
                    if key.startswith("On") and isinstance(value, list):
                        for _, function in value:
                            cls.entries[export["name"]] = cls.entries.get(function)

    def reached(self, entry):
        words = set()
        for statement in self.kismet.reachable(self.statements, entry):
            for node in self.kismet.walk(statement):
                words.add(node.name.split(".")[-1].split(":")[-1])
        return words

    def test_one_character_in_the_last_trigger_sets_the_players_flag(self):
        for name in ("PlayerTrigger24_2", "BothPlayerTrigger_Ending"):
            self.assertIn("bPlayersReachedEnding", self.reached(self.entries[name]), name)
        self.assertNotIn("bMolesReachedEnding", self.reached(self.entries["PlayerTrigger24_2"]))

    def test_the_mole_sets_the_other_flag(self):
        self.assertIn("bMolesReachedEnding", self.reached(self.entries["ActorTrigger_TimeDilation"]))

    def test_frog_pond_needs_both_flags_and_never_the_companion(self):
        tick = next(e for name, e in self.entries.items() if name == "CheckIfMolesHaveReachedEnding")
        words = self.reached(tick)
        self.assertLessEqual({"bPlayersReachedEnding", "bMolesReachedEnding"}, words)
        self.assertNotIn("IsPlayerDead", words)

    def test_the_ending_sequence_is_the_only_way_to_frog_pond(self):
        activating = {name for name, entry in self.entries.items() if entry is not None and "ActivateProgressPoint" in self.reached(entry)}
        self.assertEqual({re.sub(r".*_(\w+)$", r"\1", name) for name in activating}, {"Finished", "Skipped"})

    def test_the_two_carrot_swings_belong_to_the_swing_assist(self):
        import mechanism_catalog
        package = level()
        transforms = mechanism_catalog.Transforms(package)
        swings = {package.path(i).split(".")[-2]: transforms.of(package.path(i))[2] for i, e in enumerate(package.exports, 1)
                  if package.object_name(e["class"]) == "SwingPointComponent" and package.path(i) in transforms.index}
        over_the_pit = [at for at in swings.values() if -90678 < at[0] < -85564 and -20936 < at[2]]
        self.assertEqual(len(over_the_pit), 2, swings)
        serves = subset.load(source("ItoSwingAssist.as"), ["InCourse"], subset.Names("ItoSwingAssist", {}),
                             {"System": NS(GetPathName=lambda owner: subset.Text(owner))})[0]["InCourse"]
        self.assertTrue(serves(NS(Owner="/Game/Maps/Garden/MoleTunnels/Garden_MoleTunnels_Chase_BP.X")))

    def test_every_trigger_of_the_level_is_classified(self):
        self.assertEqual({kind: len(names) for kind, names in self.names.items()}, {"PlayerTrigger": 69, "ActorTrigger": 22, "BothPlayerTrigger": 6})


if __name__ == "__main__":
    unittest.main()
