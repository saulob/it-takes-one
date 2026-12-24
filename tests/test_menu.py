"""F10 mod menu, keyboard routing with a gamepad and the companion switches of the menu.

Script checks pin the decisions in the AngelScript; they do not prove engine behavior, which is validated manually
in game.
"""
import re
import tempfile
import unittest
from pathlib import Path

from helpers import ROOT

import api_check

SCRIPTS = ROOT / "mod" / "Script" / "ItTakesOne"
MENU = (SCRIPTS / "ItoMenu.as").read_text(encoding="utf-8")
CONTROL = (SCRIPTS / "ItoControl.as").read_text(encoding="utf-8")
ASSIST = (SCRIPTS / "ItoAssist.as").read_text(encoding="utf-8")
SOLO = (SCRIPTS / "ItoSolo.as").read_text(encoding="utf-8")
COMPANION = (SCRIPTS / "ItoCompanionCapability.as").read_text(encoding="utf-8")
HUD = (SCRIPTS / "ItoHud.as").read_text(encoding="utf-8")
TEXT = (SCRIPTS / "ItoText.as").read_text(encoding="utf-8")
CONFIG = (SCRIPTS / "ItoConfig.as").read_text(encoding="utf-8")
PATCHES = ROOT / "mod" / "patches"
PLAYER_DIFF = (PATCHES / "Vino" / "Characters" / "PlayerCharacter.as.diff").read_text(encoding="utf-8")
DOUBLE_DIFF = (PATCHES / "Vino" / "Interactions" / "DoubleInteractionActor.as.diff").read_text(encoding="utf-8")


def body(text, signature):
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


class OpeningTests(unittest.TestCase):
    def test_f10_and_both_stick_buttons_open_it(self):
        tick = body(MENU, "void TickActive(")
        self.assertNotIn('IsActioning(n"ItoMenuKey")', tick, "F10 has one owner: the hotkey path that works on any device")
        self.assertIn('IsActioning(n"ItoMenuChordLeft")', tick)
        self.assertIn('IsActioning(n"ItoMenuChordRight")', tick)
        self.assertIn('else if (Key == "F10")\n\t\t\tItoMenu::Open(', body(HUD, "bool Press(").replace("\r\n", "\n"))
        self.assertIn('ReadKey(n"ItoMenuKey", "F10", bMenuKey)', HUD)
        self.assertIn("if (bDown && !bWasDown)", body(HUD, "bool ReadKey("), "one open per press")
        self.assertIn("if (!ItoControl::ReceivesPhysicalInput(Player))", tick, "a stale character never opens it")
        self.assertIn("+		AddCapability(UItoMenuCapability::StaticClass());", PLAYER_DIFF)

    def test_solo_only_and_never_over_loading_cutscenes_or_other_menus(self):
        refusal = body(MENU, "FString Refusal(")
        for token in ("ItoSolo::IsSessionActive()", "Game::IsInLoadingScreen()", "Gameplay::IsGamePaused()", "ItoVehicles::IsCutscene(Human)",
                      "IsPlayerDead(Human)"):
            self.assertIn(token, refusal)
        self.assertIn("if (Gameplay::IsGamePaused() && !bOverPause)", refusal, "only the pause menu's own F10 opens it over a paused game")
        self.assertIn("Network::IsNetworked()", body(SOLO, "bool IsSessionActive("))


class CaptureTests(unittest.TestCase):
    def test_opening_pauses_and_takes_focus_closing_gives_everything_back(self):
        added = body(MENU, "void OnAdded(")
        restore = body(MENU, "void Restore(")
        for taken, given in (("Game::SetGamePaused(this, true);", "Game::SetGamePaused(this, false);"),
                             ("Widget::SetAllPlayerUIFocus(this);", "Widget::ClearAllPlayerUIFocus();"),
                             ("Widget::SetUseMouseCursor(true);", "Widget::SetUseMouseCursor(false);")):
            self.assertIn(taken, added)
            self.assertIn(given, restore)
        self.assertIn('Restore("removed by the game");', body(MENU, "void OnRemoved("), "a level change also restores")

    def test_every_key_is_consumed_and_confirm_and_close_act_on_release(self):
        down = body(MENU, "FEventReply OnKeyDown(")
        up = body(MENU, "FEventReply OnKeyUp(")
        self.assertNotIn("Unhandled", down)
        self.assertIn("return FEventReply::Unhandled();", up, "a release the menu did not press belongs to the game")
        self.assertIn("Event.IsRepeat()", down, "holding the opening key does not close the menu")
        self.assertNotIn("Activate();", down)
        self.assertNotIn("CloseMenu(", down)
        self.assertIn("if (IsAccept(Key) && bAcceptDown)", up)
        self.assertIn("else if (IsBack(Key) && bBackDown)", up, "the release of the opening key does not close it")


class NavigationTests(unittest.TestCase):
    def test_keyboard_controller_and_mouse_drive_the_same_rows(self):
        down = body(MENU, "FEventReply OnKeyDown(")
        for key in ("EKeys::Up", "EKeys::Down", "EKeys::Left", "EKeys::Right", "EKeys::Gamepad_DPad_Up", "EKeys::Gamepad_DPad_Down",
                    "EKeys::Gamepad_DPad_Left", "EKeys::Gamepad_DPad_Right", "Gamepad_LeftStick_Up"):
            self.assertIn(key, down)
        accept = body(MENU, "bool IsAccept(")
        self.assertIn("EKeys::Enter", accept)
        self.assertIn("EKeys::Gamepad_FaceButton_Bottom", accept)
        back = body(MENU, "bool IsBack(")
        for key in ("EKeys::Escape", '"F10"', "EKeys::Gamepad_FaceButton_Right", "EKeys::Gamepad_Special_Right"):
            self.assertIn(key, back)
        self.assertIn("RowAt(", body(MENU, "FEventReply OnMouseMove("))
        self.assertIn("Change(-1);", body(MENU, "FEventReply OnMouseButtonUp("))

    def test_every_option_of_the_registry_is_a_row_and_nothing_is_a_checkbox(self):
        self.assertIn("Rows = ItoMenu::Layout(Config.Options, bGamepad, ItoControl::CommandSlot(), ItoControl::ViewSwitches());", body(MENU, "void BuildRows("))
        section = body(MENU, "void AddSection(")
        self.assertIn("for (const FItoOption& Option : Options)", section)
        for action in ("Reset to Defaults", "Close Menu"):
            self.assertIn(action, section)
        for shortcut in ("Recall Companion", "Switch Character", "Assist Puzzle"):
            self.assertIn(f'AddShortcut(Rows, "{shortcut}"', section, "informational rows, not actions")
        self.assertIn('"IT TAKES ONE"', MENU)
        self.assertIn('"MOD MENU"', MENU)
        self.assertNotIn("COMPANION & GAMEPLAY SETTINGS", MENU)
        self.assertNotIn("CHEATS & GAMEPLAY ASSIST", MENU)
        self.assertNotIn("CheckBox", MENU)

    FOOTER = ["Arrows / D-pad / mouse: select and change", "Enter / A / Cross / click: confirm", "F10 / Esc / B / Circle: close", "",
              "Open: F10 or hold L3 + R3"]

    def test_the_footer_is_one_instruction_per_line(self):
        self.assertIn("ItoMenu::Footer(bGamepad, Lines);", body(MENU, "TArray<FString> FooterLines("))
        footer = body(MENU, "void Footer(")
        self.assertEqual(footer.count("Lines.Add("), 5)
        for line in self.FOOTER + ["Arrows / mouse: select and change", "Enter / click: confirm", "F10 / Esc: close", "Open: F10"]:
            self.assertIn(f'"{line}"', footer)
        paint = body(MENU, "void PaintText(")
        self.assertIn("TArray<FString> Footer = FooterLines();", paint)
        self.assertIn("if (!Footer[Line].IsEmpty())", paint, "the blank line only adds space")
        self.assertIn("FooterTop + Line * FooterLine * U", paint)
        self.assertNotIn("Arrows / D-pad", paint, "no second copy of the footer text")

    def test_the_layout_fits_every_resolution_and_scale(self):
        self.assertIn("return FMath::Min(Size.Y / ReferenceHeight, Size.X / ReferenceWidth);", body(TEXT, "float Unit("))
        self.assertIn("return FMath::Min(ItoText::Unit(Size), Size.Y * ScreenFill / BaseHeight());", body(MENU, "float LayoutUnit("))
        self.assertIn("HeaderTop + FooterGap + FooterLines().Num() * FooterLine + BottomMargin", body(MENU, "float BaseHeight("))
        self.assertIn("return BaseHeight() * LayoutUnit();", body(MENU, "float PanelHeight("))
        const = {name: float(value) for name, value in re.findall(r"const float (\w+) = ([\d.]+)f;", MENU)}
        headers = len(set(re.findall(r'(?:Toggle|Choice)\("(\w+)"', CONFIG))) + 1
        headers += 1
        rows = len(re.findall(r'(?:Toggle|Choice)\("[A-Z]+", \w+, "', CONFIG)) + MENU.count("AddRow(Rows, EItoMenuRow::Action,")
        self.assertEqual((headers, rows), (4, 13), "ACTION SHORTCUTS MOVEMENT PLAYER GENERAL; 11 options and 2 actions")
        rows += 3 * 30.0 / 37.0
        panel = const["PanelBaseWidth"]
        self.assertGreaterEqual(panel, 780 * 1.19, "about 20% wider than the 780-unit panel")
        base = (const["HeaderTop"] + const["FooterGap"] + len(self.FOOTER) * const["FooterLine"] + const["BottomMargin"]
                + headers * 40.0 + rows * 37.0)
        footer_end = const["HeaderTop"] + headers * 40.0 + rows * 37.0 + const["FooterGap"] + (len(self.FOOTER) - 1) * const["FooterLine"] + 12 * 1.4
        self.assertLessEqual(footer_end, base, "the last footer line ends inside the panel")
        widest = max(len(line) for line in self.FOOTER)
        for width, height_px in ((1280, 720), (1920, 1080), (2560, 1080), (2560, 1440), (3840, 2160), (1280, 1024), (1024, 768)):
            for dpi in (1.0, 1.5, 2.25):
                local = (width / dpi, height_px / dpi)
                unit = min(local[1] / 1080.0, local[0] / 1280.0, local[1] * const["ScreenFill"] / base)
                self.assertLessEqual(panel * unit, local[0], f"the panel fits {width}x{height_px} {dpi}x")
                self.assertLessEqual(base * unit, local[1], f"the panel fits {width}x{height_px} {dpi}x")
                self.assertLessEqual(28 * unit + widest * 12 * unit * 0.55, panel * unit, f"the footer fits the panel at {width}x{height_px} {dpi}x")


class ActionTests(unittest.TestCase):
    def test_the_menu_runs_no_gameplay_command(self):
        for name in ("RunPending", "Defer", "PausedRefusal", "RunAction", "RequestSwitch", "ItoRecall::Request", "RequestAssistPuzzle", "SwapControllers"):
            self.assertNotIn(name, MENU, "the shortcuts are listed, never executed from the menu")

    def test_the_menu_changes_settings_through_the_registry_only(self):
        self.assertNotIn("SetConsoleVariable", MENU)
        self.assertIn("ItoConfig::Cycle(Rows[Selected].Key, Direction, ChangeSource());", MENU)
        self.assertIn("ItoConfig::ResetToDefaults(ChangeSource());", MENU)


class KeyboardRoutingTests(unittest.TestCase):
    def test_the_keyboard_reaches_the_hotkeys_while_a_gamepad_drives_the_human(self):
        self.assertNotIn("OnInputTakenFromControllerId", CONTROL + HUD, "the lobby's device routing is left alone")
        self.assertNotIn("ShareKeyboard", CONTROL)
        focus = body(HUD, "void UpdateFocus(")
        self.assertIn("Online::GetLocalIdentityAssociatedWithInputDevice(ItoControl::KeyboardId)", focus)
        self.assertIn("Widget::SetPlayerUIFocus(Keyboard, this);", focus, "only the keyboard user's focus, not every user's")
        self.assertNotIn("SetAllPlayerUIFocus", HUD)
        self.assertIn("!bRouted", focus, "a keyboard that already drives the human keeps the game's focus")
        self.assertIn("Widget::IsAnyUserFocusGameViewportOrNone()", focus, "never steals focus from another widget")
        self.assertIn('HiddenBecause == "cutscene"', focus)
        self.assertIn("Widget::ClearPlayerUIFocus(Keyboard);", focus)
        self.assertIn("return Human != nullptr && Lobby::GetPlayerForInput(ItoControl::KeyboardId) == Human;", body(HUD, "bool KeyboardReachesHuman("))
        self.assertIn("const int KeyboardId = -1;", CONTROL)
        self.assertNotIn("APlayerController", HUD)

    def test_a_session_without_a_gamepad_uses_the_keyboard_identity(self):
        search = body(CONTROL, "int PhysicalControllerId(")
        self.assertIn("if (!Human.TakesInputFromControllerId(KeyboardId))", search)

    def test_the_log_names_the_device(self):
        self.assertIn('(Has(KeyMask, Button) ? "keyboard" : "controller")', CONTROL)


class CompanionSwitchTests(unittest.TestCase):
    def test_automatic_companion_off_starts_and_keeps_no_automatic_task(self):
        acquire = body(ASSIST, "bool Acquire(")
        self.assertIn("if (Mode == EItoAssistMode::Auto && !bGranted && !ItoConfig::IsOn(ItoConfig::AutoCompanion))", acquire)
        self.assertIn("const bool bGranted = State.bAssistGrant;\n\t\tState.bAssistGrant = false;", acquire, "only Assist Puzzle, and only once")
        end = body(ASSIST, "void EndAutomaticTaskIfOff(")
        self.assertIn("State.Phase != EItoAssistPhase::Completing", end)
        self.assertIn("State.Mode == EItoAssistMode::Auto", end, "manual and held tasks stay")
        self.assertIn("ItoAssist::EndAutomaticTaskIfOff();", COMPANION)
        self.assertIn('"GroundPoundButton" || Adaptation == "DoubleGroundPound" || Adaptation == "NailPullOut"', body(SOLO, "bool ShouldAdapt("))
        self.assertIn("+		if (!ItoConfig::IsOn(ItoConfig::AutoCompanion))", DOUBLE_DIFF)

    def test_smart_follow_off_keeps_only_recall_and_regroup(self):
        tick = body(COMPANION, "void TickActive(")
        self.assertIn("if (ItoConfig::IsOn(ItoConfig::SmartFollow))\n\t\t\tFollowHuman(Human, DeltaTime);", tick.replace("\r\n", "\n"))
        self.assertIn("MoveTo(Target,", tick)


class CacheEvidenceTests(unittest.TestCase):
    REVIEW = {"module": "M.as", "receiver": "UThing", "member": "SetValue", "kind": "static", "argc": 1,
              "source": "UThing::SetValue(1);", "why": "generated setter", "evidence": "cache:PrecompiledScript.Cache"}

    def problems(self, cache):
        with tempfile.TemporaryDirectory() as folder:
            scripts = Path(folder) / api_check.SCRIPT_DIR
            scripts.mkdir(parents=True)
            (scripts / "PrecompiledScript.Cache").write_bytes(cache)
            return api_check.evidence_problems(Path(folder), self.REVIEW, "UThing::SetValue(1);")

    def test_the_cache_must_declare_the_function_on_that_class(self):
        self.assertEqual(self.problems(b"\x09\x00\x00\x00SetValue\x00\x07\x00\x00\x00UThing\x00"), [])
        for cache in (b"SetValue\x00\x07\x00\x00\x00UOther\x00", b"UThing SetValue", b""):
            self.assertTrue(self.problems(cache))


if __name__ == "__main__":
    unittest.main()


class AwayDistanceTests(unittest.TestCase):
    """The companion distance is no setting: 450 stays as the exploration reference, the labels of the other choices stay."""
    def test_the_distance_is_a_fixed_reference_with_no_option(self):
        self.assertNotIn("AwayDistance(", CONFIG)
        self.assertNotIn("CompanionNear", CONFIG)
        self.assertNotIn("COMPANION", CONFIG)
        self.assertIn("const int AwayDistanceReference = 450;", CONFIG)
        self.assertIn("return float(ItoConfig::AwayDistanceReference);", body(COMPANION, "float NearDistance("))
        self.assertIn("SetValue(Option.Key, Option.Default, Source);", body(CONFIG, "void ResetToDefaults("))

    def test_menu_shows_only_the_names_and_logs_keep_the_number(self):
        label = body(CONFIG, "FString ValueLabel(")
        self.assertIn("return Index >= 0 ? Option.StepLabels[Index] : \"Custom\";", label)
        self.assertIn("ItoConfig::ValueLabel(Option, Value)", body(MENU, "void PaintText("))
        self.assertIn('return ValueLabel(Option, Value) + " (" + Value + ")";', body(CONFIG, "FString LogLabel("))
        self.assertIn("LogLabel(Option, Previous)", body(CONFIG, "void SetValue("))

    def test_the_value_column_fits_the_longest_name_between_the_arrows(self):
        column = float(re.search(r"const float ValueColumn = ([\d.]+)f;", MENU).group(1))
        text = float(re.search(r"const float ValueTextOffset = ([\d.]+)f;", MENU).group(1))
        arrow = float(re.search(r"const float RightArrowOffset = ([\d.]+)f;", MENU).group(1))
        longest = max(len("Close (Default)"), len("Custom"), len("5x (Default)"))
        width = longest * 17 * 0.62
        self.assertLess(text + width + 8, arrow, "the name ends before the right arrow")
        self.assertLess(arrow + 17, column, "the right arrow stays inside the panel")
        panel = float(re.search(r"const float PanelBaseWidth = ([\d.]+)f;", MENU).group(1))
        self.assertGreater(panel - column, 40 + len("No Spell Cooldown (Dungeon Crawler)") * 17 * 0.62, "labels end before the value column")

