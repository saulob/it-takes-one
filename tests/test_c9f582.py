"""C9F582: the log 041 crash and the companion authority. The arbitration, restoration and area rules run as the shipped
AngelScript functions themselves (as_subset translates them); level pins read the cooked Space Station levels and log pins
read it_takes_one_041.log and its crash folder when present. Runtime is tested manually.
"""
import os
import random
import re
import unittest
from pathlib import Path

import as_subset as subset
from helpers import LOGS, isolated_dir, simulated_session
from test_rose_room_solo import BOSS_LEVEL, level_script
from test_spaced_out_sidescroller import placed, source

import crash_report

LOG_041 = LOGS / "it_takes_one_041.log"
CRASH_041 = Path(os.environ.get("LOCALAPPDATA", "")) / "ItTakesTwo/Saved/Crashes/UE4CC-Windows-27D7530C4953BFF33389529F1F306FB8_0000"
UFO_LEVEL = "Nuts/Content/Maps/PlayRoom/Spacestation/SpaceStation_UFO_BP.umap"
LEVEL_OFFSET = -50000.0

AUTHORITY = source("ItoAuthority.as")
COMPANION = source("ItoCompanionCapability.as")
RECALL = source("ItoRecall.as")
MOON = source("ItoMoonBaboon.as")

MODES = subset.enums(AUTHORITY)
PHASES = subset.enums(MOON)
AUTH, _ = subset.load(AUTHORITY, ["Rank", "Arbitrate", "AreaRefusal", "Accepts", "Holds"],
                      scope={"Vector": subset.Vector})
MB, MB_SCOPE = subset.load(MOON, ["RestoredPhase", "RestoredStage", "Combine", "HoldReason", "KeepsApart", "CompanionArea", "LivePhase"],
                           scope={"Arcade": None, "bArcadeSeen": False, "Boss": None})

OWNER = "Moon Baboon sequence"
INTERIOR_RADIUS = subset.constants(MOON)["InteriorRadius"]

# log 041 #00049/#00184/#00210: human Cody inside the UFO, companion May in the arena.
CODY_041 = subset.Vector(-32789, 1414, -16189)
MAY_041 = subset.Vector(-6390, 3355, -5264)


def mode(name):
    return MODES["EItoCompanionMode::" + name]


def phase(name):
    return PHASES["EItoMoonBaboonPhase::" + name]


def decision(**fields):
    base = dict(Mode=mode("Exploration"), Owner="", Activity="", bFollow=True, bRegroup=True, Rank=-1, Frame=0)
    base.update(fields)
    return subset.Struct(**base)


def claim(**fields):
    base = dict(Owner=OWNER, Sequence="Moon Baboon fight", Mode=mode("BossSequence"), Step="", CompanionRole="May",
                bFollowAllowed=True, bRegroupAllowed=True, bHasArea=False, AreaName="the UFO interior",
                AreaCenter=CODY_041, AreaRadius=INTERIOR_RADIUS, bCompanionInside=False)
    base.update(fields)
    return subset.Struct(**base)


def boss(**fields):
    """AMoonBaboonBoss as SpaceStation_MoonBaboon_BP leaves it on a direct load: class defaults, phase flags unset."""
    base = dict(bCodyEnteredUfo=False, bItoEjected=False, bRocketPhaseCompleted=False, CurrentAttackMode="EMoonBaboonAttackMode::LaserPointer",
                bLifted=False, bAllPowerCoresDestroyed=False, bBossStunned=False, HealthBarWidget=object(), disabled=False)
    base.update(fields)
    disabled = base.pop("disabled")
    return subset.Struct(IsActorDisabled=lambda: disabled, **base)


def resolve(restored, live_boss=None, arcade=None, arcade_seen=False):
    MB_SCOPE.update(Boss=live_boss, Arcade=arcade, bArcadeSeen=arcade_seen)
    return MB["Combine"](restored, MB["LivePhase"](restored))


class Authority:
    """UItoAuthorityState driven only through the production rules: Holds (lapse), Accepts (Post) and Arbitrate (PublishOwner)."""

    def __init__(self):
        self.claim = None
        self.posted = -100.0
        self.decision = decision()
        self.logged_owner = ""
        self.transitions = []

    def has_claim(self, now):
        if self.claim is not None and not AUTH["Holds"](self.posted, now):
            self.claim = None
        return self.claim is not None

    def post(self, incoming, now):
        held = self.has_claim(now)
        if AUTH["Accepts"](held, self.claim or claim(Owner=""), incoming):
            self.claim, self.posted = incoming, now
            return True
        return False

    def publish(self, mode_name, owner, frame, now):
        held = self.has_claim(now)
        candidate = decision(Mode=mode(mode_name), Owner=owner, Frame=frame)
        self.decision = AUTH["Arbitrate"](self.decision, candidate, held, self.claim or claim(Owner=""))
        if self.decision.Owner != self.logged_owner:
            self.transitions.append((self.logged_owner, self.decision.Owner))
            self.logged_owner = self.decision.Owner


def log_lines():
    if not LOG_041.is_file():
        raise unittest.SkipTest("log 041 not present")
    return LOG_041.read_text(encoding="utf-8", errors="replace").splitlines()


def event(lines, number):
    return next(line for line in lines if "#%05d " % number in line)


def coords(text, label=""):
    match = re.search(re.escape(label) + r"\((-?\d+), (-?\d+), (-?\d+)\)", text)
    return subset.Vector(*(float(v) for v in match.groups()))


def station(name):
    actors = dict(placed(BOSS_LEVEL))
    actors.update(placed(UFO_LEVEL))
    return world(actors[name][2][2])


def world(level_location):
    x, y, z = level_location
    return subset.Vector(x, y, z + LEVEL_OFFSET)


class Log041Tests(unittest.TestCase):
    def test_the_direct_load_put_cody_in_the_ufo_and_may_in_the_arena(self):
        lines = log_lines()
        self.assertIn("27625 uu away", event(lines, 49))
        self.assertIn("phase waiting -> P1 laser pointer", event(lines, 52))
        self.assertIn("follow allowed, regroup allowed", event(lines, 53))
        start = station("Checkpoint_UFOStart")
        self.assertLess(start.Distance(CODY_041), 5.0)
        self.assertGreater(MAY_041.Distance(CODY_041), 27000.0)

    def test_the_328_owner_changes_were_two_publishers_per_frame(self):
        lines = log_lines()
        to_follow = sum("owner Moon Baboon sequence -> Smart Follow" in line for line in lines)
        to_claim = sum("owner Smart Follow -> Moon Baboon sequence" in line for line in lines)
        self.assertEqual((to_follow, to_claim), (164, 164))

    def test_may_was_recalled_onto_cody_inside_the_ufo_by_a_spurious_gravity_change(self):
        lines = log_lines()
        self.assertIn("regroup after a gravity change", event(lines, 177))
        teleport = event(lines, 184)
        self.assertEqual(coords(teleport, "moved from ").Distance(MAY_041), 0.0)
        self.assertEqual(coords(teleport, " to ").Distance(CODY_041), 0.0)
        self.assertIn("0 uu from the human in /Game/Maps/PlayRoom/Spacestation/SpaceStation_UFO", event(lines, 210))
        self.assertFalse(any("gravity changed" in line or "trail of" in line for line in lines[:lines.index(event(lines, 177))]))


class ArbitrationTests(unittest.TestCase):
    def test_smart_follow_never_replaces_a_valid_claim(self):
        held = claim()
        current = AUTH["Arbitrate"](decision(), decision(Mode=mode("BossSequence"), Owner=OWNER, Frame=7), True, held)
        for owner, name in (("Smart Follow", "Exploration"), ("generic recovery", "Recovery"), ("task lever", "Puzzle")):
            kept = AUTH["Arbitrate"](current, decision(Mode=mode(name), Owner=owner, Frame=7), True, held)
            self.assertEqual(kept.Owner, OWNER)
            self.assertEqual(kept.Activity, owner)
            later = AUTH["Arbitrate"](current, decision(Mode=mode(name), Owner=owner, Frame=8), True, held)
            self.assertEqual(later.Owner, OWNER, "first publish of a new frame")

    def test_without_a_claim_smart_follow_is_the_fallback(self):
        result = AUTH["Arbitrate"](decision(), decision(Mode=mode("Exploration"), Owner="Smart Follow", Frame=3), False, claim(Owner=""))
        self.assertEqual((result.Owner, result.bFollow), ("Smart Follow", True))

    def test_game_driven_states_outrank_the_claim_and_one_decision_stands_per_frame(self):
        held = claim()
        first = AUTH["Arbitrate"](decision(), decision(Mode=mode("Cutscene"), Owner="level sequence", Frame=4), True, held)
        second = AUTH["Arbitrate"](first, decision(Mode=mode("BossSequence"), Owner=OWNER, Frame=4), True, held)
        self.assertEqual(second.Owner, "level sequence")

    def test_claims_in_any_order_keep_one_owner_for_thousands_of_updates(self):
        rng = random.Random(41)
        for order in ("claim first", "companion first", "random"):
            authority = Authority()
            now = 0.0
            for frame in range(1, 5001):
                now += 1 / 60
                post_first = order == "claim first" or (order == "random" and rng.random() < 0.5)
                if post_first:
                    authority.post(claim(), now)
                # ItoCompanionCapability.TickActive: FollowContextualClaim publishes the claim, the P1 claim allows follow, then the
                # Exploration branch publishes Smart Follow in the same update (log 041).
                if authority.has_claim(now):
                    authority.publish("BossSequence", OWNER, frame, now)
                authority.publish("Exploration", "Smart Follow", frame, now)
                if rng.random() < 0.05:
                    authority.publish("Recovery", "generic recovery", frame, now)
                if not post_first:
                    authority.post(claim(), now)
            self.assertLessEqual(len(authority.transitions), 2, (order, authority.transitions[:6]))
            self.assertEqual(authority.decision.Owner, OWNER, order)

    def test_the_companion_tick_publishes_the_claim_before_any_fallback(self):
        tick = subset.function_text(COMPANION, "TickActive")
        self.assertLess(tick.index("FollowContextualClaim(Human, DeltaTime)"), tick.index("EItoCompanionMode::Exploration"))
        follow = subset.function_text(COMPANION, "FollowContextualClaim")
        self.assertEqual(follow.count("ItoAuthority::PublishOwner"), 1)
        self.assertNotIn("ItoAuthority::PublishOwner", subset.function_text(COMPANION, "RecoverInsideClaim"))
        publish = subset.function_text(AUTHORITY, "PublishOwner")
        self.assertIn("Arbitrate(State.Decision, Candidate, bClaim, State.Claim)", publish)
        self.assertIn("Time::GetFrameNumber()", publish)

    def test_a_claim_lapses_and_another_owner_waits_for_it(self):
        self.assertTrue(AUTH["Holds"](10.0, 10.9))
        self.assertFalse(AUTH["Holds"](10.0, 11.2))
        self.assertFalse(AUTH["Accepts"](True, claim(), claim(Owner="Other route")))
        self.assertTrue(AUTH["Accepts"](True, claim(), claim(CompanionRole="Cody")), "a character switch keeps the owner")
        self.assertTrue(AUTH["Accepts"](False, claim(), claim(Owner="Other route")))


class RestorationTests(unittest.TestCase):
    def test_progress_points_of_the_boss_level_restore_their_phase(self):
        names = sorted(n.split("__")[0] for n in level_script(BOSS_LEVEL).functions if n.endswith("__ProgressPoint"))
        expected = {"MoonBaboonIntro": ("Waiting", 0), "MoonBaboonLaserPointer": ("LaserPointer", 0), "MoonBaboonRocketPhase": ("Rockets", 0),
                    "MoonBaboonInsideUFO": ("Interior", 0), "MoonBaboonInsideUFO_Crusher": ("Interior", 2),
                    "MoonBaboonInsideUFO_Pedal": ("Interior", 3), "MoonBaboonInsideUFO_ElectricWall": ("Interior", 4), "MoonBaboonMoon": ("Moon", 0)}
        self.assertEqual(names, sorted(expected))
        stages = re.findall(r'StageNames\.Add\("(\w+)"\)', MOON)
        for point, (name, stage) in expected.items():
            self.assertEqual(MB["RestoredPhase"](point), phase(name), point)
            self.assertEqual(MB["RestoredStage"](point), stage, point)
        self.assertEqual([stages[i] for i in (2, 3, 4)], ["Checkpoint_UFOCrusher", "Checkpoint_UFOPedal", "Checkpoint_UFOElectricWall"])

    def test_interior_points_never_set_the_boss_flags_so_the_live_state_reads_p1(self):
        script = level_script(BOSS_LEVEL)
        for point in ("MoonBaboonInsideUFO", "MoonBaboonInsideUFO_Crusher", "MoonBaboonInsideUFO_Pedal", "MoonBaboonInsideUFO_ElectricWall"):
            members = {effect.member for effect in script.effects(point + "__ProgressPoint")}
            self.assertNotIn("NetCodyEnteredUFO", members)
            self.assertIn("TeleportPlayerToCheckpointWithCameraSnap", members)
        MB_SCOPE.update(Boss=boss(), Arcade=None, bArcadeSeen=False)
        self.assertEqual(MB["LivePhase"](phase("Waiting")), phase("LaserPointer"), "what log 041 resolved")
        self.assertEqual(resolve(phase("Interior"), boss()), phase("Interior"))

    def test_direct_load_at_each_checkpoint_resolves_the_restored_phase(self):
        cases = {"MoonBaboonIntro": ("Waiting", boss(HealthBarWidget=None)), "MoonBaboonLaserPointer": ("LaserPointer", boss()),
                 "MoonBaboonRocketPhase": ("Rockets", boss(CurrentAttackMode="EMoonBaboonAttackMode::Rockets")),
                 "MoonBaboonInsideUFO": ("Interior", boss()), "MoonBaboonInsideUFO_ElectricWall": ("Interior", boss()),
                 "MoonBaboonMoon": ("Moon", boss(disabled=True))}
        for point, (name, live) in cases.items():
            self.assertEqual(resolve(MB["RestoredPhase"](point), live), phase(name), point)

    def test_live_progress_runs_ahead_of_the_restored_point(self):
        self.assertEqual(resolve(phase("Interior"), boss(disabled=True)), phase("Eject"))
        self.assertEqual(resolve(phase("Waiting"), boss(bCodyEnteredUfo=True)), phase("Interior"))
        self.assertEqual(resolve(phase("Moon"), boss(disabled=True), subset.Struct(bActive=True)), phase("Moon"))

    def test_nothing_starts_before_the_game_finished_restoring(self):
        hold = MB["HoldReason"]
        self.assertEqual(hold(False, False, False, True, False), "the fight actors have not begun play")
        self.assertEqual(hold(True, False, False, True, True), "loading screen")
        self.assertEqual(hold(False, False, False, False, True), "movement components not initialized")
        self.assertEqual(hold(False, False, False, True, True), "")
        tick = subset.function_text(MOON, "TickActive")
        self.assertIn("Boss.HasActorBegunPlay()", tick)
        self.assertLess(tick.index("Settle(DeltaTime)"), tick.index("StepInterior(DeltaTime)"))
        self.assertIn("bRestored && Phase == EItoMoonBaboonPhase::Interior", tick)
        claim_text = subset.function_text(MOON, "MakeClaim")
        held = claim_text[claim_text.index("if (!Hold.IsEmpty())"):claim_text.index("return Claim;")]
        self.assertIn("Claim.bFollowAllowed = false;", held)
        self.assertIn("Claim.bRegroupAllowed = false;", held)
        self.assertNotIn("Boss.", held)

    def test_death_and_respawn_hold_the_sequence_again(self):
        self.assertEqual(MB["HoldReason"](False, False, True, True, True), "a character is dead or respawning")
        suspend = subset.function_text(MOON, "Suspend")
        self.assertIn("bRestored = false;", suspend)
        self.assertIn("Restart();", subset.function_text(MOON, "TickActive"))

    def test_victory_releases_the_companion(self):
        self.assertEqual(resolve(phase("Moon"), boss(disabled=True), subset.Struct(bActive=False), arcade_seen=True), phase("Victory"))
        tick = subset.function_text(MOON, "TickActive")
        self.assertIn('ItoAuthority::Release(ItoMoonBaboon::Owner, Phase == EItoMoonBaboonPhase::Victory ? "Moon Baboon defeated"', tick)
        self.assertIn("State.Claim.Owner != Owner", subset.function_text(AUTHORITY, "Release"))


class RolesAndAreaTests(unittest.TestCase):
    def interior_claim(self, companion_cody):
        area = MB["CompanionArea"](phase("Interior"), companion_cody)
        return claim(bHasArea=area >= 0, bCompanionInside=area == 1, bRegroupAllowed=not MB["KeepsApart"](phase("Interior")))

    def test_separation_is_kept_from_cody_entry_to_the_moon(self):
        for name in ("EnterUFO", "Interior", "Eject", "Moon"):
            self.assertTrue(MB["KeepsApart"](phase(name)), name)
        for name in ("LaserPointer", "Slam", "Lift", "RipGun", "Rockets"):
            self.assertFalse(MB["KeepsApart"](phase(name)), name)

    def test_recall_cannot_put_companion_may_into_the_ufo(self):
        held = self.interior_claim(companion_cody=False)
        self.assertFalse(held.bRegroupAllowed)
        self.assertIn("inside the UFO interior", AUTH["AreaRefusal"](held, CODY_041))
        self.assertEqual(AUTH["AreaRefusal"](held, MAY_041), "")
        blocker = subset.function_text(RECALL, "Blocker")
        self.assertIn("!ItoAuthority::RegroupAllowed()", blocker)
        step = subset.function_text(COMPANION, "StepRecall")
        self.assertLess(step.index('ItoAuthority::AllowsCompanionAt("Recall", Target.Location, Refusal)'), step.index("MoveToOwnSurface("))
        move = subset.function_text(COMPANION, "MoveTo")
        self.assertLess(move.index("ItoAuthority::AllowsCompanionAt("), move.index("Player.TeleportActor("))

    def test_companion_cody_stays_inside_and_recovers_at_its_stage(self):
        held = self.interior_claim(companion_cody=True)
        self.assertTrue(held.bCompanionInside)
        stage = station("Checkpoint_UFOCrusher")
        self.assertEqual(AUTH["AreaRefusal"](held, stage), "")
        self.assertIn("outside the UFO interior", AUTH["AreaRefusal"](held, MAY_041))
        self.assertIn("MoveTo(Target, \"recovery inside \"", subset.function_text(COMPANION, "RecoverInsideClaim"))
        self.assertIn(", true);", subset.function_text(COMPANION, "RecoverInsideClaim"))

    def test_a_character_switch_swaps_the_areas(self):
        self.assertEqual(MB["CompanionArea"](phase("Interior"), True), 1)
        self.assertEqual(MB["CompanionArea"](phase("Interior"), False), 0)
        self.assertEqual(MB["CompanionArea"](phase("LaserPointer"), True), 0, "nobody belongs in the interior before the entry")
        self.assertEqual(MB["CompanionArea"](phase("Victory"), False), -1)
        activated = subset.function_text(MOON, "OnActivated")
        self.assertIn("Restart();", activated)

    def test_the_interior_resumes_at_the_restored_or_nearest_stage(self):
        step = subset.function_text(MOON, "StepInterior")
        self.assertIn("NearestStage(Player.ActorLocation)", step)
        self.assertIn("Go(EntryStage,", step)
        self.assertIn("Confirmed >= 0 ? Confirmed : EntryStage", step)


class InitialisationTests(unittest.TestCase):
    def test_the_first_tick_seeds_the_gravity_without_a_transition(self):
        tick = subset.function_text(COMPANION, "TickActive")
        seed = tick.index("if (TrailUp.IsZero())")
        self.assertLess(seed, tick.index('NoteTransition("a gravity change")'))
        self.assertIn("TrailUp = FVector::ZeroVector;", subset.function_text(COMPANION, "OnActivated"))

    def test_the_companion_holds_still_while_the_level_restores(self):
        tick = subset.function_text(COMPANION, "TickActive")
        self.assertLess(tick.index("HoldWhileRestoring(Human, DeltaTime)"), tick.index("StepRecall(Human)"))
        self.assertLess(tick.index("HoldWhileRestoring(Human, DeltaTime)"), tick.index("StepTransition(Human, DeltaTime)"))
        hold = subset.function_text(COMPANION, "HoldWhileRestoring")
        self.assertIn("Game::IsInLoadingScreen()", hold)
        self.assertIn("InitTime >= InitSettle", hold)


class CrashTests(unittest.TestCase):
    def test_the_minidump_fault_is_a_script_tick_reading_a_null_actor_location(self):
        if not (CRASH_041 / crash_report.CONTEXT).is_file():
            raise unittest.SkipTest("crash folder of session 041 not present")
        summary = crash_report.summarize(CRASH_041)
        self.assertTrue(crash_report.is_gameplay_crash(summary))
        self.assertIn("reading address 0x0000000000000130", summary["ErrorMessage"])
        frames = crash_report.frames(CRASH_041)
        self.assertEqual(frames[0], "ItTakesTwo+0x2f30c44")
        self.assertIn("ItTakesTwo+0x4eabcd6", frames)

    def test_the_companion_is_never_placed_on_the_human_spot(self):
        meeting = subset.function_text(COMPANION, "FindMeetingPoint")
        self.assertIn("Trail[Index].Location.Distance(Human.ActorLocation) < MinSeparation", meeting)
        self.assertGreater(subset.constants(COMPANION)["MinSeparation"], 0)
        sap = source("ItoSapMatch.as")
        regroup = subset.function_text(sap, "RegroupAtProgressPoint")
        self.assertNotIn(": Human.ActorLocation;", regroup)

    def test_every_companion_teleport_asks_the_authority_first(self):
        for name, mover in (("ItoCoopTask.as", "Player.TeleportActor(Spot"), ("ItoCoopBypass.as", "Companion.TeleportActor(Spot"),
                            ("ItoSapMatch.as", "Companion.TeleportActor(Spot"), ("ItoMoonBaboon.as", "Player.TeleportActor(Target.Location")):
            text = source(name)
            self.assertLess(text.rindex("ItoAuthority::AllowsCompanionAt(", 0, text.index(mover)), text.index(mover), name)


class LauncherTests(unittest.TestCase):
    CONTEXT = """<?xml version="1.0" encoding="UTF-8"?>
<FGenericCrashContext><RuntimeProperties>
<CrashType>Crash</CrashType>
<ErrorMessage>Unhandled Exception: EXCEPTION_ACCESS_VIOLATION reading address 0x0000000000000130</ErrorMessage>
<SecondsSinceStart>68</SecondsSinceStart>
<PCallStack>
ItTakesTwo  0x00007ff7c7060000 + 2f30c44
ItTakesTwo  0x00007ff7c7060000 + 14b9c39
</PCallStack>
</RuntimeProperties></FGenericCrashContext>
"""

    def test_a_gameplay_crash_is_reported_with_its_frames(self):
        with isolated_dir("crash") as root:
            folder = root / "UE4CC-test_0000"
            folder.mkdir()
            (folder / crash_report.CONTEXT).write_text(self.CONTEXT, encoding="utf-8")
            (folder / crash_report.MINIDUMP).write_bytes(b"MDMP")
            lines = crash_report.format_lines(folder, crash_report.summarize(folder))
        self.assertIn("[crash] SecondsSinceStart: 68", lines)
        self.assertIn("[crash] frame 0: ItTakesTwo+0x2f30c44", lines)
        self.assertTrue(any(line.startswith("[crash] gameplay crash: native fault 68 s") for line in lines))
        self.assertTrue(any(line.startswith("[crash] minidump: ") for line in lines))

    def test_the_compile_error_hint_is_not_given_after_a_gameplay_crash(self):
        with isolated_dir("crash") as root:
            _outcome, text = simulated_session(root, code=3, crash="Unhandled Exception: EXCEPTION_ACCESS_VIOLATION reading address 0x130")
        self.assertIn("nonzero exit after a gameplay crash", text)
        self.assertNotIn("nonzero exit: AngelScript compile errors", text)


if __name__ == "__main__":
    unittest.main()
