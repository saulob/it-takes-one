import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoMagnetCoop;
import Cake.Interactions.Windup.WindupActor;
import Cake.LevelSpecific.Clockwork.Windup.WindupKeyActor;
import Cake.LevelSpecific.SnowGlobe.Mountain.MovingIce;

enum EItoCabinPhase
{
	None,
	Boarding,
	Riding,
	Closed
}

class UItoCabinState : UObjectTickable
{
	AWindupKeyActor Lever;
	AMovingIce Car;
	AActor Lift;
	float ResolvedAt = -100.f;
	EItoCabinPhase Phase = EItoCabinPhase::None;
	bool bAboard = false;

	FString Step = "";
	FVector Goal;
	FString Outcome = "none";
};

namespace UItoCabinState
{
	UItoCabinState Get()
	{
		return Cast<UItoCabinState>(Game::GetSingleton(UItoCabinState::StaticClass()));
	}
};

// The two closed cabins worked by a key inside them: the village's cable car and the lift to the core. Everything is measured from
// the key, which the moving cable car carries along.
namespace ItoCabin
{
	const FString LeverClass = "BP_SnowGlobe_WindUpLever_C";
	const FString CarClass = "BP_CableCar_C";
	const FString LiftName = "BP_SnowGlobe_LakeElevator_2";
	const float ResolveEvery = 2.f;
	const float LeverReach = 3000.f;
	const float SameCabin = 400.f;
	const float InsideRadius = 620.f;
	const float FloorBelow = 350.f;
	const float RoofAbove = 450.f;

	// ------------------------------------------------------------------ rules

	bool IsInside(FVector Offset)
	{
		return Offset.Size2D() < InsideRadius && Offset.Z > -FloorBelow && Offset.Z < RoofAbove;
	}

	// The wound key starts the car at once; the lift stays shut until the game moves both characters on. A stopped car with a wound
	// key has arrived.
	EItoCabinPhase PhaseFor(bool bHumanInside, bool bMoving, bool bWound, bool bIsLift)
	{
		if (!bHumanInside)
			return EItoCabinPhase::None;
		if (bMoving)
			return EItoCabinPhase::Riding;
		if (!bWound)
			return EItoCabinPhase::Boarding;
		return bIsLift ? EItoCabinPhase::Closed : EItoCabinPhase::None;
	}

	FString PhaseName(EItoCabinPhase Phase)
	{
		if (Phase == EItoCabinPhase::Boarding)
			return "boarding";
		if (Phase == EItoCabinPhase::Riding)
			return "riding";
		if (Phase == EItoCabinPhase::Closed)
			return "doors closed";
		return "idle";
	}

	// ------------------------------------------------------------------ live cabin

	bool Resolve(UItoCabinState State, FVector Near)
	{
		if (System::IsValid(State.Lever) && State.Lever.ActorLocation.Distance(Near) < LeverReach)
			return true;
		if (Time::GetRealTimeSeconds() - State.ResolvedAt < ResolveEvery)
			return false;
		State.ResolvedAt = Time::GetRealTimeSeconds();
		State.Lever = nullptr;
		State.Car = nullptr;
		State.Lift = nullptr;
		TArray<AActor> Levers;
		Gameplay::GetAllActorsOfClass(AWindupKeyActor::StaticClass(), Levers);
		for (AActor Actor : Levers)
		{
			if (ItoMagnetCoop::ClassNameOf(Actor) != LeverClass || Actor.ActorLocation.Distance(Near) > LeverReach)
				continue;
			FindCabin(State, Cast<AWindupKeyActor>(Actor));
			if (State.Lever != nullptr)
				return true;
		}
		return false;
	}

	void FindCabin(UItoCabinState State, AWindupKeyActor Lever)
	{
		TArray<AActor> Cars;
		Gameplay::GetAllActorsOfClass(AMovingIce::StaticClass(), Cars);
		for (AActor Actor : Cars)
		{
			AMovingIce Car = Cast<AMovingIce>(Actor);
			if (ItoMagnetCoop::ClassNameOf(Actor) != CarClass)
				continue;
			const FVector Gap = Car.MovingComponent.WorldLocation - Lever.ActorLocation;
			if (Gap.Size2D() > SameCabin)
				continue;
			State.Car = Car;
			State.Lever = Lever;
			return;
		}
		State.Lift = ItoMagnetCoop::Sibling(Lever, LiftName);
		if (State.Lift != nullptr)
			State.Lever = Lever;
	}

	bool IsMoving(UItoCabinState State)
	{
		return System::IsValid(State.Car) && State.Car.bIsActive;
	}

	bool Contains(UItoCabinState State, FVector Location)
	{
		return IsInside(Location - State.Lever.ActorLocation);
	}

	// The original standing place of the handle farthest from the human.
	FVector SpotAwayFrom(UItoCabinState State, FVector Human)
	{
		FVector Best = State.Lever.ActorLocation;
		float Farthest = -1.f;
		for (int Index = 0; Index < State.Lever.AllInteractions.Num(); ++Index)
		{
			const FVector Stand = State.Lever.AllInteractions[Index].GetMovementDestination().Location;
			if (Stand.Distance(Human) <= Farthest)
				continue;
			Farthest = Stand.Distance(Human);
			Best = Stand;
		}
		return Best;
	}

	bool CarriesRider(AHazePlayerCharacter Player)
	{
		UItoCabinState State = UItoCabinState::Get();
		return State != nullptr && State.Phase == EItoCabinPhase::Riding && ItoSolo::IsCompanion(Player) && System::IsValid(State.Lever);
	}

	FString Describe()
	{
		UItoCabinState State = UItoCabinState::Get();
		if (State == nullptr)
			return "none";
		const FString Last = "last outcome: " + State.Outcome;
		if (State.Phase == EItoCabinPhase::None || !System::IsValid(State.Lever))
			return "idle; " + Last;
		return (State.Car != nullptr ? "cable car " : "core lift ") + PhaseName(State.Phase) + ", companion " + (State.bAboard ? "aboard" : "not aboard yet") + "; " + State.Step
			+ "; spot " + ItoLog::Location(State.Goal) + "; " + Last;
	}
}
