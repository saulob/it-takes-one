"""The incremental update of the prepared folder, on a synthetic install with a few hundred extra scripts."""
import os
import unittest
from unittest import mock

from helpers import (ORIGINAL_TEXT, PATCHED_TEXT, TARGET_SCRIPT, SyntheticSetup, common, install_profile, isolated_dir,
                     make_profiles, patcher, prepare_game, tree_digest)

import update_game

EXTRA_SCRIPTS = 150
NEW_PATCHED = PATCHED_TEXT.replace("ReportPending(this, \"x\")", "ReportPending(this, \"y\")")


def stats(root):
    return {p.relative_to(root).as_posix(): (p.stat().st_size, p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()}


class IncrementalCase(unittest.TestCase):
    def setUp(self):
        self._dir = isolated_dir("incremental")
        self.root = self._dir.__enter__()
        self.setup = SyntheticSetup(self.root)
        for index in range(EXTRA_SCRIPTS):
            path = self.setup.game / f"Nuts/Script/Gen/Script{index}.as"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(f"class UGen{index}\r\n{{\r\n}}\r\n".encode())
        self.setup.profiles = make_profiles(self.setup.game)
        self.setup.__enter__()
        self.original = tree_digest(self.setup.game)
        self.out = self.setup.out

    def tearDown(self):
        try:
            self.assertEqual(tree_digest(self.setup.game), self.original, "the synthetic original install changed")
        finally:
            self.setup.__exit__(None, None, None)
            self._dir.__exit__(None, None, None)

    def update(self, settings=None, **kwargs):
        lines = []
        result = update_game.update(self.setup.game, self.out, settings or self.setup.settings, log=lines.append, **kwargs)
        self.lines = lines
        return result

    def script(self, name="ItoLog.as"):
        return self.setup.mod / "Script" / "ItTakesOne" / name

    def assertSettled(self):
        self.assertEqual(prepare_game.verify(self.setup.game, self.out), [])
        self.assertEqual(update_game.quick_verify(self.setup.game, self.out), [])
        self.assertFalse(update_game.update_dir(self.out).exists())

    def touched(self, before):
        after = stats(self.out)
        return sorted(rel for rel in set(before) | set(after) if before.get(rel) != after.get(rel))


class UpdateTests(IncrementalCase):
    def test_first_run_prepares_everything(self):
        result = self.update()
        self.assertEqual(result["mode"], "full")
        self.assertEqual(result["added"], len(prepare_game.read_marker(self.out)["files"]))
        self.assertSettled()

    def test_second_run_changes_nothing_and_hashes_nothing(self):
        self.update()
        before = stats(self.out)
        marker = (self.out / prepare_game.MARKER).read_bytes()
        with mock.patch.object(update_game, "detect") as detect, mock.patch.object(update_game, "sha256_of") as hashing, \
                mock.patch.object(update_game.shutil, "copy2") as copy:
            result = self.update()
        self.assertEqual((result["added"], result["updated"], result["restored"], result["removed"], result["copied"], result["hashed"]), (0,) * 6)
        self.assertEqual(result["reused"], len(prepare_game.read_marker(self.out)["files"]))
        self.assertEqual((detect.call_count, hashing.call_count, copy.call_count), (0, 0, 0))
        self.assertEqual(self.touched(before), [])
        self.assertEqual((self.out / prepare_game.MARKER).read_bytes(), marker)
        self.assertIn("==> Prepared game: current", self.lines[-1])

    def test_one_changed_script_touches_one_file(self):
        self.update()
        before = stats(self.out)
        self.script().write_text(self.script().read_text(encoding="utf-8") + "\n// changed\n", encoding="utf-8")
        with mock.patch.object(update_game.shutil, "copy2") as copy:
            result = self.update()
        self.assertEqual((result["updated"], result["added"], result["copied"]), (1, 0, 0))
        self.assertEqual(copy.call_count, 0)
        self.assertGreater(result["reused"], EXTRA_SCRIPTS)
        self.assertEqual(self.touched(before), [".ito_view.json", "Nuts/Script/ItTakesOne/ItoLog.as"])
        self.assertIn(b"// changed", (self.out / "Nuts/Script/ItTakesOne/ItoLog.as").read_bytes())
        self.assertSettled()
        self.assertIn("==> Updating changed scripts", self.lines)

    def test_one_changed_patch_touches_one_file(self):
        self.update()
        before = stats(self.out)
        diff = patcher.make_diff(ORIGINAL_TEXT.replace("\r\n", "\n"), NEW_PATCHED.replace("\r\n", "\n"), TARGET_SCRIPT)
        (self.setup.mod / "patches" / (TARGET_SCRIPT + ".diff")).write_text(diff, encoding="utf-8", newline="\n")
        manifest = common.read_json(self.setup.mod / "manifest.json")
        manifest["patches"][0]["patched_sha256"] = common.sha256_bytes(NEW_PATCHED.encode())
        common.write_json(self.setup.mod / "manifest.json", manifest)
        result = self.update()
        self.assertEqual((result["updated"], result["copied"]), (1, 0))
        self.assertEqual((self.out / "Nuts/Script" / TARGET_SCRIPT).read_bytes(), NEW_PATCHED.encode())
        self.assertEqual(len(self.touched(before)), 2)
        self.assertIn("==> Applying changed patches", self.lines)
        self.assertSettled()

    def test_changed_settings_update_only_the_config(self):
        self.update()
        before = stats(self.out)
        result = self.update(dict(self.setup.settings, solo=2, scope=0))
        self.assertEqual((result["updated"], result["copied"]), (1, 0))
        self.assertEqual(self.touched(before), [".ito_view.json", "Nuts/Script/ItTakesOne/ItoBuildConfig.as"])
        self.assertEqual(prepare_game.read_marker(self.out)["settings"]["solo"], 2)
        self.assertSettled()

    def test_changed_template_updates_the_config(self):
        self.update()
        template = self.setup.mod / "templates" / "ItoBuildConfig.as.in"
        template.write_text(template.read_text(encoding="utf-8") + "\nconst int ItoTemplateMarker = 1;\n", encoding="utf-8")
        result = self.update()
        self.assertEqual(result["updated"], 1)
        self.assertIn(b"ItoTemplateMarker", (self.out / "Nuts/Script/ItTakesOne/ItoBuildConfig.as").read_bytes())

    def test_input_pak_exists_only_in_the_prepared_folder(self):
        import ue_assets
        self.update()
        marker = prepare_game.read_marker(self.out)["files"]
        self.assertEqual(marker[prepare_game.INPUT_PAK]["mode"], "added")
        self.assertFalse((self.setup.game / prepare_game.INPUT_PAK).exists())
        pak = ue_assets.Pak(self.out / prepare_game.INPUT_PAK)
        try:
            config = pak.read(prepare_game.INPUT_CONFIG)
        finally:
            pak.close()
        self.assertIn(b'ActionName="ItoView"', config)
        self.assertIn(b"\r\n", config)
        self.assertSettled()

    def test_the_pak_under_its_former_name_is_replaced_by_the_current_one(self):
        self.update()
        marker = prepare_game.read_marker(self.out)
        os.rename(self.out / prepare_game.INPUT_PAK, self.out / prepare_game.LEGACY_PAK)
        marker["files"][prepare_game.LEGACY_PAK] = marker["files"].pop(prepare_game.INPUT_PAK)
        prepare_game.write_marker(self.out, marker)
        result = self.update()
        self.assertEqual((result["added"], result["removed"]), (1, 1))
        self.assertFalse((self.out / prepare_game.LEGACY_PAK).exists())
        self.assertTrue((self.out / prepare_game.INPUT_PAK).is_file())
        self.assertSettled()

    def test_changed_input_mappings_update_only_the_pak(self):
        self.update()
        before = stats(self.out)
        source = self.setup.mod / "input" / "WindowsInput.ini"
        source.write_bytes(source.read_bytes() + b"; changed\n")
        result = self.update()
        self.assertEqual((result["updated"], result["added"], result["copied"]), (1, 0, 0))
        self.assertEqual(self.touched(before), [".ito_view.json", prepare_game.INPUT_PAK])
        self.assertSettled()

    def test_added_script_is_added(self):
        self.update()
        self.script("ItoNew.as").write_text("class UItoNew : UObject\n{\n}\n", encoding="utf-8")
        result = self.update()
        self.assertEqual((result["added"], result["updated"], result["copied"]), (1, 0, 0))
        self.assertTrue((self.out / "Nuts/Script/ItTakesOne/ItoNew.as").is_file())
        self.assertSettled()

    def test_removed_script_is_removed_from_the_prepared_folder(self):
        self.script("ItoNew.as").write_text("class UItoNew : UObject\n{\n}\n", encoding="utf-8")
        self.update()
        self.script("ItoNew.as").unlink()
        result = self.update()
        self.assertEqual((result["removed"], result["updated"]), (1, 0))
        self.assertFalse((self.out / "Nuts/Script/ItTakesOne/ItoNew.as").exists())
        self.assertNotIn("Nuts/Script/ItTakesOne/ItoNew.as", prepare_game.read_marker(self.out)["files"])
        self.assertSettled()

    def test_removed_patch_restores_the_original(self):
        self.update()
        manifest = common.read_json(self.setup.mod / "manifest.json")
        manifest["patches"] = []
        common.write_json(self.setup.mod / "manifest.json", manifest)
        (self.setup.mod / "patches" / (TARGET_SCRIPT + ".diff")).unlink()
        result = self.update()
        self.assertEqual((result["restored"], result["copied"]), (1, 1))
        self.assertEqual((self.out / "Nuts/Script" / TARGET_SCRIPT).read_bytes(), ORIGINAL_TEXT.encode())
        self.assertEqual(prepare_game.read_marker(self.out)["files"]["Nuts/Script/" + TARGET_SCRIPT]["mode"], "copy")
        self.assertSettled()

    def test_a_patch_is_never_applied_twice(self):
        self.update()
        for _ in range(3):
            self.update()
        self.assertEqual((self.out / "Nuts/Script" / TARGET_SCRIPT).read_bytes(), PATCHED_TEXT.encode())
        self.update(dict(self.setup.settings, solo=0))
        self.update(dict(self.setup.settings, solo=1))
        self.assertEqual((self.out / "Nuts/Script" / TARGET_SCRIPT).read_bytes(), PATCHED_TEXT.encode())

    def test_missing_and_tampered_files_are_restored(self):
        self.update()
        dll = self.out / "Nuts/Binaries/Win64/steam_api64.dll"
        script = self.out / "Nuts/Script/Gen/Script7.as"
        pak = self.out / "Nuts/Content/Paks/pakchunk0-WindowsNoEditor.pak"
        dll.unlink()
        script.write_bytes(b"tampered!!")
        pak.unlink()
        result = self.update()
        self.assertEqual((result["restored"], result["copied"]), (3, 2))
        self.assertTrue(os.path.samefile(pak, self.setup.game / "Nuts/Content/Paks/pakchunk0-WindowsNoEditor.pak"))
        self.assertEqual(script.read_bytes(), (self.setup.game / "Nuts/Script/Gen/Script7.as").read_bytes())
        self.assertSettled()

    def test_missing_patched_file_is_rebuilt_from_the_original(self):
        self.update()
        (self.out / "Nuts/Script" / TARGET_SCRIPT).unlink()
        result = self.update()
        self.assertEqual(result["restored"], 1)
        self.assertEqual((self.out / "Nuts/Script" / TARGET_SCRIPT).read_bytes(), PATCHED_TEXT.encode())

    def test_hard_links_survive_updates(self):
        self.update()
        game = self.setup.game
        links = [install_profile.EXE, "Nuts/Content/Paks/pakchunk0-WindowsNoEditor.pak"]
        before = {rel: os.stat(self.out / rel).st_ino for rel in links}
        self.script().write_text(self.script().read_text(encoding="utf-8") + "\n// x\n", encoding="utf-8")
        self.update()
        self.update(dict(self.setup.settings, scope=0))
        for rel in links:
            self.assertTrue(os.path.samefile(self.out / rel, game / rel))
            self.assertEqual(os.stat(self.out / rel).st_ino, before[rel])
        for rel in ("Nuts/Script/Binds.Cache", "Nuts/Script/" + TARGET_SCRIPT):
            self.assertFalse(os.path.samefile(self.out / rel, game / rel))

    def test_steam_updating_one_file_updates_one_file(self):
        self.update()
        path = self.setup.game / "Nuts/Binaries/Win64/steam_api64.dll"
        path.write_bytes(b"new steam api")
        self.original = tree_digest(self.setup.game)
        with mock.patch.object(update_game.shutil, "copy2", wraps=update_game.shutil.copy2) as copy:
            result = self.update()
        self.assertEqual((result["updated"], result["copied"]), (1, 1))
        self.assertEqual(copy.call_count, 1)
        self.assertEqual((self.out / "Nuts/Binaries/Win64/steam_api64.dll").read_bytes(), b"new steam api")
        self.assertIn("game install: changed", "\n".join(self.lines))
        self.assertSettled()

    def test_file_removed_by_steam_is_removed(self):
        self.update()
        (self.setup.game / "Nuts/Binaries/Win64/steam_api64.dll").unlink()
        self.original = tree_digest(self.setup.game)
        result = self.update()
        self.assertEqual(result["removed"], 1)
        self.assertFalse((self.out / "Nuts/Binaries/Win64/steam_api64.dll").exists())

    def test_a_game_update_of_files_the_mod_does_not_change_is_brought_in(self):
        self.update()
        for rel, data in ((install_profile.EXE, b"MZ other build"), ("Nuts/Script/Vino/Example/Base.as", b"class UBase { int x; }\r\n")):
            with self.subTest(rel=rel):
                (self.setup.game / rel).write_bytes(data)
                self.original = tree_digest(self.setup.game)
                self.update()
                self.assertEqual((self.out / rel).read_bytes(), data)

    def test_a_game_update_the_patches_do_not_fit_is_refused_untouched(self):
        self.update()
        for rel, data in ((install_profile.BINDS, b"other bindings"), (f"Nuts/Script/{TARGET_SCRIPT}", b"class AOther\r\n{\r\n}\r\n")):
            with self.subTest(rel=rel):
                path = self.setup.game / rel
                saved = path.read_bytes()
                path.write_bytes(data)
                self.original = tree_digest(self.setup.game)
                before = tree_digest(self.out)
                with self.assertRaises(prepare_game.PrepareError) as raised:
                    self.update()
                self.assertEqual(raised.exception.code, install_profile.EXIT_INCOMPATIBLE)
                self.assertEqual(tree_digest(self.out), before)
                path.write_bytes(saved)
                self.original = tree_digest(self.setup.game)

    def test_foreign_folder_is_refused(self):
        self.out.mkdir(parents=True)
        (self.out / "data.bin").write_bytes(b"user data")
        with self.assertRaises(prepare_game.PrepareError):
            self.update()
        self.assertEqual((self.out / "data.bin").read_bytes(), b"user data")

    def test_changing_the_link_mode_rebuilds(self):
        self.update()
        self.assertEqual(self.update(link=False)["mode"], "full")
        self.assertFalse(os.path.samefile(self.out / install_profile.EXE, self.setup.game / install_profile.EXE))


class FailureTests(IncrementalCase):
    def prepare_two_changes(self):
        self.update()
        self.script().write_text(self.script().read_text(encoding="utf-8") + "\n// two\n", encoding="utf-8")
        return dict(self.setup.settings, scope=0)

    def test_failure_rolls_back_every_file(self):
        settings = self.prepare_two_changes()
        before = tree_digest(self.out)
        calls = []

        def fault(op):
            calls.append(op["rel"])
            if len(calls) == 2:
                raise RuntimeError("disk full")

        with self.assertRaises(RuntimeError):
            self.update(settings, fault=fault)
        self.assertEqual(len(calls), 2)
        self.assertEqual(tree_digest(self.out), before)
        self.assertEqual(prepare_game.read_marker(self.out)["state"], "ready")
        self.assertFalse(update_game.update_dir(self.out).exists())
        self.assertEqual(prepare_game.verify(self.setup.game, self.out), [])
        result = self.update(settings)
        self.assertEqual(result["updated"], 2)
        self.assertSettled()

    def test_failure_before_the_swap_changes_nothing(self):
        settings = self.prepare_two_changes()
        before = tree_digest(self.out)
        with mock.patch.object(update_game, "sha256_of", side_effect=OSError("cannot read")):
            with self.assertRaises(OSError):
                self.update(settings)
        self.assertEqual(tree_digest(self.out), before)
        self.assertEqual(prepare_game.read_marker(self.out)["state"], "ready")
        self.assertFalse(update_game.update_dir(self.out).exists())

    def test_an_interrupted_update_is_undone_by_the_next_run(self):
        settings = self.prepare_two_changes()
        before = tree_digest(self.out)

        def fault(op):
            raise RuntimeError("killed")

        with mock.patch.object(update_game, "undo", return_value=False), mock.patch.object(update_game, "discard"):
            with self.assertRaises(RuntimeError):
                self.update(settings, fault=fault)
        self.assertEqual(prepare_game.read_marker(self.out)["state"], "updating")
        self.assertTrue(update_game.quick_verify(self.setup.game, self.out))
        self.assertTrue(prepare_game.verify(self.setup.game, self.out))
        result = self.update(settings)
        self.assertEqual(result["updated"], 2)
        self.assertIn("==> Restored the previous prepared files after an interrupted update", self.lines)
        self.assertSettled()
        self.assertNotEqual(tree_digest(self.out), before)

    def test_interruption_restores_files_that_were_already_replaced(self):
        settings = self.prepare_two_changes()
        before = tree_digest(self.out)
        seen = []

        def fault(op):
            seen.append(op["rel"])
            if len(seen) == 2:
                raise RuntimeError("killed")

        with mock.patch.object(update_game, "undo", return_value=False), mock.patch.object(update_game, "discard"):
            with self.assertRaises(RuntimeError):
                self.update(settings, fault=fault)
        update_game.undo(self.out, log=lambda _l: None)
        self.assertEqual(tree_digest(self.out), before)
        self.assertEqual(prepare_game.read_marker(self.out)["state"], "ready")

    def test_an_interruption_while_the_journal_is_written_does_not_block_later_updates(self):
        settings = self.prepare_two_changes()
        before = tree_digest(self.out)
        writes = []
        replace = update_game.Path.replace

        def killed(path, target):
            if update_game.Path(target).name == update_game.JOURNAL:
                writes.append(path)
                raise KeyboardInterrupt
            return replace(path, target)

        with mock.patch.object(update_game.Path, "replace", killed), mock.patch.object(update_game, "discard"):
            with self.assertRaises(KeyboardInterrupt):
                self.update(settings)
        self.assertEqual(len(writes), 1)
        self.assertFalse((update_game.update_dir(self.out) / update_game.JOURNAL).exists(), "whole or absent, never truncated")
        self.assertEqual(tree_digest(self.out), before)
        self.assertEqual(self.update(settings)["updated"], 2)
        self.assertSettled()

    def test_unsafe_prepared_targets_are_refused(self):
        for target in (self.setup.game, self.setup.game / "Nuts" / "prepared", self.setup.game.parent, common.ROOT):
            with self.subTest(target=target):
                with self.assertRaises(ValueError):
                    update_game.update(self.setup.game, target, self.setup.settings, log=lambda _l: None)


if __name__ == "__main__":
    unittest.main()
