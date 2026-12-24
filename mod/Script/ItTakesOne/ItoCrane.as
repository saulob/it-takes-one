import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoMechanisms;
import Cake.LevelSpecific.SnowGlobe.Magnetic.Launching.MagnetBasePad;
import Cake.LevelSpecific.SnowGlobe.Magnetic.Magnets.MagnetGenericComponent;
import Cake.LevelSpecific.SnowGlobe.Village.TownBell;
import Vino.LevelSpecific.Snowglobe.SnowGlobeMagnetRotatingComponent;

// What Cody stands on, in the order of the climb.
enum EItoCraneStand
{
	Unknown,
	Ground,
	Balcony,
	Roof,
	Arm,
	Tower,
	Deck
}

enum EItoCraneWall
{
	None,
	Tower,
	Crane,
	House
}

class UItoCraneState : UObjectTickable
{
	AActor Crane;
	AMagnetBasePad Pad;
	ATownBell Bell;
	UMagnetGenericComponent Clapper;
	USnowGlobeMagnetRotatingComponent Rotor;
	float ResolvedAt = -100.f;

	bool bEngaged = false;
	bool bComplete = false;
	bool bDismissed = false;
	bool bAssisted = false;
	EItoCraneStand Reached = EItoCraneStand::Ground;
	EItoCraneStand Stand = EItoCraneStand::Unknown;
	bool bRiding = false;
	EItoCraneWall Wall = EItoCraneWall::None;

	EItoCraneStand JumpedFrom = EItoCraneStand::Unknown;
	int Tries = 0;
	float PullAt = -100.f;
	FString PullWhy = "";

	FString Step = "";
	FVector Goal;
	FString LastMove = "none";
	FString LastRecovery = "none";
	FString Outcome = "none";
};

namespace UItoCraneState
{
	UItoCraneState Get()
	{
		return Cast<UItoCraneState>(Game::GetSingleton(UItoCraneState::StaticClass()));
	}
};

// The Winter Village crane: May turns its hanging wall between a tower and a house while Cody climbs between it and their green
// walls, crosses to its arm, is launched from the pad on the arm to the tower and rings the bell. Places are offsets from the crane's root.
namespace ItoCrane
{
	const FString Package = "/Game/Maps/SnowGlobe/Town/SnowGlobe_Town_WallSlideCranePackage_BP";
	const FString Town = "/Game/Maps/SnowGlobe/Town/SnowGlobe_Town_BP";
	const float ArmRest = -8.03f;
	const float PlacedSlack = 6.f;
	const float PlacedSpeed = 10.f;
	const float ArmHeight = 2494.8f;
	const float ArmLanding = 2275.f;
	const float ArmStand = 1550.f;
	const float WallInside = 2000.f;
	const float WallNear = 2600.f;
	const float WallFar = 3200.f;
	const float WallSpread = 15.f;
	const float BalconyBearing = 38.3f;
	const float BalconyEdge = 3050.f;
	const float RoofBearing = -52.65f;
	const float RoofEdge = 3120.f;
	const float TowerReach = 2600.f;
	const float HouseReach = 1300.f;
	const float GroundTop = 600.f;
	const float VoidDepth = -1500.f;
	const float StandSlack = 300.f;
	const float DeckSlack = 60.f;
	const float LowerStands = 0.5f;
	const float LostAfter = 0.6f;
	const float LostAfterUnknown = 2.f;
	const int TriesBeforePlacing = 3;

	const float RingRadius = 2400.f;
	const float RingStep = 30.f;
	const float RingLead = 1.155f;
	const float UpperPull = 258.f;
	const float UpperPullFrom = 222.f;
	const float UpperPullTo = 305.f;
	const float UpperPullRadius = 2716.f;
	const float LowerPull = 116.f;
	const float LowerPullFrom = 92.f;
	const float LowerPullTo = 124.f;
	const float PullNear = 1900.f;
	const float PullFar = 3100.f;

	// ------------------------------------------------------------------ rules

	float BearingOf(FVector Offset)
	{
		return FMath::RadiansToDegrees(FMath::Atan2(Offset.Y, Offset.X));
	}

	FVector Polar(float Bearing, float Radius, float Height)
	{
		const float Angle = FMath::DegreesToRadians(Bearing);
		return FVector(FMath::Cos(Angle) * Radius, FMath::Sin(Angle) * Radius, Height);
	}

	float ArmBearing(float Value)
	{
		return ArmRest + Value;
	}

	bool Placed(float Value, float Speed, float Bound)
	{
		return FMath::Abs(Value - Bound) < PlacedSlack && FMath::Abs(Speed) < PlacedSpeed;
	}

	FVector SpotOf(EItoCraneStand Stand, float Value)
	{
		if (Stand == EItoCraneStand::Balcony)
			return FVector(2629.7f, 2080.5f, 1179.8f);
		if (Stand == EItoCraneStand::Roof)
			return FVector(2013.7f, -2638.5f, 2035.8f);
		if (Stand == EItoCraneStand::Arm)
			return Polar(ArmBearing(Value), ArmStand, ArmHeight);
		if (Stand == EItoCraneStand::Tower)
			return FVector(2488.7f, 2362.5f, 4116.8f);
		if (Stand == EItoCraneStand::Deck)
			return FVector(3581.7f, 3661.5f, 6453.8f);
		return FVector(2048.7f, 1600.5f, -23.f);
	}

	EItoCraneStand StandAt(FVector Offset, bool bOnCrane)
	{
		if (bOnCrane && Offset.Z > ArmHeight - StandSlack)
			return EItoCraneStand::Arm;
		const FVector FromTower = FVector(Offset.X - 3907.7f, Offset.Y - 3358.5f, 0.f);
		if (FromTower.Size() < TowerReach)
		{
			if (Offset.Z > SpotOf(EItoCraneStand::Deck, 0.f).Z - DeckSlack)
				return EItoCraneStand::Deck;
			if (Offset.Z > SpotOf(EItoCraneStand::Tower, 0.f).Z - StandSlack)
				return EItoCraneStand::Tower;
			if (Offset.Z > SpotOf(EItoCraneStand::Balcony, 0.f).Z - StandSlack)
				return EItoCraneStand::Balcony;
		}
		const FVector Roof = SpotOf(EItoCraneStand::Roof, 0.f);
		const FVector FromRoof = FVector(Offset.X - Roof.X, Offset.Y - Roof.Y, 0.f);
		if (FromRoof.Size() < HouseReach && Offset.Z > Roof.Z - StandSlack)
			return EItoCraneStand::Roof;
		return Offset.Z < GroundTop ? EItoCraneStand::Ground : EItoCraneStand::Unknown;
	}

	// Only a controlled Cody standing lower gives a stage up: a missed jump of the companion or a switch never does.
	EItoCraneStand ReachedAfter(EItoCraneStand Reached, EItoCraneStand Stand, bool bHumanClimbs, float StoodFor)
	{
		if (Stand == EItoCraneStand::Unknown)
			return Reached;
		if (int(Stand) > int(Reached))
			return Stand;
		return bHumanClimbs && StoodFor > LowerStands ? Stand : Reached;
	}

	bool IsLost(EItoCraneStand Under, EItoCraneStand Reached, float StoodFor, float Height)
	{
		if (Height < VoidDepth)
			return true;
		if (Under == EItoCraneStand::Unknown)
			return Reached != EItoCraneStand::Ground && StoodFor > LostAfterUnknown;
		return int(Under) < int(Reached) && StoodFor > LostAfter;
	}

	// On the balcony Cody waits for the wall at the tower; once on it, and on the roof, the wall belongs at the house.
	bool WantsUpper(EItoCraneStand Reached, bool bRiding)
	{
		if (Reached == EItoCraneStand::Balcony)
			return !bRiding;
		return Reached != EItoCraneStand::Roof;
	}

	// Where May stands: she walks ahead to the other side while Cody waits on the balcony beside a wall that stays where it is.
	bool StandsUpper(EItoCraneStand Reached, bool bRiding, bool bUpperPlaced)
	{
		if (Reached == EItoCraneStand::Balcony)
			return !bRiding && !bUpperPlaced;
		return Reached != EItoCraneStand::Roof;
	}

	// From which side of the crane her magnet turns it the wanted way.
	bool PullsFrom(bool bUpper, float Bearing, float Radius)
	{
		if (Radius < PullNear || Radius > PullFar)
			return false;
		const float Round = Bearing < 0.f ? Bearing + 360.f : Bearing;
		return bUpper ? Round > UpperPullFrom && Round < UpperPullTo : Round > LowerPullFrom && Round < LowerPullTo;
	}

	FVector PullSpot(bool bUpper, float Height)
	{
		return bUpper ? Polar(UpperPull, UpperPullRadius, Height) : Polar(LowerPull, RingRadius, Height);
	}

	// Around the crane's base, never through it: a point ahead on the ring toward Goal, or Goal itself once it is close. Chasing a point
	// RingStep ahead cuts the circle by its cosine; RingLead gives that back.
	FVector RingWay(FVector Offset, FVector Goal)
	{
		const float Here = BearingOf(Offset);
		const float Turn = FMath::FindDeltaAngleDegrees(Here, BearingOf(Goal));
		if (FMath::Abs(Turn) <= RingStep)
			return Goal;
		return Polar(Here + FMath::Clamp(Turn, -RingStep, RingStep), RingRadius * RingLead, Offset.Z);
	}

	float RingLeft(FVector Offset, FVector Goal)
	{
		const float Turn = FMath::FindDeltaAngleDegrees(BearingOf(Offset), BearingOf(Goal));
		if (FMath::Abs(Turn) <= RingStep)
			return FVector(Goal.X - Offset.X, Goal.Y - Offset.Y, 0.f).Size();
		return FMath::DegreesToRadians(FMath::Abs(Turn)) * RingRadius + FMath::Abs(Goal.Size2D() - RingRadius);
	}

	EItoCraneWall WallAt(FVector Offset, bool bOnCrane)
	{
		if (bOnCrane)
			return EItoCraneWall::Crane;
		if (Offset.Size2D() < WallNear || Offset.Size2D() > WallFar)
			return EItoCraneWall::None;
		if (FMath::Abs(BearingOf(Offset) - BalconyBearing) < WallSpread)
			return EItoCraneWall::Tower;
		return FMath::Abs(BearingOf(Offset) - RoofBearing) < WallSpread ? EItoCraneWall::House : EItoCraneWall::None;
	}

	EItoCraneWall NextWall(EItoCraneWall Wall, float Value)
	{
		if (Wall != EItoCraneWall::Crane)
			return EItoCraneWall::Crane;
		return Value > 0.f ? EItoCraneWall::Tower : EItoCraneWall::House;
	}

	// From the balcony Cody rides the wall to the house; it leaves it only there.
	bool JumpsOffWall(EItoCraneWall Wall, EItoCraneStand Stand, bool bUpperPlaced, bool bLowerPlaced)
	{
		if (Wall == EItoCraneWall::Tower)
			return bUpperPlaced;
		if (Wall == EItoCraneWall::House || Stand == EItoCraneStand::Balcony)
			return bLowerPlaced;
		return bUpperPlaced || bLowerPlaced;
	}

	// Behind the wall it heads for, so the stick keeps pressing into the wall until the slide starts.
	FVector WallGoal(EItoCraneWall Wall, float Value, float Height)
	{
		if (Wall == EItoCraneWall::Crane)
			return Polar(ArmBearing(Value), WallInside, Height);
		return SpotOf(Wall == EItoCraneWall::Tower ? EItoCraneStand::Balcony : EItoCraneStand::Roof, Value);
	}

	FVector TakeOff(EItoCraneStand Stand, float Value)
	{
		if (Stand == EItoCraneStand::Balcony)
			return Polar(BalconyBearing, BalconyEdge, SpotOf(Stand, Value).Z);
		if (Stand == EItoCraneStand::Roof)
			return Polar(RoofBearing, RoofEdge, SpotOf(Stand, Value).Z);
		return SpotOf(Stand, Value);
	}

	// Toward which wall a character in the air is flying; a slow one right after its floor jump goes by what it jumped from.
	EItoCraneWall FlightTo(FVector Offset, FVector Velocity, EItoCraneStand Stand, float Value)
	{
		const FVector Out = FVector(Offset.X, Offset.Y, 0.f).GetSafeNormal();
		const float Outward = Velocity.DotProduct(Out);
		if (FMath::Abs(Outward) < 100.f)
			return Stand == EItoCraneStand::Ground ? EItoCraneWall::Tower : EItoCraneWall::Crane;
		return Outward > 0.f ? NextWall(EItoCraneWall::Crane, Value) : EItoCraneWall::Crane;
	}

	EItoCraneStand NextStand(EItoCraneStand Stand)
	{
		if (Stand == EItoCraneStand::Balcony)
			return EItoCraneStand::Roof;
		if (Stand == EItoCraneStand::Roof)
			return EItoCraneStand::Arm;
		if (Stand == EItoCraneStand::Arm)
			return EItoCraneStand::Tower;
		if (Stand == EItoCraneStand::Tower || Stand == EItoCraneStand::Deck)
			return EItoCraneStand::Deck;
		return EItoCraneStand::Balcony;
	}

	// The spiral from the landing to the bell.
	const int TowerPoints = 11;

	FVector TowerPoint(int Index)
	{
		TArray<FVector> Way;
		Way.Add(FVector(2488.7f, 2362.5f, 4116.8f));
		Way.Add(FVector(3113.7f, 2809.5f, 4329.8f));
		Way.Add(FVector(3323.7f, 2318.5f, 4432.8f));
		Way.Add(FVector(3673.7f, 1703.5f, 4535.8f));
		Way.Add(FVector(4489.7f, 2313.5f, 4836.8f));
		Way.Add(FVector(5426.7f, 2822.5f, 5137.8f));
		Way.Add(FVector(5034.7f, 3869.5f, 5444.8f));
		Way.Add(FVector(4635.7f, 5009.5f, 5752.8f));
		Way.Add(FVector(3520.7f, 4601.5f, 6083.8f));
		Way.Add(FVector(2458.7f, 4135.5f, 6414.8f));
		Way.Add(FVector(3581.7f, 3661.5f, 6453.8f));
		return Way[Index];
	}

	FVector SecondBellSpot()
	{
		return FVector(4127.7f, 2652.5f, 6453.8f);
	}

	FString StandName(EItoCraneStand Stand)
	{
		if (Stand == EItoCraneStand::Ground)
			return "the ground";
		if (Stand == EItoCraneStand::Balcony)
			return "the tower's balcony";
		if (Stand == EItoCraneStand::Roof)
			return "the house's roof";
		if (Stand == EItoCraneStand::Arm)
			return "the crane's arm";
		if (Stand == EItoCraneStand::Tower)
			return "the tower's ramps";
		if (Stand == EItoCraneStand::Deck)
			return "the bell deck";
		return "another place";
	}

	FString WallName(EItoCraneWall Wall)
	{
		if (Wall == EItoCraneWall::Tower)
			return "the tower's wall";
		if (Wall == EItoCraneWall::Crane)
			return "the crane's hanging wall";
		if (Wall == EItoCraneWall::House)
			return "the house's wall";
		return "none";
	}

	// ------------------------------------------------------------------ live puzzle

	bool Resolve(UItoCraneState State)
	{
		if (System::IsValid(State.Crane) && System::IsValid(State.Pad) && System::IsValid(State.Bell) && State.Rotor != nullptr)
			return true;
		if (Time::GetRealTimeSeconds() - State.ResolvedAt < 3.f)
			return false;
		State.ResolvedAt = Time::GetRealTimeSeconds();
		State.Crane = Cast<AActor>(FindObject(nullptr, ItoMechanisms::PlacedPath(Package, "BP_SnowGlobe_Crane_2")));
		State.Pad = Cast<AMagnetBasePad>(FindObject(nullptr, ItoMechanisms::PlacedPath(Package, "BP_PerchAndBoostPlatform_2")));
		State.Bell = Cast<ATownBell>(FindObject(nullptr, ItoMechanisms::PlacedPath(Town, "TownBell_Crane")));
		if (!System::IsValid(State.Crane) || !System::IsValid(State.Pad) || !System::IsValid(State.Bell))
			return false;
		State.Rotor = USnowGlobeMagnetRotatingComponent::Get(State.Crane);
		State.Clapper = UMagnetGenericComponent::Get(State.Bell);
		return State.Rotor != nullptr && State.Clapper != nullptr;
	}

	bool IsEngaged()
	{
		UItoCraneState State = UItoCraneState::Get();
		return State != nullptr && State.bEngaged && System::IsValid(State.Crane);
	}

	bool IsComplete()
	{
		UItoCraneState State = UItoCraneState::Get();
		return State != nullptr && State.bComplete;
	}

	AActor ActiveCrane()
	{
		return IsEngaged() ? UItoCraneState::Get().Crane : nullptr;
	}

	// The climb's own recovery brings a companion Cody back to the last stand it reached, so no other rule judges its falls.
	bool CarriesClimber(AHazePlayerCharacter Player)
	{
		return IsEngaged() && Player.IsCody() && ItoSolo::IsCompanion(Player);
	}

	bool Pulls()
	{
		UItoCraneState State = UItoCraneState::Get();
		return IsEngaged() && Time::GetGameTimeSeconds() - State.PullAt < 0.3f;
	}

	FString PullReason()
	{
		UItoCraneState State = UItoCraneState::Get();
		return State != nullptr ? State.PullWhy : "";
	}

	FString Outcome()
	{
		UItoCraneState State = UItoCraneState::Get();
		return State != nullptr ? State.Outcome : "";
	}

	// From the balcony the wall carries Cody to the house, whichever way it still points.
	EItoCraneWall Heading(UItoCraneState State)
	{
		return State.bRiding && State.Wall == EItoCraneWall::Crane ? EItoCraneWall::House : NextWall(State.Wall, State.Rotor.Rotation.Value);
	}

	// A wall that still has to move must not run out under Cody: the original slide is as slow as the turn needs.
	bool HoldsOn(UItoCraneState State, bool bCompanion)
	{
		return State.Wall != EItoCraneWall::None && (bCompanion || (State.bRiding && !IsPlaced(State, false)));
	}

	bool IsPlaced(UItoCraneState State, bool bUpper)
	{
		const float Bound = bUpper ? State.Rotor.Rotation.UpperBound : State.Rotor.Rotation.LowerBound;
		return Placed(State.Rotor.Rotation.Value, State.Rotor.Rotation.Velocity, Bound);
	}

	FString Describe()
	{
		UItoCraneState State = UItoCraneState::Get();
		if (State == nullptr)
			return "none";
		const FString Last = "; last move: " + State.LastMove + "; last recovery: " + State.LastRecovery + "; last outcome: " + State.Outcome;
		if (!IsEngaged() || State.Rotor == nullptr)
			return "idle" + Last;
		AHazePlayerCharacter Cody = Game::GetCody();
		const float Value = State.Rotor.Rotation.Value;
		const bool bUpper = WantsUpper(State.Reached, State.bRiding);
		const FVector ToGoal = State.Goal - Cody.ActorLocation;
		FString Line = (State.Step.IsEmpty() ? "active" : State.Step) + "; reached " + StandName(State.Reached) + ", standing on " + StandName(State.Stand);
		Line += "; wall " + WallName(State.Wall) + ", next " + WallName(Heading(State)) + (State.bRiding ? ", riding" : "");
		Line += "; Cody's next point " + int(ToGoal.Size2D()) + " uu away and " + int(ToGoal.Z) + " uu up";
		Line += "; crane at " + int(Value) + " of " + int(State.Rotor.Rotation.LowerBound) + " (house).." + int(State.Rotor.Rotation.UpperBound) + " (tower), needed at the "
			+ (bUpper ? "tower" : "house") + ", in place " + ItoLog::YesNo(IsPlaced(State, bUpper));
		Line += "; magnet " + (State.Reached == EItoCraneStand::Arm ? "pad " + ItoLog::Describe(State.Pad) : (State.Reached == EItoCraneStand::Deck ? "bell "
			+ ItoLog::Describe(State.Bell) : "crane")) + ", May " + (Pulls() ? State.PullWhy : "does not pull by herself");
		return Line + "; tries from here " + State.Tries + "; chimed " + ItoLog::YesNo(State.Bell.bHasChimed) + Last;
	}
}
