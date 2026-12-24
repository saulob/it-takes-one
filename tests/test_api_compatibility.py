"""Every native API, call, type and original script the mod uses, on the version under test; tools/test.ps1 -Game runs it for each."""
import json
import unittest

from helpers import REAL_GAME, ROOT, install_profile

import api_check
import api_surface

SURFACE = json.loads((ROOT / "config/api_surface.json").read_bytes())


class SurfaceTests(unittest.TestCase):
    def test_versions_differ_only_in_the_class_parameter_type(self):
        """TSubclassOf<X> of one version is UClass in another; a script passes the same class to both."""
        for name, versions in SURFACE["apis"].items():
            plain = {tuple(sorted(self.plain(item) for item in version)) for version in versions}
            self.assertEqual(len(plain), 1, f"{name}: {versions}")

    @staticmethod
    def plain(text: str) -> str:
        while "TSubclassOf<" in text:
            start = text.index("TSubclassOf<")
            text = text[:start] + "UClass" + text[text.index(">", start) + 1:]
        return text

    def test_the_mod_does_not_use_a_call_only_one_version_has(self):
        """FKeyEvent.GetKey() has no proof in the 2021 versions; every original reads the Key property."""
        for path in [*(ROOT / "mod/Script").rglob("*.as"), *(ROOT / "mod").rglob("*.diff")]:
            text = path.read_text(encoding="utf-8")
            own = text if path.suffix == ".as" else "\n".join(line for line in text.splitlines() if line.startswith("+"))
            self.assertNotIn("Event.GetKey()", own, path.name)


@unittest.skipUnless((REAL_GAME / install_profile.EXE).is_file(), "game not installed")
class VersionTests(unittest.TestCase):
    def test_the_version_has_what_the_mod_uses(self):
        self.assertEqual(api_surface.differences(SURFACE, REAL_GAME / api_surface.BINDS), ([], []))
        self.assertEqual(api_surface.script_differences(SURFACE, REAL_GAME), ([], []))

    def test_the_native_class_hierarchy_is_known(self):
        native = api_check.model_native(REAL_GAME)
        self.assertGreater(len(native.parents), 2700)
        self.assertEqual((native.parents["AHazePlayerCharacter"], native.parents["USceneComponent"]), ("AHazeCharacter", "UActorComponent"))

    def test_every_call_and_type_is_proven(self):
        counts: dict[str, int] = {}
        self.assertEqual(api_check.check(REAL_GAME, counts=counts), [])
        self.assertGreater(counts.get("proven", 0), 20000, counts)


if __name__ == "__main__":
    unittest.main()
