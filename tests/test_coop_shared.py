"""Shared cooperative families: the ItoCoop gate and seat registry, the rail pump cart, sticky pressure plates for the solo
human, the companion's button mash, the default adaptation scope, reports of unsupported mechanisms and the event budget.
Python mirrors reproduce the original rules with the solo change; patch pins check gates, original paths and extension-only
diffs. Engine behaviour is tested manually in game.
"""
import json
import re
import unittest

from helpers import REAL_GAME, ROOT, patch_of, patcher
import script_lint

MOD = ROOT / "mod" / "Script" / "ItTakesOne"
PATCHES = ROOT / "mod" / "patches"
CART = "Cake/LevelSpecific/PlayRoom/GoldBerg/RailCart/RailPumpCart.as"
PUMP = "Cake/LevelSpecific/PlayRoom/GoldBerg/RailCart/Capabilities/Pump/RailPumpCartPumpCapability.as"
LEAVE = "Cake/LevelSpecific/PlayRoom/GoldBerg/RailCart/User/RailPumpCartUserLeaveCapability.as"
PLATE = "Vino/PressurePlate/PressurePlate.as"
MASH = "Peanuts/ButtonMash/ButtonMashComponent.as"


def source(name):
    return (MOD / name).read_text(encoding="utf-8")


def diff_of(rel):
    return (PATCHES / (rel + ".diff")).read_text(encoding="utf-8")


def added(rel):
    return "\n".join(line for hunk in patcher.parse(diff_of(rel)) for line in hunk.added)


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


FUNCTION = re.compile(r"(?m)^[ \t]*(?:[\w:<>,]+[ \t]+)+?(\w+)[ \t]*\(([^()]*)\)[ \t\w]*\n?[ \t]*\{")
NOT_FUNCTIONS = {"if", "for", "while", "switch", "return", "else", "catch"}


def assigned_value_parameters(text, added_lines):
    """Added lines that assign to a by-value parameter of their function (build_028: "Expression is not an l-value")."""
    found = []
    for match in FUNCTION.finditer(text):
        if match.group(1) in NOT_FUNCTIONS:
            continue
        open_at = text.index("{", match.end() - 1)
        function = body(text[open_at:], "{")
        names = [part.split("=")[0].split()[-1] for part in match.group(2).split(",") if part.strip() and "&" not in part]
        for name in names:
            assignment = re.compile(rf"(?<![\w.]){name}\s*[-+*/]?=(?!=)")
            declaration = re.compile(rf"\b[\w<>]+\s+{name}\s*=")
            for line in function.splitlines():
                if line.strip() in added_lines and assignment.search(line) and not declaration.search(line):
                    found.append(f"{match.group(1)}({name}): {line.strip()}")
    return found


class CoopGateTests(unittest.TestCase):
    def test_companion_needs_the_solo_human_the_adaptation_and_auto_companion_for_actions(self):
        gate = body(source("ItoCoop.as"), "AHazePlayerCharacter CompanionFor(")
        self.assertIn("!ItoSolo::IsHuman(Player) || !ItoSolo::ShouldAdapt(Mechanism, Family)", gate)
        self.assertIn("bActs && !ItoConfig::IsOn(ItoConfig::AutoCompanion)", gate)
        self.assertIn("ItoAssist::ReportMechanism(Mechanism, Family, Family, Note);", gate)

    def test_assist_puzzle_opens_a_window_for_companion_actions_with_auto_companion_off(self):
        gate = body(source("ItoCoop.as"), "AHazePlayerCharacter CompanionFor(")
        self.assertIn("if (bRequested && !ItoAssist::IsAssistWindowOpen())\n\t\t\treturn nullptr;", gate)
        self.assertIn("if (bRequested)\n\t\t\tItoAssist::AcceptAssist(Family, Mechanism, Note);", gate)
        assist = source("ItoAssist.as")
        self.assertIn("State.AssistWindowUntil = Now() + AssistWindow;", body(assist, "void RequestAssist("))
        self.assertIn("const float AssistWindow = 10.f;", assist)

    def test_rule_changes_need_no_companion_action(self):
        rule = body(source("ItoCoop.as"), "bool HumanCountsForBoth(")
        self.assertIn("!ItoSolo::IsHuman(Player) || !ItoSolo::ShouldAdapt(Mechanism, Family)", rule)
        self.assertNotIn("AutoCompanion", rule)

    def test_interactions_noted_once_per_pause(self):
        note = body(source("ItoCoop.as"), "void NoteHumanAction(")
        self.assertIn("State.LastNoted == Mechanism && Now - State.LastNotedTime < 5.f", note)

    def test_lint_knows_the_gate(self):
        lint = (ROOT / "tools" / "script_lint.py").read_text(encoding="utf-8")
        for needle in ('"ItoCoop::": "ItTakesOne.ItoCoop"', '"ItoCoop::CompanionFor"', '"ItoCoop::CompanionPartFor"', '"ItoCoop::HumanCountsForBoth"', '"ItoCoop::HumanOf"'):
            self.assertIn(needle, lint)

    def test_every_level_is_adapted_by_default(self):
        defaults = json.loads((ROOT / "config" / "profiles.json").read_text(encoding="utf-8"))["defaults"]["settings"]
        self.assertEqual(defaults["scope"], 1)


class SeatTests(unittest.TestCase):
    def test_seats_reach_the_vehicle_rules(self):
        seat = body(source("ItoVehicles.as"), "FString Seat(")
        self.assertTrue(seat.rstrip("}\n\t ").endswith("return ItoCoop::SeatOf(Player, OutVehicle);"))

    def test_attached_seats_end_when_the_character_leaves_the_vehicle(self):
        seat = body(source("ItoCoop.as"), "FString SeatOf(")
        self.assertIn("if (bAttached && Player.GetAttachParentActor() != Vehicle)\n\t\t\treturn \"\";", seat)


def cart_speed_gain(front_rate, back_rate, solo_human=None):
    """Mirror of URailPumpCartPumpCapability: the product of both seats, or the human's rate for both seats in solo."""
    if solo_human == "front":
        return front_rate * front_rate
    if solo_human == "back":
        return back_rate * back_rate
    return front_rate * back_rate


class PumpCartTests(unittest.TestCase):
    def test_human_pumping_alone_moves_the_cart_like_two_players_pumping_alike(self):
        self.assertEqual(cart_speed_gain(0.8, 0.0), 0.0)
        self.assertAlmostEqual(cart_speed_gain(0.8, 0.0, "front"), cart_speed_gain(0.8, 0.8))
        self.assertAlmostEqual(cart_speed_gain(0.0, 0.5, "back"), cart_speed_gain(0.5, 0.5))
        self.assertEqual(cart_speed_gain(0.0, 0.9, "front"), 0.0, "the companion never pumps for an idle human")

    def test_companion_takes_the_other_exclusive_seat_through_the_forced_boarding(self):
        text = hunk_text(CART)
        self.assertIn("StartUsingRailPumpCart(Player, this, true, false);\n\t\tItoSeatCompanion(Player, true);", text)
        self.assertIn("StartUsingRailPumpCart(Player, this, false, false);\n\t\tItoSeatCompanion(Player, false);", text)
        seat = body(text, "private void ItoSeatCompanion(")
        self.assertIn('ItoCoop::CompanionPartFor(this, Player, "RailPumpCart"', seat)
        self.assertIn("(bHumanFront ? BackPlayer : FrontPlayer) != nullptr", seat)
        self.assertIn("StartUsingRailPumpCart(Companion, this, !bHumanFront, true);", seat)
        self.assertIn('ItoCoop::EnterSeat(Companion, this, "pump cart crew", true);', seat)

    def test_rate_rule_keeps_the_original_product(self):
        text = hunk_text(PUMP)
        self.assertIn("PumpCart.CombinedPumpRate = PumpCart.FrontPumpRate * PumpCart.BackPumpRate;\n\t\t\tItoPumpForBoth();", text)
        rule = body(text, "void ItoPumpForBoth(")
        self.assertIn('ItoCoop::HumanOf(PumpCart, "RailPumpCart")', rule)
        self.assertIn("PumpCart.CombinedPumpRate = HumanRate * HumanRate;", rule)

    def test_companion_leaves_with_the_human(self):
        text = hunk_text(LEAVE)
        self.assertIn("StopUsingRailPumpCart(Player);\n\t\tItoLeaveWithHuman(LeftCart);", text)
        leave = body(text, "private void ItoLeaveWithHuman(")
        self.assertIn("CompanionUser.CurrentCart == LeftCart", leave)
        self.assertIn("StopUsingRailPumpCart(Companion);", leave)

    def test_patches_only_extend(self):
        for rel in (CART, PUMP, LEAVE, PLATE, MASH):
            self.assertEqual(patcher.is_extension_only(diff_of(rel)), [], rel)
        for forbidden in ("bBoosting", "UnlockCart", "AreBothPlayersOnCart() {"):
            self.assertNotIn(forbidden, added(CART) + added(PUMP) + added(LEAVE))


class Plate:
    """Mirror of APressurePlate.NetSetActorOnPlate with the solo latch."""

    def __init__(self, solo, sticky=False, core=False):
        self.core = core
        self.solo, self.sticky, self.on, self.active, self.latched = solo, sticky, set(), False, False

    def enter(self, actor):
        if not self.on:
            self.active = True
        self.latched = False
        self.on.add(actor)

    def leave(self, actor, human="May"):
        self.on.discard(actor)
        if not self.on and self.core and self.solo and not self.sticky and actor == human:
            self.latched = True
            return
        if not self.on and not self.sticky:
            self.active = False

    def human_far(self):
        if self.latched:
            self.latched = False
            if not self.on:
                self.active = False


class PressurePlateTests(unittest.TestCase):
    def test_no_latch_outside_cores_or_after_reentry(self):
        for human in ("May", "Cody"):
            for core in (True, False):
                plate = Plate(True, core=core)
                plate.enter(human)
                plate.leave(human, human)
                self.assertEqual(plate.latched, core)
                self.assertEqual(plate.active, core)
                plate.enter("crate")
                plate.human_far()
                self.assertTrue(plate.active)
                plate.leave("crate", human)
                self.assertFalse(plate.active)

    def test_human_press_stays_until_it_walks_away(self):
        solo, coop = Plate(True, core=True), Plate(False, core=True)
        for plate in (solo, coop):
            plate.enter("May")
            plate.leave("May")
        self.assertTrue(solo.active)
        self.assertFalse(coop.active)
        solo.human_far()
        self.assertFalse(solo.active)

    def test_patch(self):
        text = hunk_text(PLATE)
        self.assertIn("ActorsOnPlate.Remove(ImpactingActor);\n\t\t\tif (ActorsOnPlate.Num() == 0 && ItoLatchForHuman(ImpactingActor))\n\t\t\t\treturn;", text)
        latch = body(text, "bool ItoLatchForHuman(")
        self.assertIn('bSticky || !ItoCoop::HumanCountsForBoth(this, Cast<AHazePlayerCharacter>(LeavingActor), "PressurePlateLatch")', latch)
        release = body(text, "void ItoCheckLatch(")
        self.assertIn("Human.ActorLocation.Distance(ActorLocation) < ItoLatchReach", release)
        self.assertIn("MovePlateTimeLike.Reverse();", release)
        self.assertIn("NetSetPlateActive(false);", release)
        self.assertNotIn("Broadcast", added(PLATE))


class MashTests(unittest.TestCase):
    def test_companion_mash_follows_the_human_or_mashes_steadily(self):
        text = hunk_text(MASH)
        self.assertIn("CurrentButtonMash.MashRateControlSide = FMath::Lerp(PrevRate, CurRate, MashTimer / TimingWindow);\n\t\tItoMashForCompanion();", text)
        rule = body(text, "void ItoMashForCompanion(")
        self.assertIn("if (!ItoSolo::IsCompanion(Companion) || ItoAttic::PressesItself())\n\t\t\treturn;", rule, "at a DJ station the companion presses the button itself")
        self.assertIn('ItoCoop::CompanionPartFor(CurrentButtonMash, Human, "ButtonMash"', rule)
        self.assertIn("bHumanMashing ? HumanMash.CurrentButtonMash.MashRateControlSide : ItoSteadyMashRate", rule)

    def test_human_mash_untouched(self):
        rule = body(hunk_text(MASH), "void ItoMashForCompanion(")
        self.assertLess(rule.index("IsCompanion(Companion)"), rule.index("MashRateControlSide ="))


class CompanionFallTests(unittest.TestCase):
    def test_a_task_never_keeps_the_companion_falling(self):
        companion = source("ItoCompanionCapability.as")
        tick = companion[companion.index("const bool bBusy = ItoAssist::IsBusy();"):]
        self.assertLess(tick.index("if (bBusy && FallingDuringTask(Human))\n\t\t\treturn;"), tick.index("if (bBusy || !CanReposition(Human))"))
        fall = body(companion, "bool FallingDuringTask(")
        self.assertIn("Player.GetAttachParentActor() != nullptr || ItoVehicles::IsSeated(Player)", fall, "held mechanisms and seats are not falls")
        self.assertIn("const float Below = Above(Human.ActorLocation, Player.ActorLocation);", fall, "below along the companion's own gravity")
        self.assertIn("Below <= FallBelowHuman || Movement.Velocity.DotProduct(Player.MovementWorldUp) >= 0.f", fall)
        self.assertNotIn(".Z", fall, "no fixed Z up")
        self.assertIn("ItoAssist::ForceClear(", fall)

    def test_a_companion_at_rest_is_not_airborne(self):
        state = body(source("ItoCompanionCapability.as"), "FString InvalidPhysicalState(")
        self.assertIn("if (Movement.IsGrounded() || Movement.Velocity.SizeSquared() < 1.f)", state, "log 029: velocity 0, airborne warnings every 2 s")


class ReportTests(unittest.TestCase):
    def test_unsupported_mechanisms_near_the_human_are_reported(self):
        report = source("ItoReport.as")
        self.assertIn('Field(Id, "coop_mechanism", Cooperative[Index]);', report)
        self.assertIn('Field(Id, "unsupported_mechanisms"', report)
        assist = source("ItoAssist.as")
        self.assertIn('State.ReportedAdapters.Add(Adapter == "none" ? "none: " + Family + ", " + Note : Family + ": " + Note);', assist)
        puzzle = source("ItoPuzzle.as")
        self.assertIn("const FString Reported = ItoAssist::ReportedAdapter(Mechanism);", puzzle)
        self.assertIn("if (Reported.IsEmpty() && ItoMechanisms::CoopOf(Mechanism, Coop))\n\t\t\treturn Coop.Adaptation;\n\t\treturn Reported;", puzzle)

    def test_event_budget_covers_long_sessions(self):
        log = source("ItoLog.as")
        self.assertIn("int MaxEvents = 8000;", log)
        self.assertIn("int ReportReserve = 2000;", log)


class TierTests(unittest.TestCase):
    def test_shared_components_run_outside_the_scope(self):
        tiers = body(source("ItoSolo.as"), "EItoAdapterTier TierOf(")
        for name in ("ButtonMash", "PressurePlateLatch", "DoublePull", "WindWalkCompanion", "AnglerFishCompanion"):
            self.assertRegex(tiers, rf'"{name}"[^;]*\n\s*return EItoAdapterTier::Generic;', name)

class LintTests(unittest.TestCase):
    def test_an_original_imbalance_is_not_blamed_on_the_patch(self):
        original = "class A\n{\n\tUPROPERTY(meta = (EditConditionHides)))\n\tbool bX = false;\n}\n"
        patched = original.replace("class A\n", "import X;\nclass A\n")
        self.assertEqual(script_lint.new_balance_problems("A.as", patched, original), [])
        self.assertTrue(script_lint.new_balance_problems("A.as", patched + ")\n", original))
        self.assertTrue(script_lint.new_balance_problems("A.as", patched, None))

class ValueParameterTests(unittest.TestCase):
    def test_the_scan_finds_the_build_028_pattern(self):
        text = ("class A\n{\n\tbool ApplyDamage(int DamageAmount, AHazePlayerCharacter P, bool& bOut) override\n\t{\n"
                "\t\tif (P != nullptr)\n\t\t\tDamageAmount = Scale(DamageAmount);\n\t\tbOut = true;\n"
                "\t\tconst int ItoDamageAmount = DamageAmount;\n\t\treturn DamageAmount == 1;\n\t}\n}\n")
        lines = {line.strip() for line in text.splitlines()}
        self.assertEqual(assigned_value_parameters(text, lines), ["ApplyDamage(DamageAmount): DamageAmount = Scale(DamageAmount);"])

    @unittest.skipUnless((REAL_GAME / "Nuts" / "Script").is_dir(), "game scripts not installed")
    def test_no_patch_assigns_a_value_parameter(self):
        for diff_path in sorted(PATCHES.rglob("*.diff")):
            rel = diff_path.relative_to(PATCHES).as_posix()[:-len(".diff")]
            data = (REAL_GAME / "Nuts" / "Script" / rel).read_bytes()
            original, _ = patcher.decode_script(data)
            diff = patch_of(rel, data)
            added_lines = {line.strip() for hunk in patcher.parse(diff) for line in hunk.added}
            self.assertEqual(assigned_value_parameters(patcher.apply(original, diff), added_lines), [], rel)


if __name__ == "__main__":
    unittest.main()
