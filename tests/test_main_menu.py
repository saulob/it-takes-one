"""The main menu with the mod: no online row, everything else as the game made it, and the mod's own menu name.

The cooked menu of every version at hand is only read. How the menu looks and answers is validated manually in game.
"""
import json
import re
import unittest

from helpers import REAL_GAMES, ROOT, common, install_profile, patcher, prepare_game

import overlay
import script_lint
import ue_assets
import ue_kismet

MOD = ROOT / "mod"
SCRIPT = "Nuts/Script/Rice/MainMenu/MainMenuWidget.as"
MENU = "Nuts/Content/GUI/MainMenu/WBP_MainMenu.uasset"
MODULE = (MOD / "Script/ItTakesOne/ItoMainMenu.as").read_text(encoding="utf-8")
ENTRY = next(entry for entry in json.loads((MOD / "manifest.json").read_bytes())["patches"] if entry["path"] == SCRIPT)
GAMES = [game for game in REAL_GAMES if (game / install_profile.EXE).is_file()]
KEPT = ("PlayLocal", "Options", "Accessibility", "Credits", "Quit")


class ScriptTests(unittest.TestCase):
    def test_every_form_only_adds_the_same_two_lines(self):
        for form in (ENTRY, *ENTRY["variants"]):
            hunks = patcher.parse((MOD / form["patch"]).read_text(encoding="utf-8"))
            self.assertEqual([line for hunk in hunks for line in hunk.removed], [])
            self.assertEqual([line.strip() for hunk in hunks for line in hunk.added], ["import ItTakesOne.ItoMainMenu;", "ItoMainMenu::HideOnlinePlay(this);"])

    def test_the_row_is_found_by_its_internal_name_and_collapsed(self):
        self.assertIn('OnlineRow = "PlayOnline"', MODULE)
        self.assertIn("SetVisibility(ESlateVisibility::Collapsed)", MODULE)
        for text in ("GetText", "Play Online", "RemoveFromParent", "Hidden)", "SetIsEnabled"):
            self.assertNotIn(text, MODULE)

    def test_without_the_solo_setting_the_menu_is_the_original_one(self):
        self.assertLess(MODULE.index("if (!ItoSolo::IsEnabled() || Row.GetName() != OnlineRow)"), MODULE.index("SetVisibility"))
        self.assertIn("ItoMainMenu::HideOnlinePlay", script_lint.GATED_ENTRY_POINTS)

    def test_the_log_line_is_not_taken_for_the_open_menu(self):
        import start_watch
        self.assertIsNone(start_watch.EVENT_MENU.match(re.search(r'"Menu", "([^"]+)"', MODULE)[1]))


@unittest.skipUnless(GAMES, "game not installed")
class CookedMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.menus = {game: ue_assets.Package(*ue_assets.read_asset(ue_assets.mounted(game / overlay.PAK_FOLDER), MENU)) for game in GAMES}

    def rows(self, menu):
        return {export["name"] for export in menu.exports if menu.object_name(export["class"]) == "WBP_MainMenuRow_C"}

    def test_the_row_and_the_ones_that_stay_exist_in_every_version(self):
        for game, menu in self.menus.items():
            with self.subTest(str(game)):
                self.assertLessEqual({"PlayOnline", *KEPT}, self.rows(menu))

    def statements(self, menu, name):
        index = next(i for i, export in enumerate(menu.exports, 1) if export["name"] == name and menu.object_name(export["class"]) == "Function")
        return ue_kismet.function_statements(menu, index)

    def run_from(self, menu, name, offset, count):
        """The first statements run from an offset on, unconditional jumps followed."""
        by_offset = {statement.offset: statement for statement in self.statements(menu, name)}
        order, taken = sorted(by_offset), []
        while len(taken) < count:
            statement = by_offset[offset]
            if statement.op == 0x06:
                offset = statement.target
                continue
            taken.append(repr(statement))
            offset = order[order.index(offset) + 1]
        return taken

    def test_showing_the_menu_reaches_every_row_before_anything_can_be_chosen(self):
        for game, menu in self.menus.items():
            with self.subTest(str(game)):
                entry = next(int(call[1]) for call in (re.search(r"ExecuteUbergraph_WBP_MainMenu'.*value=(\d+)", repr(statement)) for statement in self.statements(menu, "Show")) if call)
                shown = self.run_from(menu, "ExecuteUbergraph_WBP_MainMenu", entry, 4)
                self.assertIn("/Script/Angelscript.MainMenuWidget.Show", shown[0])
                self.assertIn("WBP_MainMenuRow_C", shown[2])
                self.assertIn("'ResetAllButtonsForSound'", shown[3])
                self.assertIn("op=39", shown[3])
                self.assertIn("'ResetForSound'", repr(self.statements(menu, "ResetAllButtonsForSound")))

    def test_the_menu_never_shows_the_row_again_by_itself(self):
        for game, menu in self.menus.items():
            with self.subTest(str(game)):
                layout = next(i for i, export in enumerate(menu.exports, 1) if menu.object_name(export["class"]) == "WidgetBlueprintGeneratedClass")
                bindings = menu.properties(layout)["Bindings"]
                self.assertIn(b"Quit\0", bindings)
                self.assertNotIn(b"PlayOnline\0", bindings)
                for index, export in enumerate(menu.exports, 1):
                    if menu.object_name(export["class"]) != "Function":
                        continue
                    for statement in ue_kismet.function_statements(menu, index):
                        text = repr(statement)
                        self.assertFalse("'PlayOnline'" in text and "'SetVisibility'" in text, f"{export['name']} {statement.offset}")

    def test_the_patched_row_hides_itself_when_the_menu_prepares_it(self):
        for game in GAMES:
            with self.subTest(str(game)):
                data = (game / SCRIPT).read_bytes()
                form = patcher.for_original(ENTRY, common.sha256_bytes(data))
                text = patcher.decode_script(prepare_game.apply_recorded(data, {**form, "path": SCRIPT}))[0]
                places = [text.index(part) for part in ("class UMainMenuButtonWidget", "void ResetForSound()", "ItoMainMenu::HideOnlinePlay(this);", 'n"ResetCanPlaySound"', "class UMainMenuWidget")]
                self.assertEqual(places, sorted(places))


if __name__ == "__main__":
    unittest.main()
