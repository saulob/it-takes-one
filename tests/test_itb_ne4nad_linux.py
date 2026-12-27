"""Report ITB-NE4NAD on Linux: packs the real files of every game folder once, with their names as on disk, and has the Linux host
run the same tests over replicas of them on its own case-sensitive file system."""
import json
import os
import subprocess
import sys
import unittest

import case_setup
from helpers import REAL_GAMES, ROOT, install_profile, isolated_dir

# The words for wsl.exe that run the tests in the Linux host of this run, as tools/test.ps1 gives them.
ASK = json.loads(os.environ.get("ITO_LINUX_BUNDLE", "[]"))


@unittest.skipUnless(ASK and sys.platform == "win32", "the Linux half of tools/test.ps1 is needed")
class LinuxReplicaTests(unittest.TestCase):
    def test_every_game_folder_on_a_case_sensitive_file_system(self):
        games = [game for game in REAL_GAMES if (game / install_profile.EXE).is_file()]
        with isolated_dir("replicas") as temp:
            case_setup.pack(games, temp / "replicas.tar")
            wsl = f"/mnt/{temp.drive[0].lower()}{(temp / 'replicas.tar').as_posix()[2:]}"
            done = subprocess.run(["wsl.exe", *ASK, wsl], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=930,
                                  stdin=subprocess.DEVNULL, **case_setup.HIDDEN)
        print(done.stdout.replace("\r", ""), flush=True)
        self.assertEqual(done.returncode, 0, done.stderr[-3000:])
        self.assertIn("counterproofs: ", done.stdout)


if __name__ == "__main__":
    unittest.main()
