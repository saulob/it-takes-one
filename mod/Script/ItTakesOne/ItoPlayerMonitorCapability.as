import ItTakesOne.ItoBuildConfig;
import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoCutsceneSkip;
import ItTakesOne.ItoRespawnGuard;
import ItTakesOne.ItoChaseRestart;
import Vino.PlayerHealth.PlayerHealthStatics;

// State-change telemetry: logs transitions only, never per-frame values.
class UItoPlayerMonitorCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::GamePlay;

	const float JumpDistance = 1500.f;

	AHazePlayerCharacter Player;
	FString LastRole;
	FString LastLevel;
	bool bWasDead = false;
	bool bWasInCutscene = false;
	FVector LastLocation;
	bool bHasLocation = false;
	AHazeLevelSequenceActor LastSequence;
	float LastSequenceRemaining = 0.f;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
		ItoLog::Info("Startup", ItoLog::PlayerName(Player) + " spawned; It Takes One " + ItoBuildConfig::ModVersion()
			+ " for " + ItoBuildConfig::GameProfile() + "; scripts: " + ItoBuildConfig::ScriptOrigin());
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkActivation ShouldActivate() const
	{
		return EHazeNetworkActivation::ActivateLocal;
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkDeactivation ShouldDeactivate() const
	{
		return EHazeNetworkDeactivation::DontDeactivate;
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		LogRole();
		if (Player.IsMay())
			LogLevel();
		LogLife();
		if (ItoSolo::IsHuman(Player))
		{
			ItoRespawnGuard::Update(Player, DeltaTime);
			ItoChaseRestart::WatchSilentManager(DeltaTime);
		}
		LogCutscene();
		LogSequence();
		LogJumps();
	}

	void LogSequence()
	{
		AHazeLevelSequenceActor Sequence = Player.GetActiveLevelSequenceActor();
		if (Sequence != nullptr && ItoSolo::IsHuman(Player))
			ItoCutsceneSkip::CheckStall(Sequence);
		if (Sequence == LastSequence)
		{
			if (Sequence != nullptr)
				LastSequenceRemaining = Sequence.GetTimeRemaining();
			return;
		}
		if (LastSequence != nullptr)
			ItoLog::Info("Cutscene", ItoLog::PlayerName(Player) + " sequence ended with " + LastSequenceRemaining + " s left: " + ItoLog::Describe(LastSequence));
		if (Sequence != nullptr)
			ItoLog::Info("Cutscene", ItoLog::PlayerName(Player) + " sequence started: " + ItoCutsceneSkip::Describe(Sequence));
		LastSequence = Sequence;
		LastSequenceRemaining = Sequence != nullptr ? Sequence.GetTimeRemaining() : 0.f;
	}

	void LogRole()
	{
		FString Role = "co-op";
		if (Network::IsNetworked())
			Role = "online";
		else if (ItoSolo::IsSessionActive())
			Role = ItoSolo::IsHuman(Player) ? "human" : "companion";
		if (Role == LastRole)
			return;
		LastRole = Role;
		ItoLog::Info("Session", ItoLog::PlayerName(Player) + " role: " + Role
			+ " (solo setting " + CVar_ItoSolo.GetInt() + ", session " + CVar_ItoSession.GetInt() + ", scope " + CVar_ItoScope.GetInt() + ")");
	}

	void LogLevel()
	{
		const FString Level = Gameplay::GetCurrentLevelName();
		if (Level == LastLevel)
			return;
		ItoLog::Info("Level", "map changed from '" + LastLevel + "' to '" + Level + "'");
		LastLevel = Level;
	}

	void LogLife()
	{
		const bool bDead = IsPlayerDead(Player);
		if (bDead == bWasDead)
			return;
		bWasDead = bDead;
		ItoLog::Info("Health", ItoLog::PlayerName(Player) + (bDead ? " died at " : " respawned at ") + ItoLog::Location(Player.ActorLocation));
		bHasLocation = false;
	}

	void LogCutscene()
	{
		if (Player.bIsControlledByCutscene == bWasInCutscene)
			return;
		bWasInCutscene = Player.bIsControlledByCutscene;
		ItoLog::Info("Cutscene", ItoLog::PlayerName(Player) + (bWasInCutscene ? " entered" : " left") + " a cutscene");
		bHasLocation = false;
	}

	void LogJumps()
	{
		const FVector Location = Player.ActorLocation;
		if (bHasLocation && Location.Distance(LastLocation) > JumpDistance && !ItoLog::WasModTeleport(Player, 1.f))
		{
			AActor Parent = Player.GetAttachParentActor();
			ItoLog::Info("Teleport", ItoLog::PlayerName(Player) + " moved from " + ItoLog::Location(LastLocation) + " to " + ItoLog::Location(Location)
				+ (Parent != nullptr ? " (no mod teleport; it follows its attachment to " + ItoLog::Describe(Parent) + ")" : " (no mod teleport)"));
		}
		LastLocation = Location;
		bHasLocation = true;
	}
}
