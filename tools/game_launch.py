"""How the game's process is made: here as Windows makes it, in proton.py through the compatibility tool of Steam. session.run and
fast_start.run_game know only this interface."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import processes  # noqa: E402
import start_diagnosis  # noqa: E402

CREATE_NO_WINDOW = 0x08000000
SW_SHOWNORMAL = 1


def window_options(executable: str):
    """(creation flags, startup information). A console is kept away from console programs only; the game's window is shown as Windows
    shows any other, whatever the launcher was started with."""
    if os.name != "nt":
        return 0, None
    startup = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=SW_SHOWNORMAL)
    return CREATE_NO_WINDOW if start_diagnosis.is_console(executable) else 0, startup


class Direct:
    """The game is the process that is started, so its end and its exit code are the ones of the game."""

    indirect = False  # whether another process stands between the launcher and the game

    def __init__(self, environment: dict | None = None):
        self.environment = environment

    def command(self, program: str | Path, arguments: list[str]) -> list[str]:
        return [str(program), *arguments]

    def path(self, path: Path) -> str:
        """The path as the game has to be told."""
        return str(path)

    def local_data(self, save_dir: Path) -> Path:
        """The Local AppData folder the game sees."""
        return Path(save_dir).parent

    def options(self, program: str | Path) -> dict:
        flags, startup = window_options(str(program))
        return {"creationflags": flags, "startupinfo": startup}

    def hidden_options(self) -> dict:
        """For a run nobody sees and that gives way to other programs."""
        if sys.platform != "win32":
            return {"start_new_session": True}
        startup = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=0)
        return {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS, "startupinfo": startup}

    def group(self):
        """Ends every process put into it, and whatever those started, when it is left."""
        return processes.Job()

    def facts(self, program: str | Path) -> list[str]:
        quiet = window_options(str(program))[0]
        return [f"method: CreateProcess through Python subprocess, {'no console window' if quiet else 'the game opens its own window normally'}, no elevation requested"]

    def running(self) -> list[int]:
        """The game's own processes, when they are not the one that was started."""
        return []

    def alive(self, _pid: int) -> bool:
        return False

    def code_fact(self, _code: int) -> str:
        """What has to be known to read this exit code."""
        return ""

    def steps(self) -> list[tuple[str, str]]:
        """What can be seen of the way to the game's process: (key, text)."""
        return []

    def stop(self) -> list[int]:
        return []

    def left_open(self, pid: int, since: float) -> dict[int, str]:
        """PID and name of what the game started and left running."""
        return processes.descendants(pid, since)


def of(environment: "dict | Direct | None") -> Direct:
    return environment if isinstance(environment, Direct) else Direct(environment)
