import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoMechanisms;
import ItTakesOne.ItoCrane;
import Cake.LevelSpecific.SnowGlobe.Magnetic.Gyro.GyroBridge;
import Cake.LevelSpecific.SnowGlobe.Magnetic.Magnets.MagneticPlayerComponent;
import Vino.Buttons.GroundPoundButton;

class UItoSecondHandState : UObjectTickable
{
	AActor Target;
	FString Step = "";
	FString Outcome = "none";
	AGyroBridge Bridge;
	AGroundPoundButton Button;
	float ResolvedAt = -100.f;
	float WallSince = -100.f;
	bool bWall = false;
};

namespace UItoSecondHandState
{
	UItoSecondHandState Get()
	{
		return Cast<UItoSecondHandState>(Game::GetSingleton(UItoSecondHandState::StaticClass()));
	}
};

// The companion's half of what one pair of hands cannot finish alone: the second lever of a gate, the far side of the ice wall, the
// second end of a wrench, a bell only its color can ring, and the bridge inside the gyro core.
namespace ItoSecondHand
{
	const FString Family = "SecondHand";
	const FString CoreLevel = "/Game/Maps/SnowGlobe/Lake/SnowGlobe_Lake_Bubble_BP";
	const float NutStandoff = 750.f;
	const float ShortestArm = 50.f;
	const float WalkLength = 3000.f;
	const float LowPitch = 12.f;
	const float FullPitchWithin = 45.f;
	const float LinedUp = 5.f;
	const float LostLine = 11.f;
	const float MayOrbit = 4300.f;
	const float OrbitStep = 25.f;
	const float LeverReady = 10.f;
	const float LeverShare = 0.75f;
	const float LeverNearest = 200.f;
	const float ChestHeight = 90.f;
	const float WallStand = 800.f;
	const float WallAnswer = 6.f;

	// Every gate of the chapter opens while both of its levers are held at their lower bound.
	bool IsGateLever(FString ClassName)
	{
		return ClassName == "BP_SnowGlobe_TownDoorLever_C" || ClassName == "BP_SnowGlobe_LakeLever_C";
	}

	FString OtherLever(FString LeverName)
	{
		if (LeverName == "BP_SnowGlobe_TownDoorLever_2")
			return "BP_SnowGlobe_TownDoorLever2_5";
		if (LeverName == "BP_SnowGlobe_TownDoorLever2_5")
			return "BP_SnowGlobe_TownDoorLever_2";
		if (LeverName == "BP_SnowGlobe_Lever_2")
			return "BP_SnowGlobe_Lever2";
		if (LeverName == "BP_SnowGlobe_Lever2")
			return "BP_SnowGlobe_Lever_2";
		if (LeverName == "BP_SnowGlobe_Lever3")
			return "BP_SnowGlobe_Lever4";
		return LeverName == "BP_SnowGlobe_Lever4" ? "BP_SnowGlobe_Lever3" : "";
	}

	bool IsLeverReady(float Value, float Bound, float Rest)
	{
		return FMath::Abs(Bound - Rest) > LeverReady && FMath::Abs(Value - Bound) < LeverReady;
	}

	// The way the lever's magnet has to move from where it is to its ready bound.
	FVector LeverWay(FVector Axis, FVector Arm, bool bRises)
	{
		return Axis.CrossProduct(Arm).GetSafeNormal() * (bRises ? 1.f : -1.f);
	}

	// Under the lever's magnet on the human's side of the gate, as far from it as the human stands and the magnet still reaches.
	FVector StandUnder(FVector Magnet, FVector Axis, FVector Human, float Reach)
	{
		const FVector Out = FVector(Axis.X, Axis.Y, 0.f).GetSafeNormal();
		const FVector Offset = Human - Magnet;
		const float Side = Offset.DotProduct(Out);
		const float Height = Magnet.Z - Human.Z;
		const float Farthest = FMath::Sqrt(FMath::Max(FMath::Square(Reach * LeverShare) - FMath::Square(Height), 0.f));
		const float Away = FMath::Max(FMath::Min(FMath::Abs(Side), Farthest), LeverNearest);
		const FVector Spot = Magnet + Out * (Side < 0.f ? -Away : Away);
		return FVector(Spot.X, Spot.Y, Human.Z);
	}

	// In front of the ice wall, on the side the character is on.
	FVector WallSpot(FVector Wall, FVector Normal, FVector At)
	{
		const FVector Out = FVector(Normal.X, Normal.Y, 0.f).GetSafeNormal();
		const FVector Offset = At - Wall;
		const FVector Spot = Wall + Out * (Offset.DotProduct(Out) < 0.f ? -WallStand : WallStand);
		return FVector(Spot.X, Spot.Y, At.Z);
	}

	bool OnOtherSides(FVector Wall, FVector Normal, FVector A, FVector B)
	{
		const FVector Out = FVector(Normal.X, Normal.Y, 0.f);
		const FVector ToA = A - Wall;
		const FVector ToB = B - Wall;
		return ToA.DotProduct(Out) * ToB.DotProduct(Out) < 0.f;
	}

	// The way a force at this end has to point to screw the nut in.
	FVector ScrewWay(FVector Arm, FVector NutUp)
	{
		const FVector Way = NutUp.CrossProduct(Arm);
		return Way.Size() < ShortestArm ? FVector::ZeroVector : Way.GetSafeNormal();
	}

	// Opposite poles pull the magnet to the character, equal ones push it away.
	FVector ForceFrom(FVector Magnet, FVector At, bool bOpposite)
	{
		const FVector Way = At - Magnet;
		return Way.GetSafeNormal() * (bOpposite ? 1.f : -1.f);
	}

	FVector StandFor(FVector Magnet, FVector Way, bool bOpposite)
	{
		return Magnet + Way * (bOpposite ? NutStandoff : -NutStandoff);
	}

	// Each half of the bridge has its walkway on the other face, so the usable end changes when the bridge is upside down.
	FVector WalkEnd(FVector Forward, FVector Up)
	{
		return Up.Z >= 0.f ? Forward : Forward * -1.f;
	}

	// From the bridge's pivot to the floor of the three windows: the way in, the side one and the one to the button.
	FVector Window(int Index)
	{
		if (Index == 0)
			return FVector(2035.f, -2772.f, 700.f);
		if (Index == 1)
			return FVector(2776.f, 2027.f, 700.f);
		return FVector(-885.f, 3952.f, 2600.f);
	}

	int NearestWindow(FVector Offset)
	{
		int Best = 0;
		for (int Index = 1; Index < 3; ++Index)
		{
			if (Window(Index).Distance(Offset) < Window(Best).Distance(Offset))
				Best = Index;
		}
		return Best;
	}

	float AngleBetween(FVector A, FVector B)
	{
		return FMath::RadiansToDegrees(FMath::Acos(FMath::Clamp(A.GetSafeNormal().DotProduct(B.GetSafeNormal()), -1.f, 1.f)));
	}

	// Where the walkable end goes next: level enough to stand on while it swings round, steep only once it faces the window.
	FVector TurnTo(FVector End, FVector Goal)
	{
		const FVector FlatEnd = FVector(End.X, End.Y, 0.f);
		const FVector FlatGoal = FVector(Goal.X, Goal.Y, 0.f);
		const float Off = AngleBetween(FlatEnd, FlatGoal);
		const float Pitch = FMath::RadiansToDegrees(FMath::Atan2(Goal.Z, FlatGoal.Size()));
		const float Share = FMath::Clamp(Off / FullPitchWithin, 0.f, 1.f);
		const float Wanted = FMath::Lerp(Pitch, FMath::Min(Pitch, LowPitch), Share);
		const float Angle = FMath::DegreesToRadians(Wanted);
		return FlatGoal.GetSafeNormal() * FMath::Cos(Angle) + FVector(0.f, 0.f, FMath::Sin(Angle));
	}

	// Round the core by bearing at the height Way has: over the top she would tip the bridge with Cody on it.
	FVector Orbit(FVector Offset, FVector Way)
	{
		const float Here = ItoCrane::BearingOf(Offset);
		const float Turn = FMath::FindDeltaAngleDegrees(Here, ItoCrane::BearingOf(Way));
		const FVector Goal = Way.GetSafeNormal() * MayOrbit;
		return ItoCrane::Polar(Here + FMath::Clamp(Turn, -OrbitStep, OrbitStep), Goal.Size2D(), Goal.Z);
	}

	bool FindBridge(UItoSecondHandState State)
	{
		if (System::IsValid(State.Bridge) && System::IsValid(State.Button))
			return true;
		if (Time::GetRealTimeSeconds() - State.ResolvedAt < 3.f)
			return false;
		State.ResolvedAt = Time::GetRealTimeSeconds();
		State.Bridge = Cast<AGyroBridge>(FindObject(nullptr, ItoMechanisms::PlacedPath(CoreLevel, "BP_SnowGlobe_GyroBridge_2")));
		State.Button = Cast<AGroundPoundButton>(FindObject(nullptr, ItoMechanisms::PlacedPath(CoreLevel, "GroundPoundButton_1")));
		return System::IsValid(State.Bridge) && System::IsValid(State.Button);
	}

	// The companion launches at the ice wall from its own side, so the human's perch alone does not break it yet.
	bool AnswersWall()
	{
		UItoSecondHandState State = UItoSecondHandState::Get();
		return State != nullptr && System::IsValid(State.Target) && State.WallSince >= 0.f && Time::GetGameTimeSeconds() - State.WallSince < WallAnswer;
	}

	// The wall keeps the companion on its own side until it breaks, so it is no anchor for the human's launch there.
	bool WorksWall()
	{
		UItoSecondHandState State = UItoSecondHandState::Get();
		return State != nullptr && State.bWall && System::IsValid(State.Target);
	}

	bool CarriesLauncher(AHazePlayerCharacter Player)
	{
		return AnswersWall() && ItoSolo::IsCompanion(Player);
	}

	FString Describe()
	{
		UItoSecondHandState State = UItoSecondHandState::Get();
		if (State == nullptr)
			return "none";
		if (!System::IsValid(State.Target) || State.Step.IsEmpty())
			return "idle; last: " + State.Outcome;
		return State.Step + " at " + ItoLog::Describe(State.Target) + "; last: " + State.Outcome;
	}
}
