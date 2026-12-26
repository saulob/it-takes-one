"""What the shipped updater can and cannot do, read from its sources and its build: one place for releases, no way around the checks, no
rights asked for, one version number. The behaviour is tested by ito-update-tests
and ito-update-helper-tests. The manual simulation of an update is tried here on synthetic programs."""
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
import xml.etree.ElementTree as ElementTree
from http.server import ThreadingHTTPServer
from pathlib import Path

from helpers import ROOT, common, isolated_dir

import package_launcher
import processes
import report_history
import try_update

UPDATER = ROOT / "launcher/updater"
SOURCES = {path.name: path.read_text(encoding="utf-8") for path in sorted(UPDATER.glob("*.*"))}
CODE = {name: text for name, text in SOURCES.items() if name.endswith((".cpp", ".h"))}
LAUNCHER = {path.name: path.read_text(encoding="utf-8") for path in (ROOT / "launcher/src").glob("*.*") if path.suffix in (".cpp", ".h")}
CMAKE = (ROOT / "launcher/CMakeLists.txt").read_text(encoding="utf-8")
BUILD = (ROOT / "tools/_launcher_build.ps1").read_text(encoding="utf-8")
# What reads the environment: where the AppImage, the player's files and the display are. Never an address.
ENVIRONMENT = ("update_platform.cpp", "data_root.cpp", "environment_linux.cpp", "folder_browser.cpp", "gaming_mode.h")
LEVEL = ".//{urn:schemas-microsoft-com:asm.v3}requestedExecutionLevel"


class ShippedTests(unittest.TestCase):
    def test_the_addresses_are_the_ones_of_the_project(self):
        urls = {url for text in CODE.values() for url in re.findall(r'"(https?://[^"]*)"', text)}
        urls |= set(re.findall(r'"(https?://[^"]*)"', LAUNCHER["update_config.cpp"]))
        self.assertEqual({url for url in urls if url != "https://"}, {
            "https://api.github.com/repos/saulob/it-takes-one/releases/latest", "https://github.com/saulob/it-takes-one/releases/download/"})

    def test_no_shipped_program_can_be_pointed_elsewhere(self):
        for name, text in {**CODE, **LAUNCHER}.items():
            self.assertNotRegex(text, r"GetEnvironmentVariable|127\.0\.0\.1|localhost", name)
            if name not in ENVIRONMENT:
                self.assertNotIn("getenv", text, name)
        self.assertEqual(re.findall(r"getenv\(([^)]*)\)", CODE["update_platform.cpp"]), ['"APPIMAGE"', '"APPDIR"'])
        settings = LAUNCHER["update_config.cpp"]
        for name in ("url_filter", "allowed_hosts", "release_json_override", "sha256_override"):
            self.assertNotIn(name, settings)

    def test_the_test_programs_are_never_built_for_the_player_or_packaged(self):
        shipped = re.search(r"function Build-ItoLauncher.*", BUILD, re.S)[0]
        self.assertIn("@('it_takes_one', 'trg-updater')", shipped)
        for target in re.findall(r"add_executable\((\S+)", CMAKE):
            if target not in ("it_takes_one", "trg-updater"):
                self.assertRegex(CMAKE, rf"add_executable\({re.escape(target)} EXCLUDE_FROM_ALL", target)
        self.assertEqual([name for name in package_launcher.PARTS if name.endswith(".exe")], ["trg-updater.exe", "it_takes_one.exe"])
        self.assertFalse({"try_update.py", "package_release.py", "package_launcher.py"} & set(package_launcher.TOOLS))

    def test_no_program_asks_for_administrator_rights(self):
        for path in (UPDATER / "trg-updater.manifest", ROOT / "launcher/src/it_takes_one.manifest"):
            level = ElementTree.parse(path).find(LEVEL)
            self.assertEqual((level.get("level"), level.get("uiAccess")), ("asInvoker", "false"), path.name)
        self.assertIn("trg-updater.manifest", SOURCES["trg-updater.rc"])
        for name, text in {**CODE, **LAUNCHER}.items():
            self.assertNotIn('"runas"', text, name)

    def test_no_program_is_ended_and_no_other_program_is_used(self):
        for name, text in CODE.items():
            self.assertNotRegex(text, r"TerminateProcess|taskkill|powershell|cmd\.exe|\bsystem\(", name)

    def test_nothing_secret_is_in_it(self):
        for name, text in SOURCES.items():
            self.assertNotRegex(text, r"(?i)authorization|bearer |gh[pousr]_[A-Za-z0-9]{20}|github_pat_", name)

    def test_the_version_has_one_source(self):
        self.assertIn("ito_program_version(it_takes_one ${ITO_MOD_VERSION})", CMAKE)
        self.assertIn("ito_program_version(trg-updater ${ITO_MOD_VERSION})", CMAKE)
        self.assertRegex(common.MOD_VERSION, r"^\d+\.\d+\.\d+$")
        for name, text in {**CODE, **LAUNCHER}.items():
            self.assertNotIn(f'"{common.MOD_VERSION}"', text, name)

    def test_the_folders_of_the_player_are_protected(self):
        folders = re.search(r"kPlayerFolders\[\] = \{(.*?)\};", SOURCES["update_paths.cpp"])[1]
        self.assertLessEqual({"user", "logs", "saves"}, set(re.findall(r'"([^"]+)"', folders)))

    def test_the_updater_needs_no_library_beside_it(self):
        self.assertIn("set(ITO_SHELL shell32)", CMAKE.split("if(WIN32)")[2].split("else()")[0])
        self.assertIn("target_link_libraries(ito_installer PUBLIC ${ITO_SHELL})", CMAKE)
        self.assertIn("target_link_libraries(trg-updater PRIVATE ito_installer)", CMAKE)
        self.assertIn("LOAD_LIBRARY_SEARCH_SYSTEM32", SOURCES["helper_main.cpp"])


@unittest.skipUnless(sys.platform == "win32", "needs Windows")
class SimulationTests(unittest.TestCase):
    def setUp(self):
        folder = isolated_dir("simulation")
        self.work = folder.__enter__()
        self.addCleanup(folder.__exit__, None, None, None)
        self.started = []
        self.addCleanup(self.end_programs)

    def end_programs(self):
        for program in self.started:
            program.kill()
            program.wait(20)

    def helper(self, seconds: int) -> subprocess.Popen:
        """A program with no window that runs for some seconds from temp/, where the update helper runs."""
        exe = self.work / "temp/ito-update-1/trg-updater.exe"
        exe.parent.mkdir(parents=True)
        shutil.copyfile(Path(os.environ["SystemRoot"]) / "System32/PING.EXE", exe)
        self.started.append(subprocess.Popen([str(exe), "-n", str(seconds + 1), "127.0.0.1"], stdout=subprocess.DEVNULL,
                                             creationflags=subprocess.CREATE_NO_WINDOW))
        return self.started[-1]

    def test_it_waits_for_the_helper_that_runs_outside_the_installation(self):
        program = self.helper(3)
        self.assertEqual(processes.running_under(self.work / "It Takes One"), [])
        self.assertEqual(try_update.wait_until_closed(self.work, limit=30, quiet=0.5, poll=0.1), [])
        self.assertIsNotNone(program.poll())

    def test_a_program_that_never_ends_is_a_timeout_that_names_it(self):
        program = self.helper(60)
        self.assertEqual(try_update.wait_until_closed(self.work, limit=1, quiet=0.5, poll=0.1), [program.pid])
        self.assertIsNone(program.poll())

    def test_the_release_server_answers_until_the_programs_end(self):
        archive = self.work / "release.zip"
        archive.write_bytes(b"zip")
        (self.work / "release.zip.sha256").write_bytes(b"0" * 64)
        server = ThreadingHTTPServer(("127.0.0.1", 0), try_update.handler(archive, set()))
        address = f"http://127.0.0.1:{server.server_port}/latest"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        program, left = self.helper(3), []
        waiting = threading.Thread(target=lambda: left.append(try_update.serve_until_closed(server, self.work, 30, quiet=0.5, poll=0.1)))
        waiting.start()
        time.sleep(1.5)  # past the quiet time, with the helper still running
        with opener.open(address, timeout=10) as answer:
            self.assertEqual(answer.status, 200)
        self.assertIsNone(program.poll())
        waiting.join(30)
        self.assertEqual(left, [[]])
        with self.assertRaises(urllib.error.URLError):
            opener.open(address, timeout=5)

    def made_update(self) -> tuple[Path, Path]:
        newer, install = self.work / "new", self.work / "It Takes One"
        names = [f"app/mod/Script/{number:03}.as" for number in range(509)] + ["app/files.txt"]
        (newer / "app/mod/Script").mkdir(parents=True)
        for name in names[:-1]:
            (newer / name).write_text(name, encoding="ascii")
        (newer / "app/files.txt").write_text("\n".join(names) + "\n", encoding="ascii")
        shutil.copytree(newer, install)
        return newer, install

    def checks(self, newer: Path, install: Path, kept=None) -> dict:
        found = try_update.check_results(self.work, install, newer, True, kept or {})
        return {name: (passed, detail) for name, passed, detail in found}

    def test_every_file_is_counted_and_the_wrong_ones_are_named(self):
        newer, install = self.made_update()
        name = "every file of the new package is in place"
        self.assertEqual(self.checks(newer, install)[name], (True, "510 expected, 510 present, 510 identical"))
        (install / "app/mod/Script/007.as").unlink()
        (install / "app/mod/Script/008.as").write_text("old", encoding="ascii")
        passed, detail = self.checks(newer, install)[name]
        self.assertFalse(passed)
        self.assertEqual(detail.splitlines(), ["510 expected, 509 present, 508 identical", "missing: app/mod/Script/007.as",
                                               "different: app/mod/Script/008.as (3 bytes, the package has 21)"])

    def test_the_helper_and_the_reopened_launcher_are_judged_by_their_logs(self):
        newer, install = self.made_update()
        helper, window = self.work / "temp/ito-update-1/trg-updater.log", install / "logs/launcher_window.log"
        helper.parent.mkdir(parents=True)
        window.parent.mkdir()
        finished = "the helper finished and restarted the launcher"
        told, reached = "the reopened launcher reports no failed update", "the reopened launcher reached the release server"
        helper.write_text("replacing 510 files\nrestart complete\n", encoding="utf-8")
        window.write_text("previous update: restart complete\nUpdate check failed: Could not reach the server.\n", encoding="utf-8")
        found = self.checks(newer, install)
        self.assertEqual([found[name][0] for name in (finished, told, reached)], [False, False, False])
        self.assertIn("restart complete", found[finished][1])
        helper.write_text("restart complete\nbackup time: 5 ms\nexit code: 0\n", encoding="utf-8")
        window.write_text("opening, mod 0.1.0\n", encoding="utf-8")
        found = self.checks(newer, install)
        self.assertEqual([found[name][0] for name in (finished, told, reached)], [True, True, True])
        self.assertEqual(found[finished][1], "backup time: 5 ms")

    def test_the_player_files_are_compared_and_the_synthetic_history_is_one_the_launcher_keeps(self):
        newer, install = self.made_update()
        history = install / "user/bug_reports.json"
        history.parent.mkdir()
        history.write_text(try_update.HISTORY, encoding="utf-8")
        kept = {"user/bug_reports.json": common.sha256_of(history)}
        report_history.History(history.parent).read()
        self.assertEqual(self.checks(newer, install, kept)["the player's files are unchanged"], (True, ""))
        history.write_text("changed", encoding="utf-8")
        self.assertEqual(self.checks(newer, install, kept)["the player's files are unchanged"],
                         (False, "changed or missing: user/bug_reports.json"))


if __name__ == "__main__":
    unittest.main()
