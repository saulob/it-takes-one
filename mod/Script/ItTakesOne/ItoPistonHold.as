import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoMechanisms;
import ItTakesOne.ItoContext;
import Vino.Buttons.GroundPoundButton;
import Vino.PlayerHealth.PlayerHealthStatics;
import Cake.LevelSpecific.Shed.Vacuum.PistonLauncher;
import Cake.LevelSpecific.Shed.Vacuum.VacuumHoseActor;

class UItoPistonHoldState : UObjectTickable
{
	APistonLauncher Piston;
	bool bTracking = false;
	AGroundPoundButton Button;
	AVacuumHoseActor Hose;
	bool bHoseFrontBlows = false;
	float RequestedAt = -100.f;
	float HeldAt = -1.f;
	AVacuumHoseActor RideRequest;
	bool bRideActive = false;
	bool bCrossed = false;
	float RideEndedAt = -100.f;
	int Rides = 0;
	float FarTime = 0.f;
};

namespace UItoPistonHoldState
{
	UItoPistonHoldState Get()
	{
		return Cast<UItoPistonHoldState>(Game::GetSingleton(UItoPistonHoldState::StaticClass()));
	}
};

namespace ItoPistonHold
{
	const float LiftHeight = 800.f;
	const float ActivationWindow = 3.f;
	const float IntakeReach = 2000.f;
	const float IntakeHeight = 600.f;
	const float RideRetryDelay = 3.f;
	const float LeaveDistance = 9000.f;
	const float LeaveTime = 10.f;
	const float RideReach = 4000.f;
	const float MaxLowering = 300.f;
	const float HeightStep = 5.f;
	const float SuctionClearance = 30.f;

	bool IsHeld(APistonLauncher Piston)
	{
		return Piston != nullptr && Piston.bItoHoldRaised;
	}

	APistonLauncher Active()
	{
		UItoPistonHoldState State = UItoPistonHoldState::Get();
		return State != nullptr ? State.Piston : nullptr;
	}

	AVacuumHoseActor RideHose()
	{
		UItoPistonHoldState State = UItoPistonHoldState::Get();
		return State != nullptr && State.Piston != nullptr ? State.Hose : nullptr;
	}

	// The ride hose while its crossing is still open and the human is at the piston.
	AVacuumHoseActor OpenRideHose(AHazePlayerCharacter Human)
	{
		UItoPistonHoldState State = UItoPistonHoldState::Get();
		if (State == nullptr || State.Piston == nullptr || State.Hose == nullptr || State.bCrossed || Human == nullptr)
			return nullptr;
		return Human.ActorLocation.Distance(State.Piston.ActorLocation) <= RideReach ? State.Hose : nullptr;
	}

	AVacuumHoseActor TakeRideRequest()
	{
		UItoPistonHoldState State = UItoPistonHoldState::Get();
		if (State == nullptr || State.RideRequest == nullptr)
			return nullptr;
		AVacuumHoseActor Request = State.RideRequest;
		State.RideRequest = nullptr;
		return Request;
	}

	bool HasRideRequest()
	{
		UItoPistonHoldState State = UItoPistonHoldState::Get();
		return State != nullptr && State.RideRequest != nullptr;
	}

	void RideStarted(AVacuumHoseActor Hose, FString How)
	{
		UItoPistonHoldState State = UItoPistonHoldState::Get();
		if (State == nullptr || Hose != State.Hose)
			return;
		State.bRideActive = true;
		State.Rides += 1;
		ItoContext::SetHose("companion holds the exhaust of " + Hose.Name.ToString() + " (" + How + ")");
		ItoLog::Info("Piston", "ride " + State.Rides + " on " + Hose.Name.ToString() + " started: " + How);
	}

	void RideRefused(AVacuumHoseActor Hose, FString Reason)
	{
		UItoPistonHoldState State = UItoPistonHoldState::Get();
		if (State == nullptr || Hose != State.Hose)
			return;
		State.bRideActive = false;
		State.RideEndedAt = Time::GetRealTimeSeconds();
		ItoContext::SetHose("ride refused: " + Reason);
		ItoContext::NoteRejection(Hose.Name.ToString(), Reason);
		ItoLog::Warning("Piston", "ride on " + Hose.Name.ToString() + " refused: " + Reason);
	}

	void RideFinished(AVacuumHoseActor Hose, FString Outcome, bool bCrossed)
	{
		UItoPistonHoldState State = UItoPistonHoldState::Get();
		if (State == nullptr || Hose != State.Hose || !State.bRideActive)
			return;
		State.bRideActive = false;
		State.RideEndedAt = Time::GetRealTimeSeconds();
		State.bCrossed = State.bCrossed || bCrossed;
		ItoContext::SetHose("released: " + Outcome);
		ItoContext::SetCrossing(bCrossed ? "crossed: " + Outcome : "not crossed: " + Outcome);
		ItoLog::Info("Piston", "ride on " + Hose.Name.ToString() + " ended (" + (bCrossed ? "crossing confirmed" : "no crossing") + "): " + Outcome
			+ "; the companion released the hose and follows again");
	}

	// The hose the raised piston feeds: a catalog hose whose intake faces the piston top, nearest first. The catalog has no
	// piston-to-hose relation, so the level geometry decides it.
	AVacuumHoseActor ServedHose(APistonLauncher Piston, FString& OutEvidence)
	{
		const FVector Top = Piston.ActorLocation + FVector(0.f, 0.f, LiftHeight);
		TArray<AActor> Hoses;
		Gameplay::GetAllActorsOfClass(AVacuumHoseActor::StaticClass(), Hoses);
		AVacuumHoseActor Best;
		float BestDistance = IntakeReach;
		for (AActor Actor : Hoses)
		{
			AVacuumHoseActor Candidate = Cast<AVacuumHoseActor>(Actor);
			if (Candidate == nullptr || Candidate.bBossHose || Candidate.IsActorDisabled())
				continue;
			if (!ItoMechanisms::HasStages(ItoMechanisms::PackageOf(Candidate), Candidate.Name.ToString()))
				continue;
			const bool bFrontBlows = Candidate.FrontVacuumMode == EVacuumMode::Blow;
			const FVector Intake = bFrontBlows ? Candidate.BackEntrance.WorldLocation : Candidate.FrontEntrance.WorldLocation;
			if (FMath::Abs(Intake.Z - Top.Z) > IntakeHeight)
				continue;
			const float Distance = Intake.Distance(Top);
			if (Distance < BestDistance)
			{
				Best = Candidate;
				BestDistance = Distance;
				OutEvidence = "its intake is " + int(Distance) + " uu from the raised piston top, " + int(Intake.Z - Top.Z) + " uu above it";
			}
		}
		return Best;
	}

	float SegmentDistance(FVector Point, FVector Start, FVector End)
	{
		const FVector Segment = End - Start;
		const float LengthSquared = Segment.SizeSquared();
		const FVector FromStart = Point - Start;
		const float Alpha = LengthSquared > 0.f ? FMath::Clamp(FromStart.DotProduct(Segment) / LengthSquared, 0.f, 1.f) : 0.f;
		return Point.Distance(Start + Segment * Alpha);
	}

	// Highest piston height, at most the original top, where a human standing on the centre of the top stays outside the
	// intake's suction capsule: from there the human jumps into the suction instead of being pulled in while the companion
	// still aims the exhaust.
	float HoldHeight(APistonLauncher Piston, AVacuumHoseActor Hose, AHazePlayerCharacter Human, FString& OutEvidence)
	{
		if (Hose == nullptr || Human == nullptr)
		{
			OutEvidence = "no served hose or human; the original top is kept";
			return LiftHeight;
		}
		UCapsuleComponent Suction = Hose.FrontVacuumMode == EVacuumMode::Blow ? Hose.BackCapsule : Hose.FrontCapsule;
		const FVector Axis = Suction.UpVector * FMath::Max(Suction.ScaledCapsuleHalfHeight - Suction.ScaledCapsuleRadius, 0.f);
		const FVector AxisStart = Suction.WorldLocation - Axis;
		const FVector AxisEnd = Suction.WorldLocation + Axis;
		const float HumanRadius = Human.CapsuleComponent.ScaledCapsuleRadius;
		const float HumanHeight = Human.CapsuleComponent.ScaledCapsuleHalfHeight * 2.f;
		const float Needed = Suction.ScaledCapsuleRadius + HumanRadius + SuctionClearance;
		float Gap = 0.f;
		for (float Height = LiftHeight; Height >= LiftHeight - MaxLowering; Height -= HeightStep)
		{
			const FVector Feet = Piston.ActorLocation + FVector(0.f, 0.f, Height);
			Gap = BIG_NUMBER;
			for (int Sample = 0; Sample <= 8; ++Sample)
			{
				const FVector Point = Feet + FVector(0.f, 0.f, HumanRadius + (HumanHeight - 2.f * HumanRadius) * Sample / 8.f);
				Gap = FMath::Min(Gap, SegmentDistance(Point, AxisStart, AxisEnd));
			}
			if (Gap >= Needed)
			{
				OutEvidence = "a " + int(HumanHeight) + " uu tall human on the top at height " + int(Height) + " is " + int(Gap) + " uu from the suction axis of "
					+ Hose.Name.ToString() + " (needs " + int(Needed) + ": suction radius " + int(Suction.ScaledCapsuleRadius) + ", human radius " + int(HumanRadius)
					+ ", clearance " + int(SuctionClearance) + "); at " + int(LiftHeight) + " the original top " + (Height < LiftHeight ? "is inside the suction" : "is already clear");
				return Height;
			}
		}
		OutEvidence = "the suction of " + Hose.Name.ToString() + " reaches the human even " + int(MaxLowering) + " uu below the top (gap " + int(Gap) + " of "
			+ int(Needed) + " uu); the original top is kept";
		return LiftHeight;
	}

	bool IsReversed(AVacuumHoseActor Hose, bool bFrontBlowsAtStart)
	{
		return (Hose.FrontVacuumMode == EVacuumMode::Blow) != bFrontBlowsAtStart;
	}

	void Release(UItoPistonHoldState State, FString Why)
	{
		if (State.Piston != nullptr)
		{
			const bool bWasHeld = State.Piston.bItoHeld;
			const bool bRising = State.Piston.bItoStoppedRising;
			State.Piston.ItoReleaseHold();
			ItoLog::Info("Piston", State.Piston.Name.ToString() + " hold released (" + Why + "); " + (!bWasHeld ? "it was not held up yet"
				: bRising ? "its original rise plays backwards to the bottom" : "it finishes its original descent"));
		}
		State.Piston = nullptr;
		State.bTracking = false;
		State.Button = nullptr;
		State.Hose = nullptr;
		State.RideRequest = nullptr;
		State.bRideActive = false;
		State.bCrossed = false;
		State.HeldAt = -1.f;
		State.FarTime = 0.f;
		ItoContext::SetPiston(nullptr, "");
		ItoContext::SetHose("");
	}

	APistonLauncher PistonActivatedBy(AGroundPoundButton Button, FString& OutMethod)
	{
		UItoMechanismCatalogState Catalog = ItoMechanisms::Catalog();
		if (Catalog == nullptr)
			return nullptr;
		const FString Level = ItoMechanisms::PackageOf(Button);
		for (const FItoButtonActionRow& Row : Catalog.Actions)
		{
			if (Row.Level != Level || Row.Button != Button.Name.ToString() || Row.Method != "ActivatePiston")
				continue;
			APistonLauncher Piston = Cast<APistonLauncher>(ItoMechanisms::LevelActor(Button, Row.Target));
			if (Piston != nullptr)
			{
				OutMethod = Row.Method;
				return Piston;
			}
		}
		return nullptr;
	}
}

// Solo: a piston launcher activated by the human's own ground pound stays up while its puzzle is active, and the companion
// takes the exhaust of the hose the piston feeds. The piston rises through its original timeline; the hold only stops that
// timeline at the hold height and lets the timeline bring it down when released.
class UItoPistonHoldCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::GamePlay;

	AHazePlayerCharacter Player;
	int SeenInteraction = 0;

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
		UItoContextState Context = UItoContextState::Get();
		SeenInteraction = Context != nullptr ? Context.InteractionSerial : 0;
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		UItoPistonHoldState State = UItoPistonHoldState::Get();
		if (State != nullptr && State.Piston != nullptr && !ItoSolo::IsSessionActive())
			ItoPistonHold::Release(State, "the solo session ended; original behaviour restored");
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UItoPistonHoldState State = UItoPistonHoldState::Get();
		if (State == nullptr)
			return;
		CheckActivation(State);
		if (State.Piston == nullptr)
		{
			if (State.bTracking)
				ItoPistonHold::Release(State, "the piston unloaded with its level");
			return;
		}
		if (State.Piston.IsActorDisabled())
		{
			ItoPistonHold::Release(State, "the piston was disabled by its level");
			return;
		}
		UpdateHold(State);
		if (State.Piston != nullptr)
			UpdateRide(State, DeltaTime);
	}

	void CheckActivation(UItoPistonHoldState State)
	{
		UItoContextState Context = UItoContextState::Get();
		if (Context == nullptr || Context.InteractionSerial == SeenInteraction)
			return;
		SeenInteraction = Context.InteractionSerial;
		AGroundPoundButton Button = Cast<AGroundPoundButton>(Context.Interaction);
		if (Button == nullptr || Context.InteractionKind != "ground pound" || Time::GetRealTimeSeconds() - Context.InteractionTime > ItoPistonHold::ActivationWindow)
			return;
		FString Method = "";
		APistonLauncher Piston = ItoPistonHold::PistonActivatedBy(Button, Method);
		if (Piston == nullptr || !ItoSolo::ShouldAdapt(Piston, "PistonHold"))
			return;
		if (State.Piston == Piston)
		{
			ItoLog::Info("Piston", "red button " + Button.Name.ToString() + " pounded again by the human; " + Piston.Name.ToString() + " is already "
				+ (Piston.bItoHeld ? "held raised" : "rising"));
			return;
		}
		if (State.Piston != nullptr)
			ItoPistonHold::Release(State, "the human activated another piston");
		FString Evidence = "";
		FString HeightEvidence = "";
		State.Piston = Piston;
		State.bTracking = true;
		State.Button = Button;
		State.Hose = ItoPistonHold::ServedHose(Piston, Evidence);
		State.bHoseFrontBlows = State.Hose != nullptr && State.Hose.FrontVacuumMode == EVacuumMode::Blow;
		State.RequestedAt = Time::GetRealTimeSeconds();
		State.HeldAt = -1.f;
		State.bCrossed = false;
		State.bRideActive = false;
		State.RideEndedAt = -100.f;
		const float Height = ItoPistonHold::HoldHeight(Piston, State.Hose, Player, HeightEvidence);
		Piston.ItoRequestHold(Height);
		ItoContext::SetPiston(Piston, "rising (original timeline) to " + int(Height));
		ItoLog::Info("Piston", "legitimate activation: the human pounded red button " + Button.Name.ToString() + ", whose events call " + Method + " on "
			+ Piston.Name.ToString() + " (catalog); height " + int(Piston.ItoHeight()) + ", timeline playing " + ItoLog::YesNo(Piston.LaunchTimeLike.IsPlaying())
			+ "; served hose: " + (State.Hose != nullptr ? State.Hose.Name.ToString() + ", " + Evidence : "none found"));
		ItoLog::Info("Piston", Piston.Name.ToString() + " hold height " + int(Height) + " (original top " + int(ItoPistonHold::LiftHeight) + "): " + HeightEvidence);
		RequestRide(State, "the red button was pounded");
	}

	void UpdateHold(UItoPistonHoldState State)
	{
		APistonLauncher Piston = State.Piston;
		if (Piston.ItoHoldIfRaised())
		{
			State.HeldAt = Time::GetRealTimeSeconds();
			ItoContext::SetPiston(Piston, "held raised at " + int(Piston.ItoHeight()));
			ItoLog::Info("Piston", Piston.Name.ToString() + " rose for " + int((State.HeldAt - State.RequestedAt) * 1000.f) + " ms and is held raised at height "
				+ int(Piston.ItoHeight()) + " (original timeline stopped " + (Piston.bItoStoppedRising ? "during its rise" : "on its plateau") + "; collision unchanged)");
		}
		else if (!Piston.bItoHeld && !Piston.LaunchTimeLike.IsPlaying() && Time::GetRealTimeSeconds() - State.RequestedAt > ItoPistonHold::ActivationWindow)
		{
			ItoLog::Warning("Piston", Piston.Name.ToString() + " did not rise after the ground pound (height " + int(Piston.ItoHeight()) + "); nothing is held");
			ItoPistonHold::Release(State, "the piston was not activated");
			return;
		}
		if (State.Hose != nullptr && ItoPistonHold::IsReversed(State.Hose, State.bHoseFrontBlows))
		{
			ItoLog::Info("Piston", State.Hose.Name.ToString() + " was reversed by the next stage: the piston launcher puzzle is done");
			ItoContext::NoteCompleted("Piston Launcher (" + State.Hose.Name.ToString() + " reversed)");
			ItoPistonHold::Release(State, "puzzle progressed");
			return;
		}
		const float Distance = Player.ActorLocation.Distance(Piston.ActorLocation);
		State.FarTime = Distance > ItoPistonHold::LeaveDistance ? State.FarTime + Time::GetGlobalWorldDeltaSeconds() : 0.f;
		if (State.FarTime > ItoPistonHold::LeaveTime)
			ItoPistonHold::Release(State, "the human left the puzzle, " + int(Distance) + " uu away");
	}

	// Re-requested after a failed ride, a respawn or a fall, while the piston is held and the stage is still open.
	void UpdateRide(UItoPistonHoldState State, float DeltaTime)
	{
		if (State.Hose == nullptr || State.bRideActive || State.RideRequest != nullptr || State.bCrossed)
			return;
		if (Time::GetRealTimeSeconds() - State.RideEndedAt < ItoPistonHold::RideRetryDelay || IsPlayerDead(Player))
			return;
		if (Player.ActorLocation.Distance(State.Piston.ActorLocation) > ItoPistonHold::RideReach)
			return;
		RequestRide(State, State.Rides == 0 ? "the piston is up" : "the human is back at the piston after ride " + State.Rides);
	}

	void RequestRide(UItoPistonHoldState State, FString Why)
	{
		if (State.Hose == nullptr)
		{
			ItoContext::SetHose("no served hose");
			return;
		}
		if (!ItoConfig::IsOn(ItoConfig::AutoCompanion))
		{
			ItoContext::SetHose("Automatic Companion is off");
			ItoLog::Limited("piston:ride:auto", 30.f, "Piston", "the companion does not take " + State.Hose.Name.ToString() + ": Automatic Companion is off");
			State.RideEndedAt = Time::GetRealTimeSeconds() + 30.f;
			return;
		}
		State.RideRequest = State.Hose;
		ItoContext::SetHose("requested (" + Why + ")");
		ItoLog::Info("Piston", "companion asked to take the exhaust of " + State.Hose.Name.ToString() + ": " + Why);
	}
}
