"""Build 060 name conflict and the audited shortcut set."""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import script_lint  # noqa: E402

SCRIPTS = ROOT / "mod" / "Script" / "ItTakesOne"


def script(name: str) -> str:
    return (SCRIPTS / name).read_text(encoding="utf-8")


class NameConflict(unittest.TestCase):
    def test_a_property_declared_twice_is_reported(self):
        source = "class UThing : UObject\n{\n\tbool bDead = false;\n\tTArray<float> Values;\n\tbool bDead = false;\n}\n"
        self.assertEqual(script_lint.duplicate_member_problems("x.as", source), ["x.as:5: 'bDead' is declared twice in UThing"])

    def test_locals_defaults_and_other_classes_may_repeat_a_name(self):
        source = ("class UA\n{\n\tbool bDead = false;\n\tvoid F()\n\t{\n\t\tbool bDead = true;\n\t}\n"
                  "\tvoid G()\n\t{\n\t\tbool bDead = true;\n\t}\n}\nstruct FB\n{\n\tbool bDead;\n}\n")
        self.assertEqual(script_lint.duplicate_member_problems("x.as", source), [])

    def test_the_mod_scripts_declare_each_property_once(self):
        for path in sorted(SCRIPTS.glob("*.as")):
            self.assertEqual(script_lint.duplicate_member_problems(path.name, path.read_text(encoding="utf-8")), [])

    def test_a_teleport_during_a_pending_respawn_stays_a_respawn(self):
        companion = script("ItoCompanionCapability.as")
        watch = companion[companion.index("void WatchHuman("):companion.index("bool AwaitingArrival()")]
        self.assertIn('NoteTransition("the human\'s respawn");', watch)
        self.assertIn('if (TransitionReason.StartsWith("the human\'s respawn"))', watch)
        self.assertIn('NoteTransition("a teleport of "', watch)
        self.assertNotIn("bRespawned", watch)


class Shortcuts(unittest.TestCase):
    def test_the_input_mappings_are_the_audited_set(self):
        text = (ROOT / "mod" / "input" / "WindowsInput.ini").read_text(encoding="utf-8")
        self.assertEqual(dict(re.findall(r'ActionName="(\w+)".*?,Key=(\w+)', text)), {
            "ItoView": "Gamepad_Special_Left", "ItoViewKey": "F7", "ItoRecallKey": "F6",
            "ItoDPadUp": "Gamepad_DPad_Up", "ItoDPadUpKey": "Up", "ItoDPadDown": "Gamepad_DPad_Down", "ItoDPadDownKey": "Down",
            "ItoDPadLeft": "Gamepad_DPad_Left", "ItoDPadLeftKey": "Left", "ItoDPadRight": "Gamepad_DPad_Right",
            "ItoDPadRightKey": "Right", "ItoReportKey": "F5", "ItoMenuKey": "F10",
            "ItoMenuChordLeft": "Gamepad_LeftThumbstick", "ItoMenuChordRight": "Gamepad_RightThumbstick"})

    def test_the_function_keys_read_from_the_hud_are_f5_f6_f7_f10(self):
        hud = script("ItoHud.as")
        hotkeys = hud[hud.index("bool IsHotkey("):hud.index("FString ActionOf(")]
        self.assertEqual(re.findall(r'"(F\d+)"', hotkeys), ["F5", "F6", "F7", "F10"])

    def test_report_puzzle_has_no_menu_row(self):
        self.assertNotIn("Report Puzzle", script("ItoMenu.as"))


if __name__ == "__main__":
    unittest.main()
