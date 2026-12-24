import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import PREPARED, REAL_GAME, ROOT, common, install_profile, isolated_dir, tree_digest

import as_compile as ac  # noqa: E402
import overlay  # noqa: E402
import overlay_compile  # noqa: E402
import prepare_game  # noqa: E402
import ue_assets  # noqa: E402


class FakeMemory:
    """Separate regions at fixed addresses; reading outside them fails like ReadProcessMemory."""

    def __init__(self):
        self.regions: list[tuple[int, bytearray]] = []
        self.next = 0x10000

    def alloc(self, data: bytes) -> int:
        address = self.next
        self.regions.append((address, bytearray(data)))
        self.next += ((len(data) + 0xFFF) & ~0xFFF) + 0x1000
        return address

    def read(self, address: int, size: int) -> bytes:
        for base, data in self.regions:
            if base <= address and address + size <= base + len(data):
                return bytes(data[address - base:address - base + size])
        raise ac.ProbeError(f"unmapped 0x{address:x}")

    def fstring(self, text: str) -> bytes:
        if not text:
            return struct.pack("<Qii", 0, 0, 0)
        return struct.pack("<Qii", self.alloc((text + "\0").encode("utf-16-le")), len(text) + 1, len(text) + 1)

    def tarray(self, items: list[bytes]) -> bytes:
        if not items:
            return struct.pack("<Qii", 0, 0, 0)
        return struct.pack("<Qii", self.alloc(b"".join(items)), len(items), len(items) + 2)

    def diagnostic(self, message: str, row: int, column: int, error: bool, info: bool = False) -> bytes:
        return (self.fstring(message) + struct.pack("<iiBB", row, column, error, info)).ljust(0x20, b"\0")

    def diagnostic_map(self, entries: list[tuple[str, str, list[bytes]] | None], heap_flags: bool = False) -> int:
        """A TMap's sparse array; None leaves a freed slot."""
        elements, flags = [], 0
        for index, entry in enumerate(entries):
            if entry is None:
                elements.append(b"\xcd" * 0x38)
                continue
            key, name, items = entry
            elements.append(self.fstring(key) + self.fstring(name) + self.tarray(items) + struct.pack("<ii", -1, 0))
            flags |= 1 << index
        data = self.alloc(b"".join(elements))
        count = len(entries)
        free = sum(entry is None for entry in entries)
        flag_bytes = struct.pack("<I", flags).ljust(16, b"\0")
        heap = self.alloc(flag_bytes) if heap_flags else 0
        inline = b"\0" * 16 if heap_flags else flag_bytes
        header = struct.pack("<Qii", data, count, count) + inline + struct.pack("<Qii", heap, count, 128) \
            + struct.pack("<ii", 1 if free else -1, free)
        return self.alloc(header)


def run_hit(diagnostics, modules, files, succeeded=True) -> ac.Run:
    return ac.Run("hit", 12.5, ac.Compile(succeeded, diagnostics, modules, files))


SCRIPT_ROOT = Path(r"D:\ItTakesOne\.ito_compile\stage_x\Nuts\Script")


class MemoryLayoutTests(unittest.TestCase):
    def test_diagnostics_skip_freed_slots_and_read_every_field(self):
        memory = FakeMemory()
        address = memory.diagnostic_map([
            ("ItTakesOne.ItoSolo", str(SCRIPT_ROOT / "ItTakesOne" / "ItoSolo.as"),
             [memory.diagnostic("Compiling void ItoSolo::Tick()", 10, 1, False, True),
              memory.diagnostic("No matching signatures to 'GetController()'", 12, 9, True)]),
            None,
            ("Cake.Thing", "../../../Nuts/Script/Cake/Thing.as", [memory.diagnostic("Unused variable", 3, 2, False)]),
        ])
        found = ac.read_diagnostics(memory.read, address)
        self.assertEqual([(d.severity, d.row, d.column) for d in found], [("info", 10, 1), ("error", 12, 9), ("warning", 3, 2)])
        self.assertEqual(found[1].message, "No matching signatures to 'GetController()'")
        self.assertTrue(found[0].file.endswith("ItoSolo.as"))

    def test_flags_beyond_the_inline_words_are_read_from_the_heap(self):
        memory = FakeMemory()
        address = memory.diagnostic_map([("A", "A.as", [memory.diagnostic("x", 1, 1, True)]), None], heap_flags=True)
        self.assertEqual([d.file for d in ac.read_diagnostics(memory.read, address)], ["A.as"])

    def test_modules_and_files(self):
        memory = FakeMemory()
        refs = [struct.pack("<QQ", memory.alloc(memory.fstring(name) + b"\0" * 64), 0) for name in ("ItTakesOne.ItoSolo", "Cake.Thing")]
        modules = memory.alloc(memory.tarray(refs))
        files = memory.alloc(memory.tarray([memory.fstring("ItTakesOne/ItoSolo.as") + memory.fstring(r"E:\x\ItoSolo.as")]))
        self.assertEqual(ac.read_modules(memory.read, modules), ["ItTakesOne.ItoSolo", "Cake.Thing"])
        self.assertEqual(ac.read_files(memory.read, files), [("ItTakesOne/ItoSolo.as", r"E:\x\ItoSolo.as")])

    def test_implausible_containers_give_no_verdict_instead_of_garbage(self):
        memory = FakeMemory()
        for header in (struct.pack("<Qii", 0x1234, -1, 4), struct.pack("<Qii", 0, 3, 3), struct.pack("<Qii", 0x1234, 9, 2),
                       struct.pack("<Qii", 0x1234, ac.MAX_ITEMS + 1, ac.MAX_ITEMS + 1)):
            with self.subTest(header.hex()):
                with self.assertRaises(ac.ProbeError):
                    ac.read_tarray(memory.read, memory.alloc(header), 16)
        with self.assertRaises(ac.ProbeError):
            ac.read_fstring(memory.read, memory.alloc(struct.pack("<Qii", 0, 5, 5)))
        flags_disagree = memory.alloc(struct.pack("<Qii", memory.alloc(b"\0" * 0x70), 2, 2) + struct.pack("<I", 1).ljust(16, b"\0")
                                      + struct.pack("<Qii", 0, 2, 128) + struct.pack("<ii", -1, 0))
        with self.assertRaises(ac.ProbeError):
            ac.read_sparse(memory.read, flags_disagree, 0x38)

    def test_the_breakpoint_reader_needs_the_manager_and_the_frame_to_agree(self):
        memory = FakeMemory()
        diagnostics = memory.diagnostic_map([])
        manager_block = memory.alloc(struct.pack("<B", 1).ljust(8, b"\0") + memory.read(diagnostics, 56))
        base = memory.alloc(struct.pack("<Q", manager_block))
        frame = memory.alloc(b"\x01".ljust(0x10, b"\0") + memory.tarray([]) + memory.tarray([]))
        probe = ac.Probe("test", 0, 0, 0, 8, 0, 0x10, 0x20, [])
        result = ac.read_compile(probe)(memory.read, base, frame)
        self.assertEqual((result.succeeded, result.diagnostics, result.modules, result.files), (True, [], [], []))
        frame_disagrees = memory.alloc(b"\x00".ljust(0x10, b"\0") + memory.tarray([]) + memory.tarray([]))
        with self.assertRaises(ac.ProbeError):
            ac.read_compile(probe)(memory.read, base, frame_disagrees)


class VerdictTests(unittest.TestCase):
    REQUIRED = {"ItTakesOne/ItoSolo.as", "Vino/Interactions/DoubleInteractComponent.as"}
    FILES = [("ItTakesOne/ItoSolo.as", ""), ("Vino/Interactions/DoubleInteractComponent.as", ""), ("Cake/Thing.as", "")]
    MODULES = ["ItTakesOne.ItoSolo", "Vino.Interactions.DoubleInteractComponent", "Cake.Thing"]

    def test_success_needs_every_required_module_compiled(self):
        verdict = ac.evaluate(run_hit([], self.MODULES, self.FILES), SCRIPT_ROOT, self.REQUIRED)
        self.assertEqual(verdict.code, ac.EXIT_COMPILED, verdict.summary)
        self.assertIn("required modules found: 2/2", verdict.lines[0])
        verdict = ac.evaluate(run_hit([], self.MODULES[1:], self.FILES), SCRIPT_ROOT, self.REQUIRED)
        self.assertEqual(verdict.code, ac.EXIT_NO_VERDICT)
        self.assertIn("ItTakesOne/ItoSolo.as", verdict.summary)

    def test_errors_are_reported_with_file_line_column_and_source(self):
        diagnostics = [ac.Diagnostic(str(SCRIPT_ROOT / "ItTakesOne/ItoSolo.as"), 4, 3, "info", "Compiling void Run()"),
                       ac.Diagnostic(str(SCRIPT_ROOT / "ItTakesOne/ItoSolo.as"), 5, 9, "error", "No matching signatures")]
        verdict = ac.evaluate(run_hit(diagnostics, self.MODULES, self.FILES, succeeded=False), SCRIPT_ROOT, self.REQUIRED,
                              display=lambda rel: "mod/Script/" + rel, source_line=lambda rel, row: "\t\tPlayer.GetController();")
        self.assertEqual(verdict.code, ac.EXIT_ERRORS)
        self.assertIn("mod/Script/ItTakesOne/ItoSolo.as(4,3): info: Compiling void Run()", verdict.lines)
        self.assertIn("mod/Script/ItTakesOne/ItoSolo.as(5,9): error: No matching signatures", verdict.lines)
        self.assertIn("    Player.GetController();", verdict.lines)

    def test_a_failed_compile_without_diagnostics_and_runs_without_a_hit(self):
        verdict = ac.evaluate(run_hit([], self.MODULES, self.FILES, succeeded=False), SCRIPT_ROOT, self.REQUIRED)
        self.assertEqual(verdict.code, ac.EXIT_ERRORS)
        self.assertIn("without an error diagnostic", verdict.summary)
        self.assertEqual(ac.evaluate(ac.Run("exited", 3.0, exit_code=1), SCRIPT_ROOT, set()).code, ac.EXIT_NO_VERDICT)
        self.assertEqual(ac.evaluate(ac.Run("timeout", 900.0), SCRIPT_ROOT, set()).code, ac.EXIT_NO_VERDICT)

    def test_warnings_do_not_fail(self):
        diagnostics = [ac.Diagnostic("Cake/Thing.as", 1, 1, "warning", "Unused")]
        verdict = ac.evaluate(run_hit(diagnostics, self.MODULES, self.FILES), SCRIPT_ROOT, self.REQUIRED)
        self.assertEqual(verdict.code, ac.EXIT_COMPILED)
        self.assertIn("Cake/Thing.as(1,1): warning: Unused", verdict.lines)
        self.assertEqual(([d.message for _, d in verdict.warnings], verdict.errors), (["Unused"], []))

    def test_engine_paths_map_to_script_paths(self):
        self.assertEqual(ac.script_rel(str(SCRIPT_ROOT / "ItTakesOne" / "ItoSolo.as"), SCRIPT_ROOT), "ItTakesOne/ItoSolo.as")
        self.assertEqual(ac.script_rel("../../../Nuts/Script/Cake/Thing.as", SCRIPT_ROOT), "Cake/Thing.as")
        self.assertEqual(ac.script_rel("Cake/Thing.as", SCRIPT_ROOT), "Cake/Thing.as")
        self.assertIsNone(ac.script_rel(r"C:\elsewhere\Thing.as", SCRIPT_ROOT))
        self.assertEqual(ac.module_key("ItTakesOne/ItoSolo.as"), ac.module_key("ItTakesOne.ItoSolo"))

    def test_patched_scripts_and_repository_display(self):
        manifest = {"patches": [{"path": "Nuts/Script/Vino/Interactions/DoubleInteractComponent.as",
                                 "patch": "patches/Vino/Interactions/DoubleInteractComponent.as.diff"}]}
        patches = ac.patched_scripts(manifest)
        display = ac.repo_display(patches)
        self.assertEqual(display("ItTakesOne/ItoSolo.as"), "mod/Script/ItTakesOne/ItoSolo.as")
        self.assertIn("[patched by mod/patches/Vino/Interactions/DoubleInteractComponent.as.diff]",
                      display("Vino/Interactions/DoubleInteractComponent.as"))
        self.assertEqual(display(f"{ac.FIXTURE_DIR}/Ternary.as"), "tests/compile_fixtures/Ternary.as")


class FixtureTests(unittest.TestCase):
    def test_each_fixture_marks_one_line_and_the_control_marks_none(self):
        expected = ac.fixture_expectations()
        self.assertEqual(expected.pop("Valid.as"), ("", set()))
        self.assertGreaterEqual(len(expected), 9)
        for name, (severity, lines) in expected.items():
            with self.subTest(name):
                self.assertEqual(severity, "warning" if name == "ShadowedProperty.as" else "error")
                self.assertEqual(len(lines), 1)

    def test_the_known_good_revision_is_pinned(self):
        self.assertTrue(ac.KNOWN_GOOD_REVISION.startswith("bbc3bbe"))
        self.assertEqual(len(ac.KNOWN_GOOD_REVISION), 40)

    def test_fixture_classes_do_not_collide_with_the_mod(self):
        names = []
        for path in ac.FIXTURES.glob("*.as"):
            names += [n for n in re.findall(r"^class (\w+)", path.read_text(encoding="utf-8"), flags=re.MULTILINE)
                      if n.startswith(("UItoFixture", "AItoFixture"))]
        self.assertEqual(len(names), len(set(names)))
        mod_text = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "mod" / "Script").rglob("*.as"))
        for name in names:
            self.assertNotIn(name, mod_text)

    def test_judging_fixture_errors_and_warnings(self):
        def found(rel, row, severity, message):
            return rel, ac.Diagnostic("x", row, 1, severity, message)

        expected = {"Ternary.as": ("error", {6}), "IsValidNamespace.as": ("error", {6}), "Valid.as": ("", set()),
                    "ShadowedProperty.as": ("warning", {9}), "Silent.as": ("warning", {1}), "Lenient.as": ("error", {4})}
        verdict = ac.Verdict(ac.EXIT_ERRORS, "", errors=[
            found(f"{ac.FIXTURE_DIR}/Ternary.as", 6, "error", "Can't implicitly convert"),
            found(f"{ac.FIXTURE_DIR}/Valid.as", 2, "error", "oops"),
            found("ItTakesOne/ItoSolo.as", 9, "error", "other")], warnings=[
            found(f"{ac.FIXTURE_DIR}/ShadowedProperty.as", 9, "warning", "hides a property"),
            found(f"{ac.FIXTURE_DIR}/Lenient.as", 4, "warning", "only a warning"),
            found("Cake/Thing.as", 1, "warning", "unrelated")])
        detected, undetected, unexpected = ac.judge_fixtures(expected, verdict)
        self.assertEqual([line.split(":")[:2] for line in detected],
                         [["Ternary.as", " error"], ["ShadowedProperty.as", " warning"]])
        self.assertEqual(undetected, ["IsValidNamespace.as", "Silent.as", "Lenient.as"])
        self.assertEqual(len(unexpected), 2)


def synthetic_pe(path: Path, entry: int, code: bytes) -> None:
    head = bytearray(0x400)
    head[0:2] = b"MZ"
    struct.pack_into("<I", head, 0x3C, 0x40)
    head[0x40:0x44] = b"PE\0\0"
    struct.pack_into("<HH", head, 0x44, 0x8664, 1)
    struct.pack_into("<H", head, 0x54, 0xF0)
    struct.pack_into("<I", head, 0x58 + 16, entry)
    section = 0x58 + 0xF0
    head[section:section + 8] = b".text\0\0\0"
    struct.pack_into("<IIII", head, section + 8, 0x1000, 0x1000, 0x1000, 0x400)
    path.write_bytes(bytes(head) + code.ljust(0x1000, b"\xcc"))


class ProbeTests(unittest.TestCase):
    def test_signatures_are_checked_in_the_file_without_starting_it(self):
        with isolated_dir("ascompile_probe") as root:
            exe = root / "fake.exe"
            synthetic_pe(exe, 0x1010, b"\x90" * 0x10 + bytes.fromhex("c60549b32a0601"))
            probe = ac.Probe("t", 0x1010, 0, 0, 0, 0, 0, 0, [(0x1010, bytes.fromhex("c60549b32a0601"), "bp")])
            self.assertEqual(ac.pe_layout(exe)[0], 0x1010)
            self.assertEqual(ac.verify_probe(exe, probe), [])
            probe.signatures.append((0x1000, b"\xff", "changed"))
            self.assertEqual(len(ac.verify_probe(exe, probe)), 1)
            probe.signatures[-1] = (0x9000, b"\xff", "outside")
            self.assertIn("outside the executable", ac.verify_probe(exe, probe)[0])
            probes = root / "probes.json"
            probes.write_text(json.dumps({"probes": {}}), encoding="utf-8")
            self.assertIsNone(ac.load_probe(common.sha256_of(exe), probes))

    @unittest.skipUnless((REAL_GAME / install_profile.EXE).is_file(), "real install not present")
    def test_the_steam_executable_matches_its_probe(self):
        probe, message = ac.probe_for(REAL_GAME / install_profile.EXE)
        self.assertIsNotNone(probe, message)
        self.assertEqual(probe.breakpoint, 0x15C812D)


@unittest.skipUnless(os.name == "nt", "the debugger is Windows only")
class DebuggerTests(unittest.TestCase):
    """The same debugger loop on this Python interpreter, a console program started without a window."""

    def setUp(self):
        self.exe = Path(sys.executable).resolve()
        self.entry, _ = ac.pe_layout(self.exe)

    def test_a_hardware_breakpoint_stops_the_program_and_its_memory_is_read(self):
        run = ac.run_to_breakpoint(self.exe, ["-c", "import sys; sys.exit(7)"], self.exe.parent, self.entry,
                                   lambda read, base, rsp: (read(base, 2), rsp), 60)
        self.assertEqual(run.state, "hit")
        self.assertEqual(run.payload[0], b"MZ")
        self.assertNotEqual(run.payload[1], 0)

    def test_a_program_that_never_reaches_the_breakpoint_reports_its_exit_code(self):
        run = ac.run_to_breakpoint(self.exe, ["-c", "import sys; sys.exit(7)"], self.exe.parent, 0, lambda *a: None, 60)
        self.assertEqual((run.state, run.exit_code), ("exited", 7))

    def test_a_timeout_kills_the_program(self):
        started = time.monotonic()
        run = ac.run_to_breakpoint(self.exe, ["-c", "import time; time.sleep(60)"], self.exe.parent, 0, lambda *a: None, 2)
        self.assertEqual(run.state, "timeout")
        self.assertLess(time.monotonic() - started, 40)


def make_prepared(root: Path) -> Path:
    prepared = root / "prepared"
    files = {
        install_profile.EXE: b"MZ fake",
        "Nuts/Binaries/Win64/steam_appid.txt": b"1426210",
        "Nuts/Binaries/Win64/steam_api64.dll": b"dll",
        "Nuts/Content/Paks/pakchunk0-WindowsNoEditor.pak": b"pak" * 100,
        "Engine/Config/Base.ini": b"[x]",
        "Nuts/Script/ItTakesOne/ItoSolo.as": b"class UItoSolo : UObject {}\r\n",
        "Nuts/Script/PrecompiledScript.Cache": b"stale",
        "Nuts/Script/Binds.Cache": b"binds",
    }
    for rel, data in files.items():
        (prepared / rel).parent.mkdir(parents=True, exist_ok=True)
        (prepared / rel).write_bytes(data)
    (prepared / ac.PREPARED_MARKER).write_text(json.dumps({"tool": "it-takes-one", "state": "ready"}), encoding="utf-8")
    return prepared


class StagingTests(unittest.TestCase):
    def setUp(self):
        self._dir = isolated_dir("ascompile_stage")
        self.root = self._dir.__enter__()
        self.prepared = make_prepared(self.root)
        self.work = self.root / ".ito_compile"
        self.before = tree_digest(self.prepared)

    def tearDown(self):
        try:
            for path in self.prepared.rglob("*"):
                if path.is_file():
                    os.chmod(path, 0o666)
            self.assertEqual(tree_digest(self.prepared), self.before, "the prepared folder changed")
            self.assertFalse(self.work.exists(), "staging residue")
        finally:
            self._dir.__exit__(None, None, None)

    def test_links_copies_scripts_and_cleanup(self):
        extra = self.root / "Fixture.as"
        extra.write_text("class UItoFixtureX : UObject {}\n", encoding="utf-8")
        staged = ac.stage(self.prepared, self.work, self.prepared / "Nuts/Script", {f"{ac.FIXTURE_DIR}/Fixture.as": extra})
        try:
            root = staged.root
            self.assertEqual(root.parent, self.work.resolve())
            self.assertTrue(os.path.samefile(root / install_profile.EXE, self.prepared / install_profile.EXE))
            self.assertTrue(os.path.samefile(root / "Nuts/Content/Paks/pakchunk0-WindowsNoEditor.pak",
                                             self.prepared / "Nuts/Content/Paks/pakchunk0-WindowsNoEditor.pak"))
            self.assertFalse(os.path.samefile(root / "Engine/Config/Base.ini", self.prepared / "Engine/Config/Base.ini"))
            self.assertTrue((root / "Nuts/Script/ItTakesOne/ItoSolo.as").is_file())
            self.assertTrue((root / "Nuts/Script/Binds.Cache").is_file())
            self.assertFalse((root / "Nuts/Script/PrecompiledScript.Cache").exists())
            self.assertFalse((root / ac.PREPARED_MARKER).exists())
            self.assertTrue((root / f"Nuts/Script/{ac.FIXTURE_DIR}/Fixture.as").is_file())
            self.assertEqual(ac.changed_links(staged), [])
            self.assertEqual(ac.required_modules(staged.scripts, ["Missing/Patched.as"]), {"ItTakesOne/ItoSolo.as"})
        finally:
            ac.remove_stage(staged)
        self.assertFalse(staged.root.exists())
        self.assertTrue((self.prepared / install_profile.EXE).is_file())

    def test_refusals_leave_nothing_behind(self):
        (self.prepared / "Nuts/Binaries/Win64/steam_appid.txt").unlink()
        self.before = tree_digest(self.prepared)
        with self.assertRaisesRegex(ac.StageError, "steam_appid"):
            ac.stage(self.prepared, self.work, self.prepared / "Nuts/Script")
        with self.assertRaisesRegex(ac.StageError, "not a ready prepared folder"):
            ac.stage(self.root, self.work, self.prepared / "Nuts/Script")
        for unsafe in (ROOT / "build", self.prepared / "inside", Path("relative"), Path(self.root.anchor)):
            with self.subTest(str(unsafe)):
                with self.assertRaises(ValueError):
                    ac.stage(self.prepared, unsafe, self.prepared / "Nuts/Script")

    def test_a_read_only_shared_file_is_not_linked(self):
        pak = self.prepared / "Nuts/Content/Paks/pakchunk0-WindowsNoEditor.pak"
        os.chmod(pak, 0o444)
        with self.assertRaisesRegex(ac.StageError, "read-only"):
            ac.stage(self.prepared, self.work, self.prepared / "Nuts/Script")

    def test_only_marked_staging_folders_inside_the_work_root_are_removed(self):
        staged = ac.stage(self.prepared, self.work, self.prepared / "Nuts/Script")
        try:
            (staged.root / ac.STAGE_MARKER).write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ac.StageError, "missing marker"):
                ac.remove_stage(staged)
            outside = ac.Stage(self.prepared, self.work.resolve(), {})
            with self.assertRaisesRegex(ac.StageError, "not a staging folder"):
                ac.remove_stage(outside)
        finally:
            (staged.root / ac.STAGE_MARKER).write_text(json.dumps({"tool": ac.STAGE_TOOL}), encoding="utf-8")
            ac.remove_stage(staged)

    def test_a_changed_shared_file_is_detected(self):
        staged = ac.stage(self.prepared, self.work, self.prepared / "Nuts/Script")
        try:
            staged.links[install_profile.EXE] = (1, 1)
            self.assertEqual(ac.changed_links(staged), [install_profile.EXE])
        finally:
            ac.remove_stage(staged)

    def test_personal_folder_snapshot(self):
        folder = self.root / "personal"
        (folder / "Saved").mkdir(parents=True)
        (folder / "Saved" / "a.sav").write_bytes(b"1")
        before = ac.snapshot(folder)
        self.assertEqual(ac.snapshot_changes(before, ac.snapshot(folder)), [])
        (folder / "Saved" / "b.ini").write_bytes(b"2")
        self.assertEqual(ac.snapshot_changes(before, ac.snapshot(folder)), [str(Path("Saved/b.ini"))])
        for path in (folder / "Saved").iterdir():
            path.unlink()
        (folder / "Saved").rmdir()
        folder.rmdir()

    def test_check_without_a_probe_starts_nothing(self):
        env = {key: value for key, value in os.environ.items() if not key.startswith("ITO_")}
        completed = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "tools" / "as_compile.py"), "check",
                                    "--prepared", str(self.prepared), "--game", str(self.root / "game"),
                                    "--work-root", str(self.work)], capture_output=True, text=True, env=env, timeout=120)
        self.assertEqual(completed.returncode, ac.EXIT_NO_VERDICT, completed.stdout + completed.stderr)
        self.assertIn("no compile probe for this executable", completed.stdout)
        self.assertFalse(self.work.exists())


@unittest.skipUnless(os.name == "nt", "the debugger is Windows only")
class ApprovalCacheTests(unittest.TestCase):
    """`check` with the game's compile replaced: what is reused, what is compiled again."""

    def setUp(self):
        self._dir = isolated_dir("ascompile_cache")
        self.root = self._dir.__enter__()
        self.prepared = make_prepared(self.root)
        self.cache = ac.approval_path(self.prepared.resolve())
        self.compiles = 0
        self.outcome = ac.Verdict(ac.EXIT_COMPILED, "compiled: ok", ["a.as(1,1): warning: kept"])
        self.during_compile = lambda: None
        self.probe = ac.Probe("test", 1, 2, 3, 4, 5, 6, 7, [(1, b"\x90", "x")])
        self.saved = ac.resolve_exe, ac.compile_tree
        ac.resolve_exe = lambda prepared: (self.probe, "test probe")
        ac.compile_tree = self.compile_tree

    def tearDown(self):
        ac.resolve_exe, ac.compile_tree = self.saved
        self._dir.__exit__(None, None, None)

    def compile_tree(self, *args, **kwargs):
        self.compiles += 1
        self.during_compile()
        return self.outcome

    def check(self, *extra):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = ac.main(["check", "--prepared", str(self.prepared), "--game", str(self.root / "game"),
                            "--mod", str(self.root / "mod"), *extra])
        return code, output.getvalue()

    def write(self, rel, data):
        (self.prepared / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.prepared / rel).write_bytes(data)

    def test_an_approval_is_reused_with_its_diagnostics_and_only_when_asked(self):
        self.assertEqual(self.check("--reuse")[0], ac.EXIT_COMPILED)
        code, output = self.check("--reuse")
        self.assertEqual((code, self.compiles), (ac.EXIT_COMPILED, 1))
        self.assertIn("a.as(1,1): warning: kept", output)
        self.assertIn("result: compiled: ok (cached)", output)
        self.write("Nuts/Script/PrecompiledScript.Cache", b"not an input")
        self.assertEqual((self.check("--reuse")[0], self.compiles), (ac.EXIT_COMPILED, 1))
        self.check()
        self.assertEqual(self.compiles, 2)

    def test_every_compile_input_invalidates_the_approval(self):
        changes = {
            "a mod script": lambda: self.write("Nuts/Script/ItTakesOne/ItoSolo.as", b"class UItoSolo : UObject { int X; }"),
            "a new script": lambda: self.write("Nuts/Script/Cake/New.as", b"class UNew : UObject {}"),
            "a removed script": lambda: (self.prepared / "Nuts/Script/Cake/New.as").unlink(),
            "the bindings": lambda: self.write("Nuts/Script/Binds.Cache", b"other binds"),
            "the binding headers": lambda: self.write("Nuts/Script/Binds.Cache.Headers", b"headers"),
            "the executable": lambda: self.write(install_profile.EXE, b"MZ updated"),
            "the compiler profile": lambda: setattr(self.probe, "breakpoint", 99),
        }
        self.check("--reuse")
        for name, change in changes.items():
            with self.subTest(name):
                before = self.compiles
                change()
                self.check("--reuse")
                self.check("--reuse")
                self.assertEqual(self.compiles, before + 1)

    def test_the_prepared_records_spare_reading_unchanged_files_only(self):
        rel = "Nuts/Script/ItTakesOne/ItoSolo.as"
        info = (self.prepared / rel).stat()
        record = {"stat": [info.st_size, info.st_mtime_ns], "sha256": "recorded"}
        common.write_json(self.prepared / ac.PREPARED_MARKER, {"tool": "it-takes-one", "state": "ready", "files": {rel: record}})
        hashed = []
        original = ac.sha256_of
        ac.sha256_of = lambda path: hashed.append(Path(path).name) or original(path)
        try:
            first = ac.compile_fingerprint(self.prepared, self.probe, set())
            self.assertNotIn("ItoSolo.as", hashed)
            self.write(rel, b"changed")
            self.assertNotEqual(ac.compile_fingerprint(self.prepared, self.probe, set()), first)
            self.assertIn("ItoSolo.as", hashed)
        finally:
            ac.sha256_of = original

    def test_failures_and_missing_verdicts_are_never_reused_and_revoke_the_approval(self):
        for code in (ac.EXIT_ERRORS, ac.EXIT_NO_VERDICT):
            with self.subTest(code=code):
                self.outcome = ac.Verdict(ac.EXIT_COMPILED, "compiled: ok")
                self.check()
                self.outcome = ac.Verdict(code, "not approved")
                self.assertEqual(self.check()[0], code)
                self.assertFalse(self.cache.exists())
                before = self.compiles
                self.assertEqual(self.check("--reuse")[0], code)
                self.assertEqual(self.compiles, before + 1)

    def test_an_interrupted_or_crashed_compile_leaves_no_approval(self):
        def crash():
            raise RuntimeError("debugger lost")

        self.during_compile = crash
        code, output = self.check("--reuse")
        self.assertEqual(code, ac.EXIT_NO_VERDICT)
        self.assertIn("result: no verdict: RuntimeError: debugger lost", output)
        self.assertFalse(self.cache.exists())

    def test_scripts_changed_during_the_compile_or_a_damaged_cache_are_compiled_again(self):
        self.during_compile = lambda: self.write("Nuts/Script/ItTakesOne/ItoSolo.as", b"edited while compiling")
        self.check("--reuse")
        self.assertFalse(self.cache.exists())
        self.during_compile = lambda: None
        self.check("--reuse")
        for damaged in (b"not json", b"[]", b"{}"):
            with self.subTest(damaged):
                before = self.compiles
                self.cache.write_bytes(damaged)
                self.check("--reuse")
                self.assertEqual(self.compiles, before + 1)


@unittest.skipUnless((REAL_GAME / install_profile.EXE).is_file(), "real install not present")
class VersionCompileTests(unittest.TestCase):
    """`version` with the compile replaced: which engine, bindings and scripts it is given, and what its answer means."""

    def run_version(self, *codes):
        with isolated_dir("ascompile_version") as root:
            prepared, game, calls = make_prepared(root), root / "older", []
            (game / "Nuts/Script").mkdir(parents=True)

            def compile_tree(_probe, engine, _work, scripts, _required, _display, _timeout, extra, protected):
                calls.append((engine, scripts, extra, protected))
                return ac.Verdict(codes[len(calls) - 1], "answer", [])
            with mock.patch.object(ac, "resolve_exe", lambda _prepared: (object(), "test probe")), mock.patch.object(ac, "compile_tree", compile_tree), \
                    mock.patch.object(ac, "compose", lambda _tools, _game, out, _cache: out / "Script"), contextlib.redirect_stdout(io.StringIO()) as output:
                code = ac.main(["version", "--prepared", str(prepared), "--game", str(game)])
            for engine, _scripts, extra, protected in calls:
                self.assertEqual(engine, prepared.resolve())
                self.assertEqual(extra, {name: engine / "Nuts/Script" / name for name in ("Binds.Cache", "Binds.Cache.Headers")})
                self.assertEqual(protected, [game.resolve()])
            return code, [scripts == game.resolve() / "Nuts/Script" for _, scripts, _, _ in calls], output.getvalue()

    def test_the_engine_brings_its_own_bindings(self):
        self.assertEqual(self.run_version(ac.EXIT_COMPILED)[:2], (ac.EXIT_COMPILED, [False]))

    def test_errors_count_only_when_the_versions_originals_compile(self):
        self.assertEqual(self.run_version(ac.EXIT_ERRORS, ac.EXIT_COMPILED)[:2], (ac.EXIT_ERRORS, [False, True]))
        code, _originals, output = self.run_version(ac.EXIT_ERRORS, ac.EXIT_ERRORS)
        self.assertEqual(code, ac.EXIT_NO_VERDICT)
        self.assertIn("no verdict", output)


class OverlayStagingTests(unittest.TestCase):
    """What overlay-compile prepares before the compiler; the compiler itself is never started."""

    FILES = {"Nuts/Script/ItTakesOne/ItoSolo.as": b"class UItoSolo : UObject {}\r\n", "Nuts/Config/Windows/WindowsInput.ini": b"[x]\r\n"}
    ORIGINAL_PAK = "Nuts/Content/Paks/pakchunk0-WindowsNoEditor.pak"

    def setUp(self):
        self._dir = isolated_dir("overlay stage \u00fc")
        self.root = self._dir.__enter__()
        self.addCleanup(self._dir.__exit__, None, None, None)
        self.prepared, self.game = make_prepared(self.root), self.root / "original game"
        (self.game / "Nuts/Script").mkdir(parents=True)
        (self.game / "Nuts/Script/Binds.Cache").write_bytes(b"binds")
        (self.game / "Nuts/Script/PrecompiledScript.Cache").write_bytes(b"cache")
        self.work = self.root / ".ito_compile"

    def stages(self):
        return sorted(self.work.glob("stage_*")) if self.work.exists() else []

    def add_mod_paks(self, *names):
        for rel in names:
            (self.prepared / rel).write_bytes(b"pak of the mod")

    def prepare(self, name="user"):
        return overlay_compile.prepare_run(self.prepared, self.game, self.FILES, self.root / name)

    def assert_ready(self, layout, staged):
        self.assertEqual([path.name for path in (staged.root / "Nuts/Content/Paks").glob("*.pak")], [Path(self.ORIGINAL_PAK).name])
        self.assertEqual(layout.overlay.pak.name, Path(prepare_game.INPUT_PAK).name)
        pak = ue_assets.Pak(layout.overlay.pak)
        try:
            self.assertEqual({rel: pak.read(rel) for rel in pak.files}, self.FILES)
        finally:
            pak.close()
        self.assertFalse((staged.root / "Nuts/Binaries/Win64/steam_appid.txt").exists())
        self.assertEqual((staged.root / "Nuts/Script/PrecompiledScript.Cache").read_bytes(), b"cache")
        self.assertFalse((staged.root / "Nuts/Script/ItTakesOne").exists())

    def test_a_development_copy_made_under_either_pak_name_gives_an_original_tree(self):
        for names in ((prepare_game.LEGACY_PAK,), (prepare_game.INPUT_PAK,), prepare_game.MOD_PAKS, ()):
            with self.subTest(names=names):
                for rel in prepare_game.MOD_PAKS:
                    (self.prepared / rel).unlink(missing_ok=True)
                self.add_mod_paks(*names)
                before = tree_digest(self.prepared)
                self.assertFalse(self.work.exists())
                layout, staged = self.prepare()
                try:
                    self.assert_ready(layout, staged)
                finally:
                    ac.remove_stage(staged)
                self.assertFalse(self.work.exists(), "staging residue")
                self.assertEqual(tree_digest(self.prepared), before, "the prepared folder changed")

    def test_consecutive_runs_and_a_folder_left_by_an_interrupted_one_do_not_meet(self):
        self.add_mod_paks(prepare_game.LEGACY_PAK)
        left = ac.stage(self.prepared, self.work, self.prepared / "Nuts/Script")
        kept = tree_digest(left.root)
        roots = []
        for name in ("first", "second"):
            layout, staged = self.prepare(name)
            roots.append(staged.root)
            self.assert_ready(layout, staged)
            ac.remove_stage(staged)
        self.assertEqual(len({left.root, *roots}), 3)
        self.assertEqual((self.stages(), tree_digest(left.root)), ([left.root], kept))
        ac.remove_stage(left)

    def test_an_interrupted_preparation_is_not_a_compile_error_and_leaves_nothing(self):
        real = shutil.copyfile

        def fail_on_the_cache(source, target, **kwargs):
            if Path(source).parent == self.game / "Nuts/Script" and Path(source).name == "PrecompiledScript.Cache":
                raise FileNotFoundError(2, "gone", str(source))
            return real(source, target, **kwargs)
        with mock.patch.object(overlay_compile.shutil, "copyfile", fail_on_the_cache), mock.patch.object(ac, "run_to_breakpoint") as started:
            with self.assertRaisesRegex(ac.StageError, "no script was compiled: FileNotFoundError"):
                overlay_compile.run("x", None, self.prepared, self.game, self.FILES, self.root / "user")
        started.assert_not_called()
        self.assertFalse(self.work.exists(), "staging residue")

    def test_a_missing_or_different_pak_stops_before_the_compiler(self):
        layout = overlay_compile.backend.Layout(self.root / "user")
        with self.assertRaisesRegex(ac.StageError, "pak is missing"):
            overlay_compile.check_pak(layout.overlay.pak, self.FILES)
        layout.overlay.pak.parent.mkdir(parents=True)
        layout.overlay.pak.write_bytes(ue_assets.write_pak({"Nuts/other": b"x"}, seed=1))
        with self.assertRaisesRegex(ac.StageError, "differs from what was composed"):
            overlay_compile.check_pak(layout.overlay.pak, self.FILES)

    def test_the_stage_and_the_pak_are_there_while_compiling_and_removed_after(self):
        self.add_mod_paks(prepare_game.LEGACY_PAK)
        seen = []

        def compiler(exe, arguments, cwd, *_args, **_kwargs):
            saves = Path(next(item for item in arguments if item.startswith("-UserDir="))[len("-UserDir="):])
            seen.append((exe.is_file(), (saves / "Saved/Paks" / overlay.PAK_NAME).is_file(), self.stages() != []))
            return ac.Run("timeout", 1.0)
        probe = mock.Mock(breakpoint=0)
        with mock.patch.object(ac, "run_to_breakpoint", compiler), mock.patch.object(ac, "read_compile", lambda _probe: None), \
                mock.patch.object(ac, "personal_folder", lambda: None), mock.patch.object(overlay_compile.time, "sleep"), \
                contextlib.redirect_stdout(io.StringIO()):
            verdict = overlay_compile.run("x", probe, self.prepared, self.game, self.FILES, self.root / "user")
        self.assertEqual((verdict.code, seen), (ac.EXIT_NO_VERDICT, [(True, True, True)]))
        self.assertFalse(self.work.exists(), "staging residue")

    def test_version_compile_stages_the_tree_and_removes_it(self):
        self.add_mod_paks(prepare_game.LEGACY_PAK)
        (self.prepared / "Nuts/Script/Binds.Cache.Headers").write_bytes(b"headers")
        seen = []

        def compiler(exe, _arguments, _cwd, *_args, **_kwargs):
            root = exe.parents[3]
            seen.append((root.parent == self.work.resolve(), (root / "Nuts/Script/Vino/A.as").is_file(), (root / "Nuts/Script/Binds.Cache").read_bytes()))
            return ac.Run("timeout", 1.0)

        def composed(_tools, _game, out, _cache):
            (out / "Script/Vino").mkdir(parents=True)
            (out / "Script/Vino/A.as").write_bytes(b"class A {}")
            return out / "Script"
        with mock.patch.object(ac, "resolve_exe", lambda _prepared: (mock.Mock(breakpoint=0), "test probe")), mock.patch.object(ac, "run_to_breakpoint", compiler), \
                mock.patch.object(ac, "read_compile", lambda _probe: None), mock.patch.object(ac, "personal_folder", lambda: None), \
                mock.patch.object(ac, "compose", composed), contextlib.redirect_stdout(io.StringIO()):
            code = ac.main(["version", "--prepared", str(self.prepared), "--game", str(self.game)])
        self.assertEqual(seen, [(True, True, b"binds"), (True, False, b"binds")])  # the second run is over the version's originals
        self.assertEqual(code, ac.EXIT_NO_VERDICT)
        self.assertFalse(self.work.exists(), "staging residue")

    def test_only_one_file_of_the_tools_spells_the_name_of_the_pak(self):
        spelled = sorted(path.name for path in (ROOT / "tools").glob("*.py") if re.search(r"ItTakesOne\w*\.pak", path.read_text(encoding="utf-8")))
        self.assertEqual(spelled, ["prepare_game.py"])
        mentioned = {name for path in (ROOT / "mod").rglob("*") if path.suffix in (".as", ".ini", ".json")
                     for name in re.findall(r"ItTakesOne\w*\.pak", path.read_text(encoding="utf-8", errors="replace"))}
        self.assertEqual(mentioned, {overlay.PAK_NAME})


@unittest.skipUnless((REAL_GAME / install_profile.EXE).is_file(), "real install not present")
class ComposeTests(unittest.TestCase):
    def test_the_current_tools_compose_the_tree_the_build_writes(self):
        manifest = common.read_json(ROOT / "mod" / "manifest.json")
        cache = PREPARED.parent / f".{PREPARED.name}.mechanisms.json"
        with isolated_dir("ascompile_compose") as root:
            scripts = ac.compose(ROOT / "tools", REAL_GAME, root, cache if cache.is_file() else None)
            for path in (ROOT / "mod" / "Script").rglob("*.as"):
                rel = path.relative_to(ROOT / "mod" / "Script")
                self.assertEqual((scripts / rel).read_bytes(), path.read_text(encoding="utf-8").replace("\r\n", "\n")
                                 .replace("\n", "\r\n").encode("utf-8"), rel)
            for entry in manifest["patches"]:
                data = (scripts / entry["path"][len(install_profile.SCRIPT_DIR) + 1:]).read_bytes()
                self.assertEqual(hashlib.sha256(data).hexdigest(), entry["patched_sha256"], entry["path"])
            self.assertTrue((scripts / "ItTakesOne" / "ItoBuildConfig.as").is_file())
            self.assertTrue((scripts / "ItTakesOne" / "ItoMechanismCatalog.as").is_file())
            for name in install_profile.PRECOMPILED:
                self.assertFalse((scripts / name).exists())


if __name__ == "__main__":
    unittest.main()
