import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoContext;

class UItoDamageState : UObjectTickable
{
	AActor LastTarget;
	float LastTime = -100.f;
	float LastOriginal = 0.f;
	float LastFinal = 0.f;
	int LastFactor = 1;
	int Hits = 0;
};

namespace UItoDamageState
{
	UItoDamageState Get()
	{
		return Cast<UItoDamageState>(Game::GetSingleton(UItoDamageState::StaticClass()));
	}
};

// Damage Multiplier: called once per hit at each enemy family's own damage choke point, after the game's gates (control
// side, cooldown, batch maximum, ignored armor), so a chained sap explosion is never scaled twice and invulnerable or
// shielded states never reach it. Only damage players deal goes through these points.
namespace ItoDamage
{
	const float MaxDamage = 1000000.f;

	float Scale(float Damage, AActor Target, float HealthBefore, FString Family)
	{
		if (Damage <= 0.f || !ItoSolo::IsSessionActive())
			return Damage;
		const int Factor = ItoConfig::Get(ItoConfig::DamageMultiplier);
		const float Final = Factor > 1 ? FMath::Min(Damage * Factor, MaxDamage) : Damage;
		UItoDamageState State = UItoDamageState::Get();
		if (State != nullptr)
		{
			State.LastTarget = Target;
			State.LastTime = Time::GetRealTimeSeconds();
			State.LastOriginal = Damage;
			State.LastFinal = Final;
			State.LastFactor = Factor;
			State.Hits += 1;
		}
		const FString Text = Family + " " + ItoLog::Describe(Target) + ": original damage " + Describe(Damage) + ", Damage Multiplier " + Factor
			+ "x, final damage " + Describe(Final) + ", health before " + Describe(HealthBefore);
		ItoLog::Info("Damage", Text);
		ItoContext::SetCombat("", Text);
		return Final;
	}

	FString Describe(float Value)
	{
		const int Tenths = FMath::RoundToInt(Value * 10.f);
		return "" + (Tenths / 10) + "." + FMath::Abs(Tenths % 10);
	}

	// The last scaled hit on this actor since a moment, the evidence that an ignition really did damage.
	bool HitSince(AActor Target, float Since, float& OutOriginal, float& OutFinal, int& OutFactor)
	{
		UItoDamageState State = UItoDamageState::Get();
		if (State == nullptr || Target == nullptr || State.LastTarget != Target || State.LastTime < Since)
			return false;
		OutOriginal = State.LastOriginal;
		OutFinal = State.LastFinal;
		OutFactor = State.LastFactor;
		return true;
	}

	FString Summary()
	{
		UItoDamageState State = UItoDamageState::Get();
		if (State == nullptr || State.Hits == 0)
			return "Damage Multiplier " + ItoConfig::Get(ItoConfig::DamageMultiplier) + "x, no enemy damage yet";
		return "Damage Multiplier " + ItoConfig::Get(ItoConfig::DamageMultiplier) + "x, " + State.Hits + " hit(s); last on " + ItoLog::Describe(State.LastTarget)
			+ ": " + Describe(State.LastOriginal) + " x" + State.LastFactor + " = " + Describe(State.LastFinal);
	}
}
