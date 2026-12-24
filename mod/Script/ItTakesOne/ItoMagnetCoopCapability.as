import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoStation;
import ItTakesOne.ItoRecall;
import ItTakesOne.ItoAuthority;
import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoMechanisms;
import ItTakesOne.ItoSnowGlobe;
import ItTakesOne.ItoMagnetCoop;
import ItTakesOne.ItoCrane;
import ItTakesOne.ItoPadRoute;
import ItTakesOne.ItoRailHooks;
import ItTakesOne.ItoPassage;
import ItTakesOne.ItoSwingAssist;
import ItTakesOne.ItoSwimFollow;
import Vino.LevelSpecific.Snowglobe.SnowGlobeForestCatapult;
import Vino.Movement.Components.MovementComponent;
import Vino.Buttons.GroundPoundButton;
import Vino.PlayerHealth.PlayerHealthStatics;

// Runs on the human. It follows both characters through one magnetic mechanism at a time, keeps the companion in the place its
// part needs and, with Automatic Companion on, lets it push, board and step off through the original movement and magnets.
class UItoMagnetCoopCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::GamePlay;

	const FString MoveOwner = "MagnetCoop";
	const FString ForestLevel = "/Game/Maps/SnowGlobe/Forest/SnowGlobe_Forest_BP";
	const FString CoreLevel = "/Game/Maps/SnowGlobe/Lake/SnowGlobe_Lake_Bubble_BP";
	const float GapReach = 900.f;
	const float ClimbReach = 260.f;
	const float StepHeight = 55.f;
	const float StepReach = 320.f;
	const float EdgeProbe = 90.f;
	const float JumpInterval = 1.2f;
	const float StandArrive = 70.f;
	const float LandArrive = 120.f;
	const float FallDepth = 700.f;
	const float LaunchCocked = 0.4f;
	const float LaunchedAway = 1500.f;
	const float ProbeEvery = 120.f;
	const float MagnetStandoff = 700.f;
	const float RefusalDelay = 1.5f;
	const float GateStandoff = 350.f;
	const float PairGrace = 0.15f;
	const float OwnLetGo = 1.1f;

	AHazePlayerCharacter Player;
	AActor HumanFloor;
	AActor HumanCarrier;
	AActor CompanionFloor;
	AActor CompanionCarrier;
	AActor CoreGate;
	AActor Core;
	AGroundPoundButton CoreButton;
	float CoreResolvedAt = -100.f;
	bool bPressed = false;
	bool bRequested = false;
	bool bLeased = false;
	bool bDismissed = false;
	bool bHolding = false;
	bool bPassageHold = false;
	bool bHumanRode = false;
	bool bAssisted = false;
	float RequestedAt = -1.f;
	float CockedAt = -1.f;
	float JumpedAt = -100.f;
	float LetGoAt = -100.f;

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

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		HumanFloor = nullptr;
		HumanCarrier = nullptr;
		CompanionFloor = nullptr;
		CompanionCarrier = nullptr;
		bPressed = false;
		bRequested = false;
		bLeased = false;
		bDismissed = false;
		bHolding = false;
		bPassageHold = false;
		bHumanRode = false;
		bAssisted = false;
		RequestedAt = -1.f;
		CockedAt = -1.f;
		LetGoAt = -100.f;
		UItoMagnetCoopState State = UItoMagnetCoopState::Get();
		if (State != nullptr)
			State.Role = EItoMagnetRole::None;
	}

	// The mechanism, both banks and who rides stay in the shared state, so the other character's instance goes on from here.
	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		ItoCompanionMove::Release(MoveOwner, "the human switched characters");
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UItoMagnetCoopState State = UItoMagnetCoopState::Get();
		AHazePlayerCharacter Companion = Player.OtherPlayer;
		if (State == nullptr || Companion == nullptr)
			return;
		if (State.KeptBy == Player && (IsActioning(ActionNames::PrimaryLevelAbility) || IsActioning(ActionNames::Cancel)))
			State.KeptBy = nullptr;
		if (Game::IsInLoadingScreen() || Player.bIsControlledByCutscene || Companion.bIsControlledByCutscene)
		{
			CloseMechanism(State, "a cutscene or a level load", EItoMagnetPhase::Restarted);
			return;
		}
		if (State.Mechanism != nullptr && !ItoMagnetCoop::IsOpen())
			CloseMechanism(State, "the mechanism was unloaded", EItoMagnetPhase::Restarted);
		if (State.Mechanism != nullptr && ItoRailHooks::Runs(State.Mechanism))
			CloseMechanism(State, "the pair crosses by both hooks", EItoMagnetPhase::Complete);
		if (State.Mechanism != nullptr && ItoPassage::Runs(State.Mechanism))
			CloseMechanism(State, "the pair takes turns at the passage", EItoMagnetPhase::Complete);
		TrackBoth(State, Companion);
		AActor Before = State.Mechanism;
		Discover(State, Companion);
		if (!ItoMagnetCoop::IsOpen())
			return;
		if (State.Mechanism != Before)
			TrackBoth(State, Companion);
		const bool bPress = State.Use == EItoMagnetUse::Pair ? ItoSnowGlobe::MagnetOf(Player) == State.Mechanism : ItoMagnetCoop::HeldBy(State, Player) != nullptr;
		if (bPress && !bPressed)
			NewPress(State);
		const FItoMagnetSide Aboard = SideFor(State, Player);
		if (Aboard.bRiding && !bHumanRode)
			bDismissed = false;
		bHumanRode = Aboard.bRiding;
		if (!ItoCoopTask::Ready(Player) || !ItoCoopTask::Ready(Companion))
		{
			MarkApart(State);
			ItoCompanionMove::Release(MoveOwner, "a character is dead or respawning");
			return;
		}
		WatchCommand(State, Companion);
		if (State.Use == EItoMagnetUse::Ride)
			StepRide(State, Companion, bPress);
		else if (State.Use == EItoMagnetUse::Launch)
			StepLaunch(State, Companion, bPress);
		else if (State.Use == EItoMagnetUse::Gate)
			StepGate(State, Companion, bPress);
		else if (State.Use == EItoMagnetUse::Pair)
			StepPair(State, Companion, bPress);
		else if (State.Use == EItoMagnetUse::Climb)
			StepClimb(State, Companion, bPress);
		else
			StepHold(State, Companion, bPress);
		bPressed = bPress;
	}

	// ------------------------------------------------------------------ who is where

	AActor FloorUnder(AHazePlayerCharacter Character) const
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Character);
		return Movement != nullptr && Movement.IsGrounded() ? Movement.DownHit.Actor : nullptr;
	}

	void TrackBoth(UItoMagnetCoopState State, AHazePlayerCharacter Companion)
	{
		AActor Under = FloorUnder(Player);
		if (Under != HumanFloor)
		{
			HumanFloor = Under;
			HumanCarrier = ItoMagnetCoop::MechanismOf(Under);
		}
		AActor UnderOther = FloorUnder(Companion);
		if (UnderOther != CompanionFloor)
		{
			CompanionFloor = UnderOther;
			CompanionCarrier = ItoMagnetCoop::MechanismOf(UnderOther);
		}
		if (Player.IsMay())
		{
			State.May = TrackSide(State, Player, State.May, HumanFloor, HumanCarrier);
			State.Cody = TrackSide(State, Companion, State.Cody, CompanionFloor, CompanionCarrier);
		}
		else
		{
			State.Cody = TrackSide(State, Player, State.Cody, HumanFloor, HumanCarrier);
			State.May = TrackSide(State, Companion, State.May, CompanionFloor, CompanionCarrier);
		}
	}

	// On the platform until it stands on other ground: a jump or a swing off it is still part of the ride.
	FItoMagnetSide TrackSide(UItoMagnetCoopState State, AHazePlayerCharacter Character, FItoMagnetSide Before, AActor Floor, AActor Carrier)
	{
		FItoMagnetSide Side = Before;
		Side.bGrounded = Floor != nullptr;
		if (IsPlayerDead(Character))
			return Side;
		const bool bOpen = ItoMagnetCoop::IsOpen();
		if (bOpen && Rides(State, Character, Carrier))
		{
			if (!Side.bRiding)
			{
				Side.bRiding = true;
				Side.bServed = false;
				Side.bBoardedAcross = Side.bAcross;
				ItoLog::Info("MagnetCoop", ItoLog::PlayerName(Character) + " is aboard " + State.Mechanism.Name.ToString() + " from " + (Side.bAcross ? "the far side" : "the origin"));
			}
			if (Floor != nullptr)
				RememberStand(State, Character);
			return Side;
		}
		if (Floor == nullptr)
			return Side;
		if (Carrier == nullptr && Floor != Core)
		{
			Side.Safe = Character.ActorLocation;
			Side.SafeFloor = Floor;
			Side.bHasSafe = true;
		}
		if (!bOpen)
		{
			Side.bRiding = false;
			return Side;
		}
		const bool bRode = Side.bRiding;
		Side.bRiding = false;
		if (State.Use == EItoMagnetUse::Ride)
		{
			const FVector FromBank = Character.ActorLocation - State.Bank;
			Side.bAcross = ItoMagnetCoop::Across(Side.bAcross, FromBank.DotProduct(State.Toward), State.Travel);
			Side.bServed = bRode ? Side.bAcross != Side.bBoardedAcross : Side.bServed;
		}
		else if (State.Use == EItoMagnetUse::Launch && bRode)
		{
			Side.bServed = Character.ActorLocation.Distance(State.Mechanism.ActorLocation) > LaunchedAway;
			Side.bAcross = Side.bServed;
		}
		if (bRode && Side.bServed)
		{
			State.bHasLanding = true;
			State.Landing = Character.ActorLocation;
		}
		if (bRode)
			ItoLog::Info("MagnetCoop", ItoLog::PlayerName(Character) + " stepped off " + State.Mechanism.Name.ToString() + " at " + ItoLog::Location(Character.ActorLocation)
				+ (Side.bServed ? ": crossed, standing on " + ItoLog::Describe(Floor) : ": still on its own side"));
		return Side;
	}

	bool Rides(UItoMagnetCoopState State, AHazePlayerCharacter Character, AActor Carrier)
	{
		if (State.Use == EItoMagnetUse::Launch)
		{
			return InCrate(State.Mechanism, Character);
		}
		if (State.Use != EItoMagnetUse::Ride)
			return false;
		if (Carrier == State.Mechanism)
			return true;
		USwingPointComponent Point = ItoSwingAssist::PointOf(Character);
		return Point != nullptr && Point.Owner == State.Mechanism;
	}

	bool InCrate(AActor Actor, AHazePlayerCharacter Character) const
	{
		ASnowGlobeForestCatapult Catapult = Cast<ASnowGlobeForestCatapult>(Actor);
		return Catapult != nullptr && (Catapult.PlayerInCrate == Character || Catapult.LaunchedPlayer == Character);
	}

	void RememberStand(UItoMagnetCoopState State, AHazePlayerCharacter Character)
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Character);
		UPrimitiveComponent Component = Movement.DownHit.Component;
		if (Component == nullptr)
			return;
		State.RideComponent = Component;
		State.RideLocal = Component.WorldTransform.InverseTransformPosition(Character.ActorLocation);
	}

	FItoMagnetSide SideFor(UItoMagnetCoopState State, AHazePlayerCharacter Character) const
	{
		if (Character.IsMay())
			return State.May;
		return State.Cody;
	}

	// ------------------------------------------------------------------ which mechanism

	void Discover(UItoMagnetCoopState State, AHazePlayerCharacter Companion)
	{
		bool bByMagnet = false;
		AActor Found = InHand(Player);
		if (Found != nullptr)
			bByMagnet = true;
		else
			Found = Carrying(Player, HumanCarrier);
		if (Found == nullptr)
			Found = Carrying(Companion, CompanionCarrier);
		if (Found != nullptr && WentOn(State, Found))
			Found = nullptr;
		if (Found == nullptr)
			Found = InHand(Companion);
		const bool bByCrane = Found == nullptr;
		if (Found == nullptr)
			Found = ClimbedCrane(Companion);
		if (Found == nullptr)
			Found = GyroPuzzle(Companion);
		if (Found == nullptr || Found == State.Mechanism)
			return;
		if (ItoMagnetCoop::IsOpen())
		{
			if (State.May.bRiding || State.Cody.bRiding || ItoMagnetCoop::HeldBy(State, Player) != nullptr)
				return;
			if (ItoMagnetCoop::HeldBy(State, Companion) != nullptr && !(bRequested && bByMagnet))
				return;
			const FItoMagnetSide Mine = SideFor(State, Player);
			const bool bApart = ItoMagnetCoop::CarriesBoth(ItoMagnetCoop::ClassNameOf(State.Mechanism)) && State.May.bAcross != State.Cody.bAcross;
			if (bApart && !bDismissed && !LeftBehind(State, Mine))
				return;
			CloseMechanism(State, "the pair works " + Found.Name.ToString() + " now", EItoMagnetPhase::Abandoned);
		}
		Open(State, Found, Carrying(Player, HumanCarrier) == Found ? Player : Companion);
		if (bByCrane && State.Use == EItoMagnetUse::Climb)
			bDismissed = false;
	}

	// The human left this one behind with the companion still on it: the ordinary regroup brings the companion, until the human returns.
	bool WentOn(UItoMagnetCoopState State, AActor Found) const
	{
		return Found == State.Gone && Player.ActorLocation.Distance(State.GoneAt) > State.GoneReach;
	}

	AActor InHand(AHazePlayerCharacter Character)
	{
		AActor Held = ItoSnowGlobe::MagnetOf(Character);
		return Held != nullptr && !ItoRailHooks::Runs(Held) && !ItoPassage::Runs(Held) && ItoMagnetCoop::UseOf(ItoMagnetCoop::ClassNameOf(Held)) != EItoMagnetUse::None ? Held : nullptr;
	}

	AActor Carrying(AHazePlayerCharacter Character, AActor Carrier)
	{
		USwingPointComponent Point = ItoSwingAssist::PointOf(Character);
		AActor Under = Point != nullptr ? Point.Owner : Carrier;
		if (ItoRailHooks::Runs(Under) || ItoPassage::Runs(Under))
			return nullptr;
		const EItoMagnetUse Use = ItoMagnetCoop::UseOf(ItoMagnetCoop::ClassNameOf(Under));
		if (Use == EItoMagnetUse::Launch)
			return InCrate(Under, Character) ? Under : nullptr;
		return Use == EItoMagnetUse::Ride ? Under : nullptr;
	}

	// The crane puzzle runs on between its magnet's uses: Cody on a wall, a roof or the arm still needs the other character at it.
	AActor ClimbedCrane(AHazePlayerCharacter Companion)
	{
		return ItoCrane::ActiveCrane();
	}

	// Cody at the gate, or one character in the core's air and the other in the water, until the button inside is pounded.
	AActor GyroPuzzle(AHazePlayerCharacter Companion)
	{
		if (!FindCore() || CoreButton.IsButtonGroundPounded())
			return nullptr;
		return (AtGate() || InCore(Player) != InCore(Companion)) ? CoreGate : nullptr;
	}

	bool FindCore()
	{
		if (!System::IsValid(CoreGate) && Time::GetRealTimeSeconds() - CoreResolvedAt > 3.f)
		{
			CoreResolvedAt = Time::GetRealTimeSeconds();
			CoreGate = PlacedIn(CoreLevel, "BP_SnowGlobe_GyroGate_2");
			Core = PlacedIn(CoreLevel, "BP_SnowGlobe_GyroBridge_2");
			CoreButton = Cast<AGroundPoundButton>(PlacedIn(CoreLevel, "GroundPoundButton_1"));
		}
		return System::IsValid(CoreGate) && System::IsValid(Core) && System::IsValid(CoreButton);
	}

	bool InCore(AHazePlayerCharacter Character) const
	{
		return ItoMagnetCoop::InsideCore(ItoSwim::InWater(Character), Character.ActorLocation.Distance(Core.ActorLocation));
	}

	// Only May can take the gate's magnet, so only a human Cody needs the companion there.
	bool AtGate() const
	{
		return Player.IsCody() && ItoMagnetCoop::NeedsGate(Player.ActorLocation.Distance(CoreGate.ActorLocation), PastTheGate());
	}

	float PastTheGate() const
	{
		return ItoMagnetCoop::PastGate(Player.ActorLocation, CoreGate.ActorLocation, Core.ActorLocation);
	}

	AActor PlacedIn(FString Level, FString ActorName) const
	{
		return Cast<AActor>(FindObject(nullptr, ItoMechanisms::PlacedPath(Level, ActorName)));
	}

	void Open(UItoMagnetCoopState State, AActor Mechanism, AHazePlayerCharacter Passenger)
	{
		if (!ItoSolo::ShouldAdapt(Mechanism, ItoMagnetCoop::Family) || !ItoMagnetCoop::Resolve(State, Mechanism))
			return;
		State.Mechanism = Mechanism;
		State.Use = ItoMagnetCoop::UseOf(ItoMagnetCoop::ClassNameOf(Mechanism));
		AActor Floor = ItoMagnetCoop::Sibling(Mechanism, ItoMagnetCoop::FloorOf(Mechanism.Name.ToString()));
		State.Platform = Floor != nullptr ? Floor : Mechanism;
		State.bAsked = false;
		State.bHasLanding = false;
		State.RideComponent = nullptr;
		State.Role = EItoMagnetRole::None;
		State.Reason = "";
		State.Gone = nullptr;
		State.Phase = EItoMagnetPhase::Recognized;
		State.PhaseWhy = "";
		State.PhaseAt = Time::GetGameTimeSeconds();
		State.Travel = 0.f;
		State.Toward = FVector::ZeroVector;
		State.May.bRiding = false;
		State.May.bServed = false;
		State.May.bAcross = false;
		State.Cody.bRiding = false;
		State.Cody.bServed = false;
		State.Cody.bAcross = false;
		bPressed = false;
		bPassageHold = false;
		CockedAt = -1.f;
		FString Way = "";
		if (State.Use == EItoMagnetUse::Ride)
		{
			const FItoMagnetSide Side = SideFor(State, Passenger);
			FVector Bank = Passenger.ActorLocation;
			if (Side.bHasSafe)
				Bank = Side.Safe;
			ItoMagnetCoop::SetBanks(State, Bank);
			Way = "; from " + ItoLog::Location(State.Bank) + " it travels " + int(State.Travel) + " uu to its " + (State.bFarIsHigh ? "upper" : "lower") + " end";
		}
		ItoAssist::ReportMechanism(Mechanism, ItoMagnetCoop::Family, ItoMagnetCoop::Family, "one character holds the magnet while the other uses the mechanism ("
			+ ItoMagnetCoop::UseName(State.Use) + ")");
		ItoLog::Info("MagnetCoop", ItoMagnetCoop::UseName(State.Use) + " " + ItoLog::Describe(Mechanism) + " in use, magnet "
			+ (State.Magnet.Polarity == EMagnetPolarity::Plus_Red ? "red" : "blue") + Way);
	}

	// Only a change of phase is logged, so a pause that lasts, or a platform that swings empty, says so once.
	void SetPhase(UItoMagnetCoopState State, EItoMagnetPhase Phase, FString Why)
	{
		if (State.Phase == Phase)
			return;
		ItoLog::Info("MagnetCoop", State.Mechanism.Name.ToString() + " " + ItoMagnetCoop::PhaseName(State.Phase) + " -> " + ItoMagnetCoop::PhaseName(Phase) + ": " + Why);
		State.Phase = Phase;
		State.PhaseWhy = Why;
		State.PhaseAt = Time::GetGameTimeSeconds();
	}

	// Nobody holds or rides it at this moment. The puzzle, both banks and who has crossed stay as they are.
	void Interrupt(UItoMagnetCoopState State, AHazePlayerCharacter Companion, FString Why, float Grace)
	{
		const float Now = Time::GetGameTimeSeconds();
		const bool bCalledOff = ItoAssist::ShouldLetGo(Companion) && Now - LetGoAt > OwnLetGo;
		const FItoMagnetSide Theirs = SideFor(State, Player);
		const float Paused = State.Phase == EItoMagnetPhase::Interrupted ? Now - State.PhaseAt : 0.f;
		const FString End = ItoMagnetCoop::PauseEnd(bCalledOff, LeftBehind(State, Theirs), Paused, Grace);
		if (!End.IsEmpty())
		{
			CloseMechanism(State, End, EItoMagnetPhase::Abandoned);
			return;
		}
		StopOperating(State, Why);
		ItoCompanionMove::Release(MoveOwner, Why);
		SetRole(State, Companion, EItoMagnetRole::None, "");
		SetPhase(State, EItoMagnetPhase::Interrupted, Why);
	}

	void CloseMechanism(UItoMagnetCoopState State, FString Why, EItoMagnetPhase Phase)
	{
		if (State.Mechanism == nullptr)
			return;
		StopOperating(State, Why);
		ItoCompanionMove::Release(MoveOwner, Why);
		State.Released = Why;
		SetPhase(State, Phase, Why);
		if (State.Use != EItoMagnetUse::Climb)
			ItoAssist::EndSeparation(State.Mechanism, Why);
		if (Phase == EItoMagnetPhase::Abandoned && State.Magnet != nullptr)
		{
			State.Gone = State.Mechanism;
			State.GoneAt = State.Magnet.WorldLocation;
			State.GoneReach = State.Magnet.GetDistance(EHazeActivationPointDistanceType::Visible);
		}
		State.Mechanism = nullptr;
		State.Platform = nullptr;
		State.Magnets.Empty();
		State.Magnet = nullptr;
		State.Rotor = nullptr;
		State.Rail = nullptr;
		State.RideComponent = nullptr;
		State.Use = EItoMagnetUse::None;
		State.Role = EItoMagnetRole::None;
		State.KeptBy = nullptr;
		State.HoldEnd = "";
		bHolding = false;
		bPassageHold = false;
		bAssisted = false;
	}

	void NewPress(UItoMagnetCoopState State)
	{
		State.May.bServed = false;
		State.Cody.bServed = false;
		bDismissed = false;
	}

	// The companion command moved or freed the companion: its automatic part waits for the human's next action on the mechanism.
	void WatchCommand(UItoMagnetCoopState State, AHazePlayerCharacter Companion)
	{
		const bool bLost = bHolding && !ItoAssist::HoldsPosition(Companion);
		const bool bLeaseLost = bLeased && !ItoAssist::Owns(State.Mechanism);
		const bool bAskedOff = bLeased && ItoAssist::CurrentFamily() == ItoMagnetCoop::Family && ItoAssist::TakeReleaseRequest(State.Mechanism);
		if (!ItoRecall::IsPending() && !bLost && !bLeaseLost && !bAskedOff)
		{
			if (ItoAssist::PendingAssist() != 0)
				bDismissed = false;
			return;
		}
		if (!bDismissed)
			ItoLog::Info("MagnetCoop", "the companion command or a recall took " + ItoLog::PlayerName(Companion) + " off " + State.Mechanism.Name.ToString()
				+ "; it takes part again when the human uses the mechanism");
		bDismissed = true;
		bAssisted = false;
		bHolding = false;
		bPassageHold = false;
		State.bAsked = false;
		StopOperating(State, "the companion command called it off");
		ItoCompanionMove::Release(MoveOwner, "the companion command called it off");
		ItoAssist::EndSeparation(State.Mechanism, "the companion command called it off");
	}

	// ------------------------------------------------------------------ transport

	void StepRide(UItoMagnetCoopState State, AHazePlayerCharacter Companion, bool bPress)
	{
		const FItoMagnetSide Mine = SideFor(State, Companion);
		const FItoMagnetSide Theirs = SideFor(State, Player);
		const bool bAuto = IsAutomatic() && !bDismissed;
		const bool bBoth = ItoMagnetCoop::CarriesBoth(ItoMagnetCoop::ClassNameOf(State.Mechanism));
		const bool bHolds = ItoMagnetCoop::HeldBy(State, Companion) != nullptr;
		const bool bElsewhere = HoldsElsewhere(State, Companion);
		const float Needed = ItoMagnetCoop::Needed(State);
		const bool bMyGoal = ItoMagnetCoop::GoalIsHigh(State.bFarIsHigh, Mine.bAcross);
		const bool bTheirGoal = ItoMagnetCoop::GoalIsHigh(State.bFarIsHigh, Theirs.bAcross);
		const float MyPush = ItoMagnetCoop::PushOf(State, Companion);
		const float TheirPush = ItoMagnetCoop::PushOf(State, Player);
		const float Speed = ItoMagnetCoop::ShareSpeed(State);
		if (bPress && !Mine.bRiding && !Mine.bServed && !(bBoth && Mine.bAcross) && ItoMagnetCoop::Useful(TheirPush, bMyGoal, Needed))
			State.bAsked = true;
		if (State.bAsked && (Mine.bRiding || Mine.bServed || !bAuto || bElsewhere || LeftBehind(State, Theirs)))
			State.bAsked = false;
		if (!StaysOpen(State, Mine, Theirs, bBoth, bAuto, bPress || bHolds))
		{
			if (bBoth && Mine.bAcross && Theirs.bAcross)
				CloseMechanism(State, "both characters crossed", EItoMagnetPhase::Complete);
			else if (!bBoth && Theirs.bServed)
				CloseMechanism(State, "the passenger stands on the far side", EItoMagnetPhase::Complete);
			else if (Mine.bRiding)
				CloseMechanism(State, "the human went on past it", EItoMagnetPhase::Abandoned);
			else
				Interrupt(State, Companion, "the platform is empty and its magnet is free", 0.f);
			return;
		}
		if (Mine.bServed || Theirs.bServed)
			SetPhase(State, EItoMagnetPhase::StepDone, "one character crossed");
		else
			SetPhase(State, EItoMagnetPhase::Active, "in use");
		if (bElsewhere)
		{
			SetRole(State, Companion, EItoMagnetRole::None, "");
			StopOperating(State, "the companion holds another mechanism");
			return;
		}
		const bool bCanRide = ItoMagnetCoop::ClassNameOf(State.Mechanism) != "BP_SwingPulley_C";
		const bool bBoard = bCanRide && (State.bAsked || (bBoth && Theirs.bAcross && !Mine.bAcross));
		const bool bInRange = ItoMagnetCoop::InRange(State, Companion) && ItoMagnetCoop::Serves(State, Companion);
		const bool bOpposed = bPress && ItoMagnetCoop::Opposes(MyPush, TheirPush);
		const bool bUseful = bInRange && !bOpposed && ItoMagnetCoop::Useful(MyPush, bTheirGoal, Needed);
		const bool bAtGoal = ItoMagnetCoop::Arrived(ItoMagnetCoop::ShareTo(State, bMyGoal), Speed);
		const bool bTheyArrived = ItoMagnetCoop::Arrived(ItoMagnetCoop::ShareTo(State, bTheirGoal), Speed);
		const EItoMagnetRole Role = ItoMagnetCoop::RoleFor(bAuto, Mine.bRiding, Theirs.bRiding, bAtGoal, bHolds, bUseful, bBoard, Mine.bAcross, Theirs.bAcross);
		const bool bServed = State.KeptBy == Player ? Mine.bServed : Theirs.bServed;
		SetHoldEnd(State, ItoMagnetCoop::HoldEndFor(State.Use, bRequested, Role != EItoMagnetRole::Operator, bServed, bHolds && bOpposed, false));
		if (bDismissed)
			return;
		SetRole(State, Companion, Role, ReasonFor(State, Role, Companion));
		MarkApart(State);
		if (Role != EItoMagnetRole::None)
			Keep(State, Companion);
		const bool bLanding = Theirs.bRiding && bTheyArrived && (Role == EItoMagnetRole::Operator || Role == EItoMagnetRole::Holding);
		Announce(State, bLanding ? "Waiting for Landing" : ItoMagnetCoop::ActivityFor(Role, State.Use));
		if (Role == EItoMagnetRole::Operator && (bRequested || !bHolds))
			Operate(State, Companion);
		else
			StopOperating(State, "its part is " + ItoMagnetCoop::RoleName(Role));
		if (RescuedOnOwnSide(State, Companion, Mine))
			return;
		if (Role == EItoMagnetRole::Boarding)
			GoAboard(State, Companion);
		else if (Role == EItoMagnetRole::Disembarking)
			StepOff(State, Companion, Mine, Theirs, bAtGoal);
		else if (Theirs.bRiding && bAuto && !Mine.bRiding && !bHolds && !bUseful && !bOpposed)
			TakeMagnetPlace(State, Companion, bTheirGoal, bInRange);
		else
			ItoCompanionMove::Release(MoveOwner, "in place");
	}

	// Its magnet or its place already serves another mechanism, so this one never moves it.
	bool HoldsElsewhere(UItoMagnetCoopState State, AHazePlayerCharacter Companion) const
	{
		AActor Held = ItoSnowGlobe::MagnetOf(Companion);
		return Held != nullptr && Held != State.Mechanism;
	}

	// The human crossed and went on: far past the mechanism's own reach the ordinary regroup takes over.
	bool LeftBehind(UItoMagnetCoopState State, FItoMagnetSide Theirs) const
	{
		return Theirs.bGrounded && !Theirs.bRiding
			&& Player.ActorLocation.Distance(State.Magnet.WorldLocation) > State.Magnet.GetDistance(EHazeActivationPointDistanceType::Visible);
	}

	bool StaysOpen(UItoMagnetCoopState State, FItoMagnetSide Mine, FItoMagnetSide Theirs, bool bBoth, bool bAuto, bool bInfluenced) const
	{
		if (Theirs.bRiding || bInfluenced)
			return true;
		if (bAuto && LeftBehind(State, Theirs))
			return false;
		if (Mine.bRiding || State.bAsked)
			return true;
		if (!bBoth)
			return Mine.bServed && Mine.bAcross && !Theirs.bServed;
		return Mine.bAcross != Theirs.bAcross;
	}

	FString ReasonFor(UItoMagnetCoopState State, EItoMagnetRole Role, AHazePlayerCharacter Companion) const
	{
		const FString Human = ItoLog::PlayerName(Player);
		if (Role == EItoMagnetRole::Operator || Role == EItoMagnetRole::Holding)
			return ItoMagnetCoop::PolarityName(Companion) + " magnet keeps " + State.Mechanism.Name.ToString() + " for " + Human;
		if (Role == EItoMagnetRole::Passenger)
			return "rides " + State.Platform.Name.ToString() + "; it steps off only at the far side";
		if (Role == EItoMagnetRole::Boarding)
			return "goes aboard " + State.Platform.Name.ToString() + " for " + Human + "'s magnet";
		if (Role == EItoMagnetRole::Disembarking)
			return "steps off " + State.Platform.Name.ToString();
		if (Role == EItoMagnetRole::WaitingAtDestination)
			return "crossed and waits for " + Human;
		if (Role == EItoMagnetRole::WaitingAtOrigin)
			return "waits on its side of " + State.Mechanism.Name.ToString();
		return "";
	}

	// ------------------------------------------------------------------ catapult

	void StepLaunch(UItoMagnetCoopState State, AHazePlayerCharacter Companion, bool bPress)
	{
		ASnowGlobeForestCatapult Catapult = Cast<ASnowGlobeForestCatapult>(State.Mechanism);
		const FItoMagnetSide Mine = SideFor(State, Companion);
		const FItoMagnetSide Theirs = SideFor(State, Player);
		if (Mine.bServed || Theirs.bServed)
		{
			AfterLaunch(State, Mine.bServed ? Companion : Player);
			return;
		}
		const bool bAuto = IsAutomatic() && !bDismissed;
		const bool bHolds = ItoMagnetCoop::HeldBy(State, Companion) != nullptr;
		if (bPress && Catapult.PlayerInCrate == nullptr)
			State.bAsked = true;
		if (State.bAsked && (Mine.bRiding || !bAuto || LeftBehind(State, Theirs)))
			State.bAsked = false;
		if (!Mine.bRiding && !Theirs.bRiding && !bPress && !bHolds && !State.bAsked)
		{
			Interrupt(State, Companion, "the crate is empty and its magnet is free", 0.f);
			return;
		}
		SetPhase(State, EItoMagnetPhase::Active, "in use");
		const bool bCocked = Catapult.State == ESnowGlobeForestCatapultState::Cocked;
		if (!bCocked)
			CockedAt = -1.f;
		else if (CockedAt < 0.f)
			CockedAt = Time::GetGameTimeSeconds();
		const bool bReady = bCocked && Time::GetGameTimeSeconds() - CockedAt > LaunchCocked;
		const bool bLaunching = Catapult.State == ESnowGlobeForestCatapultState::Launching || Catapult.LaunchedPlayer != nullptr;
		const bool bInRange = ItoMagnetCoop::InRange(State, Companion) && ItoMagnetCoop::Serves(State, Companion);
		const bool bPull = Catapult.PlayerInCrate == Player && bInRange && !bReady && !bLaunching;
		const EItoMagnetRole Role = ItoMagnetCoop::RoleFor(bAuto, Mine.bRiding, Theirs.bRiding && !Mine.bRiding, false, bHolds && !bRequested, bPull, State.bAsked, false, false);
		SetHoldEnd(State, ItoMagnetCoop::HoldEndFor(State.Use, bRequested, Role != EItoMagnetRole::Operator, Theirs.bRiding && bReady, false, false));
		if (bDismissed)
			return;
		SetRole(State, Companion, Role, Role == EItoMagnetRole::Operator ? "pulls the catapult back for " + ItoLog::PlayerName(Player) + " and lets go once it is cocked"
			: ReasonFor(State, Role, Companion));
		MarkApart(State);
		if (Role != EItoMagnetRole::None)
			Keep(State, Companion);
		Announce(State, ItoMagnetCoop::ActivityFor(Role, State.Use));
		if (Role == EItoMagnetRole::Operator)
			Operate(State, Companion);
		else
			StopOperating(State, bReady ? "the catapult is cocked: letting go launches " + ItoLog::PlayerName(Player) : "its part is " + ItoMagnetCoop::RoleName(Role));
		if (Role == EItoMagnetRole::Boarding)
			Approach(Companion, Catapult.CrateCollision.WorldLocation, "into the catapult crate", StandArrive);
		else if (bAuto && Theirs.bRiding && !Mine.bRiding && !bInRange)
			WalkTo(Companion, State.Magnet.WorldLocation, "toward the catapult's magnet", MagnetStandoff);
		else
			ItoCompanionMove::Release(MoveOwner, "in place");
	}

	// The launched character landed on the cart's far side; the other one still has to ride the cart there.
	void AfterLaunch(UItoMagnetCoopState State, AHazePlayerCharacter Launched)
	{
		AActor Cart = PlacedIn(ForestLevel, "BP_SnowGlobe_Forest_MagnetCart_2");
		CloseMechanism(State, ItoLog::PlayerName(Launched) + " was launched and landed", EItoMagnetPhase::Complete);
		if (Cart == nullptr)
			return;
		Open(State, Cart, Launched.OtherPlayer);
		if (Launched.IsMay())
			State.May.bAcross = true;
		else
			State.Cody.bAcross = true;
	}

	// ------------------------------------------------------------------ passages and the crane

	void StepHold(UItoMagnetCoopState State, AHazePlayerCharacter Companion, bool bPress)
	{
		const FItoMagnetSide Theirs = SideFor(State, Player);
		const bool bAuto = IsAutomatic() && !bDismissed && !ItoPadRoute::IsRunning() && !HoldsElsewhere(State, Companion);
		const bool bHolds = ItoMagnetCoop::HeldBy(State, Companion) != nullptr;
		const float Open = ItoMagnetCoop::OpenSign(ItoMagnetCoop::Value(State), ItoMagnetCoop::Rest(State), ItoMagnetCoop::EndValue(State, false), ItoMagnetCoop::EndValue(State, true));
		State.Magnet = ItoMagnetCoop::MagnetFor(State, Player, Open);
		const float TheirPush = ItoMagnetCoop::PushOf(State, Player);
		State.Magnet = ItoMagnetCoop::MagnetFor(State, Companion, Open);
		const float MyPush = ItoMagnetCoop::PushOf(State, Companion);
		const bool bInRange = ItoMagnetCoop::InRange(State, Companion) && ItoMagnetCoop::Serves(State, Companion);
		if (bPressed && !bPress && !bHolds)
			HandOver(State, Companion, bAuto && bInRange, MyPush, TheirPush, Open);
		if (bPassageHold && (bPress || !bAuto || !bInRange || LeftBehind(State, Theirs)))
			bPassageHold = false;
		const bool bConflict = bHolds && bPress && ItoMagnetCoop::Opposes(MyPush, TheirPush);
		const bool bTaken = bHolds && bPress && !bConflict;
		SetHoldEnd(State, ItoMagnetCoop::HoldEndFor(State.Use, bRequested, !bPassageHold, false, bConflict, bTaken));
		if (!bPress && !bHolds && !bPassageHold)
		{
			Interrupt(State, Companion, "its magnet is free", 0.f);
			return;
		}
		SetPhase(State, EItoMagnetPhase::Active, "its magnet is held");
		if (bDismissed)
			return;
		const EItoMagnetRole Role = bPassageHold ? EItoMagnetRole::Operator : (bHolds ? EItoMagnetRole::Holding : EItoMagnetRole::None);
		SetRole(State, Companion, Role, ReasonFor(State, Role, Companion));
		Announce(State, ItoMagnetCoop::ActivityFor(Role, State.Use));
		if (bPassageHold && (bRequested || !bHolds))
			Operate(State, Companion);
		else
			StopOperating(State, "the human has the mechanism");
	}

	// The crane's own module says when May pulls and where she stands; the magnet, the lease and the hold rule are those of every mechanism.
	void StepClimb(UItoMagnetCoopState State, AHazePlayerCharacter Companion, bool bPress)
	{
		const bool bHolds = ItoMagnetCoop::HeldBy(State, Companion) != nullptr;
		const bool bEngaged = ItoCrane::IsEngaged();
		if (!bEngaged && !bPress && !bHolds)
		{
			CloseMechanism(State, ItoCrane::Outcome(), ItoCrane::IsComplete() ? EItoMagnetPhase::Complete : EItoMagnetPhase::Abandoned);
			return;
		}
		const bool bPulls = bEngaged && !bDismissed && Companion.IsMay() && ItoCrane::Pulls();
		const bool bAuto = bPulls || (bEngaged && !bDismissed && Companion.IsMay() && IsAutomatic());
		SetHoldEnd(State, ItoMagnetCoop::HoldEndFor(State.Use, bRequested, !bPulls, false, false, false));
		SetPhase(State, EItoMagnetPhase::Active, "the crane puzzle runs");
		if (bDismissed)
			return;
		EItoMagnetRole Role = EItoMagnetRole::None;
		if (bPulls)
			Role = EItoMagnetRole::Operator;
		else if (bHolds)
			Role = EItoMagnetRole::Holding;
		SetRole(State, Companion, Role, bPulls ? ItoCrane::PullReason() : ReasonFor(State, Role, Companion));
		if (bPulls)
		{
			Operate(State, Companion);
			return;
		}
		StopOperating(State, "the crane stands where Cody needs it, or May changes her place");
		if (bAuto && bHolds)
			ItoAssist::RequestLetGo(Companion);
	}

	// The human let the passage go: the other pole takes it only when it pushes the same way from where the companion stands.
	void HandOver(UItoMagnetCoopState State, AHazePlayerCharacter Companion, bool bCan, float MyPush, float TheirPush, float Open)
	{
		if (Open == 0.f)
			return;
		const float Needed = ItoMagnetCoop::Needed(State);
		if (bCan && ItoMagnetCoop::Useful(MyPush, Open > 0.f, Needed))
		{
			bPassageHold = true;
			return;
		}
		if (ItoMagnetCoop::Useful(TheirPush, Open > 0.f, Needed))
			ItoCoopTask::Fail("hold " + State.Mechanism.Name.ToString() + " and switch characters: " + ItoMagnetCoop::PolarityName(Player) + " keeps it open, "
				+ ItoMagnetCoop::PolarityName(Companion) + " pushes the other way from there");
	}

	// ------------------------------------------------------------------ the gyro core and the double lock

	void StepGate(UItoMagnetCoopState State, AHazePlayerCharacter Companion, bool bPress)
	{
		if (!FindCore())
			return;
		if (CoreButton.IsButtonGroundPounded())
		{
			if (ItoSnowGlobe::MagnetOf(Companion) != nullptr)
				ItoAssist::RequestLetGo(Companion);
			CloseMechanism(State, "the core's button is pounded", EItoMagnetPhase::Complete);
			return;
		}
		const bool bAuto = IsAutomatic() && !bDismissed;
		const bool bInside = InCore(Companion);
		const bool bApart = InCore(Player) != bInside;
		const bool bNeeded = AtGate();
		const bool bHolds = State.Magnet.IsInfluencedBy(Companion);
		if (!bApart && !bNeeded && !bPress && !bHolds)
		{
			CloseMechanism(State, "nobody is at the gate and the pair is together", EItoMagnetPhase::Abandoned);
			bDismissed = false;
			return;
		}
		const bool bThrough = Player.IsCody() && PastTheGate() >= ItoMagnetCoop::GatePassed;
		SetPhase(State, EItoMagnetPhase::Active, "the pair works the core");
		SetHoldEnd(State, ItoMagnetCoop::HoldEndFor(State.Use, bRequested, !bNeeded, bThrough, false, false));
		if (bDismissed)
			return;
		const FVector Opened = OpenedHandle(State);
		const bool bReaches = ItoMagnetCoop::InRange(State, Companion) && ItoMagnetCoop::Serves(State, Companion)
			&& ItoMagnetCoop::Useful(ItoMagnetCoop::PushAt(State, Companion, Opened), true, ItoMagnetCoop::StrongPush);
		const EItoMagnetRole Role = ItoMagnetCoop::GateRole(bAuto && bNeeded, bHolds, bApart, bInside);
		SetRole(State, Companion, Role, bInside && bApart ? "works inside the core while " + ItoLog::PlayerName(Player) + " turns it from the water" : ReasonFor(State, Role, Companion));
		MarkApart(State);
		if (Role != EItoMagnetRole::None)
			Keep(State, Companion);
		Announce(State, ItoMagnetCoop::ActivityFor(Role, State.Use));
		if (Role == EItoMagnetRole::Operator && (bReaches || bHolds))
			Operate(State, Companion);
		else
			StopOperating(State, bThrough ? "the human is through the gate" : "its part is " + ItoMagnetCoop::RoleName(Role));
		const FItoMagnetSide Mine = SideFor(State, Companion);
		if (bInside && RescuedOnOwnSide(State, Companion, Mine))
			return;
		if (Role == EItoMagnetRole::Operator && !bReaches)
			SwimToMagnet(State, Companion, Opened);
		else
			ItoCompanionMove::Release(MoveOwner, "in place");
	}

	FVector OpenedHandle(UItoMagnetCoopState State) const
	{
		return State.Magnet.WorldLocation + ItoMagnetCoop::Motion(State) * (ItoMagnetCoop::EndValue(State, true) - ItoMagnetCoop::Value(State));
	}

	// The magnet rises with the gate and pulls it back down once it passes her, so she waits above its open position.
	void SwimToMagnet(UItoMagnetCoopState State, AHazePlayerCharacter Companion, FVector Opened)
	{
		const FVector Spot = Opened + ItoMagnetCoop::Motion(State) * GateStandoff;
		const FVector Here = Companion.ActorLocation;
		FVector Goal = Spot;
		if (!ItoSwim::Clear(Companion, Here, Spot))
			Goal = FVector(Here.X, Here.Y, Spot.Z);
		if (ItoSwim::InWater(Companion) && ItoSwim::Clear(Companion, Here, Goal))
		{
			ItoCompanionMove::MoveToward(MoveOwner, "to the gate's magnet", Goal, false, StandArrive);
			return;
		}
		ItoCompanionMove::Release(MoveOwner, "no clear way to the gate's magnet");
		ItoCoopTask::Fail(ItoLog::PlayerName(Companion) + " has no clear way to the gate's magnet: switch, hold it from above and switch back");
	}

	// The lock breaks only while both characters hold it, each its own magnet, so each one's hold serves the other.
	void StepPair(UItoMagnetCoopState State, AHazePlayerCharacter Companion, bool bPress)
	{
		UMagnetGenericComponent Own = ItoMagnetCoop::OwnMagnet(State.Mechanism, Companion);
		if (Own == nullptr || Own.bIsDisabled)
		{
			CloseMechanism(State, "the lock is broken", EItoMagnetPhase::Complete);
			return;
		}
		State.Magnet = Own;
		const bool bHolds = Own.IsInfluencedBy(Companion);
		if (!bPress && !bHolds)
		{
			Interrupt(State, Companion, "both of its magnets are free", PairGrace);
			return;
		}
		SetPhase(State, EItoMagnetPhase::Active, "its magnets are held");
		SetHoldEnd(State, ItoMagnetCoop::HoldEndFor(State.Use, bRequested, !bPress, false, false, false));
		if (bDismissed)
			return;
		const bool bOperates = bPress && IsAutomatic() && ItoMagnetCoop::InRange(State, Companion);
		const EItoMagnetRole Role = bOperates ? EItoMagnetRole::Operator : (bHolds ? EItoMagnetRole::Holding : EItoMagnetRole::None);
		SetRole(State, Companion, Role, ReasonFor(State, Role, Companion));
		Announce(State, ItoMagnetCoop::ActivityFor(Role, State.Use));
		if (bOperates && (bRequested || !bHolds))
			Operate(State, Companion);
		else
			StopOperating(State, "the human let the lock go");
	}

	// ------------------------------------------------------------------ the companion's part

	bool IsAutomatic() const
	{
		return ItoConfig::IsOn(ItoConfig::AutoCompanion) || ItoAssist::IsAssistWindowOpen() || bAssisted;
	}

	void SetHoldEnd(UItoMagnetCoopState State, FString Why)
	{
		State.HoldEnd = Why;
		State.HoldEndAt = Time::GetGameTimeSeconds();
	}

	void SetRole(UItoMagnetCoopState State, AHazePlayerCharacter Companion, EItoMagnetRole Role, FString Reason)
	{
		State.Reason = Reason;
		if (State.Role == Role)
			return;
		ItoLog::Info("MagnetCoop", ItoLog::PlayerName(Companion) + " on " + State.Mechanism.Name.ToString() + ": " + ItoMagnetCoop::RoleName(State.Role) + " -> "
			+ ItoMagnetCoop::RoleName(Role) + (Reason.IsEmpty() ? "" : " (" + Reason + ")"));
		State.Role = Role;
	}

	void MarkApart(UItoMagnetCoopState State)
	{
		if (!bDismissed && (State.Use == EItoMagnetUse::Ride || State.Use == EItoMagnetUse::Launch || State.Use == EItoMagnetUse::Gate))
			ItoAssist::NoteSeparation(State.Mechanism, ItoMagnetCoop::UseName(State.Use) + " " + State.Mechanism.Name.ToString());
	}

	void Keep(UItoMagnetCoopState State, AHazePlayerCharacter Companion)
	{
		ItoAssist::HoldPosition(Companion, State.Mechanism, ItoMagnetCoop::RoleName(State.Role) + ": " + State.Reason, false, ItoStation::SeparatedKind);
		bHolding = true;
	}

	void Announce(UItoMagnetCoopState State, FString Activity)
	{
		if (!Activity.IsEmpty())
			ItoAssist::NoteActivity(Activity);
	}

	void Operate(UItoMagnetCoopState State, AHazePlayerCharacter Companion)
	{
		if (!ItoAssist::Owns(State.Mechanism))
		{
			const bool bOnRequest = !ItoConfig::IsOn(ItoConfig::AutoCompanion);
			if (!ItoAssist::Acquire(State.Mechanism, ItoMagnetCoop::Family, ItoMagnetCoop::RoleName(State.Role), State.Reason, nullptr,
				bOnRequest ? EItoAssistMode::Manual : EItoAssistMode::Auto))
				return;
			bAssisted = bOnRequest;
			ItoAssist::AcceptAssist(ItoMagnetCoop::Family, State.Mechanism, State.Reason);
			bLeased = true;
			ItoAssist::SetPhase(State.Mechanism, EItoAssistPhase::Engaging, "taking the magnet");
		}
		const float Now = Time::GetGameTimeSeconds();
		if (!bRequested)
			RequestedAt = Now;
		bRequested = true;
		ItoMagnetCoop::Want(Companion, State.Magnet);
		if (State.Magnet.IsInfluencedBy(Companion))
		{
			RequestedAt = Now;
			ItoAssist::SetPhase(State.Mechanism, EItoAssistPhase::Holding, "the magnet is on");
		}
		else if (Now - RequestedAt > RefusalDelay)
			ItoCoopTask::Fail(ItoLog::PlayerName(Companion) + " cannot keep its magnet on " + State.Mechanism.Name.ToString() + " from " + ItoLog::Location(Companion.ActorLocation)
				+ ": its sight to the magnet is blocked");
	}

	void StopOperating(UItoMagnetCoopState State, FString Why)
	{
		if (!bRequested && !bLeased)
			return;
		State.WantedBy = nullptr;
		const bool bOn = State.Magnet != nullptr && State.Magnet.IsInfluencedBy(Player.OtherPlayer);
		if (bRequested && bOn)
		{
			LetGoAt = Time::GetGameTimeSeconds();
			ItoAssist::RequestLetGo(Player.OtherPlayer);
		}
		if (bLeased && ItoAssist::Owns(State.Mechanism) && ItoAssist::CurrentFamily() == ItoMagnetCoop::Family)
			ItoAssist::Release(State.Mechanism, Why);
		State.Released = Why;
		bRequested = false;
		bLeased = false;
		RequestedAt = -1.f;
	}

	// A cart on rails is pulled from ahead and pushed from behind: the companion walks to the side its own pole works from.
	void TakeMagnetPlace(UItoMagnetCoopState State, AHazePlayerCharacter Companion, bool bGoalHigh, bool bInRange)
	{
		const FString Who = ItoLog::PlayerName(Companion);
		if (State.Rail != nullptr && ItoMagnetCoop::Serves(State, Companion))
		{
			UMagneticPlayerComponent Magnet = UMagneticPlayerComponent::Get(Companion);
			const float Ahead = bGoalHigh == State.Magnet.HasOppositePolarity(Magnet) ? 1.f : -1.f;
			const FVector Spot = State.Magnet.WorldLocation + ItoMagnetCoop::Motion(State) * Ahead * MagnetStandoff;
			if (WalkTo(Companion, Spot, "to its side of the magnet", LandArrive))
				return;
		}
		ItoCompanionMove::Release(MoveOwner, "no way to its side of the magnet");
		if (bInRange)
			ItoCoopTask::Fail(ItoMagnetCoop::PolarityName(Companion) + " pushes " + State.Platform.Name.ToString() + " back from this side: let " + Who + " ride first");
		else
			ItoCoopTask::Fail(Who + " is out of the magnet's reach: switch to place " + Who + " at the magnet");
	}

	void GoAboard(UItoMagnetCoopState State, AHazePlayerCharacter Companion)
	{
		FVector Spot;
		if (!StandSpot(State, Companion, Spot))
		{
			ItoCompanionMove::Release(MoveOwner, "waiting for the platform");
			return;
		}
		Approach(Companion, Spot, "aboard " + State.Platform.Name.ToString(), StandArrive);
	}

	void StepOff(UItoMagnetCoopState State, AHazePlayerCharacter Companion, FItoMagnetSide Mine, FItoMagnetSide Theirs, bool bAtGoal)
	{
		FVector Spot;
		if (!bAtGoal && Mine.bHasSafe)
			Spot = Mine.Safe;
		else if (State.bHasLanding)
			Spot = State.Landing;
		else if (Theirs.bGrounded && !Theirs.bRiding && Theirs.bAcross != Mine.bAcross)
			Spot = Theirs.Safe;
		else if (!SearchLanding(State, Companion, Mine.bAcross, Spot))
		{
			ItoCompanionMove::Release(MoveOwner, "no safe landing in reach yet");
			ItoCoopTask::Fail(ItoLog::PlayerName(Companion) + " finds no safe landing from " + State.Platform.Name.ToString() + ": switch to step off");
			return;
		}
		Approach(Companion, Spot, "off " + State.Platform.Name.ToString(), LandArrive);
	}

	// The spot another rider stood on, moved along with the platform, or a walkable point of the platform itself.
	bool StandSpot(UItoMagnetCoopState State, AHazePlayerCharacter Companion, FVector& OutSpot)
	{
		if (System::IsValid(State.RideComponent))
		{
			OutSpot = State.RideComponent.WorldTransform.TransformPosition(State.RideLocal);
			return true;
		}
		FVector Origin;
		FVector Extent;
		State.Platform.GetActorBounds(false, Origin, Extent);
		TArray<FVector> Candidates;
		if (State.Platform == State.Mechanism)
			Candidates.Add(State.Magnet.WorldLocation);
		Candidates.Add(Origin);
		Candidates.Add(Origin + FVector(Extent.X * 0.5f, 0.f, 0.f));
		Candidates.Add(Origin - FVector(Extent.X * 0.5f, 0.f, 0.f));
		Candidates.Add(Origin + FVector(0.f, Extent.Y * 0.5f, 0.f));
		Candidates.Add(Origin - FVector(0.f, Extent.Y * 0.5f, 0.f));
		for (FVector Candidate : Candidates)
		{
			FVector Ground;
			AActor Floor = GroundAt(Companion, Candidate, Ground);
			if (Floor == nullptr || ItoMagnetCoop::MechanismOf(Floor) != State.Mechanism)
				continue;
			OutSpot = Ground;
			return true;
		}
		return false;
	}

	AActor GroundAt(AHazePlayerCharacter Companion, FVector Location, FVector& OutGround) const
	{
		TArray<AActor> Ignore;
		Ignore.Add(Companion);
		Ignore.Add(Player);
		const FVector Up = Companion.MovementWorldUp;
		FVector Level = Location;
		Level.Z = Companion.ActorLocation.Z;
		FHitResult Hit;
		if (!System::LineTraceSingle(Level + Up * 400.f, Level - Up * 600.f, ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Hit, true)
			|| !Hit.bBlockingHit || Hit.ImpactNormal.DotProduct(Up) < ItoRecall::WalkableNormal)
			return nullptr;
		OutGround = Hit.ImpactPoint;
		return Hit.Actor;
	}

	bool SearchLanding(UItoMagnetCoopState State, AHazePlayerCharacter Companion, bool bAcross, FVector& OutSpot)
	{
		const bool bLift = FMath::Abs(State.Toward.Z) > 0.5f;
		FVector Ahead = State.Toward * (bAcross ? -1.f : 1.f);
		if (bLift)
			Ahead = Companion.ActorForwardVector;
		const int Directions = bLift ? 8 : 5;
		for (int Step = 1; Step <= 6; ++Step)
		{
			for (int Index = 0; Index < Directions; ++Index)
			{
				const float Turn = bLift ? 45.f * float(Index) : 20.f * float(Index % 2 == 0 ? Index / 2 : -(Index + 1) / 2);
				const FVector Candidate = Companion.ActorLocation + Ahead.RotateAngleAxis(Turn, FVector::UpVector) * (150.f * float(Step));
				FVector Ground;
				AActor Floor = GroundAt(Companion, Candidate, Ground);
				if (Floor == nullptr || ItoMagnetCoop::MechanismOf(Floor) != nullptr)
					continue;
				FString Why;
				if (ItoRecall::ValidateSpot(Companion, Companion.MovementWorldUp, Ground, Ground, "", false, OutSpot, Why))
					return true;
			}
		}
		return false;
	}

	// ------------------------------------------------------------------ movement

	bool EdgeAhead(AHazePlayerCharacter Companion, FVector Offset) const
	{
		const FVector Up = Companion.MovementWorldUp;
		const FVector Ahead = Companion.ActorLocation + Math::ConstrainVectorToPlane(Offset, Up).GetSafeNormal() * EdgeProbe;
		return !FloorBelow(Companion, Ahead);
	}

	bool FloorBelow(AHazePlayerCharacter Companion, FVector Location) const
	{
		TArray<AActor> Ignore;
		Ignore.Add(Companion);
		Ignore.Add(Player);
		FHitResult Hit;
		const FVector Up = Companion.MovementWorldUp;
		return System::LineTraceSingle(Location + Up * 60.f, Location - Up * 200.f, ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Hit, true)
			&& Hit.bBlockingHit;
	}

	// Walks up to the edge, jumps only a gap the character can make, and waits there while the platform is out of reach.
	void Approach(AHazePlayerCharacter Companion, FVector Spot, FString Purpose, float Arrive)
	{
		const FVector Up = Companion.MovementWorldUp;
		const FVector Offset = Spot - Companion.ActorLocation;
		const float Flat = Math::ConstrainVectorToPlane(Offset, Up).Size();
		const float Rise = Offset.DotProduct(Up);
		if (FloorUnder(Companion) == nullptr)
		{
			ItoCompanionMove::MoveToward(MoveOwner, Purpose, Spot, false, Arrive * 0.5f);
			return;
		}
		const bool bEdge = Flat > EdgeProbe && EdgeAhead(Companion, Offset);
		if (bEdge && (Flat > GapReach || Rise > ClimbReach))
		{
			ItoCompanionMove::Release(MoveOwner, "waiting at the edge, " + int(Flat) + " uu from the spot");
			return;
		}
		ItoCompanionMove::MoveToward(MoveOwner, Purpose, Spot, bEdge && Flat > StepReach, Arrive * 0.5f);
		const bool bStep = Rise >= StepHeight && Flat <= StepReach;
		if ((!bEdge && !bStep) || Time::GetGameTimeSeconds() - JumpedAt < JumpInterval)
			return;
		JumpedAt = Time::GetGameTimeSeconds();
		ItoCompanionMove::Jump(MoveOwner, Flat > StepReach || Rise > 120.f, Purpose + ", " + int(Flat) + " uu across and " + int(Rise) + " uu up");
	}

	// Only over continuous ground on the companion's own level.
	bool WalkTo(AHazePlayerCharacter Companion, FVector Spot, FString Purpose, float Arrive)
	{
		const FVector Up = Companion.MovementWorldUp;
		const FVector Way = Math::ConstrainVectorToPlane(Spot - Companion.ActorLocation, Up);
		const float Length = Way.Size() - Arrive;
		if (Length <= 0.f)
			return false;
		const FVector Direction = Way.GetSafeNormal();
		for (float Along = ProbeEvery; Along < Length; Along += ProbeEvery)
		{
			if (!FloorBelow(Companion, Companion.ActorLocation + Direction * Along))
				return false;
		}
		ItoCompanionMove::MoveToward(MoveOwner, Purpose, Companion.ActorLocation + Way, Length > 600.f, Arrive);
		return true;
	}

	// A companion that missed the platform goes back to its own bank, never to the human's side.
	bool RescuedOnOwnSide(UItoMagnetCoopState State, AHazePlayerCharacter Companion, FItoMagnetSide Mine)
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Companion);
		if (Movement == nullptr || Movement.IsGrounded() || !Mine.bHasSafe || ItoSwingAssist::IsSwinging(Companion) || !System::IsValid(Mine.SafeFloor))
			return false;
		const FVector Up = Companion.MovementWorldUp;
		const FVector Drop = Mine.Safe - Companion.ActorLocation;
		const bool bLift = FMath::Abs(State.Toward.Z) > 0.5f;
		if (bLift || Drop.DotProduct(Up) < FallDepth || Movement.Velocity.DotProduct(Up) >= 0.f)
			return false;
		FString Refusal;
		if (!ItoAuthority::AllowsCompanionAt("Magnet co-op", Mine.Safe, Refusal))
			return false;
		ItoCompanionMove::Release(MoveOwner, "fell from the crossing");
		const FVector Facing = Math::ConstrainVectorToPlane(State.Magnet.WorldLocation - Mine.Safe, Up).GetSafeNormal();
		Companion.TeleportActor(Mine.Safe, Facing.IsNearlyZero() ? Companion.ActorRotation : Facing.Rotation());
		Movement.StopMovement();
		Companion.CleanupCurrentMovementTrail();
		Companion.MeshOffsetComponent.ResetRotationWithTime(0.f);
		ItoLog::MarkTeleport(Companion);
		State.LastRecovery = ItoLog::PlayerName(Companion) + " fell from " + State.Mechanism.Name.ToString() + ", back on its own side at " + ItoLog::Location(Mine.Safe);
		ItoAuthority::NoteRecovery(State.LastRecovery);
		ItoLog::Info("MagnetCoop", State.LastRecovery);
		return true;
	}
}
