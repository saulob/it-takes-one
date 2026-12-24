"""Browse Game Folder on synthetic folders: which copies are found, refused, listed and logged. The real installs are only read."""
import contextlib
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from helpers import REAL_GAME, TARGET_SCRIPT, common, install_profile
from launcher_setup import BINDS, PAK, LauncherCase, backend
from report_setup import shown_report

import game_discovery as discovery
import game_versions as versions
import progress
import session

EXE = install_profile.EXE
SCRIPT = f"Nuts/Script/{TARGET_SCRIPT}"


def junction(link, target):
    subprocess.run(["cmd", "/c", "mklink", "/J", *(str(path).replace("/", "\\") for path in (link, target))], check=True, capture_output=True, timeout=30)


class DiscoveryCase(LauncherCase):
    def setUp(self):
        super().setUp()
        self.games = self.temp / "Games ü"
        self.games.mkdir()

    def copy(self, name="It Takes Two", older=False):
        folder = self.games / name
        shutil.copytree(self.game, folder)
        if older:
            (folder / EXE).write_bytes(b"MZ older executable")
            (folder / BINDS).write_bytes(b"older binds")
            (folder / SCRIPT).write_bytes(b"class AOther\r\n{\r\n}\r\n")
        return folder

    def write(self, rel, data=b"x"):
        path = self.games / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def browse(self, folder=None):
        self.events.clear()
        backend.detect(self.layout, self.log, folder or self.games)
        return self.sent("candidate")

    def refusal(self, folder=None, kind=None):
        self.events.clear()
        with self.assertRaises(backend.LauncherError) as caught:
            backend.detect(self.layout, self.log, folder or self.games)
        if kind:
            self.assertEqual(caught.exception.kind, kind, caught.exception.message)
        return caught.exception

    def one(self, folder, expected):
        found = self.browse(folder)
        self.assertEqual([Path(row["path"]) for row in found], [expected])
        return found[0]


class FindingTests(DiscoveryCase):
    def test_the_game_folder_itself(self):
        game = self.copy()
        found = self.one(game, game)
        self.assertEqual((found["version"], found["buildid"], found["problem"]), ("Version 9.9", "", ""))

    def test_one_and_several_levels_below(self):
        game = self.copy()
        self.one(self.games, game)
        deep = self.games / "a" / "b" / "c" / "d"
        deep.parent.mkdir(parents=True)
        shutil.move(game, deep)
        self.one(self.games, deep)

    def test_a_folder_inside_the_game(self):
        game = self.copy()
        for rel in ("Nuts", "Nuts/Binaries/Win64", "Nuts/Content/Paks"):
            self.one(game / rel, game)

    def test_several_copies_are_listed_with_their_versions(self):
        first, second = self.copy("A"), self.copy("B", older=True)
        self.assertEqual([(Path(row["path"]), row["version"], row["problem"]) for row in self.browse()], [(first, "Version 9.9", ""), (second, "Unknown version", "")])
        self.assertIn("which no known version has", self.log_text())

    def test_helper_folders_beside_a_complete_copy(self):
        game = self.copy()
        for rel in ("_Redist/setup.exe", "Support/help.txt", "Fix/Patch/" + EXE):
            path = game / rel
            path.parent.mkdir(parents=True)
            path.write_bytes(b"MZ")
        self.one(self.games, game)
        text = self.log_text()
        self.assertIn(session.redact("rejected: " + str(game / "Fix" / "Patch")), text)

    def test_a_complete_copy_inside_another_is_a_choice(self):
        outer = self.copy()
        shutil.copytree(self.game, outer / "backup")
        self.assertEqual({Path(row["path"]) for row in self.browse()}, {outer, outer / "backup"})

    def test_finding_a_copy_never_examines_its_scripts(self):
        with mock.patch.object(versions, "examine", side_effect=AssertionError("examined")):
            self.assertEqual(self.one(self.library, self.game)["buildid"], "26237470")

    def test_one_file_of_each_copy_is_hashed(self):
        games = [self.copy("A"), self.copy("B")]
        read = []
        real = common.sha256_of
        with mock.patch.object(install_profile, "sha256_of", lambda path: (read.append(Path(path)), real(path))[1]):
            self.browse()
        self.assertEqual(read, [game / BINDS for game in games])


class RefusalTests(DiscoveryCase):
    def test_a_lone_executable(self):
        self.write("tools/ItTakesTwo.exe", b"MZ")
        error = self.refusal(kind="incomplete")
        self.assertIn("missing Nuts/Script", "\n".join(error.details))

    def test_installers_and_archives(self):
        for rel in ("setup.exe", "data-01.bin", "game.rar"):
            self.write(rel)
        self.assertEqual(self.refusal(kind="not_game").message, "Game executable not found.")
        self.assertIn("1 installer(s)", self.log_text())

    def test_every_missing_part_is_named(self):
        for part in (EXE, BINDS, PAK):
            with self.subTest(part):
                game = self.copy()
                (game / part).unlink()
                expected = "Nuts/Content/Paks/*.pak" if part == PAK else part
                self.assertIn(f"missing {expected}", self.refusal(kind="incomplete").details)
                self.assertIn(f"missing {expected}", self.log_text())
                shutil.rmtree(game)

    def test_several_incomplete_copies(self):
        for name in ("A", "B"):
            (self.copy(name) / EXE).unlink()
        error = self.refusal(kind="incomplete")
        self.assertEqual(error.message, "Required game files are missing.")
        self.assertIn(str(self.games / "B"), error.details)

    def test_another_game(self):
        self.write("Other/Engine/Binaries/x.dll")
        self.write("Other/Other/Binaries/Win64/Other.exe")
        self.refusal(kind="not_game")

    def test_a_version_the_mod_does_not_fit_is_found_and_only_refused_by_the_installation(self):
        game = self.copy(older=True)
        self.one(self.games, game)
        error = self.refused(game, "unknown")
        self.assertIn("ExampleButton.as", error.message)
        for part in ("profile unknown-", "patches: 1 total, 0 applied", "1 refused", "patch does not fit"):
            self.assertIn(part, self.log_text())
        self.assertIn("patch does not fit", (self.layout.logs / "game_version_001.log").read_text(encoding="utf-8"))

    def test_a_folder_with_the_mod(self):
        (self.copy() / "Nuts/Script/ItTakesOne").mkdir()
        self.refusal(kind="mod_folder")

    def test_the_launcher_is_left_out_of_the_search(self):
        shutil.copytree(self.game, self.root / "game")
        game = self.copy()
        shutil.move(self.games, self.root.parent / "side")
        found = discovery.search(self.temp, (self.layout.root,))
        self.assertNotIn(self.root / "game", found.roots)
        self.assertIn(self.temp / "side" / game.name, found.roots)
        self.refusal(self.root, "location")


@unittest.skipUnless(sys.platform == "win32", "junctions are a Windows feature")
class LinkTests(DiscoveryCase):
    def test_a_junction_is_not_followed_and_makes_no_loop(self):
        game = self.copy()
        elsewhere, loop = self.games / "elsewhere", game / "loop"
        junction(elsewhere, self.game)
        junction(self.games / "again", self.games)
        try:
            self.one(self.games, game)
            self.assertIn(session.redact(f"link not followed: {elsewhere}"), self.log_text())
            junction(loop, self.games)
            try:
                self.one(self.games, game)
            finally:
                os.rmdir(loop)
        finally:
            os.rmdir(elsewhere)
            os.rmdir(self.games / "again")

    def test_a_game_made_of_junctions(self):
        game = self.games / "linked"
        game.mkdir()
        junction(game / "Nuts", self.game / "Nuts")
        try:
            self.one(self.games, game)
        finally:
            os.rmdir(game / "Nuts")

    def test_a_symbolic_link_is_not_followed(self):
        link = self.games / "link"
        try:
            os.symlink(self.game, link, target_is_directory=True)
        except OSError as error:
            self.skipTest(f"this account cannot make symbolic links: {error}")
        try:
            self.refusal(kind="not_game")
            self.assertIn(session.redact(f"link not followed: {link}"), self.log_text())
        finally:
            os.rmdir(link)

    def test_a_simulated_symbolic_link_to_the_game_is_not_followed(self):
        link = self.copy("link")
        real = os.scandir

        class Linked:
            def __init__(self, entry):
                self.name, self.path = entry.name, entry.path

            def is_symlink(self):
                return True

        @contextlib.contextmanager
        def scandir(folder):
            with real(folder) as entries:
                yield iter([Linked(entry) if entry.name == link.name else entry for entry in entries])
        with mock.patch.object(discovery.os, "scandir", scandir):
            self.refusal(kind="not_game")
        self.assertIn(session.redact(f"link not followed: {link}"), self.log_text())

    def test_an_entry_that_is_a_symbolic_link_is_recognised_without_the_right_to_make_one(self):
        entry = mock.Mock()
        entry.is_symlink.return_value = True
        self.assertTrue(discovery._leads_elsewhere(entry))
        for tag, leads in ((0xA0000003, True), (0xA000000C, True), (0x9000001A, False), (0, False)):
            entry = mock.Mock()
            entry.is_symlink.return_value = False
            entry.stat.return_value = mock.Mock(st_reparse_tag=tag)
            self.assertEqual(discovery._leads_elsewhere(entry), leads, hex(tag))


class SearchTests(DiscoveryCase):
    def test_limits_end_the_search_and_are_said(self):
        self.copy("z/z/z")
        with mock.patch.object(discovery, "MAX_FOLDERS", 2):
            self.assertIn("closer to the game", self.refusal(kind="not_game").message)
        ticks = iter(range(0, 100_000, 40))
        self.assertTrue(discovery.search(self.games, clock=lambda: next(ticks)).stopped)
        with mock.patch.object(discovery, "MAX_DEPTH", 1):
            self.refusal(kind="not_game")
            self.assertIn("deeper than 1", self.log_text())

    def test_cancelling_keeps_the_installed_mod(self):
        self.install()
        before = {path: path.read_bytes() for path in self.layout.user.rglob("*") if path.is_file()}
        self.copy()
        saved, progress.current = progress.current, backend.Reporter(self.log, lambda: True)
        try:
            with self.assertRaises(progress.Cancelled):
                self.browse()
        finally:
            progress.current = saved
        self.assertEqual({path: path.read_bytes() for path in self.layout.user.rglob("*") if path.is_file()}, before)

    def test_searching_and_refusing_keep_the_installed_mod_and_the_original(self):
        self.install()
        self.protect()
        state, pak = self.layout.overlay.state.read_bytes(), common.sha256_of(self.layout.overlay.pak)
        self.refused(self.copy(older=True), "unknown")
        self.assertEqual((self.layout.overlay.state.read_bytes(), common.sha256_of(self.layout.overlay.pak)), (state, pak))
        self.assertEqual(backend.load_config(self.layout)["source"], str(self.game))

    def test_the_log_has_the_whole_search_and_nothing_private(self):
        self.copy()
        self.write("setup.exe")
        self.browse()
        text = self.log_text()
        for part in (session.redact(f"search: {self.games}"), "folder(s) in", "1 complete", "complete: ", "identified ", "profile test-profile", "Binds.Cache sha256", "ItTakesTwo.exe: 18 bytes"):
            self.assertIn(part, text)
        self.assertNotIn("7656119", text)

    @unittest.skipUnless(sys.platform == "win32", "needs Windows")
    def test_every_refusal_shown_is_logged_and_reaches_the_bug_report(self):
        self.write("setup.exe")
        done = subprocess.run([sys.executable, "-I", "-B", str(common.ROOT / "tools/launcher_backend.py"), "detect", "--root", str(self.root), "--game", str(self.games)],
                              stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, backend.EXIT_FAIL, done.stderr)
        message = done.stdout.split("message=")[1].split("\t")[0]
        self.assertIn(f"error: {message}", shown_report(self.layout))

    @unittest.skipUnless(sys.platform == "win32", "needs Windows")
    def test_the_window_stops_a_running_search_with_a_line(self):
        code = ("import sys, time; sys.path.insert(0, sys.argv[1]); import launcher_backend as b, game_discovery as d\n"
                "real = d._leads_elsewhere\n"
                "d._leads_elsewhere = lambda entry: (time.sleep(0.2), real(entry))[1]\n"
                "sys.exit(b.main(['detect', '--root', sys.argv[2], '--game', sys.argv[3]]))")
        for number in range(200):
            (self.games / str(number)).mkdir()
        done = subprocess.run([sys.executable, "-I", "-B", "-c", code, str(common.ROOT / "tools"), str(self.root), str(self.games)], input="cancel\n",
                              capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, backend.EXIT_CANCELLED, done.stderr)
        self.assertIn("message=Search cancelled.", done.stdout)


@unittest.skipUnless((REAL_GAME / EXE).is_file(), "the real game is not on this PC")
class RealGameTests(DiscoveryCase):
    def test_the_real_library_folder_is_found_by_listing_folders_only(self):
        found = discovery.search(REAL_GAME)
        self.assertEqual(found.roots, [REAL_GAME])
        self.assertLess(found.folders, 50)


if __name__ == "__main__":
    unittest.main()
