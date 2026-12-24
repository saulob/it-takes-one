"""F8C4A7: the Garden mole chase restart of ITO-TXL8SY (log 077) and the informational ACTION SHORTCUTS rows of the F10 menu.

The shipped AngelScript runs through as_subset with faked engine objects: the restart decision, the whole per-frame update for both
characters, the menu layout and navigation. Pins cover patches, gates and documentation. Runtime is tested manually.
"""
import re
import unittest
from types import SimpleNamespace as NS

import as_subset as subset
from helpers import ROOT
from test_coop_garden import MOLE, added, body, diff_of, patched
from test_f6b8d3 import menu_calls, menu_rows

SCRIPTS = ROOT / "mod" / "Script" / "ItTakesOne"


def source(name):
    return (SCRIPTS / name).read_text(encoding="utf-8").replace("\r\n", "\n")


RESTART, MENU, CONTROL, RECALL, FORMS, REPORT, MONITOR = (
    source(n) for n in ("ItoChaseRestart.as", "ItoMenu.as", "ItoControl.as", "ItoRecall.as", "ItoGardenForms.as", "ItoReport.as", "ItoPlayerMonitorCapability.as"))
MAY, CODY = "May", "Cody"
MOLE_FAMILY, MICROPHONE_FAMILY = "GardenMoleChase", "MicrophoneChase"
SAVED = {MOLE_FAMILY: "Garden_MoleTunnels_Chase_BP##MoleTunnels_MoleChase_2D",
         MICROPHONE_FAMILY: "Music_Backstage_MicrophoneChase_BP##MicrophoneChase Ending"}


def fresh_state():
    return NS(Attempt=0, Requests=0, Restarts=0, bDead=False, bRequested=False, bStartedByGame=False, bStuckReported=False, bSawGameOver=False, bFallback=False, bWithdrawn=False,
              RequestedFor=0.0, LastTick=-100.0, SilentFor=0.0, Family=subset.Text(MOLE_FAMILY), Phase="idle", Reason="", Victim="", Chase=None)


class ChaseWorld:
    """The shipped ItoChaseRestart::Update with the engine faked: two characters, the original health and respawn flags, and a recorder."""

    def __init__(self, human=MAY, solo=True, loading=False, responds=True, family=MOLE_FAMILY):
        self.state = fresh_state()
        self.family = family
        self.responds = responds
        self.human, self.solo, self.loading = human, solo, loading
        self.dead = {MAY: False, CODY: False}
        self.forced, self.respawning, self.game_over, self.cutscene = False, False, False, False
        self.armed = False
        self.game_overs, self.recoveries, self.logs, self.companion_touched = 0, [], [], []
        self.saved_point, self.save_restarts, self.withdrawn = SAVED[family], 0, 0
        self.chase = NS(name="manager", IsActorBeingDestroyed=lambda: False)
        self.now = 100.0
        world = self

        class Character:
            def __init__(self, name):
                self.name = name

            @property
            def bIsControlledByCutscene(self):
                return world.cutscene and self.name == world.human

            def GetActiveLevelSequenceActor(self):
                return None

            @property
            def OtherPlayer(self):
                return Character(CODY if self.name == MAY else MAY)

            def __eq__(self, other):
                return isinstance(other, Character) and other.name == self.name

            def __hash__(self):
                return hash(self.name)

        self.Character = Character

        class Health:
            @property
            def bIsDead(self):
                return world.dead[world.human]

            def IsBeingForcedAlive(self):
                return world.forced

        class Respawn:
            @property
            def bIsGameOver(self):
                return world.game_over

            @bIsGameOver.setter
            def bIsGameOver(self, value):
                world.game_over = value

            @property
            def bIsRespawning(self):
                return world.respawning

        def get_human():
            return Character(world.human)

        class CompanionRespawn:
            """The withdrawal may clear the companion's flag; nothing may read it."""

            def __setattr__(self, name, value):
                assert (name, value) == ("bIsGameOver", False)

            def __getattr__(self, name):
                raise AssertionError("the companion's respawn state was read")

        def trigger():
            world.game_overs += 1
            world.armed = True

        class Trigger:
            def __setattr__(self, name, value):
                if name == "bManualGameOverTrigger" and value is False:
                    world.withdrawn += 1
                    world.armed = False

        def respawn_component(player):
            if player == "may-component":
                return Trigger()
            return Respawn() if player.name == world.human else CompanionRespawn()

        def continue_progress(chapter, point):
            point.Name = subset.Text(world.saved_point)
            return bool(world.saved_point)

        def restart_from_save():
            world.save_restarts += 1

        scope = {
            "ItoSolo": NS(ShouldAdapt=lambda chase, name: world.solo and name == world.family, GetHuman=get_human),
            "UItoChaseRestartState": NS(Get=lambda: world.state),
            "UPlayerHealthComponent": NS(Get=lambda player: Health() if player.name == world.human else world.touch(player)),
            "UPlayerRespawnComponent": NS(Get=respawn_component),
            "Game": NS(IsInLoadingScreen=lambda: world.loading, GetMay=lambda: "may-component", GetPlayers=lambda: [Character(MAY), Character(CODY)]),
            "Save": NS(GetContinueProgress=continue_progress, RestartFromLatestSave=restart_from_save),
            "System": NS(IsValid=lambda actor: actor is not None),
            "FHazeProgressPointRef": lambda: NS(Name=""),
            "Time": NS(GetRealTimeSeconds=lambda: world.now),
            "ItoLog": NS(Info=lambda tag, line: world.logs.append(line), Limited=lambda key, every, tag, line: world.logs.append(line), PlayerName=lambda player: player.name),
            "ItoContext": NS(NoteRecovery=lambda *args: world.recoveries.append(args)),
            "TriggerPlayersGameOver": trigger,
        }
        self.calls, self.namespace = subset.load(RESTART, ["ForgetAttempt", "Decide", "Blocker", "TakeFamily", "Register", "Update", "UpdateFamily", "SavedAtChasePoint",
            "DropStaleAttempt", "WatchSilentManager", "AdvanceRestart", "WithdrawTrigger", "ServesChase", "HeldBy", "Pending", "Describe"], subset.Names("ItoChaseRestart", {}), scope)
        self.namespace["UItoChaseRestartState::Get"] = None

    def touch(self, player):
        self.companion_touched.append(player.name)
        raise AssertionError("the companion's health was read")

    def tick(self, seconds=0.1, frames=1):
        for _ in range(frames):
            self.now += seconds
            if self.family == MOLE_FAMILY:
                self.calls["Update"](self.chase, seconds)
            else:
                self.calls["UpdateFamily"](self.chase, subset.Text(self.family), seconds)
            if self.responds and self.armed and self.dead[self.human]:
                self.game_over = True

    def kill_human(self):
        self.dead[self.human] = True

    def revive_human(self):
        self.dead[self.human] = False
        self.game_over = False


class DecisionTests(unittest.TestCase):
    def decide(self, state, dead, over=False, waiting="", dt=0.1):
        world = getattr(self, "_calls", None)
        if world is None:
            self._calls, _ = subset.load(RESTART, ["ForgetAttempt", "Decide"], subset.Names("ItoChaseRestart", {}), {})
        return str(self._calls["Decide"](state, dead, over, waiting, dt))

    def test_the_first_frame_of_a_death_requests_the_restart_once(self):
        state = fresh_state()
        self.assertEqual(self.decide(state, False), "")
        self.assertEqual(self.decide(state, True), "request")
        for _ in range(100):
            self.assertEqual(self.decide(state, True, over=True), "", "the same death is notified every frame and requested once")
        self.assertEqual((state.Attempt, state.Requests), (1, 1))

    def test_a_game_over_the_game_started_is_never_requested_again(self):
        state = fresh_state()
        self.assertEqual(self.decide(state, True, over=True), "game")
        self.assertEqual(self.decide(state, True, over=True), "")
        self.assertEqual((state.Requests, state.bRequested), (0, False))
        self.assertEqual(self.decide(state, False), "confirm")

    def test_a_death_during_a_fade_cutscene_or_loading_waits_then_requests_once(self):
        state = fresh_state()
        for reason in ("loading screen", "a cutscene controls the human", "the human is already respawning"):
            self.assertEqual(self.decide(state, True, waiting=reason), "")
            self.assertEqual(state.Phase, "waiting: " + reason)
        self.assertEqual(self.decide(state, True), "request")
        self.assertEqual(state.Attempt, 1, "the waiting frames are the same attempt")

    def test_a_death_the_game_resolved_without_a_request_leaves_nothing_behind(self):
        state = fresh_state()
        self.decide(state, True, waiting="a cutscene controls the human")
        self.assertEqual(self.decide(state, False), "", "alive again without a restart: no confirmation")
        self.assertEqual((state.bDead, state.bRequested, state.Requests), (False, False, 0))

    def test_every_consecutive_death_is_its_own_attempt_with_one_request_and_one_confirmation(self):
        state = fresh_state()
        actions = []
        for attempt in range(1, 7):
            actions += [self.decide(state, True), self.decide(state, True, over=True), self.decide(state, True, over=True)]
            self.assertEqual(self.decide(state, False), "confirm")
            self.assertEqual(self.decide(state, False), "", "alive frames confirm nothing twice")
            self.assertEqual((state.Attempt, state.Restarts, state.bDead, state.bRequested, state.bStartedByGame), (attempt, attempt, False, False, False))
        self.assertEqual(actions.count("request"), 6)
        self.assertEqual(actions.count("retry") + actions.count("stuck") + actions.count("game"), 0)

    def test_a_request_the_game_ignored_is_repeated_once_then_reported_once_never_looped(self):
        state = fresh_state()
        self.assertEqual(self.decide(state, True), "request")
        seen = [self.decide(state, True, dt=0.5) for _ in range(120)]
        self.assertEqual(seen.count("retry"), 1, "one more request, not one per frame")
        self.assertEqual((seen.count("fallback"), seen.count("stuck")), (1, 1))
        self.assertEqual(state.Requests, 2)
        self.assertLess(seen.index("retry"), seen.index("fallback"))
        self.assertLess(seen.index("fallback"), seen.index("stuck"))

    def test_a_game_over_in_progress_is_never_retried(self):
        state = fresh_state()
        self.assertEqual(self.decide(state, True), "request")
        seen = [self.decide(state, True, over=True, dt=0.5) for _ in range(20)]
        self.assertNotIn("retry", seen)


class ChaseScenarioTests(unittest.TestCase):
    """Log 077 (ITO-TXL8SY): the human dies in the chase and the invulnerable companion never does."""

    def test_may_human_dies_and_cody_never_dies_the_original_game_over_follows_once(self):
        world = ChaseWorld(human=MAY)
        world.tick(frames=30)
        self.assertEqual(world.game_overs, 0, "alive: nothing to do")
        world.kill_human()
        world.tick(frames=60)
        self.assertEqual(world.game_overs, 1)
        self.assertEqual(len(world.recoveries), 1)
        self.assertEqual(world.companion_touched, [], "the companion is neither read, killed nor revived")
        self.assertIn("May died", " ".join(world.logs))

    def test_cody_human_dies_and_may_stays_immortal(self):
        world = ChaseWorld(human=CODY)
        world.tick(frames=5)
        world.kill_human()
        world.tick(frames=60)
        self.assertEqual(world.game_overs, 1)
        self.assertEqual(world.companion_touched, [])
        self.assertIn("Cody died", " ".join(world.logs))

    def test_the_role_is_read_at_the_moment_of_death_after_a_switch_mid_chase(self):
        world = ChaseWorld(human=MAY)
        world.tick(frames=10)
        world.human = CODY
        world.tick(frames=10)
        world.kill_human()
        world.tick(frames=20)
        self.assertEqual(world.game_overs, 1)
        self.assertIn("Cody died", " ".join(world.logs))

    def test_a_companion_only_fall_or_failure_never_restarts_the_chase(self):
        world = ChaseWorld(human=MAY)
        world.dead[CODY] = True
        world.tick(frames=200)
        self.assertEqual(world.game_overs, 0)
        self.assertEqual(world.state.Attempt, 0)

    def test_the_living_companion_does_not_block_the_restart_and_pending_covers_the_transition(self):
        world = ChaseWorld(human=MAY)
        world.kill_human()
        world.tick()
        self.assertTrue(world.calls["Pending"](), "switching, recall and follow wait while the restart is under way")
        world.game_over = True
        world.tick(frames=50)
        self.assertEqual(world.game_overs, 1)
        self.assertTrue(world.calls["Pending"]())
        world.revive_human()
        world.tick()
        self.assertFalse(world.calls["Pending"](), "nothing stays blocked after the checkpoint")
        self.assertEqual((world.state.Restarts, world.state.bDead, world.state.bRequested), (1, False, False))
        self.assertIn("restart confirmed", " ".join(world.logs))

    def test_a_restart_the_game_already_started_is_not_requested(self):
        world = ChaseWorld(human=MAY)
        world.game_over = True
        world.kill_human()
        world.tick(frames=30)
        self.assertEqual(world.game_overs, 0)
        self.assertIn("started its own game over", " ".join(world.logs))

    def test_a_death_during_loading_or_a_cutscene_waits_for_the_original_flow(self):
        world = ChaseWorld(human=MAY)
        world.kill_human()
        world.loading = True
        world.tick(frames=40)
        self.assertEqual(world.game_overs, 0)
        world.loading = False
        world.cutscene = True
        world.tick(frames=40)
        self.assertEqual(world.game_overs, 0)
        world.cutscene = False
        world.forced = True
        world.tick(frames=40)
        self.assertEqual(world.game_overs, 0, "a character being forced alive is not truly dead")
        world.forced = False
        world.tick(frames=10)
        self.assertEqual(world.game_overs, 1)

    def test_a_respawn_already_under_way_is_not_interrupted(self):
        world = ChaseWorld(human=MAY)
        world.kill_human()
        world.respawning = True
        world.tick(frames=40)
        self.assertEqual(world.game_overs, 0)
        world.revive_human()
        world.respawning = False
        world.tick(frames=10)
        self.assertEqual((world.game_overs, world.state.Restarts), (0, 0))

    def test_several_consecutive_deaths_restart_each_time_without_a_loop(self):
        world = ChaseWorld(human=MAY)
        for attempt in range(1, 6):
            world.tick(frames=10)
            world.kill_human()
            world.tick(frames=40)
            world.game_over = True
            world.tick(frames=40)
            world.revive_human()
            world.tick(frames=10)
            self.assertEqual((world.game_overs, world.state.Restarts, world.state.Attempt), (attempt, attempt, attempt))
        self.assertEqual(len(world.recoveries), 5)

    def test_infinite_health_changes_nothing_a_confirmed_defeat_still_restarts(self):
        world = ChaseWorld(human=MAY)
        world.kill_human()
        world.tick(frames=30)
        self.assertEqual(world.game_overs, 1, "the update never reads the cheat, so a scripted defeat cannot hang the chase")
        self.assertNotIn("InfiniteHealth", RESTART)
        self.assertNotIn("DisableMoleDetection", RESTART)

    def test_multiplayer_and_other_sequences_are_untouched(self):
        world = ChaseWorld(human=MAY, solo=False)
        world.kill_human()
        world.tick(frames=100)
        self.assertEqual((world.game_overs, world.state.Attempt), (0, 0), "no solo adaptation, no request")
        self.assertIn('const FString MoleFamily = "GardenMoleChase";', RESTART)
        self.assertIn("UpdateFamily(Chase, MoleFamily, DeltaTime);", body(RESTART, "void Update("))
        self.assertIn("ItoSolo::ShouldAdapt(State.Chase, State.Family)", body(RESTART, "void AdvanceRestart("))

    def test_a_stuck_game_over_is_repeated_once_and_logged_once(self):
        world = ChaseWorld(human=MAY, responds=False)
        world.kill_human()
        world.tick(seconds=0.5, frames=200)
        self.assertEqual((world.game_overs, world.save_restarts), (2, 1))
        self.assertEqual(sum("has not restarted" in line for line in world.logs), 1)


class ChasePatchTests(unittest.TestCase):
    PATCH = "Cake/LevelSpecific/Garden/LevelActors/MoleTunnel/MoleChaseManager.as"

    def test_the_manager_drives_the_update_every_tick_only_while_the_chase_runs(self):
        text = patched(self.PATCH)
        self.assertIn("import ItTakesOne.ItoChaseRestart;", text)
        tick = body(text, "void Tick(")
        self.assertTrue(tick.lstrip("{ \t\n").startswith("ItoChaseRestart::Update(this, DeltaTime);"))
        self.assertIn("SetActorTickEnabled(true);", body(text, "void ActivateManager("))
        self.assertIn("SetActorTickEnabled(false);", body(text, "void DeactiveManager("))

    def test_the_companion_stops_counting_as_dead_for_the_race_once_the_human_is_dead(self):
        out = body(patched(self.PATCH), "bool ItoOutOfRace(")
        self.assertIn("!Player.OtherPlayer.IsPlayerDead()", out)
        self.assertIn('ItoSolo::ShouldAdapt(this, "GardenMoleChase")', out)
        self.assertIn("ItoSolo::IsCompanion(Player)", out)

    def test_only_additions_the_original_chase_rules_are_unchanged(self):
        added_text = added(self.PATCH)
        for forbidden in ("KillPlayer", "TriggerPlayersGameOver", "RespawnPlayer", "bIsDead", "SetActorLocation", "Teleport"):
            self.assertNotIn(forbidden, added_text)

    def test_the_stealth_cheat_never_reaches_the_chase(self):
        self.assertNotIn("DisableMoleDetection", diff_of(self.PATCH))
        self.assertNotIn("ItoDetection", diff_of(self.PATCH))

    def test_the_original_flow_is_reused_not_reimplemented(self):
        self.assertEqual(RESTART.count("TriggerPlayersGameOver();"), 1)
        for forbidden in ("KillPlayer", "RespawnPlayer", "SetActorLocation", "Teleport", "AddPlayerInvulnerability", "RemovePlayerInvulnerability", "SetHealth"):
            self.assertNotIn(forbidden, RESTART)
        self.assertEqual(RESTART.count("Save::RestartFromLatestSave();"), 1, "only the fallback restarts; nothing writes a save")
        for forbidden in ("SaveAtProgressPoint", "ActivateProgressPoint"):
            self.assertNotIn(forbidden, RESTART)

    def test_the_restart_reads_only_the_humans_health(self):
        update = body(RESTART, "void AdvanceRestart(")
        self.assertIn("UPlayerHealthComponent::Get(Human)", update)
        self.assertNotIn("OtherPlayer", update + body(RESTART, "FString Blocker("))
        self.assertNotIn("GetCompanion", RESTART)

    def test_switching_and_recall_wait_while_the_restart_is_pending(self):
        self.assertIn("ItoChaseRestart::Pending()", body(CONTROL, "FString Refusal(") if "FString Refusal(" in CONTROL else CONTROL)
        self.assertIn("IsPlayerDead(Companion) || IsPlayerDead(Human) || ItoChaseRestart::Pending()", RECALL)
        self.assertIn("IsPlayerDead(From) || IsPlayerDead(To) || ItoChaseRestart::Pending()", CONTROL)

    def test_the_f5_report_names_the_chase_state(self):
        self.assertIn('Field(Id, "mole_chase", ItoGardenForms::ChaseReport());', REPORT)
        chase = body(FORMS, "FString ChaseReport(")
        for word in ("ItoChaseRestart::Describe()", "DebugGetActiveProgressPoint()", "Save::GetContinueProgress", "ItoAuthority::Holder()", "FollowAllowed()", "IsPlayerDead(Human)"):
            self.assertIn(word, chase)
        describe = body(RESTART, "FString Describe(")
        for word in ("manager ", "phase ", "attempt ", "restarts ", "requested ", "started by the game", "reason "):
            self.assertIn(word, describe)

    def test_logs_only_the_transitions_never_per_frame(self):
        update = body(RESTART, "void AdvanceRestart(")
        self.assertIn("if (Action.IsEmpty())\n\t\t\treturn;", update)
        self.assertEqual(update.count("ItoLog::Info("), 6)

    def test_no_scan_and_no_new_restart_path_next_to_the_respawn_guard(self):
        for scan in ("GetAllActorsOfClass", "TActorIterator", "GetAllActors"):
            self.assertNotIn(scan, RESTART)
        self.assertIn("ItoRespawnGuard::Update(Player, DeltaTime);", MONITOR, "the held-death guard stays")


class MenuInfoRowTests(unittest.TestCase):
    def test_the_section_is_named_and_lists_the_three_shortcuts_without_a_controller(self):
        _, rows, sections, _ = menu_rows(gamepad=False)
        self.assertEqual(sections[0], "ACTION SHORTCUTS")
        self.assertNotIn("ACTIONS", sections)
        info = [(r.Text, str(r.Shortcut)) for r in rows if r.Kind == 3]
        self.assertEqual(info, [("Recall Companion", "F6"), ("Switch Character", "F7")], "Assist Puzzle has no keyboard binding, so no row")

    def test_with_a_controller_all_three_rows_name_xbox_and_playstation(self):
        _, rows, _, _ = menu_rows(gamepad=True)
        self.assertEqual([(r.Text, str(r.Shortcut)) for r in rows if r.Kind == 3], [
            ("Recall Companion", "F6 / LB / L1"), ("Switch Character", "F7 / View / Touchpad"), ("Assist Puzzle", "LB + View / L1 + Touchpad")])

    def test_a_remapped_or_disabled_command_leaves_only_real_bindings(self):
        _, rows, _, _ = menu_rows(gamepad=True, slot=0, view=False)
        self.assertEqual([(r.Text, str(r.Shortcut)) for r in rows if r.Kind == 3], [("Recall Companion", "F6"), ("Switch Character", "F7")])

    def test_the_first_selectable_row_is_infinite_jump_and_navigation_is_circular(self):
        for gamepad in (False, True):
            calls, rows, _, _ = menu_rows(gamepad=gamepad)
            first = calls["FirstSelectable"](rows)
            self.assertEqual(rows[first].Text, "Infinite Jump")
            self.assertEqual(rows[calls["NextSelectable"](rows, first, -1)].Text, "Close Menu", "up from the first option wraps onto Close Menu")
            last = len(rows) - 1
            self.assertEqual(rows[last].Text, "Close Menu")
            self.assertEqual(rows[calls["NextSelectable"](rows, last, 1)].Text, "Infinite Jump", "down from Close Menu returns to Infinite Jump")

    def test_navigation_visits_every_option_and_both_executable_rows_and_never_a_header_or_info_row(self):
        for gamepad in (False, True):
            calls, rows, _, _ = menu_rows(gamepad=gamepad)
            position, seen = calls["FirstSelectable"](rows), []
            for _ in range(len(rows)):
                seen.append(position)
                position = calls["NextSelectable"](rows, position, 1)
            self.assertTrue(all(rows[i].Kind in (1, 2) for i in set(seen)))
            self.assertEqual({rows[i].Text for i in seen if rows[i].Kind == 2}, {"Reset to Defaults", "Close Menu"})
            self.assertEqual(len({i for i in seen}), len([r for r in rows if r.Kind in (1, 2)]))
            backwards = calls["FirstSelectable"](rows)
            for _ in range(len(rows)):
                backwards = calls["NextSelectable"](rows, backwards, -1)
                self.assertIn(rows[backwards].Kind, (1, 2))

    def test_an_info_row_is_never_selectable_and_options_and_actions_are(self):
        calls = menu_calls()
        for kind, expected in ((0, False), (1, True), (2, True), (3, False)):
            self.assertEqual(calls["IsSelectable"](kind), expected, kind)

    def test_the_selection_survives_a_rebuild_by_its_identity(self):
        calls, rows, _, _ = menu_rows(gamepad=False)
        wanted = next(i for i, r in enumerate(rows) if r.Text == "Infinite Health")
        identity = calls["Identity"](rows[wanted])
        _, rebuilt, _, _ = menu_rows(gamepad=True)
        self.assertEqual(rebuilt[calls["IndexOfIdentity"](rebuilt, identity)].Text, "Infinite Health")
        close = next(r for r in rows if r.Text == "Close Menu")
        self.assertEqual(rebuilt[calls["IndexOfIdentity"](rebuilt, calls["Identity"](close))].Text, "Close Menu")
        self.assertEqual(calls["IndexOfIdentity"](rebuilt, "Recall Companion"), -1, "an info row is never found as a selection")

    def test_the_left_stick_opening_the_menu_cannot_change_the_first_option(self):
        calls = menu_calls()
        for key in ("Gamepad_LeftStick_Left", "Gamepad_LeftStick_Right", "Gamepad_LeftStick_Up"):
            self.assertTrue(calls["IgnoresStick"](key, 0.1), key)
            self.assertFalse(calls["IgnoresStick"](key, 0.6), "navigation by stick works after the guard")
        for key in ("Gamepad_DPad_Left", "Left", "Right", "Enter", "Gamepad_FaceButton_Bottom"):
            self.assertFalse(calls["IgnoresStick"](key, 0.1), key)
        down = body(MENU, "FEventReply OnKeyDown(")
        self.assertLess(down.index("IgnoresStick"), down.index("Change(-1);"))
        self.assertLess(down.index("IgnoresStick"), down.index("Move(-1);"))

    def test_hover_click_enter_and_confirm_cannot_reach_an_info_row(self):
        row_at = body(MENU, "int RowAt(")
        self.assertIn("ItoMenu::IsSelectable(Rows[Index].Kind)", row_at, "no hover, no click target")
        self.assertNotIn("Header", row_at)
        move = body(MENU, "FEventReply OnMouseMove(")
        self.assertIn("if (Row >= 0)\n\t\t\tSelected = Row;", move, "an info row under the cursor leaves the selection alone")
        up = body(MENU, "FEventReply OnMouseButtonUp(")
        self.assertIn("Row < 0 || Row != ClickRow", up, "a click on an info row (-1) returns before Activate")
        down = body(MENU, "FEventReply OnMouseButtonDown(")
        self.assertIn("ClickRow = bLeft ? RowAt(Position) : -1;", down)
        activate = body(MENU, "void Activate(")
        self.assertTrue(activate.lstrip("{ \t\n").startswith("if (Selected < 0 || Selected >= Rows.Num() || !ItoMenu::IsSelectable(Rows[Selected].Kind))\n\t\t\treturn;"))
        self.assertEqual(activate.count("CloseMenu("), 1, "only the Close Menu row closes")
        self.assertIn("Selected < 0 || Selected >= Rows.Num() || Rows[Selected].Kind == EItoMenuRow::Option", body(MENU, "void Change(").replace(
            "Selected >= 0 && Selected < Rows.Num() && Rows[Selected].Kind == EItoMenuRow::Option", "Selected < 0 || Selected >= Rows.Num() || Rows[Selected].Kind == EItoMenuRow::Option"))

    def test_info_rows_have_no_selection_background_and_a_tone_of_their_own(self):
        paint = body(MENU, "void OnPaint(")
        self.assertIn("Index == Selected && ItoMenu::IsSelectable(Rows[Index].Kind)", paint)
        text = body(MENU, "void PaintText(")
        self.assertIn("const FLinearColor Info = FLinearColor(0.66f, 0.7f, 0.8f, 1.f);", text)
        branch = text[text.index("if (Row.Kind == EItoMenuRow::Info)"):text.index("Write(Context, Row.Text, Origin.X + 40.f * U, Top + 7.f * U, 17.f, White);")]
        self.assertIn("continue;", branch)
        self.assertNotIn("White", branch)
        self.assertEqual(body(MENU, "float BaseRowHeight(").count("EItoMenuRow::Info ? 30.f : 37.f"), 1)

    def test_the_menu_executes_only_reset_and_close_and_no_gameplay_command(self):
        for name in ("RunPending", "Defer(", "PausedRefusal", "RunAction", "RequestSwitch", "RequestAssistPuzzle", "ItoRecall::", "SwapControllers", "PendingSince"):
            self.assertNotIn(name, MENU)
        activate = body(MENU, "void Activate(")
        self.assertEqual(sorted(set(re.findall(r"EItoMenuAction::(\w+)", activate))), ["Close", "Reset"])

    def test_gameplay_hotkeys_stay_out_of_the_open_menu_and_work_outside_it(self):
        hud = source("ItoHud.as")
        self.assertIn("if (ItoMenu::IsOpen())", hud)
        keys = body(MENU, "FString Shortcut(")
        for label in ("F6", "F7", "F10 / Esc"):
            self.assertIn(label, keys)
        self.assertIn("Every key is consumed", MENU)

    def test_texts_and_the_simplified_presentation_are_preserved(self):
        calls = menu_calls()
        action = {"Recall": 1, "Switch": 2, "Assist": 3, "Close": 5}
        self.assertEqual(str(calls["Shortcut"](action["Close"], False, 1, True)), "F10 / Esc")
        self.assertEqual(str(calls["Shortcut"](action["Close"], True, 1, True)), "F10 / Esc / B / Circle")
        self.assertEqual(str(calls["Shortcut"](action["Recall"], True, 2, True)), "F6 / RB / R1")
        self.assertNotIn("Steam Input", MENU)
        self.assertNotIn("GetControllerType", MENU)


if __name__ == "__main__":
    unittest.main()
