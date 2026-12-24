"""The Attic (Music) solo adapters: power switch handles, cross-ability mirror (cymbal <-> Powerful Song), companion Song of
Life, microphone chase doors, smooch hold, cymbal shield cover, murder microphone core, light room panels, cassette
hatches and the bass-drop meter. Python mirrors reproduce the original two-player rules with the solo change; patch pins
check the gates, the original paths and extension-only diffs. Engine behavior is tested manually.
"""
import unittest

from helpers import ROOT, patcher

PATCHES = ROOT / "mod" / "patches"
M = "Cake/LevelSpecific/Music/"
SWITCH = M + "LevelMechanics/Backstage/BackstagePowerSwitch.as"
THROW = M + "Cymbal/CymbalPlayerThrowCapability.as"
SHOUT = M + "Singing/PowerfulSong/PowerfulSongPlayerShootCapability.as"
SONG = M + "Singing/SongOfLife/SongOfLifeCapability.as"
CHASE = M + "LevelMechanics/Backstage/SilentRoom/MicrophoneChase/MicrophoneChaseManager.as"
SMOOCH = M + "Smooch/SmoochHoldCapability.as"
LOUD = M + "LevelMechanics/LoudSpeaker.as"
PUSH = M + "LevelMechanics/SpeakerPush.as"
STUDIO = M + "LevelMechanics/Backstage/StudioAPuzzle/StudioAPushingSpeaker.as"
SNAKE = M + "LevelMechanics/Backstage/SilentRoom/Capabilities/MurderMicrophone.as"
LIGHT = M + "LevelMechanics/Backstage/LightRoom/LightRoomSpotlight.as"
CASSETTE = M + "LevelMechanics/Backstage/LaunchingCassettePlayer.as"
METER = M + "NightClub/BassDropOMeter.as"
ALL = (SWITCH, THROW, SHOUT, SONG, CHASE, SMOOCH, LOUD, PUSH, STUDIO, SNAKE, LIGHT, CASSETTE, METER)
FAMILIES = {
    SWITCH: ('"BackstagePowerSwitch"',), THROW: ('"PowerfulSongMirror"',), SHOUT: ('"CymbalMirror"',),
    SONG: ('"SongOfLife"',), CHASE: ('"MicrophoneChaseDoors"',), SMOOCH: ('"SmoochHold"',),
    LOUD: ('"CymbalShieldCover"',), PUSH: ('"CymbalShieldCover"',), STUDIO: ('"CymbalShieldCover"',),
    SNAKE: ('"MurderMicrophoneCore"',), LIGHT: ('"LightRoomPanels"',), CASSETTE: ('"CassetteHatches"',),
    METER: ('"BassDropMeter"',),
}
GATES = ("ItoCoop::CompanionFor", "ItoCoop::CompanionPartFor", "ItoCoop::HumanCountsForBoth", "ItoCoop::HumanOf", "ItoSolo::IsHuman",
         "ItoSolo::IsCompanion", "ItoSolo::IsSessionActive")


def diff_of(rel):
    return (PATCHES / (rel + ".diff")).read_text(encoding="utf-8")


def added(rel):
    return "\n".join(line for hunk in patcher.parse(diff_of(rel)) for line in hunk.added)


def removed(rel):
    return [line for hunk in patcher.parse(diff_of(rel)) for line in hunk.removed]


def hunk_text(rel):
    return "\n".join(line[1:] for line in diff_of(rel).splitlines() if line[:1] in (" ", "+") and not line.startswith("+++"))


def body(text, signature):
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


class PatchHygieneTests(unittest.TestCase):
    def test_every_patch_is_extension_only_gated_and_registers_its_family(self):
        for rel in ALL:
            code = added(rel)
            self.assertEqual(patcher.is_extension_only(diff_of(rel)), [], rel)
            self.assertTrue(any(gate in code for gate in GATES), rel)
            self.assertIn("import ItTakesOne.ItoCoop;", code, rel)
            for family in FAMILIES[rel]:
                self.assertIn(family, code, rel)

    def test_no_completion_shortcut_health_write_or_debug_kill(self):
        forbidden = ("SwitchActivated()", "SwitchActivatedEvent.Broadcast", "OnDoorsClosedInTime.Broadcast", "NetSafeFromMicrophoneMonster",
                     "bDoorsClosedInTime = true", "bHasFinished = true", "DebugDestroyMurderMicrophone", "Internal_DestroyMurderMicrophone",
                     "NetLaunchPlayers", "ActivationPointActivated.Broadcast", "SetToComplete", "Health", "KillPlayer", "Dev_")
        for rel in ALL:
            code = added(rel)
            for name in forbidden:
                self.assertNotIn(name, code, f"{rel}: {name}")


class PowerSwitch:
    """Mirror of ABackstagePowerSwitch + UDoubleInteractComponent in local play, with the generic mirror and the switch patch."""

    def __init__(self, solo, generic_mirror=True):
        self.solo, self.generic = solo, generic_mirror
        self.on_handle, self.state, self.activated, self.ensures = [], {"May": False, "Cody": False}, 0, 0

    def other(self, player):
        return "Cody" if player == "May" else "May"

    def start(self, player, human):
        self.state[player] = True
        if self.state[self.other(player)]:
            self.state = {"May": False, "Cody": False}
            self.both_players_switch()
        if self.generic and self.solo and player == human and not self.state[self.other(player)]:
            self.state[self.other(player)] = True

    def both_players_switch(self):
        if len(self.on_handle) == 2:
            self.activated += 1
        else:
            self.ensures += 1

    def interact(self, player, human="May"):
        if player in self.on_handle:
            return
        self.on_handle.append(player)
        companion = None
        if self.solo and player == human and self.other(player) not in self.on_handle and not self.state[self.other(player)]:
            companion = self.other(player)
            self.interact(companion, human)
        self.start(player, human)
        if companion and not self.state[player] and self.state[companion]:
            self.state[companion] = False


class PowerSwitchTests(unittest.TestCase):
    def test_one_human_press_activates_through_both_handles(self):
        for generic in (True, False):
            model = PowerSwitch(solo=True, generic_mirror=generic)
            model.interact("May")
            self.assertEqual((model.activated, model.ensures), (1, 0))
            self.assertEqual(sorted(model.on_handle), ["Cody", "May"])
            self.assertEqual(model.state, {"May": False, "Cody": False})

    def test_the_generic_mirror_alone_fails_and_coop_still_needs_two(self):
        generic_only = PowerSwitch(solo=True)
        generic_only.on_handle.append("May")
        generic_only.start("May", "May")
        self.assertEqual(generic_only.activated, 0)
        coop = PowerSwitch(solo=False)
        coop.interact("May")
        self.assertEqual(coop.activated, 0)
        coop.interact("Cody")
        self.assertEqual(coop.activated, 1)

    def test_patch_takes_the_free_handle_before_the_human_starts(self):
        text = hunk_text(SWITCH)
        for _ in range(2):
            self.assertIn("AHazePlayerCharacter ItoCompanion = ItoTakeOtherHandle(Comp, Player);\n\t\t\tDoubleInteract.StartInteracting(Player);", text)
        self.assertEqual(text.count("ItoClearCompanionRestart(Player, ItoCompanion);"), 2)
        take = body(text, "AHazePlayerCharacter ItoTakeOtherHandle(")
        self.assertIn('ItoCoop::CompanionPartFor(this, Player, "BackstagePowerSwitch"', take)
        self.assertIn("HumanComp == InteractionComp01 ? InteractionComp02 : InteractionComp01", take)
        self.assertIn("SwitchInteractedWith(OtherComp, Companion);", take)
        self.assertIn('ItoCoop::EnterSeat(Companion, this, "power switch handle", true);', take)
        clear = body(text, "void ItoClearCompanionRestart(")
        self.assertIn("DoubleInteract.CanPlayerCancel(Companion)", clear)
        self.assertEqual(removed(SWITCH), [])


def song_score(distance, dot, singing_range=2000.0, cone=0.94):
    """Mirror of the song-target choice: original view score, limited to the singing range and an aim cone."""
    if distance > singing_range or dot < cone:
        return None
    return (max(1.0 - distance / singing_range, 0.0) * 0.8 + dot) * 0.5


class CrossAbilityMirrorTests(unittest.TestCase):
    def test_target_choice_is_aimed_not_area_wide(self):
        self.assertIsNone(song_score(500.0, 0.5))
        self.assertIsNone(song_score(2500.0, 1.0))
        aimed, side = song_score(1500.0, 1.0), song_score(300.0, 0.95)
        self.assertIsNotNone(aimed)
        self.assertIsNotNone(side)

    def test_throw_patch_sings_with_may_as_instigator(self):
        text = hunk_text(THROW)
        self.assertIn("if (ItoSolo::IsHuman(Player))\n\t\t\tItoMirrorPowerfulSong();\n\t\tPlayer.PlayForceFeedback(", text)
        mirror = body(text, "void ItoMirrorPowerfulSong(")
        self.assertIn('ItoCoop::CompanionPartFor(Target.Owner, Player, "PowerfulSongMirror"', mirror)
        self.assertIn("Info.Instigator = May;", mirror)
        self.assertIn("Target.PowerfulSongImpact(Info);", mirror)
        self.assertIn("CymbalTarget != nullptr && ItoAimDot(CymbalTarget.WorldLocation) >= ItoAimDot(Target.WorldLocation)", mirror)
        choose = body(text, "USongReactionComponent ItoAimedSongTarget(")
        for pin in ("USongReactionContainerComponent::Get(May)", "Reaction.IsPowerfulSongEnabled()", "Reaction.bCanBeTargeted",
                    "Settings.SingingRange", "Dot < ItoAimCone", "ItoCymbalReaches(Reaction.Owner)", "System::LineTraceSingle("):
            self.assertIn(pin, choose)
        self.assertIn("Impact.bCymbalImpactEnabled", body(text, "bool ItoCymbalReaches("))
        self.assertEqual(removed(THROW), [])

    def test_shout_patch_throws_an_auto_aimed_cymbal(self):
        text = hunk_text(SHOUT)
        self.assertIn("UHazeActivationPoint BestPoint = Player.GetTargetPoint(USongReactionComponent::StaticClass());\n"
                      "\t\tif (ItoSolo::IsHuman(Player))\n\t\t\tItoMirrorCymbal(BestPoint);", text)
        mirror = body(text, "void ItoMirrorCymbal(")
        for pin in ('ItoCoop::CompanionPartFor(Target.Owner, Player, "CymbalMirror"', "HitInfo.Owner = CymbalComp.CymbalActor;",
                    "HitInfo.Instigator = Cody;", "HitInfo.HitComponent = Hit.Component;", "HitInfo.bAutoAimHit = true;",
                    "Target.CymbalHit(HitInfo);", "CymbalSettings.MovementDistanceMaximum",
                    "SongPoint != nullptr && ItoAimDot(SongPoint.WorldLocation) >= ItoAimDot(CymbalPoint)", "ItoSongReaches(Target.Owner)"):
            self.assertIn(pin, mirror)
        self.assertNotIn("CymbalRemoved", added(SHOUT))
        target = body(text, "UCymbalImpactComponent ItoCymbalTargetOn(")
        self.assertIn("!Impact.bCymbalImpactEnabled || !Impact.bCanBeTargeted", target)
        self.assertEqual(removed(SHOUT), [])


class CompanionSongTests(unittest.TestCase):
    def test_companion_holds_the_original_action_and_never_depletes_while_needed(self):
        text = hunk_text(SONG)
        self.assertIn("if (ItoSolo::IsCompanion(Player) || bItoSings)\n\t\t\tItoUpdateCompanionSong();", text)
        self.assertIn("if (bItoSings)\n\t\t\tSingingComp.SongOfLifeCurrent = SingingSettings.SongOfLifeDurationMaximum;", text)
        update = body(text, "void ItoUpdateCompanionSong(")
        for pin in ("Player == Game::GetMay()", "ItoConfig::IsOn(ItoConfig::AutoCompanion)", 'ItoCoop::CompanionFor(Needed.Owner, Human, "SongOfLife"',
                    "Player.SetCapabilityActionState(ActionNames::SongOfLife", "EHazeActionState::Inactive",
                    'ItoCompanionMove::MoveToward("SongOfLife"', 'ItoCompanionMove::Release("SongOfLife"', "Needed.bSongOfLifeInRange"):
            self.assertIn(pin, update)
        self.assertIn("SingingSettings.SongOfLifeRange * 0.5f", body(text, "USongOfLifeComponent ItoSongNeededBy("))
        self.assertNotIn("StartAffectedBySongOfLife", added(SONG))
        self.assertEqual(removed(SONG), [])


def chase(solo, events, human="May"):
    """Mirror of OnDoorInteraction / OnClosedDoor: more than one door starts the approach / saves the players."""
    interacted, closed, approaches, safe, counted = 0, 0, 0, False, False
    for kind, player in events:
        if kind == "door":
            if counted and solo and player != human:
                continue
            interacted += 1
            if interacted == 1 and solo and player == human:
                counted, interacted = True, interacted + 1
            if interacted > 1:
                approaches += 1
        else:
            closed += 1
            if closed == 1 and solo:
                closed += 1
            safe = safe or closed > 1
    return approaches, safe


class MicrophoneChaseTests(unittest.TestCase):
    def test_human_alone_starts_the_approach_once_and_is_saved(self):
        self.assertEqual(chase(True, [("door", "May"), ("close", "May")]), (1, True))
        self.assertEqual(chase(True, [("door", "May"), ("door", "Cody"), ("close", "May")]), (1, True))
        self.assertEqual(chase(True, [("door", "Cody"), ("door", "May"), ("close", "May")]), (1, True))
        self.assertEqual(chase(False, [("door", "May"), ("close", "May")]), (0, False))

    def test_patch(self):
        text = hunk_text(CHASE)
        self.assertIn("if (bItoDoorCountedForBoth && ItoSolo::IsCompanion(Player))\n\t\t\treturn;\n\t\tNumDoorsInteracted++;\n"
                      '\t\tif (NumDoorsInteracted == 1 && ItoCoop::HumanCountsForBoth(this, Player, "MicrophoneChaseDoors"))', text)
        self.assertIn('NumDoorsClosed++;\n\t\tif (NumDoorsClosed == 1 && ItoCoop::HumanCountsForBoth(this, ItoSolo::GetHuman(), "MicrophoneChaseDoors"))'
                      "\n\t\t\tNumDoorsClosed++;", text)
        self.assertEqual(removed(CHASE), [])


class SmoochTests(unittest.TestCase):
    def test_human_hold_makes_two_holders(self):
        def holders(human_holds, solo):
            companion = solo and human_holds
            return int(human_holds) + int(companion)
        self.assertEqual(holders(True, True), 2)
        self.assertEqual(holders(False, True), 0)
        self.assertEqual(holders(True, False), 1)

    def test_patch(self):
        text = hunk_text(SMOOCH)
        self.assertIn("if ((!IsActioning(ActionNames::InteractionTrigger) || ItoSolo::IsCompanion(Player)) && !bItoHumanHolds)\n\t        return EHazeNetworkActivation::DontActivate;", text)
        self.assertIn("if ((!IsActioning(ActionNames::InteractionTrigger) || ItoSolo::IsCompanion(Player)) && !bItoHumanHolds)\n\t\t\treturn EHazeNetworkDeactivation::DeactivateUsingCrumb;", text)
        update = body(text, "void ItoUpdateHumanHolds(")
        self.assertIn("HumanComp.bIsHolding", update)
        self.assertIn('ItoCoop::Simplifies(Owner, "SmoochHold")', update)
        self.assertNotIn("CompanionPartFor", update, "log 088: a task left over from the show kept the companion out")
        self.assertIn("if ((IsActioning(ActionNames::InteractionTrigger) && !ItoSolo::IsCompanion(Player)) || bItoHumanHolds)\n\t\t\tHoldTime += DeltaTime;", text)
        self.assertEqual([line.strip() for line in removed(SMOOCH)], ["if (!IsActioning(ActionNames::InteractionTrigger))"] * 2
                         + ["if (IsActioning(ActionNames::InteractionTrigger))"])


class ShieldCoverTests(unittest.TestCase):
    def test_patches(self):
        loud = hunk_text(LOUD)
        self.assertIn("DistanceToMay - DistanceToCody < 750.f || ItoShieldCoversMay())", loud)
        cover = body(loud, "bool ItoShieldCoversMay(")
        self.assertIn('ItoCoop::HumanCountsForBoth(this, Game::GetMay(), "CymbalShieldCover")', cover)
        self.assertIn('(bCodyShielding && ItoCoop::HumanCountsForBoth(this, Game::GetCody(), "CymbalShieldCover"))', cover)
        self.assertIn('if (bHitCymbal)\n\t\t\t\t\tcontinue;\n\t\t\t\tif (ItoCoop::HumanCountsForBoth(this, Game::GetMay(), "CymbalShieldCover"))'
                      "\n\t\t\t\t\tcontinue;\n\n\t\t\t\tSpeakerPushManager.PushPlayerMay(", hunk_text(PUSH))
        self.assertIn('if (PushDataArray[i].Player == Game::GetMay() && ItoCoop::HumanCountsForBoth(this, Game::GetMay(), "CymbalShieldCover"))'
                      "\n\t\t\t\t\tcontinue;\n\t\t\t\tPushDataArray[i].bHasBeenPushed = true;", hunk_text(STUDIO))
        self.assertEqual(removed(PUSH), [])
        self.assertEqual(removed(STUDIO), [])
        self.assertEqual(len(removed(LOUD)), 1)


class MurderMicrophoneTests(unittest.TestCase):
    def test_companion_hits_only_a_revealed_core_through_the_original_impact(self):
        text = hunk_text(SNAKE)
        self.assertIn("RevealWeakPoint();\n\t\t\t\tif (ItoSolo::IsHuman(Game::GetMay()))\n\t\t\t\t\tItoScheduleCompanionCoreHit();", text)
        schedule = body(text, "void ItoScheduleCompanionCoreHit(")
        self.assertIn('ItoCoop::CompanionFor(this, Game::GetMay(), "MurderMicrophoneCore"', schedule)
        self.assertIn('System::SetTimer(this, n"ItoCompanionHitsCore"', schedule)
        hit = body(text, "void ItoCompanionHitsCore(")
        self.assertIn("!bWeakPointRevealed || bIsDestroyed || !ItoSolo::IsCompanion(Cody)", hit)
        self.assertIn("CymbalImpact.CymbalHit(HitInfo);", hit)
        self.assertIn("HitInfo.bAutoAimHit = true;", hit)
        self.assertIn("UFUNCTION()\n\tvoid ItoCompanionHitsCore()", text)
        self.assertEqual(removed(SNAKE), [])


class LightRoomTests(unittest.TestCase):
    def test_panels_near_the_human_walker_use_the_panel_overlap_path(self):
        text = hunk_text(LIGHT)
        self.assertIn("MovementRoot.SetWorldLocation(NewLoc);\n\t\t\tif (ItoSolo::IsSessionActive())\n\t\t\t\tItoLightPanelsNearWalker();", text)
        light = body(text, "void ItoLightPanelsNearWalker(")
        for pin in ("ItoSolo::IsHuman(PlayerToFollow)", 'ItoCoop::CompanionFor(this, PlayerToFollow, "LightRoomPanels"',
                    "Panel.OverlappedByLight(ELightRoomSpotlight::Left, this);", "Panel.EndOverlapByLight(ELightRoomSpotlight::Left, this);",
                    "< ItoPanelRadius"):
            self.assertIn(pin, light)
        self.assertIn("\n\tUFUNCTION()", text[text.index("void ItoLightPanelsNearWalker("):])
        self.assertEqual(removed(LIGHT), [])


def hatches(human_on, companion_on, solo):
    """Mirror of the hatch closing rule: a hatch closes when someone stands on it; solo, the human holds the other one too."""
    closed = []
    for hatch in (1, 2):
        other = 2 if hatch == 1 else 1
        closed.append(human_on == hatch or companion_on == hatch or (solo and human_on == other))
    return all(closed)


class CassetteTests(unittest.TestCase):
    def test_human_on_one_hatch_closes_both_only_in_solo(self):
        self.assertTrue(hatches(1, None, True))
        self.assertTrue(hatches(2, None, True))
        self.assertFalse(hatches(None, None, True))
        self.assertFalse(hatches(1, None, False))
        self.assertTrue(hatches(1, 2, False))

    def test_patch(self):
        text = hunk_text(CASSETTE)
        self.assertIn("if (bCodyStandOnHatch01 || bMayStandOnHatch01 || ItoHumanHoldsOtherHatch(true))", text)
        self.assertIn("if (bCodyStandOnHatch02 || bMayStandOnHatch02 || ItoHumanHoldsOtherHatch(false))", text)
        self.assertIn('ItoCoop::HumanCountsForBoth(this, Human, "CassetteHatches")', body(text, "bool ItoHumanHoldsOtherHatch("))
        self.assertEqual(len(removed(CASSETTE)), 2)


def meter(value, delta, solo):
    """Mirror of Add/RemoveFromMasterMeter: solo doubles a success and halves a failure."""
    if delta >= 0:
        value = min(value + delta, 1.0)
        if solo:
            value = min(value + delta, 1.0)
        return value
    before = value
    value = max(value + delta, 0.0)
    if solo:
        value = before - (before - value) * 0.5
    return value


class BassDropMeterTests(unittest.TestCase):
    def test_one_human_matches_two_players(self):
        two_players = meter(meter(0.2, 0.1, False), 0.1, False)
        self.assertAlmostEqual(meter(0.2, 0.1, True), two_players)
        self.assertAlmostEqual(meter(0.5, -0.2, True), 0.4)
        self.assertAlmostEqual(meter(0.05, -0.2, True), 0.025)
        self.assertAlmostEqual(meter(0.95, 0.1, True), 1.0)

    def test_patch(self):
        text = hunk_text(METER)
        self.assertIn("TargetBassDropValue = FMath::Min(TargetBassDropValue + ValueToAdd, 1.0f);\n\t\tif (ItoHumanFillsBothHalves())\n"
                      "\t\t\tTargetBassDropValue = FMath::Min(TargetBassDropValue + ValueToAdd, 1.0f);", text)
        self.assertIn("if (ItoHumanFillsBothHalves())\n\t\t\tTargetBassDropValue = ItoBefore - (ItoBefore - TargetBassDropValue) * 0.5f;", text)
        self.assertIn("if(!CanRemoveFromMasterMeter())\n\t\t\treturn;", text)
        self.assertIn('return !ItoAttic::CompanionPlays() && ItoCoop::HumanCountsForBoth(this, ItoSolo::GetHuman(), "BassDropMeter");', text)
        self.assertEqual(removed(METER), [])


if __name__ == "__main__":
    unittest.main()
