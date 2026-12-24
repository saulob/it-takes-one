"""Vacuum fan lever rows (the stomach row of three and the weather vane pair): alternating airflow needs a second player.

The mirror reproduces the patch's row detection and mode decisions; script checks pin them in the patched AngelScript.
Compilation and in-engine behavior are validated manually in game.
"""
import math
import re
import unittest
from pathlib import Path

from helpers import REAL_GAME, ROOT, patcher

MOD = ROOT / "mod"
REL = "Cake/LevelSpecific/Shed/Vacuum/VerticalVacuum.as"
DIFF = (MOD / "patches" / (REL + ".diff")).read_text(encoding="utf-8")
ADDED = "\n".join(line for hunk in patcher.parse(DIFF) for line in hunk.added)
REMOVED = [line for hunk in patcher.parse(DIFF) for line in hunk.removed]
SOLO = (MOD / "Script" / "ItTakesOne" / "ItoSolo.as").read_text(encoding="utf-8")
ORIGINAL = REAL_GAME / "Nuts" / "Script" / REL


def body(text, signature):
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


def in_row(me, fans, my_mode="suck", modes=None):
    aligned = opposite = 0
    for index, fan in enumerate(fans):
        if fan is me or abs(fan[2] - me[2]) > 100.0:
            continue
        ax, ay = abs(fan[0] - me[0]), abs(fan[1] - me[1])
        if (ax < 100.0 and ay <= 2000.0) or (ay < 100.0 and ax <= 2000.0):
            aligned += 1
            if modes is not None and modes[index] != my_mode:
                opposite += 1
    return aligned >= 2 or opposite >= 1


class Fan:
    def __init__(self, location, mode):
        self.location, self.original, self.mode = location, mode, mode
        self.row = False
        self.checked = False

    def tick(self, others, solo):
        if not self.checked:
            self.checked = True
            rest = [o for o in others if o is not self]
            self.row = in_row(self.location, [o.location for o in rest], self.original,
                              [o.original if o.checked else o.mode for o in rest])
        if self.mode == "suck" and self.row and solo:
            self.mode = "blow"

    def lever(self, others, solo):
        if self.mode == "blow" and self.row and solo:
            return
        self.mode = "suck" if self.mode == "blow" else "blow"


def stomach():
    return [Fan((87800.0, 65700.0, 2736.0), "suck"), Fan((87800.0, 66600.0, 2736.0), "blow"), Fan((87800.0, 67500.0, 2736.0), "suck")]


class RowTests(unittest.TestCase):
    def test_three_fans_blow_together_in_solo(self):
        fans = stomach()
        for fan in fans:
            fan.tick(fans, True)
        self.assertEqual([fan.mode for fan in fans], ["blow"] * 3)

    def test_levers_cannot_flip_them_back_in_solo(self):
        fans = stomach()
        for _ in range(3):
            for fan in fans:
                fan.tick(fans, True)
                fan.lever(fans, True)
        self.assertEqual([fan.mode for fan in fans], ["blow"] * 3)

    def test_outside_solo_the_original_alternation_is_untouched(self):
        fans = stomach()
        for fan in fans:
            fan.tick(fans, False)
        self.assertEqual([fan.mode for fan in fans], ["suck", "blow", "suck"])
        for fan in fans:
            fan.lever(fans, False)
        self.assertEqual([fan.mode for fan in fans], ["blow", "suck", "blow"])

    def test_a_fan_that_was_re_enabled_after_a_respawn_is_corrected_again(self):
        fans = stomach()
        for fan in fans:
            fan.tick(fans, True)
        fans[0].mode = "suck"
        fans[0].tick(fans, True)
        self.assertEqual(fans[0].mode, "blow")

    def test_unrelated_fans_are_not_a_row(self):
        singles = [Fan((90118.0, 65025.0, -2550.0), "suck"), Fan((85520.0, 66600.0, 6588.0), "blow")]
        for fan in singles:
            fan.tick(singles, True)
            self.assertFalse(fan.row)
        self.assertEqual([fan.mode for fan in singles], ["suck", "blow"])

    def test_the_alternating_weather_vane_pair_blows_together_in_solo(self):
        for order in ((0, 1), (1, 0)):
            pair = [Fan((89250.0, 59150.0, 11300.0), "suck"), Fan((90800.0, 59150.0, 11300.0), "blow")]
            for index in order:
                pair[index].tick(pair, True)
            self.assertTrue(all(fan.row for fan in pair), "either fan may check first, even after its partner already turned")
            for fan in pair:
                fan.lever(pair, True)
                fan.tick(pair, True)
            self.assertEqual([fan.mode for fan in pair], ["blow", "blow"], "the lever no longer turns fan 4 into the killing suck of logs 017 and 018")

    def test_two_aligned_fans_with_the_same_flow_are_not_a_pair(self):
        same = [Fan((89250.0, 59150.0, 11300.0), "blow"), Fan((90800.0, 59150.0, 11300.0), "blow")]
        for fan in same:
            fan.tick(same, True)
            self.assertFalse(fan.row)

    def test_outside_solo_the_pair_alternates_as_the_original(self):
        pair = [Fan((89250.0, 59150.0, 11300.0), "suck"), Fan((90800.0, 59150.0, 11300.0), "blow")]
        for fan in pair:
            fan.tick(pair, False)
            fan.lever(pair, False)
        self.assertEqual([fan.mode for fan in pair], ["blow", "suck"])

    def test_the_real_level_has_the_stomach_row_and_the_weather_vane_pair(self):
        if not (REAL_GAME / "Nuts" / "Content" / "Paks").is_dir():
            self.skipTest("game not installed")
        import mechanism_catalog as mc
        import ue_assets
        paks = sorted((REAL_GAME / mc.PAK_DIR).glob("*.pak"))
        header, exports = ue_assets.read_asset(paks, "Nuts/Content/Maps/Shed/Vacuum/Vacuum_BP.umap")
        level = mc.analyze(ue_assets.Package(header, exports), "Nuts/Content/Maps/Shed/Vacuum/Vacuum_BP.umap", {})
        fans = {n: (a.location, "blow" if str(a.values.get("VacuumMode", "")).endswith("Blow") else "suck")
                for n, a in level.actors.items() if a.cls == "BP_VerticalVacuum_C"}
        rows = sorted(n for n, (location, mode) in fans.items()
                      if in_row(location, [f[0] for m, f in fans.items() if m != n], mode, [f[1] for m, f in fans.items() if m != n]))
        self.assertEqual(rows, ["BP_VerticalVacuum3_2", "BP_VerticalVacuum4", "BP_VerticalVacuum_Stomach1", "BP_VerticalVacuum_Stomach2",
                                "BP_VerticalVacuum_Stomach3"], "OilPit1 and BossBackpack stay single fans")


class PatchTests(unittest.TestCase):
    def test_the_patch_only_extends_the_original(self):
        self.assertEqual(patcher.is_extension_only(DIFF), [])
        self.assertEqual([line for line in REMOVED if line.strip()], [], "no original line is removed or rewritten")

    def test_the_patch_detects_rows_and_opposite_pairs(self):
        row = body(ADDED, "private bool ItoInLeverRow(")
        self.assertIn("bItoRow = Aligned >= 2 || Opposite >= 1;", row)
        self.assertIn("(Other.bItoRowChecked ? Other.ItoOriginalMode : Other.VacuumMode) != ItoOriginalMode", row)
        self.assertLess(row.index("ItoOriginalMode = VacuumMode;"), row.index("for (AActor Candidate : Fans)"), "its own original mode is kept before any partner reads it")

    def test_every_decision_is_gated_by_the_solo_session(self):
        holds = body(ADDED, "private bool ItoHoldsBlow(")
        self.assertIn('ItoSolo::ShouldAdapt(this, "VerticalVacuumRow")', holds)
        self.assertIn('Adaptation == "VerticalVacuumRow"', SOLO)
        keep = body(ADDED, "private void ItoKeepBlowing(")
        self.assertIn("!ItoHoldsBlow()", keep)

    def test_flow_indicator_and_levers(self):
        keep = body(ADDED, "private void ItoKeepBlowing(")
        self.assertIn("ChangeDirection();", keep)
        self.assertIn("DirectionLight.SetLightColor(FLinearColor(0.f, 1.f, 0.f));", keep)
        for fact in ("indicator green", "flow up for", "lift ", "kill trigger idle while blowing", "original "):
            self.assertIn(fact, keep)
        self.assertIn("if (VacuumMode == EVacuumMode::Blow && ItoHoldsBlow())", ADDED)
        self.assertIn("ItoKeepBlowing(DeltaTime);", ADDED)

    def test_checks_do_not_run_every_frame(self):
        keep = body(ADDED, "private void ItoKeepBlowing(")
        self.assertIn("ItoCheckTimer = 0.5f;", keep)
        self.assertIn("ItoLog::Limited(", ADDED)

    def test_original_force_kill_and_progression_code_is_untouched(self):
        for line in ("EnterKillTrigger", "KillPlayer(Player, DeathEffect)", "Player.SetCapabilityActionState(n\"VerticalVacuum\"", "OnEnteredExhaust"):
            self.assertNotIn(line, ADDED)
        manifest = (MOD / "manifest.json").read_text(encoding="utf-8")
        self.assertIn("Cake/LevelSpecific/Shed/Vacuum/VerticalVacuum.as", manifest)
        self.assertNotIn("VerticalVacuumCapability", manifest, "the lift force is the original's")
        for forbidden in ("Checkpoint", "SaveGame", "Invulnerab", "BlockCapabilities", "Death"):
            self.assertNotIn(forbidden, re.sub(r'"[^"\n]*"', '""', ADDED))

    def test_no_lever_interaction_or_input_is_required(self):
        for token in ("IsActioning", "WasActionStarted", "OneShotInteraction", "ItoControl", "RequestRecall"):
            self.assertNotIn(token, ADDED)

    def test_the_original_script_still_applies(self):
        if not ORIGINAL.is_file():
            self.skipTest("game not installed")
        original, _ = patcher.decode_script(ORIGINAL.read_bytes())
        patched = patcher.apply(original, DIFF)
        self.assertIn("ItoKeepBlowing", patched)
        self.assertIn("EnterKillTrigger", patched)
        self.assertEqual(original.count("void ChangeDirection()"), 1)


if __name__ == "__main__":
    unittest.main()
