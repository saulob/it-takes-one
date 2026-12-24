import re
import shutil
import struct
import unittest
from pathlib import Path
from unittest import mock

from helpers import PREPARED, REAL_GAME, ROOT, install_profile, isolated_dir, prepare_game

import api_check
import api_model
import call_check
import mechanism_catalog
from script_lint import strip_code

MOVEMENT = "Nuts/Script/Vino/Movement/Components/MovementComponent.as"
BINDS = (b"UObject\x00/Script/CoreUObject.Object\x00UHazeCapability\x00/Script/Nuts.HazeCapability\x00AHazeActor\x00/Script/Nuts.HazeActor\x00"
         b"bool IsGrounded() const\x00void Log(const FString Message)\x00"
         b"AHazeActor\x00bool IsActorDisabled(UObject OptionalDisabler = nullptr)\x00IsActorDisabled\x00"
         b"AActor\x00FVector GetActorLocation()\x00GetActorLocation\x00")


def synthetic_game(root: Path) -> Path:
    game = root / "game"
    files = {
        "Nuts/Script/Binds.Cache": BINDS,
        "Nuts/Script/Binds.Cache.Headers": b"/Script/Nuts.HazeActor\x00",
        MOVEMENT: b"class UHazeMovementComponent : UObject\r\n{\r\n\tbool Ready() const { return true; }\r\n}\r\n",
        "Nuts/Script/Vino/Util/Wrapper.as": b"import Vino.Movement.Components.MovementComponent;\r\nnamespace Wrapper\r\n{\r\n\tvoid Touch(AHazeActor Actor, int Value) {}\r\n}\r\n",
    }
    for rel, data in files.items():
        path = game / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return game


def problems(game: Path, source: str, imports: list[str]) -> list[str]:
    header = "".join(f"import {name};\n" for name in imports)
    text = header + source
    universe = api_check.build_universe(game, {})
    code = strip_code(text)
    return api_check.check_code("Nuts/Script/Test.as", code, api_check.imports_of(text), universe) + api_check.const_problems("Test.as", code)


class SyntheticTests(unittest.TestCase):
    def setUp(self):
        self._dir = isolated_dir("apicheck")
        self.game = synthetic_game(self._dir.__enter__())

    def tearDown(self):
        self._dir.__exit__(None, None, None)

    USE = "class UThing : UHazeCapability\n{\n\tvoid Run(AHazeActor Actor)\n\t{\n\t\tUHazeMovementComponent Move = UHazeMovementComponent::Get(Actor);\n\t}\n}\n"

    def test_script_type_without_import_is_reported(self):
        found = problems(self.game, self.USE, [])
        self.assertTrue(any("UHazeMovementComponent" in p and "not imported" in p for p in found), found)

    def test_direct_and_transitive_import_are_accepted(self):
        self.assertEqual(problems(self.game, self.USE, ["Vino.Movement.Components.MovementComponent"]), [])
        self.assertEqual(problems(self.game, self.USE, ["Vino.Util.Wrapper"]), [])

    def test_module_names_ignore_case(self):
        self.assertEqual(problems(self.game, self.USE, ["Vino.Movement.Components.Movementcomponent"]), [])

    def test_native_type_needs_no_import(self):
        self.assertEqual(problems(self.game, "class UThing\n{\n\tvoid Run(AHazeActor Actor) {}\n}\n", []), [])

    def test_unknown_identifier_is_reported(self):
        found = problems(self.game, "void Run(AHazeActor Actor)\n{\n\tActor.InventedMethod();\n\tNotAnApi(Actor);\n}\n", [])
        self.assertTrue(any("NotAnApi" in p for p in found), found)

    def test_wrong_argument_count_is_reported(self):
        found = problems(self.game, "void Run(AHazeActor Actor)\n{\n\tWrapper::Touch(Actor);\n}\n", ["Vino.Util.Wrapper"])
        self.assertEqual(found, [])
        found = problems(self.game, "void Run(AHazeActor Actor)\n{\n\tTouch(Actor);\n}\nvoid Touch(AHazeActor Actor, int Value) {}\n", [])
        self.assertTrue(any("Touch() called with 1" in p for p in found), found)

    def test_a_namespaced_function_is_no_candidate_for_a_method_of_the_same_name(self):
        widget = "class UWidget : UObject\n{\n\tvoid Touch(bool bSnap) {}\n}\n"
        self.assertEqual(problems(self.game, widget, ["Vino.Util.Wrapper"]), [])
        inside = "namespace Local\n{\n\tvoid Reach(int First, int Second) {}\n\tvoid Run()\n\t{\n\t\tReach(1);\n\t}\n}\n"
        self.assertTrue(any("Reach() called with 1" in p for p in problems(self.game, inside, [])), "its own namespace still counts")

    def test_a_global_function_of_another_module_keeps_its_argument_count(self):
        path = self.game / "Nuts/Script/Vino/Util/Global.as"
        path.write_bytes(b"void Reach(int First, int Second) {}\r\n")
        found = problems(self.game, "void Run()\n{\n\tReach(1);\n}\n", ["Vino.Util.Global"])
        self.assertTrue(any("Reach() called with 1" in p for p in found), found)

    def test_a_method_of_the_file_is_a_candidate_beside_a_global_function_of_the_same_name(self):
        path = self.game / "Nuts/Script/Vino/Util/Global.as"
        path.write_bytes(b"void Reach(int First) {}\r\n")
        body = ("class UThing\n{\n\tvoid Reach(int First, FVector Second = FVector(1.f, 1.f, 1.f), int Third = 0) {}\n"
                "\tvoid Run(FVector Up)\n\t{\n\t\tReach(%s);\n\t}\n}\n")
        for arguments, wrong in (("1", False), ("1, Up, 3", False), ('1, "a, b", 3', False), ("1, Up, 3, 4", True), ('1, Up, 3, "text"', True)):
            with self.subTest(arguments):
                found = [p for p in problems(self.game, body % arguments, ["Vino.Util.Global"]) if "argument(s)" in p]
                self.assertEqual(len(found), int(wrong), found)

    def test_const_method_calling_non_const_is_reported(self):
        source = "class UThing\n{\n\tvoid Change() {}\n\tbool Ask() const\n\t{\n\t\tChange();\n\t\treturn true;\n\t}\n}\n"
        found = problems(self.game, source, [])
        self.assertTrue(any("const method UThing::Ask calls non-const Change()" in p for p in found), found)
        self.assertEqual(problems(self.game, source.replace("void Change()", "void Change() const"), []), [])


def fstring(text: str) -> bytes:
    data = text.encode("latin-1") + b"\x00"
    return struct.pack("<i", len(data)) + data


def record(decl: str, native: str, static: int = 0, namespace: int = 0, world_context: int = -1, target: str = "", alias: str = "") -> bytes:
    """One method record laid out as Binds.Cache stores it."""
    return fstring(decl) + fstring(native) + struct.pack("<IIIIi", static, namespace, 0, 0, world_context) + fstring(target) + fstring(alias) + b"\x00" * static


def class_block(name: str, path: str, *records: bytes) -> bytes:
    return fstring(name) + fstring(path) + struct.pack("<I", len(records)) + b"".join(records)


def member(name, kind="method", type="void", low=0, high=0, owner="", shipping=True, params=()):
    return api_model.Member(name, kind, type, low, high, owner, shipping, params=params)


def hierarchy_native() -> api_model.Native:
    """The real shape of the classes the historical errors involve."""
    native = api_model.Native()
    parents = {"AActor": "UObject", "APawn": "AActor", "AController": "AActor", "APlayerController": "AController",
               "AHazeActor": "AActor", "AHazeCharacter": "AHazeActor", "AHazePlayerCharacter": "AHazeCharacter", "UHazeLobby": "UObject"}
    native.parents = parents
    native.types = set(parents) | {"UObject"}
    native.type_names = set(native.types) | {"FKey", "FName", "FString"}
    native.members = {name: {} for name in native.types}
    native.members["APawn"]["GetController"] = [member("GetController", type="AController", owner="APawn")]
    native.members["AActor"]["GetActorLocation"] = [member("GetActorLocation", type="FVector", owner="AActor")]
    native.members["APlayerController"]["WasInputKeyJustPressed"] = [member("WasInputKeyJustPressed", type="bool", low=1, high=1, owner="APlayerController")]
    native.members["UHazeLobby"]["Debug_DevOnly"] = [member("Debug_DevOnly", owner="UHazeLobby", shipping=False)]
    native.mixins = {"AHazeActor": {"IsActorDisabled": [member("IsActorDisabled", type="bool", high=1, owner="UHazeDisableStatics")]}}
    native.namespaces = {"Gameplay": {"GetPlayerControllerFromID": [member("GetPlayerControllerFromID", type="APlayerController", low=1, high=1, owner="UGameplayStatics")]}}
    return native


def verdicts(sources: dict[str, str], judged: str, native: api_model.Native | None = None) -> list[api_model.Access]:
    """Judges one module, with every other module counted as an original script."""
    model = api_model.Model(native or hierarchy_native(), sources, strip_code)
    model.learn_types([rel for rel in sources if rel != judged])
    model.observe([a for rel in sources if rel != judged for a in model.analyze(rel)])
    return model.judge(model.analyze(judged))


def verdict_of(accesses, member):
    found = [a.verdict for a in accesses if a.member == member]
    assert found, (member, [(a.receiver, a.member) for a in accesses])
    return found[0]


RUN = "class UThing : UObject\n{{\n\tvoid Run(AHazePlayerCharacter Player, AActor Target, UHazeLobby Lobby)\n\t{{\n{body}\n\t}}\n}}\n"


class BindsParsingTests(unittest.TestCase):
    def test_records_keep_their_owner_mixin_target_namespace_and_hidden_world_context(self):
        data = (class_block("APawn", "/Script/Engine.Pawn", record("AController GetController() const", "GetController"))
                + class_block("UHazeDisableStatics", "/Script/Nuts.HazeDisableStatics",
                              record("bool IsActorDisabled(UObject OptionalDisabler = nullptr)", "IsActorDisabled", 1, 0, -1, "AHazeActor"))
                + class_block("UGameplayStatics", "/Script/Engine.GameplayStatics",
                              record("APlayerController GetPlayerControllerFromID(const UObject WorldContextObject,int ControllerID)",
                                     "GetPlayerControllerFromID", 1, 1, 0, "Gameplay"))
                + class_block("USceneComponent", "/Script/Engine.SceneComponent",
                              record("void SetRelativeLocation(FVector NewLocation,bool bSweep,FHitResult& SweepHitResult,bool bTeleport)",
                                     "K2_SetRelativeLocation"),
                              record("void EditorOnly()", "EditorOnly")))
        with isolated_dir("apicheck_binds") as root:
            (root / "Binds.Cache").write_bytes(data)
            native = api_model.read_binds(root / "Binds.Cache", lambda name: name != "EditorOnly")
        controller = native.members["APawn"]["GetController"][0]
        self.assertEqual((controller.type, controller.low, controller.high), ("AController", 0, 0))
        self.assertIn("IsActorDisabled", native.mixins["AHazeActor"])
        self.assertNotIn("IsActorDisabled", native.members["UHazeDisableStatics"])
        by_id = native.namespaces["Gameplay"]["GetPlayerControllerFromID"][0]
        self.assertEqual((by_id.low, by_id.high), (1, 1), "the WorldContext parameter is supplied by the engine")
        relative = native.members["USceneComponent"]["SetRelativeLocation"][0]
        self.assertEqual((relative.low, relative.high), (0, 4), "K2 wrappers get their C++ defaults from the binding")
        self.assertFalse(native.members["USceneComponent"]["EditorOnly"][0].shipping)


def script_findings(source: str) -> list[str]:
    native = api_model.Native(parents={"AActor": "UObject", "AHazeActor": "AActor", "AHazePlayerCharacter": "AHazeActor"},
                              types={"UObject", "AActor", "AHazeActor", "AHazePlayerCharacter"})
    model = api_model.Model(native, {"Mod.as": source}, strip_code)
    return api_check.type_problems(model, "Mod.as")


def type_findings(body: str) -> list[str]:
    return script_findings("struct FItoFound\n{\n\tAActor Mechanism;\n}\n"
                           "void Run(FItoFound& Out, AHazePlayerCharacter Held, int Count, float Seconds)\n{\n" + body + "\n}\n")


def class_findings(members: str, body: str) -> list[str]:
    return script_findings("class UThing\n{\n" + members + "\n\tvoid Run(AHazePlayerCharacter Held)\n\t{\n" + body + "\n\t}\n}\n")


class TypeRuleTests(unittest.TestCase):
    def test_a_ternary_whose_second_branch_is_a_base_of_the_first_is_reported(self):
        found = type_findings("\tOut.Mechanism = Out.Mechanism == nullptr ? Held : Out.Mechanism;")
        self.assertEqual(len(found), 1, found)
        self.assertIn("ternary branches are AHazePlayerCharacter and AActor", found[0])

    def test_ternaries_the_compiler_accepts_are_silent(self):
        for body in ("\tOut.Mechanism = Out.Mechanism != nullptr ? Out.Mechanism : Held;",
                     "\tAActor A = Count > 0 ? Held : nullptr;",
                     "\tAActor B = Count > 0 ? nullptr : Held;",
                     "\tfloat C = Count > 0 ? 100 : Seconds;"):
            with self.subTest(body):
                self.assertEqual(type_findings(body), [])

    def test_an_initializer_that_needs_a_downcast_is_reported(self):
        found = type_findings("\tAHazeActor Soil = Out.Mechanism;")
        self.assertEqual(len(found), 1, found)
        self.assertIn("'Soil' is declared AHazeActor and the value is AActor", found[0])
        for fine in ("\tAActor Soil = Held;", "\tAHazeActor Soil = Cast<AHazeActor>(Out.Mechanism);", "\tAActor Soil = Out.Mechanism;", "\tauto Soil = Out.Mechanism;"):
            with self.subTest(fine):
                self.assertEqual(type_findings(fine), [])

    def test_a_non_bool_condition_and_a_redeclared_variable_are_reported(self):
        self.assertIn("not bool", type_findings("\tif (Count)\n\t\treturn;")[0])
        self.assertIn("declared twice", type_findings("\tint A = 1;\n\tint A = 2;")[0])

    def test_a_static_class_needs_the_explicit_subclass_type_of_a_script_parameter(self):
        collect = "\tvoid Collect(TSubclassOf<AActor> Class) {}"
        found = class_findings(collect, "\t\tCollect(AActor::StaticClass());")
        self.assertEqual(len(found), 1, found)
        self.assertIn("UClass and does not convert to TSubclassOf<AActor>", found[0])
        self.assertEqual(class_findings(collect, "\t\tCollect(TSubclassOf<AActor>(AActor::StaticClass()));"), [])
        overload = collect + "\n\tvoid Collect(UClass Class) {}"
        self.assertEqual(class_findings(overload, "\t\tCollect(AActor::StaticClass());"), [])

    def test_arguments_the_parameter_cannot_take_are_reported(self):
        members = "\tvoid Count(int Value) {}\n\tvoid Reach(AHazePlayerCharacter Player) {}\n\tvoid Fill(int& Out) {}"
        for body in ("\t\tCount(true);", "\t\tAActor Other = Held;\n\t\tReach(Other);", "\t\tconst int Fixed = 1;\n\t\tFill(Fixed);"):
            with self.subTest(body):
                self.assertEqual(len(class_findings(members, body)), 1)
        for body in ("\t\tCount(1.f);", "\t\tReach(Held);", "\t\tint Free = 1;\n\t\tFill(Free);"):
            with self.subTest(body):
                self.assertEqual(class_findings(members, body), [])

    def test_a_local_or_loop_variable_that_hides_a_property_is_reported(self):
        for body in ("\t\tAActor Fan = Held;", "\t\tTArray<AActor> All;\n\t\tfor (AActor Fan : All)\n\t\t{\n\t\t}"):
            with self.subTest(body):
                self.assertIn("'Fan' shadows a property of UThing", class_findings("\tAActor Fan;", body)[0])
                self.assertEqual(class_findings("\tAActor Blower;", body), [])


class ModelTests(unittest.TestCase):
    def test_a_player_has_no_controller_because_haze_characters_are_not_pawns(self):
        found = verdicts({"Mod.as": RUN.format(body="\t\tAController C = Player.GetController();")}, "Mod.as")
        access = next(a for a in found if a.member == "GetController")
        self.assertEqual(access.verdict, "incompatible")
        self.assertIn("bound only on APawn", access.detail)
        self.assertIn("AHazePlayerCharacter -> AHazeCharacter -> AHazeActor -> AActor -> UObject", access.detail)

    def test_the_device_controller_and_its_keys_are_proven(self):
        body = "\t\tAPlayerController Device = Gameplay::GetPlayerControllerFromID(0);\n\t\tbool b = Device.WasInputKeyJustPressed(Key);"
        found = verdicts({"Mod.as": RUN.format(body=body)}, "Mod.as")
        self.assertEqual(verdict_of(found, "GetPlayerControllerFromID"), "proven")
        self.assertEqual(verdict_of(found, "WasInputKeyJustPressed"), "proven")
        body = "\t\tAPlayerController Device = Gameplay::GetPlayerControllerFromID();"
        self.assertEqual(verdict_of(verdicts({"Mod.as": RUN.format(body=body)}, "Mod.as"), "GetPlayerControllerFromID"), "incompatible")

    def test_a_mixin_of_a_derived_class_needs_the_cast_the_originals_use(self):
        found = verdicts({"Mod.as": RUN.format(body="\t\tbool b = Target.IsActorDisabled();")}, "Mod.as")
        self.assertEqual(verdict_of(found, "IsActorDisabled"), "incompatible")
        body = "\t\tAHazeActor Haze = Cast<AHazeActor>(Target);\n\t\tbool b = Haze.IsActorDisabled();\n\t\tbool c = Player.IsActorDisabled();"
        found = verdicts({"Mod.as": RUN.format(body=body)}, "Mod.as")
        self.assertEqual([a.verdict for a in found if a.member == "IsActorDisabled"], ["proven", "proven"])

    def test_an_unbound_member_needs_evidence_from_another_original(self):
        mod = {"Mod.as": RUN.format(body="\t\tbool b = Target.HasControl();")}
        self.assertEqual(verdict_of(verdicts(mod, "Mod.as"), "HasControl"), "undetermined")
        original = "class UOther : UObject\n{\n\tvoid Use(AActor Actor)\n\t{\n\t\tbool b = Actor.HasControl();\n\t}\n}\n"
        self.assertEqual(verdict_of(verdicts({**mod, "Original.as": original}, "Mod.as"), "HasControl"), "proven")
        same_file = RUN.format(body="\t\tbool b = Target.HasControl();\n\t\tbool c = Target.HasControl();")
        self.assertEqual(verdict_of(verdicts({"Mod.as": same_file}, "Mod.as"), "HasControl"), "undetermined",
                         "a script is never its own evidence")

    def test_evidence_on_a_descendant_does_not_prove_an_ancestor(self):
        original = "class UOther : UObject\n{\n\tvoid Use(AHazeActor Actor)\n\t{\n\t\tbool b = Actor.HasControl();\n\t}\n}\n"
        found = verdicts({"Mod.as": RUN.format(body="\t\tbool b = Target.HasControl();"), "Original.as": original}, "Mod.as")
        self.assertEqual(verdict_of(found, "HasControl"), "undetermined")

    def test_development_only_bindings_and_private_members_are_incompatible(self):
        found = verdicts({"Mod.as": RUN.format(body="\t\tLobby.Debug_DevOnly();")}, "Mod.as")
        self.assertEqual(verdict_of(found, "Debug_DevOnly"), "incompatible")
        owner = "class UOwner : UObject\n{\n\tprivate void Hidden() {}\n}\n"
        found = verdicts({"Owner.as": owner, "Mod.as": "class UUser : UObject\n{\n\tvoid Run(UOwner O)\n\t{\n\t\tO.Hidden();\n\t}\n}\n"}, "Mod.as")
        self.assertEqual(verdict_of(found, "Hidden"), "incompatible")

    def test_global_script_functions_are_mixins_of_their_first_parameter(self):
        health = "bool IsPlayerDead(AHazePlayerCharacter Player)\n{\n\treturn false;\n}\n"
        found = verdicts({"Health.as": health, "Mod.as": RUN.format(body="\t\tbool b = Player.IsPlayerDead();")}, "Mod.as")
        self.assertEqual(verdict_of(found, "IsPlayerDead"), "proven")

    def test_editor_and_test_branches_do_not_exist_in_the_shipping_game(self):
        owner = ("class UOwner : UObject\n{\n#if EDITOR\n\tvoid EditorTool() {}\n#endif\n#if !RELEASE\n\tvoid DebugTool() {}\n#endif\n"
                 "#if !TEST\n\tvoid Shipped() {}\n#endif\n}\n")
        user = "class UUser : UObject\n{\n\tvoid Run(UOwner O)\n\t{\n\t\tO.EditorTool();\n\t\tO.DebugTool();\n\t\tO.Shipped();\n\t}\n}\n"
        found = verdicts({"Owner.as": owner, "Mod.as": user}, "Mod.as")
        self.assertNotEqual(verdict_of(found, "EditorTool"), "proven")
        self.assertNotEqual(verdict_of(found, "DebugTool"), "proven")
        self.assertEqual(verdict_of(found, "Shipped"), "proven")

    def test_unbalanced_specifiers_still_declare_the_member_as_the_engine_accepts_them(self):
        settings = 'struct FSettings\n{\n\tUPROPERTY(meta = (ClampMin = "0", EditCondition="b")))))\n\tfloat MinSpeed = 1.f;\n}\n'
        user = "class UUser : UObject\n{\n\tvoid Run(FSettings S)\n\t{\n\t\tfloat F = S.MinSpeed;\n\t}\n}\n"
        self.assertEqual(verdict_of(verdicts({"Settings.as": settings, "Mod.as": user}, "Mod.as"), "MinSpeed"), "proven")

    def test_a_chain_through_an_unlisted_member_is_proven_by_the_same_path_on_an_ancestor(self):
        original = "class UOther : UObject\n{\n\tvoid Use(AActor Actor)\n\t{\n\t\tFString S = Actor.Name.ToString();\n\t}\n}\n"
        mod = RUN.format(body="\t\tFString S = Player.Name.ToString();\n\t\tFString T = Lobby.Name.ToString();")
        found = verdicts({"Original.as": original, "Mod.as": mod}, "Mod.as")
        self.assertEqual([(a.receiver, a.verdict) for a in found if a.member == "ToString"],
                         [("Player.Name", "proven"), ("Lobby.Name", "undetermined")])


class ReviewLedgerTests(unittest.TestCase):
    def setUp(self):
        self._dir = isolated_dir("apicheck_reviews")
        self.game = self._dir.__enter__()
        self.addCleanup(self._dir.__exit__, None, None, None)
        script = self.game / "Nuts/Script/Rice/Widget.as"
        script.parent.mkdir(parents=True)
        script.write_text("void F(FString Culture)\n{\n\tFString A = Culture.Left(2);\n}\n", encoding="utf-8")
        self.access = api_model.Access("Nuts/Script/ItTakesOne/ItoX.as", 3, "Text", "Left", "call", 1, None, "undetermined", "why not")
        self.sources = {"Nuts/Script/ItTakesOne/ItoX.as": "x\n\tFString B = Text.Left(2);\n"}
        self.review = {"module": "ItoX.as", "receiver": "Text", "member": "Left", "kind": "call", "argc": 1,
                       "source": "FString B = Text.Left(2);", "evidence": "Rice/Widget.as:3", "why": "Text is an FString"}

    def problems(self, reviews, accesses=None):
        return api_check.member_problems(self.game, [self.access] if accesses is None else accesses, reviews, self.sources)

    def test_an_unreviewed_undetermined_call_fails(self):
        self.assertIn("api_reviews.json", self.problems([])[0])

    def test_a_review_with_matching_original_evidence_passes(self):
        self.assertEqual(self.problems([self.review]), [])

    def test_a_review_must_still_match_the_source_and_cite_a_line_that_uses_the_member(self):
        self.assertIn("gone or changed", self.problems([{**self.review, "source": "FString B = Text.Left(3);"}])[0])
        self.assertIn("does not use Left", self.problems([{**self.review, "evidence": "Rice/Widget.as:1"}])[0])
        self.assertIn("say why", self.problems([{**self.review, "why": ""}])[0])
        self.assertIn("stale entry", self.problems([self.review], accesses=[])[0])

    def test_engine_evidence_is_accepted_for_an_unchanged_line_with_a_reason(self):
        self.assertEqual(self.problems([{**self.review, "evidence": "engine:it_takes_one_011.log"}]), [])

    def test_incompatible_calls_cannot_be_reviewed_away(self):
        wrong = api_model.Access("Nuts/Script/ItTakesOne/ItoX.as", 3, "Text", "Left", "call", 1, "FString", "incompatible", "bound only on APawn")
        self.assertIn("bound only on APawn", self.problems([self.review], accesses=[wrong])[0])

    def test_added_lines_are_numbered_in_the_patched_file(self):
        diff = "--- a/x\n+++ b/x\n@@ -1,3 +1,5 @@\n a\n+b\n c\n+d\n e\n"
        self.assertEqual(api_check.added_lines(diff), {2, 4})


HISTORY = """import Vino.Movement.Components.MovementComponent;

class UItoHistoryCapability : UHazeCapability
{
	void Run(AHazePlayerCharacter Player, AActor Target, float Seconds)
	{
		APlayerController Controller = Cast<APlayerController>(Player.GetController());
		if (Target.IsActorDisabled())
			return;
		FString Text = Seconds + " s";
		for (int i = Gameplay::GetPlayerControllerID(Controller); i < 3; ++i) {}
	}
}
"""


CALL_LIBRARY = """namespace Util
{
	void Hidden(AActor Actor) {}
}
void Take(AActor Actor) {}
void Exact(float& Out) {}
void Spawn(TSubclassOf<AActor> Kind) {}
void Either(AActor Actor) {}
void Either(FString Text) {}
"""
CALL_USER = """class UThing : UObject
{{
	void Run(AHazePlayerCharacter Player, AActor Target, UHazeLobby Lobby, UClass Kind)
	{{
		{body}
	}}
}}
"""


def call_model(body: str) -> tuple[call_check.Resolver, list[call_check.Call]]:
    native = hierarchy_native()
    native.namespaces["System"] = {"IsValid": [member("IsValid", type="bool", low=1, high=1, owner="UKismetSystemLibrary",
                                                      params=("UObject",))]}
    model = api_model.Model(native, {"Lib.as": CALL_LIBRARY, "Mod.as": CALL_USER.format(body=body)}, strip_code)
    resolver = call_check.resolver(model, {"Lib.as": set()})
    return resolver, [resolver.judge(call) for call in call_check.body_calls(model, "Mod.as")]


class CallResolutionTests(unittest.TestCase):
    def assert_verdict(self, verdict: str, *bodies: str):
        for body in bodies:
            with self.subTest(body):
                _, calls = call_model(body)
                self.assertEqual([call.verdict for call in calls], [verdict], [(c.text(), c.detail) for c in calls])

    def test_a_signature_of_the_scope_that_takes_the_types_is_proven(self):
        self.assert_verdict("proven", "System::IsValid(Target);", "Util::Hidden(Target);", "Take(Player);", "Either(Target);",
                            "float Free = 1.f;\n\t\tExact(Free);")

    def test_an_unqualified_call_does_not_reach_a_namespace(self):
        _, calls = call_model("IsValid(Target);")
        self.assertEqual(calls[0].verdict, "incompatible")
        self.assertIn("System::IsValid", calls[0].detail)
        self.assert_verdict("incompatible", "IsValid(Player);", "Hidden(Target);")

    def test_arguments_no_overload_takes_are_incompatible(self):
        self.assert_verdict("incompatible", "Take(Lobby);", "Take(5);", "Take(Target, 1);", "Either(Lobby);", "Spawn(Kind);",
                            "Exact(1.f);", "const float Fixed = 1.f;\n\t\tExact(Fixed);", "int Whole = 1;\n\t\tExact(Whole);")

    def test_a_wrong_argument_count_the_arity_check_cannot_see_is_incompatible(self):
        self.assert_verdict("incompatible", "Util::Hidden(Target, 1);", "Util::Hidden();", 'Take(Target, "text");', 'Take("text");')

    def test_a_same_name_method_of_another_class_does_not_excuse_a_call(self):
        other = "class UOther : UObject\n{\n\tvoid Take(AActor Actor, int Count, int More) {}\n}\nnamespace Mine\n{\n\tvoid Take(AActor Actor, int Count) {}\n}\n"
        for body, verdict in (("Take(Target);", "proven"), ("Take(Target, 1);", "incompatible"), ("Take(Target, 1, 2);", "incompatible")):
            with self.subTest(body):
                source = other + CALL_USER.format(body=body)
                model = api_model.Model(hierarchy_native(), {"Lib.as": CALL_LIBRARY, "Mod.as": source}, strip_code)
                resolver = call_check.resolver(model, {"Lib.as": set()})
                found = [resolver.judge(call) for call in call_check.body_calls(model, "Mod.as")]
                self.assertEqual([call.verdict for call in found], [verdict], [(c.text(), c.detail) for c in found])

    def test_what_no_signature_proves_is_never_counted_as_proven(self):
        self.assert_verdict("unresolved", "Unlisted(Target);", "Target.GetActorLocation(3);", "System::IsValid();")

    def test_a_review_covers_an_unresolved_call_but_never_an_incompatible_one(self):
        for body, name, left in (("Unlisted(Target);", "Unlisted", 0), ("IsValid(Target);", "IsValid", 1)):
            with self.subTest(body):
                _, calls = call_model(body)
                sources = {"Mod.as": CALL_USER.format(body=body)}
                review = {"module": "Mod.as", "name": name, "source": body, "evidence": "engine:session", "why": "ran"}
                self.assertEqual(len(api_check.call_problems(Path(), calls, [], [], sources)), 1)
                problems = api_check.call_problems(Path(), calls, [], [review], sources)
                self.assertEqual(len([p for p in problems if p.startswith("Mod.as:")]), left, problems)


@unittest.skipUnless((REAL_GAME / install_profile.EXE).is_file(), "game not installed")
class RealBindingsTests(unittest.TestCase):
    def test_the_hierarchy_comes_from_the_shipping_executable(self):
        native = api_model.read_native(REAL_GAME / "Nuts/Script", REAL_GAME / install_profile.EXE)
        model = api_model.Model(native, {}, strip_code)
        self.assertEqual(model.chain("AHazePlayerCharacter"), (["AHazePlayerCharacter", "AHazeCharacter", "AHazeActor", "AActor", "UObject"], True))
        self.assertEqual(model.chain("APlayerController")[0], ["APlayerController", "AController", "AActor", "UObject"])
        self.assertEqual(model.chain("UCapsuleComponent")[0][:3], ["UCapsuleComponent", "UShapeComponent", "UPrimitiveComponent"])
        self.assertIn("GetController", native.members["APawn"])
        self.assertIn("IsActorDisabled", native.mixins["AHazeActor"])
        by_id = native.namespaces["Gameplay"]["GetPlayerControllerFromID"][0]
        self.assertEqual((by_id.low, by_id.high, by_id.type), (1, 1, "APlayerController"))

    def test_every_historical_compile_error_is_caught(self):
        rel = "Nuts/Script/ItTakesOne/ItoHistory.as"
        modules = {**api_check.own_module_sources(), rel: HISTORY.replace("import Vino.Movement.Components.MovementComponent;\n", "")
                   + "\nvoid Moves(AHazeActor Actor)\n{\n\tUHazeMovementComponent Move = UHazeMovementComponent::Get(Actor);\n}\n"}
        found = [p for p in api_check.check(REAL_GAME, modules) if "ItoHistory.as" in p]
        expected = {
            "GetController on a player (P8F361)": "Player.GetController: GetController is bound only on APawn",
            "IsActorDisabled on an AActor (session 010)": "Target.IsActorDisabled: IsActorDisabled is bound only on",
            "number-first FString concatenation": "number 'Seconds' starts a string concatenation",
            "namespace call in a for initializer": "namespace call in a for initializer",
            "UHazeMovementComponent without its import": "UHazeMovementComponent is declared in",
        }
        for label, text in expected.items():
            with self.subTest(label):
                self.assertTrue(any(text in p for p in found), found)

    def test_the_e4b729_startup_crash_line_is_caught(self):
        modules = api_check.own_module_sources()
        rel = "Nuts/Script/ItTakesOne/ItoPuzzle.as"
        anchor = "Out.Name = NameOf(Held);"
        self.assertEqual(modules[rel].count(anchor), 1)
        modules[rel] = modules[rel].replace(anchor, "Out.Mechanism = Out.Mechanism == nullptr ? Held : Out.Mechanism;\n\t\t\t" + anchor)
        found = api_check.check(REAL_GAME, modules)
        self.assertEqual(len(found), 1, found)
        self.assertIn("ItoPuzzle.as", found[0])
        self.assertIn("ternary branches are APistonLauncher and AActor", found[0])

    def real_type_problems(self, rel: str, modules: dict[str, str]) -> list[str]:
        model, _, _ = api_check.build_model(REAL_GAME, modules)
        return api_check.type_problems(model, rel)

    def test_the_session_023_collect_calls_compile(self):
        rel = "Nuts/Script/ItTakesOne/ItoReport.as"
        modules = api_check.own_module_sources()
        self.assertEqual(self.real_type_problems(rel, modules), [])
        modules[rel], replaced = re.subn(r"TSubclassOf<AActor>\((\w+::StaticClass\(\))\)", r"\1", modules[rel])
        self.assertEqual(replaced, 4)
        found = self.real_type_problems(rel, modules)
        self.assertEqual(len(found), 4, found)
        for problem in found:
            self.assertIn("UClass and does not convert to TSubclassOf<AActor>", problem)

    def test_the_session_023_fan_variable_no_longer_shadows_the_property(self):
        rel = "Nuts/Script/Cake/LevelSpecific/Shed/Vacuum/VerticalVacuum.as"
        patch = "patches/Cake/LevelSpecific/Shed/Vacuum/VerticalVacuum.as.diff"
        modules = api_check.own_module_sources()
        self.assertEqual(self.real_type_problems(rel, modules), [])
        with isolated_dir("apicheck") as temp:
            mod = temp / "mod"
            shutil.copytree(api_check.MOD, mod)
            old, replaced = re.subn(r"\bCandidate\b", "Fan", (mod / patch).read_text(encoding="utf-8"))
            self.assertEqual(replaced, 3)
            (mod / patch).write_text(old, encoding="utf-8", newline="\n")
            with mock.patch.object(api_check, "MOD", mod):
                found = self.real_type_problems(rel, modules)
        self.assertEqual(len(found), 1, found)
        self.assertIn("'Fan' shadows a property of AVerticalVacuum", found[0])

    def test_calibration_judges_no_original_script_incompatible(self):
        problems, counts = api_check.calibrate(REAL_GAME)
        self.assertEqual(problems, [])
        self.assertGreater(counts["proven"], 20 * counts.get("undetermined", 0), counts)

    def test_the_v7c392_isvalid_calls_are_rejected_and_the_fix_is_not(self):
        rel = "Nuts/Script/ItTakesOne/ItoHammerNail.as"
        modules = api_check.own_module_sources()
        self.assertEqual(modules[rel].count("System::IsValid("), 6)
        modules[rel] = modules[rel].replace("System::IsValid(", "IsValid(")
        lines = [number for number, text in enumerate(modules[rel].split("\n"), 1) if "IsValid(" in text]
        found = api_check.check(REAL_GAME, modules)
        self.assertEqual(sorted(int(problem.split(":")[1]) for problem in found), lines, found)
        for problem in found:
            self.assertIn("ItoHammerNail.as", problem)
            self.assertIn("IsValid(AActor): no visible function takes (AActor)", problem)

    def test_mod_scripts_and_patches_against_the_real_scripts(self):
        self.assertEqual(api_check.check(REAL_GAME), [])

    def test_the_old_controller_lookup_would_fail_the_check(self):
        modules = api_check.own_module_sources()
        rel = "Nuts/Script/ItTakesOne/ItoControl.as"
        modules[rel] = modules[rel].replace("return ControllerId >= 0 ? Gameplay::GetPlayerControllerFromID(ControllerId) : nullptr;",
                                            "return Cast<APlayerController>(Game::GetCody().GetController());")
        self.assertTrue(any("ItoControl.as" in p and "GetController" in p for p in api_check.check(REAL_GAME, modules)))


class RepositoryTests(unittest.TestCase):
    def test_companion_capability_imports_the_movement_component_module(self):
        text = (ROOT / "mod/Script/ItTakesOne/ItoCompanionCapability.as").read_text(encoding="utf-8")
        self.assertIn("import Vino.Movement.Components.MovementComponent;", text)
        self.assertIn("UHazeMovementComponent", text)

    @unittest.skipUnless((REAL_GAME / install_profile.EXE).is_file(), "game not installed")
    def test_checker_is_silent_on_original_scripts(self):
        universe = api_check.build_universe(REAL_GAME, api_check.own_module_sources())
        for rel in ("Vino/ActivationPoint/ActivationPointStatics.as", "Vino/Interactions/DoubleInteractionActor.as",
                    "Cake/LevelSpecific/Shed/Vacuum/VacuumBoss/VacuumBoss.as", "Rice/MainMenu/CharacterSelectWidget.as"):
            text = (REAL_GAME / "Nuts/Script" / rel).read_text(encoding="utf-8", errors="replace")
            code = strip_code(text)
            with self.subTest(script=rel):
                self.assertEqual(api_check.check_code(rel, code, api_check.imports_of(text), universe) + api_check.const_problems(rel, code), [])


CATALOG = f"Nuts/Script/{mechanism_catalog.MODULE}"


def prepared_ready() -> bool:
    marker = prepare_game.read_marker(PREPARED) if PREPARED.is_dir() else None
    return marker is not None and marker.get("state") == "ready"


class GeneratedModuleTests(unittest.TestCase):
    """The engine compiles the generated catalog and the prepared files, so the checks must see those, not only templates."""

    def test_checks_see_a_catalog_with_rows_of_every_kind(self):
        text = api_check.own_module_sources()[CATALOG]
        for call in ("Rows.Add(HoseRow(", "Rows.Add(StageRow(", "Rows.Add(EffectRow(", "Rows.Add(PairRow("):
            self.assertIn(call, text)

    def test_stale_and_missing_prepared_modules_are_reported(self):
        modules = api_check.own_module_sources()
        modules.pop("Nuts/Script/ItTakesOne/ItoMechanisms.as")
        modules["Nuts/Script/ItTakesOne/ItoRemoved.as"] = ""
        self.assertEqual(api_check.module_set_problems(modules), [
            "Nuts/Script/ItTakesOne/ItoRemoved.as: stale module, not part of the mod",
            "Nuts/Script/ItTakesOne/ItoMechanisms.as: missing from the prepared folder"])

    def test_prepared_modules_are_read_from_the_prepared_folder(self):
        with isolated_dir("apicheck_prepared") as root:
            for rel, text in api_check.own_module_sources().items():
                path = root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
            modules = api_check.prepared_module_sources(root)
        self.assertEqual(modules, api_check.own_module_sources())
        self.assertEqual(api_check.module_set_problems(modules), [])

    @unittest.skipUnless((REAL_GAME / install_profile.EXE).is_file(), "game not installed")
    def test_the_catalog_generated_from_the_installed_game_passes_the_checks(self):
        catalog = mechanism_catalog.build(REAL_GAME, ["Shed/Vacuum/Vacuum_BP.umap", "Shed/Awakening/Awakening_BP.umap"])
        self.assertTrue(catalog.stages and catalog.pairs)
        modules = api_check.own_module_sources()
        modules[CATALOG] = mechanism_catalog.render(catalog)
        self.assertEqual(api_check.check(REAL_GAME, modules), [])

    @unittest.skipUnless((REAL_GAME / install_profile.EXE).is_file() and prepared_ready(), "no prepared folder")
    def test_the_prepared_modules_pass_the_checks(self):
        modules = api_check.prepared_module_sources(PREPARED)
        canonical = api_check.own_module_sources()
        outdated = [rel for rel, text in modules.items() if rel in canonical and not rel.endswith(mechanism_catalog.MODULE)
                    and text.replace("\r\n", "\n") != canonical[rel].replace("\r\n", "\n")]
        if outdated:
            self.assertEqual(api_check.staged_check(REAL_GAME, PREPARED), [], "the next build's modules, staged in a temp folder")
            return
        stale = [problem for problem in api_check.module_set_problems(modules) if "stale" in problem]
        self.assertEqual(stale + api_check.check(REAL_GAME, modules), [])


if __name__ == "__main__":
    unittest.main()
