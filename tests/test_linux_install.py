"""Installing, preparing the scripts through Proton and what goes wrong on the way, with the launcher's real code on a Linux file system."""
import errno
import io
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

import script_cache_builder as made
from helpers import ROOT, TARGET_SCRIPT
from linux_setup import EVENT, LinuxCase, backend, fast_start, install_profile, linux_processes, proton, wait_until, write

import overlay
import processes
import ue_assets

SCRIPT = f"Nuts/Script/{TARGET_SCRIPT}"
REAL_RUN = fast_start.run_game
# The stand-in for the engine: reads the pak it was given and writes the scripts, as the commandlet does.
COMPILE = f"""
import pathlib, sys
sys.path[:0] = [{str(ROOT / 'tools')!r}, {str(ROOT / 'tests')!r}]
import script_cache_builder as made
stage = pathlib.Path(os.getcwd()).parents[2]
assert os.path.realpath(BASE + '/ItTakesOneStage') == str(stage / 'User'), 'the folder it was told is not the one of the stage'
pathlib.Path(BASE, 'ItTakesTwo', 'SaveData.Nuts').write_bytes(b'hidden run')
made.few_references().__enter__()
data = made.compile_stage(stage)
(stage / 'Nuts/Script/PrecompiledScript.Cache').write_bytes(data)
"""


class InstallCase(LinuxCase):
    def setUp(self):
        super().setUp()
        few = made.few_references()
        few.__enter__()
        self.addCleanup(few.__exit__, None, None, None)
        for target, name, value in ((fast_start, "ROOM", 0), (fast_start, "SETTLED", 1.0), (fast_start, "TIMEOUT", 25.0)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        (self.game / install_profile.EXE).write_bytes(made.program(link_time=1))
        (self.game / overlay.ORIGINAL_CACHE).write_bytes(made.cache(made.scripts_of(self.game)))
        self.fast = self.layout.fast
        self.plan_game(COMPILE)
        self.steam.open()

    def engine(self, *arguments, **options):
        return REAL_RUN(*arguments, **options)

    def state(self):
        return self.fast.status(self.layout.overlay.read())[0]

    def hidden_runs(self):
        return [call for call in self.calls() if "-run=AngelscriptTest" in call["arguments"]]


class PreparationTests(InstallCase):
    def test_the_scripts_are_prepared_through_proton_away_from_every_save(self):
        self.protect()
        self.install()
        self.assertEqual(self.state(), fast_start.READY, self.log_text())
        call, = self.hidden_runs()
        self.assertEqual(call["program"], str(self.layout.user / ".scripts" / install_profile.EXE))
        self.assertEqual(call["arguments"][-1], "-UserDir=C:\\users\\steamuser\\AppData\\Local\\ItTakesOneStage")
        self.assertIn("-NullRHI", call["arguments"])
        self.assertIn("-NoSound", call["arguments"])
        self.assertEqual(call["environment"]["STEAM_COMPAT_DATA_PATH"], str(self.data))
        self.assertEqual((self.layout.saves / "SaveData.Nuts").read_bytes(), b"original campaign", "the hidden run writes in no campaign")
        self.assertFalse(self.fast.stage.exists())
        self.assertEqual(linux_processes.in_prefix(self.data), [])

    def test_the_next_start_uses_them_and_the_saves_are_back(self):
        self.install()
        origin = self.fast.read()["origin"]
        event = f"itp_00002_01_01_Startup_{backend.session.encode(f'mod 0.1.0; scripts: {origin}')}.sav"
        self.plan_game(EVENT + f"(folder / {event!r}).write_bytes(b''); pathlib.Path(BASE, 'ItTakesTwo/SaveData.Nuts').write_bytes(b'mod campaign'); import time; time.sleep(0.4)")
        self.assertEqual(self.play(now=False), 0)
        self.assertNotIn("-as-ignore-precompiled-data", self.calls()[-1]["arguments"])
        self.assertEqual((self.layout.saves / "SaveData.Nuts").read_bytes(), b"mod campaign")
        self.assertIn("prepared scripts: loaded by the engine, confirmed by the mod", self.session_text())
        self.assertTrue(self.fast.read()["confirmed"])

    def test_scripts_the_game_did_not_load_are_dropped(self):
        self.install()
        event = f"itp_00002_01_01_Startup_{backend.session.encode('mod 0.1.0; scripts: source')}.sav"
        self.plan_game(EVENT + f"(folder / {event!r}).write_bytes(b''); import time; time.sleep(0.4)")
        self.play()
        self.assertEqual(self.state(), fast_start.FAILED)
        self.assertIn("prepared scripts dropped: the game loaded other scripts (source)", self.log_text())

    def test_steam_that_is_closed_only_leaves_it_for_the_next_play(self):
        self.steam.close()
        self.install()
        self.assertEqual((self.state(), self.calls(prefix=True)), (fast_start.NONE, []))
        self.assertIn("left for the next PLAY, Steam is not running", self.log_text())
        self.assertEqual(self.refused_play("unprepared", now=False).kind, "unprepared")
        self.steam.open()
        backend.update(self.layout, self.log)
        self.assertEqual(self.state(), fast_start.READY)

    def test_a_hidden_run_that_could_reach_other_folders_is_not_made(self):
        self.install()
        registry = self.data / "pfx/user.reg"
        registry.write_text(registry.read_text(encoding="utf-8").replace('"Local AppData"=str(2):"%USERPROFILE%', '"Local AppData"=str(2):"Z:\\\\other'), encoding="utf-8")
        runs = len(self.hidden_runs())
        self.fast.remove()
        self.install()
        self.assertEqual(len(self.hidden_runs()), runs)
        self.assertIn("would not keep the mod's saves apart", self.log_text())

    def test_a_run_that_fails_hangs_or_is_cancelled_leaves_the_mod_installed(self):
        for plan, text in ((dict(game="sys.exit(5)"), "wrote no scripts (exit code 0x5)"), (dict(game=COMPILE + "import time; time.sleep(60)"), "did not end by itself")):
            with self.subTest(text):
                self.plan_game(**plan)
                self.install(explicit=True)
                self.assertIn(text, self.log_text())
                self.assertEqual(linux_processes.in_prefix(self.data), [])
        self.assertTrue(self.layout.overlay.pak.is_file())
        self.fast.remove()
        self.plan_game("import time; time.sleep(60)")
        with mock.patch.object(fast_start, "TIMEOUT", 1.0):
            self.install(explicit=True)
        self.assertIn("did not finish the scripts within 1 s", self.log_text())
        self.install(explicit=True, cancelled=lambda: bool(linux_processes.programs(self.game / install_profile.EXE, self.data)))
        self.assertIn("cancelled by the user; the mod is installed", self.log_text())
        self.assertEqual(linux_processes.in_prefix(self.data), [])
        self.assertFalse(self.fast.stage.exists())

    def test_scripts_of_the_other_system_are_not_taken(self):
        self.install()
        state = self.layout.overlay.read()
        own = fast_start.identity(state)
        with mock.patch.object(fast_start.sys, "platform", "win32"):
            self.assertNotEqual(fast_start.identity(state), own)


class FileTests(InstallCase):
    """The rules of the installation on a file system with links, permissions and names that tell case."""

    def test_install_reinstall_uninstall_and_install_again(self):
        self.protect()
        self.install()
        first = self.layout.overlay.pak.read_bytes()
        pak = ue_assets.Pak(self.layout.overlay.pak)
        try:
            self.assertIn(b"ItoSolo::ReportPending", pak.read(SCRIPT))
        finally:
            pak.close()
        self.install(explicit=True)
        self.assertEqual(self.layout.overlay.pak.read_bytes(), first)
        write(self.layout.saves / "SaveData.Nuts", "mod campaign")
        backend.uninstall(self.layout, self.log)
        self.assertFalse(self.layout.overlay.pak.exists())
        self.assertEqual((self.layout.saves / "SaveData.Nuts").read_text(), "mod campaign")
        self.install()
        self.assertEqual(self.layout.overlay.pak.read_bytes(), first)

    def test_a_link_among_the_launchers_folders_stops_everything(self):
        outside = self.temp / "outside"
        write(outside / "ItTakesOne_100_P.pak", "somebody's")
        self.layout.overlay.pak.parent.parent.mkdir(parents=True)
        self.layout.overlay.pak.parent.symlink_to(outside, target_is_directory=True)
        self.assertIn("is a link to another place", self.refused(kind="location").message)
        self.assertEqual((outside / "ItTakesOne_100_P.pak").read_text(), "somebody's")

    def test_a_game_reached_through_a_link_is_the_real_one(self):
        link = self.temp / "my games"
        link.symlink_to(self.game.parent, target_is_directory=True)
        self.install(link / "ItTakesTwo")
        self.assertEqual(self.layout.overlay.read()["game"], str(self.game))

    def test_names_in_another_case_are_told_and_not_guessed(self):
        copy = self.temp / "copy"
        shutil.copytree(self.game, copy)
        (copy / "Nuts/Binaries").rename(copy / "Nuts/binaries")
        error = self.refused(copy, kind="incomplete")
        self.assertIn("names in another case", error.message)
        self.assertIn("found binaries instead of Binaries", "\n".join(error.details))

    def test_a_disk_without_room(self):
        with mock.patch.object(backend, "free_space", return_value=1):
            self.refused(kind="space")
        real = os.replace

        def full(source, target, *args, **kwargs):
            if str(target).endswith(".pak"):
                raise OSError(errno.ENOSPC, "No space left on device")
            return real(source, target, *args, **kwargs)
        with mock.patch.object(os, "replace", full):
            self.assertIn("Could not install the mod", self.refused().message)
        self.assertFalse(self.layout.overlay.pak.exists())

    def test_a_folder_that_cannot_be_written_is_told(self):
        with mock.patch.object(backend, "status", side_effect=PermissionError(errno.EACCES, "Permission denied")), \
                mock.patch.object(sys, "stdout", io.TextIOWrapper(io.BytesIO())):
            self.assertEqual(backend.main(["status", "--root", str(self.root)]), 1)
        result = self.sent("result")[-1]
        self.assertEqual((result["kind"], result["message"]), ("access", "The system denied access to a file. Move the launcher to a folder you can write to."))

    def test_room_for_the_first_prefix_is_counted_once(self):
        with mock.patch.object(proton, "PREFIX_SPACE", 0):
            first = backend.needed_space(self.layout, self.game)
        with mock.patch.object(proton, "PREFIX_SPACE", 1000):
            self.assertEqual(backend.needed_space(self.layout, self.game), first + 1000)
            self.install()
            self.assertLess(backend.needed_space(self.layout, self.game), first + 1000)

    def test_a_damaged_pak_and_a_game_that_was_updated(self):
        self.install()
        self.layout.overlay.pak.write_bytes(b"broken")
        self.refused_play("damaged")
        backend.update(self.layout, self.log)
        self.change_original()
        self.assertEqual(self.refused_play("game_changed").kind, "game_changed")

    def test_the_lock_is_held_by_one_and_ends_with_its_process(self):
        with backend.Lock(self.layout):
            self.assertTrue(backend.is_busy(self.layout))
            with self.assertRaises(backend.LauncherError):
                backend.uninstall(self.layout, self.log)
        self.assertFalse(backend.is_busy(self.layout))

    def test_a_pak_in_use_is_seen(self):
        self.install()
        with open(self.layout.overlay.pak, "rb"):
            self.assertEqual(processes.file_users(self.layout.overlay.pak), [], "this process does not count")
            import subprocess
            reader = subprocess.Popen(["/usr/bin/tail", "-f", str(self.layout.overlay.pak)], stdout=subprocess.DEVNULL)
            self.addCleanup(lambda: (reader.kill(), reader.wait()))
            self.assertTrue(wait_until(lambda: processes.file_users(self.layout.overlay.pak) == [reader.pid]))
            with self.assertRaises(backend.LauncherError) as caught:
                backend.uninstall(self.layout, self.log)
            self.assertEqual(caught.exception.kind, "running")

    def test_a_long_folder_is_no_limit_here(self):
        deep = self.temp / ("a long name for a folder " * 4)
        deep.mkdir()
        layout = backend.Layout(deep)
        backend.check_root(layout)
        self.assertEqual(backend.MAX_ROOT, 1000)


class CommandTests(InstallCase):
    def test_the_program_answers_the_window(self):
        profiles = self.temp / "profiles.json"
        profiles.write_text(json.dumps(self.setup.profiles), encoding="utf-8")
        run = subprocess.run([sys.executable, "-I", "-B", str(Path(backend.__file__)), "detect", "--root", str(self.root)], env={**os.environ, "ITO_PROFILES": str(profiles)}, capture_output=True,
                             text=True, timeout=30, stdin=subprocess.DEVNULL)
        lines = [line.split("\t") for line in run.stdout.splitlines()]
        self.assertEqual(run.returncode, 0, run.stderr)
        candidate = next(line for line in lines if line[1] == "candidate")
        self.assertIn(f"path={self.game}", candidate)
        self.assertEqual(lines[-1][1:], ["result", "ok=1"])
        self.assertEqual([path for path in (self.temp).rglob("__pycache__")], [])


if __name__ == "__main__":
    unittest.main()
