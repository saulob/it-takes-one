import ItTakesOne.ItoLog;
import ItTakesOne.ItoMechanisms;
import ItTakesOne.ItoMagnetCoop;
import Vino.LevelSpecific.Snowglobe.SnowGlobeForestSawTree;

enum EItoSawTurn
{
	Wait,
	Pull,
	LetGo
}

class UItoSawState : UObjectTickable
{
	ASnowGlobeForestSawTree Tree;
	float ResolvedAt = -100.f;
	bool bEngaged = false;
	bool bDismissed = false;
	bool bFallback = false;
	bool bAssisted = false;
	float HumanStroke = 0.f;
	int Pulls = 0;
	FString Step = "";
	FString LastMove = "none";
	FString Outcome = "none";
};

namespace UItoSawState
{
	UItoSawState Get()
	{
		return Cast<UItoSawState>(Game::GetSingleton(UItoSawState::StaticClass()));
	}
};

// The two-handed saw of the forest: each character draws it to its own side with the pole that attracts it, in turns, because two
// pulls at once cancel out. A human whose companion cannot take its side keeps the solo return stroke of the TimberSaw patch.
namespace ItoSaw
{
	const FString Package = "/Game/Maps/SnowGlobe/Forest/SnowGlobe_Forest_BP";
	const float EndSlack = 8.f;
	const float WeakStroke = 0.3f;
	const float ShortestPull = 0.6f;
	const float SawLine = -60.f;
	const float PastLine = 120.f;
	const float OpenSide = 1000.f;

	// ------------------------------------------------------------------ rules

	// The way a held magnet pushes the saw: opposite poles draw it to the character, equal ones push it away.
	float Stroke(FVector ToPlayer, FVector Forward, bool bOpposite)
	{
		const float Along = ToPlayer.GetSafeNormal().DotProduct(Forward);
		return bOpposite ? Along : -Along;
	}

	bool HasRoom(float Mine, float Value, float Low, float High)
	{
		return Mine > 0.f ? High - Value > EndSlack : Value - Low > EndSlack;
	}

	bool Answers(float Mine, float Human)
	{
		return FMath::Abs(Mine) > WeakStroke && Mine * Human < 0.f;
	}

	EItoSawTurn TurnFor(bool bCut, bool bHumanPulls, bool bHolds, bool bAtSide, float Mine, float Human, bool bRoom, float HeldFor)
	{
		if (bCut || bHumanPulls)
			return bHolds ? EItoSawTurn::LetGo : EItoSawTurn::Wait;
		if (bHolds)
			return !bRoom && HeldFor > ShortestPull ? EItoSawTurn::LetGo : EItoSawTurn::Pull;
		return bAtSide && bRoom && Answers(Mine, Human) ? EItoSawTurn::Pull : EItoSawTurn::Wait;
	}

	// Where each character stood in the original puzzle, as an offset from the tree.
	FVector SideSpot(bool bMaySide)
	{
		return bMaySide ? FVector(395.9f, 657.5f, -60.f) : FVector(672.9f, -775.5f, -28.f);
	}

	// Its own side, unless the human draws the saw from there.
	bool TakesMaySide(bool bMay, FVector Forward, float HumanStroke)
	{
		const float Own = Stroke(SideSpot(bMay), Forward, true);
		return Own * HumanStroke > 0.f ? !bMay : bMay;
	}

	// Around the saw on its open side, never over the blade.
	FVector WayTo(FVector Offset, FVector Goal)
	{
		const float Side = Goal.Y > SawLine ? 1.f : -1.f;
		if ((Offset.Y - SawLine) * Side > 0.f)
			return Goal;
		return FVector(OpenSide, SawLine + Side * PastLine, Goal.Z);
	}

	// ------------------------------------------------------------------ live puzzle

	bool Resolve(UItoSawState State)
	{
		if (System::IsValid(State.Tree))
			return true;
		if (Time::GetRealTimeSeconds() - State.ResolvedAt < 3.f)
			return false;
		State.ResolvedAt = Time::GetRealTimeSeconds();
		State.Tree = Cast<ASnowGlobeForestSawTree>(FindObject(nullptr, ItoMechanisms::PlacedPath(Package, "BP_SnowGlobeForestSawTree_2")));
		return System::IsValid(State.Tree);
	}

	float StrokeOf(UMagnetGenericComponent Magnet, AHazePlayerCharacter Player)
	{
		UMagneticPlayerComponent Mine = UMagneticPlayerComponent::Get(Player);
		if (Mine == nullptr)
			return 0.f;
		return Stroke(Mine.WorldLocation - Magnet.WorldLocation, Magnet.ForwardVector, Magnet.HasOppositePolarity(Mine));
	}

	UMagnetGenericComponent HeldBy(ASnowGlobeForestSawTree Tree, AHazePlayerCharacter Player)
	{
		if (Tree.RedMagnet.IsInfluencedBy(Player))
			return Tree.RedMagnet;
		return Tree.BlueMagnet.IsInfluencedBy(Player) ? Tree.BlueMagnet : nullptr;
	}

	// The magnet that answers the human's stroke best from where the companion stands; none when neither does.
	UMagnetGenericComponent MagnetFor(ASnowGlobeForestSawTree Tree, AHazePlayerCharacter Player, float HumanStroke)
	{
		const bool bRed = ItoMagnetCoop::Accepts(Tree.RedMagnet, Player) && ItoMagnetCoop::Reaches(Tree.RedMagnet, Player) && Answers(StrokeOf(Tree.RedMagnet, Player), HumanStroke);
		const bool bBlue = ItoMagnetCoop::Accepts(Tree.BlueMagnet, Player) && ItoMagnetCoop::Reaches(Tree.BlueMagnet, Player) && Answers(StrokeOf(Tree.BlueMagnet, Player), HumanStroke);
		if (bRed && bBlue)
			return FMath::Abs(StrokeOf(Tree.RedMagnet, Player)) >= FMath::Abs(StrokeOf(Tree.BlueMagnet, Player)) ? Tree.RedMagnet : Tree.BlueMagnet;
		if (bRed)
			return Tree.RedMagnet;
		return bBlue ? Tree.BlueMagnet : nullptr;
	}

	FString Describe()
	{
		UItoSawState State = UItoSawState::Get();
		if (State == nullptr)
			return "none";
		const FString Last = "; companion pulls " + State.Pulls + "; last move: " + State.LastMove + "; last outcome: " + State.Outcome;
		if (!System::IsValid(State.Tree))
			return "not loaded" + Last;
		const FString Work = State.bEngaged ? (State.Step.IsEmpty() ? "active" : State.Step) : (State.bFallback ? "solo fallback" : "idle");
		return Work + "; saw at " + int(State.Tree.SawPosition.Value) + " of " + int(State.Tree.SawPosition.LowerBound) + ".." + int(State.Tree.SawPosition.UpperBound)
			+ ", cut " + int(State.Tree.SawTotalDisplacement) + " of " + int(State.Tree.CuttingDisplacementGoal) + ", fallen " + ItoLog::YesNo(State.Tree.bTreeIsCut)
			+ "; human's last stroke " + (State.HumanStroke == 0.f ? "none" : (State.HumanStroke > 0.f ? "up" : "down")) + Last;
	}
}
