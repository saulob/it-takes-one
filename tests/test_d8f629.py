"""D8F629: the Dino Land softlock after the Pteranodon crash (log 048) and Infinite Spinner Flight (report ITO-4B7SPY for the
companion). Rules run as the shipped AngelScript (as_subset); facts come from the cooked Dinoland level, the original scripts, the
game's input config and log 048 when present. Runtime is tested manually.
"""
import re
import unittest

import as_subset as subset
from helpers import REAL_GAME, ROOT, patcher
from test_j8e364 import coords, session_log
from test_spaced_out_sidescroller import body, source

import mechanism_catalog as mc
import prepare_game
import script_lint
import ue_assets

PATCHES = ROOT / "mod" / "patches"
PAKS = REAL_GAME / "Nuts" / "Content" / "Paks"
DINOLAND = "Nuts/Content/Maps/PlayRoom/Goldberg/Goldberg_Dinoland_BP"
G = "Cake/LevelSpecific/PlayRoom/GoldBerg/"
DINO = G + "HeadButtingDino.as"
CONTROLLER = G + "HeadButtingDinoControllerCapability.as"
CRANE = G + "Dino/DinoCrane.as"
SPINNER = "Cake/LevelSpecific/Hopscotch/FidgetSpinnerAbilityCapability.as"
# The Dinoland streaming level sits 50000 uu below the world positions the log reports.
LEVEL_OFFSET_Z = 50000.0

COOP = source("ItoCoop.as")
RECALL = source("ItoRecall.as")
VEHICLES = source("ItoVehicles.as")
COMPANION = source("ItoCompanionCapability.as")
MONITOR = source("ItoPlayerMonitorCapability.as")
FLIGHT = source("ItoSpinnerFlight.as")
CONFIG = source("ItoConfig.as")
CHEATS = source("ItoCheatsCapability.as")
HOPSCOTCH = source("ItoHopscotch.as")
CONTEXT = source("ItoContext.as")
HUD = source("ItoHud.as")
TEMPLATE = (ROOT / "mod" / "templates" / "ItoBuildConfig.as.in").read_text(encoding="utf-8")

ENUMS = subset.enums(COOP, RECALL, FLIGHT, HOPSCOTCH)
SEAT, _ = subset.load(COOP, ["RetiredSeatStep"], ENUMS)
RIDE, _ = subset.load(RECALL, ["SeatedRule"], ENUMS)
LIFT, _ = subset.load(FLIGHT, ["Applies", "LiftFor", "VerticalSpeed"], ENUMS)
CROSSING, _ = subset.load(HOPSCOTCH, ["TraversalStep"], ENUMS)
FLIGHT_LIMITS = subset.constants(FLIGHT)
HOP_LIMITS = subset.constants(HOPSCOTCH)


def diff_of(rel):
    return (PATCHES / (rel + ".diff")).read_text(encoding="utf-8")


def added(rel):
    return "\n".join(line for hunk in patcher.parse(diff_of(rel)) for line in hunk.added)


def removed(rel):
    return [line for hunk in patcher.parse(diff_of(rel)) for line in hunk.removed]


def original(rel):
    path = REAL_GAME / "Nuts" / "Script" / rel
    if not path.exists():
        raise unittest.SkipTest("game scripts not installed")
    text, _ = patcher.decode_script(path.read_bytes())
    return text


def patched(rel):
    return patcher.apply(original(rel), diff_of(rel))


_DINOLAND = {}


def dinoland():
    if not PAKS.is_dir():
        raise unittest.SkipTest("game paks not installed")
    if not _DINOLAND:
        pkg = ue_assets.Package(*ue_assets.read_asset(sorted(PAKS.glob("*.pak")), DINOLAND + ".umap"))
        _DINOLAND["script"] = mc.LevelScript(pkg, "Goldberg_Dinoland_BP")
        _DINOLAND["level"] = mc.analyze(pkg, DINOLAND + ".umap", {})
    return _DINOLAND["script"], _DINOLAND["level"]


def effects(name_part):
    script, _ = dinoland()
    names = [name for name in script.functions if name_part in name and not name.startswith("ExecuteUbergraph")]
    if len(names) != 1:
        raise AssertionError(f"{name_part}: {names}")
    return {(effect.target, effect.member, effect.value) for effect in script.effects(names[0])}


def event(lines, number):
    return next(line for line in lines if f"#{number} " in line)


def seat(name):
    return ENUMS["EItoRetiredSeat::" + name]


def ride(name):
    return ENUMS["EItoSeatedRecall::" + name]


def lift(name):
    return ENUMS["EItoSpinnerLift::" + name]


def input_bindings():
    pak_path = PAKS / "pakchunk0-WindowsNoEditor.pak"
    if not pak_path.is_file():
        raise unittest.SkipTest("game paks not installed")
    pak = ue_assets.Pak(pak_path)
    try:
        text = pak.read("Nuts/Config/DefaultInput.ini").decode("utf-8", errors="replace")
    finally:
        pak.close()
    bindings = {}
    for action, key in re.findall(r'\+ActionMappings=\(ActionName="(\w+)"[^)]*?Key=(\w+)', text):
        bindings.setdefault(action, set()).add(key)
    return bindings


# ---------------------------------------------------------------- Dino Land softlock (log 048)

class Log048SoftlockTests(unittest.TestCase):
    def test_the_respawn_was_pulled_back_by_the_stale_dino_attachment(self):
        lines = session_log("048")
        self.assertIn("EV_PlayRoom_DinoLand_PteranodonCrash_2", event(lines, "04609"))
        died = coords(event(lines, "04621"))
        respawned = coords(event(lines, "04626"))
        moved = event(lines, "04627")
        self.assertIn("[Teleport]", moved)
        self.assertEqual(coords(moved.split(" to ")[0]).Distance(respawned), 0.0)
        self.assertEqual(coords(moved.split(" to ")[1]).Distance(died), 0.0, "the respawn snapped back to the hidden dino")
        self.assertIn("the player is attached", event(lines, "04628"))
        self.assertIn("slam dino rider of BP_HeadbuttingDino_C 'BP_HeadbuttingDino_8'", event(lines, "04622"))
        _, level = dinoland()
        x, y, z = level.actors["Checkpoint_1"].location
        self.assertLess(subset.Vector(x, y, z + LEVEL_OFFSET_Z).Distance(respawned), 5.0, "May respawned at the level's Checkpoint_1")

    def test_the_jump_was_not_a_mod_teleport(self):
        jumps = body(MONITOR, "void LogJumps(")
        self.assertIn("!ItoLog::WasModTeleport(Player, 1.f)", jumps)
        self.assertIn("it follows its attachment to", jumps, "the next report names the attachment as the origin")

    def test_the_level_releases_the_rider_through_force_jumpoff_then_retires_the_dino(self):
        trigger = effects("BndEvt__ActorTrigger_1_")
        self.assertIn(("BP_HeadbuttingDino_8", "SetMovementEnabled", False), trigger)
        self.assertIn(("BP_HeadbuttingDino_8", "ForceJumpoff", None), trigger)
        self.assertIn(("BP_HeadbuttingDino_8", "SetActorHiddenInGame", True), trigger)
        respawn = effects("BndEvt__Checkpoint_1_")
        self.assertIn(("Checkpoint_1", "K2_GetActorLocation", None), respawn)

    def test_the_original_jump_off_detaches_only_through_the_rider_capability(self):
        dino = original(DINO)
        self.assertIn('RidingPlayer.SetCapabilityActionState(n"JumpOffHeadbuttingDino", EHazeActionState::Active);', body(dino, "void ForceJumpoff("))
        jump_off = body(dino, "void JumpOff(")
        self.assertIn('RidingPlayer.SetCapabilityAttributeObject(n"HeadbuttingDino", nullptr);', jump_off)
        self.assertIn("RidingPlayer.DetachFromActor(EDetachmentRule::KeepWorld);", jump_off)
        self.assertIn("RidingPlayer.AttachToComponent(Body", body(dino, "void SnapPlayerToDino("))
        controller = original(CONTROLLER)
        self.assertIn('IsActioning(n"JumpOffHeadbuttingDino")', body(controller, "EHazeNetworkDeactivation ShouldDeactivate("))
        self.assertIn("ControlledDino.JumpOff();", body(controller, "void OnDeactivated("))
        self.assertIn('default CapabilityTags.Add(n"RidingHeadbuttingDino");', controller)


class RetiredDinoReleaseTests(unittest.TestCase):
    def test_retired_seat_rule(self):
        step = SEAT["RetiredSeatStep"]
        self.assertEqual(step(False, True, True, False), seat("Keep"), "co-op keeps the original flow")
        self.assertEqual(step(True, False, True, True), seat("Keep"), "a dino in play keeps its rider")
        self.assertEqual(step(True, True, False, False), seat("Keep"), "nothing to release once detached")
        self.assertEqual(step(True, True, True, True), seat("OriginalJumpOff"))
        self.assertEqual(step(True, True, True, False), seat("Detach"))

    def test_release_goes_through_the_original_paths_only(self):
        dino = patched(DINO)
        self.assertIn("ItoReleaseRetiredRider();", body(dino, "void Tick("))
        release = body(dino, "void ItoReleaseRetiredRider(")
        self.assertIn("DisableMovement && ItoCoop::IsRetired(this)", release)
        self.assertIn('RidingPlayer.IsAnyCapabilityActive(n"RidingHeadbuttingDino")', release)
        self.assertIn("ItoSolo::IsSessionActive()", release)
        self.assertIn("RidingPlayer.GetAttachParentActor() == this", release)
        self.assertIn("ForceJumpoff();", release)
        self.assertIn("JumpOff();", release)
        self.assertIn("ItoCoop::LeaveSeat(RidingPlayer, this);", release)
        for token in ("Teleport", "SetActorLocation", "KillPlayer", "ProgressPoint", "Save", "InfiniteHealth", "CanDie", "SetActorEnableCollision"):
            self.assertNotIn(token, release, token)
        self.assertNotIn("return", release.split("const EItoRetiredSeat Step")[0].replace("if (RidingPlayer == nullptr)\n\t\t\treturn;", ""),
                         "a dead or respawning rider is released too, so the respawn no longer snaps back")
        self.assertEqual(removed(DINO), [], "extension-only patch")

    def test_transitions_are_logged_once(self):
        release = body(patched(DINO), "void ItoReleaseRetiredRider(")
        self.assertEqual(release.count("ItoLog::Info(") + release.count("ItoLog::Warning("), 2)
        self.assertIn("if (!bItoReleasing)", release)
        self.assertIn("if (bItoReleasing && !bAttached)", release)
        self.assertIn("after the level retired it (stopped and hidden)", release)
        self.assertIn("movement and collision are the player's again", release)

    def test_the_seat_registry_only_clears_its_own_vehicle(self):
        leave = body(COOP, "void LeaveSeat(")
        self.assertIn("if (Vehicle != nullptr && Vehicle != (Player.IsCody() ? State.CodyVehicle : State.MayVehicle))", leave)
        self.assertIn("return Vehicle != nullptr && Vehicle.bHidden;", body(COOP, "bool IsRetired("))

    def test_the_crane_and_its_rider_are_untouched(self):
        self.assertNotIn("ItoReleaseRetiredRider", patched(CRANE))
        self.assertNotIn("DinoCrane", body(patched(DINO), "void ItoReleaseRetiredRider("))


class RecallSeatTests(unittest.TestCase):
    def test_log_048_reported_a_shared_ride_for_two_different_mounts(self):
        lines = session_log("048")
        for request, done in (("04965", "04966"), ("04969", "04970"), ("04974", "04975")):
            self.assertIn("recall requested", event(lines, request))
            line = event(lines, done)
            self.assertIn("the companion rides with the human (Cody long-neck dino rider of BP_DinoCrane_C 'BP_DinoCrane_2' ", line)
        seats = [line for line in lines if "vehicle_seats" in line or "slam dino rider of" in line and "[Report]" in line]
        self.assertTrue(any("BP_HeadbuttingDino_8" in line for line in seats), "the human sat on the other dino")
        rule = RIDE["SeatedRule"]
        self.assertEqual(rule(True, True, False, True), ride("StaleSeat"), "the hidden slam dino: wait for its release")
        self.assertEqual(rule(True, True, False, False), ride("SeparateVehicles"), "never reported as a shared ride")

    def test_seated_rule(self):
        rule = RIDE["SeatedRule"]
        self.assertEqual(rule(True, True, True, False), ride("SameVehicle"))
        self.assertEqual(rule(True, False, False, False), ride("None"))
        self.assertEqual(rule(False, True, False, False), ride("None"))
        self.assertEqual(rule(False, False, False, False), ride("None"))
        self.assertEqual(rule(False, True, False, True), ride("StaleSeat"), "a human stuck on a retired vehicle is not a destination")
        self.assertEqual(rule(True, True, True, True), ride("StaleSeat"))

    def test_step_recall_reports_only_what_it_verified(self):
        step = body(COMPANION, "void StepRecall(")
        self.assertLess(step.index("ItoRecall::Blocker(Player, Human)"), step.index("ItoRecall::Seated(Player, Human)"))
        self.assertLess(step.index("ItoRecall::Seated(Player, Human)"), step.index("ItoRecall::Released("))
        stale = step[step.index("EItoSeatedRecall::StaleSeat"):step.index("EItoSeatedRecall::SameVehicle")]
        self.assertIn("ItoRecall::Defer(", stale)
        self.assertNotIn("Finish", stale)
        self.assertNotIn("MoveToOwnSurface", stale)
        same = step[step.index("EItoSeatedRecall::SameVehicle"):step.index("EItoSeatedRecall::SeparateVehicles")]
        self.assertIn("rides with the human in the same vehicle", same)
        separate = step[step.index("EItoSeatedRecall::SeparateVehicles"):step.index("ItoControl::HeldMechanism")]
        self.assertIn("not regrouped", separate)
        self.assertIn("no teleport and no dismount", separate)
        self.assertEqual(step.count("rides with the human"), 1)

    def test_cutscenes_death_and_claims_still_come_first(self):
        blocker = body(RECALL, "FString Blocker(")
        order = [blocker.index(token) for token in ("a cutscene controls the players", "a character is dead or respawning",
                                                     "ItoAuthority::RegroupAllowed()", "the companion's vehicle seat ends with the vehicle")]
        self.assertEqual(order, sorted(order))

    def test_same_vehicle_and_retired_seat_helpers(self):
        same = body(VEHICLES, "bool SameVehicle(")
        self.assertIn("A == B || A.GetAttachParentActor() == B || B.GetAttachParentActor() == A", same)
        self.assertIn("ItoCoop::IsRetired(Vehicle)", body(VEHICLES, "bool SeatRetired("))
        seated = body(RECALL, "EItoSeatedRecall Seated(")
        self.assertIn("ItoVehicles::SameVehicle(CompanionVehicle, HumanVehicle)", seated)
        self.assertIn("ItoVehicles::SeatRetired(Companion) || ItoVehicles::SeatRetired(Human)", seated)


# ---------------------------------------------------------------- Infinite Spinner Flight

class SpinnerLiftTests(unittest.TestCase):
    def test_off_keeps_the_original_flight(self):
        for up in (False, True):
            for down in (False, True):
                self.assertEqual(LIFT["LiftFor"](False, up, down), lift("Original"))

    def test_on_holds_climbs_and_descends(self):
        self.assertEqual(LIFT["LiftFor"](True, False, False), lift("Hold"))
        self.assertEqual(LIFT["LiftFor"](True, True, False), lift("Climb"))
        self.assertEqual(LIFT["LiftFor"](True, False, True), lift("Descend"))
        self.assertEqual(LIFT["LiftFor"](True, True, True), lift("Hold"))
        self.assertEqual(LIFT["VerticalSpeed"](lift("Hold")), 0.0)
        self.assertEqual(LIFT["VerticalSpeed"](lift("Climb")), FLIGHT_LIMITS["ClimbSpeed"])
        self.assertEqual(LIFT["VerticalSpeed"](lift("Descend")), -FLIGHT_LIMITS["DescendSpeed"])

    def test_speed_limits_stay_inside_the_spinner_range(self):
        capability = original(SPINNER)
        boost = float(re.search(r"FVector\(0\.f, 0\.f, (\d+)\.f\), DeltaTime, VerticalInterpSpeed", capability).group(1))
        max_fall = -float(re.search(r"MaxVerticalVelocity = FVector\(0\.f, 0\.f, (-\d+)", capability).group(1))
        self.assertGreater(FLIGHT_LIMITS["ClimbSpeed"], 0.0)
        self.assertLess(FLIGHT_LIMITS["ClimbSpeed"], boost, "never faster than the fan boost")
        self.assertGreater(FLIGHT_LIMITS["DescendSpeed"], 0.0)
        self.assertLess(FLIGHT_LIMITS["DescendSpeed"], max_fall, "never faster than the original terminal fall")

    def test_the_target_is_set_never_accumulated(self):
        steer = body(FLIGHT, "bool SteerLift(")
        self.assertIn("OutTarget = FVector(0.f, 0.f, VerticalSpeed(Lift));", steer)
        self.assertNotIn("+=", FLIGHT)
        self.assertNotIn("Velocity", steer)

    def test_applies_only_to_the_solo_human_outside_cutscenes_and_death(self):
        applies = LIFT["Applies"]
        self.assertTrue(applies(True, True, True, False, False))
        self.assertFalse(applies(False, True, True, False, False), "co-op unchanged")
        self.assertFalse(applies(True, False, True, False, False), "a switch hands the flight back to the original physics")
        self.assertFalse(applies(True, True, False, False, False), "turning it off restores at once")
        self.assertFalse(applies(True, True, True, True, False), "cutscene")
        self.assertFalse(applies(True, True, True, False, True), "death and respawn")
        active = body(FLIGHT, "bool SustainsFlight(")
        self.assertIn("ItoSolo::IsHuman(Player)", active)
        self.assertIn("ItoConfig::IsOn(ItoConfig::InfiniteSpinnerFlight)", active)
        for token in ("IsCody", "IsMay", "GetCody", "GetMay"):
            self.assertNotIn(token, FLIGHT, "Cody and May fly the same way")


class SpinnerPatchTests(unittest.TestCase):
    def test_only_the_vertical_target_after_the_launch_changes(self):
        frame = body(patched(SPINNER), "void ApplyVerticalFrameMove(")
        self.assertIn("FrameMov.ApplyVelocity(FVector(0.f, 0.f, ZCurveFloat.GetFloatValue(Time)));", frame.split("else")[0], "the launch curve is untouched")
        self.assertLess(frame.index('IsActioning(n"FidgetBoost")'), frame.index("ItoSpinnerFlight::SteerLift("), "fan boosts keep priority")
        self.assertIn("ItoSpinnerFlight::SteerLift(Player, IsActioning(ActionNames::MovementJump), IsActioning(ActionNames::MovementCrouch), TargetVerticalVelocity)", frame)
        self.assertLess(frame.index("ItoSpinnerFlight::SteerLift("), frame.index("FMath::VLerp(StartingVerticalVelocity, MaxVerticalVelocity"))
        self.assertIn("FrameMov.ApplyVelocity(InterpCurrentVerticalVelocity(DeltaTime));", frame)
        self.assertEqual(removed(SPINNER), [], "extension-only patch")

    def test_collisions_landing_and_exit_stay_original(self):
        text = added(SPINNER)
        for token in ("Collision", "Gravity", "SetActorLocation", "Teleport", "ShouldDeactivate", "Noclip", "LaunchDurationMax"):
            self.assertNotIn(token, text, token)
        capability = patched(SPINNER)
        self.assertIn("MoveCharacter(FrameMov", capability)
        deactivate = body(capability, "EHazeNetworkDeactivation ShouldDeactivate(")
        self.assertIn("if (MoveComp.IsGrounded() && Time > LaunchDurationMax)", deactivate, "landing")
        self.assertIn("if (!IsActioning(ActionNames::PrimaryLevelAbility))", deactivate, "leaving the spinner")
        self.assertIn("if (Player.IsPlayerDead())", deactivate)
        self.assertIn("ItoSpinnerFlight::LeaveFlight(Player, MoveComp.IsGrounded());", body(capability, "void OnDeactivated("))
        self.assertIn("ItoSpinnerFlight::EnterFlight(Player);", body(capability, "void OnActivated("))

    def test_jump_and_crouch_are_free_during_the_flight(self):
        activated = body(original(SPINNER), "void OnActivated(")
        self.assertIn("Player.BlockCapabilities(CapabilityTags::MovementAction, this);", activated)
        bindings = input_bindings()
        self.assertTrue({"Gamepad_FaceButton_Bottom", "SpaceBar"} <= bindings["MovementJump"])
        self.assertTrue({"Gamepad_FaceButton_Right", "LeftControl"} <= bindings["MovementCrouch"])
        self.assertNotIn("Gamepad_FaceButton_Bottom", bindings.get("PrimaryLevelAbility", set()))
        self.assertNotIn("Gamepad_FaceButton_Right", bindings.get("PrimaryLevelAbility", set()))

    def test_the_patch_is_gated(self):
        self.assertIn("ItoSpinnerFlight::SteerLift", script_lint.GATED_ENTRY_POINTS)
        self.assertEqual(script_lint.NAMESPACE_MODULES["ItoSpinnerFlight::"], "ItTakesOne.ItoSpinnerFlight")
        self.assertEqual(script_lint.gate_problems(SPINNER, diff_of(SPINNER)), [])


class SpinnerOptionTests(unittest.TestCase):
    def test_menu_option_default_off_session_only(self):
        self.assertIn('Config.Options.Add(Toggle("MOVEMENT", InfiniteSpinnerFlight, "Infinite Spinner Flight (Hopscotch)", 0));', CONFIG)
        self.assertIn("return CVar_ItoInfiniteSpinnerFlight.GetInt();", body(CONFIG, "int RawValue("))
        self.assertIn("SetValue(Option.Key, Option.Default, Source);", body(CONFIG, "void ResetToDefaults("))
        line = next(l for l in TEMPLATE.splitlines() if "CVar_ItoInfiniteSpinnerFlight" in l)
        self.assertIn('("ItTakesOne.InfiniteSpinnerFlight", 0,', line)
        self.assertIn("(always off at start)", line)
        self.assertNotIn("infinite_spinner_flight", prepare_game.RUNTIME_SETTINGS)

    def test_cheats_log_hud_and_infinite_jump(self):
        self.assertIn("Result.Add(ItoConfig::InfiniteSpinnerFlight);", body(CHEATS, "TArray<FString> Keys("))
        self.assertNotIn("Spinner", body(CHEATS, "FString AirChargeBlock("), "Infinite Jump keeps its own rules")
        self.assertIn("if (WasActionStarted(ActionNames::MovementJump))\n\t\t\tOnJumpPressed();", CHEATS)
        self.assertIn("void SetSpinner(FString SpinnerState)", CONTEXT)
        self.assertIn('Field(Id, "spinner", Context.SpinnerState);', source("ItoReport.as"), "the spinner state is in the F5 report, not the compact overlay")
        self.assertIn('ItoContext::SetSpinner("");', body(FLIGHT, "void LeaveFlight("))

    def test_independent_of_the_other_movement_options(self):
        for token in ("Noclip", "InfiniteJump", "JumpHeight", "AirDash", "MoveSpeed", "InfiniteHealth", "AirJump"):
            self.assertNotIn(token, FLIGHT, token)
        for name in ("ItoNoclip.as", "ItoNoclipCapability.as"):
            path = ROOT / "mod" / "Script" / "ItTakesOne" / name
            if path.exists():
                self.assertNotIn("Spinner", path.read_text(encoding="utf-8"), name)

    def test_transitions_only(self):
        note = body(FLIGHT, "void NoteLift(")
        self.assertIn("if (State.Flyer == Player && State.Lift == Lift)\n\t\t\treturn;", note)
        self.assertIn("the original physics are back", note)
        self.assertIn("the original physics are back", body(FLIGHT, "void LeaveFlight("))


class SpinnerCompanionTests(unittest.TestCase):
    def test_log_048_companion_followed_the_flight_into_the_void(self):
        lines = session_log("048")
        fell = event(lines, "00975")
        self.assertIn("falling 3015 uu below the human", fell)
        self.assertIn("airborne at 2311 uu/s", event(lines, "00976"))
        self.assertIn("ITO-4B7SPY checkpoint=Fidget Spinner Tunnel", event(lines, "01103"))

    def test_the_flight_is_a_contextual_crossing(self):
        watch = body(HOPSCOTCH, "bool WatchTraversal(")
        self.assertIn('else if (Human.IsAnyCapabilityActive(n"FidgetSpinner"))\n\t\t\tKind = SpinnerFlight;', watch)
        self.assertIn('default CapabilityTags.Add(n"FidgetSpinner");', original(SPINNER))
        claim = body(HOPSCOTCH, "FItoClaim MakeClaim(")
        self.assertIn("Claim.bFollowAllowed = false;", claim)
        self.assertIn("Claim.bRegroupAllowed = false;", claim)
        self.assertIn('Claim.CompanionRole = "waits on stable ground";', claim)
        self.assertIn('Claim.HumanRole = "flies the fidget spinner";', claim)
        self.assertIn('"landed on stable ground after the flight"', body(HOPSCOTCH, "void SettleCrossing("))
        self.assertNotIn("InfiniteSpinnerFlight", watch, "the companion waits with the option ON or OFF")

    def test_regroup_waits_for_a_stable_landing(self):
        step = CROSSING["TraversalStep"]
        settle = HOP_LIMITS["ArrivalSettle"]
        self.assertEqual(step(True, True, False, 0.0), ENUMS["EItoTraversalStep::Hold"], "in flight")
        self.assertEqual(step(True, False, False, 0.0), ENUMS["EItoTraversalStep::Hold"], "falling after leaving the spinner")
        self.assertEqual(step(True, False, True, settle / 2), ENUMS["EItoTraversalStep::Hold"], "just landed")
        self.assertEqual(step(True, False, True, settle), ENUMS["EItoTraversalStep::Release"])


if __name__ == "__main__":
    unittest.main()
