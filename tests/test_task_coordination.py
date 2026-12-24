"""Task coordination: no re-acquired hold after a recall, let-go hooks, re-acquire backoff with strikes, preparing watchdog.

The mirror reproduces the decisions of ItoControl.KeepHolding and ItoAssist on the sequence of log 016 (a pushable piston
the Cancel action never released, re-acquired every tick); script checks pin the same rules in the AngelScript.
Neither proves compilation or in-engine behavior, which is validated manually in game.
"""
import re
import unittest

from helpers import ROOT, patcher

MOD = ROOT / "mod"
SCRIPTS = MOD / "Script" / "ItTakesOne"
ASSIST = (SCRIPTS / "ItoAssist.as").read_text(encoding="utf-8")
CONTROL = (SCRIPTS / "ItoControl.as").read_text(encoding="utf-8")
RECALL = (SCRIPTS / "ItoRecall.as").read_text(encoding="utf-8")

LET_GO_PATCHES = {
    "Cake/LevelSpecific/Shed/Vacuum/PushPistonCapability.as": "Player",
    "Cake/LevelSpecific/Shed/NailMine/LiftBlockCapability.as": "Player",
    "Vino/PushableActor/PushAlongSpline/PushAlongSplineCapability.as": "PlayerOwner",
    "Vino/PushableActor/PushAlongSplineDual/PushAlongSplineDualCapability.as": "PlayerOwner",
    "Vino/LevelSpecific/Garden/ValveTurnInteractionCapability.as": "PlayerOwner",
}


def body(text, signature):
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


def constant(text, name):
    return float(re.search(rf"const float {name} = ([\d.]+)f;", text).group(1))


class Lease:
    """Mirror of ItoAssist: one task, strikes and backoff per mechanism, preparing watchdog."""

    def __init__(self):
        self.task = None
        self.phase_start = 0.0
        self.strikes = {}
        self.backoff = (None, -100.0)
        self.now = 0.0
        self.log = []

    def acquire(self, mechanism, family, mode="auto"):
        if mode == "auto" and self.backoff[0] == mechanism and self.now < self.backoff[1]:
            self.log.append(("refused", mechanism))
            return False
        if self.task and self.task["mechanism"] != mechanism:
            return False
        self.task = {"mechanism": mechanism, "family": family, "mode": mode, "phase": "preparing"}
        self.phase_start = self.now
        self.log.append(("start", family))
        return True

    def busy(self):
        budget = constant(ASSIST, "PreparingBudget")
        if self.task and self.task["phase"] == "preparing" and self.task["mode"] == "auto" and self.now - self.phase_start > budget:
            self.force_clear("watchdog", constant(ASSIST, "BaseBackoff"))
            return False
        return self.task is not None

    def force_clear(self, why, backoff=0.0):
        if not self.task:
            return False
        if backoff > 0:
            mechanism = self.task["mechanism"]
            strike = self.strikes.get(mechanism, 0) + 1
            self.strikes[mechanism] = strike
            wait = min(backoff * (1 << min(strike - 1, 3)), constant(ASSIST, "MaxBackoff"))
            self.backoff = (mechanism, self.now + wait)
        self.log.append(("invalidated", why))
        self.task = None
        return True

    def release(self, mechanism):
        if self.task and self.task["mechanism"] == mechanism:
            self.strikes.pop(mechanism, None)
            self.task = None


class Companion:
    """Mirror of UItoControlCapability.KeepHolding on the companion."""

    def __init__(self, lease, held):
        self.lease = lease
        self.held = held
        self.kept = held
        self.kept_leased = False
        self.lost_since = -1.0
        self.let_go_requests = 0
        self.recall_pending = False

    def tick(self):
        if self.kept is None:
            return
        if self.held != self.kept:
            self.lease.release(self.kept)
            self.kept, self.kept_leased, self.lost_since = None, False, -1.0
            return
        if not self.lease.busy():
            if self.kept_leased or self.recall_pending:
                if self.lost_since < 0:
                    self.lost_since = self.lease.now
                if self.lease.now - self.lost_since < constant(CONTROL, "LetGoRetryWindow"):
                    self.let_go_requests += 1
                return
            self.kept_leased = self.lease.acquire(self.held, "Hold", "hold")
            if self.kept_leased:
                self.lease.task["phase"] = "holding"


class HoldLoopTests(unittest.TestCase):
    def test_a_hold_cleared_by_recall_is_not_taken_again_every_tick(self):
        lease = Lease()
        cody = Companion(lease, "BP_PushablePiston_2")
        cody.tick()
        self.assertEqual(lease.task["family"], "Hold")
        cody.recall_pending = True
        lease.force_clear("release", 0.0)
        for frame in range(600):
            lease.now += 1 / 60
            cody.tick()
        self.assertIsNone(lease.task)
        self.assertEqual([entry for entry in lease.log if entry[0] == "start"], [("start", "Hold")])
        self.assertGreater(cody.let_go_requests, 0)

    def test_the_hold_ends_once_the_mechanism_lets_go(self):
        lease = Lease()
        cody = Companion(lease, "BP_PushablePiston_2")
        cody.tick()
        lease.force_clear("release", 0.0)
        cody.tick()
        cody.held = None
        cody.tick()
        self.assertIsNone(cody.kept)
        self.assertIsNone(lease.task)

    def test_follow_is_free_after_the_recall(self):
        lease = Lease()
        cody = Companion(lease, "BP_PushablePiston_2")
        cody.tick()
        lease.force_clear("recall", 5.0)
        cody.tick()
        self.assertFalse(lease.busy())


class BackoffTests(unittest.TestCase):
    def test_automatic_tasks_wait_and_the_wait_grows_with_strikes(self):
        lease = Lease()
        waits = []
        for _ in range(5):
            lease.acquire("hose", "HoseAssist")
            lease.force_clear("recall", 5.0)
            waits.append(round(lease.backoff[1] - lease.now, 3))
            lease.now = lease.backoff[1] + 0.01
        self.assertEqual(waits, [5.0, 10.0, 20.0, 40.0, 40.0])

    def test_manual_requests_are_never_refused_by_the_backoff(self):
        lease = Lease()
        lease.acquire("hose", "HoseAssist")
        lease.force_clear("recall", 5.0)
        self.assertFalse(lease.acquire("hose", "HoseAssist"))
        self.assertTrue(lease.acquire("hose", "HoseManual", mode="manual"))

    def test_a_hold_on_a_backed_off_mechanism_is_still_taken(self):
        lease = Lease()
        lease.acquire("magnet", "HoseAssist")
        lease.force_clear("recall", 5.0)
        self.assertTrue(lease.acquire("magnet", "Hold", "hold"))

    def test_other_mechanisms_are_not_affected(self):
        lease = Lease()
        lease.acquire("hose", "HoseAssist")
        lease.force_clear("recall", 5.0)
        self.assertTrue(lease.acquire("valve", "Hold", "hold"))

    def test_a_clean_release_forgets_the_strikes(self):
        lease = Lease()
        lease.acquire("hose", "HoseAssist")
        lease.force_clear("recall", 5.0)
        lease.now = 6.0
        lease.acquire("hose", "HoseAssist")
        lease.release("hose")
        self.assertNotIn("hose", lease.strikes)


class WatchdogTests(unittest.TestCase):
    def test_a_task_stuck_preparing_returns_to_follow(self):
        lease = Lease()
        lease.acquire("hose", "HoseAssist")
        lease.now = constant(ASSIST, "PreparingBudget") + 1
        self.assertFalse(lease.busy())
        self.assertIn(("invalidated", "watchdog"), lease.log)

    def test_holding_and_user_tasks_have_no_budget(self):
        lease = Lease()
        lease.acquire("hose", "HoseAssist")
        lease.task["phase"] = "holding"
        lease.now = 1000.0
        self.assertTrue(lease.busy())
        other = Lease()
        other.acquire("hose", "HoseManual", mode="manual")
        other.now = 1000.0
        self.assertTrue(other.busy())


class ScriptTests(unittest.TestCase):
    def test_keep_holding_never_reacquires_a_lost_lease(self):
        keep = body(CONTROL, "void KeepHolding(")
        self.assertIn("if (bKeptLeased || ItoRecall::IsPending())", keep)
        self.assertIn("LetGoOfLostHold(Held);", keep)
        self.assertIn("bKeptLeased = ItoAssist::Acquire(", keep)

    def test_the_lost_hold_is_reported_once_with_bounded_requests(self):
        lost = body(CONTROL, "void LetGoOfLostHold(")
        self.assertIn("ItoAssist::RequestLetGo(Player);", lost)
        self.assertIn("bLostReported = true;", lost)

    def test_release_clears_without_a_strike_and_asks_to_let_go(self):
        self.assertIn('ItoAssist::ForceClear("release requested: the task did not end by itself");', body(RECALL, "bool Released("))
        self.assertNotIn("TaskBackoff", RECALL)
        self.assertIn("ItoAssist::RequestLetGo(Player);", body(RECALL, "bool LeaveInteraction("))

    def test_acquire_honours_the_backoff_except_for_manual(self):
        acquire = body(ASSIST, "bool Acquire(")
        self.assertIn("Mode == EItoAssistMode::Auto && !bGranted && Path == State.BackoffMechanism && Now() < State.BackoffUntil", acquire)
        busy = acquire[acquire.index("if (IsBusy() && State.Mechanism != Mechanism)"):]
        self.assertNotIn("bGranted", busy[:busy.index("return false;")], "Assist Puzzle never takes a busy companion")

    def test_strikes_escalate_and_are_capped(self):
        clear = body(ASSIST, "bool ForceClear(")
        self.assertIn("FMath::Min(Backoff * float(1 << FMath::Min(Strike - 1, 3)), MaxBackoff)", clear)
        self.assertIn("State.Strikes.Remove(System::GetPathName(Mechanism));", body(ASSIST, "void Release("))

    def test_watchdog_only_clears_automatic_preparing_tasks(self):
        busy = body(ASSIST, "bool IsBusy(")
        self.assertIn("State.Phase == EItoAssistPhase::Preparing && State.Mode == EItoAssistMode::Auto", busy)

    def test_let_go_is_limited_to_the_companion_and_one_second(self):
        should = body(ASSIST, "bool ShouldLetGo(")
        self.assertIn("ItoSolo::IsCompanion(Player)", should)
        self.assertIn("Now() - State.LetGoRequested < 1.f", should)


class LetGoPatchTests(unittest.TestCase):
    def test_each_hold_capability_leaves_on_the_let_go_request(self):
        for rel, field in LET_GO_PATCHES.items():
            diff = (MOD / "patches" / (rel + ".diff")).read_text(encoding="utf-8")
            self.assertEqual(patcher.is_extension_only(diff), [], rel)
            added = "\n".join(line for hunk in patcher.parse(diff) for line in hunk.added)
            self.assertIn(f"if (ItoSolo::IsCompanion({field}) && ItoAssist::ShouldLetGo({field}))", added, rel)
            self.assertIn("import ItTakesOne.ItoAssist;", added, rel)


if __name__ == "__main__":
    unittest.main()
