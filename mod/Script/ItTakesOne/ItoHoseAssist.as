import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoBuildConfig;
import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoPistonLift;
import ItTakesOne.ItoPistonHold;
import ItTakesOne.ItoContext;
import ItTakesOne.ItoMechanisms;
import ItTakesOne.ItoMechanismCatalog;
import ItTakesOne.ItoCompanionMove;
import Cake.LevelSpecific.Shed.Vacuum.VacuumHoseActor;
import Cake.LevelSpecific.Shed.Vacuum.VacuumShootingComponent;
import Cake.LevelSpecific.Shed.Vacuum.GoingThroughVacuumCapability;
import Cake.LevelSpecific.Shed.Vacuum.LaunchedFromVacuumCapability;
import Cake.LevelSpecific.Shed.Vacuum.ControlVacuumCapability;
import Cake.LevelSpecific.Shed.Vacuum.VacuumBoss.VacuumBoss;
import Cake.LevelSpecific.Shed.Vacuum.VacuumChandelier;
import Cake.LevelSpecific.Shed.Vacuum.VacuumableActor;
import Cake.LevelSpecific.Shed.Vacuum.VacuumableWeight;
import Cake.LevelSpecific.Shed.Vacuum.VacuumableComponent;
import Cake.LevelSpecific.Shed.Vacuum.VacuumBoss.VacuumBossBomb;
import Vino.Buttons.GroundPoundButton;
import Peanuts.Triggers.HazeTriggerBase;
import Vino.Movement.Components.MovementComponent;
import Vino.PlayerHealth.PlayerHealthStatics;

enum EItoHoseTask
{
	None,
	Traversal,
	Shooting,
	HandOff,
	Hold,
	Vane,
	Feed
};

// Mirrors the hose's own launch code: LaunchedFromVacuumCapability for players, UVacuumShootingComponent for objects.
namespace ItoHoseAim
{
	const float MinPitch = -15.f;
	const float MaxPitch = 75.f;

	// Horizontal distance covered until the launched body comes back down to Height (relative to the launch point).
	float Range(float HorizontalSpeed, float VerticalSpeed, float Gravity, float Height, bool& bOutReachable)
	{
		const float G = FMath::Max(Gravity, 1.f);
		const float Discriminant = VerticalSpeed * VerticalSpeed - 2.f * G * Height;
		bOutReachable = Discriminant >= 0.f;
		const float Time = bOutReachable ? (VerticalSpeed + FMath::Sqrt(Discriminant)) / G : FMath::Max(VerticalSpeed, 0.f) / G;
		return HorizontalSpeed * Time;
	}

	float PlayerVerticalSpeed(FVector Direction, float LaunchForce)
	{
		float Vertical = Direction.Z * LaunchForce;
		if (Vertical < 150.f)
			Vertical += 1000.f;
		return Vertical;
	}

	// Stick that the hose turns into a force at the controlled end: front pushes along -Right * X, back along +Right * X, both Z * Y.
	FVector2D StickFor(FVector WorldPush, FVector EndRight, bool bFrontEnd)
	{
		const float Side = WorldPush.DotProduct(EndRight) * (bFrontEnd ? -1.f : 1.f);
		return FVector2D(FMath::Clamp(Side, -1.f, 1.f), FMath::Clamp(WorldPush.Z, -1.f, 1.f));
	}

	// The flattest nozzle pitch whose player launch lands closest to the needed distance and height, both measured from the
	// end's attachment point (the launch starts LaunchOffset ahead of it along the nozzle); false when none comes near.
	bool SolvePitch(float Needed, float Height, float LaunchOffset, float LaunchForce, float HorizontalSpeed, float Gravity, float& OutPitch, float& OutRange, float PitchCeiling = 75.f)
	{
		const float Tolerance = FMath::Max(150.f, Needed * 0.08f);
		const float Highest = FMath::Min(MaxPitch, PitchCeiling);
		float BestError = BIG_NUMBER;
		for (int Step = 0; Step <= 90; ++Step)
		{
			const float Pitch = MinPitch + (Highest - MinPitch) * Step / 90.f;
			const float Radians = FMath::DegreesToRadians(Pitch);
			bool bReachable = false;
			const float Flight = Range(HorizontalSpeed, PlayerVerticalSpeed(FVector(0.f, 0.f, FMath::Sin(Radians)), LaunchForce), Gravity,
				Height - LaunchOffset * FMath::Sin(Radians), bReachable);
			const float Predicted = LaunchOffset * FMath::Cos(Radians) + Flight;
			const float Error = FMath::Abs(Predicted - Needed);
			if (!bReachable)
				continue;
			if (Error >= BestError)
			{
				if (BestError <= Tolerance)
					return true;
				continue;
			}
			BestError = Error;
			OutPitch = Pitch;
			OutRange = Predicted;
		}
		return BestError <= Tolerance;
	}

	FVector PointAt(FVector Start, FVector Direction, float HorizontalSpeed, float VerticalSpeed, float Gravity, float Time)
	{
		return Start + Direction * HorizontalSpeed * Time + FVector(0.f, 0.f, VerticalSpeed * Time - 0.5f * Gravity * Time * Time);
	}

	bool IsEndControllable(AVacuumHoseActor Hose, EVacuumMountLocation End)
	{
		if (Hose.IsHoseStatic())
			return false;
		// The boss level enables the hose's end physics and both interactions only for the bomb rounds.
		if (Hose.bBossHose && End == EVacuumMountLocation::Front)
			return !Hose.FrontInteractionComp.IsDisabledForAnyReason();
		if (Hose.bBossHose)
			return !Hose.BackInteractionComp.IsDisabledForAnyReason();
		if (End == EVacuumMountLocation::Front)
			return Hose.bFrontMountable && Hose.StaticRange.Min > 0 && !Hose.FrontInteractionComp.IsDisabledForAnyReason();
		return Hose.bBackMountable && Hose.StaticRange.Max < Hose.CollisionSpheres.Num() && !Hose.BackInteractionComp.IsDisabledForAnyReason();
	}

	// The hose end a player rides, or false when the player holds neither end of a nearby hose.
	bool HeldEnd(AHazePlayerCharacter Player, AVacuumHoseActor& OutHose, EVacuumMountLocation& OutEnd)
	{
		TArray<AActor> Hoses;
		Gameplay::GetAllActorsOfClass(AVacuumHoseActor::StaticClass(), Hoses);
		for (AActor Actor : Hoses)
		{
			AVacuumHoseActor Hose = Cast<AVacuumHoseActor>(Actor);
			if (Hose == nullptr)
				continue;
			if (Hose.FrontPlayer == Player || Hose.BackPlayer == Player)
			{
				OutHose = Hose;
				OutEnd = Hose.FrontPlayer == Player ? EVacuumMountLocation::Front : EVacuumMountLocation::Back;
				return true;
			}
		}
		return false;
	}
}

// A hose stage the human could take now: the catalog row, its loaded target (the objective) and the landing point.
class UItoHoseCandidate : UObject
{
	AVacuumHoseActor Hose;
	EVacuumMountLocation Exhaust;
	FItoHoseStageRow Row;
	AActor Target;
	FVector Point;
	FString Floor = "";
	float Pitch = 0.f;
	float Range = 0.f;
	float Needed = 0.f;
	bool bValidated = true;
	float Walk = 0.f;
	FString Route = "";
	float IntakeDistance = 0.f;
};

// Where the human should land for one objective: floor the human can walk from to the objective, room for the capsule
// and a swept flight. The arrival is a separate point and may be a different platform than the objective's.
class UItoLandingPlan : UObject
{
	FVector Goal;
	FVector Point;
	FString Floor = "";
	float Pitch = 0.f;
	float Range = 0.f;
	float Walk = 0.f;
	FString Route = "";
	float Created = 0.f;
	FString Why = "";
	FString Summary = "";
};

// Floor cells from which the human walks to the objective, found outward from it in walking order.
class UItoApproach : UObject
{
	TArray<FVector> Cells;
	TArray<FString> Floors;
	TArray<float> Walk;
	TArray<int> Parent;
	int NoFloor = 0;
	int Blocked = 0;
	float Created = 0.f;
};

// Solo: the companion holds the blowing end of a hose and aims it while the human rides it or feeds it, or keeps an end
// where the human left it (hand-off). Targets come only from the mechanism catalog; there is no camera fallback.
class UItoHoseAssistCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::GamePlay;

	const float ScanInterval = 0.5f;
	const float ScanRadius = 6000.f;
	const float EngageDistance = 1500.f;
	const float ConfirmInterval = 0.25f;
	const float EngageHeight = 400.f;
	const float AbandonDistance = 3500.f;
	const float AbandonTime = 3.f;
	const float HandOffAbandonDistance = 8000.f;
	const float HandOffAbandonTime = 10.f;
	const float MountTimeout = 2.f;
	const float DismountDelay = 0.5f;
	const float TaskTimeout = 60.f;
	const float PistonRideTimeout = 120.f;
	const float LandedSettle = 1.f;
	const float LandingRadius = 400.f;
	const float LandingHeight = 150.f;
	const float LandingMargin = 120.f;
	const float FloorStep = 40.f;
	const float StepUp = 40.f;
	const float WalkableNormalZ = 0.7f;
	const float ReachHeight = 300.f;
	const float DropHeight = 400.f;
	const float ObjectiveProbe = 100.f;
	const float StepSpacing = 160.f;
	const float ApproachRadius = 2000.f;
	const float ApproachLifetime = 30.f;
	const int FlightChecks = 60;
	const float FlightStep = 0.04f;
	const float PlanLifetime = 10.f;
	const float CeilingStick = 0.6f;
	const float CeilingTime = 1.f;
	const float HoldAbandonDistance = 12000.f;
	const float HoldAbandonTime = 15.f;
	const float LateralGain = 2.5f;
	const float LateralDamping = 1.f / 900.f;
	const float RangeGain = 3.f;
	const float RangeIntegralGain = 1.5f;
	const float VerticalDamping = 1.f / 700.f;
	const float PinGain = 4.f;
	const float ManualPitchRate = 35.f;
	const float ManualYawRate = 45.f;
	const float ManualPitchRange = 85.f;
	const float LimitLead = 8.f;
	const float LimitTime = 0.75f;
	const float ManualReach = 3000.f;
	const float ManualHeight = 800.f;
	const float VaneZone = 2600.f;
	const float VaneZoneHeight = 900.f;
	const float VaneReach = 900.f;
	const float VaneHoseReach = 2500.f;
	const float VaneArrival = 2.f;
	const float VaneMountWalk = 8.f;
	const float VaneMountReach = 250.f;
	const float FeedTimeout = 4.f;
	const float FeedSkip = 8.f;
	const float FeedReach = 3000.f;
	const float AssistRetryDelay = 0.15f;
	const float WeakEvidenceDelay = 0.15f;
	const float AimPublishInterval = 0.25f;

	AHazePlayerCharacter Player;
	AVacuumHoseActor Hose;
	EVacuumMountLocation Exhaust;
	EItoHoseTask Task = EItoHoseTask::None;
	UItoHoseCandidate Current;
	AActor TargetActor;
	FVector TargetPoint;
	FVector PinForward;
	AVacuumHoseActor RestingHose;
	bool bRestingFrontBlows = false;
	UItoHoseCandidate Pending;
	UItoHoseCandidate Watched;
	float Scan = 0.f;
	float FarTime = 0.f;
	float RangeIntegral = 0.f;
	float LandedTime = 0.f;
	bool bHumanEntered = false;
	bool bHumanLaunched = false;
	bool bAimSettled = false;
	bool bMounted = false;
	bool bManual = false;
	TMap<FString, UItoLandingPlan> Plans;
	TMap<FString, UItoApproach> Approaches;
	TMap<FString, float> PitchCeilings;
	TMap<FString, FVector> RaisedNozzles;
	FString PlanIssue = "";
	FString FlightText = "";
	float CeilingWatch = 0.f;
	float CeilingPitch = 0.f;
	FVector LaunchFrom;
	FVector LaunchFacing;
	float ApexZ = 0.f;
	float MaxSteer = 0.f;
	bool bAimTarget = false;
	float AimPitch = 0.f;
	float AimYaw = 0.f;
	float AimYawSign = 1.f;
	float LimitWatch = 0.f;
	float LimitPitch = 0.f;
	bool bLimitReported = false;
	int HandledManual = 0;
	AVacuumChandelier Chandelier;
	AVacuumableActor Vane;
	bool bHumanRode = false;
	float OffRideTime = 0.f;
	bool bPistonRide = false;
	bool bLanded = false;
	int HandledAssist = 0;
	float AssistRetryAt = -1.f;
	AActor FeedObject;
	float FeedSince = 0.f;
	int ObjectsFed = 0;
	TArray<AActor> SkippedFeed;
	TArray<float> SkippedUntil;
	float AimPublished = -100.f;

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
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		if (Hose != nullptr)
			FinishTask("the human is no longer the solo player", true);
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		const int ManualRequest = ItoAssist::PendingManual();
		const bool bNewManual = ManualRequest != 0 && ManualRequest != HandledManual;
		if (bNewManual)
			HandledManual = ManualRequest;
		const int AssistRequest = ItoAssist::PendingAssist();
		if (AssistRequest != 0 && AssistRequest != HandledAssist && Time::GetRealTimeSeconds() >= AssistRetryAt)
		{
			HandledAssist = AssistRequest;
			AssistPuzzle();
			ItoAssist::EndAssistAttempt();
		}
		if (Hose != nullptr && ItoPistonHold::HasRideRequest())
			TakeRideOver();
		if (Hose == nullptr)
		{
			AVacuumHoseActor Ride = ItoPistonHold::TakeRideRequest();
			if (Ride != nullptr)
			{
				StartPistonRide(Ride);
				return;
			}
			if (bNewManual)
			{
				StartManual();
				return;
			}
			AVacuumHoseActor Requested = Cast<AVacuumHoseActor>(ItoAssist::TakeHandOffRequest());
			if (Requested != nullptr)
			{
				StartHandOff(Requested);
				return;
			}
			Scan -= DeltaTime;
			if (Scan > 0.f)
				return;
			Scan = ScanInterval;
			if (StartHoldIfHeld())
				return;
			WatchStage();
			LookForTask();
			return;
		}
		if (bNewManual)
			TakeOverManually();
		ItoCoopTask::Adopt(Hose, "uses the hose or crosses the chandelier", "the feed, landing or crossing");
		UpdateTask(DeltaTime);
	}

	AHazePlayerCharacter Companion() const
	{
		return Player.OtherPlayer;
	}

	bool IsHumanInHose() const
	{
		return Player.IsAnyCapabilityActive(UGoingThroughVacuumCapability::StaticClass());
	}

	bool IsHumanLaunched() const
	{
		return Player.IsAnyCapabilityActive(ULaunchedFromVacuumCapability::StaticClass());
	}

	EVacuumMountLocation ExhaustOf(AVacuumHoseActor Candidate) const
	{
		return Candidate.FrontVacuumMode == EVacuumMode::Blow ? EVacuumMountLocation::Front : EVacuumMountLocation::Back;
	}

	EVacuumMountLocation Opposite(EVacuumMountLocation End) const
	{
		return End == EVacuumMountLocation::Front ? EVacuumMountLocation::Back : EVacuumMountLocation::Front;
	}

	USceneComponent AttachmentOf(AVacuumHoseActor Candidate, EVacuumMountLocation End) const
	{
		return End == EVacuumMountLocation::Front ? Candidate.FrontAttachmentPoint : Candidate.BackAttachmentPoint;
	}

	USceneComponent EntranceOf(AVacuumHoseActor Candidate, EVacuumMountLocation End) const
	{
		return End == EVacuumMountLocation::Front ? Candidate.FrontEntrance : Candidate.BackEntrance;
	}

	USceneComponent LaunchPointOf(AVacuumHoseActor Candidate, EVacuumMountLocation End) const
	{
		return End == EVacuumMountLocation::Front ? Candidate.FrontLaunchLocation : Candidate.BackLaunchLocation;
	}

	AHazePlayerCharacter RiderOf(AVacuumHoseActor Candidate, EVacuumMountLocation End) const
	{
		return End == EVacuumMountLocation::Front ? Candidate.FrontPlayer : Candidate.BackPlayer;
	}

	FString EndName(EVacuumMountLocation End) const
	{
		return End == EVacuumMountLocation::Front ? "front" : "back";
	}

	float HumanGravity() const
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		return Movement != nullptr ? Movement.GravityMagnitude : 980.f;
	}

	bool IsHumanGrounded() const
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		return Movement != nullptr && Movement.IsGrounded();
	}

	bool CanCompanionHelp(FString& OutReason) const
	{
		AHazePlayerCharacter Other = Companion();
		if (Other == nullptr)
			OutReason = "no companion";
		else if (IsPlayerDead(Other))
			OutReason = "the companion is dead";
		else if (Other.bIsControlledByCutscene || Player.bIsControlledByCutscene)
			OutReason = "a cutscene controls the players";
		else if (Other.GetAttachParentActor() != nullptr)
			OutReason = "the companion is attached to " + ItoLog::Describe(Other.GetAttachParentActor());
		else if (Game::IsInLoadingScreen())
			OutReason = "loading screen";
		else
			return true;
		return false;
	}

	// Rate limited per hose and kind of reason, so a waiting human does not fill the session log.
	void Reject(AVacuumHoseActor Candidate, FString Kind, FString Reason)
	{
		ItoContext::NoteRejection(Candidate.Name.ToString(), Reason);
		ItoLog::Limited("hose:reject:" + Kind + ":" + System::GetPathName(Candidate), 30.f, "HoseAssist", "candidate " + Candidate.Name.ToString() + " rejected: " + Reason);
	}

	// ------------------------------------------------------------------ stage selection

	bool IsReversed(AVacuumHoseActor Candidate) const
	{
		FItoHoseRow Row;
		if (!ItoMechanisms::FindHose(ItoMechanisms::PackageOf(Candidate), Candidate.Name.ToString(), Row))
			return false;
		return Row.bFrontBlows != (Candidate.FrontVacuumMode == EVacuumMode::Blow);
	}

	// The target already did its part: its trigger switched itself off, its button is down, or the hose state its events set holds.
	bool IsConsumed(AVacuumHoseActor Candidate, FItoHoseStageRow Row, AActor Target, FString& OutWhy) const
	{
		AGroundPoundButton Button = Cast<AGroundPoundButton>(Target);
		if (Button != nullptr && Button.IsButtonGroundPounded())
		{
			OutWhy = "the button is already down";
			return true;
		}
		AHazeTriggerBase Trigger = Cast<AHazeTriggerBase>(Target);
		if (Trigger != nullptr && !Trigger.bEnabled)
		{
			OutWhy = "the trigger already switched off";
			return true;
		}
		TArray<FItoStageEffectRow> Effects;
		ItoMechanisms::EffectsOf(Row.Level, Row.Target, Effects);
		for (const FItoStageEffectRow& Effect : Effects)
		{
			AVacuumHoseActor Affected = Cast<AVacuumHoseActor>(ItoMechanisms::LevelActor(Candidate, Effect.Hose));
			if (Affected == nullptr)
				continue;
			if (Effect.Kind == "release" && !Affected.bTellOtherPlayerToEnter)
			{
				OutWhy = Effect.Hose + " no longer asks for a partner";
				return true;
			}
			if (Effect.Kind == "reverse" && IsReversed(Affected))
			{
				OutWhy = Effect.Hose + " is already reversed";
				return true;
			}
		}
		return false;
	}

	// Sweeps with the human's own movement collision; a capsule unless bLine, feet-based like the actor location.
	bool Sweep(FVector From, FVector To, bool bLine, AActor Skip, FHazeHitResult& OutHit) const
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		if (Movement == nullptr)
			return false;
		FHazeTraceParams Trace;
		Trace.InitWithMovementComponent(Movement);
		if (bLine)
			Trace.SetToLineTrace();
		else
		{
			Trace.SetToCapsule(Player.CapsuleComponent.CapsuleRadius, Player.CapsuleComponent.CapsuleHalfHeight);
			Trace.OverrideOriginOffset(FVector(0.f, 0.f, Player.CapsuleComponent.CapsuleHalfHeight));
		}
		Trace.IgnoreActor(Player);
		if (Companion() != nullptr)
			Trace.IgnoreActor(Companion());
		if (Skip != nullptr)
			Trace.IgnoreActor(Skip);
		Trace.From = From;
		Trace.To = To;
		return Trace.Trace(OutHit);
	}

	// The objective's own floor: what stands under its centre once the objective itself is ignored. The probe starts
	// just above the objective, below any grate over it, or the grate would pass for the floor.
	bool ObjectiveFloor(AActor Target, FVector& OutGoal, FString& OutFloor) const
	{
		FVector Origin;
		FVector Extent;
		Target.GetActorBounds(false, Origin, Extent);
		const FVector Top = FVector(Origin.X, Origin.Y, Origin.Z + FMath::Min(Extent.Z, ObjectiveProbe) + FloorStep);
		FHazeHitResult Hit;
		if (!Sweep(Top, Top - FVector(0.f, 0.f, 2.f * Extent.Z + 1750.f), true, Target, Hit) || Hit.FHitResult.ImpactPoint.Z < Origin.Z - Extent.Z - 300.f)
			return false;
		OutGoal = FVector(Origin.X, Origin.Y, Hit.FHitResult.ImpactPoint.Z);
		OutFloor = ItoLog::Describe(Hit.FHitResult.Actor);
		return true;
	}

	// Something over the objective's footprint, close above it: landing on a grate over a button is not reaching it.
	bool IsCovered(FVector Goal, AActor Target, FString& OutBy) const
	{
		const FVector Above = FVector(Goal.X, Goal.Y, Goal.Z + StepUp + Player.CapsuleComponent.CapsuleHalfHeight * 2.f);
		FHazeHitResult Hit;
		if (!Sweep(Above, Goal - FVector(0.f, 0.f, FloorStep), true, nullptr, Hit) || Hit.FHitResult.Actor == Target || Hit.FHitResult.ImpactPoint.Z <= Goal.Z + FloorStep)
			return false;
		OutBy = ItoLog::Describe(Hit.FHitResult.Actor) + " at " + ItoLog::Location(Hit.FHitResult.ImpactPoint);
		return true;
	}

	// Flood fill on a grid outward from the objective's floor: a cell joins when its floor is walkable and the human's capsule
	// passes from it to an already reached cell, climbing at most ReachHeight or dropping at most DropHeight. A fence on the
	// straight line to the objective only lengthens the walk; static level geometry, so the result is kept for a while.
	UItoApproach ApproachOf(FVector Goal, AActor Target, FString GoalFloor)
	{
		const FString Key = System::GetPathName(Target);
		UItoApproach Approach;
		if (Approaches.Find(Key, Approach) && Approach != nullptr && Time::GetRealTimeSeconds() - Approach.Created < ApproachLifetime)
			return Approach;
		Approach = Cast<UItoApproach>(NewObject(this, UItoApproach::StaticClass()));
		Approach.Created = Time::GetRealTimeSeconds();
		const int Half = int(ApproachRadius / StepSpacing);
		const int Side = 2 * Half + 1;
		TArray<int> Slot;
		TArray<float> Floor;
		TArray<FString> FloorName;
		TArray<int> Grid;
		for (int Index = 0; Index < Side * Side; ++Index)
		{
			Slot.Add(-1);
			Floor.Add(0.f);
			FloorName.Add("");
		}
		const int Center = Half * Side + Half;
		Slot[Center] = 0;
		Grid.Add(Center);
		Approach.Cells.Add(Goal);
		Approach.Floors.Add(GoalFloor);
		Approach.Walk.Add(0.f);
		Approach.Parent.Add(-1);
		for (int Next = 0; Next < Approach.Cells.Num(); ++Next)
		{
			const FVector From = Approach.Cells[Next];
			const int X = Grid[Next] / Side;
			const int Y = Grid[Next] % Side;
			for (int Direction = 0; Direction < 4; ++Direction)
			{
				const int NX = X + (Direction == 0 ? 1 : (Direction == 1 ? -1 : 0));
				const int NY = Y + (Direction == 2 ? 1 : (Direction == 3 ? -1 : 0));
				if (NX < 0 || NY < 0 || NX >= Side || NY >= Side)
					continue;
				const float OffsetX = (NX - Half) * StepSpacing;
				const float OffsetY = (NY - Half) * StepSpacing;
				const int Cell = NX * Side + NY;
				// -1 not probed, -2 no floor, -3 floor not yet reached, otherwise the reached cell's index.
				if (Slot[Cell] >= 0 || Slot[Cell] == -2 || FMath::Sqrt(OffsetX * OffsetX + OffsetY * OffsetY) > ApproachRadius)
					continue;
				if (Slot[Cell] == -1)
				{
					FHazeHitResult Down;
					const FVector Top = FVector(Goal.X + OffsetX, Goal.Y + OffsetY, From.Z + ReachHeight + StepUp);
					if (!Sweep(Top, FVector(Top.X, Top.Y, From.Z - DropHeight), false, Target, Down) || Down.FHitResult.bStartPenetrating
						|| Down.FHitResult.ImpactNormal.Z < WalkableNormalZ)
					{
						Slot[Cell] = -2;
						Approach.NoFloor += 1;
						continue;
					}
					Slot[Cell] = -3;
					Floor[Cell] = Down.FHitResult.ImpactPoint.Z;
					FloorName[Cell] = ItoLog::Describe(Down.FHitResult.Actor);
				}
				const FVector To = FVector(Goal.X + OffsetX, Goal.Y + OffsetY, Floor[Cell]);
				if (From.Z - To.Z > ReachHeight || To.Z - From.Z > DropHeight)
					continue;
				const float Rise = FMath::Max(From.Z, To.Z) + StepUp;
				FHazeHitResult Hit;
				if (Sweep(FVector(To.X, To.Y, Rise), FVector(From.X, From.Y, Rise), false, Target, Hit))
				{
					Approach.Blocked += 1;
					continue;
				}
				Slot[Cell] = Approach.Cells.Num();
				Grid.Add(Cell);
				Approach.Cells.Add(To);
				Approach.Floors.Add(FloorName[Cell]);
				Approach.Walk.Add(Approach.Walk[Next] + StepSpacing);
				Approach.Parent.Add(Next);
			}
		}
		Approaches.Add(Key, Approach);
		return Approach;
	}

	// The walk from an arrival cell to the objective, by its turns.
	FString RouteText(UItoApproach Approach, int Index) const
	{
		FString Route = ItoLog::Location(Approach.Cells[Index]);
		FVector Heading = FVector::ZeroVector;
		int Turns = 0;
		int Cell = Index;
		while (Approach.Parent[Cell] >= 0)
		{
			const int Next = Approach.Parent[Cell];
			const FVector Step = Math::ConstrainVectorToPlane(Approach.Cells[Next] - Approach.Cells[Cell], FVector::UpVector).GetSafeNormal();
			if (Heading.Size() > 0.5f && Step.DotProduct(Heading) < 0.5f && Turns < 4)
			{
				Route += " -> " + ItoLog::Location(Approach.Cells[Cell]);
				Turns += 1;
			}
			Heading = Step;
			Cell = Next;
		}
		return Route + " -> objective";
	}

	// Floor all around the landing point, within a step of it, so a slightly short or long flight still lands.
	bool HasLandingRoom(FVector Land, FVector Along) const
	{
		const FVector Side = Along.CrossProduct(FVector::UpVector).GetSafeNormal();
		TArray<FVector> Offsets;
		Offsets.Add(Along * LandingMargin);
		Offsets.Add(Along * -LandingMargin);
		Offsets.Add(Side * LandingMargin);
		Offsets.Add(Side * -LandingMargin);
		for (FVector Offset : Offsets)
		{
			FHazeHitResult Hit;
			const FVector Probe = Land + Offset;
			if (!Sweep(Probe + FVector(0.f, 0.f, StepUp), Probe - FVector(0.f, 0.f, 2.f * FloorStep), false, nullptr, Hit) || Hit.FHitResult.bStartPenetrating)
				return false;
			if (FMath::Abs(Hit.FHitResult.ImpactPoint.Z - Land.Z) > FloorStep || Hit.FHitResult.ImpactNormal.Z < WalkableNormalZ)
				return false;
		}
		return true;
	}

	// The real launch swept with the human's capsule; the first contact must be the landing floor on the way down.
	// An overlap at the launch point itself is the nozzle's surroundings, which the launch lerp and depenetration handle.
	FString FlightObstacle(AVacuumHoseActor Candidate, FVector Start, FVector Direction, float Horizontal, float Vertical, float Gravity, FVector Land) const
	{
		const float Distance = Math::ConstrainVectorToPlane(Land - Start, FVector::UpVector).Size();
		const float Duration = Distance / FMath::Max(Horizontal, 1.f) + 0.2f;
		FVector Previous = Start;
		float Elapsed = 0.f;
		while (Elapsed < Duration)
		{
			const float Next = FMath::Min(Elapsed + FlightStep, Duration);
			const FVector Point = ItoHoseAim::PointAt(Start, Direction, Horizontal, Vertical, Gravity, Next);
			FHazeHitResult Hit;
			if (Sweep(Previous, Point, false, Candidate, Hit) && !(Elapsed == 0.f && Hit.FHitResult.bStartPenetrating))
			{
				const float HitTime = Elapsed + (Next - Elapsed) * Hit.FHitResult.Time;
				const bool bDescending = Vertical - Gravity * HitTime < 0.f;
				const FVector Contact = Hit.FHitResult.ImpactPoint;
				const float Miss = Math::ConstrainVectorToPlane(Contact - Land, FVector::UpVector).Size();
				if (bDescending && Hit.FHitResult.ImpactNormal.Z >= WalkableNormalZ && Miss <= 2.f * LandingMargin && FMath::Abs(Contact.Z - Land.Z) <= 2.f * FloorStep)
				{
					// An early touchdown counts only if the human can walk on to the planned arrival: short of a fence's end is behind it.
					const FVector Feet = ItoHoseAim::PointAt(Start, Direction, Horizontal, Vertical, Gravity, HitTime);
					const float Rise = FMath::Max(Contact.Z, Land.Z) + StepUp;
					FHazeHitResult Between;
					if (Sweep(FVector(Feet.X, Feet.Y, Rise), FVector(Land.X, Land.Y, Rise), false, Candidate, Between))
						return ItoLog::Describe(Between.FHitResult.Actor) + " between the touchdown at " + ItoLog::Location(Contact) + " and the arrival";
					return "";
				}
				return ItoLog::Describe(Hit.FHitResult.Actor) + " at " + ItoLog::Location(Contact) + (bDescending ? " on the way down" : " on the way up");
			}
			Previous = Point;
			Elapsed = Next;
		}
		return "";
	}

	FString PlanKey(AVacuumHoseActor Candidate, FString Target) const
	{
		return System::GetPathName(Candidate) + ":" + Target + ":" + (Candidate.FrontVacuumMode == EVacuumMode::Blow ? "front" : "back");
	}

	FString NozzleKey(AVacuumHoseActor Candidate, EVacuumMountLocation End) const
	{
		return System::GetPathName(Candidate) + ":" + EndName(End);
	}

	float PitchCeilingOf(AVacuumHoseActor Candidate, EVacuumMountLocation End) const
	{
		float Ceiling = ItoHoseAim::MaxPitch;
		PitchCeilings.Find(NozzleKey(Candidate, End), Ceiling);
		return Ceiling;
	}

	// A free nozzle rests low; the ride launches from where the companion raised it before.
	FVector LaunchBaseOf(AVacuumHoseActor Candidate, EVacuumMountLocation End) const
	{
		FVector Raised;
		if (RiderOf(Candidate, End) == nullptr && RaisedNozzles.Find(NozzleKey(Candidate, End), Raised))
			return Raised;
		return AttachmentOf(Candidate, End).WorldLocation;
	}

	UItoLandingPlan PlanFor(AVacuumHoseActor Candidate, EVacuumMountLocation CandidateExhaust, FItoHoseStageRow Row, AActor Target)
	{
		const FString Key = PlanKey(Candidate, Row.Target);
		UItoLandingPlan Plan;
		if (Plans.Find(Key, Plan) && Plan != nullptr && Time::GetRealTimeSeconds() - Plan.Created < PlanLifetime)
			return Plan;
		Plan = PlanLanding(Candidate, CandidateExhaust, Target);
		Plans.Add(Key, Plan);
		ItoLog::Limited("hose:plan:" + Key + ":" + ItoLog::Location(Plan.Point) + Plan.Why, 30.f, "HoseAssist", Candidate.Name.ToString() + " stage " + Row.Order + " -> "
			+ Row.Target + ": " + Plan.Summary);
		return Plan;
	}

	UItoLandingPlan PlanLanding(AVacuumHoseActor Candidate, EVacuumMountLocation CandidateExhaust, AActor Target)
	{
		UItoLandingPlan Plan = Cast<UItoLandingPlan>(NewObject(this, UItoLandingPlan::StaticClass()));
		Plan.Created = Time::GetRealTimeSeconds();
		FString GoalFloor = "";
		if (!ObjectiveFloor(Target, Plan.Goal, GoalFloor))
		{
			Plan.Why = "no floor under the objective";
			Plan.Summary = Plan.Why;
			return Plan;
		}
		const FString Objective = "objective at " + ItoLog::Location(Plan.Goal) + " on " + GoalFloor;
		FString Cover = "";
		if (IsCovered(Plan.Goal, Target, Cover))
		{
			Plan.Why = "the objective is covered by " + Cover;
			Plan.Summary = Objective + "; " + Plan.Why;
			return Plan;
		}
		const FVector Attach = LaunchBaseOf(Candidate, CandidateExhaust);
		const float Offset = LaunchPointOf(Candidate, CandidateExhaust).RelativeLocation.X;
		const float Ceiling = PitchCeilingOf(Candidate, CandidateExhaust);
		UItoApproach Approach = ApproachOf(Plan.Goal, Target, GoalFloor);
		int NoPitch = 0;
		int NoRoom = 0;
		int Blocked = 0;
		int Unchecked = 0;
		int Flights = 0;
		FString LastObstacle = "";
		for (int Index = 0; Index < Approach.Cells.Num(); ++Index)
		{
			const FVector Land = Approach.Cells[Index];
			const FVector Flat = Math::ConstrainVectorToPlane(Land - Attach, FVector::UpVector);
			float Pitch = 0.f;
			float Range = 0.f;
			if (!ItoHoseAim::SolvePitch(Flat.Size(), Land.Z - Attach.Z, Offset, Candidate.LaunchForce, Candidate.LaunchMoveSpeed, HumanGravity(), Pitch, Range, Ceiling))
			{
				NoPitch += 1;
				continue;
			}
			if (!HasLandingRoom(Land, Flat.GetSafeNormal()))
			{
				NoRoom += 1;
				continue;
			}
			if (Flights >= FlightChecks)
			{
				Unchecked += 1;
				continue;
			}
			Flights += 1;
			const FVector Direction = Flat.GetSafeNormal();
			const float Radians = FMath::DegreesToRadians(Pitch);
			const FVector Start = Attach + Direction * Offset * FMath::Cos(Radians) + FVector(0.f, 0.f, Offset * FMath::Sin(Radians));
			const float Vertical = ItoHoseAim::PlayerVerticalSpeed(FVector(0.f, 0.f, FMath::Sin(Radians)), Candidate.LaunchForce);
			const FString Obstacle = FlightObstacle(Candidate, Start, Direction, Candidate.LaunchMoveSpeed, Vertical, HumanGravity(), Land);
			if (!Obstacle.IsEmpty())
			{
				Blocked += 1;
				LastObstacle = Obstacle;
				continue;
			}
			Plan.Point = Land;
			Plan.Floor = Approach.Floors[Index];
			Plan.Pitch = Pitch;
			Plan.Range = Range;
			Plan.Walk = Approach.Walk[Index];
			Plan.Route = RouteText(Approach, Index);
			break;
		}
		FString Rejected = "" + Approach.Cells.Num();
		Rejected += " floor cells walkable to the objective within " + int(ApproachRadius) + " uu (" + Approach.NoFloor + " probes without floor, " + Approach.Blocked
			+ " steps blocked); " + NoPitch + " out of launch range (pitch ceiling " + int(Ceiling) + "), " + NoRoom + " without landing room, " + Blocked
			+ " with a blocked flight";
		if (!LastObstacle.IsEmpty())
			Rejected += " (last: " + LastObstacle + ")";
		if (Unchecked > 0)
			Rejected += ", " + Unchecked + " beyond the " + FlightChecks + " flight checks";
		if (Plan.Floor.IsEmpty())
		{
			Plan.Why = "no safe arrival from which the objective is walkable: " + Rejected;
			Plan.Summary = Objective + "; " + Plan.Why;
			return Plan;
		}
		Plan.Summary = Objective + "; arrival at " + ItoLog::Location(Plan.Point) + " on " + Plan.Floor + ", "
			+ int(Math::ConstrainVectorToPlane(Plan.Point - Plan.Goal, FVector::UpVector).Size()) + " uu from it, walk " + int(Plan.Walk) + " uu via " + Plan.Route
			+ "; capsule-swept flight clear at pitch " + int(Plan.Pitch) + "; rejected: " + Rejected;
		return Plan;
	}

	// Best target of the hose's current stage: catalog order, loaded, not consumed, and reachable by the real launch model.
	UItoHoseCandidate StageCandidate(AVacuumHoseActor Candidate, bool bShooting, FString& OutReason)
	{
		const FString Level = ItoMechanisms::PackageOf(Candidate);
		const bool bFrontBlows = Candidate.FrontVacuumMode == EVacuumMode::Blow;
		TArray<FItoHoseStageRow> Rows;
		ItoMechanisms::StagesOf(Level, Candidate.Name.ToString(), bFrontBlows, Rows);
		if (Rows.Num() == 0)
		{
			OutReason = "the catalog has no target for this flow direction";
			return nullptr;
		}
		const EVacuumMountLocation CandidateExhaust = ExhaustOf(Candidate);
		FString Skipped = "";
		for (const FItoHoseStageRow& Row : Rows)
		{
			if ((Row.Source == "Receiver") != bShooting)
				continue;
			AActor Target = ItoMechanisms::LevelActor(Candidate, Row.Target);
			FString Why = "";
			FVector Point;
			FString Floor = "";
			float Pitch = 0.f;
			float Range = 0.f;
			UItoLandingPlan Plan;
			AHazeActor HazeTarget = Cast<AHazeActor>(Target);
			if (Target == nullptr || (HazeTarget != nullptr && HazeTarget.IsActorDisabled()))
				Why = "not loaded";
			else if (!bShooting && IsConsumed(Candidate, Row, Target, Why))
				Why = "done (" + Why + ")";
			else if (bShooting)
			{
				Point = Target.ActorLocation;
				Floor = "receiver";
			}
			else
			{
				Plan = PlanFor(Candidate, CandidateExhaust, Row, Target);
				Why = Plan.Why;
				Point = Plan.Point;
				Floor = Plan.Floor;
				Pitch = Plan.Pitch;
				Range = Plan.Range;
			}
			if (!Why.IsEmpty())
			{
				Skipped += (Skipped.IsEmpty() ? "" : "; ") + Row.Target + " " + Why;
				continue;
			}
			UItoHoseCandidate Found = Cast<UItoHoseCandidate>(NewObject(this, UItoHoseCandidate::StaticClass()));
			Found.Hose = Candidate;
			Found.Exhaust = CandidateExhaust;
			Found.Row = Row;
			Found.Target = Target;
			Found.Point = Point;
			Found.Floor = Floor;
			Found.Pitch = Pitch;
			Found.Range = Range;
			if (Plan != nullptr)
			{
				Found.Walk = Plan.Walk;
				Found.Route = Plan.Route;
			}
			if (!Skipped.IsEmpty())
				ItoLog::Limited("hose:skip:" + System::GetPathName(Candidate) + ":" + Row.Target, 30.f, "HoseAssist", Candidate.Name.ToString() + " stage " + Row.Order
					+ ": skipped " + Skipped);
			return Found;
		}
		OutReason = Skipped.IsEmpty() ? "no target of this kind in the catalog" : "no usable target: " + Skipped;
		return nullptr;
	}

	// The human shows intent by standing at the intake, in sight of it, not walking away from it.
	bool HasIntent(AVacuumHoseActor Candidate, EVacuumMountLocation Intake, float& OutDistance, FString& OutKind, FString& OutReason) const
	{
		const FVector Entrance = EntranceOf(Candidate, Intake).WorldLocation;
		// On a lift piston the human reaches an intake that is far above now.
		const float Rise = Entrance.Z - Player.ActorLocation.Z;
		const bool bLifted = ItoPistonLift::PistonUnder(Player) != nullptr && Rise > -EngageHeight && Rise < ItoPistonLift::LiftHeight + EngageHeight;
		OutDistance = bLifted ? Entrance.Dist2D(Player.ActorLocation) : Entrance.Distance(Player.ActorLocation);
		if (OutDistance > EngageDistance)
		{
			OutKind = "far";
			OutReason = "the human is " + int(OutDistance) + " uu from the intake";
			return false;
		}
		if (bLifted)
			return true;
		if (FMath::Abs(Rise) > EngageHeight)
		{
			OutKind = "height";
			OutReason = "the intake is " + int(Entrance.Z - Player.ActorLocation.Z) + " uu above or below the human";
			return false;
		}
		if (!IsHumanGrounded())
		{
			OutKind = "air";
			OutReason = "the human is not on the ground";
			return false;
		}
		const FVector Toward = Math::ConstrainVectorToPlane(Entrance - Player.ActorLocation, FVector::UpVector).GetSafeNormal();
		if (Player.ActorVelocity.DotProduct(Toward) < -150.f)
		{
			OutKind = "away";
			OutReason = "the human walks away from the intake";
			return false;
		}
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Companion());
		Ignore.Add(Candidate);
		FHitResult Hit;
		System::LineTraceSingle(Player.ActorLocation + FVector(0.f, 0.f, 80.f), Entrance, ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Hit, true);
		if (Hit.bBlockingHit && Hit.Location.Distance(Entrance) > 150.f)
		{
			OutKind = "sight";
			OutReason = "the intake is behind " + ItoLog::Describe(Hit.Actor);
			return false;
		}
		return true;
	}

	void LookForTask()
	{
		if (IsPlayerDead(Player) || ItoAssist::IsBusy())
			return;
		TArray<AActor> Hoses;
		Gameplay::GetAllActorsOfClass(AVacuumHoseActor::StaticClass(), Hoses);
		UItoHoseCandidate Best;
		FString Others = "";
		for (AActor Actor : Hoses)
		{
			AVacuumHoseActor Candidate = Cast<AVacuumHoseActor>(Actor);
			if (Candidate == nullptr || Candidate.IsActorDisabled() || Candidate.GetDistanceTo(Player) > ScanRadius)
				continue;
			UItoHoseCandidate Found = Evaluate(Candidate);
			if (Hose != nullptr)
				return;
			if (Found == nullptr)
				continue;
			if (Best == nullptr || Found.IntakeDistance < Best.IntakeDistance)
			{
				if (Best != nullptr)
					Others += (Others.IsEmpty() ? "" : ", ") + Best.Hose.Name.ToString();
				Best = Found;
			}
			else
				Others += (Others.IsEmpty() ? "" : ", ") + Found.Hose.Name.ToString();
		}
		if (Best == nullptr)
		{
			Pending = nullptr;
			LookForVane();
			return;
		}
		// Two scans in a row on the same stage, so walking past an intake does not start a ride.
		if (Pending == nullptr || Pending.Hose != Best.Hose || Pending.Row.Target != Best.Row.Target)
		{
			Pending = Best;
			Scan = ConfirmInterval;
			return;
		}
		Pending = nullptr;
		StartTask(Best, Others);
	}

	UItoHoseCandidate Evaluate(AVacuumHoseActor Candidate)
	{
		if (Candidate.bBossHose)
		{
			EvaluateBoss(Candidate);
			return nullptr;
		}
		const FString Level = ItoMechanisms::PackageOf(Candidate);
		FItoHoseRow Info;
		const bool bKnown = ItoMechanisms::FindHose(Level, Candidate.Name.ToString(), Info);
		const EVacuumMountLocation CandidateExhaust = ExhaustOf(Candidate);
		const bool bAimable = ItoHoseAim::IsEndControllable(Candidate, CandidateExhaust);
		const bool bStaged = bKnown && ItoMechanisms::HasStages(Level, Candidate.Name.ToString());
		ItoAssist::ReportMechanism(Candidate, "AirflowLaunch", bStaged ? "HoseAssist" : "none",
			!bKnown ? "hose not in the mechanism catalog" : (bStaged ? "catalog stages with landing targets" : (bAimable ? "aimable end without a catalog target; manual hand-off only" : "static hose")));
		if (!bStaged)
			return nullptr;
		if (Candidate == RestingHose)
		{
			if (bRestingFrontBlows == (Candidate.FrontVacuumMode == EVacuumMode::Blow) && IsHumanAround(Candidate))
				return nullptr;
			RestingHose = nullptr;
		}
		if (!bAimable)
		{
			Reject(Candidate, "held", "its " + EndName(CandidateExhaust) + " end blows but cannot be held now");
			return nullptr;
		}
		AHazePlayerCharacter AtExhaust = RiderOf(Candidate, CandidateExhaust);
		UVacuumShootingComponent Shooting = UVacuumShootingComponent::Get(Candidate);
		const bool bShooting = Shooting != nullptr && Shooting.ShootingNozzle == CandidateExhaust;
		if (bShooting)
		{
			if (AtExhaust == Player && RiderOf(Candidate, Opposite(CandidateExhaust)) == nullptr)
			{
				StartFeedIfFree(Candidate, Opposite(CandidateExhaust), "the human holds the exhaust of " + Candidate.Name.ToString());
				return nullptr;
			}
			if (RiderOf(Candidate, Opposite(CandidateExhaust)) != Player || AtExhaust != nullptr)
				return nullptr;
		}
		else
		{
			if (AtExhaust == Player)
			{
				ItoLog::Limited("hose:holds:" + System::GetPathName(Candidate), 30.f, "HoseAssist", "the human holds the blowing end of " + Candidate.Name.ToString()
					+ "; leave it (cancel) and walk into the intake, or hand it to the companion with the bypass chord");
				return nullptr;
			}
			if (AtExhaust != nullptr || Player.GetAttachParentActor() != nullptr || IsHumanInHose() || IsHumanLaunched())
				return nullptr;
		}
		float Distance = 0.f;
		FString Kind = "";
		FString Reason = "";
		if (!bShooting && !HasIntent(Candidate, Opposite(CandidateExhaust), Distance, Kind, Reason))
		{
			if (Distance <= EngageDistance * 2.f)
				Reject(Candidate, Kind, Reason);
			return nullptr;
		}
		UItoHoseCandidate Found = StageCandidate(Candidate, bShooting, Reason);
		if (Found == nullptr)
		{
			Reject(Candidate, "stage", Reason);
			return nullptr;
		}
		if (!ItoSolo::ShouldAdapt(Candidate, "HoseAssist"))
			return nullptr;
		if (!CanCompanionHelp(Reason))
		{
			ItoSolo::ReportPending(Candidate, "hose stage waits: " + Reason);
			return nullptr;
		}
		Found.IntakeDistance = Distance;
		return Found;
	}

	bool StartFeedIfFree(AVacuumHoseActor Candidate, EVacuumMountLocation Intake, FString Why)
	{
		FString Reason = "";
		if (!ItoHoseAim::IsEndControllable(Candidate, Intake))
			Reason = "its " + EndName(Intake) + " intake cannot be held now";
		else if (!ItoSolo::ShouldAdapt(Candidate, "HoseAssist"))
			Reason = "adaptation HoseAssist is off for it";
		else
			CanCompanionHelp(Reason);
		if (!Reason.IsEmpty())
		{
			Reject(Candidate, "feed", Reason);
			ItoAssist::RefuseAssist("Hose", Candidate.Name.ToString() + " " + Reason);
			return false;
		}
		return StartFeed(Candidate, Intake, Why);
	}

	// ------------------------------------------------------------------ vacuum boss hose

	AVacuumBoss FindBoss() const
	{
		TArray<AActor> Bosses;
		Gameplay::GetAllActorsOfClass(AVacuumBoss::StaticClass(), Bosses);
		return Bosses.Num() > 0 ? Cast<AVacuumBoss>(Bosses[0]) : nullptr;
	}

	// Bomb rounds: one player feeds landed bombs into the intake, the other aims the exhaust on the raised back platform at
	// the boss; only bombs shot from the hose damage it (AVacuumBoss::NetTakeDamage). The companion takes the free end.
	void EvaluateBoss(AVacuumHoseActor Candidate)
	{
		ItoAssist::ReportMechanism(Candidate, "BossHose", "HoseAssist",
			"vacuum boss bomb rounds: the companion holds the end the human leaves free; exhaust aimed at the boss, intake turned onto landed bombs, both automatically");
		const EVacuumMountLocation BossExhaust = ExhaustOf(Candidate);
		const EVacuumMountLocation Intake = Opposite(BossExhaust);
		const bool bHumanAtIntake = RiderOf(Candidate, Intake) == Player;
		const bool bHumanAtExhaust = RiderOf(Candidate, BossExhaust) == Player;
		if (!bHumanAtIntake && !bHumanAtExhaust)
			return;
		const EVacuumMountLocation Free = bHumanAtIntake ? BossExhaust : Intake;
		if (RiderOf(Candidate, Free) != nullptr || !ItoHoseAim::IsEndControllable(Candidate, Free))
			return;
		AVacuumBoss Boss = FindBoss();
		if (Boss == nullptr || Boss.bStunned)
			return;
		UVacuumShootingComponent Shooting = UVacuumShootingComponent::Get(Candidate);
		if (bHumanAtIntake && (Shooting == nullptr || Shooting.ShootingNozzle != BossExhaust))
		{
			ItoLog::Limited("hose:boss:shooting:" + System::GetPathName(Candidate), 60.f, "HoseAssist", Candidate.Name.ToString()
				+ " has no shooting nozzle at its " + EndName(BossExhaust) + " end; the companion does not take it");
			return;
		}
		if (!ItoSolo::ShouldAdapt(Candidate, "HoseAssist"))
			return;
		FString Reason = "";
		if (!CanCompanionHelp(Reason))
		{
			ItoSolo::ReportPending(Candidate, "boss hose waits: " + Reason);
			return;
		}
		if (bHumanAtIntake)
			StartBossShooting(Candidate, Boss, BossExhaust);
		else
			StartFeed(Candidate, Intake, "the human holds the exhaust of " + Candidate.Name.ToString() + " in a bomb round");
	}

	void StartBossShooting(AVacuumHoseActor Candidate, AVacuumBoss Boss, EVacuumMountLocation BossExhaust)
	{
		UItoHoseCandidate Stage = Cast<UItoHoseCandidate>(NewObject(this, UItoHoseCandidate::StaticClass()));
		Stage.Hose = Candidate;
		Stage.Exhaust = BossExhaust;
		Stage.Row.Level = ItoMechanisms::PackageOf(Candidate);
		Stage.Row.Hose = Candidate.Name.ToString();
		Stage.Row.bFrontBlows = Candidate.FrontVacuumMode == EVacuumMode::Blow;
		Stage.Row.Target = Boss.Name.ToString();
		Stage.Row.Source = "Receiver";
		Stage.Row.Evidence = "bombs shot from this hose hit AVacuumBoss.CollisionBox and call NetTakeDamage";
		Stage.Target = Boss;
		Stage.Point = Boss.CollisionBox.WorldLocation;
		Stage.Floor = "boss";
		StartTask(Stage, "");
	}

	// The companion holds the intake while the human aims the exhaust: the nozzle turns onto one loose object at a time (a
	// landed bomb, a landed weight) until the hose's own suction capsule takes it.
	bool StartFeed(AVacuumHoseActor Candidate, EVacuumMountLocation Intake, FString Why)
	{
		if (!ItoAssist::Acquire(Candidate, "HoseFeed", "turns the " + EndName(Intake) + " intake onto loose objects", Why))
			return false;
		Current = nullptr;
		Hose = Candidate;
		Exhaust = Intake;
		Task = EItoHoseTask::Feed;
		TargetActor = nullptr;
		FeedObject = nullptr;
		ObjectsFed = 0;
		ResetTracking();
		PinAtNozzle();
		MountCompanion();
		return true;
	}

	// The level ends each bomb round by disabling both interactions and throwing the riders off the hose. Mounting an end
	// disables its interaction too ("FrontSeatOccupied"), so a disabled end only means the round is over once nobody rides it.
	bool IsBossRoundOver() const
	{
		if (!Hose.bBossHose)
			return false;
		AVacuumBoss Boss = FindBoss();
		if (Boss == nullptr || Boss.bStunned)
			return true;
		return RiderOf(Hose, Exhaust) == nullptr && !ItoHoseAim::IsEndControllable(Hose, Exhaust);
	}

	UVacuumableComponent VacuumableOf(AActor Actor) const
	{
		AVacuumBossBomb Bomb = Cast<AVacuumBossBomb>(Actor);
		if (Bomb != nullptr)
			return Bomb.VacuumableComp;
		AVacuumableWeight Weight = Cast<AVacuumableWeight>(Actor);
		return Weight != nullptr ? Weight.VacuumableComponent : nullptr;
	}

	// Loose on the floor and still accepted by the hose's suction (AVacuumHoseActor.EnterFrontCapsule/EnterBackCapsule).
	bool IsFeedable(AActor Actor) const
	{
		UVacuumableComponent Vacuumable = VacuumableOf(Actor);
		AHazeActor Loose = Cast<AHazeActor>(Actor);
		if (Vacuumable == nullptr || !Vacuumable.bAffectedByVacuum || !Vacuumable.bCanEnterVacuum || Loose == nullptr || Loose.IsActorDisabled())
			return false;
		AVacuumBossBomb Bomb = Cast<AVacuumBossBomb>(Actor);
		if (Bomb != nullptr)
			return Bomb.bLanded && !Bomb.bGoingThroughHose && !Bomb.bShot && !Bomb.bDestroyed;
		AVacuumableWeight Weight = Cast<AVacuumableWeight>(Actor);
		return Weight != nullptr && Weight.bLanded && !Weight.bShotFromHose && !Weight.bTargetHit;
	}

	bool IsSkipped(AActor Actor) const
	{
		const int Index = SkippedFeed.FindIndex(Actor);
		return Index >= 0 && Time::GetGameTimeSeconds() < SkippedUntil[Index];
	}

	AActor PickFeedObject(USceneComponent Nozzle) const
	{
		TArray<AActor> Found;
		if (Hose.bBossHose)
			Gameplay::GetAllActorsOfClass(AVacuumBossBomb::StaticClass(), Found);
		else
			Gameplay::GetAllActorsOfClass(AVacuumableWeight::StaticClass(), Found);
		AActor Best;
		float BestScore = BIG_NUMBER;
		for (AActor Actor : Found)
		{
			if (Actor == nullptr || !IsFeedable(Actor) || IsSkipped(Actor))
				continue;
			const FVector ToObject = Actor.ActorLocation - Nozzle.WorldLocation;
			const float Distance = ToObject.Size();
			if (Distance > FeedReach)
				continue;
			// A turn penalty: an object already in front of the nozzle beats a slightly nearer one behind it.
			const float Score = Distance + (1.f - Nozzle.ForwardVector.DotProduct(ToObject.GetSafeNormal())) * 600.f;
			if (Score < BestScore)
			{
				Best = Actor;
				BestScore = Score;
			}
		}
		return Best;
	}

	void SkipFeedObject(float Now)
	{
		const int Index = SkippedFeed.FindIndex(FeedObject);
		if (Index >= 0)
			SkippedUntil[Index] = Now + FeedSkip;
		else
		{
			SkippedFeed.Add(FeedObject);
			SkippedUntil.Add(Now + FeedSkip);
		}
	}

	void TrackFeed()
	{
		if (RiderOf(Hose, Opposite(Exhaust)) != Player)
		{
			FinishTask("the human left the exhaust; " + ObjectsFed + " object(s) fed", false);
			return;
		}
		if (bManual)
			return;
		USceneComponent Nozzle = AttachmentOf(Hose, Exhaust);
		const float Now = Time::GetGameTimeSeconds();
		if (FeedObject != nullptr)
		{
			UVacuumableComponent Vacuumable = VacuumableOf(FeedObject);
			if (Vacuumable != nullptr && !Vacuumable.bAffectedByVacuum)
			{
				ObjectsFed += 1;
				ItoLog::Info("HoseAssist", FeedObject.Name.ToString() + " sucked into " + Hose.Name.ToString() + " after " + int((Now - FeedSince) * 1000.f) + " ms ("
					+ ObjectsFed + " fed this task)");
				ItoContext::SetHose("" + ObjectsFed + " object(s) fed into " + Hose.Name.ToString());
				FeedObject = nullptr;
			}
			else if (!IsFeedable(FeedObject))
				FeedObject = nullptr;
			else if (Now - FeedSince > FeedTimeout)
			{
				const FVector ToObject = FeedObject.ActorLocation - Nozzle.WorldLocation;
				const float Error = FMath::RadiansToDegrees(FMath::Acos(FMath::Clamp(Nozzle.ForwardVector.DotProduct(ToObject.GetSafeNormal()), -1.f, 1.f)));
				ItoLog::Limited("hose:feed:miss:" + System::GetPathName(Hose), 10.f, "HoseAssist", FeedObject.Name.ToString() + " not sucked in " + int(FeedTimeout)
					+ " s (" + int(ToObject.Size()) + " uu from the nozzle, aim error " + int(Error) + " deg); the intake turns to another one");
				SkipFeedObject(Now);
				FeedObject = nullptr;
			}
		}
		if (FeedObject == nullptr)
		{
			FeedObject = PickFeedObject(Nozzle);
			FeedSince = Now;
			if (FeedObject != nullptr)
				ItoLog::Limited("hose:feed:pick:" + System::GetPathName(Hose), 5.f, "HoseAssist", "intake of " + Hose.Name.ToString() + " turns onto "
					+ FeedObject.Name.ToString() + ", " + int(FeedObject.ActorLocation.Distance(Nozzle.WorldLocation)) + " uu away");
		}
		if (FeedObject == nullptr)
			return;
		TargetPoint = FeedObject.ActorLocation;
		const FVector ToTarget = TargetPoint - Nozzle.WorldLocation;
		PinForward = ToTarget.GetSafeNormal();
	}

	FVector ObjectivePoint(AActor Target) const
	{
		AVacuumBoss Boss = Cast<AVacuumBoss>(Target);
		return Boss != nullptr ? Boss.CollisionBox.WorldLocation : Target.ActorLocation;
	}

	// A finished hose is offered again in the same flow direction only after the human has left it.
	bool IsHumanAround(AVacuumHoseActor Candidate) const
	{
		if (Candidate.FrontPlayer == Player || Candidate.BackPlayer == Player)
			return true;
		return EntranceOf(Candidate, Opposite(ExhaustOf(Candidate))).WorldLocation.Distance(Player.ActorLocation) < EngageDistance + 500.f;
	}

	// ------------------------------------------------------------------ task lifecycle

	FString StageText(UItoHoseCandidate Stage) const
	{
		FString Text = Stage.Hose.Name.ToString() + " stage " + Stage.Row.Order + " (" + Stage.Row.Source + ") -> " + Stage.Row.Target
			+ (Stage.bValidated ? ", arrival at " : ", no validated arrival, aimed at ") + ItoLog::Location(Stage.Point) + " on " + Stage.Floor;
		if (!Stage.Route.IsEmpty())
			Text += ", then " + int(Stage.Walk) + " uu on foot via " + Stage.Route;
		return Text;
	}

	// Degrees are the nozzle's world pitch. Only a validated landing had its whole flight swept.
	FString PlanText(UItoHoseCandidate Stage) const
	{
		const float Ceiling = PitchCeilingOf(Stage.Hose, Stage.Exhaust);
		FString Text = "planned pitch " + int(Stage.Pitch) + ", range " + int(Stage.Range) + " uu, nozzle limit "
			+ (Ceiling < ItoHoseAim::MaxPitch ? "observed at " + int(Ceiling) : "not observed yet");
		if (!Stage.bValidated)
			return "alternative aim without a validated landing: " + Text + " of " + int(Stage.Needed) + " uu needed (" + int(Stage.Range - Stage.Needed)
				+ " uu off the objective); planner: " + PlanIssue;
		return "validated landing, capsule-swept flight clear: " + Text + "; arrival "
			+ int(Math::ConstrainVectorToPlane(Stage.Point - Stage.Target.ActorLocation, FVector::UpVector).Size()) + " uu from the objective " + Stage.Row.Target + ", "
			+ int(Stage.Walk) + " uu to walk";
	}

	bool StartTask(UItoHoseCandidate Stage, FString Others)
	{
		const bool bShooting = Stage.Row.Source == "Receiver";
		const FString Role = bShooting ? "aims the exhaust for launched objects" : "aims the exhaust for the human's ride";
		FString Why = StageText(Stage) + "; evidence: " + Stage.Row.Evidence;
		if (!Others.IsEmpty())
			Why += "; other candidates in reach: " + Others;
		if (!ItoAssist::Acquire(Stage.Hose, "HoseAssist", Role, Why))
			return false;
		Current = Stage;
		Hose = Stage.Hose;
		Exhaust = Stage.Exhaust;
		Task = bShooting ? EItoHoseTask::Shooting : EItoHoseTask::Traversal;
		TargetActor = Stage.Target;
		TargetPoint = Stage.Point;
		ResetTracking();
		if (!bShooting)
			ItoLog::Info("HoseAssist", "predicted flight: LaunchForce " + int(Hose.LaunchForce) + ", LaunchMoveSpeed " + int(Hose.LaunchMoveSpeed) + ", gravity "
				+ int(HumanGravity()) + "; " + PlanText(Stage));
		FlightText = "";
		MountCompanion();
		return true;
	}

	// Started by the piston hold on the human's own ground pound, before the human reaches the intake: no intent check.
	bool StartPistonRide(AVacuumHoseActor Candidate, bool bAssist = false)
	{
		FString Reason = "";
		const EVacuumMountLocation Blowing = ExhaustOf(Candidate);
		if (ItoAssist::IsBusy())
			Reason = "the companion is busy with " + ItoAssist::Describe();
		else if (CanCompanionHelp(Reason))
		{
			if (!ItoHoseAim::IsEndControllable(Candidate, Blowing))
				Reason = "its blowing " + EndName(Blowing) + " end cannot be held now";
			else if (RiderOf(Candidate, Blowing) != nullptr)
				Reason = "its blowing " + EndName(Blowing) + " end is taken by " + ItoLog::PlayerName(RiderOf(Candidate, Blowing));
		}
		if (!Reason.IsEmpty())
		{
			ItoPistonHold::RideRefused(Candidate, Reason);
			ItoAssist::RefuseAssist("Hose", Candidate.Name.ToString() + " ride: " + Reason);
			return false;
		}
		FString Planned = "";
		UItoHoseCandidate Stage = StageCandidate(Candidate, false, Planned);
		FString How = "planned landing";
		if (Stage == nullptr)
		{
			PlanIssue = Planned;
			Stage = DirectStage(Candidate, Reason);
			How = "aimed straight at the objective floor, the landing planner found none (" + Planned + ")";
		}
		if (Stage == nullptr)
		{
			ItoPistonHold::RideRefused(Candidate, "no stage target to aim at: " + Planned + "; " + Reason);
			ItoAssist::RefuseAssist("Hose", Candidate.Name.ToString() + " ride: no stage target to aim at (" + Planned + ")");
			return false;
		}
		if (bAssist)
			ItoAssist::GrantAssist();
		if (!StartTask(Stage, ""))
		{
			ItoPistonHold::RideRefused(Candidate, "the assist lease is taken: " + ItoAssist::Describe());
			ItoAssist::RefuseAssist("Hose", Candidate.Name.ToString() + " ride: the assist lease is taken (" + ItoAssist::Describe() + ")");
			return false;
		}
		bPistonRide = true;
		ItoPistonHold::RideStarted(Candidate, How + "; " + StageText(Stage));
		return true;
	}

	// The piston was activated while the companion still keeps a hose end (after a switch, a hand-off or the D-pad): on the
	// ride hose itself the kept end becomes the aimed ride; on another hose the kept end is let go and the ride starts next tick.
	void TakeRideOver()
	{
		AVacuumHoseActor Ride = ItoPistonHold::RideHose();
		if (Ride == nullptr || (Task == EItoHoseTask::Traversal && Hose == Ride))
		{
			if (Ride != nullptr && !bPistonRide)
			{
				ItoPistonHold::TakeRideRequest();
				bPistonRide = true;
				ItoPistonHold::RideStarted(Ride, "the companion already aims " + Ride.Name.ToString() + " for the ride");
			}
			return;
		}
		if (Hose == Ride && Exhaust == ExhaustOf(Ride) && (IsKeptTask() || bManual))
		{
			ItoPistonHold::TakeRideRequest();
			ConvertToRide("the human activated the piston launcher while the companion kept the exhaust");
			return;
		}
		if (Task == EItoHoseTask::Vane || IsKeptTask() || Hose == Ride)
			FinishTask("the human activated the piston launcher; the companion leaves " + Hose.Name.ToString() + " for " + Ride.Name.ToString(), false);
	}

	// The exhaust the companion already holds becomes the aimed ride: same end, no dismount, the lease changes family.
	bool ConvertToRide(FString Why, bool bAssist = false)
	{
		FString Planned = "";
		UItoHoseCandidate Stage = StageCandidate(Hose, false, Planned);
		FString How = "planned landing";
		if (Stage == nullptr)
		{
			FString Direct = "";
			PlanIssue = Planned;
			Stage = DirectStage(Hose, Direct);
			How = "aimed straight at the objective floor, the landing planner found none (" + Planned + ")";
		}
		if (Stage == nullptr)
		{
			ItoPistonHold::RideRefused(Hose, "no stage target to aim at: " + Planned);
			ItoAssist::RefuseAssist("Hose", Hose.Name.ToString() + " ride: no stage target to aim at (" + Planned + ")");
			return false;
		}
		const FString Previous = ItoAssist::CurrentFamily();
		ItoAssist::Release(Hose, "the ride takes over from " + Previous + ": " + Why);
		if (bAssist)
			ItoAssist::GrantAssist();
		if (!ItoAssist::Acquire(Hose, "HoseAssist", "aims the exhaust for the human's ride", Why + "; " + StageText(Stage)))
		{
			ItoPistonHold::RideRefused(Hose, "the assist lease was refused: " + ItoAssist::Describe());
			ItoAssist::RefuseAssist("Hose", Hose.Name.ToString() + " ride: the assist lease was refused");
			FinishTask("the ride could not take over the held end", true);
			return false;
		}
		Current = Stage;
		Task = EItoHoseTask::Traversal;
		TargetActor = Stage.Target;
		TargetPoint = Stage.Point;
		bManual = false;
		bAimSettled = false;
		bAimTarget = false;
		RangeIntegral = 0.f;
		ResetRide();
		bPistonRide = true;
		ItoAssist::SetPhase(Hose, EItoAssistPhase::Holding, "companion aims the " + EndName(Exhaust) + " end at the planned landing");
		ItoPistonHold::RideStarted(Hose, How + "; " + StageText(Stage));
		return true;
	}

	// The first open stage target, aimed at its own floor with the nearest pitch the launch model allows.
	UItoHoseCandidate DirectStage(AVacuumHoseActor Candidate, FString& OutReason)
	{
		const bool bFrontBlows = Candidate.FrontVacuumMode == EVacuumMode::Blow;
		TArray<FItoHoseStageRow> Rows;
		ItoMechanisms::StagesOf(ItoMechanisms::PackageOf(Candidate), Candidate.Name.ToString(), bFrontBlows, Rows);
		const EVacuumMountLocation CandidateExhaust = ExhaustOf(Candidate);
		for (const FItoHoseStageRow& Row : Rows)
		{
			if (Row.Source == "Receiver")
				continue;
			AActor Target = ItoMechanisms::LevelActor(Candidate, Row.Target);
			FString Done = "";
			if (Target == nullptr || IsConsumed(Candidate, Row, Target, Done))
				continue;
			FVector Goal;
			FString Floor = "";
			if (!ObjectiveFloor(Target, Goal, Floor))
				continue;
			const FVector Attach = LaunchBaseOf(Candidate, CandidateExhaust);
			float Pitch = 0.f;
			float Range = 0.f;
			const bool bExact = ItoHoseAim::SolvePitch(Math::ConstrainVectorToPlane(Goal - Attach, FVector::UpVector).Size(), Goal.Z - Attach.Z,
				LaunchPointOf(Candidate, CandidateExhaust).RelativeLocation.X, Candidate.LaunchForce, Candidate.LaunchMoveSpeed, HumanGravity(), Pitch, Range,
				PitchCeilingOf(Candidate, CandidateExhaust));
			UItoHoseCandidate Found = Cast<UItoHoseCandidate>(NewObject(this, UItoHoseCandidate::StaticClass()));
			Found.Hose = Candidate;
			Found.Exhaust = CandidateExhaust;
			Found.Row = Row;
			Found.Target = Target;
			Found.Point = Goal;
			Found.bValidated = false;
			Found.Needed = Math::ConstrainVectorToPlane(Goal - Attach, FVector::UpVector).Size();
			Found.Floor = Floor + (bExact ? "" : " (out of reach at the nearest pitch)");
			Found.Pitch = Pitch;
			Found.Range = Range;
			return Found;
		}
		OutReason = "no open stage target with a floor";
		return nullptr;
	}

	// After a switch the new companion may still hold a hose end: it keeps it where it is and the D-pad steers it.
	bool StartHoldIfHeld()
	{
		AHazePlayerCharacter Other = Companion();
		AVacuumHoseActor Held;
		EVacuumMountLocation End = EVacuumMountLocation::Front;
		if (Other == nullptr || IsPlayerDead(Other) || !ItoHoseAim::HeldEnd(Other, Held, End))
			return false;
		if (ItoAssist::IsBusy() && !(ItoAssist::Owns(Held) && ItoAssist::CurrentFamily() == "Hold"))
			return false;
		ItoAssist::Release(Held, "the hose adapter takes over the held end");
		if (!ItoAssist::Acquire(Held, "HoseHold", "keeps the hose end where it is; the D-pad steers it", ItoLog::PlayerName(Other) + " holds the " + EndName(End)
			+ " end without input", nullptr, EItoAssistMode::Hold))
			return false;
		Current = nullptr;
		Hose = Held;
		Exhaust = End;
		Task = Held.bBossHose && End != ExhaustOf(Held) ? EItoHoseTask::Feed : EItoHoseTask::Hold;
		TargetActor = nullptr;
		FeedObject = nullptr;
		ResetTracking();
		PinAtNozzle();
		Hose.bItoAssistSteering = true;
		Hose.ItoAssistStick = FVector2D::ZeroVector;
		bMounted = true;
		ItoAssist::SetPhase(Hose, EItoAssistPhase::Holding, "companion " + ItoLog::PlayerName(Other) + " keeps the " + EndName(End) + " end of " + Hose.Name.ToString()
			+ " at pitch " + int(AttachmentOf(Hose, End).WorldRotation.Pitch));
		return true;
	}

	bool IsKeptTask() const
	{
		return Task == EItoHoseTask::HandOff || Task == EItoHoseTask::Hold;
	}

	void PinAtNozzle()
	{
		PinForward = AttachmentOf(Hose, Exhaust).ForwardVector;
		TargetPoint = AttachmentOf(Hose, Exhaust).WorldLocation + PinForward * 1000.f;
	}

	// ------------------------------------------------------------------ Assist Puzzle

	// The hose task of the puzzle in context, started or recovered now. Evidence first: the piston the human raised, the
	// hose end the human holds; only without either a nearby staged hose or weather vane is considered.
	void AssistPuzzle()
	{
		AVacuumHoseActor Ride = ItoPistonHold::OpenRideHose(Player);
		AVacuumHoseActor Held;
		EVacuumMountLocation HeldBy = EVacuumMountLocation::Front;
		const bool bHumanHolds = ItoHoseAim::HeldEnd(Player, Held, HeldBy);
		AVacuumHoseActor Evident = bHumanHolds ? Held : Ride;
		// Without a held end or raised piston, the human's own interaction (double interaction, pounded button) answers first.
		if (Evident == nullptr && ItoAssist::AssistAge() < WeakEvidenceDelay)
		{
			HandledAssist = 0;
			return;
		}
		FString Reason = "";
		if (!CanCompanionHelp(Reason))
		{
			ItoAssist::RefuseAssist("Hose", Reason);
			return;
		}
		if (Hose != nullptr)
		{
			if (Evident != nullptr && Evident != Hose)
			{
				ItoLog::Info("HoseAssist", "Assist Puzzle: the companion's task on " + Hose.Name.ToString() + " is not the current puzzle (" + Evident.Name.ToString()
					+ "); it ends safely and the right one starts");
				FinishTask("Assist Puzzle moved the companion to " + Evident.Name.ToString(), false);
				HandledAssist = 0;
				AssistRetryAt = Time::GetRealTimeSeconds() + AssistRetryDelay;
				return;
			}
			RecoverTask(Ride);
			return;
		}
		if (Evident != nullptr && ItoAssist::IsBusy() && !ItoAssist::IsUserTask())
		{
			ItoLog::Info("HoseAssist", "Assist Puzzle: " + ItoAssist::Describe() + " is not the current puzzle (" + Evident.Name.ToString() + "); it is cleared");
			ItoAssist::ForceClear("Assist Puzzle: the current puzzle is " + Evident.Name.ToString());
			HandledAssist = 0;
			AssistRetryAt = Time::GetRealTimeSeconds() + AssistRetryDelay;
			return;
		}
		if (ItoAssist::IsBusy())
		{
			ItoAssist::RefuseAssist("Hose", "the companion is busy with " + ItoAssist::Describe() + " and no hose is in use");
			return;
		}
		if (bHumanHolds)
		{
			AssistHeldHose(Held, HeldBy);
			return;
		}
		if (Ride != nullptr)
		{
			if (StartPistonRide(Ride, true))
				ItoAssist::AcceptAssist("Hose", Ride, "aiming " + Ride.Name.ToString() + " at the next platform");
			return;
		}
		if (AssistNearbyStage() || AssistVane())
			return;
		ItoAssist::RefuseAssist("Hose", "no held hose end, raised piston, staged hose intake or weather vane near the human");
	}

	// The human holds one end: the companion takes the other one, with the role that end has.
	void AssistHeldHose(AVacuumHoseActor Held, EVacuumMountLocation HeldBy)
	{
		const EVacuumMountLocation Blowing = ExhaustOf(Held);
		const EVacuumMountLocation Free = Opposite(HeldBy);
		if (Held.bBossHose)
		{
			AVacuumBoss Boss = FindBoss();
			if (Boss == nullptr || Boss.bStunned)
			{
				ItoAssist::RefuseAssist("Hose", Boss == nullptr ? "no vacuum boss is loaded" : "the boss is stunned: its eyes are sucked through the arm interaction now");
				return;
			}
			if (RiderOf(Held, Free) != nullptr || !ItoHoseAim::IsEndControllable(Held, Free))
			{
				ItoAssist::RefuseAssist("Hose", Held.Name.ToString() + " " + EndName(Free) + " end is not free in this round");
				return;
			}
			ItoAssist::GrantAssist();
			if (Free == Blowing)
			{
				StartBossShooting(Held, Boss, Blowing);
				if (Hose == Held)
					ItoAssist::AcceptAssist("Hose", Held, "aiming the exhaust at the boss");
			}
			else if (StartFeed(Held, Free, "Assist Puzzle: the human holds the exhaust of " + Held.Name.ToString()))
				ItoAssist::AcceptAssist("Hose", Held, "sucking landed bombs into the intake");
			if (Hose == nullptr)
				ItoAssist::RefuseAssist("Hose", Held.Name.ToString() + ": the assist lease was refused (" + ItoAssist::Describe() + ")");
			return;
		}
		UVacuumShootingComponent Shooting = UVacuumShootingComponent::Get(Held);
		const bool bShooting = Shooting != nullptr && Shooting.ShootingNozzle == Blowing;
		if (bShooting && HeldBy != Blowing)
		{
			FString Reason = "";
			UItoHoseCandidate Stage = StageCandidate(Held, true, Reason);
			if (Stage == nullptr)
			{
				ItoAssist::RefuseAssist("Hose", Held.Name.ToString() + " exhaust: " + Reason);
				return;
			}
			ItoAssist::GrantAssist();
			if (StartTask(Stage, ""))
				ItoAssist::AcceptAssist("Hose", Held, "aiming the exhaust at " + Stage.Row.Target);
			return;
		}
		if (bShooting)
		{
			ItoAssist::GrantAssist();
			if (StartFeedIfFree(Held, Free, "Assist Puzzle: the human holds the exhaust of " + Held.Name.ToString()))
				ItoAssist::AcceptAssist("Hose", Held, "sucking loose objects into the intake");
			return;
		}
		if (HeldBy == Blowing && ItoHoseAim::IsEndControllable(Held, Blowing))
		{
			ItoAssist::RequestHandOff(Held);
			ItoAssist::GrantAssist();
			StartHandOff(Cast<AVacuumHoseActor>(ItoAssist::TakeHandOffRequest()));
			if (Hose == Held)
				ItoAssist::AcceptAssist("Hose", Held, "taking the exhaust from the human; walk into the intake to ride");
			else
				ItoAssist::RefuseAssist("Hose", Held.Name.ToString() + ": the hand-off was refused");
			return;
		}
		ItoAssist::RefuseAssist("Hose", "the human holds the " + EndName(HeldBy) + " end of " + Held.Name.ToString() + ", which has no part for the companion");
	}

	// A staged hose the human is at, without the two-scan confirmation or the rest after a finished stage.
	bool AssistNearbyStage()
	{
		TArray<AActor> Hoses;
		Gameplay::GetAllActorsOfClass(AVacuumHoseActor::StaticClass(), Hoses);
		UItoHoseCandidate Best;
		for (AActor Actor : Hoses)
		{
			AVacuumHoseActor Candidate = Cast<AVacuumHoseActor>(Actor);
			if (Candidate == nullptr || Candidate.bBossHose || Candidate.IsActorDisabled() || Candidate.GetDistanceTo(Player) > ScanRadius)
				continue;
			if (!ItoMechanisms::HasStages(ItoMechanisms::PackageOf(Candidate), Candidate.Name.ToString()))
				continue;
			const EVacuumMountLocation CandidateExhaust = ExhaustOf(Candidate);
			if (!ItoHoseAim::IsEndControllable(Candidate, CandidateExhaust) || RiderOf(Candidate, CandidateExhaust) != nullptr)
			{
				ItoAssist::RefuseAssist("Hose", Candidate.Name.ToString() + " blowing end cannot be held now");
				continue;
			}
			float Distance = 0.f;
			FString Kind = "";
			FString Reason = "";
			if (!HasIntent(Candidate, Opposite(CandidateExhaust), Distance, Kind, Reason))
			{
				if (Distance <= EngageDistance * 2.f)
					ItoAssist::RefuseAssist("Hose", Candidate.Name.ToString() + ": " + Reason);
				continue;
			}
			UItoHoseCandidate Found = StageCandidate(Candidate, false, Reason);
			if (Found == nullptr)
			{
				ItoAssist::RefuseAssist("Hose", Candidate.Name.ToString() + ": " + Reason);
				continue;
			}
			Found.IntakeDistance = Distance;
			if (Best == nullptr || Found.IntakeDistance < Best.IntakeDistance)
				Best = Found;
		}
		if (Best == nullptr)
			return false;
		RestingHose = nullptr;
		Pending = nullptr;
		ItoAssist::GrantAssist();
		if (!StartTask(Best, ""))
		{
			ItoAssist::RefuseAssist("Hose", Best.Hose.Name.ToString() + ": the assist lease was refused");
			return false;
		}
		ItoAssist::AcceptAssist("Hose", Best.Hose, "aiming " + Best.Hose.Name.ToString() + " at " + Best.Row.Target);
		return true;
	}

	bool AssistVane()
	{
		AVacuumChandelier Found = NearestChandelier();
		if (Found == nullptr)
			return false;
		const FVector Offset = Player.ActorLocation - Found.ActorLocation;
		if (Offset.Size2D() > VaneZone || FMath::Abs(Offset.Z) > VaneZoneHeight)
			return false;
		AVacuumHoseActor Blower = VaneHose(Found);
		if (Blower == nullptr || RiderOf(Blower, ExhaustOf(Blower)) != nullptr)
		{
			ItoAssist::RefuseAssist("Hose", Found.Name.ToString() + ": no free blowing hose end faces it");
			return false;
		}
		RestingHose = nullptr;
		ItoAssist::GrantAssist();
		if (!ItoAssist::Acquire(Blower, "WeatherVane", "blows the vanes of " + Found.Name.ToString() + " with the " + EndName(ExhaustOf(Blower)) + " end",
			"Assist Puzzle near " + Found.Name.ToString()))
		{
			ItoAssist::RefuseAssist("Hose", Found.Name.ToString() + ": the assist lease was refused");
			return false;
		}
		Current = nullptr;
		Hose = Blower;
		Exhaust = ExhaustOf(Blower);
		Task = EItoHoseTask::Vane;
		Chandelier = Found;
		Vane = nullptr;
		TargetActor = nullptr;
		bHumanRode = false;
		OffRideTime = 0.f;
		ResetTracking();
		PinAtNozzle();
		ItoAssist::AcceptAssist("Hose", Blower, "blowing on the weather vane of " + Found.Name.ToString());
		return true;
	}

	// The task in progress is the right one: re-evaluated now, recovered when stuck, never duplicated.
	void RecoverTask(AVacuumHoseActor Ride)
	{
		if (!ItoAssist::Owns(Hose))
		{
			FinishTask("the assist lease was lost", true);
			HandledAssist = 0;
			AssistRetryAt = Time::GetRealTimeSeconds() + AssistRetryDelay;
			return;
		}
		if (Hose == Ride && Exhaust == ExhaustOf(Hose) && (IsKeptTask() || bManual))
		{
			if (ConvertToRide("Assist Puzzle on the piston launcher", true))
				ItoAssist::AcceptAssist("Hose", Hose, "aiming " + Hose.Name.ToString() + " at the next platform");
			return;
		}
		if (!bMounted && Task != EItoHoseTask::Vane && RiderOf(Hose, Exhaust) == nullptr)
		{
			MountCompanion();
			ItoAssist::AcceptAssist("Hose", Hose, "taking the " + EndName(Exhaust) + " end of " + Hose.Name.ToString());
			return;
		}
		if (Hose.bBossHose && Task == EItoHoseTask::Hold && Exhaust != ExhaustOf(Hose))
		{
			Task = EItoHoseTask::Feed;
			FeedObject = nullptr;
			bManual = false;
			ItoAssist::AcceptAssist("Hose", Hose, "sucking landed bombs into the intake");
			return;
		}
		if (Task == EItoHoseTask::Hold && Exhaust == ExhaustOf(Hose))
		{
			FString Reason = "";
			UItoHoseCandidate Stage = StageCandidate(Hose, false, Reason);
			if (Stage != nullptr)
			{
				Current = Stage;
				Task = EItoHoseTask::Traversal;
				TargetActor = Stage.Target;
				TargetPoint = Stage.Point;
				bManual = false;
				bAimSettled = false;
				RangeIntegral = 0.f;
				ResetRide();
				ItoAssist::SetMode(Hose, EItoAssistMode::Auto, "Assist Puzzle aims the held exhaust at its stage");
				ItoAssist::AcceptAssist("Hose", Hose, "aiming " + Hose.Name.ToString() + " at " + Stage.Row.Target);
				return;
			}
			ItoAssist::AcceptAssist("Hose", Hose, "keeping the " + EndName(Exhaust) + " end of " + Hose.Name.ToString() + " (" + Reason + ")");
			return;
		}
		if (bManual)
		{
			bManual = false;
			bAimTarget = false;
			ItoAssist::ResetManualLog();
		}
		bAimSettled = false;
		RangeIntegral = 0.f;
		if (Task == EItoHoseTask::Traversal && Current != nullptr && !bHumanEntered)
		{
			Plans.Empty();
			FString Reason = "";
			UItoHoseCandidate Stage = StageCandidate(Hose, false, Reason);
			if (Stage != nullptr)
			{
				Current = Stage;
				TargetActor = Stage.Target;
				TargetPoint = Stage.Point;
			}
			ItoAssist::AcceptAssist("Hose", Hose, "re-aiming " + Hose.Name.ToString() + " at " + Current.Row.Target);
			return;
		}
		if (Task == EItoHoseTask::Feed)
			FeedObject = nullptr;
		if (Task == EItoHoseTask::Vane)
			Vane = nullptr;
		ItoAssist::AcceptAssist("Hose", Hose, TaskName(Task) + " on " + Hose.Name.ToString());
	}

	// ------------------------------------------------------------------ manual control

	// Any steerable hose near the human, in sight and on the human's floor: no catalog row, target or landing is needed.
	void StartManual()
	{
		FString Reason = "";
		if (ItoAssist::IsBusy())
		{
			ItoAssist::RefuseManual("Hose", "the companion is busy with " + ItoAssist::Describe());
			return;
		}
		if (!CanCompanionHelp(Reason))
		{
			ItoAssist::RefuseManual("Hose", Reason);
			return;
		}
		TArray<AActor> Hoses;
		Gameplay::GetAllActorsOfClass(AVacuumHoseActor::StaticClass(), Hoses);
		AVacuumHoseActor Best;
		float BestDistance = ManualReach;
		// The hose of the puzzle the human is working on wins over a nearer, unrelated one.
		AVacuumHoseActor InContext = ItoPistonHold::RideHose();
		if (InContext != nullptr && ManualRefusal(InContext).IsEmpty())
		{
			Hoses.Empty();
			Hoses.Add(InContext);
			BestDistance = BIG_NUMBER;
		}
		FString Nearest = "";
		float NearestDistance = BIG_NUMBER;
		FString Others = "";
		for (AActor Actor : Hoses)
		{
			AVacuumHoseActor Candidate = Cast<AVacuumHoseActor>(Actor);
			if (Candidate == nullptr || Candidate.IsActorDisabled())
				continue;
			const float Distance = ManualDistance(Candidate);
			if (Distance > ManualReach && Candidate != InContext)
				continue;
			const FString Why = ManualRefusal(Candidate);
			if (!Why.IsEmpty())
			{
				if (Distance < NearestDistance)
				{
					NearestDistance = Distance;
					Nearest = Candidate.Name.ToString() + " " + Why;
				}
				continue;
			}
			if (Best != nullptr)
				Others += (Others.IsEmpty() ? "" : ", ") + (Distance < BestDistance ? Best.Name.ToString() : Candidate.Name.ToString());
			if (Best == nullptr || Distance < BestDistance)
			{
				Best = Candidate;
				BestDistance = Distance;
			}
		}
		if (Best == nullptr)
		{
			ItoAssist::RefuseManual("Hose", Nearest.IsEmpty() ? "no hose within " + int(ManualReach) + " uu of the human" : "nearest hose " + Nearest);
			return;
		}
		const EVacuumMountLocation End = ExhaustOf(Best);
		FString Why = "D-pad near the hose, " + int(BestDistance) + " uu from the human; no automatic target needed";
		if (!Others.IsEmpty())
			Why += "; other hoses in reach: " + Others;
		if (!ItoAssist::Acquire(Best, "HoseManual", "holds the blowing end; the D-pad aims it", Why, nullptr, EItoAssistMode::Manual))
		{
			ItoAssist::RefuseManual("Hose", "the assist lease is taken: " + ItoAssist::Describe());
			return;
		}
		Current = nullptr;
		Hose = Best;
		Exhaust = End;
		Task = EItoHoseTask::Hold;
		TargetActor = nullptr;
		ResetTracking();
		PinAtNozzle();
		MountCompanion();
		ItoAssist::AcceptManual("Hose", Best, "the companion takes the blowing " + EndName(End) + " end; D-pad up/down raises/lowers it, left/right turns it; "
			+ "released, it stays; walk into the " + EndName(Opposite(End)) + " end to ride it");
	}

	float ManualDistance(AVacuumHoseActor Candidate) const
	{
		return FMath::Min(Candidate.FrontEntrance.WorldLocation.Distance(Player.ActorLocation), Candidate.BackEntrance.WorldLocation.Distance(Player.ActorLocation));
	}

	FString ManualRefusal(AVacuumHoseActor Candidate) const
	{
		const EVacuumMountLocation End = ExhaustOf(Candidate);
		if (!ItoHoseAim::IsEndControllable(Candidate, End))
			return "cannot be steered at its blowing " + EndName(End) + " end (static or interaction disabled)";
		AHazePlayerCharacter Rider = RiderOf(Candidate, End);
		if (Rider == Player)
			return "has the human on its blowing end; leave it, or hand it over with the bypass chord";
		if (Rider != nullptr)
			return "has its blowing end taken";
		const FVector Near = NearestEntrance(Candidate);
		if (FMath::Abs(Near.Z - Player.ActorLocation.Z) > ManualHeight)
			return "is " + int(Near.Z - Player.ActorLocation.Z) + " uu above or below the human";
		FString Blocker = "";
		if (!IsInSight(Candidate, Blocker))
			return "is behind " + Blocker;
		return "";
	}

	FVector NearestEntrance(AVacuumHoseActor Candidate) const
	{
		const FVector Front = Candidate.FrontEntrance.WorldLocation;
		const FVector Back = Candidate.BackEntrance.WorldLocation;
		return Front.Distance(Player.ActorLocation) <= Back.Distance(Player.ActorLocation) ? Front : Back;
	}

	// Either end or the blowing nozzle visible from the human, so hoses behind walls or in another room are never taken.
	bool IsInSight(AVacuumHoseActor Candidate, FString& OutBlocker) const
	{
		TArray<FVector> Points;
		Points.Add(Candidate.FrontEntrance.WorldLocation);
		Points.Add(Candidate.BackEntrance.WorldLocation);
		Points.Add(AttachmentOf(Candidate, ExhaustOf(Candidate)).WorldLocation);
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Companion());
		Ignore.Add(Candidate);
		for (FVector Point : Points)
		{
			FHitResult Hit;
			System::LineTraceSingle(Player.ActorLocation + FVector(0.f, 0.f, 80.f), Point, ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Hit, true);
			if (!Hit.bBlockingHit || Hit.Location.Distance(Point) <= 150.f)
				return true;
			OutBlocker = ItoLog::Describe(Hit.Actor);
		}
		return false;
	}

	// The D-pad on a hose the companion is still mounting or aiming automatically: the human's aim wins from now on.
	void TakeOverManually()
	{
		if (Task == EItoHoseTask::Traversal || Task == EItoHoseTask::Shooting)
		{
			bManual = true;
			bAimSettled = false;
			ItoAssist::SetMode(Hose, EItoAssistMode::Manual, "D-pad pressed; automatic aim suspended until the companion command is tapped");
		}
		ItoAssist::AcceptManual("Hose", Hose, "the companion keeps the " + EndName(Exhaust) + " end; the D-pad aims it");
	}

	void StartHandOff(AVacuumHoseActor Requested)
	{
		EVacuumMountLocation End = EVacuumMountLocation::Front;
		if (Requested.BackPlayer == Player)
			End = EVacuumMountLocation::Back;
		else if (Requested.FrontPlayer != Player)
		{
			ItoLog::Warning("HoseAssist", "hand-off refused: the human no longer holds " + Requested.Name.ToString());
			return;
		}
		if (!ItoAssist::Acquire(Requested, "HoseHandOff", "holds the hose end where the human left it", "requested with the bypass chord at the " + EndName(End) + " end"))
			return;
		Current = nullptr;
		Hose = Requested;
		Exhaust = End;
		Task = EItoHoseTask::HandOff;
		TargetActor = nullptr;
		PinAtNozzle();
		ResetTracking();
		Player.SetCapabilityActionState(n"ThrownOffHose", EHazeActionState::Active);
		ItoLog::Info("HoseAssist", "hand-off: pinned " + EndName(End) + " end of " + Hose.Name.ToString() + " facing " + ItoLog::Location(PinForward * 100.f)
			+ " (pitch " + int(AttachmentOf(Hose, End).WorldRotation.Pitch) + "); the companion takes it once the human is off");
	}

	void ResetTracking()
	{
		RangeIntegral = 0.f;
		bAimSettled = false;
		bMounted = false;
		bManual = false;
		bAimTarget = false;
		CeilingWatch = 0.f;
		ResetRide();
	}

	void ResetRide()
	{
		FarTime = 0.f;
		LandedTime = 0.f;
		bHumanEntered = false;
		bHumanLaunched = false;
	}

	void MountCompanion()
	{
		AHazePlayerCharacter Other = Companion();
		const float MountDistance = AttachmentOf(Hose, Exhaust).WorldLocation.Distance(Other.ActorLocation);
		if (Exhaust == EVacuumMountLocation::Front)
			Hose.OnFrontTriggerActivated(Hose.FrontInteractionComp, Other);
		else
			Hose.OnBackTriggerActivated(Hose.BackInteractionComp, Other);
		Hose.bItoAssistSteering = true;
		Hose.ItoAssistStick = FVector2D::ZeroVector;
		bMounted = true;
		ItoAssist::SetPhase(Hose, EItoAssistPhase::Engaging, "companion " + ItoLog::PlayerName(Other) + " mounts the " + EndName(Exhaust) + " end from "
			+ int(MountDistance) + " uu");
	}

	void UpdateTask(float DeltaTime)
	{
		AHazePlayerCharacter Other = Companion();
		if (!ItoAssist::Owns(Hose))
		{
			FinishTask("the assist lease was taken over", true);
			return;
		}
		if (Other == nullptr || IsPlayerDead(Other))
		{
			FinishTask("the companion is gone", true);
			return;
		}
		if (IsPlayerDead(Player) && !IsKeptTask())
		{
			FinishTask("the human died", true);
			return;
		}
		if (ItoAssist::TakeReleaseRequest(Hose))
		{
			FinishTask(Task == EItoHoseTask::HandOff ? "the human released the hand-off" : "the human asked the companion to let go", false);
			return;
		}
		if (Other.bIsControlledByCutscene || Player.bIsControlledByCutscene)
		{
			Hose.ItoAssistStick = FVector2D::ZeroVector;
			return;
		}
		if (bMounted && ItoAssist::PhaseOf(Hose) != EItoAssistPhase::Engaging && IsBossRoundOver())
		{
			FinishTask("the boss bomb round is over (the boss is stunned, or the level threw the companion off and disabled the end)", false);
			return;
		}
		if (!bMounted)
		{
			if (Task == EItoHoseTask::Vane)
				ApproachVaneHose();
			else
				UpdateHandOffMount();
			return;
		}
		const float Elapsed = ItoAssist::PhaseTime(Hose);
		if (RiderOf(Hose, Exhaust) != Other)
		{
			if (ItoAssist::PhaseOf(Hose) == EItoAssistPhase::Engaging && Elapsed < MountTimeout)
				return;
			FinishTask(ItoAssist::PhaseOf(Hose) == EItoAssistPhase::Engaging ? "the companion did not mount the " + EndName(Exhaust) + " end" : "the companion left the hose end", true);
			return;
		}
		if (ItoAssist::PhaseOf(Hose) == EItoAssistPhase::Engaging)
		{
			if (!Other.IsAnyCapabilityActive(UControlVacuumCapability::StaticClass()))
			{
				if (Elapsed > MountTimeout)
					FinishTask("the companion has no active hose control", true);
				return;
			}
			ItoAssist::SetPhase(Hose, EItoAssistPhase::Holding, "companion holds the " + EndName(Exhaust) + " end");
		}
		if (Task == EItoHoseTask::Traversal && !bManual && ItoAssist::PhaseOf(Hose) == EItoAssistPhase::Holding
			&& ItoAssist::PhaseTime(Hose) > (bPistonRide ? PistonRideTimeout : TaskTimeout) && !IsHumanInHose() && !IsHumanLaunched())
		{
			FinishTask("the human did not enter the intake for " + int(bPistonRide ? PistonRideTimeout : TaskTimeout) + " s", true);
			return;
		}

		UpdateRemote();
		if (Task == EItoHoseTask::Shooting)
			TrackShooting();
		else if (Task == EItoHoseTask::Feed)
			TrackFeed();
		else if (Task == EItoHoseTask::Vane)
			TrackVane(DeltaTime);
		else
			TrackRide(DeltaTime);
		if (Hose != nullptr)
		{
			Steer(DeltaTime);
			PublishAim();
		}
	}

	FString TaskName(EItoHoseTask Of) const
	{
		if (Of == EItoHoseTask::Traversal)
			return "aim the exhaust for the human's ride";
		if (Of == EItoHoseTask::Shooting)
			return "aim the exhaust for launched objects";
		if (Of == EItoHoseTask::Feed)
			return "turn the intake onto loose objects";
		if (Of == EItoHoseTask::HandOff)
			return "hold the end the human left";
		if (Of == EItoHoseTask::Hold)
			return "keep the held end where it is";
		if (Of == EItoHoseTask::Vane)
			return "blow on the weather vane";
		return "none";
	}

	FString AimText(FVector Direction) const
	{
		const FRotator Rotation = Direction.Rotation();
		return "pitch " + int(Rotation.Pitch) + ", yaw " + int(Rotation.Yaw);
	}

	FString RiderText() const
	{
		AHazePlayerCharacter Rider = RiderOf(Hose, Exhaust);
		if (Rider == nullptr)
			return " free";
		return Rider == Companion() ? " held by the companion" : " held by the human";
	}

	FString ActionTarget(bool bPinned) const
	{
		if (Task == EItoHoseTask::Feed)
			return FeedObject != nullptr ? FeedObject.Name.ToString() : "no loose object in reach";
		if (TargetActor != nullptr)
			return TargetActor.Name.ToString() + " at " + ItoLog::Location(TargetPoint);
		return bPinned ? "held direction" : ItoLog::Location(TargetPoint);
	}

	// HUD telemetry a few times a second: requested and actual nozzle direction, never logged per frame.
	void PublishAim()
	{
		const float Now = Time::GetRealTimeSeconds();
		if (Now - AimPublished < AimPublishInterval)
			return;
		AimPublished = Now;
		USceneComponent Nozzle = AttachmentOf(Hose, Exhaust);
		const bool bPinned = IsKeptTask() || bManual || Task == EItoHoseTask::Vane || Task == EItoHoseTask::Feed;
		const FVector ToTarget = TargetPoint - Nozzle.WorldLocation;
		const FVector Wanted = bPinned ? PinForward : ToTarget.GetSafeNormal();
		ItoContext::SetAction(TaskName(Task) + (bManual ? " (D-pad)" : ""), ItoAssist::PhaseName(ItoAssist::PhaseOf(Hose)) + (bAimSettled ? ", aim settled" : ""),
			EndName(Exhaust) + " end of " + Hose.Name.ToString() + RiderText(), ActionTarget(bPinned));
		const bool bPlanned = Current != nullptr && Task == EItoHoseTask::Traversal && !bPinned;
		ItoContext::SetAim(bPlanned ? "nozzle pitch " + int(Current.Pitch) + " (the straight line to the target has " + AimText(Wanted) + ")" : AimText(Wanted),
			AimText(Nozzle.ForwardVector));
		ItoContext::SetHosePlan(bPlanned ? PlanText(Current) + "; aim " + (bAimSettled ? "settled" : "not settled") : TaskName(Task));
	}

	// The D-pad turns an automatic aim into a manual one; held and handed-off ends are already the human's.
	void UpdateRemote()
	{
		if (CVar_ItoRemoteControl.GetInt() == 0 || RiderOf(Hose, Exhaust) != Companion())
			return;
		ItoAssist::NoteRemoteTarget(Hose, "Hose");
		if (!ItoAssist::IsRemotePressed())
			return;
		ItoAssist::NoteManual(Hose, "Hose", "D-pad up/down raises/lowers the " + EndName(Exhaust) + " nozzle, left/right turns it toward the camera's side; released, it stays");
		if (bManual || IsKeptTask())
			return;
		bManual = true;
		bAimSettled = false;
		ItoAssist::SetMode(Hose, EItoAssistMode::Manual, "D-pad pressed; automatic aim suspended until the companion command is tapped");
	}

	// The human's ControlVacuumCapability launches its rider and re-enables the end's interaction after a short delay;
	// mounting the companion before that would have the re-enable reopen the occupied end.
	void UpdateHandOffMount()
	{
		const float Elapsed = ItoAssist::PhaseTime(Hose);
		const bool bFree = RiderOf(Hose, Exhaust) == nullptr;
		const bool bDisabled = Exhaust == EVacuumMountLocation::Front ? Hose.FrontInteractionComp.IsDisabledForAnyReason() : Hose.BackInteractionComp.IsDisabledForAnyReason();
		if (bFree && Elapsed >= DismountDelay && !bDisabled)
		{
			MountCompanion();
			return;
		}
		if (Elapsed > MountTimeout + DismountDelay)
			FinishTask(bFree ? "the " + EndName(Exhaust) + " end stayed unavailable" : "the human did not leave the " + EndName(Exhaust) + " end", true);
	}

	void TrackRide(float DeltaTime)
	{
		if (IsHumanInHose() && !bHumanEntered)
		{
			bHumanEntered = true;
			NoteFlight("entered the intake at " + ItoLog::Location(Player.ActorLocation), true);
			ItoLog::Info("HoseAssist", "human entered " + Hose.Name.ToString() + "; aim " + (bAimSettled ? "settled" : "not yet settled") + " on " + ItoLog::Location(TargetPoint));
		}
		if (IsHumanLaunched() && !bHumanLaunched)
		{
			bHumanLaunched = true;
			LaunchFrom = Player.ActorLocation;
			LaunchFacing = Math::ConstrainVectorToPlane(AttachmentOf(Hose, Exhaust).ForwardVector, FVector::UpVector).GetSafeNormal();
			ApexZ = LaunchFrom.Z;
			MaxSteer = 0.f;
			NoteFlight("left the nozzle at " + ItoLog::Location(LaunchFrom) + " (nozzle pitch " + int(AttachmentOf(Hose, Exhaust).WorldRotation.Pitch) + "), " + LaunchPrediction());
			ItoAssist::SetPhase(Hose, EItoAssistPhase::Completing, "human launched from " + ItoLog::Location(Player.ActorLocation) + "; " + LaunchPrediction());
		}
		if (IsHumanLaunched())
		{
			ApexZ = FMath::Max(ApexZ, Player.ActorLocation.Z);
			const FVector Side = LaunchFacing.CrossProduct(FVector::UpVector);
			MaxSteer = FMath::Max(MaxSteer, FMath::Abs(GetAttributeVector(AttributeVectorNames::MovementDirection).DotProduct(Side)));
		}
		if (bHumanLaunched && !IsHumanLaunched() && !IsHumanInHose())
		{
			LandedTime += DeltaTime;
			if (LandedTime >= LandedSettle && IsHumanGrounded())
				FinishLanding();
			return;
		}
		if (bHumanEntered)
			return;
		if (IsKeptTask() || bManual)
		{
			const bool bHold = Task == EItoHoseTask::Hold || bManual;
			FarTime = Hose.GetDistanceTo(Player) > (bHold ? HoldAbandonDistance : HandOffAbandonDistance) ? FarTime + DeltaTime : 0.f;
			if (FarTime > (bHold ? HoldAbandonTime : HandOffAbandonTime))
				FinishTask("the human moved on", false);
			return;
		}
		const float Distance = EntranceOf(Hose, Opposite(Exhaust)).WorldLocation.Distance(Player.ActorLocation);
		FarTime = Distance > AbandonDistance ? FarTime + DeltaTime : 0.f;
		if (FarTime > AbandonTime)
			FinishTask("human walked away from the intake", false);
	}

	FString LaunchPrediction() const
	{
		if (IsKeptTask() || bManual)
			return "nozzle held where the human left it";
		const FVector Start = LaunchPointOf(Hose, Exhaust).WorldLocation;
		const FVector Forward = AttachmentOf(Hose, Exhaust).ForwardVector;
		bool bReachable = false;
		const float Predicted = ItoHoseAim::Range(Hose.LaunchMoveSpeed, ItoHoseAim::PlayerVerticalSpeed(Forward, Hose.LaunchForce), HumanGravity(), TargetPoint.Z - Start.Z, bReachable);
		const FVector Landing = Start + Math::ConstrainVectorToPlane(Forward, FVector::UpVector).GetSafeNormal() * Predicted;
		return "aim " + (bAimSettled ? "confirmed" : "NOT confirmed") + ", predicted landing " + ItoLog::Location(FVector(Landing.X, Landing.Y, TargetPoint.Z))
			+ ", " + int(FVector(Landing.X, Landing.Y, TargetPoint.Z).Distance(TargetPoint)) + " uu from the target";
	}

	void NoteFlight(FString Text, bool bNew = false)
	{
		FlightText = (bNew || FlightText.IsEmpty() ? "" : FlightText + "; ") + Text;
		ItoContext::SetHoseFlight(ItoContext::Stamp() + " " + FlightText);
	}

	void FinishLanding()
	{
		bLanded = true;
		const FVector Landed = Player.ActorLocation;
		const bool bPlanned = Task == EItoHoseTask::Traversal && !bManual;
		const float Miss = Math::ConstrainVectorToPlane(Landed - TargetPoint, FVector::UpVector).Size();
		const float Drop = Landed.Z - TargetPoint.Z;
		FString Where = "human landed at " + ItoLog::Location(Landed) + " on " + FloorUnderHuman();
		if (bPlanned)
			Where += ", " + int(Miss) + " uu across and " + int(Drop) + " uu above the planned arrival";
		if (Current != nullptr && TargetActor != nullptr)
			Where += ", " + int(Landed.Distance(TargetActor.ActorLocation)) + " uu from the objective " + Current.Row.Target
				+ (bPlanned ? " (planned walk " + int(Current.Walk) + " uu)" : "");
		NoteFlight("landed: " + Where);
		ItoLog::Info("HoseAssist", "effective flight: " + FlightReport(Landed, bPlanned));
		if (Task == EItoHoseTask::HandOff)
		{
			FinishTask(Where + " after a hand-off ride", false);
			return;
		}
		if (Task == EItoHoseTask::Hold || bManual)
		{
			FString Reached = "";
			if (Current != nullptr && IsConsumed(Hose, Current.Row, TargetActor, Reached))
				Watched = Current;
			Current = nullptr;
			TargetActor = nullptr;
			Task = EItoHoseTask::Hold;
			bManual = false;
			ResetRide();
			ItoAssist::SetMode(Hose, EItoAssistMode::Hold, "manual ride over, the companion keeps the nozzle where it is");
			ItoAssist::SetPhase(Hose, EItoAssistPhase::Holding, Where);
			return;
		}
		FString Done = "";
		const bool bConsumed = IsConsumed(Hose, Current.Row, TargetActor, Done);
		if (bConsumed || (Miss <= LandingRadius && FMath::Abs(Drop) <= LandingHeight))
		{
			Watched = Current;
			FinishTask(Where + "; stage " + Current.Row.Order + " " + (bConsumed ? "complete: " + Done : "reached, waiting for " + Current.Row.Target), false);
			return;
		}
		float Walk = 0.f;
		if (WalkConnects(Landed, Walk))
		{
			FinishTask(Where + "; off the planned arrival, but a clear " + int(Walk) + " uu walk joins it to " + Current.Row.Target + "; the stage stays open until it is consumed", false);
			return;
		}
		FinishTask(Where + "; off target, the stage stays open", true);
	}

	bool WalkConnects(FVector From, float& OutWalk) const
	{
		if (TargetActor == nullptr || FMath::Abs(TargetActor.ActorLocation.Z - From.Z) > ReachHeight)
			return false;
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		if (Movement == nullptr || !Movement.IsGrounded())
			return false;
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Player.OtherPlayer);
		Ignore.Add(TargetActor);
		const FVector Goal = FVector(TargetActor.ActorLocation.X, TargetActor.ActorLocation.Y, From.Z);
		FHitResult Hit;
		if (System::LineTraceSingle(From + FVector(0.f, 0.f, 40.f), Goal + FVector(0.f, 0.f, 40.f), ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Hit, true)
			&& Hit.bBlockingHit)
			return false;
		OutWalk = From.Distance(Goal);
		return true;
	}

	// Planned against real flight: the human may steer sideways (LaunchedFromVacuumCapability allows it) and walls stop nothing.
	FString FlightReport(FVector Landed, bool bPlanned) const
	{
		const FVector Flown = Math::ConstrainVectorToPlane(Landed - LaunchFrom, FVector::UpVector);
		const FVector Side = LaunchFacing.CrossProduct(FVector::UpVector);
		const FVector Planned = Math::ConstrainVectorToPlane(TargetPoint - LaunchFrom, FVector::UpVector);
		FString Report = "launched at " + ItoLog::Location(LaunchFrom) + ", apex +" + int(ApexZ - LaunchFrom.Z) + " uu, flew " + int(Flown.DotProduct(LaunchFacing))
			+ " uu along the nozzle and " + int(Flown.DotProduct(Side)) + " uu sideways";
		if (bPlanned)
			Report += " (planned " + int(Planned.DotProduct(LaunchFacing)) + " and " + int(Planned.DotProduct(Side)) + ")";
		return Report + ", human steering up to " + int(MaxSteer * 100.f) + "%";
	}

	FString FloorUnderHuman() const
	{
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		FHitResult Hit;
		System::LineTraceSingle(Player.ActorLocation, Player.ActorLocation - FVector(0.f, 0.f, 300.f), ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Hit, true);
		return Hit.bBlockingHit ? ItoLog::Describe(Hit.Actor) : "nothing";
	}

	// After a ride the stage target may finish later (a button pounded on arrival); report that and what the hose offers next.
	void WatchStage()
	{
		if (Watched == nullptr)
			return;
		if (Watched.Hose == nullptr || Watched.Target == nullptr)
		{
			Watched = nullptr;
			return;
		}
		FString Done = "";
		if (!IsConsumed(Watched.Hose, Watched.Row, Watched.Target, Done))
			return;
		FString Reason = "";
		UItoHoseCandidate Next = StageCandidate(Watched.Hose, false, Reason);
		ItoLog::Info("HoseAssist", Watched.Hose.Name.ToString() + " stage " + Watched.Row.Order + " complete (" + Done + "); next: "
			+ (Next != nullptr ? StageText(Next) : Reason));
		Watched = nullptr;
	}

	void TrackShooting()
	{
		if (RiderOf(Hose, Opposite(Exhaust)) != Player)
		{
			FinishTask("human left the intake", false);
			return;
		}
		if (TargetActor != nullptr)
			TargetPoint = ObjectivePoint(TargetActor);
	}

	// Feedback on the predicted landing distance of the real launch model, so the aim follows the hose's physics, not the camera.
	void Steer(float DeltaTime)
	{
		USceneComponent Nozzle = AttachmentOf(Hose, Exhaust);
		const bool bFront = Exhaust == EVacuumMountLocation::Front;
		USphereComponent Tip = bFront ? Hose.FirstCollisionSphere : Hose.LastCollisionSphere;
		const FVector TipVelocity = Tip.ComponentVelocity;
		const FVector EndRight = Hose.MainSplineComponent.GetRightVectorAtSplinePoint(bFront ? 0 : Hose.GetLastMainSplineIndex(), ESplineCoordinateSpace::World);
		const FVector Facing = Math::ConstrainVectorToPlane(Nozzle.ForwardVector, FVector::UpVector).GetSafeNormal();

		if (IsKeptTask() || bManual || Task == EItoHoseTask::Vane || Task == EItoHoseTask::Feed)
		{
			const bool bRemote = CVar_ItoRemoteControl.GetInt() != 0 && RiderOf(Hose, Exhaust) == Companion();
			SteerManually(bRemote ? ItoAssist::RemoteInput() : FVector2D::ZeroVector, Nozzle, Facing, DeltaTime);
			const FVector Pinned = Math::ConstrainVectorToPlane(PinForward, FVector::UpVector).GetSafeNormal();
			FVector Hold = (Pinned - Facing * Pinned.DotProduct(Facing)) * LateralGain - Math::ConstrainVectorToPlane(TipVelocity, FVector::UpVector) * LateralDamping;
			Hold.Z = (PinForward.Z - Nozzle.ForwardVector.Z) * PinGain - TipVelocity.Z * VerticalDamping;
			Hose.ItoAssistStick = ItoHoseAim::StickFor(Hold, EndRight, bFront);
			return;
		}

		FVector Start;
		float Horizontal = 0.f;
		float Vertical = 0.f;
		float Gravity = 980.f;
		if (Task == EItoHoseTask::Traversal)
		{
			Start = LaunchPointOf(Hose, Exhaust).WorldLocation;
			Horizontal = Hose.LaunchMoveSpeed;
			Vertical = ItoHoseAim::PlayerVerticalSpeed(Nozzle.ForwardVector, Hose.LaunchForce);
			Gravity = HumanGravity();
		}
		else
		{
			UVacuumShootingComponent Shooting = UVacuumShootingComponent::Get(Hose);
			Start = Nozzle.WorldLocation;
			Horizontal = Math::ConstrainVectorToPlane(Shooting.DebrisLaunchForce, FVector::UpVector).Size();
			Vertical = Shooting.DebrisLaunchForce.Z;
		}

		const FVector ToTarget = Math::ConstrainVectorToPlane(TargetPoint - Start, FVector::UpVector);
		const FVector Wanted = ToTarget.GetSafeNormal();
		FVector Push = (Wanted - Facing * Wanted.DotProduct(Facing)) * LateralGain - Math::ConstrainVectorToPlane(TipVelocity, FVector::UpVector) * LateralDamping;

		bool bReachable = false;
		const float Needed = ToTarget.Size();
		const float Predicted = ItoHoseAim::Range(Horizontal, Vertical, Gravity, TargetPoint.Z - Start.Z, bReachable);
		const float RangeError = bReachable ? (Needed - Predicted) / FMath::Max(Needed, 1000.f) : 0.5f;
		RangeIntegral = FMath::Clamp(RangeIntegral + RangeError * DeltaTime, -0.4f, 0.4f);
		Push.Z = RangeError * RangeGain + RangeIntegral * RangeIntegralGain - TipVelocity.Z * VerticalDamping;
		Hose.ItoAssistStick = ItoHoseAim::StickFor(Push, EndRight, bFront);

		const bool bOnTarget = bReachable && FMath::Abs(RangeError) < 0.08f && Wanted.DotProduct(Facing) > 0.995f;
		if (bOnTarget && !bAimSettled)
		{
			bAimSettled = true;
			FString Obstacle = "";
			if (Task == EItoHoseTask::Traversal)
				Obstacle = FlightObstacle(Hose, Start, Facing, Horizontal, Vertical, Gravity, TargetPoint);
			ItoLog::Info("HoseAssist", "aim settled on " + ItoLog::Location(TargetPoint) + ": predicted range " + int(Predicted) + " of " + int(Needed)
				+ " uu, nozzle pitch " + int(Nozzle.WorldRotation.Pitch) + ", stick % (" + int(Hose.ItoAssistStick.X * 100.f) + ", " + int(Hose.ItoAssistStick.Y * 100.f) + ")"
				+ (Obstacle.IsEmpty() ? ", flight clear" : ", flight blocked by " + Obstacle));
		}
		else if (!bOnTarget && bAimSettled && FMath::Abs(RangeError) > 0.2f)
			bAimSettled = false;
		WatchPitchCeiling(Nozzle.WorldRotation.Pitch, DeltaTime);
	}

	// The D-pad moves the aim the pin holds, at a steady rate, so manual and automatic aim share one controller and the
	// hose's own forces; released, the pin takes the pitch actually reached, not the one asked for.
	void SteerManually(FVector2D Pad, USceneComponent Nozzle, FVector Facing, float DeltaTime)
	{
		const FRotator Actual = Nozzle.ForwardVector.Rotation();
		if (Pad.Size() > 0.1f)
		{
			if (!bAimTarget)
			{
				bAimTarget = true;
				AimPitch = Actual.Pitch;
				AimYaw = Actual.Yaw;
				LimitWatch = 0.f;
				LimitPitch = Actual.Pitch;
				bLimitReported = false;
				const FVector ScreenRight = Math::ConstrainVectorToPlane(Player.ViewRotation.RightVector, FVector::UpVector);
				AimYawSign = ScreenRight.DotProduct(FVector(-Facing.Y, Facing.X, 0.f)) >= 0.f ? 1.f : -1.f;
			}
			AimPitch = FMath::Clamp(AimPitch + Pad.Y * ManualPitchRate * DeltaTime, -ManualPitchRange, ManualPitchRange);
			AimYaw += Pad.X * AimYawSign * ManualYawRate * DeltaTime;
			WatchManualLimit(Pad.Y, Actual.Pitch, DeltaTime);
			PinForward = FRotator(AimPitch, AimYaw, 0.f).Vector();
			return;
		}
		if (!bAimTarget)
			return;
		bAimTarget = false;
		PinForward = Nozzle.ForwardVector;
		ItoLog::Info("HoseAssist", "D-pad released: " + Hose.Name.ToString() + " " + EndName(Exhaust) + " nozzle asked for pitch " + int(AimPitch) + ", yaw "
			+ int(AimYaw) + "; reached pitch " + int(Actual.Pitch) + ", yaw " + int(Actual.Yaw) + "; held there");
	}

	// A nozzle that stops moving while the aim runs ahead of it has met the hose's physical limit; the aim waits there
	// instead of running further, so reversing the D-pad answers at once.
	void WatchManualLimit(float Vertical, float Pitch, float DeltaTime)
	{
		const float Lead = (AimPitch - Pitch) * (Vertical > 0.f ? 1.f : -1.f);
		if (FMath::Abs(Vertical) < 0.1f || Lead < LimitLead || FMath::Abs(Pitch - LimitPitch) > 1.f)
		{
			LimitWatch = 0.f;
			LimitPitch = Pitch;
			return;
		}
		LimitWatch += DeltaTime;
		if (LimitWatch < LimitTime)
			return;
		const float Asked = AimPitch;
		AimPitch = Pitch + (Vertical > 0.f ? 1.f : -1.f) * LimitLead * 0.5f;
		if (bLimitReported)
			return;
		bLimitReported = true;
		ItoLog::Info("HoseAssist", Hose.Name.ToString() + " " + EndName(Exhaust) + " nozzle stops at pitch " + int(Pitch) + " while " + (Vertical > 0.f ? "raising" : "lowering")
			+ " (asked for " + int(Asked) + "): the hose's " + (Vertical > 0.f ? "upper" : "lower") + " limit here");
	}

	// A hose can stop rising below the solver's MaxPitch; a nozzle stalled under full raise marks its real ceiling,
	// and a landing planned above it would leave the human short every time.
	void WatchPitchCeiling(float Pitch, float DeltaTime)
	{
		if (Task != EItoHoseTask::Traversal || Current == nullptr || bHumanEntered || Hose.ItoAssistStick.Y < CeilingStick || Pitch > Current.Pitch - 3.f)
		{
			CeilingWatch = 0.f;
			return;
		}
		if (FMath::Abs(Pitch - CeilingPitch) > 1.f)
		{
			CeilingPitch = Pitch;
			CeilingWatch = 0.f;
			return;
		}
		CeilingWatch += DeltaTime;
		if (CeilingWatch < CeilingTime)
			return;
		CeilingWatch = 0.f;
		PitchCeilings.Add(NozzleKey(Hose, Exhaust), Pitch);
		RaisedNozzles.Add(NozzleKey(Hose, Exhaust), AttachmentOf(Hose, Exhaust).WorldLocation);
		Plans.Empty();
		const float Needed = Current.Pitch;
		FString Reason = "";
		UItoHoseCandidate Stage = StageCandidate(Hose, false, Reason);
		ItoLog::Info("HoseAssist", Hose.Name.ToString() + " nozzle stalls at pitch " + int(Pitch) + " under full raise, the plan needed " + int(Needed)
			+ "; replanned under that ceiling: " + (Stage != nullptr ? StageText(Stage) : Reason));
		if (Stage == nullptr && bPistonRide)
		{
			PlanIssue = Reason;
			ItoContext::NoteFailure(Hose.Name.ToString() + ": no validated landing at its pitch limit " + int(Pitch) + " (" + Reason + ")");
			Stage = DirectStage(Hose, Reason);
		}
		if (Stage == nullptr)
		{
			FinishTask("no safe landing within the hose's pitch limit", true);
			return;
		}
		ItoLog::Info("HoseAssist", Hose.Name.ToString() + " aims again: " + PlanText(Stage));
		Current = Stage;
		TargetActor = Stage.Target;
		TargetPoint = Stage.Point;
		bAimSettled = false;
		RangeIntegral = 0.f;
	}

	// ------------------------------------------------------------------ weather vane

	// A chandelier that turns only while a hose blows on one of its vanes, and only on a vane the level marks as facing
	// the hose (bAffectedByVacuum, checked when the vane enters the airflow); the human rides its cups across the gap.
	AVacuumChandelier NearestChandelier() const
	{
		TArray<AActor> Found;
		Gameplay::GetAllActorsOfClass(AVacuumChandelier::StaticClass(), Found);
		AVacuumChandelier Best;
		for (AActor Actor : Found)
		{
			AVacuumChandelier Candidate = Cast<AVacuumChandelier>(Actor);
			if (Candidate == nullptr || Candidate.IsActorDisabled())
				continue;
			if (Best == nullptr || Candidate.GetDistanceTo(Player) < Best.GetDistanceTo(Player))
				Best = Candidate;
		}
		return Best;
	}

	bool IsVaneOf(AActor Actor, AVacuumChandelier Of) const
	{
		AVacuumableActor Candidate = Cast<AVacuumableActor>(Actor);
		if (Candidate == nullptr || Of == nullptr)
			return false;
		return Candidate.GetAttachParentActor() == Of || Candidate.ActorLocation.Dist2D(Of.ActorLocation) < VaneReach + 300.f;
	}

	bool IsOnChandelier(AVacuumChandelier Of) const
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		if (Movement == nullptr || !Movement.IsGrounded() || Movement.DownHit.Actor == nullptr)
			return false;
		AActor Floor = Movement.DownHit.Actor;
		return Floor == Of || Floor.GetAttachParentActor() == Of || IsVaneOf(Floor, Of);
	}

	// The blowing end of an unstaged, aimable hose that faces the chandelier from within reach.
	AVacuumHoseActor VaneHose(AVacuumChandelier Of) const
	{
		TArray<AActor> Hoses;
		Gameplay::GetAllActorsOfClass(AVacuumHoseActor::StaticClass(), Hoses);
		AVacuumHoseActor Best;
		float BestDistance = VaneHoseReach;
		for (AActor Actor : Hoses)
		{
			AVacuumHoseActor Candidate = Cast<AVacuumHoseActor>(Actor);
			if (Candidate == nullptr || Candidate.bBossHose || Candidate.IsActorDisabled())
				continue;
			const EVacuumMountLocation Blowing = ExhaustOf(Candidate);
			if (!ItoHoseAim::IsEndControllable(Candidate, Blowing) || ItoMechanisms::HasStages(ItoMechanisms::PackageOf(Candidate), Candidate.Name.ToString()))
				continue;
			USceneComponent Nozzle = AttachmentOf(Candidate, Blowing);
			const FVector ToChandelier = Of.ActorLocation - Nozzle.WorldLocation;
			if (ToChandelier.Size() < BestDistance && Nozzle.ForwardVector.DotProduct(ToChandelier.GetSafeNormal()) > 0.5f)
			{
				Best = Candidate;
				BestDistance = ToChandelier.Size();
			}
		}
		return Best;
	}

	void LookForVane()
	{
		AVacuumChandelier Found = NearestChandelier();
		if (Found == nullptr || Player.GetAttachParentActor() != nullptr || IsHumanInHose() || IsHumanLaunched())
			return;
		const FVector Offset = Player.ActorLocation - Found.ActorLocation;
		if (Offset.Size2D() > VaneZone || FMath::Abs(Offset.Z) > VaneZoneHeight)
			return;
		AVacuumHoseActor Blower = VaneHose(Found);
		if (Blower == nullptr)
		{
			ItoAssist::ReportMechanism(Found, "WeatherVane", "none", "no aimable blowing hose end faces it within " + int(VaneHoseReach) + " uu");
			return;
		}
		ItoAssist::ReportMechanism(Found, "WeatherVane", "HoseAssist", "turns while " + Blower.Name.ToString() + " blows on a vane facing it; the companion blows, the human rides the cups");
		const EVacuumMountLocation Blowing = ExhaustOf(Blower);
		if (AttachmentOf(Blower, Blowing).WorldLocation.Dist2D(Player.ActorLocation) < VaneReach)
			return;
		if (Blower == RestingHose)
		{
			if (IsHumanAround(Blower))
				return;
			RestingHose = nullptr;
		}
		FString Reason = "";
		if (RiderOf(Blower, Blowing) != nullptr || !ItoSolo::ShouldAdapt(Found, "WeatherVane"))
			return;
		if (!CanCompanionHelp(Reason))
		{
			ItoSolo::ReportPending(Found, "weather vane waits: " + Reason);
			return;
		}
		if (!ItoAssist::Acquire(Blower, "WeatherVane", "blows the vanes of " + Found.Name.ToString() + " with the " + EndName(Blowing) + " end",
			"the human is " + int(Offset.Size2D()) + " uu from " + Found.Name.ToString() + " and has not crossed it yet"))
			return;
		Current = nullptr;
		Hose = Blower;
		Exhaust = Blowing;
		Task = EItoHoseTask::Vane;
		Chandelier = Found;
		Vane = nullptr;
		TargetActor = nullptr;
		bHumanRode = false;
		OffRideTime = 0.f;
		ResetTracking();
		PinAtNozzle();
	}

	// The companion walks to the hose end first and takes it through the end's own interaction once there.
	void ApproachVaneHose()
	{
		AHazePlayerCharacter Other = Companion();
		const FVector Entrance = EntranceOf(Hose, Exhaust).WorldLocation;
		const float Distance = Entrance.Distance(Other.ActorLocation);
		if (Distance < VaneMountReach || ItoAssist::PhaseTime(Hose) > VaneMountWalk)
		{
			ItoCompanionMove::Release("WeatherVane", Distance < VaneMountReach ? "at the hose end" : "walk budget spent at " + int(Distance) + " uu");
			MountCompanion();
			return;
		}
		ItoCompanionMove::MoveToward("WeatherVane", "walk to the " + EndName(Exhaust) + " end of " + Hose.Name.ToString(), Entrance, Distance > 900.f, VaneMountReach * 0.5f);
	}

	AVacuumableActor PickVane(USceneComponent Nozzle) const
	{
		TArray<AActor> Found;
		Gameplay::GetAllActorsOfClass(AVacuumableActor::StaticClass(), Found);
		AVacuumableActor Best;
		float BestAlign = -2.f;
		for (AActor Actor : Found)
		{
			AVacuumableActor Candidate = Cast<AVacuumableActor>(Actor);
			if (!IsVaneOf(Candidate, Chandelier) || !Candidate.VacuumableComponent.bAffectedByVacuum)
				continue;
			const FVector ToVane = Candidate.Collision.WorldLocation - Nozzle.WorldLocation;
			const float Align = Nozzle.ForwardVector.DotProduct(ToVane.GetSafeNormal());
			if (Align > BestAlign)
			{
				Best = Candidate;
				BestAlign = Align;
			}
		}
		return Best;
	}

	// The aim follows the chosen vane while the chandelier turns; when the turn carries it out of the airflow, the next
	// vane facing the hose is taken.
	void TrackVane(float DeltaTime)
	{
		if (Chandelier == nullptr)
		{
			FinishTask("the weather vane unloaded", true);
			return;
		}
		const bool bRiding = IsOnChandelier(Chandelier);
		if (bRiding && !bHumanRode)
			ItoLog::Info("HoseAssist", "the human rides " + Chandelier.Name.ToString() + " (rotation rate " + Chandelier.CurrentRotationRate + ")");
		bHumanRode = bHumanRode || bRiding;
		OffRideTime = bHumanRode && !bRiding && IsHumanGrounded() ? OffRideTime + DeltaTime : 0.f;
		if (OffRideTime > VaneArrival)
		{
			ItoCoopTask::Confirm(Hose, "crossed on the chandelier onto " + FloorUnderHuman());
			FinishTask("the human crossed on " + Chandelier.Name.ToString() + " and stands on " + FloorUnderHuman(), false);
			return;
		}
		FarTime = Player.ActorLocation.Dist2D(Chandelier.ActorLocation) > VaneZone + 900.f ? FarTime + DeltaTime : 0.f;
		if (FarTime > AbandonTime)
		{
			FinishTask("the human left the weather vane", false);
			return;
		}
		USceneComponent Nozzle = AttachmentOf(Hose, Exhaust);
		const bool bTurning = Chandelier.DesiredRotationRate > 0.f;
		if (Vane == nullptr || (!bTurning && !Vane.VacuumableComponent.bAffectedByVacuum))
		{
			AVacuumableActor Next = PickVane(Nozzle);
			if (Next != Vane)
				ItoLog::Info("HoseAssist", "weather vane: aiming at " + (Next != nullptr ? Next.Name.ToString() + " (faces the hose)" : "nothing, no vane faces the hose now")
					+ "; chandelier " + (bTurning ? "turning" : "still"));
			Vane = Next;
		}
		if (Vane == nullptr || bManual)
			return;
		const FVector ToVane = Vane.Collision.WorldLocation - Nozzle.WorldLocation;
		PinForward = ToVane.GetSafeNormal();
	}

	void FinishTask(FString Outcome, bool bFailure)
	{
		AVacuumHoseActor Finished = Hose;
		const EItoHoseTask FinishedTask = Task;
		Hose = nullptr;
		Task = EItoHoseTask::None;
		Current = nullptr;
		Chandelier = nullptr;
		Vane = nullptr;
		ItoCompanionMove::Release("WeatherVane", Outcome);
		const bool bWasPistonRide = bPistonRide;
		const bool bCrossed = bLanded && !bFailure;
		bPistonRide = false;
		bLanded = false;
		FeedObject = nullptr;
		ItoContext::SetAction("", "", "", "");
		ItoContext::SetAim("", "");
		if (Finished == nullptr)
			return;
		if (bWasPistonRide)
			ItoPistonHold::RideFinished(Finished, Outcome, bCrossed);
		const bool bEffect = bCrossed || (FinishedTask == EItoHoseTask::Feed && ObjectsFed > 0);
		if (!bFailure && bEffect && ItoCoopTask::IsActive(Finished))
			ItoCoopTask::Confirm(Finished, Outcome);
		else if (!bFailure)
			ItoContext::NoteCompleted(Finished.Name.ToString() + ": " + Outcome);
		RestingHose = Finished;
		bRestingFrontBlows = Finished.FrontVacuumMode == EVacuumMode::Blow;
		Finished.bItoAssistSteering = false;
		Finished.ItoAssistStick = FVector2D::ZeroVector;
		// After a switch the other character is the human holding the end itself: it keeps it.
		AHazePlayerCharacter Other = Companion();
		const bool bCompanion = Other != nullptr && ItoSolo::IsCompanion(Other);
		if (bCompanion && RiderOf(Finished, Exhaust) == Other)
			Other.SetCapabilityActionState(n"ThrownOffHose", EHazeActionState::Active);
		else if (bCompanion && (FinishedTask == EItoHoseTask::Traversal || FinishedTask == EItoHoseTask::Shooting || FinishedTask == EItoHoseTask::Vane
			|| FinishedTask == EItoHoseTask::Feed))
			Other.SetCapabilityActionState(n"InteractedWithVacuum", EHazeActionState::Inactive);
		if (bFailure)
		{
			ItoLog::Warning("HoseAssist", "stopped on " + Finished.Name.ToString() + ": " + Outcome);
			if (ItoSolo::IsHuman(Player))
				ItoContext::NoteFailure(Finished.Name.ToString() + ": " + Outcome);
		}
		ItoAssist::Release(Finished, Outcome);
		Scan = 2.f;
	}
}
