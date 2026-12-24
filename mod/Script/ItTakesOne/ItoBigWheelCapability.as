import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoStation;
import ItTakesOne.ItoRecall;
import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoSnowGlobe;
import ItTakesOne.ItoMagnetCoop;
import ItTakesOne.ItoCrane;
import ItTakesOne.ItoPerch;
import ItTakesOne.ItoBigWheel;
import ItTakesOne.ItoStageCapability;
import Cake.LevelSpecific.SnowGlobe.Magnetic.Magnets.MagneticPlayerComponent;

// Follows the big wheel from the first perch or lever pull until both characters stand on the upper deck. With Automatic Companion
// on the companion turns the wheel for a human on it and boards it when the human turns.
class UItoBigWheelCapability : UItoStageCapability
{
	const float LeaveReach = 4500.f;
	const float LeaveTime = 6.f;
	const float StandArrive = 90.f;
	const float StandSlack = 160.f;
	const float PullStall = 4.f;
	const float ExitRest = 0.6f;
	const float LeftPadReach = 450.f;
	const float LeftPadFor = 1.5f;
	const float FlySpeed = 800.f;
	const float FlyHeight = 2200.f;
	const int TriesBeforePlacing = 4;

	float AwayFor = 0.f;
	float OffPadFor = 0.f;
	float ReadyFor = 0.f;
	float PullSince = -100.f;
	int Tries = 0;
	bool bLaunched = false;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
		MoveOwner = "BigWheel";
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		AwayFor = 0.f;
		OffPadFor = 0.f;
		ReadyFor = 0.f;
		PressedAt = -100.f;
		PullSince = -100.f;
		Tries = 0;
		bLaunched = false;
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		ItoCompanionMove::Release(MoveOwner, "the human switched characters");
		Unaim();
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UItoBigWheelState State = UItoBigWheelState::Get();
		AHazePlayerCharacter Companion = Player.OtherPlayer;
		if (State == nullptr || Companion == nullptr)
			return;
		if (!ItoBigWheel::Resolve(State))
		{
			End(State, Companion, "the wheel was unloaded", false, false);
			return;
		}
		if (Game::IsInLoadingScreen() || Player.bIsControlledByCutscene || Companion.bIsControlledByCutscene)
		{
			End(State, Companion, "a cutscene or a level load", false, false);
			return;
		}
		State.May = PlaceNow(State, Game::GetMay(), State.May);
		State.Cody = PlaceNow(State, Game::GetCody(), State.Cody);
		if (!Engaged(State, Companion, DeltaTime))
			return;
		ItoAssist::NoteSeparation(State.Wheel, "big wheel");
		const EItoWheelPlace HumanAt = PlaceIn(State, Player);
		const EItoWheelPlace CompanionAt = PlaceIn(State, Companion);
		State.bCompanionOperates = ItoBigWheel::CompanionOperates(HumanAt, CompanionAt, ItoBigWheel::LeverNear(State, Player) != nullptr);
		ItoAssist::HoldPosition(Companion, State.Wheel, State.bCompanionOperates ? "turns the big wheel for " + ItoLog::PlayerName(Player) : "crosses by the big wheel",
			false, ItoStation::SeparatedKind);
		ItoPerch::Hold(Companion);
		State.bTurning = false;
		if (!ItoCoopTask::Ready(Player) || !ItoCoopTask::Ready(Companion))
		{
			ItoCompanionMove::Release(MoveOwner, "a character is dead or respawning");
			Unaim();
			return;
		}
		if (!ItoConfig::IsOn(ItoConfig::AutoCompanion) && !State.bAssisted)
		{
			ItoCompanionMove::Release(MoveOwner, "Automatic Companion is off");
			Unaim();
			return;
		}
		if (State.bCompanionOperates)
			StepOperator(State, Companion, HumanAt, CompanionAt, DeltaTime);
		else
			StepPassenger(State, Companion, CompanionAt, DeltaTime);
	}

	// ------------------------------------------------------------------ the puzzle

	EItoWheelPlace PlaceIn(UItoBigWheelState State, AHazePlayerCharacter Character) const
	{
		return Character.IsMay() ? State.May : State.Cody;
	}

	EItoWheelPlace PlaceNow(UItoBigWheelState State, AHazePlayerCharacter Character, EItoWheelPlace Before) const
	{
		return ItoBigWheel::PlaceOf(ItoBigWheel::WheelPad(State, Character) != nullptr, IsStanding(Character), Character.ActorLocation - State.Wheel.ActorLocation, Before);
	}

	bool IsTriggered(UItoBigWheelState State) const
	{
		AActor Held = ItoSnowGlobe::MagnetOf(Player);
		return State.May == EItoWheelPlace::Perched || State.Cody == EItoWheelPlace::Perched || (Held != nullptr && (Held == State.LowerLever || Held == State.UpperLever));
	}

	bool Engaged(UItoBigWheelState State, AHazePlayerCharacter Companion, float DeltaTime)
	{
		const bool bTriggered = IsTriggered(State);
		const bool bBothUp = State.May == EItoWheelPlace::Upper && State.Cody == EItoWheelPlace::Upper;
		if (!bTriggered || ItoAssist::PendingAssist() != 0)
			State.bDismissed = false;
		if (!State.bEngaged)
		{
			if (!bTriggered || State.bDismissed || bBothUp || !ItoSolo::ShouldAdapt(State.Wheel, "BigWheel"))
				return false;
			State.bEngaged = true;
			State.bComplete = false;
			AwayFor = 0.f;
			Tries = 0;
			bLaunched = false;
			ItoLog::Info("BigWheel", "the crossing starts: May " + ItoBigWheel::PlaceName(State.May) + ", Cody " + ItoBigWheel::PlaceName(State.Cody));
		}
		if (bBothUp)
		{
			End(State, Companion, "both stand on the upper deck", true, false);
			return false;
		}
		if (ItoRecall::IsPending())
		{
			End(State, Companion, "the companion command called it off", false, true);
			return false;
		}
		const bool bAway = IsStanding(Player) && FlatDistance(Player.ActorLocation, State.Wheel.ActorLocation) > LeaveReach;
		AwayFor = bAway ? AwayFor + DeltaTime : 0.f;
		if (AwayFor > LeaveTime)
		{
			End(State, Companion, "the human left the wheel", false, true);
			return false;
		}
		if (ItoAssist::IsAssistWindowOpen())
			State.bAssisted = true;
		return true;
	}

	void End(UItoBigWheelState State, AHazePlayerCharacter Companion, FString Why, bool bComplete, bool bDismissed)
	{
		if (!State.bEngaged)
			return;
		State.bEngaged = false;
		State.bComplete = bComplete;
		State.bDismissed = bDismissed;
		State.bAssisted = false;
		State.bTurning = false;
		State.Outcome = Why;
		State.Step = "";
		ItoLog::Info("BigWheel", "the crossing ends: " + Why);
		ItoCompanionMove::Release(MoveOwner, Why);
		Unaim();
		AActor Held = ItoSnowGlobe::MagnetOf(Companion);
		if (Held != nullptr && (Held == State.LowerLever || Held == State.UpperLever))
			ItoAssist::RequestLetGo(Companion);
		ItoAssist::EndSeparation(State.Wheel, Why);
	}

	void SetStep(UItoBigWheelState State, AHazePlayerCharacter Companion, FString Step, FString Detail)
	{
		ItoAssist::NoteActivity(Step);
		if (State.Step == Step)
			return;
		State.Step = Step;
		ItoLog::Info("BigWheel", ItoLog::PlayerName(Companion) + ": " + Step + " (" + Detail + ")");
	}

	// ------------------------------------------------------------------ at the lever

	void StepOperator(UItoBigWheelState State, AHazePlayerCharacter Companion, EItoWheelPlace HumanAt, EItoWheelPlace CompanionAt, float DeltaTime)
	{
		Unaim();
		AMagnetBasePad Pad = ItoBigWheel::WheelPad(State, Player);
		const bool bPadRed = Pad != nullptr ? Pad == State.RedPad : FMath::Abs(ItoBigWheel::ErrorTo(State.Rotor.Rotation.Value, ItoBigWheel::RedTop)) < 90.f;
		AMagnetBasePad TopPad = bPadRed ? State.RedPad : State.BluePad;
		const bool bOffPad = HumanAt == EItoWheelPlace::Atop && IsStanding(Player) && Player.ActorLocation.Distance(TopPad.ActorLocation) > LeftPadReach;
		OffPadFor = bOffPad ? OffPadFor + DeltaTime : 0.f;
		State.Wanted = ItoBigWheel::WantedFor(HumanAt, Player.IsCody(), bPadRed, OffPadFor > LeftPadFor);
		AActor Lever = CompanionAt == EItoWheelPlace::Upper ? State.UpperLever : State.LowerLever;
		const float Value = State.Rotor.Rotation.Value;
		const float Speed = State.Rotor.Rotation.Velocity;
		const bool bHolds = ItoSnowGlobe::MagnetOf(Companion) == Lever;
		const float Rest = ItoBigWheel::Coasts(Value, Speed, State.Rotor.Rotation.Friction);
		if (FMath::Abs(ItoBigWheel::ErrorTo(Rest, State.Wanted)) < (bHolds ? ItoBigWheel::StopSlack : ItoBigWheel::PlacedSlack))
		{
			PullSince = -100.f;
			if (bHolds)
				ItoAssist::RequestLetGo(Companion);
			ItoCompanionMove::Release(MoveOwner, "the wheel is where the passenger needs it");
			SetStep(State, Companion, HumanAt == EItoWheelPlace::Below ? "Waiting for Partner" : "Holding Wheel", "the wheel stays at " + int(State.Wanted));
			return;
		}
		TurnWheel(State, Companion, Lever, Value, Speed, bHolds);
	}

	void TurnWheel(UItoBigWheelState State, AHazePlayerCharacter Companion, AActor Lever, float Value, float Speed, bool bHolds)
	{
		const float Now = Time::GetGameTimeSeconds();
		UMagnetGenericComponent Magnet = UMagnetGenericComponent::Get(Lever);
		UMagneticPlayerComponent Mine = UMagneticPlayerComponent::Get(Companion);
		if (Magnet == nullptr || Mine == nullptr)
			return;
		const float Arm = ItoCrane::BearingOf(Magnet.WorldLocation - Lever.ActorLocation);
		const float Bearing = ItoBigWheel::OperatorBearing(Arm, Value, State.Wanted, Magnet.HasOppositePolarity(Mine));
		const FVector Offset = Companion.ActorLocation - Lever.ActorLocation;
		const FVector Stand = ItoCrane::Polar(Bearing, ItoBigWheel::LeverStand, Offset.Z);
		const float Left = FlatDistance(Offset, Stand);
		State.Goal = Lever.ActorLocation + Stand;
		if (Left > (bHolds ? StandSlack : StandArrive))
		{
			if (bHolds && Left > StandSlack * 2.f)
				ItoAssist::RequestLetGo(Companion);
			PullSince = -100.f;
			SetStep(State, Companion, "Approaching Wheel", "to the lever's side that turns it to " + int(State.Wanted));
			const FVector Next = ItoStage::Around(Offset, Stand, ItoBigWheel::LeverStand);
			WalkTo(Companion, Lever.ActorLocation + Next, State.Goal, "to the wheel's lever", StandArrive * 0.5f, ItoStage::AroundLeft(Offset, Stand));
			return;
		}
		ItoCompanionMove::Release(MoveOwner, "at the wheel's lever");
		State.bTurning = true;
		SetStep(State, Companion, "Operating Wheel", "from " + int(Value) + " to " + int(State.Wanted));
		ItoMagnetCoop::Want(Companion, Magnet);
		if (PullSince < 0.f || FMath::Abs(Speed) > ItoBigWheel::PlacedSpeed)
			PullSince = Now;
		if (Now - PullSince < PullStall)
			return;
		PullSince = Now;
		Place(Companion, State.Goal, Lever.ActorLocation, "the wheel did not move from where it stood");
	}

	// ------------------------------------------------------------------ on the wheel

	void StepPassenger(UItoBigWheelState State, AHazePlayerCharacter Companion, EItoWheelPlace At, float DeltaTime)
	{
		const bool bRed = Companion.IsCody();
		State.Wanted = ItoBigWheel::WantedFor(At, bRed, !bRed, false);
		if (At == EItoWheelPlace::Upper)
		{
			StepGuest(State, Companion);
			return;
		}
		if (!IsStanding(Companion) && At == EItoWheelPlace::Atop)
		{
			StepFlight(State, Companion);
			return;
		}
		if (At == EItoWheelPlace::Perched)
			StepRide(State, Companion, DeltaTime);
		else if (At == EItoWheelPlace::Atop)
			StepLaunch(State, Companion);
		else
			StepBoard(State, Companion);
	}

	// Up first: the human turns the wheel for itself or is turned for, and the companion keeps the deck.
	void StepGuest(UItoBigWheelState State, AHazePlayerCharacter Companion)
	{
		Unaim();
		ItoCompanionMove::Release(MoveOwner, "on the upper deck");
		SetStep(State, Companion, "Waiting for Partner", "on the upper deck");
	}

	void StepBoard(UItoBigWheelState State, AHazePlayerCharacter Companion)
	{
		const FVector Spot = State.Wheel.ActorLocation + ItoBigWheel::BoardSpot();
		const float Left = FlatDistance(Companion.ActorLocation, Spot);
		State.Goal = Spot;
		bLaunched = false;
		if (Left > StandArrive)
		{
			Unaim();
			SetStep(State, Companion, "Approaching Wheel", "under its pads");
			WalkTo(Companion, Spot, Spot, "under the wheel", StandArrive * 0.5f, Left);
			return;
		}
		AMagnetBasePad Pad = ItoBigWheel::PerchPad(State, Companion);
		if (!ItoBigWheel::IsAt(State.Rotor.Rotation.Value, State.Rotor.Rotation.Velocity, State.Wanted, ItoBigWheel::BoardSlack))
		{
			Unaim();
			ItoCompanionMove::Release(MoveOwner, "its pad is not down here yet");
			SetStep(State, Companion, "Waiting for Wheel", "its pad has to come down");
			return;
		}
		SetStep(State, Companion, "Boarding Wheel", "takes " + ItoLog::Describe(Pad));
		ItoCompanionMove::MoveToward(MoveOwner, "under its pad", Companion.ActorLocation, false, StandArrive);
		if (UsePad(Companion, Pad, false))
			State.LastMove = ItoLog::PlayerName(Companion) + " takes its pad";
	}

	// Held through the whole turn; it steps off only onto a wheel that stands still with its pad on top.
	void StepRide(UItoBigWheelState State, AHazePlayerCharacter Companion, float DeltaTime)
	{
		Unaim();
		ItoCompanionMove::Release(MoveOwner, "on the wheel");
		const bool bTop = ItoBigWheel::IsAt(State.Rotor.Rotation.Value, State.Rotor.Rotation.Velocity, State.Wanted, ItoBigWheel::TopSlack);
		ReadyFor = bTop ? ReadyFor + DeltaTime : 0.f;
		SetStep(State, Companion, bTop ? "Waiting for Exit" : "Riding Wheel", "on " + ItoLog::Describe(ItoPerch::PadOf(Companion)));
		if (ReadyFor < ExitRest)
			return;
		ReadyFor = 0.f;
		PressedAt = -100.f;
		Tries = 0;
		ItoPerch::LeavePad(Companion);
	}

	// The pad it rode launches it as well, the way every pad of the campaign already serves a lone character.
	void StepLaunch(UItoBigWheelState State, AHazePlayerCharacter Companion)
	{
		const float Now = Time::GetGameTimeSeconds();
		AMagnetBasePad Pad = ItoBigWheel::PerchPad(State, Companion);
		const FVector Landing = State.Wheel.ActorLocation + ItoBigWheel::LandingSpot();
		State.Goal = Pad.ActorLocation;
		if (bLaunched)
		{
			bLaunched = false;
			Tries += 1;
		}
		if (Tries >= TriesBeforePlacing)
		{
			if (Place(Companion, Landing, State.UpperLever.ActorLocation, "the launch kept missing the upper deck"))
				Tries = 0;
			return;
		}
		if (!ItoBigWheel::IsAt(State.Rotor.Rotation.Value, State.Rotor.Rotation.Velocity, State.Wanted, ItoBigWheel::TopSlack))
		{
			Unaim();
			ItoCompanionMove::MoveToward(MoveOwner, "stays over its pad", Pad.ActorLocation, false, StandArrive);
			SetStep(State, Companion, "Waiting for Exit", "the wheel turned away under it");
			return;
		}
		const float Left = FlatDistance(Companion.ActorLocation, Pad.ActorLocation);
		if (Left > StandArrive)
		{
			Unaim();
			WalkTo(Companion, Pad.ActorLocation, Landing, "onto its pad", StandArrive * 0.5f, Left);
			return;
		}
		SetStep(State, Companion, "Magnetic Launch", "to the upper deck");
		ItoCompanionMove::MoveToward(MoveOwner, "on its pad", Pad.ActorLocation, false, StandArrive);
		if (PressedAt > 0.f && Now - PressedAt > PadPressEvery)
			Tries += 1;
		if (UsePad(Companion, Pad, true))
			State.LastMove = ItoLog::PlayerName(Companion) + " is launched by its pad";
	}

	void StepFlight(UItoBigWheelState State, AHazePlayerCharacter Companion)
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Companion);
		const FVector Landing = State.Wheel.ActorLocation + ItoBigWheel::LandingSpot();
		const bool bFlies = Movement.Velocity.Z > FlySpeed || Companion.ActorLocation.Z - State.Wheel.ActorLocation.Z > FlyHeight;
		if (!bFlies)
			return;
		Unaim();
		bLaunched = true;
		State.Goal = Landing;
		SetStep(State, Companion, "Disembarking", "flies to the upper deck");
		ItoCompanionMove::Glide(MoveOwner, "to the upper deck", Landing);
	}
}
