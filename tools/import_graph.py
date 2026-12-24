#!/usr/bin/env python3
"""Import cycles the mod adds to the game's scripts.

The compiler refuses any module that reaches itself through its imports. A patch that imports a mod module puts that
module and everything it imports under the patched original, so one import in a mod module can close a cycle through
scripts the mod never touches. This check reads the scripts as the engine will compile them (originals, patched originals
and mod modules) and reports every cycle the game's own scripts and the known good revision do not have, with its chain.
It is not a compiler: the real compiler stays the authority on whether the scripts compile.
"""
from __future__ import annotations

import argparse
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import api_check  # noqa: E402
import as_compile  # noqa: E402
import patcher  # noqa: E402
from common import ROOT, has_reparse_point, overlaps, read_json, safe_rmtree, sha256_bytes  # noqa: E402
from install_profile import SCRIPT_DIR  # noqa: E402

Graph = dict[str, set[str]]


def module_name(rel: str) -> str:
    path = rel[len(SCRIPT_DIR) + 1:] if rel.lower().startswith(SCRIPT_DIR.lower() + "/") else rel
    return path.removesuffix(".as").replace("/", ".")


def graph(sources: dict[str, str]) -> tuple[Graph, dict[str, str]]:
    """Module imports keyed by lower-cased path, and each key's spelling; imports of unknown modules are api-check's."""
    names = {rel.lower(): rel for rel in sources}
    edges = {rel.lower(): {m for m in api_check.imports_of(text) if m in names} for rel, text in sources.items()}
    return edges, names


def components(edges: Graph) -> list[set[str]]:
    """Strongly connected components that hold a cycle (Tarjan, iterative: the game's chains are deep)."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    found: list[set[str]] = []
    for root in sorted(edges):
        if root in index:
            continue
        work = [(root, iter(sorted(edges[root])))]
        index[root] = low[root] = len(index)
        stack.append(root)
        on_stack.add(root)
        while work:
            node, children = work[-1]
            child = next(children, None)
            if child is not None:
                if child not in index:
                    index[child] = low[child] = len(index)
                    stack.append(child)
                    on_stack.add(child)
                    work.append((child, iter(sorted(edges[child]))))
                elif child in on_stack:
                    low[node] = min(low[node], index[child])
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[node])
            if low[node] == index[node]:
                component = set()
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    component.add(member)
                    if member == node:
                        break
                if len(component) > 1 or node in edges[node]:
                    found.append(component)
    return found


def path_within(edges: Graph, component: set[str], start: str, goal: str) -> list[str]:
    """Shortest import path from start to goal inside one component (breadth first, sorted for stable output)."""
    previous = {start: ""}
    queue = [start]
    for node in queue:
        if node == goal:
            break
        for child in sorted(edges[node] & component):
            if child not in previous:
                previous[child] = node
                queue.append(child)
    path = [goal]
    while path[-1] != start:
        path.append(previous[path[-1]])
    return path[::-1]


def added_cycles(final: Graph, *known: Graph) -> list[list[str]]:
    """For each import no known graph has that closes a cycle: the import, then the way back to its importer."""
    accepted = [component for edges in known for component in components(edges)]
    chains, seen = [], set()
    for component in components(final):
        if any(component <= other for other in accepted):
            continue
        for importer in sorted(component):
            for imported in sorted(final[importer] & component):
                if any(imported in edges.get(importer, ()) for edges in known):
                    continue
                chain = [importer, *path_within(final, component, imported, importer)]
                key = frozenset(zip(chain, chain[1:]))
                if key not in seen:
                    seen.add(key)
                    chains.append(chain)
    return chains


def describe(chain: list[str], names: dict[str, str], original: Graph) -> str:
    """The chain in import order; [mod] marks the imports the game's own scripts do not have."""
    text = module_name(names[chain[0]])
    for importer, imported in zip(chain, chain[1:]):
        text += (" imports " if imported in original.get(importer, ()) else " imports [mod] ") + module_name(names[imported])
    return text


def problems(final_sources: dict[str, str], originals: dict[str, str], *known_sources: dict[str, str]) -> list[str]:
    final, names = graph(final_sources)
    original = graph(originals)[0]
    return [f"circular import: {describe(chain, names, original)}"
            for chain in added_cycles(final, original, *(graph(s)[0] for s in known_sources))]


def original_sources(game: Path) -> dict[str, str]:
    return {p.relative_to(game).as_posix(): p.read_text(encoding="utf-8", errors="replace") for p in (game / SCRIPT_DIR).rglob("*.as")}


def prepared_sources(prepared: Path) -> dict[str, str]:
    """Every script of a prepared folder, as the engine reads it there."""
    return {rel: patcher.decode_script((prepared / rel).read_bytes())[0]
            for rel in (p.relative_to(prepared).as_posix() for p in (prepared / SCRIPT_DIR).rglob("*.as"))}


def repository_sources(game: Path) -> dict[str, str]:
    """The scripts the next build prepares from this working tree."""
    return api_check.final_sources(game, api_check.own_module_sources())[0]


def revision_sources(game: Path, originals: dict[str, str], tree: Path) -> dict[str, str]:
    """The scripts an exported revision prepared: its patches over the originals and its own modules."""
    mod = tree / "mod"
    sources = dict(originals)
    for entry in read_json(mod / "manifest.json")["patches"]:
        data = (game / entry["path"]).read_bytes()
        entry = patcher.for_original(entry, sha256_bytes(data))
        original, _ = patcher.decode_script(data)
        sources[entry["path"]] = patcher.apply(original, (mod / entry["patch"]).read_text(encoding="utf-8"))
    for path in sorted((mod / "Script" / "ItTakesOne").glob("*.as")):
        sources[f"{SCRIPT_DIR}/ItTakesOne/{path.name}"] = path.read_text(encoding="utf-8")
    template = mod / "templates" / "ItoBuildConfig.as.in"
    if template.is_file():
        sources[f"{SCRIPT_DIR}/ItTakesOne/ItoBuildConfig.as"] = re.sub(r"\{\{\w+\}\}", "0", template.read_text(encoding="utf-8"))
    return sources


def known_good_sources(game: Path, originals: dict[str, str], revision: str) -> dict[str, str]:
    base = Path(tempfile.gettempdir()).resolve()
    if overlaps(base, ROOT) or base == Path(base.anchor) or has_reparse_point(base):
        raise as_compile.StageError(f"unsafe temp folder: {base}")
    scratch = Path(tempfile.mkdtemp(prefix="ito_importgraph_", dir=base)).resolve()
    try:
        return revision_sources(game, originals, as_compile.export_revision(revision, scratch))
    finally:
        safe_rmtree(scratch, base)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path, required=True)
    parser.add_argument("--prepared", type=Path, help="check every script of this prepared folder instead of the working tree")
    parser.add_argument("--baseline", default=as_compile.KNOWN_GOOD_REVISION, help="revision that compiled; read only when a cycle is found, and its cycles are accepted")
    parser.add_argument("--no-baseline", action="store_true", help="compare with the game's own scripts only")
    args = parser.parse_args(argv)
    originals = original_sources(args.game)
    final = prepared_sources(args.prepared) if args.prepared else repository_sources(args.game)
    found = problems(final, originals)
    if found and not args.no_baseline:
        try:
            found = problems(final, originals, known_good_sources(args.game, originals, args.baseline))
        except (as_compile.StageError, OSError, ValueError) as error:
            print(f"baseline {args.baseline} unavailable ({error}); compared with the game's own scripts only")
    for problem in found:
        print(f"problem: {problem}")
    print(f"import graph: {len(final)} scripts, " + ("no cycle added" if not found else f"{len(found)} cycle chain(s) added"))
    return 0 if not found else 1


if __name__ == "__main__":
    sys.exit(main())
