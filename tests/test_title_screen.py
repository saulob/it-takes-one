"""The title screen's logo: the images, the cooked textures made from them, the installed pak and, read only, the game's own widget."""
import os
import struct
import unittest
import zlib

from helpers import REAL_GAME, ROOT, common, install_profile, prepare_game
from launcher_setup import PAK, LauncherCase, backend

import make_title_logo as maker
import overlay
import package_launcher
import title_screen
import ue_assets

MOD = ROOT / "mod"
MANIFEST = common.read_json(MOD / "manifest.json")
FOLDER = "Nuts/Content/GUI/MainMenu/"
LOGO, BORDER = f"{FOLDER}Textures/SplashScreen", f"{FOLDER}Textures/SplashScreen_Border"
SIZE = (2048, 1024)
RESOLUTIONS = ((1280, 720), (1920, 1080), (2560, 1440), (3840, 2160), (2560, 1080), (3440, 1440), (5120, 1440))


def cooked(kind, width, height, package, fill=7):
    """A texture as the engine cooks it: properties, platform data with one inline mip, trailer."""
    size = width * height // 16 * title_screen.FORMATS[kind][1]
    name = kind.encode() + b"\0"
    head = b"properties" + struct.pack("<4i", width, height, 1, len(name)) + name
    start = len(head) + 32
    head += struct.pack("<3iI2iq", 0, 1, 1, 0x48, size, size, len(package) + start)
    return head + bytes([fill]) * size + struct.pack("<3i", width, height, 1) + bytes(12) + title_screen.PACKAGE_TAG


def bounds(alpha, limit):
    solid = bytes(value >= limit for value in range(256))
    return maker.bounds(alpha.translate(solid), *SIZE)


def decode_bc4(width, data):
    out = bytearray(len(data) * 2)
    for index in range(len(data) // 8):
        high, low = data[index * 8], data[index * 8 + 1]
        bits = int.from_bytes(data[index * 8 + 2:index * 8 + 8], "little")
        palette = [high, low] + ([((7 - n) * high + n * low) // 7 for n in range(1, 7)] if high > low else [((5 - n) * high + n * low) // 5 for n in range(1, 5)] + [0, 255])
        row, column = divmod(index, width // 4)
        for pixel in range(16):
            out[(row * 4 + pixel // 4) * width + column * 4 + pixel % 4] = palette[bits >> 3 * pixel & 7]
    return bytes(out)


class PngTests(unittest.TestCase):
    PIXELS = bytes((x * 7 + y * 13 + c * 50) & 255 for y in range(6) for x in range(5) for c in range(4))

    def filtered(self, kind):
        """The same image with one PNG filter on every row."""
        stride, raw = 20, b""
        for y in range(6):
            line, above = self.PIXELS[y * stride:(y + 1) * stride], self.PIXELS[(y - 1) * stride:y * stride] if y else bytes(stride)
            out = bytearray()
            for i, value in enumerate(line):
                a, b, c = (line[i - 4], above[i], above[i - 4]) if i >= 4 else (0, above[i], 0)
                distance = [(abs(a + b - c - other), order) for order, other in enumerate((a, b, c))]
                out.append((value - (0, a, b, (a + b) // 2, (a, b, c)[min(distance)[1]])[kind]) & 255)
            raw += bytes([kind]) + out
        body = zlib.compress(raw)
        plain = title_screen.write_png(5, 6, 4, self.PIXELS)
        return plain[:33] + struct.pack(">I", len(body)) + b"IDAT" + body + bytes(4) + plain[-12:]

    def test_every_filter_gives_the_same_pixels(self):
        for kind in range(5):
            with self.subTest(kind):
                self.assertEqual(title_screen.read_png(self.filtered(kind)), (5, 6, 4, self.PIXELS))

    def test_what_is_written_is_read_back(self):
        for channels in (1, 4):
            pixels = self.PIXELS[:30 * channels]
            self.assertEqual(title_screen.read_png(title_screen.write_png(5, 6, channels, pixels)), (5, 6, channels, pixels))

    def test_other_files_are_refused(self):
        good = title_screen.write_png(5, 6, 4, self.PIXELS)
        body = zlib.compress(bytes(21))
        for name, data in {"text": b"not an image at all, but long enough", "16-bit": good[:24] + b"\x10" + good[25:], "palette": good[:25] + b"\x03" + good[26:],
                           "short": good[:33] + struct.pack(">I", len(body)) + b"IDAT" + body + bytes(4) + good[-12:]}.items():
            with self.subTest(name), self.assertRaises(title_screen.TextureError):
                title_screen.read_png(data)


class EncodingTests(unittest.TestCase):
    def test_bgra(self):
        self.assertEqual(title_screen.encode_bgra(2, bytes((1, 2, 3, 4, 5, 6, 7, 8))), bytes((3, 2, 1, 4, 7, 6, 5, 8)))

    def test_bc4_stays_within_a_step_and_keeps_flat_areas(self):
        width = 64
        pixels = bytes((x * 4 + y) & 255 if x > 15 else 200 for y in range(16) for x in range(width))
        encoded = title_screen.encode_bc4(width, pixels)
        self.assertEqual(len(encoded), width * 16 // 2)
        decoded = decode_bc4(width, encoded)
        for index, (value, got) in enumerate(zip(pixels, decoded)):
            block = [pixels[(index // width // 4 * 4 + y) * width + index % width // 4 * 4 + x] for y in range(4) for x in range(4)]
            self.assertLessEqual(abs(value - got), (max(block) - min(block)) / 14 + 1)
        self.assertEqual({decoded[y * width + x] for y in range(16) for x in range(16)}, {200})

    def test_only_the_pixels_of_a_texture_change(self):
        package = b"header"
        for kind in title_screen.FORMATS:
            original = cooked(kind, 16, 8, package)
            size = 128 // 16 * title_screen.FORMATS[kind][1]
            changed = title_screen.replace_pixels(package, original, kind, 16, 8, bytes(size))
            self.assertEqual(len(changed), len(original))
            self.assertEqual(changed[:-28 - size] + changed[-28:], original[:-28 - size] + original[-28:])
            self.assertEqual(changed[-28 - size:-28], bytes(size))

    def test_a_texture_of_another_shape_is_refused(self):
        package, good = b"header", cooked("PF_BC4", 16, 8, b"header")
        cases = {"size": (package, good, "PF_BC4", 8, 8), "format": (package, good, "PF_B8G8R8A8", 16, 8), "moved": (b"longer header", good, "PF_BC4", 16, 8),
                 "cut": (package, good[:-1], "PF_BC4", 16, 8), "empty": (package, b"", "PF_BC4", 16, 8)}
        for name, arguments in cases.items():
            with self.subTest(name), self.assertRaises(title_screen.TextureError):
                title_screen.pixel_offset(*arguments)


class ImageTests(unittest.TestCase):
    """The images in mod/textures against the artwork they were made from."""

    @classmethod
    def setUpClass(cls):
        cls.source = maker.SOURCE.read_bytes()
        cls.made = maker.make(cls.source)
        cls.logo = title_screen.read_png((MOD / maker.LOGO).read_bytes())
        cls.glow = title_screen.read_png((MOD / maker.GLOW).read_bytes())
        cls.alpha = cls.logo[3][3::4]

    def test_format_and_resolution(self):
        self.assertEqual((self.logo[:3], self.glow[:3]), ((*SIZE, 4), (*SIZE, 1)))
        for entry in MANIFEST["textures"]:
            self.assertEqual(common.sha256_of(MOD / entry["image"]), entry["image_sha256"])

    def test_the_images_come_from_the_supplied_artwork(self):
        logo, glow, facts = self.made
        self.assertTrue(logo == self.logo[3] and glow == self.glow[3], "run tools/make_title_logo.py")
        self.assertGreater(facts["removed"], 0)

    def test_transparency_without_stray_pixels(self):
        self.assertEqual((min(self.alpha), max(self.alpha)), (0, 255))
        self.assertGreater(self.alpha.count(0), len(self.alpha) // 3)
        self.assertGreater(self.alpha.count(255), len(self.alpha) // 3)
        self.assertEqual(len(maker.components(self.alpha, SIZE[0])), 1)

    def test_the_proportions_are_kept_and_nothing_is_cut(self):
        width, height, _channels, pixels = title_screen.read_png(self.source)
        cleaned, _removed = maker.keep_largest(pixels[3::4], width)
        left, top, right, bottom = maker.bounds(cleaned, width, height)
        found = bounds(self.alpha, 1)
        self.assertAlmostEqual((found[2] - found[0]) / (found[3] - found[1]), (right - left) / (bottom - top), delta=0.005)
        self.assertLessEqual(found[2] - found[0], maker.BOX_WIDTH + 2)
        self.assertLessEqual(found[3] - found[1], maker.BOX_HEIGHT + 2)
        self.assertAlmostEqual((found[0] + found[2]) / 2, SIZE[0] / 2, delta=1)
        self.assertAlmostEqual((found[1] + found[3]) / 2, SIZE[1] / 2, delta=1)

    def test_the_screen_shows_the_colours_of_the_artwork(self):
        """The material's formula on the new textures, with its glow at the average, against patches all over the artwork."""
        width, height, _channels, source = title_screen.read_png(self.source)
        scale, reach, errors = self.made[2]["scale"], 6, []
        cleaned, _removed = maker.keep_largest(source[3::4], width)
        left, top, right, bottom = maker.bounds(cleaned, width, height)
        for y in range(40, height - 40, 60):
            for x in range(40, width - 40, 60):
                patch = [(y + dy) * width + x + dx for dy in range(-reach, reach + 1) for dx in range(-reach, reach + 1)]
                if any(source[4 * pixel + 3] != 255 for pixel in patch):
                    continue
                wanted = [sum(maker.LINEAR[source[4 * pixel + channel]] for pixel in patch) / len(patch) for channel in range(3)]
                column, row = (x + 0.5 - (left + right) / 2) * scale + 1023.5, (y + 0.5 - (top + bottom) / 2) * scale + 511.5
                near = round(reach * scale)
                spot = [(round(row) + dy) * SIZE[0] + round(column) + dx for dy in range(-near, near + 1) for dx in range(-near, near + 1)]
                shown = [sum(maker.LINEAR[self.logo[3][4 * pixel + channel]] for pixel in spot) / len(spot) for channel in range(3)]
                shown[0] += maker.GLOW_MEAN * sum(self.glow[3][pixel] for pixel in spot) / 255 / len(spot)
                errors += [maker.MATERIAL_GAIN * got - want for got, want in zip(shown, wanted)]
        self.assertGreater(len(errors), 900)
        self.assertLess(max(map(abs, errors)), 0.12)
        self.assertLess(sum(map(abs, errors)) / len(errors), 0.012)
        self.assertLess(abs(sum(errors) / len(errors)), 0.004)

    def test_no_dark_or_light_halo(self):
        """What the material shows of a faint edge pixel lies between the colours of the solid pixels beside it."""
        logo, alpha, width = self.logo[3], self.alpha, SIZE[0]
        around, seen = (-width - 1, -width, -width + 1, -1, 1, width - 1, width, width + 1), 0

        def shown(pixel, channel):
            return maker.MATERIAL_GAIN * maker.LINEAR[logo[4 * pixel + channel]] - (1 - alpha[pixel] / 255)
        for pixel in range(width + 1, len(alpha) - width - 1):
            if alpha[pixel] >= 128:
                continue
            solid = [pixel + step for step in around if alpha[pixel + step] >= 128]
            if not solid:
                continue
            seen += 1
            for channel in range(1, 3):
                beside = [shown(near, channel) for near in solid]
                self.assertLess(shown(pixel, channel), max(beside) + 0.03)
                if logo[4 * pixel + channel] < 255:
                    self.assertGreater(shown(pixel, channel), min(beside) - 0.03)
        self.assertGreater(seen, 3000)

    def test_the_glow_is_only_on_the_red_backing(self):
        logo, glow = self.logo[3], self.glow[3]
        self.assertGreater(max(glow), 200)
        self.assertEqual({max(glow[row * SIZE[0] + 860:(row + 1) * SIZE[0]]) for row in range(690, SIZE[1])}, {0}, "the paper and its writing stay still")
        lit = [pixel for pixel in range(0, len(glow), 7) if glow[pixel] > 40 and self.alpha[pixel] == 255]
        self.assertGreater(len(lit), 5000)
        for pixel in lit:
            red, green, blue = (maker.LINEAR[value] for value in logo[4 * pixel:4 * pixel + 3])
            self.assertLess(max(green, blue), 0.12 * (red + maker.GLOW_MEAN * glow[pixel] / 255) + 0.005)


class InstallationTests(LauncherCase):
    """The launcher's own installation on a synthetic game whose pak has cooked textures."""

    def setUp(self):
        super().setUp()
        self.addCleanup(super().tearDown)
        self.packages = {f"{LOGO}.uasset": b"logo package", f"{BORDER}.uasset": b"border package"}
        self.write_game({f"{LOGO}.uexp": cooked("PF_B8G8R8A8", 16, 8, b"logo package"), f"{BORDER}.uexp": cooked("PF_BC4", 16, 8, b"border package")})
        self.write_images(200)

    def tearDown(self):
        pass

    def write_game(self, textures):
        data = ue_assets.write_pak({**self.packages, **textures, "Nuts/Content/GUI/Other.uasset": b"another logo"})
        (self.game / PAK).write_bytes(data)

    def write_images(self, value):
        folder = self.setup.mod / "textures"
        folder.mkdir(exist_ok=True)
        (folder / "logo.png").write_bytes(title_screen.write_png(16, 8, 4, bytes((value, 10, 20, 255)) * 128))
        (folder / "glow.png").write_bytes(title_screen.write_png(16, 8, 1, bytes((9,)) * 128))
        manifest = common.read_json(self.setup.mod / "manifest.json")
        manifest["textures"] = [{"path": path, "image": f"textures/{image}", "image_sha256": common.sha256_of(folder / image), "format": kind}
                                for path, image, kind in ((LOGO, "logo.png", "PF_B8G8R8A8"), (BORDER, "glow.png", "PF_BC4"))]
        common.write_json(self.setup.mod / "manifest.json", manifest)

    def installed(self):
        pak = ue_assets.Pak(self.layout.overlay.pak)
        try:
            return {rel: pak.read(rel) for rel in pak.files}
        finally:
            pak.close()

    def original(self):
        pak = ue_assets.Pak(self.game / PAK)
        try:
            return {rel: pak.read(rel) for rel in pak.files}
        finally:
            pak.close()

    def test_the_logo_is_in_the_mods_pak_under_the_games_path(self):
        self.protect()
        self.install()
        files, original = self.installed(), self.original()
        replaced = {rel for rel in files if rel in original}
        self.assertEqual(replaced, {f"{path}.{kind}" for path in (LOGO, BORDER) for kind in ("uasset", "uexp")})
        self.assertEqual(files[f"{LOGO}.uasset"], original[f"{LOGO}.uasset"])
        self.assertIn(bytes((20, 10, 200, 255)) * 128, files[f"{LOGO}.uexp"])
        self.assertIn(bytes((9, 9, 0, 0, 0, 0, 0, 0)) * 8, files[f"{BORDER}.uexp"])
        self.assertTrue(self.layout.overlay.pak.name.endswith("_P.pak"), "the engine puts a _P pak before the game's own")
        self.assertEqual(self.layout.overlay.pak.parent, self.layout.saves / "Saved" / "Paks")

    def test_without_the_mod_the_original_screen_is_left(self):
        self.protect()
        before = self.original()
        self.install()
        self.assertEqual(self.original(), before)
        self.assertEqual([path.name for path in (self.game / "Nuts/Content/Paks").iterdir()], [os.path.basename(PAK)])
        self.assertNotIn(self.game, self.layout.overlay.pak.parents)

    def test_the_textures_of_a_patch_pak_of_the_game_are_the_ones_replaced(self):
        patched = {f"{LOGO}.uasset": b"patched package", f"{LOGO}.uexp": cooked("PF_B8G8R8A8", 16, 8, b"patched package")}
        (self.game / PAK).with_name("pakchunk0-WindowsNoEditor_0_P.pak").write_bytes(ue_assets.write_pak(patched))
        self.protect()
        self.install()
        self.assertEqual(self.installed()[f"{LOGO}.uasset"], b"patched package")

    def test_the_mods_pak_comes_before_every_pak_of_the_game(self):
        folder = self.temp / "order"
        folder.mkdir()
        expected = [overlay.PAK_NAME, "pakchunk0-WindowsNoEditor_9_P.pak", "pakchunk0-WindowsNoEditor_0_P.pak", "pakchunk0-WindowsNoEditor.pak"]
        for name in expected:
            (folder / name).touch()
        self.assertEqual([path.name for path in ue_assets.mounted(folder)], expected)

    def test_a_newer_logo_arrives_with_the_incremental_update(self):
        self.install()
        self.protect()
        before = self.installed()
        self.write_images(90)
        self.assertNotEqual(self.layout.overlay.read()["mod"], overlay.mod_digest())
        summary = backend.update(self.layout, self.log)
        self.assertEqual((summary["mode"], summary["added"], summary["updated"], summary["removed"]), ("update", 0, 1, 0))
        after = self.installed()
        self.assertEqual([rel for rel in after if after[rel] != before[rel]], [f"{LOGO}.uexp"])
        self.assertEqual(backend.update(self.layout, self.log)["mode"], "unchanged")

    def test_an_installation_from_before_the_logo_receives_it(self):
        manifest = self.setup.mod / "manifest.json"
        full = manifest.read_bytes()
        common.write_json(manifest, {key: value for key, value in common.read_json(manifest).items() if key != "textures"})
        self.install()
        self.assertNotIn(f"{LOGO}.uexp", self.installed())
        manifest.write_bytes(full)
        self.protect()
        self.assertEqual(backend.update(self.layout, self.log)["added"], 4)
        self.assertIn(f"{LOGO}.uexp", self.installed())

    def test_other_textures_in_the_game_are_refused_and_the_installation_kept(self):
        self.install()
        before = self.layout.overlay.pak.read_bytes()
        cases = {"another size": {f"{LOGO}.uexp": cooked("PF_B8G8R8A8", 8, 8, b"logo package"), f"{BORDER}.uexp": cooked("PF_BC4", 16, 8, b"border package")},
                 "missing": {}}
        for name, textures in cases.items():
            self.packages = self.packages if textures else {}
            self.write_game(textures)
            with self.subTest(name), self.assertRaisesRegex(prepare_game.PrepareError, "title screen: "):
                overlay.compose(self.game, self.setup.settings, "test-profile", "")
            self.assertEqual(self.layout.overlay.pak.read_bytes(), before)

    def test_a_damaged_image_is_refused(self):
        with open(self.setup.mod / "textures" / "logo.png", "ab") as handle:
            handle.write(b"x")
        with self.assertRaisesRegex(prepare_game.PrepareError, "differs from the manifest"):
            overlay.compose(self.game, self.setup.settings, "test-profile", "")

    def test_the_development_copy_gets_the_same_textures(self):
        path = self.temp / "development_P.pak"
        path.write_bytes(prepare_game.generated_files(self.game)[prepare_game.INPUT_PAK])
        pak = ue_assets.Pak(path)
        try:
            found = {rel: pak.read(rel) for rel in pak.files}
        finally:
            pak.close()
        self.install()
        files = self.installed()
        self.assertEqual(found, {rel: data for rel, data in files.items() if rel in found})
        self.assertEqual(len(found), 5)

    def test_the_space_estimate_covers_the_textures(self):
        self.install()
        self.assertGreater(overlay.expected_size(self.game), self.layout.overlay.pak.stat().st_size)


class PackageTests(unittest.TestCase):
    def test_the_launcher_ships_the_images_and_the_code_but_no_texture_of_the_game(self):
        self.assertIn("title_screen.py", package_launcher.TOOLS)
        self.assertNotIn("make_title_logo.py", package_launcher.TOOLS)
        self.assertEqual({path.name for path in (MOD / "textures").iterdir()}, {"title_logo.png", "title_logo_glow.png"})
        self.assertFalse([path for path in MOD.rglob("*") if path.suffix in (".uasset", ".uexp", ".ubulk")])


@unittest.skipUnless((REAL_GAME / PAK).is_file(), "game not installed")
class GameTests(unittest.TestCase):
    """The installed Steam build, only read."""

    @classmethod
    def setUpClass(cls):
        cls.before = {path.name: (path.stat().st_size, path.stat().st_mtime_ns) for path in (REAL_GAME / title_screen.PAK_FOLDER).iterdir()}
        cls.pak = ue_assets.Pak(REAL_GAME / PAK)
        cls.addClassCleanup(cls.pak.close)
        cls.files = title_screen.textures(REAL_GAME, MOD, MANIFEST)
        cls.widget = cls.package(f"{FOLDER}WBP_SplashScreen")

    @classmethod
    def package(cls, path):
        return ue_assets.Package(cls.pak.read(path + ".uasset"), cls.pak.read(path + ".uexp"))

    def named(self, name):
        return next(self.widget.values(index) for index, export in enumerate(self.widget.exports, 1) if export["name"] == name)

    def slot(self, widget):
        path = self.named(widget)["Slot"]
        return next(self.widget.values(index)["LayoutData"] for index in range(1, len(self.widget.exports) + 1) if self.widget.path(index) == path)

    def test_the_build_is_the_supported_one(self):
        self.assertEqual(install_profile.detect(REAL_GAME)["profile"], MANIFEST["profile"])

    def test_every_texture_keeps_the_games_package_format_and_length(self):
        self.assertEqual(len(self.files), 2 * len(MANIFEST["textures"]))
        for entry in MANIFEST["textures"]:
            package, data = (self.pak.read(f"{entry['path']}.{kind}") for kind in ("uasset", "uexp"))
            new = self.files[entry["path"] + ".uexp"]
            start = title_screen.pixel_offset(package, data, entry["format"], *SIZE)
            self.assertEqual(self.files[entry["path"] + ".uasset"], package)
            self.assertEqual((len(new), new[:start], new[-28:]), (len(data), data[:start], data[-28:]))
            self.assertNotEqual(new[start:-28], data[start:-28])
            texture = ue_assets.Package(package, new)
            self.assertEqual(texture.object_name(texture.exports[0]["class"]), "Texture2D")
            self.assertEqual(texture.values(1)["ImportedSize"], SIZE)

    def test_the_textures_carry_the_images(self):
        for entry in MANIFEST["textures"]:
            _width, _height, _channels, pixels = title_screen.read_png((MOD / entry["image"]).read_bytes())
            data = self.files[entry["path"] + ".uexp"][-28 - len(pixels) // title_screen.FORMATS[entry["format"]][0] // 16 * title_screen.FORMATS[entry["format"]][1]:-28]
            if entry["format"] == "PF_B8G8R8A8":
                self.assertTrue(data[0::4] == pixels[2::4] and data[1::4] == pixels[1::4] and data[2::4] == pixels[0::4] and data[3::4] == pixels[3::4])
            elif entry["path"] == BORDER:
                self.assertLessEqual(max(abs(a - b) for a, b in zip(decode_bc4(SIZE[0], data), pixels)), 20)

    def test_the_title_widget_draws_exactly_these_textures(self):
        self.assertEqual(self.named("Backdrop_Default")["Brush"]["ResourceObject"], "/Game/GUI/MainMenu/Materials/SplashScreenMaterial_Default.SplashScreenMaterial_Default")
        base = self.package(f"{FOLDER}Materials/SplashScreenMaterial").values(1)["CachedExpressionData"]["Parameters"]["TextureValues"]
        used = {path.split(".")[0] for path in base}
        for language in ("TradC", "SimpC"):
            name = f"SplashScreenMaterial_{language}"
            self.assertIn(name, {entry["name"] for entry in self.widget.imports})
            used |= {name for name in self.package(f"{FOLDER}Materials/{name}").names if name.startswith("/Game/GUI/MainMenu/Textures/") and name.endswith(language)}
        self.assertEqual({path.replace("/Game/", "Nuts/Content/") for path in used}, {entry["path"] for entry in MANIFEST["textures"]})

    def test_no_other_interface_uses_them(self):
        names = [entry["path"].replace("Nuts/Content/", "/Game/").encode() + b"\0" for entry in MANIFEST["textures"]]
        users = {path for path in self.pak.files if path.startswith("Nuts/Content/GUI/") and path.endswith(".uasset") and any(name in self.pak.read(path) for name in names)}
        own = {entry["path"] + ".uasset" for entry in MANIFEST["textures"]}
        self.assertEqual({path.rsplit("/", 1)[1] for path in users - own},
                         {f"SplashScreenMaterial{suffix}.uasset" for suffix in ("", "_Default", "_TradC", "_SimpC")})

    def test_place_size_and_proportions_at_every_resolution(self):
        """The layout is the widget's own; the material shows the texture at half the image's size, moved up by its OffsetY."""
        image, prompt = self.slot("Backdrop_Default"), self.slot("PressKeyPrompt")
        self.assertEqual(image["Anchors"], {"Minimum": (0.5, 0.5), "Maximum": (0.5, 0.5)})
        width, height = image["Offsets"]["Right"], image["Offsets"]["Bottom"]
        self.assertEqual(width / height, SIZE[0] / SIZE[1], "square pixels")
        original = self.pak.read(f"{LOGO}.uexp")[-28 - 4 * SIZE[0] * SIZE[1]:-28][3::4]
        new = title_screen.read_png((MOD / maker.LOGO).read_bytes())[3][3::4]

        def shown(alpha, screen_width, screen_height):
            scale = min(screen_width, screen_height) / 1080
            left, top, right, bottom = bounds(alpha, 128)
            across = [((edge / SIZE[0] + 0.5) / 2 - 0.5) * width * scale + screen_width / 2 for edge in (left, right)]
            down = [((edge / SIZE[1] + 0.5 - 0.1) / 2 - 0.5) * height * scale + screen_height / 2 for edge in (top, bottom)]
            return (*across, *down, screen_height + prompt["Offsets"]["Top"] * scale, scale)
        art = bounds(new, 128)
        for screen in RESOLUTIONS:
            with self.subTest(screen):
                left, right, top, bottom, text, scale = shown(new, *screen)
                _left, _right, old_top, old_bottom, _text, _scale = shown(original, *screen)
                self.assertAlmostEqual((right - left) / (bottom - top), (art[2] - art[0]) / (art[3] - art[1]), places=3)
                self.assertAlmostEqual((left + right) / 2, screen[0] / 2, delta=2 * scale)
                self.assertGreaterEqual(text - bottom, 100 * scale)
                self.assertLessEqual(bottom, old_bottom)
                self.assertGreaterEqual(top, old_top)
                self.assertTrue(left > 0 and right < screen[0])

    def test_reading_left_the_game_as_it_was(self):
        self.assertEqual({path.name: (path.stat().st_size, path.stat().st_mtime_ns) for path in (REAL_GAME / title_screen.PAK_FOLDER).iterdir()}, self.before)


if __name__ == "__main__":
    unittest.main()
