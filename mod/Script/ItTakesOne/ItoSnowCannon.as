import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoMechanisms;
import ItTakesOne.ItoCrane;
import ItTakesOne.ItoPerch;
import Cake.LevelSpecific.SnowGlobe.Magnetic.Launching.MagnetBasePad;
import Cake.LevelSpecific.SnowGlobe.Magnetic.Magnets.MagnetGenericComponent;
import Cake.LevelSpecific.SnowGlobe.Magnetic.SnowCannon.SnowCannonActor;
import Cake.LevelSpecific.SnowGlobe.Village.TownBell;

// The pads from where May is toward the bell: how far they carry her and which ledge comes next.
struct FItoPadChain
{
	FVector End;
	int Goal = 1;
	int Links = 0;
};

class UItoSnowCannonState : UObjectTickable
{
	ASnowCannonActor Cannon;
	AMagnetBasePad StartPad;
	ATownBell Bell;
	UMagnetGenericComponent Clapper;
	float ResolvedAt = -100.f;

	bool bEngaged = false;
	bool bComplete = false;
	bool bDismissed = false;
	bool bAssisted = false;
	int Reached = 0;
	FVector Support;

	bool bHasTarget = false;
	FVector Target;
	int Try = 0;
	int Shots = 0;
	int Confirmed = 0;
	int Missed = 0;
	FVector LastImpact;
	float ShotAt = -100.f;

	FString Step = "";
	FVector Goal;
	FString LastMove = "none";
	FString Outcome = "none";
};

namespace UItoSnowCannonState
{
	UItoSnowCannonState Get()
	{
		return Cast<UItoSnowCannonState>(Game::GetSingleton(UItoSnowCannonState::StaticClass()));
	}
};

// The Winter Village ice wall: Cody turns the snow cannon by where he stands around it and fires red pads into the ice, May is drawn
// from pad to pad over four ledges to the bell. Places are offsets from the cannon's root.
namespace ItoSnowCannon
{
	const FString Package = "/Game/Maps/SnowGlobe/Town/SnowGlobe_Town_IceWallPackage_BP";
	const FName IceTag = n"IceMagnetSlideable";
	const int LastLedge = 4;
	const int FootLedge = 3;
	const int WayPoints = 3;
	const int Ahead = 2;
	const float LedgeReach = 1500.f;
	const float LedgeHeight = 600.f;
	const float PadStep = 2000.f;
	const float PadReach = 2600.f;
	const float PadGain = 400.f;
	const float PadGap = 600.f;
	const float LedgeLift = 450.f;
	const float LeapRise = 150.f;
	const float LeapReach = 900.f;
	const float ClimbReach = 3400.f;

	const float OperatorDrop = 500.f;
	const float NearStand = 700.f;
	const float NearestStand = 900.f;
	const float LowPitch = -5.f;
	const float HighPitch = 40.f;
	const float NoPitch = 90.f;

	// ------------------------------------------------------------------ rules

	FVector Ledge(int Index)
	{
		if (Index <= 0)
			return FVector(6598.f, -997.f, -767.f);
		if (Index == 1)
			return FVector(4701.f, -4078.f, 2935.f);
		if (Index == 2)
			return FVector(-4476.f, -7419.f, 4084.f);
		if (Index == FootLedge)
			return FVector(-10237.f, -1213.f, 3128.f);
		return FVector(-7891.f, 7589.f, 3342.f);
	}

	// Where the last pad of a leg hangs.
	FVector Over(int Index)
	{
		return Ledge(Index) + FVector(0.f, 0.f, LedgeLift);
	}

	// The jump off a pad carries far but hardly up.
	bool LeapsTo(FVector From, FVector Goal)
	{
		return From.Distance(Goal) < LeapReach && Goal.Z - From.Z < LeapRise;
	}

	FVector WayPoint(int Index)
	{
		if (Index <= 0)
			return FVector(-10385.f, 1650.f, 2882.f);
		if (Index == 1)
			return FVector(-9165.f, 5539.f, 2973.f);
		return Ledge(LastLedge);
	}

	int LedgeAt(FVector Offset)
	{
		int Best = -1;
		float Nearest = LedgeReach;
		for (int Index = 0; Index <= LastLedge; ++Index)
		{
			const FVector Gap = Ledge(Index) - Offset;
			if (FMath::Abs(Gap.Z) > LedgeHeight || Gap.Size2D() > Nearest)
				continue;
			Nearest = Gap.Size2D();
			Best = Index;
		}
		return Best;
	}

	// Along the curved wall around the cannon, not straight through the air in front of it. The last pad of a leg hangs over its ledge.
	FVector Advance(FVector From, FVector Goal, float Step)
	{
		const float Start = ItoCrane::BearingOf(From);
		const float Turn = FMath::FindDeltaAngleDegrees(Start, ItoCrane::BearingOf(Goal));
		const float Around = FMath::DegreesToRadians(FMath::Abs(Turn)) * (From.Size2D() + Goal.Size2D()) * 0.5f;
		const float Way = FVector(Around, Goal.Size2D() - From.Size2D(), Goal.Z - From.Z).Size();
		if (Way <= Step)
			return Goal + FVector(0.f, 0.f, LedgeLift);
		const float Share = Step / Way;
		return ItoCrane::Polar(Start + Turn * Share, FMath::Lerp(From.Size2D(), Goal.Size2D(), Share), FMath::Lerp(From.Z, Goal.Z, Share));
	}

	// The pad that brings her farthest toward the goal within Reach; -1 when none does.
	int BestPad(const TArray<FVector>& Pads, FVector From, FVector Goal, float Reach)
	{
		int Best = -1;
		float Left = From.Distance(Goal) - PadGain;
		for (int Index = 0; Index < Pads.Num(); ++Index)
		{
			if (Pads[Index].Distance(From) > Reach || Pads[Index].Distance(Goal) >= Left)
				continue;
			Left = Pads[Index].Distance(Goal);
			Best = Index;
		}
		return Best;
	}

	FItoPadChain ChainFrom(const TArray<FVector>& Pads, FVector From, int Reached)
	{
		FItoPadChain Chain;
		Chain.End = From;
		Chain.Goal = Reached + 1;
		for (int Round = 0; Round < 8; ++Round)
		{
			if (Chain.Goal > FootLedge)
				return Chain;
			const FVector Goal = Ledge(Chain.Goal);
			if (LeapsTo(Chain.End, Goal))
			{
				Chain.End = Goal;
				Chain.Goal += 1;
				continue;
			}
			const int Next = BestPad(Pads, Chain.End, Over(Chain.Goal), PadReach);
			if (Next < 0)
				return Chain;
			Chain.End = Pads[Next];
			Chain.Links += 1;
		}
		return Chain;
	}

	// The last leg is walked, so it needs no pads.
	bool NeedsPad(int Goal, int Links)
	{
		return Goal <= FootLedge && Links < Ahead;
	}

	// The flat one of the two ballistic angles, in degrees.
	float PitchTo(float Flat, float Up, float Speed, float Gravity)
	{
		if (Flat < 1.f)
			return NoPitch;
		const float Square = Speed * Speed;
		const float Inside = Square * Square - Gravity * (Gravity * Flat * Flat + 2.f * Up * Square);
		if (Inside < 0.f)
			return NoPitch;
		return FMath::RadiansToDegrees(FMath::Atan2(Square - FMath::Sqrt(Inside), Gravity * Flat));
	}

	bool CanPitch(float Pitch)
	{
		return Pitch > LowPitch && Pitch <= HighPitch;
	}

	// The farther its operator stands, the higher the cannon points: the original aim read backwards, for a flat distance.
	float StandFor(float Pitch, float FarStand, float Height)
	{
		const float Share = FMath::Clamp((Pitch - LowPitch) / (HighPitch - LowPitch), 0.f, 1.f);
		const float Distance = FMath::Max(NearStand + Share * (FarStand - NearStand), NearestStand);
		return FMath::Sqrt(FMath::Max(Distance * Distance - Height * Height, 1.f));
	}

	bool CanTurnTo(float Bearing, float RootYaw, float LowYaw, float HighYaw)
	{
		const float Yaw = FMath::FindDeltaAngleDegrees(RootYaw, Bearing);
		const float Turned = Yaw > HighYaw ? Yaw - 360.f : (Yaw < LowYaw ? Yaw + 360.f : Yaw);
		return Turned > LowYaw && Turned < HighYaw;
	}

	// After a miss or a spot that is no ice, the same step is tried higher, lower and shorter.
	FVector Candidate(FVector From, FVector Goal, int Try)
	{
		const int Kind = Try % 9;
		const float Step = Kind < 5 ? PadStep : PadStep * 0.6f;
		const int Lift = Kind < 5 ? Kind : Kind - 4;
		float Height = 0.f;
		if (Lift == 1)
			Height = 400.f;
		else if (Lift == 2)
			Height = -400.f;
		else if (Lift == 3)
			Height = 800.f;
		else if (Lift == 4)
			Height = -800.f;
		return Advance(From, Goal, Step) + FVector(0.f, 0.f, Height);
	}

	bool IsFree(const TArray<FVector>& Pads, FVector Spot)
	{
		for (FVector Pad : Pads)
		{
			if (Pad.Distance(Spot) < PadGap)
				return false;
		}
		return true;
	}

	// ------------------------------------------------------------------ live puzzle

	bool Resolve(UItoSnowCannonState State)
	{
		if (System::IsValid(State.Cannon) && System::IsValid(State.Bell) && State.Clapper != nullptr)
			return true;
		if (Time::GetRealTimeSeconds() - State.ResolvedAt < 3.f)
			return false;
		State.ResolvedAt = Time::GetRealTimeSeconds();
		State.Cannon = Cast<ASnowCannonActor>(FindObject(nullptr, ItoMechanisms::PlacedPath(Package, "BP_SnowCannon9")));
		State.StartPad = Cast<AMagnetBasePad>(FindObject(nullptr, ItoMechanisms::PlacedPath(Package, "BP_PerchAndBoostPlatform5")));
		State.Bell = Cast<ATownBell>(FindObject(nullptr, ItoMechanisms::PlacedPath(ItoCrane::Town, "TownBell_IceWall")));
		if (!System::IsValid(State.Cannon) || !System::IsValid(State.Bell))
			return false;
		State.Clapper = UMagnetGenericComponent::Get(State.Bell);
		return State.Clapper != nullptr;
	}

	bool IsEngaged()
	{
		UItoSnowCannonState State = UItoSnowCannonState::Get();
		return State != nullptr && State.bEngaged && System::IsValid(State.Cannon);
	}

	// The climb brings a companion May back to its last ledge itself; no other rule judges her height or her falls.
	bool CarriesClimber(AHazePlayerCharacter Player)
	{
		return IsEngaged() && Player.IsMay() && ItoSolo::IsCompanion(Player);
	}

	void ActivePads(UItoSnowCannonState State, TArray<AMagnetBasePad>& OutPads, TArray<FVector>& OutOffsets)
	{
		for (AMagnetBasePad Pad : State.Cannon.ContainedBasePads)
		{
			if (!System::IsValid(Pad) || !Pad.MagneticCompMay.bPadIsActive)
				continue;
			OutPads.Add(Pad);
			OutOffsets.Add(Pad.ActorLocation - State.Cannon.ActorLocation);
		}
	}

	// Where the original shot toward Spot ends, and whether a pad sticks there.
	bool StrikesIce(UItoSnowCannonState State, FVector Spot, FVector& OutImpact)
	{
		const FVector From = State.Cannon.ActorLocation;
		const FVector Way = Spot - From;
		const float Pitch = PitchTo(Way.Size2D(), Way.Z, State.Cannon.ProjectileSpeed, State.Cannon.ProjectileGravity);
		if (!CanPitch(Pitch) || !CanTurnTo(ItoCrane::BearingOf(Way), State.Cannon.ActorRotation.Yaw, State.Cannon.YawConstraints.Min, State.Cannon.YawConstraints.Max))
			return false;
		const FVector Flat = FVector(Way.X, Way.Y, 0.f).GetSafeNormal();
		const float Angle = FMath::DegreesToRadians(Pitch);
		const FVector Launch = (Flat * FMath::Cos(Angle) + FVector::UpVector * FMath::Sin(Angle)) * State.Cannon.ProjectileSpeed;
		TArray<AActor> Ignore;
		Ignore.Add(State.Cannon);
		Ignore.Add(Game::GetMay());
		Ignore.Add(Game::GetCody());
		FVector Before = From;
		for (int Index = 1; Index <= 24; ++Index)
		{
			const float At = Index * 0.08f;
			const FVector Next = From + Launch * At - FVector::UpVector * (State.Cannon.ProjectileGravity * At * At * 0.5f);
			FHitResult Hit;
			if (System::LineTraceSingle(Before, Next, ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Hit, true) && Hit.bBlockingHit)
			{
				OutImpact = Hit.ImpactPoint;
				return Hit.Component != nullptr && Hit.Component.HasTag(IceTag);
			}
			Before = Next;
		}
		return false;
	}

	FString LedgeName(int Index)
	{
		if (Index <= 0)
			return "the foot of the ice wall";
		if (Index >= LastLedge)
			return "the bell's ledge";
		return "ledge " + Index;
	}

	FString Describe()
	{
		UItoSnowCannonState State = UItoSnowCannonState::Get();
		if (State == nullptr)
			return "none";
		const FString Last = "; shots " + State.Shots + ", pads confirmed " + State.Confirmed + ", missed " + State.Missed + "; last move: " + State.LastMove
			+ "; last outcome: " + State.Outcome;
		if (!IsEngaged())
			return "idle" + Last;
		TArray<AMagnetBasePad> Pads;
		TArray<FVector> Offsets;
		ActivePads(State, Pads, Offsets);
		const FItoPadChain Chain = ChainFrom(Offsets, State.Support, State.Reached);
		const FVector ToGoal = Ledge(State.Reached + 1) - State.Support;
		FString Line = (State.Step.IsEmpty() ? "active" : State.Step) + "; " + ItoLog::Describe(State.Cannon) + ", operator Cody, climber May";
		Line += "; reached " + LedgeName(State.Reached) + ", next " + LedgeName(State.Reached + 1) + " " + int(ToGoal.Size2D()) + " uu away and " + int(ToGoal.Z) + " uu up";
		Line += "; pads on the wall " + Pads.Num() + ", ahead of May " + Chain.Links + " to " + LedgeName(Chain.Goal);
		Line += "; target " + (State.bHasTarget ? ItoLog::Location(State.Target) + ", try " + (State.Try + 1) : "none") + "; last impact " + ItoLog::Location(State.LastImpact);
		Line += "; cannon held " + ItoLog::YesNo(State.Cannon.bActivated) + ", cocked " + ItoLog::YesNo(State.Cannon.bThumperCocked) + ", on ice "
			+ ItoLog::YesNo(State.Cannon.bValidAimTarget) + ", cooling down " + ItoLog::YesNo(State.Cannon.bInCooldown);
		return Line + "; " + ItoPerch::Describe() + "; chimed " + ItoLog::YesNo(State.Bell.bHasChimed) + Last;
	}
}
