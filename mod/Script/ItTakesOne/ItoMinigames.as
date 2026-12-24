import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;

// Minigame components register themselves and their entry volumes at BeginPlay, so a separate start interaction can be
// recognised by its area without importing the minigame component (it imports the double interaction).
class UItoMinigameRegistry : UObjectTickable
{
	TArray<UActorComponent> Components;
	TArray<UActorComponent> AreaOwners;
	TArray<AVolume> Areas;
	UActorComponent Active;
	float ActiveSince = -1.f;
	FString LastEnded = "";
};

namespace UItoMinigameRegistry
{
	UItoMinigameRegistry Get()
	{
		return Cast<UItoMinigameRegistry>(Game::GetSingleton(UItoMinigameRegistry::StaticClass()));
	}
};

namespace ItoMinigames
{
	// A session the game never closed (a level unloaded mid-game) must not keep the companion parked.
	const float StaleSession = 1200.f;

	bool IsLive(UActorComponent Component)
	{
		return Component != nullptr && Component.Owner != nullptr && !Component.Owner.IsActorBeingDestroyed();
	}

	void Register(UActorComponent Component)
	{
		UItoMinigameRegistry Registry = UItoMinigameRegistry::Get();
		if (Registry == nullptr || Component == nullptr)
			return;
		for (int Index = Registry.Components.Num() - 1; Index >= 0; --Index)
		{
			if (!IsLive(Registry.Components[Index]))
				Registry.Components.RemoveAt(Index);
		}
		if (!Registry.Components.Contains(Component))
			Registry.Components.Add(Component);
	}

	void RegisterAreas(UActorComponent Component, TArray<AVolume> Volumes)
	{
		UItoMinigameRegistry Registry = UItoMinigameRegistry::Get();
		if (Registry == nullptr || Component == nullptr)
			return;
		for (int Index = Registry.Areas.Num() - 1; Index >= 0; --Index)
		{
			if (!IsLive(Registry.AreaOwners[Index]) || Registry.Areas[Index] == nullptr || Registry.AreaOwners[Index] == Component)
			{
				Registry.Areas.RemoveAt(Index);
				Registry.AreaOwners.RemoveAt(Index);
			}
		}
		for (AVolume Volume : Volumes)
		{
			if (Volume == nullptr)
				continue;
			Registry.Areas.Add(Volume);
			Registry.AreaOwners.Add(Component);
		}
	}

	// The minigame a start interaction belongs to: its own component, or the minigame whose entry area the human stands in.
	UActorComponent MinigameAt(AActor StartActor, AHazePlayerCharacter Human)
	{
		UItoMinigameRegistry Registry = UItoMinigameRegistry::Get();
		if (Registry == nullptr || StartActor == nullptr)
			return nullptr;
		for (UActorComponent Component : Registry.Components)
		{
			if (IsLive(Component) && Component.Owner == StartActor)
				return Component;
		}
		if (Human == nullptr)
			return nullptr;
		for (int Index = 0; Index < Registry.Areas.Num(); ++Index)
		{
			if (IsLive(Registry.AreaOwners[Index]) && Registry.Areas[Index] != nullptr && Registry.Areas[Index].IsOverlappingActor(Human))
				return Registry.AreaOwners[Index];
		}
		return nullptr;
	}

	void BeginSession(UActorComponent Minigame)
	{
		UItoMinigameRegistry Registry = UItoMinigameRegistry::Get();
		if (Registry == nullptr || Minigame == nullptr || !ItoSolo::IsSessionActive() || Registry.Active == Minigame)
			return;
		Registry.Active = Minigame;
		Registry.ActiveSince = Time::GetGameTimeSeconds();
		ItoLog::Info("Minigame", "entered " + ItoLog::Describe(Minigame.Owner) + ": the companion stays in place for its whole lifecycle"
			+ " (tutorial, play, result); Smart Follow and regroup wait");
	}

	void EndSession(UActorComponent Minigame, FString Why)
	{
		UItoMinigameRegistry Registry = UItoMinigameRegistry::Get();
		if (Registry == nullptr || Minigame == nullptr || Registry.Active != Minigame)
			return;
		Registry.Active = nullptr;
		Registry.ActiveSince = -1.f;
		Registry.LastEnded = ItoLog::Describe(Minigame.Owner) + ": " + Why;
		ItoLog::Info("Minigame", "left " + ItoLog::Describe(Minigame.Owner) + " (" + Why + "); Smart Follow resumes");
	}

	bool HoldsCompanion()
	{
		UItoMinigameRegistry Registry = UItoMinigameRegistry::Get();
		if (Registry == nullptr || Registry.Active == nullptr)
			return false;
		if (!IsLive(Registry.Active) || Time::GetGameTimeSeconds() - Registry.ActiveSince > StaleSession || !ItoSolo::IsSessionActive())
		{
			EndSession(Registry.Active, IsLive(Registry.Active) ? "no end seen for " + int(StaleSession) + " s" : "minigame gone");
			return false;
		}
		return true;
	}

	FString Describe()
	{
		UItoMinigameRegistry Registry = UItoMinigameRegistry::Get();
		if (Registry == nullptr)
			return "";
		if (HoldsCompanion())
			return "in " + ItoLog::Describe(Registry.Active.Owner) + " for " + int(Time::GetGameTimeSeconds() - Registry.ActiveSince) + " s";
		return Registry.LastEnded.IsEmpty() ? "" : "last: " + Registry.LastEnded;
	}
}
