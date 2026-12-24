"""Simultaneous interactions across the campaign: one human Y confirms the partner interaction through the original
registration path, without moving the companion or asking for a second press. The Wired Up vent fans are the live case;
the same rule covers the shared double interaction classes. Python mirrors read the cooked levels; script pins check the
original events are reused.
"""
import re
import unittest

from helpers import REAL_GAME, ROOT, patcher
import mechanism_catalog as mc

MOD = ROOT / "mod"
SCRIPTS = MOD / "Script" / "ItTakesOne"
SOLO = (SCRIPTS / "ItoSolo.as").read_text(encoding="utf-8")
PUZZLE = (SCRIPTS / "ItoPuzzle.as").read_text(encoding="utf-8")
REPORT = (SCRIPTS / "ItoReport.as").read_text(encoding="utf-8")
MECHANISMS = (SCRIPTS / "ItoMechanisms.as").read_text(encoding="utf-8")
GRIND_REL = "Vino/Movement/Grinding/GrindingInteractionRegion.as"
DOUBLE_REL = "Vino/Interactions/DoubleInteractComponent.as"
DOOR_REL = "Vino/Interactions/DoubleInteractionActor.as"
GRIND_DIFF = (MOD / "patches" / (GRIND_REL + ".diff")).read_text(encoding="utf-8")
DOUBLE_DIFF = (MOD / "patches" / (DOUBLE_REL + ".diff")).read_text(encoding="utf-8")
DOOR_DIFF = (MOD / "patches" / (DOOR_REL + ".diff")).read_text(encoding="utf-8")
PAKS = REAL_GAME / "Nuts" / "Content" / "Paks"
WIRED_UP = "Shed/Main/Main_Grindsection_BP.umap"


def added(diff):
    return "\n".join(line for hunk in patcher.parse(diff) for line in hunk.added)


def body(text, signature):
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


class WiredUpMirror:
    """Mirror of the grind partner rule: one region activation runs the partner region for the companion."""

    def __init__(self, rows):
        self.rows = rows

    def partner(self, spline, index):
        for row in self.rows:
            if row.first_spline == spline and row.first_index == index:
                return row.second_spline, row.second_index, row.mechanism
            if row.second_spline == spline and row.second_index == index:
                return row.first_spline, row.first_index, row.mechanism
        return None

    def press(self, spline, index, human_on_spline=True, companion_near=False):
        """Returns the regions activated by one human press; proximity is deliberately irrelevant."""
        partner = self.partner(spline, index)
        if partner is None or not human_on_spline:
            return [(spline, index)]
        return [(spline, index), (partner[0], partner[1])]


@unittest.skipUnless(PAKS.is_dir(), "game not installed")
class WiredUpCatalog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        catalog = mc.build(REAL_GAME, [WIRED_UP])
        cls.rows = catalog.grinds
        cls.problems = catalog.problems

    def test_every_vent_fan_has_its_two_cords_and_both_regions(self):
        self.assertEqual(self.problems, [])
        by_mechanism = {row.mechanism: row for row in self.rows}
        self.assertEqual(set(by_mechanism), {"BP_VentGrindFan", "BP_VentGrindFan2", "BP_VentGrindFan3"})
        self.assertEqual((by_mechanism["BP_VentGrindFan3"].first_spline, by_mechanism["BP_VentGrindFan3"].second_spline),
                         ("BP_GrindSpline10_1", "BP_GrindSpline9_23"))
        self.assertEqual((by_mechanism["BP_VentGrindFan3"].first_index, by_mechanism["BP_VentGrindFan3"].second_index), (0, 0))
        self.assertEqual((by_mechanism["BP_VentGrindFan"].first_index, by_mechanism["BP_VentGrindFan"].second_index), (0, 0))
        self.assertEqual((by_mechanism["BP_VentGrindFan2"].first_index, by_mechanism["BP_VentGrindFan2"].second_index), (1, 1))
        self.assertEqual(by_mechanism["BP_VentGrindFan"].first_spline, "BP_GrindSpline7_19")

    def test_one_human_press_activates_the_partner_in_both_directions(self):
        mirror = WiredUpMirror(self.rows)
        first = mirror.press("BP_GrindSpline10_1", 0)
        second = mirror.press("BP_GrindSpline9_23", 0)
        self.assertEqual(set(first), set(second))
        self.assertEqual(len(first), 2, "one Y starts both cords of the fan")
        self.assertEqual(mirror.partner("BP_GrindSpline7_19", 0)[:2], ("BP_GrindSpline8_21", 0))
        self.assertEqual(mirror.partner("BP_GrindSpline7_19", 1)[:2], ("BP_GrindSpline8_21", 1))

    def test_proximity_is_not_a_condition_and_a_distant_companion_still_confirms(self):
        mirror = WiredUpMirror(self.rows)
        self.assertEqual(len(mirror.press("BP_GrindSpline9_23", 0, companion_near=False)), 2)

    def test_report_location_is_identified_from_the_fan_not_from_proximity_alone(self):
        fan = next(row for row in self.rows if row.mechanism == "BP_VentGrindFan3")
        self.assertIn("ItoMechanisms::NearestGrindMechanism", body(PUZZLE, "AActor Nearby("))
        self.assertIn("SimultaneousInteraction: one Y activates both vent cords", body(PUZZLE, "FString AdapterOf("))
        self.assertIn("simultaneous_mechanism", body(REPORT, "void WriteContext("))
        self.assertEqual(fan.first_cord, "BP_VentGrindFan_Cord_9")
        self.assertEqual(fan.second_cord, "BP_VentGrindFan_Cord2")


class OneYRuleTests(unittest.TestCase):
    def test_the_grind_region_runs_the_partners_own_registration_event(self):
        code = added(GRIND_DIFF)
        trigger = body(code, "void ItoTriggerPartner(")
        self.assertIn('ItoSolo::ShouldAdapt(GetOwner(), "SimultaneousInteraction")', trigger)
        self.assertIn("ItoMechanisms::GrindPartner(", trigger)
        self.assertIn("Partner.OnInteractionTrigger(Companion);", trigger)
        self.assertIn("Partner.ItoHasActivePlayer(Companion)", trigger)
        self.assertIn("OnRegionInteractionActivated.ExecuteIfBound(this, ActivatingPlayer);", GRIND_DIFF)
        self.assertIn("ItoTriggerPartner(ActivatingPlayer);", code)

    def test_the_human_and_companion_roles_follow_the_current_switch(self):
        trigger = body(added(GRIND_DIFF), "void ItoTriggerPartner(")
        self.assertIn("ItoSolo::IsHuman(ActivatingPlayer)", trigger)
        self.assertIn("ActivatingPlayer.OtherPlayer", trigger)
        self.assertNotIn("IsCody()", trigger)
        self.assertNotIn("IsMay()", trigger)
        self.assertIn("EItoAdapterTier TierOf(", SOLO)
        self.assertIn('Adaptation == "SimultaneousInteraction"', SOLO)

    def test_custom_double_interactions_take_the_same_start_and_cancel_paths(self):
        code = added(DOUBLE_DIFF)
        self.assertIn("StartInteracting(Companion);", code)
        self.assertIn("CancelInteracting(Player.OtherPlayer);", code)
        self.assertIn("ItoMirrorStart(Player, TriggerCount != ItoTriggersBefore);", code)
        self.assertIn('ItoAssist::ReportMechanism(GetOwner(), "SimultaneousInteraction"', code)
        self.assertIn("State[Companion] != EDoubleInteractState::NotInteracting", code)

    def test_the_standard_double_interaction_door_reuses_the_same_side_path(self):
        code = added(DOOR_DIFF)
        self.assertIn("ItoJoinCompanion(UsedInteraction, Companion,", code)
        self.assertIn("OnInteractionUsed(CompanionInteraction, Companion);", code)
        self.assertIn("ItoJoinOnRequest(AHazePlayerCharacter Human)", code)
        self.assertIn("ItoAfterHumanCanceled(Player);", code)
        self.assertNotIn("Companion.ActorLocation.Distance", body(code, "private void ItoJoinCompanion("))

    def test_minigames_and_independent_activities_are_left_alone(self):
        code = added(DOUBLE_DIFF)
        for name in ("HockeyGameManager", "TugOfWarActor", "RopewayActor", "MouseRide", "BirdStar", "TimeBombGameManager"):
            self.assertIn(name, code)
        self.assertIn("two-player minigame or independent activity left unchanged", code)

    def test_no_second_press_or_physical_requirement_is_added(self):
        code = added(GRIND_DIFF)
        for forbidden in ("ActionNames::InteractionTrigger", "PlayersOnSpline.Add", "TeleportActor", "SetActorLocation", "MovementDirection"):
            self.assertNotIn(forbidden, code)
        self.assertNotIn("Companion.ActorLocation.Distance", code)

    def test_patch_only_adds_lines(self):
        for diff in (GRIND_DIFF, DOUBLE_DIFF, DOOR_DIFF):
            self.assertEqual([line for hunk in patcher.parse(diff) for line in hunk.removed], [])


if __name__ == "__main__":
    unittest.main()
