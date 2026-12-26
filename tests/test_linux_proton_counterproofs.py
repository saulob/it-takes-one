"""Breaks the start through the real Proton, the launcher or what was written down of it, and expects the checks of the real scenarios to say so."""
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from probe_setup import MINUTE, OTHER_PROGRAM, QUICK
from proton_setup import ProtonCase, backend, linux_processes, proton, write

SHORT = {**QUICK, "seconds": 2.5}
CRASH = {"seconds": 1.5, "beat": 0.25, "config": 0.1, "end": 3}
# Plays the program's part with a program of Linux and writes what the real one would have written.
ACTOR = """#!/bin/bash
[[ $2 == *rundll32.exe ]] && exec "{real}" "$@"
printf '%s\\n' '{{"event": "start", "role": "main", "pid": 9, "wine": "11.0", "tick": 0, "seconds": 0, "arguments": []}}' '{{"event": "end", "pid": 9, "tick": 2500, "seconds": 2.5, "code": 0}}' >> "{record}"
exec -a "Z:${{2//\\//\\\\}}" /bin/sleep 2.5
"""
WINE_ALONE = """#!/bin/bash
[[ $2 == *rundll32.exe ]] && exec "{real}" "$@"
shift
WINEPREFIX="$STEAM_COMPAT_DATA_PATH/pfx" WINEDEBUG=-all exec "{wine}" "$@"
"""
PROOFS, ATTEMPTED, NOTICED = {}, set(), set()


def proof(number: int, broken: str, reason: str):
    """The check in the body has to fail, and with these words."""
    def wrap(body):
        def test(self):
            ATTEMPTED.add(number)
            with self.assertRaises((AssertionError, KeyError)) as caught:
                body(self)
            self.assertRegex(str(caught.exception), reason, f"{broken}: noticed for another reason")
            NOTICED.add(number)
            print(f"counterproof {number} of 22, {broken}: noticed, {reason}", flush=True)
        PROOFS[number] = broken
        return test
    return wrap


def tearDownModule():
    print(f"counterproofs: {len(NOTICED)} of {len(ATTEMPTED)} detected", flush=True)


class Broken(ProtonCase):
    def again(self, plan, variables=None, title="Proton real | Counter-proof"):
        return self.go(title, plan, variables)

    def tool_with(self, script: str):
        """The chosen tool with its `proton` replaced; everything else, the container included, is the real one."""
        real = Path(os.path.realpath(self.proton))
        self.proton.unlink()
        shutil.copytree(real, self.proton, symlinks=True, copy_function=os.link)
        (self.proton / "proton").rename(self.proton / "proton-real")
        write(self.proton / "proton", script.format(real=self.proton / "proton-real", record=self.record_file, wine=self.proton / "files/bin/wine"), 0o755)

    def send(self, change):
        """What the launcher starts, changed after it was written down."""
        real = proton.Launch.command
        return mock.patch.object(proton.Launch, "command", lambda launch, program, arguments: real(launch, program, change(list(arguments))))


class ToolTests(Broken):
    @proof(1, "a script takes the place of Proton", "did not run in Wine")
    def test_a_script_in_place_of_proton(self):
        self.tool_with(ACTOR)
        self.again(SHORT)
        self.check_proton()

    @proof(2, "Wine alone takes the place of Proton", "Proton's own start of the program was left out")
    def test_wine_alone(self):
        self.tool_with(WINE_ALONE)
        self.again(SHORT)
        self.assertTrue(self.told("start")[0]["wine"])
        self.check_proton()

    @proof(3, "the program of Windows never starts", "did not start once")
    def test_a_program_that_never_starts(self):
        self.tool_with("#!/bin/bash\n[[ $2 == *rundll32.exe ]] && exec \"{real}\" \"$@\"\nexit 0\n")
        result, text = self.again(SHORT)
        self.check_whole_session(result, text, SHORT)

    @proof(9, "another prefix is used", "no process of the program was seen in the launcher's prefix")
    def test_another_prefix(self):
        with mock.patch.object(proton, "prefix_folder", lambda root, _environment: Path(root) / "user" / "another"):
            self.again(SHORT)
        self.addCleanup(lambda: linux_processes.end(lambda: linux_processes.in_prefix(self.root / "user" / "another")))
        self.assertTrue(self.told("start"))
        self.check_proton()

    @proof(16, "a private variable is inherited", "a variable of the launcher reached the game")
    def test_a_private_variable(self):
        image = self.temp / "mount"
        with mock.patch.object(proton, "DROPPED", tuple(name for name in proton.DROPPED if name != "APPIMAGE")):
            self.again(SHORT, {"APPIMAGE": "/x/It.AppImage", "APPDIR": str(image)})
        self.check_environment(image, {})


class TimeTests(Broken):
    @proof(4, "the program ends before its 60 seconds", "ended too early")
    def test_an_early_end(self):
        result, text = self.again({**SHORT, "beat": 1})
        self.check_whole_session(result, text, MINUTE)

    @proof(5, "the signs of life are missing", "heartbeats are missing")
    def test_no_heartbeats(self):
        result, text = self.again({**SHORT, "silent": 1})
        self.check_whole_session(result, text, SHORT)

    @proof(17, "a process is left running", "processes were left running")
    def test_an_orphan(self):
        self.again(SHORT)
        orphan = subprocess.Popen(["sleep", "60"], env={**os.environ, "STEAM_COMPAT_DATA_PATH": str(self.data)}, stdin=subprocess.DEVNULL, start_new_session=True)
        self.addCleanup(lambda: (orphan.kill(), orphan.wait()))
        self.check_nothing_left()

    @proof(18, "the limit of time is ignored", "the limit of time was ignored")
    def test_a_limit_that_is_ignored(self):
        with mock.patch.object(backend.session, "APPEAR_SECONDS", 600):
            self.check_ended_in_time(*self.again(SHORT))

    @proof(19, "the mod never answers", "the mod did not confirm its load")
    def test_no_answer_of_the_mod(self):
        result, text = self.again({name: value for name, value in SHORT.items() if name not in ("mod", "confirm", "check")})
        self.check_whole_session(result, text, SHORT)

    @proof(20, "a line of the log is lost", "the log is incomplete")
    def test_a_lost_line(self):
        real = backend.session.SessionLog.write

        def write_less(log, line, *more, **options):
            return None if "#00003 " in str(line) else real(log, line, *more, **options)
        with mock.patch.object(backend.session.SessionLog, "write", write_less):
            result, text = self.again(SHORT)
        self.check_whole_session(result, text, SHORT)


class EndTests(Broken):
    @proof(6, "an error of the game is told as a good end", "a failed start was told as a good one")
    def test_an_error_told_as_a_good_end(self):
        real = proton.Launch.command
        # Only the exit code is swallowed, between Proton and the launcher.
        with mock.patch.object(proton.Launch, "command", lambda launch, program, arguments: ["/bin/sh", "-c", '"$@"; exit 0', "sh", *real(launch, program, arguments)]):
            result, text = self.again({**CRASH, "mod": 0.3, "confirm": 0.8})
        self.check_failure(result, text, 3, True, 1.5)

    @proof(7, "the exit code is lost", "the exit code is lost")
    def test_a_lost_exit_code(self):
        real = proton.Launch.command
        with mock.patch.object(proton.Launch, "command", lambda launch, program, arguments: ["/bin/sh", "-c", '"$@" || exit 1', "sh", *real(launch, program, arguments)]):
            result, text = self.again(CRASH)
        self.check_failure(result, text, 3, False, 1.5)

    @proof(8, "the first process is taken for the game", "the session did not end well")
    def test_the_first_process_taken_for_the_game(self):
        real, first = proton.Launch.running, []

        def only_the_first(launch):
            first.extend(real(launch)[:1] if not first else [])
            return [pid for pid in first if launch.alive(pid)]
        plan = {**SHORT, "seconds": 5, "role": "bootstrap", "program": OTHER_PROGRAM, "bootstrap": 0.5, "bootstrap_code": 9}
        with mock.patch.object(proton.Launch, "running", only_the_first):
            result, text = self.again(plan)
        self.check_whole_session(result, text, plan)

    @proof(21, "no start works after an error", "no session began|the next start failed")
    def test_no_start_after_an_error(self):
        self.again(CRASH)
        self.proton.unlink()
        self.check_next_start(2, False, "")

    @proof(22, "what an error left reaches the next session", "the next start holds events of the last one")
    def test_what_an_error_left(self):
        """The launcher loses the last events of the session with the error, which the next one then finds."""
        with mock.patch.object(backend.session.EventImporter, "scan", lambda _self: None):
            self.again({**CRASH, "mod": 0.3})
        self.check_next_start(2, False, "")


class FileTests(Broken):
    root_name = "It Takes One d'Ação 日本"

    @proof(10, "-UserDir is left out", "-UserDir is missing")
    def test_no_userdir(self):
        real = backend.session.run

        def run(args):
            args.arguments = [argument for argument in args.arguments if not argument.startswith("-UserDir=")]
            return real(args)
        with mock.patch.object(backend.session, "run", run):
            result, text = self.again(SHORT)
        self.check_whole_session(result, text, SHORT)

    @proof(11, "-UserDir names another folder", "-UserDir led to another folder")
    def test_another_userdir(self):
        real = proton.Launch.path
        with mock.patch.object(proton.Launch, "path", lambda launch, path: real(launch, path) + ("2" if path == self.layout.saves else "")):
            result, text = self.again(SHORT)
        self.check_whole_session(result, text, SHORT)

    @proof(12, "the known folder of Windows is another one", "the known folder of Windows is another place")
    def test_another_known_folder(self):
        def lead(prefix, links):
            prefix.links = {}
            (prefix.local / "ItTakesTwo").mkdir(parents=True, exist_ok=True)
        with mock.patch.object(proton.Prefix, "lead", lead):
            result, text = self.again(SHORT)
        self.check_whole_session(result, text, SHORT)

    @proof(13, "an original save is changed", "an original save changed")
    def test_a_changed_original(self):
        save = next(self.saves.rglob("*.Nuts"))
        before, times = save.read_bytes(), save.stat()
        save.write_bytes(b"changed")
        try:
            result, text = self.again(SHORT)
            self.check_whole_session(result, text, SHORT)
        finally:
            save.write_bytes(before)
            os.utime(save, ns=(times.st_atime_ns, times.st_mtime_ns))

    @proof(14, "an argument is dropped", "an argument did not arrive as it was sent")
    def test_a_dropped_argument(self):
        with self.send(lambda arguments: [argument for argument in arguments if argument != backend.overlay.LAUNCH_ARGUMENTS[0]]):
            result, text = self.again(SHORT)
        self.check_whole_session(result, text, SHORT)

    @proof(15, "a path with other letters is cut", "an argument did not arrive as it was sent")
    def test_a_cut_path(self):
        self.assertTrue(backend.overlay.LAUNCH_ARGUMENTS)
        with mock.patch.object(backend.overlay, "LAUNCH_ARGUMENTS", ["-folder=" + str(self.root)]), \
                self.send(lambda arguments: [argument.encode("ascii", "ignore").decode() for argument in arguments]):
            result, text = self.again(SHORT)
        self.check_whole_session(result, text, SHORT)


class CountTests(unittest.TestCase):
    def test_every_proof_is_here(self):
        self.assertEqual(sorted(PROOFS), list(range(1, 23)))


if __name__ == "__main__":
    unittest.main()
