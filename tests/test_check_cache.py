import os
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import ROOT, isolated_dir

import api_check
import check_cache
from test_api_check import synthetic_game

MOD_REL = "Nuts/Script/ItTakesOne/ItoThing.as"
MOD_TEXT = "class UItoThing : UObject\n{\n\tvoid Run(AHazeActor Actor)\n\t{\n\t\tActor.IsActorDisabled();\n\t}\n}\n"


class CacheStoreTests(unittest.TestCase):
    def setUp(self):
        self._dir = isolated_dir("checkcache")
        self.root = self._dir.__enter__()
        self.cache = self.root / "cache"
        self.game = self.root / "game"
        self.game.mkdir()
        self._env = mock.patch.dict(os.environ, {"ITO_CACHE": str(self.cache)})
        self._env.start()
        check_cache._memory.clear()

    def tearDown(self):
        self._env.stop()
        check_cache._memory.clear()
        self._dir.__exit__(None, None, None)

    def test_a_value_is_returned_only_for_its_exact_key(self):
        key = check_cache.key("a", "b")
        self.assertNotEqual(key, check_cache.key("a", "c"))
        self.assertNotEqual(check_cache.key("ab"), check_cache.key("a", "b"))
        check_cache.store("kind", key, self.game, {"x": {1, 2}})
        value = check_cache.load("kind", key, self.game)
        self.assertEqual(value, {"x": {1, 2}})
        value["x"].add(3)
        self.assertEqual(check_cache.load("kind", key, self.game), {"x": {1, 2}}, "every load is a fresh copy")
        check_cache._memory.clear()
        self.assertEqual(check_cache.load("kind", key, self.game), {"x": {1, 2}})
        self.assertIsNone(check_cache.load("kind", check_cache.key("a", "c"), self.game))
        self.assertIsNone(check_cache.load("other", key, self.game))

    def test_unreadable_entries_are_misses(self):
        key = check_cache.key("x")
        check_cache.store("kind", key, self.game, 1)
        check_cache._memory.clear()
        for entry in self.cache.glob("kind-*.pickle"):
            entry.write_bytes(b"not a pickle")
        self.assertIsNone(check_cache.load("kind", key, self.game))

    def test_disabled_or_inside_the_repository_writes_nothing(self):
        for value in ("off", str(ROOT / "cache"), str(ROOT)):
            with self.subTest(value), mock.patch.dict(os.environ, {"ITO_CACHE": value}):
                self.assertIsNone(check_cache.folder())
                check_cache.store("kind", check_cache.key("y"), self.game, 1)
                self.assertIsNone(check_cache.load("kind", check_cache.key("y"), self.game))
        self.assertFalse((ROOT / "cache").exists())
        self.assertFalse(self.cache.exists())

    def test_groups_of_removed_games_are_dropped_and_each_kind_keeps_its_newest(self):
        gone = self.root / "gone"
        gone.mkdir()
        check_cache.store("kind", check_cache.key("old"), gone, 1)
        gone.rmdir()
        keys = [check_cache.key(str(index)) for index in range(check_cache.KEEP + 2)]
        for index, key in enumerate(keys):
            check_cache.store("kind", key, self.game, index)
            os.utime(next(self.cache.glob(f"kind-{check_cache.group_of(self.game)}-{key[:40]}.pickle")),
                     ns=(time.time_ns() + index * 10**9,) * 2)
        check_cache.store("kind", keys[-1], self.game, len(keys) - 1)
        names = sorted(p.name for p in self.cache.glob("*.pickle"))
        self.assertEqual(len(names), check_cache.KEEP)
        self.assertFalse(any(check_cache.group_of(gone) in name for name in names))
        check_cache._memory.clear()
        self.assertEqual(check_cache.load("kind", keys[-1], self.game), len(keys) - 1)
        self.assertIsNone(check_cache.load("kind", keys[0], self.game))


class EvidenceKeyTests(unittest.TestCase):
    """The originals' evidence depends on the bindings, the originals, the lines patches add and the mod's
    declarations; a change inside a mod function body leaves it valid."""

    def setUp(self):
        self._dir = isolated_dir("checkcache_key")
        self.root = self._dir.__enter__()
        self.game = synthetic_game(self.root)
        self._env = mock.patch.dict(os.environ, {"ITO_CACHE": str(self.root / "cache")})
        self._env.start()

    def tearDown(self):
        self._env.stop()
        check_cache._memory.clear()
        self._dir.__exit__(None, None, None)

    def key(self, mod_text=MOD_TEXT, added=None, original_extra=""):
        sources = {p.relative_to(self.game).as_posix(): p.read_text(encoding="utf-8") + original_extra
                   for p in (self.game / "Nuts/Script").rglob("*.as")}
        sources[MOD_REL] = mod_text
        return api_check.evidence_key(self.game, sources, {MOD_REL: mod_text}, added or {})

    def test_what_changes_the_key(self):
        base = self.key()
        self.assertEqual(self.key(), base)
        self.assertEqual(self.key(MOD_TEXT.replace("Actor.IsActorDisabled();", "int Unused = 1;\n\t\tActor.IsActorDisabled();")), base)
        self.assertNotEqual(self.key(MOD_TEXT.replace("void Run(AHazeActor Actor)", "void Run(AHazeActor Actor, int Extra)")), base)
        self.assertNotEqual(self.key(MOD_TEXT + "\nclass UItoOther : UObject\n{\n}\n"), base)
        self.assertNotEqual(self.key(original_extra="\n// changed\n"), base)
        self.assertNotEqual(self.key(added={"Nuts/Script/Vino/Util/Wrapper.as": {3}}), base)
        binds = self.game / "Nuts/Script/Binds.Cache"
        binds.write_bytes(binds.read_bytes() + b"AActor\x00void Extra()\x00")
        self.assertNotEqual(self.key(), base)

    def test_cached_and_computed_models_judge_alike(self):
        modules = {MOD_REL: MOD_TEXT}
        with mock.patch.object(api_check, "final_sources", lambda game, mods, patched=None: (
                {**{p.relative_to(game).as_posix(): p.read_text(encoding="utf-8") for p in (game / "Nuts/Script").rglob("*.as")}, **mods}, {})):
            results = []
            for _ in range(2):
                check_cache._memory.clear()
                model, added, _ = api_check.build_model(self.game, modules)
                accesses = [(a.line, a.member, a.verdict, a.detail) for a in api_check.mod_accesses(model, modules, added)]
                calls = [(c.line, c.text(), c.verdict, c.detail) for c in api_check.mod_calls(model, modules, added)]
                state = {name: getattr(model, name) for name in api_check.MODEL_STATE + ("typed",)}
                results.append((accesses, calls, state))
            self.assertTrue(any((self.root / "cache").glob("model-*.pickle")))
            self.assertTrue(any((self.root / "cache").glob("calls-*.pickle")))
        self.assertEqual(results[0], results[1])
        self.assertTrue(results[0][0])


if __name__ == "__main__":
    unittest.main()
