import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoContext;
import ItTakesOne.ItoVehicleAssist;
import ItTakesOne.ItoVehicleHealth;

class UItoMeleeHealthState : UObjectTickable
{
	float PendingDamage = 0.f;
	float BaseRatio = 0.f;
	float AppliedMultiplier = 0.f;
	int AppliedFactor = 1;
	int Mismatches = 0;
	int Rebases = 0;
	bool bGaveUp = false;
	int Shielded = 0;
};

namespace UItoMeleeHealthState
{
	UItoMeleeHealthState Get()
	{
		return Cast<UItoMeleeHealthState>(Game::GetSingleton(UItoMeleeHealthState::StaticClass()));
	}
};

// The plane fight keeps its own health inside the melee component, outside PlayerHealthComponent: the patched
// FlyingMachineMeleeApplyPendingDamageCapability reports every consumed hit here.
namespace ItoMeleeHealth
{
	const float RatioTolerance = 0.1f;
	const int MaxMismatches = 2;
	const int MaxRebases = 4;

	float BeforeDamage(UHazeMelee2DComponent Melee)
	{
		UItoMeleeHealthState State = UItoMeleeHealthState::Get();
		UHazeMeleeImpactAsset Asset;
		FHazeMeleeTarget Attacker;
		float Damage = 0.f;
		if (State != nullptr)
			State.PendingDamage = Melee.GetPendingImpact(Asset, Attacker, Damage) ? Damage : 0.f;
		return Melee.GetHealth();
	}

	void AfterDamage(AActor Owner, UHazeMelee2DComponent Melee, float HealthBefore)
	{
		const float HealthAfter = Melee.GetHealth();
		const float Lost = HealthBefore - HealthAfter;
		if (Lost <= 0.f || !ItoSolo::IsSessionActive())
			return;
		AHazePlayerCharacter Player = Cast<AHazePlayerCharacter>(Owner);
		if (Player != nullptr)
			Protect(Player, Melee, HealthBefore, HealthAfter);
		else
			NoteHit(Owner, Melee, Lost, HealthAfter);
	}

	void Protect(AHazePlayerCharacter Player, UHazeMelee2DComponent Melee, float HealthBefore, float HealthAfter)
	{
		const bool bProtect = ItoConfig::IsOn(ItoConfig::InfiniteHealth);
		if (bProtect)
		{
			Melee.ResetHealth();
			UItoMeleeHealthState State = UItoMeleeHealthState::Get();
			if (State != nullptr)
				State.Shielded += 1;
		}
		const FString Text = ItoLog::PlayerName(Player) + " fight health " + Amount(HealthBefore) + " -> " + Amount(HealthAfter)
			+ (bProtect ? ", restored to " + Amount(Melee.GetHealth()) + " by Infinite Health" : "");
		ItoVehicleAssist::Set(ItoVehicleAssist::FightHealth, Text);
		ItoLog::Limited("melee:player-hit", 1.f, "Melee", Text);
		ItoContext::SetCombat("", Text);
	}

	void NoteHit(AActor Enemy, UHazeMelee2DComponent Melee, float Lost, float HealthAfter)
	{
		ItoVehicleAssist::Count("landed");
		const FString Text = "hit on " + ItoLog::Describe(Enemy) + " confirmed: -" + Amount(Lost) + ", health " + Amount(HealthAfter)
			+ " (" + int(Melee.GetHealthAlpha() * 100.f) + "%)" + (HealthAfter <= 0.f ? ", defeated" : "");
		ItoVehicleAssist::Set(ItoVehicleAssist::Impact, Text);
		ItoLog::Limited("melee:enemy-hit", 0.5f, "Melee", Text);
		ItoContext::SetCombat("", Text);
		if (HealthAfter > 0.f)
			ApplyMultiplier(Enemy, Lost);
	}

	AHazeMelee2DManager Manager()
	{
		TArray<AActor> Found;
		Gameplay::GetAllActorsOfClass(AHazeMelee2DManager::StaticClass(), Found);
		for (AActor Actor : Found)
		{
			AHazeMelee2DManager Candidate = Cast<AHazeMelee2DManager>(Actor);
			if (Candidate != nullptr && Candidate.HeroComponent != nullptr)
				return Candidate;
		}
		return nullptr;
	}

	// The fight has no health setter, only the manager's per-character multiplier, readable only through its effect: the
	// observed loss per pending damage. It is scaled by the factor and checked on the next hits. A ratio back at the base
	// means the multiplier does not act on dealt damage: it is put back and the factor is not applied here. Any other
	// ratio means the level set a new multiplier, which becomes the base.
	void ApplyMultiplier(AActor Enemy, float Lost)
	{
		UItoMeleeHealthState State = UItoMeleeHealthState::Get();
		AHazeMelee2DManager Fight = Manager();
		if (State == nullptr || Fight == nullptr || State.PendingDamage <= 0.f || State.bGaveUp)
			return;
		AHazeCharacter Hero = Cast<AHazeCharacter>(Fight.HeroComponent.Owner);
		if (Hero == nullptr)
			return;
		const int Factor = FMath::Max(1, ItoConfig::Get(ItoConfig::DamageMultiplier));
		const float Ratio = Lost / State.PendingDamage;
		if (State.AppliedMultiplier <= 0.f)
		{
			if (Factor <= 1)
				return;
			State.BaseRatio = Ratio;
			Use(State, Fight, Hero, Factor, "observed ratio " + Amount(Ratio));
			return;
		}
		if (Factor != State.AppliedFactor)
		{
			Use(State, Fight, Hero, Factor, "factor changed");
			return;
		}
		if (FMath::Abs(Ratio - State.AppliedMultiplier) <= State.AppliedMultiplier * RatioTolerance)
		{
			State.Mismatches = 0;
			ItoVehicleAssist::Set(ItoVehicleAssist::Attack, "Damage Multiplier " + Factor + "x confirmed on " + ItoLog::Describe(Enemy) + " (ratio "
				+ Amount(Ratio) + ")");
			return;
		}
		if (FMath::Abs(Ratio - State.BaseRatio) > State.BaseRatio * RatioTolerance && State.Rebases < MaxRebases)
		{
			State.Rebases += 1;
			State.BaseRatio = Ratio;
			Use(State, Fight, Hero, Factor, "the level changed the fight multiplier, observed ratio " + Amount(Ratio));
			return;
		}
		State.Mismatches += 1;
		if (State.Mismatches < MaxMismatches)
			return;
		Fight.SetCustomDamageMultiplier(Hero, State.BaseRatio);
		State.bGaveUp = true;
		ItoVehicleAssist::Fail("Damage Multiplier: the fight multiplier did not change the dealt damage (ratio " + Amount(Ratio) + " instead of "
			+ Amount(State.AppliedMultiplier) + "); original multiplier restored");
		ItoLog::Warning("Melee", ItoVehicleAssist::Value(ItoVehicleAssist::Failure));
	}

	void Use(UItoMeleeHealthState State, AHazeMelee2DManager Fight, AHazeCharacter Hero, int Factor, FString Why)
	{
		State.AppliedFactor = Factor;
		State.AppliedMultiplier = State.BaseRatio * Factor;
		State.Mismatches = 0;
		Fight.SetCustomDamageMultiplier(Hero, State.AppliedMultiplier);
		ItoLog::Info("Melee", "Damage Multiplier " + Factor + "x for " + ItoLog::Describe(Hero) + " in the plane fight: multiplier "
			+ Amount(State.AppliedMultiplier) + " (" + Why + ")");
	}

	void Reset()
	{
		UItoMeleeHealthState State = UItoMeleeHealthState::Get();
		if (State == nullptr)
			return;
		State.BaseRatio = 0.f;
		State.AppliedMultiplier = 0.f;
		State.AppliedFactor = 1;
		State.Mismatches = 0;
		State.Rebases = 0;
		State.bGaveUp = false;
	}

	FString Amount(float Value)
	{
		return ItoVehicleHealth::Amount(Value);
	}
}
