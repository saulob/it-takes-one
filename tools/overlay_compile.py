#!/usr/bin/env python3
"""Checks with the game's own headless compiler that the launcher's pak works over an untouched original.

The staged tree has the original scripts and precompiled scripts and nothing of the mod; the mod is only in the pak that the
launcher's own code makes in a separate user folder. Two runs: the mod as it is, which has to compile completely, and the mod with an
error planted in one patched original, which has to be reported: only the pak has that line, so the pak was read, not the loose file.
Exit codes as in as_compile.py.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import as_compile as compiler  # noqa: E402
import game_versions  # noqa: E402
import launcher_backend as backend  # noqa: E402
import local_folders  # noqa: E402
import overlay  # noqa: E402
import prepare_game as pg  # noqa: E402
import ue_assets  # noqa: E402
from common import safe_rmtree  # noqa: E402
from install_profile import PRECOMPILED, SCRIPT_DIR  # noqa: E402

TIMEOUT = 170
PLANTED = "void ItoPlantedError() { ItoUndeclaredThing(); }"
VARIABLES = ("USERPROFILE", "LOCALAPPDATA", "APPDATA", "SteamAppId", "SteamGameId")


def original_stage(prepared: Path, game: Path) -> compiler.Stage:
    """The compiler's staging folder turned back into an original: no pak, script or app id of the mod."""
    staged = compiler.stage(prepared, compiler.default_work_root(prepared), game / SCRIPT_DIR, protected=[game], exclude=pg.MOD_PAKS)
    try:
        (staged.root / pg.EXE_DIR / "steam_appid.txt").unlink()
        for name in PRECOMPILED:
            if (game / SCRIPT_DIR / name).is_file():
                shutil.copyfile(game / SCRIPT_DIR / name, staged.root / SCRIPT_DIR / name)
    except BaseException:
        compiler.remove_stage(staged)
        raise
    return staged


def check_pak(pak: Path, files: dict[str, bytes]) -> None:
    """The compiler is started only over the pak that was composed, complete."""
    if not pak.is_file():
        raise compiler.StageError(f"the mod's pak is missing: {pak}")
    written = ue_assets.Pak(pak)
    try:
        differing = sorted(written.files.keys() ^ files.keys()) or [rel for rel, data in files.items() if written.read(rel) != data]
    finally:
        written.close()
    if differing:
        raise compiler.StageError(f"the mod's pak differs from what was composed: {', '.join(differing[:5])}")


def prepare_run(prepared: Path, game: Path, files: dict[str, bytes], root: Path) -> tuple[backend.Layout, compiler.Stage]:
    """The launcher's user folder with its pak, and the original tree beside it. Nothing is started."""
    try:
        layout = backend.Layout(root)
        backend.create_profile(layout)
        layout.overlay.replace(files, {"profile": "", "settings": {}})
        check_pak(layout.overlay.pak, files)
        return layout, original_stage(prepared, game)
    except (OSError, ValueError, pg.PrepareError, compiler.StageError) as error:
        raise compiler.StageError(f"preparing the run failed, no script was compiled: {type(error).__name__}: {error}") from error


def run(name: str, probe, prepared: Path, game: Path, files: dict[str, bytes], root: Path) -> compiler.Verdict:
    print(f"\n== {name}")
    layout, staged = prepare_run(prepared, game, files, root)
    personal = compiler.personal_folder()
    saved = {key: os.environ.get(key) for key in VARIABLES}
    try:
        before, own = compiler.snapshot(personal), compiler.snapshot(staged.root)
        environment = backend.child_environment(layout)
        # The first -UserDir counts, so the compiler's own one has to go.
        arguments = [argument for argument in compiler.ENGINE_ARGUMENTS if not argument.lower().startswith("-userdir=")]
        arguments += [*overlay.LAUNCH_ARGUMENTS, f"-UserDir={layout.saves}"]
        os.environ.update({key: environment[key] for key in VARIABLES})
        result = compiler.run_to_breakpoint(staged.exe, arguments,
                                            staged.exe.parent, probe.breakpoint, compiler.read_compile(probe), TIMEOUT)
        required = {rel[len(SCRIPT_DIR) + 1:] for rel in files if rel.endswith(".as")}
        verdict = compiler.evaluate(result, staged.scripts, required, lambda rel: rel, lambda *_args: "")
        touched = [*compiler.snapshot_changes(own, compiler.snapshot(staged.root)), *compiler.changed_links(staged),
                   *compiler.snapshot_changes(before, compiler.snapshot(personal))]
        if touched:
            verdict = compiler.Verdict(compiler.EXIT_NO_VERDICT, "STOP: the original tree or the real saves folder changed: " + ", ".join(touched), verdict.lines)
        compiler.print_verdict(verdict, name)
        return verdict
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        time.sleep(2)  # the ended process may hold its files for a moment
        compiler.remove_stage(staged)


def main(argv: list[str] | None = None) -> int:
    defaults = local_folders.folders()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--prepared", type=Path, default=Path(defaults["prepared"]), help="development copy, used for the staging folder")
    parser.add_argument("--game", type=Path, default=Path(defaults["game"]), help="original game, only read")
    args = parser.parse_args(argv)
    prepared, game = args.prepared.resolve(), args.game.resolve()
    probe, message = compiler.resolve_exe(prepared)
    print(message)
    report = game_versions.inspect(game)
    if probe is None or not report["compatible"]:
        print(f"result: no verdict: {report['reason']}")
        return compiler.EXIT_NO_VERDICT
    base = Path(tempfile.gettempdir()).resolve()
    scratch = Path(tempfile.mkdtemp(prefix="ito_overlay_", dir=base)).resolve()
    try:
        text = overlay.catalog(game, scratch / "mechanisms.json")
        files = overlay.compose(game, backend.default_settings(), report["profile"], text)
        good = run("the mod in the pak only", probe, prepared, game, files, scratch / "It Takes One \u00fc")
        target = pg.load_manifest()["patches"][0]["path"]
        planted = {**files, target: files[target] + f"\r\n{PLANTED}\r\n".encode()}
        bad = run("an error planted in the pak", probe, prepared, game, planted, scratch / "planted")
    except (OSError, ValueError, pg.PrepareError, compiler.StageError, compiler.ProbeError) as error:
        print(f"result: no verdict: {type(error).__name__}: {error}")
        return compiler.EXIT_NO_VERDICT
    finally:
        safe_rmtree(scratch, base)
    reported = bad.code == compiler.EXIT_ERRORS and any("ItoUndeclaredThing" in diagnostic.message and rel and target.endswith(rel) for rel, diagnostic in bad.errors)
    print(f"\noverlay: complete compile {'ok' if good.code == compiler.EXIT_COMPILED else 'FAILED'}, precedence {'ok' if reported else 'FAILED'}")
    return compiler.EXIT_COMPILED if good.code == compiler.EXIT_COMPILED and reported else compiler.EXIT_ERRORS


if __name__ == "__main__":
    sys.exit(main())
