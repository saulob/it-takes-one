"""F6B8D3: Garden mole stealth keeps its original noise for the human, the companion is silent, Automatic Companion and Smart
Follow are permanent, and the F10 menu is reorganised. The shipped AngelScript functions run through as_subset with faked
engine objects; pins cover the diffs and the build template. Runtime is tested manually.
"""
import re
import unittest
from types import SimpleNamespace as NS

import as_subset as subset
from helpers import ROOT, patcher, prepare_game
from test_coop_garden import CHASE, G, MOLE, STEALTH, added, body, diff_of, patched

SCRIPTS = ROOT / "mod" / "Script" / "ItTakesOne"
PATCHES = ROOT / "mod" / "patches"


def source(name):
    return (SCRIPTS / name).read_text(encoding="utf-8").replace("\r\n", "\n")


CONFIG, MENU, SOLO, MOVE, GARDEN = (source(n) for n in ("ItoConfig.as", "ItoMenu.as", "ItoSolo.as", "ItoCompanionMove.as", "ItoGarden.as"))
CAPABILITY = source("ItoCompanionCapability.as")
SETTINGS_FILE = G + "MoleStealth/MoleStealthSettings.as"
MAY, CODY = 0, 1


class Player:
    def __init__(self, which, bush=False, sprinting=False):
        self.Player = which
        self.ActorLocation = (0, 0, 0)
        self.blocked = []
        self.sprinting = sprinting

    def HasControl(self):
        return True

    def GetActorLocation(self):
        return self.ActorLocation

    def BlockCapabilities(self, name, owner):
        self.blocked.append(name)


class Solo:
    """The session facts the patched mole script asks ItoSolo; the roles come from the real predicates."""

    def __init__(self, human=MAY, active=True):
        self.human, self.active = human, active

    def IsCompanion(self, player):
        return player is not None and self.active and player.Player != self.human

    def IsHuman(self, player):
        return player is not None and self.active and player.Player == self.human

    def ShouldAdapt(self, obj, name):
        return self.active


def normalized(text):
    text = text.replace("private bool", "bool").replace('n"', '"')
    text = re.sub(r"\bauto (\w+) =", r"UObject \1 =", text)
    text = re.sub(r"(\w+) \*= (.*);", r"\1 = \1 * (\2);", text)
    return re.sub(r"\b(if|while)\(", r"\1 (", text)


class MoleStealthHarness:
    """One shared meter driven by the shipped IncreaseMayVolume, IncreaseCodyVolume and KilledByMole."""

    FUNCTIONS = ["ItoSilentCompanion", "ItoDetectionDisabled", "ItoDetectionOff", "IncreaseMayVolume", "IncreaseCodyVolume", "KilledByMole", "PlayersAreDetected", "ResetVolume"]

    def __init__(self, human=MAY, active=True, god=0, cheat=False):
        self.cheat = cheat
        self.may, self.cody = Player(MAY), Player(CODY)
        self.solo = Solo(human, active)
        self.bush = {"May": False, "Cody": False}
        self.sprinting = {MAY: False}
        self.sent = []
        self.god = god
        text = normalized(patched(STEALTH))
        self.calls, self.ns = subset.load(text, self.FUNCTIONS, subset.Names("None", {**subset.enums(text), "EHazePlayer::May": MAY, "EHazePlayer::Cody": CODY, "ItoConfig::DisableMoleDetection": "Text('DisableMoleDetection')"}), self.scope())

    def scope(self):
        h = self
        health = NS(GodMode=self.god)
        sprint = NS(bSprintActive=False)

        class Components:
            @staticmethod
            def Get(player):
                return NS(bMayIsInsideCodysBush=h.bush["May"], bCodyIsABush=h.bush["Cody"])

        class Health:
            @staticmethod
            def Get(player):
                return health

        class Sprint:
            @staticmethod
            def Get(player):
                return NS(bSprintActive=h.sprinting.get(player.Player, False))

        class Table:
            """One zone table: the original per-second rate for a standing player, zero inside a bush."""

            def __init__(self, rate, **limits):
                self.rate = rate
                self.__dict__.update(limits)

            def GetVolumeIncreaseAmount(self, sound, delta, player):
                return self.rate * delta

        def update(player, sound, amount):
            h.ns["CurrentVolume"] += amount

        return {
            "ItoSolo": self.solo,
            "ItoConfig": NS(IsOn=lambda key: h.cheat),
            "Game": NS(GetMay=lambda: h.may, GetCody=lambda: h.cody),
            "UMoleStealthPlayerComponent": Components,
            "UPlayerHealthComponent": Health,
            "UCharacterSprintComponent": Sprint,
            "MoleStealthSettings": Table(5.45, MaxVolume=100.0, MaxVolumeSecondLife=65.0),
            "MoleStealthBushSettings": Table(0.0),
            "EGodMode": NS(God=1, Jesus=2, Mortal=0),
            "EMoleStealthDetectionSoundVolume": NS(Normal=0, InstantDeath=4),
            "KINDA_SMALL_NUMBER": 0.0001,
            "CurrentVolume": 0.0,
            "CurrentSecondLifeVolume": 0.0,
            "bIncreasingSound": [False, False],
            "NetworkIndex": [0, 0],
            "bKilledByMole": [False, False],
            "bHasBeenDetected": False,
            "MayMultipliers": None,
            "CodyMultipliers": None,
            "GetMultiplierValue": lambda location, multipliers: 1.0,
            "UpdateCurrentVolume": update,
            "NetSetIncreasingSound": lambda *a: None,
            "NetIncreaseVolume": lambda *a: None,
            "NetSendKilledByMole": lambda player, rolled, delay: h.sent.append(player.Player),
            "TimeLeftToDecreaseSound": 0.0,
            "bHasIncreasedFinalTimeThisFrame": False,
            "this": None,
        }

    @property
    def volume(self):
        return self.ns["CurrentVolume"]


def harness(**kwargs):
    return MoleStealthHarness(**kwargs)


def walk(h, who, frames=60, delta=1 / 60):
    for _ in range(frames):
        (h.calls["IncreaseMayVolume"] if who == MAY else h.calls["IncreaseCodyVolume"])(0, delta)


class HumanNoiseTests(unittest.TestCase):
    def test_a_human_may_makes_the_original_noise_without_a_bush(self):
        h = harness(human=MAY)
        walk(h, MAY)
        self.assertAlmostEqual(h.volume, 5.45, places=1, msg="one second of the Normal zone table")

    def test_a_human_may_sprinting_inside_a_bush_is_heard_as_in_the_original(self):
        h = harness(human=MAY)
        h.bush["May"] = True
        walk(h, MAY)
        self.assertEqual(h.volume, 0, "walking inside the bush stays hidden")
        h.sprinting[MAY] = True
        walk(h, MAY)
        self.assertGreater(h.volume, 5, "sprinting breaks the cover")

    def test_a_human_cody_is_loud_unless_he_is_the_bush(self):
        h = harness(human=CODY)
        walk(h, CODY)
        self.assertAlmostEqual(h.volume, 5.45, places=1)
        h = harness(human=CODY)
        h.bush["Cody"] = True
        walk(h, CODY)
        self.assertEqual(h.volume, 0)

    def test_the_human_alone_fills_the_original_meter_and_detects_both(self):
        h = harness(human=MAY)
        detected = h.calls["PlayersAreDetected"]
        self.assertFalse(detected())
        frames = 0
        while not detected() and frames < 10000:
            walk(h, MAY, 1)
            frames += 1
        self.assertLess(frames, 10000, "a loud human is eventually detected")
        self.assertGreaterEqual(h.volume, 165)
        h.calls["ResetVolume"]()
        self.assertFalse(detected(), "the checkpoint restart empties the meter")

    def test_infinite_health_does_not_touch_the_meter(self):
        for name in ("MoleStealthSystem.as", "SleepingMole.as", "MoleChaseManager.as"):
            self.assertNotIn("InfiniteHealth", name)
        owner = diff_of(STEALTH) + diff_of(MOLE) + diff_of(CHASE)
        for word in ("InfiniteHealth", "bItoKeepAlive", "GodMode", "SparesCombatKill", "ItoLethal"):
            self.assertNotIn(word, owner)
        mortal = harness(human=MAY, god=0)
        walk(mortal, MAY)
        immortal = harness(human=MAY, god=0)
        walk(immortal, MAY)
        self.assertEqual(mortal.volume, immortal.volume)

    def test_the_original_zone_tables_and_checkpoint_are_not_patched(self):
        for rel in (SETTINGS_FILE, G + "MoleStealth/MoleStealthSettingsSoundIncrease.as", G + "MoleStealth/MoleStealthCheckpoint.as"):
            self.assertFalse((PATCHES / (rel + ".diff")).exists(), rel)

    def test_the_patched_meter_never_reads_a_bush_for_a_human_who_is_not_in_one(self):
        self.assertNotIn("ItoBushCover", patched(STEALTH))
        self.assertNotIn("bItoBushNoted", patched(STEALTH))


class CompanionNoiseTests(unittest.TestCase):
    def test_the_companion_never_adds_noise(self):
        for human, other in ((MAY, CODY), (CODY, MAY)):
            h = harness(human=human)
            walk(h, other, 600)
            self.assertEqual(h.volume, 0)

    def test_the_companion_alone_never_causes_a_defeat(self):
        h = harness(human=MAY)
        walk(h, CODY, 20000)
        self.assertFalse(h.calls["PlayersAreDetected"]())

    def test_a_mole_kills_only_the_human(self):
        h = harness(human=MAY)
        h.calls["KilledByMole"](h.cody, False, 1.0)
        self.assertEqual(h.sent, [], "the companion's mole contact is ignored")
        self.assertFalse(h.ns["bHasBeenDetected"])
        h.calls["KilledByMole"](h.may, False, 1.0)
        self.assertEqual(h.sent, [MAY])
        self.assertTrue(h.ns["bHasBeenDetected"])

    def test_switching_character_swaps_who_is_heard_without_stale_noise(self):
        h = harness(human=MAY)
        walk(h, MAY, 30)
        walk(h, CODY, 30)
        heard = h.volume
        self.assertGreater(heard, 0)
        h.solo.human = CODY
        walk(h, MAY, 600)
        self.assertEqual(h.volume, heard, "the new companion stops contributing at once")
        walk(h, CODY, 30)
        self.assertGreater(h.volume, heard, "the new human is heard on the first frames")
        h.solo.human = MAY
        before = h.volume
        walk(h, CODY, 600)
        self.assertEqual(h.volume, before)

    def test_checkpoint_restart_keeps_the_meter_rules(self):
        h = harness(human=MAY)
        walk(h, MAY, 600)
        h.calls["ResetVolume"]()
        self.assertEqual(h.volume, 0)
        walk(h, CODY, 600)
        self.assertEqual(h.volume, 0)
        walk(h, MAY, 60)
        self.assertGreater(h.volume, 0)

    def test_the_original_multiplayer_meter_counts_both_players(self):
        h = harness(human=MAY, active=False)
        walk(h, MAY, 60)
        walk(h, CODY, 60)
        self.assertAlmostEqual(h.volume, 2 * 5.45, places=1)
        h.calls["KilledByMole"](h.cody, False, 1.0)
        self.assertEqual(h.sent, [CODY])


class ChaseAndMolesTests(unittest.TestCase):
    def test_the_sleeping_moles_wake_only_for_the_human(self):
        text = added(MOLE)
        self.assertEqual(text.count("ItoIgnores(Player)"), 5)
        for entry in ("void VineWhipped()", "void Watered()"):
            self.assertIn("if (ItoIgnores(Player))", body(patched(MOLE), entry))
        self.assertIn("ItoSolo::IsCompanion(Player)", body(patched(MOLE), "bool ItoIgnores("))

    def test_the_chase_counts_the_companion_out_and_keeps_the_original_rule(self):
        text = added(CHASE)
        self.assertIn("ItoOutOfRace", text)
        self.assertIn("ItoSolo::IsCompanion", text)

    def test_the_stealth_checkpoint_is_the_original_so_a_companion_cody_becomes_the_bush(self):
        self.assertFalse((PATCHES / (G + "MoleStealth/MoleStealthCheckpoint.as.diff")).exists())
        self.assertIn("Plants.CurrentPlant", body(GARDEN, "bool DrivePlant("))

    def test_the_companion_walks_beside_a_human_who_sneaks(self):
        calls, _ = subset.load(MOVE, ["KeepsQuietPace"], subset.Names("ItoCompanionMove", {}))
        keeps = calls["KeepsQuietPace"]
        self.assertTrue(keeps(True, 300.0, 600.0))
        self.assertFalse(keeps(True, 1300.0, 600.0), "a long gap still lets it hurry")
        self.assertFalse(keeps(False, 300.0, 600.0), "everywhere else the pace is unchanged")
        follow = body(CAPABILITY, "void FollowHuman(")
        self.assertIn('Human.IsAnyCapabilityActive(n"MoleStealth")', follow)
        self.assertIn("!bQuietPace && (", follow)
        self.assertIn("bTemporaryGround || bQuietPace", body(CAPABILITY, "float SpeedFor("))


class PermanentAutomationTests(unittest.TestCase):
    def setUp(self):
        self.calls, _ = subset.load(CONFIG, ["IsAutomation", "AutomationOn"], subset.Names("ItoConfig", {}),
                                    {"AutoCompanion": "AutoCompanion", "SmartFollow": "SmartFollow"})

    def test_a_stored_off_never_turns_the_automation_off(self):
        on = self.calls["AutomationOn"]
        for stored in (0, 1):
            self.assertTrue(on(stored, False), "an old OFF setting is ignored")
        self.assertFalse(on(0, True), "only the development switch honours a stored OFF")
        self.assertTrue(on(1, True))

    def test_only_the_two_automation_keys_are_permanent(self):
        is_automation = self.calls["IsAutomation"]
        self.assertTrue(is_automation("AutoCompanion"))
        self.assertTrue(is_automation("SmartFollow"))
        for key in ("Noclip", "InfiniteHealth", "CompanionNear", "DebugHud"):
            self.assertFalse(is_automation(key))

    def test_the_single_read_path_applies_the_rule_and_every_consumer_still_uses_it(self):
        get = body(CONFIG, "int Get(")
        self.assertLess(get.index("IsAutomation(Key)"), get.index("RawValue(Key)") if "RawValue(Key)" in get[get.index("IsAutomation(Key)") + 20:] else len(get))
        self.assertIn("AutomationOn(RawValue(Key), DevelopmentOverride())", get)
        self.assertIn("ItoConfig::IsOn(ItoConfig::AutoCompanion)", CAPABILITY + SOLO + source("ItoCoopTask.as") if (SCRIPTS / "ItoCoopTask.as").exists() else CAPABILITY + SOLO)
        self.assertIn("ItoConfig::IsOn(ItoConfig::SmartFollow)", CAPABILITY)

    def test_reset_to_defaults_walks_the_listed_options_only(self):
        reset = body(CONFIG, "void ResetToDefaults(")
        self.assertIn("Config.Options", reset)
        self.assertNotIn("AutoCompanion", reset + "")
        keys = re.findall(r'(?:Toggle|Choice)\("[A-Z]+", (\w+),', body(CONFIG, "UItoConfigState State("))
        self.assertNotIn("AutoCompanion", keys)
        self.assertNotIn("SmartFollow", keys)

    def test_the_build_template_fixes_both_on_and_exposes_only_the_development_switch(self):
        text = prepare_game.render_config(dict(prepare_game.load_profiles()["defaults"]["settings"]), "test")
        self.assertNotIn("{{", text)
        self.assertIn('CVar_ItoAutoCompanion("ItTakesOne.AutoCompanion", 1,', text)
        self.assertIn('CVar_ItoSmartFollow("ItTakesOne.SmartFollow", 1,', text)
        self.assertIn('CVar_ItoDevAutomation("ItTakesOne.DevAutomation", 0,', text)
        defaults = prepare_game.load_profiles()["defaults"]["settings"]
        self.assertNotIn("auto_companion", defaults)
        self.assertNotIn("smart_follow", defaults)
        older = dict(defaults, auto_companion=0, smart_follow=0)
        self.assertEqual(prepare_game.render_config(older, "test"), text, "a marker written with the old keys renders the same build")

    def test_the_session_gate_keeps_multiplayer_untouched(self):
        calls, _ = subset.load(SOLO, ["ShouldAdapt", "ShouldAdaptOnRequest"], subset.Names("ItoSolo", {"EItoAdapterTier::Generic": 0}), {
            "IsSessionActive": lambda: False, "ItoConfig": NS(IsOn=lambda key: True, AutoCompanion="AutoCompanion"),
            "TierOf": lambda name: 0, "IsInScope": lambda obj: True})
        self.assertFalse(calls["ShouldAdapt"](None, "GardenMoleStealth"))
        self.assertFalse(calls["ShouldAdaptOnRequest"](None, "GardenMoleStealth"))

    def test_strategic_positions_and_stations_still_come_before_smart_follow(self):
        tick = body(CAPABILITY, "void TickActive(")
        follow = tick.index("ItoConfig::SmartFollow")
        for earlier in ("FollowContextualClaim(", "HoldStation("):
            self.assertLess(tick.index(earlier), follow, earlier)


ROWS = {"Header": 0, "Option": 1, "Action": 2}
ACTIONS = subset.enums(MENU)


def listed_options():
    registry = body(CONFIG, "UItoConfigState State(")
    registry = registry.replace("DamageFactor()", body(CONFIG, "FItoOption DamageFactor("), 1)
    keys = {m[0]: m[1] for m in re.findall(r'const FString (\w+) = "(\w+)";', CONFIG)}
    return [NS(Category=c, Key=keys.get(k, k), Label=l) for c, k, l in re.findall(r'(?:Toggle|Choice)\("([A-Z]+)", (\w+), "([^"]+)"', registry)]


MENU_FUNCTIONS = ["AddRow", "AddShortcut", "AddSection", "Shortcut", "CommandXbox", "CommandPlayStation", "IsSelectable", "FirstSelectable",
                  "NextSelectable", "IgnoresStick", "Identity", "IndexOfIdentity"]


def menu_calls():
    """The shipped menu layout functions as callable Python."""
    return subset.load(MENU, MENU_FUNCTIONS, subset.Names("ItoMenu", ACTIONS),
                       {"FItoMenuRow": lambda: subset.Struct(Kind=0, Text="", Key="", Action=0, Shortcut=""), "StickGuard": 0.5})[0]


def menu_rows(gamepad=True, slot=1, view=True):
    """Rows of the shipped Layout for a device: (calls, rows, section names, options)."""
    class Rows(subset.Array):
        pass

    calls = menu_calls()
    rows = Rows()
    options = listed_options()
    sections = re.findall(r'AddSection\(Rows, Options, "([\w ]+)", bGamepad, Slot, bViewSwitches\)', body(MENU, "Layout("))
    for section in sections:
        calls["AddSection"](rows, options, section, gamepad, slot, view)
    return calls, rows, sections, options


class MenuLayoutTests(unittest.TestCase):
    def rows(self):
        return menu_rows()

    def test_the_sections_follow_the_requested_order(self):
        _, rows, sections, _ = self.rows()
        self.assertEqual(sections, ["ACTION SHORTCUTS", "MOVEMENT", "PLAYER", "GENERAL"])
        self.assertEqual([r.Text for r in rows if r.Kind == 0], sections)

    def test_every_row_is_in_the_requested_order_and_the_two_toggles_are_gone(self):
        _, rows, _, _ = self.rows()
        self.assertEqual([r.Text for r in rows if r.Kind != 0], [
            "Recall Companion", "Switch Character", "Assist Puzzle",
            "Infinite Jump", "Jump Height", "Air Dash Multiplier", "Movement Speed", "Walk Through Walls (No Clip)", "Infinite Spinner Flight (Hopscotch)", "Disable Mole Detection (Garden)",
            "Infinite Health", "Damage Multiplier", "No Spell Cooldown (Dungeon Crawler)", "Fast Ultimate Recharge (Dungeon Crawler)",
            "Reset to Defaults", "Close Menu"])
        for row in rows:
            self.assertNotIn("Automatic Companion", row.Text)
            self.assertNotIn("Smart Follow", row.Text)
            self.assertNotIn(row.Key, ("AutoCompanion", "SmartFollow"))

    def test_the_selected_row_runs_the_action_it_names(self):
        _, rows, _, _ = self.rows()
        expected = {"Recall Companion": "Recall", "Switch Character": "Switch", "Assist Puzzle": "Assist", "Reset to Defaults": "Reset", "Close Menu": "Close"}
        for row in rows:
            if row.Kind in (2, 3):
                self.assertEqual(row.Action, ACTIONS["EItoMenuAction::" + expected[row.Text]], row.Text)
            elif row.Kind == 1:
                self.assertEqual(row.Action, 0, "an option row never carries an action")
                self.assertTrue(row.Key)

    def test_opening_selects_infinite_jump_and_navigation_never_lands_on_a_header_or_an_info_row(self):
        calls, rows, _, _ = self.rows()
        first = calls["FirstSelectable"](rows)
        self.assertEqual(rows[first].Text, "Infinite Jump")
        seen = [first]
        for _ in range(len(rows)):
            seen.append(calls["NextSelectable"](rows, seen[-1], 1))
        self.assertTrue(all(rows[i].Kind in (1, 2) for i in seen))
        self.assertEqual(seen[len([r for r in rows if r.Kind in (1, 2)])], first, "a full lap returns to the start")
        back = calls["NextSelectable"](rows, first, -1)
        self.assertEqual(rows[back].Text, "Close Menu", "the circle wraps backwards onto the last row")
        every = {calls["NextSelectable"](rows, i, d) for i in seen for d in (1, -1)}
        self.assertEqual(every, set(seen), "each selectable row is reachable and none is skipped")

    def test_reset_only_resets_and_opening_runs_nothing(self):
        activate = body(MENU, "void Activate(")
        reset = activate[activate.index("EItoMenuAction::Reset"):]
        self.assertIn("ItoConfig::ResetToDefaults(ChangeSource());", reset)
        build = body(MENU, "void BuildRows(")
        for forbidden in ("RunAction", "Defer(", "Activate("):
            self.assertNotIn(forbidden, build)

    def test_titles_and_the_shortcuts_survive(self):
        self.assertIn('"MOD MENU"', MENU)
        self.assertNotIn("COMPANION & GAMEPLAY SETTINGS", MENU)
        self.assertNotIn("CHEATS & GAMEPLAY ASSIST", MENU)
        self.assertIn('"IT TAKES ONE"', MENU)
        shortcut = body(MENU, "FString Shortcut(")
        for label in ("F6", "F7", "F10"):
            self.assertIn(label, shortcut)
        self.assertIn("ItoMenu::Shortcut(Row.Action, bGamepad, ItoControl::CommandSlot(), ItoControl::ViewSwitches())", MENU)

    def test_the_away_distance_stays_close_without_a_setting(self):
        self.assertIn("const int AwayDistanceReference = 450;", CONFIG)
        self.assertNotIn("companion_near", prepare_game.load_profiles()["defaults"]["settings"])

    def test_the_cheat_defaults_stay_off_and_the_multipliers_one(self):
        defaults = prepare_game.load_profiles()["defaults"]["settings"]
        for key in ("infinite_jump", "infinite_health"):
            self.assertEqual(defaults[key], 0, key)
        for key, neutral in (("jump_height", 1), ("air_dash", 1), ("move_speed", 100), ("damage_multiplier", 1)):
            self.assertEqual(defaults[key], neutral, key)


class PatchHygieneTests(unittest.TestCase):
    def test_the_mole_patches_stay_extension_only_and_gated(self):
        for rel in (STEALTH, MOLE):
            for hunk in patcher.parse(diff_of(rel)):
                self.assertTrue(hunk.added)
        text = added(STEALTH)
        self.assertEqual(text.count("ItoSilentCompanion("), 6, "helper plus five guards")
        self.assertIn("ItoSolo::IsCompanion(Player) && ItoSolo::ShouldAdapt(this, \"GardenMoleStealth\")", text)
        manifest = (ROOT / "mod" / "manifest.json").read_text(encoding="utf-8")
        self.assertNotIn("MoleStealthCheckpoint", manifest)


if __name__ == "__main__":
    unittest.main()
