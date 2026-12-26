"""The archive of a release: made from a folder of the launcher, checked as an installed launcher checks it. Fake programs, nothing compiled."""
import re
import shutil
import unittest
import zipfile
from unittest import mock

from helpers import ROOT, common, isolated_dir

import package_launcher
import package_release as release

PATHS = (ROOT / "launcher/updater/update_paths.cpp").read_text(encoding="utf-8")
VERSION = common.MOD_VERSION


class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = isolated_dir("release")
        cls.temp = directory.__enter__()
        cls.addClassCleanup(directory.__exit__, None, None, None)
        for name in ("launcher", "updater"):
            (cls.temp / f"{name}.exe").write_bytes(name.encode())
        (cls.temp / "LICENSE").write_text("terms", encoding="utf-8")
        with zipfile.ZipFile(cls.temp / "python.zip", "w") as runtime:
            for name in ("python.exe", "LICENSE.txt", "python313.zip"):
                runtime.writestr(name, name)
        cls.made = package_launcher.package(cls.temp / "made", cls.temp / "launcher.exe", cls.temp / "updater.exe", cls.temp / "python.zip", common.sha256_of(cls.temp / "python.zip"),
                                            [("Example", cls.temp / "LICENSE")])

    def setUp(self):
        self.out = self.temp / self._testMethodName
        self.folder = self.out / "folder"
        shutil.copytree(self.made, self.folder)

    def names(self, archive):
        with zipfile.ZipFile(archive) as package:
            return package.namelist()

    def test_the_archive_has_the_name_the_folder_and_the_checksum_the_launcher_expects(self):
        archive = release.build(self.folder, self.out)
        self.assertEqual(archive.name, f"ItTakesOne-v{VERSION}-windows-x64.zip")
        names = self.names(archive)
        inside = set(names)
        self.assertLessEqual({*release.required_files(), "app/files.txt", "app/licenses/Example.txt"}, inside)
        self.assertEqual({name.split("/")[0] for name in inside}, {"it_takes_one.exe", "trg-updater.exe", "app", "runtime"})
        self.assertEqual((self.out / f"{archive.name}.sha256").read_text(), f"{common.sha256_of(archive)}  {archive.name}\n")

    def test_nothing_of_an_installation_or_a_build_comes_along(self):
        extra = ("user/launcher.json", "user/bug_reports.json", "user/AppData/Local/ItTakesTwo/SaveData.Nuts", "user/AppData/Local/ItTakesTwo/Saved/Paks/ItTakesOne_100_P.pak",
                 "logs/updater.log", "app/tools/__pycache__/common.pyc", "config/local.json", "notes.txt", ".dev.vars")
        for name in extra:
            (self.folder / name).parent.mkdir(parents=True, exist_ok=True)
            (self.folder / name).write_bytes(b"private")
        inside = set(self.names(release.build(self.folder, self.out)))
        self.assertFalse(inside & set(extra))
        self.assertFalse([name for name in inside if name.endswith((".ito_part", ".pak", ".pyc", ".log")) or name.startswith(("user/", "logs/"))])

    def test_the_same_folder_gives_the_same_archive(self):
        first = common.sha256_of(release.build(self.folder, self.out))
        self.assertEqual(common.sha256_of(release.build(self.folder, self.temp / "again")), first)

    def test_a_folder_that_differs_from_its_list_gives_no_archive(self):
        def missing():
            (self.folder / "trg-updater.exe").unlink()

        def foreign():
            (self.folder / "app/files.txt").unlink()
        for change in (missing, foreign):
            with self.subTest(change.__name__):
                change()
                with self.assertRaises(release.ReleaseError):
                    release.build(self.folder, self.out)
                self.assertEqual([path.name for path in self.out.iterdir()], ["folder"])

    def test_archives_that_differ_from_their_list_are_refused(self):
        good = release.build(self.folder, self.out)
        with zipfile.ZipFile(good) as package:
            content = {name: package.read(name) for name in package.namelist()}
        listed = "app/files.txt"
        cases = {
            "a file the list does not name": {**content, "app/extra.py": b"x"},
            "a listed file is missing": {name: data for name, data in content.items() if name != "it_takes_one.exe"},
            "no list": {name: data for name, data in content.items() if name != listed},
            "a file of the player": {**content, "user/launcher.ini": b"x", listed: content[listed] + b"user/launcher.ini\n"},
            "a repeated name": {**content, listed: content[listed] + b"APP/files.txt\n", "APP/files.txt": b"x"},
        }
        for name, files in cases.items():
            with self.subTest(name):
                archive = self.out / "bad.zip"
                with zipfile.ZipFile(archive, "w") as package:
                    for path, data in files.items():
                        package.writestr(path, data)
                with self.assertRaises(release.ReleaseError):
                    release.check(archive)

    def test_private_data_is_refused_in_text_and_in_both_forms_a_program_keeps(self):
        samples = {"a personal folder": "C:\\Users\\someone\\it-takes-one", "a credential": "ghp_" + "a1" * 18, "a service of a test": "http://127.0.0.1:8787/api",
                   "a debug trace": "DEBUG_SAULO", "the folder of the project": str(ROOT).replace("\\", "/")}
        for what, text in samples.items():
            for name, data in (("app/tools/x.py", text.encode()), ("it_takes_one.exe", b"MZ" + text.encode()), ("runtime/x.dll", b"MZ" + text.encode("utf-16-le")),
                               ("trg-updater.exe", b"MZ\0" + text.encode("utf-16-le"))):
                with self.subTest(what, name=name), self.assertRaisesRegex(release.ReleaseError, what):
                    release.check_content(name, b"".join((data, b"\0" * 300)))
        with self.assertRaisesRegex(release.ReleaseError, "a personal folder"):
            release.check_content("app/config/x.json", b'"D:\\\\Users\\\\someone\\\\x"')
        release.check_content("app/tools/x.py", b'"http://127.0.0.1" "%USERPROFILE%" C:\\Users\\<user>\\x')

    def test_files_of_the_game_and_test_programs_are_refused_under_any_name(self):
        pak = b"x" * 300 + (0x5A6F12E1).to_bytes(4, "little") + b"\0" * 200
        for name, data in (("app/tools/x.txt", b"MZ\x90"), ("app/mod/x.json", pak), ("runtime/x.txt", b"MDMP"), ("app/mod/x.png", b"\xc1\x83\x2a\x9e"), ("app/x.exe", b"MZ"),
                           ("app/mod/Script/Vino/Base.as", b""), ("app/mod/x.uasset", b""), ("app/mod/patches/x.as.diff", b"@@\n" + b" class\n" * 7)):
            with self.subTest(name), self.assertRaises(release.ReleaseError):
                release.check_content(name, data)
        for name, data in (("app/mod/Script/ItTakesOne/ItoLog.as", b"class"), ("app/mod/patches/x.as.diff", b" a\n b\n c\n+x\n d\n e\n f\n"), ("runtime/x.dll", b"MZ")):
            release.check_content(name, data)

    def test_a_listed_file_with_private_data_gives_no_archive(self):
        (self.folder / "app/tools/common.py").write_text("LOGS = 'C:/Users/someone/logs'", encoding="utf-8")
        with self.assertRaisesRegex(release.ReleaseError, "app/tools/common.py"):
            release.build(self.folder, self.out)
        self.assertEqual([path.name for path in self.out.iterdir()], ["folder"])

    def test_names_an_update_refuses(self):
        for name in ("user/launcher.ini", "logs/a.log", "app/../x.py", "/app/x.py", "app/x.pak", "app/x.pyc", "app/con.txt", "app/a:b.txt", "app/PROGRA~1.txt", "app/x.", "app/ü.txt",
                     "app\\x.py", "app//x.py", "other.exe", "app/" + "x" * release.MAX_PATH):
            with self.subTest(name), self.assertRaises(release.ReleaseError):
                release.check_name(name)
        for name in ("it_takes_one.exe", "trg-updater.exe", "app/licenses/LLVM libc++.txt", "runtime/python313._pth"):
            release.check_name(name)

    def test_every_shipped_name_fits_before_the_folder_of_an_update(self):
        files = release.read_list((self.folder / "app/files.txt").read_text(encoding="ascii"))
        self.assertGreater(len(files), 300)
        self.assertLess(len(files), 4096)
        self.assertLessEqual(max(map(len, files)), release.MAX_PATH)

    def test_the_program_that_installs_and_the_one_that_packs_agree(self):
        self.assertIn("app/files.txt", release.required_files())
        self.assertIn("trg-updater.exe", release.required_files())
        config = release.UPDATE_CONFIG.read_text(encoding="utf-8")
        self.assertIn('"ItTakesOne-v"', config)
        self.assertIn(f'"-{package_launcher.PLATFORM}.zip"', config)
        header = (ROOT / "launcher/updater/install_transaction.h").read_text(encoding="utf-8")
        self.assertIn(f'kInstalledFileList = "{release.LIST}"', header)
        refused = re.search(r"kProtectedExtensions\[\] = \{(.*?)\};", PATHS, re.S)[1]
        self.assertEqual(set(re.findall(r'"([^"]+)"', refused)), set(release.REFUSED))

    def test_the_command_line(self):
        self.assertEqual(release.main(["build", "--folder", str(self.folder), "--out", str(self.out)]), 0)
        archive = self.out / f"{release.package_name()}.zip"
        self.assertEqual(release.main(["check", str(archive)]), 0)
        with mock.patch("builtins.print"):
            self.assertEqual(release.main(["check", str(self.out / "none.zip")]), 1)


if __name__ == "__main__":
    unittest.main()
