"""Solo assist infrastructure: companion trail and recovery, exclusive assist lease, hose aiming, frayed cable bridge,
explicit bypass, adapter tiers and the static co-op inventory. Hose stages and hand-off: test_mechanism_catalog.

The Python mirrors reproduce the scripts' pure logic to check sequences and math; they are not proof of in-engine
behavior, which is validated manually in game.
"""
import math
import re
import unittest

from helpers import ROOT, isolated_dir, patcher

import coop_inventory

MOD = ROOT / "mod"
SCRIPTS = MOD / "Script" / "ItTakesOne"
PATCHES = MOD / "patches"


def read(path):
    return path.read_text(encoding="utf-8")


def added(rel):
    diff = read(PATCHES / (rel + ".diff"))
    return "\n".join(line for hunk in patcher.parse(diff) for line in hunk.added)


def removed(rel):
    diff = read(PATCHES / (rel + ".diff"))
    return [line for hunk in patcher.parse(diff) for line in hunk.removed]


def body(text, signature):
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


COMPANION = read(SCRIPTS / "ItoCompanionCapability.as")
ASSIST = read(SCRIPTS / "ItoAssist.as")
HOSE = read(SCRIPTS / "ItoHoseAssist.as")
BYPASS = read(SCRIPTS / "ItoCoopBypass.as")
SOLO = read(SCRIPTS / "ItoSolo.as")
HOSE_ACTOR = "Cake/LevelSpecific/Shed/Vacuum/VacuumHoseActor.as"
CONTROL = "Cake/LevelSpecific/Shed/Vacuum/ControlVacuumCapability.as"
CABLES = "Cake/LevelSpecific/Shed/Vacuum/VacuumGeneratorFrayedCables.as"
CHARGE = "Cake/LevelSpecific/Shed/Vacuum/VacuumGeneratorFrayedCableCharge.as"
DOUBLE = "Vino/Interactions/DoubleInteractionActor.as"
PLAYER = "Vino/Characters/PlayerCharacter.as"


def section_of(path):
    """Mirror of ItoCompanionTrail::SectionOf."""
    if not path.startswith("/Game/Maps/"):
        return ""
    dot = path.find(".")
    if dot < 0:
        return ""
    package = path[:dot]
    slash = package.rfind("/")
    return package[:slash] if slash > 0 else ""


def rejection(point_section, floor_loaded, current):
    """Mirror of ItoCompanionTrail::Rejection."""
    if current and point_section and point_section != current:
        return "section"
    if not floor_loaded:
        return "floor"
    return ""


class TrailTests(unittest.TestCase):
    AWAKENING = "/Game/Maps/Shed/Awakening/Awakening_BP.Awakening_BP:PersistentLevel.Floor_12"
    VACUUM = "/Game/Maps/Shed/Vacuum/Vacuum_BP.Vacuum_BP:PersistentLevel.Floor_3"
    MAIN = "/Game/Maps/Shed/Main_P.Main_P:PersistentLevel.Floor_1"

    def test_sections_come_from_the_sublevel_folder_not_the_persistent_map(self):
        self.assertEqual(section_of(self.AWAKENING), "/Game/Maps/Shed/Awakening")
        self.assertEqual(section_of(self.VACUUM), "/Game/Maps/Shed/Vacuum")
        self.assertNotEqual(section_of(self.AWAKENING), section_of(self.VACUUM))
        self.assertEqual(section_of("/Script/Engine.Default__Actor"), "")

    def test_points_from_the_previous_section_are_rejected(self):
        current = section_of(self.VACUUM)
        self.assertEqual(rejection(section_of(self.AWAKENING), True, current), "section")
        self.assertEqual(rejection(section_of(self.VACUUM), False, current), "floor")
        self.assertEqual(rejection(section_of(self.VACUUM), True, current), "")

    def test_section_change_and_human_moves_invalidate_the_trail(self):
        self.assertIn('InvalidateTrail("section changed to "', body(COMPANION, "void TrackSection("))
        watch = body(COMPANION, "void WatchHuman(")
        for reason in ("the human died", "the human respawned", "a cutscene repositioned the players", "in one frame"):
            self.assertIn(reason, watch)
        self.assertIn("HumanJumpDistance", watch)

    def test_destinations_are_validated_before_teleporting(self):
        pick = body(COMPANION, "bool PickTrailPoint(")
        self.assertIn("ItoCompanionTrail::Rejection", pick)
        self.assertIn("HasFloorBelow", pick)
        self.assertIn("SceneView::IsInView", pick)
        floor = body(COMPANION, "bool HasFloorBelow(")
        self.assertIn("System::LineTraceSingle", floor)
        self.assertIn("FloorSection != Section", floor)

    def test_recovery_clears_motion_and_is_logged_once(self):
        move = body(COMPANION, "bool MoveTo(")
        for call in ("TeleportActor", "StopMovement()", "CleanupCurrentMovementTrail()", "ResetRotationWithTime(0.f)", "ItoLog::MarkTeleport"):
            self.assertIn(call, move)
        monitor = read(SCRIPTS / "ItoPlayerMonitorCapability.as")
        self.assertIn("!ItoLog::WasModTeleport(Player, 1.f)", monitor)
        invalid = body(COMPANION, "FString InvalidPhysicalState(")
        self.assertIn("AirborneLimit", invalid)
        self.assertIn("FallBelowHuman", invalid)

    def test_no_follow_or_recovery_while_an_assist_or_interaction_holds_the_companion(self):
        tick = body(COMPANION, "void TickActive(")
        self.assertLess(tick.index("ItoAssist::IsBusy()"), tick.index("Recover("))
        self.assertLess(tick.index("ItoAssist::IsBusy()"), tick.index("MoveTo("))
        reposition = body(COMPANION, "bool CanReposition(")
        self.assertIn("GetAttachParentActor() != nullptr", reposition)
        self.assertIn('GetAttributeObject(n"DoubleInteraction")', reposition)
        self.assertIn("IsInLoadingScreen", reposition)


class Lease:
    """Mirror of ItoAssist Acquire/Release/IsBusy."""

    def __init__(self):
        self.mechanism = None

    def acquire(self, mechanism):
        if self.mechanism is not None and self.mechanism != mechanism:
            return False
        self.mechanism = mechanism
        return True

    def release(self, mechanism):
        if self.mechanism == mechanism:
            self.mechanism = None

    def busy(self):
        return self.mechanism is not None


class LeaseTests(unittest.TestCase):
    def test_one_mechanism_at_a_time(self):
        lease = Lease()
        self.assertTrue(lease.acquire("hose"))
        self.assertFalse(lease.acquire("double"))
        lease.release("double")
        self.assertTrue(lease.busy())
        lease.release("hose")
        self.assertTrue(lease.acquire("double"))

    def test_script_matches_the_model(self):
        acquire = body(ASSIST, "bool Acquire(")
        self.assertIn("IsBusy() && State.Mechanism != Mechanism", acquire)
        self.assertIn("!ItoSolo::IsSessionActive()", acquire)
        self.assertIn("if (!Owns(Mechanism))", body(ASSIST, "void Release("))
        self.assertIn("if (!System::IsValid(State.Mechanism))", body(ASSIST, "bool IsBusy()"), "a mechanism unloaded by a checkpoint restart ends the task")

    def test_double_interaction_waits_while_the_companion_is_busy(self):
        text = added(DOUBLE)
        used = body(text, "private void ItoTakeOtherSide(")
        self.assertLess(used.index("ItoAssist::MakeRoomForJoin(this, Companion)"), used.index("ItoJoinCompanion("))
        self.assertIn("ItoAssist::ReportMechanism", used)

    def test_two_player_minigames_take_the_companion_on_the_second_seat(self):
        text = added(DOUBLE)
        used = body(text, "private void ItoTakeOtherSide(")
        self.assertLess(used.index("ItoMinigames::MinigameAt(this, Player)"), used.index("ItoSolo::ShouldAdapt"))
        self.assertNotIn("UMinigameComp", body(text, "FString ItoJoinOnRequest("), "the bypass request also joins a minigame")


GRAVITY_RANGE = (980.0, 4000.0)


def predicted_range(horizontal, vertical, gravity, height):
    """Mirror of ItoHoseAim::Range."""
    g = max(gravity, 1.0)
    disc = vertical * vertical - 2.0 * g * height
    if disc >= 0:
        return horizontal * (vertical + math.sqrt(disc)) / g, True
    return horizontal * max(vertical, 0.0) / g, False


def vertical_speed(direction_z, launch_force):
    """Mirror of ItoHoseAim::PlayerVerticalSpeed (LaunchedFromVacuumCapability.FinalizePlayerLaunch)."""
    vertical = direction_z * launch_force
    return vertical + 1000.0 if vertical < 150.0 else vertical


def stick_for(push, right, front):
    """Mirror of ItoHoseAim::StickFor."""
    side = sum(p * r for p, r in zip(push, right)) * (-1.0 if front else 1.0)
    return max(-1.0, min(1.0, side)), max(-1.0, min(1.0, push[2]))


def hose_force(stick, right, front, horizontal_max=3000.0, vertical_max=3000.0):
    """VacuumHoseActor.UpdateForces for one end."""
    sign = -1.0 if front else 1.0
    return tuple(r * stick[0] * horizontal_max * sign for r in right[:2]) + (stick[1] * vertical_max,)


class HoseAimTests(unittest.TestCase):
    # BP_VacuumHose_OilPit1 (LaunchForce 4000, LaunchMoveSpeed default 1700) and PlayerTrigger_OilPitTop, Vacuum_BP local
    # coordinates: about 2160 uu away and 860 uu above the hose root.
    NEEDED, HEIGHT, FORCE, SPEED = 2160.0, 860.0, 4000.0, 1700.0

    def test_range_grows_with_launch_pitch_so_the_feedback_sign_is_fixed(self):
        for gravity in GRAVITY_RANGE:
            ranges = [predicted_range(self.SPEED, vertical_speed(math.sin(math.radians(p)), self.FORCE), gravity, self.HEIGHT)[0]
                      for p in range(5, 80, 5)]
            self.assertEqual(ranges, sorted(ranges), gravity)

    def test_the_oil_pit_platform_is_reachable_by_the_real_launch_model(self):
        for gravity in GRAVITY_RANGE:
            reachable = [p for p in range(0, 80) if predicted_range(
                self.SPEED, vertical_speed(math.sin(math.radians(p)), self.FORCE), gravity, self.HEIGHT)[0] >= self.NEEDED]
            self.assertTrue(reachable, gravity)

    def test_flat_launches_get_the_engine_lift(self):
        self.assertEqual(vertical_speed(0.0, 4000.0), 1000.0)
        self.assertEqual(vertical_speed(0.5, 4000.0), 2000.0)

    def test_stick_reproduces_the_requested_push_at_either_end(self):
        right = (0.6, 0.8, 0.0)
        push = (0.3, 0.4, 0.5)
        for front in (True, False):
            force = hose_force(stick_for(push, right, front), right, front)
            self.assertGreater(sum(f * p for f, p in zip(force[:2], push[:2])), 0.0)
            self.assertGreater(force[2], 0.0)

    def test_script_mirrors_the_launch_code(self):
        self.assertIn("Vertical += 1000.f", body(HOSE, "float PlayerVerticalSpeed("))
        self.assertIn("(bFrontEnd ? -1.f : 1.f)", body(HOSE, "FVector2D StickFor("))
        steer = body(HOSE, "void Steer(")
        for token in ("LaunchMoveSpeed", "LaunchForce", "HumanGravity()", "DebrisLaunchForce", "LaunchPointOf(Hose, Exhaust)"):
            self.assertIn(token, steer)
        self.assertIn("Candidate.FrontLaunchLocation : Candidate.BackLaunchLocation", body(HOSE, "USceneComponent LaunchPointOf("))


class HoseSelectionTests(unittest.TestCase):
    def test_only_hoses_with_catalog_stages_and_a_controllable_exhaust_are_assisted(self):
        evaluate = body(HOSE, "UItoHoseCandidate Evaluate(")
        self.assertLess(evaluate.index("if (!bStaged)"), evaluate.index("if (!bAimable)"))
        self.assertIn('ItoSolo::ShouldAdapt(Candidate, "HoseAssist")', evaluate)
        self.assertNotIn("bTellOtherPlayerToEnter", evaluate)
        controllable = body(HOSE, "bool IsEndControllable(")
        for token in ("IsHoseStatic()", "Hose.bBossHose", "StaticRange.Min > 0", "StaticRange.Max < Hose.CollisionSpheres.Num()", "IsDisabledForAnyReason()"):
            self.assertIn(token, controllable)
        self.assertIn("EVacuumMode::Blow ? EVacuumMountLocation::Front : EVacuumMountLocation::Back", body(HOSE, "EVacuumMountLocation ExhaustOf("))

    def test_shooting_needs_the_human_on_the_intake_of_a_shooting_hose(self):
        evaluate = body(HOSE, "UItoHoseCandidate Evaluate(")
        self.assertIn("Shooting != nullptr && Shooting.ShootingNozzle == CandidateExhaust", evaluate)
        self.assertIn("RiderOf(Candidate, Opposite(CandidateExhaust)) != Player", evaluate)

    def test_targets_come_from_the_catalog_only(self):
        self.assertNotIn("RegisteredTarget", HOSE)
        self.assertNotIn("BP_Vacuum", HOSE)
        self.assertIn("ItoMechanisms::LevelActor(Candidate, Row.Target)", body(HOSE, "UItoHoseCandidate StageCandidate("))

    def test_companion_mounts_and_leaves_through_the_original_paths(self):
        mount = body(HOSE, "void MountCompanion(")
        self.assertIn("OnFrontTriggerActivated(Hose.FrontInteractionComp, Other)", mount)
        self.assertIn("OnBackTriggerActivated(Hose.BackInteractionComp, Other)", mount)
        start = body(HOSE, "bool StartTask(")
        self.assertLess(start.index("ItoAssist::Acquire"), start.index("MountCompanion()"))
        finish = body(HOSE, "void FinishTask(")
        self.assertIn('n"ThrownOffHose", EHazeActionState::Active', finish)
        self.assertIn("ItoAssist::Release", finish)
        self.assertIn("RestingHose = Finished", finish)
        self.assertNotIn("TeleportActor", HOSE)

    def test_cancel_death_and_walk_away_release_the_companion(self):
        update = body(HOSE, "void UpdateTask(")
        for reason in ("the human died", "the companion is gone", '"the companion did not mount the "', "TaskTimeout"):
            self.assertIn(reason, update)
        self.assertIn("human walked away from the intake", body(HOSE, "void TrackRide("))
        self.assertIn("human left the intake", body(HOSE, "void TrackShooting("))
        self.assertIn("FinishTask(", body(HOSE, "void OnDeactivated("))

    def test_stick_override_only_for_the_assisted_companion(self):
        text = added(CONTROL)
        self.assertIn("if (Hose.bItoAssistSteering && ItoSolo::IsCompanion(Player))", text)
        self.assertEqual(removed(CONTROL), [])

    def test_airflow_ignores_the_companion_in_every_entry(self):
        text = added(HOSE_ACTOR)
        self.assertEqual(text.count("if (ItoKeepsCompanionOut(OtherActor))"), 4)
        guard = body(text, "private bool ItoKeepsCompanionOut(")
        self.assertIn("ItoSolo::IsCompanion(Player)", guard)
        self.assertIn('"CompanionHazardGuard"', guard)
        self.assertEqual(removed(HOSE_ACTOR), [])

    def test_capabilities_are_registered_by_name_to_avoid_import_cycles(self):
        text = added(PLAYER)
        self.assertIn('AddCapability(n"ItoHoseAssistCapability")', text)
        self.assertIn('AddCapability(n"ItoCoopBypassCapability")', text)
        self.assertNotIn("import ItTakesOne.ItoHoseAssist", text)
        self.assertNotIn("ItoHoseAssist", added(HOSE_ACTOR))


class Cables:
    def __init__(self):
        self.active_player = None
        self.held = False
        self.electrified = None


class Circuit:
    """VacuumGeneratorFrayedCableCharge with the solo bridge, at the end of each cable segment."""

    def __init__(self, connections, solo):
        self.cables = [Cables() for _ in range(connections)]
        self.solo = solo
        self.index = 0
        self.events = []
        self.previous = None

    def bridges(self):
        return self.solo

    def pass_through(self, cable):
        if cable.active_player is None and self.solo:
            cable.electrified = None
            self.events.append(("bridged", self.index))
            return
        cable.electrified = cable.active_player
        cable.active_player = None
        self.events.append(("electrified", cable.electrified))

    def release(self, cable):
        if cable.electrified is not None:
            self.events.append(("released", cable.electrified))
        cable.electrified = None

    def run(self):
        while True:
            if self.index >= len(self.cables):
                self.events.append(("end",))
                if self.previous is not None:
                    self.release(self.previous)
                return
            target = self.cables[self.index]
            if target.held or self.bridges():
                if self.previous is not None:
                    self.release(self.previous)
                self.previous = target
                self.pass_through(target)
                self.index += 1
            else:
                self.events.append(("disrupted", self.index))
                return


class FrayedCableTests(unittest.TestCase):
    def test_solo_completes_through_the_original_route(self):
        circuit = Circuit(3, solo=True)
        circuit.run()
        self.assertEqual(circuit.events[-1], ("end",))
        self.assertEqual([e for e in circuit.events if e[0] == "bridged"], [("bridged", 0), ("bridged", 1), ("bridged", 2)])

    def test_human_holding_a_connection_is_released_by_the_next_one(self):
        circuit = Circuit(3, solo=True)
        circuit.cables[1].active_player, circuit.cables[1].held = "human", True
        circuit.run()
        self.assertIn(("electrified", "human"), circuit.events)
        self.assertIn(("released", "human"), circuit.events)
        self.assertEqual(circuit.events[-1], ("end",))

    def test_coop_still_needs_every_connection_held(self):
        circuit = Circuit(3, solo=False)
        circuit.run()
        self.assertEqual(circuit.events, [("disrupted", 0)])

    def test_patches_are_additive_gated_and_null_safe(self):
        charge = added(CHARGE)
        self.assertIn("else if (ItoBridgesConnection())", charge)
        self.assertIn('ItoSolo::ShouldAdapt(TargetFrayedCables, "FrayedCableBridge")', body(charge, "bool ItoBridgesConnection("))
        self.assertEqual(removed(CHARGE), [])
        cables = added(CABLES)
        self.assertIn('ActivePlayer == nullptr && ItoSolo::ShouldAdapt(this, "FrayedCableBridge")', cables)
        self.assertIn("if (ElectrifiedPlayer == nullptr)", cables)
        self.assertEqual(removed(CABLES), [])


class BypassTests(unittest.TestCase):
    def test_only_an_explicit_held_chord_requests_it(self):
        tick = body(BYPASS, "void TickActive(")
        self.assertIn("IsActioning(ActionNames::FindOtherPlayer)", tick)
        self.assertIn("IsActioning(ActionNames::MovementCrouch)", tick)
        self.assertIn("CVar_ItoCoopBypassHold.GetInt()", tick)
        self.assertIn("ItoSolo::IsHuman(Player)", body(BYPASS, "EHazeNetworkActivation ShouldActivate("))
        template = read(MOD / "templates" / "ItoBuildConfig.as.in")
        self.assertIn('CVar_ItoCoopBypassHold("ItTakesOne.CoopBypassHold", 3', template)

    def test_unknown_situations_are_refused_and_logged(self):
        handle = body(BYPASS, "void HandleRequest(")
        self.assertIn("refused, no safe strategy here", handle)
        self.assertIn("RecentMechanisms()", handle)

    def test_no_completion_progression_or_checkpoint_calls(self):
        code = re.sub(r'"[^"\n]*"', '""', BYPASS)
        for forbidden in ("Broadcast(", "Complete", "Checkpoint", "Progress", "KillPlayer", "RespawnPlayer", "SetActorHiddenInGame", "LoadLevel"):
            self.assertNotIn(forbidden, code)

    def test_double_interaction_join_on_request_reuses_the_original_path(self):
        text = added(DOUBLE)
        request = body(text, "FString ItoJoinOnRequest(")
        self.assertIn("ItoSolo::IsHuman(Human)", request)
        self.assertIn("ItoJoinCompanion(", request)
        self.assertIn("OnInteractionUsed(CompanionInteraction, Companion)", body(text, "private void ItoJoinCompanion("))

    def test_a_minigame_starter_inside_an_entry_area_seats_the_companion_as_a_minigame(self):
        text = added(DOUBLE)
        used = body(text, "private void ItoTakeOtherSide(")
        minigame = used.index("ItoMinigames::MinigameAt(this, Player)")
        adapt = used.index('ItoSolo::ShouldAdapt(this, "DoubleInteraction")')
        self.assertLess(minigame, adapt)
        self.assertIn("ItoJoinMinigame(UsedInteraction, Player, Minigame);", used[minigame:adapt])
        finder = body(read(SCRIPTS / "ItoMinigames.as"), "UActorComponent MinigameAt(")
        self.assertIn("Component.Owner == StartActor", finder)
        self.assertIn("Registry.Areas[Index].IsOverlappingActor(Human)", finder)

    def test_minigames_register_only_in_a_solo_session(self):
        minigame = added("Vino/MinigameScore/MinigameComp.as")
        self.assertIn("if (ItoSolo::IsSessionActive())\n\t\t{\n\t\t\tItoMinigames::Register(this);\n\t\t\tItoMinigames::RegisterAreas(this, EnterMinigameAreaVolumes);", minigame)
        self.assertEqual(removed("Vino/MinigameScore/MinigameComp.as"), [])
        registry = read(SCRIPTS / "ItoMinigames.as")
        imports = [line for line in registry.splitlines() if line.startswith("import ")]
        self.assertEqual(imports, ["import ItTakesOne.ItoLog;", "import ItTakesOne.ItoSolo;"])


class CompanionDeathTests(unittest.TestCase):
    def test_scripted_kills_are_blocked_only_while_companion(self):
        activated = body(COMPANION, "void OnActivated(")
        deactivated = body(COMPANION, "void OnDeactivated(")
        self.assertIn('Player.BlockCapabilities(n"CanDie", this);', activated)
        self.assertIn('Player.UnblockCapabilities(n"CanDie", this);', deactivated)
        self.assertIn("ItoSolo::IsCompanion(Player)", body(COMPANION, "EHazeNetworkActivation ShouldActivate("))
        self.assertNotIn("GodMode", COMPANION)


def boss_hose_role(human_end, free_rider, free_enabled, boss, stunned, shooting_end):
    """Mirror of ItoHoseAssistCapability::EvaluateBoss: the end the companion takes and how, or None."""
    if human_end not in ("intake", "exhaust") or free_rider or not free_enabled or not boss or stunned:
        return None
    if human_end == "intake":
        return "shoot" if shooting_end == "exhaust" else None
    return "intake"


class VacuumBossHoseTests(unittest.TestCase):
    def test_the_companion_takes_the_end_the_human_leaves_free(self):
        self.assertEqual(boss_hose_role("intake", False, True, True, False, "exhaust"), "shoot")
        self.assertEqual(boss_hose_role("exhaust", False, True, True, False, "exhaust"), "intake")

    def test_nothing_starts_outside_a_bomb_round(self):
        self.assertIsNone(boss_hose_role(None, False, True, True, False, "exhaust"))
        self.assertIsNone(boss_hose_role("intake", True, True, True, False, "exhaust"))
        self.assertIsNone(boss_hose_role("intake", False, False, True, False, "exhaust"))
        self.assertIsNone(boss_hose_role("intake", False, True, False, False, "exhaust"))
        self.assertIsNone(boss_hose_role("intake", False, True, True, True, "exhaust"))
        self.assertIsNone(boss_hose_role("intake", False, True, True, False, "intake"))

    def test_boss_hoses_skip_the_catalog_and_the_resting_rule(self):
        evaluate = body(HOSE, "UItoHoseCandidate Evaluate(")
        self.assertLess(evaluate.index("Candidate.bBossHose"), evaluate.index("ItoMechanisms::FindHose"))
        boss = body(HOSE, "void EvaluateBoss(")
        self.assertNotIn("RestingHose", boss)
        self.assertIn('ItoSolo::ShouldAdapt(Candidate, "HoseAssist")', boss)
        self.assertIn('ItoAssist::ReportMechanism(Candidate, "BossHose", "HoseAssist"', boss)
        self.assertIn("Shooting.ShootingNozzle != BossExhaust", boss)
        self.assertIn("Boss.bStunned", boss)
        controllable = body(HOSE, "bool IsEndControllable(")
        self.assertLess(controllable.index("IsHoseStatic()"), controllable.index("Hose.bBossHose"))
        self.assertIn("return !Hose.BackInteractionComp.IsDisabledForAnyReason();", controllable[controllable.index("Hose.bBossHose"):])
        self.assertIn("if (Hose != nullptr)\n\t\t\t\treturn;", body(HOSE, "void LookForTask("))

    def test_the_exhaust_aims_at_the_boss_body_with_the_shooting_task(self):
        shooting = body(HOSE, "void StartBossShooting(")
        self.assertIn('Stage.Row.Source = "Receiver"', shooting)
        self.assertIn("Boss.CollisionBox.WorldLocation", shooting)
        self.assertIn("StartTask(Stage", shooting)
        self.assertIn("ObjectivePoint(TargetActor)", body(HOSE, "void TrackShooting("))
        self.assertIn("Boss.CollisionBox.WorldLocation", body(HOSE, "FVector ObjectivePoint("))
        boss = body(HOSE, "void EvaluateBoss(")
        self.assertIn("if (bHumanAtIntake)\n\t\t\tStartBossShooting(Candidate, Boss, BossExhaust);\n\t\telse\n\t\t\tStartFeed(", boss,
                      "both directions are automatic: the human at the exhaust gets the intake fed, no D-pad needed")
        self.assertNotIn("StartBossIntake", HOSE)

    def test_the_intake_feeds_one_landed_object_at_a_time(self):
        feed = body(HOSE, "bool StartFeed(")
        self.assertIn('ItoAssist::Acquire(Candidate, "HoseFeed"', feed)
        self.assertNotIn("EItoAssistMode::Hold", feed, "an automatic task, not a hold waiting for the D-pad")
        self.assertLess(feed.index("ItoAssist::Acquire"), feed.index("MountCompanion()"))
        feedable = body(HOSE, "bool IsFeedable(")
        for needle in ("Vacuumable.bAffectedByVacuum", "Vacuumable.bCanEnterVacuum", "Loose.IsActorDisabled()", "Bomb.bLanded && !Bomb.bGoingThroughHose && !Bomb.bShot && !Bomb.bDestroyed",
                       "Weight.bLanded && !Weight.bShotFromHose && !Weight.bTargetHit"):
            self.assertIn(needle, feedable)
        pick = body(HOSE, "AActor PickFeedObject(")
        self.assertIn("if (Hose.bBossHose)\n\t\t\tGameplay::GetAllActorsOfClass(AVacuumBossBomb::StaticClass(), Found);", pick)
        self.assertIn("IsSkipped(Actor)", pick)
        track = body(HOSE, "void TrackFeed(")
        self.assertIn("if (RiderOf(Hose, Opposite(Exhaust)) != Player)", track, "the task ends when the human leaves the exhaust")
        self.assertIn("!Vacuumable.bAffectedByVacuum", track, "taken by the hose's own suction, never moved by the script")
        self.assertIn("Now - FeedSince > FeedTimeout", track)
        self.assertIn("PinForward = ToTarget.GetSafeNormal();", track)
        code = re.sub(r'"[^"\n]*"', '""', body(HOSE, "void TrackFeed("))
        for forbidden in ("SetActorLocation", "TeleportActor", "bGoingThroughHose =", "bAffectedByVacuum ="):
            self.assertNotIn(forbidden, code)

    def test_rounds_end_with_the_level_and_never_touch_boss_health(self):
        update = body(HOSE, "void UpdateTask(")
        self.assertIn("IsBossRoundOver()", update)
        over = body(HOSE, "bool IsBossRoundOver(")
        self.assertIn("return RiderOf(Hose, Exhaust) == nullptr && !ItoHoseAim::IsEndControllable(Hose, Exhaust);", over)
        self.assertIn("Boss == nullptr || Boss.bStunned", over)

        def round_over(stunned, rider, controllable):
            return stunned or (rider is None and not controllable)
        # Log 024: mounting disables the end's interaction ("FrontSeatOccupied"); the task ended after 0 s each round.
        self.assertFalse(round_over(False, "companion", False))
        self.assertFalse(round_over(False, None, True), "walking to a free end")
        self.assertTrue(round_over(False, None, False), "the level threw the riders off and disabled the ends")
        self.assertTrue(round_over(True, "companion", False))
        code = re.sub(r'"[^"\n]*"', '""', HOSE)
        for forbidden in ("NetTakeDamage(", "CurrentBossHealth", "StunBoss(", "ThrowPlayersOffOfHose(", "EnableInteraction(", "TeleportActor"):
            self.assertNotIn(forbidden, code)


def tier_of(adaptation):
    """Mirror of ItoSolo::TierOf."""
    if adaptation in ("DoubleInteraction", "BothPlayerTrigger", "CompanionHazardGuard"):
        return "generic"
    if adaptation in ("HoseAssist", "FrayedCableBridge", "GroundPoundButton", "VerticalVacuumRow", "WeaponAssist"):
        return "family"
    return "puzzle"


class TierTests(unittest.TestCase):
    def test_tiers(self):
        self.assertEqual(tier_of("DoubleInteraction"), "generic")
        self.assertEqual(tier_of("HoseAssist"), "family")
        self.assertEqual(tier_of("VacuumBossEyes"), "puzzle")
        for name, tier in (("DoubleInteraction", "Generic"), ("HoseAssist", "Family")):
            self.assertRegex(body(SOLO, "EItoAdapterTier TierOf("), rf'"{name}"[^;]*\n\s*return EItoAdapterTier::{tier};')

    def test_generic_adapters_skip_the_scope_gate_but_never_the_session_gate(self):
        adapt = body(SOLO, "bool ShouldAdapt(")
        self.assertLess(adapt.index("!IsSessionActive()"), adapt.index("AutoCompanion"))
        self.assertIn("return ShouldAdaptOnRequest(Object, Adaptation);", adapt)
        request = body(SOLO, "bool ShouldAdaptOnRequest(")
        self.assertLess(request.index("!IsSessionActive()"), request.index("EItoAdapterTier::Generic"))
        self.assertNotIn("AutoCompanion", request)
        self.assertIn("Network::IsNetworked()", body(SOLO, "bool IsSessionActive()"))


class InventoryTests(unittest.TestCase):
    def test_families_hierarchy_and_chapters_from_a_synthetic_tree(self):
        with isolated_dir("inventory") as root:
            scripts = root / "Nuts" / "Script"
            (scripts / "Vino" / "Interactions").mkdir(parents=True)
            (scripts / "Cake" / "LevelSpecific" / "Garden").mkdir(parents=True)
            (scripts / "ItTakesOne").mkdir(parents=True)
            (scripts / "Vino" / "Interactions" / "DoubleInteractionActor.as").write_text(
                "class ADoubleInteractionActor : AHazeActor\n{\n}\n", encoding="utf-8")
            (scripts / "Cake" / "LevelSpecific" / "Garden" / "Gate.as").write_text(
                "import Vino.Interactions.DoubleInteractionActor;\nclass AGate : ADoubleInteractionActor\n{\n"
                "\tTPerPlayer<bool> Ready;\n\t// .OtherPlayer in a comment does not count\n}\n"
                "class AGateChild : AGate\n{\n}\n", encoding="utf-8")
            (scripts / "ItTakesOne" / "ItoSolo.as").write_text("class UMod : UObject { DoubleInteract }\n", encoding="utf-8")
            inventory = coop_inventory.scan(scripts)
            self.assertEqual(inventory.files, 2)
            self.assertEqual(coop_inventory.descendants(inventory, "ADoubleInteractionActor"), ["AGate", "AGateChild"])
            self.assertEqual(inventory.family_files["Per-player state"], {"Cake/LevelSpecific/Garden/Gate.as"})
            self.assertEqual(inventory.family_files["Partner-dependent logic"], set())
            text = coop_inventory.report(inventory)
            self.assertIn("| Garden |", text)
            self.assertIn("| Simultaneous interaction | 2 | ADoubleInteractionActor | 2 | DoubleInteraction | generic |", text)


if __name__ == "__main__":
    unittest.main()
