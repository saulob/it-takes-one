import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoStation;
import ItTakesOne.ItoRecall;
import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoSnowGlobe;
import ItTakesOne.ItoMagnetCoop;
import ItTakesOne.ItoCrane;
import ItTakesOne.ItoPerch;
import ItTakesOne.ItoSnowCannon;
import ItTakesOne.ItoStageCapability;

// Follows the ice wall from its first use to its bell. With Automatic Companion on the companion plays the other part of it:
// Cody works the cannon for a climbing May, or May climbs the pads a human Cody fires.
class UItoSnowCannonCapability : UItoStageCapability
{
	const float StartDwell = 0.5f;
	const float LeaveReach = 4000.f;
	const float LeaveTime = 6.f;
	const float DeckReach = 3500.f;
	const float DeckHeight = 900.f;
	const float StandArrive = 80.f;
	const float StandSlack = 220.f;
	const float AimSettle = 0.3f;
	const float PickEvery = 0.5f;
	const float HoldPause = 0.4f;
	const float HoldStall = 1.5f;
	const float FireReach = 500.f;
	const float FireClear = 400.f;
	const float FireSteady = 40.f;
	const float FireDwell = 0.15f;
	const float AimPatience = 6.f;
	const float ConfirmTime = 2.f;
	const float ConfirmReach = 500.f;

	const float PerchRest = 0.7f;
	const float LeapAim = 0.3f;
	const int TriesBeforePlacing = 4;
	const float LostFor = 4.f;
	const float LostDepth = 1800.f;
	const float PointArrive = 150.f;
	const float BellReach = 500.f;
	const float BellPull = 3.f;
	const float BellPause = 1.f;

	float StoodFor = 0.f;
	float StartFor = 0.f;
	float AwayFor = 0.f;
	float PickedAt = -100.f;
	float TargetAt = -100.f;
	float HoldSince = -100.f;
	float PausedUntil = -100.f;
	float SteadyAt = -100.f;
	FVector SteadySpot;
	bool bConfirming = false;
	float PerchedAt = -100.f;
	float LeaptAt = -100.f;
	AMagnetBasePad NextPad;
	int Tries = 0;
	int Way = 0;
	float BellSince = -100.f;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
		MoveOwner = "SnowCannon";
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		StoodFor = 0.f;
		StartFor = 0.f;
		AwayFor = 0.f;
		HoldSince = -100.f;
		PausedUntil = -100.f;
		bConfirming = false;
		PerchedAt = -100.f;
		LeaptAt = -100.f;
		PressedAt = -100.f;
		NextPad = nullptr;
		Tries = 0;
		Way = 0;
		BellSince = -100.f;
	}

	// Ledges reached and pads fired stay in the shared state and on the wall, so a switch goes on from there.
	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		ItoCompanionMove::Release(MoveOwner, "the human switched characters");
		Unaim();
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UItoSnowCannonState State = UItoSnowCannonState::Get();
		AHazePlayerCharacter Companion = Player.OtherPlayer;
		if (State == nullptr || Companion == nullptr)
			return;
		if (!ItoSnowCannon::Resolve(State))
		{
			End(State, Companion, "the ice wall was unloaded", false, false);
			return;
		}
		if (State.Bell.bHasChimed)
		{
			End(State, Companion, "its bell chimed", true, false);
			return;
		}
		if (Game::IsInLoadingScreen() || Player.bIsControlledByCutscene || Companion.bIsControlledByCutscene)
		{
			End(State, Companion, "a cutscene or a level load", false, false);
			return;
		}
		AHazePlayerCharacter May = Player.IsMay() ? Player : Companion;
		TrackMay(State, May, DeltaTime);
		if (!Engaged(State, Companion, May, DeltaTime))
			return;
		ItoAssist::NoteSeparation(State.Cannon, "ice wall " + State.Cannon.Name.ToString());
		ItoAssist::HoldPosition(Companion, State.Cannon, Companion.IsCody() ? "stays at the snow cannon while May climbs to the bell" : "climbs the ice wall while Cody fires the cannon",
			false, ItoStation::SeparatedKind);
		ItoPerch::Hold(Companion);
		if (!ItoCoopTask::Ready(Player) || !ItoCoopTask::Ready(Companion))
		{
			ItoCompanionMove::Release(MoveOwner, "a character is dead or respawning");
			Unaim();
			return;
		}
		if (!IsAutomatic(State))
		{
			ItoCompanionMove::Release(MoveOwner, "Automatic Companion is off");
			Unaim();
			return;
		}
		if (Companion.IsCody())
			StepOperator(State, Companion, May);
		else
			StepClimber(State, Companion);
	}

	// ------------------------------------------------------------------ the puzzle

	FVector OffsetOf(UItoSnowCannonState State, AHazePlayerCharacter Character) const
	{
		return Character.ActorLocation - State.Cannon.ActorLocation;
	}

	FVector AtOffset(UItoSnowCannonState State, FVector Offset) const
	{
		return State.Cannon.ActorLocation + Offset;
	}

	bool IsOnWallPad(UItoSnowCannonState State, AHazePlayerCharacter Character) const
	{
		AMagnetBasePad Pad = ItoPerch::PadOf(Character);
		return Pad != nullptr && (Pad == State.StartPad || State.Cannon.ContainedBasePads.Contains(Pad));
	}

	void TrackMay(UItoSnowCannonState State, AHazePlayerCharacter May, float DeltaTime)
	{
		const FVector Offset = OffsetOf(State, May);
		if (IsOnWallPad(State, May))
		{
			StoodFor = 0.f;
			State.Support = ItoPerch::PadOf(May).ActorLocation - State.Cannon.ActorLocation;
			return;
		}
		if (!IsStanding(May))
		{
			StoodFor = 0.f;
			return;
		}
		StoodFor += DeltaTime;
		const int Here = ItoSnowCannon::LedgeAt(Offset);
		if (Here < 0)
			return;
		State.Support = Offset;
		const bool bLower = Here < State.Reached && ItoSolo::IsHuman(May) && StoodFor > StartDwell;
		if (Here <= State.Reached && !bLower)
			return;
		if (State.bEngaged)
			ItoLog::Info("SnowCannon", "May " + (bLower ? "went back to " : "reached ") + ItoSnowCannon::LedgeName(Here));
		State.Reached = Here;
		State.bHasTarget = false;
		State.Try = 0;
		Tries = 0;
		Way = 0;
	}

	// On the wall's own ground: a May who only walks through the village is never there.
	bool IsTriggered(UItoSnowCannonState State, AHazePlayerCharacter May, float DeltaTime)
	{
		const bool bAtFoot = IsStanding(May) && ItoSnowCannon::LedgeAt(OffsetOf(State, May)) >= 0;
		StartFor = bAtFoot ? StartFor + DeltaTime : 0.f;
		return StartFor > StartDwell || IsOnWallPad(State, May) || State.Cannon.bActivated;
	}

	bool Engaged(UItoSnowCannonState State, AHazePlayerCharacter Companion, AHazePlayerCharacter May, float DeltaTime)
	{
		const bool bTriggered = IsTriggered(State, May, DeltaTime);
		if (!bTriggered || ItoAssist::PendingAssist() != 0)
			State.bDismissed = false;
		if (!State.bEngaged)
		{
			if (!bTriggered || State.bDismissed || !ItoSolo::ShouldAdapt(State.Cannon, "SnowCannonClimb"))
				return false;
			State.bEngaged = true;
			State.bComplete = false;
			State.bHasTarget = false;
			State.Try = 0;
			State.Reached = FMath::Max(ItoSnowCannon::LedgeAt(OffsetOf(State, May)), 0);
			if (!IsOnWallPad(State, May))
				State.Support = ItoSnowCannon::LedgeAt(OffsetOf(State, May)) >= 0 ? OffsetOf(State, May) : ItoSnowCannon::Ledge(0);
			AwayFor = 0.f;
			ItoLog::Info("SnowCannon", "the climb to " + State.Bell.Name.ToString() + " starts from " + ItoSnowCannon::LedgeName(State.Reached));
		}
		if (ItoRecall::IsPending())
		{
			End(State, Companion, "the companion command called it off", false, true);
			return false;
		}
		if (Leaves(State, DeltaTime))
		{
			End(State, Companion, "the human left the ice wall", false, true);
			return false;
		}
		if (ItoAssist::IsAssistWindowOpen())
			State.bAssisted = true;
		return true;
	}

	// May is as far from the cannon as the wall is: only solid ground away from every ledge counts for her.
	bool Leaves(UItoSnowCannonState State, float DeltaTime)
	{
		const FVector Offset = OffsetOf(State, Player);
		bool bAway = IsStanding(Player) && Offset.Size2D() > LeaveReach;
		if (bAway && Player.IsMay())
			bAway = ItoSnowCannon::LedgeAt(Offset) < 0 && Offset.Z < ItoSnowCannon::Ledge(0).Z + DeckHeight;
		AwayFor = bAway ? AwayFor + DeltaTime : 0.f;
		return AwayFor > LeaveTime;
	}

	void End(UItoSnowCannonState State, AHazePlayerCharacter Companion, FString Why, bool bComplete, bool bDismissed)
	{
		if (!State.bEngaged)
			return;
		State.bEngaged = false;
		State.bComplete = bComplete;
		State.bDismissed = bDismissed;
		State.bAssisted = false;
		State.bHasTarget = false;
		State.Outcome = Why;
		State.Step = "";
		State.Reached = 0;
		bConfirming = false;
		ItoLog::Info("SnowCannon", "the climb ends: " + Why + "; " + State.Shots + " shots, " + State.Confirmed + " pads, " + State.Missed + " missed");
		ItoCompanionMove::Release(MoveOwner, Why);
		Unaim();
		if (System::IsValid(State.Bell) && ItoSnowGlobe::MagnetOf(Companion) == State.Bell)
			ItoAssist::RequestLetGo(Companion);
		ItoAssist::EndSeparation(State.Cannon, Why);
	}

	bool IsAutomatic(UItoSnowCannonState State) const
	{
		return ItoConfig::IsOn(ItoConfig::AutoCompanion) || State.bAssisted;
	}

	void SetStep(UItoSnowCannonState State, AHazePlayerCharacter Companion, FString Step, FString Detail)
	{
		ItoAssist::NoteActivity(Step);
		if (State.Step == Step)
			return;
		State.Step = Step;
		ItoLog::Info("SnowCannon", ItoLog::PlayerName(Companion) + ": " + Step + " (" + Detail + ")");
	}

	// ------------------------------------------------------------------ Cody at the cannon

	void StepOperator(UItoSnowCannonState State, AHazePlayerCharacter Cody, AHazePlayerCharacter May)
	{
		const float Now = Time::GetGameTimeSeconds();
		const FVector Offset = OffsetOf(State, Cody);
		TArray<AMagnetBasePad> Pads;
		TArray<FVector> Offsets;
		ItoSnowCannon::ActivePads(State, Pads, Offsets);
		if (bConfirming && !ConfirmPads(State, Offsets, Now))
		{
			SetStep(State, Cody, "Building Path", "watches where the pad strikes");
			return;
		}
		const FItoPadChain Chain = ItoSnowCannon::ChainFrom(Offsets, State.Support, State.Reached);
		if (!ItoSnowCannon::NeedsPad(Chain.Goal, Chain.Links))
		{
			State.bHasTarget = false;
			Unaim();
			RestAt(State, Cody, Offset, Chain.Goal > ItoSnowCannon::FootLedge ? "the way to the bell is open" : "" + Chain.Links + " pads wait ahead of her");
			return;
		}
		if (!State.bHasTarget && !PickTarget(State, Offsets, Chain, Now))
		{
			RestAt(State, Cody, Offset, "no ice in reach beyond the last pad");
			return;
		}
		StepAim(State, Cody, May, Offset, Now);
	}

	// Beside the cannon until May is done, however many pads are ready.
	void RestAt(UItoSnowCannonState State, AHazePlayerCharacter Cody, FVector Offset, FString Why)
	{
		if (Offset.Size2D() > DeckReach || FMath::Abs(Offset.Z + ItoSnowCannon::OperatorDrop) > DeckHeight)
		{
			Approach(State, Cody, Offset, StandOf(State, ItoSnowCannon::Ledge(1), 0.f));
			return;
		}
		ItoCompanionMove::Release(MoveOwner, Why);
		SetStep(State, Cody, "Waiting for Climber", Why);
	}

	bool PickTarget(UItoSnowCannonState State, const TArray<FVector>& Offsets, FItoPadChain Chain, float Now)
	{
		if (Now - PickedAt < PickEvery)
			return false;
		PickedAt = Now;
		const FVector Goal = ItoSnowCannon::Ledge(Chain.Goal);
		const FVector Over = ItoSnowCannon::Over(Chain.Goal);
		for (int Index = 0; Index < 9; ++Index)
		{
			const FVector Spot = ItoSnowCannon::Candidate(Chain.End, Goal, State.Try + Index);
			FVector Impact;
			if (!ItoSnowCannon::StrikesIce(State, AtOffset(State, Spot), Impact))
				continue;
			const FVector Struck = Impact - State.Cannon.ActorLocation;
			if (Struck.Distance(Chain.End) > ItoSnowCannon::PadReach || Struck.Distance(Over) > Chain.End.Distance(Over) - ItoSnowCannon::PadGain
				|| !ItoSnowCannon::IsFree(Offsets, Struck))
				continue;
			State.Try += Index;
			State.Target = Impact;
			State.bHasTarget = true;
			TargetAt = Now;
			ItoLog::Info("SnowCannon", "next pad at " + ItoLog::Location(Impact) + ", " + int(Struck.Distance(Chain.End)) + " uu from May's last one, toward "
				+ ItoSnowCannon::LedgeName(Chain.Goal));
			return true;
		}
		State.Try = 0;
		ItoLog::Limited("cannon:pick", 10.f, "SnowCannon", "no shot strikes ice between " + ItoLog::Location(AtOffset(State, Chain.End)) + " and " + ItoSnowCannon::LedgeName(Chain.Goal));
		return false;
	}

	// The cannon looks away from its puller and rises with the puller's distance, so every shot has one place to stand.
	FVector StandOf(UItoSnowCannonState State, FVector TargetOffset, float Height) const
	{
		const float Pitch = ItoSnowCannon::PitchTo(TargetOffset.Size2D(), TargetOffset.Z, State.Cannon.ProjectileSpeed, State.Cannon.ProjectileGravity);
		const float Far = State.Cannon.MagneticComponent.GetDistance(EHazeActivationPointDistanceType::Selectable);
		return ItoCrane::Polar(ItoCrane::BearingOf(TargetOffset) + 180.f, ItoSnowCannon::StandFor(Pitch, Far, Height), Height - ItoSnowCannon::OperatorDrop);
	}

	void Approach(UItoSnowCannonState State, AHazePlayerCharacter Cody, FVector Offset, FVector Stand)
	{
		Unaim();
		SetStep(State, Cody, "Approaching Cannon", "to where the next shot is aimed from");
		const FVector Spot = AtOffset(State, Stand);
		State.Goal = Spot;
		if (Offset.Size2D() > DeckReach || FMath::Abs(Offset.Z + ItoSnowCannon::OperatorDrop) > DeckHeight)
		{
			Place(Cody, Spot, State.Cannon.ActorLocation, "the cannon's deck is across the gap");
			return;
		}
		const FVector Next = ItoStage::Around(Offset, Stand, FMath::Max(Stand.Size2D(), ItoSnowCannon::NearestStand));
		WalkTo(Cody, AtOffset(State, Next), Spot, "to the cannon", StandArrive * 0.5f, ItoStage::AroundLeft(Offset, Stand));
	}

	void StepAim(UItoSnowCannonState State, AHazePlayerCharacter Cody, AHazePlayerCharacter May, FVector Offset, float Now)
	{
		const FVector Stand = StandOf(State, State.Target - State.Cannon.ActorLocation, Offset.Z + ItoSnowCannon::OperatorDrop);
		const float Left = FlatDistance(Offset, Stand);
		const bool bPulls = State.Cannon.bActivated && State.Cannon.ControllingPlayer == Cody;
		if (Left > (bPulls ? StandSlack : StandArrive))
		{
			Approach(State, Cody, Offset, Stand);
			return;
		}
		SetStep(State, Cody, "Aiming Cannon", "toward " + ItoLog::Location(State.Target));
		ItoCompanionMove::MoveToward(MoveOwner, "behind the cannon", AtOffset(State, Stand), false, StandArrive * 0.25f);
		AimAt(Cody, State.Cannon.MagneticComponent);
		if (Now - TargetAt > AimPatience + AimSettle)
		{
			Miss(State, "the cannon never came to bear on it");
			return;
		}
		if (Now - AimedAt < AimSettle || Now < PausedUntil)
			return;
		if (HoldSince < PausedUntil)
			HoldSince = Now;
		if (!bPulls && Now - HoldSince > HoldStall)
		{
			PausedUntil = Now + HoldPause;
			return;
		}
		if (bPulls && Fires(State, May, Now))
		{
			PausedUntil = Now + HoldPause;
			return;
		}
		ItoCompanionMove::Hold(MoveOwner, ActionNames::PrimaryLevelAbility);
	}

	// Letting go fires. Cooldown and cocking are the original ones.
	bool Fires(UItoSnowCannonState State, AHazePlayerCharacter May, float Now)
	{
		const FVector Sight = State.Cannon.Crosshair.WorldLocation;
		if (Sight.Distance(SteadySpot) > FireSteady)
		{
			SteadySpot = Sight;
			SteadyAt = Now;
		}
		if (State.Cannon.bInCooldown || !State.Cannon.bThumperCocked || !State.Cannon.bValidAimTarget || Now - SteadyAt < FireDwell)
			return false;
		if (Sight.Distance(State.Target) > FireReach || Sight.Distance(May.ActorLocation) < FireClear)
			return false;
		State.Shots += 1;
		State.LastImpact = Sight;
		State.ShotAt = Now;
		bConfirming = true;
		ItoLog::Info("SnowCannon", "shot " + State.Shots + " at " + ItoLog::Location(Sight));
		return true;
	}

	// True once the shot is decided: a pad where it struck, or a miss to try again.
	bool ConfirmPads(UItoSnowCannonState State, const TArray<FVector>& Offsets, float Now)
	{
		for (FVector Pad : Offsets)
		{
			if (Pad.Distance(State.LastImpact - State.Cannon.ActorLocation) > ConfirmReach)
				continue;
			bConfirming = false;
			State.Confirmed += 1;
			State.bHasTarget = false;
			State.Try = 0;
			State.LastMove = "pad " + State.Confirmed + " at " + ItoLog::Location(AtOffset(State, Pad));
			ItoLog::Info("SnowCannon", State.LastMove);
			return true;
		}
		if (Now - State.ShotAt < ConfirmTime)
			return false;
		bConfirming = false;
		Miss(State, "no pad stuck where the shot struck");
		return true;
	}

	void Miss(UItoSnowCannonState State, FString Why)
	{
		State.Missed += 1;
		State.Try += 1;
		State.bHasTarget = false;
		State.LastMove = "missed " + ItoLog::Location(State.Target) + ": " + Why;
		ItoLog::Info("SnowCannon", State.LastMove);
	}

	// ------------------------------------------------------------------ May on the wall

	void StepClimber(UItoSnowCannonState State, AHazePlayerCharacter May)
	{
		const float Now = Time::GetGameTimeSeconds();
		const FVector Offset = OffsetOf(State, May);
		if (IsOnWallPad(State, May))
		{
			StepPerched(State, May, Now);
			return;
		}
		PerchedAt = -100.f;
		const bool bOnWay = State.Reached >= ItoSnowCannon::FootLedge && Offset.Z > ItoSnowCannon::Ledge(ItoSnowCannon::FootLedge).Z - ItoSnowCannon::LedgeHeight;
		const bool bLost = IsStanding(May) && StoodFor > LostFor && ItoSnowCannon::LedgeAt(Offset) < 0 && !bOnWay;
		if (!IsStanding(May) && Offset.Z > ItoSnowCannon::Ledge(State.Reached).Z - LostDepth)
		{
			StepAir(State, May, Now);
			return;
		}
		if (!IsStanding(May) || bLost || (State.Reached == 0 && ItoSnowCannon::LedgeAt(Offset) < 0))
		{
			if (Place(May, AtOffset(State, ItoSnowCannon::Ledge(State.Reached)), State.Cannon.ActorLocation, "back on " + ItoSnowCannon::LedgeName(State.Reached)))
				Tries += 1;
			return;
		}
		if (State.Reached >= ItoSnowCannon::LastLedge)
			StepBell(State, May, Now);
		else if (State.Reached >= ItoSnowCannon::FootLedge)
			StepWalk(State, May, Offset);
		else
			StepLedge(State, May, Offset, Now);
	}

	AMagnetBasePad PadAhead(UItoSnowCannonState State, FVector From) const
	{
		TArray<AMagnetBasePad> Pads;
		TArray<FVector> Offsets;
		ItoSnowCannon::ActivePads(State, Pads, Offsets);
		const int Best = ItoSnowCannon::BestPad(Offsets, From, ItoSnowCannon::Over(State.Reached + 1), ItoSnowCannon::ClimbReach);
		return Best >= 0 ? Pads[Best] : nullptr;
	}

	// Each pad lets her go only toward something she can reach.
	void StepPerched(UItoSnowCannonState State, AHazePlayerCharacter May, float Now)
	{
		if (PerchedAt < 0.f)
		{
			PerchedAt = Now;
			Tries = 0;
			Unaim();
		}
		ItoCompanionMove::Release(MoveOwner, "on a pad");
		AMagnetBasePad Ahead = PadAhead(State, State.Support);
		const bool bLedge = ItoSnowCannon::LeapsTo(State.Support, ItoSnowCannon::Ledge(State.Reached + 1));
		if (Ahead == nullptr && !bLedge)
		{
			SetStep(State, May, "Waiting for Pads", "the next pad is out of reach");
			return;
		}
		SetStep(State, May, "Climbing Ice Wall", bLedge ? "onto " + ItoSnowCannon::LedgeName(State.Reached + 1) : "to the next pad");
		if (Now - PerchedAt < PerchRest)
			return;
		NextPad = bLedge ? nullptr : Ahead;
		State.Goal = bLedge ? AtOffset(State, ItoSnowCannon::Ledge(State.Reached + 1)) : Ahead.ActorLocation;
		LeaptAt = Now;
		PressedAt = -100.f;
		ItoPerch::LeavePad(May);
	}

	void StepAir(UItoSnowCannonState State, AHazePlayerCharacter May, float Now)
	{
		ItoCompanionMove::MoveToward(MoveOwner, "in the air along the ice wall", State.Goal, false, StandArrive);
		if (NextPad == nullptr || Now - LeaptAt < LeapAim)
			return;
		UsePad(May, NextPad, false);
	}

	void StepLedge(UItoSnowCannonState State, AHazePlayerCharacter May, FVector Offset, float Now)
	{
		AMagnetBasePad Ahead = PadAhead(State, Offset);
		if (Ahead == nullptr)
		{
			Unaim();
			ItoCompanionMove::Release(MoveOwner, "waits for pads");
			SetStep(State, May, "Waiting for Pads", "on " + ItoSnowCannon::LedgeName(State.Reached));
			return;
		}
		if (Tries >= TriesBeforePlacing && ReachesNext(State, Offset))
		{
			if (Place(May, AtOffset(State, ItoSnowCannon::Ledge(State.Reached + 1)), State.Cannon.ActorLocation, "the pads to " + ItoSnowCannon::LedgeName(State.Reached + 1)
				+ " are there but the climb kept failing"))
				Tries = 0;
			return;
		}
		SetStep(State, May, "Climbing Ice Wall", "from " + ItoSnowCannon::LedgeName(State.Reached));
		State.Goal = Ahead.ActorLocation;
		NextPad = Ahead;
		ItoCompanionMove::MoveToward(MoveOwner, "under the next pad", May.ActorLocation, false, StandArrive);
		if (PressedAt > 0.f && Now - PressedAt > PadPressEvery)
		{
			Tries += 1;
			State.LastMove = "try " + Tries + " from " + ItoSnowCannon::LedgeName(State.Reached);
			ItoLog::Info("SnowCannon", State.LastMove);
		}
		UsePad(May, Ahead, false);
	}

	bool ReachesNext(UItoSnowCannonState State, FVector Offset) const
	{
		TArray<AMagnetBasePad> Pads;
		TArray<FVector> Offsets;
		ItoSnowCannon::ActivePads(State, Pads, Offsets);
		return ItoSnowCannon::ChainFrom(Offsets, Offset, State.Reached).Goal > State.Reached + 1;
	}

	void StepWalk(UItoSnowCannonState State, AHazePlayerCharacter May, FVector Offset)
	{
		Unaim();
		FVector Point = ItoSnowCannon::WayPoint(Way);
		if (FlatDistance(Point, Offset) < PointArrive && Way < ItoSnowCannon::WayPoints - 1)
		{
			Way += 1;
			Point = ItoSnowCannon::WayPoint(Way);
		}
		State.Goal = AtOffset(State, Point);
		SetStep(State, May, "Reaching Bell", "along the last ledge");
		WalkTo(May, State.Goal, State.Goal, "to point " + (Way + 1) + " on the way to the bell", PointArrive * 0.5f, FlatDistance(Point, Offset));
	}

	void StepBell(UItoSnowCannonState State, AHazePlayerCharacter May, float Now)
	{
		Unaim();
		SetStep(State, May, "Reaching Bell", "pulls the clapper of " + State.Bell.Name.ToString());
		const FVector Spot = AtOffset(State, ItoSnowCannon::Ledge(ItoSnowCannon::LastLedge));
		if (FlatDistance(May.ActorLocation, Spot) > BellReach)
		{
			BellSince = -100.f;
			WalkTo(May, Spot, Spot, "to the bell", PointArrive * 0.5f, FlatDistance(May.ActorLocation, Spot));
			return;
		}
		ItoCompanionMove::Release(MoveOwner, "at the bell");
		State.Goal = State.Clapper.WorldLocation;
		if (BellSince < 0.f)
			BellSince = Now;
		if (Now - BellSince < BellPull)
		{
			ItoMagnetCoop::Want(May, State.Clapper);
			return;
		}
		if (ItoSnowGlobe::MagnetOf(May) == State.Bell)
			ItoAssist::RequestLetGo(May);
		if (Now - BellSince > BellPull + BellPause)
			BellSince = -100.f;
	}
}
