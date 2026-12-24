"""Precompiled scripts: the format, the references of the game's native functions and what makes a generated cache safe to load."""
import struct
import unittest

import script_cache_builder as made
from helpers import REAL_FOLDERS, install_profile, programs
import script_cache as sc

GAME = {"Vino.Example.Base": "class UBase {}", "Rice.Menu": "class UMenu {}"}
OWN = {"ItTakesOne.ItoLog": 'return "prepared 0123456789ab";'}


class FormatTests(unittest.TestCase):
    def test_a_cache_is_read_to_its_last_byte(self):
        read = sc.parse(made.cache(GAME))
        self.assertEqual(list(read.modules), list(GAME))
        self.assertEqual({kind: len(entries) for kind, entries in read.maps.items()}, dict.fromkeys(sc.KINDS, made.PER_KIND))
        self.assertEqual(len(read.guids), 4 * len(GAME))
        self.assertIn(made.guid("Rice.Menu::Run"), read.guid_set())

    def test_damaged_and_foreign_files_are_refused(self):
        data = made.cache(GAME)
        for name, broken in (("empty", b""), ("cut", data[:-1]), ("cut in a script", data[:200]), ("longer", data + b"\0"), ("other format", struct.pack("<I", 5) + data[4:]),
                             ("noise", bytes(range(256)) * 4)):
            with self.subTest(name), self.assertRaises(sc.FormatError):
                sc.parse(broken)

    def test_module_names(self):
        self.assertEqual(sc.module_name("Nuts/Script/Rice/PauseMenu/PauseMenu.as"), "Rice.PauseMenu.PauseMenu")


class NativeReferenceTests(unittest.TestCase):
    def setUp(self):
        few = made.few_references()
        few.__enter__()
        self.addCleanup(few.__exit__, None, None, None)
        self.original = sc.parse(made.cache(GAME))

    def test_the_program_names_its_references_by_kind(self):
        native = sc.native_references(made.program(), self.original)
        self.assertEqual({kind: len(ids) for kind, ids in native.items()}, dict.fromkeys(sc.KINDS, made.PER_KIND))
        for kind in sc.KINDS:
            self.assertLessEqual(native[kind], self.original.maps[kind].keys())

    def test_a_program_that_cannot_be_read_is_not_supported(self):
        other = {**made.ORIGINAL_IDS, "functions": 0x7FFF00000000}
        for name, program in (("no program", b"text"), ("encrypted", made.program(kinds=())), ("one kind missing", made.program(kinds=("types", "globals", "properties"))),
                              ("of another game version", made.program(other)), ("partly unreadable", made.program(unreadable=1))):
            with self.subTest(name), self.assertRaises(sc.Unsupported):
                sc.native_references(program, self.original)


class CompletionTests(unittest.TestCase):
    def setUp(self):
        few = made.few_references()
        few.__enter__()
        self.addCleanup(few.__exit__, None, None, None)
        self.original = sc.parse(made.cache(GAME))
        self.native = sc.native_references(made.program(), self.original)

    def generated(self, scripts=None, **kwargs):
        return sc.parse(made.cache(scripts or {**GAME, "Rice.Menu": "class UMenu { int Solo; }", **OWN}, shift=0x5000_0000_0000, **kwargs))

    def problems(self, finished, own=("ItTakesOne.ItoLog",), patched=("Rice.Menu",)):
        return sc.problems(finished, self.original, self.native, set(own), set(patched))

    def test_a_generated_cache_gets_every_native_reference_and_no_native_function(self):
        generated = self.generated()
        self.assertTrue(self.native["types"].isdisjoint(generated.maps["types"]))
        self.assertTrue(generated.guid_set() & self.original.guid_set(), "unchanged functions keep their GUID")
        finished = sc.parse(sc.complete(generated, self.original, self.native))
        self.assertEqual(self.problems(finished), [])
        self.assertEqual(finished.modules, generated.modules)
        for kind in sc.NEEDED:
            self.assertLessEqual(self.native[kind], finished.maps[kind].keys())
            self.assertEqual({identity: finished.maps[kind][identity] for identity in generated.maps[kind]}, generated.maps[kind])
        self.assertTrue(finished.guid_set().isdisjoint(self.original.guid_set()))
        self.assertEqual(len(finished.guid_set()), len(generated.guid_set()))

    def test_only_guids_and_added_entries_differ(self):
        generated = self.generated()
        data = bytearray(sc.complete(generated, self.original, self.native))
        for at in generated.guids:
            data[at:at + 16] = generated.data[at:at + 16]
        self.assertEqual(bytes(data[:generated.starts["types"]]), generated.data[:generated.starts["types"]])

    def test_the_added_references_need_no_script(self):
        finished = sc.parse(sc.complete(self.generated(), self.original, self.native))
        for kind in sc.NEEDED:
            for identity in self.native[kind]:
                self.assertTrue(finished.maps[kind][identity].plain, kind)

    def test_references_of_two_kinds_never_share_an_id(self):
        generated = sc.parse(made.cache({**GAME, **OWN}, {**made.ORIGINAL_IDS, "types": made.ORIGINAL_IDS["globals"], "functions": 0x7000, "globals": 0x9000}))
        with self.assertRaises(sc.FormatError):
            sc.complete(generated, self.original, self.native)

    def test_the_original_scripts_are_never_taken_for_the_mods(self):
        originals_again = sc.parse(sc.complete(self.generated(GAME), self.original, self.native))
        self.assertEqual(len(self.problems(originals_again)), 2, "no script of the mod, and the patched one is the original")
        without_one = self.generated({"Rice.Menu": "class UMenu { int Solo; }", **OWN})
        self.assertIn("missing", self.problems(sc.parse(sc.complete(without_one, self.original, self.native)))[0])

    def test_an_incomplete_cache_is_refused(self):
        found = self.problems(self.generated())
        self.assertEqual(len(found), 4)
        self.assertIn("a function would still run its original native version", found)


@unittest.skipUnless(all((folder / install_profile.EXE).is_file() for folder in REAL_FOLDERS), "game not installed")
class RealVersionTests(unittest.TestCase):
    """The scripts and the program of every version at hand, also of equal versions with another executable, only read. The original cache with other ids stands in for a generated one."""

    def test_each_version_is_completed_or_says_that_it_cannot_be(self):
        for game in programs(REAL_FOLDERS):
            with self.subTest(str(game)):
                data = (game / "Nuts/Script/PrecompiledScript.Cache").read_bytes()
                original = sc.parse(data)
                self.assertGreater(len(original.modules), 5000)
                program = (game / install_profile.EXE).read_bytes()
                try:
                    native = sc.native_references(program, original)
                except sc.Unsupported as error:
                    print(f"{game.name}: {error}")
                    continue
                self.assertGreater(min(map(len, native.values())), 5000)
                moved = bytearray(data)
                for kind in sc.NEEDED:
                    at = original.starts[kind] + 4
                    for number, (identity, entry) in enumerate(original.maps[kind].items()):
                        if number % 2:
                            moved[at:at + 8] = struct.pack("<Q", identity ^ 0x7000_0000_0000)
                        at += 8 + len(entry.data)
                generated = sc.parse(bytes(moved))
                self.assertTrue(sc.problems(generated, original, native, set(), set()))
                finished = sc.parse(sc.complete(generated, original, native))
                self.assertEqual(sc.problems(finished, original, native, set(), set()), [])
                self.assertEqual(finished.modules, original.modules)


if __name__ == "__main__":
    unittest.main()
