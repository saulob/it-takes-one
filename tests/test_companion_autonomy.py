"""Companion autonomy: walking follow, the Shed blockers of session 018 (weather vane, piston launcher, its button) and
the task arbitration that keeps one owner of the companion.

Python mirrors reproduce the scripts' decisions; script checks pin them in the AngelScript. They do not prove engine
behavior, which is validated manually in game.
"""
import math
import re
import unittest

from helpers import REAL_GAME, ROOT

import mechanism_catalog as mc

SCRIPTS = ROOT / "mod" / "Script" / "ItTakesOne"
COMPANION = (SCRIPTS / "ItoCompanionCapability.as").read_text(encoding="utf-8")
MOVE = (SCRIPTS / "ItoCompanionMove.as").read_text(encoding="utf-8")
LIFT = (SCRIPTS / "ItoPistonLift.as").read_text(encoding="utf-8")
HOSE = (SCRIPTS / "ItoHoseAssist.as").read_text(encoding="utf-8")
MECHANISMS = (SCRIPTS / "ItoMechanisms.as").read_text(encoding="utf-8")
SOLO = (SCRIPTS / "ItoSolo.as").read_text(encoding="utf-8")
PLAYER_DIFF = (ROOT / "mod" / "patches" / "Vino" / "Characters" / "PlayerCharacter.as.diff").read_text(encoding="utf-8")
VACUUM = "Nuts/Content/Maps/Shed/Vacuum/Vacuum_BP.umap"


def body(text, signature):
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


def constant(text, name):
    match = re.search(rf"const (?:float|int) {name} = ([\d.]+)f?;", text)
    assert match, name
    return float(match.group(1))


_LEVEL = None


def vacuum_level():
    global _LEVEL
    if _LEVEL is None:
        import ue_assets
        paks = sorted((REAL_GAME / mc.PAK_DIR).glob("*.pak"))
        header, exports = ue_assets.read_asset(paks, VACUUM)
        package = ue_assets.Package(header, exports)
        level = mc.analyze(package, VACUUM, mc.script_broadcasts(REAL_GAME / "Nuts" / "Script"))
        _LEVEL = (package, level)
    return _LEVEL


def needs_game(test):
    def wrapper(self):
        if not (REAL_GAME / mc.PAK_DIR).is_dir():
            self.skipTest("game not installed")
        return test(self)
    wrapper.__name__ = test.__name__
    return wrapper


# ---------------------------------------------------------------- follow mirror

class Follower:
    """ItoCompanionCapability.FollowHuman with its path, hysteresis, jump and stuck rules."""

    def __init__(self, near=450.0):
        self.near = min(max(near, 200.0), 2000.0)
        self.stop = constant(COMPANION, "StopFraction")
        self.reached = constant(COMPANION, "WaypointReached")
        self.step = constant(COMPANION, "StepHeight")
        self.reach = constant(COMPANION, "JumpReach")
        self.gap_reach = constant(COMPANION, "GapReach")
        self.edge = constant(COMPANION, "EdgeProbe")
        self.gaps = []
        self.sprint = constant(COMPANION, "SprintDistance")
        self.walking = False
        self.index = 0
        self.path = []
        self.jumps = []

    def tick(self, me, human):
        offset = (human[0] - me[0], human[1] - me[1], human[2] - me[2])
        distance = math.hypot(offset[0], offset[1])
        if not self.walking:
            if distance < self.near and abs(offset[2]) < 700.0:
                return None
            self.walking = True
            self.index = min(range(len(self.path)), key=lambda i: math.dist(self.path[i][0], me), default=len(self.path))
        elif distance < self.near * self.stop and abs(offset[2]) < self.step * 3:
            self.walking = False
            return None
        while self.index < len(self.path):
            point = self.path[self.index][0]
            if math.hypot(point[0] - me[0], point[1] - me[1]) > self.reached or abs(point[2] - me[2]) > self.step * 2:
                break
            self.index += 1
        target, jumped = (self.path[self.index] if self.index < len(self.path) else (human, False))
        rise = target[2] - me[2]
        away = math.hypot(target[0] - me[0], target[1] - me[1])
        step = rise >= self.step and away <= self.reach
        edge_ahead = any(low <= me[0] + self.edge <= high for low, high in self.gaps)
        if step or (jumped and self.edge < away <= self.gap_reach and edge_ahead):
            self.jumps.append(rise)
        return target, distance > self.sprint


class FollowTests(unittest.TestCase):
    def test_default_near_distance_is_short_and_fixed(self):
        import json
        settings = json.loads((ROOT / "config" / "profiles.json").read_text(encoding="utf-8"))["defaults"]["settings"]
        self.assertNotIn("companion_near", settings)
        self.assertEqual(settings["companion_follow"], 3000, "the far regroup distance stays")
        self.assertIn("return float(ItoConfig::AwayDistanceReference);", COMPANION)

    def test_hysteresis_starts_past_near_and_stops_well_inside_it(self):
        follower = Follower()
        self.assertIsNone(follower.tick((0, 0, 0), (440, 0, 0)), "inside the near distance the idle companion stays put")
        self.assertIsNotNone(follower.tick((0, 0, 0), (460, 0, 0)))
        self.assertIsNotNone(follower.tick((0, 0, 0), (400, 0, 0)), "still walking until two thirds of it")
        self.assertIsNone(follower.tick((0, 0, 0), (250, 0, 0)))
        self.assertIsNone(follower.tick((0, 0, 0), (440, 0, 0)), "and it does not restart for small moves")

    def test_it_walks_the_humans_path_round_a_corner(self):
        follower = Follower()
        follower.path = [((x, 0, 0), False) for x in range(0, 1300, 120)] + [((1200, y, 0), False) for y in range(120, 1300, 120)]
        me = (0.0, 0.0, 0.0)
        target, _ = follower.tick(me, (1200, 1200, 0))
        self.assertLess(math.dist(target, me), 200, "the next breadcrumb, not a straight line through the wall")
        for _ in range(60):
            target, _ = follower.tick(me, (1200, 1200, 0)) or (None, None)
            if target is None:
                break
            step = (target[0] - me[0], target[1] - me[1])
            length = math.hypot(*step) or 1
            me = (me[0] + step[0] / length * 100, me[1] + step[1] / length * 100, 0.0)
        self.assertLess(math.dist(me, (1200, 1200, 0)), 450)
        self.assertEqual(follower.jumps, [], "a flat path needs no jump")

    def test_a_flat_or_downward_human_jump_is_not_copied(self):
        for drop in (0.0, -21.0, -29.0, -93.0):
            follower = Follower()
            follower.path = [((200, 0, drop), True), ((320, 0, drop), True), ((440, 0, drop), True)]
            follower.tick((0, 0, 0), (900, 0, drop))
            self.assertEqual(follower.jumps, [], "walking gets there")

    def test_a_gap_the_human_jumped_is_jumped(self):
        follower = Follower()
        follower.gaps = [(50, 400)]
        follower.path = [((600, 0, 0), True)]
        follower.tick((0, 0, 0), (900, 0, 0))
        self.assertEqual(len(follower.jumps), 1)

    def test_jumps_only_where_the_human_did_or_where_a_step_is_too_high(self):
        follower = Follower()
        follower.path = [((100, 0, 0), False), ((220, 0, 30), False), ((340, 0, 150), False), ((460, 0, 150), True)]
        follower.tick((0, 0, 0), (900, 0, 150))
        self.assertEqual(follower.jumps, [], "30 uu is a step the character climbs")
        follower.tick((230, 0, 30), (900, 0, 150))
        self.assertEqual(len(follower.jumps), 1, "120 uu above needs a jump")
        follower.tick((335, 0, 150), (900, 0, 150))
        self.assertEqual(len(follower.jumps), 1, "the human hopped there, but walking gets there")
        attempts = body(COMPANION, "void TryJump(")
        self.assertIn("if (Now - JumpedAt < (ItoMoleChase::IsRunning() ? ChaseJumpCooldown : JumpCooldown))", attempts)
        self.assertIn("if (JumpAttempts >= JumpsPerPoint)", attempts)
        self.assertIn("ItoAssist::Now() - HumanAirSince >= JumpAirTime", body(COMPANION, "void RecordPath("))

    def test_sprints_only_when_far(self):
        follower = Follower()
        self.assertFalse(follower.tick((0, 0, 0), (800, 0, 0))[1])
        self.assertTrue(follower.tick((0, 0, 0), (1500, 0, 0))[1])

    def test_movement_goes_through_the_original_input_and_jump_paths(self):
        tick = body(MOVE, "void TickActive(")
        self.assertIn("Player.SetCapabilityAttributeVector(AttributeVectorNames::MovementDirection, Direction);", tick)
        self.assertIn("default TickGroup = ECapabilityTickGroups::Input;", MOVE)
        self.assertIn("default TickGroupOrder = 110;", MOVE, "after MovementDirectionInputCapability, like the original auto move at 101")
        for tag in ("CapabilityTags::Input", "CapabilityTags::StickInput", "CapabilityTags::MovementInput"):
            self.assertIn(f"default CapabilityTags.Add({tag});", MOVE, "gameplay blocking movement input blocks it too")
        jump = body(MOVE, "void StepJump(")
        self.assertIn('Player.SetCapabilityActionState(n"ForceJump", EHazeActionState::Active);', jump)
        self.assertIn("Player.SetCapabilityActionState(ActionNames::MovementJump, EHazeActionState::Active);", jump)
        self.assertIn("JumpBuffer.RegisterJump();", jump, "the air jump takes a buffered press as the original wall jump does")
        self.assertIn("ForceSprint(Player, this);", MOVE)
        self.assertIn("ClearForceSprint(Player, this);", MOVE)
        self.assertNotIn("TeleportActor", MOVE)
        self.assertNotIn("Dash", body(MOVE, "class UItoCompanionMoveCapability"), "scripted dash presses are not seen (log 016); no dash")

    def test_follow_stops_for_tasks_recall_and_interactions(self):
        tick = body(COMPANION, "void TickActive(")
        self.assertIn('StopWalking(bBusy ? "task " + ItoAssist::Describe() : "repositioning not allowed now", bBusy ? "Task" : "Wait");', tick)
        self.assertIn('StopWalking("a companion recall is pending", "Recall");', body(COMPANION, "void FollowHuman("))
        self.assertIn("if (ItoCompanionMove::IsMoving() && !ItoCompanionMove::IsMoving(FollowOwner))", body(COMPANION, "void FollowHuman("),
                      "a task's approach is never overridden by follow")
        self.assertIn('if (ItoControl::HeldMechanism(Player, GetAttributeObject(n"DoubleInteraction")) != nullptr)', body(COMPANION, "bool CanReposition("))
        self.assertIn("if (State == nullptr || State.Owner != Owner)", body(MOVE, "void Release("), "only the owner ends an intent")

    def test_stuck_jumps_once_then_regroups_through_the_validated_teleport(self):
        stuck = body(COMPANION, "void WatchProgress(")
        self.assertLess(stuck.index("TryJump(Serial, true"), stuck.index("MoveTo(Target"))
        self.assertIn("Serial != StuckSerial && IsBlockedAhead(", stuck, "only one jump per point, and only against an obstacle")
        self.assertIn("if (!PickTrailPoint(Human, Target, false) && !FindMeetingPoint(Human, Target, Why))", stuck)
        self.assertLess(constant(COMPANION, "StuckJump"), constant(COMPANION, "StuckRegroup"))
        self.assertIn("FarTimeBeforeTeleport", COMPANION, "beyond the follow distance the regroup teleport stays the last resort")

    def test_idle_companion_without_a_task_stands_and_logs_its_mode_once(self):
        mode = body(COMPANION, "void SetFollowMode(")
        self.assertIn("if (NewMode == Mode)\n\t\t\treturn;", mode)
        self.assertIn('SetFollowMode("Idle", "within " + int(Near) + " uu of the human");', COMPANION)
        self.assertIn("if (!ItoSolo::IsCompanion(Player) || MoveComp == nullptr || !ItoCompanionMove::IsMoving())", MOVE)

    def test_registered_on_both_characters(self):
        self.assertIn("+		AddCapability(UItoCompanionMoveCapability::StaticClass());", PLAYER_DIFF)
        self.assertIn("+import ItTakesOne.ItoCompanionMove;", PLAYER_DIFF)


# ---------------------------------------------------------------- piston launcher and its button

class PistonLiftTests(unittest.TestCase):
    def test_button_actions_are_derived_from_the_level_events(self):
        level = mc.Level("/Game/Maps/Test/Test_BP")
        level.actors = {name: mc.Placed(name, cls, (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), {}) for name, cls in
                        (("Button_A", "BP_GroundPoundButton_C"), ("Lift_B", "BP_PistonLauncher_C"), ("Lamp_C", "Light"))}
        level.events = [mc.Event("Button_A", "OnButtonGroundPoundStarted", "BndEvt_A", [mc.Effect("Lift_B", "call", "ActivatePiston"),
                                                                                       mc.Effect("Lamp_C", "call", "PostEvent"),
                                                                                       mc.Effect("Lift_B", "call", "IsActive")]),
                        mc.Event("Lift_B", "OnPlayerEnter", "BndEvt_B", [mc.Effect("Button_A", "call", "EnableButton")])]
        self.assertEqual(mc.button_actions(level), [("Button_A", "Lift_B", "ActivatePiston")], "presentation, queries and non-button events are left out")
        text = mc.render(mc.Catalog("x", actions=[(level.package, "Button_A", "Lift_B", "ActivatePiston")]))
        self.assertIn('Rows.Add(ActionRow("/Game/Maps/Test/Test_BP", "Button_A", "Lift_B", "ActivatePiston"));', text)
        self.assertIn("void ButtonActions(TArray<FItoButtonActionRow>& Rows)", mc.render(mc.Catalog("x")))

    @needs_game
    def test_the_real_launcher_button_is_found_from_the_level(self):
        _package, level = vacuum_level()
        actions = mc.button_actions(level)
        self.assertIn(("BP_GroundPoundButton6_17", "BP_PistonLauncher_2", "ActivatePiston"), actions)
        lifts = [a for a in actions if a[2] == "ActivatePiston"]
        self.assertEqual(lifts, [("BP_GroundPoundButton6_17", "BP_PistonLauncher_2", "ActivatePiston")])
        button = level.actors["BP_GroundPoundButton6_17"]
        piston = level.actors["BP_PistonLauncher_2"]
        self.assertLess(math.dist(button.location, piston.location), 1500, "close enough to walk between")
        self.assertIs(button.values.get("bResetAutomatically"), True, "it resets: one press, one lift")

    def test_the_lift_starts_only_while_the_human_waits_on_the_piston(self):
        tick = body(LIFT, "void TickActive(")
        self.assertIn("if (Now - StandingSince >= SettleTime && Now - PressedAt >= RepeatDelay && !Under.LaunchTimeLike.IsPlaying())", tick)
        start = body(LIFT, "void TryPress(")
        self.assertIn('ItoMechanisms::ButtonCalling(ItoMechanisms::PackageOf(Piston), Piston.Name.ToString(), "ActivatePiston")', start)
        self.assertIn('ItoSolo::ShouldAdapt(Piston, "PistonLift")', start)
        self.assertIn("ItoConfig::IsOn(ItoConfig::AutoCompanion)", start)
        self.assertIn("ItoPistonLift::PistonUnder(Companion) == Piston", start, "never while the companion stands on the piston itself")
        self.assertIn("Button.ItoCanBePressedForCompanion()", start)
        self.assertIn('"PistonLift"', SOLO)
        self.assertIn("return Cast<APistonLauncher>(Movement.DownHit.Actor);", body(LIFT, "APistonLauncher PistonUnder("))

    def test_the_press_goes_through_the_pound_path_and_leaves_the_companion_free(self):
        press = body(LIFT, "void TryPress(")
        self.assertIn("Button.ItoPressForCompanion(Companion)", press)
        self.assertNotIn("Acquire(", LIFT, "the companion stays free to hold the hose")
        self.assertNotIn("TeleportActor", LIFT)
        self.assertNotIn("MoveToward", LIFT)
        self.assertNotIn("ResetAfterTime", LIFT, "the button's duration is the original")
        self.assertIn("if (!IsHoseReady() && Now - StandingSince < HoseWait)", press)
        self.assertLessEqual(constant(LIFT, "HoseWait"), 5.0, "the human never waits long")
        self.assertIn("+		AddCapability(n\"ItoPistonLiftCapability\");", PLAYER_DIFF)

    def test_the_hose_counts_an_intake_above_the_piston_as_reachable(self):
        intent = body(HOSE, "bool HasIntent(")
        self.assertIn("ItoPistonLift::PistonUnder(Player) != nullptr", intent)
        self.assertIn("Rise < ItoPistonLift::LiftHeight + EngageHeight", intent)
        # Level geometry of the launcher: intake 1220 uu away and 886 uu above the piston, lift 800.
        self.assertTrue(886 < constant(LIFT, "LiftHeight") + constant(HOSE, "EngageHeight"))
        self.assertTrue(1220 < constant(HOSE, "EngageDistance"))

    def test_the_button_catalog_lookup_reads_the_generated_rows(self):
        self.assertIn("ItoMechanismCatalog::ButtonActions(State.Actions);", MECHANISMS)
        self.assertIn("if (Row.Level == Level && Row.Target == Target && Row.Method == Method)", body(MECHANISMS, "FString ButtonCalling("))


# ---------------------------------------------------------------- weather vane

class WeatherVaneTests(unittest.TestCase):
    @needs_game
    def test_the_hose_that_turns_the_chandelier_is_found_from_the_geometry(self):
        package, level = vacuum_level()
        ends = mc.hose_ends(package, level)
        chandelier = next(a for a in level.actors.values() if "Chandelier" in a.cls)
        reach = constant(HOSE, "VaneHoseReach")
        found = []
        for name, pair in ends.items():
            hose = mc.hose_of(level, level.actors[name])
            exhaust = mc.EXHAUST[hose.mode]
            if exhaust not in hose.movable:
                continue
            origin, forward = pair[exhaust]
            to = [c - o for c, o in zip(chandelier.location, origin)]
            distance = math.sqrt(sum(v * v for v in to))
            if distance < reach and sum(f * v / distance for f, v in zip(forward, to)) > 0.5:
                found.append(name)
        self.assertEqual(found, ["BP_VacuumHose_WeatherVane"], "its back end blows at the chandelier, as at 28:22 in the walkthrough")
        catalog_hoses, stages, _pairs = mc.derive(level, ends)
        self.assertFalse([s for s in stages if s.hose == "BP_VacuumHose_WeatherVane"], "no launch stage: it does not launch the player")

    @needs_game
    def test_four_vanes_ring_the_chandelier_and_one_faces_the_hose_at_start(self):
        _package, level = vacuum_level()
        chandelier = next(a for a in level.actors.values() if "Chandelier" in a.cls)
        reach = constant(HOSE, "VaneReach") + 300.0
        vanes = [a for a in level.actors.values() if "VacuumableActor" in a.cls and math.dist(a.location[:2], chandelier.location[:2]) < reach]
        self.assertEqual(len(vanes), 4)
        # The level marks a vane as affected while its yaw is within [-95, 15] (Check Weather Vane Validity).
        facing = [a for a in vanes if -95.0 <= math.degrees(math.atan2(a.forward[1], a.forward[0])) <= 15.0]
        self.assertGreaterEqual(len(facing), 1)

    def test_the_task_blows_valid_vanes_while_the_human_crosses(self):
        look = body(HOSE, "void LookForVane(")
        self.assertIn('ItoSolo::ShouldAdapt(Found, "WeatherVane")', look)
        self.assertIn('ItoAssist::Acquire(Blower, "WeatherVane"', look)
        self.assertIn("if (AttachmentOf(Blower, Blowing).WorldLocation.Dist2D(Player.ActorLocation) < VaneReach)", look, "already across: nothing to do")
        pick = body(HOSE, "AVacuumableActor PickVane(")
        self.assertIn("!Candidate.VacuumableComponent.bAffectedByVacuum", pick, "only a vane the level accepts")
        track = body(HOSE, "void TrackVane(")
        self.assertIn("Chandelier.DesiredRotationRate > 0.f", track, "the vane in the airflow is followed while the chandelier turns")
        self.assertIn('FinishTask("the human crossed on "', track)
        self.assertIn('FinishTask("the human left the weather vane", false);', track)
        self.assertIn("if (Best == nullptr)\n\t\t{\n\t\t\tPending = nullptr;\n\t\t\tLookForVane();", HOSE, "staged hose rides keep priority")

    def test_the_companion_walks_to_the_hose_end_before_taking_it(self):
        approach = body(HOSE, "void ApproachVaneHose(")
        self.assertIn('ItoCompanionMove::MoveToward("WeatherVane"', approach)
        self.assertIn("MountCompanion();", approach)
        self.assertIn("ItoAssist::PhaseTime(Hose) > VaneMountWalk", approach)
        self.assertIn("if (Task == EItoHoseTask::Vane)\n\t\t\t\tApproachVaneHose();\n\t\t\telse\n\t\t\t\tUpdateHandOffMount();", HOSE)

    def test_staged_rides_are_unchanged(self):
        steer = body(HOSE, "void Steer(")
        self.assertIn("if (IsKeptTask() || bManual || Task == EItoHoseTask::Vane || Task == EItoHoseTask::Feed)", steer)
        self.assertIn("if (Task == EItoHoseTask::Traversal)\n\t\t{\n\t\t\tStart = LaunchPointOf(Hose, Exhaust).WorldLocation;", steer)
        self.assertIn("MountCompanion();\n\t\treturn true;", body(HOSE, "bool StartTask("), "OilPit, BehindBoss and PortalLoop mount as before")


# ---------------------------------------------------------------- arbitration

class ArbitrationTests(unittest.TestCase):
    def test_one_lease_and_one_movement_owner(self):
        self.assertIn('ItoAssist::Acquire(Blower, "WeatherVane"', HOSE)
        self.assertIn("if (IsPlayerDead(Player) || ItoAssist::IsBusy())", body(HOSE, "void LookForTask("))

    def test_new_families_have_a_tier_and_report_their_mechanism(self):
        self.assertIn('Adaptation == "PistonLift" || Adaptation == "WeatherVane"', SOLO)
        self.assertIn('ItoAssist::ReportMechanism(Piston, "PistonLift"', LIFT)
        self.assertIn('ItoAssist::ReportMechanism(Found, "WeatherVane"', HOSE)


if __name__ == "__main__":
    unittest.main()
