import re
import shutil
import unittest

from helpers import REAL_GAME, ROOT, install_profile

import as_compile
import import_graph

S = "Nuts/Script"
BOOTS = "Cake.LevelSpecific.PlayRoom.SpaceStation.GravityBoots.GravityBootsComponent"
GRAVITY = f"{S}/ItTakesOne/ItoGravity.as"
BUILD_038_CHAIN = [
    "Vino.Audio.PhysMaterials.PhysicalMaterialAudio", "Cake.LevelSpecific.Garden.WallWalkingAnimal.WallWalkingAnimalComponent",
    "Cake.LevelSpecific.Garden.WallWalkingAnimal.WallWalkingAnimal", "Cake.Environment.GPUSimulations.PurpleGuckCleanableByWater",
    "Cake.LevelSpecific.Garden.WaterHose.WaterHoseComponent", "Cake.LevelSpecific.Garden.ControllablePlants.Seeds.SeedSprayerSystem",
    "Cake.LevelSpecific.Garden.ControllablePlants.ControllablePlantsComponent", "Cake.LevelSpecific.Garden.ControllablePlants.TurretPlant.TurretPlant",
    "ItTakesOne.ItoCoopTask", "ItTakesOne.ItoGravity", BOOTS, "Vino.Audio.Footsteps.AnimNotify_Footstep",
    "Vino.Audio.Footsteps.FootstepStatics", "Vino.Audio.Movement.PlayerMovementAudioComponent",
]


def scripts(**imports: str) -> dict[str, str]:
    return {f"{S}/{name}.as": "".join(f"import {m};\n" for m in found.split()) for name, found in imports.items()}


def add_import(text: str, module: str) -> str:
    return f"import {module};\n{text}"


class GraphTests(unittest.TestCase):
    def test_a_cycle_the_originals_lack_is_reported_with_its_chain_in_import_order(self):
        originals = scripts(A="B", B="", C="")
        final = scripts(A="B", B="C", C="A")
        self.assertEqual(import_graph.problems(final, originals), ["circular import: B imports [mod] C imports [mod] A imports B"])

    def test_a_module_that_imports_itself_is_a_cycle(self):
        self.assertEqual(import_graph.problems(scripts(A="A"), scripts(A="")), ["circular import: A imports [mod] A"])

    def test_a_cycle_the_originals_or_the_baseline_already_have_is_accepted(self):
        cyclic = scripts(A="B", B="A")
        self.assertEqual(import_graph.problems(cyclic, cyclic), [])
        self.assertEqual(import_graph.problems(cyclic, scripts(A="", B=""), cyclic), [])

    def test_a_new_import_that_widens_a_known_cycle_is_still_reported(self):
        known = scripts(A="B", B="A", C="")
        self.assertEqual(len(import_graph.problems(scripts(A="B", B="C", C="A"), known)), 1)

    def test_an_acyclic_graph_and_unknown_modules_are_silent(self):
        self.assertEqual(import_graph.problems(scripts(A="B Missing.Module", B="C", C=""), scripts(A="", B="", C="")), [])

    def test_module_names_ignore_case_as_the_engine_does(self):
        final = {f"{S}/Dir/Alpha.as": "import dir.beta;\n", f"{S}/Dir/Beta.as": "import DIR.ALPHA;\n"}
        found = import_graph.problems(final, {})
        self.assertEqual(found, ["circular import: Dir.Alpha imports [mod] Dir.Beta imports [mod] Dir.Alpha"])

    def test_a_function_import_from_a_module_is_not_a_module_import(self):
        final = {f"{S}/A.as": 'import void Touch() from "B";\n', f"{S}/B.as": "import A;\n"}
        self.assertEqual(import_graph.problems(final, {}), [])

    def test_deep_chains_do_not_hit_the_recursion_limit(self):
        final = {f"{S}/M{i}.as": f"import M{(i + 1) % 5000};\n" for i in range(5000)}
        self.assertEqual(len(import_graph.components(import_graph.graph(final)[0])), 1)

    def test_every_compile_runs_the_check_on_the_prepared_scripts_first(self):
        build = (ROOT / "tools" / "build.ps1").read_text(encoding="utf-8")
        self.assertLess(build.index("'import_graph.py'), '--game', $Game, '--prepared', $Prepared"), build.index("'check', '--prepared'"))
        self.assertIn("if ($graph.Code -ne 0) { Stop-Build", build)
        self.assertIn("Invoke-UnitModule 'test_import_graph'", (ROOT / "tools" / "test.ps1").read_text(encoding="utf-8"))


@unittest.skipUnless((REAL_GAME / install_profile.EXE).is_file(), "game not installed")
class GameGraphTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.originals = import_graph.original_sources(REAL_GAME)
        cls.final = import_graph.repository_sources(REAL_GAME)

    def variant(self, **changes) -> dict[str, str]:
        sources = dict(self.final)
        for name, module in changes.items():
            rel = f"{S}/ItTakesOne/{name}.as"
            sources[rel] = add_import(sources[rel], module)
        return sources

    def test_the_game_scripts_have_no_cycle(self):
        self.assertEqual(import_graph.components(import_graph.graph(self.originals)[0]), [])

    def test_the_working_tree_adds_no_cycle(self):
        self.assertEqual(import_graph.problems(self.final, self.originals), [])

    def test_the_g8c241_gravity_import_reproduces_the_build_038_cycle(self):
        found = import_graph.problems(self.variant(ItoGravity=BOOTS), self.originals)
        self.assertTrue(found)
        edges, names = import_graph.graph(self.variant(ItoGravity=BOOTS))
        cycle = next(c for c in import_graph.components(edges) if GRAVITY.lower() in c)
        self.assertLessEqual({n.lower() for n in BUILD_038_CHAIN}, {import_graph.module_name(names[rel]).lower() for rel in cycle})
        turret = next(p for p in found if p.startswith("circular import: Cake.LevelSpecific.Garden.ControllablePlants.TurretPlant.TurretPlant "))
        self.assertIn(" imports [mod] ItTakesOne.ItoCoopTask imports [mod] ItTakesOne.ItoGravity imports [mod] " + BOOTS
                      + " imports Vino.Audio.Footsteps.AnimNotify_Footstep imports Vino.Audio.Footsteps.FootstepStatics"
                      " imports Vino.Audio.PhysMaterials.PhysicalMaterialAudio imports Cake.LevelSpecific.Garden.WallWalkingAnimal.WallWalkingAnimalComponent", turret)
        self.assertTrue(turret.endswith(" imports Cake.LevelSpecific.Garden.ControllablePlants.TurretPlant.TurretPlant"))

    def test_the_boots_stay_out_of_the_modules_their_own_imports_reach(self):
        self.assertNotRegex(self.final[GRAVITY], r"(?m)^import\s+Cake\.LevelSpecific\.PlayRoom\.SpaceStation\.GravityBoots")
        self.assertTrue(import_graph.problems(self.variant(ItoCoopTask="ItTakesOne.ItoGravityBoots"), self.originals))
        self.assertTrue(import_graph.problems(self.variant(ItoSolo=BOOTS), self.originals))

    def test_the_layout_that_compiled_before_g8c241_is_accepted(self):
        self.assertEqual(import_graph.problems(self.variant(ItoCompanionCapability=BOOTS), self.originals), [])

    @unittest.skipUnless(shutil.which("git"), "git not available")
    def test_the_known_good_revision_adds_no_cycle(self):
        known = import_graph.known_good_sources(REAL_GAME, self.originals, as_compile.KNOWN_GOOD_REVISION)
        self.assertTrue(any(re.search(r"/ItTakesOne/Ito\w+\.as$", rel) for rel in known))
        self.assertEqual(import_graph.problems(known, self.originals), [])


if __name__ == "__main__":
    unittest.main()
