import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoContext;
import ItTakesOne.ItoVehicles;
import ItTakesOne.ItoVehicleAssist;
import ItTakesOne.ItoMeleeHealth;
import Cake.FlyingMachine.Melee.Component.FlyingMachineMeleePlayerComponent;
import Cake.FlyingMachine.Melee.LocomotionFeatures.LocomotionFeaturePlaneFightAttack;
import Cake.FlyingMachine.Melee.LocomotionFeatures.LocomotionFeaturePlaneFightDodge;

class UItoMeleeState : UObjectTickable
{
	FVector Stick;
	bool bDriving = false;
};

namespace UItoMeleeState
{
	UItoMeleeState Get()
	{
		return Cast<UItoMeleeState>(Game::GetSingleton(UItoMeleeState::StaticClass()));
	}
};

namespace ItoMelee
{
	// UFlyingMachineMeleeComponent::ClosestMoveDistance is 220; attacks reach a little beyond it.
	const float AttackReach = 340.f;
	const float DodgeReach = 480.f;
	const float AttackInterval = 0.18f;
	const float DodgeCooldown = 1.2f;
	const int ComboLength = 3;

	bool CanFight(AHazePlayerCharacter Player)
	{
		if (!ItoSolo::IsCompanion(Player) || !ItoConfig::IsOn(ItoConfig::AutoCompanion) || Game::IsInLoadingScreen() || Player.bIsControlledByCutscene)
			return false;
		AActor Vehicle;
		return ItoVehicles::Seat(Player, Vehicle) == ItoVehicles::Fighter;
	}

	FString StateName(EHazeMeleeStateType State)
	{
		if (State == EHazeMeleeStateType::Attack)
			return "attacking";
		if (State == EHazeMeleeStateType::Dodge)
			return "dodging";
		if (State == EHazeMeleeStateType::HitReaction)
			return "hit";
		return "idle";
	}
}

// The fight reads its stick from MovementRaw early in the input group; the decision of the fight capability is
// written here before it, one frame later.
class UItoMeleeStickCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::Input;
	default TickGroupOrder = 1;

	AHazePlayerCharacter Player;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkActivation ShouldActivate() const
	{
		UItoMeleeState State = UItoMeleeState::Get();
		if (State == nullptr || !State.bDriving || !ItoMelee::CanFight(Player))
			return EHazeNetworkActivation::DontActivate;
		return EHazeNetworkActivation::ActivateLocal;
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkDeactivation ShouldDeactivate() const
	{
		UItoMeleeState State = UItoMeleeState::Get();
		if (State == nullptr || !State.bDriving || !ItoMelee::CanFight(Player))
			return EHazeNetworkDeactivation::DeactivateLocal;
		return EHazeNetworkDeactivation::DontDeactivate;
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		Player.SetCapabilityAttributeVector(AttributeVectorNames::MovementRaw, FVector::ZeroVector);
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UItoMeleeState State = UItoMeleeState::Get();
		Player.SetCapabilityAttributeVector(AttributeVectorNames::MovementRaw, State != nullptr ? State.Stick : FVector::ZeroVector);
	}
}

// On the companion when it fights in the plane fight: approaches the opponent, attacks in combos, dodges its attacks and
// keeps attacking through the finish state. Attacks and dodges go through the pending activation data the fight's own
// input capability fills from the punch and kick buttons, so the original attack, dodge, combo, damage and finish
// capabilities do the fighting. Damage on the opponent is never set directly.
class UItoMeleeCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::Input;
	default TickGroupOrder = 102;

	AHazePlayerCharacter Player;
	UFlyingMachineMeleePlayerComponent Melee;
	float AttackTimer = 0.f;
	float DodgeTimer = 0.f;
	int ComboStep = 0;
	FString LastPhase = "";

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkActivation ShouldActivate() const
	{
		if (!ItoMelee::CanFight(Player))
			return EHazeNetworkActivation::DontActivate;
		return EHazeNetworkActivation::ActivateLocal;
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkDeactivation ShouldDeactivate() const
	{
		if (!ItoMelee::CanFight(Player))
			return EHazeNetworkDeactivation::DeactivateLocal;
		return EHazeNetworkDeactivation::DontDeactivate;
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		Melee = UFlyingMachineMeleePlayerComponent::Get(Player);
		ComboStep = 0;
		LastPhase = "";
		ItoMeleeHealth::Reset();
		SetStick(FVector::ZeroVector, true);
		ItoLog::Info("Melee", ItoLog::PlayerName(Player) + " fights automatically in the plane fight (approach, combos, dodges, finish)");
		ItoVehicleAssist::Set(ItoVehicleAssist::Fight, "started, " + ItoLog::PlayerName(Player) + " fights automatically");
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		SetStick(FVector::ZeroVector, false);
		ItoVehicleAssist::Set(ItoVehicleAssist::Fight, "ended for " + ItoLog::PlayerName(Player));
		ItoLog::Info("Melee", "automatic fighting stopped for " + ItoLog::PlayerName(Player));
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		AttackTimer -= DeltaTime;
		DodgeTimer -= DeltaTime;
		FHazeMeleeTarget Opponent;
		if (Melee == nullptr || !Melee.GetCurrentTarget(Opponent))
		{
			SetStick(FVector::ZeroVector, true);
			Phase("no opponent");
			return;
		}
		const float Distance = FMath::Abs(Opponent.Distance.X);
		const FVector Toward(Opponent.bIsToTheRightOfMe ? 1.f : -1.f, 0.f, 0.f);
		const bool bFinish = Opponent.MovementType == EHazeMeleeMovementType::FinishHim || Melee.bWaitingForFinish;
		ItoVehicleAssist::Set(ItoVehicleAssist::Fight, "opponent " + ItoMelee::StateName(Opponent.StateType) + ", health " + int(Opponent.GetTargetHealth(true) * 100.f)
			+ "%, distance " + int(Distance) + (bFinish ? ", finish" : ""));
		if (Melee.ActionInputIsBlocked())
		{
			SetStick(FVector::ZeroVector, true);
			Phase("input blocked by the fight (grabbed, thrown or hit)");
			return;
		}
		if (!bFinish && Opponent.StateType == EHazeMeleeStateType::Attack && Opponent.bIsFacingMe && Distance < ItoMelee::DodgeReach && DodgeTimer <= 0.f
			&& Melee.IsGrounded())
		{
			Dodge(Toward);
			return;
		}
		if (Distance > ItoMelee::AttackReach)
		{
			SetStick(Toward, true);
			Phase("approaching");
			return;
		}
		SetStick(FVector::ZeroVector, true);
		if (AttackTimer <= 0.f && !Melee.AttackIsBlocked())
			Attack(bFinish);
	}

	void Attack(bool bFinish)
	{
		ULocomotionFeatureMeleeBase Feature = Melee.GetFeatureOfClass(ULocomotionFeaturePlaneFightAttack::StaticClass());
		if (Feature == nullptr)
		{
			ItoVehicleAssist::Fail("fight: no attack feature on " + ItoLog::PlayerName(Player));
			return;
		}
		const EHazeMeleeActionInputType Action = ComboStep < ItoMelee::ComboLength ? EHazeMeleeActionInputType::Punch : EHazeMeleeActionInputType::Kick;
		ComboStep = (ComboStep + 1) % (ItoMelee::ComboLength + 1);
		Melee.PendingActivationData.ActionType = Action;
		Melee.PendingActivationData.Feature = Feature;
		AttackTimer = ItoMelee::AttackInterval;
		ItoVehicleAssist::Count("attack");
		ItoVehicleAssist::Set(ItoVehicleAssist::Attack, (Action == EHazeMeleeActionInputType::Punch ? "punch" : "kick") + FString(bFinish ? " (finish)" : "")
			+ ", combo step " + ComboStep);
		Phase(bFinish ? "finishing" : "attacking");
	}

	void Dodge(FVector Toward)
	{
		ULocomotionFeatureMeleeBase Feature = Melee.GetFeatureOfClass(UHazeLocomotionFeaturePlaneFightDodge::StaticClass());
		DodgeTimer = ItoMelee::DodgeCooldown;
		if (Feature == nullptr)
		{
			ItoVehicleAssist::Fail("fight: no dodge feature on " + ItoLog::PlayerName(Player));
			return;
		}
		SetStick(Toward * -1.f, true);
		Melee.PendingActivationData.ActionType = EHazeMeleeActionInputType::Reaction;
		Melee.PendingActivationData.Feature = Feature;
		ItoVehicleAssist::Count("dodge");
		ItoVehicleAssist::Set(ItoVehicleAssist::Attack, "dodge");
		Phase("dodging an attack");
	}

	void SetStick(FVector Stick, bool bDriving)
	{
		UItoMeleeState State = UItoMeleeState::Get();
		if (State == nullptr)
			return;
		State.Stick = Stick;
		State.bDriving = bDriving;
	}

	void Phase(FString PhaseName)
	{
		if (PhaseName == LastPhase)
			return;
		LastPhase = PhaseName;
		ItoLog::Limited("melee:phase:" + PhaseName, 3.f, "Melee", ItoLog::PlayerName(Player) + ": " + PhaseName);
		ItoContext::SetCombat("plane fight: " + PhaseName, "");
	}
}
