"""Where Steam, its libraries and its versions of Proton are found on Linux."""
import os
import shutil
import unittest
from unittest import mock

from helpers import isolated_dir
from launcher_setup import write_manifest
from linux_setup import ON_LINUX, FakeSteam, proton, steam_library, vdf, write

FLATPAK = ".var/app/com.valvesoftware.Steam"


@unittest.skipUnless(ON_LINUX, "Steam's folders on Linux")
class SteamCase(unittest.TestCase):
    def setUp(self):
        folder = isolated_dir("steam")
        self.temp = folder.__enter__()
        self.addCleanup(folder.__exit__, None, None, None)
        self.home = self.temp / "home" / "Jogador ü"
        self.home.mkdir(parents=True)
        environment = mock.patch.dict(os.environ, {"HOME": str(self.home)})
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop("XDG_DATA_HOME", None)

    def make(self, rel=".local/share/Steam"):
        return FakeSteam(self.home / rel, self.temp / "plan.json")

    def game(self, library, folder="ItTakesTwo"):
        write_manifest(library, folder=folder)
        path = library / "steamapps" / "common" / folder
        path.mkdir(parents=True, exist_ok=True)
        return path

    def found(self):
        installs, self.notes = steam_library.find_installs()
        return [install.path for install in installs if install.usable]


class DetectionTests(SteamCase):
    def test_every_usual_place_is_found(self):
        for rel in (".local/share/Steam", ".steam/debian-installation", f"{FLATPAK}/.local/share/Steam", f"{FLATPAK}/data/Steam", "snap/steam/common/.local/share/Steam"):
            with self.subTest(rel):
                game = self.game(self.make(rel).folder)
                self.assertEqual(self.found(), [game])
                shutil.rmtree(self.home / rel.split("/")[0])

    def test_the_links_steam_makes_are_one_steam(self):
        steam = self.make()
        game = self.game(steam.folder)
        (self.home / ".steam").mkdir()
        (self.home / ".steam/steam").symlink_to(steam.folder)
        (self.home / ".steam/root").symlink_to(steam.folder)
        self.assertEqual(self.found(), [game])
        self.assertEqual(len(steam_library.read_registry()), 3)
        self.assertEqual(proton.steam_folders(), [steam.folder])

    def test_the_data_folder_the_player_chose(self):
        other = self.temp / "data"
        game = self.game(FakeSteam(other / "Steam", self.temp / "plan.json").folder)
        with mock.patch.dict(os.environ, {"XDG_DATA_HOME": str(other)}):
            self.assertEqual(self.found(), [game])

    def test_more_libraries_a_card_and_a_drive_with_spaces(self):
        steam = self.make()
        card = steam.add_library(self.temp / "run/media/player/Cartão SD")
        drive = steam.add_library(self.temp / "mnt/Jogos do PC/Steam Library")
        games = [self.game(card), self.game(drive)]
        self.assertEqual(self.found(), games)
        self.assertIn("game found", "\n".join(self.notes))

    def test_a_library_that_is_not_connected_is_said_so(self):
        steam = self.make()
        card = steam.add_library(self.temp / "run/media/player/card")
        shutil.rmtree(card)
        self.assertEqual(self.found(), [])
        self.assertIn("its drive may not be connected", "\n".join(self.notes))

    def test_a_library_of_the_sandbox_is_found_from_outside(self):
        steam = self.make(f"{FLATPAK}/.local/share/Steam")
        inner = self.home / FLATPAK / "Games"
        game = self.game(inner)
        write(steam.folder / "steamapps/libraryfolders.vdf", vdf("libraryfolders", {"0": {"path": str(self.home / "Games")}}))
        self.assertEqual(self.found(), [game])
        self.assertTrue(steam_library.is_flatpak(steam.folder))
        self.assertFalse(steam_library.is_flatpak(self.home / ".local/share/Steam"))

    def test_the_early_name_of_the_folder_of_games(self):
        steam = self.make()
        game = self.game(steam.folder)
        (steam.folder / "steamapps").rename(steam.folder / "SteamApps")
        self.assertEqual(self.found(), [steam.folder / "SteamApps/common" / game.name])

    def test_a_damaged_manifest_and_a_game_that_was_moved(self):
        steam = self.make()
        other = steam.add_library(self.temp / "other")
        write_manifest(steam.folder, text='"AppState" { "appid" "1426210"')
        write_manifest(other)
        installs, _notes = steam_library.find_installs()
        self.assertEqual(sorted(install.problem.split(":")[0] for install in installs), ["Steam lists the game, but its folder is missing", "the Steam manifest could not be read"])

    def test_no_steam(self):
        self.assertEqual(self.found(), [])
        self.assertIn("Steam was not found on this PC", self.notes)


class SelectionTests(SteamCase):
    def setUp(self):
        super().setUp()
        self.steam = self.make()

    def select(self):
        return proton.select(self.steam.folder, steam_library.libraries(self.steam.folder))

    def used(self, tool, library=None):
        write((library or self.steam.folder) / "steamapps/compatdata/1426210/config_info", f"9.0-200\n{tool}/files/share/fonts/\n{tool}/files/lib/\n")

    def test_the_players_choice_for_the_game_comes_first(self):
        self.steam.add_proton("Proton 9.0 (Beta)")
        custom = self.steam.add_custom("GE-Proton9-20")
        self.used(self.steam.add_proton("Proton 8.0"))
        self.steam.choose(game="GE-Proton9-20", every="proton_9")
        tool = self.select()
        self.assertEqual((tool.name, tool.folder, tool.why), ("GE-Proton9-20", custom, "chosen in Steam for this game"))

    def test_every_official_name(self):
        folders = {"proton_9": "Proton 9.0 (Beta)", "proton_8": "Proton 8.0", "proton_63": "Proton 6.3", "proton_513": "Proton 5.13", "proton_10": "Proton 10.0",
                   "proton_experimental": "Proton - Experimental", "proton_hotfix": "Proton Hotfix"}
        for folder in folders.values():
            self.steam.add_proton(folder)
        for name, folder in folders.items():
            self.steam.choose(game=name)
            self.assertEqual(self.select().name, folder)

    def test_without_a_choice_the_one_steam_used_then_the_one_for_all_then_the_newest(self):
        for name in ("Proton 9.0", "Proton 10.0", "Proton 8.0", "Proton - Experimental"):
            self.steam.add_proton(name)
        self.assertEqual((self.select().name, self.select().why), ("Proton 10.0", "the newest one installed, Steam names none"))
        self.steam.choose(every="proton_experimental")
        self.assertEqual(self.select().name, "Proton - Experimental")
        self.used(self.steam.folder / "steamapps/common/Proton 8.0")
        self.assertEqual((self.select().name, self.select().why), ("Proton 8.0", "used by Steam for this game the last time"))

    def test_a_choice_that_is_gone_is_never_replaced(self):
        self.steam.add_proton("Proton 9.0")
        self.steam.choose(game="GE-Proton7-1")
        with self.assertRaises(proton.Unavailable) as caught:
            self.select()
        self.assertIn("GE-Proton7-1, chosen in Steam for this game, is not installed", caught.exception.message)

    def test_a_tool_that_is_no_proton(self):
        folder = self.steam.folder / "compatibilitytools.d" / "boxtron"
        write(folder / "compatibilitytool.vdf", vdf("compatibilitytools", {"compat_tools": {"boxtron": {"install_path": ".", "display_name": "Boxtron"}}}))
        self.steam.choose(game="boxtron")
        with self.assertRaises(proton.Unavailable) as caught:
            self.select()
        self.assertIn("Boxtron, chosen in Steam for this game, is not a version of Proton", caught.exception.message)

    def test_none_installed(self):
        with self.assertRaisesRegex(proton.Unavailable, "Proton is not installed"):
            self.select()

    def test_a_proton_in_another_library_and_one_of_the_system(self):
        other = self.steam.add_library(self.temp / "second library")
        folder = self.steam.add_proton("Proton 9.0", other)
        self.assertEqual(self.select().folder, folder)
        shared = self.temp / "shared tools"
        custom = self.steam.add_custom("GE-Proton9-1", base=shared)
        self.steam.choose(game="GE-Proton9-1")
        with mock.patch.dict(os.environ, {"STEAM_EXTRA_COMPAT_TOOLS_PATHS": str(shared)}):
            self.assertEqual(self.select().folder, custom)

    def test_the_container_the_tool_asks_for(self):
        libraries = [self.steam.folder]
        tool = proton.Tool("Proton 9.0", self.steam.add_proton("Proton 9.0"))
        with self.assertRaisesRegex(proton.Unavailable, "Steam Linux Runtime 3.0, which Proton 9.0 needs, is not installed"):
            proton.runtime_of(tool, libraries)
        runtime = self.steam.add_runtime()
        self.assertEqual(proton.runtime_of(tool, libraries).folder, runtime)
        self.assertIsNone(proton.runtime_of(proton.Tool("old", self.steam.add_proton("Proton 5.0", runtime="")), libraries))

    def test_a_damaged_tool(self):
        folder = self.steam.add_proton("Proton 9.0")
        write(folder / "toolmanifest.vdf", vdf("manifest", {"commandline": "/../../bin/sh %verb%"}))
        with self.assertRaisesRegex(proton.Unavailable, "damaged"):
            proton.words(proton.Tool("Proton 9.0", folder), "run")

    def test_the_steam_the_game_belongs_to(self):
        flatpak = FakeSteam(self.home / FLATPAK / ".local/share/Steam", self.temp / "plan.json")
        steams = [self.steam.folder, flatpak.folder]
        self.assertEqual(proton.steam_of(self.game(flatpak.folder), steams)[0], flatpak.folder)
        self.assertEqual(proton.steam_of(self.game(self.steam.folder), steams)[0], self.steam.folder)
        self.assertEqual(proton.steam_of(self.temp / "a copy", steams)[0], self.steam.folder)
        with self.assertRaisesRegex(proton.Unavailable, "Steam was not found"):
            proton.steam_of(self.temp, [])

    def test_whether_steam_is_open(self):
        self.addCleanup(self.steam.close)
        self.assertEqual(proton.steam_process(self.steam.folder), 0)
        process = self.steam.open()
        self.assertEqual(proton.steam_process(self.steam.folder), process.pid)
        self.assertEqual(proton.steam_process(self.temp / "another Steam"), 0)
        self.steam.close()
        self.assertEqual(proton.steam_process(self.steam.folder), 0)


class FlatpakCommandTests(SteamCase):
    def test_the_start_goes_into_the_sandbox_with_every_argument(self):
        steam = self.make(f"{FLATPAK}/.local/share/Steam")
        self.addCleanup(steam.close)
        game = self.game(steam.folder)
        runtime = proton.Tool("runtime", steam.add_runtime())
        tool = proton.Tool("Proton 9.0", steam.add_proton("Proton 9.0"))
        root = self.temp / "My Mods"
        root.mkdir()
        process = steam.open()
        launch = proton.Launch(steam.folder, game, tool, runtime, [steam.folder], proton.Prefix(root / "user/proton"), root, dict(os.environ))
        command = launch.command(game / "Nuts/It Takes.exe", ["-UserDir=C:\\a b", "-x=$(y) \"z\""])
        self.assertEqual(command[:2], ["flatpak", "run"])
        self.assertIn(f"--parent-pid={process.pid}", command)
        self.assertIn(f"--command={runtime.folder}/_v2-entry-point", command)
        self.assertIn(f"--filesystem={root}", command)
        self.assertIn(f"--env=STEAM_COMPAT_DATA_PATH={root}/user/proton", command)
        after = command[command.index("com.valvesoftware.Steam") + 1:]
        self.assertEqual(after, ["--verb=waitforexitandrun", "--", f"{tool.folder}/proton", "waitforexitandrun", f"{game}/Nuts/It Takes.exe", "-UserDir=C:\\a b", "-x=$(y) \"z\""])


if __name__ == "__main__":
    unittest.main()
