import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoStation;
import ItTakesOne.ItoRecall;
import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoCabin;
import ItTakesOne.ItoStageCapability;

// Runs on the human: the companion walks into the cabin with the human, winds the key with them (AWindupKeyActor), stays inside
// while the cabin moves or is shut, and is free again once it has arrived.
class UItoCabinCapability : UItoStageCapability
{
	const float SpotArrive = 70.f;
	const float StayWithin = 260.f;
	const float EnterBudget = 6.f;
	const float LostAfter = 0.5f;

	float OutsideFor = 0.f;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
		MoveOwner = "Cabin";
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		OutsideFor = 0.f;
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		UItoCabinState State = UItoCabinState::Get();
		if (State != nullptr)
			End(State, "the human switched characters");
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UItoCabinState State = UItoCabinState::Get();
		AHazePlayerCharacter Companion = Player.OtherPlayer;
		if (State == nullptr || Companion == nullptr)
			return;
		if (Game::IsInLoadingScreen() || Player.bIsControlledByCutscene || Companion.bIsControlledByCutscene)
		{
			End(State, "a cutscene or a level load");
			return;
		}
		if (!ItoConfig::IsOn(ItoConfig::AutoCompanion) || ItoRecall::IsPending() || !ItoCoopTask::Ready(Player) || !ItoCoopTask::Ready(Companion))
		{
			End(State, "the companion is not free for it");
			return;
		}
		if (!ItoCabin::Resolve(State, Player.ActorLocation))
		{
			End(State, "the cabin was left or unloaded");
			return;
		}
		const bool bMoving = ItoCabin::IsMoving(State);
		const EItoCabinPhase Phase = ItoCabin::PhaseFor(ItoCabin::Contains(State, Player.ActorLocation), bMoving, State.Lever.IsFinished(), State.Lift != nullptr);
		if (Phase == EItoCabinPhase::None)
		{
			End(State, State.Phase == EItoCabinPhase::Riding ? "the cable car arrived" : "the human is out of the cabin");
			return;
		}
		if (!ItoSolo::ShouldAdapt(State.Lever, "Cabin"))
			return;
		if (State.Phase != Phase)
		{
			ItoLog::Info("Cabin", ItoLog::Describe(State.Lever) + ": " + ItoCabin::PhaseName(State.Phase) + " -> " + ItoCabin::PhaseName(Phase));
			State.Phase = Phase;
			OutsideFor = 0.f;
		}
		State.Goal = ItoCabin::SpotAwayFrom(State, Player.ActorLocation);
		const bool bInside = ItoCabin::Contains(State, Companion.ActorLocation);
		OutsideFor = bInside ? 0.f : OutsideFor + DeltaTime;
		if (bInside && !State.bAboard)
			ItoLog::Info("Cabin", ItoLog::PlayerName(Companion) + " is inside with " + ItoLog::PlayerName(Player));
		State.bAboard = bInside;
		if (Phase == EItoCabinPhase::Boarding)
			StepBoarding(State, Companion, bInside);
		else
			StepInside(State, Companion, bInside);
	}

	void End(UItoCabinState State, FString Why)
	{
		if (State.Phase == EItoCabinPhase::None)
			return;
		ItoLog::Info("Cabin", "ends: " + Why);
		State.Phase = EItoCabinPhase::None;
		State.bAboard = false;
		State.Step = "";
		State.Outcome = Why;
		ItoCompanionMove::Release(MoveOwner, Why);
		ItoAssist::EndSeparation(State.Lever, Why);
	}

	void SetStep(UItoCabinState State, AHazePlayerCharacter Companion, FString Step, FString Detail)
	{
		ItoAssist::NoteActivity(Step);
		if (State.Step == Step)
			return;
		State.Step = Step;
		ItoLog::Info("Cabin", ItoLog::PlayerName(Companion) + ": " + Step + " (" + Detail + ")");
	}

	void Keep(UItoCabinState State, AHazePlayerCharacter Companion, FString Why)
	{
		ItoAssist::NoteSeparation(State.Lever, "cabin");
		ItoAssist::HoldPosition(Companion, State.Lever, Why, false, ItoStation::SeparatedKind);
	}

	// The key seats the companion by itself, and Smart Follow knows the way through the door.
	void StepBoarding(UItoCabinState State, AHazePlayerCharacter Companion, bool bInside)
	{
		if (State.Lever.ItoHumanSince >= 0.f || ItoCoopTask::IsActive(State.Lever))
		{
			ItoCompanionMove::Release(MoveOwner, "the key takes over");
			SetStep(State, Companion, "Winding Key", "on the other handle");
			return;
		}
		if (bInside)
		{
			Keep(State, Companion, "waits inside for the key");
			TakeSpot(State, Companion, "Boarding Cabin");
			return;
		}
		SetStep(State, Companion, "Boarding Cabin", "follows the human through the door");
		if (OutsideFor < EnterBudget)
			return;
		Keep(State, Companion, "found no way through the door");
		Place(Companion, State.Goal, State.Lever.ActorLocation, "no way into the cabin");
	}

	void StepInside(UItoCabinState State, AHazePlayerCharacter Companion, bool bInside)
	{
		Keep(State, Companion, "stays in the cabin until it opens");
		if (bInside || OutsideFor < LostAfter)
		{
			TakeSpot(State, Companion, State.Phase == EItoCabinPhase::Riding ? "Riding Cable Car" : "Riding Lift");
			return;
		}
		Place(Companion, State.Goal, State.Lever.ActorLocation, "the cabin left without it");
	}

	void TakeSpot(UItoCabinState State, AHazePlayerCharacter Companion, FString Step)
	{
		const float Left = FlatDistance(Companion.ActorLocation, State.Goal);
		SetStep(State, Companion, Step, "beside the key");
		if (Left < StayWithin)
			ItoCompanionMove::Release(MoveOwner, "in place");
		else
			ItoCompanionMove::MoveToward(MoveOwner, "to its place in the cabin", State.Goal, false, SpotArrive);
	}
}
