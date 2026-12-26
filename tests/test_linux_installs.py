"""The real game folders of the PC, read by the Linux launcher from where the system mounts them: found, named, patched into a temporary launcher
folder, and the command Proton would get. The folders are only read and no process is made for the game."""
import json
import os
import time
import unittest
from unittest import mock

import launcher_setup
from helpers import REAL_GAMES, folder_result
from linux_setup import FakeSteam, ON_LINUX, backend, install_profile, linux_processes, proton
from test_real_installs import GAMES, engine_order, stats

DISTINCT = [game for game in REAL_GAMES if game in GAMES]
overlay = backend.overlay


@unittest.skipUnless(ON_LINUX, "the start through Proton exists on Linux only")
@unittest.skipUnless(GAMES, "game not installed")
class RealFolderTests(unittest.TestCase):
    def setUp(self):
        directory = launcher_setup.isolated_dir("real_linux")
        self.temp = directory.__enter__()
        self.addCleanup(directory.__exit__, None, None, None)
        self.layout = backend.Layout(self.temp / "It Takes One")
        self.log = backend.Log(backend.reserve_log(self.layout.logs, "launcher"))
        self.events = []
        plan = self.temp / "plan.json"
        plan.write_text(json.dumps({}), encoding="utf-8")
        self.steam = FakeSteam(self.temp / "home/player/.local/share/Steam", plan)
        self.steam.add_runtime()
        self.steam.add_proton()
        clean = {name: value for name, value in os.environ.items() if not name.startswith(("XDG_", "STEAM_"))}
        for patch in (mock.patch.dict(os.environ, {**clean, "HOME": str(self.temp / "home/player")}, clear=True), mock.patch.object(backend, "optimize_start"),
                      mock.patch.object(backend, "real_saves", lambda: None), mock.patch.object(backend, "emit", lambda event, **values: self.events.append((event, values)))):
            patch.start()
            self.addCleanup(patch.stop)

    def test_each_folder_is_found_and_named(self):
        for game in GAMES:
            with self.subTest(game.name):
                before = stats(game)
                self.events.clear()
                backend.detect(self.layout, self.log, game)
                found = [values for event, values in self.events if event == "candidate" and os.path.samefile(values["path"], game)]
                self.assertEqual([values["problem"] for values in found], [""])
                self.assertTrue(found[0]["version"])
                names = [path.name for path in (game / "Nuts/Content/Paks").glob("*.pak")]
                self.assertLess(max(engine_order(name, 3) for name in names), engine_order(overlay.PAK_NAME, 1))
                self.assertEqual(stats(game), before)
                print(f"found {found[0]['version']}: {game.name}", flush=True)

    def test_each_version_is_patched_and_would_start_through_proton(self):
        digests = {}
        for game in DISTINCT:
            with self.subTest(game.name), folder_result([game], "INSTALLED") as result:
                before, began = stats(game), time.monotonic()
                backend.install(self.layout, game, self.log)
                state = self.layout.overlay.read()
                self.assertEqual((state["known"], state["patches"]["failed"], state["patches"]["applied"]), (True, 0, state["patches"]["total"]))
                with mock.patch.object(backend.session, "run", return_value=backend.session.Outcome(0, backend.session.MOD_CONFIRMED)) as run:
                    self.assertEqual(backend.play(self.layout, self.log, now=True), 0)
                args = run.call_args.args[0]
                self.assertEqual((args.exe, args.pak.is_file()), (str(game / install_profile.EXE), True))
                self.assertEqual(args.arguments, [*overlay.LAUNCH_ARGUMENTS, f"-UserDir={proton.WINDOWS_LOCAL}\\{proton.SAVES}"])
                command = args.launch.command(args.exe, args.arguments)
                self.assertEqual(command[-len(args.arguments) - 2:], ["waitforexitandrun", args.exe, *args.arguments])
                self.assertEqual(args.launch.environment["STEAM_COMPAT_INSTALL_PATH"], str(game))
                self.assertEqual(os.path.realpath(self.layout.user / "proton/pfx" / proton.LOCAL / proton.SAVES), os.path.realpath(self.layout.saves))
                self.assertEqual(stats(game), before)
                self.assertEqual(linux_processes.programs(game / install_profile.EXE, self.layout.user / "proton"), [])
                digests[state["profile"]] = game.name
                result.detail = f"{state['patches']['applied']} patches, ready to start through Proton (no process made), {time.monotonic() - began:.0f} s"
        self.assertEqual(len(digests), len(DISTINCT), "two folders were taken for one version")


if __name__ == "__main__":
    unittest.main()
