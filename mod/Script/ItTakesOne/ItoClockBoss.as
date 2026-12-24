import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoAuthority;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoInteractiveSequence;
import ItTakesOne.ItoControl;
import ItTakesOne.ItoMechanisms;
import ItTakesOne.ItoRecall;
import Cake.LevelSpecific.Clockwork.Actors.LastBoss.ClockworkLastBossMovingObject;
import Cake.LevelSpecific.Clockwork.Actors.LastBoss.Events.SwingingPendulumEvent.ClockworkLastBossSwingingPendulumEvent;
import Cake.LevelSpecific.Clockwork.Actors.LastBoss.Events.FreeFallEvent.ClockworkLastBossFreeFallEvent;
import Cake.LevelSpecific.Clockwork.Actors.LastBoss.Events.RecordCrusherEvent.ClockworkRecordCrusherManager;
import Cake.LevelSpecific.Clockwork.Actors.LastBoss.Events.RecordCrusherEvent.ClockworkLastBossRecordBomb;
import Cake.LevelSpecific.Clockwork.Actors.LastBoss.Events.ExplosionEvent.ClockworkLastBossFirstExplosionActor;
import Cake.LevelSpecific.Clockwork.Actors.LastBoss.Events.ExplosionEvent.ClockworkLastBossSecondExplosionActor;
import Cake.LevelSpecific.Clockwork.Actors.LastBoss.Events.ExplosionEvent.ClockworkLastBossExplosionDebris;
import Cake.LevelSpecific.Clockwork.Actors.LastBoss.Events.ExplosionEvent.ClockworkLastBossMayExplosionComponent;
import Cake.LevelSpecific.Clockwork.Actors.LastBoss.Events.SprintingEvent.ClockworkLastBossPointOfInterestOnSpline;
import Vino.Movement.Grinding.GrindStatics;
import Vino.Movement.Grinding.GrindSpline;
import Vino.Movement.Grinding.UserGrindComponent;
import Vino.Movement.Components.MovementComponent;
import Vino.PlayerHealth.PlayerHealthStatics;

enum EItoClockBossPhase
{
	Idle,
	Bridge,
	Pendulums,
	FreeFall,
	Smashers,
	Explosion,
	FinalScrub,
	Sprint
}

enum EItoSprintStep
{
	Sprinting,
	ApproachingRail,
	Grappling,
	Grinding,
	RailExit,
	Landing,
	FinalInteraction,
	WaitingForPartner,
	Completed
}

class UItoClockBossState : UObjectTickable
{
	EItoClockBossPhase Phase = EItoClockBossPhase::Idle;
	float ResolvedAt = -100.f;
	AClockworkLastBossSwingingPendulumEvent Pendulums;
	AClockworkLastBossFreeFallEvent FreeFall;
	AClockworkRecordCrusherManager Crusher;
	AClockworkLastBossFirstExplosionActor Explosion;
	AClockworkLastBossSecondExplosionActor Finale;
	TArray<AClockworkLastBossSmasher> Smashers;
	TArray<AClockworkLastBossRecordBomb> Bombs;
	TArray<AClockworkLastBossExplosionDebris> Debris;
	TArray<AClockworkLastBossPointOfInterestOnSpline> Lanes;
	TArray<AGrindspline> Rails;

	FString CompanionStep = "";
	FString HumanObjective = "";
	FString Progress = "";
	FString LastEvent = "";
	int Recoveries = 0;
	float RecoveredAt = -100.f;
	bool bRecover = false;
	FString RecoverWhy = "";
	bool bHasSafe = false;
	FVector Safe;
	float BridgeAt = -100.f;

	FVector Centre;
	bool bHasCentre = false;
	float FloorZ = 0.f;
	bool bHasGoal = false;
	FVector Goal;
	float GoalAt = -100.f;

	AClockworkLastBossRecordCrusherClockFace Clock;
	TArray<AClockworkLastBossRecordCrusherClockFace> FailedClocks;
	bool bLoopRuns = false;
	int Marked = 0;
	float BombsReadAt = -100.f;

	bool bDrivesTime = false;
	bool bDrifts = false;
	ETimeControlPlayerAction Drive = ETimeControlPlayerAction::Nothing;
	float TimePoint = 0.f;
	float TimeSpeed = 0.f;
	float TimeAt = -100.f;
	bool bCrossing = false;
	bool bHandedOver = false;
	int HandOvers = 0;
	AClockworkLastBossExplosionDebris LastDebris;
	AClockworkLastBossExplosionDebris Landing;
	float LandingAt = -100.f;
	float AirSince = -1.f;
	bool bMayDead = false;
	int ReadyFrom = -1;
	AActor Exit;
	FVector NextSeenAt;
	float NextSpeed = 10000.f;

	bool bRuns = false;
	float RunStartedAt = -1.f;
	AHazePlayerCharacter Runner;
	AGrindspline Rail;
	AActor MayEnding;
	AActor CodyEnding;
	float MayEndingAt = -1.f;
	float CodyEndingAt = -1.f;
	bool bMayEnded = false;
	bool bCodyEnded = false;
	bool bFinished = false;
	EItoSprintStep RunStep = EItoSprintStep::Sprinting;
	float StepAt = -100.f;
	bool bRailed = false;
	float GrappleAt = -100.f;
	int GrappleTries = 0;
	float BestLane = 0.f;
	float LaneProgressAt = -100.f;
	bool bPlacing = false;
	bool bPlacedOnLane = false;
	float PlacedAlong = 0.f;
	TArray<FVector> FailedSpots;
	int RunFailures = 0;
	int LastResorts = 0;
};

namespace UItoClockBossState
{
	UItoClockBossState Get()
	{
		return Cast<UItoClockBossState>(Game::GetSingleton(UItoClockBossState::StaticClass()));
	}
};

namespace ItoClockBoss
{
	const FString BossFamily = "ClockworkFinalBoss";
	const FString BossOwner = "ClockBoss";
	const float ResolveInterval = 2.f;
	const float GoalInterval = 0.2f;
	const float RecoverInterval = 1.5f;
	const float LaneMargin = 160.f;
	const float HumanSpace = 150.f;
	const float Forbidden = 10000.f;
	const float BombMargin = 140.f;
	const float EscapeTime = 1.7f;
	const float HumanClockCost = 3000.f;
	const float FailedClockCost = 1500.f;
	const FString BossLevel = "/Game/Maps/Clockwork/UpperTower/Clockwork_ClockTowerLastBoss_BP";
	const FString ExitTrigger = "PlayerTrigger_1";
	const int LastPlatform = 9;
	const float TimeSlack = 0.02f;
	const float StillTime = 0.01f;
	const float LandingTime = 0.15f;
	const float AirGrace = 0.12f;
	const int MaxHandOvers = 3;
	const float HopFlat = 900.f;
	const float HopRise = 220.f;
	const float HopDrop = 900.f;
	const float SteadySpeed = 450.f;
	const float LaneAhead = 600.f;
	const float LaneStall = 3.f;
	const FString MayEndingTrigger = "PlayMayEndingTrigger";
	const FString CodyEndingTrigger = "PlayCodyEndingTrigger";
	const float RailReach = 900.f;
	const float GrappleAhead = 600.f;
	const float GrappleGrace = 0.5f;
	const float GrappleRetry = 1.5f;
	const int GrappleLimit = 3;
	const float GrappleTimeout = 2.f;
	const float RailPassed = 400.f;
	const float EndingDepth = 150.f;
	const float RailExitWait = 0.6f;
	const float EndingStart = 0.5f;
	const float EndingLength = 4.f;
	const float RunFall = 350.f;
	const float PlacedNear = 250.f;
	const float PlaceTimeout = 4.f;
	// The level restarts the checkpoint 24 s into the run unless both endings, 3.7 s each, are over.
	const float RunDeadline = 16.f;
	const float PartnerWait = 5.f;
	const int MaxLastResorts = 4;

	float Now()
	{
		return Time::GetGameTimeSeconds();
	}

	void NoteBoss(UItoClockBossState State, FString Text)
	{
		State.LastEvent = Text;
		ItoLog::Info("ClockBoss", Text);
	}

	FString PhaseName(EItoClockBossPhase Phase)
	{
		if (Phase == EItoClockBossPhase::Bridge)
			return "entry bridge";
		if (Phase == EItoClockBossPhase::Pendulums)
			return "pendulums";
		if (Phase == EItoClockBossPhase::FreeFall)
			return "free fall";
		if (Phase == EItoClockBossPhase::Smashers)
			return "rewind smasher";
		if (Phase == EItoClockBossPhase::Explosion)
			return "explosion crossing";
		if (Phase == EItoClockBossPhase::FinalScrub)
			return "final explosion";
		if (Phase == EItoClockBossPhase::Sprint)
			return "sprint to the couple";
		return "idle";
	}

	bool IsGrounded(AHazePlayerCharacter Walker)
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Walker);
		return Movement != nullptr && Movement.IsGrounded();
	}

	AActor FloorOf(AHazePlayerCharacter Walker)
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Walker);
		return Movement != nullptr && Movement.IsGrounded() ? Movement.DownHit.Actor : nullptr;
	}

	float FlatDistance(FVector A, FVector B)
	{
		const FVector Offset = A - B;
		return Offset.Size2D();
	}

	FVector FlatDirection(FVector From, FVector To)
	{
		const FVector Offset = To - From;
		return Offset.GetSafeNormal2D();
	}

	bool FloorAt(AHazePlayerCharacter Walker, FVector Spot, float Up, float Down, FVector& OutFloor)
	{
		TArray<AActor> Ignore;
		Ignore.Add(Walker);
		Ignore.Add(Walker.OtherPlayer);
		FHitResult Hit;
		if (!System::LineTraceSingle(Spot + FVector::UpVector * Up, Spot - FVector::UpVector * Down, ETraceTypeQuery::Visibility, false, Ignore,
			EDrawDebugTrace::None, Hit, true) || !Hit.bBlockingHit || Hit.ImpactNormal.Z < 0.7f)
			return false;
		OutFloor = Hit.ImpactPoint;
		return true;
	}

	bool WayHasFloor(AHazePlayerCharacter Walker, FVector From, FVector To)
	{
		const int Steps = FMath::CeilToInt(FlatDistance(From, To) / 150.f);
		FVector Floor;
		for (int Index = 1; Index < Steps; ++Index)
		{
			if (!FloorAt(Walker, FMath::Lerp(From, To, float(Index) / Steps), 200.f, 300.f, Floor))
				return false;
		}
		return true;
	}

	// ---- pendulums

	float LaneHalfWidth(AClockworkLastBossPendulum Pendulum)
	{
		const FVector Side = Pendulum.ActorRightVector;
		const FVector Extent = Pendulum.BoxCollision.ScaledBoxExtent;
		return FMath::Abs(Pendulum.BoxCollision.ForwardVector.DotProduct(Side)) * Extent.X + FMath::Abs(Pendulum.BoxCollision.RightVector.DotProduct(Side)) * Extent.Y
			+ FMath::Abs(Pendulum.BoxCollision.UpVector.DotProduct(Side)) * Extent.Z;
	}

	// A pendulum pitches around its right vector, so it sweeps the lane through its own location across that vector.
	bool InLane(AClockworkLastBossPendulum Pendulum, FVector Spot, float Margin)
	{
		const FVector Offset = Spot - Pendulum.ActorLocation;
		return FMath::Abs(Offset.DotProduct(Pendulum.ActorRightVector)) < LaneHalfWidth(Pendulum) + Margin;
	}

	bool IsFalling(AClockworkLastBossSmasher Smasher)
	{
		return Smasher.bShouldTickTimer;
	}

	// How many of the first smashers in the sorted array come down next: the ring announced by the sequence or already counting.
	int NextRing(AClockworkLastBossSwingingPendulumEvent Event)
	{
		if (Event.bSmashTimerActive || Event.bSmasherReadyToSpawn)
			return Event.SmashAmount;
		if (Event.PendulumSequenceIndex >= Event.Sequence.Sequence.Num())
			return 0;
		const FClockworkPendulumSwing& Swing = Event.Sequence.Sequence[Event.PendulumSequenceIndex];
		if (Swing.Phase == EClockworkPendulumPhase::DestroyOuterRing)
			return 16;
		return Swing.Phase == EClockworkPendulumPhase::DestroyInnerRing ? 8 : 0;
	}

	bool PendulumsDone(UItoClockBossState State)
	{
		if (!State.Pendulums.bEventIsActive || State.Pendulums.PendulumSequenceIndex < State.Pendulums.Sequence.Sequence.Num() || State.Pendulums.SmasherArray.Num() > 0)
			return !State.Pendulums.bEventIsActive;
		for (AClockworkLastBossSmasher Smasher : State.Smashers)
		{
			if (System::IsValid(Smasher) && IsFalling(Smasher))
				return false;
		}
		return true;
	}

	// The cost of standing here through the current swing and the next one.
	float PendulumCost(UItoClockBossState State, FVector Spot, AHazePlayerCharacter Companion, AHazePlayerCharacter Human)
	{
		AClockworkLastBossSwingingPendulumEvent Event = State.Pendulums;
		float Cost = FlatDistance(Spot, Companion.ActorLocation) + FlatDistance(Spot, Human.ActorLocation) * 0.3f;
		if (FlatDistance(Spot, Human.ActorLocation) < HumanSpace)
			Cost += 1200.f;
		const bool bHasNext = Event.PendulumSequenceIndex < Event.Sequence.Sequence.Num();
		for (AClockworkLastBossPendulum Pendulum : Event.PendulumArray)
		{
			if (!System::IsValid(Pendulum) || !InLane(Pendulum, Spot, LaneMargin))
				continue;
			if (Pendulum.SwingPendulumTimeline.IsPlaying())
				Cost += Forbidden;
			else if (bHasNext && Event.Sequence.Sequence[Event.PendulumSequenceIndex].PendulumNumbers.Contains(Pendulum.PendulumIndex))
				Cost += 1500.f;
		}
		for (AClockworkLastBossSmasher Smasher : State.Smashers)
		{
			if (System::IsValid(Smasher) && IsFalling(Smasher) && FlatDistance(Smasher.ActorLocation, Spot) < 700.f)
				Cost += Forbidden;
		}
		const int Ring = FMath::Min(NextRing(Event), Event.SmasherArray.Num());
		for (int Index = 0; Index < Ring; ++Index)
		{
			if (System::IsValid(Event.SmasherArray[Index]) && FlatDistance(Event.SmasherArray[Index].ActorLocation, Spot) < 300.f)
				Cost += 4000.f;
		}
		return Cost;
	}

	// ---- rewind smasher

	int ClocksLeft(UItoClockBossState State)
	{
		int Left = 0;
		for (AClockworkLastBossRecordCrusherClockFace Face : State.Crusher.ClockFaceArray)
		{
			if (System::IsValid(Face) && !Face.bClockIsDestroyed)
				Left += 1;
		}
		return Left;
	}

	FVector ClockSpot(AClockworkLastBossRecordCrusherClockFace Face)
	{
		return Face.DestroyClockCollision.WorldLocation;
	}

	// The clock the human stands by or runs to.
	AClockworkLastBossRecordCrusherClockFace HumanClock(UItoClockBossState State, AHazePlayerCharacter Human)
	{
		AClockworkLastBossRecordCrusherClockFace Best;
		float BestCost = 6000.f;
		const FVector Velocity = Human.ActorVelocity;
		const FVector Heading = Velocity.GetSafeNormal2D();
		for (AClockworkLastBossRecordCrusherClockFace Face : State.Crusher.ClockFaceArray)
		{
			if (!System::IsValid(Face) || Face.bClockIsDestroyed)
				continue;
			const FVector Offset = ClockSpot(Face) - Human.ActorLocation;
			const float Cost = Offset.Size2D() * (1.f - 0.5f * Heading.DotProduct(Offset.GetSafeNormal2D()));
			if (Cost >= BestCost)
				continue;
			BestCost = Cost;
			Best = Face;
		}
		return Best;
	}

	AClockworkLastBossRecordBomb BombOf(UItoClockBossState State, AActor Runner)
	{
		for (AClockworkLastBossRecordBomb Bomb : State.Bombs)
		{
			if (System::IsValid(Bomb) && Bomb.CrusherTarget == Runner)
				return Bomb;
		}
		return nullptr;
	}

	bool UnderBomb(UItoClockBossState State, FVector Spot, float Margin, float Within)
	{
		for (AClockworkLastBossRecordBomb Bomb : State.Bombs)
		{
			if (!System::IsValid(Bomb) || Bomb.ItoIsFollowing())
				continue;
			const float Left = Bomb.ItoTimeToSmash();
			if (Left >= 0.f && Left <= Within && FlatDistance(Bomb.ActorLocation, Spot) < Bomb.CapsuleCollision.ScaledCapsuleRadius + Margin)
				return true;
		}
		return false;
	}

	// ---- explosion

	AClockworkLastBossExplosionDebris DebrisUnder(AHazePlayerCharacter Walker)
	{
		return Cast<AClockworkLastBossExplosionDebris>(FloorOf(Walker));
	}

	int IndexOf(AClockworkLastBossExplosionDebris Platform)
	{
		return System::IsValid(Platform) ? Platform.DebrisProgressionIndex : 0;
	}

	AClockworkLastBossExplosionDebris DebrisAt(UItoClockBossState State, int Order)
	{
		for (AClockworkLastBossExplosionDebris Platform : State.Debris)
		{
			if (System::IsValid(Platform) && Platform.DebrisProgressionIndex == Order)
				return Platform;
		}
		return nullptr;
	}

	// ConnectedDebris is only the camera focus and is missing on two platforms; the progression index orders them all.
	AClockworkLastBossExplosionDebris NextDebris(UItoClockBossState State)
	{
		return DebrisAt(State, IndexOf(State.LastDebris) + 1);
	}

	bool AtLastPlatform(UItoClockBossState State)
	{
		return IndexOf(State.LastDebris) == LastPlatform;
	}

	// A platform without its own checkpoint leaves the one of an earlier platform enabled.
	AClockworkLastBossExplosionDebris RespawnDebris(UItoClockBossState State)
	{
		for (int Order = IndexOf(State.LastDebris); Order > 0; Order -= 1)
		{
			AClockworkLastBossExplosionDebris Platform = DebrisAt(State, Order);
			if (Platform != nullptr && System::IsValid(Platform.ConnectedCheckpoint))
				return Platform;
		}
		return nullptr;
	}

	// The moment of the authored sequence that brings the next platform, or the exit, within a jump of this one.
	float TimeFrom(int Order)
	{
		if (Order == 1)
			return 0.24f;
		if (Order == 2)
			return 0.58f;
		if (Order == 3)
			return 0.04f;
		if (Order == 4)
			return 0.66f;
		if (Order == 5)
			return 0.14f;
		if (Order == 6)
			return 0.53f;
		if (Order == 7)
			return 0.94f;
		if (Order == 8)
			return 0.34f;
		return Order == LastPlatform ? 1.f : -1.f;
	}

	FVector TopOf(AClockworkLastBossExplosionDebris Platform)
	{
		return Platform.CheckpointLocation.WorldLocation;
	}

	bool NextSpot(UItoClockBossState State, FVector& OutSpot)
	{
		AClockworkLastBossExplosionDebris Next = NextDebris(State);
		if (Next != nullptr)
		{
			OutSpot = TopOf(Next);
			return true;
		}
		if (!AtLastPlatform(State) || !System::IsValid(State.Exit))
			return false;
		OutSpot = State.Exit.ActorLocation;
		return true;
	}

	bool IsJumpable(FVector From, FVector To)
	{
		const float Rise = To.Z - From.Z;
		return FlatDistance(From, To) <= HopFlat && Rise <= HopRise && Rise >= -HopDrop;
	}

	bool IsTimeStill(UItoClockBossState State)
	{
		const float Target = TimeFrom(IndexOf(State.LastDebris));
		return State.Drive == ETimeControlPlayerAction::Nothing && FMath::Abs(State.TimeSpeed) < StillTime && FMath::Abs(Target - State.TimePoint) <= TimeSlack;
	}

	// ---- final run

	float EndingAt(UItoClockBossState State, AHazePlayerCharacter Walker)
	{
		return Walker.IsMay() ? State.MayEndingAt : State.CodyEndingAt;
	}

	bool HasEnded(UItoClockBossState State, AHazePlayerCharacter Walker)
	{
		return Walker.IsMay() ? State.bMayEnded : State.bCodyEnded;
	}

	AActor EndingTriggerOf(UItoClockBossState State, AHazePlayerCharacter Walker)
	{
		return Walker.IsMay() ? State.MayEnding : State.CodyEnding;
	}

	bool IsOnRail(AHazePlayerCharacter Walker)
	{
		UUserGrindComponent Grind = UUserGrindComponent::Get(Walker);
		return Grind != nullptr && Grind.HasActiveGrindSpline();
	}

	bool IsGrappling(AHazePlayerCharacter Walker)
	{
		UUserGrindComponent Grind = UUserGrindComponent::Get(Walker);
		return Grind != nullptr && Grind.HasTargetGrindSpline();
	}

	FVector RailStart(AGrindspline Rail)
	{
		return Rail.Spline.GetLocationAtDistanceAlongSpline(0.f, ESplineCoordinateSpace::World);
	}

	// Distance along the rail at which it crosses the character's own ending trigger.
	float EndingAlong(AGrindspline Rail, AActor Ending)
	{
		return Rail.Spline.GetDistanceAlongSplineAtWorldLocation(Ending.ActorLocation);
	}

	FVector EndingPoint(AGrindspline Rail, AActor Ending)
	{
		return Rail.Spline.GetLocationAtDistanceAlongSpline(EndingAlong(Rail, Ending), ESplineCoordinateSpace::World);
	}

	// Beyond its trigger a rail leads nowhere, so every grapple lands before it.
	float GrapplePoint(float Nearest, float Ending)
	{
		return FMath::Clamp(Nearest + GrappleAhead, 100.f, FMath::Max(100.f, Ending - 1200.f));
	}

	FString RunStepName(EItoSprintStep Step)
	{
		if (Step == EItoSprintStep::ApproachingRail)
			return "Approaching its rail";
		if (Step == EItoSprintStep::Grappling)
			return "Grappling its rail";
		if (Step == EItoSprintStep::Grinding)
			return "Grinding its rail";
		if (Step == EItoSprintStep::RailExit)
			return "Leaving its rail";
		if (Step == EItoSprintStep::Landing)
			return "Landing beside its partner";
		if (Step == EItoSprintStep::FinalInteraction)
			return "Final interaction";
		if (Step == EItoSprintStep::WaitingForPartner)
			return "Waiting for the other character";
		return Step == EItoSprintStep::Completed ? "Completed" : "Sprinting its own lane";
	}

	FString DescribeEnding(UItoClockBossState State, AHazePlayerCharacter Walker)
	{
		if (HasEnded(State, Walker))
			return "confirmed";
		return EndingAt(State, Walker) >= 0.f ? "requested" : "pending";
	}

	FString DescribeRun(UItoClockBossState State)
	{
		FString Text = "run: " + RunStepName(State.RunStep) + ", rail entry " + (State.bRailed ? "confirmed" : "pending");
		Text += ", ending May " + DescribeEnding(State, Game::GetMay()) + " / Cody " + DescribeEnding(State, Game::GetCody());
		if (State.RunStartedAt >= 0.f)
			Text += ", " + FMath::RoundToInt(Now() - State.RunStartedAt) + " s of 24";
		return Text + ", failures " + State.RunFailures + ", chapter ending " + (State.bFinished ? "started by the game" : "pending");
	}

	// ---- report

	FString ActorName(AActor Actor)
	{
		return System::IsValid(Actor) ? Actor.Name.ToString() : "none";
	}

	FString DescribePlatforms(AHazePlayerCharacter Human)
	{
		AActor Theirs = FloorOf(Human);
		AActor Mine = FloorOf(Human.OtherPlayer);
		AClockworkLastBossMovingObject Moving = Cast<AClockworkLastBossMovingObject>(Theirs);
		return "current platform " + ActorName(Mine) + ", next " + ActorName(Theirs) + (Moving != nullptr && Moving.bIsMoving ? " (still moving)" : "");
	}

	FString Percent(float Point)
	{
		return Point < 0.f ? "where it is" : "" + FMath::RoundToInt(Point * 100.f) + "%";
	}

	FString NextName(UItoClockBossState State)
	{
		return AtLastPlatform(State) ? "the exit" : ActorName(NextDebris(State));
	}

	FString DescribeStep(UItoClockBossState State)
	{
		return "step " + (IndexOf(State.LastDebris) + 1) + "/" + (LastPlatform + 1) + " to " + NextName(State);
	}

	FString DescribeGap(UItoClockBossState State)
	{
		FVector Spot;
		if (!NextSpot(State, Spot))
			return "unknown";
		const FVector From = Game::GetMay().ActorLocation;
		return "" + FMath::RoundToInt(FlatDistance(From, Spot)) + " uu flat, " + FMath::RoundToInt(Spot.Z - From.Z) + " uu height";
	}

	FString DescribeCrossing(UItoClockBossState State)
	{
		const float Target = TimeFrom(IndexOf(State.LastDebris));
		const FString Why = AtLastPlatform(State) ? "no platform follows; the level's own trigger below starts the final explosion" : "the game's progression index";
		FString Text = DescribeStep(State) + ", last platform " + ActorName(State.LastDebris) + ", distance " + DescribeGap(State) + ", time " + Percent(State.TimePoint);
		Text += " -> " + Percent(Target) + (State.bDrivesTime ? " by the companion Cody" : " by the human Cody");
		Text += IsTimeStill(State) ? ", stable" : ", not stable";
		return Text + ", chosen by " + Why + ", completion: the original final explosion, " + (State.bCrossing ? "pending" : "reached");
	}

	FString Describe()
	{
		UItoClockBossState State = UItoClockBossState::Get();
		if (State == nullptr || (State.Phase == EItoClockBossPhase::Idle && State.LastEvent.IsEmpty()))
			return "";
		FString Text = "phase " + PhaseName(State.Phase) + ", human: " + State.HumanObjective + ", companion: " + State.CompanionStep;
		if (State.Phase == EItoClockBossPhase::Smashers && System::IsValid(State.Crusher))
			Text += ", clocks left " + ClocksLeft(State) + ", companion's clock " + ActorName(State.Clock) + ", marked by it " + State.Marked;
		if (State.Phase == EItoClockBossPhase::Explosion)
			Text += ", " + DescribeCrossing(State);
		if (State.Phase == EItoClockBossPhase::Sprint)
			Text += ", " + DescribeRun(State);
		AHazePlayerCharacter Human = ItoSolo::GetHuman();
		if (State.Phase == EItoClockBossPhase::Bridge && Human != nullptr)
			Text += ", " + DescribePlatforms(Human);
		return Text + ", sequence " + ItoInteractiveSequence::Describe() + ", recoveries " + State.Recoveries + (State.RecoverWhy.IsEmpty() ? "" : " (last: " + State.RecoverWhy + ")")
			+ ", progress: " + State.Progress + ", last: " + State.LastEvent;
	}
}

// Runs on the human and gives the companion its own part of every phase of the Cuckoo Clock's final boss.
class UItoClockBossCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::GamePlay;

	AHazePlayerCharacter Player;
	UHazeCameraComponent SharedCamera;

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
		ShareCamera(nullptr);
		UItoClockBossState State = UItoClockBossState::Get();
		if (State != nullptr)
			EndPhase(State, "the human switched characters");
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UItoClockBossState State = UItoClockBossState::Get();
		AHazePlayerCharacter Companion = Player.OtherPlayer;
		if (State == nullptr || Companion == nullptr)
			return;
		if (Game::IsInLoadingScreen() || !RoomLoaded(State))
		{
			ShareCamera(nullptr);
			State.bRuns = false;
			ForgetRun(State);
			EndPhase(State, "the boss room is not loaded");
			return;
		}
		WatchCrossing(State);
		WatchRun(State, Companion);
		const EItoClockBossPhase Phase = Detect(State, Companion);
		if (Phase != State.Phase)
			EnterPhase(State, Phase, Companion);
		ShareCamera(PhaseCamera(State));
		if (Phase == EItoClockBossPhase::FreeFall)
			ItoInteractiveSequence::PostScriptedFall();
		State.bRecover = false;
		if (Phase == EItoClockBossPhase::Idle)
			return;
		if (Phase == EItoClockBossPhase::Bridge)
		{
			State.HumanObjective = "cross the platforms as they arrive";
			State.CompanionStep = "following across temporary platforms";
			return;
		}
		if (!ItoSolo::ShouldAdapt(State.Crusher, ItoClockBoss::BossFamily) || !(ItoConfig::IsOn(ItoConfig::AutoCompanion) || ItoAssist::IsAssistWindowOpen()))
		{
			ReleaseParts(State, "Automatic Companion is off");
			return;
		}
		if (Phase == EItoClockBossPhase::Pendulums)
			TickPendulums(State, Companion);
		else if (Phase == EItoClockBossPhase::FreeFall)
			Claim(State, EItoCompanionMode::ScriptedTransport, "Free fall with the human", "dodge the beams while falling", "fall and rewind with the human");
		else if (Phase == EItoClockBossPhase::Smashers)
			TickSmashers(State, Companion);
		else if (Phase == EItoClockBossPhase::Explosion && Companion.IsCody())
			TickRebuild(State);
		else if (Phase == EItoClockBossPhase::Explosion && !State.bHandedOver && State.HandOvers < ItoClockBoss::MaxHandOvers)
			HandMayOver(State);
		else if (Phase == EItoClockBossPhase::Explosion)
			TickCrossing(State, Companion, DeltaTime);
		else if (Phase == EItoClockBossPhase::Sprint)
			TickSprint(State, Companion);
		else
		{
			State.HumanObjective = Player.IsCody() ? "push time forward to the end" : "wait for Cody to push time forward";
			State.CompanionStep = Player.IsCody() ? "inside the sequence" : "pushing time forward";
		}
	}

	// ---- room and phases

	bool RoomLoaded(UItoClockBossState State)
	{
		const bool bLoaded = System::IsValid(State.Crusher) && !State.Crusher.IsActorBeingDestroyed() && System::IsValid(State.Pendulums);
		if (Time::GetRealTimeSeconds() - State.ResolvedAt < ItoClockBoss::ResolveInterval)
			return bLoaded;
		State.ResolvedAt = Time::GetRealTimeSeconds();
		AClockworkRecordCrusherManager Crusher = Cast<AClockworkRecordCrusherManager>(FirstOf(TSubclassOf<AActor>(AClockworkRecordCrusherManager::StaticClass())));
		if (Crusher != State.Crusher)
		{
			State.Crusher = Crusher;
			ForgetRoom(State);
		}
		if (Crusher == nullptr)
			return false;
		State.Pendulums = Cast<AClockworkLastBossSwingingPendulumEvent>(FirstOf(TSubclassOf<AActor>(AClockworkLastBossSwingingPendulumEvent::StaticClass())));
		State.FreeFall = Cast<AClockworkLastBossFreeFallEvent>(FirstOf(TSubclassOf<AActor>(AClockworkLastBossFreeFallEvent::StaticClass())));
		State.Explosion = Cast<AClockworkLastBossFirstExplosionActor>(FirstOf(TSubclassOf<AActor>(AClockworkLastBossFirstExplosionActor::StaticClass())));
		State.Finale = Cast<AClockworkLastBossSecondExplosionActor>(FirstOf(TSubclassOf<AActor>(AClockworkLastBossSecondExplosionActor::StaticClass())));
		State.Exit = Cast<AActor>(FindObject(nullptr, ItoMechanisms::PlacedPath(ItoClockBoss::BossLevel, ItoClockBoss::ExitTrigger)));
		State.MayEnding = PlacedInBossRoom(ItoClockBoss::MayEndingTrigger);
		State.CodyEnding = PlacedInBossRoom(ItoClockBoss::CodyEndingTrigger);
		CollectParts(State);
		return System::IsValid(State.Pendulums);
	}

	AActor PlacedInBossRoom(FString Placed)
	{
		return Cast<AActor>(FindObject(nullptr, ItoMechanisms::PlacedPath(ItoClockBoss::BossLevel, Placed)));
	}

	AActor FirstOf(TSubclassOf<AActor> Kind)
	{
		TArray<AActor> Found;
		Gameplay::GetAllActorsOfClass(Kind, Found);
		return Found.Num() > 0 ? Found[0] : nullptr;
	}

	void CollectParts(UItoClockBossState State)
	{
		TArray<AActor> Found;
		Gameplay::GetAllActorsOfClass(AClockworkLastBossSmasher::StaticClass(), Found);
		State.Smashers.Empty();
		for (AActor Actor : Found)
			State.Smashers.Add(Cast<AClockworkLastBossSmasher>(Actor));
		Gameplay::GetAllActorsOfClass(AClockworkLastBossPointOfInterestOnSpline::StaticClass(), Found);
		State.Lanes.Empty();
		for (AActor Actor : Found)
			State.Lanes.Add(Cast<AClockworkLastBossPointOfInterestOnSpline>(Actor));
		Gameplay::GetAllActorsOfClass(AGrindspline::StaticClass(), Found);
		State.Rails.Empty();
		for (AActor Actor : Found)
			State.Rails.Add(Cast<AGrindspline>(Actor));
		Gameplay::GetAllActorsOfClass(AClockworkLastBossExplosionDebris::StaticClass(), Found);
		if (Found.Num() == State.Debris.Num())
			return;
		State.Debris.Empty();
		for (AActor Actor : Found)
			State.Debris.Add(Cast<AClockworkLastBossExplosionDebris>(Actor));
	}

	void ForgetRoom(UItoClockBossState State)
	{
		State.bHasCentre = false;
		State.bHasGoal = false;
		State.bHasSafe = false;
		State.bRuns = false;
		ForgetRun(State);
		State.Marked = 0;
		State.Clock = nullptr;
		State.FailedClocks.Empty();
		State.Bombs.Empty();
		State.Debris.Empty();
		State.Progress = "";
		State.bDrivesTime = false;
		ForgetCrossing(State);
	}

	void ForgetCrossing(UItoClockBossState State)
	{
		State.bCrossing = false;
		State.bHandedOver = false;
		State.HandOvers = 0;
		State.LastDebris = nullptr;
		State.Landing = nullptr;
		State.bMayDead = false;
		State.ReadyFrom = -1;
	}

	bool InRealCutscene(AHazePlayerCharacter Companion) const
	{
		const bool bHeld = Player.bIsControlledByCutscene || Companion.bIsControlledByCutscene || Player.GetActiveLevelSequenceActor() != nullptr
			|| Companion.GetActiveLevelSequenceActor() != nullptr;
		return bHeld && !(ItoInteractiveSequence::IsPlayable(Player) && ItoInteractiveSequence::IsPlayable(Companion));
	}

	EItoClockBossPhase Detect(UItoClockBossState State, AHazePlayerCharacter Companion)
	{
		const bool bFalls = System::IsValid(State.FreeFall) && (State.FreeFall.bEventTimerActive || State.FreeFall.bPreRewindTimerActive || State.FreeFall.bRewindTimerActive);
		if (bFalls)
			return EItoClockBossPhase::FreeFall;
		if (State.bRuns && (ItoInteractiveSequence::IsInSolo(Player) || ItoInteractiveSequence::IsInSolo(Companion)))
			return EItoClockBossPhase::Sprint;
		if (InRealCutscene(Companion))
		{
			State.bRuns = false;
			return EItoClockBossPhase::Idle;
		}
		if (ItoInteractiveSequence::IsPosted())
		{
			if (System::IsValid(State.Finale) && UItoInteractiveState::Get().Sequence == State.Finale.ExplosionSeq && State.Finale.bScrubEnabled)
				return EItoClockBossPhase::FinalScrub;
			return EItoClockBossPhase::Explosion;
		}
		const FName SprintTag = n"ClockworkLastBossSprintCapability";
		if (Player.IsAnyCapabilityActive(SprintTag) || Companion.IsAnyCapabilityActive(SprintTag))
			State.bRuns = true;
		if (State.bRuns)
			return EItoClockBossPhase::Sprint;
		if (State.Crusher.IsActorTickEnabled())
			return EItoClockBossPhase::Smashers;
		if (!ItoClockBoss::PendulumsDone(State))
			return EItoClockBossPhase::Pendulums;
		const bool bOnBridge = Cast<AClockworkLastBossMovingObject>(ItoClockBoss::FloorOf(Player)) != nullptr
			|| Cast<AClockworkLastBossMovingObject>(ItoClockBoss::FloorOf(Companion)) != nullptr;
		if (bOnBridge)
			State.BridgeAt = ItoClockBoss::Now();
		return ItoClockBoss::Now() - State.BridgeAt < 2.f ? EItoClockBossPhase::Bridge : EItoClockBossPhase::Idle;
	}

	void EnterPhase(UItoClockBossState State, EItoClockBossPhase Phase, AHazePlayerCharacter Companion)
	{
		const FString From = ItoClockBoss::PhaseName(State.Phase);
		ReleaseParts(State, "the phase changed");
		State.Phase = Phase;
		State.bHasGoal = false;
		State.bHasSafe = false;
		State.GoalAt = -100.f;
		State.HumanObjective = "";
		State.CompanionStep = "";
		ItoClockBoss::NoteBoss(State, "phase " + From + " -> " + ItoClockBoss::PhaseName(Phase) + " (human " + ItoLog::PlayerName(Player) + ")");
		if (Phase == EItoClockBossPhase::Idle || Phase == EItoClockBossPhase::Bridge)
			return;
		if (ItoAssist::HoldsPosition(Companion))
			ItoAssist::LeavePosition("the final boss phase " + ItoClockBoss::PhaseName(Phase) + " started");
		if (Phase == EItoClockBossPhase::Sprint)
		{
			State.bPlacing = false;
			State.LaneProgressAt = ItoClockBoss::Now();
		}
		if (Phase == EItoClockBossPhase::Smashers)
		{
			State.bLoopRuns = false;
			State.Clock = nullptr;
			State.FailedClocks.Empty();
			State.Marked = 0;
		}
	}

	void EndPhase(UItoClockBossState State, FString Why)
	{
		ReleaseParts(State, Why);
		if (State.Phase == EItoClockBossPhase::Idle)
			return;
		ItoClockBoss::NoteBoss(State, ItoClockBoss::PhaseName(State.Phase) + " ends for the companion: " + Why);
		State.Phase = EItoClockBossPhase::Idle;
	}

	void ReleaseParts(UItoClockBossState State, FString Why)
	{
		if (State.bDrivesTime)
		{
			State.bDrivesTime = false;
			State.Drive = ETimeControlPlayerAction::Nothing;
			if (System::IsValid(State.Explosion))
			{
				State.Explosion.TimeComp.ForcedPlayerAction = ETimeControlPlayerAction::Nothing;
				State.Explosion.TimeComp.bAddConstantProgression = State.bDrifts;
			}
		}
		State.bRecover = false;
		ItoCompanionMove::Release(ItoClockBoss::BossOwner, Why);
		ItoAuthority::Release(ItoClockBoss::BossOwner, Why);
	}

	// The level frames these events with a camera it gives to Cody; a human May plays them through the same one.
	UHazeCameraComponent PhaseCamera(UItoClockBossState State) const
	{
		if (!Player.IsMay())
			return nullptr;
		if (State.Phase == EItoClockBossPhase::Pendulums && State.Pendulums.bDoneInitialCameraSwitch && System::IsValid(State.Pendulums.EventCamera01))
			return State.Pendulums.EventCamera01.Camera;
		if (State.Phase == EItoClockBossPhase::FreeFall && System::IsValid(State.FreeFall.FreeFallContainVolume))
			return State.FreeFall.FreeFallContainVolume.Camera;
		return nullptr;
	}

	void ShareCamera(UHazeCameraComponent Camera)
	{
		if (Camera == SharedCamera)
			return;
		Player.DeactivateCameraByInstigator(this);
		SharedCamera = Camera;
		if (Camera == nullptr)
			return;
		FHazeCameraBlendSettings Blend;
		Blend.BlendTime = 1.f;
		Player.ActivateCamera(Camera, Blend, this);
	}

	void Claim(UItoClockBossState State, EItoCompanionMode Mode, FString Step, FString HumanObjective, FString Objective)
	{
		State.HumanObjective = HumanObjective;
		State.CompanionStep = Step;
		FItoClaim Wanted;
		Wanted.Owner = ItoClockBoss::BossOwner;
		Wanted.Sequence = "Cuckoo Clock final boss";
		Wanted.Mode = Mode;
		Wanted.Boss = "Cuckoo Clock";
		Wanted.Phase = ItoClockBoss::PhaseName(State.Phase);
		Wanted.Step = Step;
		Wanted.HumanRole = ItoLog::PlayerName(Player) + ": " + HumanObjective;
		Wanted.CompanionRole = ItoLog::PlayerName(Player.OtherPlayer);
		Wanted.Objective = Objective;
		Wanted.Completion = "the game's own end of the phase";
		Wanted.RecoveryContext = State.bRecover ? State.RecoverWhy : "the phase's own safe floor";
		Wanted.bHasSafeSpot = State.bHasSafe;
		Wanted.SafeSpot = State.Safe;
		Wanted.SafeRotation = Player.OtherPlayer.ActorRotation;
		Wanted.bRecoverNow = State.bRecover && State.bHasSafe;
		ItoAuthority::PostAs(Wanted, ItoLog::PlayerName(Player));
		ItoAssist::NoteActivity(Step);
	}

	void Approach(AHazePlayerCharacter Companion, FString Purpose, FVector Destination, float Arrive = 60.f)
	{
		ItoCompanionMove::MoveToward(ItoClockBoss::BossOwner, Purpose, Destination, ItoClockBoss::FlatDistance(Destination, Companion.ActorLocation) > 450.f, Arrive);
	}

	void Stay(FString Why)
	{
		ItoCompanionMove::Release(ItoClockBoss::BossOwner, Why);
	}

	void Recover(UItoClockBossState State, FString Why)
	{
		if (!State.bHasSafe || ItoClockBoss::Now() - State.RecoveredAt < ItoClockBoss::RecoverInterval)
			return;
		State.RecoveredAt = ItoClockBoss::Now();
		State.bRecover = true;
		State.RecoverWhy = Why;
		State.Recoveries += 1;
		ItoClockBoss::NoteBoss(State, "recovery to " + ItoLog::Location(State.Safe) + ": " + Why);
	}

	bool HasFallen(AHazePlayerCharacter Companion, float StandZ, float Limit = 800.f) const
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Companion);
		return Movement != nullptr && !Movement.IsGrounded() && Companion.GetAttachParentActor() == nullptr && Movement.Velocity.Z < 0.f
			&& StandZ - Companion.ActorLocation.Z > Limit;
	}

	// ---- pendulums and falling smashers

	void TickPendulums(UItoClockBossState State, AHazePlayerCharacter Companion)
	{
		if (!State.bHasCentre && State.Smashers.Num() > 0)
		{
			FVector Sum = FVector::ZeroVector;
			for (AClockworkLastBossSmasher Smasher : State.Smashers)
				Sum += Smasher.ActorLocation;
			State.Centre = Sum / State.Smashers.Num();
			State.bHasCentre = true;
		}
		if (ItoClockBoss::IsGrounded(Player))
			State.FloorZ = Player.ActorLocation.Z;
		else if (State.FloorZ == 0.f)
			State.FloorZ = Companion.ActorLocation.Z;
		if (ItoClockBoss::Now() - State.GoalAt > ItoClockBoss::GoalInterval)
		{
			State.GoalAt = ItoClockBoss::Now();
			ChoosePendulumSpot(State, Companion);
		}
		if (HasFallen(Companion, State.FloorZ))
			Recover(State, "it fell from the arena");
		Claim(State, EItoCompanionMode::BossSequence, "Dodging: pendulums and smashers", "dodge the pendulums and the falling smashers",
			"stand on a tile no pendulum or smasher reaches");
		if (State.bHasGoal)
			Approach(Companion, "keeping clear of the pendulums", State.Goal);
		else
			Stay("no tile is better than this one");
	}

	void ChoosePendulumSpot(UItoClockBossState State, AHazePlayerCharacter Companion)
	{
		TArray<FVector> Spots;
		Spots.Add(State.Centre);
		Spots.Add(Companion.ActorLocation);
		for (AClockworkLastBossSmasher Smasher : State.Smashers)
		{
			if (System::IsValid(Smasher))
				Spots.Add(Smasher.ActorLocation);
		}
		float Best = State.bHasGoal ? GoalCost(State, Companion) - 250.f : BIG_NUMBER;
		float SafeBest = BIG_NUMBER;
		for (FVector Candidate : Spots)
		{
			const FVector Level = FVector(Candidate.X, Candidate.Y, State.FloorZ);
			FVector Floor;
			if (!ItoClockBoss::FloorAt(Companion, Level, 250.f, 300.f, Floor))
				continue;
			float Cost = ItoClockBoss::PendulumCost(State, Floor, Companion, Player);
			const float FromHuman = Cost - ItoClockBoss::FlatDistance(Floor, Companion.ActorLocation) + ItoClockBoss::FlatDistance(Floor, Player.ActorLocation);
			if (FromHuman < SafeBest)
			{
				SafeBest = FromHuman;
				State.Safe = Floor;
				State.bHasSafe = true;
			}
			if (Cost >= Best)
				continue;
			if (!ItoClockBoss::WayHasFloor(Companion, Companion.ActorLocation, Floor))
				Cost += 5000.f;
			if (Cost >= Best)
				continue;
			Best = Cost;
			State.Goal = Floor;
			State.bHasGoal = true;
		}
	}

	float GoalCost(UItoClockBossState State, AHazePlayerCharacter Companion)
	{
		FVector Floor;
		if (!ItoClockBoss::FloorAt(Companion, State.Goal, 250.f, 300.f, Floor))
			return BIG_NUMBER;
		return ItoClockBoss::PendulumCost(State, Floor, Companion, Player);
	}

	// ---- rewind smasher

	void TickSmashers(UItoClockBossState State, AHazePlayerCharacter Companion)
	{
		if (ItoClockBoss::Now() - State.BombsReadAt > ItoClockBoss::GoalInterval)
		{
			State.BombsReadAt = ItoClockBoss::Now();
			TArray<AActor> Found;
			Gameplay::GetAllActorsOfClass(AClockworkLastBossRecordBomb::StaticClass(), Found);
			State.Bombs.Empty();
			for (AActor Actor : Found)
				State.Bombs.Add(Cast<AClockworkLastBossRecordBomb>(Actor));
		}
		if (ItoClockBoss::IsGrounded(Player))
			State.FloorZ = Player.ActorLocation.Z;
		ReadArena(State, Companion);
		if (HasFallen(Companion, State.FloorZ))
			Recover(State, "it fell from the arena");
		const int Left = ItoClockBoss::ClocksLeft(State);
		State.Progress = "" + Left + " of " + State.Crusher.ClockFaceArray.Num() + " clocks left";
		AClockworkLastBossRecordBomb Mine = ItoClockBoss::BombOf(State, Companion);
		const bool bRuns = Mine != nullptr && Mine.ItoIsFollowing();
		if (bRuns && !State.bLoopRuns)
			StartLoop(State);
		State.bLoopRuns = bRuns;
		NoteMarked(State, Left);
		const FString Task = "lead your smasher onto a clock";
		if (Companion.GetAttachParentActor() != nullptr || IsPlayerDead(Companion))
		{
			Claim(State, EItoCompanionMode::BossSequence, "Rewinding", Task, "time rewinds both characters to the start of the loop");
			Stay("time rewinds");
			return;
		}
		const float Within = bRuns ? 0.8f : ItoClockBoss::EscapeTime;
		const bool bOwnUrgent = ItoClockBoss::UnderBomb(State, Companion.ActorLocation, ItoClockBoss::BombMargin, Within);
		if (bOwnUrgent)
		{
			Claim(State, EItoCompanionMode::BossSequence, "Leaving the smasher's shadow", Task, "get out from under a locked smasher");
			Approach(Companion, "out of the smasher's shadow", EscapeSpot(State, Companion), 30.f);
			return;
		}
		if (!bRuns)
		{
			Claim(State, EItoCompanionMode::BossSequence, "Clear of the smashers", Task, "wait for the smash and the rewind");
			Stay("clear of the smashers");
			return;
		}
		ChooseClock(State, Companion);
		if (State.Clock == nullptr)
		{
			Claim(State, EItoCompanionMode::BossSequence, "Leaving the last clock to you", Task, "stay safe while the human marks the last clock");
			Approach(Companion, "waiting in the middle", State.Centre, 200.f);
			return;
		}
		Claim(State, EItoCompanionMode::BossSequence, "Marking " + State.Clock.Name.ToString(), Task, "stand at its own clock until the smasher locks on it");
		Approach(Companion, "to the clock " + State.Clock.Name.ToString(), ClockStand(State, Companion, State.Clock), 30.f);
	}

	void ReadArena(UItoClockBossState State, AHazePlayerCharacter Companion)
	{
		FVector Sum = FVector::ZeroVector;
		int Count = 0;
		for (AClockworkLastBossRecordCrusherClockFace Face : State.Crusher.ClockFaceArray)
		{
			if (!System::IsValid(Face))
				continue;
			Sum += ItoClockBoss::ClockSpot(Face);
			Count += 1;
		}
		if (Count == 0)
			return;
		State.Centre = Sum / Count;
		State.Centre.Z = State.FloorZ;
		FVector Floor;
		if (ItoClockBoss::FloorAt(Companion, State.Centre, 300.f, 400.f, Floor))
		{
			State.Safe = Floor;
			State.bHasSafe = true;
		}
	}

	void StartLoop(UItoClockBossState State)
	{
		if (System::IsValid(State.Clock) && !State.Clock.bClockIsDestroyed)
		{
			State.FailedClocks.Add(State.Clock);
			ItoClockBoss::NoteBoss(State, State.Clock.Name.ToString() + " was not marked in the last loop; another clock is preferred");
		}
		State.Clock = nullptr;
	}

	void NoteMarked(UItoClockBossState State, int Left)
	{
		if (!System::IsValid(State.Clock) || !State.Clock.bClockIsDestroyed)
			return;
		State.Marked += 1;
		ItoAuthority::Confirm("the companion's smasher marked " + State.Clock.Name.ToString() + ", " + Left + " left");
		ItoClockBoss::NoteBoss(State, State.Clock.Name.ToString() + " marked by the original smasher, " + Left + " clock(s) left");
		State.Clock = nullptr;
	}

	void ChooseClock(UItoClockBossState State, AHazePlayerCharacter Companion)
	{
		AClockworkLastBossRecordCrusherClockFace Theirs = ItoClockBoss::HumanClock(State, Player);
		AClockworkLastBossRecordCrusherClockFace Best;
		float BestCost = BIG_NUMBER;
		for (AClockworkLastBossRecordCrusherClockFace Face : State.Crusher.ClockFaceArray)
		{
			if (!System::IsValid(Face) || Face.bClockIsDestroyed)
				continue;
			float Cost = ItoClockBoss::FlatDistance(ItoClockBoss::ClockSpot(Face), Companion.ActorLocation);
			if (Face == Theirs)
				Cost += ItoClockBoss::HumanClockCost;
			if (Face == State.Clock)
				Cost -= 600.f;
			for (AClockworkLastBossRecordCrusherClockFace Failed : State.FailedClocks)
			{
				if (Failed == Face)
					Cost += ItoClockBoss::FailedClockCost;
			}
			if (Cost >= BestCost)
				continue;
			BestCost = Cost;
			Best = Face;
		}
		if (Best == Theirs && ItoClockBoss::ClocksLeft(State) == 1)
			Best = nullptr;
		if (Best == State.Clock)
			return;
		State.Clock = Best;
		if (Best != nullptr)
			ItoClockBoss::NoteBoss(State, ItoLog::PlayerName(Companion) + " takes " + Best.Name.ToString() + "; the human's clock is " + ItoClockBoss::ActorName(Theirs));
	}

	// The floor closest to the clock: the clock itself can hang past the arena's edge.
	FVector ClockStand(UItoClockBossState State, AHazePlayerCharacter Companion, AClockworkLastBossRecordCrusherClockFace Face)
	{
		FVector Spot = ItoClockBoss::ClockSpot(Face);
		Spot.Z = State.FloorZ;
		const FVector Inward = ItoClockBoss::FlatDirection(Spot, State.Centre);
		FVector Floor;
		for (int Step = 0; Step < 12; ++Step)
		{
			if (ItoClockBoss::FloorAt(Companion, Spot + Inward * (Step * 100.f), 300.f, 400.f, Floor))
				return Floor;
		}
		return Companion.ActorLocation;
	}

	FVector EscapeSpot(UItoClockBossState State, AHazePlayerCharacter Companion)
	{
		FVector Best = State.Centre;
		const FVector Forward = FVector::ForwardVector;
		float BestCost = BIG_NUMBER;
		for (int Ring = 1; Ring <= 3; ++Ring)
		{
			for (int Index = 0; Index < 12; ++Index)
			{
				const FVector Direction = Forward.RotateAngleAxis(Index * 30.f, FVector::UpVector);
				const FVector Spot = Companion.ActorLocation + Direction * (Ring * 350.f);
				FVector Floor;
				if (!ItoClockBoss::FloorAt(Companion, Spot, 200.f, 300.f, Floor) || !ItoClockBoss::WayHasFloor(Companion, Companion.ActorLocation, Floor))
					continue;
				float Cost = Ring * 350.f + ItoClockBoss::FlatDistance(Floor, State.Centre) * 0.05f;
				if (ItoClockBoss::UnderBomb(State, Floor, ItoClockBoss::BombMargin, 5.f))
					Cost += ItoClockBoss::Forbidden;
				if (Cost >= BestCost)
					continue;
				BestCost = Cost;
				Best = Floor;
			}
		}
		return Best;
	}

	// ---- explosion: the human May crosses what the companion Cody rebuilds

	void WatchCrossing(UItoClockBossState State)
	{
		if (System::IsValid(State.Explosion) && State.Explosion.bScrubEnabled)
		{
			State.bCrossing = true;
			return;
		}
		if (!State.bCrossing)
			return;
		if (ItoClockBoss::AtLastPlatform(State))
		{
			ItoAuthority::Confirm("May left the last platform and the original final explosion started");
			ItoClockBoss::NoteBoss(State, "crossing completed by the original final explosion");
		}
		ForgetCrossing(State);
	}

	void HandMayOver(UItoClockBossState State)
	{
		const FString Refusal = ItoControl::SwitchRefusal(Player);
		const FString Objective = Refusal.IsEmpty() ? "switch to May" : "waiting: " + Refusal;
		Claim(State, EItoCompanionMode::BossSequence, "Handing May over", "May crosses; you take her at the first safe moment", Objective);
		if (!Refusal.IsEmpty())
			return;
		State.HandOvers += 1;
		ItoClockBoss::NoteBoss(State, "the crossing is May's: control goes from Cody to May");
		ItoControl::RequestSwitch(Player);
	}

	void NoteMay(UItoClockBossState State, AHazePlayerCharacter May)
	{
		const float At = ItoClockBoss::Now();
		if (IsPlayerDead(May))
		{
			if (!State.bMayDead)
				NoteMayDeath(State);
			State.AirSince = At;
			return;
		}
		State.bMayDead = false;
		if (!ItoClockBoss::IsGrounded(May))
		{
			State.Landing = nullptr;
			if (State.AirSince < 0.f)
				State.AirSince = At;
			return;
		}
		State.AirSince = -1.f;
		AClockworkLastBossExplosionDebris Stand = ItoClockBoss::DebrisUnder(May);
		if (Stand == nullptr || Stand == State.LastDebris)
		{
			State.Landing = nullptr;
			return;
		}
		if (Stand != State.Landing)
		{
			State.Landing = Stand;
			State.LandingAt = At;
		}
		if (State.LastDebris == nullptr || At - State.LandingAt >= ItoClockBoss::LandingTime)
			ConfirmLanding(State, Stand);
	}

	void NoteMayDeath(UItoClockBossState State)
	{
		AClockworkLastBossExplosionDebris Respawn = ItoClockBoss::RespawnDebris(State);
		State.bMayDead = true;
		State.Landing = nullptr;
		State.ReadyFrom = -1;
		ItoClockBoss::NoteBoss(State, "May died after " + ItoClockBoss::ActorName(State.LastDebris) + "; her checkpoint is on " + ItoClockBoss::ActorName(Respawn));
		State.LastDebris = Respawn;
	}

	void ConfirmLanding(UItoClockBossState State, AClockworkLastBossExplosionDebris Stand)
	{
		State.LastDebris = Stand;
		State.Landing = nullptr;
		State.ReadyFrom = -1;
		State.Progress = "May stands on " + Stand.Name.ToString();
		ItoAuthority::Confirm("May landed on " + Stand.Name.ToString());
		ItoClockBoss::NoteBoss(State, "May landed on " + Stand.Name.ToString() + " at time " + ItoClockBoss::Percent(State.TimePoint) + "; " + ItoClockBoss::DescribeStep(State));
	}

	void TickRebuild(UItoClockBossState State)
	{
		if (!System::IsValid(State.Explosion) || State.Debris.Num() == 0)
			return;
		UTimeControlActorComponent Timeline = State.Explosion.TimeComp;
		State.bHandedOver = true;
		if (!State.bDrivesTime)
		{
			State.bDrivesTime = true;
			State.bDrifts = Timeline.bAddConstantProgression;
		}
		// The original creeps time forward while it is held, which would carry the prepared platform out of reach.
		Timeline.bAddConstantProgression = false;
		MeasureTime(State, Timeline.GetPointInTime());
		NoteMay(State, Player);
		SteerTime(State, Timeline.TimeControlDeceleration);
		if (Timeline.ForcedPlayerAction != State.Drive)
			Timeline.ForcedPlayerAction = State.Drive;
		NoteReady(State);
		const FString Task = ItoClockBoss::AtLastPlatform(State) ? "jump down to the clock's frame once time is at its end" : "jump to " + ItoClockBoss::NextName(State);
		const FString Objective = ItoClockBoss::IsTimeStill(State) ? "hold time for the jump" : "bring the next platform within a jump";
		Claim(State, EItoCompanionMode::BossSequence, "Crossing " + ItoClockBoss::DescribeStep(State), Task, Objective);
	}

	void MeasureTime(UItoClockBossState State, float Point)
	{
		const float At = ItoClockBoss::Now();
		const float Elapsed = At - State.TimeAt;
		State.TimeSpeed = Elapsed > 0.f && Elapsed < 1.f ? (Point - State.TimePoint) / Elapsed : 0.f;
		State.TimePoint = Point;
		State.TimeAt = At;
	}

	bool MayRides(UItoClockBossState State) const
	{
		if (State.bMayDead || State.Landing != nullptr)
			return false;
		if (State.AirSince < 0.f)
			return true;
		return State.Drive != ETimeControlPlayerAction::Nothing && ItoClockBoss::Now() - State.AirSince < ItoClockBoss::AirGrace;
	}

	// Time coasts after it is let go, so it is let go early enough to stop at the target.
	void SteerTime(UItoClockBossState State, float Braking)
	{
		const float Target = ItoClockBoss::TimeFrom(ItoClockBoss::IndexOf(State.LastDebris));
		const float Coast = State.TimeSpeed * FMath::Abs(State.TimeSpeed) / (2.f * FMath::Max(Braking, 0.1f));
		const float Stop = Target < 1.f ? State.TimePoint + Coast : State.TimePoint;
		if (Target < 0.f || !MayRides(State))
			State.Drive = ETimeControlPlayerAction::Nothing;
		else if (State.Drive == ETimeControlPlayerAction::ProgressTime && Stop >= Target)
			State.Drive = ETimeControlPlayerAction::Nothing;
		else if (State.Drive == ETimeControlPlayerAction::ReverseTime && Stop <= Target)
			State.Drive = ETimeControlPlayerAction::Nothing;
		else if (State.Drive == ETimeControlPlayerAction::Nothing && FMath::Abs(Target - State.TimePoint) > ItoClockBoss::TimeSlack && FMath::Abs(State.TimeSpeed) < ItoClockBoss::StillTime)
			State.Drive = Target > State.TimePoint ? ETimeControlPlayerAction::ProgressTime : ETimeControlPlayerAction::ReverseTime;
	}

	void NoteReady(UItoClockBossState State)
	{
		const int From = ItoClockBoss::IndexOf(State.LastDebris);
		if (State.ReadyFrom == From || !ItoClockBoss::IsTimeStill(State))
			return;
		State.ReadyFrom = From;
		ItoClockBoss::NoteBoss(State, ItoClockBoss::DescribeStep(State) + " is ready: time held at " + ItoClockBoss::Percent(State.TimePoint) + ", " + ItoClockBoss::DescribeGap(State));
	}

	// ---- explosion after the human took Cody back: the companion May crosses what the human rebuilds

	void TickCrossing(UItoClockBossState State, AHazePlayerCharacter May, float DeltaTime)
	{
		if (System::IsValid(State.Explosion))
			MeasureTime(State, State.Explosion.TimeComp.GetPointInTime());
		NoteMay(State, May);
		const FString Where = ItoClockBoss::NextName(State);
		const FString Task = "move time to " + ItoClockBoss::Percent(ItoClockBoss::TimeFrom(ItoClockBoss::IndexOf(State.LastDebris))) + " and hold it, or switch to May and cross yourself";
		FVector Goal;
		if (State.bMayDead || !ItoClockBoss::NextSpot(State, Goal))
		{
			Claim(State, EItoCompanionMode::BossSequence, "Holding on", Task, "wait for the sequence to go on");
			Stay("nothing to jump to");
			return;
		}
		State.NextSpeed = DeltaTime > 0.f ? Goal.Distance(State.NextSeenAt) / DeltaTime : 10000.f;
		State.NextSeenAt = Goal;
		Claim(State, EItoCompanionMode::BossSequence, "Crossing to " + Where, Task, "jump once the next platform is in reach and steady");
		if (!ItoClockBoss::IsGrounded(May) || FloorAhead(May, Goal, 150.f))
		{
			Approach(May, "toward " + Where, Goal, 20.f);
			return;
		}
		const bool bReach = ItoClockBoss::AtLastPlatform(State) ? ItoClockBoss::IsTimeStill(State) : ItoClockBoss::IsJumpable(May.ActorLocation, Goal);
		if (!bReach || State.NextSpeed >= ItoClockBoss::SteadySpeed)
		{
			Stay("the next platform is out of reach");
			return;
		}
		Approach(May, "jumping to " + Where, Goal, 20.f);
		ItoCompanionMove::Jump(ItoClockBoss::BossOwner, true, Where + " is " + int(ItoClockBoss::FlatDistance(May.ActorLocation, Goal)) + " uu away, steady");
	}

	bool FloorAhead(AHazePlayerCharacter Walker, FVector Goal, float Distance)
	{
		const FVector Direction = ItoClockBoss::FlatDirection(Walker.ActorLocation, Goal);
		FVector Floor;
		return ItoClockBoss::FloorAt(Walker, Walker.ActorLocation + Direction * Distance, 120.f, 200.f, Floor);
	}

	// ---- the final run: lane, rail and the original ending trigger of each character

	// The level plays an ending sequence for whoever enters an ending trigger, and the chapter's own ending once both are over.
	void WatchRun(UItoClockBossState State, AHazePlayerCharacter Companion)
	{
		WatchEnding(State, Player.GetActiveLevelSequenceActor());
		WatchEnding(State, Companion.GetActiveLevelSequenceActor());
		ConfirmEnding(State, Player);
		ConfirmEnding(State, Companion);
	}

	void WatchEnding(UItoClockBossState State, AHazeLevelSequenceActor Sequence)
	{
		if (Sequence == nullptr)
			return;
		const FString Title = Sequence.Name.ToString();
		if (Title.Contains("MayEndingPlatform"))
			BeginEnding(State, Game::GetMay(), Sequence);
		else if (Title.Contains("CodyEndingPlatform"))
			BeginEnding(State, Game::GetCody(), Sequence);
		else if (Title.Contains("LandAfterExplosion"))
			ForgetRun(State);
		else if (Title.Contains("UpperTower_EndingRewind") && !State.bFinished)
		{
			State.bFinished = true;
			State.RunStep = EItoSprintStep::Completed;
			ItoAuthority::Confirm("both characters ended the final run; the game plays the chapter's ending");
			ItoClockBoss::NoteBoss(State, "chapter ending started by the game: " + Title);
		}
	}

	void BeginEnding(UItoClockBossState State, AHazePlayerCharacter Star, AHazeLevelSequenceActor Sequence)
	{
		ItoInteractiveSequence::PostSolo(Sequence, Star);
		if (ItoClockBoss::EndingAt(State, Star) >= 0.f)
			return;
		if (Star.IsMay())
			State.MayEndingAt = ItoClockBoss::Now();
		else
			State.CodyEndingAt = ItoClockBoss::Now();
		ItoClockBoss::NoteBoss(State, "final interaction requested: " + ItoLog::PlayerName(Star) + " entered its original ending trigger");
	}

	void ConfirmEnding(UItoClockBossState State, AHazePlayerCharacter Star)
	{
		const float At = ItoClockBoss::EndingAt(State, Star);
		if (At < 0.f || ItoClockBoss::HasEnded(State, Star) || Star.bIsControlledByCutscene || ItoClockBoss::Now() - At < ItoClockBoss::EndingLength)
			return;
		if (Star.IsMay())
			State.bMayEnded = true;
		else
			State.bCodyEnded = true;
		State.Progress = ItoLog::PlayerName(Star) + " reached its partner";
		ItoAuthority::Confirm(ItoLog::PlayerName(Star) + " ended the final run");
		ItoClockBoss::NoteBoss(State, "final interaction confirmed: the original ending of " + ItoLog::PlayerName(Star) + " is over");
	}

	void ForgetRun(UItoClockBossState State)
	{
		State.RunStartedAt = -1.f;
		State.Runner = nullptr;
		State.Rail = nullptr;
		State.MayEndingAt = -1.f;
		State.CodyEndingAt = -1.f;
		State.bMayEnded = false;
		State.bCodyEnded = false;
		State.bFinished = false;
		State.bPlacing = false;
	}

	void TrackRunner(UItoClockBossState State, AHazePlayerCharacter Companion)
	{
		if (State.RunStartedAt < 0.f)
			State.RunStartedAt = ItoClockBoss::Now();
		if (State.Runner != Companion)
		{
			State.Runner = Companion;
			State.Rail = nullptr;
			State.RunStep = EItoSprintStep::Sprinting;
			State.StepAt = ItoClockBoss::Now();
			State.bRailed = false;
			State.GrappleAt = -100.f;
			State.GrappleTries = 0;
			State.BestLane = 0.f;
			State.LaneProgressAt = ItoClockBoss::Now();
			State.bPlacing = false;
			State.bPlacedOnLane = false;
			State.bHasSafe = false;
			State.FailedSpots.Empty();
			State.RunFailures = 0;
			State.LastResorts = 0;
		}
		if (!System::IsValid(State.Rail))
			State.Rail = RailThrough(State, ItoClockBoss::EndingTriggerOf(State, Companion));
	}

	AClockworkLastBossPointOfInterestOnSpline LaneOf(UItoClockBossState State, AHazePlayerCharacter Runner) const
	{
		for (AClockworkLastBossPointOfInterestOnSpline Lane : State.Lanes)
		{
			if (System::IsValid(Lane) && Lane.SplineComp != nullptr && Lane.Player == Runner)
				return Lane;
		}
		return nullptr;
	}

	AGrindspline RailThrough(UItoClockBossState State, AActor Ending) const
	{
		AGrindspline Best;
		if (!System::IsValid(Ending))
			return Best;
		float BestDistance = 600.f;
		for (AGrindspline Rail : State.Rails)
		{
			if (!System::IsValid(Rail) || !Rail.bGrindingAllowed)
				continue;
			const float Distance = ItoClockBoss::FlatDistance(ItoClockBoss::EndingPoint(Rail, Ending), Ending.ActorLocation);
			if (Distance >= BestDistance)
				continue;
			BestDistance = Distance;
			Best = Rail;
		}
		return Best;
	}

	EItoSprintStep RunnerStep(UItoClockBossState State, AHazePlayerCharacter Companion) const
	{
		if (State.bFinished)
			return EItoSprintStep::Completed;
		if (ItoClockBoss::HasEnded(State, Companion))
			return EItoSprintStep::WaitingForPartner;
		const float At = ItoClockBoss::EndingAt(State, Companion);
		if (At >= 0.f)
		{
			const bool bLands = Companion.bIsControlledByCutscene || ItoClockBoss::Now() - At < ItoClockBoss::EndingStart;
			return bLands ? EItoSprintStep::Landing : EItoSprintStep::FinalInteraction;
		}
		AActor Ending = ItoClockBoss::EndingTriggerOf(State, Companion);
		if (!System::IsValid(State.Rail) || !System::IsValid(Ending))
			return EItoSprintStep::Sprinting;
		if (ItoClockBoss::IsOnRail(Companion))
		{
			const float OnRail = State.Rail.Spline.GetDistanceAlongSplineAtWorldLocation(Companion.ActorLocation);
			const bool bPast = OnRail > ItoClockBoss::EndingAlong(State.Rail, Ending) + ItoClockBoss::EndingDepth;
			return bPast ? EItoSprintStep::RailExit : EItoSprintStep::Grinding;
		}
		if (State.bRailed)
			return EItoSprintStep::RailExit;
		const float SinceGrapple = ItoClockBoss::Now() - State.GrappleAt;
		if (SinceGrapple < ItoClockBoss::GrappleGrace || (ItoClockBoss::IsGrappling(Companion) && SinceGrapple < ItoClockBoss::GrappleTimeout))
			return EItoSprintStep::Grappling;
		AClockworkLastBossPointOfInterestOnSpline Lane = LaneOf(State, Companion);
		if (Lane == nullptr)
			return EItoSprintStep::Sprinting;
		const float Along = Lane.SplineComp.GetDistanceAlongSplineAtWorldLocation(Companion.ActorLocation);
		const float Entry = Lane.SplineComp.GetDistanceAlongSplineAtWorldLocation(ItoClockBoss::RailStart(State.Rail));
		return Along > Entry - ItoClockBoss::RailReach ? EItoSprintStep::ApproachingRail : EItoSprintStep::Sprinting;
	}

	void ChangeRunStep(UItoClockBossState State, EItoSprintStep Step)
	{
		ItoClockBoss::NoteBoss(State, "run: " + ItoClockBoss::RunStepName(State.RunStep) + " -> " + ItoClockBoss::RunStepName(Step));
		State.RunStep = Step;
		State.StepAt = ItoClockBoss::Now();
		if (Step != EItoSprintStep::Grinding)
			return;
		State.bRailed = true;
		State.GrappleTries = 0;
		State.Progress = "companion on its rail";
		ItoAuthority::Confirm("the original grind took the companion on " + State.Rail.Name.ToString());
	}

	void TickSprint(UItoClockBossState State, AHazePlayerCharacter Companion)
	{
		TrackRunner(State, Companion);
		const EItoSprintStep Step = RunnerStep(State, Companion);
		if (Step != State.RunStep)
			ChangeRunStep(State, Step);
		KeepPlacing(State, Companion);
		const bool bHumanEnded = ItoClockBoss::EndingAt(State, Player) >= 0.f;
		const FString Task = bHumanEnded ? "wait beside your partner" : "sprint, grapple your rail with RB and reach your partner";
		Claim(State, EItoCompanionMode::BossSequence, ItoClockBoss::RunStepName(Step), Task, "reach its own original ending trigger");
		if (State.bPlacing)
		{
			Stay("being placed on its way");
			return;
		}
		if (State.bFinished || ItoClockBoss::EndingAt(State, Companion) >= 0.f)
		{
			Stay("its run is over");
			return;
		}
		if (Step == EItoSprintStep::Grinding || Step == EItoSprintStep::Grappling)
		{
			State.LaneProgressAt = ItoClockBoss::Now();
			Stay("on the rail");
			return;
		}
		if (NeedsLastResort(State))
		{
			PlaceInEnding(State, Companion);
			return;
		}
		RunLane(State, Companion, Step);
	}

	void RunLane(UItoClockBossState State, AHazePlayerCharacter Companion, EItoSprintStep Step)
	{
		AClockworkLastBossPointOfInterestOnSpline Lane = LaneOf(State, Companion);
		if (Lane == nullptr || !System::IsValid(State.Rail))
		{
			Stay("its lane is not loaded");
			return;
		}
		UHazeSplineComponent Spline = Lane.SplineComp;
		const FVector Start = ItoClockBoss::RailStart(State.Rail);
		const float Entry = Spline.GetDistanceAlongSplineAtWorldLocation(Start);
		if (Step == EItoSprintStep::RailExit)
		{
			Stay("off the rail");
			if (ItoClockBoss::Now() - State.StepAt > ItoClockBoss::RailExitWait)
				RecoverRunner(State, Companion, Spline, Entry, "it left the rail without its original ending");
			return;
		}
		const bool bGrounded = ItoClockBoss::IsGrounded(Companion);
		const float Along = Spline.GetDistanceAlongSplineAtWorldLocation(Companion.ActorLocation);
		if (bGrounded && Along > State.BestLane + 50.f)
		{
			State.BestLane = Along;
			State.LaneProgressAt = ItoClockBoss::Now();
		}
		if (HasFallen(Companion, Start.Z, ItoClockBoss::RunFall))
		{
			RecoverRunner(State, Companion, Spline, Entry, "it fell from its lane");
			return;
		}
		if (Along > Entry + ItoClockBoss::RailPassed)
		{
			RecoverRunner(State, Companion, Spline, Entry, "it is past the start of its rail");
			return;
		}
		if (State.GrappleTries >= ItoClockBoss::GrappleLimit || ItoClockBoss::Now() - State.LaneProgressAt > ItoClockBoss::LaneStall)
		{
			const FString Why = State.GrappleTries > 0 ? "the original grapple did not take it" : "no progress on its lane";
			RecoverRunner(State, Companion, Spline, Entry, Why);
			return;
		}
		if (Step == EItoSprintStep::ApproachingRail && ItoClockBoss::Now() - State.GrappleAt > ItoClockBoss::GrappleRetry)
		{
			TakeRail(State, Companion);
			return;
		}
		const FVector Ahead = Spline.GetLocationAtDistanceAlongSpline(FMath::Min(Along + ItoClockBoss::LaneAhead, Entry), ESplineCoordinateSpace::World);
		const bool bFloor = !bGrounded || FloorAhead(Companion, Ahead, 220.f);
		if (!bFloor && Step == EItoSprintStep::ApproachingRail)
		{
			Stay("at the end of its lane");
			return;
		}
		ItoCompanionMove::MoveToward(ItoClockBoss::BossOwner, "sprinting its lane", Ahead, true, 40.f);
		if (!bFloor)
			ItoCompanionMove::Jump(ItoClockBoss::BossOwner, true, "a gap in the lane at " + int(Along) + " uu");
	}

	void TakeRail(UItoClockBossState State, AHazePlayerCharacter Companion)
	{
		Stay("grappling its rail");
		State.GrappleAt = ItoClockBoss::Now();
		State.GrappleTries += 1;
		const float Nearest = State.Rail.Spline.GetDistanceAlongSplineAtWorldLocation(Companion.ActorLocation);
		const float Ending = ItoClockBoss::EndingAlong(State.Rail, ItoClockBoss::EndingTriggerOf(State, Companion));
		const float Point = ItoClockBoss::GrapplePoint(Nearest, Ending);
		ForceGrappleToDistanceAlongGrindSpline(Companion, State.Rail, Point);
		ItoClockBoss::NoteBoss(State, ItoLog::PlayerName(Companion) + " grapples " + State.Rail.Name.ToString() + " at " + int(Point) + " uu, try " + State.GrappleTries);
	}

	// ---- recovery of the final run

	bool HasMargin(AHazePlayerCharacter Companion, FVector Spot)
	{
		const FVector Forward = FVector::ForwardVector;
		FVector Floor;
		for (int Index = 0; Index < 4; ++Index)
		{
			const FVector Side = Forward.RotateAngleAxis(Index * 90.f, FVector::UpVector);
			if (!ItoClockBoss::FloorAt(Companion, Spot + Side * 120.f, 60.f, 60.f, Floor))
				return false;
		}
		return true;
	}

	bool IsRunSpot(UItoClockBossState State, AHazePlayerCharacter Companion, FVector OnLane, FVector& OutSpot)
	{
		if (!ItoClockBoss::FloorAt(Companion, OnLane, 400.f, 900.f, OutSpot) || !HasMargin(Companion, OutSpot))
			return false;
		for (FVector Failed : State.FailedSpots)
		{
			if (Failed.Distance(OutSpot) < 100.f)
				return false;
		}
		FHitResult Blocked;
		return !ItoRecall::CapsuleBlocked(Companion, OutSpot, FVector::UpVector, Blocked);
	}

	// Forward past the gap that failed first, then back; never beyond the rail's start.
	float FindRunSpot(UItoClockBossState State, AHazePlayerCharacter Companion, UHazeSplineComponent Spline, float Entry, FVector& OutSpot)
	{
		const float From = FMath::Min(State.BestLane, Entry);
		for (int Index = 1; Index <= 16; ++Index)
		{
			const float Offset = Index <= 8 ? Index * 250.f : (8 - Index) * 250.f;
			const float Along = From + Offset;
			if (Along < 0.f || Along > Entry)
				continue;
			if (IsRunSpot(State, Companion, Spline.GetLocationAtDistanceAlongSpline(Along, ESplineCoordinateSpace::World), OutSpot))
				return Along;
		}
		return -1.f;
	}

	void RecoverRunner(UItoClockBossState State, AHazePlayerCharacter Companion, UHazeSplineComponent Spline, float Entry, FString Why)
	{
		if (ItoClockBoss::IsOnRail(Companion) || ItoClockBoss::Now() - State.RecoveredAt < ItoClockBoss::RecoverInterval)
			return;
		if (State.bPlacedOnLane && State.BestLane < State.PlacedAlong + 300.f)
			State.FailedSpots.Add(State.Safe);
		FVector Spot;
		const float Along = FindRunSpot(State, Companion, Spline, Entry, Spot);
		if (Along < 0.f)
		{
			ItoLog::Limited("clockboss:nospot", 2.f, "ClockBoss", "no valid spot on the companion's lane (" + Why + ")");
			return;
		}
		State.RunFailures += 1;
		State.bPlacedOnLane = true;
		State.PlacedAlong = Along;
		State.BestLane = Along;
		StartPlacing(State, Spot, Why);
	}

	void StartPlacing(UItoClockBossState State, FVector Spot, FString Why)
	{
		State.Safe = Spot;
		State.bHasSafe = true;
		State.bPlacing = true;
		State.bRailed = false;
		State.GrappleAt = -100.f;
		State.GrappleTries = 0;
		Recover(State, Why);
	}

	// A request outlives the moments in which the companion may not be moved, and its spot never outlives the request.
	void KeepPlacing(UItoClockBossState State, AHazePlayerCharacter Companion)
	{
		if (!State.bPlacing)
			return;
		const bool bThere = Companion.ActorLocation.Distance(State.Safe) < ItoClockBoss::PlacedNear;
		if (!bThere && ItoClockBoss::EndingAt(State, Companion) < 0.f && ItoClockBoss::Now() - State.RecoveredAt < ItoClockBoss::PlaceTimeout)
		{
			State.bRecover = true;
			return;
		}
		State.bPlacing = false;
		State.bHasSafe = false;
		State.LaneProgressAt = ItoClockBoss::Now();
	}

	bool NeedsLastResort(UItoClockBossState State)
	{
		const float HumanAt = ItoClockBoss::EndingAt(State, Player);
		if (HumanAt < 0.f || State.LastResorts >= ItoClockBoss::MaxLastResorts)
			return false;
		const float At = ItoClockBoss::Now();
		return At - HumanAt > ItoClockBoss::PartnerWait || State.RunFailures >= 2 || At - State.RunStartedAt > ItoClockBoss::RunDeadline;
	}

	// The volume reaches far above the rail: inside it the level's own event takes the character before it can fall.
	void PlaceInEnding(UItoClockBossState State, AHazePlayerCharacter Companion)
	{
		AActor Ending = ItoClockBoss::EndingTriggerOf(State, Companion);
		if (!System::IsValid(State.Rail) || !System::IsValid(Ending) || ItoClockBoss::IsOnRail(Companion)
			|| ItoClockBoss::Now() - State.RecoveredAt < ItoClockBoss::RecoverInterval)
			return;
		const FVector Point = ItoClockBoss::EndingPoint(State.Rail, Ending);
		FHitResult Blocked;
		for (int Index = 1; Index <= 4; ++Index)
		{
			const FVector Spot = Point + FVector::UpVector * (Index * 300.f);
			if (ItoRecall::CapsuleBlocked(Companion, Spot, FVector::UpVector, Blocked))
				continue;
			State.LastResorts += 1;
			State.bPlacedOnLane = false;
			StartPlacing(State, Spot, "last resort: the human ended its run, the companion enters its own original ending trigger");
			return;
		}
	}
}
