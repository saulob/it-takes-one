"""D7A3F8: a station outliving its puzzle (ITO-7EAKZ4), and the Attic crossed on two ways: chime bridge, light room, walks before the show.
The shipped station, passage and task functions run through as_subset on the cooked coordinates; jumps, pipes, lights and panels are modelled
after the original scripts. Runtime is tested manually."""
import math
import re
import unittest
from types import SimpleNamespace as NS

import as_subset as subset
import test_c9a6f3 as attic
from helpers import REAL_GAME
from test_c9a6f3 import ATTIC, ATTIC_FUNCTIONS, DT, PHASES, Attic
from test_coop_garden import body, patched
from test_e8c4f2 import STEP_FUNCTIONS, STEPPER, TASK, TASK_FUNCTIONS, Character, Thing, cast
from test_spaced_out_sidescroller import source

V, Text, Array = subset.Vector, subset.Text, subset.Array
PASSAGE, STATION, ASSIST = source("ItoAtticPassage.as"), source("ItoStation.as"), source("ItoAssist.as")
UP, ZERO = V(0, 0, 1), V()
ENUMS = {**subset.enums(ATTIC, PASSAGE, TASK, source("ItoAuthority.as")), **PHASES}
ATTIC_CALLS = ATTIC_FUNCTIONS + ["FrameCompanion", "WatchesCompanion", "StepName", "StepMechanism", "StepGoal", "ReportShow", "DescribeShow", "ReportClub", "DescribeClub",
                                 "NotePlaying", "CompanionPlays", "NotePressing", "PressesItself", "SwitchRefusal", "TransferText", "NoteDuet", "StartDuet", "IsDuet", "DuetHolds", "DuetSide", "DuetBlock", "DuetText"]
PASSAGE_CALLS = [n for n in re.findall(r"^\t(?:void|bool|float|int|FString|FVector|USceneComponent|AOneShotInteraction|AHazePlayerCharacter) (\w+)\(", PASSAGE, re.M)
                 if n not in ("Setup", "OnActivated", "OnDeactivated", "ScanPlaces", "ScanLightRoom", "AddSwing", "LeapTo")]
SPOTS = {m[1]: V(*(float(x.strip().rstrip("f")) for x in m[2].split(","))) for m in re.finditer(r"^\tconst FVector (\w+) = FVector\(([^)]*)\);", PASSAGE, re.M)}
WALL, LIGHT, END = "Backstage/Music_Backstage_MusicTechWall_BP", "Backstage/Music_Backstage_LightRoom_BP", "Ending/Music_Ending_BP"
# Placed actors of the cooked levels; RealLevels compares every row with the installed game.
PLACED = {
    WALL: {"Checkpoint_1": (-4530, -3530, 1446), "BP_MusicTechWallLeaningTruss_2": (-2480, -3540, 4120), "BP_BackstagePowerSwitch2_2": None, "MTW_AfterChimeTrigger": (-630, -3460, None)},
    LIGHT: {"Checkpoint23": (47085, 119725, -28346), "BP_LightRoomSpotlight_2": None, "BP_LightRoomRotatingPlatform2": (59261, 119725, -28368), "BP_LightRoomRotatingPlatform_2": (66608, 118530, -28368),
            "BP_LightRoomFoldingPlatform5": (72267, 118340, -28328), "BP_LightRoomFoldingPlatform8": (73357, 118740, -28328), "BP_LightRoomSwingingTruss_2": (68770, 118510, -26580),
            "BP_LightRoomSwingingTruss2": (78250, 118530, -26590), "BP_LightRoomSwingingTruss3": (81470, 118510, -26590), "OneShotInteraction_1": (84530, 118540, -28330),
            "BP_LightRoomActivationPoint5": (66410, 120640, None), "BP_LightRoomActivationPoint6": (72265, 116639, None), "BP_LightRoomActivationPoint7": (73351, 120436, None), "BP_LightRoomActivationPoint8": None},
    END: {"Checkpoint_2": (89826, 14753, 7208), "Checkpoint1": (95481, 12760, 8815), "Checkpoint3": (96890, 13758, 8815), "Checkpoint_1": (98182, 11841, 7693), "Checkpoint5": (98387, 10871, 7693),
          "Checkpoint_4": (98756, 21510, 10115), "OneShotInteraction_1": (97822, 15370, 8785), "OneShotInteraction_2": (93446, 14439, 7210), "OneShotInteraction_3": (100724, 13508, 7644)}}
FLOOR = -28345.0


# The defaults of the shipped claim: what a poster leaves out stays forbidden or empty.
CLAIM = {name: {"false": False, "true": True, '""': ""}.get(value.strip(), value) for name, value in re.findall(
    r"^\t(?:FString|bool) (\w+) = ([^;]+);", re.search(r"struct FItoClaim\n\{(.*?)\n\}", source("ItoAuthority.as"), re.S)[1], re.M)}


class Name(Text):
    def ToString(self):
        return Text(self)


def at(level, name):
    return V(*(v or 0 for v in PLACED[level][name]))


class Passage(Attic):
    """The world of test_c9a6f3 with the passage capability in place of the puzzle one."""
    place_flags = {}

    def build(self):
        world = self
        self.state = NS(**{k: Text() for k in ("Puzzle", "Phase", "HumanRole", "CompanionRole", "Waiting", "Condition", "Platform", "Logged", "Completed", "Recovery", "Club", "Show", "Transfer")}, Walker=None, WalkSeenAt=-100.0, TransferWalk=0, TransferTries=0, DuetAt=-100.0, DuetBoth=0.0, bDuetDone=False,
                        DuetAsked=Array(), DuetAsking=Array(), DuetHolding=Array(), DuetProgress=Array(), Mechanism=None, SeenAt=-100.0,
                        WatchedAt=-100.0, Watched=None, PlayingAt=-100.0, PressingAt=-100.0, Recoveries=0, Shout=NS(Target=None, AskedAt=-100.0, FiredAt=-100.0, Fired=0, Landed=0), Throw=NS(Target=None, AskedAt=-100.0, FiredAt=-100.0, Fired=0, Landed=0))
        self.assist, self.finished, self.jumps, self.deaths, self.used = NS(Mechanism=None, Family=Text(), Serial=0, Mode=0), [], {}, [], []
        self.running, self.unready, self.walk_goal = {"May": set(), "Cody": set()}, set(), None
        self.claim, self.released, self.dismissed, self.activity, self.auto_companion = None, [], [], Text(), True

        def need():
            return subset.Struct(Mechanism=None, Family="", HumanGoal="", CompanionGoal="", Awaited="", Station=V(), StationUp=V(), Arrive=150.0, bPlace=True, Posted=-100.0, Priority=0, FirstFrame=-1,
                                 bDriven=False, bDelegated=False, Companion=None)
        self.task = NS(Need=need(), Active=need(), Lease=-1, bArrived=False, bConfirmed=False, Effect=Text(), ConfirmedAt=-100.0, Result=Text(), Failure=Text(), FailedAt=-100.0, LastFamily=Text())
        assist = NS(IsBusy=lambda: world.assist.Mechanism is not None, Owns=lambda m: m is not None and world.assist.Mechanism is m, CurrentMechanism=lambda: world.assist.Mechanism,
                    CurrentFamily=lambda: Text(world.assist.Family), OwnerPlayer=lambda: world.companion if world.assist.Mechanism is not None else None, IsUserTask=lambda: False, PendingAssist=lambda: 0,
                    Acquire=self.acquire, Release=lambda m, why, *_: self.release(m), SetPhase=lambda *_: None, IsAssistTask=lambda: False, ForceClear=lambda *_: self.release(self.assist.Mechanism),
                    NoteFinished=lambda m, why: world.finished.append((m, str(why))), NoteRestarted=lambda m: None, HasStation=lambda: world.station is not None, SeparatedPuzzle=lambda: None,
                    LeavePosition=lambda why: setattr(world, "station", None), Describe=lambda: Text("task"), OwnerName=lambda: Text("none"),
                    NoteActivity=lambda text: setattr(world, "activity", text))
        log = NS(Info=self.log, Warning=self.log, Describe=lambda a: Text(a.Name if a is not None else "none"), PlayerName=lambda p: Text(p.name), Location=lambda p: Text("there"))
        solo = NS(IsCompanion=lambda p: p is world.companion, ShouldAdapt=lambda *_: True, IsSessionActive=lambda: True, GetCompanion=lambda: world.companion, GetHuman=lambda: world.human)
        moves = NS(MoveToward=self.steer, Release=lambda owner, why: self.steer(owner, None, None))
        common = {"Cast": cast, "FMath": NS(Min=min, Max=max, Abs=abs), "ItoLog": log, "ItoSolo": solo, "this": None, "IsPlayerDead": lambda p: p.name in world.dead, "int": int, "ItoAssist": assist,
                  "Game": NS(GetMay=lambda: world.may, GetCody=lambda: world.cody, IsInLoadingScreen=lambda: False), "ItoCompanionMove": moves, "ItoConfig": NS(IsOn=lambda *_: world.auto_companion, AutoCompanion=0),
                  "Time": NS(GetRealTimeSeconds=lambda: world.now, GetGameTimeSeconds=lambda: world.now, GetFrameNumber=lambda: int(world.now / DT)), "Math": NS(ConstrainVectorToPlane=lambda v, up: v.ConstrainToPlane(up)),
                  "System": NS(IsValid=lambda a: a is not None and not getattr(a, "dead", False)), "ItoGravity": NS(Epoch=lambda: 0), "UHazeMovementComponent": NS(Get=lambda p: p.move), "FItoCoopNeed": need,
                  "UItoCoopTaskState": NS(Get=lambda: world.task), "UItoAssistState": NS(Get=lambda: world.assist)}
        plain = ATTIC[ATTIC.index("namespace ItoAttic\n"):]
        found, _ = subset.load(plain, ATTIC_CALLS, subset.Names("ItoAttic", ENUMS), {**common, "UItoAtticState": NS(Get=lambda: world.state)})
        self.attic = NS(**{**subset.constants(ATTIC), **found})
        task, _ = subset.load(TASK[:STEPPER], TASK_FUNCTIONS + ["Observe"], subset.Names("ItoCoopTask", ENUMS), {**common, "Ready": self.available, "ItoContext": NS(NoteCompleted=lambda *_: None)})
        self.shared = NS(**{**subset.constants(TASK[:STEPPER]), **task, "Ready": self.available})
        self.controls = self.control(common)
        self.fields = {name: None for name in re.findall(r"^\t(?:A\w+) (\w+);", PASSAGE, re.M)}
        self.setup()
        for player in (self.may, self.cody):
            player.ActorRotation = 0
            player.IsAnyCapabilityActive = lambda kind, p=player: kind in world.running[p.name]
            player.HasControl = lambda: True
            player.GetActiveLevelSequenceActor = lambda p=player: "sequence" if p.name in world.unready else None
            self.stepper = getattr(self, "stepper", None) or {}
            self.stepper[player.name] = subset.load(TASK[STEPPER:], STEP_FUNCTIONS, subset.Names("none", ENUMS), {
                **common, "ItoCoopTask": self.shared, "Player": player, "AlignGravity": lambda state: True, "Place": self.place, "Reevaluate": lambda *_: None, "bPlaced": False, "BestDistance": -1.0,
                "BestAt": 0.0, "WalkStart": 0.0, "SeenEpoch": 0, "Rejected": Text(), "Rejections": 0, "GravityAsked": -1.0})
            self.work = getattr(self, "work", None) or {}
            self.work[player.name] = subset.load(PASSAGE, PASSAGE_CALLS, subset.Names("none", ENUMS), {
                **common, **self.fields, **SPOTS, "Player": player, "ItoAttic": self.attic, "ItoCoopTask": self.shared, "ScanPlaces": lambda: None, "WallFrame": ZERO, "LightFrame": ZERO, "EndFrame": ZERO,
                "bWall": "wall" in self.rooms, "bLight": "light" in self.rooms, "bEnd": "end" in self.rooms, "NextScan": 0.0, "LastPerch": -1, "BeamRoll": 0.0, "BeamSeen": -100.0, "bBeamSteady": False,
                "LeaptAt": -100.0, "LeapGoal": V(), "Route": 0, "Leg": 0, "bGoing": False, "LegSince": -100.0, "UsedAt": -100.0, "bUsed": False, "bInterrupted": False, "Legs": Array(), "Gates": Array(), "Leaps": Array(),
                "Swings": getattr(self, "swings", Array()), "SwingRolls": Array([0.0] * 3), "SwingsClear": Array([False] * 3), "LeapTo": self.leap,
                "bGuarding": False, "ShowClaim": 0, "ShowWalk": 0, "LostSince": -1.0, "bRestoring": False, "Restored": 0, "NextShowLine": 0.0, "FItoClaim": lambda: subset.Struct(**CLAIM),
                "ItoAuthority": NS(PostAs=self.claims, ReleaseGeneration=self.unclaim), "ItoControl": self.controls, "UItoAtticState": NS(Get=lambda: world.state), "SceneView": NS(IsFullScreen=lambda: True, GetFullScreenPlayer=lambda: world.human), "ItoRecall": NS(Dismiss=lambda why: world.dismissed.append(str(why))),
                "UCharacterAutoMoveCapability": NS(StaticClass=lambda: "auto"), "UCharacterSlowStrafeCapability": NS(StaticClass=lambda: "strafe")})

    def control(self, common):
        """The shipped switch; only the engine's own controller swap and its routing are modelled."""
        world, self.routed, self.stuck, self.swaps, self.held_view = self, self.human_name, 0, [], None
        self.switching = NS(bSwitchPending=False, SwitchFrom=2, SwitchTo=2, SwitchAttempt=0, SwitchRequested=-100.0, LastSwitch=-100.0, bViewLatched=False, Switches=0)

        def swap(*_):
            world.swaps.append(round(world.now, 2))
            if world.stuck > 0:
                world.stuck -= 1
            else:
                world.routed = "Cody" if world.routed == "May" else "May"
        solo = type("Solo", (), {"ControlledCharacter": property(lambda _: None, lambda _, who: world.take_role(("May", "Cody")[who]))})()
        source_text = source("ItoControl.as")
        found, _ = subset.load(source_text[source_text.index("namespace ItoControl\n"):], ["SwitchRefusal", "Commit", "RequestSwitch", "VerifySwitch"], subset.Names("ItoControl", {"EHazePlayer::May": 0, "EHazePlayer::Cody": 1}), {
            **common, **subset.constants(source_text), "UItoControlState": NS(Get=lambda: world.switching), "UItoSoloState": NS(Get=lambda: solo), "Now": lambda: world.now, "ItoContext": NS(CarriedByPlatform=lambda _: False),
            "Gameplay": NS(IsGamePaused=lambda: False), "ItoInteractiveSequence": NS(IsPlayable=lambda _: False), "ItoChaseRestart": NS(Pending=lambda: False), "ItoAttic": self.attic,
            "CharacterOf": lambda p: 0 if p.IsMay() else 1, "PlayerOf": lambda who: (world.may, world.cody)[who], "DeviceName": lambda _: Text("controller"), "Routing": lambda: Text("routed to " + world.routed),
            "ActionReceivers": lambda *_: Text("none"), "ButtonView": 0, "KeepTimeControl": lambda _: None, "ItoStation": NS(LeaveBehind=lambda _: None), "RoutedPlayer": lambda: world.may if world.routed == "May" else world.cody,
            "InputSeen": lambda *_: -100.0, "Lobby": NS(GetLobby=lambda: NS(Debug_SwapControllers=swap)), "System": NS(IsValid=common["System"].IsValid, ExecuteConsoleCommand=swap)})
        return NS(**found)

    def take_role(self, name):
        if name == self.human_name:
            return
        self.human_name = name
        self.work[name][0]["LeaveShow"](Text("the companion role moved to the other character"))
        self.assist.Mechanism, self.task.Lease = None, -1

    def available(self, player):
        return player.name not in self.dead and player.name not in self.unready

    def claims(self, claim, poster):
        self.claim = claim
        return 1

    def unclaim(self, owner, generation, why):
        self.claim = None
        self.released.append(str(why))

    def steer(self, owner, purpose, to, *_):
        if str(owner) == "AtticWalk":
            self.walk_goal = to
        else:
            self.moved = to

    def leap(self, goal, now):
        space, me = self.work[self.companion.name][1], self.companion
        self.assertion(me.grounded, "a jump in the air")
        space["LeaptAt"], space["LeapGoal"] = now, goal
        self.jumps[me.name], me.grounded = [now, me.ActorLocation, goal + UP * 80], False

    def assertion(self, held, why):
        if not held:
            raise AssertionError(why)

    def surface(self, player):
        """Height of the floor under the character, or None over a gap."""
        return None

    def respawn_at(self, player):
        return player.ActorLocation

    def kill(self, player, why):
        self.deaths.append((player.name, why))
        self.dead.add(player.name)
        self.respawns = {**getattr(self, "respawns", {}), player.name: self.now + 1.5}

    def use(self, exit_actor, player):
        exit_actor.ActivePlayer = player
        self.used.append((exit_actor.Name, player.name))

    def one_shot(self, level, name, deaf=False):
        shot = self.thing("AOneShotInteraction", at(level, name), name=name, ActivePlayer=None)
        shot.TriggerComponent = NS(StartActivating=(lambda p: None) if deaf else (lambda p: self.use(shot, p)))
        shot.OnTriggerComponentActivated = lambda trigger, p: self.use(shot, p)
        return shot

    def tick(self):
        self.now += DT
        for name, when in list(getattr(self, "respawns", {}).items()):
            if self.now >= when:
                player = self.may if name == "May" else self.cody
                player.ActorLocation, player.grounded = self.respawn_at(player), True
                self.jumps.pop(name, None)
                self.dead.discard(name)
                del self.respawns[name]
        self.drive_human()
        self.controls.VerifySwitch()
        name = self.companion.name
        self.work[name][0]["TickActive"](DT)
        self.stepper[name][0]["TickActive"](DT)
        goal, me = self.moved if self.moved is not None else self.walk_goal, self.companion
        if goal is not None and me.grounded and me.name not in self.dead:
            way = V(goal.X - me.ActorLocation.X, goal.Y - me.ActorLocation.Y, 0)
            me.ActorLocation = me.ActorLocation + way.GetSafeNormal() * min(way.Size(), self.speed() * DT)
        self.originals()
        for player in (self.may, self.cody):
            self.fall(player)

    def speed(self):
        return 700

    def drive_human(self):
        pass

    def fall(self, player):
        if player.name in self.dead:
            return
        if player.name in self.jumps:
            began, start, goal = self.jumps[player.name]
            part = (self.now - began) / 0.9
            if part < 1:
                player.ActorLocation = start + (goal - start) * part + UP * (4 * 260 * part * (1 - part))
                return
            player.ActorLocation = goal
            del self.jumps[player.name]
        ground, here = self.surface(player), player.ActorLocation
        if ground is not None and -20 <= here.Z - ground <= 30:
            player.ActorLocation, player.grounded = V(here.X, here.Y, ground), True
            return
        player.grounded = False
        player.ActorLocation = here - UP * (900 * DT)
        if ground is not None and here.Z > ground >= player.ActorLocation.Z:
            player.ActorLocation, player.grounded = V(here.X, here.Y, ground), True


class Chimes(Passage):
    """The original beam: May's weight tilts it, Cody's pipe adds to it, the pipes hang straight down."""
    PIPES = ((1300, -350, 5.0), (650, -260, 2.5), (0, -180, None), (-1300, 0, -5.0))

    def setup(self):
        self.roll, self.extra, self.obeys = 0.0, 0.0, True
        self.truss = self.thing("AMusicTechWallLeaningTruss", at(WALL, "BP_MusicTechWallLeaningTruss_2"), name="BP_MusicTechWallLeaningTruss_2")
        self.truss.MeshRoot = NS(RelativeRotation=NS(Roll=0.0), WorldTransform=NS(TransformPosition=lambda local: self.beam(local.Y, local.Z)))
        for index, (y, z, _) in enumerate(self.PIPES, 1):
            pipe = type("Pipe", (), {"WorldLocation": property(lambda _, y=y, z=z: self.beam(y, z))})()
            setattr(self.truss, f"ChimePipeRoot0{index}", pipe)
        self.fields["Truss"] = self.truss

    def beam(self, y, z):
        s, c = math.sin(math.radians(self.roll)), math.cos(math.radians(self.roll))
        return V(-2480 - (y * c + z * s), -3540, 4120 - y * s + z * c)

    def pipe(self):
        for index, (y, z, _) in enumerate(self.PIPES):
            top = self.beam(y, z) - UP * 1584
            if abs(top.X - self.cody.ActorLocation.X) < 180 and abs(top.Z - self.cody.ActorLocation.Z) < 60:
                return index
        return None

    def on_beam(self, player):
        return -3850 < player.ActorLocation.X < -1130 and player.ActorLocation.Z > 3350

    def surface(self, player):
        here = player.ActorLocation
        if player.IsMay() and self.on_beam(player):
            across = (-2480 - here.X) / math.cos(math.radians(self.roll))
            return self.beam(across, 175).Z
        if -852 < here.X < 792 and here.Z > 3100:
            return 3192.0
        if here.X < -4145:
            return 1440.0
        tops = [self.beam(y, z) - UP * 1584 for y, z, _ in self.PIPES]
        return next((t.Z for t in tops if abs(t.X - here.X) < 180 and here.Z > t.Z - 80), None)

    def respawn_at(self, player):
        return V(-4530, -3530, 1440)

    def drive_human(self):
        """The human does what the report tells it, and nothing else."""
        if not self.obeys or not self.human.grounded:
            return
        role, me = str(self.state.HumanRole), self.human
        if me.IsMay() and self.on_beam(me):
            goal = -1000 if "leaves the beam" in role else (-3780 if "left end" in role else (-1180 if "right end" in role else me.ActorLocation.X))
            if "leaves the beam" in role and me.ActorLocation.X > -1250:
                self.jumps[me.name], me.grounded = [self.now, me.ActorLocation, V(-700, -3540, 3230)], False
                return
            step = max(-600 * DT, min(600 * DT, goal - me.ActorLocation.X))
            me.ActorLocation = me.ActorLocation + V(step, 0, 0)
        elif me.IsCody():
            self.human_cody(me)

    def human_cody(self, me):
        """A person jumping to the next pipe once it is low and still."""
        index = self.pipe()
        if me.ActorLocation.X > -760:
            return
        goal = self.beam(*self.PIPES[(index if index is not None else -1) + 1][:2]) - UP * 1584 if index != 3 else V(-630, -3540, 3192)
        if index is None and me.ActorLocation.X > -4100:
            return
        if goal.Z - me.ActorLocation.Z < 330 and goal.Distance(me.ActorLocation) < 1450 and self.still > 0.4:
            self.jumps[me.name], me.grounded = [self.now, me.ActorLocation, goal + UP * 60], False

    def originals(self):
        index, before = self.pipe() if self.cody.grounded else None, self.roll
        if index is None:
            self.extra = 0.0 if self.cody.grounded else self.extra
        elif self.PIPES[index][2] is not None:
            self.extra = self.PIPES[index][2]
        may = self.may.grounded and self.on_beam(self.may)
        target = max(-25.0, min(25.0, 25 * (-(self.may.ActorLocation.X + 2480)) / 1400)) if may else 0.0
        riders = [p for p in (self.may, self.cody) if p.grounded]
        cody_y = self.PIPES[index] if index is not None else None
        self.roll += (target + self.extra - self.roll) * min(1.0, DT * (2.0 if may else 0.5))
        self.truss.MeshRoot.RelativeRotation.Roll = self.roll
        self.still = 0.0 if abs(self.roll - before) / DT > 3 else getattr(self, "still", 0.0) + DT
        if cody_y and self.cody in riders:
            top = self.beam(*cody_y[:2]) - UP * 1584
            self.cody.ActorLocation = V(top.X, top.Y, top.Z)
        if may:
            self.may.ActorLocation = V(self.may.ActorLocation.X, -3540, self.surface(self.may))
        if self.cody.ActorLocation.Z < 700 and "Cody" not in self.dead:
            self.kill(self.cody, "fell from the pipes")


MAY_BEAM, CODY_LOW, FAR = V(-3000, -3540, 4295), V(-4790, -3540, 1440), 3192.0


class ChimeCases(unittest.TestCase):
    def across(self, world):
        return all(p.ActorLocation.X > -860 and p.grounded and abs(p.ActorLocation.Z - FAR) < 5 for p in (world.may, world.cody))

    def test_human_may_is_joined_by_cody_on_the_pipes(self):
        world = Chimes("May", MAY_BEAM, CODY_LOW, wall=True)
        self.assertTrue(world.run(70, lambda: self.across(world)), (world.cody.ActorLocation, world.state.Phase, world.roll))
        self.assertEqual((world.placed, world.deaths), ([], []), "his own way: no placement, no fall")
        world.run(3)
        self.assertIsNone(world.assist.Mechanism, "free to follow afterwards")
        self.assertEqual(world.finished[-1][0], world.truss)
        self.assertIn("Chime bridge", str(world.state.Completed))

    def test_human_cody_crosses_while_may_tilts_the_beam(self):
        world = Chimes("Cody", MAY_BEAM, CODY_LOW + V(500, 0, 0), wall=True)
        self.assertTrue(world.run(70, lambda: self.across(world)), (world.cody.ActorLocation, world.may.ActorLocation, world.state.Phase, world.roll))
        self.assertEqual((world.placed, world.deaths), ([], []))
        world.run(3)
        self.assertIsNone(world.assist.Mechanism)

    def test_may_keeps_the_beam_for_as_long_as_the_human_takes(self):
        world = Chimes("Cody", MAY_BEAM, CODY_LOW, wall=True)
        world.obeys = False
        world.run(40)
        self.assertGreater(world.roll, 20, "the first pipe stays in reach")
        self.assertIs(world.assist.Mechanism, world.truss)

    def test_cody_waits_for_a_beam_tilted_the_wrong_way(self):
        world = Chimes("May", V(-1300, -3540, 4000), CODY_LOW, wall=True)
        world.obeys = False
        world.run(25)
        self.assertEqual((world.jumps, world.deaths, world.placed), ({}, [], []))
        self.assertIn("left end of the beam", str(world.attic.Describe()))

    def test_a_fall_a_death_and_a_switch_never_start_a_softlock(self):
        world = Chimes("May", MAY_BEAM, CODY_LOW, wall=True)
        self.assertTrue(world.run(40, lambda: world.pipe() == 1 and world.cody.grounded))
        world.kill(world.cody, "a missed jump")
        world.run(3)
        self.assertEqual(world.state.Recoveries, 1)
        self.assertTrue(world.run(70, lambda: world.pipe() == 1 and world.cody.grounded))
        world.station = object()
        world.switch_roles()
        world.run(1)
        self.assertIsNone(world.station, "a kept place gives way to the bridge")
        self.assertTrue(world.run(70, lambda: self.across(world)), "May tilts for the human Cody from the pipe he stands on")

    def test_cody_regrouped_onto_the_beam_goes_back_to_his_own_way(self):
        world = Chimes("May", MAY_BEAM, V(-2480, -3540, 4295), wall=True)
        world.surface = lambda p, real=world.surface: real(p) if p.IsMay() or p.ActorLocation.Z < 4000 else 4295.0
        self.assertTrue(world.run(70, lambda: self.across(world)))
        self.assertEqual(len(world.placed), 1)


def switch_roles(self):
    self.assist.Mechanism, self.task.Lease, self.moved, self.walk_goal = None, -1, None, None
    self.human_name = self.companion.name
    self.work[self.companion.name][0]["ResetWay"]()


Passage.switch_roles = switch_roles


class LightRoom(Passage):
    """Platforms from the cooked level, panels and lights from the original scripts. The human May moves two lights."""
    SLABS = ((45781, 51215, 119528, 119922), (51792, 52420, 119500, 119930), (52770, 53398, 119500, 119930), (53788, 54252, 119150, 119620), (54593, 55057, 119910, 120380), (55533, 55997, 119150, 119620),
             (56493, 56957, 119910, 120380), (57368, 59262, 119520, 119940), (61130, 64450, 119520, 119940), (66610, 71910, 118330, 118720), (74167, 79466, 118330, 118720), (80262, 84700, 118330, 118720))

    def setup(self):
        self.panels = {n: 0.0 for n in (5, 6, 7, 8)}
        self.held = {n: -9.0 for n in self.panels}
        self.up = {n: 0.0 for n in self.panels}
        self.left, self.right = (self.light(V(47000, 119725, FLOOR), on) for on in (True, False))
        self.spot = self.thing("ALightRoomSpotlight", V(47085, 119725, -26000), name="BP_LightRoomSpotlight_2", bHasActivated=True, LeftSpotlightLocationActor=self.left, RightSpotlightLocationActor=self.right,
                               PlayerToFollow=self.cody)
        bridge = lambda n, field: type("Up", (Thing,), {field: property(lambda _: self.up[n] >= 1.0)})(kinds=("AActor",), dead=False, IsActorBeingDestroyed=lambda: False, Name=Text(str(n)))
        self.fields.update(Spotlight=self.spot, FirstBridge=bridge(8, "bTrussIsUp"), SecondBridge=bridge(5, "bTrussIsUp"), FirstFold=bridge(6, "bPlatformIsUp"), SecondFold=bridge(7, "bPlatformIsUp"),
                           LightExit=self.one_shot(LIGHT, "OneShotInteraction_1"))
        self.swings = Array([self.thing("ALightRoomSwingingTruss", at(LIGHT, n), name=n, MeshRoot=NS(RelativeRotation=NS(Roll=0.0))) for n in
                             ("BP_LightRoomSwingingTruss_2", "BP_LightRoomSwingingTruss2", "BP_LightRoomSwingingTruss3")])
        self.dark, self.helps, self.returns, self.checkpoint = 0.0, True, True, V(47085, 119725, FLOOR)

    def light(self, where, on):
        light = self.thing("ALightRoomSpotlightLocationActor", where, bIsProvidingLight=on)
        light.IsProvidingLightToPlayer = lambda p: light.bIsProvidingLight and light.ActorLocation.Dist2D(p.ActorLocation) < 280
        return light

    PANELS = {5: V(66410, 120640, FLOOR), 6: V(72265, 116639, FLOOR), 7: V(73351, 120436, FLOOR), 8: V(60200, 121300, FLOOR)}

    def surface(self, player):
        here = player.ActorLocation
        flat = any(a <= here.X <= b and c <= here.Y <= d for a, b, c, d in self.SLABS)
        flat |= self.up[8] >= 0.97 and 59250 <= here.X <= 61140 and 119520 <= here.Y <= 119940
        flat |= self.up[5] >= 0.97 and (64370 <= here.X <= 64760 and 118330 <= here.Y <= 119930 or 64370 <= here.X <= 66615 and 118330 <= here.Y <= 118720)
        flat |= self.up[6] >= 0.97 and 71896 <= here.X <= 72638 and 118330 <= here.Y <= 118720
        flat |= self.up[7] >= 0.97 and 72986 <= here.X <= 73728 and 118330 <= here.Y <= 118720
        return FLOOR if flat else None

    def respawn_at(self, player):
        return self.checkpoint

    def aim(self, light, goal):
        way = V(goal.X - light.ActorLocation.X, goal.Y - light.ActorLocation.Y, 0)
        light.ActorLocation = light.ActorLocation + way.GetSafeNormal() * min(way.Size(), 1750 * DT)

    def drive_human(self):
        if not self.helps:
            return
        here = self.cody.ActorLocation
        panels = [n for n, low, high in ((8, 58600, 61200), (5, 63700, 66700)) if low < here.X < high]
        self.aim(self.left, self.PANELS[panels[0]] if panels else (self.PANELS[6] if 71400 < here.X < 72800 else V(here.X + 300, here.Y, 0)))
        self.right.bIsProvidingLight = here.X > 62740 or self.right.bIsProvidingLight
        charged = self.returns and self.up[6] >= 1.0 and self.up[7] >= 1.0
        self.aim(self.right, self.PANELS[7] if 71400 < here.X < 73900 and not charged else V(here.X + 300, here.Y, 0))

    def originals(self):
        for n, where in self.PANELS.items():
            lit = any(l.bIsProvidingLight and l.ActorLocation.Dist2D(where) < 400 for l in (self.left, self.right))
            if lit:
                self.panels[n], self.held[n] = min(1.0, self.panels[n] + DT), self.now
            elif self.now - self.held[n] > 0.25:
                self.panels[n] = max(0.0, self.panels[n] - 0.3 * DT)
            wants = self.panels[n] >= 1.0 or (self.panels[n] > 0 and self.up[n] > 0)
            self.up[n] = max(0.0, min(1.0, self.up[n] + (DT if wants else -DT) / (0.75 if n in (6, 7) else 1.5)))
        for index, swing in enumerate(self.swings):
            phase = ((self.now + index * 1.9) / 4.5) % 2
            swing.MeshRoot.RelativeRotation.Roll = 35 * math.cos(math.pi * phase)
            offset = 1755 * math.tan(math.radians(swing.MeshRoot.RelativeRotation.Roll))
            if abs(self.cody.ActorLocation.X - swing.ActorLocation.X) < 110 and abs(offset) < 160 and "Cody" not in self.dead:
                self.kill(self.cody, "swinging truss")
        here = self.cody.ActorLocation
        for x, y in ((54810, 120130), (57640, 119740), (61620, 119740), (67080, 118540), (70850, 118510), (76720, 118510), (84420, 118510)):
            if self.cody.grounded and abs(here.X - x) < 150 and x > self.checkpoint.X:
                self.checkpoint = V(x, y, FLOOR)
        lit = self.left.IsProvidingLightToPlayer(self.cody) or self.right.IsProvidingLightToPlayer(self.cody)
        self.dark = 0.0 if lit or here.X < 66480 else self.dark + DT
        if "Cody" in self.dead:
            self.dark = 0.0
        elif self.dark > 4:
            self.kill(self.cody, "darkness")
        elif here.Z < -29490:
            self.kill(self.cody, "fell")


class LightCases(unittest.TestCase):
    def test_human_may_leads_cody_through_the_whole_room(self):
        world = LightRoom("May", V(47000, 119000, FLOOR), V(47085, 119725, FLOOR), light=True)
        self.assertTrue(world.run(200, lambda: world.used), (world.cody.ActorLocation, world.state.Phase, world.state.Waiting, world.deaths))
        self.assertEqual(world.used, [("OneShotInteraction_1", "Cody")])
        self.assertEqual((world.deaths, world.placed), ([], []))
        world.run(3)
        self.assertEqual(world.finished[-1][0], world.spot)

    def test_a_light_that_never_returns_costs_a_life_and_not_the_room(self):
        world = LightRoom("May", V(47000, 119000, FLOOR), V(47085, 119725, FLOOR), light=True)
        world.returns = False
        self.assertTrue(world.run(200, lambda: world.used), (world.cody.ActorLocation, world.state.Phase, world.state.Waiting, world.deaths))
        self.assertEqual(world.placed, [])
        self.assertLessEqual(len(world.deaths), 1)

    def test_he_goes_nowhere_without_her_light(self):
        world = LightRoom("May", V(47000, 119000, FLOOR), V(47085, 119725, FLOOR), light=True)
        world.helps, world.left.ActorLocation = False, V(46000, 119725, FLOOR)
        world.run(20)
        self.assertLess(world.cody.ActorLocation.X, 47700)
        self.assertTrue(world.attic.WatchesCompanion(), "the human watches Cody, whom the level frames")
        self.assertIn("a light on the companion or ahead of it", str(world.attic.Describe()))

    def test_a_platform_without_light_is_waited_for(self):
        world = LightRoom("May", V(47000, 119000, FLOOR), V(59000, 119725, FLOOR), light=True)
        world.helps, world.left.ActorLocation = False, V(59100, 119725, FLOOR)
        world.run(15)
        self.assertEqual((world.deaths, world.placed), ([], []))
        self.assertLess(world.cody.ActorLocation.X, 59262)
        self.assertIn("the rotating platform up", str(world.state.Waiting))

    def test_a_blocked_leg_is_recovered_once_its_time_is_up(self):
        world = LightRoom("May", V(47000, 119000, FLOOR), V(47085, 119725, FLOOR), light=True)
        world.speed = lambda: 0 if 49000 < world.cody.ActorLocation.X < 50000 else 700
        self.assertTrue(world.run(200, lambda: world.used))
        self.assertEqual((len(world.placed), world.deaths), (1, []))

    def test_a_death_continues_from_the_checkpoint(self):
        for x in (54020, 65500, 69000, 77700):
            world = LightRoom("May", V(47000, 119000, FLOOR), V(47085, 119725, FLOOR), light=True)
            self.assertTrue(world.run(200, lambda: world.cody.ActorLocation.X > x), x)
            world.kill(world.cody, "test")
            self.assertTrue(world.run(200, lambda: world.used), (x, world.cody.ActorLocation, world.state.Phase, world.state.Waiting, world.deaths))
            self.assertEqual(world.state.Recoveries, 1)

    def test_the_human_walker_is_left_alone(self):
        world = LightRoom("Cody", V(47000, 119000, FLOOR), V(47085, 119725, FLOOR), light=True)
        world.run(3)
        self.assertIsNone(world.assist.Mechanism)
        self.assertFalse(world.attic.WatchesCompanion())

    def test_every_panel_is_in_reach_of_the_companion_for_a_human_walker(self):
        radius = float(re.search(r"ItoPanelRadius = ([\d.]+)f", patched("Cake/LevelSpecific/Music/LevelMechanics/Backstage/LightRoom/LightRoomSpotlight.as"))[1])
        for panel, stand in ((5, V(64377, 119725)), (6, V(71904, 118520)), (7, V(72267, 118528))):
            self.assertLess(self.flat(LightRoom.PANELS[panel], stand), radius, f"panel {panel}")
        self.assertLessEqual(radius, 3000, "the original lights reach 3000 uu from the walker")

    @staticmethod
    def flat(a, b):
        return math.hypot(a.X - b.X, a.Y - b.Y)


class Show(Passage):
    """The three walks before the show: only the walker's slow walk runs, the level holds the other one."""
    WALKS = (("May", "Checkpoint_2", "OneShotInteraction_2", "Cody", "Checkpoint3"), ("Cody", "Checkpoint1", "OneShotInteraction_1", "May", "Checkpoint_1"),
             ("May", "Checkpoint_1", "OneShotInteraction_3", "Cody", "Checkpoint_4"))
    walks = True

    def setup(self):
        self.fields.update(DressingExit=self.one_shot(END, "OneShotInteraction_2"), FlipExit=self.one_shot(END, "OneShotInteraction_1", deaf=True), CurtainExit=self.one_shot(END, "OneShotInteraction_3"))

    def begin(self, index):
        walker, start, self.exit_name, other, wait = self.WALKS[index]
        who = {"May": self.may, "Cody": self.cody}
        who[walker].ActorLocation, who[other].ActorLocation = at(END, start), at(END, wait)
        self.running = {walker: {"strafe", "auto"} if index else {"strafe"}, other: set()}
        self.auto_until = self.now + 2

    def speed(self):
        return 300

    def surface(self, player):
        return player.ActorLocation.Z

    def drive_human(self):
        """The person walks as soon as the character on the controller can move, and interacts at the end."""
        me, exit_actor = self.human, next(e for e in (self.fields["DressingExit"], self.fields["FlipExit"], self.fields["CurtainExit"]) if e.Name == self.exit_name)
        if not self.walks or not self.running[me.name] or self.unready or self.switching.bSwitchPending or exit_actor.ActivePlayer is not None:
            return
        way = V(exit_actor.ActorLocation.X - me.ActorLocation.X, exit_actor.ActorLocation.Y - me.ActorLocation.Y, 0)
        me.ActorLocation = me.ActorLocation + way.GetSafeNormal() * min(way.Size(), 300 * DT)
        if way.Size() < 50:
            self.use(exit_actor, me)

    def originals(self):
        if self.now > self.auto_until:
            for running in self.running.values():
                running.discard("auto")


class ShowCases(unittest.TestCase):
    def test_the_human_makes_every_walk(self):
        for human in ("May", "Cody"):
            for index in range(3):
                world = Show(human, V(), V(), end=True)
                world.begin(index)
                walker, waits = world.WALKS[index][0], world.WALKS[index][3]
                held = {"May": world.may, "Cody": world.cody}[waits].ActorLocation
                self.assertTrue(world.run(60, lambda: world.used), (human, index))
                self.assertEqual((world.used, world.human_name, len(world.swaps)), ([(world.exit_name, walker)], walker, int(human != walker)))
                self.assertLess({"May": world.may, "Cody": world.cody}[waits].ActorLocation.Distance(held), 1)
                self.assertFalse(world.attic.WatchesCompanion())
                self.assertIsNone(world.assist.Mechanism, "no task is left to stand in the way of the last interaction")

    def test_a_companion_never_walks(self):
        for human, index in (("Cody", 0), ("May", 1), ("Cody", 2)):
            world = Show(human, V(), V(), end=True)
            world.begin(index)
            world.stuck, before = 100, world.companion.ActorLocation
            world.run(20)
            self.assertEqual((world.used, world.placed), ([], []))
            self.assertLess(world.companion.ActorLocation.Distance(before), 1)


STATION_CALLS = ["NoteFinished", "NoteRestarted", "DropFinished", "FinishedIndex", "IsFinished", "FinishedResult", "HasStation", "HoldsPosition", "StationKind", "StationShortName", "StationAnchor", "LeavePosition",
                 "HoldPosition", "StationReachOf"]


class Knobs:
    """ITO-7EAKZ4: the shipped station functions of ItoAssist and ItoStation on the tech wall."""

    def __init__(self):
        world, self.now, self.lines, self.task = self, 500.0, [], None
        self.knobs = Thing(kinds=("AActor",), ActorLocation=V(-9000, -3540, 1500), Name=Name("BP_MusicTechKnobs_3"), dead=False, IsActorBeingDestroyed=lambda: False, room="MusicTechWall")
        self.plate = Thing(kinds=("AActor", "APressurePlate"), ActorLocation=V(), Name=Name("Plate"), dead=False, IsActorBeingDestroyed=lambda: False, room="MusicTechWall", solved=False)
        self.plate.ItoPuzzleSolved = lambda: self.plate.solved
        self.floor = Thing(kinds=("AActor",), Name=Text("Floor"), room="MusicTechWall")
        self.may, self.cody = Character(self, "May", V(-3000, -3540, 4295)), Character(self, "Cody", V(-9000, -3500, 1440))
        for player in (self.may, self.cody):
            player.move.DownHit.Actor = self.floor
        self.companion_name = "Cody"
        self.state = NS(StationOwner=2, StationAnchor=None, StationAnchorName=Text(), StationWhy=Text(), bStationChosen=False, StationKind=Text(), StationShort=Text(), StationSince=0.0, StationSpot=V(), StationReach=0.0,
                        StationReleased=Text(), FinishedObjects=Array(), FinishedResults=Array(), FinishedTimes=Array())
        log = NS(Info=lambda tag, line: self.lines.append(str(line)), Describe=lambda a: Text(a.Name), PlayerName=lambda p: Text(p.name), Location=lambda _: Text("there"))
        solo = NS(IsCompanion=lambda p: p.name == world.companion_name, IsSessionActive=lambda: True)
        common = {"ItoLog": log, "ItoSolo": solo, "Cast": cast, "System": NS(IsValid=lambda a: a is not None and not a.dead), "int": int}
        self.assist = subset.load(ASSIST, STATION_CALLS, subset.Names("ItoAssist", {"EHazePlayer::May": 0, "EHazePlayer::Cody": 1, "EHazePlayer::MAX": 2}), {
            **common, "UItoAssistState": NS(Get=lambda: self.state), "Now": lambda: self.now, "CharacterOf": lambda p: 0 if p.IsMay() else 1, "Owns": lambda m: m is not None and m is self.task})[0]
        lease = NS(**self.assist, StationStep="TimeStep", IsBusy=lambda: self.task is not None, OwnerPlayer=lambda: self.companion, CurrentMechanism=lambda: self.task, CurrentFamily=lambda: Text("TechKnobs"),
                   SeparatedPuzzle=lambda: None, Owns=lambda m: m is self.task, SeparationName=lambda: Text())
        found = subset.load(STATION.replace("UObject& OutAnchor, FString& OutKind)", ")").replace("AHazePlayerCharacter Left, )", "AHazePlayerCharacter Left)"),
                            ["Ended", "FollowsMechanism", "HeldBy", "SharedContext", "SharesPuzzle"], subset.Names("ItoStation", {}), {
            **common, "ItoAssist": lease, "CloneActive": lambda _: False, "MovedOn": self.moved_on, "UTimeControlActorComponent": NS(Get=lambda _: None),
            "ItoSnowGlobe": NS(MagnetOf=lambda _: None), "ItoPerch": NS(PadOf=lambda _: None), "OutAnchor": None, "OutKind": Text()})
        self.station, self.scope = found

    companion = property(lambda self: self.may if self.companion_name == "May" else self.cody)

    def moved_on(self, holder, anchor):
        human = holder.OtherPlayer.move.DownHit.Actor
        return Text("the human moved on") if human.room != anchor.room else Text()

    def switch(self):
        """What a switch does to the one left behind: only the context matters here."""
        left = self.may if self.companion_name == "Cody" else self.cody
        why = self.station["SharedContext"](left)
        self.companion_name = left.name
        if why.IsEmpty():
            self.assist["LeavePosition"]("no puzzle step in reach")
        else:
            self.assist["HoldPosition"](left, self.scope["OutAnchor"], why, True, self.scope["OutKind"])


class StationCases(unittest.TestCase):
    def test_ito_7eakz4_the_finished_knobs_let_cody_go(self):
        world = Knobs()
        world.assist["HoldPosition"](world.cody, world.knobs, Text("same puzzle as May's position at BP_MusicTechKnobs_3 (Context)"), True, Text("Context"))
        world.now += 60
        self.assertEqual(world.station["Ended"](world.cody), "", "still needed: the knobs have not finished, whatever the distance")
        self.assertIn("has not confirmed its end", world.station["HeldBy"](world.cody))
        world.assist["NoteFinished"](world.knobs, Text("May entered the power cable"))
        self.assertEqual(world.station["Ended"](world.cody), "")
        world.now += 3.1
        self.assertIn("BP_MusicTechKnobs_3 is done: May entered the power cable", world.station["Ended"](world.cody))

    def test_no_switch_revives_a_finished_puzzle(self):
        world = Knobs()
        world.task = world.knobs
        world.switch()
        self.assertTrue(world.assist["HoldsPosition"](world.may), "the running knobs are shared")
        world.task = None
        world.assist["NoteFinished"](world.knobs, Text("May entered the power cable"))
        for _ in range(4):
            world.switch()
            self.assertFalse(world.assist["HasStation"](), "nobody inherits a finished puzzle")

    def test_a_puzzle_worked_again_keeps_its_station(self):
        world = Knobs()
        world.assist["NoteFinished"](world.knobs, Text("done once"))
        world.now += 10
        world.assist["NoteRestarted"](world.knobs)
        world.assist["HoldPosition"](world.cody, world.knobs, Text("w"), True, Text("Context"))
        self.assertEqual(world.station["Ended"](world.cody), "")
        world.assist["NoteFinished"](world.knobs, Text("again"))
        world.task, world.now = world.knobs, world.now + 10
        self.assertEqual(world.station["Ended"](world.cody), "", "a task on it right now needs it")

    def test_a_coop_position_ends_when_the_human_reaches_another_room(self):
        world = Knobs()
        world.assist["HoldPosition"](world.cody, world.knobs, Text("next to it"), True, Text("Coop"))
        self.assertEqual(world.station["Ended"](world.cody), "")
        world.may.move.DownHit.Actor = Thing(kinds=("AActor",), Name=Text("Floor"), room="LightRoom")
        self.assertEqual(world.station["Ended"](world.cody), "the human moved on")

    def test_a_plate_under_the_holder_is_never_let_go_by_another_end(self):
        world = Knobs()
        world.assist["HoldPosition"](world.cody, world.plate, Text("standing on it"), True, Text("Plate"))
        world.assist["NoteFinished"](world.plate, Text("some task"))
        world.may.move.DownHit.Actor = Thing(kinds=("AActor",), Name=Text("Floor"), room="LightRoom")
        world.now += 60
        self.assertEqual(world.station["Ended"](world.cody), "")
        world.plate.solved = True
        self.assertIn("is solved", world.station["Ended"](world.cody))

    def test_the_record_is_bounded_and_unique(self):
        world = Knobs()
        for index in range(40):
            world.assist["NoteFinished"](NS(dead=False, n=index), Text("r"))
        self.assertEqual(len(world.state.FinishedObjects), 16)
        for _ in range(3):
            world.assist["NoteFinished"](world.knobs, Text("r"))
        self.assertEqual(sum(1 for o in world.state.FinishedObjects if o is world.knobs), 1)


CHASE_FALL = "Cake/LevelSpecific/Music/LevelMechanics/Backstage/SilentRoom/MicrophoneChase/MicrophoneChaseBrokenTrussFallCapability.as"


class ChaseFall:
    """The two falls of the microphone chase: the level kills whoever has not grappled when its slow motion ends."""

    def __init__(self, human, solo=True):
        self.may, self.cody = NS(name="May"), NS(name="Cody")
        self.may.OtherPlayer, self.cody.OtherPlayer = self.cody, self.may
        self.human = self.may if human == "May" else self.cody
        self.grappled, self.pressed, self.open, self.ticks = [], set(), False, {}
        spline = NS(GetLocationAtDistanceAlongSpline=lambda *_: V(), GetSplineLength=lambda: 100.0, GetUpVector=lambda: UP)
        component = NS(Get=lambda player: player.fall)
        for player in (self.may, self.cody):
            player.fall = NS(SplineComp=spline, PlayerUsedGrappleDuringBrokenTruss=lambda p: (setattr(p.fall, "SplineComp", None), self.grappled.append(p.name)))
            player.GetActorLocation = lambda: V()
            move = NS(ApplyDelta=lambda *_: None, ApplyTargetRotationDelta=lambda: None)
            acting = lambda what, p=player: self.open if str(what) == "CanBrokenTrussGrapple" else p.name in self.pressed
            crumbs = NS(LeaveMovementCrumb=lambda: None, LeaveAndTriggerDelegateCrumb=lambda call, params, p=player: self.ticks[p.name]["Crumb_UseGrapple"](None))
            self.ticks[player.name] = subset.load(patched(CHASE_FALL).replace("if(", "if ("), ["TickActive", "ItoGrapplesAfterHuman", "Crumb_UseGrapple"], subset.Names("none", {}), {
                "Player": player, "BrokenTrussComp": player.fall, "SplineTimer": 0.0, "bPressOnce": False, "HasControl": lambda: True, "IsActioning": acting, "CrumbComp": crumbs,
                "MoveComp": NS(MakeFrameMovement=lambda name: move, SetTargetFacingDirection=lambda *_: None), "MoveCharacter": lambda *_: None, "ActionNames": NS(SwingAttach="SwingAttach"),
                "ESplineCoordinateSpace": NS(World=0), "FHazeDelegateCrumbParams": lambda: None, "FHazeCrumbDelegate": lambda *_: None, "this": None, "UMicrophoneChaseBrokenTrussComponent": component,
                "ItoSolo": NS(IsCompanion=lambda p: solo and p is not self.human)})[0]

    def tick(self, count=1):
        for _ in range(count):
            for name in ("May", "Cody"):
                self.ticks[name]["TickActive"](DT)


class ChaseCases(unittest.TestCase):
    def test_the_companion_grapples_right_after_the_human(self):
        for human in ("May", "Cody"):
            fall = ChaseFall(human)
            fall.tick(5)
            self.assertEqual(fall.grappled, [], "the level has not opened the grapple yet")
            fall.open = True
            fall.tick(5)
            self.assertEqual(fall.grappled, [], "the human decides")
            fall.pressed.add(human)
            fall.tick(2)
            self.assertEqual(sorted(fall.grappled), ["Cody", "May"])
            self.assertEqual(fall.grappled[0], human)
            fall.tick(10)
            self.assertEqual(len(fall.grappled), 2)

    def test_two_players_still_press_their_own(self):
        fall = ChaseFall("May", solo=False)
        fall.open = True
        fall.pressed.add("May")
        fall.tick(10)
        self.assertEqual(fall.grappled, ["May"])


class Wiring(unittest.TestCase):
    def test_a_confirmed_task_marks_its_mechanism(self):
        confirm = body(source("ItoCoopTask.as"), "void Confirm(")
        self.assertEqual(confirm.count("ItoAssist::NoteFinished(Mechanism, Result);"), 2)
        self.assertIn("ItoAssist::NoteRestarted(State.Active.Mechanism);", body(source("ItoCoopTask.as"), "void Start("))
        switch = patched("Cake/LevelSpecific/Music/LevelMechanics/Backstage/BackstagePowerSwitch.as")
        self.assertIn('ItoAssist::NoteFinished(this, "both handles pulled");', body(switch, "void SwitchActivated()"))

    def test_the_report_names_the_puzzle_the_goal_and_the_block(self):
        report = source("ItoReport.as")
        for line in ('Field(Id, "station_held_by", ItoStation::HeldBy(Companion));', 'Field(Id, "companion_goal", CompanionGoal());'):
            self.assertIn(line, report)
        identify = body(source("ItoPuzzle.as"), "bool Identify(")
        order = [identify.index(p) for p in ("ItoCoopTask::PostedMechanism(", "ItoAttic::StepMechanism()", "ItoAssist::StationAnchor()", "Nearby(Human)")]
        self.assertEqual(order, sorted(order))

    def test_the_capability_runs_and_the_view_follows_the_companion(self):
        self.assertIn('AddCapability(n"ItoAtticPassageCapability");', patched("Vino/Characters/PlayerCharacter.as"))
        watch = body(source("ItoSoloViewCapability.as"), "bool WatchCompanion(")
        self.assertIn("!bInCutscene && ItoAttic::WatchesCompanion()", watch)
        self.assertIn('Request(ItoView::GameplayPriority(), "the companion\'s part ended");', watch)

    def test_only_the_original_abilities_and_interactions(self):
        for banned in ("TeleportActor", "SetActorLocation", "bTrussIsUp = ", "bPlatformIsUp = ", "KillPlayer(", "SetCapabilityAttribute"):
            self.assertNotIn(banned, PASSAGE)


@unittest.skipUnless((REAL_GAME / "Nuts/Content/Paks").exists(), "game not installed")
class RealLevels(unittest.TestCase):
    def check(self, level):
        package = f"Nuts/Content/Maps/Music/{level}.umap"
        header = attic.ue_assets.read_asset(sorted((REAL_GAME / "Nuts/Content/Paks").glob("*.pak")), package)
        catalog = attic.mechanism_catalog
        actors = {a.name: a.location for a in catalog.analyze(attic.ue_assets.Package(*header), package, catalog.script_broadcasts(REAL_GAME / "Nuts/Script")).actors.values()}
        for name, where in PLACED[level].items():
            self.assertIn(name, actors)
            for have, want in zip(actors[name], where or ()):
                if want is not None:
                    self.assertAlmostEqual(have, want, delta=1.5, msg=name)

    def test_tech_wall(self):
        self.check(WALL)

    def test_light_room(self):
        self.check(LIGHT)

    def test_ending(self):
        self.check(END)

    def test_every_actor_named_by_the_module_is_pinned(self):
        names = set(re.findall(r'"((?:BP_|OneShotInteraction|Checkpoint)\w+)"', PASSAGE))
        self.assertEqual(names - {n for rows in PLACED.values() for n in rows}, set())


if __name__ == "__main__":
    unittest.main()
