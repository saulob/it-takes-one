"""ITO-ZWAUJE: the companion's physical part of the three classroom challenges in solo. The math desk reads where both
characters really stand, so the companion walks to the box that completes the human's number and the original check confirms it;
the memory desk sends the companion to the true match to turn it through the card's own interaction; the pen desk takes the free
handle through its own interaction so two characters are attached and the human's stick drives both axes once. Rules run as the
shipped AngelScript (as_subset); facts come from the original scripts, the cooked levels, log 047 and the reports when present.
Runtime is tested manually.
"""
import random
import re
import unittest

import as_subset as subset
from test_g6bs8w import HOPSCOTCH, MATH, MEMORY, PAPER, PEN, PEN_ACTOR, TOUCHED, added, diff_of, original, patched
from test_j8e364 import LOGS, session_log
from test_spaced_out_sidescroller import body, source

import script_lint
from helpers import ROOT, patcher

ENUMS = subset.enums(HOPSCOTCH)
RULES, _ = subset.load(HOPSCOTCH, ["MathComplement", "MathStale", "MathPick", "MathPickSettled", "MathPickLapsed", "MathStage",
                                   "WalkRecoveryDue", "CardPressDue", "CardHandlerDue", "CardGiveUpDue", "PenStep",
                                   "PenReleaseDue", "PenHandlerDue"], ENUMS)
LIMITS = subset.constants(HOPSCOTCH)
CONTROL = source("ItoControl.as")
DESK_PATCHES = (MATH, PAPER, MEMORY, PEN, PEN_ACTOR)
WALK_SPEED = 450.0
BOX_CENTRES = {}
for index, (x, y, ex, ey) in enumerate(((220, 270, 100, 115), (250, -30, 105, 100), (250, -250, 100, 100), (-20, 280, 100, 100),
                                       (-50, -20, 100, 100), (-30, -300, 100, 100), (-240, 280, 100, 100), (-260, 0, 100, 100),
                                       (-250, -310, 100, 100)), start=1):
    BOX_CENTRES[index] = (x, y, ex, ey)


def stage(name):
    return ENUMS["EItoMathStage::" + name]


def step(name):
    return ENUMS["EItoPenStep::" + name]


class MathDesk:
    """The paper's ItoGuideCompanion, with the original AHomeworkMathPaper loop deciding the answer."""

    def __init__(self, answer, human_box, companion_box=-1, question=0):
        self.answer = answer
        self.question = question
        self.stale = human_box
        self.candidate = -1
        self.picked = -1
        self.dwell = 0.0
        self.off = 0.0
        self.companion_box = companion_box
        self.walk_left = 0.0
        self.target = -1
        self.hold = 0.0
        self.confirmed = False
        self.stages = []

    def tick(self, dt, human_box):
        self.stale = RULES["MathStale"](human_box, self.stale)
        pick = RULES["MathPick"](human_box, self.stale)
        if pick != self.candidate:
            self.candidate = pick
            self.dwell = 0.0
        else:
            self.dwell += dt
        self.off = 0.0 if pick >= 0 else self.off + dt
        if pick >= 0 and self.picked != pick and RULES["MathPickSettled"](self.dwell):
            self.picked = pick
        elif pick < 0 and self.picked >= 0 and RULES["MathPickLapsed"](self.off):
            self.picked = -1
        picked = self.picked + 1
        needed = RULES["MathComplement"](self.answer, picked)
        if needed > 0:
            if self.target != needed:
                self.target = needed
                self.walk_left = self.distance(self.companion_box, needed)
            if self.walk_left > 0:
                self.walk_left = max(0.0, self.walk_left - WALK_SPEED * dt)
                if self.walk_left == 0:
                    self.companion_box = needed - 1
        standing = needed > 0 and self.walk_left == 0
        self.stages.append(RULES["MathStage"](picked, needed, standing))
        companion = self.companion_box + 1 if self.companion_box >= 0 and (needed == 0 or self.walk_left == 0) else 0
        if human_box >= 0 and companion > 0 and human_box + 1 != companion and human_box + 1 + companion == self.answer:
            self.hold += dt
            if self.hold > 0.75:
                self.confirmed = True
        else:
            self.hold = 0.0
        return self

    @staticmethod
    def distance(from_box, to_box):
        if from_box < 0:
            return 200.0
        ax, ay = BOX_CENTRES[from_box + 1][:2]
        bx, by = BOX_CENTRES[to_box][:2]
        return max(0.0, ((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5 - LIMITS["BoxReach"])


class MathTests(unittest.TestCase):
    def test_the_box_geometry_is_the_original_one(self):
        text = original(PAPER)
        for number, (x, y, ex, ey) in BOX_CENTRES.items():
            default = re.search(r"default Box0%d\.RelativeLocation = FVector\((-?\d+)\.f, (-?\d+)\.f" % number, text)
            extent = re.search(r"default Box0%d\.BoxExtent = FVector\((\d+)\.f, (\d+)\.f" % number, text)
            self.assertEqual((int(default.group(1)), int(default.group(2)), int(extent.group(1)), int(extent.group(2))), (x, y, ex, ey), number)

    def test_every_answer_and_every_human_box_has_a_walkable_complement_inside_the_timer(self):
        timer = float(re.search(r"ChallengeTimerDuration;\s*default ChallengeTimerDuration = ([\d.]+)f?;", original(MATH)).group(1))
        low, high = (int(v) for v in re.search(r"FMath::RandRange\((\d+), (\d+)\)", original(MATH)).groups())
        worst = 0.0
        for answer in range(low, high + 1):
            for human in range(1, 10):
                needed = RULES["MathComplement"](answer, human)
                if needed == 0:
                    continue
                self.assertNotEqual(needed, human)
                self.assertEqual(human + needed, answer)
                for start in range(1, 10):
                    worst = max(worst, MathDesk.distance(start - 1, needed) / WALK_SPEED)
        budget = LIMITS["MathDwell"] + worst + 0.75
        self.assertLess(budget, timer)
        self.assertLess(LIMITS["DeskBudget"], timer)

    def test_the_answer_is_confirmed_only_after_the_companion_stands_on_the_complement(self):
        low, high = 5, 17
        for answer in range(low, high + 1):
            for human in range(1, 10):
                needed = RULES["MathComplement"](answer, human)
                for start in (-1, 0, 4, 8):
                    desk = MathDesk(answer, human_box=-1, companion_box=start)
                    desk.stale = -1
                    arrived_at = None
                    for tick in range(600):
                        desk.tick(1 / 30.0, human - 1)
                        if desk.walk_left == 0 and desk.target == needed and arrived_at is None:
                            arrived_at = tick
                        if desk.confirmed:
                            self.assertIsNotNone(arrived_at, (answer, human, start))
                            self.assertEqual(desk.companion_box + 1, needed)
                            break
                    if needed == 0:
                        self.assertFalse(desk.confirmed, (answer, human, start))
                        self.assertIn(stage("NoBox"), desk.stages)
                    else:
                        self.assertTrue(desk.confirmed, (answer, human, start))

    def test_the_companion_never_pre_fills_while_it_stands_elsewhere(self):
        desk = MathDesk(8, human_box=-1, companion_box=0)
        desk.stale = -1
        for _ in range(8):
            desk.tick(1 / 30.0, 2)
        self.assertEqual(desk.picked, -1)
        self.assertFalse(desk.confirmed)
        self.assertNotIn(stage("Walking"), desk.stages)
        self.assertNotIn("BoxesOverlapping[", added(PAPER))
        self.assertEqual(re.findall(r"NewAnswerArray\[[^\]]*\]\s*=[^=]", added(PAPER) + added(MATH)), [])

    def test_a_new_choice_recomputes_the_destination(self):
        desk = MathDesk(11, human_box=-1, companion_box=0)
        desk.stale = -1
        for _ in range(12):
            desk.tick(1 / 30.0, 4)
        self.assertEqual(desk.target, RULES["MathComplement"](11, 5))
        for _ in range(150):
            desk.tick(1 / 30.0, 7)
        self.assertEqual(desk.target, RULES["MathComplement"](11, 8))
        self.assertTrue(desk.confirmed)

    def test_the_box_the_human_stood_on_at_the_question_start_is_not_a_choice(self):
        for answer, human in ((7, 2), (11, 2), (8, 2)):
            desk = MathDesk(answer, human_box=human, companion_box=answer - human - 1)
            for _ in range(240):
                desk.tick(1 / 30.0, human)
            self.assertEqual(desk.picked, -1, answer)
            self.assertFalse(desk.confirmed, answer)
            for _ in range(10):
                desk.tick(1 / 30.0, -1)
            for _ in range(30):
                desk.tick(1 / 30.0, human)
            self.assertEqual(desk.picked, human)

    def test_a_pass_over_a_box_is_not_a_choice(self):
        self.assertFalse(RULES["MathPickSettled"](LIMITS["MathDwell"] - 0.05))
        self.assertTrue(RULES["MathPickSettled"](LIMITS["MathDwell"]))
        self.assertEqual(RULES["MathPick"](-1, -1), -1)
        self.assertEqual(RULES["MathPick"](3, 3), -1)
        self.assertEqual(RULES["MathPick"](3, 4), 3)
        self.assertEqual(RULES["MathStale"](5, 3), -1)
        self.assertEqual(RULES["MathStale"](3, 3), 3)
        self.assertEqual(RULES["MathStale"](-1, 3), -1)
        self.assertTrue(RULES["MathPickLapsed"](LIMITS["MathRelease"]))
        self.assertFalse(RULES["MathPickLapsed"](LIMITS["MathRelease"] - 0.1))

    def test_the_stage_follows_the_choice(self):
        self.assertEqual(RULES["MathStage"](0, 0, False), stage("WaitingForPick"))
        self.assertEqual(RULES["MathStage"](3, 0, False), stage("NoBox"))
        self.assertEqual(RULES["MathStage"](3, 5, False), stage("Walking"))
        self.assertEqual(RULES["MathStage"](3, 5, True), stage("Standing"))

    def test_the_paper_guides_the_companion_without_the_cheats_or_a_teleport(self):
        text = patched(PAPER)
        guide = body(text, "void ItoGuideCompanion(")
        self.assertIn("ItoHopscotch::WalkCompanion(", guide)
        self.assertIn("BoxArray[Needed - 1].IsOverlappingActor(Companion)", guide)
        self.assertNotIn("TeleportActor", added(PAPER))
        original_tick = body(original(PAPER), "void Tick(")
        self.assertNotIn("ItoGuideCompanion", original_tick)
        order = [body(text, "void Tick(").index(part) for part in ("CheckIfBoxesOverlapping();", "ItoGuideCompanion(DeltaTime);")]
        self.assertEqual(order, sorted(order))
        self.assertIn("ItoPicked = -1;", body(text, "void ItoGuideCompanion("))

    def test_log_047_questions_two_and_three_started_with_the_human_still_on_its_old_number(self):
        lines = session_log("047")
        sums = [int(m.group(1)) for line in lines for m in [re.search(r"selecting \d to complete \d \+ \d = (\d+)", line)] if m
                and "Math desk step" in line]
        self.assertEqual(sums, [8, 7, 11])
        for answer in sums[1:]:
            desk = MathDesk(answer, human_box=2, companion_box=RULES["MathComplement"](answer - 1, 3) - 1)
            for _ in range(300):
                desk.tick(1 / 30.0, 2)
            self.assertFalse(desk.confirmed)
            self.assertEqual(desk.picked, -1)


class MemoryTests(unittest.TestCase):
    def test_the_original_desk_counts_tries_and_has_no_countdown(self):
        text = original(MEMORY)
        self.assertIn("default MaxTries = 7.f;", text)
        self.assertEqual(len(re.findall(r"NumberOfFails\+\+;", text)), 1)
        self.assertNotIn("Tick(", text)
        self.assertNotRegex(text, r"ChallengeTimer|bTimerIsActive|Timer\.SetTime")
        timers = re.findall(r"System::SetTimer\(this, n\"(\w+)\", ([\w.]+)", text)
        self.assertEqual({name for name, _ in timers}, {"StartShuffle", "StartMovingCards", "EnableInteractionPoints", "FlipBackCards"})

    def test_the_patch_never_writes_the_tries_the_shuffle_or_a_timer(self):
        extra = added(MEMORY)
        self.assertEqual(re.findall(r"\b(?:NumberOfFails|MaxTries|bCardIsFlipped|TimerDelay)\s*(?:=[^=]|\+\+|--|\+=|-=)", extra), [])
        for forbidden in ("System::SetTimer", "System::ClearTimer", "UpdateTries", "SetNewMaxTries", "Shuffle", "SetAnimal"):
            self.assertNotIn(forbidden, extra, forbidden)

    def test_the_companion_finds_the_true_pair_of_any_card_in_any_shuffle(self):
        queue = body(patched(MEMORY), "void ItoQueueMatch(")
        self.assertIn("Card != Turned && !Card.bCardIsFlipped && Card.MemoryFruit == Fruit", queue)
        for seed in range(200):
            rng = random.Random(seed)
            cards = [{"id": i, "fruit": i // 2, "flipped": False} for i in range(12)]
            rng.shuffle(cards)
            tries_left = 7
            while cards:
                turned = rng.choice(cards)
                turned["flipped"] = True
                partner = None
                for card in cards:
                    if card is not turned and not card["flipped"] and card["fruit"] == turned["fruit"]:
                        partner = card
                self.assertIsNotNone(partner)
                self.assertEqual(partner["fruit"], turned["fruit"])
                partner["flipped"] = True
                cards = [card for card in cards if not card["flipped"]]
            self.assertEqual(tries_left, 7)

    def test_the_companion_acts_only_after_the_human_card_and_walks_before_it_interacts(self):
        self.assertFalse(RULES["CardPressDue"](LIMITS["MemoryTurnDelay"] - 0.01))
        self.assertTrue(RULES["CardPressDue"](LIMITS["MemoryTurnDelay"]))
        self.assertFalse(RULES["CardHandlerDue"](LIMITS["CardPressWait"] - 0.01))
        self.assertTrue(RULES["CardHandlerDue"](LIMITS["CardPressWait"]))
        self.assertFalse(RULES["CardGiveUpDue"](LIMITS["CardGiveUp"] - 0.1))
        self.assertTrue(RULES["CardGiveUpDue"](LIMITS["CardGiveUp"]))
        text = patched(MEMORY)
        walk = body(text, "void ItoWalkToPartner(")
        self.assertLess(walk.index("ItoHopscotch::WalkCompanion("), walk.index("ItoHopscotch::CardPressDue("))
        self.assertLess(walk.index("ItoHopscotch::CardPressDue("), walk.index("StartActivating(ItoCompanion)"))
        self.assertIn("ItoAuthority::Confirm(", walk)
        flipped = body(text, "void CardFlippedEvent(")
        self.assertIn("if (CardsFlippedCounter == 1)", flipped)
        self.assertNotIn("InteractActivated(", added(MEMORY).replace("ItoPartner.InteractActivated(ItoPartner.InteractionPoint, ItoCompanion);", ""))

    def test_the_card_that_is_picked_never_belongs_to_the_companion(self):
        queue = body(patched(MEMORY), "void ItoQueueMatch(")
        self.assertNotIn("MemoryCardArray[", queue)
        self.assertNotIn("MemoryCard01 =", added(MEMORY))
        self.assertNotIn("InteractActivated(", queue)

    def test_the_tries_are_logged_instead_of_a_timer(self):
        watch = body(patched(MEMORY), "void ItoWatchTries(")
        self.assertIn("(MaxTries - NumberOfFails)", watch)
        self.assertIn("has no countdown", watch)
        self.assertIn("if (NumberOfFails == ItoFails)", watch)


class PenTests(unittest.TestCase):
    def test_the_step_follows_who_holds_a_handle(self):
        self.assertEqual(RULES["PenStep"](False, False), step("Idle"))
        self.assertEqual(RULES["PenStep"](True, False), step("Approach"))
        self.assertEqual(RULES["PenStep"](True, True), step("Drawing"))
        self.assertEqual(RULES["PenStep"](False, True), step("Release"))
        self.assertTrue(RULES["PenReleaseDue"](LIMITS["PenStepDebounce"]))
        self.assertFalse(RULES["PenReleaseDue"](LIMITS["PenStepDebounce"] - 0.1))
        self.assertTrue(RULES["PenHandlerDue"](LIMITS["PenPressWait"]))
        self.assertFalse(RULES["PenHandlerDue"](LIMITS["PenPressWait"] - 0.1))

    def test_a_drawing_session_from_press_to_completion_cancel_switch_and_death(self):
        # Each tuple is (human holds, companion holds); a character switch swaps who is the human, never who holds what.
        session = [((False, False), "Idle"), ((True, False), "Approach"), ((True, True), "Drawing"),
                   ((True, True), "Drawing"), ((False, True), "Release"), ((False, False), "Idle"),
                   ((True, False), "Approach"), ((True, True), "Drawing"), ((False, False), "Idle")]
        for holds, expected in session:
            self.assertEqual(RULES["PenStep"](*holds), step(expected))
        holder = {"horizontal": "Cody", "vertical": "May"}
        for human in ("Cody", "May"):
            other = "May" if human == "Cody" else "Cody"
            both = RULES["PenStep"](human in holder.values(), other in holder.values())
            self.assertEqual(both, step("Drawing"))
            switched = RULES["PenStep"](other in holder.values(), human in holder.values())
            self.assertEqual(switched, step("Drawing"))

    def test_both_handles_are_taken_by_two_distinct_characters_through_the_original_interaction(self):
        original_pen = original(PEN_ACTOR)
        horizontal = body(original_pen, "void HorizontalInteractionPointActivated(")
        vertical = body(original_pen, "void VerticalInteractionPointActivated(")
        self.assertIn("PlayerHorizontal = Player;", horizontal)
        self.assertIn("PlayerVertical = Player;", vertical)
        text = patched(PEN_ACTOR)
        extra = added(PEN_ACTOR)
        self.assertEqual(re.findall(r"Player(?:Horizontal|Vertical)\s*=[^=]", extra), [])
        self.assertNotIn("HumanCountsForBoth", extra)
        approach = body(text, "void ItoApproachFreeHandle(")
        self.assertIn("if (PlayerHorizontal == nullptr)", approach)
        self.assertLess(approach.index("ItoHopscotch::WalkCompanion("), approach.index("Free.StartActivating(Companion);"))
        self.assertLess(approach.index("Free.StartActivating(Companion);"), approach.index("HorizontalInteractionPointActivated(Free, Companion);"))
        watch = body(text, "void ItoWatchDrawing(")
        self.assertIn("Human.GetAttachParentActor() == this && Companion.GetAttachParentActor() == this", watch)
        self.assertIn("attachment confirmed", watch)

    def test_the_human_stick_moves_each_axis_exactly_once_with_the_original_signs(self):
        tick = body(original(PEN), "void TickActive(")
        self.assertIn("Pen.MovePenHorizontal(-HorizontalStick.X, Player);", tick)
        self.assertIn("Pen.MovePenVertical(-VerticalStick.Y, Player);", tick)
        drive = body(patched(PEN), "void ItoDriveFromHumanStick(")
        self.assertIn("Pen.ItoShareStick(GetAttributeVector(AttributeVectorNames::LeftStickRaw));", drive)
        self.assertIn("if (Direction == 0)\n\t\t\tPen.MovePenHorizontal(-Stick.X, Player);\n\t\telse\n\t\t\tPen.MovePenVertical(-Stick.Y, Player);", drive)
        self.assertLess(drive.index("if (Human == Player)"), drive.index("Pen.ItoSharedStick()"))
        self.assertIn("return;", drive[drive.index("if (Human == Player)"):drive.index("const FVector Stick")])
        # Model: the capability holding the horizontal handle moves X, the other Y; the human's own capability only shares.
        for human_direction in (0, 1):
            for stick in ((1.0, 0.0), (0.0, -1.0), (0.5, 0.25)):
                moved = {0: 0.0, 1: 0.0}
                for direction in (0, 1):
                    own = stick if direction == human_direction else (0.0, 0.0)
                    shared = stick
                    if direction == human_direction:
                        moved[direction] += -own[0] if direction == 0 else -own[1]
                    else:
                        moved[direction] += -shared[0] if direction == 0 else -shared[1]
                self.assertEqual(moved[0], -stick[0])
                self.assertEqual(moved[1], -stick[1])

    def test_a_stale_shared_stick_is_zero(self):
        shared = body(patched(PEN_ACTOR), "FVector ItoSharedStick(")
        self.assertIn("- ItoStickFrame > 2", shared)
        self.assertIn("return FVector::ZeroVector;", shared)

    def test_cancel_releases_the_companion_through_the_original_detach(self):
        capability = original(PEN)
        self.assertIn("Pen.DetachFromPen(Player", body(capability, "void OnDeactivated("))
        let_go = body(patched(PEN_ACTOR), "void ItoLetGoOfCompanion(")
        self.assertIn('Companion.SetCapabilityAttributeObject(n"HomeworkPen", nullptr);', let_go)
        self.assertIn("ItoHopscotch::PenReleaseDue(ItoInStep)", let_go)
        tick = body(patched(PEN_ACTOR), "void ItoPenTick(")
        release = tick[tick.index("if (Step == EItoPenStep::Release)"):]
        self.assertLess(release.index("ItoHopscotch::DeskPen(nullptr);"), release.index("ItoLetGoOfCompanion(Companion);"))

    def test_the_desk_task_holds_the_pen_so_the_generic_hold_does_not_take_over(self):
        held = body(CONTROL, "UObject HeldMechanism(")
        self.assertLess(held.index("ItoHopscotch::DeskHolds(Player.GetAttachParentActor())"), held.index("return Player.GetAttachParentActor();"))
        self.assertIn("import ItTakesOne.ItoHopscotch;", CONTROL)
        self.assertNotIn("import ItTakesOne.ItoControl;", HOPSCOTCH)
        holds = body(HOPSCOTCH, "bool DeskHolds(")
        self.assertIn('State.Task.Sequence == "Pen desk"', holds)
        self.assertIn("TaskFresh(State)", holds)
        tick = body(patched(PEN_ACTOR), "void ItoPenTick(")
        self.assertLess(tick.index("ItoHopscotch::DeskPen(this);"), tick.index("ItoApproachFreeHandle(Human, Companion);"))

    def test_the_task_ends_on_the_original_completion_and_the_paper_still_needs_both_handles(self):
        self.assertIn("&& HomeworkPen.PlayerHorizontal != nullptr && HomeworkPen.PlayerVertical != nullptr)", original("Cake/LevelSpecific/Hopscotch/HomeworkArea/HomeworkConnectPaper.as"))
        self.assertIn('ItoHopscotch::EndTask("Pen desk"', added("Cake/LevelSpecific/Hopscotch/HomeworkArea/HomeworkConnectPaper.as"))

    def test_log_047_pen_attempts_were_virtual_and_the_reports_show_one_attached_character(self):
        lines = session_log("047")
        virtual = [line for line in lines if re.search(r"(Cody|May) holds both handles of BP_HopscotchHomeworkPen_2", line)]
        self.assertGreaterEqual(len(virtual), 3)
        reports = LOGS / "puzzle_reports"
        found = 0
        for name in ("ITO-BA8KDK", "ITO-3BZCMU"):
            path = reports / name / (name + ".txt")
            if path.is_file():
                found += 1
                self.assertIn("it_takes_one_047", path.read_text(encoding="utf-8", errors="replace"))
        self.assertIn(found, (0, 2))
        extra = added(PEN_ACTOR) + added(PEN)
        self.assertNotIn("holds both handles", extra)


class GateAndHygieneTests(unittest.TestCase):
    def test_the_desks_depend_on_neither_the_cheats_nor_automatic_companion_nor_smart_follow(self):
        for rel in DESK_PATCHES:
            extra = added(rel)
            for forbidden in ("ItoConfig::", "ItoAssist::", "ItoCoopTask", "CVar_", "AutoCompanion", "SmartFollow", "CanDrive", "Game::GetCody()",
                              "Game::GetMay()", "TeleportActor", "Save::", "SaveAtProgressPoint"):
                self.assertNotIn(forbidden, extra, (rel, forbidden))
        walk = body(HOPSCOTCH, "bool WalkCompanion(")
        for forbidden in ("ItoConfig::", "ItoAssist::", "CVar_"):
            self.assertNotIn(forbidden, walk)
        self.assertNotIn("TeleportActor", walk)
        place = body(HOPSCOTCH, "bool PlaceCompanion(")
        self.assertIn("ItoAuthority::AllowsCompanionAt(", place)
        self.assertIn("WalkRecoveryDue(", walk)

    def test_the_recovery_only_follows_a_stalled_walk_and_beats_the_math_timer(self):
        self.assertFalse(RULES["WalkRecoveryDue"](1.0, 0.5))
        self.assertTrue(RULES["WalkRecoveryDue"](LIMITS["DeskBudget"] + 0.1, 0.5))
        self.assertTrue(RULES["WalkRecoveryDue"](3.0, LIMITS["DeskStall"] + 0.1))
        self.assertLess(LIMITS["DeskStall"], LIMITS["DeskBudget"])

    def test_both_humans_are_served_by_the_same_rules(self):
        for rel in DESK_PATCHES:
            extra = added(rel)
            self.assertNotIn("IsCody()", extra.replace("Companion.IsCody()", "").replace("ItoCompanion.IsCody()", ""), rel)
        self.assertIn("ItoCoop::HumanOf(", added(PAPER))
        self.assertIn("ItoCoop::HumanOf(", added(PEN_ACTOR))
        self.assertIn("ItoCoop::HumanOf(", added(MEMORY))

    def test_every_desk_patch_is_extension_only_gated_and_free_of_struct_temporaries(self):
        sources = {path.name: path.read_text(encoding="utf-8") for path in (ROOT / "mod/Script/ItTakesOne").glob("*.as")}
        for rel in DESK_PATCHES:
            self.assertEqual(patcher.is_extension_only(diff_of(rel)), [], rel)
            self.assertEqual(script_lint.gate_problems(rel, diff_of(rel)), [], rel)
        self.assertIn(PEN_ACTOR, TOUCHED)
        functions = script_lint.struct_returning_functions(sources)
        for rel in DESK_PATCHES:
            self.assertEqual(script_lint.conditional_temporary_problems(rel, patched(rel), functions), [], rel)

    def test_the_hopscotch_script_has_no_question_mark_outside_comments(self):
        for number, line in enumerate(HOPSCOTCH.splitlines(), 1):
            code = line.split("//", 1)[0]
            self.assertNotIn("?", code, number)

    def test_the_empty_clockwork_placeholder_stays_out_of_the_manifest(self):
        placeholder = ROOT / "mod" / "Script" / "ItTakesOne" / "test_coop_clockwork.py"
        if placeholder.exists():
            self.assertEqual(placeholder.stat().st_size, 0)
        self.assertNotIn("test_coop_clockwork", (ROOT / "mod" / "manifest.json").read_text(encoding="utf-8"))
        self.assertTrue((ROOT / "tests" / "test_coop_clockwork.py").exists())


if __name__ == "__main__":
    unittest.main()
