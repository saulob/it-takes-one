import Vino.Movement.Capabilities.Swimming.SnowGlobeSwimmingComponent;

class UItoSwimState : UObjectTickable
{
	TArray<FVector> Points;
	float Best = 0.f;
	float StuckTime = 0.f;
	float ShoreTime = 0.f;
	FString LastRegroup = "none";
};

namespace UItoSwimState
{
	UItoSwimState Get()
	{
		return Cast<UItoSwimState>(Game::GetSingleton(UItoSwimState::StaticClass()));
	}
};

// Under water nobody is grounded, so the companion follows the human's own 3D swim path and regroups on it.
namespace ItoSwim
{
	const float Spacing = 150.f;
	const int Length = 64;
	const float Probe = 45.f;
	const float StuckLimit = 4.f;
	const float ShoreLimit = 4.f;
	const float StuckStep = 60.f;
	const float ClosestSpot = 350.f;
	const float FarthestSpot = 1800.f;
	const float DiveBelow = 250.f;
	const float ClimbReach = 450.f;
	const float BehindDistance = 900.f;
	const float CatchUp = 1.15f;

	bool InWater(AHazePlayerCharacter Player)
	{
		USnowGlobeSwimmingComponent Swim = USnowGlobeSwimmingComponent::Get(Player);
		return Swim != nullptr && Swim.IsSwimmingActive();
	}

	bool AtSurface(AHazePlayerCharacter Player)
	{
		USnowGlobeSwimmingComponent Swim = USnowGlobeSwimmingComponent::Get(Player);
		return Swim != nullptr && Swim.SwimmingState == ESwimmingState::Surface;
	}

	// In a pillar, or on the dash out of one.
	bool InVortex(AHazePlayerCharacter Player)
	{
		USnowGlobeSwimmingComponent Swim = USnowGlobeSwimmingComponent::Get(Player);
		return Swim != nullptr && (Swim.bVortexActive || Swim.SwimmingState == ESwimmingState::Vortex || Swim.SwimmingState == ESwimmingState::VortexDash);
	}

	// A vortex pillar moves the swimmer itself and reads the stick its own way.
	bool Steers(AHazePlayerCharacter Player)
	{
		USnowGlobeSwimmingComponent Swim = USnowGlobeSwimmingComponent::Get(Player);
		return Swim != nullptr && Swim.bIsInWater && !Swim.bVortexActive && Swim.SwimmingState != ESwimmingState::Vortex && Swim.SwimmingState != ESwimmingState::VortexDash;
	}

	bool Dives(bool bSurface, float Above)
	{
		return bSurface && Above < -DiveBelow;
	}

	// The human's swim dashes raise its desired speed; left behind, the companion gets a little more than that, within the original cruise.
	float SpeedFor(float Own, float Theirs, float Behind, float Cruise)
	{
		if (Behind < BehindDistance)
			return Own;
		return FMath::Max(Own, FMath::Min(Theirs * CatchUp, Cruise));
	}

	void KeepUp(AHazePlayerCharacter Companion, AHazePlayerCharacter Human)
	{
		USnowGlobeSwimmingComponent Own = USnowGlobeSwimmingComponent::Get(Companion);
		USnowGlobeSwimmingComponent Theirs = USnowGlobeSwimmingComponent::Get(Human);
		if (Own == nullptr || Theirs == nullptr || !Steers(Companion) || !Steers(Human))
			return;
		Own.DesiredSpeed = SpeedFor(Own.DesiredSpeed, Theirs.DesiredSpeed, Companion.ActorLocation.Distance(Human.ActorLocation), SwimmingSettings::Speed.DesiredCruise);
	}

	bool ClimbsOut(bool bSurface, float Above, float Flat)
	{
		return bSurface && Above > 0.f && Flat < ClimbReach;
	}

	// The last point of the human's path in plain sight; the human itself counts as the point after the last one. -1: none.
	int Furthest(TArray<bool> Visible)
	{
		for (int Index = Visible.Num() - 1; Index >= 0; --Index)
		{
			if (Visible[Index])
				return Index;
		}
		return -1;
	}

	bool IsSpot(float FromHuman, bool bFree, bool bReaches)
	{
		return bFree && bReaches && FromHuman >= ClosestSpot && FromHuman <= FarthestSpot;
	}

	void Forget()
	{
		UItoSwimState State = UItoSwimState::Get();
		if (State != nullptr)
			State.Points.Empty();
	}

	void Record(AHazePlayerCharacter Human)
	{
		UItoSwimState State = UItoSwimState::Get();
		if (State == nullptr || !Steers(Human))
			return;
		if (State.Points.Num() > 0 && State.Points[State.Points.Num() - 1].Distance(Human.ActorLocation) < Spacing)
			return;
		State.Points.Add(Human.ActorLocation);
		if (State.Points.Num() > Length)
			State.Points.RemoveAt(0);
	}

	bool Clear(AHazePlayerCharacter Companion, FVector From, FVector To)
	{
		TArray<AActor> Ignore;
		Ignore.Add(Companion);
		Ignore.Add(Companion.OtherPlayer);
		FHitResult Hit;
		const FVector Lift = Companion.MovementWorldUp * Companion.CapsuleComponent.GetScaledCapsuleHalfHeight();
		return !System::SphereTraceSingle(From + Lift, To + Lift, Probe, ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Hit, true)
			|| !Hit.bBlockingHit;
	}

	// Straight to the human when nothing is between them, otherwise along the way the human swam.
	FVector Target(AHazePlayerCharacter Companion, AHazePlayerCharacter Human)
	{
		UItoSwimState State = UItoSwimState::Get();
		if (Clear(Companion, Companion.ActorLocation, Human.ActorLocation) || State.Points.Num() == 0)
			return Human.ActorLocation;
		TArray<bool> Visible;
		for (FVector Point : State.Points)
			Visible.Add(Clear(Companion, Companion.ActorLocation, Point));
		const int Index = Furthest(Visible);
		if (Index < 0)
			return State.Points[State.Points.Num() - 1];
		// At the last visible point already: the next one is around the corner.
		const int Next = Companion.ActorLocation.Distance(State.Points[Index]) < Spacing ? FMath::Min(Index + 1, State.Points.Num() - 1) : Index;
		return State.Points[Next];
	}

	void Restart()
	{
		UItoSwimState State = UItoSwimState::Get();
		State.Best = BIG_NUMBER;
		State.StuckTime = 0.f;
		State.ShoreTime = 0.f;
	}

	bool IsStuck(float Remaining, float DeltaTime)
	{
		UItoSwimState State = UItoSwimState::Get();
		if (Remaining < State.Best - StuckStep || Remaining > State.Best + Spacing * 3.f)
		{
			State.Best = Remaining;
			State.StuckTime = 0.f;
			return false;
		}
		State.StuckTime += DeltaTime;
		return State.StuckTime > StuckLimit;
	}

	// A place the human swam through, near it and with open water between them.
	bool RegroupSpot(AHazePlayerCharacter Companion, AHazePlayerCharacter Human, FVector& OutSpot, FString& OutWhy)
	{
		UItoSwimState State = UItoSwimState::Get();
		for (int Index = State.Points.Num() - 1; Index >= 0; --Index)
		{
			const FVector Point = State.Points[Index];
			const bool bFree = Clear(Companion, Point, Point + Companion.MovementWorldUp);
			const bool bReaches = bFree && Clear(Companion, Point, Human.ActorLocation);
			if (!IsSpot(Point.Distance(Human.ActorLocation), bFree, bReaches))
				continue;
			OutSpot = Point;
			return true;
		}
		OutWhy = "no point of the human's swim path (" + State.Points.Num() + ") is clear and within reach of the human yet";
		return false;
	}

	FString DescribeOne(AHazePlayerCharacter Player)
	{
		if (Player == nullptr || !InWater(Player))
			return "not swimming";
		USnowGlobeSwimmingComponent Swim = USnowGlobeSwimmingComponent::Get(Player);
		return "" + Swim.SwimmingState + ", desired speed " + int(Swim.DesiredSpeed);
	}

	FString Describe()
	{
		UItoSwimState State = UItoSwimState::Get();
		if (State == nullptr)
			return "none";
		return "May " + DescribeOne(Game::GetMay()) + "; Cody " + DescribeOne(Game::GetCody()) + "; path points " + State.Points.Num() + "; last regroup in water: " + State.LastRegroup;
	}
}
