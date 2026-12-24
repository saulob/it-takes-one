"""Assist Puzzle: one explicit request (LB + View or the F10 menu) for the companion's part of the current puzzle.

These read the scripts as text and mirror their decisions; whether the companion reaches and operates each mechanism is
validated in game.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "mod" / "Script" / "ItTakesOne"
ASSIST = (SCRIPTS / "ItoAssist.as").read_text(encoding="utf-8")
HOSE = (SCRIPTS / "ItoHoseAssist.as").read_text(encoding="utf-8")
WEAPON = (SCRIPTS / "ItoWeaponAssist.as").read_text(encoding="utf-8")
BYPASS = (SCRIPTS / "ItoCoopBypass.as").read_text(encoding="utf-8")
CONTROL = (SCRIPTS / "ItoControl.as").read_text(encoding="utf-8")
SOLO = (SCRIPTS / "ItoSolo.as").read_text(encoding="utf-8")
POUND_DIFF = (ROOT / "mod" / "patches" / "Vino" / "Buttons" / "GroundPoundButton.as.diff").read_text(encoding="utf-8")


def body(text, signature):
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


def constant(text, name):
    return float(re.search(rf"const float {name} = ([0-9.]+)f;", text).group(1))


# ---------------------------------------------------------------- lease mirror

class Lease:
    """Mirror of ItoAssist::Acquire gating and the Assist Puzzle grant."""

    def __init__(self, auto=True):
        self.auto = auto
        self.grant = False
        self.owner = None
        self.assist_task = False
        self.backoff = None

    def acquire(self, mechanism, mode="auto"):
        granted, self.grant = self.grant, False
        if mode == "auto" and not granted and not self.auto:
            return False
        if mode == "auto" and not granted and mechanism == self.backoff:
            return False
        if self.owner is not None and self.owner != mechanism:
            return False
        self.owner, self.assist_task = mechanism, granted
        return True

    def end_automatic_if_off(self):
        if self.owner is not None and not self.assist_task and not self.auto:
            self.owner = None


class LeaseTests(unittest.TestCase):
    def test_automatic_companion_off_still_serves_the_explicit_request_once(self):
        lease = Lease(auto=False)
        self.assertFalse(lease.acquire("hose"))
        lease.grant = True
        self.assertTrue(lease.acquire("hose"))
        lease.end_automatic_if_off()
        self.assertEqual(lease.owner, "hose", "the requested task is not ended by the switch")
        lease.owner = None
        self.assertFalse(lease.acquire("hose"), "the grant is used once")

    def test_backoff_is_ignored_but_never_the_busy_check(self):
        lease = Lease()
        lease.backoff = "piston hose"
        self.assertFalse(lease.acquire("piston hose"))
        lease.grant = True
        self.assertTrue(lease.acquire("piston hose"))
        lease.grant = True
        self.assertFalse(lease.acquire("weather vane"), "a busy companion is never taken by a grant")

    def test_a_hold_the_human_left_is_never_refused_by_the_backoff(self):
        lease = Lease()
        lease.backoff = "magnet"
        self.assertFalse(lease.acquire("magnet"))
        self.assertTrue(lease.acquire("magnet", mode="hold"))

    def test_the_script_matches_the_mirror(self):
        acquire = body(ASSIST, "bool Acquire(")
        self.assertIn("const bool bGranted = State.bAssistGrant;\n\t\tState.bAssistGrant = false;", acquire)
        self.assertIn("if (Mode == EItoAssistMode::Auto && !bGranted && !ItoConfig::IsOn(ItoConfig::AutoCompanion))", acquire)
        self.assertIn("Mode == EItoAssistMode::Auto && !bGranted && Path == State.BackoffMechanism", acquire)
        self.assertIn("if (IsBusy() && State.Mechanism != Mechanism)", acquire)
        self.assertIn("State.bAssistTask = bGranted;", acquire)
        self.assertIn("&& !State.bAssistTask && !ItoConfig::IsOn(ItoConfig::AutoCompanion))", body(ASSIST, "void EndAutomaticTaskIfOff("))
        self.assertIn("ItoAssist::EndAssistAttempt();", body(HOSE, "void TickActive("), "an unused grant never reaches a later automatic task")


# ---------------------------------------------------------------- request lifecycle

class RequestTests(unittest.TestCase):
    def test_one_request_one_answer(self):
        request = body(ASSIST, "void RequestAssist(")
        for line in ("State.AssistRequest += 1;", "State.bAssistPending = true;", "State.AssistRefusals.Empty();"):
            self.assertIn(line, request)
        accept = body(ASSIST, "void AcceptAssist(")
        self.assertIn("if (State == nullptr || !State.bAssistPending)\n\t\t\treturn;", accept, "a second answer is ignored")
        self.assertIn("State.bAssistPending = false;", accept)
        self.assertIn('ItoContext::ShowToast("Companion assisting: " + Action, 3.f);', accept)
        self.assertIn("ItoContext::SetAssistResult(Family + \": \" + Action, \"\");", accept)

    def test_no_adapter_is_shown_with_its_reasons(self):
        expire = body(ASSIST, "FString ExpireAssistRequest(")
        self.assertIn("Now() - State.AssistRequested < 0.5f", expire)
        self.assertIn('Reasons = "no adapter for " + State.AssistPuzzle + "; the companion takes its part of the cooperative mechanism the human uses in the next "', expire)
        self.assertIn('ItoContext::SetAssistResult("no assistance", Reasons);', expire)
        self.assertIn('ItoContext::ShowToast("Assist Puzzle: " + ItoContext::ShortReason(Reasons), 4.f);', expire)
        self.assertIn('ItoLog::Warning("Assist", "Assist Puzzle found no compatible adapter: " + Unassisted);', body(CONTROL, "void PublishRemote("))

    def test_answers_come_in_order_of_evidence_before_the_request_expires(self):
        weak = constant(HOSE, "WeakEvidenceDelay")
        weapon = constant(WEAPON, "AssistDelay")
        self.assertLess(0.0, weak)
        self.assertLess(weak, weapon)
        self.assertLess(weapon, 0.5, "every adapter answers before the request expires")
        self.assertIn("ItoAssist::AssistAge() >= AssistDelay", body(WEAPON, "void TickActive("))
        bypass = body(BYPASS, "void TickActive(")
        self.assertLess(bypass.index("AnswerAssist();"), bypass.index("CVar_ItoCoopBypassHold"), "answered at once, whatever the bypass hold")


# ---------------------------------------------------------------- hose answers

def hose_answer(companion_task, evident, held_end, ride, busy_elsewhere=False, age=0.0, weak_delay=0.15):
    """Mirror of UItoHoseAssistCapability.AssistPuzzle: returns the action taken."""
    if evident is None and age < weak_delay:
        return "wait"
    if companion_task is not None:
        if evident is not None and evident != companion_task:
            return "end the wrong task and retry"
        return "recover"
    if evident is not None and busy_elsewhere:
        return "clear the other task and retry"
    if busy_elsewhere:
        return "refuse: busy"
    if held_end is not None:
        return "complement the held end"
    if ride is not None:
        return "aim the ride hose"
    return "nearby stage or weather vane"


def held_role(boss, shooting, human_end, blowing_end):
    """Mirror of AssistHeldHose: the companion's part when the human holds one end."""
    if boss:
        return "aim the exhaust at the boss" if human_end != blowing_end else "feed landed bombs into the intake"
    if shooting and human_end != blowing_end:
        return "aim the exhaust at the stage"
    if shooting:
        return "feed loose objects into the intake"
    if human_end == blowing_end:
        return "take the exhaust (hand-off)"
    return "refuse"


class HoseAnswerTests(unittest.TestCase):
    def test_report_rm66jp_wrong_task_on_another_hose_is_replaced(self):
        self.assertEqual(hose_answer("vane hose", "piston hose", None, "piston hose"), "end the wrong task and retry")
        self.assertEqual(hose_answer("piston hose", "piston hose", None, "piston hose"), "recover")

    def test_direct_evidence_answers_at_once_and_weak_evidence_waits(self):
        self.assertEqual(hose_answer(None, "piston hose", None, "piston hose"), "aim the ride hose")
        self.assertEqual(hose_answer(None, "launch hose", "launch hose", None), "complement the held end")
        self.assertEqual(hose_answer(None, None, None, None, age=0.0), "wait")
        self.assertEqual(hose_answer("vane hose", None, None, None, age=0.0), "wait", "a double interaction or pounded pair answers first")
        self.assertEqual(hose_answer(None, None, None, None, age=0.2), "nearby stage or weather vane")
        self.assertEqual(hose_answer(None, "boss hose", "boss hose", None, busy_elsewhere=True), "clear the other task and retry")

    def test_complementary_roles(self):
        self.assertEqual(held_role(True, True, "front", "back"), "aim the exhaust at the boss")
        self.assertEqual(held_role(True, True, "back", "back"), "feed landed bombs into the intake")
        self.assertEqual(held_role(False, True, "front", "back"), "aim the exhaust at the stage")
        self.assertEqual(held_role(False, True, "back", "back"), "feed loose objects into the intake")
        self.assertEqual(held_role(False, False, "back", "back"), "take the exhaust (hand-off)")
        self.assertEqual(held_role(False, False, "front", "back"), "refuse")

    def test_the_script_matches_the_mirror(self):
        answer = body(HOSE, "void AssistPuzzle(")
        order = [answer.index(token) for token in ("ItoPistonHold::OpenRideHose(Player)", "ItoHoseAim::HeldEnd(Player, Held, HeldBy)",
                                                   "Evident == nullptr && ItoAssist::AssistAge() < WeakEvidenceDelay", "CanCompanionHelp(Reason)",
                                                   "if (Hose != nullptr)", "ItoAssist::ForceClear(", "AssistHeldHose(Held, HeldBy);",
                                                   "StartPistonRide(Ride, true)", "AssistNearbyStage() || AssistVane()")]
        self.assertEqual(order, sorted(order))
        self.assertIn("FinishTask(\"Assist Puzzle moved the companion to \"", answer)
        self.assertEqual(answer.count("AssistRetryAt = Time::GetRealTimeSeconds() + AssistRetryDelay;"), 2)
        held = body(HOSE, "void AssistHeldHose(")
        for needle in ("StartBossShooting(Held, Boss, Blowing);", "StartFeed(Held, Free,", "UItoHoseCandidate Stage = StageCandidate(Held, true, Reason);",
                       "StartFeedIfFree(Held, Free,", "ItoAssist::RequestHandOff(Held);", "which has no part for the companion"):
            self.assertIn(needle, held)
        self.assertLess(held.index("if (Held.bBossHose)"), held.index("UVacuumShootingComponent::Get(Held)"))

    def test_a_stuck_or_lost_task_is_recovered(self):
        recover = body(HOSE, "void RecoverTask(")
        self.assertIn('FinishTask("the assist lease was lost", true);', recover)
        self.assertIn('ConvertToRide("Assist Puzzle on the piston launcher", true)', recover)
        self.assertIn("if (!bMounted && Task != EItoHoseTask::Vane && RiderOf(Hose, Exhaust) == nullptr)\n\t\t{\n\t\t\tMountCompanion();", recover)
        self.assertIn("Task = EItoHoseTask::Feed;", recover, "a boss intake hold becomes the automatic feed")
        self.assertIn("Task = EItoHoseTask::Traversal;", recover, "a held exhaust is aimed at its stage")
        self.assertIn("Plans.Empty();", recover, "a traversal is re-planned")
        self.assertIn("ItoAssist::AcceptAssist(", recover)


# ---------------------------------------------------------------- interaction answers

class InteractionAnswerTests(unittest.TestCase):
    def test_double_interactions_and_paired_buttons_are_answered_with_auto_off(self):
        answer = body(BYPASS, "void AnswerAssist(")
        self.assertIn('Cast<ADoubleInteractionActor>(GetAttributeObject(n"DoubleInteraction"))', answer)
        self.assertIn("Double.ItoJoinOnRequest(Player)", answer)
        self.assertIn("Button.ItoPressPartnerOnRequest(Player)", answer)
        self.assertIn('ItoAssist::AcceptAssist("Interaction", Mechanism, Action);', answer)
        self.assertNotIn("AutoCompanion", answer)
        request = POUND_DIFF[POUND_DIFF.index("FString ItoPressPartnerOnRequest("):]
        self.assertIn('ItoSolo::ShouldAdaptOnRequest(this, "GroundPoundButton")', request)
        self.assertNotIn("AutoCompanion", body(SOLO, "bool ShouldAdaptOnRequest("))

    def test_a_wrong_task_is_cleared_only_for_a_mechanism_the_companion_can_serve(self):
        answer = body(BYPASS, "void AnswerAssist(")
        self.assertLess(answer.index("if (Double == nullptr && Button == nullptr)"), answer.index("ItoAssist::ForceClear("))
        self.assertIn("ItoAssist::IsBusy() && ItoAssist::CurrentMechanism() != Mechanism", answer)
        pounded = body(BYPASS, "AGroundPoundButton PoundedButton(")
        self.assertIn("ItoGroundPoundPairs::PartnerPath(System::GetPathName(Button), Button.Name.ToString()).IsEmpty()", pounded,
                      "a button that works alone (the piston's red button) never clears the ride")
        self.assertIn('Context.InteractionKind != "ground pound"', pounded)
        self.assertIn("Time::GetRealTimeSeconds() - Context.InteractionTime > PoundWindow", pounded)

    def test_the_capability_runs_for_the_human_even_without_the_bypass_hold(self):
        should = body(BYPASS, "EHazeNetworkActivation ShouldActivate(")
        self.assertNotIn("CoopBypassHold", should)
        self.assertIn("if (!ItoSolo::IsHuman(Player))", should)

    def test_weapon_answers_through_its_manual_path(self):
        answer = body(WEAPON, "void AssistPuzzle(")
        self.assertIn("ItoAssist::BeginAssistAttempt();", answer)
        self.assertIn("ItoAssist::EndAssistAttempt();", answer)
        self.assertLess(answer.index("BeginAssistAttempt"), answer.index("StartManual()"))
        self.assertIn("RefuseAssist(Family, Reason);", body(ASSIST, "void RefuseManual("))
        self.assertIn("AcceptAssist(Family, Mechanism, Effect);", body(ASSIST, "void AcceptManual("))


if __name__ == "__main__":
    unittest.main()
