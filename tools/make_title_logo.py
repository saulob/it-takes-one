#!/usr/bin/env python3
"""Developer tool: makes the title screen images in mod/textures from the logo artwork and records them in mod/manifest.json.

The title screen's material blends 1.2 * (logo + glow * border) over its paper less the logo's alpha, in linear light; the glow is an
animated red. The artwork already has the final colours, so the gain, the darkening of translucent pixels and what the glow adds on
average to the red backing are taken out here.
"""
from __future__ import annotations

import argparse
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import title_screen  # noqa: E402
from common import ROOT, read_json, sha256_of, write_json  # noqa: E402

SOURCE = ROOT / "assets" / "title_screen" / "it_takes_one_logo.png"
LOGO, GLOW = "textures/title_logo.png", "textures/title_logo_glow.png"
WIDTH, HEIGHT = 2048, 1024
# Bounds of the original logo in its texture; the same box keeps its size and its distance to the text below.
BOX_WIDTH, BOX_HEIGHT = 1382, 968
MATERIAL_GAIN = 1.2
GLOW_MEAN = 0.5988 * 0.512
GLOW_SHARE = 0.7
BLEED = 8
# Fainter pixels carry too little of the artwork for a colour of their own.
SOLID = 0.5
# Below the backing's last opening and above the writing.
PAPER_TOP = 612
FOLDER = "Nuts/Content/GUI/MainMenu/Textures/"
# The original has a logo of its own for Traditional and for Simplified Chinese.
VARIANTS = ("", "_TradC", "_SimpC")

LINEAR = [value / 255 / 12.92 if value <= 10 else ((value / 255 + 0.055) / 1.055) ** 2.4 for value in range(256)]


def to_srgb(value: float) -> int:
    return round(255 * (value * 12.92 if value <= 0.0031308 else 1.055 * value ** (1 / 2.4) - 0.055))


SRGB = bytes(to_srgb(value / 65535) for value in range(65536))


def components(mask: bytes, width: int) -> list[list[tuple[int, int]]]:
    """8-connected groups of set pixels, each as its horizontal runs (start, end)."""
    parents: list[int] = []
    runs: list[tuple[int, int]] = []

    def root(index: int) -> int:
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    above: list[int] = []
    for start in range(0, len(mask), width):
        current = []
        first = 0
        for match in re.finditer(b"[^\\0]+", mask[start:start + width]):
            index = len(runs)
            runs.append((start + match.start(), start + match.end()))
            parents.append(index)
            current.append(index)
            while first < len(above) and runs[above[first]][1] < runs[index][0] - width:
                first += 1
            for other in above[first:]:
                if runs[other][0] > runs[index][1] - width:
                    break
                parents[root(other)] = root(index)
        above = current
    groups: dict[int, list[tuple[int, int]]] = {}
    for index, run in enumerate(runs):
        groups.setdefault(root(index), []).append(run)
    return list(groups.values())


def area(group: list[tuple[int, int]]) -> int:
    return sum(end - start for start, end in group)


def keep_largest(alpha: bytes, width: int) -> tuple[bytes, int]:
    """Clears every group of pixels apart from the artwork itself; returns how many there were."""
    groups = sorted(components(alpha, width), key=area, reverse=True)
    cleaned = bytearray(alpha)
    for group in groups[1:]:
        for start, end in group:
            cleaned[start:end] = bytes(end - start)
    return bytes(cleaned), len(groups) - 1


def bounds(alpha: bytes, width: int, height: int) -> tuple[int, int, int, int]:
    rows = [row for row in range(height) if any(alpha[row * width:(row + 1) * width])]
    columns = [column for column in range(width) if any(alpha[column::width])]
    return columns[0], rows[0], columns[-1] + 1, rows[-1] + 1


def _weights(target: int, source: int, centre: float, scale: float) -> list[tuple[int, list[float]]]:
    """Catmull-Rom widened for the reduction: first source sample and normalised weights of each target pixel."""
    result = []
    reach = 2 / scale
    for pixel in range(target):
        position = (pixel + 0.5 - target / 2) / scale + centre - 0.5
        first = math.ceil(position - reach)
        weights = []
        for sample in range(first, math.floor(position + reach) + 1):
            distance = abs(sample - position) * scale
            weights.append((1.5 * distance - 2.5) * distance * distance + 1 if distance < 1 else ((2.5 - 0.5 * distance) * distance - 4) * distance + 2)
        total = sum(weights)
        kept = [(sample, weight / total) for sample, weight in enumerate(weights, first) if 0 <= sample < source]
        result.append((kept[0][0], [weight for _sample, weight in kept]) if kept else (0, []))
    return result


def reduce_rows(plane: list, rows: list[tuple[int, list[float]]]) -> list[list[float]]:
    out = []
    for first, weights in rows:
        total = [0.0] * len(plane[0])
        for row, weight in enumerate(weights, first):
            total = [value + weight * other for value, other in zip(total, plane[row])]
        out.append(total)
    return out


def scaled(pixels: bytes, alpha: bytes, width: int, height: int) -> tuple[list[list[float]], list[float], float]:
    """Straight linear colour planes and alpha of the logo, centred in the texture. Colours are weighted by alpha so none bleeds in."""
    left, top, right, bottom = bounds(alpha, width, height)
    scale = min(BOX_WIDTH / (right - left), BOX_HEIGHT / (bottom - top))
    columns = _weights(WIDTH, width, (left + right) / 2, scale)
    rows = _weights(HEIGHT, height, (top + bottom) / 2, scale)
    cover = [value / 255 for value in alpha]
    planes = []
    for channel in range(4):
        values = cover if channel == 3 else [LINEAR[value] * part for value, part in zip(pixels[channel::4], cover)]
        lines = reduce_rows([values[row * width:(row + 1) * width] for row in range(height)], rows)
        lines = zip(*reduce_rows(list(zip(*lines)), columns))
        planes.append([value for line in lines for value in line])
    opacity = [min(max(value, 0.0), 1.0) for value in planes[3]]
    colours = [[min(max(value / part, 0.0), 1.0) if part >= 1 / 510 else 0.0 for value, part in zip(plane, opacity)] for plane in planes[:3]]
    return colours, opacity, scale


def bleed(planes: list[list[float]], opacity: list[float]) -> None:
    """Continues the solid edge colours outwards: bilinear filtering mixes the transparent pixels with the edge."""
    known = bytearray(part >= SOLID for part in opacity)
    around = (-WIDTH - 1, -WIDTH, -WIDTH + 1, -1, 1, WIDTH - 1, WIDTH, WIDTH + 1)
    edge = {pixel + step for pixel in range(len(known)) if known[pixel] for step in around if 0 <= pixel + step < len(known) and not known[pixel + step]}
    for _ in range(BLEED):
        filled = {}
        for pixel in edge:
            near = [pixel + step for step in around if 0 <= pixel + step < len(known) and known[pixel + step]]
            filled[pixel] = [sum(plane[other] for other in near) / len(near) for plane in planes]
        for pixel, colour in filled.items():
            known[pixel] = 1
            for plane, value in zip(planes, colour):
                plane[pixel] = value
        edge = {pixel + step for pixel in filled for step in around if 0 <= pixel + step < len(known) and not known[pixel + step]}


def backing(planes: list[list[float]], opacity: list[float]) -> list[float]:
    """How much of each pixel is the red backing. The writing on the paper is red too, but it is not joined to the backing's height."""
    red, green, blue = planes
    share = [min(max(1 - max(g, b) / (0.12 * r), 0.0), 1.0) if part and r > 0.004 else 0.0 for r, g, b, part in zip(red, green, blue, opacity)]
    mask = bytearray(value > 0 for value in share)
    result = [0.0] * len(share)
    for group in components(mask, WIDTH):
        if area(group) >= 200 and group[0][0] // WIDTH < PAPER_TOP:
            for start, end in group:
                result[start:end] = share[start:end]
    return result


def make(source: bytes) -> tuple[bytes, bytes, dict]:
    """RGBA logo and grey glow mask, both at the size of the original textures."""
    width, height, channels, pixels = title_screen.read_png(source)
    if channels != 4:
        raise title_screen.TextureError("the artwork needs an alpha channel")
    alpha, removed = keep_largest(pixels[3::4], width)
    planes, opacity, scale = scaled(pixels, alpha, width, height)
    cover, _specks = keep_largest(bytes(round(255 * value) for value in opacity), WIDTH)
    opacity = [value / 255 for value in cover]
    share = backing(planes, opacity)
    bleed([*planes, share], opacity)
    red = planes[0]
    border = [min(part * GLOW_SHARE * value / MATERIAL_GAIN / GLOW_MEAN, 1.0) for part, value in zip(share, red)]
    planes[0] = [value - part * GLOW_MEAN * MATERIAL_GAIN for value, part in zip(red, border)]
    logo = bytearray(4 * WIDTH * HEIGHT)
    for channel, plane in enumerate(planes):
        logo[channel::4] = bytes([SRGB[int(min(max(value + 1 - part, 0.0) / MATERIAL_GAIN, 1.0) * 65535 + 0.5)] for value, part in zip(plane, opacity)])
    logo[3::4] = cover
    return bytes(logo), bytes(round(255 * value) for value in border), {"removed": removed, "scale": scale}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--mod", type=Path, default=ROOT / "mod")
    args = parser.parse_args(argv)
    logo, glow, facts = make(args.source.read_bytes())
    (args.mod / LOGO).parent.mkdir(exist_ok=True)
    (args.mod / LOGO).write_bytes(title_screen.write_png(WIDTH, HEIGHT, 4, logo))
    (args.mod / GLOW).write_bytes(title_screen.write_png(WIDTH, HEIGHT, 1, glow))
    images = ((f"{FOLDER}SplashScreen", LOGO, "PF_B8G8R8A8"), (f"{FOLDER}SplashScreen_Border", GLOW, "PF_BC4"))
    manifest = read_json(args.mod / "manifest.json")
    manifest["textures"] = [{"path": path + variant, "image": image, "image_sha256": sha256_of(args.mod / image), "format": kind}
                            for variant in VARIANTS for path, image, kind in images]
    write_json(args.mod / "manifest.json", manifest)
    print(f"{facts['removed']} stray pixel groups removed, scale {facts['scale']:.4f}, {len(manifest['textures'])} textures")
    return 0


if __name__ == "__main__":
    sys.exit(main())
