import ItTakesOne.ItoBuildConfig;
import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoStation;
import ItTakesOne.ItoRecall;
import ItTakesOne.ItoControl;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoContext;
import ItTakesOne.ItoVehicles;
import ItTakesOne.ItoGravity;
import ItTakesOne.ItoAuthority;
import ItTakesOne.ItoHopscotch;
import ItTakesOne.ItoMinigames;
import ItTakesOne.ItoCastleChase;
import ItTakesOne.ItoMoleChase;
import ItTakesOne.ItoMicrophoneChase;
import ItTakesOne.ItoCastleDoors;
import ItTakesOne.ItoCastleCombat;
import ItTakesOne.ItoSwingAssist;
import ItTakesOne.ItoSwimFollow;
import ItTakesOne.ItoMagnetCoop;
import ItTakesOne.ItoCrane;
import ItTakesOne.ItoPerch;
import ItTakesOne.ItoSnowCannon;
import ItTakesOne.ItoBigWheel;
import ItTakesOne.ItoPadRoute;
import ItTakesOne.ItoWallClimb;
import ItTakesOne.ItoVortex;
import ItTakesOne.ItoRailHooks;
import ItTakesOne.ItoPassage;
import ItTakesOne.ItoIceMeet;
import ItTakesOne.ItoWindWalk;
import ItTakesOne.ItoIceRun;
import ItTakesOne.ItoLeafWalk;
import ItTakesOne.ItoGardenPlant;
import ItTakesOne.ItoCabin;
import ItTakesOne.ItoSecondHand;
import ItTakesOne.ItoInteractiveSequence;
import Vino.Movement.Components.MovementComponent;
import Vino.PlayerHealth.PlayerHealthStatics;
import Vino.Movement.PlaneLock.PlaneLockUserComponent;
import Vino.Movement.Capabilities.WallSlide.CharacterWallSlideComponent;
import Vino.Checkpoints.Checkpoint;
import Cake.LevelSpecific.Clockwork.LeaveCloneMechanic.PlayerTimeSequenceComponent;
import Cake.LevelSpecific.Clockwork.Actors.LastBoss.ClockworkLastBossMovingObject;

struct FItoTrailPoint
{
	FVector Location;
	FRotator Rotation;
	FString Section;
	AActor Floor;
	int Serial = 0;
	bool bAfterJump = false;
	// On a platform the level builds and takes away the point follows the part it was recorded on.
	bool bTemporary = false;
	USceneComponent Part;
	FVector OnPart;
};

enum EItoCrossingStep
{
	Wait,
	Resume,
	Regroup
}

namespace ItoCompanionTrail
{
	// "/Game/Maps/Shed/Vacuum" for any actor placed in a Vacuum sublevel: sublevels of one section share the folder,
	// while the persistent map (Main_P) stays the same across sections and cannot tell them apart.
	FString SectionOf(AActor Actor)
	{
		if (Actor == nullptr)
			return "";
		const FString Path = System::GetPathName(Actor);
		if (!Path.StartsWith("/Game/Maps/"))
			return "";
		const int Dot = Path.Find(".");
		if (Dot < 0)
			return "";
		const FString Package = Path.Left(Dot);
		const int Slash = Package.Find("/", SearchDir = ESearchDir::FromEnd);
		if (Slash > 0 && Package.Left(Slash) != "/Game/Maps/Main")
			return Package.Left(Slash);
		return "";
	}

	FString RoomOfPath(FString Path)
	{
		return ItoStation::RoomOfPath(Path);
	}

	FString RoomOf(AActor Actor)
	{
		return ItoStation::RoomOf(Actor);
	}

	bool IsTemporary(AActor Floor)
	{
		return Cast<AClockworkLastBossMovingObject>(Floor) != nullptr;
	}

	bool IsTakenAway(AActor Floor)
	{
		AClockworkLastBossMovingObject Platform = Cast<AClockworkLastBossMovingObject>(Floor);
		return Platform != nullptr && Platform.bShouldLerpToRemoveActor;
	}

	// The platform moves its parts, not its actor, so the actor's location never tells.
	bool IsStillMoving(AActor Floor)
	{
		AClockworkLastBossMovingObject Platform = Cast<AClockworkLastBossMovingObject>(Floor);
		return Platform != nullptr && Platform.bIsMoving;
	}

	void Attach(FItoTrailPoint& Point, USceneComponent Part)
	{
		Point.bTemporary = IsTemporary(Point.Floor) && Part != nullptr;
		if (!Point.bTemporary)
			return;
		Point.Part = Part;
		Point.OnPart = Part.WorldTransform.InverseTransformPosition(Point.Location);
	}

	void Update(FItoTrailPoint& Point)
	{
		if (Point.bTemporary && System::IsValid(Point.Part))
			Point.Location = Point.Part.WorldTransform.TransformPosition(Point.OnPart);
	}

	bool IsUsableFloor(AActor Floor)
	{
		return Floor != nullptr && !Floor.IsActorBeingDestroyed() && !ItoHopscotch::IsTraversalSurface(Floor) && !IsTakenAway(Floor);
	}

	// A point is reusable only while it still belongs to the human's current section and its floor is loaded.
	FString Rejection(FItoTrailPoint Point, FString CurrentSection)
	{
		if (!CurrentSection.IsEmpty() && !Point.Section.IsEmpty() && Point.Section != CurrentSection)
			return "recorded in section " + Point.Section + ", the human is in " + CurrentSection;
		if (!IsUsableFloor(Point.Floor))
			return "its floor is no longer loaded";
		if (Point.bTemporary && !System::IsValid(Point.Part))
			return "its platform was taken away";
		return "";
	}
}

// Keeps the idle companion alive and near the human, out of view, and recovers it from physical states it cannot leave alone.
class UItoCompanionCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::GamePlay;

	const float TrailInterval = 0.25f;
	const int TrailLength = 24;
	const float MinTrailDistance = 350.f;
	// Never on the human's own spot: native closest-player lookups (UHazeAkComponent::GetClosestPlayer) pick neither player on a
	// distance tie and return null to scripts that do not check it.
	const float MinSeparation = 100.f;
	const float InitSettle = 1.5f;
	const float FarTimeBeforeTeleport = 2.f;
	const float TeleportCooldown = 5.f;
	const float HumanJumpDistance = 2500.f;
	const float RideTrailReset = 1500.f;
	const float TransitionSettle = 1.f;
	const float TransitionDrift = 300.f;
	const float TransitionReach = 2500.f;
	const float RecoveryRepeatWindow = 20.f;
	const float FollowHeight = 700.f;
	const float AirborneLimit = 6.f;
	const float FallBelowHuman = 3000.f;
	const float FloorProbeUp = 150.f;
	const float FloorProbeDown = 400.f;
	const float PathSpacing = 120.f;
	const int PathLength = 64;
	const float WaypointReached = 110.f;
	const float StopFraction = 0.65f;
	const float SprintDistance = 1100.f;
	// A chase keeps the companion right behind the human so it crosses each door and each trigger with the human.
	const float ChaseNear = 250.f;
	const float StepHeight = 55.f;
	const float JumpReach = 320.f;
	const float GapReach = 900.f;
	const float ChaseGapReach = 1600.f;
	const float ChaseJumpCooldown = 0.6f;
	const float ChaseStuckRegroup = 2.f;
	const float DashAfter = 0.55f;
	const float DashUntil = 1.5f;
	const float DashOver = 600.f;
	const float EdgeProbe = 90.f;
	const float ObstacleProbe = 150.f;
	// Shorter airtime is a bump or a small drop, not a jump.
	const float JumpAirTime = 0.25f;
	const float JumpCooldown = 1.5f;
	const int JumpsPerPoint = 2;
	const float StuckProgress = 40.f;
	const float StuckJump = 1.2f;
	const float StuckRegroup = 3.5f;
	const float OwnSideGap = 1500.f;
	const float OwnSidePlane = 80.f;
	const float OwnSideAhead = 600.f;
	const float OwnSideStep = 600.f;
	const float BackRegroup = 8000.f;
	const float CourseSpeed = 300.f;
	const float OwnSideRetryDelay = 1.5f;
	const float SafeAnchorReach = 5000.f;
	const float RoomSlack = 4000.f;
	const float RoomSettle = 1.5f;
	// Past this the human is swimming, gliding or carried, not jumping: the last safe position serves the regroup again.
	const float AirHoldLimit = 8.f;
	const float CrossingSettle = 1.f;
	const float SearchRetry = 1.f;
	const FString FollowOwner = "Follow";
	// The final boss builds its way over a void: a long fall there ends in a death volume, never on a floor.
	const float TemporaryFall = 800.f;
	const float TemporaryDrop = 400.f;
	const float TemporaryRise = 260.f;
	const float PlatformPatience = 4.f;
	const float TemporaryCooldown = 1.5f;

	AHazePlayerCharacter Player;
	TArray<FItoTrailPoint> Trail;
	float TrailTimer = 0.f;
	float FarTime = 0.f;
	float AirborneTime = 0.f;
	float Cooldown = 0.f;
	FString Section = "";
	FVector LastHumanLocation;
	AActor HumanRide;
	FVector HumanRideStart;
	bool bHasHumanLocation = false;
	bool bHumanWasDead = false;
	bool bHumanWasInCutscene = false;
	bool bHumanCloneWasActive = false;
	bool bWasLoading = false;
	FString TransitionReason = "";
	FVector TransitionAnchor;
	float TransitionStable = 0.f;
	FVector LastRecovery;
	float LastRecoveryAt = -100.f;
	bool bWasBusy = false;
	TArray<FItoTrailPoint> Path;
	int PathIndex = 0;
	bool bHumanAirborne = false;
	float HumanAirSince = 0.f;
	bool bHumanJumped = false;
	int PathSerial = 0;
	int JumpedSerial = 0;
	int JumpAttempts = 0;
	float JumpedAt = -100.f;
	float DashedAt = -100.f;
	int StuckSerial = -2;
	bool bWalking = false;
	float BestDistance = 0.f;
	float StuckTime = 0.f;
	AActor SharedFloor;
	FVector FloorLocation;
	FVector FloorForward;
	float LastFloorMotion = -10.f;
	FItoTrailPoint OwnLanding;
	FVector LandingUp;
	FVector TrailUp;
	float InitTime = 0.f;
	FString InitWait = "";
	FString Mode = "";
	FVector Course;
	float OwnSideRetry = -100.f;
	FString Room = "";
	FString CandidateRoom = "";
	float CandidateSince = 0.f;
	FItoRecallArrival Arrival;
	FString Crossing = "";
	FVector CrossingAnchor;
	float CrossingStable = 0.f;
	const float PassageCheck = 0.5f;
	TArray<FVector> Passage;
	int PassageIndex = 0;
	float PassageRetry = 0.f;
	bool bTemporaryGround = false;
	bool bQuietPace = false;
	float PlatformWait = 0.f;
	float FollowSpeed = 1.f;
	float HumanGroundSpeed = 0.f;
	FVector LastStand;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkActivation ShouldActivate() const
	{
		// Protection lapses only in real cutscenes, so their scripted deaths play; in-game level sequences stay protected.
		if (!ItoSolo::IsCompanion(Player) || Player.bIsControlledByCutscene)
			return EHazeNetworkActivation::DontActivate;
		return EHazeNetworkActivation::ActivateLocal;
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkDeactivation ShouldDeactivate() const
	{
		if (!ItoSolo::IsCompanion(Player) || Player.bIsControlledByCutscene)
			return EHazeNetworkDeactivation::DeactivateLocal;
		return EHazeNetworkDeactivation::DontDeactivate;
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		AddPlayerInvulnerability(Player, this);
		// KillPlayer only checks CanDie, not invulnerability; blocking the death tag keeps scripted kills off the companion.
		Player.BlockCapabilities(n"CanDie", this);
		InvalidateTrail("companion activated");
		TrailUp = FVector::ZeroVector;
		InitTime = 0.f;
		InitWait = "";
		FarTime = 0.f;
		AirborneTime = 0.f;
		// The human's position seen in an earlier companion role is another character's: a switch is not a teleport.
		bHasHumanLocation = false;
		// Each character keeps its own instance: a section or room from its last companion role is not a level transition.
		Section = "";
		Room = "";
		CandidateRoom = "";
		TransitionReason = "";
		Crossing = "";
		Passage.Empty();
		Arrival.bActive = false;
		ItoLog::Info("Companion", ItoLog::PlayerName(Player) + " is the companion (invulnerable, gameplay hazards blocked, walks after the human past "
			+ int(NearDistance()) + " uu, regroups past " + CVar_ItoCompanionFollow.GetInt() + " uu)");
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		RemovePlayerInvulnerability(Player, this);
		Player.UnblockCapabilities(n"CanDie", this);
		if (Player.bIsControlledByCutscene && ItoAssist::HoldsPosition(Player))
			ItoAssist::LeavePosition("a cutscene took " + ItoLog::PlayerName(Player));
		ItoRecall::EndForcedLetGo(true);
		ReleaseDoorAttack();
		StopWalking("no longer the companion", "");
		ItoLog::Info("Companion", ItoLog::PlayerName(Player) + " is no longer the companion");
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		AHazePlayerCharacter Human = Player.OtherPlayer;
		if (Human == nullptr)
			return;
		Cooldown -= DeltaTime;
		WatchHuman(Human);
		ItoRecall::EndForcedLetGo();
		if (bDoorAttackHeld && Time::GetGameTimeSeconds() - DoorPressedAt > DoorPressTime)
			ReleaseDoorAttack();
		if (HoldWhileRestoring(Human, DeltaTime))
			return;
		StepRecall(Human);
		StepTransition(Human, DeltaTime);
		if (Player.GetActiveLevelSequenceActor() != nullptr && !ItoInteractiveSequence::LeavesFree(Player))
		{
			ItoAuthority::PublishOwner(EItoCompanionMode::Cutscene, "level sequence", false, false, "");
			StopWalking("a level sequence drives the companion", "Wait");
			return;
		}
		if (RecoverSwing())
			return;
		if (ItoMinigames::HoldsCompanion())
		{
			ItoAuthority::PublishOwner(EItoCompanionMode::Puzzle, "the game (minigame)", false, false, "");
			StopWalking("a minigame holds the companion", "Wait");
			return;
		}
		if (ItoContext::RidingPlatform())
		{
			ItoAuthority::PublishOwner(EItoCompanionMode::ScriptedTransport, "platform ride", false, false, "");
			if (Mode != "Platform")
				InvalidateTrail("riding a platform");
			StopWalking("the platform carries the companion", "Platform");
			return;
		}
		if (TrailUp.IsZero())
			TrailUp = Human.MovementWorldUp;
		else if (!TrailUp.Equals(Human.MovementWorldUp, 0.1f))
		{
			TrailUp = Human.MovementWorldUp;
			InvalidateTrail("gravity changed");
			NoteTransition("a gravity change");
		}
		if (OnMovingFloor(Human))
		{
			ItoAuthority::PublishOwner(EItoCompanionMode::ScriptedTransport, "shared moving floor", false, false, "");
			if (Mode != "Ride")
				InvalidateTrail("shared moving floor");
			StopWalking("standing on a shared moving floor", "Ride");
			return;
		}
		RecordTrail(Human, DeltaTime);
		RecordPath(Human);
		ItoSwim::Record(Human);
		TrackTemporaryGround(Human, DeltaTime);
		if (ItoHopscotch::WatchTraversal(Human, Player, DeltaTime))
			BeginHopscotchCrossing(Human);
		if (FollowContextualClaim(Human, DeltaTime))
			return;

		ItoAssist::EndAutomaticTaskIfOff();
		const bool bBusy = ItoAssist::IsBusy();
		if (bBusy != bWasBusy)
		{
			bWasBusy = bBusy;
			ItoLog::Info("Companion", bBusy ? "follow suspended: " + ItoAssist::Describe() + " (owner " + ItoAssist::OwnerName() + ")"
				: (ItoAssist::HoldsPosition(Player) ? "task ended; the companion keeps its position: " + ItoAssist::DescribeStation() : "follow resumed"));
		}
		if (bBusy && FallingDuringTask(Human))
			return;
		if (bBusy || !CanReposition(Human))
		{
			ItoAuthority::PublishOwner(bBusy ? EItoCompanionMode::Puzzle : RestingMode(Human), bBusy ? "task " + ItoAssist::Describe() : "the game (" + RestingModeName(Human) + ")",
				false, true, "");
			FarTime = 0.f;
			AirborneTime = 0.f;
			StopWalking(bBusy ? "task " + ItoAssist::Describe() : "repositioning not allowed now", bBusy ? "Task" : "Wait");
			return;
		}

		UHazeMovementComponent RiderMovement = UHazeMovementComponent::Get(Player);
		if (RiderMovement != nullptr && RiderMovement.IsGrounded() && ItoCompanionTrail::IsUsableFloor(RiderMovement.DownHit.Actor))
		{
			OwnLanding.Floor = RiderMovement.DownHit.Actor;
			OwnLanding.Location = Player.ActorLocation;
			OwnLanding.Rotation = Player.ActorRotation;
			OwnLanding.Section = Section;
			LandingUp = Player.MovementWorldUp;
		}
		if (EscapeChase(Human))
			return;
		const FString Invalid = InvalidPhysicalState(Human, DeltaTime);
		if (!Invalid.IsEmpty())
		{
			if (ItoAssist::HoldsPosition(Player))
				ItoAssist::LeavePosition("a real fall or stuck state, not an intended position: " + Invalid);
			ItoAuthority::PublishOwner(EItoCompanionMode::Recovery, "generic recovery", false, true, Invalid);
			StopWalking("invalid physical state", "Reunite");
			Recover(Human, Invalid);
			return;
		}
		if (HoldStation(Human, DeltaTime))
			return;
		if (AssistDoor(Human, DeltaTime))
			return;
		if (AssistCastleCombat(Human, DeltaTime))
			return;
		if (!SharesGravity(Human))
		{
			FString Need;
			if (ItoGravity::NeedsOwnSurface(Player, Human, Need) || (IsPlaneLocked(Player) && IsPlaneLocked(Human)))
			{
				RegroupOnOwnSide(Human, DeltaTime);
				return;
			}
			StopWalking("different gravity surfaces", "Wait");
			TakeHumanGravityWhenLeft(Human, DeltaTime);
			return;
		}
		ItoAuthority::PublishOwner(EItoCompanionMode::Exploration, ItoConfig::IsOn(ItoConfig::SmartFollow) ? "Smart Follow" : "waiting (Smart Follow off)", true, true, "");
		ItoMoleChase::KeepLane(Player, Human);
		if (ItoConfig::IsOn(ItoConfig::SmartFollow) && ItoMoleChase::RidesStuckMole(Player))
		{
			SetFollowMode("Bounce", "the stuck mole takes both characters down the shaft");
			bWalking = true;
			ItoMoleChase::BounceOnMole(Player, FollowOwner);
			return;
		}
		if (ItoMicrophoneChase::RidesRail(Player))
		{
			FarTime = 0.f;
			StopWalking("the rail carries the companion", "Rail");
			return;
		}
		if (ItoConfig::IsOn(ItoConfig::SmartFollow) && FollowPassage(Human, DeltaTime))
			return;
		if (SwimAfterHuman(Human, DeltaTime))
			return;
		if (!Crossing.IsEmpty() && ItoConfig::IsOn(ItoConfig::SmartFollow))
		{
			WaitAcrossWall(Human, DeltaTime);
			return;
		}
		if (ItoConfig::IsOn(ItoConfig::SmartFollow))
			FollowHuman(Human, DeltaTime);
		else
			StopWalking("Smart Follow is off; the companion waits for a recall or regroup", "Wait");

		const float FollowDistance = CVar_ItoCompanionFollow.GetInt();
		const float Vertical = FMath::Abs(Above(Player.ActorLocation, Human.ActorLocation));
		if (FollowDistance <= 0.f || (Player.ActorLocation.Distance(Human.ActorLocation) < FollowDistance && (Vertical < FollowHeight || bWalking)))
		{
			FarTime = 0.f;
			return;
		}
		FarTime += DeltaTime;
		if (FarTime < FarTimeBeforeTeleport || Cooldown > 0.f || AwaitingArrival() || RegroupWaits(Human))
			return;
		FItoTrailPoint Target;
		FString Why = "no valid trail point in " + Section;
		if (!PickTrailPoint(Human, Target, false) && !FindMeetingPoint(Human, Target, Why))
		{
			ItoLog::Limited("companion:notarget", 10.f, "Companion", "far from the human, " + int(Player.ActorLocation.Distance(Human.ActorLocation)) + " uu away and "
				+ int(Vertical) + " uu apart vertically, and no safe meeting point yet: " + Why);
			return;
		}
		StopWalking("too far to walk", "Reunite");
		MoveTo(Target, "left " + int(Player.ActorLocation.Distance(Human.ActorLocation)) + " uu behind the human");
	}

	// The original swimming moves it; the human's path in the water replaces the ground path, its floors and its regroup spots.
	bool SwimAfterHuman(AHazePlayerCharacter Human, float DeltaTime)
	{
		UItoSwimState Swim = UItoSwimState::Get();
		const bool bHere = ItoSwim::InWater(Player);
		const bool bThere = ItoSwim::InWater(Human);
		if (Swim == nullptr || (!bHere && !bThere))
			return false;
		const float FollowDistance = CVar_ItoCompanionFollow.GetInt();
		const float Distance = Player.ActorLocation.Distance(Human.ActorLocation);
		const bool bFar = FollowDistance > 0.f && Distance > FollowDistance;
		if (!bHere)
		{
			Swim.ShoreTime += DeltaTime;
			if (!bFar && Swim.ShoreTime < ItoSwim::ShoreLimit)
				return false;
			RegroupInWater(Human, "left on the shore, " + int(Distance) + " uu from the swimming human");
			return true;
		}
		Swim.ShoreTime = 0.f;
		if (!ItoConfig::IsOn(ItoConfig::SmartFollow))
		{
			StopWalking("Smart Follow is off; the companion floats where it is", "Wait");
			return true;
		}
		const float Near = NearDistance();
		if (bThere && Distance < (bWalking ? Near * StopFraction : Near))
		{
			StopWalking("swimming beside the human", "Swim");
			ItoSwim::Restart();
			return true;
		}
		ItoAssist::NoteActivity("Swimming");
		SetFollowMode("Swim", "swims after the human, " + int(Distance) + " uu away");
		if (!bWalking)
			ItoSwim::Restart();
		bWalking = true;
		const FVector Destination = ItoSwim::Target(Player, Human);
		ItoCompanionMove::MoveToward(FollowOwner, "swimming after the human", Destination, false, bThere ? Near * StopFraction : 40.f);
		FarTime = bFar ? FarTime + DeltaTime : 0.f;
		const bool bStuck = ItoSwim::IsStuck(Player.ActorLocation.Distance(Destination), DeltaTime);
		if (!bStuck && FarTime < FarTimeBeforeTeleport)
			return true;
		const FString Why = bStuck ? "no way through the water" : "left " + int(Distance) + " uu behind the human";
		if (bThere)
		{
			RegroupInWater(Human, Why);
			return true;
		}
		FItoTrailPoint Ashore;
		FString Refusal;
		if (Cooldown <= 0.f && !RegroupWaits(Human) && (PickTrailPoint(Human, Ashore, false) || FindMeetingPoint(Human, Ashore, Refusal)))
			MoveTo(Ashore, "regroup out of the water, " + Why);
		return true;
	}

	bool RegroupInWater(AHazePlayerCharacter Human, FString Why)
	{
		FItoTrailPoint Spot;
		FString Refusal;
		if (Cooldown > 0.f || IsPlayerDead(Human))
			return false;
		if (!ItoSwim::RegroupSpot(Player, Human, Spot.Location, Refusal))
		{
			ItoLog::Limited("companion:water", 10.f, "Companion", Why + "; regroup in the water waits: " + Refusal);
			return false;
		}
		Spot.Rotation = Human.ActorRotation;
		Spot.Section = Section;
		if (!MoveTo(Spot, "regroup on the human's swim path: " + Why))
			return false;
		UItoSwimState::Get().LastRegroup = Why;
		ItoSwim::Restart();
		return true;
	}

	// A swimming human has no floor beside it, so the command is answered on its swim path and confirmed by the teleport itself.
	void RecallInWater(AHazePlayerCharacter Human, UItoRecallState Recall)
	{
		if (ItoSwim::InWater(Player) && Player.ActorLocation.Distance(Human.ActorLocation) < ItoSwim::FarthestSpot)
		{
			ItoRecall::Finish(Recall, "the companion already swims " + int(Player.ActorLocation.Distance(Human.ActorLocation)) + " uu away and is free; no teleport");
			return;
		}
		Cooldown = 0.f;
		if (RegroupInWater(Human, "companion recall requested by " + Recall.Source))
			ItoRecall::Finish(Recall, "the companion swims on the human's path, " + int(Player.ActorLocation.Distance(Human.ActorLocation)) + " uu away");
		else
			ItoRecall::Wait(Recall, "no clear spot on the human's swim path yet");
	}

	const float DoorReach = 300.f;
	const float DoorAssistRange = 2500.f;
	const float DoorAttackInterval = 0.35f;
	const float DoorPressTime = 0.1f;
	float DoorAttackWait = 0.f;
	float DoorPressedAt = -100.f;
	bool bDoorAttackHeld = false;

	// A scripted one-frame action is not seen as started, so the attack is a short press: Active, then Inactive.
	void ReleaseDoorAttack()
	{
		if (!bDoorAttackHeld)
			return;
		bDoorAttackHeld = false;
		Player.SetCapabilityActionState(ActionNames::CastleAbilityPrimary, EHazeActionState::Inactive);
	}

	// The human attacks a breakable dungeon door: the companion walks up to it and uses its basic attack until the door breaks.
	bool AssistDoor(AHazePlayerCharacter Human, float DeltaTime)
	{
		AActor Door = ItoCastleDoors::Target();
		if (Door == nullptr || IsPlayerDead(Human) || Door.ActorLocation.Distance(Player.ActorLocation) > DoorAssistRange)
		{
			ReleaseDoorAttack();
			return false;
		}
		ItoAuthority::PublishOwner(EItoCompanionMode::Combat, "door assist", false, true, "");
		AttackInReach(Door, DoorReach, "Door", "the door the human attacks", "helping the human break " + Door.Name.ToString(), DeltaTime);
		return true;
	}

	// The Dungeon Crawler companion fights the live enemies near the human like a second player, after survival, the chase,
	// tasks and doors; only the basic attack is pressed, so the original combo timing, cooldowns and reach apply.
	bool AssistCastleCombat(AHazePlayerCharacter Human, float DeltaTime)
	{
		if (ItoCastleChase::IsActive() || !ItoConfig::IsOn(ItoConfig::AutoCompanion) || IsPlayerDead(Human))
		{
			ItoCastleCombat::Release(ItoCastleChase::IsActive() ? "the giant doll chase comes first" : "the human is dead or Automatic Companion is off");
			return false;
		}
		ACastleEnemy Enemy = ItoCastleCombat::Target(Player, Human);
		if (Enemy == nullptr)
			return false;
		ItoAuthority::PublishOwner(EItoCompanionMode::Combat, "castle combat", false, true, "");
		const bool bInReach = AttackInReach(Enemy, ItoCastleCombat::Reach(Player) + Enemy.CapsuleComponent.ScaledCapsuleRadius, "Combat",
			"the enemy " + Enemy.Name.ToString(), "fighting " + Enemy.Name.ToString(), DeltaTime);
		ItoCastleCombat::NoteApproach(bInReach);
		return true;
	}

	// Walks into reach of the target, faces it and gives its basic attack a short press every DoorAttackInterval. True in reach.
	bool AttackInReach(AActor Target, float Reach, FString ModeName, FString What, FString Why, float DeltaTime)
	{
		FVector ToTarget = Target.ActorLocation - Player.ActorLocation;
		ToTarget.Z = 0.f;
		if (ToTarget.Size() > Reach)
		{
			ReleaseDoorAttack();
			SetFollowMode(ModeName, Why);
			bWalking = true;
			ItoCompanionMove::MoveToward(FollowOwner, "walking to " + What, Target.ActorLocation, true, Reach * 0.8f);
			return false;
		}
		StopWalking("at " + What, ModeName);
		Player.SetActorRotation(FRotator(0.f, ToTarget.Rotation().Yaw, 0.f));
		DoorAttackWait -= DeltaTime;
		if (DoorAttackWait > 0.f)
			return true;
		DoorAttackWait = DoorAttackInterval;
		DoorPressedAt = Time::GetGameTimeSeconds();
		bDoorAttackHeld = true;
		Player.SetCapabilityActionState(ActionNames::CastleAbilityPrimary, EHazeActionState::Active);
		return true;
	}

	void SetFollowMode(FString NewMode, FString Why)
	{
		if (NewMode == Mode)
			return;
		ItoLog::Repeated("mode:" + Mode + ">" + NewMode, "Companion", "mode " + (Mode.IsEmpty() ? "none" : Mode) + " -> " + NewMode + ": " + Why);
		Mode = NewMode;
	}

	float NearDistance() const
	{
		if (ItoCastleChase::IsActive() || ItoMoleChase::IsRunning())
			return ChaseNear;
		return float(ItoConfig::AwayDistanceReference);
	}

	// Walks after the human along the human's own grounded path, with hysteresis: it starts past the near distance and
	// stops at a fraction of it, so small movements of the human never make it shuffle.
	void FollowHuman(AHazePlayerCharacter Human, float DeltaTime)
	{
		UItoRecallState Recall = UItoRecallState::Get();
		if (Recall != nullptr && Recall.bPending)
		{
			StopWalking("a companion recall is pending", "Recall");
			return;
		}
		const float Near = NearDistance();
		const FVector Offset = Human.ActorLocation - Player.ActorLocation;
		const float Distance = Math::ConstrainVectorToPlane(Offset, Player.MovementWorldUp).Size();
		const float Vertical = FMath::Abs(Offset.DotProduct(Player.MovementWorldUp));
		if (ItoCompanionMove::IsMoving() && !ItoCompanionMove::IsMoving(FollowOwner))
			return;
		if (!bWalking)
		{
			if (Distance < Near && Vertical < FollowHeight)
			{
				SetFollowMode("Idle", "within " + int(Near) + " uu of the human");
				return;
			}
			StartWalking(Human, Distance);
		}
		else if (Distance < Near * StopFraction && Vertical < StepHeight * 3.f)
		{
			StopWalking("reached the human (" + int(Distance) + " uu)", "Idle");
			return;
		}
		FItoTrailPoint Target;
		const bool bOnPath = NextWaypoint(Human, Target);
		const FVector Destination = bOnPath ? Target.Location : Human.ActorLocation;
		const int Serial = bOnPath ? Target.Serial : -1;
		if (bTemporaryGround && WaitsForPlatform(Human, Destination, bOnPath ? Target.Floor : HumanFloor(Human), Serial, DeltaTime))
			return;
		bQuietPace = ItoCompanionMove::KeepsQuietPace(Human.IsAnyCapabilityActive(n"MoleStealth"), Distance, SprintDistance);
		const bool bSprint = !bQuietPace && (Distance > SprintDistance || ItoCastleChase::IsActive() || ItoMoleChase::IsRunning() || HumanOutrunsWalk(Distance, Near));
		ItoCompanionMove::MoveToward(FollowOwner, bOnPath ? "walking the human's path" : "walking straight to the human", Destination,
			bSprint, bOnPath ? 40.f : Near * StopFraction, SpeedFor(Distance, Near, bSprint, DeltaTime), Distance);
		PlanJump(Destination, bOnPath && Target.bAfterJump, Serial);
		DashOverGap(Destination);
		WatchProgress(Human, Destination, Serial, DeltaTime);
	}

	bool HumanOutrunsWalk(float Distance, float Near) const
	{
		UItoMoveState Move = UItoMoveState::Get();
		return Move != nullptr && Move.WalkBase > 1.f && Distance > Near && HumanGroundSpeed > Move.WalkBase * 1.35f;
	}

	// Only the follow is sped up; the chases (the mole chase manager paces both characters), tasks, combat, claims and every other owner keep the original speeds.
	float SpeedFor(float Distance, float Near, bool bSprint, float DeltaTime)
	{
		UItoMoveState Move = UItoMoveState::Get();
		float Wanted = 1.f;
		if (Move != nullptr && !ItoCastleChase::IsActive() && !ItoMoleChase::IsRunning())
			Wanted = ItoCompanionMove::FollowFactor(Distance, Near, SprintDistance, HumanGroundSpeed, bSprint ? Move.SprintBase : Move.WalkBase);
		if (bTemporaryGround || bQuietPace)
			Wanted = FMath::Min(Wanted, ItoCompanionMove::NormalFactor);
		FollowSpeed = FMath::FInterpTo(FollowSpeed, Wanted, DeltaTime, 3.f);
		return FollowSpeed;
	}

	AActor HumanFloor(AHazePlayerCharacter Human) const
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Human);
		return Movement != nullptr && Movement.IsGrounded() ? Movement.DownHit.Actor : nullptr;
	}

	// Recorded points ride their platform; the ground counts as temporary while either character last stood on such a platform.
	void TrackTemporaryGround(AHazePlayerCharacter Human, float DeltaTime)
	{
		for (FItoTrailPoint& Point : Path)
			ItoCompanionTrail::Update(Point);
		for (FItoTrailPoint& Point : Trail)
			ItoCompanionTrail::Update(Point);
		AActor Theirs = HumanFloor(Human);
		if (Theirs != nullptr)
		{
			const float Speed = Math::ConstrainVectorToPlane(Human.ActorVelocity, Human.MovementWorldUp).Size();
			HumanGroundSpeed = FMath::FInterpTo(HumanGroundSpeed, Speed, DeltaTime, 4.f);
		}
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		AActor Mine = Movement != nullptr && Movement.IsGrounded() ? Movement.DownHit.Actor : nullptr;
		if (Mine != nullptr)
			LastStand = Player.ActorLocation;
		const bool bTouches = ItoCompanionTrail::IsTemporary(Theirs) || ItoCompanionTrail::IsTemporary(Mine);
		if (bTouches != bTemporaryGround && (bTouches || (Theirs != nullptr && Mine != nullptr)))
		{
			bTemporaryGround = bTouches;
			PlatformWait = 0.f;
			ItoLog::Info("Companion", bTouches ? "temporary platforms: the companion waits for each one, keeps its points on them and recovers early from a fall"
				: "back on permanent ground");
		}
	}

	// The next platform is not there yet, or the way to it cannot be jumped: the companion stands where it is until it can go on.
	bool WaitsForPlatform(AHazePlayerCharacter Human, FVector Destination, AActor NextFloor, int Serial, float DeltaTime)
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		if (Movement == nullptr || !Movement.IsGrounded())
			return false;
		AActor Mine = Movement.DownHit.Actor;
		FString Why = "";
		if (ItoCompanionTrail::IsStillMoving(Mine))
			Why = "riding " + Mine.Name.ToString() + " until it stops";
		else if (NextFloor != Mine && ItoCompanionTrail::IsStillMoving(NextFloor))
			Why = "waiting for " + NextFloor.Name.ToString() + " to arrive";
		else if (NextFloor == nullptr && IsEdgeAhead(Destination - Player.ActorLocation))
			Why = "waiting for the human to land";
		else
		{
			const FVector Offset = Destination - Player.ActorLocation;
			const float Flat = Math::ConstrainVectorToPlane(Offset, Player.MovementWorldUp).Size();
			const bool bTooFar = Flat > GapReach || Offset.DotProduct(Player.MovementWorldUp) > TemporaryRise;
			if (bTooFar && IsEdgeAhead(Offset))
				Why = "no jumpable way to the next platform yet";
		}
		if (Why.IsEmpty())
		{
			PlatformWait = 0.f;
			return false;
		}
		PlatformWait += DeltaTime;
		ItoAssist::NoteActivity("Platforms: " + Why);
		ItoCompanionMove::Release(FollowOwner, Why);
		SetFollowMode("Platform wait", Why);
		if (PlatformWait > PlatformPatience)
			WatchProgress(Human, Destination, Serial, DeltaTime);
		else
			StuckTime = 0.f;
		return true;
	}

	void StartWalking(AHazePlayerCharacter Human, float Distance)
	{
		bWalking = true;
		FollowSpeed = 1.f;
		PlatformWait = 0.f;
		StuckTime = 0.f;
		BestDistance = BIG_NUMBER;
		PathIndex = NearestPathIndex();
		SetFollowMode("Follow", "the human is " + int(Distance) + " uu away (near distance " + int(NearDistance()) + "), " + Path.Num() + " path point(s)");
	}

	void StopWalking(FString Why, FString NextMode)
	{
		EndPassage(Why);
		SetFollowMode(NextMode, Why);
		if (!bWalking)
			return;
		bWalking = false;
		ItoCompanionMove::Release(FollowOwner, Why);
	}

	// A door the human's plate opened is a walkable way the human never walked (Cody can blink through its bars). The
	// companion takes it instead; the stuck regroup in WatchProgress stays the fallback.
	bool FollowPassage(AHazePlayerCharacter Human, float DeltaTime)
	{
		UItoRecallState Recall = UItoRecallState::Get();
		if (Recall != nullptr && Recall.bPending)
			return EndPassage("a companion recall is pending");
		if (Passage.Num() == 0)
		{
			PassageRetry -= DeltaTime;
			if (PassageRetry > 0.f)
				return false;
			PassageRetry = PassageCheck;
			if (!StartPassage(Human))
				return false;
		}
		if (!ItoCastleDoors::BlinkDoorHolds(Human))
			return EndPassage("the human left the plate room or the door closed");
		while (PassageIndex < Passage.Num()
			&& Math::ConstrainVectorToPlane(Passage[PassageIndex] - Player.ActorLocation, Player.MovementWorldUp).Size() <= WaypointReached)
		{
			++PassageIndex;
			BestDistance = BIG_NUMBER;
			StuckTime = 0.f;
		}
		if (PassageIndex >= Passage.Num())
		{
			PathIndex = NearestPathIndex();
			SetFollowMode("Follow", "through the opened door");
			return EndPassage("through the door, " + int(Player.ActorLocation.Distance(Human.ActorLocation)) + " uu from the human; Smart Follow resumes");
		}
		const FVector Destination = Passage[PassageIndex];
		ItoCompanionMove::MoveToward(FollowOwner, "walking through the opened door", Destination, Player.ActorLocation.Distance(Human.ActorLocation) > SprintDistance, 40.f);
		WatchProgress(Human, Destination, -100 - PassageIndex, DeltaTime);
		return true;
	}

	bool StartPassage(AHazePlayerCharacter Human)
	{
		TArray<FVector> Route;
		if (!ItoCastleDoors::BlinkDoorRoute(Player, Human, Route))
			return false;
		FString Blocked = "";
		if (!PassageClear(Route, Blocked))
		{
			ItoLog::Limited("companion:passage", 10.f, "Passage", "the opened " + ItoCastleDoors::BlinkDoorName + " passage is blocked " + Blocked
				+ "; normal follow and its regroup handle the crossing");
			return false;
		}
		Passage = Route;
		PassageIndex = 0;
		Crossing = "";
		bWalking = true;
		StuckTime = 0.f;
		BestDistance = BIG_NUMBER;
		SetFollowMode("Passage", "the human's plate opened " + ItoCastleDoors::BlinkDoorName);
		FString Points = "";
		for (FVector Point : Passage)
			Points += (Points.IsEmpty() ? "" : " -> ") + ItoLog::Location(Point);
		ItoLog::Info("Passage", "companion " + ItoLog::PlayerName(Player) + " walks through the opened " + ItoCastleDoors::BlinkDoorName + " instead of the human's path across the bars: "
			+ ItoLog::Location(Player.ActorLocation) + " -> " + Points);
		return true;
	}

	// Every leg must be clear at knee height; the first waypoint is skipped when the second is already in a straight line.
	bool PassageClear(TArray<FVector>& Route, FString& OutBlocked) const
	{
		const FVector Lift = Player.MovementWorldUp * StepHeight * 2.f;
		FHitResult Hit;
		if (Route.Num() > 1 && !Probe(Player.ActorLocation + Lift, Route[1] + Lift, Hit))
			Route.RemoveAt(0);
		else if (Probe(Player.ActorLocation + Lift, Route[0] + Lift, Hit))
		{
			OutBlocked = "before its first waypoint (" + ItoLog::Describe(Hit.Actor) + ")";
			return false;
		}
		for (int Index = 1; Index < Route.Num(); ++Index)
		{
			if (Probe(Route[Index - 1] + Lift, Route[Index] + Lift, Hit))
			{
				OutBlocked = "between waypoints " + Index + " and " + (Index + 1) + " (" + ItoLog::Describe(Hit.Actor) + ")";
				return false;
			}
		}
		return true;
	}

	bool EndPassage(FString Why)
	{
		if (Passage.Num() > 0)
			ItoLog::Info("Passage", "companion " + ItoLog::PlayerName(Player) + " leaves the door passage at waypoint " + PassageIndex + "/" + Passage.Num() + ": " + Why);
		Passage.Empty();
		PassageIndex = 0;
		return false;
	}

	int NearestPathIndex() const
	{
		int Best = Path.Num();
		float BestDistanceSq = BIG_NUMBER;
		for (int Index = 0; Index < Path.Num(); ++Index)
		{
			const float DistanceSq = Path[Index].Location.DistSquared(Player.ActorLocation);
			if (DistanceSq < BestDistanceSq)
			{
				BestDistanceSq = DistanceSq;
				Best = Index;
			}
		}
		return Best;
	}

	bool NextWaypoint(AHazePlayerCharacter Human, FItoTrailPoint& OutPoint)
	{
		while (PathIndex < Path.Num())
		{
			if (Path[PathIndex].bTemporary && !ItoCompanionTrail::Rejection(Path[PathIndex], Section).IsEmpty())
			{
				++PathIndex;
				BestDistance = BIG_NUMBER;
				continue;
			}
			FVector Offset = Path[PathIndex].Location - Player.ActorLocation;
			if (Math::ConstrainVectorToPlane(Offset, Player.MovementWorldUp).Size() > WaypointReached || FMath::Abs(Offset.DotProduct(Player.MovementWorldUp)) > StepHeight * 2.f)
				break;
			++PathIndex;
			BestDistance = BIG_NUMBER;
		}
		if (PathIndex >= Path.Num() || !ItoCompanionTrail::Rejection(Path[PathIndex], Section).IsEmpty())
			return false;
		OutPoint = Path[PathIndex];
		return true;
	}

	// Jumps only to get somewhere walking cannot: up a step, or across a missing floor where the human jumped.
	void PlanJump(FVector Destination, bool bHumanJumpedThere, int Serial)
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		if (Movement == nullptr || !Movement.IsGrounded())
			return;
		const FVector Offset = Destination - Player.ActorLocation;
		const float Distance = Math::ConstrainVectorToPlane(Offset, Player.MovementWorldUp).Size();
		const bool bStep = Offset.DotProduct(Player.MovementWorldUp) >= StepHeight && Distance <= JumpReach;
		const bool bGap = !bStep && (bHumanJumpedThere || bTemporaryGround) && Distance <= (ItoMoleChase::IsRunning() ? ChaseGapReach : GapReach) && Distance > EdgeProbe && IsEdgeAhead(Offset);
		if (!bStep && !bGap)
			return;
		if (bTemporaryGround && Offset.DotProduct(Player.MovementWorldUp) > TemporaryRise)
			return;
		TryJump(Serial, Offset.DotProduct(Player.MovementWorldUp) > 180.f || (bGap && Distance > JumpReach * 0.75f),
			(bStep ? "step of " + int(Offset.DotProduct(Player.MovementWorldUp)) + " uu" : "gap where the human jumped, " + int(Distance) + " uu") + " toward " + ItoLog::Location(Destination));
	}

	// The human's air dash, for a gap the double jump alone would not cross in a chase.
	void DashOverGap(FVector Destination)
	{
		const float Since = ItoAssist::Now() - JumpedAt;
		if (!ItoMoleChase::IsRunning() || DashedAt >= JumpedAt || Since < DashAfter || Since > DashUntil)
			return;
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		const FVector Left = Math::ConstrainVectorToPlane(Destination - Player.ActorLocation, Player.MovementWorldUp);
		if (Movement == nullptr || Movement.IsGrounded() || Left.Size() < DashOver)
			return;
		DashedAt = ItoAssist::Now();
		ItoCompanionMove::Press(FollowOwner, ActionNames::MovementDash, 0.1f);
	}

	bool IsEdgeAhead(FVector Offset) const
	{
		const FVector Ahead = Player.ActorLocation + Math::ConstrainVectorToPlane(Offset, Player.MovementWorldUp).GetSafeNormal() * EdgeProbe;
		FHitResult Hit;
		return !Probe(Ahead + Player.MovementWorldUp * 60.f, Ahead - Player.MovementWorldUp * 200.f, Hit);
	}

	bool IsBlockedAhead(FVector Offset) const
	{
		const FVector From = Player.ActorLocation + Player.MovementWorldUp * StepHeight;
		FHitResult Hit;
		return Probe(From, From + Math::ConstrainVectorToPlane(Offset, Player.MovementWorldUp).GetSafeNormal() * ObstacleProbe, Hit);
	}

	bool Probe(FVector From, FVector To, FHitResult& OutHit) const
	{
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Player.OtherPlayer);
		return System::LineTraceSingle(From, To, ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, OutHit, true) && OutHit.bBlockingHit;
	}

	// One point of the path is never jumped at more than twice, so a jump that leads nowhere is not repeated.
	void TryJump(int Serial, bool bDouble, FString Reason)
	{
		const float Now = ItoAssist::Now();
		if (Now - JumpedAt < (ItoMoleChase::IsRunning() ? ChaseJumpCooldown : JumpCooldown))
			return;
		if (Serial != JumpedSerial)
		{
			JumpedSerial = Serial;
			JumpAttempts = 0;
		}
		if (JumpAttempts >= JumpsPerPoint)
			return;
		++JumpAttempts;
		JumpedAt = Now;
		ItoCompanionMove::Jump(FollowOwner, bDouble, Reason);
	}

	// No progress toward the waypoint: one jump if something is in the way, then a regroup through the validated teleport.
	void WatchProgress(AHazePlayerCharacter Human, FVector Destination, int Serial, float DeltaTime)
	{
		const float Remaining = Destination.Distance(Player.ActorLocation);
		if (Remaining < BestDistance - StuckProgress)
		{
			BestDistance = Remaining;
			StuckTime = 0.f;
			return;
		}
		StuckTime += DeltaTime;
		if (StuckTime > StuckJump && Serial != StuckSerial && IsBlockedAhead(Destination - Player.ActorLocation))
		{
			StuckSerial = Serial;
			TryJump(Serial, true, "no progress for " + StuckJump + " s with an obstacle ahead, " + int(Remaining) + " uu from the waypoint");
		}
		if (StuckTime < (ItoMoleChase::IsRunning() ? ChaseStuckRegroup : StuckRegroup) || Cooldown > 0.f || RegroupWaits(Human))
			return;
		if (ItoPadRoute::Takes(Player, Human) || ItoIceMeet::Takes(Player, Human))
			return;
		ItoContext::NoteStuck("no progress for " + int(StuckTime) + " s at " + ItoLog::Location(Player.ActorLocation));
		FItoTrailPoint Target;
		FString Why = "";
		if (!PickTrailPoint(Human, Target, false) && !FindMeetingPoint(Human, Target, Why))
		{
			ItoLog::Limited("companion:stuck", 10.f, "Companion", "stuck " + int(StuckTime) + " s and no validated regroup point yet: " + Why);
			return;
		}
		StopWalking("stuck " + int(StuckTime) + " s at " + ItoLog::Location(Player.ActorLocation), "Reunite");
		MoveTo(Target, "regroup: no walkable way to the human found");
	}

	// Dense grounded points of the human; a point reached after the human was airborne is marked, so the companion jumps there too.
	void RecordPath(AHazePlayerCharacter Human)
	{
		UHazeMovementComponent HumanMovement = UHazeMovementComponent::Get(Human);
		if (HumanMovement == nullptr || IsPlayerDead(Human) || Human.bIsControlledByCutscene)
			return;
		if (!HumanMovement.IsGrounded())
		{
			if (!bHumanAirborne)
				HumanAirSince = ItoAssist::Now();
			bHumanAirborne = true;
			return;
		}
		if (bHumanAirborne && ItoAssist::Now() - HumanAirSince >= JumpAirTime)
			bHumanJumped = true;
		bHumanAirborne = false;
		AActor Floor = HumanMovement.DownHit.Actor;
		if (!ItoCompanionTrail::IsUsableFloor(Floor) || Human.GetAttachParentActor() != nullptr)
			return;
		if (Path.Num() > 0 && Path[Path.Num() - 1].Location.Distance(Human.ActorLocation) < PathSpacing)
			return;
		if (HumanInsideGeometry(Human))
		{
			BeginCrossing(Human);
			return;
		}
		FItoTrailPoint Point;
		Point.Location = Human.ActorLocation;
		Point.Rotation = Human.ActorRotation;
		Point.Floor = Floor;
		Point.Section = ItoCompanionTrail::SectionOf(Floor);
		if (Point.Section.IsEmpty())
			Point.Section = Section;
		Point.Serial = ++PathSerial;
		ItoCompanionTrail::Attach(Point, HumanMovement.DownHit.Component);
		Point.bAfterJump = bHumanJumped;
		bHumanJumped = false;
		Path.Add(Point);
		if (Path.Num() > PathLength)
		{
			Path.RemoveAt(0);
			PathIndex = FMath::Max(PathIndex - 1, 0);
		}
	}

	// The human when it stands on a usable floor outside walls, otherwise its last grounded point in this section: a recall or a
	// regroup while the human jumps, falls, walks through a wall or is carried by a mechanism still lands somewhere safe.
	bool SafeAnchor(AHazePlayerCharacter Human, FVector& OutAnchor, FString& OutWhich) const
	{
		UHazeMovementComponent HumanMovement = UHazeMovementComponent::Get(Human);
		if (HumanMovement != nullptr && HumanMovement.IsGrounded() && Human.GetAttachParentActor() == nullptr && !HumanInsideGeometry(Human))
		{
			OutAnchor = Human.ActorLocation;
			OutWhich = "the human";
			return true;
		}
		for (int Index = Path.Num() - 1; Index >= 0; --Index)
		{
			if (!ItoCompanionTrail::Rejection(Path[Index], Section).IsEmpty() || Path[Index].Location.Distance(Human.ActorLocation) > SafeAnchorReach)
				continue;
			OutAnchor = Path[Index].Location;
			OutWhich = "the human's last safe position";
			return true;
		}
		return false;
	}

	// The gravity the companion has at the destination: the human's when the boots can take it or both already share it.
	FVector MeetingUp(AHazePlayerCharacter Human) const
	{
		return ItoGravity::HasBoots(Player) || SharesGravity(Human) ? Human.MovementWorldUp : Player.MovementWorldUp;
	}

	// Spots next to the human (or its last safe position) first, then the human's own path; the same validation serves follow,
	// recovery and the recall command.
	bool FindMeetingPoint(AHazePlayerCharacter Human, FItoTrailPoint& OutPoint, FString& OutWhy)
	{
		FVector Anchor;
		FString Which;
		if (!SafeAnchor(Human, Anchor, Which))
		{
			OutWhy = "the human is airborne and left no safe position in " + Section + " yet";
			return false;
		}
		const FVector Up = MeetingUp(Human);
		FString LastReason = "no candidate";
		int Rejected = 0;
		FVector Spot;
		for (FVector Candidate : ItoRecall::Candidates(Human, Anchor))
		{
			if (ItoRecall::ValidateSpot(Player, Up, Anchor, Candidate, Section, true, Spot, LastReason))
			{
				OutPoint.Location = Spot;
				OutPoint.Rotation = Human.ActorRotation;
				OutPoint.Section = Section;
				return true;
			}
			++Rejected;
		}
		for (int Index = Trail.Num() - 1; Index >= 0; --Index)
		{
			if (!ItoCompanionTrail::Rejection(Trail[Index], Section).IsEmpty() || Trail[Index].Location.Distance(Anchor) > 1500.f
				|| Trail[Index].Location.Distance(Human.ActorLocation) < MinSeparation)
				continue;
			if (ItoRecall::ValidateSpot(Player, Up, Anchor, Trail[Index].Location, Section, false, Spot, LastReason))
			{
				OutPoint = Trail[Index];
				OutPoint.Location = Spot;
				return true;
			}
			++Rejected;
		}
		OutWhy = "" + Rejected + " spot(s) rejected near " + Which + ", last: " + LastReason;
		return false;
	}

	// The nearest checkpoint of the companion's character in this section, on whatever gravity it was placed with.
	bool AreaCheckpoint(AHazePlayerCharacter Human, FItoTrailPoint& OutTarget, FVector& OutUp) const
	{
		UPlaneLockUserComponent Lock = IsPlaneLocked(Player) ? UPlaneLockUserComponent::Get(Player) : nullptr;
		TArray<AActor> Found;
		Gameplay::GetAllActorsOfClass(ACheckpoint::StaticClass(), Found);
		float Best = ItoGravity::CheckpointReach;
		for (AActor Actor : Found)
		{
			ACheckpoint Checkpoint = Cast<ACheckpoint>(Actor);
			FVector Location;
			FRotator Rotation;
			FString Why;
			if (Checkpoint == nullptr || !IsOwnCheckpoint(Checkpoint, Checkpoint.ActorUpVector, Lock, Location, Rotation)
				|| Location.Distance(Human.ActorLocation) >= Best || !HasFloorBelow(Location, Why, nullptr, Checkpoint.ActorUpVector))
				continue;
			Best = Location.Distance(Human.ActorLocation);
			OutTarget.Location = Location;
			OutTarget.Rotation = Rotation;
			OutTarget.Section = Section;
			OutUp = ItoGravity::Axis(Checkpoint.ActorUpVector);
		}
		return Best < ItoGravity::CheckpointReach;
	}

	// Recall destinations in order: next to the human or its last safe position, a point of the human's recent path, a checkpoint
	// of the companion in this section, the companion's last reached checkpoint. A sequence that keeps the characters on different
	// gravity puts the companion at its own checkpoint first; elsewhere the companion takes the gravity of where it lands.
	FString RecallDestination(AHazePlayerCharacter Human, FItoTrailPoint& OutTarget, FVector& OutUp, FString& OutWhy)
	{
		FString Need;
		FString OwnWhy;
		if (ItoGravity::NeedsOwnSurface(Player, Human, Need) && NearestOwnCheckpoint(Human, ItoGravity::Required(Player), OutTarget, OwnWhy))
		{
			OutUp = ItoGravity::Required(Player);
			return "its own " + ItoGravity::Name(OutUp) + " gravity checkpoint (" + Need + ")";
		}
		OutUp = MeetingUp(Human);
		if (FindMeetingPoint(Human, OutTarget, OutWhy))
			return "a validated spot next to the human";
		if (AreaCheckpoint(Human, OutTarget, OutUp))
			return "the nearest checkpoint of " + ItoLog::PlayerName(Player) + " in " + Section;
		if (ReachedCheckpoint(Human, OutTarget, OutUp))
			return "its last reached checkpoint";
		OutWhy += (OwnWhy.IsEmpty() ? "" : "; " + OwnWhy) + "; no checkpoint of " + ItoLog::PlayerName(Player) + " with a floor in " + Section;
		return "";
	}

	// The command's work: let go of what the companion does, then bring it to the first safe destination of a fixed order.
	void StepRecall(AHazePlayerCharacter Human)
	{
		UItoRecallState Recall = UItoRecallState::Get();
		if (Recall == nullptr || !Recall.bPending)
		{
			Arrival.bActive = false;
			return;
		}
		if (ItoRecall::SwitchAnswers(Recall, Player))
		{
			Arrival.bActive = false;
			return;
		}
		ItoRecall::Retarget(Recall, Player);
		if (ItoRecall::DropsAutomatic(Recall, "while it waited"))
		{
			Arrival.bActive = false;
			return;
		}
		if (Arrival.Request != Recall.Count)
		{
			Arrival.Request = Recall.Count;
			Arrival.Tries = 0;
			Arrival.bActive = false;
		}
		if (Arrival.bActive)
		{
			ConfirmArrival(Human, Recall);
			return;
		}
		const FString Blocker = ItoRecall::Blocker(Player, Human);
		if (!Blocker.IsEmpty())
		{
			ItoRecall::Wait(Recall, Blocker);
			return;
		}
		if (ItoRecall::Expired(Recall))
			return;
		const EItoSeatedRecall Seated = ItoRecall::Seated(Player, Human);
		if (Seated == EItoSeatedRecall::StaleSeat)
		{
			ItoRecall::Defer(Recall, "a seat on a vehicle the level retired is stale (" + ItoVehicles::Describe(Human) + "; " + ItoVehicles::Describe(Player)
				+ "); waiting for its original release, no teleport");
			return;
		}
		if (Seated == EItoSeatedRecall::SameVehicle)
		{
			ItoRecall::Finish(Recall, "the companion rides with the human in the same vehicle (" + ItoVehicles::Describe(Player) + "; " + ItoVehicles::Describe(Human) + "); no teleport");
			return;
		}
		if (Seated == EItoSeatedRecall::SeparateVehicles)
		{
			ItoRecall::Finish(Recall, "not regrouped: the companion keeps its own seat (" + ItoVehicles::Describe(Player) + ") while the human has another ("
				+ ItoVehicles::Describe(Human) + "); separate vehicles, no teleport and no dismount");
			return;
		}
		if (ItoGardenPlant::IsTransformed(Player))
		{
			ItoGardenPlant::AskToLeave(ItoGardenPlant::PlantOf(Player));
			ItoRecall::Wait(Recall, "waiting for Cody to leave the plant by its own exit");
			return;
		}
		UObject Held = ItoControl::HeldMechanism(Player, GetAttributeObject(n"DoubleInteraction"));
		if (!ItoRecall::Released(Recall, Player, Held))
		{
			ItoRecall::Defer(Recall, "waiting for the companion to let go of " + (Held != nullptr ? ItoLog::Describe(Held) : ItoAssist::Describe()));
			return;
		}
		if (!Recall.bMeet)
		{
			ItoRecall::Finish(Recall, "the companion is free; follow resumes without a teleport");
			return;
		}
		if (ItoSwim::InWater(Human))
		{
			RecallInWater(Human, Recall);
			return;
		}
		if (ItoRecall::IsNear(Player, Human) && ItoRecall::IsFree(Player, nullptr) && SharesGravity(Human))
		{
			ItoRecall::Finish(Recall, "the companion is already " + int(Player.ActorLocation.Distance(Human.ActorLocation)) + " uu away and free; no teleport");
			return;
		}
		FItoTrailPoint Target;
		FVector Up;
		FString Why = "";
		const FString Destination = RecallDestination(Human, Target, Up, Why);
		if (Destination.IsEmpty())
		{
			ItoRecall::Defer(Recall, "no safe destination yet (" + Why + ")");
			return;
		}
		if (ItoRecall::DropsAutomatic(Recall, "before the teleport"))
			return;
		FString Refusal;
		if (!ItoAuthority::AllowsCompanionAt("Recall", Target.Location, Refusal))
		{
			ItoRecall::Wait(Recall, "kept until it is safe: " + Refusal);
			return;
		}
		const FVector From = Player.ActorLocation;
		MoveToOwnSurface(Target, Up, "companion recall requested by " + Recall.Source + ", from " + ItoLog::Location(From) + " (" + int(From.Distance(Human.ActorLocation))
			+ " uu from the human) to " + Destination + "; destination validated: walkable floor, capsule clear");
		Cooldown = 0.f;
		Arrival.bActive = true;
		Arrival.Target = Target.Location;
		Arrival.Up = Up;
		Arrival.Destination = Destination;
		Arrival.Since = ItoRecall::Now();
		Arrival.Tries += 1;
	}

	// The teleport is checked where it landed: a found checkpoint alone does not end the request.
	void ConfirmArrival(AHazePlayerCharacter Human, UItoRecallState Recall)
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		const FString Here = Movement != nullptr && Movement.IsGrounded() ? ItoCompanionTrail::RoomOf(Movement.DownHit.Actor) : "";
		const FString Problem = ItoRecall::ArrivalProblem(Player, Human, Arrival, ItoStation::PlaceOf(Here), ItoStation::PlaceOf(Room));
		const float Waited = ItoRecall::Now() - Arrival.Since;
		if (Problem.IsEmpty() && Waited >= ItoRecall::ArrivalSettle)
		{
			Arrival.bActive = false;
			ItoRecall::Finish(Recall, "companion " + ItoLog::PlayerName(Player) + " confirmed at " + ItoLog::Location(Player.ActorLocation) + ", " + Arrival.Destination
				+ ": " + int(Player.ActorLocation.Distance(Human.ActorLocation)) + " uu from the human" + (Room.IsEmpty() ? "" : " in " + Room) + ", "
				+ ItoGravity::Name(Arrival.Up) + " gravity applied, standing and released; follow and automatic assists resume");
			return;
		}
		if (Waited < ItoRecall::ArrivalTimeout)
			return;
		Arrival.bActive = false;
		if (Arrival.Tries < ItoRecall::ArrivalTries)
		{
			ItoLog::Warning("Recall", "request " + Recall.Count + ": arrival at " + Arrival.Destination + " not confirmed (" + Problem + "); searching again");
			return;
		}
		ItoContext::NoteStuck("Recall arrival not confirmed: " + Problem);
		ItoRecall::Finish(Recall, "arrival not confirmed after " + Arrival.Tries + " teleport(s): " + Problem);
	}

	bool OnMovingFloor(AHazePlayerCharacter Human)
	{
		UHazeMovementComponent HumanMove = UHazeMovementComponent::Get(Human);
		UHazeMovementComponent CompanionMove = UHazeMovementComponent::Get(Player);
		if (HumanMove == nullptr || CompanionMove == nullptr || !HumanMove.IsGrounded() || !CompanionMove.IsGrounded()
			|| !ItoCompanionTrail::IsUsableFloor(HumanMove.DownHit.Actor) || HumanMove.DownHit.Actor != CompanionMove.DownHit.Actor
			|| Game::IsInLoadingScreen() || IsPlayerDead(Human) || IsPlayerDead(Player))
		{
			SharedFloor = nullptr;
			return false;
		}
		AActor Floor = HumanMove.DownHit.Actor;
		if (SharedFloor != Floor)
			LastFloorMotion = -10.f;
		else if (!Floor.ActorLocation.Equals(FloorLocation, 0.01f) || !Floor.ActorForwardVector.Equals(FloorForward, 0.0001f))
			LastFloorMotion = ItoAssist::Now();
		SharedFloor = Floor;
		FloorLocation = Floor.ActorLocation;
		FloorForward = Floor.ActorForwardVector;
		return ItoAssist::Now() - LastFloorMotion < 0.25f || ItoCompanionTrail::IsStillMoving(Floor);
	}

	// Only where nothing asks for the companion's own gravity: the boots take the human's world up and the regular regroup follows.
	void TakeHumanGravityWhenLeft(AHazePlayerCharacter Human, float DeltaTime)
	{
		const float FollowDistance = CVar_ItoCompanionFollow.GetInt();
		if (FollowDistance <= 0.f || Player.ActorLocation.Distance(Human.ActorLocation) < FollowDistance || !ItoGravity::HasBoots(Player))
		{
			FarTime = 0.f;
			return;
		}
		FarTime += DeltaTime;
		if (FarTime < FarTimeBeforeTeleport || Cooldown > 0.f)
			return;
		Cooldown = TeleportCooldown;
		ItoGravity::Apply(Player, Human.MovementWorldUp, "Smart Follow", "left " + int(Player.ActorLocation.Distance(Human.ActorLocation))
			+ " uu behind on another gravity surface and no gravity is required here; takes the human's world up to regroup");
	}

	bool IsPlaneLocked(AHazePlayerCharacter Character) const
	{
		UPlaneLockUserComponent Lock = UPlaneLockUserComponent::Get(Character);
		return Lock != nullptr && Lock.IsActiveltyConstraining();
	}

	// A side-scroller keeps the two characters on opposite gravity on purpose (Spaced Out: May walks the undersides), so the
	// companion keeps its own world up and regroups at the level's checkpoint for its character and side.
	void RegroupOnOwnSide(AHazePlayerCharacter Human, float DeltaTime)
	{
		UPlaneLockUserComponent Lock = IsPlaneLocked(Player) ? UPlaneLockUserComponent::Get(Player) : nullptr;
		const FVector Axis = Lock != nullptr ? Player.MovementWorldUp.CrossProduct(Lock.Constraint.Plane.Normal).GetSafeNormal()
			: Math::ConstrainVectorToPlane(Human.ActorLocation - Player.ActorLocation, Player.MovementWorldUp).GetSafeNormal();
		const float Gap = Axis.DotProduct(Human.ActorLocation - Player.ActorLocation);
		const FVector Ahead = Axis * FMath::Sign(Gap);
		TrackCourse(Human, Axis);
		// Hysteresis as in FollowHuman: it starts past the near distance and stops at a fraction of it.
		const float Stop = bWalking ? NearDistance() * StopFraction : NearDistance();
		if (CVar_ItoCompanionFollow.GetInt() <= 0 || FMath::Abs(Gap) < Stop)
		{
			StopWalking("level with the human on its own gravity side", "Wait");
			FarTime = 0.f;
			return;
		}
		if (Ahead.DotProduct(Course) < 0.f && FMath::Abs(Gap) < BackRegroup)
		{
			StopWalking("ahead of the human on its own gravity side; waits instead of going back", "Wait");
			FarTime = 0.f;
			return;
		}
		if (ItoAssist::Now() >= OwnSideRetry)
			WalkOwnSide(Ahead, FMath::Abs(Gap));
		if (FMath::Abs(Gap) < OwnSideGap)
		{
			FarTime = 0.f;
			return;
		}
		FarTime += DeltaTime;
		if (FarTime < FarTimeBeforeTeleport || Cooldown > 0.f || AwaitingArrival())
			return;
		FItoTrailPoint Target;
		if (!OwnSideCheckpoint(Lock, Player.MovementWorldUp, Ahead, FMath::Abs(Gap), Target))
		{
			Cooldown = TeleportCooldown;
			ItoLog::Limited("companion:ownside", 10.f, "Companion", "left " + int(FMath::Abs(Gap)) + " uu behind on its own gravity side; no checkpoint of "
				+ ItoLog::PlayerName(Player) + " on that side between it and the human yet");
			return;
		}
		Target.Section = Section;
		MoveTo(Target, "regroup at its own checkpoint on its gravity side, " + int(FMath::Abs(Gap)) + " uu behind the human");
	}

	// The direction the human advances along the shared axis, so progress is measured along the course and not as a 3D distance.
	void TrackCourse(AHazePlayerCharacter Human, FVector Axis)
	{
		UHazeMovementComponent HumanMovement = UHazeMovementComponent::Get(Human);
		if (HumanMovement == nullptr)
			return;
		const float Along = HumanMovement.Velocity.DotProduct(Axis);
		if (FMath::Abs(Along) > CourseSpeed)
			Course = Axis * FMath::Sign(Along);
	}

	// Walks its own surface toward the human's progress; an edge or a wall ahead leaves the rest to the checkpoint regroup.
	void WalkOwnSide(FVector Ahead, float Gap)
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		if (Movement == nullptr || !Movement.IsGrounded() || IsEdgeAhead(Ahead * EdgeProbe) || IsBlockedAhead(Ahead * ObstacleProbe))
		{
			// A blocked side stays blocked for a moment; trying again every tick only toggled the mode.
			OwnSideRetry = ItoAssist::Now() + OwnSideRetryDelay;
			StopWalking("its own gravity side ends ahead (edge, wall or airborne)", "Wait");
			return;
		}
		if (!bWalking)
		{
			bWalking = true;
			SetFollowMode("OwnSide", "the human is " + int(Gap) + " uu ahead along the course on the other gravity side");
		}
		ItoCompanionMove::MoveToward(FollowOwner, "walking its own gravity side", Player.ActorLocation + Ahead * FMath::Min(Gap, OwnSideStep), Gap > SprintDistance, 40.f);
	}

	bool IsOwnCheckpoint(ACheckpoint Checkpoint, FVector Up, UPlaneLockUserComponent Lock, FVector& OutLocation, FRotator& OutRotation) const
	{
		if (Checkpoint == nullptr || (Player.IsMay() ? !Checkpoint.bCanMayUse : !Checkpoint.bCanCodyUse))
			return false;
		if (Checkpoint.ActorUpVector.DotProduct(Up) < 0.9f)
			return false;
		const FTransform Position = Checkpoint.GetPositionForPlayer(Player);
		OutLocation = Position.GetLocation();
		OutRotation = Position.GetRotation().Rotator();
		if (!InHumanArea(Checkpoint, OutLocation))
			return false;
		return Lock == nullptr || FMath::Abs(Lock.Constraint.Plane.Normal.DotProduct(OutLocation - Lock.Constraint.Plane.Origin)) <= OwnSidePlane;
	}

	// Rooms of one section are loaded together far apart (the Spacestation hub and its portal rooms): a spot counts only within reach
	// of the human and, past the slack around it, in the human's own room.
	bool InHumanArea(AActor Place, FVector Location) const
	{
		const float Apart = Location.Distance(Player.OtherPlayer.ActorLocation);
		if (Apart > ItoGravity::CheckpointReach)
			return false;
		const FString PlaceRoom = ItoCompanionTrail::RoomOf(Place);
		return Apart <= RoomSlack || Room.IsEmpty() || PlaceRoom.IsEmpty() || PlaceRoom == Room;
	}

	// The furthest checkpoint of the companion's character in its plane and on its side that is not past the human.
	bool OwnSideCheckpoint(UPlaneLockUserComponent Lock, FVector Up, FVector Ahead, float HumanProgress, FItoTrailPoint& OutTarget) const
	{
		TArray<AActor> Found;
		Gameplay::GetAllActorsOfClass(ACheckpoint::StaticClass(), Found);
		float Best = 0.f;
		for (AActor Actor : Found)
		{
			FVector Location;
			FRotator Rotation;
			if (!IsOwnCheckpoint(Cast<ACheckpoint>(Actor), Up, Lock, Location, Rotation))
				continue;
			const float Progress = Ahead.DotProduct(Location - Player.ActorLocation);
			FString Why;
			if (Progress <= Best || Progress > HumanProgress + OwnSideAhead || !HasFloorBelow(Location, Why, nullptr, Up))
				continue;
			Best = Progress;
			OutTarget.Location = Location;
			OutTarget.Rotation = Rotation;
		}
		return Best > 0.f;
	}

	// For a recall or a recovery: the checkpoint of the companion's character for the required gravity nearest to the human.
	bool NearestOwnCheckpoint(AHazePlayerCharacter Human, FVector Up, FItoTrailPoint& OutTarget, FString& OutWhy) const
	{
		UPlaneLockUserComponent Lock = IsPlaneLocked(Player) ? UPlaneLockUserComponent::Get(Player) : nullptr;
		TArray<AActor> Found;
		Gameplay::GetAllActorsOfClass(ACheckpoint::StaticClass(), Found);
		float Best = ItoGravity::CheckpointReach;
		for (AActor Actor : Found)
		{
			FVector Location;
			FRotator Rotation;
			FString Why;
			if (!IsOwnCheckpoint(Cast<ACheckpoint>(Actor), Up, Lock, Location, Rotation) || Location.Distance(Human.ActorLocation) >= Best
				|| !HasFloorBelow(Location, Why, nullptr, Up))
				continue;
			Best = Location.Distance(Human.ActorLocation);
			OutTarget.Location = Location;
			OutTarget.Rotation = Rotation;
			OutTarget.Section = Section;
		}
		OutWhy = "no checkpoint of " + ItoLog::PlayerName(Player) + " with " + ItoGravity::Name(Up) + " gravity within " + int(ItoGravity::CheckpointReach) + " uu of the human";
		return Best < ItoGravity::CheckpointReach;
	}

	// Recovery that needs nothing from the human: the companion's own checkpoint it has stood by, on that checkpoint's gravity.
	// Only a checkpoint of the human's area: one reached before a portal or room change would separate the characters again.
	bool ReachedCheckpoint(AHazePlayerCharacter Human, FItoTrailPoint& OutTarget, FVector& OutUp) const
	{
		ACheckpoint Checkpoint = ItoGravity::Reached(Player);
		FString Why;
		if (Checkpoint == nullptr)
			return false;
		const FTransform Position = Checkpoint.GetPositionForPlayer(Player);
		const FVector Spot = Position.GetLocation();
		if (!InHumanArea(Checkpoint, Spot) || !HasFloorBelow(Spot, Why, nullptr, Checkpoint.ActorUpVector))
			return false;
		OutTarget.Location = Position.GetLocation();
		OutTarget.Rotation = Position.GetRotation().Rotator();
		OutTarget.Section = Section;
		OutUp = ItoGravity::Axis(Checkpoint.ActorUpVector);
		return true;
	}

	// A fall that ends where the last recovery put the companion would repeat; the next destination is tried instead.
	bool RecoveredThereRecently(FVector Spot) const
	{
		return ItoAssist::Now() - LastRecoveryAt < RecoveryRepeatWindow && Spot.Distance(LastRecovery) < TransitionDrift;
	}

	void MoveToOwnSurface(FItoTrailPoint Target, FVector Up, FString Reason)
	{
		MoveTo(Target, Reason);
		if (!Up.IsNearlyZero() && Player.MovementWorldUp.DotProduct(Up) < 0.98f)
			ItoGravity::Apply(Player, Up, "Recall", "placed at its own " + ItoGravity::Name(Up) + " checkpoint");
	}

	// Along the companion's own gravity, so heights on inverted surfaces keep their sign.
	float Above(FVector Point, FVector Base) const
	{
		const FVector Offset = Point - Base;
		return Offset.DotProduct(Player.MovementWorldUp);
	}

	bool SharesGravity(AHazePlayerCharacter Human) const
	{
		const FVector Up = Player.MovementWorldUp;
		return Up.DotProduct(Human.MovementWorldUp) >= 0.98f;
	}

	bool CanReposition(AHazePlayerCharacter Human) const
	{
		if (Game::IsInLoadingScreen())
			return false;
		if (Player.bIsControlledByCutscene || Human.bIsControlledByCutscene)
			return false;
		if (IsPlayerDead(Player) || IsPlayerDead(Human))
			return false;
		if (Player.GetAttachParentActor() != nullptr)
			return false;
		if (ItoVehicles::IsSeated(Player) || ItoVehicles::IsSeated(Human))
			return false;
		if (ItoControl::HeldMechanism(Player, GetAttributeObject(n"DoubleInteraction")) != nullptr)
			return false;
		return true;
	}

	// A ride (ropeway, elevator, vehicle) carries the human away from the trail it walked before boarding.
	void WatchHumanRide(AHazePlayerCharacter Human, FVector Location)
	{
		AActor Ride = Human.GetAttachParentActor();
		if (Ride == HumanRide)
			return;
		if (HumanRide != nullptr && Location.Distance(HumanRideStart) > RideTrailReset)
			InvalidateTrail("the human rode " + ItoLog::Describe(HumanRide) + " for " + int(Location.Distance(HumanRideStart)) + " uu");
		HumanRide = Ride;
		HumanRideStart = Location;
	}

	void InvalidateTrail(FString Reason)
	{
		if (Trail.Num() > 0)
			ItoLog::Info("Companion", "trail of " + Trail.Num() + " point(s) discarded: " + Reason);
		OwnLanding.Floor = nullptr;
		Trail.Empty();
		Path.Empty();
		ItoSwim::Forget();
		PathIndex = 0;
		FarTime = 0.f;
	}

	// The game moves the human itself on respawn, checkpoint restarts, cutscenes and level transitions; positions
	// recorded before such a move describe another place and are never reused.
	void WatchHuman(AHazePlayerCharacter Human)
	{
		const bool bDead = IsPlayerDead(Human);
		if (bDead != bHumanWasDead)
		{
			bHumanWasDead = bDead;
			InvalidateTrail(bDead ? "the human died" : "the human respawned");
			if (!bDead)
				NoteTransition("the human's respawn");
			bHasHumanLocation = false;
		}
		if (Human.bIsControlledByCutscene != bHumanWasInCutscene)
		{
			bHumanWasInCutscene = Human.bIsControlledByCutscene;
			if (!bHumanWasInCutscene)
			{
				InvalidateTrail("a cutscene repositioned the players");
				NoteTransition("a cutscene");
			}
			bHasHumanLocation = false;
		}
		if (Game::IsInLoadingScreen())
		{
			bHasHumanLocation = false;
			bWasLoading = true;
			return;
		}
		if (bWasLoading)
		{
			bWasLoading = false;
			NoteTransition("a loading screen");
		}
		const FVector Location = Human.ActorLocation;
		const bool bCloneTeleport = HumanCloneTeleport(Human);
		if (bHasHumanLocation && Location.Distance(LastHumanLocation) > HumanJumpDistance)
		{
			InvalidateTrail("the human was moved " + int(Location.Distance(LastHumanLocation)) + " uu in one frame");
			if (bCloneTeleport)
				ItoLog::Info("Companion", "the human's move of " + int(Location.Distance(LastHumanLocation)) + " uu is May's own clone teleport, a puzzle move inside the level: no regroup");
			else if (TransitionReason.StartsWith("the human's respawn"))
				NoteTransition("the human's respawn (" + int(Location.Distance(LastHumanLocation)) + " uu)");
			else
				NoteTransition("a teleport of " + int(Location.Distance(LastHumanLocation)) + " uu (portal, streaming or checkpoint)");
		}
		WatchHumanRide(Human, Location);
		LastHumanLocation = Location;
		bHasHumanLocation = true;
	}

	// May's time-sequence teleport back to her clone moves her on purpose; it is no portal, streaming or checkpoint move.
	bool HumanCloneTeleport(AHazePlayerCharacter Human)
	{
		UTimeControlSequenceComponent Sequence = UTimeControlSequenceComponent::Get(Human);
		if (Sequence == nullptr)
			return false;
		const bool bActive = Sequence.IsCloneActive();
		const bool bUsed = Sequence.bIsCurrentlyTeleporting || (bHumanCloneWasActive && !bActive);
		bHumanCloneWasActive = bActive;
		return bUsed;
	}

	// A portal moves the human through intermediate spots before the room it opens; teleports wait for the final arrival.
	bool AwaitingArrival() const
	{
		return !TransitionReason.IsEmpty();
	}

	// The latest transition wins: intermediate streaming teleports only restart the wait.
	void NoteTransition(FString Reason)
	{
		TransitionReason = Reason;
		TransitionStable = 0.f;
		Crossing = "";
	}

	// After a transition the companion joins the human through the recall once the human has stood still on its new ground,
	// unless it is already close on the same gravity; no button is needed.
	void StepTransition(AHazePlayerCharacter Human, float DeltaTime)
	{
		if (TransitionReason.IsEmpty())
			return;
		UHazeMovementComponent HumanMove = UHazeMovementComponent::Get(Human);
		const FVector Here = Human.ActorLocation;
		if (Game::IsInLoadingScreen() || IsPlayerDead(Human) || Human.bIsControlledByCutscene
			|| HumanMove == nullptr || !HumanMove.IsGrounded() || Here.Distance(TransitionAnchor) > TransitionDrift)
		{
			TransitionAnchor = Here;
			TransitionStable = 0.f;
			return;
		}
		TransitionStable += DeltaTime;
		if (TransitionStable < TransitionSettle)
			return;
		const FString Reason = TransitionReason;
		TransitionReason = "";
		const FVector There = Player.ActorLocation;
		const float Apart = There.Distance(Here);
		// Near on another gravity is how the side-scrollers keep the pair on purpose; only distance calls for a regroup.
		if (ItoRecall::IsPending() || Apart < TransitionReach)
			return;
		if (ItoAssist::KeepsPlace())
		{
			ItoLog::Info("Companion", "automatic regroup after " + Reason + " refused: the companion keeps "
				+ (ItoAssist::IsBusy() ? ItoAssist::Describe() : "its position (" + ItoAssist::DescribeStation() + ")") + "; " + int(Apart)
				+ " uu apart is intended, the companion command releases it");
			return;
		}
		if (ItoAuthority::Rejects("regroup after " + Reason, "" + int(Apart) + " uu apart is a legitimate separation"))
			return;
		ItoLog::Info("Companion", "regroup after " + Reason + ": the companion is " + int(Apart) + " uu from the human"
			+ (SharesGravity(Human) ? "" : " on another gravity"));
		ItoRecall::Request("regroup after " + Reason, true, true);
	}

	void TrackSection(FString NewSection)
	{
		if (NewSection.IsEmpty() || NewSection == Section)
			return;
		const FString Previous = Section;
		Section = NewSection;
		if (!Previous.IsEmpty())
		{
			ItoLog::Info("Level", "gameplay section changed from " + Previous + " to " + NewSection + " (map " + Gameplay::GetCurrentLevelName() + ")");
			if (ItoAssist::HoldsPosition(Player))
				ItoAssist::LeavePosition("the human reached " + NewSection);
			InvalidateTrail("section changed to " + NewSection);
			NoteTransition("the move to " + NewSection);
		}
	}

	// Floors of two streamed levels interleave at their seam; the room changes only once the human has stood on the new
	// room's floors for RoomSettle without going back.
	void TrackRoom(FString NewRoom)
	{
		if (NewRoom.IsEmpty() || NewRoom == Room)
		{
			CandidateRoom = "";
			return;
		}
		const float Now = Time::GetGameTimeSeconds();
		if (NewRoom != CandidateRoom)
		{
			CandidateRoom = NewRoom;
			CandidateSince = Now;
		}
		if (!Room.IsEmpty() && Now - CandidateSince < RoomSettle)
			return;
		if (!Room.IsEmpty())
			ItoLog::Info("Level", "room changed from " + Room + " to " + NewRoom);
		Room = NewRoom;
		CandidateRoom = "";
	}

	const float StationReachChosen = 8000.f;
	const float StationReachStep = 4500.f;
	const float StationAwayLimit = 2.f;
	const float StationCarried = 1500.f;
	float StationAway = 0.f;
	bool bStationAirborne = false;

	// HoldPosition: no follow, run, jump, distance regroup or stuck check; standing still on a moving floor rides it through the
	// original movement, so the position follows the platform instead of a frozen world spot.
	bool HoldStation(AHazePlayerCharacter Human, float DeltaTime)
	{
		if (!ItoAssist::HoldsPosition(Player))
		{
			StationAway = 0.f;
			bStationAirborne = false;
			return false;
		}
		const FString Why = StationEnd(Human, DeltaTime);
		if (!Why.IsEmpty())
		{
			ItoAssist::LeavePosition(Why);
			StationAway = 0.f;
			bStationAirborne = false;
			return false;
		}
		ItoAuthority::PublishOwner(EItoCompanionMode::Puzzle, ItoAssist::DescribeStationOwner(), false, !ItoAssist::StationIsStrategic(), "");
		FarTime = 0.f;
		StopWalking("holding position: " + ItoAssist::DescribeStation(), "Station");
		return true;
	}

	// A strategic position (a button, plate, clone or time target the human left the companion on) ends only on the
	// puzzle's own completion, a launch or fall, death, a cutscene or the manual command: distance or stillness never ends it.
	// Only a plain time-step hold is still dropped once the human is far past its puzzle area.
	FString StationEnd(AHazePlayerCharacter Human, float DeltaTime)
	{
		if (IsPlayerDead(Player))
			return "the companion died";
		UHazeMovementComponent Move = UHazeMovementComponent::Get(Player);
		if (Move != nullptr && !Move.IsGrounded())
			bStationAirborne = true;
		const float Carried = ItoAssist::StationDrift(Player);
		const bool bSeparated = ItoAssist::StationKind() == ItoStation::SeparatedKind;
		if (bStationAirborne && Carried > StationCarried && !bSeparated)
			return "carried " + int(Carried) + " uu away from it (a launch or a fall)";
		if (Human.bIsControlledByCutscene)
			return "a cutscene took the human";
		if (!ItoAssist::StationChosen() && !bSeparated && !ItoConfig::IsOn(ItoConfig::AutoCompanion))
			return "Automatic Companion is off";
		const FString Done = ItoStation::Ended(Player);
		if (!Done.IsEmpty())
			return "puzzle step complete: " + Done;
		if (ItoAssist::StationIsStrategic())
		{
			StationAway = 0.f;
			return "";
		}
		const float Reach = ItoAssist::StationChosen() ? StationReachChosen : StationReachStep;
		const float Apart = Player.ActorLocation.Distance(Human.ActorLocation);
		if (Apart <= Reach || IsPlayerDead(Human))
		{
			StationAway = 0.f;
			return "";
		}
		StationAway += DeltaTime;
		if (StationAway < StationAwayLimit)
			return "";
		return "the human moved on, " + int(Apart) + " uu away (past " + int(Reach) + " uu the puzzle area is behind)";
	}

	FString RestingModeName(AHazePlayerCharacter Human) const
	{
		return ItoAuthority::ModeName(RestingMode(Human));
	}

	EItoCompanionMode RestingMode(AHazePlayerCharacter Human) const
	{
		if (Player.bIsControlledByCutscene || Human.bIsControlledByCutscene)
			return EItoCompanionMode::Cutscene;
		if (ItoVehicles::IsSeated(Player) || ItoVehicles::IsSeated(Human))
			return EItoCompanionMode::Vehicle;
		if (Game::IsInLoadingScreen())
			return EItoCompanionMode::PortalTransition;
		// A death respawn also waits for the arrival, but it is the game's recovery, not a portal.
		if (IsPlayerDead(Player) || IsPlayerDead(Human) || TransitionReason.StartsWith("the human's respawn"))
			return EItoCompanionMode::Recovery;
		if (AwaitingArrival())
			return EItoCompanionMode::PortalTransition;
		if (Player.GetAttachParentActor() != nullptr)
			return EItoCompanionMode::ScriptedTransport;
		return EItoCompanionMode::Puzzle;
	}

	// After activation, a load or a checkpoint restore the game places both characters itself; nothing is assumed about where the
	// companion belongs until the level is out of loading and both characters have live movement for InitSettle.
	bool HoldWhileRestoring(AHazePlayerCharacter Human, float DeltaTime)
	{
		FString Wait = "";
		if (Game::IsInLoadingScreen())
			Wait = "loading screen";
		else if (UHazeMovementComponent::Get(Player) == nullptr || UHazeMovementComponent::Get(Human) == nullptr)
			Wait = "movement components not initialized";
		if (!Wait.IsEmpty())
			InitTime = 0.f;
		else
			InitTime += DeltaTime;
		if (Game::IsInLoadingScreen() && ItoAssist::HoldsPosition(Player))
			ItoAssist::LeavePosition("a loading screen (checkpoint restart or level load) places both characters again");
		if (Wait.IsEmpty() && InitTime >= InitSettle)
		{
			if (!InitWait.IsEmpty())
				ItoLog::Info("Companion", "level state settled; companion behavior resumes at " + int(Player.ActorLocation.Distance(Human.ActorLocation))
					+ " uu from the human");
			InitWait = "";
			return false;
		}
		if (Wait.IsEmpty())
			Wait = "settling after activation or load";
		if (Wait != InitWait)
		{
			InitWait = Wait;
			ItoLog::Info("Companion", "companion holds still: " + Wait + " (no follow, regroup or teleport)");
		}
		ItoAuthority::PublishOwner(EItoCompanionMode::PortalTransition, "the game (" + Wait + ")", false, false, "");
		StopWalking("the level is restoring: " + Wait, "Wait");
		FarTime = 0.f;
		AirborneTime = 0.f;
		return true;
	}

	// A contextual claim (boss sequence, separate route, scripted transport) owns the companion: no Smart Follow, no distance
	// regroup and no generic recovery toward the human. Only the claim's own safe spot is used when the companion is lost.
	bool FollowContextualClaim(AHazePlayerCharacter Human, float DeltaTime)
	{
		if (!ItoAuthority::HasClaim())
			return false;
		const FItoClaim Claim = ItoAuthority::Current();
		ItoAuthority::PublishOwner(Claim.Mode, Claim.Owner, Claim.bFollowAllowed, Claim.bRegroupAllowed, "");
		FarTime = 0.f;
		if (Claim.bFollowAllowed)
			return false;
		StopWalking("contextual task " + ItoAuthority::Holder(), ItoAuthority::ModeName(Claim.Mode));
		RecoverInsideClaim(Claim, DeltaTime);
		return true;
	}

	// The swing assist finds the spot; it is taken at once, before the fall distances of the generic recovery.
	bool RecoverSwing()
	{
		FVector Spot;
		FRotator Rotation;
		FString Why = "";
		if (!ItoSwingAssist::TakeRescue(Spot, Rotation, Why))
			return false;
		FItoTrailPoint Target;
		Target.Location = Spot;
		Target.Rotation = Rotation;
		Target.Section = Section;
		const bool bForClaim = ItoAuthority::ClaimOwner() == ItoSwingAssist::ClaimOwner;
		ItoAuthority::NoteRecovery("swing: " + Why);
		return MoveTo(Target, "preventive swing recovery " + Why, bForClaim);
	}

	void TakeSafeSpot(FItoClaim Claim)
	{
		FItoTrailPoint Target;
		Target.Location = Claim.SafeSpot;
		Target.Rotation = Claim.SafeRotation;
		Target.Section = Section;
		ItoAuthority::NoteRecovery("inside " + Claim.Sequence + ": " + Claim.RecoveryContext);
		MoveTo(Target, "recovery inside " + Claim.Sequence + " at its safe spot (" + Claim.RecoveryContext + ")", true);
	}

	void RecoverInsideClaim(FItoClaim Claim, float DeltaTime)
	{
		if (Claim.bRecoverNow && Claim.bHasSafeSpot && Player.GetAttachParentActor() == nullptr && !IsPlayerDead(Player))
		{
			TakeSafeSpot(Claim);
			return;
		}
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		if (Movement == nullptr || Movement.IsGrounded() || Movement.Velocity.SizeSquared() < 1.f || Player.GetAttachParentActor() != nullptr
			|| IsPlayerDead(Player) || Player.bIsControlledByCutscene || ItoSwingAssist::IsSwinging(Player) || ItoSwim::InWater(Player))
		{
			AirborneTime = 0.f;
			return;
		}
		AirborneTime += DeltaTime;
		const float Below = Claim.bHasSafeSpot ? Above(Claim.SafeSpot, Player.ActorLocation) : 0.f;
		if (AirborneTime <= AirborneLimit && Below <= FallBelowHuman)
			return;
		if (!Claim.bHasSafeSpot)
		{
			ItoAuthority::Rejects("generic recovery", "airborne " + int(AirborneTime) + " s; the task recovers the companion itself");
			return;
		}
		if (Cooldown > 0.f)
			return;
		FItoTrailPoint Target;
		Target.Location = Claim.SafeSpot;
		Target.Rotation = Claim.SafeRotation;
		Target.Section = Section;
		ItoAuthority::NoteRecovery("inside " + Claim.Sequence + ": " + Claim.RecoveryContext);
		MoveTo(Target, "recovery inside " + Claim.Sequence + " at its safe spot (" + Claim.RecoveryContext + ")", true);
	}

	// Walk Through Walls lets the human stand where the companion's capsule cannot: such places never become path, trail or anchor.
	bool HumanInsideGeometry(AHazePlayerCharacter Human) const
	{
		if (!ItoConfig::IsOn(ItoConfig::Noclip))
			return false;
		FHitResult Blocked;
		return ItoRecall::CapsuleBlocked(Human, Human.ActorLocation, Human.MovementWorldUp, Blocked);
	}

	bool CapsuleFits(FVector Feet, FString& OutReason) const
	{
		FHitResult Blocked;
		if (!ItoRecall::CapsuleBlocked(Player, Feet, Player.MovementWorldUp, Blocked))
			return true;
		OutReason = "the capsule overlaps " + ItoLog::Describe(Blocked.Actor);
		return false;
	}

	// The path behind a wall leads into it for the companion, so it is dropped and the companion waits on its side.
	void BeginCrossing(AHazePlayerCharacter Human)
	{
		if (!Crossing.IsEmpty() || !ItoConfig::IsOn(ItoConfig::SmartFollow))
			return;
		Crossing = "the human walked into solid geometry at " + ItoLog::Location(Human.ActorLocation);
		CrossingAnchor = Human.ActorLocation;
		CrossingStable = 0.f;
		InvalidateTrail(Crossing);
	}

	// Points recorded before the crossing lead onto the pieces, and the first point after it lies past a gap: the companion
	// joins the human at a validated spot once the crossing's claim ends, as after a wall.
	void BeginHopscotchCrossing(AHazePlayerCharacter Human)
	{
		InvalidateTrail("the human started a Hopscotch crossing");
		if (!Crossing.IsEmpty() || !ItoConfig::IsOn(ItoConfig::SmartFollow))
			return;
		Crossing = "the human crossed Hopscotch pieces from " + ItoLog::Location(Human.ActorLocation);
		CrossingAnchor = Human.ActorLocation;
		CrossingStable = 0.f;
	}

	EItoCrossingStep CrossingStep(bool bHumanFree, float Stable, float Apart, float Near, bool bWallBetween) const
	{
		if (!bHumanFree || Stable < CrossingSettle)
			return EItoCrossingStep::Wait;
		if (Apart < Near && !bWallBetween)
			return EItoCrossingStep::Resume;
		return EItoCrossingStep::Regroup;
	}

	// Once the human stands free and still past the wall, the companion joins it at a validated spot, or simply follows again
	// when the human came back to its side.
	void WaitAcrossWall(AHazePlayerCharacter Human, float DeltaTime)
	{
		StopWalking(Crossing + "; the companion waits on its side", "Wait");
		UHazeMovementComponent HumanMovement = UHazeMovementComponent::Get(Human);
		bool bFree = HumanMovement != nullptr && HumanMovement.IsGrounded();
		if (bFree)
			bFree = !HumanInsideGeometry(Human);
		const FVector Here = Human.ActorLocation;
		if (!bFree || Here.Distance(CrossingAnchor) > TransitionDrift)
		{
			CrossingAnchor = Here;
			CrossingStable = 0.f;
		}
		else
			CrossingStable += DeltaTime;
		const float Apart = Player.ActorLocation.Distance(Here);
		FHitResult Wall;
		const bool bWallBetween = Probe(Player.ActorLocation + Player.MovementWorldUp * ItoRecall::BarrierLift, Here + Human.MovementWorldUp * ItoRecall::BarrierLift, Wall);
		const EItoCrossingStep Verdict = CrossingStep(bFree, CrossingStable, Apart, NearDistance(), bWallBetween);
		if (Verdict == EItoCrossingStep::Wait || Cooldown > 0.f)
			return;
		if (Verdict == EItoCrossingStep::Resume)
		{
			ItoLog::Info("Companion", "the human stands free " + int(Apart) + " uu away on the companion's side of the crossing; follow resumes");
			Crossing = "";
			return;
		}
		FItoTrailPoint Target;
		FString Why = "";
		if (!FindMeetingPoint(Human, Target, Why))
		{
			Cooldown = SearchRetry;
			ItoLog::Limited("companion:crossing", 10.f, "Companion", "the human stands free past the crossing, " + int(Apart) + " uu away; no validated spot next to it yet: " + Why);
			return;
		}
		if (MoveTo(Target, "regroup after a crossing, " + int(Apart) + " uu from the human (" + Crossing + ")"))
			Crossing = "";
		else
			Cooldown = SearchRetry;
	}

	// A regroup next to the human needs a place the companion can stand: none exists while the human is inside a wall or in a jump.
	FString RegroupHold(bool bHumanGrounded, bool bHumanInside, float HumanAirTime, bool bCompanionSliding = false) const
	{
		if (bCompanionSliding)
			return "the companion slides on a wall";
		if (bHumanInside)
			return "the human is inside solid geometry";
		if (!bHumanGrounded && HumanAirTime < AirHoldLimit)
			return "the human is airborne";
		return "";
	}

	bool RegroupWaits(AHazePlayerCharacter Human)
	{
		UHazeMovementComponent HumanMovement = UHazeMovementComponent::Get(Human);
		const bool bGrounded = HumanMovement != nullptr && HumanMovement.IsGrounded();
		float AirTime = 0.f;
		if (bHumanAirborne)
			AirTime = ItoAssist::Now() - HumanAirSince;
		const FString Hold = RegroupHold(bGrounded, HumanInsideGeometry(Human), AirTime, OnWall());
		ItoContext::NoteRegroupBlock(Hold.IsEmpty() ? "none" : Hold);
		if (Hold.IsEmpty())
			return false;
		ItoLog::Limited("companion:regrouphold", 10.f, "Companion", "regroup waits for a legitimate destination: " + Hold + ", "
			+ int(Player.ActorLocation.Distance(Human.ActorLocation)) + " uu apart");
		return true;
	}

	FString RegroupState(AHazePlayerCharacter Character) const
	{
		FString Text = ItoLog::PlayerName(Character) + " at " + ItoLog::Location(Character.ActorLocation);
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Character);
		if (Movement == nullptr)
			Text += ", no movement component";
		else if (Movement.IsGrounded())
			Text += ", grounded on " + ItoLog::Describe(Movement.DownHit.Actor);
		else
			Text += ", airborne at " + int(Movement.Velocity.Size()) + " uu/s";
		FHitResult Blocked;
		if (ItoRecall::CapsuleBlocked(Character, Character.ActorLocation, Character.MovementWorldUp, Blocked))
			Text += ", capsule inside " + ItoLog::Describe(Blocked.Actor);
		return Text;
	}

	void RecordTrail(AHazePlayerCharacter Human, float DeltaTime)
	{
		TrailTimer -= DeltaTime;
		if (TrailTimer > 0.f)
			return;
		TrailTimer = TrailInterval;

		UHazeMovementComponent HumanMovement = UHazeMovementComponent::Get(Human);
		if (HumanMovement == nullptr || IsPlayerDead(Human) || Human.GetAttachParentActor() != nullptr || Human.bIsControlledByCutscene)
			return;
		if (HumanInsideGeometry(Human))
		{
			BeginCrossing(Human);
			return;
		}
		if (!HumanMovement.IsGrounded())
			return;
		AActor Floor = HumanMovement.DownHit.Actor;
		if (!ItoCompanionTrail::IsUsableFloor(Floor))
			return;
		TrackSection(ItoCompanionTrail::SectionOf(Floor));
		TrackRoom(ItoCompanionTrail::RoomOf(Floor));

		FItoTrailPoint Point;
		Point.Location = Human.ActorLocation;
		Point.Rotation = Human.ActorRotation;
		Point.Floor = Floor;
		Point.Section = ItoCompanionTrail::SectionOf(Floor);
		if (Point.Section.IsEmpty())
			Point.Section = Section;
		ItoCompanionTrail::Attach(Point, HumanMovement.DownHit.Component);
		Trail.Add(Point);
		if (Trail.Num() > TrailLength)
			Trail.RemoveAt(0);
	}

	bool HasFloorBelow(FVector Location, FString& OutReason, AActor Expected = nullptr, FVector Gravity = FVector::ZeroVector) const
	{
		const FVector Up = Gravity.IsNearlyZero() ? Player.MovementWorldUp : Gravity;
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Player.OtherPlayer);
		FHitResult Hit;
		const bool bHit = System::LineTraceSingle(Location + Up * FloorProbeUp, Location - Up * FloorProbeDown,
			ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Hit, true);
		if (!bHit || !Hit.bBlockingHit || (Expected != nullptr && Hit.Actor != Expected) || Hit.ImpactNormal.DotProduct(Up) < ItoRecall::WalkableNormal)
		{
			OutReason = "no floor within " + int(FloorProbeDown) + " uu below";
			return false;
		}
		const FString FloorSection = ItoCompanionTrail::SectionOf(Hit.Actor);
		if (!Section.IsEmpty() && !FloorSection.IsEmpty() && FloorSection != Section)
		{
			OutReason = "the floor below belongs to " + FloorSection;
			return false;
		}
		return true;
	}

	// Oldest valid point clear of the human and, unless recovering, outside the camera, so the companion never pops in on screen.
	bool PickTrailPoint(AHazePlayerCharacter Human, FItoTrailPoint& OutPoint, bool bAllowInView)
	{
		if (!SharesGravity(Human))
			return false;
		const float MaxDistance = FMath::Max(float(CVar_ItoCompanionFollow.GetInt()), 1500.f);
		int Rejected = 0;
		FString LastRejection = "";
		for (int Index = Trail.Num() - 1; Index >= 0; --Index)
		{
			const FString Stale = ItoCompanionTrail::Rejection(Trail[Index], Section);
			if (!Stale.IsEmpty())
			{
				ItoLog::Info("Companion", "trail point " + ItoLog::Location(Trail[Index].Location) + " dropped: " + Stale);
				Trail.RemoveAt(Index);
			}
		}
		for (int Index = 0; Index < Trail.Num(); ++Index)
		{
			const FItoTrailPoint& Point = Trail[Index];
			const float Distance = Point.Location.Distance(Human.ActorLocation);
			if (Distance < MinTrailDistance || Distance > MaxDistance)
				continue;
			if (!bAllowInView && SceneView::IsInView(Human, Point.Location))
				continue;
			FString Reason;
			FVector ChaseSpot;
			if (!HasFloorBelow(Point.Location, Reason, Point.Floor) || !CapsuleFits(Point.Location, Reason)
				|| (ItoCastleChase::IsActive() && !ItoCastleChase::IsSafeDestination(Player, Point.Location, ChaseSpot, Reason)))
			{
				++Rejected;
				LastRejection = Reason;
				continue;
			}
			OutPoint = Point;
			return true;
		}
		if (Rejected > 0)
		{
			FString RejectedMessage = "" + Rejected;
			RejectedMessage += " trail point(s) failed destination validation, last: ";
			RejectedMessage += LastRejection;
			ItoLog::Limited("companion:rejected", 10.f, "Companion", RejectedMessage);
		}
		return false;
	}

	// Being invulnerable, the companion is never reset by damage, so states it cannot end alone are detected here.
	// A task never keeps the companion in a free fall: the task ends and the regular recovery brings it back next tick.
	bool FallingDuringTask(AHazePlayerCharacter Human)
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		if (Movement == nullptr || Movement.IsGrounded() || Player.GetAttachParentActor() != nullptr || ItoVehicles::IsSeated(Player) || ItoSwim::InWater(Player) || CarriedByPuzzle())
			return false;
		const float Below = Above(Human.ActorLocation, Player.ActorLocation);
		if (Below <= FallBelowHuman || Movement.Velocity.DotProduct(Player.MovementWorldUp) >= 0.f)
			return false;
		if (KeptApart() && DepthOfFall(Human) <= FallBelowHuman)
			return false;
		ItoAssist::ForceClear("the companion fell " + int(Below) + " uu below the human during "
			+ ItoAssist::Describe(), 5.f);
		return true;
	}

	// A puzzle that keeps the pair on two levels measures a fall from the companion's own last ground, not from the human.
	bool KeptApart() const
	{
		return ItoAssist::HoldsPosition(Player) && ItoAssist::StationKind() == ItoStation::SeparatedKind && OwnLanding.Floor != nullptr;
	}

	float DepthOfFall(AHazePlayerCharacter Human) const
	{
		if (ItoMagnetCoop::KeepsOwnSide())
			return 0.f;
		return Above(KeptApart() ? OwnLanding.Location : Human.ActorLocation, Player.ActorLocation);
	}

	// Hanging on a pad, or on the way between two stages of a climb, is no fall however high over or under the human.
	bool CarriedByPuzzle() const
	{
		return ItoPerch::PadOf(Player) != nullptr || ItoCrane::CarriesClimber(Player) || ItoSnowCannon::CarriesClimber(Player) || ItoBigWheel::CarriesRider(Player)
			|| ItoPadRoute::CarriesRider(Player) || ItoWallClimb::CarriesClimber(Player) || ItoVortex::CarriesRider(Player) || ItoRailHooks::CarriesRider(Player)
			|| ItoCabin::CarriesRider(Player) || ItoPassage::CarriesRider(Player) || ItoIceMeet::CarriesRider(Player) || ItoWindWalk::CarriesRider(Player) || ItoIceRun::CarriesRider(Player) || ItoLeafWalk::CarriesRider(Player) || ItoSecondHand::CarriesLauncher(Player) || ItoMoleChase::RidesStuckMole(Player)
			|| ItoMicrophoneChase::RidesRail(Player);
	}

	bool OnWall() const
	{
		UCharacterWallSlideComponent Wall = UCharacterWallSlideComponent::Get(Player);
		return Wall != nullptr && Wall.IsSliding();
	}

	FString InvalidPhysicalState(AHazePlayerCharacter Human, float DeltaTime)
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		if (Movement == nullptr)
			return "";
		// A companion at rest off the ground stands on something; it is not falling.
		if (Movement.IsGrounded() || Movement.Velocity.SizeSquared() < 1.f)
		{
			AirborneTime = 0.f;
			return "";
		}
		if (ItoSwim::InWater(Player) || OnWall() || CarriedByPuzzle())
		{
			AirborneTime = 0.f;
			return "";
		}
		AirborneTime += DeltaTime;
		const float Below = DepthOfFall(Human);
		if (Below > FallBelowHuman && Movement.Velocity.DotProduct(Player.MovementWorldUp) < 0.f)
			return "falling " + int(Below) + " uu below the human";
		if (FallsShort() && Below > TemporaryFall && Above(LastStand, Player.ActorLocation) > TemporaryDrop && Movement.Velocity.DotProduct(Player.MovementWorldUp) < 0.f)
			return "fell short of the next floor, " + int(Below) + " uu below the human";
		if (AirborneTime > AirborneLimit)
			return "airborne for " + int(AirborneTime) + " s";
		return "";
	}

	// Where a missed jump ends in a death volume the companion ignores, the generic fall distances come too late.
	bool FallsShort() const
	{
		return bTemporaryGround || ItoMoleChase::IsRunning();
	}

	void Recover(AHazePlayerCharacter Human, FString Invalid)
	{
		if (Cooldown > (FallsShort() ? TeleportCooldown - TemporaryCooldown : 0.f))
			return;
		ItoLog::Limited("companion:invalid", 2.f, "Companion", "invalid physical state: " + Invalid + " at " + ItoLog::Location(Player.ActorLocation)
			+ ", velocity " + int(UHazeMovementComponent::Get(Player).Velocity.Size()));
		FItoTrailPoint Target;
		// During the chase only spots with a clear line to the human (trail points included) are used; a caught companion still
		// gets the chase's own rescue or original death.
		if (ItoCastleChase::IsActive())
		{
			if (!RecoverInChase(Human, Invalid) && (PickTrailPoint(Human, Target, false) || PickTrailPoint(Human, Target, true)))
				MoveTo(Target, "recovery from " + Invalid + " on the human's path, ahead of the giant doll");
			return;
		}
		FString BridgeReason;
		if (bTemporaryGround && FindMeetingPoint(Human, Target, BridgeReason))
		{
			MoveTo(Target, "recovery from " + Invalid + " beside the human's platform");
			return;
		}
		if (PickTrailPoint(Human, Target, false) || PickTrailPoint(Human, Target, true))
		{
			MoveTo(Target, "recovery from " + Invalid);
			return;
		}
		FVector ReachedUp;
		if (ReachedCheckpoint(Human, Target, ReachedUp) && !RecoveredThereRecently(Target.Location))
		{
			LastRecovery = Target.Location;
			LastRecoveryAt = ItoAssist::Now();
			MoveToOwnSurface(Target, ReachedUp, "recovery from " + Invalid + " at its last reached checkpoint");
			return;
		}
		FString Need;
		FString OwnReason;
		if (ItoGravity::NeedsOwnSurface(Player, Human, Need) && NearestOwnCheckpoint(Human, ItoGravity::Required(Player), Target, OwnReason))
		{
			MoveToOwnSurface(Target, ItoGravity::Required(Player), "recovery from " + Invalid + " on its own gravity surface (" + Need + ")");
			return;
		}
		FString LandingReason;
		if (!SharesGravity(Human) && LandingUp.Equals(Player.MovementWorldUp, 0.1f)
			&& ItoCompanionTrail::Rejection(OwnLanding, Section).IsEmpty()
			&& HasFloorBelow(OwnLanding.Location, LandingReason, OwnLanding.Floor))
		{
			MoveTo(OwnLanding, "recover on the companion's gravity surface");
			return;
		}
		FString MeetingReason;
		if (FindMeetingPoint(Human, Target, MeetingReason))
		{
			MoveTo(Target, "recovery from " + Invalid + " next to the human");
			return;
		}
		UHazeMovementComponent HumanMovement = UHazeMovementComponent::Get(Human);
		const FVector Behind = Human.ActorLocation - Math::ConstrainVectorToPlane(Human.ActorForwardVector, Human.MovementWorldUp).GetSafeNormal() * 200.f;
		FString BesideReason;
		if (SharesGravity(Human) && HumanMovement != nullptr && HumanMovement.IsGrounded() && HasFloorBelow(Behind, BesideReason)
			&& CapsuleFits(Behind, BesideReason))
		{
			FItoTrailPoint Beside;
			Beside.Location = Behind;
			Beside.Rotation = Human.ActorRotation;
			Beside.Section = Section;
			MoveTo(Beside, "recovery from " + Invalid + " behind the grounded human (no validated spot: " + MeetingReason + ")");
			return;
		}
		ItoLog::Limited("companion:norecovery", 10.f, "Companion", "recovery postponed: no validated destination yet (" + MeetingReason + ")");
	}

	// Within the roller's reach while the human is ahead: a validated spot beside the human, otherwise it keeps sprinting after the human.
	bool EscapeChase(AHazePlayerCharacter Human)
	{
		if (Cooldown > 0.f || !ItoCastleChase::CompanionInDanger(Player))
			return false;
		const FString Danger = "within the giant doll's reach while the human is ahead";
		if (!RecoverInChase(Human, Danger))
			return false;
		ItoAuthority::PublishOwner(EItoCompanionMode::Recovery, "giant doll chase", false, true, Danger);
		return true;
	}

	// The passage the human opened may have closed behind it: during the giant doll chase the companion lands beside the human.
	bool RecoverInChase(AHazePlayerCharacter Human, FString Invalid)
	{
		FVector Spot;
		FString Why;
		if (!ItoCastleChase::SpotBesideHuman(Player, Spot, Why))
		{
			ItoLog::Limited("companion:chase-recovery", 5.f, "Companion", "chase recovery postponed: no floor beside the human with a clear line to it ("
				+ Why + "); no teleport through a closed door");
			return false;
		}
		FItoTrailPoint Beside;
		Beside.Location = Spot;
		Beside.Rotation = Human.ActorRotation;
		Beside.Section = Section;
		return MoveTo(Beside, "recovery from " + Invalid + " beside the human, ahead of the giant doll");
	}

	// The native teleport keeps movement state, so velocity and the mesh offset left by launches are cleared with it.
	bool MoveTo(FItoTrailPoint Target, FString Reason, bool bForClaim = false)
	{
		FString Mover = "Companion";
		if (bForClaim)
			Mover = ItoAuthority::ClaimOwner();
		FString Refusal;
		if (!ItoAuthority::AllowsCompanionAt(Mover, Target.Location, Refusal))
			return false;
		StopWalking("teleported", "Reunite");
		FString Destination = "capsule clear";
		CapsuleFits(Target.Location, Destination);
		FString Claimant = ItoAuthority::Holder();
		if (Claimant.IsEmpty())
			Claimant = "none";
		ItoLog::Info("Regroup", "start: " + Reason + "; human " + RegroupState(Player.OtherPlayer) + "; companion " + RegroupState(Player)
			+ "; destination " + ItoLog::Location(Target.Location) + " (" + Destination + ", mover " + Mover + ", claim " + Claimant + "); TeleportActor");
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		const FVector From = Player.ActorLocation;
		float SpeedBefore = 0.f;
		if (Movement != nullptr)
			SpeedBefore = Movement.Velocity.Size();
		Player.TeleportActor(Target.Location, Target.Rotation);
		ItoLog::Info("Regroup", "TeleportActor returned; StopMovement, CleanupCurrentMovementTrail, ResetRotationWithTime");
		if (Movement != nullptr)
			Movement.StopMovement();
		Player.CleanupCurrentMovementTrail();
		Player.MeshOffsetComponent.ResetRotationWithTime(0.f);
		float SpeedAfter = 0.f;
		if (Movement != nullptr)
			SpeedAfter = Movement.Velocity.Size();
		ItoLog::MarkTeleport(Player);
		Cooldown = TeleportCooldown;
		FarTime = 0.f;
		AirborneTime = 0.f;
		ItoLog::Info("Teleport", "companion " + ItoLog::PlayerName(Player) + " moved from " + ItoLog::Location(From) + " to " + ItoLog::Location(Target.Location)
			+ " in " + Target.Section + ": " + Reason + "; destination has floor; speed " + int(SpeedBefore) + " -> " + int(SpeedAfter));
		return true;
	}
}
