"""Rose's Room part A solo adaptations: Pillow Fort TV hacking, Spaced Out (generator, flip board, two-sided swing,
portals, launch board, Moon Baboon), Hopscotch double interactions, Castle wrecking ball and enemy damage, Cutie finale.
Python mirrors reproduce the original two-player rules with the solo change; pins check the gates, the original calls
and extension-only diffs. Runtime is tested manually.
"""
import re
import unittest

from helpers import REAL_GAME, ROOT, patcher

PATCHES = ROOT / "mod" / "patches"
P = "Cake/LevelSpecific/PlayRoom/"
H = "Cake/LevelSpecific/Hopscotch/"
CUTIE = P + "Castle/Bookshelf/Cutie.as"
TV_REMOTE = P + "PillowFort/TechDoubleInteract/TVHackingRemote.as"
TV_INPUT = P + "PillowFort/TechDoubleInteract/TVHackingInputCapability.as"
ROPEWAY = H + "RopewayActor.as"
MOUSE = H + "MouseRide.as"
KALEIDO = H + "KaleidoscopeTopInteraction.as"
HANGING = H + "HangingElevator.as"
SWIVEL = H + "HopscotchDungeon/HopscotchDungeonSwiveldoor.as"
FIDGET = H + "HopscotchElevator.as"
GENERATOR = P + "SpaceStation/SpaceGenerator.as"
FLIP = P + "SpaceStation/SpaceGroundPoundFlipBoard.as"
SWING = P + "SpaceStation/TwoSidedSwingPointSideScrollerComponent.as"
PORTAL = P + "SpaceStation/SpacePortal.as"
LAUNCH = P + "SpaceStation/SpaceLaunchBoard.as"
LASER = P + "SpaceStation/MoonBaboonFight/MoonBaboonLaserPointer.as"
BOSS = P + "SpaceStation/MoonBaboonFight/MoonBaboonBoss.as"
ARCADE = P + "SpaceStation/MoonBaboonFight/MoonBaboonArcadeScreen.as"
RADIAL = P + "Castle/Courtyard/CourtyardCraneRadialTranslationCapability.as"
DOORWARDS = P + "Castle/Courtyard/CourtyardCraneDoorwardsMovementCapability.as"
ENEMY = P + "Castle/CastleEnemy/CastleEnemy.as"
NUMBER = H + "NumberPlatform.as"
FLIP_MANAGER = H + "FlippingPlatformsManager.as"
GRIND_CHECK = H + "HopscotchGrindCheckActor.as"
DESK_LID = H + "HomeworkArea/HomeworkDeskLid.as"
TELEPORT = H + "TeleportDeskVolume.as"
MATH = H + "HomeworkArea/HomeworkChallengeMath.as"
PEN = H + "HomeworkArea/HomeworkPenCapability.as"
PEN_ACTOR = H + "HomeworkArea/HomeworkPen.as"
PAPER = H + "HomeworkArea/HomeworkMathPaper.as"
MEMORY = H + "HomeworkArea/HomeworkChallengeMemory.as"
CONNECT = H + "HomeworkArea/HomeworkConnectPaper.as"
MAZE = H + "MarbleMaze.as"
PUMP = H + "PumpPaddle.as"
DUNGEON_LEVERS = H + "HopscotchDungeon/HopscotchDungeonTimedPlatformsManager.as"
ALL = (CUTIE, TV_REMOTE, TV_INPUT, ROPEWAY, MOUSE, KALEIDO, HANGING, SWIVEL, FIDGET, GENERATOR, FLIP, SWING, PORTAL,
       LAUNCH, LASER, BOSS, ARCADE, RADIAL, DOORWARDS, ENEMY, NUMBER, FLIP_MANAGER, GRIND_CHECK, DESK_LID, TELEPORT, MATH, PEN, PEN_ACTOR,
       PAPER, MEMORY, CONNECT, MAZE, PUMP, DUNGEON_LEVERS)
GATES = ("ItoSolo::IsHuman", "ItoSolo::IsCompanion", "ItoSolo::ShouldAdapt", "ItoSolo::IsSessionActive",
         "ItoCoop::CompanionFor", "ItoCoop::CompanionPartFor", "ItoCoop::HumanCountsForBoth", "ItoCoop::HumanOf", "ItoDamage::Scale")
FORBIDDEN = ("Health =", "Health -=", "CurrentHealth", "HackProgress", "CompleteGame", "OnCutieKilled", "Kill(",
             "SetCompleted", "ForceComplete", "OpenDoor", "OnDoorOpened", "bGeneratorSuccessfullyActivated =",
             "NetSetCoreDestroyed", "DestroyPowerCore", "OnBothPlayersInteracted", "OnTriggered.Broadcast", "Explode(")
FAMILIES = {"CutieFinale", "TVHacking", "Ropeway", "MouseRide", "Kaleidoscope", "HangingElevator", "SwivelDoor",
            "HopscotchElevator", "SpaceGenerator", "SpaceFlipBoard", "TwoSidedSwing", "SpacePortal", "SpaceLaunchBoard",
            "MoonBaboonLaser", "MoonBaboonLaserGun", "MoonBaboonLift", "MoonBaboonEnterUFO", "MoonBaboonArcade", "WreckingBall", "CastleEnemy",
            "HomeworkDeskLid", "TeleportDesk", "HomeworkMath", "HomeworkPen", "HomeworkMemory", "MarbleMaze", "PumpPaddle", "DungeonLevers"}


def diff_of(rel):
    return (PATCHES / (rel + ".diff")).read_text(encoding="utf-8")


def added(rel):
    return "\n".join(line for hunk in patcher.parse(diff_of(rel)) for line in hunk.added)


def hunk_text(rel):
    return "\n".join(line[1:] for line in diff_of(rel).splitlines() if line[:1] in (" ", "+") and not line.startswith("+++"))


def original(rel):
    path = REAL_GAME / "Nuts" / "Script" / rel
    if not path.exists():
        raise unittest.SkipTest("game scripts not installed")
    text, _ = patcher.decode_script(path.read_bytes())
    return text


def patched(rel):
    return patcher.apply(original(rel), diff_of(rel))


def source(name):
    return (ROOT / "mod" / "Script" / "ItTakesOne" / name).read_text(encoding="utf-8")


def body(text, signature):
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


class PatchHygieneTests(unittest.TestCase):
    def test_every_patch_is_extension_only_gated_and_imports_its_namespaces(self):
        for rel in ALL:
            self.assertEqual(patcher.is_extension_only(diff_of(rel)), [], rel)
            code = added(rel)
            self.assertTrue(any(gate in code for gate in GATES), rel)
            for namespace in set(re.findall(r"\b(Ito[A-Z]\w*)::", code)):
                self.assertIn("import ItTakesOne." + namespace + ";", code, rel)

    def test_no_completion_event_or_health_write_shortcut(self):
        for rel in ALL:
            code = added(rel)
            for forbidden in FORBIDDEN:
                self.assertNotIn(forbidden, code, (rel, forbidden))

    def test_every_family_used_is_in_the_registration_list(self):
        used = set()
        for rel in ALL:
            used |= set(re.findall(r'ItoCoop::(?:CompanionFor|CompanionPartFor|HumanCountsForBoth)\([^;]*?"(\w+)"', added(rel)))
            used |= set(re.findall(r'ItoCoop::HumanOf\([^;]*?"(\w+)"\)', added(rel)))
            used |= set(re.findall(r'ItoDamage::Scale\([^;]*"(\w+)"\)', added(rel)))
        self.assertEqual(used, FAMILIES)

    def test_patches_apply_to_the_original_scripts(self):
        for rel in ALL:
            text = patched(rel)
            self.assertIn("import ItTakesOne.", text, rel)


def cutie_step(phase, human_in, companion_in, seated, companion_available=True, seated_phase=-1):
    """Mirror of ACutie.ItoSeatCompanion: returns (action, seated); one try per phase until the human lets go."""
    if phase not in (2, 3, 4, 6):
        human_in = False
    if not human_in:
        if not seated:
            return None, False
        return ("ExitDoublePull+Leave" if phase == 3 and companion_in else "Leave"), False
    if companion_in or seated_phase == phase or not companion_available:
        return None, seated
    return ("EnterDoublePull" if phase == 3 else "Grab"), True


class CutieTests(unittest.TestCase):
    def test_companion_joins_each_grab_and_the_drag_only_after_the_human(self):
        self.assertEqual(cutie_step(2, False, False, False), (None, False))
        self.assertEqual(cutie_step(2, True, False, False), ("Grab", True))
        self.assertEqual(cutie_step(2, True, True, True), (None, True))
        self.assertEqual(cutie_step(3, True, False, False), ("EnterDoublePull", True))
        self.assertEqual(cutie_step(3, False, True, True), ("ExitDoublePull+Leave", False))
        self.assertEqual(cutie_step(6, True, False, False, companion_available=False), (None, False))
        self.assertEqual(cutie_step(4, True, False, True, seated_phase=4), (None, True))
        self.assertEqual(cutie_step(4, True, False, True, seated_phase=3), ("Grab", True))

    def test_patch_uses_the_original_grab_paths(self):
        text = hunk_text(CUTIE)
        seat = body(text, "void ItoSeatCompanion(")
        self.assertIn('ItoCoop::HumanOf(this, "CutieFinale")', seat)
        self.assertIn('Companion.SetCapabilityAttributeObject(n"Cutie", this);', seat)
        self.assertIn("EnterDoublePull(Companion);", seat)
        self.assertIn("ExitDoublePull(Companion);", seat)
        self.assertIn("DoublePull.PullState[Companion].ActiveTrigger", seat)
        self.assertLess(seat.index("ItoAssist::ReportMechanism"), seat.index("ItoCoop::CompanionPartFor"))
        for member in ("bIsLeftEarGrabbed", "bIsRightEarGrabbed", "IsLeftLegGrabbed", "IsRightLegGrabbed",
                       "IsLeftArmGrabbed", "IsRightArmGrabbed", "bCodyIsDoublePulling", "bMayIsDoublePulling"):
            self.assertIn(member, seat)
        self.assertIsNone(re.search(r"PhaseGlobal\s*=[^=]", seat))
        self.assertLess(seat.index("ItoSeatedPhase = PhaseGlobal;"), seat.index("ItoCoop::EnterSeat"))


def tv_aligned(left, right, human_left, solo):
    """Mirror of the TV hack check with ItoMirrorCursor: both cursors must sit at the centre."""
    if solo:
        if human_left:
            right = left
        else:
            left = right
    return abs(left) < 0.1 and abs(right) < 0.1


class TvHackingTests(unittest.TestCase):
    def test_human_alignment_counts_for_both_cursors_only_in_solo(self):
        self.assertTrue(tv_aligned(0.0, 0.8, True, solo=True))
        self.assertTrue(tv_aligned(0.6, 0.05, False, solo=True))
        self.assertFalse(tv_aligned(0.0, 0.8, True, solo=False))
        self.assertFalse(tv_aligned(0.5, 0.8, True, solo=True))

    def test_remote_and_cursor_patches(self):
        remote = hunk_text(TV_REMOTE)
        seat = body(remote, "void ItoSeatCompanion(")
        self.assertIn("Other.OnInteracted(Other.InteractComp, Companion);", seat)
        self.assertIn('ItoCoop::CompanionPartFor(TVActor, Player, "TVHacking"', seat)
        release = body(remote, "void ItoReleaseCompanion(")
        self.assertIn("EHazeActionState::Inactive", release)
        cursor = body(hunk_text(TV_INPUT), "void ItoMirrorCursor(")
        self.assertIn('ItoCoop::HumanOf(TVActor, "TVHacking") != Player', cursor)
        self.assertIn("TVActor.Player2Position = TVActor.Player1Position;", cursor)
        self.assertIn("TVActor.Player1Position = TVActor.Player2Position;", cursor)


class HopscotchSeatTests(unittest.TestCase):
    SEATS = {
        ROPEWAY: ("Ropeway", "RopewayActivated(Companion.IsMay() ? InteractionCompLeft : InteractionCompRight, Companion);"),
        MOUSE: ("MouseRide", "MouseInteractedWith(InteractionComp, Companion);"),
        HANGING: ("HangingElevator", "ElevatorActivated(Other, Companion);"),
        SWIVEL: ("SwivelDoor", "OnInteracted(Companion.IsCody() ? CodyInteraction : MayInteraction, Companion);"),
        FIDGET: ("HopscotchElevator", "RightFidgetActivated(InteractionCompRight, Companion);"),
    }

    def test_the_companion_takes_the_other_seat_through_the_original_handler(self):
        for rel, (family, call) in self.SEATS.items():
            seat = body(hunk_text(rel), "void ItoSeatCompanion(")
            self.assertIn('ItoCoop::CompanionPartFor(this, Player, "' + family + '"', seat, rel)
            if rel == ROPEWAY:
                # The ropeway seats the companion once the classroom section is prepared (test_g6bs8w.RopewayTests).
                seat = body(hunk_text(rel), "void ItoTakeHanger(")
                self.assertIn(call, seat, rel)
                self.assertIn('ItoCoop::EnterSeat(Companion, this, "ropeway hanger");', seat, rel)
                continue
            self.assertIn(call, seat, rel)
            self.assertIn("ItoCoop::EnterSeat(Companion, this,", seat, rel)
            self.assertTrue(seat.rstrip("}").rstrip().endswith("true);"), rel)

    def test_double_interact_seats_happen_before_the_human_start(self):
        for rel, anchor in ((ROPEWAY, "ItoSeatCompanion(Player);"), (MOUSE, "ItoSeatCompanion(Player);"),
                            (SWIVEL, "ItoSeatCompanion(Player);")):
            text = patched(rel)
            start = text.index(anchor)
            self.assertIn("StartInteracting(Player", text[start:], rel)
            self.assertNotIn("StartInteracting(Player", text[text.rindex("\n", 0, start - 200):start], rel)

    def test_kaleidoscope_keeps_the_two_player_rule(self):
        text = hunk_text(KALEIDO)
        self.assertIn("if (CodyInputSync.Value > 0.5f && MayInputSync.Value > 0.5f && bBothPlayersInteracting || ItoHumanPushesForBoth())", text)
        push = body(text, "bool ItoHumanPushesForBoth(")
        self.assertIn("PlayersUsingInteraction.Contains(Human)", push)
        self.assertNotIn("OtherPlayer", push, "nobody holds the other handle")
        self.assertIn('if (ItoCoop::HumanCountsForBoth(this, Player, "Kaleidoscope"))\n\t\t\tBothPlayersInteracting();', body(text, "void ItoCountHumanAsBoth("))
        self.assertNotIn("EnterSeat", text)


def crane_acceleration(may, cody, may_rides, cody_rides, solo_human=None):
    """Mirror of the courtyard crane: riders scale drag, the average input is powered to make one rider weak."""
    riders = float(may_rides) + float(cody_rides)
    input_sum = may + cody
    if solo_human is not None and riders == 1.0 and (may_rides if solo_human == "May" else cody_rides):
        riders = 2.0
        input_sum = (may if solo_human == "May" else cody) * 2.0
    scale = input_sum / 2.0
    scale = abs(scale) ** 1.4 * (1 if scale >= 0 else -1)
    return riders / 2.0, scale


class WreckingBallTests(unittest.TestCase):
    def test_a_human_riding_alone_swings_like_two_alike_riders(self):
        self.assertEqual(crane_acceleration(0.8, 0.0, True, False, solo_human="May"), crane_acceleration(0.8, 0.8, True, True))
        self.assertEqual(crane_acceleration(0.0, -0.5, False, True, solo_human="Cody"), crane_acceleration(-0.5, -0.5, True, True))
        self.assertLess(crane_acceleration(0.8, 0.0, True, False)[1], crane_acceleration(0.8, 0.8, True, True)[1])

    def test_both_crane_capabilities_use_the_rule(self):
        for rel in (RADIAL, DOORWARDS):
            text = patched(rel)
            self.assertLess(text.index("InteractingPlayers = ItoRidersForBoth(InteractingPlayers);"),
                            text.index("const float InteractingPlayerScale = InteractingPlayers / 2.f;"))
            self.assertLess(text.index("InputScale = ItoInputForBoth(InputScale);"), text.index("InputScale /= 2.f;"))
            self.assertIn('ItoCoop::HumanOf(WreckingBall, "WreckingBall")', text)

    def test_enemy_damage_goes_through_the_multiplier_except_mirror(self):
        text = hunk_text(ENEMY)
        self.assertIn("if (PreviousDamageEvent.DamageType != ECastleEnemyDamageType::Mirror)", text)
        self.assertIn('ItoDamage::Scale(float(PreviousDamageEvent.DamageDealt), this, float(Health), "CastleEnemy")', text)


class SpacedOutTests(unittest.TestCase):
    def test_generator_keeps_the_battery_until_the_lever_succeeds(self):
        keep = body(hunk_text(GENERATOR), "bool ItoKeepBatteryConnected(")
        self.assertIn("!bBatteryConnected || bGeneratorSuccessfullyActivated", keep)
        self.assertIn('ItoCoop::HumanCountsForBoth(this, ItoCoop::HumanOf(this, "SpaceGenerator"), "SpaceGenerator")', keep)

    def test_flip_board_pound_on_the_right_platform_counts_for_both(self):
        text = patched(FLIP)
        rule = text.index("ItoCoop::HumanCountsForBoth(this, Player, \"SpaceFlipBoard\")")
        self.assertLess(text.index("bool bTriggerFlip = Time::GetGameTimeSince"), rule)
        self.assertLess(rule, text.index("if (bTriggerFlip)"))

    def test_two_sided_swing_starts_alone_and_spares_the_companion_world_up(self):
        text = hunk_text(SWING)
        self.assertIn("if (ItoHumanHoldsForBoth(Player))\n\t\t{\n\t\t\tNetStartMoving();\n\t\t\treturn;\n\t\t}", text)
        self.assertIn("if (ItoTakesWorldUp(Game::GetCody()))\n\t\t\tGame::GetCody().ChangeActorWorldUp(CurWorldUp);", text)
        self.assertIn("if (ItoTakesWorldUp(Game::GetMay()))\n\t\t\tGame::GetMay().ChangeActorWorldUp(-CurWorldUp);", text)

    def test_portal_brings_the_companion_once(self):
        text = hunk_text(PORTAL)
        bring = body(text, "void ItoBringCompanion(")
        self.assertIn("NetEnterPortal(Companion);", bring)
        self.assertLess(bring.index("ItoCompanionEnterTime = Time::GameTimeSeconds;"), bring.index("NetEnterPortal(Companion);"))
        self.assertIn("ItoSolo::IsCompanion(Player)", body(text, "bool ItoCompanionAlreadyEntered("))

    def test_launch_board_uses_its_own_impact_path(self):
        launch = body(hunk_text(LAUNCH), "void ItoLaunchHuman(")
        self.assertIn("TriggerImpact(nullptr);", launch)
        self.assertIn("LaunchTrigger.GetOverlappingActors", launch)

    def test_moon_baboon_phases(self):
        self.assertIn("TargetPlayer = ItoLaserTarget(TargetPlayer);", hunk_text(LASER))
        rip = body(hunk_text(BOSS), "void ItoCompanionRips(")
        self.assertIn("OnRemoveLaserGunInteractionActivated(RemoveLaserGunInteraction, Companion);", rip)
        self.assertIn("UFUNCTION()\n\tvoid ItoCompanionRips()", hunk_text(BOSS))
        gunner = body(hunk_text(ARCADE), "void ItoCompanionGunner(")
        self.assertIn("ItoConfig::IsOn(ItoConfig::AutoCompanion)", gunner)
        self.assertIn("Baboon.bShieldActive", gunner)
        self.assertLess(gunner.index("ItoCoop::CompanionFor"), gunner.index("FireLaser();"))


def math_solved(answer, human_value, companion_value, solo):
    """Mirror of CheckIfCorrectAnswer with ItoCompanionCompletesAnswer: both boxes non-zero and summing to the answer."""
    if solo:
        needed = answer - human_value
        if human_value != 0 and 1 <= needed <= 9 and needed != human_value:
            companion_value = needed
    return human_value != 0 and companion_value != 0 and human_value + companion_value == answer


class NumberPlatformModel:
    """Mirror of the patched ANumberPlatform landed/left: the first solo landing holds what the number raised."""

    def __init__(self, solo):
        self.count, self.active, self.held, self.solo = 0, False, False, solo

    def land(self, player):
        if self.held:
            return
        self.count += 1
        if self.count == 1:
            self.active = True
            self.held = self.solo

    def leave(self, player):
        if self.held:
            return
        self.count -= 1
        if self.count == 0:
            self.active = False


class HopscotchPuzzleTests(unittest.TestCase):
    def test_math_companion_completes_a_reachable_sum(self):
        self.assertTrue(math_solved(12, 5, 0, solo=True))
        self.assertTrue(math_solved(17, 8, 3, solo=True))
        self.assertFalse(math_solved(17, 5, 0, solo=True))
        self.assertFalse(math_solved(6, 3, 0, solo=True))
        self.assertFalse(math_solved(12, 0, 0, solo=True))
        self.assertFalse(math_solved(12, 5, 0, solo=False))

    def test_number_platform_raises_cumulatively_for_the_attempt(self):
        first, second = NumberPlatformModel(True), NumberPlatformModel(True)
        first.land("human")
        first.leave("human")
        self.assertTrue(first.active)
        first.land("companion")
        first.leave("companion")
        first.land("human")
        first.leave("human")
        self.assertEqual((first.count, first.active), (1, True))
        second.land("human")
        second.land("companion")
        second.leave("human")
        second.leave("companion")
        self.assertTrue(first.active and second.active)
        coop = NumberPlatformModel(False)
        coop.land("human")
        coop.leave("human")
        self.assertFalse(coop.active)

    def test_patches(self):
        number = hunk_text(NUMBER)
        self.assertNotIn("Latch", number)
        number = patched(NUMBER)
        landed = body(number, "void PlayerLandedOnActor(")
        self.assertLess(landed.index("CardboardCube.NetActivateCube();"), landed.index("ItoHold(ItoLog::PlayerName(Player));"))
        self.assertLess(landed.index("if (bItoHeld)\n\t\t\treturn;"), landed.index("AmountOfPlayersOnButton++;"))
        restore = body(number, "void ItoRestoreHeld(")
        for call in ("FlippingPlatform.NetFlipPlatform();", "CrushingCube.NetLiftCube();", "CardboardCube.NetActivateCube();",
                     "!ItoHopscotch::WasHeld(this)", "AmountOfPlayersOnButton = 1;", "bShouldIncreaseIndex = true;"):
            self.assertIn(call, restore)
        self.assertLess(restore.index('ItoSolo::ShouldAdapt(this, "NumberPlatform")'), restore.index("AmountOfPlayersOnButton = 1;"))
        hold = body(number, "void ItoHold(")
        self.assertLess(hold.index('ItoSolo::ShouldAdapt(this, "NumberPlatform")'), hold.index("bItoHeld = true;"))
        self.assertIn('ItoConfirmRaised", 0.25f, true)', hold)
        lid = hunk_text(DESK_LID)
        self.assertIn("if (ItoHumanReadyForBoth(bCodyInVolume, bMayInVolume))", lid)
        self.assertLess(lid.index("ItoHumanReadyForBoth(bCodyInVolume"), lid.index("if (bCodyInVolume && bMayInVolume)"))
        teleport = body(hunk_text(TELEPORT), "void ItoAddCompanion(")
        self.assertIn("PlayerArray.AddUnique(Companion);", teleport)
        self.assertNotIn("BothInVolume = true", teleport)
        self.assertEqual(re.findall(r"NewAnswerArray\[[^\]]*\]\s*=[^=]", added(MATH)), [])
        self.assertNotIn("WasCorrectAnswer", added(MATH))
        answer = body(hunk_text(PAPER), "void ItoGuideCompanion(")
        self.assertIn("ItoHopscotch::MathComplement(HomeworkChallengeMath.Answer, Picked)", answer)
        complement = body(source("ItoHopscotch.as"), "int MathComplement(")
        self.assertIn("Needed < 1 || Needed > 9 || Needed == Human", complement)
        pen = body(hunk_text(PEN), "void ItoDriveFromHumanStick(")
        self.assertIn("Pen.MovePenVertical(-Stick.Y, Player);", pen)
        self.assertIn("Pen.MovePenHorizontal(-Stick.X, Player);", pen)
        self.assertIn("ItoDriveFromHumanStick();\n\t\t\tPenRelativeRot = FMath::RInterpTo(", hunk_text(PEN))


if __name__ == "__main__":
    unittest.main()
