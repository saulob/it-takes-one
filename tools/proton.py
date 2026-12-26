"""Starts the original game on Linux through the Proton version Steam uses for it, in a prefix of the launcher's own.

The own prefix is what keeps the original saves apart: Wine takes Local AppData from the prefix's registry and ignores the USERPROFILE of
the process, so in Steam's prefix the mod would write over the original campaign. Steam's files and its prefix are only read.
"""
from __future__ import annotations

import hashlib
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_launch  # noqa: E402
import install_profile  # noqa: E402
import linux_processes  # noqa: E402
import progress  # noqa: E402
import steam_library  # noqa: E402

APP_ID = steam_library.APP_ID
USER = "steamuser"  # Proton's own name for every player
LOCAL = f"drive_c/users/{USER}/AppData/Local"
WINDOWS_LOCAL = f"C:\\users\\{USER}\\AppData\\Local"
SAVES = "ItTakesTwo"
LOGS = "ItTakesOneLogs"
RUNTIMES = {"1391110": "Steam Linux Runtime 2.0", "1628350": "Steam Linux Runtime 3.0", "4183110": "Steam Linux Runtime 4.0"}
SYSTEM_TOOLS = ("/usr/share/steam/compatibilitytools.d", "/usr/local/share/steam/compatibilitytools.d")
OFFICIAL = re.compile(r"^Proton (\d+)\.(\d+)")
OFFICIAL_NAMES = {"proton_experimental": "Proton - Experimental", "proton_hotfix": "Proton Hotfix"}
# What belongs to the launcher's own process or to another Wine.
DROPPED = ("PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP", "PYTHONDONTWRITEBYTECODE", "PYTHONNOUSERSITE", "APPDIR", "APPIMAGE", "ARGV0", "OWD", "SSL_CERT_FILE", "SSL_CERT_DIR",
           "WINEPREFIX", "WINEARCH", "WINELOADER", "WINESERVER", "WINEDLLPATH", "USERPROFILE", "LOCALAPPDATA", "APPDATA")
# Names of the processes between the launcher and the game, in the order they come.
STEPS = {"pv-adverb": "the container of Steam is running", "wineserver": "Proton is running", "steam.exe": "Proton reached Steam"}
PREFIX_SECONDS = 300.0
OUTPUT_LINES = 12
PREFIX_SPACE = 768 * 1024 ** 2


class Unavailable(Exception):
    """`message` is for the player, `details` for the log."""

    def __init__(self, message: str, *details: str, kind: str = "proton"):
        super().__init__(message)
        self.message, self.details, self.kind = message, details, kind


# ---------------------------------------------------------------------------------------------------------- Steam's files

@dataclass
class Tool:
    name: str
    folder: Path
    why: str = ""

    @property
    def is_proton(self) -> bool:
        return (self.folder / "proton").is_file()

    def manifest(self) -> dict:
        return steam_library._section(steam_library.read_vdf(self.folder / "toolmanifest.vdf"), "manifest")

    def version(self) -> str:
        """The first line of its version file, such as "1733428093 proton-9.0-4"."""
        try:
            return (self.folder / "version").read_text(encoding="utf-8", errors="replace").splitlines()[0].split(" ", 1)[-1][:64]
        except (OSError, IndexError):
            pass
        try:  # a container of Steam has a table of its parts instead
            lines = (self.folder / "VERSIONS.txt").read_text(encoding="utf-8", errors="replace").splitlines()
            return next(line.split("\t")[1] for line in lines if line.startswith("depot\t"))[:64]
        except (OSError, StopIteration):
            return "unknown version"


def steam_folders(folders=steam_library.read_registry) -> list[Path]:
    return steam_library._unique(Path(value) for value in folders())


def steam_of(game: Path, steams: list[Path]) -> tuple[Path, list[Path]]:
    """The Steam the game belongs to, or the first one, with its libraries."""
    if not steams:
        raise Unavailable("Steam was not found. Install Steam, open it once and try again.")
    every = [(steam, steam_library.libraries(steam)) for steam in steams]
    return next(((steam, libraries) for steam, libraries in every if any(_inside(game, library) for library in libraries)), every[0])


def _inside(path: Path, folder: Path) -> bool:
    path, folder = os.path.realpath(path), os.path.realpath(folder)
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def tools(steam: Path, libraries: list[Path], environment=os.environ) -> dict[str, Tool]:
    """Every compatibility tool Steam can use, by the name it writes in its settings."""
    found: dict[str, Tool] = {}
    extra = [Path(path) for path in environment.get("STEAM_EXTRA_COMPAT_TOOLS_PATHS", "").split(":") if path.startswith("/")]
    for base in [steam / "compatibilitytools.d", *extra, *map(Path, SYSTEM_TOOLS)]:
        for source in sorted(base.glob("*/compatibilitytool.vdf")) if base.is_dir() else []:
            try:
                listed = steam_library._section(steam_library._section(steam_library.read_vdf(source), "compatibilitytools"), "compat_tools")
            except (OSError, steam_library.VdfError):
                continue
            for name, entry in listed.items():
                if isinstance(entry, dict):
                    folder = source.parent / (steam_library._text(entry, "install_path") or ".")
                    found.setdefault(name, Tool(steam_library._text(entry, "display_name") or source.parent.name, Path(os.path.normpath(folder))))
    for library in libraries:
        common = steam_library.apps(library) / "common"
        for folder in sorted(common.iterdir()) if common.is_dir() else []:
            if (folder / "proton").is_file() and (folder / "toolmanifest.vdf").is_file():
                found.setdefault(official_name(folder.name), Tool(folder.name, folder))
    return found


def official_name(folder: str) -> str:
    """Steam's name for a Proton of its own: "Proton 9.0 (Beta)" is proton_9 and "Proton 6.3" is proton_63."""
    if match := OFFICIAL.match(folder):
        return f"proton_{match[1]}" + (match[2] if match[2] != "0" else "")
    return next((name for name, title in OFFICIAL_NAMES.items() if title == folder), folder.lower())


def chosen_name(steam: Path, app: str) -> str:
    """The tool the player chose in Steam for one game, or for every game with "0"."""
    try:
        section = steam_library.read_vdf(steam / "config" / "config.vdf")
    except (OSError, steam_library.VdfError):
        return ""
    for name in ("installconfigstore", "software", "valve", "steam", "compattoolmapping", app):
        section = steam_library._section(section, name)
    return steam_library._text(section, "name")


def last_used(libraries: list[Path], known: dict[str, Tool]) -> Tool | None:
    """The tool Steam ran the game with last, which Proton names in the prefix it keeps."""
    for library in libraries:
        try:
            lines = (steam_library.apps(library) / "compatdata" / APP_ID / "config_info").read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for tool in known.values():
            if any(line.startswith("/") and _inside(Path(line), tool.folder) for line in lines):
                return tool
    return None


def select(steam: Path, libraries: list[Path], environment=os.environ) -> Tool:
    """The player's choice for the game, then what Steam last ran it with, the choice for all games and the newest Proton. A choice that is
    not there is an error: another version is never taken in its place."""
    known = tools(steam, libraries, environment)

    def named(name: str, why: str) -> Tool:
        tool = known.get(name.lower())
        if tool is None:
            raise Unavailable(f"{name}, chosen in Steam for this game, is not installed. Install it, or choose another version in the game's Properties > Compatibility.",
                              f"installed: {', '.join(sorted(known)) or 'none'}")
        if not tool.is_proton:
            raise Unavailable(f"{tool.name}, chosen in Steam for this game, is not a version of Proton. Choose one in the game's Properties > Compatibility.")
        return Tool(tool.name, tool.folder, why)

    if name := chosen_name(steam, APP_ID):
        return named(name, "chosen in Steam for this game")
    if (tool := last_used(libraries, known)) and tool.is_proton:
        return Tool(tool.name, tool.folder, "used by Steam for this game the last time")
    if name := chosen_name(steam, "0"):
        return named(name, "chosen in Steam for all games")
    numbered = [(int(match[1]), int(match[2]), tool) for tool in known.values() if tool.is_proton and (match := OFFICIAL.match(tool.name))]
    if numbered:
        return Tool(max(numbered, key=lambda item: item[:2])[2].name, max(numbered, key=lambda item: item[:2])[2].folder, "the newest one installed, Steam names none")
    if (tool := known.get("proton_experimental")) and tool.is_proton:
        return Tool(tool.name, tool.folder, "the only one installed, Steam names none")
    raise Unavailable("Proton is not installed. Start It Takes Two once from Steam, which installs it, then close the game and try again.")


def runtime_of(tool: Tool, libraries: list[Path]) -> Tool | None:
    """The container the tool asks Steam for."""
    needed = steam_library._text(tool.manifest(), "require_tool_appid")
    if not needed:
        return None
    for library in libraries:
        try:
            state = steam_library._section(steam_library.read_vdf(steam_library.apps(library) / f"appmanifest_{needed}.acf"), "appstate")
        except (OSError, steam_library.VdfError):
            continue
        folder = steam_library.apps(library) / "common" / steam_library._text(state, "installdir")
        if (folder / "toolmanifest.vdf").is_file():
            return Tool(folder.name, folder)
    raise Unavailable(f"{RUNTIMES.get(needed, 'Steam Linux Runtime')}, which {tool.name} needs, is not installed. Start It Takes Two once from Steam, which installs it, then close "
                      "the game and try again.", f"application {needed}")


def words(tool: Tool, verb: str) -> list[str]:
    """The tool's own command line, as its manifest gives it."""
    line = shlex.split(steam_library._text(tool.manifest(), "commandline").replace("%verb%", verb))
    if not line or ".." in Path(line[0]).parts or not (tool.folder / line[0].lstrip("/")).is_file():
        raise Unavailable(f"{tool.name} is damaged. Let Steam verify its files.", "no usable command line in its toolmanifest.vdf")
    return [str(tool.folder / line[0].lstrip("/")), *line[1:]]


def steam_process(steam: Path) -> int:
    """The process of this Steam's client, or 0. A sandbox may show it under another path, but it is the same file."""
    programs = {(info.st_dev, info.st_ino) for path in steam.glob("*/steam") if path.is_file() and (info := path.stat())}
    for pid in linux_processes.ids():
        if linux_processes.name(pid) != "steam" or not linux_processes.alive(pid):
            continue
        program = linux_processes.PROC / str(pid) / "exe"
        try:
            info, path = program.stat(), os.readlink(program)
        except OSError:
            continue
        if (info.st_dev, info.st_ino) in programs or _inside(Path(path.removesuffix(" (deleted)")), steam):
            return pid
    return 0


def original_saves(game: Path) -> Path | None:
    """The player's own campaign, in the prefix Steam keeps for the game."""
    try:
        _steam, libraries = steam_of(game, steam_folders())
    except Unavailable:
        return None
    for library in sorted(libraries, key=lambda library: not _inside(game, library)):
        saves = steam_library.apps(library) / "compatdata" / APP_ID / "pfx" / LOCAL / SAVES
        if saves.is_dir():
            return saves
    return None


# ------------------------------------------------------------------------------------------------------------- the prefix

def _takes_links(folder: Path) -> bool:
    folder.mkdir(parents=True, exist_ok=True)
    probe = folder / f".link-{os.getpid()}"
    try:
        os.symlink("nowhere", probe)
        os.unlink(probe)
        return True
    except OSError:
        return False


def prefix_folder(root: Path, environment=os.environ) -> Path:
    """Beside the launcher's other files; in the player's data folder when their drive has no links, as many cards do not."""
    own = root / "user" / "proton"
    if _takes_links(own.parent):
        return own
    base = environment.get("XDG_DATA_HOME", "")
    base = Path(base) if base.startswith("/") else Path(environment.get("HOME") or os.path.expanduser("~")) / ".local" / "share"
    other = base / "ItTakesOne" / f"proton-{hashlib.sha256(os.fsencode(root)).hexdigest()[:12]}"
    if not _takes_links(other.parent):
        raise Unavailable("Proton needs a drive with symbolic links. Move the launcher to a folder on a Linux drive.", str(root), kind="location")
    return other


class Prefix:
    def __init__(self, data: Path):
        self.data, self.pfx = data, data / "pfx"
        self.local = self.pfx / LOCAL
        self.links: dict[str, Path] = {}

    @property
    def ready(self) -> bool:
        return (self.pfx / "user.reg").is_file() and (self.pfx / "dosdevices" / "c:").exists()

    def version(self) -> str:
        try:
            return (self.data / "version").read_text(encoding="utf-8", errors="replace").strip()[:48] or "unknown version"
        except OSError:
            return "unknown version"

    def lead(self, links: dict[str, Path]) -> None:
        """Has the game find these folders in its Local AppData. Only a link is ever replaced."""
        (self.local / "NVIDIA Corporation").mkdir(parents=True, exist_ok=True)
        for name, target in links.items():
            link = self.local / name
            if link.is_symlink():
                if os.path.realpath(link) == os.path.realpath(target):
                    continue
                link.unlink()
            elif link.is_dir() and not any(link.iterdir()):
                link.rmdir()
            elif link.exists():
                raise Unavailable("Could not start the game. The mod's saves would not be kept in the launcher's folder.", f"not a link: {link}", kind="saves")
            target.mkdir(parents=True, exist_ok=True)
            link.symlink_to(os.path.realpath(target), target_is_directory=True)
        self.links = dict(links)

    def check(self) -> None:
        """Whether Local AppData of this prefix is the folder that holds the links. Read again before each start of the game."""
        problems = [f"{name} leads elsewhere" for name, target in self.links.items() if os.path.realpath(self.local / name) != os.path.realpath(target)]
        folder = local_app_data(self.pfx)
        if folder.lower() != WINDOWS_LOCAL.lower():
            problems.append(f"Local AppData of the prefix is {folder or 'unknown'}")
        if os.path.realpath(self.pfx / "drive_c" / "users" / USER) != os.path.join(os.path.realpath(self.pfx), "drive_c", "users", USER):
            problems.append("the user folder of the prefix is a link")
        if problems:
            raise Unavailable("Could not start the game. Proton would not keep the mod's saves apart from the original ones.", *problems, kind="saves")

    def path(self, path: Path) -> str:
        real = os.path.realpath(path)
        for name, target in self.links.items():
            if _inside(Path(real), target):
                return "\\".join([WINDOWS_LOCAL, name, *Path(real).relative_to(os.path.realpath(target)).parts])
        drives = {letter: folder for letter, folder in linux_processes.drives(self.pfx).items() if _inside(Path(real), Path(folder))}
        if not drives:
            raise Unavailable("Could not start the game. Proton has no drive for one of its folders.", str(path))
        letter = max(drives, key=lambda letter: (len(drives[letter]), letter))
        return f"{letter.upper()}:\\" + "\\".join(Path(real).relative_to(drives[letter]).parts)


SHELL_FOLDERS = re.compile(r"^\[Software\\\\Microsoft\\\\Windows\\\\CurrentVersion\\\\Explorer\\\\User Shell Folders\][^\n]*\n(.*?)(?=^\[|\Z)", re.M | re.S | re.I)
LOCAL_VALUE = re.compile(r'^"(?:Local AppData|\{F1B32785-6FBA-4FCF-9D55-7B8E7F157091\})"=(?:str\(2\):)?"(.*)"$', re.M | re.I)


def local_app_data(pfx: Path) -> str:
    """What Wine answers for Local AppData, from the prefix's own registry files."""
    try:
        text = (pfx / "user.reg").read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    except OSError:
        return ""
    section = SHELL_FOLDERS.search(text)
    values = LOCAL_VALUE.findall(section[1]) if section else []
    if len(set(values)) > 1:
        return ""
    value = values[0].replace("\\\\", "\\") if values else "%USERPROFILE%\\AppData\\Local"
    return re.sub(re.escape("%USERPROFILE%"), lambda _match: f"C:\\users\\{USER}", value, flags=re.I)


# -------------------------------------------------------------------------------------------------------------- the start

def clean(environment: dict) -> dict:
    """The player's environment without what belongs to the launcher, its AppImage or another Proton. Steam's, Gamescope's and the
    controllers' variables stay."""
    appdir = environment.get("APPDIR", "")
    kept = {name: value for name, value in environment.items() if name not in DROPPED and not name.startswith("STEAM_COMPAT_")}
    for name in ("LD_LIBRARY_PATH", "LD_PRELOAD", "PATH", "XDG_DATA_DIRS"):
        if name in kept and appdir:
            separator = r"[: ]" if name == "LD_PRELOAD" else ":"
            kept[name] = ":".join(entry for entry in re.split(separator, kept[name]) if entry and not _inside(Path(entry), Path(appdir)))
            if not kept[name]:
                del kept[name]
    return kept


class PrefixGroup:
    """Everything that runs in the launcher's prefix ends with it."""

    def __init__(self, data: Path):
        self.data, self.members = data, []

    def add(self, process) -> None:
        self.members.append(process)

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        started = {process.pid for process in self.members}
        linux_processes.end(lambda: [pid for pid in {*started, *linux_processes.in_prefix(self.data)} if self._left(pid)])
        for process in self.members:
            process.wait(timeout=30)

    def _left(self, pid: int) -> bool:
        for process in self.members:
            process.poll()
        return linux_processes.alive(pid)


def _last_lines(output) -> list[str]:
    """What the container and Proton said last, which is the only account of why they gave up."""
    output.seek(0)
    lines = [line.strip() for line in output.read().decode("utf-8", "replace").splitlines()]
    return [f"Proton: {line[:300]}" for line in lines if line][-OUTPUT_LINES:]


class Launch(game_launch.Direct):
    """One start through Proton. What is started is Steam's container with Proton in it; the game is a process they make later."""

    indirect = True

    def __init__(self, steam: Path, game: Path, tool: Tool, runtime: Tool | None, libraries: list[Path], prefix: Prefix, root: Path, environment: dict):
        self.steam, self.game, self.tool, self.runtime, self.prefix, self.root = steam, game, tool, runtime, prefix, root
        self.flatpak = steam_library.is_flatpak(steam)
        library = next((library for library in libraries if _inside(game, library)), steam)
        mounts = [path for path in (root, prefix.data, game, tool.folder, runtime.folder if runtime else None) if path and ":" not in str(path)]
        self.own = {
            "STEAM_COMPAT_DATA_PATH": str(prefix.data), "STEAM_COMPAT_CLIENT_INSTALL_PATH": str(steam), "STEAM_COMPAT_INSTALL_PATH": str(game),
            "STEAM_COMPAT_LIBRARY_PATHS": str(steam_library.apps(library)), "STEAM_COMPAT_APP_ID": APP_ID,
            "STEAM_COMPAT_TOOL_PATHS": ":".join(str(part.folder) for part in (tool, runtime) if part), "STEAM_COMPAT_MOUNTS": ":".join(dict.fromkeys(map(str, mounts))),
            "SteamAppId": APP_ID, "SteamGameId": APP_ID}
        super().__init__({**clean(environment), **self.own})

    def command(self, program: str | Path, arguments: list[str]) -> list[str]:
        line = [*(words(self.runtime, "waitforexitandrun") if self.runtime else []), *words(self.tool, "waitforexitandrun"), str(program), *arguments]
        if not self.flatpak:
            return line
        steam = steam_process(self.steam)
        shared = [f"--parent-pid={steam}", "--parent-share-pids"] if steam else []
        return ["flatpak", "run", *shared, f"--command={line[0]}", f"--filesystem={self.root}", f"--filesystem={self.game}:ro", *([f"--cwd={Path(program).parent}"] if "/" in str(program) else []),
                *[f"--env={name}={value}" for name, value in self.own.items()], steam_library.FLATPAK_ID, *line[1:]]

    def path(self, path: Path) -> str:
        return self.prefix.path(path)

    def local_data(self, save_dir: Path) -> Path:
        return self.prefix.local

    def group(self) -> PrefixGroup:
        return PrefixGroup(self.prefix.data)

    def options(self, _program: str | Path) -> dict:
        return {}

    def facts(self, _program: str | Path) -> list[str]:
        return [f"method: {self.tool.name} ({self.tool.version()}), {self.tool.why}", f"container: {f'{self.runtime.name} ({self.runtime.version()})' if self.runtime else 'none'}",
                f"Steam: {'Flatpak' if self.flatpak else 'installed in the system'}, {'open' if steam_process(self.steam) else 'closed'}",
                f"prefix: the launcher's own, {self.prefix.version()}; Steam's prefix is not used"]

    def running(self) -> list[int]:
        return linux_processes.programs(self.game / install_profile.EXE, self.prefix.data)

    def alive(self, pid: int) -> bool:
        return linux_processes.alive(pid)

    def code_fact(self, code: int) -> str:
        return f"Proton passes on the lowest 8 bits of an exit code only, so an access violation (0xC0000005) also arrives as 5; {code} may stand for a larger one" if code else ""

    def steps(self) -> list[tuple[str, str]]:
        names = {linux_processes.name(pid) for pid in linux_processes.in_prefix(self.prefix.data)}
        return [(f"step {name}", text) for name, text in STEPS.items() if name in names]

    def left_open(self, _pid: int, _since: float) -> dict[int, str]:
        return {pid: linux_processes.name(pid) for pid in linux_processes.in_prefix(self.prefix.data)}

    def stop(self) -> list[int]:
        """Ends what an earlier start left in the launcher's prefix, which the next one would wait for."""
        found = linux_processes.in_prefix(self.prefix.data)
        if found:
            linux_processes.end(lambda: linux_processes.in_prefix(self.prefix.data))
        return found

    def make_prefix(self, log) -> None:
        """Has Proton make or renew its prefix with a program that does nothing, so that it can be checked before the game sees it."""
        began = time.monotonic()
        self.prefix.data.mkdir(parents=True, exist_ok=True)  # Proton leaves this to Steam and fails without it
        with tempfile.TemporaryFile() as output, self.group() as group:
            try:
                process = subprocess.Popen(self.command("C:\\windows\\system32\\rundll32.exe", []), env=self.environment, cwd=self.root, stdin=subprocess.DEVNULL,
                                           stdout=output, stderr=subprocess.STDOUT, **self.hidden_options())
            except OSError as error:
                raise Unavailable(f"{self.tool.name} could not be started. Let Steam verify its files.", f"{type(error).__name__}: {error}") from None
            group.add(process)
            while (code := process.poll()) is None:
                progress.current.check()
                if time.monotonic() - began > PREFIX_SECONDS:
                    raise Unavailable("Proton did not answer. Start It Takes Two once from Steam, then close it and try again.", f"no prefix within {PREFIX_SECONDS:.0f} s", *_last_lines(output))
                time.sleep(0.1)
            said = _last_lines(output)
        if not self.prefix.ready:
            raise Unavailable(f"{self.tool.name} could not prepare the game's Windows folder. Start It Takes Two once from Steam, then close it and try again.",
                              f"exit code {code}, no usable prefix", *said)
        log(f"prefix made by {self.tool.name} in {time.monotonic() - began:.1f} s, exit code {code}")


def prepare(root: Path, game: Path, links: dict[str, Path], log=print, environment=None, steams: list[Path] | None = None, needs_steam: bool = False) -> Launch:
    """Everything a start needs, checked: the tool, its container, the prefix and where the saves go."""
    environment = dict(os.environ if environment is None else environment)
    steam, libraries = steam_of(game, steam_folders() if steams is None else steams)
    try:
        tool = select(steam, libraries, environment)
        runtime = runtime_of(tool, libraries)
    except (OSError, steam_library.VdfError) as error:
        raise Unavailable("The files of Proton could not be read. Let Steam verify them.", f"{type(error).__name__}: {error}") from None
    if needs_steam and not steam_process(steam):
        raise Unavailable("Steam is not running. Open Steam, then try again.", kind="steam_closed")
    prefix = Prefix(prefix_folder(root, environment))
    launch = Launch(steam, game, tool, runtime, libraries, prefix, root, environment)
    if left := launch.stop():
        log(f"{len(left)} process(es) an earlier start left in the launcher's prefix were ended")
    if not prefix.ready:
        launch.make_prefix(log)
    prefix.lead(links)
    prefix.check()
    return launch
