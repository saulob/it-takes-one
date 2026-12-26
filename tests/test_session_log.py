"""One log per session: telemetry slot encoding, event import, process output, staging, crash reports and numbering.

The encoding tests compare the launcher's decoder with the table and splitting rules of ItoLog.as; that the engine
writes those slot names is shown only by a real session. The launcher tests run launch.ps1 on a synthetic prepared
folder with a windowless Python stand-in for the game, in isolated temp folders.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from helpers import ROOT, SyntheticSetup, common, isolated_dir, simulated_session

import compile_dialog
import session


def windows(path):
    return str(path).replace("/", "\\")


PWSH = shutil.which("pwsh") or shutil.which("powershell")
LAUNCH = ROOT / "tools" / "launch.ps1"
LOG_SCRIPT = (ROOT / "mod" / "Script" / "ItTakesOne" / "ItoLog.as").read_text(encoding="utf-8")
CRASH_CONTEXT = """<?xml version="1.0" encoding="UTF-8"?>
<FGenericCrashContext><RuntimeProperties><CrashType>Crash</CrashType>
<ErrorMessage>Unhandled Exception: EXCEPTION_ACCESS_VIOLATION reading address 0x00000000</ErrorMessage>
</RuntimeProperties></FGenericCrashContext>
"""
FAKE_GAME = r'''
import json, os, sys, time
from pathlib import Path
plan = json.loads(Path(os.environ["ITO_FAKE_PLAN"]).read_text(encoding="utf-8"))
print("fake game argv " + " ".join(sys.argv[1:]), flush=True)
for line in plan["stdout"]:
    print(line, flush=True)
for line in plan["stderr"]:
    print(line, file=sys.stderr, flush=True)
events = Path(plan["events"])
for name in plan["slots"]:
    (events / name).write_bytes(b"")
    time.sleep(0.05)
if plan.get("crash"):
    folder = Path(plan["crash"])
    folder.mkdir(parents=True)
    (folder / "CrashContext.runtime-xml").write_text(plan["crash_context"], encoding="utf-8")
sys.exit(plan["exit"])
'''


def script_string(text: str, name: str) -> str:
    raw = re.search(r'FString %s = "((?:[^"\\]|\\.)*)";' % name, text).group(1)
    return re.sub(r"\\(.)", r"\1", raw)


def slots(sequence: int, category: str, message: str) -> list[str]:
    """Python mirror of UItoTelemetry.Export: the same escape table, part length and split rule."""
    encoded = session.encode(message)
    parts, start = [], 0
    while start < len(encoded):
        end = min(start + 110, len(encoded))
        if end < len(encoded) and end > start + 1 and encoded[end - 1] == "-":
            end -= 1
        parts.append(encoded[start:end])
        start = end
    parts = parts or [""]
    return [f"itp_{sequence:05d}_{k:02d}_{len(parts):02d}_{category}_{part}.sav" for k, part in enumerate(parts, 1)]


class EncodingTests(unittest.TestCase):
    def test_escape_table_matches_the_script(self):
        self.assertEqual(script_string(LOG_SCRIPT, "Escapes"), session.ESCAPES)
        characters = session.ESCAPES[0::2]
        codes = session.ESCAPES[1::2]
        self.assertEqual(len(set(characters)), len(characters))
        self.assertEqual(len(set(codes)), len(codes))
        self.assertNotIn("z", codes)

    def test_names_that_differ_only_by_underscore_stay_distinct(self):
        for text in ("BP_GroundPoundButton_2", "BP_GroundPoundButton2", "/Game/Maps/Shed/Awakening/Awakening_BP.Awakening_BP:PersistentLevel.BP_GroundPoundButton_2",
                     "BP_GroundPoundButton_C 'BP_GroundPoundButton2' -> (50%) [x] {y} a-b"):
            with self.subTest(text=text):
                self.assertEqual(session.decode(session.encode(text)), text)
        self.assertNotEqual(session.encode("Button_2"), session.encode("Button-2"))

    def test_long_messages_are_split_not_cut(self):
        message = "candidate " + "BP_GroundPoundButton_C 'BP_GroundPoundButton_2' /Game/Maps/Shed/Awakening/Awakening_BP.Awakening_BP:PersistentLevel.BP_GroundPoundButton_2" * 3
        names = slots(42, "Adaptation", message)
        self.assertGreater(len(names), 1)
        text = ""
        for k, name in enumerate(names, 1):
            parsed = session.parse_event(name)
            self.assertIsNotNone(parsed, name)
            self.assertEqual(parsed[:4], (42, k, len(names), "Adaptation"))
            self.assertLessEqual(len(name), 150)
            text += parsed[4]
        self.assertEqual(text, message)

    def test_script_export_shape(self):
        body = LOG_SCRIPT[LOG_SCRIPT.index("void Export("):LOG_SCRIPT.index("bool ShouldEmit(")]
        self.assertIn('"itp_"', body)
        self.assertIn("Gameplay::CreateSaveGameObject(UItoEventSave::StaticClass())", body)
        self.assertIn("Gameplay::SaveGameToSlot(Event, Slot, 0)", body)
        self.assertIn("int PartLength = 110;", LOG_SCRIPT)
        self.assertIn('Encoded.Mid(End - 1, 1) == "-"', LOG_SCRIPT)
        for name in ("Info", "Warning"):
            self.assertIn("Emit(", LOG_SCRIPT[LOG_SCRIPT.index(f"void {name}("):])

    def test_legacy_and_foreign_names(self):
        self.assertEqual(session.parse_event("ito_00002_CharacterSelect_human_confirmed_Cody.sav"), (2, 1, 1, "CharacterSelect", "human confirmed Cody"))
        for name in ("SaveData.sav", "itp_00001_01_02_Menu_a b.sav", "itp_00001_03_02_Menu_x.sav", "itp_1_01_01_Menu_x.sav", "ito_00001_Menu_a$.sav"):
            self.assertIsNone(session.parse_event(name), name)


class PrivacyTests(unittest.TestCase):
    PRIVATE = {
        "[stderr] SteamInternal_SetMinidumpSteamID:  Caching Steam ID:  76561190000000001 [API loaded no]": "76561190000000001",
        "[crash] minidump: C:\\Users\\Some Player\\AppData\\Local\\ItTakesTwo\\Saved\\Crashes\\UE4CC-1\\UE4Minidump.dmp (12 bytes)": "Some Player",
        "[engine] LogInit: Base Directory: d:/users/player.one/AppData/Local/": "player.one",
        "[stdout] signed in as some.player+game@mail.example.com": "some.player+game@mail.example.com",
        "[stdout] auth_token = abc123.def": "abc123.def",
        "[stdout] AuthTicket: 0A1B2C3D": "0A1B2C3D",
        "[engine] LogInit: Computer: FICTION-PC": "FICTION-PC",
        "[engine] LogInit: User: fiction.player": "fiction.player",
        "[crash] LoginId: 0f1e2d3c4b5a, EpicAccountId=99aa88bb": "0f1e2d3c4b5a",
        "[engine] MachineId=ABCDEF012345": "ABCDEF012345",
    }

    def test_every_line_written_hides_ids_names_and_credentials(self):
        with isolated_dir("privacy") as root:
            shown = []
            log = session.SessionLog(root / "it_takes_one_001.log", echo=shown.append)
            for line in self.PRIVATE:
                log.write(line, echo=True)
            log.close()
            for text in ((root / "it_takes_one_001.log").read_text(encoding="utf-8"), "\n".join(shown)):
                for secret in self.PRIVATE.values():
                    self.assertNotIn(secret, text)
                for kept in ("Caching Steam ID:  <steam id>", "AppData\\Local\\ItTakesTwo\\Saved\\Crashes\\UE4CC-1", "auth_token = <hidden>"):
                    self.assertIn(kept, text)

    def test_warnings_and_mod_events_stay_as_they_are(self):
        for line in ("[ItTakesOne] [Control] #00012 WARNING: switch refused: a cutscene controls the players",
                     "[ItTakesOne] [Puzzle] #00007 Cody pressed BP_GroundPoundButton_2 /Game/Maps/Shed/Awakening/Awakening_BP.Awakening_BP:PersistentLevel",
                     "[ItTakesOne] [Companion] #00100 May at (76561, 19012, -3345): the way is a secret passage",
                     "[ItTakesOne] [Control] #00040 the User left the Machine: Crusher and pressed Login", "[engine] LogInit: Command Line: -log",
                     "[crash] frame 3: ItTakesTwo+0x7656119", "[session] exit code 3 (0x00000003)"):
            self.assertEqual(session.redact(line), line)

    def test_the_mod_never_logs_the_account_name(self):
        for path in (ROOT / "mod").rglob("*"):
            if path.suffix in (".as", ".diff", ".in"):
                for line in path.read_text(encoding="utf-8").splitlines():
                    if "ItoLog::" in line:
                        self.assertNotRegex(line, r"\bPlayerName\.ToString\(\)|GetPlayerNickname|GetUniqueNetId", path.name)


class ImporterTests(unittest.TestCase):
    def test_parts_are_assembled_and_stale_events_recovered(self):
        with isolated_dir("events") as root:
            events, logs = root / "SaveGames", root / "logs"
            events.mkdir()
            logs.mkdir()
            names = slots(7, "Puzzle", "Cody pressed BP_GroundPoundButton_2 " + "x" * 150)
            for name in reversed(names):
                (events / name).write_bytes(b"")
            stale = events / "ito_00003_Menu_old_run.sav"
            stale.write_bytes(b"")
            os.utime(stale, (1_000_000_000, 1_000_000_000))
            (events / "SaveData.sav").write_bytes(b"keep")
            log = session.SessionLog(logs / "it_takes_one_001.log", echo=None)
            importer = session.EventImporter(log, events, logs / "ito_events" / "a", logs / "ito_events" / "before_a", started=os.path.getmtime(events / names[0]))
            importer.poll()
            importer.emit(final=True)
            log.close()
            text = (logs / "it_takes_one_001.log").read_bytes().decode("utf-8")
            self.assertIn("[recovered] [ItTakesOne] [Menu] #00003 old run", text)
            self.assertIn("[ItTakesOne] [Puzzle] #00007 Cody pressed BP_GroundPoundButton_2 " + "x" * 150 + "\r\n", text)
            self.assertEqual(sorted(p.name for p in events.iterdir()), ["SaveData.sav"])
            self.assertEqual(len(list((logs / "ito_events" / "a").iterdir())), len(names))
            self.assertTrue((logs / "ito_events" / "before_a" / stale.name).is_file())

    def test_a_missing_part_is_reported_at_the_end(self):
        with isolated_dir("events") as root:
            names = slots(9, "View", "y" * 300)
            (root / names[0]).write_bytes(b"")
            log = session.SessionLog(root / "it_takes_one_001.log", echo=None)
            importer = session.EventImporter(log, root, root / "a", root / "b", started=0)
            importer.poll()
            self.assertEqual(importer.imported, 0)
            importer.emit(final=True)
            log.close()
            self.assertIn(f"[incomplete: 1 of {len(names)} parts]", (root / "it_takes_one_001.log").read_text(encoding="utf-8"))


class CrossVolume:
    """os.replace fails between folders as it does between the C: save folder and the E: log folder (session 006)."""

    def __enter__(self):
        self.original = os.replace

        def replace(src, dst, *args, **kwargs):
            if Path(str(src).replace("\\\\?\\", "")).parent != Path(str(dst).replace("\\\\?\\", "")).parent:
                raise OSError(18, "The system cannot move the file to a different disk drive")
            return self.original(src, dst, *args, **kwargs)

        os.replace = replace
        return self

    def __exit__(self, *exc):
        os.replace = self.original


class ArchiveTests(unittest.TestCase):
    def make(self, root: Path):
        events, archive = root / "SaveGames", root / "logs" / "ito_events" / "it_takes_one_007"
        events.mkdir()
        return events, archive

    def test_cross_volume_archive_copies_verifies_and_removes(self):
        with isolated_dir("archive") as root, CrossVolume():
            events, archive = self.make(root)
            name = slots(1, "Menu", "lobby entered")[0]
            (events / name).write_bytes(b"payload")
            (events / "SaveData.sav").write_bytes(b"game save")
            log = session.SessionLog(root / "it_takes_one_007.log", echo=None)
            importer = session.EventImporter(log, events, archive, root / "before", started=0)
            importer.poll()
            importer.emit(final=True)
            log.close()
            self.assertEqual(importer.unmoved, [])
            self.assertEqual((archive / name).read_bytes(), b"payload")
            self.assertEqual(sorted(p.name for p in events.iterdir()), ["SaveData.sav"])
            self.assertEqual((events / "SaveData.sav").read_bytes(), b"game save")
            self.assertEqual([p.name for p in archive.iterdir()], [name])

    def test_existing_archive_is_never_overwritten(self):
        with isolated_dir("archive") as root:
            events, archive = self.make(root)
            name = slots(2, "Menu", "x")[0]
            archive.mkdir(parents=True)
            (archive / name).write_bytes(b"earlier session")
            (events / name).write_bytes(b"this session")
            session.archive_event_file(events / name, events, archive)
            self.assertEqual((archive / name).read_bytes(), b"earlier session")
            duplicates = [p for p in archive.iterdir() if ".dup" in p.name]
            self.assertEqual([p.read_bytes() for p in duplicates], [b"this session"])
            self.assertFalse((events / name).exists())

    def test_identical_copy_already_archived_only_removes_the_original(self):
        with isolated_dir("archive") as root:
            events, archive = self.make(root)
            name = slots(3, "Menu", "x")[0]
            archive.mkdir(parents=True)
            (archive / name).write_bytes(b"same")
            (events / name).write_bytes(b"same")
            session.archive_event_file(events / name, events, archive)
            self.assertEqual([p.name for p in archive.iterdir()], [name])
            self.assertFalse((events / name).exists())

    def test_paths_beyond_the_windows_limit_are_archived(self):
        with isolated_dir("long") as root:
            events, archive = root / "SaveGames", root / ("a" * 120) / ("b" * 120)
            events.mkdir()
            name = slots(5, "Menu", "x" * 60)[0]
            (events / name).write_bytes(b"payload")
            stored = session.archive_event_file(events / name, events, archive)
            self.assertGreater(len(str(stored)), 260)
            with open(session._long_path(stored), "rb") as handle:
                self.assertEqual(handle.read(), b"payload")
            self.assertFalse((events / name).exists())
            os.remove(session._long_path(stored))

    @unittest.skipUnless(os.name == "nt", "extended-length paths are Windows only")
    def test_extended_length_paths_use_only_backslashes(self):
        text = session._long_path("C:/" + "folder/" * 40 + "event.sav")
        self.assertTrue(text.startswith("\\\\?\\C:\\"), text)
        self.assertNotIn("/", text)

    def test_game_saves_and_foreign_paths_are_refused(self):
        with isolated_dir("archive") as root:
            events, archive = self.make(root)
            (events / "SaveData.sav").write_bytes(b"keep")
            elsewhere = root / "other"
            elsewhere.mkdir()
            event_name = slots(4, "Menu", "x")[0]
            (elsewhere / event_name).write_bytes(b"x")
            for path in (events / "SaveData.sav", elsewhere / event_name):
                with self.subTest(path=path.name), self.assertRaises(ValueError):
                    session.archive_event_file(path, events, archive)
            self.assertEqual((events / "SaveData.sav").read_bytes(), b"keep")
            self.assertTrue((elsewhere / event_name).is_file())
            self.assertFalse(archive.exists())

    def test_failures_keep_the_file_and_are_reported_once_per_cause(self):
        with isolated_dir("archive") as root:
            events, archive = self.make(root)
            names = [slots(k, "Menu", f"event {k}")[0] for k in range(1, 6)]
            for name in names:
                (events / name).write_bytes(b"x")
            original = session.shutil.copy2

            def locked(*args, **kwargs):
                raise PermissionError(13, "The process cannot access the file because it is being used by another process")

            session.shutil.copy2 = locked
            try:
                log = session.SessionLog(root / "it_takes_one_007.log", echo=None)
                importer = session.EventImporter(log, events, archive, root / "before", started=0)
                importer.poll()
                importer.emit(final=True)
                log.close()
            finally:
                session.shutil.copy2 = original
            self.assertEqual(sorted(p.name for p in events.iterdir()), sorted(names))
            summary = importer.failure_summary()
            self.assertEqual(len(summary), 1)
            self.assertIn("5 event file(s) could not be archived", summary[0])
            self.assertIn("PermissionError", summary[0])
            self.assertIn("being used by another process", summary[0])
            self.assertEqual(list(archive.glob("*.partial")), [])

    def test_leftovers_are_recovered_and_a_rewritten_slot_is_imported_again(self):
        with isolated_dir("archive") as root:
            events, archive = self.make(root)
            name = slots(1, "Menu", "same slot name")[0]
            leftover = events / name
            leftover.write_bytes(b"")
            os.utime(leftover, (1_000_000_000, 1_000_000_000))
            log = session.SessionLog(root / "it_takes_one_007.log", echo=None)
            importer = session.EventImporter(log, events, archive, root / "before", started=2_000_000_000)
            importer.poll()
            leftover.write_bytes(b"")
            os.utime(leftover, (2_000_000_100, 2_000_000_100))
            importer.poll()
            importer.emit(final=True)
            log.close()
            text = (root / "it_takes_one_007.log").read_text(encoding="utf-8")
            self.assertIn("[recovered] [ItTakesOne] [Menu] #00001 same slot name", text)
            self.assertEqual(text.count("#00001 same slot name"), 2)
            self.assertTrue((root / "before" / name).is_file())
            self.assertTrue((archive / name).is_file())
            self.assertEqual(list(events.iterdir()), [])


class EventPruningTests(unittest.TestCase):
    def fill(self, root, sessions):
        for number in sessions:
            for name in (f"it_takes_one_{number:03d}", f"before_it_takes_one_{number:03d}"):
                (root / name).mkdir(parents=True)
                for slot in (slots(1, "Menu", "shown")[0], slots(1, "Menu", "shown")[0].replace(".sav", ".dup1.sav")):
                    (root / name / slot).write_bytes(b"x")

    def names(self, root):
        return sorted(path.name for path in root.iterdir())

    def test_only_the_newest_sessions_keep_their_raw_events(self):
        with isolated_dir("prune") as temp:
            root = temp / "ito_events"
            self.assertEqual(session.prune_events(root), 0)
            self.fill(root, (2, 9, 10, 11, 100, 1000, 1001))
            self.assertEqual(session.prune_events(root, 5), 8)
            self.assertEqual(self.names(root), sorted(f"{prefix}it_takes_one_{number}" for number in ("010", "011", "100", "1000", "1001") for prefix in ("", "before_")))
            self.assertEqual(session.prune_events(root, 5), 0)

    def test_what_is_not_an_event_stays(self):
        with isolated_dir("prune") as temp:
            root = temp / "ito_events"
            self.fill(root, (1, 2, 3))
            for rel in ("it_takes_one_001/SaveData.Nuts", "it_takes_one_002/notes/x.sav", "mine_001/itp_00001_01_01_Menu_x.sav"):
                (root / rel).parent.mkdir(exist_ok=True)
                (root / rel).write_bytes(b"mine")
            session.prune_events(root, 1)
            self.assertEqual(self.names(root), ["before_it_takes_one_003", "it_takes_one_001", "it_takes_one_002", "it_takes_one_003", "mine_001"])
            self.assertEqual([self.names(root / name) for name in ("it_takes_one_001", "it_takes_one_002", "mine_001")], [["SaveData.Nuts"], ["notes"], ["itp_00001_01_01_Menu_x.sav"]])

    @unittest.skipUnless(sys.platform == "win32", "junctions are a Windows feature")
    def test_links_are_never_followed(self):
        with isolated_dir("prune") as temp:
            root, elsewhere = temp / "ito_events", temp / "elsewhere"
            self.fill(root, (2, 3))
            self.fill(elsewhere, (1,))
            link = root / "it_takes_one_001"
            subprocess.run(["cmd", "/c", "mklink", "/J", windows(link), windows(elsewhere / "it_takes_one_001")], check=True, capture_output=True, timeout=30)
            try:
                session.prune_events(root, 1)
                self.assertEqual(len(self.names(elsewhere / "it_takes_one_001")), 2)
                self.assertIn("it_takes_one_001", self.names(root))
            finally:
                link.rmdir()


BOX = ("Angelscript code failed to compile at engine startup.\nVarious assets will not load correctly.\n\n"
       "ItTakesOne/ItoPuzzle.as:\n  (169, 68): Can't implicitly convert from 'AActor' to 'APistonLauncher'.\n")
FATAL = "LowLevelFatalError [File:Unknown] [Line: 90] Compiled in export /Script/Angelscript/InputButtonWidget not found"


class CompileErrorTests(unittest.TestCase):
    """The box reader is replaced: no window is created or needed."""

    def capture(self, texts):
        with isolated_dir("session_compile") as root:
            log = session.SessionLog(root / "session.log", echo=lambda line: None)
            errors = compile_dialog.CompileErrors(log, read=lambda pid: texts)
            errors.poll(1)
            errors.poll(1)
            errors.explain(FATAL)
            log.close()
            return (root / "session.log").read_text(encoding="utf-8")

    def test_every_line_of_the_compile_box_reaches_the_session_log_once(self):
        text = self.capture(["OK", BOX])
        for line in BOX.splitlines():
            self.assertIn(f"[script-compile] {line}\n", text)
        self.assertEqual(text.count("(169, 68)"), 1)
        self.assertIn("did not compile", text)
        self.assertNotIn("[script-compile] OK", text)

    def test_a_compile_crash_without_a_captured_box_says_how_to_get_the_text(self):
        text = self.capture(["Unrelated message"])
        self.assertNotIn("[script-compile]", text)
        self.assertIn("no error window was seen", text)
        self.assertIn(compile_dialog.SAVE_BY_HAND, text)

    def test_the_engine_drawn_error_window_is_recorded_once_by_its_title(self):
        text = self.capture([compile_dialog.WINDOW_TITLE])
        self.assertEqual(text.count("is showing its 'Angelscript Compile Errors' window"), 1)
        self.assertIn("the game showed its 'Angelscript Compile Errors' window", text)
        self.assertNotIn("Ctrl+C", text)

    def test_reading_a_process_without_windows_finds_nothing(self):
        self.assertEqual(compile_dialog.window_texts(0xFFFFFFF0), [])


class StagingTests(unittest.TestCase):
    def test_staged_engine_log_is_consolidated_then_removed(self):
        with isolated_dir("staging") as root:
            staging = session.staging_root(root)
            folder = staging / "it_takes_one_003"
            folder.mkdir(parents=True)
            (folder / "engine.log").write_text("LogInit: started\nScript error: x\n", encoding="utf-8")
            (folder / "other.txt").write_text("not ours", encoding="utf-8")
            log = session.SessionLog(root / "it_takes_one_004.log", echo=None)
            session.recover_staging(log, staging, "it_takes_one_004")
            log.close()
            text = (root / "it_takes_one_004.log").read_text(encoding="utf-8")
            self.assertIn("[recovered it_takes_one_003] Script error: x", text)
            self.assertIn("left untouched", text)
            self.assertFalse((folder / "engine.log").exists())
            self.assertTrue((folder / "other.txt").is_file())

    def test_refuses_folders_outside_the_staging_root(self):
        with isolated_dir("staging") as root:
            outside = root / "it_takes_one_002"
            outside.mkdir()
            (outside / "engine.log").write_text("keep", encoding="utf-8")
            log = session.SessionLog(root / "x.log", echo=None)
            session.drain_staged(log, outside, session.staging_root(root), "engine")
            log.close()
            self.assertTrue((outside / "engine.log").is_file())


@unittest.skipUnless(PWSH, "PowerShell is not available")
class DiagnosisTests(unittest.TestCase):
    """What the session log concludes for each way a simulated game can end."""
    HINT = "nonzero exit: AngelScript compile errors"
    AFTER_CRASH = "nonzero exit after a gameplay crash"

    def session(self, **how):
        with isolated_dir("diagnosis") as root:
            return simulated_session(root, **how)

    def assert_log(self, text, present=(), absent=()):
        for part in present:
            self.assertIn(part, text)
        for part in absent:
            self.assertNotIn(part, text)

    def test_a_crash_during_gameplay(self):
        outcome, text = self.session(code=3, events=2, crash="Unhandled Exception: EXCEPTION_ACCESS_VIOLATION reading address 0x0")
        self.assertEqual(outcome.state, session.CRASHED)
        self.assert_log(text, [self.AFTER_CRASH, "[crash] gameplay crash", "2 mod event(s)"], [self.HINT, "did not compile"])

    def test_scripts_that_do_not_compile_with_the_errors_on_screen(self):
        outcome, text = self.session(code=3, dialog=(f"ItoMenu.as: {compile_dialog.MARKER} in line 4",), crash=compile_dialog.FATAL)
        self.assertEqual(outcome.state, session.CRASHED)
        self.assert_log(text, ["[script-compile] ItoMenu.as", "the [script-compile] lines above are the cause"], [self.HINT, self.AFTER_CRASH])

    def test_scripts_that_do_not_compile_with_nothing_read_from_the_screen(self):
        _outcome, text = self.session(code=3, crash=compile_dialog.FATAL)
        self.assert_log(text, ["no error window was seen", self.HINT], [self.AFTER_CRASH, "[script-compile]"])

    def test_an_error_exit_that_says_nothing(self):
        outcome, text = self.session(code=3)
        self.assertEqual((outcome.state, outcome.code), (session.START_FAILED, 3))
        self.assert_log(text, [self.HINT, "no new UE crash report", "evidence: none", "exit code 3"], [self.AFTER_CRASH])

    def test_a_failure_before_the_process_exists(self):
        outcome, text = self.session(start_error=OSError(22, "The program needs elevation"))
        self.assertEqual(outcome.state, session.NOT_CREATED)
        self.assert_log(text, ["the game process could not be created", "The program needs elevation", f"result: {session.NOT_CREATED}"],
                        [self.HINT, self.AFTER_CRASH, "process created, PID", "game exited", "exit code"])

    def test_a_normal_end(self):
        outcome, text = self.session(events=1)
        self.assertEqual(outcome.state, session.MOD_CONFIRMED)
        self.assert_log(text, [f"result: {session.MOD_CONFIRMED}, session 001, exit code 0"], [self.HINT, self.AFTER_CRASH])

    def test_exit_code_130(self):
        outcome, text = self.session(code=130)
        self.assertEqual((outcome.state, outcome.code), (session.INTERRUPTED, 130))
        self.assert_log(text, ["game exited with code 130"], [self.HINT, self.AFTER_CRASH])

    def test_no_evidence_of_the_mod(self):
        outcome, text = self.session()
        self.assertEqual(outcome.state, session.UNPROVEN)
        self.assert_log(text, ["no mod event file appeared", "evidence: none", f"result: {session.UNPROVEN}"], [self.HINT, self.AFTER_CRASH])

    def test_a_launcher_error_while_the_game_runs_is_not_blamed_on_the_scripts(self):
        outcome, text = self.session(launcher_error=RuntimeError("disk gone"))
        self.assertEqual(outcome.state, session.INTERRUPTED)
        self.assert_log(text, ["launcher error: RuntimeError: disk gone", f"result: {session.INTERRUPTED}, session 001, RuntimeError: disk gone"],
                        [self.HINT, "game exited", "exit code 1"])


@unittest.skipUnless(sys.platform == "win32", "tools\\play.ps1 needs Windows")
class LauncherTests(unittest.TestCase):
    def setUp(self):
        self._dir = isolated_dir("session")
        self.root = self._dir.__enter__()
        self.setup = SyntheticSetup(self.root)
        self.setup.__enter__()
        self.assertEqual(self.setup.prepare(), 0)
        self.profiles = self.root / "profiles.json"
        common.write_json(self.profiles, self.setup.profiles)
        self.logs = self.root / "logs"
        self.saves = self.root / "saves"
        self.events = self.saves / "Saved" / "SaveGames"
        self.events.mkdir(parents=True)
        (self.saves / "Settings.Nuts").write_bytes(b"save")
        self.fake = self.root / "fake_game.py"
        self.fake.write_text(FAKE_GAME, encoding="utf-8")

    def tearDown(self):
        self.setup.__exit__(None, None, None)
        self._dir.__exit__(None, None, None)

    def launch(self, *, exit_code=0, stdout=(), stderr=(), slot_names=(), crash=False):
        plan = {"stdout": list(stdout), "stderr": list(stderr), "events": str(self.events), "slots": list(slot_names), "exit": exit_code,
                "crash": str(self.saves / "Saved" / "Crashes" / "UE4CC-fake_0001") if crash else "", "crash_context": CRASH_CONTEXT}
        plan_path = self.root / "plan.json"
        plan_path.write_text(json.dumps(plan), encoding="utf-8")
        env = {**os.environ, "ITO_PROFILES": str(self.profiles), "ITO_MOD": str(self.setup.mod), "ITO_SAVE_DIR": str(self.saves), "ITO_FAKE_PLAN": str(plan_path)}
        arguments = [PWSH, "-NoProfile", "-NonInteractive", "-File", str(LAUNCH), "-Game", str(self.setup.game), "-Prepared", str(self.setup.out),
                     "-LogDirectory", str(self.logs), "-Executable", sys.executable, "-EngineArguments", str(self.fake)]
        return subprocess.run(arguments, env=env, capture_output=True, text=True, timeout=180, stdin=subprocess.DEVNULL)

    def log_files(self):
        return sorted(p.name for p in self.logs.iterdir() if p.is_file())

    def test_normal_exit_writes_everything_to_one_log(self):
        names = slots(1, "Puzzle", "Cody pressed BP_GroundPoundButton_2; partner BP_GroundPoundButton2 " + "z" * 120)
        result = self.launch(stdout=["engine says hi"], stderr=["Setting breakpad minidump AppID = 1426210"], slot_names=names)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.log_files(), [".it_takes_one_log_sequence", "it_takes_one_001.log"])
        text = (self.logs / "it_takes_one_001.log").read_text(encoding="utf-8")
        for needle in ("[session] It Takes One", "[session] fingerprint", "[session] settings", "[session] backed up 1 save file(s)",
                       "[stdout] fake game argv", "[stdout] engine says hi", "[stderr] Setting breakpad minidump AppID = 1426210",
                       "[ItTakesOne] [Puzzle] #00001 Cody pressed BP_GroundPoundButton_2; partner BP_GroundPoundButton2 " + "z" * 120,
                       "game exited with code 0", "stdout 2 line(s), stderr 1 line(s)", "no new UE crash report", "evidence: 1 mod event(s)", f"result: {session.MOD_CONFIRMED}, session 001, exit code 0"):
            self.assertIn(needle, text)
        self.assertEqual(list(self.events.iterdir()), [])
        self.assertEqual(len(list((self.logs / "ito_events" / "it_takes_one_001").iterdir())), len(names))
        self.assertFalse((self.logs / session.STAGING).exists())

    def test_error_exit_and_crash_report_end_in_the_same_log(self):
        result = self.launch(exit_code=3, stderr=["Fatal error!"], crash=True)
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        text = (self.logs / "it_takes_one_001.log").read_text(encoding="utf-8")
        for needle in ("[stderr] Fatal error!", "game exited with code 3", "[crash] CrashType: Crash",
                       "[crash] ErrorMessage: Unhandled Exception: EXCEPTION_ACCESS_VIOLATION", "nonzero exit", f"result: {session.CRASHED}, session 001, exit code 3"):
            self.assertIn(needle, text)
        self.assertEqual(self.log_files(), [".it_takes_one_log_sequence", "it_takes_one_001.log"])

    def test_numbering_continues_and_earlier_sessions_are_kept(self):
        self.logs.mkdir()
        earlier = {"it_takes_one_005.log": b"old session\r\n", "it_takes_one_005_stderr.log": b"old stderr\r\n"}
        for name, data in earlier.items():
            (self.logs / name).write_bytes(data)
        for _ in range(2):
            self.assertEqual(self.launch().returncode, 0)
        for name, data in earlier.items():
            self.assertEqual((self.logs / name).read_bytes(), data)
        self.assertEqual([n for n in self.log_files() if n.endswith(".log")],
                         ["it_takes_one_005.log", "it_takes_one_005_stderr.log", "it_takes_one_006.log", "it_takes_one_007.log"])
        self.assertEqual((self.logs / ".it_takes_one_log_sequence").read_text(encoding="utf-8"), "7")

    def test_leftovers_of_an_interrupted_session_are_recovered(self):
        staged = self.logs / session.STAGING / "it_takes_one_000"
        staged.mkdir(parents=True)
        (staged / "engine.log").write_text("Script compile error in ItoLog.as\n", encoding="utf-8")
        stale = self.events / slots(12, "View", "split (gameplay)")[0]
        stale.write_bytes(b"")
        os.utime(stale, (1_000_000_000, 1_000_000_000))
        self.assertEqual(self.launch().returncode, 0)
        text = (self.logs / "it_takes_one_001.log").read_text(encoding="utf-8")
        self.assertIn("[recovered it_takes_one_000] Script compile error in ItoLog.as", text)
        self.assertIn("[recovered] [ItTakesOne] [View] #00012 split (gameplay)", text)
        self.assertFalse((self.logs / session.STAGING).exists())
        self.assertTrue((self.logs / "ito_events" / "before_it_takes_one_001" / stale.name).is_file())

    def test_the_launcher_log_hides_the_steam_id_and_keeps_the_warning(self):
        result = self.launch(stderr=["Caching Steam ID:  76561190000000001", "Setting breakpad minidump AppID = 1426210"])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        text = (self.logs / "it_takes_one_001.log").read_text(encoding="utf-8")
        self.assertNotIn("76561190000000001", text + result.stdout)
        self.assertIn("[stderr] Caching Steam ID:  <steam id>", text)
        self.assertIn("AppID = 1426210", text)

    def test_every_session_backs_the_saves_up_once_and_never_writes_them(self):
        save = self.saves / "Settings.Nuts"
        for number, data in ((1, b"first save"), (2, b"second save")):
            save.write_bytes(data)
            stamp = save.stat().st_mtime_ns
            self.assertEqual(self.launch().returncode, 0)
            self.assertEqual((save.read_bytes(), save.stat().st_mtime_ns), (data, stamp), "the player's save is only read")
            self.assertEqual((self.logs / "save_backups" / f"it_takes_one_{number:03d}" / save.name).read_bytes(), data)
        self.assertEqual((self.logs / "save_backups" / "it_takes_one_001" / save.name).read_bytes(), b"first save", "an earlier backup stays")

    def test_a_restarted_log_sequence_never_writes_over_an_earlier_backup(self):
        earlier = self.logs / "save_backups" / "it_takes_one_001"
        earlier.mkdir(parents=True)
        (earlier / "Settings.Nuts").write_bytes(b"older save")
        self.assertEqual(self.launch().returncode, 0)
        self.assertEqual((earlier / "Settings.Nuts").read_bytes(), b"older save")
        self.assertEqual((self.logs / "save_backups" / "it_takes_one_001_2" / "Settings.Nuts").read_bytes(), b"save")

    def test_the_game_does_not_start_when_a_save_cannot_be_backed_up(self):
        self.logs.mkdir(parents=True)
        (self.logs / "save_backups").write_bytes(b"a file where the backup folder goes")
        result = self.launch(stdout=["the game ran"])
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("the game ran", result.stdout + (self.logs / "it_takes_one_001.log").read_text(encoding="utf-8"))
        self.assertEqual((self.saves / "Settings.Nuts").read_bytes(), b"save")

    def test_launcher_keeps_no_separate_output_files(self):
        launch = LAUNCH.read_text(encoding="utf-8")
        for needle in ("_stdout.log", "_stderr.log", "_game.log", "RedirectStandardOutput", "Start-Process"):
            self.assertNotIn(needle, launch)
        self.assertIn("session.py", launch)


if __name__ == "__main__":
    unittest.main()
