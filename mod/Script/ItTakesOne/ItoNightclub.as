import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoMechanisms;
import ItTakesOne.ItoAttic;
import ItTakesOne.ItoRecall;
import Cake.LevelSpecific.Music.NightClub.DJDanceRevolutionManager;
import Cake.LevelSpecific.Music.NightClub.DJVinylPlayer;
import Cake.LevelSpecific.Music.NightClub.DJStandPendelum;
import Cake.LevelSpecific.Music.NightClub.DJStandType;
import Cake.LevelSpecific.Music.NightClub.RhythmActor;
import Cake.LevelSpecific.Music.NightClub.RhythmComponent;
import Cake.LevelSpecific.Music.NightClub.RhythmTempoActor;

// What each character fed into the Bass Drop Meter: index 0 May, 1 Cody.
class UItoNightclubState : UObjectTickable
{
	TArray<int> Hits;
	TArray<int> Misses;
	TArray<int> Stands;
	TArray<float> Meter;
};

namespace UItoNightclubState
{
	UItoNightclubState Get()
	{
		return Cast<UItoNightclubState>(Game::GetSingleton(UItoNightclubState::StaticClass()));
	}
};

// The companion's half of the DJ booth: it walks to a free station or dance platform and gives the original commands there.
class UItoNightclubCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::Input;
	default TickGroupOrder = 112;

	const FString ClubLevel = "/Game/Maps/Music/Nightclub/Music_Nightclub_BP";
	const float Arrive = 60.f;
	const float SharedFor = 1.f;
	const float HumanLapse = 15.f;
	const float HoldProgress = 0.7f;
	const float PressGap = 0.1f;
	const float MashEvery = 0.125f;
	const float SpinRate = 1.6f;
	const float LightEvery = 0.15f;
	const float PendulumEvery = 0.3f;
	const float PendulumBand = 0.4f;
	const float HitEarly = 0.05f;
	const float HitLate = 0.05f;
	const float DanceReach = 200.f;

	AHazePlayerCharacter Player;
	ADJDanceRevolutionManager Club;
	float NextScan = 0.f;
	float NextLine = 0.f;
	bool bPlaying = false;
	TArray<UObject> Heard;

	ADJVinylPlayer Stand;
	ARhythmActor Floor;
	float SharedSince = -1.f;
	float HumanSeenAt = -100.f;

	TArray<FName> Down;
	float PressedAt = -100.f;
	TArray<FName> ColumnNames;
	TArray<float> ColumnTimes;
	bool bStick = false;
	float SpinAngle = 0.f;
	float LightSide = 1.f;
	float LightAt = -100.f;
	FString Requested = "";
	FString Executed = "";
	int Presses = 0;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkActivation ShouldActivate() const
	{
		if (!ItoSolo::IsCompanion(Player))
			return EHazeNetworkActivation::DontActivate;
		return EHazeNetworkActivation::ActivateLocal;
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkDeactivation ShouldDeactivate() const
	{
		if (!ItoSolo::IsCompanion(Player))
			return EHazeNetworkDeactivation::DeactivateLocal;
		return EHazeNetworkDeactivation::DontDeactivate;
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		NextScan = 0.f;
		bPlaying = false;
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		ReleaseInputs();
		bPlaying = false;
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		LiftButtons();
		const float Now = ItoAttic::Now();
		if (Now >= NextScan)
		{
			NextScan = Now + 1.f;
			Club = Cast<ADJDanceRevolutionManager>(FindObject(nullptr, ItoMechanisms::PlacedPath(ClubLevel, "BP_DanceRevolutionManager_2")));
		}
		if (!IsUsable(Club) || !Club.bStartDJ || Club.CurrentRoundIndex < 0)
		{
			EndShift();
			return;
		}
		if (!bPlaying)
			BeginShift(Now);
		AHazePlayerCharacter Human = Player.OtherPlayer;
		if (HumanTakesPart(Human))
			HumanSeenAt = Now;
		if (!CanWork(Human))
		{
			ReleaseInputs();
			return;
		}
		if (ItoCoopTask::CanAct(Club))
			ItoAttic::NotePlaying();
		bool bWorked = false;
		if (Club.CurrentRoundInfo.bIsDanceRound)
			bWorked = StepDance(Human, Now);
		else
			bWorked = StepStations(Human, Now, DeltaTime);
		if (!bWorked)
			CentreStick();
		if (Now < NextLine)
			return;
		NextLine = Now + 0.5f;
		ItoAttic::ReportClub(ClubLine(Human, Now));
	}

	bool CanWork(AHazePlayerCharacter Human) const
	{
		return !ItoRecall::IsPending() && !Game::IsInLoadingScreen() && ItoCoopTask::Ready(Player) && ItoCoopTask::Ready(Human);
	}

	bool IsUsable(AActor Actor) const
	{
		return System::IsValid(Actor) && !Actor.IsActorBeingDestroyed();
	}

	void BeginShift(float Now)
	{
		bPlaying = true;
		HumanSeenAt = Now;
		Stand = nullptr;
		Floor = nullptr;
		SharedSince = -1.f;
		UItoNightclubState State = UItoNightclubState::Get();
		if (State != nullptr && (State.Hits.Num() == 0 || Club.CurrentRoundIndex == 0))
			ClearScores(State);
		for (ADJVinylPlayer Each : Club.DJStations)
			ListenToStand(Each);
		for (ARhythmActor Each : Club.DanceStations)
			ListenToFloor(Each);
	}

	void EndShift()
	{
		if (!bPlaying)
			return;
		bPlaying = false;
		ReleaseInputs();
		if (IsUsable(Club))
		{
			ItoCoopTask::Confirm(Club, "the bass drop");
			ItoAttic::ReportClub("last night: " + Scores());
			ItoAttic::NoteCompleted(ItoAttic::ClubPuzzle, Scores());
		}
	}

	// ------------------------------------------------------------------ who did what

	void ClearScores(UItoNightclubState State)
	{
		State.Hits.Empty();
		State.Misses.Empty();
		State.Stands.Empty();
		State.Meter.Empty();
		for (int Index = 0; Index < 2; ++Index)
		{
			State.Hits.Add(0);
			State.Misses.Add(0);
			State.Stands.Add(0);
			State.Meter.Add(0.f);
		}
	}

	void ListenToStand(ADJVinylPlayer Each)
	{
		if (Each == nullptr || Heard.Contains(Each))
			return;
		Heard.Add(Each);
		Each.OnSuccess.AddUFunction(this, n"StandWon");
	}

	void ListenToFloor(ARhythmActor Each)
	{
		if (Each == nullptr || Heard.Contains(Each))
			return;
		Heard.Add(Each);
		Each.OnTempoSuccess.AddUFunction(this, n"StepLanded");
		Each.OnRhythmHitFailed.AddUFunction(this, n"StepMissed");
	}

	UFUNCTION()
	private void StandWon(ADJVinylPlayer DJStand, AHazePlayerCharacter PlayerCharacter, float BassDropValue)
	{
		UItoNightclubState State = UItoNightclubState::Get();
		// Both characters hear the event; only the companion's capability counts it.
		if (State == nullptr || State.Hits.Num() == 0 || !ItoSolo::IsCompanion(Player))
			return;
		for (AHazePlayerCharacter Worker : DJStand.AvailablePlayers)
		{
			const int Index = Worker.IsMay() ? 0 : 1;
			State.Stands[Index] += 1;
			State.Meter[Index] += BassDropValue / DJStand.AvailablePlayers.Num();
		}
	}

	UFUNCTION()
	private void StepLanded(FRhythmTempoInfo TempoInfo)
	{
		UItoNightclubState State = UItoNightclubState::Get();
		ARhythmActor Stage = Cast<ARhythmActor>(TempoInfo.HitActor.RhythmActor);
		if (State == nullptr || State.Hits.Num() == 0 || !ItoSolo::IsCompanion(Player) || Stage == nullptr || Stage.CurrentDancer == nullptr)
			return;
		const int Index = Stage.CurrentDancer.IsMay() ? 0 : 1;
		State.Hits[Index] += 1;
		State.Meter[Index] += Stage.SuccessValue;
	}

	UFUNCTION()
	private void StepMissed(URhythmComponent RhythmComponent)
	{
		UItoNightclubState State = UItoNightclubState::Get();
		if (State == nullptr || State.Misses.Num() == 0 || !ItoSolo::IsCompanion(Player) || RhythmComponent == nullptr)
			return;
		ARhythmActor Stage = Cast<ARhythmActor>(RhythmComponent.RhythmActor);
		if (Stage == nullptr || Stage.CurrentDancer == nullptr)
			return;
		const int Index = Stage.CurrentDancer.IsMay() ? 0 : 1;
		State.Misses[Index] += 1;
	}

	// ------------------------------------------------------------------ inputs

	// A button stays down for one update, so every press is a new one for the original capabilities.
	void LiftButtons()
	{
		for (FName Action : Down)
			Player.SetCapabilityActionState(Action, EHazeActionState::Inactive);
		Down.Empty();
	}

	void PressButton(FName Action, FString Shown)
	{
		Player.SetCapabilityActionState(Action, EHazeActionState::Active);
		Down.Add(Action);
		Presses += 1;
		Executed = Shown;
	}

	void MoveStick(float X, float Y)
	{
		bStick = true;
		Player.SetCapabilityAttributeVector(AttributeVectorNames::RightStickRaw, FVector(X, Y, 0.f));
	}

	void CentreStick()
	{
		if (!bStick)
			return;
		bStick = false;
		Player.SetCapabilityAttributeVector(AttributeVectorNames::RightStickRaw, FVector::ZeroVector);
	}

	void ReleaseInputs()
	{
		LiftButtons();
		CentreStick();
	}

	// ------------------------------------------------------------------ the human's part

	bool HumanTakesPart(AHazePlayerCharacter Human) const
	{
		return StandOf(Human) != nullptr || FloorOf(Human) != nullptr;
	}

	// The companion helps: with nobody else at work it keeps its own station alive but never finishes the night alone.
	bool HumanJoins(float Now) const
	{
		return Now - HumanSeenAt < HumanLapse;
	}

	ADJVinylPlayer StandOf(AHazePlayerCharacter Character) const
	{
		for (ADJVinylPlayer Each : Club.DJStations)
		{
			if (IsUsable(Each) && Each.AvailablePlayers.Contains(Character))
				return Each;
		}
		return nullptr;
	}

	ARhythmActor FloorOf(AHazePlayerCharacter Character) const
	{
		for (ARhythmActor Each : Club.DanceStations)
		{
			if (IsUsable(Each) && (Each.CurrentDancer == Character || FlatBetween(Character.ActorLocation, Each.DanceLocation) < DanceReach))
				return Each;
		}
		return nullptr;
	}

	float FlatBetween(FVector From, FVector To) const
	{
		return FVector(To.X - From.X, To.Y - From.Y, 0.f).Size();
	}

	// True once the human has stayed at the companion's own place, not while passing through.
	bool IsShared(bool bTogether, float Now)
	{
		if (!bTogether)
		{
			SharedSince = -1.f;
			return false;
		}
		if (SharedSince < 0.f)
			SharedSince = Now;
		return Now - SharedSince > SharedFor;
	}

	FVector GroundBelow(FVector Spot, AActor Ignored) const
	{
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Player.OtherPlayer);
		Ignore.Add(Ignored);
		FHitResult Hit;
		System::LineTraceSingle(Spot, Spot - FVector::UpVector * 5000.f, ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Hit, false);
		if (!Hit.bBlockingHit)
			return Spot;
		return Hit.ImpactPoint;
	}

	// ------------------------------------------------------------------ stations

	bool AnyStandActive() const
	{
		for (ADJVinylPlayer Each : Club.DJStations)
		{
			if (IsUsable(Each) && Each.IsStationActive())
				return true;
		}
		return false;
	}

	// The next round is known before it starts, which is the time to walk there.
	bool IsWanted(ADJVinylPlayer Each, bool bAnyActive) const
	{
		return IsUsable(Each) && Club.CurrentRoundInfo.StationType.Contains(Each.DJStandType) && (!bAnyActive || Each.IsStationActive());
	}

	ADJVinylPlayer PickStand(AHazePlayerCharacter Human, float Now)
	{
		const bool bAnyActive = AnyStandActive();
		ADJVinylPlayer Theirs = StandOf(Human);
		const bool bShared = IsShared(Stand != nullptr && Theirs == Stand, Now);
		if (IsWanted(Stand, bAnyActive) && !bShared)
			return Stand;
		ADJVinylPlayer Best = nullptr;
		float BestDistance = 0.f;
		for (ADJVinylPlayer Each : Club.DJStations)
		{
			if (!IsWanted(Each, bAnyActive) || Each == Theirs)
				continue;
			const float Distance = FlatBetween(Player.ActorLocation, Each.ActorLocation);
			if (Best != nullptr && Distance >= BestDistance)
				continue;
			Best = Each;
			BestDistance = Distance;
		}
		if (Best != nullptr)
			return Best;
		return IsWanted(Theirs, bAnyActive) ? Theirs : Stand;
	}

	bool StepStations(AHazePlayerCharacter Human, float Now, float DeltaTime)
	{
		ADJVinylPlayer Wanted = PickStand(Human, Now);
		if (Wanted != Stand)
		{
			Stand = Wanted;
			SharedSince = -1.f;
			CentreStick();
		}
		if (Stand == nullptr)
			return false;
		const FString Machine = StandName(Stand.DJStandType);
		const FString Command = StandCommand(Stand.DJStandType);
		const FVector Spot = GroundBelow(Stand.GetTargetLocation(Player), Stand);
		ItoCoopTask::Post(Club, "BassDropMeter", "works another DJ station", "works the " + Machine, "the station filling up", Spot, Arrive, true, 40);
		const bool bThere = Stand.AvailablePlayers.Contains(Player);
		const bool bActive = Stand.IsStationActive();
		Requested = bActive ? Command : "none: the station is not on";
		ItoAssist::NoteActivity((bThere ? "Playing the " : "Walking to the ") + Machine);
		ItoAttic::NoteStep(Club, ItoAttic::ClubPuzzle, "stations, round " + (Club.CurrentRoundIndex + 1), "works another DJ station", "works the " + Machine);
		ItoAttic::SetWait(StandWait(bThere, bActive, Now), "a full Bass Drop Meter", Stand.Name.ToString());
		if (!bThere || !bActive || !ItoCoopTask::CanAct(Club) || (!HumanJoins(Now) && Stand.Progress > HoldProgress))
			return false;
		return PlayStand(Now, DeltaTime);
	}

	bool PlayStand(float Now, float DeltaTime)
	{
		if (Stand.DJStandType == EDJStandType::SmokeMachine)
		{
			ItoAttic::NotePressing();
			if (Now - PressedAt < MashEvery)
				return false;
			PressedAt = Now;
			PressButton(ActionNames::ButtonMash, "mash");
			return false;
		}
		if (Stand.DJStandType == EDJStandType::Pendelum)
		{
			ADJStandPendulum Pendulum = Cast<ADJStandPendulum>(Stand);
			if (Pendulum == nullptr || !Pendulum.PendulumComponent.bIsPendulumActive || Now - PressedAt < PendulumEvery)
				return false;
			if (FMath::Abs(Pendulum.PendulumComponent.PendulumPosition) > Pendulum.PendulumComponent.SuccessFraction * PendulumBand)
				return false;
			PressedAt = Now;
			PressButton(ActionNames::InteractionTrigger, "beat on the centre");
			return false;
		}
		if (Stand.DJStandType == EDJStandType::SpinStick)
		{
			SpinAngle += DeltaTime * 2.f * PI * SpinRate;
			if (SpinAngle > 2.f * PI)
				SpinAngle -= 2.f * PI;
			MoveStick(FMath::Cos(SpinAngle), FMath::Sin(SpinAngle));
			Executed = "right stick turning";
			return true;
		}
		if (Now - LightAt >= LightEvery)
		{
			LightAt = Now;
			LightSide = -LightSide;
		}
		MoveStick(0.f, LightSide);
		Executed = "right stick up and down";
		return true;
	}

	FString StandName(EDJStandType Type) const
	{
		if (Type == EDJStandType::SmokeMachine)
			return "smoke machine";
		if (Type == EDJStandType::SpinStick)
			return "turntable";
		return Type == EDJStandType::Pendelum ? "drum machine" : "light table";
	}

	FString StandCommand(EDJStandType Type) const
	{
		if (Type == EDJStandType::SmokeMachine)
			return "mash the button";
		if (Type == EDJStandType::SpinStick)
			return "turn the right stick";
		return Type == EDJStandType::Pendelum ? "press as the needle crosses the centre" : "right stick up and down";
	}

	FString StandWait(bool bThere, bool bActive, float Now) const
	{
		if (!bActive)
			return "the station turning on";
		if (!bThere)
			return "the companion reaching the station";
		return HumanJoins(Now) ? "the station filling up" : "the human joining in at a station";
	}

	// ------------------------------------------------------------------ dance platforms

	ARhythmActor PickFloor(AHazePlayerCharacter Human, float Now)
	{
		ARhythmActor Theirs = FloorOf(Human);
		const bool bShared = IsShared(Floor != nullptr && Theirs == Floor, Now);
		if (IsUsable(Floor) && !bShared)
			return Floor;
		ARhythmActor Best = nullptr;
		float BestDistance = 0.f;
		for (ARhythmActor Each : Club.DanceStations)
		{
			if (!IsUsable(Each) || Each == Theirs)
				continue;
			const float Distance = FlatBetween(Player.ActorLocation, Each.DanceLocation);
			if (Best != nullptr && Distance >= BestDistance)
				continue;
			Best = Each;
			BestDistance = Distance;
		}
		return Best != nullptr ? Best : Floor;
	}

	bool StepDance(AHazePlayerCharacter Human, float Now)
	{
		ARhythmActor Wanted = PickFloor(Human, Now);
		if (Wanted != Floor)
		{
			Floor = Wanted;
			SharedSince = -1.f;
		}
		if (Floor == nullptr)
			return false;
		const FVector Spot = GroundBelow(Floor.DanceLocation, Floor);
		ItoCoopTask::Post(Club, "BassDropMeter", "dances on the other platform", "dances on its own platform", "the next note", Spot, Arrive, true, 40);
		const bool bThere = Floor.CurrentDancer == Player;
		ItoAssist::NoteActivity(bThere ? "Dancing" : "Walking to the dance platform");
		ItoAttic::NoteStep(Club, ItoAttic::ClubPuzzle, "dance, round " + (Club.CurrentRoundIndex + 1), "dances on the other platform", "dances on its own platform");
		ItoAttic::SetWait(bThere ? "the next note" : "the companion reaching the platform", "a full Bass Drop Meter", Floor.Name.ToString());
		Requested = "none";
		// Notes nobody plays cost points until the meter's grace time ends; after that the companion waits for a human who left.
		if (!bThere || !ItoCoopTask::CanAct(Club) || (!HumanJoins(Now) && !Club.BassDropOMeter.CanRemoveFromMasterMeter()))
			return false;
		for (URhythmComponent Column : Floor.RhythmComponents)
			PlayColumn(Column, Now);
		return false;
	}

	// Each column has its own notes and its own button.
	void PlayColumn(URhythmComponent Column, float Now)
	{
		if (Column == nullptr || !IsNoteDue(Column))
			return;
		const FString Button = ButtonName(Column.ActionName);
		Requested = Button;
		int Index = ColumnNames.FindIndex(Column.ActionName);
		if (Index < 0)
		{
			ColumnNames.Add(Column.ActionName);
			ColumnTimes.Add(-100.f);
			Index = ColumnNames.Num() - 1;
		}
		if (Now - ColumnTimes[Index] < PressGap)
			return;
		ColumnTimes[Index] = Now;
		PressButton(Column.ActionName, Button);
	}

	bool IsNoteDue(URhythmComponent Column) const
	{
		for (ARhythmTempoActor Note : Column.ActiveTempoActors)
		{
			if (Note == nullptr || Note.bStopped || Note.bReadyToDie)
				continue;
			if (Note.Elapsed >= Note.Tempo - HitEarly && Note.Elapsed < Note.Tempo + Note.HitMarginal - HitLate)
				return true;
		}
		return false;
	}

	FString ButtonName(FName Action) const
	{
		if (Action == n"DanceLeft")
			return "X (left note)";
		return Action == n"DanceTop" ? "Y (top note)" : "B (right note)";
	}

	// ------------------------------------------------------------------ report

	FString ScoreOf(UItoNightclubState State, int Index) const
	{
		return "" + State.Hits[Index] + " notes, " + State.Misses[Index] + " wrong presses, " + State.Stands[Index] + " stations, "
			+ int(State.Meter[Index] * 1000.f) + " of 1000 on the meter";
	}

	FString Scores() const
	{
		UItoNightclubState State = UItoNightclubState::Get();
		if (State == nullptr || State.Hits.Num() == 0)
			return "nothing counted";
		return "May " + ScoreOf(State, 0) + "; Cody " + ScoreOf(State, 1);
	}

	FString PlaceOf(AHazePlayerCharacter Character) const
	{
		ADJVinylPlayer AtStand = StandOf(Character);
		if (AtStand != nullptr)
			return "at the " + StandName(AtStand.DJStandType);
		ARhythmActor AtFloor = FloorOf(Character);
		return AtFloor != nullptr ? "on " + AtFloor.Name : "at no station";
	}

	FString ClubLine(AHazePlayerCharacter Human, float Now) const
	{
		return (Club.CurrentRoundInfo.bIsDanceRound ? "dance round " : "station round ") + (Club.CurrentRoundIndex + 1) + "; human " + ItoLog::PlayerName(Human) + " " + PlaceOf(Human)
			+ (HumanJoins(Now) ? "" : " for over 15 s, the companion holds back") + "; companion " + ItoLog::PlayerName(Player) + " " + PlaceOf(Player) + "; command asked " + Requested
			+ "; given " + (Executed.IsEmpty() ? "none" : Executed) + ", " + Presses + " presses; " + Scores() + "; meter " + int(Club.GetBassDropOMeterValue() * 100.f) + "%, counts "
			+ (ItoAttic::CompanionPlays() ? "as in the original" : "the human for both");
	}
}
