import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;

struct FItoAtticCast
{
	UObject Target;
	float AskedAt = -100.f;
	float FiredAt = -100.f;
	int Fired = 0;
	int Landed = 0;
};

class UItoAtticState : UObjectTickable
{
	FString Puzzle = "";
	FString Phase = "";
	FString HumanRole = "";
	FString CompanionRole = "";
	FString Waiting = "";
	FString Condition = "";
	FString Platform = "";
	UObject Mechanism;
	float SeenAt = -100.f;
	FString Logged = "";
	FItoAtticCast Shout;
	FItoAtticCast Throw;
	FString Completed = "";
	int Recoveries = 0;
	FString Recovery = "";
	float WatchedAt = -100.f;
	AHazePlayerCharacter Watched;
	float PlayingAt = -100.f;
	float PressingAt = -100.f;
	FString Club = "";
	FString Show = "";
	AHazePlayerCharacter Walker;
	float WalkSeenAt = -100.f;
	int TransferWalk = 0;
	int TransferTries = 0;
	FString Transfer = "";
	float DuetAt = -100.f;
	float DuetBoth = 0.f;
	bool bDuetDone = false;
	TArray<float> DuetAsked;
	TArray<bool> DuetAsking;
	TArray<bool> DuetHolding;
	TArray<float> DuetProgress;
};

namespace UItoAtticState
{
	UItoAtticState Get()
	{
		return Cast<UItoAtticState>(Game::GetSingleton(UItoAtticState::StaticClass()));
	}
};

// The Attic step the pair works on, and the companion's own ability asked for by that step.
namespace ItoAttic
{
	const float StepLapse = 0.5f;
	const float AskLapse = 0.3f;

	const FString HatchPuzzle = "Rehearsal hatch";
	const FString AmplifierPuzzle = "Portable speaker";
	const FString PadPuzzle = "Speaker launch pad";
	const FString StudioPuzzle = "Studio A platform";
	const FString FlutePuzzle = "Flute and swing rope";
	const FString DoorPuzzle = "Shout door";
	const FString BridgePuzzle = "Trumpet bridge";
	const FString ChimePuzzle = "Chime bridge";
	const FString LightPuzzle = "Light room";
	const FString ShowPuzzle = "Way to the stage";
	const FString ClubPuzzle = "DJ booth";
	const FString DuetPuzzle = "Final interaction";
	const float PlayLapse = 3.f;

	float Now()
	{
		return Time::GetRealTimeSeconds();
	}

	bool IsBusy()
	{
		UItoAtticState State = UItoAtticState::Get();
		return State != nullptr && !State.Puzzle.IsEmpty() && Now() - State.SeenAt < StepLapse && System::IsValid(State.Mechanism);
	}

	bool IsWorking(FString Puzzle)
	{
		UItoAtticState State = UItoAtticState::Get();
		return IsBusy() && State.Puzzle == Puzzle;
	}

	bool IsMechanism(UObject Mechanism)
	{
		UItoAtticState State = UItoAtticState::Get();
		return IsBusy() && State.Mechanism == Mechanism;
	}

	void NoteStep(UObject Mechanism, FString Puzzle, FString Phase, FString HumanRole, FString CompanionRole)
	{
		UItoAtticState State = UItoAtticState::Get();
		if (State == nullptr)
			return;
		State.Mechanism = Mechanism;
		State.Puzzle = Puzzle;
		State.Phase = Phase;
		State.HumanRole = HumanRole;
		State.CompanionRole = CompanionRole;
		State.SeenAt = Now();
		const FString Line = Puzzle + ", " + Phase + ": " + ItoLog::PlayerName(ItoSolo::GetHuman()) + " " + HumanRole + "; companion "
			+ ItoLog::PlayerName(ItoSolo::GetCompanion()) + " " + CompanionRole;
		if (Line == State.Logged)
			return;
		State.Logged = Line;
		ItoLog::Info("Attic", Line);
	}

	// Asked every tick while only the companion moves and the level frames it.
	void FrameCompanion()
	{
		UItoAtticState State = UItoAtticState::Get();
		if (State == nullptr)
			return;
		State.WatchedAt = Now();
		State.Watched = ItoSolo::GetCompanion();
	}

	bool WatchesCompanion()
	{
		UItoAtticState State = UItoAtticState::Get();
		return IsBusy() && Now() - State.WatchedAt < StepLapse && State.Watched == ItoSolo::GetCompanion();
	}

	// Refreshed while the companion can work in the DJ booth itself; without it the human still counts for both on the meter.
	void NotePlaying()
	{
		UItoAtticState State = UItoAtticState::Get();
		if (State != nullptr)
			State.PlayingAt = Now();
	}

	bool CompanionPlays()
	{
		UItoAtticState State = UItoAtticState::Get();
		return State != nullptr && Now() - State.PlayingAt < PlayLapse;
	}

	// The companion presses the mash button itself, so the original count of its presses stands.
	void NotePressing()
	{
		UItoAtticState State = UItoAtticState::Get();
		if (State != nullptr)
			State.PressingAt = Now();
	}

	bool PressesItself()
	{
		UItoAtticState State = UItoAtticState::Get();
		return State != nullptr && Now() - State.PressingAt < StepLapse;
	}

	// F5 lines of the nightclub and of the show, written by the capability that runs them.
	void ReportClub(FString Line)
	{
		UItoAtticState State = UItoAtticState::Get();
		if (State != nullptr)
			State.Club = Line;
	}

	void ReportShow(FString Line)
	{
		UItoAtticState State = UItoAtticState::Get();
		if (State != nullptr)
			State.Show = Line;
	}

	// The level holds the other character, so a switch would leave the human unable to move.
	FString SwitchRefusal(AHazePlayerCharacter From)
	{
		UItoAtticState State = UItoAtticState::Get();
		if (State == nullptr || Now() - State.WalkSeenAt > StepLapse || State.Walker != From)
			return "";
		return "only " + ItoLog::PlayerName(From) + " can move in this part of the show";
	}

	FString TransferText()
	{
		UItoAtticState State = UItoAtticState::Get();
		return State == nullptr || State.Transfer.IsEmpty() ? "none yet" : State.Transfer;
	}

	// Reported by both characters' original hold capabilities on every update of the last interaction.
	void NoteDuet(AHazePlayerCharacter Player, bool bAsks, bool bHolds, bool bFinished, float Progress, float DeltaTime)
	{
		UItoAtticState State = UItoAtticState::Get();
		if (State == nullptr || !ItoSolo::IsSessionActive())
			return;
		if (!IsDuet() || State.DuetAsked.Num() != 2)
			StartDuet(State);
		State.DuetAt = Now();
		const int Index = Player.IsMay() ? 0 : 1;
		State.DuetAsking[Index] = bAsks;
		State.DuetHolding[Index] = bHolds;
		State.DuetProgress[Index] = Progress;
		if (bAsks)
			State.DuetAsked[Index] += DeltaTime;
		if (Index == 0 && State.DuetHolding[0] && State.DuetHolding[1])
			State.DuetBoth += DeltaTime;
		if (State.bDuetDone || !bFinished || State.DuetProgress[0] < 1.f || State.DuetProgress[1] < 1.f)
			return;
		State.bDuetDone = true;
		NoteCompleted(DuetPuzzle, "both characters held to the end");
	}

	void StartDuet(UItoAtticState State)
	{
		State.DuetBoth = 0.f;
		State.bDuetDone = false;
		State.DuetAsked.Empty();
		State.DuetAsking.Empty();
		State.DuetHolding.Empty();
		State.DuetProgress.Empty();
		for (int Index = 0; Index < 2; ++Index)
		{
			State.DuetAsked.Add(0.f);
			State.DuetAsking.Add(false);
			State.DuetHolding.Add(false);
			State.DuetProgress.Add(0.f);
		}
	}

	bool IsDuet()
	{
		UItoAtticState State = UItoAtticState::Get();
		return State != nullptr && Now() - State.DuetAt < StepLapse;
	}

	bool DuetHolds(AHazePlayerCharacter Player)
	{
		return IsDuet() && UItoAtticState::Get().DuetHolding[Player.IsMay() ? 0 : 1];
	}

	FString DuetSide(UItoAtticState State, int Index)
	{
		FString Doing = State.DuetAsking[Index] ? " starts to hold" : " does not hold";
		if (State.DuetHolding[Index])
			Doing = " holds";
		return (Index == 0 ? "May" : "Cody") + Doing + ", asked " + int(State.DuetAsked[Index]) + " s, progress " + int(State.DuetProgress[Index] * 100.f) + "%";
	}

	FString DuetBlock(UItoAtticState State)
	{
		const int Human = ItoSolo::GetHuman() != nullptr && ItoSolo::GetHuman().IsMay() ? 0 : 1;
		if (State.bDuetDone)
			return "none, both finished";
		if (!State.DuetAsking[Human])
			return "the human is not holding the interaction button";
		if (!State.DuetHolding[Human])
			return "the human's hold is starting";
		return State.DuetHolding[1 - Human] ? "none" : "the companion's hold is starting";
	}

	FString DuetText()
	{
		UItoAtticState State = UItoAtticState::Get();
		if (State == nullptr || State.DuetAsked.Num() != 2)
			return "final interaction not started";
		return "final interaction: " + DuetSide(State, 0) + "; " + DuetSide(State, 1) + "; confirmed together " + int(State.DuetBoth) + " s; blocked by: " + DuetBlock(State);
	}

	FString DescribeClub()
	{
		UItoAtticState State = UItoAtticState::Get();
		return State != nullptr ? State.Club : "";
	}

	FString DescribeShow()
	{
		UItoAtticState State = UItoAtticState::Get();
		return State != nullptr ? State.Show : "";
	}

	FString StepName()
	{
		UItoAtticState State = UItoAtticState::Get();
		return IsBusy() ? State.Puzzle : "";
	}

	UObject StepMechanism()
	{
		UItoAtticState State = UItoAtticState::Get();
		return IsBusy() ? State.Mechanism : nullptr;
	}

	FString StepGoal()
	{
		UItoAtticState State = UItoAtticState::Get();
		return IsBusy() ? State.CompanionRole + ", waits for " + State.Waiting : "";
	}

	void SetWait(FString Waiting, FString Condition, FString Platform)
	{
		UItoAtticState State = UItoAtticState::Get();
		if (State == nullptr)
			return;
		State.Waiting = Waiting;
		State.Condition = Condition;
		State.Platform = Platform;
	}

	void NoteCompleted(FString Puzzle, FString Effect)
	{
		UItoAtticState State = UItoAtticState::Get();
		if (State == nullptr || State.Completed == Puzzle + ": " + Effect)
			return;
		State.Completed = Puzzle + ": " + Effect;
		ItoLog::Info("Attic", State.Completed);
	}

	void NoteRecovery(FString Why)
	{
		UItoAtticState State = UItoAtticState::Get();
		if (State == nullptr)
			return;
		State.Recoveries += 1;
		State.Recovery = Why;
		ItoLog::Info("Attic", "recovery " + State.Recoveries + ": " + Why);
	}

	bool IsAsked(FItoAtticCast Ask)
	{
		return Now() - Ask.AskedAt < AskLapse && Ask.AskedAt > Ask.FiredAt && System::IsValid(Ask.Target);
	}

	void AskShout(UObject Reaction)
	{
		UItoAtticState State = UItoAtticState::Get();
		if (State == nullptr)
			return;
		State.Shout.Target = Reaction;
		State.Shout.AskedAt = Now();
	}

	void AskThrow(UObject Impact)
	{
		UItoAtticState State = UItoAtticState::Get();
		if (State == nullptr)
			return;
		State.Throw.Target = Impact;
		State.Throw.AskedAt = Now();
	}

	// The song target the companion May shouts at now; null for a human May or without a request.
	UObject WantedShout(AHazePlayerCharacter Player)
	{
		UItoAtticState State = UItoAtticState::Get();
		if (State == nullptr || Player == nullptr || !Player.IsMay() || !ItoSolo::IsCompanion(Player) || !IsAsked(State.Shout))
			return nullptr;
		return State.Shout.Target;
	}

	UObject WantedThrow(AHazePlayerCharacter Player)
	{
		UItoAtticState State = UItoAtticState::Get();
		if (State == nullptr || Player == nullptr || !Player.IsCody() || !ItoSolo::IsCompanion(Player) || !IsAsked(State.Throw))
			return nullptr;
		return State.Throw.Target;
	}

	void NoteShoutFired()
	{
		UItoAtticState State = UItoAtticState::Get();
		if (State == nullptr)
			return;
		State.Shout.FiredAt = Now();
		State.Shout.Fired += 1;
	}

	void NoteThrowFired()
	{
		UItoAtticState State = UItoAtticState::Get();
		if (State == nullptr)
			return;
		State.Throw.FiredAt = Now();
		State.Throw.Fired += 1;
	}

	void NoteShoutLanded()
	{
		UItoAtticState State = UItoAtticState::Get();
		if (State != nullptr)
			State.Shout.Landed += 1;
	}

	void NoteThrowLanded()
	{
		UItoAtticState State = UItoAtticState::Get();
		if (State != nullptr)
			State.Throw.Landed += 1;
	}

	float SinceShout()
	{
		UItoAtticState State = UItoAtticState::Get();
		return State != nullptr ? Now() - State.Shout.FiredAt : 0.f;
	}

	float SinceThrow()
	{
		UItoAtticState State = UItoAtticState::Get();
		return State != nullptr ? Now() - State.Throw.FiredAt : 0.f;
	}

	FString DescribeCast(FString Ability, FItoAtticCast Ask)
	{
		if (!System::IsValid(Ask.Target))
			return "";
		UActorComponent Part = Cast<UActorComponent>(Ask.Target);
		const FString Name = Part != nullptr ? ItoLog::Describe(Part.Owner) : ItoLog::Describe(Ask.Target);
		return "; " + Ability + " at " + Name + (IsAsked(Ask) ? " requested" : " idle") + ", fired " + Ask.Fired + ", confirmed " + Ask.Landed;
	}

	// The F5 line.
	FString Describe()
	{
		UItoAtticState State = UItoAtticState::Get();
		if (State == nullptr || (!IsBusy() && State.Completed.IsEmpty()))
			return "";
		FString Line = "last completed " + (State.Completed.IsEmpty() ? "none" : State.Completed);
		if (IsBusy())
		{
			Line = State.Puzzle + ", " + State.Phase + "; human " + ItoLog::PlayerName(ItoSolo::GetHuman()) + " " + State.HumanRole + "; companion "
				+ ItoLog::PlayerName(ItoSolo::GetCompanion()) + " " + State.CompanionRole + "; mechanism " + ItoLog::Describe(State.Mechanism);
			if (!State.Platform.IsEmpty())
				Line += "; platform " + State.Platform;
			Line += DescribeCast("Powerful Song", State.Shout) + DescribeCast("Cymbal", State.Throw);
			Line += "; waits for " + State.Waiting + "; completes with " + State.Condition;
		}
		return Line + "; recoveries " + State.Recoveries + (State.Recovery.IsEmpty() ? "" : " (last: " + State.Recovery + ")");
	}
}
