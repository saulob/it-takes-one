"""Toolbox boss assistance: a small state machine for the cooperative hits of the current phase. It confirms Cody's
nails on Box, hammers one open padlock at a time and puts Cody on the spade trigger for May. Only the boss's own
Hammered/Pierced events are evidence; phase, damage, health and win condition stay the original's.
"""
import re
import unittest

from helpers import REAL_GAME, ROOT
import mechanism_catalog as mc
import ue_assets

MOD = ROOT / "mod"
SCRIPTS = MOD / "Script" / "ItTakesOne"
TOOLBOX = (SCRIPTS / "ItoToolboxBoss.as").read_text(encoding="utf-8")
WEAPON = (SCRIPTS / "ItoWeaponAssist.as").read_text(encoding="utf-8")
PUZZLE = (SCRIPTS / "ItoPuzzle.as").read_text(encoding="utf-8")
SOLO = (SCRIPTS / "ItoSolo.as").read_text(encoding="utf-8")
PAKS = REAL_GAME / "Nuts" / "Content" / "Paks"
BOSS_LEVEL = "Shed/Main/Main_Bossfight_BP.umap"


def body(text, signature):
    start = text.index(signature)
    depth, index = 0, text.index("{", start)
    for end in range(index, len(text)):
        depth += {"{": 1, "}": -1}.get(text[end], 0)
        if depth == 0:
            return text[index:end + 1]
    raise AssertionError(signature)


@unittest.skipUnless(PAKS.is_dir(), "game not installed")
class BossComponents(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        catalog = mc.build(REAL_GAME, [BOSS_LEVEL])
        cls.boss = next(w for w in catalog.weapons if w.actor == "BP_ToolBoxBossHead_2")
        cls.problems = catalog.problems

    def test_the_auto_aim_targets_are_attached_to_the_documented_hitboxes(self):
        paks = sorted(PAKS.glob("*.pak"))
        header, exports = ue_assets.read_asset(paks, "Nuts/Content/Maps/Shed/Main/Main_Bossfight_BP.umap")
        package = ue_assets.Package(header, exports)
        attachments = {}
        for index in range(1, len(package.exports) + 1):
            path = package.path(index)
            if "BP_ToolBoxBossHead_2.AutoAimTarget" not in path and "BP_ToolBoxBossHead_2.HammerAutoAimShovel" not in path:
                continue
            name = path.rsplit(".", 1)[-1]
            parent = package.values(index).get("AttachParent")
            if isinstance(parent, str):
                attachments[name] = parent.rsplit(".", 1)[-1]
        self.assertEqual(attachments["AutoAimTargetComponent1"], "Box")
        self.assertEqual(attachments["AutoAimTargetComponent"], "Sphere")
        self.assertEqual(attachments["AutoAimTargetComponent2"], "Sphere1")
        self.assertEqual(attachments["AutoAimTargetComponentBox2"], "Box2")
        self.assertEqual(attachments["AutoAimTargetComponentBox3"], "Box3")
        self.assertEqual(attachments["HammerAutoAimShovel"], "HammerableBox")

    def test_the_components_have_their_real_purposes(self):
        self.assertEqual(self.problems, [])
        self.assertEqual(self.boss.family, "Boss")
        self.assertIn("Box", self.boss.dependency)
        self.assertIn("Sphere", self.boss.dependency)
        self.assertIn("Sphere1", self.boss.dependency)
        self.assertIn("HammerableBox", self.boss.dependency)
        self.assertIn("twelve", self.boss.dependency.lower().replace("12", "twelve"))
        self.assertIn("padlock", self.boss.adaptation.lower())
        self.assertIn("spade", self.boss.adaptation.lower())
        self.assertIn("cody", self.boss.companion.lower())
        self.assertIn("autoaimtargetcomponent1", self.boss.companion.lower())


class StateMachineTests(unittest.TestCase):
    def test_the_states_cover_each_cooperative_phase(self):
        for state in ("ApproachNail", "Nail", "WaitNail", "ApproachHammer", "Hammer", "WaitHammer", "ApproachSpade", "HoldSpade"):
            self.assertIn(state, TOOLBOX)
        drive = body(TOOLBOX, "void Drive(")
        for state in ("DriveApproachNail", "DriveNail", "DriveWaitNail", "DriveApproachHammer", "DriveHammer", "DriveWaitHammer",
                      "DriveApproachSpade", "DriveHoldSpade"):
            self.assertIn(state + "(Human);", drive)

    def test_nail_impact_is_confirmed_by_the_pierce_event_before_the_task_ends(self):
        wait = body(TOOLBOX, "void DriveWaitNail(")
        self.assertIn("Pierceable.IsPiercedBy(State.Nail)", wait)
        self.assertIn("Finish(\"Cody's nail pierced Box and pinned the arm\", false);", wait)
        self.assertIn("RecallNailToWielder", wait)
        self.assertIn("RetryAt = Now() + NailRetry", wait)
        throw = body(TOOLBOX, "void DriveNail(")
        self.assertNotIn("Finish(\"Cody threw", throw)
        self.assertIn("Wielder.ThrowNail(Thrown, Data, 20000.f);", throw)
        self.assertIn("State.Task = EItoBossTask::WaitNail;", throw)

    def test_cody_aims_at_box_component_one_and_not_the_alternate_arm_targets(self):
        target = body(TOOLBOX, "UAutoAimTargetComponent ArmTarget(")
        self.assertIn('AimNamed(Boss, "AutoAimTargetComponent1")', target)
        self.assertNotIn("AutoAimTargetComponentBox2", TOOLBOX)
        self.assertNotIn("AutoAimTargetComponentBox3", TOOLBOX)
        self.assertIn("PlayerCanTarget(Cody)", target)
        self.assertIn("NailRange", body(TOOLBOX, "void DriveNail("))
        self.assertIn("ApproachNail", body(TOOLBOX, "bool StartNail("))

    def test_may_hammers_one_open_padlock_at_a_time_while_the_arm_is_pinned(self):
        start = body(TOOLBOX, "bool StartPadlock(")
        self.assertIn("!State.bArmPinned", start)
        self.assertIn("PadlockPrim(State.Boss, bSecond)", start)
        self.assertIn("OpenAim.PlayerCanTarget(May)", start)
        wait = body(TOOLBOX, "void DriveWaitHammer(")
        self.assertIn("Prims.Add(State.Prim);", wait)
        self.assertNotIn("Prims.Add(State.Second", wait)
        self.assertIn("NotifyHammerableComponentsOfHit(May, Prims);", wait)
        self.assertIn("State.Prim.GetName() == \"HammerableBox\"", wait)
        self.assertIn("State.Prim.IsCollisionEnabled()", body(TOOLBOX, "void DriveHammer("))

    def test_the_spade_puts_cody_on_the_trigger_and_uses_the_human_cody_check(self):
        approach = body(TOOLBOX, "void StartSpadeApproach(")
        self.assertIn('Part(State.Boss, "CodySpadeTrigger")', approach)
        self.assertIn("CompanionOnSpade", approach)
        drive = body(TOOLBOX, "void DriveApproachSpade(")
        self.assertIn('"walk to the spade trigger"', drive)
        hammer = body(TOOLBOX, "bool StartSpadeHammer(")
        self.assertIn("SpadePrim(State.Boss)", hammer)
        self.assertIn('Part(Boss, "HammerableBox")', body(TOOLBOX, "UPrimitiveComponent SpadePrim("))
        hold = body(TOOLBOX, "void DriveHoldSpade(")
        self.assertIn("CompanionOnSpade(Cody, State.Boss)", hold)
        human = body(TOOLBOX, "bool HumanOnSpade(")
        self.assertIn("TracePlayersOverlappingComponent(Trigger, Players)", human)

    def test_every_hit_comes_from_the_boss_own_events(self):
        hammered = body(TOOLBOX, "void ItoOnHammered(")
        self.assertIn("Components.Hammered", hammered)
        self.assertIn("LastHammerAt", hammered)
        pierced = body(TOOLBOX, "void ItoOnPierced(")
        self.assertIn('PrimitiveNamed(Boss, "Box")', pierced)
        self.assertIn("bArmPinned = true", pierced)
        self.assertIn("Hammerable.OnHammered.AddUFunction", TOOLBOX)
        self.assertIn("Pierceable.Pierced.AddUFunction", TOOLBOX)
        self.assertIn("Pierceable.Unpierced.AddUFunction", TOOLBOX)

    def test_phases_health_and_win_are_never_forced(self):
        code = re.sub(r'"[^"\n]*"', '""', TOOLBOX)
        for forbidden in ("DamagePlayerHealth", "KillPlayer", "Padlock1Health", "Padlock2Health", "SetHealthAsDamage", "HealPlayerHealth",
                          "SetActorLocation", "TeleportActor", "SetActorHiddenInGame", "StartPhase1", "StartPhase2"):
            self.assertNotIn(forbidden, code)
        update = body(TOOLBOX, "void Update(")
        self.assertIn("ItoHammerNail::NearestRole(Human, \"Boss\"", update)
        self.assertIn('ItoSolo::ShouldAdapt(Row.Actor, "HammerNail")', update)

    def test_assist_puzzle_recovers_the_current_phase(self):
        assist = body(TOOLBOX, "bool Assist(")
        self.assertIn("ItoAssist::AcceptAssist", assist)
        self.assertIn("StartNail(Human, EItoAssistMode::Manual)", assist)
        self.assertIn("StartPadlock(Human, EItoAssistMode::Manual)", assist)
        self.assertIn("StartSpadeApproach(Human, EItoAssistMode::Manual)", assist)
        weapon = body(WEAPON, "bool AssistMechanism(")
        self.assertIn("ItoToolboxBoss::Assist(Player, Reason)", weapon)
        tick = body(WEAPON, "void TickActive(")
        self.assertLess(tick.index("ItoToolboxBoss::Update(Player, DeltaTime);"), tick.index("WatchStanding(DeltaTime);"))
        self.assertIn("if (ItoToolboxBoss::Active())", tick)
        self.assertIn('ItoToolboxBoss::Stop("the human changed or the weapon capability stopped");', body(WEAPON, "void OnDeactivated("))
        self.assertIn("ItoAssist::OwnerPlayer() == Human", body(TOOLBOX, "void Update("))


if __name__ == "__main__":
    unittest.main()
