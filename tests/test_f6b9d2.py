"""F6B9D2: the endless death of the Attic microphone chase (log 086, report ITO-2837RJ) and its recovery.

The shipped ItoMicrophoneChase, ItoChaseRestart and ItoSharedCamera and the original electricity run through as_subset with the engine
faked; level facts are read from the cooked map when the game is installed. Runtime is tested manually.
"""
import re
import unittest
from functools import lru_cache
from types import SimpleNamespace as NS

import as_subset as subset
from as_subset import Vector as V
from helpers import ROOT
from test_a6d8f3 import INSTALLED, PAKS
from test_coop_garden import added, body, patched
from test_f8c4a7 import CODY, FORMS, MAY, MICROPHONE_FAMILY, MOLE_FAMILY, REPORT, RESTART, SAVED, ChaseWorld, source
from test_garden_camera import Camera
from test_garden_camera import World as CameraWorld

FOLDER = "Cake/LevelSpecific/Music/LevelMechanics/Backstage/SilentRoom/MicrophoneChase/"
GAME_OVER = "Vino/PlayerHealth/PlayerGameOverCapability.as"
STEPPER = FOLDER + "MicrophoneChaseRespawnCapability.as"
LEVEL = "Nuts/Content/Maps/Music/Backstage/Music_Backstage_MicrophoneChase_BP.umap"
LEVEL_PATH = "/Game/Maps/Music/Backstage/Music_Backstage_MicrophoneChase_BP.Music_Backstage_MicrophoneChase_BP:PersistentLevel."
CHASE, COMPANION = source("ItoMicrophoneChase.as"), source("ItoCompanionCapability.as")
RULES = ["IsStepping", "StepChase", "RailOf", "RidesRail", "SectionOf", "DeathCause", "NoteLife", "ElectricityOf", "WatchHooks", "KeepOnRail",
         "LifeInChase", "DescribeHooks", "Describe"]
DT = 0.05
RUN = 1600.0
RESPAWN_AFTER = 5.0
GAME_OVER_TIME = 2.0


def original(rel):
    from helpers import REAL_GAME, patcher
    path = REAL_GAME / "Nuts" / "Script" / rel
    if not path.exists():
        raise unittest.SkipTest("game scripts not installed")
    return patcher.decode_script(path.read_bytes())[0]


class Character:
    def __init__(self, name):
        self.name, self.dead, self.ActorLocation, self.sequence, self.OtherPlayer = name, False, V(), None, None

    def IsPlayerDead(self):
        return self.dead

    def IsMay(self):
        return self.name == MAY

    def GetActiveLevelSequenceActor(self):
        return self.sequence


class Rail:
    def __init__(self, name, start, length):
        self.Name, self.start, self.length = NS(ToString=lambda: subset.Text(name)), start, length
        self.Spline = NS(GetDistanceAlongSplineAtWorldLocation=lambda at: max(0.0, min(self.length, at.X - self.start)))


class Chase:
    """The chase along one axis: the original electricity, death, respawn 600 uu ahead and game over, and the mod's step for the human."""

    def __init__(self, human=CODY, mod=True, start=10000.0):
        self.may, self.cody = Character(MAY), Character(CODY)
        self.may.OtherPlayer, self.cody.OtherPlayer = self.cody, self.may
        self.human = self.cody if human == CODY else self.may
        self.mod, self.checkpoint, self.now = mod, start, 100.0
        self.restart = ChaseWorld(human=human, family=MICROPHONE_FAMILY)
        self.state = NS(HookSource=None, LastStep=-100.0, bHumanDead=False, Deaths=0, Cause=subset.Text(""), Section=subset.Text(""), bHookOpen=False,
                        bHumanHook=False, bCompanionHook=False, HooksAsked=0, HooksHelped=0, HumanHookAt=-1.0, OffRailSince=-1.0, RailAt=-100.0, RailGrapples=0)
        self.manager = NS(bStartedApproachingDoors=False)
        self.on_screen, self.running, self.logs = True, True, []
        self.grapples, self.forced_rails, self.deaths, self.restarts = [], [], [], 0
        self.dead_for = self.over_for = 0.0
        self.sheet()
        self.electricity()
        world = self

        class Restart:
            MicrophoneFamily = subset.Text(MICROPHONE_FAMILY)

            def UpdateFamily(self, _manager, family, dt):
                assert family == MICROPHONE_FAMILY
                world.sync()
                world.restart.tick(dt)

            def __getattr__(self, name):
                return world.restart.calls[name]

        self.scope = {
            "int": int, "FVector2D": lambda: None, "IsPlayerDead": lambda p: p.dead,
            "FMath": NS(Max=max), "UItoMicrophoneChaseState": NS(Get=lambda: self.state), "ItoChaseRestart": Restart(),
            "ItoSolo": NS(IsHuman=lambda p: p is self.human, ShouldAdapt=lambda _, family: family == MICROPHONE_FAMILY, GetHuman=lambda: self.human),
            "ItoLog": NS(Info=lambda _, line: self.logs.append(str(line)), PlayerName=lambda p: subset.Text(p.name), YesNo=lambda v: subset.Text("yes" if v else "no")),
            "Time": NS(GetRealTimeSeconds=lambda: self.now, GetGameTimeSeconds=lambda: self.now),
            "UCharacterMicrophoneChaseComponent": NS(Get=lambda p: self.chase[p.name]),
            "UMicrophoneChaseBrokenTrussComponent": NS(Get=lambda p: self.truss[p.name]),
            "UMicrophoneChaseElectricityContainerComponent": NS(Get=lambda _: NS(Electricity=self.spark)),
            "UUserGrindComponent": NS(Get=lambda p: self.grind[p.name]),
            "UPlayerRespawnComponent": NS(Get=lambda _: NS(bManualGameOverTrigger=self.restart.armed)),
            "SceneView": NS(ProjectWorldToScreenPosition=lambda *_: self.on_screen),
            "ForceGrappleToDistanceAlongGrindSpline": self.force_rail,
            "FHazeProgressPointRef": lambda: NS(Name=""), "Save": NS(GetContinueProgress=self.continue_progress),
            "Progress": NS(DebugGetActiveProgressPoint=lambda: subset.Text(SAVED[MICROPHONE_FAMILY])), "Game": NS(GetMay=lambda: self.may)}
        self.calls, _ = subset.load(CHASE, RULES, subset.Names("ItoMicrophoneChase", {}), self.scope)

    # ---- what the level resets when it restarts from the save

    def sheet(self):
        self.chase = {n: NS(bQuicktimeEvent=False, bMicrophoneChaseDone=False, bLastGrind=False, Door=None) for n in (MAY, CODY)}
        self.truss = {n: self.fall(n) for n in (MAY, CODY)}
        self.grind = {n: self.grinding() for n in (MAY, CODY)}
        self.human.ActorLocation, self.human.OtherPlayer.ActorLocation = V(self.checkpoint), V(self.checkpoint - 250)

    def fall(self, name):
        part = NS(SplineComp=None)

        def used(player):
            assert player.name == name
            part.SplineComp = None
            self.grapples.append(name)
        part.PlayerUsedGrappleDuringBrokenTruss = used
        return part

    @staticmethod
    def grinding():
        grind = NS(rail=None, target=None)
        grind.HasActiveGrindSpline = lambda: grind.rail is not None
        grind.GetActiveGrindSpline = lambda: grind.rail
        grind.IsGrindingActive = lambda: grind.rail is not None or grind.target is not None
        return grind

    def electricity(self):
        self.spark = NS(CurrentElectricityOffset=2000.0)
        self.last = {MAY: self.may.ActorLocation.X, CODY: self.cody.ActorLocation.X}

    # ---- the original rules

    def spark_tick(self):
        slow = original_rules()["ShouldSlowdown"]
        namespace = original_rules()["scope"]
        namespace.update(Cody=self.cody, May=self.may, CodyLastDist=self.last[CODY], MayLastDist=self.last[MAY],
                         Network=NS(IsNetworked=lambda: False), GetPlayerDistanceOnSpline=lambda p: p.ActorLocation.X)
        offset = self.spark.CurrentElectricityOffset
        self.spark.CurrentElectricityOffset = offset - DT * 1500 if slow() else min(offset + DT * 1500, 2000.0)
        self.last = {MAY: self.may.ActorLocation.X, CODY: self.cody.ActorLocation.X}
        if self.spark.CurrentElectricityOffset < 10 and not self.chase[self.human.name].bQuicktimeEvent:
            self.kill()

    def kill(self):
        if not self.human.dead:
            self.human.dead, self.dead_for = True, 0.0
            self.deaths.append((self.now, self.human.ActorLocation.X))

    def continue_progress(self, _chapter, point):
        point.Name = subset.Text(SAVED[MICROPHONE_FAMILY])
        return True

    def force_rail(self, player, rail, along):
        self.forced_rails.append((player.name, str(rail.Name.ToString()), along))
        self.grind[player.name].target = rail

    def sync(self):
        self.restart.human = self.human.name
        self.restart.dead = {MAY: self.may.dead, CODY: self.cody.dead}

    def respawn_and_game_over(self):
        human = self.human
        if human.dead and human.OtherPlayer.dead:
            self.restart.game_over = True
        if self.restart.game_over:
            self.over_for += DT
            if self.over_for < GAME_OVER_TIME:
                return
            self.over_for, self.restart.game_over, self.restart.armed = 0.0, False, False
            self.may.dead = self.cody.dead = False
            self.restarts += 1
            self.sheet()
            self.electricity()
            return
        if human.dead:
            self.dead_for += DT
            if self.dead_for >= RESPAWN_AFTER:
                human.dead = False
                human.ActorLocation = V(max(self.may.ActorLocation.X, self.cody.ActorLocation.X) + 600)

    def frame(self):
        self.now += DT
        human, companion = self.human, self.human.OtherPlayer
        if self.running and not human.dead:
            human.ActorLocation = V(human.ActorLocation.X + RUN * DT)
            companion.ActorLocation = V(max(companion.ActorLocation.X, human.ActorLocation.X - 250))
        self.spark_tick()
        if self.mod:
            self.calls["StepChase"](human, self.manager, DT)
        self.respawn_and_game_over()

    def run(self, seconds):
        for _ in range(round(seconds / DT)):
            self.frame()

    def switch(self):
        self.human = self.human.OtherPlayer
        self.sync()

    @property
    def requests(self):
        return self.restart.game_overs


@lru_cache(maxsize=1)
def original_rules():
    text = original(FOLDER + "MicrophoneChaseElectricity.as").replace("if(", "if (")
    calls, scope = subset.load(text, ["IsPlayerMoving", "ShouldSlowdown"], subset.Names("", {}), {})
    return {**calls, "scope": scope}


class SoftlockTests(unittest.TestCase):
    """Log 086: every respawn 600 uu ahead ended at once, for ever, with the companion alive beside the first death."""

    def test_without_the_recovery_every_respawn_dies_on_the_spot_and_nothing_ends_it(self):
        for human in (CODY, MAY):
            world = Chase(human, mod=False)
            world.run(3)
            world.kill()
            world.run(31)
            self.assertGreaterEqual(len(world.deaths), 6)
            times = [t for t, _ in world.deaths]
            for before, after in zip(times, times[1:]):
                self.assertLess(after - before - RESPAWN_AFTER, 3 * DT, "dead again within frames of the respawn")
            self.assertLess(world.spark.CurrentElectricityOffset, -5000, "the original offset has no floor")
            self.assertEqual((world.restarts, world.restart.game_over), (0, False), "one living character: never a game over")

    def test_the_original_offset_really_has_no_floor_and_both_must_be_dead(self):
        tick = body(original(FOLDER + "MicrophoneChaseElectricity.as"), "void Tick(")
        self.assertIn("CurrentElectricityOffset -= DeltaTime * 1500.f;", tick)
        self.assertNotIn("FMath::Max", tick)
        self.assertIn("bKillPlayer = Electricity.CurrentElectricityOffset < 10.0f;", original(FOLDER + "MicrophoneChaseKilledByElectricity.as"))
        self.assertIn("if (!HealthComp.bIsDead || !OtherPlayerHealthComp.bIsDead)", original(GAME_OVER))

    def test_the_death_of_either_human_restarts_once_and_the_chase_goes_on(self):
        for human in (CODY, MAY):
            world = Chase(human)
            world.run(3)
            world.kill()
            world.run(20)
            self.assertEqual((world.requests, world.restarts, len(world.deaths)), (1, 1, 1))
            self.assertFalse(world.human.dead)
            self.assertEqual(world.spark.CurrentElectricityOffset, 2000.0)
            self.assertFalse(world.restart.calls["Pending"](), "switch and recall are free again")
            self.assertEqual(world.restart.state.Restarts, 1)

    def test_standing_still_is_still_deadly_for_the_human(self):
        world = Chase()
        world.run(2)
        world.running = False
        world.run(1.6)
        self.assertEqual(len(world.deaths), 1, "the original difficulty: the electricity takes a pair that stops")
        self.assertIn("electricity", world.state.Cause)

    def test_consecutive_deaths_are_one_request_and_one_restart_each(self):
        world = Chase()
        for attempt in range(1, 5):
            world.run(1)
            world.kill()
            world.run(4)
            self.assertEqual((world.requests, world.restarts, world.restart.state.Attempt), (attempt, attempt, attempt))


class DeathPolicyTests(unittest.TestCase):
    def test_the_companion_alone_never_restarts_the_chase(self):
        world = Chase()
        world.run(1)
        world.human.OtherPlayer.dead = True
        world.run(3)
        self.assertEqual((world.requests, world.state.Deaths, world.restart.state.Attempt), (0, 0, 0))

    def test_both_dead_at_once_is_the_games_own_game_over(self):
        world = Chase()
        world.run(1)
        world.kill()
        world.cody.dead = world.may.dead = world.restart.game_over = True
        world.run(6)
        self.assertEqual((world.requests, world.restarts, world.restart.state.Restarts), (0, 1, 1))

    def test_a_human_the_level_brings_back_is_an_individual_respawn_not_a_restart(self):
        world = Chase()
        world.run(1)
        world.kill()
        world.restart.forced = True
        world.run(1)
        world.human.dead, world.restart.forced = False, False
        world.run(5)
        self.assertEqual((world.requests, world.restarts, world.restart.state.Restarts), (0, 0, 0))
        self.assertFalse(world.restart.state.bDead)

    def test_a_revive_after_the_request_withdraws_the_trigger(self):
        world = Chase()
        world.restart.responds = False
        world.run(1)
        world.kill()
        world.run(0.5)
        world.human.dead = False
        world.run(0.5)
        self.assertEqual((world.requests, world.restart.withdrawn, world.restart.armed), (1, 1, False))

    def test_a_switch_changes_whose_death_counts(self):
        for first in (CODY, MAY):
            world = Chase(first)
            world.run(1)
            world.switch()
            world.run(1)
            world.kill()
            world.run(5)
            self.assertEqual((world.requests, world.restarts), (1, 1))
            self.assertIn(world.human.name + " died", " ".join(world.logs))

    def test_loading_straight_into_the_ending_checkpoint(self):
        world = Chase(start=84000.0)
        world.restart.saved_point = SAVED[MICROPHONE_FAMILY]
        world.run(DT)
        world.kill()
        world.run(5)
        self.assertEqual((world.requests, world.restarts), (1, 1))
        self.assertEqual(world.restart.state.Phase, "restarted")

    def test_the_cause_of_a_death_is_named(self):
        cause = Chase().calls["DeathCause"]
        self.assertIn("grapple was missed", cause(True, True, -500.0, True))
        self.assertIn("electricity (-500 uu)", cause(False, True, -500.0, True))
        self.assertIn("camera", cause(False, True, 900.0, False))
        self.assertIn("fall or a hazard", cause(False, True, 900.0, True))
        self.assertIn("fall or a hazard", cause(False, False, 0.0, True), "no electricity yet: offset 0 is not a cause")

    def test_nothing_kills_revives_or_moves_a_character(self):
        for text in (CHASE, added(STEPPER)):
            for forbidden in ("KillPlayer", "CanDie", "Invulnerability", "TeleportActor", "RespawnPlayer", "ForcePlayersToBeAlive", "SetHealth",
                              "CurrentElectricityOffset =", "ActivateProgressPoint", "RestartFrom"):
                self.assertNotIn(forbidden, text)


class ChaseEndTests(unittest.TestCase):
    def test_the_finished_chase_no_longer_answers_deaths(self):
        world = Chase()
        world.run(1)
        world.chase[CODY].bMicrophoneChaseDone = world.chase[MAY].bMicrophoneChaseDone = True
        world.kill()
        world.run(1)
        self.assertEqual((world.requests, world.restart.state.Attempt), (0, 0))

    def test_an_attempt_left_open_is_dropped_once_the_human_lives_elsewhere(self):
        world = ChaseWorld(human=CODY, family=MICROPHONE_FAMILY, responds=False)
        world.tick()
        world.kill_human()
        world.tick()
        self.assertTrue(world.calls["Pending"]())
        world.revive_human()
        world.state.Chase = None
        for _ in range(100):
            world.now += 0.1
            world.calls["WatchSilentManager"](0.1)
        self.assertFalse(world.calls["Pending"]())
        self.assertEqual((world.withdrawn, world.game_overs, world.state.Restarts), (1, 1, 0))

    def test_a_restart_that_takes_a_moment_is_confirmed_and_not_dropped(self):
        world = ChaseWorld(human=CODY, family=MICROPHONE_FAMILY)
        world.tick()
        world.kill_human()
        world.tick(frames=3)
        world.revive_human()
        world.state.Chase = None
        for _ in range(20):
            world.now += 0.1
            world.calls["WatchSilentManager"](0.1)
        world.tick()
        self.assertEqual(world.state.Restarts, 1)

    def test_the_two_chases_never_share_an_attempt(self):
        world = ChaseWorld(human=CODY, family=MICROPHONE_FAMILY)
        world.tick()
        world.kill_human()
        world.tick(frames=3)
        world.calls["Register"](world.chase)
        self.assertEqual((world.state.Family, world.state.bDead, world.state.bRequested, world.state.Attempt), (MOLE_FAMILY, False, False, 0))
        self.assertTrue(world.calls["ServesChase"](MOLE_FAMILY))
        self.assertFalse(world.calls["ServesChase"](MICROPHONE_FAMILY))

    def test_the_silent_watch_knows_each_chases_save(self):
        for family in (MOLE_FAMILY, MICROPHONE_FAMILY):
            world = ChaseWorld(family=family)
            for saved, expected in SAVED.items():
                world.saved_point = expected
                self.assertEqual(world.calls["SavedAtChasePoint"](family), saved == family)
            world.saved_point = "Music_Backstage_DrumMachineRoom_BP##DrumMachineRoom"
            self.assertFalse(world.calls["SavedAtChasePoint"](family))


class GrappleTests(unittest.TestCase):
    def fall(self, world):
        for part in world.truss.values():
            part.SplineComp = object()
        for part in world.chase.values():
            part.bQuicktimeEvent = True

    def test_the_companions_own_answer_needs_no_help(self):
        world = Chase()
        world.run(1)
        self.fall(world)
        world.run(1)
        world.truss[CODY].PlayerUsedGrappleDuringBrokenTruss(world.cody)
        world.truss[MAY].PlayerUsedGrappleDuringBrokenTruss(world.may)
        world.run(1)
        self.assertEqual(world.grapples, [CODY, MAY])
        self.assertEqual((world.state.HooksAsked, world.state.HooksHelped, world.state.bHumanHook, world.state.bCompanionHook), (1, 0, True, True))

    def test_a_grapple_in_the_last_moment_still_takes_the_companion_once(self):
        for human in (CODY, MAY):
            world = Chase(human)
            world.run(1)
            self.fall(world)
            world.run(1)
            world.truss[human].PlayerUsedGrappleDuringBrokenTruss(world.human)
            world.run(1)
            self.assertEqual(world.grapples, [human, world.human.OtherPlayer.name])
            self.assertEqual((world.state.HooksHelped, world.requests), (1, 0))

    def test_a_missed_grapple_never_grapples_for_the_human_and_restarts(self):
        world = Chase()
        world.run(1)
        self.fall(world)
        world.run(3)
        self.assertEqual(world.grapples, [])
        world.kill()
        world.run(6)
        self.assertEqual((world.requests, world.restarts), (1, 1))
        self.assertIn("grapple was missed", world.state.Cause)
        self.assertEqual((world.grapples, world.state.bHookOpen), ([], False), "the new sheet starts without the old fall")
        self.fall(world)
        world.run(0.5)
        self.assertEqual(world.state.HooksAsked, 2)


class RailTests(unittest.TestCase):
    def setUp(self):
        self.world = Chase()
        self.world.run(1)
        self.rail = Rail("MC_LastGrind3", self.world.human.ActorLocation.X - 1000, 5890)
        self.world.grind[CODY].rail = self.rail

    def test_a_companion_that_missed_the_jump_takes_the_humans_rail(self):
        self.world.run(0.4)
        (name, rail, along), = self.world.forced_rails
        self.assertEqual((name, rail), (MAY, "MC_LastGrind3"))
        human = self.rail.Spline.GetDistanceAlongSplineAtWorldLocation(self.world.human.ActorLocation)
        self.assertTrue(400 <= human - along <= 700, "behind the human, never ahead")
        self.assertTrue(self.world.calls["RidesRail"](self.world.may), "the grapple under way counts")
        self.world.run(2)
        self.assertEqual(len(self.world.forced_rails), 1)

    def test_a_companion_on_a_rail_is_left_alone(self):
        self.world.grind[MAY].rail = Rail("MC_LastGrind1", 0, 9e9)
        self.world.run(2)
        self.assertEqual(self.world.forced_rails, [])

    def test_a_failed_grapple_is_tried_again_at_a_pace(self):
        self.world.scope["ForceGrappleToDistanceAlongGrindSpline"] = None
        tries = []
        self.world.calls, _ = subset.load(CHASE, RULES, subset.Names("ItoMicrophoneChase", {}),
                                          {**self.world.scope, "ForceGrappleToDistanceAlongGrindSpline": lambda *a: tries.append(self.world.now)})
        self.world.run(3)
        self.assertEqual(len(tries), 3)
        self.assertGreaterEqual(min(b - a for a, b in zip(tries, tries[1:])), 1.0 - 1e-6)

    def test_no_rail_help_in_a_sequence_a_fall_or_after_the_human_died(self):
        self.world.may.sequence = object()
        self.world.run(1)
        self.world.may.sequence = None
        self.world.kill()
        self.world.run(1)
        self.assertEqual(self.world.forced_rails, [])

    def test_the_start_of_a_rail_is_never_passed_backwards(self):
        self.rail.start = self.world.human.ActorLocation.X
        self.world.running = False
        self.world.run(0.4)
        self.assertEqual(self.world.forced_rails[0][2], 0.0)

    def test_the_follow_leaves_the_companion_on_the_rail(self):
        tick = body(COMPANION, "void TickActive(")
        rail = tick.index("if (ItoMicrophoneChase::RidesRail(Player))")
        self.assertLess(tick.index("ItoMoleChase::BounceOnMole("), rail)
        self.assertLess(rail, tick.index("FollowHuman(Human, DeltaTime);"))
        self.assertIn("ItoMicrophoneChase::RidesRail(Player)", body(COMPANION, "bool CarriedByPuzzle("), "a rail over or under the human is no fall")

    def test_outside_the_chase_a_rail_is_nobodys_business(self):
        self.world.grind[MAY].rail = self.rail
        self.world.now += 60
        self.assertFalse(self.world.calls["RidesRail"](self.world.may))


class FollowTests(unittest.TestCase):
    def test_the_microphone_chase_turns_the_chase_follow_on(self):
        chase = NS(LastTick=0.0)
        running = subset.load(source("ItoMoleChase.as"), ["IsRunning"], subset.Names("ItoMoleChase", {}), {
            "UItoChaseRestartState": NS(Get=lambda: chase), "ItoSolo": NS(IsSessionActive=lambda: True), "Time": NS(GetRealTimeSeconds=lambda: 10.0)})[0]["IsRunning"]
        self.assertFalse(running())
        chase.LastTick = 9.9
        self.assertTrue(running())
        self.assertIn("State.LastTick = Time::GetRealTimeSeconds();", body(RESTART, "void UpdateFamily("))


class CameraTests(unittest.TestCase):
    """The level hands its cameras to Cody; the garden chase hands them to May."""

    def world(self, human, camera_of, path=LEVEL_PATH):
        world = CameraWorld(human)
        world.tick()
        (world.cody if camera_of == CODY else world.may).activate("level", Camera("MC_FocusSplineCamera_LeftTurn", path), "Script", 1.5)
        world.tick()
        world.tick()
        return world

    def test_a_human_may_sees_the_chase_through_the_levels_camera(self):
        world = self.world(MAY, CODY)
        self.assertEqual(world.shown, "MC_FocusSplineCamera_LeftTurn")
        world.cody.deactivate("MC_FocusSplineCamera_LeftTurn")
        world.tick()
        world.tick()
        self.assertEqual(world.shown, MAY, "her own camera after the chase")

    def test_a_human_cody_already_has_it_and_takes_nothing(self):
        world = self.world(CODY, CODY)
        self.assertEqual((world.shown, world.state.Takes), ("MC_FocusSplineCamera_LeftTurn", 0))

    def test_a_switch_and_a_restart_leave_the_shared_camera_in_place(self):
        world = self.world(CODY, CODY)
        world.switch()
        world.tick(1.0)
        self.assertEqual(world.shown, "MC_FocusSplineCamera_LeftTurn")
        world.restart([])
        self.assertEqual(world.shown, MAY)
        world.cody.activate("level", Camera("MC_FocusSplineCamera_Start", LEVEL_PATH), "Script", 0.0)
        world.tick(1.0)
        self.assertEqual(world.shown, "MC_FocusSplineCamera_Start")

    def test_cameras_of_other_levels_are_not_shared(self):
        self.assertEqual(self.world(MAY, CODY, "/Game/Maps/Music/Concert/X.X:PersistentLevel.").shown, MAY)


class WiringTests(unittest.TestCase):
    def test_the_step_runs_for_as_long_as_the_chase_sheet_does_also_while_dead(self):
        text = patched(STEPPER)
        self.assertNotIn("CapabilityTags", text, "no tag: nothing a death effect blocks stops it")
        self.assertIn("if (ItoSolo::IsHuman(Player))\n\t\t\tItoMicrophoneChase::StepChase(Player, ChaseMgr.MicrophoneChaseMgr, DeltaTime);", body(text, "void TickActive("))
        self.assertNotIn("IsPlayerDead", text)

    def test_the_manifest_lists_the_patch(self):
        import json
        paths = [p["patch"] for p in json.loads((ROOT / "mod/manifest.json").read_text(encoding="utf-8"))["patches"]]
        self.assertEqual(paths.count("patches/" + STEPPER + ".diff"), 1)

    def test_the_report_names_everything_a_softlock_needs(self):
        world = Chase()
        self.assertEqual(world.calls["Describe"](), "", "silent before the chase")
        world.run(1)
        world.kill()
        world.run(0.5)
        line = str(world.calls["Describe"]())
        for part in ("chase running", "section running", "human Cody dead", "companion May alive", "deaths 1, last", "grapple not requested",
                     "original game over (both dead) not met, trigger yes", "electricity", "checkpoint Music_Backstage", "saved Music_Backstage",
                     "requested yes (1)", "held by the original restart in progress"):
            self.assertIn(part, line)
        world.run(5)
        line = str(world.calls["Describe"]())
        self.assertIn("restarts 1", line)
        self.assertIn("held by nothing", line)
        self.assertIn('Field(Id, "microphone_chase", ItoMicrophoneChase::Describe());', REPORT)
        self.assertIn("ItoChaseRestart::ServesChase(ItoChaseRestart::MoleFamily)", body(FORMS, "FString ChaseReport("))


@unittest.skipUnless(INSTALLED, "game not installed")
class LevelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import sys
        sys.path.insert(0, str(ROOT / "tools"))
        import ue_assets
        import ue_kismet
        cls.package = ue_assets.Package(*ue_assets.read_asset(sorted(PAKS.glob("*.pak")), LEVEL))
        graph = next(i for i, e in enumerate(cls.package.exports, 1) if e["name"].startswith("ExecuteUbergraph"))
        cls.lines = [[n.name.split(".")[-1].split(":")[-1] for n in ue_kismet.walk(s)] for s in ue_kismet.function_statements(cls.package, graph)]

    def test_no_level_camera_is_activated_for_may(self):
        shown = [words for words in self.lines if "ActivateCamera" in words]
        self.assertGreater(len(shown), 5)
        for words in shown:
            self.assertTrue(any(w.startswith("CallFunc_GetCody") for w in words), words)
            self.assertFalse(any(w.startswith("CallFunc_GetMay") for w in words), words)

    def test_the_last_rails_are_joined_by_jumps_that_the_human_makes(self):
        rails = {e["name"]: self.package.values(i) for i, e in enumerate(self.package.exports, 1) if self.package.object_name(e["class"]) == "Grindspline"}
        self.assertEqual({n for n in rails if n.startswith("MC_LastGrind")}, {"MC_LastGrind1", "MC_LastGrind3", "MC_LastGrind6"})
        for name in ("MC_LastGrind1", "MC_LastGrind3"):
            self.assertNotEqual(rails[name].get("bCanJump"), False, name)
        self.assertEqual({r.get("bCanGrappleTo") for r in rails.values()}, {False}, "only the forced grapple the level uses reaches them")

    def test_the_level_never_ends_a_chase_death_itself(self):
        words = {w for line in self.lines for w in line}
        self.assertNotIn("TriggerPlayersGameOver", words)
        self.assertIn("ForcePlayersToBeAlive", words)


class RunnerTests(unittest.TestCase):
    def test_the_module_runs_in_the_official_suite(self):
        self.assertIn("Invoke-UnitModule 'test_f6b9d2'", (ROOT / "tools/test.ps1").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
