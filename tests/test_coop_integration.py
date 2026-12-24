"""E9B624: task selection across concurrent adapters and the ten cooperative dependencies left by C8F527.

A Python mirror reproduces ItoCoopTask.Post selection (priority, stability, one active mechanism, driven and delegated
tasks, lapse, role switch, death pause, Automatic Companion off); source pins check that the AngelScript module and each
adapter keep those rules and act on the mechanism's real state. Engine behaviour is tested manually in game.
"""
import math
import unittest
from types import SimpleNamespace as NS

import as_subset as subset
from helpers import REAL_GAME, ROOT, patcher

SCRIPTS = ROOT / "mod" / "Script" / "ItTakesOne"
PATCHES = ROOT / "mod" / "patches"
PAKS = REAL_GAME / "Nuts" / "Content" / "Paks"
GARDEN = "Cake/LevelSpecific/Garden/"
BEANSTALK = GARDEN + "ControllablePlants/Beanstalk/BeanstalkPlayerInputCapability.as"
DANDELION = GARDEN + "ControllablePlants/Dandelion/Dandelion.as"
BUSH = GARDEN + "ControllablePlants/SneakyBush/SneakyBush.as"
BUSH_MOVE = GARDEN + "ControllablePlants/SneakyBush/SneakyBushMovementCapability.as"
STEALTH = GARDEN + "MoleStealth/MoleStealthSystem.as"
TURRET = GARDEN + "ControllablePlants/TurretPlant/TurretPlant.as"
TURRET_INPUT = GARDEN + "ControllablePlants/TurretPlant/TurretPlantPlayerInputCapability.as"
TURRET_AIM = (GARDEN + "ControllablePlants/TurretPlant/TurretPlantRotationCapability.as",
              GARDEN + "ControllablePlants/TurretPlant/TurretPlantShootingCapability.as")
FROG = GARDEN + "JumpingFrog/JumpingFrog.as"
FROG_DEATH = GARDEN + "JumpingFrog/JumpingFrogDeathCapability.as"
FROG_DISMOUNT = GARDEN + "JumpingFrog/JumpingFrogDismountCapability.as"
FROG_TRIGGER = GARDEN + "LevelActors/FrogPond/JumpingFrogDismountTrigger.as"
SCALE = GARDEN + "LevelActors/FrogPond/FrogPondScaleActor.as"
SPIDER = GARDEN + "WallWalkingAnimal/WallWalkingAnimal.as"
LOG_FLOWER = GARDEN + "LevelActors/WateringPlantActor.as"
ATTRACTION = "Cake/LevelSpecific/SnowGlobe/Magnetic/PlayerAttraction/Capabilities/MagneticPlayerAttractionCapability.as"
KNOBS = "Cake/LevelSpecific/Music/LevelMechanics/Backstage/MusicTechWall/MusicTechKnobs.as"
TECH_ROOM = "Cake/LevelSpecific/Music/LevelMechanics/Backstage/MusicTechWall/MusicTechRoomManager.as"
TECH_CAPABILITY = "Cake/LevelSpecific/Music/LevelMechanics/Backstage/MusicTechWall/MusicTechCapability.as"
PENDING = (BEANSTALK, DANDELION, BUSH, BUSH_MOVE, TURRET, TURRET_INPUT, *TURRET_AIM, FROG, FROG_DEATH, FROG_DISMOUNT, FROG_TRIGGER,
           SCALE, SPIDER, LOG_FLOWER, ATTRACTION, KNOBS, TECH_ROOM)
GATES = ("ItoSolo::IsHuman", "ItoSolo::IsCompanion", "ItoSolo::ShouldAdapt", "ItoSolo::IsSessionActive", "ItoCoop::HumanOf",
         "ItoCoop::HumanCountsForBoth", "ItoCoop::CompanionFor", "ItoCoop::CompanionPartFor", "ItoCoop::CanDrive", "ItoCoop::CanDoPart")


def source(name):
    return (SCRIPTS / name).read_text(encoding="utf-8")


def diff_of(rel):
    return (PATCHES / (rel + ".diff")).read_text(encoding="utf-8")


def original(rel):
    path = REAL_GAME / "Nuts" / "Script" / rel
    if not path.exists():
        raise unittest.SkipTest("game scripts not installed")
    text, _ = patcher.decode_script(path.read_bytes())
    return text


def patched(rel):
    return patcher.apply(original(rel), diff_of(rel))


def added(rel):
    return "\n".join(line for hunk in patcher.parse(diff_of(rel)) for line in hunk.added)


def body(text, signature):
    start = text.index(signature)
    depth, i = 0, text.index("{", start)
    while True:
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
        i += 1


class Selection:
    """Mirror of ItoCoopTask.Post, Adopt and the capability's Start/Step for the selection rules."""
    LAPSE = 1.0

    def __init__(self, auto_on=True):
        self.auto_on = auto_on
        self.companion = "Cody"
        self.need = None
        self.active = None
        self.lease = None
        self.confirmed = False
        self.frame = 0
        self.log = []

    def fresh(self, need, now):
        return need is not None and need["companion"] == self.companion and 0 <= now - need["posted"] < self.LAPSE

    def post(self, now, mechanism, family="F", priority=10, driven=False):
        if self.fresh(self.active, now) and self.active["mechanism"] != mechanism:
            return False
        if self.active is not None and self.active["mechanism"] == mechanism and self.lease == mechanism:
            if self.active["family"] != family or self.confirmed or self.active["delegated"]:
                return False
            self.active["posted"] = now
            self.active["driven"] = self.active["driven"] or driven
            return True
        candidate = self.fresh(self.need, now)
        if candidate and self.need["mechanism"] != mechanism and priority <= self.need["priority"]:
            return False
        first = self.need["first"] if candidate else self.frame
        self.need = {"mechanism": mechanism, "family": family, "priority": priority, "driven": driven, "posted": now,
                     "companion": self.companion, "first": first, "delegated": False}
        return False

    def adopt(self, now, mechanism):
        self.lease = mechanism
        if self.active is None or self.active["mechanism"] != mechanism:
            self.active = {"mechanism": mechanism, "family": "Adapter", "priority": 0, "driven": False, "posted": now,
                           "companion": self.companion, "first": self.frame, "delegated": True}
            self.need = None
        self.active["posted"] = now

    def tick(self, now, dead=False, assist=False):
        frame, self.frame = self.frame, self.frame + 1
        if self.active is not None:
            return self.step(now, dead)
        if not self.fresh(self.need, now) or self.need["first"] == frame or dead:
            return "idle"
        if not self.auto_on and not assist:
            return "manual"
        if self.lease is not None:
            return "busy"
        self.lease = self.need["mechanism"]
        self.active, self.need = self.need, None
        self.confirmed = False
        self.log.append(self.active["mechanism"])
        return "started"

    def step(self, now, dead):
        if self.lease != self.active["mechanism"] or self.active["companion"] != self.companion:
            return self.finish("lease ended")
        if self.active["delegated"]:
            return self.release("adapter stopped") if not self.fresh(self.active, now) else "delegated"
        if dead:
            return "paused"
        if not self.fresh(self.active, now):
            return self.release("no longer needed")
        return "acting" if self.active["driven"] else "walking"

    def release(self, outcome):
        self.lease = None
        return self.finish(outcome)

    def finish(self, outcome):
        self.active = None
        return outcome


class SelectionTests(unittest.TestCase):
    def run_frames(self, task, frames, posters, start=0.0, dt=0.1):
        now = start
        for _ in range(frames):
            for mechanism, priority in posters:
                task.post(now, mechanism, priority=priority)
            task.tick(now)
            now += dt
        return now

    def test_a_higher_priority_need_wins_before_the_lease_is_taken(self):
        task = Selection()
        task.post(0.0, "vine", priority=25)
        task.post(0.0, "plant", priority=50)
        task.tick(0.0)
        self.assertEqual(task.tick(0.1), "started")
        self.assertEqual(task.lease, "plant")

    def test_an_equal_priority_need_does_not_replace_the_first(self):
        task = Selection()
        task.post(0.0, "left", priority=30)
        self.assertFalse(task.post(0.0, "right", priority=30))
        self.assertEqual(task.need["mechanism"], "left")

    def test_concurrent_adapters_never_make_the_companion_alternate(self):
        task = Selection()
        self.run_frames(task, 80, [("frog", 30), ("log", 60), ("vine", 25)])
        self.assertEqual(task.log, ["log"], "the active mechanism keeps the lease while it keeps posting")
        self.assertEqual(task.lease, "log")

    def test_the_next_mechanism_starts_only_after_the_active_one_lapses(self):
        task = Selection()
        now = self.run_frames(task, 20, [("log", 60), ("frog", 30)])
        now = self.run_frames(task, 15, [("frog", 30)], start=now)
        self.assertEqual(task.log, ["log", "frog"])
        self.assertEqual(task.lease, "frog")

    def test_a_driven_task_acts_at_once_without_walking(self):
        task = Selection()
        task.post(0.0, "knobs", driven=True)
        task.tick(0.0)
        task.tick(0.1)
        task.post(0.2, "knobs", driven=True)
        self.assertEqual(task.tick(0.2), "acting")

    def test_a_delegated_adapter_keeps_its_own_lease_and_refuses_duplicate_posts(self):
        task = Selection()
        task.adopt(0.0, "hose")
        self.assertFalse(task.post(0.1, "hose"), "a delegated task is driven only by its adapter")
        self.assertFalse(task.post(0.1, "frog", priority=99))
        self.assertEqual(task.tick(0.2), "delegated")
        self.assertEqual(task.tick(1.3), "adapter stopped")
        self.assertIsNone(task.lease)

    def test_death_pauses_without_releasing(self):
        task = Selection()
        task.post(0.0, "turret", driven=True)
        task.tick(0.0)
        task.tick(0.1)
        task.post(0.2, "turret", driven=True)
        self.assertEqual(task.tick(0.3, dead=True), "paused")
        self.assertEqual(task.lease, "turret")
        task.post(0.5, "turret", driven=True)
        self.assertEqual(task.tick(0.6), "acting", "after the respawn the same task resumes")

    def test_an_unloaded_mechanism_lapses_and_releases_the_lease(self):
        task = Selection()
        task.post(0.0, "spider")
        task.tick(0.0)
        task.tick(0.1)
        self.assertEqual(task.tick(1.2), "no longer needed")
        self.assertIsNone(task.lease)

    def test_a_role_switch_ends_the_task_and_a_new_need_is_taken_for_the_new_companion(self):
        task = Selection()
        task.post(0.0, "frog")
        task.tick(0.0)
        task.tick(0.1)
        task.companion = "May"
        self.assertEqual(task.tick(0.2), "lease ended")
        task.lease = None
        task.post(0.3, "frog")
        task.tick(0.3)
        self.assertEqual(task.tick(0.4), "started")

    def test_automatic_companion_off_starts_nothing_without_assist_puzzle(self):
        task = Selection(auto_on=False)
        task.post(0.0, "log")
        task.tick(0.0)
        self.assertEqual(task.tick(0.1), "manual")
        self.assertIsNone(task.lease)
        self.assertEqual(task.tick(0.2, assist=True), "started")


class SelectionModuleTests(unittest.TestCase):
    TEXT = source("ItoCoopTask.as")

    def test_post_matches_the_mirror(self):
        post = body(self.TEXT, "bool Post(")
        self.assertIn("(IsFresh(State.Active) && State.Active.Mechanism != Mechanism)", post)
        self.assertIn("State.Active.Family != Family || State.bConfirmed || State.Active.bDelegated", post)
        self.assertIn("bCandidate && State.Need.Mechanism != Mechanism && Priority <= State.Need.Priority", post)
        self.assertIn("State.Need.FirstFrame = int(Time::GetFrameNumber());", post)
        self.assertIn("const float Lapse = 1.f;", self.TEXT)

    def test_a_need_belongs_to_the_companion_that_was_asked(self):
        fresh = body(self.TEXT, "bool IsFresh(")
        self.assertIn("System::IsValid(Need.Mechanism) && Need.Companion == ItoSolo::GetCompanion()", fresh)

    def test_act_needs_both_players_ready_no_user_hold_and_automatic_companion_or_assist(self):
        act = body(self.TEXT, "bool CanAct(")
        for rule in ("!UItoCoopTaskState::Get().bConfirmed", "!Game::IsInLoadingScreen()", "Ready(Game::GetMay()) && Ready(Game::GetCody())",
                     "!ItoAssist::IsUserTask()", "ItoConfig::IsOn(ItoConfig::AutoCompanion) || ItoAssist::IsAssistTask()"):
            self.assertIn(rule, act)
        ready = body(self.TEXT, "bool Ready(")
        for rule in ("IsPlayerDead(Player)", "bIsControlledByCutscene", "Respawn.bIsRespawning"):
            self.assertIn(rule, ready)

    def test_drive_refuses_destroyed_actors_and_answers_only_for_its_family(self):
        drive = body(self.TEXT, "bool Drive(")
        self.assertIn("!System::IsValid(Actor) || Actor.IsActorBeingDestroyed()", drive)
        self.assertIn("150.f, false, Priority, true);", drive)
        self.assertIn("UItoCoopTaskState::Get().Active.Family == Family", drive)

    def test_adopt_keeps_the_adapter_lease_and_only_for_automatic_companion_leases(self):
        adopt = body(self.TEXT, "void Adopt(")
        self.assertIn("Assist.Mode != EItoAssistMode::Auto || !ItoSolo::IsCompanion(ItoAssist::OwnerPlayer())", adopt)
        self.assertIn("State.Active.bDelegated = true;", adopt)
        step = body(self.TEXT, "void Step(")
        self.assertLess(step.index("if (State.Active.bDelegated)"), step.index("if (State.bConfirmed)"))
        self.assertIn('Release(State, "adapter stopped driving");', step)

    def test_death_cutscene_and_loading_pause_the_task_without_releasing(self):
        step = body(self.TEXT, "void Step(")
        pause = step.index("IsPlayerDead(Player) || IsPlayerDead(Player.OtherPlayer)")
        self.assertLess(pause, step.rindex("if (!ItoCoopTask::IsFresh(State.Active))"))
        self.assertIn('ItoCompanionMove::Release(ItoCoopTask::MoveOwner, "paused");', step)

    def test_the_hose_adapter_reports_completion_with_or_without_a_task(self):
        finish = body(source("ItoHoseAssist.as"), "void FinishTask(")
        self.assertIn("if (!bFailure && bEffect && ItoCoopTask::IsActive(Finished))", finish)
        self.assertIn("ItoContext::NoteCompleted(Finished.Name.ToString()", finish)

    def test_every_adapter_that_walks_the_companion_holds_a_task(self):
        for name in ("ItoHoseAssist.as", "ItoSapMatch.as", "ItoToolboxBoss.as", "ItoWeaponAssist.as"):
            text = source(name)
            self.assertIn("ItoCompanionMove::MoveToward(", text, name)
            self.assertIn("ItoCoopTask::Adopt(", text, name)


class PendingPatchTests(unittest.TestCase):
    def test_patches_stay_extension_only_and_gated(self):
        for rel in PENDING:
            self.assertEqual(patcher.is_extension_only(diff_of(rel)), [], rel)
            self.assertTrue(any(gate in added(rel) for gate in GATES), rel)


class GardenPlantTests(unittest.TestCase):
    def test_the_companion_enters_an_active_soil_only_through_a_task(self):
        plant = body(source("ItoGarden.as"), "bool DrivePlant(")
        self.assertIn('ItoCoopTask::Post(Bed, Family, "approaches the active soil", "enters the soil as Cody"', plant)
        self.assertIn("|| !ItoCoopTask::CanAct(Bed)", plant)
        enter = body(source("ItoGarden.as"), "void EnterBed(")
        self.assertLess(enter.index("ItoCompanionMove::Pound("), enter.index("Bed.SoilComp.GroundPounded(Player);"))
        self.assertIn('if (Family == "GardenAbilityBush" && !CanGroundPoundIntoSneakyBush(Player))', plant)
        family = body(source("ItoGarden.as"), "FString PlantFamily(")
        for name in ("GardenAbilityBean", "GardenAbilityFlight", "GardenAbilityTurret", "GardenAbilityBush"):
            self.assertIn(name, family)

    def test_the_beanstalk_grows_toward_its_leg_and_waits_for_may(self):
        plant = source("ItoGardenPlant.as")
        operate = body(plant, "bool OperateStalk(")
        self.assertIn("ItoCoopTask::CanAct(", operate)
        self.assertIn("HasEnoughDistanceToSpawnLeafPair()", operate)
        self.assertIn("landed off the leaves", operate)
        self.assertIn("EItoStalkStep::Wait", body(plant, "EItoStalkStep StepFor("))
        tick = patched(BEANSTALK)
        self.assertLess(tick.index("ItoGardenPlant::OperateStalk("), tick.index("Beanstalk.UpdatePlayerInput(PlayerInput, MovementDirection"))

    def test_the_dandelion_steers_to_its_landing_and_confirms_on_ground(self):
        text = patched(DANDELION)
        self.assertIn("if (ItoSolo::IsCompanion(OwnerPlayer) && ItoCoopTask::CanAct(ActivatingSoil))\n			WantedDirection = ItoFlightInput();", text)
        flight = body(text, "FVector ItoFlightInput()")
        self.assertIn("Floor.ImpactNormal.Z > 0.7f", flight)
        self.assertIn("ExitPlant();", flight)
        self.assertIn("ActivatingSoil.ActorLocation + ", body(text, "FVector ItoLanding()"))

    def test_the_turret_fires_only_at_a_visible_living_enemy_and_confirms_the_kill(self):
        use = body(patched(TURRET_INPUT), "void ItoUseTurret(")
        self.assertIn("Hit.Actor != Candidate", use)
        self.assertIn("Candidate.SickleCuttableComp.bOwnerIsDead || Candidate.SickleCuttableComp.Health <= 0", use)
        self.assertIn("FMath::Abs(TurretPlant.YawRotationDelta) < 5.f && TurretPlant.HasEnoughAmmoToShoot()", use)
        self.assertIn('ItoCoopTask::Confirm(ItoSoil(), "turret target defeated and firing lane clear");', use)
        for rel in TURRET_AIM:
            self.assertIn("TurretPlant.ItoAim(TraceEndLoc)", patched(rel), rel)

    def test_the_sneaky_bush_covers_a_human_may_who_stays_in_it_and_follows_her_when_automated(self):
        stealth = patched(STEALTH)
        self.assertNotIn("ItoBushCover", stealth, "a human May is covered only while she stands in an active bush")
        self.assertIn("if(ManagerComponent.bMayIsInsideCodysBush && !bIsSprinting)", stealth)
        self.assertIn("if (ItoSilentCompanion(Player) || ItoDetectionOff(Player))", stealth, "a companion May inside a human Cody's bush makes no noise")
        move = patched(BUSH_MOVE)
        self.assertIn("Input = Offset.Size2D() > 110.f ? Offset.GetSafeNormal2D() : FVector::ZeroVector;", move)
        self.assertIn('ItoCoopTask::Confirm(ActivatingSoil, "May reached the tunnel exit under cover");', patched(BUSH))

    def test_the_bush_gives_may_no_noise_inside_and_noise_outside_in_the_original(self):
        bush = original(GARDEN + "MoleStealth/MoleStealthSettingsSoundIncreaseWithBush.as")
        self.assertIn("return 0.f;", body(bush, "float GetVolumeIncreaseAmount("))
        plain = original(GARDEN + "MoleStealth/MoleStealthSettingsSoundIncrease.as")
        self.assertIn("WantedVolume = 0.75f;", plain, "standing outside any noise shape still adds noise")


class GardenMountTests(unittest.TestCase):
    def test_the_partner_frog_is_mounted_by_the_companion_and_follows_the_rider(self):
        ride = body(patched(FROG), "void ItoPairRide()")
        self.assertIn('ItoCoopTask::Drive(ItoPartner, "FrogRide"', ride)
        self.assertIn("Other.bIsMaysFrog == Rider.IsMay()", ride, "each character keeps its own frog")
        take = body(patched(FROG), "bool ItoTakeRider(")
        self.assertLess(take.index("ItoCoopTask::Post(this"), take.index("MountAnimal(Rider);"), "the companion walks to its frog before it mounts")
        self.assertIn("ItoSeat(Rider);", take)
        self.assertIn("ItoCoop::EnterSeat(Rider, this, ItoCoop::FrogRider, true);", body(patched(FROG), "void ItoSeat("))
        self.assertLess(ride.index("ItoPartner.ItoTakeRider("), ride.index("ItoPartner.ItoSteer(ActorLocation);"))
        self.assertNotIn("SetActorLocation", ride)
        self.assertIn('ItoCoopTask::Confirm(this, "companion frog dismounted at the exit");', patched(FROG))

    def test_a_companion_frog_never_dies_or_strands_a_dismount_trigger(self):
        self.assertIn("OwningFrog.MountedPlayer != nullptr && ItoSolo::IsCompanion(OwningFrog.MountedPlayer)", patched(FROG_DEATH))
        self.assertEqual(patched(FROG_TRIGGER).count("if (Frog.MountedPlayer == nullptr && ItoSolo::IsSessionActive())"), 2)
        self.assertIn('ItoCoop::CanDrive(Player, RideComponent.Frog, "FrogRide")', patched(FROG_DISMOUNT))

    def scale_roll(self, right, left, human_frog=None):
        """Original CalculateTargetRotation, then the solo rule: the side the human's frog stands on rises."""
        if human_frog is not None:
            if human_frog in right:
                return -20.0
            if human_frog in left:
                return 20.0
            return 0.0
        return 20.0 * len(right) - 20.0 * len(left)

    def test_the_scale_gives_a_lone_rider_the_partners_counterweight(self):
        self.assertEqual(self.scale_roll(["human"], []), 20.0, "original: a lone frog lowers its own side")
        self.assertEqual(self.scale_roll(["human"], [], human_frog="human"), -20.0)
        self.assertEqual(self.scale_roll([], ["partner"]), self.scale_roll(["human"], [], human_frog="human"),
                         "the human on the right gets the roll of the partner's frog on the left")
        self.assertEqual(self.scale_roll([], ["human"], human_frog="human"), self.scale_roll(["partner"], []))
        text = patched(SCALE)
        rule = body(text, "void CalculateTargetRotation()")
        self.assertIn('ItoCoop::HumanOf(this, "FrogScale")', rule)
        self.assertIn("FrogsOnRightWeight.Contains(Mount))\n				DesiredRoll = -RollPerFrog;", rule)
        self.assertIn("FrogsOnLeftWeight.Contains(Mount))\n				DesiredRoll = RollPerFrog;", rule)
        self.assertIn("for(AJumpingFrog Frog : FrogsOnRightWeight)\n		{\n			DesiredRoll += RollPerFrog;", original(SCALE))

    def test_the_companion_spider_rides_behind_the_human_through_a_task(self):
        text = patched(SPIDER)
        ride = body(text, "void ItoSpiderRide()")
        self.assertIn('ItoCoopTask::Drive(this, "SpiderRide"', ride)
        self.assertIn("Spider.bMounted && Spider.GetPlayer() == RidingPlayer.OtherPlayer", ride)
        self.assertIn("ItoLeader.MoveComp.IsGrounded() && !ItoLeader.IsTransitioning()", ride)
        self.assertIn("ItoMountTrail::FollowTrail(", ride)
        launch = body(text, "bool ItoLaunch(")
        self.assertLess(launch.index("!IsAnimalHitSurfaceStandable(Ceiling)"), launch.index("LaunchToCeiling(Ceiling);"))
        self.assertIn('ItoCoopTask::Confirm(this, "the companion spider dismounted with the human");', text)

    def test_the_level_script_mounts_both_spiders(self):
        self.assertIn("UFUNCTION()\n	void MountAnimal(AHazePlayerCharacter Player)", original(SPIDER))

    def test_the_sinking_log_flower_is_held_or_watered_by_the_companion_for_either_human(self):
        text = patched(LOG_FLOWER)
        partner = body(text, "void ItoLogPartner()")
        self.assertIn('ItoCoop::HumanOf(this, "GardenLog")', partner)
        self.assertIn("VineImpactComp.VineConnected();", partner)
        self.assertIn("WaterHoseComp.BeginHitByWater(0.5f);", partner)
        self.assertIn("VineImpactComp.VineDisconnected();", partner, "the vine is let go when the task ends")
        self.assertIn('ItoCoopTask::Confirm(this, "log escape flower fully watered");', text)
        log = original(GARDEN + "LevelActors/Shrubbery/SpinningLogActor.as")
        self.assertIn("float DurationBeforeSinking = 60.0f;", log)


class MagnetGapTests(unittest.TestCase):
    TEXT = source("ItoSnowGlobe.as")

    def test_the_gap_probe_posts_a_shelf_in_magnet_reach_for_the_companion(self):
        probe = body(self.TEXT, "void ProbeGap(")
        self.assertIn("HeldMagnet(Other) != nullptr", probe, "a held magnet keeps the companion")
        self.assertIn("Magnet.GetDistance(EHazeActivationPointDistanceType::Selectable)", probe)
        self.assertIn("Checkpoint_PlayerAttractionCave", probe)
        self.assertIn('ItoCoopTask::Post(Other, "MagnetAnchor"', probe)
        shelf = body(self.TEXT, "bool FindShelf(")
        for rule in ("Ground.ImpactNormal.Z < 0.8f", 'Path.Contains("Death")', 'Path.Contains("Water")', "ClearGap(Human, Ground.ImpactPoint, Ignore)"):
            self.assertIn(rule, shelf)

    def test_placement_on_the_far_bank_is_exact_and_dropped_when_unsafe(self):
        task = source("ItoCoopTask.as")
        place = body(task, "void Place(")
        self.assertIn('State.Active.Family == "MagnetAnchor" && Spot.Distance(State.Active.Station) > 100.f', place)
        approach = body(task, "void Approach(")
        self.assertIn('ItoAssist::ForceClear("the magnet shelf is no longer safe", 1.f);', approach)

    def test_the_probe_runs_only_for_the_human_while_its_attraction_is_idle(self):
        def calls(active=False, blocked=False, control=True, human=True, lands=-100.0):
            seen = []
            scope = {"PlayerOwner": "player", "IsActive": lambda: active, "IsBlocked": lambda: blocked, "HasControl": lambda: control,
                     "ItoSolo": NS(IsHuman=lambda _: human), "Time": NS(GetGameTimeSeconds=lambda: 10.0), "ItoLandsUntil": lands,
                     "ItoWatchLanding": lambda: seen.append("landing"), "ItoSnowGlobe": NS(ProbeGap=lambda player: seen.append(player))}
            subset.load(patched(ATTRACTION), ["PreTick"], subset.Names("", {}), scope)[0]["PreTick"](0.016)
            return seen
        self.assertEqual(calls(), ["player"])
        self.assertEqual(calls(lands=11.0), ["landing"])
        for refused in ({"active": True}, {"blocked": True}, {"control": False}, {"human": False}):
            self.assertEqual(calls(**refused), [], refused)
            self.assertEqual(calls(lands=11.0, **refused), [], refused)


class TechKnobTests(unittest.TestCase):
    def test_the_companion_cody_rates_replace_only_the_companion_input(self):
        knobs = body(patched(KNOBS), "void UpdateInputs(")
        self.assertIn("if (ItoSolo::IsCompanion(Game::GetCody()) && ItoCoopTask::CanAct(this))", knobs)
        self.assertIn("RotationRateUpdate.Broadcast(Inputs.X, Inputs.Y);", knobs, "the human's own input is untouched")

    def test_rates_stay_in_the_original_stick_range(self):
        capability = original(TECH_CAPABILITY)
        self.assertIn("LeftRotationRate = FMath::Max(LeftRotationRate, -0.25f);", capability)
        room = patched(TECH_ROOM)
        self.assertIn("FMath::Clamp(Angle * 0.22f, -0.25f, 0.25f)", body(room, "void ItoTurn("))
        self.assertEqual(body(room, "void ItoEqualizer(").count("-0.25f, 0.25f)"), 2)

    def test_both_humans_get_the_complementary_part_and_the_cable_confirms(self):
        room = patched(TECH_ROOM)
        operate = body(room, "void ItoOperate()")
        self.assertIn('ItoCoopTask::Drive(MusicTechKnobs, "TechKnobs"', operate)
        self.assertIn("ItoJump(May, Next, 1050.f);", operate, "a human Cody gets a companion May that jumps to the aligned platform")
        self.assertIn("ItoTurn(Pivots[On], Platforms[On], Aim, Left[On]);", operate, "a human May gets the knobs turned toward her next platform")
        jump = body(room, "void ItoJump(")
        self.assertIn("!ItoSolo::IsCompanion(May)", jump, "the human May is never moved")
        self.assertIn('ItoCoopTask::Confirm(MusicTechKnobs, "May entered the power cable");', room)

    def angle_rate(self, arm, toward):
        """ItoTurn: signed angle from the platform arm to the goal around the wheel axis (+X), scaled and clamped."""
        ay, az = arm
        by, bz = toward
        angle = math.atan2(ay * bz - az * by, ay * by + az * bz)
        return max(-0.25, min(0.25, angle * 0.22))

    def test_the_turn_rate_points_the_platform_at_the_goal_and_stops_there(self):
        self.assertGreater(self.angle_rate((1, 0), (0, 1)), 0)
        self.assertLess(self.angle_rate((1, 0), (0, -1)), 0)
        self.assertEqual(self.angle_rate((1, 0), (1, 0)), 0)
        self.assertEqual(self.angle_rate((1, 0), (-1, 0.001)), 0.25)


@unittest.skipUnless(PAKS.is_dir(), "game not installed")
class PlacementEvidenceTests(unittest.TestCase):
    """The fixed goals in the plant patches are the placed checkpoints of the cooked level."""

    @classmethod
    def setUpClass(cls):
        import mechanism_catalog as mc
        import ue_assets
        paks = sorted(PAKS.glob("*.pak"))
        header, exports = ue_assets.read_asset(paks, "Nuts/Content/Maps/Garden/VegetablePatch/Garden_VegetablePatch_BP.umap")
        package = ue_assets.Package(header, exports)
        transforms = mc.Transforms(package)
        cls.places = {}
        for index, export in enumerate(package.exports, 1):
            if package.object_name(export["outer"]) != "PersistentLevel":
                continue
            root = package.values(index).get("RootComponent")
            if isinstance(root, str):
                cls.places[export["name"]] = transforms.of(root)[2]

    def near(self, name, point, tolerance):
        self.assertLess(math.dist(self.places[name], point), tolerance, name)

    def test_the_dandelion_landing_is_its_checkpoint(self):
        self.near("CheckpointDandelion2", (16312.0, -19812.0, 3961.0), 5.0)
        self.near("BP_SubmersibleSoil_Dandelion_2", (20207.0, -24724.0, 2220.0), 5.0)

    def test_the_beanstalk_legs_end_at_the_next_checkpoints(self):
        self.near("CheckpointBeanstalk2_0", (6330.0, 6590.0, 1650.0), 300.0)
        self.near("CheckpointBeanstalk4", (9650.0, 11250.0, 1700.0), 500.0)
        self.assertLess(self.places["BP_SubmersibleSoil_Beanstalk3"][1], 9000.0, "the first soil is the one below Y 9000")
        self.assertGreater(self.places["BP_SubmersibleSoil_Beanstalk4"][1], 9000.0)


if __name__ == "__main__":
    unittest.main()
