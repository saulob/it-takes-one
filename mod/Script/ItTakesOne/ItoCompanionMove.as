import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoSwimFollow;
import Vino.Movement.Components.MovementComponent;
import Vino.Movement.MovementSettings;
import Vino.Movement.MovementSystemTags;
import Vino.Movement.Jump.AirJumpsComponent;
import Vino.Movement.Jump.CharacterJumpBufferComponent;
import Vino.Movement.Capabilities.WallSlide.CharacterWallSlideComponent;
import Vino.Movement.Capabilities.Sprint.CharacterSprintSettings;

class UItoMoveState : UObjectTickable
{
	FString Owner = "";
	FString Purpose = "";
	FVector Destination;
	float Arrive = 80.f;
	bool bSprint = false;
	float SpeedFactor = 1.f;
	float Remaining = -1.f;
	float WalkBase = 0.f;
	float SprintBase = 0.f;
	float Refreshed = -100.f;
	int JumpRequest = 0;
	bool bDoubleJump = false;
	bool bAirJump = false;
	FString JumpReason = "";
	bool bPound = false;
	int Jumps = 0;
	int Pounds = 0;
	bool bGlide = false;
	bool bWallJump = false;
	FString WallJumpReason = "";
	int WallJumps = 0;
	FName PressAction = NAME_None;
	float PressTime = 0.f;
	FName HoldAction = NAME_None;
	float HoldAt = -100.f;
	float VortexRise = 0.f;
	float VortexTurn = 0.f;
	float VortexAt = -100.f;
};

namespace UItoMoveState
{
	UItoMoveState Get()
	{
		return Cast<UItoMoveState>(Game::GetSingleton(UItoMoveState::StaticClass()));
	}
};

namespace ItoCompanionMove
{
	const float Freshness = 0.3f;

	float Now()
	{
		return Time::GetRealTimeSeconds();
	}

	// Called every tick while the owner wants the companion moving; an intent not refreshed lapses on its own. Remaining is the way
	// left to the final goal when Destination is only a waypoint: the stick eases off and the sprint ends by it, not by each waypoint.
	void MoveToward(FString Owner, FString Purpose, FVector Destination, bool bSprint, float Arrive = 80.f, float SpeedFactor = 1.f, float Remaining = -1.f)
	{
		UItoMoveState State = UItoMoveState::Get();
		if (State == nullptr)
			return;
		if (State.Owner != Owner || State.Purpose != Purpose)
			ItoLog::Repeated("move:" + State.Owner + ">" + Owner + ":" + Purpose, "Move", "companion " + (State.Owner.IsEmpty() ? "starts" : "switches from " + State.Owner + " (" + State.Purpose + ")")
				+ " to " + Owner + ": " + Purpose + ", toward " + ItoLog::Location(Destination) + (bSprint ? ", sprinting" : ""));
		State.Owner = Owner;
		State.Purpose = Purpose;
		State.Destination = Destination;
		State.Arrive = Arrive;
		State.bSprint = bSprint;
		State.SpeedFactor = SpeedFactor;
		State.Remaining = Remaining;
		State.bGlide = false;
		State.Refreshed = Now();
	}

	// A long flight (a launch) toward Destination: the stick also brakes, so the character comes down on the spot instead of past it.
	void Glide(FString Owner, FString Purpose, FVector Destination)
	{
		MoveToward(Owner, Purpose, Destination, false);
		UItoMoveState State = UItoMoveState::Get();
		if (State != nullptr)
			State.bGlide = true;
	}

	// The original jump off the wall the companion slides on. The stick has to point away from it: move toward the next wall first.
	void WallJump(FString Owner, FString Reason)
	{
		UItoMoveState State = UItoMoveState::Get();
		if (State == nullptr || State.Owner != Owner)
			return;
		State.bWallJump = true;
		State.WallJumpReason = Reason;
	}

	// One press of a button for Seconds, for actions that only answer to a real press.
	void Press(FString Owner, FName Action, float Seconds)
	{
		UItoMoveState State = UItoMoveState::Get();
		if (State == nullptr || State.Owner != Owner)
			return;
		State.PressAction = Action;
		State.PressTime = Seconds;
	}

	// A button kept down for as long as the owner asks every tick; it comes up by itself once the owner stops asking.
	void Hold(FString Owner, FName Action)
	{
		UItoMoveState State = UItoMoveState::Get();
		if (State == nullptr || State.Owner != Owner)
			return;
		State.HoldAction = Action;
		State.HoldAt = Now();
	}

	// Inside a vortex pillar the original movement reads the raw stick: up and down, and a turn on the spot. Both are -1 to 1.
	void Ride(FString Owner, float Rise, float Turn)
	{
		UItoMoveState State = UItoMoveState::Get();
		if (State == nullptr || State.Owner != Owner)
			return;
		State.VortexRise = Rise;
		State.VortexTurn = Turn;
		State.VortexAt = Now();
	}

	const float VortexDeadzone = 0.5f;

	float RiseStick(float Rise)
	{
		if (FMath::Abs(Rise) < 0.02f)
			return 0.f;
		return (Rise > 0.f ? 1.f : -1.f) * (VortexDeadzone + (1.f - VortexDeadzone) * FMath::Min(FMath::Abs(Rise), 1.f));
	}

	void Jump(FString Owner, bool bDouble, FString Reason)
	{
		UItoMoveState State = UItoMoveState::Get();
		if (State == nullptr || State.Owner != Owner || State.JumpRequest > 0)
			return;
		State.JumpRequest = 1;
		State.bDoubleJump = bDouble;
		State.bPound = false;
		State.JumpReason = Reason;
	}

	// The air jump the original gives back when a swing ends.
	void AirJump(FString Owner)
	{
		UItoMoveState State = UItoMoveState::Get();
		if (State != nullptr && State.Owner == Owner)
			State.bAirJump = true;
	}

	// A jump that ends in the original ground pound once airborne.
	void Pound(FString Owner, FString Reason)
	{
		UItoMoveState State = UItoMoveState::Get();
		if (State == nullptr || State.Owner != Owner || State.JumpRequest > 0)
			return;
		State.JumpRequest = 1;
		State.bDoubleJump = false;
		State.bPound = true;
		State.JumpReason = Reason;
	}

	// Only the owner of the intent ends it, so a task's approach is never cut short by the follow logic.
	void Release(FString Owner, FString Why)
	{
		UItoMoveState State = UItoMoveState::Get();
		if (State == nullptr || State.Owner != Owner)
			return;
		ItoLog::Repeated("stop:" + Owner + ":" + State.Purpose, "Move", "companion stops (" + Owner + ", " + State.Purpose + "): " + Why);
		State.Owner = "";
		State.Purpose = "";
		State.JumpRequest = 0;
		State.bAirJump = false;
		State.bGlide = false;
		State.bWallJump = false;
		State.PressAction = NAME_None;
		State.HoldAction = NAME_None;
		State.Refreshed = -100.f;
	}

	bool IsMoving(FString Owner = "")
	{
		UItoMoveState State = UItoMoveState::Get();
		if (State == nullptr || State.Owner.IsEmpty() || Now() - State.Refreshed > Freshness)
			return false;
		return Owner.IsEmpty() || State.Owner == Owner;
	}

	const float NormalFactor = 1.25f;
	const float CatchUpFactor = 1.6f;
	const float FactorLimit = 2.5f;

	// 1 beside the human, 25 % more once it is left behind, then progressively more with the gap; a human faster than that (sprint,
	// Movement Speed cheat) is outrun by a little, never by more than the gap justifies.
	float FollowFactor(float Distance, float Near, float Far, float HumanSpeed, float OwnSpeed)
	{
		if (Distance <= Near)
			return 1.f;
		const float Leave = FMath::Clamp((Distance - Near) / FMath::Max(Near, 1.f), 0.f, 1.f);
		const float Gap = FMath::Clamp((Distance - Far) / FMath::Max(Far * 2.f, 1.f), 0.f, 1.f);
		const float Own = FMath::Lerp(1.f, NormalFactor, Leave) + (CatchUpFactor - NormalFactor) * Gap;
		const float Match = OwnSpeed > 1.f ? HumanSpeed / OwnSpeed * FMath::Lerp(1.f, 1.1f + 0.15f * Gap, Leave) : 1.f;
		return FMath::Clamp(FMath::Max(Own, Match), 1.f, FactorLimit);
	}

	// Beside a human sneaking past the moles the companion walks; only a long gap lets it hurry.
	bool KeepsQuietPace(bool bHumanSneaking, float Distance, float Far)
	{
		return bHumanSneaking && Distance < Far * 2.f;
	}

	const float GlideSpeed = 800.f;
	const float GlideGain = 1.5f;
	const float GlideSlack = 150.f;
	const float GlideFull = 400.f;

	// The velocity wanted over Offset, reached by pushing the stick along the difference: full while it is large, held once it fits.
	FVector GlideStick(FVector Offset, FVector Velocity)
	{
		const FVector Wanted = Offset.GetSafeNormal() * FMath::Min(Offset.Size() * GlideGain, GlideSpeed);
		const FVector Change = Wanted - Velocity;
		if (Change.Size() < GlideSlack)
			return Wanted * (1.f / GlideSpeed);
		return Change.GetSafeNormal() * FMath::Clamp(Change.Size() / GlideFull, 0.35f, 1.f);
	}

	FString Describe()
	{
		UItoMoveState State = UItoMoveState::Get();
		if (!IsMoving())
			return "standing";
		return State.Owner + " (" + State.Purpose + "), speed " + int(State.SpeedFactor * 100.f + 0.5f) + "%" + (State.bSprint ? ", sprint" : "");
	}
}

// Stick, sprint and jump input for the companion, after the game's own input capabilities wrote theirs; gameplay that
// blocks movement input blocks this too.
class UItoCompanionMoveCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default CapabilityTags.Add(CapabilityTags::Input);
	default CapabilityTags.Add(CapabilityTags::StickInput);
	default CapabilityTags.Add(CapabilityTags::MovementInput);
	default CapabilityTags.Add(AttributeVectorNames::MovementDirection);
	default TickGroup = ECapabilityTickGroups::Input;
	default TickGroupOrder = 110;

	const float SlowRadius = 250.f;
	const float JumpHold = 0.35f;
	const float DoubleJumpDelay = 0.3f;
	const float PoundDelay = 0.3f;
	const float PoundHold = 0.1f;

	AHazePlayerCharacter Player;
	UHazeMovementComponent MoveComp;
	UCharacterJumpBufferComponent JumpBuffer;
	UCharacterAirJumpsComponent AirJumps;
	UCharacterWallSlideComponent WallSlide;
	FName Pressed = NAME_None;
	float PressedUntil = -100.f;
	const float HoldFresh = 0.1f;
	FName Holding = NAME_None;
	bool bSprinting = false;
	bool bHoldingJump = false;
	float JumpStarted = -100.f;
	bool bDoublePending = false;
	bool bPoundPending = false;
	bool bHoldingPound = false;
	float PoundStarted = -100.f;
	const float FactorStep = 0.05f;
	float LayerFactor = 1.f;
	float WalkSeen = -1.f;
	float SprintSeen = -1.f;
	float WalkWritten = -1.f;
	float SprintWritten = -1.f;
	const float SwimPress = 0.1f;
	const float SwimPressEvery = 2.f;
	bool bSwimming = false;
	FName SwimPressed = NAME_None;
	float SwimPressedAt = -100.f;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
		MoveComp = UHazeMovementComponent::Get(Owner);
		JumpBuffer = UCharacterJumpBufferComponent::GetOrCreate(Owner);
		AirJumps = UCharacterAirJumpsComponent::GetOrCreate(Owner);
		WallSlide = UCharacterWallSlideComponent::GetOrCreate(Owner);
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkActivation ShouldActivate() const
	{
		if (!ItoSolo::IsCompanion(Player) || MoveComp == nullptr || !ItoCompanionMove::IsMoving())
			return EHazeNetworkActivation::DontActivate;
		if (Player.bIsControlledByCutscene || Player.GetAttachParentActor() != nullptr)
			return EHazeNetworkActivation::DontActivate;
		return EHazeNetworkActivation::ActivateLocal;
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkDeactivation ShouldDeactivate() const
	{
		if (!ItoSolo::IsCompanion(Player) || !ItoCompanionMove::IsMoving() || Player.bIsControlledByCutscene || Player.GetAttachParentActor() != nullptr)
			return EHazeNetworkDeactivation::DeactivateLocal;
		return EHazeNetworkDeactivation::DontDeactivate;
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		Player.SetCapabilityAttributeVector(AttributeVectorNames::MovementDirection, FVector::ZeroVector);
		SetSprint(false);
		ClearSpeedLayer();
		ReleaseJump();
		ReleasePound();
		bDoublePending = false;
		bPoundPending = false;
		StopSwimming();
		ReleasePress();
		ReleaseHold();
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UItoMoveState State = UItoMoveState::Get();
		if (State == nullptr)
			return;
		FVector ToTarget = State.Destination - Player.ActorLocation;
		ToTarget = Math::ConstrainVectorToPlane(ToTarget, Player.MovementWorldUp);
		const float Distance = ToTarget.Size();
		const float Left = FMath::Max(Distance, State.Remaining);
		FVector Direction = FVector::ZeroVector;
		if (Distance > State.Arrive)
			Direction = ToTarget.GetSafeNormal() * FMath::Clamp(Left / SlowRadius, 0.35f, 1.f);
		if (State.bGlide && !MoveComp.IsGrounded())
			Direction = ItoCompanionMove::GlideStick(ToTarget, Math::ConstrainVectorToPlane(MoveComp.Velocity, Player.MovementWorldUp));
		Player.SetCapabilityAttributeVector(AttributeVectorNames::MovementDirection, Direction);
		if (ItoSwim::InVortex(Player))
		{
			SetSprint(false);
			StepVortex(State);
			StepPress(State);
			return;
		}
		if (ItoSwim::InWater(Player))
		{
			SetSprint(false);
			StepSwim(State);
			return;
		}
		StopSwimming();
		SetSprint(State.bSprint && Left > SlowRadius);
		StepSpeedLayer(State);
		StepJump(State);
		StepWallJump(State);
		StepPress(State);
		StepHold(State);
	}

	// UCharacterWallSlideHorizontalJumpCapability takes a buffered jump while the character slides, whatever pressed it.
	void StepWallJump(UItoMoveState State)
	{
		if (!State.bWallJump)
			return;
		State.bWallJump = false;
		if (!WallSlide.IsSliding())
			return;
		JumpBuffer.RegisterJump();
		State.WallJumps += 1;
		ItoLog::Info("Move", "companion wall jumps: " + State.WallJumpReason);
	}

	void StepPress(UItoMoveState State)
	{
		const float Now = ItoCompanionMove::Now();
		if (Pressed != NAME_None && Now > PressedUntil)
			ReleasePress();
		if (State.PressAction == NAME_None || Pressed != NAME_None)
			return;
		Pressed = State.PressAction;
		PressedUntil = Now + State.PressTime;
		State.PressAction = NAME_None;
		Player.SetCapabilityActionState(Pressed, EHazeActionState::Active);
	}

	void StepHold(UItoMoveState State)
	{
		const bool bWanted = State.HoldAction != NAME_None && ItoCompanionMove::Now() - State.HoldAt < HoldFresh;
		if (Holding != NAME_None && (!bWanted || Holding != State.HoldAction))
			ReleaseHold();
		if (!bWanted || Holding != NAME_None)
			return;
		Holding = State.HoldAction;
		Player.SetCapabilityActionState(Holding, EHazeActionState::Active);
	}

	void ReleaseHold()
	{
		if (Holding != NAME_None)
			Player.SetCapabilityActionState(Holding, EHazeActionState::Inactive);
		Holding = NAME_None;
	}

	void ReleasePress()
	{
		if (Pressed != NAME_None)
			Player.SetCapabilityActionState(Pressed, EHazeActionState::Inactive);
		Pressed = NAME_None;
	}

	// Under water the original movement turns the raw stick by the character's control rotation, height included; diving and leaving
	// the surface take a press.
	void StepSwim(UItoMoveState State)
	{
		const FVector ToTarget = State.Destination - Player.ActorLocation;
		const float Above = ToTarget.DotProduct(Player.MovementWorldUp);
		const float Flat = Math::ConstrainVectorToPlane(ToTarget, Player.MovementWorldUp).Size();
		const bool bSurface = ItoSwim::AtSurface(Player);
		FVector Stick = FVector::ZeroVector;
		if (ItoSwim::Steers(Player) && ToTarget.Size() > State.Arrive)
			Stick = Player.ControlRotation.UnrotateVector(ToTarget.GetSafeNormal() * FMath::Clamp(ToTarget.Size() / SlowRadius, 0.35f, 1.f));
		bSwimming = true;
		ItoSwim::KeepUp(Player, Player.OtherPlayer);
		Player.SetCapabilityAttributeVector(AttributeVectorNames::MovementRaw, Stick);
		const float Now = ItoCompanionMove::Now();
		if (SwimPressed != NAME_None && Now - SwimPressedAt > SwimPress)
			ReleaseSwimPress();
		if (Now - SwimPressedAt < SwimPressEvery)
			return;
		if (ItoSwim::Dives(bSurface, Above))
			PressSwim(ActionNames::MovementCrouch, Now);
		else if (ItoSwim::ClimbsOut(bSurface, Above, Flat))
			PressSwim(ActionNames::MovementJump, Now);
	}

	void StepVortex(UItoMoveState State)
	{
		const bool bWanted = ItoCompanionMove::Now() - State.VortexAt < HoldFresh;
		ReleaseSwimPress();
		bSwimming = true;
		Player.SetCapabilityAttributeVector(AttributeVectorNames::MovementRaw,
			bWanted ? FVector(ItoCompanionMove::RiseStick(State.VortexRise), FMath::Clamp(State.VortexTurn, -1.f, 1.f), 0.f) : FVector::ZeroVector);
	}

	void PressSwim(FName Action, float Now)
	{
		SwimPressed = Action;
		SwimPressedAt = Now;
		Player.SetCapabilityActionState(Action, EHazeActionState::Active);
	}

	void ReleaseSwimPress()
	{
		if (SwimPressed != NAME_None)
			Player.SetCapabilityActionState(SwimPressed, EHazeActionState::Inactive);
		SwimPressed = NAME_None;
	}

	void StopSwimming()
	{
		ReleaseSwimPress();
		if (!bSwimming)
			return;
		bSwimming = false;
		Player.SetCapabilityAttributeVector(AttributeVectorNames::MovementRaw, FVector::ZeroVector);
	}

	void SetSprint(bool bWanted)
	{
		if (bWanted == bSprinting)
			return;
		bSprinting = bWanted;
		if (bWanted)
			ForceSprint(Player, this);
		else
			ClearForceSprint(Player, this);
	}

	// The companion's own layer over the original walk and sprint speeds; bases are never read back from this layer's values.
	void StepSpeedLayer(UItoMoveState State)
	{
		const float Factor = FMath::RoundToInt(State.SpeedFactor / FactorStep) * FactorStep;
		UMovementSettings WalkSettings = UMovementSettings::GetSettings(Player);
		USprintSettings SprintSettings = USprintSettings::GetSettings(Player);
		const float Walk = WalkSettings.MoveSpeed;
		const float SprintSpeed = SprintSettings.MoveSpeed;
		if (FMath::IsNearlyEqual(Factor, LayerFactor, 0.01f) && FMath::IsNearlyEqual(Walk, WalkSeen, 0.5f) && FMath::IsNearlyEqual(SprintSpeed, SprintSeen, 0.5f))
			return;
		if (!FMath::IsNearlyEqual(Walk, WalkWritten, 0.5f))
			State.WalkBase = Walk;
		if (!FMath::IsNearlyEqual(SprintSpeed, SprintWritten, 0.5f))
			State.SprintBase = SprintSpeed;
		ClearSpeedLayer();
		LayerFactor = Factor;
		if (Factor > 1.01f)
		{
			WalkWritten = State.WalkBase * Factor;
			SprintWritten = State.SprintBase * Factor;
			UMovementSettings::SetMoveSpeed(Player, WalkWritten, this, EHazeSettingsPriority::Defaults);
			USprintSettings::SetMoveSpeed(Player, SprintWritten, this, EHazeSettingsPriority::Defaults);
		}
		WalkSeen = WalkSettings.MoveSpeed;
		SprintSeen = SprintSettings.MoveSpeed;
	}

	void ClearSpeedLayer()
	{
		if (WalkWritten >= 0.f)
			Player.ClearSettingsByInstigator(this);
		WalkWritten = -1.f;
		SprintWritten = -1.f;
		WalkSeen = -1.f;
		SprintSeen = -1.f;
		LayerFactor = 1.f;
	}

	// The jump timings are the character's own time: an actor slowed by the level would cut its jump short in real time.
	float JumpClock(float RealSeconds) const
	{
		return RealSeconds * FMath::Clamp(Player.GetActorTimeDilation(), 0.2f, 1.f);
	}

	// A floor jump goes through the original ForceJump path; holding the jump action keeps its full height, and the
	// air jump takes a buffered press as the original wall jump does.
	void StepJump(UItoMoveState State)
	{
		const float Now = ItoCompanionMove::Now();
		if (State.JumpRequest > 0 && MoveComp.IsGrounded())
		{
			State.JumpRequest = 0;
			State.Jumps += 1;
			Player.SetCapabilityActionState(n"ForceJump", EHazeActionState::Active);
			Player.SetCapabilityActionState(ActionNames::MovementJump, EHazeActionState::Active);
			bHoldingJump = true;
			JumpStarted = Now;
			bDoublePending = State.bDoubleJump;
			bPoundPending = State.bPound;
			State.bPound = false;
			ItoLog::Info("Move", "companion jumps" + (State.bDoubleJump ? " (double)" : (bPoundPending ? " to ground pound" : "")) + ": " + State.JumpReason);
		}
		else if (State.JumpRequest > 0 && Now - State.Refreshed > ItoCompanionMove::Freshness)
			State.JumpRequest = 0;
		if (State.bAirJump && !MoveComp.IsGrounded() && AirJumps.CanJump())
			JumpBuffer.RegisterJump();
		State.bAirJump = false;
		const float Held = JumpClock(Now - JumpStarted);
		if (bHoldingJump && Held > JumpHold)
			ReleaseJump();
		if (bDoublePending && Held > DoubleJumpDelay && !MoveComp.IsGrounded())
		{
			bDoublePending = false;
			if (AirJumps.CanJump())
				JumpBuffer.RegisterJump();
		}
		if (bDoublePending && MoveComp.IsGrounded() && Held > DoubleJumpDelay)
			bDoublePending = false;
		StepPound(State, Now);
	}

	// UCharacterEvaluateGroundPoundCapability starts on WasActionStarted while airborne, so the action is a short pulse.
	void StepPound(UItoMoveState State, float Now)
	{
		if (bHoldingPound && Now - PoundStarted > PoundHold)
			ReleasePound();
		if (!bPoundPending || Now - JumpStarted <= PoundDelay)
			return;
		bPoundPending = false;
		if (MoveComp.IsGrounded())
			return;
		State.Pounds += 1;
		bHoldingPound = true;
		PoundStarted = Now;
		Player.SetCapabilityActionState(ActionNames::MovementGroundPound, EHazeActionState::Active);
	}

	void ReleasePound()
	{
		if (!bHoldingPound)
			return;
		bHoldingPound = false;
		Player.SetCapabilityActionState(ActionNames::MovementGroundPound, EHazeActionState::Inactive);
	}

	void ReleaseJump()
	{
		if (!bHoldingJump)
			return;
		bHoldingJump = false;
		Player.SetCapabilityActionState(ActionNames::MovementJump, EHazeActionState::Inactive);
	}
}
