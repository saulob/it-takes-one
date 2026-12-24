import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoStation;
import ItTakesOne.ItoRecall;
import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoMovingWalls;
import ItTakesOne.ItoStageCapability;
import Vino.Movement.Components.MovementComponent;
import Vino.Movement.Components.LedgeGrab.LedgeGrabComponent;
import Vino.Movement.Capabilities.WallSlide.CharacterWallSlideComponent;
import Vino.Movement.Capabilities.WallSlide.CharacterWallSlideSettings;
import Cake.LevelSpecific.Clockwork.TimeControlMechanic.TimeControlComponent;
import Cake.LevelSpecific.Clockwork.TimeControlMechanic.TimeControlActorComponent;
import Cake.LevelSpecific.Clockwork.Actors.Clocktower.PushableClockBox;

settings ItoMovingWallSlideSettings for UWallSlideDynamicSettings
{
	ItoMovingWallSlideSettings.WallSlideSpeed = 10.f;
}

// Runs on the human Cody: May answers his walls with her own wall jumps, walks round the pit and pushes the box lift down.
class UItoMovingWallsCapability : UItoStageCapability
{
	const float FootArrive = 60.f;
	const float SpotArrive = 120.f;
	const float SpotBehind = 150.f;
	const float Beat = 0.35f;
	const float Patience = 1.f;
	const float WallRetry = 0.5f;
	const float HangRetry = 0.8f;
	const float LandFor = 0.15f;
	const float PushRetry = 2.f;
	const float ShaftReach = 4500.f;

	bool bSlow = false;
	int Side = 0;
	float ContactAt = -1.f;
	float ReadyAt = -1.f;
	float WallJumpAt = -100.f;
	float StoodFor = 0.f;
	float TriedAt = -100.f;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
		MoveOwner = "MovingWalls";
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkActivation ShouldActivate() const
	{
		if (!Player.IsCody() || !ItoSolo::IsHuman(Player))
			return EHazeNetworkActivation::DontActivate;
		return EHazeNetworkActivation::ActivateLocal;
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		Side = 0;
		ContactAt = -1.f;
		ReadyAt = -1.f;
		WallJumpAt = -100.f;
		JumpedAt = -100.f;
		StoodFor = 0.f;
		TriedAt = -100.f;
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		UItoMovingWallsState State = UItoMovingWallsState::Get();
		if (State != nullptr)
			End(State, "the human switched characters");
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UItoMovingWallsState State = UItoMovingWallsState::Get();
		AHazePlayerCharacter May = Player.OtherPlayer;
		UTimeControlComponent Watch = UTimeControlComponent::Get(Player);
		if (State == nullptr || May == nullptr || Watch == nullptr)
			return;
		if (Game::IsInLoadingScreen() || !ItoSolo::IsSessionActive() || !System::IsValid(State.Walls))
		{
			End(State, "the walls are not loaded or the session ended");
			return;
		}
		if (!ItoConfig::IsOn(ItoConfig::AutoCompanion) || ItoRecall::IsPending())
		{
			End(State, "the player took the companion back");
			return;
		}
		if (ItoAssist::IsBusy() || !ItoCoopTask::Ready(May) || !ItoCoopTask::Ready(Player))
		{
			Pause(State, May);
			return;
		}
		if (System::IsValid(Watch.ItoWalls) && Watch.ItoWalls.Owner == State.Walls)
		{
			Climb(State, May, Watch, DeltaTime);
			return;
		}
		if (State.bClimbing)
		{
			State.bClimbing = false;
			SetSlowSlide(May, false);
			ItoCompanionMove::Release(MoveOwner, "the climb is over");
		}
		APushableClockBox Box = System::IsValid(State.Lift) ? Cast<APushableClockBox>(State.Lift) : nullptr;
		if (Box == nullptr || !ItoMovingWalls::NeedsLift(May.ActorLocation, Player.ActorLocation, State.Walls.ActorLocation, ShaftReach))
		{
			End(State, "both are on the same floor");
			return;
		}
		BringLift(State, May, Box);
	}

	void Pause(UItoMovingWallsState State, AHazePlayerCharacter May)
	{
		SetSlowSlide(May, false);
		ItoCompanionMove::Release(MoveOwner, "paused");
		State.Jumps = 0;
		ContactAt = -1.f;
		ReadyAt = -1.f;
	}

	void End(UItoMovingWallsState State, FString Why)
	{
		SetSlowSlide(Player.OtherPlayer, false);
		State.bClimbing = false;
		State.bPushing = false;
		if (State.Step.IsEmpty())
			return;
		State.Step = "";
		State.Outcome = Why;
		ItoLog::Info("MovingWalls", "companion part ends: " + Why);
		ItoCompanionMove::Release(MoveOwner, Why);
		if (State.Lift != nullptr)
			ItoAssist::EndSeparation(State.Lift, Why);
	}

	void SetStep(UItoMovingWallsState State, FString Step, FString Detail)
	{
		ItoAssist::NoteActivity(Step);
		if (State.Step == Step)
			return;
		State.Step = Step;
		ItoLog::Info("MovingWalls", "May: " + Step + " (" + Detail + ")");
	}

	// ------------------------------------------------------------------ the climb

	void Climb(UItoMovingWallsState State, AHazePlayerCharacter May, UTimeControlComponent Watch, float DeltaTime)
	{
		const float Now = Time::GetGameTimeSeconds();
		const bool bStanding = IsStanding(May);
		StoodFor = bStanding ? StoodFor + DeltaTime : 0.f;
		if (!State.bClimbing)
		{
			State.bClimbing = true;
			State.Jumps = 0;
			State.Misses = 0;
		}
		const float Point = Watch.ItoWalls.GetPointInTime();
		const bool bHeld = Watch.GetLockedOnComponent() == Watch.ItoWalls;
		if (!bStanding)
			StepShaft(State, May, Point, bHeld, Now);
		else if (ItoMovingWalls::IsUp(May.ActorLocation, State.Walls.ActorLocation))
			StepOffWall(State, May);
		else
			StepFoot(State, May, Point, bHeld, Now);
	}

	void StepFoot(UItoMovingWallsState State, AHazePlayerCharacter May, float Point, bool bHeld, float Now)
	{
		SetSlowSlide(May, false);
		ContactAt = -1.f;
		ReadyAt = -1.f;
		if (State.Jumps > 0 && StoodFor > LandFor)
		{
			State.Misses += 1;
			State.Jumps = 0;
			ItoLog::Info("MovingWalls", "May fell back to the foot, miss " + State.Misses + "; she starts again");
		}
		const int In = ItoMovingWalls::BroughtIn(Point);
		if (In != 0)
			Side = In;
		else if (Side == 0)
			Side = -1;
		USceneComponent Wall = USceneComponent::Get(State.Walls, Side > 0 ? n"RightWall" : n"LeftWall");
		if (Wall == nullptr)
			return;
		const FVector Axis = State.Walls.ActorForwardVector;
		const FVector Foot = ItoMovingWalls::Foot(Wall.WorldLocation, Axis, Side, May.ActorLocation.Z);
		State.Goal = Foot;
		const float Left = FlatDistance(May.ActorLocation, Foot);
		if (Left > FootArrive && Now - JumpedAt > JumpEvery)
		{
			SetStep(State, "Approaching Wall", "between the moving walls");
			WalkTo(May, Foot, Foot, "between the moving walls", FootArrive * 0.5f, Left);
			return;
		}
		if (!ItoMovingWalls::CanLeave(Side, Point, bHeld))
		{
			SetStep(State, "Waiting for Cody", "to hold one wall in");
			ItoCompanionMove::Release(MoveOwner, "waiting for the walls");
			return;
		}
		State.Goal = Foot + Axis * (Side * 600.f);
		SetStep(State, "Wall Jumping", "onto the first wall");
		ItoCompanionMove::MoveToward(MoveOwner, "into the first wall", State.Goal, false, 20.f);
		if (Now - JumpedAt < JumpEvery)
			return;
		JumpedAt = Now;
		ItoCompanionMove::Jump(MoveOwner, false, "onto the first wall");
	}

	void StepShaft(UItoMovingWallsState State, AHazePlayerCharacter May, float Point, bool bHeld, float Now)
	{
		SetSlowSlide(May, true);
		ULedgeGrabComponent Ledge = ULedgeGrabComponent::Get(May);
		if (Ledge != nullptr && Ledge.IsCurrentState(ELedgeGrabStates::Hang))
		{
			StepHang(State, May, Now);
			return;
		}
		UCharacterWallSlideComponent Slide = UCharacterWallSlideComponent::Get(May);
		if (Slide == nullptr || !Slide.IsSliding())
		{
			ContactAt = -1.f;
			ReadyAt = -1.f;
			if (!State.Step.IsEmpty())
				ItoCompanionMove::MoveToward(MoveOwner, "across the shaft", State.Goal, false, 20.f);
			return;
		}
		const FVector Out = Slide.NormalPointingAwayFromWall;
		Side = Out.DotProduct(State.Walls.ActorForwardVector) < 0.f ? 1 : -1;
		if (ContactAt < 0.f)
			ContactAt = Now;
		const bool bReady = ItoMovingWalls::CanLeave(Side, Point, bHeld);
		if (!bReady)
			ReadyAt = -1.f;
		else if (ReadyAt < 0.f)
			ReadyAt = Now;
		State.Goal = May.ActorLocation + Out * (bReady ? 1200.f : -300.f);
		if (bReady)
			SetStep(State, "Wall Jumping", "from " + ItoLog::Location(May.ActorLocation));
		else if (Now - ContactAt > Patience)
			SetStep(State, "Waiting for Cody", "to bring her wall in");
		ItoCompanionMove::MoveToward(MoveOwner, "across the shaft", State.Goal, false, 20.f);
		if (!bReady || Now - ReadyAt < Beat || Now - WallJumpAt < WallRetry)
			return;
		WallJumpAt = Now;
		State.Jumps += 1;
		ItoCompanionMove::WallJump(MoveOwner, "to the facing wall");
	}

	// The stick points into the wall, so the jump climbs over the lip instead of letting go.
	void StepHang(UItoMovingWallsState State, AHazePlayerCharacter May, float Now)
	{
		State.Goal = May.ActorLocation + May.ActorForwardVector * 300.f;
		SetStep(State, "Climbing Ledge", "over the lip");
		ItoCompanionMove::MoveToward(MoveOwner, "over the lip", State.Goal, false, 20.f);
		if (Now - WallJumpAt < HangRetry)
			return;
		WallJumpAt = Now;
		ItoCompanionMove::Press(MoveOwner, ActionNames::MovementJump, 0.1f);
	}

	// A wall's own top is one step under the upper floor.
	void StepOffWall(UItoMovingWallsState State, AHazePlayerCharacter May)
	{
		SetSlowSlide(May, false);
		const FVector Centre = State.Walls.ActorLocation;
		const FVector Axis = State.Walls.ActorForwardVector;
		const FVector Offset = May.ActorLocation - Centre;
		const float Along = Offset.DotProduct(Axis);
		State.Goal = Centre + Axis * (Along < 0.f ? -ItoMovingWalls::LedgeOut : ItoMovingWalls::LedgeOut);
		State.Goal.Z = May.ActorLocation.Z;
		SetStep(State, "Climbing Ledge", "off the top of the wall");
		WalkTo(May, State.Goal, State.Goal, "off the top of the wall", 40.f, FlatDistance(May.ActorLocation, State.Goal));
	}

	void SetSlowSlide(AHazePlayerCharacter May, bool bWanted)
	{
		if (bWanted == bSlow || May == nullptr)
			return;
		bSlow = bWanted;
		if (bWanted)
			May.ApplySettings(ItoMovingWallSlideSettings, this);
		else
			May.ClearSettingsByInstigator(this);
	}

	// ------------------------------------------------------------------ the box lift

	void BringLift(UItoMovingWallsState State, AHazePlayerCharacter May, APushableClockBox Box)
	{
		if (State.Step.IsEmpty() && !ItoSolo::ShouldAdapt(Box, "ClockworkPushBox"))
			return;
		ItoAssist::NoteSeparation(Box, "box lift (" + Box.Name.ToString() + ")");
		ItoAssist::HoldPosition(May, Box, "pushes the box down to Cody", false, ItoStation::SeparatedKind);
		if (Box.bReachedEnd)
		{
			State.bPushing = false;
			SetStep(State, "Waiting for Cody", "the box is down; he rides it up by turning time back");
			ItoCompanionMove::Release(MoveOwner, "the box is down");
			return;
		}
		if (Box.PlayerPushing)
		{
			State.bPushing = true;
			SetStep(State, "Pushing Box", "down to Cody");
			ItoCompanionMove::Release(MoveOwner, "pushing the box");
			return;
		}
		State.bPushing = false;
		if (!IsStanding(May))
			return;
		const FVector Spot = Box.InteractionPoint.WorldLocation - Box.ActorForwardVector * SpotBehind;
		const FVector Centre = State.Walls.ActorLocation;
		const FVector Axis = State.Walls.ActorForwardVector;
		const int Leg = ItoMovingWalls::LegOf(May.ActorLocation, Centre, Axis, Spot);
		const FVector Next = ItoMovingWalls::Way(May.ActorLocation, Centre, Axis, Spot);
		const float Left = FlatDistance(May.ActorLocation, Next);
		State.Goal = Next;
		if (Leg < 2 || Left > SpotArrive)
		{
			SetStep(State, "Walking to Box", "round the pit");
			WalkTo(May, Next, Next, ItoMovingWalls::LegName(Leg), SpotArrive * 0.5f, Left);
			return;
		}
		const float Now = Time::GetGameTimeSeconds();
		if (Now - TriedAt < PushRetry)
			return;
		TriedAt = Now;
		ItoCompanionMove::Release(MoveOwner, "at the box");
		Box.InteractionPoint.StartActivating(May);
	}
}
