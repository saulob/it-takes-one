"""F7C3B9: skating jumps, the last ice slope with its hole, and the paired routes to the end of the Snow Globe. The shipped rules run as
AngelScript (as_subset) on the places and speeds of the original level; runtime is tested manually.
"""
import math
import re
import unittest
from types import SimpleNamespace as NS

import as_subset as subset
import test_a9d4e7 as town
import test_b6e9c4 as last
import test_e8a4f2 as full
from test_b6e9c4 import FRAME, Course, V, W, flat
from test_c9e4b7 import Named, nothing
from test_spaced_out_sidescroller import added, body, original, patched, source

SKATE, RUN, RACE = "ItoSkate.as", "ItoIceRun.as", "ItoIceRunCapability.as"
ICE = "Cake/LevelSpecific/SnowGlobe/IceSkating/"
full.ENUMS.update(subset.enums(source("ItoAuthority.as")))
full.ENUMS.update(subset.enums(source("ItoIceMeet.as")))
ENUMS = full.ENUMS
ICE_GRAVITY, ICE_JUMP, ICE_SPEED = 4800.0, 1500.0, 3500.0


def original_constant(struct, name):
    text = original(ICE + "IceSkatingSettings.as")
    return float(re.search(rf"{name} = ([\d.]+)f", text[text.index("struct " + struct):]).group(1))


# ------------------------------------------------------------------ jumps on skates


class Skates:
    """One character on the original skating jumps, patched as shipped; 60 frames a second in the air until the floor."""

    def __init__(self, human="May", infinite=True, height=1.0, speed=1.0, who=None, solo=True):
        self.now, self.human, self.who = 100.0, human, who or human
        self.state = last.shared(SKATE)
        self.player = NS(who=self.who, ActorForwardVector=V(1, 0, 0), IsMay=lambda: self.who == "May")
        self.options = {"InfiniteJump": infinite, "JumpHeight": height}
        self.skates = NS(bIsIceSkating=True, GroundNormal=V(0, 0, 1), paused=False, jumped=-100.0)
        self.skates.IsAbleToJump = lambda: self.now - self.skates.jumped > original_constant("FIceSkatingJumpSettings", "JumpCooldownPeriod")
        self.skates.IsInputPaused = lambda: self.skates.paused
        self.skates.StartJumpCooldown = lambda: setattr(self.skates, "jumped", self.now)
        self.move = NS(Velocity=V(3000.0 * speed, 0, 0), WorldUp=V(0, 0, 1), grounded=True, free=True, asked=[])
        self.move.IsGrounded, self.move.CanCalculateMovement = lambda: self.move.grounded, lambda: self.move.free
        self.move.SetAnimationToBeRequested = self.move.asked.append
        self.z, self.pressed, self.control = 0.0, False, True
        solo_scope = NS(IsHuman=lambda p: solo and p.who == self.human, IsCompanion=lambda p: solo and p.who != self.human)
        scope = {"ItoSolo": solo_scope, "ItoConfig": NS(IsOn=lambda key: self.options[key], Factor=lambda key: self.options[key], InfiniteJump="InfiniteJump", JumpHeight="JumpHeight"),
                 "UItoSkateState": NS(Get=lambda: self.state), "UIceSkatingComponent": NS(Get=lambda _: self.skates), "UHazeMovementComponent": NS(Get=lambda _: self.move),
                 "FMath": NS(Sqrt=math.sqrt), "Time": NS(GetGameTimeSeconds=lambda: self.now), "ItoLog": NS(Info=nothing, PlayerName=lambda p: subset.Text(p.who)), "int": int}
        text = source(SKATE)
        self.rules = NS(**subset.load(text[text.index("namespace ItoSkate\n"):], ["IsSkating", "JumpsAgain", "ExtraImpulse", "NoteJump", "Refusal", "NotePress", "Counts", "Describe"],
                                      subset.Names("ItoSkate", {}), scope)[0])
        self.air = self.capability("IceSkatingDoubleJumpCapability.as", {**scope, "bCanDoubleJump": True})
        self.floor = self.capability("IceSkatingJumpCapability.as", {**scope, "GroundedTimer": 0.25, "HoldTime": 0.0})

    def capability(self, file, scope):
        text = re.sub(r'\bn"', '"', patched(ICE + "Capabilities/" + file)).replace("\n        ", "\n\t\t").replace("\t        ", "\t\t\t").replace("\t       ", "\t\t\t").replace("\t    ", "\t\t").replace("JumpSettings.GroundImpulse", "1500.0").replace("SideNormal.Normalize();", "SideNormal = SideNormal;")
        text = text.replace("MoveComp.Velocity.ConstrainToDirection(MoveComp.WorldUp)", "MoveComp.WorldUp * MoveComp.Velocity.DotProduct(MoveComp.WorldUp)")
        jump = NS(AirImpulse=original_constant("FIceSkatingJumpSettings", "AirImpulse"), AirVelocityRemoval=original_constant("FIceSkatingJumpSettings", "AirVelocityRemoval"),
                  GracePeriod=original_constant("FIceSkatingJumpSettings", "GracePeriod"))
        scope = {**scope, "HasControl": lambda: self.control, "SkateComp": self.skates, "MoveComp": self.move, "Player": self.player, "JumpSettings": jump, "ItoSkate": self.rules,
                 "WasActionStarted": lambda _: self.pressed, "ActionNames": NS(MovementJump="jump"), "EHazeNetworkActivation": NS(DontActivate=False, ActivateUsingCrumb=True)}
        return subset.load(text, ["ShouldActivate", "OnActivated", "PreTick"], subset.Names("", {}), scope)[0]

    def frame(self, press=False, dt=1 / 60):
        self.pressed = press
        started = 0
        if press:
            self.rules.NotePress(self.player)
        for jump in (self.floor, self.air):
            jump["PreTick"](dt)
        for jump in (self.floor, self.air):
            if jump["ShouldActivate"]():
                jump["OnActivated"](None)
                started += 1
                self.move.grounded = False
        if not self.move.grounded:
            self.move.Velocity = self.move.Velocity - V(0, 0, ICE_GRAVITY * dt)
            self.z += self.move.Velocity.Z * dt
            if self.z <= 0 and self.move.Velocity.Z < 0:
                self.z, self.move.grounded, self.move.Velocity = 0.0, True, flat(self.move.Velocity)
        self.now += dt
        return started

    def presses(self, count, every=0.4):
        """Jumps that start for `count` presses, one every `every` seconds; the button counts once for a press."""
        jumps = 0
        for _ in range(count):
            jumps += self.frame(True)
            for _ in range(int(every * 60) - 1):
                jumps += self.frame()
        return jumps


class SkateJumpTests(unittest.TestCase):
    """Log 073: Infinite Jump ON did nothing on the ice, where the original blocks every normal jump and gives its own second one once."""

    def test_infinite_jump_answers_every_press_for_both_characters(self):
        for who in ("May", "Cody"):
            for speed in (1.0, 2.0):
                skates = Skates(who, speed=speed)
                self.assertEqual(skates.presses(6), 6, who)
                self.assertFalse(skates.move.grounded)
                self.assertAlmostEqual(skates.move.Velocity.X, 3000.0 * speed, msg="the way down keeps its speed")
                self.assertEqual((skates.state.Jumps, skates.state.Extra), (6, 4))
                self.assertEqual(skates.move.asked.count("SkateDoubleJump"), 5, "the original animation")

    def test_off_and_coop_keep_the_one_original_air_jump(self):
        for options in (dict(infinite=False), dict(infinite=True, solo=False), dict(human="May", who="Cody")):
            skates = Skates(**options)
            jumps = skates.frame(True)
            for _ in range(3):
                for _ in range(20):
                    skates.frame()
                jumps += skates.frame(True) if not skates.move.grounded else 0
            self.assertEqual(jumps, 2, options)

    def test_a_held_button_and_the_original_pause_are_no_extra_jumps(self):
        skates = Skates()
        skates.frame(True)
        self.assertEqual(skates.frame(True), 0, "the original cooldown")
        self.assertEqual(skates.state.Refused, "right after the last jump")
        for _ in range(30):
            skates.frame()
        skates.skates.paused = True
        self.assertEqual(skates.frame(True), 0, "a boost gate launch")
        self.assertEqual(skates.state.Refused, "a boost launch holds the input")
        skates.skates.paused, skates.move.free = False, False
        self.assertEqual(skates.frame(True), 0, "a grind, a grapple, the jump into the hole or a cutscene moves the character")
        self.assertIn("movement", skates.state.Refused)
        skates.move.free, skates.skates.bIsIceSkating = True, False
        self.assertEqual(skates.frame(True), 0)

    def test_jump_height_scales_the_height(self):
        def height(factor):
            skates, top = Skates(height=factor), 0.0
            skates.frame(True)
            while not skates.move.grounded:
                skates.frame()
                top = max(top, skates.z)
            return top
        self.assertAlmostEqual(height(4.0) / height(1.0), 4.0, delta=0.15)
        self.assertEqual(Skates(height=4.0, who="Cody").rules.ExtraImpulse(NS(who="Cody"), 1500.0), 0.0, "only the human")

    def test_the_normal_air_jump_leaves_the_press_to_the_skates(self):
        tick = body(source("ItoCheatsCapability.as"), "void TickActive(")
        self.assertLess(tick.index("ItoSkate::IsSkating(Player)"), tick.index("OnJumpPressed();"))
        self.assertLess(tick.index("!IsInfiniteJump()"), tick.index("ItoSkate::IsSkating(Player)"), "off leaves the skates alone")


# ------------------------------------------------------------------ the last slope


class Slope(Course):
    """SnowGlobe_Mountain_Collapse_BP from its first checkpoint to TargetPoint_1, with the level's own end: a character jumps from the volume
    to the bottom, the first one is blacked out and held until the second one has jumped too."""

    MODULE, OWN, LOOP = RUN, "ItoIceRun", RACE
    LIVE = ("Anchor", "InVolume", "FadeOf", "AtLanding", "HasArrived", "IsJumpingIn", "WatchEntry", "IsEngaged", "CarriesRider", "DescribeArrival", "Describe")
    # Checkpoint_Collapse_1 to _End_3 on the ice, then the boost gates 28, 30, 24, 32, 48, 34 and 33_2 from flight to flight.
    ICE = ((141835, -119995, 491), (122380, -145987, -5130), (98542, -128775, -7797), (92333, -146595, -9928), (71851, -177515, -14297), (53205, -178477, -14568))
    GATES = ((43026, -178631, -10013), (32122, -165692, -5354), (28428, -167721, -3633), (27177, -158658, -1399), (28994, -151722, -1478), (25391, -145251, 5117))
    VOLUME, AHEAD, UP, SCALE = (25159, -144986, 5772), V(0.84, 0.54, 0.02), V(0.43, -0.69, 0.57), V(8.69, 4.16, 4.97)
    LANDING = (20304, -135936, 93)

    def build(self):
        self.line = [W(*spot) for spot in self.ICE + self.GATES]
        self.ice = len(self.ICE)
        self.volume = Named("ForceJumpToEndingVolume", ActorLocation=W(*self.VOLUME), ActorTransform=NS(InverseTransformPosition=self.local))
        self.landing = Named("TargetPoint_1", ActorLocation=W(*self.LANDING))
        self.state.Volume, self.state.Landing = self.volume, self.landing
        self.claims, self.first, self.opened, self.entries, self.blocked, self.refused = [], None, False, [], set(), 0
        self.gone, self.drives, self.shut = False, True, False
        for player, back in ((self.human, 0.0), (self.companion, 900.0)):
            player.ActorLocation = self.line[0] + (self.line[0] - self.line[1]).GetSafeNormal() * back
            player.skating, player.mode, player.along, player.leap_at = True, "ice", 1, None
            player.fade, player.jumping, player.speed, player.held = 0.0, None, 3500.0, False

    def local(self, at):
        side = self.UP.CrossProduct(self.AHEAD)
        away = at - self.volume.ActorLocation
        return V(away.DotProduct(self.AHEAD) / self.SCALE.X, away.DotProduct(side) / self.SCALE.Y, away.DotProduct(self.UP) / self.SCALE.Z)

    def stubs(self):
        return {"Resolve": lambda state: not self.shut}

    def more(self):
        skating = NS(IsSkating=lambda p: p.skating)
        authority = NS(HasClaim=lambda: False, ClaimOwner=lambda: "", PostAs=self.post, ReleaseGeneration=lambda *_: self.claims.append(None), AllowsCompanionAt=lambda *_: True, NoteRecovery=nothing)
        return {"ItoSkate": skating, "ItoAuthority": authority, "IsPlayerDead": lambda p: p.dead, "FItoClaim": subset.Struct, "FItoRunPoint": lambda: subset.Struct(Location=V(), Velocity=V(), Along=0.0, bGround=True),
                "UFadeManagerComponent": NS(Get=lambda p: NS(CurrentFadeAlpha=p.fade)), "ForceEnterIceSkating": lambda p: setattr(p, "skating", True), "BIG_NUMBER": 1e30}

    def post(self, claim, poster):
        self.claims.append(claim)
        return 1

    def regroup_allowed(self):
        return not self.claims or self.claims[-1] is None or self.claims[-1].bRegroupAllowed

    def load_stage(self, file, scope):
        super().load_stage(file, scope)
        for player in self.players.values():
            player.movement.IsGrounded = lambda p=player: p.mode == "ice"
            player.ActorCenterLocation = player.ActorLocation + V(0, 0, 90)

    def teleport(self, player, spot):
        self.teleports.append((player.who, spot))
        self.placed.append((player.who, self.state.Step, round(spot.X), round(spot.Y)))
        player.ActorLocation, player.mode = V(spot.X, spot.Y, spot.Z), "flight"

    # -- the slope

    def height(self, at):
        """The ice under a place: along the checkpoints, 1400 to each side."""
        best = None
        for a, b in zip(self.line[:self.ice], self.line[1:self.ice]):
            way = flat(b - a)
            share = max(0.0, min(1.0, flat(at - a).DotProduct(way) / way.DotProduct(way)))
            off = flat(at - a) - way * share
            if off.Size() < 1400 and (best is None or off.Size() < best[0]):
                best = off.Size(), a.Z + (b.Z - a.Z) * share
        for gate in self.line[self.ice:]:
            if flat(at - gate).Size() < 250:
                return gate.Z if best is None or gate.Z < at.Z + 150 else best[1]
        return None if best is None or self.gone else best[1]

    def trace_floor(self, top, bottom, *rest):
        height = self.height(top)
        return height is not None and bottom.Z <= height <= top.Z

    def skate(self, player):
        """The original skating: the velocity along the ice, 4800 uu/s2 in the air, and its brake over the top speed."""
        velocity = player.movement.Velocity
        at = player.ActorLocation + velocity * self.dt
        height = self.height(at)
        slope = 0.0 if height is None else (height - (self.height(player.ActorLocation) or height)) / self.dt
        if player.mode == "ice" and height is not None and abs(height - at.Z) < 140 and velocity.Z - slope < 800:
            at.Z = height
            speed = velocity.Size()
            if speed > ICE_SPEED:
                velocity = velocity * (1 - 2.4 * self.dt * (speed - ICE_SPEED) / speed)
        else:
            velocity = velocity - V(0, 0, ICE_GRAVITY * self.dt)
            player.mode = "flight"
            if height is not None and player.ActorLocation.Z >= height - 60 and at.Z <= height and velocity.Z <= 0:
                player.mode, at.Z = "ice", height
        intent = self.intent if player is self.companion else None
        if intent is not None and intent.jump and player.mode == "ice":
            velocity, player.mode = velocity + V(0, 0, ICE_JUMP), "flight"
        player.ActorLocation, player.velocity = at, velocity

    def drive(self, player):
        """A human on the line at its speed, over the ice on jumps now and then and from gate to gate in flight."""
        if player.along >= len(self.line) + 1:
            return
        goal = self.line[player.along] if player.along < len(self.line) else self.volume.ActorLocation
        away = goal - player.ActorLocation
        step = player.speed * self.dt
        if away.Size() <= step:
            player.along += 1
        on_ice = player.along < self.ice
        player.velocity = away.GetSafeNormal() * player.speed
        player.ActorLocation = player.ActorLocation + player.velocity * self.dt
        if on_ice and player.leap_at is None and int(self.now * 2) % 7 == 0:
            player.leap_at = self.now
        lift = 0.0
        if player.leap_at is not None:
            air = self.now - player.leap_at
            lift = ICE_JUMP * air - ICE_GRAVITY * air * air / 2
            if air > 0.05 and lift <= 0:
                player.leap_at, lift = None, 0.0
        at = player.ActorLocation
        base = self.height(at) if on_ice else None
        if base is not None:
            player.ActorLocation = V(at.X, at.Y, base + lift)
        near_gate = any(at.Distance(gate) < 300 for gate in self.line[self.ice:])
        player.mode = "ice" if near_gate or (on_ice and lift <= 0) else "flight"

    def step(self, player):
        if player.jumping is not None:
            share = min(1.0, (self.now - player.jumping) / 2.0)
            player.ActorLocation = self.volume.ActorLocation + (self.landing.ActorLocation - self.volume.ActorLocation) * share
            if share >= 1.0:
                self.land(player)
        elif not player.held:
            if player is self.human and self.drives:
                self.drive(player)
            elif player is self.human:
                player.velocity = V()
            else:
                self.skate(player)

    def land(self, player):
        player.jumping, player.velocity, player.mode, player.fade, player.held = None, V(), "ice", 1.0, True
        if self.first is None:
            self.first = player
        elif self.first is not player:
            self.opened = True
            for who in self.players.values():
                who.fade, who.held = 0.0, False

    def world(self):
        for player in self.players.values():
            player.ActorCenterLocation = player.ActorLocation + V(0, 0, 90)
            player.ActorVelocity = player.velocity
            local = self.local(player.ActorCenterLocation)
            if player.jumping is None and not player.held and max(abs(local.X), abs(local.Y), abs(local.Z)) <= 100:
                player.jumping = self.now
                self.entries.append(player.who)
        self.opened = self.opened or False

    def tick(self):
        if self.opened:
            for player in self.players.values():
                player.bIsControlledByCutscene = True
        super().tick()


class SlopeTests(unittest.TestCase):
    """Log 073: the companion was teleported every 6000 uu with speed 0, ended 25000 uu behind, and the human stayed in black."""

    def test_the_companion_skates_down_and_both_go_through_the_hole(self):
        for human in ("May", "Cody"):
            with self.subTest(human=human):
                slope = Slope(human)
                slope.run(12)
                self.assertTrue(slope.state.bEngaged, slope.trace())
                self.assertLess(slope.state.Behind, 4000, slope.trace())
                self.assertTrue(slope.run(120, lambda: slope.opened), slope.trace())
                self.assertEqual(sorted(slope.entries), ["Cody", "May"], "each through the original volume once")
                self.assertEqual(slope.placed, [], "on its own skates" + slope.trace())
                slope.run(0.1)
                self.assertFalse(slope.state.bEngaged)

    def test_the_first_one_down_stays_down_and_nothing_fetches_it(self):
        slope = Slope("May")
        self.assertTrue(slope.run(120, lambda: slope.first is not None), slope.trace())
        self.assertIs(slope.first, slope.human)
        self.assertFalse(slope.regroup_allowed(), "no recall and no regroup takes the pair apart from the hole")
        at = slope.human.ActorLocation
        self.assertTrue(slope.run(20, lambda: slope.opened), slope.trace())
        self.assertLess(at.Distance(slope.human.ActorLocation), 1.0)

    def far_behind(self, human="May", **options):
        slope = Slope(human, **options)
        slope.run(1)
        slope.companion.mode = "ice"
        return slope

    def test_a_companion_25000_behind_is_brought_before_the_volume_and_goes_in_itself(self):
        slope = self.far_behind()
        for _ in range(60 * 120):
            if slope.human.held:
                break
            slope.companion.held = True
            slope.companion.ActorLocation = slope.line[4]
            slope.tick()
        slope.companion.held = False
        slope.placed.clear()
        before = len(slope.entries)
        self.assertTrue(slope.run(20, lambda: slope.opened), slope.trace())
        self.assertEqual(len(slope.placed), 1, slope.trace())
        _, _, x, y = slope.placed[0]
        self.assertGreater(flat(V(x, y, 0) - flat(slope.volume.ActorLocation)).Size(), 900, "before the trigger, not past it")
        self.assertEqual(len(slope.entries), before + 1)

    def test_without_a_way_it_enters_the_original_volume_itself(self):
        slope = Slope("Cody")
        slope.human.ActorLocation = slope.line[-1] - V(0, 0, 400)
        slope.human.along, slope.companion.ActorLocation = len(slope.line), slope.line[2]
        slope.state.MayTrail, slope.state.CodyTrail = subset.Array(), subset.Array()
        slope.height = lambda at: None
        self.assertTrue(slope.run(40, lambda: slope.opened), slope.trace())
        self.assertEqual(slope.entries, ["Cody", "May"])
        self.assertLess((slope.teleports[-1][1] - slope.volume.ActorLocation).Size(), 1.0, "into the trigger; its own overlap does the rest")

    def test_automatic_companion_off_still_ends_the_black_screen(self):
        slope = Slope("May", automatic=False)
        slope.run(5)
        self.assertFalse(slope.state.bEngaged, "nobody skates by itself")
        self.assertTrue(slope.run(150, lambda: slope.first is not None), slope.trace())
        self.assertTrue(slope.run(30, lambda: slope.opened), slope.trace())

    def test_the_companion_first_then_the_human(self):
        slope = Slope("May")
        slope.run(3)
        slope.companion.ActorLocation, slope.companion.jumping = slope.volume.ActorLocation, slope.now
        slope.run(4)
        self.assertIs(slope.first, slope.companion)
        self.assertEqual(slope.state.Step, "Waiting for Partner")
        self.assertFalse(slope.regroup_allowed())
        there = slope.companion.ActorLocation
        self.assertTrue(slope.run(150, lambda: slope.opened), slope.trace())
        self.assertLess(there.Distance(slope.companion.ActorLocation), 1.0)
        self.assertEqual(slope.placed, [])

    def test_a_switch_leaves_the_one_down_the_hole_there(self):
        slope = Slope("May", automatic=False)
        slope.companion.held = True
        self.assertTrue(slope.run(150, lambda: slope.human.held), slope.trace())
        slope.companion.held, slope.drives, slope.automatic = False, False, True
        slope.switch()
        self.assertEqual(slope.human.who, "Cody")
        slope.run(2)
        self.assertEqual(slope.state.Step, "Waiting for Partner")
        self.assertEqual([who for who, *_ in slope.placed], [])

    def test_a_companion_ahead_waits_and_one_that_lost_the_line_comes_back_to_it(self):
        slope = Slope("May")
        slope.companion.ActorLocation = slope.line[0] + (slope.line[1] - slope.line[0]) * 0.5
        slope.run(2)
        self.assertEqual(slope.state.Step, "Waiting for Partner", slope.trace())
        slope.run(10)
        self.assertEqual(slope.state.Step, "Skiing", slope.trace())
        slope.companion.ActorLocation = slope.companion.ActorLocation - V(0, 0, 9000)
        slope.run(4)
        self.assertEqual(len(slope.placed), 1, slope.trace())
        self.assertLess(slope.state.Behind, 9000)
        self.assertGreater(slope.companion.movement.Velocity.Size(), 1500, "it goes on at the speed of the line")

    def test_death_restart_unload_recall_and_coop(self):
        for change in (lambda s: setattr(s, "loading", True), lambda s: setattr(s, "shut", True), lambda s: setattr(s, "recall", True)):
            slope = Slope("May")
            slope.run(3)
            self.assertTrue(slope.state.bEngaged)
            change(slope)
            slope.run(0.1)
            self.assertFalse(slope.state.bEngaged)
            self.assertIsNone(slope.claims[-1])
        slope = Slope("May")
        slope.run(8)
        slope.human.ActorLocation, slope.human.along = slope.line[0], 1
        slope.run(0.2)
        self.assertLess(slope.state.MayTrail.Num(), 40, "a restart starts a new line")
        slope = Slope("May", solo=False)
        slope.run(5)
        self.assertFalse(slope.state.bEngaged)

    def test_it_ends_beside_a_human_who_stops(self):
        slope = Slope("May")
        slope.run(4)
        slope.drives = False
        self.assertTrue(slope.run(12, lambda: not slope.state.bEngaged), slope.trace())
        self.assertLess(slope.companion.ActorLocation.Distance(slope.human.ActorLocation), 1300)

    def test_the_original_end_needs_both(self):
        self.assertIn("ClearPlayerFades", original("Peanuts/Fades/FadeStatics.as"))
        for word in ("ActivateProgressPoint", "ClearPlayerFades", "OnPlayerEnter", "UnblockCapabilities"):
            self.assertNotIn(word, source(RACE) + source(RUN), "the level ends its own black screen")


# ------------------------------------------------------------------ the crossings of the ice cave and the two ledges under the tower

# Highest floor in tens of units every 200 uu, measured from the cooked meshes; "-" is a hole. Rows run along Y, columns along X.
SUMMIT_FLOOR = (-12600, -69800, [
        "2226 2225 2228 2224 2223 2224 2224 2224 2222 2283 2252 2285 2238 2281 2278 2047 2048 2221 2224 2222 2129 2131 2123 2279 2279 2279 2279 2283 2281 2277 2279 2290 2293 2296 2306 2315",
        "2231 2346 2351 2364 2357 2272 2376 2366 2282 2284 2281 2283 2279 2278 2278 2038 2040 2226 2228 2228 2227 2212 - 2274 2274 2273 2273 2272 2271 2271 2278 2292 2294 2296 2303 2316",
        "2244 2318 2324 2329 2324 2323 2304 2331 2277 2278 2276 2275 2274 2274 2272 2213 2217 2228 2231 2229 2229 2218 - 2263 2268 2267 2267 2266 2265 2265 2279 2294 2296 2298 2300 2305",
        "2275 2296 2297 2298 2300 2300 2278 2329 2271 2270 2270 2269 2268 2268 2266 2216 2224 2234 2231 2235 2230 2222 2214 2230 2262 2261 2261 2260 2260 2259 2268 2295 2297 2299 2301 2302",
        "2270 2296 2296 2276 2268 2301 2302 2329 2265 2264 2264 2263 2263 2262 2261 2239 2247 2247 2247 2246 2247 2229 2231 2252 2256 2256 2255 2255 2254 2253 2347 2293 2298 2300 2302 2304",
        "2291 2295 2296 2298 2299 2300 2301 2328 2259 2259 2258 2257 2257 2256 2254 2240 2229 2222 2220 2221 2221 2230 2231 2240 2249 2249 2249 2249 2248 2247 2368 2295 2298 2300 2302 2302",
        "2294 2296 2297 2298 2298 2299 2300 2327 2272 2253 2253 2251 2250 2256 2250 2241 2232 2219 2218 2219 2219 2231 2232 2243 2234 2232 - - - - 2376 2298 2300 2302 2304 2303",
        "2295 2296 2298 2299 2297 2298 2299 2300 2248 2247 - 2245 2250 2266 2256 2241 2230 2218 2218 2218 2218 2229 2232 2246 2246 2233 - - - - 2377 2297 2299 - 2304 -",
        "2292 2266 2293 2295 2298 2300 2300 2283 - - - - 2253 2256 2251 2239 2228 2217 2218 2219 2219 2231 2233 2243 2240 2231 - - - - 2370 2300 2302 2304 2305 2298",
        "2293 2297 2297 2297 2300 2301 2303 2276 - - - - 2248 2261 2249 2236 2230 2221 2218 2219 2219 2230 2235 2235 2236 - - - - - 2352 2300 2301 2303 2305 2306",
        "2296 2298 2305 2303 2301 2303 2304 2281 2275 - - - 2245 2256 2263 2236 2238 2222 2218 2218 2217 2234 2234 2222 - - - - - - 2272 2300 2305 2308 2309 2312",
        "2300 2306 2305 2304 2304 2304 2305 2300 2266 - - - - 2252 2250 2253 2249 2225 2218 2219 2219 2222 2228 2252 2220 - - - - 2255 2270 2301 2306 2312 2313 2318",
])
LEDGE_FLOOR = (-13400, -75200, [
        "- - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - 2058 2063 2067 2070 2086 2086 2086 2081 2083",
        "- - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - 2064 2113 2074 2085 2086 2086 2086 2145 2091",
        "- - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - 2092 2086 2085 2085 2147 2092 2093 2097",
        "- - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - 2106 2121 2086 2142 2110 2098 2100 2105",
        "2052 2049 2047 2044 - - - - - - - - - - - - - - - - - - - - - - 2085 2101 2087 2103 2105 2105 2106 2104 2104 2085 1798 1783 2103 2105 2105",
        "2062 2061 2059 2058 2054 - - - - - - - - - - - - - - - - - 2102 2104 2102 2102 2107 2105 2101 2103 2104 2105 2106 2109 2106 2106 2104 1757 1747 1747 1743",
        "2133 2073 2073 2085 2069 - - - - - - - - - - - 2086 2088 2087 2104 2102 2101 2102 2103 2105 2105 2106 2105 2109 2108 2107 2107 2108 2109 2107 2107 2104 2099 1738 1737 1737",
        "2169 2083 2086 2091 2086 2076 2078 - - - - - - - - - 2135 2141 2141 2101 2104 2105 2107 2108 2109 2108 2109 2109 2109 2109 2111 2111 2111 2111 2107 2108 2107 2102 1732 1733 1734",
        "2156 2152 2172 2168 2099 2101 2085 - - - - - - - - - 2140 2140 2139 2138 2107 2109 2111 2112 2110 2111 2111 2111 2110 2113 2111 2113 2109 2109 2107 2107 2104 2101 1729 1730 1731",
        "2178 2154 2175 2156 2124 2106 2095 - 2103 2083 - - 2118 - - - 2138 2137 2136 2136 2109 2113 2111 2113 2111 2114 2112 2110 2111 2114 2111 2111 2111 2108 2103 2100 2101 2098 1729 1730 1730",
        "2178 2176 2153 2173 2131 2112 2095 2116 2135 2125 2125 2122 2126 2125 2101 2094 2135 2134 2134 2133 2107 2111 2113 2111 2109 2111 2112 2109 2109 2110 2108 2110 2108 2105 2098 2100 2096 2091 1731 1729 1730",
        "2178 2165 2134 2138 2139 2107 2107 - 2133 2133 2137 2136 2139 2135 2120 2126 2132 2132 2131 2130 2129 2109 2111 2109 2111 2110 2108 2110 2105 2109 2106 2108 2104 2092 2094 2090 1846 1748 1734 1730 1728",
        "2144 2137 2141 2147 2152 - 2131 - - - 2127 2149 - 2145 2139 2134 2129 2129 2128 2128 2126 2106 2109 2106 2108 2107 2106 2102 2106 2104 2102 - - - - - 2072 1818 1749 1729 1728",
])


class Ground:
    """A measured height field: a floor more than a step higher is a wall, a hole or a deep step is a fall."""

    def __init__(self, data):
        self.x, self.y, rows = data
        self.rows = [[None if cell == "-" else float(cell) * 10 for cell in row.split()] for row in rows]

    def cell(self, row, column):
        return self.rows[row][column] if 0 <= row < len(self.rows) and 0 <= column < len(self.rows[0]) else None

    def at(self, x, y):
        down, across = (y - self.y) / 200, (x - self.x) / 200
        row, column = math.floor(down), math.floor(across)
        corners = [self.cell(row + i, column + j) for i in (0, 1) for j in (0, 1)]
        if None in corners or max(corners) - min(corners) > 180:
            return self.cell(round(down), round(across))
        down, across = down - row, across - column
        return (corners[0] * (1 - across) + corners[1] * across) * (1 - down) + (corners[2] * (1 - across) + corners[3] * across) * down


class OnGround:
    """Course steps over a height field instead of boxes."""

    def height(self, at):
        raise NotImplementedError

    def floor(self, at, under=60.0):
        height = self.height(at)
        return height if height is not None and height <= at.Z + under else None

    def trace_floor(self, top, bottom, *rest):
        if abs(top.X - bottom.X) > 1:
            return self.blocked
        height = self.height(top)
        if height is None or height > top.Z or height < bottom.Z:
            return False
        rest[4].bBlockingHit, rest[4].ImpactNormal, rest[4].ImpactPoint = True, V(0, 0, 1), V(top.X, top.Y, height)
        return True

    def walls(self, at):
        return at, None

    def step(self, player):
        if player.mode == "launch":
            return
        before, mode = player.ActorLocation, player.mode
        Course.step(self, player)
        height = self.height(player.ActorLocation)
        if height is not None and height > player.ActorLocation.Z + 60:
            at = player.ActorLocation
            player.ActorLocation = V(before.X, before.Y, at.Z if player.mode == "air" and mode == "air" else before.Z)
            if mode == "ground" and player.mode == "air" and player.velocity.Z <= 0:
                player.mode = "ground"


class Cave(last.IceCave):
    """The player attraction cave with the shelves before the two ledges, shared with B6E9C4."""

    GROUND = last.IceCave.GROUND + (((-22600, -120400), (-19900, -117500), 10656),)

    def stand(self, human, companion):
        for player, place in ((self.human, human), (self.companion, companion)):
            player.ActorLocation, player.mode, player.velocity = W(*place), "ground", V()
        self.want_side = None
        return self


# Log 073, level coordinates: May on WoodenStructure_Platform_66 (right ledge), the shelf before the bowl and the first shelf over the gap.
PLATFORM_66, PLATFORM_134 = (-18297, -108889, 12240), (-25011, -107013, 12230)
RIM, SECOND_SHELF, FIRST_SHELF, BRIDGE = (-23000, -112700, 12420), (-20751, -119485, 10656), (-14047, -117645, 9750), (-15600, -122900, 10600)


class CrossingTests(unittest.TestCase):
    def test_platform_66_sends_the_companion_to_the_far_ledge(self):
        for human in ("May", "Cody"):
            cave = Cave(human).stand(PLATFORM_66, (-18500, -109700, 12240))
            self.assertTrue(cave.run(40, lambda: cave.state.bReady), cave.trace())
            self.assertEqual(cave.rules.SideName(cave.side(cave.companion)), "left ledge")
            self.assertIn("right ledge, companion on left ledge", cave.state.Places)
            self.assertEqual(cave.state.Step, "Preparing Attraction")
            self.assertEqual(cave.placed, [], "it takes its own way" + cave.trace())
            cave.asks = True
            seen = set()
            self.assertTrue(cave.run(5, lambda: seen.add(str(cave.state.Step)) or cave.both()), cave.trace())
            self.assertIn("Crossing Together", seen)

    def test_the_order_of_the_shelves(self):
        rank = Cave().rules.RankOf
        self.assertEqual([rank(W(*at)) for at in (BRIDGE, FIRST_SHELF, SECOND_SHELF, RIM, PLATFORM_66, PLATFORM_134, (-21129, -107512, 12250))], [0, 1, 2, 3, 4, 4, 5])
        self.assertEqual(rank(W(-22925, -130030, 8957)), -1, "before the ice wall")

    def test_a_companion_left_ahead_keeps_its_place_until_the_human_crosses(self):
        for ahead, behind in ((FIRST_SHELF, BRIDGE), (SECOND_SHELF, FIRST_SHELF), (PLATFORM_66, RIM), (PLATFORM_134, RIM)):
            for automatic in (True, False):
                cave = Cave("May", automatic=automatic).stand(ahead, behind)
                cave.switch()
                before = cave.companion.ActorLocation
                cave.run(30)
                self.assertEqual((cave.state.Step, cave.state.bAhead), ("Waiting Across Gap", True), cave.trace())
                self.assertLess(before.Distance(cave.companion.ActorLocation), 1.0)
                self.assertEqual(cave.placed, [])
                self.assertIsNotNone(cave.station["SeparatedPuzzle"](), "no regroup and no follow")
                self.assertTrue(cave.rules.CarriesRider(cave.companion))
                cave.companion.pull.AttractionState = cave.PERCH
                cave.run(0.1)
                self.assertEqual(cave.state.Step, "Magnetic Launch")
                cave.human.mode = "air"
                cave.human.ActorLocation = cave.companion.ActorLocation + V(0, 0, 200)
                cave.run(0.05)
                self.assertTrue(cave.state.bAhead, "near it in the air is no arrival")
                cave.companion.pull.AttractionState, cave.human.mode, cave.human.ActorLocation = cave.IDLE, "ground", cave.companion.ActorLocation + V(150, 0, 0)
                cave.run(0.1)
                self.assertFalse(cave.state.bAhead, cave.trace())

    def test_a_recall_is_the_human_s_own_decision(self):
        cave = Cave("May").stand(BRIDGE, FIRST_SHELF)
        cave.run(1)
        self.assertTrue(cave.state.bAhead)
        cave.recall = True
        cave.run(0.1)
        self.assertFalse(cave.state.bAhead)
        self.assertIsNone(cave.station["SeparatedPuzzle"]())

    def test_only_the_one_behind_launches_to_the_human(self):
        cave = Cave("May").stand(BRIDGE, FIRST_SHELF)
        self.assertFalse(cave.rules.Takes(cave.companion, cave.human))
        cave = Cave("May").stand(FIRST_SHELF, BRIDGE)
        self.assertTrue(cave.rules.Takes(cave.companion, cave.human))

    def test_coop_death_and_unload_free_it(self):
        self.assertFalse(Cave("May", solo=False).stand(BRIDGE, FIRST_SHELF).run(3, lambda: False))
        for change in (lambda s: setattr(s, "loading", True), lambda s: setattr(s, "shut", True), lambda s: s.kill(s.human)):
            cave = Cave("May").stand(BRIDGE, FIRST_SHELF)
            cave.run(1)
            change(cave)
            cave.run(0.1)
            self.assertFalse(cave.state.bAhead)


class Summit(OnGround, last.IceCave):
    """The two ledges of SnowGlobe_Mountain_WindWalk_BP over the last gust, on the measured ground."""

    GROUND_DATA = Ground(SUMMIT_FLOOR)

    def build(self):
        super().build()
        self.state.Site, self.state.Goal = ENUMS["EItoMeetSite::Summit"], Named("BothPlayerTrigger_EndWindWalk")
        for player, x in ((self.human, -12000), (self.companion, -12300)):
            player.ActorLocation = W(x, -68000, 22960)

    def height(self, at):
        height = self.GROUND_DATA.at(at.X, at.Y)
        return None if height is None else height + FRAME.Z

    def world(self):
        for player in self.players.values():
            player.ActorCenterLocation = player.ActorLocation + V(0, 0, 90)
            if not player.dead:
                self.launch(player)


class SummitTests(unittest.TestCase):
    """The last puzzle of the chapter: BothPlayerTrigger_EndWindWalk(_MidAirAttraction), then the sequence to the tower."""

    def ready(self, human, side, **options):
        summit = Summit(human, **options)
        summit.want_side = side
        self.assertTrue(summit.run(60, lambda: summit.state.bReady), f"{human} {side} {options}" + summit.trace())
        return summit

    def test_the_companion_takes_the_other_ledge_and_both_meet_in_the_end_volume(self):
        for human in ("May", "Cody"):
            for side in ("Left", "Right"):
                for speed in (1.0, 2.0):
                    summit = self.ready(human, side, speed=speed)
                    self.assertEqual(summit.placed, [], "it walks and jumps there" + summit.trace())
                    self.assertEqual(summit.side(summit.companion), summit.rules.Opposite(summit.side(summit.human)))
                    middle = (summit.human.ActorLocation + summit.companion.ActorLocation) * 0.5 - FRAME
                    self.assertTrue(-9244 < middle.X < -8244 and -68892 < middle.Y < -65132, middle)
                    summit.asks = True
                    self.assertTrue(summit.run(5, summit.both), summit.trace())
                    self.assertEqual(summit.single, 0, "a single launch does not end the chapter")

    def test_a_switch_keeps_both_ledges(self):
        summit = self.ready("May", "Left")
        before = {who: player.ActorLocation for who, player in summit.players.items()}
        summit.want_side = None
        summit.switch()
        self.assertTrue(summit.run(10, lambda: summit.state.bReady), summit.trace())
        for who, at in before.items():
            self.assertLess(at.Distance(summit.players[who].ActorLocation), 1.0)

    def test_it_holds_its_ledge_while_the_human_crosses_the_wind(self):
        summit = Summit("May")
        summit.want_side = None
        summit.human.ActorLocation, summit.companion.ActorLocation = W(-10200, -68400, 22500), W(-11743, -68106, 22930)
        summit.run(10)
        self.assertEqual(summit.state.Step, "Waiting Across Gap", summit.trace())
        self.assertEqual(summit.placed, [])

    def test_the_place_decides_which_crossing_is_on(self):
        text = source("ItoIceMeet.as")
        state, found = last.shared("ItoIceMeet.as"), {"cave": Named("PlayerTrigger_ReachedSync"), "top": Named("BothPlayerTrigger_EndWindWalk")}
        for actor in found.values():
            actor.IsActorBeingDestroyed = lambda: False

        def frame(level, name, placed, out):
            out.X, out.Y, out.Z = FRAME.X, FRAME.Y, FRAME.Z
            return True

        clock = NS(now=100.0)
        resolve = full.rules("ItoIceMeet.as", "ItoIceMeet", ["Resolve"], {"ItoMechanisms": NS(FrameOf=frame, PlacedPath=lambda level, name: level), "System": NS(IsValid=lambda actor: actor is not None),
            "Time": NS(GetRealTimeSeconds=lambda: clock.now), "FindObject": lambda _, path: found["top" if "WindWalk" in path else "cave"], "Cast": lambda _, thing: thing,
            "UItoIceMeetState": NS(Get=lambda: state), **subset.constants(text), "Cave": "cave", "Climb": "WindWalk", "GoalName": "", "EndName": ""})["Resolve"]
        self.assertTrue(resolve(state, W(-18297, -108889, 12240)))
        self.assertIs(state.Goal, found["cave"])
        state.bAhead = True
        self.assertFalse(resolve(state, W(-11743, -68106, 22986)), "an open crossing ends first")
        state.bAhead = False
        self.assertTrue(resolve(state, W(-11743, -68106, 22986)))
        self.assertIs(state.Goal, found["top"])


# ------------------------------------------------------------------ the climb against the wind


class Climb(OnGround, Course):
    """The hill to the narrow ledge: slopes between the signs, the measured ground from the first checkpoint on. The wind only moves the human."""

    MODULE, OWN, LOOP = "ItoWindWalk.as", "ItoWindWalk", "ItoWindWalkCapability.as"
    LIVE = ("CarriesRider", "Describe")
    IDLE, CHARGE, LAUNCHING, PERCH, LEAVE, STUN = range(6)
    GROUND_DATA = Ground(LEDGE_FLOOR)

    def build(self):
        self.state.Goal, self.shut, self.blocked, self.riding, self.meets, self.held, self.let_go = Named("Checkpoint_WindWalk_2"), False, False, False, False, None, 0
        for player in self.players.values():
            player.pull = NS(AttractionState=self.IDLE)

    def stubs(self):
        return {"Resolve": lambda _: not self.shut}

    def more(self):
        return {"UMagneticPlayerAttractionComponent": NS(Get=lambda p: p.pull), "ItoIceMeet": NS(CarriesRider=lambda _: self.meets), "ItoSnowGlobe": NS(MagnetOf=lambda _: self.held),
                "EMagneticPlayerAttractionState": NS(Inactive=self.IDLE, Charging=self.CHARGE, Launching=self.LAUNCHING, Perching=self.PERCH, LeavingPerch=self.LEAVE, DoubleLaunchStun=self.STUN)}

    def scope(self):
        scope = super().scope()

        def drop(_):
            self.held, self.let_go = None, self.let_go + 1

        scope["ItoAssist"].__dict__.update(RequestLetGo=drop)
        return scope

    def stand(self, human, companion):
        for player, at in ((self.human, human), (self.companion, companion)):
            at = self.rules.Post(at) if isinstance(at, int) else W(*at)
            player.ActorLocation, player.mode, player.velocity = V(at.X, at.Y, self.height(at) or at.Z), "ground", V()
        return self

    def height(self, at):
        measured = self.GROUND_DATA.at(at.X, at.Y) if at.Y > -75300 else None
        if at.Y > -75300:
            return None if measured is None else measured + FRAME.Z
        total, weights = 0.0, 0.0
        for index in range(8):
            start, end = self.rules.Post(index), self.rules.Post(index + 1)
            leg, off = flat(end - start), flat(at - start)
            share = max(0.0, min(1.0, off.DotProduct(leg) / leg.DotProduct(leg)))
            away = flat(off - leg * share).Size()
            if away < 4000:
                weight = (away + 1.0) ** -4
                total, weights = total + weight * (start.Z + (end.Z - start.Z) * share), weights + weight
        return total / weights if weights else None

    def world(self):
        if self.riding:
            self.human.mode, self.human.ActorLocation = "launch", self.companion.ActorLocation + V(0, 0, 150)
        for player in self.players.values():
            player.ActorCenterLocation = player.ActorLocation + V(0, 0, 90)

    def ride(self, on):
        self.riding = on
        self.companion.pull.AttractionState = self.PERCH if on else self.IDLE
        if not on:
            self.human.mode, self.human.ActorLocation = "ground", self.companion.ActorLocation + V(60, 0, 0)

    def at_post(self, index):
        return self.state.Step == "Waiting for Partner" and flat(self.companion.ActorLocation - self.rules.Post(index)).Size() < 200


class ClimbTests(unittest.TestCase):
    """SnowGlobe_Mountain_WindWalk_BP: 'Keep going, we can make it through together'."""

    def test_the_companion_goes_one_post_ahead_and_waits(self):
        for human in ("May", "Cody"):
            for speed in (1.0, 2.0):
                climb = Climb(human, speed=speed).stand((-13420, -95500, 13580), (-13420, -95800, 13560))
                climb.run(1)
                self.assertEqual(climb.state.Step, "Walking Against Wind", climb.trace())
                self.assertTrue(climb.run(20, lambda: climb.at_post(1)), climb.trace())
                climb.run(5)
                self.assertTrue(climb.at_post(1), "it does not run on alone")
                self.assertEqual(climb.placed, [])

    def test_launch_after_launch_reaches_the_cover_past_the_narrow_ledge(self):
        for human in ("May", "Cody"):
            climb, posts = Climb(human).stand(1, 1), []
            climb.run(1)
            while len(posts) < 12 and 18 not in posts:
                self.assertTrue(climb.run(40, lambda: climb.state.Step == "Waiting for Partner"), climb.trace())
                posts.append(climb.state.Post)
                self.assertLess(climb.human.ActorLocation.Distance(climb.companion.ActorLocation), 7000, "in reach of the original launch")
                climb.companion.pull.AttractionState = climb.LAUNCHING
                climb.run(0.3)
                self.assertEqual(climb.state.Step, "Magnetic Launch")
                climb.companion.pull.AttractionState = climb.IDLE
                climb.human.ActorLocation = climb.companion.ActorLocation + V(80, 0, 0)
                climb.run(0.2)
            self.assertEqual(posts, [2, 3, 4, 5, 6, 7, 8, 12, 18], climb.trace())
            self.assertEqual(climb.placed, [], climb.trace())
            climb.run(4)
            self.assertFalse(climb.state.bEngaged)
            self.assertIsNone(climb.station["SeparatedPuzzle"]())

    def test_the_human_on_its_back_is_carried_on(self):
        climb = Climb("Cody").stand(1, 2)
        climb.run(1)
        climb.ride(True)
        self.assertTrue(climb.run(120, lambda: climb.state.Post == 12 and flat(climb.companion.ActorLocation - climb.rules.Post(12)).Size() < 200), climb.trace())
        self.assertEqual(climb.placed, [])
        climb.ride(False)
        climb.run(0.3)
        self.assertTrue(climb.state.bEngaged)

    def test_it_stays_ahead_after_a_switch_and_comes_back_into_reach_after_a_fall(self):
        climb = Climb("May").stand(4, 1)
        climb.switch()
        climb.run(3)
        self.assertGreaterEqual(climb.state.Post, 2)
        climb = Climb("May").stand(3, 5)
        climb.run(1)
        climb.run(5)
        self.assertGreaterEqual(climb.state.Post, 4, "within reach it waits where it is")
        climb.human.ActorLocation = climb.rules.Post(1)
        self.assertTrue(climb.run(40, lambda: climb.at_post(2)), climb.trace())

    def test_a_held_sign_is_let_go_before_it_walks(self):
        climb = Climb("May").stand(1, 1)
        climb.held = Named("BP_WindMagnet2")
        climb.run(2)
        self.assertEqual(climb.let_go, 1)

    def test_a_fall_off_the_climb_is_recovered_on_the_last_post(self):
        climb = Climb("May").stand(8, 12)
        climb.run(1)
        climb.companion.ActorLocation, climb.companion.mode = W(-11000, -75000, 14000), "air"
        climb.run(2)
        self.assertEqual(len(climb.placed), 1, climb.trace())

    def test_option_recall_unload_death_and_coop(self):
        for options in (dict(automatic=False), dict(solo=False)):
            climb = Climb("May", **options).stand(1, 1)
            climb.run(5)
            self.assertFalse(climb.state.bEngaged)
        for change in (lambda s: setattr(s, "recall", True), lambda s: setattr(s, "shut", True), lambda s: setattr(s, "meets", True), lambda s: s.kill(s.human), lambda s: setattr(s, "busy", True)):
            climb = Climb("May").stand(1, 1)
            climb.run(2)
            self.assertTrue(climb.state.bEngaged)
            change(climb)
            climb.run(0.1)
            self.assertFalse(climb.state.bEngaged)
            self.assertIsNone(climb.station["SeparatedPuzzle"]())


# ------------------------------------------------------------------ cues, frames and the anchor


class OwnershipTests(unittest.TestCase):
    def test_cues_never_hold_a_companion(self):
        """Every placed ABothPlayerTrigger whose only effect is a sound, a line or a hint, and the gameplay ones beside them."""
        text = source("ItoMechanisms.as")
        cue = full.rules("ItoMechanisms.as", "ItoMechanisms", ["IsCueOnly"], {})["IsCueOnly"]
        for name in ("BothPlayerTriggerEnableIcetrollVO", "Musictrigger_BridgeStingerOff", "MusicTrigger_Cageroom_3", "VO_LaserReminderBothPlayersTrigger", "BothPlayerTrigger_VO_Chess",
                     "BothPlayerTrigger_PlasmaBallHint", "BothPlayerTrigger_FanRoomBark", "Music_Trigger_Rail_Failsafe", "PlayerTrigger_Audio_Beetle_Footsteps_Wood_01", "Musictrigger_CrashHolding"):
            self.assertTrue(cue(subset.Text(name)), name)
        for name in ("BothPlayerTrigger_EndWindWalk", "BothPlayerTrigger_EndWindWalk_MidAirAttraction", "BothPlayerTrigger_CheckBothOnElevator", "BullBossFightArea", "ProgressTrigger_Elevator",
                     "BothPlayerTrigger_PipePuzzle", "BothPlayerTrigger_Chess", "BothPlayerTrigger_Generator", "BP_ClockworkMovingPlatform4"):
            self.assertFalse(cue(subset.Text(name)), name)
        self.assertIn("IsCueOnly(Actor.Name.ToString())", body(text, "AActor NearestCoop("))

    def test_the_frame_is_how_far_the_level_streams_in(self):
        anchor = Named("BP", ActorLocation=V(-21136, -107094, -37412))
        loaded = [anchor]
        frame_of = full.rules("ItoMechanisms.as", "ItoMechanisms", ["FrameOf"], {"FindObject": lambda *_: loaded[0], "Cast": lambda _, thing: thing, "PlacedPath": lambda *names: "/".join(names),
                                                                             "System": NS(IsValid=lambda thing: thing is not None)})["FrameOf"]
        out = V()
        state = NS(Frame=out)
        text = body(source("ItoMechanisms.as"), "bool FrameOf(")
        self.assertIn("OutFrame = Anchor.ActorLocation - Placed;", text)
        loaded[0] = None
        self.assertFalse(frame_of("a", "b", V(), state.Frame))

    def test_an_anchor_is_done_by_arrival_only(self):
        """Log 073 #07329-#07337: 480 uu apart, the hop ended as a crossing while the far ledge was still empty."""
        crossed = full.rules("ItoSnowGlobe.as", "ItoSnowGlobe", ["Crossed"], {})["Crossed"]
        may, cody = V(-18252, -109860, -37770), V(-18381, -110350, -37770)
        self.assertFalse(crossed(may, cody + V(100, 0, 0), cody), "they stood together before it")
        self.assertTrue(crossed(W(*BRIDGE), W(*FIRST_SHELF) + V(200, 0, 0), W(*FIRST_SHELF)))
        self.assertFalse(crossed(W(*BRIDGE), W(*BRIDGE) + V(300, 0, 0), W(*FIRST_SHELF)), "fell back")

    def test_the_launch_is_followed_to_the_landing(self):
        text = patched("Cake/LevelSpecific/SnowGlobe/Magnetic/PlayerAttraction/Capabilities/MagneticPlayerAttractionCapability.as")
        world = NS(now=10.0, posted=[], confirmed=[], grounded=False, active=True, ready=True)
        anchor = NS(ActorLocation=W(*FIRST_SHELF))
        human = NS(ActorLocation=W(*BRIDGE), OtherPlayer=anchor)
        crossed = full.rules("ItoSnowGlobe.as", "ItoSnowGlobe", ["Crossed"], {})["Crossed"]
        scope = {"PlayerOwner": human, "ItoStart": W(*BRIDGE), "ItoLandsUntil": 15.0, "MovementComponent": NS(IsGrounded=lambda: world.grounded),
                 "ItoCoopTask": NS(IsActive=lambda _: world.active, Ready=lambda _: world.ready, Post=lambda *a: world.posted.append(str(a[4])), Confirm=lambda _, why: world.confirmed.append(str(why))),
                 "ItoSnowGlobe": NS(Crossed=crossed)}
        watch, names = subset.load(re.sub(r'\bn"', '"', text), ["ItoWatchLanding", "ItoPostAnchor"], subset.Names("", {}), scope)[:2]
        watch["ItoWatchLanding"]()
        self.assertEqual((world.posted, world.confirmed), (["the human to land"], []))
        world.grounded, human.ActorLocation = True, W(*FIRST_SHELF) + V(150, 0, 0)
        watch["ItoWatchLanding"]()
        self.assertEqual(world.confirmed, ["the human landed on the companion's side"])

    def test_the_wall_is_no_anchor_and_ends_with_the_break(self):
        wall = last.Wall()
        wall.run(6)
        works = subset.load(source("ItoSecondHand.as"), ["WorksWall"], subset.Names("ItoSecondHand", ENUMS), {**wall.base(), "UItoSecondHandState": NS(Get=lambda: wall.state)})[0]["WorksWall"]
        self.assertTrue(works(), "before the human presses anything")
        self.assertLess(wall.side(wall.human.ActorLocation) * wall.side(wall.companion.ActorLocation), 0)
        wall.asks = True
        self.assertTrue(wall.run(6, lambda: wall.wall.BreakableComponent.Broken))
        wall.run(0.2)
        self.assertFalse(works())
        self.assertEqual(wall.state.Outcome, "the ice wall broke")
        wall = last.Wall()
        wall.run(6)
        wall.companion.ActorLocation = wall.human.ActorLocation + V(150, 0, 0)
        wall.run(0.2)
        self.assertFalse(works() and wall.state.bWall, "on the human's side after a recall it is not at its post")


if __name__ == "__main__":
    unittest.main()
