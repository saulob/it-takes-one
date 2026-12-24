"""Leaving a level for another in one process: the shared states outlive the actors and the clock may jump. The shipped rules run through
as_subset on the harness of test_companion_core; the log lines are those of log 087, where the owner swung between two states for minutes."""
import re
import unittest
from types import SimpleNamespace as NS

import as_subset as subset
import test_companion_core as core
from helpers import ROOT

SCRIPTS = ROOT / "mod" / "Script" / "ItTakesOne"
V, Text, Thing = core.V, core.Text, core.Thing


def script(name):
    return (SCRIPTS / f"{name}.as").read_text(encoding="utf-8").replace("\r\n", "\n")


def busy(human):
    """A session in the middle of everything: a leased task, a held position, a separated puzzle, a claim and a waiting recall."""
    world = core.World(human)
    lever = core.Adapter(world, station=V(4000, 0, 0))
    world.tick(1, lever)
    puzzle = Thing(Name=Text("Gate"), ActorLocation=V())
    world.ItoAssist.NoteSeparation(puzzle, "two towers")
    world.ItoAssist.HoldPosition(world.companion, puzzle, "keeps the gate open", False)
    claim = core.AuthorityTests.claim(world)
    world.ItoAuthority.PostAs(claim, human)
    world.ItoRecall.Request("controller", True)
    return world, lever, puzzle


def leave(world, *things):
    """Back to the menu: the level's actors are destroyed, the singletons stay."""
    world.loading = True
    for thing in things:
        thing.dead = True
    world.tick(0.5)
    world.loading = False


class ChapterChangeTests(unittest.TestCase):
    def assert_clean(self, world):
        self.assertFalse(world.ItoAssist.IsBusy(), "no lease of the old level")
        self.assertIsNone(world.ItoAssist.SeparatedPuzzle())
        self.assertFalse(world.ItoAuthority.HasClaim())

    def works(self, world):
        lever = core.Adapter(world, "NextChapter", V(600, 0, 0))
        world.ItoRecallState.bPending = False
        world.tick(6, lever)
        self.assertTrue(lever.ready, "the companion does its part in the next chapter")
        lever.human_done = True
        world.tick(2, lever)
        self.assertEqual((lever.done, world.ItoAssist.IsBusy()), (1, False))

    def test_the_next_chapter_starts_clean_after_any_time_in_the_menu(self):
        for human in core.HUMANS:
            for jump in (0.0, 30.0, 3600.0, 90000.0):
                with self.subTest(human=human, jump=jump):
                    world, lever, puzzle = busy(human)
                    leave(world, lever.mechanism, puzzle)
                    world.now += jump
                    world.tick(1.5)
                    self.assert_clean(world)
                    self.works(world)

    def test_the_clock_starting_over_leaves_no_old_actor_in_charge(self):
        for human in core.HUMANS:
            with self.subTest(human=human):
                world, lever, puzzle = busy(human)
                leave(world, lever.mechanism, puzzle)
                world.now = 2.0
                world.tick(1.5)
                self.assertFalse(world.ItoAssist.IsBusy())
                self.assertIsNone(world.ItoAssist.SeparatedPuzzle(), "a destroyed puzzle separates nobody, whatever the clock says")
                self.works(world)

    def test_a_character_gone_with_the_level_keeps_nothing(self):
        for human in core.HUMANS:
            with self.subTest(human=human):
                world, lever, puzzle = busy(human)
                leave(world, lever.mechanism, puzzle, world.may, world.cody)
                world.may, world.cody = core.Character(world, "May", V()), core.Character(world, "Cody", V(200, 0, 0))
                world.human = world.may if human == "May" else world.cody
                world.tasks = {id(player): world.capability(player) for player in (world.may, world.cody)}
                for space in world.tasks.values():
                    space.update({key: value for key, value in world.scope.items() if key not in space})
                world.tick(1.5)
                self.assert_clean(world)
                self.works(world)


class Telemetry:
    """The shipped counting of repeated lines; its map reads fill an out value."""

    def __init__(self):
        self.now, self.lines = 1000.0, []
        text = script("ItoLog")
        counting = re.sub(r"(\w+)\.Find\(Key, (\w+)\);", r"\2 = Pick(\1, Key, \2);", text)
        limits = {name: int(value) for name, value in re.findall(r"^\t(?:int|float) (Repeat\w+) = (\d+)(?:\.f)?;$", text, re.M)}
        count = subset.load(counting, ["RepeatsLeftOut"], subset.Names("", {}), {**limits, "FMath": NS(Max=max), "Pick": lambda found, key, other: found.get(key, other),
            "RepeatStart": core.Map(), "RepeatCount": core.Map(), "Time": NS(GetRealTimeSeconds=lambda: self.now)})[0]
        self.repeated = subset.load(text, ["Repeated"], subset.Names("ItoLog", {}), {"UItoTelemetry": NS(Get=lambda: NS(**count)), "Info": lambda kind, line: self.lines.append(str(line))})[0]["Repeated"]


class RepeatedLineTests(unittest.TestCase):
    PAIR = (("owner:a>b", "Smart Follow -> generic recovery"), ("owner:b>a", "generic recovery -> Smart Follow"))

    def test_an_endless_swing_keeps_its_first_lines_and_the_count_of_the_rest(self):
        log = Telemetry()
        for swing in range(80):
            log.repeated(self.PAIR[swing % 2][0], "Authority", self.PAIR[swing % 2][1])
            log.now += 1.5
        self.assertEqual(log.lines[:8], [self.PAIR[i % 2][1] for i in range(8)], "the first four of each way in full")
        self.assertLess(len(log.lines), 45)
        self.assertTrue(any("more of this change left out" in line for line in log.lines))
        left_out = sum(int(n) for n in re.findall(r"\((\d+) more", "\n".join(log.lines)))
        self.assertGreaterEqual(len(log.lines) + left_out, 60, "nothing disappears without a count")

    def test_ordinary_changes_and_other_changes_are_all_written(self):
        log = Telemetry()
        for change in range(20):
            log.repeated("mode:Follow>Hold", "Companion", f"change {change}")
            log.now += 10
        self.assertEqual(log.lines, [f"change {n}" for n in range(20)])
        for change in range(30):
            log.repeated(f"mode:{change}", "Companion", "other")
        self.assertEqual(len(log.lines), 50)

    def test_a_clock_that_starts_over_silences_nothing(self):
        log = Telemetry()
        for _ in range(6):
            log.repeated("k", "Move", "before")
        log.now = 1.0
        log.repeated("k", "Move", "after")
        self.assertIn("after (2 more of this change left out)", log.lines)

    def test_only_the_lines_changed_not_the_recovery(self):
        owner = script("ItoAuthority")
        self.assertIn('ItoLog::Repeated("owner:"', owner)
        self.assertIn("State.LoggedOwner = Decided.Owner;", owner)
        mode = script("ItoCompanionCapability")
        self.assertRegex(mode, r'ItoLog::Repeated\("mode:" [^\n]+\n\t\tMode = NewMode;')


class SmallStateTests(unittest.TestCase):
    def test_a_press_whose_character_is_gone_ends_quietly(self):
        end = subset.load(script("ItoSwingAssist"), ["EndPress"], subset.Names("ItoSwingAssist", {"EHazeActionState::Inactive": 0}), {})[0]["EndPress"]
        state = NS(bHeld=True, HeldBy=None, HeldAction="jump")
        end(state)
        self.assertFalse(state.bHeld)
        seen = []
        end(NS(bHeld=True, HeldAction="jump", HeldBy=NS(SetCapabilityActionState=lambda *what: seen.append(what))))
        self.assertEqual(seen, [("jump", 0)])

    def test_the_menu_knows_it_is_over_the_pause_while_the_engine_still_adds_it(self):
        """OnAdded runs inside AddFullscreenWidget, before Open has the widget to store."""
        text = script("ItoMenu")
        state = NS(Menu=None, bOverPause=False, OpenKey="", OpenedAt=0, bOpeningHeld=False)
        rules = {}
        seen = []

        def add(*_):
            seen.append(rules["IsOverPause"]())
            return NS()
        functions, _ = subset.load(text, ["IsOverPause", "Open"], subset.Names("ItoMenu", {"EHazeWidgetLayer::Menu": 0}), {
            "UItoMenuState": NS(Get=lambda: state), "ItoSolo": NS(GetHuman=lambda: None), "Refusal": lambda *_: Text(""), "ItoLog": NS(Info=lambda *_: None, Warning=lambda *_: None, PlayerName=lambda _: Text("May")),
            "ItoControl": NS(Routing=lambda: Text("")), "ItoConfig": NS(Summary=lambda: Text("")), "Time": NS(GetRealTimeSeconds=lambda: 1.0), "Widget": NS(AddFullscreenWidget=add),
            "UItoMenuWidget": NS(StaticClass=lambda: None), "Cast": lambda _, thing: thing})
        rules.update(functions)
        for over in (True, False):
            state.Menu = None
            functions["Open"]("F10", "F10", over)
        self.assertEqual(seen, [True, False])


if __name__ == "__main__":
    unittest.main()
