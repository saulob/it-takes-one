import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoStation;
import ItTakesOne.ItoRecall;
import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoMagnetCoop;
import ItTakesOne.ItoSaw;

// Runs on the human: while it works the forest saw, the companion takes the other side and answers each of its strokes.
class UItoSawCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::GamePlay;

	const FString MoveOwner = "Saw";
	const float StartReach = 1500.f;
	const float StartDwell = 0.7f;
	const float LeaveReach = 3500.f;
	const float LeaveTime = 3.f;
	const float Arrive = 110.f;
	const float StaySlack = 220.f;
	const float SprintOver = 900.f;
	const float Progress = 40.f;
	const float JumpAfter = 1.5f;
	const float JumpEvery = 1.2f;
	const float GiveUpAfter = 8.f;
	const float StuckPull = 2.f;
	const float MovingSpeed = 5.f;
	const int StuckTries = 3;

	AHazePlayerCharacter Player;
	float NearFor = 0.f;
	float AwayFor = 0.f;
	float BestLeft = 0.f;
	float ProgressAt = 0.f;
	float JumpedAt = -100.f;
	float HeldSince = -1.f;
	float MovedAt = 0.f;
	int Stuck = 0;
	bool bWalking = false;
	bool bAtSide = false;
	bool bMaySide = false;
	bool bLettingGo = false;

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

	// The strokes seen so far belong to the other character now.
	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		NearFor = 0.f;
		AwayFor = 0.f;
		HeldSince = -1.f;
		Stuck = 0;
		bWalking = false;
		bAtSide = false;
		bLettingGo = false;
		UItoSawState State = UItoSawState::Get();
		if (State != nullptr)
			State.HumanStroke = 0.f;
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		ItoCompanionMove::Release(MoveOwner, "the human switched characters");
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UItoSawState State = UItoSawState::Get();
		AHazePlayerCharacter Companion = Player.OtherPlayer;
		if (State == nullptr || Companion == nullptr)
			return;
		if (!ItoSaw::Resolve(State))
		{
			End(State, "the tree was unloaded");
			return;
		}
		if (State.Tree.bTreeIsCut)
		{
			if (ItoSaw::HeldBy(State.Tree, Companion) != nullptr || State.bEngaged)
				LetGo(State, Companion, "the tree is cut");
			End(State, "the tree is cut");
			return;
		}
		if (Game::IsInLoadingScreen() || Player.bIsControlledByCutscene || Companion.bIsControlledByCutscene)
		{
			End(State, "a cutscene or a level load");
			return;
		}
		WatchHuman(State);
		StepTurn(State, Companion, Engaged(State, DeltaTime));
	}

	void WatchHuman(UItoSawState State)
	{
		UMagnetGenericComponent Held = ItoSaw::HeldBy(State.Tree, Player);
		if (Held == nullptr)
			return;
		const float Mine = ItoSaw::StrokeOf(Held, Player);
		if (FMath::Abs(Mine) > ItoSaw::WeakStroke)
			State.HumanStroke = Mine;
	}

	bool Engaged(UItoSawState State, float DeltaTime)
	{
		const float Away = Player.ActorLocation.Distance(State.Tree.ActorLocation);
		const bool bPulls = ItoSaw::HeldBy(State.Tree, Player) != nullptr;
		NearFor = Away < StartReach ? NearFor + DeltaTime : 0.f;
		AwayFor = Away > LeaveReach ? AwayFor + DeltaTime : 0.f;
		if (AwayFor > LeaveTime || ItoAssist::PendingAssist() != 0)
		{
			State.bDismissed = false;
			State.bFallback = false;
			Stuck = 0;
		}
		if (ItoAssist::IsAssistWindowOpen() && Away < LeaveReach)
			State.bAssisted = true;
		const bool bAuto = ItoConfig::IsOn(ItoConfig::AutoCompanion) || State.bAssisted;
		if (State.bEngaged)
		{
			if (ItoRecall::IsPending())
			{
				State.bDismissed = true;
				End(State, "the companion command called it off");
			}
			else if (AwayFor > LeaveTime)
				End(State, "the human left the saw");
			else if (!bAuto)
				End(State, "Automatic Companion is off");
			return State.bEngaged;
		}
		if (!bAuto || State.bDismissed || State.bFallback || (!bPulls && NearFor < StartDwell) || !ItoSolo::ShouldAdapt(State.Tree, "TimberSaw"))
			return false;
		State.bEngaged = true;
		State.Pulls = 0;
		ItoLog::Info("Saw", ItoLog::PlayerName(Player.OtherPlayer) + " takes the other side of " + State.Tree.Name.ToString());
		return true;
	}

	void End(UItoSawState State, FString Why)
	{
		State.bAssisted = false;
		if (!State.bEngaged)
			return;
		State.bEngaged = false;
		State.Outcome = Why;
		State.Step = "";
		bWalking = false;
		bAtSide = false;
		ItoLog::Info("Saw", "the companion leaves the saw after " + State.Pulls + " pulls: " + Why);
		ItoCompanionMove::Release(MoveOwner, Why);
		ItoAssist::EndSeparation(State.Tree, Why);
	}

	// Also without Automatic Companion: a magnet the switch left on gives way to the human's stroke instead of cancelling it.
	void StepTurn(UItoSawState State, AHazePlayerCharacter Companion, bool bEngaged)
	{
		const float Now = Time::GetGameTimeSeconds();
		UMagnetGenericComponent Held = ItoSaw::HeldBy(State.Tree, Companion);
		if (Held == nullptr)
		{
			HeldSince = -1.f;
			bLettingGo = false;
		}
		else if (HeldSince < 0.f)
		{
			HeldSince = Now;
			MovedAt = Now;
			State.Pulls += bEngaged ? 1 : 0;
		}
		if (bEngaged)
		{
			ItoAssist::NoteSeparation(State.Tree, "saw " + State.Tree.Name.ToString());
			ItoAssist::HoldPosition(Companion, State.Tree, "draws the saw in turns with the human", false, ItoStation::SeparatedKind);
			if (!ItoCoopTask::Ready(Player) || !ItoCoopTask::Ready(Companion))
			{
				ItoCompanionMove::Release(MoveOwner, "a character is dead or respawning");
				return;
			}
			if (Held == nullptr)
				TakeSide(State, Companion, Now);
			if (!State.bEngaged)
				return;
		}
		UMagnetGenericComponent Magnet = Held != nullptr || !bEngaged || !bAtSide ? Held : ItoSaw::MagnetFor(State.Tree, Companion, State.HumanStroke);
		const float Mine = Magnet != nullptr ? ItoSaw::StrokeOf(Magnet, Companion) : 0.f;
		const bool bRoom = ItoSaw::HasRoom(Mine, State.Tree.SawPosition.Value, State.Tree.SawPosition.LowerBound, State.Tree.SawPosition.UpperBound);
		const EItoSawTurn Turn = ItoSaw::TurnFor(false, ItoSaw::HeldBy(State.Tree, Player) != nullptr, Held != nullptr, bAtSide && Magnet != nullptr, Mine,
			State.HumanStroke, bRoom, bEngaged && Held != nullptr ? Now - HeldSince : 0.f);
		if (Turn == EItoSawTurn::LetGo)
			LetGo(State, Companion, bRoom ? "the human draws the saw" : "the saw is at its end");
		if (!bEngaged)
			return;
		if (Turn != EItoSawTurn::Pull)
		{
			MovedAt = Now;
			if (bAtSide)
				SetStep(State, Companion, "Waiting for Partner", "the next stroke is the human's");
			return;
		}
		ItoMagnetCoop::Want(Companion, Magnet);
		SetStep(State, Companion, "Sawing", "answers the human's stroke");
		WatchPull(State, Companion, bRoom, Now);
	}

	// A magnet that is held but moves nothing, or is never taken, frees the human's own return stroke again.
	void WatchPull(UItoSawState State, AHazePlayerCharacter Companion, bool bRoom, float Now)
	{
		if (!bRoom || FMath::Abs(State.Tree.SawPosition.Velocity) > MovingSpeed)
			MovedAt = Now;
		if (Now - MovedAt < StuckPull)
			return;
		MovedAt = Now;
		Stuck += 1;
		State.LastMove = "pull " + State.Pulls + " moved nothing";
		LetGo(State, Companion, State.LastMove);
		if (Stuck >= StuckTries)
			FallBack(State, "its pulls do not move the saw");
	}

	void LetGo(UItoSawState State, AHazePlayerCharacter Companion, FString Why)
	{
		if (bLettingGo)
			return;
		bLettingGo = true;
		State.LastMove = "let go: " + Why;
		ItoAssist::RequestLetGo(Companion);
	}

	void FallBack(UItoSawState State, FString Why)
	{
		State.bFallback = true;
		End(State, Why + "; the human saws alone");
	}

	void TakeSide(UItoSawState State, AHazePlayerCharacter Companion, float Now)
	{
		const bool bTakesMay = ItoSaw::TakesMaySide(Companion.IsMay(), State.Tree.RedMagnet.ForwardVector, State.HumanStroke);
		const FVector Offset = Companion.ActorLocation - State.Tree.ActorLocation;
		const FVector Goal = ItoSaw::SideSpot(bTakesMay);
		const FVector Next = ItoSaw::WayTo(Offset, Goal);
		const FVector ToNext = Next - Offset;
		const FVector After = Goal - Next;
		const float Left = ToNext.Size2D() + After.Size2D();
		if (bTakesMay != bMaySide || Left > StaySlack)
			bAtSide = false;
		bMaySide = bTakesMay;
		if (Left < (bWalking ? Arrive : StaySlack))
			bAtSide = true;
		if (bAtSide)
		{
			bWalking = false;
			ItoCompanionMove::Release(MoveOwner, "at its side of the saw");
			return;
		}
		SetStep(State, Companion, "Approaching Saw", bTakesMay ? "to the side May pulls from" : "to the side Cody pulls from");
		if (!bWalking || Left < BestLeft - Progress)
		{
			bWalking = true;
			BestLeft = Left;
			ProgressAt = Now;
		}
		if (Now - ProgressAt > GiveUpAfter)
		{
			FallBack(State, "no way to its side");
			return;
		}
		ItoCompanionMove::MoveToward(MoveOwner, "to its side of the saw", State.Tree.ActorLocation + Next, Left > SprintOver, Arrive * 0.5f, 1.f, Left);
		if (Now - ProgressAt < JumpAfter || Now - JumpedAt < JumpEvery)
			return;
		JumpedAt = Now;
		ItoCompanionMove::Jump(MoveOwner, false, "over what stops it on the way to the saw");
	}

	void SetStep(UItoSawState State, AHazePlayerCharacter Companion, FString Step, FString Detail)
	{
		ItoAssist::NoteActivity(Step);
		if (State.Step == Step)
			return;
		const bool bTurns = (State.Step == "Sawing" || State.Step == "Waiting for Partner") && (Step == "Sawing" || Step == "Waiting for Partner");
		State.Step = Step;
		if (bTurns)
			ItoLog::Limited("saw:" + Step, 10.f, "Saw", ItoLog::PlayerName(Companion) + ": " + Step + " (" + Detail + ")");
		else
			ItoLog::Info("Saw", ItoLog::PlayerName(Companion) + ": " + Step + " (" + Detail + ")");
	}
}
