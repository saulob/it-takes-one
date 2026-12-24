
struct FItoTrailStep
{
	FVector Local;
	USceneComponent Floor;
	FVector Up;
	bool bLeap = false;
	float Gap = 0.f;
	float Rise = 0.f;
};

class UItoMountTrailState : UObjectTickable
{
	TArray<FItoTrailStep> Steps;
	TArray<FItoTrailStep> Route;
	AActor RouteOwner;
	AActor Leader;
	FVector LeaderAt;
	FVector GroundAt;
	USceneComponent GroundFloor;
	FVector GroundUp;
	bool bGround = false;
	bool bAir = false;
	bool bAhead = false;
	FVector Safe;
	USceneComponent SafeFloor;
	float SafeHeight = 0.f;
	FVector SafeUp;
	bool bSafe = false;
	int Falls = 0;
	float Nearest = -1.f;
	float NearestAt = -100.f;
	float LeapAt = -100.f;
	float FellAt = -100.f;
	float WetAt = -1.f;
	float WaitedAt = -1.f;
	float TickedAt = -100.f;
	float RouteAt = -100.f;
	USceneComponent Under;
	bool bLeapt = false;
	USceneComponent GoalFloor;
	FVector GoalAt;
	float GoalSeen = -100.f;
	FString Step = "";
};

namespace UItoMountTrailState
{
	UItoMountTrailState Get()
	{
		return Cast<UItoMountTrailState>(Game::GetSingleton(UItoMountTrailState::StaticClass()));
	}
};

// The way of the human's frog or spider, kept as places on the platforms it stood on: the companion's mount walks and jumps them itself.
namespace ItoMountTrail
{
	const float StepGap = 220.f;
	const float LeapGap = 260.f;
	const float Teleported = 1500.f;
	const float Rejoin = 700.f;
	const float LostTrail = 9000.f;
	const float Beside = 420.f;
	const float WalkArrive = 190.f;
	const float LeapArrive = 450.f;
	const float LeapMargin = 250.f;
	const float LeapEvery = 0.8f;
	const float BrakeTime = 0.3f;
	const float AirRange = 350.f;
	const float StallTime = 8.f;
	const float FallEvery = 1.f;
	const float RiseMargin = 400.f;
	const float FrogReach = 5600.f;
	const float OwnGap = 100000.f;
	const float PlatformWait = 20.f;
	const float SunkBy = 200.f;
	const float SunkWait = 4.f;
	const int HurrySteps = 6;
	const int FallsBeforePlacing = 3;
	const int MostSteps = 120;
	const float Lapse = 2.f;
	const float LandedWithin = 1200.f;
	const float FastestPlatform = 1500.f;

	// Scales, sinking platforms and lily pads move a component while their actor stands still.
	FVector OnFloor(USceneComponent Floor, FVector At)
	{
		return System::IsValid(Floor) ? Floor.WorldTransform.InverseTransformPosition(At) : At;
	}

	FVector FromFloor(USceneComponent Floor, FVector Local)
	{
		return System::IsValid(Floor) ? Floor.WorldTransform.TransformPosition(Local) : Local;
	}

	FVector StepPlace(FItoTrailStep Step)
	{
		return FromFloor(Step.Floor, Step.Local);
	}

	FItoTrailStep MakeStep(FVector At, USceneComponent Floor, FVector Up, bool bLeap, float Gap, float Rise)
	{
		FItoTrailStep Step;
		Step.Floor = Floor;
		Step.Local = OnFloor(Floor, At);
		Step.Up = Up;
		Step.bLeap = bLeap;
		Step.Gap = Gap;
		Step.Rise = Rise;
		return Step;
	}

	void Add(UItoMountTrailState State, FVector At, USceneComponent Floor, FVector Up, bool bLeap, float Gap, float Rise)
	{
		State.Steps.Add(MakeStep(At, Floor, Up, bLeap, Gap, Rise));
		if (State.Steps.Num() > MostSteps)
			State.Steps.RemoveAt(0);
	}

	void KeepSafe(UItoMountTrailState State, FVector At, USceneComponent Floor, FVector Up)
	{
		State.Safe = OnFloor(Floor, At);
		State.SafeFloor = Floor;
		State.SafeHeight = At.Z;
		State.SafeUp = Up;
		State.bSafe = true;
	}

	FVector SafePlace()
	{
		UItoMountTrailState State = UItoMountTrailState::Get();
		return FromFloor(State.SafeFloor, State.Safe);
	}

	bool IsSunk(UItoMountTrailState State)
	{
		return State.bSafe && SafePlace().Z < State.SafeHeight - SunkBy;
	}

	void Clear(UItoMountTrailState State, AActor Leader)
	{
		State.Steps.Empty();
		State.Leader = Leader;
		State.bGround = false;
		State.bAir = false;
		State.bAhead = false;
		if (State.RouteOwner == nullptr)
			Restart(State);
	}

	void Restart(UItoMountTrailState State)
	{
		State.bSafe = false;
		State.Falls = 0;
		State.Nearest = -1.f;
		State.WetAt = -1.f;
		State.WaitedAt = -1.f;
		State.bLeapt = false;
	}

	// Called every tick of the human's ride. A respawn cuts the trail: whoever got further waits there for the human.
	void Record(AActor Leader, FVector At, USceneComponent Floor, FVector Up, bool bGrounded, bool bDeadly, FVector Companion)
	{
		UItoMountTrailState State = UItoMountTrailState::Get();
		if (State == nullptr)
			return;
		const float Now = Time::GetGameTimeSeconds();
		if (!System::IsValid(State.RouteOwner))
			EndLead();
		if (State.Leader != Leader || Now - State.TickedAt > Lapse)
		{
			Clear(State, Leader);
			State.LeaderAt = At;
			Add(State, At, Floor, Up, false, 0.f, 0.f);
		}
		State.TickedAt = Now;
		if (State.LeaderAt.Distance(At) > Teleported)
		{
			State.Steps.Empty();
			State.Nearest = -1.f;
			State.bAhead = true;
			State.bGround = false;
			State.bAir = false;
		}
		State.LeaderAt = At;
		if (State.bAhead)
		{
			const float Apart = Companion.Distance(At);
			if (Apart > Rejoin && Apart < LostTrail)
				return;
			State.bAhead = false;
		}
		if (!bGrounded || bDeadly)
		{
			State.bAir = State.bAir || State.bGround;
			return;
		}
		if (State.bAir)
		{
			const float Gap = State.GroundAt.Dist2D(At);
			if (Gap > LeapGap || At.Z > State.GroundAt.Z + 60.f)
			{
				Add(State, State.GroundAt, State.GroundFloor, State.GroundUp, false, 0.f, 0.f);
				const FVector Leap = At - State.GroundAt;
				Add(State, At, Floor, Up, true, Leap.Size(), Leap.DotProduct(State.GroundUp));
			}
			State.bAir = false;
		}
		else if (State.Steps.Num() == 0 || StepPlace(State.Steps.Last()).Distance(At) > StepGap)
			Add(State, At, Floor, Up, false, 0.f, 0.f);
		State.GroundAt = At;
		State.GroundFloor = Floor;
		State.GroundUp = Up;
		State.bGround = true;
	}

	bool LeapsAhead(UItoMountTrailState State)
	{
		for (FItoTrailStep Step : State.Steps)
		{
			if (Step.bLeap)
				return true;
		}
		return false;
	}

	void StandsOn(USceneComponent Floor)
	{
		UItoMountTrailState State = UItoMountTrailState::Get();
		if (State != nullptr)
			State.Under = Floor;
	}

	// How fast the goal's platform carries it along, so that a jump meets it.
	FVector GoalDrift(UItoMountTrailState State, USceneComponent Floor, FVector Goal)
	{
		const float Now = Time::GetGameTimeSeconds();
		const float Since = Now - State.GoalSeen;
		FVector Drift = FVector::ZeroVector;
		if (Floor != nullptr && Floor == State.GoalFloor && Since > 0.f && Since < 0.2f)
			Drift = (Goal - State.GoalAt) / Since;
		if (Drift.Size() > FastestPlatform)
			Drift = FVector::ZeroVector;
		State.GoalFloor = Floor;
		State.GoalAt = Goal;
		State.GoalSeen = Now;
		return Drift;
	}

	// The companion's stick and jump toward the next place of the trail; true when it has to be put back at OutPlace instead.
	bool FollowTrail(FVector Here, FVector Up, FVector Velocity, bool bGrounded, bool bDeadly, FVector LeaderAt, FVector& OutWay, bool& bOutLeap, FVector& OutPlace, FVector& OutUp)
	{
		OutWay = FVector::ZeroVector;
		bOutLeap = false;
		UItoMountTrailState State = UItoMountTrailState::Get();
		if (State == nullptr)
			return false;
		const float Now = Time::GetGameTimeSeconds();
		if (bGrounded && !bDeadly)
			State.WetAt = -1.f;
		if (bGrounded && bDeadly && State.bSafe && Now - State.FellAt > FallEvery)
		{
			if (State.WetAt < 0.f)
				State.WetAt = Now;
			if (IsSunk(State) && Now - State.WetAt < SunkWait)
			{
				State.Step = "Waiting for the platform to come back up";
				return false;
			}
			State.WetAt = -1.f;
			State.FellAt = Now;
			State.Falls += 1;
			State.NearestAt = Now;
			// The place it was put on did not hold it either: the next one of the way.
			if (State.Falls > FallsBeforePlacing && StepsLeft() > 1)
				DropStep(State);
			const bool bOnward = State.Falls >= FallsBeforePlacing && StepsLeft() > 0;
			OutPlace = SafePlace();
			OutUp = State.SafeUp;
			if (bOnward)
			{
				const FItoTrailStep Onward = FirstStep(State);
				OutPlace = StepPlace(Onward);
				OutUp = Onward.Up;
			}
			State.Step = bOnward ? "Placed after " + State.Falls + " failed jumps" : "Back to the last safe place";
			return true;
		}
		while (State.RouteOwner == nullptr && State.Steps.Num() > 1 && !State.Steps[0].bLeap && !State.Steps[1].bLeap && StepPlace(State.Steps[1]).Distance(Here) < StepPlace(State.Steps[0]).Distance(Here))
			State.Steps.RemoveAt(0);
		const bool bBeside = State.RouteOwner == nullptr && bGrounded && !LeapsAhead(State) && Here.Distance(LeaderAt) < Beside;
		if (StepsLeft() == 0 || bBeside)
		{
			State.Step = State.bAhead ? "Waiting ahead for the human" : "Beside the human";
			State.Nearest = -1.f;
			return false;
		}
		const FItoTrailStep Next = FirstStep(State);
		const FVector Goal = StepPlace(Next);
		const float Away = Here.Distance(Goal);
		const FVector Drift = GoalDrift(State, Next.Floor, Goal);
		if (bGrounded && !bDeadly && Away < (Next.bLeap ? LeapArrive : WalkArrive))
		{
			KeepSafe(State, Here, Next.Floor, Up);
			State.Falls = 0;
			State.Nearest = -1.f;
			State.WetAt = -1.f;
			State.WaitedAt = -1.f;
			DropStep(State);
			return false;
		}
		// Only Infinite Jump takes the human this far.
		if (bGrounded && Next.bLeap && Next.Gap < OwnGap && Next.Gap > FrogReach + FMath::Max(0.f, -Next.Rise) * 2.f)
		{
			State.Nearest = -1.f;
			OutPlace = Goal;
			OutUp = Next.Up;
			State.Step = "Placed across a gap no original jump covers";
			return true;
		}
		if (State.Nearest < 0.f || Away < State.Nearest - 60.f)
		{
			State.Nearest = Away;
			State.NearestAt = Now;
		}
		else if (Now - State.NearestAt > StallTime)
		{
			State.Nearest = -1.f;
			OutPlace = Goal;
			OutUp = Next.Up;
			State.Step = "Placed where the human stood";
			return true;
		}
		const FVector Whole = Goal - Here;
		const FVector Offset = Whole.ConstrainToPlane(Up);
		if (!bGrounded)
		{
			State.Step = "Steering the jump";
			const FVector Relative = Velocity - Drift;
			const FVector Wanted = Offset - Relative.ConstrainToPlane(Up) * BrakeTime;
			OutWay = Wanted / FMath::Max(AirRange, Wanted.Size());
			return false;
		}
		// Off the spot but on the right platform: the rest is walked.
		const bool bLanded = State.bLeapt && Next.Floor != nullptr && State.Under == Next.Floor && Away < FMath::Min(LandedWithin, Next.Gap * 0.5f);
		if (Next.bLeap && !bLanded)
		{
			// The platform moved away since the human took it; from one that sinks the jump cannot wait.
			if ((Away > Next.Gap + LeapMargin || Whole.DotProduct(Up) > Next.Rise + RiseMargin) && !IsSunk(State))
			{
				if (State.WaitedAt < 0.f)
					State.WaitedAt = Now;
				if (Now - State.WaitedAt < PlatformWait)
					State.NearestAt = Now;
				State.Step = "Waiting for the platform";
				return false;
			}
			State.WaitedAt = -1.f;
			OutWay = Offset.GetSafeNormal();
			State.Step = "Jumping";
			if (Now - State.LeapAt > LeapEvery)
			{
				State.LeapAt = Now;
				State.bLeapt = true;
				bOutLeap = true;
			}
			return false;
		}
		State.Step = "Riding behind the human";
		OutWay = Offset.GetSafeNormal();
		return false;
	}

	// A route the companion rides alone: the same walking and jumping toward places of its own. The human's trail is kept.
	void Lead(AActor Owner, TArray<FVector> Places, bool bLeap, USceneComponent Floor)
	{
		UItoMountTrailState State = UItoMountTrailState::Get();
		if (State == nullptr)
			return;
		State.RouteOwner = Owner;
		State.Route.Empty();
		Restart(State);
		State.RouteAt = Time::GetGameTimeSeconds();
		State.NearestAt = State.RouteAt;
		KeepSafe(State, Owner.ActorLocation, Floor, FVector::UpVector);
		for (FVector At : Places)
			State.Route.Add(MakeStep(At, nullptr, FVector::UpVector, bLeap, OwnGap, OwnGap));
	}

	bool IsLed(AActor Owner)
	{
		UItoMountTrailState State = UItoMountTrailState::Get();
		return State != nullptr && State.RouteOwner == Owner;
	}

	bool LeadsTo(FVector Place, bool bLeap)
	{
		if (StepsLeft() == 0)
			return false;
		const FItoTrailStep Next = FirstStep(UItoMountTrailState::Get());
		return Next.bLeap == bLeap && StepPlace(Next).Distance(Place) < 100.f;
	}

	void EndLead()
	{
		UItoMountTrailState State = UItoMountTrailState::Get();
		if (State == nullptr || State.RouteOwner == nullptr)
			return;
		State.RouteOwner = nullptr;
		State.Route.Empty();
		State.Nearest = -1.f;
	}

	FVector LastLeaderPlace()
	{
		return UItoMountTrailState::Get().LeaderAt;
	}

	// The last safe place is gone: a fall ends here instead.
	void MoveSafe(FVector Place)
	{
		UItoMountTrailState State = UItoMountTrailState::Get();
		if (State != nullptr && Place.Distance(SafePlace()) > 1.f)
			KeepSafe(State, Place, nullptr, FVector::UpVector);
	}

	FItoTrailStep FirstStep(UItoMountTrailState State)
	{
		if (State.RouteOwner != nullptr)
			return State.Route[0];
		return State.Steps[0];
	}

	void DropStep(UItoMountTrailState State)
	{
		State.bLeapt = false;
		if (State.RouteOwner != nullptr)
			State.Route.RemoveAt(0);
		else
			State.Steps.RemoveAt(0);
	}

	int StepsLeft()
	{
		UItoMountTrailState State = UItoMountTrailState::Get();
		if (State == nullptr)
			return 0;
		return State.RouteOwner != nullptr ? State.Route.Num() : State.Steps.Num();
	}

	// A long way on foot lies ahead: worth the frog's original run.
	bool IsFarBehind()
	{
		UItoMountTrailState State = UItoMountTrailState::Get();
		if (State == nullptr || State.RouteOwner != nullptr || State.Steps.Num() < HurrySteps)
			return false;
		for (int Index = 0; Index < HurrySteps; ++Index)
		{
			if (State.Steps[Index].bLeap)
				return false;
		}
		return true;
	}

	FString Describe()
	{
		UItoMountTrailState State = UItoMountTrailState::Get();
		if (State == nullptr || Time::GetGameTimeSeconds() - FMath::Max(State.TickedAt, State.RouteAt) > Lapse)
			return "";
		return State.Step + ", " + StepsLeft() + " steps ahead, " + State.Falls + " falls";
	}
}
