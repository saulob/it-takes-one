import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoInteractiveSequence;
import Vino.Movement.Components.MovementComponent;
import Vino.PlayerHealth.PlayerHealthStatics;
import Vino.Checkpoints.Checkpoint;

class UItoGravityState : UObjectTickable
{
	FVector ManualUp;
	FString ManualSource = "";
	float ManualAt = -100.f;
	float ManualDrift = 0.f;
	FVector TaskUp;
	FString TaskSource = "";
	float TaskPosted = -100.f;
	FVector PendingUp;
	FString PendingSystem = "";
	float PendingAt = -1.f;
	FString LastSource = "the game";
	FString LastName = "";
	int Epoch = 0;
	TArray<ACheckpoint> MayCheckpoints;
	TArray<ACheckpoint> CodyCheckpoints;
	float CheckpointsRead = -100.f;
	ACheckpoint MayReached;
	ACheckpoint CodyReached;
	float MayVoid = 0.f;
	float CodyVoid = 0.f;
	float MayBootsSeen = -100.f;
};

namespace UItoGravityState
{
	UItoGravityState Get()
	{
		return Cast<UItoGravityState>(Game::GetSingleton(UItoGravityState::StaticClass()));
	}
};

// One decision for the gravity each character needs in Spaced Out: May's manual command, then the active task's station, then
// the character's own checkpoints; the original gravity boots carry every change.
namespace ItoGravity
{
	const float SurfaceReach = 4000.f;
	const float WalkableNormal = 0.7f;
	const float CheckpointReach = 10000.f;
	const float CheckpointRefresh = 5.f;
	const float TaskLapse = 1.f;
	const float EffectDelay = 0.5f;
	const float ManualSettle = 2.f;
	const float ManualDriftLimit = 0.5f;
	const float ReachedRadius = 1500.f;
	const float VoidSpeed = 1500.f;
	const float VoidDepth = 50000.f;
	const float VoidTime = 3.f;
	const float BootsLapse = 1.f;

	float Now()
	{
		return Time::GetRealTimeSeconds();
	}

	// ItoGravityBoots reports the boots: importing them here would close an import cycle through the footstep audio.
	bool HasBoots(AHazePlayerCharacter Player)
	{
		UItoGravityState State = UItoGravityState::Get();
		return State != nullptr && Player != nullptr && Player.IsMay() && Now() - State.MayBootsSeen < BootsLapse;
	}

	void NoteBoots(AHazePlayerCharacter May, bool bWorn)
	{
		UItoGravityState State = UItoGravityState::Get();
		if (State != nullptr && May != nullptr && May.IsMay())
			State.MayBootsSeen = bWorn ? Now() : -100.f;
	}

	FString Name(FVector Up)
	{
		if (Up.IsNearlyZero())
			return "None";
		if (Up.Z > 0.7f)
			return "Normal";
		if (Up.Z < -0.7f)
			return "Inverted";
		return "Wall " + ItoLog::Location(Up);
	}

	FVector Axis(FVector Up)
	{
		const FVector Abs = Up.Abs;
		if (Abs.Z >= Abs.X && Abs.Z >= Abs.Y)
			return FVector(0.f, 0.f, FMath::Sign(Up.Z));
		if (Abs.X >= Abs.Y)
			return FVector(FMath::Sign(Up.X), 0.f, 0.f);
		return FVector(0.f, FMath::Sign(Up.Y), 0.f);
	}

	bool IsManual()
	{
		UItoGravityState State = UItoGravityState::Get();
		return State != nullptr && !State.ManualUp.IsNearlyZero();
	}

	int Epoch()
	{
		UItoGravityState State = UItoGravityState::Get();
		return State != nullptr ? State.Epoch : 0;
	}

	bool InGravityArea()
	{
		return HasBoots(Game::GetMay());
	}

	// Checkpoints only one character may use mark that character's designed path and the gravity it walks it with.
	TArray<ACheckpoint> OwnCheckpoints(AHazePlayerCharacter Player)
	{
		UItoGravityState State = UItoGravityState::Get();
		TArray<ACheckpoint> None;
		if (State == nullptr || Player == nullptr)
			return None;
		if (Now() - State.CheckpointsRead > CheckpointRefresh)
		{
			State.CheckpointsRead = Now();
			State.MayCheckpoints.Empty();
			State.CodyCheckpoints.Empty();
			TArray<AActor> Found;
			Gameplay::GetAllActorsOfClass(ACheckpoint::StaticClass(), Found);
			for (AActor Actor : Found)
			{
				ACheckpoint Checkpoint = Cast<ACheckpoint>(Actor);
				if (Checkpoint != nullptr && Checkpoint.bCanMayUse && !Checkpoint.bCanCodyUse)
					State.MayCheckpoints.Add(Checkpoint);
				else if (Checkpoint != nullptr && Checkpoint.bCanCodyUse && !Checkpoint.bCanMayUse)
					State.CodyCheckpoints.Add(Checkpoint);
			}
		}
		return Player.IsMay() ? State.MayCheckpoints : State.CodyCheckpoints;
	}

	ACheckpoint OwnCheckpointNear(AHazePlayerCharacter Player, FVector At, float Reach)
	{
		float Best = Reach;
		ACheckpoint Found;
		for (ACheckpoint Checkpoint : OwnCheckpoints(Player))
		{
			if (!System::IsValid(Checkpoint) || Checkpoint.ActorLocation.Distance(At) >= Best)
				continue;
			Best = Checkpoint.ActorLocation.Distance(At);
			Found = Checkpoint;
		}
		return Found;
	}

	FVector OwnCheckpointUp(AHazePlayerCharacter Player, FString& OutSource)
	{
		if (!InGravityArea())
			return FVector::ZeroVector;
		ACheckpoint Checkpoint = OwnCheckpointNear(Player, Player.ActorLocation, CheckpointReach);
		if (Checkpoint == nullptr)
			return FVector::ZeroVector;
		OutSource = "checkpoint " + Checkpoint.Name.ToString() + " of " + ItoLog::PlayerName(Player) + ", " + int(Checkpoint.ActorLocation.Distance(Player.ActorLocation)) + " uu away";
		return Axis(Checkpoint.ActorUpVector);
	}

	FVector Required(AHazePlayerCharacter Player, FString& OutSource)
	{
		OutSource = "none";
		UItoGravityState State = UItoGravityState::Get();
		if (State == nullptr || Player == nullptr)
			return FVector::ZeroVector;
		if (HasBoots(Player) && !State.ManualUp.IsNearlyZero())
		{
			OutSource = "manual command (" + State.ManualSource + ")";
			return State.ManualUp;
		}
		if (HasBoots(Player) && Now() - State.TaskPosted < TaskLapse)
		{
			OutSource = State.TaskSource;
			return State.TaskUp;
		}
		return OwnCheckpointUp(Player, OutSource);
	}

	// The last own checkpoint the character stood by on its own gravity: a place it has really reached.
	void NoteReached(AHazePlayerCharacter Player)
	{
		UItoGravityState State = UItoGravityState::Get();
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		if (State == nullptr || Movement == nullptr || !InGravityArea() || !Movement.IsGrounded() || IsPlayerDead(Player) || Player.GetAttachParentActor() != nullptr)
			return;
		ACheckpoint Checkpoint = OwnCheckpointNear(Player, Player.ActorLocation, ReachedRadius);
		if (Checkpoint == nullptr || Checkpoint.ActorUpVector.DotProduct(Player.MovementWorldUp) < 0.9f)
			return;
		if (Player.IsMay())
			State.MayReached = Checkpoint;
		else
			State.CodyReached = Checkpoint;
	}

	ACheckpoint Reached(AHazePlayerCharacter Player)
	{
		UItoGravityState State = UItoGravityState::Get();
		if (State == nullptr || Player == nullptr || !InGravityArea())
			return nullptr;
		ACheckpoint Checkpoint = Player.IsMay() ? State.MayReached : State.CodyReached;
		return System::IsValid(Checkpoint) ? Checkpoint : nullptr;
	}

	// Falling fast along its own gravity with nothing below for the whole depth: the character left the playable space.
	bool IsInVoid(AHazePlayerCharacter Player)
	{
		if (ItoInteractiveSequence::IsScriptedFall())
			return false;
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		if (Movement == nullptr || Movement.IsGrounded() || Player.GetAttachParentActor() != nullptr || IsPlayerDead(Player)
			|| Movement.Velocity.DotProduct(Player.MovementWorldUp) > -VoidSpeed)
			return false;
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Player.OtherPlayer);
		FHitResult Hit;
		return !System::LineTraceSingle(Player.ActorLocation, Player.ActorLocation - Player.MovementWorldUp * VoidDepth, ETraceTypeQuery::Visibility, false, Ignore,
			EDrawDebugTrace::None, Hit, true) || !Hit.bBlockingHit;
	}

	// The human out of the playable space takes the original death and respawn; Infinite Health keeps designed deaths.
	void WatchVoid(AHazePlayerCharacter Player, float DeltaTime)
	{
		UItoGravityState State = UItoGravityState::Get();
		if (State == nullptr || !ItoSolo::IsHuman(Player))
			return;
		float Time = Player.IsMay() ? State.MayVoid : State.CodyVoid;
		Time = IsInVoid(Player) ? Time + DeltaTime : 0.f;
		if (Time > VoidTime && CanPlayerBeKilled(Player))
		{
			ItoLog::Warning("Gravity", ItoLog::PlayerName(Player) + " fell out of the playable space at " + ItoLog::Location(Player.ActorLocation) + " (gravity "
				+ Name(Axis(Player.MovementWorldUp)) + ", speed " + int(UHazeMovementComponent::Get(Player).Velocity.Size()) + ", nothing below for " + int(VoidDepth)
				+ " uu); original death and respawn");
			KillPlayer(Player);
			Time = 0.f;
		}
		if (Player.IsMay())
			State.MayVoid = Time;
		else
			State.CodyVoid = Time;
	}

	FVector Required(AHazePlayerCharacter Player)
	{
		FString Source;
		return Required(Player, Source);
	}

	// True when the gravity the context needs for this character is not the human's, so it must not regroup on the human's surface.
	bool NeedsOwnSurface(AHazePlayerCharacter Player, AHazePlayerCharacter Human, FString& OutSource)
	{
		const FVector Up = Required(Player, OutSource);
		return !Up.IsNearlyZero() && Human != nullptr && Up.DotProduct(Human.MovementWorldUp) < 0.98f;
	}

	void RequireForTask(AHazePlayerCharacter Player, FVector Up, FString Source)
	{
		UItoGravityState State = UItoGravityState::Get();
		if (State == nullptr || !HasBoots(Player) || Up.IsNearlyZero())
			return;
		State.TaskUp = Axis(Up);
		State.TaskSource = Source;
		State.TaskPosted = Now();
	}

	// A walkable surface where the new gravity pulls, close enough to land on; it is what May falls to.
	FString SurfaceToward(AHazePlayerCharacter Player, FVector NewUp, FHitResult& OutHit)
	{
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Player.OtherPlayer);
		if (!System::LineTraceSingle(Player.ActorLocation, Player.ActorLocation - NewUp * SurfaceReach, ETraceTypeQuery::Visibility, false, Ignore,
			EDrawDebugTrace::None, OutHit, true) || !OutHit.bBlockingHit)
			return "no surface within " + int(SurfaceReach) + " uu toward the " + Name(NewUp) + " floor";
		if (OutHit.ImpactNormal.DotProduct(NewUp) < WalkableNormal)
			return "the surface " + int(OutHit.Distance) + " uu away is not walkable with " + Name(NewUp) + " gravity";
		const FString Path = System::GetPathName(OutHit.Actor);
		if (Path.Contains("Death") || Path.Contains("Kill"))
			return "the surface " + int(OutHit.Distance) + " uu away belongs to a hazard";
		return "";
	}

	bool IsDesignedSurface(AHazePlayerCharacter Player, FVector NewUp, FHitResult Hit, FString& OutEvidence)
	{
		if (Hit.Component != nullptr && Hit.Component.HasTag(ComponentTags::GravBootsWalkable))
		{
			OutEvidence = "gravity boots path " + Hit.Actor.Name.ToString();
			return true;
		}
		if (NewUp.Z > 0.98f)
		{
			OutEvidence = "the boots' default world up";
			return true;
		}
		FString Source;
		const FVector Own = OwnCheckpointUp(Player, Source);
		if (!Own.IsNearlyZero() && Own.DotProduct(NewUp) > 0.98f)
		{
			OutEvidence = Source;
			return true;
		}
		OutEvidence = "";
		return false;
	}

	// The original boots consume ForcedWorldUp on their next tick: rotation, camera, collision and the fall all follow it.
	bool Apply(AHazePlayerCharacter Player, FVector Up, FString System, FString Why)
	{
		UItoGravityState State = UItoGravityState::Get();
		if (State == nullptr || !HasBoots(Player) || Up.IsNearlyZero())
			return false;
		const FVector Target = Axis(Up);
		Player.SetCapabilityAttributeVector(n"ForcedWorldUp", Target);
		State.PendingUp = Target;
		State.PendingSystem = System;
		State.PendingAt = Now();
		ItoLog::Info("Gravity", "May gravity " + Name(Player.MovementWorldUp) + " -> requested " + Name(Target) + " by " + System + ": " + Why);
		return true;
	}

	FString Incompatibility(AHazePlayerCharacter May)
	{
		if (!HasBoots(May))
			return "May has no gravity boots here";
		if (IsPlayerDead(May))
			return "May is dead or respawning";
		if (May.bIsControlledByCutscene || May.GetActiveLevelSequenceActor() != nullptr)
			return "a cutscene controls May";
		if (May.GetAttachParentActor() != nullptr)
			return "May is attached to " + May.GetAttachParentActor().Name.ToString();
		return "";
	}

	// One press, one flip: the opposite of May's current axis, validated against the surface she would fall to.
	bool Toggle(AHazePlayerCharacter May, FString Source)
	{
		UItoGravityState State = UItoGravityState::Get();
		if (State == nullptr || May == nullptr)
			return false;
		const FVector Previous = Axis(May.MovementWorldUp);
		const FVector Requested = Previous * -1.f;
		FString Refusal = Incompatibility(May);
		FHitResult Hit;
		FString Evidence;
		if (Refusal.IsEmpty())
			Refusal = SurfaceToward(May, Requested, Hit);
		if (Refusal.IsEmpty() && !IsDesignedSurface(May, Requested, Hit, Evidence))
			Refusal = "not a gravity area: the surface " + int(Hit.Distance) + " uu away is no gravity boots path and no checkpoint of May there uses " + Name(Requested) + " gravity";
		if (!Refusal.IsEmpty())
		{
			ItoLog::Info("Gravity", Source + ": May gravity stays " + Name(Previous) + " (requested " + Name(Requested) + "): " + Refusal);
			return false;
		}
		State.ManualUp = Requested;
		State.ManualSource = Source;
		State.ManualAt = Now();
		State.ManualDrift = 0.f;
		State.Epoch += 1;
		Apply(May, Requested, "manual command (" + Source + ")", "previous " + Name(Previous) + ", surface " + int(Hit.Distance) + " uu away (" + Evidence + ")");
		return true;
	}

	void EndManual(UItoGravityState State, FString Why)
	{
		if (State.ManualUp.IsNearlyZero())
			return;
		ItoLog::Info("Gravity", "manual gravity " + Name(State.ManualUp) + " ends: " + Why + "; Gravity Control back to Automatic");
		State.ManualUp = FVector::ZeroVector;
		State.ManualSource = "";
		State.Epoch += 1;
	}

	// Once a tick on May: reports what each request did, notices the game's own changes and ends a manual command the game overrode.
	void WatchMay(AHazePlayerCharacter May, float DeltaTime)
	{
		UItoGravityState State = UItoGravityState::Get();
		if (State == nullptr || May == nullptr)
			return;
		if (!HasBoots(May))
		{
			EndManual(State, "May left the gravity boots area");
			State.LastName = "";
			return;
		}
		if (IsPlayerDead(May))
			EndManual(State, "May died; her respawn sets the gravity of its checkpoint");
		const FVector Up = May.MovementWorldUp;
		const FString Current = Name(Axis(Up));
		if (State.PendingAt > 0.f && Now() - State.PendingAt >= EffectDelay)
		{
			const bool bDone = Up.DotProduct(State.PendingUp) > 0.9f;
			ItoLog::Info("Gravity", (bDone ? "applied: " : "not applied: ") + "May gravity is " + Name(Up) + " (requested " + Name(State.PendingUp) + " by " + State.PendingSystem + ")");
			if (bDone)
				State.LastSource = State.PendingSystem;
			State.PendingAt = -1.f;
			State.LastName = Current;
		}
		if (State.PendingAt < 0.f && !State.LastName.IsEmpty() && Current != State.LastName)
		{
			State.LastSource = "the game (gravity path, respawn effect or portal)";
			ItoLog::Info("Gravity", "May gravity " + State.LastName + " -> " + Current + " by " + State.LastSource);
		}
		State.LastName = Current;
		if (State.ManualUp.IsNearlyZero() || Now() - State.ManualAt < ManualSettle)
			return;
		State.ManualDrift = Up.DotProduct(State.ManualUp) < 0.5f ? State.ManualDrift + DeltaTime : 0.f;
		if (State.ManualDrift > ManualDriftLimit)
			EndManual(State, "the game changed May's gravity to " + Name(Up));
	}

	void Lines(TArray<FString>& Out)
	{
		AHazePlayerCharacter May = Game::GetMay();
		UItoGravityState State = UItoGravityState::Get();
		if (State == nullptr || !HasBoots(May))
			return;
		FString Source;
		const FVector Need = Required(May, Source);
		Out.Add("May Gravity: " + Name(Axis(May.MovementWorldUp)));
		Out.Add("Gravity Control: " + (State.ManualUp.IsNearlyZero() ? "Automatic" : "Manual"));
		Out.Add("Required Gravity: " + Name(Need) + (Need.IsNearlyZero() ? "" : " (" + Source + ")"));
		Out.Add("Gravity Source: " + State.LastSource);
	}
}
