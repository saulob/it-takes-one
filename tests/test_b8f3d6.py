"""B8F3D6: the companion's own half of the DJ booth and the disco ball in Turn Up, and the show of A Grand Finale kept free of recalls
(log 087: Cody taken out of his place, "Waiting for Partner"). The shipped mod functions run through as_subset against the original station,
pendulum, note and meter functions of the installed game; walking and overlaps are modelled. Runtime is tested manually."""
import math
import re
import unittest
from types import SimpleNamespace as NS

import as_subset as subset
import test_c9a6f3 as attic
from helpers import REAL_GAME, ROOT
from test_a6d8f3 import DoublePoundWorld
from test_coop_garden import body, patched
from test_d7a3f8 import END, ENUMS, Name as Label, Passage, Show, at
from test_e8c4f2 import Thing
from test_spaced_out_sidescroller import source

V, Text, Array = subset.Vector, subset.Text, subset.Array
CLUB, RECALL, ATTIC = source("ItoNightclub.as"), source("ItoRecall.as"), source("ItoAttic.as")
CLUB_CALLS = [n for n in re.findall(r"^\t(?:private )?(?:void|bool|float|int|FString|FVector|A\w+) (\w+)\(", CLUB, re.M) if n not in ("Setup", "OnActivated", "OnDeactivated")]
NIGHT = "Cake/LevelSpecific/Music/NightClub/"
BP = "Nightclub/Music_Nightclub_BP"
DT = 1 / 60
FLOOR = -2774.0
SMOKE, SPIN, PENDULUM, LIGHT = 1, 2, 3, 4
# Cooked level: position, start progress, decay, multiplier, success, failure.
STANDS = {SMOKE: ("BP_DJStandSmokeMachine_2", (11370, -1335, -2680), 0.4, 0.1, 0.1, 0.05), SPIN: ("BP_DJStandSpinStick_2", (11380, -865, -2680), 0.4, 0.12, 0.14, 0.05),
          PENDULUM: ("BP_DJStandPendulum_2", (12060, -870, -2680), 0.5, 0.1, 1.0, 0.005), LIGHT: ("BP_DJStandLightTable_2", (12060, -1333, -2682), 0.4, 0.12, 0.025, 0.05)}
FLOORS = {"BP_RhythmActor_2": ((11160, -237, -2372), 173), "BP_RhythmActor2": ((11137, -1977, -2378), 227)}
ROUNDS = [{SPIN}, {SMOKE, SPIN}, {SMOKE, SPIN, LIGHT}, None, {SMOKE, SPIN, LIGHT, PENDULUM}, None, {SMOKE, SPIN, LIGHT, PENDULUM}, None, {SMOKE, SPIN, LIGHT, PENDULUM}]
NOTES = ("DanceLeft", "DanceTop", "DanceRight")


def original(rel):
    path = REAL_GAME / "Nuts/Script" / rel
    if not path.exists():
        raise unittest.SkipTest("game scripts not installed")
    return re.sub(r"\b(if|for|while)\(", r"\1 (", path.read_text(encoding="utf-8-sig").replace("\r\n", "\n"))


class Club(Passage):
    """The DJ booth of the cooked level with the original input rules of its stations, notes and meter."""

    def __init__(self, human="May", start=0, works=None, joins=True):
        self.start, self.human_place, self.joins, self.human_presses = start, works, joins, 0.0
        super().__init__(human, V(11700, -1100, FLOOR), V(11720, -1140, FLOOR))

    def setup(self):
        self.recall, self.given, self.wrong, self.events = False, {"May": [], "Cody": []}, [], []
        self.held, self.before, self.stick = {"May": set(), "Cody": set()}, {"May": set(), "Cody": set()}, {"May": V(), "Cody": V()}
        for player in (self.may, self.cody):
            player.SetCapabilityActionState = lambda action, state, p=player: self.button(p, str(action), state)
            player.SetCapabilityAttributeVector = lambda name, value, p=player: self.stick.__setitem__(p.name, value)
        self.stands, self.floors_ = [], []
        for kind, (name, where, start, decay, factor, lost) in STANDS.items():
            stand = Thing(kinds=("ADJVinylPlayer", "AActor") + (("ADJStandPendulum",) if kind == PENDULUM else ()), ActorLocation=V(*where), Name=Label(name), dead=False, DJStandType=kind, on=False, Progress=0.0,
                          start=start, decay=decay, factor=factor, lost=lost, AvailablePlayers=Array(), SpinDiffSize=0.0, TargetLightTableRate=0.0, rate=0.0, positive=False, previous={}, mash={})
            stand.IsActorBeingDestroyed, stand.IsStationActive = (lambda: False), (lambda s=stand: s.on)
            stand.GetTargetLocation = lambda p, s=stand: s.ActorLocation + V(54, 57 if p.IsMay() else -57, 0)
            stand.OnSuccess = NS(AddUFunction=lambda owner, name: None)
            stand.AddToProgress = lambda value, s=stand: setattr(s, "rate", s.rate + value)
            self.stands.append(stand)
        self.pendulum = NS(bIsPendulumActive=False, PendulumPosition=1.0, SuccessFraction=0.25, Time=0.0)
        self.stands[2].PendulumComponent = self.pendulum
        press, space = subset.load(original("Peanuts/Pendulum/PendulumComponent.as"), ["DoPlayerPress"], subset.Names("none", {}), {
            "FMath": NS(Abs=abs), "bIsPendulumActive": True, "SuccessFraction": 0.25, "PendulumPosition": 1.0, "OnTriggerDrumMachine": None, "FTransform": lambda: None,
            "UHazeAkComponent": NS(HazePostEventFireForget=lambda *_: None), "OnSuccess": NS(Broadcast=lambda p: self.stands[2].AddToProgress(50.0)),
            "OnFail": NS(Broadcast=lambda p: (self.stands[2].AddToProgress(-10.0), self.wrong.append(p.name)))})
        self.beat = lambda p: (space.__setitem__("PendulumPosition", self.pendulum.PendulumPosition), press["DoPlayerPress"](p))
        wheel, light = original(NIGHT + "Capabilities/DJStationSpinStickCapability.as"), original(NIGHT + "Capabilities/DJStationLightTableCapability.as")
        self.wheel = subset.load(wheel.replace("const FVector2D&", "FVector"), ["CalculateWheelRotation"], subset.Names("none", {}), {"FMath": NS(IsNearlyZero=lambda v: abs(v) < 1e-4), "VinylPlayer": self.stands[1]})[0]
        self.crossing = subset.load(light, ["CalculateStickDirection"], subset.Names("none", {}), {"VinylPlayer": self.stands[3], "RightIsPositive": False})[0]
        for name, (where, radius) in FLOORS.items():
            stage = Thing(kinds=("ARhythmActor", "AActor"), ActorLocation=V(*where), DanceLocation=V(*where), Name=Label(name), dead=False, CurrentDancer=None, radius=radius, SuccessValue=0.004)
            stage.IsActorBeingDestroyed = lambda: False
            stage.RhythmComponents = Array(Thing(ActionName=Text(n), ActiveTempoActors=Array(), RhythmActor=stage) for n in NOTES)
            stage.OnTempoSuccess = stage.OnRhythmHitFailed = NS(AddUFunction=lambda owner, name: None)
            self.floors_.append(stage)
        self.note_rule = original(NIGHT + "RhythmTempoActor.as")
        self.meter = Thing(TargetBassDropValue=0.0, elapsed=180.0)
        meter = re.sub(r"\b(if|for|while)\(", r"\1 (", patched(NIGHT + "BassDropOMeter.as")).split("void RemoveFromMasterMeter")
        text = re.sub(r"#if TEST.*?#endif[^\n]*\n", "", "void RemoveFromMasterMeter".join(meter), flags=re.S)
        self.meter_calls, self.meter_space = subset.load(text, ["CanRemoveFromMasterMeter", "ItoHumanFillsBothHalves", "AddToMasterMeter", "RemoveFromMasterMeter"], subset.Names("none", {}), {
            "FMath": NS(Min=min, Max=max), "TargetBassDropValue": 0.0, "bPreventFailAfterDuration": True, "PreventFailElapsed": 180.0, "this": self.meter, "ItoAttic": self.attic,
            "ItoSolo": NS(GetHuman=lambda: self.human), "ItoCoop": NS(HumanCountsForBoth=lambda *_: True)})
        self.meter.CanRemoveFromMasterMeter = self.meter_calls["CanRemoveFromMasterMeter"]
        self.manager = Thing(kinds=("ADJDanceRevolutionManager", "AActor"), Name=Text("manager"), dead=False, bStartDJ=True, CurrentRoundIndex=-1, CurrentRoundInfo=NS(bIsDanceRound=False, StationType=Array()),
                             DJStations=Array(self.stands), DanceStations=Array(self.floors_), BassDropOMeter=self.meter, GetBassDropOMeterValue=lambda: self.meter_space["TargetBassDropValue"])
        self.manager.IsActorBeingDestroyed = lambda: False
        self.next_round, self.playing, self.dance_until, self.next_note, self.column = self.now + 1, False, 0.0, 0.0, 0
        self.scores = NS(Hits=Array(), Misses=Array(), Stands=Array(), Meter=Array())

    def build(self):
        super().build()
        world = self
        for player in (self.may, self.cody):
            old = self.work[player.name][1]
            keep = {k: old[k] for k in ("Cast", "FMath", "ItoLog", "ItoSolo", "this", "int", "Game", "System", "ItoAssist", "ItoAttic", "ItoCoopTask")}
            keep["FMath"] = NS(Abs=abs, Cos=math.cos, Sin=math.sin)
            keep["System"] = NS(IsValid=keep["System"].IsValid, LineTraceSingle=lambda start, end, *rest: rest[4].__dict__.update(bBlockingHit=True, ImpactPoint=V(start.X, start.Y, FLOOR)))
            self.work[player.name] = subset.load(CLUB, CLUB_CALLS, subset.Names("none", {**ENUMS, **subset.enums(original(NIGHT + "DJStandType.as")), "EHazeActionState::Active": 1, "EHazeActionState::Inactive": 0,
                                                                                                "ETraceTypeQuery::Visibility": 0, "EDrawDebugTrace::None": 0}), {
                **keep, "Player": player, "ItoRecall": NS(IsPending=lambda: world.recall), "ItoMechanisms": NS(PlacedPath=lambda level, name: name), "FindObject": lambda outer, path: world.manager,
                "UItoNightclubState": NS(Get=lambda: world.scores), "ActionNames": NS(ButtonMash="ButtonMash", InteractionTrigger="InteractionTrigger"), "AttributeVectorNames": NS(RightStickRaw="RightStickRaw"),
                "PI": math.pi, "FHitResult": lambda: NS(bBlockingHit=False, ImpactPoint=V()), "Club": None, "NextScan": 0.0, "NextLine": 0.0, "bPlaying": False, "Heard": Array(), "Stand": None, "Floor": None,
                "SharedSince": -1.0, "HumanSeenAt": -100.0, "Down": Array(), "PressedAt": -100.0, "ColumnNames": Names_(), "ColumnTimes": Array(), "bStick": False, "SpinAngle": 0.0, "LightSide": 1.0,
                "LightAt": -100.0, "Requested": Text(), "Executed": Text(), "Presses": 0})

    # ------------------------------------------------------------------ the game around the companion

    def button(self, player, action, state):
        (self.held[player.name].add if state else self.held[player.name].discard)(action)

    def started(self, player, action):
        return action in self.held[player.name] and action not in self.before[player.name]

    def speed(self):
        return 600

    def fall(self, player):
        player.ActorLocation = V(player.ActorLocation.X, player.ActorLocation.Y, FLOOR)

    def tick(self):
        global_step(self)

    def goto(self, player, where):
        way = V(where.X - player.ActorLocation.X, where.Y - player.ActorLocation.Y)
        player.ActorLocation = player.ActorLocation + way.GetSafeNormal() * min(way.Size(), 600 * DT)

    def drive_human(self):
        """A person at one station and one platform: seven presses or crossings a second, every note."""
        if not self.joins:
            return
        me, info = self.human, self.manager.CurrentRoundInfo
        self.held[me.name].clear()
        if info.bIsDanceRound:
            stage = self.floors_[self.human_place["floor"] if self.human_place else 0]
            self.goto(me, stage.DanceLocation)
            for column in stage.RhythmComponents:
                if any(not n.bStopped and abs(n.Elapsed - n.Tempo) < 0.05 for n in column.ActiveTempoActors):
                    self.held[me.name].add(str(column.ActionName))
            return
        kinds = [s for s in self.stands if s.DJStandType in info.StationType and (s.on or not self.playing)]
        wanted = [s for s in kinds if s.DJStandType == (self.human_place or {}).get("stand", s.DJStandType)] or [s for s in kinds if not s.AvailablePlayers.Contains(self.companion)] or kinds
        if not wanted:
            return
        self.goto(me, wanted[0].GetTargetLocation(me))
        turn = self.now * 2 * math.pi * 1.3
        self.stick[me.name] = V(math.cos(turn), math.sin(turn)) if wanted[0].DJStandType == SPIN else V(0, 1 if int(self.now * 6) % 2 else -1)
        if wanted[0].DJStandType == SMOKE and int(self.now * 7) != int((self.now - DT) * 7):
            self.held[me.name].add("ButtonMash")
        if wanted[0].DJStandType == PENDULUM and abs(self.pendulum.PendulumPosition) < 0.06:
            self.held[me.name].add("InteractionTrigger")

    def originals(self):
        info = self.manager.CurrentRoundInfo
        for stand in self.stands:
            for player in (self.may, self.cody):
                off = player.ActorLocation - stand.ActorLocation
                inside = abs(off.X) < 130 and abs(off.Y) < 235
                if inside and player not in stand.AvailablePlayers:
                    stand.AvailablePlayers.Add(player)
                elif not inside and player in stand.AvailablePlayers:
                    stand.AvailablePlayers.remove(player)
        for stage in self.floors_:
            if stage.CurrentDancer is not None and stage.CurrentDancer.ActorLocation.Dist2D(stage.DanceLocation) > stage.radius:
                stage.CurrentDancer = None
            for player in (self.may, self.cody):
                if stage.CurrentDancer is None and player.ActorLocation.Dist2D(stage.DanceLocation) < stage.radius:
                    stage.CurrentDancer = player
        self.pendulum.bIsPendulumActive = self.stands[2].on
        self.pendulum.Time += DT * math.pi * 1.162
        for stand in self.stands:
            if stand.on:
                for player in stand.AvailablePlayers:
                    self.work_stand(stand, player)
                self.advance(stand)
        self.pendulum.PendulumPosition = math.cos(self.pendulum.Time)
        self.dance(info)
        self.turn(info)
        self.meter_space["PreventFailElapsed"] -= DT
        self.before = {name: set(held) for name, held in self.held.items()}

    def work_stand(self, stand, player):
        kind = stand.DJStandType
        if kind == SMOKE:
            presses = stand.mash.setdefault(player.name, [])
            if self.started(player, "ButtonMash"):
                presses.append(self.now)
                self.given[player.name].append("ButtonMash")
            presses[:] = [t for t in presses if self.now - t < 1]
            stand.AddToProgress(len(presses))
        elif kind == PENDULUM and self.started(player, "InteractionTrigger"):
            self.given[player.name].append("InteractionTrigger")
            self.beat(player)
        elif kind == SPIN:
            before = stand.previous.get(player.name, V())
            self.wheel["CalculateWheelRotation"](self.stick[player.name], before)
            stand.previous[player.name] = self.stick[player.name]
            stand.SpinDiffSize -= stand.SpinDiffSize * 1.4 * DT
        elif kind == LIGHT:
            self.crossing["CalculateStickDirection"](self.stick[player.name].Y)

    def advance(self, stand):
        """ADJVinylPlayer.Tick: two interpolations towards the new value."""
        stand.Progress = min(1.0, max(0.0, stand.Progress + stand.rate * stand.factor * DT * min(1, DT * 20)))
        stand.rate = 0.0
        if stand.Progress < 0.9999 and stand.Progress > 1e-4:
            stand.Progress -= stand.decay * DT * min(1, DT * 25)
            return
        won, stand.on = stand.Progress > 0.5, False
        self.events.append((self.manager.CurrentRoundIndex, stand.DJStandType, won, sorted(p.name for p in stand.AvailablePlayers)))
        self.meter_calls["AddToMasterMeter" if won else "RemoveFromMasterMeter"](0.06 if won else stand.lost)
        if won:
            self.work[self.companion.name][0]["StandWon"](stand, self.may, 0.06)

    def dance(self, info):
        for stage in self.floors_:
            for column in stage.RhythmComponents:
                for note in list(column.ActiveTempoActors):
                    note.Elapsed += DT
                    if note.Elapsed > note.Tempo + note.HitMarginal and not note.bStopped:
                        note.bReadyToDie = note.bStopped = True
                        self.missed_notes += 1
                        self.meter_calls["RemoveFromMasterMeter"](0.01)
                dancer = stage.CurrentDancer
                still = dancer is not None and dancer.ActorLocation.Dist2D(stage.DanceLocation) < 70
                if not still or not self.started(dancer, str(column.ActionName)):
                    continue
                self.given[dancer.name].append(str(column.ActionName))
                hit = next((n for n in reversed(column.ActiveTempoActors) if n.TestTempo()), None)
                calls = self.work[self.companion.name][0]
                if hit is None:
                    self.wrong.append(dancer.name)
                    calls["StepMissed"](column)
                    self.meter_calls["RemoveFromMasterMeter"](0.03)
                    continue
                hit.bStopped = True
                self.meter_calls["AddToMasterMeter"](0.004)
                calls["StepLanded"](NS(HitActor=NS(RhythmActor=stage)))

    def note(self):
        fields = {"bStopped": False, "bControlSaysOkayToDie": False, "bReadyToDie": False, "Elapsed": 0.0, "Tempo": 4.0, "HitMarginal": 0.2}
        note = Thing(**fields)
        rule, space = self.rule = getattr(self, "rule", None) or subset.load(self.note_rule, ["TestTempo"], subset.Names("none", {}), dict(fields))
        note.TestTempo = lambda: (space.update({k: getattr(note, k) for k in fields}), rule["TestTempo"]())[1]
        return note

    missed_notes = 0

    def turn(self, info):
        """The round order: chosen first, started after its delay, over once every station succeeded or failed."""
        if self.playing and info.bIsDanceRound:
            if self.now < self.dance_until - 4 and self.now >= self.next_note:
                self.next_note, self.column = self.now + 0.5, self.column + 1
                for stage in self.floors_:
                    stage.RhythmComponents[self.column % 3].ActiveTempoActors.Add(self.note())
            if self.now > self.dance_until + 1:
                self.playing, self.next_round = False, self.now
                for stage in self.floors_:
                    for column in stage.RhythmComponents:
                        column.ActiveTempoActors.Empty()
        elif self.playing and not any(s.on for s in self.stands):
            self.playing, self.next_round = False, self.now + 1
        if self.playing or self.now < self.next_round:
            return
        if self.next_round >= 0 and self.manager.CurrentRoundIndex < 0:
            self.manager.CurrentRoundIndex = self.start - 1
        if getattr(self, "chosen", None) is None:
            index = self.manager.CurrentRoundIndex + 1
            self.manager.CurrentRoundIndex = index if index < len(ROUNDS) else 7
            kinds = ROUNDS[self.manager.CurrentRoundIndex]
            self.manager.CurrentRoundInfo = NS(bIsDanceRound=kinds is None, StationType=Array(kinds or ()))
            self.chosen = self.now + 2
        if self.now < self.chosen:
            return
        self.chosen, self.playing = None, True
        if self.manager.CurrentRoundInfo.bIsDanceRound:
            self.dance_until, self.next_note = self.now + 14, self.now
            return
        for stand in self.stands:
            if stand.DJStandType in self.manager.CurrentRoundInfo.StationType:
                stand.on, stand.Progress, stand.rate, stand.TargetLightTableRate = True, stand.start, 0.0, 0.0

    value = property(lambda self: self.meter_space["TargetBassDropValue"])

    def play(self, seconds, until=None):
        for _ in range(int(seconds / DT)):
            self.tick()
            if until is not None and until():
                return True
        return until is None


class Names_(Array):
    def FindIndex(self, value):
        return next((i for i, held in enumerate(self) if held == value), -1)


def global_step(world):
    """Passage.tick at the frame rate of this module, with the companion's inputs before the originals read them."""
    world.now += DT
    world.drive_human()
    name = world.companion.name
    world.work[name][0]["TickActive"](DT)
    world.stepper[name][0]["TickActive"](DT)
    if world.moved is not None and name not in world.dead:
        world.goto(world.companion, world.moved)
    world.originals()
    for player in (world.may, world.cody):
        world.fall(player)


class BoothCases(unittest.TestCase):
    def test_each_character_wins_its_own_station(self):
        for human in ("May", "Cody"):
            world = Club(human, start=1)
            other = "Cody" if human == "May" else "May"
            self.assertTrue(world.play(40, lambda: len(world.events) == 2), (human, world.events))
            self.assertEqual({(kind, won) for _, kind, won, _ in world.events}, {(SMOKE, True), (SPIN, True)})
            self.assertEqual([e[3] for e in world.events], [[other], ["Cody", "May"]], "each on its own, then the companion helps at the last one")
            self.assertEqual(world.placed, [])
            self.assertAlmostEqual(world.scores.Meter[1 if other == "Cody" else 0], 0.09)
            self.assertAlmostEqual(world.value, 0.12, msg="original values: nobody counts twice")

    def test_the_companion_gives_every_original_station_command(self):
        for kind, command in ((SMOKE, "ButtonMash"), (PENDULUM, "InteractionTrigger"), (SPIN, None), (LIGHT, None)):
            world = Club("May", start=4)
            world.joins = False
            world.work["Cody"][1]["HumanLapse"] = 1e9
            stand = next(s for s in world.stands if s.DJStandType == kind)
            world.cody.ActorLocation = V(stand.ActorLocation.X, stand.ActorLocation.Y, FLOOR)
            self.assertTrue(world.play(40, lambda: any(e[1] == kind for e in world.events)))
            event = next(e for e in world.events if e[1] == kind)
            self.assertEqual((event[2], event[3]), (True, ["Cody"]), kind)
            self.assertEqual(world.wrong, [], "the needle is only answered at its centre")
            if command:
                self.assertIn(command, world.given["Cody"])
            else:
                self.assertEqual(world.given["Cody"], [], "a stick station takes no button")

    def test_it_dances_on_the_free_platform_with_its_own_notes(self):
        for human in ("May", "Cody"):
            for floor in (0, 1):
                world = Club(human, start=3, works={"floor": floor})
                self.assertTrue(world.play(45, lambda: world.manager.CurrentRoundIndex == 4), human)
                me, other = (0, 1) if human == "Cody" else (1, 0)
                self.assertGreater(world.scores.Hits[me], 10)
                self.assertEqual(world.wrong.count(world.companion.name), 0)
                self.assertGreater(world.scores.Hits[other], 10, "the human's notes stay the human's")
                self.assertEqual(set(world.given[world.companion.name]), set(NOTES), "X, Y and B, each for its own column")
                self.assertAlmostEqual(world.scores.Meter[me], 0.004 * world.scores.Hits[me])

    def test_the_human_changing_platform_moves_the_companion(self):
        world = Club("May", start=3, works={"floor": 0})
        world.play(8)
        self.assertIs(world.floors_[1].CurrentDancer, world.cody)
        world.human_place["floor"] = 1
        self.assertTrue(world.play(8, lambda: world.floors_[0].CurrentDancer is world.cody and world.floors_[1].CurrentDancer is world.may))

    def test_the_only_station_is_shared(self):
        world = Club("May", start=0)
        self.assertTrue(world.play(20, lambda: world.events))
        self.assertEqual(world.events[0][1:], (SPIN, True, ["Cody", "May"]))
        self.assertAlmostEqual(sum(world.scores.Meter), 0.06)

    def test_a_human_who_does_nothing_never_gets_the_night_for_free(self):
        world = Club("May", start=1, joins=False)
        world.may.ActorLocation = V(11700, 300, FLOOR)
        world.play(200)
        self.assertLess(world.value, 0.25)
        self.assertTrue(any(s.on for s in world.stands), "its own station is kept alive for the human")
        self.assertIn("holds back", str(world.state.Club))
        world.joins = True
        before = len(world.events)
        self.assertTrue(world.play(30, lambda: len(world.events) > before), "the round goes on with the human back")

    def test_the_whole_night_fills_the_meter_with_both(self):
        for human in ("May", "Cody"):
            world = Club(human)
            self.assertTrue(world.play(420, lambda: world.value >= 1.0), (human, world.value, world.scores.Meter))
            self.assertGreater(min(world.scores.Meter), 0.25, "each filled a real part of it")
            self.assertEqual(world.placed, [])
            world.manager.bStartDJ = False
            world.play(2)
            self.assertIsNone(world.assist.Mechanism, "free to follow after the bass drop")
            self.assertEqual((world.held[world.companion.name], world.stick[world.companion.name].Size()), (set(), 0))

    def test_a_switch_a_recall_and_a_death_let_go_of_everything(self):
        world = Club("May", start=1)
        world.play(5)
        for stop, resume in ((lambda: setattr(world, "recall", True), lambda: setattr(world, "recall", False)), (lambda: world.dead.add("May"), world.dead.clear)):
            stop()
            world.play(0.1)
            self.assertEqual((world.held["Cody"], world.stick["Cody"].Size()), (set(), 0))
            resume()
        world.work["Cody"][0]["ReleaseInputs"]()
        world.human_name, world.assist.Mechanism, world.task.Lease = "Cody", None, -1
        before = len(world.events)
        self.assertTrue(world.play(60, lambda: len(world.events) >= before + 3))
        self.assertIn("May", [n for e in world.events[before:] for n in e[3]])

    def test_the_human_counts_for_both_only_while_the_companion_cannot_play(self):
        world = Club("May", start=1)
        world.auto_companion = False
        world.play(6)
        self.assertFalse(world.attic.CompanionPlays())
        self.assertEqual(world.given["Cody"], [])
        world.meter_space["TargetBassDropValue"] = 0.2
        world.meter_calls["AddToMasterMeter"](0.06)
        self.assertAlmostEqual(world.value, 0.32)
        world.auto_companion = True
        world.play(6)
        self.assertTrue(world.attic.CompanionPlays())
        world.meter_space["TargetBassDropValue"] = 0.2
        world.meter_calls["AddToMasterMeter"](0.06)
        self.assertAlmostEqual(world.value, 0.26)

    def test_the_report_tells_command_and_contribution(self):
        world = Club("Cody", start=3)
        world.play(16)
        line = str(world.state.Club)
        for part in ("dance round 4", "human Cody", "companion May", "command asked", "(left note)" if "X" in line else "note", "notes", "on the meter", "as in the original"):
            self.assertIn(part, line)


class PoundOnBall(DoublePoundWorld):
    """The patched disco ball with the timers of the floor test."""

    def __init__(self, **options):
        super().__init__(**options)
        self.text, self.count = patched(NIGHT + "DiscoBall.as"), 0
        for player in self.players.values():
            player.ActorLocation = V(100, 0, 900)
        self.scope.update({"ItoMoveOwner": "DiscoBallPound", "ItoBallReach": 700.0, "ItoStationSide": 200.0, "bItoPosted": False, "BallActive": False, "CutSceneHasStarted": False, "AmountOfPlayersOnBall": 2,
                           "SphereRadius": 800.0, "PhysValue": NS(AddImpulse=lambda v: None), "UHazeAkComponent": NS(HazePostEventFireForget=lambda *a: None), "GroundpoundSingleAudioEvent": None,
                           "MayGroundPoundAmount": 0.0, "CodyGroundPoundAmount": 0.0})
        self.scope["this"].GetActorTransform = lambda: None
        # The original indents its second branch one tab too far for a line by line translation.
        text = re.sub(r"\n\t\t\telse if \(Player.IsCody\(\).*?\n\t\t\t\}", lambda m: m[0].replace("\n\t", "\n"), self.text, flags=re.S)
        self.calls, self.scope = subset.load(re.sub(r"\bif\(", "if (", text), ["ItoNotePound", "ItoStation", "ItoMirrorPound", "ItoStepPartner", "WasGroundPounded"], subset.Names("", {}), {**{k: v for k, v in self.scope.items() if not callable(v) or k in ("this",)}, "Text": Text})

    def tick(self, seconds, dt=0.05):
        for _ in range(int(round(seconds / dt))):
            self.now += dt
            if self.landing is not None and self.now >= self.landing:
                self.landing = None
                self.calls["WasGroundPounded"](self.companion)
            self.calls["ItoStepPartner"]()
            self.scope["MayTimer"] -= dt
            self.scope["CodyTimer"] -= dt
            if min(self.scope["MayTimer"], self.scope["CodyTimer"]) >= 0 and not self.scope["CutSceneHasStarted"]:
                self.count += 1
                self.scope["MayTimer"] = self.scope["CodyTimer"] = 0.0
                self.scope["CutSceneHasStarted"] = self.count > 2


class DiscoBallCases(unittest.TestCase):
    def test_three_real_double_pounds_start_the_ball(self):
        for human in ("May", "Cody"):
            world = PoundOnBall(human=human)
            world.tick(1.0)
            self.assertEqual((world.own_pounds, world.count), (0, 0), "the human starts each pound")
            self.assertAlmostEqual(world.station.Dist2D(world.human.ActorLocation), 200)
            for number in (1, 2, 3):
                world.calls["WasGroundPounded"](world.human)
                world.tick(2.5)
                self.assertEqual((world.own_pounds, world.count), (number, number))
            self.assertEqual(len(world.confirmed), 1)
            self.assertNotIn("counts for both", " ".join(world.lines))

    def test_a_pound_that_does_not_land_never_blocks_the_ball(self):
        world = PoundOnBall(arrives=False)
        world.tick(0.5)
        world.calls["WasGroundPounded"](world.human)
        world.tick(1.4)
        self.assertEqual(world.count, 0, "its own pound still has time")
        world.tick(0.5)
        self.assertEqual(world.count, 1)
        self.assertIn("counts for both", " ".join(world.lines))

    def test_coop_needs_two_real_pounds(self):
        world = PoundOnBall(solo=False)
        world.calls["WasGroundPounded"](world.human)
        world.tick(3)
        self.assertEqual((world.count, world.own_pounds, world.posts), (0, 0, 0))

    def test_nobody_is_called_to_a_ball_the_human_stands_beside(self):
        world = PoundOnBall()
        world.human.ActorLocation = V(1200, 0, -700)
        world.tick(1)
        self.assertEqual(world.posts, 0)


class Finale(Show):
    """Show with the claim's own recovery: ItoCompanionCapability takes the safe spot at once when it is asked to."""

    def originals(self):
        super().originals()
        if self.claim is not None and self.claim.bRecoverNow:
            self.companion.ActorLocation = self.claim.SafeSpot
            self.restored = getattr(self, "restored", 0) + 1

    def hold(self, index):
        self.walks = False
        self.begin(index)
        self.auto_until = 0


class FinaleCases(unittest.TestCase):
    def test_log_087_the_recall_never_takes_cody_out_of_his_place(self):
        world = Finale("May", V(), V(), end=True)
        world.hold(0)
        world.run(3)
        self.assertTrue(world.dismissed, "a recall kept from the club ends here")
        self.assertFalse(world.claim.bFollowAllowed or world.claim.bRegroupAllowed)
        self.assertLess(world.cody.ActorLocation.Distance(at(END, "Checkpoint3")), 1)
        self.assertFalse(getattr(world, "restored", 0), "a character held still by the level is not lost")
        self.assertEqual(world.activity, "Your part: walk to the stage", "never Waiting for Partner")

    def test_log_087_cody_beside_may_goes_back_to_his_place(self):
        world = Finale("May", V(), V(), end=True)
        world.hold(0)
        world.cody.ActorLocation = world.may.ActorLocation + V(260, 0, 0)
        world.run(1)
        self.assertFalse(getattr(world, "restored", 0))
        world.run(2)
        self.assertEqual(world.restored, 1)
        self.assertLess(world.cody.ActorLocation.Dist2D(at(END, "Checkpoint3")), 5)
        self.assertIn("restored 1", str(world.attic.DescribeShow()))

    def test_may_beside_cody_goes_back_before_the_human_takes_her(self):
        world = Finale("Cody", V(), V(), end=True)
        world.hold(2)
        world.may.ActorLocation = world.cody.ActorLocation = at(END, "Checkpoint3")
        world.run(1)
        self.assertEqual(world.swaps, [])
        world.run(3)
        self.assertEqual((world.restored, world.human_name), (1, "May"))
        self.assertEqual(world.work["Cody"][0]["WalkAt"](world.may.ActorLocation), 4, "where her last walk starts")

    def test_the_claim_covers_sequences_and_ends_outside(self):
        world = Finale("May", V(), V(), end=True)
        world.hold(0)
        world.unready = {"May", "Cody"}
        world.run(1)
        self.assertEqual(str(world.claim.Step), "the human's part")
        world.running = {"May": set(), "Cody": set()}
        world.run(1)
        self.assertEqual(str(world.claim.Step), "the level's own sequence")
        self.assertFalse(world.claim.bHasSafeSpot, "nothing to recover while the level plays")
        world.may.ActorLocation = world.cody.ActorLocation = V(30000, 100000, 0)
        world.run(1)
        self.assertIsNone(world.claim)
        self.assertEqual(world.released, ["neither character is in the show"])
        self.assertEqual(str(world.attic.DescribeShow()), "")


class RecallCases(unittest.TestCase):
    def test_a_dismissed_request_is_over_and_told_once(self):
        toasts, state = [], NS(bPending=True, bAutomatic=False, Source=Text("controller"), Count=5, Requested=90.0, Deferral=Text("no safe destination yet"))
        calls, _ = subset.load(RECALL, ["Finish", "Dismiss", "IsPending"], subset.Names("ItoRecall", {}), {
            "UItoRecallState": NS(Get=lambda: state), "Now": lambda: 100.0, "int": int, "ItoLog": NS(Info=lambda *_: None), "ItoContext": NS(ShowToast=lambda text, s: toasts.append(str(text)))})
        for _ in range(3):
            calls["Dismiss"](Text("each character has its own part in this show"))
        self.assertFalse(calls["IsPending"]())
        self.assertEqual(len(toasts), 1)

    def test_the_guard_runs_before_every_early_return(self):
        tick = body(source("ItoAtticPassage.as"), "void TickActive(")
        self.assertLess(tick.index("GuardShow(Human, Now);"), tick.index("IsInLoadingScreen"))
        self.assertLess(tick.index("GuardShow(Human, Now);"), tick.index("ItoCoopTask::Ready(Player)"))


class Wiring(unittest.TestCase):
    def test_registered_reported_and_without_an_import_cycle(self):
        self.assertIn('AddCapability(n"ItoNightclubCapability");', patched("Vino/Characters/PlayerCharacter.as"))
        for field in ('Field(Id, "nightclub", ItoAttic::DescribeClub());', 'Field(Id, "grand_finale", ItoAttic::DescribeShow());'):
            self.assertIn(field, source("ItoReport.as"))
        for rel in (NIGHT + "BassDropOMeter.as", NIGHT + "DiscoBall.as", "Peanuts/ButtonMash/ButtonMashComponent.as"):
            self.assertNotIn("ItoNightclub;", patched(rel))

    def test_the_original_mash_count_stands_for_a_companion_that_presses(self):
        mash = body(patched("Peanuts/ButtonMash/ButtonMashComponent.as"), "void ItoMashForCompanion()")
        self.assertIn("if (!ItoSolo::IsCompanion(Companion) || ItoAttic::PressesItself())\n\t\t\treturn;", mash)
        self.assertIn("ItoAttic::NotePressing();", body(CLUB, "bool PlayStand("))

    def test_progress_only_comes_from_the_original_inputs(self):
        for banned in ("AddToProgress", "AddToMasterMeter", "SetToComplete", "OnTempoHit(", "DoPlayerPress", "DoMashPulse", "TeleportActor", "SetActorLocation", "Dev_"):
            self.assertNotIn(banned, CLUB)

    def test_the_buttons_of_the_columns(self):
        rhythm = original(NIGHT + "RhythmActor.as")
        for action, column in zip(NOTES, ("LeftFaceButton", "TopFaceButton", "RightFaceButton")):
            self.assertIn(f'default {column}.ActionName = n"{action}";', rhythm)
        self.assertIn("X (left note)", body(CLUB, "FString ButtonName("))


@unittest.skipUnless((REAL_GAME / "Nuts/Content/Paks").exists(), "game not installed")
class RealClub(unittest.TestCase):
    def test_the_booth_of_this_module_is_the_cooked_one(self):
        package = f"Nuts/Content/Maps/Music/{BP}.umap"
        header = attic.ue_assets.read_asset(sorted((REAL_GAME / "Nuts/Content/Paks").glob("*.pak")), package)
        catalog = attic.mechanism_catalog
        actors = {a.name: a.location for a in catalog.analyze(attic.ue_assets.Package(*header), package, catalog.script_broadcasts(REAL_GAME / "Nuts/Script")).actors.values()}
        self.assertIn("BP_DanceRevolutionManager_2", actors)
        for name, where in [(row[0], row[1]) for row in STANDS.values()] + [(name, row[0]) for name, row in FLOORS.items()]:
            for have, want in zip(actors[name], where):
                self.assertAlmostEqual(have, want, delta=1.5, msg=name)


if __name__ == "__main__":
    unittest.main()
