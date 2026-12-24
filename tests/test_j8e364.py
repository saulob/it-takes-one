"""J8E364: the native crashes of logs 042 and 043. Both minidumps fault on the same allocator instruction while a capability's
TickActive frees a value it never constructed, at the first companion teleport of each session. Log and crash pins read the real
files when present; the regroup rules run as the shipped AngelScript functions (as_subset). The native fault itself cannot be
reproduced headless: what is tested is the construct that issued it and the conditions the regroup now waits for.
"""
import os
import re
import struct
import sys
import unittest
from pathlib import Path

import as_subset as subset
from helpers import LOGS, ROOT, isolated_dir
from test_c9f582 import CRASH_041
from test_spaced_out_sidescroller import source

import crash_report

sys.path.insert(0, str(ROOT / "tools"))
import script_lint  # noqa: E402

CRASHES = Path(os.environ.get("LOCALAPPDATA", "")) / "ItTakesTwo/Saved/Crashes"
SESSIONS = {
    "042": CRASHES / "UE4CC-Windows-164EFF1044EA361554F4B5AD2A3E9FB4_0000",
    "043": CRASHES / "UE4CC-Windows-BCE739504D27646FEFDEC682E9A75A70_0000",
}
FAULT_INSTRUCTION = "ItTakesTwo+0x32cf864"
SHARED_FRAMES = ["ItTakesTwo+0x32cf864", "ItTakesTwo+0x32e70ce", "ItTakesTwo+0x15e6c10", "ItTakesTwo+0x1619eea",
                 "ItTakesTwo+0x16193a8", "ItTakesTwo+0x1553dc1", "ItTakesTwo+0x35a5714", "ItTakesTwo+0x3140bc6",
                 "ItTakesTwo+0x2f89f38", "ItTakesTwo+0x2f95184", "ItTakesTwo+0x2f95252", "ItTakesTwo+0x2f8beeb"]
CRASHING_LINE = '\t\tif (!ItoAuthority::AllowsCompanionAt(bForClaim ? ItoAuthority::Current().Owner : "Companion", Target.Location, Refusal))'

COMPANION = source("ItoCompanionCapability.as")
AUTHORITY = source("ItoAuthority.as")
RECALL = source("ItoRecall.as")
CROSSING = subset.enums(COMPANION)
RULES, _ = subset.load(COMPANION, ["RegroupHold", "CrossingStep"], CROSSING)
LIMITS = subset.constants(COMPANION)
NEAR = 450.0


def step(name):
    return CROSSING["EItoCrossingStep::" + name]


def body(text, name):
    return subset.function_text(text, name)


def mod_sources():
    return {path.name: path.read_text(encoding="utf-8") for path in (ROOT / "mod/Script/ItTakesOne").glob("*.as")}


def session_log(number):
    path = LOGS / f"it_takes_one_{number}.log"
    if not path.is_file():
        raise unittest.SkipTest(f"log {number} not present")
    return path.read_text(encoding="utf-8", errors="replace").splitlines()


def mod_events(lines):
    return [line for line in lines if line.startswith("[ItTakesOne]")]


def coords(text):
    return subset.Vector(*(float(v) for v in re.search(r"\((-?\d+), (-?\d+), (-?\d+)\)", text).groups()))


def crash_folder(number):
    folder = SESSIONS[number]
    if not (folder / crash_report.MINIDUMP).is_file():
        raise unittest.SkipTest(f"crash folder of session {number} not present")
    return folder


def minidump(code, address, info, base, size, name):
    """A minimal dump with an exception and a module stream, as the UE crash reporter writes them."""
    exception_at, modules_at, name_at = 56, 224, 400
    data = bytearray(512)
    struct.pack_into("<4sIIIIIQ", data, 0, b"MDMP", 0xA793, 2, 32, 0, 0, 0)
    struct.pack_into("<III", data, 32, crash_report.EXCEPTION_STREAM, 168, exception_at)
    struct.pack_into("<III", data, 44, crash_report.MODULE_STREAM, 112, modules_at)
    struct.pack_into("<IIIIQQII", data, exception_at, 7, 0, code, 0, 0, address, len(info), 0)
    struct.pack_into(f"<{len(info)}Q", data, exception_at + 40, *info)
    struct.pack_into("<IQIIII", data, modules_at, 1, base, size, 0, 0, name_at)
    encoded = name.encode("utf-16-le")
    struct.pack_into("<I", data, name_at, len(encoded))
    data[name_at + 4:name_at + 4 + len(encoded)] = encoded
    return bytes(data)


class CrashTests(unittest.TestCase):
    def test_both_dumps_fault_on_the_same_allocator_read(self):
        faults = {number: crash_report.fault(crash_folder(number) / crash_report.MINIDUMP) for number in SESSIONS}
        for number, found in faults.items():
            self.assertEqual(found["instruction"], FAULT_INSTRUCTION, number)
            self.assertEqual(found["access"], "reading", number)
            address = int(found["address"], 16)
            # The allocator reads the page header (pointer & ~0xffff) + 3: the freed "pointer" was 0x????????00000001.
            self.assertEqual(address & 0xFFFFFFFF, 3, number)
        self.assertNotEqual(faults["042"]["address"], faults["043"]["address"], "leftover data, not a fixed bad field")

    def test_both_dumps_share_the_twelve_frames_up_to_the_capability_tick(self):
        for number in SESSIONS:
            self.assertEqual(crash_report.frames(crash_folder(number)), SHARED_FRAMES, number)

    def test_the_c9f582_crash_was_a_different_fault(self):
        if not (CRASH_041 / crash_report.CONTEXT).is_file():
            raise unittest.SkipTest("crash folder of session 041 not present")
        self.assertNotEqual(crash_report.frames(CRASH_041)[0], FAULT_INSTRUCTION)

    def test_the_fault_is_read_from_a_minidump(self):
        with isolated_dir("j8e364") as root:
            dump = root / crash_report.MINIDUMP
            dump.write_bytes(minidump(0xC0000005, 0x7FF64CA4F864, [0, 0x4500000003], 0x7FF649780000, 0x8000000, "E:\\game\\ItTakesTwo.exe"))
            self.assertEqual(crash_report.fault(dump), {"code": "0xc0000005", "instruction": FAULT_INSTRUCTION,
                                                        "access": "reading", "address": "0x0000004500000003"})
            folder = root / "UE4CC-test_0000"
            folder.mkdir()
            (folder / crash_report.MINIDUMP).write_bytes(dump.read_bytes())
            self.assertIn(f"fault: reading 0x0000004500000003 at {FAULT_INSTRUCTION}", crash_report.describe(folder, {}))
            dump.write_bytes(b"MDMP")
            self.assertIsNone(crash_report.fault(dump))
            dump.write_bytes(b"not a dump")
            self.assertIsNone(crash_report.fault(dump))


class LogTests(unittest.TestCase):
    def test_042_crashed_entering_reunite_during_an_infinite_jump_chain(self):
        events = mod_events(session_log("042"))
        self.assertIn("mode Follow -> Reunite: too far to walk", events[-2])
        self.assertIn("companion stops (Follow, walking the human's path): too far to walk", events[-1])
        self.assertIn("extra air jump started", events[-3])
        lines = session_log("042")
        self.assertTrue(any("EXCEPTION_ACCESS_VIOLATION reading address 0x0000004500000003" in line for line in lines))

    def test_043_crashed_entering_reunite_after_walking_through_walls(self):
        events = mod_events(session_log("043"))
        self.assertIn("mode Follow -> Reunite: stuck 3 s", events[-2])
        self.assertIn("companion stops (Follow, walking the human's path): stuck 3 s", events[-1])
        self.assertTrue(any("not walked through" in line and "no floor below the destination" in line for line in events[-5:]))
        self.assertTrue(any("Walk Through Walls (No Clip) OFF -> ON" in line for line in events))

    def test_neither_session_completed_a_companion_teleport(self):
        """Every Reunite ends in MoveTo; the C9F582 build never got past its first call."""
        for number in SESSIONS:
            events = mod_events(session_log(number))
            self.assertFalse([line for line in events if "[Teleport]" in line and "companion" in line], number)
            self.assertEqual(sum("-> Reunite" in line for line in events), 1, number)

    def test_042_kept_the_c9f582_results_up_to_hopscotch(self):
        events = mod_events(session_log("042"))
        self.assertTrue(any("section Spaced Out -> Hopscotch" in line for line in events))
        self.assertTrue(any("room changed from /Game/Maps/PlayRoom/Spacestation/SpaceStation_UFO to /Game/Maps/PlayRoom/Hopscotch/Hopscotch" in line
                            for line in events))


class ConditionalTemporaryTests(unittest.TestCase):
    def test_move_to_names_the_mover_in_statements(self):
        move = body(COMPANION, "MoveTo")
        self.assertNotIn("?", move)
        self.assertNotIn("Current()", move)
        self.assertIn("Mover = ItoAuthority::ClaimOwner();", move)
        self.assertLess(move.index("ItoAuthority::AllowsCompanionAt(Mover, Target.Location, Refusal)"), move.index("Player.TeleportActor("))

    def test_claim_reads_take_no_struct_temporary(self):
        for name in ("ClaimOwner", "FollowAllowed", "RegroupAllowed"):
            self.assertNotIn("Current()", body(AUTHORITY, name), name)

    def test_lint_flags_the_crashing_line_and_the_mod_has_none_left(self):
        functions = script_lint.struct_returning_functions(mod_sources())
        self.assertIn("Current", functions)
        self.assertEqual(len(script_lint.conditional_temporary_problems("x.as", CRASHING_LINE, functions)), 1)
        self.assertEqual(len(script_lint.conditional_temporary_problems("x.as", "\t\treturn !HasClaim() || Current().bFollowAllowed;", functions)), 1)
        self.assertEqual(script_lint.conditional_temporary_problems("x.as", "\t\tconst FItoClaim Claim = Current();", functions), [])
        self.assertEqual(script_lint.conditional_temporary_problems("x.as", '\t\tLog(bOk ? "Current()" : "none");', functions), [])
        problems = [p for p in script_lint.lint(None) if "struct by value" in p]
        self.assertEqual(problems, [])


class RegroupTests(unittest.TestCase):
    def test_a_jump_chain_has_no_destination_until_the_human_lands(self):
        # log 042 #00609: jump 3 of a chain, vertical speed 524 -> 1520; #00610 asked for a regroup 2 s later.
        self.assertEqual(RULES["RegroupHold"](False, False, 2.0), "the human is airborne")
        self.assertEqual(RULES["RegroupHold"](True, False, 0.0), "")

    def test_a_long_airtime_is_not_a_jump(self):
        self.assertEqual(RULES["RegroupHold"](False, False, LIMITS["AirHoldLimit"] + 0.1), "")

    def test_a_human_inside_a_wall_offers_no_destination(self):
        self.assertEqual(RULES["RegroupHold"](True, True, 0.0), "the human is inside solid geometry")
        self.assertEqual(RULES["RegroupHold"](False, True, 30.0), "the human is inside solid geometry")

    def test_crossing_waits_then_regroups_past_the_wall(self):
        events = mod_events(session_log("043"))
        companion = coords(next(line for line in events if "-> Reunite: stuck 3 s at" in line))
        human = coords(next(line for line in events if "not walked through at" in line))
        apart = companion.Distance(human)
        settle = LIMITS["CrossingSettle"]
        self.assertGreater(apart, NEAR)
        self.assertEqual(RULES["CrossingStep"](False, 5.0, apart, NEAR, True), step("Wait"), "inside or airborne")
        self.assertEqual(RULES["CrossingStep"](True, settle * 0.5, apart, NEAR, True), step("Wait"), "not settled")
        self.assertEqual(RULES["CrossingStep"](True, settle, apart, NEAR, True), step("Regroup"))

    def test_crossing_back_resumes_the_follow_only_without_a_wall_between(self):
        settle = LIMITS["CrossingSettle"]
        self.assertEqual(RULES["CrossingStep"](True, settle, 300.0, NEAR, False), step("Resume"))
        self.assertEqual(RULES["CrossingStep"](True, settle, 300.0, NEAR, True), step("Regroup"))

    def test_both_reunite_paths_wait_before_choosing_a_destination(self):
        tick = body(COMPANION, "TickActive")
        far = tick[tick.index("FarTime += DeltaTime;"):]
        self.assertLess(far.index("RegroupWaits(Human)"), far.index("PickTrailPoint("))
        self.assertLess(far.index("PickTrailPoint("), far.index('StopWalking("too far to walk", "Reunite")'))
        stuck = body(COMPANION, "WatchProgress")
        self.assertLess(stuck.index("RegroupWaits(Human)"), stuck.index("PickTrailPoint("))

    def test_places_inside_walls_never_become_path_trail_or_anchor(self):
        for name, added in (("RecordPath", "Path.Add(Point)"), ("RecordTrail", "Trail.Add(Point)")):
            text = body(COMPANION, name)
            self.assertLess(text.index("HumanInsideGeometry(Human)"), text.index(added), name)
            self.assertLess(text.index("HumanInsideGeometry(Human)"), text.index("BeginCrossing(Human)"), name)
        self.assertIn("!HumanInsideGeometry(Human)", body(COMPANION, "SafeAnchor"))
        self.assertIn("InvalidateTrail(Crossing)", body(COMPANION, "BeginCrossing"))
        self.assertIn("ItoConfig::IsOn(ItoConfig::Noclip)", body(COMPANION, "HumanInsideGeometry"))

    def test_destinations_without_the_capsule_search_check_the_capsule(self):
        self.assertIn("CapsuleFits(Point.Location, Reason)", body(COMPANION, "PickTrailPoint"))
        self.assertIn("CapsuleFits(Behind, BesideReason)", body(COMPANION, "Recover"))
        self.assertIn("CapsuleBlocked(Companion, Companion.ActorLocation", body(RECALL, "ArrivalProblem"))

    def test_the_crossing_regroup_uses_the_validated_spot_search(self):
        wait = body(COMPANION, "WaitAcrossWall")
        self.assertLess(wait.index("CrossingStep("), wait.index("FindMeetingPoint(Human, Target, Why)"))
        self.assertLess(wait.index("FindMeetingPoint(Human, Target, Why)"), wait.index("MoveTo(Target"))
        self.assertIn("Cooldown = SearchRetry;", wait)

    def test_contextual_authority_still_comes_first(self):
        tick = body(COMPANION, "TickActive")
        claim = tick.index("FollowContextualClaim(Human, DeltaTime)")
        for later in ("ItoAssist::IsBusy()", "CanReposition(Human)", "WaitAcrossWall(Human, DeltaTime)", "FollowHuman(Human, DeltaTime)"):
            self.assertLess(claim, tick.index(later), later)
        self.assertIn("MoveTo(Target, ", body(COMPANION, "RecoverInsideClaim"))
        self.assertIn(", true);", body(COMPANION, "RecoverInsideClaim"))

    def test_every_teleport_is_bracketed_by_bounded_diagnostics(self):
        move = body(COMPANION, "MoveTo")
        start = move.index('"start: "')
        native = move.index("Player.TeleportActor(")
        returned = move.index('"TeleportActor returned')
        done = move.index('ItoLog::Info("Teleport"')
        self.assertLess(start, native)
        self.assertLess(native, returned)
        self.assertLess(returned, done)
        self.assertIn("Cooldown = TeleportCooldown;", move)
        for field in ("RegroupState(Player.OtherPlayer)", "RegroupState(Player)", "Destination", "Mover", "Claimant"):
            self.assertIn(field, move[start:native], field)


if __name__ == "__main__":
    unittest.main()
