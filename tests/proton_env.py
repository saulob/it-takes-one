"""The real Proton of the integration tests: pinned archives of the upstream projects, kept in this project's own folder of the build system.
Nothing of it is installed in the system, used by the launcher or packed."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

PINS = Path(__file__).with_name("proton_components.json")
STAMP = ".ito-component.json"
AGENT = "proton-test-setup"
GIB = 1024 ** 3


class Problem(Exception):
    """The environment cannot be used; the text says why."""


def components() -> dict[str, dict]:
    return json.loads(PINS.read_text(encoding="utf-8"))


def base() -> Path | None:
    folder = os.environ.get("ITO_PROTON_TEST", "")
    return Path(folder) if folder.startswith("/") else None


def digest(path: Path, kind: str = "sha256") -> str:
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, kind).hexdigest()


def genuine(path: Path, pin: dict) -> bool:
    return path.is_file() and path.stat().st_size == pin["size"] and digest(path) == pin["sha256"]


def fetch(pin: dict, folder: Path, allowed: bool, say=print) -> Path:
    """The archive, from an earlier download or the rest of one that was interrupted. Only the pinned bytes get the final name."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / pin["url"].rpartition("/")[2]
    if genuine(target, pin):
        return target
    if not allowed:
        raise Problem(f"{target.name} is not downloaded: tools\\test.ps1 -Filter linux-proton-setup")
    part = target.with_name(target.name + ".part")
    if part.exists() and part.stat().st_size > pin["size"]:
        part.unlink()
    for attempt in range(2):
        if not (part.exists() and part.stat().st_size == pin["size"]):
            say(f"downloading {pin['url']}, {pin['size'] / 1e6:.0f} MB, {part.stat().st_size / 1e6 if part.exists() else 0:.0f} MB there already")
            done = subprocess.run(["curl", "-fsSL", "-A", AGENT, "--retry", "3", "--connect-timeout", "30", "--max-time", "800", "--continue-at", "-", "--output", str(part), pin["url"]],
                                  stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace")
            if done.returncode:
                raise Problem(f"{pin['url']} could not be downloaded: {done.stderr.strip()[-200:]}; what arrived is kept for the next run")
        if genuine(part, pin):
            os.replace(part, target)
            return target
        part.unlink()
    raise Problem(f"{pin['url']} does not have the pinned SHA-256")


def _member(member: tarfile.TarInfo, folder: str, target: str) -> tarfile.TarInfo:
    """Refuses what leaves the one folder the archive may have, by its name, by a link or as a device."""
    safe = tarfile.data_filter(member, target)
    if safe.name.split("/")[0] != folder:
        raise Problem(f"unexpected entry in the archive: {member.name}")
    if member.issym() and not os.path.normpath(os.path.join(os.path.dirname(member.name), member.linkname)).split("/")[0] == folder:
        raise Problem(f"a link in the archive leads out of it: {member.name}")
    return safe


def listing(folder: Path) -> dict[str, str]:
    """Every file and link below a folder: its size or where it leads."""
    found = {}
    for parent, folders, files in os.walk(folder):
        for name in (*files, *(name for name in folders if os.path.islink(os.path.join(parent, name)))):
            path = os.path.join(parent, name)
            rel = os.path.relpath(path, folder)
            try:
                if rel != STAMP:
                    found[rel] = f"-> {os.readlink(path)}" if os.path.islink(path) else str(os.path.getsize(path))
            except FileNotFoundError:
                continue  # the runtime makes and removes files of its own while another test runs
    return found


def unpack(archive: Path, pin: dict, installed: Path) -> Path:
    """Unpacks beside the final folder and renames, so that a folder with the final name is always complete."""
    installed.mkdir(parents=True, exist_ok=True)
    for left in installed.glob(".part-*"):
        shutil.rmtree(left)
    target, work = installed / pin["folder"], Path(tempfile.mkdtemp(prefix=".part-", dir=installed))
    try:
        with tarfile.open(archive) as handle:
            handle.extractall(work, filter=lambda member, path: _member(member, pin["folder"], path))
        made = work / pin["folder"]
        sums = {rel: digest(made / rel) for rel, what in listing(made).items() if not what.startswith("->")}
        (made / STAMP).write_text(json.dumps({"sha256": pin["sha256"], "listing": listing(made), "sums": sums}), encoding="utf-8")
        if target.exists():
            shutil.rmtree(target)
        os.replace(made, target)
    except (tarfile.TarError, OSError) as error:
        raise Problem(f"{archive.name} could not be unpacked: {type(error).__name__}: {error}") from None
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return target


def damage(folder: Path, pin: dict, thorough: bool = False) -> str:
    """What is wrong with an unpacked component, or an empty text."""
    try:
        stamp = json.loads((folder / STAMP).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "not unpacked"
    if stamp["sha256"] != pin["sha256"]:
        return "another version"
    now = listing(folder)
    # The container unpacks itself into its own folder and Python compiles the scripts of Proton, so more files are expected.
    changed = sorted(name for name, what in stamp["listing"].items() if now.get(name) != what)
    if not changed and thorough:
        changed = [name for name, value in stamp["sums"].items() if digest(folder / name) != value]
    return f"{len(changed)} file(s) changed, such as {changed[0]}" if changed else ""


def folder_of(name: str) -> Path:
    where = base()
    if where is None:
        raise Problem("the test environment of Proton has no folder here")
    return where / "installed" / components()[name]["folder"]


def prepare(name: str, allowed: bool, thorough: bool = False, say=print) -> Path:
    pin, folder = components()[name], folder_of(name)
    why = damage(folder, pin, thorough)
    if not why:
        say(f"{name}: ready, {folder}")
        return folder
    if not allowed:
        raise Problem(f"{name}: {why}. Prepare it with tools\\test.ps1 -Filter linux-proton-setup")
    where = base()
    where.mkdir(parents=True, exist_ok=True)
    needed = pin["size"] + pin["unpacked"] + GIB
    if (free := shutil.disk_usage(where).free) < needed:
        raise Problem(f"{name} needs {needed / GIB:.1f} GB free and there are {free / GIB:.1f}")
    archive = fetch(pin, where / "downloads", allowed, say)
    began = time.monotonic()
    folder = unpack(archive, pin, where / "installed")
    say(f"{name}: {why}, unpacked in {time.monotonic() - began:.0f} s")
    return folder


def facts() -> dict[str, str]:
    """What the system offers to Proton. Nothing of it is changed."""
    def first(*command):
        try:
            done = subprocess.run(command, capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired) as error:
            return f"no ({type(error).__name__})"
        return (done.stdout if not done.returncode else f"no ({done.stderr.strip()[-120:]})").strip().splitlines()[0:1][0] if (done.stdout or done.stderr).strip() else "yes" if not done.returncode else "no"
    release = os.uname()
    return {"kernel": release.release, "machine": release.machine, "glibc": os.confstr("CS_GNU_LIBC_VERSION") or "unknown", "user namespaces": first("unshare", "--user", "--map-root-user", "true"),
            "mount namespaces": first("unshare", "--mount", "true"), "32-bit loader of the system": "yes" if Path("/lib/ld-linux.so.2").exists() else "no, the container brings its own",
            "user": "root" if os.geteuid() == 0 else "a normal one", "processors": str(os.cpu_count()), "python": sys.version.split()[0]}


def size_of(folder: Path) -> int:
    return sum(os.lstat(os.path.join(parent, name)).st_size for parent, _folders, files in os.walk(folder) for name in files)
