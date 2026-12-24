"""What the mod uses of the game, native functions and properties and original scripts, and whether a version still has it."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import api_model  # noqa: E402
from common import ROOT, read_json, sha256_of  # noqa: E402

SURFACE = ROOT / "config" / "api_surface.json"
SCRIPTS = "Nuts/Script"
BINDS = f"{SCRIPTS}/Binds.Cache"
DIGITS = 20


def signature(member: api_model.Member) -> str:
    if member.kind != "method":
        return member.type
    optional = f" optional from {member.low + 1}" if member.low < member.high else ""
    return f"{member.type}({', '.join(member.params)}){optional}"


def declarations(binds: Path) -> dict[str, list[str]]:
    """Every native declaration of a game: owner.name -> its overloads."""
    native = api_model.read_binds(binds)
    found: dict[str, set[str]] = {}
    for owners in (native.members, native.mixins, native.namespaces):
        for owner, members in owners.items():
            for name, overloads in members.items():
                for member in overloads:
                    declared_by = member.owner if owners is native.mixins else owner
                    found.setdefault(f"{declared_by}.{name}", set()).add(signature(member))
    return {name: sorted(overloads) for name, overloads in found.items()}


def differences(surface: dict, binds: Path) -> tuple[list[str], list[str]]:
    """(missing, changed) among what the mod uses. An API fits when it has every overload one of the known versions has."""
    present = declarations(binds)
    missing, changed = [], []
    for name, versions in surface["apis"].items():
        if name not in present:
            missing.append(name)
        elif not any(set(known) <= set(present[name]) for known in versions):
            changed.append(f"{name}: {' | '.join(present[name])} (known: {' | '.join(versions[0])})")
    return missing, changed


def script_digest(path: Path) -> str:
    return sha256_of(path)[:DIGITS] if path.is_file() else ""


def script_text(path: Path) -> str:
    """The code of a script without its comments."""
    return re.sub(r"/\*.*?\*/|//[^\n]*", " ", path.read_text(encoding="utf-8", errors="replace"), flags=re.S) if path.is_file() else ""


def has_member(text: str, name: str) -> bool:
    return re.search(rf"\b(?:Get|Set)?{re.escape(name)}\b", text) is not None


def script_differences(surface: dict, game: Path) -> tuple[list[str], list[str]]:
    """(changed, missing) among the unpatched original scripts the mod relies on: the ones no known version has like this, and what
    the mod uses and they no longer have. A changed script that still has it all is no obstacle."""
    changed, missing = [], []
    for rel, used in surface["scripts"].items():
        path = game / SCRIPTS / rel
        if script_digest(path) in used["known"]:
            continue
        if not path.is_file():
            missing.append(rel)
            continue
        changed.append(rel)
        text = script_text(path)
        missing += [f"{rel}: {name}" for name in used["members"] if not has_member(text, name)]
    return changed, missing


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path, help="an install, only read")
    args = parser.parse_args(argv)
    missing, changed = differences(read_json(SURFACE), args.game / BINDS)
    scripts, gone = script_differences(read_json(SURFACE), args.game)
    for line in [*[f"missing: {name}" for name in [*missing, *gone]], *[f"changed: {line}" for line in changed], *[f"other script: {rel}" for rel in scripts]]:
        print(line)
    return 1 if missing or changed or gone else 0


if __name__ == "__main__":
    sys.exit(main())
