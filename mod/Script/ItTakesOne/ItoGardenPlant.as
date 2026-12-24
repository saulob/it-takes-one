import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoMechanisms;
import Cake.LevelSpecific.Garden.ControllablePlants.ControllablePlant;
import Cake.LevelSpecific.Garden.ControllablePlants.ControllablePlantsComponent;
import Cake.LevelSpecific.Garden.ControllablePlants.Soil.SubmersibleSoil;
import Cake.LevelSpecific.Garden.ControllablePlants.Beanstalk.Beanstalk;
import Cake.LevelSpecific.Garden.ControllablePlants.Beanstalk.BeanstalkLeafPair;
import Cake.LevelSpecific.Garden.ControllablePlants.Beanstalk.BeanstalkDeathVolume;
import Cake.LevelSpecific.Garden.LevelActors.WateringPlantActor;
import Vino.Movement.Components.MovementComponent;

enum EItoStalkStep
{
	Grow,
	Leaf,
	Wait,
	Rebuild,
	Exit
}

class UItoGardenPlantState : UObjectTickable
{
	TArray<ABeanstalkDeathVolume> Thorns;
	float ThornsAt = -100.f;
	AControllablePlant Leaving;
	float LeaveAt = -100.f;
	bool bRebuilding = false;
	float AwaySince = -1.f;
	float WorkedAt = -100.f;
	EItoStalkStep Step = EItoStalkStep::Grow;
	FString Why = "";
	int MayLeaf = -1;
	int Ahead = 0;
	int WayIndex = 0;
	FVector NextPoint;
};

namespace UItoGardenPlantState
{
	UItoGardenPlantState Get()
	{
		return Cast<UItoGardenPlantState>(Game::GetSingleton(UItoGardenPlantState::StaticClass()));
	}
};

// A plant Cody has turned into is spawned in the persistent map, so its soil, not its own name or package, tells which puzzle it is.
namespace ItoGardenPlant
{
	const FString Patch = "/Game/Maps/Garden/VegetablePatch/Garden_VegetablePatch_BP";
	const FString FirstSoil = "BP_SubmersibleSoil_Beanstalk3";
	const FString SecondSoil = "BP_SubmersibleSoil_Beanstalk4";
	const FString GateFlower = "BP_WaterableFlowerActivator_2";
	const FVector FirstPlaced = FVector(10963.f, 4529.f, 1452.f);

	const int LeafLimit = 3;
	const int LeavesAhead = 2;
	const float LeafScale = 0.6f;
	const float LeafScaleLate = 0.3f;
	const float LateGap = 1050.f;
	const float StartReach = 1150.f;
	const float RebuildAfter = 1.5f;
	const float PointReached = 250.f;
	const float LeaveLapse = 1.f;
	const float ProbeLength = 650.f;
	const float ProbeRadius = 80.f;
	const float ThornMargin = 150.f;
	const float EndSlack = 150.f;
	const float LeafBehind = 200.f;
	const float HookSide = 2500.f;

	// ------------------------------------------------------------------ rules

	// The way of the tip in the level's own coordinates. The first stalk makes two trips, one before and one after the gate opens.
	int WayCount(int Leg)
	{
		if (Leg == 0)
			return 4;
		return Leg == 1 ? 3 : 5;
	}

	FVector WayPoint(int Leg, int Index)
	{
		if (Leg == 0)
		{
			if (Index == 0)
				return FVector(9300.f, 5400.f, 1801.f);
			if (Index == 1)
				return FVector(8465.f, 5500.f, 1801.f);
			return Index == 2 ? FVector(7500.f, 5800.f, 1801.f) : FVector(6600.f, 6400.f, 1801.f);
		}
		if (Leg == 1)
		{
			if (Index == 0)
				return FVector(9850.f, 6600.f, 1801.f);
			return Index == 1 ? FVector(9600.f, 8440.f, 1801.f) : FVector(9800.f, 10800.f, 1801.f);
		}
		if (Index == 0)
			return FVector(7700.f, 14200.f, 1755.f);
		if (Index == 1)
			return FVector(6900.f, 14500.f, 1755.f);
		if (Index == 2)
			return FVector(5700.f, 14800.f, 1755.f);
		return Index == 3 ? FVector(4800.f, 15200.f, 1755.f) : FVector(3400.f, 15330.f, 1755.f);
	}

	FVector Landing(int Leg)
	{
		if (Leg == 0)
			return FVector(5500.f, 6800.f, 1540.f);
		return Leg == 1 ? FVector(10100.f, 12300.f, 1540.f) : FVector(2400.f, 15400.f, 2100.f);
	}

	bool OnLanding(int Leg, FVector Placed)
	{
		const FVector Offset = Placed - Landing(Leg);
		const float Reach = Leg == 1 ? 2100.f : 1750.f;
		return Offset.Size2D() < (Leg == 2 ? 1300.f : Reach) && FMath::Abs(Offset.Z) < 500.f;
	}

	// The trip the stalk still has to make for May, or -1.
	int LegFor(bool bFirst, bool bGateOpen, FVector May)
	{
		if (!bFirst)
			return OnLanding(2, May) || May.X < 2400.f ? -1 : 2;
		if (OnLanding(1, May) || May.Y > 11000.f)
			return -1;
		if (bGateOpen)
			return 1;
		return OnLanding(0, May) ? -1 : 0;
	}

	// The first point of the way the tip has not gone past; WayCount once it has passed them all.
	int NextIndex(int Leg, FVector Start, FVector Tip)
	{
		FVector From = Start;
		for (int Index = 0; Index < WayCount(Leg); ++Index)
		{
			const FVector Point = WayPoint(Leg, Index);
			FVector Along = Point - From;
			Along.Z = 0.f;
			FVector Left = Point - Tip;
			Left.Z = 0.f;
			if (Left.DotProduct(Along.GetSafeNormal()) > PointReached)
				return Index;
			From = Point;
		}
		return WayCount(Leg);
	}

	// A fourth pair takes the first one away: only once May stands on a later one.
	bool CanAdd(int Leaves, int MayLeaf, bool bStanding)
	{
		return Leaves < LeafLimit || (bStanding && MayLeaf > 0);
	}

	// On the second trip May waits at the hook past the wall: pairs before the gate would be out of her reach and use up the three.
	bool LaysHere(int Leg, int Index, int MayLeaf, float MayToSoil)
	{
		return Leg != 1 || Index >= 2 || MayLeaf >= 0 || MayToSoil < HookSide;
	}

	int AheadOf(int Leaves, int MayLeaf)
	{
		return Leaves - 1 - MayLeaf;
	}

	bool AcceptsLeaf(float Scale, float Gap)
	{
		return Scale >= LeafScale || (Gap > LateGap && Scale >= LeafScaleLate);
	}

	// Back on firm ground by the soil, out of reach of the nearest pair: the stalk goes back for her. On the second trip she swings to
	// them instead, and anywhere else going back would bring no pair closer.
	bool NeedsRebuild(int Leg, int MayLeaf, bool bGrounded, float ToNearest, float ToSoil, float Away)
	{
		return Leg != 1 && MayLeaf < 0 && bGrounded && ToNearest > StartReach && ToSoil + PointReached < ToNearest && Away > RebuildAfter;
	}

	EItoStalkStep StepFor(bool bCrossed, bool bRebuild, bool bRoom, bool bSpot, int Ahead, bool bCanAdd, bool bAtEnd)
	{
		if (bCrossed)
			return EItoStalkStep::Exit;
		if (bRebuild)
			return EItoStalkStep::Rebuild;
		if (bRoom && bSpot && bCanAdd && (Ahead < LeavesAhead || bAtEnd))
			return EItoStalkStep::Leaf;
		if (bAtEnd || Ahead >= LeavesAhead || (bRoom && !bCanAdd))
			return EItoStalkStep::Wait;
		return EItoStalkStep::Grow;
	}

	FString StepName(EItoStalkStep Step)
	{
		if (Step == EItoStalkStep::Leaf)
			return "Creating Leaves";
		if (Step == EItoStalkStep::Wait)
			return "Waiting for May";
		if (Step == EItoStalkStep::Rebuild)
			return "Going back for May";
		if (Step == EItoStalkStep::Exit)
			return "Leaving the Beanstalk";
		return "Growing Beanstalk";
	}

	// ------------------------------------------------------------------ live plant

	AControllablePlant PlantOf(AHazePlayerCharacter Player)
	{
		if (Player == nullptr)
			return nullptr;
		UControllablePlantsComponent Plants = UControllablePlantsComponent::Get(Player);
		if (Plants == nullptr || !System::IsValid(Plants.CurrentPlant))
			return nullptr;
		return Plants.CurrentPlant;
	}

	// A sneaky bush walks with its operator, so whoever it covers goes along instead of keeping a spot. By name: this module
	// stays out of the stealth scripts' import chain.
	bool IsSneakyBush(AHazePlayerCharacter Player)
	{
		return FormName(PlantOf(Player)) == "Sneaky Bush";
	}

	bool IsTransformed(AHazePlayerCharacter Player)
	{
		if (PlantOf(Player) != nullptr)
			return true;
		UControllablePlantsComponent Plants = Player != nullptr ? UControllablePlantsComponent::Get(Player) : nullptr;
		return Plants != nullptr && Plants.bEnterSoil;
	}

	// The soil behind a plant, a leaf or a part attached to one; the actor itself for anything else.
	AActor ContextOf(AActor Actor)
	{
		AActor Part = Actor;
		for (int Depth = 0; Part != nullptr && Depth < 4; ++Depth)
		{
			ABeanstalkLeafPair Leaf = Cast<ABeanstalkLeafPair>(Part);
			if (Leaf != nullptr && Leaf.Beanstalk != nullptr)
				Part = Leaf.Beanstalk;
			AControllablePlant Plant = Cast<AControllablePlant>(Part);
			if (Plant != nullptr)
				return Plant.ActivatingSoil != nullptr ? Plant.ActivatingSoil : Actor;
			Part = Part.GetAttachParentActor();
		}
		return Actor;
	}

	FString FormName(AControllablePlant Plant)
	{
		if (Plant == nullptr)
			return "";
		const FString Class = System::GetDisplayName(Plant.Class);
		if (Class.Contains("Beanstalk"))
			return "Beanstalk";
		if (Class.Contains("Dandelion"))
			return "Dandelion";
		if (Class.Contains("Turret") || Class.Contains("Cactus"))
			return "Cactus";
		if (Class.Contains("Sneaky"))
			return "Sneaky Bush";
		if (Class.Contains("Tomato"))
			return "Tomato";
		if (Class.Contains("Bouncy"))
			return "Bouncy Mushroom";
		if (Class.Contains("Seed"))
			return "Seed Sprayer";
		if (Class.Contains("Joy"))
			return "Joy";
		return "Plant";
	}

	// The mod's only way out of a plant: the operator of that plant answers it with the plant's own exit.
	void AskToLeave(AControllablePlant Plant)
	{
		UItoGardenPlantState State = UItoGardenPlantState::Get();
		if (State == nullptr || Plant == nullptr)
			return;
		State.Leaving = Plant;
		State.LeaveAt = Time::GetRealTimeSeconds();
		if (Cast<ABeanstalk>(Plant) == nullptr && Plant.CanExitPlant() && !Plant.IsDeactivating())
			Plant.ExitPlant();
	}

	bool IsAskedToLeave(AControllablePlant Plant)
	{
		UItoGardenPlantState State = UItoGardenPlantState::Get();
		return State != nullptr && Plant != nullptr && State.Leaving == Plant && Time::GetRealTimeSeconds() - State.LeaveAt < LeaveLapse;
	}

	// ------------------------------------------------------------------ beanstalk

	bool Frame(FVector& OutFrame)
	{
		return ItoMechanisms::FrameOf(Patch, FirstSoil, FirstPlaced, OutFrame);
	}

	bool IsGateOpen()
	{
		AWateringPlantActor Flower = Cast<AWateringPlantActor>(FindObject(nullptr, ItoMechanisms::PlacedPath(Patch, GateFlower)));
		return System::IsValid(Flower) && Flower.bIsFinished;
	}

	// The trip this soil's stalk is needed for now; -1 once May is across, or between the two trips.
	int LegOf(AActor Soil, AHazePlayerCharacter May)
	{
		FVector Shift;
		if (Soil == nullptr || May == nullptr || !Frame(Shift))
			return -1;
		const FString Name = Soil.Name.ToString();
		if (Name != FirstSoil && Name != SecondSoil)
			return -1;
		return LegFor(Name == FirstSoil, IsGateOpen(), May.ActorLocation - Shift);
	}

	// Before the gate opens May is across, and Cody stays by the soil for the second trip.
	bool WaitsForGate(AActor Soil, AHazePlayerCharacter May)
	{
		FVector Shift;
		return Soil != nullptr && Soil.Name.ToString() == FirstSoil && !IsGateOpen() && Frame(Shift) && OnLanding(0, May.ActorLocation - Shift);
	}

	bool IsUsable(ABeanstalkLeafPair Leaf)
	{
		return System::IsValid(Leaf) && !Leaf.bDespawn && !Leaf.SpawnLeafPairTimeLike.IsPlaying()
			&& FMath::Max(Leaf.LeftLeafTargetScale, Leaf.RightLeafTargetScale) > 0.2f;
	}

	ABeanstalkLeafPair LeafUnder(AHazePlayerCharacter Player)
	{
		UHazeMovementComponent Move = UHazeMovementComponent::Get(Player);
		if (Move == nullptr || !Move.IsGrounded())
			return nullptr;
		return Cast<ABeanstalkLeafPair>(Move.DownHit.Actor);
	}

	// Where the character is on the stalk: the pair under it, the last one it stood on while it is in the air, -1 on firm ground.
	int LeafIndex(ABeanstalk Stalk, AHazePlayerCharacter Player, int Last)
	{
		UHazeMovementComponent Move = UHazeMovementComponent::Get(Player);
		if (Move != nullptr && !Move.IsGrounded())
			return FMath::Min(Last, Stalk.LeafPairCollection.Num() - 1);
		ABeanstalkLeafPair Under = LeafUnder(Player);
		for (int Index = 0; Index < Stalk.LeafPairCollection.Num(); ++Index)
		{
			if (Stalk.LeafPairCollection[Index] == Under && Under != nullptr)
				return Index;
		}
		return -1;
	}

	bool InThorns(UItoGardenPlantState State, FVector Point)
	{
		if (Time::GetRealTimeSeconds() - State.ThornsAt > 10.f)
		{
			State.ThornsAt = Time::GetRealTimeSeconds();
			State.Thorns.Empty();
			TArray<AActor> Found;
			Gameplay::GetAllActorsOfClass(ABeanstalkDeathVolume::StaticClass(), Found);
			for (AActor Actor : Found)
				State.Thorns.Add(Cast<ABeanstalkDeathVolume>(Actor));
		}
		for (ABeanstalkDeathVolume Thorn : State.Thorns)
		{
			if (System::IsValid(Thorn) && Thorn.EncompassesPoint(Point, ThornMargin))
				return true;
		}
		return false;
	}

	bool IsClear(UItoGardenPlantState State, ABeanstalk Stalk, FVector Tip, FVector Direction, float Length)
	{
		if (InThorns(State, Tip + Direction * Length * 0.5f) || InThorns(State, Tip + Direction * Length))
			return false;
		TArray<AActor> Ignore;
		Ignore.Add(Stalk);
		Ignore.Add(Game::GetMay());
		Ignore.Add(Game::GetCody());
		for (ABeanstalkLeafPair Leaf : Stalk.LeafPairCollection)
			Ignore.Add(Leaf);
		FHitResult Hit;
		return !System::SphereTraceSingle(Tip + Direction * 100.f, Tip + Direction * Length, ProbeRadius, ETraceTypeQuery::Visibility, false, Ignore,
			EDrawDebugTrace::None, Hit, true) || !Hit.bBlockingHit;
	}

	// Toward the point, or the smallest turn away from it that clears the walls and the thorns ahead.
	FVector Heading(UItoGardenPlantState State, ABeanstalk Stalk, FVector Tip, FVector Goal)
	{
		FVector Direct = Goal - Tip;
		Direct.Z = 0.f;
		const float Length = FMath::Min(Direct.Size(), ProbeLength);
		Direct = Direct.GetSafeNormal();
		if (Length < 150.f)
			return Direct;
		for (int Turn = 0; Turn <= 3; ++Turn)
		{
			const FVector Left = Direct.RotateAngleAxis(Turn * -25.f, FVector::UpVector);
			if (IsClear(State, Stalk, Tip, Left, Length))
				return Left;
			const FVector Right = Direct.RotateAngleAxis(Turn * 25.f, FVector::UpVector);
			if (Turn > 0 && IsClear(State, Stalk, Tip, Right, Length))
				return Right;
		}
		return Direct;
	}

	float ToNearestLeaf(ABeanstalk Stalk, FVector From)
	{
		if (Stalk.LeafPairCollection.Num() == 0)
			return Stalk.HeadRotationNode.WorldLocation.Distance(From) - LeafBehind;
		float Best = 100000.f;
		for (ABeanstalkLeafPair Leaf : Stalk.LeafPairCollection)
		{
			if (System::IsValid(Leaf))
				Best = FMath::Min(Best, Leaf.ActorLocation.Distance(From));
		}
		return Best;
	}

	// What Cody's stick and triggers would do this frame; false leaves the plant to its original input.
	bool OperateStalk(AHazePlayerCharacter Cody, ABeanstalk Stalk, FVector& OutInput, float& OutGrowth, bool& bOutLeaf, bool& bOutExit)
	{
		OutInput = FVector::ZeroVector;
		OutGrowth = 0.f;
		bOutLeaf = false;
		bOutExit = false;
		UItoGardenPlantState State = UItoGardenPlantState::Get();
		AControllablePlant Plant = Stalk;
		if (State == nullptr || Plant == nullptr || Plant.ActivatingSoil == nullptr || !ItoSolo::IsCompanion(Cody))
			return false;
		AActor Soil = Plant.ActivatingSoil;
		const bool bAsked = IsAskedToLeave(Plant);
		if (!bAsked && !ItoCoopTask::CanAct(Soil))
			return false;
		AHazePlayerCharacter May = Cody.OtherPlayer;
		FVector Shift;
		if (!Frame(Shift))
			return false;
		UHazeMovementComponent MayMove = UHazeMovementComponent::Get(May);
		const float Now = Time::GetGameTimeSeconds();
		const bool bGrounded = MayMove != nullptr && MayMove.IsGrounded();
		const FVector Tip = Stalk.HeadRotationNode.WorldLocation;
		State.MayLeaf = LeafIndex(Stalk, May, State.MayLeaf);
		const int Leaves = Stalk.LeafPairCollection.Num();
		State.Ahead = AheadOf(Leaves, State.MayLeaf);
		State.Why = "";
		const int Leg = LegOf(Soil, May);
		if (Stalk.CurrentState == EBeanstalkState::Submerging)
		{
			State.Step = EItoStalkStep::Exit;
			OutGrowth = -1.f;
			return true;
		}
		const bool bCrossed = bGrounded && State.MayLeaf < 0 && (Leg < 0 || bAsked);
		if (bCrossed && Leg < 0)
			ItoCoopTask::Confirm(Soil, "May crossed and landed off the leaves");
		if (!bGrounded || State.MayLeaf >= 0)
			State.AwaySince = Now;
		const float ToNearest = ToNearestLeaf(Stalk, May.ActorLocation);
		if (State.bRebuilding)
			State.bRebuilding = State.MayLeaf < 0 && ToNearest > StartReach && Stalk.SplineLength > Stalk.StopDistance + 100.f;
		else
			State.bRebuilding = Leg >= 0 && NeedsRebuild(Leg, State.MayLeaf, bGrounded, ToNearest, Soil.ActorLocation.Distance(May.ActorLocation), Now - State.AwaySince)
				&& Stalk.SplineLength > Stalk.StopDistance + 300.f;

		int Index = 0;
		bool bAtEnd = true;
		if (Leg >= 0)
		{
			Index = NextIndex(Leg, Soil.ActorLocation - Shift, Tip - Shift);
			bAtEnd = Index >= WayCount(Leg) || Stalk.SplineLength > Stalk.BeanstalkMaxLength - EndSlack;
			State.NextPoint = WayPoint(Leg, FMath::Min(Index, WayCount(Leg) - 1)) + Shift;
		}
		State.WayIndex = Index;

		bool bSpot = false;
		const bool bRoom = Stalk.HasEnoughDistanceToSpawnLeafPair() && !Stalk.bIsStretching
			&& LaysHere(Leg, Index, State.MayLeaf, Soil.ActorLocation.Distance(May.ActorLocation));
		if (bRoom && !Stalk.IsLeafPairBlocked() && Leg >= 0)
		{
			float Left = 0.f;
			float Right = 0.f;
			if (Stalk.CanSpawnNewLeafPair(Left, Right))
				bSpot = AcceptsLeaf(FMath::Max(Left, Right), Stalk.SplineLength - Stalk.LastLeafPairDistance);
			if (!bSpot)
				State.Why = "no room for a leaf here";
		}
		const bool bCanAdd = CanAdd(Leaves, State.MayLeaf, bGrounded);
		// On the second trip May waits on the hook, so the pairs are laid along the whole way at once.
		const int Ahead = Leg == 1 && State.MayLeaf < 0 && !bAtEnd ? 0 : State.Ahead;
		State.Step = StepFor(bCrossed, State.bRebuilding, bRoom, bSpot, Ahead, bCanAdd, bAtEnd);
		if (State.Step == EItoStalkStep::Exit)
		{
			bOutExit = true;
			return true;
		}
		if (State.Step == EItoStalkStep::Rebuild)
		{
			State.Why = "May fell back, " + int(ToNearest) + " uu from the nearest leaf";
			OutGrowth = -Stalk.InputModifier;
			return true;
		}
		if (State.Step == EItoStalkStep::Leaf)
		{
			bOutLeaf = Now - State.WorkedAt > 0.5f;
			if (bOutLeaf)
				State.WorkedAt = Now;
			return true;
		}
		if (State.Step == EItoStalkStep::Wait || Leg < 0)
		{
			if (Leg < 0)
				State.Why = "May is across but not standing yet";
			return true;
		}
		const FVector Way = Heading(State, Stalk, Tip, State.NextPoint);
		const float Side = Way.DotProduct(Stalk.HeadRotationNode.RightVector);
		const float Forward = Way.DotProduct(Stalk.HeadRotationNode.ForwardVector);
		OutInput.X = Forward < 0.f ? (Side < 0.f ? -1.f : 1.f) : FMath::Clamp(Side * 3.f, -1.f, 1.f);
		OutGrowth = Stalk.InputModifier;
		return true;
	}

	FString Describe()
	{
		AControllablePlant Plant = PlantOf(Game::GetCody());
		if (Plant == nullptr)
			return "none";
		AHazePlayerCharacter Cody = Game::GetCody();
		FString Line = "Cody is the " + FormName(Plant) + " of " + ItoLog::Describe(ContextOf(Plant)) + "; operator "
			+ (ItoSolo::IsCompanion(Cody) ? "companion" : "human") + (IsAskedToLeave(Plant) ? "; asked to leave" : "");
		ABeanstalk Stalk = Cast<ABeanstalk>(Plant);
		UItoGardenPlantState State = UItoGardenPlantState::Get();
		if (Stalk == nullptr || State == nullptr)
			return Line;
		Line += "; tip " + ItoLog::Location(Stalk.HeadRotationNode.WorldLocation) + ", length " + int(Stalk.SplineLength) + " of " + int(Stalk.BeanstalkMaxLength)
			+ ", leaf pairs " + Stalk.LeafPairCollection.Num();
		if (ItoSolo::IsCompanion(Cody))
			Line += ", May on pair " + State.MayLeaf + ", " + State.Ahead + " ahead; " + StepName(State.Step) + (State.Why.IsEmpty() ? "" : " (" + State.Why + ")")
				+ "; next point " + ItoLog::Location(State.NextPoint) + "; done once May stands past the leaves";
		return Line;
	}
}
