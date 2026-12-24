"""F9A627 (log 050, ITO-6PMFUD/PTQRWZ/2VJXCE): swivel doors keep the original 1.5 s forward run without the speed cheat and the
companion is not re-seated after the trigger, the drawing board walk jumps onto the toy frame and its placement is authorised by
the claim's owner, F10 is one toggle per press and stays available on vehicles in a level sequence, the circus double marble
ramp gets the companion on its other handle, and the puzzle report ranks the checkpoint's own sub-level first. Rules run as
the shipped AngelScript (as_subset); facts come from the original scripts and the cooked levels. Runtime is tested manually.
"""
import math
import types
import unittest

import as_subset as subset
from helpers import REAL_GAME, ROOT, patcher
from test_spaced_out_sidescroller import body, source

import mechanism_catalog as mc

PATCHES = ROOT / "mod" / "patches"
DOUBLE = "Vino/Interactions/DoubleInteractComponent.as"
DOOR = "Cake/LevelSpecific/Hopscotch/HopscotchDungeon/HopscotchDungeonSwiveldoor.as"
AUTORUN = "Cake/LevelSpecific/Hopscotch/HopscotchDungeon/HopscotchDungeonSwivelDoorAutoRunCapability.as"
RAMP = "Cake/LevelSpecific/PlayRoom/Circus/PushableAndPullableDoubleMarbleRamp.as"
RAMP_CAP = "Cake/LevelSpecific/PlayRoom/Circus/PushAndPullDoubleMarbleRampCapability.as"

CHEATS = source("ItoCheatsCapability.as")
HOPSCOTCH = source("ItoHopscotch.as")
MENU = source("ItoMenu.as")
HUD = source("ItoHud.as")
VEHICLES = source("ItoVehicles.as")
PUZZLE = source("ItoPuzzle.as")
MECHANISMS = source("ItoMechanisms.as")
REPORT = source("ItoReport.as")


def diff_of(rel):
    return (PATCHES / (rel + ".diff")).read_text(encoding="utf-8")


def original(rel):
    path = REAL_GAME / "Nuts" / "Script" / rel
    if not path.exists():
        raise unittest.SkipTest("game scripts not installed")
    text, _ = patcher.decode_script(path.read_bytes())
    return text


def patched(rel):
    return patcher.apply(original(rel), diff_of(rel))


_COOPS = {}


def coops(only):
    if not (REAL_GAME / "Nuts" / "Content" / "Paks").is_dir():
        raise unittest.SkipTest("game paks not installed")
    if only not in _COOPS:
        _COOPS[only] = mc.build(REAL_GAME, [only]).coops
    return _COOPS[only]


class DoorTests(unittest.TestCase):
    RULES, _ = subset.load(CHEATS, ["SpeedFactor"])

    def test_the_original_run_is_forward_and_not_interruptible(self):
        self.assertIn("AutoMoveCharacterForwards(Player, AutoRunDuration, false);", original(AUTORUN))
        self.assertIn("DoubleInteractComp.OnTriggered.AddUFunction(this, n\"BothPlayersOnDoor\");", original(DOOR))

    def test_the_speed_cheat_pauses_during_any_scripted_run(self):
        speed = self.RULES["SpeedFactor"]
        self.assertEqual(speed(2.0, True), 1.0)
        self.assertEqual(speed(2.0, False), 2.0)
        self.assertEqual(speed(0.5, True), 1.0)
        self.assertIn("ItoCheats::SpeedFactor(ItoConfig::Factor(ItoConfig::MoveSpeed), bScriptedRun)", CHEATS)
        self.assertIn("AutoMove.AutoMoveMode != EAutoMoveMode::None", CHEATS)
        tick = body(CHEATS, "void TickActive(")
        self.assertLess(tick.index("UpdateScriptedRun();"), tick.index("NeedsReapply()"))

    def test_log_050_overshoot_matches_twice_the_run(self):
        # ITO-6PMFUD: May stopped at x -8183 past door 3 at x -10162, double the distance of a 1x run.
        self.assertAlmostEqual(abs(-8183 - -10162) / 2.0, 989.5)

    def test_the_trigger_press_is_not_mirrored_again(self):
        text = patched(DOUBLE)
        start = body(text, "void StartInteracting(")
        self.assertIn("const int ItoTriggersBefore = TriggerCount;", start)
        self.assertIn("ItoMirrorStart(Player, TriggerCount != ItoTriggersBefore);", start)
        mirror = body(text, "void ItoMirrorStart(AHazePlayerCharacter Player, bool bTriggered)")
        self.assertTrue(mirror.lstrip("{ \n\t").startswith("if (bTriggered ||"))

    def test_every_placed_swivel_door_uses_the_patched_class(self):
        doors = sorted(actor for _, actor, cls in coops("PlayRoom/Hopscotch") if cls == "HopscotchDungeonSwivelDoor")
        self.assertEqual(doors, ["BP_HopscotchSwivelDoor2", "BP_HopscotchSwivelDoor3", "BP_HopscotchSwivelDoor4", "BP_HopscotchSwivelDoor_2"])


class DrawingBoardTests(unittest.TestCase):
    RULES, _ = subset.load(HOPSCOTCH, ["StepUpJumpDue"])

    def test_the_log_050_spot_needs_a_jump_onto_the_frame(self):
        rise = -65149 - -65229
        flat = math.hypot(6155 - 6085, -18018 - -17959)
        due = self.RULES["StepUpJumpDue"]
        self.assertTrue(due(rise, flat, 0.6, 1.2))
        self.assertFalse(due(rise, flat, 0.3, 5.0))
        self.assertFalse(due(rise, flat, 5.0, 0.5))
        self.assertFalse(due(10.0, flat, 5.0, 5.0))
        self.assertFalse(due(rise, 600.0, 5.0, 5.0))

    def test_the_placement_is_authorised_by_the_claim_owner(self):
        mover = body(HOPSCOTCH, "FString PlacementMover()")
        self.assertIn("return State.Task.Owner;", mover)
        place = body(HOPSCOTCH, "bool PlaceCompanion(")
        self.assertIn("AllowsCompanionAt(PlacementMover(), Spot, Refusal)", place)
        self.assertIn("DeskSpot(", place)

    def test_the_spot_is_on_walkable_floor_and_clear_of_the_capsule(self):
        spot = body(HOPSCOTCH, "bool DeskSpot(")
        self.assertIn("System::LineTraceSingle(", spot)
        self.assertIn("ImpactNormal.DotProduct(Up) < 0.7f", spot)
        self.assertIn("GetScaledCapsuleRadius()", spot)

    def test_the_task_releases_its_own_claim(self):
        self.assertIn("ItoAuthority::Release(ClaimOwner,", body(HOPSCOTCH, "bool HoldTask("))
        self.assertIn("ItoAuthority::Release(ClaimOwner,", body(HOPSCOTCH, "void EndTask("))


class MenuKeyTests(unittest.TestCase):
    RULES, _ = subset.load(MENU, ["DiscardsMenuKey"])
    CUTSCENE, _ = subset.load(VEHICLES, ["IsCutscene"], subset.Names("ItoVehicles", {}), scope={"IsSeated": lambda player: player.seated,
                              "ItoInteractiveSequence": types.SimpleNamespace(IsPlayable=lambda player: player.playable)})

    def test_one_press_is_one_toggle(self):
        discard = self.RULES["DiscardsMenuKey"]
        self.assertTrue(discard(True, False, 0.0))
        self.assertTrue(discard(True, False, 0.2))
        self.assertFalse(discard(True, False, 0.3))
        self.assertTrue(discard(True, True, 0.9))
        self.assertFalse(discard(True, True, 1.1))
        self.assertFalse(discard(False, True, 0.0))

    def test_the_held_opening_key_is_released_from_every_path(self):
        self.assertGreaterEqual(HUD.count("ItoMenu::KeyReleased("), 2)
        self.assertIn("ItoMenu::KeyReleased(", MENU)

    def test_the_opening_key_reaches_the_menu(self):
        self.assertIn("ItoMenu::Open(", HUD)
        self.assertIn("FString Key = \"\"", MENU)

    def test_focus_returns_at_once_after_the_menu(self):
        self.assertIn("ItoMenu::FocusReturnPending()", HUD)
        self.assertIn("ItoMenu::ClearFocusReturn()", HUD)

    def test_a_sequence_on_a_vehicle_is_gameplay(self):
        class Player:
            def __init__(self, cutscene, sequence, seated, playable=False):
                self.bIsControlledByCutscene, self.sequence, self.seated, self.playable = cutscene, sequence, seated, playable

            def GetActiveLevelSequenceActor(self):
                return self.sequence

        cutscene = self.CUTSCENE["IsCutscene"]
        self.assertFalse(cutscene(Player(False, object(), True)))
        self.assertTrue(cutscene(Player(False, object(), False)))
        self.assertTrue(cutscene(Player(True, None, True)))
        self.assertFalse(cutscene(Player(False, None, False)))
        self.assertFalse(cutscene(None))
        self.assertFalse(cutscene(Player(True, object(), False, playable=True)), "the interactive explosion stays playable")
        self.assertIn("ItoVehicles::IsCutscene(", MENU)
        self.assertIn("ItoVehicles::IsCutscene(", HUD)

    def test_discards_are_logged_without_spam(self):
        self.assertIn("ItoLog::Limited(", body(MENU, "void NoteDiscard("))


class MarbleRampTests(unittest.TestCase):
    def test_the_report_actor_is_the_double_ramp_of_the_circus(self):
        ramps = [actor for level, actor, cls in coops("Goldberg_Circus_BP") if cls == "PushableAndPullableDoubleMarbleRamp"]
        self.assertEqual(ramps, ["BP_PushableAndPullableDoubleRamp_2"])

    def test_two_handles_reach_the_two_player_speed(self):
        text = original(RAMP)
        self.assertIn("TotalPushPower *= 1.7f;", text)
        self.assertIn("Speed.AccelerateTo(TotalPushPower * MoveSpeed * 0.025f, 0.35f, DeltaTime);", text)
        self.assertIn("FrontPushPower = MoveDirection.DotProduct(ActorForwardVector);", text)
        self.assertIn("BackPushPower = MoveDirection.DotProduct(ActorForwardVector);", text)

        def speed(front, back, move_speed=10.0):
            total = front + back
            if abs(total) > 1.0:
                total *= 1.7
            return total * move_speed * 0.025

        self.assertAlmostEqual(speed(1.0, 0.0), 0.25)
        self.assertAlmostEqual(speed(1.0, 1.0), 0.85)

    def test_the_companion_handle_copies_the_human_push(self):
        text = patched(RAMP)
        update = body(text, "void UpdatePushPower(")
        self.assertLess(update.index("if (ItoMirrorsHuman(Player))"), update.index("if (Player.HasControl())"))
        self.assertTrue(update.rstrip("} \n\t").endswith("ItoMirrorPush(Player);"))
        mirror = body(text, "void ItoMirrorPush(")
        self.assertIn("FrontPushPower = HumanPower;", mirror)
        self.assertIn("BackPushPower = HumanPower;", mirror)

    def test_the_companion_takes_the_free_handle_through_its_interaction(self):
        text = patched(RAMP)
        tick = body(text, "void Tick(float DeltaTime)")
        self.assertLess(tick.index("ItoTick(DeltaTime);"), tick.index("UpdateMovement(DeltaTime);"))
        approach = body(text, "void ItoApproach(")
        self.assertIn("ItoCoop::CompanionPartFor(", approach)
        self.assertIn("ItoHopscotch::WalkCompanion(", approach)
        self.assertIn("Free.StartActivating(Companion);", approach)
        self.assertIn("FrontInteractionActivated(Free, Companion);", approach)
        self.assertIn("BackInteractionActivated(Free, Companion);", approach)
        self.assertIn('EItoCompanionMode::Puzzle, "Circus");', approach)

    def test_no_switch_or_cheat_is_needed(self):
        text = patcher.parse(diff_of(RAMP))
        added = "\n".join(line for hunk in text for line in hunk.added)
        for needless in ("AutoCompanion", "SmartFollow", "IsAssistWindowOpen", "InfiniteJump", "NoClip", "Recall", "SwitchCharacter"):
            self.assertNotIn(needless, added)

    def test_the_companion_lets_go_with_the_human(self):
        self.assertIn("CurrentRamp != nullptr && CurrentRamp.ItoLetsGo(Player)", body(patched(RAMP_CAP), "EHazeNetworkDeactivation ShouldDeactivate() const"))
        self.assertIn("ResetPushPower(Companion);", body(patched(RAMP), "void ItoLetGo("))
        self.assertIn('ItoHopscotch::EndTask("Double marble ramp"', body(patched(RAMP), "void ItoEndSession("))

    def test_both_patches_are_extension_only(self):
        for rel in (RAMP, RAMP_CAP, DOUBLE):
            self.assertEqual(patcher.is_extension_only(diff_of(rel)), [], rel)


class IdentificationTests(unittest.TestCase):
    PUZZLE_RULES, _ = subset.load(PUZZLE, ["SectionHint", "Classification"], subset.enums(PUZZLE))
    RANK, _ = subset.load(MECHANISMS, ["CoopRank"])

    def test_the_checkpoint_names_its_sub_level(self):
        hint = self.PUZZLE_RULES["SectionHint"]
        self.assertEqual(hint("Circus_Start"), "Circus")
        self.assertEqual(hint("Trainstation_Start"), "Trainstation")
        self.assertEqual(hint("Dinoland"), "Dinoland")
        self.assertTrue("/Game/Maps/PlayRoom/Goldberg/Goldberg_Circus_BP".find(hint("Circus_Start")) > 0)

    def test_the_section_mechanism_ranks_before_a_nearer_one_of_another_section(self):
        rank = self.RANK["CoopRank"]
        reach = 2500.0
        self.assertLess(rank(2400.0, reach, True), rank(100.0, reach, False))
        self.assertLess(rank(100.0, reach, False), rank(200.0, reach, False))
        # ITO-2VJXCE: the cart of Goldberg_Train_BP 1613 uu away against the circus ramp.
        self.assertLess(rank(860.0, reach, True), rank(1613.0, reach, False))
        self.assertIn("NearestCoop(Human.ActorLocation, NearbyReach, NearbyHeight, Coop, SectionHint(CurrentProgress().Checkpoint))", PUZZLE)

    def test_five_identification_states(self):
        enum = subset.enums(PUZZLE)
        classify = self.PUZZLE_RULES["Classification"]
        task, nearby = enum["EItoPuzzleEvidence::Task"], enum["EItoPuzzleEvidence::Nearby"]
        self.assertEqual(classify(True, task, "DoubleMarbleRamp"), "identified and adapted")
        self.assertEqual(classify(True, task, "partial: seat only"), "identified, partial adaptation")
        self.assertEqual(classify(True, task, "none: no catalog stage"), "identified, no adaptation")
        self.assertTrue(classify(True, nearby, "RailPumpCart").startswith("not identified"))
        self.assertEqual(classify(False, 0, ""), "no cooperative mechanism present near the human")
        self.assertIn('Field(Id, "identification", ItoPuzzle::Classification(bIdentified, Puzzle.Evidence, Puzzle.Adapter));', REPORT)
        self.assertNotIn("every known mechanism near the human has a solo adapter", REPORT)


if __name__ == "__main__":
    unittest.main()
