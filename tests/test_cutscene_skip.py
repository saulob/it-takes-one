"""Regression checks for the solo cutscene skip.

The skip itself is native (AHazeLevelSequenceActor); these tests pin how the scripts drive it:
the original activation rules stay untouched, the companion slot only follows a human hold in a
solo session, and nothing requests a skip on its own.
"""
import re
import unittest

from helpers import REAL_GAME, ROOT, patcher

MOD = ROOT / "mod"
SKIP = MOD / "Script" / "ItTakesOne" / "ItoCutsceneSkip.as"
SOLO = MOD / "Script" / "ItTakesOne" / "ItoSolo.as"
CAPABILITY_PATCH = MOD / "patches" / "Peanuts" / "LevelSequence" / "SkipCutsceneCapability.as.diff"
OVERLAY_PATCH = MOD / "patches" / "Rice" / "MainMenu" / "MainMenuSkipCutsceneOverlay.as.diff"
CAPABILITY = REAL_GAME / "Nuts" / "Script" / "Peanuts" / "LevelSequence" / "SkipCutsceneCapability.as"
OVERLAY = REAL_GAME / "Nuts" / "Script" / "Rice" / "MainMenu" / "MainMenuSkipCutsceneOverlay.as"


def function_body(text: str, signature: str) -> str:
    start = text.index(signature)
    open_brace = text.index("{", start)
    depth = 0
    for index in range(open_brace, len(text)):
        depth += {"{": 1, "}": -1}.get(text[index], 0)
        if depth == 0:
            return text[open_brace:index + 1]
    raise AssertionError(f"unbalanced body for {signature}")


def patched(original_path, patch_path) -> tuple[str, str]:
    original, _ = patcher.decode_script(original_path.read_bytes())
    return original, patcher.apply(original, patch_path.read_text(encoding="utf-8"))


class PatchShapeTests(unittest.TestCase):
    def test_patches_only_add_lines(self):
        for patch in (CAPABILITY_PATCH, OVERLAY_PATCH):
            with self.subTest(patch=patch.name):
                self.assertEqual(patcher.is_extension_only(patch.read_text(encoding="utf-8")), [])

    def test_capability_patch_removes_nothing(self):
        hunks = patcher.parse(CAPABILITY_PATCH.read_text(encoding="utf-8"))
        self.assertEqual([line for hunk in hunks for line in hunk.removed], [])


class MirrorRuleTests(unittest.TestCase):
    skip = SKIP.read_text(encoding="utf-8")
    solo = SOLO.read_text(encoding="utf-8")

    def test_gate_precedes_every_companion_write(self):
        body = function_body(self.skip, "void MirrorForCompanion(")
        gate = body.index("if (!ShouldMirror(Human))")
        writes = [m.start() for m in re.finditer(r"SetPlayerWantsToSkipSequence\(", body)]
        self.assertEqual(len(writes), 2)
        self.assertTrue(all(gate < position for position in writes))
        for call in re.findall(r"SetPlayerWantsToSkipSequence\(([^)]*)\)", body):
            self.assertEqual([part.strip() for part in call.split(",")], ["Companion", "bWantsToSkip"])
        self.assertIn("const EHazePlayer Companion = ItoLobby::Opposite(Human);", body)

    def test_should_mirror_requires_setting_and_solo_session(self):
        body = function_body(self.skip, "bool ShouldMirror(")
        self.assertIn("CVar_ItoCutsceneSkip.GetInt() != 0", body)
        self.assertIn("ItoSolo::IsSessionActive()", body)

    def test_solo_session_is_off_online_and_outside_local_lobbies(self):
        body = function_body(self.solo, "bool IsSessionActive()")
        first_return = body.index("return false;")
        self.assertLess(body.index("Network::IsNetworked()"), first_return)
        self.assertIn("Lobby.Network != EHazeLobbyNetwork::Local", body)

    def test_companion_input_is_not_mirrored(self):
        body = function_body(self.skip, "void OnPlayerHold(")
        self.assertLess(body.index("!ItoSolo::IsHuman(Player)"), body.index("MirrorForCompanion("))

    def test_no_automatic_skip(self):
        for path in (MOD / "Script" / "ItTakesOne").glob("*.as"):
            text = path.read_text(encoding="utf-8")
            with self.subTest(file=path.name):
                self.assertNotIn("NetInitiateSkipSequence", text)
                self.assertIsNone(re.search(r"WantsToSkipSequence\([^)]*\btrue\)", text))
        added = "\n".join(line for patch in (CAPABILITY_PATCH, OVERLAY_PATCH)
                          for hunk in patcher.parse(patch.read_text(encoding="utf-8")) for line in hunk.added)
        self.assertNotIn("WantsToSkipSequence", added)
        self.assertNotIn("NetInitiateSkipSequence", added)

    def test_cutscene_skip_setting_default_is_on(self):
        template = (MOD / "templates" / "ItoBuildConfig.as.in").read_text(encoding="utf-8")
        self.assertIn('CVar_ItoCutsceneSkip("ItTakesOne.CutsceneSkip", {{CUTSCENE_SKIP}}', template)


@unittest.skipUnless(CAPABILITY.is_file() and OVERLAY.is_file(), "game scripts not installed")
class OriginalFlowTests(unittest.TestCase):
    def test_activation_rules_unchanged(self):
        original, result = patched(CAPABILITY, CAPABILITY_PATCH)
        for signature in ("EHazeNetworkActivation ShouldActivate()", "EHazeNetworkDeactivation ShouldDeactivate()"):
            with self.subTest(signature=signature):
                self.assertEqual(function_body(result, signature), function_body(original, signature))
        self.assertIn("SkippableSetting == EHazeSkippableSetting::None", function_body(result, "ShouldActivate()"))
        self.assertIn("IsActioning(ActionNames::SkipCutscene)", function_body(result, "ShouldActivate()"))

    def test_mirror_follows_the_original_call_with_the_same_value(self):
        _, result = patched(CAPABILITY, CAPABILITY_PATCH)
        activated = function_body(result, "void OnActivated(")
        deactivated = function_body(result, "void OnDeactivated(")
        self.assertLess(activated.index("SetPlayerWantsToSkipSequence(PlayerOwner.Player, true)"),
                        activated.index("ItoCutsceneSkip::OnPlayerHold(PlayerOwner, SequenceActor, true)"))
        self.assertLess(deactivated.index("SetPlayerWantsToSkipSequence(PlayerOwner.Player, false)"),
                        deactivated.index("ItoCutsceneSkip::OnPlayerHold(PlayerOwner, LastUsedLevelSequenceActor, false)"))
        self.assertLess(deactivated.index("OnPlayerHold("), deactivated.index("LastUsedLevelSequenceActor = nullptr"))

    def test_menu_overlay_mirrors_each_key_event(self):
        _, result = patched(OVERLAY, OVERLAY_PATCH)
        for handler, value in (("FEventReply OnKeyDown(", "true"), ("FEventReply OnKeyUp(", "false")):
            body = function_body(result, handler)
            with self.subTest(handler=handler):
                original_call = body.index(f"NetSetPlayerWantsToSkipSequence(SkipPlayer, {value})")
                mirror = body.index(f"ItoCutsceneSkip::MirrorForCompanion(CameraUser.ActiveLevelSequenceActor, SkipPlayer, {value}, true)")
                self.assertLess(original_call, mirror)
        self.assertIn("IsRepeat()", function_body(result, "FEventReply OnKeyDown("))


class NativeModelTests(unittest.TestCase):
    """Two-slot confirmation model: a skip completes after both slots are held for the hold time."""

    HOLD = 1.0

    def run_model(self, human_holds, solo, mirror_enabled=True, step=0.1):
        held = {"human": 0.0, "companion": 0.0}
        for pressed in human_holds:
            companion_pressed = pressed and solo and mirror_enabled
            held["human"] = held["human"] + step if pressed else 0.0
            held["companion"] = held["companion"] + step if companion_pressed else 0.0
            if min(held.values()) >= self.HOLD - 1e-9:
                return True
        return False

    def test_solo_hold_skips_after_original_time(self):
        self.assertTrue(self.run_model([True] * 10, solo=True))
        self.assertFalse(self.run_model([True] * 9, solo=True))

    def test_release_cancels(self):
        self.assertFalse(self.run_model([True] * 5 + [False] + [True] * 5, solo=True))

    def test_coop_still_needs_both(self):
        self.assertFalse(self.run_model([True] * 30, solo=False))

    def test_setting_off_needs_both(self):
        self.assertFalse(self.run_model([True] * 30, solo=True, mirror_enabled=False))


if __name__ == "__main__":
    unittest.main()
