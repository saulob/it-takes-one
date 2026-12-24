"""E7B3A9: the Cuckoo Clock moving-wall wall jump (log 063, ITO-B69757). Cody brings the wall May jumps to toward her.
A model replays the original wall jump and wall motion with the patch's own rules and constants; runtime is tested manually.
"""
import re
import unittest

from test_spaced_out_sidescroller import added, body, diff_of, original, patched, placed, source
from helpers import patcher

TIME = "Cake/LevelSpecific/Clockwork/TimeControlMechanic/TimeControlComponent.as"
WALL_SLIDE = "Vino/Movement/Capabilities/WallSlide/"
CORRIDOR = "Nuts/Content/Maps/Clockwork/LowerTower/Clockwork_ClockTowerLower_WallJumpCorridor_BP.umap"

# BP_TimeControlWallJumpWall, along the actor's X: wall origins at point 0 and the travel to point 1; full travel in 0.2 s.
LEFT_AT, LEFT_TRAVEL, RIGHT_AT, RIGHT_TRAVEL = -950.0, 580.0, 200.0, 590.0
POINT_SPEED, RADIUS = 5.0, 40.0
JUMP_AWAY, JUMP_UP, SLIDE_BELOW, GRAVITY = 950.0, 1450.0, 250.0, 2940.0


def constant(name):
    return float(re.search(r"const float " + name + r" = (-?[\d.]+)f;", patched(TIME)).group(1))


class Climb:
    """Mirror of ItoTrackClimb, ItoWallGap and ItoDriveWalls over the original jump, slide and wall motion."""

    def __init__(self, point=1.0, x=0.0, dynamic=True, dt=1 / 60):
        self.face, self.clear, self.flight = constant("ItoWallFace"), constant("ItoWallClear"), constant("ItoWallFlightSpeed")
        self.point, self.x, self.z, self.vx, self.vz = point, x, 0.0, 0.0, 0.0
        self.state, self.now, self.next = "grounded", 0, 0
        self.contacts = self.misses = 0
        self.held, self.dynamic, self.dt, self.overlap = True, dynamic, dt, 0.0
        self.moves = []

    def wall(self, side):
        if side > 0:
            return RIGHT_AT + RIGHT_TRAVEL * self.point - self.face
        return LEFT_AT + LEFT_TRAVEL * self.point + self.face

    def track(self):
        if self.state == "sliding":
            self.next = self.now
        elif self.state == "grounded":
            self.misses += self.now != 0
            self.now = self.next = 0
        elif abs(self.vx) > self.flight:
            self.next = 1 if self.vx > 0 else -1

    def drive(self):
        if not (self.held and self.dynamic) or self.next == 0 or self.state == "sliding":
            return 0
        target = 0.0 if self.next > 0 else 1.0
        if self.point == target or (self.wall(self.next) - self.x) * self.next <= self.clear:
            return 0
        return 1 if target > self.point else -1

    def step(self):
        self.track()
        action = self.drive()
        if action:
            self.moves.append((self.state, self.next, action))
        self.point = min(max(self.point + action * POINT_SPEED * self.dt, 0.0), 1.0)
        if self.state != "airborne":
            return
        self.x += self.vx * self.dt
        self.z += self.vz * self.dt
        self.vz -= GRAVITY * self.dt
        for side in (-1, 1):
            depth = (self.x + side * RADIUS - self.wall(side)) * side
            if depth >= 0:
                self.overlap = max(self.overlap, depth)
                self.x, self.vx = self.wall(side) - side * RADIUS, 0.0
                if self.vz <= SLIDE_BELOW:
                    self.contacts += 1
                    self.state, self.now = "sliding", side
                return
        if self.z < -1500:
            self.land()

    def land(self):
        self.state, self.z, self.vx, self.vz = "grounded", 0.0, 0.0, 0.0

    def jump(self, toward, speed=JUMP_AWAY):
        self.state, self.vx, self.vz = "airborne", toward * speed, JUMP_UP

    def fly(self, limit=2.0):
        elapsed = 0.0
        while self.state == "airborne" and elapsed < limit:
            self.step()
            elapsed += self.dt
        return elapsed


class ClimbModelTests(unittest.TestCase):
    def on_left(self, **options):
        climb = Climb(**options)
        climb.x = climb.wall(-1) + RADIUS
        climb.state, climb.now, climb.contacts = "sliding", -1, 1
        return climb

    def climb(self, jumps, **options):
        climb = self.on_left(**options)
        for _ in range(jumps):
            climb.step()
            climb.jump(-climb.now)
            climb.fly()
            self.assertEqual(climb.state, "sliding")
        return climb

    def test_the_walls_alternate_with_the_jumps(self):
        climb = self.on_left()
        sides = []
        for _ in range(6):
            climb.jump(-climb.now)
            climb.fly()
            sides.append(climb.now)
        self.assertEqual(sides, [1, -1, 1, -1, 1, -1])
        self.assertEqual({(side, action) for _, side, action in climb.moves}, {(1, -1), (-1, 1)})

    def test_each_jump_is_shorter_and_higher_than_between_still_walls(self):
        moving, still = self.climb(6), self.climb(6, dynamic=False)
        self.assertGreater(moving.z, still.z * 1.4)
        fast, slow = self.on_left(), self.on_left(dynamic=False)
        fast.jump(1), slow.jump(1)
        self.assertLess(fast.fly(), slow.fly() * 0.65)

    def test_the_wall_never_pushes_into_her(self):
        for dt in (1 / 120, 1 / 60, 1 / 30):
            climb = self.climb(6, dt=dt)
            self.assertLess(climb.overlap, JUMP_AWAY * dt + 1.0, "only her own step reaches the wall")

    def test_nothing_moves_while_she_waits(self):
        climb = self.on_left()
        before = climb.point
        for _ in range(240):
            climb.step()
        self.assertEqual((climb.point, climb.moves), (before, []))
        ground = Climb()
        for _ in range(60):
            ground.step()
        self.assertEqual(ground.moves, [])

    def test_a_ground_jump_beside_the_wall_stays_safe(self):
        climb = Climb(point=1.0, x=300.0)
        climb.jump(1, 800.0)
        climb.fly()
        self.assertEqual((climb.state, climb.now), ("sliding", 1))
        self.assertLess(climb.overlap, 20.0)

    def test_a_slow_vertical_wall_jump_moves_nothing(self):
        climb = self.on_left()
        climb.next = -1
        climb.jump(1, 250.0)
        for _ in range(10):
            climb.step()
        self.assertEqual((climb.next, climb.moves), (-1, []))

    def test_a_missed_jump_waits_and_the_climb_starts_again(self):
        climb = self.climb(3)
        climb.jump(-climb.now)
        climb.land()
        climb.step()
        self.assertEqual((climb.misses, climb.now, climb.next), (1, 0, 0))
        moves = len(climb.moves)
        climb.step()
        self.assertEqual(len(climb.moves), moves)
        climb.x = 0.0
        climb.jump(1, 800.0)
        climb.fly()
        self.assertEqual(climb.now, 1)

    def test_a_switch_keeps_the_point_and_the_next_jump_works(self):
        climb = self.climb(2)
        climb.held, point = False, climb.point
        for _ in range(90):
            climb.step()
        self.assertEqual(climb.point, point)
        climb.held = True
        climb.jump(-climb.now)
        climb.fly()
        self.assertEqual(climb.contacts, 4)


class PatchTests(unittest.TestCase):
    def setUp(self):
        self.text = patched(TIME)

    def method(self, signature):
        return body(self.text, signature)

    def test_one_time_system_and_no_placement(self):
        self.assertEqual(patcher.is_extension_only(diff_of(TIME)), [])
        for word in ("ManuallySetPointInTime", "SetActorLocation", "TeleportActor", "MovementJump", "ActivateTimeControl("):
            self.assertNotIn(word, added(TIME))
        self.assertIn("ForcedPlayerAction = Wanted;", self.method("private void ItoDriveWalls("))

    def test_the_wall_drive_replaces_the_fixed_point(self):
        for owner in ("private void ItoDriveHeld(", "private void ItoTickKept("):
            self.assertIn("ItoDriveWalls();", self.method(owner))
        held = self.method("private void ItoDriveHeld(")
        self.assertLess(held.index("ItoDriveWalls();"), held.index("ItoReachedUseful"))
        reason = self.method("FString ItoHeldReleaseReason(")
        self.assertLess(reason.index("if (ItoHeld == ItoWalls)"), reason.index("no longer needs it"))
        self.assertLess(reason.index("if (ItoHeld == ItoWalls)"), reason.index("ItoCandidateNeed"))

    def test_the_climb_is_updated_before_the_hold(self):
        tick = self.method("void Tick(float DeltaTime)")
        self.assertLess(tick.index("ItoTickWalls();"), tick.index("ItoTickSoloHold();"))

    def test_both_characters_keep_their_place_until_the_climb_ends(self):
        kind = re.search(r'ItoSeparatedKind = "(\w+)"', self.text).group(1)
        self.assertIn(f'const FString SeparatedKind = "{kind}";', source("ItoStation.as"))
        tick = self.method("private void ItoTickWalls(")
        self.assertIn("ItoAssist::NoteSeparation(ItoWalls.Owner", tick)
        self.assertIn("!ItoAssist::StationIsStrategic()", tick, "a place the human chose is never replaced")
        self.assertIn("ItoOffer(ItoWalls, 2.f);", tick, "a lost hold is taken again at any height")
        ends = [name for name in re.findall(r"void (Ito\w+)\(", self.text) if "EndSeparation" in self.method(f"void {name}(")]
        self.assertEqual(ends, ["ItoLeaveWalls"])

    def test_only_the_upper_floor_completes_it(self):
        reached = self.method("bool ItoWallsReached(")
        for rule in ("Movement.IsGrounded()", "Movement.DownHit.Actor != Pair.Owner", "!May.IsPlayerDead()", "> ItoWallTop"):
            self.assertIn(rule, reached)
        leave = self.method("private void ItoLeaveWalls(")
        self.assertLess(leave.index("if (bDone"), leave.index("ItoCoopTask::Confirm("))
        self.assertLess(leave.index("ItoCoopTask::Confirm("), leave.index("ItoRelease(Why);"))
        left = self.method("FString ItoWallsLeft(")
        for rule in ("IsActorBeingDestroyed()", "IsSessionActive()", "IsInLoadingScreen()", "IsTimeControlDisabled()", "> ItoWallArea"):
            self.assertIn(rule, left)

    def test_original_multiplayer_never_enters_it(self):
        self.assertIn("!ItoSolo::ShouldAdapt(Pair.Owner", self.method("private void ItoTickWalls("))
        self.assertIn("Network::IsNetworked()", source("ItoSolo.as"))

    def test_contact_is_the_original_wall_slide(self):
        track = self.method("private void ItoTrackClimb(")
        self.assertIn("Slide.IsSliding()", track)
        self.assertIn("Slide.ActiveWallHit.Component.Owner == ItoWalls.Owner", track)
        self.assertIn("ActiveWallHit = WallHit;", original(WALL_SLIDE + "CharacterWallSlideComponent.as"))
        settings = original(WALL_SLIDE + "CharacterWallSlideSettings.as")
        self.assertIn("MaxUpwardsSpeedToStart = 250.f", settings)

    def test_transitions_are_logged_once_and_reported(self):
        note = self.method("private void ItoNoteClimb(")
        self.assertLess(note.index("if (State == ItoWallState)"), note.index("ItoLog::Info"))
        self.assertIn('Field(Id, "moving_walls", ItoDescribeMovingWalls());', source("ItoReport.as"))
        self.assertIn('ItoAssist::NoteActivity("Moving Walls: ', self.method("private void ItoDriveWalls("))


class CookedCorridorTests(unittest.TestCase):
    def test_only_one_of_the_seven_walls_is_played_with_time_control(self):
        walls = {name: values for name, (cls, values, _) in placed(CORRIDOR).items() if "WallJumpWall" in name}
        self.assertEqual(len(walls), 7)
        self.assertEqual([name for name, values in walls.items() if values.get("ControlledByTimeControl")], ["BP_TimeControlWallJumpWall5_5"])


if __name__ == "__main__":
    unittest.main()
