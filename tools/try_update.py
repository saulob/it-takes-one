#!/usr/bin/env python3
"""The manual updater test of tools/test.ps1 -UpdaterUI: a throwaway launcher folder that updates itself from this PC.

The launcher here is a build for this purpose alone (launcher/tests/update_ui_config.cpp); the released one asks GitHub and has no way to
be pointed anywhere else. The package reuses that build with bytes added, so the header still shows the current version after the update.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import package_launcher  # noqa: E402
import package_release  # noqa: E402
import processes  # noqa: E402
from common import MOD_VERSION, sha256_of  # noqa: E402

NEW = "{}.{}.0".format(MOD_VERSION.split(".")[0], int(MOD_VERSION.split(".")[1]) + 1)
SECONDS = 8  # of the download, so that the progress bar can be watched
MINUTES = 30
QUIET_SECONDS = 10
SHOWN = 20
HISTORY = '{"version": 1, "reports": [], "unconfirmed": []}\n'  # the Bug Report page sets any other content aside
PLAYER = ("user/launcher.ini", "user/bug_reports.json", "logs/updater-ui-older.log", "app/mod/Script/ItTakesOne/UpdaterUiPlayer.as")


def handler(archive: Path, requested: set[str]):
    files = {archive.name: archive.read_bytes(), archive.name + ".sha256": archive.with_name(archive.name + ".sha256").read_bytes()}

    class Releases(BaseHTTPRequestHandler):
        def log_message(self, text, *values):
            pass

        def answer(self, body: bytes, kind: str, pause: float = 0.0) -> None:
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            step = max(1, len(body) // 100)
            for start in range(0, len(body), step):
                self.wfile.write(body[start:start + step])
                time.sleep(pause / 100)

        def do_GET(self) -> None:
            base = f"http://127.0.0.1:{self.server.server_port}/"
            name = self.path.lstrip("/")
            requested.add(name)
            try:
                if name == "latest":
                    assets = [{"name": key, "size": len(body), "browser_download_url": base + key} for key, body in files.items()]
                    release = {"tag_name": f"v{NEW}", "draft": False, "prerelease": False, "html_url": base + "notes", "assets": assets}
                    self.answer(json.dumps(release).encode(), "application/json")
                elif name == "notes":
                    self.answer(b"Synthetic release notes. Nothing here was published.", "text/plain")
                elif name in files:
                    self.answer(files[name], "application/octet-stream", SECONDS if name == archive.name else 0.0)
                else:
                    self.send_error(404)
            except (ConnectionError, TimeoutError):
                print("  server: the launcher ended the download")

    return Releases


def wait_until_closed(folder: Path, limit: float, quiet: float = QUIET_SECONDS, poll: float = 1.0) -> list[int]:
    """Waits until no program under the folder has run for `quiet` seconds; returns those still running when the limit passes."""
    deadline, idle = time.monotonic() + limit, None
    while True:
        alive, now = processes.running_under(folder), time.monotonic()
        idle = None if alive else now if idle is None else idle
        if idle is not None and now - idle >= quiet:
            return []
        if now >= deadline:
            return alive
        time.sleep(poll)


def serve_until_closed(server: ThreadingHTTPServer, work: Path, limit: float, **waits) -> list[int]:
    # The whole folder: the helper runs from temp/, and the launcher it reopens asks this server again.
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        return wait_until_closed(work, limit, **waits)
    finally:
        server.shutdown()
        server.server_close()


def lines_of(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8", errors="replace").splitlines() if path.is_file() else []


def compare_files(install: Path, newer: Path) -> tuple[bool, str]:
    names = (newer / "app/files.txt").read_text(encoding="ascii").splitlines()
    missing = [name for name in names if not (install / name).is_file()]
    different = [name for name in names if name not in missing and sha256_of(install / name) != sha256_of(newer / name)]
    detail = f"{len(names)} expected, {len(names) - len(missing)} present, {len(names) - len(missing) - len(different)} identical"
    wrong = [f"missing: {name}" for name in missing]
    wrong += [f"different: {name} ({(install / name).stat().st_size} bytes, the package has {(newer / name).stat().st_size})" for name in different]
    if wrong[SHOWN:]:
        wrong[SHOWN:] = [f"and {len(wrong) - SHOWN} more"]
    return not missing and not different, "\n".join([detail, *wrong])


def check_results(work: Path, install: Path, newer: Path, downloaded: bool, kept: dict[str, str]) -> list[tuple[str, bool, str]]:
    """One name, verdict and detail per check, once no program of the folder runs."""
    helper = [line for log in sorted((work / "temp").rglob("trg-updater.log")) for line in lines_of(log)]
    finished = "restart complete" in helper and "exit code: 0" in helper
    window = lines_of(install / "logs/launcher_window.log")
    reported = [line for line in window if "previous update: " in line]
    unreached = [line for line in window if "Update check failed" in line]
    changed = [name for name, digest in kept.items() if not (install / name).is_file() or sha256_of(install / name) != digest]
    return [
        ("the package was downloaded", downloaded, ""),
        ("every file of the new package is in place", *compare_files(install, newer)),
        ("the helper finished and restarted the launcher", finished,
         "\n".join(line for line in helper if " time: " in line) if finished else "\n".join(helper[-8:] or ["the helper wrote no log"])),
        ("the reopened launcher reports no failed update", not reported, "\n".join(reported[-8:])),
        ("the reopened launcher reached the release server", not unreached, "\n".join(unreached[-3:])),
        ("the player's files are unchanged", not changed, "\n".join(f"changed or missing: {name}" for name in changed)),
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--programs", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--runtime-sha256", required=True)
    parser.add_argument("--license", action="append", default=[], metavar="NAME=FILE")
    args = parser.parse_args()
    licenses = [(name, Path(path)) for name, _equals, path in (value.partition("=") for value in args.license)]
    work = Path(tempfile.mkdtemp(prefix="ito-updater-ui-")).resolve()
    build = args.programs / "ito-updater-ui.exe"

    def made(folder: Path, exe: Path) -> Path:
        return package_launcher.package(folder, exe, args.programs / "trg-updater.exe", args.runtime, args.runtime_sha256, licenses)

    changed = work / "updated.exe"
    changed.write_bytes(build.read_bytes() + f"\0updater ui {NEW}".encode())
    newer = made(work / "new", changed)
    archive = package_release.build(newer, work / "release", NEW)
    install = made(work / "It Takes One", build)
    (install / "updater-ui-test.txt").write_text("Prepared by tools\\test.ps1 -UpdaterUI.\n", encoding="utf-8")
    for name in PLAYER:
        (install / name).parent.mkdir(parents=True, exist_ok=True)
        (install / name).write_text(HISTORY if name == "user/bug_reports.json" else f"synthetic player data: {name}\n", encoding="utf-8")
    kept = {name: sha256_of(install / name) for name in PLAYER if name != "user/launcher.ini"}  # the launcher saves its window there
    (work / "temp").mkdir()

    requested: set[str] = set()
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler(archive, requested))
    environment = {**os.environ, "ITO_UPDATE_TEST_PORT": str(server.server_port), "TMP": str(work / "temp"), "TEMP": str(work / "temp")}
    subprocess.Popen([str(install / package_launcher.EXE)], cwd=install, env=environment)
    print(f"""MANUAL UPDATER TEST in {install}
  1. the banner: Update available, Version {NEW}, Release notes
  2. UPDATE NOW: the progress of the download, then the verification (it can be very brief)
  3. RESTART TO UPDATE: the launcher closes and, once the files are replaced (about a minute on a hard disk), opens again by itself
  4. close the reopened launcher; the results are printed about {QUIET_SECONDS} seconds later
Do not use Play or Bug Report in this test.""")
    left: list[int] = []
    try:
        left = serve_until_closed(server, work, MINUTES * 60)
    except KeyboardInterrupt:
        print("stopped before the launcher was closed")

    results = check_results(work, install, newer, archive.name in requested, kept)
    if left:
        results.append((f"every program of the folder ended within {MINUTES} minutes", False, f"still running, process ids {left}"))
    for name, passed, detail in results:
        print(f"{'ok  ' if passed else 'FAIL'} {name}")
        for line in detail.splitlines():
            print(f"       {line}")
    print(f"Version {MOD_VERSION} was offered {NEW}; the header still shows {MOD_VERSION} afterwards, the package is this same build with bytes added.")
    print(f"Log: {install / 'logs' / 'launcher_window.log'}\nThe folder {work} can be deleted.")
    return 0 if all(passed for _name, passed, _detail in results) else 1


if __name__ == "__main__":
    sys.exit(main())
