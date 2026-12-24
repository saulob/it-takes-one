import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoAuthority;
import ItTakesOne.ItoRecall;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoMechanisms;
import ItTakesOne.ItoVortex;
import Vino.Movement.Swinging.SwingPoint;
import Vino.Movement.Swinging.SwingComponent;
import Vino.Movement.Swinging.SwingAttachCapability;
import Vino.Movement.Components.MovementComponent;
import Vino.PlayerHealth.PlayerHealthStatics;

enum EItoSwingPhase
{
	Idle,
	Course,
	BirdFall,
	BirdFlight,
	BirdPlatform
}

class UItoSwingState : UObjectTickable
{
	EItoSwingPhase Phase = EItoSwingPhase::Idle;
	float PhaseSince = -100.f;
	ASwingPoint CodyPoint;
	ASwingPoint MayPoint;
	AActor Platform;
	AActor FallLimit;
	float ResolvedAt = -100.f;
	USwingPointComponent HumanPoint;
	USwingPointComponent Ridden;
	USwingPointComponent Assigned;
	AHazePlayerCharacter AssignedTo;
	AHazePlayerCharacter HeldBy;
	FName HeldAction;
	bool bHeld = false;
	float PressedAt = -100.f;
	float AttachedAt = -100.f;
	float UnreachableSince = -1.f;
	float AirborneSince = -1.f;
	float StrandedSince = -1.f;
	int Attempts = 0;
	bool bOwnWasNear = false;
	bool bRescue = false;
	FVector RescueSpot;
	FRotator RescueRotation;
	FString RescueWhy = "";
	float RescueAt = -100.f;
	bool bHanging = false;
	int Grabs = 0;
	int Rescues = 0;
	bool bHasLanding = false;
	FVector Landing;
	float NearestGap = -1.f;
	float JumpedAt = -100.f;
	FString LastEvent = "";
};

namespace UItoSwingState
{
	UItoSwingState Get()
	{
		return Cast<UItoSwingState>(Game::GetSingleton(UItoSwingState::StaticClass()));
	}
};

namespace ItoSwingAssist
{
	const FString Family = "ClockworkSwing";
	const FString ClaimOwner = "SwingAssist";
	const FString Level = "/Game/Maps/Clockwork/LowerTower/Clockwork_ClockTowerLower_EvilBirdRoom_BP";
	const float PressTime = 0.1f;
	const float RetryTime = 0.4f;
	const int MaxAttempts = 3;
	const float WalkGrace = 1.5f;
	const float FallPatience = 1.f;
	const float FallLimitMargin = 3000.f;
	const float NearShare = 0.8f;
	const float LeavingShare = 0.9f;
	// Far less than the generic 3000 uu: a fall here ends in a trigger, not on a floor.
	const float SmallDrop = 400.f;
	const float RejoinReach = 900.f;
	const float JumpRange = 2600.f;
	const float SwingLimit = 7.f;
	const float PlatformReach = 4500.f;
	const float FlightLimit = 15.f;
	const float RescueInterval = 1.f;
	const float RescueLapse = 0.5f;
	const float EdgeJump = 1200.f;
	const float JumpEvery = 1.5f;

	float Now()
	{
		return Time::GetGameTimeSeconds();
	}

	void NoteSwing(UItoSwingState State, FString Text)
	{
		State.LastEvent = Text;
		ItoLog::Info("SwingAssist", Text);
	}

	FString PhaseName(EItoSwingPhase Phase)
	{
		if (Phase == EItoSwingPhase::Course)
			return "swing course";
		if (Phase == EItoSwingPhase::BirdFall)
			return "Evil Bird fall";
		if (Phase == EItoSwingPhase::BirdFlight)
			return "Evil Bird flight";
		if (Phase == EItoSwingPhase::BirdPlatform)
			return "Evil Bird platform";
		return "idle";
	}

	AActor Placed(FString ActorName)
	{
		return Cast<AActor>(FindObject(nullptr, ItoMechanisms::PlacedPath(Level, ActorName)));
	}

	bool RoomLoaded(UItoSwingState State)
	{
		if (System::IsValid(State.CodyPoint) && System::IsValid(State.MayPoint) && System::IsValid(State.Platform) && System::IsValid(State.FallLimit))
			return true;
		if (Time::GetRealTimeSeconds() - State.ResolvedAt < 2.f)
			return false;
		State.ResolvedAt = Time::GetRealTimeSeconds();
		State.CodyPoint = Cast<ASwingPoint>(Placed("BP_SwingPoint8"));
		State.MayPoint = Cast<ASwingPoint>(Placed("BP_SwingPoint_2"));
		State.Platform = Placed("BP_EvilBirdPlatform_2");
		State.FallLimit = Placed("PlayerTrigger_1");
		return System::IsValid(State.CodyPoint) && System::IsValid(State.MayPoint) && System::IsValid(State.Platform) && System::IsValid(State.FallLimit);
	}

	USwingPointComponent BirdPoint(UItoSwingState State, AHazePlayerCharacter Player)
	{
		return Player.IsCody() ? State.CodyPoint.SwingPointComponent : State.MayPoint.SwingPointComponent;
	}

	USwingPointComponent PointOf(AHazePlayerCharacter Player)
	{
		USwingingComponent Swinging = USwingingComponent::Get(Player);
		if (Swinging == nullptr || !Swinging.IsSwinging())
			return nullptr;
		return Swinging.GetActiveSwingPoint();
	}

	bool IsSwinging(AHazePlayerCharacter Player)
	{
		return PointOf(Player) != nullptr;
	}

	bool IsGrounded(AHazePlayerCharacter Player)
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		return Movement != nullptr && Movement.IsGrounded();
	}

	bool IsFalling(AHazePlayerCharacter Player)
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		return Movement != nullptr && !Movement.IsGrounded() && Movement.Velocity.DotProduct(Player.MovementWorldUp) < 0.f;
	}

	float Reach(USwingPointComponent Point)
	{
		return Point.GetDistance(EHazeActivationPointDistanceType::Selectable);
	}

	FString PointName(USwingPointComponent Point)
	{
		if (Point == nullptr || Point.Owner == nullptr)
			return "no point";
		return Point.Owner.Name.ToString();
	}

	bool InCourse(USwingPointComponent Point)
	{
		if (Point == nullptr)
			return false;
		const FString Path = System::GetPathName(Point.Owner);
		return Path.Contains("/Maps/Clockwork/") || Path.Contains("/Maps/SnowGlobe/") || Path.Contains("/Maps/Garden/");
	}

	bool ServesCharacter(USwingPointComponent Point, AHazePlayerCharacter Player)
	{
		if (Point.ValidationType == EHazeActivationPointActivatorType::None)
			return false;
		if (Point.ValidationType == EHazeActivationPointActivatorType::May)
			return Player.IsMay();
		if (Point.ValidationType == EHazeActivationPointActivatorType::Cody)
			return Player.IsCody();
		return true;
	}

	bool ClearLine(AHazePlayerCharacter Player, USwingPointComponent Point, FVector Location, float Radius)
	{
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Player.OtherPlayer);
		AActor Support = Point.Owner;
		for (int Depth = 0; Support != nullptr && Depth < 4; ++Depth)
		{
			Ignore.Add(Support);
			Support = Support.GetAttachParentActor();
		}
		FHitResult Hit;
		if (Radius <= 0.f)
			return !System::LineTraceSingle(Location, Point.WorldLocation, ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Hit, true)
				|| !Hit.bBlockingHit;
		return !System::SphereTraceSingle(Point.WorldLocation, Location, Radius, ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Hit, true)
			|| !Hit.bBlockingHit;
	}

	// The rules of USwingPointComponent::SetupActivationStatus without its camera part: the companion's camera follows nobody.
	bool CanTake(AHazePlayerCharacter Player, USwingPointComponent Point, FString& OutWhy)
	{
		if (!System::IsValid(Point) || !Point.bEnabled)
		{
			OutWhy = "the point is disabled or unloaded";
			return false;
		}
		if (!ServesCharacter(Point, Player))
		{
			OutWhy = "the point is the other character's";
			return false;
		}
		const FVector Offset = Player.CapsuleComponent.WorldLocation - Point.WorldLocation;
		if (Offset.Size() > Reach(Point))
		{
			OutWhy = "" + int(Offset.Size()) + " uu away, reach " + int(Reach(Point));
			return false;
		}
		if (IsGrounded(Player) && Offset.DotProduct(Player.MovementWorldUp) > 0.f)
		{
			OutWhy = "standing above the point";
			return false;
		}
		if (System::GetGameTimeInSeconds() - Point.PlayerDetachTime[Player] < Point.AttachSettings.CooldownBehind)
		{
			OutWhy = "just let go of it";
			return false;
		}
		if (!ClearLine(Player, Point, Player.GetActorCenterLocation(), 0.f))
		{
			OutWhy = "the rope's line is blocked";
			return false;
		}
		return true;
	}

	// Below the point, far enough for USwingRadialMovementCapability to start at once and inside the point's own reach.
	float HangDepth(float PointReach, float RopeLength)
	{
		return FMath::Min(FMath::Max(RopeLength, PointReach - RopeLength + 80.f), PointReach - 150.f);
	}

	bool SpotUnder(AHazePlayerCharacter Player, USwingPointComponent Point, FVector Side, FVector& OutSpot)
	{
		const FVector Down = Player.MovementWorldUp * -1.f;
		const float Depth = HangDepth(Reach(Point), Point.RopeLength);
		TArray<float> Tilts;
		Tilts.Add(0.f);
		Tilts.Add(20.f);
		Tilts.Add(-20.f);
		for (float Tilt : Tilts)
		{
			const FVector Spot = Point.WorldLocation + Down.RotateAngleAxis(Tilt, Side) * Depth;
			if (Spot.Distance(Player.OtherPlayer.ActorLocation) < 150.f || !ClearLine(Player, Point, Spot, 45.f))
				continue;
			OutSpot = Spot;
			return true;
		}
		return false;
	}

	bool SpotBeside(AHazePlayerCharacter Player, AHazePlayerCharacter Human, FVector& OutSpot, FString& OutWhy)
	{
		for (FVector Candidate : ItoRecall::Candidates(Human, Human.ActorLocation))
		{
			if (ItoRecall::ValidateSpot(Player, Human.MovementWorldUp, Human.ActorLocation, Candidate, "", true, OutSpot, OutWhy))
				return true;
		}
		return false;
	}

	// The rising half of an arc that carries the character toward its goal: the moment for the original swing jump.
	bool JumpsWell(FVector Velocity, FVector Up, FVector ToGoal, float AngleShare)
	{
		const FVector Flat = Velocity - Up * Velocity.DotProduct(Up);
		const float Toward = Flat.DotProduct(ToGoal.GetSafeNormal());
		return Toward >= 200.f && Toward >= Flat.Size() * 0.7f && Velocity.DotProduct(Up) > 0.f && AngleShare >= 0.45f;
	}

	// Closer than ever to the point: the companion is still on its way, so the preventive recovery keeps waiting.
	void NoteApproach(UItoSwingState State, float Gap)
	{
		if (State.NearestGap >= 0.f && Gap > State.NearestGap - 40.f)
			return;
		State.NearestGap = Gap;
		if (State.UnreachableSince >= 0.f)
			State.UnreachableSince = Now();
	}

	// The companion capability owns every companion teleport: it takes the request on its next update.
	bool TakeRescue(FVector& OutSpot, FRotator& OutRotation, FString& OutWhy)
	{
		UItoSwingState State = UItoSwingState::Get();
		if (State == nullptr || !State.bRescue)
			return false;
		State.bRescue = false;
		if (Now() - State.RescueAt > RescueLapse)
			return false;
		OutSpot = State.RescueSpot;
		OutRotation = State.RescueRotation;
		OutWhy = State.RescueWhy;
		return true;
	}

	FString Describe()
	{
		UItoSwingState State = UItoSwingState::Get();
		if (State == nullptr || (State.Phase == EItoSwingPhase::Idle && State.LastEvent.IsEmpty()))
			return "";
		return PhaseName(State.Phase) + ", grabs " + State.Grabs + ", preventive recoveries " + State.Rescues + ", last: " + State.LastEvent;
	}
}

// Runs on the human. The companion answers the human's grapple (RB) with the original SwingAttach action on the same point, or
// on its own point of the Evil Bird, swings, lets go and lands through the original swing capabilities.
class UItoSwingAssistCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::GamePlay;

	AHazePlayerCharacter Player;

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
		UItoSwingState State = UItoSwingState::Get();
		if (State != nullptr)
			EndAssist(State, "the human switched characters");
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UItoSwingState State = UItoSwingState::Get();
		AHazePlayerCharacter Companion = Player.OtherPlayer;
		if (State == nullptr || Companion == nullptr)
			return;
		StepPress(State);
		if (Game::IsInLoadingScreen() || Player.bIsControlledByCutscene || Companion.bIsControlledByCutscene || IsPlayerDead(Companion))
		{
			EndAssist(State, "a loading screen, a cutscene or the companion's death");
			return;
		}
		WatchCompanion(State, Companion);
		if (ItoSwingAssist::RoomLoaded(State))
		{
			const bool bArmed = ItoSwingAssist::BirdPoint(State, Companion).bEnabled && ItoSolo::ShouldAdapt(State.CodyPoint, ItoSwingAssist::Family);
			if (bArmed)
			{
				SetPhase(State, EItoSwingPhase::BirdFall, "the bird's two grapple points are enabled");
				TickFall(State, Companion);
				return;
			}
			if (State.Phase == EItoSwingPhase::BirdFall)
				SetPhase(State, EItoSwingPhase::BirdFlight, "the bird threw both characters toward the platform");
			if (State.Phase == EItoSwingPhase::BirdFlight)
			{
				TickFlight(State, Companion);
				return;
			}
			const FVector Offset = Player.ActorLocation - State.Platform.ActorLocation;
			if (Offset.Size() < ItoSwingAssist::PlatformReach)
			{
				SetPhase(State, EItoSwingPhase::BirdPlatform, "the human is on " + State.Platform.Name.ToString());
				TickPlatform(State, Companion);
				return;
			}
		}
		if (State.Phase != EItoSwingPhase::Idle && State.Phase != EItoSwingPhase::Course)
			EndAssist(State, "the Evil Bird room was left or unloaded");
		TickCourse(State, Companion);
	}

	void SetPhase(UItoSwingState State, EItoSwingPhase Phase, FString Why)
	{
		if (State.Phase == Phase)
			return;
		ItoSwingAssist::NoteSwing(State, ItoSwingAssist::PhaseName(State.Phase) + " -> " + ItoSwingAssist::PhaseName(Phase) + ": " + Why);
		State.Phase = Phase;
		State.PhaseSince = ItoSwingAssist::Now();
		State.Attempts = 0;
		State.UnreachableSince = -1.f;
		State.StrandedSince = -1.f;
		State.bOwnWasNear = false;
	}

	void EndAssist(UItoSwingState State, FString Why)
	{
		EndPress(State);
		Unassign(State);
		State.bRescue = false;
		State.HumanPoint = nullptr;
		if (State.Phase == EItoSwingPhase::Idle)
			return;
		SetPhase(State, EItoSwingPhase::Idle, Why);
		State.Ridden = nullptr;
		State.bHanging = false;
		ItoCompanionMove::Release(ItoSwingAssist::ClaimOwner, Why);
		ItoAuthority::Release(ItoSwingAssist::ClaimOwner, Why);
	}

	void Claim(UItoSwingState State, EItoCompanionMode Mode, FString Sequence, FString Step, FString Objective)
	{
		FItoClaim Wanted;
		Wanted.Owner = ItoSwingAssist::ClaimOwner;
		Wanted.Sequence = Sequence;
		Wanted.Mode = Mode;
		Wanted.Phase = ItoSwingAssist::PhaseName(State.Phase);
		Wanted.Step = Step;
		Wanted.HumanRole = ItoLog::PlayerName(Player);
		Wanted.CompanionRole = ItoLog::PlayerName(Player.OtherPlayer);
		Wanted.Objective = Objective;
		Wanted.RecoveryContext = "under its grapple point or beside the grounded human";
		ItoAuthority::PostAs(Wanted, ItoLog::PlayerName(Player));
		ItoAssist::NoteActivity(Step);
	}

	// ---- original actions

	// A scripted action held for one frame is not seen as started, so each press is a short pulse.
	void Press(UItoSwingState State, AHazePlayerCharacter Companion, FName Action)
	{
		EndPress(State);
		Companion.SetCapabilityActionState(Action, EHazeActionState::Active);
		State.HeldBy = Companion;
		State.HeldAction = Action;
		State.bHeld = true;
		State.PressedAt = ItoSwingAssist::Now();
	}

	void StepPress(UItoSwingState State)
	{
		const float Age = ItoSwingAssist::Now() - State.PressedAt;
		if (State.bHeld && Age > ItoSwingAssist::PressTime)
			EndPress(State);
		if (State.bRescue && ItoSwingAssist::Now() - State.RescueAt > ItoSwingAssist::RescueLapse)
			State.bRescue = false;
		if (State.Assigned != nullptr && Age > ItoSwingAssist::PressTime * 2.f)
			Unassign(State);
	}

	void EndPress(UItoSwingState State)
	{
		if (!State.bHeld)
			return;
		State.bHeld = false;
		if (State.HeldBy != nullptr)
			State.HeldBy.SetCapabilityActionState(State.HeldAction, EHazeActionState::Inactive);
	}

	void Unassign(UItoSwingState State)
	{
		if (State.AssignedTo != nullptr)
		{
			USwingingComponent Swinging = USwingingComponent::Get(State.AssignedTo);
			if (Swinging != nullptr)
				Swinging.ItoAssignedPoint = nullptr;
		}
		State.Assigned = nullptr;
		State.AssignedTo = nullptr;
	}

	void Grab(UItoSwingState State, AHazePlayerCharacter Companion, USwingPointComponent Point)
	{
		USwingingComponent Swinging = USwingingComponent::Get(Companion);
		if (Swinging == nullptr)
			return;
		Swinging.ItoAssignedPoint = Point;
		State.Assigned = Point;
		State.AssignedTo = Companion;
		State.Attempts += 1;
		Press(State, Companion, n"SwingAttach");
		ItoSwingAssist::NoteSwing(State, ItoLog::PlayerName(Companion) + " presses the grapple for " + ItoSwingAssist::PointName(Point) + " (attempt "
			+ State.Attempts + ", " + int(Companion.ActorLocation.Distance(Point.WorldLocation)) + " uu)");
	}

	void WatchCompanion(UItoSwingState State, AHazePlayerCharacter Companion)
	{
		USwingPointComponent Point = ItoSwingAssist::PointOf(Companion);
		if (Point != nullptr && (!State.bHanging || Point != State.Ridden))
		{
			State.Grabs += 1;
			State.Attempts = 0;
			State.AttachedAt = ItoSwingAssist::Now();
			State.UnreachableSince = -1.f;
			ItoSwingAssist::NoteSwing(State, ItoLog::PlayerName(Companion) + " attached to " + ItoSwingAssist::PointName(Point));
			State.Ridden = Point;
			Unassign(State);
		}
		else if (Point == nullptr && State.bHanging)
			ItoSwingAssist::NoteSwing(State, ItoLog::PlayerName(Companion) + " released " + ItoSwingAssist::PointName(State.Ridden));
		State.bHanging = Point != nullptr;
		const bool bAirborne = Point == nullptr && !ItoSwingAssist::IsGrounded(Companion);
		if (!bAirborne)
			State.AirborneSince = -1.f;
		else if (State.AirborneSince < 0.f)
			State.AirborneSince = ItoSwingAssist::Now();
	}

	// ---- recovery

	bool RequestRescue(UItoSwingState State, FVector Spot, FRotator Rotation, FString Why)
	{
		if (ItoSwingAssist::Now() - State.RescueAt < ItoSwingAssist::RescueInterval)
			return false;
		State.bRescue = true;
		State.RescueSpot = Spot;
		State.RescueRotation = Rotation;
		State.RescueWhy = Why;
		State.RescueAt = ItoSwingAssist::Now();
		State.Rescues += 1;
		State.Attempts = 0;
		State.UnreachableSince = -1.f;
		ItoSwingAssist::NoteSwing(State, "preventive recovery to " + ItoLog::Location(Spot) + ": " + Why);
		return true;
	}

	void RescueUnder(UItoSwingState State, AHazePlayerCharacter Companion, USwingPointComponent Point, FString Why)
	{
		if (!System::IsValid(Point) || !Point.bEnabled || !ItoSwingAssist::ServesCharacter(Point, Companion))
			return;
		FVector Spot;
		if (ItoSwingAssist::SpotUnder(Companion, Point, Player.ActorRightVector, Spot))
		{
			if (RequestRescue(State, Spot, Player.ActorRotation, "in reach of " + ItoSwingAssist::PointName(Point) + " (" + Why + ")"))
				State.bOwnWasNear = true;
		}
		else
			ItoLog::Limited("swing:nospot", 5.f, "SwingAssist", "no clear spot under " + ItoSwingAssist::PointName(Point) + " (" + Why + ")");
	}

	void RescueBeside(UItoSwingState State, AHazePlayerCharacter Companion, FString Why)
	{
		FVector Spot;
		FString Refused = "";
		if (ItoSwingAssist::SpotBeside(Companion, Player, Spot, Refused))
			RequestRescue(State, Spot, Player.ActorRotation, "beside the human (" + Why + ")");
		else
			ItoLog::Limited("swing:nofloor", 5.f, "SwingAssist", "no safe floor beside the human yet (" + Why + "; " + Refused + ")");
	}

	// The original grapple first; the companion is placed under the point only when it cannot reach it.
	void Take(UItoSwingState State, AHazePlayerCharacter Companion, USwingPointComponent Point, float Patience)
	{
		const float Now = ItoSwingAssist::Now();
		if (State.bHeld || State.bRescue || Now - State.PressedAt < ItoSwingAssist::RetryTime)
			return;
		FString Why = "the grapple did not start";
		if (State.Attempts < ItoSwingAssist::MaxAttempts && ItoSwingAssist::CanTake(Companion, Point, Why))
		{
			State.UnreachableSince = -1.f;
			Grab(State, Companion, Point);
			return;
		}
		if (State.UnreachableSince < 0.f)
		{
			State.UnreachableSince = Now;
			ItoSwingAssist::NoteSwing(State, ItoSwingAssist::PointName(Point) + " selected for " + ItoLog::PlayerName(Companion) + " but not taken yet: " + Why);
		}
		if (Now - State.UnreachableSince >= Patience)
			RescueUnder(State, Companion, Point, Why);
	}

	// ---- Evil Bird

	void TickFall(UItoSwingState State, AHazePlayerCharacter Companion)
	{
		if (ItoAssist::HoldsPosition(Companion))
			ItoAssist::LeavePosition("the Evil Bird escape started");
		USwingPointComponent Point = ItoSwingAssist::BirdPoint(State, Companion);
		const bool bHumanHangs = ItoSwingAssist::IsSwinging(Player);
		const bool bHangs = ItoSwingAssist::IsSwinging(Companion);
		Claim(State, EItoCompanionMode::BossSequence, "Evil Bird escape", bHangs ? "Hanging from the Evil Bird" : "Grapple: ready for the Evil Bird",
			"grab " + ItoSwingAssist::PointName(Point) + " with the human");
		if (bHangs || IsPlayerDead(Player))
			return;
		// The first grab ends the human's slow motion (SpeedUp), so the companion waits for it unless its own point slips away.
		const bool bMissing = AboutToMiss(State, Companion, Point);
		if (bHumanHangs || bMissing)
			Take(State, Companion, Point, bMissing ? 0.f : ItoSwingAssist::FallPatience);
	}

	bool AboutToMiss(UItoSwingState State, AHazePlayerCharacter Companion, USwingPointComponent Point)
	{
		if (ItoSwingAssist::IsGrounded(Companion))
			return false;
		const float Share = Companion.ActorLocation.Distance(Point.WorldLocation) / ItoSwingAssist::Reach(Point);
		if (Share < ItoSwingAssist::NearShare)
			State.bOwnWasNear = true;
		if (State.bOwnWasNear && Share > ItoSwingAssist::LeavingShare)
			return true;
		FVector Origin;
		FVector Extent;
		State.FallLimit.GetActorBounds(false, Origin, Extent);
		return Companion.ActorLocation.Z - (Origin.Z + Extent.Z) < ItoSwingAssist::FallLimitMargin;
	}

	void TickFlight(UItoSwingState State, AHazePlayerCharacter Companion)
	{
		const FVector Center = State.Platform.ActorLocation;
		Claim(State, EItoCompanionMode::BossSequence, "Evil Bird escape", "Flying to the platform", "land on " + State.Platform.Name.ToString());
		ItoCompanionMove::MoveToward(ItoSwingAssist::ClaimOwner, "landing on the bird's platform", Center, false, 300.f);
		const bool bHumanDown = ItoSwingAssist::IsGrounded(Player);
		const bool bDown = ItoSwingAssist::IsGrounded(Companion);
		if (bHumanDown && bDown)
		{
			ItoAuthority::Confirm("both characters landed on " + State.Platform.Name.ToString());
			EndAssist(State, "both characters landed");
			return;
		}
		if (bHumanDown && ItoSwingAssist::IsFalling(Companion) && Drop(Companion) > ItoSwingAssist::SmallDrop)
			RescueBeside(State, Companion, "it missed the platform");
		else if (ItoSwingAssist::Now() - State.PhaseSince > ItoSwingAssist::FlightLimit)
			EndAssist(State, "no landing in " + int(ItoSwingAssist::FlightLimit) + " s");
	}

	void TickPlatform(UItoSwingState State, AHazePlayerCharacter Companion)
	{
		if (ItoSwingAssist::IsGrounded(Player) && !IsPlayerDead(Player) && Companion.GetAttachParentActor() == nullptr
			&& ItoSwingAssist::IsFalling(Companion) && Drop(Companion) > ItoSwingAssist::SmallDrop)
			RescueBeside(State, Companion, "it fell through the broken platform");
	}

	float Drop(AHazePlayerCharacter Companion)
	{
		const FVector Offset = Player.ActorLocation - Companion.ActorLocation;
		return Offset.DotProduct(Player.MovementWorldUp);
	}

	// ---- the other swing points of Cuckoo Clock and Snow Globe

	// Another puzzle's task or position comes first: companion Cody holding the swing arm in time is one of them.
	bool IsUnclaimed(AHazePlayerCharacter Companion)
	{
		if (!ItoConfig::IsOn(ItoConfig::AutoCompanion) || ItoAssist::IsBusy() || ItoAssist::KeepsPlace() || !ItoAssist::SeparationName().IsEmpty())
			return false;
		if (Companion.GetAttachParentActor() != nullptr)
			return false;
		const FString Holder = ItoAuthority::ClaimOwner();
		return Holder.IsEmpty() || Holder == ItoSwingAssist::ClaimOwner;
	}

	void TickCourse(UItoSwingState State, AHazePlayerCharacter Companion)
	{
		USwingPointComponent Mine = ItoSwingAssist::PointOf(Companion);
		USwingPointComponent Theirs = ItoSwingAssist::PointOf(Player);
		if (State.Phase == EItoSwingPhase::Idle && !ItoSwingAssist::InCourse(Theirs) && !ItoSwingAssist::InCourse(Mine))
			return;
		if (!IsUnclaimed(Companion))
		{
			EndAssist(State, "another task or position owns the companion");
			return;
		}
		if (State.Phase == EItoSwingPhase::Idle)
		{
			if (!ItoSolo::ShouldAdapt(Theirs != nullptr ? Theirs.Owner : Mine.Owner, ItoSwingAssist::Family))
				return;
			SetPhase(State, EItoSwingPhase::Course, "the human uses " + ItoSwingAssist::PointName(Theirs));
		}
		if (Theirs != nullptr && Theirs != State.HumanPoint)
		{
			State.HumanPoint = Theirs;
			State.NearestGap = -1.f;
			State.Attempts = 0;
			State.UnreachableSince = -1.f;
			ItoSwingAssist::NoteSwing(State, "the human grappled " + ItoSwingAssist::PointName(Theirs));
		}
		Claim(State, EItoCompanionMode::IndependentRoute, "swing points", Mine != nullptr ? "Swinging with you" : "Grapple: following your swing",
			"cross the gap through the human's grapple points");
		if (IsPlayerDead(Player))
			return;
		if (Theirs != nullptr)
			State.bHasLanding = false;
		else if (!State.bHasLanding && ItoSwingAssist::IsGrounded(Player))
		{
			State.bHasLanding = true;
			State.Landing = Player.ActorLocation;
		}
		FVector Onward;
		if (Mine != nullptr)
			Swing(State, Companion, Mine, Theirs);
		else if (Theirs != nullptr)
			Approach(State, Companion, Theirs);
		else if (ItoSwingAssist::IsGrounded(Player))
			Join(State, Companion);
		else if (State.HumanPoint != State.Ridden && System::IsValid(State.HumanPoint))
		{
			if (ItoVortex::AfterSwing(State.HumanPoint, Onward))
				Approach(State, Companion, State.HumanPoint);
			else
				TakeInReach(State, Companion, State.HumanPoint);
		}
	}

	void Swing(UItoSwingState State, AHazePlayerCharacter Companion, USwingPointComponent Mine, USwingPointComponent Theirs)
	{
		State.StrandedSince = -1.f;
		if (Mine == Theirs)
		{
			const FVector Heading = Math::ConstrainVectorToPlane(Player.ActorVelocity, Player.MovementWorldUp).GetSafeNormal();
			ItoCompanionMove::MoveToward(ItoSwingAssist::ClaimOwner, "swinging with the human", Companion.ActorLocation + Heading * 1000.f, false);
			return;
		}
		// Past the human's next stop the human itself can be pillars or a whole walk away.
		FVector Goal;
		const bool bOnward = ItoVortex::AfterSwing(Mine, Goal);
		if (!bOnward)
		{
			Goal = Theirs != nullptr ? Theirs.WorldLocation : Player.ActorLocation;
			if (Theirs == nullptr && State.bHasLanding && Player.ActorLocation.Distance(Companion.ActorLocation) > ItoSwingAssist::JumpRange)
				Goal = State.Landing;
		}
		ItoCompanionMove::MoveToward(ItoSwingAssist::ClaimOwner, "swinging toward the human", Goal, false);
		if (!bOnward && Theirs == nullptr && !State.bHasLanding)
			return;
		LetGo(State, Companion, Mine, Goal);
	}

	// The original swing jump on the rising half of the arc toward the goal.
	void LetGo(UItoSwingState State, AHazePlayerCharacter Companion, USwingPointComponent Mine, FVector Goal)
	{
		const float Age = ItoSwingAssist::Now() - State.AttachedAt;
		const FVector Up = Companion.MovementWorldUp;
		const FVector ToGoal = Math::ConstrainVectorToPlane(Goal - Companion.ActorLocation, Up);
		if (Age > ItoSwingAssist::SwingLimit || (Age > 2.5f && ToGoal.Size() > ItoSwingAssist::JumpRange))
		{
			if (ItoSwingAssist::Now() - State.PressedAt < ItoSwingAssist::RetryTime)
				return;
			State.PressedAt = ItoSwingAssist::Now();
			ForceStopSwinging(Companion);
			ItoSwingAssist::NoteSwing(State, "let go of " + ItoSwingAssist::PointName(Mine) + " without a jump: the goal is " + int(ToGoal.Size()) + " uu away after " + int(Age) + " s");
			return;
		}
		if (Age < 1.f || State.bHeld || ItoSwingAssist::Now() - State.PressedAt < ItoSwingAssist::RetryTime)
			return;
		if (!ItoSwingAssist::JumpsWell(UHazeMovementComponent::Get(Companion).Velocity, Up, ToGoal, USwingingComponent::Get(Companion).GetSwingAnglePercentage()))
			return;
		Press(State, Companion, ActionNames::SwingJump);
		ItoSwingAssist::NoteSwing(State, ItoLog::PlayerName(Companion) + " jumps off " + ItoSwingAssist::PointName(Mine) + " toward " + ItoLog::Location(Goal)
			+ ", " + int(ToGoal.Size()) + " uu");
	}

	void Approach(UItoSwingState State, AHazePlayerCharacter Companion, USwingPointComponent Point)
	{
		const FVector Offset = Point.WorldLocation - Companion.ActorLocation;
		const float Below = Offset.DotProduct(Companion.MovementWorldUp);
		const bool bLost = ItoSwingAssist::IsFalling(Companion) && Below > ItoSwingAssist::Reach(Point) + 200.f;
		ItoSwingAssist::NoteApproach(State, Offset.Size());
		Take(State, Companion, Point, bLost ? 0.f : ItoSwingAssist::WalkGrace);
		const bool bEdge = ItoSwingAssist::IsGrounded(Companion) && !FloorAhead(Companion, Offset);
		const bool bJumps = bEdge && Offset.Size() > ItoSwingAssist::Reach(Point) && Offset.Size() < ItoSwingAssist::Reach(Point) + ItoSwingAssist::EdgeJump;
		if (bEdge && !bJumps)
			return;
		ItoCompanionMove::MoveToward(ItoSwingAssist::ClaimOwner, "into reach of the grapple point", Point.WorldLocation, false, 200.f);
		if (!bJumps || ItoSwingAssist::Now() - State.JumpedAt < ItoSwingAssist::JumpEvery)
			return;
		State.JumpedAt = ItoSwingAssist::Now();
		ItoCompanionMove::Jump(ItoSwingAssist::ClaimOwner, true, "off the ledge into reach of " + ItoSwingAssist::PointName(Point));
	}

	// The grapple is the way over a gap: the companion never walks off the ledge before it.
	bool FloorAhead(AHazePlayerCharacter Companion, FVector Offset)
	{
		const FVector Up = Companion.MovementWorldUp;
		const FVector Ahead = Companion.ActorLocation + Math::ConstrainVectorToPlane(Offset, Up).GetSafeNormal() * 150.f;
		TArray<AActor> Ignore;
		Ignore.Add(Companion);
		Ignore.Add(Player);
		FHitResult Hit;
		return System::LineTraceSingle(Ahead + Up * 60.f, Ahead - Up * 200.f, ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Hit, true)
			&& Hit.bBlockingHit;
	}

	void TakeInReach(UItoSwingState State, AHazePlayerCharacter Companion, USwingPointComponent Point)
	{
		FString Why;
		if (State.Attempts < ItoSwingAssist::MaxAttempts && ItoSwingAssist::CanTake(Companion, Point, Why))
			Take(State, Companion, Point, ItoSwingAssist::WalkGrace);
	}

	// The human stands on the other side.
	void Join(UItoSwingState State, AHazePlayerCharacter Companion)
	{
		const float Now = ItoSwingAssist::Now();
		const float Apart = Companion.ActorLocation.Distance(Player.ActorLocation);
		if (ItoSwingAssist::IsGrounded(Companion))
		{
			if (Apart < ItoSwingAssist::RejoinReach && FMath::Abs(Drop(Companion)) < ItoSwingAssist::SmallDrop)
			{
				EndAssist(State, "both characters stand together again; Smart Follow resumes");
				return;
			}
			if (State.HumanPoint != State.Ridden && System::IsValid(State.HumanPoint))
				TakeInReach(State, Companion, State.HumanPoint);
			if (State.StrandedSince < 0.f)
				State.StrandedSince = Now;
			else if (Now - State.StrandedSince > ItoSwingAssist::WalkGrace)
				RescueBeside(State, Companion, "left " + int(Apart) + " uu behind the crossing");
			return;
		}
		ItoCompanionMove::MoveToward(ItoSwingAssist::ClaimOwner, "landing beside the human", Player.ActorLocation, false, 200.f);
		const bool bDropped = ItoSwingAssist::IsFalling(Companion) && Drop(Companion) > ItoSwingAssist::SmallDrop;
		if (bDropped || (State.AirborneSince > 0.f && Now - State.AirborneSince > 4.f))
			RescueBeside(State, Companion, "it fell short of the landing");
	}
}
