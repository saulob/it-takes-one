"""Every patch on every version at hand: the form made for its original, the recorded result, and the same mod in every form."""
import json
import re
import unittest

from helpers import REAL_GAMES, ROOT, common, install_profile, patcher, prepare_game

import game_versions
import import_graph
import script_lint

MOD = ROOT / "mod"
MANIFEST = json.loads((MOD / "manifest.json").read_bytes())
GAMES = [game for game in REAL_GAMES if (game / install_profile.EXE).is_file()]


def added(patch: str) -> list[str]:
    lines = (MOD / patch).read_text(encoding="utf-8").splitlines()
    return [line[1:].strip() for line in lines if line.startswith("+") and not line.startswith("+++") and line[1:].strip()]


class FormTests(unittest.TestCase):
    def test_every_form_adds_the_same_code(self):
        for entry in MANIFEST["patches"]:
            for variant in entry.get("variants", []):
                with self.subTest(variant["patch"]):
                    self.assertEqual(added(variant["patch"]), added(entry["patch"]))

    def test_no_form_drops_original_code_or_repeats_an_original(self):
        for entry in MANIFEST["patches"]:
            forms = [entry, *entry.get("variants", [])]
            self.assertEqual(len({form["original_sha256"] for form in forms}), len(forms), entry["path"])
            for form in forms:
                self.assertEqual(patcher.is_extension_only((MOD / form["patch"]).read_text(encoding="utf-8")), [], form["patch"])

    def test_every_variant_file_is_listed(self):
        listed = {variant["patch"] for entry in MANIFEST["patches"] for variant in entry.get("variants", [])}
        self.assertEqual(listed, {path.relative_to(MOD).as_posix() for path in (MOD / "variants").rglob("*.diff")})


@unittest.skipUnless(GAMES, "game not installed")
class VersionTests(unittest.TestCase):
    """Read only: nothing under a game folder is opened for writing."""

    def test_every_version_is_a_different_known_one(self):
        found = [install_profile.detect(game)["profile"] for game in GAMES]
        self.assertNotIn(None, found, dict(zip(map(str, GAMES), found)))
        self.assertEqual(len(set(found)), len(found), found)

    def test_every_patch_applies_with_the_recorded_result(self):
        for game in GAMES:
            manifest = prepare_game.load_manifest(game)
            self.assertEqual(len(manifest["patches"]), len(MANIFEST["patches"]))
            for entry in manifest["patches"]:
                with self.subTest(game=str(game), path=entry["path"]):
                    data = (game / entry["path"]).read_bytes()
                    self.assertEqual(common.sha256_bytes(data), entry["original_sha256"])
                    text, newline = patcher.decode_script(data)
                    result = patcher.apply(text, (MOD / entry["patch"]).read_text(encoding="utf-8"))
                    self.assertEqual(common.sha256_bytes(patcher.encode_script(result, newline)), entry["patched_sha256"])

    def test_script_lint_and_imports(self):
        for game in GAMES:
            with self.subTest(str(game)):
                self.assertEqual(script_lint.lint(game), [])
                self.assertEqual(import_graph.problems(import_graph.repository_sources(game), import_graph.original_sources(game)), [])

    def test_every_gate_reads_the_same_in_every_version(self):
        """The mod's calls in the patched originals, in order: a feature lost in one version would be missing here."""
        calls = re.compile(r"\bIto\w+(?:::\w+)?")
        for entry in MANIFEST["patches"]:
            seen = set()
            for game in GAMES:
                data = (game / entry["path"]).read_bytes()
                form = patcher.for_original(entry, common.sha256_bytes(data))
                seen.add(tuple(calls.findall(patcher.apply(patcher.decode_script(data)[0], (MOD / form["patch"]).read_text(encoding="utf-8")))))
            self.assertEqual(len(seen), 1, entry["path"])

    def test_the_launcher_finds_every_version_compatible(self):
        for game in GAMES:
            report = game_versions.inspect(game)
            patches = report["patches"]
            self.assertEqual((report["compatible"], patches["applied"], patches["adapted"], patches["failed"]), (True, patches["total"], [], []), str(game))

    def test_an_original_nobody_recorded_gets_the_same_result_from_its_context(self):
        """The recorded hashes are left out, as for a version nobody has seen: every patch finds its own form and place, or is refused."""
        refused = set()
        for game in GAMES:
            for entry in MANIFEST["patches"]:
                data = (game / entry["path"]).read_bytes()
                expected = prepare_game.apply_recorded(data, patcher.for_original(entry, common.sha256_bytes(data)))
                blind = {**entry, "original_sha256": "", "variants": [{**variant, "original_sha256": ""} for variant in entry.get("variants", [])]}
                try:
                    result, _how = prepare_game.patch_original(data, blind)
                except prepare_game.PrepareError:
                    refused.add(entry["path"].rsplit("/", 1)[-1])
                    continue
                self.assertEqual(result, expected, f"{game}: {entry['path']}")
        self.assertLessEqual(refused, {"JumpingFrogDismountTrigger.as"}, "its lines stand twice in the original")


if __name__ == "__main__":
    unittest.main()
