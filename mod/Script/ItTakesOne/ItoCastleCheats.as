import ItTakesOne.ItoSolo;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoLog;

// Dungeon Crawler cheats for the solo human only: the companion's abilities keep their cooldowns and charge.
namespace ItoCastleCheats
{
	const float UltimateRefillSeconds = 1.f;

	bool Applies(bool bSession, bool bHuman, bool bOn)
	{
		return bSession && bHuman && bOn;
	}

	bool NoCooldown(AHazePlayerCharacter Player, FString Ability)
	{
		if (Player == nullptr || !Applies(ItoSolo::IsSessionActive(), ItoSolo::IsHuman(Player), ItoConfig::IsOn(ItoConfig::NoSpellCooldown)))
			return false;
		ItoLog::Limited("castle-cooldown:" + Ability + ":" + ItoLog::PlayerName(Player), 120.f, "Cheats",
			"No Spell Cooldown clears the " + Ability + " cooldown of " + ItoLog::PlayerName(Player));
		return true;
	}

	bool FastUltimate(AHazePlayerCharacter Player)
	{
		return Player != nullptr && Applies(ItoSolo::IsSessionActive(), ItoSolo::IsHuman(Player), ItoConfig::IsOn(ItoConfig::FastUltimateRecharge));
	}

	// Charge to add this frame: the whole bar over UltimateRefillSeconds on top of the game's own decay, never while the
	// ultimate is being spent, never past the maximum.
	int UltimateRefill(float Charge, float Max, float DecayRate, float DeltaTime, bool bUsingUltimate)
	{
		if (bUsingUltimate || Charge >= Max || DeltaTime <= 0.f)
			return 0;
		const int Missing = FMath::CeilToInt(Max - Charge);
		const int Step = FMath::CeilToInt((Max / UltimateRefillSeconds + FMath::Max(DecayRate, 0.f)) * DeltaTime);
		return FMath::Min(Missing, Step);
	}

	void NoteRefill(AHazePlayerCharacter Player)
	{
		ItoLog::Limited("castle-ultimate:" + ItoLog::PlayerName(Player), 120.f, "Cheats",
			"Fast Ultimate Recharge refills the ultimate of " + ItoLog::PlayerName(Player));
	}
}
