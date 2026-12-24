import json
import os
import unittest
from pathlib import Path

from helpers import (PATCHED_TEXT, ROOT, TARGET_SCRIPT, SyntheticSetup, common, install_profile, isolated_dir,
                     prepare_game, tree_digest)


class PrepareTests(unittest.TestCase):
    def setUp(self):
        self._dir = isolated_dir("prepare")
        self.root = self._dir.__enter__()
        self.setup = SyntheticSetup(self.root).__enter__()
        self.original = tree_digest(self.setup.game)

    def tearDown(self):
        try:
            self.assertEqual(tree_digest(self.setup.game), self.original, "the synthetic original install changed")
        finally:
            self.setup.__exit__(None, None, None)
            self._dir.__exit__(None, None, None)

    def test_prepare_layout(self):
        self.assertEqual(self.setup.prepare(), 0)
        out, game = self.setup.out, self.setup.game
        for rel in (install_profile.EXE, "Nuts/Content/Paks/pakchunk0-WindowsNoEditor.pak"):
            self.assertTrue(os.path.samefile(out / rel, game / rel), rel)
        for rel in ("Nuts/Binaries/Win64/steam_api64.dll", "Nuts/Script/Binds.Cache"):
            self.assertFalse(os.path.samefile(out / rel, game / rel), rel)
        self.assertFalse((out / "Nuts/Script/PrecompiledScript.Cache").exists())
        self.assertEqual((out / "Nuts/Script" / TARGET_SCRIPT).read_bytes(), PATCHED_TEXT.encode())
        config = (out / "Nuts/Script/ItTakesOne/ItoBuildConfig.as").read_bytes()
        self.assertNotIn(b"{{", config)
        self.assertIn(b"\r\n", config)
        self.assertTrue((out / "Nuts/Binaries/Win64/steam_appid.txt").is_file())
        self.assertEqual(prepare_game.verify(game, out), [])

    def test_patched_files_are_never_links(self):
        self.setup.prepare()
        marker = prepare_game.read_marker(self.setup.out)
        for rel, record in marker["files"].items():
            if record["mode"] == "link":
                self.assertTrue(prepare_game.is_link_candidate(rel), rel)
                self.assertFalse(rel.startswith("Nuts/Script/"), rel)

    def test_a_mod_pak_copied_into_the_game_folder_is_never_written_through_its_link(self):
        stray = self.setup.game / prepare_game.INPUT_PAK
        stray.write_bytes(b"a pak the player copied here")
        self.original = tree_digest(self.setup.game)
        self.assertEqual(self.setup.prepare(), 0)
        self.assertEqual(stray.read_bytes(), b"a pak the player copied here")
        self.assertFalse(os.path.samefile(stray, self.setup.out / prepare_game.INPUT_PAK))
        self.assertEqual((self.setup.out / prepare_game.INPUT_PAK).read_bytes(), prepare_game.generated_files()[prepare_game.INPUT_PAK])

    def test_second_run_is_idempotent(self):
        self.setup.prepare()
        before = prepare_game.read_marker(self.setup.out)["prepared_at"]
        lines = []
        self.assertEqual(prepare_game.prepare(self.setup.game, self.setup.out, self.setup.settings, log=lines.append), 0)
        self.assertEqual(lines, [f"up to date: {self.setup.out.resolve()}"])
        self.assertEqual(prepare_game.read_marker(self.setup.out)["prepared_at"], before)
        self.assertFalse((self.setup.out.parent / "game.previous").exists())

    def test_tampered_folder_is_rebuilt(self):
        self.setup.prepare()
        target = self.setup.out / "Nuts/Script" / TARGET_SCRIPT
        target.write_bytes(b"tampered")
        self.assertTrue(prepare_game.verify(self.setup.game, self.setup.out))
        self.setup.prepare()
        self.assertEqual(prepare_game.verify(self.setup.game, self.setup.out), [])

    def test_new_settings_keep_previous_and_rollback(self):
        self.setup.prepare()
        changed = dict(self.setup.settings, preferred_character=2)
        self.setup.prepare(settings=changed)
        previous = self.setup.out.parent / "game.previous"
        self.assertEqual(prepare_game.read_marker(self.setup.out)["settings"]["preferred_character"], 2)
        self.assertEqual(prepare_game.read_marker(previous)["settings"]["preferred_character"], self.setup.settings["preferred_character"])
        prepare_game.rollback(self.setup.game, self.setup.out, log=lambda _l: None)
        self.assertEqual(prepare_game.read_marker(self.setup.out)["settings"]["preferred_character"], self.setup.settings["preferred_character"])
        self.assertEqual(prepare_game.read_marker(previous)["settings"]["preferred_character"], 2)

    def test_remove_only_owned_folders(self):
        self.setup.prepare()
        foreign = self.root / "foreign"
        foreign.mkdir()
        (foreign / "keep.txt").write_text("x")
        with self.assertRaises(prepare_game.PrepareError):
            prepare_game.remove_owned_tree(foreign, [self.setup.game])
        self.assertTrue((foreign / "keep.txt").exists())
        prepare_game.remove_owned_tree(self.setup.out, [self.setup.game])
        self.assertFalse(self.setup.out.exists())

    def test_existing_foreign_folder_is_refused(self):
        self.setup.out.mkdir(parents=True)
        (self.setup.out / "data.bin").write_bytes(b"user data")
        with self.assertRaises(prepare_game.PrepareError):
            self.setup.prepare()
        self.assertEqual((self.setup.out / "data.bin").read_bytes(), b"user data")

    def test_unsafe_targets_are_refused(self):
        unsafe = ["", "relative/path", str(ROOT), str(ROOT / "build"), str(ROOT.parent), str(Path(ROOT.anchor)),
                  str(self.setup.game), str(self.setup.game / "Nuts"), str(self.setup.game.parent),
                  str(self.root / ".git" / "x"), str(self.root / ".claude"), str(self.root / "a" / ".." / "b"),
                  str(Path.home())]
        for target in unsafe:
            with self.subTest(target=target):
                with self.assertRaises(ValueError):
                    common.assert_safe_target(target, protected=[self.setup.game], label="test")

    def test_prepare_refuses_targets_in_the_game(self):
        for target in (self.setup.game, self.setup.game / "Nuts" / "prepared", self.setup.game.parent):
            with self.subTest(target=target):
                with self.assertRaises(ValueError):
                    prepare_game.prepare(self.setup.game, target, self.setup.settings, log=lambda _l: None)

    def test_modified_install_is_incompatible(self):
        script = self.setup.game / "Nuts/Script" / TARGET_SCRIPT
        saved = script.read_bytes()
        script.write_bytes(saved.replace(b"bPressed", b"bPushed"))
        try:
            with self.assertRaises(prepare_game.PrepareError) as raised:
                self.setup.prepare()
            self.assertEqual(raised.exception.code, install_profile.EXIT_INCOMPATIBLE)
            self.assertFalse(self.setup.out.exists())
        finally:
            script.write_bytes(saved)

    def test_unknown_bindings_are_incompatible_and_the_executable_is_not_asked(self):
        exe = self.setup.game / install_profile.EXE
        binds = self.setup.game / install_profile.BINDS
        saved = exe.read_bytes(), binds.read_bytes()
        exe.write_bytes(b"MZ another build")
        try:
            self.assertEqual(install_profile.detect(self.setup.game)["status"], "ok")
            binds.write_bytes(b"other bindings")
            self.assertEqual(install_profile.detect(self.setup.game)["status"], "unknown")
            with self.assertRaises(prepare_game.PrepareError) as raised:
                self.setup.prepare()
            self.assertEqual(raised.exception.code, install_profile.EXIT_INCOMPATIBLE)
        finally:
            exe.write_bytes(saved[0])
            binds.write_bytes(saved[1])

    def test_cli_exit_codes(self):
        self.assertEqual(prepare_game.main(["prepare", "--game", str(self.setup.game), "--out", str(self.setup.out)]), 0)
        self.assertEqual(prepare_game.main(["verify", "--game", str(self.setup.game), "--out", str(self.setup.out)]), 0)
        self.assertEqual(prepare_game.main(["detect", "--game", str(self.root / "missing")]), install_profile.EXIT_INCOMPATIBLE)
        self.assertEqual(prepare_game.main(["bogus"]), install_profile.EXIT_USAGE)

    def test_no_staging_left_after_failure(self):
        manifest_path = self.setup.mod / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["patches"][0]["patched_sha256"] = "0" * 64
        manifest_path.write_text(json.dumps(manifest))
        with self.assertRaises(prepare_game.PrepareError):
            self.setup.prepare()
        self.assertFalse((self.setup.out.parent / ".game.staging").exists())
        self.assertFalse(self.setup.out.exists())


class SafetyHelperTests(unittest.TestCase):
    def test_safe_rmtree_refuses_outside_root(self):
        with isolated_dir("safety") as root:
            outside = root / "x"
            outside.mkdir()
            for target, base in ((ROOT, root), (root, outside), (Path(ROOT.anchor), root)):
                with self.subTest(target=target):
                    with self.assertRaises(ValueError):
                        common.safe_rmtree(target, base)
            self.assertTrue(outside.exists())


if __name__ == "__main__":
    unittest.main()
