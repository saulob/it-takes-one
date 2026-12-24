import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAuthority;
import ItTakesOne.ItoRocketAssist;
import ItTakesOne.ItoPuzzle;
import Cake.LevelSpecific.PlayRoom.SpaceStation.MoonBaboonFight.MoonBaboonBoss;
import Cake.LevelSpecific.PlayRoom.SpaceStation.MoonBaboonFight.MoonBaboonArcadeScreen;
import Vino.Checkpoints.Checkpoint;
import Vino.Movement.Components.MovementComponent;
import Vino.PlayerHealth.PlayerHealthStatics;

enum EItoMoonBaboonPhase
{
	Waiting,
	LaserPointer,
	Slam,
	Lift,
	RipGun,
	Rockets,
	EnterUFO,
	Interior,
	Eject,
	Moon,
	Victory
}

namespace ItoMoonBaboon
{
	const FString Boss = "Moon Baboon";
	const FString Owner = "Moon Baboon sequence";

	// The interior and moon progress points of SpaceStation_MoonBaboon_BP restore positions and props but never the boss's
	// phase flags (bCodyEnteredUfo, bRocketPhaseCompleted), so the restored point tells the phase the live flags cannot.
	EItoMoonBaboonPhase RestoredPhase(FString Point)
	{
		if (Point.Contains("MoonBaboonMoon"))
			return EItoMoonBaboonPhase::Moon;
		if (Point.Contains("MoonBaboonInsideUFO"))
			return EItoMoonBaboonPhase::Interior;
		if (Point.Contains("MoonBaboonRocketPhase"))
			return EItoMoonBaboonPhase::Rockets;
		if (Point.Contains("MoonBaboonLaserPointer"))
			return EItoMoonBaboonPhase::LaserPointer;
		return EItoMoonBaboonPhase::Waiting;
	}

	// Index into the capability's StageNames.
	int RestoredStage(FString Point)
	{
		if (Point.Contains("InsideUFO_Crusher"))
			return 2;
		if (Point.Contains("InsideUFO_Pedal"))
			return 3;
		if (Point.Contains("InsideUFO_ElectricWall"))
			return 4;
		return 0;
	}

	// Within one load the fight only advances: the live flags may be ahead of the restored point, never behind it.
	EItoMoonBaboonPhase Combine(EItoMoonBaboonPhase Restored, EItoMoonBaboonPhase Live)
	{
		return Live > Restored ? Live : Restored;
	}

	FString HoldReason(bool bLoading, bool bSequence, bool bDead, bool bMovement, bool bActors)
	{
		if (bLoading)
			return "loading screen";
		if (bSequence)
			return "a level sequence plays";
		if (bDead)
			return "a character is dead or respawning";
		if (!bMovement)
			return "movement components not initialized";
		if (!bActors)
			return "the fight actors have not begun play";
		return "";
	}

	// From Cody's entry on, Cody and May are apart by design: the companion is neither followed nor regrouped.
	bool KeepsApart(EItoMoonBaboonPhase Phase)
	{
		return Phase == EItoMoonBaboonPhase::EnterUFO || Phase == EItoMoonBaboonPhase::Interior || Phase == EItoMoonBaboonPhase::Eject
			|| Phase == EItoMoonBaboonPhase::Moon;
	}

	// -1: no area; 0: the companion stays out of the UFO interior; 1: it stays inside it. Only Cody ever belongs inside.
	int CompanionArea(EItoMoonBaboonPhase Phase, bool bCompanionCody)
	{
		if (Phase == EItoMoonBaboonPhase::Waiting || Phase == EItoMoonBaboonPhase::Eject || Phase == EItoMoonBaboonPhase::Moon
			|| Phase == EItoMoonBaboonPhase::Victory)
			return -1;
		if (bCompanionCody && Phase == EItoMoonBaboonPhase::Interior)
			return 1;
		if (bCompanionCody && Phase == EItoMoonBaboonPhase::EnterUFO)
			return -1;
		return 0;
	}

	FString PhaseName(EItoMoonBaboonPhase Phase)
	{
		if (Phase == EItoMoonBaboonPhase::LaserPointer)
			return "P1 laser pointer and power cores";
		if (Phase == EItoMoonBaboonPhase::Slam)
			return "P2 slam, spinners and bombs";
		if (Phase == EItoMoonBaboonPhase::Lift)
			return "P3 stunned UFO lift";
		if (Phase == EItoMoonBaboonPhase::RipGun)
			return "P3 laser gun ripped off";
		if (Phase == EItoMoonBaboonPhase::Rockets)
			return "P4 rockets";
		if (Phase == EItoMoonBaboonPhase::EnterUFO)
			return "P5 small Cody enters the UFO";
		if (Phase == EItoMoonBaboonPhase::Interior)
			return "P5 UFO interior";
		if (Phase == EItoMoonBaboonPhase::Eject)
			return "P5 eject";
		if (Phase == EItoMoonBaboonPhase::Moon)
			return "P6 moon chase";
		if (Phase == EItoMoonBaboonPhase::Victory)
			return "victory";
		return "waiting";
	}
}

// The co-op parts of the fight stay with their own adapters; this only claims the companion per phase, so generic follow,
// regroup and recovery never pull it out of the UFO or the arena, and drives a companion Cody's interior route.
class UItoMoonBaboonCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::GamePlay;

	const float SearchInterval = 2.f;
	const float InteriorRadius = 2500.f;
	const float ArriveReach = 200.f;
	const float StageSettle = 0.5f;
	const float StageTimeout = 3.f;
	const float StageFall = 400.f;
	const int StageFailures = 3;
	const float RestoreSettle = 1.f;

	AHazePlayerCharacter Player;
	AMoonBaboonBoss Boss;
	AMoonBaboonArcadeScreen Arcade;
	float SearchCooldown = 0.f;
	EItoMoonBaboonPhase Phase = EItoMoonBaboonPhase::Waiting;
	bool bArcadeSeen = false;
	FString ProgressPoint = "";
	float ProgressCooldown = 0.f;
	EItoMoonBaboonPhase Restored = EItoMoonBaboonPhase::Waiting;
	bool bRestored = false;
	float RestoreTime = 0.f;
	FString Holding = "";
	bool bPosted = false;
	bool bWasLoading = false;
	bool bHasInterior = false;
	float InteriorCooldown = 0.f;
	FVector InteriorCenter;
	FString Identity = "";

	TArray<FString> StageNames;
	TArray<FTransform> Stages;
	int Stage = -1;
	int Confirmed = -1;
	float StageTime = 0.f;
	float Settled = 0.f;
	int Failures = 0;
	int EntryStage = 0;
	FTransform Arena;
	bool bHasArena = false;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
		// In route order in SpaceStation_UFO_BP.
		StageNames.Add("Checkpoint_UFOStart");
		StageNames.Add("Checkpoint_4");
		StageNames.Add("Checkpoint_UFOCrusher");
		StageNames.Add("Checkpoint_UFOPedal");
		StageNames.Add("Checkpoint_UFOElectricWall");
		StageNames.Add("Checkpoint19");
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkActivation ShouldActivate() const
	{
		if (!ItoSolo::IsCompanion(Player))
			return EHazeNetworkActivation::DontActivate;
		return EHazeNetworkActivation::ActivateLocal;
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkDeactivation ShouldDeactivate() const
	{
		if (!ItoSolo::IsCompanion(Player))
			return EHazeNetworkDeactivation::DeactivateLocal;
		return EHazeNetworkDeactivation::DontDeactivate;
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		Restart();
		Identity = "";
	}

	// A new companion, a load or a checkpoint restart: the phase and the interior stage are derived again from the game.
	void Restart()
	{
		Stage = -1;
		Confirmed = -1;
		Failures = 0;
		bRestored = false;
		RestoreTime = 0.f;
		bArcadeSeen = false;
		ProgressCooldown = 0.f;
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		const bool bLoading = Game::IsInLoadingScreen();
		if (bLoading && !bWasLoading)
			Restart();
		bWasLoading = bLoading;
		ReadProgress(DeltaTime);
		const bool bFound = Find(DeltaTime);
		if (bFound && Arcade != nullptr && Arcade.bActive)
			bArcadeSeen = true;
		const EItoMoonBaboonPhase Live = bFound ? LivePhase(Restored) : EItoMoonBaboonPhase::Waiting;
		const EItoMoonBaboonPhase Now = ItoMoonBaboon::Combine(Restored, Live);
		if (Now != Phase)
		{
			ItoLog::Info("MoonBaboon", "phase " + ItoMoonBaboon::PhaseName(Phase) + " -> " + ItoMoonBaboon::PhaseName(Now) + " (live "
				+ ItoMoonBaboon::PhaseName(Live) + ", restored " + ItoMoonBaboon::PhaseName(Restored) + " from " + (ProgressPoint.IsEmpty() ? "no progress point" : ProgressPoint)
				+ "; human " + ItoLog::PlayerName(Player.OtherPlayer) + ", companion " + ItoLog::PlayerName(Player) + ")");
			Phase = Now;
			if (Phase == EItoMoonBaboonPhase::Rockets && Boss != nullptr && Boss.CurRocketHits == 0)
				ItoRocketAssist::Reset();
		}
		if (Phase == EItoMoonBaboonPhase::Waiting || Phase == EItoMoonBaboonPhase::Victory)
		{
			if (bPosted)
				ItoAuthority::Release(ItoMoonBaboon::Owner, Phase == EItoMoonBaboonPhase::Victory ? "Moon Baboon defeated" : "the fight is not running");
			bPosted = false;
			return;
		}
		AHazePlayerCharacter Human = Player.OtherPlayer;
		const bool bSequence = Player.GetActiveLevelSequenceActor() != nullptr || Player.bIsControlledByCutscene
			|| (Human != nullptr && (Human.GetActiveLevelSequenceActor() != nullptr || Human.bIsControlledByCutscene));
		const bool bDead = Human == nullptr || IsPlayerDead(Player) || IsPlayerDead(Human);
		const bool bMovement = Human != nullptr && UHazeMovementComponent::Get(Player) != nullptr && UHazeMovementComponent::Get(Human) != nullptr;
		const bool bActors = Phase == EItoMoonBaboonPhase::Moon ? Arcade != nullptr : Boss != nullptr && Boss.HasActorBegunPlay();
		const FString Hold = ItoMoonBaboon::HoldReason(bLoading, bSequence, bDead, bMovement, bActors);
		if (Hold.IsEmpty())
			Settle(DeltaTime);
		else
			Suspend(Hold);
		FindInterior(DeltaTime);
		NoteIdentity();
		if (bRestored && Phase == EItoMoonBaboonPhase::Interior && Player.IsCody())
			StepInterior(DeltaTime);
		ItoAuthority::Post(MakeClaim(bRestored ? "" : (Hold.IsEmpty() ? "settling" : Hold)));
		bPosted = true;
	}

	void ReadProgress(float DeltaTime)
	{
		ProgressCooldown -= DeltaTime;
		if (ProgressCooldown > 0.f)
			return;
		ProgressCooldown = SearchInterval;
		const FString Point = ItoPuzzle::CurrentProgress().Checkpoint;
		if (Point == ProgressPoint)
			return;
		ProgressPoint = Point;
		Restored = ItoMoonBaboon::RestoredPhase(Point);
		EntryStage = ItoMoonBaboon::RestoredStage(Point);
		if (Restored != EItoMoonBaboonPhase::Waiting)
			ItoLog::Info("MoonBaboon", "progress point " + Point + ": restored phase " + ItoMoonBaboon::PhaseName(Restored)
				+ (Restored == EItoMoonBaboonPhase::Interior ? ", interior stage " + (EntryStage + 1) + " " + StageNames[EntryStage] : ""));
	}

	void Suspend(FString Hold)
	{
		bRestored = false;
		RestoreTime = 0.f;
		if (Hold == Holding)
			return;
		Holding = Hold;
		ItoLog::Info("MoonBaboon", "sequence held at " + ItoMoonBaboon::PhaseName(Phase) + ": " + Hold + "; the companion is kept where the game put it");
	}

	void Settle(float DeltaTime)
	{
		Holding = "";
		if (bRestored)
			return;
		RestoreTime += DeltaTime;
		if (RestoreTime < RestoreSettle)
			return;
		bRestored = true;
		AHazePlayerCharacter Human = Player.OtherPlayer;
		ItoLog::Info("MoonBaboon", "state restored at " + ItoMoonBaboon::PhaseName(Phase) + " (progress point " + (ProgressPoint.IsEmpty() ? "none" : ProgressPoint)
			+ "): human " + ItoLog::PlayerName(Human) + " at " + ItoLog::Location(Human.ActorLocation) + " " + Place(Human.ActorLocation)
			+ ", companion " + ItoLog::PlayerName(Player) + " at " + ItoLog::Location(Player.ActorLocation) + " " + Place(Player.ActorLocation)
			+ (Boss == nullptr ? "" : "; boss disabled " + (Boss.IsActorDisabled() ? "yes" : "no") + ", cores " + Boss.PowerCoresDestroyed
				+ ", rocket phase " + (Boss.bRocketPhaseCompleted ? "done" : "not done") + ", Cody entered " + (Boss.bCodyEnteredUfo ? "yes" : "no")));
	}

	void FindInterior(float DeltaTime)
	{
		InteriorCooldown -= DeltaTime;
		if (bHasInterior || InteriorCooldown > 0.f)
			return;
		InteriorCooldown = SearchInterval;
		ACheckpoint Start = FindCheckpoint(StageNames[0], FVector::ZeroVector, -1.f);
		if (Start == nullptr)
			return;
		InteriorCenter = Start.ActorLocation;
		bHasInterior = true;
	}

	FString Place(FVector Location) const
	{
		if (!bHasInterior)
			return "(UFO interior not streamed)";
		return Location.Distance(InteriorCenter) <= InteriorRadius ? "inside the UFO interior" : "in the arena";
	}

	void NoteIdentity()
	{
		AHazePlayerCharacter Human = Player.OtherPlayer;
		if (Human == nullptr)
			return;
		const FString Now = "human " + ItoLog::PlayerName(Human) + " " + Place(Human.ActorLocation) + ", companion " + ItoLog::PlayerName(Player) + " "
			+ Place(Player.ActorLocation);
		if (Now == Identity)
			return;
		Identity = Now;
		ItoLog::Info("MoonBaboon", "identity at " + ItoMoonBaboon::PhaseName(Phase) + ": " + Now + " (" + int(Player.ActorLocation.Distance(Human.ActorLocation)) + " uu apart)");
	}

	bool Find(float DeltaTime)
	{
		if (Boss != nullptr || Arcade != nullptr)
		{
			if ((Boss == nullptr || System::IsValid(Boss)) && (Arcade == nullptr || System::IsValid(Arcade)))
				return true;
			Boss = nullptr;
			Arcade = nullptr;
			Stages.Empty();
			bHasArena = false;
			bHasInterior = false;
			Restart();
		}
		SearchCooldown -= DeltaTime;
		if (SearchCooldown > 0.f)
			return false;
		SearchCooldown = SearchInterval;
		TArray<AActor> Found;
		Gameplay::GetAllActorsOfClass(AMoonBaboonBoss::StaticClass(), Found);
		if (Found.Num() > 0)
			Boss = Cast<AMoonBaboonBoss>(Found[0]);
		Gameplay::GetAllActorsOfClass(AMoonBaboonArcadeScreen::StaticClass(), Found);
		if (Found.Num() > 0)
			Arcade = Cast<AMoonBaboonArcadeScreen>(Found[0]);
		if (Boss != nullptr || Arcade != nullptr)
			ItoLog::Info("MoonBaboon", "fight actors found: " + ItoLog::Describe(Boss) + ", " + ItoLog::Describe(Arcade));
		return Boss != nullptr || Arcade != nullptr;
	}

	// Read only from the boss's and the arcade's own state, never from time; UfoPhaseFinished disables the boss on the eject.
	EItoMoonBaboonPhase LivePhase(EItoMoonBaboonPhase From) const
	{
		if (Arcade != nullptr && Arcade.bActive)
			return EItoMoonBaboonPhase::Moon;
		if (bArcadeSeen)
			return EItoMoonBaboonPhase::Victory;
		if (Boss == nullptr)
			return EItoMoonBaboonPhase::Waiting;
		const bool bCodyInside = Boss.bCodyEnteredUfo || From == EItoMoonBaboonPhase::Interior;
		if (Boss.bItoEjected || (bCodyInside && Boss.IsActorDisabled()))
			return EItoMoonBaboonPhase::Eject;
		if (Boss.bCodyEnteredUfo)
			return EItoMoonBaboonPhase::Interior;
		if (Boss.bRocketPhaseCompleted)
			return EItoMoonBaboonPhase::EnterUFO;
		if (Boss.CurrentAttackMode == EMoonBaboonAttackMode::Rockets)
			return EItoMoonBaboonPhase::Rockets;
		if (Boss.bLifted)
			return EItoMoonBaboonPhase::RipGun;
		if (Boss.bAllPowerCoresDestroyed && Boss.bBossStunned)
			return EItoMoonBaboonPhase::Lift;
		if (Boss.HealthBarWidget == nullptr)
			return EItoMoonBaboonPhase::Waiting;
		if (Boss.CurrentAttackMode == EMoonBaboonAttackMode::Slam)
			return EItoMoonBaboonPhase::Slam;
		return EItoMoonBaboonPhase::LaserPointer;
	}

	FItoClaim MakeClaim(FString Hold)
	{
		const bool bHumanMay = Player.IsCody();
		FItoClaim Claim;
		Claim.Owner = ItoMoonBaboon::Owner;
		Claim.Sequence = "Moon Baboon fight";
		Claim.Boss = ItoMoonBaboon::Boss;
		Claim.Phase = ItoMoonBaboon::PhaseName(Phase);
		Claim.Mode = EItoCompanionMode::BossSequence;
		Claim.bFollowAllowed = !ItoMoonBaboon::KeepsApart(Phase);
		Claim.bRegroupAllowed = Claim.bFollowAllowed;
		const int Area = ItoMoonBaboon::CompanionArea(Phase, bHumanMay);
		if (Area >= 0 && bHasInterior)
		{
			Claim.bHasArea = true;
			Claim.AreaName = "the UFO interior";
			Claim.AreaCenter = InteriorCenter;
			Claim.AreaRadius = InteriorRadius;
			Claim.bCompanionInside = Area == 1;
		}
		if (!Hold.IsEmpty())
		{
			Claim.Step = "restoring: " + Hold;
			Claim.HumanRole = "play on";
			Claim.CompanionRole = ItoLog::PlayerName(Player) + " kept where the game put it";
			Claim.Objective = "the game finishes restoring " + Claim.Phase + (ProgressPoint.IsEmpty() ? "" : " from " + ProgressPoint);
			Claim.Completion = "out of loading and level sequences, both characters alive, fight actors begun play for " + int(RestoreSettle) + " s";
			Claim.bFollowAllowed = false;
			Claim.bRegroupAllowed = false;
			return Claim;
		}
		if (Phase == EItoMoonBaboonPhase::LaserPointer)
		{
			Claim.Step = "power cores " + Boss.PowerCoresDestroyed + " of 3";
			Claim.HumanRole = "lure the laser into a raised core or stand on a lit pad";
			Claim.CompanionRole = "the other half of each core (MoonBaboonPowerCore adapter)";
			Claim.Objective = "destroy the three power cores";
			Claim.Completion = "PowerCoresDestroyed = 3, the UFO falls stunned";
		}
		else if (Phase == EItoMoonBaboonPhase::Slam)
		{
			Claim.Step = "survive";
			Claim.HumanRole = "dodge the slams, spinners and bombs";
			Claim.CompanionRole = "dodges with the human (invulnerable)";
			Claim.Objective = "survive until the next power core pad opens";
			Claim.Completion = "the boss leaves slam mode";
		}
		else if (Phase == EItoMoonBaboonPhase::Lift)
		{
			Claim.Step = "lift the stunned UFO";
			Claim.HumanRole = bHumanMay ? "wait by the UFO's gun" : "grow Large and lift the UFO";
			Claim.CompanionRole = bHumanMay ? "lifts the UFO through the lift states" : "waits to rip the gun";
			Claim.AutomaticAction = bHumanMay ? "companion Cody lifts the UFO" : "";
			Claim.Objective = "lift the stunned UFO";
			Claim.Completion = "bLifted";
		}
		else if (Phase == EItoMoonBaboonPhase::RipGun)
		{
			Claim.Step = "rip off the laser gun";
			Claim.HumanRole = bHumanMay ? "rip off the laser gun" : "hold the UFO up";
			Claim.CompanionRole = bHumanMay ? "holds the UFO up" : "rips off the laser gun";
			Claim.AutomaticAction = bHumanMay ? "" : "companion May rips off the gun";
			Claim.Objective = "remove the UFO's laser gun";
			Claim.Completion = "OnLaserGunRippedOff, rocket mode";
		}
		else if (Phase == EItoMoonBaboonPhase::Rockets)
		{
			Claim.Mode = EItoCompanionMode::Combat;
			Claim.Step = "rocket hits " + Boss.CurRocketHits + " of " + Boss.RocketHitsNeeded;
			Claim.HumanRole = "ride your landed rocket into the UFO (steering assisted)";
			Claim.CompanionRole = "its own rocket is credited to the UFO (" + ItoRocketAssist::CompanionHits() + " of " + ItoRocketAssist::CompanionShare + ")";
			Claim.AutomaticAction = "companion rocket credit through the UFO's impact component";
			Claim.Objective = "hit the UFO with rockets";
			Claim.Completion = "CurRocketHits = RocketHitsNeeded, RocketsPhaseFinished";
		}
		else if (Phase == EItoMoonBaboonPhase::EnterUFO)
		{
			Claim.Step = "enter the hatch";
			Claim.HumanRole = bHumanMay ? "wait: companion Cody enters the UFO" : "shrink and drop into the hatch";
			Claim.CompanionRole = bHumanMay ? "enters the stunned UFO" : "stays in the arena";
			Claim.AutomaticAction = bHumanMay ? "NetCodyEnteredUFO" : "";
			Claim.Objective = "small Cody enters the stunned UFO";
			Claim.Completion = "bCodyEnteredUfo, EnterUFO cutscene";
			SetArenaSafeSpot(Claim, !bHumanMay);
		}
		else if (Phase == EItoMoonBaboonPhase::Interior)
		{
			Claim.Mode = EItoCompanionMode::IndependentRoute;
			Claim.Objective = "Cody reaches and pounds the eject button";
			Claim.Completion = "GroundPoundButton_MoonBaboonEject pounded after the final spinner wave, UfoPhaseFinished";
			if (bHumanMay)
			{
				Claim.Step = Stage < 0 ? "entering" : "stage " + (Stage + 1) + " of " + Stages.Num() + " " + StageNames[Stage];
				Claim.HumanRole = "survive the laser spinners in the arena";
				Claim.CompanionRole = "runs the UFO interior to the eject button";
				Claim.AutomaticAction = "interior route, confirmed stage by stage";
				Claim.Expected = Stage < 0 ? "inside the UFO" : "grounded at " + StageNames[Stage];
				Claim.RecoveryContext = "back to the last confirmed interior stage";
				if (Confirmed >= 0)
				{
					Claim.bHasSafeSpot = true;
					Claim.SafeSpot = Stages[Confirmed].Location;
					Claim.SafeRotation = Stages[Confirmed].Rotator();
				}
			}
			else
			{
				Claim.Step = "Cody inside the UFO";
				Claim.HumanRole = "run the UFO interior to the eject button";
				Claim.CompanionRole = "stays in the arena under the UFO (invulnerable)";
				SetArenaSafeSpot(Claim, true);
			}
		}
		else if (Phase == EItoMoonBaboonPhase::Eject)
		{
			Claim.Step = "eject";
			Claim.HumanRole = "watch the eject";
			Claim.CompanionRole = "held by the eject sequence";
			Claim.Objective = "the UFO ejects Moon Baboon";
			Claim.Completion = "StartMoonPhase, the arcade screen is active";
		}
		else if (Phase == EItoMoonBaboonPhase::Moon)
		{
			Claim.Mode = EItoCompanionMode::Vehicle;
			Claim.Step = "chase on the moon";
			Claim.HumanRole = bHumanMay ? "pilot the UFO" : "aim and fire the arcade laser";
			Claim.CompanionRole = bHumanMay ? "fires the arcade laser (MoonBaboonArcade gunner)" : "pilots the UFO toward Moon Baboon (MoonBaboonArcade pilot)";
			Claim.AutomaticAction = "MoonBaboonArcade companion";
			Claim.Objective = "shoot Moon Baboon on the moon";
			Claim.Completion = "OnMoonBaboonDefeated, outro and the BeamOut progress point";
		}
		return Claim;
	}

	void SetArenaSafeSpot(FItoClaim& Claim, bool bCompanionOutside)
	{
		if (!bCompanionOutside)
			return;
		Claim.RecoveryContext = "the arena under the UFO";
		if (!bHasArena)
		{
			ACheckpoint Main = FindCheckpoint("Checkpoint_MoonBaboonMain", FVector::ZeroVector, -1.f);
			if (Main == nullptr)
				return;
			Arena = Main.GetPositionForPlayer(Player);
			bHasArena = true;
		}
		Claim.bHasSafeSpot = true;
		Claim.SafeSpot = Arena.Location;
		Claim.SafeRotation = Arena.Rotator();
	}

	ACheckpoint FindCheckpoint(FString CheckpointName, FVector Near, float Radius)
	{
		TArray<AActor> Found;
		Gameplay::GetAllActorsOfClass(ACheckpoint::StaticClass(), Found);
		for (AActor Actor : Found)
		{
			if (Actor.Name.ToString() != CheckpointName)
				continue;
			if (Radius > 0.f && Actor.ActorLocation.Distance(Near) > Radius)
				continue;
			return Cast<ACheckpoint>(Actor);
		}
		return nullptr;
	}

	bool FindStages()
	{
		if (Stages.Num() == StageNames.Num())
			return true;
		Stages.Empty();
		ACheckpoint Start = FindCheckpoint(StageNames[0], FVector::ZeroVector, -1.f);
		if (Start == nullptr)
			return false;
		for (FString StageName : StageNames)
		{
			ACheckpoint Found = FindCheckpoint(StageName, Start.ActorLocation, InteriorRadius);
			if (Found == nullptr)
			{
				ItoLog::Limited("moonbaboon:stages", 10.f, "MoonBaboon", "interior stage " + StageName + " not found near " + StageNames[0] + "; the route waits");
				Stages.Empty();
				return false;
			}
			Stages.Add(Found.GetPositionForPlayer(Player));
		}
		ItoLog::Info("MoonBaboon", "UFO interior route: " + Stages.Num() + " checkpoint stages from " + StageNames[0] + " to " + StageNames[StageNames.Num() - 1]);
		return true;
	}

	// Entry: inside the UFO, out of every cutscene. Each stage: placed on its checkpoint spot, completed when grounded there for
	// StageSettle; a fall below the spot or no landing within StageTimeout goes back to the last confirmed stage.
	void StepInterior(float DeltaTime)
	{
		if (Player.bIsControlledByCutscene || Player.GetActiveLevelSequenceActor() != nullptr || IsPlayerDead(Player) || Boss.bItoEjected)
			return;
		if (!FindStages())
			return;
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		if (Movement == nullptr)
			return;
		if (Stage < 0)
		{
			const int Nearest = NearestStage(Player.ActorLocation);
			if (Player.ActorLocation.Distance(Stages[Nearest].Location) < InteriorRadius)
			{
				Stage = Nearest;
				StageTime = 0.f;
				Settled = 0.f;
				EntryStage = Nearest;
				ItoLog::Info("MoonBaboon", "companion Cody resumes the UFO interior at stage " + (Nearest + 1) + " " + StageNames[Nearest] + " where the game put it");
				return;
			}
			Go(EntryStage, "the companion is outside the UFO interior, placed at the restored stage");
			return;
		}
		const FVector Spot = Stages[Stage].Location;
		StageTime += DeltaTime;
		if (Movement.IsGrounded() && Player.ActorLocation.Distance(Spot) < ArriveReach)
		{
			Settled += DeltaTime;
			if (Settled < StageSettle)
				return;
			const bool bNew = Confirmed != Stage;
			Confirmed = Stage;
			if (bNew)
			{
				Failures = 0;
				ItoAuthority::Confirm("companion Cody grounded at interior stage " + (Stage + 1) + " " + StageNames[Stage]);
			}
			if (Stage + 1 < Stages.Num())
				Go(Stage + 1, "stage " + (Stage + 1) + " confirmed");
			else if (bNew)
				ItoLog::Info("MoonBaboon", "companion Cody waits at the last interior stage for the final spinner wave and the eject");
			return;
		}
		Settled = 0.f;
		const FVector Offset = Spot - Player.ActorLocation;
		const float Drop = Offset.DotProduct(Player.MovementWorldUp);
		if (Drop <= StageFall && StageTime <= StageTimeout)
			return;
		Failures += 1;
		const int Back = Confirmed >= 0 ? Confirmed : EntryStage;
		const FString Why = (Drop > StageFall ? "fell " + int(Drop) + " uu below " : "not grounded within " + int(StageTimeout) + " s at ")
			+ StageNames[Stage];
		if (Failures > StageFailures)
			ItoLog::Limited("moonbaboon:stagefail", 10.f, "MoonBaboon", "interior stage " + StageNames[Stage] + " failed " + Failures + " times: " + Why);
		Go(Back, "recovery: " + Why);
	}

	int NearestStage(FVector Location) const
	{
		int Best = 0;
		for (int Index = 1; Index < Stages.Num(); ++Index)
		{
			if (Location.Distance(Stages[Index].Location) < Location.Distance(Stages[Best].Location))
				Best = Index;
		}
		return Best;
	}

	void Go(int Index, FString Why)
	{
		const FTransform Target = Stages[Index];
		const FVector From = Player.ActorLocation;
		FString Refusal;
		if (!ItoAuthority::AllowsCompanionAt(ItoMoonBaboon::Owner, Target.Location, Refusal))
			return;
		Player.TeleportActor(Target.Location, Target.Rotator());
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		if (Movement != nullptr)
			Movement.StopMovement();
		Player.CleanupCurrentMovementTrail();
		ItoLog::MarkTeleport(Player);
		Stage = Index;
		StageTime = 0.f;
		Settled = 0.f;
		ItoLog::Info("MoonBaboon", "companion Cody interior stage " + (Index + 1) + " " + StageNames[Index] + " from " + ItoLog::Location(From)
			+ " to " + ItoLog::Location(Target.Location) + ": " + Why);
	}
}
