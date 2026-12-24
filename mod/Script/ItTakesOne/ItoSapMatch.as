import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoContext;
import ItTakesOne.ItoDamage;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoCoop;
import ItTakesOne.ItoAuthority;
import Cake.Weapons.Sap.SapManager;
import Cake.Weapons.Sap.SapBatch;
import Cake.Weapons.Sap.SapAttachTarget;
import Cake.Weapons.Sap.SapResponseComponent;
import Cake.Weapons.Sap.SapWeaponWielderComponent;
import Cake.Weapons.Sap.SapWeaponAimStatics;
import Cake.Weapons.Sap.SapWeaponSettings;
import Cake.Weapons.Sap.SapCustomAttachComponent;
import Cake.Weapons.Sap.SapAutoAimTargetComponent;
import Cake.Weapons.Match.MatchWielderComponent;
import Cake.Weapons.Match.MatchWeaponActor;
import Cake.Weapons.Match.MatchProjectileActor;
import Cake.Weapons.Match.MatchWeaponStatics;
import Cake.Weapons.Match.MatchWeaponSocketDefinition;
import Cake.Weapons.Match.MatchHitResponseComponent;
import Cake.LevelSpecific.Tree.Wasps.Health.WaspHealthComponent;
import Cake.LevelSpecific.Tree.Wasps.WaspTypes;
import Cake.LevelSpecific.Tree.Wasps.AIShieldWasp;
import Cake.LevelSpecific.Tree.Larvae.Behaviours.LarvaBehaviourComponent;
import Cake.LevelSpecific.Tree.Swarm.SwarmActor;
import Cake.LevelSpecific.Tree.Beetle.Health.BeetleHealthComponent;
import Cake.LevelSpecific.Tree.Beetle.ExplosiveGrate;
import Cake.LevelSpecific.Tree.Boat.TreeBoat;
import Cake.LevelSpecific.Tree.Boat.TreeWaterLarva;
import Cake.LevelSpecific.Tree.BeetleRiding.TreeBeetleRidingBeetle;
import Cake.LevelSpecific.Tree.BeetleRiding.TreeBeetleRidingEnemy;
import Cake.LevelSpecific.Tree.TreePhysics.TreePhysicsComponent;
import Peanuts.Aiming.AutoAimStatics;
import Peanuts.Triggers.PlayerTrigger;
import Vino.PlayerHealth.PlayerHealthStatics;
import Vino.Movement.Components.MovementComponent;

enum EItoSapMatchTask
{
	None,
	Ignite,
	Strike,
	Sap
};

struct FItoSapTarget
{
	AActor Enemy;
	FString Family = "";
	ASapBatch Batch;
	USceneComponent Aim;
	float Mass = 0.f;
	int Neighbors = 0;
	float Score = 0.f;
};

class UItoSapMatchState : UObjectTickable
{
	EItoSapMatchTask Task = EItoSapMatchTask::None;
	EItoAssistMode Mode = EItoAssistMode::Auto;
	AActor Enemy;
	FString Family = "";
	ASapBatch Batch;
	USceneComponent Aim;
	FVector AimPoint;
	float TaskStart = 0.f;
	float ShotAt = -100.f;
	float FlightTime = 0.f;
	int Shots = 0;
	int MissLogged = 0;
	float MassAtStart = 0.f;
	int ConsumedAtStart = 0;
	float HealthAtStart = 0.f;
	float WaitSince = -100.f;
	FString LastResult = "";
	FString LastFailure = "";
	int Ignitions = 0;
	int Strikes = 0;
	int Saps = 0;
	int Failures = 0;
	TMap<FString, float> Backoff;
	TMap<FString, float> SapSeen;
	TMap<FString, float> SapMassSeen;
	TMap<FString, float> HitAt;
	TMap<FString, float> ConsumedAt;
	TMap<FString, float> ConsumedMass;
	TMap<FString, int> ConsumedHits;
	TArray<AActor> Consumers;
	TArray<AActor> Bound;
	TArray<AActor> StickyTargets;
	TArray<AActor> NonStickyTargets;
	AActor Intent;
	float IntentSince = -100.f;
	float LastSapBurst = -100.f;
	float ScanAt = -100.f;
	float DiscoverAt = -100.f;
	FString WaitReason = "";
	float IdleSince = -100.f;
	float RegroupAt = -100.f;
	int RegroupTries = 0;

	UFUNCTION()
	void ItoOnSapConsumed(FSapAttachTarget Where, float Mass)
	{
		AActor Actor = Where.Actor;
		if (Actor == nullptr)
			return;
		const FString Id = System::GetPathName(Actor);
		float Total = 0.f;
		ConsumedMass.Find(Id, Total);
		int Hits = 0;
		ConsumedHits.Find(Id, Hits);
		ConsumedMass.Add(Id, Total + Mass);
		ConsumedHits.Add(Id, Hits + 1);
		ConsumedAt.Add(Id, Time::GetRealTimeSeconds());
		if (!Consumers.Contains(Actor))
			Consumers.Add(Actor);
	}

	// A match consumed by a lantern or grate lights it and uses up its sap.
	UFUNCTION()
	void ItoOnMatchConsumed(AActor Match, UPrimitiveComponent Component, FHitResult HitResult)
	{
		if (Component == nullptr || Component.Owner == nullptr)
			return;
		const FString Id = System::GetPathName(Component.Owner);
		HitAt.Add(Id, Time::GetRealTimeSeconds());
		ConsumedMass.Remove(Id);
		ConsumedHits.Remove(Id);
	}

	UFUNCTION()
	void ItoOnMatchHit(AActor Match, UPrimitiveComponent Component, FHitResult HitResult)
	{
		if (Component != nullptr && Component.Owner != nullptr)
			HitAt.Add(System::GetPathName(Component.Owner), Time::GetRealTimeSeconds());
	}
};

namespace UItoSapMatchState
{
	UItoSapMatchState Get()
	{
		return Cast<UItoSapMatchState>(Game::GetSingleton(UItoSapMatchState::StaticClass()));
	}
};

// Sap and match in The Tree: what the human's weapon starts, the companion's weapon completes, through the original
// projectiles and their own hit events. May homes a match on a sap batch's auto-aim target (the player's own auto-aim
// path) or on the component a lantern, grate or orange ball reacts to; Cody fires sap particles at the target found by the
// sap gun's own aim query.
namespace ItoSapMatch
{
	const float ScanInterval = 0.1f;
	const float DiscoverInterval = 1.f;
	const float MatchRange = 6000.f;
	const float SapRange = 5000.f;
	const float ReadyMass = 2.f;
	// Sap::Batch::MinMass: the smallest batch the game keeps.
	const float LoneMass = 0.8f;
	const float SettleTime = 0.25f;
	const float LoneSettleTime = 0.7f;
	const float ConsumeSettleTime = 0.6f;
	// BP_DarkRoomTorchLight and BP_ExplosiveGrate: SapMaxAmount 10 consumed sap hits.
	const int ConsumeFull = 10;
	const float ShotInterval = 0.4f;
	const float ConfirmMargin = 0.8f;
	const int MaxShots = 3;
	const float TargetBackoff = 4.f;
	const float ShieldWait = 6.f;
	const float FlankDistance = 1400.f;
	const float IntentHold = 0.15f;
	const float SapFireInterval = 0.09f;
	const int MaxSapShots = 8;
	const int MaxConsumeShots = 14;
	const float SapConfirm = 1.5f;
	const float SapCooldown = 0.6f;
	const float ManualReach = 3500.f;
	const float BeetleGroundReach = 450.f;
	const float GrateReach = 600.f;
	const float ChainRadius = 600.f;
	const float ThreatReach = 7000.f;
	const float BoatReach = 2500.f;
	const float AssistDelay = 0.2f;
	const float MatchSpeed = 10000.f;
	const float MechanismReach = 2500.f;
	const float BoatGateReach = 5000.f;
	const float IdleWait = 1.5f;
	const float MechanismRepeat = 6.f;
	const int MaxRegroupTries = 2;
	const FString MatchMechanismFamily = "match mechanism";

	float Now()
	{
		return Time::GetRealTimeSeconds();
	}

	FString Key(UObject Object)
	{
		return Object != nullptr ? System::GetPathName(Object) : "";
	}

	void AddTeam(FName Team, FString Family, TArray<AActor>& OutEnemies, TArray<FString>& OutFamilies)
	{
		UHazeAITeam Members = HazeAIBlueprintHelper::GetTeam(Team);
		if (Members == nullptr)
			return;
		for (AHazeActor Member : Members.GetMembers())
		{
			// The beetle the players ride is theirs, never a target.
			if (Member == nullptr || Member.IsActorDisabled() || !IsAlive(Member) || Cast<ATreeBeetleRidingBeetle>(Member) != nullptr)
				continue;
			OutEnemies.Add(Member);
			OutFamilies.Add(Family);
		}
	}

	void AddClass(UClass Class, FString Family, TArray<AActor>& OutEnemies, TArray<FString>& OutFamilies)
	{
		TArray<AActor> Found;
		Gameplay::GetAllActorsOfClass(Class, Found);
		for (AActor Actor : Found)
		{
			if (IsThreat(Actor))
			{
				OutEnemies.Add(Actor);
				OutFamilies.Add(Family);
			}
		}
	}

	// Every live enemy of The Tree that sap and matches hurt: the game's own AI teams plus the orange water larvae of the
	// boat ride and the wasps of the beetle ride, which belong to no team.
	void Enemies(TArray<AActor>& OutEnemies, TArray<FString>& OutFamilies)
	{
		AddTeam(Wasp::TeamName, "wasp", OutEnemies, OutFamilies);
		AddTeam(n"LarvaTeam", "larva", OutEnemies, OutFamilies);
		AddTeam(n"SwarmTeam", "swarm", OutEnemies, OutFamilies);
		AddTeam(n"BeetleTeam", "beetle", OutEnemies, OutFamilies);
		AddTeam(n"Queen", "Queen", OutEnemies, OutFamilies);
		AddClass(ATreeWaterLarva::StaticClass(), "orange ball", OutEnemies, OutFamilies);
		AddClass(ATreeBeetleRidingEnemy::StaticClass(), "ride wasp", OutEnemies, OutFamilies);
	}

	bool IsThreat(AActor Actor)
	{
		if (!System::IsValid(Actor))
			return false;
		AHazeActor Haze = Cast<AHazeActor>(Actor);
		if (Haze != nullptr && Haze.IsActorDisabled())
			return false;
		ATreeWaterLarva Ball = Cast<ATreeWaterLarva>(Actor);
		if (Ball != nullptr)
			return Ball.bCanMove && !Ball.bHasExploded;
		return true;
	}

	bool IsAlive(AActor Enemy)
	{
		if (!System::IsValid(Enemy))
			return false;
		UWaspHealthComponent Wasp = UWaspHealthComponent::Get(Enemy);
		if (Wasp != nullptr)
			return !Wasp.bIsDead;
		ULarvaBehaviourComponent Larva = ULarvaBehaviourComponent::Get(Enemy);
		if (Larva != nullptr)
			return !Larva.bIsDead;
		UBeetleHealthComponent Beetle = UBeetleHealthComponent::Get(Enemy);
		if (Beetle != nullptr)
			return Beetle.RemainingHealth > 0.f;
		ASwarmActor Swarm = Cast<ASwarmActor>(Enemy);
		if (Swarm != nullptr)
			return !Swarm.bInvulnerable;
		ATreeWaterLarva Ball = Cast<ATreeWaterLarva>(Enemy);
		if (Ball != nullptr)
			return !Ball.bHasExploded;
		return true;
	}

	// Why a target is gone: defeated by the players, unloaded by streaming, or switched off by the level.
	FString Gone(UItoSapMatchState State, AActor Target)
	{
		if (!System::IsValid(Target))
			return WasHitSince(State, Target, State.ShotAt) ? "defeated" : "unloaded";
		AHazeActor Haze = Cast<AHazeActor>(Target);
		const bool bDisabled = Haze != nullptr && Haze.IsActorDisabled();
		if (!IsAlive(Target) || (bDisabled && WasHitSince(State, Target, State.ShotAt)))
			return "defeated";
		return bDisabled ? "disabled by the level" : "";
	}

	bool WasHitSince(UItoSapMatchState State, AActor Target, float Since)
	{
		float At = -100.f;
		return State.HitAt.Find(Key(Target), At) && At >= Since;
	}

	float Health(AActor Enemy)
	{
		UWaspHealthComponent Wasp = UWaspHealthComponent::Get(Enemy);
		if (Wasp != nullptr)
			return Wasp.HitPoints;
		UBeetleHealthComponent Beetle = UBeetleHealthComponent::Get(Enemy);
		if (Beetle != nullptr)
			return Beetle.RemainingHealth;
		return 0.f;
	}

	FString FamilyOf(AActor Actor)
	{
		TArray<AActor> Found;
		TArray<FString> Kinds;
		Enemies(Found, Kinds);
		const int Index = Found.FindIndex(Actor);
		return Index >= 0 ? Kinds[Index] : "";
	}

	bool IsIgnitable(ASapBatch Batch)
	{
		return Batch != nullptr && Batch.bIsEnabled && !Batch.bIsIgnited && !Batch.bWantsToExplode && !Batch.bHasExploded;
	}

	float MassOn(AActor Enemy)
	{
		UWaspHealthComponent Wasp = UWaspHealthComponent::Get(Enemy);
		if (Wasp != nullptr)
			return Wasp.SapMass;
		USapManager Manager = GetSapManager();
		if (Manager == nullptr || Enemy == nullptr)
			return 0.f;
		float Mass = 0.f;
		for (ASapBatch Batch : Manager.BatchPool)
		{
			if (IsIgnitable(Batch) && Batch.Target.Actor == Enemy)
				Mass += Batch.Mass;
		}
		return Mass;
	}

	// The beetle takes no sap; a batch on the ground under it, within the reach of its own ground-explosion test, counts.
	bool IsUnderBeetle(ASapBatch Batch, AActor Beetle)
	{
		const FVector Delta = Beetle.ActorLocation - Batch.ActorLocation;
		return Delta.Z >= -50.f && FVector(Delta.X, Delta.Y, 0.f).Size() <= BeetleGroundReach;
	}

	// How long the mass on this enemy has stayed the same: the human is still spraying while it grows.
	float Settled(UItoSapMatchState State, AActor Enemy, float Mass)
	{
		const FString Id = Key(Enemy);
		float Seen = 0.f;
		float Since = Now();
		if (State.SapMassSeen.Find(Id, Seen) && FMath::IsNearlyEqual(Seen, Mass, 0.05f))
			State.SapSeen.Find(Id, Since);
		else
		{
			State.SapMassSeen.Add(Id, Mass);
			State.SapSeen.Add(Id, Since);
		}
		return Now() - Since;
	}

	bool InBackoff(UItoSapMatchState State, AActor Enemy)
	{
		float Until = 0.f;
		return State.Backoff.Find(Key(Enemy), Until) && Now() < Until;
	}

	// ------------------------------------------------------------------ mechanisms

	// Components tagged TreeProjectileConsume swallow sap and matches whole (SapManager, MatchProjectileActor): the
	// lanterns and the beetle arena grates. Their only use for sap is to be lit.
	UPrimitiveComponent ConsumeComponent(AActor Actor)
	{
		if (Actor == nullptr)
			return nullptr;
		TArray<UPrimitiveComponent> Parts;
		Actor.GetComponentsByClass(Parts);
		for (UPrimitiveComponent Part : Parts)
		{
			if (Part != nullptr && Part.HasTag(n"TreeProjectileConsume"))
				return Part;
		}
		return nullptr;
	}

	// Lanterns, grates and sap ovens: tagged parts or both consume events bound. The boat's water landscape is never one.
	bool IsConsumer(AActor Actor)
	{
		USapResponseComponent Sap = Actor != nullptr && Cast<ALandscape>(Actor) == nullptr ? USapResponseComponent::Get(Actor) : nullptr;
		UMatchHitResponseComponent Match = Sap != nullptr ? UMatchHitResponseComponent::Get(Actor) : nullptr;
		if (Match == nullptr)
			return false;
		return ConsumeComponent(Actor) != nullptr || (Sap.OnSapConsumed.IsBound() && Match.OnConsumed.IsBound());
	}

	// Sap that carries weight (tree physics, platforms that sink or tilt with mass) is never lit automatically.
	bool IsWeight(AActor Actor)
	{
		if (Actor == nullptr)
			return false;
		if (UTreePhysicsComponent::Get(Actor) != nullptr)
			return true;
		USapResponseComponent Response = USapResponseComponent::Get(Actor);
		return Response != nullptr && (Response.OnMassAdded.IsBound() || Response.OnMassRemoved.IsBound());
	}

	// A mechanism that reacts to its sap exploding (explosive door, destructible obstacle) and not to its weight.
	bool IsExplosive(AActor Actor)
	{
		USapResponseComponent Response = Actor != nullptr ? USapResponseComponent::Get(Actor) : nullptr;
		if (Response == nullptr || IsWeight(Actor))
			return false;
		return Response.OnSapExploded.IsBound() || Response.OnSapExplodedProximity.IsBound();
	}

	FString MechanismKind(AActor Actor)
	{
		if (Cast<AExplosiveGrate>(Actor) != nullptr)
			return "explosive grate";
		if (IsConsumer(Actor))
			return "lantern";
		if (IsWeight(Actor))
			return "sap weight";
		if (IsExplosive(Actor))
			return "explosive mechanism";
		return "sap mechanism";
	}

	void Track(UItoSapMatchState State, AActor Actor)
	{
		if (Actor == nullptr || State.Bound.Contains(Actor) || !IsConsumer(Actor))
			return;
		State.Bound.Add(Actor);
		State.ConsumedHits.Remove(Key(Actor));
		State.ConsumedMass.Remove(Key(Actor));
		State.ConsumedAt.Remove(Key(Actor));
		USapResponseComponent::Get(Actor).OnSapConsumed.AddUFunction(State, n"ItoOnSapConsumed");
		UMatchHitResponseComponent::Get(Actor).OnConsumed.AddUFunction(State, n"ItoOnMatchConsumed");
		ItoLog::Info("SapMatch", MechanismKind(Actor) + " " + ItoLog::Describe(Actor) + " watched for sap and matches");
	}

	void WatchStrikeHits(UItoSapMatchState State, AActor Actor)
	{
		UMatchHitResponseComponent Response = Actor != nullptr ? UMatchHitResponseComponent::Get(Actor) : nullptr;
		if (Response == nullptr || State.StickyTargets.Contains(Actor))
			return;
		State.StickyTargets.Add(Actor);
		Response.OnStickyHit.AddUFunction(State, n"ItoOnMatchHit");
	}

	void PruneTargets(TArray<AActor>& Targets)
	{
		for (int Index = Targets.Num() - 1; Index >= 0; --Index)
		{
			if (Targets[Index] == nullptr || Targets[Index].IsActorBeingDestroyed())
				Targets.RemoveAt(Index);
		}
	}

	// The grates and whatever the human Cody aims his sap at: consumed sap is only seen through the response events.
	void Discover(UItoSapMatchState State, AHazePlayerCharacter Human)
	{
		USapWeaponWielderComponent Wielder = Human != nullptr ? USapWeaponWielderComponent::Get(Human) : nullptr;
		if (Wielder != nullptr && Wielder.AimTarget.Component != nullptr)
			Track(State, Wielder.AimTarget.Actor);
		if (Now() - State.DiscoverAt < DiscoverInterval)
			return;
		State.DiscoverAt = Now();
		PruneTargets(State.Bound);
		PruneTargets(State.StickyTargets);
		PruneTargets(State.NonStickyTargets);
		PruneTargets(State.Consumers);
		TArray<AActor> Grates;
		Gameplay::GetAllActorsOfClass(AExplosiveGrate::StaticClass(), Grates);
		for (AActor Grate : Grates)
			Track(State, Grate);
	}

	int ConsumedHits(UItoSapMatchState State, AActor Actor)
	{
		int Hits = 0;
		State.ConsumedHits.Find(Key(Actor), Hits);
		return Hits;
	}

	float ConsumedQuiet(UItoSapMatchState State, AActor Actor)
	{
		float At = -100.f;
		State.ConsumedAt.Find(Key(Actor), At);
		return Now() - At;
	}

	AActor BeetleBoss()
	{
		UHazeAITeam Team = HazeAIBlueprintHelper::GetTeam(n"BeetleTeam");
		if (Team == nullptr)
			return nullptr;
		for (AHazeActor Member : Team.GetMembers())
		{
			if (Member != nullptr && !Member.IsActorDisabled() && UBeetleHealthComponent::Get(Member) != nullptr && IsAlive(Member))
				return Member;
		}
		return nullptr;
	}

	// The grate's blast reaches what stands over it for half a second; it is lit when the boss will be there.
	bool BossOverGrate(AActor Grate, float FlightTime, FString& OutWhy)
	{
		AActor Boss = BeetleBoss();
		if (Boss == nullptr)
		{
			OutWhy = "no beetle boss in the arena";
			return false;
		}
		float Reach = GrateReach;
		TArray<UPrimitiveComponent> Parts;
		Grate.GetComponentsByClass(Parts);
		for (UPrimitiveComponent Part : Parts)
		{
			if (Part != nullptr && Part.GetName() == "ExpolsionReachCollision")
				Reach = FMath::Max(Part.WorldScale.X, Part.WorldScale.Y) * 50.f;
		}
		const FVector Ahead = Boss.ActorLocation + Boss.GetActorVelocity() * FlightTime;
		const float Distance = FVector(Ahead.X - Grate.ActorLocation.X, Ahead.Y - Grate.ActorLocation.Y, 0.f).Size();
		OutWhy = "beetle boss " + int(Distance) + " uu from the grate (reach " + int(Reach) + ")";
		return Distance <= Reach;
	}

	// ------------------------------------------------------------------ match mechanisms

	// BPC_TreePhysics and BP_SplinePhysics live in Blueprints: their actor names are the only script-visible mark.
	bool IsNamedMatchMechanism(AActor Actor, FString Only)
	{
		const FString Name = Actor.Name.ToString();
		if (!Only.IsEmpty())
			return Name.Contains(Only);
		return Name.Contains("Spinner") || Name.Contains("RotatingWall") || Name.Contains("PotLidLift")
			|| Name.Contains("SapLiftCart") || Name.Contains("SplinePhysics");
	}

	// A part that May's match moves by itself (rocket spinner, water gate, lift): no enemy, no consumer, no sap to light.
	bool IsMatchMechanism(AActor Actor)
	{
		if (!System::IsValid(Actor) || Cast<ALandscape>(Actor) != nullptr || Cast<ASapBatch>(Actor) != nullptr || Cast<AHazePlayerCharacter>(Actor) != nullptr)
			return false;
		UMatchHitResponseComponent Response = UMatchHitResponseComponent::Get(Actor);
		if (Response == nullptr || IsConsumer(Actor) || MassOn(Actor) > 0.f || !FamilyOf(Actor).IsEmpty())
			return false;
		return Response.OnStickyHit.IsBound() || Response.OnNonStickyHit.IsBound() || Response.OnOverlap.IsBound() || IsNamedMatchMechanism(Actor, "");
	}

	// bAny: the human asked, so any match mechanism counts; otherwise only the named spinners, gates and lifts (Only narrows them).
	AActor NearestMatchMechanism(UItoSapMatchState State, AHazePlayerCharacter Human, FVector Center, float Reach, bool bAny, FString Only)
	{
		TArray<EObjectTypeQuery> Types;
		Types.Add(EObjectTypeQuery::WorldDynamic);
		Types.Add(EObjectTypeQuery::WorldStatic);
		TArray<AActor> Ignore;
		Ignore.Add(Human);
		Ignore.Add(Human.OtherPlayer);
		TArray<AActor> Found;
		System::SphereOverlapActors(Center, Reach, Types, AActor::StaticClass(), Ignore, Found);
		AActor Best;
		float BestDistance = BIG_NUMBER;
		for (AActor Actor : Found)
		{
			if (Actor == nullptr || InBackoff(State, Actor) || (!bAny && !IsNamedMatchMechanism(Actor, Only)))
				continue;
			const float Distance = Actor.ActorLocation.Distance(Center);
			if (Distance >= BestDistance || !IsMatchMechanism(Actor))
				continue;
			BestDistance = Distance;
			Best = Actor;
		}
		return Best;
	}

	bool MatchMechanismTarget(AActor Actor, UPrimitiveComponent Seen, FItoSapTarget& OutTarget)
	{
		UPrimitiveComponent Aim = StrikeComponent(Actor);
		if (Seen != nullptr && (Aim == nullptr || !Aim.HasTag(n"MatchStickable")))
			Aim = Seen;
		if (Aim == nullptr)
			return false;
		OutTarget.Enemy = Actor;
		OutTarget.Family = MatchMechanismFamily;
		OutTarget.Batch = nullptr;
		OutTarget.Aim = Aim;
		OutTarget.Mass = 0.f;
		return true;
	}

	// A human Cody cannot fire matches: on the boat the water gates ahead open for him, on foot the spinner or lift he
	// waits beside moves for him.
	bool BestMatchMechanism(UItoSapMatchState State, AHazePlayerCharacter Human, AHazePlayerCharacter Companion, FItoSapTarget& OutTarget, FString& OutWhy)
	{
		AActor Boat = NearestBoat(Human.ActorLocation, BoatReach);
		AActor Found;
		if (Boat != nullptr)
		{
			Found = NearestMatchMechanism(State, Human, Boat.ActorLocation, BoatGateReach, false, "WaterGate_Spinner");
			OutWhy = "the boat nears the water gate";
		}
		else if (Now() - State.IdleSince >= IdleWait)
		{
			Found = NearestMatchMechanism(State, Human, Human.ActorLocation, MechanismReach, false, "");
			OutWhy = "the human Cody waits beside it";
		}
		if (Found == nullptr || Companion.ActorLocation.Distance(Found.ActorLocation) > MatchRange)
			return false;
		return MatchMechanismTarget(Found, nullptr, OutTarget);
	}

	void WatchAnyHit(UItoSapMatchState State, AActor Actor)
	{
		UMatchHitResponseComponent Response = Actor != nullptr ? UMatchHitResponseComponent::Get(Actor) : nullptr;
		if (Response == nullptr || State.NonStickyTargets.Contains(Actor))
			return;
		State.NonStickyTargets.Add(Actor);
		Response.OnNonStickyHit.AddUFunction(State, n"ItoOnMatchHit");
	}

	// ------------------------------------------------------------------ checkpoint

	// The bottle-room save point (WaspsNest_BP: PlayersInBottleTrigger >= 2) counts both players inside its trigger, so the
	// companion is put beside the human there and its own overlap is counted.
	void RegroupAtProgressPoint(UItoSapMatchState State, AHazePlayerCharacter Human)
	{
		State.RegroupAt = Now();
		TArray<AActor> Triggers;
		Gameplay::GetAllActorsOfClass(APlayerTrigger::StaticClass(), Triggers);
		for (AActor Trigger : Triggers)
		{
			if (Trigger == nullptr || !Trigger.Name.ToString().Contains("ProgressPoint_Bottles"))
				continue;
			if (!Trigger.IsOverlappingActor(Human))
			{
				State.RegroupTries = 0;
				continue;
			}
			AHazePlayerCharacter Companion = ItoCoop::CompanionPartFor(Trigger, Human, "CheckpointRegroup", "the save point waits for both players inside it");
			if (Companion == nullptr || Trigger.IsOverlappingActor(Companion) || Companion.GetAttachParentActor() != nullptr || State.RegroupTries >= MaxRegroupTries
				|| State.Task != EItoSapMatchTask::None)
				return;
			UHazeMovementComponent Movement = UHazeMovementComponent::Get(Human);
			if (Movement == nullptr || !Movement.IsGrounded())
				return;
			State.RegroupTries += 1;
			// Never the human's own spot: a distance tie makes native closest-player lookups return null.
			const FVector Spot = Human.ActorLocation + (State.RegroupTries == 1 ? Human.ActorForwardVector * -150.f : Human.ActorRightVector * 60.f);
			TArray<AActor> Ignore;
			Ignore.Add(Human);
			Ignore.Add(Companion);
			FHitResult Floor;
			System::LineTraceSingle(Spot + FVector(0.f, 0.f, 150.f), Spot - FVector(0.f, 0.f, 400.f), ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Floor, true);
			FString Refusal;
			if (!Floor.bBlockingHit || !ItoAuthority::AllowsCompanionAt("Sap and match regroup", Spot, Refusal))
				return;
			const FVector From = Companion.ActorLocation;
			Companion.TeleportActor(Spot, FRotator(0.f, Human.ActorRotation.Yaw, 0.f));
			UHazeMovementComponent CompanionMovement = UHazeMovementComponent::Get(Companion);
			if (CompanionMovement != nullptr)
				CompanionMovement.StopMovement();
			Companion.CleanupCurrentMovementTrail();
			ItoLog::MarkTeleport(Companion);
			ItoLog::Info("SapMatch", "checkpoint regroup: companion moved from " + ItoLog::Location(From) + " to " + ItoLog::Location(Spot) + " inside "
				+ ItoLog::Describe(Trigger) + " (try " + State.RegroupTries + ")");
			return;
		}
	}

	// ------------------------------------------------------------------ players

	bool IsRideVehicle(AActor Actor)
	{
		return Cast<ATreeBeetleRidingBeetle>(Actor) != nullptr || Cast<ATreeBoat>(Actor) != nullptr;
	}

	AActor NearestBoat(FVector Location, float Reach)
	{
		TArray<AActor> Boats;
		Gameplay::GetAllActorsOfClass(ATreeBoat::StaticClass(), Boats);
		AActor Best;
		float BestDistance = Reach;
		for (AActor Boat : Boats)
		{
			ATreeBoat TreeBoat = Cast<ATreeBoat>(Boat);
			if (TreeBoat == nullptr || !TreeBoat.bIsActivated)
				continue;
			const float Distance = Boat.ActorLocation.Distance(Location);
			if (Distance < BestDistance)
			{
				BestDistance = Distance;
				Best = Boat;
			}
		}
		return Best;
	}

	// Riding the beetle or on the boat the companion keeps its seat: it aims and fires, it never walks.
	bool CanReposition(AHazePlayerCharacter Companion)
	{
		return Companion.GetAttachParentActor() == nullptr && NearestBoat(Companion.ActorLocation, BoatReach) == nullptr;
	}

	FString Blocked(AHazePlayerCharacter Human, AHazePlayerCharacter Companion)
	{
		if (Human == nullptr || Companion == nullptr)
			return "no companion";
		if (Game::IsInLoadingScreen())
			return "loading screen";
		if (Gameplay::IsGamePaused())
			return "paused or a menu is open";
		if (Human.bIsControlledByCutscene || Companion.bIsControlledByCutscene || Human.GetActiveLevelSequenceActor() != nullptr)
			return "a cutscene controls the players";
		if (IsPlayerDead(Human) || IsPlayerDead(Companion))
			return "a player is dead or respawning";
		AActor Seat = Companion.GetAttachParentActor();
		if (Seat != nullptr && !IsRideVehicle(Seat))
			return "the companion is attached to " + ItoLog::Describe(Seat);
		return "";
	}

	FString Weapons(AHazePlayerCharacter Companion)
	{
		if (Companion.IsMay())
		{
			UMatchWielderComponent Wielder = UMatchWielderComponent::Get(Companion);
			return Wielder != nullptr && Wielder.HasMatchWeapon() ? "" : "companion May has no match weapon";
		}
		USapWeaponWielderComponent Sap = USapWeaponWielderComponent::Get(Companion);
		return Sap != nullptr && Sap.Weapon != nullptr ? "" : "companion Cody has no sap gun";
	}

	// The shield wasp's own rule: its shield blocks sap from Cody and matches from May in front of it, unless it recovers.
	bool ShieldAllows(AActor Enemy, bool bMatch)
	{
		AAIShieldWasp Shield = Cast<AAIShieldWasp>(Enemy);
		if (Shield == nullptr)
			return true;
		return bMatch ? Shield.IsMatchable() : Shield.IsSappable();
	}

	// ------------------------------------------------------------------ target choice

	// Ignition candidates: sapped enemies whose sap the human stopped adding to, nearest and chain-rich first, and sap the
	// human put on explosive mechanisms.
	bool BestIgnition(UItoSapMatchState State, AHazePlayerCharacter Human, AHazePlayerCharacter Companion, bool bManual, FItoSapTarget& OutTarget)
	{
		USapManager Manager = GetSapManager();
		if (Manager == nullptr)
			return false;
		TArray<AActor> Found;
		TArray<FString> Kinds;
		Enemies(Found, Kinds);
		TArray<FItoSapTarget> Candidates;
		for (ASapBatch Batch : Manager.BatchPool)
		{
			if (!IsIgnitable(Batch))
				continue;
			AActor Owner = Batch.Target.Actor;
			int Index = Owner != nullptr ? Found.FindIndex(Owner) : -1;
			if (Index < 0)
			{
				for (int Beetle = 0; Beetle < Found.Num(); ++Beetle)
				{
					if (Kinds[Beetle] == "beetle" && IsUnderBeetle(Batch, Found[Beetle]))
						Index = Beetle;
				}
			}
			FItoSapTarget Candidate;
			if (Index >= 0)
			{
				Candidate.Enemy = Found[Index];
				Candidate.Family = Kinds[Index];
				Candidate.Mass = Kinds[Index] == "beetle" ? Batch.Mass : MassOn(Found[Index]);
			}
			else if (Owner != nullptr && IsExplosive(Owner))
			{
				Candidate.Enemy = Owner;
				Candidate.Family = MechanismKind(Owner);
				Candidate.Mass = Batch.Mass;
			}
			else
				continue;
			if (InBackoff(State, Candidate.Enemy) || Companion.ActorLocation.Distance(Batch.ActorLocation) > MatchRange)
				continue;
			if (!ShieldAllows(Candidate.Enemy, true) && !bManual)
				continue;
			Candidate.Batch = Batch;
			const float Quiet = Settled(State, Candidate.Enemy, Candidate.Mass);
			if (!bManual && !(Candidate.Mass >= ReadyMass && Quiet >= SettleTime) && !(Candidate.Mass >= LoneMass && Quiet >= LoneSettleTime))
				continue;
			Candidates.Add(Candidate);
		}
		if (Candidates.Num() == 0)
			return false;
		float Best = -BIG_NUMBER;
		for (int Index = 0; Index < Candidates.Num(); ++Index)
		{
			FItoSapTarget Candidate = Candidates[Index];
			for (int Other = 0; Other < Candidates.Num(); ++Other)
			{
				if (Candidates[Other].Enemy != Candidate.Enemy && Candidates[Other].Batch.ActorLocation.Distance(Candidate.Batch.ActorLocation) <= ChainRadius)
					Candidate.Neighbors += 1;
			}
			// A batch whose blast reaches other sapped enemies starts a chain: worth more than a nearer lone one.
			Candidate.Score = Candidate.Neighbors * 1500.f + Candidate.Mass * 100.f - Human.ActorLocation.Distance(Candidate.Batch.ActorLocation) * 0.5f;
			if (Candidate.Score > Best)
			{
				Best = Candidate.Score;
				OutTarget = Candidate;
			}
		}
		return true;
	}

	// Orange balls and beetle-ride wasps die from one match: the one closest to the boat, the beetle or the human first.
	bool BestThreat(UItoSapMatchState State, AHazePlayerCharacter Human, AHazePlayerCharacter Companion, FItoSapTarget& OutTarget)
	{
		TArray<AActor> Found;
		TArray<FString> Kinds;
		Enemies(Found, Kinds);
		AActor Guarded = Human.GetAttachParentActor();
		if (Guarded == nullptr)
			Guarded = NearestBoat(Human.ActorLocation, BoatReach);
		const FVector Center = Guarded != nullptr ? Guarded.ActorLocation : Human.ActorLocation;
		float Best = ThreatReach;
		for (int Index = 0; Index < Found.Num(); ++Index)
		{
			if ((Kinds[Index] != "orange ball" && Kinds[Index] != "ride wasp") || InBackoff(State, Found[Index]))
				continue;
			const float Distance = Found[Index].ActorLocation.Distance(Center);
			if (Distance >= Best || Companion.ActorLocation.Distance(Found[Index].ActorLocation) > MatchRange)
				continue;
			Best = Distance;
			OutTarget.Enemy = Found[Index];
			OutTarget.Family = Kinds[Index];
			OutTarget.Batch = nullptr;
			OutTarget.Aim = StrikeComponent(Found[Index]);
			OutTarget.Mass = MassOn(Found[Index]);
			OutTarget.Score = -Distance;
		}
		return OutTarget.Enemy != nullptr;
	}

	// Lanterns the human filled and stopped filling; grates once the boss will stand on them.
	bool BestConsumer(UItoSapMatchState State, AHazePlayerCharacter Companion, bool bManual, FItoSapTarget& OutTarget, FString& OutWait)
	{
		float Best = MatchRange;
		for (AActor Actor : State.Consumers)
		{
			if (!System::IsValid(Actor) || ConsumedHits(State, Actor) <= 0 || InBackoff(State, Actor))
				continue;
			if (!bManual && ConsumedQuiet(State, Actor) < ConsumeSettleTime)
			{
				OutWait = "the human is still filling " + ItoLog::Describe(Actor);
				continue;
			}
			const float Distance = Companion.ActorLocation.Distance(Actor.ActorLocation);
			if (Distance >= Best)
				continue;
			FString Why = "";
			if (!bManual && Cast<AExplosiveGrate>(Actor) != nullptr && !BossOverGrate(Actor, Distance / MatchSpeed, Why))
			{
				OutWait = "grate " + Actor.Name.ToString() + " holds sap; " + Why;
				continue;
			}
			Best = Distance;
			OutTarget.Enemy = Actor;
			OutTarget.Family = MechanismKind(Actor);
			OutTarget.Batch = nullptr;
			OutTarget.Aim = StrikeComponent(Actor);
			OutTarget.Mass = ConsumedHits(State, Actor);
		}
		return OutTarget.Enemy != nullptr;
	}

	UPrimitiveComponent StrikeComponent(AActor Actor)
	{
		ATreeWaterLarva Ball = Cast<ATreeWaterLarva>(Actor);
		if (Ball != nullptr)
			return Ball.Collision;
		UPrimitiveComponent Consume = ConsumeComponent(Actor);
		if (Consume != nullptr)
			return Consume;
		TArray<UPrimitiveComponent> Parts;
		Actor.GetComponentsByClass(Parts);
		for (UPrimitiveComponent Part : Parts)
		{
			if (Part != nullptr && Part.HasTag(n"MatchStickable"))
				return Part;
		}
		return Cast<UPrimitiveComponent>(Actor.RootComponent);
	}

	// The enemy or lantern the human May aims her crossbow at, when it still needs sap.
	AActor AimedTarget(AHazePlayerCharacter Human, FString& OutFamily, FVector& OutPoint)
	{
		UMatchWielderComponent Wielder = UMatchWielderComponent::Get(Human);
		if (Wielder == nullptr || !Wielder.bAiming || Wielder.TargetData.Component == nullptr)
			return nullptr;
		AActor Aimed = Wielder.TargetData.Component.Owner;
		if (Cast<ASapBatch>(Aimed) != nullptr)
			return nullptr;
		OutFamily = FamilyOf(Aimed);
		if (OutFamily.IsEmpty() && (IsConsumer(Aimed) || IsExplosive(Aimed)))
			OutFamily = MechanismKind(Aimed);
		if (OutFamily.IsEmpty())
			return nullptr;
		OutPoint = Wielder.TargetData.GetTargetLocation();
		return Aimed;
	}

	FString Context(AHazePlayerCharacter Human)
	{
		if (Human == nullptr || GetSapManager() == nullptr)
			return "";
		UItoSapMatchState State = UItoSapMatchState::Get();
		TArray<FString> Parts;
		AActor Seat = Human.GetAttachParentActor();
		if (Cast<ATreeBeetleRidingBeetle>(Seat) != nullptr)
			Parts.Add("riding the beetle mount " + ItoLog::Describe(Seat));
		AActor Boat = NearestBoat(Human.ActorLocation, BoatReach);
		if (Boat != nullptr)
			Parts.Add("on the boat " + ItoLog::Describe(Boat));
		TArray<AActor> Found;
		TArray<FString> Kinds;
		Enemies(Found, Kinds);
		int Balls = 0;
		int RideWasps = 0;
		for (FString Kind : Kinds)
		{
			Balls += Kind == "orange ball" ? 1 : 0;
			RideWasps += Kind == "ride wasp" ? 1 : 0;
		}
		if (Balls > 0)
			Parts.Add("" + Balls + " orange ball(s) active");
		if (RideWasps > 0)
			Parts.Add("" + RideWasps + " beetle-ride wasp(s)");
		AActor Boss = BeetleBoss();
		if (Boss != nullptr)
			Parts.Add("beetle boss " + Boss.Name.ToString() + " health " + ItoDamage::Describe(Health(Boss)));
		if (State != nullptr)
		{
			for (AActor Actor : State.Consumers)
			{
				if (System::IsValid(Actor) && ConsumedHits(State, Actor) > 0)
					Parts.Add(MechanismKind(Actor) + " " + Actor.Name.ToString() + " holds " + ConsumedHits(State, Actor) + " sap hit(s)");
			}
		}
		FString Text = "";
		for (FString Part : Parts)
			Text += (Text.IsEmpty() ? "" : "; ") + Part;
		return Text;
	}

	void Telemetry(UItoSapMatchState State, FString Text, bool bFailure)
	{
		if (bFailure)
		{
			State.LastFailure = Text;
			State.Failures += 1;
			ItoLog::Warning("SapMatch", Text);
		}
		else
			ItoLog::Info("SapMatch", Text);
		ItoContext::SetCombat(Describe(), Text);
	}

	FString Describe()
	{
		UItoSapMatchState State = UItoSapMatchState::Get();
		if (State == nullptr)
			return "";
		FString Text = "idle";
		if (State.Task == EItoSapMatchTask::Ignite)
			Text = "May ignites ";
		else if (State.Task == EItoSapMatchTask::Strike)
			Text = "May shoots ";
		else if (State.Task == EItoSapMatchTask::Sap)
			Text = "Cody saps ";
		if (State.Task != EItoSapMatchTask::None)
			Text += State.Family + " " + ItoLog::Describe(State.Enemy) + " (shot " + State.Shots + ")";
		Text += "; " + State.Ignitions + " ignition(s), " + State.Strikes + " strike(s), " + State.Saps + " sap burst(s), " + State.Failures + " failure(s)";
		if (!State.WaitReason.IsEmpty())
			Text += "; waiting: " + State.WaitReason;
		return Text;
	}

	FString Report()
	{
		UItoSapMatchState State = UItoSapMatchState::Get();
		if (State == nullptr)
			return "";
		return Describe() + (State.LastResult.IsEmpty() ? "" : "; last result: " + State.LastResult) + (State.LastFailure.IsEmpty() ? "" : "; last failure: "
			+ State.LastFailure) + "; " + ItoDamage::Summary();
	}
}

// On the solo human: completes the human's sap or match with the companion's weapon. Automatic Companion off leaves it to
// Assist Puzzle (LB + View); the cheats are separate and keep working.
class UItoSapMatchCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::GamePlay;
	default TickGroupOrder = 120;

	AHazePlayerCharacter Player;
	int HandledAssist = 0;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkActivation ShouldActivate() const
	{
		if (!ItoSolo::IsHuman(Player) || GetSapManager() == nullptr)
			return EHazeNetworkActivation::DontActivate;
		return EHazeNetworkActivation::ActivateLocal;
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkDeactivation ShouldDeactivate() const
	{
		if (!ItoSolo::IsHuman(Player) || GetSapManager() == nullptr)
			return EHazeNetworkDeactivation::DeactivateLocal;
		return EHazeNetworkDeactivation::DontDeactivate;
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		UItoSapMatchState State = UItoSapMatchState::Get();
		if (State != nullptr && State.Task != EItoSapMatchTask::None)
			Finish(State, "cancelled: the human changed, the level unloaded or the solo session ended", true);
	}

	AHazePlayerCharacter Companion() const
	{
		return Player.OtherPlayer;
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UItoSapMatchState State = UItoSapMatchState::Get();
		if (State == nullptr)
			return;
		if (Player.IsCody())
			ItoSapMatch::Discover(State, Player);
		const int Request = ItoAssist::PendingAssist();
		if (Request != 0 && Request != HandledAssist && ItoAssist::AssistAge() >= ItoSapMatch::AssistDelay)
		{
			HandledAssist = Request;
			AssistPuzzle(State);
		}
		if (ItoSapMatch::Now() - State.RegroupAt >= ItoSapMatch::DiscoverInterval)
			ItoSapMatch::RegroupAtProgressPoint(State, Player);
		const FString Why = ItoSapMatch::Blocked(Player, Companion());
		if (State.Task != EItoSapMatchTask::None)
		{
			ItoCoopTask::Adopt(State.Enemy, "exposes a sap or match target", "a verified impact or ignition");
			if (!Why.IsEmpty())
				Finish(State, "cancelled: " + Why, true);
			else
				UpdateTask(State);
			return;
		}
		if (!Why.IsEmpty() || ItoSapMatch::Now() - State.ScanAt < ItoSapMatch::ScanInterval)
			return;
		State.ScanAt = ItoSapMatch::Now();
		if (!ItoConfig::IsOn(ItoConfig::AutoCompanion) || ItoAssist::IsBusy() || !ItoSapMatch::Weapons(Companion()).IsEmpty())
			return;
		if (Player.IsCody())
			WatchCody(State);
		else
			WatchMayAim(State);
	}

	// ------------------------------------------------------------------ the human Cody saps, May ignites

	void WatchCody(UItoSapMatchState State)
	{
		if (Player.GetActorVelocity().Size() > 50.f)
			State.IdleSince = ItoSapMatch::Now();
		FItoSapTarget Target;
		if (ItoSapMatch::BestThreat(State, Player, Companion(), Target))
		{
			if (ItoSolo::ShouldAdapt(Target.Enemy, "SapMatch"))
				StartStrike(State, Target, EItoAssistMode::Auto, Target.Family + " threatens the players");
			return;
		}
		FItoSapTarget Sapped;
		if (ItoSapMatch::BestIgnition(State, Player, Companion(), false, Sapped))
		{
			if (ItoSolo::ShouldAdapt(Sapped.Enemy, "SapMatch"))
				StartIgnite(State, Sapped, EItoAssistMode::Auto, Sapped.Family + " carries " + ItoDamage::Describe(Sapped.Mass) + " sap"
					+ (Sapped.Neighbors > 0 ? ", " + Sapped.Neighbors + " sapped enemy(ies) within chain reach" : ""));
			return;
		}
		FItoSapTarget Filled;
		FString Wait = "";
		if (ItoSapMatch::BestConsumer(State, Companion(), false, Filled, Wait))
		{
			State.WaitReason = "";
			if (ItoSolo::ShouldAdapt(Filled.Enemy, "SapMatch"))
				StartStrike(State, Filled, EItoAssistMode::Auto, "the human filled " + Filled.Family + " with " + int(Filled.Mass) + " sap hit(s)");
			return;
		}
		FItoSapTarget Mechanism;
		FString Reason = "";
		if (ItoSapMatch::BestMatchMechanism(State, Player, Companion(), Mechanism, Reason))
		{
			State.WaitReason = "";
			if (ItoSolo::ShouldAdapt(Mechanism.Enemy, "SapMatch"))
				StartStrike(State, Mechanism, EItoAssistMode::Auto, Reason);
			return;
		}
		State.WaitReason = Wait;
	}

	void StartIgnite(UItoSapMatchState State, FItoSapTarget Target, EItoAssistMode Mode, FString Why)
	{
		if (!Begin(State, Target, EItoSapMatchTask::Ignite, Mode, "May ignites the sap on " + ItoLog::Describe(Target.Enemy), Why))
			return;
		State.Batch = Target.Batch;
		ItoAssist::SetPhase(Target.Enemy, EItoAssistPhase::Engaging, "May aims at the sap");
		ItoSapMatch::Telemetry(State, "target identified: " + Target.Family + " " + ItoLog::Describe(Target.Enemy) + ", sap " + ItoDamage::Describe(Target.Mass)
			+ ", health " + ItoDamage::Describe(State.HealthAtStart) + "; responsible: companion May; target " + Target.Batch.Name.ToString() + " at "
			+ int(Companion().ActorLocation.Distance(Target.Batch.ActorLocation)) + " uu (" + Why + ")", false);
	}

	void StartStrike(UItoSapMatchState State, FItoSapTarget Target, EItoAssistMode Mode, FString Why)
	{
		if (Target.Aim == nullptr || !Begin(State, Target, EItoSapMatchTask::Strike, Mode, "May shoots " + ItoLog::Describe(Target.Enemy), Why))
			return;
		State.Aim = Target.Aim;
		State.ConsumedAtStart = ItoSapMatch::ConsumedHits(State, Target.Enemy);
		ItoSapMatch::WatchStrikeHits(State, Target.Enemy);
		if (Target.Family == ItoSapMatch::MatchMechanismFamily)
			ItoSapMatch::WatchAnyHit(State, Target.Enemy);
		ItoAssist::SetPhase(Target.Enemy, EItoAssistPhase::Engaging, "May aims at " + Target.Aim.GetName());
		ItoSapMatch::Telemetry(State, "target identified: " + Target.Family + " " + ItoLog::Describe(Target.Enemy) + ", sap "
			+ (State.ConsumedAtStart > 0 ? "" + State.ConsumedAtStart + " consumed hit(s)" : ItoDamage::Describe(Target.Mass)) + "; responsible: companion May; target "
			+ Target.Aim.GetName() + " at " + int(Companion().ActorLocation.Distance(Target.Aim.WorldLocation)) + " uu (" + Why + ")", false);
	}

	bool Begin(UItoSapMatchState State, FItoSapTarget Target, EItoSapMatchTask Task, EItoAssistMode Mode, FString Role, FString Why)
	{
		if (Mode == EItoAssistMode::Manual)
			ItoAssist::GrantAssist();
		if (!ItoAssist::Acquire(Target.Enemy, "SapMatch", Role, Why, nullptr, Mode))
			return false;
		State.Task = Task;
		State.Mode = Mode;
		State.Enemy = Target.Enemy;
		State.Family = Target.Family;
		State.Batch = nullptr;
		State.Aim = nullptr;
		State.TaskStart = ItoSapMatch::Now();
		State.ShotAt = ItoSapMatch::Now();
		State.Shots = 0;
		State.MissLogged = 0;
		State.WaitSince = -100.f;
		State.MassAtStart = Target.Mass;
		State.HealthAtStart = ItoSapMatch::Health(Target.Enemy);
		State.WaitReason = "";
		return true;
	}

	void UpdateIgnite(UItoSapMatchState State)
	{
		AActor Enemy = State.Enemy;
		ASapBatch Batch = State.Batch;
		const bool bExploded = Batch == nullptr || !Batch.bIsEnabled || Batch.bHasExploded || Batch.bWantsToExplode || Batch.bIsIgnited;
		if (State.Shots > 0 && bExploded)
		{
			if (ItoSapMatch::Now() - State.ShotAt < State.FlightTime + 0.3f && ItoSapMatch::IsAlive(Enemy) && !DamageSeen(State) && Batch != nullptr && Batch.bIsEnabled)
				return;
			ConfirmIgnition(State);
			return;
		}
		if (bExploded)
		{
			Finish(State, "the sap on " + ItoLog::Describe(Enemy) + " exploded or vanished before May fired (another ignition or the enemy shed it)", false);
			return;
		}
		if (!ItoSapMatch::ShieldAllows(Enemy, true))
		{
			WaitForShield(State, true);
			return;
		}
		if (!Retry(State, Batch.Name.ToString()))
			return;
		FireMatch(State);
	}

	void UpdateStrike(UItoSapMatchState State)
	{
		const bool bHit = State.Shots > 0 && ItoSapMatch::WasHitSince(State, State.Enemy, State.TaskStart);
		const FString Gone = ItoSapMatch::Gone(State, State.Enemy);
		if (bHit || (State.Shots > 0 && Gone == "defeated"))
		{
			State.Strikes += 1;
			if (State.Family == ItoSapMatch::MatchMechanismFamily)
				State.Backoff.Add(ItoSapMatch::Key(State.Enemy), ItoSapMatch::Now() + ItoSapMatch::MechanismRepeat);
			Finish(State, "impact confirmed: May's match " + State.Shots + " hit " + State.Family + " " + ItoLog::Describe(State.Enemy)
				+ (State.ConsumedAtStart > 0 ? "; ignition confirmed, its " + State.ConsumedAtStart + " consumed sap hit(s) lit" : "")
				+ (Gone.IsEmpty() ? "" : "; target " + Gone), false);
			return;
		}
		if (!Gone.IsEmpty())
		{
			Finish(State, State.Family + " " + ItoLog::Describe(State.Enemy) + " " + Gone + " before the match from May reached it", Gone != "defeated" && State.Shots > 0);
			return;
		}
		if (State.Aim == nullptr || State.Aim.Owner == nullptr || State.Aim.Owner.IsActorBeingDestroyed())
		{
			Finish(State, "target component unloaded before impact", true);
			return;
		}
		const FString AimName = State.Aim.Name.ToString();
		if (!Retry(State, AimName))
			return;
		FireMatch(State);
	}

	// One shot at a time: the next waits for the previous to land or miss, and a miss is logged once.
	bool Retry(UItoSapMatchState State, FString TargetName)
	{
		if (State.Shots > 0 && ItoSapMatch::Now() - State.ShotAt < State.FlightTime + ItoSapMatch::ConfirmMargin)
			return false;
		if (State.Shots > State.MissLogged)
		{
			State.MissLogged = State.Shots;
			ItoSapMatch::Telemetry(State, "impact not confirmed: match " + State.Shots + " did not reach " + TargetName + " within "
				+ int((State.FlightTime + ItoSapMatch::ConfirmMargin) * 1000.f) + " ms", false);
		}
		if (State.Shots >= ItoSapMatch::MaxShots)
		{
			State.Backoff.Add(ItoSapMatch::Key(State.Enemy), ItoSapMatch::Now() + ItoSapMatch::TargetBackoff);
			Finish(State, "May's " + State.Shots + " match(es) did not reach " + TargetName + " on " + ItoLog::Describe(State.Enemy)
				+ " (blocked or out of sight); retried after " + int(ItoSapMatch::TargetBackoff) + " s", true);
			return false;
		}
		return ItoSapMatch::Now() - State.ShotAt >= ItoSapMatch::ShotInterval || State.Shots == 0;
	}

	// The shield wasp turns to face its attacker: May steps to its side when she can walk, otherwise waits for an opening.
	void WaitForShield(UItoSapMatchState State, bool bMatch)
	{
		if (State.WaitSince < 0.f)
			State.WaitSince = ItoSapMatch::Now();
		State.WaitReason = "the shield of " + State.Enemy.Name.ToString() + " faces " + (bMatch ? "May" : "Cody");
		if (ItoSapMatch::CanReposition(Companion()))
		{
			const FVector Side = State.Enemy.ActorLocation + State.Enemy.ActorRightVector * ItoSapMatch::FlankDistance;
			ItoCompanionMove::MoveToward("SapMatch", "step beside the shield", Side, true, 300.f);
		}
		if (ItoSapMatch::Now() - State.WaitSince < ItoSapMatch::ShieldWait)
			return;
		State.Backoff.Add(ItoSapMatch::Key(State.Enemy), ItoSapMatch::Now() + ItoSapMatch::TargetBackoff);
		Finish(State, "the shield of " + ItoLog::Describe(State.Enemy) + " kept facing " + (bMatch ? "May" : "Cody") + " for "
			+ int(ItoSapMatch::ShieldWait) + " s", true);
	}

	bool DamageSeen(UItoSapMatchState State)
	{
		float Original = 0.f;
		float Final = 0.f;
		int Factor = 1;
		return ItoDamage::HitSince(State.Enemy, State.ShotAt, Original, Final, Factor);
	}

	void ConfirmIgnition(UItoSapMatchState State)
	{
		float Original = 0.f;
		float Final = 0.f;
		int Factor = 1;
		const bool bDamage = ItoDamage::HitSince(State.Enemy, State.ShotAt, Original, Final, Factor);
		const FString Gone = ItoSapMatch::Gone(State, State.Enemy);
		FString Text = "impact confirmed: ignition and explosion of the sap on " + State.Family + " " + ItoLog::Describe(State.Enemy) + " after match "
			+ State.Shots;
		if (bDamage)
			Text += "; damage original " + ItoDamage::Describe(Original) + " x" + Factor + " = " + ItoDamage::Describe(Final);
		if (!Gone.IsEmpty())
			Text += "; target " + Gone;
		else if (!bDamage && State.HealthAtStart > 0.f)
			Text += "; no damage counted by the enemy (hurt cooldown, armor or a family that takes no damage from it)";
		Text += Gone.IsEmpty() && State.HealthAtStart > 0.f ? "; health now " + ItoDamage::Describe(ItoSapMatch::Health(State.Enemy)) : "";
		State.Ignitions += 1;
		Finish(State, Text, false);
	}

	// The control side of UMatchWeaponShootCapability, for a match homed like the player's own auto-aim: the match comes
	// from the crossbow, its original projectile flies, and the target reacts through the hit events it fires.
	void FireMatch(UItoSapMatchState State)
	{
		AHazePlayerCharacter May = Companion();
		UMatchWielderComponent Wielder = UMatchWielderComponent::Get(May);
		AMatchWeaponActor Crossbow = Wielder != nullptr ? Wielder.GetMatchWeapon() : nullptr;
		if (Crossbow == nullptr)
		{
			Finish(State, "companion May has no match weapon", true);
			return;
		}
		if (Wielder.bOverheating)
		{
			State.WaitReason = "the crossbow is overheated";
			return;
		}
		const FVector Start = Crossbow.Mesh.GetSocketLocation(GetMatchWeaponSocketNameFromDefinition(EMatchWeaponSocketDefinition::StartWeaponTraceSocket));
		USceneComponent AimComp;
		FVector AimPoint;
		if (!AimAt(State, May, Start, AimComp, AimPoint))
		{
			LostSight(State, "May", AimPoint);
			return;
		}
		ItoCompanionMove::Release("SapMatch", "line of sight to the target");
		AMatchProjectileActor Reload = Wielder.GetMatchByIndex(Wielder.GetNextReloadMatchIndex());
		if (Crossbow.GetLoadedMatch() == nullptr || Reload == nullptr || Reload == Crossbow.GetLoadedMatch())
		{
			State.WaitReason = "the crossbow is reloading";
			return;
		}
		State.WaitReason = "";
		const FVector Offset = AimPoint - Start;
		const FVector Toward = Offset.GetSafeNormal();
		FMatchTargetData Data;
		Data.bHoming = true;
		Data.bAutoAim = true;
		Data.TraceStart = Start;
		Data.TraceEnd = Start + Toward * ItoSapMatch::MatchRange;
		Data.SetTargetLocation(AimPoint, AimComp);
		const FVector Flat = Math::ConstrainVectorToPlane(Toward, FVector::UpVector);
		if (!Flat.IsNearlyZero() && May.GetAttachParentActor() == nullptr)
			May.SetActorRotation(FRotator(0.f, Flat.Rotation().Yaw, 0.f));
		Crossbow.ShootMatch(Data);
		Reload.DeactivateMatch();
		SwitchMatchSocket(May, Crossbow, Reload, EMatchWeaponSocketDefinition::MatchCrossbowSocket);
		Reload.HideMatch(false);
		Crossbow.SetLoadedMatch(Reload);
		May.SetCapabilityActionState(n"MatchShoot", EHazeActionState::ActiveForOneFrame);
		May.PlayerHazeAkComp.HazePostEvent(Wielder.IsFinalShot() ? Crossbow.LastShotFiredEvent : Crossbow.ShotFiredEvent);
		Crossbow.SetAnimBoolParam(n"SniperShoot", true);
		May.SetAnimBoolParam(n"SniperShoot", true);
		State.Shots += 1;
		State.ShotAt = ItoSapMatch::Now();
		State.WaitSince = -100.f;
		const float Distance = Start.Distance(AimPoint);
		State.FlightTime = Distance / ItoSapMatch::MatchSpeed;
		ItoSapMatch::Telemetry(State, "shot: May fires match " + State.Shots + " at " + AimComp.GetName() + " of " + ItoLog::Describe(State.Enemy) + " from "
			+ int(Distance) + " uu (homing, charges " + ItoDamage::Describe(Wielder.Charges) + ")", false);
	}

	// A sap batch is aimed through the crossbow's auto-aim like the player's; a lantern, grate or orange ball through a clear
	// line to the component that reacts to the match.
	bool AimAt(UItoSapMatchState State, AHazePlayerCharacter May, FVector Start, USceneComponent& OutComp, FVector& OutPoint)
	{
		if (State.Task == EItoSapMatchTask::Ignite)
		{
			OutPoint = State.Batch.AutoAimTarget.GetWorldLocation();
			const FVector Offset = OutPoint - Start;
			FAutoAimLine Aim = GetAutoAimForTargetLine(May, Start, Offset.GetSafeNormal(), 100.f, ItoSapMatch::MatchRange, true);
			if (!Aim.bWasAimChanged || Aim.AutoAimedAtComponent == nullptr
				|| (Aim.AutoAimedAtComponent.Owner != State.Batch && Aim.AutoAimedAtComponent.Owner != State.Enemy))
				return HasClearLine(State, May, Start, OutPoint, State.Batch, State.Batch.AutoAimTarget, OutComp);
			OutComp = Aim.AutoAimedAtComponent;
			OutPoint = Aim.AutoAimedAtComponent.GetWorldLocation();
			return true;
		}
		OutPoint = State.Aim.WorldLocation;
		ATreeWaterLarva Ball = Cast<ATreeWaterLarva>(State.Enemy);
		if (Ball != nullptr)
			OutPoint += Ball.Velocity * (Start.Distance(OutPoint) / ItoSapMatch::MatchSpeed);
		return HasClearLine(State, May, Start, OutPoint, State.Enemy, State.Aim, OutComp);
	}

	bool HasClearLine(UItoSapMatchState State, AHazePlayerCharacter Shooter, FVector Start, FVector Point, AActor Target, USceneComponent Comp, USceneComponent& OutComp)
	{
		FHitResult Hit;
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Companion());
		AActor Seat = Shooter.GetAttachParentActor();
		if (Seat != nullptr)
			Ignore.Add(Seat);
		System::LineTraceSingle(Start, Point, ETraceTypeQuery::WeaponTrace, false, Ignore, EDrawDebugTrace::None, Hit, true);
		AActor Blocker = Hit.Component != nullptr ? Hit.Component.Owner : nullptr;
		if (Hit.bBlockingHit && Blocker != Target && Blocker != State.Enemy)
			return false;
		OutComp = Comp;
		return true;
	}

	void LostSight(UItoSapMatchState State, FString Who, FVector Point)
	{
		State.WaitReason = "no line of sight from " + Who + " to " + State.Family + " " + State.Enemy.Name.ToString();
		if (ItoSapMatch::Now() - State.TaskStart > 2.5f)
		{
			State.Backoff.Add(ItoSapMatch::Key(State.Enemy), ItoSapMatch::Now() + ItoSapMatch::TargetBackoff);
			Finish(State, Who + " has no line of sight to " + State.Family + " " + ItoLog::Describe(State.Enemy)
				+ (ItoSapMatch::CanReposition(Companion()) ? "" : " from the vehicle"), true);
		}
		else if (ItoSapMatch::CanReposition(Companion()))
			ItoCompanionMove::MoveToward("SapMatch", "get a line of sight to the target", Point, false, 1200.f);
	}

	// ------------------------------------------------------------------ the human May aims, Cody saps

	void WatchMayAim(UItoSapMatchState State)
	{
		FString Family = "";
		FVector Point;
		AActor Target = ItoSapMatch::AimedTarget(Player, Family, Point);
		if (Target == nullptr)
			Target = BoatThreatToSap(Family, Point);
		if (Target != State.Intent)
		{
			State.Intent = Target;
			State.IntentSince = ItoSapMatch::Now();
		}
		if (Target == nullptr || ItoSapMatch::Now() - State.IntentSince < ItoSapMatch::IntentHold)
			return;
		if (ItoSapMatch::Now() - State.LastSapBurst < ItoSapMatch::SapCooldown || ItoSapMatch::InBackoff(State, Target))
			return;
		if (!NeedsSap(State, Target, Family) || !ItoSolo::ShouldAdapt(Target, "SapMatch"))
			return;
		StartSap(State, Target, Family, Point, EItoAssistMode::Auto, "the human May aims at it");
	}

	bool NeedsSap(UItoSapMatchState State, AActor Target, FString Family)
	{
		if (Family == "sap weight" || Family == "sap mechanism" || Family == "ride wasp")
			return false;
		if (ItoSapMatch::IsConsumer(Target))
			return ItoSapMatch::ConsumedHits(State, Target) < ItoSapMatch::ConsumeFull;
		return Family == "beetle" || ItoSapMatch::MassOn(Target) < ItoSapMatch::ReadyMass;
	}

	// On the boat a human May shoots the orange balls herself; Cody's sap on the nearest one makes her match blow up its
	// neighbours too.
	AActor BoatThreatToSap(FString& OutFamily, FVector& OutPoint)
	{
		if (ItoSapMatch::NearestBoat(Player.ActorLocation, ItoSapMatch::BoatReach) == nullptr)
			return nullptr;
		UItoSapMatchState State = UItoSapMatchState::Get();
		FItoSapTarget Threat;
		if (State == nullptr || !ItoSapMatch::BestThreat(State, Player, Companion(), Threat) || Threat.Mass > 0.f)
			return nullptr;
		OutFamily = Threat.Family;
		OutPoint = Threat.Enemy.ActorLocation;
		return Threat.Enemy;
	}

	void StartSap(UItoSapMatchState State, AActor Target, FString Family, FVector Point, EItoAssistMode Mode, FString Why)
	{
		ItoSapMatch::Track(State, Target);
		FItoSapTarget Entry;
		Entry.Enemy = Target;
		Entry.Family = Family;
		Entry.Mass = ItoSapMatch::MassOn(Target);
		if (!Begin(State, Entry, EItoSapMatchTask::Sap, Mode, "Cody saps " + ItoLog::Describe(Target), Why))
			return;
		State.AimPoint = Point;
		State.ConsumedAtStart = ItoSapMatch::ConsumedHits(State, Target);
		ItoAssist::SetPhase(Target, EItoAssistPhase::Engaging, "Cody aims his sap gun");
		ItoSapMatch::Telemetry(State, "target identified: " + Family + " " + ItoLog::Describe(Target) + ", sap " + ItoDamage::Describe(State.MassAtStart)
			+ (State.ConsumedAtStart > 0 ? " (" + State.ConsumedAtStart + " consumed hit(s))" : "") + ", health " + ItoDamage::Describe(State.HealthAtStart)
			+ "; responsible: companion Cody; target point " + ItoLog::Location(Point) + " (" + Why + ")", false);
	}

	void UpdateSap(UItoSapMatchState State)
	{
		const FString Gone = ItoSapMatch::Gone(State, State.Enemy);
		if (!Gone.IsEmpty())
		{
			Finish(State, ItoLog::Describe(State.Enemy) + " " + Gone + " while Cody sapped it", false);
			return;
		}
		const bool bConsumer = ItoSapMatch::IsConsumer(State.Enemy);
		const float Mass = ItoSapMatch::MassOn(State.Enemy);
		const int Consumed = ItoSapMatch::ConsumedHits(State, State.Enemy);
		const bool bBeetle = State.Family == "beetle";
		if ((bConsumer && Consumed >= ItoSapMatch::ConsumeFull) || (!bConsumer && !bBeetle && Mass >= ItoSapMatch::ReadyMass))
		{
			State.Saps += 1;
			Finish(State, "impact confirmed: " + ItoLog::Describe(State.Enemy) + (bConsumer ? " consumed " + Consumed + " sap hit(s)" : " carries "
				+ ItoDamage::Describe(Mass) + " sap (was " + ItoDamage::Describe(State.MassAtStart) + ")") + " after " + State.Shots + " shot(s); ready for May's match", false);
			return;
		}
		if (!ItoSapMatch::ShieldAllows(State.Enemy, false))
		{
			WaitForShield(State, false);
			return;
		}
		State.WaitSince = -100.f;
		const int MaxShots = bConsumer ? ItoSapMatch::MaxConsumeShots : ItoSapMatch::MaxSapShots;
		if (State.Shots >= MaxShots)
		{
			if (ItoSapMatch::Now() - State.ShotAt < ItoSapMatch::SapConfirm)
				return;
			const bool bLanded = bBeetle || Mass > State.MassAtStart + 0.1f || Consumed > State.ConsumedAtStart;
			if (bLanded)
				State.Saps += 1;
			else
				State.Backoff.Add(ItoSapMatch::Key(State.Enemy), ItoSapMatch::Now() + ItoSapMatch::TargetBackoff);
			Finish(State, bLanded ? "impact confirmed: " + State.Shots + " sap shot(s) landed on " + ItoLog::Describe(State.Enemy) + " (sap "
				+ ItoDamage::Describe(Mass) + (bConsumer ? ", " + Consumed + " consumed hit(s)" : "") + ")"
				: "Cody's sap did not stick to " + ItoLog::Describe(State.Enemy) + " (no stickable part in sight)", !bLanded);
			return;
		}
		if (ItoSapMatch::Now() - State.ShotAt < ItoSapMatch::SapFireInterval && State.Shots > 0)
			return;
		FireSap(State);
	}

	FVector SapPoint(UItoSapMatchState State)
	{
		FString Family = "";
		FVector Point;
		AActor Aimed = ItoSapMatch::AimedTarget(Player, Family, Point);
		if (Aimed == State.Enemy)
			State.AimPoint = Point;
		else if (State.Family != "beetle")
			State.AimPoint = StickPoint(State.Enemy);
		if (State.Family != "beetle")
			return State.AimPoint;
		FHitResult Floor;
		TArray<AActor> Ignore;
		Ignore.Add(State.Enemy);
		Ignore.Add(Player);
		Ignore.Add(Companion());
		System::LineTraceSingle(State.Enemy.ActorLocation, State.Enemy.ActorLocation - FVector(0.f, 0.f, 1500.f), ETraceTypeQuery::WeaponTrace, false, Ignore,
			EDrawDebugTrace::None, Floor, true);
		return Floor.bBlockingHit ? Floor.ImpactPoint : State.Enemy.ActorLocation;
	}

	// Where sap stays on this target: its custom attach point, its sap auto-aim point or its consume part.
	FVector StickPoint(AActor Target)
	{
		USapCustomAttachComponent Attach = USapCustomAttachComponent::Get(Target);
		if (Attach != nullptr)
			return Attach.WorldLocation;
		USapAutoAimTargetComponent AutoAim = USapAutoAimTargetComponent::Get(Target);
		if (AutoAim != nullptr)
			return AutoAim.WorldLocation;
		UPrimitiveComponent Consume = ItoSapMatch::ConsumeComponent(Target);
		return Consume != nullptr ? Consume.WorldLocation : Target.ActorLocation;
	}

	bool Sticks(FSapAttachTarget Target, AActor Wanted)
	{
		if (!Target.IsValid() || Target.Component == nullptr || Target.Actor != Wanted)
			return false;
		return Target.Component.HasTag(n"SapStickable") || Target.Component.HasTag(n"TreeProjectileConsume");
	}

	void FireSap(UItoSapMatchState State)
	{
		AHazePlayerCharacter Cody = Companion();
		USapWeaponWielderComponent Wielder = USapWeaponWielderComponent::Get(Cody);
		if (Wielder == nullptr || Wielder.Weapon == nullptr)
		{
			Finish(State, "companion Cody has no sap gun", true);
			return;
		}
		const FVector Muzzle = Wielder.Weapon.MuzzleLocation;
		const FVector Point = SapPoint(State);
		if (Muzzle.Distance(Point) > ItoSapMatch::SapRange)
		{
			State.WaitReason = "Cody is " + int(Muzzle.Distance(Point)) + " uu from the target";
			if (ItoSapMatch::Now() - State.TaskStart > 4.f || !ItoSapMatch::CanReposition(Cody))
				Finish(State, "Cody could not get within " + int(ItoSapMatch::SapRange) + " uu of " + ItoLog::Describe(State.Enemy), true);
			else
				ItoCompanionMove::MoveToward("SapMatch", "get within sap range", Point, true, ItoSapMatch::SapRange * 0.6f);
			return;
		}
		const FVector Offset = Point - Muzzle;
		const FVector Direction = Offset.GetSafeNormal();
		FSapAttachTarget Target;
		bool bReady = false;
		if (State.Family == "beetle")
		{
			Target = SapQueryRay(Muzzle, Point + Direction * 50.f, Sap::Aim::SwarmSearchRadius, false);
			bReady = Target.IsValid();
		}
		else
		{
			Target = SapQueryAimTarget(Cody, Muzzle, Direction);
			bReady = Sticks(Target, State.Enemy);
		}
		if (!bReady)
		{
			LostSight(State, "Cody", Point);
			return;
		}
		ItoCompanionMove::Release("SapMatch", "line of sight for the sap");
		State.WaitReason = "";
		const FVector Flat = Math::ConstrainVectorToPlane(Point - Cody.ActorLocation, FVector::UpVector);
		if (!Flat.IsNearlyZero() && Cody.GetAttachParentActor() == nullptr)
			Cody.SetActorRotation(FRotator(0.f, Flat.Rotation().Yaw, 0.f));
		Wielder.Weapon.FireProjectile(CalculateSapExitVelocity(Muzzle, Target), Target);
		State.Shots += 1;
		State.ShotAt = ItoSapMatch::Now();
		State.LastSapBurst = State.ShotAt;
		if (State.Shots == 1)
			ItoSapMatch::Telemetry(State, "shot: Cody fires sap at " + Target.Component.GetName() + " of " + ItoLog::Describe(State.Enemy) + " from "
				+ int(Muzzle.Distance(Point)) + " uu", false);
	}

	// ------------------------------------------------------------------ shared

	void UpdateTask(UItoSapMatchState State)
	{
		if (!System::IsValid(State.Enemy) || !ItoAssist::Owns(State.Enemy))
		{
			if (!System::IsValid(State.Enemy))
			{
				const bool bUnconfirmed = State.Shots > 0 && !ItoSapMatch::WasHitSince(State, State.Enemy, State.TaskStart);
				Finish(State, State.Family + " " + ItoSapMatch::Gone(State, State.Enemy), bUnconfirmed);
			}
			else
				Finish(State, "cancelled: the assist lease was taken over or cleared (Recall, switch or another task)", true);
			return;
		}
		if (State.Mode == EItoAssistMode::Auto && !ItoConfig::IsOn(ItoConfig::AutoCompanion))
		{
			Finish(State, "cancelled: Automatic Companion is off", true);
			return;
		}
		if (State.Task == EItoSapMatchTask::Ignite)
			UpdateIgnite(State);
		else if (State.Task == EItoSapMatchTask::Strike)
			UpdateStrike(State);
		else
			UpdateSap(State);
	}

	void Finish(UItoSapMatchState State, FString Outcome, bool bFailure)
	{
		AActor Enemy = State.Enemy;
		if (!bFailure && Outcome.StartsWith("impact confirmed:"))
			ItoCoopTask::Confirm(Enemy, Outcome);
		const bool bOwned = Enemy != nullptr && ItoAssist::Owns(Enemy);
		const bool bAssist = bOwned && ItoAssist::IsAssistTask();
		ItoCompanionMove::Release("SapMatch", Outcome);
		State.Task = EItoSapMatchTask::None;
		State.Enemy = nullptr;
		State.Batch = nullptr;
		State.Aim = nullptr;
		State.WaitReason = "";
		State.LastResult = (bFailure ? "failed: " : "") + Outcome;
		ItoSapMatch::Telemetry(State, "result: " + Outcome, bFailure);
		if (bAssist)
			ItoContext::SetAssistResult(bFailure ? "no assistance" : "SapMatch: " + Outcome, bFailure ? Outcome : "");
		if (bOwned)
			ItoAssist::Release(Enemy, Outcome);
	}

	// LB + View: the companion does its half for the enemy or sap mechanism in front of the human now.
	void AssistPuzzle(UItoSapMatchState State)
	{
		if (State.Task != EItoSapMatchTask::None)
		{
			ItoAssist::AcceptAssist("SapMatch", State.Enemy, "continuing: " + ItoSapMatch::Describe());
			return;
		}
		const FString Why = ItoSapMatch::Blocked(Player, Companion());
		FString Weapons = Companion() != nullptr ? ItoSapMatch::Weapons(Companion()) : "no companion";
		if (!Why.IsEmpty() || !Weapons.IsEmpty() || ItoAssist::IsBusy())
		{
			ItoAssist::RefuseAssist("SapMatch", !Why.IsEmpty() ? Why : (!Weapons.IsEmpty() ? Weapons : "the companion is busy with " + ItoAssist::Describe()));
			return;
		}
		if (Player.IsCody())
		{
			FItoSapTarget Target;
			FString Wait = "";
			if (ItoSapMatch::BestThreat(State, Player, Companion(), Target) || ItoSapMatch::BestConsumer(State, Companion(), true, Target, Wait))
			{
				if (ItoSolo::ShouldAdaptOnRequest(Target.Enemy, "SapMatch"))
				{
					StartStrike(State, Target, EItoAssistMode::Manual, "Assist Puzzle");
					if (State.Task != EItoSapMatchTask::None)
						ItoAssist::AcceptAssist("SapMatch", Target.Enemy, "companion May shoots " + ItoLog::Describe(Target.Enemy));
				}
				return;
			}
			UPrimitiveComponent Seen;
			AActor Spinner = MatchMechanismInView(Seen);
			if (Spinner != nullptr && ItoSapMatch::MatchMechanismTarget(Spinner, Seen, Target))
			{
				StrikeOnRequest(State, Target);
				return;
			}
			if (!ItoSapMatch::BestIgnition(State, Player, Companion(), true, Target) && !MechanismIgnition(State, Target))
			{
				Spinner = ItoSapMatch::NearestMatchMechanism(State, Player, Player.ActorLocation, ItoSapMatch::ManualReach, false, "");
				if (Spinner != nullptr && ItoSapMatch::MatchMechanismTarget(Spinner, nullptr, Target))
				{
					StrikeOnRequest(State, Target);
					return;
				}
				ItoAssist::RefuseAssist("SapMatch", "no sap on an enemy or sap mechanism and no match mechanism within reach of May");
				return;
			}
			if (!ItoSolo::ShouldAdaptOnRequest(Target.Enemy, "SapMatch"))
				return;
			StartIgnite(State, Target, EItoAssistMode::Manual, "Assist Puzzle");
			if (State.Task != EItoSapMatchTask::None)
				ItoAssist::AcceptAssist("SapMatch", Target.Enemy, "companion May ignites the sap on " + ItoLog::Describe(Target.Enemy));
			return;
		}
		FString Family = "";
		FVector Point;
		AActor Enemy = ItoSapMatch::AimedTarget(Player, Family, Point);
		if (Enemy == nullptr)
			Enemy = SapMechanismInView(Point);
		if (Enemy == nullptr)
			Enemy = NearestEnemy(Family, Point);
		if (Enemy == nullptr)
		{
			ItoAssist::RefuseAssist("SapMatch", "no enemy or sap mechanism in the human May's aim or within " + int(ItoSapMatch::ManualReach) + " uu");
			return;
		}
		if (Family.IsEmpty())
			Family = ItoSapMatch::MechanismKind(Enemy);
		if (!ItoSolo::ShouldAdaptOnRequest(Enemy, "SapMatch"))
			return;
		StartSap(State, Enemy, Family, Point, EItoAssistMode::Manual, "Assist Puzzle");
		if (State.Task != EItoSapMatchTask::None)
			ItoAssist::AcceptAssist("SapMatch", Enemy, "companion Cody saps " + ItoLog::Describe(Enemy));
	}

	// Sap on anything that is not an enemy, sap weights included, is lit on request; explosive mechanisms are also lit
	// automatically through BestIgnition.
	bool MechanismIgnition(UItoSapMatchState State, FItoSapTarget& OutTarget)
	{
		USapManager Manager = GetSapManager();
		if (Manager == nullptr)
			return false;
		float Best = ItoSapMatch::ManualReach;
		for (ASapBatch Batch : Manager.BatchPool)
		{
			if (!ItoSapMatch::IsIgnitable(Batch) || Batch.Target.Actor == nullptr || USapResponseComponent::Get(Batch.Target.Actor) == nullptr)
				continue;
			const float Distance = Player.ActorLocation.Distance(Batch.ActorLocation);
			if (Distance >= Best)
				continue;
			Best = Distance;
			OutTarget.Enemy = Batch.Target.Actor;
			OutTarget.Family = ItoSapMatch::MechanismKind(Batch.Target.Actor);
			OutTarget.Batch = Batch;
			OutTarget.Mass = Batch.Mass;
		}
		return OutTarget.Batch != nullptr;
	}

	void StrikeOnRequest(UItoSapMatchState State, FItoSapTarget Target)
	{
		if (!ItoSolo::ShouldAdaptOnRequest(Target.Enemy, "SapMatch"))
			return;
		StartStrike(State, Target, EItoAssistMode::Manual, "Assist Puzzle");
		if (State.Task != EItoSapMatchTask::None)
			ItoAssist::AcceptAssist("SapMatch", Target.Enemy, "companion May shoots the " + Target.Family + " " + ItoLog::Describe(Target.Enemy));
	}

	// The spinner, gate or lift the human Cody looks at; any part a match moves counts on his request.
	AActor MatchMechanismInView(UPrimitiveComponent& OutPart)
	{
		FHitResult Hit;
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Companion());
		const FVector Start = Player.GetViewLocation();
		System::LineTraceSingle(Start, Start + Player.GetViewRotation().Vector() * ItoSapMatch::ManualReach * 2.f, ETraceTypeQuery::WeaponTrace, false, Ignore,
			EDrawDebugTrace::None, Hit, true);
		AActor Actor = Hit.Component != nullptr ? Hit.Component.Owner : nullptr;
		if (!Hit.bBlockingHit || !ItoSapMatch::IsMatchMechanism(Actor))
			return nullptr;
		OutPart = Hit.Component;
		return Actor;
	}

	AActor SapMechanismInView(FVector& OutPoint)
	{
		FHitResult Hit;
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Companion());
		const FVector Start = Player.GetViewLocation();
		System::LineTraceSingle(Start, Start + Player.GetViewRotation().Vector() * ItoSapMatch::ManualReach * 2.f, ETraceTypeQuery::WeaponTrace, false, Ignore,
			EDrawDebugTrace::None, Hit, true);
		AActor Actor = Hit.Component != nullptr ? Hit.Component.Owner : nullptr;
		if (!Hit.bBlockingHit || Actor == nullptr || USapResponseComponent::Get(Actor) == nullptr)
			return nullptr;
		OutPoint = Hit.ImpactPoint;
		return Actor;
	}

	AActor NearestEnemy(FString& OutFamily, FVector& OutPoint)
	{
		TArray<AActor> Found;
		TArray<FString> Kinds;
		ItoSapMatch::Enemies(Found, Kinds);
		AActor Best;
		float BestDistance = ItoSapMatch::ManualReach;
		for (int Index = 0; Index < Found.Num(); ++Index)
		{
			const float Distance = Found[Index].ActorLocation.Distance(Player.ActorLocation);
			if (Distance >= BestDistance)
				continue;
			BestDistance = Distance;
			Best = Found[Index];
			OutFamily = Kinds[Index];
			OutPoint = Best.ActorLocation;
		}
		return Best;
	}
}
