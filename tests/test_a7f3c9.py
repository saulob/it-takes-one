"""A7F3C9: castle co-op recovery. Minigame lifecycle without softlock (ITO-4NUVXL), the companion on the second wrecking ball
handle (ITO-UNJTSC), Dungeon Crawler cheats (ITO-HEW3WN), the crusher pressure plate pair, the giant doll chase (close follow,
door assist, contextual Infinite Health, original deaths) and the stale recovery reason. Static checks of the shipped scripts and
patches, plus the pure rules run as AngelScript (as_subset). Runtime is tested manually.
"""
import math
import unittest

import as_subset as subset
from helpers import ROOT

import prepare_game  # noqa: E402
import script_lint  # noqa: E402
from test_k8f392 import added, diff_of, patched
from test_spaced_out_sidescroller import body, source

DIC = "Vino/Interactions/DoubleInteractComponent.as"
DIA = "Vino/Interactions/DoubleInteractionActor.as"
MINIGAME = "Vino/MinigameScore/MinigameComp.as"
PLATE = "Vino/PressurePlate/PressurePlate.as"
COURTYARD = "Cake/LevelSpecific/PlayRoom/Castle/Courtyard/"
BALL = COURTYARD + "CourtyardCraneWreckingBall.as"
RADIAL = COURTYARD + "CourtyardCraneRadialTranslationCapability.as"
DOORWARDS = COURTYARD + "CourtyardCraneDoorwardsMovementCapability.as"
CASTLE = "Cake/LevelSpecific/PlayRoom/Castle/"
ABILITIES = {
    CASTLE + "CastlePlayer/Abilities/Brute/CastleBruteDashAbility.as": "Dash",
    CASTLE + "CastlePlayer/Abilities/Brute/CastleBruteIgniteAbility.as": "Ignite",
    CASTLE + "CastlePlayer/Abilities/Mage/CastleMageBlinkAbility.as": "Blink",
    CASTLE + "CastlePlayer/Abilities/Mage/CastleMageFrozenOrbAbility.as": "Frozen Orb",
    CASTLE + "CastlePlayer/Abilities/Mage/CastleOrbBlinkAbility.as": "Orb Blink",
}
CASTLE_COMPONENT = CASTLE + "CastlePlayer/CastleComponent.as"
KILL = CASTLE + "Dungeon/Crusher/CastleCrusherProximityKillCapability.as"
CRUSH = CASTLE + "Dungeon/Crusher/CastleCrusherCrushPlayersCapability.as"
ENEMY = CASTLE + "CastleEnemy/CastleEnemy.as"
PATCHES = (DIC, DIA, MINIGAME, PLATE, BALL, RADIAL, DOORWARDS, CASTLE_COMPONENT, KILL, CRUSH, ENEMY, *ABILITIES)

MINIGAMES = source("ItoMinigames.as")
CHEATS = source("ItoCastleCheats.as")
CHASE = source("ItoCastleChase.as")
DOORS = source("ItoCastleDoors.as")
COMPANION = source("ItoCompanionCapability.as")
AUTHORITY = source("ItoAuthority.as")
CONFIG = source("ItoConfig.as")
CHEATS_CAP = source("ItoCheatsCapability.as")
REPORT = source("ItoReport.as")
TEMPLATE = (ROOT / "mod" / "templates" / "ItoBuildConfig.as.in").read_text(encoding="utf-8")
MANIFEST = (ROOT / "mod" / "manifest.json").read_text(encoding="utf-8")


class PatchTests(unittest.TestCase):
    def test_every_patch_is_listed_and_applies(self):
        for rel in PATCHES:
            self.assertIn('"patches/' + rel + '.diff"', MANIFEST, rel)
            self.assertTrue(patched(rel), rel)

    def test_new_modules_are_known_to_the_linter(self):
        for name in ("ItoMinigames", "ItoCastleCheats", "ItoCastleChase", "ItoCastleDoors"):
            self.assertEqual(script_lint.NAMESPACE_MODULES[name + "::"], "ItTakesOne." + name)
        for rel in PATCHES:
            self.assertEqual(script_lint.gate_problems(rel, diff_of(rel)), [], rel)

    def test_fire_platforms_are_left_alone(self):
        for text in (MINIGAMES, CHEATS, CHASE, DOORS):
            self.assertNotIn("FirePlatform", text)
        for rel in PATCHES:
            self.assertNotIn("FirePlatform", added(rel), rel)


class MinigameTests(unittest.TestCase):
    def test_the_component_leaves_a_minigame_start_to_its_owner(self):
        mirror = body(added(DIC), "void ItoMirrorStart(")
        self.assertIn("ItoMinigames::MinigameAt(GetOwner(), Player) != nullptr", mirror)
        self.assertLess(mirror.index("ItoMinigames::MinigameAt"), mirror.index("ItoMinigameOrActivity()"))
        self.assertLess(mirror.index("ItoMinigames::MinigameAt"), mirror.index("StartInteracting(Companion);"))

    def test_the_human_start_seats_the_companion_on_the_second_seat(self):
        text = patched(DIA)
        used = body(text, "private void ItoTakeOtherSide(")
        self.assertIn("ItoMinigames::MinigameAt(this, Player)", used)
        self.assertIn("ItoJoinMinigame(UsedInteraction, Player, Minigame);", used)
        self.assertNotIn("left unchanged", used)
        entered = body(text, "private void ItoAfterInteractionUsed(")
        self.assertLess(entered.index("ItoSolo::IsHuman(Player)"), entered.index("ItoTakeOtherSide("), "only the human starts it")
        join = body(text, "private void ItoJoinMinigame(")
        self.assertIn('ItoJoinCompanion(UsedInteraction, Companion, "takes the second minigame seat");', join)
        self.assertNotIn("minigames are not bypassed", text)
        self.assertNotIn("import Vino.MinigameScore.MinigameComp;", text)

    def test_a_pair_locked_without_the_companion_never_waits_forever(self):
        text = patched(DIA)
        watchdog = body(text, "private void ItoTickCompanionWatchdog(")
        self.assertIn("ActiveInteractions[Companion] == nullptr && ActiveInteractions[Companion.OtherPlayer] != nullptr", watchdog)
        orphan = body(text, "private void ItoTickOrphanedPair(")
        self.assertIn("ItoJoinCompanion(ActiveInteractions[Human], Companion,", orphan)
        self.assertIn("bWaitingForComplete = false;", orphan)
        self.assertIn("CancelInteraction(Human);", orphan)

    def test_the_minigame_lifecycle(self):
        text = patched(MINIGAME)
        self.assertIn("ItoMinigames::RegisterAreas(this, EnterMinigameAreaVolumes);", body(text, "void BeginPlay("))
        self.assertIn("ItoMinigames::BeginSession(this);", body(text, "void ActivateTutorial("))
        ready = body(text, "void PlayerCheckTutorialReady(")
        self.assertTrue(ready.lstrip("{ \t\n").startswith("ItoReadyCompanionWith(Player);"))
        companion = body(text, "private void ItoReadyCompanionWith(")
        self.assertIn("!ItoSolo::IsHuman(Player)", companion)
        self.assertIn("PlayerCheckTutorialReady(Player.OtherPlayer);", companion)
        for signature, why in (("void NetPlayerCancelled(", "canceled the tutorial"), ("void WinnerEventCall(", "result screen finished"),
                               ("void NetPlayerLeftMinigame(", "player left the minigame area"), ("void EndPlay(", "minigame unloaded")):
            self.assertIn("ItoMinigames::EndSession(this", body(text, signature), signature)
            self.assertIn(why, body(text, signature))
        self.assertNotIn("Cancel", body(text, "private void ItoReadyCompanionWith("), "the human's cancel stays the human's")

    def test_the_companion_waits_during_a_minigame_and_stale_sessions_end(self):
        tick = body(COMPANION, "void TickActive(")
        self.assertIn("if (ItoMinigames::HoldsCompanion())", tick)
        self.assertLess(tick.index("ItoMinigames::HoldsCompanion()"), tick.index("ItoContext::RidingPlatform()"))
        holds = body(MINIGAMES, "bool HoldsCompanion(")
        self.assertIn("StaleSession", holds)
        self.assertIn("EndSession(Registry.Active", holds)
        self.assertIn("!ItoSolo::IsSessionActive()", body(MINIGAMES, "void BeginSession("))


class WreckingBallTests(unittest.TestCase):
    def test_the_companion_takes_the_free_handle_through_the_same_activation(self):
        text = patched(BALL)
        self.assertIn('System::SetTimer(this, n"ItoWatchRiders", ItoWatchInterval, true);', body(text, "void BeginPlay("))
        watch = body(text, "void ItoWatchRiders(")
        self.assertIn("OnLeftInteracted(FreeSide, Companion);", watch)
        self.assertIn("OnRightInteracted(FreeSide, Companion);", watch)
        self.assertIn("ItoCoop::EnterSeat(Companion, this,", watch)
        self.assertIn('ItoCoop::CompanionPartFor(this, Human, "WreckingBall"', body(text, "FString ItoSeatRefusal("))

    def test_the_companion_lets_go_when_the_human_does(self):
        text = patched(BALL)
        self.assertIn("ItoAfterBallDeactivated();", body(text, "void BallDeactivated("))
        release = body(text, "void ItoLetCompanionGo(")
        self.assertIn("Companion.BlockCapabilities(CapabilityTags::GameplayAction, this);", release)
        finish = body(text, "void ItoFinishCompanionRelease(")
        self.assertIn("Companion.UnblockCapabilities(CapabilityTags::GameplayAction, this);", finish)
        self.assertIn("ItoCoop::LeaveSeat(Companion, this);", finish)
        self.assertIn("JumpTo::ActivateJumpTo(Companion, JumpToData);", finish)

    def test_the_human_leads_the_swing_with_the_companion_on_the_other_handle(self):
        for rel in (RADIAL, DOORWARDS):
            rule = body(patched(rel), "AHazePlayerCharacter ItoHumanRidingAlone(")
            self.assertIn("WreckingBall.LeftPlayer == Human || WreckingBall.RightPlayer == Human", rule, rel)
            self.assertIn('ItoCoop::HumanOf(WreckingBall, "WreckingBall")', rule, rel)


class CheatTests(unittest.TestCase):
    def test_options_are_off_at_start_and_logged(self):
        for key, label in (("NoSpellCooldown", "No Spell Cooldown (Dungeon Crawler)"), ("FastUltimateRecharge", "Fast Ultimate Recharge (Dungeon Crawler)")):
            self.assertIn(f'Config.Options.Add(Toggle("PLAYER", {key}, "{label}", 0));', CONFIG)
            self.assertIn(f"return CVar_Ito{key}.GetInt();", body(CONFIG, "int RawValue("))
            line = next(l for l in TEMPLATE.splitlines() if f"CVar_Ito{key}(" in l)
            self.assertIn(f'("ItTakesOne.{key}", 0,', line)
            self.assertIn("(always off at start)", line)
            self.assertIn(f"Result.Add(ItoConfig::{key});", body(CHEATS_CAP, "TArray<FString> Keys("))
            self.assertNotIn(key.lower(), "".join(prepare_game.RUNTIME_SETTINGS))

    def test_only_the_solo_human_gets_them(self):
        rules, _ = subset.load(CHEATS, ["Applies"])
        self.assertTrue(rules["Applies"](True, True, True))
        for args in ((False, True, True), (True, False, True), (True, True, False)):
            self.assertFalse(rules["Applies"](*args), args)
        self.assertIn("ItoSolo::IsHuman(Player)", body(CHEATS, "bool NoCooldown("))
        self.assertIn("ItoSolo::IsHuman(Player)", body(CHEATS, "bool FastUltimate("))

    def test_every_cooldown_is_cleared_after_the_original_countdown(self):
        for rel, name in ABILITIES.items():
            pre = body(patched(rel), "void PreTick(")
            gate = f'if (CooldownCurrent > 0.f && ItoCastleCheats::NoCooldown(OwningPlayer, "{name}"))'
            self.assertIn(gate, pre, rel)
            self.assertLess(pre.index("CooldownCurrent -= DeltaTime;"), pre.index(gate), rel)
            if "SlotWidget.CooldownCurrent" in pre:
                self.assertLess(pre.index(gate), pre.index("SlotWidget.CooldownCurrent"), "the widget shows the cleared value")

    def test_the_ultimate_refills_through_the_synced_charge(self):
        text = patched(CASTLE_COMPONENT)
        tick = body(text, "void Tick(")
        self.assertLess(tick.index("DecayUltimateCharge(DeltaTime);"), tick.index("ItoFastUltimateRecharge(DeltaTime);"))
        refill = body(text, "void ItoFastUltimateRecharge(")
        self.assertIn("!HasControl() || !ItoCastleCheats::FastUltimate(OwningPlayer)", refill)
        self.assertIn("bUsingUltimate", refill)
        self.assertIn("AddUltimateCharge(Refill);", refill, "the original path syncs the HUD bar")
        rule = body(CHEATS, "int UltimateRefill(")
        self.assertIn("if (bUsingUltimate || Charge >= Max || DeltaTime <= 0.f)", rule)

        def refill_step(charge, top, decay, dt, using):
            if using or charge >= top or dt <= 0:
                return 0
            return min(math.ceil(top - charge), math.ceil((top / 1.0 + max(decay, 0.0)) * dt))

        charge, elapsed = 0.0, 0.0
        while charge < 1000.0:
            charge = min(1000.0, max(0.0, charge - 5.0 / 60) + refill_step(charge, 1000.0, 5.0, 1 / 60, False))
            elapsed += 1 / 60
        self.assertLess(elapsed, 1.1, "about one second from empty")
        self.assertEqual(refill_step(500.0, 1000.0, 0.0, 1 / 60, True), 0, "nothing while the ultimate is spent")


class PressurePlateTests(unittest.TestCase):
    def test_the_crusher_pair_only(self):
        text = patched(PLATE)
        name = body(text, "FString ItoPairedPlateName(")
        self.assertIn('"/Castle_Dungeon_Crusher_BP."', name)
        self.assertIn('"BP_PressurePlate4"', name)
        self.assertIn('"BP_PressurePlate5"', name)
        self.assertIn('System::SetTimer(this, n"ItoTickPairedPlate", ItoPairTick, true);', body(text, "void ItoFindSoloRole("))
        self.assertIn("ItoHasLatchAnchor()", body(text, "bool ItoLatchForHuman("), "the latch keeps its power-core and pipe plates")

    def test_the_companion_holds_the_paired_plate_until_both_are_pressed(self):
        text = patched(PLATE)
        tick = body(text, "void ItoTickPairedPlate(")
        self.assertIn("if (bSticky && Partner.bSticky)", tick)
        self.assertIn("!ActorsOnPlate.Contains(Human)", tick)
        self.assertIn('ItoCoopTask::Post(Partner, "PairedPressurePlate"', tick)
        self.assertIn("Partner.ItoHoldForCompanion(Companion, true)", tick)
        finish = body(text, "void ItoFinishPair(")
        self.assertIn("Partner.ItoHoldForCompanion(Companion, false);", finish)
        self.assertIn("ItoCoopTask::Confirm(Partner, Result);", finish)


class ChaseTests(unittest.TestCase):
    def test_the_kill_box_asks_before_each_kill(self):
        tick = body(patched(KILL), "void TickActive(")
        self.assertIn("ItoCastleChase::NoteCrusher(Crusher, EndLocation, Crusher.ActorForwardVector);", tick)
        self.assertIn("if (!ItoCastleChase::ReplacesKill(Player, Crusher))\n\t\t\t\tKillPlayer(Player);", tick.replace("\r\n", "\n"))

    def test_infinite_health_rescues_both_and_off_keeps_original_deaths(self):
        replaces = body(CHASE, "bool ReplacesKill(")
        self.assertIn("!ItoSolo::IsSessionActive()", replaces)
        self.assertLess(replaces.index("ItoConfig::IsOn(ItoConfig::InfiniteHealth)"), replaces.index("ItoCoop::TakeOriginalDeath("))
        self.assertIn("Rescue(Player, State);", replaces)
        self.assertIn("if (!ItoSolo::IsCompanion(Player))", replaces)
        rescue = body(CHASE, "void Rescue(")
        self.assertIn("ItoRecall::ValidateSpot(Player, Up, Anchor,", rescue)
        self.assertIn(', "", true, Spot, Why)', rescue, "the barrier check refuses a spot behind a closed door")
        self.assertIn("RescueInterval", rescue)
        self.assertNotIn("ItoLethal", CHASE, "global instant deaths keep their rules")

    def test_the_final_crush_stays_a_designed_failure_for_both(self):
        deactivated = body(patched(CRUSH), "void OnDeactivated(")
        self.assertIn("if (!ItoCoop::TakeOriginalDeath(Player, Crusher, \"the giant doll's final crush\"))\n\t\t\t\tKillPlayer(Player);",
                      deactivated.replace("\r\n", "\n"))

    def test_close_follow_and_danger_regroup(self):
        self.assertIn("if (ItoCastleChase::IsActive() || ItoMoleChase::IsRunning())\n\t\t\treturn ChaseNear;", body(COMPANION, "float NearDistance(").replace("\r\n", "\n"))
        self.assertIn("Distance > SprintDistance || ItoCastleChase::IsActive()", body(COMPANION, "void FollowHuman("))
        self.assertIn("!ItoCastleChase::CompanionInDanger(Player)", body(COMPANION, "bool EscapeChase("))
        danger = body(CHASE, "bool CompanionInDanger(")
        self.assertIn("Lead(Companion.ActorLocation) < DangerMargin && Lead(Companion.OtherPlayer.ActorLocation) > DangerMargin", danger)

    def test_door_assist_until_the_door_reports_its_death(self):
        text = patched(ENEMY)
        self.assertIn("ItoCastleDoors::NoteHit(this, Event.DamageSource);", body(text, "bool TakeDamage("))
        self.assertIn("ItoCastleDoors::NoteKilled(this);", body(text, "void KillInternal("))
        self.assertIn("!ItoSolo::IsHuman(Cast<AHazePlayerCharacter>(Source))", body(DOORS, "void NoteHit("))
        self.assertIn("State.bDestroyed", body(DOORS, "AActor Target("))
        assist = body(COMPANION, "bool AssistDoor(")
        self.assertIn("ItoCastleDoors::Target()", assist)
        self.assertIn("AttackInReach(Door, DoorReach,", assist)
        press = body(COMPANION, "bool AttackInReach(")
        self.assertIn("ActionNames::CastleAbilityPrimary, EHazeActionState::Active);", press)
        self.assertIn("ActionNames::CastleAbilityPrimary, EHazeActionState::Inactive);", body(COMPANION, "void ReleaseDoorAttack("))
        self.assertEqual(assist.count("ReleaseDoorAttack();") + press.count("ReleaseDoorAttack();"), 2, "released when the assist ends or the companion walks")
        self.assertIn("Time::GetGameTimeSeconds() - DoorPressedAt > DoorPressTime", body(COMPANION, "void TickActive("), "a press never sticks")
        self.assertIn("ReleaseDoorAttack();", body(COMPANION, "void OnDeactivated("))
        tick = body(COMPANION, "void TickActive(")
        self.assertLess(tick.index("Recover(Human, Invalid);"), tick.index("AssistDoor(Human, DeltaTime)"), "survival first")


class DiagnosticsTests(unittest.TestCase):
    def test_an_old_recovery_reason_reads_as_past(self):
        describe = body(AUTHORITY, "void Describe(TArray<FString>& OutLines)")
        self.assertIn("Decision.Mode == EItoCompanionMode::Recovery || RecoveryAge < 10.f", describe)
        self.assertIn('"Last Recovery: "', describe)
        self.assertNotIn("State.RecoveryReason = Text;", AUTHORITY)
        self.assertIn("State.RecoveryAt = Time::GetGameTimeSeconds();", body(AUTHORITY, "void SetRecovery("))

    def test_reports_carry_the_new_state(self):
        for field in ('"minigame", ItoMinigames::Describe()', '"castle_chase", ItoCastleChase::Describe()', '"castle_door", ItoCastleDoors::Describe()', '"castle_cheats"'):
            self.assertIn(field, REPORT)


if __name__ == "__main__":
    unittest.main()
