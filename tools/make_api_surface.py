"""Developer tool: writes config/api_surface.json, what the mod uses of the game, from the installs of every known version.

    python tools/make_api_surface.py <game folder> [<game folder>...]

The folders are only read. Run it with all versions after a change to the mod's scripts or patches.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import api_check  # noqa: E402
import api_surface  # noqa: E402
from common import write_json  # noqa: E402

IMPORT = re.compile(r"^\s*import\s+([\w.]+)\s*;", re.MULTILINE)


def on_disk(game: Path, rel: str, listings: dict) -> str | None:
    """A script path as this game's files are named: imports ignore case, a Linux folder does not."""
    root = game / api_surface.SCRIPTS
    path = api_surface.locate_script(root, rel, listings)
    return path.relative_to(root).as_posix() if path else None


def used(game: Path) -> tuple[set[str], dict[str, set[str]]]:
    """The names in this game's bindings that the mod's modules and patches were proven against, and the scripts they rely on with
    the members taken from each."""
    modules = api_check.own_module_sources()
    model, added, _ = api_check.build_model(game, modules)
    names: set[str] = set()
    scripts: dict[str, set[str]] = {f"{path.replace('.', '/')}.as": set() for text in modules.values() for path in IMPORT.findall(text)}
    for access in api_check.mod_accesses(model, modules, added):
        if access.verdict == "proven" and access.detail.startswith("declared"):
            owner = access.detail.removeprefix("declared on ") if access.detail != "declared" else access.receiver
            names.update(f"{owner}.{accessor}{access.member}" for accessor in ("", "Get", "Set"))
            module = model.types[owner].module if owner in model.types else owner
            scripts.setdefault(module.removeprefix(f"{api_surface.SCRIPTS}/"), set()).add(access.member)
    listings: dict = {}
    patched = {on_disk(game, entry["path"].removeprefix(f"{api_surface.SCRIPTS}/"), listings) for entry in api_check.manifest_patches(game)}
    relied: dict[str, set[str]] = {}
    for rel, members in scripts.items():
        actual = on_disk(game, rel, listings)
        if actual and actual not in patched:
            relied.setdefault(actual, set()).update(members)
    return names, relied


def export(games: list[Path], path: Path = api_surface.SURFACE) -> int:
    """Keeps every API the mod uses in any version when all of them declare it, with each version's overloads once."""
    names, scripts = zip(*[used(game) for game in games])
    versions = [api_surface.declarations(game / api_surface.BINDS) for game in games]
    declared = {name for name in set.union(*names) if any(name in version for version in versions)}
    apis = {}
    for name in sorted(declared):
        if all(name in version for version in versions):
            apis[name] = [list(item) for item in dict.fromkeys(tuple(version[name]) for version in versions)]
    spellings: dict[str, set[str]] = {}
    for rel in set().union(*scripts):
        spellings.setdefault(rel.casefold(), set()).add(rel)
    relied, listings = {}, [{} for _game in games]
    for names_of_one in sorted(spellings.values(), key=min):
        rel = min(names_of_one)
        roots = [game / api_surface.SCRIPTS for game in games]
        paths = [api_surface.locate_script(root, rel, listing) or root / rel for root, listing in zip(roots, listings)]
        texts = [api_surface.script_text(path) for path in paths]
        members = sorted(set().union(*[found.get(name, set()) for found in scripts for name in names_of_one]))
        relied[rel] = {"known": list(dict.fromkeys(api_surface.script_digest(path) for path in paths)),
                       "members": [member for member in members if all(api_surface.has_member(text, member) for text in texts)]}
    write_json(path, {"schema": 2, "apis": apis, "scripts": relied})
    for name in sorted(declared - set(apis)):
        print(f"only in some of the versions: {name}")
    return len(apis)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("games", type=Path, nargs="+")
    print(f"{export(parser.parse_args(argv).games)} APIs written to {api_surface.SURFACE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
