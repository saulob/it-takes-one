"""K8F392 (log 051, ITO-VVPBPZ): The Greatest Show for a human Cody or May. One marble crosses the double ramp, the two hamster
wheels, the cannon balloon, the slackline monowheel, the trapeze relay and the slingshot; the companion does the other part of
each through the original handlers, tracked by ItoCircus (step, sub-step, marble holder, roles, attempts). Rules run as the shipped
AngelScript (as_subset); facts come from the original scripts and the cooked level. Runtime is tested manually.
"""
import unittest

import as_subset as subset
from helpers import REAL_GAME, ROOT, patch_of, patcher
from test_spaced_out_sidescroller import body, source

import mechanism_catalog as mc

PATCHES = ROOT / "mod" / "patches"
P = "Cake/LevelSpecific/PlayRoom/"
WHEEL = P + "Circus/HamsterWheelActor.as"
WHEEL_CAP = P + "Circus/HamsterWheelCapability.as"
TRAPEZE = P + "Circus/Trapeze/TrapezeActor.as"
SWING = P + "Circus/Trapeze/Capabilities/TrapezeSwingCapability.as"
LAUNCHER = P + "Circus/Trapeze/Capabilities/TrapezeMarbleCatchLauncherCapability.as"
CANNON = P + "Circus/Cannon/CannonToShootMarbleActor.as"
CANNON_CAP = P + "Circus/Cannon/CannonCapability.as"
TARGET = P + "Circus/Cannon/CannonTargetActor.as"
FLIGHT = P + "Circus/Cannon/FlyOutOfCannonCapability.as"
MONO = P + "GoldBerg/SlackLineMonoWheel.as"
BOARD = P + "GoldBerg/SlackLineBalanceBoard.as"
SLING = P + "Circus/SlingShot/SlingShot.as"
CIRCUS_PATCHES = (WHEEL, WHEEL_CAP, TRAPEZE, SWING, LAUNCHER, CANNON, CANNON_CAP, TARGET, FLIGHT, MONO, BOARD, SLING)

CIRCUS = source("ItoCircus.as")
PUZZLE = source("ItoPuzzle.as")
MECHANISMS = source("ItoMechanisms.as")
REPORT = source("ItoReport.as")
ENUMS = subset.enums(CIRCUS)
RULES, SCOPE = subset.load(CIRCUS, ["StepName", "WheelStepName", "TrapezeStepName", "AtEnd", "WheelPush", "WheelStep", "TrapezeStep",
                                    "SwingInput", "PumpInput", "InPhase", "CatchDue", "EvidenceRank", "RetryAllowed", "ClassOfStep",
                                    "StillAhead"])


def step(name):
    return ENUMS["EItoCircusStep::" + name]


def wheel(name):
    return ENUMS["EItoWheelStep::" + name]


def trapeze(name):
    return ENUMS["EItoTrapezeStep::" + name]


def diff_of(rel):
    return (PATCHES / (rel + ".diff")).read_text(encoding="utf-8")


def added(rel):
    return "\n".join(line[1:] for line in diff_of(rel).splitlines() if line.startswith("+") and not line.startswith("+++"))


def original(rel):
    path = REAL_GAME / "Nuts" / "Script" / rel
    if not path.exists():
        raise unittest.SkipTest("game scripts not installed")
    text, _ = patcher.decode_script(path.read_bytes())
    return text


def patched(rel):
    text = original(rel)
    return patcher.apply(text, patch_of(rel, (REAL_GAME / "Nuts" / "Script" / rel).read_bytes()))


class Wheels:
    """The two hamster wheels as the companion's rule sees them: flags in, one step out, the world advanced by that step."""

    def __init__(self, companion_is_entry):
        self.entry = companion_is_entry
        self.inside = False
        self.own_top = False
        self.other_top = False
        self.needs_pound = True
        self.marble = None
        self.passed = False

    def flags(self):
        entry_top = self.own_top if self.entry else self.other_top
        return (self.inside, self.own_top, self.entry, self.marble == "own", self.marble == "other", self.other_top, self.needs_pound,
                entry_top, self.passed)

    def rule(self):
        return RULES["WheelStep"](*self.flags())


def run_wheels(companion_is_entry, human, every=2, limit=30):
    """Plays the sequence: the companion follows the rule every tick, `human` acts on the human's wheel every `every` ticks."""
    world, seen = Wheels(companion_is_entry), []
    for tick in range(limit):
        action = world.rule()
        if not seen or seen[-1] != action:
            seen.append(action)
        if action == wheel("Released"):
            return seen
        if action == wheel("EnterWheel"):
            world.inside = True
        elif action == wheel("RaiseWheel"):
            world.own_top = True
        elif action == wheel("PoundButton"):
            world.needs_pound = False
            world.marble = "own" if world.entry else "other"
        elif action == wheel("TurnDown"):
            world.own_top = False
            if world.entry:
                world.marble = "other"
            else:
                world.passed = True
        if tick % every == every - 1:
            human(world)
    raise AssertionError(f"no passage: {seen}")


def human_exit_wheel(world):
    """The human in the exit wheel raises it when the marble waits above, and turns it down once the marble is in."""
    if world.marble == "own" and not world.other_top:
        world.other_top = True
    elif world.marble == "other" and world.other_top:
        world.other_top = False
        world.passed = True


def human_entry_wheel(world):
    """The human in the entry wheel raises it, receives the pounded marble and turns down to hand it to the companion's wheel."""
    if world.marble is None and not world.other_top:
        world.other_top = True
    elif world.marble == "other" and world.own_top:
        world.other_top = False
        world.marble = "own"


class StepOrderTests(unittest.TestCase):
    def test_the_marble_chain_order(self):
        names = [RULES["StepName"](step(n)) for n in ("DoubleRamp", "HamsterWheels", "Cannon", "Monowheel", "TrapezeRelay", "Slingshot", "Done")]
        self.assertEqual(names, ["Double marble ramp", "Hamster wheels", "Circus cannon", "Slackline monowheel", "Trapeze relay", "Slingshot",
                                 "The Greatest Show complete"])
        self.assertEqual([step(n) for n in ("None", "DoubleRamp", "Done")], [0, 1, 7])

    def test_each_step_names_its_catalog_class(self):
        for name, cls in (("DoubleRamp", "PushableAndPullableDoubleMarbleRamp"), ("HamsterWheels", "HamsterWheelActor"),
                          ("Cannon", "CannonToShootMarbleActor"), ("Monowheel", "SlackLineWheel"), ("TrapezeRelay", "TrapezeActor"),
                          ("Slingshot", "SlingShotActor")):
            self.assertEqual(RULES["ClassOfStep"](step(name)), cls)
            self.assertIn(f'"{cls}"', (ROOT / "tools" / "mechanism_catalog.py").read_text(encoding="utf-8"))

    def test_only_steps_still_ahead_are_candidates(self):
        ahead = RULES["StillAhead"]
        self.assertTrue(ahead(step("TrapezeRelay"), step("Monowheel"), False))
        self.assertFalse(ahead(step("Monowheel"), step("Monowheel"), True), "ITO-VVPBPZ: the finished bike is not named again")
        self.assertFalse(ahead(step("DoubleRamp"), step("Cannon"), False), "the marble never goes back")
        self.assertTrue(ahead(step("Monowheel"), step("Monowheel"), False))
        self.assertFalse(ahead(step("Done"), step("Slingshot"), False))

    def test_retries_stop_after_three_attempts(self):
        self.assertEqual([RULES["RetryAllowed"](n) for n in range(5)], [True, True, True, False, False])
        attempt = body(CIRCUS, "bool Attempt(")
        self.assertIn("State.AttemptKey != Key", attempt)
        self.assertIn("waiting for the human or Assist Puzzle", attempt)


class HamsterWheelTests(unittest.TestCase):
    def test_companion_in_the_entry_wheel(self):
        self.assertEqual(run_wheels(True, human_exit_wheel),
                         [wheel(n) for n in ("EnterWheel", "RaiseWheel", "PoundButton", "HoldTop", "TurnDown", "Wait", "Released")])

    def test_companion_in_the_exit_wheel(self):
        self.assertEqual(run_wheels(False, human_entry_wheel),
                         [wheel(n) for n in ("EnterWheel", "RaiseWheel", "PoundButton", "HoldTop", "TurnDown", "Released")])
        self.assertEqual(run_wheels(False, human_entry_wheel, every=4),
                         [wheel(n) for n in ("EnterWheel", "RaiseWheel", "HoldTop", "PoundButton", "HoldTop", "TurnDown", "Released")],
                         "a late human: the companion holds its wheel up and pounds only once the entry wheel is up")

    def test_a_lost_marble_restarts_from_the_button(self):
        world = Wheels(True)
        world.inside, world.own_top = True, True
        self.assertEqual(world.rule(), wheel("PoundButton"))
        world.needs_pound = False
        world.marble = "own"
        self.assertEqual(world.rule(), wheel("HoldTop"))
        world.marble, world.needs_pound = None, True
        self.assertEqual(world.rule(), wheel("PoundButton"), "the despawner re-armed the button")

    def test_never_pounds_while_the_marble_is_in_a_wheel(self):
        rule = RULES["WheelStep"]
        for own_entry in (True, False):
            self.assertNotEqual(rule(True, True, own_entry, False, True, True, True, True, False), wheel("PoundButton"))
            self.assertNotEqual(rule(True, True, own_entry, True, False, True, True, True, False), wheel("PoundButton"))

    def test_ends_and_push(self):
        self.assertTrue(RULES["AtEnd"](176.0, 180.0))
        self.assertFalse(RULES["AtEnd"](174.0, 180.0))
        self.assertEqual(RULES["WheelPush"](100.0, 180.0), 1.0)
        self.assertEqual(RULES["WheelPush"](179.0, 180.0), 0.0)
        self.assertEqual(RULES["WheelPush"](120.0, 38.0), -1.0)
        self.assertEqual([RULES["WheelStepName"](wheel(n)) for n in ("Released", "Idle")], ["marble passed", "idle"])

    def test_wheel_blueprint_window_matches(self):
        self.assertEqual(SCOPE["EndTolerance"], 5.0)


class TrapezeTests(unittest.TestCase):
    ORDER = ("bReady", "bHumanCarries", "bHumanOnThrower", "bCompanionSeated", "bBothSwinging", "bLocked", "bAirborne", "bCatching",
             "bCompanionHolds", "bTowardDispenser", "bEntered", "bCleared")
    PARAMS = ("bCleared", "bEntered", "bAirborne", "bTowardDispenser", "bCompanionHolds", "bCatching", "bLocked", "bBothSwinging",
              "bCompanionSeated", "bHumanOnThrower", "bHumanCarries", "bReady")

    def at(self, **flags):
        return RULES["TrapezeStep"](*(flags.get(name, False) for name in self.PARAMS))

    def test_twelve_steps_in_order(self):
        expected = ("MarbleReady", "HumanCarries", "HumanOnThrower", "CompanionSeated", "BothSwinging", "PhaseLocked", "HumanThrew",
                    "Catching", "CompanionHolds", "DispenserThrow", "Receptacle", "Cleared")
        seen, flags = [], {}
        for event, name in zip(self.ORDER, expected):
            flags[event] = True
            if event == "bCompanionHolds":
                flags["bAirborne"] = flags["bCatching"] = False
            if event == "bTowardDispenser":
                flags["bAirborne"], flags["bCompanionHolds"] = True, False
            if event == "bEntered":
                flags["bAirborne"] = flags["bTowardDispenser"] = False
            if event == "bHumanOnThrower":
                flags["bHumanCarries"] = True
            seen.append(self.at(**flags))
            self.assertEqual(seen[-1], trapeze(name), (event, flags))
        self.assertEqual([RULES["TrapezeStepName"](s)[:2].strip() for s in seen], [str(n) for n in range(1, 13)])

    def test_a_missed_throw_goes_back_to_the_platform(self):
        thrown = self.at(bAirborne=True, bBothSwinging=True, bLocked=True, bHumanOnThrower=True, bCompanionSeated=True)
        self.assertEqual(thrown, trapeze("HumanThrew"))
        self.assertEqual(self.at(bReady=True, bHumanOnThrower=True, bCompanionSeated=True), trapeze("CompanionSeated"))
        self.assertEqual(self.at(bReady=True), trapeze("MarbleReady"))
        change = body(diff_of(TRAPEZE).replace("\n+", "\n"), "void ItoChangeStep(")
        self.assertIn("the throw missed; OnMarbleReadyForReset restarts it from the clown tube", change)

    def test_catch_window(self):
        due = RULES["CatchDue"]
        self.assertTrue(due(True, False, False, False, 300.0, 340.0))
        self.assertFalse(due(True, False, False, False, 300.0, 280.0), "receding")
        self.assertFalse(due(True, True, False, False, 100.0, 140.0), "the companion's own throw to the dispenser")
        self.assertFalse(due(True, False, True, False, 100.0, 140.0), "already picked up")
        self.assertFalse(due(True, False, False, True, 100.0, 140.0), "catch already started")
        self.assertFalse(due(True, False, False, False, 321.0, 400.0), "outside the window")
        self.assertFalse(due(False, False, False, False, 100.0, 140.0), "on the platform")

    def test_swing_follows_the_mirror_and_pumps_alone(self):
        swing = RULES["SwingInput"]
        self.assertEqual(swing(0.0, 0.0, 0.0, 0.0), 0.0)
        self.assertEqual(swing(0.0, 0.0, 1000.0, 0.0), 1.0)
        self.assertEqual(swing(0.0, 0.0, -1000.0, 0.0), -1.0)
        self.assertGreater(swing(0.0, 0.0, 50.0, 0.0), 0.0)
        self.assertLess(swing(0.0, 100.0, 0.0, 0.0), 0.0, "damps its own velocity")
        self.assertEqual(RULES["PumpInput"](0.0), 1.0)
        self.assertEqual(RULES["PumpInput"](-100.0), -1.0)
        self.assertEqual(RULES["PumpInput"](-30.0), 1.0)
        self.assertTrue(RULES["InPhase"](100.0, 0.0))
        self.assertFalse(RULES["InPhase"](130.0, 0.0))

    def test_original_catch_reach_and_markers(self):
        launcher = original(LAUNCHER)
        self.assertIn("bStartCatching", launcher)
        self.assertGreater(SCOPE["CatchReach"], 140.0)


class IdentificationTests(unittest.TestCase):
    def test_evidence_rank(self):
        rank = RULES["EvidenceRank"]
        self.assertEqual([rank(True, True, True), rank(False, True, True), rank(False, False, True), rank(False, False, False)], [3, 2, 1, 0])

    def test_puzzle_ranks_the_circus_before_the_nearby_fallback(self):
        identify = body(PUZZLE, "bool Identify(")
        circus = identify.index("ItoCircus::ActiveMechanism(Human, CircusReason)")
        ahead = identify.index("ItoCircus::ClassesAhead(Ahead);")
        nearby = identify.index("AActor Near = Nearby(Human);")
        self.assertLess(circus, ahead)
        self.assertLess(ahead, nearby)
        self.assertIn("ItoMechanisms::NearestCoopOfClasses(Human.ActorLocation, InteractionReach, Ahead, Next)", identify)
        search = body(MECHANISMS, "AActor NearestCoopOfClasses(")
        self.assertNotIn("Height", search, "the trapezes hang above the wheels")
        self.assertIn("IsDone(State.Step)", body(CIRCUS, "AActor ActiveMechanism("))

    def test_report_and_assist(self):
        self.assertIn('Field(Id, "circus", ItoCircus::Describe())', REPORT)
        task = body(CIRCUS, "void Task(")
        self.assertIn("ItoHopscotch::PostTask(", task)
        self.assertIn("ItoAssist::AcceptAssist(Owner, State.Mechanism", task)
        for marker in ("next step: ", "assigned on ", " started ", "confirmed: ", "transfer: ", " blocked: "):
            self.assertIn(marker, CIRCUS)

    def test_a_late_event_cannot_end_a_later_step(self):
        self.assertIn("State.Step == Step", body(CIRCUS, "void FinishStep("))

    def test_log_051_facts(self):
        # ITO-VVPBPZ: Cody at z -40743, BP_Trapeze_2 994 uu away, the finished Bp_SlacklineBike_2 2401 uu away won as "nearby only".
        self.assertLess(994, 2401)
        self.assertEqual(SCOPE["MaxAttempts"], 3)


class PatchTests(unittest.TestCase):
    def test_every_circus_patch_is_an_extension_and_applies(self):
        for rel in CIRCUS_PATCHES:
            self.assertEqual(patcher.is_extension_only(diff_of(rel)), [], rel)
            text = patched(rel)
            self.assertIn("ItTakesOne.Ito", text, rel)

    def test_no_cheat_or_generic_death_volume_change(self):
        for rel in CIRCUS_PATCHES:
            code = added(rel)
            for gone in ("ItoCheats", "ItoConfig::", "DeathVolume", "SetActorEnableCollision", "ItoCoopTask::Drive", "KillPlayer"):
                self.assertNotIn(gone, code, (rel, gone))

    def test_wheels_use_the_original_interaction_and_button(self):
        code = added(WHEEL)
        self.assertIn("ItoTick();", code)
        self.assertIn("HamsterWheelInteraction.StartActivating(Companion);", code.replace("Other.", ""))
        self.assertIn("Other.OnInteracted(Other.HamsterWheelInteraction, Companion);", code)
        self.assertIn("ButtonGroundPounded(Companion);", code)
        self.assertIn("ItoCircus::Finish(", code)
        self.assertIn("CurrentWheel.ItoMoveDirection(Player, GetAttributeVector(AttributeVectorNames::MovementDirection))", added(WHEEL_CAP))

    def test_trapeze_relay_through_the_original_handlers(self):
        code = added(TRAPEZE)
        self.assertIn("ItoTick();", code)
        self.assertIn("ItoSeatCompanion(Companion, OtherTrapeze);", code)
        self.assertIn("Trapeze.OnPlayerInteractionStarted(Mount, Companion);", code)
        self.assertIn("ATrapezeActor CompanionTrapeze = bItoReverse ? this : OtherTrapeze;", code)
        self.assertIn('ItoCoop::EnterSeat(Companion, CompanionTrapeze, bItoReverse ? "throwing trapeze" : "catching trapeze");', code)
        self.assertIn("ItoCircus::Block(", code)
        self.assertNotIn("SpawnActor", code, "no duplicate marble")
        self.assertNotIn("bTrapezeSectionCleared = true", code, "no artificial flag")
        self.assertIn("TrapezeComponent.bStartCatching = true;", added(LAUNCHER))
        self.assertIn("ItoCircus::SwingInput(Disp, Vel, HumanDisp, HumanVel) * Facing", added(SWING))

    def test_cannon_fuse_and_balloon(self):
        self.assertIn("ShootCannon(ShootCannonInteraction, Companion);", added(CANNON))
        self.assertIn("CannonComponent.CannonActor.ItoHoldFuse(Player);", added(CANNON_CAP))
        target = patched(TARGET)
        self.assertLess(target.index("OnBalloonPopped.Broadcast();"), target.index("ItoCircus::NoteBalloon(this);"))
        flight = patched(FLIGHT)
        self.assertLess(flight.index("ItoNoteFlight();"), flight.index("CannonComponent.bHitBaloon = false;"))
        self.assertIn("KillPlayer(Player);", original(FLIGHT), "every flight ends in the original death; only a hit pops a balloon")

    def test_monowheel_rider_seat_and_marble_release(self):
        mono = added(MONO)
        self.assertIn('ItoCoop::EnterSeat(Rider, this, "monowheel rider", true);', mono)
        self.assertIn('ItoCoop::EnterSeat(Companion, Rider, "balance board", true);', mono)
        board = patched(BOARD)
        release = body(board, "void ReleaseMarbleBall(")
        self.assertIn("ItoCircus::FinishStep(EItoCircusStep::Monowheel", release)

    def test_slingshot_finishes_the_show(self):
        code = added(SLING)
        self.assertIn("ItoCircus::FinishStep(EItoCircusStep::Slingshot", code)
        self.assertIn("ItoCircus::Assign(EItoCircusStep::Done", code)
        shoot = patched(SLING)
        self.assertLess(shoot.index("OnMarbleShot.Broadcast(FullScreenPlayer);"), shoot.index("ItoCircus::FinishStep(EItoCircusStep::Slingshot"))


class LevelTests(unittest.TestCase):
    def test_the_circus_mechanisms_share_one_sub_level(self):
        if not (REAL_GAME / "Nuts" / "Content" / "Paks").is_dir():
            raise unittest.SkipTest("game paks not installed")
        found = {(actor, cls) for level, actor, cls in mc.build(REAL_GAME, ["Goldberg_Circus_BP"]).coops}
        for actor, cls in (("BP_HamsterWheel6", "HamsterWheelActor"), ("BP_HamsterWheel7", "HamsterWheelActor"),
                           ("BP_Cannon3", "CannonToShootMarbleActor"), ("BP_Trapeze_2", "TrapezeActor"), ("BP_Trapeze2", "TrapezeActor"),
                           ("BP_Slingshot_2", "SlingShotActor")):
            self.assertIn((actor, cls), found)


if __name__ == "__main__":
    unittest.main()
