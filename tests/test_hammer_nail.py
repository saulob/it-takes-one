"""Hammer and nail mechanisms of The Shed in solo: the catalog rows read from the cooked levels, the virtual nail that holds a
mechanism at the peak of its original motion, its release, Assist Puzzle on the catalog, the Toolbox boss hits, and the HUD,
report and section context. Python mirrors check the decisions on the real level data; script pins check that the mod acts
only through the mechanisms' own Pierced, Unpierced and Hammered events. Engine behavior is validated manually in game.
"""
import math
import re
import unittest

from helpers import REAL_GAME, ROOT
import mechanism_catalog as mc

SCRIPTS = ROOT / "mod" / "Script" / "ItTakesOne"
HAMMER_NAIL = (SCRIPTS / "ItoHammerNail.as").read_text(encoding="utf-8")
WEAPON = (SCRIPTS / "ItoWeaponAssist.as").read_text(encoding="utf-8")
MECHANISMS = (SCRIPTS / "ItoMechanisms.as").read_text(encoding="utf-8")
SOLO = (SCRIPTS / "ItoSolo.as").read_text(encoding="utf-8")
PUZZLE = (SCRIPTS / "ItoPuzzle.as").read_text(encoding="utf-8")
HUD = (SCRIPTS / "ItoHud.as").read_text(encoding="utf-8")
REPORT = (SCRIPTS / "ItoReport.as").read_text(encoding="utf-8")
CONTEXT = (SCRIPTS / "ItoContext.as").read_text(encoding="utf-8")
PAKS = REAL_GAME / "Nuts" / "Content" / "Paks"
LEVELS = ["Shed/Main/Main_Hammernails_BP.umap", "Shed/Main/Main_Bossfight_BP.umap"]
# Main sublevels are streamed 50000 uu above their own origin; X and Y are unchanged.
SUBLEVEL_Z = 50000.0


def body(text, signature):
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


def constant(name, text=HAMMER_NAIL):
    return float(re.search(rf"const float {name} = ([\d.]+)f;", text).group(1))


def curve(keys, t):
    """Linear reading of a float curve; the cooked keys are cubic, which only smooths between the same values."""
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
        if t <= t1:
            return v0 + (v1 - v0) * (t - t0) / (t1 - t0)
    return keys[-1][1]


# Curve_MainHammerElevator and Curve_Puzzle1ShedMain keys, read from the cooked curve assets.
ELEVATOR_CURVE = [(0.0, 0.0), (0.39, 0.8), (1.0, 1.0), (1.94, 0.935), (2.4, 0.775), (3.79, 0.0), (4.0, 0.0)]
SWING_CURVE = [(0.0, 0.0), (0.5, 1.0), (0.56, 1.0), (2.0, 0.926), (3.758, 0.0), (4.0, 0.0)]
SWING_RATE = 0.8
# Timeline events of BP_MinePuzzle1Swing that enable and disable its auto-aim targets, in timeline seconds.
SWING_WINDOW = (0.328, 1.502)


class Lift:
    """Mirror of ItoHammerNail::UpdateLift before the hold: peak of the deviation from rest, then the auto-aim gate."""

    def __init__(self):
        self.peak, self.held_at, self.held_value = 0.0, None, None

    def tick(self, now, deviation, window_open=True):
        if self.held_at is not None:
            return
        if deviation < constant("MinDeviation"):
            self.peak = 0.0
            return
        if deviation > self.peak:
            self.peak = deviation
            return
        if deviation > self.peak - max(3.0, self.peak * constant("PeakDrop")) or not window_open:
            return
        self.held_at, self.held_value = now, deviation


def run_lift(sample, seconds=4.5, dt=1 / 60):
    lift, t = Lift(), 0.0
    while t < seconds and lift.held_at is None:
        lift.tick(t, *sample(t))
        t += dt
    return lift


class LiftCycle:
    """Mirror of ItoHammerNail::UpdateLift after the fixed release rule: a released lift descending is never a new peak."""

    def __init__(self):
        self.peak, self.last, self.rising, self.released = 0.0, 0.0, False, False
        self.held_at, self.held_value = None, None

    def tick(self, now, deviation, window_open=True):
        if self.held_at is not None:
            return
        if deviation > self.last + 1.0:
            self.rising = True
        elif deviation < self.last - 1.0:
            self.rising = False
        self.last = deviation
        if self.released:
            rearm = self.peak * 0.8 if self.peak > 0 else constant("MinDeviation")
            if deviation >= rearm and not self.rising:
                return
            self.released = False
            if not self.rising:
                return
        if deviation < constant("MinDeviation"):
            self.rising = False
            return
        if self.rising:
            self.peak = max(self.peak, deviation)
            return
        if self.peak <= 0 or deviation > self.peak - max(3.0, self.peak * constant("PeakDrop")) or not window_open:
            return
        self.held_at, self.held_value = now, self.peak

    def release(self):
        self.held_at, self.held_value = None, None
        self.released, self.rising = True, False
        self.last = self.peak


class Release:
    """Mirror of the release rule of a held ride (UpdateLift's held branch and StillNeeded)."""

    def __init__(self):
        self.away, self.released = 0.0, None

    def tick(self, dt, distance, grounded, horizontal, below):
        far = distance > constant("FarDistance")
        needed = not far and not (grounded and horizontal < constant("RideLeaveRadius") and below > constant("RideLeaveDepth"))
        self.away = 0.0 if needed else self.away + dt
        if self.away >= (constant("FarTime") if far else constant("RideLeaveTime")):
            self.released = "far" if far else "below"


@unittest.skipUnless(PAKS.is_dir(), "game not installed")
class CatalogFromTheRealLevels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        catalog = mc.build(REAL_GAME, LEVELS)
        cls.rows = {w.actor: w for w in catalog.weapons}
        cls.problems = catalog.problems

    def test_every_hammer_and_nail_family_of_the_section_is_catalogued(self):
        self.assertEqual(self.problems, [])
        families = {w.family for w in self.rows.values()}
        self.assertEqual(families, {"HammerHold", "NailHold", "NailSwitch", "NailStop", "HammerLever", "HammerBoost", "Boss"})
        self.assertGreaterEqual(len(self.rows), 29)

    def test_report_6vv4qp_lifts_keep_their_own_heights(self):
        tall, short = self.rows["BP_Bellows5_1"], self.rows["BP_Bellows_36"]
        for row in (tall, short):
            self.assertEqual((row.cls, row.family, row.role, row.moving), ("BP_MainHubElevator_C", "HammerHold", "Ride", "StaticMesh"))
        self.assertEqual(tall.useful, "curve peak at +1340 uu above rest")
        self.assertEqual(short.useful, "curve peak at +750 uu above rest")

    def test_report_g6trc7_swivel_plank_and_its_nail_window(self):
        swing = self.rows["BP_MinePuzzle1Swing_0"]
        self.assertEqual((swing.family, swing.role, swing.moving), ("HammerHold", "Bridge", "StaticMesh"))
        self.assertIn("nail window", swing.useful)

    def test_switches_levers_and_bridges_name_what_they_drive(self):
        self.assertEqual(self.rows["BP_NailWallSwitcheroo15"].links, "BP_Sinker11")
        self.assertEqual(self.rows["BP_BridgeLever_2"].links, "BP_FallingBridge_2")
        self.assertEqual(self.rows["BP_BridgeLever2"].links, "BP_FallingBridge2")
        self.assertEqual(self.rows["BP_ToolBoxBridge2"].moving, "RotationRoot")
        self.assertEqual(self.rows["BP_BlockDoorway_2"].moving, "Elevator")
        self.assertEqual(self.rows["BP_MachineElevator2"].family, "NailStop")
        self.assertEqual(self.rows["BP_ToolBoxBossHead_2"].family, "Boss")

    def test_assist_puzzle_finds_a_mechanism_at_both_report_locations(self):
        """Log 025 refused every LB+View here: the weapon adapter only looked through the camera."""
        reach = constant("AssistReach")
        for world, expected in (((-9267.0, -3813.0, 50020.0), {"BP_MinePuzzle1Swing_0"}),
                                ((-7614.0, -7673.0, 50490.0), {"BP_Bellows5_1", "BP_Bellows_36"})):
            human = (world[0], world[1], world[2] - SUBLEVEL_Z)
            near = {name for name, row in self.rows.items() if "Hammernails" in row.level and math.dist(human, row.location) < reach}
            self.assertTrue(expected <= near, (world, sorted(near)))


class VirtualNailMirror(unittest.TestCase):
    def test_each_bellows_is_held_at_its_own_peak(self):
        for top in (1340.0, 750.0):
            lift = run_lift(lambda t, top=top: (top * curve(ELEVATOR_CURVE, t),))
            self.assertIsNotNone(lift.held_at)
            self.assertGreater(lift.held_value, top * 0.97)
            self.assertLess(lift.held_at, 2.0)

    def test_the_swivel_plank_is_held_across_the_gap_inside_its_nail_window(self):
        weight = constant("DegreeWeight")

        def sample(t):
            timeline = t * SWING_RATE
            return 180.0 * curve(SWING_CURVE, timeline) * weight, SWING_WINDOW[0] <= timeline <= SWING_WINDOW[1]

        lift = run_lift(sample)
        self.assertIsNotNone(lift.held_at)
        self.assertGreater(lift.held_value / weight, 170.0)
        self.assertTrue(SWING_WINDOW[0] <= lift.held_at * SWING_RATE <= SWING_WINDOW[1])

    def test_a_closed_window_waits_and_a_mechanism_at_rest_is_never_held(self):
        self.assertIsNone(run_lift(lambda t: (900.0 * curve(ELEVATOR_CURVE, t), False)).held_at)
        self.assertIsNone(run_lift(lambda t: (5.0,)).held_at)

    def test_a_released_lift_never_re_holds_on_its_descent(self):
        lift, t = LiftCycle(), 0.0
        # rise to the +750 peak and hold there
        while t < 2.0 and lift.held_at is None:
            lift.tick(t, 750.0 * curve(ELEVATOR_CURVE, t))
            t += 1 / 60
        self.assertIsNotNone(lift.held_at)
        self.assertGreater(lift.held_value, 740.0)
        lift.release()
        # Unpierced descent: the old code reset Peak and held again at 731, 716, ...; none of those is a new peak
        for deviation in (749, 731, 716, 680, 600, 500):
            lift.tick(t, deviation)
            t += 1 / 60
            self.assertIsNone(lift.held_at, deviation)
        # a new legitimate rise starts from the low position and keeps the original useful height
        for deviation in (550, 650, 720, 748, 750, 747, 730):
            lift.tick(t, deviation)
            t += 1 / 60
        self.assertIsNotNone(lift.held_at)
        self.assertAlmostEqual(lift.held_value, 750.0, delta=2.0)
        lift.release()
        for deviation in (749, 690, 600, 500):
            lift.tick(t, deviation)
            t += 1 / 60
            self.assertIsNone(lift.held_at)
        for deviation in (560, 700, 749, 750, 747, 730):
            lift.tick(t, deviation)
            t += 1 / 60
        self.assertAlmostEqual(lift.held_value, 750.0, delta=2.0)

    def test_a_held_ride_is_released_only_when_the_human_no_longer_needs_it(self):
        on_top = Release()
        for _ in range(600):
            on_top.tick(1 / 60, 300.0, True, 100.0, -50.0)
        self.assertIsNone(on_top.released)
        jumping = Release()
        for _ in range(600):
            jumping.tick(1 / 60, 900.0, False, 400.0, 600.0)
        self.assertIsNone(jumping.released, "airborne below the lift is not leaving it")
        below = Release()
        for _ in range(int(60 * 4.1)):
            below.tick(1 / 60, 900.0, True, 400.0, 600.0)
        self.assertEqual(below.released, "below")
        far = Release()
        for _ in range(int(60 * 10.1)):
            far.tick(1 / 60, 7000.0, True, 7000.0, 0.0)
        self.assertEqual(far.released, "far")


class ScriptTests(unittest.TestCase):
    def test_holds_go_through_the_mechanisms_own_pierce_events(self):
        hold, release = body(HAMMER_NAIL, "bool Hold("), body(HAMMER_NAIL, "void Release(")
        self.assertIn("Pierceable.PushPiercingEvent(Mechanism.Actor, Mechanism.Actor, PrimitiveOf(Mechanism), Hit);", hold)
        self.assertIn("Pierceable.IsPierced()", hold)
        self.assertIn("Pierceable.PushUnpiercingEvent(Mechanism.Actor);", release)
        self.assertEqual(HAMMER_NAIL.count("PushPiercingEvent("), 1)
        self.assertEqual(HAMMER_NAIL.count("PushUnpiercingEvent("), 1)
        code = re.sub(r'"[^"\n]*"', '""', HAMMER_NAIL)
        for forbidden in ("SetRelativeLocation", "SetWorldLocation", "SetActorLocation", "TeleportActor", "Broadcast(", "Checkpoint", "Health",
                          "SetRelativeRotation", "Timeline"):
            self.assertNotIn(forbidden, code)

    def test_lifts_wait_for_the_peak_and_the_nail_window(self):
        lift = body(HAMMER_NAIL, "void UpdateLift(")
        self.assertIn("IsPiercedByOthers(Mechanism.Actor)", lift)
        self.assertIn("!IsNailWindowOpen(Mechanism.Actor)", lift)
        self.assertIn("Target.bIsAutoAimEnabled", body(HAMMER_NAIL, "bool IsNailWindowOpen("))
        self.assertIn("Mechanism.bReleased", lift)
        self.assertIn("Mechanism.Peak * 0.8f", lift)
        self.assertIn("Mechanism.bRising", lift)
        release = body(HAMMER_NAIL, "void Release(")
        self.assertIn("Mechanism.bReleased = true;", release)
        self.assertNotIn("Mechanism.Peak = 0.f;", release, "the useful peak is a stable reference across releases")

    def test_switches_and_machines_are_held_only_for_a_human_may(self):
        nail_only = body(HAMMER_NAIL, "void UpdateNailOnly(")
        self.assertIn("Human.IsMay()", nail_only)
        self.assertIn('Release(Mechanism, "the human May left it")', nail_only)

    def test_session_scope_streaming_and_character_switch(self):
        update = body(HAMMER_NAIL, "void Update(")
        self.assertIn('ReleaseAll("the solo session ended")', update)
        self.assertIn('ItoSolo::ShouldAdapt(Mechanism.Actor, "HammerNail")', update)
        self.assertRegex(body(SOLO, "EItoAdapterTier TierOf("), r'"HammerNail"[^\n]*\)\s*\n\s*return EItoAdapterTier::Family;')
        scan = body(HAMMER_NAIL, "void Scan(")
        self.assertIn("IsActorBeingDestroyed()", scan)
        self.assertIn("ItoMechanisms::PlacedPath(Row.Level, Row.Actor)", scan)
        self.assertIn("Game::GetSingleton(UItoHammerNailState::StaticClass())", HAMMER_NAIL)
        self.assertIn("ItoHammerNail::Update(Player, DeltaTime);", body(WEAPON, "void TickActive("))
        deactivated = body(WEAPON, "void OnDeactivated(")
        self.assertIn("if (!ItoSolo::IsSessionActive())\n\t\t\tItoHammerNail::ReleaseAll(", deactivated)

    def test_catalog_loader_and_placed_paths(self):
        self.assertIn("ItoMechanismCatalog::Weapons(State.Weapons);", MECHANISMS)
        self.assertIn("ItoMechanismCatalog::GrindPairs(State.Grinds);", MECHANISMS)
        placed = body(MECHANISMS, "FString PlacedPath(")
        self.assertIn('Level + "." + Map + ":PersistentLevel." + ActorName', placed)
        text = mc.render(mc.example())
        self.assertIn("struct FItoWeaponRow", text)
        self.assertIn("void Weapons(TArray<FItoWeaponRow>& Rows)", text)
        self.assertIn("struct FItoGrindPairRow", text)
        self.assertIn("void GrindPairs(TArray<FItoGrindPairRow>& Rows)", text)

    def test_the_human_cody_gets_may_s_hammer_without_aiming(self):
        standing = body(WEAPON, "void WatchStanding(")
        self.assertIn("ItoHammerNail::IsHeld(Floor)", standing)
        waiting = body(WEAPON, "void WatchWaiting(")
        self.assertIn('Mechanism.Row.Role != "Bridge" && Mechanism.Row.Role != "Lever"', waiting)
        self.assertIn('ItoSolo::ShouldAdapt(Waiting, "HammerNail")', waiting)
        self.assertIn("HammerMechanism(Waiting, EItoAssistMode::Auto", waiting)
        approach = body(WEAPON, "void HammerMechanism(")
        self.assertIn("StartHammer(Prim, Mode, Why);", approach)
        self.assertIn("Task = EItoWeaponTask::Approach;", approach)
        update = body(WEAPON, "void UpdateTask(")
        self.assertIn('ItoCompanionMove::MoveToward("WeaponAssist"', update)
        self.assertIn("Now() - TaskStart > ApproachTime", update)

    def test_assist_puzzle_uses_the_catalog_before_the_camera(self):
        assist = body(WEAPON, "void AssistPuzzle(")
        self.assertLess(assist.index("AssistMechanism()"), assist.index("StartManual()"))
        mechanism = body(WEAPON, "bool AssistMechanism(")
        self.assertIn("ItoHammerNail::Nearest(Player, ItoHammerNail::AssistReach, Mechanism)", mechanism)
        self.assertIn('HammerMechanism(Actor, EItoAssistMode::Manual, "Assist Puzzle: "', mechanism)
        self.assertIn("ItoHammerNail::NailNow(Actor,", mechanism)
        self.assertGreaterEqual(mechanism.count("ItoAssist::RefuseAssist("), 6)
        nail_now = body(HAMMER_NAIL, "bool NailNow(")
        self.assertIn("Deviation(Mechanism) < MinDeviation", nail_now)
        self.assertIn("!IsNailWindowOpen(Actor)", nail_now)

    def test_a_task_is_done_when_the_hit_lands_not_when_it_is_requested(self):
        finish = body(WEAPON, "void Finish(")
        self.assertIn("ItoAssist::IsAssistTask()", finish)
        self.assertIn('ItoContext::SetAssistResult(bFailure ? "no assistance" : "Weapon: " + Outcome, bFailure ? Outcome : "")', finish)


class ContextTests(unittest.TestCase):
    def test_puzzle_identification_and_adapters_include_hammer_and_nail(self):
        self.assertIn("ItoHammerNail::AdapterOf(Mechanism)", body(PUZZLE, "FString AdapterOf("))
        self.assertIn("ItoHammerNail::Nearest(Human, BestDistance, Weapon)", body(PUZZLE, "AActor Nearby("))
        self.assertIn("Out.Evidence = EItoPuzzleEvidence::Held;\n\t\t\tOut.Mechanism = Weapon.Actor;", body(PUZZLE, "bool Identify("))

    def test_hud_and_report_show_the_mechanism_and_keep_history_apart(self):
        lines = body(HUD, "TArray<FString> BuildLines(")
        self.assertIn("ItoContext::EnterSection(Where.Section);", body(HUD, "void TrackPlace("))
        self.assertNotIn("Hammer/Nail", lines, "the weapon detail lives in the F5 report")
        self.assertIn('Field(Id, "hammer_nail", ItoHammerNail::Describe(Human)', REPORT)
        report = body(REPORT, "void WriteContext(")
        self.assertNotIn("EnterSection", report, "writing a report never clears what it is about to write")
        self.assertIn('Field(Id, "weapon_mechanism", Line);', report)
        self.assertIn('Field(Id, "history", Known(ItoContext::JoinRecent(Context.History, " || ", ValueLimit)', report)
        self.assertIn("HammerNail (virtual nail holds", report)
        section = body(CONTEXT, "void EnterSection(")
        for cleared in ("State.LastCompleted = \"\";", "State.AssistResult = \"\";", "State.Rejections.Empty();",
                        "State.HoseState = \"\";", "State.CrossingState = \"\";"):
            self.assertIn(cleared, section)
        self.assertIn("Push(State.History,", section)


if __name__ == "__main__":
    unittest.main()
