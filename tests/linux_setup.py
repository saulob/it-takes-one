"""A Steam for Linux with its containers and compatibility tools, made of small headless programs in a temp folder. The stand-in for Proton
makes a prefix like the real one and starts the stand-in for the game under the name Wine would give it. Nothing real is started or read."""
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

import launcher_setup
from helpers import common, install_profile

import fast_start
import launcher_backend as backend
import linux_processes
import proton
import steam_library

ON_LINUX = sys.platform.startswith("linux")
REG = """WINE REGISTRY Version 2

[Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Explorer\\\\Shell Folders] 1700000000
"Local AppData"="C:\\\\users\\\\steamuser\\\\AppData\\\\Local"

[Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Explorer\\\\User Shell Folders] 1700000000
#time=1da0000000
"AppData"=str(2):"%USERPROFILE%\\\\AppData\\\\Roaming"
"Local AppData"=str(2):"%USERPROFILE%\\\\AppData\\\\Local"

[Volatile Environment] 1700000000
"USERPROFILE"="C:\\\\users\\\\steamuser"
"""
# {python}, {plan}: the interpreter and the file that says what the game does. What Proton was given is written beside the plan.
PROTON = r'''#!{python} -I
import json, os, pathlib, subprocess, sys, time
verb, program, arguments = sys.argv[1], sys.argv[2], sys.argv[3:]
plan = json.loads(pathlib.Path({plan!r}).read_text(encoding="utf-8"))
data = pathlib.Path(os.environ["STEAM_COMPAT_DATA_PATH"])
with open({plan!r} + ".calls", "a", encoding="utf-8") as calls:
    calls.write(json.dumps(dict(tool=os.path.abspath(sys.argv[0]), verb=verb, program=program, arguments=arguments, cwd=os.getcwd(), environment=dict(os.environ))) + "\n")
pfx = data / "pfx"
print(plan.get("says", ""), flush=True)
(data / "pfx.lock").open("a").close()  # the real one ends here when its folder is missing
if not (pfx / "user.reg").is_file() and not plan.get("no_prefix"):
    (pfx / "drive_c/users/steamuser/AppData/Local").mkdir(parents=True, exist_ok=True)
    (pfx / "drive_c/windows/system32").mkdir(parents=True, exist_ok=True)
    (pfx / "dosdevices").mkdir(exist_ok=True)
    for letter, target in (("c:", "../drive_c"), ("z:", "/")):
        if not (pfx / "dosdevices" / letter).is_symlink():
            (pfx / "dosdevices" / letter).symlink_to(target)
    (pfx / "user.reg").write_text({reg!r}, encoding="utf-8")
    (data / "version").write_text("9.0-200\n", encoding="utf-8")
if program.lower().endswith("rundll32.exe"):
    sys.exit(plan.get("prefix_code", 0))
if plan.get("proton_only"):
    time.sleep(plan.get("proton_seconds", 0))
    sys.exit(plan["proton_only"])
name = "Z:" + program.replace("/", "\\")
code = "import os, sys\nBASE = os.environ['STEAM_COMPAT_DATA_PATH'] + '/pfx/drive_c/users/steamuser/AppData/Local'\n" + plan.get("game", "pass")
environment = dict(os.environ, PYTHONHOME=sys.base_prefix)
game = subprocess.Popen([name, "-S", "-c", code, *arguments], executable=sys.executable, env=environment, start_new_session=bool(plan.get("detached")))
if plan.get("detached"):
    sys.exit(0)
code = game.wait()
time.sleep(plan.get("linger", 0))
sys.exit(code & 0xFF)
'''
ENTRY = """#!/bin/sh
printf '%s\\n' "$@" >> '{calls}.container'
while [ "$1" != -- ]; do shift; done
shift
exec "$@"
"""
EVENT = "import pathlib; folder = pathlib.Path(BASE, 'ItTakesTwo/Saved/SaveGames'); folder.mkdir(parents=True, exist_ok=True); (folder / 'itp_00001_01_01_Menu_main_menu.sav').write_bytes(b''); "


def vdf(name, content):
    def body(value, depth):
        return "".join(f'{chr(9) * depth}"{key}"\n{chr(9) * depth}{{\n{body(item, depth + 1)}{chr(9) * depth}}}\n' if isinstance(item, dict) else f'{chr(9) * depth}"{key}"\t\t"{item}"\n'
                       for key, item in value.items())
    return body({name: content}, 0)


def write(path, text, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)
    return path


class FakeSteam:
    """One installation of Steam below a home folder."""

    def __init__(self, folder: Path, plan: Path):
        self.folder, self.plan = folder, plan
        for name in ("config", "steamapps/common", "ubuntu12_32"):
            (folder / name).mkdir(parents=True, exist_ok=True)
        self.libraries = [folder]
        self.write_libraries()
        self.process = None

    def write_libraries(self):
        write(self.folder / "steamapps" / "libraryfolders.vdf", vdf("libraryfolders", {str(number): {"path": str(path)} for number, path in enumerate(self.libraries)}))

    def add_library(self, path):
        (path / "steamapps" / "common").mkdir(parents=True, exist_ok=True)
        self.libraries.append(path)
        self.write_libraries()
        return path

    def add_runtime(self, appid="1628350", name="SteamLinuxRuntime_sniper", library=None):
        apps = (library or self.folder) / "steamapps"
        folder = apps / "common" / name
        write(folder / "toolmanifest.vdf", vdf("manifest", {"version": "2", "commandline": "/_v2-entry-point --verb=%verb% --"}))
        write(folder / "VERSIONS.txt", "#Name\tVersion\ndepot\t3.0.20260101.1\t\n")
        write(folder / "_v2-entry-point", ENTRY.format(calls=self.plan), 0o755)
        write(apps / f"appmanifest_{appid}.acf", vdf("AppState", {"appid": appid, "installdir": name}))
        return folder

    def _fill(self, folder, runtime):
        manifest = {"version": "2", "commandline": "/proton %verb%", **({"require_tool_appid": runtime} if runtime else {})}
        write(folder / "toolmanifest.vdf", vdf("manifest", manifest))
        write(folder / "proton", PROTON.replace("{python}", sys.executable).replace("{plan!r}", repr(str(self.plan))).replace("{reg!r}", repr(REG)), 0o755)
        write(folder / "version", f"1733428093 {folder.name.lower().replace(' ', '-')}\n")
        return folder

    def add_proton(self, name="Proton 9.0", library=None, runtime="1628350"):
        return self._fill((library or self.folder) / "steamapps" / "common" / name, runtime)

    def add_custom(self, name="GE-Proton9-20", runtime="1628350", base=None):
        folder = self._fill((base or self.folder / "compatibilitytools.d") / name, runtime)
        write(folder / "compatibilitytool.vdf", vdf("compatibilitytools", {"compat_tools": {name: {"install_path": ".", "display_name": name, "from_oslist": "windows", "to_oslist": "linux"}}}))
        return folder

    def choose(self, **names):
        """choose(game="proton_9", every="proton_experimental") as the player does in Steam."""
        mapping = {appid: {"name": names[key], "config": "", "priority": "250"} for key, appid in (("game", steam_library.APP_ID), ("every", "0")) if key in names}
        write(self.folder / "config" / "config.vdf", vdf("InstallConfigStore", {"Software": {"Valve": {"Steam": {"CompatToolMapping": mapping}}}}))

    def open(self):
        """A process that looks like the Steam client from outside."""
        program = self.folder / "ubuntu12_32" / "steam"
        shutil.copyfile("/bin/sleep", program)
        program.chmod(0o755)
        self.process = subprocess.Popen([str(program), "300"], stdin=subprocess.DEVNULL)
        # Popen may return a moment before the system gives the process its new name.
        if not wait_until(lambda: linux_processes.name(self.process.pid) == "steam"):
            raise RuntimeError("the stand-in for Steam did not start")
        return self.process

    def close(self):
        if self.process:
            self.process.kill()
            self.process.wait()
            self.process = None


@unittest.skipUnless(ON_LINUX, "the start through Proton exists on Linux only")
class LinuxCase(launcher_setup.LauncherCase):
    """The launcher of launcher_setup.LauncherCase, with its game in a Steam for Linux and without its stand-ins for the start and the saves."""

    proton_name = "Proton 9.0"
    library_name = "home/player/.local/share/Steam"
    timing = {"HANDOVER_SECONDS": 0.6, "LINGER_SECONDS": 1.0, "POLL_SECONDS": 0.05, "APPEAR_SECONDS": 8.0}

    def add_tools(self):
        self.runtime = self.steam.add_runtime()
        self.proton = self.steam.add_proton(self.proton_name)

    def setUp(self):
        super().setUp()
        self.home = self.temp / "home" / "player"
        self.plan = self.temp / "plan.json"
        self.plan_game()
        self.steam = FakeSteam(self.library, self.plan)
        self.add_tools()
        self.addCleanup(self.steam.close)
        self.original = self.library / "steamapps/compatdata/1426210/pfx" / proton.LOCAL / "ItTakesTwo"
        self.original.parent.mkdir(parents=True)
        shutil.copytree(self.saves, self.original)
        self.saves = self.original
        for patch in self._linux_patches:
            patch.stop()
        self._patches = [patch for patch in self._patches if patch not in self._linux_patches]
        variables = {name: value for name, value in os.environ.items() if name not in ("XDG_DATA_HOME", "STEAM_EXTRA_COMPAT_TOOLS_PATHS")}
        environment = mock.patch.dict(os.environ, {**variables, "HOME": str(self.home)}, clear=True)
        environment.start()
        self.addCleanup(environment.stop)
        self.data = self.root / "user" / "proton"
        self.addCleanup(lambda: linux_processes.end(lambda: linux_processes.in_prefix(self.data)))
        for name, value in self.timing.items():
            quick = mock.patch.object(backend.session, name, value)
            quick.start()
            self.addCleanup(quick.stop)

    def plan_game(self, game="pass", **more):
        self.plan.write_text(json.dumps({"game": game, **more}), encoding="utf-8")

    def calls(self, prefix=False):
        path = Path(f"{self.plan}.calls")
        found = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.is_file() else []
        return [call for call in found if prefix or not call["program"].endswith("rundll32.exe")]

    def play(self, now=True):
        return backend.play(self.layout, self.log, now=now)

    def refused_play(self, kind, now=True):
        with self.assertRaises(backend.LauncherError) as caught:
            self.play(now)
        self.assertEqual(caught.exception.kind, kind, caught.exception.message)
        return caught.exception

    def session_text(self, number=1):
        return (self.layout.logs / f"it_takes_one_{number:03d}.log").read_text(encoding="utf-8")


def wait_until(condition, seconds=10.0):
    end = time.monotonic() + seconds
    while not condition():
        if time.monotonic() > end:
            return False
        time.sleep(0.05)
    return True


__all__ = ["EVENT", "FakeSteam", "LinuxCase", "ON_LINUX", "backend", "common", "fast_start", "install_profile", "linux_processes", "proton", "steam_library", "vdf", "wait_until", "write"]
