"""Text rendering, the debug HUD, the F5-F10 hotkeys on any device and contextual puzzle identification.

These read the scripts as text; whether the font draws, the keyboard focus lands and the HUD shows are validated in game.
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

SCRIPTS = ROOT / "mod" / "Script" / "ItTakesOne"
TEXT = (SCRIPTS / "ItoText.as").read_text(encoding="utf-8")
HUD = (SCRIPTS / "ItoHud.as").read_text(encoding="utf-8")
REPORT_SRC = (SCRIPTS / "ItoReport.as").read_text(encoding="utf-8")
VEHICLES = (SCRIPTS / "ItoVehicles.as").read_text(encoding="utf-8")
MENU = (SCRIPTS / "ItoMenu.as").read_text(encoding="utf-8")
PUZZLE = (SCRIPTS / "ItoPuzzle.as").read_text(encoding="utf-8")
CONTEXT = (SCRIPTS / "ItoContext.as").read_text(encoding="utf-8")
CONTROL = (SCRIPTS / "ItoControl.as").read_text(encoding="utf-8")
CONFIG = (SCRIPTS / "ItoConfig.as").read_text(encoding="utf-8")
HOSE = (SCRIPTS / "ItoHoseAssist.as").read_text(encoding="utf-8")
TEMPLATE = (ROOT / "mod" / "templates" / "ItoBuildConfig.as.in").read_text(encoding="utf-8")
PROFILES = (ROOT / "config" / "profiles.json").read_text(encoding="utf-8")
PLAYER_DIFF = (ROOT / "mod" / "patches" / "Vino" / "Characters" / "PlayerCharacter.as.diff").read_text(encoding="utf-8")
POUND_DIFF = (ROOT / "mod" / "patches" / "Vino" / "Buttons" / "GroundPoundButton.as.diff").read_text(encoding="utf-8")


def body(text, signature):
    start = text.index(signature)
    open_at = text.index("{", start)
    depth = 0
    for index in range(open_at, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[open_at:index + 1]
    raise ValueError(signature)


class FontTests(unittest.TestCase):
    def test_fonts_are_property_initializers_with_a_umg_fallback(self):
        state = body(TEXT, "class UItoTextState")
        self.assertIn('UFont GameFont = Asset("/Game/GUI/Fonts/Poppins.Poppins");', state)
        self.assertIn('UFont EngineFont = Asset("/Engine/EngineFonts/Roboto.Roboto");', state)
        fallback = body(TEXT, "UFont DefaultWidgetFont(")
        self.assertIn("USpinBox::StaticClass().DefaultObject", fallback)
        self.assertIn("UComboBoxString::StaticClass().DefaultObject", fallback)
        for widget in (MENU, HUD):
            self.assertNotIn("Asset(", widget, "no font loaded from inside a function body")

    def test_the_font_choice_and_render_path_are_logged_once(self):
        resolve = body(TEXT, "UItoTextState Resolve(")
        self.assertIn("if (State == nullptr || State.bResolved)", resolve)
        self.assertIn("render path: WidgetBlueprint::DrawTextFormatted", resolve)
        self.assertIn("ItoLog::Warning(\"Text\", \"no font could be resolved", resolve)

    def test_text_is_never_drawn_without_a_font_and_has_a_floor_size(self):
        draw = body(TEXT, "void Draw(")
        self.assertIn("State.Font == nullptr", draw)
        self.assertIn("State.Font, Size, State.Typeface, Color", draw)
        self.assertIn("return FMath::Max(FMath::RoundToInt(Points * Unit), MinimumSize);", body(TEXT, "int PointSize("))

    def test_text_paints_in_its_own_layer_above_the_shapes(self):
        layer = body(TEXT, "class UItoTextLayer")
        self.assertIn("ESlateVisibility::HitTestInvisible", layer)
        self.assertIn("bIsFocusable = false", layer)
        self.assertIn("Source.PaintText(Context);", layer)
        self.assertIn("AddTextLayer(EHazeWidgetLayer::Menu, 201);", MENU)
        self.assertIn("SetWidgetZOrderInLayer(200);", MENU)
        self.assertIn("AddTextLayer(EHazeWidgetLayer::Gameplay, 51);", HUD)
        self.assertIn("RemoveTextLayer();", body(MENU, "void Restore("))
        self.assertIn("RemoveTextLayer();", body(HUD, "void Retire("))
        shapes = body(MENU, "void OnPaint(")
        self.assertNotIn("ItoText::Draw", shapes, "the shape pass draws no text")
        self.assertNotIn("Write(", shapes)
        self.assertIn("Write(", body(MENU, "void PaintText("))

    def test_menu_values_stay_explicit_on_off(self):
        self.assertIn('return Value != 0 ? "ON" : "OFF";', body(CONFIG, "FString ValueLabel("))
        self.assertNotIn("Checkbox", MENU)
        self.assertNotIn("CheckBox", MENU)


class MenuContentTests(unittest.TestCase):
    def test_every_option_and_action_is_listed(self):
        state = body(CONFIG, "UItoConfigState State(")
        registry = state.replace("DamageFactor()", body(CONFIG, "FItoOption DamageFactor("), 1)
        labels = re.findall(r'(?:Toggle|Choice)\("[A-Z]+", \w+, "([^"]+)"', registry)
        self.assertEqual(labels, ["Infinite Jump", "Jump Height", "Air Dash Multiplier", "Movement Speed", "Walk Through Walls (No Clip)", "Infinite Spinner Flight (Hopscotch)", "Disable Mole Detection (Garden)", "Infinite Health", "Damage Multiplier",
                                  "No Spell Cooldown (Dungeon Crawler)", "Fast Ultimate Recharge (Dungeon Crawler)"])
        sections = re.findall(r'(?:Toggle|Choice)\("([A-Z]+)"', registry)
        self.assertNotIn("DEBUG", sections)
        actions = re.findall(r'AddRow\(Rows, EItoMenuRow::Action, "([^"]+)"', MENU)
        self.assertEqual(actions, ["Reset to Defaults", "Close Menu"])
        self.assertEqual(re.findall(r'AddShortcut\(Rows, "([^"]+)"', MENU), ["Recall Companion", "Switch Character", "Assist Puzzle"])
        self.assertNotIn("EItoMenuAction::Report", MENU, "F5 alone requests a report; the menu has no Report row")
        self.assertNotIn("ItoReport", MENU)

    def test_debug_hud_stays_internal_and_on_by_default(self):
        self.assertNotIn('"Debug HUD"', CONFIG, "no menu row")
        self.assertIn('const FString DebugHud = "DebugHud";', CONFIG)
        self.assertIn("return CVar_ItoDebugHud.GetInt();", CONFIG)
        self.assertIn('CVar_ItoDebugHud("ItTakesOne.DebugHud", {{DEBUG_HUD}}', TEMPLATE)
        self.assertIn('"debug_hud": 1', PROFILES, "on during development; -DebugHud 0 hides it")
        self.assertNotIn("DebugHud", MENU, "not an F10 option")

    def test_hidden_hud_keeps_the_keys_and_reports_show_it(self):
        self.assertIn("ItoConfig::IsOn(ItoConfig::DebugHud)", HUD)
        self.assertIn("ItoReport::IsBusy()", HUD, "the report screenshot shows the HUD even when it is off")
        press = body(HUD, "bool Press(")
        for key in ("F5", "F6", "F7", "F10"):
            self.assertIn(f'"{key}"', HUD, key)
        self.assertNotIn('"F8"', HUD, "F8 no longer toggles Infinite Jump")
        self.assertNotIn("IsOn(ItoConfig::DebugHud)", press, "keys are read whether or not the HUD is drawn")


class HudTests(unittest.TestCase):
    def test_lines_use_real_data(self):
        lines = body(HUD, "TArray<FString> BuildLines(")
        for label in ("Human: ", " | Companion: ", "Puzzle: ", "Mechanism: ", "Adapter: ", "Mode: ", " | Owner: ", "Action: ", "Report: "):
            self.assertIn(f'"{label}', lines)
        self.assertIn("ItoHud::PlaceLine(Where.Checkpoint, Where.Section)", lines)
        self.assertIn("Puzzle.Evidence != EItoPuzzleEvidence::Nearby", lines, "a nearby mechanism is never shown as the identified puzzle")
        self.assertIn('Result.Add("Puzzle: " + ItoHud::PuzzleName(bPuzzle, Puzzle.Name));', lines)
        self.assertIn("ItoPuzzle::CurrentProgress()", lines)

    def test_top_left_compact_white_on_a_dark_translucent_box(self):
        paint = body(HUD, "void OnPaint(")
        self.assertIn("ItoText::Box(Context, 10.f * U, 10.f * U,", paint)
        self.assertIn("FLinearColor(0.f, 0.f, 0.f, 0.55f)", paint)
        text = body(HUD, "void PaintText(")
        self.assertIn("FLinearColor(1.f, 1.f, 1.f, 1.f)", text)
        self.assertIn("ItoText::PointSize(ItoHud::Points, U)", text)

    def test_rebuilt_on_change_not_every_frame(self):
        tick = body(HUD, "void Tick(")
        self.assertIn("ItoContext::Revision() != BuiltRevision || Time::GetRealTimeSeconds() - BuiltAt >= ItoHud::RebuildInterval", tick)
        self.assertIn("const float RebuildInterval = 0.5f;", HUD)
        for paint in (body(HUD, "void OnPaint("), body(HUD, "void PaintText(")):
            self.assertNotIn("Identify(", paint)
            self.assertNotIn("GetAllActorsOfClass", paint)

    def test_hidden_in_cutscenes_menus_and_loading(self):
        hidden = body(HUD, "FString HiddenReason(")
        for token in ("Game::IsInLoadingScreen()", "Gameplay::IsGamePaused()", "ItoMenu::IsOpen()", "ItoVehicles::IsCutscene(Human)"):
            self.assertIn(token, hidden)
        cutscene = body(VEHICLES, "bool IsCutscene(")
        for token in ("bIsControlledByCutscene", "GetActiveLevelSequenceActor()", "!IsSeated(Player)"):
            self.assertIn(token, cutscene)
        self.assertIn("const bool bShow = (bEnable || ItoReport::IsBusy()) && Why.IsEmpty();", body(HUD, "void Tick("),
                      "a report shows the HUD in its screenshot even with the option off")

    def test_present_for_the_human_only_and_removed_with_the_session(self):
        self.assertIn("+		AddCapability(n\"ItoHudCapability\");", PLAYER_DIFF)
        capability = body(HUD, "class UItoHudCapability")
        self.assertIn("if (!ItoSolo::IsHuman(Player))", capability)
        self.assertIn('ItoHud::Remove("the solo session ended");', capability)


class HotkeyTests(unittest.TestCase):
    def test_each_hotkey_runs_its_action_whatever_the_device(self):
        press = body(HUD, "bool Press(").replace("\r\n", "\n")
        for key, call in (("F5", "ItoReport::Request("), ("F6", "ItoRecall::Request(Device, true);"), ("F7", "ItoControl::RequestSwitch(Human);"),
                          ("F10", "ItoMenu::Open(")):
            self.assertRegex(press, rf'Key == "{key}"[^\n]*\)\n\t\t\t{re.escape(call)}')
        self.assertIn("ItoSolo::IsSessionActive()", press)
        self.assertIn("ItoControl::Routing()", press, "the log names the routing and the device")

    def test_both_paths_see_one_press_once(self):
        press = body(HUD, "bool Press(")
        self.assertIn("State.Pressed.Find(Key, Last) && Now - Last < SamePress", press)
        self.assertIn("const float SamePress = 0.25f;", HUD)

    def test_slate_path_handles_only_the_hotkeys_and_lets_the_rest_through(self):
        down = body(HUD, "FEventReply OnKeyDown(")
        self.assertIn("if (!ItoHotkeys::IsHotkey(Key))\n\t\t\treturn FEventReply::Unhandled();", down.replace("\r\n", "\n"))
        self.assertIn("if (!Event.IsRepeat())", down)
        self.assertIn("Event.GetControllerId()", down)
        self.assertIn("FEventReply::Unhandled()", body(HUD, "FEventReply OnKeyUp("))
        self.assertIn('return Key == "F5" || Key == "F6" || Key == "F7" || Key == "F10";', body(HUD, "bool IsHotkey("))

    def test_routed_keyboard_uses_the_mappings_one_press_at_a_time(self):
        tick = body(HUD, "void TickActive(")
        self.assertIn('ReadKey(n"ItoMenuKey", "F10", bMenuKey)', tick)
        self.assertIn('ReadKey(n"ItoReportKey", "F5", bReportKey)', tick)
        self.assertIn("if (bDown && !bWasDown)", body(HUD, "bool ReadKey("))

    def test_focus_is_scoped_to_the_keyboard_and_the_game_window(self):
        focus = body(HUD, "void UpdateFocus(")
        self.assertIn("if (!bMenuClosed && Now - FocusChecked < ItoHud::FocusInterval)", focus, "not per frame, except right after the F10 menu closed")
        self.assertIn("Widget::SetPlayerUIFocus(Keyboard, this);", focus)
        self.assertIn("Widget::IsAnyUserFocusGameViewportOrNone()", focus)
        self.assertIn("if (Report != FocusReport)", focus, "logged on change only")
        for forbidden in ("SetAllPlayerUIFocus", "GetAsyncKeyState", "RegisterHotKey", "SetWindowsHookEx", "OnInputTakenFromControllerId"):
            self.assertNotIn(forbidden, HUD + CONTROL)


class Pad:
    """Mirror of the View and command handling in UItoControlCapability.TickControlled, AssistChord and HandleCommand."""
    HOLD = 1.0

    def __init__(self):
        self.time = 0.0
        self.lb = self.view = False
        self.latched = False
        self.pressed = -1.0
        self.handled = False
        self.events = []

    def frame(self, lb, view, dt=1 / 60):
        was_view = self.view
        self.lb, self.view = lb, view
        if not view:
            self.latched = False
        if view and not was_view:
            if lb:
                self.latched = True
                if self.pressed < 0:
                    self.pressed = self.time
                self.handled = True
                self.events.append("assist")
            elif not self.latched:
                self.events.append("switch")
        self.command(lb)
        self.time += dt

    def command(self, down):
        if down:
            if self.pressed < 0:
                self.pressed = self.time
                self.handled = False
            if self.handled or self.time - self.pressed < self.HOLD:
                return
            self.handled = True
            self.events.append("release")
            return
        if self.pressed < 0:
            return
        self.pressed = -1.0
        if not self.handled:
            self.events.append("recall")

    def play(self, steps):
        """steps: list of (lb, view, seconds)."""
        for lb, view, seconds in steps:
            for _ in range(max(int(seconds * 60), 1)):
                self.frame(lb, view)
        return self.events


class AssistChordTests(unittest.TestCase):
    def test_the_chord_asks_for_one_assist_and_nothing_else(self):
        self.assertEqual(Pad().play([(True, False, 0.1), (True, True, 0.1), (True, False, 0.1), (False, False, 0.2)]), ["assist"])
        self.assertEqual(Pad().play([(True, False, 0.1), (True, True, 0.1), (False, True, 0.1), (False, False, 0.2)]), ["assist"],
                         "releasing LB first is no switch and no recall")

    def test_holding_the_chord_never_repeats_releases_or_switches(self):
        self.assertEqual(Pad().play([(True, False, 0.05), (True, True, 3.0), (False, False, 0.2)]), ["assist"])
        self.assertEqual(Pad().play([(True, False, 0.05), (True, True, 0.2), (False, True, 2.0), (False, False, 0.2)]), ["assist"])

    def test_each_new_chord_is_one_more_assist(self):
        steps = [(True, False, 0.05)] + [(True, True, 0.1), (True, False, 0.1)] * 3 + [(False, False, 0.2)]
        self.assertEqual(Pad().play(steps), ["assist"] * 3)

    def test_recall_switch_and_release_alone_are_unchanged(self):
        self.assertEqual(Pad().play([(True, False, 0.2), (False, False, 0.2)]), ["recall"])
        self.assertEqual(Pad().play([(True, False, 1.5), (False, False, 0.2)]), ["release"])
        self.assertEqual(Pad().play([(False, True, 0.2), (False, False, 0.2)]), ["switch"])
        self.assertEqual(Pad().play([(False, True, 0.2), (True, True, 0.2), (False, False, 0.2)]), ["switch", "recall"], "View first is a switch")

    def test_the_script_matches_the_mirror(self):
        tick = body(CONTROL, "void TickControlled(").replace("\r\n", "\n")
        self.assertIn("if (ItoControl::Has(State.Down, ItoControl::ButtonCommand) && CVar_ItoCompanionCommandKey.GetInt() > 0)\n\t\t\t\tAssistChord(State);\n"
                      "\t\t\telse if (State.bViewLatched)", tick)
        self.assertLess(tick.index("AssistChord(State);"), tick.index("HandleCommand("), "the chord marks the command handled before it is read")
        chord = body(CONTROL, "void AssistChord(")
        self.assertIn("State.bViewLatched = true;", chord, "View stays latched: no switch and no second assist")
        self.assertIn("bCommandHandled = true;", chord, "the command's own recall or release does not run")
        self.assertIn("if (CommandPressed < 0.f)\n\t\t\tCommandPressed = ItoControl::Now();", chord)
        self.assertIn("ItoControl::RequestAssistPuzzle(Player,", chord)
        command = body(CONTROL, "void HandleCommand(")
        self.assertIn("if (bCommandHandled || Now - CommandPressed < ItoControl::CommandHoldTime)\n\t\t\t\treturn;", command)
        self.assertIn("if (bCommandHandled)\n\t\t\treturn;", command)
        self.assertIn("const float CommandHoldTime = %.0f.f;" % Pad.HOLD, CONTROL)

    def test_no_report_from_the_chord(self):
        for name in ("void TickControlled(", "void AssistChord(", "void HandleCommand(", "void RequestAssistPuzzle("):
            self.assertNotIn("Report", body(CONTROL, name).replace("ReportButtons", "").replace("ReportSilence", ""), name)
        self.assertNotIn("ReportChord", CONTROL)
        press = body(HUD, "bool Press(")
        self.assertIn('Key == "F5"', press, "F5 and the menu stay the report paths")

    def test_the_request_names_the_puzzle_in_context(self):
        request = body(CONTROL, "void RequestAssistPuzzle(")
        self.assertIn("ItoPuzzle::Identify(Human, Puzzle)", request)
        self.assertIn("ItoAssist::RequestAssist(Source, Name);", request)
        self.assertNotIn("RequestAssistPuzzle", MENU, "the menu lists the chord; it never runs Assist Puzzle itself")
        self.assertIn('CommandXbox(Slot) + " + View / " + CommandPlayStation(Slot) + " + Touchpad"', MENU, "the menu shows the Assist Puzzle chord from the bindings")

    def test_hud_shows_the_assist_and_the_action(self):
        self.assertIn("return Context != nullptr ? Context.CurrentAction : \"\";", body(HUD, "FString Action("))
        self.assertIn('Result.Add("Failure: "', body(HUD, "TArray<FString> BuildLines("))
        report = body(REPORT_SRC, "void WriteContext(")
        for field in ("requested_action", "current_action", "interaction_state", "target", "aim", "assist_result", "assist_failure", "jumps", "health"):
            self.assertIn(f'Field(Id, "{field}"', report)


class IdentificationTests(unittest.TestCase):
    def test_evidence_order_never_distance_alone(self):
        identify = body(PUZZLE, "bool Identify(")
        order = [identify.index(token) for token in ("ItoAssist::CurrentMechanism()", "ItoPistonHold::Active()", "Context.Interaction != nullptr", "Nearby(Human)")]
        self.assertEqual(order, sorted(order))
        self.assertIn("Out.Evidence = EItoPuzzleEvidence::Nearby;", identify)
        self.assertIn('return "nearby only, not used";', body(PUZZLE, "FString EvidenceName("))

    def test_the_human_interaction_names_the_mechanism_through_the_catalog(self):
        self.assertIn("ItoContext::NoteInteraction(Player, this, \"ground pound\");", POUND_DIFF)
        target = body(PUZZLE, "AActor CatalogTarget(")
        self.assertIn("for (const FItoButtonActionRow& Row : Catalog.Actions)", target)
        self.assertIn("Time::GetRealTimeSeconds() - Context.InteractionTime < InteractionWindow", body(PUZZLE, "bool Identify("))

    def test_nearby_considers_catalog_mechanisms_only(self):
        near = body(PUZZLE, "AActor Nearby(")
        self.assertIn("!ItoMechanisms::HasStages(ItoMechanisms::PackageOf(Hose), Hose.Name.ToString())", near)
        self.assertIn("NearbyHeight", near)

    def test_dpad_acquisition_prefers_the_hose_of_the_held_piston(self):
        manual = body(HOSE, "void StartManual(")
        self.assertIn("ItoPistonHold::RideHose()", manual, "log 020: the D-pad took the weather vane hose during the piston launcher")

    def test_readable_names(self):
        def readable(name):
            words = [part for part in name.split("_") if part and part != "BP" and not part.isdigit()]
            if not words:
                return name
            core = words[-1]
            while len(core) > 1 and core[-1].isdigit():
                core = core[:-1]
            return "".join((" " if i and c.isupper() and not core[i - 1].isupper() else "") + c for i, c in enumerate(core))
        self.assertEqual(readable("BP_PistonLauncher_2"), "Piston Launcher")
        self.assertEqual(readable("BP_VacuumHose_PistonLauncher"), "Piston Launcher")
        self.assertEqual(readable("BP_GroundPoundButton6_17"), "Ground Pound Button")
        self.assertIn('return "Weather Vane / Rotating Chandelier";', body(PUZZLE, "FString NameOf("))
        self.assertIn('ActorName.ParseIntoArray(Parts, "_", true);', body(PUZZLE, "FString Readable("))

    def test_status_distinguishes_every_case(self):
        status = body(PUZZLE, "FString Status(")
        for text in ("companion stuck: ", "mechanism without adapter", "nearby mechanism, not used yet", "adaptation rejected: ", "adaptation active",
                     "adaptation completed: "):
            self.assertIn(text, status)
        self.assertIn("ItoContext::NoteRejection(", HOSE)
        self.assertIn("ItoContext::NoteCompleted(", HOSE)


if __name__ == "__main__":
    unittest.main()
