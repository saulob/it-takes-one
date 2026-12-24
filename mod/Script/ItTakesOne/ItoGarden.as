import Cake.LevelSpecific.Garden.ControllablePlants.SneakyBush.SneakyBush;
import Cake.LevelSpecific.Garden.ControllablePlants.Soil.SubmersibleSoilSneakyBush;
import Cake.LevelSpecific.Garden.ControllablePlants.Soil.SubmersibleSoilTurretPlant;
import Cake.LevelSpecific.Garden.ControllablePlants.Soil.SubmersibleSoilDandelion;
import Cake.LevelSpecific.Garden.ControllablePlants.Soil.SubmersibleSoilBeanstalk;
import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoCoop;
import ItTakesOne.ItoRecall;
import ItTakesOne.ItoGardenPlant;
import ItTakesOne.ItoGardenAim;
import ItTakesOne.ItoGardenForms;
import ItTakesOne.ItoJoy;
import ItTakesOne.ItoFountain;
import ItTakesOne.ItoSapWall;
import ItTakesOne.ItoCompanionMove;
import Vino.Movement.Components.MovementComponent;
import Vino.Movement.Grinding.GrindStatics;
import Cake.LevelSpecific.Garden.WaterHose.WaterHoseImpactComponent;
import Cake.LevelSpecific.Garden.WaterHose.WaterHoseComponent;
import Cake.LevelSpecific.Garden.Vine.VineImpactComponent;
import Cake.LevelSpecific.Garden.Vine.VineComponent;
import Cake.LevelSpecific.Garden.Sickle.Enemy.SickleCuttableComponent;
import Cake.LevelSpecific.Garden.Sickle.Enemy.SickleEnemy;
import Cake.LevelSpecific.Garden.Sickle.Player.SickleComponent;
import Cake.LevelSpecific.Garden.Sickle.SickleTags;
import Cake.LevelSpecific.Garden.ControllablePlants.ControllablePlantsComponent;
import Cake.LevelSpecific.Garden.ControllablePlants.Soil.SubmersibleSoil;
import Cake.LevelSpecific.Garden.ControllablePlants.Seeds.SeedSprayerSystem;
import Cake.LevelSpecific.Garden.ControllablePlants.Seeds.ControllablePlantSeed;
import Cake.LevelSpecific.Garden.ControllablePlants.BouncyPlant.BouncyPlant;
import Cake.LevelSpecific.Garden.Greenhouse.BossGroundPaintable;
import Cake.LevelSpecific.Garden.LevelActors.WateringPlantActor;
import Cake.LevelSpecific.Garden.LevelActors.WaterablePlants.WaterableBlockingFlower;
import Cake.LevelSpecific.Garden.LevelActors.WaterablePlants.WaterableCatapult;
import Cake.LevelSpecific.Garden.LevelActors.WaterablePlants.WaterableCorn;
import Cake.LevelSpecific.Garden.LevelActors.WaterablePlants.WaterableFlowerPlatform;
import Cake.LevelSpecific.Garden.LevelActors.WaterablePlants.WaterableLeaf;
import Cake.LevelSpecific.Garden.LevelActors.WaterablePlants.WaterablePlant;
import Cake.LevelSpecific.Garden.LevelActors.WaterablePlants.WaterableRamp;
import Cake.LevelSpecific.Garden.LevelActors.WaterablePlants.WaterableSunflower;
import Cake.LevelSpecific.Garden.LevelActors.WaterablePlants.WaterableSwingPoint;
import Cake.LevelSpecific.Garden.VineWallClimbing.VineWall;
import Cake.LevelSpecific.Garden.Greenhouse.BossRoomSubmersibleSoil;
import Cake.LevelSpecific.Garden.Greenhouse.BossRoomRootBulb;
import Cake.LevelSpecific.Garden.Greenhouse.JoyButtonMashBlob;
import Cake.LevelSpecific.Garden.Greenhouse.RootCluster.GiantBulb;
import Cake.LevelSpecific.Garden.Greenhouse.RootCluster.ShieldedBulb;
import Cake.LevelSpecific.Garden.LevelActors.GardenBulbDoubleInteract;
import Cake.LevelSpecific.Garden.LevelActors.VineableHatch;
import Cake.LevelSpecific.Garden.LevelActors.VineablePlatform;
import Cake.LevelSpecific.Garden.LevelActors.WhippableFlowerBud;
import Cake.LevelSpecific.Garden.LevelActors.VegetablePatch.WhippableTreeBranch;
import Cake.LevelSpecific.Garden.LevelActors.Shrubbery.WhippableSapWheelActor;
import Cake.LevelSpecific.Garden.LevelActors.FrogPond.FrogPondMainFountainWhippable;

// Solo Garden: the companion does its character's half of a two-ability step with the original hose, vine and sickle. It walks to a
// place it can act from, aims, uses the ability and confirms the effect on the mechanism. Targets are whitelisted classes, and each one
// waits for its owner's own gate (PlayerCanValidate, IsValidTarget, invulnerability), so nothing acts before the human's half.
class UItoGardenCompanionCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::GamePlay;

	const float ScanInterval = 1.f;
	const float PickInterval = 0.25f;
	const float WaterReach = 2500.f;
	const float SoilReach = 1500.f;
	const float CutReach = 2000.f;
	const float ArenaReach = 6000.f;
	const float VineReach = 1500.f;
	const float EnemyReach = 1400.f;
	const float ReleaseMargin = 1.5f;
	const float ReleaseAfter = 3.f;
	const float HoseRange = 2600.f;
	const float VineRange = 2200.f;
	const float SeatHoseRange = 4000.f;
	const float SeatVineRange = 5500.f;
	const float HighWater = 2500.f;
	const float WheelReach = 9000.f;
	const float WheelCrossed = 2500.f;
	const float CrownRange = 7000.f;
	const float BladeRange = 260.f;
	const float BehindEnemy = 170.f;
	const float WhipCooldown = 3.5f;
	const float EnemyWhipCooldown = 1.2f;
	const float CutInterval = 0.5f;
	const float SweepInterval = 0.5f;
	const float StallTime = 4.f;
	const int SpotTries = 3;
	const float SetAside = 10.f;
	const float JobLimit = 30.f;
	const float WaterTime = 0.5f;
	const float PaintRadius = 380.f;
	const float PaintStep = 500.f;
	const float WetEnough = 0.95f;
	const float DryAgain = 0.6f;
	const int CutDamage = 10;
	const float DismissedFor = 10.f;
	const float StalkReach = 4000.f;
	const float RootScan = 6.f;
	const float WashedEnough = 0.15f;
	const float EntryEdge = 150.f;
	const float EntryLimit = 12.f;
	const float ClimbedFor = 1.f;
	const float ClimbLevel = 200.f;
	const float ClimbLeft = 600.f;
	const float ClimbAbove = 800.f;
	const float ThrownSpeed = 1800.f;
	const float CoverReach = 300.f;
	const float PoundReach = 100.f;
	const float PoundEvery = 3.f;
	const int PoundTries = 3;
	const float StandReach = 120.f;
	const float StandDrift = 200.f;
	const float StandStall = 3.f;
	const float StandRise = 300.f;
	const float RailReach = 200.f;
	const float GrappleEvery = 2.5f;
	const int GrappleTries = 3;
	const int JoyPriority = 60;
	const FString JoyFamily = "GardenAbilityJoyBlob";
	const FString CoverFamily = "GardenAbilityCover";
	const FString MoveOwner = "Garden";

	AHazePlayerCharacter Player;
	TArray<AActor> VineActors;
	TArray<AActor> CutActors;
	TArray<AActor> RootBulbs;
	TArray<AActor> BossBeds;
	float NextRootScan = 0.f;
	float NextHop = 0.f;
	TArray<ASubmersibleSoilPlantSprayer> Sprayers;
	TArray<AActor> PlantBeds;
	ASubmersibleSoil Entered;
	ASubmersibleSoil Completed;
	float EntryAt = -100.f;
	float PoundAt = -100.f;
	float DismissedAt = -100.f;
	ASubmersibleSoil EntrySoil;
	FVector EntryPlace;
	float EntryChosenAt = -100.f;
	bool bClimbed = false;
	float ClimbedSince = -1.f;
	TArray<AActor> Engaged;
	TArray<AActor> Aside;
	TArray<float> AsideUntil;
	float NextScan = 0.f;
	float NextPick = 0.f;
	float NextPress = 0.f;
	float NextSweep = 0.f;
	int PaintIndex = 0;

	AActor JobActor;
	USceneComponent JobPart;
	EItoGardenTool JobTool = EItoGardenTool::None;
	FVector Spot;
	bool bSpot = false;
	int Tries = 0;
	float JobAt = 0.f;
	float ProgressAt = 0.f;
	float Progress = 0.f;
	float HumanLeftAt = -1.f;
	bool bWhipping = false;
	bool bDirect = false;
	bool bAimDown = false;
	bool bFireDown = false;
	int Pounds = 0;
	FVector StandPoint;
	int StandTry = 0;
	float StandBest = -1.f;
	float StandBestAt = 0.f;
	int Grapples = 0;
	float GrappleAt = -100.f;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkActivation ShouldActivate() const
	{
		if (!ItoSolo::IsCompanion(Player) || !HasGardenAbility())
			return EHazeNetworkActivation::DontActivate;
		return EHazeNetworkActivation::ActivateLocal;
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkDeactivation ShouldDeactivate() const
	{
		if (!ItoSolo::IsCompanion(Player) || !HasGardenAbility())
			return EHazeNetworkDeactivation::DeactivateLocal;
		return EHazeNetworkDeactivation::DontDeactivate;
	}

	bool HasGardenAbility() const
	{
		if (Player.IsMay())
			return UWaterHoseComponent::Get(Player) != nullptr || USickleComponent::Get(Player) != nullptr;
		return UVineComponent::Get(Player) != nullptr || UControllablePlantsComponent::Get(Player) != nullptr;
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		NextScan = 0.f;
		NextPick = 0.f;
		ClearJob();
		ItoLog::Info("Garden", "companion " + ItoLog::PlayerName(Player) + " takes its Garden ability part");
		TakeOverHold();
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		// The trigger stays down on an attached vine: the character the player takes over keeps the hold until that trigger is used.
		UVineComponent Own = UVineComponent::Get(Player);
		if (JobTool == EItoGardenTool::Vine && !bDirect && Own != nullptr && Own.VineActiveType == EVineActiveType::ActiveAndLocked)
			bFireDown = false;
		DropJob("the companion role ended");
		VineActors.Empty();
		CutActors.Empty();
		RootBulbs.Empty();
		BossBeds.Empty();
		Sprayers.Empty();
		PlantBeds.Empty();
		Entered = nullptr;
		Completed = nullptr;
		Engaged.Empty();
		Aside.Empty();
		AsideUntil.Empty();
	}

	// A vine the player was holding when it switched stays on its target, and this capability goes on holding it.
	void TakeOverHold()
	{
		UVineComponent Own = UVineComponent::Get(Player);
		if (!Player.IsCody() || Own == nullptr || Own.VineActiveType != EVineActiveType::ActiveAndLocked)
			return;
		UVineImpactComponent Comp = Own.GetVineImpactComponent();
		if (Comp == nullptr)
			return;
		StartJob(Comp.Owner, Comp, EItoGardenTool::Vine);
		Spot = Player.ActorLocation;
		bSpot = true;
		ItoGardenAim::Aim(JobTool, JobPart, Spot, true);
		ItoLog::Info("Garden", "Cody keeps the vine on " + ItoLog::Describe(Comp.Owner) + " after the switch");
	}

	// The hose and the vine also work from a spider's back; its own lease stays on the ride.
	bool IsMounted() const
	{
		return ItoAssist::IsBusy() && ItoAssist::CurrentFamily() == "SpiderRide";
	}

	bool IsHeldBack(AHazePlayerCharacter Human) const
	{
		if (Game::IsInLoadingScreen() || (ItoAssist::IsBusy() && !ItoAssist::CurrentFamily().StartsWith("GardenAbility") && !IsMounted()))
			return true;
		if (!ItoConfig::IsOn(ItoConfig::AutoCompanion) && !ItoAssist::IsAssistWindowOpen() && !ItoAssist::IsAssistTask())
			return true;
		return (!ItoCoop::IsAvailable(Human) || !ItoCoop::IsAvailable(Player)) && !IsHolding();
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		AHazePlayerCharacter Human = Player.OtherPlayer;
		ItoJoy::Update(Player);
		if (StayInJoy() || YieldsToJoin())
			return;
		if (ItoRecall::IsPending() && JobActor != nullptr)
			DropJob("recalled");
		if (IsHeldBack(Human))
		{
			// With Automatic Companion off a vine the player left attached stays attached; everything else stops.
			if (IsHolding() && !ItoAssist::IsBusy())
				KeepHold();
			else if (JobActor != nullptr)
				DropJob("assistance paused");
			return;
		}
		const float Now = Time::GetGameTimeSeconds();
		NoteClimb(Human, Now);
		if (Now >= NextScan)
		{
			NextScan = Now + ScanInterval;
			ScanTargets();
		}
		if (!IsMounted() && !IsHolding() && (Player.IsCody() ? (DrivePlant(Human, Now) || EnterBossSoil(Human, Now) || WaitOnCrown(Human)) : (RideMushroom(Human, Now) || CrossFountain(Human) || CoverBush(Human))))
		{
			if (JobActor != nullptr)
				DropJob("the companion is needed elsewhere");
			return;
		}
		TakeBlob(Human, Now);
		if (JobActor != nullptr && !IsWanted(Human, Now))
			DropJob("finished or no longer needed");
		if (JobActor == nullptr && Now >= NextPick && !ItoRecall::IsPending())
		{
			NextPick = Now + PickInterval;
			if (Player.IsMay())
				PickForMay(Human, Now);
			else
				PickForCody(Human, Now);
		}
		if (JobActor != nullptr)
			Work(Human, Now);
	}

	// The human waits at a double interaction: the companion lets go of its job, or leaves its plant, to take the other side.
	bool YieldsToJoin()
	{
		UControllablePlantsComponent Plants = UControllablePlantsComponent::Get(Player);
		const bool bInSoil = Plants != nullptr && (Plants.CurrentPlant != nullptr || Plants.bEnterSoil);
		if (bInSoil)
			ItoAssist::NoteJoinBlocked();
		if (!ItoAssist::IsJoinPending())
			return false;
		if (JobActor != nullptr)
			DropJob("the human waits at a double interaction");
		if (bInSoil && Plants.CurrentPlant != nullptr && !ItoGardenPlant::IsAskedToLeave(Plants.CurrentPlant))
			ItoGardenPlant::AskToLeave(Plants.CurrentPlant);
		return true;
	}

	bool IsEndless(AActor Actor) const
	{
		AWateringPlantActor Flower = Cast<AWateringPlantActor>(Actor);
		return Flower != nullptr && !Flower.bFinishWhenFullyWatered;
	}

	// Flowers that never fill up have done their part once the human stands as high as May does.
	void NoteClimb(AHazePlayerCharacter Human, float Now)
	{
		UHazeMovementComponent Move = UHazeMovementComponent::Get(Human);
		if (!Player.IsMay() || Move == nullptr)
			return;
		const float Below = Player.ActorLocation.Z - HumanLocation(Human).Z;
		if (Below > ClimbLeft)
			bClimbed = false;
		if (Below > ClimbLevel || !Move.IsGrounded())
			ClimbedSince = -1.f;
		else if (ClimbedSince < 0.f)
			ClimbedSince = Now;
		else if (Now - ClimbedSince > ClimbedFor)
			bClimbed = true;
		if (bClimbed && ItoAssist::HoldsPosition(Player) && IsEndless(Cast<AActor>(ItoAssist::StationAnchor())))
			ItoAssist::LeavePosition("the human finished the climb");
	}

	void ScanTargets()
	{
		VineActors.Empty();
		CutActors.Empty();
		Sprayers.Empty();
		if (Engaged.Num() > 256)
			Engaged.Empty();
		TArray<AActor> Found;
		PlantBeds.Empty();
		if (Player.IsCody())
			Gameplay::GetAllActorsOfClass(ASubmersibleSoil::StaticClass(), PlantBeds);
		Gameplay::GetAllActorsOfClass(AGardenBulbDoubleInteract::StaticClass(), Found);
		VineActors.Append(Found);
		CutActors.Append(Found);
		Found.Empty();
		Gameplay::GetAllActorsOfClass(AGiantBulb::StaticClass(), Found);
		VineActors.Append(Found);
		CutActors.Append(Found);
		Found.Empty();
		Gameplay::GetAllActorsOfClass(AShieldedBulb::StaticClass(), Found);
		VineActors.Append(Found);
		CutActors.Append(Found);
		Found.Empty();
		Gameplay::GetAllActorsOfClass(ASickleEnemy::StaticClass(), Found);
		VineActors.Append(Found);
		CutActors.Append(Found);
		Found.Empty();
		Gameplay::GetAllActorsOfClass(ABossRoomRootBulb::StaticClass(), Found);
		CutActors.Append(Found);
		Found.Empty();
		Gameplay::GetAllActorsOfClass(AJoyButtonMashBlob::StaticClass(), Found);
		CutActors.Append(Found);
		ScanRootBulbs();
		CutActors.Append(RootBulbs);
		if (Player.IsCody() && ItoFountain::Find(Player.OtherPlayer.ActorLocation) && UItoFountainState::Get().Door != nullptr)
			VineActors.Add(UItoFountainState::Get().Door);
		BossBeds.Empty();
		if (Player.IsCody())
			Gameplay::GetAllActorsOfClass(ABossRoomSubmersibleSoil::StaticClass(), BossBeds);
		Found.Empty();
		Gameplay::GetAllActorsOfClass(AVineableHatch::StaticClass(), Found);
		VineActors.Append(Found);
		Found.Empty();
		Gameplay::GetAllActorsOfClass(AVineablePlatform::StaticClass(), Found);
		VineActors.Append(Found);
		Found.Empty();
		Gameplay::GetAllActorsOfClass(AWhippableTreeBranch::StaticClass(), Found);
		VineActors.Append(Found);
		Found.Empty();
		Gameplay::GetAllActorsOfClass(AWhippableSapWheelActor::StaticClass(), Found);
		VineActors.Append(Found);
		Found.Empty();
		Gameplay::GetAllActorsOfClass(AFrogPondMainFountainWhippable::StaticClass(), Found);
		VineActors.Append(Found);
		Found.Empty();
		Gameplay::GetAllActorsOfClass(AWhippableFlowerBud::StaticClass(), Found);
		VineActors.Append(Found);
		Found.Empty();
		Gameplay::GetAllActorsOfClass(AWateringPlantActor::StaticClass(), Found);
		VineActors.Append(Found);
		Found.Empty();
		Gameplay::GetAllActorsOfClass(ASubmersibleSoilPlantSprayer::StaticClass(), Found);
		for (AActor Actor : Found)
		{
			ASubmersibleSoilPlantSprayer Soil = Cast<ASubmersibleSoilPlantSprayer>(Actor);
			if (Soil != nullptr)
				Sprayers.Add(Soil);
		}
	}

	// The root bulbs in the way of the patch are Blueprint actors without a script class of their own.
	void ScanRootBulbs()
	{
		if (!Player.IsMay() || Time::GetRealTimeSeconds() < NextRootScan)
			return;
		NextRootScan = Time::GetRealTimeSeconds() + RootScan;
		RootBulbs.Empty();
		TArray<AActor> Found;
		Gameplay::GetAllActorsOfClass(AHazeActor::StaticClass(), Found);
		for (AActor Actor : Found)
		{
			if (USickleCuttableHealthComponent::Get(Actor) != nullptr && System::GetDisplayName(Actor.Class).Contains("RootBulb") && Cast<ABossRoomRootBulb>(Actor) == nullptr)
				RootBulbs.Add(Actor);
		}
	}

	// A controllable plant carries the human's position while Cody is one.
	FVector HumanLocation(AHazePlayerCharacter Human) const
	{
		UControllablePlantsComponent Plants = UControllablePlantsComponent::Get(Human);
		if (Plants != nullptr && Plants.CurrentPlant != nullptr)
			return Plants.CurrentPlant.GetActorLocation();
		return Human.GetActorLocation();
	}

	bool IsAside(AActor Actor, float Now)
	{
		for (int Index = Aside.Num() - 1; Index >= 0; --Index)
		{
			if (AsideUntil[Index] < Now || !System::IsValid(Aside[Index]))
			{
				Aside.RemoveAt(Index);
				AsideUntil.RemoveAt(Index);
			}
			else if (Aside[Index] == Actor)
				return true;
		}
		return false;
	}

	void PutAside(AActor Actor, float Until)
	{
		Aside.Add(Actor);
		AsideUntil.Add(Until);
	}

	// ------------------------------------------------------------------ what May does

	// Water family: only whitelisted waterables that still need water and accept May's water now.
	bool NeedsWater(UWaterHoseImpactComponent Comp) const
	{
		AActor Target = Comp.Owner;
		ASubmersibleSoil Soil = Cast<ASubmersibleSoil>(Target);
		if (Soil != nullptr)
			return Soil.OptionalWaterImpactComponent == Comp && Soil.IsWaterable() && !Soil.SoilIsActive();
		AWateringPlantActor Plant = Cast<AWateringPlantActor>(Target);
		if (Plant != nullptr)
			return !Plant.bIsFinished;
		if (ItoFountain::IsHole(Target))
			return true;
		if (Cast<ABossRoomSubmersibleSoil>(Target) != nullptr || Cast<AControllablePlantSeed>(Target) != nullptr)
			return !Comp.bFullyWatered;
		if (Cast<AWaterablePlant>(Target) != nullptr || Cast<AWaterableBlockingFlower>(Target) != nullptr || Cast<AWaterableCatapult>(Target) != nullptr
			|| Cast<AWaterableCorn>(Target) != nullptr || Cast<AWaterableFlowerPlatform>(Target) != nullptr || Cast<AWaterableLeaf>(Target) != nullptr
			|| Cast<AWaterableRamp>(Target) != nullptr || Cast<AWaterableSunflower>(Target) != nullptr || Cast<AWaterableSwingPoint>(Target) != nullptr
			|| Cast<AVineWall>(Target) != nullptr)
			return !Comp.bFullyWatered || Comp.DecaySpeed > 0.f;
		UVineImpactComponent VineTarget = UVineImpactComponent::Get(Target);
		return VineTarget != nullptr && VineTarget.bRequireFullyWatered && !Comp.bFullyWatered;
	}

	// A plant that dries out again is kept wet while the human is at it, but a dry one the human needs comes first.
	bool IsWet(UWaterHoseImpactComponent Comp) const
	{
		return Comp.CurrentWaterLevel >= (Comp == JobPart ? WetEnough : DryAgain);
	}

	bool IsWaterJob(UWaterHoseImpactComponent Comp, AHazePlayerCharacter Human) const
	{
		if (Comp == nullptr || Comp.Owner == nullptr || Comp.Owner.IsActorBeingDestroyed())
			return false;
		if (!Comp.PlayerCanValidate(Player) || !NeedsWater(Comp))
			return false;
		const FVector HumanAt = HumanLocation(Human);
		if (ItoFountain::IsHole(Comp.Owner))
			return ItoFountain::Find(HumanAt) && ItoFountain::IsInside(Player.ActorLocation) && ItoFountain::IsNextHole(Comp.Owner, HumanAt);
		const FVector At = Comp.Owner.GetActorLocation();
		if (IsMounted())
			return At.Distance(HumanAt) < SeatHoseRange;
		if (Cast<ABossRoomSubmersibleSoil>(Comp.Owner) != nullptr)
			return At.Distance(HumanAt) < ArenaReach;
		if (bClimbed && IsEndless(Comp.Owner) && At.Z > HumanAt.Z + ClimbAbove)
			return false;
		// Above the human the flowers that carry the climb count once May stands up there herself.
		return At.Distance(HumanAt) < WaterReach || (At.Dist2D(HumanAt) < WaterReach && At.Z > HumanAt.Z && At.Distance(Player.ActorLocation) < SeatHoseRange);
	}

	bool IsPaintJob(ASubmersibleSoilPlantSprayer Soil, AHazePlayerCharacter Human) const
	{
		if (!System::IsValid(Soil) || Soil.IsActorBeingDestroyed() || !Soil.IsWaterable() || Soil.SoilIsActive())
			return false;
		const FVector Extent = Soil.FlowerArea.GetScaledBoxExtent();
		FVector Flat = HumanLocation(Human) - Soil.FlowerArea.GetWorldLocation();
		Flat.Z = 0.f;
		if (HumanLocation(Human).Z < Soil.SoilMesh.WorldLocation.Z - 300.f)
			return false;
		return Flat.Size() < FMath::Max(Extent.X, Extent.Y) + SoilReach;
	}

	// Sickle family: targets whose owner opened them to May (vine held by the human, barriers up, blob exposed) and live enemies.
	USickleCuttableHealthComponent SickleTarget(AActor Actor, float& OutReach) const
	{
		OutReach = CutReach;
		AGardenBulbDoubleInteract Bulb = Cast<AGardenBulbDoubleInteract>(Actor);
		if (Bulb != nullptr)
			return Bulb.IsDying ? nullptr : Bulb.SickleCuttableHealthComp;
		AGiantBulb Giant = Cast<AGiantBulb>(Actor);
		if (Giant != nullptr)
			return Giant.SickleCuttableComp;
		AShieldedBulb Shielded = Cast<AShieldedBulb>(Actor);
		if (Shielded != nullptr)
			return Shielded.SickleCuttableComp;
		ASickleEnemy Enemy = Cast<ASickleEnemy>(Actor);
		if (Enemy != nullptr)
		{
			OutReach = EnemyReach;
			if (!Enemy.IsAlive() || Enemy.IsActorDisabled())
				return nullptr;
			return Enemy.SickleCuttableComp;
		}
		if (RootBulbs.Contains(Actor))
			return USickleCuttableHealthComponent::Get(Actor);
		OutReach = ArenaReach;
		ABossRoomRootBulb RootBulb = Cast<ABossRoomRootBulb>(Actor);
		if (RootBulb != nullptr)
			return RootBulb.SickleCuttableComp;
		AJoyButtonMashBlob Blob = Cast<AJoyButtonMashBlob>(Actor);
		if (Blob != nullptr)
			return Blob.SickleHealthComponent;
		return nullptr;
	}

	// A shield opens only from behind, so May goes there for an enemy the human's vine holds before its gate lets her cut.
	bool IsCutJob(AActor Actor, AHazePlayerCharacter Human) const
	{
		if (!System::IsValid(Actor) || Actor.IsActorBeingDestroyed())
			return false;
		float Reach = CutReach;
		USickleCuttableHealthComponent Comp = SickleTarget(Actor, Reach);
		if (Comp == nullptr || Comp.Health <= 0 || Comp.bOwnerIsDead || Actor.GetActorLocation().Distance(HumanLocation(Human)) > Reach)
			return false;
		ASickleEnemy Enemy = Cast<ASickleEnemy>(Actor);
		if (Enemy != nullptr && Enemy.bIsBeeingHitByVine)
			return true;
		AJoyButtonMashBlob Blob = Cast<AJoyButtonMashBlob>(Actor);
		if (Blob != nullptr && !ItoJoy::IsExposed(Blob))
			return false;
		return Comp.PlayerCanValidate(Player) && !Comp.GetInvulnerableStatus(Player);
	}

	void PickForMay(AHazePlayerCharacter Human, float Now)
	{
		if (!Human.IsCody())
			return;
		AActor Best;
		USceneComponent BestPart;
		float BestScore = 1000000.f;
		for (AActor Actor : CutActors)
		{
			if (IsMounted() || !IsCutJob(Actor, Human) || IsAside(Actor, Now))
				continue;
			float Reach = CutReach;
			USickleCuttableHealthComponent Comp = SickleTarget(Actor, Reach);
			const float Score = Actor.GetActorLocation().Distance(Player.ActorLocation);
			if (Score < BestScore)
			{
				Best = Actor;
				BestPart = Comp;
				BestScore = Score;
			}
		}
		if (Best != nullptr && Engage(Best, Human, "GardenSickle", "the companion May cuts it while the human Cody keeps it open"))
		{
			StartJob(Best, BestPart, EItoGardenTool::Blade);
			return;
		}
		UWaterHoseImpactContainerComponent Container = UWaterHoseImpactContainerComponent::Get(Player);
		if (UWaterHoseComponent::Get(Player) == nullptr || Container == nullptr || ItoSapWall::IsWashing())
			return;
		Best = nullptr;
		BestScore = 1000000.f;
		const FVector HumanAt = HumanLocation(Human);
		for (UWaterHoseImpactComponent Comp : Container.CollectedImpactComponents)
		{
			if (!IsWaterJob(Comp, Human) || IsAside(Comp.Owner, Now))
				continue;
			const float Score = Comp.Owner.GetActorLocation().Distance(HumanAt) + (IsWet(Comp) ? WaterReach : 0.f);
			if (Score < BestScore)
			{
				Best = Comp.Owner;
				BestPart = Comp;
				BestScore = Score;
			}
		}
		if (Best != nullptr && Engage(Best, Human, "GardenWater", "the companion May waters it for the human Cody"))
		{
			StartJob(Best, BestPart, EItoGardenTool::Hose);
			return;
		}
		for (ASubmersibleSoilPlantSprayer Soil : Sprayers)
		{
			if (!IsPaintJob(Soil, Human) || IsAside(Soil, Now))
				continue;
			if (Engage(Soil, Human, "GardenSeedSprayer", "the companion May washes the goo off the seed-sprayer soil"))
			{
				StartJob(Soil, Soil.FlowerArea, EItoGardenTool::Hose);
				return;
			}
		}
		ABossGroundPaintable Floor = ItoGardenForms::GooFloor();
		FVector Goo;
		if (Floor != nullptr && !IsAside(Floor, Now) && !HasBladeWork(Human, Now) && ItoGardenForms::NearestGoo(Floor, HumanAt, Goo)
			&& Engage(Floor, Human, "GardenGooFloor", "the companion May washes the goo off the floor around the human Cody"))
			StartJob(Floor, Floor.WaterImpactComp, EItoGardenTool::Hose);
	}

	// ------------------------------------------------------------------ what Cody does

	bool IsVineJob(AActor Actor, AHazePlayerCharacter Human) const
	{
		if (!System::IsValid(Actor) || Actor.IsActorBeingDestroyed())
			return false;
		UVineImpactComponent Comp = UVineImpactComponent::Get(Actor);
		if (Comp == nullptr || !Comp.IsValidTarget())
			return false;
		AWateringPlantActor Flower = Cast<AWateringPlantActor>(Actor);
		if (Flower != nullptr && Flower.bIsFinished)
			return false;
		ASickleEnemy Enemy = Cast<ASickleEnemy>(Actor);
		if (Enemy != nullptr && (!Enemy.IsAlive() || Enemy.IsActorDisabled()))
			return false;
		return Actor.GetActorLocation().Distance(Human.GetActorLocation()) < ReachOfVine(Actor);
	}

	// How far from May a vine target still serves her. The sap wheel bridges the whole bank to Cody's side, and the crown of the fountain
	// is whipped from above while she waits far below.
	float ReachOfVine(AActor Actor) const
	{
		if (Cast<ASickleEnemy>(Actor) != nullptr)
			return EnemyReach;
		if (Cast<AWhippableSapWheelActor>(Actor) != nullptr)
			return WheelReach;
		if (Cast<AFrogPondMainFountainWhippable>(Actor) != nullptr && ItoFountain::Find(Player.ActorLocation) && ItoFountain::IsOnCrown(Player.ActorLocation))
			return CrownRange * 2.f;
		return IsMounted() ? SeatHoseRange : VineReach;
	}

	void PickForCody(AHazePlayerCharacter Human, float Now)
	{
		if (!Human.IsMay())
			return;
		UVineComponent Own = UVineComponent::Get(Player);
		if (Own == nullptr || Own.VineActiveType != EVineActiveType::Inactive)
			return;
		AActor Best;
		UVineImpactComponent BestPart;
		float BestScore = 1000000.f;
		for (AActor Actor : VineActors)
		{
			if (!IsVineJob(Actor, Human) || IsAside(Actor, Now))
				continue;
			UVineImpactComponent Comp = UVineImpactComponent::Get(Actor);
			// A hold opens something for May; a whip only helps, so it never goes before one.
			const float Score = Actor.GetActorLocation().Distance(Human.GetActorLocation()) + (Comp.AttachmentMode == EVineAttachmentType::Whip ? VineReach : 0.f);
			if (Score < BestScore)
			{
				Best = Actor;
				BestPart = Comp;
				BestScore = Score;
			}
		}
		if (Best == nullptr)
			return;
		const bool bWhip = BestPart.AttachmentMode == EVineAttachmentType::Whip;
		if (Engage(Best, Human, "GardenVine", bWhip ? "the companion Cody whips it for the human May" : "the companion Cody holds the vine for the human May"))
			StartJob(Best, BestPart, bWhip ? EItoGardenTool::Whip : EItoGardenTool::Vine);
	}

	bool IsHolding() const
	{
		if (JobTool != EItoGardenTool::Vine)
			return false;
		UVineImpactComponent Comp = Cast<UVineImpactComponent>(JobPart);
		return Comp != nullptr && Comp.bVineAttached;
	}

	void KeepHold()
	{
		ItoGardenAim::Aim(JobTool, JobPart, ToolPoint(), true);
		if (!bDirect)
			HoldButtons(true);
	}

	// The mechanism the vine holds is finished: nothing is left to hold it for.
	bool IsResolved() const
	{
		AWateringPlantActor Flower = Cast<AWateringPlantActor>(JobActor);
		if (Flower != nullptr)
			return Flower.bIsFinished;
		AGardenBulbDoubleInteract Bulb = Cast<AGardenBulbDoubleInteract>(JobActor);
		if (Bulb != nullptr)
			return Bulb.IsDying;
		AGiantBulb Giant = Cast<AGiantBulb>(JobActor);
		if (Giant != nullptr)
			return Giant.SickleCuttableComp.Health <= 0;
		AFrogPondMainFountainWhippable Fountain = Cast<AFrogPondMainFountainWhippable>(JobActor);
		if (Fountain != nullptr)
			return Fountain.Completed;
		ASickleEnemy Enemy = Cast<ASickleEnemy>(JobActor);
		return Enemy != nullptr && !Enemy.IsAlive();
	}

	bool IsOpen() const
	{
		AVineableHatch Hatch = Cast<AVineableHatch>(JobActor);
		if (Hatch != nullptr)
			return Hatch.MoveHatchTimeLike.Value >= 0.99f;
		AVineablePlatform Platform = Cast<AVineablePlatform>(JobActor);
		if (Platform != nullptr)
			return Platform.MovePlatformTimeLike.Value >= 0.99f;
		AWhippableTreeBranch Branch = Cast<AWhippableTreeBranch>(JobActor);
		if (Branch != nullptr)
			return Branch.WhipConnectedTimelike.Value >= 0.99f;
		AWhippableSapWheelActor Wheel = Cast<AWhippableSapWheelActor>(JobActor);
		return Wheel != nullptr && Wheel.bHasBeenWhipped && FMath::Abs(Wheel.RotationRoot.RelativeRotation.Roll - Wheel.EndRoll) < 2.f;
	}

	// May is through once she stands well away on her own feet, not on what the vine holds. Being far or in the air is no reason to let go.
	bool HumanLeft(AHazePlayerCharacter Human, float Now)
	{
		const float Reach = ReachOfVine(JobActor) * ReleaseMargin;
		if (Cast<AWhippableSapWheelActor>(JobActor) != nullptr && IsOpen() && Human.ActorLocation.Distance(Player.ActorLocation) < WheelCrossed)
			return true;
		UHazeMovementComponent Move = UHazeMovementComponent::Get(Human);
		const bool bUses = Move == nullptr || !Move.IsGrounded() || Move.DownHit.Actor == JobActor || Human.GetAttachParentActor() != nullptr;
		if (bUses || JobActor.GetActorLocation().Distance(Human.GetActorLocation()) < Reach)
		{
			HumanLeftAt = -1.f;
			return false;
		}
		if (HumanLeftAt < 0.f)
			HumanLeftAt = Now;
		return Now - HumanLeftAt > ReleaseAfter;
	}

	// ------------------------------------------------------------------ the job

	// The first action on a mechanism goes through the shared gate (log, HUD note); later ones re-check its switches only.
	bool Engage(AActor Target, AHazePlayerCharacter Human, FString Family, FString Note)
	{
		UObject Left = ItoAssist::CurrentMechanism();
		if (Cast<ABossGroundPaintable>(Left) != nullptr || Cast<AJoyButtonMashBlob>(Left) != nullptr)
			LetGoFor(Target, "the companion goes to " + ItoLog::Describe(Target));
		if (ItoAssist::IsBusy() && !ItoAssist::Owns(Target) && !IsMounted())
			return false;
		if (Engaged.Contains(Target))
			return ItoSolo::ShouldAdapt(Target, Family) && (ItoConfig::IsOn(ItoConfig::AutoCompanion) || ItoAssist::IsAssistWindowOpen())
				&& ItoCoop::IsAvailable(Player) && ItoCoop::IsAvailable(Human);
		if (ItoCoop::CompanionFor(Target, Human, Family, Note) != Player)
			return false;
		Engaged.Add(Target);
		return true;
	}

	// The need of a dropped Garden job would keep the lease until it lapses, and whatever comes next would be refused meanwhile.
	void LetGoFor(AActor Target, FString Why)
	{
		if (ItoAssist::IsBusy() && !ItoAssist::Owns(Target) && ItoAssist::CurrentFamily().StartsWith("GardenAbility"))
			ItoCoopTask::Yield(ItoAssist::CurrentMechanism(), Why);
	}

	void ClearJob()
	{
		JobActor = nullptr;
		JobPart = nullptr;
		JobTool = EItoGardenTool::None;
		bSpot = false;
		bWhipping = false;
		bDirect = false;
		HumanLeftAt = -1.f;
	}

	void StartJob(AActor Actor, USceneComponent Part, EItoGardenTool Tool)
	{
		ClearJob();
		JobActor = Actor;
		JobPart = Part;
		JobTool = Tool;
		Tries = 0;
		JobAt = Time::GetGameTimeSeconds();
		ProgressAt = JobAt;
		Progress = -1.f;
		ItoLog::Info("Garden", "companion " + ItoLog::PlayerName(Player) + " " + JobRole() + ": " + ItoLog::Describe(Actor));
	}

	void DropJob(FString Why)
	{
		Lower();
		if (bDirect && JobTool == EItoGardenTool::Vine)
		{
			UVineImpactComponent Comp = Cast<UVineImpactComponent>(JobPart);
			if (Comp != nullptr && Comp != GetVineImpactComponent(Player))
				Comp.VineDisconnected();
		}
		if (System::IsValid(JobActor))
			ItoLog::Info("Garden", "companion " + ItoLog::PlayerName(Player) + " " + JobRole() + " no more on " + ItoLog::Describe(JobActor) + ": " + Why);
		ClearJob();
	}

	void Lower()
	{
		ItoGardenAim::Lower();
		if (bFireDown)
			Player.SetCapabilityActionState(ActionNames::WeaponFire, EHazeActionState::Inactive);
		if (bAimDown)
			Player.SetCapabilityActionState(ActionNames::WeaponAim, EHazeActionState::Inactive);
		if (JobTool == EItoGardenTool::Blade)
			Player.SetCapabilityActionState(GardenSickle::SickleAttack, EHazeActionState::Inactive);
		bFireDown = false;
		bAimDown = false;
	}

	void HoldButtons(bool bFire)
	{
		Player.SetCapabilityActionState(ActionNames::WeaponAim, EHazeActionState::Active);
		bAimDown = true;
		if (bFire)
			Player.SetCapabilityActionState(ActionNames::WeaponFire, EHazeActionState::Active);
		else if (bFireDown)
			Player.SetCapabilityActionState(ActionNames::WeaponFire, EHazeActionState::Inactive);
		bFireDown = bFire;
	}

	bool IsWanted(AHazePlayerCharacter Human, float Now)
	{
		if (!System::IsValid(JobActor) || JobActor.IsActorBeingDestroyed())
			return false;
		if (JobTool == EItoGardenTool::Blade)
		{
			if (Cast<AJoyButtonMashBlob>(JobActor) != nullptr ? ItoJoy::WantedBlob(HasBladeWork(Human, Now), JobActor) == JobActor : IsCutJob(JobActor, Human))
				return true;
			USickleCuttableHealthComponent Blade = Cast<USickleCuttableHealthComponent>(JobPart);
			if (Blade != nullptr && (Blade.bOwnerIsDead || Blade.Health <= 0))
				ItoCoopTask::Confirm(JobActor, "sickle target defeated");
			return false;
		}
		if (JobTool == EItoGardenTool::Hose)
			return IsWaterWanted(Human, Now);
		if (IsResolved())
		{
			ItoCoopTask::Confirm(JobActor, "held target resolved");
			return false;
		}
		UVineImpactComponent VinePart = Cast<UVineImpactComponent>(JobPart);
		if (VinePart == nullptr || !VinePart.IsValidTarget())
			return false;
		if (IsHolding())
		{
			if (IsOpen())
				ItoCoopTask::Observe(JobActor, "vine mechanism reached its open position");
			return !HumanLeft(Human, Now);
		}
		if (bWhipping)
			return true;
		const bool bWhip = VinePart.AttachmentMode == EVineAttachmentType::Whip;
		return IsVineJob(JobActor, Human) && bWhip == (JobTool == EItoGardenTool::Whip);
	}

	bool IsWaterWanted(AHazePlayerCharacter Human, float Now)
	{
		ASubmersibleSoil Soil = Cast<ASubmersibleSoil>(JobActor);
		if (Soil != nullptr && Soil.SoilIsActive())
		{
			ItoCoopTask::Confirm(JobActor, "the soil is ready for Cody");
			return false;
		}
		if (IsPaint())
			return IsPaintJob(Cast<ASubmersibleSoilPlantSprayer>(JobActor), Human);
		ABossGroundPaintable Floor = Cast<ABossGroundPaintable>(JobActor);
		if (Floor != nullptr)
		{
			FVector Goo;
			return Floor.Active && ItoGardenForms::NearestGoo(Floor, HumanLocation(Human), Goo) && !HasBladeWork(Human, Now) && !ItoJoy::SoilWantsWater();
		}
		UWaterHoseImpactComponent Comp = Cast<UWaterHoseImpactComponent>(JobPart);
		if (Comp == nullptr)
			return false;
		if (!NeedsWater(Comp))
		{
			ItoCoopTask::Confirm(JobActor, "fully watered");
			return false;
		}
		return IsWaterJob(Comp, Human) && !DriestElsewhere(Comp, Human, Now);
	}

	// Goo never runs out while the plants spit it: an enemy or an open bulb ends the washing.
	bool HasBladeWork(AHazePlayerCharacter Human, float Now)
	{
		for (AActor Actor : CutActors)
		{
			if (IsCutJob(Actor, Human) && !IsAside(Actor, Now))
				return true;
		}
		return false;
	}

	// This plant is wet and another one by the human is dry: the hose goes over there.
	bool DriestElsewhere(UWaterHoseImpactComponent Comp, AHazePlayerCharacter Human, float Now)
	{
		if (Comp.CurrentWaterLevel < WetEnough)
			return false;
		UWaterHoseImpactContainerComponent Container = UWaterHoseImpactContainerComponent::Get(Player);
		for (UWaterHoseImpactComponent Other : Container.CollectedImpactComponents)
		{
			if (Other != Comp && IsWaterJob(Other, Human) && !IsWet(Other) && !IsAside(Other.Owner, Now))
				return true;
		}
		return false;
	}

	bool IsPaint() const
	{
		return Cast<ASubmersibleSoilPlantSprayer>(JobActor) != nullptr && Cast<UWaterHoseImpactComponent>(JobPart) == nullptr;
	}

	FString JobFamily() const
	{
		if (Cast<AJoyButtonMashBlob>(JobActor) != nullptr)
			return JoyFamily;
		if (JobTool == EItoGardenTool::Blade)
			return "GardenAbilityCut";
		if (JobTool == EItoGardenTool::Hose)
			return IsPaint() ? "GardenAbilityPaint" : "GardenAbilityWater";
		return "GardenAbilityVine";
	}

	FString JobRole() const
	{
		if (JobTool == EItoGardenTool::Blade)
			return Cast<ASickleEnemy>(JobActor) != nullptr ? "fights with the sickle" : "cuts the exposed target";
		if (JobTool == EItoGardenTool::Hose)
			return IsPaint() || Cast<ABossGroundPaintable>(JobActor) != nullptr ? "washes the goo away" : "waters the plant";
		return JobTool == EItoGardenTool::Whip ? "whips the target" : "holds the vine";
	}

	FString JobAwaited() const
	{
		if (JobTool == EItoGardenTool::Blade)
			return "sickle health exhausted";
		if (JobTool == EItoGardenTool::Hose)
		{
			if (ItoFountain::IsHole(JobActor))
				return "Cody on the raised plate";
			return IsPaint() ? "the soil water threshold" : "the plant fully watered";
		}
		return JobTool == EItoGardenTool::Whip ? "the whip landing" : "the target to close or finish";
	}

	int JobPriority() const
	{
		if (JobTool == EItoGardenTool::Blade)
			return 40;
		if (JobTool == EItoGardenTool::Hose)
			return IsPaint() ? 15 : 20;
		return 25;
	}

	FVector ToolPoint() const
	{
		ABossGroundPaintable Floor = Cast<ABossGroundPaintable>(JobActor);
		if (Floor != nullptr)
		{
			FVector Goo = HumanLocation(Player.OtherPlayer);
			ItoGardenForms::NearestGoo(Floor, HumanLocation(Player.OtherPlayer), Goo);
			return Goo;
		}
		ABossRoomSubmersibleSoil Bed = Cast<ABossRoomSubmersibleSoil>(JobActor);
		if (Bed != nullptr)
			return ItoJoy::PoundPlace(Bed);
		UWaterHoseImpactComponent Wet = Cast<UWaterHoseImpactComponent>(JobPart);
		if (Wet != nullptr)
			return Wet.GetTransformFor(Player).Location;
		UVineImpactComponent Hook = Cast<UVineImpactComponent>(JobPart);
		if (Hook != nullptr)
			return Hook.GetTransformFor(Player).Location;
		USickleCuttableComponent Open = Cast<USickleCuttableComponent>(JobPart);
		if (Open != nullptr)
			return Open.GetTransformFor(Player).Location;
		return JobPart.WorldLocation;
	}

	bool InView(FVector From, FVector Point) const
	{
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Player.OtherPlayer);
		if (Player.GetAttachParentActor() != nullptr)
			Ignore.Add(Player.GetAttachParentActor());
		FHitResult Hit;
		if (!System::LineTraceSingle(From, Point, ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Hit, true) || !Hit.bBlockingHit)
			return true;
		return Hit.Actor == JobActor || Hit.ImpactPoint.Distance(Point) < 120.f;
	}

	// Where the ability reaches the target from: where the companion stands, where the human stands, then the places around the target, the
	// nearest one to the companion first. Each failed try skips one of them.
	bool FindSpot(AHazePlayerCharacter Human)
	{
		const FVector Point = ToolPoint();
		const FVector Lift = Player.MovementWorldUp * ItoGardenAim::ChestHeight;
		const bool bHose = JobTool == EItoGardenTool::Hose;
		const bool bCrown = Cast<AFrogPondMainFountainWhippable>(JobActor) != nullptr;
		const bool bInside = ItoFountain::IsHole(JobActor);
		const float Range = bCrown ? CrownRange : (bHose ? HoseRange : VineRange);
		int Skip = Tries;
		const FVector Ahead = FVector::ForwardVector;
		TArray<FVector> Places;
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Human);
		for (int Index = 0; Index < (bHose ? 24 : 16); ++Index)
		{
			const FVector Side = Ahead.RotateAngleAxis(Index * 45.f, FVector::UpVector) * (900.f + int(Index / 8) * 600.f);
			FHitResult Ground;
			if (!System::LineTraceSingle(Point + Side + FVector(0.f, 0.f, 300.f), Point + Side - FVector(0.f, 0.f, 1500.f), ETraceTypeQuery::Visibility, false, Ignore,
				EDrawDebugTrace::None, Ground, true) || !Ground.bBlockingHit || Ground.ImpactNormal.Z <= 0.7f || Cast<AHazeCharacter>(Ground.Actor) != nullptr)
				continue;
			int At = 0;
			while (At < Places.Num() && Places[At].Distance(Player.ActorLocation) < Ground.ImpactPoint.Distance(Player.ActorLocation))
				At += 1;
			Places.Insert(Ground.ImpactPoint, At);
		}
		// Across the pipe or far below the human is no help: only the companion's own side counts there.
		if (!bInside && !bCrown)
			Places.Insert(HumanLocation(Human), 0);
		Places.Insert(Player.ActorLocation, 0);
		for (FVector Place : Places)
		{
			if (Place.Distance(Point) > Range || !InView(Place + Lift, Point))
				continue;
			if (Skip > 0)
			{
				Skip -= 1;
				continue;
			}
			Spot = Place;
			return true;
		}
		Spot = bInside ? ItoFountain::InsidePlace() : (bCrown ? Player.ActorLocation : HumanLocation(Human));
		return false;
	}

	FVector BladeSpot() const
	{
		const FVector Point = ToolPoint();
		ASickleEnemy Enemy = Cast<ASickleEnemy>(JobActor);
		FVector Away = Player.ActorLocation - Point;
		if (Enemy != nullptr && Enemy.bIsBeeingHitByVine)
			Away = Point - Player.OtherPlayer.ActorLocation;
		Away.Z = 0.f;
		const FVector Beside = Away.GetSafeNormal() * BehindEnemy;
		if (Enemy != nullptr)
			return Enemy.ActorLocation + Beside;
		return Point + Beside;
	}

	void Work(AHazePlayerCharacter Human, float Now)
	{
		AJoyButtonMashBlob Blob = Cast<AJoyButtonMashBlob>(JobActor);
		if (Blob != nullptr)
		{
			WorkBlob(Blob, Now);
			return;
		}
		const bool bBlade = JobTool == EItoGardenTool::Blade;
		const bool bFight = Cast<ASickleEnemy>(JobActor) != nullptr;
		if (bBlade)
			Spot = BladeSpot();
		else if (!bSpot)
			bSpot = FindSpot(Human);
		const bool bSeat = IsMounted();
		const bool bThere = bSeat ? ReachesFromSeat() : ItoCoopTask::Post(JobActor, JobFamily(), bFight ? "fights beside the companion" : "does the other half", JobRole(), JobAwaited(), Spot,
			bBlade ? BladeRange : 150.f, !bFight, JobPriority());
		if (IsHolding())
		{
			KeepHold();
			return;
		}
		if (!bThere || (!bSeat && !ItoCoopTask::CanAct(JobActor)))
		{
			Lower();
			ProgressAt = Now;
			if (Now - JobAt > JobLimit)
			{
				PutAside(JobActor, Now + SetAside);
				DropJob("not reached within " + int(JobLimit) + " s");
			}
			return;
		}
		JobAt = Now;
		if (bBlade)
			Cut(Now);
		else if (JobTool == EItoGardenTool::Hose)
			Water(Now);
		else
			Vine(Now);
		if (JobActor != nullptr && Now - ProgressAt > StallTime)
			TryElsewhere(bFight, Now);
	}

	bool ReachesFromSeat() const
	{
		const FVector Point = ToolPoint();
		const FVector Chest = ItoGardenAim::Chest(Player);
		return Chest.Distance(Point) < (JobTool == EItoGardenTool::Hose ? SeatHoseRange : SeatVineRange) && InView(Chest, Point);
	}

	void TryElsewhere(bool bFight, float Now)
	{
		ProgressAt = Now;
		Tries += 1;
		bSpot = false;
		Lower();
		if (Tries < SpotTries)
		{
			ItoLog::Info("Garden", "no effect on " + ItoLog::Describe(JobActor) + " from here; place " + (Tries + 1) + " of " + SpotTries);
			return;
		}
		if (bFight)
		{
			PutAside(JobActor, Now + SetAside);
			DropJob("no effect on this enemy");
			return;
		}
		if (Tries == SpotTries)
			ItoLog::Info("Garden", "the ability does not reach " + ItoLog::Describe(JobActor) + "; its original impact is applied from the station");
		bSpot = true;
		ActDirectly(Now);
	}

	void NoteProgress(float Value, float Now)
	{
		if (FMath::Abs(Value - Progress) < 0.005f)
			return;
		Progress = Value;
		ProgressAt = Now;
	}

	void Water(float Now)
	{
		UWaterHoseComponent Hose = UWaterHoseComponent::Get(Player);
		if (IsPaint())
		{
			ASubmersibleSoilPlantSprayer Soil = Cast<ASubmersibleSoilPlantSprayer>(JobActor);
			USeedSprayerWitherSimulationContainerComponent Colors = USeedSprayerWitherSimulationContainerComponent::Get(Player);
			if (Colors == nullptr || Colors.ColorSystem == nullptr)
				return;
			NoteProgress(Colors.ColorSystem.GetSoilWateredPercentage(Soil), Now);
			if (Now >= NextSweep)
			{
				NextSweep = Now + SweepInterval;
				PaintIndex += 1;
			}
			ItoGardenAim::Aim(JobTool, JobPart, SweepPoint(Soil.FlowerArea.GetWorldLocation(), Soil.FlowerArea.GetScaledBoxExtent()), true);
			HoldButtons(Hose.bWaterHoseActive);
			return;
		}
		UWaterHoseImpactComponent Comp = Cast<UWaterHoseImpactComponent>(JobPart);
		if (Cast<ABossGroundPaintable>(JobActor) != nullptr)
		{
			ProgressAt = Now;
			const FVector Goo = ToolPoint();
			if (Player.ActorLocation.Distance(Goo) > HoseRange)
				bSpot = false;
			ItoGardenAim::Aim(JobTool, JobPart, Goo, true);
			HoldButtons(Hose.bWaterHoseActive);
			return;
		}
		NoteProgress(Comp.CurrentWaterLevel, Now);
		// Some targets only want the water on them and never fill.
		if (Comp.FillSpeed <= 0.f && Comp.bBeeingHitByWater && Tries < SpotTries)
			ProgressAt = Now;
		if (Comp.CurrentWaterLevel >= WetEnough && Comp.bFullyWatered)
		{
			ProgressAt = Now;
			Lower();
			return;
		}
		ItoGardenAim::Aim(JobTool, JobPart, ToolPoint(), true);
		HoldButtons(Hose.bWaterHoseActive);
	}

	void Cut(float Now)
	{
		USickleCuttableHealthComponent Comp = Cast<USickleCuttableHealthComponent>(JobPart);
		USickleComponent Sickle = USickleComponent::Get(Player);
		if (Sickle == nullptr)
			return;
		NoteProgress(float(Comp.Health), Now);
		ItoGardenAim::Aim(JobTool, JobPart, ToolPoint(), true);
		if (!Comp.PlayerCanValidate(Player) || Comp.GetInvulnerableStatus(Player))
		{
			Player.SetCapabilityActionState(GardenSickle::SickleAttack, EHazeActionState::Inactive);
			return;
		}
		if (Now < NextPress || !Sickle.bCanActiveNextAttack)
			return;
		NextPress = Now + CutInterval;
		if (Cast<AJoyButtonMashBlob>(JobActor) != nullptr)
			ItoJoy::NoteSwing();
		Player.SetCapabilityActionState(GardenSickle::SickleAttack, EHazeActionState::Active);
	}

	void Vine(float Now)
	{
		UVineComponent Own = UVineComponent::Get(Player);
		UVineImpactComponent Comp = Cast<UVineImpactComponent>(JobPart);
		if (JobTool == EItoGardenTool::Whip)
		{
			if (Own.VineActiveType != EVineActiveType::Inactive)
			{
				bWhipping = true;
				ProgressAt = Now;
			}
			else if (bWhipping)
			{
				EndWhip(Now);
				return;
			}
		}
		ItoGardenAim::Aim(JobTool, JobPart, ToolPoint(), true);
		HoldButtons(Own.VineActiveType != EVineActiveType::Inactive || (Own.bCanActivateVine && Own.GetValidVineImpactComponent() == Comp));
	}

	void EndWhip(float Now)
	{
		ItoCoopTask::Confirm(JobActor, "whipped");
		PutAside(JobActor, Now + (Cast<ASickleEnemy>(JobActor) != nullptr ? EnemyWhipCooldown : WhipCooldown));
		DropJob("the whip landed");
	}

	// The last resort once the ability had no effect from three places: the same impact call the projectile, the blade or the vine
	// makes, behind the same gates. Never against enemies.
	void ActDirectly(float Now)
	{
		if (JobTool == EItoGardenTool::Hose)
		{
			UWaterHoseImpactComponent Wet = Cast<UWaterHoseImpactComponent>(JobPart);
			ProgressAt = Now - StallTime + WaterTime * 0.5f;
			if (Wet == nullptr)
			{
				USeedSprayerWitherSimulationContainerComponent Colors = USeedSprayerWitherSimulationContainerComponent::Get(Player);
				ASubmersibleSoilPlantSprayer Soil = Cast<ASubmersibleSoilPlantSprayer>(JobActor);
				PaintIndex += 1;
				if (Colors != nullptr && Colors.ColorSystem != nullptr)
					PaintOnce(Colors.ColorSystem, Soil, SweepPoint(Soil.FlowerArea.GetWorldLocation(), Soil.FlowerArea.GetScaledBoxExtent()));
			}
			else if (Wet.PlayerCanValidate(Player) && NeedsWater(Wet))
				Wet.BeginHitByWater(WaterTime);
			return;
		}
		if (JobTool == EItoGardenTool::Blade)
		{
			USickleCuttableHealthComponent Open = Cast<USickleCuttableHealthComponent>(JobPart);
			ProgressAt = Now - StallTime + CutInterval;
			if (Open.PlayerCanValidate(Player) && !Open.GetInvulnerableStatus(Player))
				Open.ApplyDamage(CutDamage, Player, false);
			return;
		}
		UVineImpactComponent Comp = Cast<UVineImpactComponent>(JobPart);
		if (!Comp.IsValidTarget())
			return;
		if (JobTool == EItoGardenTool::Whip)
		{
			Comp.VineHit();
			EndWhip(Now);
			return;
		}
		Comp.VineConnected();
		bDirect = Comp.bVineAttached;
	}

	FVector SweepPoint(FVector Origin, FVector Extent)
	{
		const int Columns = FMath::Max(1, int(2.f * Extent.X / PaintStep) + 1);
		const int Rows = FMath::Max(1, int(2.f * Extent.Y / PaintStep) + 1);
		PaintIndex = PaintIndex % (Columns * Rows);
		const float X = -Extent.X + (float(PaintIndex % Columns) + 0.5f) * (2.f * Extent.X / Columns);
		const float Y = -Extent.Y + (float(PaintIndex / Columns) + 0.5f) * (2.f * Extent.Y / Rows);
		return Origin + FVector(X, Y, 0.f);
	}

	// Same calls as SubmersibleSoilMayWaterCapability.ApplyWaterImpactToSeedSprayerSoil.
	void PaintOnce(ASeedSprayerWitherSimulation ColorSystem, ASubmersibleSoilPlantSprayer Soil, FVector Point)
	{
		ColorSystem.PaintWaterOnLocation(Point, PaintRadius);
		ColorSystem.UpdateFullyPlanted(Soil);
		ColorSystem.UpdatePercentageEvents(Soil);
		if (!Soil.SoilIsActive())
		{
			const float Alpha = ColorSystem.GetSoilWateredPercentage(Soil);
			if (Alpha >= Soil.RequierdPercentageForFullyWatered)
				Soil.NetSetActiveAmount(1.f);
			else
				Soil.SetActiveAmount(Alpha);
		}
		if (Soil.ShouldApplyWaterImpact())
			Soil.NetApplyWaterImpact();
	}

	bool DrivePlant(AHazePlayerCharacter Human, float Now)
	{
		UControllablePlantsComponent Plants = UControllablePlantsComponent::Get(Player);
		if (Plants == nullptr)
			return false;
		if (System::IsValid(Completed) && Completed.ActorLocation.Distance(Human.ActorLocation) > 2400.f)
			Completed = nullptr;
		if (Plants.CurrentPlant != nullptr || Plants.bEnterSoil)
		{
			ItoCompanionMove::Release(MoveOwner, "in the soil");
			if (ItoJoy::SoilIsReady() && Plants.CurrentPlant != nullptr && !ItoGardenPlant::IsAskedToLeave(Plants.CurrentPlant))
				ItoGardenPlant::AskToLeave(Plants.CurrentPlant);
			if (ItoGardenPlant::IsAskedToLeave(Plants.CurrentPlant))
			{
				DismissedAt = Now;
				return true;
			}
			if (Plants.ActivatingSoil != nullptr)
			{
				Entered = Cast<ASubmersibleSoil>(Plants.ActivatingSoil.Owner);
				if (System::IsValid(Entered) && !PlantFamily(Entered).IsEmpty())
					ItoCoopTask::Drive(Entered, PlantFamily(Entered), "advances as May", ItoGardenForms::ActionOf(Plants.CurrentPlant), "plant objective", 50);
			}
			return true;
		}
		if (Entered != nullptr)
		{
			if (ItoCoopTask::IsActive(Entered) && UItoCoopTaskState::Get().bConfirmed)
				Completed = Entered;
			Entered = nullptr;
		}
		if (ItoRecall::IsPending() || Now - DismissedAt < DismissedFor)
			return false;
		for (AActor Actor : PlantBeds)
		{
			ASubmersibleSoil Bed = Cast<ASubmersibleSoil>(Actor);
			if (!System::IsValid(Bed) || Bed.IsActorBeingDestroyed())
				continue;
			const FString Family = PlantFamily(Bed);
			if (Family.IsEmpty())
				continue;
			const bool bStalk = Family == "GardenAbilityBean";
			const bool bBeside = Player.ActorLocation.Distance(Bed.ActorLocation) < StalkReach;
			if (bStalk && bBeside && ItoGardenPlant::WaitsForGate(Bed, Human))
			{
				// Between the two trips Cody stays by the soil while May opens the gate.
				ItoCoopTask::Post(Bed, Family, "opens the gate by watering the flower", "waits by the soil for the second trip", "the gate to open",
					Bed.SoilMesh.WorldLocation, 250.f, true, 35);
				return true;
			}
			if (Bed == Completed && !bStalk && !(Family == "GardenAbilityTurret" && HasEnemyNear(Bed.ActorLocation)))
				continue;
			const bool bSeeds = Family == "GardenAbilitySeeds";
			if (!Bed.IsWaterable() || !Bed.SoilComp.bCanEnterSoil || !Bed.SoilComp.PlantClass.IsValid() || (!bSeeds && !Bed.SoilIsActive()))
				continue;
			FVector Entry = Bed.SoilMesh.WorldLocation;
			if (bSeeds && !WashedEntry(Cast<ASubmersibleSoilPlantSprayer>(Bed), Human, Entry))
				continue;
			if (bStalk && ItoGardenPlant::LegOf(Bed, Human) < 0)
				continue;
			const float Away = Human.ActorLocation.Distance(Entry);
			const bool bNear = Away < (ItoCoopTask::IsActive(Bed) ? 3200.f : 1600.f);
			if (!bNear && !(bStalk && bBeside && Away < StalkReach * 2.f))
				continue;
			if (Family == "GardenAbilityBush" && !CanGroundPoundIntoSneakyBush(Player))
				continue;
			if (!ItoCoopTask::Post(Bed, Family, "approaches the active soil", "enters the soil as Cody", "Cody to possess the plant",
				Entry, 100.f, true, 35) || !ItoCoopTask::CanAct(Bed))
			{
				if (ItoCoopTask::IsActive(Bed))
					return true;
				continue;
			}
			EnterBed(Bed, Entry, Now);
			return true;
		}
		return false;
	}

	// The original jump and ground pound onto the soil; its landing call is made for him only if the pound missed.
	void EnterBed(ASubmersibleSoil Bed, FVector Soil, float Now)
	{
		ItoCompanionMove::MoveToward(MoveOwner, "entering the soil", Soil, false, 30.f);
		if (Now - EntryAt > 5.f)
		{
			EntryAt = Now;
			PoundAt = Now;
			ItoCompanionMove::Pound(MoveOwner, "ground pound into the soil");
			return;
		}
		// Applied under the earth, the landing would put the plant below it.
		if (Now - PoundAt < 2.5f || Player.ActorLocation.Distance(Soil) > 250.f || Player.ActorLocation.Z < Soil.Z - 60.f)
			return;
		PoundAt = Now;
		Entered = Bed;
		ItoLog::Info("Garden", "the pound missed " + ItoLog::Describe(Bed) + "; its landing is applied");
		Bed.SoilComp.GroundPounded(Player);
	}

	bool HasEnemyNear(FVector At) const
	{
		for (AActor Actor : VineActors)
		{
			ASickleEnemy Enemy = Cast<ASickleEnemy>(Actor);
			if (System::IsValid(Enemy) && Enemy.IsAlive() && !Enemy.IsActorDisabled() && Enemy.ActorLocation.Distance(At) < ArenaReach)
				return true;
		}
		return false;
	}

	// The seed sprayer stands on washed ground only: Cody enters where May already cleaned the area.
	bool WashedEntry(ASubmersibleSoilPlantSprayer Soil, AHazePlayerCharacter Human, FVector& OutEntry)
	{
		USeedSprayerWitherSimulationContainerComponent Colors = USeedSprayerWitherSimulationContainerComponent::Get(Player);
		UItoGardenFormState Form = UItoGardenFormState::Get();
		if (Soil == nullptr || Form == nullptr || Soil.bHasBeenFullyPlanted || Colors == nullptr || Colors.ColorSystem == nullptr
			|| Colors.ColorSystem.GetSoilWateredPercentage(Soil) < WashedEnough)
			return false;
		const float Now = Time::GetGameTimeSeconds();
		if (EntrySoil == Soil && Now - EntryChosenAt < EntryLimit && IsWashed(Colors.ColorSystem, EntryPlace))
		{
			OutEntry = EntryPlace;
			return true;
		}
		if (EntrySoil == Soil)
			Form.Blocked.Add(EntryPlace);
		else if (Now - Form.BlockedAt > ItoGardenForms::ForgetBlocked)
			Form.Blocked.Empty();
		EntrySoil = nullptr;
		Form.BlockedAt = Now;
		for (int Try = 0; Try < 6; ++Try)
		{
			FVector Place;
			if (!ItoGardenForms::NextUnsown(Form, Colors.ColorSystem, Soil, Human.ActorLocation, Place))
			{
				Form.Blocked.Empty();
				return false;
			}
			const FVector Inside = InsideArea(Place, Soil.FlowerArea.GetWorldLocation(), Soil.FlowerArea.GetScaledBoxExtent());
			FVector Top;
			if (IsWashed(Colors.ColorSystem, Inside) && ItoGardenForms::SoilSurface(Soil, nullptr, Inside, Top))
			{
				EntrySoil = Soil;
				EntryPlace = Top;
				EntryChosenAt = Now;
				OutEntry = Top;
				return true;
			}
			Form.Blocked.Add(Place);
		}
		return false;
	}

	// The sprayer cannot move from a place that is mostly goo.
	bool IsWashed(ASeedSprayerWitherSimulation ColorSystem, FVector Place) const
	{
		return ColorSystem.AreaHasBeenWatered(Place, ColorSystem.GetCpuDataSize().Size() + 50.f, 0.6f);
	}

	FVector InsideArea(FVector Place, FVector Center, FVector Extent) const
	{
		const float X = FMath::Max(0.f, Extent.X - EntryEdge);
		const float Y = FMath::Max(0.f, Extent.Y - EntryEdge);
		return FVector(FMath::Clamp(Place.X, Center.X - X, Center.X + X), FMath::Clamp(Place.Y, Center.Y - Y, Center.Y + Y), Place.Z);
	}

	// The soil under Joy: the human May watered it, so Cody pounds in and takes the controls.
	bool EnterBossSoil(AHazePlayerCharacter Human, float Now)
	{
		for (AActor Actor : BossBeds)
		{
			ABossRoomSubmersibleSoil Bed = Cast<ABossRoomSubmersibleSoil>(Actor);
			if (!System::IsValid(Bed) || !Bed.bIsUsable || Bed.ActorLocation.Distance(Human.ActorLocation) > ArenaReach)
				continue;
			const FVector Soil = ItoJoy::PoundPlace(Bed);
			LetGoFor(Bed, "the soil under Joy is ready");
			if (!ItoCoopTask::Post(Bed, "GardenAbilityJoy", "waters the soil under Joy", "enters the soil and takes control of Joy", "Cody inside the soil", Soil, PoundReach, true, JoyPriority)
				|| !ItoCoopTask::CanAct(Bed))
			{
				Pounds = 0;
				ItoJoy::NoteJoy("goes to the soil", "Cody at the pound spot");
				return true;
			}
			ItoJoy::NoteJoy("ground pounds, try " + (Pounds + 1), "the soil to take Cody in");
			ItoCompanionMove::MoveToward(MoveOwner, "entering the soil", Soil, false, 30.f);
			if (Now - PoundAt < PoundEvery)
				return true;
			PoundAt = Now;
			Pounds += 1;
			if (Pounds <= PoundTries)
			{
				ItoCompanionMove::Pound(MoveOwner, "ground pound into the soil");
				return true;
			}
			Pounds = 0;
			ItoLog::Info("Joy", "the pound missed the soil " + PoundTries + " times; its original landing call is made");
			Bed.GroundPounded(Player);
			return true;
		}
		return false;
	}

	// Inside Joy Cody only mashes, whoever took him there: no vine, no walk, no other task.
	bool StayInJoy()
	{
		if (!ItoJoy::IsInside(Player) || !ItoJoy::IsFight())
			return false;
		if (JobActor != nullptr)
			DropJob("Cody is inside Joy");
		ABossRoomSubmersibleSoil Bed = UItoJoyState::Get().Soil;
		LetGoFor(Bed, "Cody is inside Joy");
		ItoCompanionMove::Release(MoveOwner, "inside Joy");
		AActor Seat;
		if (ItoCoop::SeatOf(Player, Seat).IsEmpty())
			ItoCoop::EnterSeat(Player, Bed, "boss soil");
		ItoJoy::NoteJoy("controls Joy with the original button mash", "May to cut the blob");
		return true;
	}

	// ------------------------------------------------------------------ the blobs of Joy

	void TakeBlob(AHazePlayerCharacter Human, float Now)
	{
		if (!Player.IsMay() || USickleComponent::Get(Player) == nullptr || ItoRecall::IsPending())
			return;
		AJoyButtonMashBlob Blob = ItoJoy::WantedBlob(HasBladeWork(Human, Now), JobActor);
		if (Blob == nullptr || Blob == JobActor)
			return;
		if (JobActor != nullptr)
			DropJob("the blob of Joy comes first");
		LetGoFor(Blob, "the blob of Joy comes first");
		if (!Engage(Blob, Human, "GardenSickle", "the companion May cuts the blob while the human Cody keeps mashing"))
			return;
		StartJob(Blob, Blob.SickleHealthComponent, EItoGardenTool::Blade);
		StandTry = 0;
		StandBest = -1.f;
		Grapples = 0;
		bSpot = false;
	}

	void WorkBlob(AJoyButtonMashBlob Blob, float Now)
	{
		if (ItoJoy::IsRiding(Player))
		{
			ItoCoopTask::Post(Blob, JoyFamily, "keeps mashing", "rides the rail behind Joy", "May on the bench", Spot, StandReach, true, JoyPriority, true);
			ItoJoy::NoteJoy("rides the original rail", "the jump at its end");
			ProgressAt = Now;
			StandBest = -1.f;
			bSpot = false;
			return;
		}
		if (ItoJoy::NeedsClimb(Blob, Player.ActorLocation) && Grapples < GrappleTries)
		{
			ClimbToBlob(Blob, Now);
			return;
		}
		if (!bSpot || StandPoint.Distance(Blob.SickleHealthComponent.WorldLocation) > StandDrift)
		{
			StandPoint = Blob.SickleHealthComponent.WorldLocation;
			bSpot = ItoJoy::FindStand(Blob, Player.ActorLocation, StandTry, Spot);
		}
		if (!bSpot)
		{
			Lower();
			ItoJoy::NoteJoy("finds no floor in front of the " + ItoJoy::BlobName(Blob), "Joy to move it over the floor");
			return;
		}
		if (!ReachForBlob(Blob, StandReach, "cuts the blob with the sickle", Now))
			return;
		if (!ItoJoy::IsExposed(Blob))
		{
			Lower();
			ProgressAt = Now;
			ItoJoy::NoteJoy("stands by the " + ItoJoy::BlobName(Blob), "Cody's mash to open it");
			return;
		}
		const FVector Point = ToolPoint();
		if (!ItoJoy::IsInReach(Blob, Player.ActorLocation) || (Point.Z - Player.ActorLocation.Z > ItoJoy::EasyRise && !InView(ItoGardenAim::Chest(Player), Point)))
		{
			ItoJoy::NoteJoy("stands by the " + ItoJoy::BlobName(Blob), "the blob within the original sickle range");
			ChangeStand(Now);
			return;
		}
		ItoJoy::NoteJoy("cuts the " + ItoJoy::BlobName(Blob), "");
		Cut(Now);
		ChangeStand(Now);
	}

	void ChangeStand(float Now)
	{
		if (Now - ProgressAt < StallTime)
			return;
		ProgressAt = Now;
		StandTry += 1;
		bSpot = false;
		Lower();
		ItoLog::Info("Joy", "no hit confirmed for " + int(StallTime) + " s; the companion takes place " + (StandTry + 1) + " in front of the blob");
	}

	// The rail is closed until the level opens it for this blob, so May waits at its lower end.
	void ClimbToBlob(AJoyButtonMashBlob Blob, float Now)
	{
		AGrindspline Rail = ItoJoy::RailTo(Blob);
		if (Rail == nullptr)
		{
			Grapples = GrappleTries;
			ItoLog::Warning("Joy", "the rail behind Joy was not found; May is placed in front of the blob instead");
			return;
		}
		Spot = ItoJoy::RailPoint(Rail, 0.f);
		bSpot = false;
		if (!ReachForBlob(Blob, RailReach, "climbs the rail behind Joy", Now) || Now - GrappleAt < GrappleEvery)
			return;
		if (!Rail.bGrindingAllowed)
		{
			ItoJoy::NoteJoy("waits at the rail behind Joy", "the level to open the rail");
			return;
		}
		GrappleAt = Now;
		Grapples += 1;
		ItoJoy::NoteJoy("grapples the rail, try " + Grapples, "the original grapple to take May");
		ForceGrappleToDistanceAlongGrindSpline(Player, Rail, ItoJoy::Grapple);
	}

	// The shared task brings her there once. From then on she keeps the place on her own feet, because the swing carries her off it.
	bool ReachForBlob(AJoyButtonMashBlob Blob, float Arrive, FString Role, float Now)
	{
		const bool bOwn = ItoCoopTask::IsActive(Blob) && UItoCoopTaskState::Get().Active.bDriven;
		const bool bThere = ItoCoopTask::Post(Blob, JoyFamily, "keeps mashing", Role, "the blob destroyed", Spot, Arrive, true, JoyPriority, bOwn);
		if (!bThere || !ItoCoopTask::CanAct(Blob))
		{
			Lower();
			ProgressAt = Now;
			StandBest = -1.f;
			ItoJoy::NoteJoy(Role, "May at " + ItoLog::Describe(Blob));
			return false;
		}
		if (!bOwn)
			ItoCoopTask::Post(Blob, JoyFamily, "keeps mashing", Role, "the blob destroyed", Spot, Arrive, true, JoyPriority, true);
		UHazeMovementComponent Move = UHazeMovementComponent::Get(Player);
		const float Away = Player.ActorLocation.Dist2D(Spot);
		if (Move != nullptr && Move.IsGrounded() && !IsMidSwing() && FMath::Abs(Spot.Z - Player.ActorLocation.Z) > StandRise)
		{
			ItoCoopTask::Yield(Blob, "the place is on another level; the approach starts over");
			return false;
		}
		if (Away <= Arrive)
		{
			StandBest = -1.f;
			ItoCompanionMove::Release(MoveOwner, "in place");
			return Move != nullptr && (Move.IsGrounded() || IsMidSwing());
		}
		if (Move == nullptr || !Move.IsGrounded() || IsMidSwing())
			return IsMidSwing();
		if (StandBest < 0.f || Away < StandBest - 100.f)
		{
			StandBest = Away;
			StandBestAt = Now;
		}
		else if (Now - StandBestAt > StandStall)
		{
			StandBest = -1.f;
			ItoCoopTask::Yield(Blob, "no way on foot; the approach starts over");
			return false;
		}
		ItoCompanionMove::MoveToward(MoveOwner, Role, Spot, Away > 600.f, Arrive * 0.6f);
		return false;
	}

	bool IsMidSwing() const
	{
		USickleComponent Sickle = USickleComponent::Get(Player);
		return Sickle != nullptr && Sickle.CurrentAttackAsset != nullptr;
	}

	// His frog took Cody to the top alone: he stays there for the whip and for May's elevator.
	bool WaitOnCrown(AHazePlayerCharacter Human)
	{
		if (!ItoFountain::Find(Player.ActorLocation) || !ItoFountain::WaitsOnCrown(Player.ActorLocation, Human.ActorLocation) || JobActor != nullptr)
			return false;
		AFrogPondMainFountainWhippable Crown = UItoFountainState::Get().Crown;
		if (!Crown.Completed && UVineImpactComponent::Get(Crown) != nullptr && UVineImpactComponent::Get(Crown).IsValidTarget())
			return false;
		return ItoCoopTask::Drive(Crown, "GardenAbilityCrown", "comes up through the fountain", "waits on top of the fountain", "May on top", 20);
	}

	// The human Cody holds the pipe open, rides up over the plates May's water raises, and his whip sends her elevator up.
	bool CrossFountain(AHazePlayerCharacter Human)
	{
		const FVector Here = Player.ActorLocation;
		if (!ItoFountain::Find(Here) || ItoFountain::IsOnCrown(Here))
			return false;
		UItoFountainState Fountain = UItoFountainState::Get();
		if (ItoFountain::IsInside(Here))
		{
			if (!Fountain.Crown.Completed)
				return JobActor == nullptr && !HasHole(Human)
					&& ItoCoopTask::Drive(Fountain.Crown, "GardenAbilityInside", "rides his frog up the fountain", "waits inside for the next plate", "Cody at the next plate", 12);
			if (Fountain.Elevator == nullptr)
				return false;
		}
		if (Fountain.Crown.Completed && Fountain.Elevator != nullptr && ItoFountain::IsByElevator(Here))
		{
			UHazeMovementComponent Move = UHazeMovementComponent::Get(Player);
			const bool bAboard = Move != nullptr && Move.DownHit.Actor == Fountain.Elevator;
			if (bAboard || Here.Z > Fountain.Elevator.ActorLocation.Z + 400.f)
				return ItoCoopTask::Drive(Fountain.Elevator, "GardenAbilityLift", "waits on top", "rides the elevator up", "May on top", 45);
			ItoCoopTask::Post(Fountain.Elevator, "GardenAbilityLift", "waits on top", "gets on the elevator", "the elevator to rise", Fountain.Elevator.ActorLocation, 150.f, true, 45);
			return true;
		}
		UVineImpactComponent Grate = Fountain.Door != nullptr ? UVineImpactComponent::Get(Fountain.Door) : nullptr;
		if (Grate == nullptr || !Grate.bVineAttached || Fountain.Crown.Completed)
			return false;
		ItoCoopTask::Post(Fountain.Door, "GardenAbilityPipe", "holds the pipe open with the vine", "goes through the pipe", "May inside the fountain", ItoFountain::PipePlace(Here), 250.f, true, 45);
		return true;
	}

	bool HasHole(AHazePlayerCharacter Human) const
	{
		UWaterHoseImpactContainerComponent Container = UWaterHoseImpactContainerComponent::Get(Player);
		if (Container == nullptr)
			return false;
		for (UWaterHoseImpactComponent Comp : Container.CollectedImpactComponents)
		{
			if (Comp != nullptr && ItoFountain::IsHole(Comp.Owner) && IsWaterJob(Comp, Human))
				return true;
		}
		return false;
	}

	// The human Cody is the mushroom: May jumps on it, he throws her, and she steers to the ledge by the trellis.
	bool RideMushroom(AHazePlayerCharacter Human, float Now)
	{
		UControllablePlantsComponent Plants = UControllablePlantsComponent::Get(Human);
		ABouncyPlant Plant = Plants != nullptr ? Cast<ABouncyPlant>(Plants.CurrentPlant) : nullptr;
		UHazeMovementComponent Move = UHazeMovementComponent::Get(Player);
		if (Plant == nullptr || Move == nullptr || Plant.ActivatingSoil == nullptr)
			return false;
		AActor Soil = Plant.ActivatingSoil;
		const FVector Here = Player.ActorLocation;
		const bool bGrounded = Move.IsGrounded();
		if (bGrounded && Here.Z > Plant.ActorLocation.Z + ItoGardenForms::MayAbove)
		{
			if (ItoCoopTask::IsActive(Soil))
				ItoCoopTask::Confirm(Soil, "May landed above the mushroom");
			return false;
		}
		if (!ItoCoopTask::IsAtStation(Soil))
		{
			ItoCoopTask::Post(Soil, "GardenAbilityHop", "throws May up as the mushroom", "jumps on the mushroom", "May on the ledge above", Plant.ActorLocation, 600.f, true, 40);
			return true;
		}
		if (!ItoCoopTask::Drive(Soil, "GardenAbilityHop", "throws May up as the mushroom", "jumps on the mushroom", "May on the ledge above", 40))
			return true;
		if (!bGrounded && (Move.Velocity.Z > ThrownSpeed || Here.Z > Plant.ActorLocation.Z + ItoGardenForms::MayAbove))
		{
			ItoCompanionMove::Glide(MoveOwner, "steering to the ledge", Soil.ActorLocation + FVector(623.f, 289.f, 4165.f));
			return true;
		}
		ItoCompanionMove::MoveToward(MoveOwner, "jumping on the mushroom", Plant.ActorLocation, false, 30.f);
		if (bGrounded && Here.Dist2D(Plant.ActorLocation) < 450.f && Now >= NextHop)
		{
			NextHop = Now + 1.f;
			ItoCompanionMove::Jump(MoveOwner, true, "onto the mushroom");
		}
		return true;
	}

	ASneakyBush SneakyBushOf(AHazePlayerCharacter Player)
	{
		return Cast<ASneakyBush>(ItoGardenPlant::PlantOf(Player));
	}

	// The human Cody is the bush: May walks in under it and goes where it goes, never keeping the soil it grew from.
	bool CoverBush(AHazePlayerCharacter Human)
	{
		ASneakyBush Bush = SneakyBushOf(Human);
		AActor Soil = Bush != nullptr ? Bush.ActivatingSoil : nullptr;
		if (Soil == nullptr)
			return false;
		if (ItoAssist::StationAnchor() == Soil)
			ItoAssist::LeavePosition("the human is the bush now and walks on");
		ItoCoopTask::Post(Soil, CoverFamily, "walks the bush through the mole tunnel", "stays under the bush", "the bush to reach the tunnel end",
			Bush.ActorLocation, CoverReach, true, 45);
		return true;
	}

	FString PlantFamily(ASubmersibleSoil Bed) const
	{
		if (Cast<ASubmersibleSoilPlantSprayer>(Bed) != nullptr)
			return "GardenAbilitySeeds";
		if (System::GetDisplayName(Bed.Class).Contains("BouncyPlant"))
			return "GardenAbilityBounce";
		if (Cast<ASubmersibleSoilBeanstalk>(Bed) != nullptr)
			return "GardenAbilityBean";
		if (Cast<ASubmersibleSoilDandelion>(Bed) != nullptr)
			return "GardenAbilityFlight";
		if (Cast<ASubmersibleSoilTurretPlant>(Bed) != nullptr)
			return "GardenAbilityTurret";
		if (Cast<ASubmersibleSoilSneakyBush>(Bed) != nullptr)
			return "GardenAbilityBush";
		return "";
	}
}
