"""tools/package-release.ps1 and the publication into dist, run in a copy of the project with stand-ins for both builds."""
import contextlib
import io
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from helpers import ROOT, common, isolated_dir

import linux_package
import package_release
import test_release_metadata

PWSH = shutil.which("pwsh")
GIT = shutil.which("git")
BASH = str(Path(GIT).parents[1] / "bin" / "bash.exe") if sys.platform == "win32" and GIT else shutil.which("bash")
ZIP, IMAGE = f"{package_release.package_name()}.zip", linux_package.package_name()
FOUR = sorted([ZIP, f"{ZIP}.sha256", IMAGE, f"{IMAGE}.sha256"])
BUILD_STUB = """function Build-ItoLauncher([string]$Output, [int]$Jobs) {
    Add-Content -LiteralPath (Join-Path $script:RepoRoot 'calls.txt') "windows $Jobs"
    if ($env:ITO_STUB_WINDOWS -eq 'fail') { throw 'the launcher does not compile' }
    if (Test-Path -LiteralPath $Output) { Remove-Item -LiteralPath $Output -Recurse -Force }
    Copy-Item -LiteralPath (Join-Path $script:RepoRoot 'template') -Destination $Output -Recurse
}
"""
LINUX_STUB = """function Invoke-ItoLinuxScript([string]$Name, [string[]]$Arguments) {
    Add-Content -LiteralPath (Join-Path $script:RepoRoot 'calls.txt') "linux $Name $Arguments"
    if ($env:ITO_STUB_LINUX -eq 'silent') { return 0 }
    $image = Join-Path $script:RepoRoot "dist\\ItTakesOne-v$(Get-ItoModVersion)-x86_64.AppImage"
    New-Item -ItemType Directory -Force (Split-Path $image) | Out-Null
    [IO.File]::WriteAllText($image, 'image')
    $hash = (Get-FileHash -LiteralPath $image -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($env:ITO_STUB_LINUX -eq 'tampered') { $hash = '0' * 64 }
    [IO.File]::WriteAllText("$image.sha256", "$hash  $(Split-Path -Leaf $image)`n")
    if ($env:ITO_STUB_LINUX -eq 'fail') { return 1 }
    return 0
}
"""


def files(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir() if path.is_file()) if folder.is_dir() else []


def pair(folder: Path, name: str, data: bytes = b"package") -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(data)
    (folder / f"{name}.sha256").write_bytes(f"{common.sha256_bytes(data)}  {name}\n".encode())


class Case(unittest.TestCase):
    def setUp(self):
        directory = isolated_dir("release_dist")
        self.root = directory.__enter__()
        self.addCleanup(directory.__exit__, None, None, None)
        self.dist, self.staging = self.root / "dist", self.root / "build" / "release"


@unittest.skipUnless(PWSH and sys.platform == "win32", "the release is prepared on Windows with PowerShell")
class ReleaseScriptTests(Case):
    def setUp(self):
        super().setUp()
        shutil.copytree(ROOT / "tools", self.root / "tools", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(ROOT / "config", self.root / "config", ignore=shutil.ignore_patterns("local.json"))
        shutil.copytree(ROOT / "mod", self.root / "mod")
        (self.root / "launcher/src").mkdir(parents=True)
        shutil.copyfile(package_release.UPDATE_CONFIG, self.root / "launcher/src/update_config.cpp")
        # The real helpers stay; only the two builds are redefined after them.
        for name, stub in (("_launcher_build.ps1", BUILD_STUB), ("_linux.ps1", LINUX_STUB)):
            with open(self.root / "tools" / name, "a", encoding="utf-8") as script:
                script.write(f"\n{stub}")
        names = sorted({*package_release.required_files(), package_release.LIST})
        for name in names:
            (self.root / "template" / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / "template" / name).write_bytes(b"x")
        (self.root / "template" / package_release.LIST).write_bytes("".join(f"{name}\n" for name in names).encode())

    def release(self, *arguments, **stubs):
        environment = {**os.environ, **{f"ITO_STUB_{name.upper()}": value for name, value in stubs.items()}}
        done = subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-File", str(self.root / "tools/package-release.ps1"), *arguments], cwd=self.root,
                              env=environment, capture_output=True, text=True, timeout=90, stdin=subprocess.DEVNULL)
        return done.returncode, done.stdout + done.stderr

    def calls(self):
        return (self.root / "calls.txt").read_text(encoding="utf-8-sig").split("\n")[:-1]

    def test_one_command_puts_the_four_files_in_dist_and_none_in_staging(self):
        code, output = self.release("-Jobs", "8")
        self.assertEqual(code, 0, output)
        self.assertEqual(files(self.dist), FOUR)
        self.assertEqual(files(self.staging), [])
        self.assertEqual(self.calls(), ["windows 8", "linux package-linux.sh --jobs 4"])
        for name in (ZIP, IMAGE):
            self.assertEqual((self.dist / f"{name}.sha256").read_text(encoding="ascii"), f"{common.sha256_of(self.dist / name)}  {name}\n")
        self.assertIn("RELEASE PREPARED", output)

    def test_each_platform_alone(self):
        for platform, name, call in (("windows", ZIP, "windows 4"), ("linux", IMAGE, "linux package-linux.sh --jobs 4")):
            with self.subTest(platform):
                shutil.rmtree(self.dist, ignore_errors=True)
                (self.root / "calls.txt").unlink(missing_ok=True)
                code, output = self.release("-Platform", platform)
                self.assertEqual((code, files(self.dist), self.calls()), (0, [name, f"{name}.sha256"], [call]), output)

    def test_earlier_versions_are_kept(self):
        for name in ("ItTakesOne-v0.1.0-windows-x64.zip", "ItTakesOne-v0.2.0-x86_64.AppImage"):
            pair(self.dist, name, name.encode())
        before = {path.name: path.read_bytes() for path in self.dist.iterdir()}
        code, output = self.release()
        self.assertEqual(code, 0, output)
        self.assertEqual({name: (self.dist / name).read_bytes() for name in before}, before)

    def test_a_platform_that_fails_leaves_nothing_of_this_version_and_the_other_is_still_made(self):
        cases = (("linux", "fail", ZIP), ("linux", "tampered", ZIP), ("linux", "silent", ZIP), ("windows", "fail", IMAGE))
        for platform, how, made in cases:
            with self.subTest(platform=platform, how=how):
                for name in (ZIP, IMAGE):
                    pair(self.dist, name, b"an earlier build")
                code, output = self.release(**{platform: how})
                self.assertEqual(code, 1, output)
                self.assertEqual(files(self.dist), [made, f"{made}.sha256"])
                self.assertIn("RELEASE NOT PREPARED", output)

    def test_a_folder_in_the_place_of_a_package_stops_that_platform(self):
        (self.dist / ZIP).mkdir(parents=True)
        (self.dist / ZIP / "kept").write_bytes(b"kept")
        code, output = self.release("-Platform", "windows")
        self.assertEqual((code, (self.dist / ZIP / "kept").read_bytes()), (1, b"kept"), output)
        self.assertEqual(files(self.staging), [])

    def test_check_accepts_the_package_and_refuses_it_altered_or_without_its_checksum(self):
        self.assertEqual(self.release("-Platform", "windows")[0], 0)
        self.assertEqual(self.release("-Check", f"dist\\{ZIP}")[0], 0)
        with open(self.dist / ZIP, "ab") as handle:
            handle.write(b"altered")
        code, output = self.release("-Check", f"dist\\{ZIP}")
        self.assertEqual(code, 1, output)
        self.assertIn("does not match its .sha256", output)
        (self.dist / f"{ZIP}.sha256").unlink()
        self.assertEqual(self.release("-Check", f"dist\\{ZIP}")[0], 1)
        self.assertEqual(self.release("-Check", "dist\\absent.zip")[0], 1)


class MigrationTests(Case):
    OLD = "ItTakesOne-v0.1.0-windows-x64.zip"

    def test_archives_move_with_their_checksums_and_staging_folders_stay(self):
        pair(self.staging, self.OLD)
        (self.staging / "folder").mkdir()
        (self.staging / "folder/it_takes_one.exe").write_bytes(b"x")
        self.assertEqual(package_release.migrate(self.staging, self.dist), ([self.OLD, f"{self.OLD}.sha256"], []))
        self.assertEqual((files(self.dist), files(self.staging)), ([self.OLD, f"{self.OLD}.sha256"], []))
        self.assertTrue((self.staging / "folder/it_takes_one.exe").is_file())

    def test_an_identical_copy_in_dist_is_not_duplicated(self):
        pair(self.staging, self.OLD)
        pair(self.dist, self.OLD)
        self.assertEqual(package_release.migrate(self.staging, self.dist)[1], [])
        self.assertEqual((files(self.dist), files(self.staging)), ([self.OLD, f"{self.OLD}.sha256"], []))

    def test_a_different_file_of_the_same_name_keeps_both(self):
        pair(self.staging, self.OLD, b"old")
        pair(self.dist, self.OLD, b"other")
        moved, problems = package_release.migrate(self.staging, self.dist)
        self.assertEqual((moved, len(problems)), ([], 1))
        self.assertEqual(((self.staging / self.OLD).read_bytes(), (self.dist / self.OLD).read_bytes()), (b"old", b"other"))

    def test_an_altered_or_unchecked_archive_is_not_moved(self):
        pair(self.staging, self.OLD)
        (self.staging / self.OLD).write_bytes(b"altered")
        self.assertEqual(len(package_release.migrate(self.staging, self.dist)[1]), 1)
        (self.staging / f"{self.OLD}.sha256").unlink()
        self.assertEqual(len(package_release.migrate(self.staging, self.dist)[1]), 1)
        self.assertEqual(files(self.dist), [])


@unittest.skipUnless(BASH, "bash is not available")
class LinuxPublicationTests(Case):
    def publish(self, source):
        script = f'set -euo pipefail; . "{(ROOT / "tools/_publish.sh").as_posix()}"; publish "{self.root.as_posix()}" "{source.as_posix()}" "{IMAGE}"'
        return subprocess.run([BASH, "-c", script], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)

    def test_the_appimage_and_checksum_reach_dist_and_leave_staging_empty(self):
        pair(self.root / "made", IMAGE)
        done = self.publish(self.root / "made")
        self.assertEqual((done.returncode, files(self.dist), files(self.staging)), (0, [IMAGE, f"{IMAGE}.sha256"], []), done.stderr)

    def test_a_package_without_its_checksum_changes_nothing_in_dist(self):
        pair(self.dist, IMAGE, b"earlier")
        (self.root / "made").mkdir()
        (self.root / "made" / IMAGE).write_bytes(b"new")
        self.assertNotEqual(self.publish(self.root / "made").returncode, 0)
        self.assertEqual((self.dist / IMAGE).read_bytes(), b"earlier")


class PathTests(unittest.TestCase):
    def test_the_release_is_checked_where_it_is_written_and_no_longer_in_staging(self):
        self.assertEqual((package_release.DIST, package_release.STAGING), (ROOT / "dist", ROOT / "build" / "release"))
        self.assertEqual({test_release_metadata.ZIP.parent, test_release_metadata.APPIMAGE.parent}, {package_release.DIST})

    def test_a_package_left_only_in_the_old_folder_counts_as_missing(self):
        with isolated_dir("old_path") as temp, mock.patch.object(test_release_metadata, "ZIP", temp / "dist" / ZIP):
            pair(temp / "build" / "release", ZIP)
            result = unittest.TextTestRunner(stream=io.StringIO()).run(test_release_metadata.PackageTests("test_the_windows_package_is_the_one_of_the_notes"))
        self.assertFalse(result.wasSuccessful() and not result.skipped)

    def test_an_altered_package_does_not_pass_for_the_one_of_the_notes(self):
        with isolated_dir("altered") as temp:
            pair(temp, ZIP)
            (temp / ZIP).write_bytes(b"altered")
            with self.assertRaises(AssertionError), contextlib.redirect_stdout(io.StringIO()):
                test_release_metadata.PackageTests().check(temp / ZIP)


if __name__ == "__main__":
    unittest.main()
