import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoChaseRestart;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoContext;
import ItTakesOne.ItoVehicles;
import ItTakesOne.ItoAuthority;
import ItTakesOne.ItoHopscotch;
import Vino.Movement.Components.MovementComponent;
import Vino.PlayerHealth.PlayerHealthStatics;
import Vino.Interactions.DoubleInteractionActor;

// One pending request to bring the companion back to the human, or only to let it go of what it holds.
class UItoRecallState : UObjectTickable
{
	bool bPending = false;
	bool bMeet = true;
	bool bReleaseStarted = false;
	bool bForced = false;
	bool bAutomatic = false;
	float Requested = -100.f;
	float Active = -100.f;
	float ReleaseStarted = -1.f;
	float LastCancel = -100.f;
	FString Source = "";
	FString Deferral = "";
	int Count = 0;
	AHazePlayerCharacter Companion;
	AHazePlayerCharacter ForcedPlayer;
	float ForcedAt = -100.f;
};

enum EItoSeatedRecall
{
	None,
	SameVehicle,
	SeparateVehicles,
	StaleSeat
}

// A recall teleport is done once the companion is seen standing there, not when a destination was found.
struct FItoRecallArrival
{
	bool bActive = false;
	FVector Target;
	FVector Up;
	FString Destination;
	float Since = 0.f;
	int Request = -1;
	int Tries = 0;
};

namespace UItoRecallState
{
	UItoRecallState Get()
	{
		return Cast<UItoRecallState>(Game::GetSingleton(UItoRecallState::StaticClass()));
	}
};

namespace ItoRecall
{
	const float PendingTimeout = 60.f;
	const float ReleaseWait = 1.5f;
	const float CancelRetry = 1.f;
	const float ForceAfter = 3.f;
	const float ForceHold = 0.25f;
	const float NearDistance = 900.f;
	const float NearHeight = 250.f;
	const float ProbeUp = 200.f;
	const float ProbeDown = 500.f;
	const float SameLevel = 200.f;
	const float WalkableNormal = 0.7f;
	const float ClearanceLift = 6.f;
	const float BarrierLift = 60.f;
	const float ArrivalSettle = 0.3f;
	const float ArrivalTimeout = 1.5f;
	const float ArrivalDrift = 250.f;
	const float ArrivalReach = 10000.f;
	const int ArrivalTries = 2;

	float Now()
	{
		return Time::GetRealTimeSeconds();
	}

	// An automatic recall (a regroup the mod decided) never outranks a position or a separated puzzle; only the player's command does.
	FString AutomaticRefusal()
	{
		if (ItoAssist::KeepsPlace())
			return "the companion keeps " + (ItoAssist::IsBusy() ? ItoAssist::Describe() : ItoAssist::DescribeStationOwner());
		const FString Apart = ItoAssist::SeparationName();
		if (!Apart.IsEmpty())
			return "the separated puzzle " + Apart + " keeps the characters apart";
		return "";
	}

	void Request(FString Source, bool bMeet, bool bAutomatic = false)
	{
		UItoRecallState State = UItoRecallState::Get();
		if (State == nullptr)
			return;
		const FString Refusal = bAutomatic ? AutomaticRefusal() : "";
		if (!Refusal.IsEmpty())
		{
			ItoLog::Limited("recall:auto:" + Gist(Refusal), 10.f, "Recall", "automatic recall from " + Source + " refused: " + Refusal);
			return;
		}
		if (bAutomatic)
			ItoLog::Info("Recall", "automatic recall from " + Source + " accepted: no kept position and no separated puzzle");
		State.bAutomatic = bAutomatic;
		State.bPending = true;
		State.bMeet = bMeet;
		State.bReleaseStarted = false;
		State.bForced = false;
		State.Requested = Now();
		State.Active = Now();
		State.Source = Source;
		State.Deferral = "";
		State.Count += 1;
		State.Companion = ItoSolo::GetCompanion();
	}

	// Revalidated while it waits, before it releases a task or a position, and right before the teleport.
	bool DropsAutomatic(UItoRecallState State, FString When)
	{
		if (!State.bPending || !State.bAutomatic)
			return false;
		const FString Refusal = AutomaticRefusal();
		if (Refusal.IsEmpty())
			return false;
		Finish(State, "automatic recall cancelled " + When + ": " + Refusal);
		return true;
	}

	bool IsPending()
	{
		UItoRecallState State = UItoRecallState::Get();
		return State != nullptr && State.bPending;
	}

	void Finish(UItoRecallState State, FString Outcome)
	{
		ItoLog::Info("Recall", "request " + State.Count + " from " + State.Source + " done after " + int((Now() - State.Requested) * 1000.f) + " ms: " + Outcome);
		State.bPending = false;
		State.Deferral = "";
	}

	// A place where every character has its own part: the request ends here instead of being carried into the next area.
	void Dismiss(FString Why)
	{
		UItoRecallState State = UItoRecallState::Get();
		if (State == nullptr || !State.bPending)
			return;
		Finish(State, "not carried out: " + Why);
		if (!State.bAutomatic)
			ItoContext::ShowToast("Recall Companion is off here: " + Why, 4.f);
	}

	// Counts change every tick ("27 spot(s) rejected"); the reason without them is what repeats.
	FString Gist(FString Reason)
	{
		FString Out = "";
		for (int Index = 0; Index < Reason.Len(); ++Index)
		{
			const FString Char = Reason.Mid(Index, 1);
			if (!FString("0123456789").Contains(Char))
				Out += Char;
		}
		return Out;
	}

	// A pending request stays; each distinct reason is logged once.
	void Defer(UItoRecallState State, FString Reason)
	{
		if (Gist(State.Deferral) == Gist(Reason))
			return;
		State.Deferral = Reason;
		ItoLog::Info("Recall", "request " + State.Count + " from " + State.Source + " pending: " + Reason);
	}

	// Only time spent free of transitions counts, so a request made before a cutscene or a respawn completes after it.
	void Wait(UItoRecallState State, FString Reason)
	{
		State.Active = Now();
		Defer(State, Reason);
	}

	// Recall ends without a teleport only for a ride it can verify: one shared vehicle, or two legitimate seats of their own.
	// A seat on a vehicle the level retired is waited out until its original release.
	EItoSeatedRecall SeatedRule(bool bCompanionSeated, bool bHumanSeated, bool bShared, bool bRetired)
	{
		if (bRetired)
			return EItoSeatedRecall::StaleSeat;
		if (!bCompanionSeated || !bHumanSeated)
			return EItoSeatedRecall::None;
		return bShared ? EItoSeatedRecall::SameVehicle : EItoSeatedRecall::SeparateVehicles;
	}

	EItoSeatedRecall Seated(AHazePlayerCharacter Companion, AHazePlayerCharacter Human)
	{
		AActor CompanionVehicle;
		AActor HumanVehicle;
		const bool bCompanionSeated = !ItoVehicles::Seat(Companion, CompanionVehicle).IsEmpty();
		const bool bHumanSeated = !ItoVehicles::Seat(Human, HumanVehicle).IsEmpty();
		const bool bRetired = ItoVehicles::SeatRetired(Companion) || ItoVehicles::SeatRetired(Human);
		return SeatedRule(bCompanionSeated, bHumanSeated, ItoVehicles::SameVehicle(CompanionVehicle, HumanVehicle), bRetired);
	}

	bool Expired(UItoRecallState State)
	{
		if (Now() - State.Active < PendingTimeout)
			return false;
		ItoLog::Warning("Recall", "request " + State.Count + " from " + State.Source + " found no safe destination in " + int(PendingTimeout) + " s: " + State.Deferral);
		ItoContext::NoteStuck("Recall found no safe destination: " + State.Deferral);
		State.bPending = false;
		return true;
	}

	// A switch inside a separated puzzle leaves the new companion at its place: the request was for the character the human now plays.
	bool SwitchAnswers(UItoRecallState State, AHazePlayerCharacter Companion)
	{
		if (State.Companion == Companion || ItoAssist::SeparatedPuzzle() == nullptr)
			return false;
		Finish(State, "the human took the recalled character over; " + ItoLog::PlayerName(Companion) + " keeps its place in " + ItoAssist::SeparationName());
		return true;
	}

	// A request is for whoever is the companion now: a switch since the press moves it to the new companion.
	void Retarget(UItoRecallState State, AHazePlayerCharacter Companion)
	{
		if (State.Companion == Companion)
			return;
		ItoLog::Info("Recall", "request " + State.Count + " from " + State.Source + " now recalls " + ItoLog::PlayerName(Companion) + ", the companion since the switch");
		State.Companion = Companion;
		State.bReleaseStarted = false;
		State.bForced = false;
	}

	// Transitions the recall waits for; everything else is released or resolved by the destination search.
	FString Blocker(AHazePlayerCharacter Companion, AHazePlayerCharacter Human)
	{
		if (Game::IsInLoadingScreen())
			return "loading screen";
		if (Companion.bIsControlledByCutscene || Human.bIsControlledByCutscene || Companion.GetActiveLevelSequenceActor() != nullptr || Human.GetActiveLevelSequenceActor() != nullptr)
			return "a cutscene controls the players";
		if (IsPlayerDead(Companion) || IsPlayerDead(Human) || ItoChaseRestart::Pending())
			return "a character is dead or respawning";
		// A recall during a mandatory sequence is kept, not dropped: it runs once the claim allows a regroup again.
		if (!ItoAuthority::RegroupAllowed())
			return "kept until it is safe: " + ItoAuthority::Holder() + " owns the companion";
		const FString Run = ItoAssist::RunInProgress(Companion);
		if (!Run.IsEmpty())
			return Run;
		if (ItoVehicles::IsSeated(Companion) && !ItoVehicles::IsSeated(Human))
			return "the companion's vehicle seat ends with the vehicle (" + ItoVehicles::Describe(Companion) + ")";
		if (ItoContext::CarriedByPlatform(Companion))
			return "the companion is seated on the crossing platform";
		return "";
	}

	// The last resort for a mechanism capability without a let-go hook: a short block of the tags mechanism capabilities carry
	// deactivates it through its own OnDeactivated, which detaches the character and undoes its blocks. Dropping only the lease
	// would leave the character physically held.
	void ForceLetGo(AHazePlayerCharacter Player, UObject Held, FString Why)
	{
		UItoRecallState State = UItoRecallState::Get();
		if (State == nullptr || Player == nullptr || State.ForcedPlayer != nullptr)
			return;
		State.ForcedPlayer = Player;
		State.ForcedAt = Now();
		Player.BlockCapabilities(CapabilityTags::LevelSpecific, State);
		Player.BlockCapabilities(CapabilityTags::GameplayAction, State);
		Player.BlockCapabilities(n"Example", State);
		ItoLog::Warning("Hold", ItoLog::Describe(Held) + " did not answer the let-go request; " + ItoLog::PlayerName(Player)
			+ " leaves it through the deactivation of its mechanism capabilities: " + Why);
	}

	// Called every tick by the companion and by the control capability, and when the companion role ends, so the block never outlives a frame or two.
	void EndForcedLetGo(bool bNow = false)
	{
		UItoRecallState State = UItoRecallState::Get();
		if (State == nullptr || State.ForcedPlayer == nullptr || (!bNow && Now() - State.ForcedAt < ForceHold))
			return;
		AHazePlayerCharacter Player = State.ForcedPlayer;
		State.ForcedPlayer = nullptr;
		Player.UnblockCapabilities(CapabilityTags::LevelSpecific, State);
		Player.UnblockCapabilities(CapabilityTags::GameplayAction, State);
		Player.UnblockCapabilities(n"Example", State);
		ItoLog::Info("Hold", ItoLog::PlayerName(Player) + " mechanism capabilities unblocked; attached to "
			+ (Player.GetAttachParentActor() != nullptr ? ItoLog::Describe(Player.GetAttachParentActor()) : "nothing"));
	}

	bool IsFree(AHazePlayerCharacter Companion, UObject Held)
	{
		if (Held != nullptr)
			return false;
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Companion);
		return Movement != nullptr && Movement.IsGrounded();
	}

	bool IsNear(AHazePlayerCharacter Companion, AHazePlayerCharacter Human)
	{
		const FVector Offset = Companion.ActorLocation - Human.ActorLocation;
		return Math::ConstrainVectorToPlane(Offset, Companion.MovementWorldUp).Size() < NearDistance && FMath::Abs(Offset.DotProduct(Companion.MovementWorldUp)) < NearHeight;
	}

	// The original cancel path of a double interaction, otherwise the Cancel action every interaction listens to.
	bool LeaveInteraction(AHazePlayerCharacter Player, UObject Held, FString Why)
	{
		if (ItoVehicles::IsSeated(Player))
		{
			ItoLog::Limited("hold:seat", 5.f, "Hold", "release refused: " + ItoVehicles::Describe(Player) + "; a vehicle seat is never cancelled");
			return false;
		}
		ADoubleInteractionActor Double = Cast<ADoubleInteractionActor>(Held);
		if (Double != nullptr)
		{
			if (!Double.CanPlayerCancelInteraction(Player))
			{
				ItoLog::Warning("Hold", "release refused: " + ItoLog::Describe(Double) + " cannot be cancelled now");
				return false;
			}
			Double.CancelInteraction(Player);
			ItoLog::Info("Hold", ItoLog::PlayerName(Player) + " left " + ItoLog::Describe(Double) + " through its cancel path: " + Why);
			return true;
		}
		Player.SetCapabilityActionState(ActionNames::Cancel, EHazeActionState::ActiveForOneFrame);
		ItoAssist::RequestLetGo(Player);
		ItoLog::Info("Hold", ItoLog::PlayerName(Player) + " cancels " + ItoLog::Describe(Held) + " with the Cancel action and the let-go request: " + Why);
		return true;
	}

	// True once the companion holds nothing and no task owns it; waits, retries the cancel, then clears a task that did not end.
	bool Released(UItoRecallState State, AHazePlayerCharacter Companion, UObject Held)
	{
		if (!State.bReleaseStarted)
		{
			State.bReleaseStarted = true;
			State.ReleaseStarted = Now();
			ItoLog::Info("Recall", "releasing the companion " + ItoLog::PlayerName(Companion) + " from task " + ItoAssist::Describe() + " (owner " + ItoAssist::OwnerName() + ") and holding "
				+ (Held != nullptr ? ItoLog::Describe(Held) : "nothing"));
			ItoAssist::ClearRemote();
			ItoAssist::RequestRelease();
			if (!State.bAutomatic)
				ItoAssist::LeavePosition("recall request " + State.Count + " from " + State.Source);
		}
		if (Held != nullptr && Now() - State.LastCancel > CancelRetry)
		{
			State.LastCancel = Now();
			LeaveInteraction(Companion, Held, "recall");
		}
		if (Held != nullptr && !State.bForced && Now() - State.ReleaseStarted > ForceAfter && !ItoVehicles::IsSeated(Companion))
		{
			State.bForced = true;
			ForceLetGo(Companion, Held, "recall request " + State.Count);
		}
		if (ItoAssist::IsBusy() && Now() - State.ReleaseStarted > ReleaseWait)
			ItoAssist::ForceClear("release requested: the task did not end by itself");
		return Held == nullptr && !ItoAssist::IsBusy();
	}

	// Ground under a candidate for the gravity the companion will have there: walkable, on the anchor's level, inside the current
	// section, clear for the capsule, no hazard, and, for points not taken from the human's own path, no barrier on the way from the
	// anchor. The anchor is the human, or the human's last safe position while the human is airborne or held by a mechanism.
	bool ValidateSpot(AHazePlayerCharacter Companion, FVector Up, FVector Anchor, FVector Location, FString Section, bool bCheckBarrier, FVector& OutSpot, FString& OutWhy)
	{
		TArray<AActor> Ignore;
		Ignore.Add(Companion);
		Ignore.Add(Companion.OtherPlayer);
		FHitResult Ground;
		if (!System::LineTraceSingle(Location + Up * ProbeUp, Location - Up * ProbeDown, ETraceTypeQuery::Visibility, false, Ignore,
			EDrawDebugTrace::None, Ground, true) || !Ground.bBlockingHit)
		{
			OutWhy = "no floor within " + int(ProbeDown) + " uu below";
			return false;
		}
		if (Ground.ImpactNormal.DotProduct(Up) < WalkableNormal)
		{
			OutWhy = "the floor is not walkable";
			return false;
		}
		const FVector Rise = Ground.ImpactPoint - Anchor;
		if (FMath::Abs(Rise.DotProduct(Up)) > SameLevel)
		{
			OutWhy = "the floor is not on the human's level";
			return false;
		}
		const FString FloorPath = System::GetPathName(Ground.Actor);
		if (FloorPath.Contains("Fan") || FloorPath.Contains("Death") || FloorPath.Contains("Kill"))
		{
			OutWhy = "the floor belongs to a hazard";
			return false;
		}
		if (ItoHopscotch::IsTraversalSurface(Ground.Actor))
		{
			OutWhy = "the floor is a moving Hopscotch piece";
			return false;
		}
		const int Dot = FloorPath.Find(".");
		const FString FloorPackage = Dot > 0 ? FloorPath.Left(Dot) : "";
		const int Slash = FloorPackage.Find("/", SearchDir = ESearchDir::FromEnd);
		const FString FloorSection = Slash > 0 && FloorPackage.Left(Slash) != "/Game/Maps/Main" ? FloorPackage.Left(Slash) : "";
		if (!Section.IsEmpty() && !FloorSection.IsEmpty() && FloorSection != Section)
		{
			OutWhy = "the floor belongs to " + FloorSection;
			return false;
		}
		const float HalfHeight = Companion.CapsuleComponent.GetScaledCapsuleHalfHeight();
		const FVector Centre = Ground.ImpactPoint + Up * (HalfHeight + ClearanceLift);
		const float Radius = Companion.CapsuleComponent.GetScaledCapsuleRadius();
		const FVector Span = Up * FMath::Max(0.f, HalfHeight - Radius);
		FHitResult Blocked;
		if (System::SphereTraceSingle(Centre - Span, Centre + Span, Radius, ETraceTypeQuery::Visibility, false, Ignore,
			EDrawDebugTrace::None, Blocked, true) && Blocked.bBlockingHit)
		{
			OutWhy = "the capsule does not fit";
			return false;
		}
		FHitResult Wall;
		if (bCheckBarrier && System::LineTraceSingle(Anchor + Up * BarrierLift, Ground.ImpactPoint + Up * BarrierLift,
			ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Wall, true) && Wall.bBlockingHit)
		{
			OutWhy = "a barrier lies between it and the human";
			return false;
		}
		OutSpot = Ground.ImpactPoint;
		return true;
	}

	// Why the companion is not yet standing at its recall destination, empty once it is: alive, released, on the destination's
	// gravity, grounded where it was put, clear of geometry, near the human and in the human's room.
	FString ArrivalProblem(AHazePlayerCharacter Companion, AHazePlayerCharacter Human, FItoRecallArrival Arrival, FString CompanionRoom, FString HumanRoom)
	{
		if (IsPlayerDead(Companion))
			return "the companion died";
		if (Companion.GetAttachParentActor() != nullptr)
			return "the companion is attached to " + ItoLog::Describe(Companion.GetAttachParentActor());
		if (Companion.MovementWorldUp.DotProduct(Arrival.Up) < 0.9f)
			return "its gravity " + ItoLog::Location(Companion.MovementWorldUp) + " is not the destination's " + ItoLog::Location(Arrival.Up);
		const float Drift = Companion.ActorLocation.Distance(Arrival.Target);
		if (Drift > ArrivalDrift)
			return "it is " + int(Drift) + " uu from the destination (fell or was pushed)";
		const float Apart = Companion.ActorLocation.Distance(Human.ActorLocation);
		if (Apart > ArrivalReach)
			return "it is " + int(Apart) + " uu from the human";
		if (!CompanionRoom.IsEmpty() && !HumanRoom.IsEmpty() && CompanionRoom != HumanRoom)
			return "it stands in " + CompanionRoom + ", the human in " + HumanRoom;
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Companion);
		if (Movement == nullptr || !Movement.IsGrounded())
			return "it is not standing on a floor";
		FHitResult Blocked;
		if (CapsuleBlocked(Companion, Companion.ActorLocation, Companion.MovementWorldUp, Blocked))
			return "its capsule overlaps " + ItoLog::Describe(Blocked.Actor);
		return "";
	}

	// The character's capsule standing at these feet, both players ignored: blocked inside a wall or a floor.
	bool CapsuleBlocked(AHazePlayerCharacter Character, FVector Feet, FVector Up, FHitResult& OutBlocked)
	{
		TArray<AActor> Ignore;
		Ignore.Add(Character);
		Ignore.Add(Character.OtherPlayer);
		const float HalfHeight = Character.CapsuleComponent.GetScaledCapsuleHalfHeight();
		const float Radius = Character.CapsuleComponent.GetScaledCapsuleRadius() - 2.f;
		const FVector Centre = Feet + Up * (HalfHeight + ClearanceLift);
		const FVector Span = Up * FMath::Max(0.f, HalfHeight - Radius - ClearanceLift);
		if (!System::SphereTraceSingle(Centre - Span, Centre + Span, Radius, ETraceTypeQuery::Visibility, false, Ignore,
			EDrawDebugTrace::None, OutBlocked, true))
			return false;
		return OutBlocked.bBlockingHit;
	}

	// Behind and beside the anchor first, nearest first.
	TArray<FVector> Candidates(AHazePlayerCharacter Human, FVector Anchor)
	{
		TArray<FVector> Points;
		TArray<float> Distances;
		Distances.Add(260.f);
		Distances.Add(380.f);
		Distances.Add(520.f);
		TArray<float> Angles;
		Angles.Add(180.f);
		Angles.Add(135.f);
		Angles.Add(-135.f);
		Angles.Add(90.f);
		Angles.Add(-90.f);
		Angles.Add(45.f);
		Angles.Add(-45.f);
		const FVector Forward = Math::ConstrainVectorToPlane(Human.ActorForwardVector, Human.MovementWorldUp).GetSafeNormal();
		for (float Distance : Distances)
		{
			for (float Angle : Angles)
				Points.Add(Anchor + Forward.RotateAngleAxis(Angle, Human.MovementWorldUp) * Distance);
		}
		return Points;
	}
}
