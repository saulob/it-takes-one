"""Isolated temp folders and a synthetic install for the headless tests."""
from __future__ import annotations

import argparse
import contextlib
import filecmp
import functools
import io
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import common  # noqa: E402
import api_surface  # noqa: E402
import compile_dialog  # noqa: E402
import install_profile  # noqa: E402
import local_folders  # noqa: E402
import patcher  # noqa: E402
import prepare_game  # noqa: E402
import session  # noqa: E402
import start_watch  # noqa: E402

FOLDERS = local_folders.folders()
REAL_GAME = Path(os.environ.get("ITO_GAME") or FOLDERS["game"])
PREPARED = Path(os.environ.get("ITO_PREPARED") or FOLDERS["prepared"])
LOGS = Path(os.environ.get("ITO_LOGS") or FOLDERS["logs"])
# Every original version at hand, only read: tools/test.ps1 -Game sets both.
REAL_GAMES = list(dict.fromkeys([REAL_GAME, *[Path(item) for item in os.environ.get("ITO_GAMES", "").split(os.pathsep) if item]]))
# Also the folders whose scripts, bindings and paks equal another one's.
REAL_FOLDERS = list(dict.fromkeys([*[Path(item) for item in os.environ.get("ITO_FOLDERS", "").split(os.pathsep) if item], *REAL_GAMES]))


def programs(folders: list[Path]) -> dict[Path, list[Path]]:
    """The first folder of each different pair of bindings and executable, with the folders that have the same bytes."""
    binds = {folder: common.sha256_of(folder / install_profile.BINDS) for folder in folders}
    kept: dict[Path, list[Path]] = {}
    for folder in folders:
        exe = folder / install_profile.EXE
        same = next((first for first in kept if binds[first] == binds[folder] and filecmp.cmp(first / install_profile.EXE, exe, shallow=False)), None)
        kept.setdefault(same or folder, []).extend([folder] if same else [])
    return kept


@contextlib.contextmanager
def folder_result(folders, word: str):
    """Says for each folder how it ended, for the summary of tools/test.ps1. The block may set `word` and `detail` of what it gets."""
    result = argparse.Namespace(word=word, detail="")
    try:
        yield result
    except BaseException as error:
        result.word = "FAILED" if isinstance(error, AssertionError) else "INCONCLUSIVE"
        result.detail = f"{type(error).__name__}: {error}".splitlines()[0]
        raise
    finally:
        for folder in folders:
            print(f"result of {folder}: {result.word} {result.detail}".rstrip(), flush=True)


def patch_of(rel: str, original: bytes) -> str:
    """The mod's patch of a script in the form made for this original."""
    manifest = json.loads((ROOT / "mod" / "manifest.json").read_bytes())
    entry = next(entry for entry in manifest["patches"] if entry["path"] == f"{install_profile.SCRIPT_DIR}/{rel}")
    return (ROOT / "mod" / patcher.for_original(entry, common.sha256_bytes(original))["patch"]).read_text(encoding="utf-8")


def temp_base() -> Path:
    base = Path(tempfile.gettempdir()).resolve()
    if common.overlaps(base, ROOT) or base == Path(base.anchor) or common.has_reparse_point(base):
        raise RuntimeError(f"unsafe temp base for tests: {base}")
    return base


@contextlib.contextmanager
def isolated_dir(name: str):
    base = temp_base()
    path = Path(tempfile.mkdtemp(prefix=f"ito_{name}_", dir=base)).resolve()
    try:
        yield path
    finally:
        common.safe_rmtree(path, base)


def simulated_session(root: Path, *, code: int = 0, events: int = 0, dialog: tuple = (), crash: str = "",
                      start_error: OSError | None = None, launcher_error: Exception | None = None):
    """session.run with a process that exists only in Python: (outcome, text of the session log)."""
    saves, log = root / "saves", root / "logs" / "it_takes_one_001.log"
    (saves / "Saved" / "SaveGames").mkdir(parents=True)
    log.parent.mkdir(parents=True)
    log.write_bytes(b"")

    class Process:
        pid, returncode, polls = 4242, None, 0

        def __init__(self):
            self.stdout, self.stderr = io.BytesIO(), io.BytesIO()

        def poll(self):
            self.polls += 1
            if self.polls == 1:
                return None
            for number in range(events):
                (saves / "Saved" / "SaveGames" / f"itp_{number + 1:05d}_01_01_View_x.sav").write_bytes(b"")
            if crash:
                folder = saves / "Saved" / "Crashes" / "UE4CC-simulated_0000"
                folder.mkdir(parents=True, exist_ok=True)
                (folder / "CrashContext.runtime-xml").write_text(
                    "<FGenericCrashContext><RuntimeProperties><CrashType>Crash</CrashType>"
                    f"<ErrorMessage>{crash}</ErrorMessage></RuntimeProperties></FGenericCrashContext>", encoding="utf-8")
            self.returncode = code
            return code

    def start(*_args, **_kwargs):
        if start_error:
            raise start_error
        return Process()

    capture = functools.partial(compile_dialog.CompileErrors, read=lambda _pid: list(dialog))
    args = argparse.Namespace(log=str(log), save_dir=str(saves), exe=str(root / "game.exe"), abslog=False, arguments=[])
    with mock.patch.object(session.subprocess, "Popen", start), mock.patch.object(session.compile_dialog, "CompileErrors", capture), \
            mock.patch.object(session.processes, "descendants", return_value={}), mock.patch.object(session, "POLL_SECONDS", 0), \
            mock.patch.object(session.start_watch, "Probe", lambda _pid, unseen=start_watch.Probe(0): unseen), contextlib.redirect_stdout(io.StringIO()):
        if launcher_error:
            with mock.patch.object(session.EventImporter, "poll", side_effect=launcher_error):
                outcome = session.run(args)
        else:
            outcome = session.run(args)
    return outcome, log.read_text(encoding="utf-8")


def tree_digest(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): common.sha256_of(p) for p in sorted(root.rglob("*")) if p.is_file()}


TARGET_SCRIPT = "Vino/Example/ExampleButton.as"
ORIGINAL_TEXT = "import Vino.Example.Base;\r\n\r\nclass AExampleButton\r\n{\r\n\tvoid Press()\r\n\t{\r\n\t\tbPressed = true;\r\n\t}\r\n}\r\n"
PATCHED_TEXT = ORIGINAL_TEXT.replace("\t\tbPressed = true;\r\n", "\t\tbPressed = true;\r\n\t\tItoSolo::ReportPending(this, \"x\");\r\n")


def make_game(root: Path) -> Path:
    game = root / "steamapps" / "common" / "ItTakesTwo"
    files = {
        install_profile.EXE: b"MZ fake executable",
        "Nuts/Content/Paks/pakchunk0-WindowsNoEditor.pak": b"fake pak " * 64,
        "Nuts/Binaries/Win64/steam_api64.dll": b"fake dll",
        "Nuts/Script/PrecompiledScript.Cache": b"cache",
        "Nuts/Script/Binds.Cache": b"binds",
        "Nuts/Script/Vino/Example/Base.as": b"class UBase\r\n{\r\n}\r\n",
        f"Nuts/Script/{TARGET_SCRIPT}": ORIGINAL_TEXT.encode(),
        "steam_appid.txt": b"1426210",
    }
    for rel, data in files.items():
        path = game / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return game


def make_profiles(game: Path) -> dict:
    return {
        "schema": 2, "game": "It Takes Two", "steam_appid": "1426210",
        "profiles": [{"id": "test-profile", "label": "Version 9.9", "binds_sha256": common.sha256_of(game / install_profile.BINDS)}],
        "defaults": json.loads((ROOT / "config" / "profiles.json").read_text(encoding="utf-8"))["defaults"],
    }


def make_mod(root: Path) -> Path:
    mod = root / "mod"
    shutil.copytree(ROOT / "mod" / "Script", mod / "Script")
    shutil.copytree(ROOT / "mod" / "templates", mod / "templates")
    shutil.copytree(ROOT / "mod" / "input", mod / "input")
    original = ORIGINAL_TEXT.replace("\r\n", "\n")
    patched = PATCHED_TEXT.replace("\r\n", "\n")
    diff = patcher.make_diff(original, patched, TARGET_SCRIPT)
    patch = mod / "patches" / (TARGET_SCRIPT + ".diff")
    patch.parent.mkdir(parents=True)
    patch.write_text(diff, encoding="utf-8", newline="\n")
    manifest = {"schema": 1, "mod_version": common.MOD_VERSION, "profile": "test-profile", "patches": [{
        "path": f"Nuts/Script/{TARGET_SCRIPT}", "patch": f"patches/{TARGET_SCRIPT}.diff", "newline": "crlf",
        "original_sha256": common.sha256_bytes(ORIGINAL_TEXT.encode()),
        "patched_sha256": common.sha256_bytes(PATCHED_TEXT.encode()),
    }]}
    (mod / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return mod


class SyntheticSetup:
    """Points the tools at a synthetic install, profile and mod folder for the test's lifetime."""

    def __init__(self, root: Path):
        self.root = root
        self.game = make_game(root)
        self.mod = make_mod(root)
        self.profiles = make_profiles(self.game)
        self.out = root / "prepared" / "game"
        self.settings = dict(self.profiles["defaults"]["settings"])

    def __enter__(self):
        self._saved = (install_profile.load_profiles, prepare_game.load_profiles, prepare_game.MOD, api_surface.SURFACE, api_surface.declarations)
        # The synthetic bindings declare nothing and the synthetic mod relies on nothing of them.
        api_surface.SURFACE = self.root / "surface.json"
        api_surface.SURFACE.write_text(json.dumps({"schema": 2, "apis": {}, "scripts": {}}), encoding="utf-8")
        api_surface.declarations = lambda _binds: {}
        install_profile.load_profiles = lambda: self.profiles
        prepare_game.load_profiles = lambda: self.profiles
        prepare_game.MOD = self.mod
        return self

    def __exit__(self, *exc):
        install_profile.load_profiles, prepare_game.load_profiles, prepare_game.MOD, api_surface.SURFACE, api_surface.declarations = self._saved
        return False

    def prepare(self, **kwargs) -> int:
        settings = kwargs.pop("settings", self.settings)
        return prepare_game.prepare(self.game, self.out, settings, log=lambda _line: None, **kwargs)
