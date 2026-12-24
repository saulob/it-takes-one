import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoMechanisms;
import ItTakesOne.ItoAttic;
import ItTakesOne.ItoAuthority;
import ItTakesOne.ItoControl;
import ItTakesOne.ItoRecall;
import Vino.Interactions.OneShotInteraction;
import Vino.Movement.Components.MovementComponent;
import Vino.PlayerHealth.PlayerHealthStatics;
import Vino.Movement.Capabilities.Strafe.CharacterSlowStrafeCapability;
import Peanuts.AutoMove.CharacterAutoMoveCapability;
import Cake.LevelSpecific.Music.LevelMechanics.Backstage.MusicTechWall.MusicTechWallLeaningTruss;
import Cake.LevelSpecific.Music.LevelMechanics.Backstage.LightRoom.LightRoomSpotlight;
import Cake.LevelSpecific.Music.LevelMechanics.Backstage.LightRoom.LightRoomSpotlightLocationActor;
import Cake.LevelSpecific.Music.LevelMechanics.Backstage.LightRoom.LightRoomRotatingPlatform;
import Cake.LevelSpecific.Music.LevelMechanics.Backstage.LightRoom.LightRoomFoldingPlatform;
import Cake.LevelSpecific.Music.LevelMechanics.Backstage.LightRoom.LightRoomSwingingTruss;

// The parts of the Attic the companion crosses on its own way. Spots are level coordinates; the frames move them into the world.
class UItoAtticPassageCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::GamePlay;

	const FString WallLevel = "/Game/Maps/Music/Backstage/Music_Backstage_MusicTechWall_BP";
	const FString LightLevel = "/Game/Maps/Music/Backstage/Music_Backstage_LightRoom_BP";
	const FString EndLevel = "/Game/Maps/Music/Ending/Music_Ending_BP";
	const FVector WallAnchor = FVector(-4530.f, -3530.f, 1446.f);
	const FVector LightAnchor = FVector(47085.f, 119725.f, -28346.f);
	const FVector EndAnchor = FVector(89826.f, 14753.f, 7208.f);

	const FVector ChimeStartSpot = FVector(-4330.f, -3540.f, 1440.f);
	const FVector ChimeExitSpot = FVector(-630.f, -3540.f, 3192.f);
	const float PipeTop = 1584.f;
	const float PipeReach = 260.f;
	const float BeamEnd = 1360.f;
	const float BeamTop = 175.f;
	const float ChimeClimb = 330.f;
	const float ChimeDrop = 700.f;
	const float ChimeLeap = 1400.f;
	const float SteadyRate = 4.f;
	const int PerchElsewhere = -2;
	const int PerchStart = -1;
	const int PerchAcross = 4;

	const float LeapEvery = 0.7f;
	const float LeapFlight = 2.5f;
	const float LegBudget = 8.f;
	const float LeapHeight = 260.f;
	const float LeapClearance = 80.f;
	const float LegReach = 110.f;
	const float LightBehind = 400.f;
	const float DarkZone = 66480.f;
	const float DarkReach = 2400.f;
	const float SwingClear = 12.f;
	const float UseEvery = 2.5f;
	const float UseFallback = 1.f;

	const FString ShowOwner = "GrandFinale";
	const FVector CodyWaitSpot = FVector(96890.f, 13758.f, 8790.f);
	const FVector MayWalkSpot = FVector(89826.f, 14753.f, 7208.f);
	const FVector MayStageSpot = FVector(98387.f, 10871.f, 7714.f);
	const float LostAfter = 1.5f;
	const float RestoreFor = 0.3f;
	const float StepOver = 1.f;
	const int TransferLimit = 2;

	const int RouteNone = 0;
	const int RouteLight = 1;
	const int RouteDressing = 2;
	const int RouteFlipSwitch = 3;
	const int RouteCurtains = 4;

	AHazePlayerCharacter Player;
	FVector WallFrame;
	FVector LightFrame;
	FVector EndFrame;
	bool bWall = false;
	bool bLight = false;
	bool bEnd = false;
	float NextScan = 0.f;

	AMusicTechWallLeaningTruss Truss;
	ALightRoomSpotlight Spotlight;
	ALightRoomRotatingPlatform FirstBridge;
	ALightRoomRotatingPlatform SecondBridge;
	ALightRoomFoldingPlatform FirstFold;
	ALightRoomFoldingPlatform SecondFold;
	TArray<ALightRoomSwingingTruss> Swings;
	TArray<float> SwingRolls;
	TArray<bool> SwingsClear;
	AOneShotInteraction LightExit;
	AOneShotInteraction DressingExit;
	AOneShotInteraction FlipExit;
	AOneShotInteraction CurtainExit;

	int LastPerch = -1;
	float BeamRoll = 0.f;
	float BeamSeen = -100.f;
	bool bBeamSteady = false;
	float LeaptAt = -100.f;
	FVector LeapGoal;

	int Route = 0;
	TArray<FVector> Legs;
	TArray<int> Gates;
	TArray<bool> Leaps;
	int Leg = 0;
	bool bGoing = false;
	float LegSince = -100.f;
	float UsedAt = -100.f;
	bool bUsed = false;
	bool bInterrupted = false;

	bool bGuarding = false;
	int ShowClaim = 0;
	int ShowWalk = 0;
	float LostSince = -1.f;
	bool bRestoring = false;
	int Restored = 0;
	float NextShowLine = 0.f;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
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
		NextScan = 0.f;
		ResetWay();
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		LeaveShow("the companion role moved to the other character");
	}

	void ResetWay()
	{
		LastPerch = PerchStart;
		LeaptAt = -100.f;
		Route = RouteNone;
		bGoing = false;
		UsedAt = -100.f;
		bUsed = false;
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		AHazePlayerCharacter Human = Player.OtherPlayer;
		const float Now = ItoAttic::Now();
		if (Now >= NextScan)
		{
			NextScan = Now + 1.f;
			ScanPlaces();
		}
		GuardShow(Human, Now);
		if (!ItoSolo::IsCompanion(Player))
			return;
		if ((!bWall && !bLight && !bEnd) || Game::IsInLoadingScreen())
			return;
		if (IsPlayerDead(Player) || IsPlayerDead(Human))
		{
			if (ItoAttic::IsBusy())
				bInterrupted = true;
			return;
		}
		if (!ItoCoopTask::Ready(Player))
			return;
		if (bInterrupted)
		{
			bInterrupted = false;
			ResetWay();
			ItoAttic::NoteRecovery("the way starts over after a respawn");
		}
		if (!StepPlaces(Human, Now))
			return;
		if (ItoAssist::HasStation() && ItoAssist::SeparatedPuzzle() == nullptr)
			ItoAssist::LeavePosition("the companion has its own way through this part of the Attic");
	}

	bool StepPlaces(AHazePlayerCharacter Human, float Now)
	{
		if (bEnd)
			return StepEnding(Human);
		if (!ItoCoopTask::Ready(Human))
			return false;
		if (bWall && StepChimes(Human, Now))
			return true;
		return bLight && StepLight(Now);
	}

	// ------------------------------------------------------------------ places

	AActor PlacedActor(FString Level, FString ActorName)
	{
		AActor Found = Cast<AActor>(FindObject(nullptr, ItoMechanisms::PlacedPath(Level, ActorName)));
		return System::IsValid(Found) ? Found : nullptr;
	}

	void ScanPlaces()
	{
		bWall = ItoMechanisms::FrameOf(WallLevel, "Checkpoint_1", WallAnchor, WallFrame);
		bLight = ItoMechanisms::FrameOf(LightLevel, "Checkpoint23", LightAnchor, LightFrame);
		bEnd = ItoMechanisms::FrameOf(EndLevel, "Checkpoint_2", EndAnchor, EndFrame);
		if (bWall)
			Truss = Cast<AMusicTechWallLeaningTruss>(PlacedActor(WallLevel, "BP_MusicTechWallLeaningTruss_2"));
		if (bLight)
			ScanLightRoom();
		if (bEnd)
		{
			DressingExit = Cast<AOneShotInteraction>(PlacedActor(EndLevel, "OneShotInteraction_2"));
			FlipExit = Cast<AOneShotInteraction>(PlacedActor(EndLevel, "OneShotInteraction_1"));
			CurtainExit = Cast<AOneShotInteraction>(PlacedActor(EndLevel, "OneShotInteraction_3"));
		}
	}

	void ScanLightRoom()
	{
		Spotlight = Cast<ALightRoomSpotlight>(PlacedActor(LightLevel, "BP_LightRoomSpotlight_2"));
		FirstBridge = Cast<ALightRoomRotatingPlatform>(PlacedActor(LightLevel, "BP_LightRoomRotatingPlatform2"));
		SecondBridge = Cast<ALightRoomRotatingPlatform>(PlacedActor(LightLevel, "BP_LightRoomRotatingPlatform_2"));
		FirstFold = Cast<ALightRoomFoldingPlatform>(PlacedActor(LightLevel, "BP_LightRoomFoldingPlatform5"));
		SecondFold = Cast<ALightRoomFoldingPlatform>(PlacedActor(LightLevel, "BP_LightRoomFoldingPlatform8"));
		LightExit = Cast<AOneShotInteraction>(PlacedActor(LightLevel, "OneShotInteraction_1"));
		if (Swings.Num() == 3)
			return;
		AddSwing("BP_LightRoomSwingingTruss_2");
		AddSwing("BP_LightRoomSwingingTruss2");
		AddSwing("BP_LightRoomSwingingTruss3");
	}

	void AddSwing(FString ActorName)
	{
		Swings.Add(Cast<ALightRoomSwingingTruss>(PlacedActor(LightLevel, ActorName)));
		SwingRolls.Add(0.f);
		SwingsClear.Add(false);
	}

	// ------------------------------------------------------------------ shared pieces

	bool IsUsable(AActor Actor) const
	{
		return System::IsValid(Actor) && !Actor.IsActorBeingDestroyed();
	}

	bool OnFeet(AHazePlayerCharacter Character) const
	{
		UHazeMovementComponent Move = UHazeMovementComponent::Get(Character);
		return Move != nullptr && Move.IsGrounded();
	}

	float FlatBetween(FVector From, FVector To) const
	{
		return FVector(To.X - From.X, To.Y - From.Y, 0.f).Size();
	}

	bool CanLeap(float Now) const
	{
		return OnFeet(Player) && Now - LeaptAt > LeapEvery;
	}

	void LeapTo(FVector Goal, float Now)
	{
		LeaptAt = Now;
		LeapGoal = Goal;
		FHazeJumpToData Data;
		Data.AdditionalHeight = LeapHeight;
		Data.Transform = FTransform(Player.ActorRotation, Goal + FVector::UpVector * LeapClearance);
		JumpTo::ActivateJumpTo(Player, Data);
	}

	// ------------------------------------------------------------------ chime bridge

	bool IsMayOnBeam() const
	{
		const FVector Local = Game::GetMay().ActorLocation - WallFrame;
		return Local.X > -4200.f && Local.X < -800.f && FMath::Abs(Local.Y + 3540.f) < 600.f && Local.Z > 3300.f && Local.Z < 5600.f;
	}

	USceneComponent PipeOf(int Index) const
	{
		if (Index == 0)
			return Truss.ChimePipeRoot01;
		if (Index == 1)
			return Truss.ChimePipeRoot02;
		if (Index == 2)
			return Truss.ChimePipeRoot03;
		return Truss.ChimePipeRoot04;
	}

	FVector PipeTopOf(int Index) const
	{
		return PipeOf(Index).WorldLocation - FVector::UpVector * PipeTop;
	}

	int PerchOf(FVector Location) const
	{
		const FVector Local = Location - WallFrame;
		if (Local.X > -760.f && Local.Z > 3000.f)
			return PerchAcross;
		if (Local.X < -4100.f && Local.Z > 1300.f && Local.Z < 1800.f)
			return PerchStart;
		for (int Index = 0; Index < PerchAcross; ++Index)
		{
			const FVector Top = PipeTopOf(Index);
			if (FlatBetween(Location, Top) < PipeReach && FMath::Abs(Location.Z - Top.Z) < 150.f)
				return Index;
		}
		return PerchElsewhere;
	}

	void WatchBeam(float Now)
	{
		const float Roll = Truss.MeshRoot.RelativeRotation.Roll;
		const float Since = Now - BeamSeen;
		if (Since > 0.f)
			bBeamSteady = Since < 0.5f && FMath::Abs(Roll - BeamRoll) / Since < SteadyRate;
		BeamRoll = Roll;
		BeamSeen = Now;
	}

	// The first and last pipes are in reach with the left end of the beam down, the others with the right end down.
	bool WantsLeftDown(int Perch) const
	{
		return Perch == PerchStart || Perch == PerchAcross - 1;
	}

	bool StepChimes(AHazePlayerCharacter Human, float Now)
	{
		if (!IsUsable(Truss))
			return false;
		if (!IsMayOnBeam())
		{
			if (ItoCoopTask::IsActive(Truss) && LastPerch == PerchAcross)
			{
				ItoCoopTask::Confirm(Truss, "both are on the far side");
				ItoAttic::NoteCompleted(ItoAttic::ChimePuzzle, "Cody crossed on the pipes and May left the beam");
			}
			return false;
		}
		WatchBeam(Now);
		AHazePlayerCharacter Cody = Game::GetCody();
		if (OnFeet(Cody))
		{
			const int Seen = PerchOf(Cody.ActorLocation);
			if (Seen != PerchElsewhere)
				LastPerch = Seen;
		}
		if (Player.IsCody())
			CrossOnPipes(Now);
		else
			TiltBeam(Now);
		return true;
	}

	void CrossOnPipes(float Now)
	{
		const bool bFeet = OnFeet(Player);
		const int Perch = bFeet ? PerchOf(Player.ActorLocation) : PerchElsewhere;
		const bool bAcross = LastPerch == PerchAcross;
		FVector Station = Player.ActorLocation;
		if (!bFeet && Now - LeaptAt < LeapFlight)
			Station = LeapGoal;
		else if (bFeet && (Perch == PerchStart || Perch == PerchElsewhere))
			Station = WallFrame + ChimeStartSpot;
		const FString MayRole = bAcross ? "leaves the beam to the right" : (WantsLeftDown(LastPerch) ? "stands on the left end of the beam" : "stands on the right end of the beam");
		ItoCoopTask::Post(Truss, "ChimeBridge", MayRole, "crosses on the hanging pipes", bAcross ? "May leaving the beam" : "the next pipe in reach", Station, 90.f,
			bFeet && Perch == PerchElsewhere, 40);
		ItoAttic::NoteStep(Truss, ItoAttic::ChimePuzzle, PerchText(LastPerch), MayRole, bAcross ? "waits on the far side" : "crosses on the hanging pipes");
		ItoAttic::SetWait(bAcross ? "May leaving the beam" : (bBeamSteady ? "the next pipe in reach" : "the beam standing still"), "Cody and May on the far side", "BP_MusicTechWallLeaningTruss_2");
		if (bAcross || Perch < PerchStart || !bBeamSteady || !CanLeap(Now) || !ItoCoopTask::CanAct(Truss))
			return;
		if (Perch == PerchStart && FlatBetween(Player.ActorLocation, WallFrame + ChimeStartSpot) > LegReach)
			return;
		const FVector Goal = Perch + 1 < PerchAcross ? PipeTopOf(Perch + 1) : WallFrame + ChimeExitSpot;
		const float Climb = Goal.Z - Player.ActorLocation.Z;
		if (Climb < ChimeClimb && Climb > -ChimeDrop && FlatBetween(Player.ActorLocation, Goal) < ChimeLeap)
			LeapTo(Goal, Now);
	}

	void TiltBeam(float Now)
	{
		const bool bAcross = LastPerch == PerchAcross;
		const bool bLeft = WantsLeftDown(LastPerch);
		const FVector End = Truss.MeshRoot.WorldTransform.TransformPosition(FVector(0.f, bLeft ? BeamEnd : -BeamEnd, BeamTop));
		const bool bLeaping = !OnFeet(Player) && Now - LeaptAt < LeapFlight;
		const bool bThere = ItoCoopTask::Post(Truss, "ChimeBridge", bAcross ? "waits on the far side" : "crosses on the hanging pipes", "tilts the beam", bAcross ? "May on the far side" : "Cody on the next pipe",
			bLeaping ? LeapGoal : End, 60.f, false, 40);
		ItoAttic::NoteStep(Truss, ItoAttic::ChimePuzzle, PerchText(LastPerch), bAcross ? "waits on the far side" : "crosses on the hanging pipes",
			bAcross ? "leaves the beam to the right" : (bLeft ? "holds the left end of the beam down" : "holds the right end of the beam down"));
		ItoAttic::SetWait(bAcross ? "May on the far side" : "Cody on the next pipe", "Cody and May on the far side", "BP_MusicTechWallLeaningTruss_2");
		if (bAcross && bThere && CanLeap(Now) && ItoCoopTask::CanAct(Truss))
			LeapTo(WallFrame + ChimeExitSpot, Now);
	}

	FString PerchText(int Perch) const
	{
		if (Perch == PerchStart)
			return "Cody at the start";
		return Perch == PerchAcross ? "Cody on the far side" : "Cody on pipe " + (Perch + 1) + " of 4";
	}

	// ------------------------------------------------------------------ routes

	void AddLeg(float X, float Y, float Z, int Gate, bool bLeap)
	{
		Legs.Add(FVector(X, Y, Z));
		Gates.Add(Gate);
		Leaps.Add(bLeap);
	}

	// Continues from the spot the companion is at, so a respawn or a switch never starts the way over.
	void TakeRoute(int Wanted, FVector Frame)
	{
		if (Route == Wanted)
			return;
		Route = Wanted;
		bGoing = false;
		LegSince = ItoAttic::Now();
		bUsed = false;
		UsedAt = -100.f;
		Legs.Empty();
		Gates.Empty();
		Leaps.Empty();
		AddLightLegs();
		const FVector Local = Player.ActorLocation - Frame;
		float Best = -1.f;
		for (int Index = 0; Index < Legs.Num(); ++Index)
		{
			const float Distance = FlatBetween(Local, Legs[Index]);
			if (Best >= 0.f && Distance >= Best)
				continue;
			Best = Distance;
			Leg = Index + 1;
		}
	}

	bool IsAtLeg(int Index, FVector Frame) const
	{
		return OnFeet(Player) && FlatBetween(Player.ActorLocation - Frame, Legs[Index]) < LegReach;
	}

	bool GateIsOpen(int Gate) const
	{
		if (Gate == 1)
			return IsUsable(FirstBridge) && FirstBridge.bTrussIsUp;
		if (Gate == 2)
			return IsUsable(SecondBridge) && SecondBridge.bTrussIsUp;
		if (Gate == 3)
			return IsUsable(FirstFold) && IsUsable(SecondFold) && FirstFold.bPlatformIsUp && SecondFold.bPlatformIsUp;
		if (Gate >= 4)
			return SwingsClear[Gate - 4];
		return true;
	}

	// ------------------------------------------------------------------ light room

	void AddLightLegs()
	{
		const float Z = -28345.f;
		AddLeg(47600.f, 119725.f, Z, 0, false);
		AddLeg(51050.f, 119725.f, Z, 0, false);
		AddLeg(52106.f, 119716.f, Z, 0, true);
		AddLeg(53084.f, 119724.f, Z, 0, true);
		AddLeg(54020.f, 119386.f, Z, 0, true);
		AddLeg(54825.f, 120144.f, Z, 0, true);
		AddLeg(55765.f, 119379.f, Z, 0, true);
		AddLeg(56725.f, 120144.f, Z, 0, true);
		AddLeg(57600.f, 119731.f, Z, 0, true);
		AddLeg(59100.f, 119731.f, Z, 0, false);
		AddLeg(61400.f, 119725.f, Z, 1, false);
		AddLeg(64150.f, 119725.f, Z, 0, false);
		AddLeg(64560.f, 119725.f, Z, 2, false);
		AddLeg(64560.f, 118530.f, Z, 0, false);
		AddLeg(66800.f, 118525.f, Z, 0, false);
		AddLeg(68200.f, 118525.f, Z, 0, false);
		AddLeg(69400.f, 118525.f, Z, 4, false);
		AddLeg(71750.f, 118525.f, Z, 0, false);
		AddLeg(72267.f, 118528.f, Z, 3, false);
		AddLeg(73357.f, 118552.f, Z, 0, true);
		AddLeg(74400.f, 118525.f, Z, 0, true);
		AddLeg(77680.f, 118525.f, Z, 0, false);
		AddLeg(78850.f, 118525.f, Z, 5, false);
		AddLeg(79300.f, 118525.f, Z, 0, false);
		AddLeg(80450.f, 118525.f, Z, 0, true);
		AddLeg(80900.f, 118525.f, Z, 0, false);
		AddLeg(82050.f, 118525.f, Z, 6, false);
		AddLeg(84420.f, 118530.f, Z, 0, false);
	}

	// A truss swings across the way; it is clear while it has passed the middle and still swings outward.
	void WatchSwings()
	{
		for (int Index = 0; Index < Swings.Num(); ++Index)
		{
			if (!IsUsable(Swings[Index]))
				continue;
			const float Roll = Swings[Index].MeshRoot.RelativeRotation.Roll;
			SwingsClear[Index] = FMath::Abs(Roll) > SwingClear && FMath::Abs(Roll) > FMath::Abs(SwingRolls[Index]);
			SwingRolls[Index] = Roll;
		}
	}

	bool LeadsBy(ALightRoomSpotlightLocationActor Light, FVector Here, bool bDark) const
	{
		if (!IsUsable(Light) || !Light.bIsProvidingLight)
			return false;
		if (Light.IsProvidingLightToPlayer(Player))
			return true;
		return Light.ActorLocation.X > Here.X - LightBehind && (!bDark || FlatBetween(Here, Light.ActorLocation) < DarkReach);
	}

	bool StepLight(float Now)
	{
		if (!IsUsable(Spotlight) || !Spotlight.bHasActivated || Spotlight.PlayerToFollow != Player)
			return false;
		const FVector Local = Player.ActorLocation - LightFrame;
		if (Local.X < 45500.f || Local.X > 85000.f || Local.Y < 117500.f || Local.Y > 121500.f || Local.Z < -29700.f)
			return false;
		WatchSwings();
		TakeRoute(RouteLight, LightFrame);
		ItoAttic::FrameCompanion();
		const bool bDark = Local.X > DarkZone;
		const bool bLed = LeadsBy(Spotlight.LeftSpotlightLocationActor, Player.ActorLocation, bDark) || LeadsBy(Spotlight.RightSpotlightLocationActor, Player.ActorLocation, bDark);
		if (Leg >= Legs.Num() && IsAtLeg(Legs.Num() - 1, LightFrame))
		{
			if (IsUsable(LightExit) && LightExit.ActivePlayer == Player)
			{
				ItoCoopTask::Confirm(Spotlight, "the companion reached the end of the light room");
				ItoAttic::NoteCompleted(ItoAttic::LightPuzzle, "the companion used " + LightExit.Name);
				return true;
			}
			ItoCoopTask::Post(Spotlight, "LightRoomWalk", "lights the way", "leaves the room", "the end of the room", Player.ActorLocation, 150.f, false, 40);
			if (ItoCoopTask::CanAct(Spotlight))
				UseOneShot(LightExit, Now);
			ItoAttic::NoteStep(Spotlight, ItoAttic::LightPuzzle, "the companion at the end", "lights the way", "leaves the room");
			ItoAttic::SetWait("the end of the room", "the companion leaving through OneShotInteraction_1", "");
			return true;
		}
		const FString Waiting = AdvanceInLight(bLed, Now);
		ItoAttic::NoteStep(Spotlight, ItoAttic::LightPuzzle, "leg " + Leg + " of " + Legs.Num(), "moves both lights: the way ahead and the panels", "walks where the light leads");
		ItoAttic::SetWait(Waiting, "the companion leaving through OneShotInteraction_1", "");
		return true;
	}

	FString AdvanceInLight(bool bLed, float Now)
	{
		if (Leg < Legs.Num() && IsAtLeg(Leg, LightFrame))
		{
			Leg += 1;
			bGoing = false;
			LegSince = Now;
		}
		const int From = FMath::Max(Leg - 1, 0);
		const bool bLeap = Leg < Legs.Num() && Leaps[Leg];
		const int Gate = Leg < Legs.Num() ? Gates[Leg] : 0;
		if (!bGoing && Leg < Legs.Num() && IsAtLeg(From, LightFrame) && bLed && GateIsOpen(Gate) && ItoCoopTask::CanAct(Spotlight) && (!bLeap || CanLeap(Now)))
		{
			bGoing = true;
			LegSince = Now;
			if (bLeap)
				LeapTo(LightFrame + Legs[Leg], Now);
		}
		if (bGoing && bLeap && CanLeap(Now))
			bGoing = false;
		const bool bCommitted = bLeap || Gate != 0;
		FVector Station = LightFrame + Legs[bGoing ? Leg : From];
		if (bGoing && !bCommitted && !bLed)
		{
			Station = Player.ActorLocation;
			LegSince = Now;
		}
		const bool bPlace = OnFeet(Player) && Now - LegSince > LegBudget && !IsAtLeg(From, LightFrame);
		ItoCoopTask::Post(Spotlight, "LightRoomWalk", "lights the way and the panels", "walks where the light leads", "a light ahead", Station, 90.f, bPlace, 40);
		if (!bLed)
			return "a light on the companion or ahead of it";
		return bGoing || GateIsOpen(Gate) ? "the next platform" : GateText(Gate);
	}

	FString GateText(int Gate) const
	{
		if (Gate == 3)
			return "both folding platforms up: a light on each of their panels, then one back on the companion";
		return Gate >= 4 ? "the swinging truss moving away" : "the rotating platform up: a light on its panel";
	}

	// The original interaction, started by the companion; its own handler runs when the trigger does not answer.
	bool UseOneShot(AOneShotInteraction Exit, float Now)
	{
		if (!IsUsable(Exit))
			return false;
		if (Exit.ActivePlayer != nullptr)
			return true;
		if (Now - UsedAt > UseEvery)
		{
			UsedAt = Now;
			bUsed = true;
			ItoLog::Info("Attic", "companion " + ItoLog::PlayerName(Player) + " uses " + ItoLog::Describe(Exit));
			Exit.TriggerComponent.StartActivating(Player);
		}
		else if (bUsed && Now - UsedAt > UseFallback)
		{
			bUsed = false;
			Exit.OnTriggerComponentActivated(Exit.TriggerComponent, Player);
			return true;
		}
		return false;
	}

	// ------------------------------------------------------------------ before the show

	// Which of the three walks a character is on; each belongs to one of them only.
	int EndingWalk(AHazePlayerCharacter Walker) const
	{
		const int Walk = WalkAt(Walker.ActorLocation);
		return Walk != RouteNone && Walker.IsCody() == (Walk == RouteFlipSwitch) ? Walk : RouteNone;
	}

	int WalkAt(FVector Location) const
	{
		const FVector Local = Location - EndFrame;
		if (Local.X > 94300.f && Local.X < 98800.f && Local.Y > 11800.f && Local.Y < 16200.f && Local.Z > 8500.f && Local.Z < 9200.f)
			return RouteFlipSwitch;
		if (Local.X > 89400.f && Local.X < 93900.f && Local.Y > 13900.f && Local.Y < 15300.f && Local.Z > 7000.f && Local.Z < 7600.f)
			return RouteDressing;
		return Local.X > 97500.f && Local.X < 101600.f && Local.Y > 9400.f && Local.Y < 14200.f && Local.Z > 7400.f && Local.Z < 8100.f ? RouteCurtains : RouteNone;
	}

	AOneShotInteraction EndingExit(int Walk) const
	{
		if (Walk == RouteDressing)
			return DressingExit;
		return Walk == RouteFlipSwitch ? FlipExit : CurtainExit;
	}

	// The level blocks the movement of the one who waits, so the original slow walk runs for the walker only.
	bool IsOnFoot(AHazePlayerCharacter Character) const
	{
		return Character.IsAnyCapabilityActive(UCharacterSlowStrafeCapability::StaticClass()) || Character.IsAnyCapabilityActive(UCharacterAutoMoveCapability::StaticClass());
	}

	bool StepEnding(AHazePlayerCharacter Human)
	{
		AHazePlayerCharacter Walker = ShowWalker(Human);
		if (Walker == nullptr)
			return false;
		AOneShotInteraction Exit = EndingExit(WalkOf(Walker));
		if (!IsUsable(Exit))
			return false;
		if (Exit.ActivePlayer == Walker)
			ItoAttic::NoteCompleted(ItoAttic::ShowPuzzle, ItoLog::PlayerName(Walker) + " used " + Exit.Name);
		if (Walker == Human)
		{
			ItoAssist::NoteActivity("Your part: walk to the stage");
			ItoAttic::NoteStep(Exit, ItoAttic::ShowPuzzle, "the human walks", "walks to the end and interacts", "waits for its own part");
		}
		else
		{
			ItoAttic::FrameCompanion();
			ItoAssist::NoteActivity("Control goes to " + ItoLog::PlayerName(Walker));
			ItoAttic::NoteStep(Exit, ItoAttic::ShowPuzzle, "control changes", "takes over " + ItoLog::PlayerName(Walker), "is held by the level until the human takes over");
		}
		ItoAttic::SetWait("the human at " + Exit.Name, "the interaction at the end of the walk", "");
		return true;
	}

	bool InShow(AHazePlayerCharacter Character) const
	{
		const FVector Local = Character.ActorLocation - EndFrame;
		return Local.X > 85000.f && Local.X < 110000.f && Local.Y > 5000.f && Local.Y < 30000.f && Local.Z > 5000.f && Local.Z < 13000.f;
	}

	// The level frees the movement of the one who walks and holds the other.
	AHazePlayerCharacter ShowWalker(AHazePlayerCharacter Human) const
	{
		const bool bMine = InShow(Player) && IsOnFoot(Player);
		const bool bTheirs = InShow(Human) && IsOnFoot(Human);
		if (bMine != bTheirs)
			return bMine ? Player : Human;
		if (!bMine)
			return nullptr;
		if (EndingWalk(Human) != RouteNone)
			return Human;
		return EndingWalk(Player) != RouteNone ? Player : nullptr;
	}

	int WalkOf(AHazePlayerCharacter Walker) const
	{
		if (Walker == nullptr)
			return RouteNone;
		if (Walker.IsCody())
			return RouteFlipSwitch;
		return Walker.ActorLocation.X - EndFrame.X < 95000.f ? RouteDressing : RouteCurtains;
	}

	// Each walk belongs to the human: control moves once, after the level's sequence, to the character it freed.
	bool HandWalkOver(AHazePlayerCharacter Human, AHazePlayerCharacter Walker, float Now)
	{
		UItoAtticState State = UItoAtticState::Get();
		if (State == nullptr || Walker == nullptr)
			return false;
		const int Walk = WalkOf(Walker);
		if (State.TransferWalk != Walk || Now - State.WalkSeenAt > StepOver)
		{
			State.TransferWalk = Walk;
			State.TransferTries = 0;
		}
		State.WalkSeenAt = Now;
		State.Walker = Walker;
		if (Walker == Human)
		{
			State.Transfer = (State.TransferTries == 0 ? "not needed, the human already has " : "done, the human has ") + ItoLog::PlayerName(Walker);
			return false;
		}
		if (IsMisplaced(Human))
		{
			State.Transfer = "waiting: " + ItoLog::PlayerName(Walker) + " goes back to its place first";
			return false;
		}
		const FString Refusal = ItoControl::SwitchRefusal(Human);
		if (!Refusal.IsEmpty())
		{
			State.Transfer = "waiting: " + Refusal;
			return false;
		}
		if (State.TransferTries >= TransferLimit)
		{
			State.Transfer = "failed, the controller stayed on " + ItoLog::PlayerName(Human);
			return false;
		}
		State.TransferTries += 1;
		State.Transfer = "asked for " + ItoLog::PlayerName(Walker);
		ItoLog::Info("Attic", ShowPhase(Walk) + ": control goes from " + ItoLog::PlayerName(Human) + " to " + ItoLog::PlayerName(Walker));
		ItoControl::RequestSwitch(Human);
		return true;
	}

	// Moved out of the place the level gave it: beside the walker it waits for, or off its own walk.
	bool IsMisplaced(AHazePlayerCharacter Human) const
	{
		const int Here = WalkAt(Player.ActorLocation);
		if (EndingWalk(Human) != RouteNone && IsOnFoot(Human))
			return Here == EndingWalk(Human);
		return IsOnFoot(Player) && !IsOnFoot(Human) && EndingWalk(Player) == RouteNone && Here != RouteNone;
	}

	FVector ShowSpot() const
	{
		if (Player.IsCody())
			return EndFrame + CodyWaitSpot;
		return EndFrame + (ShowWalk == RouteDressing ? MayWalkSpot : MayStageSpot);
	}

	// In every step the level puts both characters where it needs them, so nothing else may move the companion until the show is over.
	void GuardShow(AHazePlayerCharacter Human, float Now)
	{
		if (!bEnd || (!InShow(Player) && !InShow(Human)))
		{
			LeaveShow("neither character is in the show");
			return;
		}
		bGuarding = true;
		ItoRecall::Dismiss("each character has its own part in this show");
		AHazePlayerCharacter Walker = ShowWalker(Human);
		const int Walk = WalkOf(Walker);
		if (Walk != RouteNone)
			ShowWalk = Walk;
		if (HandWalkOver(Human, Walker, Now))
			return;
		if (ItoAttic::IsDuet())
			ItoAssist::NoteActivity(ItoAttic::DuetHolds(Player) ? "Holding with you" : "Hold the interaction button together");
		const bool bPlaying = ItoCoopTask::Ready(Player) && ItoCoopTask::Ready(Human) && !Game::IsInLoadingScreen();
		if (!bPlaying || !IsMisplaced(Human))
			LostSince = -1.f;
		else if (LostSince < 0.f)
			LostSince = Now;
		const bool bRestore = LostSince >= 0.f && Now - LostSince > LostAfter;
		if (bRestore && Now - LostSince > LostAfter + RestoreFor)
			LostSince = -1.f;
		PostShowClaim(Walker, Walk, bRestore);
		if (Now < NextShowLine)
			return;
		NextShowLine = Now + 0.5f;
		ItoAttic::ReportShow(ShowLine(Human, Walker));
	}

	void PostShowClaim(AHazePlayerCharacter Walker, int Walk, bool bRestore)
	{
		const bool bMine = Walker == Player;
		FItoClaim Claim;
		Claim.Owner = ShowOwner;
		Claim.Sequence = "A Grand Finale";
		Claim.Mode = EItoCompanionMode::IndependentRoute;
		Claim.Phase = ShowPhase(Walk);
		Claim.Step = Walk == RouteNone ? "the level's own sequence" : (bMine ? "control goes to the companion's character" : "the human's part");
		Claim.HumanRole = Walk != RouteNone && !bMine ? "walks to the end and interacts" : "held in place by the level";
		Claim.CompanionRole = bMine ? "waits for the human to take over" : "held in place by the level";
		Claim.Objective = "the show";
		Claim.Expected = Walk == RouteNone ? "the level's next step" : "the interaction at the end of the walk";
		Claim.Completion = "the final duet and the ending cutscene";
		Claim.RecoveryContext = "the companion was moved out of the place the level gave it";
		Claim.bHasSafeSpot = Walk != RouteNone || IsOnFoot(Player);
		Claim.SafeSpot = ShowSpot();
		Claim.SafeRotation = Player.ActorRotation;
		Claim.bRecoverNow = bRestore;
		if (bRestore && !bRestoring)
		{
			Restored += 1;
			ItoAttic::NoteRecovery(ItoLog::PlayerName(Player) + " goes back to its own place in the show");
		}
		bRestoring = bRestore;
		ShowClaim = ItoAuthority::PostAs(Claim, ItoLog::PlayerName(Player));
	}

	void LeaveShow(FString Why)
	{
		if (!bGuarding)
			return;
		bGuarding = false;
		LostSince = -1.f;
		ItoAuthority::ReleaseGeneration(ShowOwner, ShowClaim, Why);
		ItoAttic::ReportShow("");
	}

	FString ShowPhase(int Walk) const
	{
		if (Walk == RouteDressing)
			return "May's walk from the dressing room";
		if (Walk == RouteFlipSwitch)
			return "Cody's walk to the power switch";
		if (Walk == RouteCurtains)
			return "May's walk to the curtain";
		return ItoAttic::IsDuet() ? "final duet" : "sequence";
	}

	FString PlaceText(AHazePlayerCharacter Character) const
	{
		return ItoLog::PlayerName(Character) + (ItoSolo::IsCompanion(Character) ? " (companion) at " : " (human) at ") + ItoLog::Location(Character.ActorLocation - EndFrame)
			+ (IsOnFoot(Character) ? ", free to walk" : ", held by the level");
	}

	FString ScreenText() const
	{
		return SceneView::IsFullScreen() ? ItoLog::PlayerName(SceneView::GetFullScreenPlayer()) : "both characters";
	}

	FString ShowLine(AHazePlayerCharacter Human, AHazePlayerCharacter Walker) const
	{
		const int Walk = WalkOf(Walker);
		FString Active = "none, the level plays";
		FString Awaited = "the level's next step";
		if (Walker != nullptr)
		{
			Active = ItoLog::PlayerName(Walker);
			Awaited = Active + " at the end of the walk";
			if (IsUsable(EndingExit(Walk)))
				Awaited = Active + " at " + EndingExit(Walk).Name;
		}
		else if (ItoAttic::IsDuet())
		{
			Active = "both";
			Awaited = "both holding until the end";
		}
		return ShowPhase(Walk) + "; active character " + Active + "; human controls " + ItoLog::PlayerName(Human) + "; screen shows " + ScreenText()
			+ "; control transfer " + ItoAttic::TransferText() + "; " + PlaceText(Human) + "; " + PlaceText(Player)
			+ "; companion's own place " + ItoLog::Location(ShowSpot() - EndFrame) + (LostSince >= 0.f ? " (moved out of it)" : "")
			+ "; waits for " + Awaited + "; " + ItoAttic::DuetText()
			+ "; completes with the final duet and the ending cutscene; recall blocked; restored " + Restored + " time(s)";
	}
}
