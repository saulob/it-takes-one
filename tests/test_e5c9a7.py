"""E5C9A7: the playable parts of A Grand Finale stay in the human's hands (log 088: ITO-N5TG6D, ITO-Q37X53, ITO-4J7UYK).
The shipped hand-over, switch, hold and report functions run with the original kiss capabilities of the installed game; the level's
sequences and the controller routing are modelled after its bytecode and the log. Runtime is tested manually."""
import re
import unittest
from types import SimpleNamespace as NS

import as_subset as subset
import test_c9a6f3 as attic
from helpers import REAL_GAME, ROOT
from test_b8f3d6 import Finale
from test_c9a6f3 import ATTIC, DT
from test_coop_garden import body, patched
from test_d7a3f8 import ATTIC_CALLS, END, ENUMS, PLACED, Name, at
from test_spaced_out_sidescroller import source

V, Text, Array = subset.Vector, subset.Text, subset.Array
SMOOCH = "Cake/LevelSpecific/Music/Smooch/"
PASSAGE, CONTROL = source("ItoAtticPassage.as"), source("ItoControl.as")


class Ending(Finale):
    """The level's own order: each interaction starts a sequence that frees the next walker before it is over."""
    SEQUENCE = 3.0

    def begin(self, index):
        super().begin(index)
        self.index, self.next_at, self.frozen, self.shown = index, None, None, []

    def originals(self):
        super().originals()
        self.shown.append((self.human_name, self.human_name if not self.attic.WatchesCompanion() else self.companion.name))
        if self.next_at is None and len(self.used) == self.index + 1 - self.first:
            self.unready, self.next_at = {"May", "Cody"}, self.now + self.SEQUENCE
            self.running = {"May": set(), "Cody": set()}
        elif self.next_at is not None and self.now >= self.next_at - 1 and self.index < 2 and not any(self.running.values()):
            stored = self.next_at
            super_begin = Finale.begin
            super_begin(self, self.index + 1)
            self.index += 1
            self.next_at = stored
        elif self.next_at is not None and self.now >= self.next_at:
            self.unready, self.next_at = set(), None if any(self.running.values()) else float("inf")

    first = 0


class HandOverCases(unittest.TestCase):
    def play(self, human, first=0):
        world = Ending(human, V(), V(), end=True)
        world.first = first
        world.begin(first)
        self.assertTrue(world.run(150, lambda: len(world.used) == 3 - first), (human, first, world.used, world.human_name))
        return world

    def test_every_walk_is_the_humans_from_any_checkpoint(self):
        walks = [("OneShotInteraction_2", "May"), ("OneShotInteraction_1", "Cody"), ("OneShotInteraction_3", "May")]
        for human in ("May", "Cody"):
            for first in range(3):
                world = self.play(human, first)
                self.assertEqual(world.used, walks[first:])
                changes = sum(a != b for a, b in zip([human] + [w for _, w in walks[first:]], [w for _, w in walks[first:]]))
                self.assertEqual(len(world.swaps), changes, "one change of control per real change of walker")
                self.assertEqual((world.routed, world.placed, getattr(world, "restored", 0)), (world.human_name, [], 0))

    def test_no_change_of_control_inside_a_sequence(self):
        world = Ending("May", V(), V(), end=True)
        world.begin(0)
        world.run(60, lambda: world.used)
        world.run(2.5)
        self.assertTrue(world.running["Cody"], "the level already moves Cody while its sequence still plays")
        self.assertEqual((world.swaps, world.human_name), ([], "May"))
        self.assertIn("waiting: a cutscene controls the players", str(world.attic.TransferText()))
        world.run(1)
        self.assertEqual((len(world.swaps), world.human_name), (1, "Cody"))

    def test_screen_controller_and_walker_agree(self):
        world = Ending("Cody", V(), V(), end=True)
        world.begin(0)
        world.run(1)
        self.assertEqual((world.human_name, world.routed, world.activity), ("May", "May", "Your part: walk to the stage"))
        self.assertFalse(world.attic.WatchesCompanion())
        line = str(world.attic.DescribeShow())
        for part in ("active character May", "human controls May", "screen shows May", "control transfer done, the human has May", "OneShotInteraction_2"):
            self.assertIn(part, line)

    def test_log_088_may_on_the_levels_own_path_is_recognised(self):
        for x, y in ((98182, 11841), (99304, 10294), (99397, 10328), (100723, 13508)):
            world = Finale("Cody", V(), V(), end=True)
            world.hold(2)
            world.cody.ActorLocation, world.may.ActorLocation = V(97822, 15369, 8785), V(x, y, 7704)
            world.run(1)
            self.assertEqual((world.human_name, len(world.swaps)), ("May", 1), (x, y))
            world.run(1)
            self.assertIn("May's walk to the curtain", str(world.attic.DescribeShow()))

    def test_view_cannot_leave_the_one_who_walks(self):
        world = Finale("May", V(), V(), end=True)
        world.hold(0)
        world.run(1)
        self.assertEqual(world.controls.SwitchRefusal(world.may), "only May can move in this part of the show")
        world.controls.RequestSwitch(world.may)
        world.run(3)
        self.assertEqual((world.human_name, world.swaps), ("May", []))
        world.running = {"May": set(), "Cody": set()}
        world.run(1)
        self.assertEqual(world.controls.SwitchRefusal(world.may), "", "the rule ends with the walk")

    def test_a_controller_that_does_not_move(self):
        world = Finale("Cody", V(), V(), end=True)
        world.hold(0)
        world.stuck = 1
        world.run(5)
        self.assertEqual((world.human_name, world.routed), ("May", "May"), "the second path of the switch")
        world = Finale("Cody", V(), V(), end=True)
        world.hold(0)
        world.stuck = 10 ** 6
        world.run(30)
        self.assertEqual((world.human_name, len(world.swaps)), ("Cody", 4), "two requests with two paths each, never an endless loop")
        self.assertIn("failed, the controller stayed on Cody", str(world.attic.DescribeShow()))

    def test_one_log_line_per_change(self):
        world = self.play("Cody")
        self.assertEqual(sum("control goes from" in line for line in world.logs), 3)

    def test_nothing_walks_or_interacts_for_the_human(self):
        step = body(PASSAGE, "bool StepEnding(")
        for banned in ("UseOneShot", "MoveToward", "ItoCoopTask::Post"):
            self.assertNotIn(banned, step)
        self.assertNotIn("ShowWalk\"", PASSAGE)
        self.assertNotIn("ItoConfig::Set", body(CONTROL, "void RequestSwitch(") + body(CONTROL, "void Commit("), "the chosen character stays as configured")


class Smooth:
    """FHazeAcceleratedFloat: critically damped, close to the target after the given time."""
    def __init__(self):
        self.Value, self.speed = 0.0, 0.0

    def SnapTo(self, value):
        self.Value, self.speed = value, 0.0

    def AccelerateTo(self, target, duration, dt):
        rate = 5.0 / duration
        self.speed += (rate * rate * (target - self.Value) - 2 * rate * self.speed) * dt
        self.Value += self.speed * dt


@unittest.skipUnless((REAL_GAME / "Nuts/Script" / SMOOCH / "Smooch.as").exists(), "game not installed")
class DuetCases(unittest.TestCase):
    def build(self, human, busy=False, solo=True):
        world = NS(now=100.0, human=human, pressed=set(), done=0, logs=[], loading=False)
        both = {n: NS(name=n, IsMay=lambda n=n: n == "May") for n in ("May", "Cody")}
        for name, player in both.items():
            player.OtherPlayer = both["Cody" if name == "May" else "May"]
            player.RequestLocomotion = lambda _: None
        comps = {n: NS(bIsHolding=False, bHasFinished=False, Progress=0.0, FinishProgress=lambda: setattr(world, "done", world.done + 1),
                       ButtonWidget=NS(FadeIn=lambda: None, FadeOut=lambda: None)) for n in both}
        roles = NS(IsCompanion=lambda p: solo and p.name != world.human, GetHuman=lambda: both[world.human], IsSessionActive=lambda: solo, ShouldAdapt=lambda *_: solo)
        log = NS(Info=lambda tag, line: world.logs.append(str(line)), PlayerName=lambda p: Text(p.name))
        fields = {m[2]: {"float": 0.0, "bool": False, "int": 0, "FString": Text()}.get(m[1], Array() if m[1].startswith("TArray") else None)
                  for m in re.finditer(r"^\t([\w<>]+) (\w+)(?: = [^;]+)?;", ATTIC[ATTIC.index("class UItoAtticState"):ATTIC.index("namespace UItoAtticState")], re.M)}
        fields.update(SeenAt=-100.0, DuetAt=-100.0, WalkSeenAt=-100.0)
        state = NS(**fields)
        found, _ = subset.load(ATTIC[ATTIC.index("namespace ItoAttic\n"):], ATTIC_CALLS, subset.Names("ItoAttic", ENUMS), {
            "UItoAtticState": NS(Get=lambda: state), "ItoSolo": roles, "ItoLog": log, "Time": NS(GetRealTimeSeconds=lambda: world.now), "System": NS(IsValid=lambda a: a is not None), "int": int})
        world.attic = NS(**{**subset.constants(ATTIC), **found, "NoteCompleted": lambda puzzle, why: world.logs.append(f"{puzzle}: {why}")})
        users = NS(Get=lambda p: comps[p.name])
        smooch = (REAL_GAME / "Nuts/Script" / SMOOCH / "Smooch.as").read_text(encoding="utf-8-sig").replace("for(auto Player", "for (AHazePlayerCharacter Player").replace("auto SmoochComp", "USmoochUserComponent SmoochComp").replace("Count++", "Count += 1")
        shared, scope = subset.load(smooch, ["GetSmoochNumPlayersHolding", "HasBothPlayersFinishedSmooch"], subset.Names("none", {}), {"USmoochUserComponent": users, "Game": NS(Players=[both["May"], both["Cody"]])})
        numbers = subset.constants(smooch)
        world.parts = {}
        for name, player in both.items():
            common = {**numbers, **shared, "Player": player, "Owner": player, "SmoochComp": comps[name], "ItoSolo": roles, "ItoLog": log, "ItoAttic": world.attic, "USmoochUserComponent": users,
                      "FMath": NS(Min=min, Max=max), "ItoAssist": NS(ReportMechanism=lambda *_: None, IsBusy=lambda: busy, Owns=lambda _: False),
                      "ItoCoop": NS(Simplifies=lambda mechanism, family: mechanism is not None and not world.loading and solo),
                      "IsActioning": lambda _, n=name: n in world.pressed, "ActionNames": NS(InteractionTrigger=0)}
            hold = subset.load(patched(SMOOCH + "SmoochHoldCapability.as").replace("    ", "\t"), ["ShouldActivate", "ShouldDeactivate", "OnActivated", "OnDeactivated", "PreTick", "ItoUpdateHumanHolds"],
                               subset.Names("none", {"EHazeNetworkActivation::DontActivate": 0, "EHazeNetworkActivation::ActivateUsingCrumb": 1, "EHazeNetworkDeactivation::DontDeactivate": 0, "EHazeNetworkDeactivation::DeactivateUsingCrumb": 1}),
                               {**common, "HoldTime": 0.0, "bItoHumanHolds": False})
            kiss = subset.load((REAL_GAME / "Nuts/Script" / SMOOCH / "SmoochCapability.as").read_text(encoding="utf-8-sig").replace("    ", "\t"), ["TickActive"], subset.Names("none", {}), {
                **common, "AcceleratedTime": Smooth(), "BaseProgress": 0.0, "PeekProgress": 0.0, "FHazeRequestLocomotionData": lambda: NS(), "PrintToScreen": lambda _: None})
            world.parts[name] = (hold[0], kiss[0], comps[name])
        world.comps, world.shared, world.state = comps, shared, state
        return world

    def run_for(self, world, seconds):
        for _ in range(int(seconds / DT)):
            world.now += DT
            for hold, kiss, comp in world.parts.values():
                hold["PreTick"](DT)
                if not comp.bIsHolding and hold["ShouldActivate"]():
                    hold["OnActivated"](None)
                elif comp.bIsHolding and hold["ShouldDeactivate"]():
                    hold["OnDeactivated"](None)
                kiss["TickActive"](DT)
            if world.done == 0 and world.shared["GetSmoochNumPlayersHolding"]() == 2 and world.shared["HasBothPlayersFinishedSmooch"]():
                world.done += 1

    def test_one_controller_finishes_the_kiss(self):
        for human in ("May", "Cody"):
            for busy in (False, True):
                world = self.build(human, busy)
                self.run_for(world, 2)
                self.assertEqual(world.shared["GetSmoochNumPlayersHolding"](), 0, "nothing happens without the human")
                world.pressed = {human}
                self.run_for(world, 1)
                self.assertEqual(world.shared["GetSmoochNumPlayersHolding"](), 2, (human, busy))
                self.assertEqual(world.done, 0)
                self.run_for(world, 34)
                self.assertEqual(world.done, 1)
                self.assertIn("Final interaction: both characters held to the end", world.logs)
                self.assertIn("blocked by: none, both finished", str(world.attic.DuetText()))

    def test_letting_go_early_lets_the_companion_go(self):
        world = self.build("May")
        world.pressed = {"May"}
        self.run_for(world, 5)
        world.pressed = set()
        self.run_for(world, 0.2)
        self.assertEqual(world.shared["GetSmoochNumPlayersHolding"](), 0)
        self.run_for(world, 60)
        self.assertEqual(world.done, 0)
        self.assertAlmostEqual(world.parts["Cody"][2].Progress, world.state.DuetBoth / 24, 2, "only the time both held counts")
        self.assertIn("the human is not holding the interaction button", str(world.attic.DuetText()))
        self.assertIn("confirmed together 4 s", str(world.attic.DuetText()))
        world.pressed = {"May"}
        self.run_for(world, 34)
        self.assertEqual(world.done, 1, "the hold goes on from the original progress")

    def test_an_input_left_on_the_companion_never_holds_for_it(self):
        world = self.build("May")
        world.pressed = {"Cody"}
        self.run_for(world, 40)
        self.assertEqual((world.shared["GetSmoochNumPlayersHolding"](), world.done), (0, 0))

    def test_two_players_keep_the_original_rule(self):
        world = self.build("May", solo=False)
        world.pressed = {"May"}
        self.run_for(world, 40)
        self.assertEqual((world.shared["GetSmoochNumPlayersHolding"](), world.done), (1, 0))
        world.pressed = {"May", "Cody"}
        self.run_for(world, 34)
        self.assertEqual(world.done, 1)

    def test_the_original_action_is_used(self):
        text = patched(SMOOCH + "SmoochHoldCapability.as")
        self.assertEqual(set(re.findall(r"IsActioning\((.*?)\)", text)), {"ActionNames::InteractionTrigger"})
        self.assertNotIn("CompanionPartFor", text)


class CheckpointLoadCases(unittest.TestCase):
    """Log 089: the ending's audio listener ran on the first frame of a direct load, before any camera existed."""
    LISTENER = "Vino/Audio/Capabilities/FullscreenListenerFollowCapability.as"

    def tick(self, text, share, mine, theirs):
        moved = []
        other = NS(GetCurrentlyUsedCamera=lambda: theirs)
        player = NS(GetCurrentlyUsedCamera=lambda: mine, OtherPlayer=other, PlayerHazeAkComp=NS(SetRTPCValue=lambda *_: None))
        audio = NS(UpdateListenerTransform=lambda _, place, ratio: moved.append(place), GetPlayerScreenPosition=lambda *_: False)
        found, _ = subset.load(text.replace("    ", "\t").replace("if(", "if (").replace("HazeAudio::RTPC::", "RTPC::"), ["TickActive"], subset.Names("none", {}), {
            "PlayerOwner": player, "SceneView": NS(GetPlayerViewSizePercentage=lambda _: share), "HazeAudio": audio, "FVector2D": lambda: V()})
        found["TickActive"](DT)
        return moved

    def test_no_camera_yet_is_survived_and_the_camera_is_followed_after(self):
        shipped = patched(self.LISTENER)
        original = (REAL_GAME / "Nuts/Script" / self.LISTENER).read_text(encoding="utf-8-sig")
        mine, theirs = NS(GetWorldLocation=lambda: V(1), GetOwner=lambda: None), NS(GetWorldLocation=lambda: V(2), GetOwner=lambda: None)
        for share in (0.0, 1.0):
            with self.assertRaises(AttributeError):
                self.tick(original, share, None, None)
            self.assertEqual(self.tick(shipped, share, None, None), [])
            self.assertEqual([p.X for p in self.tick(shipped, share, mine, theirs)], [1 if share else 2])


class Wiring(unittest.TestCase):
    def test_reported_and_registered(self):
        self.assertIn('Field(Id, "grand_finale", ItoAttic::DescribeShow());', source("ItoReport.as"))
        self.assertIn("return ItoAttic::SwitchRefusal(From);", body(CONTROL, "FString SwitchRefusal("))
        self.assertIn("Invoke-UnitModule 'test_e5c9a7'", (ROOT / "tools/test.ps1").read_text(encoding="utf-8"))


    @unittest.skipUnless((REAL_GAME / "Nuts/Content/Paks").exists(), "game not installed")
    def test_the_cooked_level_ends_the_campaign_itself(self):
        catalog = attic.mechanism_catalog
        package = "Nuts/Content/Maps/Music/Ending/Music_Ending_BP.umap"
        header = attic.ue_assets.read_asset(sorted((REAL_GAME / "Nuts/Content/Paks").glob("*.pak")), package)
        loaded = attic.ue_assets.Package(*header)
        names = {str(n) for n in loaded.names}
        for needed in ("StartSmooch", "EndSmooch", "TriggerEndCutscene", "ActivateProgressPoint", "AutoMoveSpline2", "CT_Music_Ending_Smooch_2"):
            self.assertTrue(any(needed in n for n in names), needed)


if __name__ == "__main__":
    unittest.main()
