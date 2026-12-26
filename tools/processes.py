"""Running processes by executable path, without starting any tool."""
from __future__ import annotations

import ctypes
import os
import sys
import time
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import linux_processes  # noqa: E402

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
FILE_READ_ATTRIBUTES, FILE_SHARE_ALL, OPEN_EXISTING = 0x80, 7, 3
FILE_PROCESS_IDS = 47  # FileProcessIdsUsingFileInformation
INVALID_HANDLE = ctypes.c_void_p(-1).value


def _library():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
    kernel.K32EnumProcesses.argtypes = (ctypes.POINTER(wintypes.DWORD), wintypes.DWORD, ctypes.POINTER(wintypes.DWORD))
    return kernel


class Job:
    """Ends every process put into it, and whatever those started, when it is left."""

    KILL_ON_CLOSE = 0x2000

    def __new__(cls):
        return super().__new__(cls if sys.platform == "win32" else SessionJob)

    def __init__(self):
        self.kernel = _library()
        self.kernel.CreateJobObjectW.restype = wintypes.HANDLE
        self.kernel.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
        self.kernel.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
        self.kernel.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
        self.handle = self.kernel.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = (ctypes.c_uint32 * 36)()  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION; LimitFlags is its fifth number
        limits[4] = self.KILL_ON_CLOSE
        if not self.kernel.SetInformationJobObject(self.handle, 9, limits, ctypes.sizeof(limits)):
            error = ctypes.get_last_error()
            self.kernel.CloseHandle(self.handle)
            raise ctypes.WinError(error)
        self.members = []

    def add(self, process) -> None:
        self.members.append(process)
        if not self.kernel.AssignProcessToJobObject(self.handle, int(process._handle)) and process.poll() is None:
            error = ctypes.get_last_error()
            process.kill()
            raise ctypes.WinError(error)

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.kernel.CloseHandle(self.handle)
        for process in self.members:
            process.wait(timeout=30)


class SessionJob(Job):
    """The same where a process is started in a session of its own: the session and its children are what belongs to it."""

    def __init__(self):
        self.members, self.seen = [], set()

    def add(self, process) -> None:
        self.members.append(process)

    def _left(self) -> list[int]:
        for process in self.members:
            process.poll()
            self.seen |= {process.pid, *linux_processes.descendants(process.pid), *linux_processes.in_session(process.pid)}
        return [pid for pid in self.seen if linux_processes.alive(pid)]

    def __exit__(self, *_exc):
        linux_processes.end(self._left)
        for process in self.members:
            process.wait(timeout=30)


def executables() -> dict[int, str]:
    if sys.platform != "win32":
        return linux_processes.executables()
    kernel = _library()
    count = 4096
    while True:
        ids = (wintypes.DWORD * count)()
        used = wintypes.DWORD()
        if not kernel.K32EnumProcesses(ids, ctypes.sizeof(ids), ctypes.byref(used)):
            raise ctypes.WinError(ctypes.get_last_error())
        if used.value < ctypes.sizeof(ids):
            break
        count *= 2
    found = {}
    buffer = ctypes.create_unicode_buffer(32768)
    for pid in ids[:used.value // ctypes.sizeof(wintypes.DWORD)]:
        handle = kernel.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid) if pid else None
        if not handle:
            continue
        size = wintypes.DWORD(len(buffer))
        if kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            found[pid] = buffer.value
        kernel.CloseHandle(handle)
    return found


def seconds_since_start(pid: int | None = None) -> float | None:
    """How long this process, or the one asked for, has been there."""
    if sys.platform != "win32":
        return linux_processes.seconds_since_start(pid or os.getpid())
    kernel = _library()
    kernel.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.c_void_p,) * 4
    handle = kernel.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid or os.getpid())
    if not handle:
        return None
    times = (ctypes.c_ulonglong * 4)()
    address = ctypes.addressof(times)
    known = kernel.GetProcessTimes(handle, address, address + 8, address + 16, address + 24)
    kernel.CloseHandle(handle)
    return max(time.time() - (times[0] / 1e7 - 11644473600), 0.0) if known else None


def system_uptime() -> float | None:
    if sys.platform != "win32":
        return linux_processes.uptime()
    kernel = _library()
    kernel.GetTickCount64.restype = ctypes.c_ulonglong
    return kernel.GetTickCount64() / 1000


def running_file(executable: Path) -> list[int]:
    """Processes of exactly this executable."""
    wanted = os.path.normcase(os.path.realpath(executable))
    return [pid for pid, path in executables().items() if os.path.normcase(os.path.realpath(path)) == wanted]


def file_users(path: Path) -> list[int]:
    """Processes that have the file open. The handle this needs reads no content and shares everything, so nobody is held up by it."""
    if sys.platform != "win32":
        return linux_processes.file_users(path)
    kernel, ntdll = _library(), ctypes.WinDLL("ntdll")
    kernel.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    kernel.CreateFileW.restype = wintypes.HANDLE
    ntdll.NtQueryInformationFile.argtypes = (wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, wintypes.ULONG, ctypes.c_int)
    ntdll.NtQueryInformationFile.restype = ctypes.c_long
    handle = kernel.CreateFileW(str(path), FILE_READ_ATTRIBUTES, FILE_SHARE_ALL, None, OPEN_EXISTING, 0, None)
    if handle in (None, INVALID_HANDLE):
        return []
    try:
        found, status = (ctypes.c_size_t * 65)(), (ctypes.c_size_t * 2)()
        if ntdll.NtQueryInformationFile(handle, status, found, ctypes.sizeof(found), FILE_PROCESS_IDS) != 0:
            return []
        count = min(found[0] & 0xFFFFFFFF, 64)
        return [pid for pid in found[1:1 + count] if pid != os.getpid()]
    finally:
        kernel.CloseHandle(handle)


def descendants(pid: int, since: float) -> dict[int, str]:
    """PID and name of what the process and its children started after `since` (seconds since 1970) and is still open, also once the
    process itself has ended. An id is used again after its owner ended, so a child is only what was created after its parent."""
    if sys.platform != "win32":
        return linux_processes.descendants(pid)

    class Entry(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD), ("heap", ctypes.c_size_t), ("module", wintypes.DWORD),
                    ("threads", wintypes.DWORD), ("parent", wintypes.DWORD), ("priority", wintypes.LONG), ("flags", wintypes.DWORD), ("name", wintypes.WCHAR * 260)]

    kernel = _library()
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    kernel.Process32FirstW.argtypes = kernel.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.POINTER(Entry))
    kernel.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.c_void_p,) * 4
    snapshot = kernel.CreateToolhelp32Snapshot(2, 0)
    if snapshot in (None, INVALID_HANDLE):
        raise ctypes.WinError(ctypes.get_last_error())
    children: dict[int, list[tuple[int, str]]] = {}
    try:
        entry = Entry(size=ctypes.sizeof(Entry))
        more = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            children.setdefault(entry.parent, []).append((entry.pid, entry.name))
            more = kernel.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snapshot)

    def created(child: int) -> float:
        handle = kernel.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, child)
        if not handle:
            return 0.0
        times = (ctypes.c_ulonglong * 4)()
        base = ctypes.addressof(times)
        known = kernel.GetProcessTimes(handle, base, base + 8, base + 16, base + 24)
        kernel.CloseHandle(handle)
        return times[0] / 1e7 - 11644473600 if known else 0.0

    found: dict[int, str] = {}
    pending = [(pid, since)]
    while pending:
        parent, after = pending.pop()
        for child, name in children.get(parent, []):
            when = created(child)
            if child not in found and child != parent and when >= after:
                found[child] = name
                pending.append((child, when))
    return found


def running_under(folder: Path) -> list[int]:
    """Processes whose executable is inside the folder."""
    prefix = os.path.normcase(os.path.realpath(folder)).rstrip("\\/") + os.sep
    return [pid for pid, path in executables().items() if os.path.normcase(os.path.realpath(path)).startswith(prefix)]
