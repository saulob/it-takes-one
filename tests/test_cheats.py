"""Movement options of the solo human (Infinite Jump, Jump Height, Air Dash Multiplier, Movement Speed), the runtime
option registry and its settings plumbing; Infinite Jump has no hotkey (F10 menu only). Multi Jump and Infinite Air Dash were removed.

The mirrors follow the original air jump and composable settings rules as the scripts read them; they do not prove
engine behavior, which is validated manually in game.
"""
import argparse
import json
import math
import re
import unittest
from types import SimpleNamespace

import as_subset as subset
from helpers import REAL_GAME, ROOT, prepare_game

SCRIPTS = ROOT / "mod" / "Script" / "ItTakesOne"
CHEATS = (SCRIPTS / "ItoCheatsCapability.as").read_text(encoding="utf-8")
CONFIG = (SCRIPTS / "ItoConfig.as").read_text(encoding="utf-8")
CONTROL = (SCRIPTS / "ItoControl.as").read_text(encoding="utf-8")
TEMPLATE = (ROOT / "mod" / "templates" / "ItoBuildConfig.as.in").read_text(encoding="utf-8")
BUILD = (ROOT / "tools" / "build.ps1").read_text(encoding="utf-8")
PLAYER_DIFF = (ROOT / "mod" / "patches" / "Vino" / "Characters" / "PlayerCharacter.as.diff").read_text(encoding="utf-8")
INPUT_INI = (ROOT / "mod" / "input" / "WindowsInput.ini").read_text(encoding="utf-8")
PROFILES = json.loads((ROOT / "config" / "profiles.json").read_text(encoding="utf-8"))
ORIGINAL = REAL_GAME / "Nuts" / "Script" / "Vino" / "Movement"


def body(text, signature):
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


# ---------------------------------------------------------------- air jump mirror

COOLDOWN = 0.175
BUFFER = 0.3
GRANT_CONFIRM = 0.35
PENDING = 0.25
GRACE = 0.08


class Air:
    """One airborne character: CharacterAirJumpCapability, UCharacterAirJumpsComponent and UItoCheatsCapability in its
    Input tick group. Each new press waits in a short buffer until the one-frame block or the running jump permits it."""

    def __init__(self, infinite):
        self.infinite = infinite
        self.time = 0.0
        self.floor_jump = -1.0
        self.charges = 1
        self.active = False
        self.blocked = False
        self.unblock_pending = False
        self.granted_at = -1.0
        self.grant_request = None
        self.buffered = -1.0
        self.pending = []
        self.air_jumps = 0
        self.held = False
        self.special = ""
        self.rejected = 0
        self.discarded = 0

    def frame(self, pressed, dt=1 / 60):
        started = pressed and not self.held
        self.held = pressed
        # Input group: FinishGrant, TrackJumps, OnJumpPressed, TryPending.
        if self.unblock_pending:
            self.unblock_pending = False
            self.blocked = False
            self.charges = 1
        elif self.granted_at >= 0 and self.time - self.granted_at > GRANT_CONFIRM:
            self.granted_at = -1.0
            self.discarded += 1
        if started:
            self.press()
        self.try_pending()
        # ActionMovement: the original air jump, which a block keeps off.
        if not self.active and not self.blocked and not self.special:
            buffered = 0 <= self.time - self.buffered < BUFFER if self.buffered >= 0 else False
            if (started or buffered) and self.time - self.floor_jump >= COOLDOWN and self.charges > 0:
                self.active = True
                self.buffered = -1.0
                self.air_jumps += 1
                self.granted_at = -1.0
                self.consume(self.grant_request)
                self.grant_request = None
        if self.active:
            self.charges = max(self.charges - 1, 0)
        self.time += dt

    def press(self):
        if not self.infinite:
            return
        if self.special:
            self.rejected += 1
            return
        self.pending.append((self.time, len(self.pending) + 1))

    def consume(self, serial):
        if serial is None and self.pending:
            self.pending.pop(0)
        else:
            self.pending = [item for item in self.pending if item[1] != serial]

    def try_pending(self):
        if not self.pending or self.unblock_pending or self.granted_at >= 0:
            return
        at, serial = self.pending[0]
        if self.time - at > PENDING:
            self.pending.pop(0)
            self.discarded += 1
            return
        if self.special:
            if self.time - at >= PENDING:
                self.pending.pop(0)
                self.discarded += 1
            return
        if self.time - at < GRACE and self.charges > 0 and not self.active:
            return
        self.pending.pop(0)
        self.granted_at = self.time
        self.grant_request = serial
        self.blocked = True
        self.buffered = self.time
        self.unblock_pending = True
        if self.active:
            self.active = False

    def land(self):
        """The game gives the charge back on landing; the script's count restarts."""
        self.active = False
        self.charges = 1
        self.air_jumps = 0
        self.floor_jump = self.time
        self.pending = []


def presses(air, pattern):
    """pattern: list of (pressed seconds, released seconds)."""
    for down, up in pattern:
        for _ in range(max(int(down * 60), 1)):
            air.frame(True)
        for _ in range(int(up * 60)):
            air.frame(False)
    return air.air_jumps


class InfiniteJumpTests(unittest.TestCase):
    def test_off_keeps_the_single_double_jump(self):
        self.assertEqual(presses(Air(False), [(0.05, 0.25)] * 5), 1)
        self.assertEqual(presses(Air(False), [(0.02, 0.03)] * 8), 1, "fast presses do not add jumps either")

    def test_off_leaves_the_original_jumps_untouched(self):
        tick = body(CHEATS, "void TickActive(")
        off = tick[tick.index("if (!IsInfiniteJump())"):tick.index("TrackJumps();")]
        self.assertIn('ClearPending("Infinite Jump is off");', off)
        self.assertIn("return;", off)
        self.assertNotIn("OnJumpPressed", off)
        self.assertNotIn("BlockCapabilities", off)
        self.assertLess(tick.index("if (!IsInfiniteJump())"), tick.index("OnJumpPressed();"), "no press is queued while the option is off")
        self.assertLess(tick.index("FinishGrant();"), tick.index("if (!IsInfiniteJump())"), "a grant in flight is unblocked even when turned off")
        self.assertIn("ResetJumpTracking();", tick, "toggling resets the count")
        self.assertIn('ItoContext::SetJumps("");', body(CHEATS, "void PublishJumps("))

    def test_each_new_press_gives_exactly_one_more_jump(self):
        for count in (1, 2, 5, 12):
            self.assertEqual(presses(Air(True), [(0.05, 0.25)] * count), count)

    def test_fast_presses_inside_the_cooldown_are_buffered_not_lost(self):
        self.assertEqual(presses(Air(True), [(0.02, 0.03)] * 3 + [(0.02, 0.4)]), 4)

    def test_holding_the_button_never_jumps_again(self):
        self.assertEqual(presses(Air(True), [(3.0, 0.0)]), 1)
        self.assertEqual(presses(Air(True), [(0.05, 0.25), (2.0, 0.1)]), 2)

    def test_a_press_during_the_capability_restart_is_not_lost(self):
        air = Air(True)
        air.frame(True)                      # first air jump
        air.frame(False)
        air.frame(True)                      # starts the one-frame block
        air.frame(False)
        air.frame(True)                      # pressed while the grant is pending
        for _ in range(60):
            air.frame(False)
        self.assertEqual(air.air_jumps, 3)
        self.assertEqual(air.discarded, 0)

    def test_an_old_request_is_discarded_with_a_reason(self):
        air = Air(True)
        air.press()
        air.special = "the player is dead"
        for _ in range(30):
            air.frame(False)
        self.assertGreaterEqual(air.discarded, 1)

    def test_no_extra_jump_where_the_movement_is_not_the_characters(self):
        air = Air(True)
        air.special = "a cutscene controls the player"
        self.assertEqual(presses(air, [(0.05, 0.25)] * 4), 0)
        self.assertEqual(air.rejected, 4, "each refused press is logged as rejected, never counted as a jump")

    def test_an_ordinary_fall_is_not_special_movement(self):
        """Report ITO-RM66JP: every press was refused as special movement because the ledge grab evaluator, which carries
        the LedgeGrab tag, runs during every fall."""
        allowed = body(CHEATS, "FString AirChargeBlock(")
        self.assertNotIn("IsAnyCapabilityActive", allowed)
        self.assertNotIn("MovementSystemTags::", allowed)
        evaluate = ORIGINAL / "Capabilities" / "LedgeGrab" / "CharacterLedgeGrabEvaluateCapability.as"
        if evaluate.is_file():
            text = evaluate.read_text(encoding="utf-8")
            self.assertIn("default CapabilityTags.Add(MovementSystemTags::LedgeGrab);", text)
            self.assertIn("if (MoveComp.IsGrounded())\n\t\t\treturn EHazeNetworkActivation::DontActivate;", text)

    def test_the_script_matches_the_mirror(self):
        pressed = body(CHEATS, "void OnJumpPressed(")
        self.assertIn("FItoJumpRequest Request;", pressed)
        self.assertIn("Pending.Add(Request);", pressed)
        self.assertIn("if (Pending.Num() > MaxPending)", pressed)
        self.assertIn("Discard(JumpSerial,", pressed)
        try_pending = body(CHEATS, "void TryPending(")
        self.assertIn("RequestAge(Request) > PendingWindow", try_pending)
        self.assertIn("RequestAge(Request) < PendingGrace && AirJumps.CanJump() && !bActive", try_pending)
        self.assertIn("BeginGrant(Request, bActive);", try_pending)
        grant = body(CHEATS, "void BeginGrant(")
        self.assertIn("Player.BlockCapabilities(MovementSystemTags::AirJump, this);", grant)
        self.assertIn("JumpBuffer.RegisterJump();", grant)
        self.assertIn("bUnblockPending = true;", grant)
        self.assertIn("const float PendingWindow = %.2ff;" % PENDING, CHEATS)
        self.assertIn("const float PendingGrace = %.2ff;" % GRACE, CHEATS)
        finish = body(CHEATS, "void FinishGrant(")
        self.assertLess(finish.index("Player.UnblockCapabilities(MovementSystemTags::AirJump, this);"), finish.index("AirJumps.ResetJump();"))
        self.assertIn("GrantConfirmTime", finish)
        self.assertIn("const float GrantConfirmTime = %.2ff;" % GRANT_CONFIRM, CHEATS)
        tick = body(CHEATS, "void TickActive(")
        self.assertIn("if (WasActionStarted(ActionNames::MovementJump))\n\t\t\tOnJumpPressed();", tick, "a new press, never a held one")
        self.assertLess(tick.index("FinishGrant();"), tick.index("OnJumpPressed();"))
        self.assertLess(tick.index("if (MoveComp.IsGrounded())"), tick.index("OnJumpPressed();"))
        self.assertIn("TryPending();", tick)
        self.assertIn("ClearPending(\"the player is grounded\");", tick)
        self.assertIn("Player.UnblockCapabilities(MovementSystemTags::AirJump, this);", body(CHEATS, "void OnDeactivated("))
        self.assertIn("ResetJumpTracking();", body(CHEATS, "void OnDeactivated("))
        self.assertIn("Pending.Empty();", body(CHEATS, "void ResetJumpTracking("))
        self.assertIn("default TickGroup = ECapabilityTickGroups::Input;", CHEATS, "before the ActionMovement group reads the charge")
        if (ORIGINAL / "Jump" / "CharacterAirJumpCapability.as").is_file():
            air = (ORIGINAL / "Jump" / "CharacterAirJumpCapability.as").read_text(encoding="utf-8")
            self.assertIn("if (!WasActionStarted(ActionNames::MovementJump) && !JumpBuffer.IsJumpBuffered())", air)
            self.assertIn("AirJumpsComp.ConsumeJump();", body(air, "void TickActive("), "an active air jump eats a charge every tick, hence the block")
            self.assertIn("default TickGroup = ECapabilityTickGroups::ActionMovement;", air)
            self.assertIn("default CapabilityTags.Add(MovementSystemTags::AirJump);", air)

    def test_real_jumps_and_their_impulse_are_counted_and_logged(self):
        track = body(CHEATS, "void TrackJumps(")
        self.assertIn("Player.IsAnyCapabilityActive(UCharacterAirJumpCapability::StaticClass())", track)
        edge = track[track.index("if (bActive && !bAirJumpWasActive)"):]
        self.assertIn("AirJumpsDone += 1;", edge)
        self.assertIn("const float Impulse = VerticalSpeed - PreviousVerticalSpeed;", edge)
        self.assertIn('" extra air jump started by the game\'s air jump capability: jump "', edge)
        self.assertIn("(impulse \" + int(Impulse)", edge)
        self.assertIn("Landed();", track)
        self.assertIn("vertical impulse", body(CHEATS, "void Landed("))
        self.assertIn('"input #"', body(CHEATS, "void Discard("))
        self.assertIn("ItoLog::Warning(", body(CHEATS, "void Discard("), "no per-frame logging")
        self.assertIn("ConsumeRequest(", track)
        self.assertIn('" consumed: the original air jump capability activated"', track)

    def test_special_movement_and_cutscenes_keep_their_rules(self):
        self.assertIn("MoveComp.IsGrounded()", body(CHEATS, "void TickActive("))
        allowed = body(CHEATS, "FString AirChargeBlock(")
        for token in ("bIsControlledByCutscene", "IsPlayerDead(Player)", "GetAttachParentActor() != nullptr", "MoveComp.CanCalculateMovement()",
                      "LedgeGrab.CurrentState != ELedgeGrabStates::None", "WallSlide.IsSliding()", "GroundPound.ActiveState != EGroundPoundState::None",
                      "Swing.IsSwinging()", "Grind.HasActiveGrindSpline()", "Swim.IsSwimmingActive()"):
            self.assertIn(token, allowed)
        for forbidden in ("TeleportActor", "SetActorLocation", "SetCollision", "SetActorEnableCollision", "Gravity", "SaveGame", "Steam"):
            self.assertNotIn(forbidden, CHEATS)


class RemovedOptionTests(unittest.TestCase):
    MOD_TEXT = "\n".join(path.read_text(encoding="utf-8") for path in SCRIPTS.glob("*.as"))

    def test_multi_jump_and_infinite_air_dash_are_gone_everywhere(self):
        for token in ("MultiJump", "Multi Jump", "InfiniteAirDash", "Infinite Air Dash", "GrantAirDash", "ExtraDashes", "AllowedAirJumps",
                      "JumpLimitText"):
            self.assertNotIn(token, self.MOD_TEXT, token)
        for token in ("MULTI_JUMP", "INFINITE_AIR_DASH", "CVar_ItoMultiJump", "CVar_ItoInfiniteAirDash"):
            self.assertNotIn(token, TEMPLATE)
        for token in ("$MultiJump", "$InfiniteAirDash", "--multi-jump", "--infinite-air-dash"):
            self.assertNotIn(token, BUILD)
        settings = PROFILES["defaults"]["settings"]
        self.assertNotIn("multi_jump", settings)
        self.assertNotIn("infinite_air_dash", settings)
        for key in ("multi_jump", "infinite_air_dash"):
            self.assertNotIn(key, prepare_game.RUNTIME_SETTINGS)

    def test_air_dash_multiplier_jump_height_and_speed_stay(self):
        factor = body(CHEATS, "float FactorOf(")
        self.assertIn("ItoConfig::Factor(ItoConfig::AirDash)", factor)
        self.assertIn("ItoConfig::Factor(ItoConfig::JumpHeight)", factor)
        self.assertIn("ItoConfig::Factor(ItoConfig::MoveSpeed)", factor)
        for key in ("InfiniteJump", "JumpHeight", "AirDash", "MoveSpeed", "InfiniteHealth", "DamageMultiplier"):
            self.assertIn(f"Result.Add(ItoConfig::{key});", body(CHEATS, "TArray<FString> Keys("))


# ---------------------------------------------------------------- settings layer mirror

class Layers:
    """Composable settings of one player: the strongest priority wins, the latest set wins within one priority."""

    ORDER = ["Defaults", "Script", "Gameplay", "Override", "Final"]

    def __init__(self, base):
        self.base = base
        self.layers = {}
        self.counter = 0

    def set(self, instigator, value, priority):
        self.counter += 1
        self.layers[instigator] = (self.ORDER.index(priority), self.counter, value)

    def clear(self, instigator):
        self.layers.pop(instigator, None)

    def value(self):
        return max(self.layers.values())[2] if self.layers else self.base


class Cheats:
    """UItoCheatsCapability.NeedsReapply and Reapply for one setting."""

    def __init__(self, layers, stale_clear=False):
        self.layers = layers
        self.seen, self.base, self.written, self.applied = -1.0, 0.0, -1.0, 1.0
        self.layered = False
        self.stale_clear = stale_clear

    def read(self):
        return self.layers.value()

    def tick(self, factor):
        if math.isclose(self.read(), self.seen, abs_tol=0.5) and math.isclose(factor, self.applied):
            return
        visible_before_clear = self.read()
        if self.layered:
            self.layers.clear("cheats")
        self.layered = False
        base = visible_before_clear if self.stale_clear else self.read()
        if math.isclose(base, self.written, abs_tol=0.5):
            base = self.base
        self.base, self.applied, self.written = base, factor, -1.0
        if not math.isclose(factor, 1.0):
            self.written = base * factor
            self.layers.set("cheats", self.written, "Defaults")
            self.layered = True
        self.seen = self.read()

    def deactivate(self):
        if self.layered:
            self.layers.clear("cheats")
        self.layered = False
        self.seen, self.written, self.applied = -1.0, -1.0, 1.0


class MultiplierTests(unittest.TestCase):
    def test_speed_steps_apply_and_disable_restores_the_original(self):
        layers = Layers(400.0)
        cheats = Cheats(layers)
        for factor, expected in ((1.0, 400.0), (1.5, 600.0), (2.0, 800.0), (3.0, 1200.0), (1.0, 400.0)):
            for _ in range(3):
                cheats.tick(factor)
            self.assertEqual(layers.value(), expected)
        cheats.tick(2.0)
        cheats.deactivate()
        self.assertEqual(layers.value(), 400.0)
        self.assertEqual(layers.layers, {}, "nothing of the option is left on the character")

    def test_a_level_layer_is_scaled_or_wins_and_nothing_compounds(self):
        layers = Layers(400.0)
        cheats = Cheats(layers)
        cheats.tick(2.0)
        layers.set("stealth", 300.0, "Script")
        for _ in range(50):
            cheats.tick(2.0)
        self.assertEqual(layers.value(), 300.0, "a stronger layer keeps its own value")
        layers.clear("stealth")
        for _ in range(50):
            cheats.tick(2.0)
        self.assertEqual(layers.value(), 800.0)
        layers.set("mole", 450.0, "Defaults")
        for _ in range(50):
            cheats.tick(2.0)
        self.assertIn(layers.value(), (450.0, 900.0), "the level's own base tuning is either kept or scaled once, never compounded")

    def test_a_clear_not_yet_visible_never_compounds(self):
        layers = Layers(400.0)
        cheats = Cheats(layers, stale_clear=True)
        cheats.tick(2.0)
        for _ in range(20):
            cheats.tick(3.0)
        self.assertEqual(layers.value(), 1200.0)

    def test_character_switch_moves_the_options_to_the_new_human(self):
        may, cody = Layers(400.0), Layers(400.0)
        on_may, on_cody = Cheats(may), Cheats(cody)
        on_may.tick(2.0)
        on_may.deactivate()
        on_cody.tick(2.0)
        self.assertEqual((may.value(), cody.value()), (400.0, 800.0))

    def test_a_level_that_retunes_itself_every_frame_does_not_flood_the_log(self):
        """Log 073: the glide changes the air speed each frame and every rebuilt layer was one more event file."""
        always, limited, game = [], [], {"air": 400.0}
        count = 2
        scope = {
            "SettingCount": count, "LayerLogEvery": 30.0, "bLayered": False, "int": int, "this": None,
            "FMath": SimpleNamespace(IsNearlyEqual=lambda a, b, t=1e-4: abs(a - b) <= t),
            "Bases": [0.0] * count, "Applied": [1.0] * count, "Written": [-1.0] * count, "Seen": [-1.0] * count,
            "Player": SimpleNamespace(ClearSettingsByInstigator=lambda _: written.clear()), "SettingName": lambda i: subset.Text(("walk", "air")[i]),
            "ItoLog": SimpleNamespace(PlayerName=lambda _: subset.Text("Cody"), Info=lambda _, line: always.append(str(line)),
                                      Limited=lambda key, every, _, line: limited.append((str(key), every, str(line))))}
        written = {}
        scope["ReadSetting"] = lambda i: written.get(i, game["air"] if i else 300.0)
        scope["WriteSetting"] = written.__setitem__
        chosen = {"factor": 2.0}
        scope["FactorOf"] = lambda _: chosen["factor"]
        reapply = subset.load(CHEATS, ["Reapply"], subset.Names("", {}), scope)[0]["Reapply"]
        reapply()
        self.assertEqual((len(always), limited), (1, []))
        for frame in range(200):
            game["air"] = 401.0 + frame
            reapply()
        self.assertEqual(written[1], 1200.0, "the layer itself still follows every change, from the level's own value")
        self.assertEqual(len(always), 1)
        self.assertEqual({(key, every) for key, every, _ in limited}, {("cheats:layer:Cody", 30.0)})
        chosen["factor"] = 3.0
        reapply()
        self.assertEqual(len(always), 2, "a factor the player chooses is always logged")

    def test_the_script_matches_the_mirror(self):
        reapply = body(CHEATS, "void Reapply(")
        self.assertIn("Player.ClearSettingsByInstigator(this);", reapply)
        self.assertIn("if (FMath::IsNearlyEqual(Base, Written[Index], 0.5f))\n\t\t\t\tBase = Bases[Index];", reapply)
        self.assertIn("Player.ClearSettingsByInstigator(this);", body(CHEATS, "void OnDeactivated("))
        write = body(CHEATS, "void WriteSetting(")
        self.assertEqual(write.count("EHazeSettingsPriority::Defaults"), 7, "the base tuning layer, under any level's own override")
        factor = body(CHEATS, "float FactorOf(")
        self.assertIn("return FMath::Sqrt(ItoConfig::Factor(ItoConfig::JumpHeight));", factor, "height grows with the square of the impulse")
        for setter in ("UCharacterJumpSettings::SetFloorJumpImpulse", "UCharacterJumpSettings::SetAirJumpImpulse", "UMovementSettings::SetMoveSpeed", "UMovementSettings::SetHorizontalAirSpeed",
                       "USprintSettings::SetMoveSpeed", "UCharacterAirDashSettings::SetStartSpeed", "UCharacterAirDashSettings::SetEndSpeed"):
            self.assertIn(setter, write)

    def test_only_the_solo_human_gets_them(self):
        self.assertIn("if (!ItoSolo::IsHuman(Player) || MoveComp == nullptr)", body(CHEATS, "EHazeNetworkActivation ShouldActivate("))
        self.assertIn("if (!ItoSolo::IsHuman(Player))", body(CHEATS, "EHazeNetworkDeactivation ShouldDeactivate("))
        self.assertIn("+		AddCapability(UItoCheatsCapability::StaticClass());", PLAYER_DIFF)


class JumpCountTests(unittest.TestCase):
    def test_refused_presses_are_not_counted(self):
        air = Air(True)
        presses(air, [(0.05, 0.25)])
        air.special = "sliding on a wall"
        presses(air, [(0.05, 0.25)] * 3)
        air.special = ""
        self.assertEqual(presses(air, [(0.05, 0.25)] * 6), 7)

    def test_landing_resets_the_count(self):
        air = Air(True)
        self.assertEqual(presses(air, [(0.05, 0.25)] * 5), 5)
        air.land()
        self.assertEqual(presses(air, [(0.05, 0.25)] * 3), 3)
        air = Air(False)
        self.assertEqual(presses(air, [(0.05, 0.25)] * 5), 1)
        air.land()
        self.assertEqual(presses(air, [(0.05, 0.25)] * 5), 1, "off: the game's own single air jump after every landing")
        self.assertIn("return (bFloorJumped ? 1 : 0) + AirJumpsDone;", body(CHEATS, "int JumpsDone("))
        landed = body(CHEATS, "void Landed(")
        self.assertIn("AirJumpsDone = 0;", landed)
        self.assertIn("bFloorJumped = false;", landed)
        self.assertIn("if (bGrounded && !bWasGrounded)\n\t\t\tLanded();", body(CHEATS, "void TrackJumps("))


class InfiniteHealthTests(unittest.TestCase):
    PATCH = (ROOT / "mod" / "patches" / "Vino" / "PlayerHealth" / "PlayerHealthComponent.as.diff").read_text(encoding="utf-8")

    def test_damage_runs_its_original_path(self):
        self.assertNotIn("AddPlayerInvulnerability", CHEATS, "invulnerability stopped every damage event and effect")
        self.assertNotIn("CanDie", CHEATS, "death volumes and scripted deaths still apply")
        added = [line[1:] for line in self.PATCH.splitlines() if line.startswith("+") and not line.startswith("+++")]
        removed = [line for line in self.PATCH.splitlines() if line.startswith("-") and not line.startswith("---")]
        self.assertEqual(removed, [], "the patch only adds")
        self.assertIn("\t\tif (ItoKeepsAlive(Amount))", added)
        self.assertIn("\t\t\treturn false;", added)
        self.assertIn("\t\t\tCurrentHealth = FMath::Max(CurrentHealth, FMath::Min(PreviousHealth, ItoKeepAliveFloor));", added)
        self.assertIn("return bItoKeepAlive && ItoSolo::IsHuman(Player);", self.PATCH, "only the solo human, full-bar hits included")
        self.assertNotIn("Amount < 1.f", self.PATCH, "a full-bar combat hit (Moon Baboon rockets, M8F427) is survived too")

    def test_designed_deaths_stay(self):
        """KillPlayer only checks CanDie; the keep-alive never touches it (combat kills are spared at their sites by ItoLethal)."""
        code = "".join(line for line in self.PATCH.splitlines() if line.startswith("+") and not line.lstrip("+\t ").startswith("//"))
        self.assertNotIn("KillPlayer", code)
        self.assertNotIn("CanDie", code)
        original = REAL_GAME / "Nuts" / "Script" / "Vino" / "PlayerHealth" / "PlayerHealthComponent.as"
        if original.is_file():
            text = original.read_text(encoding="utf-8")
            would_die = body(text, "bool WouldDieFromDamage(")
            self.assertIn("CanDie", would_die)
        self.assertIn(" \t\tif (!CanDie())\n \t\t\treturn false;\n+\t\tif (ItoKeepsAlive(Amount))\n+\t\t\treturn false;", self.PATCH, "after the CanDie check")

    def test_health_comes_back_through_the_games_heal(self):
        update = body(CHEATS, "void UpdateHealth(")
        self.assertIn("HealPlayerHealth(Player, Missing);", update)
        self.assertIn("< RestoreDelay", update, "the damage, its effects and the health bar are seen first")
        self.assertIn("IsPlayerDead(Player)", update)
        self.assertIn("HealthComp.GameTimeAtMostRecentDamage != SeenDamageTime", update, "each damage event is logged once")
        self.assertIn("ItoLog::Limited(", update)
        self.assertIn("SetKeepAlive(false);", body(CHEATS, "void OnDeactivated("), "a switched character keeps nothing")
        self.assertIn("HealthComp.bItoKeepAlive = bWanted;", body(CHEATS, "void SetKeepAlive("))


# ---------------------------------------------------------------- registry and settings

def labels(steps, scale, unit, toggle):
    def label(value):
        if toggle:
            return "ON" if value else "OFF"
        whole, part = divmod(value, scale)
        return f"{whole}{unit}" if part == 0 else f"{whole}.{part * 10 // scale}{unit}"
    return [label(v) for v in steps]


class RegistryTests(unittest.TestCase):
    def test_options_have_explicit_values_and_defaults_for_the_menu(self):
        state = body(CONFIG, "UItoConfigState State(")
        for line in ('Toggle("MOVEMENT", InfiniteJump, "Infinite Jump", 0)', 'Choice("MOVEMENT", JumpHeight, "Jump Height", Range(1, 5), 1, "x")',
                     'Choice("MOVEMENT", AirDash, "Air Dash Multiplier", Range(1, 4), 1, "x")',
                     'Choice("MOVEMENT", MoveSpeed, "Movement Speed", Values(100, 150, 200, 300), 100, "x", 100)',
                     'Toggle("PLAYER", InfiniteHealth, "Infinite Health", 0)', 'Toggle("MOVEMENT", DisableMoleDetection, "Disable Mole Detection (Garden)", 0)', 'Config.Options.Add(DamageFactor());'):
            self.assertIn(line, state)
        self.assertNotIn("AutoCompanion", state, "Automatic Companion is part of the solo mode, not an option")
        self.assertNotIn("SmartFollow", state, "Smart Follow is part of the solo mode, not an option")
        self.assertNotIn("DebugHud", state, "the debug HUD stays internal: no menu row, no DEBUG section")
        self.assertNotIn('"DEBUG"', CONFIG)
        self.assertEqual(labels([0, 1], 1, "", True), ["OFF", "ON"])
        self.assertEqual(labels([100, 150, 200, 300], 100, "x", False), ["1x", "1.5x", "2x", "3x"])
        self.assertIn('return Value != 0 ? "ON" : "OFF";', body(CONFIG, "FString ValueLabel("))
        self.assertNotIn("CompanionNear", CONFIG, "the away distance is no setting")
        reset = body(CONFIG, "void ResetToDefaults(")
        self.assertIn("SetValue(Option.Key, Option.Default, Source);", reset)

    def test_values_are_clamped_to_steps_and_changes_are_logged(self):
        self.assertIn("if (FMath::Abs(Step - Raw) < FMath::Abs(Best - Raw))", body(CONFIG, "int Get("))
        set_value = body(CONFIG, "void SetValue(")
        self.assertIn("!Option.Steps.Contains(Value)", set_value)
        self.assertIn("Console::SetConsoleVariableInt(Option.Variable, Value);", set_value)
        self.assertIn('ItoLog::Info("Config"', set_value)

    def test_defaults_are_off_or_1x(self):
        new = PROFILES["defaults"]["settings"]
        self.assertEqual((new["damage_multiplier"], new["infinite_health"], new["debug_hud"]), (1, 0, 1))
        self.assertNotIn("auto_companion", new)
        self.assertNotIn("smart_follow", new)
        settings = PROFILES["defaults"]["settings"]
        self.assertEqual((settings["infinite_jump"], settings["jump_height"], settings["air_dash"], settings["move_speed"]), (0, 1, 1, 100))

    def test_settings_reach_the_console_variables(self):
        text = prepare_game.render_config(dict(PROFILES["defaults"]["settings"], infinite_jump=1, jump_height=3, move_speed=150), "test")
        for line in ('CVar_ItoInfiniteJump("ItTakesOne.InfiniteJump", 1,', 'CVar_ItoJumpHeight("ItTakesOne.JumpHeight", 3,',
                     'CVar_ItoMoveSpeed("ItTakesOne.MoveSpeed", 150,', 'CVar_ItoAirDash("ItTakesOne.AirDash", 1,',
                     'CVar_ItoDisableMoleDetection("ItTakesOne.DisableMoleDetection", 0,'):
            self.assertIn(line, text)
        self.assertNotIn("CompanionNear", text)
        older = {k: v for k, v in PROFILES["defaults"]["settings"].items() if k not in prepare_game.RUNTIME_SETTINGS}
        self.assertNotIn("{{", prepare_game.render_config(older, "test"), "a marker written before these settings still renders")

    def test_command_line_and_build_parameters(self):
        args = argparse.Namespace(solo=None, scope=None, character=None, follow=None, cutscene_skip=None, verbose=None,
                                  infinite_jump=1, jump_height=5, air_dash=4, move_speed=300, damage_multiplier=20,
                                  infinite_health=1, debug_hud=1)
        settings = prepare_game.settings_from(args)
        self.assertEqual((settings["infinite_jump"], settings["jump_height"], settings["air_dash"], settings["move_speed"]),
                         (1, 5, 4, 300))
        self.assertNotIn("companion_near", settings)
        self.assertEqual((settings["damage_multiplier"], settings["infinite_health"]), (20, 1))
        self.assertEqual(settings["debug_hud"], 1, "the debug HUD stays available to builds for diagnosis")
        for param, flag in (("DamageMultiplier", "--damage-multiplier"), ("InfiniteHealth", "--infinite-health"),
                            ("DebugHud", "--debug-hud"), ("InfiniteJump", "--infinite-jump"), ("JumpHeight", "--jump-height"),
                            ("AirDash", "--air-dash"), ("MoveSpeed", "--move-speed")):
            self.assertIn(f"${param} = -1", BUILD)
            self.assertIn(f"@('{flag}', \"${param}\")", BUILD)
        self.assertIn("[ValidateSet(100, 150, 200, 300)][int]$MoveSpeed = -1", BUILD)
        self.assertIn("[ValidateSet(1, 2, 3, 5, 10, 20, 50, 100)][int]$DamageMultiplier = -1", BUILD)
        text = prepare_game.render_config(dict(PROFILES["defaults"]["settings"], damage_multiplier=50), "test")
        self.assertIn('CVar_ItoDamageMultiplier("ItTakesOne.DamageMultiplier", 50,', text)
        self.assertIn('CVar_ItoDebugHud("ItTakesOne.DebugHud", 1,', prepare_game.render_config(dict(PROFILES["defaults"]["settings"]), "test"))
        self.assertIn('CVar_ItoDebugHud("ItTakesOne.DebugHud", 0,', prepare_game.render_config(dict(PROFILES["defaults"]["settings"], debug_hud=0), "test"))


class ToggleKeyTests(unittest.TestCase):
    def test_infinite_jump_has_no_hotkey_and_stays_in_the_menu(self):
        self.assertNotIn("ItoInfiniteJumpKey", INPUT_INI)
        self.assertNotIn("Key=F8", INPUT_INI)
        self.assertNotIn("ButtonInfiniteJump", CONTROL)
        self.assertNotIn("ItoConfig::InfiniteJump", CONTROL, "no toggle outside the F10 menu")
        self.assertIn('Toggle("MOVEMENT", InfiniteJump, "Infinite Jump", 0)', CONFIG)
        self.assertNotIn("GetPlayerController", CHEATS + CONFIG, "no raw controller polling")

    def test_f10_is_free_in_the_game(self):
        if not (REAL_GAME / "Nuts" / "Content" / "Paks" / "pakchunk0-WindowsNoEditor.pak").is_file():
            self.skipTest("game not installed")
        from test_control import game_input_ini
        game = game_input_ini()
        self.assertNotIn("F10", game)


if __name__ == "__main__":
    unittest.main()
