"""No path of the tools may change the Steam install: real hard links and junctions in isolated folders, with content, size, time and attributes of
every original compared before and after, through failures at every step."""
import json
import os
import stat
import unittest
from pathlib import Path
from unittest import mock

from helpers import PATCHED_TEXT, TARGET_SCRIPT, SyntheticSetup, common, install_profile, isolated_dir, prepare_game

import update_game

EXE, PAK = install_profile.EXE, "Nuts/Content/Paks/pakchunk0-WindowsNoEditor.pak"
SCRIPT = f"Nuts/Script/{TARGET_SCRIPT}"
try:
    from _winapi import CreateJunction
except ImportError:
    CreateJunction = None


def originals(root):
    """Everything a hard link shares: bytes, size, times, permission bits and Windows attributes."""
    found = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            info = path.stat()
            found[path.relative_to(root).as_posix()] = (common.sha256_of(path), info.st_size, info.st_mtime_ns, info.st_mode, getattr(info, "st_file_attributes", 0))
    return found


class SafetyCase(unittest.TestCase):
    def setUp(self):
        self._dir = isolated_dir("originals")
        self.root = self._dir.__enter__()
        self.setup = SyntheticSetup(self.root)
        for path in (self.setup.mod / "Script" / "ItTakesOne").glob("*.as"):
            if path.name not in ("ItoLog.as", "ItoSolo.as"):
                path.unlink()
        self.setup.__enter__()
        self.game, self.out = self.setup.game, self.setup.out
        self.before = originals(self.game)
        self.flagged = []

    def tearDown(self):
        try:
            self.assertEqual(originals(self.game), self.before, "an original of the game folder changed")
        finally:
            for path in self.root.rglob("*"):
                if path.is_file() and common.is_read_only(path):
                    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
            self.setup.__exit__(None, None, None)
            self._dir.__exit__(None, None, None)

    def update(self, settings=None, **kwargs):
        return update_game.update(self.game, self.out, settings or self.setup.settings, log=lambda _line: None, **kwargs)

    def edit(self, name="ItoLog.as"):
        path = self.setup.mod / "Script" / "ItTakesOne" / name
        path.write_text(path.read_text(encoding="utf-8") + "\n// changed\n", encoding="utf-8")

    def read_only(self, rel):
        os.chmod(self.game / rel, stat.S_IREAD)
        self.before = originals(self.game)

    def assertWorks(self):
        self.assertEqual(prepare_game.verify(self.game, self.out), [])
        self.assertEqual((self.out / SCRIPT).read_bytes(), PATCHED_TEXT.encode())
        self.assertTrue(os.path.samefile(self.game / PAK, self.out / PAK))
        self.assertFalse(update_game.update_dir(self.out).exists())


class LifeCycleTests(SafetyCase):
    def test_prepare_update_reinstall_rollback_and_remove(self):
        self.setup.prepare()
        self.assertTrue(os.path.samefile(self.game / EXE, self.out / EXE), "a real hard link")
        self.edit()
        self.update()
        self.assertWorks()
        self.edit()
        self.setup.prepare()
        prepare_game.rollback(self.game, self.out, log=lambda _line: None)
        prepare_game.remove_owned_tree(self.out, [self.game])
        prepare_game.remove_owned_tree(self.out.parent / f"{self.out.name}.previous", [self.game])
        self.assertFalse(self.out.exists())
        self.update()
        self.assertWorks()

    def test_a_link_made_a_copy_a_missing_and_a_changed_file_are_put_back(self):
        self.update()
        data = (self.out / PAK).read_bytes()
        (self.out / PAK).unlink()
        (self.out / PAK).write_bytes(data)
        (self.out / EXE).unlink()
        (self.out / SCRIPT).write_bytes(b"tampered")
        self.assertEqual(self.update()["restored"], 3)
        self.assertWorks()

    def test_a_patched_file_standing_on_a_hard_link_is_replaced_not_written_through(self):
        with mock.patch.object(prepare_game, "is_link_candidate", return_value=True):
            self.setup.prepare()
        self.assertEqual((self.out / SCRIPT).read_bytes(), PATCHED_TEXT.encode())
        self.assertFalse(os.path.samefile(self.game / SCRIPT, self.out / SCRIPT))
        (self.out / SCRIPT).unlink()
        os.link(self.game / SCRIPT, self.out / SCRIPT)
        self.update()
        self.assertEqual((self.out / SCRIPT).read_bytes(), PATCHED_TEXT.encode())


class FailureTests(SafetyCase):
    def test_a_failure_at_any_step_of_an_update_keeps_a_working_folder(self):
        self.update()
        names = ("ItoLog.as", "ItoSolo.as")
        for step in range(4):
            with self.subTest(step=step):
                (self.out / PAK).unlink()
                (self.out / SCRIPT).write_bytes(b"tampered")
                for name in names:
                    self.edit(name)
                calls = []

                def fault(op):
                    calls.append(op["rel"])
                    if len(calls) == step + 1:
                        raise OSError("disk full")

                with self.assertRaises(OSError):
                    self.update(fault=fault)
                self.assertEqual(len(calls), step + 1)
                self.assertEqual(originals(self.game), self.before)
                self.update()
                self.assertWorks()

    def test_a_kill_at_any_step_is_recovered_by_the_next_run(self):
        self.update()
        for step in range(3):
            with self.subTest(step=step):
                (self.out / PAK).unlink()
                self.edit("ItoLog.as")
                self.edit("ItoSolo.as")
                calls = []

                def killed(op):
                    calls.append(op["rel"])
                    if len(calls) == step + 1:
                        raise KeyboardInterrupt

                with mock.patch.object(update_game, "undo", return_value=False), mock.patch.object(update_game, "discard"):
                    with self.assertRaises(KeyboardInterrupt):
                        self.update(fault=killed)
                self.assertTrue(update_game.quick_verify(self.game, self.out))
                self.assertEqual(originals(self.game), self.before)
                self.update()
                self.assertWorks()

    def test_a_kill_after_the_update_was_done_does_not_undo_it(self):
        self.update()
        self.edit()
        with mock.patch.object(update_game, "remove_own_tree", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.update()
        result = self.update()
        self.assertEqual((result["updated"], result["restored"]), (0, 0))
        self.assertWorks()

    def test_a_failed_link_or_patch_leaves_no_half_prepared_folder(self):
        for target in ("link_file", "write_new"):
            with self.subTest(target), mock.patch.object(prepare_game, target, side_effect=prepare_game.PrepareError("no space")):
                with self.assertRaises(prepare_game.PrepareError):
                    self.setup.prepare()
            self.assertEqual([p.name for p in self.out.parent.iterdir() if p.is_dir()], [])
        self.setup.prepare()
        self.assertWorks()

    def test_an_interrupted_removal_can_be_repeated(self):
        self.setup.prepare()
        unlink, count = common.unlink_own, []

        def killed(path):
            count.append(path)
            if len(count) == 5:
                raise KeyboardInterrupt
            unlink(path)

        with mock.patch.object(common, "unlink_own", killed), self.assertRaises(KeyboardInterrupt):
            prepare_game.remove_owned_tree(self.out, [self.game])
        self.assertIsNotNone(prepare_game.read_marker(self.out), "the folder is still known as ours")
        prepare_game.remove_owned_tree(self.out, [self.game])
        self.assertFalse(self.out.exists())

    def test_an_empty_staging_folder_of_a_killed_run_does_not_block(self):
        (self.out.parent / f".{self.out.name}.staging").mkdir(parents=True)
        self.setup.prepare()
        self.assertWorks()

    def test_a_failed_rollback_keeps_the_current_folder(self):
        self.setup.prepare()
        self.edit()
        self.setup.prepare()
        rename = Path.rename

        def refused(path, target):
            if path.name.endswith(".previous"):
                raise PermissionError("in use")
            return rename(path, target)

        with mock.patch.object(Path, "rename", refused), self.assertRaises(PermissionError):
            prepare_game.rollback(self.game, self.out, log=lambda _line: None)
        self.assertWorks()
        prepare_game.rollback(self.game, self.out, log=lambda _line: None)
        self.assertIsNotNone(prepare_game.read_marker(self.out))


@unittest.skipUnless(os.name == "nt", "the read-only flag blocks a removal only on Windows")
class ReadOnlyTests(SafetyCase):
    def test_a_read_only_script_is_patched_in_the_copy_and_keeps_its_flag(self):
        for rel in (SCRIPT, "Nuts/Script/Vino/Example/Base.as", "Nuts/Binaries/Win64/steam_api64.dll"):
            self.read_only(rel)
        self.setup.prepare()
        self.assertWorks()
        self.edit()
        self.update()
        (self.out / SCRIPT).write_bytes(b"tampered")
        self.update()
        self.assertWorks()
        prepare_game.remove_owned_tree(self.out, [self.game])
        self.assertFalse(self.out.exists())

    def test_a_read_only_pak_is_not_linked_because_the_flag_would_be_shared(self):
        self.read_only(PAK)
        with self.assertRaisesRegex(prepare_game.PrepareError, "read-only.*--copy-all"):
            self.setup.prepare()
        self.assertFalse(self.out.exists())
        self.setup.prepare(link=False)
        self.assertFalse(os.path.samefile(self.game / PAK, self.out / PAK))
        prepare_game.remove_owned_tree(self.out, [self.game])
        self.assertFalse(self.out.exists())

    def test_a_pak_made_read_only_later_stops_a_removal_before_it_deletes_anything(self):
        self.setup.prepare()
        self.read_only(PAK)
        files = sorted(p for p in self.out.rglob("*"))
        with self.assertRaisesRegex(ValueError, "read-only and shared"):
            prepare_game.remove_owned_tree(self.out, [self.game])
        self.assertEqual(sorted(p for p in self.out.rglob("*")), files)
        with self.assertRaises(PermissionError):
            common.unlink_own(self.out / PAK)
        self.edit()
        self.update()
        self.assertWorks()


@unittest.skipUnless(CreateJunction, "junctions need Windows")
class JunctionTests(SafetyCase):
    def junction(self, folder):
        """The prepared folder's part replaced by a junction to the game's, as somebody saving space would."""
        for path in sorted(folder.rglob("*"), reverse=True):
            path.unlink() if path.is_file() else path.rmdir()
        folder.rmdir()
        CreateJunction(str(self.game / folder.relative_to(self.out)).replace("/", "\\"), str(folder).replace("/", "\\"))
        return folder

    def test_an_update_never_moves_files_through_a_junction(self):
        self.update()
        link = self.junction(self.out / "Nuts" / "Script" / "Vino")
        self.assertTrue((link / "Example" / "Base.as").is_file())
        with self.assertRaisesRegex(prepare_game.PrepareError, "link or junction"):
            self.update()
        self.assertEqual(originals(self.game), self.before)
        self.assertEqual(prepare_game.read_marker(self.out)["state"], "ready", "nothing was started")
        with self.assertRaisesRegex(ValueError, "link or junction"):
            prepare_game.remove_owned_tree(self.out, [self.game])
        os.rmdir(link)
        self.update()
        self.assertWorks()

    def test_a_junction_inside_the_game_folder_is_refused_by_both_ways(self):
        self.update()
        extra = self.game / "Nuts" / "Linked"
        CreateJunction(str(self.game / "Nuts" / "Script").replace("/", "\\"), str(extra).replace("/", "\\"))
        try:
            with self.assertRaisesRegex(prepare_game.PrepareError, "unexpected link"):
                self.update()
            with self.assertRaisesRegex(prepare_game.PrepareError, "unexpected link"):
                prepare_game.game_files(self.game)
        finally:
            os.rmdir(extra)
        self.assertWorks()

    def test_a_prepared_folder_that_is_a_junction_to_the_game_is_refused(self):
        self.out.parent.mkdir(parents=True, exist_ok=True)
        CreateJunction(str(self.game).replace("/", "\\"), str(self.out).replace("/", "\\"))
        try:
            for run in (self.update, self.setup.prepare, lambda: prepare_game.remove_owned_tree(self.out, [self.game])):
                with self.assertRaises((ValueError, prepare_game.PrepareError)):
                    run()
        finally:
            os.rmdir(self.out)


class UnexpectedEntryTests(SafetyCase):
    def test_a_folder_where_a_file_belongs_stops_the_update(self):
        self.update()
        (self.out / SCRIPT).unlink()
        (self.out / SCRIPT).mkdir()
        (self.out / SCRIPT / "note.txt").write_text("the player's", encoding="utf-8")
        with self.assertRaisesRegex(prepare_game.PrepareError, "is a folder where a file belongs"):
            self.update()
        self.assertEqual((self.out / SCRIPT / "note.txt").read_text(encoding="utf-8"), "the player's")

    def test_a_marker_naming_a_file_outside_the_folder_is_refused(self):
        self.update()
        marker = prepare_game.read_marker(self.out)
        outside = os.path.relpath(self.game / PAK, self.out).replace("\\", "/")
        marker["files"][outside] = {"mode": "added", "size": 1, "sha256": "x", "stat": [1, 1]}
        (self.out / prepare_game.MARKER).write_text(json.dumps(marker), encoding="utf-8")
        with self.assertRaisesRegex(prepare_game.PrepareError, "unexpected path"):
            self.update()


if __name__ == "__main__":
    unittest.main()
