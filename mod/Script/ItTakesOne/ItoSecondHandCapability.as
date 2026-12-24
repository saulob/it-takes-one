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
import ItTakesOne.ItoSnowCannon;
import ItTakesOne.ItoBigWheel;
import ItTakesOne.ItoPadRoute;
import ItTakesOne.ItoSwimFollow;
import ItTakesOne.ItoSecondHand;
import ItTakesOne.ItoStageCapability;
import Cake.LevelSpecific.SnowGlobe.Village.TownBell;
import Cake.LevelSpecific.SnowGlobe.Swimming.UnderwaterMechanics.Wrench.MagneticWrenchActor;
import Cake.LevelSpecific.SnowGlobe.Magnetic.PlayerAttraction.MagneticPlayerAttractionComponent;
import Cake.LevelSpecific.SnowGlobe.Magnetic.PlayerAttraction.MagneticPlayerAttractionBreakableObstacle;
import Vino.LevelSpecific.Snowglobe.SnowGlobeMagnetRotatingComponent;

// Runs on the human and only starts what the human or the puzzle already calls for; without Automatic Companion it does nothing.
class UItoSecondHandCapability : UItoStageCapability
{
	const float EndGrace = 1.5f;
	const float SwimArrive = 90.f;
	const float WalkArrive = 70.f;
	const float BellPull = 3.f;
	const float BellPause = 1.f;
	const float BellsEvery = 5.f;
	const float GateOpen = 0.8f;
	const float AboardFor = 0.6f;
	const float BoardReach = 900.f;
	const float PoundReach = 130.f;
	const float PoundEvery = 2.5f;
	const float HopEvery = 1.4f;
	const float StuckAfter = 7.f;
	const float PullHelps = 0.2f;
	const float LeverLeft = 3500.f;
	const float WallNear = 4500.f;
	const float WallsEvery = 2.f;
	const float WallPress = 2.5f;
	const float WallPause = 0.3f;

	AMagneticWrenchActor Wrench;
	float WrenchAt = -100.f;
	TArray<AActor> Bells;
	float BellsAt = -100.f;
	float BellSince = -100.f;
	float AboardTime = 0.f;
	float PoundedAt = -100.f;
	float HoppedAt = -100.f;
	float BestTurn = 360.f;
	float TurnedAt = -100.f;
	bool bFarEnd = false;
	bool bEndChosen = false;
	bool bRests = false;
	AActor HumanLever;
	float LeverAt = -100.f;
	TArray<AActor> Walls;
	float WallsAt = -100.f;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
		MoveOwner = "SecondHand";
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		Wrench = nullptr;
		WrenchAt = -100.f;
		BellSince = -100.f;
		AboardTime = 0.f;
		bEndChosen = false;
		bRests = false;
		HumanLever = nullptr;
		WallsAt = -100.f;
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		UItoSecondHandState State = UItoSecondHandState::Get();
		if (State != nullptr)
			End(State, Player, "the human switched characters");
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UItoSecondHandState State = UItoSecondHandState::Get();
		AHazePlayerCharacter Companion = Player.OtherPlayer;
		if (State == nullptr || Companion == nullptr)
			return;
		FString Busy;
		if (IsTaken(Companion, Busy))
		{
			End(State, Companion, Busy);
			return;
		}
		if (StepLever(State, Companion) || StepWall(State, Companion) || StepNut(State, Companion) || StepCore(State, Companion, DeltaTime) || StepBell(State, Companion))
			return;
		End(State, Companion, "nothing needs a second hand");
	}

	bool IsTaken(AHazePlayerCharacter Companion, FString& OutWhy) const
	{
		if (Game::IsInLoadingScreen() || Player.bIsControlledByCutscene || Companion.bIsControlledByCutscene)
			OutWhy = "a cutscene or a level load";
		else if (!ItoConfig::IsOn(ItoConfig::AutoCompanion) || ItoRecall::IsPending() || !ItoCoopTask::Ready(Player) || !ItoCoopTask::Ready(Companion))
			OutWhy = "the companion is not free for it";
		else if (ItoSnowCannon::IsEngaged() || ItoBigWheel::IsEngaged() || ItoCrane::IsEngaged() || ItoPadRoute::CarriesRider(Companion))
			OutWhy = "another puzzle has the companion";
		else
			return false;
		return true;
	}

	void End(UItoSecondHandState State, AHazePlayerCharacter Companion, FString Why)
	{
		if (State.Step.IsEmpty())
			return;
		ItoLog::Info("SecondHand", "ends: " + Why);
		State.Step = "";
		State.Outcome = Why;
		State.WallSince = -100.f;
		State.bWall = false;
		Unaim();
		ItoCompanionMove::Release(MoveOwner, Why);
		if (System::IsValid(State.Target) && ItoSolo::IsCompanion(Companion) && ItoSnowGlobe::MagnetOf(Companion) == State.Target)
			ItoAssist::RequestLetGo(Companion);
		if (State.Target != State.Bridge)
			ItoAssist::EndSeparation(State.Target, Why);
		State.Target = nullptr;
		Wrench = nullptr;
		BellSince = -100.f;
		bEndChosen = false;
		bRests = false;
	}

	bool Starts(UItoSecondHandState State, AHazePlayerCharacter Companion, AActor Target)
	{
		if (State.Target == Target)
			return true;
		if (!ItoSolo::ShouldAdapt(Target, ItoSecondHand::Family))
			return false;
		End(State, Companion, "the pair goes on to " + Target.Name.ToString());
		State.Target = Target;
		return true;
	}

	void SetStep(UItoSecondHandState State, AHazePlayerCharacter Companion, FString Step, FString Detail)
	{
		ItoAssist::NoteActivity(Step);
		if (State.Step == Step)
			return;
		State.Step = Step;
		ItoLog::Info("SecondHand", ItoLog::PlayerName(Companion) + ": " + Step + " (" + Detail + ")");
	}

	void Keep(UItoSecondHandState State, AHazePlayerCharacter Companion, FString Why)
	{
		ItoAssist::NoteSeparation(State.Target, Why);
		ItoAssist::HoldPosition(Companion, State.Target, Why, false, ItoStation::SeparatedKind);
	}

	void LetGoOf(AHazePlayerCharacter Companion, AActor Target)
	{
		if (ItoSnowGlobe::MagnetOf(Companion) == Target)
			ItoAssist::RequestLetGo(Companion);
	}

	// ------------------------------------------------------------------ the second lever of a gate

	// Starts with the human's hand on one lever and lasts until the gate takes both or the human leaves the pair.
	bool StepLever(UItoSecondHandState State, AHazePlayerCharacter Companion)
	{
		const float Now = Time::GetGameTimeSeconds();
		AActor Held = ItoSnowGlobe::MagnetOf(Player);
		if (Held != nullptr && ItoSecondHand::IsGateLever(ItoMagnetCoop::ClassNameOf(Held)))
		{
			HumanLever = Held;
			LeverAt = Now;
		}
		if (!System::IsValid(HumanLever))
			return false;
		AActor Lever = ItoMagnetCoop::Sibling(HumanLever, ItoSecondHand::OtherLever(HumanLever.Name.ToString()));
		USnowGlobeMagnetRotatingComponent Theirs = USnowGlobeMagnetRotatingComponent::Get(HumanLever);
		USnowGlobeMagnetRotatingComponent Mine = Lever != nullptr ? USnowGlobeMagnetRotatingComponent::Get(Lever) : nullptr;
		if (Theirs == nullptr || Mine == nullptr || Mine.InfluenceMagnets.Num() == 0)
			return false;
		UMagnetGenericComponent Magnet = Mine.InfluenceMagnets[0];
		const bool bPartnerSet = ItoSecondHand::IsLeverReady(Theirs.Rotation.Value, Theirs.Rotation.LowerBound, Theirs.TargetRotation);
		if (Magnet.bIsDisabled || Player.ActorLocation.Distance(Lever.ActorLocation) > LeverLeft || (!bPartnerSet && Now - LeverAt > EndGrace))
		{
			HumanLever = nullptr;
			return false;
		}
		const bool bHolds = ItoSnowGlobe::MagnetOf(Companion) == Lever;
		const bool bSet = ItoSecondHand::IsLeverReady(Mine.Rotation.Value, Mine.Rotation.LowerBound, Mine.TargetRotation);
		if (!ItoMagnetCoop::Accepts(Magnet, Companion) || (bSet && !bHolds))
			return false;
		const FVector Axis = ItoMagnetCoop::RotorAxis(Mine);
		const FVector Way = ItoSecondHand::LeverWay(Axis, Magnet.WorldLocation - Mine.WorldLocation, Mine.Rotation.LowerBound > Mine.TargetRotation);
		const bool bOpposite = Magnet.HasOppositePolarity(UMagneticPlayerComponent::Get(Companion));
		const bool bSwims = ItoSwim::InWater(Companion);
		const FVector Chest = FVector::UpVector * (bSwims ? 0.f : ItoSecondHand::ChestHeight);
		const FVector Spot = bSwims ? ItoSecondHand::StandFor(Magnet.WorldLocation, Way, bOpposite)
			: ItoSecondHand::StandUnder(Magnet.WorldLocation, Axis, Player.ActorLocation, Magnet.GetDistance(EHazeActivationPointDistanceType::Selectable));
		if (!bHolds && ItoSecondHand::ForceFrom(Magnet.WorldLocation, Spot + Chest, bOpposite).DotProduct(Way) < PullHelps)
			return false;
		if (!Starts(State, Companion, Lever))
			return false;
		Keep(State, Companion, "works the other lever of the gate");
		const bool bHelps = ItoMagnetCoop::Reaches(Magnet, Companion)
			&& (bSet || ItoSecondHand::ForceFrom(Magnet.WorldLocation, Companion.ActorLocation + Chest, bOpposite).DotProduct(Way) > PullHelps);
		SetStep(State, Companion, bHelps ? "Pulling Lever" : "Approaching Lever", "with " + ItoLog::PlayerName(Player) + " at " + HumanLever.Name.ToString());
		if (bHelps)
		{
			ItoCompanionMove::Release(MoveOwner, "at its lever");
			WalkPurpose = "";
			ItoMagnetCoop::Want(Companion, Magnet);
			return true;
		}
		LetGoOf(Companion, Lever);
		if (!bSwims)
			WalkTo(Companion, Spot, Spot, "to the other lever", WalkArrive, FlatDistance(Companion.ActorLocation, Spot));
		else
			ItoCompanionMove::MoveToward(MoveOwner, "to the other lever", ItoSwim::Clear(Companion, Companion.ActorLocation, Spot) ? Spot : ItoSwim::Target(Companion, Player), false, SwimArrive);
		return true;
	}

	// ------------------------------------------------------------------ the far side of the ice wall

	AMagneticPlayerAttractionBreakableObstacle WallBetween(UItoSecondHandState State, AHazePlayerCharacter Companion)
	{
		const float Now = Time::GetGameTimeSeconds();
		if (Now - WallsAt > WallsEvery)
		{
			WallsAt = Now;
			Walls.Empty();
			Gameplay::GetAllActorsOfClass(AMagneticPlayerAttractionBreakableObstacle::StaticClass(), Walls);
		}
		for (AActor Actor : Walls)
		{
			AMagneticPlayerAttractionBreakableObstacle Wall = Cast<AMagneticPlayerAttractionBreakableObstacle>(Actor);
			if (!System::IsValid(Wall) || Wall.BreakableComponent.Broken)
				continue;
			const FVector At = Wall.ActorLocation;
			if (At.Distance(Player.ActorLocation) > WallNear || At.Distance(Companion.ActorLocation) > WallNear)
				continue;
			const bool bLaunching = State.Target == Wall && State.WallSince >= 0.f;
			if (bLaunching || ItoSecondHand::OnOtherSides(At, Wall.ActorUpVector, Player.ActorLocation, Companion.ActorLocation))
				return Wall;
		}
		return nullptr;
	}

	// The level starts with one character on each side: the companion stays on its own and launches once the human does.
	bool StepWall(UItoSecondHandState State, AHazePlayerCharacter Companion)
	{
		if (State.bWall && System::IsValid(State.Target) && Cast<AMagneticPlayerAttractionBreakableObstacle>(State.Target).BreakableComponent.Broken)
			End(State, Companion, "the ice wall broke");
		AMagneticPlayerAttractionBreakableObstacle Wall = WallBetween(State, Companion);
		if (Wall == nullptr || !Starts(State, Companion, Wall))
			return false;
		State.bWall = true;
		const float Now = Time::GetGameTimeSeconds();
		Keep(State, Companion, "works the other side of the ice wall");
		UMagneticPlayerAttractionComponent Mine = UMagneticPlayerAttractionComponent::Get(Player);
		const EMagneticPlayerAttractionState Theirs = UMagneticPlayerAttractionComponent::Get(Companion).AttractionState;
		const bool bCalled = Theirs != EMagneticPlayerAttractionState::Inactive && Theirs != EMagneticPlayerAttractionState::LeavingPerch;
		const bool bLaunched = Mine.AttractionState != EMagneticPlayerAttractionState::Inactive;
		if (bLaunched || (bCalled && Companion.ActorLocation.Distance(Player.ActorLocation) < Mine.GetDistance(EHazeActivationPointDistanceType::Selectable)))
		{
			if (State.WallSince < 0.f)
				State.WallSince = Now;
			SetStep(State, Companion, "Launching at Ice Wall", "from its own side, with " + ItoLog::PlayerName(Player));
			ItoCompanionMove::MoveToward(MoveOwner, "toward the ice wall", Companion.ActorLocation, false, SwimArrive);
			AimAt(Companion, Mine);
			const float Pressed = Now - AimedAt - PadAimSettle;
			if (bCalled && Pressed > 0.f && (bLaunched || Pressed - int(Pressed / WallPress) * WallPress < WallPress - WallPause))
				ItoCompanionMove::Hold(MoveOwner, ActionNames::PrimaryLevelAbility);
			return true;
		}
		State.WallSince = -100.f;
		Unaim();
		const FVector Spot = ItoSecondHand::WallSpot(Wall.ActorLocation, Wall.ActorUpVector, Companion.ActorLocation);
		const float Left = FlatDistance(Companion.ActorLocation, Spot);
		SetStep(State, Companion, Left > WalkArrive * 2.f ? "Approaching Ice Wall" : "Waiting at Ice Wall", "on its own side, for the human's launch");
		if (Left > WalkArrive * 2.f)
			WalkTo(Companion, Spot, Spot, "to its side of the ice wall", WalkArrive, Left);
		else
			ItoCompanionMove::Release(MoveOwner, "at its side of the ice wall");
		return true;
	}

	// ------------------------------------------------------------------ the wrench

	bool StepNut(UItoSecondHandState State, AHazePlayerCharacter Companion)
	{
		const float Now = Time::GetGameTimeSeconds();
		AMagneticWrenchActor Held = Cast<AMagneticWrenchActor>(ItoSnowGlobe::MagnetOf(Player));
		if (Held != nullptr)
		{
			Wrench = Held;
			WrenchAt = Now;
		}
		if (!System::IsValid(Wrench) || Wrench.bDisableMovement || Now - WrenchAt > EndGrace || !ItoSwim::InWater(Companion))
			return false;
		const bool bHumanBlue = Wrench.BlueMagnet.IsInfluencedBy(Player);
		if (!bHumanBlue && !Wrench.RedMagnet.IsInfluencedBy(Player))
			return State.Target == Wrench;
		AMagneticWrenchActor Tool = Wrench;
		if (!Starts(State, Companion, Tool))
			return false;
		Wrench = Tool;
		UMagneticWrenchComponent Theirs = bHumanBlue ? Tool.BlueMagnet : Tool.RedMagnet;
		UMagneticWrenchComponent Mine = bHumanBlue ? Tool.RedMagnet : Tool.BlueMagnet;
		if (!ItoMagnetCoop::Accepts(Mine, Companion))
			return false;
		Keep(State, Companion, "works the other end of the wrench");
		const bool bOpposite = Mine.HasOppositePolarity(UMagneticPlayerComponent::Get(Companion));
		const FVector Way = WrenchWay(Tool, Theirs, Mine);
		const FVector Pull = ItoSecondHand::ForceFrom(Mine.WorldLocation, Companion.ActorLocation, bOpposite);
		const bool bHelps = ItoMagnetCoop::Reaches(Mine, Companion) && Pull.DotProduct(Way) > PullHelps;
		if (bHelps)
			ItoMagnetCoop::Want(Companion, Mine);
		else
			LetGoOf(Companion, Tool);
		SetStep(State, Companion, bHelps ? (Tool.bIsAttachedToNut ? "Turning Nut" : "Carrying Wrench") : "Approaching Wrench", "with " + ItoLog::PlayerName(Player) + " at the other end");
		const FVector Spot = ItoSecondHand::StandFor(Mine.WorldLocation, Way, bOpposite);
		if (ItoSwim::Clear(Companion, Companion.ActorLocation, Spot))
			ItoCompanionMove::MoveToward(MoveOwner, "to its end of the wrench", Spot, false, SwimArrive);
		else
			ItoCompanionMove::MoveToward(MoveOwner, "around to its end of the wrench", ItoSwim::Target(Companion, Player), false, SwimArrive);
		return true;
	}

	// On the nut both ends turn it the same way; carried free, the companion pulls where the human pulls.
	FVector WrenchWay(AMagneticWrenchActor Tool, UMagneticWrenchComponent Theirs, UMagneticWrenchComponent Mine) const
	{
		if (Tool.bIsAttachedToNut && Tool.ActiveNut != nullptr)
			return ItoSecondHand::ScrewWay(Mine.WorldLocation - Tool.ActorLocation, Tool.ActiveNut.ActorUpVector);
		return ItoSecondHand::ForceFrom(Theirs.WorldLocation, Player.ActorLocation, Theirs.HasOppositePolarity(UMagneticPlayerComponent::Get(Player)));
	}

	// ------------------------------------------------------------------ a bell of the companion's color

	// The crane's and the ice wall's bells end their own puzzles.
	ATownBell BellFor(AHazePlayerCharacter Companion)
	{
		const float Now = Time::GetGameTimeSeconds();
		if (Now - BellsAt > BellsEvery)
		{
			BellsAt = Now;
			Bells.Empty();
			Gameplay::GetAllActorsOfClass(ATownBell::StaticClass(), Bells);
		}
		for (AActor Actor : Bells)
		{
			ATownBell Bell = Cast<ATownBell>(Actor);
			if (!System::IsValid(Bell) || Bell.bHasChimed)
				continue;
			const FString BellName = Bell.Name.ToString();
			if (BellName != "TownBell_Entry" && BellName != "TownBell_BigWheel")
				continue;
			UMagnetGenericComponent Clapper = UMagnetGenericComponent::Get(Bell);
			if (Clapper != nullptr && ItoMagnetCoop::Accepts(Clapper, Companion) && !ItoMagnetCoop::Accepts(Clapper, Player) && ItoMagnetCoop::Reaches(Clapper, Companion))
				return Bell;
		}
		return nullptr;
	}

	bool StepBell(UItoSecondHandState State, AHazePlayerCharacter Companion)
	{
		if (!IsStanding(Companion) || ItoMagnetCoop::MechanismOf(UHazeMovementComponent::Get(Companion).DownHit.Actor) != nullptr)
			return false;
		ATownBell Bell = BellFor(Companion);
		AActor Held = ItoSnowGlobe::MagnetOf(Companion);
		if (Bell == nullptr || (Held != nullptr && Held != Bell) || !Starts(State, Companion, Bell))
			return false;
		const float Now = Time::GetGameTimeSeconds();
		Keep(State, Companion, "rings the bell");
		SetStep(State, Companion, "Ringing Bell", "pulls the clapper of " + Bell.Name.ToString());
		if (BellSince < 0.f || Now - BellSince > BellPull + BellPause)
			BellSince = Now;
		if (Now - BellSince < BellPull)
			ItoMagnetCoop::Want(Companion, UMagnetGenericComponent::Get(Bell));
		else
			LetGoOf(Companion, Bell);
		return true;
	}

	// ------------------------------------------------------------------ the bridge inside the gyro core

	AActor FloorOf(AHazePlayerCharacter Character) const
	{
		return IsStanding(Character) ? UHazeMovementComponent::Get(Character).DownHit.Actor : nullptr;
	}

	// ItoMagnetCoop keeps the pair apart from the gate until the button is pounded; this adds the work between the two.
	bool StepCore(UItoSecondHandState State, AHazePlayerCharacter Companion, float DeltaTime)
	{
		UItoMagnetCoopState Gate = UItoMagnetCoopState::Get();
		if (!ItoMagnetCoop::IsOpen() || Gate.Use != EItoMagnetUse::Gate || !ItoSecondHand::FindBridge(State) || State.Button.IsButtonGroundPounded())
			return false;
		const FVector Pivot = State.Bridge.BridgePivot.WorldLocation;
		AHazePlayerCharacter Cody = Player.IsCody() ? Player : Companion;
		const bool bInside = ItoMagnetCoop::InsideCore(ItoSwim::InWater(Cody), Cody.ActorLocation.Distance(Pivot));
		AboardTime = FloorOf(Cody) == State.Bridge ? AboardTime + DeltaTime : 0.f;
		const FVector Tip = ItoSecondHand::WalkEnd(State.Bridge.BridgePivot.ForwardVector, State.Bridge.BridgePivot.UpVector);
		if (Companion.IsMay())
			return bInside && ItoSwim::InWater(Companion) && StepBridge(State, Companion, Cody, Pivot, Tip);
		return StepCody(State, Gate, Companion, Pivot, Tip, bInside);
	}

	// Her magnet follows her around the core, so she swims to where the bridge has to point.
	bool StepBridge(UItoSecondHandState State, AHazePlayerCharacter May, AHazePlayerCharacter Cody, FVector Pivot, FVector Tip)
	{
		if (!Starts(State, May, State.Bridge))
			return false;
		const FVector Offset = Cody.ActorLocation - Pivot;
		const FVector Goal = ItoSecondHand::Window(AboardTime > AboardFor ? 2 : ItoSecondHand::NearestWindow(Offset));
		const float Off = ItoSecondHand::AngleBetween(Tip, Goal);
		bRests = Off < (bRests ? ItoSecondHand::LostLine : ItoSecondHand::LinedUp);
		const float Now = Time::GetGameTimeSeconds();
		if (bRests)
		{
			LetGoOf(May, State.Bridge);
			ItoCompanionMove::Release(MoveOwner, "the bridge is in place");
			SetStep(State, May, "Waiting for Partner", "the bridge points at the window");
			bEndChosen = false;
			return true;
		}
		const FVector From = May.ActorLocation - Pivot;
		if (!bEndChosen)
		{
			bEndChosen = true;
			bFarEnd = From.DotProduct(Tip) < 0.f;
			BestTurn = 360.f;
			TurnedAt = Now;
		}
		if (Off < BestTurn - 2.f)
		{
			BestTurn = Off;
			TurnedAt = Now;
		}
		else if (Now - TurnedAt > StuckAfter)
		{
			bFarEnd = !bFarEnd;
			BestTurn = 360.f;
			TurnedAt = Now;
			LetGoOf(May, State.Bridge);
			ItoLog::Info("SecondHand", "the bridge did not turn: May takes its other end");
		}
		const FVector Turn = ItoSecondHand::TurnTo(Tip, Goal);
		const FVector Way = bFarEnd ? Turn * -1.f : Turn;
		UMagnetGenericComponent Magnet = EndMagnet(State, bFarEnd ? Tip * -1.f : Tip, Pivot);
		SetStep(State, May, "Turning Bridge", "toward the window " + (AboardTime > AboardFor ? "above the button" : "Cody stands at"));
		if (Magnet != nullptr && ItoMagnetCoop::Reaches(Magnet, May) && ItoSecondHand::AngleBetween(From, Way) < 90.f)
			ItoMagnetCoop::Want(May, Magnet);
		else
			LetGoOf(May, State.Bridge);
		ItoCompanionMove::MoveToward(MoveOwner, "around the core with the bridge", Pivot + ItoSecondHand::Orbit(From, Way), false, SwimArrive);
		return true;
	}

	UMagnetGenericComponent EndMagnet(UItoSecondHandState State, FVector Tip, FVector Pivot) const
	{
		UMagnetGenericComponent Best = nullptr;
		float BestAlong = 0.f;
		for (UMagnetGenericComponent Magnet : State.Bridge.MagnetComponents)
		{
			const FVector Offset = Magnet.WorldLocation - Pivot;
			const float Along = Offset.DotProduct(Tip);
			if (Along <= BestAlong)
				continue;
			BestAlong = Along;
			Best = Magnet;
		}
		return Best;
	}

	// Cody's way: through the gate May holds, onto the end of the bridge, off it at the last window and onto the button.
	bool StepCody(UItoSecondHandState State, UItoMagnetCoopState Gate, AHazePlayerCharacter Cody, FVector Pivot, FVector Tip, bool bInside)
	{
		if (!bInside && ItoSwim::InWater(Cody))
		{
			if (!Gate.Magnet.IsInfluencedBy(Player) || ItoMagnetCoop::ShareTo(Gate, true) < GateOpen || !Starts(State, Cody, State.Bridge))
				return State.Target == State.Bridge;
			ItoAssist::NoteSeparation(Gate.Mechanism, "gyro core");
			ItoAssist::HoldPosition(Cody, Gate.Mechanism, "goes through the gate May holds", false, ItoStation::SeparatedKind);
			const FVector Entry = Pivot + ItoSecondHand::Window(0);
			const FVector Before = Gate.Mechanism.ActorLocation;
			SetStep(State, Cody, "Entering Core", "through the gate May holds");
			const bool bStraight = ItoSwim::Clear(Cody, Cody.ActorLocation, Entry);
			ItoCompanionMove::MoveToward(MoveOwner, "through the gate", bStraight ? Entry : Before, false, SwimArrive);
			return true;
		}
		if (!Starts(State, Cody, State.Bridge))
			return false;
		const float Now = Time::GetGameTimeSeconds();
		const FVector Here = Cody.ActorLocation;
		const FVector ToButton = State.Button.ActorLocation - Here;
		const FVector EndAt = Pivot + Tip * ItoSecondHand::WalkLength;
		const bool bAboard = FloorOf(Cody) == State.Bridge;
		const bool bAtLast = ItoSecondHand::AngleBetween(Tip, ItoSecondHand::Window(2)) < ItoSecondHand::LostLine;
		const bool bPast = !bAboard && ItoSecondHand::NearestWindow(Here - Pivot) == 2;
		if (bPast || (bAboard && bAtLast))
		{
			State.Outcome = "Cody is at the last window";
			SetStep(State, Cody, "Reaching Button", "the last window is open");
			ItoCompanionMove::MoveToward(MoveOwner, "to the button", State.Button.ActorLocation, false, WalkArrive);
			if (FlatDistance(Here, State.Button.ActorLocation) < PoundReach)
			{
				if (IsStanding(Cody) && Now - PoundedAt > PoundEvery)
				{
					PoundedAt = Now;
					ItoCompanionMove::Pound(MoveOwner, "the button of the core");
				}
			}
			else if (bAboard && ToButton.Size2D() > PoundReach && FlatDistance(Here, EndAt) < WalkArrive * 2.f)
				Hop(Now, "off the bridge");
			return true;
		}
		const bool bNear = Here.Distance(EndAt) < BoardReach;
		if (!bAboard && !bNear && IsStanding(Cody))
		{
			ItoCompanionMove::Release(MoveOwner, "the bridge is not here yet");
			SetStep(State, Cody, "Waiting for Bridge", "at its window");
			return true;
		}
		SetStep(State, Cody, bAboard ? "Riding Bridge" : "Boarding Bridge", "at the end that opens to the windows");
		ItoCompanionMove::MoveToward(MoveOwner, "at the end of the bridge", EndAt, false, WalkArrive);
		if (!bAboard && Here.Distance(EndAt) > WalkArrive * 2.f)
			Hop(Now, "onto the bridge");
		return true;
	}

	void Hop(float Now, FString Why)
	{
		if (Now - HoppedAt < HopEvery)
			return;
		HoppedAt = Now;
		ItoCompanionMove::Jump(MoveOwner, true, Why);
	}
}
