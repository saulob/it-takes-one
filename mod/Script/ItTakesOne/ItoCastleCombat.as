import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoCastleDoors;
import Cake.LevelSpecific.PlayRoom.Castle.CastleEnemy.CastleEnemy;
import Cake.LevelSpecific.PlayRoom.Castle.CastlePlayer.CastleComponent;

// The Dungeon Crawler companion fights like a second player: the nearest live enemy near the human, with the original basic attack.
class UItoCastleCombatState : UObjectTickable
{
	ACastleEnemy Target;
	float ScanAt = -100.f;
	float ApproachSince = -100.f;
	TArray<ACastleEnemy> Unreachable;
	TArray<float> UnreachableUntil;
	int Engaged = 0;
	int Defeated = 0;
	FString LastEvent = "";
};

namespace UItoCastleCombatState
{
	UItoCastleCombatState Get()
	{
		return Cast<UItoCastleCombatState>(Game::GetSingleton(UItoCastleCombatState::StaticClass()));
	}
};

namespace ItoCastleCombat
{
	const float ScanInterval = 0.25f;
	// Enemies the human is near, as a second player would see them on the shared screen.
	const float HumanRange = 1400.f;
	const float CompanionRange = 1800.f;
	// Approaching longer than this without reaching the enemy (a ledge, a pit) sets it aside for UnreachableFor.
	const float ApproachLimit = 6.f;
	const float UnreachableFor = 10.f;
	const float EyeHeight = 60.f;
	const float FloorStep = 200.f;
	const float FloorProbe = 400.f;

	float Now()
	{
		return Time::GetGameTimeSeconds();
	}

	// The Brute swing reaches 230 and the Mage strike 300 from the character; the target's capsule adds to both.
	float Reach(AHazePlayerCharacter Companion)
	{
		return Companion.IsCody() ? 200.f : 260.f;
	}

	bool IsFighter(AHazePlayerCharacter Companion)
	{
		return Companion != nullptr && ItoSolo::IsCompanion(Companion) && UCastleComponent::Get(Companion) != nullptr;
	}

	// Doors, dead, disabled, unhittable or off-screen enemies are never targets.
	FString Rejection(ACastleEnemy Enemy)
	{
		if (Enemy == nullptr)
			return "gone";
		if (Enemy.bKilled || Enemy.bDead || Enemy.Health <= 0.f)
			return "dead";
		if (Enemy.bUnhittable)
			return "unhittable";
		if (Enemy.IsActorDisabled())
			return "disabled";
		if (ItoCastleDoors::IsDoor(Enemy))
			return "a door";
		if (!Enemy.WasRecentlyRendered(1.f))
			return "off screen";
		return "";
	}

	bool InClearView(AHazePlayerCharacter Companion, ACastleEnemy Enemy)
	{
		TArray<AActor> Ignore;
		Ignore.Add(Companion);
		Ignore.Add(Companion.OtherPlayer);
		Ignore.Add(Enemy);
		FHitResult Hit;
		const FVector Lift = FVector(0.f, 0.f, EyeHeight);
		return !System::LineTraceSingle(Companion.ActorLocation + Lift, Enemy.ActorLocation + Lift, ETraceTypeQuery::Visibility, false, Ignore,
			EDrawDebugTrace::None, Hit, true) || !Hit.bBlockingHit;
	}

	// The walk is a straight line: every step of it needs walkable floor that is no hazard and no moving fire platform over lava.
	bool HasFloorToward(AHazePlayerCharacter Companion, ACastleEnemy Enemy)
	{
		TArray<AActor> Ignore;
		Ignore.Add(Companion);
		Ignore.Add(Companion.OtherPlayer);
		Ignore.Add(Enemy);
		const FVector From = Companion.ActorLocation;
		const FVector Span = Enemy.ActorLocation - From;
		const int Steps = FMath::Max(1, int(Span.Size() / FloorStep));
		for (int Step = 1; Step <= Steps; ++Step)
		{
			const FVector Point = From + Span * (float(Step) / float(Steps));
			FHitResult Ground;
			if (!System::LineTraceSingle(Point + FVector(0.f, 0.f, 100.f), Point - FVector(0.f, 0.f, FloorProbe), ETraceTypeQuery::Visibility, false, Ignore,
				EDrawDebugTrace::None, Ground, true) || !Ground.bBlockingHit || Ground.ImpactNormal.Z < 0.7f)
				return false;
			const FString Floor = System::GetPathName(Ground.Actor);
			if (Floor.Contains("Lava") || Floor.Contains("Kill") || Floor.Contains("Death") || Floor.Contains("FirePlatform"))
				return false;
		}
		return true;
	}

	bool IsUnreachable(UItoCastleCombatState State, ACastleEnemy Enemy)
	{
		for (int Index = State.Unreachable.Num() - 1; Index >= 0; --Index)
		{
			if (State.UnreachableUntil[Index] < Now() || State.Unreachable[Index] == nullptr)
			{
				State.Unreachable.RemoveAt(Index);
				State.UnreachableUntil.RemoveAt(Index);
			}
			else if (State.Unreachable[Index] == Enemy)
				return true;
		}
		return false;
	}

	bool IsValidTarget(UItoCastleCombatState State, AHazePlayerCharacter Companion, AHazePlayerCharacter Human, ACastleEnemy Enemy)
	{
		return Rejection(Enemy).IsEmpty() && Enemy.ActorLocation.Distance(Human.ActorLocation) <= HumanRange
			&& Enemy.ActorLocation.Distance(Companion.ActorLocation) <= CompanionRange && !IsUnreachable(State, Enemy) && InClearView(Companion, Enemy);
	}

	void LogCombat(UItoCastleCombatState State, FString Event)
	{
		State.LastEvent = Event;
		ItoLog::Info("CastleCombat", Event);
	}

	void Drop(UItoCastleCombatState State, FString Why)
	{
		if (State.Target == nullptr)
			return;
		if (Rejection(State.Target) == "dead")
			State.Defeated += 1;
		LogCombat(State, "companion stops attacking " + ItoLog::Describe(State.Target) + ": " + Why);
		State.Target = nullptr;
	}

	// The current target stays while valid; a new one is looked for at most every ScanInterval.
	ACastleEnemy Target(AHazePlayerCharacter Companion, AHazePlayerCharacter Human)
	{
		UItoCastleCombatState State = UItoCastleCombatState::Get();
		if (State == nullptr || !IsFighter(Companion) || Human == nullptr)
			return nullptr;
		if (State.Target != nullptr && !IsValidTarget(State, Companion, Human, State.Target))
		{
			const FString Why = Rejection(State.Target);
			Drop(State, Why.IsEmpty() ? "out of range or out of sight" : Why);
		}
		if (State.Target != nullptr || Now() - State.ScanAt < ScanInterval)
			return State.Target;
		State.ScanAt = Now();
		ACastleEnemy Best;
		float BestDistance = CompanionRange + 1.f;
		const TArray<ACastleEnemy>& AllEnemies = GetAllCastleEnemies();
		for (ACastleEnemy Enemy : AllEnemies)
		{
			if (!IsValidTarget(State, Companion, Human, Enemy) || !HasFloorToward(Companion, Enemy))
				continue;
			const float Distance = Enemy.ActorLocation.Distance(Companion.ActorLocation);
			if (Distance < BestDistance)
			{
				Best = Enemy;
				BestDistance = Distance;
			}
		}
		if (Best != nullptr)
		{
			State.Target = Best;
			State.ApproachSince = Now();
			State.Engaged += 1;
			LogCombat(State, "companion " + ItoLog::PlayerName(Companion) + " engages " + ItoLog::Describe(Best) + " at " + int(BestDistance) + " uu");
		}
		return State.Target;
	}

	// Called while the companion walks toward the target; in reach the approach clock restarts.
	void NoteApproach(bool bInReach)
	{
		UItoCastleCombatState State = UItoCastleCombatState::Get();
		if (State == nullptr || State.Target == nullptr)
			return;
		if (bInReach)
		{
			State.ApproachSince = Now();
			return;
		}
		if (Now() - State.ApproachSince < ApproachLimit)
			return;
		State.Unreachable.Add(State.Target);
		State.UnreachableUntil.Add(Now() + UnreachableFor);
		Drop(State, "not reached within " + int(ApproachLimit) + " s");
	}

	void Release(FString Why)
	{
		UItoCastleCombatState State = UItoCastleCombatState::Get();
		if (State != nullptr)
			Drop(State, Why);
	}

	FString Describe()
	{
		UItoCastleCombatState State = UItoCastleCombatState::Get();
		if (State == nullptr || State.Engaged == 0)
			return "";
		return (State.Target != nullptr ? "fighting " + State.Target.Name.ToString() : "idle") + ", engaged " + State.Engaged + ", defeated " + State.Defeated
			+ (State.LastEvent.IsEmpty() ? "" : ", last: " + State.LastEvent);
	}
}
