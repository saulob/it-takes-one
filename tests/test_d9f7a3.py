"""D9F7A3 and E4B7D2: the Sneaky Bush case of ITO-S3WVL8 (May follows the bush Cody is), Disable Mole Detection, the noise bar on
the left in solo, the menu without the COMPANION section and shortcuts that depend only on a gamepad being connected. The shipped AngelScript functions
run through as_subset with faked engine objects; pins cover diffs, templates and docs. Runtime is tested manually.
"""
import re
import unittest
from types import SimpleNamespace as NS

import as_subset as subset
from helpers import ROOT, patcher, prepare_game
from test_coop_garden import MOLE, STEALTH, added, body, diff_of, patched
from test_f6b8d3 import CODY, MAY, MoleStealthHarness, harness, normalized, walk

SCRIPTS = ROOT / "mod" / "Script" / "ItTakesOne"


def source(name):
    return (SCRIPTS / name).read_text(encoding="utf-8").replace("\r\n", "\n")


CONFIG, MENU, GARDEN, PLANT, STATION, CONTROL, REPORT, CAPABILITY = (
    source(n) for n in ("ItoConfig.as", "ItoMenu.as", "ItoGarden.as", "ItoGardenPlant.as", "ItoStation.as", "ItoControl.as",
                        "ItoReport.as", "ItoCompanionCapability.as"))
FORMS = source("ItoGardenForms.as")

class WidgetHarness:
    """The shipped ItoPlace of the noise-bar widget with a recording widget behind it."""

    def __init__(self, solo=True, cheat=False):
        self.solo, self.cheat = solo, cheat
        self.translations, self.opacities = [], []
        text = patched(STEALTH).replace("private void", "void").replace("const float ItoSoloBarX", "ItoSoloBarX").replace("const float ItoSoloBarRise", "ItoSoloBarRise")
        match = re.search(r"ItoSoloBarX = ([\d.]+)f;.*?ItoSoloBarRise = (-?[\d.]+)f;", patched(STEALTH), re.S)
        h = self
        scope = {
            "ItoSoloBarX": float(match.group(1)), "ItoSoloBarRise": float(match.group(2)),
            "ItoPlaced": subset.Vector(-1, -1), "ItoOpacity": 1.0,
            "ItoSolo": NS(ShouldAdapt=lambda obj, name: h.solo),
            "ItoConfig": NS(IsOn=lambda key: h.cheat),
            "FMath": NS(Abs=abs), "FVector2D": subset.Vector,
            "SetRenderTranslation": lambda shift: h.translations.append((shift.X, shift.Y)),
            "SetRenderOpacity": lambda value: h.opacities.append(value),
            "this": None,
        }
        self.calls, _ = subset.load(text, ["ItoPlace"], subset.Names("None", {"ItoConfig::DisableMoleDetection": "Text('x')"}), scope)

    def place(self, width, height):
        self.calls["ItoPlace"](subset.Vector(width, height))


class DisableMoleDetectionTests(unittest.TestCase):
    def test_off_keeps_the_original_noise_for_the_human_and_silences_the_companion(self):
        for human in (MAY, CODY):
            h = harness(human=human, cheat=False)
            walk(h, human)
            self.assertAlmostEqual(h.volume, 5.45, places=1, msg="the human is as loud as in the original")
            quiet = harness(human=human, cheat=False)
            walk(quiet, CODY if human == MAY else MAY)
            self.assertEqual(quiet.volume, 0, "the companion stays silent")

    def test_on_blocks_the_human_noise_at_its_source_for_both_characters(self):
        for human in (MAY, CODY):
            h = harness(human=human, cheat=True)
            walk(h, human, frames=600)
            self.assertEqual(h.volume, 0)
            walk(h, CODY if human == MAY else MAY, frames=600)
            self.assertEqual(h.volume, 0, "the companion is silent with the cheat as well")

    def test_a_noise_made_before_the_cheat_is_not_applied_later_and_switching_it_off_restores_the_original(self):
        h = harness(human=MAY, cheat=False)
        walk(h, MAY, frames=30)
        heard = h.volume
        self.assertGreater(heard, 0)
        h.cheat = True
        walk(h, MAY, frames=120)
        self.assertEqual(h.volume, heard, "nothing is added while it is on")
        h.cheat = False
        walk(h, MAY, frames=60)
        self.assertGreater(h.volume, heard, "the original noise is back at once")

    def test_the_meter_is_emptied_while_on_and_never_a_confirmed_defeat(self):
        text = patched(STEALTH)
        tick = body(text[text.index("class AMoleStealthManager"):], "void Tick(float DeltaTime)")
        self.assertLess(tick.index("if(bHasBeenDetected)"), tick.index("if (ItoDetectionDisabled()"), "a confirmed defeat is never undone")
        self.assertLess(tick.index("if(WaitingDetectionValidation)"), tick.index("if (ItoDetectionDisabled()"))
        self.assertLess(tick.index("if (ItoDetectionDisabled()"), tick.index("GetCodyDetectionSoundType()"), "emptied before this frame's noise")
        self.assertIn("ResetVolume();", tick[tick.index("if (ItoDetectionDisabled()"):][:200])
        h = harness(human=MAY, cheat=False)
        walk(h, MAY, frames=40)
        self.assertGreater(h.volume, 0)
        h.calls["ResetVolume"]()
        self.assertEqual(h.volume, 0)

    def test_a_mole_never_kills_a_human_it_cannot_hear_and_still_kills_a_loud_one(self):
        quiet = harness(human=MAY, cheat=True)
        quiet.calls["KilledByMole"](quiet.may, False, 0.0)
        self.assertEqual(quiet.sent, [])
        loud = harness(human=MAY, cheat=False)
        loud.calls["KilledByMole"](loud.may, False, 0.0)
        self.assertEqual(loud.sent, [MAY])

    def test_multiplayer_and_other_chapters_are_untouched(self):
        h = harness(human=MAY, active=False, cheat=True)
        walk(h, MAY)
        walk(h, CODY)
        self.assertGreater(h.volume, 10, "without a solo session both characters count as in the original")
        text = added(STEALTH) + added(MOLE)
        for word in ("InfiniteHealth", "GodMode", "Mute", "SetVolume", "Invincible"):
            self.assertNotIn(word, text, "the cheat touches no audio, no health and no puzzle")

    def test_the_sleeping_moles_ignore_the_human_only_with_the_cheat(self):
        mole = patched(MOLE)
        calls, _ = subset.load(mole.replace("private bool", "bool"), ["ItoIgnores"],
                               subset.Names("None", {"ItoConfig::DisableMoleDetection": "Text('x')"}),
                               {"ItoSolo": NS(ShouldAdapt=lambda obj, name: True, IsCompanion=lambda p: p == "companion", IsHuman=lambda p: p == "human"),
                                "ItoConfig": NS(IsOn=lambda key: self.cheat), "this": None})
        self.cheat = False
        self.assertFalse(calls["ItoIgnores"]("human"), "the original rule for the human")
        self.assertTrue(calls["ItoIgnores"]("companion"))
        self.cheat = True
        self.assertTrue(calls["ItoIgnores"]("human"))

    def test_the_cheat_is_a_movement_toggle_off_by_default_with_its_own_variable(self):
        self.assertIn('Toggle("MOVEMENT", DisableMoleDetection, "Disable Mole Detection (Garden)", 0)', CONFIG)
        self.assertLess(CONFIG.index("InfiniteSpinnerFlight, \"Infinite Spinner"), CONFIG.index("DisableMoleDetection, \"Disable"))
        text = prepare_game.render_config(dict(prepare_game.load_profiles()["defaults"]["settings"]), "test")
        self.assertIn('CVar_ItoDisableMoleDetection("ItTakesOne.DisableMoleDetection", 0,', text, "always off at start")
        self.assertNotIn("{{", text)
        reset = body(CONFIG, "void ResetToDefaults(")
        self.assertIn("SetValue(Option.Key, Option.Default, Source);", reset, "Reset to Defaults turns it off with the other options")


class NoiseBarTests(unittest.TestCase):
    def test_solo_moves_the_bar_to_the_left_between_five_and_eight_percent_at_every_resolution(self):
        for width, height in ((1280, 720), (1920, 1080), (2560, 1440), (3840, 2160), (3440, 1440), (5120, 1440), (1024, 768)):
            h = WidgetHarness()
            h.place(width, height)
            shift_x, shift_y = h.translations[-1]
            centre = width * 0.5 + shift_x
            self.assertGreaterEqual(centre / width, 0.05, f"{width}x{height}")
            self.assertLessEqual(centre / width, 0.08, f"{width}x{height}")
            self.assertLess(abs(shift_y / height), 0.15, "the bar keeps its place in the vertical middle of the screen")

    def test_the_bar_returns_to_the_original_centre_outside_solo(self):
        h = WidgetHarness(solo=False)
        h.place(1920, 1080)
        self.assertEqual(h.translations, [(0.0, 0.0)])
        h.solo = True
        h.place(1920, 1080)
        self.assertNotEqual(h.translations[-1], (0.0, 0.0))
        h.solo = False
        h.place(1920, 1080)
        self.assertEqual(h.translations[-1], (0.0, 0.0), "restored the moment the solo session ends")

    def test_a_viewport_change_moves_it_again_and_a_steady_frame_sets_nothing(self):
        h = WidgetHarness()
        h.place(1920, 1080)
        h.place(1920, 1080)
        self.assertEqual(len(h.translations), 1, "no widget write on a steady frame")
        h.place(2560, 1440)
        self.assertEqual(len(h.translations), 2)

    def test_the_cheat_hides_only_the_meter_and_only_in_solo(self):
        h = WidgetHarness(cheat=True)
        h.place(1920, 1080)
        self.assertEqual(h.opacities, [0.0])
        h.cheat = False
        h.place(1920, 1080)
        self.assertEqual(h.opacities, [0.0, 1.0], "shown again as soon as it is off")
        multiplayer = WidgetHarness(solo=False, cheat=True)
        multiplayer.place(1920, 1080)
        self.assertEqual(multiplayer.opacities, [], "the original widget is never hidden outside solo")

    def test_the_original_widget_is_repositioned_not_duplicated(self):
        text = added(STEALTH)
        self.assertIn("SetRenderTranslation(Shift);", text)
        self.assertIn("SetRenderOpacity(Opacity);", text)
        self.assertNotIn("AddFullscreenWidget", text)
        self.assertNotIn("CreateWidget", text)
        self.assertIn("ItoPlace(MyGeometry.GetLocalSize());", text)


class ShortcutTests(unittest.TestCase):
    @staticmethod
    def calls():
        enums = subset.enums(MENU)
        calls, _ = subset.load(MENU, ["CommandXbox", "CommandPlayStation", "Shortcut", "Footer"], subset.Names("ItoMenu", enums))
        return calls, {name: enums["EItoMenuAction::" + name] for name in ("Nothing", "Recall", "Switch", "Assist", "Reset", "Close")}

    def rows(self, gamepad, slot=1, switches=True):
        calls, action = self.calls()
        return {name: calls["Shortcut"](action[name], gamepad, slot, switches) for name in ("Recall", "Switch", "Assist", "Close", "Reset")}

    def footer(self, gamepad):
        calls, _ = self.calls()
        lines = subset.Array()
        calls["Footer"](gamepad, lines)
        return list(lines)

    def test_keyboard_and_mouse_only_shows_the_keyboard_and_no_button_anywhere(self):
        rows = self.rows(False)
        self.assertEqual(rows, {"Recall": "F6", "Switch": "F7", "Assist": "", "Close": "F10 / Esc", "Reset": ""})
        self.assertEqual(self.footer(False), ["Arrows / mouse: select and change", "Enter / click: confirm", "F10 / Esc: close", "", "Open: F10"])
        text = " ".join(list(rows.values()) + self.footer(False))
        for word in ("LB", "RB", "L1", "View", "Touchpad", "D-pad", "Cross", "Circle", "L3", "R3", " A ", " B"):
            self.assertNotIn(word, text)

    def test_any_gamepad_shows_the_xbox_and_playstation_names_together(self):
        self.assertEqual(self.rows(True), {"Recall": "F6 / LB / L1", "Switch": "F7 / View / Touchpad", "Assist": "LB + View / L1 + Touchpad",
                                          "Close": "F10 / Esc / B / Circle", "Reset": ""})
        self.assertEqual(self.footer(True), ["Arrows / D-pad / mouse: select and change", "Enter / A / Cross / click: confirm",
                                             "F10 / Esc / B / Circle: close", "", "Open: F10 or hold L3 + R3"])

    def test_assist_puzzle_has_no_keyboard_shortcut_so_it_has_no_row_without_a_gamepad(self):
        self.assertEqual(self.rows(False)["Assist"], "")
        self.assertIn("if (Binding.IsEmpty())\n\t\t\treturn;", body(MENU, "void AddShortcut("))
        self.assertNotIn("RequestAssistPuzzle", MENU)

    def test_the_remapped_command_and_a_disabled_view_follow_the_settings(self):
        self.assertEqual(self.rows(True, slot=2)["Recall"], "F6 / RB / R1")
        self.assertEqual(self.rows(True, slot=3)["Assist"], "LS + View / L3 + Touchpad")
        self.assertEqual(self.rows(True, slot=0)["Recall"], "F6", "the command button is switched off")
        self.assertEqual(self.rows(True, slot=0)["Assist"], "")
        self.assertEqual(self.rows(True, switches=False)["Switch"], "F7", "View no longer switches")
        self.assertEqual(self.rows(False, slot=2)["Recall"], "F6", "no button name without a gamepad")

    def test_only_a_connected_gamepad_decides_never_the_last_device_used(self):
        connected = body(CONTROL, "bool GamepadConnected(")
        self.assertIn("ItoLobby::FindHumanForGameplay(Lobby::GetLobby())", connected)
        self.assertIn("GamepadIdOf(Human) != NoController", connected)
        self.assertIn("Human.TakesInputFromControllerId(ControllerId)", body(CONTROL, "int GamepadIdOf("))
        for word in ("GetControllerType", "IsUsingGamepad", "GetMostLikelyControllerType", "MouseMove"):
            self.assertNotIn(word, connected + body(MENU, "void RefreshShortcuts(") + body(MENU, "void BuildRows("))
        self.assertFalse((SCRIPTS / "ItoPrompts.as").exists(), "the family module is gone")

    def test_connecting_or_disconnecting_updates_the_open_menu_twice_a_second_at_most(self):
        refresh = body(MENU, "void RefreshShortcuts(")
        self.assertIn("Time::GetRealTimeSeconds() < NextPadCheck", refresh)
        self.assertIn("NextPadCheck = Time::GetRealTimeSeconds() + PadCheckInterval;", refresh)
        self.assertIn("if (bConnected == bGamepad)\n\t\t\treturn;", refresh)
        self.assertIn("BuildRows();", refresh, "the rows follow the device; Assist Puzzle appears or disappears")
        self.assertIn("ItoMenu::IndexOfIdentity(Rows, Keep)", refresh, "the selected option stays selected")
        self.assertIn("RefreshShortcuts();", body(MENU, "void Tick(FGeometry MyGeometry, float InDeltaTime)"))
        self.assertIn("const float PadCheckInterval = 0.5f;", MENU)
        self.assertIn("bGamepad = ItoControl::GamepadConnected();", body(MENU, "void BuildRows("))

    def test_the_longest_shortcuts_do_not_overlap_their_names_at_the_menu_width(self):
        const = {name: float(value) for name, value in re.findall(r"const float (\w+) = ([\d.]+)f;", MENU)}
        right = const["PanelBaseWidth"] - const["ValueColumn"] - const["ShortcutGap"]
        for label, shortcut in (("Recall Companion", "F6 / LB / L1"), ("Switch Character", "F7 / View / Touchpad"),
                                ("Assist Puzzle", "LB + View / L1 + Touchpad"), ("Close Menu", "F10 / Esc / B / Circle")):
            label_end = 40.0 + len(label) * 17 * 0.55
            start = right - len(shortcut) * const["ShortcutPoints"] * 0.62
            self.assertLess(label_end + 8.0, start, label)
        self.assertEqual(const["PanelBaseWidth"], 940.0, "the menu is no wider than before")


class MenuLayoutTests(unittest.TestCase):
    def build(self):
        from test_f6b8d3 import menu_rows
        calls, rows, _, _ = menu_rows()
        return calls, rows

    def test_the_final_structure(self):
        _, rows = self.build()
        layout = []
        for row in rows:
            if row.Kind == 0:
                layout.append([row.Text])
            else:
                layout[-1].append(row.Text)
        self.assertEqual(layout, [
            ["ACTION SHORTCUTS", "Recall Companion", "Switch Character", "Assist Puzzle"],
            ["MOVEMENT", "Infinite Jump", "Jump Height", "Air Dash Multiplier", "Movement Speed", "Walk Through Walls (No Clip)",
             "Infinite Spinner Flight (Hopscotch)", "Disable Mole Detection (Garden)"],
            ["PLAYER", "Infinite Health", "Damage Multiplier", "No Spell Cooldown (Dungeon Crawler)", "Fast Ultimate Recharge (Dungeon Crawler)"],
            ["GENERAL", "Reset to Defaults", "Close Menu"],
        ])
        self.assertNotIn('"COMPANION"', MENU)
        self.assertNotIn('"COMPANION"', CONFIG)

    def test_the_menu_opens_on_infinite_jump_and_navigation_wraps_over_every_selectable_row(self):
        calls, rows = self.build()
        first = calls["FirstSelectable"](rows)
        self.assertEqual(rows[first].Text, "Infinite Jump")
        self.assertEqual(calls["NextSelectable"](rows, first, -1), len(rows) - 1, "up from the first row wraps onto Close Menu")
        position, seen = first, []
        for _ in range(len([r for r in rows if r.Kind in (1, 2)])):
            seen.append(position)
            position = calls["NextSelectable"](rows, position, 1)
        self.assertEqual(position, first)
        self.assertEqual(len(set(seen)), len(seen))
        self.assertTrue(all(rows[i].Kind in (1, 2) for i in seen))

    def test_opening_never_runs_recall(self):
        build = body(MENU, "void BuildRows(")
        for word in ("RunAction", "Defer(", "Activate(", "Recall"):
            self.assertNotIn(word, build)
        up = body(MENU, "FEventReply OnKeyUp(")
        self.assertIn("IsAccept(Key) && bAcceptDown", up, "a release without its own press in the menu confirms nothing")
        down = body(MENU, "FEventReply OnKeyDown(")
        self.assertIn("ItoMenu::IsOpeningPress(KeyName)", down)
        self.assertLess(down.index("IsOpeningPress"), down.index("bAcceptDown = true;"))
        self.assertNotIn("RunPending", MENU)

    def test_the_title_and_the_subtitle(self):
        self.assertIn('"IT TAKES ONE"', MENU)
        self.assertIn('"MOD MENU"', MENU)
        self.assertNotIn("COMPANION & GAMEPLAY SETTINGS", MENU)

    def test_the_footer_has_five_lines(self):
        self.assertEqual(len(re.findall(r'Lines\.Add\(', body(MENU, "void Footer("))), 5)


def cover_harness(bush=True, soil=True):
    """The shipped CoverBush with the bush, its soil and the coop task recorded."""
    posted = []
    state = NS(bush=bush, soil=soil, location=(-19452.0, 6276.0, -54040.0), station="BP_SubmersibleSoil_SneakyBush_3", left=[])

    class Bush:
        @property
        def ActorLocation(self):
            return state.location

        @property
        def ActivatingSoil(self):
            return "BP_SubmersibleSoil_SneakyBush_3" if state.soil else None

    scope = {
        "SneakyBushOf": lambda player: Bush() if state.bush else None,
        "ItoCoopTask": NS(Post=lambda *args: posted.append(args)),
        "ItoAssist": NS(StationAnchor=lambda: state.station, LeavePosition=lambda why: (state.left.append(why), setattr(state, "station", None))),
        "CoverFamily": "GardenAbilityCover", "CoverReach": 300.0,
    }
    calls, _ = subset.load(GARDEN, ["CoverBush"],
                           subset.Names("ItoGarden", {}), scope)
    return calls["CoverBush"], posted, state


class SneakyBushFollowTests(unittest.TestCase):
    """ITO-S3WVL8, log 076 #00404-#00543: Cody is the bush, May the companion."""

    MAY_AT = (-19462.0, 6275.0, -54018.0)

    def test_the_bush_has_no_fixed_station_for_the_companion_left_beside_it(self):
        holds = []
        scope = {
            "ItoGardenPlant": NS(IsSneakyBush=lambda player: player == "cody"),
            "ItoAssist": NS(SeparatedPuzzle=lambda: (_ for _ in ()).throw(AssertionError("the generic step search ran")), HoldPosition=lambda *a: holds.append(a),
                            LeavePosition=lambda why: holds.append(("leave", why))),
            "ItoSolo": NS(IsSessionActive=lambda: True), "IsPlayerDead": lambda p: False,
            "ItoLog": NS(Info=lambda *a: None, PlayerName=lambda p: "May", Location=lambda v: ""),
            "ItoMechanisms": NS(), "UObject": lambda: None,
        }
        text = STATION.replace("UObject Anchor;", "UObject Anchor = None;")
        calls, _ = subset.load(text, ["PuzzleStep", "LeaveBehind"], subset.Names("ItoStation", {}), scope)
        may = NS(OtherPlayer="cody", ActorLocation=self.MAY_AT)
        self.assertEqual(calls["PuzzleStep"](may, None, ""), "")
        for _ in range(4):
            calls["LeaveBehind"](may)
        self.assertEqual([h[0] for h in holds], ["leave"] * 4, "every switch to Cody releases May and never holds the soil")
        self.assertFalse([h for h in holds if h[0] != "leave"])

    def test_the_inverse_case_still_looks_for_a_puzzle_step(self):
        scope = {
            "ItoGardenPlant": NS(IsSneakyBush=lambda player: False), "ItoJoy": NS(IsFight=lambda: False), "ItoAttic": NS(IsBusy=lambda: False), "UObject": lambda: None,
            "ItoCoop": NS(SeatOf=lambda *_: "", FrogRider="frog rider"),
            "ItoAssist": NS(SeparatedPuzzle=lambda: (_ for _ in ()).throw(RuntimeError("generic search"))),
        }
        calls, _ = subset.load(STATION, ["PuzzleStep"], subset.Names("ItoStation", {}), scope)
        with self.assertRaises(RuntimeError):
            calls["PuzzleStep"](NS(OtherPlayer="may"), None, "")

    def test_may_is_posted_on_the_live_bush_not_on_the_soil_it_grew_from(self):
        cover, posted, state = cover_harness()
        self.assertTrue(cover("cody"))
        soil, family, doing, ending, waits, location, reach, moving, priority = posted[-1]
        self.assertEqual(family, "GardenAbilityCover")
        self.assertEqual(location, state.location, "the live bush position, 3247 uu from the soil in log 076 #00543")
        self.assertEqual(soil, "BP_SubmersibleSoil_SneakyBush_3", "the task is keyed by the soil, its place is the bush")
        self.assertTrue(moving, "a place that follows the bush")
        self.assertLess(reach, 600.0, "inside the cover radius, hysteresis 600/700")
        self.assertLessEqual(reach, 300.0)

    def test_a_station_taken_on_the_soil_before_the_bush_existed_is_released_but_no_other(self):
        cover, posted, state = cover_harness()
        cover("cody")
        self.assertEqual(len(state.left), 1, "log 076 #00339: May waited at the soil while Cody went in; the bush is the work now")
        cover("cody")
        self.assertEqual(len(state.left), 1)
        cover, posted, state = cover_harness()
        state.station = "WallJumpVolume3_3"
        cover("cody")
        self.assertEqual(state.left, [], "a station of another puzzle is never released here")

    def test_the_station_follows_every_move_of_the_bush_and_ends_with_it(self):
        cover, posted, state = cover_harness()
        for step in range(6):
            state.location = (-19452.0 + step * 600.0, 6276.0 + step * 120.0, -54040.0)
            self.assertTrue(cover("cody"))
            self.assertEqual(posted[-1][5], state.location)
        count = len(posted)
        state.bush = False
        self.assertFalse(cover("cody"), "no bush: nothing is posted and the walking follow resumes")
        self.assertEqual(len(posted), count)
        cover, posted, state = cover_harness(soil=False)
        self.assertFalse(cover("cody"), "a bush with no soil behind it is not a tunnel interaction")

    def test_the_cover_reach_stays_inside_the_original_cover_radius(self):
        reach = float(re.search(r"const float CoverReach = ([\d.]+)f;", GARDEN).group(1))
        self.assertLessEqual(reach * 2, 600.0, "a safety margin of half the radius")
        self.assertGreaterEqual(reach, 150.0, "wide enough not to trail Cody's every step")

    def test_only_the_companion_may_takes_the_cover_task_and_the_inverse_case_keeps_drive_plant(self):
        tick = body(GARDEN, "void TickActive(") if "void TickActive(" in GARDEN else GARDEN
        line = re.search(r"Player\.IsCody\(\) \? \((.*?)\) : \((.*)\)\)\)", tick)
        self.assertIsNotNone(line)
        self.assertIn("DrivePlant(Human, Now)", line.group(1))
        self.assertNotIn("CoverBush", line.group(1))
        self.assertIn("CoverBush(Human)", line.group(2) + ")")
        self.assertIn("RideMushroom(Human, Now)", line.group(2))

    def test_the_task_is_not_a_generic_follow_a_recall_or_a_hold(self):
        text = body(GARDEN, "bool CoverBush(")
        for word in ("HoldPosition", "ItoRecall", "Regroup", "Teleport", "SetActorLocation"):
            self.assertNotIn(word, text)
        self.assertEqual(text.count("ItoCoopTask::Post("), 1)

    def test_the_station_review_changed_only_the_proven_bush_case(self):
        self.assertEqual(STATION.count("IsSneakyBush("), 1)
        self.assertIn("bool IsSneakyBush(", PLANT)
        self.assertIn('FormName(PlantOf(Player)) == "Sneaky Bush"', PLANT)

    def test_the_plant_helper_runs_on_the_real_class_names(self):
        for name, expected in (("BP_SneakyBush_C", True), ("BP_Beanstalk_C", False), ("BP_Dandelion_C", False), ("BP_TurretPlant_C", False), ("", False)):
            scope = {"System": NS(GetDisplayName=lambda cls: subset.Text(cls)), "PlantOf": lambda player: NS(Class=name) if name else None}
            calls, _ = subset.load(PLANT, ["FormName", "IsSneakyBush"], subset.Names("ItoGardenPlant", {}), scope)
            self.assertEqual(calls["IsSneakyBush"]("cody"), expected, name)


class SoloSettingsTests(unittest.TestCase):
    def test_the_away_distance_is_a_fixed_reference_no_stored_value_can_move(self):
        self.assertIn("const int AwayDistanceReference = 450;", CONFIG)
        self.assertIn("return float(ItoConfig::AwayDistanceReference);", body(CAPABILITY, "float NearDistance("))
        self.assertNotIn("CompanionNear", CONFIG + CAPABILITY + CONTROL + MENU)
        self.assertNotIn("CompanionNear", (ROOT / "mod" / "templates" / "ItoBuildConfig.as.in").read_text(encoding="utf-8"))
        text = prepare_game.render_config(dict(prepare_game.load_profiles()["defaults"]["settings"], companion_near=900), "test")
        self.assertNotIn("CompanionNear", text, "an old profile value reaches nothing")
        self.assertNotIn("companion_near", prepare_game.RUNTIME_SETTINGS)

    def test_dynamic_distance_and_speed_adjustments_are_still_there(self):
        for name in ("ChaseNear", "SprintDistance"):
            self.assertIn(name, CAPABILITY)
        self.assertIn("bQuietPace", CAPABILITY)

    def test_automation_stays_permanent(self):
        get = body(CONFIG, "int Get(")
        self.assertIn("AutomationOn(RawValue(Key), DevelopmentOverride())", get)


class DiagnosticsTests(unittest.TestCase):
    def test_the_report_names_the_bush_the_meter_the_cheat_and_the_shortcut_family(self):
        self.assertIn('Field(Id, "mole_tunnels", ItoGardenForms::CoverReport());', REPORT)
        self.assertIn('Field(Id, "shortcuts", ItoControl::GamepadConnected()', REPORT)
        cover = body(FORMS, "FString CoverReport(")
        for word in ("CurrentVolume", "CurrentSecondLifeVolume", "bHasBeenDetected", "DisableMoleDetection", "ActivatingSoil", "ActorLocation",
                     "GetDistanceTo(Bush)", "InsideBushSphereRadius", "(inside)", "(outside)"):
            self.assertIn(word, cover)

    def test_the_report_adds_no_permanent_overlay_line_and_no_log_spam(self):
        self.assertNotIn("CoverReport", source("ItoHud.as"))
        self.assertNotIn("GamepadConnected", source("ItoHud.as"))
        self.assertNotIn("ItoLog::Info", body(FORMS, "FString CoverReport("))


class PatchHygieneTests(unittest.TestCase):
    def test_the_patches_only_add_code_and_the_manifest_matches_them(self):
        for rel in (STEALTH, MOLE):
            for hunk in patcher.parse(diff_of(rel)):
                self.assertTrue(hunk.added)
        import json
        manifest = json.loads((ROOT / "mod" / "manifest.json").read_text(encoding="utf-8"))
        listed = {entry["patch"] for entry in manifest["patches"]}
        for rel in (STEALTH, MOLE):
            self.assertIn("patches/" + rel + ".diff", listed)
        self.assertFalse((ROOT / "mod" / "patches" / "Cake/LevelSpecific/Garden/MoleStealth/MoleStealthCheckpoint.as.diff").exists())


if __name__ == "__main__":
    unittest.main()
