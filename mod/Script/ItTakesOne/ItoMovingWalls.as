import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;

// Cuckoo Clock, the shaft of the time-controlled wall pair, with a human Cody: he slides the walls, May climbs them and then
// pushes the box lift down to him.
class UItoMovingWallsState : UObjectTickable
{
	AActor Walls;
	AActor Lift;
	bool bClimbing = false;
	bool bPushing = false;
	int Jumps = 0;
	int Misses = 0;
	FString Step = "";
	FVector Goal;
	FString Outcome = "none";
};

namespace UItoMovingWallsState
{
	UItoMovingWallsState Get()
	{
		return Cast<UItoMovingWallsState>(Game::GetSingleton(UItoMovingWallsState::StaticClass()));
	}
};

namespace ItoMovingWalls
{
	const float EndPoint = 0.1f;
	const float WallFace = 167.f;
	const float FootStep = 150.f;
	const float Top = 1900.f;
	const float LedgeOut = 1250.f;
	const float PitCorner = 3000.f;
	const float CornerSlack = 150.f;
	const float PitDepth = 3300.f;
	const float RowSlack = 400.f;

	// ------------------------------------------------------------------ rules

	// The wall the pair has brought in: 1 the right one (point 0), -1 the left one (point 1), 0 on the way.
	int BroughtIn(float Point)
	{
		if (Point <= EndPoint)
			return 1;
		return Point >= 1.f - EndPoint ? -1 : 0;
	}

	// May jumps only off the wall Cody brought in and still holds, so every crossing needs his next push.
	bool CanLeave(int Side, float Point, bool bHeld)
	{
		return bHeld && Side != 0 && BroughtIn(Point) == Side;
	}

	FVector Foot(FVector Wall, FVector Axis, int Side, float FloorHeight)
	{
		const FVector Spot = Wall - Axis * ((WallFace + FootStep) * Side);
		return FVector(Spot.X, Spot.Y, FloorHeight);
	}

	FVector AcrossPit(FVector Centre, FVector Axis, FVector Spot)
	{
		const FVector ToSpot = FVector(Spot.X - Centre.X, Spot.Y - Centre.Y, 0.f);
		const FVector Across = ToSpot - Axis * ToSpot.DotProduct(Axis);
		return Across.GetSafeNormal();
	}

	// The upper floor rings the pit: 0 out along the walls' axis, 1 across at the corner, 2 back in to the box.
	int LegOf(FVector At, FVector Centre, FVector Axis, FVector Spot)
	{
		const FVector Offset = At - Centre;
		if (Offset.DotProduct(AcrossPit(Centre, Axis, Spot)) > PitDepth - RowSlack)
			return 2;
		return FMath::Abs(Offset.DotProduct(Axis)) < PitCorner - CornerSlack ? 0 : 1;
	}

	FVector Way(FVector At, FVector Centre, FVector Axis, FVector Spot)
	{
		const int Leg = LegOf(At, Centre, Axis, Spot);
		if (Leg == 2)
			return Spot;
		const FVector Offset = At - Centre;
		const float Side = Offset.DotProduct(Axis) < 0.f ? -1.f : 1.f;
		const FVector Next = Centre + Axis * (PitCorner * Side) + AcrossPit(Centre, Axis, Spot) * (Leg == 0 ? 0.f : PitDepth);
		return FVector(Next.X, Next.Y, At.Z);
	}

	FString LegName(int Leg)
	{
		if (Leg == 0)
			return "along the ledge";
		return Leg == 1 ? "past the pit" : "to the box";
	}

	bool IsUp(FVector At, FVector Centre)
	{
		return At.Z - Centre.Z > Top;
	}

	// May is on the upper floor and Cody still under it: the box is his way up.
	bool NeedsLift(FVector May, FVector Cody, FVector Centre, float Reach)
	{
		const FVector Away = FVector(Cody.X - Centre.X, Cody.Y - Centre.Y, 0.f);
		return IsUp(May, Centre) && Cody.Z < Centre.Z + Top && Away.Size() < Reach;
	}

	// ------------------------------------------------------------------ live state

	void NoteWalls(AActor Walls)
	{
		UItoMovingWallsState State = UItoMovingWallsState::Get();
		if (State != nullptr)
			State.Walls = Walls;
	}

	void NoteLift(AActor Lift)
	{
		UItoMovingWallsState State = UItoMovingWallsState::Get();
		if (State != nullptr)
			State.Lift = Lift;
	}

	// The box reads its push from the stick, and the companion has none.
	bool PushesLift(AHazePlayerCharacter Player)
	{
		UItoMovingWallsState State = UItoMovingWallsState::Get();
		return State != nullptr && State.bPushing && ItoSolo::IsCompanion(Player);
	}

	FString Describe()
	{
		UItoMovingWallsState State = UItoMovingWallsState::Get();
		if (State == nullptr)
			return "companion none";
		if (State.Step.IsEmpty())
			return "companion idle, last outcome: " + State.Outcome;
		return "companion " + State.Step + ", " + State.Jumps + " wall jumps, " + State.Misses + " misses, next point " + ItoLog::Location(State.Goal);
	}
}
