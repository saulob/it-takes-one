"""The companion's shared rules across every chapter: lease, tasks, authority, recall and the held-death guard. The shipped functions run
through as_subset with the fields and defaults of their own state classes; only the engine around them is a stand-in."""
import functools
import re
import unittest
from types import SimpleNamespace as NS

import as_subset as subset
from helpers import ROOT

SCRIPTS = ROOT / "mod" / "Script" / "ItTakesOne"
V, Text, Array = subset.Vector, subset.Text, subset.Array
MODULES = ("ItoAuthority", "ItoAssist", "ItoCoopTask", "ItoRecall", "ItoRespawnGuard")
SOURCES = {name: (SCRIPTS / f"{name}.as").read_text(encoding="utf-8") for name in MODULES}
DT = 1 / 30
HUMANS = ("May", "Cody")
STATE_FUNCTION = re.compile(r"^\t(?!return|else|default)(?:const )?[\w<>]+ (\w+)\([^;\n]*\)(?: const)?$", re.M)
FIELD = re.compile(r"^\t(?!default)(\w+)(?:<([^>]+)>)? (\w+)(?: = ([^;]+))?;$", re.M)
# An out parameter, a trace or a switch: no test here needs them.
OUTSIDE = {"PhaseName", "StationSpot", "ValidateSpot", "CapsuleBlocked", "Candidates", "Get"}


class State(NS):
    """An object of the script: shared by reference, unlike a struct."""

    def __setattr__(self, name, value):
        super().__setattr__(name, Text(value) if type(value) is str else value)


class Map(dict):
    def Find(self, key, _):
        return key in self

    def Add(self, key, value):
        self[key] = value

    def Remove(self, key):
        self.pop(key, None)


class Thing(NS):
    dead = False

    def __eq__(self, other):
        return self is other

    def __hash__(self):
        return id(self)

    def IsActorBeingDestroyed(self):
        return self.dead


class Character(Thing):
    def __init__(self, world, name, at):
        super().__init__(world=world, Name=Text(name), ActorLocation=at, ActorRotation=0, MovementWorldUp=V(0, 0, 1), bIsControlledByCutscene=False, sequence=None)
        self.Health = NS(bIsDead=False, AreDeathEffectsFinished=lambda: True, IsBeingForcedAlive=lambda: False)
        self.Respawn = NS(bIsRespawning=False, bIsGameOver=False, bRespawnBlocked=False)

    OtherPlayer = property(lambda self: self.world.cody if self is self.world.may else self.world.may)

    def IsMay(self):
        return self is self.world.may

    def GetActiveLevelSequenceActor(self):
        return self.sequence


def section(text, head):
    """One namespace or class of a script, up to its closing brace."""
    start = text.index(head)
    return text[start:text.index("\n}", start) + 2]


ENUMS = {**subset.enums(*SOURCES.values()), "EHazePlayer::May": 0, "EHazePlayer::Cody": 1, "EHazePlayer::MAX": 2,
         "EHazeNetworkActivation::DontActivate": 0, "EHazeNetworkActivation::ActivateLocal": 1,
         "EHazeNetworkDeactivation::DontDeactivate": 0, "EHazeNetworkDeactivation::DeactivateLocal": 1}


@functools.lru_cache(maxsize=None)
def compiled(own, text):
    names = [name for name in dict.fromkeys(STATE_FUNCTION.findall(text)) if name not in OUTSIDE]
    return names, compile("\n".join(subset.translate(text, name, subset.Names(own, ENUMS)) for name in names), own or "capability", "exec")


class World:
    def __init__(self, human="Cody", sources=None):
        self.sources = {**SOURCES, **(sources or {})}
        self.now, self.frame, self.session, self.loading, self.minigame = 1000.0, 1, True, False, False
        self.may, self.cody = Character(self, "May", V(0, 0, 0)), Character(self, "Cody", V(200, 0, 0))
        self.human = self.may if human == "May" else self.cody
        self.logs, self.game_overs, self.moves, self.mover, self.settings = [], 0, [], None, {"AutoCompanion": True}
        self.scope = self.engine()
        for text in self.sources.values():
            for name in re.findall(r"^struct (FIto\w+)", text, re.M):
                self.scope[name] = lambda head=f"struct {name}\n", text=text: self.build(text, head)
        for name, text in self.sources.items():
            state = State(**vars(self.build(text, f"class U{name}State ")))
            self.scope[f"U{name}State"] = NS(Get=lambda state=state: state)
            setattr(self, name + "State", state)
        spaces = []
        for name, text in self.sources.items():
            space, functions = self.module(name, section(text, f"namespace {name}\n"))
            spaces.append(space)
            self.scope[name] = NS(**{**space, **functions})
            setattr(self, name, self.scope[name])
        self.tasks = {id(player): self.capability(player) for player in (self.may, self.cody)}
        for space in spaces + list(self.tasks.values()):
            space.update({key: value for key, value in self.scope.items() if key not in space})

    companion = property(lambda self: self.human.OtherPlayer)

    def default(self, kind, inner, value):
        if kind in ("TArray", "TMap"):
            return Array() if kind == "TArray" else Map()
        if not value:
            return V() if kind in ("FVector", "FVector2D") else Text() if kind == "FString" else self.scope[kind]() if kind in self.scope else None
        return eval(subset._expression(value, subset.Names("", ENUMS)), {"_Text": Text})  # noqa: S307 - a literal of the script

    def build(self, text, head):
        return subset.Struct(**{name: self.default(kind, inner, value) for kind, inner, name, value in FIELD.findall(section(text, head))})

    def module(self, own, text, extra=None):
        space = subset.load(text, [], ENUMS, {**self.scope, "PhaseName": str, **(extra or {})})[1]
        names, code = compiled(own, text)
        exec(code, space)
        return space, {name: subset._wrap(space[name]) for name in names}

    def capability(self, player):
        text = section(self.sources["ItoCoopTask"], "class UItoCoopTaskCapability ")
        fields = {name: self.default(kind, inner, value) for kind, inner, name, value in FIELD.findall(text)}
        return self.module("", text, {**fields, "Player": player, "StationSpot": lambda *_: False})[0]

    def engine(self):
        log = NS(Info=lambda kind, line: self.logs.append((str(kind), str(line))), Warning=lambda kind, line: self.logs.append((str(kind), str(line))),
                 Limited=lambda key, every, kind, line: self.logs.append((str(kind), str(line))), Repeated=lambda key, kind, line: self.logs.append((str(kind), str(line))), PlayerName=lambda p: Text(p.Name if p else "none"),
                 Describe=lambda thing: Text(thing.Name if thing else "none"), Location=lambda at: Text("somewhere"), MarkTeleport=lambda p: None)
        solo = NS(IsSessionActive=lambda: self.session, IsHuman=lambda p: self.session and p is self.human, IsCompanion=lambda p: self.session and p is self.companion,
                  GetHuman=lambda: self.human, GetCompanion=lambda: self.companion, ShouldAdapt=lambda *_: self.session)

        def move(owner, why, target, sprint, near):
            self.moves.append((self.frame, str(owner)))
            self.mover = target
        return {
            "int": int, "float": float, "FMath": NS(Abs=abs, Min=min, Max=max), "Math": NS(ConstrainVectorToPlane=lambda v, up: v.ConstrainToPlane(up)),
            "Time": NS(GetRealTimeSeconds=lambda: self.now, GetGameTimeSeconds=lambda: self.now, GetFrameNumber=lambda: self.frame),
            "System": NS(IsValid=lambda thing: thing is not None and not thing.dead, GetPathName=lambda thing: Text("/Game/" + thing.Name)),
            "Game": NS(GetMay=lambda: self.may, GetCody=lambda: self.cody, IsInLoadingScreen=lambda: self.loading),
            "Progress": NS(Menu_CanMinigameRestart=lambda: self.minigame), "Cast": lambda kind, thing: thing, "IsPlayerDead": lambda p: p.Health.bIsDead,
            "UPlayerHealthComponent": NS(Get=lambda p: p.Health), "UPlayerRespawnComponent": NS(Get=lambda p: p.Respawn),
            "UHazeMovementComponent": NS(Get=lambda p: None), "TriggerPlayersGameOver": self.game_over,
            "ItoLog": log, "ItoSolo": solo, "ItoConfig": NS(IsOn=lambda key: self.settings[key], AutoCompanion="AutoCompanion"),
            "ItoContext": NS(NoteCompleted=lambda *_: None, NoteRecovery=lambda *_: None, NoteStuck=lambda *_: None, ShowToast=lambda *_: None,
                             SetAssistResult=lambda *_: None, CarriedByPlatform=lambda p: False, FailureShown=10.0),
            "ItoCompanionMove": NS(MoveToward=move, Release=lambda owner, why: setattr(self, "mover", None)),
            "ItoGravity": NS(Epoch=lambda: 0, HasBoots=lambda p: False, IsManual=lambda: False, Name=lambda up: Text("down")),
            "ItoInteractiveSequence": NS(IsPlayable=lambda p: False), "ItoChaseRestart": NS(Pending=lambda: False),
            "ItoVehicles": NS(IsSeated=lambda p: False, Describe=lambda p: Text("none")), "FVector2D": NS(ZeroVector=V())}

    def game_over(self):
        self.game_overs += 1

    def tick(self, seconds=DT, adapter=None, order=("may", "cody"), companion_first=False):
        """Frames of the game: each adapter and both characters' task capabilities, in the given order."""
        for _ in range(max(1, round(seconds / DT))):
            self.now += DT
            self.frame += 1
            steps = [lambda name=name: self.tick_task(getattr(self, name)) for name in order]
            for step in (steps + [adapter] if companion_first else [adapter] + steps):
                if step is not None:
                    step()
            if self.mover is not None:
                away = self.mover - self.companion.ActorLocation
                self.companion.ActorLocation = self.companion.ActorLocation + away.GetSafeNormal() * min(away.Size(), 500 * DT)

    def tick_task(self, player):
        task = self.tasks[id(player)]
        if task["ShouldActivate"]() == 1:
            task["TickActive"](DT)

    def switch(self):
        old = self.companion
        self.human = old
        self.tasks[id(old)]["OnDeactivated"](None)


class Adapter:
    """A mechanism whose original effect needs the companion on its station and the human's own part."""

    def __init__(self, world, name="Lever", station=V(1000, 0, 0), priority=10):
        self.world, self.mechanism, self.station, self.priority = world, Thing(Name=Text(name), ActorLocation=station), station, priority
        self.family, self.human_done, self.done, self.needed, self.ready = name, False, 0, True, False

    def __call__(self):
        if not self.needed or self.mechanism.dead or self.done:
            return
        task = self.world.ItoCoopTask
        self.ready = task.Post(self.mechanism, self.family, "the human's part", "the companion's part", "the effect", self.station, 150.0, True, self.priority)
        if self.ready and self.human_done:
            self.done += 1
            task.Confirm(self.mechanism, "opened")


def both(case):
    """Either character as the human, and the mechanism ticking before or after the companion."""
    for human in HUMANS:
        for companion_first in (False, True):
            for order in (("may", "cody"), ("cody", "may")):
                with case.subTest(human=human, companion_first=companion_first, order=order):
                    yield World(human), dict(companion_first=companion_first, order=order)


class TaskTests(unittest.TestCase):
    def test_the_companion_waits_for_the_humans_part_and_the_finished_task_frees_it(self):
        for world, ticks in both(self):
            lever = Adapter(world)
            world.tick(4, lever, **ticks)
            self.assertTrue(lever.ready)
            self.assertEqual(lever.done, 0, "the companion's part alone finishes nothing")
            lever.human_done = True
            world.tick(DT, lever, **ticks)
            self.assertEqual(lever.done, 1)
            world.tick(1, lever, **ticks)
            self.assertFalse(world.ItoAssist.IsBusy())
            self.assertTrue(world.ItoAssist.IsFinished(lever.mechanism))
            following = Adapter(world, "Second", V(0, 0, 0))
            world.tick(3, following, **ticks)
            self.assertTrue(following.ready, "a finished task never keeps the next one waiting")

    def test_a_long_legitimate_wait_far_from_the_human_is_never_cancelled(self):
        for world, ticks in both(self):
            lever = Adapter(world)
            world.tick(4, lever, **ticks)
            world.human.ActorLocation = V(0, 60000, 9000)
            lease = world.ItoAssistState.Serial
            world.tick(60, lever, **ticks)
            self.assertTrue(lever.ready)
            self.assertEqual(world.ItoAssistState.Serial, lease, "one lease for the whole wait")
            self.assertLess(world.companion.ActorLocation.Distance(lever.station), 151)

    def test_only_one_mechanism_moves_the_companion_and_the_first_one_keeps_it(self):
        for world, ticks in both(self):
            first, urgent = Adapter(world, "First", V(3000, 0, 0)), Adapter(world, "Urgent", V(-3000, 0, 0), priority=50)

            def adapters():
                first()
                if world.now > 1001:
                    urgent()
            world.tick(8, adapters, **ticks)
            self.assertTrue(first.ready)
            self.assertFalse(urgent.ready)
            frames = [frame for frame, _ in world.moves]
            self.assertEqual(len(frames), len(set(frames)), "one movement request per frame")
            self.assertEqual(world.ItoAssistState.Serial, 1)

    def test_before_the_lease_the_more_urgent_need_wins_in_any_tick_order(self):
        for human in HUMANS:
            for reverse in (False, True):
                with self.subTest(human=human, reverse=reverse):
                    world = World(human)
                    pair = [Adapter(world, "Later", V(500, 0, 0)), Adapter(world, "Urgent", V(-500, 0, 0), priority=50)]
                    world.tick(2, lambda: [adapter() for adapter in (reversed(pair) if reverse else pair)])
                    self.assertEqual(world.ItoAssist.CurrentFamily(), "Urgent")

    def test_a_switch_gives_the_task_to_the_new_companion_and_leaves_nothing_on_the_old_one(self):
        for world, ticks in both(self):
            lever = Adapter(world)
            world.tick(4, lever, **ticks)
            old = world.companion
            world.switch()
            self.assertFalse(world.ItoAssist.IsBusy())
            self.assertIsNone(world.mover, "the controlled character keeps no companion movement")
            world.tick(4, lever, **ticks)
            self.assertTrue(lever.ready)
            self.assertIs(world.ItoAssist.OwnerPlayer(), world.companion)
            self.assertIsNot(world.ItoAssist.OwnerPlayer(), old)
            world.switch()
            world.switch()
            world.tick(4, lever, **ticks)
            self.assertIs(world.ItoAssist.OwnerPlayer(), world.companion)

    def test_the_human_is_never_the_one_a_task_moves(self):
        for world, ticks in both(self):
            lever, at = Adapter(world, station=V(2500, 0, 0)), world.human.ActorLocation
            world.tick(1, lever, **ticks)
            self.assertEqual(world.human.ActorLocation.Distance(at), 0)
            world.switch()
            at = world.human.ActorLocation
            world.tick(1, lever, **ticks)
            self.assertEqual(world.human.ActorLocation.Distance(at), 0)

    def test_death_respawn_cutscene_and_loading_pause_the_task_and_it_goes_on_afterwards(self):
        def dead(world, on, who):
            who.Health.bIsDead = on

        def respawning(world, on, who):
            who.Respawn.bIsRespawning = on

        def cutscene(world, on, who):
            world.may.bIsControlledByCutscene = world.cody.bIsControlledByCutscene = on

        def sequence(world, on, who):
            who.sequence = Thing(Name=Text("Intro")) if on else None

        def loading(world, on, who):
            world.loading = on
        for state in (dead, respawning, cutscene, sequence, loading):
            for human in HUMANS:
                for whose in ("human", "companion"):
                    with self.subTest(state=state.__name__, human=human, whose=whose):
                        world = World(human)
                        lever = Adapter(world, station=V(4000, 0, 0))
                        world.tick(1, lever)
                        state(world, True, getattr(world, whose))
                        world.tick(DT, lever)
                        at, moves = world.companion.ActorLocation, len(world.moves)
                        world.tick(10, lever)
                        self.assertEqual((world.companion.ActorLocation.Distance(at), len(world.moves)), (0, moves), "no movement writer while the game holds the players")
                        self.assertFalse(world.ItoCoopTask.CanAct(lever.mechanism))
                        state(world, False, getattr(world, whose))
                        world.tick(12, lever)
                        self.assertTrue(lever.ready)

    def test_an_unloaded_mechanism_or_a_silent_adapter_never_keeps_the_companion(self):
        for world, ticks in both(self):
            lever = Adapter(world)
            world.tick(4, lever, **ticks)
            lever.mechanism.dead = True
            world.tick(2, lever, **ticks)
            self.assertFalse(world.ItoAssist.IsBusy())
            again = Adapter(world, "NextLevel", V(0, 0, 0))
            world.tick(4, again, **ticks)
            self.assertTrue(again.ready)
            again.needed = False
            world.tick(2, again, **ticks)
            self.assertFalse(world.ItoAssist.IsBusy())

    def test_a_confirmation_counts_once(self):
        for world, ticks in both(self):
            lever = Adapter(world)
            world.tick(4, lever, **ticks)
            for _ in range(3):
                world.ItoCoopTask.Confirm(lever.mechanism, "opened")
            self.assertEqual(len(world.ItoAssistState.FinishedObjects), 1)

    def test_two_players_get_no_companion_task(self):
        world = World()
        world.session = False
        lever = Adapter(world)
        world.tick(4, lever)
        self.assertFalse(lever.ready)
        self.assertEqual(world.moves, [])

    def test_a_defect_in_the_role_change_is_noticed(self):
        """The task of the old companion survives the switch when its deactivation cleans nothing: the suite must see it."""
        broken = SOURCES["ItoCoopTask"].replace("if (State != nullptr && State.Active.Companion == Player)", "if (State == nullptr)")
        self.assertNotEqual(broken, SOURCES["ItoCoopTask"])
        world = World("Cody", {"ItoCoopTask": broken})
        lever = Adapter(world)
        world.tick(4, lever)
        world.switch()
        self.assertTrue(world.ItoAssist.IsBusy())


class AuthorityTests(unittest.TestCase):
    @staticmethod
    def claim(world, owner="Boss", **fields):
        claim = world.scope["FItoClaim"]()
        for name, value in {"Owner": owner, "Sequence": "fight", **fields}.items():
            setattr(claim, name, value)
        return claim

    def test_a_claim_holds_against_others_and_lapses_when_its_owner_stops(self):
        world = World()
        generation = world.ItoAuthority.PostAs(self.claim(world), "May")
        self.assertGreater(generation, 0)
        self.assertEqual(world.ItoAuthority.PostAs(self.claim(world, "Ride"), "May"), 0)
        self.assertFalse(world.ItoAuthority.FollowAllowed())
        self.assertTrue(world.ItoAuthority.Rejects("Smart Follow regroup", "too far"))
        world.now += 1.1
        self.assertFalse(world.ItoAuthority.HasClaim())
        self.assertTrue(world.ItoAuthority.FollowAllowed())
        self.assertFalse(world.ItoAuthority.Rejects("Smart Follow regroup", "too far"))
        self.assertGreater(world.ItoAuthority.PostAs(self.claim(world, "Ride"), "May"), generation)

    def test_after_a_switch_the_old_owners_late_release_is_ignored(self):
        world = World()
        old = world.ItoAuthority.PostAs(self.claim(world), "May")
        new = world.ItoAuthority.PostAs(self.claim(world), "Cody")
        world.ItoAuthority.ReleaseGeneration("Boss", old, "the role moved")
        self.assertEqual(world.ItoAuthority.ClaimOwner(), "Boss")
        world.ItoAuthority.ReleaseGeneration("Boss", new, "victory")
        self.assertFalse(world.ItoAuthority.HasClaim())

    def test_nobody_but_the_claims_owner_moves_the_companion_and_only_inside_its_area(self):
        world = World()
        world.ItoAuthority.PostAs(self.claim(world, bHasArea=True, AreaName="the arena", AreaCenter=V(0, 0, 0), AreaRadius=1000.0, bCompanionInside=True), "May")
        allows = world.ItoAuthority.AllowsCompanionAt
        self.assertFalse(allows("Recall", V(0, 0, 0), ""))
        self.assertTrue(allows("Boss", V(500, 0, 0), ""))
        self.assertFalse(allows("Boss", V(5000, 0, 0), ""))
        world.now += 1.1
        self.assertTrue(allows("Recall", V(5000, 0, 0), ""))


class RecallTests(unittest.TestCase):
    def test_an_automatic_recall_never_breaks_a_position_or_a_separated_puzzle_and_the_players_does(self):
        for human in HUMANS:
            for apart in (False, True):
                with self.subTest(human=human, apart=apart):
                    world = World(human)
                    puzzle = Thing(Name=Text("Gate"), ActorLocation=V())
                    if apart:
                        world.ItoAssist.NoteSeparation(puzzle, "two towers")
                    else:
                        world.ItoAssist.HoldPosition(world.companion, puzzle, "keeps the gate open", False)
                    world.ItoRecall.Request("distance", True, True)
                    self.assertFalse(world.ItoRecall.IsPending())
                    world.ItoRecall.Request("controller", True)
                    self.assertTrue(world.ItoRecall.IsPending())

    def test_an_automatic_recall_already_waiting_gives_way_to_a_puzzle_that_starts(self):
        world = World()
        world.ItoRecall.Request("distance", True, True)
        world.ItoAssist.NoteSeparation(Thing(Name=Text("Gate"), ActorLocation=V()), "two towers")
        self.assertTrue(world.ItoRecall.DropsAutomatic(world.ItoRecallState, "before the teleport"))
        self.assertFalse(world.ItoRecall.IsPending())

    def test_a_request_waits_out_loads_cutscenes_deaths_and_claims_without_expiring(self):
        world = World()
        state, recall = world.ItoRecallState, world.ItoRecall
        recall.Request("controller", True)

        def hold(seconds, reason):
            for _ in range(int(seconds)):
                world.now += 1
                if reason == "claim":
                    world.ItoAuthority.PostAs(AuthorityTests.claim(world), "May")
                blocker = recall.Blocker(world.companion, world.human)
                self.assertTrue(blocker, reason)
                recall.Wait(state, blocker)
                self.assertFalse(recall.Expired(state), reason)
        world.loading = True
        hold(90, "loading")
        world.loading = False
        world.human.bIsControlledByCutscene = True
        hold(90, "cutscene")
        world.human.bIsControlledByCutscene = False
        world.companion.Health.bIsDead = True
        hold(90, "death")
        world.companion.Health.bIsDead = False
        hold(90, "claim")
        world.now += 1.1
        self.assertEqual(recall.Blocker(world.companion, world.human), "")
        world.now += 61
        self.assertTrue(recall.Expired(state), "with nothing in the way a request that finds no spot ends")
        self.assertFalse(recall.IsPending())

    def test_a_switch_moves_a_pending_request_to_the_new_companion(self):
        for human in HUMANS:
            with self.subTest(human=human):
                world = World(human)
                world.ItoRecall.Request("controller", True)
                world.switch()
                world.ItoRecall.Retarget(world.ItoRecallState, world.companion)
                self.assertIs(world.ItoRecallState.Companion, world.companion)

    def test_a_position_ends_with_the_switch_and_with_its_mechanism(self):
        for human in HUMANS:
            with self.subTest(human=human):
                world = World(human)
                puzzle = Thing(Name=Text("Gate"), ActorLocation=V())
                world.ItoAssist.HoldPosition(world.companion, puzzle, "keeps the gate open", False)
                self.assertTrue(world.ItoAssist.KeepsPlace())
                holder = world.companion
                world.switch()
                self.assertFalse(world.ItoAssist.HoldsPosition(holder), "the controlled character is held nowhere")
                world.ItoAssist.HoldPosition(world.companion, puzzle, "keeps the gate open", False)
                puzzle.dead = True
                self.assertFalse(world.ItoAssist.KeepsPlace())


class HeldDeathTests(unittest.TestCase):
    @staticmethod
    def held(human="Cody", sources=None):
        world = World(human, sources)
        world.human.Health.bIsDead, world.human.Respawn.bRespawnBlocked = True, True
        return world

    @staticmethod
    def run_guard(world, seconds):
        for _ in range(round(seconds / DT)):
            world.now += DT
            world.ItoRespawnGuard.Update(world.human, DT)

    def test_a_death_the_game_never_ends_becomes_one_original_game_over(self):
        for human in HUMANS:
            with self.subTest(human=human):
                world = self.held(human)
                self.run_guard(world, 7.5)
                self.assertEqual(world.game_overs, 0)
                self.run_guard(world, 30)
                self.assertEqual(world.game_overs, 1)

    def test_the_games_own_resolutions_are_left_alone(self):
        cases = {
            "loading": lambda w: setattr(w, "loading", True), "minigame": lambda w: setattr(w, "minigame", True), "two players": lambda w: setattr(w, "session", False),
            "companion dead too": lambda w: setattr(w.companion.Health, "bIsDead", True), "cutscene": lambda w: setattr(w.human, "bIsControlledByCutscene", True),
            "companion's sequence": lambda w: setattr(w.companion, "sequence", Thing(Name=Text("Intro"))), "respawning": lambda w: setattr(w.human.Respawn, "bIsRespawning", True),
            "game over running": lambda w: setattr(w.human.Respawn, "bIsGameOver", True), "respawn free": lambda w: setattr(w.human.Respawn, "bRespawnBlocked", False)}
        for name, change in cases.items():
            with self.subTest(name):
                world = self.held()
                change(world)
                self.run_guard(world, 30)
                self.assertEqual(world.game_overs, 0)

    def test_a_guard_that_repeats_the_game_over_is_noticed(self):
        broken = SOURCES["ItoRespawnGuard"].replace("if (State.bTriggered)\n", "if (State.HeldFor < 0.f)\n")
        self.assertNotEqual(broken, SOURCES["ItoRespawnGuard"])
        world = self.held(sources={"ItoRespawnGuard": broken})
        self.run_guard(world, 30)
        self.assertGreater(world.game_overs, 1)


if __name__ == "__main__":
    unittest.main()
