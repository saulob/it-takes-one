#!/usr/bin/env python3
"""Identify an It Takes Two install against config/profiles.json (read-only)."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import load_profiles, sha256_of  # noqa: E402

EXE = "Nuts/Binaries/Win64/ItTakesTwo.exe"
SCRIPT_DIR = "Nuts/Script"
BINDS = f"{SCRIPT_DIR}/Binds.Cache"
PRECOMPILED = ("PrecompiledScript.Cache", "PrecompiledScript_Shipping.Cache")

EXIT_OK, EXIT_FAIL, EXIT_USAGE, EXIT_INCOMPATIBLE = 0, 1, 2, 3


def steam_buildid(game: Path) -> str | None:
    profiles = load_profiles()
    manifest = game.parent.parent / f"appmanifest_{profiles['steam_appid']}.acf"
    if not manifest.is_file():
        return None
    text = manifest.read_text(encoding="utf-8", errors="replace")
    folder = re.search(r'"installdir"\s+"([^"]+)"', text)
    if folder and folder.group(1).lower() != game.name.lower():
        return None  # another copy beside the one Steam manages
    match = re.search(r'"buildid"\s+"(\d+)"', text)
    return match.group(1) if match else None


def detect(game: Path, profiles: dict | None = None) -> dict:
    """Names an install by its native bindings, the one file that differs in every known version. Nothing else is read."""
    profiles = profiles or load_profiles()
    game = Path(game)
    report: dict = {"game": str(game), "status": "not_found", "profile": None, "problems": []}
    missing = [rel for rel in (EXE, BINDS) if not (game / rel).is_file()]
    if missing:
        report["problems"] += [f"missing {rel}" for rel in missing]
        return report
    digest = sha256_of(game / BINDS)
    report.update(steam_buildid=steam_buildid(game), binds_sha256=digest, fingerprints={BINDS: digest})
    profile = next((profile for profile in profiles["profiles"] if profile["binds_sha256"] == digest), None)
    if profile is None:
        report["status"] = "unknown"
        report["problems"].append(f"{BINDS} is not one of a known version")
    else:
        report.update(status="ok", profile=profile["id"])
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = detect(args.game)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"status: {report['status']}")
        print(f"profile: {report['profile']}")
        for problem in report["problems"]:
            print(f"problem: {problem}")
    if report["status"] == "ok":
        return EXIT_OK
    return EXIT_INCOMPATIBLE


if __name__ == "__main__":
    sys.exit(main())
