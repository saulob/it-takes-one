import ItTakesOne.ItoLog;
import ItTakesOne.ItoVehicleAssist;
import ItTakesOne.ItoMountTrail;
import ItTakesOne.ItoFishPads;
import ItTakesOne.ItoFountain;

struct FItoPondStretch
{
	FString Point;
	FString Title;
	FString Advance;
};

class UItoFrogPondState : UObjectTickable
{
	float ShownAt = -100.f;
	FString Mounts = "";
	FString Ground = "";
	FString Step = "";
	FString Title = "";
	FString Plates = "";
	FString Recovery = "none";
	int Jumps = 0;
	int Recoveries = 0;
};

namespace UItoFrogPondState
{
	UItoFrogPondState Get()
	{
		return Cast<UItoFrogPondState>(Game::GetSingleton(UItoFrogPondState::StaticClass()));
	}
};

// Which puzzle of the frog pond is being played and what the two frogs do in it, for the debug HUD, the log and the F5 report.
namespace ItoFrogPond
{
	const float ShowEvery = 0.25f;
	const float ShownFor = 2.f;

	FItoPondStretch MakeStretch(FString Point, FString Title, FString Advance)
	{
		FItoPondStretch Stretch;
		Stretch.Point = Point;
		Stretch.Title = Title;
		Stretch.Advance = Advance;
		return Stretch;
	}

	// The level's own progress points, in order, and what its script waits for to save the next one.
	TArray<FItoPondStretch> Stretches()
	{
		TArray<FItoPondStretch> Out;
		Out.Add(MakeStretch("LilyPads", "Lily Pads", "ScaleProgressTrigger past the lily pads"));
		Out.Add(MakeStretch("Scale Puzzle", "Frog Scale", "SinkingPlatformsProgressTrigger, up from the raised side of the scale"));
		Out.Add(MakeStretch("Sinking Puzzle", "Sinking Platforms", "FroggerProgressTrigger past the last sinking platform"));
		Out.Add(MakeStretch("Frogger", "Frogger", "FishFountainProgressTrigger past the third stream"));
		Out.Add(MakeStretch("Fish Fountain Puzzle", "Fish Fountains", "the plates pressed in turn, then MainFountainProgressTrigger at the frog stand"));
		Out.Add(MakeStretch("Main Fountain Puzzle", "Main Fountain", "Cody up over the raised plates, then TopMainFountainProgressTrigger"));
		Out.Add(MakeStretch("Top of Main Fountain", "Fountain Bulb", "the infected bulb held and cut together"));
		Out.Add(MakeStretch("GrindSection", "Vine Grind", "GreenHouseWindowProgressTrigger past the vines"));
		Out.Add(MakeStretch("Greenhouse Window Puzzle", "Greenhouse Window", "both window handles held together"));
		return Out;
	}

	FItoPondStretch Current()
	{
		FItoPondStretch Found = MakeStretch("Intro", "Frogs", "LilypadProgressTrigger_3 with both on their frogs");
		const FString Point = Progress::DebugGetActiveProgressPoint();
		const FString Wanted = ItoFishPads::IsRunning() ? "Fish Fountain Puzzle" : Point;
		for (const FItoPondStretch& Stretch : Stretches())
		{
			if (Wanted.Contains(Stretch.Point))
				Found = Stretch;
		}
		return Found;
	}

	bool IsFrog(AActor Actor)
	{
		return Actor != nullptr && Actor.Name.ToString().Contains("JumpingFrog");
	}

	FString PuzzleName()
	{
		const FItoPondStretch Stretch = Current();
		return "Frog Pond: " + Stretch.Title;
	}

	void Jumped()
	{
		UItoFrogPondState State = UItoFrogPondState::Get();
		State.Jumps += 1;
		ItoVehicleAssist::Count("jump");
	}

	void Recovered(FString Why, FVector At)
	{
		UItoFrogPondState State = UItoFrogPondState::Get();
		State.Recoveries += 1;
		State.Recovery = Why + " at " + ItoLog::Location(At);
		ItoVehicleAssist::Count("recovery");
		ItoLog::Info("Garden", "the companion's frog: " + State.Recovery);
	}

	// Called every tick of a ride; the texts are renewed a few times a second.
	void Show(FString Mounts, FString Ground)
	{
		UItoFrogPondState State = UItoFrogPondState::Get();
		const float Now = Time::GetGameTimeSeconds();
		if (State == nullptr || Now - State.ShownAt < ShowEvery)
			return;
		State.ShownAt = Now;
		State.Mounts = Mounts;
		State.Ground = Ground;
		const FItoPondStretch Stretch = Current();
		if (State.Title != Stretch.Title)
		{
			State.Title = Stretch.Title;
			ItoLog::Info("Garden", "frog pond: " + Stretch.Title + "; it advances with " + Stretch.Advance);
		}
		const bool bPads = ItoFishPads::IsRunning();
		if (bPads && State.Step != UItoFishPadsState::Get().Step)
			ItoLog::Info("Garden", ItoFishPads::Describe());
		const FString Plates = ItoFountain::Describe();
		if (!Plates.IsEmpty() && State.Plates != Plates)
			ItoLog::Info("Garden", "main fountain: " + Plates);
		State.Plates = Plates;
		State.Step = bPads ? UItoFishPadsState::Get().Step : UItoMountTrailState::Get().Step;
		ItoVehicleAssist::Set(ItoVehicleAssist::Vehicle, PuzzleName());
		ItoVehicleAssist::Set(ItoVehicleAssist::Pilot, Mounts);
		ItoVehicleAssist::Set(ItoVehicleAssist::Autopilot, State.Step);
		ItoVehicleAssist::Set(ItoVehicleAssist::Obstacle, Ground);
		FString Target = "" + ItoMountTrail::StepsLeft() + " steps of the human's way";
		if (bPads)
			Target = ItoFishPads::Plates();
		else if (!Plates.IsEmpty())
			Target = Plates;
		ItoVehicleAssist::Set(ItoVehicleAssist::Target, Target);
		ItoVehicleAssist::Set(ItoVehicleAssist::Objective, Stretch.Advance);
	}

	FString Describe()
	{
		UItoFrogPondState State = UItoFrogPondState::Get();
		if (State == nullptr || Time::GetGameTimeSeconds() - State.ShownAt > ShownFor)
			return "";
		const FItoPondStretch Stretch = Current();
		return PuzzleName() + "; " + State.Mounts + "; companion: " + State.Step + "; " + State.Ground + "; jumps " + State.Jumps + ", recoveries " + State.Recoveries
			+ ", last recovery: " + State.Recovery + "; advances with " + Stretch.Advance;
	}
}
