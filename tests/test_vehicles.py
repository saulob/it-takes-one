"""Infinite Health for the players' vehicles and mounts.

Each allied vehicle asks ItoVehicleHealth::Absorbs right before it subtracts a hit, so a fatal hit never reaches its
destroy path; a capability on the human keeps the bars full. Python mirrors follow the script rules; engine behavior is
validated manually in game.
"""
import hashlib
import json
import re
import unittest

from helpers import REAL_GAME, ROOT, patcher
import script_lint

MOD = ROOT / "mod"
SCRIPTS = MOD / "Script" / "ItTakesOne"
PATCHES = MOD / "patches"
ORIGINAL = REAL_GAME / "Nuts" / "Script"
HEALTH = (SCRIPTS / "ItoVehicleHealth.as").read_text(encoding="utf-8")
VEHICLES = (SCRIPTS / "ItoVehicles.as").read_text(encoding="utf-8")
SAP = (SCRIPTS / "ItoSapMatch.as").read_text(encoding="utf-8")
REPORT = (SCRIPTS / "ItoReport.as").read_text(encoding="utf-8")
MANIFEST = json.loads((MOD / "manifest.json").read_text(encoding="utf-8"))

BOAT = "Cake/LevelSpecific/Tree/Boat/TreeBoat.as"
MOUNT = "Cake/LevelSpecific/Tree/BeetleRiding/TreeBeetleRidingBeetle.as"
MACHINE = "Cake/FlyingMachine/FlyingMachine.as"
WHEEL_BOAT = "Cake/LevelSpecific/PlayRoom/GoldBerg/Pirate/WheelBoat/WheelBoatActor.as"
PLAYER = "Vino/Characters/PlayerCharacter.as"
# rel: (kind, damage, health, subtractions, death call after the subtraction)
ALLIED = {BOAT: ("boat", "Damage", "TreeBoatHealth", 1, "DestroyTreeBoat()"),
          MOUNT: ("beetle mount", "Damage", "Health", 2, "CrashOnGround("),
          MACHINE: ("flying machine", "Amount", "Health", 1, "NetDie()"),
          WHEEL_BOAT: ("wheel boat", "FinalDamageAmount", "Health", 1, "NetDie()")}
NEVER_PROTECTED = ("Cake/LevelSpecific/Tree/Beetle/Health/BeetleHealthComponent.as", "Cake/LevelSpecific/Tree/Wasps/Health/WaspHealthComponent.as",
                   "Cake/LevelSpecific/Tree/Queen/Capabilities/QueenArmorCapability.as")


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
    text, _ = patcher.decode_script((ORIGINAL / rel).read_bytes())
    return patcher.apply(text, diff_of(rel)).replace("\r\n", "\n")


def absorbs(damage, solo, infinite_health):
    """Mirror of ItoVehicleHealth::Absorbs."""
    if damage <= 0 or not solo:
        return False
    return infinite_health


class Vehicle:
    """Mirror of a patched vehicle hit: the original subtraction unless absorbed, then the original death test."""

    def __init__(self, health, max_health=12.0):
        self.health, self.max_health, self.destroyed = health, max_health, False

    def hit(self, damage, solo=True, infinite_health=True):
        if not absorbs(damage, solo, infinite_health):
            self.health -= damage
        if self.health <= 0:
            self.destroyed = True

    def refill(self, protecting=True):
        """Mirror of ItoVehicles::Refill from the capability tick."""
        if protecting and not self.destroyed and 0 < self.health < self.max_health:
            self.health = self.max_health


class AbsorbTests(unittest.TestCase):
    def test_fatal_damage_is_prevented_and_the_bar_stays_full(self):
        boat = Vehicle(1.0)
        boat.hit(12.0)
        self.assertFalse(boat.destroyed, "a fatal hit never reaches the destroy path")
        self.assertEqual(boat.health, 1.0)
        boat.refill()
        self.assertEqual(boat.health, 12.0)
        for _ in range(50):
            boat.hit(3.0)
        self.assertEqual((boat.health, boat.destroyed), (12.0, False))

    def test_infinite_health_off_and_co_op_keep_the_original_behaviour(self):
        for solo, infinite in ((True, False), (False, True), (False, False)):
            boat = Vehicle(12.0)
            for _ in range(4):
                boat.hit(3.0, solo, infinite)
                boat.refill(protecting=solo and infinite)
            self.assertEqual((boat.health, boat.destroyed), (0.0, True), (solo, infinite))
        self.assertFalse(absorbs(0.0, True, True), "a zero hit is not counted")

    def test_a_vehicle_on_its_death_path_is_not_revived(self):
        boat = Vehicle(2.0)
        boat.hit(3.0, infinite_health=False)
        boat.refill()
        self.assertTrue(boat.destroyed)
        self.assertLessEqual(boat.health, 0.0)

    def test_the_script_matches_the_mirror(self):
        absorb = body(HEALTH, "bool Absorbs(")
        self.assertIn("if (Damage <= 0.f || !ItoSolo::IsSessionActive())\n\t\t\treturn false;", absorb)
        self.assertIn("const bool bProtect = ItoConfig::IsOn(ItoConfig::InfiniteHealth);", absorb)
        self.assertTrue(absorb.rstrip("}\n\t ").endswith("return bProtect;"))
        self.assertNotRegex(absorb, r"\bHealth\s*[-+*/]?=(?!=)", "never writes the vehicle's health")
        refill = body(VEHICLES, "void Refill(")
        self.assertIn("if (!Vehicle.bAlive || Vehicle.Health >= Vehicle.MaxHealth)\n\t\t\treturn;", refill)
        self.assertIn("WheelBoat.AddHealth(WheelBoat.MaxHealth - WheelBoat.Health);", refill, "the wheel boat's own repair path")

    def test_no_new_menu_option(self):
        self.assertIn("ItoConfig::InfiniteHealth", HEALTH)
        config = (SCRIPTS / "ItoConfig.as").read_text(encoding="utf-8")
        self.assertNotIn("Vehicle", config)


class PatchTests(unittest.TestCase):
    def test_each_allied_vehicle_asks_before_every_subtraction(self):
        for rel, (kind, damage, health, count, _) in ALLIED.items():
            lines = added(rel)
            self.assertIn("import ItTakesOne.ItoVehicleHealth;", lines, rel)
            guard = f'if (!ItoVehicleHealth::Absorbs(this, "{kind}", {damage}, {health}))'
            self.assertEqual(lines.count(guard), count, rel)
            self.assertEqual(lines.count(f"{health} -= {damage};"), count, "the original subtraction survives under the guard")
            self.assertEqual(patcher.is_extension_only(diff_of(rel)), [], rel)

    def test_only_the_allied_vehicles_are_patched(self):
        callers = sorted(diff.relative_to(PATCHES).as_posix()[:-5] for diff in PATCHES.rglob("*.diff")
                         if "ItoVehicleHealth::Absorbs(" in diff.read_text(encoding="utf-8"))
        self.assertEqual(callers, sorted(ALLIED))
        for rel in NEVER_PROTECTED:
            path = PATCHES / (rel + ".diff")
            if path.is_file():
                self.assertNotIn("ItoVehicleHealth", path.read_text(encoding="utf-8"), "enemies and bosses keep their damage")
        mod_callers = [path.name for path in SCRIPTS.glob("*.as") if "ItoVehicleHealth::Absorbs(" in path.read_text(encoding="utf-8")]
        self.assertEqual(mod_callers, [])

    def test_the_patches_are_gated_listed_and_pinned(self):
        self.assertIn("ItoVehicleHealth::Absorbs", script_lint.GATED_ENTRY_POINTS)
        self.assertIn("ItoSolo::IsSessionActive()", body(HEALTH, "bool Absorbs("), "the gate the lint entry point stands for")
        paths = {entry["path"]: entry for entry in MANIFEST["patches"]}
        for rel in list(ALLIED) + [PLAYER]:
            entry = paths["Nuts/Script/" + rel]
            self.assertEqual(entry["patch"], "patches/" + rel + ".diff")
            self.assertRegex(entry["patched_sha256"], "^[0-9a-f]{64}$")
        listed = [entry["path"] for entry in MANIFEST["patches"]]
        self.assertEqual(listed, sorted(listed))

    @unittest.skipUnless((ORIGINAL / BOAT).is_file(), "game scripts not installed")
    def test_the_guard_runs_before_the_death_test_and_after_the_original_gates(self):
        for rel, (kind, damage, health, _, death) in ALLIED.items():
            text = patched(rel)
            guard = text.index(f'ItoVehicleHealth::Absorbs(this, "{kind}"')
            self.assertLess(guard, text.index(death, guard), rel)
        boat = patched(BOAT)
        self.assertLess(boat.index("!bIndestructible && Game::GetMay().GetGodMode() != EGodMode::God"), boat.index("ItoVehicleHealth::Absorbs"))
        self.assertLess(boat.index("ItoVehicleHealth::Absorbs"), boat.index("TreeBoatHealth <= 0.f"))
        wheel = patched(WHEEL_BOAT)
        self.assertLess(wheel.index("FinalDamageAmount = 0"), wheel.index("ItoVehicleHealth::Absorbs"))
        machine = patched(MACHINE)
        self.assertLess(machine.index("if (!CanPlayerBeDamaged(Game::GetCody()))"), machine.index("ItoVehicleHealth::Absorbs"))

    @unittest.skipUnless((ORIGINAL / BOAT).is_file(), "game scripts not installed")
    def test_hit_effects_and_scripted_destructions_are_untouched(self):
        for rel in ALLIED:
            for hunk in patcher.parse(diff_of(rel)):
                for line in hunk.removed:
                    self.assertRegex(line.strip(), r"^\w+ -= \w+;$", f"{rel}: only the subtraction moves under the guard")
        mount = patched(MOUNT)
        for call, crumb in (("void CrashInAir(", 'n"Crumb_CrashInAir"'), ("void Fall(", 'n"Crumb_Fall"')):
            crash = body(mount, call)
            self.assertTrue(crash.lstrip("{ \t\n").startswith('if (ItoVehicleHealth::PreventsCrash(this, "beetle mount"'), "only the Infinite Health guard is added")
            self.assertIn(crumb, crash, "with the cheat off or in a cutscene the original crash still runs")

    @unittest.skipUnless((ORIGINAL / BOAT).is_file(), "game scripts not installed")
    def test_the_pinned_hashes_match(self):
        for rel in ALLIED:
            entry = next(e for e in MANIFEST["patches"] if e["path"] == "Nuts/Script/" + rel)
            original = (ORIGINAL / rel).read_bytes()
            self.assertEqual(hashlib.sha256(original).hexdigest(), entry["original_sha256"], rel)
            text, newline = patcher.decode_script(original)
            self.assertEqual(hashlib.sha256(patcher.encode_script(patcher.apply(text, diff_of(rel)), newline)).hexdigest(), entry["patched_sha256"], rel)


class CoverageTests(unittest.TestCase):
    def test_the_inventory_lists_only_the_players_vehicles(self):
        collect = body(VEHICLES, "void Collect(")
        classes = re.findall(r"GetAllActorsOfClass\((\w+)::StaticClass\(\)", collect)
        self.assertEqual(classes, ["ATreeBoat", "ATreeBeetleRidingBeetle", "AFlyingMachine", "AWheelBoatActor"])
        for enemy in ("UBeetleHealthComponent", "Hazeboy", "Wasp", "Queen", "Boss"):
            self.assertNotIn(enemy, collect)

    @unittest.skipUnless((ORIGINAL / MOUNT).is_file(), "game scripts not installed")
    def test_the_mount_beetle_and_the_boss_beetle_are_different_classes(self):
        mount = (ORIGINAL / MOUNT).read_text(encoding="utf-8")
        self.assertNotIn("UBeetleHealthComponent", mount)
        self.assertIn("Cast<ATreeBeetleRidingBeetle>(Member) != nullptr", body(SAP, "void AddTeam("), "the mount is never a target")
        self.assertIn("UBeetleHealthComponent::Get(Member) != nullptr", body(SAP, "AActor BeetleBoss("), "the boss is found by its health component")

    def test_it_follows_the_human_through_switches_respawns_and_checkpoints(self):
        self.assertIn('AddCapability(n"ItoVehicleHealthCapability");', "\n".join(added(PLAYER)))
        capability = VEHICLES[VEHICLES.index("class UItoVehicleHealthCapability"):]
        self.assertIn("if (!ItoSolo::IsHuman(Player))", body(capability, "EHazeNetworkActivation ShouldActivate("))
        self.assertIn("if (!ItoSolo::IsHuman(Player))", body(capability, "EHazeNetworkDeactivation ShouldDeactivate("))
        tick = body(capability, "void TickActive(")
        self.assertIn("ItoVehicles::Collect(Found);", tick, "the vehicles are found again on every scan, never cached across a load")
        self.assertNotIn("TArray<FItoVehicle>", capability[:capability.index("void Setup(")])
        self.assertIn("!ItoVehicleHealth::IsProtecting()", tick)

    def test_no_log_spam(self):
        self.assertIn('ItoLog::Limited("vehicle:" + System::GetPathName(Vehicle), 1.f,', body(HEALTH, "bool Absorbs("))
        self.assertIn("ItoLog::Limited(", body(HEALTH, "void NoteRefill("))
        capability = VEHICLES[VEHICLES.index("class UItoVehicleHealthCapability"):]
        self.assertNotRegex(body(capability, "void TickActive("), r"ItoLog::\w+\(")
        self.assertIn("< ScanInterval", body(capability, "void TickActive("), "a few scans a second, not one per frame")
        self.assertIn("const float ScanInterval = 0.25f;", capability)

    def test_reports_carry_the_vehicle_state(self):
        self.assertIn('Field(Id, "vehicle", ItoVehicles::Report());', REPORT)
        report = body(VEHICLES, "FString Report(")
        for token in ("current ", "health ", "ItoVehicleHealth::Summary()"):
            self.assertIn(token, report)
        summary = body(HEALTH, "FString Summary(")
        for token in ("Infinite Health ", "damage received ", "prevented "):
            self.assertIn(token, summary)


if __name__ == "__main__":
    unittest.main()
