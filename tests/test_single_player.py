"""Single-player simplification (P9D643): hub field valve pairs, the automatic pinball, the self-operating tractor beam and its laser
walls, Recall that always answers, regroup after transitions, and the log 038 / ITO-FEPL43 / ITO-Z657JZ regressions.

Level pins read the placed instances of the cooked levels; log and report pins read the real session files when present. Mirrors
follow the patched rules. Runtime is tested manually.
"""
import json
import math
import re
import unittest

from helpers import LOGS, REAL_GAME, patcher
from test_spaced_out_sidescroller import body, diff_of, original, patched, placed, source


LOG_038 = LOGS / "it_takes_one_038.log"
REPORTS = LOGS / "puzzle_reports"
PAKS = REAL_GAME / "Nuts" / "Content" / "Paks"
HUB = "Nuts/Content/Maps/PlayRoom/Spacestation/Spacestation_Hub_BP.umap"
BOWL = "Nuts/Content/Maps/PlayRoom/Spacestation/SpaceStation_Bowl_BP.umap"
SPACE = "Cake/LevelSpecific/PlayRoom/SpaceStation/"
FIELD_VALVE = SPACE + "SpaceZeroGravityFieldValve.as"
PINBALL = SPACE + "SpacePinball/SpacePinball.as"
PINBALL_CONTROL = SPACE + "SpacePinball/SpacePinballControlCapability.as"
PINBALL_SPRING = SPACE + "SpacePinball/SpacePinballControlSpringCapability.as"
TERMINAL = SPACE + "TractorBeamTerminal.as"
LASER = SPACE + "LaserWall.as"
SIZE_VALVE = SPACE + "SizeBasedValve.as"
CLOCK_VALVE = "Cake/LevelSpecific/Clockwork/ClockTown/RealLifeClockOutOfSyncValve.as"
PLAYER = "Vino/Characters/PlayerCharacter.as"


def removed(rel):
    return [line for hunk in patcher.parse(diff_of(rel)) for line in hunk.removed
            if not any(line.strip() in kept for kept in hunk.added)]


def constant(text, name):
    return float(re.search(r"const float " + name + r" = ([\d.]+)f;", text).group(1))


def log_lines():
    if not LOG_038.is_file():
        raise unittest.SkipTest("log 038 not present")
    return LOG_038.read_text(encoding="utf-8", errors="replace").splitlines()


def report(name):
    path = REPORTS / name / (name + ".json")
    if not path.is_file():
        raise unittest.SkipTest(name + " not present")
    return json.loads(path.read_text(encoding="utf-8"))["context"]


def location(level, name):
    return placed(level)[name][2][2]


def forward(level, name):
    return placed(level)[name][2][0][0]


# ---------------------------------------------------------------- hub field valves

def field_partner(valves, name):
    """ItoFindPartner: the nearest other valve at the same height (500 uu) within 6000 uu."""
    here = valves[name]
    best, best_distance = None, 6000.0
    for other, there in valves.items():
        if other == name or abs(there[2] - here[2]) > 500.0:
            continue
        distance = math.dist(here, there)
        if distance < best_distance:
            best, best_distance = other, distance
    return best


class FieldValve:
    def __init__(self, maximum=18.0 * 6):
        self.value, self.maximum, self.finished = 0.0, maximum, 0

    def follow(self, partner_value):
        self.value = min(partner_value, self.maximum)
        if self.value >= self.maximum and not self.finished:
            self.finished += 1


class FieldValveTests(unittest.TestCase):
    def valves(self):
        return {name: location(HUB, name) for name, (cls, _, _) in placed(HUB).items() if cls == "BP_SpaceZeroGravityFieldValve_C"}

    def test_the_hub_pairs_are_mutual_and_one_per_floor(self):
        valves = self.valves()
        self.assertEqual(len(valves), 4)
        pairs = {name: field_partner(valves, name) for name in valves}
        for name, partner in pairs.items():
            self.assertEqual(pairs[partner], name, "both wheels choose each other")
        self.assertEqual(pairs["BP_SpaceZeroGravityFieldValve2"], "BP_SpaceZeroGravityFieldValve_2")
        self.assertEqual(pairs["BP_SpaceZeroGravityFieldValve3"], "BP_SpaceZeroGravityFieldValve4")
        self.assertIn("Candidate.ItoFindPartner() == this", body(patched(FIELD_VALVE), "bool ItoMirrorsPartner("))

    def test_each_wheel_reports_its_own_turn_to_the_level(self):
        for name in self.valves():
            self.assertIn("OnTurnFinished", placed(HUB)[name][1], name + ": the level waits for both wheels")

    def test_opposed_wheels_share_progress_not_angle(self):
        a, b = forward(HUB, "BP_SpaceZeroGravityFieldValve2"), forward(HUB, "BP_SpaceZeroGravityFieldValve_2")
        self.assertLess(sum(x * y for x, y in zip(a, b)), -0.99, "the wheels face each other")
        for name in self.valves():
            self.assertNotIn("bClockwiseIsCorrectInput", placed(HUB)[name][1], "same correct input on both: the same progress turns each its own way")
        follow = body(patched(FIELD_VALVE), "void ItoFollowPartner(")
        self.assertIn("SyncComponent.Value = FMath::Min(ItoPartner.SyncComponent.Value, MaxValue);", follow)

    def test_the_free_wheel_follows_and_finishes_once(self):
        valve = FieldValve()
        for value in (20.0, 60.0, 108.0, 130.0, 130.0):
            valve.follow(value)
        self.assertEqual((valve.value, valve.finished), (108.0, 1))
        follow = body(patched(FIELD_VALVE), "void ItoFollowPartner(")
        self.assertLess(follow.index("bItoFinished = true;"), follow.index("OnTurnFinished.Broadcast(this);"))
        mirrors = body(patched(FIELD_VALVE), "bool ItoMirrorsPartner(")
        self.assertIn('ItoCoop::HumanCountsForBoth(this, ItoPartner.CurrentActivePlayer, "FieldValve")', mirrors)
        self.assertIn("else if (!bInteracting && SyncComponent.HasControl())", patched(FIELD_VALVE), "the original decay stays for a lone wheel")
        self.assertEqual(removed(FIELD_VALVE), [])


# ---------------------------------------------------------------- pinball

class PinballLevelTests(unittest.TestCase):
    def test_the_receiver_lies_ahead_of_the_ball_past_every_toggle_wall(self):
        ball = placed(BOWL)["BP_SpacePinball_0"]
        self.assertTrue(ball[1]["SuccessTrigger"].endswith("BlockingVolume29_2"))
        start, ahead = ball[2][2], ball[2][0][0]
        goal = location(BOWL, "BlockingVolume29_2")
        progress = lambda p: sum((p[i] - start[i]) * ahead[i] for i in range(3))
        self.assertGreater(progress(goal), 30000.0)
        walls = [name for name, (cls, _, _) in placed(BOWL).items() if cls == "BP_SpacePinballToggleableWall_C"]
        self.assertGreaterEqual(len(walls), 10)
        for name in walls:
            self.assertTrue(0.0 < progress(location(BOWL, name)) < progress(goal), name + " stands on the track")
        self.assertGreater(goal[2], start[2] - 1500.0, "the fall check never fires on the rising track")

    def test_the_steering_mirror_aims_at_the_receiver(self):
        steer = lambda lateral: max(-1.0, min(1.0, lateral / 150.0))
        self.assertEqual((steer(0.0), steer(75.0), steer(-900.0)), (0.0, 0.5, -1.0))
        self.assertIn("FMath::Clamp(ToGoal.DotProduct(ActorRightVector) / 150.f, -1.f, 1.f)", body(patched(PINBALL), "float ItoSteer("))

    def test_both_pinball_capabilities_carry_the_tag_the_forced_let_go_blocks(self):
        for rel in (PINBALL_CONTROL, PINBALL_SPRING):
            self.assertIn('default CapabilityTags.Add(n"Example");', original(rel), rel)
        self.assertIn('Player.BlockCapabilities(n"Example", State);', body(source("ItoRecall.as"), "void ForceLetGo("))

    def test_log_038_release_failure_has_a_real_exit_now(self):
        lines = [line for line in log_lines() if "#03814" in line]
        self.assertEqual(len(lines), 1)
        self.assertIn("BP_SpacePinball_0", lines[0])
        self.assertIn("no let-go hook", lines[0])
        for text in (source("ItoControl.as"), source("ItoRecall.as"), source("ItoAssist.as")):
            self.assertNotIn("no let-go hook", text)
        self.assertIn("ItoAssist::ShouldLetGo(Player)", body(patched(PINBALL_CONTROL), "EHazeNetworkDeactivation ShouldDeactivate("))
        self.assertIn("TargetPinball.ItoEject();", patched(PINBALL_CONTROL))

    def test_fepl43_and_z657jz_show_the_human_may_case(self):
        first, second = report("ITO-FEPL43"), report("ITO-Z657JZ")
        for context in (first, second):
            self.assertTrue(context["human"].startswith("May "))
            self.assertIn("BP_SpacePinball_0", context["companion"], "companion Cody sits in the parked ball")
        self.assertGreaterEqual(first["buttons"].count("LB (controller)"), 5, "repeated taps while Recall did not answer")
        self.assertIn("RT (controller)", first["buttons"])
        self.assertTrue(second["task"].startswith("Hold as keeps holding without input"), "an old Hold kept Cody in the ball")
        self.assertIn("ItoAssist::ShouldLetGo(Player)", patched(PINBALL_CONTROL))
        self.assertIn("May.GetAttachParentActor() == nullptr", body(source("ItoControl.as"), "bool GravityTakesRT("),
                      "RT at the spring launches the ball instead of flipping the boots")

    def test_the_spring_launch_needs_no_rt_from_a_human_cody(self):
        launch = body(patched(PINBALL_SPRING), "bool ItoLaunches(")
        self.assertIn("ActiveDuration > 1.2f && ItoSolo::IsCompanion(Player)", launch)
        self.assertIn("|| ItoLaunches())", patched(PINBALL_SPRING))


# ---------------------------------------------------------------- tractor beam and laser walls

class TractorBeamLevelTests(unittest.TestCase):
    def test_the_level_ranges_and_the_patch_clamps_agree(self):
        terminal = placed(BOWL)["BP_TractorBeamTerminal_2"]
        self.assertEqual(terminal[1]["PitchRange"], (0.0, 45.0))
        aim = body(patched(TERMINAL), "void ItoAim(")
        self.assertIn("SyncPitchComp.Value + TargetPitch - AxisPitch, PitchRange.X, PitchRange.Y)", aim)
        self.assertIn("FRotator::NormalizeAxis(TargetYaw - AxisYaw), YawRange.X, YawRange.Y)", aim)

    def test_only_the_beam_plate_walls_use_the_laser_wall_class(self):
        walls = sorted(name for name, (cls, _, _) in placed(BOWL).items() if cls == "BP_LaserWall_C")
        self.assertEqual(walls, ["BP_LaserWall4", "BP_LaserWall5"])
        self.assertFalse([name for name, (cls, _, _) in placed(HUB).items() if cls == "BP_LaserWall_C"])
        pad = location(BOWL, "BP_PressurePad_2")
        reach = constant(patched(LASER), "ItoPassReach")
        for wall in walls:
            self.assertLess(math.dist(pad, location(BOWL, wall)), 1000.0, wall + " guards the plate")
            self.assertGreater(math.dist(location(BOWL, "BP_TractorBeamTerminal_2"), location(BOWL, wall)), reach,
                               "the walls stay up while the human is still at the terminal")

    def test_a_human_may_needs_nobody_at_the_terminal(self):
        terminal = patched(TERMINAL)
        self.assertNotIn("CompanionFor", "\n".join(line for hunk in patcher.parse(diff_of(TERMINAL)) for line in hunk.added))
        self.assertIn("ItoStartAuto(Human, Origin);", body(terminal, "void ItoTickAuto("))
        self.assertIn("ItoSolo::GetHuman()", body(terminal, "void ItoTickAuto("))
        self.assertEqual(removed(TERMINAL), [])
        self.assertEqual(removed(LASER), [])


# ---------------------------------------------------------------- Recall and regroup against log 038

class RecallLog038Tests(unittest.TestCase):
    def recall_lines(self):
        return [line for line in log_lines() if "[Recall]" in line]

    def test_every_recall_failure_of_log_038_is_gone(self):
        lines = "\n".join(self.recall_lines())
        failures = {
            "pending: the human is not on a safe surface yet": "SafeAnchor(Human, Anchor, Which)",
            "since the request; a new press is needed": "ItoRecall::Retarget(Recall, Player)",
            "the companion keeps its automatic task": "ItoRecall::Released(Recall, Player, Held)",
            "the players are on different gravity surfaces": "const FVector Up = MeetingUp(Human);",
            "and no checkpoint of May with Inverted gravity within": "AreaCheckpoint(Human, OutTarget, OutUp)",
        }
        code = source("ItoRecall.as") + source("ItoCompanionCapability.as") + source("ItoControl.as")
        for failure, fix in failures.items():
            self.assertIn(failure, lines, "log 038 shows: " + failure)
            self.assertNotIn(failure.split(":")[-1].strip(), code, failure)
            self.assertIn(fix, code, fix)

    def test_repeated_taps_in_log_038_now_meet_one_answer(self):
        requests = [int(m.group(1)) for line in self.recall_lines() for m in [re.search(r"request (\d+) from controller pending", line)] if m]
        self.assertGreaterEqual(len(set(requests)), 10, "the player pressed again and again")
        self.assertNotIn("TaskBackoff", source("ItoRecall.as"))
        self.assertIn("State.Active = Now();", body(source("ItoRecall.as"), "void Wait("))

    def test_transitions_regroup_once_the_human_settles(self):
        companion = source("ItoCompanionCapability.as")
        for reason in ('NoteTransition("the human\'s respawn");', 'NoteTransition("a cutscene");', 'NoteTransition("a loading screen");',
                       'NoteTransition("a gravity change");', 'NoteTransition("the move to " + NewSection);', "(portal, streaming or checkpoint)"):
            self.assertIn(reason, companion)
        step = body(companion, "void StepTransition(")
        for token in ("Game::IsInLoadingScreen()", "IsPlayerDead(Human)", "Human.bIsControlledByCutscene",
                      "!HumanMove.IsGrounded()", "Here.Distance(TransitionAnchor) > TransitionDrift", "TransitionStable < TransitionSettle"):
            self.assertIn(token, step)
        self.assertIn("if (ItoRecall::IsPending() || Apart < TransitionReach)", step)
        self.assertIn('ItoRecall::Request("regroup after " + Reason, true, true);', step, "an automatic request (A8D6F3)")
        self.assertEqual((constant(companion, "TransitionSettle"), constant(companion, "TransitionReach")), (1.0, 2500.0))

    def test_recovery_never_uses_far_or_repeated_checkpoints(self):
        companion = source("ItoCompanionCapability.as")
        reached = body(companion, "bool ReachedCheckpoint(")
        self.assertIn("if (!InHumanArea(Checkpoint, Spot)", reached, "never a checkpoint of another room")
        self.assertIn("if (Apart > ItoGravity::CheckpointReach)", body(companion, "bool InHumanArea("))
        self.assertIn("ReachedCheckpoint(Human, Target, ReachedUp) && !RecoveredThereRecently(Target.Location)", body(companion, "void Recover("))
        self.assertIn("ItoAssist::Now() - LastRecoveryAt < RecoveryRepeatWindow && Spot.Distance(LastRecovery) < TransitionDrift",
                      body(companion, "bool RecoveredThereRecently("))

    def test_own_side_and_wait_no_longer_alternate(self):
        lines = [line for line in log_lines() if "mode OwnSide -> Wait" in line or "mode Wait -> OwnSide" in line]
        self.assertGreater(len(lines), 20, "log 038 alternated between the two modes")
        regroup = body(source("ItoCompanionCapability.as"), "void RegroupOnOwnSide(")
        self.assertIn("const float Stop = bWalking ? NearDistance() * StopFraction : NearDistance();", regroup)
        self.assertIn("OwnSideRetry = ItoAssist::Now() + OwnSideRetryDelay;", body(source("ItoCompanionCapability.as"), "void WalkOwnSide("))


# ---------------------------------------------------------------- shared fixes from log 038

class SharedFixTests(unittest.TestCase):
    def test_jump_inputs_are_verbose_now(self):
        self.assertGreater(sum("[Jump]" in line and "input #" in line for line in log_lines()), 300, "log 038 logged every jump")
        cheats = source("ItoCheatsCapability.as")
        for line in cheats.splitlines():
            if "\"input #\"" in line and ("received" in line or "buffered" in line or "consumed" in line):
                self.assertIn("ItoLog::Verbose(", line)

    def test_a_kept_hold_yields_to_the_puzzle_the_human_works_on(self):
        task = source("ItoCoopTask.as")
        self.assertIn('ItoAssist::IsUserTask() && ItoAssist::CurrentFamily() == "Hold" && ItoAssist::CurrentMechanism() != State.Need.Mechanism', task)
        tick = task[task.index("ItoAssist::CurrentMechanism() != State.Need.Mechanism"):]
        self.assertLess(tick.index("ItoAssist::RequestRelease();"), tick.index("ItoCoopTask::Fail("))

    def test_failure_reasons_expire(self):
        context = source("ItoContext.as")
        self.assertEqual(constant(context, "FailureShown"), 30.0)
        self.assertIn("ItoContext::ExpireAssistFailure();", source("ItoHud.as"))
        self.assertIn("ItoContext::FailureShown", body(source("ItoCoopTask.as"), "FString Failure("))
        self.assertIn("no longer needed (the human left or finished the puzzle; no effect was confirmed)", report("ITO-FEPL43")["coop_task_failure"])

    def test_a_running_valve_task_keeps_a_wider_reach(self):
        self.assertIn("const float Keep = ItoCoopTask::IsActive(this) ? 1.5f : 1.f;", patched(SIZE_VALVE))

    def test_the_clock_valve_hand_stays_where_the_human_left_it(self):
        valve = patched(CLOCK_VALVE)
        self.assertIn("if (!ItoKeepsHandStill())", body(valve, "void EndInteraction("))
        keep = body(valve, "bool ItoKeepsHandStill(")
        self.assertIn('ItoCoop::Simplifies(this, "ClockSyncValve")', keep)
        self.assertEqual(removed(CLOCK_VALVE), [])


# ---------------------------------------------------------------- co-op preservation and documentation

class PreservationTests(unittest.TestCase):
    def test_every_new_simplification_is_solo_gated(self):
        self.assertIn("ItoSolo::ShouldAdapt(Mechanism, Family)", body(source("ItoCoop.as"), "bool Simplifies("))
        for rel, token in ((LASER, 'ItoCoop::Simplifies(this, "LaserWall")'), (TERMINAL, 'ItoCoop::Simplifies(this, "TractorBeam")'),
                           (PINBALL, 'ItoCoop::Simplifies(this, "Pinball")'), (CLOCK_VALVE, 'ItoCoop::Simplifies(this, "ClockSyncValve")'),
                           (FIELD_VALVE, "ItoCoop::HumanCountsForBoth(")):
            self.assertIn(token, patched(rel), rel)


if __name__ == "__main__":
    unittest.main()
