import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoContext;
import ItTakesOne.ItoVehicles;
import ItTakesOne.ItoVehicleAssist;
import Cake.FlyingMachine.FlyingMachine;
import Cake.FlyingMachine.FlyingMachineNames;
import Cake.FlyingMachine.FlyingMachineTrigger;
import Cake.FlyingMachine.FlyingMachineFlakProjectile;
import Cake.FlyingMachine.Gunner.FlyingMachineGunnerComponent;
import Cake.FlyingMachine.Pilot.FlyingMachinePilotComponent;
import Cake.FlyingMachine.Turret.FlyingMachineTurret;
import Cake.LevelSpecific.Tree.GliderSquirrel.GliderSquirrel;
import Cake.LevelSpecific.Tree.Escape.ShootableStraw;
import Peanuts.Aiming.AutoAimTarget;

namespace ItoFlight
{
	// FFlyingMachineGunnerSettings: FlakProjectileSpeed, TargetTraceLength.
	const float FlakSpeed = 100000.f;
	const float FireRange = 22000.f;
	const float ScanRange = 26000.f;
	const float FireCone = 4.f;
	const float PathWidth = 2500.f;
	const float ThreatNear = 6000.f;

	bool CanAssist(AHazePlayerCharacter Player, FString Role)
	{
		if (!ItoSolo::IsCompanion(Player) || !ItoConfig::IsOn(ItoConfig::AutoCompanion) || Game::IsInLoadingScreen())
			return false;
		if (Player.bIsControlledByCutscene || (Player.OtherPlayer != nullptr && Player.OtherPlayer.bIsControlledByCutscene))
			return false;
		AActor Vehicle;
		return ItoVehicles::Seat(Player, Vehicle) == Role;
	}

	AFlyingMachine MachineOf(AActor Turret)
	{
		AActor Parent = Turret != nullptr ? Turret.GetAttachParentActor() : nullptr;
		while (Parent != nullptr && Cast<AFlyingMachine>(Parent) == nullptr)
			Parent = Parent.GetAttachParentActor();
		return Cast<AFlyingMachine>(Parent);
	}

	bool IsGone(AActor Target)
	{
		if (Target == nullptr || Target.IsActorBeingDestroyed())
			return true;
		AHazeActor Haze = Cast<AHazeActor>(Target);
		if (Haze != nullptr && Haze.IsActorDisabled())
			return true;
		AGliderSquirrel Squirrel = Cast<AGliderSquirrel>(Target);
		if (Squirrel != nullptr && Squirrel.IsDead())
			return true;
		AShootableStraw Straw = Cast<AShootableStraw>(Target);
		return Straw != nullptr && Straw.bIsLaunched;
	}

	bool IsThreat(AActor Target)
	{
		return Cast<AGliderSquirrel>(Target) != nullptr || System::GetDisplayName(Target.Class).Contains("Squirrel");
	}

	FString Kind(AActor Target)
	{
		if (IsThreat(Target))
			return "enemy";
		if (Cast<AShootableStraw>(Target) != nullptr)
			return "straw obstacle";
		return "destructible mechanism";
	}

	FVector AimPoint(AActor Target)
	{
		UAutoAimTargetComponent AutoAim = UAutoAimTargetComponent::Get(Target);
		if (AutoAim != nullptr)
			return AutoAim.WorldLocation;
		FVector Origin;
		FVector Extent;
		Target.GetActorBounds(true, Origin, Extent);
		return Extent.IsNearlyZero() ? Target.ActorLocation : Origin;
	}

	FVector VelocityOf(AActor Target)
	{
		AGliderSquirrel Squirrel = Cast<AGliderSquirrel>(Target);
		return Squirrel != nullptr ? Squirrel.CurrentVelocity : FVector::ZeroVector;
	}

	// Lower is more urgent: near threats first, then what lies on the flight line, then mechanisms ahead.
	float Score(AActor Target, AFlyingMachine Machine)
	{
		const FVector Offset = AimPoint(Target) - Machine.ActorLocation;
		const float Distance = Offset.Size();
		if (Distance > ScanRange)
			return -1.f;
		const FVector Forward = Machine.Orientation.Forward;
		const float Ahead = Offset.DotProduct(Forward);
		const FVector Side = Offset - Forward * Ahead;
		const float Lateral = Side.Size();
		const bool bOnPath = Ahead > 0.f && Lateral < PathWidth;
		if (IsThreat(Target))
			return Ahead > 0.f || Distance < ThreatNear ? Distance * 0.5f : -1.f;
		if (Cast<AShootableStraw>(Target) != nullptr)
			return bOnPath && Distance < ScanRange * 0.5f ? Distance * 0.6f : -1.f;
		if (Ahead < Distance * 0.3f)
			return -1.f;
		return bOnPath ? Distance * 0.6f : Distance;
	}
}

// On the companion when it is the plane's gunner and the human pilots: aims the original turret at enemies and
// destructible obstacles and holds the original fire action, so the original fire, projectile, hit events and effects run.
class UItoTurretCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::LastDemotable;
	default TickGroupOrder = 52;

	const float ScanInterval = 1.f;
	const float SwitchMargin = 0.7f;
	const float NoImpactLimit = 4.f;
	const float IgnoreTime = 10.f;

	AHazePlayerCharacter Player;
	UFlyingMachineGunnerComponent Gunner;
	TArray<AActor> Candidates;
	TArray<AActor> Bound;
	TArray<AActor> Ignored;
	TArray<float> IgnoredUntil;
	AActor Target;
	int TargetImpacts = 0;
	float TargetSince = 0.f;
	float LastImpact = 0.f;
	float ScanAt = -100.f;
	float ShotTimer = 0.f;
	bool bFiring = false;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkActivation ShouldActivate() const
	{
		if (!ItoFlight::CanAssist(Player, ItoVehicles::Gunner))
			return EHazeNetworkActivation::DontActivate;
		return EHazeNetworkActivation::ActivateLocal;
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkDeactivation ShouldDeactivate() const
	{
		if (!ItoFlight::CanAssist(Player, ItoVehicles::Gunner))
			return EHazeNetworkDeactivation::DeactivateLocal;
		return EHazeNetworkDeactivation::DontDeactivate;
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		Gunner = UFlyingMachineGunnerComponent::Get(Player);
		Target = nullptr;
		ScanAt = -100.f;
		ItoLog::Info("Flight", ItoLog::PlayerName(Player) + " mans the turret automatically: enemies and obstacles on the flight line are shot with the original turret");
		ItoVehicleAssist::Set(ItoVehicleAssist::Gunner, ItoLog::PlayerName(Player) + " (gunner, automatic)");
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		SetFire(false, "assist ended");
		Target = nullptr;
		ItoVehicleAssist::Clear(ItoVehicleAssist::Target);
		ItoLog::Info("Flight", "automatic turret stopped for " + ItoLog::PlayerName(Player));
	}

	UFUNCTION(BlueprintOverride)
	void PreTick(float DeltaTime)
	{
		if (IsActive() && Gunner != nullptr && Target != nullptr)
			Gunner.AutoAimedTarget = UAutoAimTargetComponent::Get(Target);
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		AFlyingMachineTurret Turret = Gunner != nullptr ? Gunner.CurrentTurret : nullptr;
		AFlyingMachine Machine = ItoFlight::MachineOf(Turret);
		if (Turret == nullptr || Machine == nullptr)
		{
			SetFire(false, "no turret");
			ItoVehicleAssist::Fail("turret: no turret or plane for " + ItoLog::PlayerName(Player));
			return;
		}
		if (Time::GetRealTimeSeconds() - ScanAt >= ScanInterval)
		{
			ScanAt = Time::GetRealTimeSeconds();
			Scan(Machine);
		}
		CheckTarget();
		Choose(Machine);
		if (Target == nullptr)
		{
			SetFire(false, "no target");
			Gunner.AutoAimedTarget = nullptr;
			ItoVehicleAssist::Set(ItoVehicleAssist::Target, "none in range");
			return;
		}
		const FVector Muzzle = Turret.TurretLocation;
		FVector Point = ItoFlight::AimPoint(Target);
		Point += ItoFlight::VelocityOf(Target) * (Point.Distance(Muzzle) / ItoFlight::FlakSpeed);
		const FVector Line = Point - Muzzle;
		const FVector Direction = Line.GetSafeNormal();
		Gunner.TargetAimDirection = Direction;
		Gunner.AutoAimedTarget = UAutoAimTargetComponent::Get(Target);
		const float Error = FMath::RadiansToDegrees(FMath::Acos(FMath::Clamp(Turret.TurretForward.DotProduct(Direction), -1.f, 1.f)));
		const bool bClear = LineOfFire(Turret, Machine, Point);
		const bool bInRange = Point.Distance(Muzzle) < ItoFlight::FireRange;
		SetFire(bClear && bInRange && Error < ItoFlight::FireCone, !bClear ? "line of fire blocked" : !bInRange ? "out of range" : "aiming");
		if (bFiring)
		{
			ShotTimer -= DeltaTime;
			if (ShotTimer <= 0.f)
			{
				ShotTimer = 1.f / 6.f;
				ItoVehicleAssist::Count("shot");
			}
		}
		if (bFiring && Time::GetRealTimeSeconds() - FMath::Max(LastImpact, TargetSince) > NoImpactLimit)
			Ignore(Target, "no impact confirmed in " + int(NoImpactLimit) + " s of fire");
	}

	void Scan(AFlyingMachine Machine)
	{
		Candidates.Empty();
		TArray<AActor> Actors;
		Gameplay::GetAllActorsOfClass(AHazeActor::StaticClass(), Actors);
		for (AActor Actor : Actors)
		{
			if (Actor == Machine || Actor.ActorLocation.Distance(Machine.ActorLocation) > ItoFlight::ScanRange)
				continue;
			if (UFlyingMachineFlakHittableComponent::Get(Actor) == nullptr || ItoFlight::IsGone(Actor))
				continue;
			Candidates.Add(Actor);
		}
		for (int Index = Ignored.Num() - 1; Index >= 0; Index--)
		{
			if (IgnoredUntil[Index] < Time::GetRealTimeSeconds())
			{
				Ignored.RemoveAt(Index);
				IgnoredUntil.RemoveAt(Index);
			}
		}
	}

	void Choose(AFlyingMachine Machine)
	{
		AActor Best;
		float BestScore = -1.f;
		for (AActor Candidate : Candidates)
		{
			if (Ignored.Contains(Candidate) || ItoFlight::IsGone(Candidate))
				continue;
			const float Value = ItoFlight::Score(Candidate, Machine);
			if (Value >= 0.f && (BestScore < 0.f || Value < BestScore))
			{
				Best = Candidate;
				BestScore = Value;
			}
		}
		if (Best == nullptr || Best == Target)
			return;
		const float Current = Target != nullptr ? ItoFlight::Score(Target, Machine) : -1.f;
		if (Current >= 0.f && BestScore > Current * SwitchMargin)
			return;
		Target = Best;
		TargetImpacts = 0;
		TargetSince = Time::GetRealTimeSeconds();
		Watch(Best);
		const FString Text = ItoFlight::Kind(Best) + " " + ItoLog::Describe(Best) + " at " + int(ItoFlight::AimPoint(Best).Distance(Machine.ActorLocation)) + " uu";
		ItoVehicleAssist::Set(ItoVehicleAssist::Target, Text);
		ItoLog::Limited("flight:target", 0.5f, "Flight", "turret target: " + Text);
	}

	void CheckTarget()
	{
		if (Target == nullptr || !ItoFlight::IsGone(Target))
			return;
		ItoVehicleAssist::Count("destroyed");
		const FString Text = ItoFlight::Kind(Target) + " " + ItoLog::Describe(Target) + " destroyed after " + TargetImpacts + " impact(s)";
		ItoVehicleAssist::Set(ItoVehicleAssist::Impact, Text);
		ItoLog::Info("Flight", Text);
		ItoContext::SetCombat("", Text);
		Target = nullptr;
	}

	void Ignore(AActor Actor, FString Why)
	{
		Ignored.Add(Actor);
		IgnoredUntil.Add(Time::GetRealTimeSeconds() + IgnoreTime);
		ItoVehicleAssist::Fail("turret: " + ItoLog::Describe(Actor) + " skipped for " + int(IgnoreTime) + " s: " + Why);
		ItoLog::Warning("Flight", ItoVehicleAssist::Value(ItoVehicleAssist::Failure));
		Target = nullptr;
	}

	void Watch(AActor Actor)
	{
		UFlyingMachineFlakHittableComponent Hittable = UFlyingMachineFlakHittableComponent::Get(Actor);
		if (Hittable == nullptr || Bound.Contains(Actor))
			return;
		Bound.Add(Actor);
		Hittable.OnHit.AddUFunction(this, n"ItoOnFlakHit");
	}

	UFUNCTION()
	void ItoOnFlakHit(AFlyingMachineFlakProjectile Projectile, UPrimitiveComponent HitComponent)
	{
		AActor Hit = HitComponent != nullptr ? HitComponent.Owner : nullptr;
		ItoVehicleAssist::Count("impact");
		LastImpact = Time::GetRealTimeSeconds();
		if (Hit != nullptr && (Hit == Target || Hit.GetAttachParentActor() == Target))
			TargetImpacts += 1;
		const FString Text = "flak impact on " + ItoLog::Describe(Hit) + (Hit == Target ? " (target, " + TargetImpacts + " so far)" : "");
		ItoVehicleAssist::Set(ItoVehicleAssist::Impact, Text);
		ItoLog::Limited("flight:impact", 1.f, "Flight", Text);
	}

	// The original fire traces WeaponTrace and ignores both players and the plane; the same here.
	bool LineOfFire(AFlyingMachineTurret Turret, AFlyingMachine Machine, FVector Point) const
	{
		TArray<AActor> Ignore;
		Ignore.Add(Game::GetMay());
		Ignore.Add(Game::GetCody());
		Ignore.Add(Machine);
		Ignore.Add(Turret);
		FHitResult Hit;
		System::LineTraceSingle(Turret.TurretLocation, Point, ETraceTypeQuery::WeaponTrace, false, Ignore, EDrawDebugTrace::None, Hit, true);
		if (!Hit.bBlockingHit || Hit.Actor == nullptr)
			return true;
		return Hit.Actor == Target || Hit.Actor.GetAttachParentActor() == Target || UFlyingMachineFlakHittableComponent::Get(Hit.Actor) != nullptr;
	}

	void SetFire(bool bFire, FString Why)
	{
		if (bFire == bFiring)
			return;
		bFiring = bFire;
		ShotTimer = 0.f;
		Player.SetCapabilityActionState(ActionNames::WeaponFire, bFire ? EHazeActionState::Active : EHazeActionState::Inactive);
		ItoVehicleAssist::Set(ItoVehicleAssist::Attack, bFire ? "turret firing at " + ItoLog::Describe(Target) : "turret holding fire: " + Why);
	}
}

// On the companion when it pilots the plane and the human mans the turret: writes the original steering attribute the
// pilot's stick writes, so the original orientation, speed, collision and impact capabilities fly the plane. Free flight
// has no course spline, so the next flight trigger ahead gives the course and sphere probes of the space ahead steer
// around walls, tunnels and obstacles.
class UItoAutopilotCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::Input;
	default TickGroupOrder = 110;

	const float ProbeInterval = 0.1f;
	const float LookSeconds = 1.6f;
	const float MinLook = 3500.f;
	const float MaxLook = 9000.f;
	const float ProbeRadius = 350.f;
	const float YawFullInput = 25.f;
	const float PitchFullInput = 20.f;
	const float InputBlend = 6.f;

	AHazePlayerCharacter Player;
	AFlyingMachine Machine;
	FVector Desired;
	FVector Steer;
	float ProbeAt = -100.f;
	float ObjectiveAt = -100.f;
	AActor Objective;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkActivation ShouldActivate() const
	{
		if (!ItoFlight::CanAssist(Player, ItoVehicles::Pilot))
			return EHazeNetworkActivation::DontActivate;
		return EHazeNetworkActivation::ActivateLocal;
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkDeactivation ShouldDeactivate() const
	{
		if (!ItoFlight::CanAssist(Player, ItoVehicles::Pilot))
			return EHazeNetworkDeactivation::DeactivateLocal;
		return EHazeNetworkDeactivation::DontDeactivate;
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		UFlyingMachinePilotComponent Pilot = UFlyingMachinePilotComponent::Get(Player);
		Machine = Pilot != nullptr ? Pilot.CurrentMachine : nullptr;
		Steer = FVector::ZeroVector;
		Desired = Machine != nullptr ? Machine.Orientation.Forward : FVector::ForwardVector;
		ItoLog::Info("Flight", ItoLog::PlayerName(Player) + " pilots " + ItoLog::Describe(Machine) + " automatically with the original steering input");
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		if (Machine != nullptr)
			Machine.SetCapabilityAttributeVector(FlyingMachineAttribute::SteerInput, FVector::ZeroVector);
		ItoVehicleAssist::Set(ItoVehicleAssist::Autopilot, "off");
		ItoLog::Info("Flight", "autopilot stopped for " + ItoLog::PlayerName(Player));
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		if (Machine == nullptr)
		{
			ItoVehicleAssist::Fail("autopilot: no plane for " + ItoLog::PlayerName(Player));
			return;
		}
		if (Time::GetRealTimeSeconds() - ObjectiveAt > 1.f)
		{
			ObjectiveAt = Time::GetRealTimeSeconds();
			FindObjective();
		}
		if (Time::GetRealTimeSeconds() - ProbeAt >= ProbeInterval)
		{
			ProbeAt = Time::GetRealTimeSeconds();
			Probe();
		}
		const FVector Forward = Machine.Orientation.Forward;
		const float Yaw = FMath::RadiansToDegrees(FMath::Atan2(Desired.DotProduct(Machine.Orientation.GetRightVector()), Desired.DotProduct(Forward)));
		const float Pitch = FMath::RadiansToDegrees(FMath::Asin(FMath::Clamp(Desired.DotProduct(Machine.Orientation.GetUpVector()), -1.f, 1.f)));
		const FVector Wanted(FMath::Clamp(Yaw / YawFullInput, -1.f, 1.f), FMath::Clamp(Pitch / PitchFullInput, -1.f, 1.f), 0.f);
		Steer = FMath::VInterpTo(Steer, Wanted, DeltaTime, InputBlend);
		Machine.SetCapabilityAttributeVector(FlyingMachineAttribute::SteerInput, Steer);
		ItoVehicleAssist::Set(ItoVehicleAssist::Autopilot, "on, " + (FMath::Abs(Yaw) < 5.f && FMath::Abs(Pitch) < 5.f ? "straight" : (Yaw > 0.f ? "right " : "left ")
			+ int(FMath::Abs(Yaw)) + " deg, " + (Pitch > 0.f ? "up " : "down ") + int(FMath::Abs(Pitch)) + " deg") + ", speed " + int(Machine.Speed));
	}

	// The nearest flight trigger ahead: triggers line the escape route and fire the level's events as the plane passes.
	void FindObjective()
	{
		TArray<AActor> Triggers;
		Gameplay::GetAllActorsOfClass(AFlyingMachineTrigger::StaticClass(), Triggers);
		AActor Best;
		float BestDistance = 40000.f;
		for (AActor Trigger : Triggers)
		{
			const FVector Offset = Trigger.ActorLocation - Machine.ActorLocation;
			const float Distance = Offset.Size();
			const FVector Heading = Offset.GetSafeNormal();
			if (Distance < BestDistance && Heading.DotProduct(Machine.Orientation.Forward) > 0.2f)
			{
				Best = Trigger;
				BestDistance = Distance;
			}
		}
		if (Best == Objective)
			return;
		Objective = Best;
		ItoVehicleAssist::Set(ItoVehicleAssist::Objective, Best != nullptr ? "flight trigger " + ItoLog::Describe(Best) + " at " + int(BestDistance) + " uu" : "follow the open space ahead");
	}

	void Probe()
	{
		const FVector Location = Machine.ActorLocation;
		const FVector Forward = Machine.Orientation.Forward;
		const FVector Up = Machine.Orientation.GetUpVector();
		const FVector Right = Machine.Orientation.GetRightVector();
		const float Look = FMath::Clamp(Machine.Speed * LookSeconds, MinLook, MaxLook);
		FVector Course = Forward;
		if (Objective != nullptr)
		{
			const FVector ToObjective = Objective.ActorLocation - Location;
			const FVector Blend = Forward + ToObjective.GetSafeNormal() * 1.5f;
			Course = Blend.GetSafeNormal();
		}
		TArray<AActor> Ignore;
		Ignore.Add(Machine);
		Ignore.Add(Game::GetMay());
		Ignore.Add(Game::GetCody());
		TArray<AActor> Attached;
		Machine.GetAttachedActors(Attached);
		for (AActor Child : Attached)
			Ignore.Add(Child);

		float BestScore = -100.f;
		FVector Best = Forward;
		float ForwardClear = Look;
		AActor Blocker;
		TArray<float> Yaws;
		Yaws.Add(0.f);
		Yaws.Add(-12.f);
		Yaws.Add(12.f);
		Yaws.Add(-28.f);
		Yaws.Add(28.f);
		Yaws.Add(-48.f);
		Yaws.Add(48.f);
		TArray<float> Pitches;
		Pitches.Add(0.f);
		Pitches.Add(-12.f);
		Pitches.Add(12.f);
		Pitches.Add(-28.f);
		Pitches.Add(28.f);
		for (float Yaw : Yaws)
		{
			for (float Pitch : Pitches)
			{
				const FVector Turned = Forward.RotateAngleAxis(Yaw, Up);
				const FVector Tilted = Turned.RotateAngleAxis(-Pitch, Right);
				const FVector Direction = Tilted.GetSafeNormal();
				FHitResult Hit;
				System::SphereTraceSingle(Location, Location + Direction * Look, ProbeRadius, ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Hit, true);
				const float Clear = Hit.bBlockingHit ? Hit.Distance : Look;
				if (Yaw == 0.f && Pitch == 0.f)
				{
					ForwardClear = Clear;
					Blocker = Hit.bBlockingHit ? Hit.Actor : nullptr;
				}
				const float Value = Clear / Look * 3.f + Direction.DotProduct(Course) * 1.5f + Direction.DotProduct(Desired) * 0.3f
					- FMath::Abs(Yaw) / 90.f * 0.5f - FMath::Abs(Pitch) / 60.f * 0.5f;
				if (Value > BestScore)
				{
					BestScore = Value;
					Best = Direction;
				}
			}
		}
		Desired = Best;
		if (ForwardClear < Look)
			ItoVehicleAssist::Set(ItoVehicleAssist::Obstacle, (Blocker != nullptr ? ItoLog::Describe(Blocker) : "scenery") + " ahead at " + int(ForwardClear / 500.f) * 500
				+ " uu, steering around");
		else
			ItoVehicleAssist::Set(ItoVehicleAssist::Obstacle, "clear for " + int(Look) + " uu");
	}
}
