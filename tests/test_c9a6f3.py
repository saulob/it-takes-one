"""C9A6F3: the Attic puzzles worked from two places (log 084). The shipped Attic and task functions run through as_subset on the cooked level's
coordinates, against a model of the original microphones, launch pads, platform, amplifier, rope and bridge. Runtime is tested manually."""
import math
import re
import sys
import unittest
from types import SimpleNamespace as NS

import as_subset as subset
from helpers import REAL_GAME, ROOT
from test_coop_garden import body, patched
from test_e8c4f2 import STEP_FUNCTIONS, STEPPER, TASK, TASK_FUNCTIONS, Character, Thing, cast
from test_spaced_out_sidescroller import source

sys.path.insert(0, str(ROOT / "tools"))
import mechanism_catalog  # noqa: E402
import ue_assets  # noqa: E402

V, Text, Array = subset.Vector, subset.Text, subset.Array
ATTIC, WORK = source("ItoAttic.as"), source("ItoAtticCapability.as")
MUSIC = "Cake/LevelSpecific/Music/"
DT = 1 / 30
UP = V(0, 0, 1)
ZERO = V()
PHASES = {f"EItoAssistPhase::{n}": i for i, n in enumerate(("Engaging", "Holding", "Preparing", "Completing"), 1)}
WAY = {"EMonitorDirection::Up": 0, "EMonitorDirection::Down": 1, "EMonitorDirection::Left": 2, "EMonitorDirection::Right": 3}
ENUMS = {**subset.enums(ATTIC, WORK, TASK), **PHASES, **WAY, "EDrawDebugTrace::None": 0, "ETraceTypeQuery::Visibility": 0}
ATTIC_FUNCTIONS = ["Now", "IsBusy", "IsWorking", "IsMechanism", "NoteStep", "SetWait", "NoteCompleted", "NoteRecovery", "IsAsked", "AskShout", "AskThrow", "WantedShout", "WantedThrow", "NoteShoutFired",
                   "NoteThrowFired", "NoteShoutLanded", "NoteThrowLanded", "SinceShout", "SinceThrow", "DescribeCast", "Describe"]
WORK_FUNCTIONS = [n for n in re.findall(r"^\t(?:private )?(?:void|bool|float|int|FVector|A\w+) (\w+)\(", WORK, re.M)
                  if n not in ("Setup", "OnActivated", "AtticActor", "ScanRooms", "ScanSpeakerRoom", "AddPad", "ScanStudio", "ScanOrgan")]
SPOTS = {m[1]: V(*(float(x.strip().rstrip("f")) for x in m[2].split(","))) for m in re.finditer(r"^\tconst FVector (\w+) = FVector\(([^)]*)\);", WORK, re.M)}

SPEAKER, STUDIO, ORGAN = ("Backstage/Music_Backstage_PortableSpeakerRoom_BP", "Backstage/Music_Backstage_SubBassRoom_BP", "Classic/Music_Classic_Organ_BP")
# Placed actors of the cooked levels; RealLevels compares every row with the installed game.
PLACED = {
    SPEAKER: {"Checkpoint12": (-96700, -21600, 18435), "BP_Microphone2": (-94690, -21603, 21218), "BP_Microphone8": (-95860, -21660, 24600), "BP_Microphone7_0": (-111756, -22218, 20025),
              "BP_MiniatureAmplifier_8": (-101937, -21625, 19590), "BP_MassiveSpeakerVolumeController_2": (-109388, -21670, 19589), "ActorTrigger_1": (-97707, -21650, 18238),
              "BP_BouncingSpeaker_2": (-95970, -21700, 20770), "PlayerTrigger16_6": (-108450, -22100, 19700), "BP_Microphone9": (-51262, -23665, 5424), "SpeakerLaunchVolume10_1": (-52844, -23858, 5390),
              "BP_Microphone4": (-75454, -21990, 2629), "SpeakerLaunchVolume7": None, "SpeakerLaunchVolume8": None, "BP_Microphone3": (-64282, -22867, 3488),
              "LaunchVolume_Cody": (-65619, -21901, 3238), "LaunchVolume_May": (-65619, -21921, 3238)},
    STUDIO: {"Checkpoint_1": (-28530, -21100, 11780), "BP_StudioAMovingPlatform_2": (-35337, -20989, 11720), "BP_StudioACable_2": None, "BP_StudioAMicrophone2": None, "BP_StudioAMicrophone3": None,
             "BP_StudioAMicrophone4": None, "BP_StudioAMicrophone_2": None},
    ORGAN: {"Checkpoint_04_BridgePuzzle_PP": (-57750, -17393, -8907), "BP_GenericPowerfulSongActor4": (-45681, -42338, -12342), "SpeakerLaunchVolume_1": (-49508, -40999, -12725),
            "BP_CymbalReceptacle_2": (-58023, -39362, -12870), "BP_GenericPowerfulSongActor3_2": (-57905, -35307, -12970), "BP_GenericPowerfulSongActor2": (-57012, -16371, -8643),
            "BP_GenericPowerfulSongActor_2": (-58596, -16319, -8647), "BP_BridgePiece3_P": None, "BP_BridgePiece4_P": None, "BP_ClockworkRetractingLever_2": (-57817, -6305, -8737)}}


def at(level, name):
    return V(*PLACED[level][name])


class Impact:
    """A song or cymbal component: the original broadcast plus the listeners bound to it."""

    def __init__(self, world, owner, hit, enabled=True):
        self.world, self.Owner, self.hit, self.enabled, self.bCymbalImpactEnabled, self.listeners = world, owner, hit, enabled, enabled, []
        self.OnPowerfulSongImpact = self.OnCymbalHit = NS(AddUFunction=lambda this, name: self.listeners.append(str(name)))

    WorldLocation = property(lambda self: self.Owner.ActorLocation)

    def IsPowerfulSongEnabled(self):
        return self.enabled

    def land(self, by):
        self.hit()
        for name in self.listeners:
            self.world.work[self.world.companion.name][1][name](NS(Instigator=by))


class Pickup(NS):
    CurrentPickup = property(lambda self: self.world.carrier)


class Attic:
    def __init__(self, human, may, cody, **rooms):
        self.now, self.human_name = 100.0, human
        self.may, self.cody = Character(self, "May", may), Character(self, "Cody", cody)
        for player in (self.may, self.cody):
            player.ActorForwardVector, player.faced = V(1, 0, 0), None
            player.move.SetTargetFacingDirection = lambda d, _, p=player: p.__dict__.update(ActorForwardVector=d)
        self.logs, self.placed, self.moved, self.fired, self.thrown, self.pending, self.dead, self.station = [], [], None, [], [], [], set(), None
        self.airborne, self.loading, self.cutscene, self.carrier, self.shot_at, self.throw_at = {}, False, False, None, -9.0, -9.0
        self.rooms, self.floors = rooms, []
        self.fields = {name: None for name in re.findall(r"^\t(?:A\w+|U\w+) (\w+);", WORK, re.M)}
        self.fields.update({name: Array() for name in re.findall(r"^\tTArray<\w+> (\w+);", WORK, re.M)})
        self.build()

    human = property(lambda self: self.may if self.human_name == "May" else self.cody)
    companion = property(lambda self: self.human.OtherPlayer)

    def thing(self, kind, where, **extra):
        thing = Thing(kinds=(kind, "AActor", "AHazeActor"), ActorLocation=where, dead=False, off=False, Name=Text(extra.pop("name", kind)), **extra)
        thing.IsActorBeingDestroyed, thing.IsActorDisabled = (lambda: thing.dead), (lambda: thing.off)
        return thing

    def singer(self, where, hit, **extra):
        thing = self.thing("AMicrophone", where, **extra)
        thing.SongReaction = Impact(self, thing, hit)
        return thing

    def available(self, player):
        return player.name not in self.dead and not self.cutscene

    def log(self, tag, line):
        self.logs.append(f"[{tag}] {line}")

    def floor(self, where):
        return next((height for test, height in self.floors if test(where)), where.Z)

    def build(self):
        world = self
        self.state = NS(Puzzle=Text(), Phase=Text(), HumanRole=Text(), CompanionRole=Text(), Waiting=Text(), Condition=Text(), Platform=Text(), Mechanism=None, SeenAt=-100.0, Logged=Text(),
                        Completed=Text(), Recoveries=0, Recovery=Text(), Shout=NS(Target=None, AskedAt=-100.0, FiredAt=-100.0, Fired=0, Landed=0), Throw=NS(Target=None, AskedAt=-100.0, FiredAt=-100.0, Fired=0, Landed=0))
        self.assist = NS(Mechanism=None, Family=Text(), Serial=0, Mode=0)

        def need():
            return subset.Struct(Mechanism=None, Family="", HumanGoal="", CompanionGoal="", Awaited="", Station=V(), StationUp=V(), Arrive=150.0, bPlace=True, Posted=-100.0, Priority=0, FirstFrame=-1,
                                 bDriven=False, bDelegated=False, Companion=None)
        self.task = NS(Need=need(), Active=need(), Lease=-1, bArrived=False, bConfirmed=False, Effect=Text(), ConfirmedAt=-100.0, Result=Text(), Failure=Text(), FailedAt=-100.0, LastFamily=Text())
        assist = NS(IsBusy=lambda: world.assist.Mechanism is not None, Owns=lambda m: m is not None and world.assist.Mechanism is m, CurrentMechanism=lambda: world.assist.Mechanism,
                    CurrentFamily=lambda: Text(world.assist.Family), OwnerPlayer=lambda: world.companion if world.assist.Mechanism is not None else None, IsUserTask=lambda: False, PendingAssist=lambda: 0,
                    Acquire=self.acquire, Release=lambda m, why, *_: self.release(m), SetPhase=lambda *_: None, NoteFinished=lambda *_: None, NoteRestarted=lambda *_: None, IsAssistTask=lambda: False, ForceClear=lambda *_: self.release(self.assist.Mechanism),
                    HasStation=lambda: world.station is not None, SeparatedPuzzle=lambda: None, LeavePosition=lambda why: setattr(world, "station", None), Describe=lambda: Text("task"))
        log = NS(Info=self.log, Describe=lambda a: Text(a.Name if a is not None else "none"), PlayerName=lambda p: Text(p.name), Location=lambda p: Text(f"({p.X:.0f}, {p.Y:.0f}, {p.Z:.0f})"))
        solo = NS(IsCompanion=lambda p: p is world.companion, ShouldAdapt=lambda *_: True, IsSessionActive=lambda: True, GetCompanion=lambda: world.companion, GetHuman=lambda: world.human)
        fmath = NS(Min=min, Max=max, Abs=abs, FindDeltaAngleDegrees=lambda a, b: (b - a + 180) % 360 - 180)

        def trace(start, end, *rest):
            rest[4].bBlockingHit, rest[4].ImpactPoint = True, V(start.X, start.Y, self.floor(start))
        common = {"Cast": lambda kind, x: x.Owner and x if isinstance(x, Impact) else cast(kind, x), "FMath": fmath, "ItoLog": log, "ItoSolo": solo, "this": None, "IsPlayerDead": lambda p: p.name in world.dead,
                  "Game": NS(GetMay=lambda: world.may, GetCody=lambda: world.cody, IsInLoadingScreen=lambda: world.loading), "int": int,
                  "Time": NS(GetRealTimeSeconds=lambda: world.now, GetGameTimeSeconds=lambda: world.now, GetFrameNumber=lambda: int(world.now / DT)), "ItoAssist": assist,
                  "System": NS(IsValid=lambda a: a is not None and not getattr(a, "dead", False), LineTraceSingle=trace), "FHitResult": lambda: NS(bBlockingHit=False, ImpactPoint=V()),
                  "ItoCompanionMove": NS(MoveToward=lambda owner, purpose, to, *_: setattr(world, "moved", to), Release=lambda *_: setattr(world, "moved", None)),
                  "ItoConfig": NS(IsOn=lambda *_: True, AutoCompanion=0), "Math": NS(ConstrainVectorToPlane=lambda v, up: v.ConstrainToPlane(up)), "ItoGravity": NS(Epoch=lambda: 0),
                  "UHazeMovementComponent": NS(Get=lambda p: p.move), "FItoCoopNeed": need, "UItoCoopTaskState": NS(Get=lambda: world.task), "UItoAssistState": NS(Get=lambda: world.assist)}
        plain = ATTIC[ATTIC.index("namespace ItoAttic\n"):]
        found, _ = subset.load(plain, ATTIC_FUNCTIONS, subset.Names("ItoAttic", ENUMS), {**common, "UItoAtticState": NS(Get=lambda: world.state)})
        self.attic = NS(**{**subset.constants(ATTIC), **found})
        self.attic.__dict__.update({m[1]: Text(m[2]) for m in re.finditer(r'const FString (\w+) = "([^"]*)";', ATTIC)})
        task, _ = subset.load(TASK[:STEPPER], TASK_FUNCTIONS, subset.Names("ItoCoopTask", ENUMS), {**common, "Ready": self.available, "ItoContext": NS(NoteCompleted=lambda *_: None)})
        self.shared = NS(**{**subset.constants(TASK[:STEPPER]), **task, "Ready": self.available})
        self.setup()
        text = WORK.replace(", EMonitorDirection& OutWish)", ")").replace("Platform.ActorLocation, Wish)", "Platform.ActorLocation)").replace("MicrophoneFor(Wish)", "MicrophoneFor(OutWish)")
        text = text.replace("AmplifierTarget(FString& OutTarget)", "AmplifierTarget()").replace("AmplifierTarget(Target)", "AmplifierTarget()").replace("+ Target", "+ OutTarget")
        self.stepper, self.work = {}, {}
        for player in (self.may, self.cody):
            self.stepper[player.name] = subset.load(TASK[STEPPER:], STEP_FUNCTIONS, subset.Names("none", ENUMS), {
                **common, "ItoCoopTask": self.shared, "Player": player, "AlignGravity": lambda state: True, "Place": self.place, "Reevaluate": lambda *_: None, "bPlaced": False, "BestDistance": -1.0,
                "BestAt": 0.0, "WalkStart": 0.0, "SeenEpoch": 0, "Rejected": Text(), "Rejections": 0, "GravityAsked": -1.0})
            pickup = Pickup(world=world, IsHoldingObject=lambda: world.carrier is not None, ForcePickUp=self.pick_up, ForceDropInstant_Local_NoAnim=lambda: setattr(world, "carrier", None))
            self.work[player.name] = subset.load(text, WORK_FUNCTIONS, subset.Names("none", ENUMS), {
                **common, **self.fields, **SPOTS, "Player": player, "ItoAttic": self.attic, "ItoCoopTask": self.shared, "ScanRooms": lambda: None, "SpeakerFrame": ZERO, "StudioFrame": ZERO, "OrganFrame": ZERO,
                "bSpeaker": "speaker" in self.rooms, "bStudio": "studio" in self.rooms, "bOrgan": "organ" in self.rooms, "NextScan": 0.0, "ReadyFor": None, "HatchFloor": 0.0, "bHatchFloor": False, "ReadySince": -1.0,
                "BounceSince": -1.0, "TriedAt": -100.0, "bPassedWall": False, "bFluteLaunched": False, "bAboard": False, "bCrossing": False, "bNextIsB": False, "ShoutsSeen": 0, "bInterrupted": False,
                "HeardSongs": Array(), "HeardCymbals": Array(), "OutWish": 0, "OutTarget": Text(), "UItoAtticState": NS(Get=lambda: world.state), "UPlayerPickupComponent": NS(Get=lambda p: pickup),
                "USongReactionComponent": NS(Get=lambda a: getattr(a, "SongReaction", None)),
                "ItoCoop": NS(EnterSeat=lambda *_: None)})

    def acquire(self, mechanism, family, *_):
        if self.assist.Mechanism is not None:
            return False
        self.assist.Mechanism, self.assist.Family = mechanism, Text(family)
        self.assist.Serial += 1
        return True

    def release(self, mechanism):
        if self.assist.Mechanism is mechanism:
            self.assist.Mechanism, self.assist.Family = None, Text()

    def place(self, state, why):
        where, space = state.Active.Station, self.stepper[self.companion.name][1]
        space["bPlaced"], space["BestDistance"] = True, -1.0
        self.companion.ActorLocation = V(where.X, where.Y, self.floor(where))
        self.airborne.pop(self.companion.name, None)
        self.companion.grounded = True
        self.placed.append(self.companion.ActorLocation)

    def pick_up(self, thing):
        assert thing.ActorLocation.Distance(self.cody.ActorLocation) < 400, "picked the speaker up from afar"
        self.carrier = thing

    def throw(self, player, velocity, land):
        """An original launch: up, over, and down onto land."""
        self.airborne[player.name], player.grounded = [velocity, land], False

    def setup(self):
        pass

    def originals(self):
        pass

    def switch(self):
        """Character switch: the engine deactivates one capability and activates the other."""
        self.assist.Mechanism, self.task.Lease = None, -1
        self.human_name = self.companion.name
        self.work[self.companion.name][0]["ResetStep"]()

    def tick(self):
        self.now += DT
        name = self.companion.name
        self.work[name][0]["TickActive"](DT)
        self.stepper[name][0]["TickActive"](DT)
        shout, throw = self.attic.WantedShout(self.may), self.attic.WantedThrow(self.cody)
        if shout is not None and self.now - self.shot_at > 0.85:
            self.attic.NoteShoutFired()
            self.shot_at = self.now
            self.fired.append((self.now, shout.Owner))
            self.pending.append((self.now + 0.3, shout, self.may))
        if throw is not None and self.now - self.throw_at > 0.85:
            self.attic.NoteThrowFired()
            self.throw_at = self.now
            self.thrown.append(throw.Owner)
            self.pending.append((self.now + 0.4, throw, self.cody))
        for entry in [p for p in self.pending if p[0] <= self.now]:
            self.pending.remove(entry)
            entry[1].land(entry[2])
        me = self.companion
        if self.moved is not None and me.grounded and not self.available(me) is False:
            way = V(self.moved.X - me.ActorLocation.X, self.moved.Y - me.ActorLocation.Y, 0)
            me.ActorLocation = me.ActorLocation + way.GetSafeNormal() * min(way.Size(), 800 * DT)
        for player in (self.may, self.cody):
            if player.name in self.airborne:
                velocity, land = self.airborne[player.name]
                player.ActorLocation = player.ActorLocation + velocity * DT
                self.airborne[player.name][0] = V(velocity.X, velocity.Y, velocity.Z - 2400 * DT)
                if velocity.Z < 0 and player.ActorLocation.Z <= land.Z:
                    player.ActorLocation, player.grounded = land, True
                    del self.airborne[player.name]
        if self.carrier is not None:
            self.carrier.ActorLocation = self.cody.ActorLocation
        self.originals()

    def run(self, seconds, until=lambda: False):
        for _ in range(int(seconds / DT)):
            self.tick()
            if until():
                return True
        return until()


class Hatch(Attic):
    """BP_Microphone2 opens the two halves (BP_BouncingSpeaker_2 and 2) under whoever stands on them."""

    def setup(self):
        self.opened = 0
        self.fields["HatchMic"] = self.singer(at(SPEAKER, "BP_Microphone2"), self.open, name="BP_Microphone2")
        self.floors = [(lambda p: abs(p.X + 95910) < 400 and abs(p.Y + 21700) < 400, 21000.0)]

    def open(self):
        self.opened += 1
        if self.cody.ActorLocation.Dist2D(SPOTS["HatchSpot"]) < 330:
            self.throw(self.cody, V(0, 0, -100), V(-95900, -21700, 18435))


HATCH_TOP, BOOTH = V(-95910, -21700, 21000), V(-94100, -21660, 21235)


class HatchCases(unittest.TestCase):
    """The two situations of log 084 in the rehearsal room."""

    def test_human_may_finds_cody_waiting_on_the_hatch(self):
        world = Hatch("May", BOOTH, V(-94300, -21900, 21100), speaker=True)
        self.assertTrue(world.run(6, lambda: world.shared.IsAtStation(world.fields["HatchMic"])))
        world.run(20)
        self.assertLess(world.cody.ActorLocation.Dist2D(HATCH_TOP), 100, "Cody stays for as long as May takes")
        self.assertEqual(world.opened, 0, "nothing opens before May sings")
        line = str(world.attic.Describe())
        for part in ("Rehearsal hatch", "companion Cody stays on the hatch", "waits for May's Powerful Song", "BP_BouncingSpeaker_2", "completes with Cody below the hatch"):
            self.assertIn(part, line)
        world.fields["HatchMic"].SongReaction.land(world.may)
        self.assertTrue(world.run(3, lambda: world.cody.grounded and world.cody.ActorLocation.Z < 19000))
        world.run(2)
        self.assertIsNone(world.assist.Mechanism, "released once the hatch let Cody through")
        self.assertIn("Cody fell through", str(world.state.Completed))
        self.assertLessEqual(len(world.logs), 8, world.logs)

    def test_human_cody_is_let_through_by_may(self):
        world = Hatch("Cody", V(-94900, -22300, 21100), V(-95200, -23000, 21000), speaker=True)
        world.run(6)
        self.assertEqual(world.fired, [], "May keeps her voice until Cody is on the hatch")
        self.assertLess(world.may.ActorLocation.Dist2D(BOOTH), 250)
        world.cody.ActorLocation = HATCH_TOP
        self.assertTrue(world.run(4, lambda: world.cody.ActorLocation.Z < 19000))
        self.assertEqual((world.opened, world.state.Shout.Fired, world.state.Shout.Landed), (1, 1, 1))
        world.run(4)
        self.assertEqual(world.opened, 1, "no further shout once Cody is through")

    def test_a_missed_shout_is_repeated(self):
        world = Hatch("Cody", BOOTH, HATCH_TOP, speaker=True)
        world.fields["HatchMic"].SongReaction.hit = lambda: None
        world.run(9)
        self.assertGreaterEqual(world.state.Shout.Fired, 3)
        self.assertIn("the hatch opening", str(world.attic.Describe()))

    def test_death_restart_and_switch(self):
        world = Hatch("May", BOOTH, V(-94300, -21900, 21100), speaker=True)
        world.run(5)
        world.dead.add("Cody")
        world.run(3)
        world.cody.ActorLocation = V(-94300, -23500, 21100)
        world.dead.clear()
        self.assertTrue(world.run(8, lambda: world.shared.IsAtStation(world.fields["HatchMic"])))
        self.assertEqual(world.state.Recoveries, 1)
        world.station = object()
        world.switch()
        self.assertTrue(world.run(6, lambda: world.opened == 1), "now May is the companion and Cody already stands on the hatch")
        self.assertIsNone(world.station, "a place kept from the switch gives way to the puzzle")

    def test_a_shout_waits_for_a_cutscene_and_never_belongs_to_a_human_may(self):
        world = Hatch("Cody", BOOTH, HATCH_TOP, speaker=True)
        world.cutscene = True
        world.run(4)
        self.assertEqual(world.fired, [])
        human = Hatch("May", BOOTH, HATCH_TOP, speaker=True)
        human.attic.AskShout(human.fields["HatchMic"].SongReaction)
        self.assertIsNone(human.attic.WantedShout(human.may))


class Pads(Attic):
    """A microphone sends a pulse to a speaker that launches whoever stands on it."""

    def setup(self):
        self.fields["PadMics"] = Array([self.singer(at(SPEAKER, "BP_Microphone3"), self.pulse, name="BP_Microphone3")])
        self.cody_pad = self.thing("ASpeakerLaunchVolume", at(SPEAKER, "LaunchVolume_Cody"), name="LaunchVolume_Cody", OverlappingPlayers=Array())
        self.may_pad = self.thing("ASpeakerLaunchVolume", at(SPEAKER, "LaunchVolume_May"), name="LaunchVolume_May", OverlappingPlayers=Array())
        self.fields["CodyPads"], self.fields["MayPads"], self.fields["PadsDone"] = Array([self.cody_pad]), Array([self.may_pad]), Array([False])
        self.pulse_at, self.launched = None, []

    def pulse(self):
        self.pulse_at = self.now + 1.0

    def originals(self):
        inside = [p for p in (self.may, self.cody) if p.ActorLocation.Distance(self.cody_pad.ActorLocation) < 220]
        self.cody_pad.OverlappingPlayers = self.may_pad.OverlappingPlayers = Array(inside)
        if self.pulse_at is not None and self.now >= self.pulse_at:
            self.pulse_at = None
            for player in inside:
                self.launched.append(player.name)
                self.throw(player, V(-1500, 0, 3000), V(-70000, -21900, 3600))


class PadCases(unittest.TestCase):
    PAD, MIC = at(SPEAKER, "LaunchVolume_Cody"), V(-64400, -22700, 3238)

    def test_human_may_sings_and_both_are_launched(self):
        world = Pads("May", self.MIC, V(-64300, -22500, 3238), speaker=True)
        self.assertTrue(world.run(6, lambda: world.shared.IsAtStation(world.fields["PadMics"][0])))
        world.fields["PadMics"][0].SongReaction.land(world.may)
        world.may.ActorLocation = self.PAD
        self.assertTrue(world.run(3, lambda: len(world.launched) == 2), world.launched)
        world.run(3)
        self.assertEqual(world.placed, [], "the task never pulls Cody back during the launch")
        self.assertLess(world.cody.ActorLocation.X, -66500)

    def test_human_cody_on_the_speaker_brings_may_along(self):
        world = Pads("Cody", V(-64500, -22000, 3238), self.PAD, speaker=True)
        world.run(1)
        self.assertTrue(world.run(8, lambda: len(world.launched) == 2), (world.launched, world.logs))
        shouts = len(world.fired)
        world.run(4)
        self.assertEqual((world.placed, len(world.fired)), ([], shouts))

    def test_cody_far_from_the_speaker_costs_no_shout(self):
        world = Pads("Cody", V(-64500, -22000, 3238), V(-64300, -22500, 3238), speaker=True)
        world.run(5)
        self.assertEqual((world.fired, world.assist.Mechanism), ([], None))


class Amplifier(Thing):
    ActorRotation = property(lambda self: NS(Yaw=self.yaw))


class Speaker(Attic):
    """The portable speaker: the original cone, glasses, the fader and the last microphone behind it."""
    GLASS = V(-105048, -22000, 19319)

    def setup(self):
        world = self
        self.floors = [(lambda p: p.X > -99500, 18238.0), (lambda p: True, 19590.0)]
        self.fields["BoothMic"] = self.singer(at(SPEAKER, "BP_Microphone8"), self.blast, name="BP_Microphone8")
        self.fields["RoomMic"] = self.singer(at(SPEAKER, "BP_Microphone7_0"), lambda: None, name="BP_Microphone7_0")
        self.amp = self.thing("AMiniatureAmplifier", at(SPEAKER, "BP_MiniatureAmplifier_8"), name="BP_MiniatureAmplifier_8", yaw=0.0)
        amp = self.amp
        yaw = lambda: math.degrees(math.atan2(self.cody.ActorForwardVector.Y, self.cody.ActorForwardVector.X)) if self.carrier else amp.yaw

        class Cone:
            WorldLocation = property(lambda s: amp.ActorLocation)

            @property
            def ForwardVector(s):
                a = math.radians(yaw())
                forward = V(math.cos(a), math.sin(a), 0)
                forward.Rotation = lambda: NS(Yaw=yaw())
                return forward
        amp.ConeDetection = Cone()
        amp.IsPickedUp = lambda: world.carrier is not None
        amp.SetActorLocation = lambda p: setattr(amp, "ActorLocation", p)
        amp.SetActorRotation = lambda r: setattr(amp, "yaw", r.Yaw)
        amp.__class__ = Amplifier
        amp.GatherImpacts = self.gather
        self.fields["Amp"] = amp
        glass = self.thing("APortableSpeakerRoomBreakableGlass", self.GLASS, whole=True)
        glass.AmplifierImpactComponent = NS(IsValidImpact=lambda: glass.whole)
        self.glass, self.fields["Glasses"] = glass, Array([glass])
        fader = self.thing("AMassiveSpeakerVolumeControl", at(SPEAKER, "BP_MassiveSpeakerVolumeController_2"), PushingPlayer=None, progress=0.0)
        fader.GetProgressPercentage = lambda: fader.progress
        fader.Interaction = NS(WorldLocation=fader.ActorLocation, StartActivating=lambda p: setattr(fader, "PushingPlayer", p))
        self.fader, self.fields["Fader"] = fader, fader
        self.blown = False

    def gather(self, hits):
        for target in (self.glass, self.fields["RoomMic"]):
            away = target.ActorLocation - self.amp.ActorLocation
            if (target is not self.glass or self.glass.whole) and away.Size() < 4000 and V(away.X, away.Y, 0).GetSafeNormal().DotProduct(self.amp.ConeDetection.ForwardVector) > 0.9:
                hits.append(NS(ImpactComp=NS(Owner=target)))

    def blast(self):
        hits = []
        self.gather(hits)
        for hit in hits:
            if hit.ImpactComp.Owner is self.glass:
                self.glass.whole = False
            elif self.fader.progress > 0.9:
                self.blown = True

    def originals(self):
        if self.fader.PushingPlayer is self.cody:
            self.fader.progress = min(1.0, self.fader.progress + 0.25 * DT)
            if self.companion is self.cody:
                self.shared.Post(self.fader, "MassiveSpeakerVolume", "a", "b", "c", self.cody.ActorLocation, 150.0, False, 45, True)
        if self.cody.grounded and self.cody.ActorLocation.Dist2D(SPOTS["BounceSpot"]) < 120 and self.pad:
            self.throw(self.cody, V(-1700, 0, 3200), V(-101700, -21650, 19590))

    pad = True


class SpeakerCases(unittest.TestCase):
    def test_human_may_only_sings(self):
        world = Speaker("May", BOOTH, V(-96700, -21600, 18238), speaker=True)
        self.assertTrue(world.run(12, lambda: world.carrier is world.amp), world.logs)
        self.assertEqual(world.placed, [], "the launch pad carried Cody up")
        self.assertTrue(world.run(12, lambda: "speaker aimed at the glass" in str(world.state.Phase)), world.logs)
        world.run(2)
        self.assertTrue(world.glass.whole, "the glass waits for May")
        world.blast()
        self.assertFalse(world.glass.whole, "the cone faced the glass")
        self.assertTrue(world.run(40, lambda: world.fader.PushingPlayer is world.cody), world.logs[-6:])
        self.assertTrue(world.run(8, lambda: world.fader.progress > 0.95))
        world.blast()
        self.assertTrue(world.blown, "the speaker was set down facing the last microphone")

    def test_a_dead_launch_pad_is_recovered(self):
        world = Speaker("May", BOOTH, V(-96700, -21600, 18238), speaker=True)
        world.pad = False
        self.assertTrue(world.run(15, lambda: world.carrier is world.amp), world.logs)
        self.assertEqual((world.state.Recoveries, len(world.placed)), (1, 1))

    def test_human_cody_aims_and_may_sings_from_the_booth(self):
        world = Speaker("Cody", BOOTH, V(-103300, -22000, 19590), speaker=True)
        world.carrier, world.cody.ActorForwardVector = world.amp, V(1, 0, 0)
        world.run(5)
        self.assertEqual(world.fired, [], "aimed at nothing")
        world.cody.ActorForwardVector = V(-1, 0, 0)
        self.assertTrue(world.run(4, lambda: not world.glass.whole))
        world.cody.ActorLocation, world.carrier = V(-109500, -21700, 19590), None
        world.amp.ActorLocation, world.amp.yaw = V(-111000, -22100, 20050), 180.0
        shouts = len(world.fired)
        world.run(4)
        self.assertEqual(len(world.fired), shouts, "the last microphone needs the volume")
        world.fader.progress = 0.95
        self.assertTrue(world.run(6, lambda: world.blown))
        self.assertLess(world.may.ActorLocation.Dist2D(BOOTH), 400, "May never leaves the booth")


class Studio(Attic):
    def setup(self):
        platform = self.thing("AStudioAMovingPlatform", at(STUDIO, "BP_StudioAMovingPlatform_2"), StartWorldLoc=at(STUDIO, "BP_StudioAMovingPlatform_2"), bPlatformDisintegrating=False, PlayersOnPlatformArray=Array())
        self.platform, self.fields["Platform"], self.heading, self.until = platform, platform, None, 0.0
        cable = self.thing("AStudioACable", V(-28000, -20500, 12600), bHasBeenSnapped=False, ImpactCounter=0)
        cable.CymbalImpactComp = Impact(self, cable, self.cut)
        self.cable, self.fields["Cable"] = cable, cable
        self.mics = [self.singer(V(-36000, -24000 + i, 12000), lambda i=i: self.steer(i), ConnectedMonitor=NS(MonitorDirection=i)) for i in range(4)]
        self.fields["StudioMics"] = Array(self.mics)
        self.floors = [(lambda p: abs(p.X - platform.ActorLocation.X) < 500 and abs(p.Y - platform.ActorLocation.Y) < 500, 11720.0), (lambda p: p.X > -29300, 11780.0), (lambda p: True, 11755.0)]

    def cut(self):
        self.cable.ImpactCounter += 1
        self.cable.bHasBeenSnapped = self.cable.ImpactCounter >= 3

    def steer(self, index):
        self.heading, self.until = (V(-1, 0, 0), V(1, 0, 0), V(0, 1, 0), V(0, -1, 0))[index], self.now + 1.5

    def originals(self):
        riders = [p for p in (self.may, self.cody) if p.ActorLocation.Dist2D(self.platform.ActorLocation) < 450 and abs(p.ActorLocation.Z - 11720) < 60]
        if self.heading is not None and self.now < self.until:
            step = self.heading * (400 * DT)
            if self.platform.ActorLocation.X + step.X < -29200:
                self.platform.ActorLocation = self.platform.ActorLocation + step
                for rider in riders:
                    rider.ActorLocation = rider.ActorLocation + step
        self.platform.PlayersOnPlatformArray = Array(riders)


class StudioCases(unittest.TestCase):
    START = at(STUDIO, "BP_StudioAMovingPlatform_2")

    def test_human_cody_chooses_the_way_by_where_he_stands(self):
        for offset, index in ((V(300, 0, 0), 1), (V(-300, 0, 0), 0), (V(0, 300, 0), 2), (V(0, -300, 0), 3)):
            world = Studio("Cody", V(-39500, -21400, 11755), self.START + offset, studio=True)
            world.run(5)
            self.assertTrue(world.fired)
            self.assertEqual({id(owner) for _, owner in world.fired}, {id(world.mics[index])})
        world = Studio("Cody", V(-39500, -21400, 11755), self.START, studio=True)
        world.run(5)
        self.assertEqual(world.fired, [], "the middle stops the platform")
        world.cody.ActorLocation = V(-39500, -21400, 11755)
        world.originals()
        world.run(3)
        self.assertEqual(world.fired, [])

    def test_a_held_song_leaves_no_gap(self):
        world = Studio("Cody", V(-38890, -21400, 11755), self.START + V(300, 0, 0), studio=True)
        world.run(10)
        times = [t for t, _ in world.fired]
        self.assertGreater(len(times), 6)
        self.assertLess(max(b - a for a, b in zip(times, times[1:])), 1.3)

    def test_human_may_moves_the_platform_and_cody_cuts_the_cable(self):
        world = Studio("May", V(-38890, -21400, 11755), V(-38500, -21000, 11755), studio=True)
        self.assertTrue(world.run(6, lambda: world.cody in world.platform.PlayersOnPlatformArray), world.logs)
        for _ in range(6):
            world.mics[1].SongReaction.land(world.may)
            world.run(1)
            self.assertTrue(world.cody in world.platform.PlayersOnPlatformArray, "Cody leaves the platform only at the far side")
        self.assertTrue(world.run(20, lambda: world.mics[1].SongReaction.land(world.may) or world.cody.ActorLocation.X > -29300))
        self.assertTrue(world.run(12, lambda: world.cable.bHasBeenSnapped), world.logs)
        world.run(2)
        self.assertEqual((len(world.thrown), world.state.Throw.Landed, world.assist.Mechanism), (3, 3, None))

    def test_cody_waits_for_a_platform_that_is_away(self):
        world = Studio("May", V(-38890, -21400, 11755), V(-38700, -21000, 11755), studio=True)
        world.platform.ActorLocation = V(-32000, -21000, 11720)
        world.run(6)
        self.assertLess(world.cody.ActorLocation.X, -38000)
        self.assertIn("the platform back at its start", str(world.attic.Describe()))


class Organ(Attic):
    LANDING = V(-50500, -40500, -12700)

    def setup(self):
        far, near = SPOTS["FluteFarSpot"], SPOTS["BridgeNearSpot"]
        self.floors = [(lambda p: p.Dist2D(far) < 2500, far.Z), (lambda p: p.Dist2D(near) < 900, near.Z), (lambda p: p.Dist2D(SPOTS["BridgeFarSpot"]) < 900, SPOTS["BridgeFarSpot"].Z)]
        self.flute = self.fields["Flute"] = self.singer(at(ORGAN, "BP_GenericPowerfulSongActor4"), self.blow, name="Flute")
        self.pad = self.fields["FlutePad"] = self.thing("ASpeakerLaunchVolume", at(ORGAN, "SpeakerLaunchVolume_1"), OverlappingPlayers=Array())
        self.rope = self.fields["Receptacle"] = self.thing("ACymbalReceptacle", at(ORGAN, "BP_CymbalReceptacle_2"), name="Rope")
        self.rope.CymbalImpactComp = Impact(self, self.rope, lambda: setattr(self.rope, "off", True))
        self.door = self.fields["Door"] = self.singer(at(ORGAN, "BP_GenericPowerfulSongActor3_2"), lambda: setattr(self.door, "off", True), name="Door")
        self.raised = [-100.0, -100.0]
        self.halves = [self.singer(at(ORGAN, name), lambda i=i: self.raise_half(i), name=name) for i, name in enumerate(("BP_GenericPowerfulSongActor2", "BP_GenericPowerfulSongActor_2"))]
        self.fields["BridgeA"], self.fields["BridgeB"] = self.halves
        self.pieces = [self.thing("ABridgePiece", V(-57750, -14000 + i, -8900), bPowerfulSongActive=False, bAllowReactivation=True) for i in range(2)]
        self.fields["PieceA"], self.fields["PieceB"] = self.pieces
        self.lever = self.fields["Lever"] = self.thing("AClockworkRetractingLever", at(ORGAN, "BP_ClockworkRetractingLever_2"), bLeverHasBeenPulled=False)
        self.lever.InteractionComp = NS(WorldLocation=at(ORGAN, "BP_ClockworkRetractingLever_2"), StartActivating=self.pull)

    def blow(self):
        for player in self.pad.OverlappingPlayers:
            self.throw(player, V(-900, 200, 3000), self.LANDING)

    def raise_half(self, index):
        if self.now - self.raised[index] > 2:
            self.raised[index] = self.now

    def pull(self, player):
        assert player.ActorLocation.Dist2D(self.lever.ActorLocation) < 450
        self.lever.bLeverHasBeenPulled = True
        for piece in self.pieces:
            piece.bAllowReactivation = False

    def originals(self):
        self.pad.OverlappingPlayers = Array([p for p in (self.may, self.cody) if p.grounded and p.ActorLocation.Distance(self.pad.ActorLocation) < 260])
        for index, piece in enumerate(self.pieces):
            piece.bPowerfulSongActive = self.now - self.raised[index] < 4.65


class OrganCases(unittest.TestCase):
    PAD = at(ORGAN, "SpeakerLaunchVolume_1")

    def test_human_may_sings_cody_across_to_the_rope(self):
        world = Organ("May", V(-46500, -41500, -12700), V(-47500, -41000, -12725), organ=True)
        self.assertTrue(world.run(8, lambda: world.shared.IsAtStation(world.flute)), world.logs)
        world.run(10)
        self.assertLess(world.cody.ActorLocation.Dist2D(self.PAD), 150, "Cody waits on the flute")
        world.flute.SongReaction.land(world.may)
        self.assertTrue(world.run(8, lambda: world.rope.off), world.logs)
        self.assertEqual(world.thrown, [world.rope])
        world.run(2)
        self.assertIsNone(world.assist.Mechanism)

    def test_human_cody_on_the_flute(self):
        world = Organ("Cody", V(-46500, -41500, -12700), self.PAD, organ=True)
        self.assertTrue(world.run(4, lambda: not world.cody.grounded))
        self.assertEqual([owner for _, owner in world.fired], [world.flute])
        away = Organ("Cody", V(-46500, -41500, -12700), V(-47000, -41000, -12725), organ=True)
        away.run(4)
        self.assertEqual(away.fired, [])

    def test_the_door_opens_for_a_human_cody(self):
        world = Organ("Cody", V(-57800, -36500, -13000), V(-57900, -35900, -13000), organ=True)
        world.rope.off = True
        self.assertTrue(world.run(4, lambda: world.door.off))
        world.run(5)
        self.assertEqual(len(world.fired), 1)

    def test_may_keeps_both_halves_up_until_the_lever(self):
        world = Organ("Cody", V(-57750, -18000, -8907), V(-57750, -17500, -8907), organ=True)
        self.assertTrue(world.run(8, lambda: all(p.bPowerfulSongActive for p in world.pieces)))
        for _ in range(int(25 / DT)):
            world.tick()
            self.assertTrue(all(p.bPowerfulSongActive for p in world.pieces), "a half fell under Cody")
        world.cody.ActorLocation = SPOTS["BridgeFarSpot"]
        world.run(1)
        world.pull(NS(ActorLocation=world.lever.ActorLocation))
        shouts = len(world.fired)
        world.run(5)
        self.assertEqual((len(world.fired), world.assist.Mechanism), (shouts, None))

    def test_cody_crosses_only_a_whole_bridge(self):
        world = Organ("May", V(-57750, -17600, -8907), V(-57750, -17900, -8907), organ=True)
        world.run(4)
        world.halves[0].SongReaction.land(world.may)
        world.run(3)
        self.assertLess(world.cody.ActorLocation.Y, -17000, "one half is no bridge")
        world.halves[0].SongReaction.land(world.may)
        world.halves[1].SongReaction.land(world.may)
        self.assertTrue(world.run(10, lambda: world.lever.bLeverHasBeenPulled), world.logs)
        self.assertGreater(world.cody.ActorLocation.Y, -7500)
        world.run(2)
        self.assertIsNone(world.assist.Mechanism)


class Originals(unittest.TestCase):
    """The original abilities do the work: the patches only start them on the target of the step."""

    def test_the_shout_and_the_throw_are_the_original_ones(self):
        shoot = patched(MUSIC + "Singing/PowerfulSong/PowerfulSongPlayerShootCapability.as")
        gate = body(shoot, "EHazeNetworkActivation ShouldActivate()")
        self.assertLess(gate.index("SingingComp.PowerfulSongCooldown <= 0.0f && ItoAttic::WantedShout(Player) != nullptr"), gate.index("IsNearlyZero(SingingComp.SongOfLifeCurrent)"))
        pre = body(shoot, "void ControlPreActivation")
        self.assertLess(pre.index("BestPoint = ItoWanted;"), pre.index('AddObject(n"TargetImpact", BestPoint)'))
        self.assertIn("Projectile.TargetComponent = TargetImpact;", shoot)
        throw = patched(MUSIC + "Cymbal/CymbalPlayerThrowCapability.as")
        gate = body(throw, "EHazeNetworkActivation ShouldActivate()")
        self.assertLess(gate.index("!CymbalComp.bCymbalEquipped"), gate.index("ItoAttic::WantedThrow(Player)"))
        self.assertLess(gate.index("ThrowCooldownElapsed > 0.0f"), gate.index("ItoAttic::WantedThrow(Player)"))
        self.assertLess(gate.index("ItoAttic::WantedThrow(Player)"), gate.index("WasActionStarted(ActionNames::WeaponFire)"))
        pre = body(throw, "void ControlPreActivation")
        self.assertLess(pre.index("AutoAimTarget = ItoWanted;"), pre.index('AddObject(n"AutoAimTarget", AutoAimTarget)'))
        for name in ("PowerfulSongImpact(", "CymbalHit("):
            self.assertNotIn(name, WORK, "the module never fakes a hit")

    def test_the_other_music_adaptations_leave_the_step_alone(self):
        self.assertIn("!ItoAttic::IsMechanism(this) && ItoCoopTask::CanAct(this)", patched(MUSIC + "LevelMechanics/Microphone.as"))
        song = patched(MUSIC + "Singing/SongOfLife/SongOfLifeCapability.as")
        self.assertIn("!ItoAttic::IsBusy()", body(song, "void ItoUpdateCompanionSong()"))
        fader = MUSIC + "LevelMechanics/Backstage/MassiveSpeaker/MassiveSpeakerVolumeControl"
        self.assertIn("ItoAttic::IsWorking(ItoAttic::AmplifierPuzzle)", body(patched(fader + ".as"), "void ItoCompanionSings"))
        self.assertIn("ItoAttic::IsWorking(ItoAttic::AmplifierPuzzle)", body(patched(fader + "PlayerCapability.as"), "bool ItoCompanionReleases()"))
        self.assertIn('AddCapability(n"ItoAtticCapability");', patched("Vino/Characters/PlayerCharacter.as"))
        self.assertIn("ItoAttic::IsBusy()", body(source("ItoStation.as"), "FString PuzzleStep("))
        self.assertIn('Field(Id, "attic", ItoAttic::Describe());', source("ItoReport.as"))

    def test_the_song_of_life_keeps_a_platform_the_human_stands_on(self):
        text = patched(MUSIC + "Singing/SongOfLife/SongOfLifeCapability.as")
        human = NS(ActorCenterLocation=V(), move=NS(DownHit=NS(Actor=None)))
        parts = [NS(Owner=NS(name=n), WorldLocation=V(x), IsBeingDestroyed=lambda: False) for n, x in (("near", 900), ("far", 1300))]
        active = []
        found, scope = subset.load(text, ["ItoStandsOn", "ItoSongNeededBy"], subset.Names("none", {}), {
            "SingingSettings": NS(SongOfLifeRange=2000.0), "SongOfLifeContainer": NS(SongOfLifeCollection=parts), "ItoNeeded": None, "ItoKeepSinging": 1.4,
            "UHazeMovementComponent": NS(Get=lambda p: p.move), "ItoCoopTask": NS(IsActive=lambda owner: owner in active)})
        needed = found["ItoSongNeededBy"]
        self.assertIs(needed(human), parts[0])
        scope["ItoNeeded"] = parts[1]
        active.append(parts[1].Owner)
        self.assertIs(needed(human), parts[1], "a target already sung for is kept a little further out")
        human.move.DownHit.Actor = parts[0].Owner
        self.assertIs(needed(human), parts[0])

    def test_the_accordion_walls_spare_may_behind_the_companion_shield(self):
        text = patched(MUSIC + "LevelMechanics/Classic/SqueezeBox/SqueezeBoxProjectile.as").replace("if(", "if (")
        for human in ("May", "Cody"):
            hurt = []
            players = {n: NS(name=n, IsMay=lambda n=n: n == "May", IsPlayerDead=lambda: False, HasControl=lambda: False) for n in ("May", "Cody")}
            found, _ = subset.load(text, ["ItoShieldCoversMay", "DamagePlayer"], subset.Names("none", {}), {
                "bPlayerCanTakeDamage": True, "this": None, "Game": NS(GetMay=lambda: players["May"]), "ItoSolo": NS(IsCompanion=lambda p: p.name != human),
                "ItoCoop": NS(HumanCountsForBoth=lambda _, p, __: p.name == human), "DamagePlayerHealth": lambda p, _: hurt.append(p.name), "NetOnKilledPlayer": lambda *_: None})
            for player in players.values():
                found["DamagePlayer"](player)
            self.assertEqual(hurt, [] if human == "May" else ["Cody"], "a human Cody still needs his shield")


@unittest.skipUnless((REAL_GAME / "Nuts/Content/Paks").exists(), "game not installed")
class RealLevels(unittest.TestCase):
    def check(self, level):
        package = f"Nuts/Content/Maps/Music/{level}.umap"
        header = ue_assets.read_asset(sorted((REAL_GAME / "Nuts/Content/Paks").glob("*.pak")), package)
        actors = {a.name: a.location for a in mechanism_catalog.analyze(ue_assets.Package(*header), package, mechanism_catalog.script_broadcasts(REAL_GAME / "Nuts/Script")).actors.values()}
        for name, where in PLACED[level].items():
            self.assertIn(name, actors)
            for have, want in zip(actors[name], where or ()):
                self.assertAlmostEqual(have, want, delta=1.5, msg=name)

    def test_portable_speaker_room(self):
        self.check(SPEAKER)

    def test_studio_a(self):
        self.check(STUDIO)

    def test_organ(self):
        self.check(ORGAN)

    def test_every_actor_named_by_the_module_is_pinned(self):
        names = set(re.findall(r'"((?:BP_|SpeakerLaunch|LaunchVolume_|Checkpoint)\w+)"', WORK))
        self.assertEqual(names - {n for rows in PLACED.values() for n in rows} - {"BP_BouncingSpeaker2"}, set())


if __name__ == "__main__":
    unittest.main()
