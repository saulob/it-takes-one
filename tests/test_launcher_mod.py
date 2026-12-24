"""The mod after its installation: why it is made again, what is reused, its removal, and a launcher folder that moves. Synthetic game."""
import json
import os
import shutil
import stat
import unittest
from pathlib import Path
from unittest import mock

from helpers import TARGET_SCRIPT, SyntheticSetup, common, install_profile, prepare_game
from launcher_setup import BINDS, LauncherCase, backend, write_manifest

import overlay
import processes
import ue_assets

try:
    from _winapi import CreateJunction
except ImportError:
    CreateJunction = None
REMOVAL_STEPS = (f"{overlay.PAK_NAME} taken", "state taken")


class Killed(BaseException):
    pass


def write_pak(path, files):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(ue_assets.write_pak(files, seed=1))


def command(*arguments):
    """main() with a stand-in for the output the window reads."""
    with mock.patch.object(backend.sys, "stdout", mock.MagicMock()), mock.patch("threading.Thread"):
        return backend.main([str(argument) for argument in arguments])


class ModCase(LauncherCase):
    def setUp(self):
        super().setUp()
        self.protect()
        self.overlay = self.layout.overlay

    def reasons(self):
        found = [values["reason"] for values in self.sent("preparing")]
        self.events.clear()
        return found

    def newer_mod(self, text="// newer\n"):
        (self.setup.mod / "Script/ItTakesOne/ItoNew.as").write_text(text)

    def pak_identity(self):
        info = self.overlay.pak.stat()
        return info.st_ino, info.st_mtime_ns, info.st_size

    def play(self):
        with mock.patch.object(backend.session, "run", return_value=backend.session.Outcome(0, backend.session.UNPROVEN)) as run:
            self.assertEqual(backend.play(self.layout, self.log), 0)
        return run

    def installed(self):
        return self.overlay.read()


class PreparationTests(ModCase):
    def patched_by(self, action):
        with mock.patch.object(prepare_game, "patch_original", wraps=prepare_game.patch_original) as patch:
            action()
        return patch.call_count

    def test_every_reason_is_named(self):
        self.install()
        self.assertEqual(self.reasons(), ["First installation"])
        self.install()
        self.assertEqual(self.reasons(), ["Already up to date"])
        self.newer_mod()
        backend.update(self.layout, self.log)
        self.assertEqual(self.reasons(), ["Mod content changed"])
        self.install(explicit=True)
        self.assertEqual(self.reasons(), ["Explicit reinstall"])
        self.overlay.pak.unlink()
        self.install()
        self.assertEqual(self.reasons(), ["Missing overlay"])
        with open(self.overlay.pak, "ab") as pak:
            pak.write(b"more")
        self.install()
        self.assertEqual(self.reasons(), ["Damaged overlay"])
        state = self.installed()
        del state["sources"]
        common.write_json(self.overlay.state, state)
        self.install()
        self.assertEqual(self.reasons(), ["Installed by an earlier launcher"])
        text = self.log_text()
        for reason in ("First installation", "Already up to date", "Mod content changed", "Explicit reinstall", "Missing overlay", "Damaged overlay"):
            self.assertIn(f"preparation: {reason}", text)

    def test_a_changed_game_is_named_with_what_changed(self):
        self.install()
        self.before = None
        self.change_original(BINDS, b"other bindings")
        self.reasons()
        backend.update(self.layout, self.log)
        self.assertEqual(self.reasons(), ["Game content changed"])
        self.assertIn(BINDS, self.log_text())

    def test_another_installation_is_named(self):
        self.install()
        other = SyntheticSetup(self.temp / "Outra cópia").game
        self.reasons()
        self.install(other)
        self.assertEqual(self.reasons(), ["Game installation changed"])
        self.assertTrue(backend.same_folder(self.installed()["game"], other))

    def test_nothing_is_made_or_written_when_nothing_changed(self):
        self.install()
        before, state = self.pak_identity(), self.overlay.state.read_bytes()
        with mock.patch.object(ue_assets, "write_pak", side_effect=AssertionError("the pak was made again")):
            self.assertEqual(self.patched_by(self.install), 0)
        self.assertEqual((self.pak_identity(), self.overlay.state.read_bytes()), (before, state))
        self.assertEqual([values for values in self.sent("stage") if values.get("label") == "Applying patches"][1:], [])

    def test_an_update_reuses_the_scripts_that_did_not_change(self):
        self.install()
        script = f"Nuts/Script/{TARGET_SCRIPT}"
        before = self.installed()["files"][script]
        self.newer_mod()
        self.assertEqual(self.patched_by(lambda: backend.update(self.layout, self.log)), 0)
        self.assertEqual(self.installed()["files"][script], before)
        self.assertIn("1 of them already made", self.log_text())

    def test_an_explicit_reinstall_reuses_nothing_and_keeps_an_equal_pak(self):
        self.install()
        before = self.pak_identity()
        self.assertEqual(self.patched_by(lambda: self.install(explicit=True)), 1)
        self.assertEqual(self.pak_identity(), before)
        self.assertIn("pak kept, its content is the same", self.log_text())

    def test_a_script_changed_inside_the_pak_is_never_reused(self):
        self.install()
        state = self.installed()
        state["files"][f"Nuts/Script/{TARGET_SCRIPT}"] = "0" * 64
        self.assertEqual(self.overlay.patched(state, self.game), {})

    def test_playing_twice_prepares_nothing(self):
        self.install()
        before = self.pak_identity()
        self.reasons()
        for _ in range(2):
            with mock.patch.object(backend, "put_in_place", side_effect=AssertionError("prepared again")):
                self.play()
        self.assertEqual((self.reasons(), self.pak_identity()), ([], before))

    def test_opening_again_or_a_new_launcher_with_the_same_mod_asks_for_nothing(self):
        self.install()
        self.events.clear()
        backend.status(backend.Layout(self.root), self.log)
        self.assertEqual(self.sent("installed")[0]["mod_outdated"], 0)
        for path in self.setup.mod.rglob("*"):
            os.utime(path)
        backend.status(backend.Layout(self.root), self.log)
        self.assertEqual(self.sent("installed")[-1]["mod_outdated"], 0)


class RemovalTests(ModCase):
    def setUp(self):
        super().setUp()
        self.install()
        self.kept = {
            self.layout.saves / "SaveData.Nuts": b"mod campaign",
            self.layout.saves / "Saved/Config/WindowsNoEditor/GameUserSettings.ini": b"[mine]",
            self.overlay.pak.with_name("AnotherMod_P.pak"): b"another mod",
            self.overlay.pak.with_name("notes.txt"): b"mine",
            self.layout.user / "unknown.bin": b"unknown",
            self.layout.logs / "it_takes_one_001.log": b"a session",
            self.layout.logs / "bug_reports/bug_report_001.txt": b"a report",
            self.layout.logs / "save_backups/it_takes_one_001/SaveData.Nuts": b"backup",
            self.root / "it_takes_one.exe": b"MZ",
            self.root / "app/tools/launcher_backend.py": b"files to install again",
        }
        for path, data in self.kept.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

    def uninstall(self, **kwargs):
        backend.uninstall(self.layout, self.log, **kwargs)

    def assert_kept(self):
        for path, data in self.kept.items():
            self.assertEqual(path.read_bytes(), data, path.name)

    def assert_removed(self):
        self.assertFalse(self.overlay.pak.exists() or self.overlay.state.exists() or self.overlay.work.exists())
        self.assert_kept()

    def refuse(self, kind):
        before = self.pak_identity(), self.overlay.state.read_bytes()
        with self.assertRaises(backend.LauncherError) as caught:
            self.uninstall()
        self.assertEqual(caught.exception.kind, kind)
        self.assertEqual((self.pak_identity(), self.overlay.state.read_bytes()), before)
        self.assert_kept()

    def test_only_the_mod_is_removed_and_the_first_state_is_back(self):
        self.uninstall()
        self.assert_removed()
        self.events.clear()
        backend.status(self.layout, self.log)
        self.assertEqual(self.sent("installed"), [])
        self.assertTrue(backend.same_folder(self.sent("source")[0]["path"], self.game), "the last game folder stays as a suggestion")
        with self.assertRaises(backend.LauncherError) as caught:
            backend.play(self.layout, self.log)
        self.assertEqual(caught.exception.kind, "not_installed")

    def test_installing_again_gives_the_same_mod_and_keeps_the_saves(self):
        before = self.overlay.pak.read_bytes()
        self.uninstall()
        self.install()
        self.assertEqual(self.overlay.pak.read_bytes(), before)
        self.assert_kept()
        self.play()

    def test_a_failure_at_every_step_keeps_the_installation(self):
        before = self.overlay.pak.read_bytes(), self.overlay.state.read_bytes()
        for step in REMOVAL_STEPS:
            with self.subTest(step):
                def fault(name):
                    if name == step:
                        raise OSError(step)
                with self.assertRaises(backend.LauncherError):
                    self.uninstall(fault=fault)
                self.assertEqual((self.overlay.pak.read_bytes(), self.overlay.state.read_bytes()), before)
                self.assertFalse(self.overlay.work.exists())
                self.play()

    def test_a_removal_cut_short_is_undone_or_finished_the_next_time(self):
        before = self.overlay.pak.read_bytes()
        real = overlay.Overlay.recover
        for step in (*REMOVAL_STEPS, "removed"):
            with self.subTest(step):
                def fault(name):
                    if name == step:
                        raise Killed()
                with mock.patch.object(overlay.Overlay, "recover", side_effect=[None, None]), self.assertRaises(Killed):
                    self.uninstall(fault=fault)
                self.assertTrue(self.overlay.work.is_dir())
                real(self.overlay, self.log.write)
                self.assertFalse(self.overlay.work.exists())
                if step == "removed":
                    self.assert_removed()
                else:
                    self.assertEqual(self.overlay.pak.read_bytes(), before)
                    self.assertIsNotNone(self.installed())
                self.assert_kept()

    def test_a_pak_or_a_game_in_use_is_left_alone(self):
        with mock.patch.object(processes, "file_users", return_value=[4242]):
            self.refuse("running")
        with mock.patch.object(processes, "running_under", return_value=[4242]):
            self.refuse("running")

    def test_a_pak_under_the_earlier_name_goes_only_when_it_is_the_mods(self):
        shutil.copyfile(self.overlay.pak, self.overlay.legacy_pak)
        self.uninstall()
        self.assertFalse(self.overlay.legacy_pak.exists())
        self.install()
        write_pak(self.overlay.legacy_pak, {"Nuts/Script/Other/Theirs.as": b"theirs"})
        theirs = self.overlay.legacy_pak.read_bytes()
        self.uninstall()
        self.assertEqual(self.overlay.legacy_pak.read_bytes(), theirs)

    def test_a_game_that_is_gone_does_not_stop_the_removal(self):
        state = self.installed()
        common.write_json(self.overlay.state, {**state, "game": str(self.temp / "gone")})
        self.uninstall()
        self.assert_removed()

    def test_nothing_to_remove(self):
        self.uninstall()
        with self.assertRaises(backend.LauncherError) as caught:
            self.uninstall()
        self.assertEqual(caught.exception.kind, "not_installed")
        self.assert_kept()

    @unittest.skipUnless(CreateJunction, "junctions need Windows")
    def test_a_junction_is_never_followed(self):
        outside = self.temp / "outside"
        write_pak(outside / overlay.PAK_NAME, {"Nuts/Script/ItTakesOne/Mine.as": b"mine"})
        paks = self.overlay.pak.parent
        moved = paks.with_name("Moved")
        paks.rename(moved)
        CreateJunction(str(outside), str(paks))
        try:
            with self.assertRaises(backend.LauncherError) as caught:
                self.uninstall()
            self.assertEqual(caught.exception.kind, "location")
            self.assertEqual([path.name for path in outside.iterdir()], [overlay.PAK_NAME])
        finally:
            os.rmdir(paks)
            moved.rename(paks)


class PortableTests(ModCase):
    def test_a_moved_folder_keeps_the_mod_the_saves_and_the_game(self):
        self.install()
        (self.layout.saves / "SaveData.Nuts").write_bytes(b"mod campaign")
        target = self.temp / "Meus Jogos ção" / "It Takes One 日本"
        target.parent.mkdir()
        self.root.rename(target)
        self.root, self.layout = target, backend.Layout(target)
        self.overlay = self.layout.overlay
        self.log = backend.Log(backend.reserve_log(self.layout.logs, "launcher"))
        self.events.clear()
        backend.status(self.layout, self.log)
        self.assertEqual(self.sent("installed")[0]["mod_outdated"], 0)
        self.assertEqual(self.sent("folders")[0], {"mod": self.overlay.pak.parent, "saves": self.layout.saves, "logs": self.layout.logs})
        before = self.pak_identity()
        run = self.play()
        self.assertEqual(self.pak_identity(), before)
        self.assertIn(f"-UserDir={self.layout.saves}", run.call_args.args[0].arguments)
        self.assertEqual((self.layout.saves / "SaveData.Nuts").read_bytes(), b"mod campaign")

    def test_the_state_never_names_the_launchers_folder(self):
        self.install()
        for path in (self.overlay.state, self.layout.config):
            self.assertNotIn(self.root.name, json.dumps(common.read_json(path)), path.name)

    def test_the_working_folder_does_not_matter(self):
        self.install()
        elsewhere = self.temp / "elsewhere"
        elsewhere.mkdir()
        before = Path.cwd()
        os.chdir(elsewhere)
        try:
            backend.status(self.layout, self.log)
            self.play()
            self.newer_mod()
            backend.update(self.layout, self.log)
            backend.uninstall(self.layout, self.log)
        finally:
            os.chdir(before)
        self.assertEqual(list(elsewhere.iterdir()), [])

    def test_a_folder_that_cannot_be_written_is_said_and_nothing_goes_elsewhere(self):
        blocked = self.temp / "blocked"
        blocked.mkdir()
        real = Path.mkdir

        def mkdir(path, *args, **kwargs):
            if common.is_within(Path(path), blocked):
                raise PermissionError(13, "denied", str(path))
            return real(path, *args, **kwargs)
        with mock.patch.object(Path, "mkdir", mkdir):
            self.assertEqual(command("install", "--root", blocked, "--game", self.game), backend.EXIT_FAIL)
        result = self.sent("result")[-1]
        self.assertEqual((result["ok"], result["kind"]), (0, "access"))
        self.assertIn("Move the launcher to a folder you can write to", result["message"])
        self.assertEqual(list(blocked.iterdir()), [])

    def test_settings_cut_short_or_damaged_never_stop_the_launcher(self):
        self.install()
        self.layout.config.write_text("{", encoding="utf-8")
        self.events.clear()
        backend.status(self.layout, self.log)
        self.assertTrue(self.sent("installed"))
        self.overlay.state.write_text("{", encoding="utf-8")
        self.install()
        self.assertIsNotNone(self.installed())

    def test_a_write_that_fails_keeps_the_earlier_settings(self):
        self.install()
        before = self.layout.config.read_bytes()
        with mock.patch.object(os, "replace", side_effect=PermissionError("in use")), self.assertRaises(OSError):
            backend.save_source(self.layout, self.temp / "other")
        self.assertEqual(self.layout.config.read_bytes(), before)

    def test_changing_the_game_keeps_the_mods_saves(self):
        self.install()
        (self.layout.saves / "SaveData.Nuts").write_bytes(b"mod campaign")
        self.install(SyntheticSetup(self.temp / "Outra cópia").game)
        self.assertEqual((self.layout.saves / "SaveData.Nuts").read_bytes(), b"mod campaign")
        self.play()
        backups = list((self.layout.logs / "save_backups").rglob("SaveData.Nuts"))
        self.assertEqual([path.read_bytes() for path in backups], [b"mod campaign"])


class CommandLineTests(ModCase):
    def test_the_commands_of_the_window(self):
        with mock.patch.object(backend, "install") as install, mock.patch.object(backend, "uninstall") as uninstall:
            self.assertEqual(command("install", "--root", self.root, "--game", self.game, "--reinstall"), 0)
            self.assertTrue(install.call_args.kwargs["explicit"])
            command("install", "--root", self.root, "--game", self.game)
            self.assertFalse(install.call_args.kwargs["explicit"])
            self.assertEqual(command("uninstall", "--root", self.root), 0)
            uninstall.assert_called_once()


if __name__ == "__main__":
    unittest.main()
