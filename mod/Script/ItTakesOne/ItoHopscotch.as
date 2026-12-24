import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAuthority;
import ItTakesOne.ItoCompanionMove;
import Cake.LevelSpecific.Hopscotch.NumberCube;
import Cake.LevelSpecific.Hopscotch.CrushingNumberCubes;
import Cake.LevelSpecific.Hopscotch.FlippingBoardgamePlatform;
import Cake.LevelSpecific.Hopscotch.FlippingPlatform;
import Cake.LevelSpecific.Hopscotch.CardboardNumberCube;
import Vino.BouncePad.BouncePad;
import Vino.Movement.Components.MovementComponent;
import Vino.Movement.Grinding.UserGrindComponent;
import Vino.Movement.Grinding.GrindSpline;
import Vino.PlayerHealth.PlayerHealthStatics;
import Vino.Checkpoints.Volumes.DeathVolume;

enum EItoTraversalStep
{
	Idle,
	Hold,
	Release
}

enum EItoGrindStage
{
	NotStarted,
	Crossing,
	Failed,
	Respawned,
	Station,
	FinalReached,
	Confirmed
}

enum EItoCrossingEnd
{
	Crossed,
	Died,
	Station,
	Exit,
	Left
}

enum EItoMathStage
{
	WaitingForPick,
	NoBox,
	Walking,
	Standing
}

enum EItoPenStep
{
	Idle,
	Approach,
	Drawing,
	Release
}

class UItoHopscotchState : UObjectTickable
{
	EItoGrindStage GrindStage = EItoGrindStage::NotStarted;
	bool bCrossingFailed = false;
	FVector FailedAt;
	bool bRode = false;
	TArray<FString> Held;
	bool bClaimed = false;
	FString Sequence = "";
	bool bHasSafeSpot = false;
	FVector SafeSpot;
	FRotator SafeRotation;
	bool bHasHumanStable = false;
	FVector HumanStable;
	FRotator HumanStableRotation;
	bool bStableInHopscotch = false;
	float StableTime = 0.f;
	float AirTime = 0.f;
	TArray<AActor> Pieces;
	float PiecesAt = -100.f;
	FItoClaim Task;
	float TaskPosted = -100.f;
	FString TaskStep = "";
	FString WalkKey = "";
	float WalkStart = -100.f;
	float WalkBest = 0.f;
	float WalkProgressAt = -100.f;
	bool bWalkPlaced = false;
	bool bWalkMoving = false;
	float WalkJumpAt = -100.f;
	AActor PenActor;
};

namespace UItoHopscotchState
{
	UItoHopscotchState Get()
	{
		return Cast<UItoHopscotchState>(Game::GetSingleton(UItoHopscotchState::StaticClass()));
	}
};

// Hopscotch crossings where one player held a number, a button or an animal tile for the other: in solo the adapted mechanisms
// stay open for the human, and the companion waits on stable ground instead of copying the crossing. The rides and desks where
// the companion's part is done for it post a task here, so one owner holds the companion in Hopscotch.
namespace ItoHopscotch
{
	const FString Owner = "Hopscotch";
	const float ArrivalSettle = 1.f;
	const float TaskLapse = 1.f;
	// ProgressTrigger_Ropeway activates this only after GameplayTrigger_GrindSectionDone set GrindSectionCompleted (Hopscotch_BP);
	// its event prepares HomeWorkSection, which RopewayFinishedEvent then activates.
	const FString CoathangerRopeway = "/Game/Maps/PlayRoom/Hopscotch/Hopscotch_BP##Coathanger Ropeway";
	const FString HomeworkSection = "/Game/Maps/PlayRoom/Hopscotch/Hopscotch_Homework_BP##HomeWorkSection";
	const float RopewayPrepareLimit = 4.f;
	const float RopewayActivationLimit = 8.f;
	// HomeWorkSection starts the math challenge 2 s after activation.
	const float ClassroomStartLimit = 5.f;
	// Long enough to see the human's card turn before the companion's.
	const float MemoryTurnDelay = 0.6f;
	// The door needs both door levers (BP_HopscotchDungeonTimedPlatformsManager), so the companion trades its platform lever for one.
	const float DoorJoinRetry = 2.f;
	const float PumpApproach = 1500.f;
	// The human has settled on the cushion and is not just crossing it.
	const float PumpSettle = 0.4f;
	const float RaisedTolerance = 2.f;
	const float FlatPitch = 85.f;
	const float ConfirmLimit = 5.f;
	const float AirborneStart = 0.5f;
	const float PieceReach = 2500.f;
	const FString Gaps = "gaps between the pieces";
	const FString SpinnerFlight = "fidget spinner flight";
	const FString DeskOwner = "HopscotchDesk";
	// The desk walks are a few hundred uu: a companion that has not come 60 uu closer in 2.5 s, or has walked 7 s, is placed.
	const float DeskStall = 2.5f;
	const float DeskBudget = 7.f;
	const float DeskProgress = 60.f;
	const float BoxReach = 45.f;
	const float ParkReach = 90.f;
	const float MathDwell = 0.3f;
	const float MathRelease = 3.f;
	const float CardReach = 110.f;
	const float CardPressWait = 1.5f;
	const float CardGiveUp = 10.f;
	const float HandleReach = 90.f;
	// The drawing board's valves stand on the toy's frame 75-80 uu above the floor.
	const float StepUp = 45.f;
	const float JumpReach = 350.f;
	const float JumpStall = 0.6f;
	const float JumpRetry = 1.2f;
	const float PlaceSearch = 60.f;
	const float PenPressWait = 1.5f;
	const float PenStepDebounce = 0.5f;
	const float AttachConfirm = 2.f;

	// ANumberPlatform's own gate for each cube it raises.
	bool CubeRises(bool bShouldBeHidden, bool bVisibleWhileDeactivated, bool bSameNumber)
	{
		return bShouldBeHidden || (bVisibleWhileDeactivated && bSameNumber);
	}

	bool CubeRaised(bool bActive, float Offset, bool bCollision)
	{
		return bActive && Offset <= RaisedTolerance && bCollision;
	}

	bool ObstacleOpen(bool bActivated, float Remaining)
	{
		return bActivated && Remaining <= RaisedTolerance;
	}

	// LiftCube plays the crush timeline toward TargetLiftLocation, or back to the start for a reversed cube.
	bool CrushingOpen(ACrushingNumberCubes Cube)
	{
		if (Cube == nullptr)
			return false;
		FVector Lifted = Cube.TargetLiftLocation;
		if (Cube.bReversed)
			Lifted = Cube.CubeInitialLocation;
		return ObstacleOpen(Cube.bActivated, Cube.CubeMesh.RelativeLocation.Distance(Lifted));
	}

	// The board mesh lies on its side at rest; the flip turns it 90 degrees to lie flat.
	bool BoardTraversable(float Pitch)
	{
		return Pitch >= FlatPitch;
	}

	// Hopscotch_BP: only the second rider's route passes the cow trigger, whose handler opens the second station's exit rail.
	const FString StationArrivalTrigger = "Trigger_RemoveGrindFailSafe";
	const FString CowRideTrigger = "Trigger_RemoveCowBlockerAndEnableGrind";
	const FString SectionDoneTrigger = "GameplayTrigger_GrindSectionDone";
	const FString CowBlocker = "CowHoleBlocking";
	const FString ExitRail = "BP_GrindSpline6";
	const float StationReach = 1200.f;
	const int RideConfirmTicks = 20;
	const int OpenConfirmTicks = 50;
	const int RideTries = 2;
	// Kills the second route's rider until the first rider reaches the second station; solo has a single rider.
	const FString FailSafeVolume = "DeathVolume_GrindSectionFailSafe";
	const FString FirstRouteRail = "BP_GrindSpline4";
	const FString SecondRouteRail = "BP_GrindSpline5";
	const FString LoopRail = "BP_GrindSpline11";
	const float CurtainX = -2700.f;
	const float DeathReach = 40.f;

	int GrindRoute(int Current, FString Rail, float X)
	{
		if (Rail == FirstRouteRail)
			return 1;
		if (Rail == SecondRouteRail)
			return 2;
		if (Rail == LoopRail && X < CurtainX)
			return 2;
		return Current;
	}

	FString RouteName(int Route)
	{
		if (Route == 1)
			return "route 1 (toward the second station)";
		if (Route == 2)
			return "route 2 (past the cow)";
		return "no route yet";
	}

	bool CompletesSecondRoute(bool bHumanAtCow, bool bAtStation, bool bCowRideDone, bool bSent)
	{
		return bHumanAtCow && !bAtStation && bCowRideDone && !bSent;
	}

	FString RoleOfVolume(ADeathVolume Volume)
	{
		if (Volume.Name.ToString() == FailSafeVolume)
			return ", the co-op route fail-safe";
		return "";
	}

	// Enabled volumes by their real shape; disabled ones (no collision) by their bounds.
	FString DeathCause(AHazePlayerCharacter Player, FVector Location)
	{
		TArray<EObjectTypeQuery> Types;
		Types.Add(EObjectTypeQuery::WorldStatic);
		Types.Add(EObjectTypeQuery::WorldDynamic);
		TArray<AActor> Ignore;
		TArray<AActor> Found;
		System::SphereOverlapActors(Location + FVector(0.f, 0.f, DeathReach), DeathReach, Types, ADeathVolume::StaticClass(), Ignore, Found);
		for (AActor Actor : Found)
		{
			ADeathVolume Volume = Cast<ADeathVolume>(Actor);
			if (Volume != nullptr && Volume.bEnabled)
				return "inside " + ItoLog::Describe(Volume) + " (enabled, kills Cody " + ItoLog::YesNo(Volume.bKillsCody) + ", May " + ItoLog::YesNo(Volume.bKillsMay)
					+ RoleOfVolume(Volume) + ")";
		}
		TArray<AActor> All;
		Gameplay::GetAllActorsOfClass(ADeathVolume::StaticClass(), All);
		for (AActor Actor : All)
		{
			FVector Origin;
			FVector Extent;
			Actor.GetActorBounds(false, Origin, Extent);
			const FVector Gap = Location - Origin;
			ADeathVolume Volume = Cast<ADeathVolume>(Actor);
			if (Volume != nullptr && !Volume.bEnabled && FMath::Abs(Gap.X) <= Extent.X + DeathReach && FMath::Abs(Gap.Y) <= Extent.Y + DeathReach
				&& FMath::Abs(Gap.Z) <= Extent.Z + DeathReach)
				return "within the bounds of disabled " + ItoLog::Describe(Actor) + RoleOfVolume(Volume) + "; not a death volume kill (crush, fall or another handler)";
		}
		return "no death volume there (a fall, a crush or another handler)";
	}

	// EHopScotchNumber order: the cube and tile materials of Hopscotch_BP.
	FString AnimalName(int Number)
	{
		if (Number == 1)
			return "pig";
		if (Number == 2)
			return "mouse";
		if (Number == 3)
			return "bear";
		if (Number == 4)
			return "horse";
		if (Number == 5)
			return "frog";
		if (Number == 6)
			return "sheep";
		if (Number == 7)
			return "lion";
		if (Number == 8)
			return "dog";
		if (Number == 9)
			return "cow";
		return "X";
	}

	bool CowRideDone(bool bExitRailAllowed, bool bBlockerGone, bool bSectionDoneArmed)
	{
		return bExitRailAllowed && bBlockerGone && bSectionDoneArmed;
	}

	FString CowRideBlock(bool bExitRailAllowed, bool bBlockerGone, bool bSectionDoneArmed)
	{
		FString Block = "";
		if (!bExitRailAllowed)
			Block = Block + " " + ExitRail + " grinding not allowed (no RB);";
		if (!bBlockerGone)
			Block = Block + " " + CowBlocker + " still blocks the passage;";
		if (!bSectionDoneArmed)
			Block = Block + " " + SectionDoneTrigger + " has no collision;";
		return Block;
	}

	// GameplayTrigger_GrindSectionDone activates Closet; the later points follow it.
	bool GrindSectionConfirmed(FString Active)
	{
		return !RopewayPointMissing(Active);
	}

	EItoGrindStage NextGrindStage(EItoGrindStage Current, bool bStarted, bool bOnRail, bool bDead, bool bAtStation, bool bFinal, bool bConfirmed)
	{
		if (bConfirmed)
			return EItoGrindStage::Confirmed;
		if (bFinal)
			return EItoGrindStage::FinalReached;
		if (!bStarted)
			return EItoGrindStage::NotStarted;
		if (bDead)
			return EItoGrindStage::Failed;
		if (Current == EItoGrindStage::Failed)
			return EItoGrindStage::Respawned;
		if (bOnRail)
			return EItoGrindStage::Crossing;
		if (bAtStation)
			return EItoGrindStage::Station;
		return Current;
	}

	FString GrindStageName(EItoGrindStage Stage)
	{
		if (Stage == EItoGrindStage::Crossing)
			return "crossing";
		if (Stage == EItoGrindStage::Failed)
			return "failed";
		if (Stage == EItoGrindStage::Respawned)
			return "respawned";
		if (Stage == EItoGrindStage::Station)
			return "intermediate station reached";
		if (Stage == EItoGrindStage::FinalReached)
			return "final destination reached";
		if (Stage == EItoGrindStage::Confirmed)
			return "original progression confirmed";
		return "not started";
	}

	// A death never counts as a crossing, and on the rails only the second station or the section exit does.
	EItoCrossingEnd CrossingEnd(bool bFailed, bool bRode, EItoGrindStage Stage)
	{
		if (bFailed)
			return EItoCrossingEnd::Died;
		if (!bRode)
			return EItoCrossingEnd::Crossed;
		if (Stage == EItoGrindStage::FinalReached || Stage == EItoGrindStage::Confirmed)
			return EItoCrossingEnd::Exit;
		if (Stage == EItoGrindStage::Station)
			return EItoCrossingEnd::Station;
		return EItoCrossingEnd::Left;
	}

	// Each player stands on one of the nine boxes (1 to 9), never the same one, and the two numbers add up to the answer.
	int MathComplement(int Answer, int Human)
	{
		const int Needed = Answer - Human;
		if (Human < 1 || Human > 9 || Needed < 1 || Needed > 9 || Needed == Human)
			return 0;
		return Needed;
	}

	FString MathChoices(int Answer)
	{
		FString Choices = "";
		for (int Number = 1; Number <= 9; Number++)
		{
			if (MathComplement(Answer, Number) == 0)
				continue;
			if (!Choices.IsEmpty())
				Choices += ", ";
			Choices += "" + Number;
		}
		return Choices;
	}

	// The box the human stood on when the question began is not a choice until the human has left it and come back.
	int MathStale(int HumanBox, int Stale)
	{
		if (Stale >= 0 && HumanBox != Stale)
			return -1;
		return Stale;
	}

	int MathPick(int HumanBox, int Stale)
	{
		if (HumanBox < 0 || HumanBox == Stale)
			return -1;
		return HumanBox;
	}

	bool MathPickSettled(float Dwell)
	{
		return Dwell >= MathDwell;
	}

	bool MathPickLapsed(float OffBoxes)
	{
		return OffBoxes >= MathRelease;
	}

	// Picked and Needed are box numbers 1 to 9, 0 for none.
	EItoMathStage MathStage(int Picked, int Needed, bool bCompanionOnBox)
	{
		if (Picked == 0)
			return EItoMathStage::WaitingForPick;
		if (Needed == 0)
			return EItoMathStage::NoBox;
		if (bCompanionOnBox)
			return EItoMathStage::Standing;
		return EItoMathStage::Walking;
	}

	bool WalkRecoveryDue(float Elapsed, float SinceProgress)
	{
		return Elapsed > DeskBudget || SinceProgress > DeskStall;
	}

	// A walk blocked under a raised destination jumps onto it before the stall recovery is due.
	bool StepUpJumpDue(float Rise, float Flat, float SinceProgress, float SinceJump)
	{
		return Rise > StepUp && Flat <= JumpReach && SinceProgress >= JumpStall && SinceJump >= JumpRetry;
	}

	// The companion turns the second card only after the human's card has turned, and falls back to the card's own handler
	// when its interaction did not turn it in time.
	bool CardPressDue(float SinceHumanCard)
	{
		return SinceHumanCard >= MemoryTurnDelay;
	}

	bool CardHandlerDue(float SincePress)
	{
		return SincePress >= CardPressWait;
	}

	bool CardGiveUpDue(float Waited)
	{
		return Waited >= CardGiveUp;
	}

	EItoPenStep PenStep(bool bHumanHolds, bool bCompanionHolds)
	{
		if (bHumanHolds && bCompanionHolds)
			return EItoPenStep::Drawing;
		if (bHumanHolds)
			return EItoPenStep::Approach;
		if (bCompanionHolds)
			return EItoPenStep::Release;
		return EItoPenStep::Idle;
	}

	bool PenReleaseDue(float InStep)
	{
		return InStep >= PenStepDebounce;
	}

	bool PenHandlerDue(float SincePress)
	{
		return SincePress >= PenPressWait;
	}

	// EMemoryFruit order.
	FString FruitName(int Fruit)
	{
		if (Fruit == 0)
			return "bananas";
		if (Fruit == 1)
			return "cherries";
		if (Fruit == 2)
			return "eggplants";
		if (Fruit == 3)
			return "oranges";
		if (Fruit == 4)
			return "pears";
		if (Fruit == 5)
			return "strawberries";
		return "fruit " + Fruit;
	}

	// The crossing ends where the platforms lead: the human on a door lever, which needs the companion on the other one.
	bool LeverReleaseDue(bool bHumanOnDoorLever, bool bHumanDead)
	{
		return bHumanDead || bHumanOnDoorLever;
	}

	// The human reached the hanger by a route that skipped GameplayTrigger_GrindSectionDone, so the level ignored ProgressTrigger_Ropeway.
	// Closet and the hoops minigame set GrindSectionCompleted themselves, so the trigger works after them.
	bool RopewayPointMissing(FString Active)
	{
		return !Active.Contains("Coathanger Ropeway") && !Active.Contains("HomeWorkSection") && !Active.Contains("Closet")
			&& !Active.Contains("MINIGAME_ThrowingHoops");
	}

	bool RopewayRideReady(FString Active, FString Prepared, float Waited)
	{
		if (Active.Contains("HomeWorkSection"))
			return true;
		if (!Active.Contains("Coathanger Ropeway"))
			return Waited >= RopewayActivationLimit;
		return Prepared.Contains("HomeWorkSection") || Waited >= RopewayPrepareLimit;
	}

	bool ClassroomLate(float Waited)
	{
		return Waited >= ClassroomStartLimit;
	}

	EItoTraversalStep TraversalStep(bool bClaimed, bool bOnTraversal, bool bStableGround, float StableTime)
	{
		if (bOnTraversal)
			return EItoTraversalStep::Hold;
		if (!bClaimed)
			return EItoTraversalStep::Idle;
		if (bStableGround && StableTime >= ArrivalSettle)
			return EItoTraversalStep::Release;
		return EItoTraversalStep::Hold;
	}

	// With Infinite Jump the human can cross without touching a piece; the companion would walk straight into the gap after it.
	bool JumpStartsCrossing(bool bClaimed, float AirTime, bool bFromHopscotch)
	{
		return !bClaimed && bFromHopscotch && AirTime >= AirborneStart;
	}

	FString NumberName(EHopScotchNumber Number)
	{
		const int Value = int(Number);
		if (Value == 0)
			return "X";
		return "" + Value;
	}

	FString SurfaceKind(AActor Actor)
	{
		if (Cast<ANumberCube>(Actor) != nullptr)
			return "number cubes";
		if (Cast<AFlippingBoardgamePlatform>(Actor) != nullptr)
			return "flipping platforms";
		if (Cast<ACrushingNumberCubes>(Actor) != nullptr)
			return "crushing cubes";
		if (Cast<AFlippingPlatform>(Actor) != nullptr)
			return "flipping number platforms";
		if (Cast<ACardboardNumberCube>(Actor) != nullptr)
			return "cardboard cubes";
		// The abacus and star pads launch whoever lands on them; elsewhere a bounce pad can be the only way on.
		if (Cast<ABouncePad>(Actor) != nullptr && InHopscotch(Actor))
			return "bounce pads";
		return "";
	}

	// Props are attached to some cubes, so the floor can be a child of the moving piece.
	FString TraversalOf(AActor Floor)
	{
		AActor Current = Floor;
		for (int Depth = 0; Depth < 3; Depth++)
		{
			if (Current == nullptr)
				return "";
			const FString Kind = SurfaceKind(Current);
			if (!Kind.IsEmpty())
				return Kind;
			Current = Current.GetAttachParentActor();
		}
		return "";
	}

	// Never a recorded trail point, landing or regroup destination for the companion: these pieces move, flip or crush.
	bool IsTraversalSurface(AActor Floor)
	{
		return !TraversalOf(Floor).IsEmpty();
	}

	bool InHopscotch(UObject Object)
	{
		if (Object == nullptr)
			return false;
		const FString Path = System::GetPathName(Object);
		return Path.Contains("/Maps/PlayRoom/Hopscotch/");
	}

	AGrindspline HopscotchRail(AHazePlayerCharacter Player)
	{
		UUserGrindComponent Grind = UUserGrindComponent::Get(Player);
		if (Grind == nullptr || !Grind.HasActiveGrindSpline())
			return nullptr;
		AGrindspline Rail = Grind.GetActiveGrindSpline();
		if (!InHopscotch(Rail))
			return nullptr;
		return Rail;
	}

	bool HumanAirborne(AHazePlayerCharacter Player)
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		if (Movement == nullptr || Movement.IsGrounded() || IsPlayerDead(Player) || Player.bIsControlledByCutscene)
			return false;
		return Player.GetAttachParentActor() == nullptr;
	}

	void AddPieces(UItoHopscotchState State, TSubclassOf<AActor> Class)
	{
		TArray<AActor> Found;
		Gameplay::GetAllActorsOfClass(Class, Found);
		for (AActor Piece : Found)
			State.Pieces.Add(Piece);
	}

	bool NearPieces(UItoHopscotchState State, FVector At)
	{
		const float Now = Time::GetRealTimeSeconds();
		if (Now - State.PiecesAt > 5.f)
		{
			State.PiecesAt = Now;
			State.Pieces.Empty();
			AddPieces(State, TSubclassOf<AActor>(ANumberCube::StaticClass()));
			AddPieces(State, TSubclassOf<AActor>(AFlippingBoardgamePlatform::StaticClass()));
			AddPieces(State, TSubclassOf<AActor>(ACrushingNumberCubes::StaticClass()));
			AddPieces(State, TSubclassOf<AActor>(AFlippingPlatform::StaticClass()));
			AddPieces(State, TSubclassOf<AActor>(ACardboardNumberCube::StaticClass()));
		}
		for (AActor Piece : State.Pieces)
		{
			if (!System::IsValid(Piece))
				continue;
			const FVector Where = Piece.ActorLocation;
			if (Where.Distance(At) <= PieceReach)
				return true;
		}
		return false;
	}

	void RememberHeld(AActor Platform)
	{
		UItoHopscotchState State = UItoHopscotchState::Get();
		if (State != nullptr && Platform != nullptr)
			State.Held.AddUnique(System::GetPathName(Platform));
	}

	// A level reload (restart from checkpoint) recreates the actors; numbers and board sets held in this visit come back held.
	bool WasHeld(AActor Platform)
	{
		UItoHopscotchState State = UItoHopscotchState::Get();
		if (State == nullptr || Platform == nullptr)
			return false;
		const FString Path = System::GetPathName(Platform);
		return State.Held.Contains(Path);
	}

	void ForgetOtherVisits(UItoHopscotchState State, AActor Floor)
	{
		if (State.Held.Num() == 0 || Floor == nullptr)
			return;
		const FString Path = System::GetPathName(Floor);
		if (!Path.StartsWith("/Game/Maps/") || Path.Contains("/Maps/PlayRoom/Hopscotch/"))
			return;
		ItoLog::Info("Hopscotch", "left Hopscotch: " + State.Held.Num() + " held number platform(s) and board set(s) forgotten");
		State.Held.Empty();
	}

	bool TaskFresh(UItoHopscotchState State)
	{
		return !State.Task.Sequence.IsEmpty() && Time::GetGameTimeSeconds() - State.TaskPosted <= TaskLapse;
	}

	// Posted every tick by a ride or desk while the companion's part of it runs; it lapses on its own like any claim.
	// TaskOwner: the system that owns the claim (another section's desk-like mechanism reuses these steps under its own name).
	void PostTask(FString Sequence, FString Step, FString HumanRole, FString CompanionRole, FString Objective, FString Expected,
		FString Completion, EItoCompanionMode Mode = EItoCompanionMode::Puzzle, FString TaskOwner = "")
	{
		UItoHopscotchState State = UItoHopscotchState::Get();
		AHazePlayerCharacter Companion = ItoSolo::GetCompanion();
		if (State == nullptr || Companion == nullptr || !ItoSolo::IsSessionActive() || Game::IsInLoadingScreen())
			return;
		FString ClaimOwner = TaskOwner;
		if (ClaimOwner.IsEmpty())
			ClaimOwner = Owner;
		if (!TaskFresh(State) || State.Task.Sequence != Sequence)
		{
			State.Task = FItoClaim();
			State.Task.Owner = ClaimOwner;
			State.Task.Sequence = Sequence;
			State.Task.bFollowAllowed = false;
			State.Task.bRegroupAllowed = false;
			State.TaskStep = "";
			ItoLog::Info(ClaimOwner, Sequence + " started: human " + HumanRole + ", companion " + CompanionRole
				+ "; Smart Follow and regroup suspended until " + Completion);
		}
		AActor Floor = GroundOf(Companion);
		if (!State.Task.bHasSafeSpot && Floor != nullptr && !IsTraversalSurface(Floor))
		{
			State.Task.bHasSafeSpot = true;
			State.Task.SafeSpot = Companion.ActorLocation;
			State.Task.SafeRotation = Companion.ActorRotation;
			State.Task.RecoveryContext = "where the companion stood on " + NameOf(Floor) + " during " + Sequence;
		}
		State.Task.Mode = Mode;
		State.Task.Phase = Sequence;
		State.Task.Step = Step;
		State.Task.HumanRole = HumanRole;
		State.Task.CompanionRole = CompanionRole;
		State.Task.Objective = Objective;
		State.Task.Expected = Expected;
		State.Task.Completion = Completion;
		State.TaskPosted = Time::GetGameTimeSeconds();
		if (State.TaskStep != Step)
		{
			State.TaskStep = Step;
			ItoLog::Info(ClaimOwner, Sequence + " step " + Step + ": " + Objective);
		}
	}

	// Called once the original event confirmed the result; the companion returns to the normal rules.
	void EndTask(FString Sequence, FString Result)
	{
		UItoHopscotchState State = UItoHopscotchState::Get();
		if (State == nullptr || State.Task.Sequence != Sequence)
			return;
		const FString ClaimOwner = State.Task.Owner;
		State.Task = FItoClaim();
		State.TaskPosted = -100.f;
		State.TaskStep = "";
		ItoLog::Info(ClaimOwner, Sequence + " completed: " + Result);
		ItoAuthority::Confirm(Sequence + ": " + Result);
		ItoAuthority::Release(ClaimOwner, Sequence + " completed");
	}

	// True while a task holds the companion; a task no longer posted ends here without a confirmed result.
	bool HoldTask(UItoHopscotchState State)
	{
		if (TaskFresh(State))
		{
			if (State.bClaimed)
			{
				State.bClaimed = false;
				ItoLog::Info("Hopscotch", "crossing of the " + State.Sequence + " handed to " + State.Task.Sequence);
			}
			ItoAuthority::Post(State.Task);
			return true;
		}
		if (State.Task.Sequence.IsEmpty())
			return false;
		const FString ClaimOwner = State.Task.Owner;
		ItoLog::Info(ClaimOwner, State.Task.Sequence + " no longer posted at step " + State.TaskStep + "; no result confirmed");
		State.Task = FItoClaim();
		State.TaskStep = "";
		ItoAuthority::Release(ClaimOwner, "the " + ClaimOwner + " task lapsed");
		return false;
	}

	// True while the pen desk task holds the pen; the generic Hold must not take over a pen both characters hold.
	bool DeskHolds(AActor Held)
	{
		UItoHopscotchState State = UItoHopscotchState::Get();
		return State != nullptr && Held != nullptr && State.PenActor == Held && TaskFresh(State) && State.Task.Sequence == "Pen desk";
	}

	void DeskPen(AActor Pen)
	{
		UItoHopscotchState State = UItoHopscotchState::Get();
		if (State != nullptr)
			State.PenActor = Pen;
	}

	// One log line per change of a desk's state, never per tick.
	bool DeskChanged(FString& Last, FString Now)
	{
		if (Last == Now)
			return false;
		Last = Now;
		return true;
	}

	// The companion walks like the human: through its own movement input, toward a point of the desk it is waiting for.
	// True once it stands within Reach; placement happens only when the walk stalled.
	bool WalkCompanion(FString Key, FString Purpose, FVector Destination, float Reach)
	{
		UItoHopscotchState State = UItoHopscotchState::Get();
		AHazePlayerCharacter Companion = ItoSolo::GetCompanion();
		if (State == nullptr || Companion == nullptr || IsPlayerDead(Companion) || Companion.bIsControlledByCutscene
			|| Companion.GetAttachParentActor() != nullptr)
			return false;
		const float Now = Time::GetGameTimeSeconds();
		const FVector Offset = Destination - Companion.ActorLocation;
		const float Flat = Math::ConstrainVectorToPlane(Offset, Companion.MovementWorldUp).Size();
		const float Rise = Offset.DotProduct(Companion.MovementWorldUp);
		if (State.WalkKey != Key)
		{
			State.WalkKey = Key;
			State.WalkBest = Flat;
			State.bWalkPlaced = false;
			State.WalkStart = Now;
			State.WalkProgressAt = Now;
			State.WalkJumpAt = -100.f;
		}
		if (Flat <= Reach)
		{
			State.WalkBest = Flat;
			State.WalkStart = Now;
			State.WalkProgressAt = Now;
			if (State.bWalkMoving)
			{
				State.bWalkMoving = false;
				ItoCompanionMove::Release(DeskOwner, "arrived: " + Purpose);
			}
			return true;
		}
		if (Flat < State.WalkBest - DeskProgress)
		{
			State.WalkBest = Flat;
			State.WalkProgressAt = Now;
		}
		if (!State.bWalkPlaced && WalkRecoveryDue(Now - State.WalkStart, Now - State.WalkProgressAt))
		{
			State.bWalkPlaced = true;
			State.bWalkMoving = false;
			ItoCompanionMove::Release(DeskOwner, "the walk stalled");
			PlaceCompanion(Companion, Destination, Purpose + ": no progress in " + int(Now - State.WalkProgressAt) + " s, "
				+ int(Flat) + " uu left");
			return false;
		}
		State.bWalkMoving = true;
		ItoCompanionMove::MoveToward(DeskOwner, Purpose, Destination, Flat > 300.f, Reach * 0.6f);
		if (StepUpJumpDue(Rise, Flat, Now - State.WalkProgressAt, Now - State.WalkJumpAt))
		{
			State.WalkJumpAt = Now;
			ItoCompanionMove::Jump(DeskOwner, false, Purpose + ": the destination is " + int(Rise) + " uu up, " + int(Flat) + " uu away");
		}
		return false;
	}

	// The claim's own owner places its companion; with no task posted the desk walk is a generic mover.
	FString PlacementMover()
	{
		UItoHopscotchState State = UItoHopscotchState::Get();
		if (State != nullptr && TaskFresh(State))
			return State.Task.Owner;
		return DeskOwner;
	}

	// A floor under the destination, or a little toward the companion, where its capsule stands clear of the geometry.
	bool DeskSpot(AHazePlayerCharacter Companion, FVector Destination, FVector& OutSpot, FString& OutWhy)
	{
		TArray<AActor> Ignore;
		Ignore.Add(Companion);
		Ignore.Add(Companion.OtherPlayer);
		const FVector Up = Companion.MovementWorldUp;
		const float HalfHeight = Companion.CapsuleComponent.GetScaledCapsuleHalfHeight();
		const float Radius = Companion.CapsuleComponent.GetScaledCapsuleRadius();
		const FVector Span = Up * FMath::Max(0.f, HalfHeight - Radius);
		const FVector Back = Math::ConstrainVectorToPlane(Companion.ActorLocation - Destination, Up).GetSafeNormal();
		OutWhy = "no floor under " + ItoLog::Location(Destination);
		for (int Step = 0; Step < 3; ++Step)
		{
			const FVector Candidate = Destination + Back * (PlaceSearch * Step);
			FHitResult Floor;
			if (!System::LineTraceSingle(Candidate + Up * 150.f, Candidate - Up * 400.f, ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Floor, true)
				|| !Floor.bBlockingHit)
				continue;
			if (Floor.ImpactNormal.DotProduct(Up) < 0.7f)
			{
				OutWhy = "the floor at " + ItoLog::Location(Floor.ImpactPoint) + " is not walkable";
				continue;
			}
			const FVector Centre = Floor.ImpactPoint + Up * (HalfHeight + 5.f);
			FHitResult Blocked;
			if (System::SphereTraceSingle(Centre - Span, Centre + Span, Radius, ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Blocked, true)
				&& Blocked.bBlockingHit)
			{
				OutWhy = "the capsule does not fit at " + ItoLog::Location(Floor.ImpactPoint);
				continue;
			}
			OutSpot = Floor.ImpactPoint;
			return true;
		}
		return false;
	}

	// Recovery only: the companion is set down on the destination's own floor when the authority allows it there.
	bool PlaceCompanion(AHazePlayerCharacter Companion, FVector Destination, FString Why)
	{
		FVector Spot;
		FString NoSpot;
		if (!DeskSpot(Companion, Destination, Spot, NoSpot))
		{
			ItoLog::Warning("Hopscotch", "desk recovery refused: " + NoSpot + " (" + Why + ")");
			return false;
		}
		FString Refusal;
		if (!ItoAuthority::AllowsCompanionAt(PlacementMover(), Spot, Refusal))
		{
			ItoLog::Warning("Hopscotch", "desk recovery refused: " + Refusal + " (" + Why + ")");
			return false;
		}
		const FVector From = Companion.ActorLocation;
		Companion.TeleportActor(Spot, Companion.ActorRotation);
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Companion);
		if (Movement != nullptr)
			Movement.StopMovement();
		Companion.CleanupCurrentMovementTrail();
		ItoLog::MarkTeleport(Companion);
		ItoLog::Info("Hopscotch", "desk recovery: companion " + ItoLog::PlayerName(Companion) + " placed from " + ItoLog::Location(From) + " at "
			+ ItoLog::Location(Spot) + " (" + Why + ")");
		return true;
	}

	FItoClaim MakeClaim(UItoHopscotchState State)
	{
		FItoClaim Claim;
		Claim.Owner = Owner;
		Claim.Sequence = "Hopscotch " + State.Sequence;
		Claim.Mode = EItoCompanionMode::IndependentRoute;
		Claim.Phase = State.Sequence;
		Claim.Step = "human crossing";
		Claim.HumanRole = "crosses the " + State.Sequence;
		Claim.CompanionRole = "waits on stable ground";
		Claim.Objective = "the numbers, boards and rail obstacles stay open for the human; the companion does not copy the crossing";
		Claim.Completion = "the human stands on stable ground for " + int(ArrivalSettle) + " s, alive";
		if (State.Sequence == "grind rails")
		{
			Claim.Objective = "every crushing cube of the route is held open; the companion's tile and route parts are done for it";
			Claim.Completion = "the human reaches the second animal station or the Grind Section exit (a death does not count)";
		}
		else if (State.Sequence == SpinnerFlight)
		{
			Claim.HumanRole = "flies the fidget spinner";
			Claim.Objective = "the companion does not follow through the air or into the void; it waits and regroups after the landing";
			Claim.Completion = "the human lands and stands on stable ground for " + int(ArrivalSettle) + " s, alive";
		}
		Claim.bFollowAllowed = false;
		Claim.bRegroupAllowed = false;
		Claim.RecoveryContext = "the stable spot where the crossing started";
		Claim.bHasSafeSpot = State.bHasSafeSpot;
		Claim.SafeSpot = State.SafeSpot;
		Claim.SafeRotation = State.SafeRotation;
		return Claim;
	}

	AActor GroundOf(AHazePlayerCharacter Player)
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		if (Movement == nullptr || !Movement.IsGrounded() || IsPlayerDead(Player) || Player.GetAttachParentActor() != nullptr)
			return nullptr;
		return Movement.DownHit.Actor;
	}

	FString NameOf(AActor Actor)
	{
		if (Actor == nullptr)
			return "";
		return Actor.Name.ToString();
	}

	void Start(UItoHopscotchState State, AHazePlayerCharacter Human, AHazePlayerCharacter Companion, FString Kind, AActor Floor)
	{
		State.bClaimed = true;
		State.Sequence = Kind;
		State.StableTime = 0.f;
		State.bCrossingFailed = false;
		State.bRode = false;
		AActor CompanionFloor = GroundOf(Companion);
		FString Where = "no stable spot known; the companion stays where it is";
		State.bHasSafeSpot = false;
		if (CompanionFloor != nullptr && !IsTraversalSurface(CompanionFloor))
		{
			State.bHasSafeSpot = true;
			State.SafeSpot = Companion.ActorLocation;
			State.SafeRotation = Companion.ActorRotation;
			Where = "where it stands, on " + ItoLog::Describe(CompanionFloor);
		}
		else if (State.bHasHumanStable)
		{
			State.bHasSafeSpot = true;
			State.SafeSpot = State.HumanStable;
			State.SafeRotation = State.HumanStableRotation;
			Where = "the human's last stable spot";
		}
		FString Spot = "";
		if (State.bHasSafeSpot)
			Spot = " at " + ItoLog::Location(State.SafeSpot);
		FString On = " in the air at " + ItoLog::Location(Human.ActorLocation);
		if (Floor != nullptr)
			On = " on " + NameOf(Floor);
		ItoLog::Info("Hopscotch", "crossing of the " + Kind + " started: human " + ItoLog::PlayerName(Human) + On
			+ "; companion " + ItoLog::PlayerName(Companion) + " waits" + Spot + ", " + Where
			+ "; Smart Follow and regroup suspended until the human stands on stable ground");
	}

	FString ArrivalText(AHazePlayerCharacter Human, AHazePlayerCharacter Companion, AActor Floor)
	{
		return "human " + ItoLog::PlayerName(Human) + " on stable ground " + NameOf(Floor) + " at " + ItoLog::Location(Human.ActorLocation)
			+ ", companion " + int(Companion.ActorLocation.Distance(Human.ActorLocation)) + " uu away";
	}

	void Finish(UItoHopscotchState State, AHazePlayerCharacter Human, AHazePlayerCharacter Companion, AActor Floor, FString Result)
	{
		const FString Crossed = State.Sequence;
		State.bClaimed = false;
		State.Sequence = "";
		ItoLog::Info("Hopscotch", "crossing of the " + Crossed + " completed (" + Result + "): " + ArrivalText(Human, Companion, Floor)
			+ "; the companion regroups through the normal rules");
		ItoAuthority::Confirm("Hopscotch " + Crossed + ": " + Result);
		ItoAuthority::Release(Owner, "the human reached stable ground after the " + Crossed);
	}

	// Nothing is confirmed: the companion returns to the normal rules where the human stands now.
	void Abandon(UItoHopscotchState State, AHazePlayerCharacter Human, AHazePlayerCharacter Companion, AActor Floor, FString Why)
	{
		const FString Crossed = State.Sequence;
		State.bClaimed = false;
		State.Sequence = "";
		ItoLog::Info("Hopscotch", "crossing of the " + Crossed + " NOT completed (" + Why + "): " + ArrivalText(Human, Companion, Floor));
		ItoAuthority::Release(Owner, "the " + Crossed + " crossing ended without a result");
	}

	void SettleCrossing(UItoHopscotchState State, AHazePlayerCharacter Human, AHazePlayerCharacter Companion, AActor Floor)
	{
		const EItoCrossingEnd Outcome = CrossingEnd(State.bCrossingFailed, State.bRode, State.GrindStage);
		if (Outcome == EItoCrossingEnd::Died)
			Abandon(State, Human, Companion, Floor, "the human died at " + ItoLog::Location(State.FailedAt) + " and respawned");
		else if (Outcome == EItoCrossingEnd::Left)
			Abandon(State, Human, Companion, Floor, "the human left the rails before the second station or the Grind Section exit");
		else if (Outcome == EItoCrossingEnd::Station)
			Finish(State, Human, Companion, Floor, "second animal station reached; the Grind Section continues on " + ExitRail);
		else if (Outcome == EItoCrossingEnd::Exit)
			Finish(State, Human, Companion, Floor, "Grind Section exit reached through " + SectionDoneTrigger);
		else if (State.Sequence == SpinnerFlight)
			Finish(State, Human, Companion, Floor, "landed on stable ground after the flight");
		else
			Finish(State, Human, Companion, Floor, "crossed");
		State.bCrossingFailed = false;
		State.bRode = false;
	}

	// Called by the companion every update; true when a crossing starts, so its trail toward the crossing is dropped.
	bool WatchTraversal(AHazePlayerCharacter Human, AHazePlayerCharacter Companion, float DeltaTime)
	{
		UItoHopscotchState State = UItoHopscotchState::Get();
		if (State == nullptr || Human == nullptr || Companion == nullptr)
			return false;
		AActor Floor = GroundOf(Human);
		ForgetOtherVisits(State, Floor);
		if (!ItoSolo::IsSessionActive() || Game::IsInLoadingScreen())
		{
			if (State.bClaimed)
			{
				State.bClaimed = false;
				ItoAuthority::Release(Owner, "loading or no solo session");
			}
			return false;
		}
		if (HoldTask(State))
			return false;
		FString Kind = "";
		if (HopscotchRail(Human) != nullptr)
			Kind = "grind rails";
		else if (Human.IsAnyCapabilityActive(n"FidgetSpinner"))
			Kind = SpinnerFlight;
		else if (Floor != nullptr && InHopscotch(Floor))
			Kind = TraversalOf(Floor);
		if (HumanAirborne(Human))
			State.AirTime += DeltaTime;
		else
			State.AirTime = 0.f;
		if (Kind.IsEmpty() && JumpStartsCrossing(State.bClaimed, State.AirTime, State.bStableInHopscotch))
		{
			const FVector At = Human.ActorLocation;
			if (NearPieces(State, At))
				Kind = Gaps;
		}
		const bool bStable = Floor != nullptr && Kind.IsEmpty();
		if (bStable)
		{
			State.bStableInHopscotch = InHopscotch(Floor);
			State.bHasHumanStable = true;
			State.HumanStable = Human.ActorLocation;
			State.HumanStableRotation = Human.ActorRotation;
			State.StableTime += DeltaTime;
		}
		else
			State.StableTime = 0.f;
		if (State.bClaimed && !State.bCrossingFailed && IsPlayerDead(Human))
		{
			State.bCrossingFailed = true;
			State.FailedAt = Human.ActorLocation;
			ItoLog::Info("Hopscotch", "crossing of the " + State.Sequence + " interrupted: human " + ItoLog::PlayerName(Human) + " died at "
				+ ItoLog::Location(State.FailedAt) + "; it will not count as crossed");
		}
		const EItoTraversalStep Step = TraversalStep(State.bClaimed, !Kind.IsEmpty(), bStable, State.StableTime);
		if (Step == EItoTraversalStep::Idle)
			return false;
		if (Step == EItoTraversalStep::Release)
		{
			SettleCrossing(State, Human, Companion, Floor);
			return false;
		}
		bool bStarted = false;
		if (!State.bClaimed)
		{
			Start(State, Human, Companion, Kind, Floor);
			bStarted = true;
		}
		if (Kind == "grind rails")
			State.bRode = true;
		else if (!Kind.IsEmpty() && Kind != State.Sequence)
		{
			ItoLog::Info("Hopscotch", "crossing continues on the " + Kind + " after the " + State.Sequence);
			State.Sequence = Kind;
		}
		ItoAuthority::Post(MakeClaim(State));
		return bStarted;
	}
}
