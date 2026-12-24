import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoContext;

enum EItoAssistPhase
{
	Follow,
	Preparing,
	Engaging,
	Holding,
	Completing,
	Recovering
};

enum EItoAssistMode
{
	Auto,
	Manual,
	Hold
};

// One cooperative task at a time drives the companion; the normal follow logic stays out of the way while it does.
class UItoAssistState : UObjectTickable
{
	UObject Mechanism;
	FString MechanismName = "";
	FString Family = "";
	FString Role = "";
	EItoAssistPhase Phase = EItoAssistPhase::Follow;
	EItoAssistMode Mode = EItoAssistMode::Auto;
	EHazePlayer Owner = EHazePlayer::MAX;
	float PhaseStart = 0.f;
	float Acquired = 0.f;
	int Serial = 0;
	UObject AdapterData;
	TArray<FString> ReportedMechanisms;
	TArray<UObject> ReportedObjects;
	TArray<FString> ReportedAdapters;
	UObject HandOffRequest;
	float HandOffRequested = 0.f;
	bool bReleaseRequested = false;
	FVector2D Remote;
	UObject RemoteMechanism;
	FString RemoteFamily = "";
	float RemoteSeen = -100.f;
	UObject LoggedManual;
	float ValveAngle = 0.f;
	int ManualRequest = 0;
	bool bManualPending = false;
	float ManualRequested = -100.f;
	FString ManualDirection = "";
	TArray<FString> ManualRefusals;
	EHazePlayer LetGoPlayer = EHazePlayer::MAX;
	float LetGoRequested = -100.f;
	FString BackoffMechanism = "";
	float BackoffUntil = -100.f;
	TMap<FString, int> Strikes;
	int AssistRequest = 0;
	bool bAssistPending = false;
	float AssistRequested = -100.f;
	FString AssistSource = "";
	FString AssistPuzzle = "";
	TArray<FString> AssistRefusals;
	bool bAssistAttempt = false;
	bool bAssistGrant = false;
	bool bAssistTask = false;
	float AssistWindowUntil = -100.f;
	EHazePlayer RunPlayer = EHazePlayer::MAX;
	UObject RunMechanism;
	FString RunWhy = "";
	float RunSeen = -100.f;
	EHazePlayer StationOwner = EHazePlayer::MAX;
	UObject StationAnchor;
	FString StationAnchorName = "";
	FString StationWhy = "";
	float StationSince = -100.f;
	TArray<UObject> FinishedObjects;
	TArray<FString> FinishedResults;
	TArray<float> FinishedTimes;
	bool bStationChosen = false;
	FVector StationSpot;
	float StationReach = 0.f;
	FString StationKind = "";
	FString StationShort = "";
	FString StationReleased = "";
	UObject Separated;
	FString SeparatedName = "";
	float SeparatedSeen = -100.f;
	FString Activity = "";
	float ActivityAt = -100.f;
	UObject JoinTarget;
	float JoinSince = -100.f;
	float JoinSeen = -100.f;
	bool bJoinCleared = false;
	float JoinBlockedAt = -100.f;
};

namespace UItoAssistState
{
	UItoAssistState Get()
	{
		return Cast<UItoAssistState>(Game::GetSingleton(UItoAssistState::StaticClass()));
	}
};

namespace ItoAssist
{
	FString PhaseName(EItoAssistPhase Phase)
	{
		switch (Phase)
		{
			case EItoAssistPhase::Follow: return "follow";
			case EItoAssistPhase::Preparing: return "preparing";
			case EItoAssistPhase::Engaging: return "engaging";
			case EItoAssistPhase::Holding: return "holding";
			case EItoAssistPhase::Completing: return "completing";
			case EItoAssistPhase::Recovering: return "recovering";
		}
		return "unknown";
	}

	const float PreparingBudget = 30.f;
	const float JoinLapse = 0.5f;
	const float JoinGrace = 1.5f;
	const float BaseBackoff = 5.f;
	const float MaxBackoff = 40.f;

	float Now()
	{
		return Time::GetRealTimeSeconds();
	}

	EHazePlayer CharacterOf(AHazePlayerCharacter Player)
	{
		if (Player == nullptr)
			return EHazePlayer::MAX;
		return Player.IsMay() ? EHazePlayer::May : EHazePlayer::Cody;
	}

	// The companion when the task started: a task never moves to another character.
	AHazePlayerCharacter OwnerPlayer()
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || State.Phase == EItoAssistPhase::Follow || State.Owner == EHazePlayer::MAX)
			return nullptr;
		return State.Owner == EHazePlayer::May ? Game::GetMay() : Game::GetCody();
	}

	FString OwnerName()
	{
		return ItoLog::PlayerName(OwnerPlayer());
	}

	// A mechanism unloaded with its level leaves the lease without an owner; it is released here instead of blocking follow.
	bool IsBusy()
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || State.Phase == EItoAssistPhase::Follow)
			return false;
		if (!System::IsValid(State.Mechanism))
		{
			ItoLog::Warning("Assist", "mechanism " + State.MechanismName + " disappeared during " + State.Family + " (" + PhaseName(State.Phase) + "); back to follow");
			Clear(State);
			return false;
		}
		if (State.Phase == EItoAssistPhase::Preparing && State.Mode == EItoAssistMode::Auto && Now() - State.PhaseStart > PreparingBudget
			&& !Game::IsInLoadingScreen())
		{
			ForceClear("watchdog: still preparing after " + int(PreparingBudget) + " s without reaching the mechanism", BaseBackoff);
			return false;
		}
		return true;
	}

	bool Owns(UObject Mechanism)
	{
		UItoAssistState State = UItoAssistState::Get();
		return State != nullptr && Mechanism != nullptr && State.Phase != EItoAssistPhase::Follow && State.Mechanism == Mechanism;
	}

	UObject Data(UObject Mechanism)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || !Owns(Mechanism))
			return nullptr;
		return State.AdapterData;
	}

	FString ModeName(EItoAssistMode Mode)
	{
		if (Mode == EItoAssistMode::Manual)
			return "manual";
		if (Mode == EItoAssistMode::Hold)
			return "hold";
		return "auto";
	}

	FString Describe()
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || State.Phase == EItoAssistPhase::Follow)
			return "none";
		return State.Family + " as " + State.Role + " on " + State.MechanismName + " (" + PhaseName(State.Phase) + ", " + ModeName(State.Mode) + ")";
	}

	EItoAssistMode ModeOf(UObject Mechanism)
	{
		UItoAssistState State = UItoAssistState::Get();
		return Owns(Mechanism) ? State.Mode : EItoAssistMode::Auto;
	}

	FString CurrentFamily()
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || State.Phase == EItoAssistPhase::Follow)
			return "";
		return State.Family;
	}

	UObject CurrentMechanism()
	{
		UItoAssistState State = UItoAssistState::Get();
		return State != nullptr && State.Phase != EItoAssistPhase::Follow ? State.Mechanism : nullptr;
	}

	// A manual or held task is the human's choice: automatic tasks never replace it, even on the same mechanism.
	bool IsUserTask()
	{
		UItoAssistState State = UItoAssistState::Get();
		return IsBusy() && State.Mode != EItoAssistMode::Auto;
	}

	// A hold the human left the companion in keeps its place: no automatic regroup, only the companion command, a switch or its end.
	bool KeepsPlace()
	{
		UItoAssistState State = UItoAssistState::Get();
		return (IsBusy() && State.Mode == EItoAssistMode::Hold) || HoldsPosition(ItoSolo::GetCompanion());
	}

	// HoldPosition sits under the task lease: tasks run on top of it and the companion stays put again when they end, until the
	// human calls it, takes it back, leaves the puzzle or the anchor ends. A switch moves control, not the cooperative intent.
	void HoldPosition(AHazePlayerCharacter Holder, UObject Anchor, FString Why, bool bChosen, FString Kind = "Spot")
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || Holder == nullptr || !ItoSolo::IsSessionActive())
			return;
		const bool bSame = State.StationOwner == CharacterOf(Holder) && State.StationAnchor == Anchor;
		State.StationOwner = CharacterOf(Holder);
		State.StationAnchor = Anchor;
		State.StationAnchorName = Anchor != nullptr ? ItoLog::Describe(Anchor) : "its own spot";
		State.StationWhy = Why;
		State.bStationChosen = (State.bStationChosen && bSame) || bChosen;
		if (!bSame || Kind != StationStep)
			State.StationKind = Kind;
		AActor AnchorActor = Cast<AActor>(Anchor);
		State.StationShort = AnchorActor != nullptr ? AnchorActor.Name.ToString() : "its own spot";
		if (bSame)
			return;
		State.StationSince = Now();
		State.StationSpot = Holder.ActorLocation;
		State.StationReach = StationReachOf(Holder.ActorLocation, Anchor);
		ItoLog::Info("Station", ItoLog::PlayerName(Holder) + " holds position at " + ItoLog::Location(Holder.ActorLocation) + " for " + State.StationAnchorName
			+ ": " + Why + (bChosen ? " (left there by the human's switch)" : " (after a mechanism step)")
			+ "; Smart Follow, distance regroup and automatic recall wait, the companion command releases it");
	}

	float StationReachOf(FVector Location, UObject Anchor)
	{
		AActor Actor = Cast<AActor>(Anchor);
		return Actor != nullptr ? Location.Distance(Actor.ActorLocation) : 0.f;
	}

	// How much farther the holder is from its anchor (or its spot) than when it took the position: a launch or a fall.
	float StationDrift(AHazePlayerCharacter Holder)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (!HasStation() || Holder == nullptr)
			return 0.f;
		AActor Actor = Cast<AActor>(State.StationAnchor);
		if (Actor != nullptr && System::IsValid(Actor))
			return StationReachOf(Holder.ActorLocation, Actor) - State.StationReach;
		return Holder.ActorLocation.Distance(State.StationSpot);
	}

	bool HasStation()
	{
		UItoAssistState State = UItoAssistState::Get();
		return State != nullptr && State.StationOwner != EHazePlayer::MAX;
	}

	bool HoldsPosition(AHazePlayerCharacter Player)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || Player == nullptr || State.StationOwner != CharacterOf(Player))
			return false;
		if (!ItoSolo::IsCompanion(Player))
		{
			LeavePosition(ItoLog::PlayerName(Player) + " is the controlled character now");
			return false;
		}
		AActor Anchor = Cast<AActor>(State.StationAnchor);
		if (State.StationAnchor != nullptr && (!System::IsValid(State.StationAnchor) || (Anchor != nullptr && Anchor.IsActorBeingDestroyed())))
		{
			LeavePosition("its anchor " + State.StationAnchorName + " was unloaded");
			return false;
		}
		return true;
	}

	// The automatic "release and stay" after a time step; every other station is a strategic part of a puzzle.
	const FString StationStep = "TimeStep";

	FString StationKind()
	{
		UItoAssistState State = UItoAssistState::Get();
		return HasStation() ? State.StationKind : "";
	}

	bool StationIsStrategic()
	{
		return HasStation() && StationKind() != StationStep;
	}

	// Stable text for the behavior owner: no elapsed time, so the owner log does not repeat every second.
	FString DescribeStationOwner()
	{
		UItoAssistState State = UItoAssistState::Get();
		if (!HasStation())
			return "none";
		return "holding position at " + State.StationShort;
	}

	FString StationShortName()
	{
		UItoAssistState State = UItoAssistState::Get();
		return HasStation() ? State.StationShort : "";
	}

	FString StationReason()
	{
		UItoAssistState State = UItoAssistState::Get();
		return HasStation() ? State.StationWhy : "";
	}

	const int FinishedLimit = 16;

	// A mechanism whose own puzzle confirmed its end; a task that starts on it again takes the record back.
	void NoteFinished(UObject Mechanism, FString Result)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || Mechanism == nullptr)
			return;
		NoteRestarted(Mechanism);
		State.FinishedObjects.Add(Mechanism);
		State.FinishedResults.Add(Result);
		State.FinishedTimes.Add(Now());
		if (State.FinishedObjects.Num() > FinishedLimit)
			DropFinished(State, 0);
	}

	void NoteRestarted(UObject Mechanism)
	{
		UItoAssistState State = UItoAssistState::Get();
		const int Index = FinishedIndex(Mechanism);
		if (Index >= 0)
			DropFinished(State, Index);
	}

	void DropFinished(UItoAssistState State, int Index)
	{
		State.FinishedObjects.RemoveAt(Index);
		State.FinishedResults.RemoveAt(Index);
		State.FinishedTimes.RemoveAt(Index);
	}

	int FinishedIndex(UObject Mechanism)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || Mechanism == nullptr)
			return -1;
		for (int Index = 0; Index < State.FinishedObjects.Num(); ++Index)
		{
			if (State.FinishedObjects[Index] == Mechanism)
				return Index;
		}
		return -1;
	}

	bool IsFinished(UObject Mechanism)
	{
		return FinishedIndex(Mechanism) >= 0;
	}

	// Empty until the end has stood for Settled seconds and nobody works the mechanism again.
	FString FinishedResult(UObject Mechanism, float Settled)
	{
		UItoAssistState State = UItoAssistState::Get();
		const int Index = FinishedIndex(Mechanism);
		if (Index < 0 || Owns(Mechanism) || Now() - State.FinishedTimes[Index] < Settled)
			return "";
		return State.FinishedResults[Index];
	}

	// A separated puzzle refreshes itself while the pair is in its area; one not seen for this long is complete or unloaded.
	const float SeparationLapse = 1.5f;

	void NoteSeparation(UObject Puzzle, FString Name)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || Puzzle == nullptr)
			return;
		if (State.Separated != Puzzle || Time::GetGameTimeSeconds() - State.SeparatedSeen > SeparationLapse)
			ItoLog::Info("Station", "separated puzzle " + Name + " active: the characters work it from two places; Smart Follow, distance regroup and automatic recall stay out");
		State.Separated = Puzzle;
		State.SeparatedName = Name;
		State.SeparatedSeen = Time::GetGameTimeSeconds();
	}

	void EndSeparation(UObject Puzzle, FString Why)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || State.Separated != Puzzle)
			return;
		ItoLog::Info("Station", "separated puzzle " + State.SeparatedName + " ends: " + Why);
		State.Separated = nullptr;
		State.SeparatedName = "";
		if (StationAnchor() == Puzzle)
			LeavePosition(Why);
	}

	UObject SeparatedPuzzle()
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || State.Separated == nullptr || !System::IsValid(State.Separated) || Time::GetGameTimeSeconds() - State.SeparatedSeen > SeparationLapse)
			return nullptr;
		return State.Separated;
	}

	FString SeparationName()
	{
		UItoAssistState State = UItoAssistState::Get();
		return SeparatedPuzzle() != nullptr ? State.SeparatedName : "";
	}

	bool StationChosen()
	{
		UItoAssistState State = UItoAssistState::Get();
		return HasStation() && State.bStationChosen;
	}

	UObject StationAnchor()
	{
		UItoAssistState State = UItoAssistState::Get();
		return HasStation() ? State.StationAnchor : nullptr;
	}

	void LeavePosition(FString Why)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || State.StationOwner == EHazePlayer::MAX)
			return;
		const FString Holder = State.StationOwner == EHazePlayer::May ? "May" : "Cody";
		ItoLog::Info("Station", Holder + " leaves its position at " + State.StationAnchorName + " after " + int(Now() - State.StationSince) + " s: " + Why
			+ "; Smart Follow resumes");
		State.StationReleased = Holder + " from " + State.StationAnchorName + ": " + Why;
		State.StationOwner = EHazePlayer::MAX;
		State.StationAnchor = nullptr;
		State.StationAnchorName = "";
		State.StationWhy = "";
		State.StationKind = "";
		State.StationShort = "";
		State.bStationChosen = false;
	}

	FString DescribeStation()
	{
		UItoAssistState State = UItoAssistState::Get();
		if (!HasStation())
			return "none";
		return (State.StationOwner == EHazePlayer::May ? "May" : "Cody") + " at " + State.StationAnchorName + " for " + int(Now() - State.StationSince) + " s: "
			+ State.StationWhy + (State.bStationChosen ? " (left by the switch)" : " (after a mechanism step)");
	}

	FString LastStationRelease()
	{
		UItoAssistState State = UItoAssistState::Get();
		return State == nullptr || State.StationReleased.IsEmpty() ? "none" : State.StationReleased;
	}

	// A step state the owning adapter refreshes while it lasts (Holding Time, Waiting for Launch, Waiting for Clone).
	void NoteActivity(FString Text)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr)
			return;
		State.Activity = Text;
		State.ActivityAt = Now();
	}

	FString Activity(bool bRiding)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr)
			return "Following";
		if (Now() - State.ActivityAt <= 1.f)
			return State.Activity;
		if (IsBusy())
			return State.Family == "ClockworkTimeHold" ? "Holding Time" : (State.Phase == EItoAssistPhase::Holding ? "Waiting for Partner" : "Task: " + State.Family);
		if (HasStation())
			return bRiding ? "Holding Position (Riding Platform)" : "Holding Position";
		return bRiding ? "Riding Platform" : "Following";
	}

	void SetMode(UObject Mechanism, EItoAssistMode Mode, FString Why)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (!Owns(Mechanism) || State.Mode == Mode)
			return;
		ItoLog::Info("Assist", State.Family + " on " + State.MechanismName + ": " + ModeName(State.Mode) + " -> " + ModeName(Mode) + ": " + Why);
		State.Mode = Mode;
	}

	// The human holds one side of a double interaction alone: nothing else goes on without the companion on the other side.
	bool IsJoinPending()
	{
		UItoAssistState State = UItoAssistState::Get();
		return State != nullptr && State.JoinTarget != nullptr && Now() - State.JoinSeen < JoinLapse;
	}

	// The companion is inside something it has to leave first (a plant).
	void NoteJoinBlocked()
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State != nullptr)
			State.JoinBlockedAt = Now();
	}

	bool IsFreeToJoin()
	{
		UItoAssistState State = UItoAssistState::Get();
		return State != nullptr && !IsBusy() && Now() - State.JoinBlockedAt > JoinLapse;
	}

	// Asked every tick by the waiting interaction: the current task gets a moment to end by itself, then loses its lease.
	bool MakeRoomForJoin(UObject Interaction, AHazePlayerCharacter Companion)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || Companion == nullptr)
			return false;
		if (State.JoinTarget != Interaction || Now() - State.JoinSeen > JoinLapse)
		{
			State.JoinTarget = Interaction;
			State.JoinSince = Now();
			State.bJoinCleared = false;
		}
		State.JoinSeen = Now();
		if (IsBusy())
		{
			if (!State.bJoinCleared)
				ItoLog::Info("Assist", Describe() + " gives way: the human waits at " + ItoLog::Describe(Interaction));
			State.bJoinCleared = true;
			RequestRelease();
			RequestLetGo(Companion);
			// A rider first arrives and gets off by itself.
			if (Now() - State.JoinSince > JoinGrace && Companion.GetAttachParentActor() == nullptr)
				ForceClear("the human waits for the companion at " + ItoLog::Describe(Interaction));
			return false;
		}
		return IsFreeToJoin() && (!State.bJoinCleared || Companion.GetAttachParentActor() == nullptr);
	}

	void EndJoin(UObject Interaction)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State != nullptr && State.JoinTarget == Interaction)
			State.JoinTarget = nullptr;
	}

	bool Acquire(UObject Mechanism, FString Family, FString Role, FString Reason, UObject AdapterData = nullptr, EItoAssistMode Mode = EItoAssistMode::Auto)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || Mechanism == nullptr || !ItoSolo::IsSessionActive())
			return false;
		// Assist Puzzle is the human's explicit request: it works with Automatic Companion off and ignores the backoff of a
		// failed task, never the busy check.
		const bool bGranted = State.bAssistGrant;
		State.bAssistGrant = false;
		if (Mode == EItoAssistMode::Auto && !bGranted && !ItoConfig::IsOn(ItoConfig::AutoCompanion))
			return false;
		const FString Path = System::GetPathName(Mechanism);
		// A hold is the state the human left the companion in; only automatic tasks wait out a backoff.
		if (Mode == EItoAssistMode::Auto && !bGranted && Path == State.BackoffMechanism && Now() < State.BackoffUntil)
		{
			ItoLog::Limited("assist:backoff:" + Path, 10.f, "Assist", "refused " + Family + " on " + ItoLog::Describe(Mechanism) + " for "
				+ int(State.BackoffUntil - Now() + 1.f) + " s: its last task was cleared by a recall or release");
			return false;
		}
		if (Mode == EItoAssistMode::Auto && IsJoinPending() && State.JoinTarget != Mechanism)
			return false;
		if (IsBusy() && State.Mechanism != Mechanism)
		{
			ItoLog::Limited("assist:busy:" + System::GetPathName(Mechanism), 10.f, "Assist", "refused " + Family + " on " + ItoLog::Describe(Mechanism)
				+ ": the companion is busy with " + Describe());
			return false;
		}
		State.Mechanism = Mechanism;
		State.MechanismName = ItoLog::Describe(Mechanism);
		State.Family = Family;
		State.Role = Role;
		State.AdapterData = AdapterData;
		State.Mode = Mode;
		State.bAssistTask = bGranted;
		State.Owner = CharacterOf(ItoSolo::GetCompanion());
		State.Phase = EItoAssistPhase::Preparing;
		State.PhaseStart = Now();
		State.Acquired = State.PhaseStart;
		++State.Serial;
		ItoLog::Info("Assist", "start " + Family + " (" + ModeName(Mode) + ") owned by " + OwnerName() + ", companion role " + Role + ", on " + State.MechanismName + ": " + Reason);
		return true;
	}

	void SetPhase(UObject Mechanism, EItoAssistPhase Phase, FString Why)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (!Owns(Mechanism) || State.Phase == Phase)
			return;
		ItoLog::Info("Assist", State.Family + " " + PhaseName(State.Phase) + " -> " + PhaseName(Phase) + ": " + Why);
		State.Phase = Phase;
		State.PhaseStart = Now();
	}

	EItoAssistPhase PhaseOf(UObject Mechanism)
	{
		UItoAssistState State = UItoAssistState::Get();
		return Owns(Mechanism) ? State.Phase : EItoAssistPhase::Follow;
	}

	float PhaseTime(UObject Mechanism)
	{
		UItoAssistState State = UItoAssistState::Get();
		return Owns(Mechanism) ? Now() - State.PhaseStart : 0.f;
	}

	void Clear(UItoAssistState State)
	{
		State.Mechanism = nullptr;
		State.MechanismName = "";
		State.Family = "";
		State.Role = "";
		State.AdapterData = nullptr;
		State.bReleaseRequested = false;
		State.Mode = EItoAssistMode::Auto;
		State.bAssistTask = false;
		State.LoggedManual = nullptr;
		State.RemoteMechanism = nullptr;
		State.RemoteFamily = "";
		State.RemoteSeen = -100.f;
		State.Owner = EHazePlayer::MAX;
		State.Phase = EItoAssistPhase::Follow;
		State.PhaseStart = Now();
	}

	void ClearRemote()
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr)
			return;
		State.Remote = FVector2D::ZeroVector;
		State.RemoteMechanism = nullptr;
		State.RemoteFamily = "";
		State.RemoteSeen = -100.f;
		State.LoggedManual = nullptr;
		State.bManualPending = false;
		State.ManualRefusals.Empty();
	}

	// Ends whatever the companion is doing for a reason the task itself cannot see; adapters notice the lost lease.
	bool ForceClear(FString Why, float Backoff = 0.f)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || State.Phase == EItoAssistPhase::Follow)
			return false;
		FString Reason = Why;
		if (Backoff > 0.f && State.Mechanism != nullptr)
		{
			const FString Key = System::GetPathName(State.Mechanism);
			int Strike = 1;
			int Previous = 0;
			if (State.Strikes.Find(Key, Previous))
				Strike = Previous + 1;
			State.Strikes.Add(Key, Strike);
			State.BackoffMechanism = Key;
			State.BackoffUntil = Now() + FMath::Min(Backoff * float(1 << FMath::Min(Strike - 1, 3)), MaxBackoff);
			Reason += " (strike " + Strike + ", automatic tasks on it wait " + int(State.BackoffUntil - Now()) + " s)";
		}
		ItoLog::Info("Assist", "invalidated " + State.Family + " owned by " + OwnerName() + " on " + State.MechanismName + " after " + int(Now() - State.Acquired) + " s: " + Reason
			+ "; back to follow");
		Clear(State);
		return true;
	}

	// Automatic Companion was turned off: an automatic task ends unless it is already finishing the human's move.
	void EndAutomaticTaskIfOff()
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State != nullptr && State.Phase != EItoAssistPhase::Follow && State.Mode == EItoAssistMode::Auto && State.Phase != EItoAssistPhase::Completing
			&& !State.bAssistTask && !ItoConfig::IsOn(ItoConfig::AutoCompanion))
			ForceClear("Automatic Companion was turned off");
	}

	// The human asked the companion to keep holding what the human holds; the adapter of that family takes the request.
	void RequestHandOff(UObject Mechanism)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr)
			return;
		State.HandOffRequest = Mechanism;
		State.HandOffRequested = Now();
	}

	UObject TakeHandOffRequest()
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || State.HandOffRequest == nullptr)
			return nullptr;
		UObject Requested = State.HandOffRequest;
		State.HandOffRequest = nullptr;
		return Now() - State.HandOffRequested < 2.f ? Requested : nullptr;
	}

	void RequestRelease()
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State != nullptr && State.Phase != EItoAssistPhase::Follow)
			State.bReleaseRequested = true;
	}

	bool TakeReleaseRequest(UObject Mechanism)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (!Owns(Mechanism) || !State.bReleaseRequested)
			return false;
		State.bReleaseRequested = false;
		return true;
	}

	// D-pad of the human, published every tick by the human's control capability; zero when released.
	void SetRemoteInput(FVector2D Input)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State != nullptr)
			State.Remote = Input;
	}

	FVector2D RemoteInput()
	{
		UItoAssistState State = UItoAssistState::Get();
		return State != nullptr ? State.Remote : FVector2D::ZeroVector;
	}

	bool IsRemotePressed()
	{
		return RemoteInput().Size() > 0.1f;
	}

	// Adapters note the mechanism the companion operates each tick, so the D-pad knows it has somewhere to go.
	void NoteRemoteTarget(UObject Mechanism, FString Family)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || Mechanism == nullptr)
			return;
		State.RemoteMechanism = Mechanism;
		State.RemoteFamily = Family;
		State.RemoteSeen = Now();
	}

	bool HasRemoteTarget()
	{
		UItoAssistState State = UItoAssistState::Get();
		return State != nullptr && State.RemoteMechanism != nullptr && Now() - State.RemoteSeen < 0.5f;
	}

	FString RemoteTargetName()
	{
		UItoAssistState State = UItoAssistState::Get();
		if (!HasRemoteTarget())
			return "none";
		return State.RemoteFamily + " " + ItoLog::Describe(State.RemoteMechanism);
	}

	// A D-pad press with nothing under remote control: each family adapter tries to put the companion on a mechanism near
	// the human, without catalog targets or automatic aim.
	void RequestManual(FString Direction)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr)
			return;
		State.ManualRequest += 1;
		State.bManualPending = true;
		State.ManualRequested = Now();
		State.ManualDirection = Direction;
		State.ManualRefusals.Empty();
	}

	int PendingManual()
	{
		UItoAssistState State = UItoAssistState::Get();
		return State != nullptr && State.bManualPending ? State.ManualRequest : 0;
	}

	FString ManualDirection()
	{
		UItoAssistState State = UItoAssistState::Get();
		return State != nullptr && State.bManualPending ? State.ManualDirection : "";
	}

	void RefuseManual(FString Family, FString Reason)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State != nullptr && State.bAssistAttempt)
			RefuseAssist(Family, Reason);
		else if (State != nullptr && State.bManualPending)
			State.ManualRefusals.Add(Family + ": " + Reason);
	}

	void AcceptManual(FString Family, UObject Mechanism, FString Effect)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State != nullptr && State.bAssistAttempt)
		{
			AcceptAssist(Family, Mechanism, Effect);
			return;
		}
		if (State == nullptr || !State.bManualPending)
			return;
		State.bManualPending = false;
		ItoLog::Info("Remote", "D-pad " + State.ManualDirection + " acquired " + Family + " " + ItoLog::Describe(Mechanism) + " manually: " + Effect);
	}

	// The refusals of an unanswered request, once, after every adapter had a chance to answer.
	FString ExpireManualRequest()
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || !State.bManualPending || Now() - State.ManualRequested < 0.5f)
			return "";
		State.bManualPending = false;
		FString Reasons = "";
		for (FString Refusal : State.ManualRefusals)
			Reasons += (Reasons.IsEmpty() ? "" : "; ") + Refusal;
		return "no compatible mechanism for D-pad " + State.ManualDirection + " (" + (Reasons.IsEmpty() ? "no adapter for a mechanism near the human" : Reasons) + ")";
	}

	// ------------------------------------------------------------------ Assist Puzzle

	// The human asks the companion to do its part of the current puzzle now. Every family adapter sees the request; the
	// first one whose mechanism is the puzzle in context accepts it, the others leave a refusal reason.
	void RequestAssist(FString Source, FString Puzzle)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr)
			return;
		State.AssistRequest += 1;
		State.bAssistPending = true;
		State.AssistRequested = Now();
		State.AssistSource = Source;
		State.AssistPuzzle = Puzzle;
		State.AssistRefusals.Empty();
		State.AssistWindowUntil = Now() + AssistWindow;
		ItoContext::SetAssistResult("requested by " + Source + " for " + Puzzle, "");
	}

	const float AssistWindow = 10.f;

	// After an Assist Puzzle request, the cooperative families do the companion's part of what the human uses next, also with
	// Automatic Companion off.
	bool IsAssistWindowOpen()
	{
		UItoAssistState State = UItoAssistState::Get();
		return State != nullptr && Now() < State.AssistWindowUntil;
	}

	int PendingAssist()
	{
		UItoAssistState State = UItoAssistState::Get();
		return State != nullptr && State.bAssistPending ? State.AssistRequest : 0;
	}

	float AssistAge()
	{
		UItoAssistState State = UItoAssistState::Get();
		return State != nullptr && State.bAssistPending ? Now() - State.AssistRequested : 0.f;
	}

	// The next Acquire is the answer to the pending request.
	void GrantAssist()
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State != nullptr && State.bAssistPending)
			State.bAssistGrant = true;
	}

	bool IsAssistTask()
	{
		UItoAssistState State = UItoAssistState::Get();
		return IsBusy() && State.bAssistTask;
	}

	// A family that answers through its D-pad path: its manual refusals and acceptances answer the request instead.
	void BeginAssistAttempt()
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State != nullptr && State.bAssistPending)
		{
			State.bAssistAttempt = true;
			State.bAssistGrant = true;
		}
	}

	void EndAssistAttempt()
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr)
			return;
		State.bAssistAttempt = false;
		State.bAssistGrant = false;
	}

	void RefuseAssist(FString Family, FString Reason)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State != nullptr && State.bAssistPending)
			State.AssistRefusals.Add(Family + ": " + Reason);
	}

	void AcceptAssist(FString Family, UObject Mechanism, FString Action)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || !State.bAssistPending)
			return;
		State.bAssistPending = false;
		State.bAssistGrant = false;
		if (IsBusy() && State.Mechanism == Mechanism)
			State.bAssistTask = true;
		ItoLog::Info("Assist", "Assist Puzzle (" + State.AssistSource + ", " + State.AssistPuzzle + ") answered by " + Family + " on " + ItoLog::Describe(Mechanism)
			+ " after " + int((Now() - State.AssistRequested) * 1000.f) + " ms: " + Action);
		ItoContext::SetAssistResult(Family + ": " + Action, "");
		ItoContext::ShowToast("Companion assisting: " + Action, 3.f);
	}

	// The refusals of an unanswered request, once, after every adapter had a chance to answer.
	FString ExpireAssistRequest()
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || !State.bAssistPending || Now() - State.AssistRequested < 0.5f)
			return "";
		State.bAssistPending = false;
		State.bAssistGrant = false;
		FString Reasons = "";
		for (FString Refusal : State.AssistRefusals)
			Reasons += (Reasons.IsEmpty() ? "" : "; ") + Refusal;
		if (Reasons.IsEmpty())
			Reasons = "no adapter for " + State.AssistPuzzle + "; the companion takes its part of the cooperative mechanism the human uses in the next "
				+ int(AssistWindow) + " s";
		ItoContext::SetAssistResult("no assistance", Reasons);
		ItoContext::ShowToast("Assist Puzzle: " + ItoContext::ShortReason(Reasons), 4.f);
		return Reasons;
	}

	// One line per mechanism and manual session, never per frame.
	void NoteManual(UObject Mechanism, FString Family, FString Effect)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || State.LoggedManual == Mechanism)
			return;
		State.LoggedManual = Mechanism;
		ItoLog::Info("Remote", "manual assist on " + Family + " " + ItoLog::Describe(Mechanism) + ": " + Effect);
	}

	void ResetManualLog()
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State != nullptr)
			State.LoggedManual = nullptr;
	}

	// Capabilities that only leave on a pressed Cancel cannot see a Cancel set by script; they also leave while this is on.
	void RequestLetGo(AHazePlayerCharacter Player)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || Player == nullptr)
			return;
		State.LetGoPlayer = CharacterOf(Player);
		State.LetGoRequested = Now();
	}

	bool ShouldLetGo(AHazePlayerCharacter Player)
	{
		UItoAssistState State = UItoAssistState::Get();
		return State != nullptr && Player != nullptr && ItoSolo::IsCompanion(Player) && State.LetGoPlayer == CharacterOf(Player)
			&& Now() - State.LetGoRequested < 1.f;
	}

	// A mechanism that ends by itself within seconds (a pinball run, a launch) refreshes this every tick it holds the companion;
	// Recall waits for that end instead of breaking it.
	void NoteRun(AHazePlayerCharacter Player, UObject Mechanism, FString Why)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || Player == nullptr)
			return;
		State.RunPlayer = CharacterOf(Player);
		State.RunMechanism = Mechanism;
		State.RunWhy = Why;
		State.RunSeen = Now();
	}

	FString RunInProgress(AHazePlayerCharacter Player)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || Player == nullptr || State.RunPlayer != CharacterOf(Player) || Now() - State.RunSeen > 0.5f)
			return "";
		return State.RunWhy + " (" + ItoLog::Describe(State.RunMechanism) + ")";
	}

	bool IsHandOff()
	{
		UItoAssistState State = UItoAssistState::Get();
		return State != nullptr && State.Phase != EItoAssistPhase::Follow && State.Family.EndsWith("HandOff");
	}

	void Release(UObject Mechanism, FString Outcome)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (!Owns(Mechanism))
			return;
		ItoLog::Info("Assist", "end " + State.Family + " on " + State.MechanismName + " after " + int(Now() - State.Acquired) + " s: " + Outcome + "; back to follow");
		State.Strikes.Remove(System::GetPathName(Mechanism));
		Clear(State);
	}

	// Cooperative mechanisms are logged once each, with or without an adapter, so unsupported ones show up in the session log.
	void ReportMechanism(UObject Mechanism, FString Family, FString Adapter, FString Note)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || Mechanism == nullptr || !ItoSolo::IsSessionActive())
			return;
		if (State.ReportedObjects.Contains(Mechanism))
			return;
		const FString Key = System::GetPathName(Mechanism);
		const int Previous = State.ReportedMechanisms.FindIndex(Key);
		if (Previous >= 0)
		{
			State.ReportedObjects[Previous] = Mechanism;
			State.ReportedAdapters[Previous] = Adapter == "none" ? "none: " + Family + ", " + Note : Family + ": " + Note;
			return;
		}
		if (State.ReportedObjects.Num() >= 256)
		{
			State.ReportedObjects.RemoveAt(0);
			State.ReportedAdapters.RemoveAt(0);
			State.ReportedMechanisms.RemoveAt(0);
		}
		State.ReportedMechanisms.Add(Key);
		State.ReportedObjects.Add(Mechanism);
		State.ReportedAdapters.Add(Adapter == "none" ? "none: " + Family + ", " + Note : Family + ": " + Note);
		ItoLog::Info("CoopMechanism", Family + " " + ItoLog::Describe(Mechanism) + ", adapter " + Adapter + ", tier "
			+ ItoSolo::TierName(ItoSolo::TierOf(Adapter)) + ": " + Note);
	}

	// What ReportMechanism recorded for this mechanism: "Family: note", or "none: ..." for one without a solo adapter.
	FString ReportedAdapter(UObject Mechanism)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || Mechanism == nullptr)
			return "";
		const int Index = State.ReportedObjects.FindIndex(Mechanism);
		return Index < 0 ? "" : State.ReportedAdapters[Index];
	}

	// Reported cooperative mechanisms within reach, nearest first, as report lines.
	void ReportedAround(FVector Location, float Reach, TArray<FString>& OutLines)
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr)
			return;
		TArray<float> Distances;
		for (int Index = 0; Index < State.ReportedObjects.Num(); ++Index)
		{
			AActor Actor = Cast<AActor>(State.ReportedObjects[Index]);
			if (Actor == nullptr || Actor.IsActorBeingDestroyed())
				continue;
			const float Distance = Actor.ActorLocation.Distance(Location);
			if (Distance > Reach)
				continue;
			int At = 0;
			while (At < Distances.Num() && Distances[At] <= Distance)
				At += 1;
			Distances.Insert(Distance, At);
			OutLines.Insert(ItoLog::Describe(Actor) + ", " + int(Distance) + " uu: " + State.ReportedAdapters[Index], At);
		}
	}
}
