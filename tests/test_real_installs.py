"""Every game folder at hand from the search to the start, as the launcher does it. The folders are only read, the launcher is a
temporary one and the game's process is simulated."""
import builtins
import os
import re
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import REAL_FOLDERS, folder_result, install_profile, isolated_dir

import fast_start
import launcher_backend as backend
import overlay

GAMES = [game for game in REAL_FOLDERS if (game / install_profile.EXE).is_file()]


def stats(game):
    """Size and time of every file but the ones the game itself has thousands of; those are covered by the tracked ones."""
    found = {rel: tuple(stat) for rel, stat in overlay.tracked(game).items()}
    for rel in ("", "Nuts", "Nuts/Binaries/Win64", "Nuts/Script", "Nuts/Content/Paks"):
        for path in (game / rel).iterdir():
            stat = path.stat()
            found[path.relative_to(game).as_posix()] = (stat.st_size if path.is_file() else 0, stat.st_mtime_ns)
    return found


def engine_order(name, folder):
    """The order UE 4.26 gives a pak: 3 for the game's folder and 1 for the saved one, and 100 for each step of its patch number."""
    patch = re.search(r"(?:_(\d+))?_P$", Path(name).stem)
    return folder + (100 * (1 + int(patch[1] or 0)) if patch else 0)


@unittest.skipUnless(GAMES, "game not installed")
class RealInstallTests(unittest.TestCase):
    def setUp(self):
        directory = isolated_dir("real")
        self.temp = directory.__enter__()
        self.addCleanup(directory.__exit__, None, None, None)
        self.layout = backend.Layout(self.temp)
        self.log = backend.Log(backend.reserve_log(self.layout.logs, "launcher"))
        self.events, self.hidden_runs = [], 0

        def no_engine(*_args, **_kwargs):
            self.hidden_runs += 1
            raise fast_start.PreparationError("this test starts no game")
        for patch in (mock.patch.object(fast_start, "run_game", no_engine), mock.patch.object(fast_start.FastStart, "_stage", lambda *_args: None),
                      mock.patch.object(backend, "MAX_ROOT", 1000), mock.patch.object(backend, "real_saves", lambda: None),
                      mock.patch.object(backend, "emit", lambda event, **values: self.events.append((event, values)))):
            patch.start()
            self.addCleanup(patch.stop)

    def read_by(self, game, work):
        """The files of the game a step opened."""
        opened, real = set(), builtins.open
        root = os.path.normcase(str(game)).replace("\\", "/") + "/"

        def watch(path, *args, **kwargs):
            name = os.path.normcase(str(path)).replace("\\", "/")
            if name.startswith(root):
                opened.add(name.removeprefix(root))
            return real(path, *args, **kwargs)
        with mock.patch.object(builtins, "open", watch):
            work()
        return opened

    def test_each_folder_is_found_and_named_from_a_few_files(self):
        for game in GAMES:
            with self.subTest(str(game)):
                self.events.clear()
                before, began = stats(game), time.monotonic()
                opened = self.read_by(game, lambda: backend.detect(self.layout, self.log, game))
                self.assertLess(time.monotonic() - began, 10)
                found = [values for event, values in self.events if event == "candidate"]
                self.assertEqual([(Path(values["path"]), values["problem"]) for values in found], [(game, "")])
                self.assertTrue(found[0]["version"])
                self.assertEqual([name for name in opened if name.endswith((".as", ".pak"))], [])
                self.assertLess(len(opened), 8, opened)
                self.assertEqual(stats(game), before)

    def test_the_mods_pak_is_taken_before_every_pak_of_each_folder(self):
        for number, game in enumerate(GAMES):
            with self.subTest(str(game)):
                names = [path.name for path in (game / "Nuts/Content/Paks").glob("*.pak")]
                self.assertTrue(names)
                self.assertLess(max(engine_order(name, 3) for name in names), engine_order(overlay.PAK_NAME, 1))
                folder = self.temp / f"order{number}"
                folder.mkdir()
                for name in (*names, overlay.PAK_NAME):
                    (folder / name).touch()
                self.assertEqual(overlay.ue_assets.mounted(folder)[0].name, overlay.PAK_NAME)

    def test_a_refusal_of_windows_is_explained_for_each_folder(self):
        refusal = OSError(22, "The requested operation requires elevation", "x", 740)
        for game in GAMES:
            with self.subTest(str(game)):
                backend.install(self.layout, game, self.log)
                before = stats(game)
                with mock.patch.object(backend.session.subprocess, "Popen", side_effect=refusal), mock.patch.object(backend, "saves_are_isolated", return_value=True), \
                        mock.patch.object(backend.processes, "running_under", return_value=[]), self.assertRaises(backend.LauncherError) as caught:
                    backend.play(self.layout, self.log)
                configured = backend.start_diagnosis.admin_scopes(game / install_profile.EXE)
                self.assertEqual(caught.exception.kind, "admin_setting" if configured else "admin")
                self.assertEqual(stats(game), before)

    def test_each_folder_installs_and_is_ready_to_start(self):
        for number, game in enumerate(GAMES):
            with self.subTest(str(game)), folder_result([game], "INSTALLED") as result:
                before = stats(game)
                opened = self.read_by(game, lambda: backend.install(self.layout, game, self.log))
                self.assertLess(len([name for name in opened if not name.endswith(".as")]), 40)
                self.assertGreater(self.layout.overlay.read()["originals"]["files"], 5000)
                state = self.layout.overlay.read()
                self.assertEqual((state["known"], state["patches"]["failed"], state["patches"]["applied"]), (True, 0, state["patches"]["total"]))
                with mock.patch.object(backend.session, "run", return_value=backend.session.Outcome(0, backend.session.MOD_CONFIRMED)) as run, \
                        mock.patch.object(backend.processes, "running_under", return_value=[]):
                    opened = self.read_by(game, lambda: backend.play(self.layout, self.log))
                self.assertLess(len(opened), 8, opened)
                args = run.call_args.args[0]
                self.assertEqual(args.exe, str(game / install_profile.EXE))
                self.assertEqual(args.arguments, ["-as-ignore-precompiled-data", f"-UserDir={self.layout.saves}"])
                self.assertEqual((args.pak, args.pak.is_file()), (self.layout.overlay.pak, True))
                prepared, asked = self.layout.fast.status(state)[0], self.hidden_runs
                self.assertIn(prepared, (fast_start.FAILED, fast_start.UNSUPPORTED))
                self.assertEqual(backend.update(self.layout, self.log)["mode"], "unchanged")
                self.assertEqual(self.hidden_runs, asked, "what failed is not tried again by itself")
                self.assertEqual(stats(game), before)
                self.assertIn(backend.start_diagnosis.manifest_level(game / install_profile.EXE), ("asInvoker", ""))
                header = (self.layout.logs / f"it_takes_one_{number + 1:03d}.log").read_text(encoding="utf-8")
                self.assertIn(f"profile {state['profile']}", header)
                self.assertEqual(self.layout.home, self.layout.root / "user")
                result.detail = f"{state['patches']['applied']} patches, ready to start (simulated process)"


if __name__ == "__main__":
    unittest.main()
