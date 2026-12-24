"""ITO-VC2VPR / ITO-4JPX6P: the Hopscotch grind sequence in solo. Every crushing cube of Hopscotch_BP rises at the attempt start
and nothing lowers it again, the second station's exit opens through the level's own cow trigger run for the companion, a
death is never a crossing, the second station is an intermediate stage and only GameplayTrigger_GrindSectionDone ends the
section. Rules run as the shipped AngelScript (as_subset); facts come from the cooked Hopscotch_BP, the original scripts, log 046
and the reports when present. Runtime is tested manually.
"""
import json
import math
import re
import unittest

import as_subset as subset
from helpers import REAL_GAME
from test_g6bs8w import PAKS, added, level, located, original, package, patched, script
from test_h8k526 import LATERAL, number_of
from test_j8e364 import LOGS, session_log
from test_spaced_out_sidescroller import body, source

import ue_assets

H = "Cake/LevelSpecific/Hopscotch/"
GRIND = H + "HopscotchGrindCheckActor.as"
CRUSHING = H + "CrushingNumberCubes.as"
TRIGGER = "Peanuts/Triggers/PlayerTrigger.as"
TRIGGER_BASE = "Peanuts/Triggers/HazeTriggerBase.as"
SPLINE = "Vino/Movement/Grinding/GrindSpline.as"
LEVEL = "Hopscotch_BP"
CUBE = "BP_HopscotchCrushingNumberCubes"
TILE = "BP_HopscotchPsycadelicNumberPlatform"

HOPSCOTCH = source("ItoHopscotch.as")
ENUMS = subset.enums(HOPSCOTCH)
NAMES = {key: re.search(r'const FString ' + key + r' = "([^"]+)";', HOPSCOTCH).group(1)
         for key in ("StationArrivalTrigger", "CowRideTrigger", "SectionDoneTrigger", "CowBlocker", "ExitRail")}
RULES, _ = subset.load(HOPSCOTCH, ["AnimalName", "CowRideDone", "CowRideBlock", "RopewayPointMissing", "GrindSectionConfirmed",
                                   "NextGrindStage", "GrindStageName", "CrossingEnd", "TraversalStep"], ENUMS,
                       scope={key: subset.Text(value) for key, value in NAMES.items()})
LIMITS = subset.constants(HOPSCOTCH)


def stage(name):
    return ENUMS["EItoGrindStage::" + name]


def end(name):
    return ENUMS["EItoCrossingEnd::" + name]


def cubes():
    return {n: a for n, a in level(LEVEL).actors.items() if a.cls == CUBE + "_C"}


def tiles():
    return {n: a for n, a in level(LEVEL).actors.items() if a.cls == TILE + "_C" and a.values.get("CrushingCubesToActivate")}


def short(path):
    return path.rsplit(".", 1)[-1]


def number(actor):
    return int(number_of(actor).replace("Hopscotch", ""))


def bound(actor, delegate="OnPlayerEnter"):
    """The level script lines of the handler the placed actor's delegate calls."""
    pkg = package(LEVEL)
    for i, export in enumerate(pkg.exports, 1):
        if export["name"] == actor and pkg.object_name(export["outer"]) == "PersistentLevel":
            (_, function), = pkg.values(i)[delegate]
            return function, script(LEVEL)[function]
    raise AssertionError(actor + " not placed")


def flat(location):
    return location[:2]


def stage_after(events):
    """Replays the grind actor's stage updates: (started, on rail, dead, at station, final, confirmed) per tick."""
    current = stage("NotStarted")
    seen = []
    for tick in events:
        current = RULES["NextGrindStage"](current, *tick)
        if not seen or seen[-1] != current:
            seen.append(current)
    return current, seen


class CubeTests(unittest.TestCase):
    def test_the_blueprint_default_number_is_one_so_no_crushing_cube_is_an_x(self):
        if not PAKS.is_dir():
            raise unittest.SkipTest("game paks not installed")
        path = "Nuts/Content/Blueprints/LevelSpecific/PlayRoom/Hopscotch/" + CUBE + ".uasset"
        pkg = ue_assets.Package(*ue_assets.read_asset(sorted(PAKS.glob("*.pak")), path))
        default = next(pkg.values(i) for i, e in enumerate(pkg.exports, 1) if e["name"] == "Default__" + CUBE + "_C")
        self.assertEqual(default["HopscotchNumber"], "EHopScotchNumber::Hopscotch01")
        self.assertEqual({n for n, a in cubes().items() if "HopscotchNumber" not in a.values}, {CUBE + "4", CUBE + "7"})
        self.assertNotIn(0, {number(a) for a in cubes().values()})

    def test_the_x_squares_are_the_cubes_own_stoppers_and_rise_with_them(self):
        text = original(CRUSHING)
        for side in ("LeftSideStopper", "RightSideStopper"):
            self.assertIn("UPROPERTY(DefaultComponent, Attach = CubeMesh)\n\tUStaticMeshComponent " + side + ";", text)
        stoppers = {n for n, a in cubes().items() if a.values.get("bLeftSideStopper") or a.values.get("bRightSideStopper")}
        self.assertEqual(len(stoppers), 15)
        self.assertTrue(cubes()[CUBE + "19"].values.get("bLeftSideStopper") and cubes()[CUBE + "19"].values.get("bRightSideStopper"))
        self.assertIn("CubeMesh.SetRelativeLocation(FMath::VLerp(CubeInitialLocation, TargetLiftLocation", text)

    def test_three_cubes_no_tile_lists_two_cows_and_a_bear_so_only_the_whole_sequence_opens_the_route(self):
        listed = {short(path) for tile in tiles().values() for path in tile.values["CrushingCubesToActivate"]}
        unlisted = set(cubes()) - listed
        self.assertEqual(len(cubes()), 19)
        self.assertEqual(unlisted, {CUBE + "9", CUBE + "15", CUBE + "17"})
        self.assertEqual({n: RULES["AnimalName"](number(cubes()[n])) for n in unlisted},
                         {CUBE + "9": "cow", CUBE + "15": "cow", CUBE + "17": "bear"})
        self.assertEqual({n.replace(CUBE, "") for n in cubes()}, {c for d in LATERAL.values() for c in d})

    def test_the_cow_of_report_4jpx6p_is_cube_9_on_the_first_route(self):
        lines = session_log("046")
        report = next(l for l in lines if "ITO-4JPX6P human=" in l)
        human = tuple(float(v) for v in re.search(r"at \((-?\d+), (-?\d+), (-?\d+)\)", report).groups())
        deaths = [tuple(float(v) for v in m.groups()) for l in lines for m in [re.search(r"Cody died at \((-?\d+), (-?\d+), (-?\d+)\)", l)] if m]
        cow = located(LEVEL, CUBE + "9")
        self.assertLess(abs(human[1] - cow[1]), 50.0)
        self.assertLess(human[0], cow[0])
        on_route_one = [d for d in deaths if abs(d[1] - cow[1]) < 50.0]
        self.assertEqual(len(on_route_one), 2)
        for death in on_route_one:
            nearest = min(cubes(), key=lambda n: math.dist(flat(located(LEVEL, n)), flat(death)))
            self.assertEqual(nearest, CUBE + "9")
            self.assertLess(math.dist(flat(cow), flat(death)), 300.0)
        self.assertEqual(LATERAL["BP_GrindSpline10"]["9"], min(v for k, v in LATERAL["BP_GrindSpline10"].items() if k in ("7", "8", "9")))
        self.assertTrue(any("individual obstacles left to avoid" in l and CUBE + "9 (animal 9, no tile lifts it)" in l for l in lines))

    def test_the_cow_at_the_second_station_exit_is_cube_19_on_the_exit_rail(self):
        self.assertEqual(min(LATERAL[NAMES["ExitRail"]], key=LATERAL[NAMES["ExitRail"]].get), "19")
        self.assertEqual(RULES["AnimalName"](number(cubes()[CUBE + "19"])), "cow")
        owners = {n for n, t in tiles().items() if any(short(p) == CUBE + "19" for p in t.values["CrushingCubesToActivate"])}
        self.assertEqual(owners, {TILE + "13"})
        self.assertEqual(number(tiles()[TILE + "13"]), 9)
        self.assertGreater(math.dist(flat(located(LEVEL, TILE + "13")), flat(located(LEVEL, NAMES["StationArrivalTrigger"]))), 8000.0)


class CubeModel:
    """LiftCube / CrushCube / MoveCubeWithLever of ACrushingNumberCubes with the solo hold; checked against the shipped text."""

    def __init__(self, solo=True):
        self.solo, self.activated, self.counter, self.held, self.up = solo, False, 0, False, False

    def lift(self):
        if not self.activated and self.counter == 0:
            self.activated, self.up = True, True
        else:
            self.counter += 1

    def crush(self):
        if self.held:
            return
        if self.activated and self.counter == 0:
            self.activated, self.up = False, False
        else:
            self.counter -= 1

    def lever(self, value):
        if self.held:
            return
        self.up = value >= 1.0

    def hold_open(self):
        if not self.solo:
            return
        self.held = True
        if self.activated:
            return
        self.counter = 0
        self.lift()


class HoldTests(unittest.TestCase):
    def test_the_model_is_the_shipped_code(self):
        text = patched(CRUSHING)
        crush = body(text, "void CrushCube(")
        self.assertLess(crush.index("if (bItoHeldOpen)\n            return;"), crush.index("if (bActivated && ActivationCounter == 0)"))
        self.assertIn("if (!bActivated && ActivationCounter == 0)\n        {\n            bActivated = true;", body(text, "void LiftCube("))
        self.assertIn("if (bItoHeldOpen)\n\t\t\treturn;", body(text, "void MoveCubeWithLever("))
        hold = body(text, "void ItoHoldOpen(")
        order = ['ItoSolo::ShouldAdapt(this, "GrindSection")', "bItoHeldOpen = true;", "if (bActivated)", "ActivationCounter = 0;", "NetLiftCube();"]
        self.assertEqual(sorted(order, key=hold.index), order)
        self.assertIn("void NetLiftCube()\n\t{\n\t\tLiftCube();", text)

    def test_no_later_event_lowers_a_held_cube(self):
        sequences = {
            "tile then leave": ["hold", "lift", "crush"],
            "tile first, held, leave": ["lift", "hold", "crush", "crush"],
            "extra crushes": ["hold"] + ["crush"] * 5,
            "lever": ["hold", "lever0"],
            "counter left by a stray crush": ["crush", "hold"],
            "land and leave twice": ["hold", "lift", "lift", "crush", "crush", "crush"],
        }
        for name, steps in sequences.items():
            cube = CubeModel()
            for step in steps:
                {"hold": cube.hold_open, "lift": cube.lift, "crush": cube.crush, "lever0": lambda: cube.lever(0.0)}[step]()
            self.assertTrue(cube.up and cube.activated, name)

    def test_co_op_cubes_still_fall_when_the_tile_is_left(self):
        cube = CubeModel(solo=False)
        cube.lift()
        cube.hold_open()
        cube.crush()
        self.assertFalse(cube.up)

    def test_open_means_lifted_end_collision_and_no_crushing(self):
        text = original(CRUSHING)
        self.assertEqual(text.count("!bActivated)\n\t\t\t\tKillPlayer(Player, DeathEffect);"), 2)
        self.assertIn("CubeMesh.SetCollisionResponseToAllChannels(ECollisionResponse::ECR_Block);", body(text, "void CrushTimelineFinished("))
        crushing = body(HOPSCOTCH, "bool CrushingOpen(")
        for needed in ("Cube.TargetLiftLocation", "Cube.bReversed", "Cube.CubeInitialLocation", "Cube.bActivated", "Cube.CubeMesh.RelativeLocation"):
            self.assertIn(needed, crushing)
        grind = patched(GRIND)
        self.assertIn("ItoHopscotch::CrushingOpen(Cube) && Cube.CubeMesh.IsCollisionEnabled()", body(grind, "bool ItoCubeOpen("))
        confirm = body(grind, "void ItoConfirmOpened(")
        self.assertLess(confirm.index("if (Open == ItoCubes.Num())"), confirm.index("ItoAuthority::Confirm(Result);"))
        self.assertIn("still down:", confirm)

    def test_any_animal_tile_or_rail_starts_the_attempt_and_holds_every_cube_of_the_level(self):
        text = patched(GRIND)
        start = body(text, "FString ItoAttemptStart(")
        self.assertIn("Tile.CrushingCubesToActivate.Num() == 0", start)
        self.assertEqual(len(tiles()), 9)
        self.assertEqual({number(t) for t in tiles().values()}, set(range(1, 10)))
        prepare = body(text, "void ItoPrepareRoute(")
        self.assertIn("ACrushingNumberCubes::StaticClass()", prepare)
        self.assertIn("Cube.ItoHoldOpen();", prepare)
        self.assertNotIn("CrushingCubesToActivate", prepare)
        self.assertIn("Cube.ItoHoldOpen();", body(text, "void ItoKeepOpen("))


class StationTests(unittest.TestCase):
    def test_only_the_cow_trigger_opens_the_second_station_exit(self):
        function, lines = bound(NAMES["CowRideTrigger"])
        joined = "\n".join(lines)
        self.assertIn("(BP_GrindSpline6_ExecuteUbergraph_Hopscotch_BP_RefProperty(), EnableGrinding())", joined)
        self.assertIn("(CowHoleBlocking_ExecuteUbergraph_Hopscotch_BP_RefProperty(), K2_DestroyActor())", joined)
        self.assertIn("((GameplayTrigger_GrindSectionDone_ExecuteUbergraph_Hopscotch_BP_RefProperty(), BrushComponent()), SetCollisionEnabled(=1()))", joined)
        enabling = [name for name, body_lines in script(LEVEL).items() if any("BP_GrindSpline6" in l and "EnableGrinding()" in l for l in body_lines)]
        self.assertEqual(enabling, [function])
        start = "\n".join(script(LEVEL)["Grind Section__ProgressPoint"])
        self.assertIn("(BP_GrindSpline6_ExecuteUbergraph_Hopscotch_BP_RefProperty(), DisableGrinding())", start)
        self.assertIn("((GameplayTrigger_GrindSectionDone_ExecuteUbergraph_Hopscotch_BP_RefProperty(), BrushComponent()), SetCollisionEnabled(=0()))", start)
        self.assertIn("bGrindingAllowed = true;", body(original(SPLINE), "void EnableGrinding("))

    def test_the_cow_trigger_lies_on_the_companions_route_not_the_humans(self):
        trigger = located(LEVEL, NAMES["CowRideTrigger"])
        station = located(LEVEL, NAMES["StationArrivalTrigger"])
        self.assertGreater(math.dist(flat(trigger), flat(station)), 9000.0)
        lines = session_log("046")
        human = [tuple(float(v) for v in m.groups()) for l in lines if "human Cody" in l or "Cody died at" in l or "Cody respawned at" in l
                 for m in [re.search(r"at \((-?\d+), (-?\d+), (-?\d+)\)", l)] if m]
        self.assertGreater(len(human), 10)
        self.assertGreater(min(math.dist(h, trigger) for h in human), 3000.0)
        self.assertFalse(any(NAMES["CowRideTrigger"] in l for l in lines))

    def test_the_arrival_trigger_and_the_four_tiles_mark_the_second_station(self):
        _, lines = bound(NAMES["StationArrivalTrigger"])
        joined = "\n".join(lines)
        self.assertIn("(DeathVolume_GrindSectionFailSafe_ExecuteUbergraph_Hopscotch_BP_RefProperty(), K2_DestroyActor())", joined)
        self.assertIn("(BP_GrindSpline4_ExecuteUbergraph_Hopscotch_BP_RefProperty(), DisableGrinding())", joined)
        station = located(LEVEL, NAMES["StationArrivalTrigger"])
        near = {n for n in tiles() if math.dist(flat(located(LEVEL, n)), flat(station)) <= LIMITS["StationReach"]}
        self.assertEqual(near, {TILE + s for s in ("_2", "10_7", "11_9", "12_11")})
        self.assertEqual({RULES["AnimalName"](number(tiles()[n])) for n in near}, {"frog", "sheep", "lion", "dog"})
        far = min(math.dist(flat(located(LEVEL, n)), flat(station)) for n in set(tiles()) - near)
        self.assertGreater(far, 3 * LIMITS["StationReach"])

    def test_report_vc2vpr_stands_at_the_second_station_with_your_turn_and_no_exit(self):
        path = LOGS / "puzzle_reports" / "ITO-VC2VPR" / "ITO-VC2VPR.json"
        if not path.is_file():
            raise unittest.SkipTest("report ITO-VC2VPR not present")
        context = json.loads(path.read_text(encoding="utf-8"))["context"]
        station = located(LEVEL, NAMES["StationArrivalTrigger"])
        for who in ("human", "companion"):
            where = tuple(float(v) for v in re.search(r"at \((-?\d+), (-?\d+), (-?\d+)\)", context[who]).groups())
            self.assertLess(math.dist(flat(where), flat(station)), LIMITS["StationReach"])
        self.assertIn("Cody at (15707, -31939, -58178)", context["human"])
        self.assertIn("BP_HopscotchPsycadelicNumberPlatform_2", context["companion"])
        lines = session_log("046")
        arrival = next(i for i, l in enumerate(lines) if "on stable ground " + TILE + "11_9" in l)
        report = next(i for i, l in enumerate(lines) if "ITO-VC2VPR requested" in l)
        self.assertLess(arrival, report)
        self.assertFalse(any(NAMES["ExitRail"] in l for l in lines))

    def test_the_trigger_runs_its_own_handler_for_the_companion(self):
        base = original(TRIGGER_BASE)
        self.assertIn("void NetTriggerEnter(AActor OtherActor)\n    {\n        EnterTrigger(OtherActor);", base)
        trigger = original(TRIGGER)
        self.assertIn("OnPlayerEnter.Broadcast(Cast<AHazePlayerCharacter>(Actor));", body(trigger, "void EnterTrigger("))
        self.assertIn("bool bTriggerForCody = true;", trigger)
        self.assertIn("bool bTriggerForMay = true;", trigger)
        pkg = package(LEVEL)
        values = next(pkg.values(i) for i, e in enumerate(pkg.exports, 1) if e["name"] == NAMES["CowRideTrigger"])
        self.assertFalse({"bTriggerForCody", "bTriggerForMay", "bEnabled"} & set(values))
        ride = body(patched(GRIND), "void ItoWatchRide(")
        for step in ("if (!bItoStation || bItoRideConfirmed", "ItoSolo::GetCompanion()", "!ItoCowRide.bEnabled || !ItoCowRide.ShouldTrigger(Companion)",
                     "ItoCowRide.NetTriggerEnter(Companion);", "ItoExitAllowed()", "!System::IsValid(ItoBlocker)",
                     "ItoSectionDone.BrushComponent.IsCollisionEnabled()", "ItoHopscotch::CowRideDone(bRail, bClear, bArmed)",
                     "ItoAuthority::Confirm(Result);", "ItoRideAttempts < ItoHopscotch::RideTries"):
            self.assertIn(step, ride)
        self.assertLess(ride.index("ItoCowRide.NetTriggerEnter(Companion);"), ride.index("ItoHopscotch::CowRideDone(bRail, bClear, bArmed)"))
        self.assertIn("ItoAuthority::Confirm(Result);", ride)

    def test_ride_rules(self):
        for rail in (False, True):
            for clear in (False, True):
                for armed in (False, True):
                    self.assertEqual(RULES["CowRideDone"](rail, clear, armed), rail and clear and armed)
                    block = RULES["CowRideBlock"](rail, clear, armed)
                    self.assertEqual("grinding not allowed" in block, not rail)
                    self.assertEqual("still blocks the passage" in block, not clear)
                    self.assertEqual("has no collision" in block, not armed)
        self.assertGreaterEqual(LIMITS["RideTries"], 2)

    def test_the_station_counts_from_a_tile_or_the_arrival_trigger(self):
        text = patched(GRIND)
        station = body(text, "bool ItoOnStation(")
        self.assertIn("ItoArrival.IsOverlappingActor(Human)", station)
        self.assertIn("Tile.ActorLocation.Distance(ItoArrival.ActorLocation) <= ItoHopscotch::StationReach", station)
        find = body(text, "void ItoFindSequence(")
        for handler in ("ItoArrivalEntered", "ItoCowRideEntered", "ItoSectionDoneEntered"):
            self.assertIn('.OnPlayerEnter.AddUFunction(this, n"' + handler + '");', find)
        self.assertIn("ItoSolo::IsHuman(Player)", body(text, "void ItoArrivalEntered("))


class StageTests(unittest.TestCase):
    def test_stage_rule(self):
        rule = RULES["NextGrindStage"]
        self.assertEqual(rule(stage("NotStarted"), False, True, False, False, False, False), stage("NotStarted"))
        self.assertEqual(rule(stage("NotStarted"), True, True, False, False, False, False), stage("Crossing"))
        self.assertEqual(rule(stage("Crossing"), True, False, True, False, False, False), stage("Failed"))
        self.assertEqual(rule(stage("Failed"), True, False, False, False, False, False), stage("Respawned"))
        self.assertEqual(rule(stage("Respawned"), True, False, False, False, False, False), stage("Respawned"))
        self.assertEqual(rule(stage("Crossing"), True, False, False, True, False, False), stage("Station"))
        self.assertEqual(rule(stage("Station"), True, True, False, False, False, False), stage("Crossing"))
        self.assertEqual(rule(stage("Crossing"), True, True, False, False, True, False), stage("FinalReached"))
        self.assertEqual(rule(stage("FinalReached"), True, False, True, False, True, False), stage("FinalReached"))
        self.assertEqual(rule(stage("FinalReached"), True, False, False, False, True, True), stage("Confirmed"))
        names = {RULES["GrindStageName"](stage(n)) for n in ("NotStarted", "Crossing", "Failed", "Respawned", "Station", "FinalReached", "Confirmed")}
        self.assertEqual(len(names), 7)

    def test_only_the_station_or_the_exit_end_a_rail_crossing_and_a_death_never_does(self):
        rule = RULES["CrossingEnd"]
        for name in ("NotStarted", "Crossing", "Failed", "Respawned", "Station", "FinalReached", "Confirmed"):
            self.assertEqual(rule(True, True, stage(name)), end("Died"), name)
            self.assertEqual(rule(True, False, stage(name)), end("Died"), name)
            self.assertEqual(rule(False, False, stage(name)), end("Crossed"), name)
        self.assertEqual(rule(False, True, stage("Station")), end("Station"))
        self.assertEqual(rule(False, True, stage("FinalReached")), end("Exit"))
        self.assertEqual(rule(False, True, stage("Confirmed")), end("Exit"))
        for name in ("NotStarted", "Crossing", "Respawned"):
            self.assertEqual(rule(False, True, stage(name)), end("Left"), name)

    def test_log_046_four_deaths_were_logged_as_crossings_and_replay_as_failures(self):
        lines = session_log("046")
        start = located(LEVEL, "Checkpoint9")
        died = [i for i, l in enumerate(lines) if "[Health]" in l and "Cody died at" in l]
        self.assertEqual([re.search(r"#(\d+)", lines[i]).group(1) for i in died], ["00093", "00122", "00193", "00231"])
        for index in died:
            window = lines[index:index + 8]
            respawn = next(l for l in window if "Cody respawned at" in l)
            where = tuple(float(v) for v in re.search(r"at \((-?\d+), (-?\d+), (-?\d+)\)", respawn).groups())
            self.assertLess(math.dist(flat(where), flat(start)), 200.0)
            self.assertTrue(any("crossing of the grind rails completed" in l for l in window), index)
            current, seen = stage_after([(True, True, False, False, False, False), (True, False, True, False, False, False),
                                         (True, False, False, False, False, False)])
            self.assertEqual(seen, [stage("Crossing"), stage("Failed"), stage("Respawned")])
            self.assertEqual(RULES["CrossingEnd"](True, True, current), end("Died"))

    def test_log_046_the_second_station_is_intermediate(self):
        lines = session_log("046")
        arrival = next(l for l in lines if "crossing of the grind rails completed" in l and TILE + "11_9" in l)
        self.assertIn("Hopscotch grind rails crossed", lines[lines.index(arrival) + 1])
        current, seen = stage_after([(True, True, False, False, False, False), (True, False, False, True, False, False)])
        self.assertEqual(current, stage("Station"))
        self.assertEqual(RULES["CrossingEnd"](False, True, current), end("Station"))
        self.assertNotEqual(RULES["CrossingEnd"](False, True, current), end("Exit"))

    def test_the_whole_section_replays_to_the_original_progression(self):
        ticks = [(False, False, False, False, False, False), (True, False, False, False, False, False),
                 (True, True, False, False, False, False), (True, False, True, False, False, False),
                 (True, False, False, False, False, False), (True, True, False, False, False, False),
                 (True, False, False, True, False, False), (True, True, False, False, False, False),
                 (True, True, False, False, True, False), (True, False, False, False, True, True)]
        current, seen = stage_after(ticks)
        self.assertEqual(seen, [stage(n) for n in ("NotStarted", "Crossing", "Failed", "Respawned", "Crossing", "Station", "Crossing",
                                                    "FinalReached", "Confirmed")])
        self.assertEqual(current, stage("Confirmed"))

    def test_the_companion_claim_holds_through_a_death_and_settles_without_a_confirmation(self):
        watch = body(HOPSCOTCH, "bool WatchTraversal(")
        self.assertLess(watch.index("State.bClaimed && !State.bCrossingFailed && IsPlayerDead(Human)"), watch.index("TraversalStep("))
        self.assertIn("SettleCrossing(State, Human, Companion, Floor);", watch)
        self.assertIn('if (Kind == "grind rails")\n\t\t\tState.bRode = true;', watch)
        self.assertEqual(RULES["TraversalStep"](True, False, False, 0.0), ENUMS["EItoTraversalStep::Hold"])
        settle = body(HOPSCOTCH, "void SettleCrossing(")
        self.assertIn("CrossingEnd(State.bCrossingFailed, State.bRode, State.GrindStage)", settle)
        self.assertLess(settle.index("EItoCrossingEnd::Died)\n\t\t\tAbandon("), settle.index("Finish("))
        self.assertIn("EItoCrossingEnd::Left)\n\t\t\tAbandon(", settle)
        abandon = body(HOPSCOTCH, "void Abandon(")
        self.assertNotIn("Confirm", abandon)
        self.assertIn("ItoAuthority::Release(Owner", abandon)
        start = body(HOPSCOTCH, "void Start(")
        self.assertIn("State.bCrossingFailed = false;", start)
        self.assertIn("State.bRode = false;", start)

    def test_the_grind_actor_publishes_the_stage_and_resets_it_with_the_level(self):
        text = patched(GRIND)
        self.assertIn("ItoResetStage();", body(text, "void BeginPlay("))
        self.assertIn("State.GrindStage = EItoGrindStage::NotStarted;", body(text, "void ItoResetStage("))
        update = body(text, "void ItoUpdateStage(")
        self.assertIn("ItoHopscotch::NextGrindStage(State.GrindStage, bItoAttempt, Rail != nullptr, IsPlayerDead(Human),", update)
        self.assertIn("ItoOnStation(Human), bItoFinal, bItoConfirmed);", update)
        self.assertIn("if (Next == State.GrindStage)\n\t\t\treturn;", update)


class ProgressionTests(unittest.TestCase):
    def test_the_level_chain_from_the_section_end_to_the_classroom(self):
        _, lines = bound(NAMES["SectionDoneTrigger"])
        joined = "\n".join(lines)
        self.assertIn("(GrindSectionCompleted(), ())", joined)
        self.assertIn("ActivateProgressPoint((), ='/Game/Maps/PlayRoom/Hopscotch/Hopscotch_BP##Closet'(), ())", joined)
        closet = "\n".join(script(LEVEL)["Closet__ProgressPoint"])
        self.assertIn("PrepareProgressPoint((), ='/Game/Maps/PlayRoom/Hopscotch/Hopscotch_BP##Coathanger Ropeway'()", closet)
        coathanger = "\n".join(script(LEVEL)["Coathanger Ropeway__ProgressPoint"])
        self.assertIn("Hopscotch_Homework_BP##HomeWorkSection", coathanger)
        for point in ("Closet (PlayRoom/Hopscotch)", "Coathanger Ropeway (PlayRoom/Hopscotch)", "HomeWorkSection (PlayRoom/Hopscotch)",
                      "MINIGAME_ThrowingHoops (PlayRoom/Hopscotch)"):
            self.assertTrue(RULES["GrindSectionConfirmed"](subset.Text(point)), point)
        for point in ("Grind Section (PlayRoom/Hopscotch)", "Fidget Spinners (PlayRoom/Hopscotch)", ""):
            self.assertFalse(RULES["GrindSectionConfirmed"](subset.Text(point)), point)

    def test_the_patch_confirms_the_exit_from_the_levels_own_trigger_and_never_writes_progress(self):
        text = patched(GRIND)
        done = body(text, "void ItoSectionDoneEntered(")
        self.assertIn("ItoSolo::IsHuman(Player)", done)
        self.assertIn("bItoFinal = true;", done)
        progress = body(text, "void ItoWatchProgress(")
        self.assertLess(progress.index("if (!bItoFinal || bItoConfirmed)"), progress.index("Progress::DebugGetActiveProgressPoint()"))
        self.assertIn("ItoHopscotch::GrindSectionConfirmed(Active)", progress)
        for forbidden in ("ActivateProgressPoint", "PrepareProgressPoint", "SaveAtProgressPoint", "Save::", "TeleportActor",
                          "SetActorLocation", "K2_DestroyActor", "DestroyActor", "EnableGrinding", "SetCollisionEnabled", "bGrindingAllowed ="):
            self.assertNotIn(forbidden, added(GRIND))
            self.assertNotIn(forbidden, added(CRUSHING))

    def test_the_t8f392_ropeway_fallback_stays(self):
        ropeway = patched(H + "RopewayActor.as")
        self.assertIn("ItoHopscotch::RopewayPointMissing(Active)", ropeway)
        self.assertIn("Progress::ActivateProgressPoint(ItoHopscotch::CoathangerRopeway, true);", ropeway)


class SoloScopeTests(unittest.TestCase):
    def test_either_character_any_options_and_co_op_unchanged(self):
        for code in (added(GRIND), added(CRUSHING), HOPSCOTCH):
            for forbidden in ("Game::GetCody()", "Game::GetMay()", "ItoConfig::", "ItoAssist::", "ShouldAdaptOnRequest", "IsCody()", "IsMay()"):
                self.assertNotIn(forbidden, code)
        text = patched(GRIND)
        run = body(text, "void ItoOpenRailObstacles(")
        self.assertLess(run.index('!ItoSolo::ShouldAdapt(this, "GrindSection")'), run.index("ItoFindSequence();"))
        for handler in ("void ItoCowRideEntered(", "void ItoSectionDoneEntered(", "void ItoArrivalEntered("):
            self.assertIn('ItoSolo::ShouldAdapt(this, "GrindSection")', body(text, handler))
        self.assertIn("ItoSolo::GetHuman()", run)

    def test_restart_from_checkpoint_rebuilds_the_closed_exit_and_the_patch_reopens_it(self):
        start = "\n".join(script(LEVEL)["Grind Section__ProgressPoint"])
        self.assertIn("(Checkpoint9_ExecuteUbergraph_Hopscotch_BP_RefProperty(), TeleportPlayerToCheckpoint(", start)
        text = patched(GRIND)
        for field in ("bool bItoAttempt = false;", "bool bItoStation = false;", "bool bItoRideSent = false;", "bool bItoRideConfirmed = false;",
                      "bool bItoFinal = false;", "bool bItoSequenceFound = false;"):
            self.assertIn(field, text)

    def test_no_temporaries_ternaries_or_shadowing_in_the_new_code(self):
        for code in (added(GRIND), added(CRUSHING)):
            stripped = "\n".join(re.sub(r"//.*", "", line) for line in code.splitlines())
            self.assertNotIn("?", stripped)
            self.assertIsNone(re.search(r"\bFString Name\b|\bAActor Name\b|\bconst FString Name =", stripped))
        self.assertIsNone(re.search(r'"\s*\+\s*\(\w+ [!=]= ', added(GRIND)))


if __name__ == "__main__":
    unittest.main()
