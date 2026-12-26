"""Solo control: View character switch, D-pad remote control of the companion's mechanism, interactions kept across a
switch, the companion command, and the generic landing planner of the hose assist.

Python mirrors reproduce the scripts' decisions and geometry on synthetic worlds; script checks pin the same decisions
in the AngelScript. Neither proves compilation or in-engine behavior, which is validated manually in game.
"""
import math
import re
import unittest

from helpers import REAL_GAME, ROOT, patcher

MOD = ROOT / "mod"
SCRIPTS = MOD / "Script" / "ItTakesOne"
PATCHES = MOD / "patches"
GAME_SCRIPTS = REAL_GAME / "Nuts" / "Script"


def read(path):
    return path.read_text(encoding="utf-8")


CONTROL = read(SCRIPTS / "ItoControl.as")
SOLO = read(SCRIPTS / "ItoSolo.as")
ASSIST = read(SCRIPTS / "ItoAssist.as")
RECALL = read(SCRIPTS / "ItoRecall.as")
HOSE = read(SCRIPTS / "ItoHoseAssist.as")
BYPASS = read(SCRIPTS / "ItoCoopBypass.as")
COMPANION = read(SCRIPTS / "ItoCompanionCapability.as")
VIEW = read(SCRIPTS / "ItoSoloViewCapability.as")
CONFIG = read(MOD / "templates" / "ItoBuildConfig.as.in")
INPUT_INI = read(MOD / "input" / "WindowsInput.ini")
HOSE_CONSTANTS = {name: float(value) for name, value in re.findall(r"const float (\w+) = ([\d.]+)f;", HOSE)}
HOSE_INTS = {name: int(value) for name, value in re.findall(r"const int (\w+) = (\d+);", HOSE)}
CONTROL_CONSTANTS = {name: float(value) for name, value in re.findall(r"const float (\w+) = ([\d.]+)f;", CONTROL)}


def body(text, signature):
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


def added(rel):
    diff = read(PATCHES / (rel + ".diff"))
    return "\n".join(line for hunk in patcher.parse(diff) for line in hunk.added)


def code_only(text):
    return re.sub(r'"[^"\n]*"', '""', re.sub(r"//.*", "", text))


# ---------------------------------------------------------------- switch mirror

class Switcher:
    """Mirror of ItoControl::RequestSwitch / VerifySwitch / ResyncFromInput and ItoSolo::GetHuman."""

    def __init__(self, identity="Cody"):
        self.identity = identity
        self.controlled = None
        self.routed = identity
        self.pending = False
        self.attempt = 0
        self.requested = -100.0
        self.last = -100.0
        self.switches = 0
        self.now = 0.0
        self.swap_works = [True, True]
        self.blocked = ""
        self.log = []

    def human(self):
        return self.controlled or self.identity

    def other(self, name):
        return "May" if name == "Cody" else "Cody"

    def refusal(self):
        if self.pending:
            return "the previous switch is still being verified"
        if self.now - self.last < CONTROL_CONSTANTS["SwitchCooldown"]:
            return "cooldown"
        return self.blocked

    def press_view(self):
        """View pressed on the physical controller, which drives whatever character the game routes it to."""
        if self.routed != self.human():
            self.resync(self.routed)
            return
        why = self.refusal()
        if why:
            self.log.append("refused: " + why)
            return
        source = self.human()
        self.pending, self.attempt, self.requested, self.last = True, 1, self.now, self.now
        self.target = self.other(source)
        self.source = source
        if self.swap_works[0]:
            self.routed = self.target
        self.controlled = self.target

    def press_button(self):
        """Any gameplay press: evidence for the pending switch, or a re-sync when the routing disagrees."""
        if self.pending:
            elapsed = self.now - self.requested
            if self.routed == self.target:
                self.pending = False
                self.switches += 1
                return
            if elapsed > CONTROL_CONSTANTS["FailureEvidenceDelay"] and self.routed == self.source:
                if self.attempt == 1:
                    self.attempt, self.requested = 2, self.now
                    if self.swap_works[1]:
                        self.routed = self.target
                    return
                self.pending = False
                self.controlled = self.source
                self.log.append("refused: neither swap path moved the controller")
            return
        if self.routed != self.human():
            self.resync(self.routed)

    def resync(self, routed):
        self.controlled = routed
        self.log.append("input conflict: re-synced to " + routed)

    def tick(self, seconds):
        self.now += seconds
        if self.pending and self.now - self.requested >= CONTROL_CONSTANTS["VerifyWindow"]:
            self.pending = False
            self.switches += 1


class SwitchTests(unittest.TestCase):
    def test_view_is_the_switch_and_menu_is_left_alone(self):
        tick = body(CONTROL, "void TickControlled(")
        self.assertIn("if (ItoControl::Has(State.Down, ItoControl::ButtonView) && !ItoControl::Has(Previous, ItoControl::ButtonView))", tick)
        self.assertIn("ItoControl::RequestSwitch(Player)", tick)
        self.assertIn('if (Button == ButtonView)\n\t\t\tOutAction = n"ItoView";', body(CONTROL, "bool ModAction("))
        self.assertIn("Key=Gamepad_Special_Left", INPUT_INI)
        for script in (CONTROL, HOSE, ASSIST, BYPASS):
            self.assertNotIn("Gamepad_Special_Right", script, "Menu keeps the original pause")
            self.assertNotIn("GUIPauseMenu", script)
        self.assertIn('"ItTakesOne.SwitchCharacter", 1', CONFIG)

    def test_view_has_no_gameplay_mapping_in_the_original(self):
        if not (GAME_SCRIPTS / "Rice" / "MainMenu" / "MainMenu.as").is_file():
            self.skipTest("game not installed")
        users = []
        for path in GAME_SCRIPTS.rglob("*.as"):
            if "Gamepad_Special_Left" in path.read_text(encoding="utf-8", errors="replace"):
                users.append(path.relative_to(GAME_SCRIPTS).as_posix())
        self.assertTrue(users)
        self.assertTrue(all(user.startswith("Rice/") for user in users), f"View is only read by front-end widgets: {users}")

    def test_switch_uses_the_games_own_swap(self):
        request = body(CONTROL, "void RequestSwitch(")
        self.assertEqual(request.count('System::ExecuteConsoleCommand("Haze.SwapControllers")'), 1)
        self.assertIn("GameLobby.Debug_SwapControllers()", body(CONTROL, "void VerifySwitch("))
        for forbidden in ("SpawnActor", "AddLocalPlayer", "CreateLocal", "SetPlayerControllerID", "Save", "Checkpoint", "OpenLevel"):
            self.assertNotIn(forbidden, code_only(CONTROL))
        if (GAME_SCRIPTS / "Vino" / "Control" / "DebugControllerSwapCapability.as").is_file():
            original = read(GAME_SCRIPTS / "Vino" / "Control" / "DebugControllerSwapCapability.as")
            self.assertIn('System::ExecuteConsoleCommand("Haze.SwapControllers")', original)

    def test_both_directions_and_consecutive_switches(self):
        s = Switcher("Cody")
        seen = []
        for _ in range(5):
            s.press_view()
            s.tick(0.05)
            s.press_button()
            seen.append(s.human())
            s.tick(1.0)
        self.assertEqual(seen, ["May", "Cody", "May", "Cody", "May"])
        self.assertEqual(s.switches, 5)
        self.assertEqual(s.routed, s.human(), "one character receives the physical input")
        s2 = Switcher("May")
        s2.press_view()
        s2.tick(0.05)
        s2.press_button()
        self.assertEqual(s2.human(), "Cody")

    def test_spam_and_unsafe_moments_are_refused(self):
        s = Switcher()
        s.press_view()
        s.tick(0.1)
        s.press_view()
        self.assertEqual(s.human(), "May")
        self.assertIn("refused: the previous switch is still being verified", s.log)
        s.tick(2.0)
        for why in ("loading screen", "the game is paused", "a cutscene controls the players", "a character is dead or respawning",
                    "the human is in the middle of a hose launch"):
            s.blocked = why
            s.press_view()
            self.assertEqual(s.human(), "May")
            self.assertIn("refused: " + why, s.log)
        refusal = body(CONTROL, "FString SwitchRefusal(")
        for token in ("Game::IsInLoadingScreen()", "Gameplay::IsGamePaused()", "bIsControlledByCutscene", "GetActiveLevelSequenceActor()",
                      "IsPlayerDead(From) || IsPlayerDead(To)", '"(completing"', "SwitchCooldown", "bSwitchPending"):
            self.assertIn(token, refusal)
        self.assertIn('ItoLog::Warning("Control", "switch refused: " + Refusal)', body(CONTROL, "void RequestSwitch("))

    def test_a_swap_that_does_not_move_the_controller_falls_back_then_reverts(self):
        s = Switcher()
        s.swap_works = [False, True]
        s.press_view()
        s.tick(0.2)
        s.press_button()
        self.assertEqual(s.attempt, 2)
        s.tick(0.05)
        s.press_button()
        self.assertEqual((s.human(), s.pending), ("May", False))
        s = Switcher()
        s.swap_works = [False, False]
        s.press_view()
        s.tick(0.2)
        s.press_button()
        s.tick(0.2)
        s.press_button()
        self.assertEqual(s.human(), "Cody", "reverted, the controlled character never disagrees with the routing")
        self.assertIn("refused: neither swap path moved the controller", s.log)

    def test_routing_disagreement_is_resynced_from_physical_input(self):
        s = Switcher()
        s.routed = "May"
        s.press_button()
        self.assertEqual(s.human(), "May")
        resync = body(CONTROL, "void ResyncFromInput(")
        self.assertIn("const float OtherSeen = InputSeen(State, CharacterOf(Other));", resync)
        self.assertIn("if (Now() - OtherSeen > 0.1f || OtherSeen <= InputSeen(State, CharacterOf(Human)))", resync)
        self.assertIn("input conflict", resync)

    def test_the_character_receiving_game_actions_proves_the_switch(self):
        """Haze characters are not pawns: the evidence is which character's capabilities receive the game's actions."""
        self.assertNotIn("GetController(", code_only(CONTROL))
        verify = body(CONTROL, "void VerifySwitch(")
        self.assertIn("if (Routed == To || InputSeen(State, State.SwitchTo) > State.SwitchRequested)", verify)
        self.assertIn("InputSeen(State, State.SwitchFrom) > State.SwitchRequested + FailureEvidenceDelay", verify)
        report = body(CONTROL, "void ReportActions(")
        self.assertIn("((ModMask | NativeMask) & ~ItoControl::Bit(ItoControl::ButtonView)) != 0", report, "the held View press is not evidence")
        self.assertIn("ItoControl::PublishActions(Player, ModMask, NativeMask, KeyMask, bGameplay && ItoControl::ReceivesPhysicalInput(Player));", report)
        self.assertLess(body(CONTROL, "void TickActive(").index("ReportActions();"), body(CONTROL, "void TickActive(").index("TickControlled("),
                        "both characters report, whichever one is controlled")
        self.assertIn('if (!From.HasControl())', body(CONTROL, "FString SwitchRefusal("), "as DebugControllerSwapCapability")

    def test_solo_identity_is_separate_from_the_controlled_character(self):
        human = body(SOLO, "AHazePlayerCharacter GetHuman(")
        self.assertIn("ControlledCharacter()", human)
        self.assertIn("return GetIdentityHuman();", human)
        self.assertIn("ItoLobby::FindHumanForGameplay(Lobby)", body(SOLO, "AHazePlayerCharacter GetIdentityHuman("))
        track = body(SOLO, "void TrackLobby(")
        self.assertIn("ControlledCharacter = EHazePlayer::MAX;", track)
        self.assertIn("Solo.ControlledCharacter = Character;", body(CONTROL, "void Commit("))

    def test_camera_hud_companion_and_assists_follow_the_controlled_character(self):
        self.assertIn("if (!ItoSolo::IsHuman(Player))", body(VIEW, "EHazeNetworkActivation ShouldActivate("))
        activation = body(COMPANION, "EHazeNetworkActivation ShouldActivate(")
        self.assertIn("if (!ItoSolo::IsCompanion(Player) || Player.bIsControlledByCutscene)", activation)
        self.assertNotIn("GetActiveLevelSequenceActor", activation, "in-game sequences (vehicle sections) keep the companion protected")
        self.assertIn("if (!ItoSolo::IsHuman(Player))", body(HOSE, "EHazeNetworkActivation ShouldActivate("))
        self.assertIn("AddPlayerInvulnerability(Player, this)", body(COMPANION, "void OnActivated("))
        self.assertIn("RemovePlayerInvulnerability(Player, this)", body(COMPANION, "void OnDeactivated("))

    def test_registered_for_both_characters_and_gated(self):
        self.assertIn('AddCapability(n"ItoControlCapability");', added("Vino/Characters/PlayerCharacter.as"))
        self.assertIn("if (!ItoSolo::IsSessionActive())", body(CONTROL, "EHazeNetworkActivation ShouldActivate("))
        self.assertIn("default TickGroup = ECapabilityTickGroups::Input;", CONTROL)

    def test_no_per_frame_logging(self):
        buttons = body(CONTROL, "void ReportButtons(")
        self.assertLess(buttons.index("if (bNow == Has(State.Down, Button))\n\t\t\t\tcontinue;"), buttons.index("ItoLog::"))
        self.assertNotIn("ItoLog::", body(CONTROL, "void ReportActions("))
        publish = body(CONTROL, "void PublishRemote(")
        self.assertLess(publish.index("if (Pad.X == LastPad.X && Pad.Y == LastPad.Y)"), publish.index("\"D-pad released; \""), "the one-shot expiry aside, D-pad lines log changes only")


# ---------------------------------------------------------------- remote control

def stick_for(push, end_right, front):
    """Mirror of ItoHoseAim::StickFor."""
    side = (push[0] * end_right[0] + push[1] * end_right[1]) * (-1.0 if front else 1.0)
    return max(-1.0, min(1.0, side)), max(-1.0, min(1.0, push[2]))


def manual_push(pad, view_right):
    """Mirror of the D-pad branch of Steer: camera right on the flat plane, up/down as the vertical push."""
    length = math.hypot(view_right[0], view_right[1])
    return (view_right[0] / length * pad[0], view_right[1] / length * pad[0], pad[1])


class RemoteTests(unittest.TestCase):
    def test_four_directions(self):
        end_right = (0.0, 1.0, 0.0)
        view_right = (0.0, 1.0, 0.0)
        for front in (True, False):
            up = stick_for(manual_push((0.0, 1.0), view_right), end_right, front)
            down = stick_for(manual_push((0.0, -1.0), view_right), end_right, front)
            right = stick_for(manual_push((1.0, 0.0), view_right), end_right, front)
            left = stick_for(manual_push((-1.0, 0.0), view_right), end_right, front)
            self.assertEqual((up[1], down[1]), (1.0, -1.0), "positive stick Y raises the nozzle")
            self.assertEqual((up[0], down[0]), (0.0, 0.0))
            self.assertEqual(right[0], -left[0])
            self.assertNotEqual(right[0], 0.0)
            # The end's push direction for stick X: front -Right * X, back +Right * X; both move the tip toward camera right.
            world = -right[0] if front else right[0]
            self.assertGreater(world, 0.0)

    def test_dpad_reading_and_mapping(self):
        pad = body(CONTROL, "FVector2D PadOf(")
        for button, sign in (("Right", "Pad.X += 1.f"), ("Left", "Pad.X -= 1.f"), ("Up", "Pad.Y += 1.f"), ("Down", "Pad.Y -= 1.f")):
            self.assertIn(f"if (Has(Mask, Button{button}))\n\t\t\t{sign}", pad)
        actions = body(CONTROL, "bool ModAction(")
        for button in ("Up", "Down", "Left", "Right"):
            self.assertIn(f'if (Button == Button{button})\n\t\t\tOutAction = n"ItoDPad{button}";', actions)
            self.assertIn(f'ActionName="ItoDPad{button}",bShift=False,bCtrl=False,bAlt=False,bCmd=False,Key=Gamepad_DPad_{button},', INPUT_INI)
        manual = body(HOSE, "void SteerManually(")
        self.assertIn("AimPitch + Pad.Y * ManualPitchRate * DeltaTime", manual)
        self.assertIn("AimYaw += Pad.X * AimYawSign * ManualYawRate * DeltaTime;", manual)
        self.assertIn("Player.ViewRotation.RightVector", manual)

    def test_pressing_suspends_auto_and_releasing_holds_the_position(self):
        remote = body(HOSE, "void UpdateRemote(")
        self.assertIn("bManual = true;", remote)
        self.assertIn("ItoAssist::SetMode(Hose, EItoAssistMode::Manual", remote)
        self.assertIn('ItoAssist::NoteRemoteTarget(Hose, "Hose")', remote)
        self.assertIn("RiderOf(Hose, Exhaust) != Companion()", remote, "only an end the companion holds")
        steer = body(HOSE, "void Steer(")
        manual = steer[steer.index("if (IsKeptTask() || bManual || Task == EItoHoseTask::Vane || Task == EItoHoseTask::Feed)"):steer.index("FVector Start;")]
        self.assertIn("PinForward = Nozzle.ForwardVector;", body(HOSE, "void SteerManually("), "the released pad pins the aim reached")
        self.assertIn("(PinForward.Z - Nozzle.ForwardVector.Z) * PinGain", manual)
        self.assertNotIn("TargetPoint", manual, "no return to the previous automatic aim")
        self.assertIn("return;", manual)
        self.assertNotIn("bManual = false", body(HOSE, "void TrackRide("), "kept through entry and launch")

    def test_a_fresh_automatic_task_is_explicit(self):
        command = body(CONTROL, "void HandleCommand(")
        self.assertIn("ItoRecall::Request(ItoControl::DeviceName(Player), true)", command, "a tap is the recall; the hose adapter starts a fresh automatic task once the old one is gone")
        self.assertIn("ItoRecall::Request(ItoControl::DeviceName(Player), false)", command, "a hold only releases")
        self.assertIn("ItoAssist::RequestRelease()", body(RECALL, "bool Released("))
        native = body(CONTROL, "bool NativeAction(")
        self.assertTrue(native[native.index("else\n"):].startswith("else\n\t\t\tOutAction = ActionNames::MusicFlyingTightTurnLeft;"), "LB is the default command")
        self.assertIn("CVar_ItoCompanionCommandKey.GetInt() > 0 && ItoControl::Has(State.Down, ItoControl::ButtonCommand)", body(CONTROL, "void TickControlled("))
        self.assertIn('"ItTakesOne.CompanionCommandKey", 1', CONFIG)

    def test_every_command_press_gives_exactly_one_command(self):
        """Log 014: presses of 516, 666, 900 and 933 ms did nothing; a press is a tap until the hold time is reached."""
        hold = CONTROL_CONSTANTS["CommandHoldTime"]

        def press(seconds, step=1 / 60):
            pressed, handled, out, now = -1.0, False, [], 0.0
            while True:
                down = now < seconds
                if down:
                    if pressed < 0.0:
                        pressed, handled = now, False
                    if not handled and now - pressed >= hold:
                        handled = True
                        out.append("release")
                elif pressed >= 0.0:
                    if not handled:
                        out.append("auto")
                    pressed = -1.0
                    break
                now += step
            return out

        for seconds in (0.05, 0.2, 0.516, 0.666, 0.9, 0.933, 0.98):
            self.assertEqual(press(seconds), ["auto"], seconds)
        for seconds in (1.02, 1.5, 4.0):
            self.assertEqual(press(seconds), ["release"], seconds)
        self.assertNotIn("CommandTapTime", CONTROL)
        command = body(CONTROL, "void HandleCommand(")
        self.assertIn("if (bCommandHandled || Now - CommandPressed < ItoControl::CommandHoldTime)\n\t\t\t\treturn;", command)
        self.assertIn("if (bCommandHandled)\n\t\t\treturn;", command)
        self.assertNotIn("neither a tap", command)
        self.assertIn("ItoControl::Now()", command, "real time, not the capability's scaled DeltaTime")

    def test_dpad_is_left_to_the_game_without_a_mechanism(self):
        publish = body(CONTROL, "void PublishRemote(")
        self.assertNotIn("ConsumeAction", publish, "a held D-pad down must stay readable while it steers")
        self.assertIn('"D-pad left to the game: " + Unanswered', publish)
        self.assertIn("ItoAssist::RequestManual(ItoControl::DirectionName(Pad));", publish)
        self.assertIn("Now() - State.RemoteSeen < 0.5f", body(ASSIST, "bool HasRemoteTarget("))
        clear = body(ASSIST, "void Clear(")
        self.assertIn("State.RemoteMechanism = nullptr;", clear, "a released mechanism is not reported as steered")
        self.assertIn("State.RemoteSeen = -100.f;", clear)
        for widget_hook in ("OnKeyDown", "FKeyEvent", "OnPreviewKeyDown"):
            self.assertNotIn(widget_hook, CONTROL, "menus, pause and character select keep their D-pad")
        self.assertIn("!Player.bIsControlledByCutscene", publish)

    def test_human_keeps_every_normal_action(self):
        code = code_only(CONTROL)
        self.assertNotIn("ConsumeAction", code)
        self.assertNotIn("BlockCapabilities", code)

    def test_generic_adapters_never_forward_everything(self):
        stick = body(CONTROL, "FVector2D Stick(")
        self.assertIn("if (!ItoSolo::IsCompanion(Player) || CVar_ItoRemoteControl.GetInt() == 0)\n\t\t\treturn Original;", stick)
        self.assertIn("if (Pad.Size() < 0.1f)\n\t\t\treturn Original;", stick)
        piston = added("Cake/LevelSpecific/Shed/Vacuum/PushPistonCapability.as")
        self.assertIn('if (ItoSolo::IsCompanion(Player))\n\t\t\t\tInput = ItoControl::Stick(Player, Piston, "Piston", Input);', piston)
        valve = added("Vino/LevelSpecific/Garden/ValveTurnInteractionCapability.as")
        self.assertIn("if (ItoSolo::IsCompanion(PlayerOwner))", valve)
        self.assertIn("InteractionActor.InputType == EValveTurnInputType::Rotating", valve)

    def test_bypass_points_at_remote_control_instead_of_refusing(self):
        handle = body(BYPASS, "void HandleRequest(")
        self.assertLess(handle.index("HandOff(Refusals)"), handle.index("RemoteControl(Refusals)"))
        self.assertLess(handle.index("RemoteControl(Refusals)"), handle.index("JoinDoubleInteraction(Refusals)"))
        remote = body(BYPASS, "bool RemoteControl(")
        self.assertIn("ItoAssist::HasRemoteTarget()", remote)
        self.assertIn("return true;", remote)


class ValveTests(unittest.TestCase):
    """Mirror of ItoControl::ValveInput against the original GetInputValuesUsingStick rule."""

    @staticmethod
    def original_direction(previous, current, dt):
        right = (-math.sin(previous), math.cos(previous))
        forward = (math.cos(previous), math.sin(previous))
        direction = (math.cos(current), math.sin(current))
        dot = direction[0] * right[0] + direction[1] * right[1]
        valid = direction[0] * forward[0] + direction[1] * forward[1]
        alpha = 1.0 - min((1.0 / dt) / 60.0, 1.0)
        margin_max = 0.25 + (-0.9 - 0.25) * alpha * alpha
        if valid < margin_max or abs(dot) <= 1e-8 * 2:
            return "unchanged"
        if dot > dt:
            return "counter-clockwise"
        if dot < -dt:
            return "clockwise"
        return "unset"

    def test_right_turns_clockwise_left_counter_clockwise(self):
        rate = CONTROL_CONSTANTS["ValveTurnRate"]
        for dt in (1 / 30, 1 / 60, 1 / 120):
            for turn, expected in ((1.0, "clockwise"), (-1.0, "counter-clockwise")):
                angle = 0.3
                results = set()
                for _ in range(20):
                    previous = angle
                    angle -= turn * rate * dt
                    results.add(self.original_direction(previous, angle, dt))
                self.assertEqual(results, {expected}, (dt, turn))

    def test_script_matches_the_mirror(self):
        valve = body(CONTROL, "void ValveInput(")
        self.assertIn("State.ValveAngle -= Turn * ValveTurnRate * DeltaTime;", valve)
        self.assertIn("const float Turn = Pad.X > 0.f ? 1.f : -1.f;", valve)
        self.assertIn("InputDir = FVector(Turn, 0.f, 0.f);", valve, "keyboard rule: X > 0 is clockwise")
        self.assertIn("InputDir = FVector(Pad.X, Pad.Y, 0.f);", valve, "left/right and up/down valves take the direction")


# ---------------------------------------------------------------- held interactions

class HoldTests(unittest.TestCase):
    def test_only_what_was_held_at_the_switch_is_kept(self):
        self.assertIn("bWasHuman = true;", body(CONTROL, "void TickControlled("))
        self.assertIn("Kept = Held;", body(CONTROL, "void TickActive("))
        keep = body(CONTROL, "void KeepHolding(")
        self.assertIn("if (Kept == nullptr)\n\t\t\treturn;", keep)
        self.assertIn("if (Held != Kept)", keep)
        self.assertIn("EItoAssistMode::Hold", keep)
        self.assertNotIn("SetCapabilityActionState(ActionNames::Interact", CONTROL, "no forced button presses to keep holding")

    def test_follow_and_teleport_stay_away_from_a_held_interaction(self):
        tick = body(COMPANION, "void TickActive(")
        self.assertIn("if (bBusy || !CanReposition(Human))", tick)
        reposition = body(COMPANION, "bool CanReposition(")
        self.assertIn("Player.GetAttachParentActor() != nullptr", reposition)
        # Held double interactions and kept magnets both come through HeldMechanism.
        self.assertIn('ItoControl::HeldMechanism(Player, GetAttributeObject(n"DoubleInteraction")) != nullptr', reposition)
        self.assertIn("if (DoubleInteraction != nullptr)\n			return DoubleInteraction;", body(CONTROL, "UObject HeldMechanism("))

    def test_manual_release_uses_the_mechanisms_cancel_path(self):
        self.assertIn("ItoRecall::LeaveInteraction(Player, Held, Why)", body(CONTROL, "void Release("))
        release = body(RECALL, "bool LeaveInteraction(")
        self.assertIn("Double.CanPlayerCancelInteraction(Player)", release)
        self.assertIn("Double.CancelInteraction(Player);", release)
        self.assertIn("SetCapabilityActionState(ActionNames::Cancel, EHazeActionState::ActiveForOneFrame)", release)
        self.assertIn("if (ItoAssist::TakeReleaseRequest(Hose))", body(HOSE, "void UpdateTask("))

    def test_a_held_hose_end_is_taken_over_and_pinned(self):
        hold = body(HOSE, "bool StartHoldIfHeld(")
        self.assertIn("ItoHoseAim::HeldEnd(Other, Held, End)", hold)
        self.assertIn('ItoAssist::CurrentFamily() == "Hold"', hold)
        self.assertIn("EItoAssistMode::Hold", hold)
        self.assertIn("PinAtNozzle();", hold)
        self.assertIn("Hose.bItoAssistSteering = true;", hold)
        self.assertNotIn("OnFrontTriggerActivated", hold, "already mounted, never re-entered")
        tick = body(HOSE, "void TickActive(")
        self.assertLess(tick.index("StartHoldIfHeld()"), tick.index("LookForTask()"))

    def test_the_new_human_keeps_an_end_it_held_as_companion(self):
        finish = body(HOSE, "void FinishTask(")
        self.assertIn("const bool bCompanion = Other != nullptr && ItoSolo::IsCompanion(Other);", finish)
        self.assertIn('if (bCompanion && RiderOf(Finished, Exhaust) == Other)\n\t\t\tOther.SetCapabilityActionState(n"ThrownOffHose", EHazeActionState::Active);', finish)

    def test_lifecycle_edges(self):
        update = body(HOSE, "void UpdateTask(")
        self.assertIn("if (IsPlayerDead(Player) && !IsKeptTask())", update, "a held end survives the human's respawn")
        self.assertIn("if (Other.bIsControlledByCutscene || Player.bIsControlledByCutscene)", update)
        self.assertIn("if (Other == nullptr || IsPlayerDead(Other))", update)
        self.assertIn("if (!System::IsValid(State.Mechanism))", body(ASSIST, "bool IsBusy("), "an unloaded mechanism frees the lease")
        landing = body(HOSE, "void FinishLanding(")
        self.assertIn("ItoAssist::SetPhase(Hose, EItoAssistPhase::Holding, Where);", landing, "a ride on a held end keeps holding")
        keep = body(CONTROL, "void KeepHolding(")
        self.assertIn("HoldAbandonDistance", keep)


# ---------------------------------------------------------------- landing planner mirror

R, HH = 35.0, 88.0
G = 980.0 * 6.1
FORCE, SPEED, OFFSET = 4600.0, 1900.0, 300.0


class Box:
    def __init__(self, name, lo, hi):
        self.name, self.lo, self.hi = name, lo, hi


class Hit:
    def __init__(self, box, time, point, normal_z, start):
        self.box, self.time, self.point, self.normal_z, self.start = box, time, point, normal_z, start


class WorldGeometry:
    def __init__(self, boxes):
        self.boxes = boxes

    def _capsule_hits(self, p, box):
        dx = max(box.lo[0] - p[0], 0.0, p[0] - box.hi[0])
        dy = max(box.lo[1] - p[1], 0.0, p[1] - box.hi[1])
        bottom, top = p[2] + R, p[2] + 2 * HH - R
        dz = max(box.lo[2] - top, 0.0, bottom - box.hi[2])
        return dx * dx + dy * dy + dz * dz < R * R - 1e-6

    def _point_hits(self, p, box):
        return all(box.lo[i] <= p[i] <= box.hi[i] for i in range(3))

    def sweep(self, start, end, line=False, skip=()):
        """Mirror of Sweep: first contact along the segment, feet-based capsule or a line."""
        length = math.dist(start, end)
        steps = max(1, int(length / 4.0))
        previous = start
        for i in range(steps + 1):
            t = i / steps
            p = tuple(start[k] + (end[k] - start[k]) * t for k in range(3))
            for box in self.boxes:
                if box.name in skip:
                    continue
                if (self._point_hits(p, box) if line else self._capsule_hits(p, box)):
                    from_above = previous[2] >= box.hi[2] - 6.0 or (i == 0 and p[2] >= box.hi[2] - 6.0)
                    point = (p[0], p[1], box.hi[2]) if from_above else p
                    return Hit(box, t, point, 1.0 if from_above else 0.0, i == 0)
            previous = p
        return None


class OrientedWorld:
    """WorldGeometry over level_geometry.OrientedBox: the capsule as spheres along its axis, the floor normal from the box's
    up-facing side. Coarser than the engine's sweep; enough to tell a fence from an opening."""

    def __init__(self, boxes, step=8.0):
        self.boxes = boxes
        self.step = step
        self.aabb = [box.bounds() for box in boxes]

    def _up_axis(self, box):
        index = max(range(3), key=lambda j: abs(box.axes[j][2]))
        return index, (1.0 if box.axes[index][2] > 0 else -1.0)

    def _hits(self, p, box, line):
        if line:
            local = box.local(p)
            return all(abs(local[j]) <= box.extent[j] for j in range(3))
        for k in range(5):
            centre = (p[0], p[1], p[2] + R + (2 * HH - 2 * R) * k / 4)
            local = box.local(centre)
            nearest = [max(-box.extent[j], min(box.extent[j], local[j])) for j in range(3)]
            if sum((local[j] - nearest[j]) ** 2 for j in range(3)) < R * R - 1e-6:
                return True
        return False

    def sweep(self, start, end, line=False, skip=()):
        reach = 0.0 if line else R
        top = 0.0 if line else 2 * HH
        lo = (min(start[0], end[0]) - reach, min(start[1], end[1]) - reach, min(start[2], end[2]))
        hi = (max(start[0], end[0]) + reach, max(start[1], end[1]) + reach, max(start[2], end[2]) + top)
        near = [box for box, (blo, bhi) in zip(self.boxes, self.aabb) if box.name not in skip
                and all(blo[k] <= hi[k] and bhi[k] >= lo[k] for k in range(3))]
        if not near:
            return None
        steps = max(1, int(math.dist(start, end) / self.step))
        previous = start
        for i in range(steps + 1):
            t = i / steps
            p = tuple(start[k] + (end[k] - start[k]) * t for k in range(3))
            for box in near:
                if not self._hits(p, box, line):
                    continue
                index, sign = self._up_axis(box)
                above = box.local(previous)[index] * sign >= box.extent[index] - 6.0
                axis = box.axes[index]
                if above and abs(axis[2]) > 1e-6:
                    z = box.center[2] + (sign * box.extent[index] - (p[0] - box.center[0]) * axis[0] - (p[1] - box.center[1]) * axis[1]) / axis[2]
                    return Hit(box, t, (p[0], p[1], z), abs(axis[2]), i == 0)
                return Hit(box, t, p, 0.0, i == 0)
            previous = p
        return None


def point_at(start, direction, horizontal, vertical, t, gravity=G):
    return (start[0] + direction[0] * horizontal * t, start[1] + direction[1] * horizontal * t, start[2] + vertical * t - 0.5 * gravity * t * t)


def vertical_speed(sine, force=FORCE):
    v = sine * force
    return v + 1000.0 if v < 150.0 else v


def solve(needed, height, ceiling=75.0, force=FORCE, speed=SPEED, gravity=G, offset=OFFSET):
    """Mirror of ItoHoseAim::SolvePitch with the pitch ceiling."""
    tolerance = max(150.0, needed * 0.08)
    highest = min(75.0, ceiling)
    best = None
    for step in range(91):
        pitch = -15.0 + (highest + 15.0) * step / 90.0
        rad = math.radians(pitch)
        v = vertical_speed(math.sin(rad), force)
        disc = v * v - 2.0 * gravity * (height - offset * math.sin(rad))
        if disc < 0:
            continue
        predicted = offset * math.cos(rad) + speed * (v + math.sqrt(disc)) / gravity
        error = abs(predicted - needed)
        if best is not None and error >= best[0]:
            if best[0] <= tolerance:
                break
            continue
        best = (error, pitch, predicted)
    return best[1] if best is not None and best[0] <= tolerance else None


class Planner:
    """Mirror of PlanLanding and its helpers (ObjectiveFloor, IsCovered, ApproachOf, HasLandingRoom, FlightObstacle)."""
    C = HOSE_CONSTANTS

    def __init__(self, world, target, target_box, attach, ceiling=75.0, line_flight=False, force=FORCE, speed=SPEED, gravity=G, offset=OFFSET,
                 hose="hose"):
        self.w, self.target, self.target_box, self.attach, self.ceiling = world, target, target_box, attach, ceiling
        self.line_flight = line_flight
        self.force, self.speed, self.gravity, self.offset, self.hose = force, speed, gravity, offset, hose
        self.rejected = {"pitch": 0, "room": 0, "flight": 0, "unchecked": 0}
        self.why = ""
        self.last_flight = ""
        self.cells = []

    def objective_floor(self):
        b = self.target_box
        cx, cy = (b.lo[0] + b.hi[0]) / 2, (b.lo[1] + b.hi[1]) / 2
        cz = (b.lo[2] + b.hi[2]) / 2
        top = (cx, cy, cz + min((b.hi[2] - b.lo[2]) / 2, self.C["ObjectiveProbe"]) + self.C["FloorStep"])
        hit = self.w.sweep(top, (cx, cy, top[2] - 2 * (b.hi[2] - b.lo[2]) - 1750.0), line=True, skip=(self.target,))
        return ((cx, cy, hit.point[2]), hit.box.name) if hit else (None, "")

    def covered_by(self, goal):
        above = (goal[0], goal[1], goal[2] + self.C["StepUp"] + HH * 2)
        hit = self.w.sweep(above, (goal[0], goal[1], goal[2] - self.C["FloorStep"]), line=True)
        if hit and hit.box.name != self.target and hit.point[2] > goal[2] + self.C["FloorStep"]:
            return hit.box.name
        return ""

    def approach(self, goal, goal_floor):
        """Mirror of ApproachOf: 4-neighbour flood fill outward from the objective, floor probes and capsule steps."""
        c = self.C
        spacing, radius = c["StepSpacing"], c["ApproachRadius"]
        half = int(radius / spacing)
        side = 2 * half + 1
        slot, floor = {(half, half): 0}, {}
        cells, floors, walk, parent, grid = [goal], [goal_floor], [0.0], [-1], [(half, half)]
        self.no_floor = self.blocked = 0
        index = 0
        while index < len(cells):
            frm = cells[index]
            x, y = grid[index]
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if not (0 <= nx < side and 0 <= ny < side):
                    continue
                ox, oy = (nx - half) * spacing, (ny - half) * spacing
                state = slot.get((nx, ny), -1)
                if state >= 0 or state == -2 or math.hypot(ox, oy) > radius:
                    continue
                if state == -1:
                    top = (goal[0] + ox, goal[1] + oy, frm[2] + c["ReachHeight"] + c["StepUp"])
                    down = self.w.sweep(top, (top[0], top[1], frm[2] - c["DropHeight"]), skip=(self.target,))
                    if down is None or down.start or down.normal_z < c["WalkableNormalZ"]:
                        slot[(nx, ny)] = -2
                        self.no_floor += 1
                        continue
                    slot[(nx, ny)] = -3
                    floor[(nx, ny)] = (down.point[2], down.box.name)
                to = (goal[0] + ox, goal[1] + oy, floor[(nx, ny)][0])
                if frm[2] - to[2] > c["ReachHeight"] or to[2] - frm[2] > c["DropHeight"]:
                    continue
                rise = max(frm[2], to[2]) + c["StepUp"]
                if self.w.sweep((to[0], to[1], rise), (frm[0], frm[1], rise), skip=(self.target,)):
                    self.blocked += 1
                    continue
                slot[(nx, ny)] = len(cells)
                grid.append((nx, ny))
                cells.append(to)
                floors.append(floor[(nx, ny)][1])
                walk.append(walk[index] + spacing)
                parent.append(index)
            index += 1
        return cells, floors, walk, parent

    def route(self, cells, parent, index):
        """Mirror of RouteText: the cells where the walk turns."""
        turns, heading = [], None
        while parent[index] >= 0:
            nxt = parent[index]
            step = (cells[nxt][0] - cells[index][0], cells[nxt][1] - cells[index][1])
            length = math.hypot(*step)
            step = (step[0] / length, step[1] / length)
            if heading is not None and step[0] * heading[0] + step[1] * heading[1] < 0.5 and len(turns) < 4:
                turns.append(cells[index])
            heading, index = step, nxt
        return turns

    def has_room(self, land, along):
        side = (along[1], -along[0])
        m = self.C["LandingMargin"]
        for off in ((along[0] * m, along[1] * m), (-along[0] * m, -along[1] * m), (side[0] * m, side[1] * m), (-side[0] * m, -side[1] * m)):
            probe = (land[0] + off[0], land[1] + off[1], land[2])
            hit = self.w.sweep((probe[0], probe[1], probe[2] + self.C["StepUp"]), (probe[0], probe[1], probe[2] - 2 * self.C["FloorStep"]))
            if hit is None or hit.start or abs(hit.point[2] - land[2]) > self.C["FloorStep"] or hit.normal_z < self.C["WalkableNormalZ"]:
                return False
        return True

    def flight_obstacle(self, start, direction, vertical, land):
        distance = math.hypot(land[0] - start[0], land[1] - start[1])
        duration = distance / self.speed + 0.2
        previous, elapsed = start, 0.0
        while elapsed < duration:
            nxt = min(elapsed + self.C["FlightStep"], duration)
            point = point_at(start, direction, self.speed, vertical, nxt, self.gravity)
            hit = self.w.sweep(previous, point, line=self.line_flight, skip=(self.hose,))
            if hit and not (elapsed == 0.0 and hit.start):
                hit_time = elapsed + (nxt - elapsed) * hit.time
                descending = vertical - self.gravity * hit_time < 0
                miss = math.hypot(hit.point[0] - land[0], hit.point[1] - land[1])
                if descending and hit.normal_z >= self.C["WalkableNormalZ"] and miss <= 2 * self.C["LandingMargin"] and abs(hit.point[2] - land[2]) <= 2 * self.C["FloorStep"]:
                    feet = point_at(start, direction, self.speed, vertical, hit_time, self.gravity)
                    rise = max(hit.point[2], land[2]) + self.C["StepUp"]
                    between = self.w.sweep((feet[0], feet[1], rise), (land[0], land[1], rise), skip=(self.hose,))
                    return between.box.name if between else ""
                return hit.box.name
            previous, elapsed = point, nxt
        return ""

    def plan(self):
        goal, goal_floor = self.objective_floor()
        if goal is None:
            self.why = "no floor under the objective"
            return None
        cover = self.covered_by(goal)
        if cover:
            self.why = "covered by " + cover
            return None
        cells, floors, walk, parent = self.approach(goal, goal_floor)
        self.cells = cells
        flights = 0
        for index, land in enumerate(cells):
            flat = (land[0] - self.attach[0], land[1] - self.attach[1])
            dist = math.hypot(*flat)
            pitch = solve(dist, land[2] - self.attach[2], self.ceiling, self.force, self.speed, self.gravity, self.offset) if dist > 1e-3 else None
            if pitch is None:
                self.rejected["pitch"] += 1
                continue
            along = (flat[0] / dist, flat[1] / dist)
            if not self.has_room(land, along):
                self.rejected["room"] += 1
                continue
            if flights >= HOSE_INTS["FlightChecks"]:
                self.rejected["unchecked"] += 1
                continue
            flights += 1
            rad = math.radians(pitch)
            start = (self.attach[0] + along[0] * self.offset * math.cos(rad), self.attach[1] + along[1] * self.offset * math.cos(rad),
                     self.attach[2] + self.offset * math.sin(rad))
            obstacle = self.flight_obstacle(start, along, vertical_speed(math.sin(rad), self.force), land)
            if obstacle:
                self.rejected["flight"] += 1
                self.last_flight = obstacle
                continue
            return {"goal": goal, "land": land, "pitch": pitch, "floor": floors[index], "walk": walk[index], "turns": self.route(cells, parent, index),
                    "distance": math.hypot(land[0] - goal[0], land[1] - goal[1])}
        self.why = "no safe arrival"
        return None


def ground(*extra):
    """The hose stands on its own ledge; the arena floor starts 400 uu away, so the launch never grazes a floor."""
    return [Box("ledge", (-400.0, -400.0, -100.0), (300.0, 400.0, 0.0)), Box("hose", (-50.0, -50.0, 0.0), (50.0, 50.0, 60.0)),
            Box("arena", (700.0, -2000.0, -200.0), (5000.0, 2000.0, 0.0))] + list(extra)


ATTACH = (0.0, 0.0, 80.0)


class LandingPlannerTests(unittest.TestCase):
    def test_open_objective_is_landed_on_directly(self):
        button = Box("button", (2280.0, -60.0, 0.0), (2400.0, 60.0, 20.0))
        plan = Planner(WorldGeometry(ground(button)), "button", button, ATTACH).plan()
        self.assertIsNotNone(plan)
        self.assertLess(plan["distance"], 1.0, "a flat open button is its own landing point")
        self.assertEqual(plan["walk"], 0.0)

    def test_grate_protected_objective_is_refused_not_attempted(self):
        """BehindBossBottom stage 1 in log 011: the button sits inside a grate; the old landing trace hit the machine inside it."""
        base = Box("machine_base", (2250.0, -100.0, 0.0), (2450.0, 100.0, 60.0))
        button = Box("button", (2300.0, -50.0, 60.0), (2400.0, 50.0, 80.0))
        walls = [Box("grate_w", (2200.0, -150.0, 0.0), (2210.0, 150.0, 600.0)), Box("grate_e", (2490.0, -150.0, 0.0), (2500.0, 150.0, 600.0)),
                 Box("grate_n", (2200.0, 140.0, 0.0), (2500.0, 150.0, 600.0)), Box("grate_s", (2200.0, -150.0, 0.0), (2500.0, -140.0, 600.0))]
        roof = Box("grate_roof", (2200.0, -150.0, 240.0), (2500.0, 150.0, 250.0))
        planner = Planner(WorldGeometry(ground(base, button, roof, *walls)), "button", button, ATTACH)
        self.assertEqual(planner.objective_floor()[0][2], 60.0, "the objective's floor is the machine, found with the objective ignored")
        self.assertIsNone(planner.plan())
        self.assertEqual(planner.why, "covered by grate_roof", "landing on the grate above the objective is not reaching it")

        fenced = Planner(WorldGeometry(ground(base, button, *walls)), "button", button, ATTACH)
        self.assertIsNone(fenced.plan(), "a fence higher than the human's reach cuts every arrival off from the objective")
        self.assertEqual(len(fenced.cells), 1, "nothing outside the fence is walkable to the objective")
        self.assertGreater(fenced.no_floor + fenced.blocked, 0, "the fence shows up as cells refused")

        opened = [w for w in walls if w.name != "grate_w"]
        plan = Planner(WorldGeometry(ground(base, button, *opened)), "button", button, ATTACH).plan()
        self.assertIsNotNone(plan, "an opening toward the hose gives a safe arrival in front of it")
        self.assertLess(plan["land"][0], 2200.0)
        self.assertGreater(plan["distance"], 0.0, "arrival and objective are different points")

    def test_a_fence_on_the_straight_line_is_walked_around(self):
        """An arrival behind a fence's end is still reachable: the walk turns where the straight-line check refused it."""
        button = Box("button", (2700.0, 700.0, 0.0), (2800.0, 800.0, 20.0))
        fence = Box("fence", (2350.0, 250.0, 0.0), (2370.0, 2000.0, 1500.0))
        world = WorldGeometry(ground(button, fence))
        planner = Planner(world, "button", button, ATTACH)
        goal, floor = planner.objective_floor()
        cells, _, walk, parent = planner.approach(goal, floor)
        behind = min(range(len(cells)), key=lambda i: math.hypot(cells[i][0] - 2190.0, cells[i][1] - 590.0))
        self.assertLess(cells[behind][0], 2350.0, "a floor cell on the hose's side of the fence")
        self.assertGreater(cells[behind][1], 250.0, "level with the fence, not past its end")
        self.assertIsNotNone(world.sweep((cells[behind][0], cells[behind][1], 40.0), (goal[0], goal[1], 40.0), skip=("button",)),
                             "the old straight-line check refused it")
        self.assertGreater(walk[behind], math.dist(cells[behind][:2], goal[:2]) + 300.0, "the walk goes round the fence's end")
        self.assertTrue(planner.route(cells, parent, behind), "and turns")
        self.assertGreater(len(cells), 300)

    def test_a_touchdown_short_of_a_fence_is_not_an_arrival_behind_it(self):
        """The flight may touch the floor up to two landing margins early; on the wrong side of a fence it never arrives."""
        button = Box("button", (2700.0, 700.0, 0.0), (2800.0, 800.0, 20.0))
        fence = Box("fence", (2350.0, 250.0, 0.0), (2370.0, 2000.0, 1500.0))
        planner = Planner(WorldGeometry(ground(button, fence)), "button", button, ATTACH)
        land = (2430.0, 430.0, 0.0)
        flat = math.hypot(land[0], land[1])
        pitch = solve(flat, land[2] - ATTACH[2])
        rad = math.radians(pitch)
        along = (land[0] / flat, land[1] / flat)
        start = (along[0] * OFFSET * math.cos(rad), along[1] * OFFSET * math.cos(rad), ATTACH[2] + OFFSET * math.sin(rad))
        self.assertEqual(planner.flight_obstacle(start, along, vertical_speed(math.sin(rad)), land), "fence")
        plan = planner.plan()
        self.assertIsNotNone(plan, planner.why)
        self.assertGreater(plan["land"][0], 2370.0, "the arrival chosen is on the objective's side")
        self.assertGreater(planner.rejected["flight"], 0)
        flight = body(HOSE, "FString FlightObstacle(")
        self.assertIn('" between the touchdown at "', flight)
        self.assertIn("ItoHoseAim::PointAt(Start, Direction, Horizontal, Vertical, Gravity, HitTime)", flight)

    def test_landing_point_is_not_the_objective_on_a_narrow_pedestal(self):
        pedestal = Box("pedestal", (2320.0, -25.0, 0.0), (2370.0, 25.0, 60.0))
        button = Box("button", (2330.0, -15.0, 60.0), (2360.0, 15.0, 70.0))
        planner = Planner(WorldGeometry(ground(pedestal, button)), "button", button, ATTACH)
        plan = planner.plan()
        self.assertIsNotNone(plan)
        self.assertEqual(planner.objective_floor()[1], "pedestal")
        self.assertGreater(plan["distance"], 100.0)
        self.assertEqual(plan["land"][2], 0.0, "lands on the arena floor next to it")
        self.assertGreaterEqual(planner.rejected["room"], 1, "the pedestal top has no room for a short or long flight")

    def test_capsule_catches_what_a_line_misses(self):
        button = Box("button", (2280.0, -60.0, 0.0), (2400.0, 60.0, 20.0))
        probe = Planner(WorldGeometry(ground(button)), "button", button, ATTACH)
        plan = probe.plan()
        rad = math.radians(plan["pitch"])
        start = (ATTACH[0] + OFFSET * math.cos(rad), 0.0, ATTACH[2] + OFFSET * math.sin(rad))
        t = 0.45
        p = point_at(start, (1.0, 0.0), SPEED, vertical_speed(math.sin(rad)), t)
        beam = Box("beam", (p[0] - 20.0, -300.0, p[2] + 60.0), (p[0] + 20.0, 300.0, p[2] + 90.0))
        line = Planner(WorldGeometry(ground(button, beam)), "button", button, ATTACH, line_flight=True)
        self.assertIsNotNone(line.plan(), "a zero-width trace passes under the beam")
        capsule = Planner(WorldGeometry(ground(button, beam)), "button", button, ATTACH)
        result = capsule.plan()
        self.assertTrue(result is None or result["land"] != plan["land"], "the human's capsule hits the beam")
        self.assertIn("beam", capsule.last_flight)

    def test_a_grate_top_near_the_landing_is_an_obstacle_not_a_landing(self):
        """The old check accepted any blocking hit within 700 uu of the landing; the grate top 300 uu above it is not the floor."""
        button = Box("button", (2280.0, -60.0, 0.0), (2400.0, 60.0, 20.0))
        probe = Planner(WorldGeometry(ground(button)), "button", button, ATTACH).plan()
        rad = math.radians(probe["pitch"])
        start = (ATTACH[0] + OFFSET * math.cos(rad), 0.0, ATTACH[2] + OFFSET * math.sin(rad))
        v = vertical_speed(math.sin(rad))
        t = (v + math.sqrt(v * v + 2 * G * (start[2] - 300.0))) / G
        x = point_at(start, (1.0, 0.0), SPEED, v, t)[0]
        ledge = Box("grate_top", (x - 60.0, -400.0, 280.0), (x + 60.0, 400.0, 300.0))
        planner = Planner(WorldGeometry(ground(button, ledge)), "button", button, ATTACH)
        self.assertEqual(planner.flight_obstacle(start, (1.0, 0.0), v, probe["land"]), "grate_top")
        self.assertLess(abs(x - probe["land"][0]), HOSE_CONSTANTS["LandingRadius"] + 300.0)

    def test_pitch_ceiling_moves_the_landing_toward_the_hose(self):
        """Log 011: full raise held the nozzle at 39 degrees while the plan needed 45."""
        far = Box("far_button", (2420.0, -60.0, 0.0), (2540.0, 60.0, 20.0))
        free = Planner(WorldGeometry(ground(far)), "far_button", far, ATTACH).plan()
        limited = Planner(WorldGeometry(ground(far)), "far_button", far, ATTACH, ceiling=39.0).plan()
        self.assertGreater(free["pitch"], 39.0)
        self.assertEqual(free["distance"], 0.0)
        self.assertIsNotNone(limited)
        self.assertLessEqual(limited["pitch"], 39.0)
        self.assertLess(limited["land"][0], free["land"][0], "the reachable landing is on the hose side")

    def test_landing_success_needs_height_as_well(self):
        def success(miss, drop):
            return miss <= HOSE_CONSTANTS["LandingRadius"] and abs(drop) <= HOSE_CONSTANTS["LandingHeight"]

        self.assertTrue(success(300.0, 20.0))
        self.assertFalse(success(300.0, -400.0), "fell beside the platform")
        self.assertFalse(success(900.0, 0.0))

    def test_script_matches_the_mirror(self):
        plan = body(HOSE, "UItoLandingPlan PlanLanding(")
        order = [plan.index(token) for token in ("ObjectiveFloor(Target", "IsCovered(Plan.Goal, Target, Cover)", "ApproachOf(Plan.Goal, Target, GoalFloor)",
                                                  "ItoHoseAim::SolvePitch(", "HasLandingRoom(", "Flights >= FlightChecks", "FlightObstacle(")]
        self.assertEqual(order, sorted(order))
        self.assertIn("Ceiling)", plan)
        self.assertIn("Plan.Walk = Approach.Walk[Index];", plan)
        self.assertIn("Plan.Route = RouteText(Approach, Index);", plan)
        sweep = body(HOSE, "bool Sweep(")
        for token in ("Trace.InitWithMovementComponent(Movement)", "Trace.SetToCapsule(Player.CapsuleComponent.CapsuleRadius, Player.CapsuleComponent.CapsuleHalfHeight)",
                      "Trace.OverrideOriginOffset(FVector(0.f, 0.f, Player.CapsuleComponent.CapsuleHalfHeight))", "Trace.IgnoreActor(Player)"):
            self.assertIn(token, sweep)
        approach = body(HOSE, "UItoApproach ApproachOf(")
        for token in ("const int NX = X + (Direction == 0 ? 1 : (Direction == 1 ? -1 : 0));", "const int NY = Y + (Direction == 2 ? 1 : (Direction == 3 ? -1 : 0));",
                      "FVector Top = FVector(Goal.X + OffsetX, Goal.Y + OffsetY, From.Z + ReachHeight + StepUp);",
                      "Sweep(Top, FVector(Top.X, Top.Y, From.Z - DropHeight), false, Target, Down)",
                      "if (From.Z - To.Z > ReachHeight || To.Z - From.Z > DropHeight)", "const float Rise = FMath::Max(From.Z, To.Z) + StepUp;",
                      "Sweep(FVector(To.X, To.Y, Rise), FVector(From.X, From.Y, Rise), false, Target, Hit)", "Approach.Walk.Add(Approach.Walk[Next] + StepSpacing);",
                      "Time::GetRealTimeSeconds() - Approach.Created < ApproachLifetime"):
            self.assertIn(token, approach)
        cover = body(HOSE, "bool IsCovered(")
        self.assertIn("Goal.Z + StepUp + Player.CapsuleComponent.CapsuleHalfHeight * 2.f", cover)
        self.assertIn("!(Elapsed == 0.f && Hit.FHitResult.bStartPenetrating)", body(HOSE, "FString FlightObstacle("))
        self.assertIn("Plans.Find(Key, Plan) && Plan != nullptr && Time::GetRealTimeSeconds() - Plan.Created < PlanLifetime", body(HOSE, "UItoLandingPlan PlanFor("))
        self.assertIn("float PitchCeiling = 75.f", HOSE)
        self.assertIn("FMath::Min(MaxPitch, PitchCeiling)", body(HOSE, "bool SolvePitch("))
        ceiling = body(HOSE, "void WatchPitchCeiling(")
        for token in ("Hose.ItoAssistStick.Y < CeilingStick", "CeilingWatch < CeilingTime", "PitchCeilings.Add(NozzleKey(Hose, Exhaust), Pitch)", "Plans.Empty();",
                      "StageCandidate(Hose, false, Reason)"):
            self.assertIn(token, ceiling)
        for name in ("LaunchForce", "Grate", "BehindBoss", "84500", "83850", "ChickenWire", "Planks"):
            self.assertNotIn(name + " =", HOSE)
        for name in ("BehindBoss", "ChickenWire", "86449", "86448"):
            self.assertNotIn(name, code_only(HOSE), "the route comes from the level's geometry, not from this hose's name or coordinates")

    def test_rejections_and_arrival_are_reported_once_per_plan(self):
        plan_for = body(HOSE, "UItoLandingPlan PlanFor(")
        self.assertIn('ItoLog::Limited("hose:plan:" + Key + ":" + ItoLog::Location(Plan.Point) + Plan.Why, 30.f', plan_for)
        landing = body(HOSE, "UItoLandingPlan PlanLanding(")
        for token in ('" floor cells walkable to the objective within "', '" probes without floor, "', '" steps blocked); "', '" with a blocked flight"',
                      '" beyond the "', '"; arrival at "', '" uu via "'):
            self.assertIn(token, landing)
        finish = body(HOSE, "void FinishLanding(")
        self.assertIn('" uu from the objective " + Current.Row.Target', finish)
        self.assertIn('" (planned walk " + int(Current.Walk) + " uu)"', finish)
        self.assertIn('", then " + int(Stage.Walk) + " uu on foot via " + Stage.Route', body(HOSE, "FString StageText("))

    def test_effective_flight_is_compared_with_the_plan(self):
        ride = body(HOSE, "void TrackRide(")
        self.assertIn("LaunchFrom = Player.ActorLocation;", ride)
        self.assertIn("ApexZ = FMath::Max(ApexZ, Player.ActorLocation.Z);", ride)
        self.assertIn("GetAttributeVector(AttributeVectorNames::MovementDirection).DotProduct(Side)", ride)
        report = body(HOSE, "FString FlightReport(")
        self.assertIn("(planned ", report)
        self.assertIn('ItoLog::Info("HoseAssist", "effective flight: "', body(HOSE, "void FinishLanding("))


VACUUM = ["Shed/Vacuum/Vacuum_Geo", "Shed/Vacuum/Vacuum_BP", "Shed/Vacuum/Vacuum_Tower_Geo"]


@unittest.skipUnless((REAL_GAME / "Nuts" / "Content" / "Paks" / "pakchunk0-WindowsNoEditor.pak").is_file(), "game not installed")
class RealRouteTests(unittest.TestCase):
    """The planner mirror on the Vacuum level's own geometry (mesh bounds as boxes) and the hoses' own launch values.

    Video reference (Chapter 1 walkthrough, 16:46-17:40): May rides the front end on the stone slab and raises it almost
    vertical; Cody, in the back end, falls short against the crate's face until 17:26, lands on the plank deck by the
    horizontal blower at 17:32.5, walks along the cord to the button by 17:35.5 and pounds it at 17:36.5; sparks run down
    the cord at 17:37 and the floor fan's column carries May up at 17:39.5.
    """

    @classmethod
    def setUpClass(cls):
        import level_geometry
        import mechanism_catalog as mc
        import ue_assets
        paks = sorted((REAL_GAME / mc.PAK_DIR).glob("*.pak"))
        header, exports = ue_assets.read_asset(paks, "Nuts/Content/Maps/Shed/Vacuum/Vacuum_BP.umap")
        package = ue_assets.Package(header, exports)
        level = mc.analyze(package, "Nuts/Content/Maps/Shed/Vacuum/Vacuum_BP.umap", {})
        cls.ends = mc.hose_ends(package, level)
        cls.actors = level.actors
        cls.gravity = mc.player_gravity(REAL_GAME / "Nuts" / "Script")
        cls.button = cls.actors["BP_GroundPoundButton3_8"].location
        cls.boxes = level_geometry.boxes(REAL_GAME, VACUUM, cls.button, 3500.0)
        cls.world = OrientedWorld(cls.boxes)

    def hose(self, name):
        values = self.actors[name].values
        return float(values.get("LaunchForce", 2000.0)), float(values.get("LaunchMoveSpeed", 1700.0))

    def planner(self, hose, end, target, target_size=(50.0, 50.0, 20.0)):
        force, speed = self.hose(hose)
        attach = self.ends[hose][end][0]
        location = self.actors[target].location
        box = Box(target, tuple(location[k] - target_size[k] for k in range(3)), tuple(location[k] + target_size[k] for k in range(3)))
        return Planner(self.world, target, box, attach, force=force, speed=speed, gravity=self.gravity, hose=hose)

    def fence(self):
        return next(box for box in self.boxes if box.name == "ChickenWire_01_Sheet_Large_47")

    def test_the_fence_stands_between_the_hose_and_the_button(self):
        fence = self.fence()
        attach = self.ends["BP_VacuumHose_BehindBossBottom"]["Front"][0]
        sides = [fence.local((p[0], p[1], fence.center[2]))[0] for p in (attach, self.button)]
        self.assertLess(sides[0] * sides[1], 0.0, "hose and button are on opposite sides of the wire sheet")
        self.assertGreater(fence.bounds()[1][2] - self.button[2], 800.0, "too tall to fly over from the floor the hose lies on")

    def test_stage_one_arrives_on_the_deck_and_walks_round_the_fence(self):
        planner = self.planner("BP_VacuumHose_BehindBossBottom", "Front", "BP_GroundPoundButton3_8")
        plan = planner.plan()
        self.assertIsNotNone(plan, f"{planner.why}: {planner.rejected}, last obstacle {planner.last_flight}")
        self.assertGreater(plan["distance"], 800.0, "outside the 800 uu the old ring search covered")
        self.assertLess(abs(plan["land"][2] - plan["goal"][2]), HOSE_CONSTANTS["ReachHeight"], "the button's deck, not the floor below")
        self.assertIn("Planks", plan["floor"])
        self.assertLessEqual(plan["pitch"], 75.0)
        fence = self.fence()
        crossing = self.world.sweep((plan["land"][0], plan["land"][1], plan["land"][2] + 40.0), (plan["goal"][0], plan["goal"][1], plan["land"][2] + 40.0),
                                    skip=("BP_GroundPoundButton3_8",))
        self.assertIsNotNone(crossing, "the straight walk the old check required is blocked")
        self.assertIn(crossing.box.name, (fence.name, "Floor_Beam_01_Beam_160"), "by the wire sheet or the post holding its end")
        self.assertTrue(plan["turns"], "the walk goes round the end of the wire sheet")
        self.assertGreater(planner.rejected["flight"], 0, "arrivals behind the wire need a flight through it")

    def test_stage_zero_and_oil_pit_still_plan(self):
        for hose, end, target in (("BP_VacuumHose_BehindBossBottom", "Back", "PlayerTrigger_BehindBossButtonPlatform"),
                                  ("BP_VacuumHose_OilPit1", "Front", "PlayerTrigger_OilPitTop")):
            import level_geometry
            centre = self.actors[target].location
            planner = self.planner(hose, end, target)
            planner.w = OrientedWorld(level_geometry.boxes(REAL_GAME, VACUUM, centre, 3500.0))
            self.assertIsNotNone(planner.plan(), f"{hose} -> {target}: {planner.why} {planner.rejected} {planner.last_flight}")


# ---------------------------------------------------------------- input sources

def game_input_ini():
    import ue_assets
    pak = ue_assets.Pak(REAL_GAME / "Nuts" / "Content" / "Paks" / "pakchunk0-WindowsNoEditor.pak")
    try:
        text = pak.read("Nuts/Config/DefaultInput.ini").decode("utf-8", errors="replace")
    finally:
        pak.close()
    return ini_mappings(text)


def ini_mappings(text):
    mappings = {}
    for action, key in re.findall(r'\+ActionMappings=\(ActionName="(\w+)"[^)]*?Key=(\w+)', text):
        mappings.setdefault(key, set()).add(action)
    return mappings


def nozzle_run(pad_steps, limits=(-5.0, 70.0), dt=1 / 60, response=90.0):
    """Mirror of SteerManually + WatchManualLimit feeding the pin controller, on a nozzle whose pitch follows the stick at
    `response` degrees per second within the hose's physical `limits`. Returns the final pitch, the pin's pitch, limit reports."""
    c = HOSE_CONSTANTS
    pitch, aim, pin, target, reports = 0.0, 0.0, 0.0, False, []
    watch, watched, reported = 0.0, 0.0, False
    for pad_y, seconds in pad_steps:
        for _ in range(int(round(seconds / dt))):
            if abs(pad_y) > 0.1:
                if not target:
                    target, aim, watch, watched, reported = True, pitch, 0.0, pitch, False
                aim = max(-c["ManualPitchRange"], min(c["ManualPitchRange"], aim + pad_y * c["ManualPitchRate"] * dt))
                lead = (aim - pitch) * (1.0 if pad_y > 0 else -1.0)
                if lead < c["LimitLead"] or abs(pitch - watched) > 1.0:
                    watch, watched = 0.0, pitch
                else:
                    watch += dt
                    if watch >= c["LimitTime"]:
                        aim = pitch + (1.0 if pad_y > 0 else -1.0) * c["LimitLead"] * 0.5
                        if not reported:
                            reported = True
                            reports.append(round(pitch))
                pin = aim
            elif target:
                target, pin = False, pitch
            error = math.sin(math.radians(pin)) - math.sin(math.radians(pitch))
            stick = max(-1.0, min(1.0, error * c["PinGain"]))
            pitch = max(limits[0], min(limits[1], pitch + stick * response * dt))
    return pitch, pin, reports


class InputTests(unittest.TestCase):
    def test_mod_mappings_are_the_ones_the_game_lacks(self):
        mine = ini_mappings(INPUT_INI)
        self.assertEqual(mine, {"Gamepad_Special_Left": {"ItoView"}, "F7": {"ItoViewKey"}, "F6": {"ItoRecallKey"},
                                "F5": {"ItoReportKey"}, "F10": {"ItoMenuKey"}, "Gamepad_LeftThumbstick": {"ItoMenuChordLeft"}, "Gamepad_RightThumbstick": {"ItoMenuChordRight"},
                                "Gamepad_DPad_Up": {"ItoDPadUp"}, "Up": {"ItoDPadUpKey"}, "Gamepad_DPad_Down": {"ItoDPadDown"}, "Down": {"ItoDPadDownKey"},
                                "Gamepad_DPad_Left": {"ItoDPadLeft"}, "Left": {"ItoDPadLeftKey"}, "Gamepad_DPad_Right": {"ItoDPadRight"}, "Right": {"ItoDPadRightKey"}})
        self.assertTrue(INPUT_INI.lstrip().splitlines()[1].startswith("[/Script/Engine.InputSettings]"))
        self.assertNotIn("-ActionMappings", INPUT_INI, "only additions: the game's own mappings stay")
        read = body(CONTROL, "bool ModAction(") + body(CONTROL, "bool KeyAction(") + body(CONTROL, "FString MappingReport(")
        names = set(re.findall(r'n"(Ito\w+)"', read))
        configured = {action for actions in mine.values() for action in actions}
        self.assertEqual(names - {"ItoRecall", "ItoInfiniteJump"}, configured - {"ItoRecall", "ItoInfiniteJump"}, "the script reads exactly the configured actions")
        if not (REAL_GAME / "Nuts" / "Content" / "Paks" / "pakchunk0-WindowsNoEditor.pak").is_file():
            self.skipTest("game not installed")
        game = game_input_ini()
        for key in ("Gamepad_Special_Left", "Gamepad_DPad_Up", "Gamepad_DPad_Left", "Gamepad_DPad_Right", "F5", "F6", "F7", "F10", "Up", "Down", "Left", "Right"):
            self.assertNotIn(key, game, "no game action on these keys: they need the mod's mapping")
        self.assertFalse(any(action.startswith("Ito") for actions in game.values() for action in actions))
        self.assertEqual(game["Gamepad_Special_Right"], {"GUIPauseMenu"}, "Menu stays the game's pause")

    def test_native_actions_match_the_games_input_settings(self):
        native = body(CONTROL, "bool NativeAction(")
        self.assertIn("if (Button == ButtonDown)\n\t\t\tOutAction = ActionNames::MovementStrafeTurnAround;", native)
        self.assertIn("OutAction = ActionNames::MusicFlyingTightTurnLeft;", native)
        self.assertIn("OutAction = ActionNames::MusicFlyingTightTurnRight;", native)
        self.assertIn("OutAction = ActionNames::MovementSprintToggle;", native)
        if not (REAL_GAME / "Nuts" / "Content" / "Paks" / "pakchunk0-WindowsNoEditor.pak").is_file():
            self.skipTest("game not installed")
        mappings = game_input_ini()
        self.assertIn("MovementStrafeTurnAround", mappings["Gamepad_DPad_Down"])
        self.assertIn("MusicFlyingTightTurnLeft", mappings["Gamepad_LeftShoulder"])
        self.assertIn("MusicFlyingTightTurnRight", mappings["Gamepad_RightShoulder"])
        self.assertIn("MovementSprintToggle", mappings["Gamepad_LeftThumbstick"])

    def test_mappings_come_from_config_loaded_before_any_player(self):
        """Log 014: AddActionMapping at runtime reached nothing and raw key state stayed empty; both paths are gone."""
        code = code_only(CONTROL)
        for gone in ("AddActionMapping", "RemoveActionMapping", "IsInputKeyDown", "RawMask", "RawJump", "DeviceControllers", "SaveKeyMappings"):
            self.assertNotIn(gone, code)
        report = body(CONTROL, "FString MappingReport(")
        self.assertIn("Settings.GetActionMappingByName(Name, Mappings);", report)
        self.assertIn('Keys = "MISSING";', report)
        active = body(CONTROL, "void OnActivated(")
        self.assertIn("ItoControl::MappingReport(State.MissingMappings)", active)
        self.assertIn("ItTakesOne_100_P.pak was not mounted", active)
        self.assertIn("State.bMappingsReported = true;", active, "once per session, not per character")

    def test_the_mapping_pak_is_the_config_layer_the_engine_reads(self):
        import prepare_game
        import ue_assets
        self.assertTrue(prepare_game.INPUT_PAK.startswith("Nuts/Content/Paks/") and prepare_game.INPUT_PAK.endswith("_P.pak"))
        self.assertEqual(prepare_game.INPUT_CONFIG, "Nuts/Config/Windows/WindowsInput.ini")
        files = prepare_game.generated_files()
        self.assertEqual(list(files), [prepare_game.INPUT_PAK])
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / Path(prepare_game.INPUT_PAK).name
            path.write_bytes(files[prepare_game.INPUT_PAK])
            pak = ue_assets.Pak(path)
            try:
                self.assertEqual(list(pak.files), [prepare_game.INPUT_CONFIG])
                self.assertEqual(pak.read(prepare_game.INPUT_CONFIG), INPUT_INI.replace("\r\n", "\n").replace("\n", "\r\n").encode("ascii"))
            finally:
                pak.close()
        self.assertEqual(files, prepare_game.generated_files(), "deterministic, so the incremental update reuses it")
        if not (REAL_GAME / "Nuts" / "Content" / "Paks" / "pakchunk0-WindowsNoEditor.pak").is_file():
            self.skipTest("game not installed")
        original = ue_assets.Pak(REAL_GAME / "Nuts" / "Content" / "Paks" / "pakchunk0-WindowsNoEditor.pak")
        try:
            self.assertIn("Nuts/Config/Windows/WindowsEngine.ini", original.files, "the game ships the {PLATFORM}{TYPE}.ini layer")
            self.assertIn("Nuts/Config/DefaultInput.ini", original.files)
            self.assertNotIn(prepare_game.INPUT_CONFIG, original.files, "nothing of the game's is overridden")
        finally:
            original.close()

    def test_path_hash_matches_the_games_own_pak(self):
        import struct
        import ue_assets
        path = REAL_GAME / "Nuts" / "Content" / "Paks" / "pakchunk7-WindowsNoEditor.pak"
        if not path.is_file():
            self.skipTest("game not installed")
        pak = ue_assets.Pak(path)
        try:
            handle = pak.handle
            handle.seek(-221, 2)
            footer = handle.read(221)
            index_offset, index_size = struct.unpack_from("<qq", footer, 25)
            handle.seek(index_offset)
            index = handle.read(index_size)
            mount_length = struct.unpack_from("<i", index, 0)[0]
            mount = index[4:4 + mount_length].rstrip(b"\0").decode()
            seed = struct.unpack_from("<Q", index, 8 + mount_length)[0]
            offset, size = struct.unpack_from("<qq", index, 16 + mount_length + 4)
            handle.seek(offset)
            blob = handle.read(size)
            hashes = {struct.unpack_from("<i", blob, 4 + i * 12 + 8)[0]: struct.unpack_from("<Q", blob, 4 + i * 12)[0]
                      for i in range(struct.unpack_from("<i", blob, 0)[0])}
            prefix = mount.replace("../../../", "")
            checked = 0
            for name, location in list(pak.files.items())[:25]:
                self.assertEqual(ue_assets.path_hash(name[len(prefix):], seed), hashes[location], name)
                checked += 1
            self.assertEqual(checked, 25)
        finally:
            pak.close()

    def test_button_telemetry_comes_before_every_assist_gate(self):
        tick = body(CONTROL, "void TickControlled(")
        order = [tick.index(token) for token in ("ItoControl::ReportButtons(", "ItoControl::VerifySwitch()", "ItoControl::RequestSwitch(Player)",
                                                 "PublishRemote(Remote)", "HandleCommand(")]
        self.assertEqual(order, sorted(order))
        self.assertIn("ItoControl::ReportButtons(State, Player, Source, ItoControl::ModMaskOf(State, SourceCharacter), ItoControl::NativeMaskOf(State, SourceCharacter));", tick)
        buttons = body(CONTROL, "void ReportButtons(")
        self.assertNotIn("if (ItoAssist", buttons)
        self.assertIn('"keyboard" : "controller") + " while controlling "', buttons)
        self.assertIn('" released after " + int((Now() - State.PressedAt[Button]) * 1000.f) + " ms, read from "', buttons)
        self.assertIn("SourceName(Button, Mod, Native)", buttons)
        self.assertIn('"first " + ButtonName(Button) + " read from the mod\'s input mapping"', buttons)
        self.assertIn('"first " + ButtonName(Button) + " read from the game\'s own action"', buttons)
        source = body(CONTROL, "FString SourceName(")
        self.assertIn('"mod action " + Action.ToString() + " (prepared input config)"', source)
        self.assertIn('"game action " + Action.ToString()', source)

    def test_capability_lifecycle_and_silence_are_reported(self):
        self.assertIn('"control capability set up on "', body(CONTROL, "void Setup("))
        active = body(CONTROL, "void OnActivated(")
        for token in ("ItoControl::Routing()", "ItoControl::ControllerReport()", "ItoControl::NativeActionNames()", '"effective input mappings: "'):
            self.assertIn(token, active)
        self.assertIn('"control capability inactive on "', body(CONTROL, "void OnDeactivated("))
        silence = body(CONTROL, "void ReportSilence(")
        self.assertIn("State.bSilenceReported = true;", silence)
        self.assertIn("Now() - State.HumanSince < SilenceReport", silence)
        self.assertIn('"; mod mappings missing: " + State.MissingMappings', silence)
        self.assertEqual(CONTROL_CONSTANTS["SilenceReport"], 120.0)

    def test_original_controls_are_preserved(self):
        code = code_only(CONTROL)
        for forbidden in ("ConsumeAction", "BlockCapabilities", "SaveKeyMappings", "GUIPauseMenu", "Gamepad_Special_Right"):
            self.assertNotIn(forbidden, code)
        self.assertNotIn("Gamepad_Special_Right", INPUT_INI)
        self.assertNotIn("SetCapabilityActionState", code_only(body(CONTROL, "void TickControlled(")))


class ManualAimTests(unittest.TestCase):
    """The D-pad moves the aim the pin controller holds; the same controller and hose forces as the automatic aim."""

    def test_up_raises_past_sixty_degrees_and_down_lowers(self):
        pitch, pin, _ = nozzle_run([(1.0, 2.5)])
        self.assertGreater(pitch, 60.0, "held up keeps raising: the target moves, the hose follows")
        lowered, _, _ = nozzle_run([(1.0, 1.0), (-1.0, 0.6)])
        raised, _, _ = nozzle_run([(1.0, 1.0)])
        self.assertLess(lowered, raised)

    def test_release_keeps_the_pitch_reached(self):
        pitch, pin, _ = nozzle_run([(1.0, 0.8), (0.0, 2.0)])
        self.assertAlmostEqual(pin, pitch, delta=2.0, msg="pinned where the nozzle is, not where the aim had run to")
        held, _, _ = nozzle_run([(1.0, 0.8), (0.0, 0.0)])
        self.assertAlmostEqual(pitch, held, delta=3.0, msg="no drift after release")

    def test_a_physical_limit_is_found_reported_once_and_does_not_wind_up(self):
        pitch, _, reports = nozzle_run([(1.0, 4.0)], limits=(-5.0, 40.0))
        self.assertEqual(pitch, 40.0)
        self.assertEqual(reports, [40], "one report per press, at the stalled pitch")
        after, _, _ = nozzle_run([(1.0, 4.0), (-1.0, 0.6)], limits=(-5.0, 40.0))
        self.assertLess(after, 37.0, "the aim waited at the limit, so down answers at once instead of unwinding from 85")
        floor, _, low = nozzle_run([(-1.0, 3.0)], limits=(0.0, 70.0))
        self.assertEqual((floor, low), (0.0, [0]), "a hose lying on the floor: the lower limit at pitch 0 (log 014)")

    def test_left_and_right_follow_the_screen(self):
        manual = body(HOSE, "void SteerManually(")
        self.assertIn("AimYawSign = ScreenRight.DotProduct(FVector(-Facing.Y, Facing.X, 0.f)) >= 0.f ? 1.f : -1.f;", manual)
        for facing, screen_right in (((1.0, 0.0), (0.0, 1.0)), ((-1.0, 0.0), (0.0, 1.0)), ((0.0, 1.0), (-1.0, 0.0))):
            sign = 1.0 if screen_right[0] * -facing[1] + screen_right[1] * facing[0] >= 0 else -1.0
            yaw = math.atan2(facing[1], facing[0]) + math.radians(sign * 10.0)
            moved = (math.cos(yaw) - facing[0], math.sin(yaw) - facing[1])
            self.assertGreater(moved[0] * screen_right[0] + moved[1] * screen_right[1], 0.0, "right moves the tip to the screen's right")

    def test_requested_and_reached_are_logged(self):
        manual = body(HOSE, "void SteerManually(")
        self.assertIn('" nozzle asked for pitch " + int(AimPitch)', manual)
        self.assertIn('"; reached pitch " + int(Actual.Pitch)', manual)
        limit = body(HOSE, "void WatchManualLimit(")
        self.assertIn("if (bLimitReported)\n\t\t\treturn;", limit)
        self.assertIn('" limit here"', limit)
        steer = body(HOSE, "void Steer(")
        self.assertIn("RiderOf(Hose, Exhaust) == Companion()", steer[steer.index("if (IsKeptTask() || bManual || Task == EItoHoseTask::Vane || Task == EItoHoseTask::Feed)"):steer.index("FVector Start;")],
                      "the D-pad only moves an end the companion holds")


# ---------------------------------------------------------------- manual acquisition

class HoseSpot:
    def __init__(self, name, distance, height=0.0, steerable=True, rider=None, blocker=""):
        self.name, self.distance, self.height, self.steerable, self.rider, self.blocker = name, distance, height, steerable, rider, blocker


def manual_refusal(hose):
    """Mirror of UItoHoseAssistCapability::ManualRefusal."""
    if not hose.steerable:
        return "cannot be steered at its blowing end"
    if hose.rider == "human":
        return "has the human on its blowing end"
    if hose.rider:
        return "has its blowing end taken"
    if abs(hose.height) > HOSE_CONSTANTS["ManualHeight"]:
        return "is above or below the human"
    if hose.blocker:
        return "is behind " + hose.blocker
    return ""


def start_manual(hoses, busy="", companion=""):
    """Mirror of UItoHoseAssistCapability::StartManual: nearest steerable hose in reach and in sight, no catalog involved."""
    if busy:
        return "refuse", "the companion is busy with " + busy
    if companion:
        return "refuse", companion
    best, best_distance, nearest, nearest_distance = None, HOSE_CONSTANTS["ManualReach"], "", math.inf
    for hose in hoses:
        if hose.distance > HOSE_CONSTANTS["ManualReach"]:
            continue
        why = manual_refusal(hose)
        if why:
            if hose.distance < nearest_distance:
                nearest, nearest_distance = hose.name + " " + why, hose.distance
            continue
        if best is None or hose.distance < best_distance:
            best, best_distance = hose, hose.distance
    if best is None:
        return "refuse", ("nearest hose " + nearest) if nearest else "no hose within 3000 uu of the human"
    return "accept", best.name


class ManualRequests:
    """Mirror of ItoAssist::RequestManual / PendingManual / RefuseManual / AcceptManual / ExpireManualRequest."""

    def __init__(self):
        self.serial, self.pending, self.requested, self.refusals, self.now = 0, False, -100.0, [], 0.0

    def request(self):
        self.serial, self.pending, self.requested, self.refusals = self.serial + 1, True, self.now, []

    def expire(self):
        if not self.pending or self.now - self.requested < 0.5:
            return ""
        self.pending = False
        return "no compatible mechanism (" + ("; ".join(self.refusals) or "no adapter for a mechanism near the human") + ")"


class ManualAcquisitionTests(unittest.TestCase):
    def test_dpad_acquires_a_hose_with_no_automatic_assist_running(self):
        self.assertEqual(start_manual([HoseSpot("BehindBossBottom", 1796.0)]), ("accept", "BehindBossBottom"))
        tick = body(HOSE, "void TickActive(")
        self.assertLess(tick.index("StartManual();"), tick.index("LookForTask();"), "no scan, stage or catalog before the manual answer")
        self.assertIn("if (bNewManual)\n\t\t\t{\n\t\t\t\tStartManual();", tick)

    def test_invalid_destination_and_blocked_flight_do_not_matter(self):
        """Session 013: stage 1 had no safe landing and ChickenWire blocked the flight; the manual path never asks."""
        manual = body(HOSE, "void StartManual(") + body(HOSE, "FString ManualRefusal(") + body(HOSE, "bool IsInSight(")
        for automatic in ("StageCandidate", "PlanFor", "PlanLanding", "FlightObstacle", "ItoMechanisms::", "HasStages", "HasIntent", "ShouldAdapt", "Evaluate("):
            self.assertNotIn(automatic, manual)

    def test_a_free_hose_is_mounted_and_held_in_manual_mode(self):
        start = body(HOSE, "void StartManual(")
        self.assertIn('ItoAssist::Acquire(Best, "HoseManual"', start)
        self.assertIn("EItoAssistMode::Manual", start)
        for token in ("Task = EItoHoseTask::Hold;", "PinAtNozzle();", "MountCompanion();", 'ItoAssist::AcceptManual("Hose", Best,'):
            self.assertIn(token, start)
        self.assertLess(start.index("PinAtNozzle();"), start.index("MountCompanion();"), "held where it was until the D-pad moves it")
        self.assertIn("const EVacuumMountLocation End = ExhaustOf(Best);", start, "the companion takes the current air outlet")

    def test_walls_other_floors_and_taken_ends_are_refused(self):
        self.assertEqual(start_manual([HoseSpot("Behind", 900.0, blocker="Wall_3")]), ("refuse", "nearest hose Behind is behind Wall_3"))
        self.assertEqual(start_manual([HoseSpot("Upstairs", 900.0, height=1200.0)])[0], "refuse")
        self.assertIn("the human on its blowing end", start_manual([HoseSpot("Held", 300.0, rider="human")])[1])
        self.assertEqual(start_manual([HoseSpot("Far", 3500.0)]), ("refuse", "no hose within 3000 uu of the human"))
        self.assertEqual(start_manual([HoseSpot("Static", 500.0, steerable=False), HoseSpot("Free", 2500.0)]), ("accept", "Free"))
        self.assertEqual(start_manual([HoseSpot("A", 2000.0), HoseSpot("B", 1200.0)]), ("accept", "B"))
        self.assertEqual(start_manual([HoseSpot("A", 1000.0)], busy="HoseAssist"), ("refuse", "the companion is busy with HoseAssist"))
        sight = body(HOSE, "bool IsInSight(")
        self.assertIn("ETraceTypeQuery::Visibility", sight)
        self.assertIn("Hit.Location.Distance(Point) <= 150.f", sight)
        self.assertEqual((HOSE_CONSTANTS["ManualReach"], HOSE_CONSTANTS["ManualHeight"]), (3000.0, 800.0))

    def test_manual_wins_over_auto_and_is_never_replaced_by_it(self):
        take = body(HOSE, "void TakeOverManually(")
        self.assertIn("bManual = true;", take)
        self.assertIn("ItoAssist::SetMode(Hose, EItoAssistMode::Manual", take)
        tick = body(HOSE, "void TickActive(")
        self.assertIn("if (bNewManual)\n\t\t\tTakeOverManually();", tick)
        self.assertIn("if (IsPlayerDead(Player) || ItoAssist::IsBusy())\n\t\t\treturn;", body(HOSE, "void LookForTask("))
        ride = body(HOSE, "void TrackRide(")
        self.assertIn("if (IsKeptTask() || bManual)", ride, "a manual task is kept like a held end, not dropped at 3500 uu")
        self.assertIn("&& !bManual &&", body(HOSE, "void UpdateTask("), "the automatic timeout never ends a manual task")

    def test_an_unanswered_request_is_reported_once_and_the_input_left_to_the_game(self):
        r = ManualRequests()
        r.request()
        r.refusals.append("Hose: no hose within 3000 uu of the human")
        r.now = 0.3
        self.assertEqual(r.expire(), "")
        r.now = 0.6
        self.assertEqual(r.expire(), "no compatible mechanism (Hose: no hose within 3000 uu of the human)")
        self.assertEqual(r.expire(), "")
        expire = body(ASSIST, "FString ExpireManualRequest(")
        self.assertIn("Now() - State.ManualRequested < 0.5f", expire)
        self.assertIn("State.bManualPending = false;", expire)
        self.assertIn("State.bManualPending = false;", body(ASSIST, "void AcceptManual("))

    def test_each_request_is_answered_once_by_the_adapter(self):
        tick = body(HOSE, "void TickActive(")
        self.assertIn("const bool bNewManual = ManualRequest != 0 && ManualRequest != HandledManual;", tick)
        self.assertIn("HandledManual = ManualRequest;", tick)
        self.assertIn("State.ManualRequest += 1;", body(ASSIST, "void RequestManual("))


class CoopPreservationTests(unittest.TestCase):
    def test_new_patch_lines_are_gated_and_extension_only(self):
        for rel in ("Vino/LevelSpecific/Garden/ValveTurnInteractionCapability.as", "Cake/LevelSpecific/Shed/Vacuum/PushPistonCapability.as",
                    "Vino/Characters/PlayerCharacter.as"):
            diff = read(PATCHES / (rel + ".diff"))
            self.assertEqual(patcher.is_extension_only(diff), [], rel)
        self.assertIn("ItoSolo::IsCompanion(", added("Vino/LevelSpecific/Garden/ValveTurnInteractionCapability.as"))
        self.assertIn("ItoSolo::IsCompanion(", added("Cake/LevelSpecific/Shed/Vacuum/PushPistonCapability.as"))

    def test_settings_can_turn_every_feature_off(self):
        for name in ("SwitchCharacter", "RemoteControl", "CompanionCommandKey"):
            self.assertIn(f'"ItTakesOne.{name}"', CONFIG)
        self.assertIn("CVar_ItoSwitchCharacter.GetInt() != 0", body(CONTROL, "void TickControlled("))
        self.assertIn("CVar_ItoRemoteControl.GetInt() != 0", body(CONTROL, "void PublishRemote("))


if __name__ == "__main__":
    unittest.main()
