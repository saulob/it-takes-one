"""E8C4F2: the fight against Joy (log 083). The shipped boss, Garden and task functions run through as_subset on the arena measured from the
cooked level, against a model of the original mash, blobs, rail, soil and sickle. Runtime is tested manually."""
import unittest
from types import SimpleNamespace as NS

import as_subset as subset
from test_c8f5d2 import FMATH
from test_coop_garden import BOSS_SOIL, MASH, body, patched
from test_spaced_out_sidescroller import source

V, Text, Array = subset.Vector, subset.Text, subset.Array
JOY, GARDEN, TASK = source("ItoJoy.as"), source("ItoGarden.as"), source("ItoCoopTask.as")
STEPPER = TASK.index("class UItoCoopTaskCapability")
DT = 1 / 30
UP = V(0, 0, 1)
FLOOR, BENCH, BENCH_FROM = -45179.0, -43200.0, 32300.0
POUND, CHECKPOINT = V(-12333, 30942, -45046), V(-12162, 28695, FLOOR)
RAIL_START, RAIL_END, LANDING = V(-12410, 29483, FLOOR), V(-13014, 31845, -43449), V(-12758, 32855, BENCH)
RIGHT, BACK, HEAD = 0, 1, 2
ENUMS = {**subset.enums(JOY, source("ItoGardenAim.as"), GARDEN, TASK), "EBlobLocations::RightHand": RIGHT, "EBlobLocations::Back": BACK, "EBlobLocations::Head": HEAD, "EDrawDebugTrace::None": 0,
         "ETraceTypeQuery::Visibility": 0, "ESplineCoordinateSpace::World": 0, "EHazeActivationPointDistanceType::Selectable": 0, "EHazeActionState::Active": 1, "EHazeActionState::Inactive": 0,
         "EItoAssistPhase::Engaging": 1, "EItoAssistPhase::Holding": 2, "EItoAssistPhase::Preparing": 3, "EItoAssistPhase::Completing": 4}

JOY_FUNCTIONS = ["IsAlive", "IsFight", "IsInside", "Update", "StepOf", "WantsWater", "SoilWantsWater", "SoilIsReady", "CurrentBlob", "IsExposed", "WantedBlob", "ArenaFloor", "IsOnBench",
                 "NeedsClimb", "SolidUnder", "PoundPlace", "IsInFront", "IsInReach", "FindStand", "RailPoint", "RailTo", "TrackBlob", "Count", "NoteSwing", "NoteJoy", "Tally", "BlobName",
                 "StepName", "JoyRole", "Condition", "Describe"]
GARDEN_FUNCTIONS = ["TickActive", "TakeBlob", "WorkBlob", "ChangeStand", "ClimbToBlob", "ReachForBlob", "IsMidSwing", "StayInJoy", "EnterBossSoil", "LetGoFor", "Engage", "ClearJob", "StartJob",
                    "DropJob", "Lower", "IsWanted", "IsWaterWanted", "HasBladeWork", "IsCutJob", "PickForMay", "Work", "Cut", "NoteProgress", "JobFamily", "JobRole", "IsHeldBack"]
TASK_FUNCTIONS = ["Now", "IsFresh", "Post", "IsActive", "CanAct", "IsAtStation", "Confirm", "Fail", "Yield"]
STEP_FUNCTIONS = ["TickActive", "Start", "Step", "Approach", "Release", "Finish"]


class Thing(NS):
    kinds = ()

    def __eq__(self, other):
        return self is other

    def __hash__(self):
        return id(self)


def cast(kind, thing):
    return thing if thing is not None and kind in thing.kinds else None


def actor(kind, at, **fields):
    thing = Thing(kinds=(kind, "AActor"), ActorLocation=at, dead=False, Name=Text(kind), **fields)
    thing.IsActorBeingDestroyed = lambda: thing.dead
    thing.GetActorLocation = lambda: thing.ActorLocation
    return thing


class Character(Thing):
    kinds = ("AHazePlayerCharacter", "AHazeCharacter", "AActor")

    def __init__(self, world, name, at):
        super().__init__(ActorLocation=at, name=name, Tags=Array(), Name=Text(name), MovementWorldUp=UP, bIsControlledByCutscene=False)
        self.world, self.actions, self.grounded = world, {}, True
        self.move = NS(IsGrounded=lambda: self.grounded, DownHit=NS(Actor=None))

    OtherPlayer = property(lambda self: self.world.cody if self.IsMay() else self.world.may)

    def IsMay(self):
        return self.name == "May"

    def IsCody(self):
        return self.name == "Cody"

    def IsActorBeingDestroyed(self):
        return False

    def GetDistanceTo(self, other):
        return self.ActorLocation.Distance(other.ActorLocation)

    def GetActorLocation(self):
        return self.ActorLocation

    def SetCapabilityActionState(self, name, state):
        self.actions[str(name)] = state


class Fight:
    """One mash cycle of the original fight: Joy's numbers from JoyControlledByCodyCapability, the gates from the level's scrub events."""

    def __init__(self, phase, human, mash=True, drop=-44500.0):
        self.now, self.phase, self.human_name, self.drop = 100.0, phase, human, drop
        self.may, self.cody = Character(self, "May", V(-12100, 29000, FLOOR)), Character(self, "Cody", POUND if mash else V(-12600, 29200, FLOOR))
        self.logs, self.placed, self.grapples, self.pounds, self.swings, self.families, self.moved = [], [], 0, 0, 0, [], None
        self.dead, self.loading, self.cutscene, self.seat, self.vines, self.station = set(), False, False, "", 0, None
        self.swing_until, self.hit_at, self.asset, self.target, self.riding, self.flying, self.opened_at = -1, None, None, None, None, None, None
        self.rail_works, self.pound_works, self.goo, self.rate, self.mash, self.enemies, self.refused = True, True, False, 9.0, 0.0, [], None
        spots = {RIGHT: (V(-11824, 30777, -43751), V(0, -1, 0)), BACK: (V(-12365, 32300, -42700), V(0, 1, 0)), HEAD: (V(-12365, 30900, -43700), V(0, -1, 0))}
        self.blobs = [self.make_blob(index, *spots[index]) for index in (RIGHT, BACK, HEAD) if index + 1 >= phase]
        self.blob = self.blobs[0]
        self.joy = actor("AJoy", V(-12365, 31801, -45180), Phase=phase, bButtonMashActive=mash, IntButtonMash={1: 1, 2: 2, 3: 4}[phase] if mash else 0, fInterpFloat=0.0, fInterpFloatBlob=0.0)
        self.joy.kinds += ("AHazeCharacter",)
        self.joy.GetDistanceTo = lambda other: self.joy.ActorLocation.Distance(other.ActorLocation)
        water = Thing(kinds=("UWaterHoseImpactComponent",), bFullyWatered=False, usable=False, WorldLocation=V(-12368, 31772, -45273))
        self.soil = actor("ABossRoomSubmersibleSoil", V(-12368, 31772, -45273), bIsUsable=False, WaterHoseImpactComp=water, ExitLocation=NS(ActorLocation=V(-12354, 30919, -45040)),
                          GroundPoundWidgetLocation=NS(WorldLocation=V(-12333, 30942, -44973)), GroundPounded=lambda player: self.enter())
        water.Owner, water.PlayerCanValidate = self.soil, lambda player: water.usable
        spline = NS(GetSplineLength=lambda: 3382.9, GetLocationAtDistanceAlongSpline=lambda along, space=None: RAIL_START if along <= 0 else RAIL_END)
        self.rail = actor("AGrindspline", RAIL_START, Spline=spline, bGrindingAllowed=False)
        self.floor = actor("ABossGroundPaintable", V(-12300, 29500, FLOOR), Active=True, WaterImpactComp=Thing(kinds=("UWaterHoseImpactComponent",), WorldLocation=V(-12300, 29500, FLOOR)))
        if mash:
            self.cody.Tags.append("ControllingJoy")
        self.build()

    def make_blob(self, where, at, facing):
        part = Thing(kinds=("UJoyBlobSickleCuttableComponent", "USickleCuttableHealthComponent", "USickleCuttableComponent"), Health=110, MaxHealth=110, bInvulnerable=True, bOwnerForcesDeactivation=True,
                     bOwnerIsDead=False, WorldLocation=at, ForwardVector=facing, GetDistance=lambda kind: 1350.0 if where == HEAD else 1200.0)
        part.PlayerCanValidate = lambda player: True
        part.GetInvulnerableStatus = lambda player: part.bInvulnerable
        part.GetTransformFor = lambda player: NS(Location=part.WorldLocation)
        blob = actor("AJoyButtonMashBlob", at, SickleHealthComponent=part, BlobLocation=where, ThisPodsButtonMashPhase=where + 1)
        blob.kinds += ("AHazeCharacter",)
        part.Owner = blob
        return blob

    def add_enemy(self, at):
        part = Thing(kinds=("USickleCuttableHealthComponent", "USickleCuttableComponent"), Health=60, bInvulnerable=False, bOwnerIsDead=False, PlayerCanValidate=lambda player: True,
                     GetInvulnerableStatus=lambda player: False, GetTransformFor=lambda player: NS(Location=at), WorldLocation=at)
        enemy = actor("ASickleEnemy", at, SickleCuttableComp=part, bIsBeeingHitByVine=False, IsAlive=lambda: part.Health > 0, IsActorDisabled=lambda: False)
        part.Owner = enemy
        self.enemies.append(enemy)
        return enemy

    human = property(lambda self: self.may if self.human_name == "May" else self.cody)
    companion = property(lambda self: self.human.OtherPlayer)

    # ---- the fakes around the shipped functions

    def ground(self, at, top):
        if at.Y > BENCH_FROM and top >= BENCH:
            return BENCH
        return POUND.Z if at.Dist2D(POUND) < 300 else FLOOR

    def trace(self, start, end, *rest):
        hit, z = rest[4], self.ground(start, start.Z)
        hit.Actor, hit.bBlockingHit, hit.ImpactPoint, hit.ImpactNormal = None, z >= end.Z, V(start.X, start.Y, z), UP
        return hit.bBlockingHit

    def log(self, tag, line):
        self.logs.append(f"[{tag}] {line}")

    def available(self, player):
        return player.name not in self.dead and not self.cutscene

    def build(self):
        world = self
        self.joy_state = NS(Joy=self.joy, Soil=self.soil, Rail=None, Blobs=Array(self.blobs), ScanAt=0, SeenAt=-100.0, Step=0, Watched=None, WatchedHealth=0, Swings=0, Hits=0, Damage=0, Action=Text(),
                            Waiting=Text(), Logged=Text(), LoggedWaiting=Text())
        self.assist = NS(Mechanism=None, Family=Text(), Serial=0, Mode=0)

        def need():
            return subset.Struct(Mechanism=None, Family="", HumanGoal="", CompanionGoal="", Awaited="", Station=V(), StationUp=V(), Arrive=150.0, bPlace=True, Posted=-100.0, Priority=0,
                                 FirstFrame=-1, bDriven=False, bDelegated=False, Companion=None)
        self.task = NS(Need=need(), Active=need(), Lease=-1, bArrived=False, bConfirmed=False, Effect=Text(), ConfirmedAt=-100.0, Result=Text(), Failure=Text(), FailedAt=-100.0, LastFamily=Text())
        assist = NS(IsBusy=lambda: world.assist.Mechanism is not None, Owns=lambda m: m is not None and world.assist.Mechanism is m, CurrentMechanism=lambda: world.assist.Mechanism,
                    CurrentFamily=lambda: Text(world.assist.Family), OwnerPlayer=lambda: world.companion if world.assist.Mechanism is not None else None, IsUserTask=lambda: False, PendingAssist=lambda: 0,
                    Acquire=self.acquire, Release=lambda m, why, *_: self.release(m), SetPhase=lambda *_: None, NoteFinished=lambda *_: None, NoteRestarted=lambda *_: None, IsAssistTask=lambda: False, IsAssistWindowOpen=lambda: False, ForceClear=self.clear,
                    HasStation=lambda: world.station is not None, SeparatedPuzzle=lambda: None, LeavePosition=lambda why: setattr(world, "station", None), Describe=lambda: Text("task"))
        log = NS(Info=self.log, Limited=lambda key, every, tag, line: self.log(tag, line), Warning=self.log, Describe=lambda a: Text(a.Name if a is not None else "none"), PlayerName=lambda p: Text(p.name),
                 Location=lambda at: Text(f"({at.X:.0f}, {at.Y:.0f}, {at.Z:.0f})"))
        solo = NS(IsCompanion=lambda p: p is world.companion, ShouldAdapt=lambda *_: True, IsSessionActive=lambda: True, GetCompanion=lambda: world.companion, GetHuman=lambda: world.human)
        move = NS(MoveToward=lambda owner, purpose, to, *_: setattr(world, "moved", to), Release=lambda *_: setattr(world, "moved", None), Pound=lambda *_: self.pound())
        common = {"Cast": cast, "FMath": FMATH, "ItoLog": log, "ItoSolo": solo, "Game": NS(GetMay=lambda: world.may, GetCody=lambda: world.cody, IsInLoadingScreen=lambda: world.loading),
                  "Time": NS(GetRealTimeSeconds=lambda: world.now, GetGameTimeSeconds=lambda: world.now, GetFrameNumber=lambda: int(world.now / DT)),
                  "System": NS(IsValid=lambda a: a is not None and not getattr(a, "dead", False), LineTraceSingle=self.trace), "ItoAssist": assist, "ItoCompanionMove": move,
                  "ItoConfig": NS(IsOn=lambda *_: True, AutoCompanion=0), "FHitResult": lambda: NS(Actor=None), "Math": NS(ConstrainVectorToPlane=lambda v, up: v.ConstrainToPlane(up)),
                  "ItoGravity": NS(Epoch=lambda: 0), "UHazeMovementComponent": NS(Get=lambda p: p.move), "FItoCoopNeed": need, "UItoCoopTaskState": NS(Get=lambda: world.task),
                  "UItoAssistState": NS(Get=lambda: world.assist), "UItoJoyState": NS(Get=lambda: world.joy_state)}

        text = JOY.replace(", FVector& OutStand)", ")").replace(", FVector& OutFloor)", ")").replace("(Index % 5 + 1) / 2", "int((Index % 5 + 1) / 2)").replace("TArray<AActor> Ignore = Characters();", "TArray<AActor> Ignore;")
        found, joy = subset.load(text, JOY_FUNCTIONS, subset.Names("ItoJoy", ENUMS), {
            **common, "Scan": lambda state: None, "Characters": lambda: Array(), "OutFloor": V(), "OutStand": V(),
            "Gameplay": NS(GetAllActorsOfClass=lambda kind, into: into.append(world.rail)), "AGrindspline": NS(StaticClass=lambda: None)})
        solid, stand = joy["SolidUnder"], joy["FindStand"]

        def solid_under(top, depth, floor):
            ok = solid(top, depth)
            floor.__dict__.update(joy["OutFloor"].__dict__)
            return ok

        def find_stand(target, at, skip, _):
            ok = stand(target, at, skip)
            if ok:
                world.garden["May"][1]["Spot"] = joy["OutStand"]
            return ok
        joy["SolidUnder"] = solid_under
        self.rules = NS(**{**found, **subset.constants(JOY), "FindStand": find_stand, "IsRiding": lambda p: world.riding is not None})

        task, _ = subset.load(TASK[:STEPPER], TASK_FUNCTIONS, subset.Names("ItoCoopTask", ENUMS), {**common, "Ready": self.available, "ItoContext": NS(NoteCompleted=lambda *_: None)})
        self.shared = NS(**{**subset.constants(TASK[:STEPPER]), **task, "Ready": self.available})
        self.stepper, self.garden = {}, {}
        for player in (self.may, self.cody):
            self.stepper[player.name] = subset.load(TASK[STEPPER:], STEP_FUNCTIONS, subset.Names("none", ENUMS), {
                **common, "ItoCoopTask": self.shared, "Player": player, "IsPlayerDead": lambda p: p.name in world.dead, "AlignGravity": lambda state: True, "Place": self.place,
                "Reevaluate": lambda *_: None, "bPlaced": False, "BestDistance": -1.0, "BestAt": 0.0, "WalkStart": 0.0, "SeenEpoch": 0, "Rejected": Text(), "Rejections": 0, "GravityAsked": -1.0})
        self.sickle = NS(bCanActiveNextAttack=True, CurrentAttackAsset=None)
        for player in (self.may, self.cody):
            members = {"JobActor": None, "JobPart": None, "JobTool": 0, "Spot": V(), "bSpot": False, "Tries": 0, "JobAt": 0.0, "ProgressAt": 0.0, "Progress": 0.0, "HumanLeftAt": -1.0,
                       "bWhipping": False, "bDirect": False, "bAimDown": False, "bFireDown": False, "Pounds": 0, "StandPoint": V(), "StandTry": 0, "StandBest": -1.0, "StandBestAt": 0.0, "Grapples": 0,
                       "GrappleAt": -100.0, "NextScan": 1e9, "NextPick": 0.0, "NextPress": 0.0, "EntryAt": -100.0, "PoundAt": -100.0, "Engaged": Array(), "Sprayers": Array(), "RootBulbs": Array()}
            scope = {**common, **members, "Player": player, "ItoJoy": self.rules, "ItoCoopTask": self.shared, "CutActors": self.targets(), "BossBeds": Array([self.soil]),
                     "ItoRecall": NS(IsPending=lambda: False), "YieldsToJoin": lambda: False, "NoteClimb": lambda *_: None, "ScanTargets": lambda: None, "IsMounted": lambda: False,
                     "IsHolding": lambda: False, "DrivePlant": lambda *_: False, "WaitOnCrown": lambda *_: False, "RideMushroom": lambda *_: False, "CrossFountain": lambda *_: False,
                     "CoverBush": lambda *_: False, "PickForCody": self.pick_vine, "IsAside": lambda *_: False, "HumanLocation": lambda p: p.ActorLocation,
                     "SickleTarget": lambda a, *_: a.SickleHealthComponent if "AJoyButtonMashBlob" in a.kinds else a.SickleCuttableComp,
                     "ItoCoop": NS(IsAvailable=self.available, CompanionFor=lambda t, human, *_: None if t is world.refused else human.OtherPlayer, SeatOf=lambda p, _: Text(world.seat),
                                   EnterSeat=lambda p, bed, name: setattr(world, "seat", str(name))),
                     "ItoGardenAim": NS(Aim=lambda *_: None, Lower=lambda *_: None, Chest=lambda p: p.ActorLocation), "InView": lambda *_: True, "IsPaint": lambda *_: False, "IsWaterJob": lambda *_: False,
                     "ItoGardenForms": NS(GooFloor=lambda: world.floor, NearestGoo=lambda *_: world.goo), "UWaterHoseComponent": NS(Get=lambda p: True), "ItoSapWall": NS(IsWashing=lambda *_: False),
                     "UWaterHoseImpactContainerComponent": NS(Get=lambda p: NS(CollectedImpactComponents=Array())), "IsPaintJob": lambda *_: False, "USickleComponent": NS(Get=lambda p: world.sickle),
                     "GardenSickle": NS(SickleAttack="SickleAttack"), "ActionNames": NS(WeaponFire="fire", WeaponAim="aim"), "ForceGrappleToDistanceAlongGrindSpline": self.grapple,
                     "FindSpot": lambda *_: True, "BladeSpot": lambda *_: world.job().ActorLocation, "TryElsewhere": self.elsewhere, "JobAwaited": lambda: Text("done"), "JobPriority": lambda: 40,
                     "ReachesFromSeat": lambda *_: False, "KeepHold": lambda *_: None, "PutAside": lambda *_: None, "Water": lambda now: None, "ToolPoint": self.tool_point, "Vine": None}
            self.garden[player.name] = subset.load(GARDEN, GARDEN_FUNCTIONS, subset.Names("none", ENUMS), scope)

    def targets(self):
        return Array(self.enemies + self.blobs)

    def tool_point(self):
        return self.garden["May"][1]["JobPart"].WorldLocation

    def pick_vine(self, *_):
        self.vines += 1

    def elsewhere(self, *_):
        raise AssertionError("the generic fallback with its direct damage ran in the boss fight")

    def acquire(self, mechanism, family, *_):
        if self.assist.Mechanism is not None:
            return False
        self.assist.Mechanism, self.assist.Family = mechanism, Text(family)
        self.assist.Serial += 1
        self.families.append(str(family))
        return True

    def release(self, mechanism):
        if self.assist.Mechanism is mechanism:
            self.assist.Mechanism, self.assist.Family = None, Text()

    def clear(self, why, *_):
        self.log("Assist", f"cleared: {why}")
        self.release(self.assist.Mechanism)

    def place(self, state, why):
        at, space = state.Active.Station, self.stepper[self.companion.name][1]
        space["bPlaced"], space["BestDistance"] = True, -1.0
        self.companion.ActorLocation = V(at.X, at.Y, self.ground(at, at.Z + 300))
        self.placed.append(str(why))

    def grapple(self, player, rail, along):
        self.grapples += 1
        if self.rail_works:
            assert rail.bGrindingAllowed, "grappled a closed rail"
            self.riding = self.now

    def pound(self):
        self.pounds += 1
        if self.pound_works and self.cody.ActorLocation.Dist2D(POUND) < 250 and self.soil.bIsUsable:
            self.enter()

    def enter(self):
        self.soil.bIsUsable = False
        self.cody.Tags.append("ControllingJoy")

    # ---- the original side

    def originals(self):
        joy, blob, part = self.joy, self.blob, self.blob.SickleHealthComponent
        if joy.bButtonMashActive and not part.bOwnerIsDead:
            self.mash = min(1.0, max(0.0, self.mash + (self.rate / 37 - 0.075) * DT))
            if self.phase == 2 and joy.IntButtonMash == 2 and self.mash >= 0.8:
                joy.IntButtonMash, self.mash, self.opened_at = 3, 0.0, self.now
                part.bOwnerForcesDeactivation = False
            arm = 1.0 if joy.IntButtonMash == 3 else self.mash
            joy.fInterpFloat += (arm - joy.fInterpFloat) * min(1, 2 * DT)
            joy.fInterpFloatBlob += (self.mash * 1.45 - joy.fInterpFloatBlob) * min(1, 2 * DT)
            if self.phase != 2:
                part.bOwnerForcesDeactivation = joy.fInterpFloat < {1: 0.75, 3: 0.65}[self.phase]
                part.WorldLocation = V(blob.ActorLocation.X, blob.ActorLocation.Y, blob.ActorLocation.Z + (self.drop - blob.ActorLocation.Z) * joy.fInterpFloat)
            elif self.opened_at is not None and self.now - self.opened_at > 2:
                self.rail.bGrindingAllowed = True
            part.bInvulnerable = part.bOwnerForcesDeactivation or joy.fInterpFloatBlob < 0.35
        self.sickle_step()
        self.travel()

    def sickle_step(self):
        may, part = self.may, self.blob.SickleHealthComponent
        if may.actions.get("SickleAttack") and self.asset is None:
            may.actions["SickleAttack"] = 0
            self.asset, self.swing_until, self.hit_at = "air combo", self.now + 0.5, self.now + 0.3
            self.swings += 1
            self.target = self.garden["May"][1]["JobPart"]
            if self.target is part:
                assert part.WorldLocation.Distance(may.ActorLocation) < part.GetDistance(None) + 1, "a swing from outside the original range"
                away = may.ActorLocation - part.WorldLocation
                may.ActorLocation = part.WorldLocation + V(away.X, away.Y, 0).GetSafeNormal() * 200
                may.grounded = False
        if self.hit_at is not None and self.now >= self.hit_at:
            self.hit_at = None
            if self.target is not None and not self.target.bInvulnerable:
                self.target.Health = max(0, self.target.Health - 10)
                if self.target.Health == 0:
                    self.target.bOwnerIsDead = True
                    if self.target is part:
                        part.bOwnerForcesDeactivation, self.joy.bButtonMashActive = True, False
                        self.cody.Tags.clear()
        if self.asset and self.now >= self.swing_until:
            self.asset = None
        self.sickle.CurrentAttackAsset = self.asset

    def travel(self):
        me = self.companion
        if self.riding is not None:
            me.grounded, self.moved = False, None
            if self.now - self.riding > 2.3:
                self.riding, self.flying, me.ActorLocation = None, self.now, RAIL_END
        elif self.flying is not None:
            if self.now - self.flying > 0.7:
                self.flying, me.ActorLocation, me.grounded = None, LANDING, True
        elif self.asset is None:
            here, low = me.ActorLocation, self.ground(me.ActorLocation, me.ActorLocation.Z)
            if here.Z > low + 5:
                me.ActorLocation, me.grounded = V(here.X, here.Y, max(low, here.Z - 1800 * DT)), False
                return
            me.grounded = True
            if self.moved is not None and here.Dist2D(self.moved) > 20:
                way = self.moved - here
                step = here + V(way.X, way.Y, 0).GetSafeNormal() * min(700 * DT, here.Dist2D(self.moved))
                me.ActorLocation = V(step.X, step.Y, self.ground(step, here.Z + 50))

    def tick(self):
        self.now += DT
        self.originals()
        calls, space = self.garden[self.companion.name]
        space["CutActors"] = self.targets()
        calls["TickActive"](DT)
        self.stepper[self.companion.name][0]["TickActive"](DT)

    def run(self, seconds, until=lambda: False):
        for _ in range(int(seconds / DT)):
            self.tick()
            if until():
                return True
        return False

    def destroyed(self):
        return self.blob.SickleHealthComponent.bOwnerIsDead

    def health(self):
        return self.blob.SickleHealthComponent.Health

    def job(self):
        return self.garden["May"][1]["JobActor"]

    def tail(self):
        return "\n".join(self.logs[-14:]) + f"\nMay {vars(self.may.ActorLocation)} health {self.health()} swings {self.swings}"


class CompanionMayTests(unittest.TestCase):
    def assertDestroyed(self, fight, seconds=60):
        self.assertTrue(fight.run(seconds, fight.destroyed), fight.tail())

    def test_every_blob_is_destroyed_by_real_swings_only(self):
        for phase in (1, 2, 3):
            with self.subTest(phase=phase):
                fight = Fight(phase, "Cody")
                self.assertDestroyed(fight)
                fight.run(0.2)
                self.assertGreaterEqual(fight.swings, 11, "110 health, 10 per original hit, no cheat")
                self.assertTrue(any("destroyed: " in line and "hits confirmed 11, damage dealt 110" in line for line in fight.logs), fight.tail())

    def test_the_back_is_reached_on_the_original_rail_without_a_placement(self):
        fight = Fight(2, "Cody")
        self.assertDestroyed(fight)
        self.assertEqual((fight.grapples, fight.placed), (1, []))
        self.assertGreater(fight.may.ActorLocation.Z, BENCH - 5)

    def test_a_rail_that_never_takes_her_ends_in_the_shared_placement(self):
        fight = Fight(2, "Cody")
        fight.rail_works = False
        self.assertDestroyed(fight, 90)
        self.assertEqual(fight.grapples, 3)
        self.assertTrue(fight.placed)

    def test_goo_and_enemies_never_hold_her_back_and_the_goo_does_not_flicker(self):
        """Log 083: 97 starts and stops of the floor washing in one opening, with the lease kept for 61 s."""
        for phase in (1, 2, 3):
            with self.subTest(phase=phase):
                fight = Fight(phase, "Cody")
                fight.goo = True
                fight.add_enemy(V(-12500, 28900, FLOOR))
                self.assertDestroyed(fight)
                changes = [holder for holder, before in zip(fight.families, [None] + fight.families) if holder != before]
                self.assertLessEqual(changes.count("GardenAbilityWater"), 3, changes)

    def test_an_opening_interrupts_the_goo_at_once(self):
        fight = Fight(3, "Cody")
        fight.goo, fight.rate = True, 0.0
        fight.run(3)
        self.assertIs(fight.assist.Mechanism, fight.floor, fight.tail())
        fight.joy.fInterpFloat = fight.joy.fInterpFloatBlob = fight.mash = 0.9
        fight.rate = 9.0
        fight.run(0.2)
        self.assertIs(fight.job(), fight.blob)
        self.assertIs(fight.assist.Mechanism, fight.blob)

    def test_an_opening_takes_her_off_an_enemy_that_does_not_fall(self):
        fight = Fight(3, "Cody")
        enemy = fight.add_enemy(V(-12600, 29700, FLOOR))
        enemy.SickleCuttableComp.Health = 100000
        fight.rate = 0.0
        fight.run(4)
        self.assertIs(fight.job(), enemy, fight.tail())
        fight.rate = 9.0
        self.assertDestroyed(fight, 30)

    def test_goo_waits_while_an_enemy_cannot_be_taken_yet(self):
        fight = Fight(3, "Cody")
        fight.goo, fight.rate = True, 0.0
        fight.refused = fight.add_enemy(V(-12600, 29700, FLOOR))
        fight.run(10)
        self.assertEqual(fight.families, [], "no start and stop of the washing: the enemy would end it at once")

    def test_no_swing_before_the_level_activates_the_blob(self):
        fight = Fight(1, "Cody")
        fight.run(20, lambda: fight.mash >= 0.7)
        fight.rate = 37 * 0.075
        fight.run(12)
        self.assertEqual((fight.swings, fight.blob.SickleHealthComponent.bOwnerForcesDeactivation), (0, True))
        self.assertIn("waits for Cody's mash to open it", fight.rules.Describe())
        self.assertLess(fight.may.ActorLocation.Dist2D(fight.blob.ActorLocation), 800, "she is already in front of it")

    def test_an_arm_that_stays_high_is_waited_for_and_never_damaged_directly(self):
        fight = Fight(1, "Cody", drop=-43600.0)
        fight.run(20)
        self.assertEqual((fight.swings, fight.health()), (0, 110))
        self.assertIn("the blob within the original sickle range", fight.rules.Describe())

    def test_she_never_stands_behind_the_blob(self):
        fight = Fight(3, "Cody")
        fight.may.ActorLocation = V(-12365, 31600, FLOOR)
        self.assertFalse(fight.rules.IsInFront(fight.blob, fight.may.ActorLocation))
        self.assertDestroyed(fight)
        self.assertTrue(fight.rules.IsInFront(fight.blob, fight.may.ActorLocation))
        beside = V(-11600, 30940, FLOOR)
        self.assertTrue(fight.rules.IsInFront(fight.blob, beside))
        for skip in range(10):
            self.assertTrue(fight.rules.FindStand(fight.blob, beside, skip, None))
            self.assertTrue(fight.rules.IsInFront(fight.blob, fight.garden["May"][1]["Spot"]), skip)

    def test_a_human_who_stops_mashing_loses_the_window_and_gets_it_back(self):
        fight = Fight(1, "Cody")
        self.assertTrue(fight.run(60, lambda: fight.health() <= 80), fight.tail())
        fight.rate = 0.0
        fight.run(12)
        self.assertGreater(fight.health(), 0)
        self.assertFalse(fight.rules.IsExposed(fight.blob))
        fight.rate = 9.0
        self.assertDestroyed(fight)

    def test_death_respawn_and_cutscene(self):
        for phase in (1, 2, 3):
            with self.subTest(phase=phase):
                fight = Fight(phase, "Cody")
                self.assertTrue(fight.run(60, lambda: fight.health() <= 80), fight.tail())
                fight.dead.add("May")
                fight.run(3)
                self.assertIsNone(fight.job())
                fight.may.ActorLocation, fight.may.grounded = CHECKPOINT, True
                fight.dead.clear()
                fight.run(2)
                fight.cutscene = True
                fight.run(2)
                self.assertIsNone(fight.job())
                fight.cutscene = False
                self.assertDestroyed(fight, 90)

    def test_a_restart_begins_the_phase_again_with_a_new_joy(self):
        fight = Fight(2, "Cody")
        fight.run(12)
        swings = fight.joy_state.Swings
        again = Fight(2, "Cody")
        for name in ("Joy", "Soil", "Rail", "Blobs", "Watched"):
            setattr(again.joy_state, name, getattr(fight.joy_state, name))
        again.joy_state.Swings, again.joy_state.LoggedWaiting = swings, fight.joy_state.LoggedWaiting
        fight.joy.dead = True
        again.run(1)
        self.assertIsNone(again.job(), "nothing is wanted from the destroyed Joy")
        again.joy_state.Joy, again.joy_state.Soil, again.joy_state.Rail, again.joy_state.Blobs = again.joy, again.soil, None, Array(again.blobs)
        self.assertDestroyed(again)

    def test_a_switch_to_cody_in_the_middle_of_a_window(self):
        for phase in (1, 2, 3):
            with self.subTest(phase=phase):
                fight = Fight(phase, "May")
                fight.station = "kept by the switch"
                fight.run(10)
                self.assertEqual((fight.swings, fight.vines), (0, 0), "the companion Cody only mashes")
                self.assertIsNone(fight.station)
                fight.human_name = "Cody"
                self.assertDestroyed(fight)


class CompanionCodyTests(unittest.TestCase):
    def soil_ready(self):
        fight = Fight(1, "May", mash=False)
        fight.soil.bIsUsable = True
        return fight

    def test_he_pounds_in_at_the_place_of_the_original_prompt(self):
        fight = self.soil_ready()
        self.assertTrue(fight.run(12, lambda: "ControllingJoy" in fight.cody.Tags), fight.tail())
        self.assertEqual((fight.pounds, fight.placed), (1, []))
        self.assertLess(fight.cody.ActorLocation.Dist2D(POUND), 200)

    def test_the_prompt_is_on_the_floor_and_the_pivot_of_the_soil_is_not(self):
        fight = self.soil_ready()
        self.assertLess(fight.rules.PoundPlace(fight.soil).Distance(POUND), 1)
        self.assertLess(fight.soil.ActorLocation.Z, FLOOR, "the old station lay under the arena")

    def test_the_landing_call_comes_only_after_three_missed_pounds(self):
        fight = self.soil_ready()
        fight.pound_works = False
        self.assertTrue(fight.run(30, lambda: "ControllingJoy" in fight.cody.Tags), fight.tail())
        self.assertEqual(fight.pounds, 3)
        self.assertTrue(any("original landing call" in line for line in fight.logs))

    def test_nothing_else_is_picked_while_the_soil_waits_or_joy_is_controlled(self):
        fight = self.soil_ready()
        fight.run(12, lambda: "ControllingJoy" in fight.cody.Tags)
        self.assertEqual(fight.vines, 0)
        fight.run(5)
        self.assertEqual((fight.vines, fight.seat), (0, "boss soil"))

    def test_the_companion_mash_follows_a_switch_and_the_seat_is_always_left(self):
        mash = patched(MASH)
        self.assertIn('bItoPinnedMash = ItoSolo::IsCompanion(MyPlayer) && ItoSolo::ShouldAdapt(Joy, "GardenJoyMash");', mash)
        self.assertLess(mash.rindex("bItoPinnedMash = "), mash.index("if (bItoPinnedMash)"))
        leave = body(patched(BOSS_SOIL), "void LeaveBossSoil(")
        self.assertIn("\n\t\tItoCoop::LeaveSeat(PlayerInSoil, this);", leave)
        self.assertNotIn("IsCompanion", leave)


class RulesTests(unittest.TestCase):
    def test_steps_roles_and_the_report_line(self):
        fight = Fight(1, "Cody", mash=False)
        seen = []
        for change, expected in ((lambda: None, "combat"), (lambda: setattr(fight.soil.WaterHoseImpactComp, "usable", True), "soil dry"), (lambda: setattr(fight.soil, "bIsUsable", True), "soil ready"),
                                 (fight.enter, "Cody takes control"), (lambda: setattr(fight.joy, "bButtonMashActive", True), "Cody forces the blob out")):
            change()
            fight.rules.Update(fight.may)
            line = fight.rules.Describe()
            self.assertIn(f"phase 1 of 3, {expected}; May (companion) ", line)
            for field in ("; Cody (human) ", "target right hand blob not activated, health 110 of 110", "swings requested by the companion 0, hits confirmed 0, damage dealt 0", "; advances with "):
                self.assertIn(field, line)
            seen.append(line)
        self.assertEqual(len(set(seen)), 5)
        before = len(fight.logs)
        for _ in range(50):
            fight.rules.Update(fight.may)
        self.assertEqual(len(fight.logs), before, "only a change is logged")

    def test_the_whole_fight_logs_changes_only(self):
        fight = Fight(2, "Cody")
        fight.run(60, fight.destroyed)
        self.assertLess(len([line for line in fight.logs if line.startswith("[Joy]")]), 25)

    def test_the_fight_owns_no_damage_phase_or_cheat(self):
        texts = [JOY.replace("WatchedHealth =", "")] + [body(GARDEN, name) for name in ("void TakeBlob(", "void WorkBlob(", "void ClimbToBlob(", "bool ReachForBlob(", "void ChangeStand(",
                                                                                       "bool EnterBossSoil(", "bool StayInJoy(")]
        for forbidden in ("ApplyDamage", "ActivateBlob", "Explode", "DestroyBlob", "Phase = ", "Health = ", "bInvulnerable =", "EnableGrinding", "InfiniteHealth", "DamageMultiplier"):
            for text in texts:
                self.assertNotIn(forbidden, text.replace("const int Health = ", ""))

    def test_no_station_is_kept_in_the_fight_and_the_report_has_its_line(self):
        self.assertIn("ItoJoy::IsFight()", body(source("ItoStation.as"), "FString PuzzleStep("))
        self.assertIn('Field(Id, "joy_boss", ItoJoy::Describe());', source("ItoReport.as"))


if __name__ == "__main__":
    unittest.main()
