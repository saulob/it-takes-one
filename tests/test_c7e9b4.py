"""C7E9B4: audit of the Garden mole chase to Frog Pond, completing F8C4A7.

The shipped restart runs with the engine faked: refused requests, individual respawns, the manager's silent stretch and both
characters. Pins cover how the level's end conditions and co-op events are satisfied. Runtime is tested manually.
"""
import unittest

from test_coop_garden import added, body, patched
from test_f8c4a7 import CODY, MAY, RESTART, ChaseWorld

MOLE_FOLDER = "Cake/LevelSpecific/Garden/LevelActors/MoleTunnel/"


class RefusedRequestTests(unittest.TestCase):
    def test_a_refused_game_over_ends_in_the_restart_from_save_it_would_have_done(self):
        for human in (MAY, CODY):
            world = ChaseWorld(human=human, responds=False)
            world.kill_human()
            world.tick(seconds=0.5, frames=15)
            self.assertEqual((world.game_overs, world.save_restarts), (2, 0), "one request, one repeat, no early restart")
            world.tick(seconds=0.5, frames=100)
            self.assertEqual((world.game_overs, world.save_restarts), (2, 1), "one restart from save, never looped")
            self.assertEqual(world.companion_touched, [])

    def test_an_accepted_game_over_never_falls_back(self):
        world = ChaseWorld()
        world.kill_human()
        world.tick(seconds=0.5, frames=30)
        self.assertEqual((world.game_overs, world.save_restarts), (1, 0))

    def test_a_cutscene_after_the_request_holds_the_refusal_clock(self):
        world = ChaseWorld(responds=False)
        world.kill_human()
        world.tick()
        world.cutscene = True
        world.tick(seconds=0.5, frames=100)
        self.assertEqual((world.game_overs, world.save_restarts), (1, 0))


class IndividualRespawnTests(unittest.TestCase):
    def test_a_revive_without_a_game_over_is_not_a_restart_and_withdraws_the_request(self):
        for human in (MAY, CODY):
            world = ChaseWorld(human=human, responds=False)
            world.kill_human()
            world.tick()
            world.dead[human] = False
            world.tick()
            self.assertEqual((world.state.Restarts, world.withdrawn), (0, 1))
            self.assertEqual(world.state.Phase, "revived without a game over")
            self.assertNotIn("restart confirmed", " ".join(world.logs))
            self.assertFalse(world.calls["Pending"]())

    def test_the_next_death_after_a_revive_requests_again(self):
        world = ChaseWorld(responds=False)
        world.kill_human()
        world.tick()
        world.dead[MAY] = False
        world.tick()
        world.kill_human()
        world.tick()
        self.assertEqual((world.game_overs, world.state.Attempt), (2, 2))

    def test_confirmation_needs_the_game_over_to_have_been_seen(self):
        world = ChaseWorld()
        world.kill_human()
        world.tick(frames=5)
        world.revive_human()
        world.tick()
        self.assertEqual((world.state.Restarts, world.withdrawn), (1, 0))
        self.assertIn("restart confirmed", " ".join(world.logs))

    def test_a_game_over_reset_while_still_dead_never_requests_a_second_one(self):
        world = ChaseWorld()
        world.kill_human()
        world.tick(frames=5)
        world.responds, world.game_over = False, False
        world.tick(frames=20)
        self.assertEqual(world.game_overs, 1)


class SilentManagerTests(unittest.TestCase):
    """The level runs DeactiveManager after the rubble cutscene and ActivateManager again at PlayerTrigger2_2."""

    def watch(self, world, seconds=1.0, frames=5):
        for _ in range(frames):
            world.now += seconds
            world.calls["WatchSilentManager"](seconds)
            if world.responds and world.game_overs and world.dead[world.human]:
                world.game_over = True

    def test_a_death_while_the_manager_is_stopped_still_restarts_once(self):
        for human in (MAY, CODY):
            world = ChaseWorld(human=human)
            world.tick()
            world.kill_human()
            self.watch(world)
            self.assertEqual(world.game_overs, 1)

    def test_a_manager_that_never_ticked_is_known_from_begin_play(self):
        world = ChaseWorld()
        world.calls["Register"](world.chase)
        world.kill_human()
        self.watch(world)
        self.assertEqual(world.game_overs, 1, "a restart into the safe room never ticks the manager")

    def test_the_watch_stays_out_while_the_manager_ticks(self):
        world = ChaseWorld()
        world.tick()
        world.kill_human()
        self.watch(world, seconds=0.0)
        self.assertEqual(world.game_overs, 0)

    def test_no_restart_once_the_saved_point_left_the_chase_or_the_level_is_gone(self):
        frog = ChaseWorld()
        frog.tick()
        frog.saved_point = "Garden_FrogPond_BP##Intro"
        frog.kill_human()
        self.watch(frog)
        unloaded = ChaseWorld()
        unloaded.tick()
        unloaded.state.Chase = None
        unloaded.kill_human()
        self.watch(unloaded)
        never = ChaseWorld()
        never.kill_human()
        self.watch(never)
        self.assertEqual((frog.game_overs, unloaded.game_overs, never.game_overs), (0, 0, 0))

    def test_the_manager_registers_and_the_human_monitor_watches(self):
        text = patched(MOLE_FOLDER + "MoleChaseManager.as")
        self.assertIn("ItoChaseRestart::Register(this);", body(text, "void BeginPlay("))
        self.assertIn("UPROPERTY()\n\tAHazeActor Chase;", RESTART, "an unloaded chase actor is cleared by the engine")


class EndOfChaseTests(unittest.TestCase):
    """The level ends on its own flags: BothPlayerTrigger_Ending, the mole reaching ActorTrigger_TimeDilation and the ending sequence."""

    def test_the_human_alone_counts_for_the_chases_both_player_triggers(self):
        text = added("Peanuts/Triggers/BothPlayerTrigger.as")
        self.assertIn('ItoSolo::ShouldAdapt(this, "BothPlayerTrigger")', text)
        self.assertNotIn("MoleTunnels", text, "no chase trigger is excluded")

    def test_the_double_ground_pound_counts_the_companion(self):
        text = added(MOLE_FOLDER + "MoleTunnelDoubleGroundpound.as")
        self.assertIn('ItoSolo::ShouldAdapt(this, "DoubleGroundPound")', text)

    def test_the_restart_never_advances_the_campaign(self):
        for forbidden in ("ActivateProgressPoint", "PrepareProgressPoint", "PlayLevelSequence", "SaveAtProgressPoint"):
            self.assertNotIn(forbidden, RESTART)


if __name__ == "__main__":
    unittest.main()
