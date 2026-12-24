import ItTakesOne.ItoBuildConfig;
import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;

class UItoCutsceneSkipState : UObjectTickable
{
	AHazeLevelSequenceActor HeldSequence;
	EHazePlayer MirroredPlayer = EHazePlayer::MAX;
	float HoldStartTime = 0.f;
	bool bStallReported = false;
};

namespace UItoCutsceneSkipState
{
	UItoCutsceneSkipState Get()
	{
		return Cast<UItoCutsceneSkipState>(Game::GetSingleton(UItoCutsceneSkipState::StaticClass()));
	}
};

// Co-op skips need both players' requests; setting the companion's request in the same frame
// as the human's keeps the hold time and the native skip, fade and event flow.
namespace ItoCutsceneSkip
{
	const float StallSeconds = 8.f;

	FString SkippableName(EHazeSkippableSetting Setting)
	{
		if (Setting == EHazeSkippableSetting::None)
			return "None";
		if (Setting == EHazeSkippableSetting::EntireSequence)
			return "EntireSequence";
		if (Setting == EHazeSkippableSetting::CloseToEnd)
			return "CloseToEnd";
		if (Setting == EHazeSkippableSetting::CloseToEndDeactivateCameras)
			return "CloseToEndDeactivateCameras";
		if (Setting == EHazeSkippableSetting::ToPosition)
			return "ToPosition";
		return "Other";
	}

	FString Describe(AHazeLevelSequenceActor Sequence)
	{
		if (Sequence == nullptr)
			return "<none>";
		return ItoLog::Describe(Sequence) + " skippable=" + SkippableName(Sequence.SkippableSetting)
			+ " cutscene=" + (Sequence.bIsCutscene ? "yes" : "no") + " duration=" + Sequence.GetDurationAsSeconds();
	}

	bool ShouldMirror(EHazePlayer Human)
	{
		return CVar_ItoCutsceneSkip.GetInt() != 0 && ItoSolo::IsSessionActive() && Human != EHazePlayer::MAX && ItoLobby::Opposite(Human) != EHazePlayer::MAX;
	}

	void RecordHold(AHazeLevelSequenceActor Sequence, EHazePlayer Companion, bool bWantsToSkip)
	{
		UItoCutsceneSkipState State = UItoCutsceneSkipState::Get();
		if (State == nullptr)
			return;
		State.HeldSequence = bWantsToSkip ? Sequence : nullptr;
		State.MirroredPlayer = bWantsToSkip ? Companion : EHazePlayer::MAX;
		State.HoldStartTime = Time::GetRealTimeSeconds();
		State.bStallReported = false;
	}

	// Called with the exact arguments the original code just applied for the human.
	void MirrorForCompanion(AHazeLevelSequenceActor Sequence, EHazePlayer Human, bool bWantsToSkip, bool bNetFunction)
	{
		if (Sequence == nullptr)
			return;
		ItoLog::Info("CutsceneSkip", (bWantsToSkip ? "skip requested by " : "skip released by ") + (Human == EHazePlayer::May ? "May" : "Cody")
			+ " on " + Describe(Sequence));
		if (!ShouldMirror(Human))
			return;

		const EHazePlayer Companion = ItoLobby::Opposite(Human);
		if (bNetFunction)
			Sequence.NetSetPlayerWantsToSkipSequence(Companion, bWantsToSkip);
		else
			Sequence.SetPlayerWantsToSkipSequence(Companion, bWantsToSkip);
		RecordHold(Sequence, Companion, bWantsToSkip);
		ItoLog::Info("CutsceneSkip", bWantsToSkip ? "solo confirmation: companion confirmation follows the human hold" : "solo confirmation withdrawn with the human release");
	}

	void OnPlayerHold(AHazePlayerCharacter Player, AHazeLevelSequenceActor Sequence, bool bWantsToSkip)
	{
		if (Player == nullptr)
			return;
		if (ItoSolo::IsSessionActive() && !ItoSolo::IsHuman(Player))
		{
			ItoLog::Warning("CutsceneSkip", "skip input came from the companion " + ItoLog::PlayerName(Player) + "; not mirrored");
			return;
		}
		MirrorForCompanion(Sequence, Player.Player, bWantsToSkip, false);
	}

	void CheckStall(AHazeLevelSequenceActor ActiveSequence)
	{
		UItoCutsceneSkipState State = UItoCutsceneSkipState::Get();
		if (State == nullptr || State.HeldSequence == nullptr || State.bStallReported)
			return;
		if (ActiveSequence != State.HeldSequence)
		{
			State.HeldSequence = nullptr;
			return;
		}
		if (Time::GetRealTimeSeconds() - State.HoldStartTime < StallSeconds)
			return;
		State.bStallReported = true;
		ItoLog::Warning("CutsceneSkip", "skip held for " + int(StallSeconds) + " s without the sequence ending; possible blocker on "
			+ Describe(ActiveSequence) + " (time remaining " + ActiveSequence.GetTimeRemaining() + ")");
	}
}
