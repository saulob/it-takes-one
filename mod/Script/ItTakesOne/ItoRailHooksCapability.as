import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoStation;
import ItTakesOne.ItoRecall;
import ItTakesOne.ItoAuthority;
import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoSnowGlobe;
import ItTakesOne.ItoMagnetCoop;
import ItTakesOne.ItoSwingAssist;
import ItTakesOne.ItoRailHooks;
import ItTakesOne.ItoStageCapability;
import Cake.LevelSpecific.SnowGlobe.Magnetic.Magnets.MagnetGenericComponent;
import Cake.LevelSpecific.SnowGlobe.Magnetic.PlayerAttraction.MagneticPlayerAttractionComponent;
import Vino.LevelSpecific.Snowglobe.SnowGlobeMagnetSplineComponent;
import Vino.Movement.Components.MovementComponent;
import Vino.Movement.Swinging.SwingPoint;
import Vino.Movement.Swinging.SwingComponent;

// Runs on the human: the companion plays the other half of the two rail hooks, May on the catwalk or Cody on the hooks.
class UItoRailHooksCapability : UItoStageCapability
{
	const float StartDwell = 0.7f;
	const float SpotArrive = 120.f;
	const float EndSlack = 0.12f;
	const float HookReach = 2300.f;
	const float SecondReach = 2750.f;
	const float PlatformReach = 2400.f;
	const float StillSpeed = 60.f;
	const float LetGoEvery = 1.5f;
	const int MaxFalls = 2;

	float SeenFor = 0.f;
	float HungAt = -100.f;
	float LetGoAt = -100.f;
	int Falls = 0;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
		MoveOwner = "RailHooks";
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		SeenFor = 0.f;
		HungAt = -100.f;
		JumpedAt = -100.f;
		SwungOffAt = -100.f;
		LetGoAt = -100.f;
		Falls = 0;
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		UItoRailHooksState State = UItoRailHooksState::Get();
		if (State != nullptr)
			End(State, Player, "the human switched characters");
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UItoRailHooksState State = UItoRailHooksState::Get();
		AHazePlayerCharacter Companion = Player.OtherPlayer;
		if (State == nullptr || Companion == nullptr)
			return;
		if (Game::IsInLoadingScreen() || Player.bIsControlledByCutscene || Companion.bIsControlledByCutscene || !ItoRailHooks::Resolve(State))
		{
			End(State, Companion, "a cutscene, a level load or the cave was unloaded");
			State.Stage = EItoHookStage::Away;
			return;
		}
		AHazePlayerCharacter Cody = Game::GetCody();
		USwingPointComponent Point = ItoSwingAssist::PointOf(Cody);
		State.Stage = ItoRailHooks::StageFor(State.Stage, Point != nullptr && Point == State.FirstPoint, Point != nullptr && Point == State.SecondPoint, IsStanding(Cody),
			ItoRailHooks::OnPlatform(Cody.ActorLocation), ItoRailHooks::OnLedge(Cody.ActorLocation));
		if (!ItoConfig::IsOn(ItoConfig::AutoCompanion) || ItoRecall::IsPending() || ItoAssist::IsBusy() || !ItoCoopTask::Ready(Player) || !ItoCoopTask::Ready(Companion))
		{
			End(State, Companion, "the companion is not free for it");
			return;
		}
		if (!State.bEngaged && !Starts(State, Companion, DeltaTime))
			return;
		if (Leaves(State, Companion))
			return;
		ItoAssist::NoteSeparation(State.First, "rail hooks");
		ItoAssist::HoldPosition(Companion, State.First, Companion.IsMay() ? "pulls the hooks from the catwalk" : "crosses on the hooks", false, ItoStation::SeparatedKind);
		if (Companion.IsMay())
			StepMay(State, Companion);
		else
			StepCody(State, Companion);
	}

	// ------------------------------------------------------------------ start and end

	// Cody on the ledge under the first hook or on a hook, or a human May who pulls one or walks the catwalk past them.
	bool Starts(UItoRailHooksState State, AHazePlayerCharacter Companion, float DeltaTime)
	{
		bool bNeeded = (OnCatwalk(Player) || PullsHook(State, Player)) && !ItoRailHooks::OnPlatform(Companion.ActorLocation);
		if (Player.IsCody())
			bNeeded = State.Stage != EItoHookStage::Away && State.Stage != EItoHookStage::Landed;
		SeenFor = bNeeded ? SeenFor + DeltaTime : 0.f;
		if (State.bComplete || !bNeeded || (SeenFor < StartDwell && !ItoSwingAssist::IsSwinging(Player)) || !ItoSolo::ShouldAdapt(State.First, "RailHooks"))
			return false;
		State.bEngaged = true;
		Falls = 0;
		ItoLog::Info("RailHooks", ItoLog::PlayerName(Companion) + " plays the other half of the hooks for " + ItoLog::PlayerName(Player));
		return true;
	}

	bool PullsHook(UItoRailHooksState State, AHazePlayerCharacter Character) const
	{
		AActor Held = ItoSnowGlobe::MagnetOf(Character);
		return Held != nullptr && (Held == State.First || Held == State.Second);
	}

	bool OnCatwalk(AHazePlayerCharacter Character) const
	{
		return IsStanding(Character) && ItoRailHooks::AwayFromRoute(Character.ActorLocation) < 500.f && ItoRailHooks::AlongRoute(Character.ActorLocation) > ItoRailHooks::CatwalkFrom + 1.f;
	}

	bool Leaves(UItoRailHooksState State, AHazePlayerCharacter Companion)
	{
		const bool bMine = IsStanding(Companion) && ItoRailHooks::OnPlatform(Companion.ActorLocation);
		const bool bTheirs = IsStanding(Player) && ItoRailHooks::OnPlatform(Player.ActorLocation);
		if (bMine && bTheirs)
		{
			State.bComplete = true;
			End(State, Companion, "both characters crossed");
			return true;
		}
		if (!IsStanding(Player) || ItoRailHooks::AwayFromRoute(Player.ActorLocation) < ItoRailHooks::WaitsAt)
			return false;
		End(State, Companion, "the human left the hooks");
		return true;
	}

	void End(UItoRailHooksState State, AHazePlayerCharacter Companion, FString Why)
	{
		EndGrapple();
		if (!State.bEngaged)
			return;
		LetGo(State, Companion);
		State.bEngaged = false;
		State.Step = "";
		State.Outcome = Why;
		SeenFor = 0.f;
		ItoLog::Info("RailHooks", "ends: " + Why);
		ItoCompanionMove::Release(MoveOwner, Why);
		ItoAssist::EndSeparation(State.First, Why);
	}

	void SetStep(UItoRailHooksState State, AHazePlayerCharacter Companion, FString Step, FString Detail)
	{
		ItoAssist::NoteActivity(Step);
		if (State.Step == Step)
			return;
		State.Step = Step;
		ItoLog::Info("RailHooks", ItoLog::PlayerName(Companion) + ": " + Step + " (" + Detail + ")");
	}

	// ------------------------------------------------------------------ companion May on the catwalk

	void StepMay(UItoRailHooksState State, AHazePlayerCharacter May)
	{
		if (State.Stage == EItoHookStage::Landed)
		{
			LetGo(State, May);
			WalkOff(State, May);
			return;
		}
		const int Hook = ItoRailHooks::HookToMove(State.Stage, ItoRailHooks::IsAtEnd(State.FirstRail, true));
		if (Hook == 0)
		{
			LetGo(State, May);
			ItoCompanionMove::Release(MoveOwner, "waits for Cody");
			SetStep(State, May, "Waiting for Partner", "Cody is at no hook");
			return;
		}
		const bool bAcross = ItoRailHooks::MovesAcross(State.Stage, Hook);
		USnowGlobeMagnetSplineComponent Rail = ItoRailHooks::RailFor(State, Hook);
		UMagnetGenericComponent Magnet = MagnetOn(Rail, May);
		AActor Mechanism = Hook == 2 ? State.Second : State.First;
		AActor Held = ItoSnowGlobe::MagnetOf(May);
		if (Magnet == nullptr)
			return;
		if (Held != nullptr && Held != Mechanism)
		{
			LetGo(State, May);
			return;
		}
		State.Goal = Magnet.WorldLocation;
		if (ItoRailHooks::IsAtEnd(Rail, bAcross))
		{
			LetGo(State, May);
			ItoCompanionMove::Release(MoveOwner, "the hook is in place");
			SetStep(State, May, "Waiting for Partner", "hook " + Hook + " is in place");
			return;
		}
		Pull(State, May, Rail, Magnet, Held == Mechanism, ItoRailHooks::EndIsHigh(Rail, bAcross), Hook);
	}

	void Pull(UItoRailHooksState State, AHazePlayerCharacter May, USnowGlobeMagnetSplineComponent Rail, UMagnetGenericComponent Magnet, bool bHolds, bool bHigh, int Hook)
	{
		const FVector Way = Rail.ForwardVector * (bHigh ? 1.f : -1.f);
		const bool bAttracts = Magnet.HasOppositePolarity(UMagneticPlayerComponent::Get(May));
		const float Here = ItoRailHooks::AlongRoute(May.ActorLocation);
		const FVector RailEnd = ItoRailHooks::EndOf(Rail, bHigh);
		float There = ItoRailHooks::StandFor(Magnet.WorldLocation, RailEnd, Way, bAttracts, Here);
		const bool bArrived = There >= 0.f && ItoRailHooks::LengthBetween(Here, There) < SpotArrive;
		const float Needed = bHolds ? ItoRailHooks::WeakPull * 0.5f : (bArrived ? ItoRailHooks::WeakPull : ItoRailHooks::GoodPull);
		const bool bPulls = IsStanding(May) && Here > ItoRailHooks::CatwalkFrom - 0.5f && ItoMagnetCoop::Reaches(Magnet, May)
			&& ItoRailHooks::PullAlong(May.ActorLocation, Magnet.WorldLocation, Way, bAttracts) > Needed;
		if (bPulls)
		{
			ItoCompanionMove::Release(MoveOwner, "at the hook's magnet");
			SetStep(State, May, "Holding Magnet", "pulls hook " + Hook + " along its rail");
			WalkPurpose = "";
			ItoMagnetCoop::Want(May, Magnet);
			return;
		}
		if (bHolds)
		{
			LetGo(State, May);
			return;
		}
		if (There < 0.f)
			There = FMath::Max(ItoRailHooks::AlongRoute(Magnet.WorldLocation + Way * (bAttracts ? 900.f : -900.f)), ItoRailHooks::CatwalkFrom + 0.f);
		WalkRoute(State, May, Here, There, "to hook " + Hook);
	}

	UMagnetGenericComponent MagnetOn(USnowGlobeMagnetSplineComponent Rail, AHazePlayerCharacter May) const
	{
		for (UMagnetGenericComponent Magnet : Rail.InfluenceMagnets)
		{
			if (ItoMagnetCoop::Accepts(Magnet, May))
				return Magnet;
		}
		return nullptr;
	}

	void LetGo(UItoRailHooksState State, AHazePlayerCharacter May)
	{
		AActor Held = ItoSnowGlobe::MagnetOf(May);
		if (Held == nullptr || !ItoSolo::IsCompanion(May) || (Held != State.First && Held != State.Second) || Time::GetGameTimeSeconds() - LetGoAt < LetGoEvery)
			return;
		LetGoAt = Time::GetGameTimeSeconds();
		ItoAssist::RequestLetGo(May);
	}

	void WalkRoute(UItoRailHooksState State, AHazePlayerCharacter Character, float Here, float There, FString Purpose)
	{
		const FVector Final = ItoRailHooks::OnRoute(There);
		const float Aside = ItoRailHooks::AwayFromRoute(Character.ActorLocation);
		const FVector Next = ItoRailHooks::OnRoute(Aside < 350.f ? ItoRailHooks::NextAlong(Here, There) : Here);
		State.Goal = Final;
		SetStep(State, Character, Character.IsMay() ? "Approaching Magnet" : "Approaching Hook", Purpose);
		WalkTo(Character, Next, Final, Purpose, SpotArrive * 0.3f, ItoRailHooks::LengthBetween(Here, There) + Aside);
	}

	// Cody is across: to the open end of the catwalk and down onto the platform under it.
	void WalkOff(UItoRailHooksState State, AHazePlayerCharacter May)
	{
		const float Here = ItoRailHooks::AlongRoute(May.ActorLocation);
		const float Last = ItoRailHooks::RoutePoints - 1.f;
		if (IsStanding(May) && ItoRailHooks::OnPlatform(May.ActorLocation))
		{
			ItoCompanionMove::Release(MoveOwner, "across");
			SetStep(State, May, "Waiting for Partner", "across");
			return;
		}
		if (IsStanding(May) && Here < Last - EndSlack)
		{
			WalkRoute(State, May, Here, Last, "to the end of the catwalk");
			return;
		}
		State.Goal = ItoRailHooks::Platform();
		SetStep(State, May, "Dropping to Partner", "off the end of the catwalk");
		if (ItoRailHooks::IsBelow(May.ActorLocation))
			Place(May, State.Goal, Player.ActorLocation, "it missed the platform");
		else if (IsStanding(May))
			WalkTo(May, State.Goal, State.Goal, "off the end of the catwalk", SpotArrive, FlatDistance(May.ActorLocation, State.Goal));
		else
			ItoCompanionMove::MoveToward(MoveOwner, "onto the platform", State.Goal, false, SpotArrive);
	}

	// ------------------------------------------------------------------ companion Cody on the hooks

	void StepCody(UItoRailHooksState State, AHazePlayerCharacter Cody)
	{
		const float Now = Time::GetGameTimeSeconds();
		if (ItoRailHooks::IsBelow(Cody.ActorLocation))
		{
			RecoverCody(State, Cody, Now);
			return;
		}
		if (State.Stage == EItoHookStage::Landed)
		{
			EndGrapple();
			ItoCompanionMove::Release(MoveOwner, "across");
			SetStep(State, Cody, "Waiting for Partner", "across");
			return;
		}
		if (ItoSwingAssist::IsSwinging(Cody))
		{
			StepHook(State, Cody, Now);
			return;
		}
		HungAt = -100.f;
		if (IsStanding(Cody))
			StepLedge(State, Cody, Now);
		else
			StepAir(State, Cody);
	}

	// Waits on the ledge until the hook comes within a jump and a rope of it.
	void StepLedge(UItoRailHooksState State, AHazePlayerCharacter Cody, float Now)
	{
		const FVector Brink = ItoRailHooks::Brink();
		const float Left = FlatDistance(Cody.ActorLocation, Brink);
		State.Goal = Brink;
		if (!ItoRailHooks::OnLedge(Cody.ActorLocation))
		{
			WalkRoute(State, Cody, ItoRailHooks::AlongRoute(Cody.ActorLocation), 0.f, "down to the ledge");
			return;
		}
		if (Left > SpotArrive)
		{
			SetStep(State, Cody, "Approaching Hook", "to the edge of the ledge");
			WalkTo(Cody, Brink, Brink, "to the edge of the ledge", SpotArrive * 0.5f, Left);
			return;
		}
		if (FlatDistance(Cody.ActorLocation, State.FirstPoint.WorldLocation) > HookReach)
		{
			ItoCompanionMove::Release(MoveOwner, "the hook is too far");
			SetStep(State, Cody, "Waiting for Hook", "May pulls the first hook to the ledge");
			return;
		}
		State.Goal = State.FirstPoint.WorldLocation;
		SetStep(State, Cody, "Grappling Hook", "jumps to the first hook");
		ItoCompanionMove::MoveToward(MoveOwner, "to the first hook", State.Goal, true, 50.f);
		if (Now - JumpedAt < JumpEvery)
			return;
		JumpedAt = Now;
		ItoCompanionMove::Jump(MoveOwner, true, "to the first hook");
	}

	void StepAir(UItoRailHooksState State, AHazePlayerCharacter Cody)
	{
		const bool bToPlatform = State.Stage == EItoHookStage::SecondHook;
		const bool bToSecond = State.Stage == EItoHookStage::FirstHook;
		USwingPointComponent Point = bToSecond ? State.SecondPoint : State.FirstPoint;
		State.Goal = bToPlatform ? ItoRailHooks::Platform() : Point.WorldLocation;
		ItoCompanionMove::MoveToward(MoveOwner, bToPlatform ? "onto the platform" : "to the next hook", State.Goal, false, 50.f);
		if (!bToPlatform)
			Grapple(Cody, Point);
	}

	// Hangs while May pulls, then jumps on once the next hook or the platform is in reach.
	void StepHook(UItoRailHooksState State, AHazePlayerCharacter Cody, float Now)
	{
		if (HungAt < 0.f)
		{
			HungAt = Now;
			EndGrapple();
			State.LastMove = "Cody hangs " + ItoRailHooks::StageName(State.Stage);
		}
		const bool bFirst = State.Stage == EItoHookStage::FirstHook;
		const FVector Goal = bFirst ? State.SecondPoint.WorldLocation : ItoRailHooks::Platform();
		USnowGlobeMagnetSplineComponent Rail = bFirst ? State.FirstRail : State.SecondRail;
		const float Away = FlatDistance(bFirst ? State.FirstPoint.WorldLocation : State.SecondPoint.WorldLocation, Goal);
		State.Goal = Goal;
		ItoCompanionMove::MoveToward(MoveOwner, "swinging on the hook", Goal, false, 50.f);
		const bool bReady = Away < (bFirst ? SecondReach : PlatformReach) && FMath::Abs(Rail.Distance.Velocity) < StillSpeed && (!bFirst || FMath::Abs(State.SecondRail.Distance.Velocity) < StillSpeed);
		SetStep(State, Cody, bReady ? "Leaving Hook" : "Riding Hook", bFirst ? "to the second hook" : "to the platform");
		if (!bReady || !SwingOff(Cody, Goal, HungAt))
			return;
		State.LastMove = "Cody jumps off " + int(Away) + " uu before the next stop";
	}

	// Back under the hook it fell from, or onto the ledge: what was crossed stays crossed.
	void RecoverCody(UItoRailHooksState State, AHazePlayerCharacter Cody, float Now)
	{
		if (Falls >= MaxFalls)
		{
			if (Place(Cody, ItoRailHooks::Platform(), Player.ActorLocation, "the jumps between the hooks kept failing"))
				Falls = 0;
			return;
		}
		if (State.Stage == EItoHookStage::Start || State.Stage == EItoHookStage::Away)
		{
			if (Place(Cody, ItoRailHooks::Brink(), State.FirstPoint.WorldLocation, "it missed the first hook"))
				Falls += 1;
			return;
		}
		const bool bFromSecond = State.Stage == EItoHookStage::SecondHook;
		USwingPointComponent Point = bFromSecond ? State.SecondPoint : State.FirstPoint;
		FVector Spot;
		FString Refusal;
		if (Now - PlacedAt < PlaceRetry || !ItoSwingAssist::SpotUnder(Cody, Point, Player.ActorRightVector, Spot) || !ItoAuthority::AllowsCompanionAt(MoveOwner, Spot, Refusal))
			return;
		PlacedAt = Now;
		Falls += 1;
		Cody.TeleportActor(Spot, Cody.ActorRotation);
		UHazeMovementComponent::Get(Cody).StopMovement();
		Cody.CleanupCurrentMovementTrail();
		ItoLog::MarkTeleport(Cody);
		ItoAuthority::NoteRecovery("Cody placed back under the hook it fell from");
		ItoLog::Info("RailHooks", "Cody placed back under the hook it fell from, fall " + Falls);
		State.Stage = bFromSecond ? EItoHookStage::FirstHook : EItoHookStage::Start;
	}
}
