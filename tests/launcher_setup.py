"""A synthetic Steam, original game and launcher folder for the launcher tests. Nothing outside the test's temp folder is used."""
import contextlib
import io
import os
import stat
import sys
import unittest
from unittest import mock

from helpers import SyntheticSetup, common, isolated_dir

import fast_start
import game_launch
import launcher_backend as backend
import steam_library

PAKS = "Nuts/Content/Paks"
PAK = f"{PAKS}/pakchunk0-WindowsNoEditor.pak"
BINDS = "Nuts/Script/Binds.Cache"


def originals(root):
    """Bytes, size, time and attributes of every file below a folder."""
    found = {}
    for path in sorted(root.rglob("*")):
        info = path.stat()
        name = path.relative_to(root).as_posix()
        found[name] = (common.sha256_of(path) if path.is_file() else "folder", info.st_size if path.is_file() else 0,
                       info.st_mtime_ns, info.st_mode, getattr(info, "st_file_attributes", 0))
    return found


def acf(buildid="26237470", state="4", folder="ItTakesTwo", appid="1426210", depot="5650795010740380119"):
    return (f'"AppState"\n{{\n\t"appid"\t\t"{appid}"\n\t"name"\t\t"It Takes Two"\n\t"StateFlags"\t\t"{state}"\n\t"installdir"\t\t"{folder}"\n'
            f'\t"SizeOnDisk"\t\t"48306095150"\n\t"buildid"\t\t"{buildid}"\n\t"LastOwner"\t\t"76561190000000001"\n'
            f'\t"InstalledDepots"\n\t{{\n\t\t"1426211"\n\t\t{{\n\t\t\t"manifest"\t\t"{depot}"\n\t\t\t"size"\t\t"48306095150"\n\t\t}}\n\t}}\n}}\n')


def write_manifest(library, text=None, **values):
    path = library / "steamapps" / f"appmanifest_{steam_library.APP_ID}.acf"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(acf(**values) if text is None else text, encoding="utf-8")
    return path


class LauncherCase(unittest.TestCase):
    library_name = "Steam Library ü"
    root_name = "It Takes One"

    def setUp(self):
        self._dir = isolated_dir("launcher")
        self.temp = self._dir.__enter__()
        self.library = self.temp / self.library_name
        self.setup = SyntheticSetup(self.library)
        self.game = self.setup.game
        for path in (self.setup.mod / "Script" / "ItTakesOne").glob("*.as"):
            if path.name not in ("ItoLog.as", "ItoSolo.as"):
                path.unlink()
        self.setup.__enter__()
        self.manifest = write_manifest(self.library)
        self.saves = self.temp / "original saves" / "ItTakesTwo"
        (self.saves / "Saved" / "Config").mkdir(parents=True)
        (self.saves / "SaveData.Nuts").write_bytes(b"original campaign")
        (self.saves / "Settings.Nuts").write_bytes(b"original settings")
        (self.saves / "steam_autocloud.vdf").write_bytes(b"cloud")
        (self.saves / "Saved" / "Config" / "GameUserSettings.ini").write_bytes(b"[x]")
        self.root = self.temp / self.root_name
        self.root.mkdir()
        self.layout = backend.Layout(self.root)
        self.log = backend.Log(backend.reserve_log(self.layout.logs, "launcher"))
        self.events = []
        self._patches = [mock.patch.object(backend, "MAX_ROOT", 1000), mock.patch.object(backend, "emit", self._emit),
                         mock.patch.object(backend, "real_saves", lambda: self.saves), mock.patch.object(backend.session, "RESTART_SECONDS", 0),
                         mock.patch.object(fast_start, "run_game", lambda *args, **options: self.engine(*args, **options))]
        # On Linux these tests are about the launcher; what stands between it and the game has tests of its own (linux_setup.py).
        self._linux_patches = [] if sys.platform == "win32" else [mock.patch.object(backend, "original_saves", lambda _game: backend.real_saves()), mock.patch.object(backend.proton, "PREFIX_SPACE", 0),
                                                                  mock.patch.object(backend, "compatibility", lambda layout, *_args: game_launch.Direct(backend.child_environment(layout)))]
        self._patches += self._linux_patches
        for patch in self._patches:
            patch.start()
        self.before = None

    def engine(self, _stage, _environment, _log):
        """What compiles the scripts in place of the game, which no test starts."""
        raise AssertionError("a test would have started the game")

    def protect(self):
        """From here on the original game, the Steam files and the original saves must stay exactly as they are."""
        self.before = originals(self.library / "steamapps"), originals(self.saves)

    def tearDown(self):
        for patch in self._patches:
            patch.stop()
        try:
            if self.before is not None:
                self.assertEqual(originals(self.library / "steamapps"), self.before[0], "the original game or a Steam file changed")
                self.assertEqual(originals(self.saves), self.before[1], "an original save changed")
        finally:
            self.setup.__exit__(None, None, None)
            for path in self.temp.rglob("*"):
                if path.is_file() and common.is_read_only(path):
                    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
            self._dir.__exit__(None, None, None)

    def _emit(self, event, **values):
        self.events.append((event, values))

    def sent(self, event):
        return [values for name, values in self.events if name == event]

    def install(self, folder=None, **kwargs):
        return backend.install(self.layout, folder or self.game, self.log, **kwargs)

    def refused(self, folder=None, kind=None, **kwargs):
        with self.assertRaises(backend.LauncherError) as caught:
            self.install(folder, **kwargs)
        if kind:
            self.assertEqual(caught.exception.kind, kind, caught.exception.message)
        return caught.exception

    def log_text(self):
        return self.log.path.read_text(encoding="utf-8")

    def change_original(self, rel=PAK, data=b"new pak"):
        """What a game update does between two installations."""
        (self.game / rel).write_bytes(data)


@contextlib.contextmanager
def captured_output():
    stream = io.StringIO()
    with mock.patch("sys.stdout", stream):
        yield stream


__all__ = ["BINDS", "LauncherCase", "PAK", "acf", "backend", "captured_output", "install_profile", "originals", "steam_library", "write_manifest"]
