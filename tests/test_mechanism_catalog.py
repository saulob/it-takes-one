"""Mechanism catalog derivation (synthetic levels with meaningless names, and the installed game read-only), plus
Python mirrors of ItoHoseAssist's selection and launch math. Mirrors do not prove in-engine behavior.
"""
import json
import math
import re
import struct
import unittest
from unittest import mock

from helpers import REAL_GAME, ROOT, isolated_dir

import mechanism_catalog as mc
import script_lint
import ue_kismet

SCRIPTS = ROOT / "mod" / "Script" / "ItTakesOne"
HOSE = (SCRIPTS / "ItoHoseAssist.as").read_text(encoding="utf-8")
MECHANISMS = (SCRIPTS / "ItoMechanisms.as").read_text(encoding="utf-8")
ASSIST = (SCRIPTS / "ItoAssist.as").read_text(encoding="utf-8")
BYPASS = (SCRIPTS / "ItoCoopBypass.as").read_text(encoding="utf-8")
PAKS = REAL_GAME / "Nuts" / "Content" / "Paks"
VACUUM = "/Game/Maps/Shed/Vacuum/Vacuum_BP"
CONSTANTS = {name: float(value) for name, value in re.findall(r"const float (\w+) = ([\d.]+)f;", HOSE)}


def body(text, signature):
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


# ---------------------------------------------------------------- synthetic level

HOSE_VALUES = {name: "x" for name in mc.HOSE_PROPERTIES}


def hose(name, location, mode=None, static=None, spheres=18, force=4600.0, speed=1900.0, **extra):
    values = dict(HOSE_VALUES, StaticRange=static if static is not None else {"Min": 5, "Max": 13}, CollisionSpheres=["s"] * spheres,
                  LaunchForce=force, LaunchMoveSpeed=speed, **extra)
    if mode:
        values["FrontVacuumMode"] = f"EVacuumMode::{mode}"
    return mc.Placed(name, "BP_VacuumHose_C", location, (1.0, 0.0, 0.0), values)


def actor(name, location, cls="PlayerTrigger"):
    return mc.Placed(name, cls, location, (1.0, 0.0, 0.0), {})


def call(target, member, value=None):
    return mc.Effect(target, "call", member, value)


def setter(target, member, value):
    return mc.Effect(target, "set", member, value)


def two_stage_level(names):
    """The Behind Boss relations with the real geometry (asset coordinates) and arbitrary actor names."""
    ride, other, arrive, reverser, ball, nxt, far, alone = names
    level = mc.Level("/Game/Maps/Test/Test_BP")
    level.actors = {
        ride: hose(ride, (84500.0, 65400.0, -1800.0)),
        other: hose(other, (90500.0, 64100.0, -1500.0), mode="Blow", static={"Max": 100}, spheres=20),
        arrive: actor(arrive, (83850.0, 69200.0, -350.0)),
        reverser: actor(reverser, (83545.0, 68910.0, -717.0), "BP_GroundPoundButton_C"),
        ball: actor(ball, (83900.0, 68600.0, -765.0), "BP_VacuumElectricityBall_C"),
        nxt: actor(nxt, (86449.0, 65575.0, -459.0), "BP_GroundPoundButton_C"),
        far: actor(far, (88980.0, 64117.0, -1242.0), "BP_GroundPoundButton_C"),
        alone: actor(alone, (85000.0, 70500.0, -400.0), "BP_GroundPoundButton_C"),
    }
    level.events = [
        mc.Event(arrive, "OnPlayerEnter", "BndEvt_A", [setter(ride, "bTellOtherPlayerToEnter", False)]),
        mc.Event(reverser, "OnButtonGroundPoundCompleted", "BndEvt_B",
                 [call(ball, "ActivateElectricityBall"), call(ride, "ChangeDirection"), setter(ride, "LaunchForce", 5300.0)], [f"{ball}.OnReachedEnd"]),
        mc.Event(ball, "OnReachedEnd", "BndEvt_C", [call(ride, "ChangeDirection"), setter(ride, "LaunchForce", 5300.0)]),
        mc.Event(nxt, "OnButtonGroundPoundStarted", "BndEvt_D", [mc.Effect("Spider", "argument", "EnableActor")]),
        mc.Event(far, "OnButtonGroundPoundCompleted", "BndEvt_E", [call(other, "ChangeDirection")]),
        mc.Event(alone, "OnButtonGroundPoundCompleted", "BndEvt_F", [call("Lamp", "PostEvent")]),
    ]
    ends = {
        ride: {"Front": ((85158.0, 64275.0, -1800.0), (1.0, 0.01, 0.0)), "Back": ((83971.0, 66664.0, -1801.0), (0.02, 1.0, 0.02))},
        other: {"Front": ((89600.0, 64117.0, -1242.0), (-1.0, 0.0, 0.0)), "Back": ((91500.0, 64100.0, -1700.0), (1.0, 0.0, 0.0))},
    }
    return level, ends


NAMES = ("Hose_A", "Hose_B", "Trigger_C", "Button_D", "Ball_E", "Button_F", "Button_G", "Button_H")
SCRAMBLED = ("Zz_9", "Aa_1", "Mm_5", "Bb_2", "Yy_8", "Cc_3", "Xx_7", "Dd_4")


def stage_rows(stages):
    return [(s.hose, s.order, s.mode, s.exhaust, s.target, s.source, s.applies) for s in stages]


class DerivationTests(unittest.TestCase):
    def derive(self, names=NAMES):
        level, ends = two_stage_level(names)
        return mc.derive(level, ends)

    def test_two_stage_hose_gets_arrival_reversal_and_next_progression_target(self):
        hoses, stages, _pairs = self.derive()
        ride, _other, arrive, reverser, _ball, nxt, _far, _alone = NAMES
        self.assertEqual(stage_rows(stages), [
            (ride, 0, "Suck", "Back", arrive, "ArrivalTrigger", f"release:{ride}"),
            (ride, 0, "Suck", "Back", reverser, "ReversalPlatform", f"reverse:{ride}"),
            (ride, 1, "Blow", "Front", nxt, "Progression", ""),
        ])
        by_name = {h.name: h for h in hoses}
        self.assertEqual(by_name[ride].movable, ("Front", "Back"))
        self.assertEqual(by_name["Hose_B"].movable, ())

    def test_order_comes_from_relations_not_names(self):
        _h, scrambled, _p = self.derive(SCRAMBLED)
        rename = dict(zip(NAMES, SCRAMBLED))
        _h, plain, _p = self.derive()
        expected = [(rename[h], o, m, e, rename[t], s, a.replace(NAMES[0], SCRAMBLED[0])) for h, o, m, e, t, s, a in stage_rows(plain)]
        self.assertEqual(stage_rows(scrambled), expected)

    def test_chain_intermediates_and_unrelated_actors_are_not_landing_targets(self):
        _h, stages, _p = self.derive()
        targets = {s.target for s in stages}
        self.assertNotIn("Ball_E", targets)
        self.assertNotIn("Button_H", targets, "an actor whose events only touch presentation is not progression")

    def test_a_target_served_by_another_hose_is_not_taken(self):
        _h, stages, _p = self.derive()
        self.assertNotIn("Button_G", {s.target for s in stages if s.hose == "Hose_A"})
        level, ends = two_stage_level(NAMES)
        self.assertEqual(mc.served_by(ends, level.actors["Button_G"].location), "Hose_B")

    def test_static_exhaust_gets_no_stage(self):
        level, ends = two_stage_level(NAMES)
        level.actors["Hose_A"].values["StaticRange"] = {"Max": 100}
        _h, stages, _p = mc.derive(level, ends)
        self.assertEqual(stages, [])

    def test_unmountable_end_is_not_aimable(self):
        level, ends = two_stage_level(NAMES)
        level.actors["Hose_A"].values["bBackMountable"] = False
        _h, stages, _p = mc.derive(level, ends)
        self.assertEqual({s.exhaust for s in stages}, {"Front"})

    def test_target_out_of_the_launch_envelope_is_dropped(self):
        level, ends = two_stage_level(NAMES)
        level.actors["Trigger_C"].location = (83850.0, 69200.0, 30000.0)
        _h, stages, _p = mc.derive(level, ends)
        self.assertNotIn("Trigger_C", {s.target for s in stages})

    def test_receiver_of_a_shooting_hose(self):
        level = mc.Level("/Game/Maps/Test/Shoot_BP")
        level.actors = {"Gun": hose("Gun", (0.0, 0.0, 0.0), mode="Blow", static={"Min": 4, "Max": 45}, spheres=49),
                        "Bowl": actor("Bowl", (3000.0, 0.0, 1200.0), "BP_VacuumWeightBowl_C"),
                        "Starter": actor("Starter", (-700.0, 0.0, 0.0), "BP_OneShotButton_C")}
        level.events = [mc.Event("Bowl", "OnFullyWeighedDown", "f", [call("Gun", "DisableOverlapEvents"), call("Gun", "SetStunnedMH", True)]),
                        mc.Event("Starter", "OnButtonPressed", "g", [call("Gun", "BackInteractionComp.Enable"), call("Gun", "SetStunnedMH", True)])]
        ends = {"Gun": {"Front": ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0)), "Back": ((-500.0, 0.0, 0.0), (-1.0, 0.0, 0.0))}}
        _h, stages, _p = mc.derive(level, ends)
        self.assertEqual([(s.target, s.source) for s in stages], [("Bowl", "Receiver")])

    def test_ground_pound_pair_needs_one_event_testing_both(self):
        level, ends = two_stage_level(NAMES)
        level.events.append(mc.Event("Button_F", "OnButtonGroundPoundCompleted", "h",
                                     [call("Button_F", "IsButtonGroundPounded"), call("Button_H", "IsButtonGroundPounded")]))
        _h, _s, pairs = mc.derive(level, ends)
        self.assertEqual([(a, b) for a, b, _why in pairs], [("Button_F", "Button_H")])


class LaunchModelTests(unittest.TestCase):
    def test_range_mirrors_the_launch_capability(self):
        self.assertIsNone(mc.launch_range(80.0, 1000.0, 1700.0, 2000.0, 50000.0))
        flat = mc.launch_range(0.0, 4000.0, 1700.0, 1000.0, 0.0)
        self.assertAlmostEqual(flat, 1700.0 * 2.0 * 1000.0 / 1000.0)


class BytecodeTests(unittest.TestCase):
    class Package:
        names = ["None"]
        exports = [{"offset": 0, "size": 0, "name": "F"}]
        data = b""

        def path(self, index):
            return "None"

    def test_a_false_size_pair_before_the_real_script_is_skipped(self):
        script = bytes([0x04, 0x0B, 0x53])
        decoy = struct.pack("<ii", 3, 3) + bytes([0x01, 0xFF, 0x53])
        real = struct.pack("<ii", len(script), len(script)) + script
        package = self.Package()
        package.data = decoy + real
        package.exports = [{"offset": 0, "size": len(package.data), "name": "F"}]
        statements = ue_kismet.function_statements(package, 1)
        self.assertEqual([s.op for s in statements], [0x04, 0x53])


class RenderTests(unittest.TestCase):
    def catalog(self):
        level, ends = two_stage_level(NAMES)
        hoses, stages, pairs = mc.derive(level, ends)
        catalog = mc.Catalog("0123456789abcdef" * 4, hoses, stages, [(level.package, a, b, w) for a, b, w in pairs])
        catalog.stages.append(mc.Stage("/Game/X", "H", 0, "Blow", "Front", 'T"q', "Receiver", "", 'a|b "c"'))
        return catalog

    def test_module_is_valid_for_the_lint_and_has_no_string_parsing(self):
        text = mc.render(self.catalog())
        rel = f"Nuts/Script/{mc.MODULE}"
        self.assertEqual(script_lint.balance_problems(rel, text) + script_lint.syntax_problems(rel, text), [])
        self.assertIn('Rows.Add(StageRow("/Game/Maps/Test/Test_BP", "Hose_A", 1, true, "Button_F", "Progression"', text)
        self.assertIn('Rows.Add(EffectRow("/Game/Maps/Test/Test_BP", "Trigger_C", "release", "Hose_A"));', text)
        self.assertNotIn('T"q', text)
        self.assertNotIn("ParseIntoArray", text + MECHANISMS)
        self.assertNotIn("import ", text, "the generated module is a leaf")

    def test_empty_catalog_still_declares_everything(self):
        text = mc.render(mc.Catalog("x"))
        for name in ("struct FItoHoseRow", "struct FItoHoseStageRow", "struct FItoStageEffectRow", "struct FItoGroundPoundPairRow",
                     "void Hoses(", "void HoseStages(", "void StageEffects(", "void GroundPoundPairs(", "FString Fingerprint()"):
            self.assertIn(name, text)


class CacheTests(unittest.TestCase):
    def test_unreadable_paks_give_an_empty_catalog(self):
        with isolated_dir("catalog-fake") as root:
            (root / mc.PAK_DIR).mkdir(parents=True)
            (root / mc.PAK_DIR / "pakchunk0-WindowsNoEditor.pak").write_bytes(b"fake pak " * 64)
            catalog = mc.build(root)
            self.assertEqual((catalog.levels, catalog.hoses, catalog.stages), (0, [], []))
            self.assertEqual(len(catalog.problems), 1)

    def test_second_preparation_reuses_the_cache(self):
        with isolated_dir("catalog-cache") as root:
            game = root / "game"
            (game / mc.PAK_DIR).mkdir(parents=True)
            (game / mc.PAK_DIR / "a.pak").write_bytes(b"fake")
            cache = root / ".prepared.mechanisms.json"
            first = mc.cached_module(game, cache, log=lambda line: None)
            self.assertTrue(cache.is_file())
            with mock.patch.object(mc, "build", side_effect=AssertionError("rebuilt")):
                self.assertEqual(mc.cached_module(game, cache, log=lambda line: None), first)
            data = json.loads(cache.read_text(encoding="utf-8"))
            self.assertEqual(data["fingerprint"], mc.pak_fingerprint(game))

    def test_changed_paks_rebuild(self):
        with isolated_dir("catalog-change") as root:
            game = root / "game"
            (game / mc.PAK_DIR).mkdir(parents=True)
            pak = game / mc.PAK_DIR / "a.pak"
            pak.write_bytes(b"fake")
            cache = root / ".prepared.mechanisms.json"
            mc.cached_module(game, cache, log=lambda line: None)
            pak.write_bytes(b"fake but longer")
            with mock.patch.object(mc, "build", return_value=mc.Catalog("x")) as build:
                mc.cached_module(game, cache, log=lambda line: None)
            build.assert_called_once()


# ---------------------------------------------------------------- runtime mirrors

PLAYER_GRAVITY = 980.0 * 6.1


def solve_pitch(needed, height, force, speed, gravity, offset=300.0):
    """Mirror of ItoHoseAim::SolvePitch, distances from the attachment point."""
    tolerance = max(150.0, needed * 0.08)
    best = None
    for step in range(91):
        pitch = -15.0 + 90.0 * step / 90.0
        radians = math.radians(pitch)
        vertical = math.sin(radians) * force
        vertical = vertical + 1000.0 if vertical < 150.0 else vertical
        disc = vertical * vertical - 2.0 * max(gravity, 1.0) * (height - offset * math.sin(radians))
        if disc < 0:
            continue
        predicted = offset * math.cos(radians) + speed * (vertical + math.sqrt(disc)) / max(gravity, 1.0)
        error = abs(predicted - needed)
        if best is None or error < best[0]:
            best = (error, pitch, predicted)
            if error <= tolerance:
                return True, pitch, predicted
    return False, None, None


class World:
    """Live state the assist reads: hose modes and flags, buttons, triggers, loaded actors."""

    def __init__(self, catalog):
        self.catalog = catalog
        self.initial = {h.name: h.mode == "Blow" for h in catalog.hoses}
        self.front_blows = dict(self.initial)
        self.tell = {h.name: True for h in catalog.hoses}
        self.pounded, self.disabled_triggers, self.unloaded = set(), set(), set()

    def consumed(self, row):
        """Mirror of UItoHoseAssistCapability::IsConsumed."""
        if row.target in self.pounded or row.target in self.disabled_triggers:
            return True
        for token in filter(None, row.applies.split(",")):
            kind, _, target = token.partition(":")
            if kind == "release" and not self.tell[target]:
                return True
            if kind == "reverse" and self.front_blows[target] != self.initial[target]:
                return True
        return False

    def candidate(self, hose_name, shooting=False, reachable=lambda row: True):
        """Mirror of StageCandidate: catalog order, loaded, not consumed, launch solvable."""
        blows = self.front_blows[hose_name]
        for row in self.catalog.stages:
            if row.hose != hose_name or (row.mode == "Blow") != blows or (row.source == "Receiver") != shooting:
                continue
            if row.target in self.unloaded or (not shooting and self.consumed(row)) or not reachable(row):
                continue
            return row
        return None

    def reverse(self, hose_name):
        self.front_blows[hose_name] = not self.front_blows[hose_name]


def has_intent(distance, height, grounded=True, speed_toward=0.0, sight=True):
    """Mirror of HasIntent."""
    return (distance <= CONSTANTS["EngageDistance"] and abs(height) <= CONSTANTS["EngageHeight"] and grounded
            and speed_toward >= -150.0 and sight)


class Scanner:
    """Mirror of LookForTask: nearest intake among hoses with intent and a stage, confirmed on two scans in a row."""

    def __init__(self):
        self.pending = None

    def scan(self, options):
        usable = [(distance, name, row) for name, (distance, row, intent) in options.items() if intent and row is not None]
        if not usable:
            self.pending = None
            return None
        best = min(usable)
        key = (best[1], best[2].target)
        if self.pending != key:
            self.pending = key
            return None
        self.pending = None
        return key


class SynthCatalog:
    def __init__(self):
        level, ends = two_stage_level(NAMES)
        self.hoses, self.stages, _pairs = mc.derive(level, ends)


class StageFlowTests(unittest.TestCase):
    def setUp(self):
        self.world = World(SynthCatalog())

    def test_stage_one_then_reversal_then_stage_two(self):
        w = self.world
        self.assertEqual(w.candidate("Hose_A").target, "Trigger_C")
        w.tell["Hose_A"] = False
        self.assertEqual(w.candidate("Hose_A").target, "Button_D", "after the arrival the reversal platform remains")
        w.pounded.add("Button_D")
        w.reverse("Hose_A")
        row = w.candidate("Hose_A")
        self.assertEqual((row.target, row.order, row.exhaust), ("Button_F", 1, "Front"))
        w.pounded.add("Button_F")
        self.assertIsNone(w.candidate("Hose_A"), "a completed stage is never offered again")

    def test_a_future_stage_is_never_offered_before_its_reversal(self):
        w = self.world
        w.tell["Hose_A"] = False
        w.pounded.add("Button_D")
        self.assertIsNone(w.candidate("Hose_A"), "button down but the flow not reversed yet: nothing, not the next stage")
        w.reverse("Hose_A")
        self.assertEqual(w.candidate("Hose_A").target, "Button_F")

    def test_checkpoint_restart_resets_the_level_and_the_stage(self):
        w = self.world
        w.tell["Hose_A"] = False
        w.pounded.add("Button_D")
        w.reverse("Hose_A")
        self.world = World(SynthCatalog())
        self.assertEqual(self.world.candidate("Hose_A").target, "Trigger_C")

    def test_death_leaves_the_stage_open(self):
        self.assertIn('FinishTask("the human died", true)', body(HOSE, "void UpdateTask("))
        self.assertEqual(self.world.candidate("Hose_A").target, "Trigger_C")

    def test_unloaded_or_unreachable_targets_are_skipped_not_guessed(self):
        w = self.world
        w.unloaded.add("Trigger_C")
        self.assertEqual(w.candidate("Hose_A").target, "Button_D")
        self.assertIsNone(w.candidate("Hose_A", reachable=lambda row: False))

    def test_script_consumption_matches_the_mirror(self):
        consumed = body(HOSE, "bool IsConsumed(")
        for token in ("Button.IsButtonGroundPounded()", "!Trigger.bEnabled", 'Effect.Kind == "release" && !Affected.bTellOtherPlayerToEnter',
                      'Effect.Kind == "reverse" && IsReversed(Affected)'):
            self.assertIn(token, consumed)
        self.assertIn("Row.bFrontBlows != (Candidate.FrontVacuumMode == EVacuumMode::Blow)", body(HOSE, "bool IsReversed("))
        stage = body(HOSE, "UItoHoseCandidate StageCandidate(")
        self.assertIn('(Row.Source == "Receiver") != bShooting', stage)
        self.assertIn("ItoMechanisms::StagesOf(Level, Candidate.Name.ToString(), bFrontBlows, Rows)", stage)
        self.assertLess(stage.index("IsConsumed("), stage.index("PlanFor("))


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.world = World(SynthCatalog())

    def test_nearby_hoses_the_one_with_intent_and_a_stage_wins(self):
        scanner = Scanner()
        options = {"Hose_A": (900.0, self.world.candidate("Hose_A"), True), "Hose_B": (300.0, None, True)}
        self.assertIsNone(scanner.scan(options))
        self.assertEqual(scanner.scan(options), ("Hose_A", "Trigger_C"))

    def test_a_hose_without_catalog_stage_never_captures_the_companion(self):
        evaluate = body(HOSE, "UItoHoseCandidate Evaluate(")
        self.assertLess(evaluate.index("if (!bStaged)"), evaluate.index("HasIntent("))
        self.assertIsNone(self.world.candidate("Hose_B"))

    def test_premature_activation_is_refused(self):
        row = self.world.candidate("Hose_A")
        self.assertFalse(has_intent(1600.0, 0.0))
        self.assertFalse(has_intent(800.0, 600.0))
        self.assertFalse(has_intent(800.0, 0.0, grounded=False))
        self.assertFalse(has_intent(800.0, 0.0, speed_toward=-400.0))
        self.assertFalse(has_intent(800.0, 0.0, sight=False))
        scanner = Scanner()
        self.assertIsNone(scanner.scan({"Hose_A": (800.0, row, True)}), "one scan is not enough")
        self.assertIsNone(scanner.scan({"Hose_A": (800.0, row, False)}), "intent lost resets the confirmation")
        self.assertIsNone(scanner.scan({"Hose_A": (800.0, row, True)}))
        self.assertEqual(scanner.scan({"Hose_A": (700.0, row, True)}), ("Hose_A", "Trigger_C"))

    def test_intent_checks_are_in_the_script(self):
        intent = body(HOSE, "bool HasIntent(")
        for token in ("EngageDistance", "EngageHeight", "IsHumanGrounded()", "ActorVelocity.DotProduct(Toward) < -150.f", "System::LineTraceSingle"):
            self.assertIn(token, intent)
        self.assertIn("Pending.Row.Target != Best.Row.Target", body(HOSE, "void LookForTask("))

    def test_no_camera_target_and_a_planned_landing_point(self):
        for token in ("GetViewRotation", "GetViewLocation", "UpdateLookTarget", "RegisteredTarget", "looks at"):
            self.assertNotIn(token, HOSE)
        self.assertEqual(HOSE.count("ViewRotation"), 1, "the camera only orients the D-pad's left/right, never the target")
        self.assertIn("Player.ViewRotation.RightVector", body(HOSE, "void SteerManually("))
        methods = [(m.start(), m.group(1)) for m in re.finditer(r"^\t\w[\w<>]*\s+(\w+)\(", HOSE, re.M)]
        owners = {max((start, name) for start, name in methods if start < a.start())[1] for a in re.finditer(r"\bTargetPoint = ", HOSE)}
        self.assertEqual(owners, {"StartTask", "PinAtNozzle", "TrackShooting", "WatchPitchCeiling", "RecoverTask", "ConvertToRide", "TrackFeed"})
        for name in ("RecoverTask", "ConvertToRide"):
            self.assertIn("TargetPoint = Stage.Point;", body(HOSE, ("void " if name == "RecoverTask" else "bool ") + name + "("), "a planned stage point")
        self.assertIn("TargetPoint = FeedObject.ActorLocation;", body(HOSE, "void TrackFeed("), "the loose object the intake turns onto")
        self.assertIn("PlanFor(Candidate, CandidateExhaust, Row, Target)", body(HOSE, "UItoHoseCandidate StageCandidate("))
        self.assertIn("GetActorBounds(false, Origin, Extent)", body(HOSE, "bool ObjectiveFloor("))
        self.assertNotIn("bool LandingPoint(", HOSE)
        self.assertNotIn("FloorAt(", HOSE)

    def test_same_flow_direction_is_not_restarted_while_the_human_stays(self):
        evaluate = body(HOSE, "UItoHoseCandidate Evaluate(")
        self.assertIn("bRestingFrontBlows == (Candidate.FrontVacuumMode == EVacuumMode::Blow) && IsHumanAround(Candidate)", evaluate)


class TrajectoryTests(unittest.TestCase):
    GRAVITIES = (PLAYER_GRAVITY * 0.5, PLAYER_GRAVITY, PLAYER_GRAVITY * 1.1)

    def test_platforms_at_different_heights_are_solved(self):
        for gravity in self.GRAVITIES:
            for height in (-500.0, 0.0, 400.0, 800.0):
                with self.subTest(gravity=gravity, height=height):
                    ok, pitch, predicted = solve_pitch(2300.0, height, 4600.0, 1900.0, gravity)
                    self.assertTrue(ok)
                    self.assertLessEqual(abs(predicted - 2300.0), max(150.0, 2300.0 * 0.08))
                    self.assertTrue(-15.0 <= pitch <= 75.0)

    def test_invalid_trajectories_are_reported_not_attempted(self):
        self.assertFalse(solve_pitch(2000.0, 9000.0, 4000.0, 1700.0, PLAYER_GRAVITY)[0])
        self.assertFalse(solve_pitch(60000.0, 0.0, 4000.0, 1700.0, PLAYER_GRAVITY)[0])
        self.assertFalse(solve_pitch(2300.0, 1450.0, 4600.0, 1900.0, PLAYER_GRAVITY * 1.1)[0], "too high for this hose at this distance")
        self.assertIn("Why = Plan.Why;", body(HOSE, "UItoHoseCandidate StageCandidate("))
        plan = body(HOSE, "UItoLandingPlan PlanLanding(")
        self.assertIn('"no safe arrival from which the objective is walkable: "', plan)
        self.assertIn("out of launch range (pitch ceiling", plan)

    def test_height_matters_not_only_horizontal_distance(self):
        low = solve_pitch(2300.0, -500.0, 4600.0, 1900.0, PLAYER_GRAVITY)[1]
        high = solve_pitch(2300.0, 800.0, 4600.0, 1900.0, PLAYER_GRAVITY)[1]
        self.assertGreater(high, low)

    def test_script_solver_and_obstacle_check(self):
        solve = body(HOSE, "bool SolvePitch(")
        self.assertIn("FMath::Max(150.f, Needed * 0.08f)", solve)
        self.assertIn("PlayerVerticalSpeed(", solve)
        self.assertIn("Height - LaunchOffset * FMath::Sin(Radians)", solve)
        self.assertIn("LaunchOffset * FMath::Cos(Radians) + Flight", solve)
        self.assertIn("Movement.GravityMagnitude", body(HOSE, "float HumanGravity("))
        self.assertNotIn("TrajectoryObstacle", HOSE)
        obstacle = body(HOSE, "FString FlightObstacle(")
        self.assertIn("ItoHoseAim::PointAt(", obstacle)
        self.assertIn("Sweep(Previous, Point, false, Candidate, Hit)", obstacle, "swept with the human's capsule, not a line")
        self.assertIn("bDescending && Hit.FHitResult.ImpactNormal.Z >= WalkableNormalZ && Miss <= 2.f * LandingMargin", obstacle)
        self.assertIn("FlightObstacle(Hose, Start, Facing, Horizontal, Vertical, Gravity, TargetPoint)", body(HOSE, "void Steer("))
        self.assertIn(" with a blocked flight", body(HOSE, "UItoLandingPlan PlanLanding("))

    def test_aim_is_confirmed_and_logged_at_launch(self):
        self.assertIn('(bAimSettled ? "confirmed" : "NOT confirmed")', body(HOSE, "FString LaunchPrediction("))
        self.assertIn("LaunchPrediction()", body(HOSE, "void TrackRide("))
        finish = body(HOSE, "void FinishLanding(")
        self.assertIn("Miss <= LandingRadius && FMath::Abs(Drop) <= LandingHeight", finish)
        self.assertIn("off target, the stage stays open", finish)


class HandOffModel:
    """The hand-off sequence: request, throw the human off, wait for the end to free up, mount, pin, release."""

    def __init__(self):
        self.rider, self.time, self.disabled_until, self.log = "human", 0.0, None, []

    def request(self):
        self.log.append("throw human off")
        self.rider = None
        self.disabled_until = self.time + 0.38

    def tick(self, dt):
        self.time += dt
        free = self.rider is None and self.time >= CONSTANTS["DismountDelay"] and self.time >= self.disabled_until
        if free and "mount companion" not in self.log:
            self.rider = "companion"
            self.log.append("mount companion")


class HandOffTests(unittest.TestCase):
    def test_companion_mounts_only_after_the_human_end_reopens(self):
        model = HandOffModel()
        model.request()
        model.tick(0.2)
        self.assertNotEqual(model.rider, "companion")
        for _ in range(5):
            model.tick(0.1)
        self.assertEqual(model.rider, "companion")
        self.assertGreater(CONSTANTS["DismountDelay"], 0.38)

    def test_script_sequence(self):
        start = body(HOSE, "void StartHandOff(")
        self.assertIn('ItoAssist::Acquire(Requested, "HoseHandOff"', start)
        self.assertIn('Player.SetCapabilityActionState(n"ThrownOffHose", EHazeActionState::Active)', start)
        self.assertIn("PinAtNozzle();", start)
        self.assertIn("PinForward = AttachmentOf(Hose, Exhaust).ForwardVector", body(HOSE, "void PinAtNozzle("))
        mount = body(HOSE, "void UpdateHandOffMount(")
        self.assertIn("Elapsed >= DismountDelay && !bDisabled", mount)
        steer = body(HOSE, "void Steer(")
        self.assertIn("PinForward.Z - Nozzle.ForwardVector.Z", steer)
        update = body(HOSE, "void UpdateTask(")
        self.assertIn("Task == EItoHoseTask::Traversal && !bManual && ItoAssist::PhaseOf(Hose) == EItoAssistPhase::Holding", update, "no timeout on a pin")
        self.assertIn("ItoAssist::TakeReleaseRequest(Hose)", update)

    def test_bypass_offers_it_first_and_releases_on_the_same_chord(self):
        handle = body(BYPASS, "void HandleRequest(")
        self.assertLess(handle.index("ItoAssist::IsHandOff()"), handle.index("HandOff(Refusals)"))
        self.assertLess(handle.index("HandOff(Refusals)"), handle.index("JoinDoubleInteraction(Refusals)"))
        hand_off = body(BYPASS, "bool HandOff(")
        self.assertIn("ItoHoseAim::HeldEnd(Player, Hose, End)", hand_off)
        self.assertIn("is not a held mechanism the companion can take over", hand_off)
        self.assertNotIn("TeleportActor", hand_off)
        self.assertIn("return Now() - State.HandOffRequested < 2.f ? Requested : nullptr;", body(ASSIST, "UObject TakeHandOffRequest("))

    def test_original_control_path_only(self):
        for forbidden in ("TeleportActor", "Broadcast(", "ChangeDirection(", "SetTriggerEnabled", "bTellOtherPlayerToEnter ="):
            self.assertNotIn(forbidden, HOSE)


class CharacterAndCoopTests(unittest.TestCase):
    def test_no_character_specific_logic(self):
        code = re.sub(r'"[^"\n]*"', '""', HOSE + MECHANISMS)
        for name in ("May", "Cody", "EHazePlayer::"):
            self.assertNotIn(name, code)

    def test_original_coop_is_untouched(self):
        self.assertIn("if (!ItoSolo::IsHuman(Player))\n\t\t\treturn EHazeNetworkActivation::DontActivate;", body(HOSE, "EHazeNetworkActivation ShouldActivate("))
        self.assertIn('ItoSolo::ShouldAdapt(Candidate, "HoseAssist")', body(HOSE, "UItoHoseCandidate Evaluate("))

    def test_oil_pit_steering_is_unchanged(self):
        for name, value in (("LateralGain", 2.5), ("RangeGain", 3.0), ("RangeIntegralGain", 1.5), ("EngageDistance", 1500.0), ("LandedSettle", 1.0)):
            self.assertEqual(CONSTANTS[name], value, name)
        steer = body(HOSE, "void Steer(")
        self.assertIn("RangeError * RangeGain + RangeIntegral * RangeIntegralGain - TipVelocity.Z * VerticalDamping", steer)


@unittest.skipUnless(PAKS.is_dir(), "game not installed")
class RealInstallTests(unittest.TestCase):
    """Read-only: the catalog derived from the installed game's cooked Shed levels."""

    @classmethod
    def setUpClass(cls):
        cls.catalog = mc.build(REAL_GAME, ["Shed/Vacuum/Vacuum_BP.umap", "Shed/Awakening/Awakening_BP.umap"])
        cls.rows = [(s.hose, s.order, s.mode, s.exhaust, s.target, s.source) for s in cls.catalog.stages if s.level == VACUUM]

    def stages_of(self, name):
        return [row[1:] for row in self.rows if row[0] == name]

    def test_player_gravity_comes_from_the_scripts(self):
        self.assertAlmostEqual(mc.player_gravity(REAL_GAME / "Nuts" / "Script"), PLAYER_GRAVITY)

    def test_every_level_script_was_read(self):
        self.assertEqual(self.catalog.problems, [])
        self.assertEqual(self.catalog.levels, 2)
        self.assertGreaterEqual(self.catalog.events, 120)

    def test_vacuum_hoses_and_their_aimable_ends(self):
        hoses = {h.name: h for h in self.catalog.hoses if h.level == VACUUM}
        self.assertEqual(len(hoses), 22)
        aimable = {name: h.movable for name, h in hoses.items() if h.movable}
        self.assertEqual(aimable, {
            "BP_VacuumHose_BehindBossBottom": ("Front", "Back"), "BP_VacuumHose_Generator": ("Front",), "BP_VacuumHose_OilPit1": ("Front",),
            "BP_VacuumHose_PistonLauncher": ("Front",), "BP_VacuumHose_PortalLoop": ("Front",), "BP_VacuumHose_WeatherVane": ("Back",),
            "BP_VacuumHose_WeightLaunch2": ("Front", "Back")})
        for static in ("BP_VacuumHose_OilPit2", "BP_VacuumHose_GeneratorLaunch3", "BP_VacuumHose_Spider2"):
            self.assertEqual(hoses[static].movable, ())
            self.assertEqual(self.stages_of(static), [])

    def test_oil_pit_one_keeps_its_landing(self):
        self.assertEqual(self.stages_of("BP_VacuumHose_OilPit1"), [(0, "Blow", "Front", "PlayerTrigger_OilPitTop", "ArrivalTrigger")])

    def test_behind_boss_bottom_is_a_two_stage_mechanism(self):
        self.assertEqual(self.stages_of("BP_VacuumHose_BehindBossBottom"), [
            (0, "Suck", "Back", "PlayerTrigger_BehindBossButtonPlatform", "ArrivalTrigger"),
            (0, "Suck", "Back", "BP_GroundPoundButton2_5", "ReversalPlatform"),
            (1, "Blow", "Front", "BP_GroundPoundButton3_8", "Progression")])
        reversal = next(s for s in self.catalog.stages if s.target == "BP_GroundPoundButton2_5")
        self.assertIn("via BP_VacuumElectricityBall3_5.OnReachedEnd", reversal.evidence)
        self.assertEqual(reversal.applies, "reverse:BP_VacuumHose_BehindBossBottom")

    def test_portal_loop_and_weight_launch(self):
        self.assertEqual(self.stages_of("BP_VacuumHose_PortalLoop"), [
            (0, "Blow", "Front", "PlayerTrigger_Save_PortalLoop", "ArrivalTrigger"),
            (0, "Blow", "Front", "BP_GroundPoundButton4_11", "ReversalPlatform")])
        self.assertEqual(self.stages_of("BP_VacuumHose_WeightLaunch2"), [(0, "Blow", "Front", "BP_VacuumWeightBowl_2", "Receiver")])
        self.assertEqual(self.stages_of("BP_VacuumHose_Generator"), [(0, "Blow", "Front", "BP_OneShotButton_Generator", "Completion")])

    def test_the_oil_pit_two_reverser_is_not_a_behind_boss_target(self):
        targets = {row[4] for row in self.rows if row[0] == "BP_VacuumHose_BehindBossBottom"}
        self.assertNotIn("BP_GroundPoundButton_2", targets)
        self.assertNotIn("BP_VacuumElectricityBall3_5", targets)

    def test_runtime_flow_over_the_real_catalog(self):
        world = World(self.catalog)
        name = "BP_VacuumHose_BehindBossBottom"
        self.assertEqual(world.candidate(name).target, "PlayerTrigger_BehindBossButtonPlatform")
        world.tell[name] = False
        self.assertEqual(world.candidate(name).target, "BP_GroundPoundButton2_5")
        world.pounded.add("BP_GroundPoundButton2_5")
        world.reverse(name)
        self.assertEqual(world.candidate(name).target, "BP_GroundPoundButton3_8")
        world.pounded.add("BP_GroundPoundButton3_8")
        self.assertIsNone(world.candidate(name))
        world.tell["BP_VacuumHose_OilPit1"] = False
        self.assertIsNone(world.candidate("BP_VacuumHose_OilPit1"))
