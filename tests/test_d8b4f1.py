"""D8B4F1: the explosion crossing of the Cuckoo Clock's final boss (log 067, ITO-H9ZS9Q, ITO-9FXZX5). The shipped rules run as
AngelScript (as_subset) against the measured platforms (clock_explosion) and the original time component's motion.
"""
import io
import math
import struct
import unittest
from types import SimpleNamespace as NS

import as_subset as subset
from clock_explosion import HOPS, NAMES, TOPS
from test_c9e4b7 import MODULE, NOTHING, PROGRESS, REVERSE, V, Maths, Named, nothing, run
from test_spaced_out_sidescroller import PAKS, body, original, placed, source, ue_assets

LEVEL = "Nuts/Content/Maps/Clockwork/UpperTower/Clockwork_ClockTowerLastBoss_BP.umap"
SEQUENCE = "Nuts/Content/Blueprints/LevelSpecific/Clockwork/UpperTower/Cutscenes/DS_Clockwork_UpperTower_LastBoss_Explosion.uasset"
DEBRIS = "Cake/LevelSpecific/Clockwork/Actors/LastBoss/Events/ExplosionEvent/ClockworkLastBossExplosionDebris.as"
TIME = "Cake/LevelSpecific/Clockwork/TimeControlMechanic/TimeControlActorComponent.as"
CHECKPOINTS = {1, 2, 3, 4, 5, 7, 8}
LAST = 9
EXIT = (-156450.0, -397870.0, 67930.0)
GRAVITY, JUMP, AIR_JUMP, AIR_SPEED = 2940.0, 1300.0, 1620.0, 800.0
SLACK = 2


def curve(samples, point):
    """Linear between the two measured moments around `point` (0-100)."""
    before, after = max(k for k in samples if k <= point), min(k for k in samples if k >= point)
    share = 0.0 if after == before else (point - before) / (after - before)
    return tuple(a + (b - a) * share for a, b in zip(samples[before], samples[after]))


def flight(rise, double):
    """Seconds until May comes down to `rise` with the original jump, the second one at the top of the first."""
    start, speed, spent = 0.0, JUMP, 0.0
    if double:
        spent = JUMP / GRAVITY
        start, speed = JUMP * JUMP / (2 * GRAVITY), AIR_JUMP
    root = speed * speed - 2 * GRAVITY * (rise - start)
    return None if root < 0 else spent + (speed + math.sqrt(root)) / GRAVITY


def reachable(order, point, margin=1.0):
    samples = HOPS[order]
    if not min(samples) <= point <= max(samples):
        return False
    flat, rise = curve(samples, point)
    if order == LAST:
        return flat <= 0.0
    seconds = flight(rise, True)
    return seconds is not None and flat * margin <= AIR_SPEED * seconds


class Timeline:
    """UTimeControlActorComponent.TickPointInTime with the values placed on the first explosion actor."""
    STEP, DRIFT, RATE = 0.25, 0.005, 0.5

    def __init__(self, point):
        self.point, self.speed = point, 0.0
        self.ForcedPlayerAction, self.bAddConstantProgression, self.TimeControlDeceleration = NOTHING, True, self.RATE

    def GetPointInTime(self):
        return self.point

    def tick(self, dt):
        action = self.ForcedPlayerAction
        wanted = {PROGRESS: self.STEP, REVERSE: -self.STEP}.get(action, self.DRIFT if self.bAddConstantProgression else 0.0)
        if action != NOTHING and wanted * self.speed <= 0:
            self.speed = 0.0
        change = self.RATE * dt
        self.speed += max(-change, min(change, wanted - self.speed))
        self.point = max(0.0, min(1.0, self.point + self.speed * dt))
        if (self.point >= 1.0 and action == PROGRESS) or (self.point <= 0.0 and action == REVERSE):
            self.ForcedPlayerAction = NOTHING


class Crossing:
    """Human May, companion Cody. She jumps `patience` seconds after time stood still, unless `jumps_when` decides otherwise."""

    def __init__(self, stand=1, point=0.0, patience=0.6, fps=60, connected=True):
        self.now, self.dt, self.patience = 100.0, 1.0 / fps, patience
        self.time = Timeline(point)
        self.debris = {i: Named(name, DebrisProgressionIndex=i, ConnectedDebris=None, ConnectedCheckpoint=object() if i in CHECKPOINTS else None,
            CheckpointLocation=NS(WorldLocation=V())) for i, name in NAMES.items()}
        if connected:
            for i in (1, 2, 3, 4, 5, 7, 8):
                self.debris[i].ConnectedDebris = self.debris[i + 1]
        order = [9, 4, 1, 7, 2, 8, 6, 3, 5]
        self.may = Named("May", cody=False, ActorLocation=V())
        self.stand, self.checkpoint, self.floor_lost = stand, stand if stand in CHECKPOINTS else None, False
        self.flying, self.dead_until, self.still = None, None, 0.0
        self.notes, self.confirmed, self.steps, self.landings, self.deaths, self.moved_in_air = [], [], [], [stand], [], 0.0
        self.targets_in_air, self.done = set(), False
        self.explosion = NS(TimeComp=self.time, bScrubEnabled=True)
        self.state = NS(Explosion=self.explosion, Debris=subset.Array(self.debris[i] for i in order), Exit=NS(ActorLocation=V(*EXIT)), bDrivesTime=False,
            bDrifts=False, Drive=NOTHING, TimePoint=0.0, TimeSpeed=0.0, TimeAt=-100.0, bCrossing=False, bHandedOver=False, HandOvers=0, LastDebris=None,
            Landing=None, LandingAt=-100.0, AirSince=-1.0, bMayDead=False, ReadyFrom=-1, Progress="", NextSeenAt=V(), NextSpeed=0.0)
        self.calls, _ = run(MODULE, "ItoClockBoss", ["DebrisUnder", "IndexOf", "DebrisAt", "NextDebris", "AtLastPlatform", "RespawnDebris", "TimeFrom", "TopOf",
            "IsTimeStill", "Percent", "NextName", "DescribeStep", "WatchCrossing", "ForgetCrossing", "NoteMay", "NoteMayDeath", "ConfirmLanding", "TickRebuild",
            "MeasureTime", "MayRides", "SteerTime", "NoteReady"], {
            "Player": self.may, "Now": lambda: self.now, "NoteBoss": lambda _, text: self.notes.append(str(text)), "DescribeGap": lambda _: "gap",
            "ActorName": lambda a: "none" if a is None else str(a.Name.ToString()), "IsGrounded": lambda _: self.grounded(),
            "IsPlayerDead": lambda _: self.dead_until is not None, "FloorOf": lambda _: self.floor(), "Cast": lambda _, thing: thing,
            "ItoAuthority": NS(Confirm=lambda text: self.confirmed.append(str(text))), "EItoCompanionMode": NS(BossSequence=0),
            "Claim": lambda *args: self.steps.append(str(args[2])), "FMath": type("M", (Maths,), {"RoundToInt": staticmethod(round)})})

    def grounded(self):
        return self.flying is None and self.dead_until is None and not self.floor_lost

    def floor(self):
        return self.debris[self.stand] if self.grounded() and self.stand else None

    def target(self):
        return self.calls["TimeFrom"](self.calls["IndexOf"](self.state.LastDebris))

    def jump(self):
        self.flying = (self.now + 0.9, reachable(self.stand, self.time.point * 100))

    def land(self):
        hit = self.flying[1]
        self.flying = None
        if not hit:
            self.die()
        elif self.stand == LAST:
            self.explosion.bScrubEnabled, self.done = False, True
        else:
            self.stand += 1
            self.landings.append(self.stand)
            self.checkpoint = self.stand if self.stand in CHECKPOINTS else self.checkpoint

    def die(self):
        self.flying, self.dead_until = None, self.now + 2.0
        self.deaths.append(self.stand)

    def tick(self):
        self.calls["WatchCrossing"](self.state)
        if not self.done:
            before = self.target()
            self.calls["TickRebuild"](self.state)
            if self.flying is not None and self.target() != before:
                self.targets_in_air.add((before, self.target()))
        point = self.time.point
        self.time.tick(self.dt)
        if self.flying is not None:
            self.moved_in_air += abs(self.time.point - point)
        self.now += self.dt
        if self.flying is not None and self.now >= self.flying[0]:
            self.land()
        if self.dead_until is not None and self.now >= self.dead_until:
            self.dead_until, self.stand = None, self.checkpoint
            self.landings.append(self.stand)

    def play(self, limit=180.0, act=None):
        end = self.now + limit
        while self.now < end and not self.done:
            self.tick()
            if not self.grounded() or self.done:
                self.still = 0.0
                continue
            ready = self.calls["IsTimeStill"](self.state) and self.state.LastDebris is self.debris[self.stand]
            self.still = self.still + self.dt if ready else 0.0
            if act is not None and act(self):
                continue
            if self.still >= self.patience:
                self.still = 0.0
                self.jump()
        self.calls["WatchCrossing"](self.state)
        return self


class RouteDataTests(unittest.TestCase):
    """The measured route is the installed game's: placed actors, sequence curves and the exit."""

    def test_order_checkpoints_and_the_two_platforms_without_a_next_one(self):
        actors = {n: v for n, (c, v, _) in placed(LEVEL).items() if c == "BP_ClockworkLastBossExplosionDebris_C"}
        self.assertEqual({v["DebrisProgressionIndex"]: n for n, v in actors.items()}, NAMES)
        self.assertEqual({v["DebrisProgressionIndex"] for v in actors.values() if v.get("ConnectedCheckpoint")}, CHECKPOINTS)
        self.assertEqual({v["DebrisProgressionIndex"] for v in actors.values() if not v.get("ConnectedDebris")}, {6, LAST})
        for values in actors.values():
            if values.get("ConnectedDebris"):
                following = str(values["ConnectedDebris"]).split(".")[-1]
                self.assertEqual(actors[following]["DebrisProgressionIndex"], values["DebrisProgressionIndex"] + 1)

    def test_the_exit_is_the_trigger_below_the_last_platform(self):
        name = subset.constants(source(MODULE)) and "PlayerTrigger_1"
        self.assertIn(f'const FString ExitTrigger = "{name}";', source(MODULE))
        _, _, (_, _, location) = placed(LEVEL)[name]
        self.assertLess(math.dist(location, EXIT), 1.0)

    def test_the_time_component_values(self):
        if not PAKS.is_dir():
            self.skipTest("game paks not installed")
        package = ue_assets.Package(*ue_assets.read_asset(sorted(PAKS.glob("*.pak")), LEVEL))
        values = next(package.values(i) for i in range(1, len(package.exports) + 1) if package.path(i).endswith("ClockworkLastBossFirstExplosionActor_1.TimeComp"))
        self.assertEqual((values["TimeStepMultiplier"], round(values["ConstantIncreaseValue"], 4), values["TimeControlDeceleration"]),
            (Timeline.STEP, Timeline.DRIFT, Timeline.RATE))
        self.assertTrue(values["bUseDeceleration"])

    def test_the_measured_tops_follow_the_sequence_curves(self):
        """Debris9 is placed unscaled with an axis-aligned base, so its curves alone give its level position."""
        if not PAKS.is_dir():
            self.skipTest("game paks not installed")
        package = ue_assets.Package(*ue_assets.read_asset(sorted(PAKS.glob("*.pak")), SEQUENCE))
        track = self.track(package, "BP_ClockworkLastBossExplosionDebris9")
        _, _, (axes, _, base) = placed(LEVEL)[NAMES[7]]
        for tenth in range(11):
            offset = [self.at(track[k], tenth * 0.7) for k in ("Translation", "Translation[1]", "Translation[2]")]
            root = [base[k] + sum(offset[j] * axes[j][k] for j in range(3)) for k in range(3)]
            self.assertLess(abs(math.dist(root, TOPS[7][tenth]) - math.dist((0, 0, 0), (-580, -230, 10))), 3.0, tenth)

    def track(self, package, binding):
        scene = package.values(package.exports_of_class("MovieScene")[0])
        raw = scene["ObjectBindings"]
        stream = io.BytesIO(raw)
        count = struct.unpack("<i", stream.read(4))[0]
        package._name(stream), package._name(stream), stream.read(8), package._name(stream), stream.read(17)
        for _ in range(count):
            found = package._tagged(stream, len(raw))
            if found["BindingName"] == binding:
                parent = next(t for t in found["Tracks"] if "3DTransformTrack" in t)
                section = next(i for i in range(1, len(package.exports) + 1) if package.path(i).startswith(parent + "."))
                return {k: self.keys(v) for k, v in package.values(section).items() if k.startswith("Translation")}
        raise LookupError(binding)

    @staticmethod
    def keys(raw):
        count = struct.unpack_from("<i", raw, 6)[0]
        times = struct.unpack_from(f"<{count}i", raw, 10)
        start = 18 + 4 * count
        rows = [struct.unpack_from("<3f", raw, start + 28 * i) + (raw[start + 28 * i + 24],) for i in range(count)]
        return [(t / 24000, v, a * 24000, l * 24000, mode) for t, (v, a, l, mode) in zip(times, rows)]

    @staticmethod
    def at(keys, second):
        for (t0, v0, _, leave, mode), (t1, v1, arrive, _, _) in zip(keys, keys[1:]):
            if t0 <= second <= t1:
                u, span = (second - t0) / (t1 - t0), t1 - t0
                if mode == 1:
                    return v0
                if mode == 0:
                    return v0 + (v1 - v0) * u
                p1, p2 = v0 + leave * span / 3, v1 - arrive * span / 3
                return (1 - u) ** 3 * v0 + 3 * u * (1 - u) ** 2 * p1 + 3 * u * u * (1 - u) * p2 + u ** 3 * v1
        return keys[-1][1] if keys and second > keys[0][0] else keys[0][1] if keys else 0.0


class ReachTests(unittest.TestCase):
    def setUp(self):
        self.calls, _ = run(MODULE, "ItoClockBoss", ["TimeFrom"])

    def test_every_held_moment_is_a_normal_jump_even_at_the_edge_of_the_tolerance(self):
        self.assertAlmostEqual(subset.constants(source(MODULE))["TimeSlack"] * 100, SLACK)
        for order in range(1, LAST + 1):
            held = self.calls["TimeFrom"](order) * 100
            for point in (held - SLACK, held, held + SLACK):
                if point <= 100:
                    self.assertTrue(reachable(order, point, 1.4), (NAMES[order], point))

    def test_most_held_moments_need_no_second_jump(self):
        for order in range(1, LAST):
            flat, rise = curve(HOPS[order], self.calls["TimeFrom"](order) * 100)
            self.assertLess(flat, AIR_SPEED * flight(rise, False), NAMES[order])

    def test_no_single_moment_serves_every_platform(self):
        self.assertFalse(any(all(reachable(order, point) for order in range(1, LAST + 1)) for point in range(0, 101, 2)))

    def test_debris2_5_was_never_reachable_from_debris7_5(self):
        for tenth in range(11):
            here, there = TOPS[9][tenth], TOPS[1][tenth]
            rise = there[2] - here[2]
            seconds = flight(rise, True)
            self.assertFalse(seconds is not None and math.dist(here[:2], there[:2]) < AIR_SPEED * seconds and rise > -2500, tenth)


class CrossingTests(unittest.TestCase):
    def complete(self, world):
        self.assertTrue(world.done, (world.landings, round(world.time.point, 2), world.notes[-3:]))
        self.assertIn("May left the last platform and the original final explosion started", world.confirmed)
        self.assertEqual(world.targets_in_air, set(), "the target never changes while May is in the air")

    def test_the_whole_route_from_the_first_platform_to_the_final_event(self):
        for fps in (20, 30, 60, 144):
            world = Crossing(fps=fps).play()
            self.complete(world)
            self.assertEqual(world.landings, list(range(1, LAST + 1)), fps)
            self.assertEqual(world.deaths, [])
            self.assertEqual(world.moved_in_air, 0.0, "time stands still during every jump")
            self.assertFalse(world.state.bCrossing)

    def test_ito_h9zs9q_and_9fxzx5_after_debris7_5_the_exit_comes_not_debris2_5(self):
        world = Crossing(stand=9, point=0.20, patience=1e9)
        world.checkpoint = 8
        world.play(limit=20.0)
        self.assertIsNone(world.calls["NextDebris"](world.state))
        self.assertEqual(world.calls["DescribeStep"](world.state), "step 10/10 to the exit")
        self.assertEqual(world.time.point, 1.0, "time goes to its end")
        self.assertNotIn(NAMES[1], "".join(world.steps + world.notes))
        self.assertFalse(world.done, "May leaves the platform herself")

    def test_the_route_does_not_depend_on_the_links_the_level_leaves_empty(self):
        self.complete(Crossing(connected=False).play())

    def test_a_long_wait_never_moves_time_or_changes_the_step(self):
        world = Crossing(stand=3, point=0.5, patience=1e9)
        world.play(limit=8.0)
        notes, point = len(world.notes), world.time.point
        world.play(limit=120.0)
        self.assertEqual(world.time.point, point)
        self.assertEqual(len(world.notes), notes, "nothing is logged while nothing changes")
        self.assertEqual(len(set(world.steps[60:])), 1)
        self.assertTrue(reachable(3, world.time.point * 100))

    def test_time_is_started_once_per_step_and_not_hunted(self):
        for fps in (30, 60):
            for start in (0.0, 0.2, 0.45, 1.0):
                world, starts, last = Crossing(stand=6, point=start, patience=1e9, fps=fps), 0, NOTHING
                world.checkpoint = 5
                for _ in range(20 * fps):
                    world.tick()
                    starts += world.state.Drive != NOTHING and last == NOTHING
                    last = world.state.Drive
                self.assertLessEqual(starts, 1, (fps, start))
                self.assertLessEqual(abs(world.time.point - 0.53), 0.02)

    def test_a_brief_floor_loss_keeps_the_platform_and_the_target(self):
        world = Crossing(stand=4, point=0.04, patience=1e9)

        def flicker(world):
            world.floor_lost = round(world.now * 60) % 20 == 0
            return False
        for _ in range(60 * 12):
            world.tick()
            flicker(world)
        world.floor_lost = False
        self.assertIs(world.state.LastDebris, world.debris[4])
        self.assertLessEqual(abs(world.time.point - 0.66), 0.02)
        self.assertEqual(sum("landed" in note for note in world.notes), 1)

    def test_an_early_jump_stops_time_and_keeps_the_step(self):
        world = Crossing(stand=2, point=0.24)
        for _ in range(40):
            world.tick()
        self.assertEqual(world.state.Drive, PROGRESS)
        world.flying = (world.now + 1.5, True)
        for _ in range(60):
            world.tick()
        held = world.time.point
        for _ in range(20):
            world.tick()
        self.assertEqual(world.time.point, held)
        self.assertIs(world.state.LastDebris, world.debris[2])

    def test_a_death_on_each_platform_continues_from_its_real_checkpoint(self):
        for order in range(1, LAST + 1):
            world = Crossing(stand=order, point=0.3)
            world.checkpoint = max(i for i in CHECKPOINTS if i <= order)
            fallen = []

            def fall(world):
                if fallen or world.still < 0.3:
                    return False
                fallen.append(world.stand)
                world.die()
                return True
            world.play(act=fall)
            self.complete(world)
            respawn = world.checkpoint if order > 8 else max(i for i in CHECKPOINTS if i <= order)
            self.assertEqual(world.landings[1], 8 if order == 9 else respawn, order)
            self.assertIn("her checkpoint is on " + NAMES[8 if order == 9 else respawn], "".join(world.notes))

    def test_time_waits_for_a_dead_may(self):
        world = Crossing(stand=5, point=0.66)
        for _ in range(60):
            world.tick()
        world.die()
        for _ in range(60):
            world.tick()
        held = world.time.point
        for _ in range(50):
            world.tick()
        self.assertEqual(world.time.point, held)
        self.assertEqual(world.state.Drive, NOTHING)

    def test_a_touch_is_no_landing(self):
        world = Crossing(stand=1)
        for _ in range(30):
            world.tick()
        world.stand = 5
        for _ in range(4):
            world.tick()
        world.stand = 1
        for _ in range(30):
            world.tick()
        self.assertIs(world.state.LastDebris, world.debris[1])

    def test_the_original_creep_is_off_only_while_the_companion_holds_time(self):
        world = Crossing()
        world.tick()
        self.assertFalse(world.time.bAddConstantProgression)
        self.assertTrue(world.state.bDrifts)
        release = body(source(MODULE), "void ReleaseParts(")
        self.assertIn("State.Explosion.TimeComp.bAddConstantProgression = State.bDrifts;", release)
        self.assertIn("State.Explosion.TimeComp.ForcedPlayerAction = ETimeControlPlayerAction::Nothing;", release)
        self.assertIn("bool bAddConstantProgression = false;", original(TIME))


class HandOverTests(unittest.TestCase):
    def play(self, refusals):
        asked, steps = [], []
        state = NS(HandOvers=0)
        waiting = list(refusals)
        calls, _ = run(MODULE, "ItoClockBoss", ["HandMayOver"], {"Player": "cody", "NoteBoss": nothing, "Claim": lambda *args: steps.append(str(args[4])),
            "EItoCompanionMode": NS(BossSequence=0),
            "ItoControl": NS(SwitchRefusal=lambda _: subset.Text(waiting.pop(0) if waiting else ""), RequestSwitch=asked.append)})
        for _ in range(len(refusals) + 1):
            calls["HandMayOver"](state)
        return asked, steps, state

    def test_cody_hands_may_over_at_the_first_safe_moment(self):
        asked, steps, state = self.play(["a cutscene controls the players", "a character is dead or respawning"])
        self.assertEqual(asked, ["cody"])
        self.assertEqual(state.HandOvers, 1)
        self.assertIn("a cutscene controls the players", steps[0])

    def test_it_is_automatic_once_and_a_later_choice_is_the_humans(self):
        tick = body(source(MODULE), "void TickActive(")
        self.assertIn("Phase == EItoClockBossPhase::Explosion && !State.bHandedOver && State.HandOvers < ItoClockBoss::MaxHandOvers", tick)
        self.assertLess(tick.index("TickRebuild(State);"), tick.index("HandMayOver(State);"))
        self.assertIn("State.bHandedOver = true;", body(source(MODULE), "void TickRebuild("))
        self.assertIn("return EItoClockBossPhase::Idle;", body(source(MODULE), "EItoClockBossPhase Detect("))

    def test_may_keeps_the_original_crossing_camera(self):
        camera = body(source(MODULE), "UHazeCameraComponent PhaseCamera(")
        self.assertNotIn("Explosion", camera)
        self.assertIn("IsPlayable", source("ItoInteractiveSequence.as"))
        self.assertIn("ItoInteractiveSequence::", source("ItoSoloViewCapability.as"))


class SafetyTests(unittest.TestCase):
    def explosion(self):
        text = source(MODULE)
        return text[text.index("	// ---- explosion: the human May crosses"):text.index("	bool FloorAhead(")]

    def test_nobody_is_teleported_and_nothing_is_completed_for_the_player(self):
        code = self.explosion()
        for forbidden in ("Recover(", "TeleportActor", "SetActorLocation", "ManuallySetPointInTime", "SetScrubEnabled", "ActivateProgressPoint", "LandedOnDebrisEvent",
                          "Cody.ActorLocation", "bHasSafe = true", "State.Safe ="):
            self.assertNotIn(forbidden, code)

    def test_the_arbitrary_search_is_gone(self):
        for gone in ("HopPatience", "Penalties", "another moment is tried", "SweepStage", "ConnectedDebris)", "Holding time while you jump"):
            self.assertNotIn(gone, source(MODULE))

    def test_the_landing_rules_are_the_originals(self):
        landed = body(original(DEBRIS), "void PlayerLandedOnDebris(")
        self.assertIn("if (ConnectedCheckpoint != nullptr)", landed)
        self.assertIn("DisableAllCheckpointsForPlayer(Player);", landed)
        self.assertIn("int32 DebrisProgressionIndex;", original(DEBRIS))

    def test_the_report_carries_the_crossing(self):
        text = body(source(MODULE), "FString DescribeCrossing(")
        for part in ("DescribeStep(State)", "last platform", "DescribeGap(State)", "Percent(State.TimePoint)", "Percent(Target)", "stable", "chosen by", "completion"):
            self.assertIn(part, text)
        self.assertIn("DescribeCrossing(State)", body(source(MODULE), "FString Describe()"))


if __name__ == "__main__":
    unittest.main()
