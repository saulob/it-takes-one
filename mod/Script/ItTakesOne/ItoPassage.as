import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoMechanisms;
import ItTakesOne.ItoMagnetCoop;
import Cake.LevelSpecific.SnowGlobe.Magnetic.Magnets.MagnetGenericComponent;
import Vino.LevelSpecific.Snowglobe.SnowGlobeMagnetRotatingComponent;
import Vino.Movement.Swinging.SwingPoint;

enum EItoPassage
{
	None,
	Gate,
	Platform,
	MillDoor,
	Bridges,
	Log
}

enum EItoPassageSide
{
	Start,
	Between,
	Across
}

class UItoPassageState : UObjectTickable
{
	AActor First;
	AActor Second;
	USnowGlobeMagnetRotatingComponent FirstLeaf;
	USnowGlobeMagnetRotatingComponent SecondLeaf;
	USwingPointComponent Point;
	EItoPassage Resolved = EItoPassage::None;
	float ResolvedAt = -100.f;
	FVector Frame;
	bool bFramed = false;
	float FramedAt = -100.f;

	EItoPassage Kind = EItoPassage::None;
	bool bCrossing = false;
	float Lane = 0.f;

	FString Step = "";
	FVector Goal;
	FString LastMove = "none";
	FString Outcome = "none";
};

namespace UItoPassageState
{
	UItoPassageState Get()
	{
		return Cast<UItoPassageState>(Game::GetSingleton(UItoPassageState::StaticClass()));
	}
};

// The forest passages one character keeps open for the other. Every place is (along the way, aside of it, height) from the passage's origin.
namespace ItoPassage
{
	const FString Forest = "/Game/Maps/SnowGlobe/Forest/SnowGlobe_Forest_BP";
	const float ResolveEvery = 2.f;
	const float FallDepth = -500.f;
	const float LogFallDepth = -1700.f;
	const float BridgeHeldShare = 0.72f;
	const float BridgeRoot = -2530.f;
	const float LogNear = 1600.f;
	const float LogRest = 12.f;

	// ------------------------------------------------------------------ the places

	FVector OriginPlace(EItoPassage Kind)
	{
		if (Kind == EItoPassage::Gate)
			return FVector(-12808.f, -59600.f, 4162.f);
		if (Kind == EItoPassage::Platform)
			return FVector(-26575.f, -58323.f, 4793.f);
		if (Kind == EItoPassage::MillDoor)
			return FVector(-47825.f, -74754.f, 8815.f);
		if (Kind == EItoPassage::Bridges)
			return FVector(-70570.f, -52170.f, 12900.f);
		return FVector(-21586.f, -56927.f, 5095.f);
	}

	FVector Origin(EItoPassage Kind)
	{
		UItoPassageState State = UItoPassageState::Get();
		return State == nullptr ? OriginPlace(Kind) : OriginPlace(Kind) + State.Frame;
	}

	FVector Way(EItoPassage Kind)
	{
		if (Kind == EItoPassage::Gate)
			return FVector(-0.9906f, -0.1371f, 0.f);
		if (Kind == EItoPassage::Platform)
			return FVector(-0.588f, -0.809f, 0.f);
		if (Kind == EItoPassage::MillDoor)
			return FVector(-0.719f, 0.695f, 0.f);
		return FVector(0.f, 1.f, 0.f);
	}

	FVector Aside(EItoPassage Kind)
	{
		const FVector Along = Way(Kind);
		return FVector(Along.Y, -Along.X, 0.f);
	}

	FVector Local(EItoPassage Kind, FVector At)
	{
		const FVector Offset = At - Origin(Kind);
		return FVector(Offset.DotProduct(Way(Kind)), Offset.DotProduct(Aside(Kind)), Offset.Z);
	}

	FVector Spot(EItoPassage Kind, FVector Place)
	{
		return Origin(Kind) + Way(Kind) * Place.X + Aside(Kind) * Place.Y + FVector::UpVector * Place.Z;
	}

	bool InZone(EItoPassage Kind, FVector At)
	{
		const FVector Here = Local(Kind, At);
		const float Width = FMath::Abs(Here.Y);
		if (Kind == EItoPassage::Gate)
			return FMath::Abs(Here.X) < 1800.f && Width < 1500.f && FMath::Abs(Here.Z) < 500.f;
		if (Kind == EItoPassage::Platform)
			return Here.X > -3100.f && Here.X < 1100.f && Width < 1400.f && Here.Z > -400.f && Here.Z < 900.f;
		if (Kind == EItoPassage::MillDoor)
			return Here.X > -1400.f && Here.X < 2100.f && Width < 1000.f && Here.Z > -200.f && Here.Z < 600.f;
		if (Kind == EItoPassage::Bridges)
			return Here.X > -4300.f && Here.X < 500.f && Width < 2300.f && Here.Z > -400.f && Here.Z < 600.f;
		return Here.X > -2300.f && Here.X < 2600.f && Width < 2700.f && Here.Z > -1500.f && Here.Z < 100.f;
	}

	EItoPassageSide SideOf(EItoPassage Kind, FVector At)
	{
		const FVector Here = Local(Kind, At);
		if (Kind == EItoPassage::Log)
		{
			if (Here.X > 400.f && Here.Y < -1000.f && Here.Z > -620.f)
				return EItoPassageSide::Across;
			return Here.X < -300.f && Here.Z < -1000.f ? EItoPassageSide::Start : EItoPassageSide::Between;
		}
		if (Kind == EItoPassage::Bridges)
			return Here.X < BridgeRoot ? EItoPassageSide::Start : EItoPassageSide::Between;
		float From = -100.f;
		float To = 120.f;
		if (Kind == EItoPassage::Platform)
		{
			From = -2060.f;
			To = 20.f;
		}
		else if (Kind == EItoPassage::MillDoor)
		{
			From = -20.f;
			To = 1045.f;
		}
		if (Here.X < From)
			return EItoPassageSide::Start;
		return Here.X > To ? EItoPassageSide::Across : EItoPassageSide::Between;
	}

	// Whether this character's pole opens the passage from this side, with a clear line to the magnet.
	bool Holds(EItoPassage Kind, bool bMay, EItoPassageSide Side)
	{
		if (Side == EItoPassageSide::Between)
			return false;
		const bool bStart = Side == EItoPassageSide::Start;
		if (Kind == EItoPassage::Gate)
			return bMay || !bStart;
		if (Kind == EItoPassage::Platform)
			return bMay != bStart;
		return Kind == EItoPassage::MillDoor && bMay && bStart;
	}

	FVector HoldPlace(EItoPassage Kind, bool bMay, bool bStart)
	{
		if (Kind == EItoPassage::Gate)
			return bStart ? FVector(-900.f, 900.f, 40.f) : FVector(700.f, bMay ? -350.f : 350.f, 40.f);
		if (Kind == EItoPassage::Platform)
			return bStart ? FVector(-2200.f, 0.f, -130.f) : FVector(450.f, 0.f, 92.f);
		return FVector(-500.f, 150.f, 8.f);
	}

	FVector WaitPlace(EItoPassage Kind)
	{
		if (Kind == EItoPassage::Gate)
			return FVector(-950.f, 250.f, 40.f);
		return Kind == EItoPassage::Platform ? FVector(-2250.f, 250.f, -130.f) : FVector(-250.f, -100.f, 5.f);
	}

	FVector EntryPlace(EItoPassage Kind, float Lane)
	{
		if (Kind == EItoPassage::Gate)
			return FVector(-850.f, Lane, 40.f);
		return Kind == EItoPassage::Platform ? FVector(-2190.f, 0.f, -130.f) : FVector(-120.f, 0.f, 2.f);
	}

	FVector ExitPlace(EItoPassage Kind, float Lane)
	{
		if (Kind == EItoPassage::Gate)
			return FVector(600.f, Lane, 40.f);
		return Kind == EItoPassage::Platform ? FVector(350.f, 0.f, 80.f) : FVector(1350.f, 0.f, 175.f);
	}

	float OpenShare(EItoPassage Kind)
	{
		return Kind == EItoPassage::Gate ? 0.75f : 0.93f;
	}

	// The gap before the lowered platform's tip, which takes a double jump.
	bool JumpsHere(EItoPassage Kind, float Along)
	{
		return Kind == EItoPassage::Platform && Along > -2260.f && Along < -1300.f;
	}

	FVector PushPlace()
	{
		return FVector(-2800.f, 900.f, 40.f);
	}

	FVector PullPlace()
	{
		return FVector(-2650.f, -1200.f, 50.f);
	}

	FVector BridgeEntry()
	{
		return FVector(-2640.f, -215.f, 45.f);
	}

	FVector BridgeEnd()
	{
		return FVector(-236.f, -44.f, 20.f);
	}

	// The near platform is broken between the two stands; its back edge is whole.
	FVector NextOnPlatform(FVector Here, FVector There)
	{
		const bool bThereIsInner = There.Y > 350.f;
		if ((Here.Y > 350.f) == bThereIsInner)
			return There;
		return FVector(-2950.f, bThereIsInner ? 650.f : 50.f, 40.f);
	}

	// May takes the magnet at rest from the west and walks east with it, which brings the hook round to the plateau.
	FVector LogPull(bool bHolds)
	{
		return bHolds ? FVector(-900.f, 1480.f, -1315.f) : FVector(-800.f, -400.f, -1286.f);
	}

	FVector LogPush()
	{
		return FVector(600.f, -2420.f, -462.f);
	}

	FVector LogGrapple()
	{
		return FVector(-500.f, 1118.f, -1314.f);
	}

	FVector Plateau()
	{
		return FVector(1450.f, -1550.f, -450.f);
	}

	float FallBelow(EItoPassage Kind)
	{
		return Kind == EItoPassage::Log ? LogFallDepth : FallDepth;
	}

	// ------------------------------------------------------------------ the leaves

	// The bound a leaf opens to: the far one from its rest.
	float OpenBound(float Low, float High)
	{
		return High >= -Low ? High : Low;
	}

	float ShareOf(float Value, float Low, float High)
	{
		const float Bound = OpenBound(Low, High);
		return FMath::Abs(Bound) < 1.f ? 0.f : FMath::Clamp(Value / Bound, 0.f, 1.f);
	}

	// Which way a magnet turns its leaf: the sign USnowGlobeMagnetRotatingComponent takes from the same cross product.
	float TurnFrom(FVector Pivot, FVector Axis, FVector Magnet, FVector From, bool bAttracts)
	{
		const FVector Arm = Magnet - Pivot;
		const FVector Pull = (From - Magnet) * (bAttracts ? 1.f : -1.f);
		const FVector Turn = Arm.CrossProduct(Pull);
		return Turn.DotProduct(Axis);
	}

	float OpenOf(USnowGlobeMagnetRotatingComponent Leaf)
	{
		return ShareOf(Leaf.Rotation.Value, Leaf.Rotation.LowerBound, Leaf.Rotation.UpperBound);
	}

	// The original reach: shorter to take a magnet than to keep one.
	bool InReach(UMagnetGenericComponent Magnet, AHazePlayerCharacter Character, float Away, bool bKeeps)
	{
		return bKeeps && !Magnet.bIsDisabled ? Away < Magnet.DeactivationDistance : ItoMagnetCoop::Reaches(Magnet, Character);
	}

	// The nearest magnet of a leaf that this character can use and that opens it from here.
	UMagnetGenericComponent MagnetFor(USnowGlobeMagnetRotatingComponent Leaf, AHazePlayerCharacter Character, bool bKeeps)
	{
		UMagneticPlayerComponent Mine = UMagneticPlayerComponent::Get(Character);
		const FVector Axis = Leaf.WorldTransform.TransformVector(Leaf.LocalRotationAxis);
		const float Bound = OpenBound(Leaf.Rotation.LowerBound, Leaf.Rotation.UpperBound);
		UMagnetGenericComponent Best = nullptr;
		float Nearest = BIG_NUMBER;
		for (UMagnetGenericComponent Magnet : Leaf.InfluenceMagnets)
		{
			const float Away = Magnet.WorldLocation.Distance(Mine.WorldLocation);
			if (Away >= Nearest || !ItoMagnetCoop::Accepts(Magnet, Character) || !InReach(Magnet, Character, Away, bKeeps))
				continue;
			if (TurnFrom(Leaf.WorldLocation, Axis, Magnet.WorldLocation, Mine.WorldLocation, Magnet.HasOppositePolarity(Mine)) * Bound <= 0.f)
				continue;
			Nearest = Away;
			Best = Magnet;
		}
		return Best;
	}

	// ------------------------------------------------------------------ live passages

	AActor PlacedHere(FString ActorName)
	{
		return Cast<AActor>(FindObject(nullptr, ItoMechanisms::PlacedPath(Forest, ActorName)));
	}

	FString FirstName(EItoPassage Kind)
	{
		if (Kind == EItoPassage::Gate)
			return "BP_SnowGlobe_Forest_Door_2";
		if (Kind == EItoPassage::Platform)
			return "BP_SnowGlobe_Forest_FlipPlatform";
		if (Kind == EItoPassage::MillDoor)
			return "BP_SnowGlobe_Forest_FlipDoor_2";
		return Kind == EItoPassage::Bridges ? "BP_SnowGlobe_Forest_Bridge2" : "BP_SnowGlobe_Forest_LogRotate_4";
	}

	// The log has a second rotor without a magnet, which only rocks it.
	USnowGlobeMagnetRotatingComponent LeafOf(AActor Mechanism)
	{
		if (Mechanism == nullptr)
			return nullptr;
		TArray<USnowGlobeMagnetRotatingComponent> Leaves;
		Mechanism.GetComponentsByClass(Leaves);
		for (USnowGlobeMagnetRotatingComponent Leaf : Leaves)
		{
			if (Leaf.InfluenceMagnets.Num() > 0)
				return Leaf;
		}
		return nullptr;
	}

	// The forest streams in moved; until its gate is found no place in it is known.
	bool Framed(UItoPassageState State)
	{
		if (State.bFramed && System::IsValid(State.First))
			return true;
		if (Time::GetRealTimeSeconds() - State.FramedAt < ResolveEvery)
			return State.bFramed;
		State.FramedAt = Time::GetRealTimeSeconds();
		State.bFramed = ItoMechanisms::FrameOf(Forest, FirstName(EItoPassage::Gate), FVector(-12895.f, -58969.f, 4162.f), State.Frame);
		return State.bFramed;
	}

	EItoPassage KindAt(FVector At)
	{
		if (!Framed(UItoPassageState::Get()))
			return EItoPassage::None;
		if (InZone(EItoPassage::Gate, At))
			return EItoPassage::Gate;
		if (InZone(EItoPassage::Log, At))
			return EItoPassage::Log;
		if (InZone(EItoPassage::Platform, At))
			return EItoPassage::Platform;
		if (InZone(EItoPassage::MillDoor, At))
			return EItoPassage::MillDoor;
		return InZone(EItoPassage::Bridges, At) ? EItoPassage::Bridges : EItoPassage::None;
	}

	bool Resolve(UItoPassageState State, EItoPassage Kind)
	{
		if (State.Resolved == Kind && System::IsValid(State.First))
			return true;
		if (State.Resolved == Kind && Time::GetRealTimeSeconds() - State.ResolvedAt < ResolveEvery)
			return false;
		State.Resolved = Kind;
		State.ResolvedAt = Time::GetRealTimeSeconds();
		State.First = nullptr;
		State.Second = nullptr;
		State.SecondLeaf = nullptr;
		AActor First = PlacedHere(FirstName(Kind));
		State.FirstLeaf = LeafOf(First);
		if (State.FirstLeaf == nullptr)
			return false;
		if (Kind == EItoPassage::Gate || Kind == EItoPassage::Bridges)
		{
			State.Second = PlacedHere(Kind == EItoPassage::Gate ? "BP_SnowGlobe_Forest_Door2_2" : "BP_SnowGlobe_Forest_Bridge4");
			State.SecondLeaf = LeafOf(State.Second);
			if (State.SecondLeaf == nullptr)
				return false;
		}
		State.Point = USwingPointComponent::Get(First);
		if (Kind == EItoPassage::Log && State.Point == nullptr)
			return false;
		State.First = First;
		return true;
	}

	bool IsEngaged()
	{
		UItoPassageState State = UItoPassageState::Get();
		return State != nullptr && State.Kind != EItoPassage::None;
	}

	// This module works the mechanism, so the single-mechanism co-op leaves it alone.
	bool Runs(AActor Mechanism)
	{
		UItoPassageState State = UItoPassageState::Get();
		return IsEngaged() && Mechanism != nullptr && (Mechanism == State.First || Mechanism == State.Second);
	}

	bool CarriesRider(AHazePlayerCharacter Player)
	{
		return IsEngaged() && ItoSolo::IsCompanion(Player);
	}

	FString KindName(EItoPassage Kind)
	{
		if (Kind == EItoPassage::Gate)
			return "double gate";
		if (Kind == EItoPassage::Platform)
			return "tilting platform";
		if (Kind == EItoPassage::MillDoor)
			return "mill door";
		if (Kind == EItoPassage::Bridges)
			return "rotating bridges";
		return Kind == EItoPassage::Log ? "rotating log" : "none";
	}

	FString Describe()
	{
		UItoPassageState State = UItoPassageState::Get();
		if (State == nullptr)
			return "none";
		const FString Last = "; last move: " + State.LastMove + "; last outcome: " + State.Outcome;
		if (State.Kind == EItoPassage::None || !System::IsValid(State.First))
			return "idle" + Last;
		return KindName(State.Kind) + ": " + State.Step + "; first leaf at " + int(State.FirstLeaf.Rotation.Value) + " degrees; next point " + ItoLog::Location(State.Goal) + Last;
	}
}
