"""The launcher's commands on a synthetic Steam and game: what each one may read and write, the installed pak, updates, saves and the
removal of an earlier full copy. The production code runs; only the game itself is synthetic."""
import json
import os
import shutil
import unittest
from pathlib import Path
from unittest import mock

from helpers import PATCHED_TEXT, TARGET_SCRIPT, common, install_profile, prepare_game
from launcher_setup import BINDS, PAK, LauncherCase, backend, write_manifest

import game_versions
import mechanism_catalog
import overlay
import patcher
import ue_assets
import update_game

SCRIPT = f"Nuts/Script/{TARGET_SCRIPT}"
UNCHANGED = "Nuts/Script/Vino/Example/Base.as"


def forbidden(*_args, **_kwargs):
    raise AssertionError("this command must not do that")


class CommandCase(LauncherCase):
    def registry(self):
        return [str(self.library)]

    def run_command(self, name, *args, **kwargs):
        self.events.clear()
        getattr(backend, name)(self.layout, *args, **kwargs)
        return {event: values for event, values in self.events}

    def status(self):
        return self.run_command("status", self.log)

    def tree(self, *skip):
        """Every file of the launcher's folder outside the logs."""
        return {path.relative_to(self.root).as_posix(): path.read_bytes() for path in sorted(self.root.rglob("*"))
                if path.is_file() and path.relative_to(self.root).parts[0] not in ("logs", *skip)}

    def files_in_pak(self):
        pak = ue_assets.Pak(self.layout.overlay.pak)
        try:
            return {rel: pak.read(rel) for rel in pak.files}
        finally:
            pak.close()


class OpeningTests(CommandCase):
    """The first and every later opening: nothing starts by itself."""

    def no_work(self):
        names = [(backend, name) for name in ("install", "update", "detect", "build", "create_profile", "seed_saves", "play")]
        names += [(game_versions, "identify"), (game_versions, "examine"), (game_versions, "structure"), (backend.steam_library, "find_installs"), (backend.steam_library, "read_vdf"),
                  (update_game, "scan"), (mechanism_catalog, "cached_module"), (ue_assets, "Pak"), (overlay.Overlay, "recover"),
                  (overlay.Overlay, "replace"), (backend.subprocess, "Popen"), (prepare_game, "load_manifest")]
        patches = [mock.patch.object(target, name, side_effect=forbidden) for target, name in names]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def opened_paths(self):
        real, seen = open, []

        def record(path, *args, **kwargs):
            seen.append(str(path))
            return real(path, *args, **kwargs)
        return seen, mock.patch("builtins.open", side_effect=record)

    def test_the_first_opening_only_writes_its_log(self):
        self.no_work()
        self.protect()
        events = self.status()
        self.assertEqual(events, {"folders": {"mod": "", "saves": "", "logs": self.layout.logs}, "source": {"path": "", "version": "", "busy": 0, "running": 0}})
        self.assertEqual(self.tree(), {})
        self.assertEqual([path.name for path in self.root.iterdir()], ["logs"])

    def test_a_configured_launcher_opens_without_installing_updating_or_reading_the_game(self):
        self.install()
        (self.setup.mod / "Script/ItTakesOne/ItoNew.as").write_text("// new\n")
        before = self.tree()
        self.no_work()
        self.protect()
        seen, watching = self.opened_paths()
        with watching:
            events = self.status()
        self.assertEqual((events["installed"]["version"], events["installed"]["mod_outdated"]), ("Steam build 26237470", 1))
        self.assertEqual(events["source"]["path"], str(self.game))
        self.assertNotIn("candidate", events)
        self.assertEqual(self.tree(), before)
        self.assertEqual([path for path in seen if path.startswith(str(self.library))], [])

    def test_the_version_of_the_folder_chosen_last_is_named_before_installing(self):
        self.install()
        self.assertEqual(self.status()["source"]["version"], "", "the installation names it")
        backend.uninstall(self.layout, self.log)
        self.assertEqual((self.status()["source"]["path"], self.status()["source"]["version"]), (str(self.game), "Steam build 26237470"))
        (self.game / BINDS).unlink()
        self.assertEqual(self.status()["source"]["version"], "")
        shutil.rmtree(self.game)
        self.assertEqual(self.status()["source"]["version"], "")

    def test_an_interrupted_installation_is_not_touched_by_opening(self):
        work = self.layout.overlay.work
        work.mkdir(parents=True)
        (work / "new.pak").write_bytes(b"half")
        before = self.tree()
        self.status()
        self.assertEqual(self.tree(), before)


class SteamSwitchTests(CommandCase):
    """The Steam copy beside an installation made from another folder."""

    def setUp(self):
        super().setUp()
        self.manual = self.temp / "Manual Copy"
        shutil.copytree(self.game, self.manual)
        (self.manual / SCRIPT).write_bytes((self.manual / SCRIPT).read_bytes() + b"// another copy\r\n")

    def detect(self, registry=None):
        return self.run_command("detect", self.log, None, registry or self.registry)

    def switch(self, **kwargs):
        return backend.use_steam(self.layout, self.game, self.log, **kwargs)

    def installed_from(self):
        return Path(self.layout.overlay.read()["game"])

    def test_detection_keeps_the_installation_and_remembers_what_it_found(self):
        self.install(self.manual)
        before = self.layout.overlay.pak.read_bytes(), self.layout.overlay.state.read_bytes()
        self.protect()
        found = self.detect()["candidate"]
        self.assertEqual((str(found["path"]), found["buildid"], found["in_use"]), (str(self.game), "26237470", 0))
        self.assertEqual((self.layout.overlay.pak.read_bytes(), self.layout.overlay.state.read_bytes()), before)
        with mock.patch.object(backend.steam_library, "find_installs", side_effect=forbidden), mock.patch.object(backend.steam_library, "read_vdf", side_effect=forbidden):
            backend.Layout(self.root)
            events = self.status()
        self.assertEqual((events["steam"]["path"], events["steam"]["buildid"], events["steam"]["in_use"]), (str(self.game), "26237470", 0))
        self.assertEqual(events["source"]["path"], str(self.manual))

    def test_switching_to_steam_and_back(self):
        self.install(self.manual)
        (self.layout.saves / "SaveData.Nuts").write_bytes(b"mod campaign")
        manual_pak = self.files_in_pak()
        self.detect()
        self.protect()
        self.switch()
        self.assertEqual(self.installed_from(), self.game)
        self.assertNotEqual(self.files_in_pak(), manual_pak, "the pak is made again for the other copy")
        self.assertEqual((self.layout.saves / "SaveData.Nuts").read_bytes(), b"mod campaign")
        events = self.status()
        self.assertEqual((events["installed"]["buildid"], events["steam"]["in_use"], events["source"]["path"]), ("26237470", 1, str(self.game)))
        self.assertEqual(self.detect()["candidate"]["in_use"], 1)
        self.install(self.manual)
        self.assertEqual(self.files_in_pak(), manual_pak)
        self.assertEqual(self.status()["steam"]["in_use"], 0)
        self.assertEqual((self.layout.saves / "SaveData.Nuts").read_bytes(), b"mod campaign")

    def test_leaving_a_steam_installation_remembers_it_without_a_detection(self):
        self.install(self.game)
        self.install(self.manual)
        self.assertEqual(backend.known_steam(self.layout), {"path": str(self.game), "buildid": "26237470"})

    def test_a_steam_installation_that_moved_leaves_everything_as_it_was(self):
        self.install(self.manual)
        self.detect()
        before = self.layout.overlay.pak.read_bytes(), self.layout.overlay.state.read_bytes()
        os.rename(self.game, self.temp / "moved")
        with self.assertRaises(backend.LauncherError) as caught:
            self.switch()
        self.assertEqual(caught.exception.kind, "steam_moved")
        self.assertIsNone(backend.known_steam(self.layout))
        self.assertEqual((self.layout.overlay.pak.read_bytes(), self.layout.overlay.state.read_bytes()), before)
        self.assertEqual(backend.load_config(self.layout)["source"], str(self.manual))
        self.assertTrue(self.detect()["candidate"]["problem"])
        self.assertIsNone(backend.known_steam(self.layout))

    def test_a_switch_that_fails_half_way_keeps_the_installation(self):
        self.install(self.manual)
        self.detect()
        before = self.layout.overlay.pak.read_bytes(), self.layout.overlay.state.read_bytes()
        steps = []

        def fault(name):
            steps.append(name)
            raise OSError(5, "disk")
        with self.assertRaises(backend.LauncherError):
            self.switch(fault=fault)
        self.assertTrue(steps)
        self.status()
        self.layout.overlay.recover()
        self.assertEqual((self.layout.overlay.pak.read_bytes(), self.layout.overlay.state.read_bytes()), before)
        self.assertEqual((self.installed_from(), backend.load_config(self.layout)["source"]), (self.manual, str(self.manual)))

    def test_steam_not_found_forgets_the_old_answer(self):
        self.install(self.manual)
        self.detect()
        events = self.detect(lambda: [])
        self.assertNotIn("candidate", events)
        self.assertIsNone(backend.known_steam(self.layout))
        self.assertNotIn("steam", self.status())


class DetectionTests(CommandCase):
    def detect(self, folder=None):
        return self.run_command("detect", self.log, folder, self.registry)

    def test_steam_is_read_without_hashing_scanning_or_writing(self):
        self.protect()
        heavy = [(common, "sha256_of"), (install_profile, "sha256_of"), (install_profile, "detect"), (game_versions, "examine"), (game_versions, "identify"), (update_game, "scan"),
                 (backend, "install"), (backend, "build"), (mechanism_catalog, "cached_module")]
        patches = [mock.patch.object(target, name, side_effect=forbidden) for target, name in heavy]
        for patch in patches:
            patch.start()
        try:
            found = self.detect()["candidate"]
            self.assertEqual((str(found["path"]), found["buildid"], found["version"], found["problem"]), (str(self.game), "26237470", "Steam build 26237470", ""))
        finally:
            for patch in patches:
                patch.stop()
        self.assertEqual(self.tree(), {})

    def test_a_chosen_folder_gives_the_same_answer(self):
        self.protect()
        for folder in (self.game, self.game / "Nuts"):
            found = self.detect(folder)["candidate"]
            self.assertEqual((str(found["path"]), found["buildid"], found["version"], found["problem"]), (str(self.game), "26237470", "Steam build 26237470", ""))

    def test_a_build_nobody_recorded_is_named_and_offered(self):
        write_manifest(self.library, buildid="24799639")
        found = self.detect()["candidate"]
        self.assertEqual((found["version"], found["problem"]), ("Steam build 24799639", ""))

    def test_a_folder_that_is_no_game_is_refused_with_a_reason(self):
        other = self.temp / "photos"
        other.mkdir()
        for folder, kind in ((other, "not_game"), (Path("relative"), "not_game"), (self.root, "location")):
            with self.subTest(folder), self.assertRaises(backend.LauncherError) as caught:
                self.detect(folder)
            self.assertEqual(caught.exception.kind, kind)

    def test_an_unfinished_download_in_steams_books_is_still_offered(self):
        write_manifest(self.library, state="1026")
        self.assertEqual(self.detect()["candidate"]["problem"], "")


class InstallTests(CommandCase):
    def test_the_changed_the_added_and_the_other_scripts_are_installed(self):
        self.protect()
        self.install()
        files = self.files_in_pak()
        self.assertEqual(set(files), {SCRIPT, UNCHANGED, "Nuts/Script/ItTakesOne/ItoLog.as", "Nuts/Script/ItTakesOne/ItoSolo.as", prepare_game.CATALOG_SCRIPT,
                                      prepare_game.CONFIG_SCRIPT, prepare_game.INPUT_CONFIG})
        self.assertEqual(files[SCRIPT], PATCHED_TEXT.encode())
        self.assertEqual(files[UNCHANGED], (self.game / UNCHANGED).read_bytes())
        self.assertEqual(sorted(path.name for path in self.root.iterdir()), ["logs", "user"])
        state = self.layout.overlay.read()
        self.assertEqual((state["profile"], state["game"], state["version"], state["patches"]["applied"]), ("test-profile", str(self.game), "Steam build 26237470", 1))
        self.assertNotIn(UNCHANGED, state["files"])
        self.assertEqual(state["originals"]["files"], 1)
        self.assertEqual(self.layout.overlay.problems(state), [])
        self.assertEqual(backend.load_config(self.layout)["source"], str(self.game))

    def test_no_file_of_the_game_but_its_scripts_is_copied_or_linked(self):
        big = self.game / PAK
        big.write_bytes(os.urandom(3_000_000))
        self.protect()
        with mock.patch.object(os, "link", side_effect=forbidden), mock.patch.object(os, "symlink", side_effect=forbidden), \
                mock.patch.object(prepare_game, "build_tree", side_effect=forbidden), mock.patch.object(update_game, "update", side_effect=forbidden), \
                mock.patch.object(prepare_game, "copy_file", side_effect=forbidden):
            self.install()
        written = {path: path.stat() for path in self.root.rglob("*") if path.is_file()}
        self.assertLess(sum(stat.st_size for stat in written.values()), 200_000)
        self.assertEqual({stat.st_nlink for stat in written.values()}, {1})
        originals = {common.sha256_of(path) for path in self.game.rglob("*") if path.is_file()}
        self.assertEqual([str(path) for path in written if common.sha256_of(path) in originals], [])
        self.assertEqual([path.name for path in written if path.suffix == ".pak"], ["ItTakesOne_100_P.pak"])
        self.assertEqual([rel for rel, data in self.files_in_pak().items() if common.sha256_bytes(data) in originals], [UNCHANGED])

    def test_the_engine_reads_every_script_from_the_pak_and_the_changed_ones_as_changed(self):
        self.install()
        pak, loose = self.files_in_pak(), {path.relative_to(self.game).as_posix(): path.read_bytes() for path in (self.game / "Nuts/Script").rglob("*.as")}
        # What the engine does: a file of a mounted _P pak first, then the loose one.
        seen = {**loose, **pak}
        self.assertEqual(seen[SCRIPT], PATCHED_TEXT.encode())
        self.assertNotEqual(loose[SCRIPT], seen[SCRIPT])
        untouched = [rel for rel in loose if rel != SCRIPT]
        self.assertTrue(untouched)
        self.assertEqual({rel: pak[rel] for rel in untouched}, {rel: loose[rel] for rel in untouched})
        self.assertTrue(self.layout.overlay.pak.stem.endswith("_P"))
        self.assertIn("-as-ignore-precompiled-data", overlay.LAUNCH_ARGUMENTS)

    def test_progress_follows_the_real_work(self):
        with mock.patch.object(backend.Reporter, "__init__", lambda s, *a, _init=backend.Reporter.__init__, **k: (_init(s, *a, **k), setattr(s, "_interval", 0))[0]):
            self.install()
        sent = self.sent("progress")
        stages = list(dict.fromkeys(values["stage"] for values in sent))
        self.assertEqual(stages, ["Installing the mod", "Applying patches", "Reading game levels", "Adding mod files", "Reading game scripts", "Writing the mod", "Checking the installation", "Preparing game scripts", "Finishing installation"])
        for stage in ("Applying patches", "Checking the installation"):
            steps = [values for values in sent if values["stage"] == stage]
            self.assertEqual((steps[0]["done"], steps[-1]["done"]), (0, steps[-1]["total"]))
            self.assertGreater(steps[-1]["total"], 0)
        writing = [values for values in sent if values["stage"] == "Writing the mod"]
        self.assertEqual(writing[-1]["bytes"], self.layout.overlay.pak.stat().st_size)

    def test_reinstalling_repairs_and_keeps_settings_and_saves(self):
        self.install()
        state = self.layout.overlay.read()
        common.write_json(self.layout.overlay.state, {**state, "settings": {**state["settings"], "jump_height": 3}})
        (self.layout.saves / "SaveData.Nuts").write_bytes(b"mod campaign")
        self.layout.overlay.pak.write_bytes(b"damaged")
        self.protect()
        self.assertEqual(self.install()["mode"], "update")
        state = self.layout.overlay.read()
        self.assertEqual(self.layout.overlay.problems(state), [])
        self.assertEqual(state["settings"]["jump_height"], 3)
        self.assertIn('"ItTakesOne.JumpHeight", 3', self.files_in_pak()[prepare_game.CONFIG_SCRIPT].decode())
        self.assertEqual((self.layout.saves / "SaveData.Nuts").read_bytes(), b"mod campaign")

    def test_installing_again_without_changes_writes_no_pak(self):
        self.install()
        before = self.layout.overlay.pak.stat()
        self.assertEqual(self.install()["mode"], "unchanged")
        after = self.layout.overlay.pak.stat()
        self.assertEqual((after.st_mtime_ns, after.st_ino), (before.st_mtime_ns, before.st_ino))
        self.assertFalse(self.layout.overlay.work.exists())

    def test_the_debug_hud_is_off_for_players_and_on_for_development(self):
        self.assertEqual(self.setup.profiles["defaults"]["settings"].get("debug_hud", 1), 1)
        self.install()
        self.assertEqual(self.layout.overlay.read()["settings"]["debug_hud"], 0)
        self.assertIn('"ItTakesOne.DebugHud", 0', self.files_in_pak()[prepare_game.CONFIG_SCRIPT].decode())

    def test_saves_start_from_a_copy_once(self):
        self.protect()
        self.install()
        self.assertEqual((self.layout.saves / "SaveData.Nuts").read_bytes(), b"original campaign")
        self.assertTrue((self.layout.saves / "Saved/Config/GameUserSettings.ini").is_file())
        self.assertFalse((self.layout.saves / "steam_autocloud.vdf").exists())
        (self.layout.saves / "SaveData.Nuts").write_bytes(b"further")
        self.install()
        self.assertEqual((self.layout.saves / "SaveData.Nuts").read_bytes(), b"further")

    def test_a_copy_of_the_saves_that_was_cut_short_is_repeated(self):
        real, copied = shutil.copyfile, []

        def fail_on_the_second(source, target, **kwargs):
            copied.append(source)
            if len(copied) == 2:
                raise OSError("disk full")
            return real(source, target, **kwargs)
        with mock.patch.object(backend.shutil, "copyfile", side_effect=fail_on_the_second), self.assertRaises(backend.LauncherError):
            self.install()
        self.assertEqual(list(self.layout.saves.glob("*.Nuts")), [])
        self.assertIsNone(self.layout.overlay.read())
        self.install()
        self.assertEqual(len(list(self.layout.saves.glob("*.Nuts"))), 2)

    def test_a_copy_of_the_settings_that_was_cut_short_is_repeated(self):
        (self.saves / "Saved/Config/Input.ini").write_bytes(b"keys")
        real, copied = shutil.copyfile, []

        def fail_on_the_second(source, target, **kwargs):
            if Path(source).suffix == ".ini":
                copied.append(source)
                if len(copied) == 2:
                    raise OSError("disk full")
            return real(source, target, **kwargs)
        with mock.patch.object(backend.shutil, "copyfile", side_effect=fail_on_the_second), self.assertRaises(backend.LauncherError):
            self.install()
        self.assertFalse((self.layout.saves / "Saved/Config").exists())
        self.install()
        self.assertFalse((self.layout.saves / "Saved/Config.copy").exists())
        self.assertEqual(sorted(path.name for path in (self.layout.saves / "Saved/Config").iterdir()), ["GameUserSettings.ini", "Input.ini"])

    def test_no_original_save(self):
        with mock.patch.object(backend, "real_saves", lambda: self.temp / "none"):
            self.install()
        self.assertEqual(list(self.layout.saves.glob("*.Nuts")), [])

    def test_the_space_needed_is_the_mods_and_not_the_games(self):
        with open(self.game / PAK, "r+b") as handle:
            handle.truncate(400 * backend.MIB)
        needed = backend.needed_space(self.layout, self.game)
        self.assertLess(needed, backend.SPACE_MARGIN + backend.MIB)
        with mock.patch.object(overlay, "catalog", return_value="// none"):
            self.install()
        self.assertLess(2 * self.layout.overlay.pak.stat().st_size, needed)

    def test_an_incompatible_version_is_refused_and_the_installation_kept(self):
        self.install()
        before = self.tree()
        (self.game / SCRIPT).write_bytes(b"class AOther\r\n{\r\n}\r\n")
        self.protect()
        self.refused(kind="unknown")
        self.assertTrue((self.layout.logs / "game_version_001.log").is_file())
        self.assertEqual(self.tree(), before)

    def test_logs_are_numbered_and_private(self):
        self.install(self.game / "Nuts")
        second = backend.reserve_log(self.layout.logs, "launcher")
        self.assertEqual((self.log.path.name, second.name), ("launcher_001.log", "launcher_002.log"))
        second.unlink()
        self.assertEqual(backend.reserve_log(self.layout.logs, "launcher").name, "launcher_003.log")
        text = self.log_text()
        for part in ("version: Steam build 26237470, profile test-profile", "Binds.Cache sha256", "patches: 1 total, 1 applied", "stage: Applying patches", "installation complete", "bytes needed",
                     "identified ", "installed in "):
            self.assertIn(part, text)
        self.assertNotIn("7656119", text)
        self.log.write(r"C:\Users\Somebody\Games owner 76561190000000001")
        self.assertNotIn("Somebody", self.log_text())
        self.assertNotIn("7656119", self.log_text())

    def test_the_state_and_the_config_hold_no_account(self):
        self.install()
        for path in (self.layout.overlay.state, self.layout.config):
            self.assertNotIn("7656119", path.read_text(encoding="utf-8"))
            json.loads(path.read_text(encoding="utf-8"))


class UpdateTests(CommandCase):
    def test_newer_mod_files_replace_the_pak(self):
        self.install()
        (self.setup.mod / "Script/ItTakesOne/ItoNew.as").write_text("// new\n")
        (self.setup.mod / "Script/ItTakesOne/ItoSolo.as").write_text("// other\n")
        self.assertEqual(self.status()["installed"]["mod_outdated"], 1)
        self.protect()
        summary = backend.update(self.layout, self.log)
        self.assertEqual((summary["mode"], summary["added"], summary["updated"], summary["removed"]), ("update", 1, 2, 0), "ItoSolo.as and the identity in ItoBuildConfig.as")
        self.assertEqual(self.files_in_pak()["Nuts/Script/ItTakesOne/ItoNew.as"], b"// new\r\n")
        self.assertEqual(self.status()["installed"]["mod_outdated"], 0)

    def test_a_file_the_mod_no_longer_has_leaves_the_pak(self):
        extra = self.setup.mod / "Script/ItTakesOne/ItoGone.as"
        extra.write_text("// soon gone\n")
        self.install()
        extra.unlink()
        self.assertEqual(backend.update(self.layout, self.log)["removed"], 1)
        self.assertNotIn("Nuts/Script/ItTakesOne/ItoGone.as", self.files_in_pak())

    def test_a_game_that_moved_is_left_to_the_player(self):
        self.install()
        before = self.tree()
        self.game.rename(self.game.with_name("moved"))
        for name in ("update", "play"):
            with self.subTest(name), self.assertRaises(backend.LauncherError) as caught:
                getattr(backend, name)(self.layout, self.log)
            self.assertEqual(caught.exception.kind, "missing_game")
        after = self.tree()
        after.pop("user/launcher.lock"), before.pop("user/launcher.lock")
        self.assertEqual(after, before)

    def test_a_game_update_is_noticed_and_brought_in(self):
        self.install()
        self.change_original()
        with self.assertRaises(backend.LauncherError) as caught:
            backend.play(self.layout, self.log)
        self.assertEqual((caught.exception.kind, caught.exception.details), ("game_changed", [f"changed: {PAK}"]))
        backend.update(self.layout, self.log)
        state = self.layout.overlay.read()
        self.assertEqual(overlay.original_changes(state, overlay.tracked(self.game)), [])

    def test_only_the_files_the_mod_depends_on_count(self):
        self.install()
        state = self.layout.overlay.read()
        self.assertEqual(set(state["tracked"]), {BINDS, PAK, SCRIPT, overlay.ORIGINAL_CACHE})
        for rel in ("readme.txt", "Nuts/Script/Vino/Example/Extra.as", install_profile.EXE, "Nuts/Binaries/Win64/other.dll"):
            (self.game / rel).write_bytes(b"MZ changed by an update or by somebody")
        self.assertEqual(overlay.original_changes(state, overlay.tracked(self.game)), [])
        (self.game / "Nuts/Content/Paks/more_P.pak").write_bytes(b"new")
        self.assertEqual(overlay.original_changes(state, overlay.tracked(self.game)), ["new: Nuts/Content/Paks/more_P.pak"])

    def test_an_update_of_any_script_is_noticed_by_the_precompiled_ones(self):
        self.install()
        (self.game / UNCHANGED).write_bytes(b"class UBase\r\n{\r\n\tint Newer;\r\n}\r\n")
        self.change_original(overlay.ORIGINAL_CACHE, b"made from the newer scripts")
        self.assertEqual(overlay.original_changes(self.layout.overlay.read(), overlay.tracked(self.game)), [f"changed: {overlay.ORIGINAL_CACHE}"])
        backend.update(self.layout, self.log)
        self.assertIn(b"Newer", self.files_in_pak()[UNCHANGED])

    def test_an_update_of_the_mod_reads_no_unchanged_script_again(self):
        self.install()
        self.events.clear()
        (self.setup.mod / "Script/ItTakesOne/ItoNew.as").write_text("// new\n")
        backend.update(self.layout, self.log)
        self.assertNotIn("Reading game scripts", {values["stage"] for values in self.sent("progress")})
        self.assertEqual(self.files_in_pak()[UNCHANGED], (self.game / UNCHANGED).read_bytes())

    def test_a_script_the_mod_no_longer_patches_comes_from_the_game_again(self):
        self.install()
        manifest = self.setup.mod / "manifest.json"
        common.write_json(manifest, {**common.read_json(manifest), "patches": []})
        backend.update(self.layout, self.log)
        self.assertEqual(self.files_in_pak()[SCRIPT], (self.game / SCRIPT).read_bytes())

    def test_nothing_to_update_without_an_installation(self):
        with self.assertRaises(backend.LauncherError) as caught:
            backend.update(self.layout, self.log)
        self.assertEqual(caught.exception.kind, "not_installed")


class CatalogTests(CommandCase):
    """The mechanism catalog is made with the project; an installation of the validated build opens no pak."""

    def ship(self, *games):
        with mock.patch.object(mechanism_catalog, "cached_module", return_value='// shipped\nreturn "0123456789abcdef";'):
            return overlay.export_catalog([self.game, *games], lambda _line: None)

    def test_the_shipped_catalog_is_used_and_no_pak_is_opened(self):
        self.ship()
        with mock.patch.object(mechanism_catalog, "cached_module", side_effect=forbidden):
            self.install()
        self.assertEqual(self.files_in_pak()[prepare_game.CATALOG_SCRIPT], b'// shipped\r\nreturn "0123456789abcdef";')
        self.assertFalse(self.layout.catalog.exists())
        self.assertNotIn("Reading game levels", {values["stage"] for values in self.sent("progress")})

    def test_other_levels_or_an_older_generator_are_read_again(self):
        def shipped():
            return overlay.prebuilt_catalog(game_versions.pak_key(self.game))
        path = self.ship()
        self.assertIsNotNone(shipped())
        (self.game / install_profile.EXE).write_bytes(b"MZ another executable")
        self.assertIsNotNone(shipped())
        self.change_original()
        self.assertIsNone(shipped())
        self.ship()
        data = common.read_json(path)
        common.write_json(path, {**data, "generator": "older"})
        self.assertIsNone(shipped())
        self.install()
        self.assertTrue(self.layout.catalog.is_file())

    def test_versions_with_other_rows_never_share_a_catalog(self):
        with mock.patch.object(mechanism_catalog, "cached_module", side_effect=["// one", "// two"]), self.assertRaises(prepare_game.PrepareError):
            overlay.export_catalog([self.game, self.game], lambda _line: None)


class ShippedCatalogTests(unittest.TestCase):
    def test_every_known_version_has_a_current_catalog(self):
        data = common.read_json(overlay.catalog_file())
        self.assertEqual(data["generator"], overlay.catalog_generator(), "tools/overlay.py --export-catalog <game> <game>... makes it again")
        self.assertEqual(sorted(data["content"]), sorted(profile["id"] for profile in common.load_profiles()["profiles"]))
        text = "\n".join(data["module"])
        self.assertIn("namespace ItoMechanismCatalog", text)
        patcher.encode_script(text, "\r\n")
        self.assertNotRegex(text, r"[A-Z]:\\")


class MigrationTests(CommandCase):
    """What an earlier launcher left behind never blocks an installation, and the player deletes nothing."""

    def make_old(self, **fields):
        self.install()
        state = self.layout.overlay.read()
        everything = {path.relative_to(self.game).as_posix(): [path.stat().st_size, path.stat().st_mtime_ns] for path in self.game.rglob("*") if path.is_file()}
        for key in ("tracked", "known", "patches", "rules", "log", "sources", "originals", "engine"):
            del state[key]
        del state["pak"]["time"]
        common.write_json(self.layout.overlay.state, {**state, "status": "READY FOR ENGINE VALIDATION", "integrity": "Not verified", "start": "ea-app", "original": everything, **fields})
        common.write_json(self.layout.user / "versions.json", {"schema": 4, "entries": {str(self.game): {"status": "NOT SUPPORTED", "installable": False}}})
        (self.layout.saves / "SaveData.Nuts").write_bytes(b"mod campaign")

    def play(self):
        with mock.patch.object(backend.session, "run", return_value=backend.session.Outcome(0, backend.session.UNPROVEN)) as run:
            self.assertEqual(backend.play(self.layout, self.log), 0)
        run.assert_called_once()

    def test_an_old_installation_opens_and_plays(self):
        self.make_old()
        events = self.status()
        self.assertEqual((events["installed"]["version"], events["installed"]["mod_outdated"]), ("Steam build 26237470", 0))
        self.assertEqual(set(events["installed"]), {"mod", "version", "buildid", "mod_outdated"})
        with self.assertRaises(backend.LauncherError) as caught:
            backend.play(self.layout, self.log)
        self.assertEqual(caught.exception.kind, "unprepared", "the window answers this with an update")
        backend.update(self.layout, self.log)
        self.assertIn("engine", self.layout.overlay.read())
        (self.game / install_profile.EXE).write_bytes(b"MZ another executable")
        self.play()
        self.assertEqual((self.layout.saves / "SaveData.Nuts").read_bytes(), b"mod campaign")

    def test_an_old_refusal_is_not_remembered(self):
        self.make_old()
        self.install()
        state = self.layout.overlay.read()
        self.assertEqual(set(state) & {"status", "integrity", "start", "original"}, set())
        self.assertIn("tracked", state)
        self.play()
        self.assertEqual((self.layout.saves / "SaveData.Nuts").read_bytes(), b"mod campaign")

    def test_a_game_update_after_an_old_installation_is_noticed(self):
        self.make_old()
        self.change_original()
        with self.assertRaises(backend.LauncherError) as caught:
            backend.play(self.layout, self.log)
        self.assertEqual(caught.exception.kind, "game_changed")
        backend.update(self.layout, self.log)
        self.play()

    def use_earlier_pak_name(self):
        self.install()
        os.replace(self.layout.overlay.pak, self.layout.overlay.legacy_pak)

    def paks(self):
        return {path.name: path.read_bytes() for path in self.layout.overlay.pak.parent.iterdir()}

    def test_a_pak_under_the_earlier_name_is_replaced(self):
        self.use_earlier_pak_name()
        with self.assertRaises(backend.LauncherError) as caught:
            backend.play(self.layout, self.log)
        self.assertEqual(caught.exception.kind, "damaged", "the window repairs this by itself")
        backend.update(self.layout, self.log)
        self.assertEqual(list(self.paks()), [overlay.PAK_NAME])
        self.play()

    def test_a_cut_short_replacement_of_the_earlier_pak_loses_nothing(self):
        for step in ("written", "old pak kept", "old state kept", "new pak in place"):
            with self.subTest(step):
                self.use_earlier_pak_name()
                before = list(self.paks().values())

                def fault(name):
                    if name == step:
                        raise RuntimeError(step)
                with self.assertRaises(RuntimeError):
                    self.install(fault=fault)
                self.assertEqual(list(self.paks().values()), before)
                self.install()
                self.assertEqual(list(self.paks()), [overlay.PAK_NAME])



if __name__ == "__main__":
    unittest.main()
