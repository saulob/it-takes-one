import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoBuildConfig;
import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoContext;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoHammerNail;
import ItTakesOne.ItoToolboxBoss;
import Cake.Weapons.Hammer.HammerWeaponStatics;
import Cake.Weapons.Hammer.HammerableStatics;
import Cake.Weapons.Hammer.HammerWeaponSettings;
import Cake.Weapons.Hammer.HammerWeaponActor;
import Cake.Weapons.Nail.NailWeaponStatics;
import Cake.Weapons.Nail.NailWielderComponent;
import Cake.Weapons.Nail.NailWeaponActor;
import Cake.Weapons.Nail.NailWeaponMovementComponent;
import Vino.Pierceables.PierceStatics;
import Peanuts.Aiming.AutoAimStatics;
import Vino.Movement.Components.MovementComponent;
import Vino.PlayerHealth.PlayerHealthStatics;

enum EItoWeaponTask
{
	None,
	Approach,
	Hammer,
	Nail
};

// Solo: the companion lends its weapon to the human's puzzle. May hammers what the human Cody stands on or waits at
// (automatic), the catalog mechanism near the human (Assist Puzzle) or what the human looks at (D-pad); Cody's part of a
// catalog mechanism is a virtual nail (ItoHammerNail), and the D-pad still throws a real nail at what the human May looks at,
// or recalls the oldest one (D-pad down). Hits go through the original paths: NotifyHammerableComponentsOfHit and
// UNailWielderComponent::ThrowNail.
class UItoWeaponAssistCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::GamePlay;

	const float CompanionReach = 2500.f;
	const float AimRange = 10000.f;
	const float AutoAimMinDistance = 100.f;
	const float StandStill = 1.f;
	const float StillSpeed = 50.f;
	const float AutoCooldown = 4.f;
	const int AutoLimit = 3;
	// The hammer hit lands at the smash notify of the original animation, about this long after it starts.
	const float SwingDelay = 0.35f;
	const float EquipTimeout = 2.f;
	// UNailThrowCapability.ThrowStrength default.
	const float ThrowStrength = 20000.f;

	AHazePlayerCharacter Player;
	EItoWeaponTask Task = EItoWeaponTask::None;
	AActor Leased;
	USceneComponent Target;
	UPrimitiveComponent HammerPrim;
	FVector TargetPoint;
	FVector TargetNormal;
	FName TargetBone = NAME_None;
	bool bHoming = false;
	float TaskStart = 0.f;
	int HandledManual = 0;
	int HandledAssist = 0;
	const float AssistDelay = 0.3f;
	const float WaitReach = 1200.f;
	const float ApproachTime = 12.f;
	const float ApproachSprint = 900.f;

	AActor Waiting;
	float WaitTime = 0.f;
	int WaitCount = 0;

	AActor StoodOn;
	float StillTime = 0.f;
	AActor LastAuto;
	float LastAutoTime = -100.f;
	int AutoCount = 0;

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
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		ItoToolboxBoss::Stop("the human changed or the weapon capability stopped");
		if (Task != EItoWeaponTask::None)
			Finish("the human is no longer the solo player", true);
		if (!ItoSolo::IsSessionActive())
			ItoHammerNail::ReleaseAll("the solo session ended");
		StoodOn = nullptr;
		Waiting = nullptr;
		LastAuto = nullptr;
		AutoCount = 0;
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		ItoHammerNail::Update(Player, DeltaTime);
		ItoToolboxBoss::Update(Player, DeltaTime);
		if (ItoToolboxBoss::Active())
		{
			const int BossAssist = ItoAssist::PendingAssist();
			if (BossAssist != 0 && BossAssist != HandledAssist)
			{
				HandledAssist = BossAssist;
				ItoAssist::AcceptAssist("Weapon", ItoAssist::CurrentMechanism(), "continuing " + ItoToolboxBoss::Describe());
			}
			return;
		}
		const int ManualRequest = ItoAssist::PendingManual();
		if (ManualRequest != 0 && ManualRequest != HandledManual)
		{
			HandledManual = ManualRequest;
			if (Task == EItoWeaponTask::None)
				StartManual();
		}
		// The hose adapter answers first: a hose, piston or boss in use is stronger evidence than the human's view.
		const int AssistRequest = ItoAssist::PendingAssist();
		if (AssistRequest != 0 && AssistRequest != HandledAssist && ItoAssist::AssistAge() >= AssistDelay)
		{
			HandledAssist = AssistRequest;
			AssistPuzzle();
		}
		if (Task != EItoWeaponTask::None)
		{
			ItoCoopTask::Adopt(Leased, "uses a hammer mechanism", "its Hammered event");
			UpdateTask();
			return;
		}
		WatchStanding(DeltaTime);
		if (Task == EItoWeaponTask::None)
			WatchWaiting(DeltaTime);
	}

	float Now() const
	{
		return Time::GetGameTimeSeconds();
	}

	AHazePlayerCharacter Companion() const
	{
		return Player.OtherPlayer;
	}

	bool CanCompanionAct(FString& OutReason) const
	{
		AHazePlayerCharacter Other = Companion();
		if (Other == nullptr)
			OutReason = "no companion";
		else if (IsPlayerDead(Other))
			OutReason = "the companion is dead";
		else if (Other.bIsControlledByCutscene || Player.bIsControlledByCutscene)
			OutReason = "a cutscene controls the players";
		else if (Other.GetAttachParentActor() != nullptr)
			OutReason = "the companion is attached to " + ItoLog::Describe(Other.GetAttachParentActor());
		else if (ItoAssist::IsBusy())
			OutReason = "the companion is busy with " + ItoAssist::Describe();
		else
			return true;
		return false;
	}

	FString CompanionWeapon(FString& OutReason) const
	{
		AHazePlayerCharacter Other = Companion();
		if (Other == nullptr)
		{
			OutReason = "no companion";
			return "";
		}
		if (Other.IsMay())
		{
			if (HasHammerEquipped(Other))
				return "Hammer";
			OutReason = "the companion May has no hammer";
			return "";
		}
		UNailWielderComponent Wielder = UNailWielderComponent::Get(Other);
		if (Wielder == nullptr)
		{
			OutReason = "the companion Cody has no nails";
			return "";
		}
		return "Nail";
	}

	// ------------------------------------------------------------------ automatic hammer: the human Cody stands on it

	void WatchStanding(float DeltaTime)
	{
		if (!Player.IsCody())
			return;
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		AActor Floor = nullptr;
		if (Movement != nullptr && Movement.IsGrounded() && Movement.Impacts.DownImpact.bBlockingHit)
			Floor = Movement.Impacts.DownImpact.Actor;
		if (Floor == nullptr || !IsActorHammerable(Floor) || ItoHammerNail::IsHeld(Floor))
		{
			StoodOn = nullptr;
			StillTime = 0.f;
			AutoCount = 0;
			return;
		}
		if (Floor != StoodOn)
		{
			StoodOn = Floor;
			StillTime = 0.f;
			AutoCount = 0;
			ItoAssist::ReportMechanism(Floor, "HammerLaunch", "WeaponAssist", "the human Cody stands on a hammerable actor; companion May hammers it after "
				+ int(StandStill * 1000.f) + " ms standing still");
		}
		StillTime = Player.ActorVelocity.Size() < StillSpeed ? StillTime + DeltaTime : 0.f;
		if (StillTime < StandStill || (Floor == LastAuto && Now() - LastAutoTime < AutoCooldown))
			return;
		if (AutoCount >= AutoLimit)
		{
			ItoLog::Limited("weapon:autolimit:" + System::GetPathName(Floor), 30.f, "WeaponAssist", "companion hammered " + ItoLog::Describe(Floor) + " " + AutoLimit
				+ " times without the human moving off; it waits until the human steps off (D-pad hammers again)");
			return;
		}
		FString Reason = "";
		if (CompanionWeapon(Reason) != "Hammer" || !CanCompanionAct(Reason))
		{
			ItoSolo::ReportPending(Floor, "hammer under the human waits: " + Reason);
			return;
		}
		if (!ItoSolo::ShouldAdapt(Floor, "WeaponAssist"))
			return;
		const bool bBoss = ItoHammerNail::IsBoss(Floor);
		UPrimitiveComponent Prim = bBoss ? ItoHammerNail::PrimitiveNamed(Floor, "HammerableBox") : NearestHammerable(Floor, Player.ActorLocation);
		if (Prim == nullptr)
			return;
		if (Companion().ActorLocation.Distance(Prim.WorldLocation) > (bBoss ? ItoToolboxBoss::BossReach : CompanionReach))
		{
			ItoLog::Limited("weapon:far:" + System::GetPathName(Floor), 20.f, "WeaponAssist", "companion May is " + int(Companion().ActorLocation.Distance(Prim.WorldLocation))
				+ " uu from " + ItoLog::Describe(Floor) + "; recall her to hammer it");
			return;
		}
		LastAuto = Floor;
		LastAutoTime = Now();
		AutoCount += 1;
		StillTime = 0.f;
		StartHammer(Prim, EItoAssistMode::Auto, "the human Cody has stood still on it for " + int(StandStill * 1000.f) + " ms (hit " + AutoCount + " of at most "
			+ AutoLimit + " before the human moves)");
	}

	// The human Cody waits still at a swivel plank, drawbridge or bridge lever that rests in place: May hammers it.
	void WatchWaiting(float DeltaTime)
	{
		FItoWeaponMechanism Mechanism;
		if (!Player.IsCody() || !ItoHammerNail::Nearest(Player, WaitReach, Mechanism) || (Mechanism.Row.Role != "Bridge" && Mechanism.Row.Role != "Lever")
			|| !ItoHammerNail::IsAtRest(Mechanism))
		{
			Waiting = nullptr;
			WaitTime = 0.f;
			return;
		}
		if (Mechanism.Actor != Waiting)
		{
			Waiting = Mechanism.Actor;
			WaitTime = 0.f;
			WaitCount = 0;
			ItoAssist::ReportMechanism(Waiting, "HammerNail", "WeaponAssist", Mechanism.Row.Companion);
		}
		WaitTime = Player.ActorVelocity.Size() < StillSpeed ? WaitTime + DeltaTime : 0.f;
		if (WaitTime < StandStill || Now() - LastAutoTime < AutoCooldown)
			return;
		if (WaitCount >= AutoLimit)
		{
			ItoLog::Limited("weapon:waitlimit:" + Mechanism.Row.Actor, 30.f, "WeaponAssist", "companion hammered " + Mechanism.Row.Actor + " " + AutoLimit
				+ " times while the human waited; it waits until the human leaves (Assist Puzzle hammers again)");
			return;
		}
		FString Reason = "";
		if (CompanionWeapon(Reason) != "Hammer" || !CanCompanionAct(Reason))
		{
			ItoSolo::ReportPending(Waiting, "hammer for the waiting human waits: " + Reason);
			return;
		}
		if (!ItoSolo::ShouldAdapt(Waiting, "HammerNail"))
			return;
		WaitCount += 1;
		WaitTime = 0.f;
		LastAutoTime = Now();
		HammerMechanism(Waiting, EItoAssistMode::Auto, "the human Cody has waited still " + int(Player.ActorLocation.Distance(Waiting.ActorLocation))
			+ " uu from it for " + int(StandStill * 1000.f) + " ms (hit " + WaitCount + " of at most " + AutoLimit + ")");
	}

	// May hammers a catalog mechanism, walking to it first when it is beyond her reach.
	void HammerMechanism(AActor Actor, EItoAssistMode Mode, FString Why)
	{
		UPrimitiveComponent Prim = NearestHammerable(Actor, Player.ActorLocation);
		if (Prim == nullptr)
		{
			ItoAssist::RefuseManual("Weapon", Actor.Name.ToString() + " has no hammerable component");
			return;
		}
		if (Companion().ActorLocation.Distance(Prim.WorldLocation) <= CompanionReach)
		{
			StartHammer(Prim, Mode, Why);
			return;
		}
		if (!ItoAssist::Acquire(Actor, "WeaponAssist", "May walks to " + Prim.GetName() + " of " + ItoLog::Describe(Actor) + " and hammers it", Why, nullptr, Mode))
		{
			ItoAssist::RefuseManual("Weapon", "the assist lease is taken: " + ItoAssist::Describe());
			return;
		}
		ItoAssist::AcceptManual("Weapon", Actor, "companion May walks " + int(Companion().ActorLocation.Distance(Prim.WorldLocation)) + " uu to "
			+ Actor.Name.ToString() + " and hammers it");
		Task = EItoWeaponTask::Approach;
		Leased = Actor;
		Target = Prim;
		HammerPrim = Prim;
		TaskStart = Now();
		ItoAssist::SetPhase(Actor, EItoAssistPhase::Preparing, "May walks to the hammer spot");
	}

	UPrimitiveComponent NearestHammerable(AActor Actor, FVector Near) const
	{
		TArray<UPrimitiveComponent> Prims;
		Actor.GetComponentsByClass(Prims);
		UPrimitiveComponent Best;
		float BestDistance = BIG_NUMBER;
		for (UPrimitiveComponent Prim : Prims)
		{
			if (Prim == nullptr || !IsComponentHammerable(Prim))
				continue;
			const float Distance = Prim.WorldLocation.Distance(Near);
			if (Distance < BestDistance)
			{
				Best = Prim;
				BestDistance = Distance;
			}
		}
		return Best;
	}

	// Assist Puzzle: the running weapon task is kept; otherwise the catalog mechanism nearest the human gets the companion's
	// part, and only without one the D-pad service picks what the human looks at.
	void AssistPuzzle()
	{
		if (Task != EItoWeaponTask::None)
		{
			ItoAssist::AcceptAssist("Weapon", Leased, "continuing " + ItoAssist::Describe());
			return;
		}
		ItoAssist::BeginAssistAttempt();
		if (!AssistMechanism())
			StartManual();
		ItoAssist::EndAssistAttempt();
	}

	bool AssistMechanism()
	{
		FItoWeaponMechanism Boss;
		if (ItoHammerNail::NearestRole(Player, "Boss", ItoToolboxBoss::BossReach, Boss) && ItoSolo::ShouldAdaptOnRequest(Boss.Actor, "HammerNail"))
		{
			FString Reason = "";
			if (!CanCompanionAct(Reason) && !ItoToolboxBoss::Active())
			{
				ItoAssist::RefuseAssist("Weapon", "Toolbox boss: " + Reason);
				return false;
			}
			if (ItoToolboxBoss::Assist(Player, Reason))
				return true;
			ItoAssist::RefuseAssist("Weapon", "Toolbox boss: " + Reason);
			return true;
		}
		FItoWeaponMechanism Mechanism;
		if (!ItoHammerNail::Nearest(Player, ItoHammerNail::AssistReach, Mechanism))
		{
			ItoAssist::RefuseAssist("Weapon", "no hammer and nail mechanism of the catalog within " + int(ItoHammerNail::AssistReach) + " uu");
			return false;
		}
		AActor Actor = Mechanism.Actor;
		const FString MechanismActorName = Mechanism.Row.Actor;
		if (!ItoSolo::ShouldAdaptOnRequest(Actor, "HammerNail"))
		{
			ItoAssist::RefuseAssist("Weapon", "adaptation HammerNail is off for " + MechanismActorName);
			return false;
		}
		if (Mechanism.bHeld)
		{
			ItoAssist::AcceptAssist("Weapon", Actor, MechanismActorName + " is already held: " + Mechanism.Why);
			return true;
		}
		if (Player.IsCody())
		{
			if (!ItoHammerNail::IsHammerTarget(Mechanism.Row))
			{
				ItoAssist::RefuseAssist("Weapon", MechanismActorName + " needs a nail, which the human Cody throws (" + Mechanism.Row.Dependency + ")");
				return false;
			}
			if (!ItoHammerNail::IsAtRest(Mechanism))
			{
				ItoAssist::AcceptAssist("Weapon", Actor, MechanismActorName + " is already moving; it is held at its peak without a nail");
				return true;
			}
			FString Reason = "";
			if (CompanionWeapon(Reason) != "Hammer" || !CanCompanionAct(Reason))
			{
				ItoAssist::RefuseAssist("Weapon", MechanismActorName + ": " + Reason);
				return false;
			}
			HammerMechanism(Actor, EItoAssistMode::Manual, "Assist Puzzle: " + Mechanism.Row.Companion);
			return Task != EItoWeaponTask::None;
		}
		if (!ItoHammerNail::IsLift(Mechanism.Row) && !ItoHammerNail::IsNailOnly(Mechanism.Row))
		{
			ItoAssist::RefuseAssist("Weapon", MechanismActorName + " is hammered by the human May herself (" + Mechanism.Row.Dependency + ")");
			return false;
		}
		FString Reason = "";
		if (!ItoHammerNail::NailNow(Actor, "Assist Puzzle: companion Cody's nail for the human May", Reason))
		{
			ItoAssist::RefuseAssist("Weapon", Reason);
			return false;
		}
		ItoAssist::AcceptAssist("Weapon", Actor, "companion Cody nails " + MechanismActorName + " (virtual nail through its own Pierced event)");
		return true;
	}

	// ------------------------------------------------------------------ D-pad: what the human looks at

	void StartManual()
	{
		FString Reason = "";
		const FString Weapon = CompanionWeapon(Reason);
		if (Weapon.IsEmpty())
		{
			ItoAssist::RefuseManual("Weapon", Reason);
			return;
		}
		if (!CanCompanionAct(Reason))
		{
			ItoAssist::RefuseManual("Weapon", Reason);
			return;
		}
		if (Weapon == "Nail" && ItoAssist::ManualDirection() == "down")
		{
			RecallOldestNail();
			return;
		}
		FHitResult Hit;
		if (Weapon == "Hammer")
		{
			if (!TraceView(Hit) || Hit.Component == nullptr || !IsComponentHammerable(Hit.Component))
			{
				ItoAssist::RefuseManual("Weapon", "the human does not look at a hammerable surface within " + int(AimRange) + " uu");
				return;
			}
			if (Companion().ActorLocation.Distance(Hit.ImpactPoint) > CompanionReach)
			{
				ItoAssist::RefuseManual("Weapon", "companion May is " + int(Companion().ActorLocation.Distance(Hit.ImpactPoint)) + " uu from "
					+ ItoLog::Describe(Hit.Component.Owner) + "; recall her first");
				return;
			}
			if (!ItoSolo::ShouldAdapt(Hit.Component.Owner, "WeaponAssist"))
			{
				ItoAssist::RefuseManual("Weapon", "adaptation WeaponAssist is off for " + ItoLog::Describe(Hit.Component.Owner));
				return;
			}
			StartHammer(Hit.Component, EItoAssistMode::Manual, "D-pad while the human looks at it");
			return;
		}
		if (!FindNailTarget(Reason))
		{
			ItoAssist::RefuseManual("Weapon", Reason);
			return;
		}
		if (!ItoSolo::ShouldAdapt(Target.Owner, "WeaponAssist"))
		{
			ItoAssist::RefuseManual("Weapon", "adaptation WeaponAssist is off for " + ItoLog::Describe(Target.Owner));
			Target = nullptr;
			return;
		}
		StartNail(EItoAssistMode::Manual, (bHoming ? "auto-aim target" : "pierceable surface") + " in the human's view at " + ItoLog::Location(TargetPoint));
	}

	bool TraceView(FHitResult& OutHit) const
	{
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Companion());
		const FVector Start = Player.GetViewLocation();
		System::LineTraceSingle(Start, Start + Player.GetViewRotation().Vector() * AimRange, ETraceTypeQuery::WeaponTrace, false, Ignore,
			EDrawDebugTrace::None, OutHit, true);
		return OutHit.bBlockingHit;
	}

	// Same order as UNailThrowCapability.GatherTargetData, from the human's view: an auto-aim target for Cody first, else a
	// pierceable surface under the human's crosshair.
	bool FindNailTarget(FString& OutReason)
	{
		AHazePlayerCharacter Other = Companion();
		FAutoAimLine Aim = GetAutoAimForTargetLine(Other, Player.GetViewLocation(), Player.GetViewRotation().Vector(), AutoAimMinDistance, AimRange, true);
		if (Aim.bWasAimChanged && Aim.AutoAimedAtComponent != nullptr)
		{
			Target = Aim.AutoAimedAtComponent;
			TargetPoint = Aim.AutoAimedAtComponent.GetWorldLocation();
			TargetNormal = FVector::ZeroVector;
			TargetBone = NAME_None;
			bHoming = true;
			return true;
		}
		FHitResult Hit;
		if (!TraceView(Hit) || Hit.Component == nullptr || !IsComponentPierceable(Hit.Component))
		{
			OutReason = "the human looks at no auto-aim target or pierceable surface for Cody";
			return false;
		}
		Target = Hit.Component;
		TargetPoint = Hit.ImpactPoint - Hit.ImpactNormal;
		TargetNormal = Hit.ImpactNormal;
		TargetBone = Hit.BoneName;
		bHoming = false;
		return true;
	}

	void RecallOldestNail()
	{
		AHazePlayerCharacter Other = Companion();
		UNailWielderComponent Wielder = UNailWielderComponent::Get(Other);
		if (Wielder == nullptr || Wielder.NailsThrown.Num() == 0)
		{
			ItoAssist::RefuseManual("Weapon", "companion Cody has no thrown nail to recall");
			return;
		}
		ANailWeaponActor Oldest = Wielder.NailsThrown[0];
		RecallNailToWielder(Other, Oldest);
		ItoAssist::AcceptManual("Weapon", Oldest, "companion Cody recalls his oldest thrown nail (" + Wielder.NailsThrown.Num() + " thrown)");
	}

	// ------------------------------------------------------------------ tasks

	void StartHammer(UPrimitiveComponent Prim, EItoAssistMode Mode, FString Why)
	{
		AActor Actor = Prim.Owner;
		const bool bApproached = Task == EItoWeaponTask::Approach && Leased == Actor && ItoAssist::Owns(Actor);
		if (!bApproached && !ItoAssist::Acquire(Actor, "WeaponAssist", "May hammers " + Prim.GetName() + " of " + ItoLog::Describe(Actor), Why, nullptr, Mode))
		{
			if (Mode == EItoAssistMode::Manual)
				ItoAssist::RefuseManual("Weapon", "the assist lease is taken: " + ItoAssist::Describe());
			return;
		}
		if (Mode == EItoAssistMode::Manual && !bApproached)
			ItoAssist::AcceptManual("Weapon", Actor, "companion May hammers " + Prim.GetName());
		Task = EItoWeaponTask::Hammer;
		Leased = Actor;
		Target = Prim;
		HammerPrim = Prim;
		TaskStart = Now();
		AHazePlayerCharacter Other = Companion();
		const FVector Toward = Math::ConstrainVectorToPlane(Prim.WorldLocation - Other.ActorLocation, FVector::UpVector);
		if (!Toward.IsNearlyZero())
			Other.SetActorRotation(FRotator(0.f, Toward.Rotation().Yaw, 0.f));
		AHammerWeaponActor Hammer = GetHammerWeaponFromWielder(Other);
		if (Hammer != nullptr)
		{
			UHammerWeaponSettings Settings = UHammerWeaponSettings::GetSettings(Hammer);
			FHazeAnimationDelegate OnBlendingIn;
			FHazeAnimationDelegate OnBlendingOut;
			Other.PlaySlotAnimation(OnBlendingIn, OnBlendingOut, Settings.Default.AnimData);
		}
		ItoAssist::SetPhase(Actor, EItoAssistPhase::Engaging, "May swings from " + int(Other.ActorLocation.Distance(Prim.WorldLocation)) + " uu");
	}

	void StartNail(EItoAssistMode Mode, FString Why)
	{
		AActor Actor = Target.Owner;
		AHazePlayerCharacter Other = Companion();
		if (!ItoAssist::Acquire(Actor, "WeaponAssist", "Cody throws a nail at " + Target.Name.ToString() + " of " + ItoLog::Describe(Actor), Why, nullptr, Mode))
		{
			if (Mode == EItoAssistMode::Manual)
				ItoAssist::RefuseManual("Weapon", "the assist lease is taken: " + ItoAssist::Describe());
			Target = nullptr;
			return;
		}
		if (Mode == EItoAssistMode::Manual)
			ItoAssist::AcceptManual("Weapon", Actor, "companion Cody takes a nail to hand and throws it at " + Target.Name.ToString());
		Task = EItoWeaponTask::Nail;
		Leased = Actor;
		TaskStart = Now();
		Other.SetCapabilityActionState(n"AlwaysAim", EHazeActionState::Active);
		ItoAssist::SetPhase(Actor, EItoAssistPhase::Preparing, "Cody aims to take a nail to hand");
	}

	void UpdateTask()
	{
		if (!ItoAssist::Owns(Leased))
		{
			Finish("the assist lease was taken over or cleared", true);
			return;
		}
		FString Reason = "";
		AHazePlayerCharacter Other = Companion();
		if (Other == nullptr || IsPlayerDead(Other) || Target == nullptr || Target.Owner == nullptr)
		{
			Finish(Target == nullptr || Target.Owner == nullptr ? "the target is gone" : "the companion is gone", true);
			return;
		}
		if (Task == EItoWeaponTask::Approach)
		{
			const float Distance = Other.ActorLocation.Distance(HammerPrim.WorldLocation);
			if (Distance <= CompanionReach * 0.8f)
			{
				ItoCompanionMove::Release("WeaponAssist", "within hammer reach of " + Target.Owner.Name.ToString());
				StartHammer(HammerPrim, EItoAssistMode::Manual, "arrived " + int(Distance) + " uu from it");
			}
			else if (Now() - TaskStart > ApproachTime)
				Finish("companion May did not reach " + ItoLog::Describe(Target.Owner) + " in " + int(ApproachTime) + " s (" + int(Distance) + " uu left)", true);
			else
				ItoCompanionMove::MoveToward("WeaponAssist", "walk to " + Target.Owner.Name.ToString() + " to hammer it", HammerPrim.WorldLocation,
					Distance > ApproachSprint, CompanionReach * 0.5f);
			return;
		}
		if (Task == EItoWeaponTask::Hammer)
		{
			if (Now() - TaskStart < SwingDelay)
				return;
			TArray<UPrimitiveComponent> Prims;
			Prims.Add(HammerPrim);
			NotifyHammerableComponentsOfHit(Other, Prims);
			Finish("May hammered " + Target.Name.ToString() + " of " + ItoLog::Describe(Target.Owner) + " through NotifyHammerableComponentsOfHit", false);
			return;
		}
		UNailWielderComponent Wielder = UNailWielderComponent::Get(Other);
		if (Wielder == nullptr || (!Wielder.HasNailEquippedToHand() && !Wielder.HasNailsEquipped()))
		{
			Finish("companion Cody has no nail left on his back (D-pad down recalls the oldest one)", true);
			return;
		}
		if (!Wielder.HasNailEquippedToHand())
		{
			if (Now() - TaskStart > EquipTimeout)
				Finish("companion Cody did not take a nail to hand in " + int(EquipTimeout * 1000.f) + " ms", true);
			return;
		}
		ANailWeaponActor Nail = Wielder.NailEquippedToHand;
		const FVector Toward = TargetPoint - Nail.ActorLocation;
		const FVector Direction = Toward.GetSafeNormal();
		FNailTargetData Data;
		Data.bHoming = true;
		Data.bWasHoming = true;
		Data.SetTargetLocation(TargetPoint, TargetNormal, Target, TargetBone);
		Data.Direction = Direction;
		Data.TraceEnd = TargetPoint + Direction * 100.f;
		RemoveNailWeaponFromWielder(Nail);
		Wielder.ThrowNail(Nail, Data, ThrowStrength);
		Finish("Cody threw " + Nail.Name.ToString() + " at " + Target.Name.ToString() + " of " + ItoLog::Describe(Target.Owner) + " from "
			+ int(Other.ActorLocation.Distance(TargetPoint)) + " uu; the original nail flight pierces it", false);
	}

	void Finish(FString Outcome, bool bFailure)
	{
		AHazePlayerCharacter Other = Companion();
		if (Task == EItoWeaponTask::Nail && Other != nullptr)
			Other.SetCapabilityActionState(n"AlwaysAim", EHazeActionState::Inactive);
		AActor Finished = Leased;
		if (Task == EItoWeaponTask::Approach)
			ItoCompanionMove::Release("WeaponAssist", Outcome);
		if (Finished != nullptr && ItoAssist::Owns(Finished) && ItoAssist::IsAssistTask())
			ItoContext::SetAssistResult(bFailure ? "no assistance" : "Weapon: " + Outcome, bFailure ? Outcome : "");
		Task = EItoWeaponTask::None;
		Leased = nullptr;
		Target = nullptr;
		HammerPrim = nullptr;
		if (bFailure)
			ItoLog::Warning("WeaponAssist", "stopped: " + Outcome);
		if (Finished != nullptr)
			ItoAssist::Release(Finished, Outcome);
	}
}
