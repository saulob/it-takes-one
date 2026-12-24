"""B4E8D2: castle follow, combat and HUD. The wrecking ball companion seat (ITO-J2CXVN), the wider F10 menu without Report Puzzle,
no F8 hotkey, cheat defaults, natural companion combat in the Dungeon Crawler (ITO-ZUNLBY), F10 over the pause menu, the
companion behind a chase door (ITO-8REH88) and the oversized enemy health bar (ITO-YJ5LVR). Static checks of the shipped scripts
and patches plus the pure rules run as AngelScript (as_subset). Runtime is tested manually.
"""
import json
import re
import unittest

import as_subset as subset
from helpers import ROOT

import script_lint  # noqa: E402
from test_k8f392 import added, patched
from test_spaced_out_sidescroller import body, source

CASTLE = "Cake/LevelSpecific/PlayRoom/Castle/"
BALL = CASTLE + "Courtyard/CourtyardCraneWreckingBall.as"
PAUSE = "Rice/PauseMenu/PauseMenu.as"
HEALTH_BAR = CASTLE + "CastleEnemy/CastleEnemyHealthBarCapability.as"
PLATE = "Vino/PressurePlate/PressurePlate.as"
FIRE = CASTLE + "CastleLevelScripts/CastleFirePlatform.as"
PATCHES = (BALL, PAUSE, HEALTH_BAR)

MENU = source("ItoMenu.as")
HUD = source("ItoHud.as")
CONTROL = source("ItoControl.as")
CONFIG = source("ItoConfig.as")
COMPANION = source("ItoCompanionCapability.as")
COMBAT = source("ItoCastleCombat.as")
CASTLE_HUD = source("ItoCastleHud.as")
CHASE = source("ItoCastleChase.as")
CHEATS = source("ItoCastleCheats.as")
COOP_TASK = source("ItoCoopTask.as")
REPORT = source("ItoReport.as")
INPUT_INI = (ROOT / "mod" / "input" / "WindowsInput.ini").read_text(encoding="utf-8")
MANIFEST = (ROOT / "mod" / "manifest.json").read_text(encoding="utf-8")
PROFILES = json.loads((ROOT / "config" / "profiles.json").read_text(encoding="utf-8")) if (ROOT / "config" / "profiles.json").is_file() else None
README = (ROOT / "README.md").read_text(encoding="utf-8")


class PatchTests(unittest.TestCase):
    def test_every_patch_is_listed_applies_and_is_gated(self):
        for rel in PATCHES:
            self.assertIn('"patches/' + rel + '.diff"', MANIFEST, rel)
            self.assertTrue(patched(rel), rel)
        for name in ("ItoCastleCombat", "ItoCastleHud", "ItoMenu"):
            self.assertEqual(script_lint.NAMESPACE_MODULES[name + "::"], "ItTakesOne." + name)
        self.assertIn("ItoCastleHud::LimitWobble", script_lint.GATED_ENTRY_POINTS)


class WreckingBallTests(unittest.TestCase):
    def test_riders_are_read_from_the_attachments_and_every_refusal_is_logged(self):
        text = patched(BALL)
        self.assertNotIn("ItoSeatCompanion", text, "no silent seat decision inside the interaction event")
        self.assertNotIn("IsDisabledForAnyReason", text)
        for handler in ("void OnLeftInteracted(", "void OnRightInteracted("):
            self.assertNotIn("Ito", body(text, handler), "the original handlers stay as they are")
        watch = body(text, "void ItoWatchRiders(")
        self.assertIn("ItoSideOf(Human)", watch)
        self.assertIn('ItoLog::Limited("wreckingball:seat"', watch, "a refused seat says why")
        self.assertIn('ItoLetCompanionGo(Companion, "the human left the ball");', watch)
        self.assertIn("Player.GetAttachParentActor() != this", body(text, "UInteractionComponent ItoSideOf("))
        refusal = body(text, "FString ItoSeatRefusal(")
        for reason in ("the gate cutscene started", "a character is dead or in a cutscene", "the companion is busy or the adaptation is out of scope"):
            self.assertIn(reason, refusal)

    def test_either_character_can_be_the_human_and_progress_never_needs_the_companion(self):
        text = patched(BALL)
        self.assertNotIn("IsMay()", added(BALL))
        self.assertNotIn("IsCody()", added(BALL))
        self.assertIn("InteractComp.Enable(n\"InUse\");", body(text, "void BallDeactivated("), "the original release stays")
        finish = body(text, "void ItoFinishCompanionRelease(")
        self.assertIn("Companion.GetAttachParentActor() == this", finish, "no jump while still attached")


class MenuTests(unittest.TestCase):
    def test_the_panel_is_about_a_fifth_wider_with_full_size_text(self):
        const = {name: float(value) for name, value in re.findall(r"const float (\w+) = ([\d.]+)f;", MENU)}
        self.assertGreaterEqual(const["PanelBaseWidth"], 780 * 1.19)
        self.assertLessEqual(const["PanelBaseWidth"], 780 * 1.25)
        self.assertIn("return PanelBaseWidth * LayoutUnit();", body(MENU, "float PanelWidth("))
        self.assertIn("(Size.X - PanelWidth()) * 0.5f", body(MENU, "FVector2D PanelOrigin("), "centred")
        paint = body(MENU, "void PaintText(")
        self.assertIn("Write(Context, Row.Text, Origin.X + 40.f * U, Top + 7.f * U, 17.f, White);", paint, "names keep 17 pt")
        labels = re.findall(r'(?:Toggle|Choice)\("[A-Z]+", \w+, "([^"]+)"', CONFIG)
        longest = max(len(label) for label in labels)
        name_end = 40 + longest * 17 * 0.55
        shortcut_start = const["PanelBaseWidth"] - const["ValueColumn"] - const["ShortcutGap"] - len("F6 / left stick click") * const["ShortcutPoints"] * 0.55
        self.assertLess(name_end, const["PanelBaseWidth"] - const["ValueColumn"] - const["ShortcutGap"], "the longest name ends before the shortcut column")
        self.assertGreater(shortcut_start, 40, "the longest shortcut fits")

    def test_report_puzzle_left_the_menu_and_f5_stays(self):
        self.assertNotIn("Report Puzzle", MENU)
        self.assertNotIn("EItoMenuAction::Report", MENU)
        self.assertNotIn("Report,", body(MENU, "enum EItoMenuAction"))
        self.assertIn('ReadKey(n"ItoReportKey", "F5", bReportKey)', HUD)
        self.assertIn('ActionName="ItoReportKey"', INPUT_INI)
        self.assertIn("ItoReport::Request(", body(HUD, "bool Press("))

    def test_navigation_indices_follow_the_rows(self):
        actions = re.findall(r'AddRow\(Rows, EItoMenuRow::Action, "([^"]+)"', MENU)
        self.assertEqual(actions, ["Reset to Defaults", "Close Menu"], "the shortcut rows are informational, only these two execute")
        self.assertEqual(re.findall(r'AddShortcut\(Rows, "([^"]+)"', MENU), ["Recall Companion", "Switch Character", "Assist Puzzle"])
        self.assertIn("ItoMenu::NextSelectable(Rows, Selected, Direction)", body(MENU, "void Move("))
        self.assertIn("% Rows.Num()", body(MENU, "int NextSelectable("), "navigation wraps over the built rows, not fixed indices")


class F8Tests(unittest.TestCase):
    def test_no_f8_binding_or_processing_remains(self):
        self.assertNotIn("ItoInfiniteJumpKey", INPUT_INI)
        self.assertNotIn("Key=F8", INPUT_INI)
        for text in (HUD, CONTROL, MENU):
            self.assertNotIn('"F8"', text)
            self.assertNotIn("ButtonInfiniteJump", text)
        self.assertIn("const int ButtonGravity = 6;\n\tconst int ButtonCount = 7;", CONTROL.replace("\r\n", "\n"))
        self.assertNotIn("F8", README)
        self.assertIn('Toggle("MOVEMENT", InfiniteJump, "Infinite Jump", 0)', CONFIG, "Infinite Jump stays in the F10 menu")
        for key in ("F5", "F6", "F7", "F10"):
            self.assertIn(f'"{key}"', body(HUD, "bool IsHotkey("), key)


class DefaultTests(unittest.TestCase):
    OFF = {"InfiniteJump": 0, "Noclip": 0, "InfiniteSpinnerFlight": 0, "InfiniteHealth": 0, "NoSpellCooldown": 0, "FastUltimateRecharge": 0}

    def test_every_cheat_starts_off_or_1x_and_reset_restores_it(self):
        for key, value in self.OFF.items():
            self.assertRegex(CONFIG, rf'Toggle\("\w+", {key}, "[^"]+", {value}\)', key)
        for key, value in (("JumpHeight", 1), ("AirDash", 1), ("MoveSpeed", 100)):
            self.assertRegex(CONFIG, rf'Choice\("MOVEMENT", {key}, "[^"]+", [^;]+, {value}, "x"', key)
        self.assertIn('Choice("PLAYER", DamageMultiplier, "Damage Multiplier", Factors, 1, "x")', CONFIG)
        self.assertRegex(CONFIG, r'Toggle\("MOVEMENT", DisableMoleDetection, "Disable Mole Detection \(Garden\)", 0\)')
        self.assertNotIn("Companion Away Distance", CONFIG)
        self.assertIn("SetValue(Option.Key, Option.Default, Source);", body(CONFIG, "void ResetToDefaults("))

    def test_the_build_profile_starts_the_same(self):
        if PROFILES is None:
            self.skipTest("no local config/profiles.json")
        settings = PROFILES["defaults"]["settings"]
        for key, value in (("infinite_jump", 0), ("jump_height", 1), ("air_dash", 1), ("move_speed", 100), ("infinite_health", 0),
                           ("damage_multiplier", 1)):
            self.assertEqual(settings[key], value, key)
        self.assertNotIn("companion_near", settings)


class CombatTests(unittest.TestCase):
    def test_targets_are_live_hittable_visible_enemies_near_the_human(self):
        rejection = body(COMBAT, "FString Rejection(")
        for check in ("Enemy.bKilled || Enemy.bDead || Enemy.Health <= 0.f", "Enemy.bUnhittable", "Enemy.IsActorDisabled()",
                      "ItoCastleDoors::IsDoor(Enemy)", "Enemy.WasRecentlyRendered(1.f)"):
            self.assertIn(check, rejection)
        valid = body(COMBAT, "bool IsValidTarget(")
        self.assertIn("HumanRange", valid)
        self.assertIn("InClearView(Companion, Enemy)", valid)
        self.assertIn("GetAllCastleEnemies()", body(COMBAT, "ACastleEnemy Target("))
        self.assertIn("UCastleComponent::Get(Companion) != nullptr", body(COMBAT, "bool IsFighter("))

    def test_only_the_original_basic_attack_and_no_direct_damage(self):
        for forbidden in ("TakeDamage", "KillPlayer", "DestroyActor", "Kill(", "CastleAbilityUltimate", "AddUltimateCharge", "CooldownCurrent"):
            self.assertNotIn(forbidden, COMBAT, forbidden)
        combat = body(COMPANION, "bool AssistCastleCombat(") + body(COMPANION, "bool AttackInReach(")
        self.assertIn("ActionNames::CastleAbilityPrimary, EHazeActionState::Active);", combat)
        self.assertNotIn("Ultimate", combat)
        self.assertIn("DoorAttackWait = DoorAttackInterval;", combat, "one press per interval, never per frame")
        self.assertIn("ItoSolo::IsHuman(Player)", body(CHEATS, "bool NoCooldown("), "the human's cheats never reach the companion")

    def test_priority_survival_chase_tasks_and_doors_come_first(self):
        tick = body(COMPANION, "void TickActive(")
        order = ["FollowContextualClaim(Human, DeltaTime)", "if (bBusy || !CanReposition(Human))", "EscapeChase(Human)",
                 "Recover(Human, Invalid);", "AssistDoor(Human, DeltaTime)", "AssistCastleCombat(Human, DeltaTime)", "FollowHuman(Human, DeltaTime);"]
        positions = [tick.index(token) for token in order]
        self.assertEqual(positions, sorted(positions))
        assist = body(COMPANION, "bool AssistCastleCombat(")
        self.assertIn("ItoCastleChase::IsActive()", assist)
        self.assertIn("ItoConfig::IsOn(ItoConfig::AutoCompanion)", assist)
        self.assertNotIn("ItoAssist::", assist + COMBAT, "no task lease: the ice platforms and plates keep their gate")

    def test_unreachable_targets_are_set_aside_and_the_next_is_chosen(self):
        self.assertIn("State.Unreachable.Add(State.Target);", body(COMBAT, "void NoteApproach("))
        self.assertIn("if (Rejection(State.Target) == \"dead\")", body(COMBAT, "void Drop("))
        self.assertIn('"castle_combat", ItoCastleCombat::Describe()', REPORT)

    def test_the_fire_platforms_keep_their_freeze_rule(self):
        self.assertIn("FreezableComponent.HitFreezableActor(Cody);", added(FIRE))
        for reference in ("ACastleFirePlatform", "CastleLevelScripts", "FreezableComponent"):
            self.assertNotIn(reference, COMBAT + CASTLE_HUD, "combat neither reads nor drives the fire platforms")

    def test_the_approach_needs_floor_all_the_way(self):
        floor = body(COMBAT, "bool HasFloorToward(")
        for hazard in ('"Lava"', '"Kill"', '"Death"', '"FirePlatform"'):
            self.assertIn(hazard, floor)
        self.assertIn("!IsValidTarget(State, Companion, Human, Enemy) || !HasFloorToward(Companion, Enemy)", body(COMBAT, "ACastleEnemy Target("))


class PauseMenuTests(unittest.TestCase):
    def test_f10_in_the_pause_menu_opens_the_solo_menu_over_it(self):
        text = patched(PAUSE)
        down = body(text, "FEventReply OnKeyDown(")
        self.assertTrue(down.lstrip("{ \t\n").startswith("if (ItoOpenSoloMenu(Event))\n\t\t\treturn FEventReply::Handled();"), "one key opens one menu")
        open_menu = body(text, "bool ItoOpenSoloMenu(")
        self.assertIn("Event.IsRepeat()", open_menu)
        self.assertIn("ItoSolo::IsSessionActive()", open_menu)
        self.assertIn('ItoMenu::Open("F10 (keyboard, pause menu)", "F10", true);', open_menu)

    def test_closing_returns_to_the_paused_game(self):
        restore = body(MENU, "void Restore(")
        self.assertIn("Game::SetGamePaused(this, false);", restore, "only the menu's own pause instigator is released")
        self.assertIn("if (!bOverPause)\n\t\t\tWidget::SetUseMouseCursor(false);", restore.replace("\r\n", "\n"))
        self.assertIn("Widget::ClearAllPlayerUIFocus();", restore)
        self.assertIn("if (Gameplay::IsGamePaused() && !bOverPause)", body(MENU, "FString Refusal("))

    def test_the_paused_game_under_the_pause_menu_never_sees_a_character_command(self):
        for name in ("PausedRefusal", "RunPending", "Defer(", "RunAction"):
            self.assertNotIn(name, MENU, "the menu only lists the shortcuts, so nothing can move a character while the game is paused")


class ChaseDoorTests(unittest.TestCase):
    def test_recovery_in_the_chase_lands_beside_the_human_with_a_clear_line(self):
        safe = body(CHASE, "bool IsSafeDestination(")
        self.assertIn("Lead(Location) < DangerMargin", safe)
        self.assertIn('ItoRecall::ValidateSpot(Companion, Companion.MovementWorldUp, Human.ActorLocation, Location, "", true, OutSpot, OutWhy)', safe)
        recover = body(COMPANION, "void Recover(")
        self.assertLess(recover.index("ItoCastleChase::IsActive()"), recover.index("PickTrailPoint(Human, Target, false)"))
        self.assertIn("ItoCastleChase::IsSafeDestination(Player, Point.Location", body(COMPANION, "bool PickTrailPoint("),
                      "no trail point behind a door the chase closed")
        self.assertIn("no teleport through a closed door", body(COMPANION, "bool RecoverInChase("))

    def test_without_a_safe_spot_the_companion_keeps_following(self):
        escape = body(COMPANION, "bool EscapeChase(")
        self.assertIn("if (!RecoverInChase(Human, Danger))\n\t\t\treturn false;", escape.replace("\r\n", "\n"))
        self.assertNotIn("CompanionInDanger", body(COMPANION, "FString InvalidPhysicalState("), "danger never stops the walk")

    def test_a_respawn_is_recovery_not_a_portal_transition(self):
        resting = body(COMPANION, "EItoCompanionMode RestingMode(")
        self.assertLess(resting.index("TransitionReason.StartsWith(\"the human's respawn\")"), resting.index("if (AwaitingArrival())"))
        self.assertIn("the human's respawn (", COMPANION)

    def test_an_effect_confirmed_during_a_sequence_ends_the_task_as_done(self):
        confirm = body(COOP_TASK, "void Confirm(")
        self.assertIn("State.Active.Mechanism == Mechanism", confirm)
        self.assertIn('"done: " + State.Result', COOP_TASK)

    def test_the_plate_pair_and_ice_platforms_are_unchanged(self):
        name = body(patched(PLATE), "FString ItoPairedPlateName(")
        self.assertIn('"/Castle_Dungeon_Crusher_BP."', name, "the plates live in the Crusher level whatever the checkpoint name")


class HealthBarTests(unittest.TestCase):
    def test_the_wobble_is_capped_only_for_bursts_beyond_the_original(self):
        rules, _ = subset.load(CASTLE_HUD, ["RecentHealthLimit"])
        limit = rules["RecentHealthLimit"]
        self.assertEqual(limit(100.0, 75.0, 100.0, 0.1), 100.0, "an ultimate hit of 25 keeps its original wobble")
        self.assertEqual(limit(100.0, 10.0, 100.0, 0.1), 40.0, "a lag of 90 health is cut to the 3.0 wobble")
        self.assertEqual(limit(50.0, 10.0, 0.0, 0.1), 50.0, "no max health, nothing to change")

    def test_the_patch_runs_before_the_original_damage_call_in_solo_only(self):
        tick = body(patched(HEALTH_BAR), "void TickActive(")
        self.assertLess(tick.index("ItoCastleHud::LimitWobble(Bar, Enemy, Enemy.Health);"), tick.index("Widget.SetHealthAsDamage(Enemy.Health);"))
        limit = body(CASTLE_HUD, "void LimitWobble(")
        self.assertIn("!ItoSolo::IsSessionActive()", limit)
        self.assertIn("NewHealth >= Widget.Health", limit, "heals and unchanged health are left alone")
        self.assertIn('ItoLog::Limited("castle-hud:"', limit)
        for widget in ("CastlePlayerHealthBarWidget", "BossHealthBar", "SetVisibility", "RemoveWidget"):
            self.assertNotIn(widget, CASTLE_HUD + added(HEALTH_BAR), "player HUDs and boss bars are untouched")


if __name__ == "__main__":
    unittest.main()
