import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoConfig;
import Vino.Movement.Components.MovementComponent;
import Vino.PlayerHealth.PlayerHealthStatics;
import Peanuts.Movement.DefaultCharacterCollisionSolver;

namespace ItoNoclip
{
	const FName Tag = n"ItoNoclip";

	// Moments the game owns the character: the option stays on and comes back afterwards.
	FString Suspension(AHazePlayerCharacter Player)
	{
		if (Game::IsInLoadingScreen())
			return "loading";
		if (Player.bIsControlledByCutscene)
			return "cutscene";
		if (IsPlayerDead(Player))
			return "death and respawn";
		if (Player.GetAttachParentActor() != nullptr)
			return "attached to " + ItoLog::Describe(Player.GetAttachParentActor());
		return "";
	}
}

enum EItoFloorProbe
{
	FloorBelow,
	SolidAround,
	NothingBelow
}

// What the solver decided on its last query; the capability logs only the changes.
class UItoNoclipTrace : UActorComponent
{
	int Queries = 0;
	FString Mode = "original";
	FString Reason = "";
	FString Support = "";
	FVector Requested;
	FVector Applied;
}

// The original resolver runs first and its result is kept whenever it moved the character the way it was asked to, so floors,
// ramps, stairs, step-ups, jumps and platforms stay original. Only a lateral move that the original blocked, redirected or pushed
// back is replaced: the requested lateral delta is applied as is, and the height comes from the floor seen below the destination,
// or holds the last floor's height while solid geometry hides it, so the character never sinks or rises through a floor.
class UItoWalkThroughWallsSolver : UDefaultCharacterCollisionSolver
{
	const float MinStep = 20.f;
	const float VoidDepth = 4000.f;
	const float GroundSlack = 0.5f;
	const float KeptShare = 0.9f;
	const float MinLateral = 0.5f;
	const float DriftSlack = 1.f;

	UFUNCTION(BlueprintOverride)
	FCollisionSolverOutput CollisionCheckDelta(const FCollisionMoveQuery& MoveQuery) const
	{
		FCollisionSolverOutput Original = Super::CollisionCheckDelta(MoveQuery);
		UItoNoclipTrace Trace = UItoNoclipTrace::Get(ActorState.OwningActor);
		const FVector Up = ActorState.WorldUp;
		const FVector Wanted = MoveQuery.Delta.ConstrainToPlane(Up);
		const FVector Got = Original.PhysicalMove.MovedDelta.ConstrainToPlane(Up);
		const float Rise = Original.PhysicalMove.MovedDelta.DotProduct(Up);
		FVector Along = Wanted;
		FString Why = "";
		if (Wanted.Size() >= MinLateral)
		{
			const FVector Dir = Wanted.GetSafeNormal();
			const float Progress = Got.DotProduct(Dir);
			const FVector Sideways = Got - Dir * Progress;
			const float Drift = Sideways.Size();
			if (Progress < KeptShare * Wanted.Size() - FMath::Max(0.f, Rise))
				Why = "lateral move blocked (" + int(Progress) + " of " + int(Wanted.Size()) + " uu)";
			else if (Drift > DriftSlack + 0.1f * Wanted.Size())
				Why = "lateral move redirected " + int(Drift) + " uu";
		}
		else if (Got.Size() > DriftSlack + FMath::Max(0.f, -MoveQuery.Delta.DotProduct(Up)))
		{
			// Standing still: a lateral shove the fall cannot explain is the depenetration pushing it out of the wall.
			Along = FVector::ZeroVector;
			Why = "depenetration push of " + int(Got.Size()) + " uu";
		}
		if (Why.IsEmpty())
		{
			Note(Trace, "original", "", "", MoveQuery.Delta, Original.PhysicalMove.MovedDelta);
			return Original;
		}

		FCollisionSolverOutput Output = Original;
		FString Support = "";
		if (!WalkThrough(MoveQuery, Along, Output, Support))
		{
			Note(Trace, "rejected", Why + ", but " + Support, Support, MoveQuery.Delta, Original.PhysicalMove.MovedDelta);
			return Original;
		}
		Note(Trace, Along.IsNearlyZero() ? "hold" : "walk", Why, Support, MoveQuery.Delta, Output.PhysicalMove.MovedDelta);
		return Output;
	}

	void Note(UItoNoclipTrace Trace, FString Mode, FString Reason, FString Support, FVector Requested, FVector Applied) const
	{
		if (Trace == nullptr)
			return;
		Trace.Queries++;
		Trace.Mode = Mode;
		Trace.Reason = Reason;
		Trace.Support = Support;
		Trace.Requested = Requested;
		Trace.Applied = Applied;
	}

	float StepHeight() const
	{
		return FMath::Max(ActorState.StepUpAmount, MinStep);
	}

	// Lateral overlap is ignored; vertical support is validated on its own, from a ray below the destination.
	bool WalkThrough(const FCollisionMoveQuery& MoveQuery, FVector Along, FCollisionSolverOutput& Output, FString& OutSupport) const
	{
		const FVector Up = ActorState.WorldUp;
		const float Rise = MoveQuery.Delta.DotProduct(Up);
		const bool bWasGrounded = ActorState.PhysicsState.GroundedState == EHazeGroundedState::Grounded;
		const FVector Base = MoveQuery.Location + ShapeTracer.GetLocalColliderBottom(Up) + Along;
		FHazeHitResult Floor;
		const EItoFloorProbe Probe = ProbeFloor(Base, Floor);
		if (Probe == EItoFloorProbe::NothingBelow)
		{
			OutSupport = "no floor below the destination";
			return false;
		}

		const FHitResult LastFloor = ActorState.PhysicsState.Impacts.DownImpact;
		float Lift = 0.f;
		bool bGrounded = false;
		const bool bLeaving = ActorState.PhysicsState.Impacts.DownImpact.bBlockingHit
			&& MoveQuery.Velocity.DotProduct(ActorState.PhysicsState.Impacts.DownImpact.Normal) > 10.f;
		if (Rise > 0.f && (bLeaving || !bWasGrounded))
		{
			Lift = ClampToCeiling(Base, Rise);
			OutSupport = "rising";
		}
		else if (Probe == EItoFloorProbe::FloorBelow)
		{
			const FVector ToFloor = Floor.ImpactPoint - Base;
			const float FloorOffset = ToFloor.DotProduct(Up);
			Lift = bWasGrounded && FloorOffset >= -StepHeight() ? FloorOffset : FMath::Max(Rise, FloorOffset);
			bGrounded = Lift <= FloorOffset + GroundSlack;
			OutSupport = "floor below";
		}
		else
		{
			const FVector ToLastFloor = LastFloor.ImpactPoint - Base;
			const float Held = LastFloor.bBlockingHit ? FMath::Min(0.f, ToLastFloor.DotProduct(Up)) : 0.f;
			Lift = bWasGrounded ? Held : FMath::Max(Rise, Held);
			bGrounded = LastFloor.bBlockingHit && Lift <= Held + GroundSlack;
			if (bGrounded)
				Floor.OverrideFHitResult(LastFloor);
			OutSupport = "last floor height, inside solid geometry";
		}

		Output.PhysicalMove.MovedDelta = Along + Up * Lift;
		Output.PhysicalMove.TeleportedDelta = FVector::ZeroVector;
		const FVector Lateral = Along.IsNearlyZero() ? FVector::ZeroVector : MoveQuery.Velocity.ConstrainToPlane(Up);
		Output.PhysicalMove.RequestedVelocity = bGrounded ? Lateral : Lateral + Up * MoveQuery.Velocity.DotProduct(Up);
		Output.PhysicsState.GroundedState = bGrounded ? EHazeGroundedState::Grounded : EHazeGroundedState::Airborne;
		Output.PhysicsState.Impacts.DownImpact = bGrounded ? Floor.FHitResult : FHitResult();
		Output.PhysicsState.Impacts.ForwardImpact = FHitResult();
		Output.PhysicsState.bIsSquished = false;
		Output.PhysicsState.PushData = FPlatformPushData();
		return true;
	}

	// One ray from a step above the feet: a walkable surface, solid geometry at the ray's start, or nothing at all below.
	EItoFloorProbe ProbeFloor(FVector Feet, FHazeHitResult& OutFloor) const
	{
		const FVector Up = ActorState.WorldUp;
		if (!ShapeTracer.LineTest(Feet + Up * StepHeight(), Feet - Up * VoidDepth, OutFloor) || !OutFloor.bBlockingHit)
			return EItoFloorProbe::NothingBelow;
		if (OutFloor.bStartPenetrating || OutFloor.Time <= KINDA_SMALL_NUMBER || GetSurfaceTypeFromHit(OutFloor) != EImpactSurfaceType::Ground)
			return EItoFloorProbe::SolidAround;
		return EItoFloorProbe::FloorBelow;
	}

	float ClampToCeiling(FVector Feet, float Rise) const
	{
		UCapsuleComponent Capsule = UCapsuleComponent::Get(ActorState.OwningActor);
		if (Capsule == nullptr)
			return Rise;
		const FVector Up = ActorState.WorldUp;
		const FVector Head = Feet + Up * (2.f * Capsule.GetScaledCapsuleHalfHeight());
		FHazeHitResult Ceiling;
		if (ShapeTracer.LineTest(Head, Head + Up * Rise, Ceiling) && Ceiling.bBlockingHit && !Ceiling.bStartPenetrating)
			return FMath::Max(0.f, Rise * Ceiling.Time - 1.f);
		return Rise;
	}
};

// Walk Through Walls (No Clip) for the solo human: only the collision solver changes, so walking, camera, animations, Movement
// Speed, gravity, jumps and every original action stay as they are. Turning it off leaves the character on proven free ground.
class UItoNoclipCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default CapabilityTags.Add(ItoNoclip::Tag);
	default TickGroup = ECapabilityTickGroups::BeforeMovement;
	default TickGroupOrder = 50;

	AHazePlayerCharacter Player;
	UHazeMovementComponent MoveComp;
	UClass SavedControl;
	FString Waiting = "";
	FVector EnableSpot;
	FVector EnableUp;
	FVector SafeSpot;
	FVector SafeUp;
	bool bHasSafe = false;

	UItoNoclipTrace Trace;
	int SeenQueries = 0;
	float UnqueriedTime = 0.f;
	bool bWarnedUnqueried = false;
	FString LoggedMode = "original";
	FString LoggedReason = "";

	bool bWatching = false;
	FVector WatchSpot;
	FVector WatchUp;
	float WatchTime = 0.f;
	float StuckTime = 0.f;
	int Recoveries = 0;

	const float SearchStep = 120.f;
	const int SearchRings = 5;
	const float FloorDepth = 400.f;
	const float ClearanceLift = 4.f;
	const float WatchDuration = 3.f;
	const float FreeDistance = 200.f;
	const float FallDrop = 300.f;
	const float StuckLimit = 0.75f;
	const int MaxRecoveries = 2;
	const float UnqueriedLimit = 1.f;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
		MoveComp = UHazeMovementComponent::Get(Owner);
		Trace = UItoNoclipTrace::GetOrCreate(Owner);
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkActivation ShouldActivate() const
	{
		if (MoveComp == nullptr || !ItoSolo::IsHuman(Player) || !ItoConfig::IsOn(ItoConfig::Noclip) || !ItoNoclip::Suspension(Player).IsEmpty())
			return EHazeNetworkActivation::DontActivate;
		return EHazeNetworkActivation::ActivateLocal;
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkDeactivation ShouldDeactivate() const
	{
		if (!ItoSolo::IsHuman(Player) || !ItoConfig::IsOn(ItoConfig::Noclip) || !ItoNoclip::Suspension(Player).IsEmpty())
			return EHazeNetworkDeactivation::DeactivateLocal;
		return EHazeNetworkDeactivation::DontDeactivate;
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		bWatching = false;
		Waiting = "";
		SeenQueries = Trace.Queries;
		UnqueriedTime = 0.f;
		bWarnedUnqueried = false;
		LoggedMode = "original";
		LoggedReason = "";
		EnableSpot = Player.ActorLocation;
		EnableUp = Player.MovementWorldUp;
		bHasSafe = MoveComp.IsGrounded() && IsFreeSpot(EnableSpot, EnableUp);
		SafeSpot = EnableSpot;
		SafeUp = EnableUp;
		UseWallSolver();
		ItoLog::Info("Noclip", ItoLog::PlayerName(Player) + " walks through walls from " + ItoLog::Location(EnableSpot)
			+ "; floors, ceilings, gravity, jumps and movement stay original");
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		const FString Suspended = ItoNoclip::Suspension(Player);
		const FString Why = !ItoSolo::IsHuman(Player) ? "control switched to the other character"
			: (!ItoConfig::IsOn(ItoConfig::Noclip) ? "turned off" : "suspended for " + Suspended);
		RestoreSolver();
		if (!Suspended.IsEmpty())
		{
			ItoLog::Info("Noclip", ItoLog::PlayerName(Player) + " stops walking through walls (" + Why + "); the original collision is back");
			return;
		}
		Recoveries = 0;
		Settle(Why);
	}

	UFUNCTION(BlueprintOverride)
	void PreTick(float DeltaTime)
	{
		if (IsActive() || MoveComp == nullptr)
			return;
		RestoreSolver();
		if (bWatching)
			Watch(DeltaTime);
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UseWallSolver();
		ReportSolver(DeltaTime);
		if (MoveComp.IsGrounded() && IsFreeSpot(Player.ActorLocation, Player.MovementWorldUp))
		{
			SafeSpot = Player.ActorLocation;
			SafeUp = Player.MovementWorldUp;
			bHasSafe = true;
		}
	}

	// Transitions and failures only: entering or leaving solid geometry, a refused walk-through, or a solver that never runs.
	void ReportSolver(float DeltaTime)
	{
		const bool bQueried = Trace.Queries != SeenQueries;
		SeenQueries = Trace.Queries;
		UnqueriedTime = bQueried || !Waiting.IsEmpty() ? 0.f : UnqueriedTime + DeltaTime;
		if (UnqueriedTime > UnqueriedLimit && !bWarnedUnqueried)
		{
			bWarnedUnqueried = true;
			ItoLog::Warning("Noclip", ItoLog::PlayerName(Player) + " has the wall solver set but it received no movement query for "
				+ int(UnqueriedTime) + " s; another movement owns the character");
		}
		if (bQueried)
			bWarnedUnqueried = false;
		const FString Mode = Trace.Mode;
		if (Mode == LoggedMode && (Mode != "rejected" || Trace.Reason == LoggedReason))
			return;
		const FString From = LoggedMode;
		LoggedMode = Mode;
		LoggedReason = Trace.Reason;
		if (Mode == "original")
			ItoLog::Info("Noclip", ItoLog::PlayerName(Player) + " leaves the wall at " + ItoLog::Location(Player.ActorLocation)
				+ " (was " + From + "); the original collision result is used again");
		else if (Mode == "rejected")
			ItoLog::Info("Noclip", ItoLog::PlayerName(Player) + " not walked through at " + ItoLog::Location(Player.ActorLocation)
				+ ": " + Trace.Reason + "; the original collision result is kept");
		else
			ItoLog::Info("Noclip", ItoLog::PlayerName(Player) + " " + (Mode == "walk" ? "walks into" : "holds inside") + " the wall at "
				+ ItoLog::Location(Player.ActorLocation) + ": " + Trace.Reason + "; requested " + ItoLog::Location(Trace.Requested)
				+ ", applied " + ItoLog::Location(Trace.Applied) + ", support " + Trace.Support);
	}

	// Only over the default solver: special movement such as skating keeps its own solver and the option waits for it to end.
	void UseWallSolver()
	{
		UClass Control;
		UClass Remote;
		MoveComp.GetCurrentCollisionSolverType(Control, Remote);
		if (Control == UItoWalkThroughWallsSolver::StaticClass())
			return;
		if (Control != UDefaultCharacterCollisionSolver::StaticClass())
		{
			const FString Holder = Control != nullptr ? System::GetPathName(Control) : "no solver";
			if (Waiting != Holder)
				ItoLog::Info("Noclip", ItoLog::PlayerName(Player) + " keeps " + Holder + " while that movement lasts; walls pass again after it");
			Waiting = Holder;
			return;
		}
		Waiting = "";
		SavedControl = Control;
		MoveComp.UseCollisionSolver(UItoWalkThroughWallsSolver::StaticClass(), Remote);
	}

	// Also when another capability saved the wall solver as its own previous one and put it back after this one ended.
	void RestoreSolver()
	{
		UClass Control;
		UClass Remote;
		MoveComp.GetCurrentCollisionSolverType(Control, Remote);
		if (Control != UItoWalkThroughWallsSolver::StaticClass())
			return;
		MoveComp.UseCollisionSolver(SavedControl != nullptr ? SavedControl : UDefaultCharacterCollisionSolver::StaticClass(), Remote);
	}

	// Where it stands when that is free ground, else the nearest free ground around, the last proven safe position or where it
	// was turned on; then watched until it has walked away, so a fall or a stuck capsule goes back to a safe position.
	void Settle(FString Why)
	{
		const FVector From = Player.ActorLocation;
		const FVector Up = Player.MovementWorldUp;
		FVector Spot;
		FString Source = "";
		if (IsFreeSpot(From, Up))
		{
			Spot = From;
			Source = "where it stands";
		}
		else if (FindNearby(From, Up, Spot))
			Source = "the nearest free floor, " + int(Spot.Distance(From)) + " uu away";
		else if (!TakeFallback(Spot, Source))
		{
			ItoLog::Warning("Noclip", ItoLog::PlayerName(Player) + " stops walking through walls (" + Why + ") at " + ItoLog::Location(From)
				+ " with no free floor or safe position found; it stays where it is");
			return;
		}
		Place(Spot);
		bWatching = true;
		WatchSpot = Spot;
		WatchUp = Up;
		WatchTime = 0.f;
		StuckTime = 0.f;
		ItoLog::Info("Noclip", ItoLog::PlayerName(Player) + " stops walking through walls (" + Why + "); original collision at "
			+ Source + " " + ItoLog::Location(Spot) + ", no velocity kept");
	}

	bool TakeFallback(FVector& OutSpot, FString& OutSource) const
	{
		if (bHasSafe && Player.MovementWorldUp.DotProduct(SafeUp) > 0.9f && IsFreeSpot(SafeSpot, SafeUp))
		{
			OutSpot = SafeSpot;
			OutSource = "the last proven safe position";
			return true;
		}
		if (Player.MovementWorldUp.DotProduct(EnableUp) > 0.9f && IsFreeSpot(EnableSpot, EnableUp))
		{
			OutSpot = EnableSpot;
			OutSource = "where walking through walls began";
			return true;
		}
		return false;
	}

	void Place(FVector Spot)
	{
		if (!Spot.Equals(Player.ActorLocation, 1.f))
			Player.TeleportActor(Spot, Player.ActorRotation);
		MoveComp.SetVelocity(FVector::ZeroVector);
	}

	void Watch(float DeltaTime)
	{
		if (!ItoNoclip::Suspension(Player).IsEmpty())
		{
			bWatching = false;
			return;
		}
		WatchTime += DeltaTime;
		const FVector Here = Player.ActorLocation;
		const FVector Moved = WatchSpot - Here;
		const float Drop = Moved.DotProduct(WatchUp);
		StuckTime = IsCapsuleBlocked(Here, Player.MovementWorldUp) ? StuckTime + DeltaTime : 0.f;
		FString Problem = "";
		if (!MoveComp.IsGrounded() && Drop > FallDrop)
			Problem = "fell " + int(Drop) + " uu";
		else if (StuckTime > StuckLimit)
			Problem = "is stuck in geometry";
		if (Problem.IsEmpty())
		{
			if ((MoveComp.IsGrounded() && Here.Distance(WatchSpot) > FreeDistance) || WatchTime > WatchDuration)
				bWatching = false;
			return;
		}
		FVector Spot;
		FString Source;
		if (++Recoveries > MaxRecoveries || !TakeFallback(Spot, Source))
		{
			bWatching = false;
			ItoLog::Warning("Noclip", ItoLog::PlayerName(Player) + " " + Problem + " after walking through walls; no further recovery, the original void and respawn guards take over");
			return;
		}
		Place(Spot);
		WatchSpot = Spot;
		WatchUp = Player.MovementWorldUp;
		WatchTime = 0.f;
		StuckTime = 0.f;
		ItoLog::Warning("Noclip", ItoLog::PlayerName(Player) + " " + Problem + " after walking through walls; back at " + Source + " "
			+ ItoLog::Location(Spot) + " (recovery " + Recoveries + " of " + MaxRecoveries + ")");
	}

	bool IsCapsuleBlocked(FVector Feet, FVector Up) const
	{
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Player.OtherPlayer);
		const float HalfHeight = Player.CapsuleComponent.GetScaledCapsuleHalfHeight();
		const float Radius = Player.CapsuleComponent.GetScaledCapsuleRadius() - 2.f;
		const FVector Centre = Feet + Up * (HalfHeight + ClearanceLift);
		const FVector Span = Up * FMath::Max(0.f, HalfHeight - Radius - ClearanceLift);
		FHitResult Blocked;
		return System::SphereTraceSingle(Centre - Span, Centre + Span, Radius, ETraceTypeQuery::Visibility, false, Ignore,
			EDrawDebugTrace::None, Blocked, true) && Blocked.bBlockingHit;
	}

	bool IsFreeSpot(FVector Feet, FVector Up) const
	{
		if (IsCapsuleBlocked(Feet, Up))
			return false;
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Player.OtherPlayer);
		FHitResult Floor;
		return System::LineTraceSingle(Feet + Up * ClearanceLift, Feet - Up * FloorDepth, ETraceTypeQuery::Visibility, false, Ignore,
			EDrawDebugTrace::None, Floor, true) && Floor.bBlockingHit && Floor.ImpactNormal.DotProduct(Up) > 0.7f;
	}

	// Rings on the plane of the current gravity, each also half a step above and below, nearest first.
	bool FindNearby(FVector From, FVector Up, FVector& OutSpot) const
	{
		FVector Side = Math::ConstrainVectorToPlane(Player.ActorForwardVector, Up).GetSafeNormal();
		if (Side.IsNearlyZero())
			Side = Math::ConstrainVectorToPlane(FVector::ForwardVector, Up).GetSafeNormal();
		for (int Ring = 1; Ring <= SearchRings; ++Ring)
		{
			for (int Step = 0; Step < 8; ++Step)
			{
				const FVector Offset = Side.RotateAngleAxis(Step * 45.f, Up) * Ring * SearchStep;
				for (int Level = 0; Level <= 2; ++Level)
				{
					const float Height = Level == 0 ? 0.f : (Level == 1 ? SearchStep * 0.5f : -SearchStep * 0.5f);
					const FVector Candidate = From + Offset + Up * Height;
					if (IsFreeSpot(Candidate, Up))
					{
						OutSpot = Candidate;
						return true;
					}
				}
			}
		}
		return false;
	}
}
