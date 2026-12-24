import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import Vino.Movement.Swinging.SwingPoint;
import Vino.Movement.Capabilities.Swimming.SnowGlobeSwimmingComponent;
import Vino.Movement.Capabilities.Swimming.Vortex.SwimmingVortex;
import Vino.Movement.Capabilities.Swimming.Vortex.SwimmingVortexSettings;

enum EItoVortexNode
{
	Ground,
	Pillar,
	Swing
}

struct FItoVortexNode
{
	EItoVortexNode Kind = EItoVortexNode::Ground;
	ASwimmingVortex Pillar;
	USwingPointComponent Point;
	FVector Arrived;
	FVector Left;
}

class UItoVortexState : UObjectTickable
{
	TArray<FItoVortexNode> Trail;
	TArray<ASwimmingVortex> Pillars;
	float ListedAt = -100.f;

	bool bCrossing = false;
	int At = -1;
	int Tries = 0;
	float LegAt = -100.f;
	float DashAt = -100.f;
	int Dashes = 0;

	FString Step = "";
	FVector Goal;
	FString LastMove = "none";
	FString Outcome = "none";
};

namespace UItoVortexState
{
	UItoVortexState Get()
	{
		return Cast<UItoVortexState>(Game::GetSingleton(UItoVortexState::StaticClass()));
	}
};

// The lake's vortex pillars. The human's way over them is kept as a trail of grounds, pillars and grapple points; the companion
// takes the same trail with the original pillar movement and dash, aimed by the dash's own flight.
namespace ItoVortex
{
	const int TrailLength = 24;
	const float ListEvery = 5.f;
	const float SamePillar = 600.f;
	const float FlightStep = 0.02f;
	const int FlightSteps = 200;
	const float LongestFlight = 7800.f;
	const float EdgeMargin = 250.f;
	const float LandingOver = 120.f;
	const float AimedWithin = 2.5f;
	const float HeightWithin = 160.f;
	const float TurnFull = 30.f;
	const float RiseFull = 300.f;
	const float NodeReach = 1600.f;
	const float NodeHeight = 500.f;

	// ------------------------------------------------------------------ rules

	// How far below its start the dash has fallen once it has covered Distance; negative while it is still above it.
	float DropOver(float Distance)
	{
		FSwimmingVortexSettings Settings;
		const FVector Way = Settings.DashDirection.GetSafeNormal();
		float Along = -Way.X * Settings.DashAnticipationDistanceFromCenter;
		float Height = -Way.Z * Settings.DashAnticipationDistanceFromCenter;
		float Speed = Way.X * Settings.DashImpulse;
		float Rise = Way.Z * Settings.DashImpulse;
		for (int Index = 0; Index < FlightSteps; ++Index)
		{
			if (Along >= Distance)
				break;
			Speed -= Speed * Settings.DashDragStrength * FlightStep;
			Rise -= Rise * Settings.DashDragStrength * FlightStep;
			Rise -= Settings.DashGravityStrength * FMath::Min(Index * FlightStep / Settings.DashGravityLerpTimer, 1.f) * FlightStep;
			Along += Speed * FlightStep;
			Height += Rise * FlightStep;
		}
		return -Height;
	}

	// The height to dash from: high enough to come down at Target, inside the pillar and over the water at its foot.
	float DashHeight(float TargetZ, float Distance, float Lowest, float Highest)
	{
		return FMath::Clamp(TargetZ + DropOver(Distance), Lowest, FMath::Max(Lowest, Highest));
	}

	float TurnTo(float Error)
	{
		return FMath::Clamp(Error / TurnFull, -1.f, 1.f);
	}

	float RiseTo(float Offset)
	{
		if (FMath::Abs(Offset) < HeightWithin * 0.4f)
			return 0.f;
		return FMath::Clamp(Offset / RiseFull, -1.f, 1.f);
	}

	bool IsAimed(float Error, float Offset)
	{
		return FMath::Abs(Error) < AimedWithin && FMath::Abs(Offset) < HeightWithin;
	}

	// The same ground again: close to where the trail reached it or left it.
	bool IsAtGround(FItoVortexNode Node, FVector Location)
	{
		const FVector A = Location - Node.Arrived;
		const FVector B = Location - Node.Left;
		return (A.Size2D() < NodeReach && FMath::Abs(A.Z) < NodeHeight) || (B.Size2D() < NodeReach && FMath::Abs(B.Z) < NodeHeight);
	}

	// The last time the trail passed the pillar.
	int IndexOfPillar(const TArray<FItoVortexNode>& Trail, ASwimmingVortex Pillar)
	{
		for (int Index = Trail.Num() - 1; Index >= 0; --Index)
		{
			if (Trail[Index].Kind == EItoVortexNode::Pillar && Trail[Index].Pillar == Pillar)
				return Index;
		}
		return -1;
	}

	int IndexOfPoint(const TArray<FItoVortexNode>& Trail, USwingPointComponent Point)
	{
		for (int Index = Trail.Num() - 1; Index >= 0; --Index)
		{
			if (Trail[Index].Kind == EItoVortexNode::Swing && Trail[Index].Point == Point)
				return Index;
		}
		return -1;
	}

	int IndexOfGround(const TArray<FItoVortexNode>& Trail, FVector Location)
	{
		for (int Index = Trail.Num() - 1; Index >= 0; --Index)
		{
			if (Trail[Index].Kind == EItoVortexNode::Ground && IsAtGround(Trail[Index], Location))
				return Index;
		}
		return -1;
	}

	bool HasPillar(const TArray<FItoVortexNode>& Trail, int From)
	{
		for (int Index = 0; Index < Trail.Num(); ++Index)
		{
			if (Index >= From && Trail[Index].Kind == EItoVortexNode::Pillar)
				return true;
		}
		return false;
	}

	// ------------------------------------------------------------------ live pillars

	const TArray<ASwimmingVortex>& Pillars(UItoVortexState State)
	{
		if (Time::GetRealTimeSeconds() - State.ListedAt < ListEvery)
			return State.Pillars;
		State.ListedAt = Time::GetRealTimeSeconds();
		State.Pillars.Empty();
		TArray<AActor> Actors;
		Gameplay::GetAllActorsOfClass(ASwimmingVortex::StaticClass(), Actors);
		for (AActor Actor : Actors)
			State.Pillars.Add(Cast<ASwimmingVortex>(Actor));
		return State.Pillars;
	}

	// The pillar that carries the character now.
	ASwimmingVortex PillarOf(UItoVortexState State, AHazePlayerCharacter Player)
	{
		USnowGlobeSwimmingComponent Swim = USnowGlobeSwimmingComponent::Get(Player);
		if (Swim == nullptr || !Swim.bVortexActive)
			return nullptr;
		for (ASwimmingVortex Pillar : Pillars(State))
		{
			if (!System::IsValid(Pillar))
				continue;
			const FVector Gap = Pillar.ActorLocation - Player.ActorLocation;
			if (Gap.Size2D() < SamePillar)
				return Pillar;
		}
		return nullptr;
	}

	float LowestIn(ASwimmingVortex Pillar)
	{
		return Pillar.CapsuleComp.WorldLocation.Z - Pillar.CapsuleComp.GetScaledCapsuleHalfHeight() + EdgeMargin;
	}

	float HighestIn(ASwimmingVortex Pillar)
	{
		return Pillar.CapsuleComp.WorldLocation.Z + Pillar.CapsuleComp.GetScaledCapsuleHalfHeight() - EdgeMargin;
	}

	// Where the trail goes on from a grapple point: the pillar or the ground the human reached from it.
	bool AfterSwing(USwingPointComponent Point, FVector& OutGoal)
	{
		UItoVortexState State = UItoVortexState::Get();
		if (State == nullptr)
			return false;
		const int Index = IndexOfPoint(State.Trail, Point);
		if (Index < 0 || Index + 1 >= State.Trail.Num())
			return false;
		FItoVortexNode Next = State.Trail[Index + 1];
		if (Next.Kind == EItoVortexNode::Pillar && System::IsValid(Next.Pillar))
			OutGoal = Next.Pillar.ActorLocation;
		else if (Next.Kind == EItoVortexNode::Swing && System::IsValid(Next.Point))
			OutGoal = Next.Point.WorldLocation;
		else
			OutGoal = Next.Arrived;
		return true;
	}

	bool IsRunning()
	{
		UItoVortexState State = UItoVortexState::Get();
		return State != nullptr && State.bCrossing;
	}

	bool CarriesRider(AHazePlayerCharacter Player)
	{
		return IsRunning() && ItoSolo::IsCompanion(Player);
	}

	FString Describe()
	{
		UItoVortexState State = UItoVortexState::Get();
		if (State == nullptr)
			return "none";
		const FString Last = "; last move: " + State.LastMove + "; last outcome: " + State.Outcome;
		if (!State.bCrossing)
			return "idle, trail of " + State.Trail.Num() + Last;
		return State.Step + "; at " + State.At + " of " + State.Trail.Num() + ", tries " + State.Tries + "; next point " + ItoLog::Location(State.Goal) + Last;
	}
}
