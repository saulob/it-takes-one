"""Brings back, in a copy, each way report ITB-NE4NAD could return and expects the named test to fail on it."""
import concurrent.futures
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import case_setup
from helpers import ROOT, isolated_dir

SURFACE, CHECKER, GENERATOR, REPORT = "config/api_surface.json", "tools/api_surface.py", "tools/make_api_surface.py", "tools/bug_report.py"
ENTRY = '"Cake/LevelSpecific/SnowGlobe/SnowFolk/ConnectedHeightSplineComponent.as": {'
DUPLICATE = ('"Cake/LevelSpecific/SnowGlobe/Snowfolk/ConnectedHeightSplineComponent.as": {"known": ["364122b5890b6c6098fe"], "members": []},\n    ' + ENTRY)
MEMBER = '        "bAutoJump",\n        "bIsGap"\n'
# (what is broken, file, text, replacement, test that has to fail)
MUTATIONS = (
    ("the 0.2.0 catalog with both names is back", SURFACE, ENTRY, DUPLICATE, "test_no_shipped_path_is_spelled_two_ways"),
    ("the catalog spells the folder as the imports do", SURFACE, ENTRY, ENTRY.replace("SnowFolk", "Snowfolk"), "test_the_shipped_entry_keeps_its_name_fingerprint_and_members"),
    ("a member is lost from the catalog", SURFACE, MEMBER, '        "bAutoJump"\n', "test_the_shipped_entry_keeps_its_name_fingerprint_and_members"),
    ("the fingerprint is lost from the catalog", SURFACE, '"364122b5890b6c6098fe"', '"00000000000000000000"', "test_the_shipped_entry_keeps_its_name_fingerprint_and_members"),
    ("names are looked up as written again", CHECKER, "    listings = {} if listings is None else listings\n",
     "    return root / rel if (root / rel).is_file() else None\n", "test_the_duplicated_catalog_installs_once_names_are_resolved"),
    ("the scripts are not validated", CHECKER, 'for rel, used in surface["scripts"].items():', "for rel, used in {}.items():",
     "test_a_script_that_is_absent_still_blocks_and_is_called_absent"),
    ("an absent script is accepted", CHECKER, '                troubles.append(("missing", rel, ""))\n', "", "test_a_script_that_is_absent_still_blocks_and_is_called_absent"),
    ("members are not checked", CHECKER, "if not has_member(text, name)]", "if False]", "test_each_member_the_mod_uses_still_blocks_when_it_is_gone"),
    ("one of two different files is taken", CHECKER, "if len(files) > 1 and len({sha256_of(path) for path in files.values()}) > 1:", "if False:",
     "test_two_different_files_under_one_name_are_refused"),
    ("a path may leave the folder", CHECKER, 'any(part in ("", ".", "..") for part in parts)', "False", "test_a_path_that_is_no_script_path_or_leaves_the_folder_is_refused"),
    ("the generator writes an import as it is spelled", GENERATOR, "actual = on_disk(game, rel, listings)\n", "actual = rel if (game / api_surface.SCRIPTS / rel).parent.parent.is_dir() else None\n",
     "test_an_import_in_another_case_and_a_declaration_become_one_entry"),
    ("versions in another case get two entries", GENERATOR, "spellings.setdefault(rel.casefold(), set()).add(rel)", "spellings.setdefault(rel, set()).add(rel)",
     "test_versions_that_really_differ_in_case_share_one_entry"),
    ("the report forgets the failed attempt", REPORT, "if source.game else launcher_facts(raw)", "if source.game else {}",
     "test_the_report_of_a_failed_first_installation_keeps_version_and_profile"),
)
SUITE = ["test_itb_ne4nad.CaseTests", "test_itb_ne4nad.CatalogTests", "test_itb_ne4nad.GeneratorTests"]
WORKERS = 2


class MutationTests(unittest.TestCase):
    maxDiff = None

    @staticmethod
    def copy(base, number, release):
        root = base / f"copy{number}"
        (base / f"temp{number}").mkdir()
        shutil.copytree(ROOT / "config", root / "config", ignore=shutil.ignore_patterns("local.json"))
        shutil.copytree(ROOT / "mod", root / "mod")
        for folder in ("tools", "tests"):
            shutil.copytree(ROOT / folder, root / folder, ignore=lambda path, names: [name for name in names if not name.endswith(".py")])
        return root, release

    @staticmethod
    def run_tests(root, release, tests):
        temp = str(root.with_name(root.name.replace("copy", "temp")))
        environment = {**os.environ, "TEMP": temp, "TMP": temp, "TMPDIR": temp, "ITO_ITB_RELEASE": str(release)}
        environment.pop("ITO_ITB_BUNDLE", None)
        done = subprocess.run([sys.executable, "-I", "-B", "-u", str(root / "tests/run.py"), *tests], cwd=root, env=environment,
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90, stdin=subprocess.DEVNULL, **case_setup.HIDDEN)
        return done.returncode, done.stdout + done.stderr

    def survivors(self, copy, mutations):
        root, release = copy
        code, output = self.run_tests(root, release, SUITE)
        if code or "skipped=" in output:
            return [f"the tests do not pass in the unbroken copy\n{output[-2500:]}"]
        found = []
        for title, file, old, new, test in mutations:
            path = root / file
            good = path.read_text(encoding="utf-8")
            if good.count(old) != 1:
                found.append(f"{title}: its text is there {good.count(old)} times in {file}")
                continue
            path.write_text(good.replace(old, new), encoding="utf-8", newline="\n")
            code, output = self.run_tests(root, release, SUITE)
            path.write_text(good, encoding="utf-8", newline="\n")
            if code == 0 or f"FAIL: {test}" not in output and f"ERROR: {test}" not in output or "Error: Failed to import" in output:
                found.append(f"{title}: {test} did not fail\n{output[-800:]}")
        return found

    def test_every_break_is_noticed(self):
        with isolated_dir("case_mutations") as base:
            release = case_setup.released(base / "release")
            with concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
                copies = [self.copy(base, number, release) for number in range(WORKERS)]
                work = [pool.submit(self.survivors, copy, MUTATIONS[number::WORKERS]) for number, copy in enumerate(copies)]
                problems = [problem for job in work for problem in job.result()]
        print(f"counterproofs: {len(MUTATIONS) - len(problems)} of {len(MUTATIONS)} detected")
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
