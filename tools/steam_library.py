"""Finds It Takes Two in the Steam libraries of this PC. Reads the registry, on Linux Steam's usual folders, and Steam's own text files;
writes nothing."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

APP_ID = "1426210"
CONTENT_DEPOT = "1426211"
MAX_TEXT = 8 * 1024 * 1024
MAX_DEPTH = 32
FLATPAK_ID = "com.valvesoftware.Steam"
# Below the player's home. Several may be links to one folder.
LINUX_FOLDERS = (".steam/steam", ".steam/root", ".local/share/Steam", ".steam/debian-installation",
                 f".var/app/{FLATPAK_ID}/data/Steam", f".var/app/{FLATPAK_ID}/.local/share/Steam", f".var/app/{FLATPAK_ID}/.steam/steam",
                 "snap/steam/common/.local/share/Steam")
_ESCAPES = {"n": "\n", "t": "\t", "\\": "\\", '"': '"'}


class VdfError(ValueError):
    pass


def _tokens(text: str):
    i, size = 0, len(text)
    while i < size:
        char = text[i]
        if char.isspace() or char == "\ufeff":
            i += 1
        elif text.startswith("//", i):
            end = text.find("\n", i)
            i = size if end < 0 else end
        elif char in "{}":
            yield char, None
            i += 1
        elif char == '"':
            i += 1
            out = []
            while True:
                if i >= size:
                    raise VdfError("unterminated string")
                char = text[i]
                if char == '"':
                    i += 1
                    break
                if char == "\\" and i + 1 < size and text[i + 1] in _ESCAPES:
                    out.append(_ESCAPES[text[i + 1]])
                    i += 2
                else:
                    out.append(char)
                    i += 1
            yield "text", "".join(out)
        else:
            start = i
            while i < size and not text[i].isspace() and text[i] not in '{}"':
                i += 1
            yield "text", text[start:i]


def parse_vdf(text: str) -> dict:
    """Valve's KeyValues text as nested dicts with lower-case keys; a repeated key keeps its last value."""
    root: dict = {}
    stack = [root]
    key = None
    for kind, value in _tokens(text):
        if kind == "text":
            if key is None:
                key = value.lower()
            else:
                stack[-1][key] = value
                key = None
        elif kind == "{":
            if key is None or len(stack) > MAX_DEPTH:
                raise VdfError("unexpected {")
            child: dict = {}
            stack[-1][key] = child
            stack.append(child)
            key = None
        else:
            if key is not None or len(stack) == 1:
                raise VdfError("unexpected }")
            stack.pop()
    if key is not None or len(stack) != 1:
        raise VdfError("truncated file")
    return root


def read_vdf(path: Path) -> dict:
    with open(path, "rb") as handle:
        data = handle.read(MAX_TEXT + 1)
    if len(data) > MAX_TEXT:
        raise VdfError("file too large")
    return parse_vdf(data.decode("utf-8", errors="replace"))


def _section(data: dict, name: str) -> dict:
    value = data.get(name)
    return value if isinstance(value, dict) else {}


def _text(data: dict, name: str) -> str:
    value = data.get(name)
    return value.strip() if isinstance(value, str) else ""


def linux_folders(environment=os.environ) -> list[str]:
    """Where Steam keeps its files on Linux: as a package of the system, on SteamOS, from Flathub and as a snap."""
    home = environment.get("HOME") or os.path.expanduser("~")
    found = [os.path.join(environment["XDG_DATA_HOME"], "Steam")] if environment.get("XDG_DATA_HOME", "").startswith("/") else []
    return [path for path in [*found, *(os.path.join(home, name) for name in LINUX_FOLDERS)] if os.path.isdir(os.path.join(path, "steamapps")) or os.path.isdir(os.path.join(path, "config"))]


def is_flatpak(steam: Path) -> bool:
    return f"/.var/app/{FLATPAK_ID}/" in f"{Path(steam).as_posix()}/"


def read_registry() -> list[str]:
    """Steam's folder as every registry view records it, the user's first."""
    if sys.platform != "win32":
        return linux_folders()
    import winreg
    found = []
    for hive, key, name in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath")):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, key, 0, winreg.KEY_READ | view) as handle:
                    value, kind = winreg.QueryValueEx(handle, name)
            except OSError:
                continue
            if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) and value.strip():
                found.append(value.strip())
    return found


def _plain(path: Path) -> str:
    """On Linux the folder itself, because Steam's own names for it are links."""
    return os.path.normpath(path) if sys.platform == "win32" else os.path.realpath(path)


def _key(path: Path) -> str:
    return os.path.normcase(_plain(path))


def _unique(paths) -> list[Path]:
    seen, out = set(), []
    for path in paths:
        if _key(path) not in seen:
            seen.add(_key(path))
            out.append(Path(_plain(path)))
    return out


def apps(library: Path) -> Path:
    """The library's folder of games; an early Steam for Linux wrote its name in another case."""
    old = Path(library) / "SteamApps"
    return old if not (Path(library) / "steamapps").is_dir() and old.is_dir() else Path(library) / "steamapps"


def _outside(steam: Path, path: Path) -> Path:
    """A library as seen from outside the sandbox of Flatpak, where the player's home is the folder Flatpak keeps for Steam."""
    text = steam.as_posix()
    if path.is_dir() or not is_flatpak(steam):
        return path
    home, own = text.partition("/.var/app/")[0], text.partition(f"/{FLATPAK_ID}/")[0] + f"/{FLATPAK_ID}"
    moved = Path(own + path.as_posix().removeprefix(home))
    return moved if path.as_posix().startswith(f"{home}/") and moved.is_dir() else path


def libraries(steam: Path, notes: list[str] | None = None) -> list[Path]:
    """Steam's own folder plus every library of libraryfolders.vdf, in the old format ("1" "D:\\Games") and the new one
    ("1" { "path" "D:\\Games" })."""
    notes = notes if notes is not None else []
    found = [steam]
    for source in (apps(steam) / "libraryfolders.vdf", steam / "config" / "libraryfolders.vdf"):
        if not source.is_file():
            continue
        try:
            entries = _section(read_vdf(source), "libraryfolders")
        except (OSError, VdfError) as error:
            notes.append(f"{source} could not be read: {error}")
            continue
        for key, value in entries.items():
            if not key.isdigit():
                continue
            path = _text(value, "path") if isinstance(value, dict) else value.strip()
            if path and Path(path).is_absolute():
                found.append(_outside(steam, Path(path)))
    return _unique(found)


@dataclass
class SteamInstall:
    path: Path
    library: Path
    buildid: str = ""
    manifests: dict = field(default_factory=dict)
    problem: str = ""

    @property
    def usable(self) -> bool:
        return not self.problem


def read_manifest(library: Path) -> SteamInstall | None:
    """The game as Steam records it in one library; None when it is not there. The manifest also holds the owner's account
    id, which is never copied out of it."""
    source = apps(library) / f"appmanifest_{APP_ID}.acf"
    if not source.is_file():
        return None
    broken = SteamInstall(apps(library) / "common", library)
    try:
        state = _section(read_vdf(source), "appstate")
    except (OSError, VdfError) as error:
        broken.problem = f"the Steam manifest could not be read: {error}"
        return broken
    folder = _text(state, "installdir")
    if _text(state, "appid") != APP_ID:
        broken.problem = "the Steam manifest belongs to another application"
        return broken
    if not folder or folder in (".", "..") or any(char in folder for char in '/\\:*?"<>|'):
        broken.problem = "the Steam manifest names no valid folder"
        return broken
    build = _text(state, "buildid")
    install = SteamInstall(apps(library) / "common" / folder, library, build if build.isdigit() else "",
                           {depot: _text(value, "manifest") for depot, value in _section(state, "installeddepots").items()
                            if isinstance(value, dict) and depot.isdigit() and _text(value, "manifest").isdigit()})
    if not install.path.is_dir():
        install.problem = "Steam lists the game, but its folder is missing"
    return install


def find_installs(registry=read_registry) -> tuple[list[SteamInstall], list[str]]:
    """(installs, notes for the log). Works with Steam closed and without a network."""
    notes: list[str] = []
    roots = [path for path in _unique(Path(value) for value in registry() if Path(value).is_absolute()) if path.is_dir()]
    if not roots:
        notes.append("Steam was not found on this PC")
    installs, seen = [], set()
    for library in _unique(path for root in roots for path in libraries(root, notes)):
        try:
            install = read_manifest(library)
        except OSError as error:
            notes.append(f"library {library}: {error.strerror or error}")
            continue
        missing = "not here" if library.is_dir() else "not available, its drive may not be connected"
        notes.append(f"library {library}: {missing if install is None else install.problem or 'game found'}")
        if install and _key(install.path) not in seen:
            seen.add(_key(install.path))
            installs.append(install)
    installs.sort(key=lambda install: not install.usable)
    return installs, notes
