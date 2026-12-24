"""Sap and match combat in The Tree and the Damage Multiplier.

The companion completes the human's sap or match with its own original weapon (May ignites sap the human Cody put on an
enemy, Cody saps what the human May aims at), confirmed by the batch's explosion or a scaled hit. The Damage Multiplier
scales the damage argument once per hit at each enemy family's own choke point. Python mirrors follow the script rules;
engine behavior is validated manually in game.
"""
import hashlib
import json
import re
import unittest

from helpers import REAL_GAME, ROOT, patcher
import prepare_game
import script_lint

MOD = ROOT / "mod"
SCRIPTS = MOD / "Script" / "ItTakesOne"
PATCHES = MOD / "patches"
ORIGINAL = REAL_GAME / "Nuts" / "Script"
SAP = (SCRIPTS / "ItoSapMatch.as").read_text(encoding="utf-8")
DAMAGE = (SCRIPTS / "ItoDamage.as").read_text(encoding="utf-8")
CONFIG = (SCRIPTS / "ItoConfig.as").read_text(encoding="utf-8")
SOLO = (SCRIPTS / "ItoSolo.as").read_text(encoding="utf-8")
REPORT = (SCRIPTS / "ItoReport.as").read_text(encoding="utf-8")
HUD = (SCRIPTS / "ItoHud.as").read_text(encoding="utf-8")
CONTEXT = (SCRIPTS / "ItoContext.as").read_text(encoding="utf-8")
MANIFEST = json.loads((MOD / "manifest.json").read_text(encoding="utf-8"))
PROFILES = json.loads((ROOT / "config" / "profiles.json").read_text(encoding="utf-8"))

WASP = "Cake/LevelSpecific/Tree/Wasps/Health/WaspHealthComponent.as"
BEETLE = "Cake/LevelSpecific/Tree/Beetle/Health/BeetleHealthComponent.as"
QUEEN = "Cake/LevelSpecific/Tree/Queen/Capabilities/QueenArmorCapability.as"
PLAYER = "Vino/Characters/PlayerCharacter.as"
# Enemy health outside the three Tree choke points above: Tree int or plain float health and the other chapters' enemies.
OTHER_DAMAGE = ["Cake/LevelSpecific/Tree/GliderSquirrel/GliderSquirrel.as", "Cake/LevelSpecific/Tree/Wasps/Spawning/WaspSpawner.as",
                "Cake/LevelSpecific/Garden/Sickle/Enemy/SickleCuttableComponent.as", "Cake/LevelSpecific/PlayRoom/Castle/CastleEnemy/CastleEnemy.as",
                "Cake/LevelSpecific/PlayRoom/GoldBerg/Pirate/CannonBallDamageableComponent.as", "Cake/FlyingMachine/FlyingMachineFlakProjectile.as",
                "Cake/LevelSpecific/Clockwork/FlyingBomb/FlyingBombExplodeCapability.as"]
DAMAGE_PATCHES = {WASP: "const float ScaledDamage = ItoDamage::Scale(Damage, Owner, HitPoints, \"wasp\");",
                  BEETLE: "FinalDamage = ItoDamage::Scale(FinalDamage, Owner, RemainingHealth, \"beetle\");",
                  QUEEN: "const float ScaledDamage = ItoDamage::Scale(DamageTaken, Queen, Component.HP, \"Queen armor \" + Component.GetName());"}
VALUE_PARAMETERS = {WASP: ("void TakeDamage(float Damage)", ["Damage"]), BEETLE: ("void TakeDamage(AHazeActor Attacker, float Damage,", ["Attacker", "Damage"]),
                    QUEEN: ("void HandleDamageTaken(", ["HitLocation", "HitComponent", "HitSocket", "DamageTaken"])}
FACTORS = [1, 2, 3, 5, 10, 20, 50, 100]


def body(text, signature):
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


def diff_of(rel):
    return (PATCHES / (rel + ".diff")).read_text(encoding="utf-8")


def added(rel):
    return [line.strip() for hunk in patcher.parse(diff_of(rel)) for line in hunk.added]


def patched(rel):
    original = ORIGINAL / rel
    text, _ = patcher.decode_script(original.read_bytes())
    return patcher.apply(text, diff_of(rel)).replace("\r\n", "\n")


def scale(damage, factor, solo=True):
    """Mirror of ItoDamage::Scale."""
    if damage <= 0 or not solo:
        return damage
    return min(damage * factor, 1e6) if factor > 1 else damage


class WaspHealth:
    """Mirror of UWaspHealthComponent.TakeDamage with the patch: cooldown gate, then one scaled hit, integer hit points."""

    def __init__(self, hit_points, cooldown=3.0):
        self.hit_points, self.cooldown, self.until, self.hits = hit_points, cooldown, -1.0, 0

    def take(self, damage, now, factor):
        if now < self.until:
            return
        damage = scale(damage, factor)
        self.hits += 1
        self.hit_points = max(0, self.hit_points - int(-(-damage // 1)))
        self.until = now + self.cooldown


class DamageMultiplierTests(unittest.TestCase):
    def test_1x_keeps_the_original_damage_and_other_factors_scale_it_once(self):
        for damage in (0.5, 1.0, 3.0, 7.25):
            self.assertEqual(scale(damage, 1), damage)
            for factor in FACTORS:
                self.assertEqual(scale(damage, factor), damage * factor)
        self.assertEqual(scale(50000.0, 100), 1e6, "saturates instead of overflowing")
        self.assertEqual(scale(0.0, 100), 0.0, "a zero hit stays zero")
        self.assertEqual(scale(-1.0, 100), -1.0, "never turns into healing or more")
        self.assertEqual(scale(4.0, 100, solo=False), 4.0, "co-op keeps the original damage")

    def test_a_chain_of_explosions_is_scaled_once_per_hit(self):
        wasp = WaspHealth(10)
        for now in (0.0, 0.05, 0.1):
            wasp.take(2.0, now, 3)
        self.assertEqual((wasp.hits, wasp.hit_points), (1, 4), "the original hurt cooldown drops the chained hits before the scale")
        wasp.take(2.0, 3.1, 3)
        self.assertEqual(wasp.hit_points, 0)

    def test_the_script_matches_the_mirror(self):
        scale_body = body(DAMAGE, "float Scale(")
        self.assertIn("if (Damage <= 0.f || !ItoSolo::IsSessionActive())\n\t\t\treturn Damage;", scale_body)
        self.assertIn("const int Factor = ItoConfig::Get(ItoConfig::DamageMultiplier);", scale_body)
        self.assertIn("Factor > 1 ? FMath::Min(Damage * Factor, MaxDamage) : Damage", scale_body)
        self.assertIn("const float MaxDamage = 1000000.f;", DAMAGE)
        self.assertNotIn("HitPoints", scale_body, "never writes health")
        self.assertNotIn("Health", scale_body.replace("HealthBefore", ""))
        for token in ("original damage ", "Damage Multiplier ", "final damage ", "health before "):
            self.assertIn(token, scale_body, "every hit is logged")
        self.assertIn("ItoContext::SetCombat(", scale_body)

    def test_each_enemy_choke_point_calls_it_once_and_nothing_else_does(self):
        callers = {}
        for diff in PATCHES.rglob("*.diff"):
            count = diff.read_text(encoding="utf-8").count("ItoDamage::Scale(")
            if count:
                callers[diff.relative_to(PATCHES).as_posix()[:-5]] = count
        self.assertEqual(callers, {rel: 1 for rel in [*DAMAGE_PATCHES, *OTHER_DAMAGE]})
        mod_callers = [path.name for path in SCRIPTS.glob("*.as") if "ItoDamage::Scale(" in path.read_text(encoding="utf-8")]
        self.assertEqual(mod_callers, [], "the mod never deals damage itself")
        for rel, line in DAMAGE_PATCHES.items():
            self.assertIn(line, added(rel))
            self.assertEqual(patcher.is_extension_only(diff_of(rel)), [], rel)
        for rel in DAMAGE_PATCHES:
            self.assertNotIn("Player", rel, "the player's own damage path is never touched")

    def test_the_patches_are_gated_listed_and_pinned(self):
        self.assertIn("ItoDamage::Scale", script_lint.GATED_ENTRY_POINTS)
        self.assertIn("ItoSolo::IsSessionActive()", body(DAMAGE, "float Scale("), "the gate the lint entry point stands for")
        paths = {entry["path"]: entry for entry in MANIFEST["patches"]}
        for rel in list(DAMAGE_PATCHES) + [PLAYER]:
            entry = paths["Nuts/Script/" + rel]
            self.assertEqual(entry["patch"], "patches/" + rel + ".diff")
            self.assertRegex(entry["patched_sha256"], "^[0-9a-f]{64}$")

    @unittest.skipUnless((ORIGINAL / WASP).is_file(), "game scripts not installed")
    def test_the_scale_runs_after_the_original_gates(self):
        wasp = body(patched(WASP), "void TakeDamage(")
        self.assertLess(wasp.index("return; // Can't be hurt again yet"), wasp.index("ItoDamage::Scale"))
        self.assertLess(wasp.index("ItoDamage::Scale"), wasp.index('CrumbParams.AddValue(n"Damage", Damage);'))
        beetle = body(patched(BEETLE), "void TakeDamage(")
        self.assertLess(beetle.index("BatchDamage = Damage;"), beetle.index("ItoDamage::Scale"), "the sap batch bookkeeping keeps the original value")
        self.assertLess(beetle.index("ItoDamage::Scale"), beetle.index('CrumbParams.AddValue(n"Damage", FinalDamage);'))
        queen = patched(QUEEN)
        armor = queen[queen.index("if (!Component.IgnoreDamage)"):]
        self.assertLess(armor.index("ItoDamage::Scale"), armor.index("NetHandleArmorDamageTaken("), "ignored armor never reaches the scale")
        for rel in DAMAGE_PATCHES:
            entry = next(e for e in MANIFEST["patches"] if e["path"] == "Nuts/Script/" + rel)
            original = (ORIGINAL / rel).read_bytes()
            self.assertEqual(hashlib.sha256(original).hexdigest(), entry["original_sha256"], rel)
            text, newline = patcher.decode_script(original)
            self.assertEqual(hashlib.sha256(patcher.encode_script(patcher.apply(text, diff_of(rel)), newline)).hexdigest(), entry["patched_sha256"], rel)

    @unittest.skipUnless((ORIGINAL / WASP).is_file(), "game scripts not installed")
    def test_no_value_parameter_is_assigned(self):
        """The compiler rejects it: "Expression is not an l-value" (build_028)."""
        for rel, (signature, parameters) in VALUE_PARAMETERS.items():
            function = body(patched(rel), signature)
            for parameter in parameters:
                self.assertIsNone(re.search(rf"(?<![\w.]){parameter}\s*(?:[-+*/]?=)(?!=)", function.replace(f"const float {parameter}", "")),
                                  f"{rel}: {parameter} is assigned")

    @unittest.skipUnless((ORIGINAL / WASP).is_file(), "game scripts not installed")
    def test_the_scaled_value_is_what_gets_applied_once(self):
        wasp = body(patched(WASP), "void TakeDamage(float Damage)")
        self.assertIn('if (ScaledDamage == Damage)\n\t\t\tCrumbParams.AddValue(n"Damage", Damage);\n\t\telse\n'
                      '\t\t\tCrumbParams.AddValue(n"Damage", ScaledDamage);', wasp)
        self.assertEqual(wasp.count("LeaveAndTriggerDelegateCrumb("), 1)
        queen = body(patched(QUEEN), "void HandleDamageTaken(")
        self.assertRegex(queen, r"if \(ScaledDamage == DamageTaken\)\s+NetHandleArmorDamageTaken\([^;]*DamageTaken, Component\);\s+else\s+"
                                r"NetHandleArmorDamageTaken\([^;]*ScaledDamage, Component\);")
        for function in (wasp, queen, body(patched(BEETLE), VALUE_PARAMETERS[BEETLE][0])):
            self.assertEqual(function.count("ItoDamage::Scale("), 1)

    def test_no_local_shadows_get_name(self):
        double = "\n".join(added("Vino/Interactions/DoubleInteractComponent.as"))
        weapon = (SCRIPTS / "ItoWeaponAssist.as").read_text(encoding="utf-8")
        for text in (double, weapon):
            self.assertNotRegex(text, r"(?:FString|FName)&?\s+Name\s*[=:;]")

    def test_the_option_reaches_every_entry_point(self):
        factor = body(CONFIG, "FItoOption DamageFactor(")
        self.assertIn('Choice("PLAYER", DamageMultiplier, "Damage Multiplier", Factors, 1, "x")', factor)
        self.assertIn('(Factor == 1 ? " (Default)" : "")', factor)
        state = body(CONFIG, "UItoConfigState State(")
        self.assertLess(state.index("InfiniteHealth"), state.index("Config.Options.Add(DamageFactor());"), "below Infinite Health")
        self.assertIn("return CVar_ItoDamageMultiplier.GetInt();", CONFIG)
        self.assertEqual(PROFILES["defaults"]["settings"]["damage_multiplier"], 1)
        self.assertEqual(prepare_game.RUNTIME_SETTINGS["damage_multiplier"], FACTORS)
        self.assertIn("ResetToDefaults", CONFIG, "Reset to Defaults restores the 1x default like every option")


class EnemyFamilyTests(unittest.TestCase):
    def test_every_tree_enemy_team_is_scanned(self):
        enemies = body(SAP, "void Enemies(")
        for team, family in (("Wasp::TeamName", "wasp"), ('n"LarvaTeam"', "larva"), ('n"SwarmTeam"', "swarm"), ('n"BeetleTeam"', "beetle"),
                             ('n"Queen"', "Queen")):
            self.assertIn(f'AddTeam({team}, "{family}", OutEnemies, OutFamilies);', enemies)
        self.assertIn("Member.IsActorDisabled() || !IsAlive(Member)", body(SAP, "void AddTeam("))

    @unittest.skipUnless((ORIGINAL / "Cake" / "LevelSpecific" / "Tree").is_dir(), "game scripts not installed")
    def test_the_teams_are_the_games_own(self):
        tree = ORIGINAL / "Cake" / "LevelSpecific" / "Tree"
        self.assertIn('const FName TeamName = n"WaspTeam";', (tree / "Wasps" / "WaspTypes.as").read_text(encoding="utf-8"))
        self.assertIn("JoinTeam(Wasp::TeamName)", (tree / "Wasps" / "Behaviours" / "WaspBehaviourComponent.as").read_text(encoding="utf-8"))
        for wasp in ("AIShieldWasp.as", "AIBomberWasp.as", "AIMortarWasp.as", "AIShootyWasp.as", "AIHeroWasp.as"):
            self.assertIn("UWaspBehaviourComponent", (tree / "Wasps" / wasp).read_text(encoding="utf-8"), wasp)
        self.assertIn('JoinTeam(n"LarvaTeam"', (tree / "Larvae" / "Behaviours" / "LarvaBehaviourComponent.as").read_text(encoding="utf-8"))
        self.assertIn('JoinTeam(n"SwarmTeam")', (tree / "Swarm" / "SwarmActor.as").read_text(encoding="utf-8"))
        self.assertIn('JoinTeam(n"BeetleTeam")', (tree / "Beetle" / "Behaviours" / "BeetleBehaviourComponent.as").read_text(encoding="utf-8"))
        self.assertIn('JoinTeam(n"Queen")', (tree / "Queen" / "QueenActor.as").read_text(encoding="utf-8"))

    def test_sapped_enemies_are_found_from_the_batches(self):
        mass = body(SAP, "float MassOn(")
        self.assertIn("return Wasp.SapMass;", mass)
        self.assertIn("IsIgnitable(Batch) && Batch.Target.Actor == Enemy", mass)
        self.assertIn("!Batch.bIsIgnited && !Batch.bWantsToExplode && !Batch.bHasExploded", body(SAP, "bool IsIgnitable("))
        self.assertIn("IsUnderBeetle(Batch, Found[Beetle])", body(SAP, "bool BestIgnition("), "the beetle is hurt by sap on the floor under it")


def best(candidates, human):
    """Mirror of the BestIgnition score: chain neighbors first, then mass, then the human's distance."""
    scored = []
    for name, position, mass in candidates:
        neighbors = sum(1 for other, where, _ in candidates if other != name and abs(where - position) <= 600)
        scored.append((neighbors * 1500 + mass * 100 - abs(human - position) * 0.5, name))
    return max(scored)[1] if scored else None


def ready(mass, quiet, manual=False):
    return manual or (mass >= 2 and quiet >= 0.25) or (mass >= 0.8 and quiet >= 0.7)


class IgnitionTests(unittest.TestCase):
    def test_a_chain_beats_a_nearer_lone_enemy_and_nearest_wins_otherwise(self):
        self.assertEqual(best([("lone", 200, 2), ("a", 2000, 2), ("b", 2400, 2)], 0), "a")
        self.assertEqual(best([("near", 300, 2), ("far", 3000, 2)], 0), "near")
        self.assertIsNone(best([], 0))

    def test_may_waits_while_the_human_is_still_spraying(self):
        self.assertFalse(ready(2.5, 0.1), "mass still growing")
        self.assertTrue(ready(2.5, 0.3))
        self.assertFalse(ready(1.0, 0.3))
        self.assertTrue(ready(1.0, 0.8), "a small batch the human left alone")
        self.assertTrue(ready(0.1, 0.0, manual=True), "Assist Puzzle does not wait")
        score = body(SAP, "bool BestIgnition(")
        self.assertIn("!bManual && !(Candidate.Mass >= ReadyMass && Quiet >= SettleTime) && !(Candidate.Mass >= LoneMass && Quiet >= LoneSettleTime)", score)
        self.assertIn("Candidate.Neighbors * 1500.f + Candidate.Mass * 100.f - Human.ActorLocation.Distance(Candidate.Batch.ActorLocation) * 0.5f", score)
        self.assertIn("<= ChainRadius", score)

    def test_the_match_is_the_crossbows_own_shot(self):
        fire = body(SAP, "void FireMatch(")
        order = [fire.index(token) for token in ("if (Wielder.bOverheating)", "AimAt(State, May, Start, AimComp, AimPoint)", "Crossbow.ShootMatch(Data);", "Reload.DeactivateMatch();",
                                                   "SwitchMatchSocket(May, Crossbow, Reload, EMatchWeaponSocketDefinition::MatchCrossbowSocket);",
                                                   "Crossbow.SetLoadedMatch(Reload);", 'May.SetCapabilityActionState(n"MatchShoot"', "State.Shots += 1;")]
        self.assertEqual(order, sorted(order))
        aim = body(SAP, "bool AimAt(")
        self.assertIn("GetAutoAimForTargetLine(", aim, "a sap batch is aimed like the player's own auto-aim")
        self.assertIn("Aim.AutoAimedAtComponent.Owner != State.Batch && Aim.AutoAimedAtComponent.Owner != State.Enemy", aim, "only a line that reaches the sap")
        self.assertIn("Data.bHoming = true;", fire)
        self.assertNotIn("ExplodeSap", SAP, "the explosion comes from the match's own hit")
        self.assertNotIn("TakeDamage", SAP)

    def test_impact_is_confirmed_by_the_explosion_or_a_scaled_hit(self):
        update = body(SAP, "void UpdateIgnite(")
        self.assertIn("Batch.bHasExploded || Batch.bWantsToExplode || Batch.bIsIgnited", update)
        self.assertIn("if (!Retry(State, Batch.Name.ToString()))", update)
        retry = body(SAP, "bool Retry(")
        self.assertIn("State.Shots >= ItoSapMatch::MaxShots", retry)
        self.assertIn("State.Backoff.Add(", retry, "a target out of reach is left for a while")
        self.assertIn("impact not confirmed", retry)
        confirm = body(SAP, "void ConfirmIgnition(")
        self.assertIn("ItoDamage::HitSince(State.Enemy, State.ShotAt, Original, Final, Factor)", confirm)
        self.assertIn("impact confirmed: ignition and explosion", confirm)
        self.assertIn("State.LastTarget != Target || State.LastTime < Since", body(DAMAGE, "bool HitSince("), "only a hit after the shot counts")


class SapTests(unittest.TestCase):
    def test_cody_saps_what_the_human_may_aims_at(self):
        watch = body(SAP, "void WatchMayAim(")
        self.assertIn("ItoSapMatch::AimedTarget(Player, Family, Point)", watch)
        self.assertIn("ItoSapMatch::IntentHold", watch, "a quick sweep of the aim does not start it")
        self.assertIn("ItoSapMatch::MassOn(Target) < ItoSapMatch::ReadyMass", body(SAP, "bool NeedsSap("), "reapplied only when it wore off")
        aimed = body(SAP, "AActor AimedTarget(")
        self.assertIn("!Wielder.bAiming || Wielder.TargetData.Component == nullptr", aimed)
        self.assertIn("Cast<ASapBatch>(Aimed)", aimed, "aiming at sap is May's own ignition")

    def test_the_sap_is_the_guns_own_projectile(self):
        fire = body(SAP, "void FireSap(")
        self.assertIn("SapQueryAimTarget(Cody, Muzzle, Direction)", fire)
        self.assertIn("SapQueryRay(Muzzle, Point + Direction * 50.f, Sap::Aim::SwarmSearchRadius, false)", fire)
        self.assertIn("Wielder.Weapon.FireProjectile(CalculateSapExitVelocity(Muzzle, Target), Target);", fire)
        self.assertIn("bReady = Sticks(Target, State.Enemy);", fire)
        self.assertIn('HasTag(n"SapStickable") || Target.Component.HasTag(n"TreeProjectileConsume")', body(SAP, "bool Sticks("),
                      "only a part that really takes sap")
        update = body(SAP, "void UpdateSap(")
        self.assertIn("Mass >= ItoSapMatch::ReadyMass", update)
        self.assertIn("const int MaxShots = bConsumer ? ItoSapMatch::MaxConsumeShots : ItoSapMatch::MaxSapShots;", update)
        self.assertIn("State.Shots >= MaxShots", update)


class SafetyTests(unittest.TestCase):
    def test_it_lives_on_the_human_and_needs_no_scope(self):
        self.assertIn('AddCapability(n"ItoSapMatchCapability");', "\n".join(added(PLAYER)))
        self.assertIn('Adaptation == "SapMatch"', body(SOLO, "TierOf("))
        self.assertIn("!ItoSolo::IsHuman(Player) || GetSapManager() == nullptr", body(SAP, "EHazeNetworkActivation ShouldActivate("))
        self.assertIn("!ItoSolo::IsHuman(Player) || GetSapManager() == nullptr", body(SAP, "EHazeNetworkDeactivation ShouldDeactivate("))

    def test_nothing_fires_in_cutscenes_menus_or_death(self):
        blocked = body(SAP, "FString Blocked(")
        for token in ("Game::IsInLoadingScreen()", "Gameplay::IsGamePaused()", "bIsControlledByCutscene", "GetActiveLevelSequenceActor()",
                      "IsPlayerDead(Human) || IsPlayerDead(Companion)", "Companion.GetAttachParentActor()"):
            self.assertIn(token, blocked)
        tick = body(SAP, "void TickActive(")
        self.assertLess(tick.index("ItoSapMatch::Blocked(Player, Companion())"), tick.index("UpdateTask(State);"))
        self.assertIn('Finish(State, "cancelled: " + Why, true);', tick)

    def test_switch_recall_unload_and_automatic_companion_off_cancel(self):
        self.assertIn("Finish(State, \"cancelled: the human changed", body(SAP, "void OnDeactivated("))
        task = body(SAP, "void UpdateTask(")
        self.assertIn("!System::IsValid(State.Enemy) || !ItoAssist::Owns(State.Enemy)", task)
        self.assertIn("Haze.IsActorDisabled()", body(SAP, "FString Gone("))
        self.assertIn("State.Mode == EItoAssistMode::Auto && !ItoConfig::IsOn(ItoConfig::AutoCompanion)", task)
        tick = body(SAP, "void TickActive(")
        self.assertIn("!ItoConfig::IsOn(ItoConfig::AutoCompanion) || ItoAssist::IsBusy()", tick)
        finish = body(SAP, "void Finish(")
        self.assertIn('ItoCompanionMove::Release("SapMatch", Outcome);', finish)
        self.assertIn("ItoAssist::Release(Enemy, Outcome);", finish)

    def test_assist_puzzle_does_one_shot_and_mechanisms_only_on_request(self):
        tick = body(SAP, "void TickActive(")
        self.assertIn("ItoAssist::AssistAge() >= ItoSapMatch::AssistDelay", tick)
        assist = body(SAP, "void AssistPuzzle(")
        self.assertIn("ItoSapMatch::BestIgnition(State, Player, Companion(), true, Target) && !MechanismIgnition(State, Target)", assist)
        self.assertIn("ItoSolo::ShouldAdaptOnRequest(", assist)
        self.assertIn("ItoAssist::RefuseAssist(", assist)
        self.assertIn("ItoAssist::AcceptAssist(", assist)
        self.assertNotIn("MechanismIgnition", body(SAP, "void WatchCody("), "a sap weight keeps its sap")
        self.assertNotIn("SapMechanismInView", body(SAP, "void WatchMayAim("))
        self.assertIn("if (Mode == EItoAssistMode::Manual)\n\t\t\tItoAssist::GrantAssist();", body(SAP, "bool Begin("))
        for start in ("void StartIgnite(", "void StartStrike(", "void StartSap("):
            self.assertIn("Begin(State, ", body(SAP, start))

    def test_telemetry_reaches_the_log_hud_and_reports(self):
        for token in ("target identified: ", "responsible: companion May", "responsible: companion Cody", "shot: May fires match ", "shot: Cody fires sap ",
                      "impact confirmed", "impact not confirmed", "result: "):
            self.assertIn(token, SAP)
        self.assertIn("ItoContext::SetCombat(Describe(), Text);", body(SAP, "void Telemetry("))
        self.assertIn("ItoDamage::Summary()", body(SAP, "FString Report("))
        self.assertIn('Field(Id, "combat", ItoSapMatch::Report());', REPORT)
        self.assertIn('"combat_events"', REPORT)
        self.assertIn('if (Context != nullptr && !Context.CombatState.IsEmpty())\n\t\t\tResult.Add("Combat: "', HUD, "combat shown only in combat")
        self.assertIn('Field(Id, "combat_state", Context.CombatState);', REPORT)
        self.assertIn("MaxCombatEvents", body(CONTEXT, "void SetCombat("), "a bounded history, not one line per frame")
        self.assertNotRegex(body(SAP, "void TickActive("), r"ItoLog::\w+\(", "the tick itself never logs")


if __name__ == "__main__":
    unittest.main()
