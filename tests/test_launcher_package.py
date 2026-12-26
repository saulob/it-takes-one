"""The launcher's folder and the build.ps1 options around it, on fake programs. Nothing is compiled, downloaded or opened."""
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from helpers import ROOT, common, isolated_dir

import overlay
import package_launcher as package
import package_release as release

PWSH = shutil.which("pwsh") or shutil.which("powershell")
BUILD = ROOT / "tools" / "build.ps1"
RUNTIME = ROOT / "build" / "deps" / "python-3.13.9-embed-amd64.zip"


class PackageTests(unittest.TestCase):
    def setUp(self):
        self._dir = isolated_dir("package")
        self.temp = self._dir.__enter__()
        self.addCleanup(self._dir.__exit__, None, None, None)
        self.out = self.temp / "It Takes One ü"
        self.exe = self.temp / "built.exe"
        self.exe.write_bytes(b"launcher 1")
        self.updater = self.temp / "updater.exe"
        self.updater.write_bytes(b"updater 1")
        self.license = self.temp / "LICENSE"
        self.license.write_text("terms", encoding="utf-8")
        self.runtime = self.archive("runtime.zip", {"python.exe": b"python", "LICENSE.txt": b"psf", "python313.zip": b"library"})

    def archive(self, name, files):
        path = self.temp / name
        with zipfile.ZipFile(path, "w") as target:
            for entry, data in files.items():
                target.writestr(entry, data)
        return path

    def package(self, out=None, runtime=None, sha256=None):
        runtime = runtime or self.runtime
        return package.package(out or self.out, self.exe, self.updater, runtime, sha256 or common.sha256_of(runtime), [("Example", self.license)])

    def tree(self):
        return {path.relative_to(self.out).as_posix(): path.read_bytes() for path in self.out.rglob("*") if path.is_file()}

    def test_the_folder_has_the_program_the_tools_the_mod_and_python(self):
        self.package()
        files = self.tree()
        self.assertEqual({name.split("/")[0] for name in files}, {"it_takes_one.exe", "trg-updater.exe", "app", "runtime"})
        self.assertEqual({name.rsplit("/", 1)[1] for name in files if name.startswith("app/tools/")}, set(package.TOOLS))
        mod = {path.relative_to(ROOT / "mod").as_posix() for path in (ROOT / "mod").rglob("*") if path.is_file() and "__pycache__" not in path.parts}
        self.assertEqual({name.removeprefix("app/mod/") for name in files if name.startswith("app/mod/")}, mod)
        self.assertEqual(files["app/licenses/Example.txt"], b"terms")
        self.assertEqual(files["runtime/python.exe"], b"python")

    def test_the_profiles_keep_no_folder_of_the_development_pc(self):
        self.package()
        shipped = json.loads((self.out / "app/config/profiles.json").read_text(encoding="utf-8"))
        original = common.read_json(ROOT / "config" / "profiles.json")
        self.assertEqual(shipped["defaults"], {"settings": original["defaults"]["settings"]})
        self.assertEqual(shipped["profiles"], original["profiles"])
        digest = json.loads((self.out / "app/config/mod.json").read_text(encoding="utf-8"))["digest"]
        self.assertEqual(digest, overlay.compute_mod_digest())

    def test_the_list_names_every_file_and_nothing_of_the_player(self):
        self.package()
        (self.out / "user").mkdir()
        (self.out / "user/launcher.json").write_bytes(b"{}")
        self.package()
        text = (self.out / "app/files.txt").read_bytes()
        self.assertNotIn(b"\r", text)
        listed = text.decode("ascii").splitlines()
        shipped = [name for name in self.tree() if not name.startswith("user/") and not name.endswith("/.ito_part")]
        self.assertEqual(listed, sorted(shipped))
        self.assertIn("app/files.txt", listed)
        self.assertIn("app/licenses/Example.txt", listed)

    def test_a_folder_with_an_unfinished_update_is_left_alone(self):
        self.package()
        (self.out / "trg-updater.pending").write_bytes(b"format=1")
        before = self.tree()
        with self.assertRaisesRegex(package.PackageError, "interrupted"):
            self.package()
        self.assertEqual(self.tree(), before)

    def test_no_file_of_the_game_is_in_the_package(self):
        self.package()
        names = {path.name.lower() for path in self.out.rglob("*") if path.is_file()}
        self.assertFalse([name for name in names if name.endswith((".pak", ".uasset", ".umap", ".uexp", ".cache", ".dll", ".bik", ".bk2")) or name == "ittakestwo.exe"])
        originals = {entry["original_sha256"] for entry in common.read_json(ROOT / "mod" / "manifest.json")["patches"]}
        shipped = {common.sha256_of(path) for path in (self.out / "app").rglob("*") if path.is_file()}
        self.assertFalse(originals & shipped)

    def test_nothing_of_the_proton_tests_ships_or_is_known_to_what_ships(self):
        self.package()
        names = re.compile(r"proton(?!\.py$)|steamlinuxruntime|pressure-vessel|^wine|probe", re.I)
        self.assertEqual([name for name in self.tree() if any(names.search(part) for part in name.split("/"))], [])
        sources = [ROOT / "tools" / name for name in package.TOOLS] + [ROOT / "tools/build.ps1", ROOT / "tools/package_launcher.py", ROOT / "tools/linux_package.py", ROOT / "tools/package-linux.sh"]
        sources += [path for folder in ("src", "updater") for path in (ROOT / "launcher" / folder).rglob("*") if path.is_file()]
        pattern = re.compile(r"ITO_PROTON|ITO_PROBE|proton_env|proton_components|proton[-_]probe|steamrt4/images|proton-ge-custom")
        self.assertEqual([path.name for path in sources if pattern.search(path.read_text(encoding="utf-8", errors="replace"))], [])

    def test_the_downloads_and_programs_of_the_tests_stay_out_of_git(self):
        ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("/build/", ignored, "where ito-proton-probe.exe is compiled")
        self.assertRegex((ROOT / "tools/test-linux.sh").read_text(encoding="utf-8"), r"ITO_PROTON_TEST=\$\{UB_PROJECT_CACHE:\?\}/", "the downloads belong outside the repository")

    def test_every_tool_a_shipped_tool_imports_is_shipped(self):
        local = {path.stem for path in (ROOT / "tools").glob("*.py")}
        for name in package.TOOLS:
            for node in ast.walk(ast.parse((ROOT / "tools" / name).read_text(encoding="utf-8"))):
                names = [alias.name for alias in node.names] if isinstance(node, ast.Import) else [node.module] if isinstance(node, ast.ImportFrom) else []
                for module in names:
                    if module in local:
                        self.assertIn(f"{module}.py", package.TOOLS, f"imported by {name}")

    def test_a_rebuild_keeps_the_game_the_saves_and_the_logs(self):
        self.package()
        kept = {"game/prepared/Nuts/x.pak": b"game", "user/launcher.json": b"{}", "user/AppData/Local/ItTakesTwo/SaveData.Nuts": b"save",
                "logs/launcher_001.log": b"log"}
        for name, data in kept.items():
            (self.out / name).parent.mkdir(parents=True, exist_ok=True)
            (self.out / name).write_bytes(data)
        stale = self.out / "app/mod/removed_since.as"
        stale.write_bytes(b"old")
        self.exe.write_bytes(b"launcher 2")
        self.package()
        files = self.tree()
        self.assertEqual({name: files.get(name) for name in kept}, kept)
        self.assertEqual(files["it_takes_one.exe"], b"launcher 2")
        self.assertFalse(stale.exists())
        self.assertEqual(sorted(path.name for path in self.out.iterdir()), ["app", "game", "it_takes_one.exe", "logs", "runtime", "trg-updater.exe", "user"])

    def test_a_failed_rebuild_keeps_the_previous_launcher(self):
        self.package()
        before = self.tree()
        self.exe.write_bytes(b"launcher 2")
        with mock.patch.object(package, "fill_app", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.package()
        after = self.tree()
        self.assertEqual({name: after.get(name) for name in before}, before)
        self.package()
        self.assertFalse(any(path.name.startswith(".") for path in self.out.iterdir()))

    def test_a_build_killed_between_the_two_renames_can_be_repeated(self):
        self.package()
        (self.out / "app").rename(self.out / ".app.old")
        self.package()
        self.assertTrue((self.out / "app/tools/launcher_backend.py").is_file())
        self.assertFalse((self.out / ".app.old").exists())

    def assert_tidy(self):
        self.assertFalse([path.name for path in self.out.iterdir() if path.name.startswith(".") or path.name.endswith((".new", ".old"))])

    def locked(self, relative, seconds=None):
        """An open handle, as a scanner holds one: Windows then refuses to move the folders above the file."""
        handle = open(self.out / relative, "rb")
        self.addCleanup(handle.close)
        if seconds is not None:
            timer = threading.Timer(seconds, handle.close)
            timer.start()
            self.addCleanup(timer.cancel)
        return handle

    def upgrade(self):
        self.package()
        before = self.tree()
        self.exe.write_bytes(b"launcher 2")
        self.license.write_text("new terms", encoding="utf-8")
        return before

    def test_consecutive_builds_give_the_same_folder(self):
        self.package()
        first = self.tree()
        for _build in range(3):
            self.package()
            self.assertEqual(self.tree(), first)
        self.assert_tidy()

    def test_the_staging_of_a_failed_build_does_not_stop_the_next(self):
        self.package()
        for name in (".app.new/content/mod/manifest.json", ".app.new/tools/common.py", ".runtime.new/python.exe", ".it_takes_one.exe.new",
                     ".app.new/.ito_part", "it_takes_one.exe.new"):
            (self.out / name).parent.mkdir(parents=True, exist_ok=True)
            (self.out / name).write_bytes(b"stale")
        self.package()
        self.assertEqual({name.split("/")[0] for name in self.tree()} - {"it_takes_one.exe.new"}, {"it_takes_one.exe", "trg-updater.exe", "app", "runtime"})
        self.assertFalse((self.out / "app/content").exists())

    def test_a_build_stopped_in_the_middle_of_the_swap_keeps_the_previous_parts(self):
        before = self.upgrade()
        for name in ("app", "runtime", "it_takes_one.exe"):
            (self.out / name).rename(self.out / f".{name}.old")
        with mock.patch.object(package, "fill_app", side_effect=OSError("stopped")), self.assertRaises(OSError):
            self.package()
        self.assertEqual({name: data for name, data in self.tree().items() if not name.startswith(".")}, before)

    @unittest.skipUnless(sys.platform == "win32", "Windows file locking")
    def test_a_file_held_for_a_moment_only_delays_the_build(self):
        self.upgrade()
        self.locked("app/tools/common.py", seconds=0.6)
        self.package()
        self.assertEqual(self.tree()["it_takes_one.exe"], b"launcher 2")
        self.assert_tidy()

    @unittest.skipUnless(sys.platform == "win32", "Windows file locking")
    def test_new_files_held_for_a_moment_only_delay_the_build(self):
        real = package.fill_app

        def scanned(folder, licenses):
            real(folder, licenses)
            handle = open(folder / "mod" / "manifest.json", "rb")
            threading.Timer(0.6, handle.close).start()

        with mock.patch.object(package, "fill_app", scanned):
            self.package()
        self.assertTrue((self.out / "app/mod/manifest.json").is_file())
        self.assert_tidy()

    @unittest.skipUnless(sys.platform == "win32", "Windows file locking")
    def test_access_denied_to_any_part_keeps_the_whole_previous_launcher(self):
        before = self.upgrade()
        for held in ("app/tools/common.py", "runtime/python.exe", "it_takes_one.exe"):
            with self.subTest(held=held), mock.patch.object(package, "RETRY_DELAYS", (0.01, 0.01)):
                handle = self.locked(held)
                with self.assertRaises(PermissionError):
                    self.package()
                handle.close()
                self.assertEqual({name: data for name, data in self.tree().items() if name in before}, before)
                self.assertTrue(all((self.out / name).exists() for name in ("app", "runtime", "it_takes_one.exe")))
        self.package()
        self.assert_tidy()

    def test_a_failed_replacement_undoes_the_parts_already_replaced(self):
        before = self.upgrade()
        rename = Path.rename

        def failing(source, target):
            if source.name == ".runtime.new":
                raise OSError("replacement failed")
            return rename(source, target)

        with mock.patch.object(Path, "rename", failing), self.assertRaisesRegex(OSError, "replacement failed"):
            self.package()
        self.assertEqual({name: data for name, data in self.tree().items() if name in before}, before)

    @unittest.skipUnless(sys.platform == "win32", "Windows file locking")
    def test_an_old_part_that_cannot_be_removed_does_not_fail_the_build(self):
        self.upgrade()
        remove = package.remove_own_tree

        def held(folder, last=None):
            if folder.name.endswith(".old"):
                raise PermissionError(13, "Access is denied", str(folder))
            remove(folder, last)

        with mock.patch.object(package, "remove_own_tree", held), mock.patch.object(package, "RETRY_DELAYS", ()):
            self.package()
        self.assertEqual(self.tree()["it_takes_one.exe"], b"launcher 2")
        self.package()
        self.assert_tidy()

    def test_the_command_line_returns_1_when_access_is_denied(self):
        arguments = ["--out", str(self.out), "--exe", str(self.exe), "--updater", str(self.updater), "--runtime", str(self.runtime), "--runtime-sha256", common.sha256_of(self.runtime)]
        self.assertEqual(package.main(arguments), 0)
        with mock.patch.object(package, "swap", side_effect=PermissionError(13, "Access is denied")):
            self.assertEqual(package.main(arguments), 1)

    def test_refused_outputs(self):
        foreign = self.temp / "Documents"
        foreign.mkdir()
        (foreign / "letter.txt").write_text("mine")
        for out in (foreign, self.temp / "steamapps" / "common" / "ItTakesTwo", ROOT, ROOT / "tools", ROOT / "build", ROOT.parent, Path(self.temp.anchor), Path("relative")):
            if out == ROOT / "build" and not (out.is_dir() and any(out.iterdir())):
                continue
            with self.subTest(out=out), self.assertRaises(package.PackageError):
                self.package(out)
        self.assertEqual([path.name for path in foreign.iterdir()], ["letter.txt"])

    def test_python_with_another_hash_or_an_escaping_entry_is_refused(self):
        with self.assertRaisesRegex(package.PackageError, "SHA-256"):
            self.package(sha256="0" * 64)
        self.assertFalse(self.out.exists())
        with self.assertRaisesRegex(package.PackageError, "unexpected entry"):
            self.package(runtime=self.archive("escape.zip", {"../outside.exe": b"x"}))
        self.assertFalse((self.out / "outside.exe").exists())
        with self.assertRaisesRegex(package.PackageError, "has no"):
            self.package(runtime=self.archive("empty.zip", {"readme.txt": b"x"}))

    def test_a_running_launcher_or_game_blocks_the_build(self):
        self.package()
        before = self.tree()
        with mock.patch.object(package.processes, "running_under", return_value=[42]), self.assertRaisesRegex(package.PackageError, "PID 42"):
            self.package()
        self.assertEqual(self.tree(), before)

    @unittest.skipUnless(sys.platform == "win32" and RUNTIME.is_file(), "the pinned Python package is not in build\\deps yet (tools\\build.ps1 fetches it)")
    def test_the_shipped_python_runs_the_shipped_backend(self):
        # A short path: the launcher refuses long ones.
        out = self.temp / "o"
        self.package(out, runtime=RUNTIME)
        self.assertLessEqual(len(package.TOOLS), len(list((out / "app/tools").iterdir())))
        code = (f"import sys; sys.path.insert(0, {str(out / 'app/tools')!r}); import launcher_backend as b, common; "
                "print(common.ROOT); print(sys.version_info[:2]); print(len(common.load_profiles()['profiles']))")
        env = {name: value for name, value in os.environ.items() if not name.upper().startswith(("PYTHON", "ITO_"))}
        env["PATH"] = str(Path(os.environ["SystemRoot"]) / "System32")
        result = subprocess.run([str(out / "runtime/python.exe"), "-I", "-B", "-c", code], capture_output=True, text=True, timeout=30, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(Path(result.stdout.split("\n")[0].strip()).resolve(), (out / "app").resolve())
        result = subprocess.run([str(out / "runtime/python.exe"), "-I", "-B", str(out / "app/tools/launcher_backend.py"), "--help"],
                                capture_output=True, text=True, timeout=30, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("install", result.stdout)


@unittest.skipUnless(sys.platform == "win32" and PWSH, "needs PowerShell on Windows")
class BuildOptionTests(unittest.TestCase):
    """build.ps1 with its launcher step replaced, so nothing is built."""

    def run_build(self, *arguments, fails=False):
        with isolated_dir("buildopt") as temp:
            tools = temp / "repo" / "tools"
            tools.mkdir(parents=True)
            for name in ("build.ps1", "prepare.ps1", "_common.ps1", "_progress.ps1"):
                shutil.copyfile(ROOT / "tools" / name, tools / name)
            build = "throw 'the launcher does not compile'" if fails else 'Write-Host "LAUNCHER $Output JOBS $Jobs"'
            (tools / "_launcher_build.ps1").write_text(f"function Build-ItoLauncher($Output, $Jobs) {{ {build} }}\n"
                                                       'function Start-ItoLauncher($Launcher) { Write-Host "OPEN $Launcher"; return 7 }\n', encoding="utf-8")
            (tools / "_linux.ps1").write_text("function Invoke-ItoLinuxScript($Name, $Arguments) { Write-Host \"LINUX $Name $Arguments\"; return " + ("4" if fails else "0") + " }\n", encoding="utf-8")
            (tools / "launch.ps1").write_text("Write-Host 'GAME started'\n", encoding="utf-8")
            (tools / "prepare_game.py").write_text("import sys\nprint('GAME', *sys.argv[1:])\nsys.exit(5)\n", encoding="utf-8")
            (temp / "repo" / "config").mkdir()
            logs = temp / "logs"
            defaults = {"game": str(temp / "game"), "prepared": str(temp / "prepared"), "logs": str(logs)}
            (temp / "repo/config/profiles.json").write_text(json.dumps({"defaults": {"settings": {}}}), encoding="utf-8")
            (temp / "repo/config/local.json").write_text(json.dumps(defaults), encoding="utf-8")
            script, *rest = arguments
            result = subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-File", str(tools / script), *rest], cwd=temp, capture_output=True, text=True,
                                    timeout=60, stdin=subprocess.DEVNULL)
            self.assertFalse((temp / "game").exists() or (temp / "prepared").exists())
            return result.returncode, result.stdout + result.stderr, temp

    def test_without_options_only_the_launcher_is_built(self):
        code, text, temp = self.run_build("build.ps1")
        self.assertEqual(code, 0, text)
        self.assertIn(rf"repo\build\launcher JOBS 4", text)
        self.assertNotIn("GAME", text)
        self.assertNotIn("OPEN", text)

    def test_run_opens_the_launcher_and_returns_its_exit_code_without_touching_the_game(self):
        code, text, _temp = self.run_build("build.ps1", "-Run", "-LauncherOutput", "My Launcher")
        self.assertEqual(code, 7, text)
        self.assertRegex(text, r"OPEN .*My Launcher.it_takes_one\.exe")
        self.assertLess(text.index("LAUNCHER "), text.index("OPEN "))
        self.assertNotIn("GAME", text)

    def test_the_linux_launcher_and_its_package_are_built_by_their_own_scripts(self):
        for option, script in (("-Linux", "build.sh"), ("-LinuxPackage", "package-linux.sh")):
            with self.subTest(option=option):
                code, text, _temp = self.run_build("build.ps1", option, "-Jobs", "6")
                self.assertEqual(code, 0, text)
                self.assertIn(f"LINUX {script} --jobs 4", text)
                for other in ("LAUNCHER ", "GAME", "OPEN"):
                    self.assertNotIn(other, text)
                code, text, _temp = self.run_build("build.ps1", option, fails=True)
                self.assertEqual(code, 4, text)
                code, text, _temp = self.run_build("build.ps1", option, "-Run")
                self.assertEqual(code, 2, text)
                self.assertNotIn("LINUX", text)

    def test_a_failed_build_opens_nothing(self):
        code, text, _temp = self.run_build("build.ps1", "-Run", fails=True)
        self.assertEqual(code, 1, text)
        self.assertIn("does not compile", text)
        self.assertNotIn("OPEN", text)

    def test_run_is_not_combinable_with_the_development_copy(self):
        for option in (["-Prepare"], ["-CompileOnly"], ["-RunGame"], ["-Scope", "0"]):
            with self.subTest(option=option):
                code, text, _temp = self.run_build("build.ps1", "-Run", *option)
                self.assertEqual(code, 2, text)
                self.assertIn("-RunGame starts the development copy", text)
                self.assertNotIn("OPEN", text)
                self.assertNotIn("GAME update", text)

    def test_the_launcher_is_waited_for_and_its_exit_code_returned(self):
        with isolated_dir("open launcher") as temp:
            folder = temp / "It Takes One [x]"
            folder.mkdir()
            # A console program that fails without arguments; no window is created.
            shutil.copyfile(Path(os.environ["SystemRoot"]) / "System32" / "where.exe", folder / "it_takes_one.exe")
            code = (f". '{ROOT / 'tools' / '_common.ps1'}'; . '{ROOT / 'tools' / '_launcher_build.ps1'}'; "
                    f"exit (Start-ItoLauncher '{folder / 'it_takes_one.exe'}')")
            result = subprocess.run([PWSH, "-NoProfile", "-NonInteractive", "-Command", code], capture_output=True, text=True, timeout=30,
                                    stdin=subprocess.DEVNULL)
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)

    def test_another_launcher_folder_and_fewer_jobs(self):
        code, text, temp = self.run_build("build.ps1", "-LauncherOutput", "My Launcher", "-Jobs", "2")
        self.assertEqual(code, 0, text)
        self.assertIn("My Launcher JOBS 2", text)
        self.assertNotIn("GAME", text)

    def test_the_game_folder_options_never_build_the_launcher(self):
        for arguments in (["build.ps1", "-Prepare"], ["build.ps1", "-Scope", "0"], ["build.ps1", "-CompileOnly"], ["prepare.ps1"]):
            with self.subTest(arguments=arguments):
                code, text, _temp = self.run_build(*arguments)
                self.assertNotEqual(code, 0)
                self.assertIn("GAME update", text)
                self.assertNotIn("LAUNCHER", text)

    def test_options_of_both_are_refused(self):
        code, text, _temp = self.run_build("build.ps1", "-LauncherOutput", "x", "-Prepare")
        self.assertEqual(code, 2, text)
        self.assertNotIn("LAUNCHER", text)
        self.assertNotIn("GAME", text)

    def test_the_build_reads_no_game_and_opens_nothing(self):
        text = (ROOT / "tools" / "_launcher_build.ps1").read_text(encoding="utf-8") + (ROOT / "tools" / "package_launcher.py").read_text(encoding="utf-8")
        script = (ROOT / "tools" / "_launcher_build.ps1").read_text(encoding="utf-8")
        opener = script[script.index("function Start-ItoLauncher"):script.index("# Builds it_takes_one.exe")]
        self.assertEqual(text.count("Start-Process @start"), 1)
        self.assertNotRegex(text, r"(?m)^[^#\n]*Start-Process (?!@start)")
        self.assertIn("FilePath = $Launcher", opener)
        self.assertNotIn("Start-ItoLauncher", script.replace(opener, ""))
        for token in ("launcher_backend.py install", "prepare_game", "E:\\\\", "defaults.game"):
            self.assertNotIn(token, text.replace('"prepare_game.py"', ""))


class ProjectLicenseTests(unittest.TestCase):
    def test_the_project_license_and_its_source_address_ship_with_the_program(self):
        self.assertIn("Version 2, June 1991", (ROOT / "LICENSE").read_text(encoding="utf-8"))
        build = (ROOT / "tools" / "_launcher_build.ps1").read_text(encoding="utf-8")
        self.assertIn("$licenses['GPL-2.0'] = Join-Path $script:RepoRoot 'LICENSE'", build)
        notice = (ROOT / "launcher" / "licenses" / "It Takes One.txt").read_text(encoding="utf-8")
        for words in ("GPL-2.0-or-later", "GPL-2.0.txt", "https://github.com/saulob/it-takes-one"):
            self.assertIn(words, notice)


    def test_the_bug_report_service_keeps_its_own_license_and_stays_out_of_the_program(self):
        service = ROOT / "server" / "it-takes-one-bug-reports"
        self.assertEqual(json.loads((service / "package.json").read_text(encoding="utf-8"))["license"], "GPL-2.0-only")
        self.assertIn("is licensed under GPL-2.0-only", (ROOT / "README.md").read_text(encoding="utf-8"))
        with self.assertRaises(release.ReleaseError):
            release.check_name("server/it-takes-one-bug-reports/src/worker.js")


if __name__ == "__main__":
    unittest.main()
