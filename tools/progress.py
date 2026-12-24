"""Progress events for build.ps1: one stage at a time, counted from real work, throttled, flushed at once.

Disabled unless ITO_PROGRESS=1; build.ps1 turns the events into a bar. Events are single lines:
  @@ito-progress stage total=<n|-> label=<text>
  @@ito-progress tick done=<n>
  @@ito-progress end done=<n>
"""
from __future__ import annotations

import os
import sys
import time

PREFIX = "@@ito-progress "
INTERVAL = 0.1


class Cancelled(BaseException):
    """The user stopped the operation. Not an Exception, so no broad handler on the way swallows it."""


class Progress:
    def __init__(self, write=None, clock=time.monotonic, interval: float = INTERVAL, cancelled=None):
        self._cancelled = cancelled
        self._write = write
        self._clock = clock
        self._interval = interval
        self._done = 0
        self._emitted_at = 0.0
        self._open = False

    @property
    def enabled(self) -> bool:
        return self._write is not None

    def check(self) -> None:
        if self._cancelled is not None and self._cancelled():
            raise Cancelled()

    def stage(self, label: str, total: int | None = None, size: int | None = None) -> None:
        self.check()
        self.end()
        self._done = 0
        self._open = True
        if self._write:
            self._emitted_at = self._clock()
            self._write(f"{PREFIX}stage total={'-' if total is None else total} label={label}")

    def data(self, count: int) -> None:
        """Bytes copied within the current stage."""
        self.check()

    def tick(self, count: int = 1) -> None:
        self.check()
        self._done += count
        if self._write is None:
            return
        now = self._clock()
        if now - self._emitted_at >= self._interval:
            self._emitted_at = now
            self._write(f"{PREFIX}tick done={self._done}")

    def end(self) -> None:
        if self._open and self._write:
            self._write(f"{PREFIX}end done={self._done}")
        self._open = False


def _stdout_line(line: str) -> None:
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


current = Progress(_stdout_line if os.environ.get("ITO_PROGRESS") == "1" else None)
