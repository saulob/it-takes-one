import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoMechanisms;
import ItTakesOne.ItoContext;
import Vino.Buttons.GroundPoundButton;
import Vino.Movement.Components.MovementComponent;
import Vino.Movement.Jump.CharacterJumpSettings;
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
	float RideHeight = 0.f;
	float ClimbHeight = 0.f;
	float FloorZ = 0.f;
	float JumpReach = 0.f;
	float DoubleJumpReach = 0.f;
	bool bBoarded = false;
	float OnTopTime = 0.f;
	float OffTopTime = 0.f;
	FString HoldReason = "";
	FString LastRelease = "";
	FString RideText = "";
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
	// The original jump: gravity is 15% while the button is held, for up to 0.175 s of the first jump.
	const float JumpHoldTime = 0.175f;
	const float JumpHoldGravity = 0.15f;
	const float ClimbShare = 0.74f;
	// Below this the piston's own squish volume would reach a player standing at its base on the way down.
	const float LowestClimb = 385.f;
	const float FloorProbe = 280.f;
	const float FloorBand = 100.f;
	const float BoardTime = 0.4f;
	const float LeaveTopTime = 1.5f;
	const float LeaveTopDrop = 100.f;

	bool IsHeld(APistonLauncher Piston)
	{
		return Piston != nullptr && Piston.bItoHoldRaised;
	}

	// Real contact only: the actor the character's own movement stands on.
	APistonLauncher PistonUnder(AHazePlayerCharacter Character)
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Character);
		if (Movement == nullptr || !Movement.IsGrounded())
			return nullptr;
		return Cast<APistonLauncher>(Movement.DownHit.Actor);
	}

	void NoteRide(FString Text)
	{
		UItoPistonHoldState State = UItoPistonHoldState::Get();
		if (State != nullptr)
			State.RideText = Text;
		ItoContext::SetHose(Text);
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
		NoteRide("companion holds the exhaust of " + Hose.Name.ToString() + " (" + How + ")");
		ItoLog::Info("Piston", "ride " + State.Rides + " on " + Hose.Name.ToString() + " started: " + How);
	}

	void RideRefused(AVacuumHoseActor Hose, FString Reason)
	{
		UItoPistonHoldState State = UItoPistonHoldState::Get();
		if (State == nullptr || Hose != State.Hose)
			return;
		State.bRideActive = false;
		State.RideEndedAt = Time::GetRealTimeSeconds();
		NoteRide("ride refused: " + Reason);
		ItoContext::NoteRejection(Hose.Name.ToString(), Reason);
		ItoContext::NoteFailure("ride on " + Hose.Name.ToString() + " refused: " + Reason);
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
		NoteRide("released: " + Outcome);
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

	float SingleJumpRise(float Impulse, float Gravity)
	{
		const float Held = Impulse * JumpHoldTime - 0.5f * Gravity * JumpHoldGravity * JumpHoldTime * JumpHoldTime;
		const float Speed = Impulse - Gravity * JumpHoldGravity * JumpHoldTime;
		return Held + Speed * Speed / (2.f * Gravity);
	}

	float DoubleJumpRise(float Impulse, float AirImpulse, float Gravity)
	{
		return SingleJumpRise(Impulse, Gravity) + AirImpulse * AirImpulse / (2.f * Gravity);
	}

	// The height a jump from the floor reaches with room to spare; never above the ride height.
	float ClimbHeightFor(float DoubleRise, float FloorBelowTop, float RideHeight)
	{
		const float Wanted = FMath::FloorToFloat((DoubleRise * ClimbShare - FloorBelowTop) / HeightStep) * HeightStep;
		return FMath::Min(FMath::Max(Wanted, LowestClimb), RideHeight);
	}

	float TopSurfaceZ(APistonLauncher Piston)
	{
		FVector Origin;
		FVector Extent;
		float Radius = 0.f;
		System::GetComponentBounds(Piston.PistonMesh, Origin, Extent, Radius);
		return Origin.Z + Extent.Z;
	}

	// The floor around the piston, not the human's own height: at the pound the human stands on the button.
	float FloorBeside(APistonLauncher Piston, AHazePlayerCharacter Human, float RestTop)
	{
		TArray<AActor> Ignore;
		Ignore.Add(Piston);
		Ignore.Add(Human);
		Ignore.Add(Human.OtherPlayer);
		float Floor = RestTop;
		float Nearest = FloorBand;
		for (int Side = 0; Side < 8; ++Side)
		{
			const FVector At = Piston.ActorLocation + FRotator(0.f, Side * 45.f, 0.f).Vector() * FloorProbe;
			FHitResult Hit;
			System::LineTraceSingle(FVector(At.X, At.Y, RestTop + FloorBand), FVector(At.X, At.Y, RestTop - FloorBand), ETraceTypeQuery::Visibility, false, Ignore,
				EDrawDebugTrace::None, Hit, true);
			if (!Hit.bBlockingHit || FMath::Abs(Hit.ImpactPoint.Z - RestTop) >= Nearest)
				continue;
			Nearest = FMath::Abs(Hit.ImpactPoint.Z - RestTop);
			Floor = Hit.ImpactPoint.Z;
		}
		return Floor;
	}

	// The original jumps, without the Jump Height option: the piston stops where every player can climb it.
	void MeasureClimb(UItoPistonHoldState State, AHazePlayerCharacter Human)
	{
		UCharacterJumpSettings Jump = UCharacterJumpSettings::GetSettings(Human);
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Human);
		const float Factor = FMath::Max(FMath::Sqrt(ItoConfig::Factor(ItoConfig::JumpHeight)), 1.f);
		const float Gravity = FMath::Max(Movement != nullptr ? Movement.GravityMagnitude : 5978.f, 1.f);
		const float RestTop = TopSurfaceZ(State.Piston) - State.Piston.ItoHeight();
		State.FloorZ = FloorBeside(State.Piston, Human, RestTop);
		State.JumpReach = SingleJumpRise(Jump.FloorJumpImpulse / Factor, Gravity);
		State.DoubleJumpReach = DoubleJumpRise(Jump.FloorJumpImpulse / Factor, Jump.AirJumpImpulse / Factor, Gravity);
		State.ClimbHeight = ClimbHeightFor(State.DoubleJumpReach, RestTop - State.FloorZ, State.RideHeight);
	}

	FString Stage(UItoPistonHoldState State)
	{
		APistonLauncher Piston = State.Piston;
		if (!Piston.bItoHeld)
			return Piston.LaunchTimeLike.IsPlaying() ? (Piston.bItoLowering ? "lowering" : "rising") + " to " + int(Piston.ItoHoldHeight) : "waiting for its rise";
		return "held at the " + (State.bBoarded || State.ClimbHeight >= State.RideHeight ? "ride" : "climb") + " height";
	}

	FString Describe(AHazePlayerCharacter Human)
	{
		UItoPistonHoldState State = UItoPistonHoldState::Get();
		if (State == nullptr)
			return "unavailable";
		if (State.Piston == nullptr)
			return "inactive, no piston is held" + (State.LastRelease.IsEmpty() ? "" : "; last release: " + State.LastRelease);
		APistonLauncher Piston = State.Piston;
		return Piston.Name.ToString() + " " + Stage(State) + "; height " + int(Piston.ItoHeight()) + " (climb " + int(State.ClimbHeight) + ", ride " + int(State.RideHeight)
			+ ", original maximum " + int(LiftHeight) + "); timeline playing " + ItoLog::YesNo(Piston.LaunchTimeLike.IsPlaying()) + ", reversed "
			+ ItoLog::YesNo(Piston.LaunchTimeLike.IsReversed()) + "; human stands on it " + ItoLog::YesNo(PistonUnder(Human) == Piston) + "; hold reason: " + State.HoldReason
			+ (State.LastRelease.IsEmpty() ? "" : "; last release: " + State.LastRelease);
	}

	FString DescribeReach()
	{
		UItoPistonHoldState State = UItoPistonHoldState::Get();
		if (State == nullptr || State.Piston == nullptr)
			return "inactive";
		const float Top = TopSurfaceZ(State.Piston);
		const float Gap = Top - State.FloorZ;
		FString Text = "floor z " + int(State.FloorZ) + ", top surface z " + int(Top) + ", gap " + int(Gap) + " uu; estimated reach of the original jumps: single "
			+ int(State.JumpReach) + ", double " + int(State.DoubleJumpReach) + "; margin " + int(State.DoubleJumpReach - Gap) + " uu; to the ride height "
			+ int(State.RideHeight - State.Piston.ItoHeight()) + " uu";
		if (State.Hose != nullptr)
		{
			const FVector Intake = State.Hose.FrontVacuumMode == EVacuumMode::Blow ? State.Hose.BackEntrance.WorldLocation : State.Hose.FrontEntrance.WorldLocation;
			Text += "; intake of " + State.Hose.Name.ToString() + " " + int(Intake.Z - Top) + " uu above the top surface";
		}
		return Text;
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
		State.bBoarded = false;
		State.OnTopTime = 0.f;
		State.OffTopTime = 0.f;
		State.HoldReason = "";
		State.RideText = "";
		State.LastRelease = ItoContext::Stamp() + " " + Why;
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
// takes the exhaust of the hose the piston feeds. It stops first where the human can jump onto it and completes its rise once
// the human stands on it, always through its original timeline.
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
			UpdateStage(State, DeltaTime);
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
		State.bBoarded = false;
		State.OnTopTime = 0.f;
		State.OffTopTime = 0.f;
		State.RideHeight = ItoPistonHold::HoldHeight(Piston, State.Hose, Player, HeightEvidence);
		ItoPistonHold::MeasureClimb(State, Player);
		State.HoldReason = State.ClimbHeight < State.RideHeight ? "waits at a height the human can jump onto" : "the ride height is within the human's jump";
		Piston.ItoRequestHold(State.ClimbHeight);
		ItoContext::SetPiston(Piston, "rising (original timeline) to " + int(State.ClimbHeight));
		ItoLog::Info("Piston", "legitimate activation: the human pounded red button " + Button.Name.ToString() + ", whose events call " + Method + " on "
			+ Piston.Name.ToString() + " (catalog); height " + int(Piston.ItoHeight()) + ", timeline playing " + ItoLog::YesNo(Piston.LaunchTimeLike.IsPlaying())
			+ "; served hose: " + (State.Hose != nullptr ? State.Hose.Name.ToString() + ", " + Evidence : "none found"));
		ItoLog::Info("Piston", Piston.Name.ToString() + " climb height " + int(State.ClimbHeight) + ", ride height " + int(State.RideHeight) + " (original top "
			+ int(ItoPistonHold::LiftHeight) + "): " + HeightEvidence + "; " + ItoPistonHold::DescribeReach());
		RequestRide(State, "the red button was pounded");
	}

	void UpdateHold(UItoPistonHoldState State)
	{
		APistonLauncher Piston = State.Piston;
		if (Piston.ItoHoldIfRaised())
		{
			State.HeldAt = Time::GetRealTimeSeconds();
			ItoLog::Info("Piston", Piston.Name.ToString() + " moved for " + int((State.HeldAt - State.RequestedAt) * 1000.f) + " ms and is " + ItoPistonHold::Stage(State) + " "
				+ int(Piston.ItoHeight()) + " (original timeline stopped " + (Piston.bItoStoppedRising ? "during its rise" : "on its plateau") + "; collision unchanged); "
				+ State.HoldReason);
		}
		else if (!Piston.bItoHeld && !Piston.LaunchTimeLike.IsPlaying() && Time::GetRealTimeSeconds() - State.RequestedAt > ItoPistonHold::ActivationWindow)
		{
			ItoLog::Warning("Piston", Piston.Name.ToString() + " did not rise after the ground pound (height " + int(Piston.ItoHeight()) + "); nothing is held");
			ItoContext::NoteFailure(Piston.Name.ToString() + " did not rise after the ground pound");
			ItoPistonHold::Release(State, "the piston was not activated");
			return;
		}
		ItoContext::SetPiston(Piston, ItoPistonHold::Stage(State) + " " + int(Piston.ItoHoldHeight));
		if (!State.RideText.IsEmpty())
			ItoContext::SetHose(State.RideText);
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

	// The climb height waits for the human without a time limit; standing on the piston completes the lift to the intake, and a
	// human who fell off finds the climb height again.
	void UpdateStage(UItoPistonHoldState State, float DeltaTime)
	{
		APistonLauncher Piston = State.Piston;
		if (!Piston.bItoHeld || State.ClimbHeight >= State.RideHeight)
			return;
		const bool bOnTop = !IsPlayerDead(Player) && ItoPistonHold::PistonUnder(Player) == Piston;
		State.OnTopTime = bOnTop ? State.OnTopTime + DeltaTime : 0.f;
		State.OffTopTime = !bOnTop && HasLeftTop(Piston) ? State.OffTopTime + DeltaTime : 0.f;
		if (!State.bBoarded && State.OnTopTime >= ItoPistonHold::BoardTime)
			MoveStage(State, true, "the human stands on it");
		else if (State.bBoarded && State.OffTopTime >= ItoPistonHold::LeaveTopTime)
			MoveStage(State, false, "the human is back on a lower floor and can climb again");
	}

	bool HasLeftTop(APistonLauncher Piston) const
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		return Movement != nullptr && Movement.IsGrounded() && !IsPlayerDead(Player)
			&& Player.ActorLocation.Z < ItoPistonHold::TopSurfaceZ(Piston) - ItoPistonHold::LeaveTopDrop;
	}

	void MoveStage(UItoPistonHoldState State, bool bUp, FString Why)
	{
		State.bBoarded = bUp;
		State.OnTopTime = 0.f;
		State.OffTopTime = 0.f;
		State.RequestedAt = Time::GetRealTimeSeconds();
		State.HoldReason = Why;
		const float Height = bUp ? State.RideHeight : State.ClimbHeight;
		ItoLog::Info("Piston", State.Piston.Name.ToString() + " moves from " + int(State.Piston.ItoHeight()) + " to " + int(Height) + ": " + Why);
		ItoContext::NoteEvent("piston moves to " + int(Height) + ": " + Why);
		State.Piston.ItoMoveHold(Height);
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
			ItoPistonHold::NoteRide("no served hose");
			return;
		}
		if (!ItoConfig::IsOn(ItoConfig::AutoCompanion))
		{
			ItoPistonHold::NoteRide("Automatic Companion is off");
			ItoLog::Limited("piston:ride:auto", 30.f, "Piston", "the companion does not take " + State.Hose.Name.ToString() + ": Automatic Companion is off");
			State.RideEndedAt = Time::GetRealTimeSeconds() + 30.f;
			return;
		}
		State.RideRequest = State.Hose;
		ItoPistonHold::NoteRide("requested (" + Why + ")");
		ItoLog::Info("Piston", "companion asked to take the exhaust of " + State.Hose.Name.ToString() + ": " + Why);
	}
}
