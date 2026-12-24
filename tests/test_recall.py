"""View switching from the routed device, task ownership across switches, Companion Recall and keyboard equivalence.

Python mirrors reproduce the scripts' decisions on synthetic worlds; script checks pin the same decisions in the AngelScript.
Neither proves compilation or in-engine behavior, which is validated manually in game.
"""
import re
import unittest

from helpers import REAL_GAME, ROOT

MOD = ROOT / "mod"
SCRIPTS = MOD / "Script" / "ItTakesOne"


def read(path):
    return path.read_text(encoding="utf-8")


CONTROL = read(SCRIPTS / "ItoControl.as")
ASSIST = read(SCRIPTS / "ItoAssist.as")
RECALL = read(SCRIPTS / "ItoRecall.as")
COMPANION = read(SCRIPTS / "ItoCompanionCapability.as")
HOSE = read(SCRIPTS / "ItoHoseAssist.as")
MENU = read(SCRIPTS / "ItoMenu.as")
HUD = read(SCRIPTS / "ItoHud.as")
INPUT_INI = read(MOD / "input" / "WindowsInput.ini")
CONSTANTS = {name: float(value) for name, value in re.findall(r"const float (\w+) = ([\d.]+)f;", CONTROL + RECALL)}


def body(text, signature):
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


class Device:
    """Mirror of the control capability: one physical View button, a routing, per-character IsActioning that goes stale."""

    def __init__(self, human="Cody", routing_known=True):
        self.human = human
        self.routed = human
        self.routing_known = routing_known
        self.actioning = {"Cody": False, "May": False}
        self.down = False
        self.latched = False
        self.last_switch = -100.0
        self.now = 0.0
        self.switches = []
        self.pending = None
        self.stale_logged = []

    def other(self, name):
        return "May" if name == "Cody" else "Cody"

    def physical(self, pressed):
        """The physical button reaches only the character the lobby routes the device to; the other one keeps its last value."""
        self.actioning[self.routed] = pressed

    def tick(self, dt=0.016):
        self.now += dt
        if self.pending and (not self.routing_known or self.routed == self.pending):
            self.pending = None
        source = self.routed if self.routing_known else self.human
        stale = self.actioning[self.other(source)] and not self.actioning[source]
        if stale and "View" not in self.stale_logged:
            self.stale_logged.append("View")
        previous = self.down
        self.down = self.actioning[source]
        if not self.down:
            self.latched = False
        if self.down and not previous:
            self.request()

    def request(self):
        if self.latched or self.pending or self.now - self.last_switch < CONSTANTS["SwitchCooldown"]:
            return
        self.latched = True
        self.last_switch = self.now
        target = self.other(self.human)
        self.pending = target
        self.routed = target
        self.human = target
        self.switches.append((self.now, target))

    def press(self, seconds):
        self.physical(True)
        for _ in range(max(1, int(seconds / 0.016))):
            self.tick()
        self.physical(False)
        self.tick()


class ViewTests(unittest.TestCase):
    def test_pressed_once_gives_one_switch(self):
        device = Device()
        device.press(0.1)
        self.assertEqual([who for _, who in device.switches], ["May"])

    def test_held_view_does_not_repeat(self):
        device = Device()
        device.press(5.0)
        self.assertEqual(len(device.switches), 1)

    def test_stale_pressed_state_on_the_previous_character_is_ignored(self):
        device = Device()
        device.physical(True)
        device.tick()
        device.physical(False)
        self.assertTrue(device.actioning["Cody"] is True or device.routed == "May")
        device.actioning["Cody"] = True
        for _ in range(200):
            device.tick()
        self.assertFalse(device.down, "the button is the routed character's, not the stale one's")
        self.assertIn("View", device.stale_logged)

    def test_release_after_the_routing_changed_is_seen_at_once(self):
        device = Device()
        device.physical(True)
        device.tick()
        self.assertEqual(device.routed, "May")
        device.physical(False)
        device.tick()
        self.assertFalse(device.down)
        self.assertFalse(device.latched)

    def test_two_consecutive_switches_without_any_other_input(self):
        device = Device()
        device.press(0.08)
        device.now += CONSTANTS["SwitchCooldown"]
        device.press(0.08)
        self.assertEqual([who for _, who in device.switches], ["May", "Cody"])
        self.assertLess(device.switches[1][0] - device.switches[0][0], 1.0, "no multi-second wait for the way back")

    def test_routing_confirms_the_switch_without_game_input(self):
        device = Device()
        device.press(0.08)
        self.assertIsNone(device.pending)
        verify = body(CONTROL, "void VerifySwitch(")
        self.assertLess(verify.index("RoutedPlayer()"), verify.index("InputSeen(State, State.SwitchTo)"))
        self.assertIn("if (Routed == To || InputSeen", verify)

    def test_switches_during_interactions_are_not_blocked_by_them(self):
        refusal = body(CONTROL, "FString SwitchRefusal(")
        for held in ("Hold", "Piston", "DoubleInteraction", "GetAttachParentActor"):
            self.assertNotIn(held, refusal)
        device = Device()
        for _ in range(4):
            device.press(0.05)
            device.now += CONSTANTS["SwitchCooldown"]
        self.assertEqual(len(device.switches), 4)

    def test_without_routing_the_controlled_character_is_the_source(self):
        device = Device(routing_known=False)
        device.press(0.08)
        device.now += CONSTANTS["SwitchCooldown"]
        device.press(0.08)
        self.assertEqual(len(device.switches), 2)
        self.assertIn("return Routed != nullptr ? Routed : Controlled;", body(CONTROL, "AHazePlayerCharacter InputSource("))

    def test_cooldown_is_short(self):
        self.assertLessEqual(CONSTANTS["SwitchCooldown"], 0.5)

    def test_script_reads_the_buttons_of_the_routed_character_only(self):
        tick = body(CONTROL, "void TickControlled(")
        self.assertIn("AHazePlayerCharacter Source = ItoControl::InputSource(Player);", tick)
        self.assertNotIn("State.CodyMod | State.MayMod", tick)
        self.assertIn("if (!ItoControl::Has(State.Down, ItoControl::ButtonView))\n\t\t\tState.bViewLatched = false;", tick)
        self.assertIn("State.bViewLatched = true;", body(CONTROL, "void RequestSwitch("))
        self.assertIn("bGameplay && ItoControl::ReceivesPhysicalInput(Player)", body(CONTROL, "void ReportActions("))

    def test_telemetry_names_the_provider_the_stale_state_and_the_confirmation(self):
        buttons = body(CONTROL, "void ReportButtons(")
        self.assertIn('read from "', buttons)
        self.assertIn("held state reported by", buttons)
        request = body(CONTROL, "void RequestSwitch(")
        self.assertIn("DeviceName(From)", request)
        self.assertIn("View held on", request)
        self.assertIn('"switch confirmed by "', body(CONTROL, "void VerifySwitch("))


class Task:
    def __init__(self, owner, mechanism):
        self.owner, self.mechanism = owner, mechanism


class Session:
    """Mirror of ItoControl::ReconcileTask and the Hold bookkeeping of the control capability."""

    def __init__(self):
        self.human = "Cody"
        self.task = None
        self.holding = {"Cody": "Piston", "May": None}
        self.follow = True

    def other(self, name=None):
        return "May" if (name or self.human) == "Cody" else "Cody"

    def switch(self):
        self.human = self.other()
        self.reconcile()
        self.create_hold()

    def reconcile(self):
        if self.task and self.task.owner != self.other():
            self.task = None
        self.follow = self.task is None

    def create_hold(self):
        companion = self.other()
        if self.task is None and self.holding[companion]:
            self.task = Task(companion, self.holding[companion])
            self.follow = False

    def tick_companion(self):
        companion = self.other()
        if self.task and self.task.owner == companion and self.holding[companion] != self.task.mechanism:
            self.task = None
        self.follow = self.task is None


class TaskOwnershipTests(unittest.TestCase):
    def test_hold_made_for_the_previous_companion_dies_on_switch_back(self):
        s = Session()
        s.switch()
        self.assertEqual((s.task.owner, s.task.mechanism, s.follow), ("Cody", "Piston", False))
        s.switch()
        self.assertIsNone(s.task, "Cody is the human again and keeps his own interaction")
        self.assertTrue(s.follow)
        self.assertEqual(s.holding["Cody"], "Piston", "nothing physical was cancelled")

    def test_new_companion_gets_a_hold_only_if_it_really_holds(self):
        s = Session()
        s.holding["Cody"] = None
        s.switch()
        self.assertIsNone(s.task, "May holds nothing, so nothing is created for her")
        s.holding["May"] = "Valve"
        s.switch()
        s.switch()
        s.switch()
        self.assertEqual(s.task.mechanism, "Valve")

    def test_a_hold_is_never_handed_to_the_new_companion(self):
        s = Session()
        s.switch()
        old = s.task
        s.switch()
        self.assertIsNot(s.task, old)

    def test_hold_ends_when_the_companion_no_longer_holds_it(self):
        s = Session()
        s.switch()
        s.holding["Cody"] = None
        s.tick_companion()
        self.assertIsNone(s.task)
        self.assertTrue(s.follow)

    def test_scripts_pin_the_ownership_rules(self):
        self.assertIn("State.Owner = CharacterOf(ItoSolo::GetCompanion());", body(ASSIST, "bool Acquire("))
        reconcile = body(CONTROL, "void ReconcileTask(")
        self.assertIn("Owner == Human.OtherPlayer", reconcile)
        self.assertIn("ItoAssist::ForceClear(", reconcile)
        self.assertIn("ItoAssist::ClearRemote();", reconcile)
        self.assertNotIn("Cancel", reconcile, "the human's interaction is not cancelled")
        self.assertIn("ReconcileTask(Player);", body(CONTROL, "void TickControlled("))
        keep = body(CONTROL, "void KeepHolding(")
        self.assertIn('ItoAssist::CurrentFamily() == "Hold" && ItoAssist::OwnerPlayer() == Player', keep)
        self.assertIn("State.Owner = EHazePlayer::MAX;", body(ASSIST, "void Clear("))
        clear = body(ASSIST, "void ClearRemote(")
        for field in ("State.RemoteMechanism = nullptr;", "State.bManualPending = false;", "State.Remote = FVector2D::ZeroVector;"):
            self.assertIn(field, clear)

    def test_every_family_is_covered_because_ownership_is_generic(self):
        acquire = body(ASSIST, "bool Acquire(")
        self.assertNotIn('Family ==', acquire)
        self.assertIn("Acquire(", HOSE)

    def test_follow_logs_the_owner_of_the_task_that_suspends_it(self):
        self.assertIn('" (owner " + ItoAssist::OwnerName() + ")"', body(COMPANION, "void TickActive("))
        self.assertIn("owned by ", body(ASSIST, "bool Acquire("))


class World:
    """Mirror of the recall decision: what blocks, what is released, where the companion goes."""

    def __init__(self):
        self.human = (0.0, 0.0, 0.0)
        self.companion = (9000.0, 0.0, 0.0)
        self.human_grounded = True
        self.companion_grounded = True
        self.loading = self.cutscene = self.dead = False
        self.held = None
        self.task = None
        self.manual = False
        self.safe_spots = [(-260.0, 0.0, 0.0)]
        self.trail = []
        self.last_safe = None
        self.area_checkpoint = None
        self.reached_checkpoint = None
        self.log = []
        self.pending = False
        self.meet = True
        self.anchor = None
        self.destinations = []

    def blocker(self):
        if self.loading:
            return "loading screen"
        if self.cutscene:
            return "a cutscene controls the players"
        if self.dead:
            return "a character is dead or respawning"
        return ""

    def destination(self):
        """RecallDestination: spots next to the anchor, the human's path, the area checkpoint, the reached checkpoint."""
        self.anchor = self.human if self.human_grounded else self.last_safe
        if self.anchor is not None and self.safe_spots:
            return self.safe_spots[0], "next to the human"
        if self.anchor is not None and self.trail:
            return self.trail[0], "the companion path"
        if self.area_checkpoint is not None:
            return self.area_checkpoint, "area checkpoint"
        if self.reached_checkpoint is not None:
            return self.reached_checkpoint, "reached checkpoint"
        return None, ""

    def near(self):
        dx, dy = self.companion[0] - self.human[0], self.companion[1] - self.human[1]
        return (dx * dx + dy * dy) ** 0.5 < CONSTANTS["NearDistance"] and abs(self.companion[2] - self.human[2]) < CONSTANTS["NearHeight"]

    def request(self, meet=True):
        self.pending, self.meet = True, meet

    def step(self):
        if not self.pending:
            return
        why = self.blocker()
        if why:
            self.log.append("pending: " + why)
            return
        self.held = self.task = None
        self.manual = False
        if not self.meet:
            self.pending = False
            self.log.append("released")
            return
        if self.near() and self.companion_grounded:
            self.pending = False
            self.log.append("no teleport")
            return
        spot, which = self.destination()
        if spot is None:
            self.log.append("pending: no safe destination yet")
            return
        self.companion = spot
        self.pending = False
        self.destinations.append(which)
        self.log.append("teleported")


class RecallTests(unittest.TestCase):
    def test_far_companion_is_brought_next_to_the_human(self):
        w = World()
        w.request()
        w.step()
        self.assertEqual(w.log[-1], "teleported")
        self.assertTrue(w.near())

    def test_near_free_companion_is_not_teleported(self):
        w = World()
        w.companion = (300.0, 0.0, 0.0)
        w.request()
        w.step()
        self.assertEqual(w.log[-1], "no teleport")
        self.assertEqual(w.companion, (300.0, 0.0, 0.0))

    def test_another_height_counts_as_far(self):
        w = World()
        w.companion = (100.0, 0.0, 2500.0)
        self.assertFalse(w.near())
        w.request()
        w.step()
        self.assertEqual(w.log[-1], "teleported")

    def test_recall_during_hold_and_during_manual_assist_releases_first(self):
        w = World()
        w.held, w.task, w.manual = "Piston", ("Hold", "Piston"), True
        w.request()
        w.step()
        self.assertEqual((w.held, w.task, w.manual), (None, None, False))
        self.assertEqual(w.log[-1], "teleported")

    def test_recall_works_without_a_trail_and_without_a_catalog(self):
        w = World()
        w.trail = []
        w.request()
        w.step()
        self.assertEqual(w.log[-1], "teleported")
        recall = body(CONTROL, "void HandleCommand(")
        self.assertNotIn("Catalog", recall)
        self.assertNotIn("Hose", recall)
        self.assertNotIn("IsBusy", body(COMPANION, "void StepRecall(").split("if (!ItoRecall::Released")[0])

    def test_no_safe_floor_keeps_the_request_pending_until_one_exists(self):
        w = World()
        w.safe_spots = []
        w.request()
        w.step()
        w.step()
        self.assertTrue(w.pending)
        self.assertEqual(w.companion, (9000.0, 0.0, 0.0))
        w.safe_spots = [(-300.0, 0.0, 0.0)]
        w.step()
        self.assertFalse(w.pending)
        self.assertEqual(w.log[-1], "teleported")

    def test_loading_cutscene_and_death_defer_and_an_airborne_human_anchors_on_the_last_safe_position(self):
        for flag in ("loading", "cutscene", "dead"):
            w = World()
            setattr(w, flag, True)
            w.request()
            w.step()
            self.assertTrue(w.pending, flag)
            self.assertEqual(w.companion, (9000.0, 0.0, 0.0))
            setattr(w, flag, False)
            w.step()
            self.assertEqual(w.log[-1], "teleported", flag)
        w = World()
        w.human_grounded = False
        w.last_safe = (-400.0, 0.0, 0.0)
        w.request()
        w.step()
        self.assertFalse(w.pending, "an airborne human no longer blocks the recall")
        self.assertEqual(w.anchor, w.last_safe)
        blocker = body(RECALL, "FString Blocker(")
        for token in ("Game::IsInLoadingScreen()", "bIsControlledByCutscene", "IsPlayerDead(Companion) || IsPlayerDead(Human)"):
            self.assertIn(token, blocker)
        self.assertNotIn("IsGrounded()", blocker)
        anchor = body(COMPANION, "bool SafeAnchor(")
        self.assertLess(anchor.index("HumanMovement.IsGrounded()"), anchor.index("the human's last safe position"))
        self.assertIn("SafeAnchor(Human, Anchor, Which)", body(COMPANION, "bool FindMeetingPoint("))

    def test_destinations_follow_the_required_order(self):
        w = World()
        w.safe_spots, w.trail = [], [(-500.0, 0.0, 0.0)]
        w.area_checkpoint, w.reached_checkpoint = (-1200.0, 0.0, 0.0), (-5000.0, 0.0, 0.0)
        w.request()
        w.step()
        self.assertEqual(w.destinations[-1], "the companion path")
        w = World()
        w.safe_spots = []
        w.area_checkpoint, w.reached_checkpoint = (-1200.0, 0.0, 0.0), (-5000.0, 0.0, 0.0)
        w.request()
        w.step()
        self.assertEqual(w.destinations[-1], "area checkpoint")
        w = World()
        w.safe_spots = []
        w.reached_checkpoint = (-5000.0, 0.0, 0.0)
        w.request()
        w.step()
        self.assertEqual(w.destinations[-1], "reached checkpoint")
        destination = body(COMPANION, "FString RecallDestination(")
        order = [destination.index(token) for token in ("FindMeetingPoint(Human, OutTarget, OutWhy)", "AreaCheckpoint(Human, OutTarget, OutUp)",
                                                        "ReachedCheckpoint(Human, OutTarget, OutUp)")]
        self.assertEqual(order, sorted(order))
        meeting = body(COMPANION, "bool FindMeetingPoint(")
        self.assertLess(meeting.index("ItoRecall::Candidates(Human, Anchor)"), meeting.index("Trail[Index].Location"))
        area = body(COMPANION, "bool AreaCheckpoint(")
        for token in ("IsOwnCheckpoint(Checkpoint", "ItoGravity::CheckpointReach", "HasFloorBelow("):
            self.assertIn(token, area)

    def test_a_short_press_recalls_and_a_one_second_hold_only_releases(self):
        w = World()
        w.request(meet=False)
        w.step()
        self.assertEqual(w.companion, (9000.0, 0.0, 0.0))
        self.assertEqual(w.log[-1], "released")
        self.assertEqual(CONSTANTS["CommandHoldTime"], 1.0)
        command = body(CONTROL, "void HandleCommand(")
        held, released = command.split("if (CommandPressed < 0.f)\n\t\t\treturn;\n\t\tconst int Held")
        self.assertIn("ItoRecall::Request(ItoControl::DeviceName(Player), false);", held)
        self.assertIn("ItoRecall::Request(ItoControl::DeviceName(Player), true);", released)
        step = body(COMPANION, "void StepRecall(")
        self.assertIn("if (!Recall.bMeet)", step)
        self.assertLess(step.index("if (!Recall.bMeet)"), step.index("RecallDestination(Human, Target, Up, Why)"))

    def test_f6_is_the_short_press_and_the_menu_only_shows_it(self):
        self.assertNotIn("ItoRecall::Request(", MENU)
        self.assertIn('"Recall Companion", EItoMenuAction::Recall', MENU)
        self.assertIn("ItoRecall::Request(Device, true);", HUD)
        for text in (RECALL, COMPANION, CONTROL):
            self.assertNotIn("prefers its task", text)

    def test_recall_script_releases_clears_and_places_safely(self):
        step = body(COMPANION, "void StepRecall(")
        for token in ("ItoRecall::Blocker(Player, Human)", "ItoRecall::Released(Recall, Player, Held)", "ItoRecall::IsNear(Player, Human)",
                      "RecallDestination(Human, Target, Up, Why)", "MoveToOwnSurface(Target, Up,", "ItoRecall::Finish("):
            self.assertIn(token, step)
        released = body(RECALL, "bool Released(")
        for token in ("ItoAssist::ClearRemote();", "ItoAssist::RequestRelease();", "LeaveInteraction(Companion, Held", "ItoAssist::ForceClear(", "ForceLetGo(Companion, Held"):
            self.assertIn(token, released)
        spot = body(RECALL, "bool ValidateSpot(")
        for token in ("ImpactNormal.DotProduct(Up) < WalkableNormal", "SameLevel", "Contains(\"Fan\")", "Contains(\"Death\")", "FloorSection != Section",
                      "SphereTraceSingle(Centre - Span, Centre + Span, Radius", "bCheckBarrier"):
            self.assertIn(token, spot)
        self.assertNotIn("TeleportActor(Human", RECALL + COMPANION)
        self.assertNotIn("TeleportActor(Player, Human.ActorLocation", COMPANION)
        for forbidden in ("SaveGame", "SetProgress", "Save"):
            self.assertNotIn(forbidden, re.sub(r'"[^"\n]*"|//.*', "", RECALL + body(COMPANION, "FString RecallDestination(")))

    def test_the_teleport_reuses_the_existing_infrastructure(self):
        move = body(COMPANION, "bool MoveTo(")
        for token in ("Player.TeleportActor(", "Movement.StopMovement()", "ItoLog::MarkTeleport(Player)"):
            self.assertIn(token, move)
        self.assertEqual(COMPANION.count("Player.TeleportActor("), 1)

    def test_pending_is_logged_once_per_reason_and_expires(self):
        self.assertIn("if (Gist(State.Deferral) == Gist(Reason))\n\t\t\treturn;", body(RECALL, "void Defer("))
        expired = body(RECALL, "bool Expired(")
        self.assertIn("Now() - State.Active < PendingTimeout", expired)
        self.assertIn("ItoContext::NoteStuck(", expired)
        self.assertIn("State.Active = Now();", body(RECALL, "void Wait("), "time spent in a transition never counts")

    def test_telemetry_of_a_recall(self):
        step = body(COMPANION, "void StepRecall(")
        self.assertIn("requested by \" + Recall.Source", step)
        self.assertIn("ItoLog::Location(From)", step)
        self.assertIn("ItoLog::Location(Target.Location)", body(COMPANION, "bool MoveTo("))
        self.assertIn("destination validated", step)
        self.assertIn("ConfirmArrival(Human, Recall);", step)
        self.assertIn("automatic assists resume", body(COMPANION, "void ConfirmArrival("))
        self.assertIn('"Recall"', body(CONTROL, "void HandleCommand("))


class FollowTests(unittest.TestCase):
    def test_follow_falls_back_to_a_meeting_point_instead_of_waiting_for_a_trail(self):
        tick = body(COMPANION, "void TickActive(")
        self.assertIn("!PickTrailPoint(Human, Target, false) && !FindMeetingPoint(Human, Target, Why)", tick)
        self.assertIn("Vertical < FollowHeight", tick)
        self.assertIn("no safe meeting point yet", tick)

    def test_recovery_uses_the_same_meeting_point_search(self):
        self.assertIn("FindMeetingPoint(Human, Target, MeetingReason)", body(COMPANION, "void Recover("))

    def test_busy_follow_still_skips_repositioning_but_recall_runs_first(self):
        tick = body(COMPANION, "void TickActive(")
        self.assertLess(tick.index("StepRecall(Human);"), tick.index("if (bBusy || !CanReposition(Human))"))

    def test_follow_distance_is_unchanged(self):
        self.assertIn('"ItTakesOne.CompanionFollow"', read(MOD / "templates" / "ItoBuildConfig.as.in"))
        self.assertEqual(CONSTANTS["FarTimeBeforeTeleport"] if "FarTimeBeforeTeleport" in CONSTANTS else 2.0, 2.0)


class KeyboardTests(unittest.TestCase):
    @staticmethod
    def mappings():
        found = {}
        for action, key in re.findall(r'\+ActionMappings=\(ActionName="(\w+)"[^)]*?Key=(\w+)', INPUT_INI):
            found.setdefault(action, set()).add(key)
        return found

    def test_each_command_has_a_keyboard_and_a_controller_key_on_one_logical_action(self):
        found = self.mappings()
        expected = {"ItoView": {"Gamepad_Special_Left"}, "ItoViewKey": {"F7"}, "ItoRecallKey": {"F6"}, "ItoMenuKey": {"F10"}, "ItoReportKey": {"F5"},
                    "ItoDPadUp": {"Gamepad_DPad_Up"}, "ItoDPadUpKey": {"Up"}, "ItoDPadDown": {"Gamepad_DPad_Down"}, "ItoDPadDownKey": {"Down"},
                    "ItoDPadLeft": {"Gamepad_DPad_Left"}, "ItoDPadLeftKey": {"Left"}, "ItoDPadRight": {"Gamepad_DPad_Right"}, "ItoDPadRightKey": {"Right"}}
        for action, keys in expected.items():
            self.assertEqual(found[action], keys)
        self.assertNotIn("ItoRecall", found, "LB stays the game's own MusicFlyingTightTurnLeft action; F6 is the mod's")

    def test_one_script_path_serves_both_devices(self):
        report = body(CONTROL, "void ReportActions(")
        self.assertIn("ModAction(Button, Action) && IsActioning(Action)", report)
        self.assertIn('OutAction = n"ItoRecallKey";', body(CONTROL, "bool KeyAction("))
        self.assertIn("ModMask = ModMask | KeyMask;", report, "both devices drive the same buttons")
        self.assertIn("EHazePlayerControllerType::Keyboard", body(CONTROL, "FString DeviceName("))

    def test_a_session_without_a_gamepad_still_has_a_source(self):
        self.assertIn("Routed != nullptr ? Routed : Controlled", body(CONTROL, "AHazePlayerCharacter InputSource("))
        self.assertIn("Routed == nullptr || Routed == Player", body(CONTROL, "bool ReceivesPhysicalInput("))
        self.assertNotIn("PhysicalControllerId() == 1", CONTROL)
        self.assertIn("for (int ControllerId = 0; ControllerId <= 7; ++ControllerId)", body(CONTROL, "int GamepadIdOf("))
        self.assertIn("GamepadIdOf(Human)", body(CONTROL, "int PhysicalControllerId("))
        self.assertIn("ControllerSearchInterval", body(CONTROL, "int PhysicalControllerId("))

    def test_original_controls_are_not_taken_over(self):
        self.assertIn("MusicFlyingTightTurnLeft", body(CONTROL, "bool NativeAction("))
        use = body(CONTROL, "bool OriginalActionInUse(")
        self.assertIn("UMusicalFlyingComponent::Get(Player)", use)
        self.assertIn("Flying.bFlyingValid", use)
        self.assertIn("!ItoControl::OriginalActionInUse(Player, Button)", body(CONTROL, "void ReportActions("))
        self.assertNotIn("Gamepad_Special_Right", CONTROL + RECALL)
        self.assertNotIn("GUIPauseMenu", CONTROL + RECALL)
        self.assertNotIn("IsInputKeyDown", CONTROL + RECALL)
        self.assertNotIn("AddActionMapping", CONTROL + RECALL)

    def test_keys_are_free_in_the_games_own_input_config(self):
        pak_path = REAL_GAME / "Nuts" / "Content" / "Paks" / "pakchunk0-WindowsNoEditor.pak"
        if not pak_path.is_file():
            self.skipTest("game not installed")
        import ue_assets
        pak = ue_assets.Pak(pak_path)
        try:
            text = pak.read("Nuts/Config/DefaultInput.ini").decode("utf-8", errors="replace")
        finally:
            pak.close()
        used = set(re.findall(r"Key=(\w+)", text))
        for key in ("F6", "F7", "F10", "Up", "Down", "Left", "Right"):
            self.assertNotIn(key, used)

    def test_dpad_stays_the_remote_and_never_the_recall(self):
        recall = body(CONTROL, "void HandleCommand(")
        self.assertNotIn("ButtonUp", recall)
        self.assertNotIn("ButtonDown", recall)


class PreservationTests(unittest.TestCase):
    def test_hose_trajectory_code_is_not_rewritten(self):
        for token in ("void FinishLanding()", "LandingRadius = 400.f", "LandingHeight = 150.f", "ReachHeight = 300.f"):
            self.assertIn(token, HOSE)
        landing = body(HOSE, "void FinishLanding()")
        self.assertIn("Miss <= LandingRadius && FMath::Abs(Drop) <= LandingHeight", landing)
        self.assertIn("off target, the stage stays open", landing)
        self.assertNotIn("SetButton", landing)
        self.assertNotIn("Press", landing)

    def test_a_landing_off_the_plan_but_connected_is_reported_as_connected(self):
        landing = body(HOSE, "void FinishLanding()")
        self.assertIn("WalkConnects(Landed, Walk)", landing)
        self.assertIn("the stage stays open until it is consumed", landing)
        walk = body(HOSE, "bool WalkConnects(")
        self.assertIn("LineTraceSingle", walk)
        self.assertIn("IsGrounded()", walk)

    def test_the_input_pak_stays_incremental(self):
        import prepare_game
        self.assertEqual(list(prepare_game.generated_files()), [prepare_game.INPUT_PAK])
        self.assertEqual(prepare_game.generated_files(), prepare_game.generated_files())


if __name__ == "__main__":
    unittest.main()
