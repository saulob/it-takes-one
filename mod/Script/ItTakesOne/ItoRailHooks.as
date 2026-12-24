import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoMechanisms;
import ItTakesOne.ItoMagnetCoop;
import Cake.LevelSpecific.SnowGlobe.Magnetic.Magnets.MagnetGenericComponent;
import Vino.LevelSpecific.Snowglobe.SnowGlobeMagnetSplineComponent;
import Vino.Movement.Swinging.SwingPoint;

enum EItoHookStage
{
	Away,
	Start,
	FirstHook,
	SecondHook,
	Landed
}

class UItoRailHooksState : UObjectTickable
{
	AActor First;
	AActor Second;
	USnowGlobeMagnetSplineComponent FirstRail;
	USnowGlobeMagnetSplineComponent SecondRail;
	USwingPointComponent FirstPoint;
	USwingPointComponent SecondPoint;
	float ResolvedAt = -100.f;
	FVector Frame;

	bool bEngaged = false;
	bool bComplete = false;
	EItoHookStage Stage = EItoHookStage::Away;

	FString Step = "";
	FVector Goal;
	FString LastMove = "none";
	FString Outcome = "none";
};

namespace UItoRailHooksState
{
	UItoRailHooksState Get()
	{
		return Cast<UItoRailHooksState>(Game::GetSingleton(UItoRailHooksState::StaticClass()));
	}
};

// The two hooks over the mountain cave's chasm. Cody grapples them and is carried; May pulls them along their rails from the
// catwalk above, walks that catwalk to its end and drops onto the same platform.
namespace ItoRailHooks
{
	const FString Cave = "/Game/Maps/SnowGlobe/Mountain/SnowGlobe_Mountain_Cave_BP";
	const FString HookClass = "BP_SwingPulley_C";
	const float ResolveEvery = 2.f;
	const float EndShare = 0.05f;
	const int RoutePoints = 16;
	const int CatwalkFrom = 7;
	const float CornerReach = 90.f;
	const float MagnetReach = 1850.f;
	const float WeakPull = 0.2f;
	const float GoodPull = 0.35f;
	const float WaitsAt = 5000.f;

	// ------------------------------------------------------------------ the place

	// The places below are the level file's; the level streams in moved.
	FVector Frame()
	{
		UItoRailHooksState State = UItoRailHooksState::Get();
		return State == nullptr ? FVector::ZeroVector : State.Frame;
	}

	// From the ledge under the first hook back up to the catwalk and along it to its open end.
	FVector RoutePlace(int Index)
	{
		if (Index <= 0)
			return FVector(101200.f, -37600.f, -11719.f);
		if (Index == 1)
			return FVector(102000.f, -36400.f, -11437.f);
		if (Index == 2)
			return FVector(102400.f, -36100.f, -11208.f);
		if (Index == 3)
			return FVector(102800.f, -36000.f, -11168.f);
		if (Index == 4)
			return FVector(102700.f, -35800.f, -11023.f);
		if (Index == 5)
			return FVector(102000.f, -35900.f, -10983.f);
		if (Index == 6)
			return FVector(101200.f, -36600.f, -10861.f);
		if (Index == 7)
			return FVector(100400.f, -37200.f, -10787.f);
		if (Index == 8)
			return FVector(99800.f, -37400.f, -10813.f);
		if (Index == 9)
			return FVector(98400.f, -38500.f, -10775.f);
		if (Index == 10)
			return FVector(96700.f, -40100.f, -10774.f);
		if (Index == 11)
			return FVector(95450.f, -41800.f, -10780.f);
		if (Index == 12)
			return FVector(95400.f, -42800.f, -10778.f);
		if (Index == 13)
			return FVector(95100.f, -44100.f, -10785.f);
		if (Index == 14)
			return FVector(94850.f, -45700.f, -10730.f);
		return FVector(94500.f, -47050.f, -10680.f);
	}

	FVector RoutePoint(int Index)
	{
		return RoutePlace(Index) + Frame();
	}

	FVector Brink()
	{
		return FVector(100800.f, -38400.f, -11928.f) + Frame();
	}

	FVector Platform()
	{
		return FVector(95600.f, -47600.f, -12225.f) + Frame();
	}

	bool OnPlatform(FVector Here)
	{
		const FVector At = Here - Frame();
		return At.Y < -45700.f && At.Z < -11700.f && At.Z > -12900.f;
	}

	bool OnLedge(FVector Here)
	{
		const FVector At = Here - Frame();
		return At.X > 99800.f && At.X < 103300.f && At.Y < -36900.f && At.Y > -39600.f && At.Z < -11350.f && At.Z > -12400.f;
	}

	bool IsBelow(FVector Here)
	{
		const FVector At = Here - Frame();
		return At.Z < -12950.f;
	}

	// The way along the route, as a point index plus the share of the stretch after it.
	float AlongRoute(FVector At)
	{
		float Best = 0.f;
		float Nearest = BIG_NUMBER;
		for (int Index = 0; Index < RoutePoints - 1; ++Index)
		{
			const FVector From = RoutePoint(Index);
			const FVector Way = RoutePoint(Index + 1) - From;
			const FVector Offset = At - From;
			const float Share = FMath::Clamp(Offset.DotProduct(Way) / Way.DotProduct(Way), 0.f, 1.f);
			const float Away = At.Distance(From + Way * Share);
			if (Away >= Nearest)
				continue;
			Nearest = Away;
			Best = Index + Share;
		}
		return Best;
	}

	FVector OnRoute(float Along)
	{
		const int Index = FMath::Clamp(int(Along), 0, RoutePoints - 2);
		const FVector From = RoutePoint(Index);
		const FVector Way = RoutePoint(Index + 1) - From;
		return From + Way * FMath::Clamp(Along - Index, 0.f, 1.f);
	}

	float AwayFromRoute(FVector At)
	{
		return At.Distance(OnRoute(AlongRoute(At)));
	}

	// The next corner on the way from Here to There, or There itself on the same stretch.
	float NextAlong(float Here, float There)
	{
		const int Step = There > Here ? 1 : -1;
		int Corner = There > Here ? int(Here) + 1 : int(Here + 0.999f) - 1;
		if (RoutePoint(Corner).Distance(OnRoute(Here)) < CornerReach)
			Corner += Step;
		return Step > 0 ? FMath::Min(There, Corner + 0.f) : FMath::Max(There, Corner + 0.f);
	}

	float LengthBetween(float A, float B)
	{
		const float Low = FMath::Min(A, B);
		const float High = FMath::Max(A, B);
		float Length = 0.f;
		for (int Index = 0; Index < RoutePoints - 1; ++Index)
		{
			const float Covered = FMath::Min(High, Index + 1.f) - FMath::Max(Low, Index + 0.f);
			if (Covered > 0.f)
				Length += RoutePoint(Index + 1).Distance(RoutePoint(Index)) * Covered;
		}
		return Length;
	}

	// ------------------------------------------------------------------ rules

	EItoHookStage StageFor(EItoHookStage Before, bool bOnFirst, bool bOnSecond, bool bStands, bool bPlatform, bool bLedge)
	{
		if (bOnFirst)
			return EItoHookStage::FirstHook;
		if (bOnSecond)
			return EItoHookStage::SecondHook;
		if (!bStands)
			return Before;
		if (bPlatform)
			return EItoHookStage::Landed;
		return bLedge ? EItoHookStage::Start : EItoHookStage::Away;
	}

	// The hook May moves now: 1, 2, or 0 for none.
	int HookToMove(EItoHookStage Stage, bool bFirstAcross)
	{
		if (Stage == EItoHookStage::Start)
			return 1;
		if (Stage == EItoHookStage::FirstHook)
			return bFirstAcross ? 2 : 1;
		return Stage == EItoHookStage::SecondHook ? 2 : 0;
	}

	// To Cody's side while he needs to reach it, across once it carries him.
	bool MovesAcross(EItoHookStage Stage, int Hook)
	{
		return (Stage == EItoHookStage::FirstHook && Hook == 1) || (Stage == EItoHookStage::SecondHook && Hook == 2);
	}

	// The share of May's pull that moves a hook along Way: her pole attracts or repels its magnet.
	float PullAlong(FVector From, FVector Magnet, FVector Way, bool bAttracts)
	{
		const FVector Offset = From + FVector::UpVector * 90.f - Magnet;
		const FVector Toward = Offset.GetSafeNormal();
		return Toward.DotProduct(Way) * (bAttracts ? 1.f : -1.f);
	}

	// The nearest place on the catwalk with a good pull that lasts to the rail's End, else one to start from. -1: none in reach.
	float StandFor(FVector Magnet, FVector End, FVector Way, bool bAttracts, float Here)
	{
		float Best = -1.f;
		float BestScore = -BIG_NUMBER;
		for (int Step = CatwalkFrom * 4; Step <= RoutePoints * 4 - 4; ++Step)
		{
			const float Along = Step * 0.25f;
			const FVector Spot = OnRoute(Along);
			const float Pull = PullAlong(Spot, Magnet, Way, bAttracts);
			if (Spot.Distance(Magnet) > MagnetReach || Pull <= WeakPull)
				continue;
			float Score = Pull > GoodPull ? 1.f - LengthBetween(Here, Along) / 50000.f : Pull;
			if (PullAlong(Spot, End, Way, bAttracts) > WeakPull)
				Score += 1.f;
			if (Score <= BestScore)
				continue;
			Best = Along;
			BestScore = Score;
		}
		return Best;
	}

	// ------------------------------------------------------------------ live hooks

	bool Resolve(UItoRailHooksState State)
	{
		if (System::IsValid(State.First) && System::IsValid(State.Second))
			return true;
		State.First = nullptr;
		State.Second = nullptr;
		if (Time::GetRealTimeSeconds() - State.ResolvedAt < ResolveEvery)
			return false;
		State.ResolvedAt = Time::GetRealTimeSeconds();
		AActor First = Cast<AActor>(FindObject(nullptr, ItoMechanisms::PlacedPath(Cave, "BP_SwingPulley3")));
		AActor Second = Cast<AActor>(FindObject(nullptr, ItoMechanisms::PlacedPath(Cave, "BP_SwingPulley_2")));
		if (ItoMagnetCoop::ClassNameOf(First) != HookClass || ItoMagnetCoop::ClassNameOf(Second) != HookClass)
			return false;
		State.FirstRail = ItoMagnetCoop::RailOf(First);
		State.SecondRail = ItoMagnetCoop::RailOf(Second);
		State.FirstPoint = USwingPointComponent::Get(First);
		State.SecondPoint = USwingPointComponent::Get(Second);
		if (State.FirstRail == nullptr || State.SecondRail == nullptr || State.FirstPoint == nullptr || State.SecondPoint == nullptr)
			return false;
		if (!ItoMechanisms::FrameOf(Cave, "Checkpoint_CaveEnd_0", FVector(98393.f, -46916.f, -12051.f), State.Frame))
			return false;
		State.First = First;
		State.Second = Second;
		State.bComplete = false;
		return true;
	}

	USnowGlobeMagnetSplineComponent RailFor(UItoRailHooksState State, int Hook)
	{
		return Hook == 2 ? State.SecondRail : State.FirstRail;
	}

	FVector EndOf(USnowGlobeMagnetSplineComponent Rail, bool bHigh)
	{
		return Rail.SplineComp.GetLocationAtDistanceAlongSpline(bHigh ? Rail.Distance.UpperBound : Rail.Distance.LowerBound, ESplineCoordinateSpace::World);
	}

	// Which end of a rail lies on Cody's side, and which across.
	bool EndIsHigh(USnowGlobeMagnetSplineComponent Rail, bool bAcross)
	{
		const bool bHighIsAcross = EndOf(Rail, true).Distance(Platform()) < EndOf(Rail, false).Distance(Platform());
		return bHighIsAcross == bAcross;
	}

	bool IsAtEnd(USnowGlobeMagnetSplineComponent Rail, bool bAcross)
	{
		const float End = EndIsHigh(Rail, bAcross) ? Rail.Distance.UpperBound : Rail.Distance.LowerBound;
		return FMath::Abs(Rail.Distance.Value - End) < FMath::Abs(Rail.Distance.UpperBound - Rail.Distance.LowerBound) * EndShare;
	}

	bool IsEngaged()
	{
		UItoRailHooksState State = UItoRailHooksState::Get();
		return State != nullptr && State.bEngaged;
	}

	// This module moves the hook, so the single-mechanism co-op leaves it alone.
	bool Runs(AActor Mechanism)
	{
		UItoRailHooksState State = UItoRailHooksState::Get();
		return IsEngaged() && Mechanism != nullptr && (Mechanism == State.First || Mechanism == State.Second);
	}

	bool CarriesRider(AHazePlayerCharacter Player)
	{
		return IsEngaged() && ItoSolo::IsCompanion(Player);
	}

	FString StageName(EItoHookStage Stage)
	{
		if (Stage == EItoHookStage::Start)
			return "before the first hook";
		if (Stage == EItoHookStage::FirstHook)
			return "on the first hook";
		if (Stage == EItoHookStage::SecondHook)
			return "on the second hook";
		if (Stage == EItoHookStage::Landed)
			return "across";
		return "elsewhere";
	}

	FString Describe()
	{
		UItoRailHooksState State = UItoRailHooksState::Get();
		if (State == nullptr)
			return "none";
		const FString Last = "; last move: " + State.LastMove + "; last outcome: " + State.Outcome;
		if (!State.bEngaged || !System::IsValid(State.First) || !System::IsValid(State.Second))
			return "idle" + Last;
		return State.Step + "; Cody " + StageName(State.Stage) + "; hooks at " + int(State.FirstRail.Distance.Value) + " and " + int(State.SecondRail.Distance.Value) + "; next point "
			+ ItoLog::Location(State.Goal) + Last;
	}
}
