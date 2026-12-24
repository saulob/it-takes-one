"""Installed inputs and cooked level contracts. No engine or rendering."""
import ast
import json
import operator
import re
import unittest
from types import SimpleNamespace

from helpers import REAL_GAME, ROOT, patcher, prepare_game
import script_lint
import ue_assets
import ue_kismet

SCRIPT = REAL_GAME / "Nuts/Script"
MOD = ROOT / "mod/Script/ItTakesOne"
FLIGHT = "Cake/FlyingMachine/"
SNOW = "Cake/LevelSpecific/SnowGlobe/Boatsled/"
USER = FLIGHT + "GliderUser/GliderUserCapability.as"


def original(rel):
    return patcher.decode_script((SCRIPT / rel).read_bytes())[0]


def patched(rel):
    diff = (ROOT / "mod/patches" / (rel + ".diff")).read_text(encoding="utf8")
    return patcher.apply(original(rel), diff)


def body(text, signature):
    start = text.index("{", text.index(signature))
    depth = 0
    for index in range(start, len(text)):
        depth += (text[index] == "{") - (text[index] == "}")
        if not depth:
            return text[start:index + 1]
    raise AssertionError(signature)


OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def formula(source, assignment):
    """Evaluate only arithmetic, member reads and clamps in an actual patched assignment."""
    expression = source.split(assignment, 1)[1].split(";", 1)[0].strip()
    tree = ast.parse(re.sub(r"(?<=\d)\.f\b", ".0", expression.replace("FMath::", "")), mode="eval")

    def read(node, values):
        if isinstance(node, ast.Name):
            return values[node.id]
        if isinstance(node, ast.Attribute):
            return getattr(read(node.value, values), node.attr)
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -read(node.operand, values)
        if isinstance(node, ast.BinOp):
            return OPS[type(node.op)](read(node.left, values), read(node.right, values))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            functions = {"Clamp": lambda x, lo, hi: min(hi, max(lo, x)), "Max": max}
            return functions[node.func.id](*(read(a, values) for a in node.args))
        raise AssertionError(ast.dump(node))

    return lambda **values: read(tree.body, values)


class Integration(unittest.TestCase):
    def test_unique_patch_targets_and_script_only_packaging(self):
        entries = json.loads((ROOT / "mod/manifest.json").read_bytes())["patches"]
        targets = [e["path"].casefold() for e in entries]
        self.assertEqual(len(set(targets)), len(entries))
        self.assertEqual(len({e["patch"].casefold() for e in entries}), len(entries))
        self.assertTrue(all(p.endswith(".as") for p in targets))
        self.assertTrue(all(p.endswith(".as") for p in prepare_game.mod_scripts()))
        self.assertIn("nuts/script/" + USER.casefold(), targets)

    def test_lint_does_not_trade_one_unmatched_token_for_another(self):
        before = "UPROPERTY(meta=(A)))\nvoid F() {}\n"
        self.assertFalse(script_lint.new_balance_problems("a", "import X;\n" + before, before))
        after = "UPROPERTY(meta=(A))\nvoid F()) {}\n"
        self.assertTrue(script_lint.new_balance_problems("a", after, before))

    def test_active_glider_precedes_stale_roles_and_clears_every_old_field(self):
        vehicles = (MOD / "ItoVehicles.as").read_text()
        seat = body(vehicles, "FString Seat(")
        for old in ("Fighter", "Pilot", "Gunner"):
            self.assertLess(seat.index("return GliderUser;"), seat.index(f"return {old};"))
        publish = body(vehicles, "void Publish(")
        gliding = body(publish, "if (bGliding)")
        self.assertIn("ItoVehicleAssist::Fields()", gliding)
        self.assertIn("ItoVehicleAssist::Clear(Field)", gliding)
        self.assertEqual(re.findall(r"Field != ItoVehicleAssist::(\w+)", gliding), ["Vehicle", "Camera"])
        self.assertNotIn("ItoVehicles::Current(", gliding)
        self.assertNotIn("Collect(", body(vehicles, "bool Current("))
        self.assertIn("ItoVehicles::Current(Player, Found, Current)", publish)

    def test_axis_age_and_role_guards(self):
        coop = (MOD / "ItoCoop.as").read_text()
        axis = body(coop, "float GliderAxis(")
        self.assertIn("CanDoPart(Player, Mechanism, Family) &&", body(coop, "bool CanDrive("))
        gate = body(coop, "bool CanDrive(") + body(coop, "bool CanDoPart(")
        for guard in ("IsCompanion(Player)", "IsAvailable(Player.OtherPlayer)", "IsAvailable(Player)",
                      "!Game::IsInLoadingScreen()", "ShouldAdapt(Mechanism, Family)",
                      "ItoConfig::IsOn(ItoConfig::AutoCompanion) || ItoAssist::IsAssistWindowOpen()"):
            self.assertIn(guard, gate)
        for guard in ("Player.GetAttachParentActor() != Vehicle", "Player.OtherPlayer.GetAttachParentActor() != Vehicle",
                      "State.SharedGlider != Vehicle", "State.GliderHuman != Player.OtherPlayer",
                      "State.GliderFrame > Frame", "Frame - State.GliderFrame > 1", "CanDrive(Player, Vehicle"):
            self.assertLess(axis.index(guard), axis.index("return State.GliderInput;"))
        self.assertIn("State.GliderInput = Original;", axis)
        self.assertIn("State.SharedGlider = nullptr;", body(coop, "void EndGlider("))


@unittest.skipUnless(SCRIPT.is_dir(), "installed scripts required")
class Steering(unittest.TestCase):
    def test_glider_integrates_two_independent_weights_in_both_directions(self):
        tick = body(patched(USER), "void TickActive(")
        movement = body(original(FLIGHT + "Glider/Capabilities/GliderMovementCapability.as"), "void TickActive(")
        self.assertIn("NetSendInput(GetAttributeVector(AttributeVectorNames::LeftStickRaw).X);", tick)
        self.assertNotIn("LeftStickRaw).Y", tick)
        self.assertIn("Glider.HasBothUsers()", tick)
        self.assertIn("ItoCoop::EndGlider(Player);", patched(USER))
        self.assertLess(tick.index("CurrentInputX = ItoCoop::GliderAxis"), tick.index("Position +="))
        self.assertLess(tick.index("GliderUser.Position;"), tick.index("CurrentInputX = ItoLocalInput;"))
        self.assertIn("FindWeightedAverageTargetPosition(GliderComp.FollowSplines)", movement)
        speed = formula(tick, "float MoveSpeed = ")
        move = formula(tick, "Position += ")
        clamp = formula(tick.split("Position +=")[1], "Position = ")
        mean = formula(movement, "float PlayerWeight = ")
        weight = formula(movement.split("float PlayerWeight = ")[1], "PlayerWeight = ")
        settings = original(FLIGHT + "FlyingMachineSettings.as").split("struct FFlyingMachineGliderSettings")[1]
        shimmy = float(re.search(r"PlayerShimmySpeed = ([\d.]+)f", settings)[1])
        for human in (0, 1):
            for axis in (-1.0, -0.25, 0.0, 0.25, 1.0):
                for length in (700, 1400):
                    users = [SimpleNamespace(Position=0.5), SimpleNamespace(Position=0.5)]
                    glider = SimpleNamespace(LeftUser=users[0], RightUser=users[1])
                    for i in (human, 1 - human):
                        velocity = speed(Settings=SimpleNamespace(PlayerShimmySpeed=shimmy),
                                         Spline=SimpleNamespace(SplineLength=length))
                        users[i].Position = clamp(Position=users[i].Position + move(
                            CurrentInputX=axis, DeltaTime=0.25, MoveSpeed=velocity))
                    self.assertAlmostEqual(weight(PlayerWeight=mean(GliderComp=glider)), axis * 0.5 * shimmy / length)
        self.assertEqual((clamp(Position=-2), clamp(Position=2)), (0, 1))

    def test_boat_reaction_and_knockdown_exclusion(self):
        boat = "Cake/LevelSpecific/Tree/Boat/"
        self.assertIn("SapThrottleForce = -Direction * SapThrottlePower", original(boat + "TreeBoat.as"))
        drive = body(patched(boat + "TreeBoatOnBoatCapability.as"), "void TickActive(")
        for condition in ("!Player.IsMay()", "Crew.ActiveTreeBoat != TreeBoat", "Crew.bIsKnockedDown",
                          "TreeBoatComponent.bIsKnockedDown", 'IsAnyCapabilityActive(n"TreeBoatThrottleShoot")'):
            self.assertLess(drive.index(condition), drive.index("AddSapThrust("))
        self.assertEqual(drive.count("TreeBoat.AddSapThrust(-Travel.GetClampedToMaxSize(1.f));"), 1)

    def test_sled_corrects_local_offset_and_damps_lateral_velocity(self):
        steer = formula(patched(SNOW + "BoatsledComponent.as"), "const float Steering = ")
        for x, drift, expected in [(0, 0, 0), (-250, 0, -0.5), (250, 0, 0.5), (0, 0.4, -0.4),
                                   (0, -0.4, 0.4), (800, -0.5, 1), (-800, 0.5, -1)]:
            self.assertAlmostEqual(steer(Lateral=x, TrackRadius=500, Drift=drift), expected)
        for variant in ("", "Whale"):
            code = patched(SNOW + "Capabilities/Boatsled" + variant + "MovementCapability.as")
            self.assertRegex(code, r"IsCompanion\(PlayerOwner\) && !IsActioning\(BoatsledTags::BoatsledInputBlock\)")
            self.assertLess(code.index("ItoSteer("), code.index(" * HorizontalInput"))


@unittest.skipUnless((REAL_GAME / "Nuts/Content/Paks").is_dir(), "installed assets required")
class LevelContracts(unittest.TestCase):
    @staticmethod
    def package(path):
        paks = sorted((REAL_GAME / "Nuts/Content/Paks").glob("*.pak"))
        return ue_assets.Package(*ue_assets.read_asset(paks, "Nuts/Content/" + path))

    def test_only_core_plates_register_for_hold(self):
        a = self.package("Maps/PlayRoom/Spacestation/SpaceStation_MoonBaboon_BP.umap")
        cores = a.exports_of_class("BP_MoonBaboonPowerCore_C")
        plates = {a.properties(i)["AttachedPressurePlate"].split(".")[-1] for i in cores}
        all_plates = {a.object_name(i) for i in a.exports_of_class("BP_PressurePlate_C")}
        self.assertEqual(len(plates), 3)
        self.assertEqual(all_plates - plates, {"BP_PressurePlate_Bottomleft", "BP_PressurePlate_TopRight"})
        plate = patched("Vino/PressurePlate/PressurePlate.as")
        self.assertIn("!ItoHasLatchAnchor()", body(plate, "bool ItoLatchForHuman"))
        self.assertIn("ItoPowerCore != nullptr ? ItoPowerCore : ItoPipe", body(plate, "bool ItoHasLatchAnchor"))
        self.assertIn("ItoSolo::IsHuman(ItoHolder)", body(plate, "void ItoCheckLatch"))
        self.assertIn("AttachedPressurePlate.ItoPowerCore = this;", patched(
            "Cake/LevelSpecific/PlayRoom/SpaceStation/MoonBaboonFight/MoonBaboonPowerCore.as"))

    def test_dungeon_uses_disjoint_pairs_and_preserves_both_thresholds(self):
        a = self.package("Maps/PlayRoom/Hopscotch/Hopscotch_Dungeon_BP.umap")
        manager, = a.exports_of_class("BP_HopscotchDungeonTimedPlatformsManager_C")
        links = a.properties(manager)
        pairings = re.findall(r"ItoLink\((\w+), (\w+)\);", patched(
            "Cake/LevelSpecific/Hopscotch/HopscotchDungeon/HopscotchDungeonTimedPlatformsManager.as"))
        self.assertEqual(pairings, [("LeftLever", "RightLever"), ("LeftDoorOpenLever", "RightDoorOpenLever")])
        placed = {a.object_name(i): a.properties(i) for i in a.exports_of_class("BP_StickControlledLever_C")}
        self.assertEqual({links[k].split(".")[-1] for pair in pairings for k in pair}, set(placed))
        self.assertEqual(len(placed), 4)
        self.assertTrue(all(p["bAutoReturnToNeutral"] and p["NeutralPosition"] == 0 for p in placed.values()))
        bp = self.package("Blueprints/LevelSpecific/PlayRoom/Hopscotch/HopscotchDungeon/BP_HopscotchDungeonTimedPlatformsManager.uasset")
        graph, = [i for i in bp.exports_of_class("Function") if bp.object_name(i).startswith("ExecuteUbergraph_")]
        calls = [n for stmt in ue_kismet.function_statements(bp, graph) for n in ue_kismet.walk(stmt)]
        checks = [n for n in calls if n.name.endswith("GreaterEqual_FloatFloat")]
        self.assertEqual(len(checks), 2)
        for check in checks:
            self.assertAlmostEqual(check.children[-1].value, 0.95)
        self.assertEqual(sum(n.name == "NetBothPlatesPressed" for n in calls), 1)
        lever = patched("Vino/StickControlledLever/StickControlledLever.as")
        self.assertIn("PlayerUserInput = ItoPartner.PlayerUserInput;", lever)
        self.assertNotIn("NetBothPlatesPressed", lever)
