"""Running processes read from /proc. A Windows program under Wine is told by the Windows path Wine gives it as its name."""
from __future__ import annotations

import os
import re
import signal
import time
from pathlib import Path

PROC = Path("/proc")
WINDOWS_PATH = re.compile(r"^[A-Za-z]:[\\/]")
END_SECONDS = 5.0


def ids() -> list[int]:
    return [int(name) for name in os.listdir(PROC) if name.isdigit()]


def _read(pid: int, name: str) -> bytes:
    try:
        return (PROC / str(pid) / name).read_bytes()
    except OSError:
        return b""


def argv(pid: int) -> list[str]:
    return [os.fsdecode(part) for part in _read(pid, "cmdline").split(b"\0")][:-1]


def variables(pid: int) -> dict[str, str]:
    """The environment the process was started with; empty for somebody else's process."""
    pairs = (os.fsdecode(part).partition("=") for part in _read(pid, "environ").split(b"\0") if b"=" in part)
    return {name: value for name, _separator, value in pairs}


def name(pid: int) -> str:
    return _read(pid, "comm").decode("utf-8", "replace").strip()


def _fields(pid: int) -> list[str]:
    """The fields of stat after the name, which may hold spaces and parentheses itself."""
    return _read(pid, "stat").rpartition(b")")[2].decode("ascii", "replace").split()


def alive(pid: int) -> bool:
    fields = _fields(pid)
    return bool(fields) and fields[0] not in ("Z", "X")


def uptime() -> float:
    return float((PROC / "uptime").read_text().split()[0])


def seconds_since_start(pid: int) -> float | None:
    fields = _fields(pid)
    return max(uptime() - int(fields[19]) / os.sysconf("SC_CLK_TCK"), 0.0) if len(fields) > 19 else None


def work(pid: int) -> tuple[float, int, int, int] | None:
    """(seconds of processor, memory, bytes read, bytes written) so far."""
    fields = _fields(pid)
    if len(fields) < 22:
        return None
    counters = dict(line.split(": ") for line in _read(pid, "io").decode("ascii", "replace").splitlines() if ": " in line)
    return ((int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK"), int(fields[21]) * os.sysconf("SC_PAGE_SIZE"), int(counters.get("rchar", 0)), int(counters.get("wchar", 0)))


def libraries(pid: int) -> set[str]:
    """Lower-case names of the files mapped into the process."""
    return {os.fsdecode(line).rpartition("/")[2].lower() for line in _read(pid, "maps").splitlines() if b"/" in line}


def drives(prefix: Path) -> dict[str, str]:
    """Drive letters of a Wine prefix and the folders they lead to."""
    try:
        links = sorted((prefix / "dosdevices").iterdir())
    except OSError:
        return {}
    return {link.name[0].lower(): os.path.realpath(link) for link in links if re.fullmatch(r"[A-Za-z]:", link.name)}


def prefix_of(variables_: dict[str, str]) -> Path | None:
    if data := variables_.get("STEAM_COMPAT_DATA_PATH"):
        return Path(data) / "pfx"
    return Path(variables_["WINEPREFIX"]) if variables_.get("WINEPREFIX") else None


def to_linux(windows: str, letters: dict[str, str]) -> str:
    """The Linux path of a Windows one, or an empty text for a drive the prefix does not have."""
    base = letters.get(windows[0].lower())
    return os.path.join(base, *filter(None, re.split(r"[\\/]+", windows[2:]))) if base else ""


def executable(pid: int, known: dict[Path, dict[str, str]] | None = None) -> str:
    arguments = argv(pid)
    if arguments and WINDOWS_PATH.match(arguments[0]):
        prefix = prefix_of(variables(pid))
        if prefix is None:
            return ""
        known = {} if known is None else known
        if prefix not in known:
            known[prefix] = drives(prefix)
        return to_linux(arguments[0], known[prefix])
    try:
        return os.readlink(PROC / str(pid) / "exe")
    except OSError:
        return ""


def executables() -> dict[int, str]:
    known: dict[Path, dict[str, str]] = {}
    return {pid: path for pid in ids() if alive(pid) and (path := executable(pid, known))}


def file_users(path: Path) -> list[int]:
    """Processes that have the file open, told by its device and number because a container may give it another path."""
    try:
        wanted = os.stat(path)
    except OSError:
        return []
    found = []
    for pid in ids():
        folder = PROC / str(pid) / "fd"
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for number in names:
            try:
                info = os.stat(folder / number)
            except OSError:
                continue
            if (info.st_dev, info.st_ino) == (wanted.st_dev, wanted.st_ino) and pid != os.getpid():
                found.append(pid)
                break
    return found


def descendants(pid: int) -> dict[int, str]:
    children: dict[int, list[int]] = {}
    for other in ids():
        if len(fields := _fields(other)) > 1 and fields[0] != "Z":
            children.setdefault(int(fields[1]), []).append(other)
    found: dict[int, str] = {}
    pending = [pid]
    while pending:
        for child in children.get(pending.pop(), []):
            if child not in found:
                found[child] = name(child)
                pending.append(child)
    return found


def in_session(leader: int) -> list[int]:
    return [pid for pid in ids() if len(fields := _fields(pid)) > 3 and fields[0] != "Z" and int(fields[3]) == leader]


def in_prefix(data: Path) -> list[int]:
    """Every process of the Proton prefix kept in `data`, its wineserver and Proton itself included."""
    wanted = os.path.realpath(data)
    found = []
    for pid in ids():
        if pid == os.getpid() or not alive(pid):
            continue
        prefix = prefix_of(variables(pid))
        if prefix is not None and os.path.realpath(prefix.parent if prefix.name == "pfx" else prefix) == wanted:
            found.append(pid)
    return found


def programs(program: Path, data: Path) -> list[int]:
    """Windows programs in the Proton prefix kept in `data` that have the name of this one or run from its folder, the oldest first."""
    named = [pid for pid in ids() if (arguments := argv(pid)) and WINDOWS_PATH.match(arguments[0])]
    folder, known = os.path.realpath(program.parent), {}
    found = [pid for pid in (set(named).intersection(in_prefix(data)) if named else ())
             if re.split(r"[\\/]", argv(pid)[0] if argv(pid) else "")[-1].lower() == program.name.lower() or os.path.dirname(os.path.realpath(executable(pid, known))) == folder]
    return sorted(found, key=lambda pid: (-(seconds_since_start(pid) or 0.0), pid))


def end(find) -> list[int]:
    """Ends the processes `find` names, asking first; what is left after that. New ones are looked for each time."""
    for request in (signal.SIGTERM, signal.SIGKILL):
        until = time.monotonic() + END_SECONDS
        while pids := find():
            for pid in pids:
                try:
                    os.kill(pid, request)
                except OSError:
                    pass
            if time.monotonic() > until:
                break
            time.sleep(0.1)
        else:
            return []
    return find()
