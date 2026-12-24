"""The title screen logo and the complete mod pak on every version at hand, without writing to a game folder."""
import unittest

from helpers import REAL_GAMES, ROOT, common, install_profile, prepare_game

import overlay
import title_screen
import ue_assets

MOD = ROOT / "mod"
MANIFEST = common.read_json(MOD / "manifest.json")
SETTINGS = common.read_json(ROOT / "config/profiles.json")["defaults"]["settings"]
GAMES = [game for game in REAL_GAMES if (game / install_profile.EXE).is_file()]


def paks(game):
    return {path.name: (path.stat().st_size, path.stat().st_mtime_ns) for path in (game / title_screen.PAK_FOLDER).iterdir()}


@unittest.skipUnless(GAMES, "game not installed")
class ParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before = {game: paks(game) for game in GAMES}
        cls.made = {game: title_screen.textures(game, MOD, MANIFEST) for game in GAMES}

    def test_every_version_gets_the_same_six_textures(self):
        for game, files in self.made.items():
            with self.subTest(str(game)):
                self.assertEqual(len(MANIFEST["textures"]), 6)
                self.assertEqual(sorted(files), sorted(entry["path"] + end for entry in MANIFEST["textures"] for end in (".uasset", ".uexp")))
                self.assertEqual({rel: common.sha256_bytes(data) for rel, data in files.items()},
                                 {rel: common.sha256_bytes(data) for rel, data in self.made[GAMES[0]].items()})

    def test_every_replaced_texture_keeps_the_original_package(self):
        for game, files in self.made.items():
            sources = sorted((game / title_screen.PAK_FOLDER).glob("*.pak"))
            for entry in MANIFEST["textures"]:
                package, data = ue_assets.read_asset(sources, entry["path"] + ".uasset")
                self.assertEqual(files[entry["path"] + ".uasset"], package)
                self.assertEqual(len(files[entry["path"] + ".uexp"]), len(data))
                self.assertNotEqual(files[entry["path"] + ".uexp"], data)

    def test_the_complete_mod_pak_is_made_for_every_version(self):
        catalog = "// catalog\n"
        names = set()
        for game in GAMES:
            with self.subTest(str(game)):
                files = overlay.compose(game, SETTINGS, "parity", catalog)
                pak = ue_assets.write_pak(files)
                names.add(tuple(sorted(files)))
                for entry in prepare_game.load_manifest(game)["patches"]:
                    self.assertEqual(common.sha256_bytes(files[entry["path"]]), entry["patched_sha256"], entry["path"])
                self.assertLess(len(pak), 64 * 1024 * 1024)
        self.assertEqual(len(names), 1, "every version gets the same files")

    def test_the_games_were_not_written(self):
        self.assertEqual({game: paks(game) for game in GAMES}, self.before)


if __name__ == "__main__":
    unittest.main()
