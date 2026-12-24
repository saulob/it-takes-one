import ItTakesOne.ItoSolo;
import Vino.LevelSpecific.Garden.ValveTurnInteractionActor;

// The drawing board the solo pair is using. Both valve capabilities read it: during ONE they follow the planned strokes;
// afterwards the companion's valve follows the human's stick, each valve on its own axis.
class UItoDrawingToyState : UObjectTickable
{
	AActor Toy;
	AValveTurnInteractionActor Across;
	AValveTurnInteractionActor Upward;
	bool bDemo = false;
	float DemoAcross = 0.f;
	float DemoUpward = 0.f;
	bool bCancel = false;
	bool bFree = false;
	FVector HumanStick;
	int HumanStickFrame = -10;
};

namespace UItoDrawingToyState
{
	UItoDrawingToyState Get()
	{
		return Cast<UItoDrawingToyState>(Game::GetSingleton(UItoDrawingToyState::StaticClass()));
	}
};

// Board coordinates are the two valve values (0..100): Across is the left/right valve, Upward the up/down valve. Both move
// at the same speed, so every stroke is horizontal, vertical or at 45 degrees; the original toy draws whenever the pen
// moves, so the letters are joined.
namespace ItoDrawingToy
{
	const float CancelStick = 0.3f;
	const float StrokeTolerance = 0.3f;
	const float SharedStickMin = 0.1f;
	const int Waypoints = 16;
	const float Low = 36.5f;
	const float Mid = 46.5f;
	const float High = 56.5f;

	float WaypointAcross(int Index)
	{
		if (Index == 0 || Index == 3 || Index == 4)
			return 36.f;
		if (Index == 1 || Index == 2)
			return 22.f;
		if (Index == 5 || Index == 6)
			return 41.f;
		if (Index == 7 || Index == 8)
			return 61.f;
		if (Index == 9 || Index == 15)
			return 78.f;
		if (Index == 12)
			return 76.f;
		return 66.f;
	}

	float WaypointUpward(int Index)
	{
		if (Index == 2 || Index == 3 || Index == 6 || Index == 8 || Index == 9 || Index == 10)
			return High;
		if (Index == 11 || Index == 12 || Index == 13)
			return Mid;
		return Low;
	}

	float AxisToward(float Current, float Target)
	{
		const float Gap = Target - Current;
		if (Gap > StrokeTolerance)
			return 1.f;
		if (Gap < -StrokeTolerance)
			return -1.f;
		return 0.f;
	}

	bool WaypointReached(float Across, float Upward, float TargetAcross, float TargetUpward)
	{
		return AxisToward(Across, TargetAcross) == 0.f && AxisToward(Upward, TargetUpward) == 0.f;
	}

	bool CancelsDemo(float StickSize)
	{
		return StickSize > CancelStick;
	}

	// A valve counts input toward its maximum as valid when clockwise is the correct input.
	float ValveComponent(bool bClockwiseIsCorrect, float Direction)
	{
		return bClockwiseIsCorrect ? Direction : -Direction;
	}

	void Board(AActor Toy, AValveTurnInteractionActor Across, AValveTurnInteractionActor Upward)
	{
		UItoDrawingToyState State = UItoDrawingToyState::Get();
		if (State == nullptr)
			return;
		State.Toy = Toy;
		State.Across = Across;
		State.Upward = Upward;
	}

	void Clear(AActor Toy)
	{
		UItoDrawingToyState State = UItoDrawingToyState::Get();
		if (State == nullptr || State.Toy != Toy)
			return;
		State.Toy = nullptr;
		State.bDemo = false;
		State.bCancel = false;
		State.bFree = false;
	}

	void SetDemo(bool bActive, float Across, float Upward)
	{
		UItoDrawingToyState State = UItoDrawingToyState::Get();
		if (State == nullptr)
			return;
		State.bDemo = bActive;
		State.DemoAcross = Across;
		State.DemoUpward = Upward;
		if (!bActive)
			State.bCancel = false;
	}

	void SetFree(bool bFree)
	{
		UItoDrawingToyState State = UItoDrawingToyState::Get();
		if (State != nullptr)
			State.bFree = bFree;
	}

	bool CancelRequested()
	{
		UItoDrawingToyState State = UItoDrawingToyState::Get();
		return State != nullptr && State.bCancel;
	}

	FVector DemoInput(UItoDrawingToyState State, AValveTurnInteractionActor Valve)
	{
		if (Valve == State.Across)
			return FVector(ValveComponent(Valve.bClockwiseIsCorrectInput, State.DemoAcross), 0.f, 0.f);
		return FVector(0.f, ValveComponent(Valve.bClockwiseIsCorrectInput, State.DemoUpward), 0.f);
	}

	FVector SharedStick(UItoDrawingToyState State)
	{
		if (int(Time::GetFrameNumber()) - State.HumanStickFrame > 2)
			return FVector::ZeroVector;
		return State.HumanStick;
	}

	// Called by both valve capabilities with the raw stick direction they are about to use.
	void SteerValve(AHazePlayerCharacter Player, AValveTurnInteractionActor Valve, FVector& InputDir)
	{
		UItoDrawingToyState State = UItoDrawingToyState::Get();
		if (State == nullptr || State.Toy == nullptr || Valve == nullptr || !ItoSolo::IsSessionActive())
			return;
		if (Valve != State.Across && Valve != State.Upward)
			return;
		if (ItoSolo::IsHuman(Player))
		{
			State.HumanStick = InputDir;
			State.HumanStickFrame = int(Time::GetFrameNumber());
			if (State.bDemo && CancelsDemo(InputDir.Size()))
				State.bCancel = true;
			if (State.bDemo && !State.bCancel)
				InputDir = DemoInput(State, Valve);
			return;
		}
		if (!ItoSolo::IsCompanion(Player))
			return;
		if (State.bDemo && !State.bCancel)
		{
			InputDir = DemoInput(State, Valve);
			return;
		}
		if (!State.bFree && !State.bCancel)
			return;
		const FVector Shared = SharedStick(State);
		if (Shared.Size() >= SharedStickMin)
			InputDir = Shared;
	}
}
