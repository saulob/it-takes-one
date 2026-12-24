#!/usr/bin/env python3
"""Prepare, verify, roll back or remove the It Takes One game folder.

The Steam install is only read. The prepared folder is a separate tree: the large read-only
files (paks and the executable) are hard links when on the same volume, everything else is a
copy, the AngelScript files are patched there and the precompiled script cache is left out so
the game compiles the scripts from source.

Exit codes: 0 ok, 1 failure, 2 usage, 3 the mod does not fit this version.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mechanism_catalog  # noqa: E402
import patcher  # noqa: E402
import progress  # noqa: E402
import title_screen  # noqa: E402
import ue_assets  # noqa: E402
from common import (MOD_VERSION, ROOT, assert_safe_target, copy_file, is_link, is_read_only, load_profiles,  # noqa: E402
                    read_json, remove_own_tree, sha256_bytes, sha256_of, unlink_own)
from install_profile import EXE, EXIT_FAIL, EXIT_INCOMPATIBLE, EXIT_OK, EXIT_USAGE, PRECOMPILED, SCRIPT_DIR, detect  # noqa: E402

TOOL = "it-takes-one"
MARKER = ".ito_view.json"
MOD = Path(os.environ.get("ITO_MOD") or ROOT / "mod")
MOD_SCRIPT_DIR = f"{SCRIPT_DIR}/ItTakesOne"
CONFIG_SCRIPT = f"{MOD_SCRIPT_DIR}/ItoBuildConfig.as"
CATALOG_SCRIPT = f"{SCRIPT_DIR}/{mechanism_catalog.MODULE}"
EXE_DIR = "Nuts/Binaries/Win64"
# The number puts the pak before the game's own patch paks (`_0_P`), which outrank a plain `_P` one.
INPUT_PAK = "Nuts/Content/Paks/ItTakesOne_100_P.pak"
SCRIPTS_PAK = "Nuts/Content/Paks/ItTakesOne_Scripts_100_P.pak"
# Written by earlier versions of the mod, in installations and prepared folders.
LEGACY_PAK = "Nuts/Content/Paks/ItTakesOne_P.pak"
MOD_PAKS = (INPUT_PAK, LEGACY_PAK)
INPUT_CONFIG = "Nuts/Config/Windows/WindowsInput.ini"
CHARACTERS = {"none": 0, "may": 1, "cody": 2}


class PrepareError(Exception):
    def __init__(self, message: str, code: int = EXIT_FAIL):
        super().__init__(message)
        self.code = code


def is_link_candidate(rel: str) -> bool:
    return rel == EXE or (rel.startswith("Nuts/Content/Paks/") and rel.endswith(".pak"))


def is_excluded(rel: str) -> bool:
    return rel.startswith(SCRIPT_DIR + "/") and rel.count("/") == 2 and rel.rsplit("/", 1)[1] in PRECOMPILED


def load_manifest(game: Path | None = None) -> dict:
    """The mod's manifest; with `game`, each patch in the form made for the original that folder has."""
    manifest = read_json(MOD / "manifest.json")
    if game is not None:
        manifest["patches"] = [patcher.for_original(entry, sha256_of(game / entry["path"]))
                               if entry.get("variants") and (game / entry["path"]).is_file() else entry for entry in manifest["patches"]]
    return manifest


def target_profiles(manifest: dict) -> list[str]:
    """The game versions the manifest has every patch for."""
    return [manifest["profile"], *manifest.get("profiles", [])]


def render_config(settings: dict, profile: str, version: str = MOD_VERSION) -> str:
    text = (MOD / "templates" / "ItoBuildConfig.as.in").read_text(encoding="utf-8").replace("\r\n", "\n")
    settings = {**load_profiles()["defaults"]["settings"], **settings}
    values = {
        "SOLO": settings["solo"], "SCOPE": settings["scope"], "PREFERRED": settings["preferred_character"],
        "FOLLOW": settings["companion_follow"], "CUTSCENE_SKIP": settings["cutscene_skip"],
        "VERBOSE": settings["verbose"], "INFINITE_JUMP": settings["infinite_jump"], "JUMP_HEIGHT": settings["jump_height"],
        "AIR_DASH": settings["air_dash"], "MOVE_SPEED": settings["move_speed"],
        "INFINITE_HEALTH": settings["infinite_health"], "DAMAGE_MULTIPLIER": settings["damage_multiplier"],
        "DEBUG_HUD": settings["debug_hud"],
        "MOD_VERSION": version, "PROFILE": profile,
    }
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", str(value))
    if "{{" in text:
        raise PrepareError("unfilled placeholder in ItoBuildConfig.as.in")
    return text


def mod_scripts() -> dict[str, str]:
    files = {}
    for path in sorted((MOD / "Script" / "ItTakesOne").glob("*.as")):
        files[f"{MOD_SCRIPT_DIR}/{path.name}"] = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    return files


def generated_files(game: Path | None = None) -> dict[str, bytes]:
    """Binary files only the prepared install has: the mod's input mappings, in the platform layer of the engine's config
    hierarchy, packed like the game's own config so the engine reads them before any player exists, and with `game` the title
    screen's textures, which are made from its own."""
    config = (MOD / "input" / "WindowsInput.ini").read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    try:
        textures = title_screen.textures(game, MOD, load_manifest()) if game is not None else {}
    except title_screen.TextureError as error:
        raise PrepareError(f"title screen: {error}", EXIT_INCOMPATIBLE)
    return {INPUT_PAK: ue_assets.write_pak({INPUT_CONFIG: config, **textures}, seed=zlib.crc32(Path(INPUT_PAK).name.encode()))}


def catalog_cache(out: Path) -> Path:
    return out.parent / f".{out.name}.mechanisms.json"


def all_scripts(game: Path, out: Path, log=print) -> dict[str, str]:
    """The mod's scripts plus the mechanism catalog generated from this install's cooked levels; `out` is already validated."""
    progress.current.stage("Reading cooperative mechanisms from the game assets")
    out.parent.mkdir(parents=True, exist_ok=True)
    catalog = mechanism_catalog.cached_module(game, catalog_cache(out), log=log, tick=progress.current.tick)
    return {**mod_scripts(), CATALOG_SCRIPT: catalog}


def fingerprint(manifest: dict, scripts: dict[str, str], config: str, link: bool) -> str:
    digest = hashlib.sha256()
    digest.update(json.dumps(manifest, sort_keys=True).encode())
    for rel, text in sorted(scripts.items()):
        digest.update(f"{rel}\0{sha256_bytes(text.encode())}\n".encode())
    for path in sorted((MOD / "patches").rglob("*.diff")):
        digest.update(sha256_of(path).encode())
    for rel, data in sorted(generated_files().items()):
        digest.update(f"{rel}\0{sha256_bytes(data)}\n".encode())
    digest.update(config.encode())
    digest.update(b"link" if link else b"copy")
    return digest.hexdigest()


def read_marker(folder: Path) -> dict | None:
    marker = folder / MARKER
    if not marker.is_file():
        return None
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if data.get("tool") == TOOL else None


def write_marker(folder: Path, data: dict) -> None:
    temporary = folder / (MARKER + ".tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    temporary.replace(folder / MARKER)


def remove_owned_tree(folder: Path, protected: list[Path]) -> None:
    """Delete a folder only if it carries this tool's marker and contains no links or junctions."""
    folder = assert_safe_target(folder, protected=protected, label="remove")
    if not folder.is_dir():
        return
    if read_marker(folder) is None:
        raise PrepareError(f"refusing to remove {folder}: it is not a folder prepared by {TOOL}")
    remove_own_tree(folder, MARKER)


def apply_recorded(data: bytes, entry: dict) -> bytes:
    """The patched script, byte for byte the one recorded for this original."""
    if sha256_bytes(data) != entry["original_sha256"]:
        raise PrepareError(f"original differs from the manifest: {entry['path']}", EXIT_INCOMPATIBLE)
    text, newline = patcher.decode_script(data)
    try:
        patched = patcher.encode_script(patcher.apply(text, (MOD / entry["patch"]).read_text(encoding="utf-8")), newline)
    except patcher.PatchError as error:
        raise PrepareError(f"{entry['path']}: {error}", EXIT_INCOMPATIBLE)
    if sha256_bytes(patched) != entry["patched_sha256"]:
        raise PrepareError(f"patched result differs from the manifest: {entry['path']}")
    return patched


def patch_original(data: bytes, entry: dict) -> tuple[bytes, str]:
    """(patched script, how): "recorded" for the form made from this original, else "adapted <patch>". An original nobody recorded is
    patched by the context of each hunk, and refused when that leaves no result or more than one."""
    form = patcher.for_original(entry, sha256_bytes(data))
    if form["original_sha256"] == sha256_bytes(data):
        return apply_recorded(data, form), "recorded" if form["patch"] == entry["patch"] else f"recorded {form['patch']}"
    results: dict[bytes, str] = {}
    refused = []
    try:
        text, newline = patcher.decode_script(data)
    except (patcher.PatchError, UnicodeError) as error:
        raise PrepareError(f"{entry['path']}: {error}", EXIT_INCOMPATIBLE)
    for form in [entry, *entry.get("variants", ())]:
        try:
            patched, moved = patcher.relocate(text, (MOD / form["patch"]).read_text(encoding="utf-8"))
            results.setdefault(patcher.encode_script(patched, newline), f"adapted {form['patch']}, {moved} hunk(s) moved")
        except patcher.PatchError as error:
            refused.append(f"{form['patch']}: {error}")
    if len(results) != 1:
        raise PrepareError(f"{entry['path']}: " + ("several forms of the patch fit" if results else "; ".join(refused)), EXIT_INCOMPATIBLE)
    return next(iter(results.items()))


def patch_all(game: Path, manifest: dict, kept: dict[str, tuple[bytes, str]] | None = None) -> tuple[dict[str, bytes], dict]:
    """(patched scripts by path, what each one needed). A script that cannot be patched is listed and never half done. `kept` has the
    ones already made from an original that did not change, with the digest of that original."""
    kept = kept or {}
    report: dict = {"total": len(manifest["patches"]), "applied": 0, "reused": 0, "variants": [], "adapted": [], "failed": [], "sources": {}}
    files: dict[str, bytes] = {}
    left = report["total"] - len(kept)
    if left:
        progress.current.stage("Applying patches", left)
    for entry in manifest["patches"]:
        rel = entry["path"]
        if rel in kept:
            files[rel], source = kept[rel]
            report["sources"][rel] = source
            form = patcher.for_original(entry, source)
            how = "recorded" if form["patch"] == entry["patch"] else f"recorded {form['patch']}"
            report["reused"] += 1
        else:
            try:
                if not (game / rel).is_file():
                    raise PrepareError(f"{rel}: the original script is missing", EXIT_INCOMPATIBLE)
                data = (game / rel).read_bytes()
                source = report["sources"][rel] = sha256_bytes(data)
                files[rel], how = patch_original(data, entry)
            except PrepareError as error:
                report["failed"].append(str(error))
                continue
            finally:
                progress.current.tick()
        report["applied"] += 1
        if how != "recorded":
            report["adapted" if how.startswith("adapted") else "variants"].append(f"{rel}: {how}")
    progress.current.end()
    originals = "".join(f"{rel}\0{source}\n" for rel, source in report["sources"].items())
    return files, {**report, "originals": sha256_bytes(originals.encode())}


def link_file(source: Path, target: Path) -> None:
    """The read-only flag is shared by every hard link, so removing the link later would need a change to the game's file."""
    if is_read_only(source):
        raise PrepareError(f"{source} is read-only and is not hard linked; use --copy-all, or clear the flag on it yourself")
    try:
        os.link(source, target)
    except OSError as error:
        raise PrepareError(f"cannot hard link {source} (the prepared folder must be on the game's volume, or use --copy-all): {error}")


def place_file(source: Path, target: Path, link: bool) -> tuple[str, str | None]:
    """(mode, SHA-256 of a copy)."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if link:
        link_file(source, target)
        return "link", None
    return "copy", copy_file(source, target, progress.current.data)


def write_new(target: Path, data: bytes) -> None:
    """The mod's own or patched file. What stands at that name may be a hard link of the game's file: it is unlinked, never
    written through, so the game folder keeps its bytes."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        unlink_own(target)
    target.write_bytes(data)


def game_files(game: Path) -> list[tuple[Path, str]]:
    found = []
    for current, dirs, names in os.walk(game):
        dirs.sort()
        for name in dirs:
            if is_link(Path(current) / name):
                raise PrepareError(f"unexpected link in the game install: {Path(current) / name}")
        for name in sorted(names):
            source = Path(current) / name
            rel = source.relative_to(game).as_posix()
            if not is_excluded(rel):
                found.append((source, rel))
    return found


def build_tree(game: Path, staging: Path, manifest: dict, scripts: dict[str, str], config: str, link: bool) -> dict:
    files: dict[str, dict] = {}
    sources = game_files(game)
    digests: dict[str, str] = {}
    size = sum(source.stat().st_size for source, rel in sources if not (link and is_link_candidate(rel)))
    progress.current.stage("Copying files and creating hardlinks" if link else "Copying game files", len(sources), size)
    for source, rel in sources:
        if source.is_symlink():
            raise PrepareError(f"unexpected link in the game install: {rel}")
        mode, digest = place_file(source, staging / rel, link and is_link_candidate(rel))
        if digest is not None:
            digests[rel] = digest
        source_stat = source.stat()
        files[rel] = {"mode": mode, "src": [source_stat.st_size, source_stat.st_mtime_ns]}
        progress.current.tick()

    progress.current.stage("Applying patches", len(manifest["patches"]))
    for entry in manifest["patches"]:
        target = staging / entry["path"]
        write_new(target, apply_recorded(target.read_bytes(), entry))
        files[entry["path"]]["mode"] = "patched"
        progress.current.tick()

    added = {**scripts, CONFIG_SCRIPT: config}
    progress.current.stage("Adding mod files", len(added))
    for rel, text in added.items():
        write_new(staging / rel, patcher.encode_script(text, "\r\n"))
        files[rel] = {"mode": "added"}
        progress.current.tick()
    for rel, data in generated_files(game).items():
        write_new(staging / rel, data)
        files[rel] = {"mode": "added"}

    # Started outside Steam, the Steam API reads the app id from the working directory.
    appid_target = f"{EXE_DIR}/steam_appid.txt"
    if (game / "steam_appid.txt").is_file() and appid_target not in files:
        shutil.copy2(game / "steam_appid.txt", staging / appid_target)
        files[appid_target] = {"mode": "added"}

    progress.current.stage("Recording checksums", len(files))
    for rel, record in files.items():
        path = staging / rel
        stat = path.stat()
        record["size"] = stat.st_size
        if record["mode"] != "link":
            record["stat"] = [stat.st_size, stat.st_mtime_ns]
            record["sha256"] = digests[rel] if record["mode"] == "copy" else sha256_of(path)
        progress.current.tick()
    progress.current.end()
    return files


def verify(game: Path, out: Path) -> list[str]:
    marker = read_marker(out)
    if marker is None or marker.get("state") != "ready":
        return [f"{out} is not a prepared {TOOL} folder"]
    problems = []
    for rel, record in marker["files"].items():
        path = out / rel
        if not path.is_file():
            problems.append(f"missing {rel}")
            continue
        if record["mode"] == "link":
            source = game / rel
            if not source.is_file() or not os.path.samefile(source, path):
                problems.append(f"link no longer points at the game file: {rel}")
        elif path.stat().st_size != record["size"] or sha256_of(path) != record["sha256"]:
            problems.append(f"changed {rel}")
    for name in PRECOMPILED:
        if (out / SCRIPT_DIR / name).exists():
            problems.append(f"precompiled cache present: {SCRIPT_DIR}/{name}")
    manifest = load_manifest(game)
    for entry in manifest["patches"]:
        original = game / entry["path"]
        if not original.is_file() or sha256_of(original) != entry["original_sha256"]:
            problems.append(f"game original changed since preparation: {entry['path']}")
    return problems


def prepare(game: Path, out: Path, settings: dict, link: bool = True, log=print) -> int:
    game = Path(game).resolve()
    report = detect(game)
    if report["status"] != "ok":
        raise PrepareError(f"unsupported install ({report['status']}): {'; '.join(report['problems'])}", EXIT_INCOMPATIBLE)
    out = assert_safe_target(out, protected=[game], label="prepared folder")
    manifest = load_manifest(game)
    if report["profile"] not in target_profiles(manifest):
        raise PrepareError(f"patches target {manifest['profile']}, install is {report['profile']}", EXIT_INCOMPATIBLE)

    scripts = all_scripts(game, out, log)
    config = render_config(settings, report["profile"])
    wanted = fingerprint(manifest, scripts, config, link)

    if out.exists():
        current = read_marker(out)
        if current is None:
            raise PrepareError(f"{out} exists and was not prepared by {TOOL}; choose an empty or new folder")
        if current.get("fingerprint") == wanted and current.get("profile") == report["profile"] and not verify(game, out):
            log(f"up to date: {out}")
            return EXIT_OK

    staging = out.parent / f".{out.name}.staging"
    previous = out.parent / f"{out.name}.previous"
    protected = [game]
    if staging.is_dir() and not any(staging.iterdir()):
        staging.rmdir()
    if staging.exists():
        remove_owned_tree(staging, protected)
    staging.mkdir(parents=True)
    write_marker(staging, {"tool": TOOL, "state": "staging"})
    try:
        log(f"building {staging}")
        files = build_tree(game, staging, manifest, scripts, config, link)
        write_marker(staging, {
            "tool": TOOL, "state": "ready", "incremental": 1, "mod_version": MOD_VERSION, "profile": report["profile"],
            "game": str(game), "steam_buildid": report["steam_buildid"],
            "fingerprints": report["fingerprints"], "settings": settings, "link_mode": link,
            "fingerprint": wanted, "prepared_at": time.strftime("%Y-%m-%d %H:%M:%S"), "files": files,
        })
    except BaseException:
        remove_owned_tree(staging, protected)
        raise

    if out.exists():
        if previous.exists():
            remove_owned_tree(previous, protected)
        out.rename(previous)
    try:
        staging.rename(out)
    except OSError:
        if previous.exists() and not out.exists():
            previous.rename(out)
        raise
    counts: dict[str, int] = {}
    for record in files.values():
        counts[record["mode"]] = counts.get(record["mode"], 0) + 1
    log(f"prepared {out}: " + ", ".join(f"{count} {mode}" for mode, count in sorted(counts.items())))
    return EXIT_OK


def rollback(game: Path, out: Path, log=print) -> int:
    out = assert_safe_target(out, protected=[Path(game).resolve()], label="prepared folder")
    previous = out.parent / f"{out.name}.previous"
    if read_marker(previous) is None:
        raise PrepareError(f"no previous prepared version at {previous}")
    if out.exists() and read_marker(out) is None:
        raise PrepareError(f"{out} was not prepared by {TOOL}")
    swap = out.parent / f".{out.name}.swap"
    if swap.exists():
        raise PrepareError(f"leftover {swap}; inspect it before rolling back")
    if out.exists():
        out.rename(swap)
    try:
        previous.rename(out)
    except OSError:
        if swap.exists() and not out.exists():
            swap.rename(out)
        raise
    if swap.exists():
        swap.rename(previous)
    log(f"rolled back {out}")
    return EXIT_OK


# Values the runtime options accept; mod/Script/ItTakesOne/ItoConfig.as offers the same steps.
RUNTIME_SETTINGS = {"infinite_jump": [0, 1], "jump_height": [1, 2, 3, 4, 5],
                    "air_dash": [1, 2, 3, 4], "move_speed": [100, 150, 200, 300], "infinite_health": [0, 1],
                    "damage_multiplier": [1, 2, 3, 5, 10, 20, 50, 100], "debug_hud": [0, 1]}


def settings_from(args: argparse.Namespace) -> dict:
    settings = dict(load_profiles()["defaults"]["settings"])
    if args.solo is not None:
        settings["solo"] = args.solo
    if args.scope is not None:
        settings["scope"] = args.scope
    if args.character is not None:
        settings["preferred_character"] = CHARACTERS[args.character]
    if args.follow is not None:
        settings["companion_follow"] = args.follow
    if args.cutscene_skip is not None:
        settings["cutscene_skip"] = args.cutscene_skip
    if args.verbose is not None:
        settings["verbose"] = args.verbose
    for key in RUNTIME_SETTINGS:
        if getattr(args, key) is not None:
            settings[key] = getattr(args, key)
    return settings


def main(argv: list[str] | None = None) -> int:
    sys.modules.setdefault("prepare_game", sys.modules[__name__])
    import local_folders
    defaults = local_folders.folders()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["detect", "prepare", "update", "verify", "status", "rollback", "remove"])
    parser.add_argument("--game", type=Path, default=Path(defaults["game"]))
    parser.add_argument("--out", type=Path, default=Path(defaults["prepared"]))
    parser.add_argument("--copy-all", action="store_true", help="copy the paks and executable instead of hard linking them")
    parser.add_argument("--solo", type=int, choices=[0, 1, 2])
    parser.add_argument("--scope", type=int, choices=[0, 1])
    parser.add_argument("--character", choices=sorted(CHARACTERS))
    parser.add_argument("--follow", type=int)
    parser.add_argument("--infinite-jump", type=int, choices=[0, 1])
    parser.add_argument("--jump-height", type=int, choices=RUNTIME_SETTINGS["jump_height"])
    parser.add_argument("--air-dash", type=int, choices=RUNTIME_SETTINGS["air_dash"])
    parser.add_argument("--move-speed", type=int, choices=RUNTIME_SETTINGS["move_speed"])
    parser.add_argument("--infinite-health", type=int, choices=[0, 1])
    parser.add_argument("--damage-multiplier", type=int, choices=RUNTIME_SETTINGS["damage_multiplier"])
    parser.add_argument("--debug-hud", type=int, choices=[0, 1])
    parser.add_argument("--cutscene-skip", type=int, choices=[0, 1])
    parser.add_argument("--verbose", type=int, choices=[0, 1])
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--quick", action="store_true", help="verify by size and time instead of hashing every file")
    try:
        args = parser.parse_args(argv)
    except SystemExit as error:
        return EXIT_USAGE if error.code else EXIT_OK

    try:
        if args.command == "detect":
            report = detect(args.game)
            print(json.dumps(report, indent=2) if args.json else f"status: {report['status']} profile: {report['profile']}")
            return EXIT_OK if report["status"] == "ok" else EXIT_INCOMPATIBLE
        if args.command == "prepare":
            return prepare(args.game, args.out, settings_from(args), link=not args.copy_all)
        if args.command == "update":
            import update_game
            summary = update_game.update(args.game, args.out, settings_from(args), link=not args.copy_all)
            print("summary " + json.dumps(summary))
            return EXIT_OK
        if args.command in {"verify", "status"}:
            if args.quick:
                import update_game
                problems = update_game.quick_verify(Path(args.game).resolve(), Path(args.out))
            else:
                problems = verify(Path(args.game).resolve(), Path(args.out))
            marker = read_marker(Path(args.out)) or {}
            if args.json:
                summary = {key: marker.get(key) for key in ("state", "mod_version", "profile", "steam_buildid", "settings", "prepared_at")}
                print(json.dumps({"out": str(args.out), "ok": not problems, "problems": problems, **summary}, indent=2))
            else:
                for problem in problems:
                    print(f"problem: {problem}")
                print("verified" if not problems else f"{len(problems)} problem(s)")
            return EXIT_OK if not problems else EXIT_FAIL
        if args.command == "rollback":
            return rollback(args.game, args.out)
        if args.command == "remove":
            remove_owned_tree(Path(args.out), [Path(args.game).resolve()])
            print(f"removed {args.out}")
            return EXIT_OK
    except (PrepareError, ValueError) as error:
        print(f"error: {error}")
        return getattr(error, "code", EXIT_FAIL)
    return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
