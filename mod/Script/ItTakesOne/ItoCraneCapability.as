import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoStation;
import ItTakesOne.ItoRecall;
import ItTakesOne.ItoAuthority;
import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoSnowGlobe;
import ItTakesOne.ItoMagnetCoop;
import ItTakesOne.ItoCrane;
import Cake.LevelSpecific.SnowGlobe.Magnetic.Magnets.MagneticPerchAndBoostComponent;
import Vino.Movement.Components.MovementComponent;
import Vino.Movement.Capabilities.WallSlide.CharacterWallSlideComponent;
import Vino.Movement.Capabilities.WallSlide.CharacterWallSlideSettings;

settings ItoCraneSlideSettings for UWallSlideDynamicSettings
{
	ItoCraneSlideSettings.WallSlideSpeed = 10.f;
}

// Runs on the human. Follows the crane climb from its first use to its bell, keeps both characters in their parts of it and, with
// Automatic Companion on, plays the companion's: May walks and turns the crane, Cody climbs, rides, is launched and rings the bell.
class UItoCraneCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::GamePlay;

	const FString MoveOwner = "Crane";
	const float StartReach = 1000.f;
	const float StartDwell = 1.f;
	const float LeaveReach = 4500.f;
	const float LeaveTime = 4.f;
	const float WallPause = 0.2f;
	const float WallRetry = 0.5f;
	const float JumpEvery = 1.2f;
	const float LandSettle = 0.5f;
	const float SpotArrive = 60.f;
	const float PullArrive = 120.f;
	const float PullStall = 4.f;
	const float PointArrive = 130.f;
	const float PointHeight = 250.f;
	const float SprintOver = 900.f;
	const float Progress = 40.f;
	const float JumpAfter = 1.5f;
	const float PlaceAfter = 6.f;
	const float AimTime = 0.3f;
	const float PressTime = 1.f;
	const float PressEvery = 2.5f;
	const float LaunchedSpeed = 1500.f;
	const float LaunchedHeight = 400.f;
	const float BellPull = 3.f;
	const float BellPause = 1.f;
	const float PlaceRetry = 1.f;
	const float LostFor = 4.f;

	AHazePlayerCharacter Player;
	EItoCraneStand Under = EItoCraneStand::Unknown;
	bool bGrounded = false;
	float StoodFor = 0.f;
	float NearStartFor = 0.f;
	float AwayFor = 0.f;
	bool bTouched = false;
	float ContactAt = -100.f;
	float WallJumpedAt = -100.f;
	float JumpedAt = -100.f;
	float PlacedAt = -100.f;
	FString WalkPurpose = "";
	float BestLeft = 0.f;
	float ProgressAt = 0.f;
	float WalkedAt = -100.f;
	bool bSettled = false;
	bool bSettledUpper = false;
	float PullSince = -1.f;
	bool bAimed = false;
	float AimedAt = -100.f;
	float PressedAt = -100.f;
	int WayIndex = -1;
	float BellSince = -100.f;
	int BellPulls = 0;
	bool bSlowSlide = false;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkActivation ShouldActivate() const
	{
		if (!ItoSolo::IsHuman(Player))
			return EHazeNetworkActivation::DontActivate;
		return EHazeNetworkActivation::ActivateLocal;
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkDeactivation ShouldDeactivate() const
	{
		if (!ItoSolo::IsHuman(Player))
			return EHazeNetworkDeactivation::DeactivateLocal;
		return EHazeNetworkDeactivation::DontDeactivate;
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		Under = EItoCraneStand::Unknown;
		StoodFor = 0.f;
		NearStartFor = 0.f;
		AwayFor = 0.f;
		bTouched = true;
		ContactAt = Time::GetGameTimeSeconds();
		WallJumpedAt = -100.f;
		JumpedAt = -100.f;
		WalkPurpose = "";
		bSettled = false;
		PullSince = -1.f;
		WayIndex = -1;
		BellSince = -100.f;
	}

	// How far the climb is stays in the shared state, so a switch in the middle of it goes on from there.
	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		ItoCompanionMove::Release(MoveOwner, "the human switched characters");
		Unaim(Player.OtherPlayer);
		SetSlowSlide(Climber(), false);
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UItoCraneState State = UItoCraneState::Get();
		AHazePlayerCharacter Companion = Player.OtherPlayer;
		if (State == nullptr || Companion == nullptr)
			return;
		if (!ItoCrane::Resolve(State))
		{
			End(State, Companion, "the crane was unloaded", false, false);
			return;
		}
		if (State.Bell.bHasChimed)
		{
			End(State, Companion, "its bell chimed", true, false);
			return;
		}
		if (Game::IsInLoadingScreen() || Player.bIsControlledByCutscene || Companion.bIsControlledByCutscene)
		{
			End(State, Companion, "a cutscene or a level load", false, false);
			return;
		}
		AHazePlayerCharacter Cody = Climber();
		TrackCody(State, Cody, DeltaTime);
		if (!Engaged(State, Companion, Cody, DeltaTime))
			return;
		ItoAssist::NoteSeparation(State.Crane, "crane " + State.Crane.Name.ToString());
		ItoAssist::HoldPosition(Companion, State.Crane, Companion.IsMay() ? "turns the crane while Cody climbs to its bell" : "climbs to the bell while May turns the crane",
			false, ItoStation::SeparatedKind);
		SetSlowSlide(Cody, ItoCrane::HoldsOn(State, Companion.IsCody()));
		if (!ItoCoopTask::Ready(Player) || !ItoCoopTask::Ready(Companion))
		{
			ItoCompanionMove::Release(MoveOwner, "a character is dead or respawning");
			return;
		}
		if (Companion.IsCody())
			StepClimber(State, Companion);
		else
			StepOperator(State, Companion);
	}

	// ------------------------------------------------------------------ the puzzle

	AHazePlayerCharacter Climber() const
	{
		return Player.IsCody() ? Player : Player.OtherPlayer;
	}

	FVector OffsetOf(UItoCraneState State, AHazePlayerCharacter Character) const
	{
		return Character.ActorLocation - State.Crane.ActorLocation;
	}

	FVector AtOffset(UItoCraneState State, FVector Offset) const
	{
		return State.Crane.ActorLocation + Offset;
	}

	void TrackCody(UItoCraneState State, AHazePlayerCharacter Cody, float DeltaTime)
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Cody);
		UCharacterWallSlideComponent Slide = UCharacterWallSlideComponent::Get(Cody);
		const FVector Offset = OffsetOf(State, Cody);
		bGrounded = Movement != nullptr && Movement.IsGrounded();
		EItoCraneWall Wall = EItoCraneWall::None;
		if (!bGrounded && Slide != nullptr && Slide.IsSliding())
			Wall = ItoCrane::WallAt(Offset, Slide.ActiveWallHit.Component != nullptr && Slide.ActiveWallHit.Component.Owner == State.Crane);
		if (Wall != State.Wall)
		{
			ContactAt = Time::GetGameTimeSeconds();
			if (Wall != EItoCraneWall::None && State.bEngaged)
				ItoLog::Info("Crane", "Cody slides on " + ItoCrane::WallName(Wall) + " at " + int(Offset.Z) + " uu");
		}
		State.Wall = Wall;
		if (Wall == EItoCraneWall::Crane && State.Reached == EItoCraneStand::Balcony && State.Stand == EItoCraneStand::Balcony)
			State.bRiding = true;
		if (!bGrounded)
		{
			StoodFor = 0.f;
			return;
		}
		const EItoCraneStand Here = ItoCrane::StandAt(Offset, IsCraneFloor(State, Movement.DownHit.Actor));
		StoodFor = Here == Under ? StoodFor + DeltaTime : 0.f;
		Under = Here;
		if (Here == EItoCraneStand::Unknown)
			return;
		State.Stand = Here;
		State.bRiding = false;
		CountTry(State, Cody, Here);
		const EItoCraneStand Reached = ItoCrane::ReachedAfter(State.Reached, Here, ItoSolo::IsHuman(Cody), StoodFor);
		if (Reached == State.Reached)
			return;
		if (State.bEngaged)
			ItoLog::Info("Crane", "Cody " + (int(Reached) > int(State.Reached) ? "reached " : "went back to ") + ItoCrane::StandName(Reached));
		State.Reached = Reached;
		State.Tries = 0;
		WayIndex = -1;
	}

	bool IsCraneFloor(UItoCraneState State, AActor Floor) const
	{
		return Floor != nullptr && (Floor == State.Crane || Floor == State.Pad);
	}

	void CountTry(UItoCraneState State, AHazePlayerCharacter Cody, EItoCraneStand Landed)
	{
		if (State.JumpedFrom == EItoCraneStand::Unknown || Time::GetGameTimeSeconds() - JumpedAt < LandSettle)
			return;
		const EItoCraneStand From = State.JumpedFrom;
		State.JumpedFrom = EItoCraneStand::Unknown;
		if (ItoSolo::IsHuman(Cody))
			return;
		if (int(Landed) > int(From))
		{
			State.LastMove = "from " + ItoCrane::StandName(From) + " to " + ItoCrane::StandName(Landed);
			return;
		}
		State.Tries += 1;
		State.LastMove = "try " + State.Tries + " from " + ItoCrane::StandName(From) + " ended on " + ItoCrane::StandName(Landed);
		ItoLog::Info("Crane", State.LastMove);
	}

	bool Touches(UItoCraneState State, AHazePlayerCharacter Character) const
	{
		return ItoSnowGlobe::MagnetOf(Character) == State.Crane || (Character.IsCody() && State.Wall != EItoCraneWall::None);
	}

	bool IsTriggered(UItoCraneState State, AHazePlayerCharacter Companion) const
	{
		return Touches(State, Player) || Touches(State, Companion) || int(State.Stand) >= int(EItoCraneStand::Balcony) || NearStartFor > StartDwell;
	}

	bool Engaged(UItoCraneState State, AHazePlayerCharacter Companion, AHazePlayerCharacter Cody, float DeltaTime)
	{
		const bool bNearStart = Player.IsCody() && bGrounded && Player.ActorLocation.Distance(AtOffset(State, ItoCrane::SpotOf(EItoCraneStand::Ground, 0.f))) < StartReach;
		NearStartFor = bNearStart ? NearStartFor + DeltaTime : 0.f;
		const bool bTouches = Touches(State, Player);
		const bool bTriggered = IsTriggered(State, Companion);
		if (!bTriggered || (bTouches && !bTouched) || ItoAssist::PendingAssist() != 0)
			State.bDismissed = false;
		bTouched = bTouches;
		if (!State.bEngaged)
		{
			if (!bTriggered || State.bDismissed || !ItoSolo::ShouldAdapt(State.Crane, "Crane"))
				return false;
			State.bEngaged = true;
			State.bComplete = false;
			State.bRiding = false;
			State.Tries = 0;
			State.Reached = State.Stand == EItoCraneStand::Unknown ? EItoCraneStand::Ground : State.Stand;
			AwayFor = 0.f;
			ItoLog::Info("Crane", "the climb to " + State.Bell.Name.ToString() + " starts from " + ItoCrane::StandName(State.Reached));
		}
		if (ItoRecall::IsPending())
		{
			End(State, Companion, "the companion command called it off", false, true);
			return false;
		}
		if (Leaves(State, DeltaTime))
		{
			End(State, Companion, "the human left the crane", false, true);
			return false;
		}
		if (ItoAssist::IsAssistWindowOpen())
			State.bAssisted = true;
		return true;
	}

	// Distance alone never ends a climb in progress; only a human who works another mechanism far away does.
	bool Leaves(UItoCraneState State, float DeltaTime)
	{
		AActor Held = ItoSnowGlobe::MagnetOf(Player);
		const bool bElsewhere = Held != nullptr && Held != State.Crane && Held != State.Bell;
		const bool bAway = Player.ActorLocation.Distance(State.Crane.ActorLocation) > LeaveReach && (State.Reached == EItoCraneStand::Ground || bElsewhere);
		AwayFor = bAway ? AwayFor + DeltaTime : 0.f;
		return AwayFor > LeaveTime;
	}

	// Dismissed by the human, it starts again only with the next use of the crane.
	void End(UItoCraneState State, AHazePlayerCharacter Companion, FString Why, bool bComplete, bool bDismissed)
	{
		if (!State.bEngaged)
			return;
		State.bEngaged = false;
		State.bComplete = bComplete;
		State.bDismissed = bDismissed;
		State.bAssisted = false;
		State.bRiding = false;
		State.Outcome = Why;
		State.Step = "";
		State.JumpedFrom = EItoCraneStand::Unknown;
		State.PullAt = -100.f;
		State.Reached = EItoCraneStand::Ground;
		ItoLog::Info("Crane", "the climb ends: " + Why);
		ItoCompanionMove::Release(MoveOwner, Why);
		Unaim(Companion);
		SetSlowSlide(Climber(), false);
		AActor Held = ItoSnowGlobe::MagnetOf(Companion);
		if (Held != nullptr && (Held == State.Crane || Held == State.Bell))
			ItoAssist::RequestLetGo(Companion);
		ItoAssist::EndSeparation(State.Crane, Why);
	}

	bool IsAutomatic(UItoCraneState State) const
	{
		return ItoConfig::IsOn(ItoConfig::AutoCompanion) || State.bAssisted;
	}

	void SetStep(UItoCraneState State, AHazePlayerCharacter Companion, FString Step, FString Detail)
	{
		ItoAssist::NoteActivity(Step);
		if (State.Step == Step)
			return;
		State.Step = Step;
		ItoLog::Info("Crane", ItoLog::PlayerName(Companion) + ": " + Step + " (" + Detail + ")");
	}

	// ------------------------------------------------------------------ May at the crane

	void StepOperator(UItoCraneState State, AHazePlayerCharacter May)
	{
		if (!IsAutomatic(State))
		{
			ItoCompanionMove::Release(MoveOwner, "Automatic Companion is off");
			return;
		}
		const float Now = Time::GetGameTimeSeconds();
		const FVector Offset = OffsetOf(State, May);
		const bool bWants = ItoCrane::WantsUpper(State.Reached, State.bRiding);
		const bool bUpper = ItoCrane::StandsUpper(State.Reached, State.bRiding, ItoCrane::IsPlaced(State, true));
		const bool bPulls = ItoCrane::PullsFrom(bUpper, ItoCrane::BearingOf(Offset), Offset.Size2D());
		const FVector Spot = ItoCrane::PullSpot(bUpper, Offset.Z);
		const float Left = ItoCrane::RingLeft(Offset, Spot);
		if (bUpper != bSettledUpper || !bPulls)
			bSettled = false;
		bSettledUpper = bUpper;
		if (bPulls && (Left < PullArrive || ItoSnowGlobe::MagnetOf(May) == State.Crane))
			bSettled = true;
		if (!bSettled)
		{
			PullSince = -1.f;
			SetStep(State, May, "Approaching Crane", "to the side that turns the wall to the " + (bUpper ? "tower" : "house"));
			WalkTo(State, May, AtOffset(State, ItoCrane::RingWay(Offset, Spot)), AtOffset(State, Spot), bUpper ? "to her upper stand" : "to her lower stand", PullArrive * 0.5f, Left);
			return;
		}
		ItoCompanionMove::Release(MoveOwner, "at the crane's magnet");
		if (bUpper != bWants)
		{
			SetStep(State, May, "Waiting for Partner", "Cody stands safe beside the wall");
			return;
		}
		State.PullAt = Now;
		State.PullWhy = "May turns the hanging wall to the " + (bWants ? "tower" : "house") + " for Cody on " + ItoCrane::StandName(State.Reached);
		if (ItoCrane::IsPlaced(State, bWants))
		{
			PullSince = -1.f;
			SetStep(State, May, "Waiting for Partner", "the wall is in place and stays there");
			return;
		}
		SetStep(State, May, "Repositioning Crane", State.PullWhy);
		WatchPull(State, May, Spot, Now);
	}

	// A pull that moves nothing means her sight or her side is off: she takes the measured stand.
	void WatchPull(UItoCraneState State, AHazePlayerCharacter May, FVector Spot, float Now)
	{
		if (PullSince < 0.f || FMath::Abs(State.Rotor.Rotation.Velocity) > ItoCrane::PlacedSpeed)
			PullSince = Now;
		if (Now - PullSince < PullStall)
			return;
		PullSince = Now;
		Place(State, May, AtOffset(State, Spot), State.Crane.ActorLocation, "the crane did not move from where she stood");
	}

	// ------------------------------------------------------------------ Cody on the climb

	void StepClimber(UItoCraneState State, AHazePlayerCharacter Cody)
	{
		const FVector Offset = OffsetOf(State, Cody);
		const float Value = State.Rotor.Rotation.Value;
		const bool bBelow = bGrounded && Under != EItoCraneStand::Unknown && int(Under) < int(State.Reached);
		if (bBelow && StoodFor > LostFor)
		{
			ItoLog::Info("Crane", "no way back to " + ItoCrane::StandName(State.Reached) + "; Cody climbs again from " + ItoCrane::StandName(Under));
			State.Reached = Under;
			State.Tries = 0;
		}
		if (ItoCrane::IsLost(bGrounded ? Under : State.Reached, State.Reached, StoodFor, Offset.Z))
		{
			if (PlaceOn(State, Cody, State.Reached, "back on the last stand of the climb") && State.Reached == EItoCraneStand::Tower)
				State.Tries += 1;
			return;
		}
		if (bBelow && int(Under) < int(State.Reached))
		{
			ItoCompanionMove::Release(MoveOwner, "fell from " + ItoCrane::StandName(State.Reached));
			return;
		}
		if (!IsAutomatic(State))
		{
			ItoCompanionMove::Release(MoveOwner, "Automatic Companion is off");
			return;
		}
		if (State.Stand != EItoCraneStand::Arm)
			Unaim(Cody);
		if (State.Wall != EItoCraneWall::None)
			StepWall(State, Cody, Offset, Value);
		else if (!bGrounded)
			StepAir(State, Cody, Offset, Value);
		else
			StepStand(State, Cody, Offset, Value);
	}

	void StepWall(UItoCraneState State, AHazePlayerCharacter Cody, FVector Offset, float Value)
	{
		const float Now = Time::GetGameTimeSeconds();
		const EItoCraneWall Next = ItoCrane::Heading(State);
		const bool bGo = ItoCrane::JumpsOffWall(State.Wall, State.Stand, ItoCrane::IsPlaced(State, true), ItoCrane::IsPlaced(State, false));
		State.Goal = AtOffset(State, ItoCrane::WallGoal(Next, Value, Offset.Z));
		if (!bGo)
		{
			ItoCompanionMove::Release(MoveOwner, "holding on to " + ItoCrane::WallName(State.Wall));
			SetStep(State, Cody, State.bRiding ? "Riding Wall" : "Waiting for Wall", "on " + ItoCrane::WallName(State.Wall) + ", next " + ItoCrane::WallName(Next));
			return;
		}
		SetStep(State, Cody, "Climbing", ItoCrane::WallName(State.Wall) + " to " + ItoCrane::WallName(Next));
		if (Now - ContactAt < WallPause || Now - WallJumpedAt < WallRetry)
			return;
		WallJumpedAt = Now;
		if (State.JumpedFrom == EItoCraneStand::Unknown)
			State.JumpedFrom = State.Stand;
		ItoCompanionMove::MoveToward(MoveOwner, "to " + ItoCrane::WallName(Next), State.Goal, false, SpotArrive);
		ItoCompanionMove::WallJump(MoveOwner, "from " + ItoCrane::WallName(State.Wall) + " to " + ItoCrane::WallName(Next) + ", " + int(Offset.Z) + " uu up");
	}

	// Also a Cody the human left in the air: only the stick is used, so its flight goes on as it was.
	void StepAir(UItoCraneState State, AHazePlayerCharacter Cody, FVector Offset, float Value)
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Cody);
		if (State.Stand == EItoCraneStand::Arm && (Movement.Velocity.Z > LaunchedSpeed || Offset.Z > ItoCrane::ArmHeight + LaunchedHeight))
		{
			if (bAimed)
				State.JumpedFrom = EItoCraneStand::Arm;
			Unaim(Cody);
			State.Goal = AtOffset(State, ItoCrane::SpotOf(EItoCraneStand::Tower, Value));
			SetStep(State, Cody, "Magnetic Launch", "flying to " + ItoCrane::StandName(EItoCraneStand::Tower));
			ItoCompanionMove::Glide(MoveOwner, "to the tower's landing", State.Goal);
			return;
		}
		if (State.Stand == EItoCraneStand::Arm)
		{
			ItoCompanionMove::MoveToward(MoveOwner, "on the launch pad", State.Pad.ActorLocation, false, SpotArrive);
			return;
		}
		if (int(State.Stand) < int(EItoCraneStand::Arm))
			State.Goal = AtOffset(State, ItoCrane::WallGoal(ItoCrane::FlightTo(Offset, Movement.Velocity, State.Stand, Value), Value, Offset.Z));
		ItoCompanionMove::MoveToward(MoveOwner, "in the air", State.Goal, false, SpotArrive);
	}

	void StepStand(UItoCraneState State, AHazePlayerCharacter Cody, FVector Offset, float Value)
	{
		const bool bUpper = ItoCrane::IsPlaced(State, true);
		const bool bLower = ItoCrane::IsPlaced(State, false);
		const bool bGiveUp = State.Tries >= ItoCrane::TriesBeforePlacing;
		if (Under == EItoCraneStand::Deck)
			StepBell(State, Cody, Offset);
		else if (Under == EItoCraneStand::Tower)
			StepTower(State, Cody, Offset);
		else if (Under == EItoCraneStand::Arm)
			StepPad(State, Cody, bUpper, bGiveUp);
		else if (Under == EItoCraneStand::Roof)
			StepLeap(State, Cody, Offset, Value, bLower, bGiveUp && bLower, true);
		else if (Under == EItoCraneStand::Balcony)
			StepLeap(State, Cody, Offset, Value, bUpper && !bGiveUp, bGiveUp && bLower, false);
		else
			StepStart(State, Cody, Offset, Value, bUpper, bGiveUp && bUpper);
	}

	void StepStart(UItoCraneState State, AHazePlayerCharacter Cody, FVector Offset, float Value, bool bPlaced, bool bAssist)
	{
		const FVector Start = ItoCrane::SpotOf(EItoCraneStand::Ground, Value);
		const float Left = ItoCrane::RingLeft(Offset, Start);
		if (Left > SpotArrive)
		{
			SetStep(State, Cody, "Approaching Crane", "to the foot of the tower's wall");
			WalkTo(State, Cody, AtOffset(State, ItoCrane::RingWay(Offset, Start)), AtOffset(State, Start), "to the foot of the climb", SpotArrive * 0.5f, Left);
			return;
		}
		if (bAssist)
		{
			PlaceOn(State, Cody, EItoCraneStand::Balcony, "the jumps between the walls kept failing");
			return;
		}
		State.Goal = AtOffset(State, ItoCrane::WallGoal(EItoCraneWall::Tower, Value, Offset.Z));
		if (!bPlaced)
		{
			WaitOn(State, Cody, "the hanging wall has to face the tower");
			return;
		}
		JumpTo(State, Cody, State.Goal, false, "into the tower's wall");
	}

	// Off the balcony onto the hanging wall, or off the roof onto the crane's arm.
	void StepLeap(UItoCraneState State, AHazePlayerCharacter Cody, FVector Offset, float Value, bool bPlaced, bool bAssist, bool bOntoArm)
	{
		if (bAssist)
		{
			PlaceOn(State, Cody, ItoCrane::NextStand(Under), "the leap from " + ItoCrane::StandName(Under) + " kept failing");
			return;
		}
		const FVector Edge = bPlaced ? ItoCrane::TakeOff(Under, Value) : ItoCrane::SpotOf(Under, Value);
		const float Left = FVector(Edge.X - Offset.X, Edge.Y - Offset.Y, 0.f).Size();
		if (Left > SpotArrive)
		{
			SetStep(State, Cody, bPlaced ? "Climbing" : "Waiting for Wall", "on " + ItoCrane::StandName(Under));
			WalkTo(State, Cody, AtOffset(State, Edge), AtOffset(State, Edge), bPlaced ? "to the edge" : "to a safe place", SpotArrive * 0.5f, Left);
			return;
		}
		if (!bPlaced || StoodFor < LandSettle)
		{
			WaitOn(State, Cody, bOntoArm || State.Tries >= ItoCrane::TriesBeforePlacing ? "the hanging wall has to face the house" : "the hanging wall has to face the tower");
			return;
		}
		if (bOntoArm)
			JumpTo(State, Cody, AtOffset(State, ItoCrane::Polar(ItoCrane::ArmBearing(Value), ItoCrane::ArmLanding, ItoCrane::ArmHeight)), true, "onto the crane's arm");
		else
			JumpTo(State, Cody, AtOffset(State, ItoCrane::WallGoal(EItoCraneWall::Crane, Value, Offset.Z)), false, "onto the hanging wall");
	}

	void WaitOn(UItoCraneState State, AHazePlayerCharacter Cody, FString Why)
	{
		ItoCompanionMove::Release(MoveOwner, Why);
		SetStep(State, Cody, "Waiting for Wall", Why);
	}

	void JumpTo(UItoCraneState State, AHazePlayerCharacter Cody, FVector Goal, bool bDouble, FString Why)
	{
		const float Now = Time::GetGameTimeSeconds();
		State.Goal = Goal;
		SetStep(State, Cody, "Climbing", Why);
		ItoCompanionMove::MoveToward(MoveOwner, "jump " + Why, Goal, false, SpotArrive);
		if (Now - JumpedAt < JumpEvery)
			return;
		JumpedAt = Now;
		State.JumpedFrom = State.Stand;
		ItoCompanionMove::Jump(MoveOwner, bDouble, Why);
	}

	// The original boost: the red pad under red Cody, charged and released by the same button a player holds.
	void StepPad(UItoCraneState State, AHazePlayerCharacter Cody, bool bPlaced, bool bGiveUp)
	{
		const float Now = Time::GetGameTimeSeconds();
		const FVector Pad = State.Pad.ActorLocation;
		const float Left = FVector(Pad.X - Cody.ActorLocation.X, Pad.Y - Cody.ActorLocation.Y, 0.f).Size();
		if (Left > SpotArrive)
		{
			Unaim(Cody);
			SetStep(State, Cody, "Climbing", "to the launch pad on the crane's arm");
			WalkTo(State, Cody, Pad, Pad, "to the launch pad", SpotArrive * 0.5f, Left);
			return;
		}
		if (!bPlaced)
		{
			Unaim(Cody);
			WaitOn(State, Cody, "the crane's arm has to point at the tower");
			return;
		}
		if (bGiveUp)
		{
			PlaceOn(State, Cody, EItoCraneStand::Tower, "the launch kept missing the tower");
			return;
		}
		SetStep(State, Cody, "Magnetic Launch", "charges the launch pad");
		ItoCompanionMove::MoveToward(MoveOwner, "on the launch pad", Pad, false, SpotArrive);
		if (!bAimed)
		{
			UMagneticPerchAndBoostComponent Magnet = State.Pad.MagneticCompCody;
			Magnet.Polarity = State.Pad.Polarity;
			Cody.SetPreActivatePoint(Magnet, this);
			bAimed = true;
			AimedAt = Now;
			PressedAt = -100.f;
		}
		if (Now - AimedAt < AimTime || Now - PressedAt < PressEvery)
			return;
		if (PressedAt > 0.f)
		{
			State.Tries += 1;
			State.LastMove = "try " + State.Tries + " on the launch pad: it did not fire";
			ItoLog::Info("Crane", State.LastMove);
		}
		PressedAt = Now;
		ItoCompanionMove::Press(MoveOwner, ActionNames::PrimaryLevelAbility, PressTime);
	}

	void Unaim(AHazePlayerCharacter Character)
	{
		if (!bAimed)
			return;
		bAimed = false;
		Character.RemovePreActivatePoint(this);
	}

	void StepTower(UItoCraneState State, AHazePlayerCharacter Cody, FVector Offset)
	{
		if (State.Tries >= ItoCrane::TriesBeforePlacing)
		{
			PlaceOn(State, Cody, EItoCraneStand::Deck, "the way up the ramps kept failing");
			return;
		}
		if (WayIndex < 0)
			WayIndex = NearestPoint(Offset);
		FVector Point = ItoCrane::TowerPoint(WayIndex);
		float Left = FVector(Point.X - Offset.X, Point.Y - Offset.Y, 0.f).Size();
		if (Left < PointArrive && FMath::Abs(Point.Z - Offset.Z) < PointHeight && WayIndex < ItoCrane::TowerPoints - 1)
		{
			WayIndex += 1;
			Point = ItoCrane::TowerPoint(WayIndex);
			Left = FVector(Point.X - Offset.X, Point.Y - Offset.Y, 0.f).Size();
		}
		SetStep(State, Cody, "Reaching Bell", "up the tower's ramps");
		WalkTo(State, Cody, AtOffset(State, Point), AtOffset(State, Point), "to point " + (WayIndex + 1) + " of the ramps", PointArrive * 0.5f, Left);
	}

	int NearestPoint(FVector Offset) const
	{
		int Best = 0;
		for (int Index = 1; Index < ItoCrane::TowerPoints; ++Index)
		{
			if (ItoCrane::TowerPoint(Index).Distance(Offset) < ItoCrane::TowerPoint(Best).Distance(Offset))
				Best = Index;
		}
		return Best;
	}

	// The clapper is pulled and let go like a player does; from the deck's other side when it does not answer.
	void StepBell(UItoCraneState State, AHazePlayerCharacter Cody, FVector Offset)
	{
		const float Now = Time::GetGameTimeSeconds();
		const FVector Spot = BellPulls % 4 < 2 ? ItoCrane::SpotOf(EItoCraneStand::Deck, 0.f) : ItoCrane::SecondBellSpot();
		const float Left = FVector(Spot.X - Offset.X, Spot.Y - Offset.Y, 0.f).Size();
		SetStep(State, Cody, "Reaching Bell", "pulls the clapper of " + State.Bell.Name.ToString());
		if (Left > PointArrive)
		{
			BellSince = -100.f;
			WalkTo(State, Cody, AtOffset(State, Spot), AtOffset(State, Spot), "to the bell", PointArrive * 0.5f, Left);
			return;
		}
		ItoCompanionMove::Release(MoveOwner, "at the bell");
		State.Goal = State.Clapper.WorldLocation;
		if (BellSince < 0.f)
			BellSince = Now;
		if (Now - BellSince < BellPull)
		{
			ItoMagnetCoop::Want(Cody, State.Clapper);
			return;
		}
		if (ItoSnowGlobe::MagnetOf(Cody) == State.Bell)
			ItoAssist::RequestLetGo(Cody);
		if (Now - BellSince < BellPull + BellPause)
			return;
		BellPulls += 1;
		BellSince = -100.f;
		State.LastMove = "pull " + BellPulls + " on the clapper";
	}

	// ------------------------------------------------------------------ movement

	void WalkTo(UItoCraneState State, AHazePlayerCharacter Character, FVector Next, FVector Final, FString Purpose, float Arrive, float Left)
	{
		const float Now = Time::GetGameTimeSeconds();
		State.Goal = Next;
		const bool bResumed = Now - WalkedAt > LandSettle;
		WalkedAt = Now;
		if (bResumed || Purpose != WalkPurpose || Left < BestLeft - Progress)
		{
			WalkPurpose = Purpose;
			BestLeft = Left;
			ProgressAt = Now;
		}
		if (Now - ProgressAt > PlaceAfter)
		{
			ProgressAt = Now;
			Place(State, Character, Final, State.Crane.ActorLocation, "no way " + Purpose);
			return;
		}
		ItoCompanionMove::MoveToward(MoveOwner, Purpose, Next, Left > SprintOver, Arrive, 1.f, Left);
		if (Now - ProgressAt < JumpAfter || Now - JumpedAt < JumpEvery)
			return;
		JumpedAt = Now;
		ItoCompanionMove::Jump(MoveOwner, false, "over what stops it on the way " + Purpose);
	}

	bool PlaceOn(UItoCraneState State, AHazePlayerCharacter Cody, EItoCraneStand Stand, FString Why)
	{
		if (!Place(State, Cody, AtOffset(State, ItoCrane::SpotOf(Stand, State.Rotor.Rotation.Value)), State.Crane.ActorLocation, ItoCrane::StandName(Stand) + ", " + Why))
			return false;
		State.Stand = Stand;
		return true;
	}

	// The last resort, and only onto a stand of the climb itself: never next to the human, never past the human's own part.
	bool Place(UItoCraneState State, AHazePlayerCharacter Character, FVector Spot, FVector Toward, FString Why)
	{
		const float Now = Time::GetGameTimeSeconds();
		if (Now - PlacedAt < PlaceRetry)
			return false;
		PlacedAt = Now;
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Player.OtherPlayer);
		FHitResult Floor;
		if (!System::LineTraceSingle(Spot + FVector::UpVector * 250.f, Spot - FVector::UpVector * 450.f, ETraceTypeQuery::Visibility, false, Ignore,
			EDrawDebugTrace::None, Floor, true) || !Floor.bBlockingHit || Floor.ImpactNormal.Z < ItoRecall::WalkableNormal)
		{
			State.LastRecovery = "no floor at " + ItoLog::Location(Spot) + " (" + Why + ")";
			ItoLog::Limited("crane:floor", 10.f, "Crane", State.LastRecovery);
			return false;
		}
		FString Refusal;
		if (!ItoAuthority::AllowsCompanionAt("Crane", Floor.ImpactPoint, Refusal))
			return false;
		ItoCompanionMove::Release(MoveOwner, Why);
		const FVector Facing = Math::ConstrainVectorToPlane(Toward - Spot, FVector::UpVector).GetSafeNormal();
		Character.TeleportActor(Floor.ImpactPoint, Facing.Rotation());
		UHazeMovementComponent::Get(Character).StopMovement();
		Character.CleanupCurrentMovementTrail();
		Character.MeshOffsetComponent.ResetRotationWithTime(0.f);
		ItoLog::MarkTeleport(Character);
		StoodFor = 0.f;
		WayIndex = -1;
		State.JumpedFrom = EItoCraneStand::Unknown;
		State.LastRecovery = ItoLog::PlayerName(Character) + " placed on " + ItoLog::Location(Floor.ImpactPoint) + ": " + Why;
		ItoAuthority::NoteRecovery(State.LastRecovery);
		ItoLog::Info("Crane", State.LastRecovery);
		return true;
	}

	void SetSlowSlide(AHazePlayerCharacter Character, bool bSlow)
	{
		if (bSlow == bSlowSlide)
			return;
		bSlowSlide = bSlow;
		if (bSlow)
			Character.ApplySettings(ItoCraneSlideSettings, this);
		else
			Character.ClearSettingsByInstigator(this);
	}
}