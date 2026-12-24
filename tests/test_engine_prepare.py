"""Installing the mod with the game's own engine, for every version and every different executable of -Game: what the player's installation does, in a temporary launcher
folder. Starts copies of the real executables without a window; only tools/test.ps1 -RealCompile asks for it. Whether a started game takes
the result is said by the log of a session."""
import os
import unittest
from unittest import mock

from helpers import REAL_FOLDERS, folder_result, isolated_dir, programs

import fast_start
import launcher_backend as backend
import overlay


@unittest.skipUnless(os.environ.get("ITO_ENGINE_PREPARE") == "1" and REAL_FOLDERS, "needs -RealCompile and a game")
class EnginePrepareTests(unittest.TestCase):
    def test_every_version_is_prepared_by_its_installation_or_says_why_not(self):
        for game, same in programs(REAL_FOLDERS).items():
            with self.subTest(str(game)), folder_result([game, *same], "COMPILED") as result, isolated_dir("engine") as temp:
                layout = backend.Layout(temp)
                log = backend.Log(backend.reserve_log(layout.logs, "launcher"))
                before = overlay.tracked(game)
                with mock.patch.object(backend, "MAX_ROOT", 1000), mock.patch.object(backend, "real_saves", lambda: None), mock.patch.object(backend, "emit"):
                    backend.install(layout, game, log)
                    print(log.path.read_text(encoding="utf-8"))
                    installed, state = layout.overlay.read(), layout.fast.read()
                    self.assertIn(state["state"], (fast_start.READY, fast_start.UNSUPPORTED), state["reason"])
                    if state["state"] == fast_start.UNSUPPORTED:
                        result.word, result.detail = "NOT SUPPORTED", state["reason"]
                    else:
                        result.detail = f"{state['pak']['size']} bytes, {state['timings']}"
                        self.assertEqual(layout.fast.usable(installed, game), (True, ""))
                self.assertEqual(overlay.tracked(game), before)


if __name__ == "__main__":
    unittest.main()
