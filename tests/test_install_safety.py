"""Nothing the launcher does may change the original game, and no failure may leave a broken installation behind. Real files, junctions and
hard links in isolated folders; every test compares the original game, the Steam files and the original saves before and after."""
import os
import shutil
import stat
import threading
import unittest
from collections import namedtuple
from pathlib import Path
from unittest import mock

from helpers import TARGET_SCRIPT, common
from launcher_setup import PAK, LauncherCase, backend, originals

import overlay
import progress
import ue_assets
import update_game

try:
    from _winapi import CreateJunction
except ImportError:
    CreateJunction = None
SCRIPT = f"Nuts/Script/{TARGET_SCRIPT}"
STEPS = ("written", "old pak kept", "old state kept", "new pak in place", "complete")
Usage = namedtuple("Usage", "total used free")


class Killed(BaseException):
    pass


class SafetyTests(LauncherCase):
    def setUp(self):
        super().setUp()
        self.protect()

    def nothing_installed(self):
        self.assertIsNone(self.layout.overlay.read())
        self.assertFalse(self.layout.overlay.pak.exists())
        self.assertFalse(self.layout.overlay.work.exists())

    def installed(self):
        return self.layout.overlay.pak.read_bytes(), self.layout.overlay.state.read_bytes()

    def newer_mod(self):
        (self.setup.mod / "Script/ItTakesOne/ItoNew.as").write_text("// newer\n")

    def stop_at(self, step, error=RuntimeError):
        def fault(name):
            if name == step:
                raise error(step)
        return fault

    def test_the_launcher_inside_the_game_and_the_game_inside_the_launcher(self):
        for root in (self.game, self.game / "mod", self.game.parent.parent.parent, self.temp):
            with self.subTest(root.name):
                existed = root.exists()
                with self.assertRaises(backend.LauncherError) as caught:
                    backend.detect(backend.Layout(root), self.log, self.game)
                self.assertEqual(caught.exception.kind, "location")
                self.assertEqual(root.exists(), existed)

    def test_a_folder_with_the_mod_in_it_is_no_original(self):
        copy = self.temp / "copy of the mod"
        update_game.update(self.game, copy, self.setup.settings, link=False, log=lambda _line: None)
        self.refused(copy, kind="mod_folder")

    def test_relative_empty_and_missing_paths(self):
        for folder in (Path("."), Path("relative/game"), Path("")):
            self.refused(folder, kind="not_game")
        self.refused(self.temp / "missing", kind="not_game")
        self.nothing_installed()

    @unittest.skipUnless(CreateJunction, "junctions need Windows")
    def test_every_written_folder_refuses_a_junction(self):
        saved = self.layout.saves / "Saved"
        for folder in (self.root / "user", saved, saved / "Paks", saved / "SaveGames", self.layout.overlay.work):
            for target in (self.game, self.saves):
                with self.subTest(folder=folder.name, target=target.name):
                    folder.parent.mkdir(parents=True, exist_ok=True)
                    CreateJunction(str(target), str(folder))
                    try:
                        self.refused(kind="location")
                        for command in (backend.play, backend.update, backend.status):
                            with self.assertRaises(backend.LauncherError):
                                command(self.layout, self.log)
                    finally:
                        os.rmdir(folder)

    @unittest.skipUnless(CreateJunction, "junctions need Windows")
    def test_a_link_inside_the_original_is_neither_an_obstacle_nor_written_through(self):
        outside = self.temp / "outside"
        outside.mkdir()
        (outside / "mine.txt").write_bytes(b"mine")
        CreateJunction(str(outside), str(self.game / "Extras"))
        try:
            self.protect()
            self.install()
            self.assertEqual([path.name for path in outside.iterdir()], ["mine.txt"])
            self.assertEqual(originals(self.library / "steamapps"), self.before[0])
        finally:
            self.before = None
            os.rmdir(self.game / "Extras")

    def test_every_write_stays_in_the_launchers_folder(self):
        """Watches the calls of the production code, so a file that is made and removed again would be seen too."""
        real_open, outside = open, []

        def watch(path, mode="r", *args, **kwargs):
            if set(mode) & set("wax+") and not common.is_within(Path(path), self.root):
                outside.append(str(path))
            return real_open(path, mode, *args, **kwargs)

        def guard(function, positions):
            def call(*args, **kwargs):
                outside.extend(str(args[i]) for i in positions if not common.is_within(Path(args[i]), self.root))
                return function(*args, **kwargs)
            return call
        guarded = [mock.patch("builtins.open", side_effect=watch), mock.patch("io.open", side_effect=watch)]
        guarded += [mock.patch.object(os, name, side_effect=guard(getattr(os, name), positions))
                    for name, positions in (("replace", (0, 1)), ("rename", (0, 1)), ("unlink", (0,)), ("mkdir", (0,)), ("rmdir", (0,)), ("chmod", (0,)))]
        self.install()
        self.newer_mod()
        for patch in guarded:
            patch.start()
        try:
            backend.update(self.layout, self.log)
            self.layout.overlay.pak.unlink()
            self.install()
            backend.status(self.layout, self.log)
            backend.detect(self.layout, self.log, self.game)
        finally:
            for patch in guarded:
                patch.stop()
        self.assertEqual(outside, [])

    def test_read_only_originals_stay_read_only(self):
        for rel in (SCRIPT, PAK):
            os.chmod(self.game / rel, stat.S_IREAD)
        self.protect()
        self.install()
        self.newer_mod()
        self.install()
        self.assertTrue(common.is_read_only(self.game / SCRIPT))

    def test_not_enough_space(self):
        with mock.patch.object(shutil, "disk_usage", return_value=Usage(0, 0, backend.SPACE_MARGIN)):
            self.assertRegex(self.refused(kind="space").message, r"\d+ MB needed, 64 MB available")
        self.nothing_installed()

    def test_a_patch_that_fails(self):
        diff = self.setup.mod / "patches" / (TARGET_SCRIPT + ".diff")
        diff.write_text(diff.read_text(encoding="utf-8").replace("bPressed = true", "bOther = true"), encoding="utf-8", newline="\n")
        self.refused(kind="unknown")
        self.nothing_installed()

    def test_a_pak_that_does_not_read_back_is_never_put_in_place(self):
        with mock.patch.object(ue_assets.Pak, "read", return_value=b"other"):
            self.assertIn("the written pak differs", self.refused(kind="failed").details[0])
        self.nothing_installed()

    def test_a_disk_that_fills_up_while_writing(self):
        with mock.patch.object(os, "fsync", side_effect=OSError(28, "No space left on device")):
            self.assertIn("No space left", self.refused(kind="failed").details[0])
        self.nothing_installed()

    def test_cancelling_at_every_stage_leaves_nothing_or_a_complete_mod(self):
        asked = []
        self.install(cancelled=lambda: asked.append(1) and False)
        shutil.rmtree(self.root / "user")
        undone = []
        for limit in range(len(asked)):
            with self.subTest(limit):
                calls = iter(range(10 ** 6))
                try:
                    self.install(cancelled=lambda limit=limit: next(calls) >= limit)
                except progress.Cancelled:
                    undone.append(limit)
                    self.nothing_installed()
                    self.assertFalse(self.layout.saves.exists())
                else:  # only the preparation after the installation was cancelled
                    self.assertEqual(self.layout.overlay.problems(self.layout.overlay.read()), [])
                    self.assertFalse(self.layout.fast.pak.exists() or self.layout.fast.stage.exists())
                    shutil.rmtree(self.root / "user")
        self.assertGreater(len(undone), 8)
        self.assertEqual(undone, list(range(len(undone))), "once the mod is in place it stays")
        self.install()

    def test_cancelling_a_reinstallation_keeps_the_working_one(self):
        self.install()
        before = self.installed()
        self.newer_mod()
        for command in (self.install, lambda **options: backend.update(self.layout, self.log, **options)):
            stop = threading.Event()
            with self.assertRaises(progress.Cancelled):
                command(cancelled=stop.is_set, fault=lambda step: stop.set() if step == "written" else None)
            self.assertEqual(self.installed(), before)
            self.assertFalse(self.layout.overlay.work.exists())

    def test_a_failure_at_every_step_of_a_first_installation(self):
        for step in STEPS[:-1]:
            with self.subTest(step):
                with self.assertRaises(RuntimeError):
                    self.install(fault=self.stop_at(step))
                self.nothing_installed()
        self.install()

    def test_a_failure_at_every_step_of_an_update_keeps_the_previous_one(self):
        self.install()
        before = self.installed()
        self.newer_mod()
        for step in STEPS[:-1]:
            with self.subTest(step):
                with self.assertRaises(RuntimeError):
                    self.install(fault=self.stop_at(step))
                self.assertEqual(self.installed(), before)
                self.assertFalse(self.layout.overlay.work.exists())
        with self.assertRaises(backend.LauncherError) as caught:
            backend.update(self.layout, self.log, fault=self.stop_at(STEPS[2], OSError))
        self.assertEqual((caught.exception.kind, self.installed()), ("failed", before))

    def test_a_process_killed_at_every_step_is_recovered_by_the_next_command(self):
        real = overlay.Overlay.recover
        for first in (True, False):
            for step in STEPS:
                with self.subTest(step=step, first=first):
                    shutil.rmtree(self.root / "user", ignore_errors=True)
                    before = None
                    (self.setup.mod / "Script/ItTakesOne/ItoNew.as").unlink(missing_ok=True)
                    if not first:
                        self.install()
                        before = self.installed()
                        self.newer_mod()
                    with mock.patch.object(overlay.Overlay, "recover", side_effect=[None, Killed()]), self.assertRaises(Killed):
                        self.install(fault=self.stop_at(step))
                    self.assertTrue(self.layout.overlay.work.is_dir())
                    real(self.layout.overlay, self.log.write)
                    self.assertFalse(self.layout.overlay.work.exists())
                    if step == "complete":
                        self.assertEqual(self.layout.overlay.problems(self.layout.overlay.read()), [])
                        self.assertNotEqual(self.installed(), before)
                    elif first:
                        self.nothing_installed()
                    else:
                        self.assertEqual(self.installed(), before)

    def test_recovery_leaves_a_folder_with_other_files_in_place(self):
        self.layout.overlay.work.mkdir(parents=True)
        (self.layout.overlay.work / "photo.jpg").write_bytes(b"mine")
        self.refused(kind="failed")
        self.assertEqual((self.layout.overlay.work / "photo.jpg").read_bytes(), b"mine")

    def test_a_long_launcher_path_is_refused(self):
        with mock.patch.object(backend, "MAX_ROOT", 20):
            self.refused(kind="location")

    def test_one_operation_at_a_time(self):
        self.assertFalse(backend.is_busy(self.layout))
        with backend.Lock(self.layout):
            self.assertTrue(backend.is_busy(self.layout))
            self.refused(kind="busy")
        self.assertFalse(backend.is_busy(self.layout))

    def test_a_running_game_is_only_read_by_an_installation(self):
        with mock.patch.object(backend.processes, "running_under", return_value=[4321]):
            self.protect()
            self.install()
        self.assertEqual(self.layout.overlay.problems(self.layout.overlay.read()), [])

    def test_the_real_layout_never_points_at_the_original_saves(self):
        self.assertFalse(common.overlaps(self.layout.saves, self.saves))
        environment = backend.child_environment(self.layout)
        self.assertEqual(environment["USERPROFILE"], str(self.root / "user"))
        self.assertEqual(sum(name.upper() == "USERPROFILE" for name in environment), 1)


if __name__ == "__main__":
    unittest.main()
