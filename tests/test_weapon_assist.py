"""Companion weapon service in the nail mine: companion May hammers what the human Cody stands on or looks at, companion
Cody throws or recalls a nail for the human May. Python mirrors check the decisions; script pins check that hits go through
the original hammer and nail paths. Engine behavior is validated manually in game.
"""
import re
import unittest

from helpers import ROOT, patcher

MOD = ROOT / "mod"
SCRIPTS = MOD / "Script" / "ItTakesOne"
WEAPON = (SCRIPTS / "ItoWeaponAssist.as").read_text(encoding="utf-8")
SOLO = (SCRIPTS / "ItoSolo.as").read_text(encoding="utf-8")
ASSIST = (SCRIPTS / "ItoAssist.as").read_text(encoding="utf-8")


def body(text, signature):
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


def added(rel):
    diff = (MOD / "patches" / (rel + ".diff")).read_text(encoding="utf-8")
    return "\n".join(line for hunk in patcher.parse(diff) for line in hunk.added)


class Standing:
    """Mirror of UItoWeaponAssistCapability::WatchStanding: when the companion May hammers the human Cody's floor."""
    STAND_STILL, STILL_SPEED, COOLDOWN, LIMIT = 1.0, 50.0, 4.0, 3

    def __init__(self):
        self.stood_on, self.still, self.last, self.last_time, self.count, self.hits = None, 0.0, None, -100.0, 0, []

    def tick(self, now, dt, floor, speed, cody=True, hammerable=True):
        if not cody:
            return
        if floor is None or not hammerable:
            self.stood_on, self.still, self.count = None, 0.0, 0
            return
        if floor != self.stood_on:
            self.stood_on, self.still, self.count = floor, 0.0, 0
        self.still = self.still + dt if speed < self.STILL_SPEED else 0.0
        if self.still < self.STAND_STILL or (floor == self.last and now - self.last_time < self.COOLDOWN):
            return
        if self.count >= self.LIMIT:
            return
        self.last, self.last_time, self.count, self.still = floor, now, self.count + 1, 0.0
        self.hits.append((round(now, 2), floor))


def run(standing, seconds, floor, speed=0.0, start=0.0, dt=0.1, **kw):
    t = start
    for _ in range(int(seconds / dt)):
        t += dt
        standing.tick(t, dt, floor, speed, **kw)
    return t


class AutoHammerTests(unittest.TestCase):
    def test_standing_still_on_a_plank_gets_one_hit_then_waits_for_the_cooldown(self):
        s = Standing()
        run(s, 4.5, "BP_Plank")
        self.assertEqual([floor for _, floor in s.hits], ["BP_Plank"])
        run(s, 5.0, "BP_Plank", start=4.5)
        times = [t for t, _ in s.hits]
        self.assertEqual(len(times), 3)
        self.assertGreaterEqual(times[0], Standing.STAND_STILL)
        self.assertTrue(all(b - a >= Standing.COOLDOWN for a, b in zip(times, times[1:])))

    def test_at_most_three_hits_until_the_human_steps_off(self):
        s = Standing()
        t = run(s, 60.0, "BP_HammerBoostPad")
        self.assertEqual(len(s.hits), 3)
        self.assertEqual(len(s.hits), 3)
        t = run(s, 0.5, None, start=t)
        run(s, 1.5, "BP_HammerBoostPad", start=t)
        self.assertEqual(len(s.hits), 4)
        self.assertLessEqual(s.hits[-1][0] - t, Standing.STAND_STILL + 0.2)

    def test_walking_or_another_character_never_triggers(self):
        s = Standing()
        run(s, 10.0, "BP_Plank", speed=300.0)
        run(s, 10.0, "BP_Plank", cody=False)
        run(s, 10.0, "Floor", hammerable=False)
        self.assertEqual(s.hits, [])


class ScriptTests(unittest.TestCase):
    def test_hits_use_the_original_paths(self):
        update = body(WEAPON, "void UpdateTask(")
        self.assertIn("NotifyHammerableComponentsOfHit(Other, Prims)", update)
        self.assertIn("RemoveNailWeaponFromWielder(Nail);", update)
        self.assertIn("Wielder.ThrowNail(Nail, Data, ThrowStrength);", update)
        self.assertIn("Data.SetTargetLocation(TargetPoint, TargetNormal, Target, TargetBone);", update)
        self.assertIn("const float ThrowStrength = 20000.f;", WEAPON)
        self.assertIn("Settings.Default.AnimData", body(WEAPON, "void StartHammer("))
        self.assertIn("RecallNailToWielder(Other, Oldest)", body(WEAPON, "void RecallOldestNail("))

    def test_nail_targets_come_from_the_humans_view_like_the_throw_capability(self):
        find = body(WEAPON, "bool FindNailTarget(")
        self.assertIn("GetAutoAimForTargetLine(Other, Player.GetViewLocation(), Player.GetViewRotation().Vector()", find)
        self.assertLess(find.index("Aim.bWasAimChanged"), find.index("IsComponentPierceable(Hit.Component)"))
        self.assertIn("IsComponentHammerable(Hit.Component)", body(WEAPON, "void StartManual("))

    def test_aim_is_held_only_while_a_nail_is_taken_to_hand(self):
        self.assertIn('Other.SetCapabilityActionState(n"AlwaysAim", EHazeActionState::Active);', body(WEAPON, "void StartNail("))
        finish = body(WEAPON, "void Finish(")
        self.assertIn('Other.SetCapabilityActionState(n"AlwaysAim", EHazeActionState::Inactive);', finish)
        self.assertIn("ItoAssist::Release(Finished, Outcome)", finish)
        update = body(WEAPON, "void UpdateTask(")
        self.assertLess(update.index("!ItoAssist::Owns(Leased)"), update.index("NotifyHammerableComponentsOfHit"))
        self.assertIn("EquipTimeout", update)

    def test_gates_lease_and_roles(self):
        self.assertIn("ItoSolo::IsHuman(Player)", body(WEAPON, "EHazeNetworkActivation ShouldActivate("))
        self.assertIn('ItoSolo::ShouldAdapt(Floor, "WeaponAssist")', body(WEAPON, "void WatchStanding("))
        self.assertIn("if (!Player.IsCody())", body(WEAPON, "void WatchStanding("))
        manual = body(WEAPON, "void StartManual(")
        self.assertEqual(manual.count('"WeaponAssist")'), 2)
        self.assertIn('ItoAssist::ManualDirection() == "down"', manual)
        self.assertIn("ItoAssist::IsBusy()", body(WEAPON, "bool CanCompanionAct("))
        for start in ("void StartHammer(", "void StartNail("):
            self.assertIn('ItoAssist::Acquire(Actor, "WeaponAssist"', body(WEAPON, start))
        self.assertIn("HasHammerEquipped(Other)", body(WEAPON, "FString CompanionWeapon("))
        self.assertRegex(body(SOLO, "EItoAdapterTier TierOf("), r'"WeaponAssist"[^\n]*\)\s*\n\s*return EItoAdapterTier::Family;')
        self.assertIn("return State != nullptr && State.bManualPending ? State.ManualDirection", body(ASSIST, "FString ManualDirection("))

    def test_no_progression_health_or_teleport_shortcuts(self):
        code = re.sub(r'"[^"\n]*"', '""', re.sub(r"(?m)^import .*$", "", WEAPON))
        # The boss reads IsPierced(); pierce events are pushed only by ItoHammerNail's hold and release.
        for forbidden in ("TeleportActor", "Broadcast(", "OnHammered", "PiercingEvent(", "Checkpoint", "KillPlayer", "SetActorLocation", "Health"):
            self.assertNotIn(forbidden, code)

    def test_registered_by_name_on_the_player(self):
        self.assertIn('AddCapability(n"ItoWeaponAssistCapability")', added("Vino/Characters/PlayerCharacter.as"))
        self.assertNotIn("import ItTakesOne.ItoWeaponAssist", added("Vino/Characters/PlayerCharacter.as"))



class NailPullOutTests(unittest.TestCase):
    REL = "Cake/Weapons/Hammer/HammerNailPullOutInteraction.as"

    def test_a_human_without_hammer_hands_the_pull_to_the_companion(self):
        text = added(self.REL)
        self.assertIn("if (ItoSolo::IsHuman(Player) && !HasHammerEquipped(Player) && ItoPullOutForCompanion(Trigger, Player))\n\t\t\treturn;", text)
        diff = (MOD / "patches" / (self.REL + ".diff")).read_text(encoding="utf-8")
        hunks = "\n".join(line[1:] for line in diff.splitlines() if line[:1] in (" ", "+") and not line.startswith("+++"))
        handoff = body(hunks, "private bool ItoPullOutForCompanion(")
        self.assertIn("HasHammerEquipped(Companion)", handoff)
        self.assertIn('ItoSolo::ShouldAdapt(this, "NailPullOut")', handoff)
        self.assertIn("OnTriggerComponentActivated(Trigger, Companion);", handoff)
        self.assertNotIn("SpawnExtractedNail", handoff)

    def test_patch_only_adds_lines(self):
        diff = (MOD / "patches" / (self.REL + ".diff")).read_text(encoding="utf-8")
        self.assertEqual([line for hunk in patcher.parse(diff) for line in hunk.removed], [])


if __name__ == "__main__":
    unittest.main()
