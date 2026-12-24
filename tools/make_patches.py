#!/usr/bin/env python3
"""Developer tool: regenerate mod/patches and mod/manifest.json from an edited work tree, or with --variant add the form a
patch takes on another game version whose original differs.

The work tree mirrors Nuts/Script with LF endings; originals are only read from the game.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import patcher  # noqa: E402
from common import MOD_VERSION, ROOT, read_json, sha256_bytes, write_json  # noqa: E402
from install_profile import EXIT_INCOMPATIBLE, SCRIPT_DIR, detect  # noqa: E402

MOD = ROOT / "mod"


def patch_entry(rel: str, original_bytes: bytes, edited: Path, folder: str) -> dict | None:
    """Writes the patch of one script and describes it; None when the script was not edited."""
    original, newline = patcher.decode_script(original_bytes)
    patched = edited.read_text(encoding="utf-8").replace("\r\n", "\n")
    if patched == original:
        return None
    diff = patcher.make_diff(original, patched, rel)
    if patcher.apply(original, diff) != patched:
        raise SystemExit(f"round trip failed for {rel}")
    patch_path = MOD / folder / (rel + ".diff")
    patch_path.parent.mkdir(parents=True, exist_ok=True)
    patch_path.write_bytes(diff.encode("utf-8"))
    return {"patch": f"{folder}/{rel}.diff", "newline": "crlf" if newline == "\r\n" else "lf",
            "original_sha256": sha256_bytes(original_bytes), "patched_sha256": sha256_bytes(patcher.encode_script(patched, newline))}


def add_variants(game: Path, work: Path, name: str) -> dict:
    """The manifest with a form of each edited patch for this game's original, shared with every version that has the same one."""
    manifest = read_json(MOD / "manifest.json")
    entries = {entry["path"]: entry for entry in manifest["patches"]}
    for edited in sorted(work.rglob("*.as")):
        rel = edited.relative_to(work).as_posix()
        entry = entries.get(f"{SCRIPT_DIR}/{rel}")
        if entry is None:
            raise SystemExit(f"{rel} is not patched in the main version")
        original = (game / SCRIPT_DIR / rel).read_bytes()
        if patcher.for_original(entry, sha256_bytes(original))["original_sha256"] == sha256_bytes(original):
            continue
        entry.setdefault("variants", []).append(patch_entry(rel, original, edited, f"variants/{name}"))
    return manifest


def build(game: Path, work: Path) -> dict:
    report = detect(game)
    if report["status"] != "ok":
        raise SystemExit(f"game install is not a supported profile: {report['problems']}")
    entries = []
    current = read_json(MOD / "manifest.json")
    variants = {entry["path"]: entry["variants"] for entry in current["patches"] if "variants" in entry}
    for edited in sorted(work.rglob("*.as"), key=lambda p: p.relative_to(work).as_posix()):
        rel = edited.relative_to(work).as_posix()
        original_bytes = (game / SCRIPT_DIR / rel).read_bytes()
        entry = patch_entry(rel, original_bytes, edited, "patches")
        if entry is not None:
            path = f"{SCRIPT_DIR}/{rel}"
            entries.append({"path": path, **entry, **({"variants": variants[path]} if path in variants else {})})
    return {**current, "schema": 1, "mod_version": MOD_VERSION, "profile": report["profile"], "patches": entries}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--variant", metavar="NAME", help="add forms for this game's originals under mod/variants/NAME")
    args = parser.parse_args(argv)
    try:
        manifest = add_variants(args.game, args.work, args.variant) if args.variant else build(args.game, args.work)
    except SystemExit as error:
        print(f"error: {error}")
        return EXIT_INCOMPATIBLE
    write_json(MOD / "manifest.json", manifest)
    for entry in manifest["patches"]:
        print(f"patch {entry['path']}")
    print(f"{len(manifest['patches'])} patches written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
