"""A8F3C6: the Evil Bird escape and the other Clockwork swing points (log 065, ITO-4ZEDM3, ITO-RHGXGM).
The model replays the fall past the grapple points with the module's own rules and constants; runtime is tested manually.
"""
import re
import unittest

from test_spaced_out_sidescroller import added, body, diff_of, original, patched, placed, source, PAKS
from helpers import patcher

import ue_assets

SWING = "Vino/Movement/Swinging/"
COMPONENT = SWING + "SwingComponent.as"
TRIGGER = "Peanuts/Triggers/PlayerTrigger.as"
PLAYER = "Vino/Characters/PlayerCharacter.as"
MODULE = "ItoSwingAssist.as"
ROOM = "Nuts/Content/Maps/Clockwork/LowerTower/Clockwork_ClockTowerLower_EvilBirdRoom_BP.umap"
REACH, ROPE, POINT_Z, LIMIT_Z, GRAVITY = 6000.0, 900.0, 50000.0, 31950.0, 2940.0


def constant(name):
    return float(re.search(r"const (?:float|int) " + name + r" = (-?[\d.]+)f?;", source(MODULE)).group(1))


def hang_depth(reach, rope):
    return min(max(rope, reach - rope + 80.0), reach - 150.0)


class Fall:
    """Mirror of TickFall, AboutToMiss and Take for the companion falling past its own point."""

    def __init__(self, offset=2000.0, height=12000.0, speed=2500.0, broken_grapple=False, dt=1 / 60):
        self.offset, self.z, self.speed, self.dt = offset, POINT_Z + height, speed, dt
        self.broken, self.near, self.hangs = broken_grapple, False, False
        self.attempts = self.rescues = 0
        self.now, self.pressed, self.took_at = 0.0, -100.0, None
        self.terminal, self.unreachable, self.rescued = speed, None, -100.0

    def distance(self):
        return (self.offset ** 2 + (self.z - POINT_Z) ** 2) ** 0.5

    def about_to_miss(self):
        share = self.distance() / REACH
        self.near |= share < constant("NearShare")
        if self.near and share > constant("LeavingShare"):
            return True
        return self.z - LIMIT_Z < constant("FallLimitMargin")

    def step(self, human_hangs):
        self.now += self.dt
        if self.hangs:
            return
        self.speed = min(self.speed + GRAVITY * self.dt, self.terminal)
        self.z -= self.speed * self.dt
        missing = self.about_to_miss()
        if not (human_hangs or missing) or self.now - self.pressed < constant("RetryTime"):
            return
        if self.attempts < constant("MaxAttempts") and self.distance() <= REACH:
            self.attempts += 1
            self.pressed, self.unreachable = self.now, None
            if not self.broken:
                self.hangs, self.took_at = True, self.now
            return
        if self.unreachable is None:
            self.unreachable = self.now
        if self.now - self.unreachable < (0.0 if missing else constant("FallPatience")) or self.now - self.rescued < constant("RescueInterval"):
            return
        # The companion capability's teleport stops the fall.
        self.offset, self.z, self.speed = 0.0, POINT_Z - hang_depth(REACH, ROPE), 0.0
        self.rescues += 1
        self.near = True
        self.attempts, self.broken, self.unreachable, self.rescued = 0, False, None, self.now

    def run(self, human_at=None, limit=40.0):
        while self.now < limit and not self.hangs and self.z > LIMIT_Z:
            self.step(human_at is not None and self.now >= human_at)
        return self


class FallModelTests(unittest.TestCase):
    def test_it_grabs_its_own_point_right_after_the_human(self):
        fall = Fall().run(human_at=4.0)
        self.assertTrue(fall.hangs)
        self.assertLess(fall.took_at - 4.0, 0.1)
        self.assertEqual((fall.attempts, fall.rescues), (1, 0))

    def test_it_waits_for_the_human_while_the_point_stays_in_reach(self):
        fall = Fall()
        while fall.z > POINT_Z - 4000:
            fall.step(False)
        self.assertEqual((fall.attempts, fall.hangs), (0, False))

    def test_it_never_reaches_the_restart_trigger(self):
        for dt in (1 / 30, 1 / 60, 1 / 120):
            for offset in (0.0, 3000.0, 5500.0, 9000.0):
                for speed in (1000.0, 2500.0, 6000.0):
                    for broken in (False, True):
                        for human_at in (None, 0.0, 3.0):
                            fall = Fall(offset=offset, speed=speed, broken_grapple=broken, dt=dt).run(human_at)
                            self.assertTrue(fall.hangs, (dt, offset, speed, broken, human_at))
                            self.assertGreater(fall.z, LIMIT_Z)

    def test_a_companion_still_falling_toward_its_point_is_not_placed(self):
        fall = Fall(height=8000.0).run(human_at=0.5)
        self.assertEqual((fall.hangs, fall.attempts, fall.rescues), (True, 1, 0))

    def test_a_companion_out_of_reach_is_placed_in_reach_and_grapples(self):
        fall = Fall(offset=9000.0).run(human_at=1.0)
        self.assertEqual((fall.rescues, fall.hangs), (1, True))
        self.assertLess(fall.distance(), REACH)

    def test_a_placed_companion_grapples_even_if_the_human_never_does(self):
        fall = Fall(offset=5500.0, speed=1000.0).run()
        self.assertEqual((fall.hangs, fall.rescues), (True, 1))
        self.assertIn("State.bOwnWasNear = true;", body(source(MODULE), "void RescueUnder("))

    def test_the_placed_spot_is_below_the_point_and_inside_its_reach(self):
        for reach in (900.0, 1500.0, 2000.0, 4000.0, 6000.0):
            self.assertGreater(hang_depth(reach, ROPE), 0.0)
            self.assertLess(hang_depth(reach, ROPE), reach)
        self.assertIn("FMath::Min(FMath::Max(RopeLength, PointReach - RopeLength + 80.f), PointReach - 150.f)", source(MODULE))


class ModuleTests(unittest.TestCase):
    def setUp(self):
        self.text = source(MODULE)

    def method(self, signature):
        return body(self.text, signature)

    def test_the_grapple_is_the_original_action(self):
        grab = self.method("void Grab(")
        self.assertIn("Swinging.ItoAssignedPoint = Point;", grab)
        self.assertIn('Press(State, Companion, n"SwingAttach");', grab)
        self.assertIn("SwingAttach", original(SWING + "SwingAttachCapability.as") + original(SWING + "SwingGrappleAttachCapability.as"))
        for word in ("StartSwinging(", "SetActorLocation", "TeleportActor", "KillPlayer", "TriggerPlayersGameOver", "ProgressPoint"):
            self.assertNotIn(word, self.text)

    def test_the_confirmation_is_the_original_active_point(self):
        self.assertIn("Swinging.GetActiveSwingPoint()", self.method("USwingPointComponent PointOf("))
        self.assertIn("PointOf(Companion)", self.method("void WatchCompanion("))

    def test_the_point_follows_the_original_conditions(self):
        take = self.method("bool CanTake(")
        for rule in ("Point.bEnabled", "ServesCharacter(", "Reach(Point)", "CooldownBehind", "ClearLine("):
            self.assertIn(rule, take)
        self.assertIn("EHazeActivationPointDistanceType::Selectable", self.method("float Reach("))

    def test_the_companion_never_teleports_itself(self):
        capability = source("ItoCompanionCapability.as")
        recover = body(capability, "bool RecoverSwing(")
        self.assertIn("ItoSwingAssist::TakeRescue(", recover)
        self.assertIn("return MoveTo(Target,", recover)
        tick = body(capability, "void TickActive(float DeltaTime)")
        self.assertLess(tick.index("GetActiveLevelSequenceActor()"), tick.index("RecoverSwing()"))
        self.assertLess(tick.index("RecoverSwing()"), tick.index("FollowContextualClaim("))
        self.assertIn("ItoSwingAssist::IsSwinging(Player)", body(capability, "void RecoverInsideClaim("))

    def test_a_grapple_outranks_follow_and_regroup(self):
        claim = self.method("void Claim(")
        self.assertIn("ItoAuthority::PostAs(", claim)
        self.assertNotIn("bFollowAllowed = true", claim)
        self.assertNotIn("bRegroupAllowed = true", claim)
        self.assertIn("if (bHangs || IsPlayerDead(Player))", self.method("void TickFall("))
        self.assertIn("ItoAssist::KeepsPlace()", self.method("bool IsUnclaimed("))

    def test_the_release_is_the_original_jump_after_its_cooldown(self):
        release = self.method("void LetGo(")
        self.assertIn("Press(State, Companion, ActionNames::SwingJump);", release)
        self.assertLess(release.index("Age < 1.f"), release.index("ActionNames::SwingJump"))
        self.assertIn("ForceStopSwinging(Companion);", release)

    def test_consecutive_points_start_over(self):
        course = self.method("void TickCourse(")
        self.assertIn("Theirs != State.HumanPoint", course)
        self.assertIn("State.Attempts = 0;", course)
        self.assertIn("Approach(State, Companion, Theirs);", course)

    def test_it_never_walks_off_a_ledge(self):
        approach = self.method("void Approach(")
        self.assertIn("bEdge = ItoSwingAssist::IsGrounded(Companion) && !FloorAhead(Companion, Offset);", approach)
        self.assertIn("bJumps = bEdge && Offset.Size() > ItoSwingAssist::Reach(Point) && Offset.Size() < ItoSwingAssist::Reach(Point) + ItoSwingAssist::EdgeJump;", approach)
        self.assertIn("if (bEdge && !bJumps)\n\t\t\treturn;", approach)
        self.assertLess(approach.index("if (bEdge && !bJumps)"), approach.index("ItoCompanionMove::MoveToward("))
        self.assertLess(approach.index("FloorAhead("), approach.index("ItoCompanionMove::MoveToward("))

    def test_recovery_beside_the_human_needs_validated_floor(self):
        self.assertIn("ItoRecall::ValidateSpot(", self.method("bool SpotBeside("))
        self.assertLess(constant("SmallDrop"), 1000)
        self.assertIn("ItoSwingAssist::IsGrounded(Player)", self.method("void TickPlatform("))

    def test_both_humans_and_a_switch(self):
        self.assertIn("ItoSolo::IsHuman(Player)", self.method("EHazeNetworkActivation ShouldActivate("))
        self.assertIn("EndAssist(State", self.method("void OnDeactivated("))
        end = self.method("void EndAssist(")
        for step in ("EndPress(State);", "Unassign(State);", "State.bRescue = false;"):
            self.assertLess(end.index(step), end.index("EItoSwingPhase::Idle"))

    def test_loading_cutscene_and_unload_end_it(self):
        tick = self.method("void TickActive(")
        for rule in ("Game::IsInLoadingScreen()", "bIsControlledByCutscene", "left or unloaded"):
            self.assertIn(rule, tick)
        self.assertGreaterEqual(self.method("bool RoomLoaded(").count("System::IsValid("), 4)

    def test_registered_and_reported(self):
        self.assertIn('AddCapability(n"ItoSwingAssistCapability");', patched(PLAYER))
        self.assertIn('Field(Id, "swing", ItoSwingAssist::Describe());', source("ItoReport.as"))
        self.assertEqual(self.text.count("ItoLog::Info("), 1, "every event goes through the one note")


def trigger_spares(is_companion, name, path):
    return is_companion and name == "PlayerTrigger_1" and "Clockwork_ClockTowerLower_EvilBirdRoom_BP" in path


class PatchTests(unittest.TestCase):
    def test_patches_only_extend(self):
        for rel in (COMPONENT, TRIGGER, PLAYER):
            self.assertEqual(patcher.is_extension_only(diff_of(rel)), [])

    def test_only_the_companion_is_spared_and_only_there(self):
        code = added(TRIGGER)
        self.assertIn('if (!ItoSolo::IsCompanion(Player) || Name.ToString() != "PlayerTrigger_1"', code)
        room = "/Game/Maps/Clockwork/LowerTower/Clockwork_ClockTowerLower_EvilBirdRoom_BP"
        self.assertTrue(trigger_spares(True, "PlayerTrigger_1", room))
        self.assertFalse(trigger_spares(False, "PlayerTrigger_1", room), "the human's fall keeps its restart")
        self.assertFalse(trigger_spares(True, "PlayerTrigger2_2", room))
        self.assertFalse(trigger_spares(True, "PlayerTrigger_1", "/Game/Maps/Tree/Boat/X_BP"))
        enter = body(patched(TRIGGER), "void EnterTrigger(")
        self.assertLess(enter.index("ItoSparesCompanion("), enter.index("OnPlayerEnter.Broadcast("))

    def test_the_assigned_point_is_the_companions_only(self):
        target = body(patched(COMPONENT), "USwingPointComponent GetTargetSwingPoint()")
        self.assertIn("ItoSolo::IsCompanion(PlayerOwner) && ItoAssignedPoint != nullptr && ItoAssignedPoint.bEnabled", target)
        self.assertIn("PlayerOwner.GetTargetPoint(USwingPointComponent::StaticClass())", target)

    def test_original_multiplayer_has_no_companion(self):
        self.assertIn("Network::IsNetworked()", source("ItoSolo.as"))


class CookedRoomTests(unittest.TestCase):
    def test_the_named_actors_are_placed(self):
        actors = placed(ROOM)
        for name in ("BP_SwingPoint8", "BP_SwingPoint_2", "BP_EvilBirdPlatform_2", "PlayerTrigger_1"):
            self.assertIn(name, actors)
            self.assertIn(f'"{name}"', body(source(MODULE), "bool RoomLoaded("))
        self.assertEqual(actors["PlayerTrigger_1"][2][2][2], LIMIT_Z)

    def test_each_character_has_its_own_point(self):
        actors = placed(ROOM)
        package = ue_assets.Package(*ue_assets.read_asset(sorted(PAKS.glob("*.pak")), ROOM))
        points = {}
        for i, export in enumerate(package.exports, 1):
            if export["name"] == "SwingPointComponent":
                points[package.object_name(export["outer"])] = package.values(i)
        self.assertEqual({name for name in points if name in actors}, {"BP_SwingPoint8", "BP_SwingPoint_2"})
        for name, owner in (("BP_SwingPoint8", "Cody"), ("BP_SwingPoint_2", "May")):
            self.assertTrue(points[name]["ValidationType"].endswith("::" + owner))
            self.assertFalse(points[name]["bEnabled"])
            self.assertEqual(points[name]["Distances[3]"], REACH)
        choice = body(source(MODULE), "USwingPointComponent BirdPoint(")
        self.assertIn("Player.IsCody() ? State.CodyPoint.SwingPointComponent : State.MayPoint.SwingPointComponent", choice)


if __name__ == "__main__":
    unittest.main()
