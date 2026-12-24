"""Two red grinder buttons in The Shed: Awakening.

The level script (Awakening_BP, read from the cooked bytecode) handles each button's Completed event: it sets that
button's flag, starts the grinder when both buttons report IsButtonGroundPounded(), and otherwise, after ping + 1 s,
clears the flag and calls ResetButton(). The pair is not registered by name: tools/mechanism_catalog.py derives it from
that test in the bytecode. LevelModel reproduces the rule to check the adaptation's sequence; it is not proof of
in-engine behavior. The read-only tests derive the pair from the installed game's assets.
"""
import unittest

from helpers import REAL_GAME, ROOT, patcher

import mechanism_catalog
import ue_assets

MOD = ROOT / "mod"
PAIRS = (MOD / "Script" / "ItTakesOne" / "ItoGroundPoundPairs.as").read_text(encoding="utf-8")
PATCH = (MOD / "patches" / "Vino" / "Buttons" / "GroundPoundButton.as.diff").read_text(encoding="utf-8")
ADDED = "\n".join(line for hunk in patcher.parse(PATCH) for line in hunk.added)
AWAKENING = "/Game/Maps/Shed/Awakening/Awakening_BP"
CATALOG_PAIRS = [(AWAKENING, "BP_GroundPoundButton2", "BP_GroundPoundButton_2")]
LEVEL = AWAKENING + ".Awakening_BP:PersistentLevel."
LEFT, RIGHT, INDEPENDENT = LEVEL + "BP_GroundPoundButton2", LEVEL + "BP_GroundPoundButton_2", LEVEL + "BP_GroundPoundButton3_2"
PAKS = REAL_GAME / "Nuts" / "Content" / "Paks"


def partner_path(path: str, actor: str, pairs=CATALOG_PAIRS) -> str:
    """Mirror of ItoGroundPoundPairs::PartnerPath over catalog rows (FString comparisons are case-insensitive)."""
    if not actor or not path.lower().endswith(":persistentlevel." + actor.lower()):
        return ""
    prefix = path[:-len(actor)]
    package = path.split(".", 1)[0]
    for level, first, second in pairs:
        if level.lower() != package.lower():
            continue
        if first.lower() == actor.lower():
            return prefix + second
        if second.lower() == actor.lower():
            return prefix + first
    return ""


def function_body(text: str, signature: str) -> str:
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


class Button:
    def __init__(self, path, auto_reset=False):
        self.path, self.auto_reset = path, auto_reset
        self.pressed = self.down = self.disabled = False

    @property
    def actor(self):
        return self.path.rsplit(".", 1)[-1]

    def can_press(self):
        return not self.disabled and not self.pressed


class LevelModel:
    """Original buttons plus the Awakening level rule, with the solo adaptation as the patch writes it."""

    def __init__(self, solo=True):
        self.buttons = {p: Button(p) for p in (LEFT, RIGHT, INDEPENDENT)}
        self.solo = solo
        self.flags = {LEFT: False, RIGHT: False}
        self.started = False
        self.events = []
        self.pending_checks = []

    def pound(self, path, player="human"):
        button = self.buttons[path]
        if button.pressed or button.disabled:
            return
        button.pressed = True
        self.events.append((player, button.actor))
        if self.solo and player == "human":
            self.press_partner(button)

    def press_partner(self, button):
        target = partner_path(button.path, button.actor)
        if not target:
            return
        partner = self.buttons.get(target)
        if partner is not None and partner.can_press():
            partner.pressed = True
            self.events.append(("companion", partner.actor))

    def settle(self):
        for path, button in self.buttons.items():
            if button.pressed and not button.down:
                button.down = True
                self.completed(path)

    def completed(self, path):
        if path not in self.flags:
            return
        self.flags[path] = True
        if all(self.buttons[p].down for p in self.flags):
            self.started = True
        else:
            self.pending_checks.append(path)

    def after_delay(self):
        for path in self.pending_checks:
            if not all(self.flags.values()):
                self.flags[path] = False
                button = self.buttons[path]
                button.pressed = button.down = False
        self.pending_checks = []


class RegistryTests(unittest.TestCase):
    def test_each_grinder_button_finds_the_other(self):
        self.assertEqual(partner_path(LEFT, "BP_GroundPoundButton2"), RIGHT)
        self.assertEqual(partner_path(RIGHT, "BP_GroundPoundButton_2"), LEFT)

    def test_independent_and_foreign_buttons_have_no_partner(self):
        for path in (INDEPENDENT, "/Game/Maps/Shed/Vacuum/Vacuum_BP.Vacuum_BP:PersistentLevel.BP_GroundPoundButton_2",
                     "/Game/Maps/Shed/Vacuum/Vacuum_BP.Vacuum_BP:PersistentLevel.BP_GroundPoundButton6_17",
                     "/Game/Maps/Other/Awakening_BPX.Awakening_BPX:PersistentLevel.BP_GroundPoundButton2"):
            with self.subTest(path=path):
                self.assertEqual(partner_path(path, path.rsplit(".", 1)[-1]), "")

    def test_registry_reads_the_generated_catalog(self):
        self.assertIn("ItoMechanisms::GroundPoundPartner(ItoMechanisms::PackageOfPath(Path), ActorName)", PAIRS)
        self.assertNotIn("BP_GroundPoundButton", PAIRS)
        rows = mechanism_catalog.render(mechanism_catalog.Catalog("t", pairs=[(AWAKENING, "BP_GroundPoundButton2", "BP_GroundPoundButton_2", "why")]))
        self.assertIn('Rows.Add(PairRow("/Game/Maps/Shed/Awakening/Awakening_BP", "BP_GroundPoundButton2", "BP_GroundPoundButton_2", "why"));', rows)

    def test_no_pair_without_catalog_rows(self):
        self.assertEqual(partner_path(LEFT, "BP_GroundPoundButton2", pairs=[]), "")


class LevelFlowTests(unittest.TestCase):
    def run_flow(self, first):
        level = LevelModel()
        level.pound(first)
        level.settle()
        level.after_delay()
        return level

    def test_pound_on_either_button_starts_the_grinder(self):
        for first, partner in ((LEFT, "BP_GroundPoundButton_2"), (RIGHT, "BP_GroundPoundButton2")):
            with self.subTest(first=first):
                level = self.run_flow(first)
                self.assertTrue(level.started)
                self.assertIn(("companion", partner), level.events)
                self.assertTrue(all(level.buttons[p].down for p in (LEFT, RIGHT)))

    def test_partner_without_auto_reset_is_pressed(self):
        level = LevelModel()
        self.assertFalse(level.buttons[RIGHT].auto_reset)
        level.pound(LEFT)
        self.assertTrue(level.buttons[RIGHT].pressed)

    def test_independent_button_presses_nothing_else(self):
        level = LevelModel()
        level.pound(INDEPENDENT)
        level.settle()
        self.assertEqual(level.events, [("human", "BP_GroundPoundButton3_2")])
        self.assertFalse(level.started)

    def test_coop_needs_both_players_and_resets_a_lone_button(self):
        level = LevelModel(solo=False)
        level.pound(LEFT)
        level.settle()
        level.after_delay()
        self.assertFalse(level.started)
        self.assertFalse(level.buttons[LEFT].pressed)
        level.pound(LEFT, "cody")
        level.pound(RIGHT, "may")
        level.settle()
        self.assertTrue(level.started)

    def test_disabled_partner_is_not_forced(self):
        level = LevelModel()
        level.buttons[RIGHT].disabled = True
        level.pound(LEFT)
        level.settle()
        level.after_delay()
        self.assertFalse(level.started)
        self.assertFalse(level.buttons[RIGHT].pressed)


class PatchTests(unittest.TestCase):
    def test_patch_only_adds_lines(self):
        self.assertEqual(patcher.is_extension_only(PATCH), [])

    def test_adaptation_is_gated_to_the_solo_human(self):
        self.assertIn('if (ItoSolo::IsHuman(Player) && ItoSolo::ShouldAdapt(this, "GroundPoundButton"))\n\t\t\tItoPressPartnerForCompanion(Player.OtherPlayer);', ADDED)
        self.assertNotIn("bResetAutomatically &&", ADDED)
        self.assertNotIn("ItoPartnerRadius", ADDED)

    def test_partner_comes_from_the_registry(self):
        body = function_body(ADDED, "private bool ItoPressPartnerForCompanion(")
        self.assertIn("ItoGroundPoundPairs::PartnerPath(System::GetPathName(this), Name.ToString())", body)
        self.assertLess(body.index("if (PartnerPath.IsEmpty())"), body.index("Gameplay::GetAllActorsOfClass"))
        rejection = function_body(ADDED, "FString ItoPartnerRejection(")
        for needle in ("System::GetPathName(Button) != PartnerPath", "ItoGroundPoundPairs::MaxPairDistance", "Button.ItoCanBePressedForCompanion()"):
            self.assertIn(needle, rejection)

    def test_assist_puzzle_presses_the_partner_with_automatic_companion_off(self):
        request = function_body(ADDED, "FString ItoPressPartnerOnRequest(")
        self.assertIn('ItoSolo::ShouldAdaptOnRequest(this, "GroundPoundButton")', request, "every gate but the Automatic Companion switch")
        self.assertIn("if (!bVisualStatePressed)", request, "only while the human's button is still down")
        self.assertIn("if (!ItoPressPartnerForCompanion(Human.OtherPlayer))", request, "the same press path as the automatic one")
        self.assertLess(request.index("PartnerPath("), request.index("ItoPressPartnerForCompanion("), "a button that works alone is never pressed")

    def test_companion_press_takes_the_original_control_path(self):
        body = function_body(ADDED, "bool ItoPressForCompanion(")
        for needle in ("bVisualStatePressed = true;", "VisualStatePressedId = (ControlPressedId + 1);", "SetActorTickEnabled(true);",
                       "NetControlPounded(Companion, (ControlPressedId + 1));"):
            self.assertIn(needle, body)
        self.assertNotIn("bIsDisabled =", body)
        self.assertNotIn("bResetAutomatically", body)
        self.assertEqual(function_body(ADDED, "bool ItoCanBePressedForCompanion()").count("bResetAutomatically"), 0)

    def test_telemetry(self):
        for needle in ('" ground pound received on "', '"; before: " + ItoState()', '"; after: " + ItoState()', '"candidate "', '"accepted" : "rejected, "',
                       '"companion press "', "ItoReportCompleted(PlayerGroundPounding);", '" was reset; partner "', '"no companion press: "'):
            self.assertIn(needle, ADDED)


@unittest.skipUnless(PAKS.is_dir(), "game not installed")
class RealInstallTests(unittest.TestCase):
    """Read-only: the pair and its level rule in the cooked assets."""

    @classmethod
    def setUpClass(cls):
        paks = sorted(PAKS.glob("*.pak"))
        cls.awakening = ue_assets.Package(*ue_assets.read_asset(paks, "Nuts/Content/Maps/Shed/Awakening/Awakening_BP.umap"))
        cls.vacuum = ue_assets.Package(*ue_assets.read_asset(paks, "Nuts/Content/Maps/Shed/Vacuum/Vacuum_BP.umap"))
        cls.blueprint = ue_assets.Package(*ue_assets.read_asset(paks, "Nuts/Content/Blueprints/LevelMechanics/BP_GroundPoundButton.uasset"))

    def buttons(self, package):
        return {package.path(i).rsplit(".", 1)[-1]: package.properties(i) for i in package.exports_of_class("BP_GroundPoundButton_C")}

    def test_registered_pair_exists_without_auto_reset(self):
        buttons = self.buttons(self.awakening)
        self.assertEqual(sorted(buttons), ["BP_GroundPoundButton2", "BP_GroundPoundButton3_2", "BP_GroundPoundButton_2"])
        for name in ("BP_GroundPoundButton2", "BP_GroundPoundButton_2"):
            self.assertNotIn("bResetAutomatically", buttons[name])
            self.assertIn("OnButtonGroundPoundCompleted", buttons[name])
            self.assertIn("OnButtonReset", buttons[name])
        self.assertNotIn("OnButtonReset", buttons["BP_GroundPoundButton3_2"])
        defaults = [self.blueprint.properties(i) for i in self.blueprint.exports_of_class("BP_GroundPoundButton_C")]
        self.assertTrue(defaults and all("bResetAutomatically" not in d for d in defaults))

    def test_level_script_checks_both_buttons(self):
        names = set(self.awakening.names)
        for needle in ("IsButtonGroundPounded", "ResetButton", "GroundpoundButton01", "GroundpoundButton02",
                       "BndEvt__BP_GroundPoundButton2_K2Node_ActorBoundEvent_49_FOnButtonGroundPoundCompleted__DelegateSignature",
                       "BndEvt__BP_GroundPoundButton_2_K2Node_ActorBoundEvent_51_FOnButtonGroundPoundCompleted__DelegateSignature"):
            self.assertIn(needle, names)

    def test_the_catalog_derives_exactly_this_pair(self):
        catalog = mechanism_catalog.build(REAL_GAME, ["Shed/Awakening/Awakening_BP.umap", "Shed/Vacuum/Vacuum_BP.umap"])
        self.assertEqual([(level, first, second) for level, first, second, _why in catalog.pairs], CATALOG_PAIRS)

    def test_other_shed_buttons_are_independent(self):
        self.assertNotIn("IsButtonGroundPounded", set(self.vacuum.names))
        self.assertEqual(len(self.buttons(self.vacuum)), 6)


if __name__ == "__main__":
    unittest.main()
