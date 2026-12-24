"""D8F4B2: the companion swings with the human on the wrecking ball; the Dungeon drawbridge plate stays down."""
from __future__ import annotations

import unittest

from helpers import patcher

from test_spaced_out_sidescroller import added, body, diff_of, original, patched

CRANE = "Cake/LevelSpecific/PlayRoom/Castle/Courtyard/"
RIDER = CRANE + "CastleCourtyardWreckingballPlayerCapability.as"
SWINGS = (CRANE + "CourtyardCraneDoorwardsMovementCapability.as", CRANE + "CourtyardCraneRadialTranslationCapability.as")
PLATE = "Vino/PressurePlate/PressurePlate.as"
BRIDGE = "Cake/LevelSpecific/PlayRoom/Castle/CastleLevelScripts/CastleDrawBridge.as"


class WreckingBallSwingTests(unittest.TestCase):
    def test_the_companion_takes_the_humans_push_through_the_original_path(self):
        self.assertEqual(patcher.is_extension_only(diff_of(RIDER)), [])
        tick = body(patched(RIDER), "void TickActive(")
        read = tick.index("GetAttributeVector(AttributeVectorNames::MovementDirection)")
        mirror = tick.index("Input = ItoSwingInput(Input);")
        self.assertTrue(read < mirror < tick.index("BSSyncFloatComp.Value = Input.DotProduct"))
        self.assertLess(mirror, tick.index("AccelerationStrengthSyncFloatComp[Player].Value = CorrectInputScale;"))

    def test_only_the_solo_companion_is_redirected_and_it_stops_with_the_human(self):
        swing = body(patched(RIDER), "FVector ItoSwingInput(")
        self.assertIn("if (!ItoSolo::IsCompanion(Player))\n\t\t\treturn OwnInput;", swing)
        self.assertIn("Human == nullptr || Human.GetAttachParentActor() != WreckingBall)\n\t\t\treturn FVector::ZeroVector;", swing)
        self.assertIn("Human.IsMay() ? WreckingBall.MayBSSyncFloat.Value : WreckingBall.CodyBSSyncFloat.Value", swing)
        self.assertIn("return WreckingBall.ActorForwardVector * Push;", swing)

    def test_the_ball_physics_gets_no_new_force(self):
        for word in ("AngularVelocity", "Impulse", "AddActor", "SetActorLocation"):
            self.assertNotIn(word, added(RIDER))
        for rel in SWINGS:
            self.assertIn("return Strength.Value * 2.f;", body(patched(rel), "float ItoInputForBoth("))


class DrawbridgePlateTests(unittest.TestCase):
    def test_only_the_dungeon_drawbridge_plate_is_marked(self):
        role = body(patched(PLATE), "void ItoFindSoloRole(")
        self.assertIn('bItoDrawbridgePlate = Own == "BP_PressurePlate_2" && System::GetPathName(this).Contains("/Castle_Dungeon_BP.");', role)

    def test_it_latches_only_when_pressed_and_only_solo(self):
        text = patched(PLATE)
        press = body(text, "void NetSetActorOnPlate(")
        latch = press.index('if (bItoDrawbridgePlate && !bSticky && ItoCoop::Simplifies(this, "CastleDrawbridge"))')
        self.assertLess(press.index("if (bOnPlate)"), latch)
        self.assertLess(latch, press.index("ActorsOnPlate.Remove(ImpactingActor);"))
        self.assertEqual(added(PLATE).count("bSticky = true;"), 1)

    def test_the_original_sticky_latch_keeps_the_bridge_lowered(self):
        source = original(PLATE)
        self.assertIn("if(bActiveControl && !bSticky)", body(source, "void DeactivatePressurePlate("))
        self.assertIn("if (!bSticky)\n\t\t\t\t\tMovePlateTimeLike.Reverse();", source.replace("\r\n", "\n"))
        self.assertIn("EnemyCollision.SetCollisionEnabled(ECollisionEnabled::QueryAndPhysics);", original(BRIDGE))

    def test_no_companion_is_put_on_the_plate_for_the_bridge(self):
        with self.assertRaises(FileNotFoundError):
            diff_of(BRIDGE)


if __name__ == "__main__":
    unittest.main()
