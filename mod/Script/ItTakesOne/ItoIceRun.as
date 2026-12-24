import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoMechanisms;
import Peanuts.Fades.FadeManagerComponent;

struct FItoRunPoint
{
	FVector Location;
	FVector Velocity;
	float Along = 0.f;
	bool bGround = true;
}

class UItoIceRunState : UObjectTickable
{
	AActor Volume;
	AActor Landing;
	AActor CaveSlope;
	float ResolvedAt = -100.f;

	TArray<FItoRunPoint> MayTrail;
	TArray<FItoRunPoint> CodyTrail;
	float MayEnteredAt = -100.f;
	float CodyEnteredAt = -100.f;
	bool bMayIn = false;
	bool bCodyIn = false;

	bool bEngaged = false;
	bool bFinishing = false;
	int Cursor = 0;
	float Behind = 0.f;
	int Recoveries = 0;
	int Entries = 0;

	FString Step = "";
	FString Outcome = "none";
};

namespace UItoIceRunState
{
	UItoIceRunState Get()
	{
		return Cast<UItoIceRunState>(Game::GetSingleton(UItoIceRunState::StaticClass()));
	}
};

// The mountain's long ice slopes: the companion skates the human's own line. The last one ends in a hole each character has to
// jump into: the level keeps the first one in black until the other has come through the same volume.
namespace ItoIceRun
{
	const FString Slope = "/Game/Maps/SnowGlobe/Mountain/SnowGlobe_Mountain_Collapse_BP";
	const FString Cave = "/Game/Maps/SnowGlobe/Mountain/SnowGlobe_Mountain_Cave_BP";
	const FString VolumeName = "ForceJumpToEndingVolume";
	const FString LandingName = "TargetPoint_1";
	const float ResolveEvery = 3.f;
	const float PointEvery = 150.f;
	const float Skipped = 2500.f;
	const int TrailMost = 1800;
	const int AdvanceMost = 14;
	const float PassWithin = 220.f;
	const float PassBeside = 1500.f;
	const float Close = 350.f;
	const float Near = 700.f;
	const float Far = 12000.f;
	const float CatchUp = 1.7f;
	const float Slowest = 1800.f;
	const float Fastest = 10000.f;
	const float Grip = 9000.f;
	const float AheadBy = 1200.f;
	const float LandedWithin = 900.f;
	const float EnterTime = 6.f;
	const float VolumeHalf = 100.f;

	// ------------------------------------------------------------------ rules

	// False while the skater is still at the last point. A death or a teleport starts the line again.
	bool Record(TArray<FItoRunPoint>& Trail, FVector At, FVector Velocity, bool bGround)
	{
		float Along = 0.f;
		if (Trail.Num() > 0)
		{
			const FItoRunPoint Last = Trail[Trail.Num() - 1];
			const float Moved = Last.Location.Distance(At);
			if (Moved < 1.f || (Moved < PointEvery && Last.bGround == bGround))
				return false;
			if (Moved > Skipped)
				Trail.Empty();
			else
				Along = Last.Along + Moved;
		}
		FItoRunPoint Point;
		Point.Location = At;
		Point.Velocity = Velocity;
		Point.Along = Along;
		Point.bGround = bGround;
		Trail.Add(Point);
		if (Trail.Num() > TrailMost)
			Trail.RemoveAt(0);
		return true;
	}

	int Nearest(TArray<FItoRunPoint>& Trail, FVector At)
	{
		int Best = 0;
		float Least = BIG_NUMBER;
		for (int Index = 0; Index < Trail.Num(); ++Index)
		{
			const float Away = Trail[Index].Location.Distance(At);
			if (Away >= Least)
				continue;
			Least = Away;
			Best = Index;
		}
		return Best;
	}

	// Only forward and only over points the companion reached or passed beside, so a line that crosses itself keeps its order.
	int Advance(TArray<FItoRunPoint>& Trail, int Cursor, FVector At)
	{
		int Reached = Cursor;
		for (int Index = Cursor + 1; Index < FMath::Min(Trail.Num(), Cursor + AdvanceMost); ++Index)
		{
			const FVector Next = Trail[Index].Location;
			const float Away = Next.Distance(At);
			const FVector Past = At - Next;
			const bool bPassed = Away < PassBeside && Past.DotProduct(Next - Trail[Index - 1].Location) > 0.f;
			if (Away > PassWithin && !bPassed)
				break;
			Reached = Index;
		}
		return Reached;
	}

	int PointAhead(TArray<FItoRunPoint>& Trail, int Cursor, float Ahead)
	{
		for (int Index = Cursor; Index < Trail.Num(); ++Index)
		{
			if (Trail[Index].Along - Trail[Cursor].Along >= Ahead || (Index > Cursor && Trail[Index].bGround != Trail[Cursor].bGround))
				return Index;
		}
		return Trail.Num() - 1;
	}

	float LeftFrom(TArray<FItoRunPoint>& Trail, int Index)
	{
		return Trail[Trail.Num() - 1].Along - Trail[Index].Along;
	}

	// The latest floor of the line at least Left before its end and after the point already reached. -1: none.
	int FloorBefore(TArray<FItoRunPoint>& Trail, int After, float Left)
	{
		for (int Index = Trail.Num() - 1; Index > After; --Index)
		{
			if (Trail[Index].bGround && LeftFrom(Trail, Index) >= Left)
				return Index;
		}
		return -1;
	}

	// The same on the floor or in a flight, where the line has no floor left.
	int PointBefore(TArray<FItoRunPoint>& Trail, int After, float Left)
	{
		for (int Index = Trail.Num() - 1; Index > After; --Index)
		{
			if (LeftFrom(Trail, Index) >= Left)
				return Index;
		}
		return -1;
	}

	// Where a late companion joins the end of the line: its last floor, or a point of the last flight when that floor is far back.
	int LastStretch(TArray<FItoRunPoint>& Trail, float Left, float Most)
	{
		const int Floor = FloorBefore(Trail, -1, Left);
		if (Floor >= 0 && LeftFrom(Trail, Floor) <= Most)
			return Floor;
		return PointBefore(Trail, -1, Left);
	}

	float SpeedFor(float Recorded, float Behind)
	{
		if (Behind < Near)
			return Recorded * FMath::Clamp((Behind - Close) / (Near - Close), 0.f, 1.f);
		const float Share = FMath::Clamp((Behind - Near) / (Far - Near), 0.f, 1.f);
		return FMath::Clamp(Recorded * (1.f + (CatchUp - 1.f) * Share), Slowest, Fastest);
	}

	// On the ice the skates turn as fast as their grip allows; a flight follows the human's own arc.
	FVector SteerToLine(FVector Velocity, FVector At, FVector Goal, float Speed, bool bGround, float DeltaTime)
	{
		const FVector Offset = Goal - At;
		const FVector Wanted = Offset.GetSafeNormal() * Speed;
		const FVector Change = Wanted - Velocity;
		if (!bGround || Change.Size() <= Grip * DeltaTime)
			return Wanted;
		return Velocity + Change.GetSafeNormal() * Grip * DeltaTime;
	}

	// The line ends behind the companion: the human has not come by yet.
	bool IsAhead(TArray<FItoRunPoint>& Trail, FVector At, FVector Human, FVector Velocity)
	{
		const FVector Offset = At - Human;
		const int Last = Trail.Num() - 1;
		return Nearest(Trail, At) == Last && At.Distance(Trail[Last].Location) > AheadBy && Offset.DotProduct(Velocity) > 0.f;
	}

	// Inside a trigger volume, from the place in the volume's own unscaled frame.
	bool IsWithin(FVector Local)
	{
		return FMath::Abs(Local.X) <= VolumeHalf && FMath::Abs(Local.Y) <= VolumeHalf && FMath::Abs(Local.Z) <= VolumeHalf;
	}

	// ------------------------------------------------------------------ live slope

	bool Resolve(UItoIceRunState State)
	{
		if (System::IsValid(State.Volume) && System::IsValid(State.Landing))
			return true;
		if (Time::GetRealTimeSeconds() - State.ResolvedAt >= ResolveEvery)
		{
			State.ResolvedAt = Time::GetRealTimeSeconds();
			State.Volume = Cast<AActor>(FindObject(nullptr, ItoMechanisms::PlacedPath(Slope, VolumeName)));
			State.Landing = Cast<AActor>(FindObject(nullptr, ItoMechanisms::PlacedPath(Slope, LandingName)));
			State.CaveSlope = Cast<AActor>(FindObject(nullptr, ItoMechanisms::PlacedPath(Cave, "PP_Checkpoint_2_CaveSkating")));
		}
		return (System::IsValid(State.Volume) && System::IsValid(State.Landing)) || System::IsValid(State.CaveSlope);
	}

	AActor Anchor(UItoIceRunState State)
	{
		return System::IsValid(State.Volume) ? State.Volume : State.CaveSlope;
	}

	bool InVolume(UItoIceRunState State, AHazePlayerCharacter Character)
	{
		if (!System::IsValid(State.Volume))
			return false;
		const FTransform Frame = State.Volume.ActorTransform;
		return IsWithin(Frame.InverseTransformPosition(Character.ActorCenterLocation));
	}

	float FadeOf(AHazePlayerCharacter Character)
	{
		UFadeManagerComponent Fade = UFadeManagerComponent::Get(Character);
		return Fade == nullptr ? 0.f : Fade.CurrentFadeAlpha;
	}

	bool AtLanding(UItoIceRunState State, AHazePlayerCharacter Character)
	{
		return System::IsValid(State.Landing) && Character.ActorLocation.Distance(State.Landing.ActorLocation) < LandedWithin;
	}

	// Jumped through the original volume and down at the bottom, where the level blacks it out and holds it.
	bool HasArrived(UItoIceRunState State, AHazePlayerCharacter Character)
	{
		const bool bCameIn = Character.IsMay() ? State.bMayIn : State.bCodyIn;
		return AtLanding(State, Character) && (bCameIn || FadeOf(Character) > 0.9f);
	}

	bool IsJumpingIn(UItoIceRunState State, AHazePlayerCharacter Character)
	{
		return Time::GetGameTimeSeconds() - (Character.IsMay() ? State.MayEnteredAt : State.CodyEnteredAt) < EnterTime;
	}

	void WatchEntry(UItoIceRunState State, AHazePlayerCharacter Character)
	{
		const bool bMay = Character.IsMay();
		const float Now = Time::GetGameTimeSeconds();
		if (InVolume(State, Character))
		{
			const bool bKnown = bMay ? State.bMayIn : State.bCodyIn;
			if (bMay)
			{
				State.bMayIn = true;
				State.MayEnteredAt = Now;
			}
			else
			{
				State.bCodyIn = true;
				State.CodyEnteredAt = Now;
			}
			if (!bKnown)
				ItoLog::Info("IceRun", ItoLog::PlayerName(Character) + " entered " + VolumeName);
			return;
		}
		if (IsJumpingIn(State, Character) || AtLanding(State, Character))
			return;
		if (bMay)
			State.bMayIn = false;
		else
			State.bCodyIn = false;
	}

	bool IsEngaged()
	{
		UItoIceRunState State = UItoIceRunState::Get();
		return State != nullptr && State.bEngaged;
	}

	bool CarriesRider(AHazePlayerCharacter Player)
	{
		return IsEngaged() && ItoSolo::IsCompanion(Player);
	}

	FString DescribeArrival(UItoIceRunState State, AHazePlayerCharacter Character)
	{
		const FString Place = HasArrived(State, Character) ? "arrived" : (IsJumpingIn(State, Character) ? "jumping in" : "not yet");
		return ItoLog::PlayerName(Character) + " " + Place + ", fade " + int(FadeOf(Character) * 100.f) + "%";
	}

	FString Describe()
	{
		UItoIceRunState State = UItoIceRunState::Get();
		if (State == nullptr)
			return "none";
		FString Text = (State.bEngaged ? State.Step : "idle") + "; companion " + int(State.Behind) + " uu behind on the line; recoveries " + State.Recoveries + "; entries "
			+ State.Entries + "; last outcome: " + State.Outcome;
		if (System::IsValid(State.Volume))
			Text += "; arrival at " + VolumeName + " " + ItoLog::Location(State.Volume.ActorLocation) + ": " + DescribeArrival(State, Game::GetMay()) + ", "
				+ DescribeArrival(State, Game::GetCody()) + "; completes when both came through it";
		return Text;
	}
}
