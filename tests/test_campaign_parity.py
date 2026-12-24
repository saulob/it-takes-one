"""The seven chapters on the version under test (tools/test.ps1 -Game runs it for each): the mechanism catalog the companion works from is the validated build's."""
import re
import unittest

from helpers import REAL_GAME, common, install_profile

import mechanism_catalog
import overlay

SHIPPED = "\n".join(common.read_json(overlay.catalog_file())["module"])
ROW = re.compile(r'^\s*Rows\.Add\((\w+)\(.*$', re.MULTILINE)
CHAPTERS = {"The Shed": "Shed", "The Tree": "Tree", "Rose's Room": "PlayRoom", "Cuckoo Clock": "Clockwork",
            "Snow Globe": "SnowGlobe", "Garden": "Garden", "The Attic": "Music"}


def rows(module: str) -> list[str]:
    return sorted(match.group(0).strip() for match in ROW.finditer(module))


class ShippedCatalogTests(unittest.TestCase):
    def test_every_chapter_has_rows(self):
        shipped = rows(SHIPPED)
        for chapter, folder in CHAPTERS.items():
            self.assertTrue([row for row in shipped if f"/Game/Maps/{folder}/" in row], chapter)


@unittest.skipUnless((REAL_GAME / install_profile.EXE).is_file(), "game not installed")
class LevelTests(unittest.TestCase):
    def test_the_levels_give_the_rows_of_the_validated_build(self):
        """Every level is read; the shipped catalog is what the current Steam build was validated with."""
        self.assertEqual(rows(mechanism_catalog.cached_module(REAL_GAME, None, log=lambda _line: None)), rows(SHIPPED))


if __name__ == "__main__":
    unittest.main()
