"""M8F427: Walk Through Walls on the original resolver, the Small Cody pinball entry, Infinite Health against combat kills,
the whole Moon Baboon fight for one player and the contextual authority over the companion.

Models mirror the production rules and are pinned to their source lines; level pins read the cooked Space Station levels
and log pins read it_takes_one_040.log when present. Runtime is tested manually.
"""
import re
import unittest

from helpers import LOGS, patcher
from test_rose_room_solo import BOSS_LEVEL, HUB, level_script
from test_spaced_out_sidescroller import added, body, diff_of, original, patched, placed, source
import test_w9f273 as w9

LOG_040 = LOGS / "it_takes_one_040.log"
STATION = "Nuts/Content/Maps/PlayRoom/Spacestation/"
UFO_LEVEL = STATION + "SpaceStation_UFO_BP.umap"
LEVEL_OFFSET = -50000.0
SPACE = "Cake/LevelSpecific/PlayRoom/SpaceStation/"
MB = SPACE + "MoonBaboonFight/"
ROCKET = MB + "SpaceRocket.as"
BOSS = MB + "MoonBaboonBoss.as"
PROPELLER = MB + "LaserPropeller.as"
ELECTRIFIED = MB + "ElectrifiedSurface.as"
CRUSHER = SPACE + "GravityCrusher.as"
PINBALL = SPACE + "SpacePinball/SpacePinball.as"
PINBALL_CONTROL = SPACE + "SpacePinball/SpacePinballControlCapability.as"
SMALL = SPACE + "ChangeSize/CharacterSmallSizeCapability.as"
MEDIUM = SPACE + "ChangeSize/CharacterMediumSizeCapability.as"
HEALTH = "Vino/PlayerHealth/PlayerHealthComponent.as"
PLAYER = "Vino/Characters/PlayerCharacter.as"
TERMINAL = SPACE + "TractorBeamTerminal.as"

AUTHORITY = source("ItoAuthority.as")
COMPANION = source("ItoCompanionCapability.as")
RECALL = source("ItoRecall.as")
MOON = source("ItoMoonBaboon.as")
ROCKETS = source("ItoRocketAssist.as")
LETHAL = source("ItoLethal.as")
NOCLIP = source("ItoNoclip.as")
CAPABILITY = body(MOON, "class UItoMoonBaboonCapability")


def constant(text, name):
    return float(re.search(r"const (?:float|int) " + name + r" = (-?[\d.]+)f?;", text).group(1))


def log_lines():
    if not LOG_040.is_file():
        raise unittest.SkipTest("log 040 not present")
    return LOG_040.read_text(encoding="utf-8", errors="replace").splitlines()


def event(lines, number):
    tag = "#%05d " % number
    return next(line for line in lines if tag in line)


def index_of(lines, number):
    tag = "#%05d " % number
    return next(i for i, line in enumerate(lines) if tag in line)


def coords(text, label=""):
    match = re.search(re.escape(label) + r"\((-?\d+), (-?\d+), (-?\d+)\)", text)
    return tuple(float(v) for v in match.groups())


def branch(text, start, end):
    """Source between two markers, for one branch of an if/else chain."""
    first = text.index(start)
    return text[first:text.index(end, first + len(start))]


# ---------------------------------------------------------------- Walk Through Walls

def solver_reports(modes):
    """UItoNoclipCapability::ReportSolver over the solver's per-query modes: the lines it logs."""
    logged_mode, logged_reason, lines = "original", "", []
    for mode, reason in modes:
        if mode == logged_mode and (mode != "rejected" or reason == logged_reason):
            continue
        logged_mode, logged_reason = mode, reason
        lines.append((mode, reason))
    return lines


class WalkThroughWallsTests(unittest.TestCase):
    def test_regression_case_is_the_pillow_wall_at_the_hub_launch_board(self):
        portal = placed(HUB)["BP_SpacePortal_LaunchBoard_Hub"][2][2]
        starts = [coords(line, "from ") for line in log_lines() if "[Noclip]" in line and "walks through walls from" in line]
        self.assertGreaterEqual(len(starts), 3)
        near = [s for s in starts if abs(s[0] - portal[0]) < 3000 and abs(s[1] - portal[1]) < 3000
                and abs(s[2] - (portal[2] + LEVEL_OFFSET)) < 200]
        self.assertGreaterEqual(len(near), 3, "the log 040 attempts were next to BP_SpacePortal_LaunchBoard_Hub")

    def test_a_round_pillow_that_redirects_or_pushes_back_is_walked_through(self):
        for name, up in w9.GRAVITIES.items():
            with self.subTest(gravity=name):
                world = w9.World(up, floors=[(-2000, 2000, 0.0)], walls=[(100, 400, -50, 600)])
                side = (up[1] * world.forward[2] - up[2] * world.forward[1], up[2] * world.forward[0] - up[0] * world.forward[2],
                        up[0] * world.forward[1] - up[1] * world.forward[0])
                here, floor = world.point(95, 0.0), world.point(0, 0.0)
                seen = []
                for _ in range(50):
                    delta = w9.mul(world.forward, 10.0)
                    along = world.coords(here)[0]
                    moved = w9.add(w9.mul(world.forward, 1.0), w9.mul(side, 7.0)) if 100 - 10 <= along <= 400 else delta
                    mode = w9.decide(delta, moved, up)
                    seen.append(mode)
                    if mode == "original":
                        here = w9.add(here, moved)
                    else:
                        here, grounded = w9.walk_through(world, here, delta, True, last_floor=floor)
                        self.assertTrue(grounded, "the floor below holds the feet inside the pillow")
                    self.assertAlmostEqual(world.coords(here)[1], 0.0, places=3, msg="never through the floor, never flying")
                self.assertGreater(world.coords(here)[0], 400, "keeps walking inside and out of the pillow")
                self.assertIn("walk", seen)
                pushed = w9.decide(delta, w9.mul(world.forward, -8.0), up)
                self.assertEqual(pushed, "walk", "the depenetration push back is overridden while the stick is held")

    def test_the_solver_reports_its_decisions_and_the_capability_logs_only_transitions(self):
        self.assertIn("UItoNoclipTrace Trace = UItoNoclipTrace::Get(ActorState.OwningActor);", NOCLIP)
        self.assertIn("Trace.Queries++;", body(NOCLIP, "void Note("))
        cap = body(NOCLIP, "class UItoNoclipCapability")
        self.assertIn("Trace = UItoNoclipTrace::GetOrCreate(Owner);", body(cap, "void Setup("))
        report = body(cap, "void ReportSolver(")
        guard = report.index("if (Mode == LoggedMode && (Mode != \"rejected\" || Trace.Reason == LoggedReason))")
        self.assertLess(guard, report.index("walks into"))
        self.assertIn("received no movement query", report, "a solver that is set but never queried is reported")
        self.assertIn("UnqueriedTime > UnqueriedLimit && !bWarnedUnqueried", report)
        frames = [("original", "")] * 30 + [("walk", "lateral move blocked")] * 40 + [("hold", "push")] * 5 + [("original", "")] * 30
        self.assertEqual(len(solver_reports(frames)), 3, "enter, hold, leave: three lines for 105 frames")
        for word in ("requested", "applied", "support"):
            self.assertIn(word, report)


# ---------------------------------------------------------------- Pinball

def seat(sizes, simplifies=True):
    """SpacePinball::ItoSeatCody over (size, changing) samples: the forced actions and the sample where Cody is seated."""
    forced = []
    for index, (size, changing) in enumerate(sizes):
        if not simplifies or (size == "Small" and not changing):
            return forced, index
        if size != "Small" and not changing:
            forced.append(index)
    return forced, None


class PinballEntryTests(unittest.TestCase):
    def test_companion_cody_shrinks_and_sits_only_once_small(self):
        text = patched(PINBALL)
        seat_body = body(text, "void ItoSeatCody(")
        self.assertLess(seat_body.index("if (ItoWaitsForSmall(Cody))"), seat_body.index("NetPutCodyInBall();"))
        wait = body(text, "bool ItoWaitsForSmall(")
        self.assertIn("Size.CurrentSize == ECharacterSize::Small && !Size.bChangingSize", wait)
        self.assertIn('Cody.SetCapabilityActionState(n"ForceSmallSize", EHazeActionState::ActiveForOneFrame);', wait)
        self.assertIn('IsActioning(n"ForceSmallSize")', original(SMALL), "the original small-size capability consumes the state")
        forced, seated = seat([("Medium", False), ("Medium", True), ("Small", True), ("Small", False)])
        self.assertEqual((forced, seated), ([0], 3), "seated only after the size component confirms Small")
        self.assertEqual(seat([("Large", False), ("Medium", True), ("Small", False)])[1], 2)
        self.assertEqual(seat([("Small", False)]), ([], 0), "an already small Cody sits at once")

    def test_human_cody_entry_and_size_restore(self):
        text = patched(PINBALL)
        enter = body(text, "void EnterBall(")
        self.assertLess(enter.index("ItoWaitsForSmall(Player)"), enter.index("NetPutCodyInBall();"))
        step = body(text, "void ItoStepSize(")
        self.assertIn("EnterTrigger.GetOverlappingActors(Inside, AHazePlayerCharacter::StaticClass());", step)
        self.assertIn('Cody.SetCapabilityActionState(n"ForceResetSize", EHazeActionState::ActiveForOneFrame);', step)
        self.assertIn("bItoShrunk && !bControlled && !bMoving && !bItoEntryPending", step)
        self.assertIn('IsActioning(n"ForceResetSize")', original(MEDIUM))
        self.assertIn("ItoStepSize();", body(text, "void Tick("))
        self.assertEqual(patcher.is_extension_only(diff_of(PINBALL)), [])

    def test_pinball_success_and_its_designed_death_stay(self):
        lines = log_lines()
        self.assertIn("PINBALL RECEIVER REACHED", event(lines, 522))
        self.assertIn("RIDER RELEASED", event(lines, 523))
        self.assertIn("SUCCESS CONFIRMED", event(lines, 524))
        self.assertIn("KillPlayer(Player);", patched(PINBALL_CONTROL))
        self.assertNotIn("ItoLethal", diff_of(PINBALL_CONTROL))

    def test_the_umbrella_route_is_untouched(self):
        lines = log_lines()
        self.assertIn("umbrella beam", event(lines, 578))
        self.assertIn("route continues", event(lines, 583))
        for token in ("ItoAuthority", "ItoLethal", "ItoMoonBaboon", "ForceSmallSize"):
            self.assertNotIn(token, diff_of(TERMINAL))


# ---------------------------------------------------------------- Infinite Health

def take_damage(health, amount, keep_alive):
    """Patched UPlayerHealthComponent damage path: (health after, dies)."""
    previous = health
    health = min(max(health - amount, 0.0), 1.0)
    if keep_alive:
        health = max(health, min(previous, 0.05))
    return health, health <= 0.0


def homing_touch(touched, human, infinite_health, companion_hits, share=3):
    """Patched ASpaceRocket homing touch: what happens to the touched player and the rocket."""
    if touched != human and companion_hits < share:
        return "credited to the UFO", True
    if touched == human and infinite_health:
        return "spared, full-bar hit", True
    return "KillPlayer" if touched == human else "KillPlayer blocked by CanDie", True


class InfiniteHealthTests(unittest.TestCase):
    def test_full_bar_combat_damage_is_survived(self):
        text = patched(HEALTH)
        self.assertIn("return bItoKeepAlive && ItoSolo::IsHuman(Player);", text)
        self.assertNotIn("Amount < 1.f", added(HEALTH))
        for amount in (0.25, 1.0, 100.0):
            self.assertEqual(take_damage(1.0, amount, True), (0.05 if amount >= 0.95 else 0.75, False))
            self.assertTrue(take_damage(1.0, max(amount, 1.0), False)[1], "without the option a full-bar hit still kills")
        self.assertIn("classified combat (health damage)", added(HEALTH))

    def test_moon_baboon_rockets_no_longer_kill_the_protected_human(self):
        homing = body(patched(ROCKET), "void Tick(")
        spare = homing.index("ItoLethal::SparesCombatKill(Player, \"Moon Baboon homing rocket\", RocketDamageEffect)")
        credit = homing.index("ItoRocketAssist::CompanionRedirects(this, Player, ItoImpact)")
        kill = homing.index("Player.KillPlayer();")
        self.assertLess(credit, spare)
        self.assertLess(spare, kill)
        self.assertIn("NetTriggerExplosion();", homing[kill:kill + 80], "the explosion, its effect and the next rocket still come")
        self.assertIn("DamagePlayerHealth(Player, CombatHit, DamageEffect);", body(LETHAL, "bool SparesCombatKill("))
        self.assertIn("ItoSolo::IsHuman(Player) && ItoConfig::IsOn(ItoConfig::InfiniteHealth)", body(LETHAL, "bool Protects("))
        self.assertEqual(homing_touch("May", "May", True, 3), ("spared, full-bar hit", True))
        self.assertEqual(homing_touch("May", "May", False, 0), ("KillPlayer", True))
        self.assertEqual(homing_touch("Cody", "May", True, 3), ("KillPlayer blocked by CanDie", True))
        self.assertIn('Player.BlockCapabilities(n"CanDie", this);', COMPANION)

    def test_log_040_deaths_were_the_homing_rockets_with_infinite_health_on(self):
        lines = log_lines()
        rip, done = index_of(lines, 2016), index_of(lines, 2337)
        deaths = [i for i in range(rip, done) if "[Health]" in lines[i] and "May died" in lines[i]]
        self.assertGreaterEqual(len(deaths), 5, "#02050..#02289: May died during the rocket phase")
        before = [line for line in lines[:deaths[0]] if "Infinite Health O" in line and "for May" in line]
        self.assertIn("Infinite Health ON for May", before[-1])

    def test_structural_deaths_stay_lethal_and_are_classified(self):
        for rel, call in ((PROPELLER, "KillPlayer(Player, DeathEffect);"), (ELECTRIFIED, "KillPlayer(Player, DeathEffect);"),
                          (CRUSHER, "Game::GetCody().KillPlayer();")):
            text = patched(rel)
            self.assertIn(call, text, rel)
            self.assertIn("ItoLethal::NoteStructural(", added(rel), rel)
            self.assertNotIn("SparesCombatKill", added(rel), rel)
            self.assertEqual(patcher.is_extension_only(diff_of(rel)), [], rel)
        self.assertIn("OnPlayerKilled.Broadcast(Player);", body(patched(ELECTRIFIED), "void NetKillPlayer("), "the electric wall respawn stays")
        self.assertIn("void NoteStructural(", LETHAL)
        self.assertNotIn("bool NoteStructural(", LETHAL, "a structural kill is never skipped")

    def test_vehicles_keep_their_protection(self):
        vehicle = source("ItoVehicleHealth.as")
        self.assertIn("return ItoSolo::IsSessionActive() && ItoConfig::IsOn(ItoConfig::InfiniteHealth);", vehicle)


# ---------------------------------------------------------------- Moon Baboon

def resolve(state):
    """UItoMoonBaboonCapability::Resolve."""
    if state.get("arcade"):
        return "Moon"
    if state.get("saw_moon"):
        return "Victory"
    if not state.get("boss", True):
        return "Waiting"
    if state.get("ejected") or (state.get("entered") and state.get("disabled")):
        return "Eject"
    if state.get("entered"):
        return "Interior"
    if state.get("rockets_done"):
        return "EnterUFO"
    if state.get("mode") == "Rockets":
        return "Rockets"
    if state.get("lifted"):
        return "RipGun"
    if state.get("cores_done") and state.get("stunned"):
        return "Lift"
    if not state.get("health_bar"):
        return "Waiting"
    if state.get("mode") == "Slam":
        return "Slam"
    return "LaserPointer"


FIGHT = [
    {"health_bar": False},
    {"health_bar": True, "mode": "LaserPointer"},
    {"health_bar": True, "mode": "Slam"},
    {"health_bar": True, "mode": "LaserPointer", "cores_done": True, "stunned": True},
    {"health_bar": True, "mode": "LaserPointer", "cores_done": True, "stunned": True, "lifted": True},
    {"health_bar": True, "mode": "Rockets", "cores_done": True, "lifted": True},
    {"health_bar": True, "mode": "Slam", "rockets_done": True, "stunned": True, "lifted": True},
    {"health_bar": True, "mode": "Slam", "rockets_done": True, "entered": True, "lifted": True},
    {"health_bar": True, "rockets_done": True, "entered": True, "disabled": True},
    {"arcade": True, "entered": True, "disabled": True},
    {"saw_moon": True, "entered": True, "disabled": True},
]
EXPECTED = ["Waiting", "LaserPointer", "Slam", "Lift", "RipGun", "Rockets", "EnterUFO", "Interior", "Eject", "Moon", "Victory"]
CLAIMS = {  # phase: (follow allowed, regroup allowed)
    "LaserPointer": (True, True), "Slam": (True, True), "Lift": (True, True), "RipGun": (True, True), "Rockets": (True, True),
    "EnterUFO": (False, False), "Interior": (False, False), "Eject": (False, False), "Moon": (False, False),
}


def interior(events, stages=6, fall=400.0, timeout=3.0, settle=0.5):
    """UItoMoonBaboonCapability::StepInterior over (dt, grounded at the stage spot, drop below it): the stage path taken."""
    stage, confirmed, time, settled, path = 0, -1, 0.0, 0.0, [0]
    for dt, at_spot, drop in events:
        time += dt
        if at_spot:
            settled += dt
            if settled < settle:
                continue
            confirmed = stage
            if stage + 1 < stages:
                stage, time, settled = stage + 1, 0.0, 0.0
                path.append(stage)
            continue
        settled = 0.0
        if drop <= fall and time <= timeout:
            continue
        stage, time, settled = max(confirmed, 0), 0.0, 0.0
        path.append(stage)
    return path, confirmed


class MoonBaboonFightTests(unittest.TestCase):
    def test_phases_come_from_the_boss_state_in_order(self):
        resolve_src = body(CAPABILITY, "EItoMoonBaboonPhase LivePhase(")
        order = ["Arcade.bActive", "bArcadeSeen", "Boss == nullptr", "Boss.bItoEjected || (bCodyInside && Boss.IsActorDisabled())",
                 "Boss.bCodyEnteredUfo)", "Boss.bRocketPhaseCompleted", "EMoonBaboonAttackMode::Rockets", "Boss.bLifted",
                 "Boss.bAllPowerCoresDestroyed && Boss.bBossStunned", "Boss.HealthBarWidget == nullptr", "EMoonBaboonAttackMode::Slam"]
        positions = [resolve_src.index(token) for token in order]
        self.assertEqual(positions, sorted(positions))
        self.assertEqual([resolve(s) for s in FIGHT], EXPECTED)
        for token in ("Time::", "SetTimer", "GameTimeSeconds"):
            self.assertNotIn(token, resolve_src, "no phase depends on time")

    def test_every_phase_posts_its_claim(self):
        claim = body(CAPABILITY, "FItoClaim MakeClaim(")
        markers = {"EnterUFO": ("EItoMoonBaboonPhase::EnterUFO)", "EItoMoonBaboonPhase::Interior)"),
                   "Interior": ("EItoMoonBaboonPhase::Interior)", "EItoMoonBaboonPhase::Eject)"),
                   "Eject": ("EItoMoonBaboonPhase::Eject)", "EItoMoonBaboonPhase::Moon)"),
                   "Moon": ("EItoMoonBaboonPhase::Moon)", "return Claim;")}
        apart = body(MOON, "bool KeepsApart(")
        for phase, (start, end) in markers.items():
            branch(claim, start, end)
            self.assertIn("EItoMoonBaboonPhase::" + phase, apart, phase)
            self.assertEqual(CLAIMS[phase], (False, False))
        self.assertIn("Claim.bFollowAllowed = !ItoMoonBaboon::KeepsApart(Phase);", claim)
        self.assertIn("Claim.bRegroupAllowed = Claim.bFollowAllowed;", claim)
        tick = body(CAPABILITY, "void TickActive(")
        self.assertLess(tick.index("Phase == EItoMoonBaboonPhase::Victory"), tick.index("ItoAuthority::Post(MakeClaim("),
                        "after the victory nothing holds the companion")
        for field in ("Claim.HumanRole", "Claim.CompanionRole", "Claim.Objective", "Claim.Completion"):
            self.assertGreaterEqual(claim.count(field), 8, field)

    def test_both_humans_have_a_route(self):
        claim = body(CAPABILITY, "FItoClaim MakeClaim(")
        interior_part = branch(claim, "EItoMoonBaboonPhase::Interior)", "EItoMoonBaboonPhase::Eject)")
        self.assertIn("if (bHumanMay)", interior_part)
        self.assertIn('SetArenaSafeSpot(Claim, true);', interior_part, "human Cody: the companion May stays in the arena")
        self.assertIn("if (bRestored && Phase == EItoMoonBaboonPhase::Interior && Player.IsCody())", body(CAPABILITY, "void TickActive("))
        self.assertIn("Checkpoint_MoonBaboonMain", placed(BOSS_LEVEL))
        self.assertIn("ItoCompanionRips", added(BOSS))
        self.assertIn("ItoCompanionLifts", added(BOSS))

    def test_interior_stages_are_placed_checkpoints_on_cody_s_route(self):
        names = re.findall(r'StageNames\.Add\("(\w+)"\);', MOON)
        self.assertEqual(names[0], "Checkpoint_UFOStart")
        actors = dict(placed(BOSS_LEVEL))
        actors.update(placed(UFO_LEVEL))
        start = actors["Checkpoint_UFOStart"][2][2]
        radius = constant(CAPABILITY, "InteriorRadius")
        for name in names:
            self.assertEqual(actors[name][0], "Checkpoint", name)
            here = actors[name][2][2]
            self.assertLess(sum((a - b) ** 2 for a, b in zip(here, start)) ** 0.5, radius, name)
        eject = actors["GroundPoundButton_MoonBaboonEject"][2][2]
        last = actors[names[-1]][2][2]
        reach = float(re.search(r"const float ItoInteriorReach = ([\d.]+)f;", added(BOSS)).group(1))
        self.assertLess(sum((a - b) ** 2 for a, b in zip(eject, last)) ** 0.5, reach, "the eject press condition holds at the last stage")

    def test_interior_route_confirms_each_stage_and_recovers_at_the_last_confirmed_one(self):
        step = body(CAPABILITY, "void StepInterior(")
        for line in ("if (Movement.IsGrounded() && Player.ActorLocation.Distance(Spot) < ArriveReach)",
                     "if (Settled < StageSettle)", "Confirmed = Stage;", "if (Stage + 1 < Stages.Num())", "Go(Stage + 1,",
                     "if (Drop <= StageFall && StageTime <= StageTimeout)", "const int Back = Confirmed >= 0 ? Confirmed : EntryStage;"):
            self.assertIn(line, step)
        self.assertIn("Player.bIsControlledByCutscene || Player.GetActiveLevelSequenceActor() != nullptr", step)
        good = [(0.25, True, 0.0)] * 2
        path, confirmed = interior(good * 6)
        self.assertEqual((path, confirmed), ([0, 1, 2, 3, 4, 5], 5))
        path, confirmed = interior(good * 2 + [(0.25, False, 900.0)] + good * 5)
        self.assertEqual(path[:5], [0, 1, 2, 1, 2], "a fall at stage 3 goes back to confirmed stage 2, which then moves on")
        self.assertEqual(confirmed, 5)
        self.assertEqual(interior([(0.5, False, 0.0)] * 8)[0], [0, 0], "no landing in 3 s retries the entry stage")

    def test_rocket_phase_keeps_a_human_share_on_the_real_impact_path(self):
        boss = original(BOSS)
        hits = int(re.search(r"int RocketHitsNeeded = (\d+);", boss).group(1))
        share = int(constant(ROCKETS, "CompanionShare"))
        self.assertLess(share, hits, "at least one ride stays the human's")
        hit = body(boss, "void HitByRocket(")
        self.assertIn("if (CurRocketHits >= RocketHitsNeeded && !bRocketPhaseCompleted)", hit)
        self.assertIn("OnRocketPhaseCompleted.Broadcast();", hit)
        self.assertIn("Impact.HitByRocket();", body(ROCKETS, "bool CompanionRedirects("))
        self.assertIn("Rocket.ItoImpact = RocketImpactComp;", added(BOSS))
        self.assertIn("Rocket.ItoAimTarget = UFOSkelMesh;", added(BOSS))
        self.assertIn("PlayerInput = Input;", body(patched(ROCKET), "void UpdatePlayerInput("))
        steer = body(ROCKETS, "FVector2D SteerRide(")
        self.assertIn("FMath::Clamp(Input.X + FMath::Clamp(Yaw / SteerAngle, -1.f, 1.f) * SteerStrength, -1.f, 1.f)", steer)
        self.assertIn("ItoSolo::IsHuman(Rider)", steer)
        for token in ("TakeDamage", "CurRocketHits", "bRocketPhaseCompleted ="):
            self.assertNotIn(token, ROCKETS, "the boss's own handler counts and completes the phase")

    def test_level_events_carry_the_fight_to_its_end(self):
        script = level_script(BOSS_LEVEL)
        eject = [n for n in script.functions if "__GroundPoundButton_1_K2Node" in n and "GroundPoundCompleted" in n]
        self.assertTrue(eject)
        self.assertIn(("BP_MoonBaboonBoss_2", "UfoPhaseFinished"), {(e.target, e.member) for e in script.effects(eject[0])})
        defeated = {(e.target, e.member) for e in script.effects("MoonBaboonDefeated")}
        self.assertIn(("BP_ControllableUFO2", "DisableActor"), defeated)
        moon = {(e.target, e.member) for e in script.effects("StartMoonPhase")}
        self.assertIn(("BP_ControllableUFO2", "ActivateUFO"), moon)
        self.assertIn("bActive", original(MB + "MoonBaboonArcadeScreen.as"))

    def test_no_cheat_switch_or_assist_is_required(self):
        for text in (MOON, ROCKETS, added(BOSS), added(ROCKET)):
            for token in ("InfiniteHealth", "InfiniteJump", "IsAssistWindowOpen", "ItoControl::", "Noclip"):
                self.assertNotIn(token, text)
        self.assertIn('AddCapability(n"ItoMoonBaboonCapability");', patched(PLAYER))
        self.assertIn("ItoSolo::IsCompanion(Player)", body(CAPABILITY, "EHazeNetworkActivation ShouldActivate("))


# ---------------------------------------------------------------- contextual authority

def companion_tick(claim, busy=False, invalid="", far=False, smart_follow=True):
    """UItoCompanionCapability::TickActive after the trail: the generic actions it may take."""
    if claim is not None:
        follow, regroup, safe = claim
        if not follow:
            return ["recover at the task's safe spot"] if invalid and safe else (["rejected: " + invalid] if invalid else ["held by the task"])
    if busy:
        return ["task"]
    if invalid:
        return ["recover toward the human"]
    actions = ["follow"] if smart_follow else ["wait"]
    if far:
        actions.append("teleport behind the human")
    return actions


def recall_tick(claim_regroup_allowed, pending_for, timeout=60.0):
    """ItoRecall::Blocker + Wait + Expired: whether a pending recall is still pending, and whether it runs now."""
    if not claim_regroup_allowed:
        return "pending (kept until it is safe)"
    return "expired" if pending_for >= timeout else "runs"


def rooms(samples, settle=1.5):
    """UItoCompanionCapability::TrackRoom over (time, room) samples: the logged room changes."""
    room, candidate, since, changes = "", "", 0.0, []
    for time, new in samples:
        if not new or new == room:
            candidate = ""
            continue
        if new != candidate:
            candidate, since = new, time
        if room and time - since < settle:
            continue
        if room:
            changes.append((room, new))
        room, candidate = new, ""
    return changes


class CompanionAuthorityTests(unittest.TestCase):
    def test_the_claim_is_resolved_before_any_generic_behavior(self):
        tick = body(COMPANION, "void TickActive(")
        order = ["FollowContextualClaim(Human, DeltaTime)", "ItoAssist::IsBusy()", "InvalidPhysicalState(Human, DeltaTime)",
                 "!SharesGravity(Human)", "FollowHuman(Human, DeltaTime)", "FarTime += DeltaTime;"]
        positions = [tick.index(token) for token in order]
        self.assertEqual(positions, sorted(positions))
        claim = body(COMPANION, "bool FollowContextualClaim(")
        self.assertIn("if (Claim.bFollowAllowed)\n\t\t\treturn false;", claim)
        self.assertIn("RecoverInsideClaim(Claim, DeltaTime);", claim)
        recover = body(COMPANION, "void RecoverInsideClaim(")
        self.assertIn("Target.Location = Claim.SafeSpot;", recover)
        for token in ("Human.", "PickTrailPoint", "FindMeetingPoint", "ReachedCheckpoint"):
            self.assertNotIn(token, recover, "recovery inside a task never goes to the human")

    def test_log_040_cody_pulled_out_of_the_ufo_is_reproduced_and_fixed(self):
        lines = log_lines()
        self.assertIn("EnterUFO", "".join(lines[index_of(lines, 2356) - 2:index_of(lines, 2356) + 2]))
        inside = coords(event(lines, 2374), "to ")
        self.assertLess(abs(inside[0] - (-32786.0)), 50)
        self.assertIn("29202 uu away", event(lines, 2399))
        self.assertIn("falling 15791 uu below the human", event(lines, 2409))
        out = event(lines, 2416)
        self.assertIn("left 32965 uu behind the human", out)
        state = {"health_bar": True, "rockets_done": True, "entered": True, "lifted": True}
        self.assertEqual(resolve(state), "Interior")
        old = companion_tick(None, invalid="falling 15791 uu below the human", far=True)
        self.assertIn("recover toward the human", old, "without the claim the model makes the #02416 teleport")
        new = companion_tick(CLAIMS["Interior"] + (True,), invalid="falling 15791 uu below the human", far=True)
        self.assertNotIn("recover toward the human", new)
        self.assertNotIn("teleport behind the human", new)
        self.assertNotIn("follow", new)
        self.assertEqual(companion_tick(CLAIMS["Interior"] + (True,)), ["held by the task"])

    def test_separation_beyond_30000_uu_is_legitimate_under_a_claim(self):
        for phase in ("Interior", "Moon", "EnterUFO", "Eject"):
            self.assertEqual(companion_tick(CLAIMS[phase] + (False,), far=True), ["held by the task"], phase)
        self.assertEqual(companion_tick(None, far=True), ["follow", "teleport behind the human"], "exploration keeps its regroup")
        transition = body(COMPANION, "void StepTransition(")
        self.assertLess(transition.index("ItoAuthority::Rejects(\"regroup after \" + Reason"), transition.index("ItoRecall::Request("))

    def test_recall_during_a_mandatory_task_stays_pending(self):
        blocker = body(RECALL, "FString Blocker(")
        self.assertIn("if (!ItoAuthority::RegroupAllowed())", blocker)
        self.assertIn("kept until it is safe", blocker)
        self.assertIn("State.Active = Now();", body(RECALL, "void Wait("), "a blocked request never times out")
        self.assertEqual(recall_tick(False, 300.0), "pending (kept until it is safe)")
        self.assertEqual(recall_tick(True, 1.0), "runs", "it runs once the task allows a regroup")

    def test_claims_lapse_and_the_companion_returns_to_follow(self):
        self.assertEqual(constant(AUTHORITY, "Lapse"), 1.0)
        has = body(AUTHORITY, "bool HasClaim(")
        self.assertIn("if (Holds(State.Posted, Now()))", has)
        self.assertIn("return At - Posted <= Lapse;", body(AUTHORITY, "bool Holds("))
        forget = body(AUTHORITY, "void Forget(")
        self.assertIn("released the companion", forget)
        self.assertIn("State.Claim = FItoClaim();", forget)
        self.assertIn('ItoAuthority::PublishOwner(EItoCompanionMode::Exploration, ItoConfig::IsOn(ItoConfig::SmartFollow) ? "Smart Follow"', COMPANION)

    def test_resting_modes_cover_cutscenes_vehicles_portals_and_respawn(self):
        resting = body(COMPANION, "EItoCompanionMode RestingMode(")
        for token in ("EItoCompanionMode::Cutscene", "EItoCompanionMode::Vehicle", "EItoCompanionMode::PortalTransition",
                      "EItoCompanionMode::ScriptedTransport", "EItoCompanionMode::Recovery", "EItoCompanionMode::Puzzle"):
            self.assertIn(token, resting)
        tick = body(COMPANION, "void TickActive(")
        self.assertIn("ItoAuthority::PublishOwner(EItoCompanionMode::Cutscene, \"level sequence\"", tick)
        self.assertIn("EItoCompanionMode::ScriptedTransport, \"platform ride\"", tick)
        for mode in ("Exploration", "Dialogue", "Puzzle", "IndependentRoute", "Combat", "BossSequence", "Vehicle",
                     "ScriptedTransport", "PortalTransition", "Cutscene", "Recovery", "Regroup"):
            self.assertIn("\t" + mode, body(AUTHORITY, "enum EItoCompanionMode"))

    def test_authority_changes_are_logged_once(self):
        self.assertIn("PostAs(Claim, Claim.Owner);", body(AUTHORITY, "void Post("))
        post = body(AUTHORITY, "int PostAs(")
        self.assertIn("if (Key != State.LoggedClaim)", post)
        self.assertIn("if (Phase != State.LoggedPhase)", post)
        publish = body(AUTHORITY, "void PublishOwner(")
        self.assertIn("if (Decided.Owner != State.LoggedOwner)", publish)
        self.assertIn("if (Decided.bFollow != State.bLoggedFollow)", publish)
        self.assertIn("if (State.LastRejection != Kind)", body(AUTHORITY, "bool Rejects("))

    def test_hud_shows_the_boss_and_companion_fields(self):
        describe = body(AUTHORITY, "void Describe(")
        for label in ("Boss: ", "Phase: ", "Human Role: ", "Companion Role: ", "Current Objective: ", "Automatic Action: ",
                      "Completion Condition: ", "Companion Follow Suspended: ", "Recovery Reason: ", "Companion Mode: ",
                      "Behavior Owner: ", "Current Sequence: ", "Current Step: ", "Expected Condition: ", "Follow Allowed: ",
                      "Regroup Allowed: ", "Recovery Context: ", "Last Confirmed Action: "):
            self.assertIn(label, describe)
        self.assertIn("ItoAuthority::Describe(Authority);", source("ItoReport.as"), "the full ownership detail is in the F5 report")
        self.assertIn("ItoAuthority::ModeName(ItoAuthority::PublishedMode())", source("ItoHud.as"))

    def test_room_identity_no_longer_oscillates_at_a_level_seam(self):
        lines = log_lines()
        window = lines[index_of(lines, 908):index_of(lines, 949) + 1]
        flips = [line for line in window if "room changed" in line and "Spacestation_Hub" in line and "SpaceStation_MoonBaboon" in line]
        self.assertGreaterEqual(len(flips), 6, "#00908..#00949: Hub and MoonBaboon alternate")
        seam = [(i * 0.25, "Hub" if i % 2 else "MoonBaboon") for i in range(40)]
        self.assertEqual(rooms(seam), [], "alternating samples never change the room")
        settled = [(i * 0.25, "MoonBaboon") for i in range(4)] + [(1.0 + i * 0.25, "Hub") for i in range(10)]
        self.assertEqual(rooms(settled), [("MoonBaboon", "Hub")])
        track = body(COMPANION, "void TrackRoom(")
        self.assertIn("if (!Room.IsEmpty() && Now - CandidateSince < RoomSettle)", track)
        self.assertEqual(constant(COMPANION, "RoomSettle"), 1.5)

    def test_cooperative_play_keeps_the_original_paths(self):
        self.assertIn("ItoSolo::IsSessionActive()", body(LETHAL, "bool Protects("))
        self.assertIn("!ItoSolo::IsCompanion(Touched)", body(ROCKETS, "bool CompanionRedirects("))
        self.assertIn("ItoSolo::ShouldAdapt(Rocket, Family)", body(ROCKETS, "FVector2D SteerRide("))
        self.assertIn("ItoCoop::Simplifies(this, \"Pinball\")", body(patched(PINBALL), "bool ItoWaitsForSmall("))
        for rel in (ROCKET, BOSS, PROPELLER, ELECTRIFIED, CRUSHER, HEALTH):
            self.assertEqual(patcher.is_extension_only(diff_of(rel)), [], rel)


if __name__ == "__main__":
    unittest.main()
