"""The privacy filter of bug reports on synthetic data: what identifies a person goes, what helps a diagnosis stays."""
import time
import unittest

from report_setup import GAME, PERSON, ReportCase

import bug_report
from report_privacy import LONGEST_LINE, Scrubber

ROOT = "D:\\Jogos\\Mariana\\It Takes One"
SECRETS = """opened C:\\Users\\Mariana\\Games\\x.log and C:/Users/Mariana/y.log
json "C:\\\\Users\\\\Mariana\\\\z.log"
user mariana on QUARTO-PC, folder mariana_backup
SteamID=76561190000000001 STEAM_0:1:12345 [U:1:12345] player 76561190000000002
connected to 192.168.0.12 and 2001:db8:0:1::5 from 00-1A-2B-3C-4D-5E
mail someone.else+x@example.com
password=hunter2 api_key: "sk-abc123" epicAccountId=abcdef0123456789 {"refresh_token":"rt-998877"}
Authorization: Bearer zzTOKENzz more
Cookie: sid=cookieVALUE1
eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.c2lnbmF0dXJl
share \\\\FAMILIA\\Fotos\\a.txt
other folder F:\\Joana Particular\\Coisas\\notes.txt
"""
PRIVATE = ("mariana", "quarto-pc", "76561190000000001", "76561190000000002", "steam_0:1:12345", "u:1:12345", "192.168.0.12", "2001:db8", "00-1a-2b", "example.com", "someone", "hunter2",
           "sk-abc123", "abcdef0123456789", "rt-998877", "zztokenzz", "cookievalue1", "eyjhbg", "familia", "fotos", "joana", "coisas")


def scrubber(environment=PERSON, games=(GAME,)):
    return Scrubber(ROOT, environment, games)


class RemovalTests(unittest.TestCase):
    def test_what_identifies_a_person_is_taken_out(self):
        text = scrubber().text(SECRETS).lower()
        for secret in PRIVATE:
            self.assertNotIn(secret, text)

    def test_the_result_does_not_change_when_it_is_filtered_again(self):
        once = scrubber().text(SECRETS)
        self.assertEqual(scrubber().text(once), once)

    def test_data_cut_by_a_line_break_is_found(self):
        text = "name Mari\nana here\nid 7656119000\n0000001\nmail someone@\nexample.com\npassword:\nhunter2 rest\nat 192.168.\n0.12 end"
        cleaned = scrubber().text(text)
        for part in ("Mari", "ana here", "7656119", "someone", "example", "hunter2", "192.168", "0.12"):
            self.assertNotIn(part, cleaned)
        for part in ("name ", "here", " rest", " end"):
            self.assertIn(part, cleaned)

    def test_a_very_long_line_is_filtered_and_shortened_quickly(self):
        began = time.monotonic()
        cleaned = scrubber().text("a" * 300_000 + " Mariana someone@example.com " + "tokenx" * 20_000 + "\n" + "word " * 60_000 + "\n" + "C:\\a\\" * 60_000)
        self.assertLess(time.monotonic() - began, 5)
        self.assertLess(max(map(len, cleaned.splitlines())), LONGEST_LINE * 2)
        self.assertIn("characters left out", cleaned)
        self.assertNotIn("Mariana", scrubber().text("x " * 1000 + "Mariana"))

    def test_unicode_names_are_found_and_unicode_text_is_kept(self):
        cleaned = scrubber({"USERNAME": "João Ávila", "USERPROFILE": "C:\\Users\\João Ávila"}).text("olá JOÃO ÁVILA, não funciona ✓ 中文 em C:\\Users\\João Ávila\\a.log")
        self.assertEqual(cleaned, "olá <name>, não funciona ✓ 中文 em <home>\\a.log")

    def test_control_characters_become_spaces(self):
        self.assertEqual(scrubber().text("a\x1b[31mb\x07\x00c\x85d\u202ee"), "a [31mb  c\nd e")


class KeptTests(unittest.TestCase):
    def test_paths_keep_what_helps(self):
        for given, expected in (
                (f"{GAME}\\Nuts\\Binaries\\Win64\\ItTakesTwo.exe", "<game>\\Nuts\\Binaries\\Win64\\ItTakesTwo.exe"),
                (f"{ROOT}\\logs\\it_takes_one_015.log", "<launcher>\\logs\\it_takes_one_015.log"),
                (f'"{ROOT.replace(chr(92), "/")}/logs/a.log"', '"<launcher>/logs/a.log"'),
                ("C:\\Windows\\System32\\d3d11.dll", "C:\\Windows\\System32\\d3d11.dll"),
                ("F:\\Outra Pasta\\minidump.dmp", "<folder>\\minidump.dmp"),
                ("F:\\file.txt", "<folder>\\file.txt")):
            self.assertEqual(scrubber().line(given), expected)

    def test_the_game_folder_is_recognized_by_its_program(self):
        text = "starting \"H:\\Steam de Joana\\Nuts\\Binaries\\Win64\\ItTakesTwo.exe\"\nworking folder H:\\Steam de Joana\\Nuts"
        self.assertEqual(scrubber(games=()).text(text), "starting \"<game>\\Nuts\\Binaries\\Win64\\ItTakesTwo.exe\"\nworking folder <game>\\Nuts")

    def test_versions_times_hashes_and_events_are_not_mistaken_for_private_data(self):
        for text in ("driver 32.0.15.6094 and version 10.0.26200.1", "Version 1.0.0.1, 1.0.0.2", "2026-12-23 23:45:43 at 127.0.0.1", "sha256 " + "0123456789abcdef" * 4,
                     "[ItTakesOne] [Authority] #00252 companion behavior owner the game -> Smart Follow (Exploration)", "UE4::Render and a::b", "HazePlayerIdentity_2147482582 May"):
            self.assertEqual(scrubber().line(text), text)

    def test_a_common_account_name_does_not_empty_the_report(self):
        for name in ("Player", "May", "Game", "PC"):
            self.assertEqual(scrubber({"USERNAME": name}).line(f"{name} on <game> in this PC"), f"{name} on <game> in this PC")


class ReportPrivacyTests(ReportCase):
    def test_nothing_private_is_in_any_part_of_a_report(self):
        self.write("launcher_001.log", "2027-01-15 05:00:00 " + SECRETS)
        self.write("launcher_window.log", "2027-01-15 05:00:05.1 window 1: Mariana on QUARTO-PC at 192.168.0.12\n")
        self.session(1, extra=SECRETS)
        self.f5("ITO-AAAAAA", 1, checkpoint="mail someone@example.com", companion="C:\\Users\\Mariana\\x")
        shown = self.prepare(description=f"I am Mariana, {SECRETS[:200]}", f5="ITO-AAAAAA")
        whole = (shown["text"] + str(self.flow().history.draft()["payload"])).lower()
        for secret in (*PRIVATE, str(self.root).lower()):
            self.assertNotIn(secret, whole)
        self.assertIn("<game>\\nuts\\binaries\\win64\\ittakestwo.exe", whole)

    def test_saves_pictures_and_other_files_are_never_read(self):
        self.layout.saves.mkdir(parents=True)
        (self.layout.saves / "SaveData.Nuts").write_bytes(b"CAMPAIGNSAVE")
        self.write("save_backups/it_takes_one_001/SaveData.Nuts", "BACKUPSAVE")
        self.write("notes.txt", "OTHERFILE")
        self.write("ito_events/it_takes_one_001/x", "RAWEVENT")
        self.session(1, extra="see game_version_001.log and ..\\notes.txt\n")
        self.f5("ITO-AAAAAA", 1)
        text = self.prepare(f5="ITO-AAAAAA")["text"]
        for part in ("CAMPAIGNSAVE", "BACKUPSAVE", "OTHERFILE", "RAWEVENT", "picture bytes"):
            self.assertNotIn(part, text)

    def test_a_description_with_nothing_but_private_data_is_refused(self):
        self.session(1)
        with self.assertRaises(bug_report.ReportError):
            self.prepare(description="someone@example.com")


if __name__ == "__main__":
    unittest.main()
