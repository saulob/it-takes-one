import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoConfig;
import Vino.PlayerHealth.PlayerHealthStatics;

// Structural deaths (void, crushers, designed failures, respawn-dependent transitions) must stay lethal under Infinite
// Health or checkpoints and level resets break; only combat kills become full-bar damage the health floor survives.
namespace ItoLethal
{
	const float CombatHit = 1.f;

	bool Protects(AHazePlayerCharacter Player)
	{
		return Player != nullptr && ItoSolo::IsSessionActive() && ItoSolo::IsHuman(Player) && ItoConfig::IsOn(ItoConfig::InfiniteHealth);
	}

	// True when the caller must skip its KillPlayer: the hit was turned into non-lethal damage.
	bool SparesCombatKill(AHazePlayerCharacter Player, FString Source, TSubclassOf<UPlayerDamageEffect> DamageEffect = TSubclassOf<UPlayerDamageEffect>())
	{
		if (!Protects(Player))
			return false;
		DamagePlayerHealth(Player, CombatHit, DamageEffect);
		ItoLog::Limited("lethal:" + Source, 1.f, "Health", ItoLog::PlayerName(Player) + " lethal hit from " + Source
			+ " classified combat: spared by Infinite Health, applied as a full-bar hit");
		return true;
	}

	void NoteStructural(AHazePlayerCharacter Player, FString Source)
	{
		if (!Protects(Player))
			return;
		ItoLog::Limited("lethal:" + Source, 1.f, "Health", ItoLog::PlayerName(Player) + " lethal hit from " + Source
			+ " classified structural: the designed death and its respawn stay original");
	}
}
