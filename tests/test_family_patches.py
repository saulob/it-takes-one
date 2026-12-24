"""Family adapters outside The Shed: double ground pound (mole tunnel, disco ball), windup keys, wheel boat single input.
Python mirrors reproduce the original two-player checks with the solo change; patch pins check gates, the original paths
and extension-only diffs. These adapters follow the Scope gate (family/puzzle tier); engine behavior is tested manually.
"""
import unittest

from helpers import ROOT, patcher

PATCHES = ROOT / "mod" / "patches"
MOLE = "Cake/LevelSpecific/Garden/LevelActors/MoleTunnel/MoleTunnelDoubleGroundpound.as"
DISCO = "Cake/LevelSpecific/Music/NightClub/DiscoBall.as"
WINDUP = "Cake/Interactions/Windup/WindupActor.as"
BOAT = "Cake/LevelSpecific/PlayRoom/GoldBerg/Pirate/WheelBoat/WheelBoatPlayerInputCapability.as"


def diff_of(rel):
    return (PATCHES / (rel + ".diff")).read_text(encoding="utf-8")


def added(rel):
    return "\n".join(line for hunk in patcher.parse(diff_of(rel)) for line in hunk.added)


def removed(rel):
    return [line for hunk in patcher.parse(diff_of(rel)) for line in hunk.removed]


def hunk_text(rel):
    return "\n".join(line[1:] for line in diff_of(rel).splitlines() if line[:1] in (" ", "+") and not line.startswith("+++"))


def body(text, signature):
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


class DoublePound:
    """Mirror of WasGroundPounded + Tick: both timers alive at once count one double pound; solo falls back to the human's pound."""

    def __init__(self, solo):
        self.solo, self.timers, self.count, self.mirroring = solo, {"May": 0.0, "Cody": 0.0}, 0, False

    def pound(self, player, human="May"):
        if self.solo and player == human and not self.mirroring:
            self.mirroring = True
            self.pound("Cody" if human == "May" else "May", human)
            self.mirroring = False
        self.timers[player] = 2.0

    def tick(self, dt):
        for key in self.timers:
            self.timers[key] -= dt
        if all(t >= 0.0 for t in self.timers.values()):
            self.count += 1
            self.timers = {"May": 0.0, "Cody": 0.0}


class DoubleGroundPoundTests(unittest.TestCase):
    def test_one_human_pound_counts_once_in_solo_and_never_alone_in_coop(self):
        solo, coop = DoublePound(True), DoublePound(False)
        for model in (solo, coop):
            model.pound("May")
            model.tick(0.1)
        self.assertEqual(solo.count, 1)
        self.assertEqual(coop.count, 0)
        coop.pound("Cody")
        coop.tick(0.1)
        self.assertEqual(coop.count, 1)

    def test_both_actors_mirror_through_their_own_handler(self):
        for rel in (MOLE, DISCO):
            text = hunk_text(rel)
            self.assertIn('ItoSolo::ShouldAdapt(this, "DoubleGroundPound")', body(text, "private void ItoNotePound("))
            self.assertIn("ItoCompanionMove::Pound(ItoMoveOwner, ", body(text, "private void ItoStepPartner()"), "the companion answers with its own pound first")
            mirror = body(text, "private void ItoMirrorPound(")
            self.assertIn("WasGroundPounded(Companion);", mirror)
            self.assertLess(mirror.index("bItoMirroring = true;"), mirror.index("WasGroundPounded(Companion);"))
            self.assertNotIn("NetIncreaseDoubleGroundPoundAmount", mirror)
            self.assertNotIn("StartDiscoBall", mirror)
            self.assertEqual(removed(rel), [], rel)


def windup_turns(inputs, interacting, solo, human="May", companion="Cody"):
    """Mirror of AWindupActor.Tick with ItoMirrorWindInput: the key turns when both inputs match and are not None."""
    inputs = dict(inputs)
    if solo and interacting.get(human) and not interacting.get(companion):
        inputs[companion] = inputs[human]
    return inputs["May"] != "None" and inputs["May"] == inputs["Cody"]


class WindupTests(unittest.TestCase):
    def test_the_free_handle_follows_the_human_only_in_solo(self):
        self.assertTrue(windup_turns({"May": "Forward", "Cody": "None"}, {"May": True}, solo=True))
        self.assertFalse(windup_turns({"May": "None", "Cody": "None"}, {"May": True}, solo=True))
        self.assertFalse(windup_turns({"May": "Forward", "Cody": "None"}, {"May": True}, solo=False))

    def test_a_companion_really_on_the_other_handle_keeps_its_own_input(self):
        self.assertFalse(windup_turns({"May": "Forward", "Cody": "Backward"}, {"May": True, "Cody": True}, solo=True))

    def test_patch(self):
        text = hunk_text(WINDUP)
        self.assertIn("if (ItoSolo::IsSessionActive())\n\t\t\t\t\tItoMirrorWindInput();", text)
        mirror = body(text, "private void ItoMirrorWindInput(")
        self.assertIn('ItoSolo::ShouldAdapt(this, "WindupKey")', mirror)
        self.assertIn("PlayerData[int(Companion.Player)].bIsInteracting", mirror)
        self.assertIn("PlayerData[int(Companion.Player)].CurrentWindInput = HumanData.CurrentWindInput;", mirror)
        self.assertNotIn("ForcedWindupAmount", mirror)
        self.assertEqual(removed(WINDUP), [])


class WheelBoatTests(unittest.TestCase):
    def test_the_human_drives_both_wheels_and_both_cannons(self):
        text = hunk_text(BOAT)
        self.assertIn("if (ItoSolo::IsCompanion(Player) && bItoShared)\n\t\t\treturn;\n\t\tSendInputTimer += DeltaTime;", text)
        self.assertIn("const bool bItoHuman = bItoShared && ItoSolo::IsHuman(Player);", text)
        self.assertIn("bItoDriving = bItoHuman;", text)
        self.assertRegex(text, r"if \(bItoDriving\)\s+BoatComp.WheelBoat.SetBothPlayerDirection\(Player, "
                         r"GetAttributeVector\(AttributeVectorNames::LeftStickRaw\)\);\s+else\s+\{\s+BoatComp.WheelBoat.SetPlayerDirectionInput")
        self.assertIn("if (bItoDriving)\n\t\t\tUpdateInputData(ItoCompanionInput, Player.GetOtherPlayer(), "
                      "ActionNames::WeaponAim);", text)
        self.assertEqual(text.count("ClearInputData(ItoCompanionInput, Player.GetOtherPlayer());"), 2)
        single = body(text, "bool ItoSingleInput(")
        self.assertIn("ItoSolo::IsSessionActive()", single)
        self.assertIn('ItoCoop::CanDrive(ItoSolo::GetCompanion(), BoatComp.WheelBoat, "WheelBoatSingleInput")', single)
        self.assertEqual(removed(BOAT), [])

    def test_boarding_and_completion_stay_original(self):
        code = added(BOAT)
        for forbidden in ("BothPlayersAreReady", "OnAllShipsDestroyed", "Damage", "Health"):
            self.assertNotIn(forbidden, code.replace("ReportMechanism", ""))


if __name__ == "__main__":
    unittest.main()
