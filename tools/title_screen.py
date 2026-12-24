"""The mod's logo in the title screen's own textures.

A replaced texture is the original's cooked file with other pixels: size, format and package stay, so the widget, its material and its
animations are the game's. The originals are read from the installed paks; the mod carries only its images.
"""
from __future__ import annotations

import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ue_assets  # noqa: E402
from common import sha256_of  # noqa: E402

PAK_FOLDER = "Nuts/Content/Paks"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
PNG_CHANNELS = {0: 1, 2: 3, 4: 2, 6: 4}
# Channels of the image and bytes of a 4x4 block in the texture.
FORMATS = {"PF_B8G8R8A8": (4, 64), "PF_BC4": (1, 8)}
PACKAGE_TAG = bytes.fromhex("c1832a9e")
TRAILER = 28
INLINE_BULK_DATA = 0x48


class TextureError(ValueError):
    pass


def png_size(data: bytes) -> tuple[int, int, int]:
    if data[:8] != PNG_MAGIC or data[12:16] != b"IHDR":
        raise TextureError("not a PNG image")
    width, height, depth, kind, _compression, _filter, interlace = struct.unpack_from(">IIBBBBB", data, 16)
    if depth != 8 or kind not in PNG_CHANNELS or interlace:
        raise TextureError("only 8-bit PNG images without palette or interlacing are read")
    return width, height, PNG_CHANNELS[kind]


def _unfilter(kind: int, line: bytearray, above: bytes, step: int) -> None:
    if kind == 1:
        for i in range(step, len(line)):
            line[i] = (line[i] + line[i - step]) & 255
    elif kind == 2:
        line[:] = bytes((a + b) & 255 for a, b in zip(line, above))
    elif kind == 3:
        for i in range(len(line)):
            line[i] = (line[i] + ((line[i - step] if i >= step else 0) + above[i] >> 1)) & 255
    elif kind == 4:
        for i in range(len(line)):
            left, up, corner = (line[i - step], above[i], above[i - step]) if i >= step else (0, above[i], 0)
            to_left, to_up, to_corner = abs(up - corner), abs(left - corner), abs(left + up - 2 * corner)
            best = left if to_left <= to_up and to_left <= to_corner else up if to_up <= to_corner else corner
            line[i] = (line[i] + best) & 255
    elif kind:
        raise TextureError(f"unknown PNG filter {kind}")


def read_png(data: bytes) -> tuple[int, int, int, bytes]:
    """(width, height, channels, pixels)."""
    width, height, channels = png_size(data)
    packed, position = bytearray(), 8
    while position < len(data):
        size, kind = struct.unpack_from(">I4s", data, position)
        if kind == b"IDAT":
            packed += data[position + 8:position + 8 + size]
        position += 12 + size
    raw = zlib.decompress(packed)
    stride = width * channels
    if len(raw) != height * (stride + 1):
        raise TextureError("the PNG image is incomplete")
    lines: list[bytes] = []
    above = bytes(stride)
    for start in range(0, len(raw), stride + 1):
        above = raw[start + 1:start + 1 + stride]
        if raw[start]:
            line = bytearray(above)
            _unfilter(raw[start], line, lines[-1] if lines else bytes(stride), channels)
            above = bytes(line)
        lines.append(above)
    return width, height, channels, b"".join(lines)


def write_png(width: int, height: int, channels: int, pixels: bytes) -> bytes:
    """Rows without a filter, which the installation reads fastest."""
    stride = width * channels
    raw = b"".join(b"\0" + pixels[row * stride:(row + 1) * stride] for row in range(height))
    kind = {count: value for value, count in PNG_CHANNELS.items()}[channels]
    chunks = ((b"IHDR", struct.pack(">IIBBBBB", width, height, 8, kind, 0, 0, 0)), (b"IDAT", zlib.compress(raw, 9)), (b"IEND", b""))
    return PNG_MAGIC + b"".join(struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body)) for name, body in chunks)


def encode_bgra(_width: int, pixels: bytes) -> bytes:
    out = bytearray(pixels)
    out[0::4], out[2::4] = pixels[2::4], pixels[0::4]
    return bytes(out)


def encode_bc4(width: int, pixels: bytes) -> bytes:
    out = bytearray()
    for top in range(0, len(pixels), 4 * width):
        rows = [pixels[top + row * width:top + (row + 1) * width] for row in range(4)]
        for left in range(0, width, 4):
            block = b"".join([row[left:left + 4] for row in rows])
            high, low = max(block), min(block)
            bits = 0
            if high != low:
                for i, value in enumerate(block):
                    step = ((high - value) * 14 + high - low) // (2 * (high - low))
                    bits |= (0 if step == 0 else 1 if step == 7 else step + 1) << 3 * i
            out += bytes((high, low)) + bits.to_bytes(6, "little")
    return bytes(out)


ENCODERS = {"PF_B8G8R8A8": encode_bgra, "PF_BC4": encode_bc4}


def pixel_offset(package: bytes, data: bytes, kind: str, width: int, height: int) -> int:
    """Where the pixels start in the .uexp of a texture with one inline mip; anything else is refused."""
    size = width * height // 16 * FORMATS[kind][1]
    start = len(data) - TRAILER - size
    name = kind.encode() + b"\0"
    before = (struct.pack("<4i", width, height, 1, len(name)) + name
              + struct.pack("<3iI2iq", 0, 1, 1, INLINE_BULK_DATA, size, size, len(package) + start))
    if start < len(before) or data[start - len(before):start] != before or data[-TRAILER:-TRAILER + 12] != struct.pack("<3i", width, height, 1) \
            or data[-4:] != PACKAGE_TAG:
        raise TextureError(f"not a {width}x{height} {kind} texture with one inline mip")
    return start


def replace_pixels(package: bytes, data: bytes, kind: str, width: int, height: int, pixels: bytes) -> bytes:
    start = pixel_offset(package, data, kind, width, height)
    if len(pixels) != len(data) - TRAILER - start:
        raise TextureError("the new pixels do not fill the texture")
    return data[:start] + pixels + data[-TRAILER:]


def _encoded(mod: Path, entry: dict) -> tuple[int, int, bytes]:
    path = mod / entry["image"]
    if sha256_of(path) != entry["image_sha256"]:
        raise TextureError(f"{entry['image']} differs from the manifest")
    width, height, channels, pixels = read_png(path.read_bytes())
    if channels != FORMATS[entry["format"]][0] or width % 4 or height % 4:
        raise TextureError(f"{entry['image']} does not fit {entry['format']}")
    return width, height, ENCODERS[entry["format"]](width, pixels)


def textures(game: Path, mod: Path, manifest: dict) -> dict[str, bytes]:
    """The replaced packages by game path; empty for a mod without textures."""
    entries = manifest.get("textures", [])
    paks = ue_assets.mounted(game / PAK_FOLDER) if entries else []
    images: dict[tuple[str, str], tuple[int, int, bytes]] = {}
    files: dict[str, bytes] = {}
    for entry in entries:
        key = entry["image"], entry["format"]
        if key not in images:
            images[key] = _encoded(mod, entry)
        try:
            package, data = ue_assets.read_asset(paks, entry["path"] + ".uasset")
            files[entry["path"] + ".uexp"] = replace_pixels(package, data, entry["format"], *images[key])
        except FileNotFoundError:
            raise TextureError(f"the game has no {entry['path']}") from None
        except ValueError as error:
            raise TextureError(f"{entry['path']}: {error}") from None
        files[entry["path"] + ".uasset"] = package
    return files


def expected_size(mod: Path, manifest: dict) -> int:
    total = 0
    for entry in manifest.get("textures", []):
        with open(mod / entry["image"], "rb") as handle:
            width, height, _channels = png_size(handle.read(32))
        total += width * height // 16 * FORMATS[entry["format"]][1] + 4096
    return total
