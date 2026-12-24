"""Static checks of the shipped scripts and patches; the real install is only read when present."""
import unittest

from helpers import REAL_GAME, ROOT, common, install_profile, patcher

import script_lint

MOD = ROOT / "mod"


class LintTests(unittest.TestCase):
    def test_repository_scripts(self):
        self.assertEqual(script_lint.lint(None), [])

    def test_balance_detects_missing_brace(self):
        self.assertTrue(script_lint.balance_problems("x.as", "class A\n{\n\tvoid F()\n\t{\n}\n"))
        self.assertEqual(script_lint.balance_problems("x.as", 'void F() { Log("{"); } // }'), [])

    def test_gate_detects_ungated_adaptation(self):
        ungated = patcher.make_diff("a\n", "a\nItoPressPartner();\n", "x.as")
        gated = patcher.make_diff("a\n", "a\nif (ItoSolo::IsHuman(Player)) ItoPressPartner();\n", "x.as")
        logging = patcher.make_diff("a\n", "a\nItoLog::Info(\"Puzzle\", \"x\");\n", "x.as")
        self.assertTrue(script_lint.gate_problems("x.as", ungated))
        self.assertEqual(script_lint.gate_problems("x.as", gated), [])
        self.assertEqual(script_lint.gate_problems("x.as", logging), [])

    def test_number_first_concatenation_is_rejected(self):
        source = 'void F()\n{\n\tint Rejected = 0;\n\tItoLog::Limited("k", 10.f, "Companion", Rejected + " trail point(s) failed destination validation, last: " + LastRejection);\n}\n'
        self.assertTrue(script_lint.syntax_problems("x.as", source))
        fixed = source.replace('Rejected + "', '"" + Rejected + "')
        self.assertEqual(script_lint.syntax_problems("x.as", fixed), [])
        self.assertEqual(script_lint.syntax_problems("x.as", 'void F() { FString A = "n " + Count + " x"; Output += Tab + "y"; }'), [])

    def test_number_cast_first_concatenation_is_rejected(self):
        rejected = 'void F()\n{\n\tItoAuthority::Rejects("regroup after " + Reason, int(Apart) + " uu apart is a legitimate separation");\n}\n'
        self.assertTrue(script_lint.syntax_problems("x.as", rejected))
        self.assertTrue(script_lint.syntax_problems("x.as", 'void F() { FString S = float(Gap) + " uu"; }'))
        fixed = rejected.replace('int(Apart) + "', '"" + int(Apart) + "')
        self.assertEqual(script_lint.syntax_problems("x.as", fixed), [])
        self.assertEqual(script_lint.syntax_problems("x.as", 'void F() { FString S = "gap " + int(Gap) + " uu" + int(Gap) + " s"; }'), [])
        self.assertEqual(script_lint.syntax_problems("x.as", 'void F() { Text += ", " + int(Miss)\n\t\t\t+ " uu"; }'), [])

    def test_name_parameter_in_capability_is_rejected(self):
        capability = "class UItoXCapability : UHazeCapability\n{\n\tACheckpoint Find(FString Name, FVector Near)\n\t{\n\t\tfor (FString Name : Names)\n\t\t{\n\t\t}\n\t}\n}\n"
        self.assertEqual(len(script_lint.capability_name_problems("x.as", capability)), 2)
        renamed = capability.replace("Name", "CheckpointName")
        self.assertEqual(script_lint.capability_name_problems("x.as", renamed), [])

    def test_name_is_allowed_outside_capability_classes_and_as_member(self):
        namespace = "namespace ItoX\n{\n\tFString Label(FString Name)\n\t{\n\t\treturn Name;\n\t}\n}\n"
        self.assertEqual(script_lint.capability_name_problems("x.as", namespace), [])
        member = "class UItoXCapability : UHazeCapability\n{\n\tFString Text() { return Actor.Name.ToString() + Name; }\n}\n"
        self.assertEqual(script_lint.capability_name_problems("x.as", member), [])

    def test_namespace_call_in_for_initializer_is_rejected(self):
        loop = "for (int Index = FMath::Max(0, State.ReportedMechanisms.Num() - 3); Index < State.ReportedMechanisms.Num(); ++Index)"
        self.assertTrue(script_lint.syntax_problems("x.as", "void F()\n{\n\t" + loop + "\n\t\tNames += 1;\n}\n"))
        self.assertEqual(script_lint.syntax_problems("x.as", "void F() { for (int i = 0; i < FMath::Max(1, 2); ++i) {} }"), [])

    def test_fname_ternary_branch_is_rejected(self):
        rejected = "void F()\n{\n\tconst FString Holder = Control != nullptr ? Control.GetName() : \"no solver\";\n}\n"
        self.assertTrue(script_lint.syntax_problems("x.as", rejected))
        self.assertTrue(script_lint.syntax_problems("x.as", 'void F() { FString H = Ok ? "none" : Control.GetName(); }'))
        fixed = rejected.replace("Control.GetName()", "Control.GetName().ToString()")
        self.assertEqual(script_lint.syntax_problems("x.as", fixed), [])
        self.assertEqual(script_lint.syntax_problems("x.as", 'void F() { FString H = Ok ? "a" : ItoLog::GetName(); }'), [])
        self.assertEqual(script_lint.syntax_problems("x.as", 'void F() { FName T = (Target != nullptr) ? Target.GetName() : n"None"; }'), [])

    def test_const_object_handle_local_is_rejected(self):
        bad = "void F()\n{\n\tconst AHazePlayerCharacter Cody = Game::GetCody();\n\tItoSolo::IsCompanion(Cody);\n}\n"
        self.assertTrue(script_lint.const_handle_problems("x.as", bad))
        self.assertTrue(script_lint.const_handle_problems("x.as", bad.replace("AHazePlayerCharacter", "UItoThing")))
        for fine in ("const float A = 1.f;", "const FVector V = X;", "const int N = 2;", "AHazePlayerCharacter Cody = Game::GetCody();",
                     "// const AActor A = B;"):
            self.assertEqual(script_lint.const_handle_problems("x.as", "void F() { }\n" + fine + "\n"), [])

    @unittest.skipUnless(REAL_GAME, "installed game not available")
    def test_original_scripts_have_no_false_positives(self):
        flagged = []
        for path in (REAL_GAME / "Nuts" / "Script").rglob("*.as"):
            if "ItTakesOne" not in path.parts:
                flagged += script_lint.syntax_problems(path.name, path.read_text(encoding="utf-8", errors="replace"))
        self.assertEqual(flagged, [])

    def test_missing_import_is_reported(self):
        problems = script_lint.import_problems("Nuts/Script/X.as", "void F() { ItoLog::Info(\"a\", \"b\"); }", set())
        self.assertTrue(any("without import ItTakesOne.ItoLog" in p for p in problems))

    def test_every_capability_is_gated(self):
        for name in ("ItoSoloViewCapability", "ItoCompanionCapability"):
            text = (MOD / "Script" / "ItTakesOne" / f"{name}.as").read_text(encoding="utf-8")
            should_activate = text[text.index("ShouldActivate()"):]
            should_activate = should_activate[:should_activate.index("}")]
            with self.subTest(capability=name):
                self.assertTrue(any(gate in should_activate for gate in ("ItoSolo::IsHuman", "ItoSolo::IsCompanion")))

    def test_manifest_matches_patch_files(self):
        manifest = common.read_json(MOD / "manifest.json")
        listed = {entry["patch"] for entry in manifest["patches"]}
        present = {p.relative_to(MOD).as_posix() for p in (MOD / "patches").rglob("*.diff")}
        self.assertEqual(listed, present)


@unittest.skipUnless((REAL_GAME / install_profile.EXE).is_file(), "game not installed")
class RealInstallTests(unittest.TestCase):
    """Read-only: nothing under the install is opened for writing."""

    def test_install_matches_profile(self):
        report = install_profile.detect(REAL_GAME)
        self.assertEqual(report["status"], "ok", report["problems"])

    def test_patches_apply_to_the_originals(self):
        manifest = common.read_json(MOD / "manifest.json")
        for entry in manifest["patches"]:
            with self.subTest(path=entry["path"]):
                data = (REAL_GAME / entry["path"]).read_bytes()
                entry = patcher.for_original(entry, common.sha256_bytes(data))
                self.assertEqual(common.sha256_bytes(data), entry["original_sha256"])
                text, newline = patcher.decode_script(data)
                result = patcher.encode_script(patcher.apply(text, (MOD / entry["patch"]).read_text(encoding="utf-8")), newline)
                self.assertEqual(common.sha256_bytes(result), entry["patched_sha256"])

    def test_lint_against_the_install(self):
        self.assertEqual(script_lint.lint(REAL_GAME), [])


if __name__ == "__main__":
    unittest.main()
