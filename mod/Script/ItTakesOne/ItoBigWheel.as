import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoMechanisms;
import ItTakesOne.ItoPerch;
import ItTakesOne.ItoSnowGlobe;
import Cake.LevelSpecific.SnowGlobe.Magnetic.Launching.MagnetBasePad;
import Cake.LevelSpecific.SnowGlobe.Magnetic.Magnets.MagnetGenericComponent;
import Vino.LevelSpecific.Snowglobe.SnowGlobeMagnetRotatingComponent;

enum EItoWheelPlace
{
	Below,
	Perched,
	Atop,
	Upper
}

class UItoBigWheelState : UObjectTickable
{
	AActor Wheel;
	AActor LowerLever;
	AActor UpperLever;
	AMagnetBasePad BluePad;
	AMagnetBasePad RedPad;
	USnowGlobeMagnetRotatingComponent Rotor;
	float ResolvedAt = -100.f;

	bool bEngaged = false;
	bool bComplete = false;
	bool bDismissed = false;
	bool bAssisted = false;
	EItoWheelPlace May = EItoWheelPlace::Below;
	EItoWheelPlace Cody = EItoWheelPlace::Below;
	bool bCompanionOperates = false;
	bool bTurning = false;
	float Wanted = 0.f;

	FString Step = "";
	FVector Goal;
	FString LastMove = "none";
	FString Outcome = "none";
};

namespace UItoBigWheelState
{
	UItoBigWheelState Get()
	{
		return Cast<UItoBigWheelState>(Game::GetSingleton(UItoBigWheelState::StaticClass()));
	}
};

// The Winter Village big wheel: its blue and its red pad face each other across the rim. One character turns the wheel with either
// lever while the other hangs under the pad of the opposite color, rides it to the top and is launched to the upper deck. The levers
// have no bound and no spring: the arm follows where its operator stands. Places are offsets from the wheel or from a lever.
namespace ItoBigWheel
{
	const FString Package = "/Game/Maps/SnowGlobe/Town/SnowGlobe_Town_BigWheelPackage_BP";
	const float BlueTop = 0.f;
	const float RedTop = 180.f;
	const float PlacedSlack = 8.f;
	const float StopSlack = 4.f;
	const float PlacedSpeed = 12.f;
	const float TopSlack = 18.f;
	const float BoardSlack = 25.f;
	const float LeverStand = 750.f;
	const float LeverReach = 1300.f;
	const float LeverHeight = 500.f;
	const float UpperHeight = 2500.f;
	const float AtopLow = 900.f;
	const float AtopReach = 1200.f;

	// ------------------------------------------------------------------ rules

	FVector BoardSpot()
	{
		return FVector(813.f, 1172.f, -2265.f);
	}

	FVector LandingSpot()
	{
		return FVector(-662.f, 593.f, 2747.f);
	}

	float TopFor(bool bRed)
	{
		return bRed ? RedTop : BlueTop;
	}

	float BottomFor(bool bRed)
	{
		return bRed ? BlueTop : RedTop;
	}

	float ErrorTo(float Value, float Wanted)
	{
		return FMath::FindDeltaAngleDegrees(Value, Wanted);
	}

	// Where the lever comes to rest once its magnet is free.
	float Coasts(float Value, float Speed, float Friction)
	{
		return Value + Speed / FMath::Max(Friction, 0.1f);
	}

	bool IsAt(float Value, float Speed, float Wanted, float Slack)
	{
		return FMath::Abs(ErrorTo(Value, Wanted)) < Slack && FMath::Abs(Speed) < PlacedSpeed;
	}

	// An opposite pole draws the arm to its operator, an equal one drives it to the far side.
	float OperatorBearing(float ArmBearing, float Value, float Wanted, bool bOpposite)
	{
		return ArmBearing + ErrorTo(Value, Wanted) + (bOpposite ? 0.f : 180.f);
	}

	EItoWheelPlace PlaceOf(bool bPerched, bool bStanding, FVector Offset, EItoWheelPlace Before)
	{
		if (bPerched)
			return EItoWheelPlace::Perched;
		if (!bStanding)
			return Before;
		if (Offset.Z > UpperHeight)
			return EItoWheelPlace::Upper;
		return Offset.Z > AtopLow && Offset.Size2D() < AtopReach ? EItoWheelPlace::Atop : EItoWheelPlace::Below;
	}

	// The wheel belongs to whoever is not on it. Two free characters: the human at a lever rides nobody, so the companion boards.
	bool CompanionOperates(EItoWheelPlace Human, EItoWheelPlace Companion, bool bHumanAtLever)
	{
		if (Companion == EItoWheelPlace::Perched || Companion == EItoWheelPlace::Atop)
			return false;
		if (Human == EItoWheelPlace::Perched || Human == EItoWheelPlace::Atop)
			return true;
		if (Human == EItoWheelPlace::Upper)
			return false;
		return Companion == EItoWheelPlace::Upper || !bHumanAtLever;
	}

	// The angle that serves the passenger: its pad under the wheel to board, the pad it hangs on at the top, and the pad of its own
	// color at the top once it stands up there away from the one it came with.
	float WantedFor(EItoWheelPlace Passenger, bool bPassengerRed, bool bPadRed, bool bLeftPad)
	{
		if (Passenger == EItoWheelPlace::Perched)
			return TopFor(bPadRed);
		if (Passenger == EItoWheelPlace::Atop)
			return bLeftPad ? TopFor(bPassengerRed) : TopFor(bPadRed);
		return BottomFor(!bPassengerRed);
	}

	// ------------------------------------------------------------------ live puzzle

	bool Resolve(UItoBigWheelState State)
	{
		if (System::IsValid(State.Wheel) && System::IsValid(State.LowerLever) && System::IsValid(State.UpperLever) && System::IsValid(State.BluePad)
			&& System::IsValid(State.RedPad) && State.Rotor != nullptr)
			return true;
		if (Time::GetRealTimeSeconds() - State.ResolvedAt < 3.f)
			return false;
		State.ResolvedAt = Time::GetRealTimeSeconds();
		State.Wheel = Cast<AActor>(FindObject(nullptr, ItoMechanisms::PlacedPath(Package, "BP_SnowGlobe_BigWheel_Wheel_Red")));
		State.LowerLever = Cast<AActor>(FindObject(nullptr, ItoMechanisms::PlacedPath(Package, "BP_SnowGlobe_BigWheel_Lever2")));
		State.UpperLever = Cast<AActor>(FindObject(nullptr, ItoMechanisms::PlacedPath(Package, "BP_SnowGlobe_BigWheel_Lever_5")));
		State.BluePad = Cast<AMagnetBasePad>(FindObject(nullptr, ItoMechanisms::PlacedPath(Package, "BP_PerchAndBoostPlatform10")));
		State.RedPad = Cast<AMagnetBasePad>(FindObject(nullptr, ItoMechanisms::PlacedPath(Package, "BP_PerchAndBoostPlatform11")));
		if (!System::IsValid(State.Wheel) || !System::IsValid(State.LowerLever) || !System::IsValid(State.UpperLever) || !System::IsValid(State.BluePad)
			|| !System::IsValid(State.RedPad))
			return false;
		State.Rotor = USnowGlobeMagnetRotatingComponent::Get(State.LowerLever);
		return State.Rotor != nullptr;
	}

	bool IsEngaged()
	{
		UItoBigWheelState State = UItoBigWheelState::Get();
		return State != nullptr && State.bEngaged && System::IsValid(State.Wheel);
	}

	// A companion on the wheel or flying off it is where the puzzle put it, whatever its height over or under the human.
	bool CarriesRider(AHazePlayerCharacter Player)
	{
		UItoBigWheelState State = UItoBigWheelState::Get();
		if (!IsEngaged() || !ItoSolo::IsCompanion(Player))
			return false;
		const EItoWheelPlace Place = Player.IsMay() ? State.May : State.Cody;
		return Place == EItoWheelPlace::Perched || Place == EItoWheelPlace::Atop;
	}

	AMagnetBasePad WheelPad(UItoBigWheelState State, AHazePlayerCharacter Player)
	{
		AMagnetBasePad Pad = ItoPerch::PadOf(Player);
		return Pad != nullptr && (Pad == State.BluePad || Pad == State.RedPad) ? Pad : nullptr;
	}

	// The pad of the opposite color holds a character, the one of its own color launches it.
	AMagnetBasePad PerchPad(UItoBigWheelState State, AHazePlayerCharacter Player)
	{
		return Player.IsMay() ? State.RedPad : State.BluePad;
	}

	AActor LeverNear(UItoBigWheelState State, AHazePlayerCharacter Player)
	{
		AActor Held = ItoSnowGlobe::MagnetOf(Player);
		if (Held != nullptr && (Held == State.LowerLever || Held == State.UpperLever))
			return Held;
		if (IsBeside(State.LowerLever, Player))
			return State.LowerLever;
		return IsBeside(State.UpperLever, Player) ? State.UpperLever : nullptr;
	}

	bool IsBeside(AActor Lever, AHazePlayerCharacter Player)
	{
		const FVector Gap = Player.ActorLocation - Lever.ActorLocation;
		return Gap.Size2D() < LeverReach && FMath::Abs(Gap.Z) < LeverHeight;
	}

	FString PlaceName(EItoWheelPlace Place)
	{
		if (Place == EItoWheelPlace::Perched)
			return "hanging on the wheel";
		if (Place == EItoWheelPlace::Atop)
			return "on top of the wheel";
		return Place == EItoWheelPlace::Upper ? "on the upper deck" : "below";
	}

	FString Describe()
	{
		UItoBigWheelState State = UItoBigWheelState::Get();
		if (State == nullptr)
			return "none";
		const FString Last = "; last move: " + State.LastMove + "; last outcome: " + State.Outcome;
		if (!IsEngaged() || State.Rotor == nullptr)
			return "idle" + Last;
		FString Line = (State.Step.IsEmpty() ? "active" : State.Step) + "; " + ItoLog::Describe(State.Wheel) + ", companion " + (State.bCompanionOperates ? "operates" : "rides");
		Line += "; May " + PlaceName(State.May) + ", Cody " + PlaceName(State.Cody) + "; " + ItoPerch::Describe();
		Line += "; wheel at " + int(State.Rotor.Rotation.Value) + " (blue pad on top at 0, red at 180), " + int(State.Rotor.Rotation.Velocity) + "/s, wanted " + int(State.Wanted)
			+ ", turned by the companion " + ItoLog::YesNo(State.bTurning);
		return Line + "; next point " + ItoLog::Location(State.Goal) + Last;
	}
}
