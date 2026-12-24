import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;

class UItoWallClimbState : UObjectTickable
{
	UObject Volume;
	bool bHumanClimbs = false;
	FVector Foot;
	bool bHasFoot = false;
	FVector Ledge;
	bool bHasLedge = false;

	bool bClimbing = false;
	bool bHasWalls = false;
	FVector NearWall;
	FVector FarWall;
	FVector NearOut;
	int Jumps = 0;
	int Falls = 0;
	float Best = 0.f;
	float BestAt = -100.f;

	FString Step = "";
	FVector Goal;
	FString Outcome = "none";
};

namespace UItoWallClimbState
{
	UItoWallClimbState Get()
	{
		return Cast<UItoWallClimbState>(Game::GetSingleton(UItoWallClimbState::StaticClass()));
	}
};

// The wall jump shafts marked by the game's own AWallJumpVolume. The human's climb gives the foot and the ledge, the geometry around
// the foot gives the two facing walls, and the companion climbs between them with the original slide and wall jump.
namespace ItoWallClimb
{
	const float ShortestClimb = 500.f;
	const float WallJumpGain = 350.f;
	const float LipMargin = 60.f;
	const float Facing = 0.35f;
	const float Opposed = -0.85f;
	const float WideShaft = 900.f;
	const float StartReach = 3000.f;
	const float StartHeight = 600.f;
	const float LedgeHeight = 200.f;

	// ------------------------------------------------------------------ rules

	bool IsClimb(FVector From, FVector To)
	{
		return To.Z - From.Z > ShortestClimb;
	}

	// The companion is at the bottom of a climb the human is ahead on.
	bool StartsClimb(FVector Companion, FVector Foot, float HumanHeight)
	{
		const FVector Gap = Companion - Foot;
		return Gap.Size2D() < StartReach && FMath::Abs(Gap.Z) < StartHeight && HumanHeight - Companion.Z > ShortestClimb * 0.5f;
	}

	bool IsWallPair(FVector Out, FVector OtherOut, float Gap)
	{
		return Gap < WideShaft && Out.DotProduct(OtherOut) < Opposed;
	}

	// The last jump: from a wall that faces the ledge, high enough for the jump to clear its lip.
	bool ReachesLedge(FVector At, FVector WallOut, FVector Ledge)
	{
		const FVector Way = FVector(Ledge.X - At.X, Ledge.Y - At.Y, 0.f);
		const FVector Toward = Way.GetSafeNormal();
		return WallOut.DotProduct(Toward) > Facing && At.Z + WallJumpGain > Ledge.Z + LipMargin;
	}

	bool IsUp(FVector At, FVector Ledge)
	{
		return At.Z > Ledge.Z - LedgeHeight;
	}

	// ------------------------------------------------------------------ live climb

	bool CarriesClimber(AHazePlayerCharacter Player)
	{
		UItoWallClimbState State = UItoWallClimbState::Get();
		return State != nullptr && State.bClimbing && ItoSolo::IsCompanion(Player);
	}

	FString Describe()
	{
		UItoWallClimbState State = UItoWallClimbState::Get();
		if (State == nullptr)
			return "none";
		const FString Last = "last outcome: " + State.Outcome;
		if (!State.bClimbing)
			return (State.bHumanClimbs ? "the human climbs; " : "idle; ") + Last;
		return State.Step + "; from " + ItoLog::Location(State.Foot) + (State.bHasLedge ? " to " + ItoLog::Location(State.Ledge) : ", ledge not known yet") + "; wall jumps " + State.Jumps
			+ ", falls " + State.Falls + ", best height " + int(State.Best) + "; next point " + ItoLog::Location(State.Goal) + "; " + Last;
	}
}
