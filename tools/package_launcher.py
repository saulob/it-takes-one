#!/usr/bin/env python3
"""Puts the launcher's folder together: the executable, its updater, app/ (tools, mod, profiles) and runtime/ (Python).

Only those are replaced. user/ and logs/ of an existing folder, with the installed mod and its saves, and the game/ of an
earlier version are never touched, and no file of the original game is ever included.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import overlay  # noqa: E402
import processes  # noqa: E402
from common import MOD_VERSION, ROOT, has_reparse_point, is_within, overlaps, read_json, remove_own_tree, sha256_of  # noqa: E402

EXE = "it_takes_one.exe"
UPDATER = "trg-updater.exe"
MARKER = ".ito_part"
FILES = "files.txt"  # in app/; launcher/updater/install_transaction.cpp reads it
PENDING = "trg-updater.pending"
PLATFORM = "windows-x64"
TOOLS = ("api_model.py", "api_surface.py", "bug_report.py", "common.py", "compile_dialog.py", "crash_report.py", "fast_start.py", "game_discovery.py", "game_launch.py", "game_versions.py", "install_profile.py",
         "launcher_backend.py", "linux_facts.py", "linux_processes.py", "local_folders.py", "mechanism_catalog.py", "overlay.py", "patcher.py", "prepare_game.py", "processes.py", "progress.py", "proton.py", "report_flow.py", "report_history.py", "report_http.py",
         "report_privacy.py", "report_service.py", "script_cache.py", "session.py",
         "start_diagnosis.py", "start_times.py", "start_watch.py",
         "steam_library.py", "title_screen.py", "tls_authorities.py", "ue_assets.py", "ue_kismet.py", "update_game.py")
RUNTIME_NEEDED = ("python.exe", "LICENSE.txt")
PARTS = ("app", "runtime", UPDATER, EXE)
# Windows refuses to rename or delete what another program, a virus scanner or the search indexer for instance, has open.
RETRY_DELAYS = (0.1, 0.2, 0.4, 0.8, 1.5, 3.0, 4.0, 5.0)


class PackageError(Exception):
    pass


def check_output(out: Path) -> Path:
    if not str(out).strip() or not out.is_absolute() or ".." in out.parts:
        raise PackageError(f"the output must be an absolute folder: {out}")
    if has_reparse_point(out):
        raise PackageError(f"the output goes through a link or junction: {out}")
    out = out.resolve()
    if out == Path(out.anchor) or overlaps(out, ROOT) and not is_within(out, ROOT / "build"):
        raise PackageError(f"the output must be a folder of its own, outside the repository or inside its build folder: {out}")
    if any(part.lower() in ("steamapps", ".git", ".claude") for part in out.parts):
        raise PackageError(f"the output cannot be inside a Steam library: {out}")
    if out.is_dir() and any(out.iterdir()) and not any((out / name / MARKER).is_file() for name in ("app", ".app.new", ".app.old")):
        raise PackageError(f"{out} has other files; choose an empty or new folder")
    return out


def player_profiles() -> dict:
    """config/profiles.json without the folders of the development PC."""
    profiles = read_json(ROOT / "config" / "profiles.json")
    profiles["defaults"] = {"settings": profiles["defaults"]["settings"]}
    return profiles


def fill_app(app: Path, licenses: list[tuple[str, Path]]) -> None:
    (app / "tools").mkdir()
    for name in TOOLS:
        shutil.copyfile(ROOT / "tools" / name, app / "tools" / name)
    shutil.copytree(ROOT / "mod", app / "mod", copy_function=shutil.copyfile, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (app / "config").mkdir()
    (app / "config" / "profiles.json").write_text(json.dumps(player_profiles(), indent=2) + "\n", encoding="utf-8", newline="\n")
    shutil.copyfile(ROOT / "config" / "api_surface.json", app / "config" / "api_surface.json")
    (app / "config" / "mod.json").write_text(json.dumps({"digest": overlay.compute_mod_digest()}) + "\n", encoding="utf-8", newline="\n")
    (app / "licenses").mkdir()
    for name, source in licenses:
        shutil.copyfile(source, app / "licenses" / f"{name}.txt")


def file_list(parts: dict[str, Path]) -> str:
    """Every file of the package, so that an update can remove the ones a newer version no longer has."""
    names = {f"app/{FILES}"}
    for name, source in parts.items():
        if source.is_file():
            names.add(name)
            continue
        names.update(f"{name}/{path.relative_to(source).as_posix()}" for path in source.rglob("*") if path.is_file() and path != source / MARKER)
    return "".join(f"{name}\n" for name in sorted(names))


def fill_runtime(runtime: Path, archive: Path) -> None:
    with zipfile.ZipFile(archive) as package:
        for entry in package.infolist():
            target = (runtime / entry.filename).resolve()
            if entry.is_dir() or runtime.resolve() not in target.parents:
                raise PackageError(f"unexpected entry in the Python package: {entry.filename}")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(package.read(entry))
    missing = [name for name in RUNTIME_NEEDED if not (runtime / name).is_file()]
    if missing:
        raise PackageError(f"the Python package has no {', '.join(missing)}")


def retried(action, *arguments):
    for delay in RETRY_DELAYS:
        try:
            return action(*arguments)
        except PermissionError:
            time.sleep(delay)
    return action(*arguments)


def part_paths(out: Path, name: str) -> tuple[Path, Path, Path]:
    return out / name, out / f".{name}.new", out / f".{name}.old"


def discard(path: Path) -> None:
    if path.is_dir():
        retried(remove_own_tree, path, MARKER)
    elif path.exists():
        retried(path.unlink)


def recover(out: Path) -> None:
    """Puts back what a build stopped in the middle of a swap had set aside, and drops its staging."""
    for name in PARTS:
        part, fresh, old = part_paths(out, name)
        if old.exists() and not part.exists():
            retried(old.rename, part)
        discard(fresh)
        discard(old)


def stage(out: Path, name: str, fill) -> None:
    _part, fresh, _old = part_paths(out, name)
    fresh.mkdir()
    (fresh / MARKER).write_text("made by tools/package_launcher.py\n", encoding="utf-8")
    fill(fresh)


def swap(out: Path) -> None:
    """All the parts change or none does."""
    moved: list[tuple[Path, Path]] = []

    def move(source: Path, target: Path) -> None:
        retried(source.rename, target)
        moved.append((source, target))

    try:
        for name in PARTS:
            part, fresh, old = part_paths(out, name)
            if part.exists():
                if part.is_dir() and not (part / MARKER).is_file():
                    raise PackageError(f"{part} was not made by this tool")
                move(part, old)
            move(fresh, part)
    except BaseException:
        for source, target in reversed(moved):
            retried(target.rename, source)
        raise


def package(out: Path, exe: Path, updater: Path, runtime: Path, runtime_sha256: str, licenses: list[tuple[str, Path]], version: str = MOD_VERSION) -> Path:
    out = check_output(out)
    if sha256_of(runtime) != runtime_sha256.lower():
        raise PackageError(f"{runtime} does not have the pinned SHA-256")
    for source in (exe, updater, *[path for _name, path in licenses]):
        if not source.is_file():
            raise PackageError(f"missing {source}")
    running = processes.running_under(out) if out.is_dir() else []
    if running:
        raise PackageError(f"the launcher or the game in {out} is running (PID {', '.join(map(str, running))}); close it first")
    if (out / PENDING).exists():
        raise PackageError(f"an update of the launcher in {out} was interrupted; open that launcher once, so that it finishes or undoes it")
    out.mkdir(parents=True, exist_ok=True)
    recover(out)
    stage(out, "app", lambda folder: fill_app(folder, licenses))
    stage(out, "runtime", lambda folder: fill_runtime(folder, runtime))
    shutil.copyfile(updater, part_paths(out, UPDATER)[1])
    shutil.copyfile(exe, part_paths(out, EXE)[1])
    fresh = {name: part_paths(out, name)[1] for name in PARTS}
    (fresh["app"] / FILES).write_text(file_list(fresh), encoding="ascii", newline="\n")
    swap(out)
    for name in PARTS:
        try:
            discard(part_paths(out, name)[2])
        except OSError as error:
            print(f"warning: the previous {name} is still in use and goes with the next build: {error}")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--updater", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, required=True, help="the pinned Python embeddable package")
    parser.add_argument("--runtime-sha256", required=True)
    parser.add_argument("--license", action="append", default=[], metavar="NAME=FILE")
    args = parser.parse_args(argv)
    try:
        licenses = [(name, Path(path)) for name, _equals, path in (value.partition("=") for value in args.license)]
        out = package(args.out, args.exe, args.updater, args.runtime, args.runtime_sha256, licenses)
    except PermissionError as error:
        print(f"error: {error}\nanother program kept a file open; the previous launcher was left as it was. Run the build again.")
        return 1
    except (PackageError, OSError, ValueError, zipfile.BadZipFile) as error:
        print(f"error: {error}")
        return 1
    print(f"launcher {MOD_VERSION} ready in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
