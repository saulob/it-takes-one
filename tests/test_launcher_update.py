"""The installed mod after the launcher updated itself: what is made again and what is not. Synthetic game; the engine is a stand-in."""
import unittest
from unittest import mock

from helpers import ROOT, common, prepare_game
from launcher_setup import LauncherCase, backend
from test_fast_start import FastStartCase

import fast_start
import overlay

NEXT = "{}.{}.0".format(common.MOD_VERSION.split(".")[0], int(common.MOD_VERSION.split(".")[1]) + 1)


class NewVersion:
    """The same tools and mod under a later version number."""

    def __enter__(self):
        self.patches = [mock.patch.object(module, "MOD_VERSION", NEXT) for module in (overlay, backend, prepare_game)]
        for patch in self.patches:
            patch.start()

    def __exit__(self, *_error):
        for patch in self.patches:
            patch.stop()


class IdentityTests(unittest.TestCase):
    def test_the_version_number_is_not_part_of_the_identity(self):
        before = overlay.compute_mod_digest()
        self.assertRegex(before, r"^[0-9a-f]{64}\.[0-9a-f]{64}$")
        manifest = prepare_game.MOD / "manifest.json"
        read = overlay.read_json
        with NewVersion(), mock.patch.object(overlay, "read_json", lambda path: {**read(path), "mod_version": NEXT} if path == manifest else read(path)):
            self.assertEqual(overlay.compute_mod_digest(), before)

    def test_the_launcher_and_the_bug_report_are_not_part_of_it(self):
        self.assertFalse(set(overlay.MAKERS) & {"launcher_backend.py", "bug_report.py", "report_flow.py", "report_http.py", "session.py", "common.py"})
        for name in overlay.MAKERS:
            self.assertTrue((ROOT / "tools" / name).is_file(), name)

    def test_a_line_ending_is_not_a_change(self):
        read = overlay.Path.read_bytes
        before = overlay.compute_mod_digest()
        with mock.patch.object(overlay.Path, "read_bytes", lambda path: read(path).replace(b"\r\n", b"\n").replace(b"\n", b"\r\n") if path.name in overlay.MAKERS else read(path)):
            self.assertEqual(overlay.compute_mod_digest(), before)


class LauncherUpdateTests(FastStartCase):
    def setUp(self):
        super().setUp()
        self.install()
        self.protect()
        self.state_before = self.layout.overlay.read()

    def files(self):
        return {path: (path.stat().st_ino, path.stat().st_mtime_ns, common.sha256_of(path)) for path in (self.layout.overlay.pak, self.fast.pak, self.fast.state, self.layout.overlay.state)}

    def installed(self):
        self.events.clear()
        backend.status(self.layout, self.log)
        return self.sent("installed")[0]

    def test_a_new_launcher_alone_makes_nothing_again(self):
        before = self.files()
        with NewVersion():
            shown = self.installed()
            self.assertEqual((shown["mod"], shown["mod_outdated"]), (NEXT, 0))
            self.assertTrue(self.is_fast())
            backend.update(self.layout, self.log)
            self.assertIn(f"It Takes One {NEXT}, profile", self.session_text(1))
        after = self.files()
        for path in (self.layout.overlay.pak, self.fast.pak, self.layout.overlay.state):
            self.assertEqual(after[path], before[path], path.name)
        self.assertEqual(self.runs, 1)

    def test_the_game_chosen_and_the_saves_stay(self):
        save = self.layout.saves / "SaveData.Nuts"
        save.write_bytes(b"mod campaign")
        with NewVersion():
            self.mod_changes()
            backend.update(self.layout, self.log)
        self.assertEqual(save.read_bytes(), b"mod campaign")
        self.assertEqual(self.layout.overlay.read()["game"], self.state_before["game"])
        self.assertEqual(backend.load_config(self.layout)["source"], str(self.game))

    def test_new_scripts_go_through_the_usual_update(self):
        with NewVersion():
            self.mod_changes()
            self.assertEqual(self.installed()["mod_outdated"], 1)
            self.assertEqual(self.installed()["mod"], common.MOD_VERSION, "what is installed is still the earlier version")
            backend.update(self.layout, self.log)
            self.assertEqual((self.installed()["mod"], self.installed()["mod_outdated"]), (NEXT, 0))
            self.assertTrue(self.is_fast())
        self.assertEqual(self.runs, 2)

    def test_new_tools_that_make_the_same_pak_keep_the_scripts(self):
        scripts = overlay.scripts_of(overlay.mod_digest())
        pak = self.files()[self.layout.overlay.pak]
        with NewVersion(), mock.patch.object(overlay, "mod_digest", return_value=f"{scripts}.{'0' * 64}"):
            self.assertEqual(self.installed()["mod_outdated"], 1)
            backend.update(self.layout, self.log)
            self.assertEqual(self.installed()["mod_outdated"], 0)
            self.assertTrue(self.is_fast())
        self.assertEqual(self.files()[self.layout.overlay.pak], pak)
        self.assertEqual(self.runs, 1)

    def test_a_new_picture_makes_the_pak_again_and_keeps_the_scripts(self):
        (self.setup.mod / "notes.txt").write_text("not a script")
        self.assertEqual(self.installed()["mod_outdated"], 1)
        backend.update(self.layout, self.log)
        self.assertEqual((self.installed()["mod_outdated"], self.is_fast(), self.runs), (0, True, 1))

    def test_a_setting_this_version_adds_is_brought_in_once_and_a_changed_one_stays(self):
        common.write_json(self.layout.overlay.state, {**self.state_before, "settings": {**self.state_before["settings"], "jump_height": 3}})
        self.assertEqual(self.installed()["mod_outdated"], 0)
        with mock.patch.object(backend, "PLAYER_SETTINGS", {**backend.PLAYER_SETTINGS, "added": 1}):
            self.assertEqual(self.installed()["mod_outdated"], 1)
            backend.update(self.layout, self.log)
            self.assertEqual(self.installed()["mod_outdated"], 0)
        settings = self.layout.overlay.read()["settings"]
        self.assertEqual((settings["added"], settings["jump_height"]), (1, 3))

    def test_the_scripts_of_another_version_of_the_game_stay_for_it(self):
        other = self.another_version()
        self.install(other)
        kept = {path.name for path in self.fast.kept.iterdir()}
        self.assertEqual(len(kept), 2)
        scripts = overlay.scripts_of(overlay.mod_digest())
        with NewVersion(), mock.patch.object(overlay, "mod_digest", return_value=f"{scripts}.{'1' * 64}"):
            backend.update(self.layout, self.log)
            self.assertEqual({path.name for path in self.fast.kept.iterdir()}, kept)
            self.install(self.game)
            self.assertTrue(self.is_fast())
        self.assertEqual(self.runs, 2)


class NotInstalledTests(LauncherCase):
    def test_without_the_mod_an_update_has_nothing_to_do(self):
        with NewVersion():
            backend.status(self.layout, self.log)
        self.assertEqual(self.sent("installed"), [])
        self.assertFalse(fast_start.FastStart(self.layout.user, self.layout.saves).pak.exists())


if __name__ == "__main__":
    unittest.main()
