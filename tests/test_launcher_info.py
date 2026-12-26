"""The launcher's texts against what they describe: the mod's shortcuts, the shipped licenses, the links. Reads sources only."""
import re
import struct
import unittest

from helpers import ROOT

import bug_report
import launcher_backend
import package_launcher
import report_service

SOURCES = ROOT / "launcher" / "src"
INFO = (SOURCES / "info.h").read_text(encoding="utf-8")
MENU = (ROOT / "mod/Script/ItTakesOne/ItoMenu.as").read_text(encoding="utf-8")
INPUT = (ROOT / "mod/input/WindowsInput.ini").read_text(encoding="utf-8")
DEFAULTS = (ROOT / "mod/templates/ItoBuildConfig.as.in").read_text(encoding="utf-8")
LICENSES = (ROOT / "tools/_launcher_build.ps1").read_text(encoding="utf-8")


DOCUMENTS = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]


def table(name):
    body = re.search(rf"{name}\[\] = \{{(.*?)\n\}};", INFO, re.S)[1]
    return [re.findall(r'"([^"]*)"', line) for line in body.strip().splitlines() if not line.startswith("#")]


def text_of(name):
    return re.search(rf'{name}\[\] = "([^"]+)"', INFO)[1]


class ShortcutTests(unittest.TestCase):
    def setUp(self):
        self.shown = {row[0]: tuple(row[1:]) for row in table("kShortcuts")}

    def key(self, action):
        return re.search(rf'ActionName="{action}"[^)]*bShift=False,bCtrl=False,bAlt=False,bCmd=False,Key=(\w+)', INPUT)[1]

    def test_the_keys_are_the_ones_the_mod_maps(self):
        keys = {"Open Mod Menu": "ItoMenuKey", "Recall Companion": "ItoRecallKey", "Switch Character": "ItoViewKey", "Bug Report": "ItoReportKey"}
        self.assertEqual({name: row[0] for name, row in self.shown.items() if row[0]}, {name: self.key(action) for name, action in keys.items()})

    def test_the_buttons_are_the_ones_of_the_menu_at_the_default_settings(self):
        slot = re.search(r"ItTakesOne\.CompanionCommandKey\", (\d)", DEFAULTS)[1]
        self.assertEqual(re.search(r"ItTakesOne\.SwitchCharacter\", (\d)", DEFAULTS)[1], "1")
        xbox, playstation = (re.search(rf"FString {name}\(int Slot\)\s*\{{\s*if \(Slot == {slot}\)\s*return \"(\w+)\"", MENU)[1] for name in ("CommandXbox", "CommandPlayStation"))
        self.assertEqual(self.shown["Recall Companion"][1:], (xbox, playstation))
        self.assertIn('"F7 / View / Touchpad"', MENU)
        self.assertEqual(self.shown["Switch Character"][1:], ("View", "Touchpad"))
        self.assertIn('CommandXbox(Slot) + " + View / " + CommandPlayStation(Slot) + " + Touchpad"', MENU)
        self.assertEqual(self.shown["Assist Puzzle"], ("", f"{xbox} + View", f"{playstation} + Touchpad"))
        self.assertIn('"Open: F10 or hold L3 + R3"', MENU)
        self.assertEqual(self.shown["Open Mod Menu"][1:], ("Hold LS + RS", "Hold L3 + R3"))
        self.assertIn('AddRow(Rows, EItoMenuRow::Action, "Capture Bug Report", "", EItoMenuAction::Report);', MENU)
        self.assertEqual(self.shown["Bug Report"][1:], ("Mod Menu", "Mod Menu"))

    def test_the_names_are_the_ones_of_the_menu(self):
        listed = set(re.findall(r'AddShortcut\(Rows, "([^"]+)"', MENU))
        self.assertEqual(set(self.shown) - {"Open Mod Menu", "Bug Report"}, listed)


class AboutTests(unittest.TestCase):
    def test_the_links(self):
        self.assertEqual(text_of("kSponsorUrl"), "https://github.com/sponsors/saulob")
        self.assertEqual(text_of("kProjectUrl"), "https://github.com/saulob/it-takes-one")
        self.assertEqual(text_of("kDeveloperUrl"), "https://github.com/" + text_of("kDeveloper"))

    def test_every_credit_has_its_license_in_the_package(self):
        shipped = LICENSES[LICENSES.index("function Get-ItoLauncherLicenses"):]
        shipped += " ".join(path.stem for folder in ("launcher/licenses", "packaging/linux/licenses") for path in (ROOT / folder).glob("*.txt"))
        for name, _author, _license in table("kCredits"):
            if name == "Python":
                continue  # its LICENSE.txt is part of the runtime folder
            for part in name.split(", "):
                self.assertIn(part.removesuffix(" libraries"), shipped)
        self.assertIn("launcher\\licenses", LICENSES)
        self.assertIn("Copyright (c) 2026 TekRantGaming", (ROOT / "launcher/licenses/TRG Launcher.txt").read_text(encoding="utf-8"))

    def test_the_project_is_not_presented_as_official(self):
        about = (SOURCES / "about_page.cpp").read_text(encoding="utf-8")
        said = " ".join(re.findall(r'"((?:[^"\\]|\\.)*)"', about)).replace("  ", " ")
        for words in ("independent fan-made mod", "not affiliated", "Hazelight Studios", "Electronic", "must be installed separately", "No game files are included"):
            self.assertIn(words, said)

    def test_the_header_art_is_the_size_the_launcher_places_and_is_built_into_it(self):
        head = (ROOT / "assets/launcher/header-art.png").read_bytes()[:26]
        self.assertEqual(head[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack(">IIBB", head[16:26]), (3840, 432, 8, 6))
        self.assertIn("3840.0f / 432.0f", (SOURCES / "header_art.h").read_text(encoding="utf-8"))
        build = (ROOT / "launcher/CMakeLists.txt").read_text(encoding="utf-8")
        self.assertIn("../assets/launcher/header-art.png", build)
        self.assertIn("header_art_png.cpp", build.split("add_library(ito_core")[1].splitlines()[0])


class SimplicityTests(unittest.TestCase):
    """The player chooses a folder, installs and plays: nothing speaks of where a copy comes from or of what was tested."""
    REMOVED = ("Recorded original", "Signed by the publisher", "Game program", "not verified", "Needs original files", "Identifying original", "Verify fingerprint",
               "played through", "starts through the EA App", "Open the EA App", "sign in", "Copy Details", "Friend's Pass", "Manifest ID", "download_depot",
               "steam://", "Steam console", "publisher signature", "digital signature", "genuine")

    def test_the_removed_messages_are_nowhere(self):
        files = [*SOURCES.glob("*.*"), *(ROOT / "tools").glob("*.py"), ROOT / "tools/launch.ps1", ROOT / "config/profiles.json", *DOCUMENTS]
        for path in files:
            text = path.read_text(encoding="utf-8", errors="replace").lower()
            for message in self.REMOVED:
                self.assertFalse(message.lower() in text, f"{path.name}: {message}")

    def test_the_modules_of_the_removed_checks_are_gone(self):
        self.assertFalse((ROOT / "tools/publisher.py").exists())
        for name in ("validate", "STARTABLE", "EXECUTABLE_STATES"):
            self.assertFalse(hasattr(launcher_backend, name), name)
        for path in (ROOT / "tools").glob("*.py"):
            text = path.read_text(encoding="utf-8")
            for name in ("WinVerifyTrust", "import publisher", "EADesktop", "ShellExecute"):
                self.assertNotIn(name, text, path.name)

    def test_the_page_names_each_action_once(self):
        page = (SOURCES / "page.cpp").read_text(encoding="utf-8")
        for name in ("Locate Steam Installation", "Install Mod", "Change Game Folder", "Reinstall Mod", "Try Again", "How to Install", "How to Play", "Controls",
                     "Detect Steam", "Use Steam Version", "Open Game Folder"):
            self.assertEqual(page.count(f'"{name}"'), 1, name)
        self.assertNotIn("Dismiss", page)

    def test_the_page_keeps_the_game_steam_and_the_mod_apart(self):
        page = (SOURCES / "page.cpp").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for name in ("Active Game Installation", "Steam Installation", "Mod Installation", "Change...", "Open Folder", "Reinstall...", "Uninstall..."):
            self.assertEqual(page.count(f'"{name}"'), 1, name)
            self.assertIn(name, readme)
        self.assertIn('"Detected Game Version"', page)

    def test_the_additional_information(self):
        facts = re.findall(r'"([^"]+)"', INFO[INFO.index("kInstallFacts[]"):].split("};")[0])
        self.assertEqual(facts, ["A full installation of It Takes Two is required", "The mod uses your existing game installation without copying it",
                                 "Your original game files remain unchanged", "Your mod saves are stored separately"])
        for path in [*SOURCES.glob("*.*"), *DOCUMENTS]:
            self.assertNotIn("No full game copy is required", path.read_text(encoding="utf-8", errors="replace"), path.name)

    def test_the_preparation_is_told_and_never_asked_for(self):
        page = (SOURCES / "page.cpp").read_text(encoding="utf-8")
        for text in ("Optimizing your game for faster startup", "This may take a few minutes.", "The game is preparing the mod. This may take a moment.", "Starting the game", "Ready to play"):
            self.assertIn(f'"{text}"', page)
        self.assertEqual(page.count("ShowPrompt({"), 2, "reinstalling and removing the mod are the only questions")

    def test_removing_the_mod_says_what_goes_and_what_stays(self):
        page = (SOURCES / "page.cpp").read_text(encoding="utf-8")
        for text in ("Remove It Takes One?", "The mod files will be removed. Your game files, saves and settings will be kept."):
            self.assertIn(f'"{text}"', page)

    def test_about_opens_the_local_folders(self):
        about = (SOURCES / "about_page.cpp").read_text(encoding="utf-8")
        for name in ("Local Data", "Open Mod Folder", "Open Save Folder", "Open Game Folder", "Open Logs Folder", "Open Licenses Folder"):
            self.assertEqual(about.count(f'"{name}"'), 1, name)


class WindowTests(unittest.TestCase):
    def test_the_game_is_brought_forward_in_one_place_and_never_kept_on_top(self):
        sources = {path.name: path.read_text(encoding="utf-8") for path in SOURCES.glob("*.cpp")}
        self.assertEqual({name for name, text in sources.items() if re.search(r"\bSetForegroundWindow\(", text)}, {"desktop_win32.cpp", "main.cpp"})
        self.assertEqual(len(re.findall(r"\bSetForegroundWindow\(", sources["desktop_win32.cpp"])), 1)
        for name, text in sources.items():
            for call in ("TOPMOST", "ALWAYS_ON_TOP", "SetWindowPos", "BringWindowToTop", "AttachThreadInput"):
                self.assertNotIn(call, text, name)


class DocumentationTests(unittest.TestCase):
    def test_every_relative_link_leads_somewhere(self):
        for path in DOCUMENTS:
            for target in re.findall(r"\]\((?!https?:|#)([^)#\s]+)", path.read_text(encoding="utf-8")):
                self.assertTrue((path.parent / target).exists(), f"{path.name}: {target}")

    def test_the_readme_lists_the_shortcuts_and_credits_the_window_shows(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for row in [*table("kShortcuts"), *table("kCredits")]:
            self.assertIn("|" + "|".join(f" {cell} " if cell else " " for cell in row) + "|", readme)

    def test_the_documents_describe_only_what_exists(self):
        for path in DOCUMENTS:
            text = path.read_text(encoding="utf-8").lower()
            for words in ("walkthrough", "families", "old copy"):
                self.assertNotIn(words, text, path.name)

    def test_the_menu_has_one_name(self):
        for path in [*DOCUMENTS, *SOURCES.glob("*.*"), *(ROOT / "mod/Script").rglob("*.as")]:
            self.assertNotIn("gameplay cheats", path.read_text(encoding="utf-8", errors="replace").lower(), path.name)
        self.assertIn('"MOD MENU"', MENU)


class ReportTests(unittest.TestCase):
    MODEL = (SOURCES / "bug_report.cpp").read_text(encoding="utf-8")
    PAGE = "".join((SOURCES / name).read_text(encoding="utf-8") for name in ("bug_report_page.cpp", "my_reports_page.cpp"))

    def test_only_the_reports_and_the_updates_use_the_network(self):
        python = [ROOT / "tools" / name for name in package_launcher.TOOLS]
        network = re.compile(r"winhttp|wininet|urllib\.request|http\.client|\bsocket\b|\bcurl\b|webhook", re.I)
        self.assertEqual([path.name for path in [*SOURCES.glob("*.*"), *python] if network.search(path.read_text(encoding="utf-8", errors="replace"))],
                         ["process_posix.cpp", "single_instance.cpp", "report_http.py"])
        for name in ("process_posix.cpp", "single_instance.cpp"):
            self.assertNotRegex((SOURCES / name).read_text(encoding="utf-8"), r"\bAF_INET|\bgetaddrinfo\b|\bgethostbyname", f"{name} talks to processes of this PC only")
        urls = {url for path in [*SOURCES.glob("*.*"), *python] for url in re.findall(r"https?://[^\s\"')]+", path.read_text(encoding="utf-8", errors="replace"))}
        own = {text_of(name) for name in ("kSponsorUrl", "kProjectUrl", "kDeveloperUrl")}
        self.assertEqual({url for url in urls if "schemas.microsoft.com" not in url} - own - {"https://"}, {report_service.ENDPOINT,
                         "https://api.github.com/repos/saulob/it-takes-one/releases/latest", "https://github.com/saulob/it-takes-one/releases/download/"})
        fetching = re.compile(r"trg/download\.h|trg::Http|winhttp|wininet|\bsocket\b", re.I)
        self.assertEqual({path.stem for path in (ROOT / "launcher/updater").glob("*.*") if fetching.search(path.read_text(encoding="utf-8"))}, {"update_controller"})

    def test_the_window_and_the_helper_speak_the_same_language(self):
        used = set(re.findall(r'\{"(report-[a-z]+)"', self.MODEL))
        self.assertEqual(used, set(launcher_backend.REPORT_COMMANDS))
        options = set(re.findall(r'"(--[a-z0-9]+)', self.MODEL))
        backend = (ROOT / "tools/launcher_backend.py").read_text(encoding="utf-8")
        self.assertEqual({option for option in options if f'"{option}"' not in backend}, set())
        flow = (ROOT / "tools/report_flow.py").read_text(encoding="utf-8")
        told = set(re.findall(r'emit\("(\w+)"', flow))
        self.assertEqual(told, set(re.findall(r'event\.name == "(\w+)"', self.MODEL)) | set(re.findall(r'\{"(\w+)", &received_', self.MODEL)) - {"result"})

    def test_every_value_the_window_reads_is_sent(self):
        flow = (ROOT / "tools/report_flow.py").read_text(encoding="utf-8")
        backend = (ROOT / "tools/launcher_backend.py").read_text(encoding="utf-8")
        read = set(re.findall(r'(?:Text|Number)\("(\w+)"\)', self.MODEL)) | set(re.findall(r'\{"(\w+)", &report\.', self.MODEL))
        self.assertEqual({name for name in read if not re.search(rf"\b{name}=", flow + backend)}, set())

    def test_both_sides_have_the_same_limits(self):
        header = (SOURCES / "bug_report.h").read_text(encoding="utf-8")
        limits = re.search(r"kShortestDescription = (\d+), kLongestDescription = (\d+)", header)
        self.assertEqual((int(limits[1]), int(limits[2])), (bug_report.SHORTEST_DESCRIPTION, bug_report.LONGEST_DESCRIPTION))

    def test_the_page_goes_from_the_problem_to_my_reports(self):
        places = [self.PAGE.index(text) for text in ("1. Report the problem", "2. Choose one game log", "3. Preview what will be sent", "4. Send", "My reports\"")]
        self.assertEqual(places, sorted(places))
        order = re.findall(r"^    Draw(\w+)\(ui, report", self.PAGE[self.PAGE.index("void DrawBugReportPage"):], re.M)
        self.assertEqual(order[:5], ["Description", "Logs", "Preview", "Send", "MyReports"])
        for text in ("No personal user data is intentionally included.", "Automatic \"\n                 \"filtering cannot promise to catch everything", "The privacy filter cannot \"\n             \"clean it"):
            self.assertIn(text, self.PAGE)

    def test_nothing_of_the_former_page_is_left(self):
        shown = self.PAGE + self.MODEL + (SOURCES / "app.cpp").read_text(encoding="utf-8") + "".join(path.read_text(encoding="utf-8") for path in DOCUMENTS)
        for text in ("Leave Out", "What happened?", "Create Report", "not available yet", "Technical details", "Save Report", "kCategories"):
            self.assertNotIn(text, shown)


if __name__ == "__main__":
    unittest.main()
