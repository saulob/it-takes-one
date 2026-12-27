#!/usr/bin/env python3
"""Puts the AppDir of the Linux launcher together and checks it, and checks a finished AppImage. tools/package-linux.sh runs it.

Nothing of the game, of an installation or of the PC that builds it may be in the package, and everything it needs beyond a Linux with glibc 2.31 has
to be there.
"""
from __future__ import annotations

import argparse
import datetime
import functools
import json
import os
import re
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
import elf_file  # noqa: E402
import overlay  # noqa: E402
import package_launcher  # noqa: E402
from common import MOD_VERSION, ROOT, sha256_bytes, sha256_of  # noqa: E402
from package_release import APP_TYPES, PRIVATE, SCRIPTS, forms  # noqa: E402

APP_ID = "io.github.saulob.it_takes_one"
ICON = "it-takes-one"
PROGRAM = "usr/bin/it_takes_one"
SHARE = "usr/share/it-takes-one"
RUNTIME = f"{SHARE}/runtime"
LICENSES = f"{SHARE}/app/licenses"
METAINFO = f"usr/share/metainfo/{APP_ID}.appdata.xml"
ICON_FILE = f"usr/share/icons/hicolor/256x256/apps/{ICON}.png"
SOURCES = ROOT / "packaging" / "linux"
FONTS = ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf")
LOADER = "/lib64/ld-linux-x86-64.so.2"
GLIBC = "2.31"
COMPILER = {"GLIBCXX": "libstdc++.so.6", "CXXABI": "libstdc++.so.6", "GCC": "libgcc_s.so.1"}  # comes along for older systems
# Always the player's: glibc and, through SDL, the display, sound and graphics of the system.
SYSTEM = re.compile(r"(ld-linux.*|libc|libm|libdl|librt|libpthread|libresolv|libutil)\.so(\.\d+)*")
COMPAT = re.compile(r"(libstdc\+\+|libgcc_s)\.so(\.\d+)*")
PYTHON = "python3.12"
UNUSED = re.compile(rf"(include|share)/|bin/(?!{re.escape(PYTHON)}$)|lib/(?!{re.escape(PYTHON)}/)|lib/{re.escape(PYTHON)}/((test|idlelib|tkinter|turtledemo|lib2to3|ensurepip|site-packages|"
                    r"pydoc_data|venv|wsgiref|xmlrpc|curses|dbm|sqlite3|config-[^/]*|__phello__)/|(turtle|crypt|antigravity|this|__hello__)\.py$|lib-dynload/(_tkinter|_curses|_curses_panel|readline|_dbm|_sqlite3|"
                    r"_crypt|_xx\w+|xx\w+|_test\w*|ossaudiodev|spwd|audioop)\.)|.*/__pycache__/")
CERTIFICATES = f"lib/{PYTHON}/site-packages/pip/_vendor/certifi/cacert.pem"
CERTIFICATES_LICENSE = f"lib/{PYTHON}/site-packages/pip/_vendor/certifi/LICENSE"
NEEDED_LICENSES = ("AppImage runtime", "Dear ImGui", "DejaVu fonts", "Expat", "GCC runtime", "GPL-2.0", "Heart icon", "It Takes One", "OpenSSL", "Python", "Python components", "SDL3", "TRG Launcher",
                   "XZ Utils", "bzip2", "certifi", "libffi", "libmpdec", "libuuid", "miniz", "sources", "zlib")
FORBIDDEN = re.compile(r"\.(pak|sig|sav|nuts|log|dmp|pdb|pyc|cache|bak|tmp|part|exe|dll|pyd|a|o|debug|zip)$", re.I)
FORBIDDEN_NAMES = {"user", "logs", "saves", "__pycache__", ".git", ".claude", "steam", "steamapps", "compatdata", "proton", "wine", "local.json"}
FOREIGN = re.compile(r"(ge-)?proton([ _-]|\d)|steamlinuxruntime|pressure-vessel|wine(\d*|server)$|ito-proton", re.I)  # a Proton or the programs that test one
HOME = re.compile(rb"/mnt/[a-z]/|/(?:home|Users)/(?!user\b|player\b|username\b)[A-Za-z][\w.-]*/", re.I)
FILLED = (".digest_md5", ".upd_info", ".sha256_sig", ".sig_key")  # written by appimagetool
OF_THE_BUILD = (PROGRAM, "AppRun", METAINFO)  # differ between two builds of the same sources


class PackageError(Exception):
    pass


def pins(name: str) -> dict[str, str]:
    return dict(re.findall(r"^(\w+)\s*=\s*(\S+)\s*$", (ROOT / name).read_text(encoding="utf-8"), re.M))


def package_name(version: str = MOD_VERSION) -> str:
    return f"ItTakesOne-v{version}-x86_64.AppImage"


# Staging

def _put(target: Path, data: bytes, mode: int = 0o644) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    target.chmod(mode)


def icon(size: int = 256) -> bytes:
    data = (ROOT / "launcher" / "assets" / "it_takes_one.ico").read_bytes()
    for index in range(struct.unpack_from("<H", data, 4)[0]):
        width, *_rest, length, start = struct.unpack_from("<BBBBHHII", data, 6 + 16 * index)
        if (width or 256) == size:
            return data[start:start + length]
    raise PackageError(f"the launcher's icon has no picture of {size} pixels")


def fill_runtime(runtime: Path, archive: Path, sha256: str) -> dict[str, bytes]:
    """The pinned Python without what the launcher never uses. Returns the license texts found in it."""
    if sha256_of(archive) != sha256:
        raise PackageError(f"{archive.name} does not have the pinned SHA-256")
    licenses = {}
    with tarfile.open(archive) as package:
        for entry in package:
            name = PurePosixPath(entry.name)
            if name.is_absolute() or ".." in name.parts or name.parts[:1] != ("python",):
                raise PackageError(f"unexpected entry in the Python package: {entry.name}")
            rel = "/".join(name.parts[1:])
            wanted = {CERTIFICATES_LICENSE: "certifi", f"lib/{PYTHON}/LICENSE.txt": "Python"}.get(rel)
            if not entry.isfile() or UNUSED.match(rel) and rel != CERTIFICATES and not wanted:
                continue
            data = package.extractfile(entry).read()
            if wanted:
                licenses[wanted] = data
            if rel != CERTIFICATES_LICENSE:
                _put(runtime / ("cacert.pem" if rel == CERTIFICATES else rel), data, 0o755 if elf_file.is_elf(data) else 0o644)
    (runtime / "bin" / "python3").symlink_to(PYTHON)
    return licenses


def _tool(*command) -> None:
    done = subprocess.run([str(part) for part in command], capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
    if done.returncode:
        raise PackageError(f"{command[0]} failed: {(done.stdout + done.stderr).strip()[-400:]}")


def _finish_elf(path: Path, rpath: str) -> None:
    """DT_RPATH, not DT_RUNPATH: the libraries of Steam in LD_LIBRARY_PATH must not take the place of the package's own."""
    _tool("strip", "--strip-unneeded", path)
    _tool("patchelf", "--remove-rpath", path)
    if rpath:
        _tool("patchelf", "--force-rpath", "--set-rpath", rpath, path)


def libraries_of(program: Path) -> dict[str, Path]:
    environment = {name: value for name, value in os.environ.items() if name not in ("LD_LIBRARY_PATH", "LD_PRELOAD")}
    text = subprocess.run(["ldd", str(program)], capture_output=True, text=True, timeout=30, env=environment, stdin=subprocess.DEVNULL).stdout
    if missing := re.findall(r"^\s*(\S+) => not found", text, re.M):
        raise PackageError(f"libraries of {program.name} not found: {', '.join(missing)}")
    return {name: Path(path) for name, path in re.findall(r"^\s*(\S+) => (/\S+)", text, re.M)}


def _need(appdir: Path, family: str) -> str:
    found = [elf_file.newest(elf_file.read(path.read_bytes()), family) for path in (appdir / PROGRAM, *(appdir / "usr/lib").glob("*.so*")) if not path.is_symlink()]
    return max(found, key=elf_file.version_key, default="") or "0"


def _entry(appdir: Path) -> bytes:
    text = (SOURCES / "AppRun").read_text(encoding="utf-8")
    for mark, value in (("@GLIBCXX_NEED@", _need(appdir, "GLIBCXX").rpartition(".")[2]), ("@GCC_NEED@", _need(appdir, "GCC").partition(".")[0])):
        text = text.replace(mark, value)
    return text.encode()


def _about(version: str, date: str) -> bytes:
    text = (SOURCES / f"{APP_ID}.appdata.xml").read_text(encoding="utf-8")
    return text.replace("@VERSION@", version).replace("@DATE@", date).encode()


def stage(appdir: Path, launcher: Path, python: Path, python_sha256: str, fonts: Path, licenses: list[tuple[str, Path]], version: str = MOD_VERSION, date: str = "") -> None:
    if appdir.exists() and any(appdir.iterdir()):
        raise PackageError(f"{appdir} is not empty")
    share = appdir / SHARE
    (share / "app").mkdir(parents=True)
    package_launcher.fill_app(share / "app", [*licenses, *[(path.stem, path) for path in sorted((SOURCES / "licenses").glob("*.txt"))]])
    for name, text in fill_runtime(share / "runtime", python, python_sha256).items():
        _put(appdir / LICENSES / f"{name}.txt", text)
    for name in FONTS:
        _put(share / "fonts" / name, (fonts / name).read_bytes())
    _put(appdir / PROGRAM, launcher.read_bytes(), 0o755)
    (appdir / "usr/lib/compat").mkdir(parents=True)
    for name, source in libraries_of(launcher).items():
        if not SYSTEM.fullmatch(name):
            _put(appdir / "usr/lib" / ("compat" if COMPAT.fullmatch(name) else "") / name, source.read_bytes(), 0o755)
    for path in (appdir / "usr/lib").rglob("*.so*"):
        _finish_elf(path, "" if path.parent.name == "compat" else "$ORIGIN")
    _finish_elf(appdir / PROGRAM, "$ORIGIN/../lib")
    for path in (share / "runtime").rglob("*"):
        if path.is_file() and not path.is_symlink() and path.stat().st_mode & 0o100:
            _tool("strip", "--strip-unneeded", path)
    _put(appdir / "AppRun", _entry(appdir), 0o755)
    desktop = (SOURCES / f"{APP_ID}.desktop").read_bytes()
    _put(appdir / f"{APP_ID}.desktop", desktop)
    _put(appdir / "usr/share/applications" / f"{APP_ID}.desktop", desktop)
    _put(appdir / f"{ICON}.png", icon())
    _put(appdir / ICON_FILE, icon())
    (appdir / ".DirIcon").symlink_to(f"{ICON}.png")
    _put(appdir / METAINFO, _about(version, date or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")))
    for folder, _names, _files in os.walk(appdir):
        os.chmod(folder, 0o755)


# Checking

def _inside(appdir: Path, folder: Path) -> bool:
    folder = Path(os.path.normpath(folder))
    return folder == appdir or appdir in folder.parents


@functools.lru_cache(maxsize=64)
def _versions_named(path: Path, family: str, _changed: int) -> str:
    found = re.findall(rf"\b{family}_(\d[\d.]*)\0".encode(), path.read_bytes())
    return max((name.decode() for name in found), key=elf_file.version_key, default="")


def _offered(appdir: Path, family: str) -> str:
    path = appdir / "usr/lib/compat" / COMPILER[family]
    return _versions_named(path, family, path.stat().st_mtime_ns) if path.is_file() else ""


def _check_elf(appdir: Path, path: Path, rel: str, data: bytes) -> list[str]:
    try:
        elf = elf_file.read(data)
    except elf_file.ElfError as error:
        return [f"{rel}: {error}"]
    problems = []
    if elf.machine != elf_file.X86_64:
        return [f"{rel} is not for x86_64"]
    if elf.interpreter and elf.interpreter != LOADER:
        problems.append(f"{rel} asks for the loader {elf.interpreter}")
    if elf.runpath:
        problems.append(f"{rel} has a RUNPATH")
    folders = []
    for entry in elf.rpath:
        folder = Path(entry.replace("${ORIGIN}", "$ORIGIN").replace("$ORIGIN", str(path.parent)))
        if not entry.startswith(("$ORIGIN", "${ORIGIN}")) or not _inside(appdir, folder):
            problems.append(f"{rel} has an RPATH outside the package: {entry}")
        else:
            folders.append(folder)
    for name in elf.needed:
        if SYSTEM.fullmatch(name) or COMPAT.fullmatch(name) and (appdir / "usr/lib/compat" / name).is_file():
            continue
        if not any((folder / name).is_file() for folder in folders):
            problems.append(f"{rel} needs {name}, which is neither in the package nor on every system")
    for family, limit in {"GLIBC": GLIBC, **{family: _offered(appdir, family) for family in COMPILER}}.items():
        found = elf_file.newest(elf, family)
        if found and elf_file.version_key(found) > elf_file.version_key(limit):
            problems.append(f"{rel} needs {family}_{found}, newer than {limit or 'nothing in the package'}")
    if any(name.startswith(".debug_") for name in elf.sections):
        problems.append(f"{rel} has debug information")
    return problems


def _check_private(rel: str, data: bytes) -> list[str]:
    own = {str(ROOT).lower().encode("utf-8", "replace"), ROOT.name.encode() + b"/tools", ROOT.name.encode() + b"/launcher"}
    # The pinned Python has examples with folders and local addresses in its own texts.
    patterns = {"a credential": PRIVATE["a credential"]} if rel.startswith(RUNTIME) else {**PRIVATE, "a home folder": HOME}
    for text in forms(data, elf_file.is_elf(data)):
        found = next((what for what, pattern in patterns.items() if pattern.search(text)), "")
        if not found and any(name in text.lower() for name in own) and b"github.com" not in text.lower():
            found = "the folder of the project"
        if found:
            return [f"{rel} holds {found}"]
    return []


def _check_file(appdir: Path, path: Path, rel: str) -> list[str]:
    mode = path.stat().st_mode
    data = path.read_bytes()
    problems = _check_private(rel, data)
    if elf_file.is_elf(data):
        problems += _check_elf(appdir, path, rel, data)
        if not mode & 0o111:
            problems.append(f"{rel} is not executable")
    elif data[:2] == b"MZ":
        problems.append(f"{rel} is a program for Windows")
    if mode & 0o444 != 0o444 or mode & 0o022:
        problems.append(f"{rel} has the permissions {stat.S_IMODE(mode):o}")
    if rel.startswith(f"{SHARE}/app/") and not rel.endswith(APP_TYPES) or rel.endswith(".as") and not rel.startswith(f"{SHARE}/{SCRIPTS}"):
        problems.append(f"{rel} does not belong to the package")
    return problems


def _check_link(appdir: Path, path: Path, rel: str) -> list[str]:
    target = os.readlink(path)
    if os.path.isabs(target) or not _inside(appdir, path.parent / target):
        return [f"{rel} leads out of the package: {target}"]
    return [] if path.exists() else [f"{rel} leads nowhere: {target}"]


@functools.cache
def _project_mod() -> tuple[str, dict[str, str]]:
    return overlay.compute_mod_digest(), {path.relative_to(ROOT / "mod").as_posix(): sha256_of(path) for path in (ROOT / "mod").rglob("*") if path.is_file() and path.suffix != ".pyc"}


def _check_contents(appdir: Path) -> list[str]:
    share = appdir / SHARE
    needed = ["AppRun", f"{APP_ID}.desktop", f"usr/share/applications/{APP_ID}.desktop", METAINFO, f"{ICON}.png", ICON_FILE, ".DirIcon", PROGRAM, f"{RUNTIME}/bin/python3", f"{RUNTIME}/bin/{PYTHON}",
              f"{RUNTIME}/cacert.pem", f"{SHARE}/app/config/profiles.json", f"{SHARE}/app/config/api_surface.json", f"{SHARE}/app/config/mod.json",
              *[f"{SHARE}/fonts/{name}" for name in FONTS], *[f"{SHARE}/app/tools/{name}" for name in package_launcher.TOOLS]]
    problems = [f"{name} is missing" for name in needed if not (appdir / name).exists()]
    problems += [f"the license of {name} is missing" for name in NEEDED_LICENSES if not (appdir / LICENSES / f"{name}.txt").is_file() or not (appdir / LICENSES / f"{name}.txt").stat().st_size]
    for name in ("AppRun", PROGRAM):
        if (appdir / name).is_file() and not os.stat(appdir / name).st_mode & 0o001:
            problems.append(f"{name} is not executable")
    for name in package_launcher.TOOLS:
        path = share / "app/tools" / name
        if path.is_file() and path.read_bytes() != (ROOT / "tools" / name).read_bytes():
            problems.append(f"{name} is not the one of the project")
    if (share / "app/mod").is_dir() and (share / "app/config/mod.json").is_file():
        told = json.loads((share / "app/config/mod.json").read_text(encoding="utf-8"))["digest"]
        there = {path.relative_to(share / "app/mod").as_posix(): sha256_of(path) for path in (share / "app/mod").rglob("*") if path.is_file()}
        if (told, there) != _project_mod():
            problems.append("the mod is not the one of the project")
    else:
        problems.append("the mod is missing")
    problems += _check_description(appdir)
    return problems


def _check_description(appdir: Path) -> list[str]:
    problems = []
    desktop = appdir / f"{APP_ID}.desktop"
    if desktop.is_file():
        values = dict(line.split("=", 1) for line in desktop.read_text(encoding="utf-8").splitlines() if "=" in line)
        wanted = {"Type": "Application", "Name": "It Takes One", "Exec": "AppRun", "Icon": ICON, "Terminal": "false"}
        problems += [f"the desktop entry says {name}={values.get(name)}" for name, value in wanted.items() if values.get(name) != value]
    if (appdir / METAINFO).is_file():
        about = (appdir / METAINFO).read_bytes()
        release = re.search(rf'<release version="{re.escape(MOD_VERSION)}" date="(\d{{4}}-\d\d-\d\d)"/>'.encode(), about)
        if not release:
            problems.append(f"the description does not name version {MOD_VERSION}")
        elif about != _about(MOD_VERSION, release[1].decode()):
            problems.append("the description is not the one of the project")
    for name in (f"{ICON}.png", ICON_FILE):
        if (appdir / name).is_file() and (appdir / name).read_bytes()[:24] != b"\x89PNG\r\n\x1a\n" + struct.pack(">I4sII", 13, b"IHDR", 256, 256):
            problems.append(f"{name} is not a PNG of 256x256")
    if (appdir / "AppRun").is_file() and (appdir / PROGRAM).is_file():
        try:
            if (appdir / "AppRun").read_bytes() != _entry(appdir):
                problems.append("AppRun is not the one of the project")
        except elf_file.ElfError:
            pass  # the unreadable file is reported on its own
    return problems


def check(appdir: Path) -> list[str]:
    """Everything that is wrong with an AppDir."""
    problems = _check_contents(appdir)
    for folder, folders, names in os.walk(appdir):
        for name in [*folders, *names]:
            path = Path(folder) / name
            rel = path.relative_to(appdir).as_posix()
            if FORBIDDEN.search(name) or FOREIGN.match(name) or name in FORBIDDEN_NAMES and not rel.startswith(RUNTIME):
                problems.append(f"{rel} does not belong to the package")
            if path.is_symlink():
                problems += _check_link(appdir, path, rel)
            elif path.is_file():
                problems += _check_file(appdir, path, rel)
            elif path.stat().st_mode & 0o555 != 0o555:
                problems.append(f"{rel} has the permissions {stat.S_IMODE(path.stat().st_mode):o}")
    return sorted(set(problems))


def _tree(folder: Path) -> dict[str, tuple]:
    found = {}
    for path in folder.rglob("*"):
        mode = stat.S_IMODE(path.lstat().st_mode)
        entry = ("link", os.readlink(path)) if path.is_symlink() else ("file", mode, sha256_of(path)) if path.is_file() else ("folder", mode)
        found[path.relative_to(folder).as_posix()] = entry
    return found


def differences(appdir: Path, staged: Path, but: tuple[str, ...] = ()) -> list[str]:
    """Where an AppDir is not the staged one; the names in `but` only have to be there."""
    found, wanted = _tree(appdir), _tree(staged)
    problems = [f"{name} was not staged" for name in found.keys() - wanted.keys()]
    problems += [f"{name} was staged and is not there" for name in wanted.keys() - found.keys()]
    problems += [f"{name} is not as it was staged" for name in found.keys() & wanted.keys() if name not in but and found[name] != wanted[name]]
    return sorted(problems)


def requirements(appdir: Path) -> dict[str, str]:
    """The newest version of each family that some file of the package asks for."""
    result = dict.fromkeys(("GLIBC", *COMPILER), "")
    for path in appdir.rglob("*"):
        if path.is_file() and not path.is_symlink() and elf_file.is_elf(data := path.read_bytes()):
            elf = elf_file.read(data)
            result = {family: max(found, elf_file.newest(elf, family), key=elf_file.version_key) for family, found in result.items()}
    return result


def _without_filled(data: bytes) -> bytes:
    text = bytearray(data)
    for name, (start, size) in elf_file.read(data).sections.items():
        if name in FILLED:
            text[start:start + size] = bytes(size)
    return bytes(text)


def check_image(image: Path, runtime: Path, sums: Path | None = None, staged: Path | None = None, but: tuple[str, ...] = ()) -> list[str]:
    """A finished AppImage: its runtime, its checksum file and what it holds, file by file when a staged AppDir is given."""
    pinned, data = runtime.read_bytes(), image.read_bytes()
    if sha256_bytes(pinned) != pins("packaging/linux/appimage.txt")["runtime_sha256"]:
        return ["the runtime to compare with is not the pinned one"]
    if not elf_file.is_elf(data) or data[8:11] != b"AI\x02":
        return ["not a type 2 AppImage"]
    if data[len(pinned):len(pinned) + 4] != b"hsqs" or _without_filled(data[:len(pinned)]) != _without_filled(pinned):
        return ["the runtime in the AppImage is not the pinned one"]
    problems = [] if os.access(image, os.X_OK) else ["the AppImage is not executable"]
    if sums is not None and (not sums.is_file() or sums.read_text(encoding="ascii") != f"{sha256_bytes(data)}  {image.name}\n"):
        problems.append("the checksum file is not the one of this AppImage")
    with tempfile.TemporaryDirectory(prefix="ito-image-") as temp:
        appdir = Path(temp).resolve() / "AppDir"
        try:
            _tool("unsquashfs", "-no-progress", "-offset", len(pinned), "-dest", appdir, image)
        except PackageError as error:
            return [*problems, str(error)]
        return problems + check(appdir) + (differences(appdir, staged, but) if staged else [])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("stage", help="put an AppDir together")
    make.add_argument("--appdir", type=Path, required=True)
    make.add_argument("--launcher", type=Path, required=True)
    make.add_argument("--python", type=Path, required=True, help="the pinned Python package")
    make.add_argument("--fonts", type=Path, required=True)
    make.add_argument("--date", default="", help="the day of the release, today when left out")
    make.add_argument("--license", action="append", default=[], metavar="NAME=FILE")
    verify = commands.add_parser("check", help="check an AppDir")
    verify.add_argument("appdir", type=Path)
    finished = commands.add_parser("check-image", help="check an AppImage")
    finished.add_argument("image", type=Path)
    finished.add_argument("--runtime", type=Path, required=True)
    finished.add_argument("--staged", type=Path, required=True, help="the AppDir the image has to hold, file by file")
    finished.add_argument("--other-build", action="store_true", help="the staged AppDir has another launcher: it, AppRun and the release day are not compared")
    commands.add_parser("name", help="the name of the AppImage")
    args = parser.parse_args(argv)
    try:
        if args.command == "name":
            print(package_name())
            return 0
        if args.command == "stage":
            licenses = [(name, Path(path)) for name, _equals, path in (value.partition("=") for value in args.license)]
            stage(args.appdir.resolve(), args.launcher, args.python, pins("launcher/python-runtime-linux.txt")["sha256"], args.fonts, licenses, date=args.date)
            print(f"AppDir of It Takes One {MOD_VERSION} ready")
            return 0
        if args.command == "check":
            problems = check(args.appdir.resolve())
        else:
            sums = args.image.with_name(args.image.name + ".sha256")
            problems = check_image(args.image, args.runtime, sums, args.staged.resolve(strict=True), OF_THE_BUILD if args.other_build else ())
        if args.command == "check" and not problems:
            print("needs " + ", ".join(f"{family} {found or 'nothing'}" for family, found in requirements(args.appdir.resolve()).items()))
    except (PackageError, elf_file.ElfError, OSError, ValueError, tarfile.TarError, subprocess.TimeoutExpired) as error:
        problems = [str(error)]
    for problem in problems:
        print(f"error: {problem}")
    if not problems:
        print("the package is complete and clean")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
