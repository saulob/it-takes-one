import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoContext;
import ItTakesOne.ItoHammerNail;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoCoop;
import Cake.Weapons.Hammer.HammerWeaponStatics;
import Cake.Weapons.Hammer.HammerableStatics;
import Cake.Weapons.Hammer.HammerWeaponSettings;
import Cake.Weapons.Hammer.HammerWeaponActor;
import Cake.Weapons.Hammer.HammerableComponent;
import Cake.Weapons.Nail.NailWeaponStatics;
import Cake.Weapons.Nail.NailWielderComponent;
import Cake.Weapons.Nail.NailWeaponActor;
import Peanuts.Aiming.AutoAimTarget;
import Vino.Pierceables.PierceableComponent;
import Vino.Collision.OverlapStatics;
import Vino.PlayerHealth.PlayerHealthStatics;
import Cake.LevelSpecific.Shed.ToolBoxBoss.AntiRustSprayCan;

enum EItoBossTask
{
	None,
	ApproachNail,
	Nail,
	WaitNail,
	ApproachHammer,
	Hammer,
	WaitHammer,
	ApproachSpade,
	HoldSpade,
	SprayCan,
	WaitSprayCan
};

class UItoToolboxBossState : UObjectTickable
{
	AActor Boss;
	EItoBossTask Task = EItoBossTask::None;
	EItoAssistMode Mode = EItoAssistMode::Auto;
	float TaskStart = 0.f;
	float NextAction = 0.f;
	float RetryAt = -100.f;
	float ScanAt = -100.f;
	UAutoAimTargetComponent Aim;
	UPrimitiveComponent Prim;
	FName TargetBone = NAME_None;
	ANailWeaponActor Nail;
	float SwingStart = 0.f;
	bool bSwingSent = false;
	bool bImpactLogged = false;
	bool bMissLogged = false;
	float LastHammerAt = -100.f;
	UPrimitiveComponent LastHammerPrim;
	FString LastHammerText = "";
	FString LastOutcome = "";
	int HammerHits = 0;
	FString LastMissTarget = "";
	bool bPadlockPhase = true;
	bool bArmPinned = false;
	AActor Can;
	float LastCanHitAt = -100.f;

	// The boss's own events: the evidence a hammer hit or an arm pin really happened.
	UFUNCTION()
	void ItoOnHammered(AActor Hammering, AActor Hammered, FComponentsBeingHammered Components)
	{
		if (Boss == nullptr || Hammered != Boss)
			return;
		LastHammerAt = Time::GetRealTimeSeconds();
		LastHammerPrim = Components.Hammered.Num() > 0 ? Components.Hammered[0] : nullptr;
		LastHammerText = "";
		for (UPrimitiveComponent Component : Components.Hammered)
		{
			if (Component == nullptr)
				continue;
			LastHammerText += (LastHammerText.IsEmpty() ? "" : ", ") + Component.GetName();
		}
		ItoLog::Info("ToolboxBoss", "boss Hammered event from " + (Hammering != nullptr ? Hammering.Name.ToString() : "none") + ": " + LastHammerText);
	}

	UFUNCTION()
	void ItoOnPierced(AActor Piercer, AActor Pierced, UPrimitiveComponent Component, FHitResult Hit)
	{
		if (Boss == nullptr || Pierced != Boss)
			return;
		if (Component == ItoHammerNail::PrimitiveNamed(Boss, "Box"))
		{
			bArmPinned = true;
			ItoLog::Info("ToolboxBoss", "boss Pierced event on Box by " + (Piercer != nullptr ? Piercer.Name.ToString() : "none") + ": the arm is pinned");
		}
	}

	// The spray can's own pierce event; its Blueprint recalls the nail at once, so IsPiercedBy cannot be polled.
	UFUNCTION()
	void ItoOnSprayCanPierced(AActor Piercer, AActor Pierced, UPrimitiveComponent Component, FHitResult Hit)
	{
		if (Can == nullptr || Pierced != Can)
			return;
		LastCanHitAt = Time::GetRealTimeSeconds();
		ItoLog::Info("ToolboxBoss", "spray can pierced by " + (Piercer != nullptr ? Piercer.Name.ToString() : "none"));
	}

	UFUNCTION()
	void ItoOnUnpierced()
	{
		if (Boss == nullptr)
			return;
		bArmPinned = false;
		ItoLog::Info("ToolboxBoss", "boss Unpierced event: the arm is free again");
	}
};

namespace UItoToolboxBossState
{
	UItoToolboxBossState Get()
	{
		return Cast<UItoToolboxBossState>(Game::GetSingleton(UItoToolboxBossState::StaticClass()));
	}
};

namespace ItoToolboxBoss
{
	const float BossReach = 8000.f;
	const float NailRange = 3000.f;
	const float HammerReach = 4000.f;
	const float SpadeReach = 4000.f;
	const float NailFlight = 2.5f;
	const float NailRetry = 4.f;
	const float HammerSwing = 1.f;
	const float SwingDelay = 0.35f;
	const float ConfirmTime = 0.9f;
	const float ApproachTime = 9.f;
	const float ScanInterval = 0.2f;
	const int MaxPadlockHits = 10;
	const int MaxSpadeHits = 3;

	float Now()
	{
		return Time::GetRealTimeSeconds();
	}

	AHazePlayerCharacter CompanionOf(AHazePlayerCharacter Human)
	{
		return Human != nullptr ? Human.OtherPlayer : nullptr;
	}

	UPrimitiveComponent Part(AActor Boss, FString Name)
	{
		return Cast<UPrimitiveComponent>(ItoHammerNail::PartNamed(Boss, Name));
	}

	UAutoAimTargetComponent AimNamed(AActor Boss, FString Name)
	{
		return Cast<UAutoAimTargetComponent>(ItoHammerNail::PartNamed(Boss, Name));
	}

	bool HasCollision(UPrimitiveComponent Component)
	{
		return Component != nullptr && Component.IsCollisionEnabled();
	}

	bool IsSpadePhase(AActor Boss)
	{
		UPrimitiveComponent First = Part(Boss, "Sphere");
		UPrimitiveComponent Second = Part(Boss, "Sphere1");
		return First != nullptr && Second != nullptr && !HasCollision(First) && !HasCollision(Second);
	}

	bool IsArmPinned(AActor Boss)
	{
		UPierceableComponent Pierceable = UPierceableComponent::Get(Boss);
		return Pierceable != nullptr && Pierceable.IsPierced();
	}

	UAutoAimTargetComponent ArmTarget(AActor Boss, AHazePlayerCharacter Cody)
	{
		UAutoAimTargetComponent Arm = AimNamed(Boss, "AutoAimTargetComponent1");
		UPrimitiveComponent Box = Part(Boss, "Box");
		if (Arm != nullptr && Box != nullptr && Box.IsCollisionEnabled() && Cody != nullptr && Arm.PlayerCanTarget(Cody))
			return Arm;
		return nullptr;
	}

	// Sphere is the first padlock, Sphere1 the second; each has its own auto-aim target for May.
	UPrimitiveComponent PadlockPrim(AActor Boss, bool& bSecond)
	{
		UPrimitiveComponent First = Part(Boss, "Sphere");
		if (HasCollision(First))
		{
			bSecond = false;
			return First;
		}
		UPrimitiveComponent Second = Part(Boss, "Sphere1");
		if (HasCollision(Second))
		{
			bSecond = true;
			return Second;
		}
		return nullptr;
	}

	UAutoAimTargetComponent PadlockAim(AActor Boss, bool bSecond)
	{
		return AimNamed(Boss, bSecond ? "AutoAimTargetComponent2" : "AutoAimTargetComponent");
	}

	UPrimitiveComponent SpadePrim(AActor Boss)
	{
		UPrimitiveComponent Spade = Part(Boss, "HammerableBox");
		return Spade != nullptr && IsComponentHammerable(Spade) ? Spade : nullptr;
	}

	bool HumanOnSpade(AHazePlayerCharacter Human, AActor Boss)
	{
		UPrimitiveComponent Trigger = Part(Boss, "CodySpadeTrigger");
		if (Trigger == nullptr || Human == nullptr)
			return false;
		TArray<AHazePlayerCharacter> Players;
		TracePlayersOverlappingComponent(Trigger, Players);
		return Players.Contains(Human);
	}

	bool CompanionOnSpade(AHazePlayerCharacter CompanionPlayer, AActor Boss)
	{
		return HumanOnSpade(CompanionPlayer, Boss);
	}

	AActor FindSprayCan()
	{
		TArray<AActor> Found;
		Gameplay::GetAllActorsOfClass(AAntiRustSprayCan::StaticClass(), Found);
		return Found.Num() > 0 ? Found[0] : nullptr;
	}

	// The boss opens the can's target (Cody only, off by default) for the short slow-motion launch after the spade hit.
	UAutoAimTargetComponent SprayCanTarget(UItoToolboxBossState State, AHazePlayerCharacter Cody)
	{
		if (State == nullptr || State.Can == nullptr || Cody == nullptr || !Cody.IsCody())
			return nullptr;
		UAutoAimTargetComponent Aim = UAutoAimTargetComponent::Get(State.Can);
		return Aim != nullptr && Aim.PlayerCanTarget(Cody) ? Aim : nullptr;
	}

	FNailTargetData NailDataAt(UAutoAimTargetComponent Aim, FVector From, FName Bone)
	{
		const FVector Toward = Aim.WorldLocation - From;
		const FVector Direction = Toward.GetSafeNormal();
		FNailTargetData Data;
		Data.bHoming = true;
		Data.bWasHoming = true;
		Data.SetTargetLocation(Aim.WorldLocation, FVector::ZeroVector, Aim, Bone);
		Data.Direction = Direction;
		Data.TraceEnd = Aim.WorldLocation + Direction * 100.f;
		return Data;
	}

	FString TargetName(USceneComponent Target)
	{
		if (Target == nullptr)
			return "none";
		return "" + Target.GetName();
	}

	void Bind(UItoToolboxBossState State, AActor Boss)
	{
		if (State == nullptr || State.Boss == Boss)
			return;
		State.Boss = Boss;
		if (Boss == nullptr)
			return;
		UHammerableComponent Hammerable = UHammerableComponent::Get(Boss);
		if (Hammerable != nullptr)
			Hammerable.OnHammered.AddUFunction(State, n"ItoOnHammered");
		UPierceableComponent Pierceable = UPierceableComponent::Get(Boss);
		if (Pierceable != nullptr)
		{
			Pierceable.Pierced.AddUFunction(State, n"ItoOnPierced");
			Pierceable.Unpierced.AddUFunction(State, n"ItoOnUnpierced");
		}
		State.LastHammerAt = -100.f;
		State.LastMissTarget = "";
		State.Can = FindSprayCan();
		UPierceableComponent CanPierceable = State.Can != nullptr ? UPierceableComponent::Get(State.Can) : nullptr;
		if (CanPierceable != nullptr)
			CanPierceable.ConsecutivelyPierced.AddUFunction(State, n"ItoOnSprayCanPierced");
	}

	FString StateName(EItoBossTask Task)
	{
		switch (Task)
		{
			case EItoBossTask::ApproachNail: return "approach nail";
			case EItoBossTask::Nail: return "nail";
			case EItoBossTask::WaitNail: return "waiting for the nail";
			case EItoBossTask::ApproachHammer: return "approach hammer";
			case EItoBossTask::Hammer: return "hammer";
			case EItoBossTask::WaitHammer: return "waiting for the hammer hit";
			case EItoBossTask::ApproachSpade: return "approach spade";
			case EItoBossTask::HoldSpade: return "holding the spade";
			case EItoBossTask::SprayCan: return "nail the spray can";
			case EItoBossTask::WaitSprayCan: return "waiting for the spray can hit";
			case EItoBossTask::None: return "idle";
		}
		return "unknown";
	}

	bool Active()
	{
		UItoToolboxBossState State = UItoToolboxBossState::Get();
		return State != nullptr && State.Task != EItoBossTask::None;
	}

	void Stop(FString Why)
	{
		if (Active())
			Finish(Why, true);
		UItoToolboxBossState State = UItoToolboxBossState::Get();
		if (State != nullptr)
			State.LastMissTarget = "";
	}

	FString Describe()
	{
		UItoToolboxBossState State = UItoToolboxBossState::Get();
		if (State == nullptr || State.Task == EItoBossTask::None)
			return "none";
		return "ToolboxBoss " + StateName(State.Task) + " on " + (State.Boss != nullptr ? State.Boss.Name.ToString() : "none") + " (" + State.LastOutcome + ")";
	}

	// The companion's own part of the current boss phase; no boss, phase or health is ever forced.
	void Update(AHazePlayerCharacter Human, float DeltaTime)
	{
		UItoToolboxBossState State = UItoToolboxBossState::Get();
		if (State == nullptr)
			return;
		if (Human == nullptr || !ItoSolo::IsSessionActive() || Game::IsInLoadingScreen())
		{
			if (State.Task != EItoBossTask::None)
				Finish("solo session ended", true);
			return;
		}
		FItoWeaponMechanism Row;
		if (!ItoHammerNail::NearestRole(Human, "Boss", BossReach, Row) || !ItoSolo::ShouldAdapt(Row.Actor, "HammerNail"))
		{
			if (State.Task != EItoBossTask::None)
				Finish("the Toolbox boss is gone or out of adaptation scope", true);
			return;
		}
		Bind(State, Row.Actor);
		AHazePlayerCharacter Other = CompanionOf(Human);
		if (Other == nullptr || IsPlayerDead(Other) || Other.bIsControlledByCutscene || Human.bIsControlledByCutscene)
		{
			if (State.Task != EItoBossTask::None)
				Finish("the companion or the human is dead or in a cutscene", true);
			return;
		}
		if (Now() >= State.ScanAt)
		{
			State.ScanAt = Now() + ScanInterval;
			State.bPadlockPhase = !IsSpadePhase(State.Boss);
			State.bArmPinned = IsArmPinned(State.Boss);
			if (Human.IsMay())
			{
				UAutoAimTargetComponent Arm = ArmTarget(State.Boss, CompanionOf(Human));
				if (Arm == nullptr || !Arm.PlayerCanTarget(CompanionOf(Human)))
					State.LastMissTarget = "";
			}
		}
		if (State.Task == EItoBossTask::None)
		{
			if (ItoAssist::IsBusy())
				return;
			if (Now() < State.RetryAt || Now() < State.NextAction)
				return;
			StartAuto(Human);
			return;
		}
		if (!ItoAssist::Owns(State.Boss) || ItoAssist::OwnerPlayer() == Human)
		{
			Finish("the assist lease was taken over, cleared or its owner became the human", true);
			return;
		}
		ItoCoopTask::Adopt(State.Boss, "opens the boss target", "a pierce, broken lock or spade launch");
		Drive(Human, DeltaTime);
	}

	void StartAuto(AHazePlayerCharacter Human)
	{
		UItoToolboxBossState State = UItoToolboxBossState::Get();
		if (State == nullptr)
			return;
		if (Human.IsCody())
		{
			if (!State.bArmPinned)
			{
				if (State.bPadlockPhase)
					return;
			}
			else if (StartPadlock(Human, EItoAssistMode::Auto))
				return;
			if (!State.bPadlockPhase && HumanOnSpade(Human, State.Boss))
				StartSpadeHammer(Human, EItoAssistMode::Auto);
			return;
		}
		if (SprayCanTarget(State, CompanionOf(Human)) != nullptr)
		{
			StartSprayCan(Human, EItoAssistMode::Auto);
			return;
		}
		if (!State.bPadlockPhase)
		{
			if (Human.ActorLocation.Distance(State.Boss.ActorLocation) < SpadeReach && !CompanionOnSpade(CompanionOf(Human), State.Boss))
				StartSpadeApproach(Human, EItoAssistMode::Auto);
			return;
		}
		if (!State.bArmPinned)
			StartNail(Human, EItoAssistMode::Auto);
	}

	bool StartNail(AHazePlayerCharacter Human, EItoAssistMode Mode)
	{
		UItoToolboxBossState State = UItoToolboxBossState::Get();
		AHazePlayerCharacter Cody = State != nullptr ? CompanionOf(Human) : nullptr;
		if (State == nullptr || Cody == nullptr || !Cody.IsCody())
			return false;
		if (State.bArmPinned)
			return false;
		UAutoAimTargetComponent Arm = ArmTarget(State.Boss, Cody);
		if (Arm == nullptr)
		{
			LastRefusal("the boss has not opened AutoAimTargetComponent1 (Box, the arm) for Cody");
			return false;
		}
		UNailWielderComponent Wielder = UNailWielderComponent::Get(Cody);
		if (Wielder == nullptr)
		{
			LastRefusal("the companion Cody has no nail wielder");
			return false;
		}
		if (!Wielder.HasNailEquippedToHand() && !Wielder.HasNailsEquipped())
		{
			if (Wielder.NailsThrown.Num() > 0)
				RecallNailToWielder(Cody, Wielder.NailsThrown[0]);
			LastRefusal("the companion Cody recalls a nail first");
			State.NextAction = Now() + 1.f;
			return false;
		}
		if (State.LastMissTarget == TargetName(Arm))
			return false;
		if (!ItoAssist::Acquire(State.Boss, "WeaponAssist", "Toolbox boss Cody nails the arm", "the boss opened AutoAimTargetComponent1 (Box) for Cody",
			nullptr, Mode))
			return false;
		State.Task = EItoBossTask::Nail;
		State.Mode = Mode;
		State.TaskStart = Now();
		State.NextAction = Now();
		State.Aim = Arm;
		State.Prim = Part(State.Boss, "Box");
		State.HammerHits = 0;
		ItoAssist::SetPhase(State.Boss, EItoAssistPhase::Preparing, "Cody takes a nail to hand and aims at the arm");
		if (Mode == EItoAssistMode::Manual)
			ItoAssist::AcceptManual("Weapon", State.Boss, "companion Cody aims at the arm");
		if (Cody.ActorLocation.Distance(Arm.WorldLocation) > NailRange)
			State.Task = EItoBossTask::ApproachNail;
		return true;
	}

	// Only Cody's nail damages the can; with a human May the companion Cody throws while the boss keeps the target open.
	bool StartSprayCan(AHazePlayerCharacter Human, EItoAssistMode Mode)
	{
		UItoToolboxBossState State = UItoToolboxBossState::Get();
		AHazePlayerCharacter Cody = State != nullptr ? CompanionOf(Human) : nullptr;
		UAutoAimTargetComponent CanAim = SprayCanTarget(State, Cody);
		if (CanAim == nullptr)
		{
			LastRefusal("the boss has not opened the spray can for Cody");
			return false;
		}
		if (UNailWielderComponent::Get(Cody) == nullptr || Cody.ActorLocation.Distance(CanAim.WorldLocation) > BossReach)
		{
			LastRefusal("the companion Cody has no nail wielder or is too far from the spray can");
			return false;
		}
		if (ItoCoop::CompanionFor(State.Can, Human, "ToolboxSprayCan", "companion Cody nails the anti-rust spray can while the boss opens it",
			Mode == EItoAssistMode::Auto) == nullptr)
			return false;
		if (!ItoAssist::Acquire(State.Boss, "WeaponAssist", "Toolbox boss Cody nails the spray can", "the boss opened the spray can's AutoAimTarget for Cody",
			nullptr, Mode))
			return false;
		State.Task = EItoBossTask::SprayCan;
		State.Mode = Mode;
		State.TaskStart = Now();
		State.NextAction = Now();
		State.Aim = CanAim;
		State.Prim = nullptr;
		State.HammerHits = 0;
		ItoAssist::SetPhase(State.Boss, EItoAssistPhase::Engaging, "Cody takes a nail to hand and aims at the spray can");
		if (Mode == EItoAssistMode::Manual)
			ItoAssist::AcceptManual("Weapon", State.Boss, "companion Cody nails the spray can");
		return true;
	}

	bool StartPadlock(AHazePlayerCharacter Human, EItoAssistMode Mode)
	{
		UItoToolboxBossState State = UItoToolboxBossState::Get();
		AHazePlayerCharacter May = State != nullptr ? CompanionOf(Human) : nullptr;
		if (State == nullptr || May == nullptr || !May.IsMay())
			return false;
		if (!State.bArmPinned)
		{
			LastRefusal("the arm is not pinned by Cody's nail yet");
			return false;
		}
		bool bSecond = false;
		UPrimitiveComponent Padlock = PadlockPrim(State.Boss, bSecond);
		if (Padlock == nullptr)
			return false;
		UAutoAimTargetComponent OpenAim = PadlockAim(State.Boss, bSecond);
		if (OpenAim == nullptr || !OpenAim.PlayerCanTarget(May))
		{
			LastRefusal("the " + (bSecond ? FString("second") : FString("first")) + " padlock is not open for May");
			return false;
		}
		if (!ItoAssist::Acquire(State.Boss, "WeaponAssist", "Toolbox boss May hammers the padlock", "the arm is pinned and "
			+ (bSecond ? FString("Sphere1") : FString("Sphere")) + " is open", nullptr, Mode))
			return false;
		State.Task = EItoBossTask::Hammer;
		State.Mode = Mode;
		State.TaskStart = Now();
		State.NextAction = Now();
		State.Prim = Padlock;
		State.Aim = OpenAim;
		State.HammerHits = 0;
		ItoAssist::SetPhase(State.Boss, EItoAssistPhase::Engaging, "May hammers " + Padlock.GetName() + " while the arm is pinned");
		if (Mode == EItoAssistMode::Manual)
			ItoAssist::AcceptManual("Weapon", State.Boss, "companion May hammers " + Padlock.GetName());
		if (May.ActorLocation.Distance(Padlock.WorldLocation) > HammerReach)
			State.Task = EItoBossTask::ApproachHammer;
		return true;
	}

	bool StartSpadeHammer(AHazePlayerCharacter Human, EItoAssistMode Mode)
	{
		UItoToolboxBossState State = UItoToolboxBossState::Get();
		AHazePlayerCharacter May = State != nullptr ? CompanionOf(Human) : nullptr;
		if (State == nullptr || May == nullptr || !May.IsMay())
			return false;
		UPrimitiveComponent Spade = SpadePrim(State.Boss);
		if (Spade == nullptr)
			return false;
		if (!ItoAssist::Acquire(State.Boss, "WeaponAssist", "Toolbox boss May hammers the spade", "Cody stands on the spade trigger",
			nullptr, Mode))
			return false;
		State.Task = EItoBossTask::Hammer;
		State.Mode = Mode;
		State.TaskStart = Now();
		State.NextAction = Now();
		State.Prim = Spade;
		State.Aim = nullptr;
		State.HammerHits = 0;
		ItoAssist::SetPhase(State.Boss, EItoAssistPhase::Engaging, "May hammers the spade while Cody holds it down");
		if (Mode == EItoAssistMode::Manual)
			ItoAssist::AcceptManual("Weapon", State.Boss, "companion May hammers the spade");
		if (May.ActorLocation.Distance(Spade.WorldLocation) > HammerReach)
			State.Task = EItoBossTask::ApproachHammer;
		return true;
	}

	void StartSpadeApproach(AHazePlayerCharacter Human, EItoAssistMode Mode)
	{
		UItoToolboxBossState State = UItoToolboxBossState::Get();
		if (State == nullptr || State.Boss == nullptr || Human == nullptr)
			return;
		AHazePlayerCharacter Cody = CompanionOf(Human);
		if (Cody == nullptr || !Cody.IsCody())
			return;
		UPrimitiveComponent Trigger = Part(State.Boss, "CodySpadeTrigger");
		if (Trigger == nullptr)
			return;
		const bool bAlready = CompanionOnSpade(Cody, State.Boss);
		if (!ItoAssist::Acquire(State.Boss, "WeaponAssist", "Toolbox boss Cody holds the spade",
			bAlready ? "Cody already stands on the spade trigger" : "May needs Cody on the spade trigger", nullptr, Mode))
			return;
		if (bAlready)
		{
			State.Task = EItoBossTask::HoldSpade;
			State.Mode = Mode;
			State.TaskStart = Now();
			State.Prim = Trigger;
			ItoAssist::SetPhase(State.Boss, EItoAssistPhase::Holding, "Cody already holds the spade down for May");
			if (Mode == EItoAssistMode::Manual)
				ItoAssist::AcceptManual("Weapon", State.Boss, "companion Cody holds the spade trigger");
			return;
		}
		State.Task = EItoBossTask::ApproachSpade;
		State.Mode = Mode;
		State.TaskStart = Now();
		State.Prim = Trigger;
		ItoAssist::SetPhase(State.Boss, EItoAssistPhase::Preparing, "Cody walks to the spade trigger");
		if (Mode == EItoAssistMode::Manual)
			ItoAssist::AcceptManual("Weapon", State.Boss, "companion Cody walks to the spade trigger");
	}

	void Drive(AHazePlayerCharacter Human, float DeltaTime)
	{
		UItoToolboxBossState State = UItoToolboxBossState::Get();
		if (State == nullptr)
			return;
		switch (State.Task)
		{
			case EItoBossTask::ApproachNail: DriveApproachNail(Human); break;
			case EItoBossTask::Nail: DriveNail(Human); break;
			case EItoBossTask::WaitNail: DriveWaitNail(Human); break;
			case EItoBossTask::ApproachHammer: DriveApproachHammer(Human); break;
			case EItoBossTask::Hammer: DriveHammer(Human); break;
			case EItoBossTask::WaitHammer: DriveWaitHammer(Human); break;
			case EItoBossTask::ApproachSpade: DriveApproachSpade(Human); break;
			case EItoBossTask::HoldSpade: DriveHoldSpade(Human); break;
			case EItoBossTask::SprayCan: DriveSprayCan(Human); break;
			case EItoBossTask::WaitSprayCan: DriveWaitSprayCan(Human); break;
			case EItoBossTask::None: break;
		}
	}

	void DriveApproachNail(AHazePlayerCharacter Human)
	{
		UItoToolboxBossState State = UItoToolboxBossState::Get();
		AHazePlayerCharacter Cody = CompanionOf(Human);
		if (State == nullptr || Cody == nullptr || State.Aim == nullptr || !State.Aim.PlayerCanTarget(Cody))
		{
			Finish("the arm target closed while Cody approached it", true);
			return;
		}
		if (Cody.ActorLocation.Distance(State.Aim.WorldLocation) <= NailRange)
		{
			ItoCompanionMove::Release("ToolboxBoss", "within nail range of the arm");
			State.Task = EItoBossTask::Nail;
			State.NextAction = Now() + 0.2f;
			ItoAssist::SetPhase(State.Boss, EItoAssistPhase::Engaging, "Cody is in range of the arm");
			return;
		}
		if (Now() - State.TaskStart > ApproachTime)
		{
			Finish("companion Cody did not reach the arm in " + int(ApproachTime) + " s", true);
			return;
		}
		ItoCompanionMove::MoveToward("ToolboxBoss", "walk into range of the arm", Human.ActorLocation, true, 500.f);
	}

	void DriveNail(AHazePlayerCharacter Human)
	{
		UItoToolboxBossState State = UItoToolboxBossState::Get();
		AHazePlayerCharacter Cody = CompanionOf(Human);
		UNailWielderComponent Wielder = Cody != nullptr ? UNailWielderComponent::Get(Cody) : nullptr;
		if (State == nullptr || Cody == nullptr || Wielder == nullptr || State.Aim == nullptr)
		{
			Finish("the nail target or the companion is gone", true);
			return;
		}
		if (State.bArmPinned)
		{
			Finish("the arm is already pinned", false);
			return;
		}
		if (!State.Aim.PlayerCanTarget(Cody))
		{
			Finish("the boss closed AutoAimTargetComponent1 before the throw", true);
			return;
		}
		if (Cody.ActorLocation.Distance(State.Aim.WorldLocation) > NailRange)
		{
			State.Task = EItoBossTask::ApproachNail;
			return;
		}
		if (!Wielder.HasNailEquippedToHand() && !Wielder.HasNailsEquipped())
		{
			if (Wielder.NailsThrown.Num() > 0)
				RecallNailToWielder(Cody, Wielder.NailsThrown[0]);
			Finish("companion Cody has no nail left on his back (D-pad down recalls the oldest one)", true);
			return;
		}
		if (!Wielder.HasNailEquippedToHand())
		{
			Cody.SetCapabilityActionState(n"AlwaysAim", EHazeActionState::Active);
			if (Now() - State.TaskStart > 3.5f)
				Finish("companion Cody did not take a nail to hand in 3500 ms; the task stays available for the next window", true);
			return;
		}
		if (Now() < State.NextAction)
			return;
		ANailWeaponActor Thrown = Wielder.NailEquippedToHand;
		FNailTargetData Data = NailDataAt(State.Aim, Thrown.ActorLocation, State.TargetBone);
		RemoveNailWeaponFromWielder(Thrown);
		Wielder.ThrowNail(Thrown, Data, 20000.f);
		State.Nail = Thrown;
		State.Task = EItoBossTask::WaitNail;
		State.TaskStart = Now();
		State.NextAction = Now() + NailFlight;
		Cody.SetCapabilityActionState(n"AlwaysAim", EHazeActionState::Inactive);
		ItoAssist::SetPhase(State.Boss, EItoAssistPhase::Completing, "the nail flies at AutoAimTargetComponent1 (Box)");
		ItoLog::Info("ToolboxBoss", "Cody threw " + Thrown.Name.ToString() + " at AutoAimTargetComponent1 (Box) from "
			+ int(Cody.ActorLocation.Distance(State.Aim.WorldLocation)) + " uu; waiting for the pierce event");
	}

	void DriveWaitNail(AHazePlayerCharacter Human)
	{
		UItoToolboxBossState State = UItoToolboxBossState::Get();
		AHazePlayerCharacter Cody = CompanionOf(Human);
		UNailWielderComponent Wielder = Cody != nullptr ? UNailWielderComponent::Get(Cody) : nullptr;
		if (State == nullptr || State.Nail == nullptr || !System::IsValid(State.Nail))
		{
			Finish("the thrown nail is gone without piercing the arm", true);
			State.LastMissTarget = "AutoAimTargetComponent1";
			State.RetryAt = Now() + NailRetry;
			return;
		}
		UPierceableComponent Pierceable = UPierceableComponent::Get(State.Boss);
		if (Pierceable != nullptr && Pierceable.IsPiercedBy(State.Nail))
		{
			State.bArmPinned = true;
			ItoLog::Info("ToolboxBoss", "nail impact confirmed on Box: the pierce event pinned the arm for the boss's own 12 s window");
			ItoContext::NoteCompleted("Toolbox boss arm pinned by Cody's nail");
			Finish("Cody's nail pierced Box and pinned the arm", false);
			return;
		}
		if (Now() >= State.NextAction)
		{
			if (Wielder != nullptr)
				RecallNailToWielder(Cody, State.Nail);
			State.LastMissTarget = "AutoAimTargetComponent1";
			State.RetryAt = Now() + NailRetry;
			Finish("the nail did not pierce Box within " + int(NailFlight * 1000.f) + " ms; recalled for a later window", true);
		}
	}

	void DriveSprayCan(AHazePlayerCharacter Human)
	{
		UItoToolboxBossState State = UItoToolboxBossState::Get();
		AHazePlayerCharacter Cody = CompanionOf(Human);
		UNailWielderComponent Wielder = Cody != nullptr ? UNailWielderComponent::Get(Cody) : nullptr;
		if (State == nullptr || Wielder == nullptr || State.Aim == nullptr || SprayCanTarget(State, Cody) != State.Aim)
		{
			Finish("the boss closed the spray can's target before the throw", true);
			return;
		}
		if (!Wielder.HasNailEquippedToHand())
		{
			if (!Wielder.HasNailsEquipped() && Wielder.NailsThrown.Num() > 0 && !Wielder.IsNailBeingRecalled(Wielder.NailsThrown[0]))
				RecallNailToWielder(Cody, Wielder.NailsThrown[0]);
			Cody.SetCapabilityActionState(n"AlwaysAim", EHazeActionState::Active);
			if (Now() - State.TaskStart > 3.5f)
				Finish("companion Cody did not take a nail to hand in 3500 ms while the spray can was open", true);
			return;
		}
		ANailWeaponActor Thrown = Wielder.NailEquippedToHand;
		FNailTargetData Data = NailDataAt(State.Aim, Thrown.ActorLocation, State.TargetBone);
		RemoveNailWeaponFromWielder(Thrown);
		Wielder.ThrowNail(Thrown, Data, 20000.f);
		State.Nail = Thrown;
		State.Task = EItoBossTask::WaitSprayCan;
		State.TaskStart = Now();
		State.NextAction = Now() + NailFlight;
		Cody.SetCapabilityActionState(n"AlwaysAim", EHazeActionState::Inactive);
		ItoAssist::SetPhase(State.Boss, EItoAssistPhase::Completing, "the nail flies at the spray can");
		ItoLog::Info("ToolboxBoss", "Cody threw " + Thrown.Name.ToString() + " at the spray can from "
			+ int(Cody.ActorLocation.Distance(State.Aim.WorldLocation)) + " uu; waiting for its pierce event");
	}

	void DriveWaitSprayCan(AHazePlayerCharacter Human)
	{
		UItoToolboxBossState State = UItoToolboxBossState::Get();
		if (State == nullptr)
			return;
		if (State.LastCanHitAt >= State.TaskStart)
		{
			ItoContext::NoteCompleted("Toolbox boss spray can hit by Cody's nail");
			State.NextAction = Now() + 1.f;
			Finish("Cody's nail hit the spray can (its own pierce event)", false);
			return;
		}
		if (Now() < State.NextAction)
			return;
		AHazePlayerCharacter Cody = CompanionOf(Human);
		if (Cody != nullptr && State.Nail != nullptr && System::IsValid(State.Nail))
			RecallNailToWielder(Cody, State.Nail);
		State.RetryAt = Now() + 0.5f;
		Finish("the nail did not hit the spray can within " + int(NailFlight * 1000.f) + " ms; recalled", true);
	}

	void DriveApproachHammer(AHazePlayerCharacter Human)
	{
		UItoToolboxBossState State = UItoToolboxBossState::Get();
		AHazePlayerCharacter May = CompanionOf(Human);
		if (State == nullptr || May == nullptr || State.Prim == nullptr)
		{
			Finish("the padlock or the companion is gone", true);
			return;
		}
		if (State.Aim != nullptr && !State.Aim.PlayerCanTarget(May))
		{
			Finish("the padlock closed while May approached it", true);
			return;
		}
		if (May.ActorLocation.Distance(State.Prim.WorldLocation) <= HammerReach)
		{
			ItoCompanionMove::Release("ToolboxBoss", "within hammer reach of the padlock");
			State.Task = EItoBossTask::Hammer;
			State.NextAction = Now();
			ItoAssist::SetPhase(State.Boss, EItoAssistPhase::Engaging, "May is in hammer reach");
			return;
		}
		if (Now() - State.TaskStart > ApproachTime)
		{
			Finish("companion May did not reach the padlock in " + int(ApproachTime) + " s", true);
			return;
		}
		ItoCompanionMove::MoveToward("ToolboxBoss", "walk into hammer reach of the padlock", Human.ActorLocation, false, 500.f);
	}

	void DriveHammer(AHazePlayerCharacter Human)
	{
		UItoToolboxBossState State = UItoToolboxBossState::Get();
		AHazePlayerCharacter May = CompanionOf(Human);
		if (State == nullptr || May == nullptr || State.Prim == nullptr)
		{
			Finish("the hammer target or the companion is gone", true);
			return;
		}
		if (State.Prim.GetName() == "HammerableBox" && !HumanOnSpade(Human, State.Boss))
		{
			Finish("the human Cody left the spade trigger", true);
			return;
		}
		if (State.Prim.GetName() != "HammerableBox" && !State.bArmPinned)
		{
			Finish("the arm is no longer pinned", true);
			return;
		}
		if (State.Prim.GetName() != "HammerableBox" && !State.Prim.IsCollisionEnabled())
		{
			Finish("the padlock broke after " + State.HammerHits + " hit(s)", false);
			return;
		}
		if (State.Prim.GetName() != "HammerableBox" && State.Aim != nullptr && !State.Aim.PlayerCanTarget(May))
		{
			Finish("the padlock is no longer open for May", true);
			return;
		}
		if (Now() < State.NextAction)
			return;
		if (May.ActorLocation.Distance(State.Prim.WorldLocation) > HammerReach)
		{
			State.Task = EItoBossTask::ApproachHammer;
			return;
		}
		State.SwingStart = Now();
		State.bSwingSent = false;
		State.bImpactLogged = false;
		State.bMissLogged = false;
		State.Task = EItoBossTask::WaitHammer;
		State.NextAction = Now() + HammerSwing;
		State.HammerHits += 1;
		const FVector Toward = Math::ConstrainVectorToPlane(State.Prim.WorldLocation - May.ActorLocation, FVector::UpVector);
		if (!Toward.IsNearlyZero())
			May.SetActorRotation(FRotator(0.f, Toward.Rotation().Yaw, 0.f));
		AHammerWeaponActor Hammer = GetHammerWeaponFromWielder(May);
		if (Hammer != nullptr)
		{
			UHammerWeaponSettings Settings = UHammerWeaponSettings::GetSettings(Hammer);
			FHazeAnimationDelegate OnBlendingIn;
			FHazeAnimationDelegate OnBlendingOut;
			May.PlaySlotAnimation(OnBlendingIn, OnBlendingOut, Settings.Default.AnimData);
		}
		ItoAssist::SetPhase(State.Boss, EItoAssistPhase::Holding, "May swings at " + State.Prim.GetName());
	}

	void DriveWaitHammer(AHazePlayerCharacter Human)
	{
		UItoToolboxBossState State = UItoToolboxBossState::Get();
		AHazePlayerCharacter May = CompanionOf(Human);
		if (State == nullptr || May == nullptr || State.Prim == nullptr)
		{
			Finish("the hammer target or the companion is gone", true);
			return;
		}
		if (!State.bSwingSent && Now() - State.SwingStart >= SwingDelay)
		{
			TArray<UPrimitiveComponent> Prims;
			Prims.Add(State.Prim);
			NotifyHammerableComponentsOfHit(May, Prims);
			State.bSwingSent = true;
			ItoLog::Info("ToolboxBoss", "May hammered " + State.Prim.GetName() + " through the boss's own HammerableComponent event (hit "
				+ State.HammerHits + ")");
		}
		if (State.LastHammerAt >= State.SwingStart && State.LastHammerPrim == State.Prim)
		{
			if (!State.bImpactLogged)
			{
				State.bImpactLogged = true;
				ItoLog::Info("ToolboxBoss", "hammer impact confirmed on " + State.Prim.GetName() + " by the boss's Hammered event");
			}
		}
		else if (Now() - State.SwingStart > ConfirmTime && !State.bMissLogged)
		{
			State.bMissLogged = true;
			ItoLog::Warning("ToolboxBoss", "no Hammered event for " + State.Prim.GetName() + " after the swing; the boss rejected or missed it");
		}
		if (Now() < State.NextAction)
			return;
		const bool bSpade = State.Prim.GetName() == "HammerableBox";
		if (bSpade)
		{
			if (State.LastHammerAt >= State.SwingStart)
			{
				ItoContext::NoteCompleted("Toolbox boss spade hammered");
				State.RetryAt = Now() + 3.f;
				Finish("May hammered the spade through the boss's own HammerableComponent event", false);
				return;
			}
			if (State.HammerHits >= MaxSpadeHits)
			{
				Finish("the boss did not confirm a spade hit after " + State.HammerHits + " swing(s)", true);
				return;
			}
			State.Task = EItoBossTask::Hammer;
			return;
		}
		if (!State.Prim.IsCollisionEnabled())
		{
			ItoContext::NoteCompleted("Toolbox boss padlock " + State.Prim.GetName() + " broke");
			Finish("the padlock broke after " + State.HammerHits + " hit(s)", false);
			return;
		}
		if (State.HammerHits >= MaxPadlockHits)
		{
			Finish("the padlock did not break after " + State.HammerHits + " hit(s)", true);
			return;
		}
		State.Task = EItoBossTask::Hammer;
	}

	void DriveApproachSpade(AHazePlayerCharacter Human)
	{
		UItoToolboxBossState State = UItoToolboxBossState::Get();
		AHazePlayerCharacter Cody = CompanionOf(Human);
		if (State == nullptr || Cody == nullptr || State.Prim == nullptr)
		{
			Finish("the spade trigger or the companion is gone", true);
			return;
		}
		if (CompanionOnSpade(Cody, State.Boss))
		{
			State.Task = EItoBossTask::HoldSpade;
			ItoCompanionMove::Release("ToolboxBoss", "Cody stands on the spade trigger");
			ItoAssist::SetPhase(State.Boss, EItoAssistPhase::Holding, "Cody holds the spade down for May");
			return;
		}
		if (Now() - State.TaskStart > ApproachTime)
		{
			Finish("companion Cody did not reach the spade trigger in " + int(ApproachTime) + " s", true);
			return;
		}
		ItoCompanionMove::MoveToward("ToolboxBoss", "walk to the spade trigger", State.Prim.WorldLocation, true, 250.f);
	}

	void DriveHoldSpade(AHazePlayerCharacter Human)
	{
		UItoToolboxBossState State = UItoToolboxBossState::Get();
		AHazePlayerCharacter Cody = CompanionOf(Human);
		if (SprayCanTarget(State, Cody) != nullptr)
		{
			Finish("May's spade hit launched Cody at the spray can", false);
			return;
		}
		if (State == nullptr || Cody == nullptr || !CompanionOnSpade(Cody, State.Boss))
		{
			Finish("Cody left the spade trigger", true);
			return;
		}
		if (Now() - State.TaskStart > 20.f)
			Finish("Cody held the spade trigger for 20 s", false);
	}

	void LastRefusal(FString Reason)
	{
		UItoToolboxBossState State = UItoToolboxBossState::Get();
		if (State != nullptr)
			State.LastOutcome = Reason;
	}

	bool Assist(AHazePlayerCharacter Human, FString& OutReason)
	{
		UItoToolboxBossState State = UItoToolboxBossState::Get();
		if (State == nullptr || Human == nullptr)
		{
			OutReason = "no solo human";
			return false;
		}
		FItoWeaponMechanism Row;
		if (!ItoHammerNail::NearestRole(Human, "Boss", BossReach, Row) || !ItoSolo::ShouldAdaptOnRequest(Row.Actor, "HammerNail"))
		{
			OutReason = "no Toolbox boss in adaptation scope";
			return false;
		}
		Bind(State, Row.Actor);
		State.RetryAt = -100.f;
		if (State.Task != EItoBossTask::None)
		{
			ItoAssist::AcceptAssist("Weapon", State.Boss, "continuing " + Describe());
			return true;
		}
		State.bPadlockPhase = !IsSpadePhase(State.Boss);
		State.bArmPinned = IsArmPinned(State.Boss);
		if (Human.IsCody())
		{
			if (State.bArmPinned && StartPadlock(Human, EItoAssistMode::Manual))
				return true;
			if (!State.bPadlockPhase)
			{
				if (HumanOnSpade(Human, State.Boss))
				{
					if (StartSpadeHammer(Human, EItoAssistMode::Manual))
						return true;
					OutReason = "the spade could not be hammered";
					return false;
				}
				OutReason = "stand on the spade trigger so May can hammer it";
				return false;
			}
			OutReason = "the arm is not pinned yet; nail Box with Cody's AutoAimTargetComponent1 first";
			return false;
		}
		if (SprayCanTarget(State, CompanionOf(Human)) != nullptr)
		{
			if (StartSprayCan(Human, EItoAssistMode::Manual))
				return true;
			OutReason = State.LastOutcome;
			return false;
		}
		if (State.bPadlockPhase)
		{
			if (State.bArmPinned)
			{
				OutReason = "the arm is already pinned; May can hammer the open padlock";
				return false;
			}
			if (StartNail(Human, EItoAssistMode::Manual))
				return true;
			OutReason = State.LastOutcome;
			return false;
		}
		if (Human.ActorLocation.Distance(State.Boss.ActorLocation) > SpadeReach)
		{
			OutReason = "get closer to the spade so Cody can hold it";
			return false;
		}
		StartSpadeApproach(Human, EItoAssistMode::Manual);
		if (State.Task != EItoBossTask::None)
			return true;
		OutReason = "Cody could not take the spade trigger";
		return false;
	}

	void Finish(FString Outcome, bool bFailure)
	{
		UItoToolboxBossState State = UItoToolboxBossState::Get();
		if (State == nullptr)
			return;
		AHazePlayerCharacter Cody = Game::GetCody();
		if (Cody != nullptr && ItoSolo::IsCompanion(Cody))
			Cody.SetCapabilityActionState(n"AlwaysAim", EHazeActionState::Inactive);
		AActor Finished = State.Boss;
		if (!bFailure && !Outcome.StartsWith("Cody held the spade trigger"))
			ItoCoopTask::Confirm(Finished, Outcome);
		ItoCompanionMove::Release("ToolboxBoss", Outcome);
		if (Finished != nullptr && ItoAssist::Owns(Finished) && ItoAssist::IsAssistTask())
			ItoContext::SetAssistResult(bFailure ? "no assistance" : "Weapon: " + Outcome, bFailure ? Outcome : "");
		if (!Outcome.IsEmpty())
		{
			State.LastOutcome = Outcome;
			if (bFailure)
				ItoLog::Warning("ToolboxBoss", "stopped: " + Outcome);
		}
		State.Task = EItoBossTask::None;
		State.Aim = nullptr;
		State.Prim = nullptr;
		State.Nail = nullptr;
		State.bSwingSent = false;
		if (Finished != nullptr)
			ItoAssist::Release(Finished, Outcome);
	}

}
