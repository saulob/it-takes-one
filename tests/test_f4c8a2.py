"""F4C8A2: Cuckoo Clock natural co-op (log 061, ITO-XPSL3V). The windup key companion takes the other handle through the original
interaction and winds with the human; the crusher room and the tutorial timing door no longer press May's button for her; a switch
keeps the character left behind in the puzzle the human is working instead of the nearest mechanism only.
Models replay the original rules and the solo patches on the cooked level data; runtime is tested manually.
"""
import math
import re
import unittest

from helpers import ROOT

from test_spaced_out_sidescroller import added, body, original, patched, placed, source

KEY_ACTOR = "Cake/LevelSpecific/Clockwork/Windup/WindupKeyActor.as"
KEY_CAPABILITY = "Cake/LevelSpecific/Clockwork/Windup/WindupKeyCapability.as"
WINDUP = "Cake/Interactions/Windup/WindupActor.as"
TIME_COMPONENT = "Cake/LevelSpecific/Clockwork/TimeControlMechanic/TimeControlComponent.as"
BUTTON = "Vino/Buttons/OneShotButton.as"
LEVER = "Cake/LevelSpecific/Clockwork/LeaveCloneMechanic/TeleportableThreeShotInteraction.as"
LOWER_TOWER = "Nuts/Content/Maps/Clockwork/LowerTower/"
CRUSHER_ROOM = LOWER_TOWER + "Clockwork_ClockTowerLower_CrushingTrapRoom_BP.umap"
CAGE_ROOM = LOWER_TOWER + "Clockwork_ClockTowerLower_CagePuzzleRoom_BP.umap"
LEVER_ROOM = LOWER_TOWER + "Clockwork_ClockTowerLower_LeverPuzzle_BP.umap"
# The lower tower streams 50000 uu up (log 061 #01298: May standing on BP_ClockworkMovingPlatform4 at z 75967, placed at 25990).
LOWER_Z = 50000
# Log 061: where the human's switch left May.
MAY_LEVER_ROOM = (-25148, -25618, 76657)    # #00692
MAY_CAGE_ROOM = (14522, -23777, 75817)      # #00836
MAY_LEVER_ROOM_2 = (-25465, -25029, 76555)  # #01136


def constant(text, name):
    return float(re.search(r"const float " + name + r" = (-?[\d.]+)f;", text).group(1))


def station():
    return source("ItoStation.as")


# ---------------------------------------------------------------- windup key: original rules

FORWARD, BACKWARD, NONE = "Forward", "Backward", "None"
PUSH, PULL = "Push", "Pull"


def replicate(direction, push_tag):
    """UWindupKeyCapability.NetReplicateInput: a handle's push or pull becomes the actor's forward or backward."""
    if direction == PUSH:
        return FORWARD if push_tag else BACKWARD
    if direction == PULL:
        return BACKWARD if push_tag else FORWARD
    return NONE


def mirrored(wanted, push_tag):
    """UWindupKeyCapability.ItoMirrorsHuman."""
    if wanted == NONE:
        return None
    return PUSH if (wanted == FORWARD) == push_tag else PULL


def wind(steps, speed=50.0, dt=0.1):
    """AWindupActor.Tick: the key turns only while both inputs agree, at WindupSpeed whatever the number of players."""
    amount = 0.0
    for a, b in steps:
        if a != NONE and a == b:
            amount += speed * dt if a == BACKWARD else -speed * dt
    return amount


class WindupMirrorTests(unittest.TestCase):
    def test_the_companion_handle_winds_the_humans_way_on_every_handle(self):
        for wanted in (FORWARD, BACKWARD):
            for push_tag in (True, False):
                self.assertEqual(replicate(mirrored(wanted, push_tag), push_tag), wanted, (wanted, push_tag))
        self.assertIsNone(mirrored(NONE, True), "the companion stops when the human stops")

    def test_two_handles_turn_at_the_coop_speed_and_stop_with_the_human(self):
        human = [BACKWARD] * 10 + [NONE] * 5
        companion = [replicate(mirrored(h, False), False) if h != NONE else NONE for h in human]
        coop = wind(zip(human, human))
        self.assertAlmostEqual(wind(zip(human, companion)), coop, msg="no added force: the original speed is per key, not per player")
        self.assertAlmostEqual(coop, 50.0)
        self.assertEqual(wind(zip(human, [NONE] * len(human))), 0.0, "one handle alone never turns the original key")

    def test_capability_mirrors_only_for_the_companion_while_the_human_is_on_this_key(self):
        text = patched(KEY_CAPABILITY)
        control = body(text, "void UpdateControlSide(")
        self.assertLess(control.index("if (ItoMirrorsHuman(Mirrored))"), control.index("GetAttributeVector(AttributeVectorNames::MovementDirection)"))
        self.assertIn("if (Mirrored != LastInputType)\n\t\t\t\tNetReplicateInput(Mirrored);", control)
        mirror = body(text, "bool ItoMirrorsHuman(")
        for pin in ('!ItoSolo::IsCompanion(PlayerOwner) || !ItoSolo::ShouldAdapt(WindupActor, "WindupKey")',
                    "Human.GetAttachParentActor() != WindupActor", "WindupActor.GetInputType(Human)",
                    'OutDirection = bForward == Interaction.HasTag(n"Push") ? EWindupInputDirection::Push : EWindupInputDirection::Pull;'):
            self.assertIn(pin, mirror)
        self.assertIn('const bool bIsPushForward = Interaction.HasTag(n"Push");', body(original(KEY_CAPABILITY), "void NetReplicateInput("))

    def test_a_key_alone_still_turns_through_the_virtual_handle(self):
        mirror = body(patched(WINDUP), "private void ItoMirrorWindInput(")
        self.assertIn("if (!HumanData.bIsInteracting || PlayerData[int(Companion.Player)].bIsInteracting)", mirror)
        self.assertIn("PlayerData[int(Companion.Player)].CurrentWindInput = HumanData.CurrentWindInput;", mirror)


# ---------------------------------------------------------------- windup key: the companion on the other handle

class Key:
    """AWindupKeyActor.ItoWatchHandles and ItoJoin, one 0.1 s watch per step."""

    def __init__(self, text):
        self.reach = constant(text, "ItoHandleReach")
        self.walk_reach = constant(text, "ItoWalkReach")
        self.budget = constant(text, "ItoWalkBudget")
        self.joined = None
        self.started = -1.0
        self.events = []

    def watch(self, t, human, companion, human_on, companion_on, away, at_handle=False):
        if self.joined is not None and self.joined != companion:
            self.joined = None
        if not human_on:
            self.started = -1.0
            if self.joined is not None and companion_on:
                self.events.append(("let go", companion))
                self.joined = None
            return
        if companion_on:
            self.joined = companion
            return
        if self.started < 0:
            self.started = t
        if at_handle or away <= self.reach:
            self.take(companion, "walk")
        elif away > self.walk_reach:
            self.take(companion, "place")
        elif t - self.started > self.budget:
            self.take(companion, "place")
        else:
            self.events.append(("walking", companion))

    def take(self, companion, how):
        self.joined = companion
        self.started = -1.0
        self.events.append((how, companion))


class WindupSeatTests(unittest.TestCase):
    def setUp(self):
        self.text = patched(KEY_ACTOR)

    def test_a_near_companion_walks_and_a_far_one_is_placed(self):
        key = Key(self.text)
        for step, away in enumerate((900.0, 600.0, 300.0, 200.0)):
            key.watch(step * 0.1, "Cody", "May", True, False, away)
        self.assertEqual(key.events[-1], ("walk", "May"))
        self.assertEqual([e for e in key.events if e[0] == "walking"], [("walking", "May")] * 3)
        far = Key(self.text)
        far.watch(0.0, "May", "Cody", True, False, 4000.0)
        self.assertEqual(far.events, [("place", "Cody")], "far away: placed at the handle's own destination")
        stuck = Key(self.text)
        for step in range(60):
            stuck.watch(step * 0.1, "Cody", "May", True, False, 800.0)
            if stuck.joined:
                break
        self.assertEqual(stuck.events[-1], ("place", "May"))
        self.assertGreater(step * 0.1, stuck.budget)

    def test_cancel_and_switch_keep_the_handles_with_the_human(self):
        key = Key(self.text)
        key.watch(0.0, "Cody", "May", True, False, 100.0)
        key.watch(0.1, "Cody", "May", True, True, 0.0)
        key.watch(0.2, "May", "Cody", True, True, 0.0)
        self.assertEqual(key.joined, "Cody", "after a switch the former human winds with the new one")
        key.watch(0.3, "May", "Cody", False, True, 0.0)
        self.assertEqual(key.events[-1], ("let go", "Cody"), "the companion lets go when the human does")
        alone = Key(self.text)
        alone.watch(0.0, "May", "Cody", False, True, 0.0)
        self.assertEqual(alone.events, [], "a handle kept through a switch is left alone until the human returns to the key")

    def test_the_watch_is_the_source(self):
        watch = body(self.text, "void ItoWatchHandles(")
        self.assertIn("if (ItoJoined != nullptr && ItoJoined != Companion)\n\t\t\tItoJoined = nullptr;", watch)
        self.assertIn('ItoLetGo(ItoJoined, "the human let go");', watch)
        self.assertLess(watch.index("if (bCompanion)"), watch.index("ItoJoin(Human, Companion);"))
        self.assertIn("if (!IsFinished())", watch)
        join = body(self.text, "void ItoJoin(")
        for pin in ("ItoCoop::CompanionPartFor(this, Human, ItoFamily,", "ItoCoopTask::CanAct(this)",
                    'ItoTakeHandle(Index, Companion, false, "walked to it");', "else if (Away > ItoWalkReach)",
                    "else if (Now - ItoJoinStarted > ItoWalkBudget)", "Spot, ItoHandleReach, false, 30);"):
            self.assertIn(pin, join)
        self.assertIn("System::SetTimer(this, n\"ItoWatchHandles\", ItoWatchInterval, true);", body(self.text, "void BeginPlay("))

    def test_the_handle_is_entered_through_the_original_single_volume_path(self):
        take = body(self.text, "void ItoTakeHandle(")
        order = ["SetPendingInteractionCapabiltiesBlocked(Companion, true);", "OnStartInteractEvent.Broadcast(Companion);",
                 "NetActivateInteractionIndex(Index, Companion, false);"]
        self.assertEqual([take.index(p) for p in order], sorted(take.index(p) for p in order))
        self.assertLess(take.index('ItoAuthority::AllowsCompanionAt("WindupKey " + Name.ToString(), Spot.Location, Refusal)'),
                        take.index("Companion.TeleportActor(Spot.Location, Spot.Rotator());"))
        single = body(original(WINDUP), "protected void OnSingleInteractionActivated(")
        self.assertIn("SetPendingInteractionCapabiltiesBlocked(Player, true);", single)
        self.assertIn("NetActivateInteractionIndex(BestIndex, Player, Dot <= 0.f);", single)
        reached = body(original(WINDUP), "protected void OnSingleInteractionTargetReached(")
        self.assertIn('Player.SetCapabilityAttributeObject(n"Windup", PlayerIndexData.Interaction);', reached)
        capability = original(KEY_CAPABILITY)
        self.assertIn("PlayerOwner.AttachToComponent(Interaction);", body(capability, "void OnActivated("))
        self.assertIn("default CapabilityTags.Add(CapabilityTags::GameplayAction);", capability)

    def test_the_other_side_is_chosen_and_the_release_uses_the_capability_block(self):
        handles = body(self.text, "int ItoFreeHandle(")
        self.assertIn("(Handle == PushLeft || Handle == PullLeft) == bLeft", handles)
        self.assertIn("(Handle == PushLeft || Handle == PushRight) == bPush", handles)
        allowed = body(self.text, "bool ItoAllowedHandle(")
        self.assertIn("return Handle != PullLeft && Handle != PullRight;", allowed)
        let_go = body(self.text, "void ItoLetGo(")
        self.assertIn("Companion.BlockCapabilities(CapabilityTags::GameplayAction, this);", let_go)
        finish = body(self.text, "void ItoFinishLetGo(")
        self.assertIn("Companion.UnblockCapabilities(CapabilityTags::GameplayAction, this);", finish)
        self.assertIn("SetPendingInteractionCapabiltiesBlocked(ItoJoined, false);", body(self.text, "void ItoClearSeat("))


# ---------------------------------------------------------------- crusher room and tutorial timing door

class MaysButtonTests(unittest.TestCase):
    def test_no_patch_presses_the_crusher_rooms_button(self):
        self.assertFalse((ROOT / "mod" / "patches" / (BUTTON + ".diff")).exists())
        for path in (ROOT / "mod").rglob("*.as*"):
            text = path.read_text(encoding="utf-8", errors="ignore")
            self.assertNotIn("TrapRoom_Crusher", text, path.name)
            self.assertNotIn("ItoPressBehindCrusher", text, path.name)

    def test_the_crusher_room_stays_mays_clone_puzzle(self):
        acts = placed(CRUSHER_ROOM)
        self.assertEqual(acts["BP_ClockworkOneShotButton_2"][0], "BP_ClockworkOneShotButton_C")
        self.assertIn("TrapRoom_Crusher_2", acts)
        self.assertEqual(acts["BP_WindupKey7"][0], "BP_WindupKey_C", "the room's key is a two-handle windup the companion joins")

    def test_the_timing_door_is_opened_by_mays_press_and_frees_a_kept_lever(self):
        text = patched(LEVER)
        self.assertNotIn("ItoPressDoorButton", text)
        opened = body(text, "bool ItoDoorOpened(")
        self.assertLess(opened.index('!ItoButton.IsInteractionDisabledForReason(n"Used")'), opened.index("bItoDoorOpened = true;"))
        self.assertIn("if (bItoDoorOpened)\n\t\t\treturn true;", opened, "a reusable button re-enabling later keeps the door open")
        self.assertIn('DisableInteraction(n"Used");', body(original(BUTTON), "void InteractionActivated("))
        holds = body(text, "void ItoOnHolds(")
        self.assertLess(holds.index("ItoLetGoOnceOpen(Player);"), holds.index("ItoFindPartner();"))
        self.assertIn("|| ItoDoorOpened())\n\t\t\treturn;", holds)
        self.assertIn("EndThreeShotAnimation(CurrentAnimation);", body(text, "void ItoLetGoOnceOpen("))


# ---------------------------------------------------------------- HoldPosition by puzzle context

TIME_CLASSES = ("BP_ClockworkMovingPlatform_C", "BP_CagePuzzle_SlowDownCrusher_C", "BP_ClockworkCogWithPlatform_C",
                "BP_ClockworkCorkscrewPlatform_C", "BP_ClockworkMovingSpiral_C", "BP_TimeControlBlockingBox_C")


def time_pieces(level):
    pieces = []
    for name, (cls, _, transform) in placed(level).items():
        if cls in TIME_CLASSES and transform is not None:
            x, y, z = transform[2]
            pieces.append((name, (x, y, z + LOWER_Z)))
    return pieces


def puzzle_step(left, reach, height, partner_task=None, partner_station=None, pieces=(), coop=None):
    """ItoStation.PuzzleStep after the floor, target and clone checks: the partner's context, the time puzzle, then a co-op mechanism."""
    if partner_task is not None:
        return "Context", partner_task
    if partner_station is not None and partner_station[1] not in ("", "Coop", "Spot"):
        return "Context", partner_station[0]
    best, found = reach, None
    for name, at in pieces:
        flat = math.dist(at[:2], left[:2])
        if abs(at[2] - left[2]) <= height and flat < best:
            best, found = flat, name
    if found:
        return "PuzzleArea", found
    if coop is not None and not coop.startswith("Musictrigger"):
        return "Coop", coop
    return None, None


class ContextStationTests(unittest.TestCase):
    def setUp(self):
        self.text = station()
        self.reach = constant(self.text, "AreaReach")
        self.height = constant(self.text, "AreaHeight")

    def test_log_061_switches_keep_may_in_the_time_puzzles(self):
        for level, may in ((LEVER_ROOM, MAY_LEVER_ROOM), (CAGE_ROOM, MAY_CAGE_ROOM), (LEVER_ROOM, MAY_LEVER_ROOM_2)):
            kind, anchor = puzzle_step(may, self.reach, self.height, pieces=time_pieces(level))
            self.assertEqual(kind, "PuzzleArea", (level, may))
            self.assertIsNotNone(anchor)

    def test_ending_codys_time_hold_hands_its_puzzle_to_may(self):
        # #00835-#00841: Cody's ClockworkTimeHold station at TimeControlLinkedActorsVolume_1 when the human May switched to Cody.
        kind, anchor = puzzle_step(MAY_CAGE_ROOM, self.reach, self.height, partner_station=("TimeControlLinkedActorsVolume_1", "TimeTarget"))
        self.assertEqual((kind, anchor), ("Context", "TimeControlLinkedActorsVolume_1"))
        kind, anchor = puzzle_step((0, 0, 0), self.reach, self.height, partner_task="BP_WindupKey2_2")
        self.assertEqual((kind, anchor), ("Context", "BP_WindupKey2_2"))

    def test_repeated_switches_keep_the_puzzle(self):
        holder, anchor = "May", "TimeControlLinkedActorsVolume_7"
        for _ in range(6):
            left = "Cody" if holder == "May" else "May"
            kind, anchor = puzzle_step((0, 0, 0), self.reach, self.height, partner_station=(anchor, "Context"))
            self.assertEqual(kind, "Context")
            holder = left
        self.assertEqual(anchor, "TimeControlLinkedActorsVolume_7")

    def test_exploration_and_music_cues_still_follow(self):
        self.assertEqual(puzzle_step((0, 0, 0), self.reach, self.height), (None, None))
        self.assertEqual(puzzle_step((0, 0, 0), self.reach, self.height, coop="Musictrigger_BridgeStingerOff"), (None, None))
        self.assertEqual(puzzle_step((0, 0, 0), self.reach, self.height, partner_station=("Musictrigger_BridgeStingerOff", "Coop")), (None, None))
        far = [("BP_ClockworkMovingPlatform4", (self.reach + 10, 0, 0)), ("BP_ClockworkMovingSpiral_2", (0, 0, self.height + 10))]
        self.assertEqual(puzzle_step((0, 0, 0), self.reach, self.height, pieces=far), (None, None))

    def test_the_source_order_and_the_shared_context(self):
        step = body(self.text, "FString PuzzleStep(")
        order = ["TimeSupport(Floor)", "Cast<APressurePlate>(Floor)", "Cast<AGroundPoundButton>(Floor)", "GetLockedOnComponent()",
                 "Sequence.IsCloneActive()", "SharedContext(Left, OutAnchor, OutKind)", "TimePuzzleArea(Left.ActorLocation, Piece)",
                 "ItoMechanisms::NearestCoop("]
        self.assertEqual([step.index(p) for p in order], sorted(step.index(p) for p in order))
        self.assertIn("if (Coop != nullptr)", step)
        self.assertIn("|| IsCueOnly(Actor.Name.ToString()))", body(source("ItoMechanisms.as"), "AActor NearestCoop("))
        shared = body(self.text, "FString SharedContext(")
        self.assertIn("ItoAssist::IsBusy() && ItoAssist::OwnerPlayer() == Partner && Task != nullptr", shared)
        self.assertIn("!ItoAssist::HoldsPosition(Partner) || !SharesPuzzle(ItoAssist::StationKind())", shared)
        self.assertIn('return !Kind.IsEmpty() && Kind != "Coop" && Kind != "Spot";', body(self.text, "bool SharesPuzzle("))
        area = body(self.text, "AActor TimePuzzleArea(")
        for pin in ("Gameplay::GetAllActorsOfClass(AHazeActor::StaticClass(), Actors);", "Time == nullptr || Time.IsTimeControlDisabled()",
                    "Cast<ATimeControlLinkedActorsVolume>(Actor) != nullptr", "if (Master != nullptr)\n\t\t\treturn Master;"):
            self.assertIn(pin, area)

    def test_the_switch_is_atomic(self):
        control = source("ItoControl.as")
        switch = body(control, "void RequestSwitch(")
        self.assertLess(switch.index("ItoStation::LeaveBehind(From);"), switch.index('System::ExecuteConsoleCommand("Haze.SwapControllers");'))
        leave = body(self.text, "void LeaveBehind(")
        self.assertLess(leave.index("PuzzleStep(Left, Anchor, Kind)"), leave.index("ItoAssist::LeavePosition("))
        self.assertIn("ItoAssist::HoldPosition(Left, Anchor, Why, true, Kind);", leave)
        hold = body(source("ItoAssist.as"), "void HoldPosition(")
        self.assertIn("State.StationOwner = CharacterOf(Holder);", hold, "a new holder replaces the old one without a free frame")

    def test_the_station_ends_only_on_real_ends(self):
        ended = body(self.text, "FString Ended(")
        self.assertIn('Kind == ContextKind || Kind == AreaKind) && Time.IsTimeControlDisabled()', ended)
        self.assertIn("return MovedOn(Holder, Actor);", ended)
        moved = body(self.text, "FString MovedOn(")
        self.assertIn("There.IsEmpty() || Here.IsEmpty() || There == Here || Human.ActorLocation.Distance(Holder.ActorLocation) < AreaReach", moved)
        companion = source("ItoCompanionCapability.as")
        end = body(companion, "FString StationEnd(")
        self.assertLess(end.index("ItoStation::Ended(Player)"), end.index("if (ItoAssist::StationIsStrategic())"),
                        "a strategic station is never ended by distance")
        self.assertIn('ItoAssist::LeavePosition("a loading screen (checkpoint restart or level load) places both characters again");', companion)
        self.assertIn('ItoAssist::LeavePosition("the human reached " + NewSection);', companion)
        recall = source("ItoRecall.as")
        self.assertIn("if (!State.bAutomatic)\n\t\t\t\tItoAssist::LeavePosition(", recall, "only a manual recall releases a station")
        self.assertIn("if (ItoAssist::KeepsPlace())", recall)
        self.assertIn("return ItoStation::RoomOfPath(Path);", body(companion, "FString RoomOfPath("))

    def test_moving_floors_keep_the_relative_position(self):
        hold = body(source("ItoCompanionCapability.as"), "bool HoldStation(")
        self.assertIn('StopWalking("holding position: "', hold)
        self.assertNotIn("TeleportActor", hold)


class PatchHygieneTests(unittest.TestCase):
    def test_new_patches_add_only_and_keep_defaults(self):
        for rel in (KEY_ACTOR, KEY_CAPABILITY, LEVER):
            text = added(rel)
            for word in ("ItoNoclip", "SaveGame", "KillPlayer", "ButtonPressed(", "PuzzleDone"):
                self.assertNotIn(word, text, f"{rel}: {word}")

    def test_f4c8a2_patches_have_no_number_first_concatenation(self):
        import script_lint
        for rel in (KEY_ACTOR, KEY_CAPABILITY, LEVER, WINDUP, TIME_COMPONENT):
            self.assertEqual([], script_lint.syntax_problems(rel, added(rel)), rel)
        self.assertIn('ItoTakeHandle(Index, Companion, true, "" + int(Away) + " uu away")', added(KEY_ACTOR))

    def test_time_component_locals_do_not_hide_accessors(self):
        text = added(TIME_COMPONENT)
        self.assertIsNone(re.search(r"\b(?:UTimeControlActorComponent|FString)\s+(?:Active|Name)\b", text))


if __name__ == "__main__":
    unittest.main()
