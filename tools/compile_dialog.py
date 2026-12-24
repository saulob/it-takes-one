#!/usr/bin/env python3
"""Notices the game's script compile error windows, whose text the shipping build writes to no file.

The window titled WINDOW_TITLE is drawn by the engine, so only its title can be read from outside; the text of a native
message box can be copied. Windows are only read: nothing is focused, clicked or closed.
"""
from __future__ import annotations

import ctypes
import os

WINDOW_TITLE = "Angelscript Compile Errors"
MARKER = "Angelscript code failed to compile"
SAVE_BY_HAND = "take a screenshot of the window, or copy its text by hand, before closing it"
FATAL = "Compiled in export /Script/Angelscript/"
DIALOG_CLASS = "#32770"
WM_GETTEXT, WM_GETTEXTLENGTH, SMTO_ABORTIFHUNG = 0x000D, 0x000E, 0x0002


def window_texts(pid: int) -> list[str]:
    """The titles of the windows owned by `pid` and the text of each control of its message boxes."""
    if os.name != "nt":
        return []
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.EnumChildWindows.argtypes = [wintypes.HWND, callback_type, wintypes.LPARAM]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, ctypes.c_void_p, wintypes.UINT,
                                           wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
    texts: list[str] = []

    def send(window, message: int, size: int, buffer) -> int:
        result = ctypes.c_size_t()
        sent = user32.SendMessageTimeoutW(window, message, size, buffer, SMTO_ABORTIFHUNG, 1000, ctypes.byref(result))
        return result.value if sent else 0

    def control(window, _) -> bool:
        length = send(window, WM_GETTEXTLENGTH, 0, None)
        if length:
            buffer = ctypes.create_unicode_buffer(length + 1)
            send(window, WM_GETTEXT, length + 1, buffer)
            texts.append(buffer.value)
        return True

    on_control = callback_type(control)

    def top_level(window, _) -> bool:
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
        if owner.value == pid:
            title = ctypes.create_unicode_buffer(128)
            if user32.GetWindowTextW(window, title, len(title)):
                texts.append(title.value)
            name = ctypes.create_unicode_buffer(32)
            user32.GetClassNameW(window, name, len(name))
            if name.value == DIALOG_CLASS:
                user32.EnumChildWindows(window, on_control, 0)
        return True

    user32.EnumWindows(callback_type(top_level), 0)
    return texts


class CompileErrors:
    def __init__(self, log, read=window_texts):
        self.log, self.read = log, read
        self.captured: set[str] = set()
        self.shown = False
        self.failure = ""

    def poll(self, pid: int) -> None:
        try:
            texts = self.read(pid)
        except (OSError, ctypes.ArgumentError) as error:
            if not self.failure:
                self.failure = str(error)
                self.log.session(f"the game's windows cannot be read: {error}")
            return
        for text in texts:
            if text == WINDOW_TITLE and not self.shown:
                self.shown = True
                self.log.session(f"the game is showing its '{WINDOW_TITLE}' window; its text cannot be read from outside: {SAVE_BY_HAND}")
            if MARKER in text and text not in self.captured:
                self.captured.add(text)
                for line in text.splitlines():
                    self.log.write(f"[script-compile] {line}", echo=True)

    def explain(self, error_message: str) -> None:
        """Called with a crash report's message: says where the compile errors are."""
        if FATAL not in error_message:
            return
        if self.captured:
            self.log.session("the mod scripts did not compile: the [script-compile] lines above are the cause of this crash")
        else:
            seen = f"the game showed its '{WINDOW_TITLE}' window" if self.shown else "no error window was seen"
            self.log.session(f"the mod scripts did not compile and {seen}; the crash names only the first asset that needs a script "
                             f"class, so send the errors with this log: {SAVE_BY_HAND}")
