"""What a log and a bug report say of a Linux PC: the system, Steam and Proton, how a start failed, and nothing of the player."""
import os
import shutil
import ssl
import sys
import unittest
from pathlib import Path
from unittest import mock

import linux_setup
from helpers import common, isolated_dir
from linux_setup import EVENT, LinuxCase, backend, write

import bug_report
import linux_facts
import report_flow
import report_privacy
import session
import tls_authorities

DECK = {"etc/os-release": 'NAME="SteamOS"\nPRETTY_NAME="SteamOS Holo"\nID=steamos\nVERSION_ID=3.7.8\n', "sys/class/dmi/id/product_name": "Galileo\n",
        "sys/class/drm/card0/device/vendor": "0x1002\n", "sys/class/drm/card0/device/device": "0x1435\n", "sys/class/drm/card0-eDP-1/status": "connected\n",
        "sys/class/drm/card0-eDP-1/modes": "800x1280\n640x480\n", "proc/cpuinfo": "processor\t: 0\nmodel name\t: AMD Custom APU 0932\n", "proc/meminfo": "MemTotal:       15180000 kB\n",
        "usr/share/hwdata/pci.ids": "1002  Advanced Micro Devices, Inc. [AMD/ATI]\n\t1435  Sephiroth [Steam Deck OLED]\n10de  NVIDIA Corporation\n\t2684  AD102 [GeForce RTX 4090]\n"}
DESKTOP = {"etc/os-release": 'PRETTY_NAME="Fedora Linux 43 (Workstation Edition)"\nID=fedora\nVERSION_ID=43\n', "sys/class/dmi/id/product_name": "MS-7E12",
           "sys/class/drm/card1/device/vendor": "0x10de\n", "sys/class/drm/card1/device/device": "0x2684\n", "sys/class/drm/card1-DP-1/status": "disconnected\n",
           "proc/driver/nvidia/version": "NVRM version: NVIDIA UNIX x86_64 Kernel Module  575.64.05  Fri Jul 18\n", "usr/share/misc/pci.ids": DECK["usr/share/hwdata/pci.ids"]}


@unittest.skipUnless(linux_setup.ON_LINUX, "reads what only Linux has")
class SystemTests(unittest.TestCase):
    def setUp(self):
        directory = isolated_dir("facts")
        self.temp = directory.__enter__()
        self.addCleanup(directory.__exit__, None, None, None)

    def system(self, files, driver=""):
        root = self.temp / str(len(list(self.temp.iterdir())))
        for name, text in files.items():
            write(root / name, text)
        if driver:
            card = next(root.glob("sys/class/drm/card[0-9]"))
            (root / "drivers" / driver).mkdir(parents=True)
            (card / "device" / "driver").symlink_to(root / "drivers" / driver)
        self.addCleanup(lambda: [path.unlink() for path in root.rglob("*") if path.is_symlink()])
        return root

    def test_a_steam_deck_in_gaming_mode(self):
        root = self.system(DECK, "amdgpu")
        facts = linux_facts.system_facts(root)
        self.assertTrue(facts["operating_system"].startswith("SteamOS Holo 3.7.8, Linux "))
        self.assertTrue(facts["operating_system"].endswith(", Steam Deck OLED"))
        self.assertEqual({name: facts[name] for name in ("cpu", "gpu", "resolution", "ram")},
                         {"cpu": "AMD Custom APU 0932", "gpu": "AMD Sephiroth [Steam Deck OLED], driver amdgpu", "resolution": "800x1280", "ram": "14 GB"})
        text = "\n".join(linux_facts.lines("0.1.0", root, {"GAMESCOPE_WAYLAND_DISPLAY": "gamescope-0", "DISPLAY": ":0", "APPIMAGE": "/home/ana/Games/It Takes One.AppImage"}))
        for part in ("SteamOS Holo 3.7.8", "x86_64", "glibc ", "device: Steam Deck OLED, SteamOS yes, session Gamescope", "driver amdgpu", "version 0.1.0, AppImage, Python "):
            self.assertIn(part, text)
        self.assertNotIn("ana", text)

    def test_a_desktop_with_nvidia(self):
        root = self.system(DESKTOP, "nvidia")
        self.assertEqual(linux_facts.graphics(root), ["NVIDIA AD102 [GeForce RTX 4090], driver nvidia 575.64.05"])
        self.assertEqual(linux_facts.resolution(root), "")
        text = "\n".join(linux_facts.lines("0.1.0", root, {"XDG_SESSION_TYPE": "wayland", "WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}))
        for part in ("Fedora Linux 43 (Workstation Edition)", "not a Steam Deck, SteamOS no, session Wayland with XWayland", "not an AppImage"):
            self.assertIn(part, text)

    def test_a_system_that_tells_nothing(self):
        root = self.system({"etc/empty": ""})
        self.assertEqual(linux_facts.distribution(root), {"id": "", "name": "unknown distribution"})
        self.assertIn("graphics: unknown", linux_facts.lines("0.1.0", root, {}))
        for environment, said in (({}, "no display"), ({"DISPLAY": ":0"}, "X11"), ({"XDG_SESSION_TYPE": "wayland"}, "Wayland"), ({"XDG_CURRENT_DESKTOP": "gamescope"}, "Gamescope")):
            self.assertEqual(linux_facts.display_session(environment), said)

    def test_the_facts_fit_what_the_service_accepts(self):
        root = self.system({**DECK, "etc/os-release": f'PRETTY_NAME="{"Long Name " * 30}"\n'}, "amdgpu")
        facts = linux_facts.system_facts(root)
        self.assertGreater(len(facts["operating_system"]), 96)
        self.assertLessEqual(set(facts), set(bug_report.LIMITS))

    def test_the_certificates_of_other_distributions_and_the_own_list(self):
        own = self.temp / "python"
        source = next(path for path in tls_authorities.SYSTEM_FILES if os.path.isfile(path))
        write(own / "cacert.pem", Path(source).read_text(encoding="ascii", errors="ignore"))
        with mock.patch.object(sys, "prefix", str(own)), mock.patch.dict(os.environ):
            os.environ.pop("SSL_CERT_FILE", None)
            elsewhere = write(self.temp / "pki/ca-bundle.crt", (own / "cacert.pem").read_text())
            self.assertEqual(tls_authorities.files((str(self.temp / "gone"), str(elsewhere))), [str(elsewhere), str(own / "cacert.pem")])
            for system in ((str(elsewhere),), ()):
                context = tls_authorities.context(system)
                self.assertGreater(context.cert_store_stats()["x509_ca"], 50)
                self.assertEqual((context.verify_mode, context.check_hostname), (ssl.CERT_REQUIRED, True))
            broken = write(self.temp / "broken.pem", "no certificate")
            self.assertGreater(tls_authorities.context((str(broken),)).cert_store_stats()["x509_ca"], 50)


class PrivacyTests(unittest.TestCase):
    ENVIRONMENT = {"HOME": "/home/mariana", "USER": "mariana", "LOGNAME": "mariana"}

    def scrub(self, text, games=("/run/media/mariana/SD CARD/steamapps/common/ItTakesTwo",)):
        with mock.patch.object(report_privacy, "_host_name", return_value="quartopc"):
            return report_privacy.Scrubber(Path("/home/mariana/Games/ItTakesOne"), self.ENVIRONMENT, games).text(text)

    def test_the_folders_of_a_linux_player(self):
        for text, said in (("saves in /home/mariana/Games/ItTakesOne/user/x", "saves in <launcher>/user/x"),
                           ("game /run/media/mariana/SD CARD/steamapps/common/ItTakesTwo/Nuts", "game <game>/Nuts"),
                           ("tool /games/Mariana C/steamapps/common/Proton 9.0/proton run", "tool <library>/steamapps/common/Proton 9.0/proton run"),
                           ("map /Game/Maps/Shed/Main and /Script/Engine.World", "map /Game/Maps/Shed/Main and /Script/Engine.World"),
                           ("other /run/media/mariana/Backup 2/x.txt", "other <folder>/x.txt"),
                           ("Steam /home/mariana/.var/app/com.valvesoftware.Steam/data", "Steam <home>/.var/app/com.valvesoftware.Steam/data"),
                           ("of another player /home/carlos/x", "of another player <home>/x"),
                           ("mariana on quartopc", "<name> on <name>")):
            self.assertEqual(self.scrub(text), said)

    def test_paths_of_the_game_under_proton(self):
        text = self.scrub("exe Z:\\run\\media\\mariana\\SD CARD\\steamapps\\common\\ItTakesTwo\\Nuts\\Binaries\\Win64\\ItTakesTwo.exe -UserDir=C:\\users\\steamuser\\AppData\\Local\\ItTakesTwo")
        self.assertNotIn("mariana", text)
        self.assertNotIn("SD CARD", text)
        self.assertIn("Nuts\\Binaries\\Win64\\ItTakesTwo.exe", text)

    def test_useful_words_stay(self):
        text = "GE-Proton9-20 in the container SteamLinuxRuntime_sniper, user deck, steamuser, kernel 6.11.11-valve19, driver 575.64.05, prefix version 9.0-200"
        self.assertEqual(self.scrub(text), text)


class SessionTests(LinuxCase):
    """From PLAY to the report a player would send."""

    def setUp(self):
        super().setUp()
        with mock.patch.object(backend, "optimize_start"):
            self.install()
        self.steam.open()

    def end(self, game="pass", **plan):
        self.plan_game(game, **plan)
        try:
            self.play()
        except backend.LauncherError as error:
            return error.message
        return ""

    def report(self):
        source = bug_report.sources(self.layout.logs, self.layout.saves)[0]
        events = []
        flow = report_flow.ReportFlow(self.layout, lambda event, **values: events.append((event, values)), games=[self.game])
        flow.prepare(source.path.name, "It closed by itself.")
        payload = flow.history.draft()["payload"]
        return payload, next(values["text"] for event, values in events if event == "prepared")

    def test_a_crash_before_the_title_screen(self):
        said = self.end("import time; time.sleep(0.5); sys.exit(5)")
        payload, text = self.report()
        self.assertTrue(said, "the window tells that the game closed")
        self.assertEqual(payload["problem_type"], "startup")
        self.assertIn("Linux ", payload["operating_system"])
        for part in ("Proton 9.0", "container: SteamLinuxRuntime_sniper", "Steam: installed in the system", "prefix: the launcher's own", "the game's process appeared", "exit", "problem area: ",
                     "last step seen: ", "system: ", "session ", "graphics: ", "launcher: version " + common.MOD_VERSION, "game scripts: "):
            self.assertIn(part, text)
        self.assertNotIn(str(self.home), text)
        self.assertNotIn(str(self.temp), text)
        self.assertNotIn(os.uname().nodename, text)
        self.assertLessEqual(len(payload["operating_system"]), bug_report.LIMITS["operating_system"])

    def test_every_way_a_start_ends_is_told_apart(self):
        seen = {}
        for name, plan in (("normal", dict(game=EVENT + "import time; time.sleep(0.4)")), ("crash after the menu", dict(game=EVENT + "import time; time.sleep(0.4); sys.exit(3)")),
                           ("closed early", dict(game="import time; time.sleep(0.4)")), ("crash early", dict(game="import time; time.sleep(0.4); sys.exit(5)")), ("proton", dict(proton_only=1))):
            self.end(**plan)
            text = self.session_text(len(seen) + 1)
            seen[name] = next(line.partition("problem area: ")[2] for line in text.splitlines() if "problem area: " in line)
        self.assertEqual(seen["normal"], session.AREAS[session.MOD_CONFIRMED])
        self.assertIn("the compatibility tool", seen["proton"])
        self.assertTrue(seen["crash early"].startswith(session.AREAS[session.START_FAILED]), seen)
        self.assertGreaterEqual(len({text.partition("; ")[0] for text in seen.values()}), 4, seen)

    def test_no_proton_is_a_result_of_its_own(self):
        shutil.rmtree(self.proton)
        self.assertIn("Proton", self.end())
        self.assertFalse(any(self.layout.logs.glob("it_takes_one_*.log")))


@unittest.skipUnless(linux_setup.ON_LINUX, "the check in a terminal exists on Linux")
class CheckTests(LinuxCase):
    def test_the_check_of_the_terminal_names_what_it_found(self):
        self.steam.open()
        with mock.patch.object(backend, "ON_WINDOWS", False):
            backend.check(self.layout, self.log)
        text = "\n".join(fact["text"] for fact in self.sent("fact"))
        for part in ("Proton: Proton 9.0", "container: SteamLinuxRuntime_sniper", "certificates: ", "Steam: "):
            self.assertIn(part, text)


if __name__ == "__main__":
    unittest.main()
