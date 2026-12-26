"""Breaks the Linux support on purpose, in a copy, and expects its own tests to notice for the right reason."""
import concurrent.futures
import os
import re
import shutil
import subprocess
import sys
import unittest

from helpers import ROOT, isolated_dir
from linux_setup import ON_LINUX

PROTON, SESSION, STEAM, PACKAGE = (f"tools/{name}.py" for name in ("proton", "session", "steam_library", "linux_package"))
STEAM_TESTS, LAUNCH, INSTALL, FACTS, REFUSAL = "test_linux_steam", "test_linux_launch", "test_linux_install", "test_linux_facts", "test_linux_package.RefusalTests"
# (what is broken, file, text, replacement, test that must fail, what it must say)
# A break that ends programs is kept to the copy's own temporary folder: the other suites run beside it.
MUTATIONS = (
    ("the prefix of Steam is used", PROTON, '"STEAM_COMPAT_DATA_PATH": str(prefix.data)', '"STEAM_COMPAT_DATA_PATH": str(steam_library.apps(library) / "compatdata" / APP_ID)',
     f"{LAUNCH}.StartTests.test_the_prefix_of_steam_is_only_read_and_the_own_one_is_kept", r"the original game or a Steam file changed"),
    ("a prefix that leads to other saves is taken", PROTON, "    prefix.lead(links)\n    prefix.check()\n", "    prefix.lead(links)\n", f"{LAUNCH}.SaveTests.test_a_prefix_with_another_local_folder_stops_the_start", r"LauncherError not raised"),
    ("a folder with saves is replaced by a link", PROTON, "            elif link.exists():\n                raise ", "            elif link.exists():\n                import shutil; shutil.rmtree(link)\n            elif not link:\n                raise ",
     f"{LAUNCH}.SaveTests.test_a_folder_with_saves_in_place_of_the_link_stops_the_start", r"LauncherError not raised"),
    ("a change of the original saves is not seen", PROTON, "        if saves.is_dir():\n            return saves\n", "", f"{LAUNCH}.SaveTests.test_a_change_of_the_original_saves_is_said", "AssertionError"),
    ("another library of Steam is ignored", STEAM, "                found.append(_outside(steam, Path(path)))", "                notes.append(path)", f"{STEAM_TESTS}.DetectionTests.test_more_libraries_a_card_and_a_drive_with_spaces", r"Lists differ: \[\] != "),
    ("a path with other letters is cut", STEAM, 'data.decode("utf-8", errors="replace")', 'data.decode("ascii", errors="ignore")', f"{STEAM_TESTS}.DetectionTests.test_more_libraries_a_card_and_a_drive_with_spaces", "AssertionError"),
    ("an argument of the game is lost", PROTON, '"waitforexitandrun"), str(program), *arguments]', '"waitforexitandrun"), str(program), *arguments[:-1]]', f"{LAUNCH}.StartTests.test_the_game_gets_every_argument_and_its_own_folders", r"-UserDir="),
    ("an argument of the sandbox is lost", PROTON, "steam_library.FLATPAK_ID, *line[1:]]", "steam_library.FLATPAK_ID, *line[2:]]", f"{STEAM_TESTS}.FlatpakCommandTests.test_the_start_goes_into_the_sandbox_with_every_argument", "AssertionError"),
    ("the end of the starter is taken for the end of the game", SESSION, "            while True:\n                now = time.monotonic()\n                if game and", "            while process.poll() is None:\n                now = time.monotonic()\n                if game and",
     f"{LAUNCH}.FollowTests.test_the_game_is_followed_after_the_program_that_started_it_ended", r"not greater than"),
    ("the folder of the prefix is left to Proton", PROTON, "        self.prefix.data.mkdir(parents=True, exist_ok=True)  # Proton leaves this to Steam and fails without it\n", "", f"{LAUNCH}.StartTests.test_a_session_with_the_mod", r"pfx\.lock|could not prepare"),
    ("why a prefix could not be made is lost", PROTON, "no usable prefix\", *said)", "no usable prefix\")", f"{LAUNCH}.RefusalTests.test_a_prefix_that_cannot_be_made", r"pressure-vessel: the reason' not found"),
    ("the code of the first process is told as the game's", SESSION, "                        outcome.first_code = 0\n", "                        pass\n", f"{LAUNCH}.FollowTests.test_a_first_process_that_hands_over_to_the_game", r"LauncherError"),
    ("a helper hides an error of the game", SESSION, "if handed_over and now - since >= HANDOVER_SECONDS:", "if handed_over:", f"{LAUNCH}.FollowTests.test_a_helper_that_ends_right_after_the_game_hides_no_error", r"LauncherError not raised"),
    ("the libraries of the launcher reach Proton", PROTON, 'for name in ("LD_LIBRARY_PATH", "LD_PRELOAD", "PATH",', 'for name in ("LD_PRELOAD", "PATH",', f"{LAUNCH}.StartTests.test_nothing_of_the_launcher_reaches_the_game", r"Lists differ: \['LD_LIBRARY_PATH'\] != \[\]"),
    ("the Python of the launcher reaches Proton", PROTON, 'DROPPED = ("PYTHONHOME", "PYTHONPATH", ', "DROPPED = (", f"{LAUNCH}.StartTests.test_nothing_of_the_launcher_reaches_the_game", r"PYTHONHOME"),
    ("another Proton takes the place of the chosen one", PROTON, "tool = known.get(name.lower())\n", "tool = known.get(name.lower()) or next(iter(known.values()), None)\n", f"{STEAM_TESTS}.SelectionTests.test_a_choice_that_is_gone_is_never_replaced", r"Unavailable not raised"),
    ("programs of another prefix are ended", "tools/linux_processes.py", '(prefix.parent if prefix.name == "pfx" else prefix) == wanted:', '(prefix).startswith(os.path.realpath(os.environ["TMPDIR"])):', f"{LAUNCH}.FollowTests.test_another_game_and_another_prefix_are_not_touched", r"-15 is not None"),
    ("the hidden run reaches the player's saves", "tools/launcher_backend.py", "{proton.SAVES: stage.saves, ", "{proton.SAVES: layout.saves, ", f"{INSTALL}.PreparationTests.test_the_scripts_are_prepared_through_proton_away_from_every_save", r"b'hidden run' != b'original campaign'"),
    ("scripts prepared on the other system are taken", "tools/fast_start.py", '        parts.append("proton")', "        pass", f"{INSTALL}.PreparationTests.test_scripts_of_the_other_system_are_not_taken", r"'([0-9a-f]{64})' == '"),
    ("a report has no facts of the system", "tools/launcher_backend.py", "if ON_WINDOWS else linux_facts.lines(MOD_VERSION):", "if ON_WINDOWS else []:", f"{FACTS}.SessionTests.test_a_crash_before_the_title_screen", "AssertionError"),
    ("a report does not say which part failed", SESSION, 'log.session(f"problem area: {AREAS[outcome.state]}"', 'log.session("the session ended"', f"{FACTS}.SessionTests.test_a_crash_before_the_title_screen", "AssertionError"),
    ("a report names a folder of the player", "tools/report_privacy.py", "        for match in LIBRARY.finditer(text):", "        for match in ():", f"{FACTS}.PrivacyTests", r"/games/<name>"),
    ("a supported version is no longer known", "config/profiles.json", '"win-2021-02-19"', '"win-2021-02-18"', "test_multiversion.RegistryTests", r"2021-02-18"),
    ("the Python of Windows is packed", PACKAGE, '    elif data[:2] == b"MZ":', '    elif data[:2] == b"--":', f"{REFUSAL}.test_the_python_of_windows", "AssertionError"),
    ("a library for another machine is packed", PACKAGE, "if elf.machine != elf_file.X86_64:", "if not elf.machine:", f"{REFUSAL}.test_a_library_for_another_machine_or_a_newer_system", r"is not for x86_64' not in"),
    ("a newer glibc is asked for", PACKAGE, 'GLIBC = "2.31"', 'GLIBC = "2.39"', f"{REFUSAL}.test_a_library_for_another_machine_or_a_newer_system", r"needs GLIBC_2"),
    ("a library folder of the host is searched", PACKAGE, 'if not entry.startswith(("$ORIGIN", "${ORIGIN}")) or not _inside(appdir, folder):', 'if not entry:', f"{REFUSAL}.test_library_folders_of_the_host", r"RPATH outside the package"),
    ("a private path is packed", PACKAGE, "    problems = _check_private(rel, data)\n", "    problems = []\n", f"{REFUSAL}.test_private_text_in_programs_and_files", r"holds a credential|a home folder"),
    ("a library that is not there is not missed", PACKAGE, '    for name in elf.needed:\n', '    for name in ():\n', f"{REFUSAL}.test_a_library_that_is_missing", r"needs libSDL3"),
)
WORKERS = 2


@unittest.skipUnless(ON_LINUX, "the Linux support is tested on Linux")
class MutationTests(unittest.TestCase):
    maxDiff = None

    @staticmethod
    def copy(base, number):
        root = base / f"copy{number}"
        (base / f"temp{number}").mkdir()
        ignored = shutil.ignore_patterns("__pycache__", "local.json", "node_modules")
        for folder in ("config", "docs", "launcher", "mod", "packaging", "tests", "tools"):
            shutil.copytree(ROOT / folder, root / folder, ignore=ignored, symlinks=True)
        for file in ROOT.iterdir():
            if file.is_file():
                shutil.copyfile(file, root / file.name)
        return root

    @staticmethod
    def run_tests(root, name):
        temp = str(root.with_name(root.name.replace("copy", "temp")))
        done = subprocess.run([sys.executable, "-I", "-B", "-u", str(root / "tests/run.py"), name], cwd=root, env={**os.environ, "TMPDIR": temp}, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=60, stdin=subprocess.DEVNULL)
        return done.returncode, done.stdout + done.stderr

    def survivors(self, root, mutations):
        for test in dict.fromkeys(mutation[4] for mutation in mutations):
            code, output = self.run_tests(root, test)
            if code or "skipped=" in output:
                return [f"{test} does not pass in the unbroken copy\n{output[-1500:]}"]
        found = []
        for title, file, old, new, test, said in mutations:
            path = root / file
            good = path.read_text(encoding="utf-8")
            if good.count(old) != 1:
                found.append(f"{title}: its text is there {good.count(old)} times in {file}")
                continue
            path.write_text(good.replace(old, new), encoding="utf-8")
            code, output = self.run_tests(root, test)
            path.write_text(good, encoding="utf-8")
            if code == 0:
                found.append(f"{title}: {test} did not notice")
            elif not re.search(said, output) or re.search("Failed to import|SyntaxError|NameError", output):
                found.append(f"{title}: {test} failed for another reason\n{output[-900:]}")
        return found

    def test_every_break_is_noticed(self):
        with isolated_dir("linux_mutations") as base, concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
            work = [pool.submit(self.survivors, self.copy(base, number), MUTATIONS[number::WORKERS]) for number in range(WORKERS)]
            problems = [problem for job in work for problem in job.result()]
        print(f"counterproofs: {len(MUTATIONS) - len(problems)} of {len(MUTATIONS)} detected")
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
