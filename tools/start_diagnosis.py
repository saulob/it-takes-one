"""Why Windows did not start the game. The executable and the registry are only read; nothing is changed or elevated."""
from __future__ import annotations

import ctypes
import os
import re
import struct
import sys
from pathlib import Path

ERROR_FILE_NOT_FOUND, ERROR_PATH_NOT_FOUND, ERROR_ACCESS_DENIED, ERROR_ELEVATION_REQUIRED = 2, 3, 5, 740
CONSOLE_SUBSYSTEM = 3
LAYERS = r"Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers"
ADMIN_LAYER = "RUNASADMIN"
SCOPES = {"user": "this user", "machine": "all users"}
CAUSES = {"compatibility": "Run this program as an administrator is set for this executable",
          "manifest": "the executable's manifest asks for administrator permission",
          "environment": "__COMPAT_LAYER of the launcher's environment asks for administrator permission",
          "unknown": "no setting or manifest entry that explains it was found"}


def read_layers(executable: str | Path) -> list[tuple[str, str]]:
    """(scope, value) of the compatibility settings Windows keeps for exactly this executable."""
    if sys.platform != "win32":
        return []
    import winreg
    name, found = os.path.normpath(executable).replace("/", "\\"), []
    for scope, hive in (("user", winreg.HKEY_CURRENT_USER), ("machine", winreg.HKEY_LOCAL_MACHINE)):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, LAYERS, 0, winreg.KEY_READ | view) as key:
                    value, kind = winreg.QueryValueEx(key, name)
            except OSError:
                continue
            if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) and (scope, value) not in found:
                found.append((scope, value))
    return found


def admin_scopes(executable: str | Path) -> tuple[str, ...]:
    return tuple(dict.fromkeys(scope for scope, value in read_layers(executable) if ADMIN_LAYER in value.upper().split()))


def scope_text(scopes) -> str:
    return ", ".join(SCOPES[scope] for scope in scopes)


def manifest_level(executable: str | Path) -> str:
    """requestedExecutionLevel of the embedded manifest, or "". The file is mapped as data, so none of its code runs."""
    if sys.platform != "win32":
        return ""
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    for name, result, arguments in (("LoadLibraryExW", wintypes.HMODULE, (wintypes.LPCWSTR, wintypes.HANDLE, wintypes.DWORD)),
                                    ("FindResourceW", wintypes.HANDLE, (wintypes.HMODULE, ctypes.c_void_p, ctypes.c_void_p)),
                                    ("SizeofResource", wintypes.DWORD, (wintypes.HMODULE, wintypes.HANDLE)),
                                    ("LoadResource", wintypes.HANDLE, (wintypes.HMODULE, wintypes.HANDLE)),
                                    ("LockResource", ctypes.c_void_p, (wintypes.HANDLE,)),
                                    ("FreeLibrary", wintypes.BOOL, (wintypes.HMODULE,))):
        function = getattr(kernel, name)
        function.restype, function.argtypes = result, arguments
    module = kernel.LoadLibraryExW(str(executable), None, 0x22)  # as a data file and image resource
    if not module:
        return ""
    try:
        resource = kernel.FindResourceW(module, 1, 24)  # the process manifest, RT_MANIFEST
        if not resource:
            return ""
        text = ctypes.string_at(kernel.LockResource(kernel.LoadResource(module, resource)), kernel.SizeofResource(module, resource))
    finally:
        kernel.FreeLibrary(module)
    match = re.search(rb"requestedExecutionLevel[^>]*?\slevel\s*=\s*[\"'](\w+)", text)
    return match[1].decode() if match else ""


def is_console(executable: str | Path) -> bool:
    """Whether Windows would open a console window for this program, as its header says."""
    try:
        with open(executable, "rb") as handle:
            head = handle.read(4096)
        offset = struct.unpack_from("<I", head, 60)[0]
        return head[:2] == b"MZ" and head[offset:offset + 4] == b"PE\0\0" and struct.unpack_from("<H", head, offset + 92)[0] == CONSOLE_SUBSYSTEM
    except (OSError, struct.error):
        return False


def elevation_cause(scopes, level: str, environment=None) -> str:
    """Which of CAUSES explains ERROR_ELEVATION_REQUIRED. A manifest that demands it wins: no setting can undo it."""
    if level == "requireAdministrator":
        return "manifest"
    if scopes:
        return "compatibility"
    if level == "highestAvailable":
        return "manifest"
    layers = (os.environ if environment is None else environment).get("__COMPAT_LAYER", "").upper().split()
    return "environment" if ADMIN_LAYER in layers else "unknown"
