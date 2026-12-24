import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoChaseRestart;
import Vino.Movement.Components.MovementComponent;
import Vino.Movement.PlaneLock.PlaneLockStatics;
import Vino.Movement.PlaneLock.PlaneLockUserComponent;
import Vino.Movement.SplineLock.SplineLockComponent;
import Peanuts.Movement.SplineLockStatics;
import Cake.LevelSpecific.Garden.LevelActors.MoleTunnel.ChasingMoleBounceComponent;

class UItoMoleChaseState : UObjectTickable
{
	UPROPERTY()
	AHazeActor Stuck;

	float PoundedAt = -100.f;
	float JumpedAt = -100.f;
	float ApartSince = -1.f;
	int Pounds = 0;
	int Lanes = 0;
};

namespace UItoMoleChaseState
{
	UItoMoleChaseState Get()
	{
		return Cast<UItoMoleChaseState>(Game::GetSingleton(UItoMoleChaseState::StaticClass()));
	}
};

// The companion's part of the Garden mole chase that Smart Follow, the swing assist and the wall climb do not cover.
namespace ItoMoleChase
{
	const float ManagerFresh = 0.5f;
	const float OverMole = 250.f;
	const float PoundEvery = 0.8f;
	const float LandEvery = 1.f;
	const float LaneGrace = 1.f;

	// Also true in the microphone chase, where the companion follows by the same rules.
	bool IsRunning()
	{
		UItoChaseRestartState Chase = UItoChaseRestartState::Get();
		return Chase != nullptr && ItoSolo::IsSessionActive() && Time::GetRealTimeSeconds() - Chase.LastTick < ManagerFresh;
	}

	// ------------------------------------------------------------------ the mole stuck in the shaft

	void NoteStuckMole(AHazeActor Mole)
	{
		UItoMoleChaseState State = UItoMoleChaseState::Get();
		if (State == nullptr)
			return;
		State.Stuck = Mole;
		State.Pounds = 0;
	}

	UChasingMoleBounceComponent StuckMoleBounce()
	{
		UItoMoleChaseState State = UItoMoleChaseState::Get();
		if (State == nullptr || !System::IsValid(State.Stuck) || State.Stuck.IsActorBeingDestroyed())
			return nullptr;
		UChasingMoleBounceComponent Bounce = UChasingMoleBounceComponent::Get(State.Stuck);
		if (Bounce == nullptr || Bounce.IsFinished())
			return nullptr;
		return Bounce;
	}

	// The last pounds, and the one that frees the mole, stay the human's.
	bool LeavesPoundToHuman(float Moved, float Limit, float PerPound)
	{
		return Moved > Limit - PerPound * 2.f;
	}

	bool RidesStuckMole(AHazePlayerCharacter Player)
	{
		return ItoSolo::IsCompanion(Player) && StuckMoleBounce() != nullptr;
	}

	bool BounceOnMole(AHazePlayerCharacter Companion, FString MoveOwner)
	{
		UChasingMoleBounceComponent Bounce = StuckMoleBounce();
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Companion);
		if (Bounce == nullptr || Movement == nullptr)
			return false;
		UItoMoleChaseState State = UItoMoleChaseState::Get();
		const FVector Mole = State.Stuck.ActorLocation;
		const float Now = Time::GetGameTimeSeconds();
		ItoCompanionMove::MoveToward(MoveOwner, "bouncing on the stuck mole", FVector(Mole.X, Mole.Y, Companion.ActorLocation.Z), false, OverMole);
		if (Movement.IsGrounded())
		{
			if (Now - State.JumpedAt < LandEvery)
				return true;
			State.JumpedAt = Now;
			ItoCompanionMove::Jump(MoveOwner, false, "onto the stuck mole");
			return true;
		}
		if (Movement.Velocity.Z >= 0.f || Companion.ActorLocation.Z < Mole.Z || Now - State.PoundedAt < PoundEvery
			|| LeavesPoundToHuman(Bounce.TargetMoveDistance, Bounce.MaxDistanceBeforeFinalGroundPound, Bounce.GroundPoundMoveDistanceValue))
			return true;
		State.PoundedAt = Now;
		State.Pounds += 1;
		ItoCompanionMove::Press(MoveOwner, ActionNames::MovementGroundPound, 0.1f);
		ItoLog::Info("Chase", ItoLog::PlayerName(Companion) + " ground pounds the stuck mole (" + State.Pounds + "), pushed " + int(Bounce.TargetMoveDistance) + " uu");
		return true;
	}

	// ------------------------------------------------------------------ the side view

	// The level locks each character to the side view plane as it enters PlayerTrigger5_2; a regroup past that trigger skips it.
	void KeepLane(AHazePlayerCharacter Companion, AHazePlayerCharacter Human)
	{
		UItoMoleChaseState State = UItoMoleChaseState::Get();
		UPlaneLockUserComponent Theirs = UPlaneLockUserComponent::Get(Human);
		UPlaneLockUserComponent Mine = UPlaneLockUserComponent::Get(Companion);
		if (State == nullptr)
			return;
		const bool bHumanLocked = Theirs != nullptr && Theirs.IsActiveltyConstraining();
		const bool bLocked = Mine != nullptr && Mine.IsActiveltyConstraining();
		if (!IsRunning() || !bHumanLocked || bLocked || StuckMoleBounce() != nullptr)
		{
			State.ApartSince = -1.f;
			return;
		}
		const float Now = Time::GetGameTimeSeconds();
		if (State.ApartSince < 0.f)
			State.ApartSince = Now;
		if (Now - State.ApartSince < LaneGrace)
			return;
		State.ApartSince = -1.f;
		State.Lanes += 1;
		USplineLockComponent Shaft = USplineLockComponent::Get(Companion);
		if (Shaft != nullptr && Shaft.IsActiveltyConstraining())
			StopSplineLockMovement(Companion);
		const FPlaneConstraintSettings Lane = Theirs.Constraint.Plane;
		StartPlaneLockMovement(Companion, Lane);
		ItoLog::Info("Chase", ItoLog::PlayerName(Companion) + " takes the human's side view plane: it regrouped past the trigger that sets it");
	}

	FString Describe()
	{
		UItoMoleChaseState State = UItoMoleChaseState::Get();
		if (State == nullptr)
			return "";
		return "companion " + (StuckMoleBounce() != nullptr ? "bounces on the stuck mole" : (IsRunning() ? "runs with the human" : "follows"))
			+ ", mole pounds " + State.Pounds + ", side view planes taken after a regroup " + State.Lanes;
	}
}
