"""Garden solo adaptations: companion water, seed-sprayer paint, sickle and vine (ItoGarden.as), mole stealth and chase,
Joy boss halves, beam plant, and the sickle Damage Multiplier choke point. Python mirrors reproduce the original rules
with the solo change; pins check the gates, the original calls and extension-only diffs. Runtime is tested manually.
"""
import math
import re
import unittest

from helpers import REAL_GAME, ROOT, patch_of, patcher

PATCHES = ROOT / "mod" / "patches"
GARDEN_SCRIPT = ROOT / "mod" / "Script" / "ItTakesOne" / "ItoGarden.as"
G = "Cake/LevelSpecific/Garden/"
SICKLE = G + "Sickle/Enemy/SickleCuttableComponent.as"
STEALTH = G + "MoleStealth/MoleStealthSystem.as"
MOLE = G + "LevelActors/MoleTunnel/SleepingMole.as"
CHASE = G + "LevelActors/MoleTunnel/MoleChaseManager.as"
MASH = G + "Greenhouse/JoyControlledByCodyCapability.as"
BARRIER = G + "Greenhouse/BossRoomRootBulbBarrierCapability.as"
BOSS_SOIL = G + "Greenhouse/BossRoomSubmersibleSoil.as"
BEAM = G + "Greenhouse/BossDestroyableBeamPlant.as"
BOUNCY = G + "ControllablePlants/BouncyPlant/BouncyPlant.as"
PAD = G + "ControllablePlants/Dandelion/DandelionLaunchPad.as"
FLOWER = G + "LevelActors/WateringPlantActor.as"
CHECKPOINT = G + "MoleStealth/MoleStealthCheckpoint.as"
ALL = (SICKLE, STEALTH, MOLE, CHASE, MASH, BARRIER, BOSS_SOIL, BEAM, BOUNCY, PAD, FLOWER)
GATES = ("ItoSolo::IsHuman", "ItoSolo::IsCompanion", "ItoSolo::ShouldAdapt", "ItoSolo::IsSessionActive",
         "ItoCoop::CompanionFor", "ItoCoop::CompanionPartFor", "ItoCoop::HumanCountsForBoth", "ItoCoop::HumanOf")
FORBIDDEN = ("OnThisPlantDestroyed", "OnBlobDestroyed", "Explode()", "LeaveBossSoil()", "SetCompleted(", "ForceComplete(",
             "WhippableCompleted", "SetPhaseNumber", "OnDeath()", "ManuallyKillEnemy", "Health =", "Health -=", "CurrentHealth",
             "TimesHit +=", "SetSoilFullyWaterd", "KilledByMole")


def diff_of(rel):
    return (PATCHES / (rel + ".diff")).read_text(encoding="utf-8")


def added(rel):
    return "\n".join(line for hunk in patcher.parse(diff_of(rel)) for line in hunk.added)


def hunk_text(rel):
    return "\n".join(line[1:] for line in diff_of(rel).splitlines() if line[:1] in (" ", "+") and not line.startswith("+++"))


def patched(rel):
    """The original script with the patch applied; skips when the game is not installed."""
    path = REAL_GAME / "Nuts" / "Script" / rel
    if not path.exists():
        raise unittest.SkipTest("game scripts not installed")
    original, _ = patcher.decode_script(path.read_bytes())
    return patcher.apply(original, patch_of(rel, path.read_bytes()))


def body(text, signature):
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


def garden():
    return GARDEN_SCRIPT.read_text(encoding="utf-8")


class PatchHygieneTests(unittest.TestCase):
    def test_every_patch_is_extension_only_and_gated(self):
        for rel in ALL:
            self.assertEqual(patcher.is_extension_only(diff_of(rel)), [], rel)
            code = added(rel)
            self.assertTrue(any(gate in code for gate in GATES), rel)

    def test_no_patch_fires_completion_or_writes_health(self):
        # The sickle choke point keeps the original drop and adds only its scaled twin.
        choke = ("\t\t\t\tHealth = FMath::Max(Health - DamageAmount, 0);", "\t\t\t\tHealth = FMath::Max(Health - ItoDamageAmount, 0);")
        for rel in ALL:
            code = "\n".join(line for line in added(rel).splitlines() if not (rel == SICKLE and line in choke))
            for forbidden in FORBIDDEN:
                self.assertNotIn(forbidden, code, f"{rel}: {forbidden}")

    def test_ito_imports_follow_the_last_original_import(self):
        for rel in ALL:
            lines = [line for line in hunk_text(rel).splitlines() if line.startswith("import ")]
            ito = [index for index, line in enumerate(lines) if "ItTakesOne." in line]
            self.assertTrue(ito, rel)
            self.assertEqual(ito, list(range(len(lines) - len(ito), len(lines))), rel)


def scaled(damage, factor, health):
    """Mirror of USickleCuttableHealthComponent.ApplyDamage with ItoDamage::Scale before the health drop."""
    final = round(min(damage * factor, 1000000.0)) if factor > 1 else damage
    return max(health - final, 0), final


class SickleDamageTests(unittest.TestCase):
    def test_multiplier_scales_the_drop_and_the_broadcast_alike(self):
        self.assertEqual(scaled(10, 1, 30), (20, 10))
        self.assertEqual(scaled(10, 3, 30), (0, 30))
        self.assertEqual(scaled(10, 5, 30), (0, 50))

    def test_choke_point_is_after_the_invulnerable_gate_and_before_the_drop(self):
        text = patched(SICKLE)
        text = text[text.index("class USickleCuttableHealthComponent"):]
        branch = text[text.index("else if(DamageInstigator != nullptr)"):]
        self.assertLess(text.index("if(_bInvulnerable)"), text.index("else if(DamageInstigator != nullptr)"))
        scaled_at = branch.index("const int ItoDamageAmount = ItoSolo::IsSessionActive() ? ItoScaledDamage(DamageAmount) : DamageAmount;")
        self.assertLess(scaled_at, branch.index("Health = FMath::Max(Health - DamageAmount, 0);"))
        self.assertIn("else\n\t\t\t\tHealth = FMath::Max(Health - ItoDamageAmount, 0);", branch)
        # build_028: the game compiler rejects assignment to a by-value parameter.
        self.assertNotRegex(added(SICKLE), r"(?m)^\s*DamageAmount\s*=")
        self.assertIn("ItoDamage::Scale(float(DamageAmount), Owner, float(Health),", body(text, "private int ItoScaledDamage("))
        self.assertEqual(added(SICKLE).count("ItoScaledDamage(DamageAmount)"), 1)


class MoleStealthTests(unittest.TestCase):
    def test_companion_noise_and_touches_are_skipped(self):
        text = hunk_text(STEALTH)
        self.assertEqual(text.count("if (ItoSilentCompanion(Player) || ItoDetectionOff(Player))\n\t\t\treturn;"), 3)
        silent = body(text, "private bool ItoSilentCompanion(")
        self.assertIn('ItoSolo::IsCompanion(Player) && ItoSolo::ShouldAdapt(this, "GardenMoleStealth")', silent)
        mole = hunk_text(MOLE)
        self.assertEqual(mole.count("if (ItoIgnores(Player))\n\t\t\treturn;"), 5)
        self.assertIn("ItoSolo::IsCompanion(Player)", body(mole, "private bool ItoIgnores("))

    def test_human_may_gets_cover_only_from_a_real_bush(self):
        text = hunk_text(STEALTH)
        self.assertNotIn("ItoBushCover", text)
        self.assertNotIn("MoleStealthBushSettings", "\n".join(line for hunk in patcher.parse(diff_of(STEALTH)) for line in hunk.added + hunk.removed))
        original_choice = "if(ManagerComponent.bMayIsInsideCodysBush && !bIsSprinting)"
        if (REAL_GAME / "Nuts/Script" / STEALTH).exists():
            self.assertIn(original_choice, patched(STEALTH))


def rubber_band(cody_dead, may_dead, companion=None):
    """Mirror of the chase's dead flags: the solo companion counts as out of the race."""
    return cody_dead or companion == "Cody", may_dead or companion == "May"


class MoleChaseTests(unittest.TestCase):
    def test_companion_is_left_out_of_the_median(self):
        self.assertEqual(rubber_band(False, False, "May"), (False, True))
        self.assertEqual(rubber_band(False, False), (False, False))
        text = hunk_text(CHASE)
        self.assertIn("const bool bCodyIsDead = Cody.IsPlayerDead() || ItoOutOfRace(Game::GetCody());", text)
        self.assertIn("const bool bMayIsDead = May.IsPlayerDead() || ItoOutOfRace(Game::GetMay());", text)
        self.assertIn('ItoSolo::ShouldAdapt(this, "GardenMoleChase")', body(text, "private bool ItoOutOfRace("))


def mash_progress(rate, seconds, dt=1 / 60):
    """Mirror of CheckPlayerInputButtonMash outside the extra-multiplier phase."""
    value = 0.0
    for _ in range(int(seconds / dt)):
        if value < 1:
            value += (rate / 37) * dt
        if value > 0:
            value -= 0.075 * dt
    return value


class JoyTests(unittest.TestCase):
    def test_pinned_companion_rate_reaches_the_blob_window_and_full_progress(self):
        self.assertLess(mash_progress(0, 30), 0.01)
        self.assertGreaterEqual(mash_progress(9, 3), 0.35)
        self.assertGreaterEqual(mash_progress(9, 8), 1.0)

    def test_mash_pin_only_for_the_companion_cody(self):
        text = hunk_text(MASH)
        self.assertIn('bItoPinnedMash = ItoCoop::CompanionPartFor(Joy, MyPlayer.OtherPlayer, "GardenJoyMash"', text)
        self.assertIn(") == MyPlayer;", text)
        self.assertIn("float MashRate = ButtonMashHandleBlobDefault.MashRateControlSide;\n\t\tbItoPinnedMash = ItoSolo::IsCompanion(MyPlayer) && ItoSolo::ShouldAdapt(Joy, \"GardenJoyMash\");"
                      "\n\t\tif (bItoPinnedMash)\n\t\t\tMashRate = FMath::Max(MashRate, ItoCompanionMashRate);", text)

    def test_barriers_are_held_with_full_stick_input(self):
        text = hunk_text(BARRIER)
        self.assertIn('bItoHeld = ItoCoop::CompanionPartFor(Bulb, Game::GetMay(), "GardenRootBarrier"', text)
        self.assertIn("float RightXInput = BossPlantsComp.RightStickInput.X;\n\t\tif (bItoHeld)\n\t\t{\n\t\t\tLeftXInput = 1.f;\n\t\t\tRightXInput = 1.f;\n\t\t}", text)
        self.assertNotIn("ChangeValidActivator", added(BARRIER))

    def test_companion_enters_the_watered_boss_soil_through_the_original_handler(self):
        text = hunk_text(BOSS_SOIL)
        enter = body(garden(), "bool EnterBossSoil(")
        self.assertIn("!Bed.bIsUsable", enter)
        order = [enter.index(step) for step in ('ItoCoopTask::Post(Bed, "GardenAbilityJoy"', "ItoCoopTask::CanAct(Bed)", "ItoCompanionMove::Pound(", "Bed.GroundPounded(Player);")]
        self.assertEqual(order, sorted(order), "he walks there and pounds; the landing is applied only when the pound missed")
        self.assertIn('ItoCoop::EnterSeat(Player, this, "boss soil");', text)
        self.assertNotIn("TeleportActor", text)
        self.assertIn("ItoCoop::LeaveSeat(PlayerInSoil, this);", text)
        submerge = body(patched(BOSS_SOIL), "void SubmergeInBossSoil(")
        self.assertLess(submerge.index("OnPlayerSubmergedInBossSoil.Broadcast(PlayerInSoil);"), submerge.index("ItoCoopTask::Confirm(this,"))


def beam_hits(times, cooldown=1.0):
    """Mirror of ItoSickleCountsAsDash: one counted dash per second of sickle hits; three destroy the plant."""
    last, count = -10.0, 0
    for time in times:
        if time - last >= cooldown:
            last, count = time, count + 1
    return count


class BeamPlantTests(unittest.TestCase):
    def test_a_sickle_combo_counts_once_and_three_spaced_hits_destroy(self):
        self.assertEqual(beam_hits([0.0, 0.2, 0.4, 0.6]), 1)
        self.assertGreaterEqual(beam_hits([0.0, 1.1, 2.2]), 3)

    def test_rule_is_a_human_may_rule_through_the_original_dash_handler(self):
        text = hunk_text(BEAM)
        rule = body(text, "private void ItoSickleCountsAsDash(")
        self.assertIn('ItoCoop::CompanionFor(this, Game::GetMay(), "GardenTomatoTarget"', rule)
        self.assertIn(", false) == nullptr", rule)
        self.assertIn("OnHitByTomatoDash();", rule)
        self.assertIn("void OnCutWithSickle(int DamageAmount)\n\t{\n\t\tItoSickleCountsAsDash();", text)


def sweep_points(extent_x, extent_y, step=500.0):
    """Mirror of UItoGardenCompanionCapability.SweepPoint over one full cycle."""
    columns = max(1, int(2 * extent_x / step) + 1)
    rows = max(1, int(2 * extent_y / step) + 1)
    points = []
    for index in range(columns * rows):
        x = -extent_x + (index % columns + 0.5) * (2 * extent_x / columns)
        y = -extent_y + (index // columns + 0.5) * (2 * extent_y / rows)
        points.append((x, y))
    return points


class GardenCapabilityTests(unittest.TestCase):
    def test_sweep_covers_the_whole_flower_area_with_mays_paint_radius(self):
        for extent in ((400, 400), (1800, 900), (2500, 2500)):
            points = sweep_points(*extent)
            for gx in range(-extent[0], extent[0] + 1, 50):
                for gy in range(-extent[1], extent[1] + 1, 50):
                    self.assertLessEqual(min(math.dist((gx, gy), p) for p in points), 380.0, extent)

    def test_capability_is_gated_and_tagged(self):
        text = garden()
        self.assertIn('default CapabilityTags.Add(n"ItTakesOne");', text)
        self.assertIn("if (!ItoSolo::IsCompanion(Player) || !HasGardenAbility())\n\t\t\treturn EHazeNetworkActivation::DontActivate;", text)
        engage = body(text, "bool Engage(")
        self.assertIn("ItoCoop::CompanionFor(Target, Human, Family, Note) != Player", engage)
        self.assertIn("ItoConfig::IsOn(ItoConfig::AutoCompanion)", engage)

    def test_each_action_uses_the_original_api_after_the_owner_gate(self):
        text = garden()
        job = body(text, "bool IsWaterJob(")
        self.assertIn("!Comp.PlayerCanValidate(Player) || !NeedsWater(Comp)", job)
        pick = body(text, "void PickForMay(")
        self.assertLess(pick.index("IsWaterJob(Comp, Human)"), pick.index('Engage(Best, Human, "GardenWater"'))
        self.assertIn("HoldButtons(Hose.bWaterHoseActive);", body(text, "void Water("), "the hose fires, not a call on the target")
        cut = body(text, "void Cut(")
        self.assertLess(cut.index("!Comp.PlayerCanValidate(Player) || Comp.GetInvulnerableStatus(Player)"),
                        cut.index("SetCapabilityActionState(GardenSickle::SickleAttack, EHazeActionState::Active)"))
        self.assertNotIn("ApplyDamage", cut)
        self.assertLess(body(text, "bool IsVineJob(").index("!Comp.IsValidTarget()"), body(text, "bool IsVineJob(").index("return Actor."))
        self.assertIn("HoldButtons(", body(text, "void Vine("))
        self.assertIn("GetVineImpactComponent(Player)", body(text, "void DropJob("), "an original vine is let go by its own button only")

    def test_the_direct_impact_is_the_last_resort_behind_the_same_gates_and_never_on_enemies(self):
        text = garden()
        code = re.sub(r"//.*", "", text)
        direct = body(text, "void ActDirectly(")
        rest = code.replace(re.sub(r"//.*", "", direct), "")
        for call in ("BeginHitByWater(", "ApplyDamage(", "VineHit(", "VineConnected("):
            self.assertIn(call, direct)
            self.assertNotIn(call, rest, call)
        self.assertLess(direct.index("Wet.PlayerCanValidate(Player) && NeedsWater(Wet)"), direct.index("Wet.BeginHitByWater(WaterTime);"))
        self.assertLess(direct.index("Open.PlayerCanValidate(Player) && !Open.GetInvulnerableStatus(Player)"), direct.index("Open.ApplyDamage(CutDamage, Player, false);"))
        self.assertLess(direct.index("!Comp.IsValidTarget()"), direct.index("Comp.VineHit();"))
        elsewhere = body(text, "void TryElsewhere(")
        self.assertLess(elsewhere.index("Tries < SpotTries"), elsewhere.index("ActDirectly(Now);"))
        self.assertLess(elsewhere.index("if (bFight)"), elsewhere.index("ActDirectly(Now);"))

    def test_water_whitelist_excludes_moles_worms_and_hazards(self):
        needs = body(garden(), "bool NeedsWater(")
        for excluded in ("SleepingMole", "Worm", "BossGooBeamPlant", "SneakyBush", "Tomato", "TurretPlant", "MinigameCharacter"):
            self.assertNotIn(excluded, needs)
        self.assertIn("Soil.OptionalWaterImpactComponent == Comp && Soil.IsWaterable()", needs)
        self.assertIn("!Plant.bIsFinished", needs)

    def test_capability_never_completes_moves_players_or_writes_health(self):
        code = re.sub(r"//.*", "", garden())
        for forbidden in FORBIDDEN + ("TeleportActor", "SetActorLocation"):
            self.assertNotIn(forbidden, code, forbidden)

    def test_seed_sprayer_paint_mirrors_mays_capability(self):
        paint = body(garden(), "void PaintOnce(")
        for call in ("PaintWaterOnLocation(Point, PaintRadius)", "UpdateFullyPlanted(Soil)", "UpdatePercentageEvents(Soil)",
                     "GetSoilWateredPercentage(Soil)", "Soil.NetSetActiveAmount(1.f)", "Soil.SetActiveAmount(Alpha)", "Soil.NetApplyWaterImpact()"):
            self.assertIn(call, paint)


if __name__ == "__main__":
    unittest.main()


class PlantPartnerTests(unittest.TestCase):
    def test_companion_cody_plant_super_bounces_the_landing_human_may(self):
        text = patched(BOUNCY)
        landed = body(text, "void PlayerLandedOnBouncePad(")
        self.assertLess(landed.index("TimeLeftForSuperBounce = SuperBounceReactionTime;"), landed.index("ItoCompanionSuperBounce(Player);"))
        rule = body(text, "private void ItoCompanionSuperBounce(")
        self.assertIn("!bActive || bIsCharging || bBurstActivated || FireRate > 0 || OwnerPlayer == nullptr", rule)
        self.assertIn('ItoCoop::CompanionPartFor(this, Player, "GardenBouncyPlant"', rule)
        self.assertIn("!= OwnerPlayer", rule)
        self.assertLess(rule.index("ChargeAlpha = 1.f;"), rule.index("bIsCharging = true;"))
        release = patcher.decode_script((REAL_GAME / "Nuts" / "Script" / G / "ControllablePlants/BouncyPlant/BouncyPlantReleaseChargeCapability.as").read_bytes())[0]
        self.assertIn("if(BouncyPlant.TimeLeftForSuperBounce > 0.0f)", release)

    def test_log_flowers_and_dandelion_pads_accept_a_human_cody(self):
        flower = body(patched(FLOWER), "private void ItoKeepLogFlowerForHumanCody(")
        self.assertIn("!bIsLogSectionVariant || !bIsAttached || bIsFinished || WaterHoseComp.PlayerCanValidate(Game::GetMay())", flower)
        self.assertIn('ItoCoop::HumanCountsForBoth(this, Game::GetCody(), "GardenLogFlower")', flower)
        self.assertIn("WaterHoseComp.ChangeValidActivator(EHazeActivationPointActivatorType::May);", flower)
        pad = patched(PAD)
        level = body(pad, "float GetCurrentWaterLevel(")
        self.assertLess(level.index("if (ItoHumanCodyLaunches())"), level.index("return WateringPlant.WaterHoseComp.CurrentWaterLevel;"))
        rule = body(pad, "private bool ItoHumanCodyLaunches(")
        self.assertIn("ItoPadReach", rule)
        self.assertIn('ItoCoop::HumanCountsForBoth(WateringPlant, Game::GetCody(), "GardenLaunchPad")', rule)

    def test_stealth_checkpoint_plants_a_companion_cody_as_the_original_does(self):
        self.assertFalse((PATCHES / (CHECKPOINT + ".diff")).exists(), "the checkpoint is the original: Cody is the bush wherever he respawns")
        if (REAL_GAME / "Nuts/Script" / CHECKPOINT).exists():
            original, _ = patcher.decode_script((REAL_GAME / "Nuts/Script" / CHECKPOINT).read_bytes())
            self.assertLess(original.index("if(Player.IsCody() && LinkedSoil != nullptr)"), original.index("CodyBecomePlant_Local"))