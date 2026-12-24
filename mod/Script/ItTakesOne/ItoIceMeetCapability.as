import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoStation;
import ItTakesOne.ItoRecall;
import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoIceMeet;
import ItTakesOne.ItoStageCapability;
import Cake.LevelSpecific.SnowGlobe.Magnetic.PlayerAttraction.MagneticPlayerAttractionComponent;

// Runs on the human: the companion takes the ledge across and launches when the human does.
class UItoIceMeetCapability : UItoStageCapability
{
	const float StartDwell = 0.7f;
	const float SpotArrive = 120.f;
	const float LeftFor = 3.f;
	const float SwitchedSlack = 900.f;

	float SeenFor = 0.f;
	float AwayFor = 0.f;
	const float CrossLimit = 8.f;
	const float LandWithin = 200.f;
	float CrossSince = 0.f;
	bool bFlew = false;
	FVector Inward;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
		MoveOwner = "IceMeet";
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		SeenFor = 0.f;
		AwayFor = 0.f;
		JumpedAt = -100.f;
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		UItoIceMeetState State = UItoIceMeetState::Get();
		if (State != nullptr)
			End(State, "the human switched characters");
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UItoIceMeetState State = UItoIceMeetState::Get();
		AHazePlayerCharacter Companion = Player.OtherPlayer;
		if (State == nullptr || Companion == nullptr)
			return;
		if (Game::IsInLoadingScreen() || Player.bIsControlledByCutscene || Companion.bIsControlledByCutscene || !ItoIceMeet::Resolve(State, Player.ActorLocation))
		{
			End(State, "a cutscene, a level load or the cave was unloaded");
			return;
		}
		if (ItoRecall::IsPending() || ItoAssist::IsBusy() || !ItoCoopTask::Ready(Player) || !ItoCoopTask::Ready(Companion))
		{
			End(State, "the companion is not free for it");
			return;
		}
		State.Places = "human on " + ItoIceMeet::PlaceName(Player.ActorLocation) + ", companion on " + ItoIceMeet::PlaceName(Companion.ActorLocation);
		if (!State.bEngaged && (Crosses(State, Companion) || WaitsAhead(State, Companion)))
			return;
		if (!State.bEngaged && !Starts(State, Companion, DeltaTime))
			return;
		if (Leaves(State, Companion, DeltaTime))
			return;
		ItoAssist::NoteSeparation(State.Goal, "ice cave launch");
		ItoAssist::HoldPosition(Companion, State.Goal, "launches from the ledge across", false, ItoStation::SeparatedKind);
		if (ItoIceMeet::FellInGap(Companion.ActorLocation))
			Recover(Companion, State.Side);
		else if (!AnswersLaunch(State, Companion))
			TakeLedge(State, Companion);
	}

	// A companion left beyond the gap the human still has to cross is the anchor there, whoever brought it and however far apart they are.
	bool WaitsAhead(UItoIceMeetState State, AHazePlayerCharacter Companion)
	{
		if (IsStanding(Player))
			State.HumanRank = ItoIceMeet::RankOf(Player.ActorLocation);
		const int Theirs = ItoIceMeet::RankOf(Companion.ActorLocation);
		const bool bApart = State.bAhead || (IsStanding(Companion) && Companion.ActorLocation.Distance(Player.ActorLocation) > ItoIceMeet::LaunchNearest);
		if (State.HumanRank >= 0 && Theirs > State.HumanRank && bApart)
		{
			if (!State.bAhead && !ItoSolo::ShouldAdapt(State.Goal, "IceMeet"))
				return false;
			State.bAhead = true;
			ItoAssist::NoteSeparation(State.Goal, "waits across the gap");
			ItoAssist::HoldPosition(Companion, State.Goal, "keeps its side of the gap", false, ItoStation::SeparatedKind);
			ItoCompanionMove::Release(MoveOwner, "across the gap");
			const bool bComes = UMagneticPlayerAttractionComponent::Get(Companion).AttractionState != EMagneticPlayerAttractionState::Inactive;
			SetStep(State, Companion, bComes ? "Magnetic Launch" : "Waiting Across Gap", "on " + ItoIceMeet::PlaceName(Companion.ActorLocation));
			return true;
		}
		if (!State.bAhead)
			return false;
		if (State.HumanRank == ItoIceMeet::LedgeRank && Theirs == ItoIceMeet::LedgeRank)
		{
			State.bAhead = false;
			SeenFor = StartDwell;
			return false;
		}
		End(State, State.HumanRank < 0 ? "the human left the crossing" : "the human stands on the companion's side");
		return true;
	}

	bool Starts(UItoIceMeetState State, AHazePlayerCharacter Companion, float DeltaTime)
	{
		const EItoIceSide Theirs = ItoIceMeet::LedgeAt(Player.ActorLocation);
		bool bNeeded = IsOnLedge(Theirs) && IsStanding(Player);
		if (bNeeded && !ItoConfig::IsOn(ItoConfig::AutoCompanion))
			bNeeded = FlatDistance(Companion.ActorLocation, ItoIceMeet::LaunchSpot(ItoIceMeet::Opposite(Theirs), 0)) < SwitchedSlack;
		SeenFor = bNeeded ? SeenFor + DeltaTime : 0.f;
		if (SeenFor < StartDwell || !ItoSolo::ShouldAdapt(State.Goal, "IceMeet"))
			return false;
		State.bEngaged = true;
		State.bReady = false;
		AwayFor = 0.f;
		Face(State, ItoIceMeet::Opposite(Theirs));
		ItoLog::Info("IceMeet", ItoLog::PlayerName(Companion) + " takes the " + ItoIceMeet::SideName(State.Side) + " for " + ItoLog::PlayerName(Player));
		return true;
	}

	bool IsOnLedge(EItoIceSide Side) const
	{
		return Side == EItoIceSide::Left || Side == EItoIceSide::Right;
	}

	void Face(UItoIceMeetState State, EItoIceSide Side)
	{
		State.Side = Side;
		State.Stand = ItoIceMeet::LaunchSpot(Side, 0);
	}

	bool Leaves(UItoIceMeetState State, AHazePlayerCharacter Companion, float DeltaTime)
	{
		const EItoIceSide Theirs = ItoIceMeet::LedgeAt(Player.ActorLocation);
		if (Theirs == EItoIceSide::Island && IsStanding(Player) && IsStanding(Companion))
		{
			End(State, ItoIceMeet::OnIsland(Companion.ActorLocation) ? "both characters met on the island" : "the human is on the island");
			return true;
		}
		if (IsOnLedge(Theirs))
		{
			AwayFor = 0.f;
			if (Theirs == State.Side && IsStanding(Player))
				Face(State, ItoIceMeet::Opposite(Theirs));
			return false;
		}
		AwayFor += DeltaTime;
		if (AwayFor < LeftFor)
			return false;
		End(State, "the human left the ledges");
		return true;
	}

	void End(UItoIceMeetState State, FString Why)
	{
		Unaim();
		SeenFor = 0.f;
		if (!State.bEngaged && !State.bCrossing && !State.bAhead)
			return;
		State.bEngaged = false;
		State.bCrossing = false;
		State.bAhead = false;
		State.bReady = false;
		State.Step = "";
		State.Outcome = Why;
		ItoLog::Info("IceMeet", "ends: " + Why);
		ItoCompanionMove::Release(MoveOwner, Why);
		ItoAssist::EndSeparation(State.Goal, Why);
	}

	void SetStep(UItoIceMeetState State, AHazePlayerCharacter Companion, FString Step, FString Detail)
	{
		ItoAssist::NoteActivity(Step);
		if (State.Step == Step)
			return;
		State.Step = Step;
		ItoLog::Info("IceMeet", ItoLog::PlayerName(Companion) + ": " + Step + " (" + Detail + ")");
	}

	// The original way over a gap with one character across: the other launches to them, perches and jumps down.
	bool Crosses(UItoIceMeetState State, AHazePlayerCharacter Companion)
	{
		const float Now = Time::GetGameTimeSeconds();
		if (!State.bCrossing)
		{
			if (Now - State.AskedAt > ItoIceMeet::AskedFor || !IsStanding(Player) || !IsStanding(Companion) || !ItoConfig::IsOn(ItoConfig::AutoCompanion))
				return false;
			State.AskedAt = -100.f;
			if (!Sees(Companion.ActorLocation) || !ItoSolo::ShouldAdapt(State.Goal, "IceMeet"))
			{
				State.FailedAt = Now;
				return false;
			}
			const FVector Way = Player.ActorLocation - Companion.ActorLocation;
			Inward = FVector(Way.X, Way.Y, 0.f).GetSafeNormal();
			State.bCrossing = true;
			CrossSince = Now;
			bFlew = false;
		}
		UMagneticPlayerAttractionComponent Mine = UMagneticPlayerAttractionComponent::Get(Player);
		const EMagneticPlayerAttractionState Launch = Mine.AttractionState;
		bFlew = bFlew || Launch == EMagneticPlayerAttractionState::Perching || Launch == EMagneticPlayerAttractionState::LeavingPerch;
		const bool bDone = bFlew && Launch == EMagneticPlayerAttractionState::Inactive && IsStanding(Companion);
		if (bDone || Now - CrossSince > CrossLimit)
		{
			State.FailedAt = bDone ? State.FailedAt : Now;
			End(State, bDone ? "the companion crossed by its own launch" : "the launch to the human did not work");
			return true;
		}
		ItoAssist::NoteSeparation(State.Goal, "ice cave launch");
		ItoAssist::HoldPosition(Companion, State.Goal, "launches to the human", false, ItoStation::SeparatedKind);
		SetStep(State, Companion, bFlew ? "Landing by Partner" : "Magnetic Launch", "over the gap");
		if (bFlew)
		{
			Unaim();
			ItoCompanionMove::MoveToward(MoveOwner, "down beside the human", Player.ActorLocation + Inward * LandWithin, false, 40.f);
			return true;
		}
		ItoCompanionMove::MoveToward(MoveOwner, "at the gap", Companion.ActorLocation, false, SpotArrive);
		AimAt(Companion, Mine);
		if (Now - AimedAt > PadAimSettle)
			ItoCompanionMove::Hold(MoveOwner, ActionNames::PrimaryLevelAbility);
		return true;
	}

	// Half a second of charge is all the time the original gives the second launch, so the aim is taken before the human starts.
	bool AnswersLaunch(UItoIceMeetState State, AHazePlayerCharacter Companion)
	{
		UMagneticPlayerAttractionComponent Mine = UMagneticPlayerAttractionComponent::Get(Player);
		const bool bCalled = UMagneticPlayerAttractionComponent::Get(Companion).AttractionState == EMagneticPlayerAttractionState::Charging;
		const bool bLaunched = Mine.AttractionState != EMagneticPlayerAttractionState::Inactive;
		if (!bLaunched)
		{
			const bool bThere = IsStanding(Companion) && FlatDistance(Companion.ActorLocation, State.Stand) < SpotArrive;
			State.bReady = bThere && Reaches(State.Stand, Mine);
			if (!State.bReady)
				return false;
		}
		const bool bBoth = bLaunched && UMagneticPlayerAttractionComponent::Get(Companion).AttractionState != EMagneticPlayerAttractionState::Inactive;
		FString Step = bCalled || bLaunched ? "Magnetic Launch" : "Preparing Attraction";
		if (bBoth)
			Step = "Crossing Together";
		SetStep(State, Companion, Step, "from the " + ItoIceMeet::SideName(State.Side));
		ItoCompanionMove::MoveToward(MoveOwner, "at the ledge", Companion.ActorLocation, false, SpotArrive);
		AimAt(Companion, Mine);
		if (bCalled || Mine.AttractionState == EMagneticPlayerAttractionState::Charging)
			ItoCompanionMove::Hold(MoveOwner, ActionNames::PrimaryLevelAbility);
		return true;
	}

	bool Reaches(FVector Spot, UMagneticPlayerAttractionComponent Human) const
	{
		const FVector At = Player.ActorLocation;
		return ItoIceMeet::MeetsOverIsland(Spot, At) && Spot.Distance(At) < Human.GetDistance(EHazeActivationPointDistanceType::Selectable) && Sees(Spot);
	}

	bool Sees(FVector Spot) const
	{
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Player.OtherPlayer);
		FHitResult Hit;
		return !System::LineTraceSingle(Spot + FVector::UpVector * 150.f, Player.ActorCenterLocation, ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Hit, true);
	}

	void TakeLedge(UItoIceMeetState State, AHazePlayerCharacter Companion)
	{
		Unaim();
		ChooseStand(State);
		const FVector Here = Companion.ActorLocation;
		const float Left = FlatDistance(Here, State.Stand);
		if (Left < SpotArrive)
		{
			SetStep(State, Companion, "Waiting for Partner", "the human is not at the edge across yet");
			ItoCompanionMove::Release(MoveOwner, "at the ledge");
			return;
		}
		SetStep(State, Companion, "Taking Opposite Route", "to the " + ItoIceMeet::SideName(State.Side));
		const int Next = ItoIceMeet::NextStep(ItoIceMeet::AlongRoute(Here), State.Side);
		const int Final = State.Side == EItoIceSide::Right ? ItoIceMeet::LastNode() : 0;
		const bool bLast = Next == Final;
		const FVector Goal = bLast ? State.Stand : ItoIceMeet::Node(Next);
		if (!bLast && IsStanding(Companion) && ItoIceMeet::JumpsTo(Next, State.Side) && Time::GetGameTimeSeconds() - JumpedAt > JumpEvery)
		{
			JumpedAt = Time::GetGameTimeSeconds();
			ItoCompanionMove::MoveToward(MoveOwner, "across the gap", Goal, true, SpotArrive * 0.5f);
			ItoCompanionMove::Jump(MoveOwner, true, "across the gap");
			return;
		}
		WalkTo(Companion, Goal, Goal, "to the ledge across", SpotArrive * 0.5f, FlatDistance(Here, Goal) + float(FMath::Abs(Next - Final)) * 5000.f);
	}

	// Keeps the place it has while that one works, so it does not pace along the edge with the human.
	void ChooseStand(UItoIceMeetState State)
	{
		UMagneticPlayerAttractionComponent Human = UMagneticPlayerAttractionComponent::Get(Player);
		if (Reaches(State.Stand, Human))
			return;
		for (int Index = 0; Index < 3; ++Index)
		{
			const FVector Spot = ItoIceMeet::LaunchSpot(State.Side, Index);
			if (!Reaches(Spot, Human))
				continue;
			State.Stand = Spot;
			return;
		}
	}

	void Recover(AHazePlayerCharacter Companion, EItoIceSide Side)
	{
		const FVector Back = ItoIceMeet::Node(ItoIceMeet::NextStep(ItoIceMeet::AlongRoute(Companion.ActorLocation), ItoIceMeet::Opposite(Side)));
		Place(Companion, Back, Player.ActorLocation, "it fell on the way to the ledge");
	}
}
