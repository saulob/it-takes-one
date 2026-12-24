"""Campaign simplification (K7E482): the Cuckoo Clock tutorial timing door, the Clock Town draw bridge lock and clock hands, the
Clockwork forest crossing plates, the Moon Baboon pipe plates, the Snow Globe paired magnet levers, and the side content that
needs no adaptation (drawing toy, radio, Shed grind wheel).

Level and Blueprint pins read the cooked game; mirrors follow the original rules with the solo change. Runtime is tested manually.
"""
import math
import re
import unittest

from helpers import REAL_GAME, patcher
from test_spaced_out_sidescroller import body, diff_of, original, patched, placed

import mechanism_catalog as mc
import ue_assets
import ue_kismet

PAKS = REAL_GAME / "Nuts" / "Content" / "Paks"
SCRIPTS = REAL_GAME / "Nuts" / "Script"
MAPS = "Nuts/Content/Maps/"
TUTORIAL = MAPS + "Clockwork/Outside/Clockwork_Tutorial_BP.umap"
CLOCK_TOWN = MAPS + "Clockwork/Outside/Clockwork_ClockTown_BP.umap"
FOREST = MAPS + "Clockwork/Outside/Clockwork_Forest_LeftPuzzle_BP.umap"
LASER_GAME = MAPS + "PlayRoom/Spacestation/SpaceStation_LaserGame_BP.umap"
MOON_BABOON = MAPS + "PlayRoom/Spacestation/SpaceStation_MoonBaboon_BP.umap"
LAKE = MAPS + "SnowGlobe/Lake/Snowglobe_Lake_BP.umap"
TOWN = MAPS + "SnowGlobe/Town/SnowGlobe_Town_BP.umap"
TOWN_GATE = MAPS + "SnowGlobe/Forest/SnowGlobe_Forest_TownGate_BP.umap"
BIG_WHEEL = MAPS + "SnowGlobe/Town/SnowGlobe_Town_BigWheelPackage_BP.umap"
HOPSCOTCH = MAPS + "PlayRoom/Hopscotch/Hopscotch_BP.umap"
CONCERT = MAPS + "Music/ConcertHall/Music_ConcertHall_BP.umap"
GRIND = MAPS + "Shed/Main/Main_Grindsection_BP.umap"
BLUEPRINTS = "Nuts/Content/Blueprints/LevelSpecific/"
TIMING_DOOR = BLUEPRINTS + "Clockwork/Actors/BP_PressurePlateTimingDoor.uasset"
CLOCK = BLUEPRINTS + "Clockwork/Actors/BP_RealLifeClockOutOfSync.uasset"
LAKE_LEVER = BLUEPRINTS + "SnowGlobe/Swimming/UnderwaterMechanics/BP_SnowGlobe_LakeLever.uasset"
TOWN_LEVER = BLUEPRINTS + "SnowGlobe/Town/BP_SnowGlobe_TownDoorLever.uasset"
GRIND_WHEEL = BLUEPRINTS + "Shed/GrindSection/BP_ShedGrindWheel.uasset"
LEVER = "Cake/LevelSpecific/Clockwork/LeaveCloneMechanic/TeleportableThreeShotInteraction.as"
LOCK = "Cake/LevelSpecific/Clockwork/ClockTown/ClockTownDrawBridgeLock.as"
CLOCK_VALVE = "Cake/LevelSpecific/Clockwork/ClockTown/RealLifeClockOutOfSyncValve.as"
PLATE = "Vino/PressurePlate/PressurePlate.as"
ROTATING = "Vino/LevelSpecific/Snowglobe/SnowGlobeMagnetRotatingComponent.as"
PATCHES = (LEVER, LOCK, PLATE, ROTATING)

_LEVELS = {}
_SCRIPTS = {}


def require_game():
    if not PAKS.is_dir() or not SCRIPTS.is_dir():
        raise unittest.SkipTest("game not installed")


def level(path):
    """Bound level-script events of a cooked level."""
    require_game()
    if path not in _LEVELS:
        package = ue_assets.Package(*ue_assets.read_asset(sorted(PAKS.glob("*.pak")), path))
        _LEVELS[path] = mc.analyze(package, path, mc.script_broadcasts(SCRIPTS))
    return _LEVELS[path]


def effects(path, actor, delegate):
    return [(e.target, e.member) for ev in level(path).events if ev.actor == actor and ev.delegate == delegate for e in ev.effects]


def fmt(expr, depth=0):
    if depth > 9 or not isinstance(expr, ue_kismet.Expr):
        return repr(expr)
    value = f"={expr.value!r}" if expr.value not in (None, "") else ""
    return f"{expr.name}{value}(" + ", ".join(fmt(child, depth + 1) for child in expr.children) + ")"


def blueprint(path, function):
    """Decoded statements of one Blueprint function, one formatted line each."""
    require_game()
    if path not in _SCRIPTS:
        package = ue_assets.Package(*ue_assets.read_asset(sorted(PAKS.glob("*.pak")), path))
        _SCRIPTS[path] = mc.LevelScript(package, path.rsplit("/", 1)[-1].rsplit(".", 1)[0])
    script = _SCRIPTS[path]
    statements = script.statements(function)
    entry = ue_kismet.ubergraph_entry(statements)
    if entry and script.ubergraph:
        statements = ue_kismet.reachable(script.statements(script.ubergraph), entry[1])
    return [fmt(statement) for statement in statements]


def location(path, name):
    return placed(path)[name][2][2]


def flat(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


# ---------------------------------------------------------------- Cuckoo Clock tutorial timing door (4:00-5:40)

class Door:
    """BP_PressurePlateTimingDoor: open while both levers are active; a lever let go closes it 1.5 s later; the button beyond it
    clears that timer, opens it and sets PuzzleDone 0.9 s later, after which Check does nothing."""

    def __init__(self):
        self.active, self.open, self.reverse_at, self.done_at = set(), False, None, None

    def done(self, t):
        return self.done_at is not None and t >= self.done_at

    def check(self, t):
        if self.done(t):
            return
        if self.active == {1, 2}:
            self.open, self.reverse_at = True, None
        else:
            self.reverse_at = t + 1.5

    def lever(self, t, which, held):
        (self.active.add if held else self.active.discard)(which)
        self.check(t)

    def button(self, t):
        self.reverse_at, self.open, self.done_at = None, True, t + 0.9

    def at(self, t):
        if self.reverse_at is not None and t >= self.reverse_at:
            self.open, self.reverse_at = False, None
        return self.open


def run_door(events, end=20.0):
    door = Door()
    for t, action in sorted(events, key=lambda e: e[0]):
        door.at(t)
        action(door, t)
    return door.at(end)


class TutorialDoorTests(unittest.TestCase):
    def test_the_door_needs_both_levers_and_the_crossing_players_button(self):
        self.assertEqual({n for n, (cls, _, _) in placed(TUTORIAL).items() if cls == "BP_ClockThreeShotLever_C"},
                         {"BP_ClockThreeShotLever2", "BP_ClockThreeShotLever_2"})
        door = placed(TUTORIAL)["BP_PressurePlateTimingDoor_2"][1]
        self.assertTrue(door["ClockThreeShotLever1"].endswith("BP_ClockThreeShotLever2"))
        self.assertTrue(door["ClockThreeShotLever2"].endswith("BP_ClockThreeShotLever_2"))
        self.assertIn(("BP_PressurePlateTimingDoor_2", "ButtonPressed"),
                      effects(TUTORIAL, "BP_ClockworkOneShotButton_2", "OnButtonPressed"))
        check = "\n".join(blueprint(TIMING_DOOR, "Check"))
        self.assertRegex(check, r"BooleanAND\(.*ClockThreeShotLever1.*Active.*ClockThreeShotLever2.*Active")
        self.assertRegex(check, r"K2_SetTimerDelegate\(.*=1\.5\(")
        self.assertIn("PuzzleDone", check)

    def test_one_pull_alone_never_opens_the_door(self):
        pull_then_let_go = [(0.0, lambda d, t: None), (0.5, lambda d, t: d.lever(t, 1, True)), (3.0, lambda d, t: d.lever(t, 1, False))]
        self.assertFalse(run_door(pull_then_let_go), "alone, one pull never opens the door")
        both = [(0.5, lambda d, t: d.lever(t, 1, True)), (1.0, lambda d, t: d.lever(t, 2, True)), (2.0, lambda d, t: d.lever(t, 2, False))]
        self.assertFalse(run_door(both), "co-op: the door closes 1.5 s after a lever is let go unless the crossing player presses")
        self.assertTrue(run_door(both + [(2.5, lambda d, t: d.button(t))]), "May's press beyond the door opens it for good")

    def test_the_patch_leaves_the_crossing_and_the_button_to_may(self):
        text = patched(LEVER)
        self.assertIn('const FString ItoDoorButton = "BP_ClockworkOneShotButton_2";', text)
        self.assertIn("Super::OnTriggerComponentActivated(Trigger, Player);\n\t\tItoWatchPull(Player);",
                      body(text, "void OnTriggerComponentActivated("))
        watch = body(text, "private void ItoWatchPull(")
        self.assertIn("!ItoSolo::IsSessionActive() || !ItoCoop::Simplifies(this, ItoFamily)", watch)
        self.assertIn('OnEndBlendingOut.AddUFunction(this, n"ItoOnLetGo");', watch)
        self.assertIn('ItoButton.IsInteractionDisabledForReason(n"Used")', body(text, "bool ItoDoorOpened("))
        for gone in ("ItoPressDoorButton", "ButtonPressed(Human", "DisableInteraction(n\"Used\")", "SetTimer"):
            self.assertNotIn(gone, text, "F4C8A2: the human's pull no longer presses May's button")
        for gone in ("TeleportActor", "EnterSeat", "NetCancelThreeShots", "ItoHandOver"):
            self.assertNotIn(gone, text, "the companion is no longer seated on a lever")
        button = original("Vino/Buttons/OneShotButton.as")
        self.assertIn("OnButtonPressed.Broadcast();", body(button, "void ButtonPressed("))


# ---------------------------------------------------------------- Clock Town draw bridges (16:40-18:40) and clock hands (18:40-20:00)

class Bridges:
    def __init__(self, lowered_time):
        self.lowered_time, self.down_until = lowered_time, {}

    def pound(self, t, bridge):
        self.down_until[bridge] = t + self.lowered_time

    def all_down(self, t, count=2):
        return sum(1 for until in self.down_until.values() if until > t) == count


class DrawBridgeLockTests(unittest.TestCase):
    def test_the_lock_closes_through_its_original_path_once_one_player_lowered_both(self):
        text = patched(LOCK)
        rule = body(text, "private void ItoLockOnceAllLowered(")
        self.assertIn('ItoCoop::Simplifies(this, "ClockworkDrawBridge")', rule)
        self.assertIn("if (CurBridge == nullptr || !CurBridge.bLowered)\n\t\t\t\treturn;", rule)
        self.assertLess(rule.index("TimeIsChanging(0.f);"), rule.index("FullyReversed();"))
        self.assertIn("TimeControlComp.ItoNearRadius = 0.f;", rule)
        self.assertNotIn("bItoRequested", text, "the companion Cody no longer holds the lock")
        fully = body(original(LOCK), "void FullyReversed(")
        self.assertIn("CurBridge.LockBridge();", fully)
        self.assertIn("PermanentlyLock();", fully)
        self.assertIn("OnBridgePermanentlyLocked.Broadcast();", body(original(LOCK), "void PermanentlyLock("))

    def test_one_player_walking_between_the_pads_gets_both_bridges_down(self):
        for lowered, expected in ((4.0, False), (15.0, True)):
            bridges = Bridges(lowered)
            bridges.pound(0.0, "left")
            bridges.pound(6.0, "right")
            self.assertEqual(bridges.all_down(6.1), expected, lowered)
        locks = [values for cls, values, _ in placed(CLOCK_TOWN).values() if cls.endswith("DrawBridgeLock_C")]
        self.assertTrue(locks)
        for values in locks:
            self.assertEqual(len(values["Bridges"]), 2)


class Clock:
    """BP_RealLifeClockOutOfSync: a held hand moves 0.2 of a turn a second; Idle keeps it; Automatic runs it to real time + half a
    turn. Both hands within 30 degrees of the real time for 1.35 s start the couple."""

    def __init__(self, real_minute=0.3, real_hour=0.7, released="Idle"):
        self.alpha = {"minute": 0.0, "hour": 0.0}
        self.real = {"minute": real_minute, "hour": real_hour}
        self.released, self.timer, self.solved = released, 0.0, False

    def near(self, hand):
        delta = abs(self.alpha[hand] - self.real[hand]) % 1.0
        return min(delta, 1.0 - delta) * 360.0 <= 30.0

    def step(self, dt, held=None, direction=1):
        for hand in self.alpha:
            if hand == held:
                self.alpha[hand] = (self.alpha[hand] + direction * 0.2 * dt) % 1.0
            elif self.released == "Automatic":
                self.alpha[hand] = (self.real[hand] + 0.5) % 1.0
        if self.near("minute") and self.near("hour"):
            self.timer += dt
            self.solved = self.solved or self.timer >= 1.35
        else:
            self.timer = 0.0

    def set_hand(self, hand, dt=0.05):
        for _ in range(400):
            if self.near(hand) and abs(self.alpha[hand] - self.real[hand]) < 0.02:
                return
            self.step(dt, held=hand)


class ClockSyncTests(unittest.TestCase):
    def test_the_blueprint_condition(self):
        compare = "\n".join(blueprint(CLOCK, "CompareFakeAndRealTime"))
        self.assertRegex(compare, r"NearlyEqual_FloatFloat\(FakeTimeMinuteDegree\(\), RealTimeMinuteDegree\(\), =30\.0\(\)\)")
        self.assertRegex(compare, r"NearlyEqual_FloatFloat\(FakeTimeHourDegree\(\), RealTimeHourDegree\(\), =30\.0\(\)\)")
        self.assertRegex(compare, r"GreaterEqual_FloatFloat\(CorrectTimer\(\), =1\.35")
        self.assertIn("DoCorrection()", compare)
        rotate = "\n".join(blueprint(CLOCK, "UpdateRotationAlpha"))
        self.assertEqual(sorted(set(re.findall(r"RotationDirection\(\), =(\d)\(\)", rotate))), ["1", "2"],
                         "only Clockwise and CounterClockwise move a hand; Idle keeps it")
        self.assertEqual(rotate.count("Multiply_FloatFloat(Delta(), =0.2"), 4)
        completion = effects(CLOCK_TOWN, "BP_RealLifeClockOutOfSync2_2", "StartMovingCouple")
        self.assertEqual(sum(1 for _, member in completion if member == "DisableValve"), 2, completion)

    def test_one_player_sets_both_hands_in_turn(self):
        solo = Clock(released="Idle")
        solo.set_hand("minute")
        solo.set_hand("hour")
        for _ in range(40):
            solo.step(0.05)
        self.assertTrue(solo.solved)
        coop_rules = Clock(released="Automatic")
        coop_rules.set_hand("minute")
        coop_rules.set_hand("hour")
        for _ in range(40):
            coop_rules.step(0.05)
        self.assertFalse(coop_rules.solved, "unpatched, a released hand runs half a turn away")
        self.assertIn('ItoCoop::Simplifies(this, "ClockSyncValve")', body(patched(CLOCK_VALVE), "bool ItoKeepsHandStill("))


# ---------------------------------------------------------------- pressure plates: forest crossing (28:20-33:00) and Moon Baboon pipes

def crossing_hold(human, platform, held, reach=1800.0, release=2400.0):
    distance = flat(human, platform)
    return distance < (release if held else reach)


class ForestCrossingTests(unittest.TestCase):
    PAIRS = {"BP_PressurePlate1": "BP_DisappearingTimePlatform7", "BP_PressurePlate2": "BP_DisappearingTimePlatform8"}

    def test_each_plate_gives_one_far_track_platform_its_type(self):
        for plate, platform in self.PAIRS.items():
            for delegate in ("OnPressurePlateActivated", "OnPressurePlateDeactivated"):
                self.assertIn((platform, "ChangeType"), effects(FOREST, plate, delegate), (plate, delegate))
        text = patched(PLATE)
        names = body(text, "FString ItoCrossingPlatformName(")
        for plate, platform in self.PAIRS.items():
            self.assertIn(f'if (Plate == "{plate}")\n\t\t\treturn "{platform}";', names)
        self.assertIn("BP_PressurePlate2", placed(LASER_GAME))
        self.assertNotIn("BP_DisappearingTimePlatform8", placed(LASER_GAME), "the laser plate of the same name gets no crossing hold")

    def test_the_plate_is_held_while_the_human_crosses_and_never_from_the_plates(self):
        actors = placed(FOREST)
        x = location(FOREST, "BP_DisappearingTimePlatform7")[0]
        track = [n for n, (cls, _, _) in actors.items() if cls == "BP_DisappearingTimePlatform_C" and abs(location(FOREST, n)[0] - x) < 50]
        self.assertGreaterEqual(len(track), 4)
        for plate, platform in self.PAIRS.items():
            target = location(FOREST, platform)
            self.assertGreater(flat(location(FOREST, plate), target), 2400.0, "standing on the plate is not a crossing")
            held = False
            for y in range(10600, 3700, -50):
                human = (x, y)
                held = crossing_hold(human, target, held)
                if flat(human, target) < 750.0:
                    self.assertTrue(held, (plate, y))
        rule = body(patched(PLATE), "void ItoHoldForCrossing(")
        self.assertIn('ItoCoop::Simplifies(this, "PressurePlateCrossing")', rule)
        self.assertIn("!ActorsOnPlate.Contains(Human) && ItoCoop::IsAvailable(Human)", rule)
        self.assertIn("Offset.Z = 0.f;", rule)
        self.assertIn("ItoHoldForCompanion(Companion, bHold)", rule)


def reachable_pipes(latch):
    """States (a, b) of the two pipes, quarter turns, reachable by one player. With the latch a plate stays pressed (its pipe
    locked) until the human steps on the other plate; without it the pound button is too far from the plates to stand on one."""
    seen, frontier = {(0, 0)}, [(0, 0)]
    while frontier:
        a, b = frontier.pop()
        moves = [((a + 1) % 4, (b + 1) % 4)]
        if latch:
            moves += [(a, (b + 1) % 4), ((a + 1) % 4, b)]
        for state in moves:
            if state not in seen:
                seen.add(state)
                frontier.append(state)
    return seen


class PipePlateTests(unittest.TestCase):
    SUFFIXES = ("Bottomleft", "TopRight")

    def test_each_plate_locks_the_pipe_under_it(self):
        for suffix in self.SUFFIXES:
            plate, pipe = "BP_PressurePlate_" + suffix, "BP_SpaceTurnablePipe_" + suffix
            self.assertLess(flat(location(MOON_BABOON, plate), location(MOON_BABOON, pipe)), 1.0)
            self.assertIn((pipe, "LockPipe"), effects(MOON_BABOON, plate, "OnPressurePlateActivated"))
            self.assertIn((pipe, "UnlockPipe"), effects(MOON_BABOON, plate, "OnPressurePlateDeactivated"))
            self.assertGreater(flat(location(MOON_BABOON, plate), location(MOON_BABOON, "BP_GroundPoundButton_TurnablePipes")), 1000.0)

    def test_one_player_reaches_every_pipe_state_with_the_switching_latch(self):
        self.assertEqual(len(reachable_pipes(latch=False)), 4)
        self.assertEqual(len(reachable_pipes(latch=True)), 16)
        text = patched(PLATE)
        self.assertIn('ItoMechanisms::LevelActor(this, Own.Replace("BP_PressurePlate_", "BP_SpaceTurnablePipe_"))', body(text, "void ItoFindSoloRole("))
        anchor = body(text, "bool ItoHasLatchAnchor(")
        self.assertIn("ItoPowerCore != nullptr ? ItoPowerCore : ItoPipe", anchor)
        self.assertIn("if (!ItoHasLatchAnchor() || !bActiveControl)", body(text, "bool ItoLatchForHuman("))
        self.assertIn("ItoHasLatchAnchor() && !ItoHumanOnPartnerPlate(Human)", body(text, "void ItoCheckLatch("))
        partner = body(text, "bool ItoHumanOnPartnerPlate(")
        self.assertIn('"BP_PressurePlate_TopRight" : "BP_PressurePlate_Bottomleft"', partner)
        self.assertIn("Plate.ActorsOnPlate.Contains(Human)", partner)
        non_core = {n for n, (cls, _, _) in placed(MOON_BABOON).items() if cls == "BP_PressurePlate_C"} - {
            values["AttachedPressurePlate"].rsplit(".", 1)[-1] for cls, values, _ in placed(MOON_BABOON).values() if cls == "BP_MoonBaboonPowerCore_C"}
        self.assertEqual(non_core, {"BP_PressurePlate_" + s for s in self.SUFFIXES}, "only the pipe plates gain the latch")


# ---------------------------------------------------------------- Snow Globe paired magnet levers

def lever_rest(released_at, latch, lower=-90.0, target=0.0, margin=10.0):
    if latch and abs(released_at - lower) < margin and abs(lower - target) > margin:
        return lower
    return target


class MagnetLeverTests(unittest.TestCase):
    CLASSES = {"BP_SnowGlobe_LakeLever_C", "BP_SnowGlobe_TownDoorLever_C", "BP_SnowGlobe_BigWheel_Lever_C"}

    def test_the_levers_are_ready_only_at_the_lower_bound(self):
        for path in (LAKE_LEVER, TOWN_LEVER):
            tick = "\n".join(blueprint(path, "ReceiveTick"))
            self.assertRegex(tick, r"Subtract_FloatFloat\(CallFunc_Abs_ReturnValue\(\), Threshold\(\)\)", path)
            self.assertIn("OnReady", tick, path)
        counts = {}
        for path in (LAKE, TOWN, TOWN_GATE, BIG_WHEEL):
            for cls, _, _ in placed(path).values():
                if cls in self.CLASSES:
                    counts[cls] = counts.get(cls, 0) + 1
        self.assertEqual(counts, {"BP_SnowGlobe_LakeLever_C": 4, "BP_SnowGlobe_TownDoorLever_C": 4, "BP_SnowGlobe_BigWheel_Lever_C": 2})

    def test_one_player_leaves_both_levers_ready(self):
        coop = [lever_rest(-88.0, latch=False), lever_rest(-88.0, latch=False)]
        solo = [lever_rest(-88.0, latch=True), lever_rest(-88.0, latch=True)]
        self.assertEqual(coop, [0.0, 0.0], "unpatched, a released lever springs back before the other is pulled")
        self.assertEqual(solo, [-90.0, -90.0])
        self.assertEqual(lever_rest(-60.0, latch=True), 0.0, "only a lever let go at its bound stays")
        text = patched(ROTATING)
        names = body(text, "bool ItoIsPairedLever(")
        for cls in self.CLASSES:
            self.assertIn(f'"{cls}"', names)
        latch = body(text, "float ItoLatchTarget(")
        self.assertIn('if (bInfluenced || !ItoCoop::Simplifies(Owner, "MagnetLeverLatch"))', latch)
        self.assertIn("bItoLatched = false;\n\t\t\treturn Target;", latch)
        self.assertIn("FMath::Abs(Bound - Target) > ItoLatchMargin && FMath::Abs(Rotation.Value - Bound) < ItoLatchMargin",
                      body(text, "bool ItoNearBound("))
        self.assertIn("if (bItoLatchingLever)\n\t\t\tClampedTargetRotation = ItoLatchTarget(ClampedTargetRotation);\n\t\tRotation.AddAcceleration(Force);",
                      body(text, "void Tick("))


# ---------------------------------------------------------------- side content and the Shed grind wheel: no adaptation needed

class NoDependencyTests(unittest.TestCase):
    def test_drawing_toy_and_radio_have_no_completion(self):
        for rel in ("Cake/LevelSpecific/Music/LevelMechanics/Classic/SideContent/DrawingToy.as",
                    "Cake/LevelSpecific/Music/LevelMechanics/Classic/SideContent/OldRadio.as"):
            text = original(rel)
            self.assertNotRegex(text, r"\bevent void\b|\.Broadcast\(", rel)
        toy = [ev.delegate for ev in level(HOPSCOTCH).events if "DrawingToy" in ev.actor]
        self.assertTrue(set(toy) <= {"OnExit"}, toy)
        radio = [ev for ev in level(CONCERT).events if "RadioFrequency" in ev.actor or "RadioVolume" in ev.actor]
        self.assertEqual(radio, [])

    def test_any_player_starts_the_grind_wheel(self):
        start = "\n".join(blueprint(GRIND_WHEEL, "BndEvt__StartWheelTrigger_K2Node_ComponentBoundEvent_0_ComponentBeginOverlapSignature__DelegateSignature"))
        self.assertIn("PlayerCharacter", start)
        self.assertIn("IsRunning", start)
        self.assertNotRegex(start, r"OtherPlayer|Num\(|Both")
        self.assertEqual(sum(1 for cls, _, _ in placed(GRIND).values() if cls == "BP_ShedGrindWheel_C"), 2)


class SharedPatchTests(unittest.TestCase):
    def test_patches_are_extension_only_and_solo_gated(self):
        for rel in PATCHES:
            self.assertEqual(patcher.is_extension_only(diff_of(rel)), [], rel)
            self.assertIn("ItoCoop::Simplifies(", patched(rel), rel)

    def test_no_new_cheat_or_save_path(self):
        for rel in PATCHES:
            text = patched(rel)
            for word in ("ItoNoclip", "ItoCheats", "SaveGame", "KillPlayer", "TeleportActor"):
                self.assertNotIn(word, text, f"{rel}: {word}")


if __name__ == "__main__":
    unittest.main()
