"""B8F4E2: Cuckoo Clock co-op audit. The clock symbol buttons are pounded at a natural pace through the original ground pound and
every press is confirmed by the manager's own progress; the courtyard clock tower gate (ITO-D36CTY, log 060) is climbed from both
shafts, the companion's walls following the human's wall slides; the lower tower elevator waits for the companion to walk in.
Models replay the original rules on the cooked level and Blueprint data; runtime is tested manually.
"""
import math
import re
import unittest

from helpers import ROOT  # noqa: F401

from test_spaced_out_sidescroller import added, body, original, patched, placed, source
from test_campaign_simplification import blueprint, effects

SYMBOLS = "Cake/LevelSpecific/Clockwork/Actors/Forest/SymbolButtonsPuzzleManager.as"
TRIGGER = "Peanuts/Triggers/BothPlayerTrigger.as"
PLAYER = "Vino/Characters/PlayerCharacter.as"
EVALUATE_POUND = "Vino/Movement/Capabilities/GroundPound/CharacterEvaluateGroundPoundCapability.as"
COURTYARD = "Nuts/Content/Maps/Clockwork/Outside/Clockwork_ClockTowerCourtyard_BP.umap"
GATE_BP = "Nuts/Content/Blueprints/LevelSpecific/Clockwork/Actors/BP_ClocktowerGate.uasset"
WALL_BP = "Nuts/Content/Blueprints/LevelSpecific/Clockwork/Actors/BP_ClockGateMechanic.uasset"
ELEVATOR_ROOM = "Nuts/Content/Maps/Clockwork/LowerTower/Clockwork_ClockTowerLower_ElevatorRoom_BP.umap"
CORRECT_ORDER = [1, 4, 5, 3, 2, 6]

# Clockwork Outside sublevels stream 50000 uu down (log 060: the courtyard elevator at level z 11900 logged at -38329).
OUTSIDE_Z = -50000
# ITO-D36CTY (log 060 #01256): world positions at the report.
HUMAN_MAY = (-483889, 10103, -35915)
COMPANION_CODY = (-483653, 10386, -37106)


def constant(text, name):
    return float(re.search(r"const float " + name + r" = (-?[\d.]+)f;", text).group(1))


def level_point(world):
    return (world[0], world[1], world[2] - OUTSIDE_Z)


def flat(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


# ---------------------------------------------------------------- clock symbol buttons

class Manager:
    """ASymbolButtonsPuzzleManager.CheckCorrectButton, as the original runs it inside the press."""

    def __init__(self):
        self.check, self.done = 0, False

    def press(self, button):
        if self.done:
            return
        if button != CORRECT_ORDER[0]:
            if CORRECT_ORDER[self.check] == button:
                self.check += 1
                self.done = self.check == len(CORRECT_ORDER)
            else:
                self.check = 0
            return
        self.check = 1
        if button != CORRECT_ORDER[self.check] and button != CORRECT_ORDER[self.check - 1]:
            self.check = 0


class SymbolAdapter:
    """ItoNoteProgress, ItoOperateButtons and ItoPoundButton on a 0.1 s timer, with the companion's walk and pound landing."""

    def __init__(self, code, walk=1.5, land=0.6, pound_lands=True):
        self.interval = constant(code, "ItoPressInterval")
        self.fallback = constant(code, "ItoPoundFallback")
        self.timeout = constant(code, "ItoPressTimeout")
        self.tick = constant(code, "ItoTick")
        self.walk, self.land, self.pound_lands = walk, land, pound_lands
        self.manager = Manager()
        self.seen, self.pace_from, self.pressed, self.pound_at, self.fallback_at = 0, -100.0, None, -1.0, -1.0
        self.arrive_at = {}
        self.confirms, self.fails, self.pounds, self.fallbacks, self.accepted = [], [], [], [], []

    def note_progress(self, t):
        if self.manager.check == self.seen:
            return
        before, self.seen = self.seen, self.manager.check
        if self.manager.check > before:
            self.pace_from = t
            self.accepted.append(t)
            if self.pressed is not None:
                self.confirms.append((t, self.manager.check))
        elif self.pressed is not None:
            self.fails.append(t)
        self.pressed = None

    def companion_press(self, button, t):
        self.manager.press(button)
        if self.manager.done:
            self.note_progress(t)

    def step(self, t):
        self.note_progress(t)
        if self.manager.done:
            return
        button = CORRECT_ORDER[self.manager.check]
        if self.pressed is not None and self.pressed != button:
            self.pressed = None
        pounding = self.pressed == button
        if t < self.arrive_at.setdefault(button, t + self.walk):
            return
        if not pounding:
            if t - self.pace_from < self.interval:
                return
            self.pressed, self.pound_at, self.fallback_at = button, t, -1.0
            self.pounds.append(t)
        if self.fallback_at < 0 and t - self.pound_at < self.fallback:
            if self.pound_lands and abs(t - self.pound_at - self.land) < self.tick / 2:
                self.companion_press(button, t)
            return
        if self.fallback_at < 0:
            self.fallback_at = t
            self.fallbacks.append(t)
            self.companion_press(button, t)
            return
        if t - self.fallback_at >= self.timeout:
            self.fails.append(t)
            self.pace_from = t
            self.pressed = None

    def run(self, until=60.0, events=()):
        events = sorted(events)
        t = 0.0
        while t < until and not self.manager.done:
            while events and events[0][0] <= t:
                events.pop(0)[1](self, t)
            self.step(round(t, 3))
            t += self.tick
        return self


class SymbolPaceTests(unittest.TestCase):
    def code(self):
        return patched(SYMBOLS)

    def test_six_presses_about_three_seconds_apart_each_confirmed(self):
        run = SymbolAdapter(self.code()).run()
        self.assertTrue(run.manager.done)
        self.assertEqual([check for _, check in run.confirms], [1, 2, 3, 4, 5, 6], "every press is confirmed, the last included")
        self.assertEqual(run.fails, [])
        gaps = [b - a for a, b in zip(run.accepted, run.pounds[1:])]
        self.assertTrue(all(run.interval - 1e-6 <= gap < run.interval + 0.2 for gap in gaps), gaps)
        self.assertEqual(run.interval, 3.0)

    def test_the_last_press_completes_without_delay(self):
        run = SymbolAdapter(self.code()).run()
        self.assertEqual(run.confirms[-1][0], run.accepted[-1])
        check = body(self.code(), "void CheckCorrectButton(")
        self.assertLess(check.index("ItoNoteProgress();"), check.index("ItoStation::EndSeparate(this"))
        self.assertLess(check.index("ItoStation::EndSeparate(this"), check.index("PuzzleDone();"))
        tick = body(self.code(), "void ItoTickSeparation(")
        self.assertLess(tick.index("ItoNoteProgress();"), tick.index("if (bPuzzleDone)"), "the final answer is read before the done gate")

    def test_the_old_capture_after_the_press_never_confirmed(self):
        # Log 060: the step was read after CheckCorrectButton had already advanced it, so CheckNumber > step never held.
        manager, confirmed = Manager(), 0
        for button in CORRECT_ORDER:
            manager.press(button)
            step = manager.check
            confirmed += manager.check > step
        self.assertEqual(confirmed, 0)
        self.assertNotIn("ItoPressedStep", self.code())

    def test_a_human_press_needs_no_interval_and_progress_survives_a_switch(self):
        def human_presses_next(adapter, t):
            adapter.manager.press(CORRECT_ORDER[adapter.manager.check])

        run = SymbolAdapter(self.code()).run(events=[(4.0, human_presses_next), (4.1, human_presses_next)])
        self.assertTrue(run.manager.done)
        self.assertEqual(len(run.pounds), 4, "the companion pounds only the four symbols the human left")
        self.assertAlmostEqual(run.accepted[1], 4.0, places=3)
        self.assertAlmostEqual(run.accepted[2], 4.1, places=3)
        self.assertNotRegex(added(SYMBOLS), r"CheckNumber\s*(=[^=]|\+\+|--)", "the mod never writes the order progress")

    def test_a_missed_pound_falls_back_to_the_button_press_path(self):
        run = SymbolAdapter(self.code(), pound_lands=False).run()
        self.assertTrue(run.manager.done)
        self.assertEqual(len(run.fallbacks), 6)
        self.assertTrue(all(f - p >= run.fallback - 1e-6 for p, f in zip(run.pounds, run.fallbacks)))
        pound = body(self.code(), "void ItoPoundButton(")
        self.assertLess(pound.index("ItoCompanionMove::MoveToward(ItoMoveOwner"), pound.index("ItoCompanionMove::Pound(ItoMoveOwner"))
        self.assertIn("if (bStart)\n\t\t\t\tItoCompanionMove::Pound(", pound, "one pound per press: a second pound would reset the order")
        self.assertIn("Button.ItoCanBePressedForCompanion() && Button.ItoPressForCompanion(Companion)", pound)

    def test_the_pound_drives_the_task_so_the_jump_is_never_a_placement(self):
        op = body(self.code(), "void ItoOperateButtons(")
        self.assertIn("Button.ActorLocation, ItoButtonArrive, true, 30, bPounding);", op)
        for gate in ("ItoConfig::IsOn(ItoConfig::AutoCompanion)", "ItoStation::Flat(Human, ItoCenter) >= ItoInside",
                     "ItoStation::Flat(Companion, ItoCenter) < ItoInside"):
            self.assertIn(gate, op)
        self.assertIn("if (!ItoSolo::IsSessionActive() || Clocks.Num() == 0)", body(self.code(), "void ItoTickSeparation("))


class GroundPoundTests(unittest.TestCase):
    def move(self):
        return source("ItoCompanionMove.as")

    def test_the_original_pound_starts_on_a_started_action_while_airborne(self):
        evaluate = original(EVALUATE_POUND)
        self.assertIn("if (!WasActionStarted(ActionNames::MovementGroundPound))", evaluate)
        self.assertIn("if (MoveComp.IsGrounded())", evaluate)

    def test_the_pulse_model(self):
        code = self.move()
        delay, hold, jump_hold = (constant(code, n) for n in ("PoundDelay", "PoundHold", "JumpHold"))
        self.assertLessEqual(delay, jump_hold, "the pound starts while the jump still rises")
        step = body(code, "void StepPound(")
        self.assertLess(step.index("if (MoveComp.IsGrounded())\n\t\t\treturn;"), step.index("EHazeActionState::Active"))
        release = body(code, "void ReleasePound(")
        self.assertIn("ActionNames::MovementGroundPound, EHazeActionState::Inactive", release)
        self.assertIn("ReleasePound();", body(code, "void OnDeactivated("))
        # A pulse: active for PoundHold, then inactive, so WasActionStarted sees exactly one start.
        timeline, active, starts = [i * 0.02 for i in range(60)], False, 0
        for t in timeline:
            wanted = delay < t <= delay + hold
            starts += wanted and not active
            active = wanted
        self.assertEqual(starts, 1)


# ---------------------------------------------------------------- courtyard clock tower gate (ITO-D36CTY)

def gate_module():
    return source("ItoClockGate.as")


class Shafts:
    def __init__(self):
        acts = placed(COURTYARD)
        self.acts = acts
        names = re.findall(r'Names\.Add\("(\w+)"\);', body(gate_module(), "TArray<FString> WallNames("))
        self.walls = [acts[name][2][2] for name in names]
        self.names = names
        code = gate_module()
        self.reach = constant(code, "ShaftReach")
        self.height = constant(code, "ShaftHeight")
        self.area = constant(code, "AreaReach")

    def center(self, side):
        a, b = self.walls[side * 2], self.walls[side * 2 + 1]
        return tuple((x + y) / 2 for x, y in zip(a, b))

    def side_of(self, point):
        for side in (0, 1):
            c = self.center(side)
            if flat(point, c) < self.reach and -300 < point[2] - c[2] < self.height:
                return side
        return -1


class GateLevelTests(unittest.TestCase):
    def test_the_module_names_the_placed_walls_the_gate_reads(self):
        s = Shafts()
        self.assertEqual(s.names, ["BP_LeftClockMechanic2", "BP_LeftClockGateMechanic", "BP_RightClockMechanic", "BP_RightClockMechanic2"])
        gate = s.acts["ClocktowerGate"][1]
        self.assertTrue(str(gate["LeftClockGate"]).endswith("BP_LeftClockMechanic2"))
        self.assertTrue(str(gate["RightClockGate"]).endswith("BP_RightClockMechanic"))
        for a, b in ((0, 1), (2, 3)):
            self.assertTrue(str(s.acts[s.names[a]][1]["LinkedClockGate"]).endswith(s.names[b]))
            self.assertTrue(str(s.acts[s.names[b]][1]["LinkedClockGate"]).endswith(s.names[a]))
        self.assertEqual({s.acts[n][0] for n in s.names}, {"BP_ClockGateMechanic_C"})
        self.assertIn('"/Game/Maps/Clockwork/Outside/Clockwork_ClockTowerCourtyard_BP"', gate_module())

    def test_the_report_shows_both_characters_in_the_same_shaft(self):
        s = Shafts()
        human, companion = level_point(HUMAN_MAY), level_point(COMPANION_CODY)
        self.assertEqual(s.side_of(human), 0, "May wall-jumps in the left shaft")
        self.assertEqual(s.side_of(companion), 0, "Smart Follow had walked Cody into the same shaft")
        station = s.center(1)
        self.assertGreater(flat(human, station), 4000.0, "the companion's station is the other shaft")
        self.assertLess(flat(s.walls[0], s.walls[1]) / 2, s.reach, "the shaft between its two walls counts as inside")
        self.assertLess(s.reach, flat(s.center(0), s.center(1)) / 2)
        gate = s.acts["ClocktowerGate"][2][2]
        self.assertLess(flat(human, gate), s.area)

    def test_the_blueprints_work_as_the_adapter_reads_them(self):
        tick = "\n".join(blueprint(GATE_BP, "ReceiveTick"))
        for side in ("Left", "Right"):
            self.assertIn(f"GreaterEqual_FloatFloat(({side}ClockGate(), SpeedMultiplier()), =0.85", tick)
            self.assertIn(f"({side}LockPos(), /Script/Engine.SceneComponent.K2_SetRelativeLocation(", tick)
            self.assertIn(f"EqualEqual_FloatFloat({side}Progress(), =1.0())", tick)
        self.assertIn("=400.0", tick)
        self.assertEqual(constant(gate_module(), "LockRise"), 400.0)
        started = "\n".join(blueprint(WALL_BP, "BndEvt__PlayerWallSlidingOnCallbackComponent_K2Node_ComponentBoundEvent_0_FPlayerStartedWallSlidingOnActorEvent__DelegateSignature"))
        self.assertIn("LinkedClockGate", started)
        self.assertIn("TargetSpeedMultiplier", started)


class GateModel:
    """BP_ClockGateMechanic and BP_ClocktowerGate: a slide sets both walls of its shaft to target speed 1, a stop returns them to 0
    after 1 s, the speed eases at rate 2, and each lock rises 0.1/s while its wall turns at 0.85 or more, else falls."""

    def __init__(self):
        self.target, self.speed, self.stop_at, self.progress = [0.0, 0.0], [0.0, 0.0], [None, None], [0.0, 0.0]

    def started(self, side):
        self.target[side], self.stop_at[side] = 1.0, None

    def stopped(self, side, t):
        self.stop_at[side] = t + 1.0

    def step(self, t, dt):
        for side in (0, 1):
            if self.stop_at[side] is not None and t >= self.stop_at[side]:
                self.target[side], self.stop_at[side] = 0.0, None
            self.speed[side] += (self.target[side] - self.speed[side]) * min(dt * 2.0, 1.0)
            delta = 0.1 * dt if self.speed[side] >= 0.85 else -0.1 * dt
            self.progress[side] = min(max(self.progress[side] + delta, 0.0), 1.0)
        return self.progress[0] == 1.0 and self.progress[1] == 1.0


def climb(human_side, mirror, human_slides=True, second_player=False, until=40.0):
    """The human wall-jumps (0.6 s on a wall, 0.4 s in the air); mirror replays the adapter's Mirror on the other shaft."""
    gate, dt, t, was = GateModel(), 0.02, 0.0, False
    while t < until:
        sliding = human_slides and (t % 1.0) < 0.6
        if sliding != was:
            for side in [human_side] + ([1 - human_side] if (mirror or second_player) else []):
                gate.started(side) if sliding else gate.stopped(side, t)
            was = sliding
        if gate.step(t, dt):
            return t
        t += dt
    return None


class GateBehaviourTests(unittest.TestCase):
    def test_one_climber_alone_never_opens_it(self):
        self.assertIsNone(climb(0, mirror=False))

    def test_the_companion_shaft_opens_it_with_the_human(self):
        coop = climb(0, mirror=False, second_player=True)
        solo = climb(1, mirror=True)
        self.assertIsNotNone(solo)
        self.assertAlmostEqual(solo, coop, delta=0.05, msg="as long as two players climbing together")

    def test_nothing_rises_before_the_human_climbs(self):
        self.assertIsNone(climb(0, mirror=True, human_slides=False))

    def test_the_mirror_follows_only_the_human_and_only_in_the_companion_shaft(self):
        code = gate_module()
        mirror = body(code, "void Mirror(")
        self.assertIn("if (State.bHumanSliding == bSpinning)", mirror)
        self.assertIn("Callback.PlayerStartedSlidingOnActor(Companion, UPrimitiveComponent::Get(Wall));", mirror)
        self.assertIn("Callback.PlayerStoppedSlidingOnActor(State.MirrorPlayer, UPrimitiveComponent::Get(State.MirrorWall), true);",
                      body(code, "void StopMirror("))
        tick = body(code, "void TickActive(")
        self.assertIn("State.bHumanSliding = bSliding && Side == State.HumanSide;", tick)
        operate = body(code, "void Operate(")
        self.assertIn("const int Side = 1 - State.HumanSide;", operate)
        self.assertIn("if (bInShaft)\n\t\t\tMirror(State, Companion, Wall);\n\t\telse\n\t\t\tStopMirror(State);", operate)

    def test_release_only_on_the_real_opening_or_when_the_step_is_abandoned(self):
        code = gate_module()
        tick = body(code, "void TickActive(")
        self.assertIn("if (Left >= ItoClockGate::FullLock && Right >= ItoClockGate::FullLock)", tick)
        opened = body(code, "void Open(")
        self.assertLess(opened.index("ItoCoopTask::Confirm(State.DrivenWall, Why);"), opened.index("ItoAssist::EndSeparation(State.Gate, Why);"))
        self.assertIn('Disengage(State, "the human left the clock tower gate");', tick)
        self.assertIn('Disengage(State, "the courtyard is not loaded");', tick)
        self.assertIn("StopCompanion(State, \"the human switched characters\");", body(code, "void OnDeactivated("))
        self.assertIn("StopMirror(State);", body(code, "void StopCompanion("))
        self.assertNotIn("ItoCoopTask::Observe", code, "a lapse would turn an observed effect into an early done")

    def test_smart_follow_and_recall_stay_out_while_engaged(self):
        code = gate_module()
        tick = body(code, "void TickActive(")
        self.assertLess(tick.index("ItoAssist::NoteSeparation(State.Gate"), tick.index("Operate(State);"))
        self.assertIn("false, ItoStation::SeparatedKind);", body(code, "void Operate("))
        self.assertIn('if (Kind == SeparatedKind && ItoAssist::SeparatedPuzzle() != Anchor)', body(source("ItoStation.as"), "FString Ended("))

    def test_either_character_and_the_manual_fallback(self):
        code = gate_module()
        self.assertNotRegex(code, r"IsMay\(|IsCody\(|GetMay\(|GetCody\(")
        self.assertIn("if (!ItoSolo::IsHuman(Player))", body(code, "EHazeNetworkActivation ShouldActivate("))
        operate = body(code, "void Operate(")
        auto = operate.index("if (ItoConfig::IsOn(ItoConfig::AutoCompanion))")
        self.assertGreater(operate.index("Mirror(State, Companion, Wall);"), operate.index("else if (State.DrivenWall != nullptr)"), operate[auto:])
        climb_code = body(code, "void Climb(")
        self.assertIn("Station, ItoClockGate::StationArrive, true, 20, bDriven);", climb_code)
        self.assertIn('"Operating Mechanism: wall-jump the " + Shaft', climb_code)

    def test_registered_and_reported(self):
        self.assertIn('AddCapability(n"ItoClockGateCapability");', patched(PLAYER))
        self.assertIn("class UItoClockGateCapability : UHazeCapability", gate_module())
        self.assertIn('Field(Id, "clock_gate", ItoClockGate::Describe());', source("ItoReport.as"))


# ---------------------------------------------------------------- lower tower elevator

def trigger_counts(name, path, human_in, companion_in, elapsed, auto=True, companion_dead=False, grace=12.0):
    """UpdateBothInside with ItoHumanCountsForBoth and ItoWaitsForWalkIn."""
    if human_in and companion_in:
        return True
    if not human_in:
        return False
    waits = "Elevator" in name and "Clockwork" in path and not companion_dead and auto
    return not waits or elapsed >= grace


class ElevatorTests(unittest.TestCase):
    def test_the_level_starts_the_elevator_on_both_inside(self):
        found = effects(ELEVATOR_ROOM, "BothPlayerTrigger_CheckBothOnElevator", "OnBothPlayersInside")
        self.assertIn(("BP_ClockElevator_2", "StartElevator"), found)
        self.assertIn(("Elevator_Clock_Door_01_2", "CloseDoors"), found)

    def test_the_companion_walks_in_before_the_human_counts_alone(self):
        code = patched(TRIGGER)
        grace = constant(code, "ItoWalkInGrace")
        name, path = "BothPlayerTrigger_CheckBothOnElevator", "/Game/Maps/Clockwork/LowerTower/Clockwork_ClockTowerLower_ElevatorRoom_BP"
        self.assertFalse(trigger_counts(name, path, True, False, 1.0, grace=grace))
        self.assertTrue(trigger_counts(name, path, True, True, 1.0, grace=grace), "the original path once the companion is in")
        self.assertTrue(trigger_counts(name, path, True, False, grace, grace=grace), "no softlock: the human alone counts after the grace")
        self.assertTrue(trigger_counts(name, path, True, False, 0.0, auto=False, grace=grace))
        self.assertTrue(trigger_counts(name, path, True, False, 0.0, companion_dead=True, grace=grace))
        self.assertTrue(trigger_counts("BothPlayerTrigger_1", "/Game/Maps/Clockwork/Outside/Clockwork_Tutorial_BP", True, False, 0.0, grace=grace))
        waits = body(code, "private bool ItoWaitsForWalkIn(")
        self.assertIn('if (!Name.ToString().Contains("Elevator") || !System::GetPathName(this).Contains("Clockwork"))', waits)
        self.assertIn("if (IsPlayerDead(Companion) || !ItoConfig::IsOn(ItoConfig::AutoCompanion))", waits)
        walk = body(code, "void ItoWalkIn(")
        self.assertIn('"Walking In: join the human in " + Name.ToString()', walk)
        self.assertIn("UpdateBothInside();", walk)
        self.assertIn('ItoCoopTask::Confirm(this, "both players are inside " + Name.ToString());', walk)

    def test_coop_is_unchanged(self):
        code = patched(TRIGGER)
        self.assertIn("const bool bShouldBoth = (IsPlayerInside[0] && IsPlayerInside[1]) || ItoHumanCountsForBoth();", code)
        counts = body(code, "private bool ItoHumanCountsForBoth(")
        self.assertIn("!ItoSolo::IsHuman(Human)", counts)


if __name__ == "__main__":
    unittest.main()
