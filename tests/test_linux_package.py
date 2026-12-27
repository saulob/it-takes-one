"""The AppDir tools/package-linux.sh puts together, with a stand-in for the launcher: complete, clean, and refused for the right reason when it is not.
A finished AppImage has a check of its own (tests/check_appimage.sh), which these tests do not replace."""
import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from helpers import ROOT, common, isolated_dir

import elf_file
import linux_package as package

APPDIR = Path(os.environ.get("ITO_TEST_APPDIR") or "/nonexistent")
RUNTIME = Path(os.environ.get("ITO_TEST_RUNTIMES") or "/nonexistent") / package.pins("packaging/linux/appimage.txt")["runtime_sha256"] / "runtime-x86_64"
APP = f"{package.SHARE}/app"


def run(*command, **options):
    return subprocess.run([str(part) for part in command], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, stdin=subprocess.DEVNULL, **options)


def synthetic_elf(machine=elf_file.X86_64):
    return b"\x7fELF\x02\x01\x01" + bytes(9) + struct.pack("<HHIQQQIHHHHHH", 3, machine, 1, 0, 64, 0, 0, 64, 56, 0, 64, 0, 0)


@unittest.skipUnless(APPDIR.is_dir(), "no AppDir: tools/test.ps1 -Filter linux-appimage makes one")
class PackageCase(unittest.TestCase):
    seen = {}

    def setUp(self):
        # Most files are the same in every copy, so what was found in their text is looked up by content.
        search = package._check_private

        def once(rel, data):
            key = (rel, hashlib.sha256(data).digest())
            if key not in self.seen:
                self.seen[key] = search(rel, data)
            return self.seen[key]
        patch = mock.patch.object(package, "_check_private", once)
        patch.start()
        self.addCleanup(patch.stop)
        directory = isolated_dir("appdir")
        self.temp = directory.__enter__()
        self.addCleanup(directory.__exit__, None, None, None)
        self.addCleanup(self.clear)

    def clear(self):
        for path in self.temp.iterdir():
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)

    def copy(self, name="AppDir"):
        # Every file is made anew when a test changes it, so the hard links leave the one of the run as it is.
        return shutil.copytree(APPDIR, self.temp / name, symlinks=True, copy_function=os.link)

    @staticmethod
    def replace(path, data, mode=0o644):
        path.unlink(missing_ok=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        path.chmod(mode)


class ContentTests(PackageCase):
    def test_the_package_is_complete_and_clean(self):
        self.assertEqual(package.check(APPDIR), [])

    def test_what_it_needs_of_the_system(self):
        needs = package.requirements(APPDIR)
        self.assertLessEqual(elf_file.version_key(needs["GLIBC"]), elf_file.version_key("2.31"))
        entry = (APPDIR / "AppRun").read_text(encoding="utf-8")
        self.assertIn(f"'GLIBCXX_3\\.4\\.' {needs['GLIBCXX'].rpartition('.')[2]} ||", entry)

    def test_the_elf_reader_agrees_with_readelf(self):
        for path in (APPDIR / package.PROGRAM, next((APPDIR / "usr/lib").glob("libSDL3*")), APPDIR / package.RUNTIME / "bin" / package.PYTHON):
            elf, told = elf_file.read(path.read_bytes()), run("readelf", "-d", "-V", "-l", "-W", path).stdout
            self.assertEqual(elf.needed, re.findall(r"\(NEEDED\).*\[(.+)\]", told))
            self.assertEqual(elf.rpath, [entry for text in re.findall(r"\(RPATH\).*\[(.+)\]", told) for entry in text.split(":")])
            self.assertEqual({name for names in elf.versions.values() for name in names}, set(re.findall(r"Name: (\S+)  Flags", told.partition("Version needs section")[2])))
            self.assertEqual(elf.interpreter, (re.findall(r"interpreter: (.+)\]", told) or [""])[0])

    def test_two_packages_of_the_same_files_are_equal(self):
        def digest(folder):
            return {path.relative_to(folder).as_posix(): os.readlink(path) if path.is_symlink() else hashlib.sha256(path.read_bytes()).hexdigest() for path in folder.rglob("*") if path.is_symlink() or path.is_file()}
        second = self.temp / "second"
        bin_folder = Path(os.environ["ITO_TEST_BIN"])
        done = run("bash", ROOT / "tools/package-linux.sh", "--no-fetch", "--stage", second, "--launcher", bin_folder / "ito-launcher-stand-in", "--date", self.date(), env={**os.environ, "TMPDIR": str(self.temp)})
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(digest(second), digest(APPDIR))

    @staticmethod
    def date():
        return re.search(r'date="([\d-]+)"', (APPDIR / package.METAINFO).read_text(encoding="utf-8"))[1]


class RefusalTests(PackageCase):
    """Each fault is planted alone in a copy of the good package and has to be found for its own reason."""

    def refused(self, plant, reason):
        appdir = self.copy()
        plant(appdir)
        problems = package.check(appdir)
        shutil.rmtree(appdir)
        self.assertTrue(any(re.search(reason, problem) for problem in problems), f"{reason!r} not in {problems}")
        return problems

    def elf_with(self, source, *options):
        path = self.temp / "changed"
        shutil.copyfile(source, path)
        done = run("patchelf", *options, path)
        self.assertEqual(done.returncode, 0, done.stderr)
        data = path.read_bytes()
        path.unlink()
        return data

    def test_the_python_of_windows(self):
        self.refused(lambda appdir: self.replace(appdir / package.RUNTIME / "python.exe", b"MZ" + bytes(200)), r"runtime/python\.exe is a program for Windows")

        def swapped(appdir):
            self.replace(appdir / package.RUNTIME / "bin" / package.PYTHON, b"MZ" + bytes(200), 0o755)
        self.refused(swapped, r"bin/python3\.12 is a program for Windows")

    def test_a_library_for_another_machine_or_a_newer_system(self):
        self.refused(lambda appdir: self.replace(appdir / "usr/lib/libother.so.1", synthetic_elf(183), 0o755), r"libother\.so\.1 is not for x86_64")
        self.refused(lambda appdir: self.replace(appdir / "usr/lib/libold.so.1", b"\x7fELF\x01\x01" + bytes(60), 0o755), r"libold\.so\.1: .*not a 64-bit")

        def newer(appdir):
            path = appdir / package.PROGRAM
            self.replace(path, path.read_bytes().replace(b"\0GLIBC_2.29\0", b"\0GLIBC_2.38\0"), 0o755)
        self.assertIn(b"\0GLIBC_2.29\0", (APPDIR / package.PROGRAM).read_bytes())
        self.refused(newer, r"it_takes_one needs GLIBC_2\.38, newer than 2\.31")

        def older(appdir):
            path = appdir / "usr/lib/compat/libstdc++.so.6"
            newest = package._offered(appdir, "GLIBCXX").encode()
            self.replace(path, path.read_bytes().replace(b"GLIBCXX_3.4.3", b"GLIBCXX_3.4.0"), 0o755)
            self.assertNotEqual(package._offered(appdir, "GLIBCXX").encode(), newest)
        self.refused(older, r"it_takes_one needs GLIBCXX_")

    def test_library_folders_of_the_host(self):
        program = APPDIR / package.PROGRAM
        for options, reason in ((("--force-rpath", "--set-rpath", "/usr/local/lib"), "RPATH outside the package: /usr/local/lib"), (("--force-rpath", "--set-rpath", "$ORIGIN/../../../lib"), "RPATH outside the package"),
                                (("--set-interpreter", "/opt/ld.so"), "asks for the loader /opt/ld.so")):
            data = self.elf_with(program, *options)
            self.refused(lambda appdir, data=data: self.replace(appdir / package.PROGRAM, data, 0o755), reason)

        def runpath(appdir):
            path = appdir / "usr/lib" / next((APPDIR / "usr/lib").glob("libSDL3*")).name
            plain = self.temp / "plain"
            shutil.copyfile(path, plain)
            run("patchelf", "--remove-rpath", plain)
            run("patchelf", "--set-rpath", "$ORIGIN", plain)
            self.replace(path, plain.read_bytes(), 0o755)
            plain.unlink()
        self.refused(runpath, "has a RUNPATH")

    def test_a_library_that_is_missing(self):
        self.refused(lambda appdir: next((appdir / "usr/lib").glob("libSDL3*")).unlink(), r"it_takes_one needs libSDL3\.so\.0")
        self.refused(lambda appdir: (appdir / "usr/lib/compat/libstdc++.so.6").unlink(), r"needs libstdc\+\+\.so\.6")
        data = self.elf_with(APPDIR / package.RUNTIME / "bin" / package.PYTHON, "--add-needed", "libcrypt.so.1")
        self.refused(lambda appdir: self.replace(appdir / package.RUNTIME / "bin" / package.PYTHON, data, 0o755), r"python3\.12 needs libcrypt\.so\.1")

    def test_private_text_in_programs_and_files(self):
        folder = "/home/maria.silva/src/launcher"
        for name, data, reason in ((package.PROGRAM, folder.encode(), "a home folder"), (package.PROGRAM, folder.encode("utf-16-le"), "a home folder"), (package.PROGRAM, b"x" + folder.encode("utf-16-le"), "a home folder"),
                                   (package.PROGRAM, "C:\\Users\\Maria\\x".encode("utf-16-le"), "a personal folder"), (package.PROGRAM, str(ROOT).encode(), "the folder of the project"),
                                   (f"{APP}/config/profiles.json", b"/mnt/s/build", "a home folder"), (f"{APP}/tools/common.py", b"ghp_" + b"a" * 36, "a credential")):
            def plant(appdir, name=name, data=data):
                path = appdir / name
                self.replace(path, path.read_bytes() + b"\0" + data + b"/\0", 0o755 if name == package.PROGRAM else 0o644)
            with self.subTest(name=name, data=data):
                self.refused(plant, f"{re.escape(name)} holds {reason}")

    def test_what_never_belongs_in_it(self):
        for name in ("usr/bin/logs/launcher_001.log", f"{APP}/mod/ItTakesOne_100_P.pak", f"{APP}/config/local.json", f"{APP}/tools/__pycache__/common.cpython-312.pyc", "usr/share/it-takes-one/user/x.sav",
                     f"{APP}/tools/test.ps1", f"{APP}/config/Original.as", "usr/lib/libx.so.debug",
                     "usr/lib/GE-Proton11-19/version", "usr/share/Proton 9.0/dist", "usr/lib/SteamLinuxRuntime_4/VERSIONS.txt", "usr/bin/pressure-vessel-wrap", "usr/bin/wine64", "usr/bin/ito-proton-probe",
                     f"{APP}/tools/proton_components.json", f"{APP}/tools/proton_env.py"):
            with self.subTest(name=name):
                self.refused(lambda appdir, name=name: self.replace(appdir / name, b"x"), "does not belong to the package")

    def test_what_has_to_be_there(self):
        names = [f"{package.APP_ID}.desktop", package.ICON_FILE, package.METAINFO, "AppRun", f"{package.RUNTIME}/cacert.pem", f"{package.SHARE}/fonts/DejaVuSans.ttf", f"{APP}/tools/proton.py", f"{APP}/config/mod.json"]
        for name in names:
            with self.subTest(name=name):
                self.refused(lambda appdir, name=name: (appdir / name).unlink(), f"{re.escape(name)} is missing")
        for name in ("SDL3", "Python", "AppImage runtime", "DejaVu fonts", "GPL-2.0"):
            with self.subTest(license=name):
                self.refused(lambda appdir, name=name: (appdir / package.LICENSES / f"{name}.txt").unlink(), f"the license of {re.escape(name)} is missing")
        self.refused(lambda appdir: next((appdir / APP / "mod").rglob("*.as")).unlink(), "the mod is not the one of the project")

    def test_icons_descriptions_links_and_permissions(self):
        self.refused(lambda appdir: self.replace(appdir / package.ICON_FILE, package.icon(64)), "is not a PNG of 256x256")
        desktop = (APPDIR / f"{package.APP_ID}.desktop").read_bytes()
        self.refused(lambda appdir: self.replace(appdir / f"{package.APP_ID}.desktop", desktop.replace(b"Exec=AppRun", b"Exec=/usr/bin/it_takes_one")), "the desktop entry says Exec=/usr")
        self.refused(lambda appdir: self.replace(appdir / package.METAINFO, b"<component/>"), "does not name version")
        self.refused(lambda appdir: self.replace(appdir / "AppRun", (ROOT / "packaging/linux/AppRun").read_bytes(), 0o755), "AppRun is not the one of the project")
        self.refused(lambda appdir: (appdir / "usr/lib/libz.so").symlink_to("/lib/x86_64-linux-gnu/libz.so.1"), r"libz\.so leads out of the package")
        self.refused(lambda appdir: (appdir / "usr/lib/libz.so").symlink_to("gone.so"), r"libz\.so leads nowhere")
        self.refused(lambda appdir: self.replace(appdir / package.PROGRAM, (APPDIR / package.PROGRAM).read_bytes(), 0o644), "it_takes_one is not executable")
        self.refused(lambda appdir: self.replace(appdir / f"{APP}/config/mod.json", (APPDIR / f"{APP}/config/mod.json").read_bytes(), 0o600), "has the permissions 600")

    def test_a_changed_start_or_description_is_refused(self):
        for name, reason in (("AppRun", "AppRun is not the one of the project"), (package.METAINFO, "the description is not the one of the project")):
            data = (APPDIR / name).read_bytes() + b"<!-- added -->\n"
            with self.subTest(name=name):
                self.refused(lambda appdir, name=name, data=data: self.replace(appdir / name, data, 0o755 if name == "AppRun" else 0o644), reason)

    def test_only_what_was_staged_is_accepted(self):
        """Each of these passes the check of the contents, which is why a finished image is compared file by file."""
        module, library = f"{package.RUNTIME}/lib/{package.PYTHON}/os.py", "usr/lib/compat/libgcc_s.so.1"
        plants = ((f"{APP}/tools/extra.py", b"print(1)\n", 0o644, "was not staged"), (module, (APPDIR / module).read_bytes() + b"# changed\n", 0o644, "is not as it was staged"),
                  ("usr/lib/libextra.so.1", (APPDIR / library).read_bytes(), 0o755, "was not staged"), ("usr/bin/helper", (APPDIR / package.PROGRAM).read_bytes(), 0o755, "was not staged"),
                  (module, (APPDIR / module).read_bytes(), 0o755, "is not as it was staged"))
        for name, data, mode, reason in plants:
            with self.subTest(name=name, mode=mode):
                appdir = self.copy()
                self.replace(appdir / name, data, mode)
                self.assertEqual(package.differences(appdir, APPDIR), [f"{name} {reason}"])
                shutil.rmtree(appdir)
        appdir = self.copy()
        self.assertEqual(package.differences(appdir, APPDIR), [])
        (appdir / module).unlink()
        (appdir / ".DirIcon").unlink()
        (appdir / ".DirIcon").symlink_to("AppRun")
        self.assertEqual(package.differences(appdir, APPDIR), [".DirIcon is not as it was staged", f"{module} was staged and is not there"])
        self.replace(appdir / package.PROGRAM, b"another build", 0o755)
        self.assertNotIn(f"{package.PROGRAM} is not as it was staged", package.differences(appdir, APPDIR, package.OF_THE_BUILD))
        (appdir / package.PROGRAM).unlink()
        self.assertIn(f"{package.PROGRAM} was staged and is not there", package.differences(appdir, APPDIR, package.OF_THE_BUILD))

    def test_the_notices_speak_of_this_package(self):
        notices = sorted((ROOT / "packaging/linux/licenses").glob("*.txt"))
        self.assertTrue(notices)
        for path in notices:
            with self.subTest(notice=path.name):
                self.assertNotRegex(path.read_text(encoding="utf-8"), r"(?i)odin|leifthrasir|THIRD-PARTY-LICENSES|SYSTEM-PACKAGES|\.exe\b|ci-deps")

    def test_an_appdir_with_files_is_never_staged_over(self):
        (self.temp / "x").write_text("mine")
        with self.assertRaisesRegex(package.PackageError, "not empty"):
            package.stage(self.temp, APPDIR / package.PROGRAM, Path("python"), "0" * 64, Path("fonts"), [])
        self.assertEqual((self.temp / "x").read_text(), "mine")
        (self.temp / "x").unlink()


class StartTests(PackageCase):
    """AppRun with the stand-in, which has the launcher's libraries and its commands for a terminal."""

    def start(self, appdir, *arguments, **variables):
        environment = {"PATH": "/usr/bin:/bin", "HOME": str(self.temp / "home"), "LANG": "C.UTF-8", **variables}
        return run(appdir / "AppRun", *arguments, env=environment, cwd=self.temp)

    def test_it_starts_from_a_folder_with_spaces_and_other_letters(self):
        appdir = self.copy("Jogos do João 日本")
        done = self.start(appdir, "um", "dois três", "--x=a b", "")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(re.findall(r"^argument (.*)$", done.stdout, re.M), ["um", "dois três", "--x=a b", ""])
        self.assertIn(f"variable APPDIR={appdir}\n", done.stdout)
        self.assertRegex(done.stdout, r"(?m)^SDL 30\d+$")

    def test_the_libraries_of_steam_do_not_replace_its_own(self):
        appdir = self.copy()
        foreign = self.temp / "steam-runtime"
        foreign.mkdir()
        name = next((appdir / "usr/lib").glob("libSDL3*")).name
        shutil.copyfile("/lib/x86_64-linux-gnu/libz.so.1", foreign / name)
        self.assertEqual(self.start(appdir, "x", LD_LIBRARY_PATH=str(foreign)).returncode, 0)

    def test_the_check_runs_the_packages_python_and_keeps_its_files_outside(self):
        appdir = self.copy("read only")
        before = sorted(path.relative_to(appdir) for path in appdir.rglob("*"))
        done = self.start(appdir, "--check", PYTHONHOME="/usr", PYTHONPATH="/foreign")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        for part in ("Python " + package.pins("launcher/python-runtime-linux.txt")["version"] + " of the launcher", "@ito\tresult\tok=1", "launcher: version " + common.MOD_VERSION):
            self.assertIn(part, done.stdout)
        self.assertTrue((self.temp / "home/.local/share/ItTakesOne/logs").is_dir())
        self.assertEqual(sorted(path.relative_to(appdir) for path in appdir.rglob("*")), before)

    def test_as_an_appimage_the_files_go_beside_it(self):
        mount, image = self.copy("mount"), self.temp / "Meus Jogos" / "It Takes One.AppImage"
        image.parent.mkdir()
        image.write_bytes(synthetic_elf()[:8] + b"AI\x02" + bytes(200))
        done = self.start(mount, "--check", APPIMAGE=str(image))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("AppImage, Python", done.stdout)
        self.assertTrue((image.parent / "ItTakesOne/logs").is_dir())
        self.assertFalse((self.temp / "home").exists())
        # An update puts another file in the place of this one and leaves the folder alone.
        kept = image.parent / "ItTakesOne/user/save.bin"
        kept.parent.mkdir()
        kept.write_bytes(b"sentinel")
        image.unlink()
        image.write_bytes(synthetic_elf()[:8] + b"AI\x02" + bytes(300))
        self.assertEqual(self.start(mount, "--check", APPIMAGE=str(image)).returncode, 0)
        self.assertEqual(kept.read_bytes(), b"sentinel")

    def test_no_folder_that_can_be_written_is_told(self):
        appdir = self.copy()
        done = self.start(appdir, "--check", ITO_DATA_DIR=str(appdir / "data"))
        self.assertEqual(done.returncode, 1)
        self.assertIn("ITO_DATA_DIR cannot be used", done.stderr)
        self.assertFalse((appdir / "data").exists())

    def test_the_own_libstdcpp_is_used_only_when_the_system_has_an_older_one(self):
        text = (APPDIR / "AppRun").read_text(encoding="utf-8")
        need = int(re.search(r"GLIBCXX_3\\\.4\\\.' (\d+)", text)[1])
        for known, used in ((need, False), (need - 1, True)):
            appdir = self.copy(f"system {known}")
            system = self.temp / f"lib{known}"
            system.mkdir()
            (system / "libstdc++.so.6").write_bytes(b"\0GLIBCXX_3.4.%d\0" % known)
            (system / "libgcc_s.so.1").write_bytes(b"\0GCC_14\0")
            changed = re.sub(r"for dir in .*; do", f"for dir in '{system}'; do", text)
            self.replace(appdir / "AppRun", changed.encode(), 0o755)
            told = self.start(appdir, "x").stdout
            self.assertEqual(f"variable LD_LIBRARY_PATH={appdir}/usr/lib/compat\n" in told, used, told)


@unittest.skipUnless(RUNTIME.is_file(), "the pinned AppImage runtime is not in the store of UbuntuBuild")
class ImageTests(PackageCase):
    """The reader of a finished AppImage on a small file made here. It says nothing about the real one."""

    def image(self, folder, runtime=None, name="Test.AppImage"):
        squash, image = self.temp / "squash", self.temp / name
        done = run("mksquashfs", folder, squash, "-noappend", "-no-progress", "-quiet", "-root-owned", "-processors", "1", "-comp", "gzip", "-Xcompression-level", "1")
        self.assertEqual(done.returncode, 0, done.stderr)
        image.write_bytes((runtime or RUNTIME.read_bytes()) + squash.read_bytes())
        image.chmod(0o755)
        squash.unlink()
        self.addCleanup(lambda: image.unlink(missing_ok=True))
        return image

    def test_the_runtime_the_checksum_and_the_contents(self):
        folder = self.temp / "small"
        folder.mkdir()
        (folder / "AppRun").write_text("#!/bin/sh\n")
        image = self.image(folder)
        sums = image.with_name(image.name + ".sha256")
        self.addCleanup(lambda: sums.unlink(missing_ok=True))
        with mock.patch.object(package, "check", lambda appdir: sorted(path.name for path in appdir.iterdir())):
            sums.write_text(f"{common.sha256_of(image)}  {image.name}\n", encoding="ascii")
            self.assertEqual(package.check_image(image, RUNTIME, sums), ["AppRun"])
            sums.write_text(f"{'0' * 64}  {image.name}\n", encoding="ascii")
            self.assertIn("the checksum file is not the one of this AppImage", package.check_image(image, RUNTIME, sums))
            sections = elf_file.read(RUNTIME.read_bytes()).sections
            start, size = sections[".upd_info"]
            filled = bytearray(RUNTIME.read_bytes())
            filled[start:start + size] = b"x" * size
            self.assertEqual(package.check_image(self.image(folder, bytes(filled)), RUNTIME), ["AppRun"], "what appimagetool writes is no difference")
            filled[sections[".text"][0]] ^= 1
            self.assertEqual(package.check_image(self.image(folder, bytes(filled)), RUNTIME), ["the runtime in the AppImage is not the pinned one"])
            self.assertEqual(package.check_image(self.image(folder, synthetic_elf() + bytes(100)), RUNTIME), ["not a type 2 AppImage"])
        self.assertTrue(any("is missing" in problem for problem in package.check_image(self.image(folder), RUNTIME)), "the contents are really checked")
        image = self.image(folder)
        with mock.patch.object(package, "check", lambda appdir: []):
            self.assertEqual(package.check_image(image, RUNTIME, staged=folder), [])
            (folder / "later").write_text("changed after the image was written")
            self.assertEqual(package.check_image(image, RUNTIME, staged=folder), ["later was staged and is not there"])

    def test_the_check_of_the_finished_file_starts_it(self):
        """tests/check_appimage.sh itself, on an AppImage with the stand-in for the launcher."""
        check = lambda image: run("bash", ROOT / "tests/check_appimage.sh", image, sys.executable, RUNTIME, APPDIR, cwd=ROOT, env={**os.environ, "TMPDIR": str(self.temp)})
        image = self.image(APPDIR, name="Whole.AppImage")
        sums = image.with_name(image.name + ".sha256")
        self.addCleanup(lambda: sums.unlink(missing_ok=True))
        sums.write_text(f"{common.sha256_of(image)}  {image.name}\n", encoding="ascii")
        done = check(image)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        for name in ("runtime, checksum and contents", "start without FUSE", "the files of the player go beside it"):
            self.assertIn(f"{name} ... ok", done.stdout)
        self.assertRegex(done.stdout, "start through FUSE [.]{3} (ok|skipped 'no FUSE here')")
        sums.write_text(f"{'0' * 64}  {image.name}\n", encoding="ascii")
        done = check(image)
        self.assertEqual(done.returncode, 1)
        self.assertIn("runtime, checksum and contents ... FAIL", done.stdout)
        sums.unlink()
        planted = self.copy("planted")
        self.replace(planted / APP / "tools/extra.py", b"print(1)\n")
        image = self.image(planted, name="Planted.AppImage")
        sums = image.with_name(image.name + ".sha256")
        self.addCleanup(lambda: sums.unlink(missing_ok=True))
        sums.write_text(f"{common.sha256_of(image)}  {image.name}\n", encoding="ascii")
        done = check(image)
        self.assertEqual(done.returncode, 1)
        self.assertIn(f"{APP}/tools/extra.py was not staged", done.stdout)


class NameTests(unittest.TestCase):
    def test_the_name_and_the_places_are_the_ones_the_updater_expects(self):
        self.assertEqual(package.package_name("1.2.3"), "ItTakesOne-v1.2.3-x86_64.AppImage")
        config = (ROOT / "launcher/src/update_config.cpp").read_text(encoding="utf-8")
        self.assertIn("-x86_64.AppImage", config)
        script = (ROOT / "tools/package-linux.sh").read_text(encoding="utf-8")
        self.assertIn('"$name.sha256"', script)

    def test_windows_files_are_unknown_to_the_elf_reader(self):
        for data in (b"", b"MZ" + bytes(100), b"\x7fELF", b"\x7fELF\x02\x01\x01" + bytes(20)):
            with self.assertRaises(elf_file.ElfError):
                elf_file.read(data)


if __name__ == "__main__":
    sys.exit(unittest.main())
