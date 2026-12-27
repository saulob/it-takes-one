"""Report ITB-NE4NAD: the 0.2.0 catalog named one script twice, in two cases, so a Linux folder lacked one of them and the mod
could not be installed. Synthetic installs in case-sensitive folders, the catalog's generator, and every real version at hand."""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

import case_setup
from helpers import REAL_GAMES, ROOT, TARGET_SCRIPT, common, folder_result, install_profile, isolated_dir
from launcher_setup import LauncherCase, backend
from report_setup import shown_report
from test_real_installs import stats

import api_surface
import game_versions
import make_api_surface

FOLK, OTHER = "Cake/LevelSpecific/SnowGlobe/SnowFolk", "Cake/LevelSpecific/SnowGlobe/Snowfolk"
NAME = "ConnectedHeightSplineComponent.as"
RIGHT, WRONG = f"{FOLK}/{NAME}", f"{OTHER}/{NAME}"
MEMBERS = ["BaseWidth", "GetNextSpline", "bAutoJump", "bIsGap"]
FINGERPRINT = "364122b5890b6c6098fe"
SURFACE = json.loads((ROOT / "config" / "api_surface.json").read_bytes())
MANIFEST = json.loads((ROOT / "mod" / "manifest.json").read_bytes())
OLD_MESSAGE = f"Could not install the mod. {NAME} changed in this version of the game."
OLD_PROBLEM = f"original script lacks: {WRONG}"


def script(members=MEMBERS):
    return "class UConnectedHeightSplineComponent\r\n{\r\n" + "".join(f"\tfloat {name};\r\n" for name in members) + "}\r\n"


def exact_only(root, rel, _listings=None):
    """The lookup of 0.2.0: the one path as written."""
    return root / rel if (root / rel).is_file() else None


class CaseTests(LauncherCase):
    def setUp(self):
        super().setUp()
        self.scripts = self.game / "Nuts/Script"
        self.folder = case_setup.sensitive(self.scripts / "Cake/LevelSpecific/SnowGlobe")
        self.write(RIGHT, script())
        self.digest = api_surface.script_digest(self.scripts / RIGHT)

    def write(self, rel, text):
        (self.scripts / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.scripts / rel).write_bytes(text.encode())

    def catalog(self, duplicated=False, digest=None):
        entry = {"known": [digest or self.digest], "members": MEMBERS}
        scripts = {RIGHT: entry, **({WRONG: {"known": entry["known"], "members": []}} if duplicated else {})}
        common.write_json(api_surface.SURFACE, {"schema": 2, "apis": {}, "scripts": scripts})

    def inspect(self):
        return game_versions.inspect(self.game)

    def test_the_released_function_refuses_a_complete_folder_with_the_duplicated_catalog(self):
        with isolated_dir("released") as base:
            release = case_setup.released(base)
            shipped = json.loads((release / "config/api_surface.json").read_bytes())["scripts"]
            spec = importlib.util.spec_from_file_location("released_surface", release / "tools/api_surface.py")
            old = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(old)
        entries = {rel: {**shipped[rel], "known": [self.digest]} for rel in (RIGHT, WRONG)}
        self.assertEqual((shipped[RIGHT]["known"], shipped[WRONG]["known"]), ([FINGERPRINT], [FINGERPRINT]))
        self.assertEqual((shipped[RIGHT]["members"], shipped[WRONG]["members"]), (MEMBERS, []))
        self.assertEqual(old.script_differences({"scripts": entries}, self.game), ([], [WRONG]))

    def test_the_exact_lookup_of_0_2_0_stops_the_installation(self):
        self.catalog(duplicated=True)
        with mock.patch.object(api_surface, "locate_script", exact_only):
            report = self.inspect()
            self.assertEqual((report["patches"]["failed"], report["patches"]["applied"]), ([], 1))
            self.assertEqual(report["problems"], [f"original script is missing: {WRONG}"])
            self.refused(kind="unknown")
        self.assertIsNone(self.layout.overlay.read())

    def test_the_duplicated_catalog_installs_once_names_are_resolved(self):
        self.catalog(duplicated=True)
        report = self.inspect()
        self.assertEqual((report["compatible"], report["problems"], report["scripts_missing"]), (True, [], []))
        self.assertEqual(report["scripts_renamed"], [f"{WRONG} is {RIGHT}"])
        self.install()
        self.assertEqual(self.layout.overlay.read()["mod_version"], common.MOD_VERSION)
        self.assertIn(f"original script under a name in another case: {WRONG} is {RIGHT}", self.log_text())

    def test_the_consolidated_catalog_finds_the_script_and_its_fingerprint(self):
        self.catalog()
        report = self.inspect()
        self.assertEqual((report["compatible"], report["scripts_changed"], report["scripts_missing"], report["scripts_renamed"]), (True, [], [], []))
        self.assertNotEqual(self.install()["mode"], "unchanged")
        self.assertEqual(self.install()["mode"], "unchanged")

    def test_a_script_that_is_absent_still_blocks_and_is_called_absent(self):
        self.catalog()
        (self.scripts / RIGHT).unlink()
        report = self.inspect()
        self.assertEqual(report["problems"], [f"original script is missing: {RIGHT}"])
        self.assertEqual(report["reason"], f"{NAME} is missing from the game folder. Verify the game files, then try again.")
        self.refused(kind="unknown")

    def test_each_member_the_mod_uses_still_blocks_when_it_is_gone(self):
        for member in MEMBERS:
            with self.subTest(member):
                self.write(RIGHT, script([name for name in MEMBERS if name != member]))
                self.catalog()
                report = self.inspect()
                self.assertEqual(report["problems"], [f"original script lacks: {RIGHT}: {member}"])
                self.assertEqual(report["reason"], f"{NAME} changed in this version of the game.")
                self.refused(kind="unknown")

    def test_an_unknown_fingerprint_is_told_and_passes_only_with_every_member(self):
        self.catalog(digest="0" * api_surface.DIGITS)
        report = self.inspect()
        self.assertEqual((report["compatible"], report["scripts_changed"]), (True, [RIGHT]))

    def test_two_different_files_under_one_name_are_refused(self):
        self.catalog()
        self.write(WRONG, script(["BaseWidth"]))
        report = self.inspect()
        self.assertEqual(report["problems"], [f"original script is ambiguous: {RIGHT}: {RIGHT}, {WRONG}"])
        self.assertEqual(report["reason"], f"{NAME} is in the game folder more than once, under names that differ only in case. Remove the extra copy.")
        self.refused(kind="unknown")

    def test_two_equal_files_are_one_script_and_the_exact_name_wins(self):
        self.write(WRONG, script())
        for rel in (RIGHT, WRONG):
            self.assertEqual(api_surface.locate_script(self.scripts, rel).relative_to(self.scripts).as_posix(), rel)

    def test_names_that_differ_by_more_than_case_are_not_found(self):
        for rel in (f"{FOLK}s/{NAME}", f"{FOLK}/Connected.as", f"Cake/{NAME}"):
            self.assertIsNone(api_surface.locate_script(self.scripts, rel), rel)

    def test_a_path_that_is_no_script_path_or_leaves_the_folder_is_refused(self):
        outside = "../../Binaries/Win64/ItTakesTwo.exe"
        for rel in ("", outside, "..", f"/{RIGHT}", f"C:/{RIGHT}", RIGHT.replace("/", "\\"), f"Cake//{NAME}", f"./{RIGHT}"):
            with self.subTest(rel), self.assertRaises(api_surface.InvalidScriptPath):
                api_surface.locate_script(self.scripts, rel)
        common.write_json(api_surface.SURFACE, {"schema": 2, "apis": {}, "scripts": {outside: {"known": [], "members": []}}})
        self.assertEqual(self.inspect()["problems"], [f"original script path is invalid: {outside}"])

    def test_a_script_that_cannot_be_read_is_not_called_changed(self):
        self.catalog()

        def denied(_path):
            raise PermissionError(13, "denied")
        with mock.patch.object(api_surface, "script_digest", denied):
            report = self.inspect()
        self.assertEqual(report["problems"], [f"original script cannot be read: {RIGHT}: PermissionError"])
        self.assertEqual(report["reason"], f"{NAME} could not be read. Check the permissions of the game folder.")

    def test_a_patched_script_under_another_case_is_not_called_missing(self):
        self.catalog()
        target = self.scripts / TARGET_SCRIPT
        files = {path.name: path.read_bytes() for path in target.parent.iterdir()}
        shutil.rmtree(target.parent)
        case_setup.sensitive(target.parent)
        files[target.name.lower()] = files.pop(target.name)
        for name, data in files.items():
            (target.parent / name).write_bytes(data)
        report = self.inspect()
        self.assertEqual(report["reason"], f"{target.name} is in the game folder only under a name in another case. Verify the game files, then try again.")
        self.assertEqual(report["scripts_renamed"], [f"Nuts/Script/{TARGET_SCRIPT} is Nuts/Script/{TARGET_SCRIPT.replace(target.name, target.name.lower())}"])

    def test_the_report_of_a_failed_first_installation_keeps_version_and_profile(self):
        self.catalog()
        (self.scripts / RIGHT).unlink()
        failure = self.refused(kind="unknown")
        self.log.write(f"error: {failure.message}")
        text = shown_report(self.layout)
        compatibility = f"rules {game_versions.RULES}; patches: 1 total, 1 applied, .*original script is missing: {re.escape(RIGHT)}"
        for field, value in (("Script profile", "test-profile"), ("Game version", "Steam build 26237470"), ("Game build", "Steam build 26237470"), ("Script compatibility", compatibility)):
            self.assertRegex(text, rf"(?m)^{field} +{value}")


class CatalogTests(unittest.TestCase):
    def test_the_shipped_entry_keeps_its_name_fingerprint_and_members(self):
        found = {rel: used for rel, used in SURFACE["scripts"].items() if rel.casefold() == RIGHT.casefold()}
        self.assertEqual(found, {RIGHT: {"known": [FINGERPRINT], "members": MEMBERS}})

    def test_no_shipped_path_is_spelled_two_ways(self):
        paths = list(SURFACE["scripts"]) + [entry["path"].removeprefix("Nuts/Script/") for entry in MANIFEST["patches"]]
        spellings: dict[str, set[str]] = {}
        for path in paths:
            parts = path.split("/")
            for count in range(1, len(parts) + 1):
                spelled = "/".join(parts[:count])
                spellings.setdefault(spelled.casefold(), set()).add(spelled)
        self.assertEqual([sorted(found) for found in spellings.values() if len(found) > 1], [])
        self.assertEqual(len({path.casefold() for path in paths}), len(paths))


class GeneratorTests(unittest.TestCase):
    """The real generator over small game folders; only the analysis of the mod's scripts is given to it."""
    IMPORTED = f"Cake.LevelSpecific.SnowGlobe.Snowfolk.{NAME[:-3]}"

    def setUp(self):
        directory = isolated_dir("generator")
        self.temp = directory.__enter__()
        self.addCleanup(directory.__exit__, None, None, None)

    def game(self, name, folder, members):
        root = self.temp / name
        scripts = case_setup.sensitive(root / "Nuts/Script")
        (scripts / folder).mkdir(parents=True)
        (scripts / folder / NAME).write_bytes(script(members).encode())
        return root

    def export(self, games, modules={"Nuts/Script/ItTakesOne/Ito.as": f"import {IMPORTED};\nimport ItTakesOne.Ito;\n"}):
        def model(game, _modules):
            found = next((game / "Nuts/Script").rglob(NAME)).relative_to(game).as_posix()
            return mock.Mock(types={"UConnected": mock.Mock(module=found)}), {}, None

        def accesses(found, _modules, _added):
            return [mock.Mock(verdict="proven", detail="declared on UConnected", receiver="UConnected", member=member) for member in MEMBERS]
        written = {}
        with mock.patch.object(make_api_surface.api_check, "own_module_sources", lambda: modules), mock.patch.object(make_api_surface.api_check, "build_model", model), \
                mock.patch.object(make_api_surface.api_check, "mod_accesses", accesses), mock.patch.object(make_api_surface.api_check, "manifest_patches", lambda _game: []), \
                mock.patch.object(api_surface, "declarations", lambda _binds: {}), mock.patch.object(make_api_surface, "write_json", lambda _path, value: written.update(value)):
            make_api_surface.export(games)
        return json.dumps(written["scripts"]), written["scripts"]

    def test_an_import_in_another_case_and_a_declaration_become_one_entry(self):
        games = [self.game("one", FOLK, MEMBERS)]
        text, scripts = self.export(games)
        self.assertEqual(list(scripts), [RIGHT])
        self.assertEqual(scripts[RIGHT]["members"], MEMBERS)
        self.assertEqual(scripts[RIGHT]["known"], [api_surface.script_digest(games[0] / "Nuts/Script" / RIGHT)])
        self.assertEqual(self.export(games)[0], text)

    def test_versions_that_really_differ_in_case_share_one_entry(self):
        games = [self.game("one", FOLK, MEMBERS), self.game("two", OTHER, [*MEMBERS, "Extra"])]
        digests = {api_surface.script_digest(games[0] / "Nuts/Script" / RIGHT), api_surface.script_digest(games[1] / "Nuts/Script" / WRONG)}
        for order in (games, games[::-1]):
            _text, scripts = self.export(order)
            self.assertEqual(list(scripts), [RIGHT])
            self.assertEqual((scripts[RIGHT]["members"], set(scripts[RIGHT]["known"])), (MEMBERS, digests))

    def test_two_different_files_under_one_name_stop_the_generator(self):
        game = self.game("one", FOLK, MEMBERS)
        (game / "Nuts/Script" / OTHER).mkdir()
        (game / "Nuts/Script" / WRONG).write_bytes(script(["Extra"]).encode())
        with self.assertRaises(api_surface.AmbiguousScript):
            self.export([game])


class RealVersionTests(unittest.TestCase):
    """Every real version at hand. On Linux these are replicas with the names of the real files (case_setup.pack)."""
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        directory = isolated_dir("versions")
        cls.temp = directory.__enter__()
        cls.addClassCleanup(directory.__exit__, None, None, None)
        bundle = os.environ.get("ITO_ITB_BUNDLE")
        if bundle:
            cls.games = case_setup.unpack(Path(bundle), cls.temp)
        else:
            cls.games = [game for game in REAL_GAMES if (game / install_profile.EXE).is_file()]
        if not cls.games:
            raise unittest.SkipTest("game not installed")
        cls.release = case_setup.released(cls.temp / "release")
        cls.case_sensitive = bool(bundle)
        cls.profiles = {game: install_profile.detect(game)["profile"] for game in cls.games}

    def setUp(self):
        directory = isolated_dir("versions_test")
        self.launchers = directory.__enter__()
        self.addCleanup(directory.__exit__, None, None, None)
        self.events = []
        patches = [mock.patch.object(backend, "optimize_start"), mock.patch.object(backend, "original_saves", lambda _game: None), mock.patch.object(backend, "MAX_ROOT", 1000),
                   mock.patch.object(backend, "emit", lambda event, **values: self.events.append((event, values)))]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def old_install(self, root, game):
        done = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tests/released_install.py"), str(self.release), str(root), str(game)],
                              capture_output=True, text=True, encoding="utf-8", timeout=600, stdin=subprocess.PIPE, **case_setup.HIDDEN)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return json.loads(done.stdout.splitlines()[-1])

    def test_every_version_is_among_the_folders(self):
        every = {profile["id"] for profile in common.load_profiles()["profiles"]}
        missing = every - set(self.profiles.values())
        if missing:
            self.skipTest(f"no folder of {', '.join(sorted(missing))}: give every version with -Game")

    def test_every_version_spells_its_files_as_the_catalog_and_the_patches_do(self):
        modules = [path.read_text(encoding="utf-8") for path in (ROOT / "mod/Script/ItTakesOne").glob("*.as")]
        imported = {f"{module.replace('.', '/')}.as" for text in modules for module in re.findall(r"^\s*import\s+([\w.]+)\s*;", text, re.M) if not module.startswith("ItTakesOne.")}
        for game in self.games:
            with self.subTest(self.profiles[game]):
                scripts = game / "Nuts/Script"
                on_disk = {rel.removeprefix("Nuts/Script/") for rel in case_setup.script_files(game)}
                self.assertEqual(len({rel.casefold() for rel in on_disk}), len(on_disk), "two files differ only in case")
                named = [*SURFACE["scripts"], *[entry["path"].removeprefix("Nuts/Script/") for entry in MANIFEST["patches"]]]
                self.assertEqual([rel for rel in named if rel not in on_disk], [])
                listings = {}
                self.assertEqual([rel for rel in sorted(imported) if not api_surface.locate_script(scripts, rel, listings)], [])

    def test_the_failure_of_0_2_0_is_gone_and_the_installation_completes(self):
        for game in self.games:
            profile = self.profiles[game]
            with self.subTest(profile), folder_result([game], "INSTALLED") as result:
                before, root = stats(game), self.launchers / profile
                old = self.old_install(root, game)
                self.assertEqual(old["version"], "0.2.0")
                text = Path(old["log"]).read_text(encoding="utf-8")
                total = len(MANIFEST["patches"])
                self.assertIn(f"patches: {total} total, {total} applied", text)
                layout = backend.Layout(root)
                log = backend.Log(backend.reserve_log(layout.logs, "launcher"))
                if self.case_sensitive:
                    self.assertEqual(old["message"], OLD_MESSAGE)
                    self.assertIn(OLD_PROBLEM, text)
                    self.assertIsNone(layout.overlay.read())
                else:
                    self.assertEqual(old["message"], "")
                    self.assertEqual(layout.overlay.read()["mod_version"], "0.2.0")
                layout.saves.mkdir(parents=True, exist_ok=True)
                (layout.saves / "Kept.Nuts").write_bytes(b"campaign of before")
                report = game_versions.inspect(game)
                self.assertEqual((report["profile"], report["compatible"], report["problems"], report["scripts_renamed"]), (profile, True, [], []))
                backend.install(layout, game, log)
                state = layout.overlay.read()
                self.assertEqual((state["mod_version"], state["patches"]["applied"], state["patches"]["failed"]), (common.MOD_VERSION, total, 0))
                self.assertEqual(layout.overlay.problems(state), [])
                backend.install(layout, game, log, explicit=True)


                def stopped(step):
                    if step == "new pak in place":
                        raise RuntimeError(step)
                backend.uninstall(layout, log)
                with self.assertRaises(RuntimeError):
                    backend.install(layout, game, log, fault=stopped)
                self.assertIsNone(layout.overlay.read())
                backend.install(layout, game, log)
                self.assertEqual(layout.overlay.problems(layout.overlay.read()), [])
                self.assertFalse(layout.overlay.work.exists())
                self.assertEqual((layout.saves / "Kept.Nuts").read_bytes(), b"campaign of before")
                self.assertEqual(stats(game), before)
                result.detail = f"0.2.0 {'refused it as reported' if old['message'] else 'installed it'}, {common.MOD_VERSION} installed {total} patches"

    def test_the_steam_version_is_detected_and_named(self):
        steam = [game for game in self.games if install_profile.steam_buildid(game)]
        if not steam:
            self.skipTest("no Steam folder among the game folders")
        layout = backend.Layout(self.launchers / "detect")
        log = backend.Log(backend.reserve_log(layout.logs, "launcher"))
        if self.case_sensitive:
            clean = {name: value for name, value in os.environ.items() if not name.startswith(("XDG_", "STEAM_"))}
            with mock.patch.dict(os.environ, {**clean, "HOME": str(steam[0].parents[5])}, clear=True):
                backend.detect(layout, log)
        else:
            backend.detect(layout, log, steam[0])
        found = [values for event, values in self.events if event == "candidate"]
        self.assertEqual([(os.path.samefile(values["path"], steam[0]), values["problem"]) for values in found], [(True, "")])
        self.assertEqual(found[0]["buildid"], install_profile.steam_buildid(steam[0]))


if __name__ == "__main__":
    unittest.main()
