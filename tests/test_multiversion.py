"""Several versions of the game: the registry, the automatic choice, and one installation and one set of saves for all of them."""
import json
import re
import shutil
import unittest
from pathlib import Path
from unittest import mock

from helpers import ORIGINAL_TEXT, PATCHED_TEXT, ROOT, TARGET_SCRIPT, common, install_profile, patcher, prepare_game
from launcher_setup import BINDS, LauncherCase, backend, captured_output

import api_surface
import game_versions as versions
import make_api_surface

PROFILES = json.loads((ROOT / "config/profiles.json").read_bytes())
MANIFEST = json.loads((ROOT / "mod/manifest.json").read_bytes())
SCRIPT = f"Nuts/Script/{TARGET_SCRIPT}"
OLD_TEXT = "import Vino.Example.Older;\r\n" + ORIGINAL_TEXT
OLD_PATCHED = "import Vino.Example.Older;\r\n" + PATCHED_TEXT


class RegistryTests(unittest.TestCase):
    def test_every_profile_is_complete_and_unique(self):
        profiles = PROFILES["profiles"]
        for key in ("id", "label", "binds_sha256"):
            self.assertEqual(len({profile[key] for profile in profiles}), len(profiles), key)
        for profile in profiles:
            with self.subTest(profile["id"]):
                self.assertRegex(profile["id"], r"^(steam-\d+|win-\d{4}-\d{2}-\d{2})$")
                self.assertRegex(profile["label"], r"^(Steam build \d+|Version \d+\.\d+\.\d+\.\d+ \([A-Z][a-z]+ \d{4}\))$")
                self.assertRegex(profile["binds_sha256"], "^[0-9a-f]{64}$")

    def test_a_profile_only_tells_versions_apart(self):
        """Nothing in it can refuse a copy: no executable hash, no publisher, no platform, no status."""
        self.assertEqual({key for profile in PROFILES["profiles"] for key in profile} - {"id", "label", "binds_sha256"}, set())
        self.assertEqual(set(PROFILES) - {"schema", "game", "steam_appid", "profiles", "defaults"}, set())

    def test_the_manifest_covers_exactly_the_profiles(self):
        self.assertEqual(sorted(prepare_game.target_profiles(MANIFEST)), sorted(profile["id"] for profile in PROFILES["profiles"]))

    def test_the_documentation_names_every_known_version(self):
        rows = [f"| {profile['label']} | Supported |" for profile in PROFILES["profiles"]]
        for path in (ROOT / "README.md", ROOT / "docs" / f"RELEASE_NOTES_v{backend.MOD_VERSION}.md"):
            text = path.read_text(encoding="utf-8")
            self.assertEqual(sorted(line for line in text.splitlines() if line.endswith("| Supported |")), sorted(rows), path.name)
        self.assertIn(f"ItTakesOne-v{backend.MOD_VERSION}-windows-x64.zip", text)


class VersionsCase(LauncherCase):
    """The synthetic install as the main version, and an older one with other scripts, bindings and executable."""

    def setUp(self):
        super().setUp()
        self.old = self.temp / "EA Games" / "It Takes Two"
        common_files = {path.relative_to(self.game): path.read_bytes() for path in self.game.rglob("*") if path.is_file()}
        for rel, data in common_files.items():
            (self.old / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.old / rel).write_bytes(data)
        (self.old / "steam_appid.txt").unlink()
        for rel, data in {install_profile.EXE: b"MZ older executable", BINDS: b"older binds", SCRIPT: OLD_TEXT.encode()}.items():
            (self.old / rel).write_bytes(data)
        self.setup.profiles["profiles"].append({"id": "old-profile", "label": "Older version", "binds_sha256": common.sha256_of(self.old / BINDS)})
        path = self.setup.mod / "manifest.json"
        manifest = common.read_json(path)
        diff = patcher.make_diff(OLD_TEXT.replace("\r\n", "\n"), OLD_PATCHED.replace("\r\n", "\n"), TARGET_SCRIPT)
        variant = self.setup.mod / "variants/old" / (TARGET_SCRIPT + ".diff")
        variant.parent.mkdir(parents=True)
        variant.write_bytes(diff.encode())
        manifest["profiles"] = ["old-profile"]
        manifest["patches"][0]["variants"] = [{"patch": f"variants/old/{TARGET_SCRIPT}.diff", "newline": "crlf",
                                               "original_sha256": common.sha256_bytes(OLD_TEXT.encode()), "patched_sha256": common.sha256_bytes(OLD_PATCHED.encode())}]
        common.write_json(path, manifest)

    def add_middle(self):
        """A third version: the older one's scripts below other bindings and another executable."""
        middle = self.temp / "EA Games" / "It Takes Two later"
        shutil.copytree(self.old, middle)
        for rel, data in {install_profile.EXE: b"MZ later executable", BINDS: b"later binds"}.items():
            (middle / rel).write_bytes(data)
        self.setup.profiles["profiles"].append({"id": "middle-profile", "label": "Later version", "binds_sha256": common.sha256_of(middle / BINDS)})
        path = self.setup.mod / "manifest.json"
        common.write_json(path, {**common.read_json(path), "profiles": ["old-profile", "middle-profile"]})
        return middle

    def pak(self):
        import ue_assets
        pak = ue_assets.Pak(self.layout.overlay.pak)
        try:
            return {rel: pak.read(rel) for rel in pak.files}
        finally:
            pak.close()


class ChoiceTests(VersionsCase):
    def test_each_folder_gets_its_own_profile_by_its_bindings(self):
        for folder, profile, version in ((self.game, "test-profile", "Steam build 26237470"), (self.old, "old-profile", "Older version"), (self.add_middle(), "middle-profile", "Later version")):
            report = versions.inspect(folder)
            self.assertEqual((report["profile"], report["version"], report["compatible"]), (profile, version, True), report["problems"])
        self.assertEqual(len(report["patches"]["variants"]), 1)

    def test_copies_of_one_version_share_their_content_whatever_their_executable_is(self):
        copy = self.temp / "copy"
        shutil.copytree(self.old, copy)
        (copy / install_profile.EXE).write_bytes(b"MZ something else")
        content = versions.inspect(self.old)["content"]
        self.assertEqual(versions.inspect(copy)["content"], content)
        self.assertNotEqual(versions.inspect(self.add_middle())["content"], content)
        pak = next((copy / versions.PAKS).glob("*.pak"))
        pak.write_bytes(pak.read_bytes()[:-1] + b"!")
        self.assertNotEqual(versions.inspect(copy)["content"], content)

    def test_a_corrected_copy_is_read_again_and_nothing_is_remembered(self):
        script, data = self.old / SCRIPT, (self.old / SCRIPT).read_bytes()
        script.write_bytes(b"class AOther\r\n{\r\n}\r\n")
        self.assertFalse(versions.inspect(self.old)["compatible"])
        self.refused(self.old, "unknown")
        script.write_bytes(data)
        self.assertTrue(versions.inspect(self.old)["compatible"])
        self.install(self.old)
        self.assertEqual(self.pak()[SCRIPT], OLD_PATCHED.encode())


class InstallationTests(VersionsCase):
    def started(self, folder):
        with mock.patch.object(backend.session, "run", return_value=backend.session.Outcome(0, backend.session.MOD_CONFIRMED)) as run:
            self.assertEqual(backend.play(self.layout, self.log), 0)
        args = run.call_args.args[0]
        self.assertEqual(args.exe, str(folder / install_profile.EXE))
        return args

    def test_every_version_gets_the_form_of_the_patch_made_for_it(self):
        for folder, text in ((self.game, PATCHED_TEXT), (self.old, OLD_PATCHED), (self.game, PATCHED_TEXT)):
            self.install(folder)
            self.assertEqual(self.pak()[SCRIPT], text.encode())

    def test_every_version_uses_the_one_installation_and_the_same_saves(self):
        saves = self.root / "user/AppData/Local/ItTakesTwo"
        self.install()
        (saves / "SaveData.Nuts").write_bytes(b"campaign")
        self.protect()
        for folder in (self.old, self.add_middle(), self.game):
            self.install(folder)
            self.assertEqual((self.layout.saves, (saves / "SaveData.Nuts").read_bytes()), (saves, b"campaign"))
        self.assertEqual([path.name for path in (self.root / "user").rglob("*.pak")], [self.layout.overlay.pak.name])

    def test_the_saves_are_backed_up_before_another_version_opens_them(self):
        self.install()
        (self.layout.saves / "SaveData.Nuts").write_bytes(b"made by the newer game")
        self.install(self.old)
        self.started(self.old)
        copies = list((self.layout.logs / "save_backups").rglob("SaveData.Nuts"))
        self.assertEqual([path.read_bytes() for path in copies], [b"made by the newer game"])

    def test_what_an_earlier_layout_kept_apart_is_left_alone_and_blocks_nothing(self):
        old = self.root / "user/families/2021/AppData/Local/ItTakesTwo"
        old.mkdir(parents=True)
        (old / "SaveData.Nuts").write_bytes(b"kept apart")
        common.write_json(self.layout.user / "launcher.json", {"source": str(self.old), "family": "2021"})
        self.layout = backend.Layout(self.root)
        self.install(self.old)
        self.assertEqual(self.layout.home, self.root / "user")
        self.assertEqual((old / "SaveData.Nuts").read_bytes(), b"kept apart")
        self.assertNotIn("family", self.layout.overlay.read())

    def test_the_settings_follow_the_player_to_another_version(self):
        self.install()
        state = common.read_json(self.layout.overlay.state)
        state["settings"]["jump_height"] = 3
        common.write_json(self.layout.overlay.state, state)
        self.install(self.old)
        self.assertEqual(self.layout.overlay.read()["settings"]["jump_height"], 3)

    def test_a_failure_leaves_the_earlier_version_active(self):
        self.install()
        before = self.layout.overlay.read()

        def fail(name):
            if name == "new pak in place":
                raise OSError("disk")
        with self.assertRaises(backend.LauncherError):
            self.install(self.old, fault=fail)
        for layout in (self.layout, backend.Layout(self.root)):
            self.assertEqual(layout.overlay.read(), before)
            self.assertEqual(layout.overlay.problems(before), [])

    def test_an_update_keeps_the_version(self):
        self.install(self.old)
        with mock.patch.object(backend.overlay, "mod_digest", return_value="newer"):
            backend.update(self.layout, self.log)
        state = self.layout.overlay.read()
        self.assertEqual((state["profile"], state["mod"]), ("old-profile", "newer"))

    def test_every_version_starts_its_own_executable_the_same_way(self):
        for folder in (self.game, self.old, self.add_middle()):
            (folder / install_profile.EXE).write_bytes(b"MZ nobody signed this")
            self.install(folder)
            args = self.started(folder)
            self.assertEqual(args.arguments, ["-as-ignore-precompiled-data", f"-UserDir={self.layout.saves}"])
            self.assertEqual({args.launch.environment[name] for name in ("SteamAppId", "SteamGameId")}, {"1426210"})

    def test_no_platform_program_is_looked_for_or_started(self):
        self.install(self.old)
        asked = []
        with mock.patch.object(backend.processes, "executables", side_effect=lambda: asked.append(1) or {}), \
                mock.patch.object(backend.subprocess, "Popen", side_effect=AssertionError("started")), mock.patch.object(backend, "saves_are_isolated", return_value=True):
            self.started(self.old)
        self.assertEqual(len(asked), 1, "only whether this game already runs")

    def test_a_game_that_starts_itself_again_without_the_mod_is_reported(self):
        self.install(self.old)
        outcome = backend.session.Outcome(0, backend.session.UNPROVEN, restarted=True)
        with mock.patch.object(backend.session, "run", return_value=outcome), self.assertRaises(backend.LauncherError) as caught:
            backend.play(self.layout, self.log)
        self.assertEqual(caught.exception.kind, "start")
        self.assertIn("started again by itself", caught.exception.message)


class SurfaceTests(unittest.TestCase):
    def test_the_shipped_surface_is_complete(self):
        surface = common.read_json(api_surface.SURFACE)
        self.assertGreater(len(surface["apis"]), 350)
        self.assertGreater(len(surface["scripts"]), 250)
        self.assertTrue(all(used["known"] and all(len(digest) == api_surface.DIGITS for digest in used["known"]) for used in surface["scripts"].values()))
        patched = {entry["path"].removeprefix("Nuts/Script/") for entry in MANIFEST["patches"]}
        self.assertEqual(patched & set(surface["scripts"]), set(), "a patched script is checked by its patch")

    def test_an_api_used_in_one_version_is_kept_while_every_version_declares_it(self):
        games = [Path("a"), Path("b")]
        used = {games[0]: ({"AActor.Tags", "AActor.Old"}, {"X.as": {"Used", "Gone"}}), games[1]: ({"AActor.Hidden"}, {})}
        declared = {games[0] / api_surface.BINDS: {"AActor.Tags": ["int"], "AActor.Hidden": ["int"], "AActor.Old": ["int"]},
                    games[1] / api_surface.BINDS: {"AActor.Tags": ["float"], "AActor.Hidden": ["int"]}}
        written = {}
        with mock.patch.object(make_api_surface, "used", used.get), mock.patch.object(api_surface, "declarations", declared.get), \
                mock.patch.object(api_surface, "script_text", lambda path: "int GetUsed()" if "b" in path.parts else "int Used; int Gone"), \
                mock.patch.object(make_api_surface, "write_json", lambda _path, value: written.update(value)), captured_output() as output:
            make_api_surface.export(games)
        self.assertEqual(written["apis"], {"AActor.Hidden": [["int"]], "AActor.Tags": [["int"], ["float"]]})
        self.assertEqual(written["scripts"]["X.as"]["members"], ["Used"])
        self.assertIn("only in some of the versions: AActor.Old", output.getvalue())

    def test_every_import_of_the_mod_is_covered(self):
        surface = common.read_json(api_surface.SURFACE)
        # The engine resolves an import ignoring case; the catalog and the patches name the files as they are on disk.
        covered = {rel.casefold() for rel in [*surface["scripts"], *[entry["path"].removeprefix("Nuts/Script/") for entry in MANIFEST["patches"]]]}
        for path in sorted((ROOT / "mod/Script/ItTakesOne").glob("*.as")):
            for module in re.findall(r"^\s*import\s+([\w.]+)\s*;", path.read_text(encoding="utf-8"), re.MULTILINE):
                rel = module.replace(".", "/") + ".as"
                if not module.startswith("ItTakesOne."):
                    self.assertIn(rel.casefold(), covered, f"{path.name}: {module}; run tools/make_api_surface.py with every version")


if __name__ == "__main__":
    unittest.main()
