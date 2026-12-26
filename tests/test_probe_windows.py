"""The program that stands in for the game in the tests with a real Proton, started by Windows itself through the same backend: what the same file
does here is what Proton has to give it too."""
import sys
import unittest
import unittest.mock
from pathlib import Path

from launcher_setup import LauncherCase
from probe_setup import MINUTE, OTHER_PROGRAM, PROGRAM, ProbeRuns, QUICK, backend

CRASH = 0xC0000005


@unittest.skipUnless(sys.platform == "win32" and PROGRAM.is_file(), "ito-proton-probe.exe is started directly on Windows only")
class WindowsCase(ProbeRuns, LauncherCase):
    def setUp(self):
        super().setUp()
        self.put_probe()
        self.protect()


class RuntimeTests(WindowsCase):
    def test_sixty_seconds(self):
        result, text = self.go("Windows | Runtime stability", MINUTE)
        self.check_whole_session(result, text, MINUTE)
        folders = self.told("start", "main")[0]["folders"]
        self.assertEqual(Path(folders["UserDir"]["windows"]).resolve(), self.layout.saves.resolve())
        self.assertEqual(Path(folders["LocalAppData"]["windows"]).resolve(), self.layout.saves.parent.resolve())
        self.assertEqual(self.told("start", "main")[0]["wine"], "", "this is Wine, not Windows")


class CrashTests(WindowsCase):
    def test_an_error_after_twenty_seconds_before_the_mod(self):
        result, text = self.go("Windows | Error before the mod", {"seconds": 20, "beat": 1, "config": 2, "tear": 15, "end": 3})
        self.assertEqual(result, 3)
        self.check_failure(result, text, 3, False, 20)
        self.check_next_start(2, True, "")

    def test_an_exception_after_twenty_seconds_after_the_mod(self):
        result, text = self.go("Windows | Exception after the mod", {"seconds": 20, "beat": 1, "config": 2, "mod": 3, "confirm": 5, "save": 8, "end": "exception"})
        self.assertEqual(result & 0xFFFFFFFF, CRASH)
        self.assertIn("result: crash", text)
        self.assertRegex(text, r"exit code .*\(0xC0000005\)")
        self.check_log(text)
        self.check_sentinels()
        self.check_next_start(2, False, "first")


class BootstrapTests(WindowsCase):
    def test_a_first_process_that_ends_after_making_the_game(self):
        """Without an event of the mod by then, the launcher looks for the game again and stays with it."""
        with unittest.mock.patch.object(backend.session, "RESTART_SECONDS", 5):
            result, text = self.go("Windows | Intermediate process", {**QUICK, "seconds": 6, "mod": 3, "confirm": 4, "check": 5, "save": 5, "update": 5.5, "role": "bootstrap",
                                                                      "program": "ItTakesTwo.exe", "bootstrap": 1})
        self.assertEqual(result, 0)
        self.assertRegex(text, r"the game runs again as PID \d+")
        self.assertIn("result: mod load confirmed", text)
        self.check_log(text)
        self.assertEqual(self.told("end", "main")[0]["code"], 0)
        self.assertTrue((self.game / "Nuts/Binaries/Win64" / OTHER_PROGRAM).is_file())


if __name__ == "__main__":
    unittest.main()
