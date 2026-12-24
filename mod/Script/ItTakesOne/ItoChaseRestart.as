import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoContext;
import Vino.PlayerHealth.PlayerHealthStatics;
import Vino.PlayerHealth.PlayerHealthComponent;
import Vino.PlayerHealth.PlayerRespawnComponent;

class UItoChaseRestartState : UObjectTickable
{
	int Attempt = 0;
	int Requests = 0;
	int Restarts = 0;
	bool bDead = false;
	bool bRequested = false;
	bool bStartedByGame = false;
	bool bStuckReported = false;
	bool bSawGameOver = false;
	bool bFallback = false;
	bool bWithdrawn = false;
	float RequestedFor = 0.f;
	float LastTick = -100.f;
	float SilentFor = 0.f;
	FString Family = "GardenMoleChase";
	FString Phase = "idle";
	FString Reason = "";
	FString Victim = "";

	UPROPERTY()
	AHazeActor Chase;
};

namespace UItoChaseRestartState
{
	UItoChaseRestartState Get()
	{
		return Cast<UItoChaseRestartState>(Game::GetSingleton(UItoChaseRestartState::StaticClass()));
	}
};

// A chase only ends a death through the running partner's respawn point or a game over of both players. An invulnerable
// companion never dies and waits beside the dead human, so the human's death ends the way two deaths do: one original TriggerPlayersGameOver, which waits for
// the death effects and restarts from the latest save the level wrote.
namespace ItoChaseRestart
{
	const float RetryAfter = 4.f;
	const float StuckAfter = 30.f;
	const int MaxRequests = 2;
	const float ManagerSilent = 0.5f;
	const float StaleAfter = 5.f;
	const FString Loading = "loading screen";
	const FString MoleFamily = "GardenMoleChase";
	const FString MicrophoneFamily = "MicrophoneChase";

	// What the death transition has to wait for, or empty when the restart may be requested now.
	FString Blocker(AHazePlayerCharacter Human, UPlayerHealthComponent Health, UPlayerRespawnComponent Respawn)
	{
		if (Game::IsInLoadingScreen())
			return Loading;
		if (Human.bIsControlledByCutscene || Human.GetActiveLevelSequenceActor() != nullptr)
			return "a cutscene controls the human";
		if (Health.IsBeingForcedAlive())
			return "the human is being forced alive";
		if (Respawn.bIsRespawning)
			return "the human is already respawning";
		return "";
	}

	void ForgetAttempt(UItoChaseRestartState State)
	{
		State.bDead = false;
		State.bRequested = false;
		State.bStartedByGame = false;
		State.bStuckReported = false;
		State.bSawGameOver = false;
		State.bFallback = false;
		State.bWithdrawn = false;
		State.Requests = 0;
		State.RequestedFor = 0.f;
	}

	// One decision per frame. Only an observed game over (or the fallback restart) confirms: a human who is alive again without one
	// respawned alone, which is not a chase restart.
	FString Decide(UItoChaseRestartState State, bool bHumanDead, bool bGameOver, FString Waiting, float DeltaTime)
	{
		if (!bHumanDead)
		{
			const bool bRestarted = State.bSawGameOver || State.bFallback;
			const bool bUnanswered = State.bRequested && !bRestarted;
			if (State.bDead)
				ForgetAttempt(State);
			if (bRestarted)
			{
				State.Restarts += 1;
				State.Phase = "restarted";
				return "confirm";
			}
			if (bUnanswered)
			{
				State.Phase = "revived without a game over";
				return "revived";
			}
			return "";
		}
		if (!State.bDead)
		{
			State.bDead = true;
			State.Attempt += 1;
			State.Phase = "human dead";
		}
		if (bGameOver)
			State.bSawGameOver = true;
		if (State.bRequested)
		{
			if (!Waiting.IsEmpty() && ((!State.bSawGameOver && !State.bWithdrawn) || Waiting == Loading))
				return "";
			if (bGameOver && State.bWithdrawn)
				return "withdraw";
			State.RequestedFor += DeltaTime;
			if (State.bFallback)
			{
				if (State.RequestedFor < StuckAfter || State.bStuckReported)
					return "";
				State.bStuckReported = true;
				return "stuck";
			}
			if (!State.bWithdrawn && State.RequestedFor < (State.bSawGameOver ? StuckAfter : RetryAfter))
				return "";
			State.RequestedFor = 0.f;
			if (!State.bWithdrawn && !State.bSawGameOver && State.Requests < MaxRequests)
			{
				State.Requests += 1;
				return "retry";
			}
			if (!State.bWithdrawn)
			{
				State.bWithdrawn = true;
				State.Phase = "withdrawing the game over";
				return "withdraw";
			}
			State.bFallback = true;
			State.Phase = "restart from the latest save";
			return "fallback";
		}
		if (bGameOver && !State.bStartedByGame)
		{
			State.bStartedByGame = true;
			State.Phase = "game over started by the game";
			return "game";
		}
		if (State.bSawGameOver)
			return "";
		if (!Waiting.IsEmpty())
		{
			State.Phase = "waiting: " + Waiting;
			return "";
		}
		State.bRequested = true;
		State.Requests = 1;
		State.RequestedFor = 0.f;
		State.Phase = "restart requested";
		return "request";
	}

	// Another chase never inherits a request, an attempt or a count.
	void TakeFamily(UItoChaseRestartState State, AHazeActor Chase, FString Family)
	{
		State.Chase = Chase;
		if (State.Family == Family)
			return;
		ForgetAttempt(State);
		State.Family = Family;
		State.Attempt = 0;
		State.Restarts = 0;
		State.Phase = "idle";
		State.Reason = "";
	}

	void Register(AHazeActor Chase)
	{
		UItoChaseRestartState State = UItoChaseRestartState::Get();
		if (State != nullptr)
			TakeFamily(State, Chase, MoleFamily);
	}

	void Update(AHazeActor Chase, float DeltaTime)
	{
		UpdateFamily(Chase, MoleFamily, DeltaTime);
	}

	void UpdateFamily(AHazeActor Chase, FString Family, float DeltaTime)
	{
		UItoChaseRestartState State = UItoChaseRestartState::Get();
		if (State == nullptr)
			return;
		TakeFamily(State, Chase, Family);
		State.LastTick = Time::GetRealTimeSeconds();
		State.SilentFor = 0.f;
		AdvanceRestart(State, DeltaTime);
	}

	void WithdrawTrigger()
	{
		UPlayerRespawnComponent Trigger = UPlayerRespawnComponent::Get(Game::GetMay());
		Trigger.bManualGameOverTrigger = false;
	}

	bool SavedAtChasePoint(FString Family)
	{
		FHazeProgressPointRef ChapterPoint;
		FHazeProgressPointRef Point;
		return Save::GetContinueProgress(ChapterPoint, Point) && Point.Name.Contains(Family == MicrophoneFamily ? "MicrophoneChase_BP##MicrophoneChase" : "MoleTunnels_MoleChase");
	}

	// The chase was left (chapter select, next section) with a death open: a living human must not stay "pending" or meet its game over.
	void DropStaleAttempt(UItoChaseRestartState State, float DeltaTime)
	{
		if (!State.bDead || Game::IsInLoadingScreen())
			return;
		AHazePlayerCharacter Human = ItoSolo::GetHuman();
		if (Human == nullptr)
			return;
		UPlayerHealthComponent Health = UPlayerHealthComponent::Get(Human);
		State.SilentFor = Health == nullptr || Health.bIsDead ? 0.f : State.SilentFor + DeltaTime;
		if (State.SilentFor < StaleAfter)
			return;
		if (State.bRequested && !State.bSawGameOver)
			WithdrawTrigger();
		ForgetAttempt(State);
		State.SilentFor = 0.f;
		State.Phase = "left";
		ItoLog::Info("Chase", "the chase was left while its restart was open; the attempt is dropped");
	}

	// The level stops the manager's tick between the maze and the 2D section, where a death must still restart the chase.
	void WatchSilentManager(float DeltaTime)
	{
		UItoChaseRestartState State = UItoChaseRestartState::Get();
		if (State == nullptr || Time::GetRealTimeSeconds() - State.LastTick < ManagerSilent)
			return;
		if (!System::IsValid(State.Chase) || State.Chase.IsActorBeingDestroyed() || !SavedAtChasePoint(State.Family))
		{
			DropStaleAttempt(State, DeltaTime);
			return;
		}
		AdvanceRestart(State, DeltaTime);
	}

	void AdvanceRestart(UItoChaseRestartState State, float DeltaTime)
	{
		if (!ItoSolo::ShouldAdapt(State.Chase, State.Family))
			return;
		AHazePlayerCharacter Human = ItoSolo::GetHuman();
		if (Human == nullptr)
			return;
		UPlayerHealthComponent Health = UPlayerHealthComponent::Get(Human);
		UPlayerRespawnComponent Respawn = UPlayerRespawnComponent::Get(Human);
		if (Health == nullptr || Respawn == nullptr)
			return;
		const FString Action = Decide(State, Health.bIsDead, Respawn.bIsGameOver, Blocker(Human, Health, Respawn), DeltaTime);
		if (Action.IsEmpty())
			return;
		const FString Prefix = "attempt " + State.Attempt;
		if (Action == "request" || Action == "retry")
		{
			State.Victim = ItoLog::PlayerName(Human);
			State.Reason = "the human died in the chase while the invulnerable companion lives";
			TriggerPlayersGameOver();
			ItoLog::Info("Chase", Prefix + ": " + State.Victim + " died; original game over " + (Action == "retry" ? "requested again" : "requested"));
			ItoContext::NoteRecovery(State.Chase, "both players dead (original game over)", State.Reason, "original TriggerPlayersGameOver (" + Action + ")",
				"game over requested; the game restarts from its latest save");
		}
		else if (Action == "fallback")
		{
			ItoLog::Info("Chase", Prefix + ": the game over did not restart the chase; restarting from the latest save");
			ItoContext::NoteRecovery(State.Chase, "restart from the latest save", "the game did not honour the game over", "Save::RestartFromLatestSave",
				"the restart the original game over ends with");
			Save::RestartFromLatestSave();
		}
		else if (Action == "revived")
		{
			// A trigger left set would end the next, unrelated moment in a game over.
			WithdrawTrigger();
			ItoLog::Info("Chase", Prefix + ": " + ItoLog::PlayerName(Human) + " returned without a game over; the request is withdrawn");
		}
		else if (Action == "withdraw")
		{
			WithdrawTrigger();
			for (AHazePlayerCharacter Character : Game::GetPlayers())
			{
				UPlayerRespawnComponent Ending = UPlayerRespawnComponent::Get(Character);
				Ending.bIsGameOver = false;
			}
			ItoLog::Limited("chase:withdraw", 5.f, "Chase", Prefix + ": the game over is withdrawn before the restart from the latest save, so it cannot restart the chase again");
		}
		else if (Action == "game")
			ItoLog::Info("Chase", Prefix + ": the game started its own game over; no request");
		else if (Action == "confirm")
			ItoLog::Info("Chase", "restart confirmed: " + ItoLog::PlayerName(Human) + " is alive again after " + Prefix);
		else if (Action == "stuck")
			ItoLog::Info("Chase", Prefix + ": the chase has not restarted after the game over and the restart from save");
	}

	FString HeldBy()
	{
		UItoChaseRestartState State = UItoChaseRestartState::Get();
		if (State == nullptr || !State.bDead)
			return "nothing";
		if (State.bStuckReported)
			return "neither the game over nor the restart from the save was answered";
		return State.bRequested || State.bStartedByGame ? "the original restart in progress" : State.Phase;
	}

	bool ServesChase(FString Family)
	{
		UItoChaseRestartState State = UItoChaseRestartState::Get();
		return State != nullptr && State.Family == Family;
	}

	// True from the request until the human is alive again: nothing else may move, recall or switch the pair.
	bool Pending()
	{
		UItoChaseRestartState State = UItoChaseRestartState::Get();
		return State != nullptr && State.bDead && (State.bRequested || State.bStartedByGame);
	}

	FString Describe()
	{
		UItoChaseRestartState State = UItoChaseRestartState::Get();
		if (State == nullptr)
			return "not available";
		if (State.LastTick < 0.f && State.Chase == nullptr)
			return "";
		const bool bTicking = Time::GetRealTimeSeconds() - State.LastTick < 1.f;
		return "manager " + (bTicking ? "active" : "inactive") + "; phase " + State.Phase + "; attempt " + State.Attempt + "; restarts " + State.Restarts
			+ "; death " + (State.bDead ? State.Victim + " dead" : "none") + "; requested " + (State.bRequested ? "yes (" + State.Requests + ")" : "no")
			+ "; started by the game " + (State.bStartedByGame ? "yes" : "no") + "; reason " + (State.Reason.IsEmpty() ? "-" : State.Reason);
	}
}
