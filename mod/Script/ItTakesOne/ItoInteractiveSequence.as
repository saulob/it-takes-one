import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;

class UItoInteractiveState : UObjectTickable
{
	AHazeLevelSequenceActor Sequence;
	float PostedAt = -100.f;
	float FallAt = -100.f;
	FString Purpose = "";
	AHazeLevelSequenceActor Solo;
	AHazePlayerCharacter Star;
	float SoloAt = -100.f;
};

namespace UItoInteractiveState
{
	UItoInteractiveState Get()
	{
		return Cast<UItoInteractiveState>(Game::GetSingleton(UItoInteractiveState::StaticClass()));
	}
};

// A level sequence the players scrub themselves is gameplay although the game marks its characters as controlled by a cutscene.
// The actor that scrubs it posts it every tick; any other sequence stays a real cutscene.
namespace ItoInteractiveSequence
{
	const float PostLapse = 0.25f;

	float Now()
	{
		return Time::GetGameTimeSeconds();
	}

	void PostPlayable(AHazeLevelSequenceActor Sequence, FString Purpose)
	{
		UItoInteractiveState State = UItoInteractiveState::Get();
		if (State == nullptr || Sequence == nullptr || !ItoSolo::IsSessionActive())
			return;
		if (State.Sequence != Sequence || !IsPosted())
			ItoLog::Info("Sequence", Sequence.Name.ToString() + " is interactive (" + Purpose + "): switching characters and companion tasks stay available");
		State.Sequence = Sequence;
		State.Purpose = Purpose;
		State.PostedAt = Now();
	}

	bool IsPosted()
	{
		UItoInteractiveState State = UItoInteractiveState::Get();
		return State != nullptr && System::IsValid(State.Sequence) && Now() - State.PostedAt <= PostLapse;
	}

	bool IsInside(AHazePlayerCharacter Player)
	{
		return IsPosted() && Player != nullptr && Player.GetActiveLevelSequenceActor() == UItoInteractiveState::Get().Sequence;
	}

	// Inside the posted sequence, or free while the other character plays it.
	bool IsPlayable(AHazePlayerCharacter Player)
	{
		if (!IsPosted() || Player == nullptr)
			return false;
		return IsInside(Player) || (Player.GetActiveLevelSequenceActor() == nullptr && !Player.bIsControlledByCutscene);
	}

	// With both characters inside, the sequence frames the whole screen itself.
	bool FramesBoth()
	{
		return IsInside(Game::GetMay()) && IsInside(Game::GetCody());
	}

	// A gameplay sequence that animates only its star although the game lists both characters in it.
	void PostSolo(AHazeLevelSequenceActor Sequence, AHazePlayerCharacter Star)
	{
		UItoInteractiveState State = UItoInteractiveState::Get();
		if (State == nullptr || Sequence == nullptr || !ItoSolo::IsSessionActive())
			return;
		State.Solo = Sequence;
		State.Star = Star;
		State.SoloAt = Now();
	}

	bool IsInSolo(AHazePlayerCharacter Player)
	{
		UItoInteractiveState State = UItoInteractiveState::Get();
		if (State == nullptr || Player == nullptr || !System::IsValid(State.Solo) || Now() - State.SoloAt > PostLapse)
			return false;
		return Player.GetActiveLevelSequenceActor() == State.Solo;
	}

	bool LeavesFree(AHazePlayerCharacter Player)
	{
		return IsInSolo(Player) && !Player.bIsControlledByCutscene && Player != UItoInteractiveState::Get().Star;
	}

	void PostScriptedFall()
	{
		UItoInteractiveState State = UItoInteractiveState::Get();
		if (State != nullptr)
			State.FallAt = Now();
	}

	bool IsScriptedFall()
	{
		UItoInteractiveState State = UItoInteractiveState::Get();
		return State != nullptr && Now() - State.FallAt <= PostLapse;
	}

	FString Describe()
	{
		if (IsScriptedFall())
			return "scripted free fall";
		if (!IsPosted())
			return "none";
		UItoInteractiveState State = UItoInteractiveState::Get();
		return State.Sequence.Name.ToString() + " (" + State.Purpose + "), May " + (IsInside(Game::GetMay()) ? "inside" : "free")
			+ ", Cody " + (IsInside(Game::GetCody()) ? "inside" : "free");
	}
}
