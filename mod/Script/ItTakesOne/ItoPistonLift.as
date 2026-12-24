import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoMechanisms;
import ItTakesOne.ItoPistonHold;
import Vino.Movement.Components.MovementComponent;
import Vino.Buttons.GroundPoundButton;
import Cake.LevelSpecific.Shed.Vacuum.PistonLauncher;
import Cake.LevelSpecific.Shed.Vacuum.VacuumHoseActor;

namespace ItoPistonLift
{
	// APistonLauncher.UpdateLaunch raises the piston this far.
	const float LiftHeight = 800.f;

	APistonLauncher PistonUnder(AHazePlayerCharacter Character)
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Character);
		if (Movement == nullptr || !Movement.IsGrounded())
			return nullptr;
		return Cast<APistonLauncher>(Movement.DownHit.Actor);
	}
}

// A piston that lifts whoever stands on it when another player pounds its button. The press goes through the button's own
// pound path without moving the companion, which stays free to hold the hose the lift leads into.
class UItoPistonLiftCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::GamePlay;

	const float SettleTime = 0.6f;
	const float HoseWait = 4.f;
	const float HoseAimTime = 1.5f;
	const float LaunchWatch = 4.f;
	const float RepeatDelay = 5.f;

	AHazePlayerCharacter Player;
	APistonLauncher Piston;
	float StandingSince = -1.f;
	float PressedAt = -100.f;
	bool bAwaitingResult = false;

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
		Piston = nullptr;
		bAwaitingResult = false;
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		const float Now = ItoAssist::Now();
		APistonLauncher Under = ItoPistonLift::PistonUnder(Player);
		if (bAwaitingResult && Now - PressedAt > LaunchWatch)
		{
			bAwaitingResult = false;
			ItoLog::Info("Assist", "PistonLift result: the human is " + (Under == nullptr ? "off the piston at " : "still on the piston at ")
				+ ItoLog::Location(Player.ActorLocation));
		}
		if (Under == nullptr || Player.bIsControlledByCutscene)
		{
			Piston = nullptr;
			return;
		}
		if (Under != Piston)
		{
			Piston = Under;
			StandingSince = Now;
		}
		// A press would restart a held piston's timeline from the bottom.
		if (ItoPistonHold::IsHeld(Under))
			return;
		if (Now - StandingSince >= SettleTime && Now - PressedAt >= RepeatDelay && !Under.LaunchTimeLike.IsPlaying())
			TryPress(Now);
	}

	void TryPress(float Now)
	{
		if (!ItoConfig::IsOn(ItoConfig::AutoCompanion) || !ItoSolo::ShouldAdapt(Piston, "PistonLift"))
			return;
		const FString ButtonName = ItoMechanisms::ButtonCalling(ItoMechanisms::PackageOf(Piston), Piston.Name.ToString(), "ActivatePiston");
		AGroundPoundButton Button = Cast<AGroundPoundButton>(ItoMechanisms::LevelActor(Piston, ButtonName));
		if (Button == nullptr)
		{
			ItoAssist::ReportMechanism(Piston, "PistonLift", "PistonLift", ButtonName.IsEmpty() ? "no ground pound button calls its ActivatePiston in the catalog; manual only"
				: "catalog button " + ButtonName + " is not loaded");
			return;
		}
		ItoAssist::ReportMechanism(Piston, "PistonLift", "PistonLift", "lifted by " + ButtonName + " (OnButtonGroundPoundStarted -> ActivatePiston); pressed for the companion while the human rides");
		AHazePlayerCharacter Companion = ItoSolo::GetCompanion();
		if (Companion == nullptr || ItoPistonLift::PistonUnder(Companion) == Piston)
			return;
		if (!IsHoseReady() && Now - StandingSince < HoseWait)
			return;
		if (!Button.ItoCanBePressedForCompanion())
		{
			ItoLog::Limited("pistonlift:button:" + ButtonName, 10.f, "Assist", "PistonLift waits: " + ButtonName + " cannot be pressed now (" + Button.ItoState() + ")");
			return;
		}
		const FString Before = Button.ItoState();
		const bool bPressed = Button.ItoPressForCompanion(Companion);
		PressedAt = Now;
		bAwaitingResult = bPressed;
		ItoLog::Info("Assist", "PistonLift: " + ButtonName + (bPressed ? " pressed for " : " refused the press of ") + ItoLog::PlayerName(Companion) + " after "
			+ int(Now - StandingSince) + " s on " + Piston.Name.ToString() + "; hose ready " + ItoLog::YesNo(IsHoseReady()) + "; before " + Before);
	}

	// The lift leads into a hose: give the companion time to take and aim its free end first.
	bool IsHoseReady() const
	{
		UObject Held = ItoAssist::CurrentMechanism();
		return Cast<AVacuumHoseActor>(Held) != nullptr && ItoAssist::PhaseOf(Held) == EItoAssistPhase::Holding && ItoAssist::PhaseTime(Held) >= HoseAimTime;
	}
}
