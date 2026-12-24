import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAuthority;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoCoop;
import Cake.LevelSpecific.PlayRoom.GoldBerg.Dino.DinoCrane;
import Cake.LevelSpecific.PlayRoom.GoldBerg.Dino.DinoCranePlatformInteraction;
import Cake.LevelSpecific.PlayRoom.GoldBerg.Dino.DinoCraneRidingComponent;
import Vino.Checkpoints.Volumes.DeathVolume;
import Vino.Movement.Components.MovementComponent;
import Vino.Movement.SplineLock.SplineLockComponent;
import Vino.PlayerHealth.PlayerHealthStatics;

enum EItoCraneStep
{
	Idle,
	Reach,
	Grab,
	Board,
	Carry,
	Unload,
	Release,
	Hold
}

// What the companion does in the side-scrolling platform section: it works the crane for a platformer who walks, it walks
// for a human who works the crane, it takes the empty crane, or it keeps its place on the route until the crane has a rider.
enum EItoCraneRole
{
	None,
	Seat,
	Operates,
	Crosses,
	Stays
}

// The traversal belongs to the section, not to the companion capability: a character switch only hands the control over.
class UItoDinoLandState : UObjectTickable
{
	TArray<ADinoCranePlatformInteraction> Platforms;
	TArray<ADeathVolume> DeathVolumes;
	AActor Crane;
	float CraneSoughtAt = -100.f;
	float Refreshed = -100.f;
	ADinoCranePlatformInteraction Target;
	EItoCraneStep Step = EItoCraneStep::Idle;
	float BoardFraction = 0.f;
	float GoalFraction = 1.f;
	bool bModHolds = false;
	bool bDriving = false;
	TArray<ADinoCranePlatformInteraction> Pinned;
	TArray<float> PinnedGravity;
	TArray<int> PinnedSafe;
	TArray<ADinoCranePlatformInteraction> Done;
	FVector Heading;
	bool bHasSafeSpot = false;
	FVector SafeSpot;
	FRotator SafeRotation;
	int GrabTicks = 0;
	int SettleTicks = 0;
	bool bPlatformerDead = false;
	bool bSeatRequested = false;
	bool bUnsafeGoalLogged = false;
	EItoCraneRole Role = EItoCraneRole::None;
	int Section = 0;
};

namespace UItoDinoLandState
{
	UItoDinoLandState Get()
	{
		return Cast<UItoDinoLandState>(Game::GetSingleton(UItoDinoLandState::StaticClass()));
	}
};

// Each platform gets a plan from the live level: its deck, which ends leave the platformer outside every death volume
// (spikes above and below included, with room for a jump) and which end has ground to continue on. A platform in service
// keeps its position without crane input until the platformer is proven safe away from it.
namespace ItoDinoLand
{
	const FString ClaimName = "Dino Land crane";
	const float ServeRange = 3600.f;
	const float HeadShare = 0.6f;
	const float EndTolerance = 5.f;
	const float BoardLateral = 450.f;
	const float BoardLow = 200.f;
	const float BoardHigh = 500.f;
	const float OffLateral = 350.f;
	const float LateralRoute = 100.f;
	const float BehindMargin = 400.f;
	const float SwitchMargin = 300.f;
	const float StubDistance = 600.f;
	const float PlaceStep = 150.f;
	const float PlaceFar = 900.f;
	const int PlaceSlots = 5;
	const int GrabPatience = 20;
	const int SafeFrames = 10;
	const int SettleFrames = 20;
	const float DeckProbeRise = 50.f;
	const float FootClearance = 12.f;
	const float SampleRadius = 30.f;
	const float SampleStep = 60.f;
	const float BodyHeight = 180.f;
	const float JumpHeadroom = 250.f;
	const float OnwardStep = 200.f;
	const int OnwardProbes = 3;
	const float OnwardRise = 250.f;
	const float OnwardDrop = 700.f;
	const int PathSamples = 32;

	EItoCraneRole RoleFor(bool bCompanionRides, bool bHumanRides, bool bCompanionLocked, bool bHumanLocked, bool bCraneFree)
	{
		if (bCompanionRides && !bHumanRides && bHumanLocked)
			return EItoCraneRole::Operates;
		if (bHumanRides && !bCompanionRides && bCompanionLocked)
			return EItoCraneRole::Crosses;
		if (!bCompanionRides && !bHumanRides && bHumanLocked && bCraneFree)
			return EItoCraneRole::Seat;
		if (!bCompanionRides && !bHumanRides && bCompanionLocked && !bHumanLocked)
			return EItoCraneRole::Stays;
		return EItoCraneRole::None;
	}

	bool IsAhead(float PlatformerX, float BoardX)
	{
		return BoardX <= PlatformerX + BehindMargin;
	}

	bool ServesPlatformer(bool bEnabled, bool bSkipped, bool bAhead, float Distance)
	{
		return bEnabled && !bSkipped && bAhead && Distance <= ServeRange;
	}

	bool IsLateral(float StartX, float EndX)
	{
		const float Run = StartX - EndX;
		return Run > LateralRoute || Run < -LateralRoute;
	}

	// The section runs toward decreasing X: a lateral platform carries the platformer to its end farther along.
	float RouteEndFraction(float StartX, float EndX)
	{
		return EndX < StartX ? 1.f : 0.f;
	}

	// Returns the end the platformer leaves the platform at, or -1 when no end is safe. The section climbs: a vertical platform
	// goes to its higher end unless only the lower end continues for a platformer who arrives from above.
	float PlanGoal(bool bLateral, float RouteEnd, float UpEnd, bool bSafe0, bool bSafe1, bool bOnward0, bool bOnward1, bool bNearer0)
	{
		if (bLateral)
		{
			const bool bRouteSafe = RouteEnd < 0.5f ? bSafe0 : bSafe1;
			if (bRouteSafe)
				return RouteEnd;
			const bool bOtherSafe = RouteEnd < 0.5f ? bSafe1 : bSafe0;
			if (bOtherSafe)
				return 1.f - RouteEnd;
			return -1.f;
		}
		const bool bUpIs0 = UpEnd < 0.5f;
		const bool bUpSafe = bUpIs0 ? bSafe0 : bSafe1;
		const bool bDownSafe = bUpIs0 ? bSafe1 : bSafe0;
		const bool bUpOnward = bUpIs0 ? bOnward0 : bOnward1;
		const bool bDownOnward = bUpIs0 ? bOnward1 : bOnward0;
		const bool bArrivesHigh = bUpIs0 == bNearer0;
		if (bUpSafe && bUpOnward)
			return UpEnd;
		if (bDownSafe && bDownOnward && bArrivesHigh)
			return 1.f - UpEnd;
		if (bUpSafe)
			return UpEnd;
		if (bDownSafe)
			return 1.f - UpEnd;
		return -1.f;
	}

	// Boarded at the other end only when the ride from there to the goal crosses nothing lethal; otherwise it is a bridge.
	float PlanBoard(float Goal, bool bSafe0, bool bSafe1, bool bPathSafe)
	{
		if (Goal < 0.f)
			return -1.f;
		const bool bOtherSafe = Goal < 0.5f ? bSafe1 : bSafe0;
		if (bOtherSafe && bPathSafe)
			return 1.f - Goal;
		return Goal;
	}

	float TargetFraction(float Board, float Goal, bool bCarrying)
	{
		return bCarrying ? Goal : Board;
	}

	bool AtFraction(float Distance, float Length, float Fraction)
	{
		const float Gap = Distance - Length * Fraction;
		const float Size = Gap < 0.f ? -Gap : Gap;
		return Size <= EndTolerance;
	}

	// Full stick toward an end: the original platform move stops at the spline's end, so the hold is exact there.
	float PressToward(float Fraction)
	{
		return Fraction >= 0.5f ? 1.f : -1.f;
	}

	float ThrottleAxis(float Error, float Dead, float Ramp)
	{
		const float Size = Error < 0.f ? -Error : Error;
		if (Size <= Dead)
			return 0.f;
		const float Scaled = Error / Ramp;
		if (Scaled > 1.f)
			return 1.f;
		if (Scaled < -1.f)
			return -1.f;
		return Scaled;
	}

	bool HeadNear(float Horizontal, float Vertical, float Reach, float VerticalReach)
	{
		const float Up = Vertical < 0.f ? -Vertical : Vertical;
		return Horizontal < Reach * HeadShare && Up < VerticalReach * HeadShare;
	}

	bool IsAboard(bool bGrounded, bool bOnPlatform, float Lateral, float Height)
	{
		if (!bGrounded)
			return false;
		if (bOnPlatform)
			return true;
		return Lateral <= BoardLateral && Height >= -BoardLow && Height <= BoardHigh;
	}

	bool IsClear(bool bGrounded, bool bOnPlatform, float Lateral)
	{
		return bGrounded && !bOnPlatform && Lateral > OffLateral;
	}

	bool HasPassed(float PlatformerX, float PlatformX)
	{
		return PlatformerX < PlatformX - OffLateral;
	}

	bool PinSafeNow(bool bAlive, bool bGrounded, bool bOnIt, bool bLethal, float Lateral)
	{
		return bAlive && bGrounded && !bOnIt && !bLethal && Lateral > OffLateral;
	}

	bool PinReleaseDue(int SafeTicks)
	{
		return SafeTicks >= SafeFrames;
	}

	EItoCraneStep NextCraneStep(EItoCraneStep Step, bool bServes, bool bHeld, bool bHeadNear, bool bAtBoard, bool bAboard, bool bAtGoal, bool bClear)
	{
		if (Step == EItoCraneStep::Idle)
			return bServes ? EItoCraneStep::Reach : EItoCraneStep::Idle;
		if (Step == EItoCraneStep::Reach)
		{
			if (!bServes)
				return EItoCraneStep::Release;
			if (bHeld)
				return EItoCraneStep::Board;
			return bHeadNear ? EItoCraneStep::Grab : EItoCraneStep::Reach;
		}
		if (Step == EItoCraneStep::Grab)
		{
			if (!bServes)
				return EItoCraneStep::Release;
			if (bHeld)
				return EItoCraneStep::Board;
			return bHeadNear ? EItoCraneStep::Grab : EItoCraneStep::Reach;
		}
		if (Step == EItoCraneStep::Board)
		{
			if (!bHeld)
				return EItoCraneStep::Reach;
			if (!bServes)
				return EItoCraneStep::Release;
			return bAtBoard && bAboard ? EItoCraneStep::Carry : EItoCraneStep::Board;
		}
		if (Step == EItoCraneStep::Carry)
		{
			if (!bHeld)
				return EItoCraneStep::Hold;
			if (bAtGoal)
				return EItoCraneStep::Unload;
			return !bAboard && bClear ? EItoCraneStep::Release : EItoCraneStep::Carry;
		}
		if (Step == EItoCraneStep::Unload)
		{
			if (!bHeld)
				return EItoCraneStep::Hold;
			return bClear ? EItoCraneStep::Release : EItoCraneStep::Unload;
		}
		return EItoCraneStep::Idle;
	}

	// After a control transfer, or when the grip is lost mid-carry, the platform keeps its place until the platformer is
	// settled aboard (or clear of it); an unsafe spot is left toward the goal at once.
	EItoCraneStep HoldStep(bool bHeld, bool bAboard, bool bSettled, bool bSafeHere, bool bAtGoal, bool bAtBoard, bool bClear)
	{
		if (!bHeld)
			return EItoCraneStep::Reach;
		if (bAboard)
		{
			if (bAtGoal && bSafeHere)
				return EItoCraneStep::Unload;
			if (bSettled || !bSafeHere)
				return EItoCraneStep::Carry;
			return EItoCraneStep::Hold;
		}
		if (bAtBoard)
			return EItoCraneStep::Board;
		if (bSettled && bClear)
			return EItoCraneStep::Board;
		return EItoCraneStep::Hold;
	}

	EItoCraneStep TransferStep(EItoCraneRole Role, bool bHasTarget, bool bCraneHoldsTarget, bool bCraneHoldsOther)
	{
		if (Role == EItoCraneRole::Operates)
		{
			if (bCraneHoldsTarget || bCraneHoldsOther)
				return EItoCraneStep::Hold;
			return bHasTarget ? EItoCraneStep::Reach : EItoCraneStep::Idle;
		}
		if (Role == EItoCraneRole::Crosses)
			return bHasTarget || bCraneHoldsOther ? EItoCraneStep::Hold : EItoCraneStep::Idle;
		return EItoCraneStep::Idle;
	}

	bool NeedsPlacement(bool bGrounded, bool bAboard, float Lateral)
	{
		return !bAboard && (bGrounded || Lateral > PlaceFar);
	}

	bool Prefers(float Other, float Current)
	{
		return Other + SwitchMargin < Current;
	}

	FString CraneStepName(EItoCraneStep Step)
	{
		if (Step == EItoCraneStep::Reach)
			return "reaching the platform";
		if (Step == EItoCraneStep::Grab)
			return "grabbing the platform";
		if (Step == EItoCraneStep::Board)
			return "ready at the boarding end";
		if (Step == EItoCraneStep::Carry)
			return "carrying the platformer";
		if (Step == EItoCraneStep::Unload)
			return "holding at the leaving end";
		if (Step == EItoCraneStep::Hold)
			return "holding in position";
		return "idle";
	}

	FString RoleName(EItoCraneRole Role)
	{
		if (Role == EItoCraneRole::Operates)
			return "operates";
		if (Role == EItoCraneRole::Crosses)
			return "crosses";
		if (Role == EItoCraneRole::Seat)
			return "seat";
		if (Role == EItoCraneRole::Stays)
			return "stays";
		return "none";
	}

	float LateralOf(FVector A, FVector B)
	{
		return FMath::Abs(A.X - B.X);
	}

	bool IsLocked(AHazePlayerCharacter Player)
	{
		USplineLockComponent Lock = USplineLockComponent::Get(Player);
		return Lock != nullptr && Lock.IsActiveltyConstraining();
	}

	ADinoCrane CraneOf(AHazePlayerCharacter Player)
	{
		UDinoCraneRidingComponent Ride = UDinoCraneRidingComponent::Get(Player);
		if (Ride == nullptr)
			return nullptr;
		return Ride.DinoCrane;
	}

	ADinoCranePlatformInteraction HeldBy(ADinoCrane Crane)
	{
		if (Crane == nullptr)
			return nullptr;
		return Cast<ADinoCranePlatformInteraction>(Crane.GrabbedPlatform);
	}

	bool IsGrounded(AHazePlayerCharacter Player)
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		return Movement != nullptr && Movement.IsGrounded();
	}

	bool IsOnPlatform(AHazePlayerCharacter Player, ADinoCranePlatformInteraction Platform)
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		if (Movement == nullptr || !Movement.IsGrounded() || Movement.DownHit.Component == nullptr)
			return false;
		return Movement.DownHit.Component.IsAttachedTo(Platform);
	}

	ADinoCrane FreeCrane()
	{
		TArray<AActor> Found;
		Gameplay::GetAllActorsOfClass(ADinoCrane::StaticClass(), Found);
		for (AActor Actor : Found)
		{
			ADinoCrane Crane = Cast<ADinoCrane>(Actor);
			if (Crane != nullptr && Crane.RidingPlayer == nullptr)
				return Crane;
		}
		return nullptr;
	}

	float DistanceAlong(ADinoCranePlatformInteraction Platform)
	{
		FVector Closest;
		float Distance = 0.f;
		Platform.Spline.FindDistanceAlongSplineAtWorldLocation(Platform.ActorLocation, Closest, Distance);
		return Distance;
	}

	FVector EndOf(ADinoCranePlatformInteraction Platform, float Fraction)
	{
		return Platform.Spline.GetLocationAtDistanceAlongSpline(Platform.Spline.SplineLength * Fraction, ESplineCoordinateSpace::World);
	}

	void RefreshPlatforms(UItoDinoLandState State)
	{
		const float Now = ItoAuthority::Now();
		if (Now - State.Refreshed < 2.f)
			return;
		State.Refreshed = Now;
		State.Platforms.Empty();
		State.DeathVolumes.Empty();
		TArray<AActor> Volumes;
		Gameplay::GetAllActorsOfClass(ADeathVolume::StaticClass(), Volumes);
		for (AActor Actor : Volumes)
		{
			ADeathVolume Volume = Cast<ADeathVolume>(Actor);
			if (Volume != nullptr)
				State.DeathVolumes.Add(Volume);
		}
		TArray<AActor> Found;
		Gameplay::GetAllActorsOfClass(ADinoCranePlatformInteraction::StaticClass(), Found);
		for (AActor Actor : Found)
		{
			ADinoCranePlatformInteraction Platform = Cast<ADinoCranePlatformInteraction>(Actor);
			if (Platform != nullptr)
				State.Platforms.Add(Platform);
		}
	}

	bool KillsPlayer(ADeathVolume Volume, AHazePlayerCharacter Player)
	{
		if (!Volume.bEnabled)
			return false;
		return Player.IsCody() ? Volume.bKillsCody : Volume.bKillsMay;
	}

	bool InsideBounds(AActor Actor, FVector Point, float Margin)
	{
		FVector Origin;
		FVector Extent;
		Actor.GetActorBounds(false, Origin, Extent);
		const FVector Gap = Point - Origin;
		return FMath::Abs(Gap.X) <= Extent.X + Margin && FMath::Abs(Gap.Y) <= Extent.Y + Margin && FMath::Abs(Gap.Z) <= Extent.Z + Margin;
	}

	// The overlap sees each volume's real shape; the bounds also catch a volume whose collision the overlap query does not report.
	bool LethalSample(AHazePlayerCharacter Player, FVector Sample, const TArray<EObjectTypeQuery>& Types, const TArray<AActor>& Ignore, FString& OutVolume)
	{
		TArray<AActor> Found;
		System::SphereOverlapActors(Sample, SampleRadius, Types, ADeathVolume::StaticClass(), Ignore, Found);
		for (AActor Actor : Found)
		{
			ADeathVolume Volume = Cast<ADeathVolume>(Actor);
			if (Volume != nullptr && KillsPlayer(Volume, Player))
			{
				OutVolume = ItoLog::Describe(Volume);
				return true;
			}
		}
		UItoDinoLandState State = UItoDinoLandState::Get();
		if (State == nullptr)
			return false;
		for (ADeathVolume Volume : State.DeathVolumes)
		{
			if (System::IsValid(Volume) && KillsPlayer(Volume, Player) && InsideBounds(Volume, Sample, SampleRadius))
			{
				OutVolume = ItoLog::Describe(Volume) + " (bounds)";
				return true;
			}
		}
		return false;
	}

	// The column a character standing at Feet occupies, up to Reach above the feet, against every enabled death volume.
	bool LethalAt(AHazePlayerCharacter Player, FVector Feet, float Reach, FString& OutVolume)
	{
		TArray<EObjectTypeQuery> Types;
		Types.Add(EObjectTypeQuery::WorldStatic);
		Types.Add(EObjectTypeQuery::WorldDynamic);
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Player.OtherPlayer);
		for (float Rise = FootClearance + SampleRadius; Rise <= Reach; Rise += SampleStep)
		{
			if (LethalSample(Player, Feet + FVector(0.f, 0.f, Rise), Types, Ignore, OutVolume))
				return true;
		}
		return false;
	}

	// Every spot a rider's body passes while the platform travels between the two ends.
	bool PathLethal(AHazePlayerCharacter Player, FVector From, FVector To, FString& OutVolume)
	{
		FVector Low = From;
		FVector High = To;
		if (To.Z < From.Z)
		{
			Low = To;
			High = From;
		}
		const int Steps = FMath::Clamp(int(FMath::Abs(High.X - Low.X) / SampleStep) + 1, 1, PathSamples);
		for (int Step = 0; Step <= Steps; ++Step)
		{
			const FVector Feet = Low + (High - Low) * (float(Step) / float(Steps));
			if (LethalAt(Player, Feet, BodyHeight + High.Z - Feet.Z, OutVolume))
				return true;
		}
		return false;
	}

	void IgnoreAllPlatforms(UItoDinoLandState State, ADinoCranePlatformInteraction Keep, TArray<AActor>& Ignore)
	{
		for (ADinoCranePlatformInteraction Platform : State.Platforms)
		{
			if (!System::IsValid(Platform) || Platform == Keep)
				continue;
			Ignore.Add(Platform);
			TArray<AActor> Attached;
			Platform.GetAttachedActors(Attached);
			for (AActor Child : Attached)
				Ignore.Add(Child);
		}
	}

	// The walking surface is what is attached to the platform; its bounds give the deck's extent along the route.
	void DeckBounds(ADinoCranePlatformInteraction Platform, FVector& OutMin, FVector& OutMax)
	{
		TArray<AActor> Attached;
		Platform.GetAttachedActors(Attached);
		bool bAny = false;
		for (AActor Child : Attached)
		{
			FVector Origin;
			FVector Extent;
			Child.GetActorBounds(true, Origin, Extent);
			if (Extent.SizeSquared() < 1.f)
				continue;
			if (!bAny)
			{
				OutMin = Origin - Extent;
				OutMax = Origin + Extent;
				bAny = true;
				continue;
			}
			OutMin = FVector(FMath::Min(OutMin.X, Origin.X - Extent.X), FMath::Min(OutMin.Y, Origin.Y - Extent.Y), FMath::Min(OutMin.Z, Origin.Z - Extent.Z));
			OutMax = FVector(FMath::Max(OutMax.X, Origin.X + Extent.X), FMath::Max(OutMax.Y, Origin.Y + Extent.Y), FMath::Max(OutMax.Z, Origin.Z + Extent.Z));
		}
		if (bAny)
			return;
		FVector Origin;
		FVector Extent;
		Platform.GetActorBounds(true, Origin, Extent);
		OutMin = Origin - Extent;
		OutMax = Origin + Extent;
	}

	// The trace starts just above this platform's own deck, so another platform passing above it never hides it.
	bool FindDeck(UItoDinoLandState State, ADinoCranePlatformInteraction Platform, AHazePlayerCharacter Platformer, float AtX, FVector& OutDeck)
	{
		FVector Low;
		FVector High;
		DeckBounds(Platform, Low, High);
		TArray<AActor> Ignore;
		Ignore.Add(Platformer);
		Ignore.Add(Platformer.OtherPlayer);
		IgnoreAllPlatforms(State, Platform, Ignore);
		const float Center = FMath::Clamp(AtX, Low.X, High.X);
		for (int Slot = 0; Slot < PlaceSlots; ++Slot)
		{
			const float X = FMath::Clamp(Center + (Slot - PlaceSlots / 2) * PlaceStep, Low.X, High.X);
			const FVector Top = FVector(X, Platformer.ActorLocation.Y, High.Z + DeckProbeRise);
			const FVector Bottom = FVector(X, Platformer.ActorLocation.Y, Low.Z - DeckProbeRise);
			FHitResult Deck;
			System::LineTraceSingle(Top, Bottom, ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Deck, true);
			if (Deck.bBlockingHit && Deck.Component != nullptr && Deck.Component.IsAttachedTo(Platform))
			{
				OutDeck = Deck.ImpactPoint;
				return true;
			}
		}
		return false;
	}

	// Ground the platformer can continue on beyond the deck's leading edge, not part of any crane platform and not lethal.
	bool OnwardAt(UItoDinoLandState State, ADinoCranePlatformInteraction Platform, AHazePlayerCharacter Platformer, FVector Feet, float LeadX, FVector& OutGround)
	{
		TArray<AActor> Ignore;
		Ignore.Add(Platformer);
		Ignore.Add(Platformer.OtherPlayer);
		IgnoreAllPlatforms(State, nullptr, Ignore);
		for (int Probe = 1; Probe <= OnwardProbes; ++Probe)
		{
			const float X = LeadX - Probe * OnwardStep;
			const FVector Top = FVector(X, Feet.Y, Feet.Z + OnwardRise);
			const FVector Bottom = FVector(X, Feet.Y, Feet.Z - OnwardDrop);
			FHitResult Ground;
			System::LineTraceSingle(Top, Bottom, ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Ground, true);
			if (!Ground.bBlockingHit || Ground.bStartPenetrating)
				continue;
			FString Volume;
			if (LethalAt(Platformer, Ground.ImpactPoint, BodyHeight, Volume))
				continue;
			OutGround = Ground.ImpactPoint;
			return true;
		}
		return false;
	}

	FString Verdict(bool bSafe, FString Volume)
	{
		return bSafe ? "safe" : "lethal (" + Volume + ")";
	}

	bool PlanPlatform(UItoDinoLandState State, ADinoCranePlatformInteraction Platform, AHazePlayerCharacter Platformer)
	{
		RefreshPlatforms(State);
		FVector Low;
		FVector High;
		DeckBounds(Platform, Low, High);
		FVector Deck;
		if (!FindDeck(State, Platform, Platformer, (Low.X + High.X) * 0.5f, Deck))
		{
			ItoLog::Limited("dinoland-plan:" + ItoLog::Describe(Platform), 5.f, "DinoLand", "deck of " + ItoLog::Describe(Platform) + " rejected: no surface attached to it between "
				+ ItoLog::Location(FVector(Low.X, Platformer.ActorLocation.Y, High.Z)) + " and " + ItoLog::Location(FVector(High.X, Platformer.ActorLocation.Y, Low.Z)));
			return false;
		}
		const FVector Rest = Platform.ActorLocation;
		const FVector First = EndOf(Platform, 0.f);
		const FVector Last = EndOf(Platform, 1.f);
		const FVector Feet0 = FVector(Deck.X + First.X - Rest.X, Platformer.ActorLocation.Y, Deck.Z + First.Z - Rest.Z);
		const FVector Feet1 = FVector(Deck.X + Last.X - Rest.X, Platformer.ActorLocation.Y, Deck.Z + Last.Z - Rest.Z);
		FString Volume0;
		FString Volume1;
		const bool bSafe0 = !LethalAt(Platformer, Feet0, BodyHeight + JumpHeadroom, Volume0);
		const bool bSafe1 = !LethalAt(Platformer, Feet1, BodyHeight + JumpHeadroom, Volume1);
		FVector Ground0;
		FVector Ground1;
		const bool bOnward0 = OnwardAt(State, Platform, Platformer, Feet0, Low.X + First.X - Rest.X, Ground0);
		const bool bOnward1 = OnwardAt(State, Platform, Platformer, Feet1, Low.X + Last.X - Rest.X, Ground1);
		const bool bLateral = IsLateral(First.X, Last.X);
		const bool bNearer0 = Platformer.ActorLocation.Distance(Feet0) <= Platformer.ActorLocation.Distance(Feet1);
		const float UpEnd = Last.Z >= First.Z ? 1.f : 0.f;
		const float Goal = PlanGoal(bLateral, RouteEndFraction(First.X, Last.X), UpEnd, bSafe0, bSafe1, bOnward0, bOnward1, bNearer0);
		FString PathVolume;
		const bool bPathSafe = !PathLethal(Platformer, Feet0, Feet1, PathVolume);
		const float Board = PlanBoard(Goal, bSafe0, bSafe1, bPathSafe);
		const FString Text = "plan of " + ItoLog::Describe(Platform) + ": deck found at " + ItoLog::Location(Deck) + "; end 0 " + ItoLog::Location(Feet0) + " "
			+ Verdict(bSafe0, Volume0) + (bOnward0 ? ", ground onward at " + ItoLog::Location(Ground0) : ", no ground onward") + "; end 1 " + ItoLog::Location(Feet1)
			+ " " + Verdict(bSafe1, Volume1) + (bOnward1 ? ", ground onward at " + ItoLog::Location(Ground1) : ", no ground onward") + "; ride between the ends "
			+ Verdict(bPathSafe, PathVolume);
		if (Goal < 0.f)
		{
			ItoLog::Limited("dinoland-plan:" + ItoLog::Describe(Platform), 5.f, "DinoLand", Text + "; no safe end: not served");
			return false;
		}
		ItoLog::Info("DinoLand", Text + "; boarded at end " + int(Board) + ", left at end " + int(Goal));
		State.BoardFraction = Board;
		State.GoalFraction = Goal;
		State.bUnsafeGoalLogged = false;
		return true;
	}

	bool SafeHere(ADinoCranePlatformInteraction Platform, AHazePlayerCharacter Platformer, bool bAboard)
	{
		if (!bAboard)
			return true;
		FString Volume;
		return !LethalAt(Platformer, Platformer.ActorLocation, BodyHeight + JumpHeadroom, Volume);
	}

	float NearestEnd(ADinoCranePlatformInteraction Platform, AHazePlayerCharacter Platformer)
	{
		return Platformer.ActorLocation.Distance(EndOf(Platform, 0.f)) <= Platformer.ActorLocation.Distance(EndOf(Platform, 1.f)) ? 0.f : 1.f;
	}

	float BoardDistance(ADinoCranePlatformInteraction Platform, AHazePlayerCharacter Platformer)
	{
		return Platformer.ActorLocation.Distance(EndOf(Platform, NearestEnd(Platform, Platformer)));
	}

	ADinoCranePlatformInteraction PickPlatform(UItoDinoLandState State, AHazePlayerCharacter Platformer, EHazePlayerCondition Condition, ADinoCranePlatformInteraction Skip = nullptr)
	{
		ADinoCranePlatformInteraction Best = nullptr;
		float BestDistance = ServeRange + 1.f;
		for (ADinoCranePlatformInteraction Platform : State.Platforms)
		{
			if (!System::IsValid(Platform) || Platform == Skip)
				continue;
			const float Near = BoardDistance(Platform, Platformer);
			const bool bEnabled = !Platform.Interaction.IsDisabledForAnyReason(Condition);
			const bool bAhead = IsAhead(Platformer.ActorLocation.X, EndOf(Platform, NearestEnd(Platform, Platformer)).X);
			if (ServesPlatformer(bEnabled, State.Done.Contains(Platform), bAhead, Near) && Near < BestDistance)
			{
				Best = Platform;
				BestDistance = Near;
			}
		}
		return Best;
	}

	void NoteHeading(UItoDinoLandState State, ADinoCranePlatformInteraction Platform)
	{
		FVector Run = EndOf(Platform, State.GoalFraction) - EndOf(Platform, State.BoardFraction);
		Run.Z = 0.f;
		if (Run.Size() > LateralRoute)
			State.Heading = Run.GetSafeNormal();
		else
			State.Heading = FVector(-1.f, 0.f, 0.f);
	}

	EHazePlayerCondition PlayerConditionOf(AHazePlayerCharacter Player)
	{
		return Player.IsCody() ? EHazePlayerCondition::Cody : EHazePlayerCondition::May;
	}

	FString RoleText(EItoCraneRole Role)
	{
		if (Role == EItoCraneRole::Operates)
			return "works the crane for the human on foot";
		if (Role == EItoCraneRole::Crosses)
			return "crosses the platforms while the human works the crane";
		if (Role == EItoCraneRole::Stays)
			return "keeps its place on the platform route until the crane has a rider";
		return "takes the empty crane";
	}

	FItoClaim MakeCraneClaim(UItoDinoLandState State, EItoCraneRole Role)
	{
		FItoClaim Claim;
		Claim.Owner = ClaimName;
		Claim.Sequence = "Dino Land platforming";
		Claim.Mode = EItoCompanionMode::IndependentRoute;
		Claim.Phase = "side-scrolling platforms";
		Claim.Step = CraneStepName(State.Step);
		if (Role == EItoCraneRole::Operates)
		{
			Claim.HumanRole = "crosses the platforms on foot";
			Claim.CompanionRole = "stays on the long-neck dino and works the crane platforms";
			Claim.Objective = "each platform is brought to the human, held steady while the human crosses and held until the human stands clear";
		}
		else if (Role == EItoCraneRole::Crosses)
		{
			Claim.HumanRole = "works the crane";
			Claim.CompanionRole = "boards and rides the platforms; the platforms follow it unless the human grabs one";
			Claim.Objective = "the companion crosses the platform section without waiting for the human to move every platform";
		}
		else if (Role == EItoCraneRole::Stays)
		{
			Claim.HumanRole = "walks to the long-neck dino";
			Claim.CompanionRole = "keeps its place on the platform route";
			Claim.Objective = "no follow or regroup pulls the companion off its route before the platforms are worked";
		}
		else
		{
			Claim.HumanRole = "crosses the platforms on foot";
			Claim.CompanionRole = "takes the empty long-neck dino";
			Claim.Objective = "the crane has a rider again before the platforms are needed";
		}
		Claim.Completion = "the crane is released by the level's ending sequence";
		Claim.bFollowAllowed = false;
		Claim.bRegroupAllowed = false;
		Claim.RecoveryContext = "the last stable ground the companion stood on in the platform section";
		Claim.bHasSafeSpot = State.bHasSafeSpot;
		Claim.SafeSpot = State.SafeSpot;
		Claim.SafeRotation = State.SafeRotation;
		return Claim;
	}

	void ZeroInput(AHazePlayerCharacter Operator)
	{
		Operator.SetCapabilityAttributeVector(AttributeVectorNames::MovementDirection, FVector::ZeroVector);
		Operator.SetCapabilityAttributeValue(AttributeNames::PrimaryLevelAbilityAxis, 0.f);
		Operator.SetCapabilityAttributeValue(AttributeNames::SecondaryLevelAbilityAxis, 0.f);
	}

	// The input the original capabilities read for the crane and the grabbed platform, as the rider's stick would write it.
	void FeedInput(AHazePlayerCharacter Operator, FVector Steer, float Lift)
	{
		Operator.SetCapabilityAttributeVector(AttributeVectorNames::MovementDirection, Steer);
		Operator.SetCapabilityAttributeValue(AttributeNames::PrimaryLevelAbilityAxis, Lift > 0.f ? Lift : 0.f);
		Operator.SetCapabilityAttributeValue(AttributeNames::SecondaryLevelAbilityAxis, Lift < 0.f ? -Lift : 0.f);
	}

	void ReachFeed(AHazePlayerCharacter Operator, ADinoCrane Crane, ADinoCranePlatformInteraction Platform)
	{
		const FVector Head = Crane.GetWorldPositionOfHead();
		FVector To = Platform.ActorLocation - Head;
		To.Z = 0.f;
		const float Stride = ThrottleAxis(To.Size(), Platform.HeadInteractionDistance * HeadShare * 0.5f, 600.f);
		const float Lift = ThrottleAxis(Platform.ActorLocation.Z - Head.Z, 60.f, 300.f);
		FeedInput(Operator, To.GetSafeNormal() * Stride, Lift);
	}

	void PushFeed(AHazePlayerCharacter Operator, ADinoCranePlatformInteraction Platform, float Fraction)
	{
		const float Along = DistanceAlong(Platform);
		const float Throttle = PressToward(Fraction);
		const FVector Direction = Platform.Spline.GetDirectionAtDistanceAlongSpline(Along, ESplineCoordinateSpace::World);
		FVector Steer = FVector(Direction.X, Direction.Y, 0.f) * Throttle;
		float Lift = 0.f;
		if (Direction.Z >= 0.25f)
			Lift = Throttle;
		else if (Direction.Z <= -0.25f)
			Lift = -Throttle;
		FeedInput(Operator, Steer, Lift);
	}

	void SlideAlong(ADinoCranePlatformInteraction Platform, float Fraction, float DeltaTime)
	{
		const float Along = DistanceAlong(Platform);
		const float Want = Platform.Spline.SplineLength * Fraction;
		const float Travel = Platform.PlatformMoveSpeed * DeltaTime;
		float Next = Want;
		if (Want > Along + Travel)
			Next = Along + Travel;
		else if (Want < Along - Travel)
			Next = Along - Travel;
		Platform.ActorLocation = Platform.Spline.GetLocationAtDistanceAlongSpline(Next, ESplineCoordinateSpace::World);
	}

	// Without gravity an ungrabbed platform keeps its place: the retention does not depend on any crane input.
	void Pin(UItoDinoLandState State, ADinoCranePlatformInteraction Platform, FString Why)
	{
		if (!System::IsValid(Platform) || State.Pinned.Contains(Platform))
			return;
		State.Pinned.Add(Platform);
		State.PinnedGravity.Add(Platform.PlatformGravity);
		State.PinnedSafe.Add(0);
		Platform.PlatformGravity = 0.f;
		ItoLog::Info("DinoLand", "platform " + ItoLog::Describe(Platform) + " kept in position at " + ItoLog::Location(Platform.ActorLocation) + " (" + Why + ")");
	}

	void Unpin(UItoDinoLandState State, int Index, FString Why)
	{
		ADinoCranePlatformInteraction Platform = State.Pinned[Index];
		if (System::IsValid(Platform))
		{
			Platform.PlatformGravity = State.PinnedGravity[Index];
			ItoLog::Info("DinoLand", "platform " + ItoLog::Describe(Platform) + " back to its own gravity (" + Why + ")");
		}
		State.Pinned.RemoveAt(Index);
		State.PinnedGravity.RemoveAt(Index);
		State.PinnedSafe.RemoveAt(Index);
	}

	void ReleaseAllPins(UItoDinoLandState State, FString Why)
	{
		for (int Index = State.Pinned.Num() - 1; Index >= 0; --Index)
			Unpin(State, Index, Why);
	}

	// A platform out of service is let go only after the platformer has stood safely away from it for a few frames.
	void ReleaseSafePins(UItoDinoLandState State, AHazePlayerCharacter Platformer)
	{
		for (int Index = State.Pinned.Num() - 1; Index >= 0; --Index)
		{
			ADinoCranePlatformInteraction Platform = State.Pinned[Index];
			if (!System::IsValid(Platform))
			{
				Unpin(State, Index, "the platform no longer exists");
				continue;
			}
			if (Platform == State.Target && State.Step != EItoCraneStep::Idle)
			{
				State.PinnedSafe[Index] = 0;
				continue;
			}
			FString Volume;
			const bool bLethal = LethalAt(Platformer, Platformer.ActorLocation, BodyHeight, Volume);
			const float Lateral = LateralOf(Platformer.ActorLocation, Platform.ActorLocation);
			const bool bSafe = PinSafeNow(!IsPlayerDead(Platformer), IsGrounded(Platformer), IsOnPlatform(Platformer, Platform), bLethal, Lateral);
			State.PinnedSafe[Index] = bSafe ? State.PinnedSafe[Index] + 1 : 0;
			if (PinReleaseDue(State.PinnedSafe[Index]))
				Unpin(State, Index, "the platformer " + ItoLog::PlayerName(Platformer) + " stands safely away from it at " + ItoLog::Location(Platformer.ActorLocation));
		}
	}

	void StartDriving(UItoDinoLandState State, ADinoCranePlatformInteraction Platform)
	{
		Pin(State, Platform, "moved along its spline for the crossing companion");
		State.bDriving = true;
	}

	// The platform leaves the mod's crane grip and the step state is cleared; its position stays retained by its pin.
	void DropPlatform(UItoDinoLandState State, ADinoCrane Crane, FString Why)
	{
		if (State.bModHolds && System::IsValid(State.Target) && HeldBy(Crane) == State.Target)
		{
			Pin(State, State.Target, "released by the crane");
			State.Target.ReleasePlatform();
		}
		if (State.Step != EItoCraneStep::Idle)
			ItoLog::Info("DinoLand", "section " + State.Section + ": platform " + ItoLog::Describe(State.Target) + " no longer served (" + Why + ")");
		State.bDriving = false;
		State.bModHolds = false;
		State.Step = EItoCraneStep::Idle;
		State.Target = nullptr;
		State.GrabTicks = 0;
		State.SettleTicks = 0;
	}

	void ResetSection(UItoDinoLandState State, AHazePlayerCharacter Companion, FString Why)
	{
		ADinoCrane Crane = CraneOf(Companion);
		if (Crane == nullptr)
			Crane = CraneOf(Companion.OtherPlayer);
		DropPlatform(State, Crane, Why);
		ReleaseAllPins(State, Why);
		State.Done.Empty();
		State.bHasSafeSpot = false;
		State.bSeatRequested = false;
		if (State.Role != EItoCraneRole::None)
		{
			ItoLog::Info("DinoLand", "section " + State.Section + " ended (" + Why + ")");
			State.Role = EItoCraneRole::None;
			ItoCompanionMove::Release(ClaimName, Why);
			ItoAuthority::Release(ClaimName, Why);
			ZeroInput(Companion);
		}
	}

	FString Snapshot(UItoDinoLandState State)
	{
		if (!System::IsValid(State.Target))
			return "no platform, " + State.Done.Num() + " crossed, " + State.Pinned.Num() + " kept in position";
		return "platform " + ItoLog::Describe(State.Target) + " " + CraneStepName(State.Step) + " at " + ItoLog::Location(State.Target.ActorLocation) + ", "
			+ State.Done.Num() + " crossed, " + State.Pinned.Num() + " kept in position";
	}

	// A character switch swaps who is controlled, never who stands where: the crane rider keeps the same platform, the
	// platformer keeps the same footing, and only the source of the crane input changes.
	void TransferControl(UItoDinoLandState State, AHazePlayerCharacter Companion, EItoCraneRole From, EItoCraneRole To)
	{
		AHazePlayerCharacter Human = Companion.OtherPlayer;
		ADinoCrane Crane = CraneOf(Companion);
		if (Crane == nullptr)
			Crane = CraneOf(Human);
		const FString Before = Snapshot(State);
		ZeroInput(Companion);
		ZeroInput(Human);
		ADinoCranePlatformInteraction Held = HeldBy(Crane);
		const bool bHasTarget = System::IsValid(State.Target);
		const bool bHoldsTarget = bHasTarget && Held == State.Target;
		const bool bHoldsOther = Held != nullptr && !bHoldsTarget;
		if (bHasTarget)
			Pin(State, State.Target, "control transfer");
		if (bHoldsOther && (To == EItoCraneRole::Operates || !bHasTarget))
		{
			State.Target = Held;
			Pin(State, Held, "control transfer: the platform the crane holds");
			AHazePlayerCharacter Platformer = To == EItoCraneRole::Operates ? Human : Companion;
			if (!PlanPlatform(State, Held, Platformer))
			{
				State.BoardFraction = NearestEnd(Held, Platformer);
				State.GoalFraction = State.BoardFraction;
			}
		}
		State.Step = TransferStep(To, System::IsValid(State.Target), bHoldsTarget, bHoldsOther);
		State.bModHolds = To == EItoCraneRole::Operates && Held != nullptr && Held == State.Target;
		State.bDriving = false;
		State.GrabTicks = 0;
		State.SettleTicks = 0;
		ItoLog::Info("DinoLand", "section " + State.Section + ": control transferred, companion " + ItoLog::PlayerName(Companion) + " " + RoleName(From) + " -> "
			+ RoleName(To) + "; before: " + Before + "; after: " + Snapshot(State) + "; crane holds " + ItoLog::Describe(Held) + "; nothing dropped");
	}

	void SeatOnCrane(UItoDinoLandState State, AHazePlayerCharacter Companion)
	{
		if (State.bSeatRequested)
			return;
		ADinoCrane Crane = FreeCrane();
		if (Crane == nullptr)
			return;
		State.bSeatRequested = true;
		ItoLog::Info("DinoLand", "the crane is empty while the human crosses the platforms: companion " + ItoLog::PlayerName(Companion) + " takes it");
		Crane.OnRideInteractionActivated(Crane.RideInteraction, Companion);
		ItoCoop::EnterSeat(Companion, Crane, "long-neck dino rider", true);
	}

	void KeepPlace(UItoDinoLandState State, AHazePlayerCharacter Companion)
	{
		ItoCompanionMove::Release(ClaimName, "keeps its place on the platform route");
		if (!IsGrounded(Companion))
			return;
		State.bHasSafeSpot = true;
		State.SafeSpot = Companion.ActorLocation;
		State.SafeRotation = Companion.ActorRotation;
	}

	void EnterStep(UItoDinoLandState State, AHazePlayerCharacter Companion, AHazePlayerCharacter Platformer, EItoCraneRole Role, EItoCraneStep Next)
	{
		State.Step = Next;
		ItoLog::Info("DinoLand", "section " + State.Section + " platform " + ItoLog::Describe(State.Target) + ": " + CraneStepName(Next) + " (platformer "
			+ ItoLog::PlayerName(Platformer) + " at " + ItoLog::Location(Platformer.ActorLocation) + ", platform at " + ItoLog::Location(State.Target.ActorLocation) + ")");
		if (Next == EItoCraneStep::Hold)
			State.SettleTicks = 0;
		if (Role == EItoCraneRole::Crosses && (Next == EItoCraneStep::Board || Next == EItoCraneStep::Carry))
			StartDriving(State, State.Target);
		if (Next != EItoCraneStep::Grab)
			return;
		State.GrabTicks = 0;
		if (Role == EItoCraneRole::Operates)
		{
			State.Target.Interaction.StartActivating(Companion);
			State.bModHolds = true;
		}
		else
			StartDriving(State, State.Target);
	}

	void FinishPlatform(UItoDinoLandState State, ADinoCrane Crane, AHazePlayerCharacter Platformer, bool bCompleted, FString Why)
	{
		ADinoCranePlatformInteraction Finished = State.Target;
		if (bCompleted && System::IsValid(Finished))
		{
			State.Done.AddUnique(Finished);
			ItoAuthority::Confirm("Dino Land platform " + ItoLog::Describe(Finished) + " crossed");
		}
		DropPlatform(State, Crane, Why);
	}

	void WalkPlatformer(UItoDinoLandState State)
	{
		if (State.Step != EItoCraneStep::Unload || State.Heading.SizeSquared() < 0.5f)
		{
			ItoCompanionMove::Release(ClaimName, "riding");
			return;
		}
		const FVector Last = EndOf(State.Target, State.GoalFraction);
		ItoCompanionMove::MoveToward(ClaimName, "step off the last crane platform", Last + State.Heading * StubDistance, false, 100.f);
	}

	bool PlaceOnPlatform(UItoDinoLandState State, AHazePlayerCharacter Companion, ADinoCranePlatformInteraction Platform)
	{
		FVector Deck;
		if (!FindDeck(State, Platform, Companion, Platform.ActorLocation.X, Deck))
		{
			ItoLog::Limited("dinoland-deck:" + ItoLog::Describe(Platform), 5.f, "DinoLand", "deck of " + ItoLog::Describe(Platform) + " rejected for boarding: nothing attached to it under "
				+ ItoLog::Location(Platform.ActorLocation));
			return false;
		}
		const FVector Spot = Deck + FVector(0.f, 0.f, 10.f);
		FString Volume;
		if (LethalAt(Companion, Spot, BodyHeight + JumpHeadroom, Volume))
		{
			ItoLog::Limited("dinoland-lethal:" + ItoLog::Describe(Platform), 5.f, "DinoLand", "boarding point of " + ItoLog::Describe(Platform) + " at " + ItoLog::Location(Spot)
				+ " rejected: inside or under " + Volume);
			return false;
		}
		FString Refusal;
		if (!ItoAuthority::AllowsCompanionAt(ClaimName, Spot, Refusal))
		{
			ItoLog::Warning("DinoLand", "placing the companion on " + ItoLog::Describe(Platform) + " refused: " + Refusal);
			return false;
		}
		const FVector From = Companion.ActorLocation;
		Companion.TeleportActor(Spot, Companion.ActorRotation);
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Companion);
		if (Movement != nullptr)
			Movement.StopMovement();
		Companion.CleanupCurrentMovementTrail();
		ItoLog::MarkTeleport(Companion);
		ItoLog::Info("DinoLand", "companion " + ItoLog::PlayerName(Companion) + " placed on the deck of " + ItoLog::Describe(Platform) + " at its boarding end, from "
			+ ItoLog::Location(From) + " to " + ItoLog::Location(Spot));
		return true;
	}

	bool HopToNext(UItoDinoLandState State, AHazePlayerCharacter Platformer)
	{
		ADinoCranePlatformInteraction Finished = State.Target;
		ADinoCranePlatformInteraction Next = PickPlatform(State, Platformer, PlayerConditionOf(Platformer.OtherPlayer), Finished);
		if (Next == nullptr)
			return false;
		if (!PlanPlatform(State, Next, Platformer))
			return false;
		State.Done.AddUnique(Finished);
		ItoAuthority::Confirm("Dino Land platform " + ItoLog::Describe(Finished) + " crossed");
		State.bDriving = false;
		State.Target = Next;
		NoteHeading(State, Next);
		EnterStep(State, Platformer, Platformer, EItoCraneRole::Crosses, EItoCraneStep::Reach);
		return true;
	}

	bool PlaysSection(AHazePlayerCharacter Companion)
	{
		if (!ItoSolo::IsCompanion(Companion) || Game::IsInLoadingScreen())
			return false;
		return ItoSolo::IsSessionActive();
	}

	void ChangeRole(UItoDinoLandState State, AHazePlayerCharacter Companion, EItoCraneRole Role)
	{
		const EItoCraneRole From = State.Role;
		if (From == EItoCraneRole::None && State.Target == nullptr && State.Done.Num() == 0 && State.Pinned.Num() == 0)
			State.Section += 1;
		const bool bServing = From == EItoCraneRole::Operates || From == EItoCraneRole::Crosses;
		if (bServing && Role != EItoCraneRole::None)
			TransferControl(State, Companion, From, Role);
		else if (Role == EItoCraneRole::None)
		{
			ZeroInput(Companion);
			ItoLog::Info("DinoLand", "section " + State.Section + ": no crane role for companion " + ItoLog::PlayerName(Companion) + "; traversal kept: " + Snapshot(State));
		}
		State.Role = Role;
		if (Role != EItoCraneRole::None)
			ItoLog::Info("DinoLand", "section " + State.Section + " platform section: companion " + ItoLog::PlayerName(Companion) + " " + RoleText(Role));
	}

	// A spline lock alone is no platform section: other chapters lock their characters to a spline as well.
	bool HasCranes(UItoDinoLandState State)
	{
		if (System::IsValid(State.Crane))
			return true;
		if (Time::GetRealTimeSeconds() - State.CraneSoughtAt < 3.f)
			return false;
		State.CraneSoughtAt = Time::GetRealTimeSeconds();
		TArray<AActor> Cranes;
		Gameplay::GetAllActorsOfClass(ADinoCrane::StaticClass(), Cranes);
		State.Crane = Cranes.Num() > 0 ? Cranes[0] : nullptr;
		return State.Crane != nullptr;
	}

	// Returns the claim generation this companion holds, or 0.
	int DriveSection(AHazePlayerCharacter Companion, float DeltaTime)
	{
		UItoDinoLandState State = UItoDinoLandState::Get();
		AHazePlayerCharacter Human = Companion.OtherPlayer;
		if (State == nullptr || Human == nullptr || !PlaysSection(Companion))
			return 0;
		const bool bCompanionLocked = IsLocked(Companion);
		const bool bHumanLocked = IsLocked(Human);
		if (!bCompanionLocked && !bHumanLocked)
		{
			if (State.Role != EItoCraneRole::None || State.Pinned.Num() > 0)
				ResetSection(State, Companion, "the platform section ended");
			return 0;
		}
		if (!HasCranes(State) || !ItoSolo::ShouldAdapt(Companion, "DinoLandCrane"))
			return 0;
		ADinoCrane OwnCrane = CraneOf(Companion);
		ADinoCrane HumanCrane = CraneOf(Human);
		const bool bFree = OwnCrane == nullptr && HumanCrane == nullptr && bHumanLocked && FreeCrane() != nullptr;
		const EItoCraneRole Role = RoleFor(OwnCrane != nullptr, HumanCrane != nullptr, bCompanionLocked, bHumanLocked, bFree);
		if (Role != State.Role)
			ChangeRole(State, Companion, Role);
		if (Role == EItoCraneRole::None)
			return 0;
		const int Generation = ItoAuthority::PostAs(MakeCraneClaim(State, Role), ItoLog::PlayerName(Companion));
		if (Role == EItoCraneRole::Seat)
		{
			SeatOnCrane(State, Companion);
			return Generation;
		}
		if (Role == EItoCraneRole::Stays)
		{
			KeepPlace(State, Companion);
			return Generation;
		}
		State.bSeatRequested = false;
		AHazePlayerCharacter Platformer = Role == EItoCraneRole::Operates ? Human : Companion;
		AHazePlayerCharacter Operator = Platformer.OtherPlayer;
		ADinoCrane Crane = Role == EItoCraneRole::Operates ? OwnCrane : HumanCrane;
		RefreshPlatforms(State);
		if (IsPlayerDead(Platformer))
		{
			if (!State.bPlatformerDead)
			{
				State.bPlatformerDead = true;
				State.Done.Empty();
				DropPlatform(State, Crane, "the platformer died; the platforms are offered again after the respawn");
				ReleaseAllPins(State, "the platformer died");
			}
			if (Role == EItoCraneRole::Operates)
				ZeroInput(Companion);
			return Generation;
		}
		State.bPlatformerDead = false;
		ReleaseSafePins(State, Platformer);
		ADinoCranePlatformInteraction Held = HeldBy(Crane);
		const bool bOnTarget = System::IsValid(State.Target) && IsOnPlatform(Platformer, State.Target);
		const bool bHumanWorks = Role == EItoCraneRole::Crosses && Held != nullptr && Held != State.Target && !State.Done.Contains(Held);
		if (bHumanWorks && State.Step != EItoCraneStep::Idle && !bOnTarget)
		{
			FinishPlatform(State, Crane, Platformer, false, "the human works another platform: the companion follows that one");
			return Generation;
		}
		if (State.Step == EItoCraneStep::Idle)
		{
			if (Role == EItoCraneRole::Operates)
				ZeroInput(Companion);
			const bool bAdopt = (Role == EItoCraneRole::Operates && Held != nullptr) || bHumanWorks;
			ADinoCranePlatformInteraction Pick = bAdopt ? Held : PickPlatform(State, Platformer, PlayerConditionOf(Operator));
			if (Pick == nullptr || !PlanPlatform(State, Pick, Platformer))
				return Generation;
			State.Target = Pick;
			NoteHeading(State, Pick);
			if (bAdopt)
			{
				State.bModHolds = Role == EItoCraneRole::Operates;
				Pin(State, Pick, "the crane already holds it");
				ItoLog::Info("DinoLand", "section " + State.Section + ": the crane holds " + ItoLog::Describe(Pick) + " with no step: kept and served");
			}
			EnterStep(State, Companion, Platformer, Role, bAdopt ? EItoCraneStep::Hold : EItoCraneStep::Reach);
		}
		ADinoCranePlatformInteraction Target = State.Target;
		if (!System::IsValid(Target))
		{
			DropPlatform(State, Crane, "the platform no longer exists");
			return Generation;
		}
		const float Length = Target.Spline.SplineLength;
		const float Along = DistanceAlong(Target);
		const bool bHeld = Role == EItoCraneRole::Operates ? Held == Target : (State.bDriving || Held == Target);
		const FVector Head = Crane.GetWorldPositionOfHead();
		const bool bHeadNear = Role == EItoCraneRole::Crosses
			|| HeadNear(Head.Dist2D(Target.ActorLocation), Head.Z - Target.ActorLocation.Z, Target.HeadInteractionDistance, Target.HeadInteractionVerticalDistance);
		const bool bGrounded = IsGrounded(Platformer);
		const bool bOn = IsOnPlatform(Platformer, Target);
		const float Lateral = LateralOf(Platformer.ActorLocation, Target.ActorLocation);
		const bool bAboard = IsAboard(bGrounded, bOn, Lateral, Platformer.ActorLocation.Z - Target.ActorLocation.Z);
		FString Volume;
		const bool bClear = IsClear(bGrounded, bOn, Lateral) && !LethalAt(Platformer, Platformer.ActorLocation, BodyHeight, Volume);
		const bool bAtBoard = AtFraction(Along, Length, State.BoardFraction);
		const bool bSafe = SafeHere(Target, Platformer, bAboard);
		const bool bAtGoal = AtFraction(Along, Length, State.GoalFraction) && bSafe;
		if (AtFraction(Along, Length, State.GoalFraction) && !bSafe && !State.bUnsafeGoalLogged)
		{
			State.bUnsafeGoalLogged = true;
			ItoLog::Warning("DinoLand", "section " + State.Section + ": the leaving end of " + ItoLog::Describe(Target) + " puts " + ItoLog::PlayerName(Platformer)
				+ " in reach of a death volume; the platform is not held there");
		}
		if (Role == EItoCraneRole::Crosses)
		{
			if (bGrounded && !bOn)
			{
				State.bHasSafeSpot = true;
				State.SafeSpot = Platformer.ActorLocation;
				State.SafeRotation = Platformer.ActorRotation;
			}
			if (State.Step == EItoCraneStep::Unload && bAtGoal && bAboard && HopToNext(State, Platformer))
				return Generation;
		}
		if (State.Step == EItoCraneStep::Board && bClear && HasPassed(Platformer.ActorLocation.X, Target.ActorLocation.X))
		{
			FinishPlatform(State, Crane, Platformer, true, "the platformer crossed it and stands clear beyond it");
			return Generation;
		}
		const bool bServes = Platformer.ActorLocation.Distance(Target.ActorLocation) <= ServeRange;
		EItoCraneStep Next = EItoCraneStep::Hold;
		if (State.Step == EItoCraneStep::Hold)
		{
			State.SettleTicks += 1;
			const bool bSettled = State.SettleTicks >= SettleFrames;
			Next = HoldStep(Role == EItoCraneRole::Crosses || bHeld, bAboard, bSettled, bSafe, bAtGoal, bAtBoard, bClear);
		}
		else
			Next = NextCraneStep(State.Step, bServes, bHeld, bHeadNear, bAtBoard, bAboard, bAtGoal, bClear);
		if (Next == EItoCraneStep::Release)
		{
			FinishPlatform(State, Crane, Platformer, State.Step == EItoCraneStep::Unload,
				State.Step == EItoCraneStep::Unload ? "the platformer stands clear at the leaving end" : "the platformer left it");
			return Generation;
		}
		if (Next == EItoCraneStep::Idle && State.Step != EItoCraneStep::Idle)
		{
			FinishPlatform(State, Crane, Platformer, false, "out of service");
			return Generation;
		}
		if (Next != State.Step)
			EnterStep(State, Companion, Platformer, Role, Next);
		if (State.Step == EItoCraneStep::Grab && !bHeld)
		{
			State.GrabTicks += 1;
			if (State.GrabTicks > GrabPatience)
			{
				State.GrabTicks = 0;
				State.Step = EItoCraneStep::Reach;
			}
		}
		if (Role == EItoCraneRole::Operates && State.Step == EItoCraneStep::Board && !bAboard && !bOn)
		{
			ADinoCranePlatformInteraction Other = PickPlatform(State, Platformer, PlayerConditionOf(Operator));
			if (Other != nullptr && Other != Target && Prefers(BoardDistance(Other, Platformer), BoardDistance(Target, Platformer)))
			{
				FinishPlatform(State, Crane, Platformer, false, "another platform is clearly nearer the platformer");
				return Generation;
			}
		}
		ActStep(State, Companion, Platformer, Crane, Role, Held == Target, bAboard, bGrounded, Lateral, DeltaTime);
		return Generation;
	}

	void ActStep(UItoDinoLandState State, AHazePlayerCharacter Companion, AHazePlayerCharacter Platformer, ADinoCrane Crane, EItoCraneRole Role, bool bCraneHolds, bool bAboard, bool bGrounded, float Lateral, float DeltaTime)
	{
		ADinoCranePlatformInteraction Target = State.Target;
		const bool bCarrying = State.Step == EItoCraneStep::Carry || State.Step == EItoCraneStep::Unload;
		const float Goal = TargetFraction(State.BoardFraction, State.GoalFraction, bCarrying);
		if (Role == EItoCraneRole::Operates)
		{
			if (State.Step == EItoCraneStep::Reach || State.Step == EItoCraneStep::Grab)
				ReachFeed(Companion, Crane, Target);
			else if (State.Step == EItoCraneStep::Hold)
				ZeroInput(Companion);
			else
				PushFeed(Companion, Target, Goal);
			return;
		}
		WalkPlatformer(State);
		if (!bCraneHolds && State.Step != EItoCraneStep::Hold && State.Step != EItoCraneStep::Reach && State.Step != EItoCraneStep::Grab)
			SlideAlong(Target, Goal, DeltaTime);
		if (State.Step == EItoCraneStep::Board && AtFraction(DistanceAlong(Target), Target.Spline.SplineLength, State.BoardFraction) && NeedsPlacement(bGrounded, bAboard, Lateral))
			PlaceOnPlatform(State, Platformer, Target);
	}

	// The capability of a character that stops being the companion: a switch keeps the section and only gives up this
	// capability's claim generation; the end of the session or the level ends the section.
	void LeaveSection(AHazePlayerCharacter Player, int Generation)
	{
		UItoDinoLandState State = UItoDinoLandState::Get();
		if (State == nullptr)
			return;
		const bool bSwitch = ItoSolo::IsSessionActive() && !Game::IsInLoadingScreen() && Player.OtherPlayer != nullptr && ItoSolo::IsCompanion(Player.OtherPlayer);
		if (!bSwitch)
		{
			ResetSection(State, Player, "the solo session or the level ended");
			return;
		}
		ZeroInput(Player);
		if (State.Role != EItoCraneRole::None)
			ItoLog::Info("DinoLand", "section " + State.Section + ": the companion capability of " + ItoLog::PlayerName(Player) + " ended by a character switch; kept: "
				+ Snapshot(State));
		ItoAuthority::ReleaseGeneration(ClaimName, Generation, "the companion capability of " + ItoLog::PlayerName(Player) + " ended");
	}
}

class UItoDinoLandCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::Input;
	default TickGroupOrder = 1;

	AHazePlayerCharacter Player;
	int Generation = 0;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkActivation ShouldActivate() const
	{
		if (!ItoDinoLand::PlaysSection(Player))
			return EHazeNetworkActivation::DontActivate;
		return EHazeNetworkActivation::ActivateLocal;
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkDeactivation ShouldDeactivate() const
	{
		if (!ItoDinoLand::PlaysSection(Player))
			return EHazeNetworkDeactivation::DeactivateLocal;
		return EHazeNetworkDeactivation::DontDeactivate;
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		Generation = 0;
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		ItoDinoLand::LeaveSection(Player, Generation);
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		const int Posted = ItoDinoLand::DriveSection(Player, DeltaTime);
		if (Posted > 0)
			Generation = Posted;
	}
}
