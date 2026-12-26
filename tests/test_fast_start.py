"""Scripts prepared once for every later start: made by installing or by PLAY, used again, made anew only when something they depend on
changed, and what happens when they cannot be made. The game is a stand-in that compiles the scripts of the pak it was given; no real one
is started."""
import os
import re
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

import script_cache_builder as made
from helpers import ROOT, TARGET_SCRIPT, common, install_profile, prepare_game
from launcher_setup import LauncherCase, backend, captured_output

import fast_start
import overlay
import processes
import progress
import script_cache
import session
import ue_assets

ORIGINAL_CACHE = overlay.ORIGINAL_CACHE
SCRIPT = f"Nuts/Script/{TARGET_SCRIPT}"
IGNORE = overlay.LAUNCH_ARGUMENTS[0]


class FastStartCase(LauncherCase):
    def setUp(self):
        super().setUp()
        few = made.few_references()
        few.__enter__()
        self.addCleanup(few.__exit__, None, None, None)
        room = mock.patch.object(fast_start, "ROOM", 0)
        room.start()
        self.addCleanup(room.stop)
        self.make_version(self.game)
        self.fast = self.layout.fast
        self.runs, self.compile = 0, lambda stage, _environment, _log: made.compile_stage(stage)

    def engine(self, stage, environment, log):
        self.runs += 1
        return self.compile(stage, environment, log)

    @staticmethod
    def make_version(game, link_time=1):
        (game / install_profile.EXE).write_bytes(made.program(link_time=link_time))
        (game / ORIGINAL_CACHE).write_bytes(made.cache(made.scripts_of(game)))

    def another_version(self, name="Another Version", link_time=9):
        other = self.temp / name
        shutil.copytree(self.game, other)
        self.make_version(other, link_time=link_time)
        return other

    def state(self):
        return self.fast.status(self.layout.overlay.read())[0]

    def start(self, scripts=None, events=1, code=0, seconds=30.0, reports=0, now=False):
        """One start of the game with the arguments it got. By default the mod reports the scripts that the arguments make the engine load."""
        def run(args):
            loaded = "source" if IGNORE in args.arguments else self.fast.read()["origin"]
            self.arguments = args.arguments
            return session.Outcome(code, session.MOD_CONFIRMED if events else session.CRASHED if reports else session.ENGINE_CONFIRMED, seconds=seconds,
                                   events=events, scripts=(loaded if scripts is None else scripts) if events else "", crash_reports=reports)
        with mock.patch.object(backend.session, "run", side_effect=run):
            backend.play(self.layout, self.log, now=now)

    def play(self, **kwargs):
        """A press of PLAY as the launcher's window answers it: one update when the backend asks for it, then the start."""
        try:
            self.start(**kwargs)
        except backend.LauncherError as error:
            if error.kind not in ("unprepared", "damaged", "game_changed"):
                raise
            backend.update(self.layout, self.log)
            self.start(now=True, **kwargs)
        return self.arguments

    def is_fast(self, **kwargs):
        return IGNORE not in self.play(**kwargs)

    def mod_changes(self, name="ItoNew.as", content="// new\n"):
        (self.setup.mod / "Script/ItTakesOne" / name).write_text(content)

    def session_text(self, number):
        return (self.layout.logs / f"it_takes_one_{number:03d}.log").read_text(encoding="utf-8")


class InstallTests(FastStartCase):
    def test_the_first_installation_prepares_them_and_leaves_nothing_else(self):
        self.protect()
        with mock.patch.object(backend.Reporter, "__init__", lambda s, *a, _init=backend.Reporter.__init__, **k: (_init(s, *a, **k), setattr(s, "_interval", 0))[0]):
            self.install()
        self.assertEqual((self.state(), self.runs), (fast_start.READY, 1))
        stages = list(dict.fromkeys(values["stage"] for values in self.sent("progress")))
        self.assertEqual([stage for stage in stages if stage in ("Installing the mod", "Applying patches", "Preparing game scripts", "Optimizing game startup", "Finishing installation")],
                         ["Installing the mod", "Applying patches", "Preparing game scripts", "Optimizing game startup", "Finishing installation"])
        self.assertEqual(len(self.sent("optimizing")), 1)
        self.assertEqual({path.name for path in self.fast.pak.parent.iterdir()}, {overlay.PAK_NAME, fast_start.PAK_NAME})
        self.assertFalse(self.fast.stage.exists())
        self.assertEqual([path.name for path in self.fast.folder.iterdir()], ["state.json"])
        pak = ue_assets.Pak(self.fast.pak)
        try:
            self.assertEqual(list(pak.files), [fast_start.CACHE_PATH])
            data = pak.read(fast_start.CACHE_PATH)
        finally:
            pak.close()
        state = self.fast.read()
        self.assertIn(state["origin"].encode(), data)
        finished = script_cache.parse(data)
        self.assertIn("ItTakesOne.ItoLog", finished.modules)
        self.assertNotEqual(finished.modules[script_cache.module_name(SCRIPT)], script_cache.parse((self.game / ORIGINAL_CACHE).read_bytes()).modules[script_cache.module_name(SCRIPT)])
        self.assertEqual(set(state["timings"]), {"game's own scripts read", "folder made", "scripts generated by the game", "scripts completed", "scripts checked", "scripts stored"})
        for part in ("to be made, no scripts were prepared", "scripts generated by the game: ", "prepared scripts: made in "):
            self.assertIn(part, self.log_text())
        self.assertTrue(self.is_fast())
        self.assertEqual(self.runs, 1)

    def test_the_hidden_run_uses_a_folder_and_a_profile_of_its_own(self):
        for name in ("Nuts/Binaries/Win64/Tool.exe", "Engine/Binaries/Win64/CrashReportClient.exe", "Nuts/start.bat"):
            (self.game / name).parent.mkdir(parents=True, exist_ok=True)
            (self.game / name).write_bytes(b"MZ something else")
        (self.game / "Nuts/Binaries/Win64/needed.dll").write_bytes(b"MZ library")
        seen = {}

        def look(stage, environment, _log):
            seen.update(names={path.relative_to(stage).as_posix() for path in stage.rglob("*") if path.is_file() and not path.is_relative_to(stage / overlay.PAK_FOLDER)},
                        linked=common.is_link(stage / overlay.PAK_FOLDER), environment=environment.environment, stage=stage)
            return made.compile_stage(stage)
        self.compile = look
        self.install()
        self.assertTrue(seen["linked"])
        for name in ("USERPROFILE", "LOCALAPPDATA", "APPDATA") if sys.platform == "win32" else ():
            self.assertTrue(seen["environment"][name].startswith(str(seen["stage"] / "Home")), name)
        for name in ("Nuts/Binaries/Win64/steam_appid.txt", "Nuts/Binaries/Win64/needed.dll", install_profile.BINDS, f"User/Saved/Paks/{overlay.PAK_NAME}"):
            self.assertIn(name, seen["names"])
        self.assertNotIn(ORIGINAL_CACHE, seen["names"], "the original scripts cannot be taken for generated ones")
        self.assertEqual([name for name in seen["names"] if name.endswith((".as", ".bat"))], [])
        self.assertEqual([name for name in seen["names"] if name.endswith(".exe")], [install_profile.EXE], "no other program of the folder comes along")

    @unittest.skipUnless(sys.platform == "win32", "test_linux_install.py has the one of Proton")
    def test_a_hidden_run_that_could_reach_the_players_folders_is_not_made(self):
        with mock.patch.object(backend, "saves_are_isolated", return_value=False):
            self.install()
        self.assertEqual((self.runs, self.state()), (0, fast_start.FAILED))

    def test_looking_for_a_game_opening_the_launcher_and_removing_the_mod_never_run_the_game(self):
        backend.detect(self.layout, self.log, self.game)
        backend.status(self.layout, self.log)
        self.assertEqual(self.runs, 0)
        self.install()
        backend.status(self.layout, self.log)
        backend.detect(self.layout, self.log, self.game)
        backend.uninstall(self.layout, self.log)
        self.assertEqual(self.runs, 1)

    def test_without_room_the_mod_works_and_they_are_made_when_there_is_some(self):
        with mock.patch.object(fast_start, "ROOM", 1 << 60):
            self.install()
            self.assertEqual((self.runs, self.state(), self.fast.stage.exists()), (0, fast_start.NO_SPACE, False))
            self.assertFalse(self.is_fast())
            self.assertFalse(self.is_fast())
            self.assertNotIn("to be made, not enough", self.log_text())
        self.assertIn("compiled by the game at this start, not enough free space", self.session_text(1))
        state = self.fast.read()
        common.write_json(self.fast.state, {**state, "needed": 1})
        self.assertTrue(self.is_fast())

    def test_a_version_whose_program_cannot_be_read_keeps_compiling(self):
        (self.game / install_profile.EXE).write_bytes(made.program(kinds=()))
        self.install()
        self.assertEqual((self.runs, self.state()), (0, fast_start.UNSUPPORTED))
        self.start()
        self.assertIn(IGNORE, self.arguments)
        self.install(explicit=True)
        self.assertEqual((self.runs, self.state()), (0, fast_start.UNSUPPORTED), "the same version gives the same answer")

    def test_a_result_that_is_not_the_mods_is_refused_and_not_made_at_every_play(self):
        original = (self.game / ORIGINAL_CACHE).read_bytes()

        def without(part):
            return lambda stage, _environment, _log: made.compile_stage(stage, change=lambda scripts: {name: text for name, text in scripts.items() if part not in name})

        def fails(*_args):
            raise MemoryError("no memory")
        wrong = {"the original scripts": lambda *_: original, "without the mod": without("ItTakesOne"),
                 "of another preparation": lambda stage, _environment, _log: made.compile_stage(stage, change=lambda scripts: {k: v.replace("prepared ", "older ") for k, v in scripts.items()}),
                 "cut short": lambda stage, _environment, _log: made.compile_stage(stage)[:-9], "nothing": lambda *_: b"", "an error nobody expects": fails}
        for name, compiler in wrong.items():
            with self.subTest(name):
                self.compile, self.runs = compiler, 0
                self.install(explicit=True)
                self.assertEqual((self.state(), self.fast.pak.exists(), self.fast.stage.exists(), self.runs), (fast_start.FAILED, False, False, 1))
                for _ in range(2):
                    self.start()  # without an update in between
                    self.assertIn(IGNORE, self.arguments)
                self.install()
                self.assertEqual(self.runs, 1, "nothing changed, so it is not tried again")
        self.compile = lambda stage, _environment, _log: made.compile_stage(stage)
        self.install(explicit=True)
        self.assertTrue(self.is_fast(), "a reinstallation tries again")

    def test_cancelling_leaves_a_mod_that_is_installed(self):
        def cancel(*_args):
            raise progress.Cancelled()
        good, self.compile = self.compile, cancel
        self.assertEqual(self.install()["mode"], "full")
        self.assertEqual((self.state(), self.fast.stage.exists(), self.fast.state.exists()), (fast_start.NONE, False, False))
        self.assertEqual(self.layout.overlay.problems(self.layout.overlay.read()), [])
        self.assertIn("cancelled by the user; the mod is installed", self.log_text())
        self.compile = good
        self.assertTrue(self.is_fast(), "the next PLAY prepares them")
        self.assertEqual(self.runs, 2)

    def test_the_window_can_cancel_while_the_game_compiles(self):
        def compile_until_cancelled(*_args):
            cancelled.append(True)
            progress.current.check()
            raise AssertionError("not cancelled")
        cancelled, self.compile = [], compile_until_cancelled
        self.install(cancelled=lambda: bool(cancelled))
        self.assertEqual((self.state(), self.fast.stage.exists()), (fast_start.NONE, False))

    def killed(self):
        """What the end of the launcher's process leaves behind."""
        self.fast.clean()
        self.compile = mock.Mock(side_effect=KeyboardInterrupt())
        with mock.patch.object(self.fast, "clean", return_value=""), self.assertRaises(KeyboardInterrupt):
            self.install()
        self.compile = lambda stage, _environment, _log: made.compile_stage(stage)

    def test_a_preparation_that_was_killed_is_cleaned_and_made_by_the_next_play(self):
        self.protect()
        self.killed()
        self.assertTrue((self.fast.stage / overlay.PAK_FOLDER).is_dir())
        self.assertEqual(self.state(), fast_start.STARTED)
        self.assertTrue(self.is_fast())
        self.assertFalse(self.fast.stage.exists())
        self.assertTrue((self.game / overlay.PAK_FOLDER).is_dir(), "the link went, not the paks behind it")

    def test_a_preparation_that_never_ends_well_is_given_up(self):
        self.killed()
        self.killed()
        self.assertEqual((self.runs, self.state()), (2, fast_start.STARTED))
        self.start()
        self.assertIn(IGNORE, self.arguments)
        self.assertEqual(self.runs, 2, "no loop")
        self.install(explicit=True)
        self.assertTrue(self.is_fast())

    @unittest.skipUnless(sys.platform == "win32", "Linux removes files that are open")
    def test_temporary_files_in_use_stop_no_other_command(self):
        self.install()
        self.fast.stage.mkdir()
        (self.fast.stage / fast_start.STAGE_MARKER).write_text("x")
        with open(self.fast.stage / "held.tmp", "wb"):
            self.assertTrue(self.is_fast())
            backend.uninstall(self.layout, self.log)
        self.assertTrue(self.fast.stage.is_dir())
        self.install()
        self.assertFalse(self.fast.stage.exists())

    def test_a_folder_that_is_not_the_launchers_is_left_alone(self):
        self.layout.user.mkdir(exist_ok=True)
        self.fast.stage.mkdir()
        (self.fast.stage / "mine.txt").write_text("keep")
        self.install()
        self.assertEqual((self.state(), (self.fast.stage / "mine.txt").read_text()), (fast_start.FAILED, "keep"))
        self.start()


class EarlierInstallationTests(FastStartCase):
    """The mod was installed by a launcher that prepared nothing."""

    def setUp(self):
        super().setUp()
        with mock.patch.object(backend, "optimize_start"):
            self.install()
        state = self.layout.overlay.read()
        for key in ("engine", "originals"):
            del state[key]
        common.write_json(self.layout.overlay.state, state)
        (self.layout.saves / "SaveData.Nuts").write_bytes(b"mod campaign")

    def test_the_first_play_prepares_them_and_the_second_does_not(self):
        with self.assertRaises(backend.LauncherError) as caught:
            self.start()
        self.assertEqual((caught.exception.kind, self.runs, list(self.layout.logs.glob("it_takes_one_*"))), ("unprepared", 0, []))
        self.assertTrue(self.is_fast())
        self.assertEqual(self.runs, 1)
        prepared = self.fast.pak.stat()
        self.layout = backend.Layout(self.root)
        self.start()
        self.assertNotIn(IGNORE, self.arguments)
        after = self.fast.pak.stat()
        self.assertEqual((self.runs, after.st_mtime_ns, after.st_ino), (1, prepared.st_mtime_ns, prepared.st_ino))
        self.assertEqual((self.layout.saves / "SaveData.Nuts").read_bytes(), b"mod campaign")

    def test_opening_the_launcher_prepares_nothing(self):
        for _ in range(2):
            backend.status(self.layout, self.log)
        self.assertEqual((self.runs, self.sent("scripts"), self.sent("optimizing")), (0, [], []))

    def test_a_running_game_is_left_alone(self):
        with mock.patch.object(backend.processes, "running_under", return_value=[77]):
            backend.update(self.layout, self.log)
        self.assertEqual((self.runs, self.state()), (0, fast_start.NONE))


class ReuseTests(FastStartCase):
    def setUp(self):
        super().setUp()
        self.install()

    def test_play_opens_neither_the_prepared_scripts_nor_a_script_of_the_game(self):
        real, seen = open, []
        with mock.patch("builtins.open", side_effect=lambda path, *a, **k: (seen.append(str(path)), real(path, *a, **k))[1]), \
                mock.patch.object(fast_start, "sha256_of", side_effect=AssertionError("read again")):
            self.start()
        self.assertNotIn(IGNORE, self.arguments)
        self.assertEqual([path for path in seen if path.endswith((".as", ".Cache")) and Path(path).name != "Binds.Cache" or path == str(self.fast.pak)], [])

    def test_the_session_log_says_what_a_start_does_with_them(self):
        self.play()
        self.play()
        first, second = self.session_text(1), self.session_text(2)
        for text in (f"[session] game scripts: {self.fast.read()['origin']}", "prepared scripts: found, made ", "prepared scripts: compatible", "used for the first time",
                     "one-time cost, mod pak: ", "one-time cost, prepared scripts: ", "scripts generated by the game "):
            self.assertIn(text, first)
        self.assertIn("used again, the engine confirmed them before", second)
        self.fast.pak.unlink()
        self.start(now=True)
        third = self.session_text(3)
        self.assertIn("[session] game scripts: compiled by the game at this start, the prepared scripts are missing", third)
        self.assertIn("prepared scripts: rejected, the prepared scripts are missing", third)
        self.assertIn("conventional compilation is used", third)

    def test_the_window_is_told_what_kind_of_start_it_is(self):
        self.play()
        self.fast.pak.unlink()
        self.start(now=True)
        self.assertEqual([values["ready"] for values in self.sent("scripts")], [1, 0])

    def test_a_restarted_launcher_and_a_repeated_installation_keep_them(self):
        self.layout = backend.Layout(self.root)
        self.install()
        self.assertTrue(self.is_fast())
        self.install(explicit=True)
        self.assertTrue(self.is_fast(), "the same content gives the same scripts")
        self.assertEqual(self.runs, 1)

    def test_what_is_not_compiled_does_not_count(self):
        (self.setup.mod / "readme.txt").write_text("a document of the mod")
        for path in (self.game / "Nuts/Script").rglob("*"):
            os.utime(path, (1_700_000_000, 1_700_000_000))
        os.utime(self.fast.pak, (1_700_000_000, 1_700_000_000))
        (self.layout.saves / "Settings.Nuts").write_bytes(b"changed in the Mod Menu")
        common.write_json(self.layout.config, {**backend.load_config(self.layout), "window": 1})
        backend.update(self.layout, self.log)
        self.assertTrue(self.is_fast())
        self.assertEqual(self.runs, 1)

    def test_changes_that_matter_make_them_anew(self):
        def script_of_the_mod():
            self.mod_changes()

        def setting_in_the_scripts():
            state = self.layout.overlay.read()
            common.write_json(self.layout.overlay.state, {**state, "settings": {**state["settings"], "jump_height": 3}, "mod": "older"})

        def dependency():
            (self.game / "Nuts/Script/Vino/Example/Base.as").write_bytes(b"class UBase\r\n{\r\n\tint New;\r\n}\r\n")
            (self.game / ORIGINAL_CACHE).write_bytes(made.cache(made.scripts_of(self.game)))

        def program():
            self.make_version(self.game, link_time=2)
        for change in (script_of_the_mod, setting_in_the_scripts, dependency, program):
            with self.subTest(change.__name__):
                before, runs = self.fast.read()["key"], self.runs
                change()
                backend.update(self.layout, self.log)
                self.assertTrue(self.is_fast())
                self.assertEqual(self.runs, runs + 1)
                self.assertNotEqual(self.fast.read()["key"], before)

    def test_each_version_of_the_game_keeps_its_own(self):
        other = self.another_version()
        first = self.fast.read()["key"]
        self.install(other)
        self.assertEqual((self.runs, self.is_fast()), (2, True))
        self.assertNotEqual(self.fast.read()["key"], first)
        self.install(self.game)
        self.assertEqual((self.runs, self.fast.read()["key"], self.is_fast()), (2, first, True))
        self.mod_changes()
        backend.update(self.layout, self.log)
        self.assertEqual((self.runs, list(self.fast.kept.glob("*"))), (3, []), "scripts of an older mod are not kept")

    def test_a_state_in_an_earlier_format_is_made_again(self):
        state = common.read_json(self.fast.state)
        common.write_json(self.fast.state, {key: value for key, value in {**state, "schema": 1}.items() if key not in ("mod", "made", "why")})
        self.assertTrue(self.is_fast())
        self.assertEqual(self.runs, 2)

    def test_the_versions_kept_have_a_limit(self):
        with mock.patch.object(fast_start, "MOST_KEPT", 1):
            for number in (3, 4, 5):
                self.install(self.another_version(f"Version {number}", number))
        self.assertEqual(sorted(path.suffix for path in self.fast.kept.iterdir()), [".json", ".pak"])

    def test_the_same_version_in_another_folder_uses_them(self):
        other = self.temp / "Same Version"
        shutil.copytree(self.game, other)
        self.install(other)
        self.assertTrue(self.is_fast())
        self.assertEqual(self.runs, 1)

    def test_a_program_changed_behind_the_launcher_compiles_again(self):
        (self.game / install_profile.EXE).write_bytes(made.program(link_time=5))
        self.start()
        self.assertIn(IGNORE, self.arguments)
        self.assertIn("the game's program is not the one", self.log_text())

    def test_missing_cut_and_foreign_scripts_are_never_loaded_and_made_again(self):
        good = self.fast.pak.read_bytes()
        for name, damage in (("missing", lambda: self.fast.pak.unlink()), ("cut", lambda: self.fast.pak.write_bytes(good[:100])),
                             ("changed", lambda: self.fast.pak.write_bytes(good[:-1] + b"\1")), ("no state", lambda: self.fast.state.unlink()),
                             ("damaged state", lambda: self.fast.state.write_text("{"))):
            with self.subTest(name):
                runs = self.runs
                damage()
                self.start(now=True)
                self.assertIn(IGNORE, self.arguments)
                self.assertTrue(self.is_fast())
                self.assertEqual(self.runs, runs + 1)

    def test_a_reinstallation_reads_them_again(self):
        stat = self.fast.pak.stat()
        with open(self.fast.pak, "r+b") as handle:
            handle.seek(200)
            handle.write(b"\0damaged\0")
        os.utime(self.fast.pak, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertEqual(self.state(), fast_start.READY, "a start looks at size and time only")
        self.install(explicit=True)
        self.assertEqual((self.runs, self.is_fast()), (2, True))

    def test_uninstall_takes_them_all_away_and_keeps_the_saves(self):
        self.install(self.another_version())
        (self.layout.saves / "SaveData.Nuts").write_bytes(b"mod campaign")
        backend.uninstall(self.layout, self.log)
        self.assertEqual((self.fast.pak.exists(), self.fast.folder.exists(), (self.layout.user / "cache").exists()), (False, False, False))
        self.assertEqual((self.layout.saves / "SaveData.Nuts").read_bytes(), b"mod campaign")
        self.assertTrue(list(self.layout.logs.glob("launcher_*.log")))


class FallbackTests(FastStartCase):
    def setUp(self):
        super().setUp()
        self.install()

    def fails(self, **kwargs):
        with self.assertRaises(backend.LauncherError) as caught:
            self.start(**kwargs)
        self.assertEqual(caught.exception.kind, "scripts")
        self.assertNotIn("script", caught.exception.message.lower())

    def test_a_start_that_fails_is_followed_by_the_normal_one(self):
        (self.layout.saves / "SaveData.Nuts").write_bytes(b"mod campaign")
        pak = self.layout.overlay.pak.read_bytes()
        self.fails(events=0, code=3)
        self.assertNotIn(IGNORE, self.arguments)
        self.assertEqual((self.state(), self.fast.pak.exists()), (fast_start.FAILED, False))
        for _ in range(2):
            self.assertFalse(self.is_fast())
        self.assertEqual(self.runs, 1, "no loop")
        self.assertEqual(((self.layout.saves / "SaveData.Nuts").read_bytes(), self.layout.overlay.pak.read_bytes()), (b"mod campaign", pak))
        self.assertIn("prepared scripts dropped: the game did not reach the mod", self.log_text())

    def test_a_game_that_never_reaches_the_mod_counts_as_a_failure(self):
        self.fails(events=0, seconds=400)
        self.assertFalse(self.is_fast())

    def test_a_game_the_player_ends_while_it_starts_does_not(self):
        for code in (0, 1, 0xCFFFFFFF, 0xCFFFFFFF - (1 << 32)):
            with self.subTest(code):
                self.start(events=0, seconds=20, code=code)
                self.assertTrue(self.is_fast())
        self.assertEqual(self.runs, 1)

    def test_a_start_that_is_ended_every_time_or_leaves_a_crash_report_does(self):
        self.start(events=0, seconds=20, code=1)
        self.fails(events=0, seconds=20, code=1)
        self.install(explicit=True)
        self.fails(events=0, seconds=20, code=1, reports=1)

    def test_after_a_good_start_one_failure_is_forgiven(self):
        self.start()
        self.start(events=0, code=3)
        self.assertTrue(self.is_fast())
        self.start(events=0, code=3)
        self.fails(events=0, code=3)

    def test_a_crash_while_playing_is_not_the_scripts_fault(self):
        self.assertTrue(self.is_fast(code=0xC0000005, reports=1))
        self.assertTrue(self.is_fast())

    def test_other_scripts_than_the_prepared_ones_are_noticed(self):
        self.start(scripts="source")
        self.assertEqual(self.state(), fast_start.FAILED)
        self.assertIn("the game loaded other scripts (source)", self.log_text())
        self.assertFalse(self.is_fast())


class NothingToChooseTests(unittest.TestCase):
    """The player installs and presses PLAY."""

    def test_the_launcher_and_its_documentation_offer_no_option(self):
        for path in [*(ROOT / "launcher/src").glob("*"), ROOT / "README.md", *(ROOT / "docs").glob("*.md")]:
            text = path.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"(?i)faster start\b(?!up)", path.name)
            self.assertNotIn("PrepareScripts", text, path.name)

    def test_the_only_questions_are_reinstall_and_uninstall(self):
        page = (ROOT / "launcher/src/page.cpp").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r'ShowPrompt\(\{\s*"([^"]+)"', page), ["Reinstall Mod", "Remove It Takes One?"])

    def test_the_texts_name_no_technical_idea(self):
        shown = " ".join(re.findall(r'"([^"\n]*)"', (ROOT / "launcher/src/page.cpp").read_text(encoding="utf-8")))
        self.assertNotRegex(shown, r"(?i)bytecode|serializ|\bcache\b|bindings|precompil")
        self.assertIn("Optimizing your game for faster startup", shown)
        self.assertIn("This may take a few minutes.", shown)

    def test_no_command_prepares_by_itself(self):
        with mock.patch.object(sys, "stderr"), self.assertRaises(SystemExit), captured_output():
            backend.main(["prepare"])


GENERATOR = """import pathlib, sys, time
stage = pathlib.Path(sys.argv[1]); (stage / 'AS_JITTED_CODE').mkdir(); time.sleep(0.6)
(stage / 'Nuts/Script/PrecompiledScript.Cache').write_bytes(b'made'); {after}"""


class HiddenRunTests(unittest.TestCase):
    """The real process handling, with a console program in place of the game."""

    def setUp(self):
        from helpers import isolated_dir
        folder = isolated_dir("hidden")
        self.stage = folder.__enter__()
        self.addCleanup(folder.__exit__, None, None, None)
        for rel in ("Nuts/Script", "Nuts/Binaries/Win64"):
            (self.stage / rel).mkdir(parents=True)
        self.lines = []

    def run_game(self, code, **kwargs):
        return fast_start.run_game(self.stage, dict(os.environ), self.lines.append, [sys.executable, "-I", "-c", code, str(self.stage)], **{"timeout": 20, **kwargs})

    def test_the_result_is_what_the_game_wrote_whatever_its_exit_code(self):
        self.assertEqual(self.run_game(GENERATOR.format(after="sys.exit(1)")), b"made")
        self.assertTrue([line for line in self.lines if line.startswith("scripts compiled after")])

    def test_a_game_that_does_not_end_is_ended(self):
        with mock.patch.object(fast_start, "SETTLED", 0.5):
            self.assertEqual(self.run_game(GENERATOR.format(after="time.sleep(60)")), b"made")
        self.assertEqual(self.still_running(), [])

    def test_no_result_a_time_limit_and_a_cancellation(self):
        with self.assertRaisesRegex(fast_start.PreparationError, "wrote no scripts"):
            self.run_game("pass")
        with self.assertRaisesRegex(fast_start.PreparationError, "within 1 s"):
            self.run_game("import time; time.sleep(60)", timeout=1)
        began = time.monotonic()
        with mock.patch.object(progress, "current", progress.Progress(cancelled=lambda: time.monotonic() - began > 1)), self.assertRaises(progress.Cancelled):
            self.run_game("import time; time.sleep(60)")
        self.assertEqual(self.still_running(), [])

    def test_what_the_game_starts_ends_with_it(self):
        child = "import subprocess, sys, time; subprocess.Popen([sys.executable, '-I', '-c', 'import time; time.sleep(60)', sys.argv[1]]); time.sleep(60)"
        with self.assertRaises(fast_start.PreparationError):
            self.run_game(child, timeout=2)
        self.assertEqual(self.still_running(), [])

    def still_running(self):
        return [name for name in processes.descendants(os.getpid(), 0).values() if name.lower().startswith("python")]

    def test_the_arguments_keep_the_game_without_window_and_sound(self):
        for argument in ("-NullRHI", "-NoSound", "-Unattended", "-as-generate-precompiled-data"):
            self.assertIn(argument, fast_start.ENGINE_ARGUMENTS)
        self.assertNotIn(IGNORE, fast_start.ENGINE_ARGUMENTS)
        with mock.patch.object(subprocess, "Popen", side_effect=OSError("stop")) as start, self.assertRaises(OSError):
            fast_start.run_game(self.stage, {}, self.lines.append)
        if sys.platform == "win32":
            self.assertTrue(start.call_args.kwargs["creationflags"] & subprocess.CREATE_NO_WINDOW)
        else:
            self.assertTrue(start.call_args.kwargs["start_new_session"])
        self.assertEqual(start.call_args.args[0][0], str(self.stage / install_profile.EXE))


class ModSideTests(unittest.TestCase):
    def test_the_mod_says_where_its_scripts_came_from(self):
        config = prepare_game.render_config(prepare_game.load_profiles()["defaults"]["settings"], "p")
        self.assertEqual(len(fast_start.ORIGIN.findall(config)), 1)
        log = (prepare_game.MOD / "Script/ItTakesOne/ItoLog.as").read_text(encoding="utf-8")
        self.assertIn('"Startup", "It Takes One " + ItoBuildConfig::ModVersion() + " loaded; scripts: " + ItoBuildConfig::ScriptOrigin()', log)
        for origin in ("source", "prepared 0123456789ab"):
            self.assertEqual(session.SCRIPT_ORIGIN.search(f"It Takes One 0.1.0 loaded; scripts: {origin}")[1], origin)


if __name__ == "__main__":
    unittest.main()
