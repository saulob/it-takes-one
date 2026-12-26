"""What a session log says about how long a start took, beside the starts before it. The older texts are those of real sessions."""
import unittest
from pathlib import Path

from helpers import isolated_dir

import launcher_backend as backend
import package_launcher
import session
import start_times

PROGRAM = "134230016 bytes, version 4.26.0.0, linked 2021-02-19 07:22:34"
OTHER = "130349592 bytes, version 4.26.0.0, linked 2022-12-03 08:52:20"


def log_text(menu=65.6, silent=(45.7, 1.0), movie=13.0, program=PROGRAM, folder="D:\\Games\\It Takes Two", prepared=False, play=None, started="2026-12-23 20:50:39"):
    lines = [f"started {started} -0300, launcher log launcher_015.log, installed by launcher_015.log", f"Nuts/Binaries/Win64/ItTakesTwo.exe: {program}",
             f'starting "{folder}\\Nuts\\Binaries\\Win64\\ItTakesTwo.exe" -ABSLOG=x {"" if prepared else "-as-ignore-precompiled-data "}-UserDir=y']
    if play is not None:
        lines.append(f"process created {play:.2f} s after PLAY")
    lines += ["start +4.3 s (20:50:44): first visible window: 'It Takes Two' (UnrealWindow, 1296x759)"]
    lines += [f"start +{20 + number}.2 s: the window responds again after {seconds:.1f} s" for number, seconds in enumerate(silent)]
    if movie is not None:
        lines.append(f"start +18.6 s (20:50:58): the opening video was closed after {movie:.1f} s; the window is behind another window")
    if menu is not None:
        lines += [f"start +{menu} s (20:51:45): first event of the mod: Menu", f"start +{menu} s (20:51:45): the main menu is open"]
    lines += ["start +150.3 s: the window responds again after 99.0 s", "game exited with code 0"]
    return "".join(f"[session] {line}\r\n" for line in lines) + "[ItTakesOne] [Menu] #00001 the main menu is open\r\n"


class StartTimesTests(unittest.TestCase):
    def setUp(self):
        folder = isolated_dir("times")
        self.logs = folder.__enter__()
        self.addCleanup(folder.__exit__, None, None, None)

    def write(self, number, **values):
        path = self.logs / f"it_takes_one_{number:03d}.log"
        path.write_bytes(log_text(**values).encode())
        return path

    def test_an_earlier_log_is_read(self):
        start = start_times.parse(self.write(15))
        self.assertEqual((start.window, start.movie, start.silent, start.silent_total, start.event, start.menu, start.prepared, start.after_play),
                         (4.3, 13.0, 45.7, 46.7, 65.6, 65.6, False, None), "what comes after the menu does not count")

    def test_the_difference_is_given_in_seconds_and_per_cent(self):
        self.write(15)
        text = "\n".join(start_times.report(self.write(16, menu=32.8, silent=(5.7,), prepared=True, play=1.5, started="2026-12-23 21:50:39"), 600))
        self.assertIn("compared with it_takes_one_015.log (scripts compiled at the start, the same installation): main menu 65.6 s, now 32.8 s (-32.8 s, -50%); "
                      "longest time without response 45.7 s, now 5.7 s (-40.0 s, -88%); opening video 13.0 s, now 13.0 s (+0.0 s, +0%)", text)
        self.assertIn("main menu after PLAY 34.3 s", text)
        self.assertIn(f"{start_times.SYSTEM} started 10 min before, this program last reached its menu 60 min before (it_takes_one_015.log)", text)
        self.assertIn("not only how the scripts were loaded", text)

    def test_only_starts_that_can_be_compared_are(self):
        self.write(10, program=OTHER)
        self.write(11, menu=None)
        path = self.write(12)
        self.assertEqual(start_times.report(path)[-1], "start times are not compared, no earlier start of this version reached the main menu")
        self.write(9, folder="E:\\Copy")
        self.write(20)
        lines = start_times.report(path)
        self.assertEqual([line.split(" (")[0] for line in lines if line.startswith("compared")], ["compared with it_takes_one_009.log"])
        self.assertIn("another copy of the same version", "\n".join(lines))
        self.assertIn("the main menu was not seen", start_times.report(self.logs / "it_takes_one_011.log")[-1])

    def test_the_same_installation_comes_first_and_each_kind_has_its_own_lines(self):
        for number in range(1, 7):
            self.write(number, folder="D:\\A" if number < 3 else "D:\\B")
        self.write(7, folder="D:\\A", prepared=True)
        lines = [line for line in start_times.report(self.write(8, folder="D:\\A", prepared=True)) if line.startswith("compared")]
        self.assertEqual([line.split()[2] for line in lines], [f"it_takes_one_{number:03d}.log" for number in (2, 1, 6, 7)])

    def test_texts_the_session_writes_are_the_ones_read(self):
        source = (Path(session.__file__).read_text(encoding="utf-8") + Path(session.start_watch.__file__).read_text(encoding="utf-8")
                  + Path(backend.__file__).read_text(encoding="utf-8"))
        for text in ("s after PLAY", "first visible", "first event of the mod: ", "the main menu is open", "the opening video was closed after ", "the window responds again after ",
                     "[session] started ", "starting {subprocess"):
            self.assertIn(text, source)
        self.assertIn(start_times.CONVENTIONAL, backend.overlay.LAUNCH_ARGUMENTS)
        self.assertIn("start_times.py", package_launcher.TOOLS)


if __name__ == "__main__":
    unittest.main()
