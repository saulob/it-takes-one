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
import ItTakesOne.ItoSwingAssist;
import ItTakesOne.ItoPassage;
import ItTakesOne.ItoStageCapability;
import Cake.LevelSpecific.SnowGlobe.Magnetic.Magnets.MagnetGenericComponent;
import Vino.LevelSpecific.Snowglobe.SnowGlobeMagnetRotatingComponent;
import Vino.Movement.Swinging.SwingPoint;
import Vino.Movement.Components.MovementComponent;

// Runs on the human: the companion keeps a forest passage open for the human from its own side and crosses while the human keeps it open.
class UItoPassageCapability : UItoStageCapability
{
	const float StartDwell = 0.7f;
	const float SpotArrive = 110.f;
	const float HoldReach = 260.f;
	const float LetGoEvery = 1.f;
	const float LeftFor = 3.f;
	const float WaitsFor = 12.f;
	const float LaneSlack = 160.f;
	const float StillTurn = 25.f;
	const int MaxFalls = 2;
	const int MaxTries = 3;

	float SeenFor = 0.f;
	float AwayFor = 0.f;
	float WaitedFor = 0.f;
	float HungAt = -100.f;
	float LetGoAt = -100.f;
	float TickTime = 0.f;
	int Falls = 0;
	int Tries = 0;
	bool bWants = false;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
		MoveOwner = "Passage";
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		JumpedAt = -100.f;
		LetGoAt = -100.f;
		Forget();
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		UItoPassageState State = UItoPassageState::Get();
		if (State != nullptr)
			End(State, Player, "the human switched characters");
	}

	void Forget()
	{
		SeenFor = 0.f;
		AwayFor = 0.f;
		WaitedFor = 0.f;
		HungAt = -100.f;
		SwungOffAt = -100.f;
		Falls = 0;
		Tries = 0;
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UItoPassageState State = UItoPassageState::Get();
		AHazePlayerCharacter Companion = Player.OtherPlayer;
		if (State == nullptr || Companion == nullptr)
			return;
		if (Game::IsInLoadingScreen() || Player.bIsControlledByCutscene || Companion.bIsControlledByCutscene)
		{
			End(State, Companion, "a cutscene or a level load");
			return;
		}
		if (!ItoConfig::IsOn(ItoConfig::AutoCompanion) || ItoRecall::IsPending() || ItoAssist::IsBusy() || !ItoCoopTask::Ready(Player) || !ItoCoopTask::Ready(Companion))
		{
			End(State, Companion, "the companion is not free for it");
			return;
		}
		if (State.Kind == EItoPassage::None && !Starts(State, Companion, DeltaTime))
			return;
		if (!ItoPassage::Resolve(State, State.Kind))
		{
			End(State, Companion, "the passage was unloaded");
			return;
		}
		if (Leaves(State, Companion, DeltaTime))
			return;
		ItoAssist::NoteSeparation(State.First, "forest passage");
		ItoAssist::HoldPosition(Companion, State.First, "crosses the " + ItoPassage::KindName(State.Kind) + " with the human", false, ItoStation::SeparatedKind);
		TickTime = DeltaTime;
		bWants = false;
		const FVector Here = ItoPassage::Local(State.Kind, Companion.ActorLocation);
		if (Here.Z < ItoPassage::FallBelow(State.Kind))
			Recover(State, Companion);
		else if (State.Kind == EItoPassage::Bridges)
			StepBridges(State, Companion, Here);
		else if (State.Kind == EItoPassage::Log)
			StepLog(State, Companion);
		else
			StepLeaf(State, Companion, Here);
		if (!bWants)
			LetGo(State, Companion);
	}

	// ------------------------------------------------------------------ start and end

	bool Starts(UItoPassageState State, AHazePlayerCharacter Companion, float DeltaTime)
	{
		const EItoPassage Kind = ItoPassage::KindAt(Player.ActorLocation);
		const bool bHere = Kind != EItoPassage::None && ItoPassage::InZone(Kind, Companion.ActorLocation) && ItoPassage::Resolve(State, Kind);
		const bool bSettled = IsStanding(Player) && IsStanding(Companion);
		const bool bHangs = Kind == EItoPassage::Log && (ItoSwingAssist::IsSwinging(Player) || ItoSwingAssist::IsSwinging(Companion));
		if (!bHere || (!bSettled && !bHangs) || !IsNeeded(State, Kind, Companion))
		{
			SeenFor = 0.f;
			return false;
		}
		SeenFor += DeltaTime;
		if (SeenFor < StartDwell || !ItoSolo::ShouldAdapt(State.First, "Passage"))
			return false;
		Forget();
		State.Kind = Kind;
		State.bCrossing = false;
		ItoLog::Info("Passage", ItoLog::PlayerName(Companion) + " plays the other half of the " + ItoPassage::KindName(Kind) + " for " + ItoLog::PlayerName(Player));
		return true;
	}

	bool IsNeeded(UItoPassageState State, EItoPassage Kind, AHazePlayerCharacter Companion)
	{
		if (Kind == EItoPassage::Bridges)
			return !AreLocked(State);
		const EItoPassageSide Mine = ItoPassage::SideOf(Kind, Companion.ActorLocation);
		if (ItoPassage::SideOf(Kind, Player.ActorLocation) != EItoPassageSide::Across)
			return true;
		if (Mine == EItoPassageSide::Across)
			return false;
		return Kind == EItoPassage::Log || HeldLeaf(State, Player) != nullptr || CrossesAlone(Kind, Companion);
	}

	bool AreLocked(UItoPassageState State) const
	{
		return State.FirstLeaf.bIsDisabled && State.SecondLeaf.bIsDisabled;
	}

	bool Leaves(UItoPassageState State, AHazePlayerCharacter Companion, float DeltaTime)
	{
		if (State.Kind == EItoPassage::Bridges ? AreLocked(State) : (IsAcross(State.Kind, Player) && IsAcross(State.Kind, Companion)))
		{
			End(State, Companion, State.Kind == EItoPassage::Bridges ? "both bridges locked open" : "both characters crossed");
			return true;
		}
		AwayFor = ItoPassage::InZone(State.Kind, Player.ActorLocation) ? 0.f : AwayFor + DeltaTime;
		if (AwayFor < LeftFor)
			return false;
		End(State, Companion, "the human left the passage");
		return true;
	}

	bool IsAcross(EItoPassage Kind, AHazePlayerCharacter Character) const
	{
		const EItoPassageSide Side = ItoPassage::SideOf(Kind, Character.ActorLocation);
		return Side == EItoPassageSide::Across && IsStanding(Character);
	}

	void End(UItoPassageState State, AHazePlayerCharacter Companion, FString Why)
	{
		EndGrapple();
		SeenFor = 0.f;
		if (State.Kind == EItoPassage::None)
			return;
		LetGo(State, Companion);
		State.Kind = EItoPassage::None;
		State.bCrossing = false;
		State.Step = "";
		State.Outcome = Why;
		ItoLog::Info("Passage", "ends: " + Why);
		ItoCompanionMove::Release(MoveOwner, Why);
		ItoAssist::EndSeparation(State.First, Why);
	}

	// ------------------------------------------------------------------ shared moves

	void SetStep(UItoPassageState State, AHazePlayerCharacter Companion, FString Step, FString Detail)
	{
		ItoAssist::NoteActivity(Step);
		if (State.Step == Step)
			return;
		State.Step = Step;
		ItoLog::Info("Passage", ItoLog::PlayerName(Companion) + ": " + Step + " (" + Detail + ")");
	}

	void WalkPast(UItoPassageState State, AHazePlayerCharacter Companion, FVector Next, FVector Final, FString Step, FString Purpose)
	{
		const FVector There = ItoPassage::Spot(State.Kind, Next);
		const FVector Last = ItoPassage::Spot(State.Kind, Final);
		State.Goal = Last;
		SetStep(State, Companion, Step, Purpose);
		WalkTo(Companion, There, Last, Purpose, SpotArrive * 0.5f, FlatDistance(Companion.ActorLocation, There) + FlatDistance(There, Last));
	}

	// True once the companion stands there.
	bool StandsAt(UItoPassageState State, AHazePlayerCharacter Companion, FVector There, FString Purpose)
	{
		const FVector Here = ItoPassage::Local(State.Kind, Companion.ActorLocation);
		if (FlatDistance(Here, There) < SpotArrive)
		{
			ItoCompanionMove::Release(MoveOwner, "in place");
			return true;
		}
		WalkPast(State, Companion, State.Kind == EItoPassage::Bridges ? ItoPassage::NextOnPlatform(Here, There) : There, There, "Approaching Magnet", Purpose);
		return false;
	}

	void KeepMagnet(UItoPassageState State, AHazePlayerCharacter Companion, UMagnetGenericComponent Magnet, FString Detail)
	{
		bWants = true;
		State.Goal = Magnet.WorldLocation;
		SetStep(State, Companion, "Holding Magnet", Detail);
		ItoMagnetCoop::Want(Companion, Magnet);
	}

	USnowGlobeMagnetRotatingComponent HeldLeaf(UItoPassageState State, AHazePlayerCharacter Character) const
	{
		AActor Held = ItoSnowGlobe::MagnetOf(Character);
		if (Held == nullptr)
			return nullptr;
		if (Held == State.First)
			return State.FirstLeaf;
		return Held == State.Second ? State.SecondLeaf : nullptr;
	}

	void LetGo(UItoPassageState State, AHazePlayerCharacter Companion)
	{
		if (!ItoSolo::IsCompanion(Companion) || HeldLeaf(State, Companion) == nullptr || Time::GetGameTimeSeconds() - LetGoAt < LetGoEvery)
			return;
		LetGoAt = Time::GetGameTimeSeconds();
		ItoAssist::RequestLetGo(Companion);
	}

	// Back to where this try began; repeated falls end on the far side, except on the bridges, which nothing crosses before they lock.
	void Recover(UItoPassageState State, AHazePlayerCharacter Companion)
	{
		FVector Back = ItoPassage::EntryPlace(State.Kind, State.Lane);
		FVector Over = ItoPassage::ExitPlace(State.Kind, State.Lane);
		if (State.Kind == EItoPassage::Bridges)
		{
			Back = ItoPassage::BridgeEntry();
			Over = Back;
		}
		else if (State.Kind == EItoPassage::Log)
		{
			Back = ItoPassage::LogGrapple();
			Over = ItoPassage::Plateau();
		}
		const bool bOver = Falls >= MaxFalls;
		if (!Place(Companion, ItoPassage::Spot(State.Kind, bOver ? Over : Back), Player.ActorLocation, bOver ? "the crossing kept failing" : "it fell from the passage"))
			return;
		Falls = bOver ? 0 : Falls + 1;
		State.bCrossing = false;
		HungAt = -100.f;
	}

	// ------------------------------------------------------------------ gates, platform and mill door

	void StepLeaf(UItoPassageState State, AHazePlayerCharacter Companion, FVector Here)
	{
		const EItoPassageSide Mine = ItoPassage::SideOf(State.Kind, Companion.ActorLocation);
		const EItoPassageSide Theirs = ItoPassage::SideOf(State.Kind, Player.ActorLocation);
		USnowGlobeMagnetRotatingComponent Kept = HeldLeaf(State, Player);
		const bool bOpen = Kept != nullptr && ItoPassage::OpenOf(Kept) >= ItoPassage::OpenShare(State.Kind);
		if (IsStanding(Companion) && (Mine == EItoPassageSide::Across || (Mine == EItoPassageSide::Start && !bOpen)))
			State.bCrossing = false;
		if (State.bCrossing || Mine == EItoPassageSide::Between)
		{
			Cross(State, Companion, Here, Mine);
			return;
		}
		if (Theirs != EItoPassageSide::Across && ItoPassage::Holds(State.Kind, Companion.IsMay(), Mine))
		{
			KeepOpen(State, Companion, Mine == EItoPassageSide::Start);
			return;
		}
		if (Mine == EItoPassageSide::Across)
		{
			ItoCompanionMove::Release(MoveOwner, "across");
			SetStep(State, Companion, "Waiting for Partner", "across");
			return;
		}
		if (bOpen)
		{
			State.bCrossing = true;
			State.Lane = Kept == State.SecondLeaf ? -250.f : 250.f;
			WaitedFor = 0.f;
			Cross(State, Companion, Here, Mine);
			return;
		}
		if (Theirs == EItoPassageSide::Across && CrossesAlone(State.Kind, Companion))
		{
			CrossAlone(State, Companion);
			return;
		}
		if (StandsAt(State, Companion, ItoPassage::WaitPlace(State.Kind), "to the passage"))
			SetStep(State, Companion, "Waiting for Partner", "until the human keeps it open");
		WaitedFor = Theirs == EItoPassageSide::Across && Kept == nullptr ? WaitedFor + TickTime : 0.f;
		if (WaitedFor > WaitsFor)
			End(State, Companion, "the human keeps nothing open");
	}

	void KeepOpen(UItoPassageState State, AHazePlayerCharacter Companion, bool bStart)
	{
		const bool bSecond = State.Kind == EItoPassage::Gate && Companion.IsMay() && !bStart;
		const FVector There = ItoPassage::HoldPlace(State.Kind, Companion.IsMay(), bStart);
		const bool bKeeps = HeldLeaf(State, Companion) != nullptr;
		UMagnetGenericComponent Magnet = ItoPassage::MagnetFor(bSecond ? State.SecondLeaf : State.FirstLeaf, Companion, bKeeps);
		const bool bNear = FlatDistance(Companion.ActorLocation, ItoPassage::Spot(State.Kind, There)) < (bKeeps ? HoldReach : SpotArrive);
		if (Magnet != nullptr && bNear && IsStanding(Companion))
		{
			ItoCompanionMove::Release(MoveOwner, "at the magnet");
			KeepMagnet(State, Companion, Magnet, bStart ? "for the human to cross" : "for the human to follow");
			return;
		}
		StandsAt(State, Companion, There, "to its magnet");
	}

	void Cross(UItoPassageState State, AHazePlayerCharacter Companion, FVector Here, EItoPassageSide Mine)
	{
		const FVector Entry = ItoPassage::EntryPlace(State.Kind, State.Lane);
		const FVector Exit = ItoPassage::ExitPlace(State.Kind, State.Lane);
		const bool bAtEntry = Here.X > Entry.X - SpotArrive && FMath::Abs(Here.Y - Entry.Y) < LaneSlack;
		const bool bStands = IsStanding(Companion);
		if (!bStands && CrossesAlone(State.Kind, Companion))
			PushDoor(State, Companion);
		if (bStands && Mine == EItoPassageSide::Start && !bAtEntry)
			WalkPast(State, Companion, Entry, Exit, "Crossing Passage", "to the open passage");
		else if (bStands && !ItoPassage::JumpsHere(State.Kind, Here.X))
			WalkPast(State, Companion, Exit, Exit, "Crossing Passage", "through the open passage");
		else
			LeapOver(State, Companion, bStands, Exit, "over the passage");
	}

	void LeapOver(UItoPassageState State, AHazePlayerCharacter Companion, bool bStands, FVector Exit, FString Purpose)
	{
		State.Goal = ItoPassage::Spot(State.Kind, Exit);
		SetStep(State, Companion, "Crossing Passage", Purpose);
		const bool bJumps = Time::GetGameTimeSeconds() - JumpedAt > JumpEvery;
		if (!bStands || bJumps)
			ItoCompanionMove::MoveToward(MoveOwner, Purpose, State.Goal, true, SpotArrive * 0.5f);
		if (!bStands || !bJumps)
			return;
		JumpedAt = Time::GetGameTimeSeconds();
		State.LastMove = ItoLog::PlayerName(Companion) + " jumps " + Purpose;
		ItoCompanionMove::Jump(MoveOwner, true, Purpose);
	}

	// Nobody can hold the mill door from the yard: May keeps pushing it while she jumps over it.
	bool CrossesAlone(EItoPassage Kind, AHazePlayerCharacter Character) const
	{
		return Kind == EItoPassage::MillDoor && Character.IsMay();
	}

	void CrossAlone(UItoPassageState State, AHazePlayerCharacter May)
	{
		const FVector Exit = ItoPassage::ExitPlace(State.Kind, 0.f);
		if (Tries >= MaxTries && IsStanding(May))
		{
			if (Place(May, ItoPassage::Spot(State.Kind, Exit), Player.ActorLocation, "the door kept closing before it was across"))
				Tries = 0;
			return;
		}
		PushDoor(State, May);
		if (!IsStanding(May))
		{
			LeapOver(State, May, false, Exit, "over the open door");
			return;
		}
		const FVector Door = ItoPassage::Spot(State.Kind, ItoPassage::EntryPlace(State.Kind, 0.f));
		if (FlatDistance(May.ActorLocation, Door) > SpotArrive)
		{
			SetStep(State, May, "Crossing Passage", "pushes the door down for itself");
			ItoCompanionMove::MoveToward(MoveOwner, "to the door", Door, false, SpotArrive * 0.5f);
			return;
		}
		if (ItoPassage::OpenOf(State.FirstLeaf) < ItoPassage::OpenShare(State.Kind))
		{
			ItoCompanionMove::Release(MoveOwner, "until the door is down");
			return;
		}
		LeapOver(State, May, true, Exit, "over the open door");
		if (Time::GetGameTimeSeconds() - JumpedAt > 0.f)
			return;
		Tries += 1;
	}

	void PushDoor(UItoPassageState State, AHazePlayerCharacter May)
	{
		UMagnetGenericComponent Magnet = ItoPassage::MagnetFor(State.FirstLeaf, May, HeldLeaf(State, May) != nullptr);
		if (Magnet == nullptr)
			return;
		bWants = true;
		ItoMagnetCoop::Want(May, Magnet);
	}

	// ------------------------------------------------------------------ the two bridges

	// Only Cody reaches the red bridge at rest; May takes it over once it is turned, and Cody pulls the blue one from its end.
	void StepBridges(UItoPassageState State, AHazePlayerCharacter Companion, FVector Here)
	{
		const float Open = ItoPassage::OpenOf(State.FirstLeaf);
		UMagnetGenericComponent Red = ItoPassage::MagnetFor(State.FirstLeaf, Companion, HeldLeaf(State, Companion) == State.FirstLeaf);
		if (Companion.IsMay())
		{
			if (!StandsAt(State, Companion, ItoPassage::PullPlace(), "to the red bridge's outer side"))
				return;
			if (Red != nullptr && Open >= ItoPassage::BridgeHeldShare)
				KeepMagnet(State, Companion, Red, "keeps the red bridge for Cody");
			else
				SetStep(State, Companion, "Waiting for Partner", "until Cody pushes the red bridge over");
			return;
		}
		const bool bKept = HeldLeaf(State, Player) == State.FirstLeaf && Open >= ItoPassage::BridgeHeldShare;
		const EItoPassageSide Mine = ItoPassage::SideOf(State.Kind, Companion.ActorLocation);
		State.bCrossing = bKept || Mine != EItoPassageSide::Start;
		if (State.bCrossing)
			WalkBridge(State, Companion, Here);
		else if (StandsAt(State, Companion, ItoPassage::PushPlace(), "to the red bridge's inner side") && Red != nullptr)
			KeepMagnet(State, Companion, Red, "pushes the red bridge over until May keeps it");
	}

	void WalkBridge(UItoPassageState State, AHazePlayerCharacter Cody, FVector Here)
	{
		const FVector Entry = ItoPassage::BridgeEntry();
		const FVector Last = ItoPassage::BridgeEnd();
		if (ItoPassage::SideOf(State.Kind, Cody.ActorLocation) == EItoPassageSide::Start && FlatDistance(Here, Entry) > LaneSlack)
		{
			WalkPast(State, Cody, ItoPassage::NextOnPlatform(Here, Entry), Entry, "Crossing Passage", "to the red bridge");
			return;
		}
		UMagnetGenericComponent Blue = ItoPassage::MagnetFor(State.SecondLeaf, Cody, HeldLeaf(State, Cody) == State.SecondLeaf);
		if (Blue == nullptr || FlatDistance(Here, Last) > HoldReach)
		{
			WalkPast(State, Cody, Last, Last, "Crossing Passage", "to the end of the red bridge");
			return;
		}
		ItoCompanionMove::Release(MoveOwner, "at the end of the red bridge");
		KeepMagnet(State, Cody, Blue, "pulls the blue bridge to the red one");
	}

	// ------------------------------------------------------------------ the log

	void StepLog(UItoPassageState State, AHazePlayerCharacter Companion)
	{
		if (ItoSwingAssist::IsSwinging(Companion))
		{
			RideLog(State, Companion);
			return;
		}
		HungAt = -100.f;
		if (!IsStanding(Companion))
		{
			StepLogAir(State, Companion);
			return;
		}
		SwungOffAt = -100.f;
		const bool bTheyHang = ItoSwingAssist::PointOf(Player) == State.Point;
		const bool bTheyCrossed = ItoPassage::SideOf(State.Kind, Player.ActorLocation) == EItoPassageSide::Across;
		if (ItoPassage::SideOf(State.Kind, Companion.ActorLocation) == EItoPassageSide::Across)
			TurnLog(State, Companion, ItoPassage::LogPush(), bTheyHang && Companion.IsCody());
		else if (bTheyCrossed || (Companion.IsCody() && !bTheyHang))
			TakeLog(State, Companion);
		else
			TurnLog(State, Companion, ItoPassage::LogPull(bTheyHang && HeldLeaf(State, Companion) != nullptr), bTheyHang && Companion.IsMay());
	}

	// May pulls it from below and walks along with it; Cody pushes it from the plateau.
	void TurnLog(UItoPassageState State, AHazePlayerCharacter Companion, FVector Place, bool bNeeded)
	{
		const FVector Stand = ItoPassage::Spot(State.Kind, Place);
		UMagnetGenericComponent Magnet = bNeeded ? ItoPassage::MagnetFor(State.FirstLeaf, Companion, HeldLeaf(State, Companion) == State.FirstLeaf) : nullptr;
		const bool bThere = FlatDistance(Companion.ActorLocation, Stand) < SpotArrive;
		if (Magnet != nullptr && (bThere || HeldLeaf(State, Companion) != nullptr))
			KeepMagnet(State, Companion, Magnet, "turns the log for the human");
		else
			SetStep(State, Companion, bThere ? "Waiting for Partner" : "Approaching Magnet", "where it turns the log");
		if (bThere)
			ItoCompanionMove::Release(MoveOwner, "in place");
		else
			ItoCompanionMove::MoveToward(MoveOwner, "along with the log", Stand, false, SpotArrive * 0.5f);
	}

	void TakeLog(UItoPassageState State, AHazePlayerCharacter Companion)
	{
		const bool bRests = FMath::Abs(State.FirstLeaf.Rotation.Value) < ItoPassage::LogRest && FMath::Abs(State.FirstLeaf.Rotation.Velocity) < StillTurn;
		if (!StandsAt(State, Companion, ItoPassage::LogGrapple(), "under the log's hook"))
			return;
		if (!bRests)
		{
			SetStep(State, Companion, "Waiting for Hook", "until the log hangs still");
			return;
		}
		State.Goal = State.Point.WorldLocation;
		SetStep(State, Companion, "Grappling Hook", "jumps to the log's hook");
		ItoCompanionMove::MoveToward(MoveOwner, "to the log's hook", State.Goal, false, 50.f);
		if (Time::GetGameTimeSeconds() - JumpedAt < JumpEvery)
			return;
		JumpedAt = Time::GetGameTimeSeconds();
		ItoCompanionMove::Jump(MoveOwner, true, "to the log's hook");
	}

	void StepLogAir(UItoPassageState State, AHazePlayerCharacter Companion)
	{
		const bool bOver = SwungOffAt > 0.f;
		State.Goal = bOver ? ItoPassage::Spot(State.Kind, ItoPassage::Plateau()) : State.Point.WorldLocation;
		ItoCompanionMove::MoveToward(MoveOwner, bOver ? "onto the plateau" : "to the log's hook", State.Goal, false, 50.f);
		if (!bOver)
			Grapple(Companion, State.Point);
		else if (UHazeMovementComponent::Get(Companion).Velocity.Z < 0.f)
			ItoCompanionMove::AirJump(MoveOwner);
	}

	void RideLog(UItoPassageState State, AHazePlayerCharacter Companion)
	{
		if (HungAt < 0.f)
		{
			HungAt = Time::GetGameTimeSeconds();
			EndGrapple();
		}
		State.Goal = ItoPassage::Spot(State.Kind, ItoPassage::Plateau());
		const bool bReady = FlatDistance(State.Point.WorldLocation, State.Goal) < ItoPassage::LogNear && FMath::Abs(State.FirstLeaf.Rotation.Velocity) < StillTurn;
		SetStep(State, Companion, bReady ? "Leaving Hook" : "Riding Hook", bReady ? "to the plateau" : "while the human turns the log");
		ItoCompanionMove::MoveToward(MoveOwner, "swinging on the log", State.Goal, false, 50.f);
		if (!bReady || !SwingOff(Companion, State.Goal, HungAt))
			return;
		State.LastMove = ItoLog::PlayerName(Companion) + " jumps from the log to the plateau";
	}
}
