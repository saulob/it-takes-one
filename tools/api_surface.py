"""What the mod uses of the game, native functions and properties and original scripts, and whether a version still has it."""
from __future__ import annotations

import argparse
import os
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


class InvalidScriptPath(ValueError):
    pass


class AmbiguousScript(Exception):
    def __init__(self, rel: str, paths: list[str]):
        super().__init__(f"{rel}: {', '.join(paths)}")
        self.paths = paths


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


def names_like(folder: Path, name: str, listings: dict[str, dict[str, list[str]]]) -> list[str]:
    table = listings.get(str(folder))
    if table is None:
        try:
            entries = os.listdir(folder)
        except (FileNotFoundError, NotADirectoryError):
            entries = []
        table = listings[str(folder)] = {}
        for entry in sorted(entries):
            table.setdefault(entry.casefold(), []).append(entry)
    return table.get(name.casefold(), [])


def locate_script(root: Path, rel: str, listings: dict | None = None) -> Path | None:
    """The file the game takes for a script path: the engine and Proton ignore case, so files that differ in case and content are refused."""
    parts = rel.split("/")
    if "\\" in rel or ":" in rel or any(part in ("", ".", "..") for part in parts):
        raise InvalidScriptPath(rel)
    listings = {} if listings is None else listings
    found = [root]
    for part in parts:
        found = [folder / name for folder in found for name in names_like(folder, part, listings)]
    files = {path.relative_to(root).as_posix(): path for path in found if path.is_file()}
    if len(files) > 1 and len({sha256_of(path) for path in files.values()}) > 1:
        raise AmbiguousScript(rel, sorted(files))
    return files.get(rel) or (files[min(files)] if files else None)


def check_scripts(surface: dict, game: Path) -> tuple[list[str], list[tuple[str, str, str]], list[str]]:
    """(changed, troubles, renamed) of the unpatched originals the mod relies on. A trouble is (kind, script, detail), of the kinds
    missing, member, ambiguous, unreadable and invalid; a changed script that still has every member is none."""
    changed, troubles, renamed, listings = [], [], [], {}
    root = game / SCRIPTS
    for rel, used in surface["scripts"].items():
        try:
            path = locate_script(root, rel, listings)
            if path is None:
                troubles.append(("missing", rel, ""))
                continue
            actual = path.relative_to(root).as_posix()
            if actual != rel:
                renamed.append(f"{rel} is {actual}")
            if script_digest(path) in used["known"]:
                continue
            changed.append(rel)
            text = script_text(path)
            troubles += [("member", rel, name) for name in used["members"] if not has_member(text, name)]
        except InvalidScriptPath:
            troubles.append(("invalid", rel, ""))
        except AmbiguousScript as error:
            troubles.append(("ambiguous", rel, ", ".join(error.paths)))
        except OSError as error:
            troubles.append(("unreadable", rel, type(error).__name__))
    return changed, troubles, renamed


TROUBLE_LINES = {"missing": "original script is missing", "member": "original script lacks", "ambiguous": "original script is ambiguous",
                 "unreadable": "original script cannot be read", "invalid": "original script path is invalid"}


def trouble_name(trouble: tuple[str, str, str]) -> str:
    _kind, rel, detail = trouble
    return f"{rel}: {detail}" if detail else rel


def trouble_line(trouble: tuple[str, str, str]) -> str:
    return f"{TROUBLE_LINES[trouble[0]]}: {trouble_name(trouble)}"


def script_differences(surface: dict, game: Path) -> tuple[list[str], list[str]]:
    changed, troubles, _renamed = check_scripts(surface, game)
    return changed, [trouble_name(trouble) for trouble in troubles]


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
