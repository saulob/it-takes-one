import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoStation;
import ItTakesOne.ItoRecall;
import ItTakesOne.ItoAuthority;
import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoSwimFollow;
import ItTakesOne.ItoSwingAssist;
import ItTakesOne.ItoVortex;
import ItTakesOne.ItoStageCapability;
import Vino.Movement.Components.MovementComponent;
import Vino.Movement.Capabilities.Swimming.SnowGlobeSwimmingComponent;
import Vino.Movement.Capabilities.Swimming.Vortex.SwimmingVortex;

// Runs on the human: keeps the trail of the human over the vortex pillars and takes the companion along it, pillar by pillar.
class UItoVortexCapability : UItoStageCapability
{
	const float StandArrive = 120.f;
	const float AimedFor = 0.2f;
	const float DashEvery = 1.6f;
	const float DashPress = 0.1f;
	const float AirDashAfter = 0.55f;
	const float AirDashUntil = 1.5f;
	const float LegLimit = 25.f;
	const int MaxTries = 3;
	const float ForgetAfter = 8.f;
	const float LostAfter = 10.f;
	const float TotalLimit = 60.f;

	float AimedSince = -1.f;
	float AirDashAt = -100.f;
	float SwamFor = 0.f;
	float OffTrailFor = 0.f;
	float LandedAt = -1.f;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
		MoveOwner = "Vortex";
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		AimedSince = -1.f;
		AirDashAt = -100.f;
		JumpedAt = -100.f;
		OffTrailFor = 0.f;
		UItoVortexState State = UItoVortexState::Get();
		if (State != nullptr)
			Forget(State, "the human switched characters");
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		UItoVortexState State = UItoVortexState::Get();
		if (State != nullptr)
			Forget(State, "the human switched characters");
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UItoVortexState State = UItoVortexState::Get();
		AHazePlayerCharacter Companion = Player.OtherPlayer;
		if (State == nullptr || Companion == nullptr)
			return;
		if (Game::IsInLoadingScreen() || ItoVortex::Pillars(State).Num() == 0)
		{
			Forget(State, "no pillars are loaded");
			return;
		}
		if (Player.bIsControlledByCutscene || Companion.bIsControlledByCutscene || !ItoCoopTask::Ready(Player))
		{
			End(State, "a cutscene or the human's respawn");
			return;
		}
		Watch(State, DeltaTime);
		if (!ItoConfig::IsOn(ItoConfig::AutoCompanion) || ItoRecall::IsPending() || ItoAssist::IsBusy() || !ItoCoopTask::Ready(Companion))
		{
			End(State, "the companion is not free for it");
			return;
		}
		Locate(State, Companion);
		if (ItoSwingAssist::IsSwinging(Companion))
		{
			End(State, "it hangs from a grapple point");
			return;
		}
		if (!State.bCrossing && !Starts(State, Companion))
			return;
		Cross(State, Companion, DeltaTime);
	}

	// ------------------------------------------------------------------ the human's trail

	void Watch(UItoVortexState State, float DeltaTime)
	{
		ASwimmingVortex Pillar = ItoVortex::PillarOf(State, Player);
		USwingPointComponent Point = ItoSwingAssist::PointOf(Player);
		const bool bSwims = Pillar == nullptr && ItoSwim::Steers(Player);
		SwamFor = bSwims ? SwamFor + DeltaTime : 0.f;
		if (SwamFor > ForgetAfter)
		{
			Forget(State, "the human swims away");
			return;
		}
		if (Pillar != nullptr)
			Pass(State, EItoVortexNode::Pillar, Pillar, nullptr);
		else if (Point != nullptr)
			Pass(State, EItoVortexNode::Swing, nullptr, Point);
		else if (IsStanding(Player) && !ItoSwim::InWater(Player))
			Pass(State, EItoVortexNode::Ground, nullptr, nullptr);
	}

	void Pass(UItoVortexState State, EItoVortexNode Kind, ASwimmingVortex Pillar, USwingPointComponent Point)
	{
		const int Last = State.Trail.Num() - 1;
		if (Last >= 0 && State.Trail[Last].Kind == Kind && State.Trail[Last].Pillar == Pillar && State.Trail[Last].Point == Point)
		{
			State.Trail[Last].Left = Player.ActorLocation;
			return;
		}
		FItoVortexNode Node;
		Node.Kind = Kind;
		Node.Pillar = Pillar;
		Node.Point = Point;
		Node.Arrived = Player.ActorLocation;
		Node.Left = Player.ActorLocation;
		State.Trail.Add(Node);
		LandedAt = Kind == EItoVortexNode::Ground ? Time::GetGameTimeSeconds() : -1.f;
		if (State.Trail.Num() <= ItoVortex::TrailLength)
			return;
		State.Trail.RemoveAt(0);
		State.At = FMath::Max(State.At - 1, -1);
	}

	void Locate(UItoVortexState State, AHazePlayerCharacter Companion)
	{
		ASwimmingVortex Pillar = ItoVortex::PillarOf(State, Companion);
		USwingPointComponent Point = ItoSwingAssist::PointOf(Companion);
		int Found = -1;
		if (Pillar != nullptr)
			Found = ItoVortex::IndexOfPillar(State.Trail, Pillar);
		else if (Point != nullptr)
			Found = ItoVortex::IndexOfPoint(State.Trail, Point);
		else if (IsStanding(Companion) && !ItoSwim::InWater(Companion))
			Found = ItoVortex::IndexOfGround(State.Trail, Companion.ActorLocation);
		if (Found < 0 || Found == State.At)
			return;
		State.At = Found;
		NewLeg(State);
	}

	void NewLeg(UItoVortexState State)
	{
		State.LegAt = Time::GetGameTimeSeconds();
		State.Tries = 0;
		AimedSince = -1.f;
		OffTrailFor = 0.f;
	}

	// ------------------------------------------------------------------ start and end

	bool Starts(UItoVortexState State, AHazePlayerCharacter Companion)
	{
		const int Last = State.Trail.Num() - 1;
		if (Last < 0 || !ItoVortex::HasPillar(State.Trail, State.At) || !ItoAssist::SeparationName().IsEmpty())
			return false;
		const bool bInPillar = ItoVortex::PillarOf(State, Companion) != nullptr;
		const bool bBehind = State.At >= 0 && State.At < Last && State.Trail[State.At + 1].Kind != EItoVortexNode::Swing;
		const bool bSwimsBelow = ItoSwim::InWater(Companion) && ItoVortex::PillarOf(State, Player) != nullptr;
		if (!bInPillar && !bBehind && !bSwimsBelow)
			return false;
		if (!ItoSolo::ShouldAdapt(ItoVortex::Pillars(State)[0], "Vortex"))
			return false;
		State.bCrossing = true;
		NewLeg(State);
		ItoLog::Info("Vortex", ItoLog::PlayerName(Companion) + " crosses the pillars after " + ItoLog::PlayerName(Player) + " from " + ItoLog::Location(Companion.ActorLocation));
		return true;
	}

	void Forget(UItoVortexState State, FString Why)
	{
		End(State, Why);
		State.Trail.Empty();
		State.At = -1;
		LandedAt = -1.f;
	}

	void End(UItoVortexState State, FString Why)
	{
		EndGrapple();
		if (!State.bCrossing)
			return;
		State.bCrossing = false;
		State.Step = "";
		State.Outcome = Why;
		ItoLog::Info("Vortex", "ends: " + Why);
		ItoCompanionMove::Release(MoveOwner, Why);
		ItoAssist::EndSeparation(State, Why);
	}

	void SetStep(UItoVortexState State, AHazePlayerCharacter Companion, FString Step, FString Detail)
	{
		ItoAssist::NoteActivity(Step);
		if (State.Step == Step)
			return;
		State.Step = Step;
		ItoLog::Info("Vortex", ItoLog::PlayerName(Companion) + ": " + Step + " (" + Detail + ")");
	}

	// ------------------------------------------------------------------ the companion's crossing

	void Cross(UItoVortexState State, AHazePlayerCharacter Companion, float DeltaTime)
	{
		const float Now = Time::GetGameTimeSeconds();
		const int Last = State.Trail.Num() - 1;
		ItoAssist::NoteSeparation(State, "vortex pillars");
		ItoAssist::HoldPosition(Companion, State, "crosses the vortex pillars by itself", false, ItoStation::SeparatedKind);
		ASwimmingVortex Pillar = ItoVortex::PillarOf(State, Companion);
		const bool bStands = IsStanding(Companion) && !ItoSwim::InWater(Companion);
		if (bStands && State.At == Last)
		{
			End(State, "the companion landed with the human");
			return;
		}
		if (bStands && State.Trail[FMath::Clamp(State.At + 1, 0, Last)].Kind == EItoVortexNode::Swing)
		{
			End(State, "the way goes on by a grapple point");
			return;
		}
		if (LandedAt > 0.f && Now - LandedAt > TotalLimit && !bStands)
		{
			State.At = Last - 1;
			Recover(State, Companion, "the human is long across");
			return;
		}
		const int Next = NextNode(State, Companion, Pillar, DeltaTime);
		if (Next < 0)
		{
			WaitInPillar(State, Companion, Pillar);
			return;
		}
		if (State.Tries >= MaxTries || Now - State.LegAt > LegLimit)
		{
			State.At = Next - 1;
			Recover(State, Companion, "the way to the next pillar kept failing");
			return;
		}
		if (Pillar != nullptr && !IsDashing(Companion))
			StepPillar(State, Companion, Pillar, State.Trail[Next], Now);
		else if (bStands)
			StepEdge(State, Companion, State.Trail[FMath::Max(Next - 1, 0)], State.Trail[Next], Now);
		else if (ItoSwim::InWater(Companion) && !ItoSwim::InVortex(Companion))
			StepSwim(State, Companion, Next);
		else
			StepFlight(State, Companion, State.Trail[Next], Now);
	}

	bool IsDashing(AHazePlayerCharacter Companion) const
	{
		USnowGlobeSwimmingComponent Swim = USnowGlobeSwimmingComponent::Get(Companion);
		return Swim != nullptr && Swim.SwimmingState == ESwimmingState::VortexDash;
	}

	// The node after the companion's own. Off the trail it waits for the human to pass, then takes the human's last pillar in reach.
	int NextNode(UItoVortexState State, AHazePlayerCharacter Companion, ASwimmingVortex Pillar, float DeltaTime)
	{
		const int Last = State.Trail.Num() - 1;
		const bool bOnTrail = Pillar == nullptr || ItoVortex::IndexOfPillar(State.Trail, Pillar) >= 0;
		if (State.At >= 0 && bOnTrail)
			return State.At < Last ? State.At + 1 : -1;
		if (Pillar != nullptr)
		{
			OffTrailFor += DeltaTime;
			if (OffTrailFor < LostAfter)
				return -1;
		}
		for (int Index = Last; Index >= 0; --Index)
		{
			if (State.Trail[Index].Kind == EItoVortexNode::Pillar && System::IsValid(State.Trail[Index].Pillar)
				&& (Pillar == nullptr || FlatDistance(State.Trail[Index].Pillar.ActorLocation, Companion.ActorLocation) < ItoVortex::LongestFlight))
				return Index;
		}
		return -1;
	}

	void WaitInPillar(UItoVortexState State, AHazePlayerCharacter Companion, ASwimmingVortex Pillar)
	{
		State.LegAt = Time::GetGameTimeSeconds();
		SetStep(State, Companion, "Waiting for Partner", "in the same pillar, or ahead of the human");
		ItoCompanionMove::MoveToward(MoveOwner, "in its pillar", Companion.ActorLocation, false);
		const bool bTogether = Pillar != nullptr && Pillar == ItoVortex::PillarOf(State, Player);
		ItoCompanionMove::Ride(MoveOwner, bTogether ? ItoVortex::RiseTo(Player.ActorLocation.Z - Companion.ActorLocation.Z) : 0.f, 0.f);
	}

	FVector TargetOf(FItoVortexNode Node) const
	{
		if (Node.Kind == EItoVortexNode::Pillar && System::IsValid(Node.Pillar))
			return FVector(Node.Pillar.ActorLocation.X, Node.Pillar.ActorLocation.Y,
				FMath::Clamp(Node.Arrived.Z, ItoVortex::LowestIn(Node.Pillar) + 600.f, ItoVortex::HighestIn(Node.Pillar)));
		if (Node.Kind == EItoVortexNode::Swing && System::IsValid(Node.Point))
			return Node.Point.WorldLocation - FVector::UpVector * 600.f;
		return Node.Arrived + FVector::UpVector * ItoVortex::LandingOver;
	}

	// Up or down to the height the dash needs, turned to the next pillar, then the original dash.
	void StepPillar(UItoVortexState State, AHazePlayerCharacter Companion, ASwimmingVortex Pillar, FItoVortexNode Node, float Now)
	{
		const FVector Target = TargetOf(Node);
		const FVector Way = FVector(Target.X - Companion.ActorLocation.X, Target.Y - Companion.ActorLocation.Y, 0.f);
		const float Height = ItoVortex::DashHeight(Target.Z, Way.Size(), ItoVortex::LowestIn(Pillar), ItoVortex::HighestIn(Pillar));
		const float Offset = Height - Companion.ActorLocation.Z;
		const float Error = FMath::FindDeltaAngleDegrees(Companion.ActorRotation.Yaw, Way.Rotation().Yaw);
		const bool bUnderWater = USnowGlobeSwimmingComponent::Get(Companion).SwimmingScore > 1;
		State.Goal = Target;
		SetStep(State, Companion, "Riding Vortex", "aims at " + ItoLog::Location(Target) + " from height " + int(Height));
		ItoCompanionMove::MoveToward(MoveOwner, "over the pillars", Target, false);
		ItoCompanionMove::Ride(MoveOwner, bUnderWater ? 1.f : ItoVortex::RiseTo(Offset), ItoVortex::TurnTo(Error));
		if (bUnderWater || !ItoVortex::IsAimed(Error, Offset))
		{
			AimedSince = -1.f;
			return;
		}
		if (AimedSince < 0.f)
			AimedSince = Now;
		if (Now - AimedSince < AimedFor || Now - State.DashAt < DashEvery)
			return;
		State.DashAt = Now;
		State.Tries += 1;
		State.Dashes += 1;
		State.LastMove = "dash " + State.Tries + " from " + ItoLog::Describe(Pillar) + " over " + int(Way.Size()) + " uu";
		ItoLog::Info("Vortex", ItoLog::PlayerName(Companion) + ": " + State.LastMove);
		ItoCompanionMove::Press(MoveOwner, ActionNames::MovementDash, DashPress);
	}

	// From where the human left the ground: a double jump and the air dash toward the pillar; the water under it leads there too.
	void StepEdge(UItoVortexState State, AHazePlayerCharacter Companion, FItoVortexNode From, FItoVortexNode Node, float Now)
	{
		const FVector Edge = From.Kind == EItoVortexNode::Ground ? From.Left : Companion.ActorLocation;
		const float Left = FlatDistance(Companion.ActorLocation, Edge);
		State.Goal = TargetOf(Node);
		if (Left > StandArrive && Now - JumpedAt > AirDashUntil)
		{
			SetStep(State, Companion, "Approaching Vortex", "to where the human left the ground");
			WalkTo(Companion, Edge, Edge, "to the edge before the pillar", StandArrive * 0.5f, Left);
			return;
		}
		SetStep(State, Companion, "Jumping to Vortex", "off the edge");
		ItoCompanionMove::MoveToward(MoveOwner, "into the pillar", State.Goal, true, 50.f);
		if (Now - JumpedAt < JumpEvery)
			return;
		JumpedAt = Now;
		State.Tries += 1;
		ItoCompanionMove::Jump(MoveOwner, true, "into the pillar");
	}

	void StepSwim(UItoVortexState State, AHazePlayerCharacter Companion, int Next)
	{
		FItoVortexNode Node = State.Trail[Next];
		if (Node.Kind != EItoVortexNode::Pillar && Next > 0)
			Node = State.Trail[Next - 1];
		if (Node.Kind != EItoVortexNode::Pillar || !System::IsValid(Node.Pillar))
		{
			End(State, "it swims and no pillar is next");
			return;
		}
		if (Next > 0 && State.Trail[Next - 1].Kind == EItoVortexNode::Pillar && System::IsValid(State.Trail[Next - 1].Pillar)
			&& FlatDistance(State.Trail[Next - 1].Pillar.ActorLocation, Companion.ActorLocation) < FlatDistance(Node.Pillar.ActorLocation, Companion.ActorLocation))
			Node = State.Trail[Next - 1];
		const FVector Foot = Node.Pillar.ActorLocation;
		State.Goal = FVector(Foot.X, Foot.Y, FMath::Max(Companion.ActorLocation.Z, ItoVortex::LowestIn(Node.Pillar)));
		SetStep(State, Companion, "Swimming to Vortex", ItoLog::Describe(Node.Pillar));
		ItoCompanionMove::MoveToward(MoveOwner, "into the pillar's foot", State.Goal, false, 50.f);
	}

	void StepFlight(UItoVortexState State, AHazePlayerCharacter Companion, FItoVortexNode Node, float Now)
	{
		State.Goal = TargetOf(Node);
		AimedSince = -1.f;
		SetStep(State, Companion, "Flying to Vortex", "steers to " + ItoLog::Location(State.Goal));
		ItoCompanionMove::MoveToward(MoveOwner, "over the pillars", State.Goal, false, 50.f);
		if (Node.Kind == EItoVortexNode::Swing)
		{
			if (System::IsValid(Node.Point))
				Grapple(Companion, Node.Point);
			return;
		}
		if (Now - JumpedAt < AirDashAfter || Now - JumpedAt > AirDashUntil || Now - AirDashAt < AirDashUntil)
			return;
		AirDashAt = Now;
		ItoCompanionMove::Press(MoveOwner, ActionNames::MovementDash, DashPress);
	}

	// ------------------------------------------------------------------ recovery

	// Only onto the next node of the trail: what was already crossed stays crossed.
	void Recover(UItoVortexState State, AHazePlayerCharacter Companion, FString Why)
	{
		const int Last = State.Trail.Num() - 1;
		int Next = FMath::Clamp(State.At + 1, 0, Last);
		if (State.Trail[Next].Kind == EItoVortexNode::Swing && Next < Last)
			Next += 1;
		FItoVortexNode Node = State.Trail[Next];
		bool bPlaced = false;
		if (Node.Kind == EItoVortexNode::Pillar && System::IsValid(Node.Pillar))
			bPlaced = PlaceInPillar(Companion, TargetOf(Node), Why);
		else if (Node.Kind == EItoVortexNode::Ground)
			bPlaced = Place(Companion, Node.Arrived, Node.Left, Why);
		if (bPlaced)
		{
			State.At = Next;
			NewLeg(State);
			return;
		}
		if (Time::GetGameTimeSeconds() - State.LegAt > LegLimit * 2.f)
			Forget(State, "no recovery point was accepted");
	}

	bool PlaceInPillar(AHazePlayerCharacter Companion, FVector Spot, FString Why)
	{
		const float Now = Time::GetGameTimeSeconds();
		if (Now - PlacedAt < PlaceRetry)
			return false;
		PlacedAt = Now;
		FString Refusal;
		if (!ItoAuthority::AllowsCompanionAt(MoveOwner, Spot, Refusal))
			return false;
		ItoCompanionMove::Release(MoveOwner, Why);
		Companion.TeleportActor(Spot, Companion.ActorRotation);
		UHazeMovementComponent::Get(Companion).StopMovement();
		Companion.CleanupCurrentMovementTrail();
		ItoLog::MarkTeleport(Companion);
		const FString Recovery = ItoLog::PlayerName(Companion) + " placed in the next pillar at " + ItoLog::Location(Spot) + ": " + Why;
		ItoAuthority::NoteRecovery(Recovery);
		ItoLog::Info("Vortex", Recovery);
		return true;
	}
}
