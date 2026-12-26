"""What a bug report needs to know of a Linux PC. No host name, account, address or folder of the player is among it."""
from __future__ import annotations

import os
import platform
import re
import sys
from pathlib import Path

SYSTEM = Path("/")
PCI_NAMES = ("usr/share/hwdata/pci.ids", "usr/share/misc/pci.ids")
VENDORS = {"0x10de": "NVIDIA", "0x1002": "AMD", "0x8086": "Intel"}
DECKS = {"jupiter": "Steam Deck LCD", "galileo": "Steam Deck OLED"}


def _text(root: Path, rel: str) -> str:
    try:
        return (root / rel).read_text(encoding="utf-8", errors="replace").strip("\0\n ")
    except OSError:
        return ""


def distribution(root: Path = SYSTEM) -> dict[str, str]:
    values = dict(re.findall(r'^([A-Z_]+)="?(.*?)"?$', _text(root, "etc/os-release"), re.M))
    name = values.get("PRETTY_NAME") or values.get("NAME") or "unknown distribution"
    build = values.get("VERSION_ID") or values.get("BUILD_ID", "")
    return {"id": values.get("ID", "").lower(), "name": name if not build or build in name else f"{name} {build}"}


def steam_deck(root: Path = SYSTEM) -> str:
    return DECKS.get(_text(root, "sys/class/dmi/id/product_name").lower(), "")


def display_session(environment=os.environ) -> str:
    if environment.get("GAMESCOPE_WAYLAND_DISPLAY") or environment.get("XDG_CURRENT_DESKTOP", "").lower() == "gamescope":
        return "Gamescope"
    kind = environment.get("XDG_SESSION_TYPE", "").lower()
    if environment.get("WAYLAND_DISPLAY") or kind == "wayland":
        return "Wayland" + (" with XWayland" if environment.get("DISPLAY") else "")
    return "X11" if environment.get("DISPLAY") or kind == "x11" else "no display"


def _card_name(root: Path, vendor: str, device: str) -> str:
    maker = VENDORS.get(vendor, vendor)
    for rel in PCI_NAMES:
        section = re.search(rf"^{vendor[2:]}  .*\n((?:\t.*\n|#.*\n)*)", _text(root, rel) + "\n", re.M | re.I)
        if section and (found := re.search(rf"^\t{device[2:]}  (.+)$", section[1], re.M | re.I)):
            return f"{maker} {found[1]}"
    return f"{maker} {device}"


def graphics(root: Path = SYSTEM) -> list[str]:
    found = []
    folder = root / "sys/class/drm"
    for card in sorted(folder.glob("card[0-9]*")) if folder.is_dir() else []:
        vendor, device = _text(card, "device/vendor"), _text(card, "device/device")
        if "-" in card.name or not vendor:
            continue
        driver = os.path.basename(os.path.realpath(card / "device/driver")) if (card / "device/driver").exists() else "unknown"
        if driver == "nvidia" and (version := re.search(r"Module\s+(\d[\d.]+)", _text(root, "proc/driver/nvidia/version"))):
            driver += f" {version[1]}"
        found.append(f"{_card_name(root, vendor, device)}, driver {driver}")
    return found


def resolution(root: Path = SYSTEM) -> str:
    folder = root / "sys/class/drm"
    for screen in sorted(folder.glob("card*-*")) if folder.is_dir() else []:
        if _text(screen, "status") == "connected" and (mode := _text(screen, "modes").partition("\n")[0]):
            return mode
    return ""


def system_facts(root: Path = SYSTEM, environment=os.environ) -> dict[str, str]:
    """The same fields a report from Windows has."""
    deck = steam_deck(root)
    processor = re.search(r"^model name\s*:\s*(.+)$", _text(root, "proc/cpuinfo"), re.M)
    memory = re.search(r"^MemTotal:\s*(\d+)", _text(root, "proc/meminfo"), re.M)
    facts = {"operating_system": f"{distribution(root)['name']}, Linux {platform.release()}{f', {deck}' if deck else ''}", "cpu": processor[1] if processor else platform.machine(),
             "gpu": "; ".join(graphics(root)), "resolution": resolution(root)}
    if memory:
        facts["ram"] = f"{int(memory[1]) / 1024 ** 2:.0f} GB"
    return {name: value for name, value in facts.items() if value}


def lines(version: str, root: Path = SYSTEM, environment=os.environ) -> list[str]:
    """For the session log, so that the report has it even when it is written on another day."""
    image = environment.get("APPIMAGE", "")
    glibc = platform.libc_ver()
    return [f"system: {distribution(root)['name']}, Linux {platform.release()}, {platform.machine()}, {' '.join(glibc).strip() or 'unknown C library'}",
            f"device: {steam_deck(root) or 'not a Steam Deck'}, SteamOS {'yes' if distribution(root)['id'] == 'steamos' else 'no'}, session {display_session(environment)}",
            f"graphics: {'; '.join(graphics(root)) or 'unknown'}",
            f"launcher: version {version}, {'AppImage' if image else 'not an AppImage'}, Python {platform.python_version()} {'of the launcher' if own_python() else 'of the system'}"]


def own_python() -> bool:
    return Path(sys.prefix).resolve() == Path(__file__).resolve().parents[2] / "runtime"
