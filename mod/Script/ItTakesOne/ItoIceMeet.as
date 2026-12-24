import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoMechanisms;

enum EItoIceSide
{
	None,
	Left,
	Right,
	Island
}

enum EItoMeetSite
{
	Cave,
	Summit
}

class UItoIceMeetState : UObjectTickable
{
	EItoMeetSite Site = EItoMeetSite::Cave;
	AActor Goal;
	FVector Frame;
	AActor CaveGoal;
	FVector CaveFrame;
	AActor SummitGoal;
	FVector SummitFrame;
	float ResolvedAt = -100.f;

	bool bAhead = false;
	int HumanRank = -1;
	FString Places = "";

	bool bEngaged = false;
	bool bReady = false;
	EItoIceSide Side = EItoIceSide::None;
	FVector Stand;

	bool bCrossing = false;
	float AskedAt = -100.f;
	float FailedAt = -100.f;

	FString Step = "";
	FString Outcome = "none";
};

namespace UItoIceMeetState
{
	UItoIceMeetState Get()
	{
		return Cast<UItoIceMeetState>(Game::GetSingleton(UItoIceMeetState::StaticClass()));
	}
};

// Two launches at each other, one from each ledge: over the frozen bowl of the ice cave and over the last gust before the tower.
namespace ItoIceMeet
{
	const FString Cave = "/Game/Maps/SnowGlobe/Mountain/SnowGlobe_Mountain_PlayerAttraction_BP";
	const FString GoalName = "PlayerTrigger_ReachedSync";
	const FString Climb = "/Game/Maps/SnowGlobe/Mountain/SnowGlobe_Mountain_WindWalk_BP";
	const FString EndName = "BothPlayerTrigger_EndWindWalk";
	const float ResolveEvery = 3.f;
	const int SummitEnd = 7;
	const int LedgeRank = 4;
	const int ShelfSpots = 7;
	const float CaveFloor = 11900.f;
	const int RouteEnd = 11;
	const float NodeSlack = 0.12f;
	const float LaunchNearest = 900.f;
	const float LaunchFarthest = 6900.f;
	const float RetryAfter = 10.f;
	const float AskedFor = 1.f;

	// ------------------------------------------------------------------ rules

	bool AtSummit()
	{
		UItoIceMeetState State = UItoIceMeetState::Get();
		return State != nullptr && State.Site == EItoMeetSite::Summit;
	}

	int LastNode()
	{
		return AtSummit() ? SummitEnd : RouteEnd;
	}

	// The places below are the level file's; the level streams in moved.
	FVector Frame()
	{
		UItoIceMeetState State = UItoIceMeetState::Get();
		return State == nullptr ? FVector::ZeroVector : State.Frame;
	}

	// From the left ledge through its arch, down behind the tower's fence and up beside the right one.
	FVector SummitPlace(int Index)
	{
		if (Index <= 0)
			return FVector(-11743.f, -68106.f, 22986.f);
		if (Index == 1)
			return FVector(-11250.f, -68350.f, 22990.f);
		if (Index == 2)
			return FVector(-10700.f, -68750.f, 22570.f);
		if (Index == 3)
			return FVector(-9200.f, -68780.f, 22210.f);
		if (Index == 4)
			return FVector(-7800.f, -68780.f, 22490.f);
		if (Index == 5)
			return FVector(-6950.f, -69150.f, 22580.f);
		return Index == 6 ? FVector(-6300.f, -69200.f, 22960.f) : FVector(-6110.f, -68454.f, 22998.f);
	}

	// From the left ledge down to the bowl's rim and up to the right one.
	FVector NodePlace(int Index)
	{
		if (AtSummit())
			return SummitPlace(Index);
		if (Index <= 0)
			return FVector(-24125.f, -107000.f, 12250.f);
		if (Index == 1)
			return FVector(-25000.f, -107800.f, 12250.f);
		if (Index == 2)
			return FVector(-24900.f, -108600.f, 12350.f);
		if (Index == 3)
			return FVector(-24600.f, -109600.f, 12350.f);
		if (Index == 4)
			return FVector(-24600.f, -110450.f, 12500.f);
		if (Index == 5)
			return FVector(-23800.f, -111400.f, 12400.f);
		if (Index == 6)
			return FVector(-21650.f, -112000.f, 12450.f);
		if (Index == 7)
			return FVector(-21250.f, -111350.f, 12050.f);
		if (Index == 8)
			return FVector(-20450.f, -111000.f, 12290.f);
		if (Index == 9)
			return FVector(-19250.f, -111000.f, 12250.f);
		return Index == 10 ? FVector(-18800.f, -110000.f, 12200.f) : FVector(-18725.f, -108875.f, 12275.f);
	}

	FVector Node(int Index)
	{
		return NodePlace(Index) + Frame();
	}

	FVector SummitLaunch(EItoIceSide Side, int Index)
	{
		const bool bLeft = Side == EItoIceSide::Left;
		if (Index == 0)
			return bLeft ? FVector(-11743.f, -68106.f, 22986.f) : FVector(-6110.f, -68454.f, 22998.f);
		if (Index == 1)
			return bLeft ? FVector(-11800.f, -68350.f, 22970.f) : FVector(-6150.f, -68800.f, 22983.f);
		return bLeft ? FVector(-11400.f, -68000.f, 23026.f) : FVector(-6400.f, -68400.f, 22972.f);
	}

	FVector LaunchPlace(EItoIceSide Side, int Index)
	{
		if (AtSummit())
			return SummitLaunch(Side, Index);
		if (Side == EItoIceSide::Left)
			return FVector(-24125.f, Index == 0 ? -107000.f : (Index == 1 ? -106625.f : -107225.f), 12250.f);
		if (Index == 0)
			return FVector(-18725.f, -108875.f, 12275.f);
		return Index == 1 ? FVector(-18825.f, -108975.f, 12250.f) : FVector(-18425.f, -108325.f, 12275.f);
	}

	FVector LaunchSpot(EItoIceSide Side, int Index)
	{
		return LaunchPlace(Side, Index) + Frame();
	}

	bool OnIsland(FVector Here)
	{
		const FVector At = Here - Frame();
		if (AtSummit())
			return At.Z > 21600.f && At.Z < 22500.f && At.X > -9300.f && At.X < -8200.f && At.Y > -68700.f && At.Y < -65000.f;
		return At.Z > CaveFloor && At.X > -21900.f && At.X < -19700.f && At.Y > -108600.f && At.Y < -106000.f;
	}

	EItoIceSide SummitLedge(FVector At)
	{
		if (At.Z < 22850.f || At.Z > 23900.f || At.Y < -69400.f || At.Y > -66900.f)
			return EItoIceSide::None;
		if (At.X > -12700.f && At.X < -11150.f)
			return EItoIceSide::Left;
		return At.X > -6650.f && At.X < -4300.f ? EItoIceSide::Right : EItoIceSide::None;
	}

	EItoIceSide LedgeAt(FVector Here)
	{
		const FVector At = Here - Frame();
		if (AtSummit())
			return OnIsland(Here) ? EItoIceSide::Island : SummitLedge(At);
		if (At.Z < CaveFloor || At.Y < -112000.f || At.Y > -105600.f || At.X < -27500.f || At.X > -16200.f)
			return EItoIceSide::None;
		if (OnIsland(Here))
			return EItoIceSide::Island;
		if (At.X < -22900.f)
			return EItoIceSide::Left;
		return At.X > -21600.f ? EItoIceSide::Right : EItoIceSide::None;
	}

	// Under the gaps north of the rim; the bowl itself is deeper than the ledges.
	bool FellInGap(FVector Here)
	{
		const FVector At = Here - Frame();
		return AtSummit() ? (At.Y > -72000.f && At.Z < 21900.f) : (At.Y > -111200.f && At.Z < 11700.f);
	}

	// The shelves before the ledges, from the ice bridge to the bowl's rim.
	bool OnShelves(FVector Here)
	{
		const FVector At = Here - Frame();
		return At.X > -27500.f && At.X < -11500.f && At.Y > -127500.f && At.Y <= -112000.f && At.Z > 9000.f && At.Z < 12900.f;
	}

	// One spot on each piece of ground before the ledges, in the order the pair crosses them.
	FVector ShelfPlace(int Index)
	{
		if (Index == 0)
			return FVector(-16051.f, -124383.f, 0.f);
		if (Index == 1)
			return FVector(-19700.f, -126900.f, 0.f);
		if (Index == 2)
			return FVector(-14500.f, -117700.f, 1.f);
		if (Index == 3)
			return FVector(-20751.f, -119485.f, 2.f);
		if (Index == 4)
			return FVector(-21702.f, -118427.f, 2.f);
		return Index == 5 ? FVector(-23813.f, -112618.f, 3.f) : FVector(-21650.f, -112000.f, 3.f);
	}

	// How far along the crossing a character stands; a gap lies between two ranks. Negative outside of it.
	int RankOf(FVector Here)
	{
		const FVector At = Here - Frame();
		const EItoIceSide Side = LedgeAt(Here);
		if (Side == EItoIceSide::Island)
			return LedgeRank + 1;
		if (AtSummit())
		{
			if (Side != EItoIceSide::None)
				return LedgeRank;
			return At.Y > -70300.f && At.Y < -66500.f && At.X > -11150.f && At.X < -6650.f && At.Z > 21900.f ? LedgeRank - 1 : -1;
		}
		const float Along = AlongRoute(Here);
		if (Side != EItoIceSide::None && (Along < 3.5f || Along > 8.6f))
			return LedgeRank;
		if (Side != EItoIceSide::None)
			return LedgeRank - 1;
		if (!OnShelves(Here))
			return -1;
		float Nearest = BIG_NUMBER;
		int Rank = -1;
		for (int Index = 0; Index < ShelfSpots; ++Index)
		{
			const FVector Spot = ShelfPlace(Index);
			const FVector Offset = At - Spot;
			const float Away = Offset.Size2D();
			if (Away >= Nearest)
				continue;
			Nearest = Away;
			Rank = int(Spot.Z);
		}
		return Rank;
	}

	FString PlaceName(FVector Here)
	{
		const int Rank = RankOf(Here);
		if (Rank < 0)
			return "open ground";
		if (Rank >= LedgeRank)
			return SideName(LedgeAt(Here));
		return AtSummit() ? "the windy ground between the ledges" : "shelf " + (Rank + 1);
	}

	EItoIceSide Opposite(EItoIceSide Side)
	{
		return Side == EItoIceSide::Left ? EItoIceSide::Right : EItoIceSide::Left;
	}

	// The original meeting point is halfway, and both fall from there.
	bool MeetsOverIsland(FVector A, FVector B)
	{
		const FVector Middle = (A + B) * 0.5f - Frame();
		if (AtSummit())
			return Middle.X > -9300.f && Middle.X < -8200.f && Middle.Y > -68800.f && Middle.Y < -65200.f;
		return Middle.X > -21700.f && Middle.X < -20400.f && Middle.Y > -108300.f && Middle.Y < -106200.f;
	}

	float AlongRoute(FVector At)
	{
		float Best = 0.f;
		float Nearest = BIG_NUMBER;
		for (int Index = 0; Index < LastNode(); ++Index)
		{
			const FVector From = Node(Index);
			const FVector Leg = Node(Index + 1) - From;
			const FVector Way = FVector(Leg.X, Leg.Y, 0.f);
			const FVector Offset = At - From;
			const float Share = FMath::Clamp(Offset.DotProduct(Way) / Way.DotProduct(Way), 0.f, 1.f);
			const FVector Off = Offset - Way * Share;
			const float Away = Off.Size2D();
			if (Away >= Nearest)
				continue;
			Nearest = Away;
			Best = float(Index) + Share;
		}
		return Best;
	}

	int NextStep(float Along, EItoIceSide Side)
	{
		if (Side == EItoIceSide::Right)
			return FMath::Min(FMath::FloorToInt(Along + NodeSlack) + 1, LastNode());
		return FMath::Max(FMath::CeilToInt(Along - NodeSlack) - 1, 0);
	}

	// Gaps between the rim and the ledges, and the rim itself on the way back up.
	bool JumpsTo(int Next, EItoIceSide Side)
	{
		if (AtSummit())
			return Side == EItoIceSide::Right ? Next == 6 : Next == 1;
		if (Side == EItoIceSide::Right)
			return Next == 2 || Next == 4 || Next == 9;
		return Next == 8 || Next == 6 || Next == 3 || Next == 1;
	}

	FString SideName(EItoIceSide Side)
	{
		if (Side == EItoIceSide::Island)
			return "island";
		if (Side == EItoIceSide::None)
			return "none";
		return Side == EItoIceSide::Left ? "left ledge" : "right ledge";
	}

	// ------------------------------------------------------------------ live cave

	// Both levels can be loaded at once; the human's place tells which crossing is on.
	bool Resolve(UItoIceMeetState State, FVector At)
	{
		if (Time::GetRealTimeSeconds() - State.ResolvedAt >= ResolveEvery)
		{
			State.ResolvedAt = Time::GetRealTimeSeconds();
			if (!System::IsValid(State.CaveGoal) && ItoMechanisms::FrameOf(Cave, GoalName, FVector(-21136.f, -107094.f, 12588.f), State.CaveFrame))
				State.CaveGoal = Cast<AActor>(FindObject(nullptr, ItoMechanisms::PlacedPath(Cave, GoalName)));
			if (!System::IsValid(State.SummitGoal) && ItoMechanisms::FrameOf(Climb, EndName, FVector(-8730.f, -66799.f, 22033.f), State.SummitFrame))
				State.SummitGoal = Cast<AActor>(FindObject(nullptr, ItoMechanisms::PlacedPath(Climb, EndName)));
		}
		const FVector Up = At - State.SummitFrame;
		const bool bSummit = System::IsValid(State.SummitGoal) && Up.Y > -74500.f && Up.Z > 20500.f;
		AActor Now = bSummit ? State.SummitGoal : State.CaveGoal;
		if (Now != State.Goal && (State.bEngaged || State.bCrossing || State.bAhead))
			return false;
		State.Goal = Now;
		State.Site = bSummit ? EItoMeetSite::Summit : EItoMeetSite::Cave;
		State.Frame = bSummit ? State.SummitFrame : State.CaveFrame;
		return System::IsValid(State.Goal);
	}

	bool Takes(AHazePlayerCharacter Companion, AHazePlayerCharacter Human)
	{
		UItoIceMeetState State = UItoIceMeetState::Get();
		if (State == nullptr || State.bEngaged)
			return false;
		if (State.bCrossing)
			return true;
		const float Now = Time::GetGameTimeSeconds();
		const float Gap = Companion.ActorLocation.Distance(Human.ActorLocation);
		if (Now - State.FailedAt < RetryAfter || Gap < LaunchNearest || Gap > LaunchFarthest || !Resolve(State, Human.ActorLocation) || AtSummit())
			return false;
		const int Behind = RankOf(Companion.ActorLocation);
		if (Behind < 0 || RankOf(Human.ActorLocation) < Behind)
			return false;
		State.AskedAt = Now;
		return true;
	}

	bool IsEngaged()
	{
		UItoIceMeetState State = UItoIceMeetState::Get();
		return State != nullptr && State.bEngaged;
	}

	bool CarriesRider(AHazePlayerCharacter Player)
	{
		UItoIceMeetState State = UItoIceMeetState::Get();
		return State != nullptr && (State.bEngaged || State.bCrossing || State.bAhead) && ItoSolo::IsCompanion(Player);
	}

	FString Describe()
	{
		UItoIceMeetState State = UItoIceMeetState::Get();
		if (State == nullptr)
			return "none";
		if (State.bCrossing)
			return State.Step + "; the companion launches to the human; " + State.Places;
		if (State.bAhead)
			return State.Step + "; the companion keeps its side until the human stands there; " + State.Places;
		if (!State.bEngaged)
			return "idle; last outcome: " + State.Outcome;
		return State.Step + "; companion to the " + SideName(State.Side) + " at " + ItoLog::Location(State.Stand) + (State.bReady ? ", ready to launch" : "") + "; ends with " + State.Goal.Name.ToString() + "; " + State.Places
			+ "; last outcome: " + State.Outcome;
	}
}
