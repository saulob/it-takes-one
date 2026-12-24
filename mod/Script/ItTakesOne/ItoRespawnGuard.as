import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoContext;
import Vino.PlayerHealth.PlayerHealthStatics;
import Vino.PlayerHealth.PlayerHealthComponent;
import Vino.PlayerHealth.PlayerRespawnComponent;

class UItoRespawnGuardState : UObjectTickable
{
	float HeldFor = 0.f;
	bool bTriggered = false;
};

namespace UItoRespawnGuardState
{
	UItoRespawnGuardState Get()
	{
		return Cast<UItoRespawnGuardState>(Game::GetSingleton(UItoRespawnGuardState::StaticClass()));
	}
};

// Rules that hold a dead player's respawn until the partner finishes the sequence or dies too never resolve with an
// invulnerable companion. Past a grace period the human's held death ends the way two deaths do: the original game over.
namespace ItoRespawnGuard
{
	const float Grace = 8.f;

	// Why the human's death cannot end by itself, or empty while it still can (or this is not the guard's case).
	FString HeldDeath(AHazePlayerCharacter Human)
	{
		if (Human == nullptr || !ItoSolo::IsSessionActive() || !ItoSolo::IsHuman(Human) || Game::IsInLoadingScreen())
			return "";
		AHazePlayerCharacter Companion = Human.OtherPlayer;
		if (Companion == nullptr || IsPlayerDead(Companion))
			return "";
		if (Human.bIsControlledByCutscene || Human.GetActiveLevelSequenceActor() != nullptr || Companion.GetActiveLevelSequenceActor() != nullptr)
			return "";
		// Two-player minigames keep their own win and lose rules.
		if (Progress::Menu_CanMinigameRestart())
			return "";
		UPlayerHealthComponent Health = UPlayerHealthComponent::Get(Human);
		UPlayerRespawnComponent Respawn = UPlayerRespawnComponent::Get(Human);
		if (Health == nullptr || Respawn == nullptr || !Health.bIsDead || !Health.AreDeathEffectsFinished())
			return "";
		if (Respawn.bIsGameOver || Respawn.bIsRespawning || Health.IsBeingForcedAlive() || !Respawn.bRespawnBlocked)
			return "";
		return "respawn blocked while the invulnerable companion lives";
	}

	void Update(AHazePlayerCharacter Human, float DeltaTime)
	{
		UItoRespawnGuardState State = UItoRespawnGuardState::Get();
		if (State == nullptr)
			return;
		const FString Why = HeldDeath(Human);
		if (Why.IsEmpty())
		{
			if (State.HeldFor > 0.f && !State.bTriggered)
				ItoLog::Info("Recovery", "the game ended the human's held death itself after " + int(State.HeldFor) + " s");
			State.HeldFor = 0.f;
			State.bTriggered = false;
			return;
		}
		if (State.bTriggered)
			return;
		if (State.HeldFor == 0.f)
			ItoLog::Info("Recovery", ItoLog::PlayerName(Human) + " is dead with respawn blocked; the original game over follows in " + int(Grace)
				+ " s unless the game resolves it");
		State.HeldFor += DeltaTime;
		if (State.HeldFor < Grace)
			return;
		State.bTriggered = true;
		TriggerPlayersGameOver();
		ItoContext::NoteRecovery(Human, "both players dead (original game over)", Why, "original TriggerPlayersGameOver after " + int(Grace) + " s",
			"game over requested; the game restarts from its checkpoint");
	}
}
