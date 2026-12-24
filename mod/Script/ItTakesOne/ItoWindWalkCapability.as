import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoStation;
import ItTakesOne.ItoRecall;
import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoSnowGlobe;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoIceMeet;
import ItTakesOne.ItoWindWalk;
import ItTakesOne.ItoStageCapability;
import Cake.LevelSpecific.SnowGlobe.Magnetic.PlayerAttraction.MagneticPlayerAttractionComponent;

// Runs on the human: the companion climbs ahead against the wind, waits at each post and carries a human who launched onto its back.
class UItoWindWalkCapability : UItoStageCapability
{
	const float StartDwell = 0.7f;
	const float LeftFor = 3.f;
	const float LostFor = 1.5f;
	const float PostArrive = 150.f;

	float SeenFor = 0.f;
	float AwayFor = 0.f;
	float LostTime = 0.f;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
		MoveOwner = "WindWalk";
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		SeenFor = 0.f;
		AwayFor = 0.f;
		LostTime = 0.f;
		JumpedAt = -100.f;
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		UItoWindWalkState State = UItoWindWalkState::Get();
		if (State != nullptr)
			End(State, "the human switched characters");
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UItoWindWalkState State = UItoWindWalkState::Get();
		AHazePlayerCharacter Companion = Player.OtherPlayer;
		if (State == nullptr || Companion == nullptr)
			return;
		if (Game::IsInLoadingScreen() || Player.bIsControlledByCutscene || Companion.bIsControlledByCutscene || !ItoWindWalk::Resolve(State))
		{
			End(State, "a cutscene, a level load or the climb was unloaded");
			return;
		}
		if (!ItoConfig::IsOn(ItoConfig::AutoCompanion) || ItoRecall::IsPending() || ItoAssist::IsBusy() || ItoIceMeet::CarriesRider(Companion)
			|| !ItoCoopTask::Ready(Player) || !ItoCoopTask::Ready(Companion))
		{
			End(State, "the companion is not free for it");
			return;
		}
		const float Climbed = ItoWindWalk::Reached(ItoWindWalk::Posts, ItoWindWalk::Along(Player.ActorLocation), Player.ActorLocation);
		if (!OnWay(State, Climbed, DeltaTime))
			return;
		ItoAssist::NoteSeparation(State.Goal, "climbs against the wind");
		ItoAssist::HoldPosition(Companion, State.Goal, "goes ahead in the wind", false, ItoStation::SeparatedKind);
		const float Theirs = ItoWindWalk::Along(Companion.ActorLocation);
		const EMagneticPlayerAttractionState Launch = UMagneticPlayerAttractionComponent::Get(Companion).AttractionState;
		State.bCarrying = Launch == EMagneticPlayerAttractionState::Perching;
		if (State.bCarrying)
			State.Post = ItoWindWalk::CarriesTo(State.Post, Theirs);
		else if (Launch != EMagneticPlayerAttractionState::Inactive)
		{
			SetStep(State, Companion, Launch == EMagneticPlayerAttractionState::Charging ? "Preparing Attraction" : "Magnetic Launch", "the human comes to it");
			ItoCompanionMove::Release(MoveOwner, "anchors the human's launch");
			return;
		}
		else if (IsStanding(Player) && Climbed >= 0.f)
			State.Post = ItoWindWalk::PostFor(State.Post, ItoWindWalk::Reached(State.Post, Climbed, Player.ActorLocation), Companion.ActorLocation.Distance(Player.ActorLocation));
		if (!Recovers(State, Companion, Theirs, DeltaTime))
			Climb(State, Companion, Theirs);
	}

	bool OnWay(UItoWindWalkState State, float Climbed, float DeltaTime)
	{
		const bool bOn = ItoWindWalk::OnClimb(Climbed) || (State.bCarrying && Climbed >= 0.f);
		if (State.bEngaged)
		{
			AwayFor = bOn ? 0.f : AwayFor + DeltaTime;
			if (AwayFor < LeftFor)
				return true;
			End(State, Climbed >= 0.f ? "the human is past the wind or before it" : "the human left the climb");
			return false;
		}
		SeenFor = bOn && IsStanding(Player) ? SeenFor + DeltaTime : 0.f;
		if (SeenFor < StartDwell || !ItoSolo::ShouldAdapt(State.Goal, "WindWalk"))
			return false;
		State.bEngaged = true;
		State.Post = ItoWindWalk::NextPost(FMath::Max(Climbed, ItoWindWalk::Along(Player.OtherPlayer.ActorLocation) - 1.f));
		AwayFor = 0.f;
		LostTime = 0.f;
		ItoLog::Info("WindWalk", ItoLog::PlayerName(Player.OtherPlayer) + " climbs ahead of " + ItoLog::PlayerName(Player) + ", first to post " + State.Post);
		return true;
	}

	void End(UItoWindWalkState State, FString Why)
	{
		SeenFor = 0.f;
		if (!State.bEngaged)
			return;
		State.bEngaged = false;
		State.bCarrying = false;
		State.Step = "";
		State.Outcome = Why;
		ItoLog::Info("WindWalk", "ends: " + Why);
		ItoCompanionMove::Release(MoveOwner, Why);
		ItoAssist::EndSeparation(State.Goal, Why);
	}

	void SetStep(UItoWindWalkState State, AHazePlayerCharacter Companion, FString Step, FString Detail)
	{
		ItoAssist::NoteActivity(Step);
		if (State.Step == Step)
			return;
		State.Step = Step;
		ItoLog::Info("WindWalk", ItoLog::PlayerName(Companion) + ": " + Step + " (" + Detail + ")");
	}

	bool Recovers(UItoWindWalkState State, AHazePlayerCharacter Companion, float Theirs, float DeltaTime)
	{
		LostTime = Theirs < 0.f ? LostTime + DeltaTime : 0.f;
		if (LostTime < LostFor || State.bCarrying)
			return false;
		LostTime = 0.f;
		const FVector Back = ItoWindWalk::Post(FMath::Max(State.Post - 1, 0));
		return Place(Companion, Back, ItoWindWalk::Post(State.Post), "it fell off the climb");
	}

	void Climb(UItoWindWalkState State, AHazePlayerCharacter Companion, float Theirs)
	{
		const FVector Here = Companion.ActorLocation;
		const FVector Final = ItoWindWalk::Post(State.Post);
		const float Left = FlatDistance(Here, Final);
		if (Left < PostArrive)
		{
			SetStep(State, Companion, "Waiting for Partner", "at post " + State.Post);
			ItoCompanionMove::Release(MoveOwner, "at its post");
			return;
		}
		if (ItoSnowGlobe::MagnetOf(Companion) != nullptr)
			ItoAssist::RequestLetGo(Companion);
		SetStep(State, Companion, State.bCarrying ? "Crossing Together" : "Walking Against Wind", "to post " + State.Post);
		const int Next = Theirs < 0.f ? State.Post : ItoWindWalk::NextStep(Theirs, State.Post);
		const FVector Goal = ItoWindWalk::Post(Next);
		const float Now = Time::GetGameTimeSeconds();
		if (IsStanding(Companion) && ItoWindWalk::JumpsTo(Next) && Now - JumpedAt > JumpEvery && Here.Distance(Goal) < 900.f)
		{
			JumpedAt = Now;
			ItoCompanionMove::MoveToward(MoveOwner, "over the step in the wind", Goal, true, PostArrive * 0.4f);
			ItoCompanionMove::Jump(MoveOwner, true, "over the step in the wind");
			return;
		}
		WalkTo(Companion, Goal, Final, "against the wind to post " + State.Post, PostArrive * 0.4f, FlatDistance(Here, Goal) + float(FMath::Abs(State.Post - Next)) * 5000.f);
	}
}
