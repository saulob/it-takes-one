"""Breaks the native part of the Linux launcher on purpose and expects its own tests to notice. Only the broken object is compiled again, from a
copy laid over its source, and linked in front of the good ones; the build folder is only read."""
import concurrent.futures
import json
import os
import re
import shlex
import subprocess
import unittest
from pathlib import Path

from helpers import ROOT, isolated_dir

BUILD = os.environ.get("ITO_TEST_BUILD", "")
LINUX, WINDOW = "ito-linux-tests", "ito-launcher-tests"
UPDATES = "updater/update_controller.cpp"
# (what is broken, file, text, replacement, source to compile, program, its part, what it must say)
MUTATIONS = (
    ("the Python of the system is started", "src/python_backend.h", 'resources_ / "runtime" / "bin" / "python3"', 'std::filesystem::path("/usr/bin/python3")', "tests/linux_tests.cpp", LINUX, "--launcher", "FAILED linux_tests.cpp.*backend.Start"),
    ("the player's files go into the mount", "src/data_root.cpp", "    if (!appdir.empty() && trg::update::PathIsWithin(folder, appdir)) return false;\n", "    (void)appdir;\n", "", LINUX, "--launcher", r"FAILED linux_tests.cpp.*local/share/ItTakesOne"),
    ("the libraries of the package stay in the environment", "src/environment_linux.cpp", 'for (const char* name : {"LD_LIBRARY_PATH", "LD_PRELOAD"})', 'for (const char* name : {"LD_PRELOAD"})', "", LINUX, "--launcher", "FAILED linux_tests.cpp.*LD_LIBRARY_PATH"),
    ("the update of the other platform is chosen", "src/update_config.cpp", 'core_version + "-x86_64.AppImage"', 'core_version + "-windows-x64.zip"', "", LINUX, "--updates", r"FAILED linux_tests.cpp.*x86_64\.AppImage"),
    ("an update with another hash is taken", UPDATES, "    if (actual != expected) {", "    if (false) {", "", LINUX, "--updates", r"FAILED .*\[another hash"),
    ("an update without a hash is taken", UPDATES, "    if (config.package_kind == UpdatePackageKind::kAppImage) {\n      return IsAppImageFile(download_path) ? std::string() :", "    if (config.package_kind == UpdatePackageKind::kAppImage) {\n      return true ? std::string() :",
     "", LINUX, "--updates", r"FAILED .*\[(not an AppImage|a program that is no AppImage)"),
    ("the new version is started inside the old mount", "updater/update_platform.cpp", "Spawn(appimage, arguments, appimage.parent_path(), error)", 'Spawn(std::filesystem::path(std::getenv("APPDIR")) / "usr/bin/it_takes_one", arguments, appimage.parent_path(), error)',
     "", LINUX, "--updates", "FAILED .*BeginInstall.*could not be started|FAILED .*BeginInstall.*Could not start"),
    ("the new version is told the old mount", "updater/update_platform.cpp", 'name != "APPIMAGE" && name != "APPDIR"', 'name != "APPIMAGE"', "", LINUX, "--updates", r"FAILED .*APPDIR="),
    ("a controller moves no focus", "src/host.cpp", " | ImGuiConfigFlags_NavEnableGamepad;", ";", "", WINDOW, "--deck", "FAILED launcher_tests.cpp"),
    ("a controller does not reach the main button", "src/page.cpp", " || (page && down(ImGuiKey_GamepadStart))", "", "", WINDOW, "--deck", "FAILED launcher_tests.cpp"),
)
WORKERS = 4
SECONDS = 60


@unittest.skipUnless(BUILD, "the compiled Linux test programs are needed: tools/test.ps1")
class NativeMutationTests(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        run = lambda *words: subprocess.run(["ninja", "-C", BUILD, "-t", *words], capture_output=True, text=True, encoding="utf-8", timeout=SECONDS, check=True).stdout
        cls.objects = {(entry["output"], entry["file"]): entry["command"] for entry in json.loads(run("compdb"))}
        cls.links = {program: run("commands", "-s", f"bin/{program}").strip().splitlines()[-1] for program in (LINUX, WINDOW)}

    def problem(self, folder, mutation):
        title, file, old, new, source, program, part, said = mutation
        launcher = next(Path(path).parents[1] for _output, path in self.objects if path.endswith("/tests/linux_tests.cpp"))
        good = (launcher / file).read_text(encoding="utf-8")
        if good.count(old) != 1:
            return f"{title}: its text is there {good.count(old)} times in {file}"
        folder.mkdir()
        broken, overlay = folder / Path(file).name, folder / "overlay.yaml"
        broken.write_text(good.replace(old, new), encoding="utf-8")
        overlay.write_text(json.dumps({"version": 0, "roots": [{"name": str(launcher / file), "type": "file", "external-contents": str(broken)}]}), encoding="utf-8")
        path = str(launcher / (source or file))
        output, command = next(((output, command) for (output, compiled), command in self.objects.items() if compiled == path and (program in output or "lib" in output or "ito_" in output)), ("", ""))
        if not output:
            return f"{title}: {path} is no source of the build"
        made, linked = str(folder / "broken.o"), str(folder / program)
        words = shlex.split(re.sub(r" -MD| -M[TF] \S+", "", command).replace(f"-o {output}", f"-o {shlex.quote(made)}"))
        done = subprocess.run([*words, "-w", "-ivfsoverlay", str(overlay)], cwd=BUILD, capture_output=True, text=True, timeout=SECONDS)
        if done.returncode:
            return f"{title}: does not compile\n{done.stderr[-900:]}"
        link = self.links[program].replace(f" {output} ", f" {made} ", 1) if f" {output} " in self.links[program] else re.sub(r" (\S+\.o) ", rf" {made} \1 ", self.links[program], count=1)
        done = subprocess.run(["bash", "-c", link.replace(f"-o bin/{program}", f"-o {shlex.quote(linked)}")], cwd=BUILD, capture_output=True, text=True, timeout=SECONDS)
        if done.returncode or not Path(linked).is_file():
            return f"{title}: does not link\n{(done.stdout + done.stderr)[-900:]}"
        temp = folder / "temp"
        temp.mkdir()
        done = subprocess.run([linked, part], cwd=ROOT, env={**os.environ, "TMPDIR": str(temp)}, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=SECONDS, stdin=subprocess.DEVNULL)
        output = done.stdout + done.stderr
        if done.returncode == 0:
            return f"{title}: {program} {part} did not notice"
        return "" if re.search(said, output) else f"{title}: {program} {part} failed for another reason\n{output[-900:]}"

    def test_every_break_is_noticed(self):
        with isolated_dir("native") as base, concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
            problems = [problem for problem in pool.map(lambda item: self.problem(base / str(item[0]), item[1]), enumerate(MUTATIONS)) if problem]
        print(f"counterproofs: {len(MUTATIONS) - len(problems)} of {len(MUTATIONS)} detected")
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
