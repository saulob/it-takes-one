"""The metadata of a release: its version, the names the updater asks for, the documentation, and the checksums of the packages at hand."""
import json
import re
import unittest
import zipfile

from helpers import ROOT, common

import linux_package
import package_release

VERSION = common.MOD_VERSION
NOTES = (ROOT / "docs" / f"RELEASE_NOTES_v{VERSION}.md").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")
ZIP = ROOT / "build" / "release" / f"{package_release.package_name()}.zip"
APPIMAGE = ROOT / "dist" / linux_package.package_name()
# What the released 0.1.0 asks GitHub for and needs in the archive; it cannot change any more.
ASKED_BY_0_1_0 = ("ItTakesOne-v{}-windows-x64.zip", "ItTakesOne-v{}-windows-x64.zip.sha256")
NEEDED_BY_0_1_0 = ("it_takes_one.exe", "trg-updater.exe", "app/files.txt", "app/tools/launcher_backend.py", "app/config/profiles.json", "app/config/mod.json", "app/mod/manifest.json",
                   "runtime/python.exe")
INTERNAL = re.compile(r"[a-z]:\\|/mnt/[a-z]/|UbuntuBuild|\brun_\d|counter-?proof|DEBUG_SAULO|Claude|ito-proton", re.IGNORECASE)


def number(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def assets() -> list[str]:
    names = [f"{package_release.package_name()}.zip", linux_package.package_name()]
    return [name + suffix for name in names for suffix in ("", ".sha256")]


class VersionTests(unittest.TestCase):
    def test_one_newer_version_everywhere(self):
        self.assertEqual(json.loads((ROOT / "mod/manifest.json").read_bytes())["mod_version"], VERSION)
        earlier = [path.stem.rpartition("_v")[2] for path in (ROOT / "docs").glob("RELEASE_NOTES_v*.md")]
        self.assertEqual(max(map(number, earlier)), number(VERSION))
        self.assertLess((0, 1, 0), number(VERSION), "an installed 0.1.0 only takes a later one")

    def test_the_updaters_find_their_files_among_the_four(self):
        for pattern in ASKED_BY_0_1_0:
            self.assertEqual(assets().count(pattern.format(VERSION)), 1, pattern)
        config = (ROOT / "launcher/src/update_config.cpp").read_text(encoding="utf-8")
        for suffix in ("-windows-x64.zip", "-x86_64.AppImage"):
            self.assertIn(f'"ItTakesOne-v" + core_version + "{suffix}"', config)
        self.assertEqual(len(set(assets())), 4)


class DocumentationTests(unittest.TestCase):
    def test_the_notes_name_the_files_the_pages_and_the_issues(self):
        self.assertTrue(NOTES.startswith(f"# It Takes One v{VERSION} - Linux and Steam Deck Support\n"))
        for part in (*assets(), "https://github.com/saulob/it-takes-one", "https://www.nexusmods.com/ittakestwo/mods/25", "/issues/1", "/issues/2", "experimental"):
            self.assertIn(part, NOTES)

    def test_the_packages_are_kept_out_of_git(self):
        ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertLessEqual({"/build/", "/dist/"}, set(ignored))

    def test_nothing_internal_is_published(self):
        for name, text in (("notes", NOTES), ("README", README)):
            self.assertIsNone(INTERNAL.search(text), name)

    def test_the_readme_has_each_badge_once(self):
        badges = re.findall(r"!\[([^\]]+)\]\(https://img\.shields\.io", README)
        self.assertEqual(badges, ["Latest release", "Windows downloads", "Linux downloads", "Platforms"])
        for name in (f"{package_release.package_name()}.zip", linux_package.package_name()):
            self.assertIn(f"/github/downloads/saulob/it-takes-one/{name}?", README)
        self.assertIn("platforms-Windows%20x64%20%7C%20Linux%20Experimental%20%7C%20Steam%20Deck%20Experimental", README)
        self.assertEqual(README.count("alt=\"GitHub Sponsors\""), 1)


class PackageTests(unittest.TestCase):
    """Against the packages in build\\release and dist; skipped where they were not made."""

    def check(self, package):
        if not package.is_file():
            self.skipTest(f"{package.name} is not built")
        digest = common.sha256_of(package)
        self.assertEqual(package.with_name(package.name + ".sha256").read_text(encoding="ascii"), f"{digest}  {package.name}\n")
        size = package.stat().st_size
        self.assertIn(f"| `{package.name}` |", NOTES)
        self.assertIn(f"{size / 1024 / 1024:.2f} MiB ({size:,} bytes)", NOTES)
        self.assertIn(f"`{package.name}`\n\n```\n{digest}\n```\n", NOTES)
        self.assertIn(f"https://www.virustotal.com/gui/file/{digest}?nocache=1", NOTES)

    def test_the_windows_package_is_the_one_of_the_notes(self):
        self.check(ZIP)
        with zipfile.ZipFile(ZIP) as package:
            self.assertLessEqual(set(NEEDED_BY_0_1_0), set(package.namelist()))
            self.assertEqual(json.loads(package.read("app/mod/manifest.json"))["mod_version"], VERSION)
            self.assertIn(f'MOD_VERSION = "{VERSION}"', package.read("app/tools/common.py").decode())

    def test_the_appimage_is_the_one_of_the_notes(self):
        self.check(APPIMAGE)

    def test_no_value_is_left_to_fill_in(self):
        self.assertIsNone(re.search(r"@[A-Z0-9_]+@", NOTES))


if __name__ == "__main__":
    unittest.main()
