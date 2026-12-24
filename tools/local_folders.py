#!/usr/bin/env python3
"""The folders of this PC for the development tools: config/local.json, which is never shared, or what Steam's lists give.

    python tools/local_folders.py        prints them as JSON

config/local.json has any of "game", "prepared" and "logs"."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import steam_library  # noqa: E402
from common import ROOT, load_profiles, read_json  # noqa: E402

LOCAL = ROOT / "config" / "local.json"
NAMES = ("game", "prepared", "logs")


def folders(registry=steam_library.read_registry) -> dict[str, str]:
    """Empty where nothing is known; a tool then needs the folder as an argument."""
    given = load_profiles()["defaults"]
    if not os.environ.get("ITO_PROFILES") and LOCAL.is_file():
        given = {**given, **read_json(LOCAL)}
    found = {name: str(given[name]) for name in NAMES if given.get(name)}
    if "game" not in found:
        installs = [install for install in steam_library.find_installs(registry)[0] if install.usable]
        found["game"] = str(installs[0].path) if installs else ""
    # The prepared folder has hard links of the game, so it goes on the same drive.
    drive = Path(found["game"]).anchor
    found.setdefault("prepared", str(Path(drive) / "ItTakesOne" / "game") if drive else "")
    found.setdefault("logs", str(ROOT / "build" / "logs"))
    return {name: found[name] for name in NAMES}


if __name__ == "__main__":
    print(json.dumps(folders()))
