"""Steam detection on synthetic libraries: registry values, both libraryfolders.vdf formats, manifests and their defects."""
import sys
import unittest
from pathlib import Path
from unittest import mock

from helpers import REAL_GAME, ROOT, common, isolated_dir, local_folders
from launcher_setup import acf, steam_library, write_manifest


def new_format(*paths):
    body = "".join(f'\t"{i}"\n\t{{\n\t\t"path"\t\t"{str(path).replace(chr(92), chr(92) * 2)}"\n\t\t"label"\t\t""\n\t\t"apps"\n\t\t{{\n\t\t\t"1426210"\t\t"1"\n\t\t}}\n\t}}\n'
                   for i, path in enumerate(paths))
    return f'"libraryfolders"\n{{\n{body}}}\n'


def old_format(*paths):
    body = "".join(f'\t"{i}"\t\t"{str(path).replace(chr(92), chr(92) * 2)}"\n' for i, path in enumerate(paths, 1))
    return f'"LibraryFolders"\n{{\n\t"TimeNextStatsReport"\t\t"1700000000"\n\t"ContentStatsID"\t\t"-123"\n{body}}}\n'


@unittest.skipUnless(sys.platform == "win32", "folders of the development PC, which is a Windows one")
class LocalFoldersTests(unittest.TestCase):
    """Where the development tools look: what this PC's file says, else the install Steam knows."""

    def setUp(self):
        self._dir = isolated_dir("folders")
        self.root = self._dir.__enter__()
        self.addCleanup(self._dir.__exit__, None, None, None)
        self.game = self.root / "Steam" / "steamapps" / "common" / "ItTakesTwo"
        self.game.mkdir(parents=True)
        write_manifest(self.root / "Steam")
        for patch in (mock.patch.object(local_folders, "LOCAL", self.root / "local.json"), mock.patch.dict("os.environ"),
                      mock.patch.object(local_folders, "load_profiles", lambda: {"defaults": {"settings": {}}})):
            patch.start()
            self.addCleanup(patch.stop)
        local_folders.os.environ.pop("ITO_PROFILES", None)

    def folders(self, *roots):
        return local_folders.folders(lambda: [str(path) for path in roots])

    def test_steams_install_and_the_same_drive_without_a_file(self):
        found = self.folders(self.root / "Steam")
        self.assertEqual(Path(found["game"]), self.game)
        self.assertEqual(Path(found["prepared"]), Path(self.game.anchor) / "ItTakesOne" / "game")
        self.assertEqual(Path(found["logs"]), ROOT / "build" / "logs")

    def test_what_the_file_gives_wins_and_the_rest_is_found(self):
        common.write_json(self.root / "local.json", {"game": "D:/Old/Game", "logs": "D:/Logs"})
        self.assertEqual({name: Path(path) for name, path in self.folders(self.root / "Steam").items()},
                         {"game": Path("D:/Old/Game"), "prepared": Path("D:/ItTakesOne/game"), "logs": Path("D:/Logs")})

    def test_no_install_is_an_empty_name_and_no_guess(self):
        found = self.folders()
        self.assertEqual((found["game"], found["prepared"]), ("", ""))

    def test_the_shared_profiles_have_no_folder(self):
        self.assertEqual(set(common.read_json(ROOT / "config" / "profiles.json")["defaults"]), {"settings"})


class DetectionTests(unittest.TestCase):
    def setUp(self):
        self._dir = isolated_dir("steam")
        self.root = self._dir.__enter__()
        self.steam = self.root / "Steam"
        (self.steam / "steamapps").mkdir(parents=True)

    def tearDown(self):
        self._dir.__exit__(None, None, None)

    def library(self, name, folder="ItTakesTwo", **values):
        path = self.root / name
        (path / "steamapps" / "common" / folder).mkdir(parents=True)
        write_manifest(path, folder=folder, **values)
        return path

    def list_libraries(self, text, folder="steamapps"):
        (self.steam / folder).mkdir(exist_ok=True)
        (self.steam / folder / "libraryfolders.vdf").write_text(text, encoding="utf-8")

    def find(self, *roots):
        return steam_library.find_installs(lambda: [str(path) for path in roots or (self.steam,)])

    def test_the_main_library_needs_no_list(self):
        (self.steam / "steamapps" / "common" / "ItTakesTwo").mkdir(parents=True)
        write_manifest(self.steam)
        installs, _notes = self.find()
        self.assertEqual([(i.path, i.usable, i.buildid) for i in installs], [(self.steam / "steamapps" / "common" / "ItTakesTwo", True, "26237470")])
        self.assertEqual(installs[0].manifests, {"1426211": "5650795010740380119"})

    def test_a_second_library_in_the_new_and_the_old_format(self):
        library = self.library("SteamLibrary")
        for name, text in (("new", new_format(self.steam, library)), ("old", old_format(library))):
            with self.subTest(name):
                self.list_libraries(text)
                self.assertEqual([i.path for i in self.find()[0]], [library / "steamapps" / "common" / "ItTakesTwo"])

    def test_the_list_in_the_config_folder_is_read_too(self):
        library = self.library("SteamLibrary")
        self.list_libraries(new_format(library), "config")
        self.assertEqual(len(self.find()[0]), 1)

    def test_spaces_unicode_and_another_folder_name(self):
        library = self.library("Jogos do João 日本 (x86)", folder="It Takes Two ção")
        self.list_libraries(new_format(library))
        installs, _notes = self.find()
        self.assertEqual(installs[0].path.name, "It Takes Two ção")
        self.assertTrue(installs[0].usable)

    def test_several_installs_with_the_usable_ones_first(self):
        broken, first, second = self.library("A", appid="730"), self.library("B", buildid="1"), self.library("C", buildid="24799639")
        self.list_libraries(new_format(broken, first, second))
        self.assertEqual([(i.library.name, i.usable) for i in self.find()[0]], [("B", True), ("C", True), ("A", False)])

    def test_the_same_library_listed_twice_counts_once(self):
        library = self.library("SteamLibrary")
        self.list_libraries(new_format(library, str(library).upper(), str(library) + "\\"))
        self.assertEqual(len(self.find(self.steam, str(self.steam).replace("\\", "/"))[0]), 1)

    def test_an_unknown_build_id_is_still_found(self):
        self.list_libraries(new_format(self.library("L", buildid="99999999")))
        self.assertEqual([(i.buildid, i.usable) for i in self.find()[0]], [("99999999", True)])

    def test_steams_download_state_is_not_judged(self):
        for state in ("4", "6", "2", "1026", "", "x"):
            with self.subTest(state):
                self.assertTrue(steam_library.read_manifest(self.library(f"state{state}", state=state)).usable)

    def test_invalid_manifests_are_reported_not_used(self):
        cases = {"truncated": acf()[:120], "other app": acf(appid="730"), "binary": "\0\1\2{", "empty": "", "escape": acf(folder="..\\\\..\\\\Windows"),
                 "parent": acf(folder=".."), "drive": acf(folder="C:"), "no folder": acf(folder="")}
        for name, text in cases.items():
            with self.subTest(name):
                library = self.library(name)
                write_manifest(library, text)
                install = steam_library.read_manifest(library)
                self.assertFalse(install.usable)
                self.assertTrue(install.problem)

    def test_a_listed_game_whose_folder_is_gone(self):
        library = self.root / "Gone"
        write_manifest(library)
        self.list_libraries(new_format(library))
        self.assertIn("missing", self.find()[0][0].problem)

    def test_no_steam_no_game_and_unreachable_libraries(self):
        installs, notes = steam_library.find_installs(lambda: [])
        self.assertEqual((installs, notes), ([], ["Steam was not found on this PC"]))
        self.assertEqual(steam_library.find_installs(lambda: [str(self.root / "missing")])[0], [])
        self.list_libraries(new_format("Q:\\not here", self.root / "unplugged"))
        self.assertEqual(self.find()[0], [])

    def test_a_broken_list_keeps_the_main_library(self):
        (self.steam / "steamapps" / "common" / "ItTakesTwo").mkdir(parents=True)
        write_manifest(self.steam)
        for text in ('"libraryfolders" {', "{}", '"libraryfolders" "x"', "\0" * 50, '"a" ' + '{ "a" ' * 100):
            with self.subTest(text[:20]):
                self.list_libraries(text)
                self.assertEqual(len(self.find()[0]), 1)

    def test_the_account_id_never_leaves_the_manifest(self):
        library = self.library("L")
        self.assertIn("7656119", acf())
        self.assertNotIn("7656119", repr(steam_library.read_manifest(library)))

    def test_vdf_syntax(self):
        parsed = steam_library.parse_vdf('// comment\n"A" { "b" "c:\\\\d \\"e\\"" key value } "a" "last"')
        self.assertEqual(parsed, {"a": "last"})
        self.assertEqual(steam_library.parse_vdf('"A" { "b" "c:\\\\d \\"e\\"" k v }'), {"a": {"b": 'c:\\d "e"', "k": "v"}})

    @unittest.skipUnless(sys.platform == "win32", "needs the Windows registry")
    def test_every_registry_view_is_asked_and_a_missing_key_is_no_error(self):
        import winreg
        asked = []

        def open_key(hive, key, _reserved, access):
            asked.append((hive, access & (winreg.KEY_WOW64_64KEY | winreg.KEY_WOW64_32KEY)))
            raise FileNotFoundError(key)

        with mock.patch.object(winreg, "OpenKey", open_key):
            self.assertEqual(steam_library.read_registry(), [])
        self.assertEqual(len(set(asked)), 4)

    @unittest.skipUnless((REAL_GAME.parents[1] / "appmanifest_1426210.acf").is_file() if len(REAL_GAME.parents) > 1 else False, "the real Steam install is not on this PC")
    def test_the_real_install_is_found_read_only(self):
        installs, _notes = steam_library.find_installs()
        self.assertIn(str(REAL_GAME).lower(), [str(i.path).lower() for i in installs])


if __name__ == "__main__":
    unittest.main()
