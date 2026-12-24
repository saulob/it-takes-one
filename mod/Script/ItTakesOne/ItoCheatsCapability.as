import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoContext;
import ItTakesOne.ItoSpinnerFlight;
import ItTakesOne.ItoSkate;
import Vino.Movement.Components.MovementComponent;
import Vino.Movement.MovementSystemTags;
import Vino.Movement.Jump.AirJumpsComponent;
import Vino.Movement.Jump.CharacterJumpBufferComponent;
import Vino.Movement.Jump.CharacterAirJumpCapability;
import Vino.Movement.Components.LedgeGrab.LedgeGrabComponent;
import Vino.Movement.Capabilities.WallSlide.CharacterWallSlideComponent;
import Vino.Movement.Components.GroundPound.CharacterGroundPoundComponent;
import Vino.Movement.Swinging.SwingComponent;
import Vino.Movement.Grinding.UserGrindComponent;
import Vino.Movement.Capabilities.Swimming.SnowGlobeSwimmingComponent;
import Vino.Movement.Jump.CharacterJumpSettings;
import Vino.Movement.Dash.CharacterDashSettings;
import Vino.Movement.Capabilities.Sprint.CharacterSprintSettings;
import Vino.PlayerHealth.PlayerHealthStatics;
import Vino.PlayerHealth.PlayerHealthComponent;
import Peanuts.AutoMove.CharacterAutoMoveComponent;

struct FItoJumpRequest
{
	float Time = 0.f;
	int Serial = 0;
};

namespace ItoCheats
{
	float SpeedFactor(float Factor, bool bScriptedRun)
	{
		if (bScriptedRun)
			return 1.f;
		return Factor;
	}
}

// Movement and health options of the solo human, applied through the game's own settings layers, the air jump charge
// and the health component's keep-alive flag.
class UItoCheatsCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::Input;
	default TickGroupOrder = 150;

	const int FloorJump = 0;
	const int WalkSpeed = 1;
	const int AirSpeed = 2;
	const int SprintSpeed = 3;
	const int DashStart = 4;
	const int DashEnd = 5;
	const int AirJumpImpulse = 6;
	const int SettingCount = 7;

	AHazePlayerCharacter Player;
	UHazeMovementComponent MoveComp;
	UCharacterAirJumpsComponent AirJumps;
	UCharacterJumpBufferComponent JumpBuffer;
	TArray<float> Seen;
	TArray<float> Bases;
	TArray<float> Written;
	TArray<float> Applied;
	bool bLayered = false;
	UCharacterAutoMoveComponent AutoMove;
	bool bScriptedRun = false;

	const float GrantConfirmTime = 0.35f;
	const float RestoreDelay = 0.6f;
	const float LayerLogEvery = 30.f;
	// A quick press on the other side of the one-frame block is kept this long; an old request is never carried into a
	// later jump, a landing or a special movement state.
	const float PendingWindow = 0.25f;
	const float PendingGrace = 0.08f;
	const int MaxPending = 4;
	bool bWasGrounded = true;
	bool bFloorJumped = false;
	bool bAirJumpWasActive = false;
	float PreviousVerticalSpeed = 0.f;
	int AirJumpsDone = 0;
	int GrantedJumps = 0;
	int JumpPresses = 0;
	int RejectedJumps = 0;
	int DiscardedJumps = 0;
	int JumpSerial = 0;
	int GrantSerial = 0;
	float GrantRequestTime = -1.f;
	float MinImpulse = BIG_NUMBER;
	float MaxImpulse = 0.f;
	bool bUnblockPending = false;
	float GrantedAt = -1.f;
	FString LastRejection = "";
	TArray<FItoJumpRequest> Pending;

	UPlayerHealthComponent HealthComp;
	bool bKeepAlive = false;
	float SeenDamageTime = -1.f;
	int DamageEvents = 0;
	int Restores = 0;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
		MoveComp = UHazeMovementComponent::Get(Owner);
		AirJumps = UCharacterAirJumpsComponent::GetOrCreate(Owner);
		JumpBuffer = UCharacterJumpBufferComponent::GetOrCreate(Owner);
		HealthComp = UPlayerHealthComponent::Get(Owner);
		AutoMove = UCharacterAutoMoveComponent::GetOrCreate(Owner);
		for (int Index = 0; Index < SettingCount; ++Index)
		{
			Seen.Add(-1.f);
			Bases.Add(0.f);
			Written.Add(-1.f);
			Applied.Add(1.f);
		}
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkActivation ShouldActivate() const
	{
		if (!ItoSolo::IsHuman(Player) || MoveComp == nullptr)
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
		ResetJumpTracking();
		ItoConfig::Forget(ConsumerName());
		ItoLog::Info("Cheats", "movement options follow " + ItoLog::PlayerName(Player) + ": " + ItoConfig::Summary());
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		if (bLayered)
			Player.ClearSettingsByInstigator(this);
		bLayered = false;
		SetKeepAlive(false);
		if (bUnblockPending)
			Player.UnblockCapabilities(MovementSystemTags::AirJump, this);
		bUnblockPending = false;
		ResetJumpTracking();
		for (int Index = 0; Index < SettingCount; ++Index)
		{
			Seen[Index] = -1.f;
			Written[Index] = -1.f;
			Applied[Index] = 1.f;
		}
		ItoConfig::Forget(ConsumerName());
		ItoLog::Info("Cheats", "options left " + ItoLog::PlayerName(Player) + "; its own settings are back");
	}

	FString ConsumerName() const
	{
		return "Cheats:" + ItoLog::PlayerName(Player);
	}

	void ResetJumpTracking()
	{
		bFloorJumped = false;
		bAirJumpWasActive = false;
		AirJumpsDone = 0;
		GrantedJumps = 0;
		JumpPresses = 0;
		RejectedJumps = 0;
		DiscardedJumps = 0;
		GrantedAt = -1.f;
		GrantRequestTime = -1.f;
		GrantSerial = 0;
		Pending.Empty();
		LastRejection = "";
		MinImpulse = BIG_NUMBER;
		MaxImpulse = 0.f;
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		ItoSpinnerFlight::NoteInput(Player, IsActioning(ActionNames::MovementJump), IsActioning(ActionNames::MovementCrouch));
		for (const FString Key : Keys())
		{
			if (!ItoConfig::Changed(ConsumerName(), Key))
				continue;
			ItoLog::Info("Cheats", ItoConfig::Describe(Key) + " on " + ItoLog::PlayerName(Player));
			if (Key == ItoConfig::InfiniteJump)
				ResetJumpTracking();
		}
		UpdateHealth();
		UpdateScriptedRun();
		if (NeedsReapply())
			Reapply();
		FinishGrant();
		// Off: the game's own floor and air jumps run untouched.
		if (!IsInfiniteJump())
		{
			ClearPending("Infinite Jump is off");
			PublishJumps();
			bWasGrounded = MoveComp.IsGrounded();
			return;
		}
		if (ItoSkate::IsSkating(Player))
		{
			ClearPending("skating has its own jumps");
			if (WasActionStarted(ActionNames::MovementJump))
				ItoSkate::NotePress(Player);
			ItoContext::SetJumps("Infinite Jump: " + ItoSkate::Counts());
			bWasGrounded = MoveComp.IsGrounded();
			return;
		}
		TrackJumps();
		if (MoveComp.IsGrounded())
		{
			ClearPending("the player is grounded");
			return;
		}
		if (WasActionStarted(ActionNames::MovementJump))
			OnJumpPressed();
		TryPending();
	}

	bool IsInfiniteJump() const
	{
		return ItoConfig::IsOn(ItoConfig::InfiniteJump);
	}

	int JumpsDone() const
	{
		return (bFloorJumped ? 1 : 0) + AirJumpsDone;
	}

	float Now() const
	{
		return Time::GetGameTimeSeconds();
	}

	float RequestAge(FItoJumpRequest Request) const
	{
		return Time::GetGameTimeSeconds() - Request.Time;
	}

	void OnJumpPressed()
	{
		JumpPresses += 1;
		JumpSerial += 1;
		const bool bActive = Player.IsAnyCapabilityActive(UCharacterAirJumpCapability::StaticClass());
		ItoLog::Verbose("Jump", "input #" + JumpSerial + " received: " + (bActive ? "air jump active" : "in the air") + ", charges "
			+ (AirJumps.CanJump() ? "1" : "0") + ", buffered " + Pending.Num());
		const FString Blocked = AirChargeBlock();
		if (!Blocked.IsEmpty())
		{
			Discard(JumpSerial, Blocked);
			return;
		}
		FItoJumpRequest Request;
		Request.Time = Now();
		Request.Serial = JumpSerial;
		Pending.Add(Request);
		if (Pending.Num() > MaxPending)
		{
			FItoJumpRequest Oldest = Pending[0];
			Pending.RemoveAt(0);
			Discard(Oldest.Serial, "more than " + MaxPending + " presses were waiting");
		}
	}

	// A press is kept through the one-frame block, the previous jump's start and a short capability restart; it is either
	// consumed by a real air jump start or discarded with a reason, never replayed in a later fall.
	void TryPending()
	{
		if (Pending.Num() == 0 || bUnblockPending || GrantedAt >= 0.f || MoveComp == nullptr)
			return;
		FItoJumpRequest Request = Pending[0];
		if (RequestAge(Request) > PendingWindow)
		{
			Pending.RemoveAt(0);
			Discard(Request.Serial, "waited more than " + int(PendingWindow * 1000.f) + " ms");
			return;
		}
		const FString Blocked = AirChargeBlock();
		if (!Blocked.IsEmpty())
		{
			if (RequestAge(Request) >= PendingWindow)
			{
				Pending.RemoveAt(0);
				Discard(Request.Serial, Blocked);
			}
			return;
		}
		const bool bActive = Player.IsAnyCapabilityActive(UCharacterAirJumpCapability::StaticClass());
		if (RequestAge(Request) < PendingGrace && AirJumps.CanJump() && !bActive)
			return;
		BeginGrant(Request, bActive);
	}

	// Each grant restarts the game's own air jump capability, so impulse, animation, air control and camera stay original.
	// A running air jump consumes the charge every tick, so the capability is blocked for one frame, the press is registered
	// in the game's jump buffer, and the next frame the charge and the capability come back.
	void BeginGrant(FItoJumpRequest Request, bool bActive)
	{
		GrantedAt = Now();
		GrantSerial = Request.Serial;
		GrantRequestTime = Request.Time;
		Player.BlockCapabilities(MovementSystemTags::AirJump, this);
		JumpBuffer.RegisterJump();
		bUnblockPending = true;
		ItoLog::Verbose("Jump", "input #" + Request.Serial + " buffered for the capability restart" + (bActive ? " (previous jump active)" : ""));
	}

	void FinishGrant()
	{
		if (bUnblockPending)
		{
			bUnblockPending = false;
			Player.UnblockCapabilities(MovementSystemTags::AirJump, this);
			AirJumps.ResetJump();
			return;
		}
		if (GrantedAt >= 0.f && Now() - GrantedAt > GrantConfirmTime)
		{
			GrantedAt = -1.f;
			FString Why = AirChargeBlock();
			if (Why.IsEmpty())
				Why = MoveComp.IsGrounded() ? "the player landed first" : "the game's air jump did not start (movement or another capability kept it off)";
			if (GrantRequestTime >= 0.f && Now() - GrantRequestTime <= PendingWindow)
				return;
			RemovePending(GrantSerial);
			Discard(GrantSerial, Why);
		}
	}

	void Discard(int Serial, FString Why)
	{
		DiscardedJumps += 1;
		LastRejection = Why;
		ItoLog::Warning("Jump", "input #" + Serial + " discarded: " + Why);
		PublishJumps();
	}

	void ClearPending(FString Why)
	{
		if (Pending.Num() == 0)
			return;
		const int Count = Pending.Num();
		Pending.Empty();
		DiscardedJumps += Count;
		LastRejection = Why;
		ItoLog::Info("Jump", "" + Count + " buffered input(s) discarded: " + Why);
		PublishJumps();
	}

	// Real air jumps are counted when the game's air jump capability starts, with the vertical speed it added; the count
	// resets only when the player lands.
	void TrackJumps()
	{
		const bool bGrounded = MoveComp.IsGrounded();
		const bool bActive = Player.IsAnyCapabilityActive(UCharacterAirJumpCapability::StaticClass());
		const float VerticalSpeed = MoveComp.Velocity.DotProduct(MoveComp.WorldUp);
		if (!bGrounded && !bFloorJumped && AirJumpsDone == 0 && Player.IsAnyCapabilityActive(MovementSystemTags::FloorJump))
			bFloorJumped = true;
		if (bActive && !bAirJumpWasActive)
		{
			AirJumpsDone += 1;
			const float Impulse = VerticalSpeed - PreviousVerticalSpeed;
			MinImpulse = FMath::Min(MinImpulse, Impulse);
			MaxImpulse = FMath::Max(MaxImpulse, Impulse);
			const bool bGranted = GrantedAt >= 0.f;
			const int Consumed = ConsumeRequest(bGranted ? GrantSerial : 0);
			if (bGranted)
			{
				GrantedJumps += 1;
				GrantedAt = -1.f;
			}
			ItoLog::Verbose("Jump", "input #" + Consumed + " consumed: the original air jump capability activated");
			if (bGranted && GrantedJumps == 1)
				ItoLog::Info("Cheats", ItoLog::PlayerName(Player) + " extra air jump started by the game's air jump capability: jump " + JumpsDone()
					+ ", vertical speed " + int(PreviousVerticalSpeed) + " -> " + int(VerticalSpeed) + " (impulse " + int(Impulse) + ")");
			PublishJumps();
		}
		if (bGrounded && !bWasGrounded)
			Landed();
		bAirJumpWasActive = bActive;
		bWasGrounded = bGrounded;
		PreviousVerticalSpeed = VerticalSpeed;
	}

	int RemovePending(int Serial)
	{
		for (int Index = 0; Index < Pending.Num(); ++Index)
		{
			if (Pending[Index].Serial != Serial)
				continue;
			const int Removed = Pending[Index].Serial;
			Pending.RemoveAt(Index);
			return Removed;
		}
		return 0;
	}

	int ConsumeRequest(int Serial)
	{
		if (Serial > 0)
			return RemovePending(Serial);
		if (Pending.Num() == 0)
			return 0;
		const int Consumed = Pending[0].Serial;
		Pending.RemoveAt(0);
		return Consumed;
	}

	void Landed()
	{
		ClearPending("landed");
		if (GrantedJumps > 0 || RejectedJumps > 0 || DiscardedJumps > 0)
			ItoLog::Info("Cheats", ItoLog::PlayerName(Player) + " landed after " + JumpsDone() + " jump(s) (" + AirJumpsDone
				+ " air, " + GrantedJumps + " extra, " + JumpPresses + " press(es), " + RejectedJumps + " rejected, " + DiscardedJumps
				+ " discarded" + (LastRejection.IsEmpty() ? "" : ": " + LastRejection) + "); vertical impulse " + int(MinImpulse) + ".." + int(MaxImpulse));
		bFloorJumped = false;
		AirJumpsDone = 0;
		GrantedJumps = 0;
		JumpPresses = 0;
		RejectedJumps = 0;
		DiscardedJumps = 0;
		MinImpulse = BIG_NUMBER;
		MaxImpulse = 0.f;
		LastRejection = "";
		PublishJumps();
	}

	void PublishJumps()
	{
		if (!IsInfiniteJump())
		{
			ItoContext::SetJumps("");
			return;
		}
		ItoContext::SetJumps("Infinite Jump: " + JumpsDone() + " done, unlimited left"
			+ (Pending.Num() > 0 ? ", " + Pending.Num() + " buffered" : "") + (DiscardedJumps > 0 ? ", " + DiscardedJumps + " discarded" : "")
			+ (LastRejection.IsEmpty() ? "" : ", last rejection: " + LastRejection));
	}

	// Damage still runs its whole original path (effects, knockback, events); the health component keeps the human alive
	// through any health damage and ItoLethal spares combat kills, then the health comes back through the game's own heal.
	void UpdateHealth()
	{
		SetKeepAlive(ItoConfig::IsOn(ItoConfig::InfiniteHealth));
		if (HealthComp == nullptr)
			return;
		if (HealthComp.GameTimeAtMostRecentDamage > 0.f && HealthComp.GameTimeAtMostRecentDamage != SeenDamageTime)
		{
			SeenDamageTime = HealthComp.GameTimeAtMostRecentDamage;
			DamageEvents += 1;
			ItoLog::Limited("cheats:damage:" + ItoLog::PlayerName(Player), 5.f, "Cheats", ItoLog::PlayerName(Player) + " took damage (event " + DamageEvents
				+ "): health " + FMath::RoundToInt(HealthComp.CurrentHealth * 100.f) + "%, Infinite Health " + (bKeepAlive ? "ON" : "OFF"));
			PublishHealth();
		}
		if (!bKeepAlive || IsPlayerDead(Player) || HealthComp.CurrentHealth >= 1.f)
			return;
		if (Time::GetGameTimeSeconds() - HealthComp.GameTimeAtMostRecentDamage < RestoreDelay)
			return;
		const float Missing = 1.f - HealthComp.CurrentHealth;
		HealPlayerHealth(Player, Missing);
		Restores += 1;
		ItoLog::Limited("cheats:heal:" + ItoLog::PlayerName(Player), 5.f, "Cheats", ItoLog::PlayerName(Player) + " health restored by "
			+ FMath::RoundToInt(Missing * 100.f) + "% through the game's heal (" + Restores + " restore(s), " + DamageEvents + " damage event(s) kept)");
		PublishHealth();
	}

	void SetKeepAlive(bool bWanted)
	{
		if (bWanted == bKeepAlive)
			return;
		bKeepAlive = bWanted;
		if (HealthComp != nullptr)
			HealthComp.bItoKeepAlive = bWanted;
		ItoLog::Info("Cheats", "Infinite Health " + (bWanted ? "ON" : "OFF") + " for " + ItoLog::PlayerName(Player) + (bWanted
			? ": damage, effects and events stay; combat damage and combat kills are survived, designed deaths still do"
			: ": damage is lethal again"));
		PublishHealth();
	}

	void PublishHealth()
	{
		ItoContext::SetHealth(!bKeepAlive ? "" : "Infinite Health: " + DamageEvents + " damage event(s), " + Restores + " restore(s)");
	}

	TArray<FString> Keys() const
	{
		TArray<FString> Result;
		Result.Add(ItoConfig::InfiniteJump);
		Result.Add(ItoConfig::JumpHeight);
		Result.Add(ItoConfig::InfiniteHealth);
		Result.Add(ItoConfig::DamageMultiplier);
		Result.Add(ItoConfig::AirDash);
		Result.Add(ItoConfig::MoveSpeed);
		Result.Add(ItoConfig::InfiniteSpinnerFlight);
		Result.Add(ItoConfig::NoSpellCooldown);
		Result.Add(ItoConfig::FastUltimateRecharge);
		return Result;
	}

	// Cutscenes, vehicles and special movement attach, block or replace the character movement; those keep their own rules.
	// The checks read movement state, not capability tags: the ledge grab and wall slide evaluators carry those tags and run
	// during every ordinary fall.
	FString AirChargeBlock()
	{
		if (Player.bIsControlledByCutscene)
			return "a cutscene controls the player";
		if (IsPlayerDead(Player))
			return "the player is dead";
		if (Player.GetAttachParentActor() != nullptr)
			return "the player is attached";
		if (!MoveComp.CanCalculateMovement())
			return "movement is taken over";
		ULedgeGrabComponent LedgeGrab = ULedgeGrabComponent::Get(Player);
		if (LedgeGrab != nullptr && LedgeGrab.CurrentState != ELedgeGrabStates::None && LedgeGrab.CurrentState != ELedgeGrabStates::JumpOff
			&& LedgeGrab.CurrentState != ELedgeGrabStates::JumpUp && LedgeGrab.CurrentState != ELedgeGrabStates::Drop)
			return "hanging on a ledge";
		UCharacterWallSlideComponent WallSlide = UCharacterWallSlideComponent::Get(Player);
		if (WallSlide != nullptr && WallSlide.IsSliding())
			return "sliding on a wall";
		UCharacterGroundPoundComponent GroundPound = UCharacterGroundPoundComponent::Get(Player);
		if (GroundPound != nullptr && GroundPound.ActiveState != EGroundPoundState::None)
			return "ground pounding";
		USwingingComponent Swing = USwingingComponent::Get(Player);
		if (Swing != nullptr && Swing.IsSwinging())
			return "swinging";
		UUserGrindComponent Grind = UUserGrindComponent::Get(Player);
		if (Grind != nullptr && Grind.HasActiveGrindSpline())
			return "grinding";
		USnowGlobeSwimmingComponent Swim = USnowGlobeSwimmingComponent::Get(Player);
		if (Swim != nullptr && Swim.IsSwimmingActive())
			return "swimming";
		return "";
	}

	// The swivel door's AutoRun and other scripted runs are timed: a speed multiplier would carry the player past the end the
	// level designed and keep input and jump locked over that longer distance.
	void UpdateScriptedRun()
	{
		const bool bRun = AutoMove != nullptr && AutoMove.AutoMoveMode != EAutoMoveMode::None;
		if (bRun == bScriptedRun)
			return;
		bScriptedRun = bRun;
		if (!FMath::IsNearlyEqual(ItoConfig::Factor(ItoConfig::MoveSpeed), 1.f))
			ItoLog::Info("Cheats", ItoLog::PlayerName(Player) + (bRun ? " runs a scripted auto-move: Movement Speed paused at the original speed until it ends"
				: " scripted auto-move ended: Movement Speed applies again"));
	}

	float FactorOf(int Index) const
	{
		if (Index == FloorJump || Index == AirJumpImpulse)
			return FMath::Sqrt(ItoConfig::Factor(ItoConfig::JumpHeight));
		if (Index == WalkSpeed || Index == AirSpeed || Index == SprintSpeed)
			return ItoCheats::SpeedFactor(ItoConfig::Factor(ItoConfig::MoveSpeed), bScriptedRun);
		return ItoConfig::Factor(ItoConfig::AirDash);
	}

	// A factor changed, or another layer (a level's own tuning) changed a value: this layer is rebuilt from the values
	// without it, so original values are never overwritten and a stronger layer keeps its own.
	bool NeedsReapply() const
	{
		for (int Index = 0; Index < SettingCount; ++Index)
		{
			if (!FMath::IsNearlyEqual(ReadSetting(Index), Seen[Index], 0.5f) || !FMath::IsNearlyEqual(FactorOf(Index), Applied[Index]))
				return true;
		}
		return false;
	}

	void Reapply()
	{
		if (bLayered)
			Player.ClearSettingsByInstigator(this);
		bLayered = false;
		FString Report = "";
		bool bChosen = false;
		for (int Index = 0; Index < SettingCount; ++Index)
		{
			float Base = ReadSetting(Index);
			// The clear is not visible yet when the value is still the one written last; the previous base is kept, never compounded.
			if (FMath::IsNearlyEqual(Base, Written[Index], 0.5f))
				Base = Bases[Index];
			Bases[Index] = Base;
			const float Factor = FactorOf(Index);
			bChosen = bChosen || !FMath::IsNearlyEqual(Factor, Applied[Index]);
			Applied[Index] = Factor;
			Written[Index] = -1.f;
			if (FMath::IsNearlyEqual(Applied[Index], 1.f))
				continue;
			Written[Index] = Base * Applied[Index];
			WriteSetting(Index, Written[Index]);
			bLayered = true;
			Report += (Report.IsEmpty() ? "" : ", ") + SettingName(Index) + " " + int(Base) + " -> " + int(Written[Index]);
		}
		for (int Index = 0; Index < SettingCount; ++Index)
			Seen[Index] = ReadSetting(Index);
		if (Report.IsEmpty())
			return;
		// The game tunes its own air speed every frame in some levels; only a chosen factor is always worth a line.
		if (bChosen)
			ItoLog::Info("Cheats", ItoLog::PlayerName(Player) + " settings layer: " + Report);
		else
			ItoLog::Limited("cheats:layer:" + ItoLog::PlayerName(Player), LayerLogEvery, "Cheats", ItoLog::PlayerName(Player) + " settings layer follows the level's own values: " + Report);
	}

	FString SettingName(int Index) const
	{
		if (Index == FloorJump)
			return "jump impulse";
		if (Index == AirJumpImpulse)
			return "air jump impulse";
		if (Index == WalkSpeed)
			return "move speed";
		if (Index == AirSpeed)
			return "horizontal air speed";
		if (Index == SprintSpeed)
			return "sprint speed";
		if (Index == DashStart)
			return "air dash start speed";
		return "air dash end speed";
	}

	float ReadSetting(int Index) const
	{
		if (Index == FloorJump || Index == AirJumpImpulse)
		{
			UCharacterJumpSettings Jump = UCharacterJumpSettings::GetSettings(Player);
			return Index == FloorJump ? Jump.FloorJumpImpulse : Jump.AirJumpImpulse;
		}
		if (Index == WalkSpeed || Index == AirSpeed)
		{
			UMovementSettings Movement = UMovementSettings::GetSettings(Player);
			return Index == WalkSpeed ? Movement.MoveSpeed : Movement.HorizontalAirSpeed;
		}
		if (Index == SprintSpeed)
		{
			USprintSettings Sprint = USprintSettings::GetSettings(Player);
			return Sprint.MoveSpeed;
		}
		UCharacterAirDashSettings Dash = UCharacterAirDashSettings::GetSettings(Player);
		return Index == DashStart ? Dash.StartSpeed : Dash.EndSpeed;
	}

	void WriteSetting(int Index, float Value)
	{
		if (Index == FloorJump)
			UCharacterJumpSettings::SetFloorJumpImpulse(Player, Value, this, EHazeSettingsPriority::Defaults);
		else if (Index == AirJumpImpulse)
			UCharacterJumpSettings::SetAirJumpImpulse(Player, Value, this, EHazeSettingsPriority::Defaults);
		else if (Index == WalkSpeed)
			UMovementSettings::SetMoveSpeed(Player, Value, this, EHazeSettingsPriority::Defaults);
		else if (Index == AirSpeed)
			UMovementSettings::SetHorizontalAirSpeed(Player, Value, this, EHazeSettingsPriority::Defaults);
		else if (Index == SprintSpeed)
			USprintSettings::SetMoveSpeed(Player, Value, this, EHazeSettingsPriority::Defaults);
		else if (Index == DashStart)
			UCharacterAirDashSettings::SetStartSpeed(Player, Value, this, EHazeSettingsPriority::Defaults);
		else
			UCharacterAirDashSettings::SetEndSpeed(Player, Value, this, EHazeSettingsPriority::Defaults);
	}
}
