"""Solo fullscreen: the request, its priority, the restore rule and co-op preservation.

ViewModel reproduces the native view-size rules read from the executable (per-player request list sorted by
priority, newest wins among equals, a Fullscreen player takes the screen unless the other is Fullscreen at a higher
priority). It shows the scenarios behave as intended under those rules; it is not proof of in-engine behavior.
"""
import re
import unittest

from helpers import REAL_GAME, ROOT, patcher

MOD = ROOT / "mod"
VIEW = (MOD / "Script" / "ItTakesOne" / "ItoSoloViewCapability.as").read_text(encoding="utf-8")
PLAYER_PATCH = (MOD / "patches" / "Vino" / "Characters" / "PlayerCharacter.as.diff").read_text(encoding="utf-8")
PRIORITIES = ["Level", "Low", "Medium", "Gameplay", "High", "Cutscene", "Override"]
RESTORE_DELAY = float(re.search(r"const float RestoreDelay = ([\d.]+)f;", VIEW).group(1))
RETRY_INTERVAL = float(re.search(r"const float RetryInterval = ([\d.]+)f;", VIEW).group(1))


def function_body(text: str, signature: str) -> str:
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


class ViewPoint:
    def __init__(self):
        self.requests = []

    def apply(self, instigator, size, priority):
        self.clear(instigator)
        rank = PRIORITIES.index(priority)
        index = len(self.requests)
        while index > 0 and rank < PRIORITIES.index(self.requests[index - 1][2]):
            index -= 1
        self.requests.insert(index, (instigator, size, priority))

    def clear(self, instigator):
        self.requests = [r for r in self.requests if r[0] != instigator]

    @property
    def size(self):
        return self.requests[-1][1] if self.requests else "Normal"

    @property
    def priority(self):
        return PRIORITIES.index(self.requests[-1][2]) if self.requests else 0


def layout(human: ViewPoint, companion: ViewPoint) -> str:
    if human.size == "Fullscreen" and (companion.size != "Fullscreen" or human.priority >= companion.priority):
        return "human"
    if companion.size == "Fullscreen":
        return "companion"
    return "split"


class SoloView:
    """Mirror of UItoSoloViewCapability's request and restore decisions."""

    def __init__(self, human: ViewPoint, companion: ViewPoint, priority="High"):
        self.human, self.companion, self.base = human, companion, priority
        self.priority = priority
        self.was_in_cutscene = False
        self.yielded = False
        self.restores = 0
        self.clock = 0.0
        self.requested_at = 0.0
        self.time = 0.0
        human.apply("solo", "Fullscreen", priority)

    @property
    def restored(self):
        return self.restores > 0

    def request(self, priority):
        self.priority = priority
        self.requested_at = self.clock
        self.human.apply("solo", "Fullscreen", priority)

    def tick(self, seconds, cutscene=False, loading=False, fight=False, step=0.1):
        for _ in range(int(round(seconds / step))):
            self.clock += step
            if cutscene != self.was_in_cutscene:
                self.was_in_cutscene = cutscene
                if cutscene and self.priority != self.base:
                    self.request(self.base)
                if cutscene:
                    self.companion.clear("solo")
                self.time = 0.0
            if fight != self.yielded:
                self.yielded = fight
                if fight:
                    self.human.clear("solo")
                    self.companion.clear("solo")
                else:
                    self.request(self.base)
            if fight:
                continue
            full = layout(self.human, self.companion) == "human"
            self.time = 0.0 if full or cutscene or loading else self.time + step
            if (not full and not cutscene and not loading and self.clock - self.requested_at >= RETRY_INTERVAL - 1e-6
                    and self.time >= RESTORE_DELAY - 1e-6):
                self.restores += 1
                shown = layout(self.human, self.companion)
                self.request("Cutscene")
                if shown == "companion":
                    self.companion.apply("solo", "Hide", "Cutscene")
        return layout(self.human, self.companion)


class ScenarioTests(unittest.TestCase):
    def solo(self, priority="High"):
        human, companion = ViewPoint(), ViewPoint()
        return human, companion, SoloView(human, companion, priority)

    def test_awakening_level_requests_beat_medium_but_not_high(self):
        for priority, expected in (("Medium", "split"), ("High", "human")):
            with self.subTest(priority=priority):
                human, companion, view = self.solo(priority)
                human.apply("Awakening_BP", "Large", "Gameplay")
                human.apply("Awakening_BP", "Normal", "Gameplay")
                self.assertEqual(layout(human, companion), expected)

    def test_cody_and_may_are_the_same_case(self):
        for human_name in ("Cody", "May"):
            with self.subTest(human=human_name):
                human, companion, view = self.solo()
                companion.apply("Awakening_BP", "Fullscreen", "Gameplay")
                self.assertEqual(view.tick(1.0), "human")

    def test_competing_gameplay_volume(self):
        human, companion, view = self.solo()
        human.apply("TrackOverlappingPlayersCameraVolume", "Small", "Gameplay")
        companion.apply("TrackOverlappingPlayersCameraVolume", "Large", "Gameplay")
        self.assertEqual(view.tick(1.0), "human")

    def test_companion_seat_fullscreen_is_beaten_and_cleared_by_cutscenes(self):
        human, companion, view = self.solo()
        companion.apply("seat", "Fullscreen", "Cutscene")
        self.assertEqual(view.tick(0.5), "companion")
        self.assertEqual(view.tick(4.0), "human")
        self.assertEqual(companion.size, "Hide")
        view.tick(1.0, cutscene=True)
        self.assertNotIn("solo", [r[0] for r in companion.requests])
        companion.clear("seat")
        self.assertEqual(view.tick(1.0), "human")

    def test_cutscene_layout_wins_and_gameplay_returns_to_fullscreen(self):
        human, companion, view = self.solo()
        human.apply("sequence", "Normal", "Cutscene")
        self.assertEqual(view.tick(3.0, cutscene=True), "split")
        human.clear("sequence")
        self.assertEqual(view.tick(0.2), "human")
        self.assertEqual(view.priority, "High")

    def test_companion_cinematic_is_shown(self):
        human, companion, view = self.solo()
        companion.apply("sequence", "Fullscreen", "Cutscene")
        self.assertEqual(view.tick(5.0, cutscene=True), "companion")

    def test_stale_cutscene_request_is_restored_after_the_delay(self):
        human, companion, view = self.solo()
        human.apply("stale sequence", "Normal", "Cutscene")
        self.assertEqual(view.tick(RETRY_INTERVAL - 0.3), "split")
        self.assertEqual(view.tick(0.5), "human")
        self.assertEqual(view.priority, "Cutscene")
        human.apply("next sequence", "Normal", "Cutscene")
        self.assertEqual(view.tick(1.0, cutscene=True), "split")
        self.assertEqual(view.priority, "High")

    def test_flight_split_requests_are_countered_every_time(self):
        human, companion, view = self.solo()
        self.assertEqual(view.tick(RETRY_INTERVAL + 0.5), "human")
        for wave in range(3):
            with self.subTest(wave=wave):
                human.apply(f"FlyingMachine sequence {wave}", "Normal", "Cutscene")
                self.assertEqual(view.tick(0.1), "split")
                self.assertEqual(view.tick(0.7), "human")
                self.assertEqual(view.tick(RETRY_INTERVAL + RESTORE_DELAY), "human")
        self.assertEqual(view.restores, 3, "not a single restore per cutscene cycle")

    def test_switch_in_flight_gives_the_new_human_fullscreen(self):
        cody, may = ViewPoint(), ViewPoint()
        SoloView(cody, may)
        may.apply("Escape_BP", "Fullscreen", "Gameplay")
        self.assertEqual(layout(cody, may), "human")
        cody.clear("solo")
        SoloView(may, cody)
        cody.apply("Escape_BP", "Fullscreen", "Gameplay")
        self.assertEqual(layout(may, cody), "human")

    def test_plane_fight_keeps_the_pilot_framing(self):
        human, companion, view = self.solo()
        companion.apply("BP_MeleeManager", "Fullscreen", "Gameplay")
        self.assertEqual(view.tick(1.0, fight=True), "companion")
        self.assertEqual(view.tick(RETRY_INTERVAL + 2.0, fight=True), "companion", "no restore fights the fight framing")
        companion.clear("BP_MeleeManager")
        self.assertEqual(view.tick(0.2), "human")

    def test_loading_screen_is_not_overridden(self):
        human, companion, view = self.solo()
        companion.apply("FadeManagerComponent", "Fullscreen", "Cutscene")
        self.assertEqual(view.tick(5.0, loading=True), "companion")
        self.assertFalse(view.restored)

    def test_map_change_and_respawn(self):
        human, companion, view = self.solo()
        human, companion = ViewPoint(), ViewPoint()
        view = SoloView(human, companion)
        self.assertEqual(view.tick(0.5), "human")
        human.apply("PlayerRespawnHUDCapability", "Small", "Low")
        self.assertEqual(view.tick(2.0), "human")

    def test_solo_disabled_keeps_the_original_split(self):
        human, companion = ViewPoint(), ViewPoint()
        self.assertEqual(layout(human, companion), "split")


class ScriptTests(unittest.TestCase):
    def test_priorities(self):
        self.assertIn("return EHazeViewPointPriority::High;", function_body(VIEW, "EHazeViewPointPriority GameplayPriority()"))
        self.assertIn("return EHazeViewPointPriority::Cutscene;", function_body(VIEW, "EHazeViewPointPriority RestorePriority()"))
        self.assertNotIn("EHazeViewPointPriority::Medium", VIEW)
        self.assertNotIn("EHazeViewPointPriority::Override", VIEW)

    def test_restore_conditions(self):
        body = function_body(VIEW, "bool ShouldRestore(")
        for needle in ("!bHumanFullscreen", "!bInCutscene", "!bLoading", "SinceRequest >= RetryInterval", "NotFullscreenTime >= RestoreDelay"):
            self.assertIn(needle, body)
        self.assertNotIn("bRestored", VIEW, "restores are repeated, not once per cutscene cycle")
        self.assertIn("Player.ClearViewSizeOverride(this, EHazeViewPointBlendSpeed::Instant);\n\t\tPlayer.ApplyViewSizeOverride(", function_body(VIEW, "void Request("),
                      "re-applied as the newest request among equals")
        tick = function_body(VIEW, "void TickActive(")
        self.assertIn("Game::IsInLoadingScreen()", tick)
        self.assertIn("Request(ItoView::GameplayPriority(), \"cutscene started", tick)

    def test_gated_to_the_solo_human_for_both_characters(self):
        self.assertIn("ItoSolo::IsHuman(Player)", function_body(VIEW, "EHazeNetworkActivation ShouldActivate()"))
        self.assertIn("ItoSolo::IsHuman(Player)", function_body(VIEW, "EHazeNetworkDeactivation ShouldDeactivate()"))
        self.assertIn("ClearViewSizeOverride(this", function_body(VIEW, "void OnDeactivated("))
        for needle in ("IsCody()", "IsMay()", "Game::Cody", "Game::May"):
            self.assertNotIn(needle, VIEW)
        self.assertIn("AddCapability(UItoSoloViewCapability::StaticClass());", PLAYER_PATCH)

    def test_vehicle_awareness(self):
        cutscene = function_body(VIEW, "bool IsInCutscene()")
        self.assertIn("bIsControlledByCutscene", cutscene)
        self.assertIn("!ItoVehicles::IsSeated(Player)", cutscene, "a sequence during a flight is still gameplay")
        self.assertIn("HumanSeat == ItoVehicles::Fighter && CompanionSeat == ItoVehicles::Pilot", function_body(VIEW, "bool YieldsToFight("))
        tick = function_body(VIEW, "void TickActive(")
        self.assertIn("ItoView::YieldsToFight(", tick)
        self.assertIn("ItoVehicles::Describe(Player)", tick)

    def test_only_the_view_size_stack_is_used(self):
        for needle in ("SetForceDisableSplitscreen", "SetViewSizeOverride", "SetSplitScreenMode"):
            self.assertNotIn(needle, VIEW)
        self.assertIn("EHazeViewPointSize::Fullscreen", function_body(VIEW, "void Request("))
        self.assertNotIn("EHazeViewPointSize::Hide", function_body(VIEW, "void Request("), "the companion is hidden only when it took the screen")

    def test_companion_hidden_only_when_it_took_the_screen_in_gameplay(self):
        restore = function_body(VIEW, "void TickActive(")
        self.assertIn('if (Layout == "companion fullscreen")\n\t\t\t\tHideCompanion(ItoView::RestorePriority());', restore)
        hide = function_body(VIEW, "void HideCompanion(")
        self.assertIn("Companion.ApplyViewSizeOverride(this, EHazeViewPointSize::Hide, EHazeViewPointBlendSpeed::Instant, Priority);", hide)
        self.assertIn('ShowCompanion("cutscene started");', restore)
        self.assertIn('ShowCompanion("plane fight framing");', restore)
        self.assertIn('ShowCompanion("solo human changed");', function_body(VIEW, "void OnDeactivated("))

    def test_telemetry_fields(self):
        report = function_body(VIEW, "void ReportLayout(")
        for needle in ("GetPlayerViewSizePercentage(Player)", "GetPlayerViewSizePercentage(Companion)", "PriorityName(RequestedPriority)", "Cause(Shown)",
                       '"cutscene" : "gameplay"'):
            self.assertIn(needle, report)
        self.assertIn('"requested Fullscreen at "', function_body(VIEW, "void Request("))


@unittest.skipUnless((REAL_GAME / "Nuts" / "Binaries" / "Win64" / "ItTakesTwo.exe").is_file(), "game not installed")
class RealInstallTests(unittest.TestCase):
    """Read-only: the facts the priority choice depends on."""

    def test_priority_order_in_the_executable(self):
        data = (REAL_GAME / "Nuts" / "Binaries" / "Win64" / "ItTakesTwo.exe").read_bytes()
        positions = [data.find(f"EHazeViewPointPriority::{name}\0".encode()) for name in PRIORITIES]
        self.assertTrue(all(p > 0 for p in positions), positions)
        self.assertEqual(positions, sorted(positions))

    def test_default_request_priority_is_gameplay(self):
        binds = (REAL_GAME / "Nuts" / "Script" / "Binds.Cache").read_bytes()
        self.assertIn(b"void ApplyViewSizeOverride(UObject Instigator,EHazeViewPointSize Size,EHazeViewPointBlendSpeed BlendSpeed = "
                      b"EHazeViewPointBlendSpeed::Normal,EHazeViewPointPriority Priority = EHazeViewPointPriority::Gameplay)", binds)

    def test_original_scripts_that_compete(self):
        script = REAL_GAME / "Nuts" / "Script"
        volume, _ = patcher.decode_script((script / "Vino/Camera/Actors/Volumes/TrackOverlappingPlayersCameraVolume.as").read_bytes())
        self.assertIn("Player.ApplyViewSizeOverride(this, EHazeViewPointSize::Normal, AdjustScreenSplitBlendSpeed);", volume)
        respawn, _ = patcher.decode_script((script / "Vino/PlayerHealth/PlayerRespawnHUDCapability.as").read_bytes())
        self.assertIn("EHazeViewPointPriority::Low", respawn)
        fade, _ = patcher.decode_script((script / "Peanuts/Fades/FadeManagerComponent.as").read_bytes())
        self.assertIn("EHazeViewPointPriority::Cutscene", fade)


if __name__ == "__main__":
    unittest.main()
