"""The bug report notice stays inside its box: the shipped layout and paint functions, checked against the font's own advance widths.

This is geometry, not a rendering: how the engine rasterizes the text is only seen in game.
"""
import struct
import unittest
from types import SimpleNamespace

from as_subset import Array, Text, constants, enums, load, Names
from helpers import ROOT

import install_profile
import mechanism_catalog
import ue_assets
from helpers import REAL_GAME

SCRIPTS = ROOT / "mod" / "Script" / "ItTakesOne"
TEXT, HUD, REPORT = ((SCRIPTS / f"{name}.as").read_text(encoding="utf-8") for name in ("ItoText", "ItoHud", "ItoReport"))
FONT = "Engine/Content/EngineFonts/Faces/RobotoBold.ufont"
UNITS_PER_EM = 2048
# The font's own advances of the printable ASCII characters.
ADVANCES = (510,557,832,1219,1216,1513,1346,442,711,713,857,1117,528,892,596,825,1175,1175,1175,1175,1175,1175,1175,1175,1175,1175,582,562,1043,1181,1058,1021,1817,1303,1305,1303,1355,1139,1139,1364,1445,601,1137,1305,1138,1782,1445,1409,1305,1441,1305,1266,1175,1407,1303,1804,1303,1303,1163,570,863,570,896,914,678,1100,1156,1056,1156,1071,714,1156,1156,547,543,1097,547,1772,1156,1156,1156,1156,721,1056,713,1156,1046,1507,1046,1046,1046,676,519,676,1327)
ADVANCE = dict(zip(map(chr, range(32, 127)), ADVANCES))
LINE = str(constants(REPORT)["LauncherLine"])
NOTICES = (("Bug report captured", LINE, "ITO-EU38TL"), ("Bug report captured without a screenshot", LINE, "ITO-WWWWWW"),
           ("Unable to capture bug report", "Reason: the game is paused or a menu is open", ""))
SCREENS = ((1280, 720), (1280, 800), (1920, 1080), (2560, 1440), (3840, 2160), (2560, 1080), (3440, 1440), (5120, 1440))
SCALES = (1.0, 1.5, 2.25)


STRING = SimpleNamespace(GetCharacterAsNumber=lambda text, index: ord(text[index]))


def pixels(text, size, scale, hinted):
    """Slate sizes are points at 96 DPI; a hinted glyph advances whole pixels."""
    em = size * 96.0 / 72.0 * scale
    widths = (ADVANCE[c] * em / UNITS_PER_EM for c in text)
    return sum(map(round, widths)) if hinted else sum(widths)


def draw(notice, width, height, hud=HUD):
    """The boxes and text lines the shipped paint functions ask for on a canvas of that size, in Slate units."""
    boxes, lines = [], []
    text_rules, namespace = load(TEXT, ["Unit", "PointSize", "MeasureWidth", "LineHeight", "Wrap", "EstimateWidth"], Names("ItoText", enums(TEXT)),
                                 {"FMath": SimpleNamespace(Min=min, Max=max, RoundToInt=lambda v: int(v + 0.5)), "String": STRING})
    ito_text = SimpleNamespace(**text_rules, Box=lambda _c, x, y, w, h, _color: boxes.append((x, y, w, h)),
                               Draw=lambda _c, value, at, size, _color: lines.append((str(value), at[0], at[1], size)) if value else None)
    names = ["NoticeInset", "NoticeWidth", "NoticeLines", "NoticeStep", "NoticeHeight", "PaintNotice", "PaintNoticeText"]
    functions, _ = load(hud, names, Names("ItoHud", enums(hud)), {
        "FMath": SimpleNamespace(Min=min, Max=max), "ItoText": ito_text, "FVector2D": lambda x, y: (x, y), "FLinearColor": lambda *a: None,
        "Size": SimpleNamespace(X=width, Y=height)})
    report = SimpleNamespace(NoticeTitle=Text(notice[0]), NoticeText=Text(notice[1]), NoticeId=Text(notice[2]))
    unit = text_rules["Unit"](SimpleNamespace(X=width, Y=height))
    functions["PaintNotice"](None, report, unit)
    functions["PaintNoticeText"](None, report, unit)
    return unit, boxes, lines


def problems(notice, screen, scale, hud=HUD):
    width, height = screen[0] / scale, screen[1] / scale
    unit, boxes, lines = draw(notice, width, height, hud)
    x, y, box, tall = boxes[1]
    found = []
    if x < 0 or x + box > width or y + tall > height:
        found.append("the box leaves the screen")
    for hinted in (False, True):
        for value, left, top, size in lines:
            margin = (left - x) * scale
            right = (x + box - left) * scale - pixels(value, size, scale, hinted)
            # Hinting moves every glyph by up to half a pixel, so only the exact widths promise equal margins.
            # A screen too narrow for the smallest font only promises that the text stays inside.
            if right < ((margin * 0.5 if width >= 800 else 0.0) if hinted else margin - 1.0):
                found.append(f"{value!r}: right margin {right:.1f} of {margin:.1f}")
    for (_, _, top, size), (_, _, below, _) in zip(lines, lines[1:]):
        if top + size * 96.0 / 72.0 * 1.17 > below + 0.01:
            found.append("lines overlap")
    if lines[-1][2] + lines[-1][3] * 96.0 / 72.0 * 1.17 > y + tall + 0.01:
        found.append("the last line leaves the box")
    if " ".join(line[0] for line in lines) != " ".join(part for part in notice if part):
        found.append("text lost or cut")
    if width >= 800 and len(lines) != len([part for part in notice if part]):
        found.append("wrapped where there is room")
    return found


class ToastTests(unittest.TestCase):
    def test_the_reported_overflow(self):
        """The estimate of 0.55 em a character gave the long line 554 units; the font needs 601."""
        estimate = len(LINE) * 16 * 0.55
        real = pixels(LINE, 16, 1.0, False)
        self.assertAlmostEqual(estimate, 554.4, delta=0.1)
        self.assertAlmostEqual(real, 601.1, delta=0.5)
        self.assertAlmostEqual(22 + real - (estimate + 44), 24.7, delta=0.6, msg="units past the right edge of the old box")

    def test_the_new_box_holds_the_text_with_equal_margins(self):
        _, boxes, lines = draw(NOTICES[0], 1920, 1080)
        x, _, width, height = boxes[1]
        widest = max(pixels(value, size, 1.0, False) for value, _, _, size in lines)
        self.assertEqual({line[1] - x for line in lines}, {24.0})
        self.assertAlmostEqual(width - widest, 48.0, delta=0.6)
        self.assertAlmostEqual(width, 649.0, delta=1.0)
        self.assertEqual(height, 118.0)
        self.assertAlmostEqual(width * 900 / 1080, 541.0, delta=1.0)

    def test_every_notice_fits_every_screen_and_scale(self):
        for notice in NOTICES:
            for screen in SCREENS:
                for scale in SCALES:
                    with self.subTest(notice=notice[0], screen=screen, scale=scale):
                        self.assertEqual(problems(notice, screen, scale), [])

    def test_a_narrow_screen_wraps_and_grows(self):
        for notice in NOTICES:
            for screen in ((320, 720), (240, 900)):
                with self.subTest(notice=notice[0], screen=screen):
                    self.assertEqual(problems(notice, screen, 1.0), [])
                    _, boxes, lines = draw(notice, *screen)
                    self.assertLessEqual(boxes[1][2], screen[0])
                    if screen[0] == 240:
                        self.assertGreater(len(lines), len([part for part in notice if part]))
                        self.assertGreater(boxes[1][3], draw(notice, 1920, 1080)[1][1][3] * min(screen[1] / 1080, screen[0] / 1280))

    def test_the_title_and_id_keep_their_size_and_order(self):
        _, _, lines = draw(NOTICES[0], 1920, 1080)
        self.assertEqual([(value, size, top) for value, _, top, size in lines],
                         [(NOTICES[0][0], 20, 74.0), (LINE, 16, 110.0), ("ITO-EU38TL", 16, 140.0)])

    def test_the_measure_matches_the_font(self):
        rules, _ = load(TEXT, ["MeasureWidth"], Names("ItoText", enums(TEXT)), {"String": STRING})
        for text in (*NOTICES[0], "WMmil.@", "ito-eu38tl"):
            self.assertAlmostEqual(rules["MeasureWidth"](text, 16), pixels(text, 16, 1.0, False), delta=0.6, msg=text)

    def test_the_old_width_and_other_breaks_are_noticed(self):
        breaks = (("ItoText::MeasureWidth(Report.NoticeText, Body)", "ItoText::EstimateWidth(Report.NoticeText, Body)"),
                  ("Widest + 2.f * NoticeInset(U),", "Widest + NoticeInset(U),"),
                  ("return FMath::Max(Step * U, ItoText::LineHeight(ItoText::PointSize(Points, U)));", "return Step * U;"),
                  ("Size.X - 2.f * NoticeMargin * U);", "100000.f);"))
        caught = 0
        for old, new in breaks:
            self.assertEqual(HUD.count(old), 1, old)
            broken = HUD.replace(old, new)
            if "EstimateWidth" in new:
                broken = broken.replace("Widest = FMath::Max(Widest, ItoText::MeasureWidth(Report.NoticeId, Body));", "")
            caught += any(problems(notice, screen, scale, broken) for notice in NOTICES
                          for screen, scale in (((1280, 720), 1.0), ((1280, 720), 2.25), ((240, 900), 1.0)))
        print(f"counterproofs: {caught} of {len(breaks)} detected")
        self.assertEqual(caught, len(breaks))

    @unittest.skipUnless((REAL_GAME / install_profile.EXE).is_file(), "game not installed")
    def test_the_advances_are_those_of_the_games_font(self):
        data = None
        for path in ue_assets.mounted(REAL_GAME / mechanism_catalog.PAK_DIR):
            pak = ue_assets.Pak(path)
            try:
                if FONT in pak.files:
                    data = pak.read(FONT)
                    break
            finally:
                pak.close()
        self.assertIsNotNone(data)
        word = lambda at: struct.unpack_from(">H", data, at)[0]
        tables = {data[at:at + 4]: struct.unpack_from(">I", data, at + 8)[0] for at in range(12, 12 + 16 * word(4), 16)}
        cmap = tables[b"cmap"]
        offsets = (cmap + struct.unpack_from(">I", data, cmap + 8 + 8 * i)[0] for i in range(word(cmap + 2)))
        sub = next(at for at in offsets if word(at) == 4)
        segments = word(sub + 6) // 2

        def glyph(code):
            for i in range(segments):
                end, start = word(sub + 14 + 2 * i), word(sub + 16 + 2 * segments + 2 * i)
                if start <= code <= end:
                    delta, at = word(sub + 16 + 4 * segments + 2 * i), sub + 16 + 6 * segments + 2 * i
                    return (code + delta if not word(at) else word(at + word(at) + 2 * (code - start)) + delta) & 0xFFFF
            return 0
        metrics = word(tables[b"hhea"] + 34)
        found = tuple(word(tables[b"hmtx"] + 4 * min(glyph(ord(c)), metrics - 1)) for c in ADVANCE)
        self.assertEqual((word(tables[b"head"] + 18), found), (UNITS_PER_EM, ADVANCES))


if __name__ == "__main__":
    unittest.main()
