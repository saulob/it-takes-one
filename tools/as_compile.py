#!/usr/bin/env python3
"""Compiles the scripts with the game's own AngelScript compiler, headless, and reports its diagnostics.

The shipping executable compiles every script while its game module starts. Started as a commandlet (-run=...), it
compiles the sources instead of reading the precompiled cache, skips the error dialog, rendering and audio, and only
afterwards rejects the commandlet (its class is editor-only), with exit code 1 whatever the compile did. The verdict
is therefore read from the process: a hardware breakpoint at the end of the initial compile stops it, the compiler's
own diagnostics, gathered files and compiled modules are read from its memory, and the process is terminated there,
before any map is loaded. Offsets come from config/compile_probe.json, keyed by the executable's SHA-256 and checked
against the instruction bytes first; any other executable gets no verdict instead of a guess.

The game runs from a staging folder next to the prepared folder (same volume): the executable and paks are hard
links, everything else is copied, Saved goes to the staging folder through -UserDir, and the folder is removed after
the run. Neither the Steam install nor the prepared folder is written.

  check            compile the prepared folder's scripts (what build.ps1 -CompileOnly and -RunGame run); with --reuse,
                   an approval of the same scripts, bindings, executable and compiler profile is taken instead
  regression       A originals, B a confirmed revision, C current sources, D current plus fixtures
  version          another version's scripts with the mod, compiled by the prepared folder's engine and its bindings:
                   the verdict of that engine, not of the version's own, whose executable is never started
  verify-profile   static check of the executable against the probe; starts nothing

Exit codes: 0 compiled (regression: every set as expected), 1 compile errors, 2 usage, 3 no verdict.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_folders  # noqa: E402
from common import (ROOT, assert_safe_target, has_reparse_point, is_read_only, overlaps, read_json, safe_rmtree, sha256_of,  # noqa: E402
                    write_json)
from install_profile import EXE, PRECOMPILED, SCRIPT_DIR  # noqa: E402

EXIT_COMPILED, EXIT_ERRORS, EXIT_USAGE, EXIT_NO_VERDICT = 0, 1, 2, 3
PROBES = Path(os.environ.get("ITO_COMPILE_PROBES") or ROOT / "config" / "compile_probe.json")
FIXTURES = ROOT / "tests" / "compile_fixtures"
PREPARED_MARKER = ".ito_view.json"
STAGE_MARKER = ".ito_compile_stage.json"
STAGE_TOOL = "it-takes-one-compile"
MOD_DIR = "ItTakesOne"
FIXTURE_DIR = "ItoCompileFixtures"
USER_DIR = "ItoCompileUser"
ENGINE_BINDINGS = ("Binds.Cache", "Binds.Cache.Headers")
EXPECT = {"EXPECT-ERROR": "error", "EXPECT-WARNING": "warning"}
KNOWN_GOOD_REVISION = "bbc3bbe88cd2d963730f11eff1944c75792a053d"
# Every switch is present in this executable. UserDir= is resolved against the project folder, inside the staging;
# as-skip-threaded-initialize compiles on the main thread instead of a worker while the main thread pumps.
ENGINE_ARGUMENTS = ("-run=AngelscriptTest", "-as-skip-threaded-initialize", "-NullRHI", "-NoSound", "-NoSplash",
                    "-Unattended", f"-UserDir={USER_DIR}")
MAX_STRING = 1 << 20
MAX_ITEMS = 1 << 18


class ProbeError(Exception):
    pass


class StageError(Exception):
    pass


# ---------------------------------------------------------------------------------------------- probe and executable

@dataclass
class Probe:
    profile: str
    breakpoint: int
    manager_global: int
    manager_success: int
    manager_diagnostics: int
    frame_success: int
    frame_files: int
    frame_modules: int
    signatures: list[tuple[int, bytes, str]]


def load_probe(exe_sha256: str, path: Path = PROBES) -> Probe | None:
    entry = read_json(path)["probes"].get(exe_sha256)
    if entry is None:
        return None
    number = lambda key: int(entry[key], 16)  # noqa: E731
    return Probe(entry["profile"], number("breakpoint"), number("manager_global"), number("manager_success"),
                 number("manager_diagnostics"), number("frame_success"), number("frame_files"), number("frame_modules"),
                 [(int(s["rva"], 16), bytes.fromhex(s["bytes"]), s["what"]) for s in entry["signatures"]])


def pe_layout(exe: Path) -> tuple[int, list[tuple[int, int, int, int]]]:
    """Entry point RVA and (virtual address, virtual size, raw offset, raw size) of each section."""
    with Path(exe).open("rb") as handle:
        head = handle.read(4096)
    if head[:2] != b"MZ" or len(head) < 0x40:
        raise ProbeError(f"not a PE executable: {exe}")
    pe = struct.unpack_from("<I", head, 0x3C)[0]
    if pe + 24 > len(head) or head[pe:pe + 4] != b"PE\0\0":
        raise ProbeError(f"not a PE executable: {exe}")
    count, optional_size = struct.unpack_from("<H", head, pe + 6)[0], struct.unpack_from("<H", head, pe + 20)[0]
    entry = struct.unpack_from("<I", head, pe + 24 + 16)[0]
    table = pe + 24 + optional_size
    if table + 40 * count > len(head):
        raise ProbeError(f"truncated section table: {exe}")
    sections = []
    for index in range(count):
        size, address, raw_size, raw = struct.unpack_from("<IIII", head, table + 40 * index + 8)
        sections.append((address, size, raw, raw_size))
    return entry, sections


def read_rva(exe: Path, rva: int, size: int) -> bytes:
    _, sections = pe_layout(exe)
    for address, virtual_size, raw, raw_size in sections:
        if address <= rva and rva + size <= address + min(virtual_size, raw_size):
            with Path(exe).open("rb") as handle:
                handle.seek(raw + rva - address)
                return handle.read(size)
    raise ProbeError(f"RVA 0x{rva:x} is outside the executable's sections")


def verify_probe(exe: Path, probe: Probe) -> list[str]:
    problems = []
    for rva, expected, what in probe.signatures:
        try:
            found = read_rva(exe, rva, len(expected))
        except ProbeError as error:
            problems.append(str(error))
            continue
        if found != expected:
            problems.append(f"0x{rva:x} ({what}): expected {expected.hex()}, found {found.hex()}")
    return problems


def probe_for(exe: Path) -> tuple[Probe | None, str]:
    """The verified probe of this executable, or None and the reason."""
    if not Path(exe).is_file():
        return None, f"executable not found: {exe}"
    digest = sha256_of(exe)
    probe = load_probe(digest)
    if probe is None:
        return None, f"no compile probe for this executable (sha256 {digest}); the offsets must be found again for it"
    problems = verify_probe(exe, probe)
    if problems:
        return None, "the executable does not match its probe: " + "; ".join(problems)
    return probe, f"probe {probe.profile} verified ({len(probe.signatures)} instruction signatures)"


# --------------------------------------------------------------------------------------- UE 4.26 containers in memory

Reader = Callable[[int, int], bytes]


def read_u8(read: Reader, address: int) -> int:
    return read(address, 1)[0]


def read_u64(read: Reader, address: int) -> int:
    return struct.unpack("<Q", read(address, 8))[0]


def read_fstring(read: Reader, address: int) -> str:
    data, num, cap = struct.unpack("<Qii", read(address, 16))
    if num == 0:
        return ""
    if num < 0 or num > MAX_STRING or cap < num or not data:
        raise ProbeError(f"implausible FString at 0x{address:x} ({num} of {cap})")
    return read(data, num * 2).decode("utf-16-le", errors="replace").rstrip("\0")


def read_tarray(read: Reader, address: int, stride: int) -> list[int]:
    data, num, cap = struct.unpack("<Qii", read(address, 16))
    if num == 0:
        return []
    if num < 0 or num > MAX_ITEMS or cap < num or not data:
        raise ProbeError(f"implausible TArray at 0x{address:x} ({num} of {cap})")
    return [data + index * stride for index in range(num)]


def read_sparse(read: Reader, address: int, stride: int) -> list[int]:
    """Allocated elements of a TSparseArray: data TArray, TBitArray (4 inline words, heap words, bit counts), free list."""
    data, num, cap = struct.unpack("<Qii", read(address, 16))
    inline = read(address + 16, 16)
    heap, bits, max_bits = struct.unpack("<Qii", read(address + 32, 16))
    free = struct.unpack("<i", read(address + 52, 4))[0]
    if num == 0:
        return []
    if num < 0 or num > MAX_ITEMS or cap < num or not data or bits < num or max_bits < bits or not 0 <= free <= num:
        raise ProbeError(f"implausible TSparseArray at 0x{address:x} ({num} of {cap}, {bits} bits, {free} free)")
    words = (num + 31) // 32
    flags = read(heap, words * 4) if heap else inline[:words * 4]
    if len(flags) < words * 4:
        raise ProbeError(f"TSparseArray at 0x{address:x} needs heap flags beyond its inline words")
    allocated = [index for index in range(num) if flags[index // 8] >> (index % 8) & 1]
    if len(allocated) != num - free:
        raise ProbeError(f"TSparseArray at 0x{address:x}: {len(allocated)} allocated, expected {num - free}")
    return [data + index * stride for index in allocated]


@dataclass
class Diagnostic:
    file: str
    row: int
    column: int
    severity: str
    message: str


def read_diagnostics(read: Reader, address: int) -> list[Diagnostic]:
    """TMap<FString, {FString Filename; TArray<{FString Message; int Row, Column; bool bIsError, bIsInfo}>}>."""
    found = []
    for element in read_sparse(read, address, 0x38):
        key = read_fstring(read, element)
        name = read_fstring(read, element + 0x10) or key
        for item in read_tarray(read, element + 0x20, 0x20):
            row, column, is_error, is_info = struct.unpack("<iiBB", read(item + 0x10, 10))
            severity = "error" if is_error else "info" if is_info else "warning"
            found.append(Diagnostic(name, row, column, severity, read_fstring(read, item)))
    return found


def read_modules(read: Reader, address: int) -> list[str]:
    """TArray<TSharedRef<FAngelscriptModuleDesc>>; the description starts with its module name."""
    names = []
    for reference in read_tarray(read, address, 16):
        target = read_u64(read, reference)
        if not target:
            raise ProbeError(f"null module reference at 0x{reference:x}")
        names.append(read_fstring(read, target))
    return names


def read_files(read: Reader, address: int) -> list[tuple[str, str]]:
    return [(read_fstring(read, item), read_fstring(read, item + 16)) for item in read_tarray(read, address, 0x20)]


# --------------------------------------------------------------------------------------------------- Windows debugger

@dataclass
class Run:
    state: str  # hit, exited, timeout
    seconds: float
    payload: object = None
    exit_code: int | None = None
    output: list[str] = field(default_factory=list)


def run_to_breakpoint(exe: Path, arguments: list[str], cwd: Path, rva: int, on_hit: Callable[[Reader, int, int], object],
                      timeout: float, heartbeat: Callable[[float], None] | None = None) -> Run:
    """Starts exe as a debuggee without a window, stops it at image base + rva with a hardware execute breakpoint on
    every thread, calls on_hit(read, image_base, rsp) and terminates it. The process and its children live in a job
    that kills them when this function returns, whatever happens."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    HANDLE, BOOL, DWORD, LPVOID = wintypes.HANDLE, wintypes.BOOL, wintypes.DWORD, ctypes.c_void_p
    SIZE = ctypes.c_size_t

    class STARTUPINFOW(ctypes.Structure):
        _fields_ = [("cb", DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
                    ("lpTitle", wintypes.LPWSTR), ("dwX", DWORD), ("dwY", DWORD), ("dwXSize", DWORD), ("dwYSize", DWORD),
                    ("dwXCountChars", DWORD), ("dwYCountChars", DWORD), ("dwFillAttribute", DWORD), ("dwFlags", DWORD),
                    ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD), ("lpReserved2", LPVOID),
                    ("hStdInput", HANDLE), ("hStdOutput", HANDLE), ("hStdError", HANDLE)]

    class PROCESS_INFORMATION(ctypes.Structure):
        _fields_ = [("hProcess", HANDLE), ("hThread", HANDLE), ("dwProcessId", DWORD), ("dwThreadId", DWORD)]

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [(name, ctypes.c_ulonglong) for name in ("r", "w", "o", "rb", "wb", "ob")]

    class BASIC_LIMIT(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", DWORD), ("MinimumWorkingSetSize", SIZE), ("MaximumWorkingSetSize", SIZE),
                    ("ActiveProcessLimit", DWORD), ("Affinity", SIZE), ("PriorityClass", DWORD), ("SchedulingClass", DWORD)]

    class EXTENDED_LIMIT(ctypes.Structure):
        _fields_ = [("Basic", BASIC_LIMIT), ("Io", IO_COUNTERS), ("ProcessMemoryLimit", SIZE), ("JobMemoryLimit", SIZE),
                    ("PeakProcessMemoryUsed", SIZE), ("PeakJobMemoryUsed", SIZE)]

    def bind(name, restype, *argtypes):
        function = getattr(kernel32, name)
        function.restype, function.argtypes = restype, list(argtypes)
        return function

    CreateProcessW = bind("CreateProcessW", BOOL, wintypes.LPCWSTR, wintypes.LPWSTR, LPVOID, LPVOID, BOOL, DWORD, LPVOID,
                          wintypes.LPCWSTR, ctypes.POINTER(STARTUPINFOW), ctypes.POINTER(PROCESS_INFORMATION))
    CreateJobObjectW = bind("CreateJobObjectW", HANDLE, LPVOID, wintypes.LPCWSTR)
    SetInformationJobObject = bind("SetInformationJobObject", BOOL, HANDLE, ctypes.c_int, LPVOID, DWORD)
    AssignProcessToJobObject = bind("AssignProcessToJobObject", BOOL, HANDLE, HANDLE)
    WaitForDebugEvent = bind("WaitForDebugEvent", BOOL, LPVOID, DWORD)
    ContinueDebugEvent = bind("ContinueDebugEvent", BOOL, DWORD, DWORD, DWORD)
    GetThreadContext = bind("GetThreadContext", BOOL, HANDLE, LPVOID)
    SetThreadContext = bind("SetThreadContext", BOOL, HANDLE, LPVOID)
    ReadProcessMemory = bind("ReadProcessMemory", BOOL, HANDLE, LPVOID, LPVOID, SIZE, ctypes.POINTER(SIZE))
    TerminateProcess = bind("TerminateProcess", BOOL, HANDLE, ctypes.c_uint)
    CloseHandle = bind("CloseHandle", BOOL, HANDLE)

    DEBUG_ONLY_THIS_PROCESS, CREATE_NO_WINDOW, BELOW_NORMAL = 0x2, 0x08000000, 0x4000
    STARTF_USESHOWWINDOW, SW_HIDE = 0x1, 0
    EXCEPTION_EVENT, CREATE_THREAD, CREATE_PROCESS, EXIT_THREAD, EXIT_PROCESS, LOAD_DLL, OUTPUT_STRING = 1, 2, 3, 4, 5, 6, 8
    DBG_CONTINUE, DBG_NOT_HANDLED = 0x00010002, 0x80010001
    BREAKPOINT, SINGLE_STEP = 0x80000003, 0x80000004
    CONTEXT_DEBUG_REGISTERS, CONTEXT_CONTROL = 0x00100010, 0x00100001
    KILL_ON_JOB_CLOSE = 0x2000

    context_buffer = ctypes.create_string_buffer(0x4D0 + 16)
    context_address = (ctypes.addressof(context_buffer) + 15) & ~15

    def context(thread, flags: int) -> int:
        ctypes.memset(context_address, 0, 0x4D0)
        struct.pack_into("<I", (ctypes.c_char * 0x4D0).from_address(context_address), 0x30, flags)
        if not GetThreadContext(thread, context_address):
            raise OSError(ctypes.get_last_error(), "GetThreadContext")
        return context_address

    def arm(thread, address: int) -> None:
        view = (ctypes.c_char * 0x4D0).from_address(context(thread, CONTEXT_DEBUG_REGISTERS))
        struct.pack_into("<Q", view, 0x48, address)  # Dr0
        struct.pack_into("<Q", view, 0x68, 0)  # Dr6
        struct.pack_into("<Q", view, 0x70, 1)  # Dr7: local enable 0, execute, length 1
        if not SetThreadContext(thread, context_address):
            raise OSError(ctypes.get_last_error(), "SetThreadContext")

    job = CreateJobObjectW(None, None)
    if not job:
        raise OSError(ctypes.get_last_error(), "CreateJobObjectW")
    limits = EXTENDED_LIMIT()
    limits.Basic.LimitFlags = KILL_ON_JOB_CLOSE
    if not SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
        CloseHandle(job)
        raise OSError(ctypes.get_last_error(), "SetInformationJobObject")

    startup = STARTUPINFOW()
    startup.cb = ctypes.sizeof(startup)
    startup.dwFlags = STARTF_USESHOWWINDOW
    startup.wShowWindow = SW_HIDE
    info = PROCESS_INFORMATION()
    command = subprocess.list2cmdline([str(exe), *arguments])
    started = time.monotonic()
    if not CreateProcessW(str(exe), ctypes.create_unicode_buffer(command), None, None, False,
                          DEBUG_ONLY_THIS_PROCESS | CREATE_NO_WINDOW | BELOW_NORMAL, None, str(cwd),
                          ctypes.byref(startup), ctypes.byref(info)):
        error = ctypes.get_last_error()
        CloseHandle(job)
        raise OSError(error, f"CreateProcessW {exe}")
    process = info.hProcess

    def read(address: int, size: int) -> bytes:
        buffer = ctypes.create_string_buffer(size)
        done = SIZE()
        if not ReadProcessMemory(process, address, buffer, size, ctypes.byref(done)) or done.value != size:
            raise ProbeError(f"cannot read {size} bytes at 0x{address:x}")
        return buffer.raw

    event = ctypes.create_string_buffer(176)
    threads: dict[int, int] = {}
    base = None
    result = Run("timeout", 0.0)
    try:
        if not AssignProcessToJobObject(job, process):
            TerminateProcess(process, 1)
            raise OSError(ctypes.get_last_error(), "AssignProcessToJobObject")
        last_beat = started
        while True:
            now = time.monotonic()
            if now - started > timeout:
                result = Run("timeout", now - started)
                break
            if heartbeat and now - last_beat >= 30:
                heartbeat(now - started)
                last_beat = now
            if not WaitForDebugEvent(event, 500):
                continue
            code, pid, tid = struct.unpack_from("<III", event, 0)
            status = DBG_CONTINUE
            if code == CREATE_PROCESS:
                file_handle, _, thread, base = struct.unpack_from("<QQQQ", event, 16)
                if file_handle:
                    CloseHandle(file_handle)
                threads[tid] = thread
                arm(thread, base + rva)
            elif code == CREATE_THREAD:
                thread = struct.unpack_from("<Q", event, 16)[0]
                threads[tid] = thread
                arm(thread, base + rva)
            elif code == EXIT_THREAD:
                threads.pop(tid, None)
            elif code == LOAD_DLL:
                file_handle = struct.unpack_from("<Q", event, 16)[0]
                if file_handle:
                    CloseHandle(file_handle)
            elif code == OUTPUT_STRING:
                pointer, unicode, length = struct.unpack_from("<QHH", event, 16)
                try:
                    raw = read(pointer, length)
                    text = raw.decode("utf-16-le" if unicode else "latin-1", errors="replace").rstrip("\0\r\n")
                    result.output = (result.output + [text])[-40:]
                except ProbeError:
                    pass
            elif code == EXIT_PROCESS:
                result = Run("exited", time.monotonic() - started, exit_code=struct.unpack_from("<I", event, 16)[0],
                             output=result.output)
                ContinueDebugEvent(pid, tid, DBG_CONTINUE)
                return result
            elif code == EXCEPTION_EVENT:
                exception, address = struct.unpack_from("<I", event, 16)[0], struct.unpack_from("<Q", event, 32)[0]
                if exception == SINGLE_STEP and base is not None and address == base + rva and tid in threads:
                    rsp = struct.unpack_from("<Q", (ctypes.c_char * 0x4D0).from_address(context(threads[tid], CONTEXT_CONTROL)), 0x98)[0]
                    seconds = time.monotonic() - started
                    try:
                        payload = on_hit(read, base, rsp)
                    finally:
                        TerminateProcess(process, 1)
                    result = Run("hit", seconds, payload, output=result.output)
                    ContinueDebugEvent(pid, tid, DBG_CONTINUE)
                    break
                if exception == BREAKPOINT:
                    # The loader's breakpoint (or an engine debug break): the loader may reset contexts armed earlier.
                    for thread in threads.values():
                        arm(thread, base + rva)
                else:
                    status = DBG_NOT_HANDLED
            ContinueDebugEvent(pid, tid, status)
        TerminateProcess(process, 1)
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if not WaitForDebugEvent(event, 500):
                continue
            code, pid, tid = struct.unpack_from("<III", event, 0)
            if code in (CREATE_PROCESS, LOAD_DLL):
                file_handle = struct.unpack_from("<Q", event, 16)[0]
                if file_handle:
                    CloseHandle(file_handle)
            ContinueDebugEvent(pid, tid, DBG_CONTINUE)
            if code == EXIT_PROCESS:
                break
        return result
    finally:
        TerminateProcess(process, 1)
        CloseHandle(info.hThread)
        CloseHandle(process)
        CloseHandle(job)


# ------------------------------------------------------------------------------------------------------------ staging

@dataclass
class Stage:
    root: Path
    work_root: Path
    links: dict[str, tuple[int, int]]
    created_work_root: bool = False

    @property
    def scripts(self) -> Path:
        return self.root / SCRIPT_DIR

    @property
    def exe(self) -> Path:
        return self.root / EXE


def is_link_candidate(rel: str) -> bool:
    return rel == EXE or (rel.startswith("Nuts/Content/Paks/") and rel.endswith(".pak"))


def prepared_marker(prepared: Path) -> dict | None:
    try:
        data = json.loads((prepared / PREPARED_MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if data.get("tool") == "it-takes-one" and data.get("state") == "ready" else None


def default_work_root(prepared: Path) -> Path:
    return Path(prepared).resolve().parent / ".ito_compile"


def script_files(root: Path):
    """(relative path, path) of every file the compiler gets: the script tree without the precompiled cache."""
    for current, dirs, names in os.walk(root):
        dirs.sort()
        folder = Path(current)
        for name in sorted(names):
            if folder == Path(root) and name in PRECOMPILED:
                continue
            yield (folder / name).relative_to(root).as_posix(), folder / name


def copy_scripts(source: Path, target: Path) -> None:
    for rel, path in script_files(source):
        destination = target / rel
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, destination)


def stage(prepared: Path, work_root: Path, scripts: Path, extra: dict[str, Path] | None = None,
          protected: list[Path] = (), exclude: tuple[str, ...] = ()) -> Stage:
    """A runnable copy of the prepared folder, without the `exclude` files, with `scripts` as its script tree (plus `extra`
    Script-relative files)."""
    prepared = Path(prepared).resolve()
    if prepared_marker(prepared) is None:
        raise StageError(f"{prepared} is not a ready prepared folder; run .\\tools\\build.ps1 -Prepare first")
    work_root = assert_safe_target(work_root, protected=[prepared, *protected], label="compile work root")
    if overlaps(work_root, scripts):
        raise StageError(f"the work root overlaps the scripts: {work_root}")
    created = not work_root.exists()
    work_root.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="stage_", dir=work_root)).resolve()
    (root / STAGE_MARKER).write_text(json.dumps({"tool": STAGE_TOOL, "prepared": str(prepared)}) + "\n", encoding="utf-8")
    result = Stage(root, work_root, {}, created)
    try:
        for current, dirs, names in os.walk(prepared):
            dirs.sort()
            folder = Path(current)
            for name in sorted(names):
                source = folder / name
                rel = source.relative_to(prepared).as_posix()
                if rel == PREPARED_MARKER or rel in exclude or rel.startswith(SCRIPT_DIR + "/"):
                    continue
                if source.is_symlink():
                    raise StageError(f"unexpected link in the prepared folder: {rel}")
                target = root / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                if is_link_candidate(rel):
                    if is_read_only(source):
                        raise StageError(f"read-only shared file, not linked: {rel}")
                    os.link(source, target)
                    info = source.stat()
                    result.links[rel] = (info.st_size, info.st_mtime_ns)
                else:
                    shutil.copyfile(source, target)
        if not result.links.get(EXE):
            raise StageError(f"the prepared folder has no {EXE}")
        # Without the app id next to the executable, the Steam API would restart the game through Steam.
        if not (root / "Nuts/Binaries/Win64/steam_appid.txt").is_file():
            raise StageError("the prepared folder has no Nuts/Binaries/Win64/steam_appid.txt")
        copy_scripts(Path(scripts), root / SCRIPT_DIR)
        for rel, source in (extra or {}).items():
            target = root / SCRIPT_DIR / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
    except BaseException:
        remove_stage(result)
        raise
    return result


def personal_folder() -> Path | None:
    base = os.environ.get("LOCALAPPDATA")
    return Path(base) / "ItTakesTwo" if base else None


def snapshot(folder: Path | None) -> dict[str, tuple[int, int]]:
    """Size and modification time of every file under the game's personal folder (saves, settings, crashes)."""
    found = {}
    if folder is not None and folder.is_dir():
        for current, _dirs, names in os.walk(folder):
            for name in names:
                path = Path(current) / name
                try:
                    info = path.stat()
                except OSError:
                    continue
                found[str(path.relative_to(folder))] = (info.st_size, info.st_mtime_ns)
    return found


def snapshot_changes(before: dict[str, tuple[int, int]], after: dict[str, tuple[int, int]]) -> list[str]:
    return sorted(key for key in before.keys() | after.keys() if before.get(key) != after.get(key))


def changed_links(staged: Stage) -> list[str]:
    changed = []
    for rel, (size, mtime) in staged.links.items():
        info = (staged.root / rel).stat()
        if (info.st_size, info.st_mtime_ns) != (size, mtime):
            changed.append(rel)
    return changed


def remove_stage(staged: Stage) -> None:
    """Deletes a staging folder this tool created: strictly inside its work root, marked, and free of links and
    junctions. Hard links are only unlinked, never written or re-attributed; copies are made writable if needed."""
    root, work_root = Path(staged.root).resolve(), Path(staged.work_root).resolve()
    if root.parent != work_root or not root.name.startswith("stage_") or overlaps(root, ROOT):
        raise StageError(f"refusing to remove {root}: not a staging folder of {work_root}")
    try:
        marker = json.loads((root / STAGE_MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        marker = {}
    if marker.get("tool") != STAGE_TOOL or has_reparse_point(root):
        raise StageError(f"refusing to remove {root}: missing marker or reached through a link")
    for current, dirs, names in os.walk(root, topdown=True):
        for name in dirs:
            if has_reparse_point(Path(current) / name):
                raise StageError(f"refusing to remove {root}: contains a link or junction at {Path(current) / name}")
    linked = {os.path.normcase(str(root / rel)) for rel in staged.links}
    for current, dirs, names in os.walk(root, topdown=False):
        for name in names:
            path = Path(current) / name
            if os.path.normcase(str(path)) not in linked and os.stat(path).st_nlink == 1 and is_read_only(path):
                os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
            os.unlink(path)
        for name in dirs:
            os.rmdir(Path(current) / name)
    safe_rmtree(root, work_root)
    if staged.created_work_root and not any(work_root.iterdir()):
        work_root.rmdir()


# --------------------------------------------------------------------------------------------------------- verdicts

def script_rel(name: str, script_root: Path) -> str | None:
    """The Script-relative path the engine means by a file or module path, or None."""
    text = name.replace("\\", "/")
    root = str(script_root).replace("\\", "/").rstrip("/") + "/"
    if text.lower().startswith(root.lower()):
        return text[len(root):]
    index = text.lower().rfind("/nuts/script/")
    if index >= 0:
        return text[index + len("/nuts/script/"):]
    if text.lower().endswith(".as") and not re.match(r"^[A-Za-z]:|^/", text):
        return text
    return None


def module_key(name: str) -> str:
    text = name.replace("\\", "/")
    if text.lower().endswith(".as"):
        text = text[:-3]
    return text.replace("/", ".").lower()


@dataclass
class Compile:
    succeeded: bool
    diagnostics: list[Diagnostic]
    modules: list[str]
    files: list[tuple[str, str]]


def read_compile(probe: Probe) -> Callable[[Reader, int, int], Compile]:
    def on_hit(read: Reader, base: int, rsp: int) -> Compile:
        manager = read_u64(read, base + probe.manager_global)
        if not manager:
            raise ProbeError("the script manager pointer is null")
        stored, framed = read_u8(read, manager + probe.manager_success), read_u8(read, rsp + probe.frame_success)
        if stored > 1 or stored != framed:
            raise ProbeError(f"compile result disagrees between the manager ({stored}) and the frame ({framed})")
        return Compile(bool(stored), read_diagnostics(read, manager + probe.manager_diagnostics),
                       read_modules(read, rsp + probe.frame_modules), read_files(read, rsp + probe.frame_files))
    return on_hit


@dataclass
class Verdict:
    code: int
    summary: str
    lines: list[str] = field(default_factory=list)
    errors: list[tuple[str | None, Diagnostic]] = field(default_factory=list)
    warnings: list[tuple[str | None, Diagnostic]] = field(default_factory=list)


def evaluate(run: Run, script_root: Path, required: set[str], display: Callable[[str], str] = lambda rel: rel,
             source_line: Callable[[str, int], str | None] = lambda rel, row: None) -> Verdict:
    if run.state == "timeout":
        return Verdict(EXIT_NO_VERDICT, f"no verdict: the compile did not finish within {run.seconds:.0f} s")
    if run.state == "exited":
        tail = "; ".join(run.output[-5:])
        return Verdict(EXIT_NO_VERDICT, f"no verdict: the game exited with code {run.exit_code} before the end of the "
                       f"compile{' (' + tail + ')' if tail else ''}")
    result: Compile = run.payload
    gathered = {script_rel(a, script_root) or script_rel(b, script_root) for a, b in result.files} - {None}
    compiled = {module_key(name) for name in result.modules}
    missing_files = sorted(rel for rel in required if rel not in gathered)
    missing_modules = sorted(rel for rel in required if module_key(rel) not in compiled)
    lines = [f"engine: initial compile ended after {run.seconds:.1f} s; {len(result.files)} script files gathered, "
             f"{len(result.modules)} modules; required modules found: {len(required) - len(missing_modules)}/{len(required)}"]
    errors = [(script_rel(d.file, script_root), d) for d in result.diagnostics if d.severity == "error"]
    warnings = [(script_rel(d.file, script_root), d) for d in result.diagnostics if d.severity == "warning"]
    failing = {d.file for _, d in errors}
    shown = []
    for diagnostic in result.diagnostics:
        rel = script_rel(diagnostic.file, script_root)
        if diagnostic.severity != "info" or diagnostic.file in failing:
            where = display(rel) if rel else diagnostic.file
            shown.append(f"{where}({diagnostic.row},{diagnostic.column}): {diagnostic.severity}: {diagnostic.message}")
            text = source_line(rel, diagnostic.row) if rel else None
            if text is not None and diagnostic.severity != "info":
                shown.append(f"    {text.strip()}")
    counts = {kind: sum(d.severity == kind for d in result.diagnostics) for kind in ("error", "warning", "info")}
    lines.append(f"diagnostics: {counts['error']} errors, {counts['warning']} warnings, {counts['info']} info")
    lines += shown
    if errors or not result.succeeded:
        summary = (f"compile failed: {len(errors)} errors" if errors
                   else "compile failed without an error diagnostic (the compiler's result flag is false)")
        return Verdict(EXIT_ERRORS, summary, lines, errors, warnings)
    if missing_files or missing_modules:
        sample = ", ".join((missing_modules or missing_files)[:5])
        hint = f"; engine module names look like {result.modules[:2]}" if result.modules else ""
        return Verdict(EXIT_NO_VERDICT, f"no verdict: the compiler reported success but {len(missing_modules)} required "
                       f"modules ({sample}) were not among the compiled ones{hint}", lines, warnings=warnings)
    return Verdict(EXIT_COMPILED, f"compiled: {len(result.modules)} modules, including {len(required)} required, no errors",
                   lines, warnings=warnings)


def required_modules(script_root: Path, patched: list[str]) -> set[str]:
    own = {path.relative_to(script_root).as_posix() for path in (script_root / MOD_DIR).rglob("*.as")} \
        if (script_root / MOD_DIR).is_dir() else set()
    return own | {rel for rel in patched if (script_root / rel).is_file()}


def patched_scripts(manifest: dict) -> dict[str, str]:
    """Script-relative path of each patched original and its patch."""
    prefix = SCRIPT_DIR + "/"
    return {entry["path"][len(prefix):]: entry["patch"] for entry in manifest.get("patches", [])
            if entry["path"].startswith(prefix)}


def source_reader(script_root: Path) -> Callable[[str, int], str | None]:
    cache: dict[str, list[str]] = {}

    def line(rel: str, row: int) -> str | None:
        if rel not in cache:
            try:
                cache[rel] = (script_root / rel).read_text(encoding="utf-8-sig", errors="replace").splitlines()
            except OSError:
                cache[rel] = []
        lines = cache[rel]
        return lines[row - 1] if 0 < row <= len(lines) else None
    return line


def repo_display(patches: dict[str, str], mod_root: Path = ROOT / "mod", label: str = "") -> Callable[[str], str]:
    def display(rel: str) -> str:
        if rel.startswith(MOD_DIR + "/") and (mod_root / "Script" / rel).is_file():
            return f"{label}mod/Script/{rel}"
        if rel in patches:
            return f"{SCRIPT_DIR}/{rel} [patched by {label}mod/{patches[rel]}]"
        if rel.startswith(FIXTURE_DIR + "/"):
            return f"tests/compile_fixtures/{rel[len(FIXTURE_DIR) + 1:]}"
        return f"{SCRIPT_DIR}/{rel}"
    return display


# --------------------------------------------------------------------------------------------------------- compile

def compile_tree(exe_probe: Probe, prepared: Path, work_root: Path, scripts: Path, required: set[str],
                 display: Callable[[str], str], timeout: float, extra: dict[str, Path] | None = None,
                 protected: list[Path] = (), keep: bool = False,
                 log: Callable[[str], None] = print) -> Verdict:
    staged = stage(prepared, work_root, scripts, extra, protected)
    log(f"staging: {staged.root}")
    personal = personal_folder()
    before = snapshot(personal)
    try:
        run = run_to_breakpoint(staged.exe, list(ENGINE_ARGUMENTS), staged.exe.parent, exe_probe.breakpoint,
                                read_compile(exe_probe), timeout,
                                heartbeat=lambda seconds: log(f"  still compiling ({seconds:.0f} s)"))
        verdict = evaluate(run, staged.scripts, required, display, source_reader(staged.scripts))
        changed = changed_links(staged)
        if changed:
            verdict = Verdict(EXIT_NO_VERDICT, "STOP: shared hard-linked files changed during the run: " + ", ".join(changed),
                              verdict.lines)
        touched = snapshot_changes(before, snapshot(personal))
        if touched:
            verdict = Verdict(EXIT_NO_VERDICT, f"STOP: files under {personal} changed during the run: " + ", ".join(touched),
                              verdict.lines)
        return verdict
    finally:
        if keep:
            log(f"kept: {staged.root} (delete it when done)")
        else:
            try:
                remove_stage(staged)
            except OSError:
                # The killed process may hold its files for a moment after the job closes.
                time.sleep(3)
                try:
                    remove_stage(staged)
                except OSError as error:
                    log(f"staging folder left in place: {staged.root} ({error})")


def print_verdict(verdict: Verdict, name: str = "") -> None:
    for line in verdict.lines:
        print(line)
    print(f"result{' ' + name if name else ''}: {verdict.summary}")


def resolve_exe(prepared: Path) -> tuple[Probe | None, str]:
    return probe_for(Path(prepared) / EXE)


# ---------------------------------------------------------------------------------------------------- approval cache

def approval_path(prepared: Path) -> Path:
    return prepared.parent / f".{prepared.name}.compile.json"


def compile_fingerprint(prepared: Path, probe: Probe, required: set[str]) -> str:
    """Everything that decides the verdict: compiler profile and this tool, executable, scripts and bindings."""
    digest = hashlib.sha256()

    def add(*parts: str) -> None:
        for part in parts:
            digest.update(part.encode("utf-8", "surrogatepass") + b"\0")

    add(repr(probe), repr(ENGINE_ARGUMENTS), sha256_of(Path(__file__)), sha256_of(prepared / EXE), repr(sorted(required)))
    # As in the update's quick verify, a file whose size and time still match the marker keeps its recorded hash.
    records = (prepared_marker(prepared) or {}).get("files", {})
    for rel, path in script_files(prepared / SCRIPT_DIR):
        record, info = records.get(f"{SCRIPT_DIR}/{rel}", {}), path.stat()
        unchanged = record.get("stat") == [info.st_size, info.st_mtime_ns] and "sha256" in record
        add(rel, record["sha256"] if unchanged else sha256_of(path))
    return digest.hexdigest()


def load_approval(path: Path, key: str) -> dict | None:
    try:
        entry = read_json(path)
        return entry if entry["key"] == key else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def cmd_check(args: argparse.Namespace) -> int:
    prepared = Path(args.prepared).resolve()
    probe, message = resolve_exe(prepared)
    print(message)
    if probe is None:
        print("result: no verdict")
        return EXIT_NO_VERDICT
    if os.name != "nt":
        print("result: no verdict: the debugger needs Windows")
        return EXIT_NO_VERDICT
    manifest = read_json(Path(args.mod) / "manifest.json") if (Path(args.mod) / "manifest.json").is_file() else {}
    patches = patched_scripts(manifest)
    scripts = prepared / SCRIPT_DIR
    required = required_modules(scripts, list(patches))
    print(f"compiling {scripts} with the game's compiler ({len(required)} mod and patched modules required)")
    try:
        cache = assert_safe_target(approval_path(prepared), protected=[prepared, Path(args.game)], label="compile cache")
        key = compile_fingerprint(prepared, probe, required)
        approval = load_approval(cache, key) if args.reuse and prepared_marker(prepared) else None
        if approval:
            print(f"compile cache: scripts, bindings, executable and compiler profile unchanged since the compile of "
                  f"{approval['compiled_at']}; the compiler was not started")
            print_verdict(Verdict(EXIT_COMPILED, f"{approval['summary']} (cached)", approval["lines"]))
            return EXIT_COMPILED
        cache.unlink(missing_ok=True)
        verdict = compile_tree(probe, prepared, Path(args.work_root or default_work_root(prepared)), scripts, required,
                               repo_display(patches, Path(args.mod)), args.timeout, protected=[Path(args.game)],
                               keep=args.keep)
        if verdict.code == EXIT_COMPILED and compile_fingerprint(prepared, probe, required) == key:
            write_json(cache, {"key": key, "compiled_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                               "summary": verdict.summary, "lines": verdict.lines})
    except Exception as error:  # noqa: BLE001 - whatever went wrong, the scripts are not approved
        print(f"result: no verdict: {type(error).__name__}: {error}")
        return EXIT_NO_VERDICT
    print_verdict(verdict)
    return verdict.code


def cmd_verify_profile(args: argparse.Namespace) -> int:
    probe, message = probe_for(Path(args.exe))
    print(message)
    if probe is not None:
        for rva, expected, what in probe.signatures:
            print(f"  0x{rva:07x} {expected.hex():<28} {what}")
    return EXIT_COMPILED if probe else EXIT_NO_VERDICT


# ------------------------------------------------------------------------------------------------------ regression

# Runs in its own interpreter so the revision's tools import their own siblings: composes the script tree that
# revision's build would write (originals, patches, mod scripts, default build config, mechanism catalog).
COMPOSE_WORKER = r"""
import hashlib, shutil, sys
from pathlib import Path
tools, game, out, cache = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4]
sys.path.insert(0, str(tools))
import prepare_game as pg
placeholder = out / "prepared"
if cache and Path(cache).is_file():
    shutil.copyfile(cache, pg.catalog_cache(placeholder))
manifest = pg.load_manifest(game) if hasattr(pg, "target_profiles") else pg.load_manifest()
scripts = pg.all_scripts(game, placeholder, log=lambda *a: None)
config = pg.render_config({}, manifest["profile"])
source, target = game / pg.SCRIPT_DIR, out / "Script"
for path in sorted(source.rglob("*")):
    rel = path.relative_to(source)
    if path.is_file() and not (len(rel.parts) == 1 and rel.name in pg.PRECOMPILED):
        (target / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target / rel)
prefix = pg.SCRIPT_DIR + "/"
for entry in manifest["patches"]:
    path = target / entry["path"][len(prefix):]
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != entry["original_sha256"]:
        sys.exit(f"original differs from the manifest: {entry['path']}")
    text, newline = pg.patcher.decode_script(data)
    patched = pg.patcher.encode_script(pg.patcher.apply(text, (pg.MOD / entry["patch"]).read_text(encoding="utf-8")), newline)
    if hashlib.sha256(patched).hexdigest() != entry["patched_sha256"]:
        sys.exit(f"patched result differs from the manifest: {entry['path']}")
    path.write_bytes(patched)
for rel, text in {**scripts, pg.CONFIG_SCRIPT: config}.items():
    path = target / rel[len(prefix):]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(pg.patcher.encode_script(text, "\r\n"))
print(len(list(target.rglob("*.as"))))
"""


def compose(tools: Path, game: Path, out: Path, catalog_cache: Path | None) -> Path:
    environment = {key: value for key, value in os.environ.items() if not key.startswith("ITO_")}
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    completed = subprocess.run([sys.executable, "-I", "-B", "-c", COMPOSE_WORKER, str(tools), str(game), str(out),
                                str(catalog_cache or "")], capture_output=True, text=True, env=environment,
                               cwd=str(out), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if completed.returncode != 0:
        raise StageError(f"composing the scripts of {tools.parent} failed: {(completed.stderr or completed.stdout).strip()[-2000:]}")
    return out / "Script"


def export_revision(revision: str, target: Path) -> Path:
    """Read-only export of the revision's tools, mod and config through git archive."""
    archive = subprocess.run(["git", "-C", str(ROOT), "archive", "--format=tar", revision, "tools", "mod", "config"],
                             capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if archive.returncode != 0:
        raise StageError(f"git archive {revision} failed: {archive.stderr.decode(errors='replace').strip()}")
    tar_path = target / "revision.tar"
    tar_path.write_bytes(archive.stdout)
    with tarfile.open(tar_path) as bundle:
        bundle.extractall(target / "tree", filter="data")
    tar_path.unlink()
    return target / "tree"


def fixture_expectations(folder: Path = FIXTURES) -> dict[str, tuple[str, set[int]]]:
    """Fixture file name -> (expected severity, marked lines); the valid control has no severity and no lines."""
    found = {}
    for path in sorted(folder.glob("*.as")):
        severity, lines = "", set()
        for number, text in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for marker, kind in EXPECT.items():
                if marker in text:
                    severity = kind
                    lines.add(number)
        found[path.name] = (severity, lines)
    return found


def judge_fixtures(expected: dict[str, tuple[str, set[int]]], verdict: Verdict) -> tuple[list[str], list[str], list[str]]:
    """(detected, undetected, unexpected) lines for the fixture set. Warnings elsewhere are not judged."""
    detected, undetected, unexpected = [], [], []
    by_file: dict[tuple[str, str], list[Diagnostic]] = {}
    for rel, diagnostic in verdict.errors + verdict.warnings:
        if rel and rel.startswith(FIXTURE_DIR + "/"):
            by_file.setdefault((rel[len(FIXTURE_DIR) + 1:], diagnostic.severity), []).append(diagnostic)
        elif diagnostic.severity == "error":
            unexpected.append(f"{rel or diagnostic.file}({diagnostic.row}): {diagnostic.message}")
    for name, (severity, lines) in expected.items():
        if severity != "error":
            unexpected += [f"{name}({d.row}): {d.message}" for d in by_file.get((name, "error"), [])]
        if not severity:
            continue
        found = by_file.get((name, severity), [])
        if not found:
            undetected.append(name)
        else:
            exact = any(d.row in lines for d in found)
            detected.append(f"{name}: {severity}: {found[0].message} (line {found[0].row}"
                            f"{'' if exact else ', not the marked line'})")
    return detected, undetected, unexpected


def make_scratch(prefix: str) -> tuple[Path, Path]:
    base = Path(tempfile.gettempdir()).resolve()
    if overlaps(base, ROOT) or base == Path(base.anchor) or has_reparse_point(base):
        raise StageError(f"unsafe temp folder {base}")
    return Path(tempfile.mkdtemp(prefix=prefix, dir=base)).resolve(), base


def cmd_version(args: argparse.Namespace) -> int:
    prepared, game = Path(args.prepared).resolve(), Path(args.game).resolve()
    probe, message = resolve_exe(prepared)
    print(message)
    if probe is None or os.name != "nt":
        print("result: no verdict")
        return EXIT_NO_VERDICT
    work_root = Path(args.work_root or default_work_root(prepared))
    # The bindings describe the engine that compiles, so they are the prepared folder's and never the version's.
    bindings = {name: prepared / SCRIPT_DIR / name for name in ENGINE_BINDINGS}

    def run(name: str, scripts: Path, required: set[str], display) -> Verdict:
        print(f"\n== {name}")
        verdict = compile_tree(probe, prepared, work_root, scripts, required, display, args.timeout, bindings, protected=[game])
        print_verdict(verdict, name)
        return verdict

    try:
        scratch, base = make_scratch("ito_ascompile_")
        try:
            patches = patched_scripts(read_json(ROOT / "mod" / "manifest.json"))
            scripts = compose(ROOT / "tools", game, scratch, prepared.parent / f".{prepared.name}.mechanisms.json")
            verdict = run("version with the mod", scripts, required_modules(scripts, list(patches)), repo_display(patches))
            if verdict.code != EXIT_COMPILED:
                original = run("its original scripts", game / SCRIPT_DIR, set(), lambda rel: f"{SCRIPT_DIR}/{rel}")
                if original.code != EXIT_COMPILED:
                    print("result: no verdict: this engine does not compile the version's original scripts either")
                    return EXIT_NO_VERDICT
            return verdict.code
        finally:
            safe_rmtree(scratch, base)
    except (StageError, ValueError, OSError, ProbeError) as error:
        print(f"result: no verdict: {error}")
        return EXIT_NO_VERDICT


SET_TITLES = {"A": "A original scripts", "B": "B confirmed revision", "C": "C current sources", "D": "D invalid fixtures"}


def print_step(done: int, total: int, label: str) -> None:
    """For the progress panel of tools\\test.ps1, which asks for it."""
    if os.environ.get("ITO_TEST_STEPS"):
        print(f"@@ito-step done={done} total={total} label={label}", flush=True)


def cmd_regression(args: argparse.Namespace) -> int:
    prepared, game = Path(args.prepared).resolve(), Path(args.game).resolve()
    probe, message = resolve_exe(prepared)
    print(message)
    if probe is None or os.name != "nt":
        print("result: no verdict")
        return EXIT_NO_VERDICT
    work_root = Path(args.work_root or default_work_root(prepared))
    sets = [name.strip().upper() for name in args.sets.split(",") if name.strip()]
    try:
        scratch, base = make_scratch("ito_ascompile_")
    except StageError as error:
        print(f"result: no verdict: {error}")
        return EXIT_NO_VERDICT
    cache = prepared.parent / f".{prepared.name}.mechanisms.json"
    outcome: dict[str, str] = {}
    try:
        current_manifest = read_json(ROOT / "mod" / "manifest.json")
        current_patches = patched_scripts(current_manifest)
        current_tree = None

        def run(name: str, scripts: Path, required: set[str], display, extra=None) -> Verdict:
            print(f"\n== {name}")
            verdict = compile_tree(probe, prepared, work_root, scripts, required, display, args.timeout, extra,
                                   protected=[game])
            print_verdict(verdict, name)
            return verdict

        def current() -> Path:
            nonlocal current_tree
            if current_tree is None:
                (scratch / "current").mkdir()
                current_tree = compose(ROOT / "tools", game, scratch / "current", cache)
            return current_tree

        for position, name in enumerate(sets):
            print_step(position, len(sets), SET_TITLES.get(name, name))
            if name == "A":
                verdict = run("A original scripts", game / SCRIPT_DIR, set(), lambda rel: f"{SCRIPT_DIR}/{rel}")
                outcome[name] = "ok" if verdict.code == EXIT_COMPILED else "FAILED"
            elif name == "B":
                (scratch / "revision").mkdir()
                tree = export_revision(args.revision, scratch / "revision")
                manifest = read_json(tree / "mod" / "manifest.json")
                patches = patched_scripts(manifest)
                (scratch / "b").mkdir()
                scripts = compose(tree / "tools", game, scratch / "b", None)
                verdict = run(f"B confirmed revision {args.revision}", scripts, required_modules(scripts, list(patches)),
                              repo_display(patches, tree / "mod", f"{args.revision}:"))
                outcome[name] = "ok" if verdict.code == EXIT_COMPILED else "FAILED"
            elif name == "C":
                scripts = current()
                verdict = run("C current sources", scripts, required_modules(scripts, list(current_patches)),
                              repo_display(current_patches))
                outcome[name] = "ok" if verdict.code == EXIT_COMPILED else "FAILED"
            elif name == "D":
                scripts = current()
                expected = fixture_expectations()
                fixtures = {f"{FIXTURE_DIR}/{fixture}": FIXTURES / fixture for fixture in expected}
                required = required_modules(scripts, list(current_patches)) | set(fixtures)
                verdict = run("D current plus invalid fixtures", scripts, required, repo_display(current_patches), fixtures)
                detected, undetected, unexpected = judge_fixtures(expected, verdict)
                # A compile may stop reporting after some failing modules: each fixture it left silent runs alone.
                for fixture in list(undetected) if verdict.code == EXIT_ERRORS else []:
                    single = run(f"D fixture {fixture} alone", scripts, required_modules(scripts, list(current_patches))
                                 | {f"{FIXTURE_DIR}/{fixture}"}, repo_display(current_patches),
                                 {f"{FIXTURE_DIR}/{fixture}": FIXTURES / fixture})
                    found, _, others = judge_fixtures({fixture: expected[fixture]}, single)
                    detected += found
                    unexpected += [line for line in others if line not in unexpected]
                    if found:
                        undetected.remove(fixture)
                for line in detected:
                    print(f"  detected   {line}")
                for line in undetected:
                    print(f"  UNDETECTED {line}")
                for line in unexpected:
                    print(f"  UNEXPECTED {line}")
                good = verdict.code == EXIT_ERRORS and not undetected and not unexpected
                outcome[name] = "ok" if good else "FAILED" if verdict.code in (EXIT_ERRORS, EXIT_COMPILED) else "no verdict"
            else:
                print(f"unknown set {name}; use A, B, C, D")
                return EXIT_USAGE
    except (StageError, ValueError, OSError, ProbeError) as error:
        print(f"result: no verdict: {error}")
        return EXIT_NO_VERDICT
    finally:
        safe_rmtree(scratch, base)
    print("\nregression: " + ", ".join(f"{name} {state}" for name, state in outcome.items()))
    return EXIT_COMPILED if all(state == "ok" for state in outcome.values()) else EXIT_ERRORS


# ------------------------------------------------------------------------------------------------------------ main

def main(argv: list[str] | None = None) -> int:
    defaults = local_folders.folders()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)

    def common_arguments(command: argparse.ArgumentParser) -> None:
        command.add_argument("--prepared", default=defaults["prepared"], help="prepared game folder (default %(default)s)")
        command.add_argument("--game", default=defaults["game"], help="Steam install, only read (default %(default)s)")
        command.add_argument("--work-root", help="staging parent on the prepared folder's volume "
                                                 "(default <prepared parent>\\.ito_compile)")
        command.add_argument("--timeout", type=float, default=900, help="seconds per compile (default %(default)s)")


    check = commands.add_parser("check", help="compile the prepared folder's scripts with the game's compiler")
    common_arguments(check)
    check.add_argument("--mod", default=os.environ.get("ITO_MOD") or str(ROOT / "mod"), help=argparse.SUPPRESS)
    check.add_argument("--keep", action="store_true", help="keep the staging folder for inspection")
    check.add_argument("--reuse", action="store_true", help="take a recorded approval of unchanged inputs")
    regression = commands.add_parser("regression", help="compile the A/B/C/D script sets and compare with expectations")
    common_arguments(regression)
    regression.add_argument("--sets", default="A,B,C,D")
    regression.add_argument("--revision", default=KNOWN_GOOD_REVISION,
                            help="last revision confirmed in game (default %(default)s)")
    version = commands.add_parser("version", help="compile another version's scripts with the mod in the prepared folder's engine")
    common_arguments(version)
    verify = commands.add_parser("verify-profile", help="check the executable against its probe without starting it")
    verify.add_argument("--exe", default=str(Path(defaults["game"]) / EXE))
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    if args.command == "check":
        return cmd_check(args)
    if args.command == "regression":
        return cmd_regression(args)
    if args.command == "version":
        return cmd_version(args)
    return cmd_verify_profile(args)


if __name__ == "__main__":
    sys.exit(main())
