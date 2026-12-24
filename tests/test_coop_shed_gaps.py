"""Shed gaps: the spinning drill releases the companion with the human, companion Cody nails the anti-rust spray can for a
human May, the hammered/pierced escapes rely on the shared companion mash, and the padlock view-size actor is documented and
the generator hose is a ride to its one-shot button. Python mirrors reproduce the original rules with the solo change; patch pins check gates,
original paths and extension-only diffs. Engine behaviour is tested manually in game.
"""
import re
import unittest

from helpers import REAL_GAME, ROOT, patcher

MOD = ROOT / "mod" / "Script" / "ItTakesOne"
PATCHES = ROOT / "mod" / "patches"
GAME_SCRIPT = REAL_GAME / "Nuts" / "Script"
PAKS = REAL_GAME / "Nuts" / "Content" / "Paks"
DRILL = "Cake/LevelSpecific/Shed/Awakening/DrillCapability.as"
HAMMERED = "Cake/LevelSpecific/Shed/NailMine/PlayerHammeredCapability.as"
PIERCED = "Cake/LevelSpecific/Shed/NailMine/PlayerPiercedCapability.as"
PADLOCK = "Cake/LevelSpecific/Shed/ToolBoxBoss/ToolBoxBossPadLock.as"
MASH = "Peanuts/ButtonMash/ButtonMashComponent.as"
BOSS_LEVEL = "Nuts/Content/Maps/Shed/Main/Main_Bossfight_BP.umap"
CAN_ASSET = "Nuts/Content/Blueprints/LevelSpecific/Shed/Mine/ToolBoxBoss/BP_AntiRustSprayCan.uasset"
BOSS_ASSET = "Nuts/Content/Blueprints/LevelSpecific/Shed/Mine/ToolBoxBoss/BP_ToolBoxBossHead.uasset"


def source(name):
    return (MOD / name).read_text(encoding="utf-8").replace("\r\n", "\n")


def diff_of(rel):
    return (PATCHES / (rel + ".diff")).read_text(encoding="utf-8")


def added(rel):
    return "\n".join(line for hunk in patcher.parse(diff_of(rel)) for line in hunk.added)


def hunk_text(rel):
    return "\n".join(line[1:] for line in diff_of(rel).splitlines() if line[:1] in (" ", "+") and not line.startswith("+++"))


def patched(rel):
    original, _ = patcher.decode_script((GAME_SCRIPT / rel).read_bytes())
    return patcher.apply(original, diff_of(rel))


def body(text, signature):
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


class Drill:
    """Mirror of UDrillCapability: each rider leaves only after its own Jump (bCancel) and the sync point; in solo the
    companion also leaves once the human is off and it has ridden for the boarding grace."""

    GRACE = 0.5

    def __init__(self, solo, human="May"):
        self.solo, self.human = solo, human
        self.on = {"May": True, "Cody": True}
        self.cancel = {"May": False, "Cody": False}
        self.duration = 0.0

    def tick(self, dt, jumps=()):
        self.duration += dt
        for player in ("May", "Cody"):
            if not self.on[player]:
                continue
            if player in jumps:
                self.cancel[player] = True
            other = "Cody" if player == "May" else "May"
            if self.solo and player != self.human and self.duration >= self.GRACE and not self.on[other]:
                self.cancel[player] = True
        for player in ("May", "Cody"):
            if self.cancel[player]:
                self.on[player] = False


class DrillTests(unittest.TestCase):
    def test_the_companion_jumps_off_after_the_human_in_both_directions(self):
        for human, companion in (("May", "Cody"), ("Cody", "May")):
            drill = Drill(True, human)
            drill.tick(1.0)
            self.assertTrue(drill.on[companion])
            drill.tick(0.016, jumps=(human,))
            self.assertFalse(drill.on[human])
            drill.tick(0.016)
            self.assertFalse(drill.on[companion], human)

    def test_coop_keeps_each_rider_on_until_its_own_jump(self):
        drill = Drill(False)
        drill.tick(1.0)
        drill.tick(0.016, jumps=("May",))
        drill.tick(1.0)
        self.assertTrue(drill.on["Cody"])
        drill.tick(0.016, jumps=("Cody",))
        self.assertFalse(drill.on["Cody"])

    def test_a_companion_snapped_alone_leaves_after_the_grace(self):
        drill = Drill(True, "May")
        drill.on["May"] = False
        drill.tick(0.2)
        self.assertTrue(drill.on["Cody"])
        drill.tick(0.4)
        self.assertFalse(drill.on["Cody"])

    @unittest.skipUnless(GAME_SCRIPT.is_dir(), "game not installed")
    def test_the_patch_mirrors_the_human_through_the_original_jump_off(self):
        text = patched(DRILL)
        follow = body(text, "bool ItoFollowsHumanOff(")
        self.assertIn("!ItoSolo::IsCompanion(Player) || ActiveDuration < ItoBoardingGrace", follow)
        self.assertIn("Human.IsAnyCapabilityActive(UDrillCapability::StaticClass())", follow)
        self.assertIn('return ItoCoop::HumanCountsForBoth(Drill, Human, "DrillJump");', follow)
        self.assertNotIn("CompanionFor", follow, "the human's jump counts for both with Automatic Companion off too")
        tick = body(text, "void TickActive(")
        self.assertIn("if (IsActioning(ActionNames::MovementJump))", tick)
        self.assertIn("if (ItoFollowsHumanOff())\n\t\t{\n\t\t\tbCancel = true;\n\t\t\tbShouldLaunch = true;", tick)
        self.assertIn("const float ItoBoardingGrace = 0.5f;", text)
        self.assertEqual(Drill.GRACE, 0.5)

    @unittest.skipUnless(GAME_SCRIPT.is_dir(), "game not installed")
    def test_the_companion_is_registered_as_a_rider_while_held(self):
        text = patched(DRILL)
        self.assertIn('if (ItoSolo::IsCompanion(Player))\n\t\t\tItoCoop::EnterSeat(Player, Drill, "drill rider");', text)
        self.assertIn('ItoCoop::SeatOf(Player, ItoSeat) == "drill rider" && ItoSeat == Drill', text)
        self.assertIn("ItoCoop::LeaveSeat(Player);", body(text, "void OnDeactivated("))

    def test_the_original_exit_rules_survive(self):
        diff = diff_of(DRILL)
        self.assertEqual(patcher.is_extension_only(diff), [])
        new = added(DRILL)
        for forbidden in ("bBothSidesActivatedCapability =", "JumpTo::", "TeleportActor", "SetActorLocation", "ConsumeAttribute"):
            self.assertNotIn(forbidden, new)
        text = hunk_text(DRILL)
        self.assertIn("import ItTakesOne.ItoCoop;\nimport ItTakesOne.ItoSolo;\nclass UDrillCapability", text)

    @unittest.skipUnless(GAME_SCRIPT.is_dir(), "game not installed")
    def test_the_original_needs_each_player_s_own_jump(self):
        original = (GAME_SCRIPT / DRILL).read_text(encoding="utf-8-sig")
        self.assertIn("if (bCancel && bBothSidesActivatedCapability)", original)
        self.assertIn("if (IsActioning(ActionNames::MovementJump))", original)
        self.assertIn("JumpData.TargetComponent = Drill.JumpLocation.RootComponent;", original)


class SprayCanTests(unittest.TestCase):
    def setUp(self):
        self.boss = source("ItoToolboxBoss.as")

    def test_the_can_window_is_the_boss_own_cody_target(self):
        target = body(self.boss, "UAutoAimTargetComponent SprayCanTarget(")
        self.assertIn("UAutoAimTargetComponent::Get(State.Can)", target)
        self.assertIn("Aim.PlayerCanTarget(Cody)", target)
        self.assertIn("Cody.IsCody()", target)
        self.assertIn("Gameplay::GetAllActorsOfClass(AAntiRustSprayCan::StaticClass(), Found);", body(self.boss, "AActor FindSprayCan("))
        self.assertIn("import Cake.LevelSpecific.Shed.ToolBoxBoss.AntiRustSprayCan;", self.boss)

    def test_the_companion_cody_throws_a_real_nail_for_a_human_may_only(self):
        start = body(self.boss, "bool StartSprayCan(")
        self.assertIn('ItoCoop::CompanionFor(State.Can, Human, "ToolboxSprayCan"', start)
        self.assertIn("Mode == EItoAssistMode::Auto) == nullptr", start)
        self.assertIn('ItoAssist::Acquire(State.Boss, "WeaponAssist"', start)
        auto = body(self.boss, "void StartAuto(")
        self.assertLess(auto.index("if (Human.IsCody())"), auto.index("StartSprayCan(Human, EItoAssistMode::Auto);"))
        self.assertLess(auto.index("StartSprayCan(Human, EItoAssistMode::Auto);"), auto.index("StartSpadeApproach(Human, EItoAssistMode::Auto);"))
        throw = body(self.boss, "void DriveSprayCan(")
        self.assertIn("Wielder.ThrowNail(Thrown, Data, 20000.f);", throw)
        self.assertIn("NailDataAt(State.Aim, Thrown.ActorLocation, State.TargetBone)", throw)
        self.assertIn("State.Task = EItoBossTask::WaitSprayCan;", throw)

    def test_a_hit_is_confirmed_only_by_the_can_s_own_pierce_event(self):
        self.assertIn('CanPierceable.ConsecutivelyPierced.AddUFunction(State, n"ItoOnSprayCanPierced");', body(self.boss, "void Bind("))
        event = body(self.boss, "void ItoOnSprayCanPierced(")
        self.assertIn("Pierced != Can", event)
        self.assertIn("LastCanHitAt = Time::GetRealTimeSeconds();", event)
        wait = body(self.boss, "void DriveWaitSprayCan(")
        self.assertIn("if (State.LastCanHitAt >= State.TaskStart)", wait)
        self.assertIn("RecallNailToWielder(Cody, State.Nail);", wait)
        self.assertIn("SprayCan: DriveSprayCan(Human)", self.boss)
        self.assertIn("WaitSprayCan: DriveWaitSprayCan(Human)", self.boss)

    def test_the_launch_ends_the_spade_hold_and_assist_reaches_the_can(self):
        self.assertIn("SprayCanTarget(State, Cody) != nullptr", body(self.boss, "void DriveHoldSpade("))
        assist = body(self.boss, "bool Assist(")
        self.assertIn("StartSprayCan(Human, EItoAssistMode::Manual)", assist)

    def test_the_can_health_and_kill_event_stay_original(self):
        code = re.sub(r'"[^"\n]*"', '""', self.boss)
        for forbidden in ("RemainingHealth", "SprayCanDead", "CodyKillsSprayCan", "SprayCanWasHit", "SetAutoAimEnabled", "SetGlobalTimeDilation"):
            self.assertNotIn(forbidden, code)

    @unittest.skipUnless(PAKS.is_dir(), "game not installed")
    def test_the_can_is_a_cody_target_closed_by_default_and_counts_pierces(self):
        import ue_assets
        paks = sorted(PAKS.glob("*.pak"))
        package = ue_assets.Package(*ue_assets.read_asset(paks, CAN_ASSET))
        values = {package.path(i).rsplit(".", 1)[-1]: package.values(i) for i in range(1, len(package.exports) + 1)}
        aim = values["AutoAimTarget_GEN_VARIABLE"]
        self.assertIs(aim["bIsAutoAimEnabled"], False)
        self.assertEqual(aim["AffectsPlayers"], "EHazeSelectPlayer::Cody")
        level = ue_assets.Package(*ue_assets.read_asset(paks, BOSS_LEVEL))
        placed = {level.path(i): level.values(i) for i in range(1, len(level.exports) + 1) if "BP_AntiRustSprayCan_2" in level.path(i)}
        can = placed["Main_Bossfight_BP.PersistentLevel.BP_AntiRustSprayCan_2"]
        self.assertTrue(can["ToolBoxBoss"].endswith("BP_ToolBoxBossHead_2"))
        bound = placed["Main_Bossfight_BP.PersistentLevel.BP_AntiRustSprayCan_2.PierceableComponent"]["ConsecutivelyPierced"]
        self.assertTrue(any(name.startswith("BndEvt__PierceableComponent") for _actor, name in bound))


class EscapeTests(unittest.TestCase):
    """A human May's hammer flattens the companion Cody, a human Cody's nail pins the companion May: both leave through the
    original progress mash, which the shared ButtonMash rule fills for the companion."""

    @unittest.skipUnless(GAME_SCRIPT.is_dir(), "game not installed")
    def test_both_escapes_are_progress_mashes_on_the_shared_component(self):
        for rel in (HAMMERED, PIERCED):
            original = (GAME_SCRIPT / rel).read_text(encoding="utf-8-sig")
            self.assertIn("StartButtonMashProgressAttachToActor(", original, rel)
            self.assertIn(".MashRateControlSide * 0.1f * DeltaTime", original, rel)
            self.assertIn('OnCompleted.AddUFunction(this, n"ButtonMashCompleted")', original, rel)
        statics = (GAME_SCRIPT / "Peanuts/ButtonMash/ButtonMashStatics.as").read_text(encoding="utf-8-sig")
        self.assertIn("Component.StartButtonMash(Handle);", body(statics, "void StartButtonMashInternal("))

    def test_the_shared_rule_drives_the_companion_mash_and_no_escape_patch_is_needed(self):
        rule = hunk_text(MASH)
        self.assertIn("ItoMashForCompanion();", rule)
        self.assertIn("ItoSolo::IsCompanion(Companion)", rule)
        for rel in (HAMMERED, PIERCED):
            self.assertFalse((PATCHES / (rel + ".diff")).exists(), rel)

    def test_steady_mash_frees_the_companion_in_seconds(self):
        rate, progress, elapsed = 8.0, 0.0, 0.0
        while progress < 1.0:
            progress += rate * 0.1 * 0.016
            elapsed += 0.016
        self.assertLess(elapsed, 1.5)


class DocumentedGapTests(unittest.TestCase):
    @unittest.skipUnless(PAKS.is_dir(), "game not installed")
    def test_the_padlock_view_size_actor_is_never_placed_or_subclassed(self):
        import ue_assets
        paks = [ue_assets.Pak(p) for p in sorted(PAKS.glob("*.pak"))]
        try:
            seen = 0
            for pak in paks:
                for name in pak.files:
                    if name in (BOSS_LEVEL, BOSS_ASSET) or ("/Shed/Mine/ToolBoxBoss/" in name and name.endswith(".uasset")):
                        seen += 1
                        self.assertNotIn(b"ToolBoxBossPadLock", pak.read(name), name)
            self.assertGreater(seen, 2)
        finally:
            for pak in paks:
                pak.close()
        self.assertFalse((PATCHES / (PADLOCK + ".diff")).exists())

    @unittest.skipUnless(PAKS.is_dir(), "game not installed")
    def test_the_generator_hose_is_a_ride_to_the_button_that_retires_it(self):
        import mechanism_catalog as mc
        catalog = mc.build(REAL_GAME, ["Shed/Vacuum/Vacuum_BP.umap"])
        stages = [s for s in catalog.stages if s.hose == "BP_VacuumHose_Generator"]
        self.assertEqual([(s.source, s.target, s.exhaust) for s in stages], [("Completion", "BP_OneShotButton_Generator", "Front")])
        self.assertIn("pressed by the rider", stages[0].evidence)
        weight = [(s.source, s.target) for s in catalog.stages if s.hose == "BP_VacuumHose_WeightLaunch2"]
        self.assertEqual(weight, [("Receiver", "BP_VacuumWeightBowl_2")], "the spawner is never a shooting target")


if __name__ == "__main__":
    unittest.main()
