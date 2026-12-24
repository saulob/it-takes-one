import ItTakesOne.ItoSolo;
import ItTakesOne.ItoLog;
import Cake.LevelSpecific.Garden.Vine.VineImpactComponent;
import Cake.LevelSpecific.Garden.Sickle.Enemy.SickleCuttableComponent;

enum EItoGardenTool
{
	None,
	Hose,
	Vine,
	Whip,
	Blade
}

class UItoGardenAimState : UObjectTickable
{
	EItoGardenTool Tool = EItoGardenTool::None;
	USceneComponent Part;
	FVector Point;
	bool bFire = false;
	float At = -100.f;
};

namespace UItoGardenAimState
{
	UItoGardenAimState Get()
	{
		return Cast<UItoGardenAimState>(Game::GetSingleton(UItoGardenAimState::StaticClass()));
	}
};

// What the companion aims its original hose, vine or sickle at: it has no camera of its own to point. Not refreshed, it lapses.
namespace ItoGardenAim
{
	const float Freshness = 0.3f;
	const float ChestHeight = 90.f;

	void Aim(EItoGardenTool Tool, USceneComponent Part, FVector Point, bool bFire)
	{
		UItoGardenAimState State = UItoGardenAimState::Get();
		if (State == nullptr)
			return;
		State.Tool = Tool;
		State.Part = Part;
		State.Point = Point;
		State.bFire = bFire;
		State.At = Time::GetRealTimeSeconds();
	}

	void Lower()
	{
		UItoGardenAimState State = UItoGardenAimState::Get();
		if (State == nullptr)
			return;
		State.Tool = EItoGardenTool::None;
		State.Part = nullptr;
		State.bFire = false;
	}

	bool Uses(AHazePlayerCharacter Player, EItoGardenTool Tool)
	{
		UItoGardenAimState State = UItoGardenAimState::Get();
		return State != nullptr && State.Tool == Tool && Time::GetRealTimeSeconds() - State.At < Freshness && ItoSolo::IsCompanion(Player);
	}

	bool WaterPoint(AHazePlayerCharacter Player, FVector& OutPoint)
	{
		if (!Uses(Player, EItoGardenTool::Hose))
			return false;
		OutPoint = UItoGardenAimState::Get().Point;
		return true;
	}

	bool UsesVine(AHazePlayerCharacter Player)
	{
		return Uses(Player, EItoGardenTool::Vine) || Uses(Player, EItoGardenTool::Whip);
	}

	UVineImpactComponent VineTarget(AHazePlayerCharacter Player)
	{
		if (!UsesVine(Player))
			return nullptr;
		return Cast<UVineImpactComponent>(UItoGardenAimState::Get().Part);
	}

	// The fire press for the aimed part only: a whip never goes where a hold was wanted.
	bool FiresVine(AHazePlayerCharacter Player, UVineImpactComponent Aimed)
	{
		UVineImpactComponent Wanted = VineTarget(Player);
		return Wanted != nullptr && Wanted == Aimed && UItoGardenAimState::Get().bFire;
	}

	USickleCuttableComponent CutTarget(AHazePlayerCharacter Player)
	{
		if (!Uses(Player, EItoGardenTool::Blade))
			return nullptr;
		USickleCuttableComponent Target = Cast<USickleCuttableComponent>(UItoGardenAimState::Get().Part);
		if (Target == nullptr || Target.bOwnerIsDead)
			return nullptr;
		return Target;
	}

	FString Describe()
	{
		UItoGardenAimState State = UItoGardenAimState::Get();
		if (State == nullptr || State.Part == nullptr || State.Tool == EItoGardenTool::None || Time::GetRealTimeSeconds() - State.At > Freshness)
			return "";
		FString Action = "Cutting";
		if (State.Tool == EItoGardenTool::Hose)
			Action = "Watering";
		else if (State.Tool == EItoGardenTool::Vine)
			Action = "Holding Vine on";
		else if (State.Tool == EItoGardenTool::Whip)
			Action = "Whipping";
		return Action + " " + ItoLog::Describe(State.Part.Owner) + " at " + ItoLog::Location(State.Point);
	}

	FVector Chest(AHazePlayerCharacter Player)
	{
		return Player.ActorLocation + Player.MovementWorldUp * ChestHeight;
	}
}
