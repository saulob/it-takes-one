#!/usr/bin/env python3
"""Incremental update of the prepared It Takes One folder.

Compares what the prepared folder should contain (the game install, the mod scripts, the rendered
config and the manifest patches) with the last successful preparation recorded in its marker, and
changes only the files that differ. Every change is staged first; replaced or removed files are
moved to a backup and put back when the update fails or is interrupted.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import patcher  # noqa: E402
import prepare_game as pg  # noqa: E402
import progress  # noqa: E402
from common import (MOD_VERSION, assert_safe_target, copy_file, is_link, remove_own_tree, sha256_bytes, sha256_of, unlink_own,  # noqa: E402
                    write_json)
from install_profile import EXIT_INCOMPATIBLE, EXIT_OK, PRECOMPILED, SCRIPT_DIR, detect, steam_buildid  # noqa: E402

JOURNAL = "journal.json"
LARGE_FILE = 8 * 1024 * 1024


def update_dir(out: Path) -> Path:
    return out.parent / f".{out.name}.update"


def scan(root: Path) -> dict[str, list[int]]:
    """Size and mtime of every file the prepared folder mirrors; no content is read."""
    prefix_length = len(str(root)) + 1
    found: dict[str, list[int]] = {}
    progress.current.stage("Scanning game files")
    stack = [str(root)]
    while stack:
        with os.scandir(stack.pop()) as entries:
            for entry in entries:
                folder = entry.is_dir(follow_symlinks=False)
                if entry.is_symlink() or folder and is_link(entry.path):
                    raise pg.PrepareError(f"unexpected link in the game install: {entry.path}")
                if folder:
                    stack.append(entry.path)
                    continue
                rel = entry.path[prefix_length:].replace("\\", "/")
                if pg.is_excluded(rel):
                    continue
                stat = entry.stat()
                found[rel] = [stat.st_size, stat.st_mtime_ns]
                progress.current.tick()
    progress.current.end()
    return found


def desired_state(game: Path, game_now: dict, manifest: dict, scripts: dict, config: str, link: bool) -> dict[str, dict]:
    desired: dict[str, dict] = {}
    for rel, stat in game_now.items():
        desired[rel] = {"mode": "link" if link and pg.is_link_candidate(rel) else "copy", "src": stat}
    for entry in manifest["patches"]:
        if entry["path"] not in game_now:
            raise pg.PrepareError(f"patched file is missing from the game install: {entry['path']}", EXIT_INCOMPATIBLE)
        desired[entry["path"]] = {"mode": "patched", "src": game_now[entry["path"]], "sha256": entry["patched_sha256"], "entry": entry}
    for rel, text in {**scripts, pg.CONFIG_SCRIPT: config}.items():
        data = patcher.encode_script(text, "\r\n")
        desired[rel] = {"mode": "added", "data": data, "sha256": sha256_bytes(data)}
    for rel, data in pg.generated_files(game).items():
        desired[rel] = {"mode": "added", "data": data, "sha256": sha256_bytes(data)}
    appid = game / "steam_appid.txt"
    appid_target = f"{pg.EXE_DIR}/steam_appid.txt"
    if appid.is_file() and appid_target not in desired:
        data = appid.read_bytes()
        desired[appid_target] = {"mode": "added", "data": data, "sha256": sha256_bytes(data)}
    return desired


def prepared_matches(game: Path, out: Path, rel: str, record: dict) -> tuple[bool, bool]:
    """(matches, hashed): whether the prepared file still is what the marker recorded."""
    path = out / rel
    try:
        stat = os.stat(path)
    except OSError:
        return False, False
    if record["mode"] == "link":
        try:
            return os.path.samefile(game / rel, path), False
        except OSError:
            return False, False
    if [stat.st_size, stat.st_mtime_ns] == record.get("stat"):
        return True, False
    if stat.st_size != record["size"] or sha256_of(path) != record["sha256"]:
        return False, True
    record["stat"] = [stat.st_size, stat.st_mtime_ns]
    return True, True


def produce_patched(game: Path, desired: dict, rel: str) -> bytes:
    return pg.apply_recorded((game / rel).read_bytes(), desired["entry"])


def undo(out: Path, log=print) -> bool:
    """Puts back what an interrupted or failed update moved away. True when something was undone."""
    work = update_dir(out)
    journal_path = work / JOURNAL
    if not journal_path.is_file():
        return False
    journal = json.loads(journal_path.read_text(encoding="utf-8"))
    for item in journal["entries"]:
        target = out / item["rel"]
        backup = work / "backup" / item["rel"]
        if backup.exists():
            if target.exists():
                unlink_own(target)
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(backup, target)
        elif not item["had_old"] and target.exists():
            unlink_own(target)
    marker = work / "marker.json"
    if marker.is_file():
        pg.write_marker(out, json.loads(marker.read_text(encoding="utf-8")))
    log("==> Restored the previous prepared files after an interrupted update")
    return True


def discard(work: Path, out: Path) -> None:
    work = assert_safe_target(work, protected=[], label="update folder")
    if work.name != update_dir(out).name or not work.is_dir():
        raise pg.PrepareError(f"refusing to remove {work}")
    remove_own_tree(work, JOURNAL)


def check_targets(out: Path, plan: list[dict]) -> None:
    """Refuses the plan before anything moves: a folder replaced by a link or junction may lead into the game install."""
    plain: set[Path] = {out}
    for op in plan:
        target = out / op["rel"]
        if ".." in Path(op["rel"]).parts or out not in target.parents:
            raise pg.PrepareError(f"unexpected path in the prepared folder: {op['rel']}")
        for folder in target.parents:
            if folder in plain:
                break
            if is_link(folder):
                raise pg.PrepareError(f"{folder} is a link or junction; nothing was changed. Remove the link itself, then run this again")
            plain.add(folder)
        if target.is_dir():
            raise pg.PrepareError(f"{target} is a folder where a file belongs; nothing was changed")


def apply_plan(game: Path, out: Path, plan: list[dict], marker: dict, fault) -> None:
    check_targets(out, plan)
    work = update_dir(out)
    (work / "new").mkdir(parents=True)
    size = sum(op["record"]["src"][0] for op in plan if op["action"] == "put" and op["kind"] == "copy")
    progress.current.stage("Staging changed files", sum(op["action"] == "put" for op in plan), size)
    for op in plan:
        if op["action"] != "put":
            continue
        staged = work / "new" / op["rel"]
        staged.parent.mkdir(parents=True, exist_ok=True)
        if op["kind"] == "link":
            progress.current.tick()
            continue
        digest = None
        if "data" in op:
            staged.write_bytes(op["data"])
        elif (game / op["rel"]).stat().st_size >= LARGE_FILE:
            digest = copy_file(game / op["rel"], staged, progress.current.data)
        else:
            shutil.copy2(game / op["rel"], staged)
        stat = staged.stat()
        op["record"].update(size=stat.st_size, stat=[stat.st_size, stat.st_mtime_ns], sha256=digest or sha256_of(staged))
        progress.current.tick()
    (work / "marker.json").write_text(json.dumps(marker), encoding="utf-8")
    entries = [{"rel": op["rel"], "had_old": (out / op["rel"]).exists()} for op in plan]
    # Whole or absent: a truncated journal would stop every later update before anything had been moved.
    write_json(work / JOURNAL, {"entries": entries})
    pg.write_marker(out, {**marker, "state": "updating"})
    progress.current.stage("Applying incremental update", len(plan))
    for op in plan:
        target = out / op["rel"]
        if target.exists():
            backup = work / "backup" / op["rel"]
            backup.parent.mkdir(parents=True, exist_ok=True)
            os.replace(target, backup)
        if op["action"] == "put":
            target.parent.mkdir(parents=True, exist_ok=True)
            if op["kind"] == "link":
                pg.link_file(game / op["rel"], target)
            else:
                os.replace(work / "new" / op["rel"], target)
        progress.current.tick()
        if fault is not None:
            fault(op)
    progress.current.end()


def game_unchanged(game: Path, marker: dict, game_now: dict) -> bool:
    """The game still has the build, files, sizes and times the prepared folder was made from."""
    known = {rel: record["src"] for rel, record in marker["files"].items() if "src" in record}
    return steam_buildid(game) == marker.get("steam_buildid") and \
        {rel: stat for rel, stat in game_now.items() if rel in known} == known and \
        all(rel in marker["files"] for rel in game_now)


def update(game: Path, out: Path, settings: dict, link: bool = True, log=print, fault=None) -> dict:
    """Brings the prepared folder up to date and returns what was done."""
    game = Path(game).resolve()
    out = assert_safe_target(out, protected=[game], label="prepared folder")
    result = {"mode": "incremental", "added": 0, "updated": 0, "restored": 0, "removed": 0, "reused": 0, "copied": 0, "hashed": 0}

    undo(out, log)
    if update_dir(out).exists():
        discard(update_dir(out), out)

    log("==> Checking game installation")
    marker = pg.read_marker(out)
    if out.exists() and marker is None:
        raise pg.PrepareError(f"{out} exists and was not prepared by {pg.TOOL}; choose an empty or new folder")
    manifest = pg.load_manifest(game)
    full = marker is None or marker.get("state") != "ready" or not marker.get("incremental") or marker.get("link_mode") != link \
        or marker.get("profile") not in pg.target_profiles(manifest)

    game_now = scan(game)
    if not full:
        if game_unchanged(game, marker, game_now):
            log("    game install: unchanged")
        else:
            log("    game install: changed, verifying it")
            report = detect(game)
            if report["status"] != "ok":
                raise pg.PrepareError(f"unsupported install ({report['status']}): {'; '.join(report['problems'])}", EXIT_INCOMPATIBLE)
            if report["profile"] != marker.get("profile"):
                full = True
            marker["steam_buildid"], marker["fingerprints"] = report["steam_buildid"], report["fingerprints"]
            result["hashed"] += len(report["fingerprints"])
    if full:
        log("==> Preparing the complete game folder" if marker is None else "==> Rebuilding the game folder (incompatible or changed base)")
        pg.prepare(game, out, settings, link=link, log=lambda line: log("    " + line))
        marker = pg.read_marker(out)
        result.update(mode="full", added=len(marker["files"]))
        return result

    scripts = pg.all_scripts(game, out, lambda line: log("    " + line))
    config = pg.render_config(settings, marker["profile"])
    desired = desired_state(game, game_now, manifest, scripts, config, link)
    files = marker["files"]
    plan: list[dict] = []
    changed_scripts: list[str] = []
    changed_patches: list[str] = []

    progress.current.stage("Verifying prepared files", len(desired))
    for rel, want in desired.items():
        progress.current.tick()
        record = files.get(rel)
        reason = None
        if record is None:
            reason = "added"
        elif record["mode"] != want["mode"]:
            reason = "restored" if record["mode"] == "patched" else "updated"
        elif "src" in want and record.get("src") != want["src"]:
            reason = "updated"
        elif "sha256" in want and record.get("sha256") != want["sha256"]:
            reason = "updated"
        else:
            matches, hashed = prepared_matches(game, out, rel, record)
            result["hashed"] += hashed
            if not matches:
                reason = "restored"
        if reason is None:
            result["reused"] += 1
            continue
        result[reason] += 1
        new = {"mode": want["mode"]}
        if "src" in want:
            new["src"] = want["src"]
        op = {"rel": rel, "action": "put", "kind": want["mode"], "record": new}
        if want["mode"] == "patched":
            op["data"] = produce_patched(game, want, rel)
            changed_patches.append(rel)
        elif want["mode"] == "added":
            op["data"] = want["data"]
            if rel.startswith(pg.MOD_SCRIPT_DIR + "/"):
                changed_scripts.append(rel)
        elif want["mode"] == "link":
            new["size"] = want["src"][0]
        else:
            result["copied"] += 1
        if reason == "restored" and record is not None and record["mode"] == "patched":
            changed_patches.append(rel)
        plan.append(op)
    for rel in files:
        if rel not in desired:
            result["removed"] += 1
            plan.append({"rel": rel, "action": "delete"})
            if rel.startswith(pg.MOD_SCRIPT_DIR + "/"):
                changed_scripts.append(rel)

    progress.current.end()
    if not plan:
        log("==> Prepared game is already up to date; nothing to change")
    log(f"==> Mod scripts: {'current' if not changed_scripts else str(len(changed_scripts)) + ' changed'}")
    if changed_scripts:
        log("==> Updating changed scripts")
    if changed_patches:
        log("==> Applying changed patches")

    if plan:
        try:
            apply_plan(game, out, plan, marker, fault)
        except BaseException:
            undo(out, log)
            if update_dir(out).exists():
                discard(update_dir(out), out)
            raise
        for op in plan:
            if op["action"] == "delete":
                del files[op["rel"]]
            else:
                files[op["rel"]] = op["record"]
        marker["settings"] = settings
        marker["mod_version"] = MOD_VERSION
        marker["fingerprint"] = pg.fingerprint(manifest, scripts, config, link)
        marker["prepared_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        marker["state"] = "ready"
        pg.write_marker(out, marker)
        (update_dir(out) / JOURNAL).unlink()  # the update is done: an interruption from here on undoes nothing
        discard(update_dir(out), out)
        for name in PRECOMPILED:
            stale = out / SCRIPT_DIR / name
            if stale.is_file():
                unlink_own(stale)
    elif result["hashed"]:
        pg.write_marker(out, marker)

    changed = result["added"] + result["updated"] + result["restored"] + result["removed"]
    if changed:
        log(f"==> Prepared game: updated ({result['added']} added, {result['updated']} updated, {result['restored']} restored, "
            f"{result['removed']} removed, {result['reused']} reused)")
    else:
        log(f"==> Prepared game: current ({result['reused']} files reused)")
    return result


def quick_verify(game: Path, out: Path) -> list[str]:
    """Stat-based check that the prepared folder is ready and matches the game it was made from."""
    marker = pg.read_marker(out)
    if marker is None or marker.get("state") != "ready":
        return [f"{out} is not a prepared {pg.TOOL} folder"]
    problems = []
    if update_dir(out).exists():
        problems.append("an interrupted update left files behind; run build.ps1 -Prepare")
    progress.current.stage("Final verification", len(marker["files"]))
    for rel, record in marker["files"].items():
        progress.current.tick()
        path = out / rel
        try:
            stat = os.stat(path)
        except OSError:
            problems.append(f"missing {rel}")
            continue
        if record["mode"] == "link":
            if not (game / rel).is_file() or not os.path.samefile(game / rel, path):
                problems.append(f"link no longer points at the game file: {rel}")
        elif [stat.st_size, stat.st_mtime_ns] != record.get("stat"):
            problems.append(f"changed {rel}")
    for name in PRECOMPILED:
        if (out / SCRIPT_DIR / name).exists():
            problems.append(f"precompiled cache present: {SCRIPT_DIR}/{name}")
    progress.current.end()
    known = {rel: record["src"] for rel, record in marker["files"].items() if "src" in record}
    now = scan(Path(game))
    if {rel: stat for rel, stat in now.items() if rel in known} != known or [rel for rel in now if rel not in marker["files"]]:
        problems.append("the game install changed since the last preparation")
    return problems
