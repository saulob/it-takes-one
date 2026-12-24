import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoGardenPlant;
import Cake.LevelSpecific.Garden.ControllablePlants.Beanstalk.Beanstalk;
import Cake.LevelSpecific.Garden.ControllablePlants.Beanstalk.BeanstalkLeafPair;

class UItoLeafWalkState : UObjectTickable
{
	AActor Soil;
	bool bEngaged = false;
	bool bAcross = false;
	int Leg = -1;
	int Leaf = -1;
	int Falls = 0;
	FVector Target;
	FString Step = "";
	FString Outcome = "none";
};

namespace UItoLeafWalkState
{
	UItoLeafWalkState Get()
	{
		return Cast<UItoLeafWalkState>(Game::GetSingleton(UItoLeafWalkState::StaticClass()));
	}
};

// Companion May on the leaves a human Cody grows: one pair at a time, only onto a leaf that is already solid.
namespace ItoLeafWalk
{
	const float JumpReach = 1100.f;
	const float SideReach = 220.f;
	const float LeastScale = 0.3f;
	const float ShoreStep = 150.f;
	const int ShoreSteps = 8;
	const float ShoreInland = 200.f;
	const int FallsBeforePlacing = 3;
	const float Together = 1500.f;

	// ------------------------------------------------------------------ rules

	// The pair to go to from pair Held: the next one, or from the ground the first within a jump; -1 when she has to wait.
	int NextLeaf(int Held, TArray<float> Distances, TArray<bool> Usable)
	{
		if (Held >= 0)
			return Held + 1 < Distances.Num() && Usable[Held + 1] && Distances[Held + 1] <= JumpReach ? Held + 1 : -1;
		for (int Index = 0; Index < Distances.Num(); ++Index)
		{
			if (Usable[Index] && Distances[Index] <= JumpReach)
				return Index;
		}
		return -1;
	}

	bool IsApart(bool bAcross, bool bCodyAcross, float Distance)
	{
		return bAcross && !bCodyAcross && Distance > Together;
	}

	// ------------------------------------------------------------------ live leaves

	// The half of the pair closer to From that is large enough to land on.
	FVector SideOf(ABeanstalkLeafPair Leaf, FVector From)
	{
		const FVector Centre = Leaf.ActorLocation;
		const FVector Left = Centre - Leaf.ActorRightVector * (SideReach * Leaf.LeftLeafTargetScale);
		const FVector Right = Centre + Leaf.ActorRightVector * (SideReach * Leaf.RightLeafTargetScale);
		if (Leaf.LeftLeafTargetScale < LeastScale)
			return Right;
		if (Leaf.RightLeafTargetScale < LeastScale)
			return Left;
		return Left.Distance(From) < Right.Distance(From) ? Left : Right;
	}

	// Firm ground of the trip's far side within a jump of From.
	bool FindShore(int Leg, FVector From, FVector Shift, TArray<AActor> Ignore, FVector& OutShore)
	{
		if (Leg < 0)
			return false;
		FVector Toward = ItoGardenPlant::Landing(Leg) + Shift - From;
		Toward.Z = 0.f;
		Toward = Toward.GetSafeNormal();
		for (int Step = 1; Step <= ShoreSteps; ++Step)
		{
			const FVector Probe = From + Toward * (ShoreStep * Step);
			FHitResult Floor;
			if (!System::LineTraceSingle(Probe + FVector::UpVector * 450.f, Probe - FVector::UpVector * 700.f, ETraceTypeQuery::Visibility, false, Ignore,
				EDrawDebugTrace::None, Floor, true) || !Floor.bBlockingHit || Floor.ImpactNormal.Z < 0.7f)
				continue;
			if (Cast<ABeanstalkLeafPair>(Floor.Actor) != nullptr || Cast<ABeanstalk>(Floor.Actor) != nullptr
				|| !ItoGardenPlant::OnLanding(Leg, Floor.ImpactPoint - Shift))
				continue;
			OutShore = Floor.ImpactPoint + Toward * ShoreInland;
			return true;
		}
		return false;
	}

	bool CarriesRider(AHazePlayerCharacter Player)
	{
		UItoLeafWalkState State = UItoLeafWalkState::Get();
		return State != nullptr && State.bEngaged && ItoSolo::IsCompanion(Player);
	}

	FString Describe()
	{
		UItoLeafWalkState State = UItoLeafWalkState::Get();
		if (State == nullptr)
			return "none";
		if (!State.bEngaged)
			return "idle; last outcome: " + State.Outcome;
		return State.Step + "; trip " + State.Leg + ", on pair " + State.Leaf + ", next landing " + ItoLog::Location(State.Target) + ", falls " + State.Falls
			+ "; done once she stands past the leaves";
	}
}
