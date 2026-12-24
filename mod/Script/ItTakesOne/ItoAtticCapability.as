import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoCoop;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoMechanisms;
import ItTakesOne.ItoAttic;
import Vino.Movement.Components.MovementComponent;
import Vino.PlayerHealth.PlayerHealthStatics;
import Vino.Pickups.PickupActor;
import Vino.Pickups.PlayerPickupComponent;
import Cake.LevelSpecific.Music.Singing.SingingComponent;
import Cake.LevelSpecific.Music.Singing.SongReactionComponent;
import Cake.LevelSpecific.Music.Singing.PowerfulSong.PowerfulSongInfo;
import Cake.LevelSpecific.Music.Cymbal.CymbalComponent;
import Cake.LevelSpecific.Music.Cymbal.CymbalImpactComponent;
import Cake.LevelSpecific.Music.Cymbal.CymbalHitInfo;
import Cake.LevelSpecific.Music.Cymbal.CymbalReceptacle;
import Cake.LevelSpecific.Music.LevelMechanics.Microphone;
import Cake.LevelSpecific.Music.LevelMechanics.MiniatureAmplifier;
import Cake.LevelSpecific.Music.LevelMechanics.Backstage.CablePulse.SpeakerLauchVolume;
import Cake.LevelSpecific.Music.LevelMechanics.Backstage.PortableSpeakerRoom.PortableSpeakerRoomBreakableGlass;
import Cake.LevelSpecific.Music.LevelMechanics.Backstage.MassiveSpeaker.MassiveSpeakerVolumeControl;
import Cake.LevelSpecific.Music.LevelMechanics.Backstage.StudioAPuzzle.StudioAMovingPlatform;
import Cake.LevelSpecific.Music.LevelMechanics.Backstage.StudioAPuzzle.StudioAMicrophone;
import Cake.LevelSpecific.Music.LevelMechanics.Backstage.StudioAPuzzle.StudioACable;
import Cake.LevelSpecific.Music.LevelMechanics.Classic.BridgePuzzle.BridgePiece;
import Cake.LevelSpecific.Clockwork.Actors.LowerClocktower.ClockworkRetractingLever;

// The companion's side of the Attic puzzles worked from two places. Spots are level coordinates; the frames move them into the world.
class UItoAtticCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::GamePlay;

	const FString SpeakerLevel = "/Game/Maps/Music/Backstage/Music_Backstage_PortableSpeakerRoom_BP";
	const FString StudioLevel = "/Game/Maps/Music/Backstage/Music_Backstage_SubBassRoom_BP";
	const FString OrganLevel = "/Game/Maps/Music/Classic/Music_Classic_Organ_BP";
	const FVector SpeakerAnchor = FVector(-96700.f, -21600.f, 18435.f);
	const FVector StudioAnchor = FVector(-28530.f, -21100.f, 11780.f);
	const FVector OrganAnchor = FVector(-57750.f, -17393.f, -8907.f);

	const FVector HatchSpot = FVector(-95910.f, -21700.f, 21235.f);
	const FVector BoothSpot = FVector(-94100.f, -21660.f, 21235.f);
	const FVector BounceSpot = FVector(-97707.f, -21650.f, 18238.f);
	const FVector WallSpot = FVector(-108450.f, -22100.f, 19700.f);
	const FVector DropSpot = FVector(-111800.f, -21700.f, 20050.f);
	const FVector StudioMaySpot = FVector(-38890.f, -21400.f, 11755.f);
	const FVector FluteFarSpot = FVector(-56384.f, -39112.f, -13263.f);
	const FVector BridgeNearSpot = FVector(-57750.f, -17393.f, -8907.f);
	const FVector BridgeFarSpot = FVector(-57784.f, -6883.f, -8767.f);

	const float ScanEvery = 1.f;
	const float StationPriorityReach = 2500.f;
	const float HatchDrop = 150.f;
	const float HatchReach = 330.f;
	const float Settle = 0.5f;
	const float ShoutEvery = 2.5f;
	const float ThrowEvery = 2.f;
	const float RetryEvery = 2.f;
	const float BounceWait = 4.f;
	const float GlassLane = 450.f;
	const float GlassStand = 600.f;
	const float PadReach = 1500.f;
	const float PadGone = 6000.f;
	const float PadLeft = 500.f;
	const float ThrownHeight = 120.f;
	const float PlatformCentre = 130.f;
	const float PlatformHome = 600.f;
	const float PlatformEnd = 800.f;
	const float StudioShoutEvery = 1.f;
	const float BridgeShoutEvery = 1.5f;
	const float BridgeEdge = -17700.f;
	// Out of walking reach on purpose: the task then places the companion on the validated floor below this height.
	const float CrossHeight = 280.f;

	AHazePlayerCharacter Player;
	FVector SpeakerFrame;
	FVector StudioFrame;
	FVector OrganFrame;
	bool bSpeaker = false;
	bool bStudio = false;
	bool bOrgan = false;
	float NextScan = 0.f;

	AMicrophone HatchMic;
	AMicrophone BoothMic;
	AMicrophone RoomMic;
	AMiniatureAmplifier Amp;
	AMassiveSpeakerVolumeControl Fader;
	TArray<APortableSpeakerRoomBreakableGlass> Glasses;
	TArray<AMicrophone> PadMics;
	TArray<ASpeakerLaunchVolume> CodyPads;
	TArray<ASpeakerLaunchVolume> MayPads;
	TArray<bool> PadsDone;
	AStudioAMovingPlatform Platform;
	TArray<AStudioAMicrophone> StudioMics;
	AStudioACable Cable;
	AActor Flute;
	ASpeakerLaunchVolume FlutePad;
	ACymbalReceptacle Receptacle;
	AActor Door;
	AActor BridgeA;
	AActor BridgeB;
	ABridgePiece PieceA;
	ABridgePiece PieceB;
	AClockworkRetractingLever Lever;

	float HatchFloor = 0.f;
	bool bHatchFloor = false;
	AActor ReadyFor;
	float ReadySince = -1.f;
	float BounceSince = -1.f;
	float TriedAt = -100.f;
	bool bPassedWall = false;
	bool bFluteLaunched = false;
	bool bAboard = false;
	bool bCrossing = false;
	bool bNextIsB = false;
	int ShoutsSeen = 0;
	bool bInterrupted = false;
	TArray<USongReactionComponent> HeardSongs;
	TArray<UCymbalImpactComponent> HeardCymbals;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
	}

	bool HasMusicAbility() const
	{
		return Player.IsMay() ? USingingComponent::Get(Player) != nullptr : UCymbalComponent::Get(Player) != nullptr;
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkActivation ShouldActivate() const
	{
		if (!ItoSolo::IsCompanion(Player) || !HasMusicAbility())
			return EHazeNetworkActivation::DontActivate;
		return EHazeNetworkActivation::ActivateLocal;
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkDeactivation ShouldDeactivate() const
	{
		if (!ItoSolo::IsCompanion(Player) || !HasMusicAbility())
			return EHazeNetworkDeactivation::DeactivateLocal;
		return EHazeNetworkDeactivation::DontDeactivate;
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		NextScan = 0.f;
		ResetStep();
	}

	void ResetStep()
	{
		ReadySince = -1.f;
		BounceSince = -1.f;
		TriedAt = -100.f;
		bFluteLaunched = false;
		bAboard = false;
		bCrossing = false;
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		AHazePlayerCharacter Human = Player.OtherPlayer;
		const float Now = ItoAttic::Now();
		if (Now >= NextScan)
		{
			NextScan = Now + ScanEvery;
			ScanRooms();
		}
		if ((!bSpeaker && !bStudio && !bOrgan) || Game::IsInLoadingScreen())
			return;
		if (!ItoCoopTask::Ready(Player) || !ItoCoopTask::Ready(Human))
		{
			if (ItoAttic::IsBusy() && (IsPlayerDead(Player) || IsPlayerDead(Human)))
				bInterrupted = true;
			return;
		}
		if (!StepRooms(Human, Now))
			return;
		if (bInterrupted)
		{
			bInterrupted = false;
			ResetStep();
			ItoAttic::NoteRecovery("the step starts over after a respawn");
		}
		// A place kept from a character switch would hold the companion back from its own side of the puzzle.
		if (ItoAssist::HasStation() && ItoAssist::SeparatedPuzzle() == nullptr)
			ItoAssist::LeavePosition("the Attic puzzle needs the companion");
	}

	bool StepRooms(AHazePlayerCharacter Human, float Now)
	{
		if (bSpeaker && (StepHatch(Human, Now) || StepAmplifier(Human, Now) || StepPads(Human, Now)))
			return true;
		if (bStudio && StepStudio(Human, Now))
			return true;
		return bOrgan && (StepFlute(Human, Now) || StepDoor(Human, Now) || StepBridge(Human, Now));
	}

	// ------------------------------------------------------------------ rooms

	AActor AtticActor(FString Level, FString ActorName)
	{
		AActor Found = Cast<AActor>(FindObject(nullptr, ItoMechanisms::PlacedPath(Level, ActorName)));
		return System::IsValid(Found) ? Found : nullptr;
	}

	void ScanRooms()
	{
		const bool bHadSpeaker = bSpeaker;
		bSpeaker = ItoMechanisms::FrameOf(SpeakerLevel, "Checkpoint12", SpeakerAnchor, SpeakerFrame);
		bStudio = ItoMechanisms::FrameOf(StudioLevel, "Checkpoint_1", StudioAnchor, StudioFrame);
		bOrgan = ItoMechanisms::FrameOf(OrganLevel, "Checkpoint_04_BridgePuzzle_PP", OrganAnchor, OrganFrame);
		if (bSpeaker)
			ScanSpeakerRoom(!bHadSpeaker);
		if (bStudio)
			ScanStudio();
		if (bOrgan)
			ScanOrgan();
	}

	void ScanSpeakerRoom(bool bFresh)
	{
		HatchMic = Cast<AMicrophone>(AtticActor(SpeakerLevel, "BP_Microphone2"));
		BoothMic = Cast<AMicrophone>(AtticActor(SpeakerLevel, "BP_Microphone8"));
		RoomMic = Cast<AMicrophone>(AtticActor(SpeakerLevel, "BP_Microphone7_0"));
		Amp = Cast<AMiniatureAmplifier>(AtticActor(SpeakerLevel, "BP_MiniatureAmplifier_8"));
		Fader = Cast<AMassiveSpeakerVolumeControl>(AtticActor(SpeakerLevel, "BP_MassiveSpeakerVolumeController_2"));
		if (!bFresh)
			return;
		bHatchFloor = false;
		bPassedWall = false;
		Glasses.Empty();
		TArray<AActor> Found;
		Gameplay::GetAllActorsOfClass(APortableSpeakerRoomBreakableGlass::StaticClass(), Found);
		for (AActor Actor : Found)
		{
			APortableSpeakerRoomBreakableGlass Glass = Cast<APortableSpeakerRoomBreakableGlass>(Actor);
			if (Glass != nullptr)
				Glasses.Add(Glass);
		}
		PadMics.Empty();
		CodyPads.Empty();
		MayPads.Empty();
		PadsDone.Empty();
		AddPad("BP_Microphone9", "SpeakerLaunchVolume10_1", "SpeakerLaunchVolume10_1");
		AddPad("BP_Microphone4", "SpeakerLaunchVolume7", "SpeakerLaunchVolume8");
		AddPad("BP_Microphone3", "LaunchVolume_Cody", "LaunchVolume_May");
	}

	void AddPad(FString Mic, FString CodyPad, FString MayPad)
	{
		PadMics.Add(Cast<AMicrophone>(AtticActor(SpeakerLevel, Mic)));
		CodyPads.Add(Cast<ASpeakerLaunchVolume>(AtticActor(SpeakerLevel, CodyPad)));
		MayPads.Add(Cast<ASpeakerLaunchVolume>(AtticActor(SpeakerLevel, MayPad)));
		PadsDone.Add(false);
	}

	void ScanStudio()
	{
		Platform = Cast<AStudioAMovingPlatform>(AtticActor(StudioLevel, "BP_StudioAMovingPlatform_2"));
		Cable = Cast<AStudioACable>(AtticActor(StudioLevel, "BP_StudioACable_2"));
		StudioMics.Empty();
		StudioMics.Add(Cast<AStudioAMicrophone>(AtticActor(StudioLevel, "BP_StudioAMicrophone2")));
		StudioMics.Add(Cast<AStudioAMicrophone>(AtticActor(StudioLevel, "BP_StudioAMicrophone3")));
		StudioMics.Add(Cast<AStudioAMicrophone>(AtticActor(StudioLevel, "BP_StudioAMicrophone4")));
		StudioMics.Add(Cast<AStudioAMicrophone>(AtticActor(StudioLevel, "BP_StudioAMicrophone_2")));
	}

	void ScanOrgan()
	{
		Flute = AtticActor(OrganLevel, "BP_GenericPowerfulSongActor4");
		FlutePad = Cast<ASpeakerLaunchVolume>(AtticActor(OrganLevel, "SpeakerLaunchVolume_1"));
		Receptacle = Cast<ACymbalReceptacle>(AtticActor(OrganLevel, "BP_CymbalReceptacle_2"));
		Door = AtticActor(OrganLevel, "BP_GenericPowerfulSongActor3_2");
		BridgeA = AtticActor(OrganLevel, "BP_GenericPowerfulSongActor2");
		BridgeB = AtticActor(OrganLevel, "BP_GenericPowerfulSongActor_2");
		PieceA = Cast<ABridgePiece>(AtticActor(OrganLevel, "BP_BridgePiece3_P"));
		PieceB = Cast<ABridgePiece>(AtticActor(OrganLevel, "BP_BridgePiece4_P"));
		Lever = Cast<AClockworkRetractingLever>(AtticActor(OrganLevel, "BP_ClockworkRetractingLever_2"));
	}

	// ------------------------------------------------------------------ shared pieces

	bool IsUsable(AActor Actor) const
	{
		return System::IsValid(Actor) && !Actor.IsActorBeingDestroyed();
	}

	bool IsSwitchedOn(AActor Actor) const
	{
		if (!IsUsable(Actor))
			return false;
		AHazeActor Mechanism = Cast<AHazeActor>(Actor);
		return Mechanism == nullptr || !Mechanism.IsActorDisabled();
	}

	bool IsStanding(AHazePlayerCharacter Character) const
	{
		UHazeMovementComponent Move = UHazeMovementComponent::Get(Character);
		return Move != nullptr && Move.IsGrounded();
	}

	float FlatTo(FVector From, FVector To) const
	{
		return FVector(To.X - From.X, To.Y - From.Y, 0.f).Size();
	}

	// The companion waits on something that throws it into the air: once there, it is never placed back during the throw.
	bool BoardAndWait(AActor Mechanism, FString Family, FString HumanGoal, FString CompanionGoal, FString Awaited, FVector Station, float Arrive, int Priority)
	{
		if (IsStanding(Player) && FlatTo(Player.ActorLocation, Station) > PadLeft)
			bAboard = false;
		const bool bOn = ItoCoopTask::Post(Mechanism, Family, HumanGoal, CompanionGoal, Awaited, Station, Arrive, !bAboard, Priority);
		if (bOn && IsStanding(Player))
			bAboard = true;
		return bOn;
	}

	bool WasThrown(AActor Pad) const
	{
		return bAboard && !IsStanding(Player) && Player.ActorLocation.Z > Pad.ActorLocation.Z + ThrownHeight;
	}

	// True once the condition of this mechanism has held for Settle.
	bool HasSettled(AActor Mechanism, bool bCondition, float Now)
	{
		if (!bCondition)
		{
			if (ReadyFor == Mechanism)
				ReadySince = -1.f;
			return false;
		}
		if (ReadySince < 0.f || ReadyFor != Mechanism)
			ReadySince = Now;
		ReadyFor = Mechanism;
		return Now - ReadySince >= Settle;
	}

	// The floor under a spot, so a station never hangs above it.
	FVector Grounded(FVector Spot) const
	{
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Player.OtherPlayer);
		FHitResult Hit;
		System::LineTraceSingle(Spot + FVector::UpVector * 200.f, Spot - FVector::UpVector * 800.f, ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Hit, true);
		if (!Hit.bBlockingHit)
			return Spot;
		return FVector(Spot.X, Spot.Y, Hit.ImpactPoint.Z);
	}

	// Another mechanism of the same puzzle takes the companion's task over at once.
	void HandOver(AActor From, FString Why)
	{
		if (IsUsable(From) && ItoCoopTask::IsActive(From))
			ItoCoopTask::Yield(From, Why);
	}

	void FaceToward(FVector Location)
	{
		const FVector Direction = FVector(Location.X - Player.ActorLocation.X, Location.Y - Player.ActorLocation.Y, 0.f).GetSafeNormal();
		UHazeMovementComponent Move = UHazeMovementComponent::Get(Player);
		if (Move != nullptr && !Direction.IsNearlyZero())
			Move.SetTargetFacingDirection(Direction, 10.f);
	}

	void ShoutAt(AActor Target, AActor Mechanism, float Every)
	{
		if (!IsUsable(Target) || !ItoCoopTask::CanAct(Mechanism) || ItoAttic::SinceShout() < Every)
			return;
		USongReactionComponent Reaction = USongReactionComponent::Get(Target);
		if (Reaction == nullptr || !Reaction.IsPowerfulSongEnabled())
			return;
		FaceToward(Reaction.WorldLocation);
		ListenToSong(Reaction);
		ItoAttic::AskShout(Reaction);
	}

	void ThrowAt(UCymbalImpactComponent Impact, AActor Mechanism)
	{
		if (!System::IsValid(Impact) || !Impact.bCymbalImpactEnabled || !ItoCoopTask::CanAct(Mechanism) || ItoAttic::SinceThrow() < ThrowEvery)
			return;
		FaceToward(Impact.WorldLocation);
		ListenToCymbal(Impact);
		ItoAttic::AskThrow(Impact);
	}

	void ListenToSong(USongReactionComponent Reaction)
	{
		if (HeardSongs.Contains(Reaction))
			return;
		HeardSongs.Add(Reaction);
		Reaction.OnPowerfulSongImpact.AddUFunction(this, n"SongLanded");
	}

	void ListenToCymbal(UCymbalImpactComponent Impact)
	{
		if (HeardCymbals.Contains(Impact))
			return;
		HeardCymbals.Add(Impact);
		Impact.OnCymbalHit.AddUFunction(this, n"CymbalLanded");
	}

	UFUNCTION()
	private void SongLanded(FPowerfulSongInfo Info)
	{
		if (Info.Instigator == Player && ItoSolo::IsCompanion(Player))
			ItoAttic::NoteShoutLanded();
	}

	UFUNCTION()
	private void CymbalLanded(FCymbalHitInfo HitInfo)
	{
		if (HitInfo.Instigator == Player && ItoSolo::IsCompanion(Player))
			ItoAttic::NoteThrowLanded();
	}

	// ------------------------------------------------------------------ rehearsal hatch

	bool StepHatch(AHazePlayerCharacter Human, float Now)
	{
		if (!IsUsable(HatchMic) || !HatchMic.SongReaction.IsPowerfulSongEnabled())
			return false;
		const FVector Hatch = SpeakerFrame + HatchSpot;
		AHazePlayerCharacter Cody = Game::GetCody();
		if (FlatTo(Human.ActorLocation, Hatch) > StationPriorityReach || FMath::Abs(Human.ActorLocation.Z - Hatch.Z) > StationPriorityReach)
			return false;
		if (!bHatchFloor)
		{
			HatchFloor = Grounded(Hatch).Z;
			bHatchFloor = true;
		}
		if (FlatTo(Cody.ActorLocation, Hatch) < StationPriorityReach && Cody.ActorLocation.Z < HatchFloor - HatchDrop)
		{
			if (ItoCoopTask::IsActive(HatchMic))
				ItoCoopTask::Confirm(HatchMic, "the hatch opened under Cody");
			ItoAttic::NoteCompleted(ItoAttic::HatchPuzzle, "Cody fell through the open hatch");
			return false;
		}
		if (Player.IsCody())
			WaitOnHatch(Hatch);
		else
			OpenHatch(Hatch, Cody, Now);
		return true;
	}

	void WaitOnHatch(FVector Hatch)
	{
		const bool bOn = BoardAndWait(HatchMic, "HatchDrop", "sings into the microphone", "stands on the hatch until it opens", "May's Powerful Song on the microphone",
			FVector(Hatch.X, Hatch.Y, HatchFloor), 90.f, 40);
		ItoAttic::NoteStep(HatchMic, ItoAttic::HatchPuzzle, bOn ? "Cody on the hatch" : "Cody on the way to the hatch", "sings into the microphone behind the glass",
			"stays on the hatch");
		ItoAttic::SetWait(bOn ? "May's Powerful Song" : "Cody reaching the hatch", "Cody below the hatch", "BP_BouncingSpeaker_2 and BP_BouncingSpeaker2");
	}

	void OpenHatch(FVector Hatch, AHazePlayerCharacter Cody, float Now)
	{
		const bool bReady = ItoCoopTask::Post(HatchMic, "HatchSong", "stands on the hatch", "sings into the microphone", "Cody standing on the hatch",
			Grounded(SpeakerFrame + BoothSpot), 200.f, true, 40);
		const bool bOn = FlatTo(Cody.ActorLocation, Hatch) < HatchReach && IsStanding(Cody);
		if (HasSettled(HatchMic, bOn, Now) && bReady)
			ShoutAt(HatchMic, HatchMic, ShoutEvery);
		ItoAttic::NoteStep(HatchMic, ItoAttic::HatchPuzzle, bOn ? "Cody on the hatch" : "Cody not on the hatch", "stands on the hatch", "sings into the microphone behind the glass");
		ItoAttic::SetWait(bOn ? (bReady ? "the hatch opening" : "May reaching the microphone") : "Cody stepping on the hatch", "Cody below the hatch",
			bOn ? "BP_BouncingSpeaker_2 and BP_BouncingSpeaker2" : "");
	}

	// ------------------------------------------------------------------ portable speaker

	bool InAmplifierRoom(FVector Local) const
	{
		return Local.X > -113500.f && Local.X < -94500.f && Local.Y > -25500.f && Local.Y < -18000.f && Local.Z > 17000.f && Local.Z < 20900.f;
	}

	bool StepAmplifier(AHazePlayerCharacter Human, float Now)
	{
		if (!IsUsable(Amp) || !IsUsable(BoothMic) || !IsUsable(RoomMic) || !IsUsable(Fader))
			return false;
		const FVector Local = Game::GetCody().ActorLocation - SpeakerFrame;
		if (!InAmplifierRoom(Local))
			return false;
		if (Player.IsMay())
			SingForAmplifier(Now);
		else
			CarryAmplifier(Local, Now);
		return true;
	}

	void SingForAmplifier(float Now)
	{
		const bool bReady = ItoCoopTask::Post(BoothMic, "AmplifierSong", "aims the portable speaker", "sings into the wireless microphone", "the portable speaker aimed at its target",
			Grounded(SpeakerFrame + BoothSpot), 400.f, true, 40);
		FString Target = "";
		const bool bAimed = AmplifierTarget(Target);
		if (HasSettled(BoothMic, bAimed, Now) && bReady)
			ShoutAt(BoothMic, BoothMic, ShoutEvery);
		ItoAttic::NoteStep(BoothMic, ItoAttic::AmplifierPuzzle, bAimed ? "speaker aimed at " + Target : "speaker not aimed", "carries and aims the speaker, then holds the volume up",
			"sings into the wireless microphone from the booth");
		ItoAttic::SetWait(bAimed ? "the blast reaching " + Target : "the speaker facing a glass, or the last microphone with the volume above 90% (now "
			+ int(Fader.GetProgressPercentage() * 100.f) + "%)", "the blast on the last microphone at more than 90% volume", "");
	}

	// The original cone decides: a glass it reaches, or the last microphone while the volume is up.
	bool AmplifierTarget(FString& OutTarget)
	{
		TArray<FAmplifierImpactNetInfo> Hits;
		Amp.GatherImpacts(Hits);
		for (FAmplifierImpactNetInfo Hit : Hits)
		{
			AActor Actor = Hit.ImpactComp.Owner;
			if (Actor == RoomMic && Fader.GetProgressPercentage() > 0.9f)
			{
				OutTarget = "the last microphone";
				return true;
			}
			if (Cast<APortableSpeakerRoomBreakableGlass>(Actor) != nullptr)
			{
				OutTarget = "a glass wall";
				return true;
			}
		}
		return false;
	}

	void CarryAmplifier(FVector Local, float Now)
	{
		UPlayerPickupComponent Pickup = UPlayerPickupComponent::Get(Player);
		if (Pickup == nullptr)
			return;
		const FString Human = "sings into the wireless microphone";
		if (Fader.PushingPlayer == Player)
		{
			ItoAttic::NoteStep(Fader, ItoAttic::AmplifierPuzzle, "Cody holds the volume", Human, "pushes the volume up");
			ItoAttic::SetWait(Fader.GetProgressPercentage() > 0.9f ? "May's Powerful Song" : "the volume above 90%", "the blast on the last microphone at more than 90% volume", "");
			return;
		}
		if (Pickup.IsHoldingObject() && Pickup.CurrentPickup == Amp)
			CarryOn(Pickup, Local, Now);
		else if (IsAmplifierPlaced())
			TakeVolume(Now);
		else
			FetchAmplifier(Pickup, Local, Now);
	}

	void FetchAmplifier(UPlayerPickupComponent Pickup, FVector Local, float Now)
	{
		const FVector AmpLocal = Amp.ActorLocation - SpeakerFrame;
		const bool bBelow = Local.X > -99500.f && AmpLocal.X < -99500.f;
		ItoAttic::NoteStep(Amp, ItoAttic::AmplifierPuzzle, bBelow ? "Cody on the way to the launch pad" : "Cody on the way to the speaker", "waits in the booth", "fetches the portable speaker");
		ItoAttic::SetWait("Cody holding the portable speaker", "the blast on the last microphone at more than 90% volume", "");
		if (!IsStanding(Player))
		{
			if (bAboard)
				ItoCoopTask::Post(Amp, "AmplifierCarrier", "sings into the wireless microphone", "fetches and aims the portable speaker", "Cody landing at the speaker", Amp.ActorLocation, 90.f, false, 40);
			return;
		}
		FVector Station = Amp.ActorLocation;
		if (bBelow)
		{
			if (BounceSince < 0.f && FlatTo(Local, BounceSpot) < 200.f)
			{
				BounceSince = Now;
				bAboard = true;
			}
			if (BounceSince < 0.f || Now - BounceSince < BounceWait)
				Station = Grounded(SpeakerFrame + BounceSpot);
			else if (Now - TriedAt > RetryEvery)
			{
				TriedAt = Now;
				bAboard = false;
				ItoAttic::NoteRecovery("the launch pad did not carry Cody up; placed at the portable speaker");
			}
		}
		else
		{
			BounceSince = -1.f;
			bAboard = false;
		}
		const bool bThere = ItoCoopTask::Post(Amp, "AmplifierCarrier", "sings into the wireless microphone", "fetches and aims the portable speaker", "May's Powerful Song", Station, 90.f, true, 40);
		if (!bThere || bBelow || !ItoCoopTask::CanAct(Amp) || Now - TriedAt < RetryEvery)
			return;
		TriedAt = Now;
		Pickup.ForcePickUp(Amp);
	}

	void CarryOn(UPlayerPickupComponent Pickup, FVector Local, float Now)
	{
		BounceSince = -1.f;
		if (Local.X > -104000.f)
			bPassedWall = false;
		const FVector Goal = Grounded(SpeakerFrame + (bPassedWall ? DropSpot : WallSpot));
		APortableSpeakerRoomBreakableGlass Glass = NextGlass(Player.ActorLocation, Goal);
		if (Glass != nullptr)
		{
			AimThroughGlass(Glass, Goal);
			return;
		}
		ItoAttic::NoteStep(Amp, ItoAttic::AmplifierPuzzle, bPassedWall ? "Cody carries the speaker to the last microphone" : "Cody carries the speaker past the glass", "waits in the booth",
			"carries the portable speaker");
		ItoAttic::SetWait("Cody setting the speaker down facing the last microphone", "the blast on the last microphone at more than 90% volume", "");
		if (!IsStanding(Player))
			return;
		const bool bThere = ItoCoopTask::Post(Amp, "AmplifierCarrier", "sings into the wireless microphone", "fetches and aims the portable speaker", "the speaker set down", Goal, 90.f, true, 40);
		if (!bThere || !ItoCoopTask::CanAct(Amp))
			return;
		if (!bPassedWall)
		{
			bPassedWall = true;
			return;
		}
		SetDown(Pickup);
	}

	void AimThroughGlass(APortableSpeakerRoomBreakableGlass Glass, FVector Goal)
	{
		FVector Stand = Player.ActorLocation;
		if (FlatTo(Stand, Glass.ActorLocation) > GlassStand + 100.f)
			Stand = StandBefore(Glass.ActorLocation, Goal, Stand.Z);
		const bool bThere = ItoCoopTask::Post(Amp, "AmplifierCarrier", "sings into the wireless microphone", "fetches and aims the portable speaker", "May's Powerful Song", Stand, 120.f, true, 40);
		if (bThere)
			TurnAmplifier(Glass.ActorLocation);
		ItoAttic::NoteStep(Amp, ItoAttic::AmplifierPuzzle, bThere ? "speaker aimed at the glass" : "Cody carries the speaker to the glass", "sings into the wireless microphone", "aims the speaker at the glass");
		ItoAttic::SetWait(bThere ? "May's Powerful Song" : "Cody reaching the glass", "the blast on the last microphone at more than 90% volume", "");
	}

	FVector StandBefore(FVector Glass, FVector Goal, float Height) const
	{
		const FVector Along = FVector(Goal.X - Player.ActorLocation.X, Goal.Y - Player.ActorLocation.Y, 0.f).GetSafeNormal();
		const FVector Spot = Glass - Along * GlassStand;
		return FVector(Spot.X, Spot.Y, Height);
	}

	// The nearest whole glass across the straight way to Goal.
	APortableSpeakerRoomBreakableGlass NextGlass(FVector From, FVector Goal) const
	{
		const FVector Way = FVector(Goal.X - From.X, Goal.Y - From.Y, 0.f);
		const FVector Along = Way.GetSafeNormal();
		APortableSpeakerRoomBreakableGlass Best = nullptr;
		float BestAhead = Way.Size();
		for (APortableSpeakerRoomBreakableGlass Glass : Glasses)
		{
			if (!IsUsable(Glass) || !Glass.AmplifierImpactComponent.IsValidImpact())
				continue;
			const FVector Offset = FVector(Glass.ActorLocation.X - From.X, Glass.ActorLocation.Y - From.Y, 0.f);
			const float Ahead = Offset.DotProduct(Along);
			const FVector Aside = Offset - Along * Ahead;
			if (Ahead < 0.f || Ahead >= BestAhead || Aside.Size() > GlassLane)
				continue;
			Best = Glass;
			BestAhead = Ahead;
		}
		return Best;
	}

	// Degrees the speaker has to turn so its own cone faces Target.
	float AmplifierTurn(FVector Target) const
	{
		const FVector Want = Target - Amp.ConeDetection.WorldLocation;
		return FMath::FindDeltaAngleDegrees(Amp.ConeDetection.ForwardVector.Rotation().Yaw, Want.Rotation().Yaw);
	}

	void TurnAmplifier(FVector Target)
	{
		const float Turn = AmplifierTurn(Target);
		UHazeMovementComponent Move = UHazeMovementComponent::Get(Player);
		if (Move == nullptr || FMath::Abs(Turn) < 4.f)
			return;
		Move.SetTargetFacingDirection(Player.ActorForwardVector.RotateAngleAxis(Turn, FVector::UpVector), 10.f);
	}

	void SetDown(UPlayerPickupComponent Pickup)
	{
		const FVector Toward = FVector(RoomMic.ActorLocation.X - Player.ActorLocation.X, RoomMic.ActorLocation.Y - Player.ActorLocation.Y, 0.f).GetSafeNormal();
		const FVector Spot = Player.ActorLocation + Toward * 120.f;
		Pickup.ForceDropInstant_Local_NoAnim();
		Amp.SetActorLocation(Spot);
		FRotator Facing = Amp.ActorRotation;
		Facing.Yaw += AmplifierTurn(RoomMic.ActorLocation);
		Amp.SetActorRotation(Facing);
		ItoLog::Info("Attic", "companion Cody set the portable speaker down at " + ItoLog::Location(Spot) + " facing " + RoomMic.Name);
	}

	bool IsAmplifierPlaced() const
	{
		return !Amp.IsPickedUp() && FlatTo(Amp.ActorLocation, RoomMic.ActorLocation) < 1500.f && FMath::Abs(AmplifierTurn(RoomMic.ActorLocation)) < 20.f;
	}

	void TakeVolume(float Now)
	{
		HandOver(Amp, "the speaker faces the last microphone; the volume is next");
		ItoAttic::NoteStep(Fader, ItoAttic::AmplifierPuzzle, "Cody on the way to the volume", "sings into the wireless microphone", "takes the volume control");
		ItoAttic::SetWait("Cody holding the volume control", "the blast on the last microphone at more than 90% volume", "");
		const bool bThere = ItoCoopTask::Post(Fader, "MassiveSpeakerVolume", "sings into the microphone", "pushes against the speaker", "the 90 percent signal and song",
			Fader.Interaction.WorldLocation, 150.f, true, 45);
		if (!bThere || !ItoCoopTask::CanAct(Fader) || Now - TriedAt < RetryEvery)
			return;
		TriedAt = Now;
		ItoCoop::EnterSeat(Player, Fader, "volume pusher", true);
		Fader.Interaction.StartActivating(Player);
	}

	// ------------------------------------------------------------------ speaker launch pads

	bool StepPads(AHazePlayerCharacter Human, float Now)
	{
		for (int i = 0; i < PadMics.Num(); ++i)
		{
			if (!IsUsable(PadMics[i]) || !IsUsable(CodyPads[i]) || !IsUsable(MayPads[i]))
				continue;
			const FVector Mic = PadMics[i].ActorLocation;
			if (PadsDone[i] && Human.ActorLocation.Distance(Mic) > PadGone)
				PadsDone[i] = false;
			if (PadsDone[i])
				continue;
			if (Player.IsCody() ? BoardPad(i, Human) : SingForPad(i, Human, Now))
				return true;
		}
		return false;
	}

	bool WasLaunched(AHazePlayerCharacter Character, AActor Pad) const
	{
		if (Character == Player)
			return WasThrown(Pad);
		return !IsStanding(Character) && Character.ActorLocation.Z > Pad.ActorLocation.Z + 500.f;
	}

	bool BoardPad(int Index, AHazePlayerCharacter Human)
	{
		AMicrophone Mic = PadMics[Index];
		ASpeakerLaunchVolume Pad = CodyPads[Index];
		if (ItoCoopTask::IsActive(Mic) && WasLaunched(Player, Pad))
		{
			FinishPad(Index, "the speaker launched Cody");
			return false;
		}
		if (Human.ActorLocation.Distance(Mic.ActorLocation) > PadReach || !IsStanding(Player) || FMath::Abs(Player.ActorLocation.Z - Pad.ActorLocation.Z) > 900.f)
			return false;
		const bool bOn = BoardAndWait(Mic, "SpeakerLaunch", "sings into the microphone", "stands on the speaker", "May's Powerful Song on the microphone", Pad.ActorLocation, 100.f, 35);
		ItoAttic::NoteStep(Mic, ItoAttic::PadPuzzle, bOn ? "Cody on the speaker" : "Cody on the way to the speaker", "sings into the microphone, then runs to the speaker", "stays on the speaker");
		ItoAttic::SetWait(bOn ? "May's Powerful Song" : "Cody reaching the speaker", "Cody launched by the speaker", "" + Pad.Name);
		return true;
	}

	bool SingForPad(int Index, AHazePlayerCharacter Human, float Now)
	{
		AMicrophone Mic = PadMics[Index];
		ASpeakerLaunchVolume Pad = MayPads[Index];
		if (ItoCoopTask::IsActive(Mic) && WasLaunched(Human, Pad))
		{
			FinishPad(Index, "the speaker launched Cody");
			return false;
		}
		const bool bOn = CodyPads[Index].OverlappingPlayers.Contains(Human) || Pad.OverlappingPlayers.Contains(Human);
		if (!bOn && !ItoCoopTask::IsActive(Mic))
			return false;
		const bool bReady = BoardAndWait(Mic, "SpeakerLaunch", "stands on the speaker", "sings into the microphone from the speaker", "Cody standing on the speaker", Pad.ActorLocation, 130.f, 35);
		if (HasSettled(Mic, bOn, Now) && bReady)
			ShoutAt(Mic, Mic, ShoutEvery + 1.f);
		ItoAttic::NoteStep(Mic, ItoAttic::PadPuzzle, bOn ? "Cody on the speaker" : "Cody off the speaker", "stands on the speaker", "sings into the microphone");
		ItoAttic::SetWait(bOn ? "the pulse reaching the speaker" : "Cody stepping on the speaker", "both launched by the speaker", bOn ? "" + Pad.Name : "");
		return bOn;
	}

	void FinishPad(int Index, FString Effect)
	{
		PadsDone[Index] = true;
		bAboard = false;
		ItoCoopTask::Confirm(PadMics[Index], Effect);
		ItoAttic::NoteCompleted(ItoAttic::PadPuzzle, Effect);
	}

	// ------------------------------------------------------------------ Studio A

	bool StepStudio(AHazePlayerCharacter Human, float Now)
	{
		if (!IsUsable(Platform) || !IsUsable(Cable))
			return false;
		if (Cable.bHasBeenSnapped)
		{
			if (ItoCoopTask::IsActive(Platform))
				ItoCoopTask::Confirm(Platform, "the cable is cut");
			else if (ItoCoopTask::IsActive(Cable))
				ItoCoopTask::Confirm(Cable, "the cable is cut");
			return false;
		}
		const FVector Local = Human.ActorLocation - StudioFrame;
		if (Local.X < -41000.f || Local.X > -27000.f || Local.Y < -25000.f || Local.Y > -16500.f || Local.Z < 10900.f || Local.Z > 14000.f)
			return false;
		if (Player.IsMay())
			SteerPlatform(Human);
		else
			RidePlatform();
		return true;
	}

	// The arm Cody stands on is the way he wants to go; the middle of the platform stops the song.
	bool PlatformWish(FVector Offset, EMonitorDirection& OutWish) const
	{
		const float AlongX = FMath::Abs(Offset.X);
		const float AlongY = FMath::Abs(Offset.Y);
		if (FMath::Max(AlongX, AlongY) < PlatformCentre)
			return false;
		if (AlongX >= AlongY)
			OutWish = Offset.X > 0.f ? EMonitorDirection::Down : EMonitorDirection::Up;
		else
			OutWish = Offset.Y > 0.f ? EMonitorDirection::Left : EMonitorDirection::Right;
		return true;
	}

	AStudioAMicrophone MicrophoneFor(EMonitorDirection Wish) const
	{
		for (AStudioAMicrophone Mic : StudioMics)
		{
			if (IsUsable(Mic) && Mic.ConnectedMonitor != nullptr && Mic.ConnectedMonitor.MonitorDirection == Wish)
				return Mic;
		}
		return nullptr;
	}

	void SteerPlatform(AHazePlayerCharacter Human)
	{
		const bool bReady = ItoCoopTask::Post(Platform, "StudioAPlatform", "rides the platform", "sings into the microphones that move the platform", "Cody choosing a side of the platform",
			Grounded(StudioFrame + StudioMaySpot), 300.f, true, 40);
		const bool bRides = Platform.PlayersOnPlatformArray.Contains(Human);
		EMonitorDirection Wish = EMonitorDirection::Up;
		const bool bMoves = bRides && PlatformWish(Human.ActorLocation - Platform.ActorLocation, Wish);
		if (bMoves && bReady)
			ShoutAt(MicrophoneFor(Wish), Platform, StudioShoutEvery);
		ItoAttic::NoteStep(Platform, ItoAttic::StudioPuzzle, bRides ? "Cody on the platform" : "Cody off the platform", "stands on the side of the platform to move to, then cuts the cable",
			"sings into the microphone of that side");
		ItoAttic::SetWait(bRides ? (bMoves ? "the platform carrying Cody" : "Cody stepping off the middle of the platform") : "Cody on the platform", "the cable cut by three cymbal hits",
			bRides ? "BP_StudioAMovingPlatform_2" : "");
	}

	void RidePlatform()
	{
		const FVector End = StudioFrame + StudioAnchor;
		const FVector Here = Player.ActorLocation;
		if (Here.X > End.X - 700.f)
		{
			CutCable(End);
			return;
		}
		const bool bRides = Platform.PlayersOnPlatformArray.Contains(Player);
		const bool bHome = FlatTo(Platform.ActorLocation, Platform.StartWorldLoc) < PlatformHome && !Platform.bPlatformDisintegrating;
		FVector Station = Platform.ActorLocation;
		if (!bRides && bHome)
			Station += FVector::UpVector * CrossHeight;
		else if (bRides && FlatTo(Platform.ActorLocation, End) < PlatformEnd)
			Station = End + FVector::UpVector * CrossHeight;
		else if (!bRides && !bHome)
			Station = Grounded(StudioFrame + StudioMaySpot);
		ItoCoopTask::Post(Platform, "StudioAPlatform", "sings into the microphones that move the platform", "rides the platform", "the platform reaching the far side", Station, 110.f, true, 40);
		ItoAttic::NoteStep(Platform, ItoAttic::StudioPuzzle, bRides ? "Cody on the platform" : "Cody on the way to the platform", "sings into the microphones to move the platform",
			"stays on the platform until the far side");
		ItoAttic::SetWait(bRides ? "the platform reaching the far side" : (bHome ? "Cody boarding the platform" : "the platform back at its start"), "the cable cut by three cymbal hits",
			bRides ? "BP_StudioAMovingPlatform_2" : "");
	}

	void CutCable(FVector End)
	{
		HandOver(Platform, "Cody is on the far side; the cable is next");
		const bool bThere = ItoCoopTask::Post(Cable, "StudioACable", "waits for the way across", "cuts the cable with his cymbal", "the third hit on the cable", End, 350.f, true, 40);
		if (bThere)
			ThrowAt(Cable.CymbalImpactComp, Cable);
		ItoAttic::NoteStep(Cable, ItoAttic::StudioPuzzle, "Cody on the far side", "waits for the way across", "cuts the cable with his cymbal");
		ItoAttic::SetWait("cymbal hits on the cable, " + Cable.ImpactCounter + " of 3", "the cable cut by three cymbal hits", "");
	}

	// ------------------------------------------------------------------ flute and swing rope

	bool StepFlute(AHazePlayerCharacter Human, float Now)
	{
		if (!IsUsable(Flute) || !IsUsable(FlutePad))
			return false;
		if (!IsSwitchedOn(Receptacle))
		{
			if (IsUsable(Receptacle) && ItoCoopTask::IsActive(Receptacle))
			{
				ItoCoopTask::Confirm(Receptacle, "the rope is cut");
				ItoAttic::NoteCompleted(ItoAttic::FlutePuzzle, "the rope is cut and the swing points came down");
			}
			return false;
		}
		const FVector Local = Human.ActorLocation - OrganFrame;
		if (Local.X < -59500.f || Local.X > -43500.f || Local.Y < -44000.f || Local.Y > -37000.f || Local.Z < -14500.f)
			return false;
		if (Player.IsMay())
			return BlowFlute(Human, Now);
		CrossByFlute();
		return true;
	}

	bool BlowFlute(AHazePlayerCharacter Human, float Now)
	{
		const bool bOn = FlutePad.OverlappingPlayers.Contains(Human);
		if (!HasSettled(Flute, bOn, Now))
			return false;
		ItoCoopTask::Post(Flute, "FluteLaunch", "stands on the flute", "sings into the flute", "Cody launched by the flute", Player.ActorLocation, 300.f, false, 40);
		ShoutAt(Flute, Flute, ShoutEvery);
		ItoAttic::NoteStep(Flute, ItoAttic::FlutePuzzle, "Cody on the flute", "stands on the flute, swings across and cuts the rope", "sings into the flute");
		ItoAttic::SetWait("the flute launching Cody", "Cody's cymbal in the rope", "SpeakerLaunchVolume_1");
		return true;
	}

	void CrossByFlute()
	{
		const FVector Far = OrganFrame + FluteFarSpot;
		const FVector Pad = FlutePad.ActorLocation;
		if (FlatTo(Player.ActorLocation, Far) < 2000.f)
		{
			CutRope(Far);
			return;
		}
		if (WasThrown(FlutePad))
			bFluteLaunched = true;
		bool bThere = false;
		if (bFluteLaunched)
			ItoCoopTask::Post(Flute, "FluteLaunch", "sings into the flute", "crosses to the rope", "Cody across", Far + FVector::UpVector * CrossHeight, 110.f, true, 40);
		else
			bThere = BoardAndWait(Flute, "FluteLaunch", "sings into the flute", "stands on the flute", "May's Powerful Song on the flute", Pad, 110.f, 40);
		ItoAttic::NoteStep(Flute, ItoAttic::FlutePuzzle, bFluteLaunched ? "Cody crosses" : (bThere ? "Cody on the flute" : "Cody on the way to the flute"), "sings into the flute",
			"stays on the flute, then crosses to the rope");
		ItoAttic::SetWait(bThere ? "May's Powerful Song" : "Cody reaching his place", "Cody's cymbal in the rope", bThere ? "SpeakerLaunchVolume_1" : "");
	}

	void CutRope(FVector Far)
	{
		HandOver(Flute, "Cody is across; the rope is next");
		bFluteLaunched = false;
		bAboard = false;
		const bool bThere = ItoCoopTask::Post(Receptacle, "SwingRope", "waits for the swing points", "cuts the rope with his cymbal", "the cymbal in the rope", Far, 400.f, true, 40);
		if (bThere)
			ThrowAt(Receptacle.CymbalImpactComp, Receptacle);
		ItoAttic::NoteStep(Receptacle, ItoAttic::FlutePuzzle, "Cody at the rope", "waits for the swing points", "cuts the rope with his cymbal");
		ItoAttic::SetWait("the cymbal reaching the rope", "Cody's cymbal in the rope", "");
	}

	// ------------------------------------------------------------------ shout door

	bool StepDoor(AHazePlayerCharacter Human, float Now)
	{
		if (Player.IsCody() || !IsSwitchedOn(Door))
			return false;
		const bool bNear = Human.ActorLocation.Distance(Door.ActorLocation) < 900.f;
		if (!HasSettled(Door, bNear, Now))
			return false;
		ItoCoopTask::Post(Door, "ShoutDoor", "waits at the door", "sings the door open", "the door opening", Player.ActorLocation, 300.f, false, 35);
		ShoutAt(Door, Door, ShoutEvery);
		ItoAttic::NoteStep(Door, ItoAttic::DoorPuzzle, "door closed", "waits at the door", "sings the door open");
		ItoAttic::SetWait("the door opening", "the door's song target switched off by the level", "");
		return true;
	}

	// ------------------------------------------------------------------ trumpet bridge

	bool StepBridge(AHazePlayerCharacter Human, float Now)
	{
		if (!IsUsable(PieceA) || !IsUsable(PieceB) || !IsUsable(Lever) || !IsUsable(BridgeA) || !IsUsable(BridgeB))
			return false;
		if (!PieceA.bAllowReactivation)
		{
			if (ItoCoopTask::IsActive(Lever))
				ItoCoopTask::Confirm(Lever, "the lever locked the bridge");
			else if (ItoCoopTask::IsActive(BridgeA))
				ItoCoopTask::Confirm(BridgeA, "the lever locked the bridge");
			return false;
		}
		const FVector Local = Human.ActorLocation - OrganFrame;
		if (Local.X < -61000.f || Local.X > -54500.f || Local.Y < -18800.f || Local.Y > -5000.f || Local.Z < -10500.f || Local.Z > -7000.f)
			return false;
		if (Player.IsMay())
			HoldBridge(Local);
		else
			CrossBridge(Now);
		return true;
	}

	// Both halves fall back 4.65 s after their last shout, so the shouts take turns.
	void HoldBridge(FVector HumanLocal)
	{
		const bool bReady = ItoCoopTask::Post(BridgeA, "TrumpetBridge", "crosses the bridge", "keeps both halves of the bridge up", "Cody pulling the lever", Grounded(OrganFrame + BridgeNearSpot), 350.f, true, 40);
		const bool bWanted = HumanLocal.Y > BridgeEdge;
		const int Before = HeardShouts();
		if (bReady && bWanted)
			ShoutAt(bNextIsB ? BridgeB : BridgeA, BridgeA, BridgeShoutEvery);
		if (Before != ShoutsSeen)
		{
			ShoutsSeen = Before;
			bNextIsB = !bNextIsB;
		}
		ItoAttic::NoteStep(BridgeA, ItoAttic::BridgePuzzle, bWanted ? "Cody crosses" : "Cody away from the bridge", "crosses and pulls the lever", "sings to both halves of the bridge in turn");
		ItoAttic::SetWait(bWanted ? "Cody pulling the lever" : "Cody at the edge of the bridge", "the lever pulled", "");
	}

	int HeardShouts() const
	{
		UItoAtticState State = UItoAtticState::Get();
		return State != nullptr ? State.Shout.Fired : 0;
	}

	void CrossBridge(float Now)
	{
		const FVector Far = OrganFrame + BridgeFarSpot;
		if (FlatTo(Player.ActorLocation, Far) < 700.f)
		{
			PullLever(Far, Now);
			return;
		}
		if (PieceA.bPowerfulSongActive && PieceB.bPowerfulSongActive)
			bCrossing = true;
		FVector Station = Far + FVector::UpVector * CrossHeight;
		if (!bCrossing)
			Station = Grounded(OrganFrame + BridgeNearSpot);
		ItoCoopTask::Post(BridgeA, "TrumpetBridge", "keeps both halves of the bridge up", "crosses the bridge", "both halves of the bridge up", Station, 200.f, true, 40);
		ItoAttic::NoteStep(BridgeA, ItoAttic::BridgePuzzle, bCrossing ? "Cody crosses" : "Cody at the edge of the bridge", "sings to both halves of the bridge", "crosses and pulls the lever");
		ItoAttic::SetWait(bCrossing ? "Cody on the far side" : "both halves of the bridge up at the same time", "the lever pulled", "");
	}

	void PullLever(FVector Far, float Now)
	{
		HandOver(BridgeA, "Cody is across; the lever is next");
		bCrossing = false;
		const bool bThere = ItoCoopTask::Post(Lever, "TrumpetLever", "waits for the bridge", "pulls the lever that locks the bridge", "the bridge locked", Lever.InteractionComp.WorldLocation, 150.f, true, 40);
		ItoAttic::NoteStep(Lever, ItoAttic::BridgePuzzle, "Cody at the lever", "waits for the bridge", "pulls the lever");
		ItoAttic::SetWait("the lever pulled", "the lever pulled", "");
		if (!bThere || !ItoCoopTask::CanAct(Lever) || Lever.bLeverHasBeenPulled || Now - TriedAt < RetryEvery)
			return;
		TriedAt = Now;
		Lever.InteractionComp.StartActivating(Player);
	}
}
