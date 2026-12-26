import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;

// What the debug HUD and puzzle reports need beyond the live actors: the human's recent interactions and buttons, recent
// task rejections and completions, and the last report. Only recorded on events, never polled.
class UItoContextState : UObjectTickable
{
	AActor Interaction;
	FString InteractionKind = "";
	FString InteractionPlayer = "";
	float InteractionTime = -100.f;
	int InteractionSerial = 0;
	TArray<FString> Buttons;
	TArray<FString> Rejections;
	TArray<FString> Events;
	FString LastCompleted = "";
	FString LastReportId = "";
	FString LastReportResult = "";
	FString CaptureRequest = "";
	FString Toast = "";
	float ToastUntil = -1.f;
	AActor CrossingPlatform;
	bool bPlatformMoving = false;
	AActor HeldPiston;
	FString PistonState = "";
	FString HoseState = "";
	FString HosePlan = "";
	FString HoseFlight = "";
	FString LastFailure = "";
	FString CrossingState = "";
	FString Recovery = "";
	FString Stuck = "";
	FString RegroupBlock = "none";
	float StuckAt = -100.f;
	FString JumpState = "";
	FString HealthState = "";
	FString SpinnerState = "";
	FString RequestedAction = "";
	FString CurrentAction = "";
	FString CompanionInteraction = "";
	FString ActionTarget = "";
	FString RequestedAim = "";
	FString ActualAim = "";
	FString AssistResult = "";
	FString AssistFailure = "";
	float AssistFailureAt = -100.f;
	FString Section = "";
	TArray<FString> History;
	FString CombatState = "";
	TArray<FString> CombatEvents;
	int Revision = 0;
};

namespace UItoContextState
{
	UItoContextState Get()
	{
		return Cast<UItoContextState>(Game::GetSingleton(UItoContextState::StaticClass()));
	}
};

namespace ItoContext
{
	const int MaxButtons = 8;
	const int MaxRejections = 6;
	const int MaxEvents = 24;
	const int MaxHistory = 8;
	const int MaxCombatEvents = 10;

	float Now()
	{
		return Time::GetRealTimeSeconds();
	}

	FString Stamp()
	{
		return "[" + int(Now()) + " s]";
	}

	void Push(TArray<FString>& List, FString Entry, int Limit)
	{
		List.Add(Entry);
		while (List.Num() > Limit)
			List.RemoveAt(0);
	}

	void Changed(UItoContextState State)
	{
		State.Revision += 1;
	}

	void NoteEvent(FString Text)
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr)
			return;
		Push(State.Events, Stamp() + " " + Text, MaxEvents);
	}

	void NoteInteraction(AHazePlayerCharacter Player, AActor Actor, FString Kind)
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr || Actor == nullptr || !ItoSolo::IsSessionActive() || !ItoSolo::IsHuman(Player))
			return;
		State.Interaction = Actor;
		State.InteractionKind = Kind;
		State.InteractionPlayer = ItoLog::PlayerName(Player);
		State.InteractionTime = Now();
		State.InteractionSerial += 1;
		NoteEvent("human " + Kind + " on " + Actor.Name.ToString());
		Changed(State);
	}

	void NoteButton(FString Name, FString Device)
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr)
			return;
		Push(State.Buttons, Stamp() + " " + Name + " (" + Device + ")", MaxButtons);
		Changed(State);
	}

	void NoteRejection(FString Mechanism, FString Reason)
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr)
			return;
		const FString Entry = Mechanism + ": " + Reason;
		if (State.Rejections.Num() > 0 && State.Rejections[State.Rejections.Num() - 1].EndsWith(Entry))
			return;
		Push(State.Rejections, Stamp() + " " + Entry, MaxRejections);
		Changed(State);
	}

	void NoteCompleted(FString Task)
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr)
			return;
		State.LastCompleted = Stamp() + " " + Task;
		NoteEvent("completed " + Task);
		Changed(State);
	}

	// A new chapter section starts with an empty current context; what the previous one ended with moves to the history.
	void EnterSection(FString Section)
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr || Section.IsEmpty() || Section == State.Section)
			return;
		// The first known section names what is already happening; there is no earlier one to clear.
		if (State.Section.IsEmpty())
		{
			State.Section = Section;
			return;
		}
		Push(State.History, Stamp() + " " + State.Section + ": " + (State.LastCompleted.IsEmpty() ? "nothing completed" : "last completed " + State.LastCompleted)
			+ (State.AssistResult.IsEmpty() ? "" : ", assist " + State.AssistResult), MaxHistory);
		ItoLog::Info("Context", "section " + State.Section + " -> " + Section + ": its status, completions and rejections move to the history");
		NoteEvent("section " + Section);
		State.Section = Section;
		State.CombatState = "";
		State.CombatEvents.Empty();
		State.CrossingPlatform = nullptr;
		State.bPlatformMoving = false;
		State.Recovery = "";
		State.LastCompleted = "";
		State.AssistResult = "";
		State.AssistFailure = "";
		State.Rejections.Empty();
		State.HeldPiston = nullptr;
		State.PistonState = "";
		State.HoseState = "";
		State.HosePlan = "";
		State.HoseFlight = "";
		State.CrossingState = "";
		State.Stuck = "";
		State.RequestedAction = "";
		State.CurrentAction = "";
		State.CompanionInteraction = "";
		State.ActionTarget = "";
		Changed(State);
	}

	void NoteRegroupBlock(FString Why)
	{
		UItoContextState State = UItoContextState::Get();
		if (State != nullptr)
			State.RegroupBlock = Why;
	}

	FString RegroupBlock()
	{
		UItoContextState State = UItoContextState::Get();
		return State == nullptr ? "none" : State.RegroupBlock;
	}

	void NoteStuck(FString Why)
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr)
			return;
		State.Stuck = Why;
		State.StuckAt = Now();
		Changed(State);
	}

	FString RecentStuck(float Within)
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr || Now() - State.StuckAt > Within)
			return "";
		return State.Stuck;
	}

	void ShowToast(FString Text, float Seconds)
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr)
			return;
		State.Toast = Text;
		State.ToastUntil = Now() + Seconds;
		Changed(State);
	}

	FString Toast()
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr || Now() > State.ToastUntil)
			return "";
		return State.Toast;
	}

	void SetPiston(AActor Piston, FString PistonState)
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr || (State.HeldPiston == Piston && State.PistonState == PistonState))
			return;
		State.HeldPiston = Piston;
		State.PistonState = PistonState;
		Changed(State);
	}

	void SetHose(FString HoseState)
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr || State.HoseState == HoseState)
			return;
		State.HoseState = HoseState;
		Changed(State);
	}

	void SetHosePlan(FString Plan)
	{
		UItoContextState State = UItoContextState::Get();
		if (State != nullptr)
			State.HosePlan = Plan;
	}

	void SetHoseFlight(FString Flight)
	{
		UItoContextState State = UItoContextState::Get();
		if (State != nullptr)
			State.HoseFlight = Flight;
	}

	// Kept across new attempts and sections until another failure replaces it.
	void NoteFailure(FString Text)
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr || Text.IsEmpty())
			return;
		State.LastFailure = Stamp() + " " + (State.Section.IsEmpty() ? "" : State.Section + ": ") + Text;
		NoteEvent("failure " + Text);
	}

	bool RidingPlatform()
	{
		UItoContextState State = UItoContextState::Get();
		return State != nullptr && State.bPlatformMoving && State.CrossingPlatform != nullptr && !State.CrossingPlatform.IsActorBeingDestroyed();
	}

	bool CarriedByPlatform(AHazePlayerCharacter Player)
	{
		UItoContextState State = UItoContextState::Get();
		return Player != nullptr && RidingPlatform() && Player.GetAttachParentActor() == State.CrossingPlatform;
	}

	void PlatformPhase(AActor Platform, FString Phase, bool bMoving)
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr)
			return;
		State.CrossingPlatform = Platform;
		State.bPlatformMoving = bMoving;
		SetCrossing(Phase);
		if (Phase.IsEmpty())
			return;
		NoteEvent("platform " + Phase);
		ItoLog::Info("Platform", Phase + (Platform != nullptr ? ": " + ItoLog::Describe(Platform) : ""));
	}

	// One line per softlock decision, so a report can tell what waited for whom and what the mod did about it.
	void NoteRecovery(UObject Mechanism, FString Dependency, FString Waiting, FString Attempt, FString Result)
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr)
			return;
		State.Recovery = Stamp() + " " + ItoLog::Describe(Mechanism) + "; depends on " + Dependency + "; waiting for " + Waiting
			+ "; attempt: " + Attempt + "; result: " + Result;
		NoteEvent("recovery " + Attempt + ": " + Result);
		ItoLog::Info("Recovery", State.Recovery);
		Changed(State);
	}

	void ClearCombat()
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr || (State.CombatState.IsEmpty() && State.CombatEvents.Num() == 0))
			return;
		State.CombatState = "";
		State.CombatEvents.Empty();
		Changed(State);
	}

	void SetCrossing(FString CrossingState)
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr || State.CrossingState == CrossingState)
			return;
		State.CrossingState = CrossingState;
		Changed(State);
	}

	void SetJumps(FString JumpState)
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr || State.JumpState == JumpState)
			return;
		State.JumpState = JumpState;
		Changed(State);
	}

	void SetHealth(FString HealthState)
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr || State.HealthState == HealthState)
			return;
		State.HealthState = HealthState;
		Changed(State);
	}

	void SetSpinner(FString SpinnerState)
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr || State.SpinnerState == SpinnerState)
			return;
		State.SpinnerState = SpinnerState;
		Changed(State);
	}

	void SetAction(FString Requested, FString Current, FString Interaction, FString Target)
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr || (State.RequestedAction == Requested && State.CurrentAction == Current && State.CompanionInteraction == Interaction
			&& State.ActionTarget == Target))
			return;
		State.RequestedAction = Requested;
		State.CurrentAction = Current;
		State.CompanionInteraction = Interaction;
		State.ActionTarget = Target;
		Changed(State);
	}

	void SetAim(FString Requested, FString Actual)
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr || (State.RequestedAim == Requested && State.ActualAim == Actual))
			return;
		State.RequestedAim = Requested;
		State.ActualAim = Actual;
		Changed(State);
	}

	const float FailureShown = 30.f;

	// A failure explains what just happened; an old one would describe a situation that is over.
	void ExpireAssistFailure()
	{
		UItoContextState State = UItoContextState::Get();
		if (State != nullptr && !State.AssistFailure.IsEmpty() && Now() - State.AssistFailureAt > FailureShown)
			State.AssistFailure = "";
	}

	void SetAssistResult(FString Result, FString Failure)
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr)
			return;
		State.AssistResult = Stamp() + " " + Result;
		State.AssistFailure = Failure;
		State.AssistFailureAt = Now();
		NoteFailure(Failure);
		Changed(State);
	}

	// Combat assistance: the current engagement, and its relevant events (target, shot, impact, ignition, damage, result).
	void SetCombat(FString CombatState, FString Event)
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr)
			return;
		if (!CombatState.IsEmpty())
			State.CombatState = CombatState;
		if (!Event.IsEmpty())
			Push(State.CombatEvents, Stamp() + " " + Event, MaxCombatEvents);
		Changed(State);
	}

	void SetReport(FString Id, FString Result)
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr)
			return;
		State.LastReportId = Id;
		State.LastReportResult = Result;
		Changed(State);
	}

	bool IsCapturing()
	{
		UItoContextState State = UItoContextState::Get();
		return State != nullptr && State.LastReportResult == "capturing";
	}

	// The menu asks for a report; the HUD takes the request once the menu is gone.
	void RequestCapture(FString Source)
	{
		UItoContextState State = UItoContextState::Get();
		if (State != nullptr)
			State.CaptureRequest = Source;
	}

	FString TakeCaptureRequest()
	{
		UItoContextState State = UItoContextState::Get();
		if (State == nullptr)
			return "";
		const FString Source = State.CaptureRequest;
		State.CaptureRequest = "";
		return Source;
	}

	int Revision()
	{
		UItoContextState State = UItoContextState::Get();
		return State != nullptr ? State.Revision : 0;
	}

	// The first refusal, short enough for one toast line.
	FString ShortReason(FString Reasons)
	{
		FString First = Reasons;
		const int Split = Reasons.Find("; ");
		if (Split > 0)
			First = Reasons.Left(Split);
		return First.Len() <= 90 ? First : First.Left(87) + "...";
	}

	// Newest first and whole entries only, so a length limit drops the oldest ones.
	FString JoinRecent(TArray<FString> List, FString Separator, int Limit)
	{
		FString Text = "";
		for (int Index = List.Num() - 1; Index >= 0; --Index)
		{
			const FString Entry = (Text.IsEmpty() ? "" : Separator) + List[Index];
			if (!Text.IsEmpty() && Text.Len() + Entry.Len() > Limit)
				break;
			Text += Entry;
		}
		return Text;
	}

	FString Join(TArray<FString> List, FString Separator)
	{
		FString Text = "";
		for (const FString& Entry : List)
			Text += (Text.IsEmpty() ? "" : Separator) + Entry;
		return Text;
	}
}
