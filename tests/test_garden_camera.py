"""GARDEN-CAMERA-UX-DOCS-F4C8A2: the mole chase cameras for a human Cody and the shortcut column.

The camera calls come from the cooked level script and drive the shipped ItoSharedCamera; the native camera stack is faked (highest
priority, newest among equals, one level camera per player). Runtime is tested manually.
"""
import re
import unittest
from types import SimpleNamespace as NS

import as_subset as subset
from helpers import ROOT
from test_coop_garden import body
from test_a6d8f3 import INSTALLED, LevelBytecodeTests as Bytecode
from test_f8c4a7 import source
from test_f6b8d3 import menu_rows

SHARED, VIEW, REPORT, MENU, CONFIG = (source(n) for n in ("ItoSharedCamera.as", "ItoSoloViewCapability.as", "ItoReport.as", "ItoMenu.as", "ItoConfig.as"))
LEVEL_PATH = "/Game/Maps/Garden/MoleTunnels/Garden_MoleTunnels_Chase_BP.Garden_MoleTunnels_Chase_BP:PersistentLevel."
PRIORITY = {"Minimum": 0, "Low": 1, "Medium": 2, "High": 3, "Script": 5, "Cutscene": 6, "Maximum": 7}
STEPS = subset.enums(SHARED)
RULES = ["Decide", "BlendFor", "OwnerOf", "SharedBy", "NewSharedView", "GiveBackShared", "Update", "TakeShared", "NameOf", "NoteViewCamera", "PriorityName",
         "Orientation", "DescribePlayer", "Describe"]
DT = 0.1


class History(subset.Array):
    def RemoveAt(self, index):
        del self[index]


class Camera:
    def __init__(self, name, path=LEVEL_PATH, kind="AHazeCameraActor"):
        self.Name, self.path, self.kind = Named(name), path + name, kind

    def ActivateCamera(self, player, blend, instigator):
        player.activate(instigator, self, "Script", blend.BlendTime)


class Named(str):
    def ToString(self):
        return subset.Text(self)


class Vec:
    def __init__(self, along):
        self.along = along

    def DotProduct(self, _):
        return self.along


class Player:
    def __init__(self, name):
        self.name, self.Name, self.kind = name, Named(name), "Player"
        self.OtherPlayer, self.ActorForwardVector = None, None
        self.stack, self.current, self.blend = [], self, 0.0

    def IsCody(self):
        return self.name == "Cody"

    def activate(self, instigator, camera, priority, blend):
        self.stack = [e for e in self.stack if e[0] != instigator] + [(instigator, camera, priority, blend)]

    def DeactivateCameraByInstigator(self, instigator, _blend=-1.0):
        self.stack = [e for e in self.stack if e[0] != instigator]

    def deactivate(self, name):
        self.stack = [e for e in self.stack if e[1].Name != name]

    def post_work(self):
        best = max(range(len(self.stack)), key=lambda i: (PRIORITY[self.stack[i][2]], i), default=None)
        chosen = self if best is None else self.stack[best][1]
        if chosen is not self.current:
            self.blend = 0.0 if best is None else self.stack[best][3]
        self.current = chosen

    def GetCurrentlyUsedCamera(self):
        return subset.Struct(Owner=self.current, LastActivationBlend=subset.Struct(BlendTime=self.blend))

    def GetPlayerViewRotation(self):
        side = self.current is not self
        return subset.Struct(Pitch=0.0, Yaw=90.0 if side else 180.0, Vector=lambda: Vec(0.0 if side else 1.0))

    def GetActivationPriority(self, camera):
        return next((STEPS_AND_PRIORITY["EHazeCameraPriority::" + e[2]] for e in self.stack if e[1] is camera.Owner), 0)


STEPS_AND_PRIORITY = {**STEPS, **{"EHazeCameraPriority::" + k: v for k, v in PRIORITY.items()}}


class World:
    """One frame: the level script, the solo view capability of the human, then the native camera update."""

    def __init__(self, human="Cody"):
        self.may, self.cody = Player("May"), Player("Cody")
        self.may.OtherPlayer, self.cody.OtherPlayer = self.cody, self.may
        self.human = self.cody if human == "Cody" else self.may
        self.now, self.loading, self.logs = 100.0, False, []
        self.state = NS(Taken=None, LastOwner=None, LastHuman=None, TakenAt=-100.0, bFresh=True, Takes=0, LastName=subset.Text(""), History=History())
        self.cameras = {}
        note = lambda *a: self.logs.append(str(a[-1]))
        self.rules = subset.load(SHARED, RULES, subset.Names("ItoSharedCamera", STEPS_AND_PRIORITY), {
            "HistorySize": 8, "int": int, "FHazeCameraBlendSettings": lambda: subset.Struct(BlendTime=-1.0),
            "Cast": lambda kind, actor: actor if actor is not None and actor.kind == kind else None,
            "UItoSharedCameraState": subset.Struct(Get=lambda: self.state), "Game": subset.Struct(IsInLoadingScreen=lambda: self.loading),
            "Time": subset.Struct(GetRealTimeSeconds=lambda: self.now), "System": subset.Struct(GetPathName=lambda c: subset.Text(c.path)),
            "ItoLog": subset.Struct(PlayerName=lambda p: subset.Text(p.name), Info=note, Limited=note)})[0]
        self.rules["NewSharedView"]()

    def camera(self, name):
        return self.cameras.setdefault(name, Camera(name))

    def level(self, calls):
        for kind, camera, player, blend in calls:
            target = self.may if player == "May" else self.cody
            if kind == "activate":
                target.activate("level", self.camera(camera), "Script", blend)
            else:
                target.deactivate(camera)

    def tick(self, seconds=DT):
        for _ in range(max(1, round(seconds / DT))):
            self.now += DT
            self.rules["Update"](self.human, "capability")
            self.may.post_work()
            self.cody.post_work()

    def switch(self):
        self.rules["GiveBackShared"](self.human, "capability", "solo human changed")
        self.human = self.human.OtherPlayer
        self.rules["NewSharedView"]()
        self.tick()

    def restart(self, setup):
        self.loading = True
        self.may.stack, self.cody.stack = [], []
        self.tick(2.0)
        self.level(setup)
        self.tick(0.5)
        self.loading = False

    @property
    def shown(self):
        return str(self.human.current.Name)


@unittest.skipUnless(INSTALLED, "game not installed")
class LevelCameraTests(unittest.TestCase):
    """Every camera change of the cooked chase, played once by May and once by Cody."""

    @classmethod
    def setUpClass(cls):
        Bytecode.setUpClass()
        cls.kismet, cls.statements, cls.entries = Bytecode.kismet, Bytecode.statements, Bytecode.entries

    def calls(self, entry):
        """(activate or deactivate, camera, player, blend) in script order for one handler of the level."""
        found, blends = [], {}
        for statement in sorted(self.kismet.reachable(self.statements, self.entries[entry]), key=lambda s: s.offset):
            nodes = [(n.name.split(".")[-1], n.value) for n in self.kismet.walk(statement)]
            words = [w for w, _ in nodes]
            cameras = [w.split("_ExecuteUbergraph")[0] for w in words if "Camera" in w and "_RefProperty" in w]
            players = [m.group(1) for w in words if (m := re.match(r"CallFunc_Get(May|Cody)_", w))]
            struct = next((w for w in words if w.startswith("K2Node_MakeStruct_HazeCameraBlendSettings")), None)
            if words[0] == "BlendTime" and struct:
                blends[struct] = nodes[-1][1] if isinstance(nodes[-1][1], float) else 0.0
            elif "SetCurrentCamera" in words:
                found.append(("activate", cameras[0], "May", next(v for _, v in reversed(nodes) if isinstance(v, float))))
            elif "ActivateCamera" in words and cameras:
                found.append(("activate", cameras[0], players[0], blends.get(struct, 0.0)))
            elif "DeactivateCamera" in words:
                found.append(("deactivate", cameras[0], players[0], 0.0))
        return found

    def test_the_level_gives_its_cameras_to_may_and_shows_her_screen(self):
        words = [[(n.name.split(".")[-1], n.value) for n in self.kismet.walk(s)] for s in self.kismet.reachable(self.statements, self.entries["SetCurrentCamera"])]
        active = [w for w in words if any(name == "ActivateCamera" for name, _ in w)]
        self.assertEqual(len(active), 1)
        self.assertTrue(any("GetMay" in name for name, _ in active[0]) and not any("GetCody" in name for name, _ in active[0]))
        for name in self.entries:
            if self.entries[name] is None:
                continue
            for kind, camera, player, _ in self.calls(name):
                if player == "Cody":
                    self.assertEqual(camera, "StaticCamera_LookAtRubbleFallOnMole2_0", f"{name}: the one camera both get, before the split screen")

    def test_every_camera_of_the_chase_is_the_same_for_may_and_cody(self):
        route = ["SetupProgressPoint_1", "PlayerTrigger18_2", "PlayerTrigger19_5", "PlayerTrigger10_8", "PlayerTrigger11", "PlayerTrigger38_2", "PlayerTrigger9_2",
                 "DEV_SkipToBouncyMole", "PlayerTrigger8_2", "PlayerTrigger_Chase_2_Sideways", "PlayerTrigger_CameraChange_MolePit", "PlayerTrigger_CameraChange_MolePit2",
                 "PlayerTrigger7_2", "GoldRoomMoleEvent", "PlayerTrigger24_2"]
        seen = {}
        for human in ("May", "Cody"):
            world, seen[human] = World(human), []
            for name in route:
                calls = [c for c in self.calls(name) if c[0] == "activate"]
                self.assertTrue(calls, name)
                world.level(self.calls(name))
                world.tick(0.3)
                seen[human].append(world.shown)
                self.assertEqual(world.shown, calls[-1][1], f"{human} at {name}")
                self.assertAlmostEqual(world.human.blend, calls[-1][3] if world.human.blend else 0.0, places=3, msg="the level's own blend")
        self.assertEqual(seen["May"], seen["Cody"])

    def test_entering_the_side_view_keeps_the_levels_blend(self):
        world = World("Cody")
        world.level(self.calls("DEV_SkipToBouncyMole"))
        world.tick(1.0)
        world.level(self.calls("PlayerTrigger_Chase_2_Sideways"))
        world.tick(0.3)
        self.assertEqual((world.shown, world.cody.blend), ("StaticSplineCamera2", 2.5))

    def test_death_and_restart_at_every_checkpoint_of_the_chase(self):
        for setup in ("SetupProgressPoint_1", "SetupProgressPoint_2", "SetupProgressPoint_3", "SetUpProgressPoint4"):
            for human in ("May", "Cody"):
                world = World(human)
                calls = self.calls(setup)
                for attempt in range(3):
                    world.restart(calls)
                    world.tick(0.3)
                    self.assertEqual(world.shown, calls[-1][1], f"{setup}, {human}, attempt {attempt}")
                    self.assertEqual(world.human.blend, 0.0)

    def test_a_reset_that_leaves_the_level_camera_in_place_is_recovered(self):
        world = World("Cody")
        world.level(self.calls("SetupProgressPoint_3"))
        world.tick(1.0)
        world.cody.stack = []
        world.tick(0.3)
        self.assertEqual(world.shown, "StaticSplineCamera2")
        self.assertEqual(world.state.Takes, 2)

    def test_a_switch_inside_the_side_view_never_leaves_it(self):
        world = World("Cody")
        world.level(self.calls("SetupProgressPoint_3"))
        world.tick(1.0)
        for _ in range(4):
            world.switch()
            self.assertEqual(world.shown, "StaticSplineCamera2", world.human.name)
            self.assertEqual(world.human.blend, 0.0)
            world.tick(0.5)
        world.switch()
        self.assertEqual([e[0] for e in world.cody.stack], [], "the companion keeps no borrowed camera")

    def test_the_split_screen_after_the_rubble_gives_both_their_own_camera(self):
        for human in ("May", "Cody"):
            world = World(human)
            world.level(self.calls("SetupProgressPoint_2"))
            world.tick(0.5)
            swap = self.calls("K2Node_HazePlayLevelSequence_4_SwapCamera")
            world.level([c for c in swap if c[0] == "activate"])
            world.tick(0.3)
            self.assertEqual(world.shown, "StaticCamera_LookAtRubbleFallOnMole2_0")
            world.level([c for c in swap if c[0] == "deactivate"])
            world.tick(0.3)
            self.assertEqual(world.shown, human)
            self.assertEqual(world.cody.stack, [])

    def test_a_cutscene_keeps_its_camera_and_the_shared_one_returns_after_it(self):
        world = World("Cody")
        world.level(self.calls("DEV_SkipToBouncyMole"))
        world.tick(0.5)
        for player in (world.may, world.cody):
            player.activate("sequence", Camera("CineCamera", kind="Cine"), "Cutscene", 0.0)
        world.tick(0.2)
        world.level(self.calls("PlayerTrigger8_2"))
        world.tick(5.0)
        self.assertEqual(world.shown, "CineCamera")
        for player in (world.may, world.cody):
            player.DeactivateCameraByInstigator("sequence")
        world.tick(0.3)
        self.assertEqual(world.shown, "StaticSplineCamera1")

    def test_the_wall_jump_volume_of_either_character_changes_nothing_it_did_not_change_before(self):
        world = World("Cody")
        world.level(self.calls("SetupProgressPoint_3"))
        world.tick(0.5)
        volume = Camera("WallJumpVolume_1", kind="AHazeCameraVolume")
        world.may.activate("volume", volume, "Script", 1.0)
        world.tick(0.5)
        self.assertEqual(world.shown, "StaticSplineCamera2", "the companion's volume")
        world.cody.activate("volume", volume, "Script", 1.0)
        world.tick(0.5)
        self.assertEqual(world.shown, "WallJumpVolume_1", "the human's own")
        world.cody.DeactivateCameraByInstigator("volume")
        world.tick(0.5)
        self.assertEqual(world.shown, "StaticSplineCamera2")


class ScopeTests(unittest.TestCase):
    def test_other_levels_and_a_human_may_are_left_alone(self):
        for human, path in (("Cody", "/Game/Maps/Clockwork/Clock_BP.Clock_BP:PersistentLevel."), ("May", LEVEL_PATH)):
            world = World(human)
            camera = Camera("SideCamera", path=path)
            world.human.OtherPlayer.activate("level", camera, "Script", 0.0)
            world.tick(1.0)
            self.assertEqual((world.shown, world.state.Takes), (human, 0))

    def test_the_camera_changes_once_and_not_per_frame(self):
        world = World("Cody")
        world.may.activate("level", world.camera("SideCamera"), "Script", 1.0)
        world.tick(30.0)
        self.assertEqual((world.shown, world.state.Takes, len(world.logs)), ("SideCamera", 1, 1))

    def test_an_activation_that_cannot_win_is_retried_at_a_bounded_rate(self):
        world = World("Cody")
        world.may.activate("level", world.camera("SideCamera"), "Script", 1.0)
        world.cody.activate = lambda *a: None
        world.tick(10.0)
        self.assertLessEqual(world.state.Takes, 21)

    def test_the_solo_view_drives_it_only_for_the_human_and_before_the_plane_fight_exit(self):
        tick = body(VIEW, "void TickActive(")
        self.assertLess(tick.index("ItoSharedCamera::Update(Player, this);"), tick.index("if (bYield)"))
        self.assertIn("ItoSharedCamera::NewSharedView();", body(VIEW, "void OnActivated("))
        self.assertIn("ItoSharedCamera::GiveBackShared(Player, this,", body(VIEW, "void OnDeactivated("))
        for forced in ("EHazeCameraPriority::Cutscene,", "EHazeCameraPriority::Maximum,", "ApplyViewSizeOverride", "SetViewTarget", "LockActorToPlane"):
            self.assertNotIn(forced, SHARED)


class ReportTests(unittest.TestCase):
    def test_f5_names_both_cameras_orientation_priority_and_a_short_history(self):
        world = World("Cody")
        world.tick(0.5)
        world.may.activate("level", world.camera("StaticSplineCamera2"), "Script", 2.5)
        world.tick(0.5)
        text = str(world.rules["Describe"](world.human))
        self.assertIn("human Cody StaticSplineCamera2, pitch 0 yaw 90 (across the character's path), priority Script", text)
        self.assertIn("companion May StaticSplineCamera2", text)
        self.assertIn("Cody own camera -> Cody StaticSplineCamera2", text)
        for i in range(20):
            world.cody.activate("volume", world.camera(f"Volume{i}"), "Cutscene", 0.0)
            world.tick(0.2)
        self.assertEqual(len(world.state.History), 8)
        self.assertEqual(len(world.logs), 1, "ordinary transitions stay in the report and out of the log")
        self.assertIn('Field(Id, "camera", ItoSharedCamera::Describe(Human));', REPORT)

    def test_the_settings_line_lists_settings_only(self):
        self.assertNotIn("always ON", CONFIG)
        for development, expected in ((False, ""), (True, "development override: Automatic Companion OFF, Smart Follow OFF")):
            summary = subset.load(CONFIG, ["AutomationSummary"], subset.Names("ItoConfig", {}), {
                "DevelopmentOverride": lambda: development, "IsOn": lambda key: False, "AutoCompanion": "a", "SmartFollow": "s"})[0]
            self.assertEqual(str(summary["AutomationSummary"]()), expected)
        self.assertIn('return Override.IsEmpty() ? Text : Text + ", " + Override;', body(CONFIG, "FString Summary("))


class ShortcutColumnTests(unittest.TestCase):
    """The shipped paint function records what it writes; every informational row and Close Menu start their shortcut at one X."""

    def written(self, gamepad):
        actions = subset.enums(MENU)
        calls, rows = menu_rows(gamepad=gamepad)[:2]
        for row in rows:
            row.Shortcut = calls["Shortcut"](row.Action, gamepad, 1, True)
        width = lambda text, size: len(text) * size * 0.55
        scope = {"Rows": rows, "ShortcutRight": lambda: 586.0, "LayoutUnit": lambda: 1.0,
                 "ItoText": subset.Struct(EstimateWidth=width, PointSize=lambda points, unit: points)}
        left = subset.load(MENU, ["ShortcutLeft"], subset.Names("ItoMenu", actions), scope)[0]["ShortcutLeft"]()
        paint = body(MENU, "void PaintText(")
        columns = re.findall(r"Write\(Context, Row\.Shortcut, (.+?), Top \+", paint)
        self.assertEqual(columns, ["ShortcutLeft()"] * 2, "informational rows and executable rows")
        return left, {str(r.Text): str(r.Shortcut) for r in rows if r.Shortcut}, width

    def test_every_shortcut_starts_where_close_menu_does(self):
        for gamepad in (True, False):
            left, shown, width = self.written(gamepad)
            self.assertAlmostEqual(left, 586.0 - width(shown["Close Menu"], 12.0), msg="Close Menu did not move")
        self.assertEqual(self.written(True)[1], {
            "Recall Companion": "F6 / LB / L1", "Switch Character": "F7 / View / Touchpad", "Assist Puzzle": "LB + View / L1 + Touchpad",
            "Close Menu": "F10 / Esc / B / Circle"})

    def test_labels_and_panel_edges_stay_clear(self):
        const = {name: float(value) for name, value in re.findall(r"const float (\w+) = ([\d.]+)f;", MENU)}
        left, shown, width = self.written(True)
        left += const["PanelBaseWidth"] - const["ValueColumn"] - const["ShortcutGap"] - 586.0
        for label, shortcut in shown.items():
            self.assertLess(40.0 + width(label, 17.0) + 8.0, left, label)
            self.assertLess(left + width(shortcut, const["ShortcutPoints"]), const["PanelBaseWidth"] - const["ValueColumn"], label)


class DocumentationTests(unittest.TestCase):
    DOCS = {p.name: p.read_text(encoding="utf-8") for p in [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]}

    def test_the_automation_is_never_described_as_an_option(self):
        stale = re.compile(r"automatic companion|devautomation|ittakesone\.autocompanion|auto_companion|smart_follow|ittakesone\.smartfollow"
                           r"|smart follow (?:is )?(?:off|on|are)\b|smart follow and automatic")
        for name, text in self.DOCS.items():
            self.assertEqual(stale.findall(" ".join(text.lower().split())), [], name)


if __name__ == "__main__":
    unittest.main()
