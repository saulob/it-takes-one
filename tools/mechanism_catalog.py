#!/usr/bin/env python3
"""Catalog of cooperative mechanisms derived from the cooked level scripts: hose stages with their landing targets,
ground-pound button pairs, what pounding a button does to other actors, and the placed hammer and nail mechanisms. Rendered as an AngelScript module and cached by the paks' fingerprint.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import struct
import sys
import zlib
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ue_assets  # noqa: E402
import ue_kismet as kismet  # noqa: E402
from install_profile import SCRIPT_DIR  # noqa: E402

GENERATOR_VERSION = 10
PAK_DIR = "Nuts/Content/Paks"
MODULE = "ItTakesOne/ItoMechanismCatalog.as"

PRESENTATION = re.compile(r"Foghorn|Bark|VOBank|Camera|PointOfInterest|PivotOffset|Tutorial|ForceFeedback|PostEvent|Music|"
                          r"Print|SaveAtProgressPoint|IdealDistance|Subtitle|Effect|Widget|Sound|Audio")
QUERY = re.compile(r"^(Get|Is|K2_Get|Array_|Not_|Boolean|Equal|NotEqual|Less|Greater|Make|Break|Conv_|Select|Has|Can|Find|Contains)")
HOSE_PROPERTIES = ("FrontAttachmentPoint", "BackAttachmentPoint", "FrontEntrance", "BackEntrance", "MainSplineComponent")
WORLD_GRAVITY = 980.0
PLAYER_GRAVITY_MULTIPLIER = 6.1
# The live gravity also depends on settings applied at runtime; the band only drops targets no launch could reach.
GRAVITY_SPREAD = (0.5, 1.1)
LAUNCH_OFFSET = 300.0
PITCH_RANGE = (-15.0, 75.0)
YAW_LIMIT = 75.0
MIN_RISE = -200.0

# Script class of a placed actor -> (cooperative dependency, solo adaptation); an adaptation starting with "none" has no adapter.
COOP_CLASSES = {
 # Shared families
 "DoubleInteractionActor": ("both players interact at once", "DoubleInteraction: the companion takes the other side"),
 "BothPlayerTrigger": ("both players inside the volume", "BothPlayerTrigger: the human inside counts for both"),
 "PressurePlate": ("a plate held while the other player acts", "PressurePlateLatch: a power-core or pipe plate stays pressed after the human steps off; PairedPressurePlate: the companion holds the paired plate (Dungeon crusher door)"),
 "GroundPoundButton": ("buttons pounded together or by the other player", "GroundPoundButton: catalog partner pressed for the companion"),
 # Shed
 "ShedPowerSwitchActor": ("generator lever held from both sides", "DoubleInteraction"),
 "PushableDoubleBox": ("two pushers", "PushableDoubleBox: one pusher is enough"),
 "VacuumWallSlideFanValve": ("one holds the valve while the other slides", "WallSlideFanValve: fan in its own rotating mode"),
 "VacuumBoss": ("both eyes sucked; one feeds bombs, one aims", "VacuumBoss + HoseAssist"),
 "VacuumHoseActor": ("one aims the hose for the rider", "HoseAssist (catalog stages)"),
 "PistonLauncher": ("one pounds, one rides", "PistonLift + PistonHold"),
 "VacuumChandelier": ("one blows on the vanes", "HoseAssist WeatherVane + ChandelierSpeed"),
 "VerticalVacuum": ("levers flip fans to suck", "VerticalVacuumRow: aligned fans keep blowing"),
 "VacuumGeneratorFrayedCables": ("players hold the connections", "FrayedCableBridge: unheld connections conduct"),
 "PushablePiston": ("one pushes, one rides", "PistonHold: D-pad drives the companion"),
 "TiltingPlankActor": ("tilt follows the summed weight on it", "TiltingPlank: only the human's weight counts"),
 "EndGatePlank": ("double ground pound", "EndGatePlank: the human's pound sets both timers; the companion is never spline-locked"),
 "DrillActor": ("both leave the drill with their own jump", "Drill: the companion jumps off after the human"),
 "HammerNailPullOutInteraction": ("May pulls a nail out for Cody", "NailPullOut: companion May pulls it"),
 "AntiRustSprayCan": ("only Cody's nail damages it", "ToolboxBoss: companion Cody throws the nail"),
 # Tree
 "DoubleHangActor": ("both hang on the handles", "DoubleInteraction JumpTo"),
 "TreeBeetleRidingBeetle": ("Cody drives, May shoots", "BeetleDrive + SapMatch seats"),
 "FlyingAnimalRide": ("both stand on the fish", "CatfishRide: companion seated beside the human"),
 # Rose's Room
 "SpaceBalanceScales": ("Large Cody weighs one plate while the other player rides", "BalanceScales: companion counted as the Large Cody counterweight and sent to the other plate"),
 "SpaceSideScrollerPlatform": ("both levers; returns only when both died", "SpaceSideScrollerPlatform: companion seated, human death returns it"),
 "SpaceGroundPoundFlipBoard": ("both platforms pounded within 1.5 s", "SpaceFlipBoard: the human's pound counts for both"),
 "TwoSidedGroundPoundPlatform": ("May pushes a lowered platform up from below, Cody pounds a raised one down", "TwoSidedGroundPound: the human's pound also moves the partner's platforms and the cage after May's push"),
 "PlasmaBall": ("Cody rolls the ball to the wall so May can reach the door button", "PlasmaBall: the door button is pressed for May once the human Cody's ball reaches the wall; under the human May the ball rolls away from her lean so its turning top re-centres her"),
 "PushableSpaceBlock": ("May pushes the cube up the wall while a small Cody rides it", "PushableSpaceBlock: the cube rises for May under the human Cody and returns once he is clear"),
 "SpaceGenerator": ("small Cody holds the battery while the lever is pulled", "SpaceGenerator: battery kept connected"),
 "TractorBeamTerminal": ("one operates the beam, the other is carried", "TractorBeam: terminal handed to the companion"),
 "SpaceLaunchBoard": ("the partner's large pound launches the waiting player", "SpaceLaunchBoard: own impact path"),
 "SizeBasedValve": ("Large Cody winds the valve that loads May's spring board", "SizeBasedValve: companion Cody goes to the valve, which winds for the human May; companion May takes the inverted board's gravity and stands on it for a human Cody"),
 "SpaceSpringBoard": ("Large Cody winds the valve that launches May", "SizeBasedValve: valve winds itself for the human May"),
 "SwapPillow": ("each player flips a pillow by standing on it", "SwapPillow: the human's last pillow stays flipped"),
 "SpacePinball": ("Cody ball, May spring", "Pinball: companion takes the free role"),
 "SpacePortal": ("per-player station visibility", "SpacePortal: companion enters with the human"),
 "MoonBaboonBoss": ("large Cody lifts, May rips the gun; small Cody runs the UFO interior", "MoonBaboonLaserGun / MoonBaboonLift / MoonBaboonEnterUFO: the companion's part goes through the original handlers, gated by the boss and spinner states"),
 "CastleFirePlatform": ("Cody's ice freezes the fireballs into platforms", "CastleFirePlatform: companion Cody freezes the fireballs around the human May"),
 "CastleAbilityTutorialVolume": ("Cody's blink or May's dash reaches the plate that opens the way", "CastleAbilityCrossing: the plate across is pressed for the companion"),
 "CastleDrawbridge": ("Cody holds the plate while May crosses", "CastleDrawbridge: the plate stays down once pressed, so the bridge stays lowered for both"),
 "GroundPoundSpaceDrawer": ("May pounds the drawer backs so they step out for Cody", "SpaceDrawerStep: companion May pounds the drawers beside the human Cody"),
 "DanglingPlanet": ("large Cody punches the planet May rides", "DanglingPlanetRide: the large punch swings the planet for the human May"),
 "WeightBasedGroundPoundButton": ("only a large Cody's pound pushes it fully", "WeightBasedGroundPoundButton: the human May's pound counts as large"),
 "SpaceWeightBasedPlatform": ("large Cody's weight sinks the platform that launches May", "SpaceWeightBasedPlatform: the large weight is loaded and released for the human May"),
 "MoonBaboonArcadeScreen": ("May flies, Cody fires", "MoonBaboonArcade"),
 "TVHackingRemote": ("both remotes held", "TVHacking: companion takes the other remote"),
 "NumberPlatform": ("one stands on the number while the other uses the cubes", "NumberPlatform: what the number raises stays raised for the attempt"),
 "FlippingPlatformsManager": ("pounding one colored button reverses the boards of the other two", "FlippingPlatforms: one pound lays every board flat, none reverses"),
 "HopscotchGrindCheckActor": ("one grinds while the other stands on the tiles that lift the squares", "GrindSection: the squares ahead on the rail lift as the human grinds"),
 "KaleidoscopeTopInteraction": ("both seated and pushing", "Kaleidoscope: companion seated, the human's push counts"),
 "RopewayActor": ("both hangers", "Ropeway: companion takes its hanger"),
 "MouseRide": ("both seated", "MouseRide: companion seated"),
 "HangingElevator": ("both hang", "HangingElevator: companion hung on the other side"),
 "HomeworkChallengeMath": ("both boxes add up to the answer", "HomeworkMath: companion completes the sum"),
 "HomeworkDeskLid": ("both in the volume", "HomeworkDeskLid: the human counts for both"),
 "TeleportDeskVolume": ("both in the volume", "TeleportDesk: companion moved with the human"),
 "HopscotchDungeonSwivelDoor": ("both on the door", "SwivelDoor: companion placed"),
 "StickControlledLever": ("one holds a lever while the other crosses", "StickControlledLever: lever kept after the human lets go"),
 "HopscotchElevator": ("both handles spun and mashed", "HopscotchElevator: companion on the free handle"),
 "CastleCourtyardCraneActor": ("two seats", "CourtyardCrane: a lone seated human also works the empty seat's axis; WreckingBall: a lone rider counts as two"),
 "Cutie": ("both grab, mash and drag", "CutieFinale: companion joins each grab"),
 "RailPumpCart": ("both seated, both pump", "RailPumpCart: companion seated, the human's mash counts"),
 "HeadButtingDino": ("one rider per dino", "DinoMounts"),
 "DinoCrane": ("the crane lifts platforms for the slam dino", "DinoMounts"),
 "WheelBoatActor": ("two wheels, two cannons", "WheelBoatSingleInput"),
 "SlingShotActor": ("both handles pulled", "SlingShot: companion takes the free handle"),
 "TrapezeActor": ("thrower and catcher", "TrapezeRelay: companion takes the catching trapeze, swings in phase, catches and throws to the dispenser"),
 "CannonToShootMarbleActor": ("only the other player can fire", "CircusCannon: companion stands at the fuse and fires when the human presses"),
 "SlackLineWheel": ("rider drives, the other balances", "BalanceBoard: companion balances"),
 "HamsterWheelActor": ("one turns a wheel, the other restarts the marble and turns the other wheel", "HamsterWheel: companion takes the other wheel, pounds the restart button and turns its wheel"),
 "PushableAndPullableDoubleMarbleRamp": ("one positions the ramp while the other pounds the marble button", "DoubleMarbleRamp: companion takes the other handle, the human's push drives both"),
 # Cuckoo Clock
 "ClockworkLauncherBase": ("Cody pulls back the launcher for May", "ClockworkTimeHold"),
 "WellCrane": ("Cody raises the crane while May carries the bucket", "ClockworkBucket"),
 "PushableClockBox": ("push is May-only", "ClockworkPushBox: enabled for Cody"),
 "ClockworkRetractingLever": ("one pulls, the other passes", "ClockworkRetractingLever: slower retraction"),
 "TeleportableThreeShotInteraction": ("both levers held while May teleports through the timing door", "ClockworkThreeShotLever: companion pulls the other lever; May's teleport and button press stay the player's"),
 "ClockTownDrawBridge": ("both bridges down while the lock is reversed", "ClockworkDrawBridge"),
 "ClockworkBullBoss": ("May baits, Cody stops the pillar", "ClockworkBullBoss"),
 "ClockworkLastBossOverlapActor": ("both players trigger", "ClockworkLastBossOverlap: the human counts for both"),
 "ClockworkLastBossJumpToGrindInteraction": ("both jump", "ClockworkJumpToGrind: companion jumps after the human"),
 # Snow Globe
 "TownDoorLock": ("both wheels aligned at once", "TownDoorLock: pins latch once aligned"),
 "MagneticPlatformCraneActor": ("one turns the crane, the other rides", "TownCrane: companion May turns it, companion Cody climbs; MagnetHold after a switch"),
 "MagneticWheelActor": ("one holds the wheel, the other rides", "BigWheel: companion May turns it for the rider, companion Cody rides; MagnetHold after a switch"),
 "PackageDeliveryInteraction": ("one holds the weight, the other delivers", "CounterWeightHold"),
  "Boatsled": ("each rides its own sled; start and finish wait for both", "Bobsled: companion boards the other sled"),
 "MagneticWrenchActor": ("both ends influenced", "MagneticWrench: companion takes the other end; alone, one end counts for both"),
 "LighthouseSwitch": ("simultaneous interact", "DoubleInteraction"),
 "SkiLift": ("both hold interact in the same window", "SkiLiftBar: companion holds its own side; without it the human's hold counts for both"),
 "MovingIce": ("second player on the ice starts it", "MovingIce: companion walks aboard; without it the human counts for both"),
 # Garden
 "WateringPlantActor": ("only May waters", "GardenWater / GardenVine / GardenLogFlower"),
 "BouncyPlant": ("Cody releases the charge as May lands", "GardenAbilityBounce: the companion enters, charges and lets go"),
 "DandelionLaunchPad": ("May waters the pad flower", "GardenLaunchPad: a human Cody counts for the watering"),
 "GardenBulbDoubleInteract": ("Cody holds the hatch, May cuts", "GardenVine + GardenSickle"),
 "GiantBulb": ("hold and cut", "GardenVine + GardenSickle"),
 "BossRoomSubmersibleSoil": ("May waters, Cody pounds in", "GardenWater + GardenAbilityJoy"),
 "BossDestroyableBeamPlant": ("three tomato dashes", "GardenAbilityTomato: the companion dashes; on foot sickle hits count"),
 "MoleTunnelDoubleGroundpound": ("two pounds", "DoubleGroundPound"),
 "SubmersibleSoilPlantSprayer": ("May washes, Cody plants", "GardenPaint + GardenAbilitySeeds"),
 "SubmersibleSoilTomato": ("Cody dashes, May washes the goo", "GardenAbilityTomato + GardenWater"),
 "WhippableSapWheelActor": ("Cody holds it open, May passes", "GardenVine"),
 "FrogPondMainFountainWhippable": ("May raises the plates, Cody rides up", "GardenAbilityCrown + GardenWater"),
 "SnailRaceHandlerActor": ("one snail each", "SnailRace: the companion rides the other snail"),
 "GardenSwingsActor": ("one swing each", "GardenSwings: the companion swings and jumps"),
 # Attic
 "BackstagePowerSwitch": ("both handles held at once", "PowerSwitch: companion on the free handle"),
 "MurderMicrophone": ("May hypnotises, Cody hits the core", "MurderMicrophone"),
 "MassiveSpeakerVolumeControl": ("Cody holds the volume up while May sings into the microphone", "MassiveSpeakerVolume: companion holds the volume or sings past 90 %"),
 "StudioALaser": ("Cody's cymbal shield covers May from the beam", "CymbalShieldCover: a fixed beam spares the human May"),
 "LoudSpeaker": ("May passes behind Cody's shield", "ShieldCover"),
 "SpeakerPush": ("May passes behind Cody's shield", "ShieldCover"),
 "LightRoomSpotlight": ("May steers the lights onto the walker's panels", "LightRoom: the companion lights the panels near a human walker, or walks where the human leads the lights"),
 "LaunchingCassettePlayer": ("one player on each hatch", "Cassette: the human holds both hatches"),
 "BassDropOMeter": ("meter tuned for two players", "ItoNightclub: the companion works its own station and dance platform; BassDropMeter counts twice only while it cannot"),
 "NightclubDiscoBall": ("double ground pound", "DoubleGroundPound: the companion pounds beside the human"),

 "SnowCannonActor": ("one fires the cannon at the wall pads while the other climbs", "SnowCannonClimb: companion fires the route or climbs it; without it pads stay, fire, then switch with View and climb"),
 "SnowGlobeForestSawTree": ("each player pulls the saw toward its own side in turn", "TimberSaw: the companion draws the other side in turns with the human; without it the human's release draws the saw back"),
 "MagneticPlayerAttractionBreakableObstacle": ("both perched on the wall from each side", "MagnetIceWall: companion launches from its own side; without it a visible wall in reach takes the human's launch and the perch counts both ready"),
 "JumpingFrog": ("one frog per player", "FrogRide: the partner mounts and rides the way itself; ItoFishPads: it takes the other row of plates"),
 "FrogPondScaleActor": ("weights per frog", "FrogScale: raise the side of the human, then the side of the companion"),
 "WallWalkingAnimal": ("one spider per player", "SpiderRide: the partner walks and launches its own spider; ItoSapWall: one washes, the other crosses"),
 "MusicTechKnobs": ("Cody turns the knobs while May walks", "TechKnobs: platform alignment and equalizer"),
 "MusicTechWallLeaningTruss": ("May tilts the beam while Cody crosses on its pipes", "ChimeBridge: the companion tilts the beam or crosses on the pipes"),
 "SpinningLogActor": ("escape before sinking", "GardenVine + GardenWater: the companion holds or waters the escape flower"),
 "SubmersibleSoilBeanstalk": ("Cody grows leaves for May", "GardenAbilityBean"),
 "SubmersibleSoilDandelion": ("Cody flies while May waters", "GardenAbilityFlight"),
 "SubmersibleSoilTurretPlant": ("Cody controls the cactus", "GardenAbilityTurret"),
 "SubmersibleSoilSneakyBush": ("Cody covers May", "GardenAbilityBush"),
}


@dataclass(frozen=True)
class Effect:
    target: str
    op: str
    member: str
    value: object = None


@dataclass
class Event:
    actor: str
    delegate: str
    function: str
    effects: list[Effect] = field(default_factory=list)
    via: list[str] = field(default_factory=list)


@dataclass
class Placed:
    name: str
    cls: str
    location: tuple[float, float, float]
    forward: tuple[float, float, float]
    values: dict


@dataclass
class Level:
    package: str
    actors: dict[str, Placed] = field(default_factory=dict)
    events: list[Event] = field(default_factory=list)


# ---------------------------------------------------------------- geometry

def _axes(rotation):
    pitch, yaw, roll = (math.radians(a) for a in rotation)
    sp, cp, sy, cy, sr, cr = math.sin(pitch), math.cos(pitch), math.sin(yaw), math.cos(yaw), math.sin(roll), math.cos(roll)
    return [(cp * cy, cp * sy, sp), (sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, -sr * cp),
            (-(cr * sp * cy + sr * sy), cy * sr - cr * sp * sy, cr * cp)]


class Transforms:
    """World transforms of scene components from their relative transforms and attach parents (level space)."""

    def __init__(self, package):
        self.package = package
        self.index = {package.path(i): i for i in range(1, len(package.exports) + 1)}
        self.cache: dict[str, tuple] = {}

    def of(self, path: str):
        if path in self.cache:
            return self.cache[path]
        values = self.package.values(self.index[path]) if path in self.index else {}
        location = values.get("RelativeLocation", (0.0, 0.0, 0.0))
        axes = _axes(values.get("RelativeRotation", (0.0, 0.0, 0.0)))
        scale = values.get("RelativeScale3D", (1.0, 1.0, 1.0))
        parent = values.get("AttachParent")
        result = (axes, scale, location)
        if isinstance(parent, str) and parent in self.index and parent != path:
            p_axes, p_scale, p_location = self.of(parent)
            world = tuple(p_location[k] + sum(location[j] * p_scale[j] * p_axes[j][k] for j in range(3)) for k in range(3))
            rotated = [tuple(sum(axes[i][j] * p_axes[j][k] for j in range(3)) for k in range(3)) for i in range(3)]
            result = (rotated, tuple(a * b for a, b in zip(p_scale, scale)), world)
        self.cache[path] = result
        return result


# ---------------------------------------------------------------- level script

def _ref_name(node, refs: dict[str, str]) -> str:
    """The level actor an expression designates: a level-script reference variable, possibly through member contexts."""
    if node.op == 0x01 and node.name in refs:
        return refs[node.name]
    if node.op in (0x19, 0x1A) and node.children:
        return _ref_name(node.children[0], refs)
    if node.op == 0x20 and isinstance(node.value, str) and ".PersistentLevel." in node.value:
        return node.value.rsplit(".", 1)[-1]
    return ""


def _member_path(node) -> str:
    if node.op in (0x19, 0x1A):
        inner = _member_path(node.children[0])
        own = node.children[1].name if node.children[1].op in (0x01, 0x00) else ""
        return ".".join(part for part in (inner, own) if part)
    return ""


def _literal(node):
    if node.op in (0x1D, 0x1E, 0x24, 0x2C, 0x21, 0x1F):
        return node.value
    return {0x27: True, 0x28: False, 0x25: 0, 0x26: 1}.get(node.op)


CALLS = (0x1B, 0x1C, 0x45, 0x46, 0x68)


def _call_name(node) -> str:
    return node.name.rsplit(".", 1)[-1]


def statement_effects(statement, refs: dict[str, str]) -> tuple[list[Effect], list[str]]:
    """Effects on level actors, and the local functions called, found in one statement."""
    effects: list[Effect] = []
    local_calls: list[str] = []
    for node in kismet.walk(statement):
        if node.op in (0x19, 0x1A):
            context, inner = node.children
            target = _ref_name(context, refs)
            if not target:
                continue
            prefix = _member_path(context)
            if inner.op in CALLS:
                literals = tuple(v for v in (_literal(arg) for arg in inner.children) if v is not None)
                name = _call_name(inner)
                effects.append(Effect(target, "call", f"{prefix}.{name}" if prefix else name, literals[0] if len(literals) == 1 else (literals or None)))
        elif node.op in (0x0F, 0x14, 0x5F, 0x60):
            variable, value = node.children
            if variable.op in (0x19, 0x1A) and variable.children[1].op in (0x01, 0x00):
                target = _ref_name(variable.children[0], refs)
                if target:
                    prefix = _member_path(variable.children[0])
                    member = variable.children[1].name
                    effects.append(Effect(target, "set", f"{prefix}.{member}" if prefix else member, _literal(value)))
        elif node.op in CALLS:
            name = _call_name(node)
            if node.op == 0x46 or (node.op == 0x1C and "_C." in node.name and not name.startswith("ExecuteUbergraph")):
                local_calls.append(name)
            for arg in node.children:
                target = _ref_name(arg, refs) if arg.op in (0x01, 0x19, 0x1A) else ""
                if target:
                    effects.append(Effect(target, "argument", name))
    return effects, local_calls


class LevelScript:
    def __init__(self, package, level_name: str):
        self.package = package
        self.functions: dict[str, int] = {}
        script_class = f"{level_name}_C"
        for i, export in enumerate(package.exports, 1):
            if package.object_name(export["class"]) == "Function" and package.object_name(export["outer"]) == script_class:
                self.functions[export["name"]] = i
        self.instance = ""
        self.refs: dict[str, str] = {}
        # Level actor references are serialized on the class default object, not on the placed instance.
        for i in package.exports_of_class(script_class):
            export = package.exports[i - 1]
            if package.object_name(export["outer"]) == "PersistentLevel":
                self.instance = package.path(i)
            elif export["name"] != f"Default__{script_class}":
                continue
            for key, value in package.values(i).items():
                if key.endswith("_RefProperty") and isinstance(value, str) and value != "None":
                    self.refs[key] = value.rsplit(".", 1)[-1]
        self.ubergraph = next((name for name in self.functions if name.startswith("ExecuteUbergraph")), "")
        self._statements: dict[str, list] = {}
        self._effects: dict[str, list[Effect]] = {}

    def statements(self, function: str) -> list:
        if function not in self._statements:
            self._statements[function] = kismet.function_statements(self.package, self.functions[function])
        return self._statements[function]

    def effects(self, function: str, seen: set[str] | None = None) -> list[Effect]:
        if function in self._effects:
            return self._effects[function]
        seen = set() if seen is None else seen
        if function in seen or function not in self.functions:
            return []
        seen.add(function)
        body = self.statements(function)
        entry = kismet.ubergraph_entry(body)
        if entry is not None and self.ubergraph:
            body = kismet.reachable(self.statements(self.ubergraph), entry[1])
        found: list[Effect] = []
        for statement in body:
            effects, local_calls = statement_effects(statement, self.refs)
            found += effects
            for name in local_calls:
                if name != function:
                    found += self.effects(name, seen)
        unique = list(dict.fromkeys(found))
        self._effects[function] = unique
        return unique


# ---------------------------------------------------------------- scripts: which method of an actor answers with which broadcast

def script_broadcasts(script_root: Path | None) -> dict[str, set[str]]:
    """Method name -> delegates broadcast by a script class that declares that method."""
    answers: dict[str, set[str]] = {}
    if script_root is None or not script_root.is_dir():
        return answers
    for path in script_root.rglob("*.as"):
        if "ItTakesOne" in path.parts:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        broadcasts = set(re.findall(r"\b(\w+)\.Broadcast\s*\(", text))
        if not broadcasts:
            continue
        for method in re.findall(r"^\s*(?:void|bool|float|int)\s+(\w+)\s*\(", text, re.M):
            answers.setdefault(method, set()).update(broadcasts)
    return answers


# ---------------------------------------------------------------- level analysis

def analyze(package, package_path: str, answers: dict[str, set[str]]) -> Level | None:
    level_name = package_path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    script = LevelScript(package, level_name)
    if not script.instance:
        return None
    level = Level(package_path.replace("Nuts/Content/", "/Game/").rsplit(".", 1)[0])
    transforms = Transforms(package)
    bound: dict[str, list[tuple[str, str]]] = {}
    for i, export in enumerate(package.exports, 1):
        if package.object_name(export["outer"]) != "PersistentLevel":
            continue
        values = package.values(i)
        root = values.get("RootComponent")
        if not isinstance(root, str) or root not in transforms.index:
            continue
        axes, _scale, location = transforms.of(root)
        name = export["name"]
        level.actors[name] = Placed(name, package.object_name(export["class"]), location, axes[0], values)
        for key, value in values.items():
            if isinstance(value, list) and value and isinstance(value[0], tuple):
                for target, function in value:
                    if target == script.instance and function in script.functions:
                        bound.setdefault(name, []).append((key, function))
    direct = {(actor, delegate): script.effects(function) for actor, pairs in bound.items() for delegate, function in pairs}
    for actor, pairs in bound.items():
        for delegate, function in pairs:
            effects, via = chain(actor, delegate, direct, bound, answers)
            level.events.append(Event(actor, delegate, function, effects, via))
    return level


def chain(actor: str, delegate: str, direct, bound, answers) -> tuple[list[Effect], list[str]]:
    """Effects of an event, continued through the events of actors it calls into (the call's class broadcasts them)."""
    effects: list[Effect] = []
    via: list[str] = []
    pending = [(actor, delegate)]
    seen = set()
    while pending:
        key = pending.pop(0)
        if key in seen:
            continue
        seen.add(key)
        if key != (actor, delegate):
            via.append(f"{key[0]}.{key[1]}")
        for effect in direct.get(key, []):
            effects.append(effect)
            if effect.op != "call":
                continue
            method = effect.member.rsplit(".", 1)[-1]
            for next_delegate, _function in bound.get(effect.target, []):
                if next_delegate in answers.get(method, ()):
                    pending.append((effect.target, next_delegate))
    return list(dict.fromkeys(effects)), via


# ---------------------------------------------------------------- derived facts

def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _horizontal(v):
    return math.hypot(v[0], v[1])


def _yaw_between(forward, direction) -> float:
    f, d = (forward[0], forward[1]), (direction[0], direction[1])
    nf, nd = math.hypot(*f), math.hypot(*d)
    if nf < 1e-6 or nd < 1e-6:
        return 0.0
    cos = max(-1.0, min(1.0, (f[0] * d[0] + f[1] * d[1]) / (nf * nd)))
    return math.degrees(math.acos(cos))


def launch_range(pitch_degrees: float, force: float, speed: float, gravity: float, height: float) -> float | None:
    """LaunchedFromVacuumCapability: horizontal LaunchMoveSpeed, vertical impulse LaunchForce * sin(pitch) (+1000 below 150)."""
    vertical = math.sin(math.radians(pitch_degrees)) * force
    if vertical < 150.0:
        vertical += 1000.0
    discriminant = vertical * vertical - 2.0 * gravity * height
    if discriminant < 0:
        return None
    return speed * (vertical + math.sqrt(discriminant)) / gravity


def player_gravity(script_root: Path | None) -> float:
    """World gravity times the player's default GravityMultiplier (Vino/Characters/PlayerCharacter.as)."""
    multiplier = PLAYER_GRAVITY_MULTIPLIER
    path = script_root / "Vino" / "Characters" / "PlayerCharacter.as" if script_root is not None else None
    if path is not None and path.is_file():
        found = re.search(r"PlayerDefaultSettings\.GravityMultiplier\s*=\s*([\d.]+)f?;", path.read_text(encoding="utf-8", errors="replace"))
        if found:
            multiplier = float(found.group(1))
    return WORLD_GRAVITY * multiplier


def reachable(origin, forward, target, force: float, speed: float, gravity: float = WORLD_GRAVITY * PLAYER_GRAVITY_MULTIPLIER) -> bool:
    """From an attachment point: the launch starts LAUNCH_OFFSET ahead of it along the pitched nozzle."""
    offset = _sub(target, origin)
    if _yaw_between(forward, offset) > YAW_LIMIT:
        return False
    needed = _horizontal(offset)
    for band in GRAVITY_SPREAD:
        ranges = []
        for pitch in range(int(PITCH_RANGE[0]), int(PITCH_RANGE[1]) + 1, 5):
            ahead, rise = LAUNCH_OFFSET * math.cos(math.radians(pitch)), LAUNCH_OFFSET * math.sin(math.radians(pitch))
            flight = launch_range(pitch, force, speed, gravity * band, offset[2] - rise)
            if flight is not None:
                ranges.append(ahead + flight)
        if ranges and min(ranges) * 0.7 <= needed <= max(ranges) * 1.15:
            return True
    return False


@dataclass
class Hose:
    level: str
    name: str
    mode: str
    movable: tuple[str, ...]
    force: float
    speed: float


@dataclass
class Stage:
    level: str
    hose: str
    order: int
    mode: str
    exhaust: str
    target: str
    source: str
    applies: str
    evidence: str


SOURCES = ("Explicit", "ArrivalTrigger", "ReversalPlatform", "Progression", "Completion", "Receiver")
# A receiver retires the hose that feeds it (objects shot into it complete it); an actor that enables the hose is its prerequisite.
RETIRES = re.compile(r"^(Disable|SetStunned)")
ENABLES = re.compile(r"^(Enable|Unblock)")
# Delegates fired by a player standing on, entering or pressing the actor: the only kind of actor a launch can land on.
LANDING_DELEGATE = re.compile(r"^On(Player|BothPlayers|Button|OneShotActivated|Interact)")
EXHAUST = {"Blow": "Front", "Suck": "Back"}
# Spawners emit what the hose shoots; their events are never the shot landing.
SPAWNER = re.compile(r"Spawner")


def is_hose(actor: Placed) -> bool:
    return all(name in actor.values for name in HOSE_PROPERTIES)


def hose_of(level: Level, actor: Placed) -> Hose:
    values = actor.values
    static = values.get("StaticRange") or {}
    spheres = len(values.get("CollisionSpheres") or [])
    movable = []
    if values.get("bFrontMountable") is not False and int(static.get("Min", 0)) > 0:
        movable.append("Front")
    if values.get("bBackMountable") is not False and int(static.get("Max", 0)) < spheres:
        movable.append("Back")
    if values.get("bBossHose") is True:
        movable = []
    mode = "Blow" if str(values.get("FrontVacuumMode", "")).endswith("Blow") else "Suck"
    return Hose(level.package, actor.name, mode, tuple(movable), float(values.get("LaunchForce", 2000.0)),
                float(values.get("LaunchMoveSpeed", 1700.0)))


def gameplay_effects(event: Event) -> list[Effect]:
    result = []
    for effect in event.effects:
        member = effect.member.rsplit(".", 1)[-1]
        if PRESENTATION.search(effect.member) or QUERY.match(member):
            continue
        if effect.op == "set" and member == "bTellOtherPlayerToEnter":
            continue
        result.append(effect)
    return result


def _releases(event: Event, hose: str) -> bool:
    return any(f.target == hose and f.op == "set" and f.member == "bTellOtherPlayerToEnter" and f.value is False for f in event.effects)


def _reverses(event: Event, hose: str) -> bool:
    return any(f.target == hose and f.op == "call" and f.member == "ChangeDirection" for f in event.effects)


def served_by(ends: dict[str, dict[str, tuple]], location) -> str:
    """The hose whose end is nearest to a place: the part of the hose network that leads there."""
    return min(((math.dist(end[0], location), hose) for hose, pair in ends.items() for end in pair.values()), default=(0.0, ""))[1]


def applied_effects(events: list[Event], hoses: set[str]) -> str:
    """The hose state changes an actor's events cause; once they hold, the actor has done its part."""
    tokens = []
    for event in events:
        for hose in sorted(hoses):
            if _reverses(event, hose):
                tokens.append(f"reverse:{hose}")
            if _releases(event, hose):
                tokens.append(f"release:{hose}")
    return ",".join(dict.fromkeys(tokens))


def derive(level: Level, ends: dict[str, dict[str, tuple]], gravity: float = WORLD_GRAVITY * PLAYER_GRAVITY_MULTIPLIER
           ) -> tuple[list[Hose], list[Stage], list[tuple[str, str, str]]]:
    hoses = {name: hose_of(level, actor) for name, actor in sorted(level.actors.items()) if is_hose(actor) and name in ends}
    by_actor: dict[str, list[Event]] = {}
    for event in level.events:
        by_actor.setdefault(event.actor, []).append(event)
    landable = {actor for actor, events in by_actor.items()
                if actor not in hoses and any(LANDING_DELEGATE.match(e.delegate) for e in events)}
    arrival_markers = {e.actor for e in level.events if any(_releases(e, h) for h in hoses)}
    stages: list[Stage] = []
    for name, hose in hoses.items():
        found: dict[tuple[int, str], tuple] = {}

        def offer(order, mode, target, source, evidence, force):
            exhaust = EXHAUST[mode]
            if exhaust not in hose.movable or (order, target) in found or (source != "Receiver" and target not in landable):
                return
            origin, forward = ends[name][exhaust]
            location = level.actors[target].location
            offset = _sub(location, origin)
            if _yaw_between(forward, offset) > YAW_LIMIT:
                return
            if source != "Receiver" and not reachable(origin, forward, location, force, hose.speed, gravity):
                return
            found[(order, target)] = (order, SOURCES.index(source), math.dist(origin, location), mode, exhaust, target, source,
                                      applied_effects(by_actor[target], set(hoses)), evidence)

        reversed_mode = "Suck" if hose.mode == "Blow" else "Blow"
        for key, value in level.actors[name].values.items():
            if isinstance(value, str) and value.rsplit(".", 1)[-1] in landable and ".PersistentLevel." in value:
                offer(0, hose.mode, value.rsplit(".", 1)[-1], "Explicit", f"{name}.{key} references it", hose.force)
        for event in level.events:
            if _releases(event, name):
                offer(0, hose.mode, event.actor, "ArrivalTrigger",
                      f"{event.actor}.{event.delegate} sets {name}.bTellOtherPlayerToEnter = false", hose.force)
        reversals = [e for e in level.events if _reverses(e, name)]
        for event in reversals:
            route = " via " + ", ".join(event.via) if event.via else ""
            offer(0, hose.mode, event.actor, "ReversalPlatform", f"{event.actor}.{event.delegate} reverses {name}{route}", hose.force)
        if reversals:
            force_after = max([hose.force] + [float(f.value) for e in reversals for f in e.effects
                                              if f.target == name and f.op == "set" and f.member == "LaunchForce" and isinstance(f.value, float)])
            sources = {e.actor for e in reversals}
            origin = ends[name][EXHAUST[reversed_mode]][0]
            for actor in sorted(landable - sources - arrival_markers):
                effects = sorted({f"{f.target}.{f.member}" for e in by_actor[actor] for f in gameplay_effects(e)})
                location = level.actors[actor].location
                if effects and location[2] - origin[2] >= MIN_RISE and served_by(ends, location) == name:
                    offer(1, reversed_mode, actor, "Progression", f"progresses the level after the reversal ({', '.join(effects[:3])})", force_after)
        for actor, events in sorted(by_actor.items()):
            members = [f.member.rsplit(".", 1)[-1] for e in events for f in gameplay_effects(e) if f.target == name and actor != name]
            if any(RETIRES.match(m) for m in members) and not any(ENABLES.match(m) for m in members) and actor in level.actors:
                if SPAWNER.search(level.actors[actor].cls):
                    continue
                evidence = f"{actor} completes {name} ({', '.join(sorted(set(members)))})"
                # A player-pressed receiver is reached by riding the hose to it, not by shooting into it.
                if actor in landable:
                    offer(0, hose.mode, actor, "Completion", evidence + "; pressed by the rider", hose.force)
                offer(0, hose.mode, actor, "Receiver", evidence, hose.force)
        for order, _rank, _distance, mode, exhaust, target, source, applies, evidence in sorted(found.values()):
            stages.append(Stage(level.package, name, order, mode, exhaust, target, source, applies, evidence))
    pairs: dict[tuple[str, str], str] = {}
    for event in level.events:
        tested = sorted({f.target for f in event.effects if f.member == "IsButtonGroundPounded"})
        if len(tested) == 2:
            pairs.setdefault((tested[0], tested[1]), f"{event.actor}.{event.delegate} tests both")
    return list(hoses.values()), stages, [(a, b, why) for (a, b), why in pairs.items()]


BUTTON_DELEGATE = re.compile(r"^OnButtonGroundPound")


@dataclass(frozen=True)
class WeaponFamily:
    family: str
    role: str
    moving: str
    dependency: str
    adaptation: str
    companion: str


RIDE = ("HammerHold", "Ride", "StaticMesh", "May hammers it while Cody rides; Cody nails it to stop it at the top before it sinks back",
        "held at the peak of its original motion through its own Pierced event (virtual nail) while the human needs it",
        "companion May hammers when the human Cody stands still on it; no nail needed")
# Blueprint classes of the Shed mine and Toolbox boss levels, by what their Hammered/Pierced handlers do (read from the bytecode).
WEAPON_FAMILIES = {
    "BP_MainHubElevator_C": WeaponFamily(*RIDE),
    "BP_MineElevator_C": WeaponFamily(*RIDE),
    "BP_HammerBoostPad_C": WeaponFamily(*RIDE),
    "BP_MinePuzzle1Swing_C": WeaponFamily("HammerHold", "Bridge", "StaticMesh",
                                          "May hammers the swivel plank; Cody nails it inside the nail window to keep it across the gap",
                                          "held at the 180 degree swing peak through its own Pierced event (virtual nail) while the human needs it",
                                          "companion May hammers when the human Cody waits at the gap; no nail needed"),
    "BP_ToolBoxBridge_C": WeaponFamily("HammerHold", "Bridge", "RotationRoot",
                                       "May hammers the drawbridge up; Cody nails it at the top, which fires LastBridgeNailed",
                                       "held at the rotation peak through its own Pierced event (virtual nail), so LastBridgeNailed fires",
                                       "companion May hammers when the human Cody waits at the drawbridge; no nail needed"),
    "BP_BlockDoorway_C": WeaponFamily("NailHold", "Door", "Elevator", "a player lifts the door block; Cody nails it open",
                                      "held at its lifted peak through its own Pierced event (virtual nail)", "none: the virtual nail replaces Cody's"),
    "BP_NailWallSwitcheroo_C": WeaponFamily("NailSwitch", "Switch", "", "Cody keeps a nail in the switch so the linked sinker or cog wheel runs",
                                            "for a human May the switch near her is held through its own Pierced event; a human Cody uses his nails",
                                            "companion Cody's nail (virtual) while the human May is near the switch or its linked platform"),
    "BP_MachineElevator_C": WeaponFamily("NailStop", "Machine", "", "Cody nails the machine to stop it while May passes",
                                         "for a human May the machine near her is stopped through its own Pierced event and resumes when she leaves",
                                         "companion Cody's nail (virtual) while the human May is near"),
    "BP_BridgeLever_C": WeaponFamily("HammerLever", "Lever", "", "May hammers the lever so the falling bridge turns down for Cody",
                                     "unchanged; GoingBackForce is already cleared by the original lever", "companion May hammers when the human Cody waits near the lever or its bridge"),
    "BP_ToolBoxBridgeLever_C": WeaponFamily("HammerLever", "Lever", "", "May hammers the lever so the falling bridge turns down for Cody",
                                            "unchanged; GoingBackForce is already cleared by the original lever", "companion May hammers when the human Cody waits near the lever or its bridge"),
    "BP_ToolBoxBossHead_C": WeaponFamily("Boss", "Boss", "",
                                         "Cody nails the arm (Box) to pin it for 12 s; May climbs it and hammers the padlocks (Sphere, Sphere1, "
                                         "five hits each); May hammers the spade (HammerableBox) under Cody; Cody nails the anti-rust spray can",
                                         "attacks, phases, damage, timers and win condition unchanged; the companion makes the other player's hits "
                                         "through the original hammer and nail paths, confirms the pierce on Box, hammers one open padlock at a time "
                                         "and hammers the spade when Cody holds it",
                                         "human Cody: May hammers the open padlock while the arm is pinned and the spade under him; human May: Cody "
                                         "walks into nail range, nails Box when AutoAimTargetComponent1 opens, confirms the pierce and recalls a missed "
                                         "nail; Cody stands on CodySpadeTrigger when the spade is needed"),
    "BP_Plank_C": WeaponFamily("HammerBoost", "Boost", "", "May hammers the plank while Cody stands on it to bump him up",
                               "unchanged", "companion May hammers when the human Cody stands still on it"),
}


@dataclass(frozen=True)
class GrindPair:
    """Two grind interaction regions a mechanism needs activated together; the cord index is its component index."""
    level: str
    mechanism: str
    first_cord: str
    second_cord: str
    first_spline: str
    second_spline: str
    first_index: int
    second_index: int
    evidence: str


@dataclass
class WeaponMechanism:
    level: str
    actor: str
    cls: str
    family: str
    role: str
    moving: str
    location: tuple[float, float, float]
    links: str
    useful: str
    dependency: str
    adaptation: str
    companion: str


def _vector(value):
    if isinstance(value, (tuple, list)) and len(value) == 3:
        return tuple(float(v) for v in value)
    if isinstance(value, str) and value.startswith("("):
        return tuple(float(v) for v in value.strip("()").split(","))
    return None


def useful_pose(placed: Placed) -> str:
    top = _vector(placed.values.get("ElevatorTopPosition"))
    if top is not None:
        return f"curve peak at +{top[2]:.0f} uu above rest"
    if placed.cls == "BP_MinePuzzle1Swing_C":
        return "180 degree swing peak (curve 0.5-0.56 s), nail window 0.41-1.88 s"
    part = placed.values.get("MachinePart")
    if part is not None:
        return f"stopped ({str(part).rsplit('::', 1)[-1]})"
    return "rotation or lift peak" if WEAPON_FAMILIES[placed.cls].moving else ""


def weapon_mechanisms(level: Level) -> list[WeaponMechanism]:
    """Placed hammer and nail mechanisms with what links them to other actors (SinkerRef, CogWheelRef, BridgeRef)."""
    rows = []
    for name, placed in sorted(level.actors.items()):
        spec = WEAPON_FAMILIES.get(placed.cls)
        if spec is None:
            continue
        links = sorted(value.rsplit(".", 1)[-1] for key, value in placed.values.items()
                       if key.endswith("Ref") and isinstance(value, str) and ".PersistentLevel." in value)
        rows.append(WeaponMechanism(level.package, name, placed.cls, spec.family, spec.role, spec.moving, placed.location, ",".join(links),
                                    useful_pose(placed), spec.dependency, spec.adaptation, spec.companion))
    return rows


def grind_pairs(level: Level) -> list[GrindPair]:
    """Actors that reference two cord actors (LeftCord/RightCord) whose own events feed one mechanism."""
    rows = []
    for name, placed in sorted(level.actors.items()):
        first = placed.values.get("LeftCord")
        second = placed.values.get("RightCord")
        if not isinstance(first, str) or not isinstance(second, str):
            continue
        first_name = first.rsplit(".", 1)[-1]
        second_name = second.rsplit(".", 1)[-1]
        first_cord = level.actors.get(first_name)
        second_cord = level.actors.get(second_name)
        if first_cord is None or second_cord is None or first_cord.cls != second_cord.cls:
            continue
        first_spline = first_cord.values.get("LinkedSpline")
        second_spline = second_cord.values.get("LinkedSpline")
        if not isinstance(first_spline, str) or not isinstance(second_spline, str):
            continue
        rows.append(GrindPair(level.package, name, first_name, second_name, first_spline.rsplit(".", 1)[-1],
                              second_spline.rsplit(".", 1)[-1], int(first_cord.values.get("ComponentIndex", 0)),
                              int(second_cord.values.get("ComponentIndex", 0)),
                              f"{name}.LeftCord/RightCord feed the same two-cord mechanism"))
    return rows


def button_actions(level: Level) -> list[tuple[str, str, str]]:
    """(button, target, method) for every gameplay call a ground-pound button's events make on another placed actor."""
    actions = []
    for event in level.events:
        if not BUTTON_DELEGATE.match(event.delegate):
            continue
        for effect in gameplay_effects(event):
            if effect.op == "call" and effect.target != event.actor and effect.target in level.actors:
                actions.append((event.actor, effect.target, effect.member.rsplit(".", 1)[-1]))
    return list(dict.fromkeys(actions))


def hose_ends(package, level: Level) -> dict[str, dict[str, tuple]]:
    transforms = Transforms(package)
    result = {}
    for name, actor in level.actors.items():
        if not is_hose(actor):
            continue
        ends = {}
        for end in ("Front", "Back"):
            path = actor.values.get(f"{end}AttachmentPoint")
            if isinstance(path, str) and path in transforms.index:
                axes, _scale, location = transforms.of(path)
                ends[end] = (location, axes[0])
        if len(ends) == 2:
            result[name] = ends
    return result


# ---------------------------------------------------------------- catalog

@dataclass
class Catalog:
    fingerprint: str
    hoses: list[Hose] = field(default_factory=list)
    stages: list[Stage] = field(default_factory=list)
    pairs: list[tuple[str, str, str, str]] = field(default_factory=list)
    actions: list[tuple[str, str, str, str]] = field(default_factory=list)
    weapons: list[WeaponMechanism] = field(default_factory=list)
    grinds: list[GrindPair] = field(default_factory=list)
    coops: list[tuple[str, str, str]] = field(default_factory=list)
    levels: int = 0
    events: int = 0
    problems: list[str] = field(default_factory=list)


def pak_fingerprint(game: Path) -> str:
    digest = hashlib.sha256(f"generator {GENERATOR_VERSION}\n".encode())
    digest.update(hashlib.sha256(Path(__file__).read_bytes()).hexdigest().encode())
    digest.update(hashlib.sha256((Path(__file__).parent / "ue_kismet.py").read_bytes()).hexdigest().encode())
    digest.update(hashlib.sha256((Path(__file__).parent / "ue_assets.py").read_bytes()).hexdigest().encode())
    scripts = game / SCRIPT_DIR
    for path in sorted((game / PAK_DIR).glob("*.pak")) + (sorted(scripts.rglob("*.as")) if scripts.is_dir() else []):
        if "ItTakesOne" in path.parts:
            continue
        stat = path.stat()
        digest.update(f"{path.relative_to(game).as_posix()}\0{stat.st_size}\0{stat.st_mtime_ns}\n".encode())
    return digest.hexdigest()


UNREADABLE = (OSError, ValueError, KeyError, IndexError, struct.error, zlib.error, UnicodeDecodeError)


class ScriptAncestors:
    """The AngelScript class a placed actor's class derives from, following Blueprint parents through the paks."""

    def __init__(self, files: dict[str, object]):
        self.files = files
        self.cache: dict[tuple[str, str], str] = {}

    def of(self, package, index: int) -> str:
        if index >= 0:
            return ""
        entry = package.imports[-index - 1]
        outer = package.object_name(entry["outer"])
        if outer == "/Script/Angelscript":
            return entry["name"]
        return self._blueprint_parent(outer, entry["name"]) if outer.startswith("/Game/") else ""

    def _blueprint_parent(self, asset: str, generated_class: str) -> str:
        key = (asset, generated_class)
        if key not in self.cache:
            self.cache[key] = ""
            path = "Nuts/Content/" + asset[len("/Game/"):] + ".uasset"
            pak = self.files.get(path)
            if pak is not None:
                package = ue_assets.Package(pak.read(path), b"")
                export = next((e for e in package.exports if e["name"] == generated_class and e["super"]), None)
                if export is not None:
                    self.cache[key] = self.of(package, export["super"])
        return self.cache[key]


def coop_mechanisms(package, level_package: str, ancestors: ScriptAncestors) -> list[tuple[str, str, str]]:
    """Placed actors of the level whose script class is a known cooperative mechanism."""
    rows = []
    for export in package.exports:
        if package.object_name(export["outer"]) != "PersistentLevel":
            continue
        script_class = ancestors.of(package, export["class"])
        if script_class in COOP_CLASSES:
            rows.append((level_package, export["name"], script_class))
    return rows


def coop_catalog(paks: list, only: list[str] | None, catalog) -> None:
    files: dict[str, object] = {}
    for pak in paks:
        for name in pak.files:
            files.setdefault(name, pak)
    ancestors = ScriptAncestors(files)
    for name in sorted(files):
        if not name.endswith(".umap") or "/Maps/" not in name or (only and not any(o in name for o in only)):
            continue
        try:
            package = ue_assets.Package(files[name].read(name), b"")
            catalog.coops += coop_mechanisms(package, name.replace("Nuts/Content/", "/Game/").rsplit(".", 1)[0], ancestors)
        except UNREADABLE as error:
            catalog.problems.append(f"{name}: {error}")


def build(game: Path, only: list[str] | None = None, tick=None) -> Catalog:
    catalog = Catalog(pak_fingerprint(game))
    answers = script_broadcasts(game / SCRIPT_DIR)
    gravity = player_gravity(game / SCRIPT_DIR)
    replaced: set[str] = set()
    for pak_path in ue_assets.mounted(game / PAK_DIR):
        try:
            pak = ue_assets.Pak(pak_path)
        except UNREADABLE as error:
            catalog.problems.append(f"{pak_path.name}: {error}")
            continue
        try:
            for name in sorted(pak.files):
                if name in replaced or not name.endswith(".umap") or "/Maps/" not in name or (only and not any(o in name for o in only)):
                    continue
                if tick is not None:
                    tick()
                header = pak.read(name)
                if b"ExecuteUbergraph" not in header:
                    continue
                try:
                    package = ue_assets.Package(header, pak.read(name[:-5] + ".uexp"))
                    level = analyze(package, name, answers)
                    if level is None:
                        continue
                    hoses, stages, pairs = derive(level, hose_ends(package, level), gravity)
                except UNREADABLE as error:
                    catalog.problems.append(f"{name}: {error}")
                    continue
                catalog.levels += 1
                catalog.events += len(level.events)
                catalog.hoses += hoses
                catalog.stages += stages
                catalog.pairs += [(level.package, a, b, why) for a, b, why in pairs]
                catalog.actions += [(level.package, *action) for action in button_actions(level)]
                catalog.weapons += weapon_mechanisms(level)
                catalog.grinds += grind_pairs(level)
        finally:
            replaced.update(pak.files)
            pak.close()
    paks = []
    try:
        for pak_path in ue_assets.mounted(game / PAK_DIR):
            try:
                paks.append(ue_assets.Pak(pak_path))
            except UNREADABLE:
                continue
        coop_catalog(paks, only, catalog)
    finally:
        for pak in paks:
            pak.close()
    return catalog


def _quote(text: str) -> str:
    return '"' + text.replace("\\", "/").replace('"', "'") + '"'


def _bool(value: bool) -> str:
    return "true" if value else "false"


def _float(value: float) -> str:
    return f"{value:.1f}f"


STRUCTS = """struct FItoHoseRow
{
	UPROPERTY()
	FString Level;
	UPROPERTY()
	FString Hose;
	UPROPERTY()
	bool bFrontBlows;
	UPROPERTY()
	bool bFrontMovable;
	UPROPERTY()
	bool bBackMovable;
	UPROPERTY()
	float LaunchForce;
	UPROPERTY()
	float LaunchMoveSpeed;
}

struct FItoHoseStageRow
{
	UPROPERTY()
	FString Level;
	UPROPERTY()
	FString Hose;
	UPROPERTY()
	int Order;
	UPROPERTY()
	bool bFrontBlows;
	UPROPERTY()
	FString Target;
	UPROPERTY()
	FString Source;
	UPROPERTY()
	FString Evidence;
}

// Kind "reverse": the target's events reverse Hose; "release": they clear Hose.bTellOtherPlayerToEnter.
struct FItoStageEffectRow
{
	UPROPERTY()
	FString Level;
	UPROPERTY()
	FString Target;
	UPROPERTY()
	FString Kind;
	UPROPERTY()
	FString Hose;
}

struct FItoButtonActionRow
{
	UPROPERTY()
	FString Level;
	UPROPERTY()
	FString Button;
	UPROPERTY()
	FString Target;
	UPROPERTY()
	FString Method;
}

// Placed hammer and nail mechanism; Links names the level actors its events drive, Moving the component whose pose a hold watches.
struct FItoWeaponRow
{
	UPROPERTY()
	FString Level;
	UPROPERTY()
	FString Actor;
	UPROPERTY()
	FString Class;
	UPROPERTY()
	FString Family;
	UPROPERTY()
	FString Role;
	UPROPERTY()
	FString Moving;
	UPROPERTY()
	FString Links;
	UPROPERTY()
	FString Useful;
	UPROPERTY()
	FString Dependency;
	UPROPERTY()
	FString Adaptation;
	UPROPERTY()
	FString Companion;
}

struct FItoGroundPoundPairRow
{
	UPROPERTY()
	FString Level;
	UPROPERTY()
	FString First;
	UPROPERTY()
	FString Second;
	UPROPERTY()
	FString Evidence;
}

// Two grind interaction regions of one mechanism (for example the left and right vent cords of a fan).
struct FItoGrindPairRow
{
	UPROPERTY()
	FString Level;
	UPROPERTY()
	FString Mechanism;
	UPROPERTY()
	FString FirstCord;
	UPROPERTY()
	FString SecondCord;
	UPROPERTY()
	FString FirstSpline;
	UPROPERTY()
	FString SecondSpline;
	UPROPERTY()
	int FirstIndex;
	UPROPERTY()
	int SecondIndex;
	UPROPERTY()
	FString Evidence;
}

// A placed actor whose script class needs both players, and how the solo mode handles that class.
struct FItoCoopRow
{
	UPROPERTY()
	FString Level;
	UPROPERTY()
	FString Actor;
	UPROPERTY()
	FString Class;
}

struct FItoCoopClassRow
{
	UPROPERTY()
	FString Class;
	UPROPERTY()
	FString Dependency;
	UPROPERTY()
	FString Adaptation;
}
"""

BUILDERS = """	FItoHoseRow HoseRow(FString Level, FString Name, bool bFrontBlows, bool bFrontMovable, bool bBackMovable, float LaunchForce, float LaunchMoveSpeed)
	{
		FItoHoseRow Row;
		Row.Level = Level;
		Row.Hose = Name;
		Row.bFrontBlows = bFrontBlows;
		Row.bFrontMovable = bFrontMovable;
		Row.bBackMovable = bBackMovable;
		Row.LaunchForce = LaunchForce;
		Row.LaunchMoveSpeed = LaunchMoveSpeed;
		return Row;
	}

	FItoHoseStageRow StageRow(FString Level, FString Hose, int Order, bool bFrontBlows, FString Target, FString Source, FString Evidence)
	{
		FItoHoseStageRow Row;
		Row.Level = Level;
		Row.Hose = Hose;
		Row.Order = Order;
		Row.bFrontBlows = bFrontBlows;
		Row.Target = Target;
		Row.Source = Source;
		Row.Evidence = Evidence;
		return Row;
	}

	FItoStageEffectRow EffectRow(FString Level, FString Target, FString Kind, FString Hose)
	{
		FItoStageEffectRow Row;
		Row.Level = Level;
		Row.Target = Target;
		Row.Kind = Kind;
		Row.Hose = Hose;
		return Row;
	}

	FItoButtonActionRow ActionRow(FString Level, FString Button, FString Target, FString Method)
	{
		FItoButtonActionRow Row;
		Row.Level = Level;
		Row.Button = Button;
		Row.Target = Target;
		Row.Method = Method;
		return Row;
	}

	FItoWeaponRow WeaponRow(FString Level, FString Actor, FString Class, FString Family, FString Role, FString Moving, FString Links, FString Useful,
		FString Dependency, FString Adaptation, FString Companion)
	{
		FItoWeaponRow Row;
		Row.Level = Level;
		Row.Actor = Actor;
		Row.Class = Class;
		Row.Family = Family;
		Row.Role = Role;
		Row.Moving = Moving;
		Row.Links = Links;
		Row.Useful = Useful;
		Row.Dependency = Dependency;
		Row.Adaptation = Adaptation;
		Row.Companion = Companion;
		return Row;
	}

	FItoGroundPoundPairRow PairRow(FString Level, FString First, FString Second, FString Evidence)
	{
		FItoGroundPoundPairRow Row;
		Row.Level = Level;
		Row.First = First;
		Row.Second = Second;
		Row.Evidence = Evidence;
		return Row;
	}

	FItoGrindPairRow GrindPairRow(FString Level, FString Mechanism, FString FirstCord, FString SecondCord, FString FirstSpline,
		FString SecondSpline, int FirstIndex, int SecondIndex, FString Evidence)
	{
		FItoGrindPairRow Row;
		Row.Level = Level;
		Row.Mechanism = Mechanism;
		Row.FirstCord = FirstCord;
		Row.SecondCord = SecondCord;
		Row.FirstSpline = FirstSpline;
		Row.SecondSpline = SecondSpline;
		Row.FirstIndex = FirstIndex;
		Row.SecondIndex = SecondIndex;
		Row.Evidence = Evidence;
		return Row;
	}

	FItoCoopRow CoopRow(FString Level, FString Actor, FString Class)
	{
		FItoCoopRow Row;
		Row.Level = Level;
		Row.Actor = Actor;
		Row.Class = Class;
		return Row;
	}

	FItoCoopClassRow CoopClassRow(FString Class, FString Dependency, FString Adaptation)
	{
		FItoCoopClassRow Row;
		Row.Class = Class;
		Row.Dependency = Dependency;
		Row.Adaptation = Adaptation;
		return Row;
	}
"""


def stage_effects(catalog: Catalog) -> list[tuple[str, str, str, str]]:
    effects = []
    for stage in catalog.stages:
        for token in filter(None, stage.applies.split(",")):
            kind, _, hose = token.partition(":")
            effects.append((stage.level, stage.target, kind, hose))
    return list(dict.fromkeys(effects))


def render(catalog: Catalog) -> str:
    lines = ["// Generated by tools/mechanism_catalog.py from the cooked levels during preparation; do not edit.", STRUCTS,
             "namespace ItoMechanismCatalog", "{", "\tFString Fingerprint()", "\t{", f"\t\treturn {_quote(catalog.fingerprint[:16])};", "\t}", "",
             BUILDERS, "\tvoid Hoses(TArray<FItoHoseRow>& Rows)", "\t{"]
    for hose in catalog.hoses:
        lines.append(f"\t\tRows.Add(HoseRow({_quote(hose.level)}, {_quote(hose.name)}, {_bool(hose.mode == 'Blow')}, "
                     f"{_bool('Front' in hose.movable)}, {_bool('Back' in hose.movable)}, {_float(hose.force)}, {_float(hose.speed)}));")
    lines += ["\t}", "", "\tvoid HoseStages(TArray<FItoHoseStageRow>& Rows)", "\t{"]
    for stage in catalog.stages:
        lines.append(f"\t\tRows.Add(StageRow({_quote(stage.level)}, {_quote(stage.hose)}, {stage.order}, {_bool(stage.mode == 'Blow')}, "
                     f"{_quote(stage.target)}, {_quote(stage.source)}, {_quote(stage.evidence)}));")
    lines += ["\t}", "", "\tvoid StageEffects(TArray<FItoStageEffectRow>& Rows)", "\t{"]
    for level, target, kind, hose in stage_effects(catalog):
        lines.append(f"\t\tRows.Add(EffectRow({_quote(level)}, {_quote(target)}, {_quote(kind)}, {_quote(hose)}));")
    lines += ["\t}", "", "\tvoid GroundPoundPairs(TArray<FItoGroundPoundPairRow>& Rows)", "\t{"]
    for level, first, second, why in catalog.pairs:
        lines.append(f"\t\tRows.Add(PairRow({_quote(level)}, {_quote(first)}, {_quote(second)}, {_quote(why)}));")
    lines += ["\t}", "", "\tvoid GrindPairs(TArray<FItoGrindPairRow>& Rows)", "\t{"]
    for g in catalog.grinds:
        lines.append(f"\t\tRows.Add(GrindPairRow({_quote(g.level)}, {_quote(g.mechanism)}, {_quote(g.first_cord)}, {_quote(g.second_cord)}, "
                     f"{_quote(g.first_spline)}, {_quote(g.second_spline)}, {g.first_index}, {g.second_index}, {_quote(g.evidence)}));")
    lines += ["\t}", "", "\tvoid ButtonActions(TArray<FItoButtonActionRow>& Rows)", "\t{"]
    for level, button, target, method in catalog.actions:
        lines.append(f"\t\tRows.Add(ActionRow({_quote(level)}, {_quote(button)}, {_quote(target)}, {_quote(method)}));")
    lines += ["\t}", "", "\tvoid Weapons(TArray<FItoWeaponRow>& Rows)", "\t{"]
    for w in catalog.weapons:
        lines.append(f"\t\tRows.Add(WeaponRow({_quote(w.level)}, {_quote(w.actor)}, {_quote(w.cls)}, {_quote(w.family)}, {_quote(w.role)}, "
                     f"{_quote(w.moving)}, {_quote(w.links)}, {_quote(w.useful)}, {_quote(w.dependency)}, {_quote(w.adaptation)}, {_quote(w.companion)}));")
    lines += ["\t}", "", "\tvoid CoopClasses(TArray<FItoCoopClassRow>& Rows)", "\t{"]
    for name in sorted({cls for _level, _actor, cls in catalog.coops}):
        dependency, adaptation = COOP_CLASSES[name]
        lines.append(f"\t\tRows.Add(CoopClassRow({_quote(name)}, {_quote(dependency)}, {_quote(adaptation)}));")
    lines += ["\t}", "", "\tvoid CoopMechanisms(TArray<FItoCoopRow>& Rows)", "\t{"]
    for level, actor, cls in catalog.coops:
        lines.append(f"\t\tRows.Add(CoopRow({_quote(level)}, {_quote(actor)}, {_quote(cls)}));")
    lines += ["\t}", "}", ""]
    return "\n".join(lines)


def example() -> Catalog:
    """One row of every kind, so static checks see the row builders called as the real module calls them."""
    level = "/Game/Maps/Example/Example_BP"
    return Catalog("example", [Hose(level, "Hose_A", "Blow", ("Front",), 4000.0, 1700.0)],
                   [Stage(level, "Hose_A", 0, "Blow", "Front", "Trigger_B", "ArrivalTrigger", "release:Hose_A", "Trigger_B.OnPlayerEnter (example)"),
                    Stage(level, "Hose_A", 1, "Suck", "Back", "Button_C", "Progression", "reverse:Hose_A", "example")],
                   [(level, "Button_D", "Button_E", "Button_D.OnButtonGroundPoundCompleted tests both")],
                   [(level, "Button_F", "Lift_G", "ActivatePiston")],
                   [WeaponMechanism(level, "Lift_H", "BP_MainHubElevator_C", *RIDE[:3], (0.0, 0.0, 0.0), "", "curve peak at +750 uu above rest", *RIDE[3:])],
                   [GrindPair(level, "Fan_I", "Cord_J", "Cord_K", "Spline_L", "Spline_M", 0, 1, "example")],
                   [(level, "Scale_N", "SpaceBalanceScales")])


def summary(catalog: Catalog) -> dict:
    return {"fingerprint": catalog.fingerprint, "levels": catalog.levels, "hoses": len(catalog.hoses),
            "aimable_hoses": sum(1 for h in catalog.hoses if h.movable), "events": catalog.events,
            "stages": len(catalog.stages), "targets": len({(s.level, s.hose, s.target) for s in catalog.stages}),
            "pairs": len(catalog.pairs), "button_actions": len(catalog.actions), "weapon_mechanisms": len(catalog.weapons),
            "grind_pairs": len(catalog.grinds), "coop_mechanisms": len(catalog.coops), "problems": catalog.problems}


def cached_module(game: Path, cache: Path | None, log=print, tick=None) -> str:
    """The rendered module, rebuilt only when the paks or the generator changed."""
    fingerprint = pak_fingerprint(game) if (game / PAK_DIR).is_dir() else "no-paks"
    if cache is not None and cache.is_file():
        try:
            data = json.loads(cache.read_text(encoding="utf-8"))
            if data.get("fingerprint") == fingerprint and isinstance(data.get("module"), str):
                return data["module"]
        except (OSError, ValueError):
            pass
    catalog = build(game, tick=tick) if (game / PAK_DIR).is_dir() else Catalog(fingerprint)
    catalog.fingerprint = fingerprint
    text = render(catalog)
    info = summary(catalog)
    log(f"mechanism catalog: {info['levels']} levels, {info['hoses']} hoses, {info['stages']} hose stages, "
        f"{info['targets']} targets, {info['pairs']} ground pound pairs, {info['button_actions']} button actions, "
        f"{info['weapon_mechanisms']} hammer and nail mechanisms, {info['grind_pairs']} two-region simultaneous mechanisms, "
        f"{info['coop_mechanisms']} placed cooperative mechanisms, {len(info['problems'])} unreadable")
    if cache is not None and cache.parent.is_dir():
        temporary = cache.with_name(cache.name + ".tmp")
        try:
            temporary.write_text(json.dumps({"fingerprint": fingerprint, "summary": info, "module": text}), encoding="utf-8")
            temporary.replace(cache)
        except OSError as error:
            log(f"mechanism catalog not cached ({error}); it is rebuilt on the next preparation")
    return text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--game", type=Path, required=True)
    parser.add_argument("--only", nargs="*", help="limit to level packages containing these texts")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    catalog = build(args.game, args.only)
    if args.json:
        print(json.dumps({**summary(catalog), "hoses": [h.__dict__ for h in catalog.hoses], "stages": [s.__dict__ for s in catalog.stages],
                          "pairs": catalog.pairs, "button_actions": catalog.actions, "weapons": [w.__dict__ for w in catalog.weapons]}, indent=2))
    else:
        for hose in catalog.hoses:
            print(f"{hose.level} {hose.name} {hose.mode} movable={','.join(hose.movable) or '-'} force={hose.force:g} speed={hose.speed:g}")
        for stage in catalog.stages:
            print(f"{stage.level} {stage.hose} stage {stage.order} {stage.mode}/{stage.exhaust} -> {stage.target} [{stage.source}] "
                  f"applies={stage.applies or '-'} {stage.evidence}")
        for pair in catalog.pairs:
            print("pair", *pair)
        for action in catalog.actions:
            print("button", *action)
        for level, actor, cls in catalog.coops:
            print("coop", level, actor, cls, "|", *COOP_CLASSES[cls])
        for w in catalog.weapons:
            print("weapon", w.level, w.actor, w.cls, w.family, w.role, f"links={w.links or '-'}", f"useful={w.useful or '-'}",
                  f"at=({w.location[0]:.0f}, {w.location[1]:.0f}, {w.location[2]:.0f})")
        print(json.dumps(summary(catalog)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
