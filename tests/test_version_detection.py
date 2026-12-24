"""Where the game is, which version it is and whether the mod's patches fit it, on synthetic installs: three answers that never wait
for one another and never ask where a copy comes from."""
import builtins
import os
import shutil
import unittest
from pathlib import Path
from unittest import mock

from helpers import ORIGINAL_TEXT, PATCHED_TEXT, TARGET_SCRIPT, common, install_profile
from launcher_setup import BINDS, PAK, LauncherCase, backend, write_manifest

import api_surface
import game_versions as versions

EXE = install_profile.EXE
SCRIPT = f"Nuts/Script/{TARGET_SCRIPT}"
BASE = "Vino/Example/Base.as"


class VersionCase(LauncherCase):
    def inspect(self, folder=None):
        return versions.inspect(folder or self.game)

    def unusable(self, kind, folder=None):
        found = versions.structure(folder or self.game)
        self.assertIsNotNone(found)
        self.assertEqual(found["kind"], kind, found)
        self.assertTrue(found["reason"])
        return found

    def surface(self, apis=None, scripts=None):
        """What the mod uses of the synthetic game."""
        common.write_json(api_surface.SURFACE, {"schema": 2, "apis": apis or {}, "scripts": scripts or {}})

    def unknown(self, script=None, **surface):
        """Bindings nobody recorded, and what stands around the lines the patch needs."""
        self.surface(**surface)
        (self.game / BINDS).write_bytes(b"bindings of a later version")
        if script is not None:
            (self.game / SCRIPT).write_bytes(script.encode())
        return self.inspect()


class StructureTests(VersionCase):
    def test_a_complete_copy(self):
        self.assertIsNone(versions.structure(self.game))

    def test_folders_that_are_not_the_game(self):
        empty = self.temp / "empty"
        empty.mkdir()
        self.assertIn("empty", self.unusable("not_game", empty)["reason"])
        (empty / "notes.txt").write_text("x")
        self.assertEqual(self.unusable("not_game", empty)["reason"], "Game executable not found.")
        self.unusable("not_game", self.temp / "missing")

    def test_a_different_executable_name_is_reported(self):
        exe = self.game / EXE
        exe.rename(exe.with_name("ItTakesTwo_Trial.exe"))
        self.assertIn("other executable: ItTakesTwo_Trial.exe", self.unusable("incomplete")["problems"])

    def test_missing_or_empty_parts(self):
        (self.game / PAK).write_bytes(b"")
        self.unusable("incomplete")
        (self.game / PAK).unlink()
        self.assertEqual(self.unusable("incomplete")["reason"], "Required game files are missing.")
        (self.game / BINDS).unlink()
        self.assertIn(f"missing {BINDS}", self.unusable("incomplete")["problems"])

    def test_a_folder_with_the_mod(self):
        (self.game / "Nuts/Script/ItTakesOne").mkdir()
        self.unusable("mod_folder")

    def test_what_steam_says_about_its_download_blocks_nothing(self):
        write_manifest(self.library, state="1026")
        self.assertIsNone(versions.structure(self.game))
        self.install()

    def test_an_inner_folder_leads_to_the_game(self):
        for rel in ("Nuts", "Nuts/Binaries/Win64"):
            self.assertEqual(versions.locate(self.game / rel), self.game)


class ModPakTests(VersionCase):
    def test_a_folder_holding_a_pak_of_the_mod_under_either_name_is_not_an_original(self):
        for rel in versions.pg.MOD_PAKS:
            with self.subTest(rel):
                (self.game / rel).write_bytes(b"pak")
                self.assertEqual(versions.structure(self.game)["kind"], "mod_folder")
                (self.game / rel).unlink()
        self.assertIsNone(versions.structure(self.game))


class IdentificationTests(VersionCase):
    def test_the_bindings_name_the_version(self):
        found = versions.identify(self.game)
        self.assertEqual((found["known"], found["profile"], found["version"], found["steam_buildid"]),
                         (True, "test-profile", "Steam build 26237470", "26237470"))

    def test_a_copy_without_steam_is_the_same_version(self):
        copy = self.temp / "My Games" / "Jogo de Dois"
        shutil.copytree(self.game, copy)
        (copy / "steam_appid.txt").unlink()
        found = versions.identify(copy)
        self.assertEqual((found["profile"], found["version"], found["steam_buildid"]), ("test-profile", "Version 9.9", None))
        self.assertTrue(versions.inspect(copy)["compatible"])

    def test_an_unlisted_build_id_with_known_bindings_is_a_known_version(self):
        write_manifest(self.library, buildid="99999999")
        found = self.inspect()
        self.assertEqual((found["profile"], found["version"], found["compatible"]), ("test-profile", "Steam build 99999999", True))

    def test_the_steam_manifest_names_only_its_own_folder(self):
        copy = self.game.with_name("ItTakesTwo - Copy")
        shutil.copytree(self.game, copy)
        self.assertIsNone(versions.identify(copy)["steam_buildid"])

    def test_the_executable_changes_neither_the_version_nor_the_answer(self):
        before = self.inspect()
        for data in (b"MZ another executable", b"MZ" + b"\0" * 9000, b"no program at all"):
            (self.game / EXE).write_bytes(data)
            now = self.inspect()
            self.assertEqual({key: now[key] for key in ("profile", "version", "compatible", "content", "problems")},
                             {key: before[key] for key in ("profile", "version", "compatible", "content", "problems")})
            self.assertEqual(now["exe_size"], len(data))

    def test_the_ea_metadata_is_only_a_name(self):
        path = self.game / versions.EA_METADATA
        path.parent.mkdir()
        path.write_text('<DiPManifest><gameVersion version="1.0.0.2" /></DiPManifest>')
        self.manifest.unlink()
        report = self.unknown()
        self.assertEqual((report["ea_version"], report["version"], report["compatible"]), ("1.0.0.2", "Version 1.0.0.2", True))
        self.assertIn("EA version: 1.0.0.2", versions.diagnostic(report))

    def test_finding_and_naming_a_copy_reads_no_script_and_only_a_few_files(self):
        """An earlier launcher read and hashed every script of the game for this."""
        for number in range(400):
            (self.game / f"Nuts/Script/Vino/Extra{number}.as").write_bytes(b"class AExtra\r\n{\r\n}\r\n")
        opened, real = [], builtins.open

        def watch(path, *args, **kwargs):
            opened.append(str(path).replace("\\", "/"))
            return real(path, *args, **kwargs)

        def watch_path(path, *args, **kwargs):
            return watch(path, *args, **kwargs)
        with mock.patch.object(builtins, "open", watch), mock.patch.object(Path, "open", watch_path):
            backend.detect(self.layout, self.log, self.game)
        found = {path for path in opened if path.startswith(str(self.library).replace("\\", "/"))}
        self.assertTrue(any(path.endswith("Binds.Cache") for path in found))
        self.assertEqual([path for path in found if path.endswith((".as", ".pak"))], [])
        self.assertLess(len(found), 10, found)


class CompatibilityTests(VersionCase):
    def test_an_unknown_version_whose_files_fit(self):
        report = self.unknown(scripts={BASE: {"known": [], "members": ["UBase"]}})
        self.assertEqual((report["known"], report["compatible"], report["problems"]), (False, True, []))
        self.assertTrue(report["profile"].startswith("unknown-"))
        self.assertEqual(report["scripts_changed"], [BASE], "a changed script that still has what the mod uses is only noted")

    def test_a_patch_follows_its_lines_to_another_place(self):
        report = self.unknown("import Vino.Example.Later;\r\n\r\n" + ORIGINAL_TEXT)
        self.assertTrue(report["compatible"], report["problems"])
        self.assertEqual(len(report["patches"]["adapted"]), 1)
        self.install()
        files = self.pak()
        self.assertEqual(files[SCRIPT].decode(), "import Vino.Example.Later;\r\n\r\n" + PATCHED_TEXT)

    def pak(self):
        import ue_assets
        pak = ue_assets.Pak(self.layout.overlay.pak)
        try:
            return {rel: pak.read(rel) for rel in pak.files}
        finally:
            pak.close()

    def test_a_patch_whose_lines_are_gone_or_stand_twice_is_never_applied(self):
        gone = ORIGINAL_TEXT.replace("bPressed = true", "bPushed = true")
        twice = ORIGINAL_TEXT + ORIGINAL_TEXT.replace("import Vino.Example.Base;\r\n\r\n", "")
        for text, part in ((gone, "bPressed = true"), (twice, "ambiguous")):
            with self.subTest(part):
                report = self.unknown(text)
                self.assertFalse(report["compatible"])
                self.assertIn(part, report["problems"][0])
                self.assertIn("ExampleButton.as", report["reason"])
                error = self.refused(kind="unknown")
                self.assertEqual(error.message, "Could not install the mod. ExampleButton.as changed in this version of the game.")
                self.assertIsNone(self.layout.overlay.read())
                self.assertFalse(self.layout.overlay.pak.exists())

    def test_a_recorded_original_must_give_the_recorded_result(self):
        path = self.setup.mod / "manifest.json"
        manifest = common.read_json(path)
        manifest["patches"][0]["patched_sha256"] = "0" * 64
        common.write_json(path, manifest)
        self.assertFalse(self.inspect()["compatible"])
        self.refused(kind="unknown")

    def test_a_missing_patch_target_is_named(self):
        (self.game / SCRIPT).unlink()
        self.assertIn(f"patch does not fit: {SCRIPT}: the original script is missing", self.inspect()["problems"])

    def test_a_missing_or_changed_api_is_named(self):
        with mock.patch.object(api_surface, "declarations", lambda _binds: {"AActor.Tags": ["int"]}):
            report = self.unknown(apis={"AActor.Vanished": [["void()"]], "AActor.Tags": [["float"]]})
        self.assertFalse(report["compatible"])
        self.assertEqual(report["problems"][0], "API is missing: AActor.Vanished")
        self.assertIn("API changed: AActor.Tags: int (known: float)", report["problems"])
        self.assertIn("API is missing: AActor.Vanished", versions.diagnostic(report))

    def test_a_known_version_is_compared_like_any_other(self):
        self.surface(apis={"AActor.Vanished": [["void()"]]})
        self.assertEqual(self.inspect()["problems"], ["API is missing: AActor.Vanished"])
        self.refused(kind="unknown")

    def test_a_script_without_a_member_the_mod_uses(self):
        report = self.unknown(scripts={BASE: {"known": [], "members": ["UBase", "Vanished"]}, "Vino/Gone.as": {"known": [], "members": []}})
        self.assertEqual(report["scripts_missing"], [f"{BASE}: Vanished", "Vino/Gone.as"])
        self.assertFalse(report["compatible"])

    def test_the_diagnostic_is_enough_for_an_adaptation_and_names_no_person(self):
        report = self.unknown(ORIGINAL_TEXT.replace("bPressed = true", "bPushed = true"))
        text = versions.diagnostic(report)
        for part in (f"mod version: {common.MOD_VERSION}", f"compatibility rules: {versions.RULES}", "result: needs an adaptation", common.sha256_of(self.game / BINDS),
                     "which no known version has", "Steam build: 26237470", f"{EXE}: 18 bytes", "patches: 1 total, 0 applied", "expected '\\t\\tbPressed = true;'",
                     f"{PAK}: {(self.game / PAK).stat().st_size} bytes", "steam_appid.txt: 7 bytes"):
            self.assertIn(part, text)
        self.assertNotIn(str(self.temp), text)
        self.assertNotIn("7656119", text)
        self.assertNotIn("void Press()", text, "only the line that does not match")

    def test_a_version_needing_an_adaptation_writes_its_own_log(self):
        self.unknown(ORIGINAL_TEXT.replace("bPressed = true", "bPushed = true"))
        self.refused(kind="unknown")
        path = self.layout.logs / "game_version_001.log"
        self.assertIn(self.log.path.name, path.read_text(encoding="utf-8"))
        self.assertIn(path.name, self.log_text())
        self.assertNotIn(os.environ.get("USERNAME", "\0") + "\\", path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
