import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoContext;
import Vino.PlayerHealth.PlayerHealthStatics;

enum EItoSpinnerLift
{
	Original,
	Hold,
	Climb,
	Descend
}

class UItoSpinnerFlightState : UObjectTickable
{
	AHazePlayerCharacter Flyer;
	EItoSpinnerLift Lift = EItoSpinnerLift::Original;
	AHazePlayerCharacter InputPlayer;
	bool bInputUp = false;
	bool bInputDown = false;
};

namespace UItoSpinnerFlightState
{
	UItoSpinnerFlightState Get()
	{
		return Cast<UItoSpinnerFlightState>(Game::GetSingleton(UItoSpinnerFlightState::StaticClass()));
	}
};

// Infinite Spinner Flight: only the vertical target of the human's own fidget spinner flight changes; horizontal control,
// collisions, landing and leaving the spinner stay the capability's.
namespace ItoSpinnerFlight
{
	const float ClimbSpeed = 1200.f;
	const float DescendSpeed = 1500.f;

	bool Applies(bool bSolo, bool bHuman, bool bOn, bool bCutscene, bool bDead)
	{
		return bSolo && bHuman && bOn && !bCutscene && !bDead;
	}

	EItoSpinnerLift LiftFor(bool bApplies, bool bUp, bool bDown)
	{
		if (!bApplies)
			return EItoSpinnerLift::Original;
		if (bUp && !bDown)
			return EItoSpinnerLift::Climb;
		if (bDown && !bUp)
			return EItoSpinnerLift::Descend;
		return EItoSpinnerLift::Hold;
	}

	// A fixed target, never added to the current speed: the capability's own interpolation reaches it without building up.
	float VerticalSpeed(EItoSpinnerLift Lift)
	{
		if (Lift == EItoSpinnerLift::Climb)
			return ClimbSpeed;
		if (Lift == EItoSpinnerLift::Descend)
			return -DescendSpeed;
		return 0.f;
	}

	FString LiftName(EItoSpinnerLift Lift)
	{
		if (Lift == EItoSpinnerLift::Climb)
			return "climbing at " + int(ClimbSpeed) + " uu/s";
		if (Lift == EItoSpinnerLift::Descend)
			return "descending at " + int(DescendSpeed) + " uu/s";
		if (Lift == EItoSpinnerLift::Hold)
			return "holding its altitude";
		return "original lift and fall";
	}

	bool SustainsFlight(AHazePlayerCharacter Player)
	{
		if (Player == nullptr)
			return false;
		return Applies(ItoSolo::IsSessionActive(), ItoSolo::IsHuman(Player), ItoConfig::IsOn(ItoConfig::InfiniteSpinnerFlight), Player.bIsControlledByCutscene, IsPlayerDead(Player));
	}

	void NoteLift(UItoSpinnerFlightState State, AHazePlayerCharacter Player, EItoSpinnerLift Lift)
	{
		if (State.Flyer == Player && State.Lift == Lift)
			return;
		const bool bWasCheat = State.Flyer == Player && State.Lift != EItoSpinnerLift::Original;
		State.Flyer = Player;
		State.Lift = Lift;
		if (Lift == EItoSpinnerLift::Original && !bWasCheat)
			return;
		ItoLog::Info("Spinner", ItoLog::PlayerName(Player) + " " + LiftName(Lift) + " at " + ItoLog::Location(Player.ActorLocation)
			+ (Lift == EItoSpinnerLift::Original ? "; Infinite Spinner Flight no longer applies, the original physics are back" : ""));
		ItoContext::SetSpinner(Lift == EItoSpinnerLift::Original ? "" : "Infinite Spinner Flight: " + LiftName(Lift));
	}

	// The human's jump and crouch actions as the cheats capability reads them: that capability is not blocked by the flight's
	// MovementAction block, so the lift does not depend on the spinner capability seeing the same actions.
	void NoteInput(AHazePlayerCharacter Player, bool bUp, bool bDown)
	{
		UItoSpinnerFlightState State = UItoSpinnerFlightState::Get();
		if (State == nullptr)
			return;
		State.InputPlayer = Player;
		State.bInputUp = bUp;
		State.bInputDown = bDown;
	}

	// Called by the spinner capability after the launch, where the original fall would set the vertical target.
	bool SteerLift(AHazePlayerCharacter Player, bool bUp, bool bDown, FVector& OutTarget)
	{
		UItoSpinnerFlightState State = UItoSpinnerFlightState::Get();
		const bool bContext = State != nullptr && State.InputPlayer == Player;
		const bool bWantUp = bUp || (bContext && State.bInputUp);
		const bool bWantDown = bDown || (bContext && State.bInputDown);
		const EItoSpinnerLift Lift = LiftFor(SustainsFlight(Player), bWantUp, bWantDown);
		if (State != nullptr)
			NoteLift(State, Player, Lift);
		if (Lift == EItoSpinnerLift::Original)
			return false;
		OutTarget = FVector(0.f, 0.f, VerticalSpeed(Lift));
		return true;
	}

	void EnterFlight(AHazePlayerCharacter Player)
	{
		if (!ItoSolo::IsHuman(Player))
			return;
		ItoLog::Info("Spinner", ItoLog::PlayerName(Player) + " took the fidget spinner at " + ItoLog::Location(Player.ActorLocation) + "; Infinite Spinner Flight "
			+ (SustainsFlight(Player) ? "ON: jump climbs, crouch descends, no input holds the altitude" : "does not apply: original flight"));
	}

	void LeaveFlight(AHazePlayerCharacter Player, bool bGrounded)
	{
		UItoSpinnerFlightState State = UItoSpinnerFlightState::Get();
		const bool bCheat = State != nullptr && State.Flyer == Player && State.Lift != EItoSpinnerLift::Original;
		if (State != nullptr && State.Flyer == Player)
		{
			State.Flyer = nullptr;
			State.Lift = EItoSpinnerLift::Original;
		}
		if (!ItoSolo::IsHuman(Player) && !bCheat)
			return;
		ItoContext::SetSpinner("");
		FString How = bGrounded ? "landed" : "left the spinner in the air";
		if (IsPlayerDead(Player))
			How = "died";
		ItoLog::Info("Spinner", ItoLog::PlayerName(Player) + " " + How + " at " + ItoLog::Location(Player.ActorLocation)
			+ (bCheat ? "; the sustained lift ended, the original physics are back" : ""));
	}
}
