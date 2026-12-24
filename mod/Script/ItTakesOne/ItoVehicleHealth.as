import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoContext;

class UItoVehicleHealthState : UObjectTickable
{
	AActor LastVehicle;
	FString LastKind = "";
	float LastHealth = 0.f;
	float LastDamage = 0.f;
	float LastTime = -100.f;
	bool bLastPrevented = false;
	float Received = 0.f;
	float Prevented = 0.f;
	int Hits = 0;
	int PreventedHits = 0;
	int Refills = 0;
	int Crashes = 0;
	AActor PendingRecovery;
	FString PendingCause = "";
	float PendingAt = -100.f;
	FString LastCrash = "";
};

namespace UItoVehicleHealthState
{
	UItoVehicleHealthState Get()
	{
		return Cast<UItoVehicleHealthState>(Game::GetSingleton(UItoVehicleHealthState::StaticClass()));
	}
};

// Infinite Health for the players' own vehicles: each patched vehicle asks here right before it subtracts a hit from its
// health. The hit's effects, reactions and events still run; only the health loss is skipped, so a fatal hit never reaches
// the vehicle's destroy path. Scripted destructions that do not go through health are untouched.
namespace ItoVehicleHealth
{
	bool IsProtecting()
	{
		return ItoSolo::IsSessionActive() && ItoConfig::IsOn(ItoConfig::InfiniteHealth);
	}

	bool Absorbs(AActor Vehicle, FString Kind, float Damage, float Health)
	{
		if (Damage <= 0.f || !ItoSolo::IsSessionActive())
			return false;
		const bool bProtect = ItoConfig::IsOn(ItoConfig::InfiniteHealth);
		UItoVehicleHealthState State = UItoVehicleHealthState::Get();
		if (State != nullptr)
		{
			State.LastVehicle = Vehicle;
			State.LastKind = Kind;
			State.LastHealth = Health;
			State.LastDamage = Damage;
			State.LastTime = Time::GetRealTimeSeconds();
			State.bLastPrevented = bProtect;
			State.Received += Damage;
			State.Hits += 1;
			if (bProtect)
			{
				State.Prevented += Damage;
				State.PreventedHits += 1;
			}
		}
		const FString Text = Kind + " " + ItoLog::Describe(Vehicle) + ": damage " + Amount(Damage) + (bProtect ? " prevented by Infinite Health" : " taken")
			+ ", health " + Amount(Health) + (bProtect ? "" : " -> " + Amount(Health - Damage));
		ItoLog::Limited("vehicle:" + System::GetPathName(Vehicle), 1.f, "VehicleHealth", Text);
		ItoContext::SetCombat("", Text);
		return bProtect;
	}

	// Crash paths that destroy a vehicle without going through health (head-on wall hit, fall into a gap, crash landing,
	// scripted crash volume). With Infinite Health on, the crash is skipped while the impact, its physics and effects
	// still play, and the vehicle is put back at its last safe position when it cannot go on from where it is. During a
	// cutscene the scripted destruction is never touched.
	bool PreventsCrash(AActor Vehicle, FString Kind, FString Cause)
	{
		if (!IsProtecting() || Vehicle == nullptr)
			return false;
		AHazePlayerCharacter May = Game::GetMay();
		AHazePlayerCharacter Cody = Game::GetCody();
		if ((May != nullptr && May.bIsControlledByCutscene) || (Cody != nullptr && Cody.bIsControlledByCutscene))
			return false;
		UItoVehicleHealthState State = UItoVehicleHealthState::Get();
		if (State != nullptr)
		{
			State.Crashes += 1;
			State.PendingRecovery = Vehicle;
			State.PendingCause = Cause;
			State.PendingAt = Time::GetRealTimeSeconds();
			State.LastCrash = Kind + " " + Cause;
		}
		const FString Text = Kind + " " + ItoLog::Describe(Vehicle) + ": " + Cause + " prevented by Infinite Health";
		ItoLog::Limited("vehicle:crash:" + System::GetPathName(Vehicle) + Cause, 1.f, "VehicleHealth", Text);
		ItoContext::SetCombat("", Text);
		return true;
	}

	// The vehicle a prevented crash left to put back, taken once.
	bool TakeRecovery(AActor& OutVehicle, FString& OutCause)
	{
		UItoVehicleHealthState State = UItoVehicleHealthState::Get();
		if (State == nullptr || State.PendingRecovery == nullptr)
			return false;
		OutVehicle = State.PendingRecovery;
		OutCause = State.PendingCause;
		State.PendingRecovery = nullptr;
		return true;
	}

	void NoteRefill(AActor Vehicle, FString Kind, float From, float To)
	{
		UItoVehicleHealthState State = UItoVehicleHealthState::Get();
		if (State != nullptr)
			State.Refills += 1;
		ItoLog::Limited("vehicle:refill:" + System::GetPathName(Vehicle), 5.f, "VehicleHealth", "Infinite Health refilled " + Kind + " "
			+ ItoLog::Describe(Vehicle) + " from " + Amount(From) + " to " + Amount(To));
	}

	FString Amount(float Value)
	{
		const int Tenths = FMath::RoundToInt(Value * 10.f);
		return "" + (Tenths / 10) + "." + FMath::Abs(Tenths % 10);
	}

	FString Summary()
	{
		UItoVehicleHealthState State = UItoVehicleHealthState::Get();
		if (State == nullptr || (State.Hits == 0 && State.Crashes == 0))
			return "Infinite Health " + (IsProtecting() ? "on" : "off") + " for vehicles, no vehicle damage yet";
		return "Infinite Health " + (IsProtecting() ? "on" : "off") + " for vehicles; damage received " + Amount(State.Received) + " in " + State.Hits
			+ " hit(s), prevented " + Amount(State.Prevented) + " in " + State.PreventedHits + " hit(s), " + State.Refills + " refill(s), "
			+ State.Crashes + " crash(es) prevented" + (State.LastCrash.IsEmpty() ? "" : " (last " + State.LastCrash + ")") + "; last: "
			+ State.LastKind + " " + ItoLog::Describe(State.LastVehicle) + " " + Amount(State.LastDamage) + (State.bLastPrevented ? " prevented" : " taken");
	}
}
