import ItTakesOne.ItoLog;
import Cake.LevelSpecific.Garden.LevelActors.FrogPond.FrogPondMainFountainWhippable;
import Cake.LevelSpecific.Garden.WaterHose.WaterHoseImpactComponent;

class UItoFountainState : UObjectTickable
{
	AFrogPondMainFountainWhippable Crown;
	AActor Door;
	TArray<AActor> Holes;
	TArray<AActor> Plates;
	AActor Elevator;
	TArray<AActor> Exits;
	float ScanAt = -100.f;
	bool bCrossing = false;
	int Under = -1;
	float UnderAt = -100.f;
	bool bAloft = false;
	float SplitAt = -100.f;
};

namespace UItoFountainState
{
	UItoFountainState Get()
	{
		return Cast<UItoFountainState>(Game::GetSingleton(UItoFountainState::StaticClass()));
	}
};

// The main fountain of the pond: each hole May waters inside raises the plate Cody's frog needs next. Holes and plates both climb.
namespace ItoFountain
{
	const float ScanEvery = 2.f;
	const float Reach = 12000.f;
	const float InsideRing = 3300.f;
	const float RingDepth = 2200.f;
	const float Below = 4600.f;
	const float CrownHeight = 900.f;
	const float PlateReach = 1900.f;
	const float Lifted = 150.f;
	const float Raised = 500.f;
	const float FlightTime = 3.f;
	const float HoldTime = 0.5f;
	const float SplitShown = 1.f;
	const float CrownStep = 1900.f;
	const float ExitReach = 1700.f;
	const float ExitHeight = 900.f;

	bool IsNamed(AActor Actor, FString Part)
	{
		return Actor != nullptr && System::GetDisplayName(Actor.Class).Contains(Part);
	}

	void SortedByHeight(TArray<AActor>& Actors)
	{
		for (int Index = 1; Index < Actors.Num(); ++Index)
		{
			for (int At = Index; At > 0 && Actors[At].ActorLocation.Z < Actors[At - 1].ActorLocation.Z; --At)
				Actors.Swap(At, At - 1);
		}
	}

	bool Find(FVector Near)
	{
		UItoFountainState State = UItoFountainState::Get();
		if (State == nullptr)
			return false;
		if (!System::IsValid(State.Crown) && Time::GetRealTimeSeconds() - State.ScanAt > ScanEvery)
		{
			State.ScanAt = Time::GetRealTimeSeconds();
			State.Holes.Empty();
			State.Plates.Empty();
			State.Exits.Empty();
			State.bCrossing = false;
			State.Under = -1;
			TArray<AActor> Found;
			Gameplay::GetAllActorsOfClass(AFrogPondMainFountainWhippable::StaticClass(), Found);
			State.Crown = Found.Num() > 0 ? Cast<AFrogPondMainFountainWhippable>(Found[0]) : nullptr;
			if (State.Crown == nullptr)
				return false;
			Found.Empty();
			Gameplay::GetAllActorsOfClass(AHazeActor::StaticClass(), Found);
			for (AActor Actor : Found)
			{
				if (IsNamed(Actor, "FountainPlatformWaterHole"))
					State.Holes.Add(Actor);
				else if (IsNamed(Actor, "FrogPond_FountainPlatform"))
					State.Plates.Add(Actor);
				else if (IsNamed(Actor, "FountainCrawlspaceDoor"))
					State.Door = Actor;
				else if (IsNamed(Actor, "FountainElevatorPlatform"))
					State.Elevator = Actor;
				else if (IsNamed(Actor, "JumpingFrogDismountTrigger"))
					State.Exits.Add(Actor);
			}
			SortedByHeight(State.Holes);
			SortedByHeight(State.Plates);
			ItoLog::Info("Garden", "main fountain: " + State.Holes.Num() + " holes, " + State.Plates.Num() + " plates");
		}
		return System::IsValid(State.Crown) && State.Crown.ActorLocation.Dist2D(Near) < Reach;
	}

	FVector Middle()
	{
		return UItoFountainState::Get().Crown.ActorLocation + FVector(-1355.f, -1284.f, 0.f);
	}

	bool IsOnCrown(FVector At)
	{
		const FVector Centre = Middle();
		return At.Z > Centre.Z - CrownHeight && At.Dist2D(Centre) < InsideRing;
	}

	// May is under the fountain or on her way up while Cody already stands on top.
	bool WaitsOnCrown(FVector CodyAt, FVector MayAt)
	{
		return IsOnCrown(CodyAt) && !IsOnCrown(MayAt) && MayAt.Dist2D(Middle()) < Below;
	}

	// The place around At where the original lets a rider off the frog.
	bool DismountPlace(FVector At, FVector& OutPlace)
	{
		if (!Find(At))
			return false;
		for (AActor Exit : UItoFountainState::Get().Exits)
		{
			if (System::IsValid(Exit) && Exit.ActorLocation.Dist2D(At) < ExitReach && FMath::Abs(Exit.ActorLocation.Z - At.Z) < ExitHeight)
			{
				OutPlace = Exit.ActorLocation;
				return true;
			}
		}
		return false;
	}

	bool IsByElevator(FVector At)
	{
		return At.Dist2D(Middle()) < Below;
	}

	// Inside the ring of holes, under the crown.
	bool IsInside(FVector At)
	{
		const FVector Centre = Middle();
		return At.Dist2D(Centre) < InsideRing && At.Z < Centre.Z - RingDepth;
	}

	FVector InsidePlace()
	{
		return Middle() + FVector(-1279.f, -1134.f, -4616.f);
	}

	// Between the door of the pipe and the ring: the way through the crawl space.
	FVector PipePlace(FVector Here)
	{
		const FVector Centre = Middle();
		if (Here.X < Centre.X - 4700.f)
			return Centre + FVector(-4500.f, 35.f, -4700.f);
		if (Here.X < Centre.X - 3000.f)
			return Centre + FVector(-2640.f, 5.f, -4460.f);
		return InsidePlace();
	}

	UWaterHoseImpactComponent WaterPart(int Hole)
	{
		UItoFountainState State = UItoFountainState::Get();
		if (!State.Holes.IsValidIndex(Hole) || !System::IsValid(State.Holes[Hole]))
			return nullptr;
		return UWaterHoseImpactComponent::Get(State.Holes[Hole]);
	}

	// The water level of these holes never fills. The plate itself tells whether it is up: only its moving part rises.
	FVector PlateTop(int Index)
	{
		AActor Plate = UItoFountainState::Get().Plates[Index];
		USceneComponent Part = USceneComponent::Get(Plate, n"Platform");
		return Part != nullptr ? Part.WorldLocation : Plate.ActorLocation;
	}

	float HeightOf(int Index)
	{
		UItoFountainState State = UItoFountainState::Get();
		if (!State.Plates.IsValidIndex(Index) || !System::IsValid(State.Plates[Index]))
			return 0.f;
		return PlateTop(Index).Z - State.Plates[Index].ActorLocation.Z;
	}

	// The raised plate the rider is on, or left a moment ago in a jump; -1 on the shore.
	int PlateUnder(FVector At)
	{
		UItoFountainState State = UItoFountainState::Get();
		const float Now = Time::GetGameTimeSeconds();
		for (int Index = 0; Index < State.Plates.Num(); ++Index)
		{
			if (HeightOf(Index) > Lifted && State.Plates[Index].ActorLocation.Dist2D(At) < PlateReach)
			{
				State.Under = Index;
				State.UnderAt = Now;
				State.bAloft = false;
				return Index;
			}
		}
		State.bAloft = State.Under >= 0 && Now - State.UnderAt < FlightTime;
		if (!State.bAloft)
			State.Under = -1;
		return State.Under;
	}

	bool CanWater(int Hole)
	{
		UWaterHoseImpactComponent Comp = WaterPart(Hole);
		return Comp != nullptr && Comp.PlayerCanValidate(Game::GetMay());
	}

	// The next hole; the one of the rider's own plate where the next plate rises by itself or the crown follows.
	bool IsNextHole(AActor Hole, FVector RiderAt)
	{
		if (IsOnCrown(RiderAt))
			return false;
		const int Under = PlateUnder(RiderAt);
		return UItoFountainState::Get().Holes.FindIndex(Hole) == (CanWater(Under + 1) ? Under + 1 : Under);
	}

	// A plate sinks 2 s after its water stops, sooner than the next one can be watered and reached.
	void HoldUp(int Index)
	{
		if (CanWater(Index) && HeightOf(Index) > Lifted)
			WaterPart(Index).BeginHitByWater(HoldTime);
	}

	// True while the pair works the fountain from two places; the plate of the rider, and the one it jumps to, stay up meanwhile.
	bool KeepPlates(FVector FrogAt, FVector MayAt)
	{
		UItoFountainState State = UItoFountainState::Get();
		if (!Find(FrogAt) || State.Crown.Completed || !IsInside(MayAt))
			return false;
		State.SplitAt = Time::GetGameTimeSeconds();
		if (IsOnCrown(FrogAt))
			return true;
		const int Under = PlateUnder(FrogAt);
		HoldUp(Under);
		if (State.bAloft)
			HoldUp(Under + 1);
		return true;
	}

	bool IsHole(AActor Actor)
	{
		return IsNamed(Actor, "FountainPlatformWaterHole");
	}

	bool IsDoor(AActor Actor)
	{
		return IsNamed(Actor, "FountainCrawlspaceDoor");
	}

	// The companion Cody rides up alone while the human May waters inside: where his frog goes next, once that plate is up.
	bool NextPlate(FVector FrogAt, FVector MayAt, FVector& OutPlace, bool& bOutReady)
	{
		UItoFountainState State = UItoFountainState::Get();
		if (!Find(FrogAt) || State.Holes.Num() != State.Plates.Num() || State.Plates.Num() == 0)
			return false;
		if (!State.bCrossing)
		{
			if (!IsInside(MayAt) || IsOnCrown(FrogAt))
				return false;
			State.bCrossing = true;
		}
		if (IsOnCrown(FrogAt))
		{
			State.bCrossing = false;
			return false;
		}
		const int Next = PlateUnder(FrogAt) + 1;
		if (Next < State.Plates.Num())
		{
			OutPlace = PlateTop(Next);
			bOutReady = HeightOf(Next) > Raised;
			return true;
		}
		const FVector Centre = Middle();
		AActor Last = State.Plates[State.Plates.Num() - 1];
		const FVector Offset = Last.ActorLocation - Centre;
		const FVector Outward = Offset.GetSafeNormal2D();
		OutPlace = Centre + Outward * CrownStep;
		bOutReady = true;
		return true;
	}

	bool IsSplit()
	{
		UItoFountainState State = UItoFountainState::Get();
		return State != nullptr && System::IsValid(State.Crown) && Time::GetGameTimeSeconds() - State.SplitAt < SplitShown;
	}

	FString PlateLine(int Index)
	{
		UWaterHoseImpactComponent Comp = WaterPart(Index);
		FString Line = "plate " + (Index + 1);
		if (HeightOf(Index) > Raised)
			Line += " up";
		else if (HeightOf(Index) > Lifted)
			Line += " moving";
		else
			Line += " down";
		if (!CanWater(Index))
			return Line + " (rises by itself)";
		return Line + (Comp.bBeeingHitByWater ? " (watered)" : " (dry)");
	}

	FString Describe()
	{
		UItoFountainState State = UItoFountainState::Get();
		if (!IsSplit())
			return "";
		const int Count = State.Plates.Num();
		FString Line = "Cody's frog ";
		if (State.Under < 0)
			Line += "on the shore";
		else if (State.bAloft)
			Line += "jumping from " + PlateLine(State.Under);
		else
			Line += "on " + PlateLine(State.Under);
		if (State.Under + 1 < Count)
			return Line + ", next " + PlateLine(State.Under + 1) + " of " + Count;
		return Line + ", next the crown";
	}
}
