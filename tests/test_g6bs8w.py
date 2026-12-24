"""G6BS8W / YX78A9: the rest of Rose's Room in solo. The grind route opens at the attempt start (test_h8k526), the ropeway confirms
the classroom it leads to, the math, memory and pen desks get the companion's real contribution, the marble mazes leave the
companion's weight out, the dungeon lever is held for the human's crossing, the air pumps fire under the human and the elevators
show both controls. Rules run as the shipped AngelScript (as_subset); facts come from the cooked levels, the original scripts and
log 045 when present. Runtime is tested manually.
"""
import math
import random
import re
import unittest

import as_subset as subset
from helpers import REAL_GAME, ROOT, patcher
from test_campaign_simplification import fmt
from test_j8e364 import session_log
from test_spaced_out_sidescroller import body, source

import mechanism_catalog as mc
import script_lint
import ue_assets
import ue_kismet

PATCHES = ROOT / "mod" / "patches"
PAKS = REAL_GAME / "Nuts" / "Content" / "Paks"
MAPS = "Nuts/Content/Maps/PlayRoom/Hopscotch/"
H = "Cake/LevelSpecific/Hopscotch/"
HW = H + "HomeworkArea/"
ROPEWAY = H + "RopewayActor.as"
MATH = HW + "HomeworkChallengeMath.as"
PAPER = HW + "HomeworkMathPaper.as"
MEMORY = HW + "HomeworkChallengeMemory.as"
PEN = HW + "HomeworkPenCapability.as"
PEN_ACTOR = HW + "HomeworkPen.as"
CONNECT = HW + "HomeworkConnectPaper.as"
MAZE = H + "MarbleMaze.as"
PUMP = H + "PumpPaddle.as"
LEVERS = H + "HopscotchDungeon/HopscotchDungeonTimedPlatformsManager.as"
LEVER = "Vino/StickControlledLever/StickControlledLever.as"
HANGING = H + "HangingElevator.as"
FIDGET = H + "HopscotchElevator.as"
TOWER = H + "RotatingKaleidoscope.as"
TOUCHED = (ROPEWAY, MATH, PAPER, MEMORY, PEN, PEN_ACTOR, CONNECT, MAZE, PUMP, LEVERS, LEVER, HANGING, FIDGET, TOWER)
LEVEL_OFFSET_Z = -50000.0

HOPSCOTCH = source("ItoHopscotch.as")
COMPANION = source("ItoCompanionCapability.as")
RULES, _ = subset.load(HOPSCOTCH, ["MathComplement", "FruitName", "RopewayPointMissing", "RopewayRideReady", "ClassroomLate",
                                   "LeverReleaseDue"], subset.enums(HOPSCOTCH))
LIMITS = subset.constants(HOPSCOTCH)
HOMEWORK_SECTION = re.search(r'const FString HomeworkSection = "([^"]+)";', HOPSCOTCH).group(1)
COATHANGER = re.search(r'const FString CoathangerRopeway = "([^"]+)";', HOPSCOTCH).group(1)


def diff_of(rel):
    return (PATCHES / (rel + ".diff")).read_text(encoding="utf-8")


def added(rel):
    return "\n".join(line for hunk in patcher.parse(diff_of(rel)) for line in hunk.added)


def original(rel):
    path = REAL_GAME / "Nuts" / "Script" / rel
    if not path.exists():
        raise unittest.SkipTest("game scripts not installed")
    text, _ = patcher.decode_script(path.read_bytes())
    return text


def patched(rel):
    return patcher.apply(original(rel), diff_of(rel))


_PACKAGES = {}


def package(name):
    if not PAKS.is_dir():
        raise unittest.SkipTest("game paks not installed")
    if name not in _PACKAGES:
        _PACKAGES[name] = ue_assets.Package(*ue_assets.read_asset(sorted(PAKS.glob("*.pak")), MAPS + name + ".umap"))
    return _PACKAGES[name]


_LEVELS = {}


def level(name):
    if name not in _LEVELS:
        _LEVELS[name] = mc.analyze(package(name), MAPS + name + ".umap", {})
    return _LEVELS[name]


def script(name):
    pkg = package(name)
    level_script = mc.LevelScript(pkg, name)
    functions = {}
    for function in level_script.functions:
        if function.startswith("ExecuteUbergraph"):
            continue
        statements = level_script.statements(function)
        entry = ue_kismet.ubergraph_entry(statements)
        if entry and level_script.ubergraph:
            statements = ue_kismet.reachable(level_script.statements(level_script.ubergraph), entry[1])
        functions[function] = [fmt(statement) for statement in statements]
    return functions


def located(name, actor):
    x, y, z = level(name).actors[actor].location
    return (x, y, z + LEVEL_OFFSET_Z)


class RopewayTests(unittest.TestCase):
    def test_the_level_script_activates_the_section_the_mod_confirms(self):
        functions = script("Hopscotch_Ropeway_BP")
        finished = [lines for name, lines in functions.items() if "BP_HopscotchRopewayActor2_2" in name and "FRopewaySignature" in name]
        self.assertEqual(len(finished), 1)
        self.assertTrue(any("ActivateProgressPoint" in line and "'" + HOMEWORK_SECTION + "'" in line for line in finished[0]))
        homework = script("Hopscotch_Homework_BP")
        section = [lines for name, lines in homework.items() if name.startswith("HomeWorkSection")]
        self.assertTrue(section and any("StartMathChallenge" in line for line in section[0]))

    def test_the_ropeway_trigger_needs_the_grind_end_and_prepares_the_classroom(self):
        hopscotch = level("Hopscotch_BP")
        trigger = dict(hopscotch.actors["ProgressTrigger_Ropeway"].values["OnPlayerEnter"])
        handler = next(iter(trigger.values()))
        pkg = package("Hopscotch_BP")
        level_script = mc.LevelScript(pkg, "Hopscotch_BP")
        ubergraph = level_script.statements(level_script.ubergraph)
        entry = ue_kismet.ubergraph_entry(level_script.statements(handler))
        first = next(s for s in ubergraph if s.offset == entry[1])
        # EX_PopExecutionFlowIfNot on the level variable: the trigger does nothing until the grind end set it.
        self.assertEqual((first.op, first.children[0].name), (0x4F, "GrindSectionCompleted"))
        lines = script("Hopscotch_BP")
        self.assertTrue(any("ActivateProgressPoint" in l and "'" + COATHANGER + "'" in l for l in lines[handler]))
        done = dict(hopscotch.actors["GameplayTrigger_GrindSectionDone"].values["OnPlayerEnter"])
        setter = lines[next(iter(done.values()))]
        self.assertLess(next(i for i, l in enumerate(setter) if "GrindSectionCompleted" in l),
                        next(i for i, l in enumerate(setter) if "Hopscotch_BP##Closet" in l))
        coathanger = lines["Coathanger Ropeway__ProgressPoint"]
        self.assertTrue(any("PrepareProgressPoint" in l and "'" + HOMEWORK_SECTION + "'" in l for l in coathanger))
        calls = [s for s in ubergraph if s.name.endswith("ActivateProgressPoint") and s.children[1].value == COATHANGER]
        self.assertEqual([c.children[2].op for c in calls], [0x27])

    def test_the_adapter_repeats_the_triggers_call_only_when_the_grind_end_was_skipped(self):
        missing = RULES["RopewayPointMissing"]
        for active in ("Grind Section (PlayRoom/Hopscotch)", "Intro (PlayRoom/Hopscotch)", ""):
            self.assertTrue(missing(subset.Text(active)), active)
        for active in ("Closet (PlayRoom/Hopscotch)", "MINIGAME_ThrowingHoops (PlayRoom/Hopscotch)", "Coathanger Ropeway (PlayRoom/Hopscotch)",
                       "HomeWorkSection (PlayRoom/Hopscotch)"):
            self.assertFalse(missing(subset.Text(active)), active)
        text = patched(ROPEWAY)
        seat = body(text, "void ItoSeatCompanion(")
        self.assertIn("Progress::ActivateProgressPoint(ItoHopscotch::CoathangerRopeway, true);", seat)
        self.assertLess(seat.index("ItoHopscotch::RopewayPointMissing("), seat.index("Progress::ActivateProgressPoint("))
        self.assertNotIn("RopewayActivated(", seat)
        self.assertEqual(sum(added(rel).count("Progress::ActivateProgressPoint(") for rel in TOUCHED), 1)
        self.assertNotIn("HomeworkSection)", added(ROPEWAY).replace("ItoHopscotch::HomeworkSection", ""))

    def test_the_companion_boards_once_the_classroom_is_prepared(self):
        ready = RULES["RopewayRideReady"]
        T = subset.Text
        coathanger, homework = T("Coathanger Ropeway (PlayRoom/Hopscotch)"), T("HomeWorkSection (PlayRoom/Hopscotch)")
        self.assertFalse(ready(coathanger, T(""), 0.0))
        self.assertTrue(ready(coathanger, T("HomeWorkSection (PlayRoom/Hopscotch)"), 0.0))
        self.assertFalse(ready(coathanger, T(""), LIMITS["RopewayPrepareLimit"] - 0.1))
        self.assertTrue(ready(coathanger, T(""), LIMITS["RopewayPrepareLimit"]))
        self.assertTrue(ready(homework, T(""), 0.0))
        grind = T("Grind Section (PlayRoom/Hopscotch)")
        self.assertFalse(ready(grind, homework, LIMITS["RopewayActivationLimit"] - 0.1))
        self.assertTrue(ready(grind, T(""), LIMITS["RopewayActivationLimit"]))
        self.assertGreater(LIMITS["RopewayActivationLimit"], LIMITS["RopewayPrepareLimit"])
        text = patched(ROPEWAY)
        take = body(text, "void ItoTakeHanger(")
        self.assertLess(take.index("ItoHopscotch::RopewayRideReady("), take.index("RopewayActivated("))
        self.assertIn('"Ropeway: waiting for the classroom to load."', take)
        self.assertIn('ItoCoop::EnterSeat(Companion, this, "ropeway hanger");', take)
        self.assertNotIn(", true);", take.split("ItoCoop::EnterSeat(")[1].split("\n")[0])
        grab = body(text, "void RopewayActivated(")
        self.assertLess(grab.index("ItoSeatCompanion(Player);"), grab.index("DoubleInteract.StartInteracting(Player);"))
        deny = (PATCHES / "Vino/Interactions/DoubleInteractComponent.as.diff").read_text(encoding="utf-8")
        self.assertIn('Denied.Add("RopewayActor");', deny)

    def test_the_watch_confirms_the_math_challenge_without_retrying(self):
        text = patched(ROPEWAY)
        tick = body(text, "void Tick(")
        self.assertLess(tick.index("ItoWatchRide();"), tick.index("if (!bRopewayShouldMove)"))
        watch = body(text, "void ItoWatchRide(")
        self.assertIn("!PlayersUsingRopeway.Contains(ItoHuman)", watch)
        self.assertIn('"Ropeway: transporting both players."', watch)
        self.assertIn('"Homework: waiting for the original activation event."', watch)
        self.assertLess(watch.index("ItoClassroomStarted()"), watch.index("ItoHopscotch::ClassroomLate("))
        self.assertIn("ItoCoop::LeaveSeat(", watch)
        self.assertNotIn("ActivateProgressPoint", watch)
        started = body(text, "bool ItoClassroomStarted(")
        self.assertIn("Challenge.bTimerIsActive || Challenge.CurrentMathChallenge != EHomeworkMathChallenge::Challenge01", started)
        self.assertGreater(LIMITS["ClassroomStartLimit"], 2.0 + 1.0)
        self.assertFalse(RULES["ClassroomLate"](LIMITS["ClassroomStartLimit"] - 0.1))
        self.assertTrue(RULES["ClassroomLate"](LIMITS["ClassroomStartLimit"]))

    def test_log_045_the_grind_end_was_skipped_so_the_classroom_never_prepared(self):
        lines = session_log("045")
        ride = original(ROPEWAY)
        duration = float(re.search(r"float RopewayDuration = ([\d.]+)f;", ride).group(1))
        seated = next(i for i, l in enumerate(lines) if "ropeway hanger of BP_HopscotchRopewayActor_C 'BP_HopscotchRopewayActor2_2'" in l)
        released = next(i for i in range(seated, len(lines)) if "no vehicle in use any more" in lines[i])
        self.assertGreater(released, seated)
        self.assertEqual(duration, 6.0)
        left_rail = [l for l in lines[:seated] if "crossing of the grind rails completed" in l][-1]
        x, y, z = (float(v) for v in re.search(r"at \((-?\d+), (-?\d+), (-?\d+)\)", left_rail).groups())
        cx, cy, cz = located("Hopscotch_BP", "GameplayTrigger_GrindSectionDone")
        # Trigger brush half extents from its convex hull and scale (yaw -90): 194 uu along x, 818 uu along z.
        self.assertLess(z, cz - 818.0)
        self.assertLess(x, cx - 194.0)
        later = [l for l in lines[seated:] if "[Report]" in l and "checkpoint=" in l]
        self.assertTrue(later and all("checkpoint=Grind Section" in l for l in later))
        respawn = next(re.search(r"Cody respawned at \((-?\d+), (-?\d+), (-?\d+)\)", l) for l in lines[released:] if "Cody respawned at" in l)
        start = located("Hopscotch_BP", "Checkpoint16")
        where = tuple(float(v) for v in respawn.groups())
        self.assertLess(abs(where[0] - start[0]), 5.0)
        self.assertLess(abs(where[2] - start[2]), 10.0)
        self.assertTrue(all("HomeWorkSection" not in l for l in lines))


class TrailTests(unittest.TestCase):
    def test_a_ride_discards_the_trail_walked_before_boarding(self):
        watch = body(COMPANION, "void WatchHuman(")
        self.assertIn("WatchHumanRide(Human, Location);", watch)
        ride = body(COMPANION, "void WatchHumanRide(")
        self.assertIn("Human.GetAttachParentActor()", ride)
        self.assertIn("Location.Distance(HumanRideStart) > RideTrailReset", ride)
        self.assertIn("InvalidateTrail(", ride)

    def test_log_045_companion_walked_the_pre_ride_trail_and_fell(self):
        lines = session_log("045")
        released = next(i for i, l in enumerate(lines) if "no vehicle in use any more" in l)
        follow = next(l for l in lines[released:] if "companion starts to Follow" in l)
        target = tuple(float(v) for v in re.search(r"toward \((-?\d+), (-?\d+), (-?\d+)\)", follow).groups())
        arrival = located("Hopscotch_Ropeway_BP", "MayRopewayJumpToActor")
        hanger = located("Hopscotch_Ropeway_BP", "BP_HopscotchRopewayActor2_2")
        self.assertLess(math.dist(target[:2], hanger[:2]), 1500.0)
        self.assertGreater(math.dist(target[:2], arrival[:2]), 20000.0)
        self.assertTrue(any("invalid physical state: falling" in l for l in lines[released:released + 20]))


class MathTests(unittest.TestCase):
    def test_every_question_has_an_answer_and_the_complement_is_the_other_box(self):
        text = original(MATH)
        low, high = (int(v) for v in re.search(r"FMath::RandRange\((\d+), (\d+)\)", text).groups())
        boxes = len(re.findall(r"BoxArray\.Add\(Box0\d\);", original(PAPER)))
        self.assertEqual(boxes, 9)
        for answer in range(low, high + 1):
            reachable = 0
            for human in range(0, boxes + 1):
                needed = RULES["MathComplement"](answer, human)
                expected = answer - human if 1 <= human <= 9 and 1 <= answer - human <= 9 and answer - human != human else 0
                self.assertEqual(needed, expected, (answer, human))
                reachable += needed != 0
            self.assertGreater(reachable, 0, answer)

    def test_the_paper_leaves_the_ring_to_the_original_loop_and_walks_the_companion_to_the_complement(self):
        source_paper = original(PAPER)
        self.assertIn("int Index = Cast<AHazePlayerCharacter>(Actor) == Game::GetCody() ? 0 : 1;", source_paper)
        self.assertIn("if (i != BoxesOverlapping[1])", source_paper)
        text = patched(PAPER)
        self.assertNotIn("BoxesOverlapping[", added(PAPER))
        tick = body(text, "void Tick(")
        order = [tick.index(step) for step in ("CheckIfBoxesOverlapping();", "ItoGuideCompanion(DeltaTime);", "SetRing01Location();", "CheckIfAnswerHasChanged();")]
        self.assertEqual(order, sorted(order))
        guide = body(text, "void ItoGuideCompanion(")
        self.assertIn("BoxArray[i].IsOverlappingActor(Human)", guide)
        self.assertIn("ItoHopscotch::MathComplement(HomeworkChallengeMath.Answer, Picked)", guide)
        self.assertIn("BoxArray[Needed - 1].WorldLocation", guide)
        self.assertIn("ItoHopscotch::WalkCompanion(", guide)

    def test_the_companion_body_in_the_human_box_no_longer_drops_the_human_ring(self):
        def original_loop(boxes_of, slots):
            # CheckIfBoxesOverlapping as shipped: box order, the other slot's box refused, reset while a player is not found yet.
            found = [False, False]
            for i in range(9):
                for index in boxes_of.get(i, []):
                    found[index] = True
                    slots[index] = i if i != slots[1 - index] else -1
                for index in (0, 1):
                    if not found[index]:
                        slots[index] = -1
            return slots
        for human_slot in (0, 1):
            companion_slot = 1 - human_slot
            for human_box in range(9):
                shared = {human_box: [companion_slot, human_slot]}
                self.assertEqual(original_loop(shared, [-1, -1])[human_slot], -1)
                for answer in range(5, 18):
                    slots = original_loop(shared, [-1, -1])
                    slots[human_slot] = human_box
                    slots[companion_slot] = RULES["MathComplement"](answer, human_box + 1) - 1
                    if slots[companion_slot] >= 0:
                        self.assertEqual(slots[0] + 1 + slots[1] + 1, answer)
                        self.assertNotEqual(slots[0], slots[1])

    def test_the_desk_tells_the_hud_and_ends_on_the_original_completion(self):
        text = patched(MATH)
        self.assertNotIn("NewAnswerArray[1 - HumanSlot] =", text)
        self.assertNotIn("NewAnswerArray[HumanSlot] =", text)
        post = body(text, "void ItoPostMath(")
        for needed in ('"Math: the companion walks to " + ItoNeeded + " to complete "', '"Math: the companion stands on " + ItoNeeded + " for "',
                       "ItoHopscotch::MathChoices(Answer)", 'ItoHopscotch::PostTask("Math desk"'):
            self.assertIn(needed, post)
        step = body(text, "void NetChallengeStepCompleted(")
        self.assertLess(step.index("ChallengeCompleted.Broadcast(this);"), step.index('ItoHopscotch::EndTask("Math desk"'))
        self.assertIn("MathComplement(Answer, Number) == 0", body(HOPSCOTCH, "FString MathChoices("))


class MemoryTests(unittest.TestCase):
    def test_fruit_names_follow_the_original_enum(self):
        enum = re.search(r"enum EMemoryFruit\s*\{([^}]*)\}", original(HW + "HomeworkMemoryCard.as")).group(1)
        fruits = [name.strip() for name in enum.split(",") if name.strip()]
        self.assertEqual(len(fruits), 6)
        plural = {"Banana": "bananas", "Cherry": "cherries", "Eggplant": "eggplants", "Orange": "oranges", "Pear": "pears", "Strawberry": "strawberries"}
        for index, fruit in enumerate(fruits):
            self.assertEqual(RULES["FruitName"](index), plural[fruit])

    def test_the_level_deals_six_pairs(self):
        challenge = level("Hopscotch_Homework_BP").actors["BP_HopscotchHomeworkChallengeMemory_2"]
        cards = challenge.values.get("MemoryCardArray", [])
        self.assertEqual(len(cards), 12)
        deal = original(MEMORY)
        self.assertEqual(len(re.findall(r"SetAnimal\(EMemoryFruit::\w+\);", deal)), 12)

    def test_the_partner_is_the_true_match_after_any_shuffle(self):
        text = patched(MEMORY)
        queue = body(text, "void ItoQueueMatch(")
        self.assertIn("for (AHomeworkMemoryCard Card : MemoryCardArray)", queue)
        self.assertIn("Card != Turned && !Card.bCardIsFlipped && Card.MemoryFruit == Fruit", queue)
        self.assertNotIn("MemoryCardArray[", added(MEMORY))
        fruits = [i // 2 for i in range(12)]
        for seed in range(200):
            rng = random.Random(seed)
            cards = list(range(12))
            rng.shuffle(cards)
            remaining = list(cards)
            while remaining:
                turned = rng.choice(remaining)
                partner = [card for card in remaining if card != turned and fruits[card] == fruits[turned]]
                self.assertEqual(len(partner), 1)
                remaining.remove(turned)
                remaining.remove(partner[0])

    def test_the_companion_walks_to_the_card_and_turns_it_through_its_own_interaction_once_per_human_card(self):
        text = patched(MEMORY)
        flipped = body(text, "void CardFlippedEvent(")
        self.assertLess(flipped.index("CardsFlippedCounter++;"), flipped.index("ItoQueueMatch(Animal, MemoryCard);"))
        self.assertIn("if (CardsFlippedCounter == 1)\n\t\t\t\tItoQueueMatch(Animal, MemoryCard);", flipped)
        walk = body(text, "void ItoWalkToPartner(")
        self.assertLess(walk.index("CardsFlippedCounter != 1 || MemoryCard01 != ItoTurned"), walk.index("ItoPartner.InteractionPoint.StartActivating(ItoCompanion);"))
        self.assertLess(walk.index("ItoHopscotch::WalkCompanion("), walk.index("ItoPartner.InteractionPoint.StartActivating(ItoCompanion);"))
        self.assertLess(walk.index("StartActivating(ItoCompanion);"), walk.index("ItoPartner.InteractActivated(ItoPartner.InteractionPoint, ItoCompanion);"))
        self.assertIn('ItoCoop::CompanionPartFor(this, Human, "HomeworkMemory"', body(text, "void ItoQueueMatch("))
        self.assertIn('"Memory: the companion turns the matching " + ItoHopscotch::FruitName(int(ItoPartner.MemoryFruit)) + "."', body(text, "void ItoPostMemory("))
        self.assertIn('ItoHopscotch::EndTask("Memory desk"', body(text, "void NetCheckIfChallengeIsCompleted("))


class PenTests(unittest.TestCase):
    def test_the_paper_needs_both_handles_and_each_character_holds_its_own(self):
        self.assertIn("&& HomeworkPen.PlayerHorizontal != nullptr && HomeworkPen.PlayerVertical != nullptr)", original(CONNECT))
        detach = body(original(PEN_ACTOR), "void DetachFromPen(")
        self.assertIn("if (Player == PlayerVertical)\n\t\t\tPlayerVertical = nullptr;", detach)
        self.assertIn("if (Player == PlayerHorizontal)\n\t\t\tPlayerHorizontal = nullptr;", detach)
        text = patched(PEN_ACTOR)
        self.assertNotIn("PlayerVertical = ", added(PEN_ACTOR))
        self.assertNotIn("PlayerHorizontal = ", added(PEN_ACTOR))
        approach = body(text, "void ItoApproachFreeHandle(")
        self.assertIn("Free.StartActivating(Companion);", approach)
        self.assertLess(approach.index("Free.StartActivating(Companion);"), approach.index("HorizontalInteractionPointActivated(Free, Companion);"))

    def test_the_free_axis_uses_the_original_mapping(self):
        tick = body(original(PEN), "void TickActive(")
        self.assertIn("Pen.MovePenHorizontal(-HorizontalStick.X, Player);", tick)
        self.assertIn("Pen.MovePenVertical(-VerticalStick.Y, Player);", tick)
        drive = body(patched(PEN), "void ItoDriveFromHumanStick(")
        self.assertIn("if (Direction == 0)\n\t\t\tPen.MovePenHorizontal(-Stick.X, Player);\n\t\telse\n\t\t\tPen.MovePenVertical(-Stick.Y, Player);", drive)
        self.assertEqual(patcher.parse(diff_of(CONNECT)) and "PlayerHorizontal" in added(CONNECT), False)


class MazeTests(unittest.TestCase):
    def test_one_player_reaches_the_full_tilt_of_both_axes(self):
        tilt = original("Vino/Tilt/TiltComponent.as")
        self.assertIn("XLength = FMath::Clamp(Dir.DotProduct(CompToRotate.RightVector) / (TrackingLength.X / 2), -1.f, 1.f);", tilt)
        self.assertIn("YLength = FMath::Clamp(Dir.DotProduct(CompToRotate.ForwardVector * -1) / (TrackingLength.Y / 2), -1.f, 1.f);", tilt)
        self.assertIn("NewRoll = FMath::GetMappedRangeValueClamped(FVector2D(0.f, 1.f), FVector2D(0.f, MaxRotation.X), CombinedXLength);", tilt)
        self.assertIn("if (CodyRotationLock.bLocked)", tilt)

    def test_the_human_alone_keeps_the_original_sign_of_both_axes(self):
        tilt = original("Vino/Tilt/TiltComponent.as")
        self.assertIn("CombinedXLength += XLength;", tilt)
        self.assertIn("CombinedYLength += YLength;", tilt)
        maze_added = added(MAZE)
        for touched in ("TrackingLength", "RightVector", "ForwardVector", "MaxRotation", "LockRotationFromPlayer(Human", "SetRelativeRotation"):
            self.assertNotIn(touched, maze_added)
        self.assertNotIn("Vino/Tilt/TiltComponent.as", [str(p.relative_to(PATCHES)).replace("\\", "/")[:-5] for p in PATCHES.rglob("*.diff")])

    def test_both_mazes_start_from_their_double_interaction(self):
        events = {(e.actor, e.delegate): [(x.target, x.member) for x in e.effects] for e in level("Hopscotch_Dungeon_BP").events}
        for actor, maze in (("DoubleInteractionActor_MarbleMaze01", "BP_HopscotchMarbleMaze3"), ("DoubleInteractionActor_MarbleMaze2", "BP_HopscotchMarbleMaze2_4")):
            self.assertIn((maze, "StartMarbleMaze"), events[(actor, "OnDoubleInteractionCompleted")])

    def test_the_companion_weight_and_lock_are_left_out(self):
        text = patched(MAZE)
        self.assertIn("ItoSoloTilt();", body(text, "void Tick("))
        solo = body(text, "void ItoSoloTilt(")
        self.assertLess(solo.index("!bMarbleMazeActive || bMarbleMazeCurrentlyFrozen"), solo.index("ItoDropCompanion(InnerTiltComp, Companion)"))
        self.assertIn("ItoDropCompanion(OuterTiltComp, Companion)", solo)
        self.assertIn('"Maze: the human\'s position controls both tilt axes; the companion\'s weight is left out."', solo)
        drop = body(text, "bool ItoDropCompanion(")
        self.assertIn("Tilt.LeaveTiltActor(Companion);", drop)
        self.assertIn("Tilt.ClearRotationLockFromPlayer(Companion);", drop)
        self.assertIn('ItoHopscotch::EndTask("Marble maze"', body(text, "void NetBallIsAtGoalLoc("))


class LeverTests(unittest.TestCase):
    def test_a_held_lever_keeps_its_position_and_returns_only_when_released(self):
        tick = body(original(LEVER), "void Tick(")
        self.assertIn("else\n\t\t\t\t\tStickVelocity = 0.f;", tick)
        self.assertIn("else if (bAutoReturnToNeutral)", tick)

    def test_the_crossing_ends_on_a_door_lever_that_needs_both_players(self):
        dungeon = level("Hopscotch_Dungeon_BP")
        manager = dungeon.actors["BP_HopscotchDungeonTimedPlatformsManager_4"].values
        doors = [manager[k].rsplit(".", 1)[1] for k in ("LeftDoorOpenLever", "RightDoorOpenLever")]
        self.assertEqual(sorted(doors), ["BP_StickControlledLever3", "BP_StickControlledLever4"])
        self.assertTrue(manager.get("BothPressurePlatesPressedEvent"))
        platforms = [a.location for a in dungeon.actors.values() if a.cls == "BP_HopscotchDungeonTimedPlatform_C"]
        self.assertEqual(len(platforms), 4)
        held = [dungeon.actors[manager[k].rsplit(".", 1)[1]].location for k in ("LeftLever", "RightLever")]
        # The door levers stand within 2600 uu of the platform levers, so no distance tells the crossing apart.
        self.assertLess(max(math.dist(h, dungeon.actors[d].location) for h in held for d in doors), 2700.0)
        due = RULES["LeverReleaseDue"]
        self.assertFalse(due(False, False))
        self.assertTrue(due(True, False))
        self.assertTrue(due(False, True))
        self.assertNotIn("LeverHoldReach", HOPSCOTCH)

    def test_the_companion_trades_its_platform_lever_for_the_partner_door_lever(self):
        manager = patched(LEVERS)
        begin = body(manager, "void BeginPlay(")
        self.assertIn("ItoLink(LeftDoorOpenLever, RightDoorOpenLever);", begin)
        watch = body(manager, "void ItoWatchLevers(")
        self.assertIn("LeftDoorOpenLever.PlayerUsingLever == Human", watch)
        self.assertIn("ItoHopscotch::LeverReleaseDue(Door != nullptr, IsPlayerDead(Human))", watch)
        self.assertLess(watch.index("Held.NetForceStopLever();"), watch.index("bItoTradeLever = Door != nullptr;"))
        self.assertIn("ItoJoinDoor(Door, Companion);", watch)
        join = body(manager, "void ItoJoinDoor(")
        for needed in ("if (!bItoTradeLever", "Door.ItoPartner.PlayerUsingLever == Companion", "Companion.GetAttachParentActor() != nullptr",
                       "ItoHopscotch::DoorJoinRetry", "Interaction.StartActivating(Companion);"):
            self.assertIn(needed, join)
        lever = patched(LEVER)
        start = body(lever, "void LeverActivated(")
        self.assertIn("Partner.GetAttachParentActor() == nullptr", start)
        self.assertIn("PlayerUserInput = ItoPartner.PlayerUserInput;", body(lever, "void SetPlayerInput("))

    def test_only_the_platform_pair_is_held_and_both_pairs_work_without_automatic_companion(self):
        manager = patched(LEVERS)
        begin = body(manager, "void BeginPlay(")
        self.assertIn("LeftLever.bItoHoldForCrossing = true;", begin)
        self.assertNotIn("DoorOpenLever.bItoHoldForCrossing", begin)
        watch = body(manager, "void ItoWatchLevers(")
        self.assertIn('"Lever: holding the platform for the human."', watch)
        self.assertLess(watch.index("ItoHopscotch::LeverReleaseDue("), watch.index("Held.NetForceStopLever();"))
        lever = patched(LEVER)
        self.assertIn("&& !bItoHoldForCrossing)\n\t\t\tItoPartner.NetForceStopLever();", body(lever, "void LeverDeActivated("))
        self.assertNotIn("ItoCoop::CanDrive", lever)
        self.assertEqual(lever.count('ItoCoop::CanDoPart('), 2)


class PumpTests(unittest.TestCase):
    def test_the_original_pound_inflates_the_cushion_under_whoever_stands_on_it(self):
        text = original(PUMP)
        self.assertIn("NetReadyToLaunchPlayer(WhopeeCushionToTrigger.CushionOverlapCheck());", text)
        paddles = [a for a in level("Hopscotch_Dungeon_BP").actors.values() if a.cls.startswith("BP_HopscotchPumpPaddle")]
        self.assertGreaterEqual(len(paddles), 4)
        self.assertTrue(all(a.values.get("WhopeeCushionToTrigger") for a in paddles))

    def test_the_companion_pounds_once_the_human_settled_on_the_cushion(self):
        text = patched(PUMP)
        self.assertIn("ItoPumpForHuman(DeltaTime);", body(text, "void Tick("))
        pump = body(text, "void ItoPumpForHuman(")
        for needed in ("WhopeeCushionToTrigger.BoxCollision.IsOverlappingActor(Human)", "Movement.IsGrounded()",
                       "ItoStanding < ItoHopscotch::PumpSettle", 'ItoCoop::CompanionPartFor(this, Human, "PumpPaddle"',
                       '"Air Pump: waiting for the human to stand on the launcher."'):
            self.assertIn(needed, pump)
        self.assertLess(pump.index("bGroundPounded"), pump.index("ButtonGroundPounded(Companion);"))
        self.assertLess(pump.index("ItoStanding < ItoHopscotch::PumpSettle"), pump.index("ButtonGroundPounded(Companion);"))


    def test_the_launch_finds_the_human_not_the_companion(self):
        cushion = original(H + "WhoopeeCushion.as")
        check = body(cushion, "AHazePlayerCharacter CushionOverlapCheck(")
        self.assertIn("return Player;", check)
        launch = body(cushion, "void LaunchPlayer(")
        self.assertIn('Player.SetCapabilityActionState(n"Bouncing", EHazeActionState::Active);', launch)
        pump = body(patched(PUMP), "void ItoPumpForHuman(")
        guard = pump.index("WhopeeCushionToTrigger.BoxCollision.IsOverlappingActor(Companion)")
        self.assertLess(guard, pump.index("Companion.SmoothSetLocationAndRotation(ActorLocation"))
        self.assertLess(guard, pump.index("ButtonGroundPounded(Companion);"))
        self.assertIn("if (!Player.OtherPlayer.HasControl())", body(original(PUMP), "void ButtonGroundPounded("))


class TowerTests(unittest.TestCase):
    def test_an_unheld_tower_turns_back_to_zero(self):
        tick = body(original(TOWER), "void Tick(")
        self.assertIn("if (!bInteractedWith && CurrentYaw > 0.f)", tick)
        self.assertIn("float YawToApply = CurrentYaw - RotationMultiplier * ActorDeltaSeconds;", tick)
        towers = [a for a in level("Kaleidoscope_BP").actors.values() if a.cls == "BP_HopscotchRotatingKaleidoscope_C"]
        self.assertEqual(len(towers), 3)

    def test_the_companion_holds_the_tower_where_the_human_left_it(self):
        text = patched(TOWER)
        stopped = body(text, "void StoppedInteracting(")
        self.assertLess(stopped.index("AHazePlayerCharacter Leaving = PlayerUsingKaleidoscope;"), stopped.index("PlayerUsingKaleidoscope = nullptr;"))
        self.assertLess(stopped.index("bInteractedWith = false;"), stopped.index("ItoHoldFor(Leaving);"))
        hold = body(text, "void ItoHoldFor(")
        self.assertIn('ItoCoop::CompanionPartFor(this, Player, "RotatingKaleidoscope"', hold)
        self.assertIn("CurrentYaw <= 0.f", hold)
        self.assertIn("bInteractedWith = true;", hold)
        self.assertIn("bInteractedWith = true;", body(text, "void InteractionCompActivated("))
        self.assertIn("if (PlayerUsingKaleidoscope == nullptr || !PlayerUsingKaleidoscope.HasControl())", body(text, "void RotateKaleidoscope("))


class TaskTests(unittest.TestCase):
    def test_one_owner_holds_the_companion_for_crossings_and_tasks(self):
        watch = body(HOPSCOTCH, "bool WatchTraversal(")
        self.assertLess(watch.index("if (HoldTask(State))"), watch.index("HopscotchRail(Human)"))
        post = body(HOPSCOTCH, "void PostTask(")
        for needed in ("ClaimOwner = Owner;", "State.Task.Owner = ClaimOwner;", "State.Task.bFollowAllowed = false;", "State.Task.bRegroupAllowed = false;",
                       "!IsTraversalSurface(Floor)"):
            self.assertIn(needed, post)
        hold = body(HOPSCOTCH, "bool HoldTask(")
        self.assertIn("ItoAuthority::Post(State.Task);", hold)
        self.assertIn("no result confirmed", hold)
        self.assertIn("ItoAuthority::Release(ClaimOwner,", hold)
        end = body(HOPSCOTCH, "void EndTask(")
        self.assertIn("const FString ClaimOwner = State.Task.Owner;", end)
        self.assertLess(end.index("ItoAuthority::Confirm("), end.index("ItoAuthority::Release(ClaimOwner"))

    def test_the_hud_lines_name_the_real_task(self):
        texts = "\n".join(added(rel) for rel in TOUCHED)
        for line in ("Math: the companion walks to ", "Memory: the companion turns the matching ", "Maze: ", "Lever: holding the platform for the human.",
                     "Air Pump: waiting for the human to stand on the launcher.", "Elevator: both controls active.",
                     "Ropeway: transporting both players.", "Homework: waiting for the original activation event.",
                     "Pen: each character holds its own handle; the human's stick drives both axes."):
            self.assertIn(line, texts)

    def test_hopscotch_bounce_pads_are_crossings_not_floors(self):
        kind = body(HOPSCOTCH, "FString SurfaceKind(")
        self.assertIn("Cast<ABouncePad>(Actor) != nullptr && InHopscotch(Actor)", kind)
        lines = session_log("045")
        self.assertTrue(any("grounded on BP_BouncePad_Abacus_C 'BP_BouncePad_Abacus6'" in l for l in lines))
        self.assertEqual(level("Hopscotch_BP").actors["BP_BouncePad_Abacus6"].cls, "BP_BouncePad_Abacus_C")


class HygieneTests(unittest.TestCase):
    def test_patches_are_extension_only_and_gated(self):
        for rel in TOUCHED:
            self.assertEqual(patcher.is_extension_only(diff_of(rel)), [], rel)
            self.assertEqual(script_lint.gate_problems(rel, diff_of(rel)), [], rel)

    def test_no_struct_temporary_in_a_conditional_and_no_fixed_character(self):
        sources = {path.name: path.read_text(encoding="utf-8") for path in (ROOT / "mod/Script/ItTakesOne").glob("*.as")}
        functions = script_lint.struct_returning_functions(sources)
        self.assertEqual(script_lint.conditional_temporary_problems("ItoHopscotch.as", HOPSCOTCH, functions), [])
        for rel in TOUCHED:
            self.assertEqual(script_lint.conditional_temporary_problems(rel, patched(rel), functions), [], rel)
            for forbidden in ("Game::GetCody()", "Game::GetMay()", "SaveAtProgressPoint", "Save::", "TeleportActor"):
                self.assertNotIn(forbidden, added(rel), rel)


if __name__ == "__main__":
    unittest.main()
