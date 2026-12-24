import ItTakesOne.ItoBuildConfig;
import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoHoseAssist;
import Cake.LevelSpecific.Shed.Vacuum.VacuumHoseActor;
import Vino.Interactions.DoubleInteractionActor;
import Vino.Buttons.GroundPoundButton;
import ItTakesOne.ItoContext;
import ItTakesOne.ItoAuthority;
import ItTakesOne.ItoGroundPoundPairs;
import Vino.Movement.Components.MovementComponent;
import Vino.PlayerHealth.PlayerHealthStatics;

// Explicit requests only: the bypass (Find Other Player + Crouch held) and the Assist Puzzle answer for double interactions
// and paired ground pound buttons. Each strategy re-runs an original path for the companion; completion events,
// progression and checkpoints are never triggered directly, so a request without a safe strategy is refused.
class UItoCoopBypassCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::GamePlay;

	const float RegroupDistance = 1500.f;
	const float PoundWindow = 3.f;
	const float AssistRetryDelay = 0.15f;

	AHazePlayerCharacter Player;
	float Held = 0.f;
	bool bHandled = false;
	int HandledAssist = 0;
	float AssistRetryAt = 0.f;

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
		AnswerAssist();
		if (CVar_ItoCoopBypassHold.GetInt() <= 0 || !IsActioning(ActionNames::FindOtherPlayer) || !IsActioning(ActionNames::MovementCrouch))
		{
			Held = 0.f;
			bHandled = false;
			return;
		}
		Held += DeltaTime;
		if (bHandled || Held < CVar_ItoCoopBypassHold.GetInt())
			return;
		bHandled = true;
		HandleRequest();
	}

	void HandleRequest()
	{
		ItoLog::Info("Bypass", "cooperative puzzle bypass requested by " + ItoLog::PlayerName(Player) + " at " + ItoLog::Location(Player.ActorLocation)
			+ "; companion task: " + ItoAssist::Describe());
		if (ItoAssist::IsHandOff())
		{
			ItoAssist::RequestRelease();
			ItoLog::Info("Bypass", "hand-off release requested for " + ItoAssist::Describe());
			return;
		}
		TArray<FString> Refusals;
		if (HandOff(Refusals) || RemoteControl(Refusals) || JoinDoubleInteraction(Refusals) || Regroup(Refusals))
			return;
		FString Reasons = "";
		for (FString Refusal : Refusals)
		{
			if (!Reasons.IsEmpty())
				Reasons += "; ";
			Reasons += Refusal;
		}
		ItoLog::Warning("Bypass", "refused, no safe strategy here: " + Reasons + "; recent cooperative mechanisms: " + RecentMechanisms());
	}

	// The human's own interaction is the strongest evidence of the current puzzle, so this answer runs as soon as the request
	// arrives; hose adapters without a held end or raised piston wait for it.
	void AnswerAssist()
	{
		const int Request = ItoAssist::PendingAssist();
		if (Request == 0 || Request == HandledAssist || Time::GetRealTimeSeconds() < AssistRetryAt)
			return;
		HandledAssist = Request;
		ADoubleInteractionActor Double = Cast<ADoubleInteractionActor>(GetAttributeObject(n"DoubleInteraction"));
		AGroundPoundButton Button = Double == nullptr ? PoundedButton() : nullptr;
		if (Double == nullptr && Button == nullptr)
		{
			ItoAssist::RefuseAssist("Interaction", "the human is in no double interaction and pounded no paired button in the last " + int(PoundWindow) + " s");
			return;
		}
		AActor Mechanism = Double != nullptr ? Cast<AActor>(Double) : Cast<AActor>(Button);
		if (ItoAssist::IsUserTask() && ItoAssist::CurrentMechanism() != Mechanism)
		{
			ItoAssist::RefuseAssist("Interaction", "the companion keeps " + ItoAssist::Describe() + "; a hold is only ended by the companion command");
			return;
		}
		if (ItoAssist::IsBusy() && ItoAssist::CurrentMechanism() != Mechanism)
		{
			ItoLog::Info("Assist", "Assist Puzzle: " + ItoAssist::Describe() + " is not the current puzzle (" + ItoLog::Describe(Mechanism) + "); it is cleared");
			ItoAssist::ForceClear("Assist Puzzle: the current puzzle is " + ItoLog::Describe(Mechanism));
			HandledAssist = 0;
			AssistRetryAt = Time::GetRealTimeSeconds() + AssistRetryDelay;
			return;
		}
		const FString Refusal = Double != nullptr ? Double.ItoJoinOnRequest(Player) : Button.ItoPressPartnerOnRequest(Player);
		if (!Refusal.IsEmpty())
		{
			ItoAssist::RefuseAssist("Interaction", ItoLog::Describe(Mechanism) + ": " + Refusal);
			return;
		}
		const FString Action = Double != nullptr ? "taking the other side of " + Double.Name.ToString() : "pounding the partner of " + Button.Name.ToString();
		ItoAssist::AcceptAssist("Interaction", Mechanism, Action);
	}

	// Only a button of a registered pair: a button that works alone (such as a piston's) is never the companion's part.
	AGroundPoundButton PoundedButton() const
	{
		UItoContextState Context = UItoContextState::Get();
		if (Context == nullptr || Context.InteractionKind != "ground pound" || Time::GetRealTimeSeconds() - Context.InteractionTime > PoundWindow)
			return nullptr;
		AGroundPoundButton Button = Cast<AGroundPoundButton>(Context.Interaction);
		if (Button == nullptr || ItoGroundPoundPairs::PartnerPath(System::GetPathName(Button), Button.Name.ToString()).IsEmpty())
			return nullptr;
		return Button;
	}

	// A mechanism the companion already operates needs no new strategy: the human steers it remotely.
	bool RemoteControl(TArray<FString>& Refusals)
	{
		if (!ItoAssist::HasRemoteTarget())
			return false;
		if (CVar_ItoRemoteControl.GetInt() == 0)
		{
			Refusals.Add("remote control: disabled (ItTakesOne.RemoteControl 0)");
			return false;
		}
		ItoLog::Info("Bypass", "strategy remote control: the companion operates " + ItoAssist::RemoteTargetName() + " (" + ItoAssist::Describe()
			+ "); the D-pad steers it from anywhere, a companion command tap returns it to automatic, a hold releases it");
		return true;
	}

	// The companion keeps a held mechanism where the human leaves it, so the human can use what it holds open or aimed.
	bool HandOff(TArray<FString>& Refusals)
	{
		AVacuumHoseActor Hose;
		EVacuumMountLocation End = EVacuumMountLocation::Front;
		if (!ItoHoseAim::HeldEnd(Player, Hose, End))
		{
			AActor Attached = Player.GetAttachParentActor();
			if (Attached == nullptr)
				Refusals.Add("hand-off: the human holds nothing");
			else
				Refusals.Add("hand-off: " + ItoLog::Describe(Attached) + " is not a held mechanism the companion can take over (supported: vacuum hose ends)");
			return false;
		}
		AHazePlayerCharacter Companion = Player.OtherPlayer;
		FString Refusal = "";
		if (Companion == nullptr || IsPlayerDead(Companion))
			Refusal = "the companion is not alive";
		else if (ItoAssist::IsBusy())
			Refusal = "the companion is busy with " + ItoAssist::Describe();
		else if (Companion.bIsControlledByCutscene || Player.bIsControlledByCutscene)
			Refusal = "a cutscene controls the players";
		else if (Hose.IsHoseStatic() || Hose.bBossHose)
			Refusal = ItoLog::Describe(Hose) + " cannot be steered";
		if (!Refusal.IsEmpty())
		{
			Refusals.Add("hand-off: " + Refusal);
			return false;
		}
		ItoAssist::RequestHandOff(Hose);
		ItoLog::Info("Bypass", "strategy hand-off: the companion takes the " + (End == EVacuumMountLocation::Front ? "front" : "back") + " end of " + ItoLog::Describe(Hose)
			+ " and keeps it where the human leaves it; repeat the chord to release it");
		return true;
	}

	bool JoinDoubleInteraction(TArray<FString>& Refusals)
	{
		ADoubleInteractionActor Double = Cast<ADoubleInteractionActor>(GetAttributeObject(n"DoubleInteraction"));
		if (Double == nullptr)
		{
			Refusals.Add("double interaction: the human is not in one");
			return false;
		}
		if (ItoAssist::IsBusy())
		{
			Refusals.Add("double interaction: the companion is busy with " + ItoAssist::Describe());
			return false;
		}
		const FString Refusal = Double.ItoJoinOnRequest(Player);
		if (!Refusal.IsEmpty())
		{
			Refusals.Add("double interaction: " + Refusal);
			return false;
		}
		ItoLog::Info("Bypass", "strategy double interaction: the companion joined " + ItoLog::Describe(Double) + " through the original interaction path");
		return true;
	}

	// Brings the companion beside the grounded human, so mechanisms that count players in a volume see both.
	bool Regroup(TArray<FString>& Refusals)
	{
		AHazePlayerCharacter Companion = Player.OtherPlayer;
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		FString Refusal = "";
		if (Companion == nullptr || IsPlayerDead(Companion))
			Refusal = "the companion is not alive";
		else if (ItoAssist::IsBusy())
			Refusal = "the companion is busy with " + ItoAssist::Describe();
		else if (Companion.GetAttachParentActor() != nullptr || Companion.bIsControlledByCutscene || Player.bIsControlledByCutscene)
			Refusal = "the companion is attached or in a cutscene";
		else if (Movement == nullptr || !Movement.IsGrounded() || IsPlayerDead(Player))
			Refusal = "the human is not standing on the ground";
		else if (Companion.ActorLocation.Distance(Player.ActorLocation) < RegroupDistance)
			Refusal = "the companion is already beside the human";
		if (!Refusal.IsEmpty())
		{
			Refusals.Add("regroup: " + Refusal);
			return false;
		}

		const FVector Spot = Player.ActorLocation - Player.ActorForwardVector * 200.f;
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Companion);
		FHitResult Hit;
		System::LineTraceSingle(Spot + FVector(0.f, 0.f, 150.f), Spot - FVector(0.f, 0.f, 400.f), ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Hit, true);
		if (!Hit.bBlockingHit)
		{
			Refusals.Add("regroup: no floor behind the human");
			return false;
		}
		FString AuthorityRefusal;
		if (!ItoAuthority::AllowsCompanionAt("Coop bypass", Spot, AuthorityRefusal))
		{
			Refusals.Add("regroup: " + AuthorityRefusal);
			return false;
		}
		const FVector From = Companion.ActorLocation;
		Companion.TeleportActor(Spot, FRotator(0.f, Player.ActorRotation.Yaw, 0.f));
		UHazeMovementComponent CompanionMovement = UHazeMovementComponent::Get(Companion);
		if (CompanionMovement != nullptr)
			CompanionMovement.StopMovement();
		Companion.CleanupCurrentMovementTrail();
		ItoLog::MarkTeleport(Companion);
		ItoLog::Info("Bypass", "strategy regroup: companion moved from " + ItoLog::Location(From) + " to " + ItoLog::Location(Spot) + " beside the human (floor "
			+ ItoLog::Describe(Hit.Actor) + ")");
		return true;
	}

	FString RecentMechanisms() const
	{
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr || State.ReportedMechanisms.Num() == 0)
			return "none";
		FString Names = "";
		const int Count = State.ReportedMechanisms.Num();
		int First = Count - 3;
		if (First < 0)
			First = 0;
		for (int Index = First; Index < Count; ++Index)
		{
			if (!Names.IsEmpty())
				Names += ", ";
			Names += State.ReportedMechanisms[Index];
		}
		return Names;
	}
}
