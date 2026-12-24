import ItTakesOne.ItoLog;
import ItTakesOne.ItoContext;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoVehicleHealth;
import ItTakesOne.ItoVehicleAssist;
import ItTakesOne.ItoCoop;
import ItTakesOne.ItoInteractiveSequence;
import Cake.LevelSpecific.SnowGlobe.Snowfolk.ConnectedHeightSplineComponent;
import Cake.LevelSpecific.Tree.Boat.TreeBoat;
import Cake.LevelSpecific.Tree.BeetleRiding.TreeBeetleRidingBeetle;
import Cake.FlyingMachine.FlyingMachine;
import Cake.FlyingMachine.FlyingMachineSettings;
import Cake.LevelSpecific.PlayRoom.GoldBerg.Pirate.WheelBoat.WheelBoatActor;
import Cake.LevelSpecific.Tree.BeetleRiding.TreeBeetleRidingComponent;
import Cake.LevelSpecific.Tree.Boat.TreeBoatComponent;
import Cake.FlyingMachine.Pilot.FlyingMachinePilotComponent;
import Cake.FlyingMachine.Gunner.FlyingMachineGunnerComponent;
import Cake.FlyingMachine.Glider.FlyingMachineGliderComponent;
import Cake.FlyingMachine.Melee.Component.FlyingMachineMeleePlayerComponent;

struct FItoVehicle
{
	AActor Actor;
	FString Kind = "";
	float Health = 0.f;
	float MaxHealth = 0.f;
	bool bAlive = false;
};

// The players' own vehicles with a health bar: the Tree boat, the beetle the players ride (not the beetle boss, which is
// UBeetleHealthComponent), the escape flying machine and the pirate wheel boat. The Hazeboy tanks are a versus minigame and
// enemy vehicles and bosses are never listed.
namespace ItoVehicles
{
	const float CurrentReach = 3000.f;
	const float BoatReach = 1500.f;

	const FString Pilot = "pilot";
	const FString Gunner = "gunner";
	const FString Fighter = "melee fighter";
	const FString Driver = "beetle driver";
	const FString Rider = "beetle gunner";
	const FString BoatCrew = "boat crew";
	const FString GliderUser = "glider user";
	const FString WheelCrew = "wheel boat crew";

	// The role a character has in a cooperative vehicle, empty when it has none. Being seated is not a manual hold: the
	// vehicle adapters drive the role, Hold, Recall and Smart Follow leave the character where it is.
	FString Seat(AHazePlayerCharacter Player, AActor& OutVehicle)
	{
		OutVehicle = nullptr;
		if (Player == nullptr)
			return "";
		UFlyingMachineGliderUserComponent Glider = UFlyingMachineGliderUserComponent::Get(Player);
		if (Glider != nullptr && Glider.Glider != nullptr && Glider.Spline != nullptr && Player.GetAttachParentActor() == Glider.Glider.Owner)
		{
			OutVehicle = Glider.Glider.Owner;
			return GliderUser;
		}
		UFlyingMachineMeleePlayerComponent Melee = UFlyingMachineMeleePlayerComponent::Get(Player);
		FHazeMeleeTarget Opponent;
		if (Melee != nullptr && Melee.GetCurrentTarget(Opponent))
		{
			OutVehicle = Player.GetAttachParentActor();
			return Fighter;
		}
		UFlyingMachinePilotComponent PilotComp = UFlyingMachinePilotComponent::Get(Player);
		if (PilotComp != nullptr && PilotComp.CurrentMachine != nullptr && PilotComp.CurrentMachine.Pilot == Player)
		{
			OutVehicle = PilotComp.CurrentMachine;
			return Pilot;
		}
		UFlyingMachineGunnerComponent GunnerComp = UFlyingMachineGunnerComponent::Get(Player);
		if (GunnerComp != nullptr && GunnerComp.CurrentTurret != nullptr)
		{
			OutVehicle = GunnerComp.CurrentTurret;
			return Gunner;
		}
		UTreeBeetleRidingComponent Riding = UTreeBeetleRidingComponent::Get(Player);
		if (Riding != nullptr && Riding.bIsOnBeetle && Riding.Beetle != nullptr)
		{
			OutVehicle = Riding.Beetle;
			return Player.IsCody() ? Driver : Rider;
		}
		UTreeBoatComponent BoatComp = UTreeBoatComponent::Get(Player);
		if (BoatComp != nullptr && BoatComp.ActiveTreeBoat != nullptr && BoatComp.ActiveTreeBoat.bIsActivated
			&& BoatComp.ActiveTreeBoat.ActorLocation.Distance(Player.ActorLocation) < BoatReach)
		{
			OutVehicle = BoatComp.ActiveTreeBoat;
			return BoatCrew;
		}
		UOnWheelBoatComponent Wheel = UOnWheelBoatComponent::Get(Player);
		if (Wheel != nullptr && Wheel.WheelBoat != nullptr)
		{
			OutVehicle = Wheel.WheelBoat;
			return WheelCrew;
		}
		return ItoCoop::SeatOf(Player, OutVehicle);
	}

	bool IsSeated(AHazePlayerCharacter Player)
	{
		AActor Vehicle;
		return !Seat(Player, Vehicle).IsEmpty();
	}

	// A level sequence that plays while the player drives a vehicle (the Giant Octopus arena) is gameplay.
	bool IsCutscene(AHazePlayerCharacter Player)
	{
		if (Player == nullptr || ItoInteractiveSequence::IsPlayable(Player))
			return false;
		if (Player.bIsControlledByCutscene)
			return true;
		return Player.GetActiveLevelSequenceActor() != nullptr && !IsSeated(Player);
	}

	FString Describe(AHazePlayerCharacter Player)
	{
		if (Player == nullptr)
			return "nobody";
		AActor Vehicle;
		const FString Role = Seat(Player, Vehicle);
		if (Role.IsEmpty())
			return ItoLog::PlayerName(Player) + " on foot";
		return ItoLog::PlayerName(Player) + " " + Role + (Vehicle != nullptr ? " of " + ItoLog::Describe(Vehicle) : "");
	}

	// A turret hangs off its machine, so a pilot and a gunner share a vehicle through one attachment step.
	bool SameVehicle(AActor A, AActor B)
	{
		if (A == nullptr || B == nullptr)
			return false;
		return A == B || A.GetAttachParentActor() == B || B.GetAttachParentActor() == A;
	}

	bool SeatRetired(AHazePlayerCharacter Player)
	{
		AActor Vehicle;
		return !Seat(Player, Vehicle).IsEmpty() && ItoCoop::IsRetired(Vehicle);
	}

	void Collect(TArray<FItoVehicle>& Out)
	{
		TArray<AActor> Boats;
		Gameplay::GetAllActorsOfClass(ATreeBoat::StaticClass(), Boats);
		for (AActor FoundBoat : Boats)
		{
			ATreeBoat Boat = Cast<ATreeBoat>(FoundBoat);
			if (Boat == nullptr)
				continue;
			FItoVehicle Entry;
			Entry.Actor = Boat;
			Entry.Kind = "boat";
			Entry.Health = Boat.TreeBoatHealth;
			Entry.MaxHealth = Boat.TreeBoatMaxHealth;
			Entry.bAlive = Boat.bIsActivated && Boat.TreeBoatHealth > 0.f;
			Out.Add(Entry);
		}
		TArray<AActor> Beetles;
		Gameplay::GetAllActorsOfClass(ATreeBeetleRidingBeetle::StaticClass(), Beetles);
		for (AActor FoundBeetle : Beetles)
		{
			ATreeBeetleRidingBeetle Beetle = Cast<ATreeBeetleRidingBeetle>(FoundBeetle);
			if (Beetle == nullptr)
				continue;
			FItoVehicle Entry;
			Entry.Actor = Beetle;
			Entry.Kind = "beetle mount";
			Entry.Health = Beetle.Health;
			Entry.MaxHealth = Beetle.MaxHealth;
			Entry.bAlive = !Beetle.bIsDead && Beetle.Health > 0.f;
			Out.Add(Entry);
		}
		TArray<AActor> Machines;
		Gameplay::GetAllActorsOfClass(AFlyingMachine::StaticClass(), Machines);
		FFlyingMachineSettings MachineSettings;
		for (AActor FoundMachine : Machines)
		{
			AFlyingMachine Machine = Cast<AFlyingMachine>(FoundMachine);
			if (Machine == nullptr)
				continue;
			FItoVehicle Entry;
			Entry.Actor = Machine;
			Entry.Kind = "flying machine";
			Entry.Health = Machine.Health;
			Entry.MaxHealth = MachineSettings.MaxHealth;
			Entry.bAlive = Machine.Health > 0.f;
			Out.Add(Entry);
		}
		TArray<AActor> WheelBoats;
		Gameplay::GetAllActorsOfClass(AWheelBoatActor::StaticClass(), WheelBoats);
		for (AActor FoundWheelBoat : WheelBoats)
		{
			AWheelBoatActor WheelBoat = Cast<AWheelBoatActor>(FoundWheelBoat);
			if (WheelBoat == nullptr)
				continue;
			FItoVehicle Entry;
			Entry.Actor = WheelBoat;
			Entry.Kind = "wheel boat";
			Entry.Health = WheelBoat.Health;
			Entry.MaxHealth = WheelBoat.MaxHealth;
			Entry.bAlive = !WheelBoat.bDead && WheelBoat.Health > 0.f;
			Out.Add(Entry);
		}
	}

	// A vehicle at zero is already on its own death path; only a living one is topped up.
	void Refill(FItoVehicle Vehicle)
	{
		if (!Vehicle.bAlive || Vehicle.Health >= Vehicle.MaxHealth)
			return;
		ATreeBoat Boat = Cast<ATreeBoat>(Vehicle.Actor);
		if (Boat != nullptr)
			Boat.TreeBoatHealth = Boat.TreeBoatMaxHealth;
		ATreeBeetleRidingBeetle Beetle = Cast<ATreeBeetleRidingBeetle>(Vehicle.Actor);
		if (Beetle != nullptr)
			Beetle.Health = Beetle.MaxHealth;
		AFlyingMachine Machine = Cast<AFlyingMachine>(Vehicle.Actor);
		if (Machine != nullptr)
			Machine.Health = Vehicle.MaxHealth;
		AWheelBoatActor WheelBoat = Cast<AWheelBoatActor>(Vehicle.Actor);
		if (WheelBoat != nullptr)
			WheelBoat.AddHealth(WheelBoat.MaxHealth - WheelBoat.Health);
		ItoVehicleHealth::NoteRefill(Vehicle.Actor, Vehicle.Kind, Vehicle.Health, Vehicle.MaxHealth);
	}

	bool Current(AHazePlayerCharacter Human, const TArray<FItoVehicle>& Found, FItoVehicle& Out)
	{
		if (Human == nullptr)
			return false;
		AActor Parent = Human.GetAttachParentActor();
		float Best = CurrentReach;
		bool bFound = false;
		for (FItoVehicle Vehicle : Found)
		{
			const float Distance = Vehicle.Actor == Parent ? 0.f : Vehicle.Actor.ActorLocation.Distance(Human.ActorLocation);
			if (Distance >= Best || (!Vehicle.bAlive && Vehicle.Actor != Parent))
				continue;
			Best = Distance;
			Out = Vehicle;
			bFound = true;
		}
		return bFound;
	}

	FString Report()
	{
		FItoVehicle Vehicle;
		AHazePlayerCharacter Human = ItoSolo::GetHuman();
		AActor Mounted;
		if (Seat(Human, Mounted) == GliderUser)
			return "glider " + ItoLog::Describe(Mounted) + "; " + ItoVehicleHealth::Summary();
		TArray<FItoVehicle> Found;
		Collect(Found);
		FString Text = Current(Human, Found, Vehicle)
			? "current " + Vehicle.Kind + " " + ItoLog::Describe(Vehicle.Actor) + ", health " + ItoVehicleHealth::Amount(Vehicle.Health) + " / "
				+ ItoVehicleHealth::Amount(Vehicle.MaxHealth)
			: "no vehicle in use";
		return Text + "; " + ItoVehicleHealth::Summary();
	}
}

struct FItoSafePoint
{
	AActor Vehicle;
	float Time = 0.f;
	UConnectedHeightSplineComponent Spline;
	float Distance = 0.f;
	float Offset = 0.f;
	FVector Location;
	FRotator Rotation;
};

// On the solo human, whichever character that is: keeps the players' vehicles full while Infinite Health is on, also after
// a respawn, a switch or a checkpoint load put the players in a fresh vehicle; puts a vehicle whose crash was prevented
// back at a safe position from a moment earlier; publishes the vehicle telemetry.
class UItoVehicleHealthCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::GamePlay;
	default TickGroupOrder = 125;

	const float ScanInterval = 0.25f;
	const float SafeAge = 1.5f;
	const int MaxSafePoints = 16;

	AHazePlayerCharacter Player;
	float ScanAt = -100.f;
	TArray<FItoSafePoint> SafePoints;
	bool bHadVehicle = false;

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
	void TickActive(float DeltaTime)
	{
		Recover();
		if (Time::GetRealTimeSeconds() - ScanAt < ScanInterval)
			return;
		ScanAt = Time::GetRealTimeSeconds();
		TArray<FItoVehicle> Found;
		ItoVehicles::Collect(Found);
		RecordSafePoints(Found);
		Publish(Found);
		if (!ItoVehicleHealth::IsProtecting())
			return;
		for (FItoVehicle Vehicle : Found)
			ItoVehicles::Refill(Vehicle);
	}

	void RecordSafePoints(TArray<FItoVehicle> Found)
	{
		for (FItoVehicle Vehicle : Found)
		{
			FItoSafePoint Point;
			Point.Vehicle = Vehicle.Actor;
			Point.Time = Time::GetRealTimeSeconds();
			ATreeBeetleRidingBeetle Beetle = Cast<ATreeBeetleRidingBeetle>(Vehicle.Actor);
			if (Beetle != nullptr)
			{
				UConnectedHeightSplineFollowerComponent Follower = Beetle.SplineFollowerComponent;
				if (!Beetle.bIsRunning || Beetle.bIsDead || Beetle.bIsFalling || !Follower.bIsGrounded || Follower.Spline == nullptr || Follower.Spline.bIsGap)
					continue;
				Point.Spline = Follower.Spline;
				Point.Distance = Follower.DistanceOnSpline;
				Point.Offset = Follower.Offset;
				Add(Point);
				continue;
			}
			ATreeBoat Boat = Cast<ATreeBoat>(Vehicle.Actor);
			if (Boat != nullptr && Boat.bIsActivated && Boat.TreeBoatHealth > 0.f)
			{
				Point.Location = Boat.ActorLocation;
				Point.Rotation = Boat.ActorRotation;
				Add(Point);
			}
		}
	}

	void Add(FItoSafePoint Point)
	{
		SafePoints.Add(Point);
		if (SafePoints.Num() > MaxSafePoints)
			SafePoints.RemoveAt(0);
	}

	// The newest point at least SafeAge old: the last one before the crash would put the vehicle back at the same edge.
	bool PickSafePoint(AActor Vehicle, FItoSafePoint& Out) const
	{
		const float Latest = Time::GetRealTimeSeconds() - SafeAge;
		bool bFound = false;
		for (FItoSafePoint Point : SafePoints)
		{
			if (Point.Vehicle != Vehicle)
				continue;
			if (!bFound || Point.Time <= Latest)
			{
				Out = Point;
				bFound = true;
			}
		}
		return bFound;
	}

	void Recover()
	{
		AActor Vehicle;
		FString Cause;
		if (!ItoVehicleHealth::TakeRecovery(Vehicle, Cause))
			return;
		FItoSafePoint Point;
		ATreeBeetleRidingBeetle Beetle = Cast<ATreeBeetleRidingBeetle>(Vehicle);
		ATreeBoat Boat = Cast<ATreeBoat>(Vehicle);
		if (Beetle == nullptr && Boat == nullptr)
			return;
		if (!PickSafePoint(Vehicle, Point))
		{
			ItoVehicleAssist::Fail("no safe position recorded for " + ItoLog::Describe(Vehicle) + " after " + Cause);
			ItoLog::Warning("VehicleHealth", ItoVehicleAssist::Value(ItoVehicleAssist::Failure));
			return;
		}
		if (Beetle != nullptr)
			RecoverBeetle(Beetle, Point);
		else
			RecoverBoat(Boat, Point);
		SafePoints.Empty();
		ItoVehicleAssist::Count("recovery");
		ItoLog::Info("VehicleHealth", ItoLog::Describe(Vehicle) + " put back at its safe position from " + int(Time::GetRealTimeSeconds() - Point.Time)
			+ " s earlier after " + Cause + "; progress and checkpoint kept");
	}

	// The checkpoint start of the beetle (StartAtCheckpoint) without restarting the ride.
	void RecoverBeetle(ATreeBeetleRidingBeetle Beetle, FItoSafePoint Point)
	{
		UConnectedHeightSplineFollowerComponent Follower = Beetle.SplineFollowerComponent;
		Follower.Spline = Point.Spline;
		Follower.SetDistanceAndOffset(Point.Distance, Point.Offset);
		Follower.bIsGrounded = true;
		Beetle.Velocity = FVector(FMath::Max(Beetle.Velocity.X, 0.f), 0.f, 0.f);
		Beetle.bIsJumping = false;
		Beetle.Location = Follower.Transform.Location;
		Beetle.Rotation = Follower.Transform.Rotation;
		Beetle.SetActorLocationAndRotation(Beetle.Location, Beetle.Rotation.Rotator());
		FHazeSplineSystemPosition Position;
		Position.FromData(Follower.Spline, Follower.DistanceOnSpline, Follower.bForwardDirection);
		Beetle.ReplicatedSplineFollowComponent.ActivateSplineMovement(Position);
	}

	// The crew moves with the boat by the same offset: the boat's kill zone kills a player left in the water.
	void RecoverBoat(ATreeBoat Boat, FItoSafePoint Point)
	{
		const FVector Shift = Point.Location - Boat.ActorLocation;
		for (AHazePlayerCharacter Crew : Game::GetPlayers())
		{
			AActor Seat;
			if (ItoVehicles::Seat(Crew, Seat) != ItoVehicles::BoatCrew || Seat != Boat)
				continue;
			ItoLog::MarkTeleport(Crew);
			Crew.TeleportActor(Crew.ActorLocation + Shift, Crew.ActorRotation);
		}
		Boat.SetActorLocationAndRotation(Point.Location, Point.Rotation);
		Boat.Velocity = FVector::ZeroVector;
		Boat.AngularVelocity = FVector::ZeroVector;
	}

	void Publish(const TArray<FItoVehicle>& Found)
	{
		AHazePlayerCharacter Companion = Player.OtherPlayer;
		AActor HumanVehicle;
		AActor CompanionVehicle;
		const FString HumanSeat = ItoVehicles::Seat(Player, HumanVehicle);
		const FString CompanionSeat = ItoVehicles::Seat(Companion, CompanionVehicle);
		FItoVehicle Current;
		const bool bVehicle = !HumanSeat.IsEmpty() || !CompanionSeat.IsEmpty();
		if (!bVehicle)
		{
			if (bHadVehicle)
			{
				bHadVehicle = false;
				for (FString Field : ItoVehicleAssist::Fields())
					ItoVehicleAssist::Clear(Field);
				ItoLog::Info("VehicleAssist", "no vehicle in use any more");
			}
			return;
		}
		bHadVehicle = true;
		// The frogs' own adapter fills the fields.
		if (HumanSeat == ItoCoop::FrogRider || CompanionSeat == ItoCoop::FrogRider)
			return;
		const bool bGliding = HumanSeat == ItoVehicles::GliderUser || CompanionSeat == ItoVehicles::GliderUser;
		if (bGliding)
		{
			ItoContext::ClearCombat();
			for (FString Field : ItoVehicleAssist::Fields())
			{
				if (Field != ItoVehicleAssist::Vehicle && Field != ItoVehicleAssist::Camera)
					ItoVehicleAssist::Clear(Field);
			}
			AActor GliderActor = HumanSeat == ItoVehicles::GliderUser ? HumanVehicle : CompanionVehicle;
			ItoVehicleAssist::Set(ItoVehicleAssist::Vehicle, "glider " + ItoLog::Describe(GliderActor));
		}
		else
		{
			const bool bCurrent = ItoVehicles::Current(Player, Found, Current);
			AActor Shown = HumanVehicle != nullptr ? HumanVehicle : CompanionVehicle;
			ItoVehicleAssist::Set(ItoVehicleAssist::Vehicle, bCurrent ? Current.Kind + " " + ItoLog::Describe(Current.Actor) : ItoLog::Describe(Shown));
			ItoVehicleAssist::Set(ItoVehicleAssist::Pilot, RoleOf(ItoVehicles::Pilot, HumanSeat, CompanionSeat) + RoleOf(ItoVehicles::Driver, HumanSeat, CompanionSeat)
				+ RoleOf(ItoVehicles::BoatCrew, HumanSeat, CompanionSeat) + RoleOf(ItoVehicles::WheelCrew, HumanSeat, CompanionSeat));
			ItoVehicleAssist::Set(ItoVehicleAssist::Gunner, RoleOf(ItoVehicles::Gunner, HumanSeat, CompanionSeat) + RoleOf(ItoVehicles::Rider, HumanSeat, CompanionSeat)
				+ RoleOf(ItoVehicles::Fighter, HumanSeat, CompanionSeat));
			if (bCurrent)
				ItoVehicleAssist::Set(ItoVehicleAssist::Health, Current.Kind + " " + ItoVehicleHealth::Amount(Current.Health) + " / "
					+ ItoVehicleHealth::Amount(Current.MaxHealth) + (ItoVehicleHealth::IsProtecting() ? ", Infinite Health on" : ""));
			else
				ItoVehicleAssist::Clear(ItoVehicleAssist::Health);
		}
		ItoVehicleAssist::Set(ItoVehicleAssist::Camera, !SceneView::IsFullScreen() ? "split"
			: "fullscreen " + ItoLog::PlayerName(SceneView::GetFullScreenPlayer()) + (SceneView::GetFullScreenPlayer() == Player ? " (human)" : " (companion)"));
	}

	FString RoleOf(FString Role, FString HumanSeat, FString CompanionSeat) const
	{
		if (HumanSeat == Role)
			return ItoLog::PlayerName(Player) + " (" + Role + ", human) ";
		if (CompanionSeat == Role)
			return ItoLog::PlayerName(Player.OtherPlayer) + " (" + Role + ", companion) ";
		return "";
	}
}
