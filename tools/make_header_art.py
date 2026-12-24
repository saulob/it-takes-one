#!/usr/bin/env python3
"""Developer tool: composes assets/launcher/header-art.png, the launcher's header picture, from drawn pieces and the paper note
of the project's title logo. Needs Pillow and numpy; the launcher itself ships the finished PNG."""
from __future__ import annotations

import argparse
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
LOGO = ROOT / "assets" / "title_screen" / "it_takes_one_logo.png"
OUTPUT = ROOT / "assets" / "launcher" / "header-art.png"
WIDTH, HEIGHT = 3840, 432
FADE_START, FADE_END = 0.24, 0.55
SUPER = 3

RED, DEEP_RED, BROWN = (190, 46, 32), (133, 28, 20), (103, 48, 22)
YELLOW, CREAM, PENCIL_GREY = (255, 201, 46), (255, 246, 214), (72, 66, 66)

# The note in the logo artwork: its box and, inside it, the torn outline of the paper with its three pieces of tape.
NOTE_BOX = (540, 1040, 2420, 1696)
NOTE_OUTLINE = [(88, 160), (170, 147), (250, 150), (330, 128), (420, 120), (620, 113), (795, 118), (793, 73), (1090, 66), (1112, 118), (1180, 93), (1300, 76), (1380, 64),
                (1450, 42), (1550, 32), (1700, 18), (1786, 14), (1797, 165), (1846, 151), (1866, 433), (1815, 424), (1823, 545), (1700, 560), (1550, 575), (1400, 600),
                (1250, 614), (1100, 601), (900, 600), (750, 620), (600, 640), (520, 649), (420, 638), (300, 645), (118, 648), (112, 554), (68, 551), (28, 270), (93, 236)]

rng = np.random.default_rng(7)


def noise(width: int, height: int, cell_x: float, cell_y: float) -> np.ndarray:
    """Smooth noise from -1 to 1 with features of the given size."""
    small = rng.random((max(2, int(height / cell_y) + 2), max(2, int(width / cell_x) + 2))).astype(np.float32)
    return np.asarray(Image.fromarray(small, "F").resize((width, height), Image.BICUBIC)) * 2 - 1


def rgba(colour: np.ndarray, alpha: np.ndarray | Image.Image) -> Image.Image:
    image = Image.fromarray(np.clip(colour, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    image.putalpha(alpha if isinstance(alpha, Image.Image) else Image.fromarray(np.clip(alpha, 0, 255).astype(np.uint8), "L"))
    return image


def flat(width: int, height: int, colour: tuple[int, int, int]) -> np.ndarray:
    return np.full((height, width, 3), colour, np.float32)


def mask_of(size: tuple[int, int], paint) -> Image.Image:
    """An antialiased mask: `paint` draws on a canvas SUPER times as large, in the coordinates of the result."""
    canvas = Image.new("L", (size[0] * SUPER, size[1] * SUPER), 0)
    draw = ImageDraw.Draw(canvas)
    paint(draw, lambda points: [(x * SUPER, y * SUPER) for x, y in points])
    return canvas.resize(size, Image.LANCZOS)


def place(base: Image.Image, piece: Image.Image, centre: tuple[float, float], angle: float = 0.0, shadow: float = 0.34,
          drop: tuple[int, int] = (9, 15), blur: float = 11.0) -> None:
    if angle:
        piece = piece.rotate(angle, Image.BICUBIC, expand=True)
    x, y = round(centre[0] - piece.width / 2), round(centre[1] - piece.height / 2)
    if shadow:
        margin = int(blur * 3)
        under = Image.new("L", (piece.width + margin * 2, piece.height + margin * 2), 0)
        under.paste(piece.getchannel("A"), (margin, margin))
        under = under.filter(ImageFilter.GaussianBlur(blur)).point(lambda a: int(a * shadow))
        cast = Image.new("RGBA", under.size, (70, 32, 8, 0))
        cast.putalpha(under)
        base.alpha_composite(cast, (x - margin + drop[0], y - margin + drop[1])) if x - margin + drop[0] >= 0 and y - margin + drop[1] >= 0 else paste_clipped(
            base, cast, x - margin + drop[0], y - margin + drop[1])
    paste_clipped(base, piece, x, y)


def paste_clipped(base: Image.Image, piece: Image.Image, x: int, y: int) -> None:
    left, top = max(0, -x), max(0, -y)
    right, bottom = min(piece.width, base.width - x), min(piece.height, base.height - y)
    if right > left and bottom > top:
        base.alpha_composite(piece.crop((left, top, right, bottom)), (x + left, y + top))


def bevel(mask: Image.Image, colour: np.ndarray, depth: float = 5.0, strength: float = 1.0) -> Image.Image:
    """Lights the piece from the upper left, so that it reads as a solid thing lying on the table."""
    height = np.asarray(mask.filter(ImageFilter.GaussianBlur(depth)), np.float32) / 255
    dy, dx = np.gradient(height)
    light = np.clip((dx + dy) * depth * 2.2, -1, 1)[..., None] * strength
    colour = np.where(light > 0, colour + (255 - colour) * light * 0.55, colour * (1 + light * 0.5))
    return rgba(colour, mask)


def wood() -> Image.Image:
    colour = flat(WIDTH, HEIGHT, (0, 0, 0))
    tones = [(226, 160, 74), (236, 173, 84), (214, 146, 66)]
    edges = [0, 140, 292, HEIGHT]
    for index, tone in enumerate(tones):
        top, bottom = edges[index], edges[index + 1]
        rows = bottom - top
        wave = noise(WIDTH, rows, 620, 60) * 9
        ys = np.arange(rows, dtype=np.float32)[:, None] + wave
        grain = np.sin(ys * 0.36 + noise(WIDTH, rows, 900, 34) * 5.0)
        fine = noise(WIDTH, rows, 90, 2.4)
        shade = 1 + 0.055 * grain + 0.05 * fine + 0.045 * noise(WIDTH, rows, 420, 90)
        colour[top:bottom] = np.asarray(tone, np.float32) * shade[..., None]
        colour[top:top + 3] = np.minimum(colour[top:top + 3] * 1.16, 255)
        colour[bottom - 4:bottom] *= 0.72
    x = np.linspace(0, 1, WIDTH, dtype=np.float32)[None, :]
    y = np.linspace(0, 1, HEIGHT, dtype=np.float32)[:, None]
    glow = np.exp(-(((x - 0.86) / 0.22) ** 2 + ((y - 0.05) / 0.75) ** 2))[..., None]
    colour += (np.asarray((255, 232, 160), np.float32) - colour) * glow * 0.42
    colour *= (1 - 0.14 * np.clip((y - 0.6) / 0.4, 0, 1))[..., None]
    return rgba(colour, np.full((HEIGHT, WIDTH), 255, np.float32))


def paper(width: int, height: int, lined: bool = True, tone: tuple[int, int, int] = (250, 244, 227)) -> Image.Image:
    colour = flat(width, height, tone) * (1 + 0.025 * noise(width, height, 110, 80) + 0.018 * noise(width, height, 24, 24) + 0.012 * noise(width, height, 2, 2))[..., None]
    image = rgba(colour, np.full((height, width), 255, np.float32))
    if lined:
        draw = ImageDraw.Draw(image)
        for y in range(62, height - 20, 46):
            draw.line([(0, y), (width, y)], fill=(108, 150, 190, 255), width=3)
        draw.line([(66, 0), (66, height)], fill=(214, 104, 112, 255), width=3)

    def torn(side: float, across: bool) -> list[tuple[float, float]]:
        steps = range(0, (width if across else height) + 1, 11)
        return [(step, side + rng.uniform(-3.5, 3.5)) if across else (side + rng.uniform(-1.2, 1.2), step) for step in steps]

    outline = torn(8, True) + torn(width - 4, False) + torn(height - 8, True)[::-1] + torn(4, False)[::-1]
    image.putalpha(mask_of((width, height), lambda draw, at: draw.polygon(at(outline), fill=255)))
    return image


def tape(width: int, height: int) -> Image.Image:
    colour = flat(width, height, (246, 226, 168)) * (1 + 0.06 * noise(width, height, 9, 40) + 0.03 * noise(width, height, 2, 2))[..., None]
    left = [(rng.uniform(1, 9), y) for y in range(0, height + 1, 7)]
    right = [(width - rng.uniform(1, 9), y) for y in range(height, -1, -7)]
    mask = mask_of((width, height), lambda draw, at: draw.polygon(at(left[::1] + right), fill=255))
    return rgba(colour, mask.point(lambda a: int(a * 0.8)))


def strokes(draw: ImageDraw.ImageDraw, points: list[tuple[float, float]], width: float, colour: tuple[int, int, int], passes: int = 3) -> None:
    """A hand's line: the path gone over a few times, each a little off."""
    for _ in range(passes):
        path = []
        for start, end in zip(points, points[1:]):
            length = math.dist(start, end)
            for step in range(max(2, int(length / 9))):
                part = step / max(2, int(length / 9))
                path.append(((start[0] + (end[0] - start[0]) * part + rng.uniform(-1.4, 1.4)) * SUPER,
                             (start[1] + (end[1] - start[1]) * part + rng.uniform(-1.4, 1.4)) * SUPER))
        path.append((points[-1][0] * SUPER, points[-1][1] * SUPER))
        draw.line(path, fill=(*colour, 170), width=round(width * SUPER), joint="curve")


def ellipse(cx: float, cy: float, rx: float, ry: float, start: float = 0, end: float = 390) -> list[tuple[float, float]]:
    return [(cx + rx * math.cos(math.radians(a)), cy + ry * math.sin(math.radians(a))) for a in np.linspace(start, end, 34)]


def drawing() -> Image.Image:
    """A child's pencil drawing: one player hand in hand with a companion who is only dashes."""
    width, height = 640, 390
    sheet = paper(width, height)
    pencil = Image.new("RGBA", (width * SUPER, height * SUPER), (0, 0, 0, 0))
    draw = ImageDraw.Draw(pencil)

    def child(x: float, colour: tuple[int, int, int], dashed: bool) -> None:
        lines = [ellipse(x, 122, 44, 42), [(x, 166), (x, 258)], [(x, 258), (x - 36, 330)], [(x, 258), (x + 36, 330)],
                 [(x, 192), (x - 62, 232)], [(x, 192), (x + 62, 232)]]
        for line in lines:
            if not dashed:
                strokes(draw, line, 6.5, colour)
                continue
            dense = [(a[0] + (b[0] - a[0]) * t / 12, a[1] + (b[1] - a[1]) * t / 12) for a, b in zip(line, line[1:]) for t in range(12)] + [line[-1]]
            run, piece = 0.0, [dense[0]]
            for a, b in zip(dense, dense[1:]):
                run += math.dist(a, b)
                if run % 30 < 18:
                    piece.append(b)
                elif len(piece) > 1:
                    strokes(draw, piece, 6.5, colour, 2)
                    piece = [b]
                else:
                    piece = [b]
            if len(piece) > 1:
                strokes(draw, piece, 6.5, colour, 2)
        for eye in (-15, 15):
            strokes(draw, ellipse(x + eye, 112, 3.5, 4.5), 5, colour, 2)
        strokes(draw, ellipse(x, 126, 21, 17, 25, 155), 5, colour, 2)

    child(232, PENCIL_GREY, False)
    child(356, RED, True)
    strokes(draw, [(503 + 2.6 * 16 * math.sin(t) ** 3, 66 - 2.6 * (13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)))
                   for t in np.linspace(0, math.tau, 40)], 5.5, RED)
    strokes(draw, [(104, 340), (250, 332), (400, 341), (570, 330)], 5, PENCIL_GREY, 2)
    strokes(draw, ellipse(128, 70, 24, 24), 5, (206, 140, 20))
    for a in range(0, 360, 45):
        ray = math.radians(a)
        strokes(draw, [(128 + 34 * math.cos(ray), 70 + 34 * math.sin(ray)), (128 + 52 * math.cos(ray), 70 + 52 * math.sin(ray))], 4.5, (206, 140, 20), 2)
    sheet.alpha_composite(pencil.resize((width, height), Image.LANCZOS))
    return sheet


def note() -> Image.Image:
    crop = Image.open(LOGO).convert("RGB").crop(NOTE_BOX)
    pixels = np.asarray(crop, np.float32)
    outline = Image.new("L", crop.size, 0)
    ImageDraw.Draw(outline).polygon(NOTE_OUTLINE, fill=255)
    core = np.asarray(outline.filter(ImageFilter.MinFilter(25))) > 0
    band = np.asarray(outline.filter(ImageFilter.MaxFilter(9))) > 0
    paperish = (pixels @ np.asarray((0.299, 0.587, 0.114), np.float32) > 158) & (pixels.max(2) - pixels.min(2) < 78)
    mask = Image.fromarray(((core | (band & paperish)) * 255).astype(np.uint8), "L").filter(ImageFilter.MedianFilter(5))
    image = crop.convert("RGBA")
    image.putalpha(mask.filter(ImageFilter.GaussianBlur(1.0)))
    return image.crop(image.getchannel("A").getbbox())


def button(radius: int, face: tuple[int, int, int], rim: tuple[int, int, int], thread: tuple[int, int, int]) -> Image.Image:
    size = radius * 2 + 8
    c = size / 2

    def disc(r: float) -> Image.Image:
        return mask_of((size, size), lambda draw, at: draw.ellipse([*at([(c - r, c - r)])[0], *at([(c + r, c + r)])[0]], fill=255))

    speckle = (1 + 0.04 * noise(size, size, 14, 14))[..., None]
    piece = bevel(disc(radius), flat(size, size, face) * speckle, radius * 0.09)
    ring = ImageChops.subtract(disc(radius * 0.76), disc(radius * 0.66))
    piece.alpha_composite(rgba(flat(size, size, rim), ring.filter(ImageFilter.GaussianBlur(1.2))))
    piece.alpha_composite(bevel(disc(radius * 0.64), flat(size, size, face) * speckle * 0.94, radius * 0.06, -0.55))
    holes = [(c + dx * radius * 0.23, c + dy * radius * 0.23) for dx in (-1, 1) for dy in (-1, 1)]

    def draw_holes(draw, at) -> None:
        for hole in holes:
            r = radius * 0.115
            draw.ellipse([*at([(hole[0] - r, hole[1] - r)])[0], *at([(hole[0] + r, hole[1] + r)])[0]], fill=255)

    piece.alpha_composite(rgba(flat(size, size, tuple(v // 3 for v in rim)), mask_of((size, size), draw_holes)))
    for first, second in ((holes[0], holes[3]), (holes[1], holes[2])):
        def stitch(draw, at, a=first, b=second) -> None:
            draw.line(at([a, b]), fill=255, width=round(radius * 0.11 * SUPER))
            for end in (a, b):
                r = radius * 0.055
                draw.ellipse([*at([(end[0] - r, end[1] - r)])[0], *at([(end[0] + r, end[1] + r)])[0]], fill=255)

        place(piece, bevel(mask_of((size, size), stitch), flat(size, size, thread), 2.5), (c, c), shadow=0.4, drop=(2, 3), blur=2.5)
    return piece


def gear(radius: int, teeth: int, face: tuple[int, int, int]) -> Image.Image:
    size = int(radius * 2.5)
    c = size / 2
    outline = []
    for tooth in range(teeth):
        for part, reach in ((0.0, 1.0), (0.12, 1.2), (0.42, 1.2), (0.54, 1.0), (0.77, 0.98)):
            a = math.tau * (tooth + part) / teeth
            outline.append((c + radius * reach * math.cos(a), c + radius * reach * math.sin(a)))

    def paint(draw, at) -> None:
        draw.polygon(at(outline), fill=255)
        r = radius * 0.2
        draw.ellipse([*at([(c - r, c - r)])[0], *at([(c + r, c + r)])[0]], fill=0)
        for spoke in range(5):
            a = math.tau * spoke / 5 + 0.4
            x, y, r = c + radius * 0.57 * math.cos(a), c + radius * 0.57 * math.sin(a), radius * 0.17
            draw.ellipse([*at([(x - r, y - r)])[0], *at([(x + r, y + r)])[0]], fill=0)

    rings = np.hypot(*np.meshgrid(np.arange(size) - c * 0.7, np.arange(size) - c * 1.5)).astype(np.float32)
    grain = 1 + 0.07 * np.sin(rings * 0.3 + noise(size, size, 40, 40) * 2.4) + 0.04 * noise(size, size, 50, 3)
    return bevel(mask_of((size, size), paint), flat(size, size, face) * grain[..., None], 6.0)


def pencil(length: int, thick: int) -> Image.Image:
    width, height = length, thick + 8
    top, bottom, mid = 4.0, 4.0 + thick, 4.0 + thick / 2
    wood_end, lead_end, band, rubber = length - thick * 0.45, length - 2, thick * 1.5, thick * 0.75

    def shape(points) -> Image.Image:
        return mask_of((width, height), lambda draw, at: draw.polygon(at(points), fill=255))

    shade = np.ones((height, width), np.float32)
    shade[: int(top + thick * 0.3)] = 1.16
    shade[int(top + thick * 0.68):] = 0.8

    def part(points, colour) -> Image.Image:
        return rgba(flat(width, height, colour) * shade[..., None], shape(points))

    body_end = wood_end - thick * 1.2
    piece = part([(band, top), (body_end, top), (body_end + thick * 0.25, mid), (body_end, bottom), (band, bottom)], (250, 184, 28))
    piece.alpha_composite(part([(body_end, top), (wood_end, mid - thick * 0.14), (wood_end, mid + thick * 0.14), (body_end, bottom), (body_end + thick * 0.25, mid)], (233, 190, 130)))
    piece.alpha_composite(part([(wood_end, mid - thick * 0.14), (lead_end, mid), (wood_end, mid + thick * 0.14)], (60, 54, 56)))
    piece.alpha_composite(part([(rubber, top), (band, top), (band, bottom), (rubber, bottom)], (196, 190, 178)))
    piece.alpha_composite(part([(9, top), (rubber, top), (rubber, bottom), (9, bottom), (2, bottom - 9), (2, top + 9)], (226, 108, 98)))
    draw = ImageDraw.Draw(piece)
    for x in np.linspace(rubber + 7, band - 7, 3):
        draw.line([(x, top + 2), (x, bottom - 2)], fill=(140, 132, 120, 255), width=4)
    return piece


def bezier(points: list[tuple[float, float]], steps: int = 500) -> list[tuple[float, float]]:
    out = []
    for i in range(steps + 1):
        t = i / steps
        level = points
        while len(level) > 1:
            level = [(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(level, level[1:])]
        out.append(level[0])
    return out


def stitches(base: Image.Image, path: list[tuple[float, float]], colour: tuple[int, int, int], dash: float = 34, gap: float = 22) -> None:
    def paint(draw, at) -> None:
        run, piece = 0.0, [path[0]]
        for a, b in zip(path, path[1:]):
            run += math.dist(a, b)
            if run % (dash + gap) < dash:
                piece.append(b)
                continue
            if len(piece) > 2:
                draw.line(at(piece), fill=255, width=11 * SUPER, joint="curve")
                for end in (piece[0], piece[-1]):
                    draw.ellipse([*at([(end[0] - 5.5, end[1] - 5.5)])[0], *at([(end[0] + 5.5, end[1] + 5.5)])[0]], fill=255)
            piece = [b]

    place(base, bevel(mask_of(base.size, paint), flat(*base.size, colour), 3.0), (WIDTH / 2, HEIGHT / 2), shadow=0.4, drop=(3, 6), blur=4)


def compose() -> Image.Image:
    art = wood()
    stitches(art, bezier([(1120, 330), (1480, 120), (1720, 470), (2080, 310)]) + bezier([(2080, 310), (2230, 240), (2250, 190), (2330, 180)])[1:], RED)

    place(art, gear(150, 12, (176, 104, 46)), (1985, 432), 8)
    sheet = drawing()
    place(art, sheet, (2395, 238), 3.5)
    place(art, tape(168, 58), (2108, 74), 38, shadow=0.18, drop=(2, 4), blur=4)
    place(art, tape(168, 58), (2682, 56), -34, shadow=0.18, drop=(2, 4), blur=4)

    place(art, gear(118, 10, (204, 128, 56)), (2905, 34), -6)
    place(art, gear(72, 9, (150, 84, 38)), (3098, 92), 12)
    place(art, button(98, RED, DEEP_RED, CREAM), (2845, 292), 14, drop=(10, 17))
    place(art, button(56, YELLOW, (205, 130, 20), BROWN), (1800, 112), -22)

    paper_note = note()
    paper_note = paper_note.resize((round(paper_note.width * 0.47), round(paper_note.height * 0.47)), Image.LANCZOS)
    place(art, paper_note, (3395, 214), 4.0, shadow=0.45, drop=(12, 20), blur=15)

    place(art, pencil(660, 46), (2790, 378), 7, shadow=0.42)
    place(art, button(44, (83, 132, 150), (48, 90, 108), CREAM), (3790, 372), 30)
    place(art, button(34, CREAM, (196, 160, 104), RED), (3762, 62), -12)

    ramp = np.clip((np.linspace(0, 1, WIDTH, dtype=np.float32) - FADE_START) / (FADE_END - FADE_START), 0, 1)
    ramp = ramp * ramp * (3 - 2 * ramp)
    alpha = np.asarray(art.getchannel("A"), np.float32) * ramp[None, :]
    art.putalpha(Image.fromarray(np.rint(alpha).astype(np.uint8), "L"))
    # Colour under a clear pixel only makes the file larger.
    pixels = np.array(art)
    pixels[pixels[..., 3] == 0] = 0
    return Image.fromarray(pixels, "RGBA")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUTPUT)
    args = parser.parse_args(argv)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    compose().save(args.out, optimize=True)
    print(f"{args.out}: {WIDTH}x{HEIGHT}, {args.out.stat().st_size / 1024:.0f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
