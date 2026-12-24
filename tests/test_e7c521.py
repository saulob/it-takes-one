"""E7C521 (follows K8F392): the companion rides the slackline monowheel while the human balances the marble on top, and throws on
the trapeze relay while the human catches on the catching trapeze. Rules run as the shipped AngelScript (as_subset); the monowheel
physics are the original UpdateMovement/UpdateBalanceLevel; facts come from the original scripts. Runtime is tested manually.
"""
import unittest

import as_subset as subset
from helpers import ROOT, patcher
from test_k8f392 import ENUMS, added, diff_of, original, patched, trapeze
from test_spaced_out_sidescroller import body, source

P = "Cake/LevelSpecific/PlayRoom/"
MONO = P + "GoldBerg/SlackLineMonoWheel.as"
MONO_CAP = P + "GoldBerg/SlackLineMonoWheelCapability.as"
BOARD_CAP = P + "GoldBerg/SlackLineBalanceBoardCapability.as"
TRAPEZE = P + "Circus/Trapeze/TrapezeActor.as"
SWING = P + "Circus/Trapeze/Capabilities/TrapezeSwingCapability.as"
LAUNCHER = P + "Circus/Trapeze/Capabilities/TrapezeMarbleCatchLauncherCapability.as"
THROW = P + "Circus/Trapeze/Capabilities/TrapezeMarbleThrowCapability.as"
COMPONENT = P + "Circus/Trapeze/TrapezeComponent.as"
PATCHES = (MONO, MONO_CAP, BOARD_CAP, TRAPEZE, SWING, LAUNCHER, THROW)

CIRCUS = source("ItoCircus.as")
COOP = source("ItoCoop.as")
CONTROL = source("ItoControl.as")
RULES, SCOPE = subset.load(CIRCUS, ["RideInput", "ThrowerRelayStep", "TrapezeStepName", "TrapezeStepNameFor", "MirrorSwing", "ThrowDue", "GrabDue", "InPhase"])


def ride(fps, length, balance=0.0, seconds=180.0):
    """ASlackLineWheel.UpdateMovement + UpdateBalanceLevel on the control side with the companion's input; 'end', 'fail' or
    'stalled'."""
    dt, velocity, distance, given = 1.0 / fps, 0.0, 0.0, False
    for _ in range(int(seconds * fps)):
        move = RULES["RideInput"](balance)
        if distance / length > 0.98:
            return "end"
        velocity += 650.0 * move * dt
        if abs(move) < 0.2:
            velocity += (0.0 - velocity) * dt * 3.0
        velocity = max(-400.0, min(400.0, velocity))
        distance = max(0.0, min(length, distance + velocity * dt))
        old = balance
        lift = max(0.0, min(0.06, old * dt * 1.3))
        pull = dt * -0.45
        scale = 0.75 * 1.0 * 1.2
        if abs(old) > 0.35:
            if old < -0.35 and move < 0:
                balance = old + (lift + move * 0.5 * dt + pull * 0.2) * scale
            elif old > 0.35 and move > 0:
                balance = old + (lift + move * 0.5 * dt + pull * 1.75) * scale
            else:
                balance = old + (lift + move * 2.0 * dt + pull) * scale
        else:
            balance = old + (lift + move * dt + pull) * scale
        balance = max(-1.0, min(1.0, balance))
        if balance in (1.0, -1.0):
            return "fail"
        if abs(move) > 0.01:
            given = True
        if not given:
            balance = 0.0
    return "stalled"


class MonowheelRideTests(unittest.TestCase):
    def test_the_physics_mirror_matches_the_original(self):
        text = original(MONO)
        for fact in ("float Acceleration = 650;", "float MaxSpeed = 400;", "float ConstantBalanceToAdd = DeltaTime * - 0.45f;",
                     "MinMovement = FMath::Clamp(MinMovement, 0, 0.06f);", "float MinMovement = OldBalanceLevel * DeltaTime * 1.3f;",
                     "if (ProgressPercent > 0.98f && !bShouldLerpToEnd)", "CurrentMoveInput = MovementInput;"):
            self.assertIn(fact, text)
        self.assertEqual((SCOPE["RideHold"], SCOPE["RideLift"]), (0.45, 1.3))

    def test_companion_rides_to_the_end_without_a_fall_at_any_frame_rate(self):
        for fps in (30, 60, 120, 144):
            for length in (2000.0, 6000.0, 12000.0):
                for start in (0.0, 0.3, -0.3, 0.6, -0.6):
                    self.assertEqual(ride(fps, length, start), "end", (fps, length, start))

    def test_input_drives_forward_and_leans_back_upright(self):
        self.assertAlmostEqual(RULES["RideInput"](0.0), 0.45)
        self.assertGreater(RULES["RideInput"](0.0), 0.2, "above the original stop threshold")
        self.assertLess(RULES["RideInput"](0.2), RULES["RideInput"](0.0))
        self.assertEqual(RULES["RideInput"](-1.0), 1.0)
        self.assertEqual(RULES["RideInput"](1.0), -1.0)

    def test_the_rider_input_goes_through_the_original_capability(self):
        cap = patched(MONO_CAP)
        self.assertIn("SlackLineMonoWheel.DesiredMovementInput(GetAttributeVector(AttributeVectorNames::MovementDirection).Y * -1);\n\t\tItoAutoRide();", cap)
        auto = body(cap, "void ItoAutoRide(")
        self.assertIn("!ItoSolo::IsCompanion(Player)", auto)
        self.assertIn("SlackLineMonoWheel.PlayerOnLine != Player", auto)
        self.assertIn("SlackLineMonoWheel.DesiredMovementInput(ItoCircus::RideInput(SlackLineMonoWheel.BalanceLevel));", auto)
        self.assertLess(auto.index("SlackLineMonoWheel.PlayerOnTop != Human"), auto.index("DesiredMovementInput(0.f)"),
                        "death, respawn or a human off the board: no input, the original Tick does not move without both players")

    def test_human_takes_the_board_first(self):
        mono = patched(MONO)
        self.assertIn('BalancingInteraction.DisableForPlayer(Game::GetMay(), n"Startup");', original(MONO))
        offer = body(mono, "void ItoOfferBoard(")
        self.assertIn('ItoCoop::HumanOf(this, "SlacklineBalance")', offer)
        self.assertIn('BalancingInteraction.EnableForPlayer(Human, n"Startup");', offer)
        self.assertIn('BalancingInteraction.Enable(n"NoBall");\n\t\tItoOfferBoard();', mono)
        balancing = body(mono, "void OnBalancingInteraction(")
        self.assertLess(balancing.index("ItoSeatCompanionOnBike(Player);"), balancing.index("AnimationData.bBothPlayersOn = true;"),
                        "the rider's AnimationData exists before the original handler reads it")
        seat = body(mono, "void ItoSeatCompanionOnBike(")
        self.assertIn("PlayerOnLine != nullptr", seat)
        self.assertIn("OnMonoWheelInteracted(MonowheelInteraction, Companion);", seat)
        self.assertIn('ItoCoop::EnterSeat(Companion, this, "monowheel rider", true);', seat)
        self.assertIn('ItoCoop::EnterSeat(Balancer, Companion, "balance board", true);', seat)

    def test_the_human_rider_path_is_unchanged(self):
        seat = body(patched(MONO), "void ItoSeatCompanionOnBoard(")
        self.assertIn("OnBalancingInteraction(BalancingInteraction, Companion);", seat)
        self.assertIn('ItoCoop::EnterSeat(Rider, this, "monowheel rider", true);', seat)
        self.assertIn("ItoSolo::IsHuman(Player)", body(COOP, "AHazePlayerCharacter CompanionFor("),
                      "a companion rider never seats the human on the board through this path")

    def test_switch_transfers_the_roles_without_a_generic_hold(self):
        ride_text = body(patched(MONO_CAP), "void ItoAutoRide(")
        balance_text = body(patched(BOARD_CAP), "void ItoAutoBalance(")
        self.assertIn('"balances the marble on the board",\n\t\t\t"rides "', ride_text)
        self.assertIn('" to the end of the slackline",\n\t\t\t"balances the marble on the board"', balance_text)
        self.assertIn("if (ItoVehicles::IsSeated(Player) || ItoGardenPlant::IsTransformed(Player))\n\t\t\treturn nullptr;", body(CONTROL, "UObject HeldMechanism("))
        self.assertIn("if (bAttached && Player.GetAttachParentActor() != Vehicle)", body(COOP, "FString SeatOf("))
        self.assertIn('Player.AttachToActor(Player.OtherPlayer, n"Totem", EAttachmentRule::SnapToTarget);', original(BOARD_CAP))


class TrapezeThrowerTests(unittest.TestCase):
    PARAMS = ("bCleared", "bEntered", "bAirborne", "bTowardDispenser", "bHumanHolds", "bHumanCatching", "bLocked", "bBothSwinging",
              "bCompanionHolds", "bCompanionOnThrower", "bHumanOnCatcher", "bReady")

    def at(self, **flags):
        return RULES["ThrowerRelayStep"](*(flags.get(name, False) for name in self.PARAMS))

    def test_twelve_steps_with_the_companion_throwing(self):
        events = [
            ("bReady", "MarbleReady"), ("bHumanOnCatcher", "HumanCarries"), ("bCompanionOnThrower", "HumanOnThrower"),
            ("bCompanionHolds", "CompanionSeated"), ("bBothSwinging", "BothSwinging"), ("bLocked", "PhaseLocked"),
            ("bAirborne", "HumanThrew"), ("bHumanCatching", "Catching"), ("bHumanHolds", "CompanionHolds"),
            ("bTowardDispenser", "DispenserThrow"), ("bEntered", "Receptacle"), ("bCleared", "Cleared")]
        flags, names = {}, []
        for event, expected in events:
            flags[event] = True
            if event == "bAirborne":
                flags["bCompanionHolds"] = False
            if event == "bHumanHolds":
                flags["bAirborne"] = flags["bHumanCatching"] = False
            if event == "bTowardDispenser":
                flags["bAirborne"], flags["bHumanHolds"] = True, False
            if event == "bEntered":
                flags["bAirborne"] = flags["bTowardDispenser"] = False
            step = self.at(**flags)
            self.assertEqual(step, trapeze(expected), (event, flags))
            names.append(RULES["TrapezeStepNameFor"](step, True))
        self.assertEqual([n.split(" ")[0] for n in names], [str(n) for n in range(1, 13)])
        self.assertEqual(names[6], "7 companion threw")
        self.assertEqual(names[8], "9 human holds the marble")

    def test_a_miss_returns_to_the_companion_on_its_trapeze(self):
        self.assertEqual(self.at(bAirborne=True, bCompanionOnThrower=True, bHumanOnCatcher=True), trapeze("HumanThrew"))
        self.assertEqual(self.at(bCompanionOnThrower=True, bHumanOnCatcher=True, bReady=True), trapeze("HumanOnThrower"))
        change = body(added(TRAPEZE), "void ItoChangeStep(")
        self.assertIn("bWasThrown && int(Step) < int(EItoTrapezeStep::HumanThrew)", change)

    def test_names_keep_the_human_thrower_relay(self):
        for step in range(13):
            self.assertEqual(RULES["TrapezeStepNameFor"](step, False), RULES["TrapezeStepName"](step))

    def test_swing_modes(self):
        mirror = RULES["MirrorSwing"]
        self.assertTrue(mirror(True, False, True), "K8F392 catcher waiting for the throw")
        self.assertFalse(mirror(True, True, True), "K8F392 catcher pumping to the dispenser")
        self.assertTrue(mirror(False, True, True), "thrower holding the marble follows the human catcher")
        self.assertFalse(mirror(False, False, True), "thrower pumps toward the marble on its platform")
        self.assertFalse(mirror(False, True, False))
        self.assertFalse(mirror(True, False, False))

    def test_throw_and_grab_windows(self):
        self.assertIn("return TrapezeActor.GetCurrentAmplitude() < 35.f;", original(THROW))
        self.assertEqual(SCOPE["ThrowAmplitude"], 35.0)
        due = RULES["ThrowDue"]
        self.assertTrue(due(36.0, True, True))
        self.assertFalse(due(34.0, True, True), "the original short throw")
        self.assertFalse(due(50.0, False, True), "out of phase")
        self.assertFalse(due(50.0, True, False), "the human does not swing")
        grab = RULES["GrabDue"]
        self.assertTrue(grab(False, True, False, True, False))
        self.assertFalse(grab(True, True, False, True, False))
        self.assertFalse(grab(False, False, False, True, False))
        self.assertFalse(grab(False, True, True, True, False))
        self.assertFalse(grab(False, True, False, False, False))
        self.assertFalse(grab(False, True, False, True, True))
        component = original(COMPONENT)
        self.assertIn("if(!MarbleActor.IsReadyForPickUp())", body(component, "bool ShouldReachForMarble("))
        self.assertIn("float Threshold = IsAirborne() ? ValidCatchDistance : CatchDistanceWhenResting;", original(P + "Circus/Trapeze/TrapezeMarbleActor.as"))

    def test_throw_through_the_original_capability(self):
        cap = patched(THROW)
        should = body(cap, "EHazeNetworkActivation ShouldActivate(")
        self.assertLess(should.index("if (ItoCompanionThrows())"), should.index("if(!WasActionStarted(ActionNames::WeaponFire))"))
        throws = body(cap, "bool ItoCompanionThrows(")
        for fact in ("!ItoSolo::IsCompanion(PlayerOwner)", "TrapezeActor.bIsCatchingEnd", "TrapezeInteractionComponent.PlayerCanThrowMarble()",
                     "Catcher.PlayerOnSwing != Human", "ItoCircus::ThrowDue(TrapezeActor.GetCurrentAmplitude(), bInPhase"):
            self.assertIn(fact, throws)

    def test_grab_and_catch_through_the_original_catch(self):
        launcher = patched(LAUNCHER)
        pre = body(launcher, "void PreTick(")
        self.assertLess(pre.index("ItoAutoGrab();"), pre.index("if(!Trapeze.bIsCatchingEnd)"))
        grab = body(launcher, "void ItoAutoGrab(")
        self.assertIn("Trapeze.bIsCatchingEnd", grab)
        self.assertIn("Marble.IsMarbleWithinReach(PlayerOwner)", grab)
        self.assertIn("TrapezeComponent.bStartCatching = true;", grab)
        self.assertIn("if(!TrapezeComponent.bStartCatching)", original(P + "Circus/Trapeze/Capabilities/TrapezeMarbleCatchCapability.as"))

    def test_the_companion_takes_the_original_marble_and_trapeze(self):
        actor = added(TRAPEZE)
        fetch = body(actor, "void ItoFetchMarble(")
        self.assertLess(fetch.index("Marble.InteractionComponent.StartActivating(Companion);"), fetch.index("Pickup.ForcePickUp(Marble);"))
        self.assertIn("Pickup.ForcePickUp(Marble);", fetch)
        seat = body(actor, "void ItoSeatCompanion(")
        self.assertIn("Trapeze.PickupInteractionComponent", seat)
        serve = body(actor, "void ItoServeThrower(")
        self.assertIn("ItoSeatCompanion(Companion, this);", serve)
        for gone in ("SpawnActor", "bTrapezeSectionCleared = true", "SetReadyForPickup", "bEnteredReceptacle ="):
            self.assertNotIn(gone, actor)

    def test_real_transfer_and_roles(self):
        actor = added(TRAPEZE)
        change = body(actor, "void ItoChangeStep(")
        self.assertIn("AHazePlayerCharacter Catcher = bItoReverse ? Human : Companion;", change)
        self.assertIn('ItoCircus::Confirm("trapeze marble " + Marble.Name.ToString() + " caught by " + ItoLog::PlayerName(Catcher)', change)
        tick = body(actor, "void ItoTick()")
        self.assertIn("const bool bHumanOnCatcher = ItoOnSwing(OtherTrapeze, Human);", tick)
        self.assertIn("bItoReverse = bHumanOnCatcher;", tick)
        self.assertNotIn("the relay needs the human to carry", actor, "the human on the catching trapeze is no longer a block")

    def test_switch_death_and_respawn(self):
        actor = added(TRAPEZE)
        tick = body(actor, "void ItoTick()")
        self.assertIn("if (ItoPart != nullptr && ItoPart != Companion)\n\t\t\tItoRestart(", tick)
        self.assertIn('ItoEnd("the human neither carries the marble nor swings");', tick)
        end = body(actor, "void ItoEnd(")
        for reset in ("bItoReverse = false;", "ItoSeat = nullptr;", "ItoPart = nullptr;"):
            self.assertIn(reset, end)
        self.assertIn("ItoCoop::LeaveSeat(PlayerCharacter, this);", actor)
        self.assertIn("bool ItoHumanLeftTrapezes() const", added(SWING))


class SoloGateTests(unittest.TestCase):
    def test_patches_are_extensions_and_apply(self):
        for rel in PATCHES:
            self.assertEqual(patcher.is_extension_only(diff_of(rel)), [], rel)
            patched(rel)

    def test_no_dependency_on_automatic_companion_smart_follow_or_cheats(self):
        for rel in PATCHES:
            code = added(rel)
            for gone in ("ItoConfig::", "SmartFollow", "ItoCheats", "ItoAssist::", "Recall", "CompanionFor(this", "KillPlayer", "DeathVolume"):
                self.assertNotIn(gone, code, (rel, gone))
        self.assertIn("CompanionFor(Mechanism, Player, Family, Note, false)", body(COOP, "AHazePlayerCharacter CompanionPartFor("))

    def test_coop_keeps_the_original_paths(self):
        self.assertIn("!ItoSolo::IsCompanion(PlayerOwner)", body(patched(THROW), "bool ItoCompanionThrows("))
        self.assertIn("!ItoSolo::IsCompanion(PlayerOwner)", body(patched(LAUNCHER), "void ItoAutoGrab("))
        self.assertIn("!ItoSolo::IsCompanion(Player)", body(patched(MONO_CAP), "void ItoAutoRide("))
        self.assertIn("ItoCoop::HumanOf(this", body(patched(MONO), "void ItoOfferBoard("))
        self.assertIn("!ItoSolo::IsHuman(Player) || !ItoSolo::ShouldAdapt(Mechanism, Family)", body(COOP, "AHazePlayerCharacter CompanionFor("))


if __name__ == "__main__":
    unittest.main()
