import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoSkate;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoRecall;
import ItTakesOne.ItoAuthority;
import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoIceRun;
import ItTakesOne.ItoStageCapability;
import Vino.PlayerHealth.PlayerHealthStatics;
import Cake.LevelSpecific.SnowGlobe.IceSkating.IceSkatingComponent;

// Runs on the human: the companion skates the human's line down the mountain and jumps into the hole at its end by itself.
class UItoIceRunCapability : UItoStageCapability
{
	const float StartSpeed = 1500.f;
	const float StartDwell = 0.4f;
	const float RestSpeed = 400.f;
	const float RestFor = 2.f;
	const float RestMost = 12.f;
	const float LeadGround = 450.f;
	const float LeadFlight = 220.f;
	const float StuckAfter = 2.5f;
	const float Progressed = 60.f;
	const float LostBehind = 25000.f;
	const float LostAway = 3000.f;
	const float PlaceBehind = 3500.f;
	const float PlaceLeast = 800.f;
	const float PlaceEvery = 3.f;
	const float TakeOff = 700.f;
	const float Brake = 3.f;

	const float CallFrom = 6000.f;
	const float BeforeVolume = 1500.f;
	const float LastMost = 8000.f;
	const float ApproachFor = 10.f;
	const float OffPatience = 4.f;
	const int EntriesMost = 6;

	float SkatesFor = 0.f;
	float RestsFor = 0.f;
	float ArrivedFor = 0.f;
	float BestAlong = 0.f;
	float StuckFor = 0.f;
	float ResetAt = -100.f;
	bool bBrought = false;
	int Generation = 0;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
		MoveOwner = "IceRun";
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		Forget();
	}

	void Forget()
	{
		SkatesFor = 0.f;
		RestsFor = 0.f;
		ArrivedFor = 0.f;
		bBrought = false;
		BestAlong = 0.f;
		StuckFor = 0.f;
		ResetAt = -100.f;
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		UItoIceRunState State = UItoIceRunState::Get();
		if (State != nullptr)
			End(State, "the human switched characters");
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UItoIceRunState State = UItoIceRunState::Get();
		AHazePlayerCharacter Companion = Player.OtherPlayer;
		if (State == nullptr || Companion == nullptr)
			return;
		if (Game::IsInLoadingScreen() || Player.bIsControlledByCutscene || Companion.bIsControlledByCutscene || !ItoIceRun::Resolve(State))
		{
			End(State, State.bFinishing ? "both came through the hole and the original sequence goes on" : "a cutscene, a level load or the slope was unloaded");
			State.MayTrail.Empty();
			State.CodyTrail.Empty();
			State.bMayIn = false;
			State.bCodyIn = false;
			return;
		}
		ItoIceRun::WatchEntry(State, Player);
		ItoIceRun::WatchEntry(State, Companion);
		RecordLine(State, Player);
		RecordLine(State, Companion);
		if (IsPlayerDead(Player) || IsPlayerDead(Companion))
		{
			ItoCompanionMove::Release(MoveOwner, "a character died");
			StuckFor = 0.f;
			return;
		}
		if (ItoIceRun::HasArrived(State, Player) || ItoIceRun::HasArrived(State, Companion) || ItoIceRun::IsJumpingIn(State, Player) || ItoIceRun::IsJumpingIn(State, Companion))
		{
			Finish(State, Companion, DeltaTime);
			return;
		}
		State.bFinishing = false;
		ArrivedFor = 0.f;
		Follow(State, Companion, DeltaTime);
	}

	void RecordLine(UItoIceRunState State, AHazePlayerCharacter Character)
	{
		if (ItoIceRun::IsJumpingIn(State, Character) || ItoIceRun::AtLanding(State, Character) || !ItoSkate::IsSkating(Character) || IsPlayerDead(Character))
			return;
		const FVector Velocity = UHazeMovementComponent::Get(Character).Velocity;
		const bool bTrimmed = Character.IsMay() ? Extend(State.MayTrail, Character, Velocity) : Extend(State.CodyTrail, Character, Velocity);
		if (bTrimmed && Character == Player)
			State.Cursor = FMath::Max(0, State.Cursor - 1);
	}

	// True when the oldest point made room for the new one.
	bool Extend(TArray<FItoRunPoint>& Trail, AHazePlayerCharacter Character, FVector Velocity)
	{
		const int Before = Trail.Num();
		return ItoIceRun::Record(Trail, Character.ActorLocation, Velocity, IsStanding(Character)) && Before > 1 && Trail.Num() == Before;
	}

	// ------------------------------------------------------------------ the way down

	void Follow(UItoIceRunState State, AHazePlayerCharacter Companion, float DeltaTime)
	{
		if (!ItoConfig::IsOn(ItoConfig::AutoCompanion) || ItoRecall::IsPending() || ItoAssist::IsBusy() || ItoAssist::SeparatedPuzzle() != nullptr || !ItoCoopTask::Ready(Player))
		{
			End(State, "the companion is not free for it");
			return;
		}
		if (!State.bEngaged && !Starts(State, Companion, DeltaTime))
			return;
		if (Rests(State, Companion, DeltaTime))
		{
			End(State, "the human is off the slope");
			return;
		}
		if (!Claims(State, "skates down after the human", true))
			return;
		if (Player.IsMay())
			Chase(State, State.MayTrail, Companion, DeltaTime);
		else
			Chase(State, State.CodyTrail, Companion, DeltaTime);
	}

	bool Starts(UItoIceRunState State, AHazePlayerCharacter Companion, float DeltaTime)
	{
		const bool bSkates = ItoSkate::IsSkating(Player) && UHazeMovementComponent::Get(Player).Velocity.Size() > StartSpeed;
		SkatesFor = bSkates ? SkatesFor + DeltaTime : 0.f;
		if (SkatesFor < StartDwell || (ItoAuthority::HasClaim() && ItoAuthority::ClaimOwner() != MoveOwner) || !ItoSolo::ShouldAdapt(ItoIceRun::Anchor(State), "IceRun"))
			return false;
		Engage(State, Companion);
		return true;
	}

	void Engage(UItoIceRunState State, AHazePlayerCharacter Companion)
	{
		if (State.bEngaged)
			return;
		State.bEngaged = true;
		RestsFor = 0.f;
		StuckFor = 0.f;
		BestAlong = 0.f;
		State.Cursor = Player.IsMay() ? ItoIceRun::Nearest(State.MayTrail, Companion.ActorLocation) : ItoIceRun::Nearest(State.CodyTrail, Companion.ActorLocation);
		ItoLog::Info("IceRun", ItoLog::PlayerName(Companion) + " skates the line of " + ItoLog::PlayerName(Player));
	}

	// Ends next to a human who stopped or left the ice; a companion still on its way gets a while to arrive.
	bool Rests(UItoIceRunState State, AHazePlayerCharacter Companion, float DeltaTime)
	{
		const bool bSlow = !ItoSkate::IsSkating(Player) || UHazeMovementComponent::Get(Player).Velocity.Size() < RestSpeed;
		RestsFor = IsStanding(Player) && bSlow ? RestsFor + DeltaTime : 0.f;
		return RestsFor > RestFor && (RestsFor > RestMost || Companion.ActorLocation.Distance(Player.ActorLocation) < ItoIceRun::AheadBy);
	}

	bool Claims(UItoIceRunState State, FString Role, bool bRegroup)
	{
		FItoClaim Claim;
		Claim.Owner = MoveOwner;
		Claim.Sequence = "mountain ice slope";
		Claim.Mode = EItoCompanionMode::IndependentRoute;
		Claim.Phase = bRegroup ? "slope" : "arrival";
		Claim.Step = State.Step;
		Claim.HumanRole = ItoLog::PlayerName(Player);
		Claim.CompanionRole = Role;
		Claim.Objective = "both characters go through " + ItoIceRun::VolumeName;
		Claim.Completion = "the original sequence after both entered";
		Claim.bFollowAllowed = false;
		Claim.bRegroupAllowed = bRegroup;
		Generation = ItoAuthority::PostAs(Claim, MoveOwner + " on " + ItoLog::PlayerName(Player));
		return Generation > 0;
	}

	void Chase(UItoIceRunState State, TArray<FItoRunPoint>& Trail, AHazePlayerCharacter Companion, float DeltaTime)
	{
		if (Trail.Num() < 2)
			return;
		const FVector Here = Companion.ActorLocation;
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Companion);
		if (ItoIceRun::IsAhead(Trail, Here, Player.ActorLocation, UHazeMovementComponent::Get(Player).Velocity))
		{
			State.Cursor = 0;
			State.Behind = 0.f;
			StuckFor = 0.f;
			SetStep(State, Companion, "Waiting for Partner", "ahead of the human on the slope");
			if (IsStanding(Companion))
				Movement.Velocity = Movement.Velocity * FMath::Max(0.f, 1.f - Brake * DeltaTime);
			return;
		}
		if (State.Cursor >= Trail.Num() || State.Cursor == 0)
		{
			State.Cursor = ItoIceRun::Nearest(Trail, Here);
			BestAlong = 0.f;
		}
		State.Cursor = ItoIceRun::Advance(Trail, State.Cursor, Here);
		const FItoRunPoint Reached = Trail[State.Cursor];
		const float Away = Here.Distance(Reached.Location);
		State.Behind = ItoIceRun::LeftFrom(Trail, State.Cursor) + Away;
		if (!State.bFinishing)
			SetStep(State, Companion, "Skiing", "down the human's line");
		if (NeedsPlace(State, Reached, Away, DeltaTime) && PutOnLine(State, Trail, Companion, ItoIceRun::FloorBefore(Trail, State.Cursor, PlaceBehind), "it lost the human on the slope"))
			return;
		const int Ahead = ItoIceRun::PointAhead(Trail, State.Cursor, Reached.bGround ? LeadGround : LeadFlight);
		const FItoRunPoint Next = Trail[Ahead];
		ItoCompanionMove::MoveToward(MoveOwner, "down the slope", Next.Location, true, 60.f, 1.f, State.Behind);
		if (Reached.bGround && !Next.bGround && Next.Velocity.Z > Reached.Velocity.Z + TakeOff && IsStanding(Companion) && Time::GetGameTimeSeconds() - JumpedAt > JumpEvery)
		{
			JumpedAt = Time::GetGameTimeSeconds();
			ItoCompanionMove::Jump(MoveOwner, false, "where the human jumped");
		}
		if (!ItoSkate::IsSkating(Companion))
			return;
		const float Speed = ItoIceRun::SpeedFor(Reached.Velocity.Size(), State.Behind);
		Movement.Velocity = ItoIceRun::SteerToLine(Movement.Velocity, Here, Next.Location, Speed, Reached.bGround && Next.bGround, DeltaTime);
	}

	bool NeedsPlace(UItoIceRunState State, FItoRunPoint Reached, float Away, float DeltaTime)
	{
		const bool bMoves = Reached.Along > BestAlong + Progressed && Away < ItoIceRun::PassBeside;
		if (bMoves || State.Behind < ItoIceRun::AheadBy)
		{
			BestAlong = Reached.Along;
			StuckFor = 0.f;
		}
		else
			StuckFor += DeltaTime;
		return StuckFor > StuckAfter || State.Behind > LostBehind || Away > LostAway;
	}

	// The last resort on the way: a floor of the same line, out of the human's sight, with the speed the human had there.
	bool PutOnLine(UItoIceRunState State, TArray<FItoRunPoint>& Trail, AHazePlayerCharacter Companion, int Wanted, FString Why)
	{
		const float Now = Time::GetGameTimeSeconds();
		const int Index = Wanted >= 0 ? Wanted : ItoIceRun::PointBefore(Trail, State.Cursor, PlaceLeast);
		if (Index < 0 || Now - ResetAt < PlaceEvery)
			return false;
		ResetAt = Now;
		const FItoRunPoint Point = Trail[Index];
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Companion);
		FHitResult Floor;
		if (Point.bGround && !System::LineTraceSingle(Point.Location + FVector::UpVector * 150.f, Point.Location - FVector::UpVector * 350.f, ETraceTypeQuery::Visibility, false, Ignore,
			EDrawDebugTrace::None, Floor, true))
		{
			ItoLog::Limited("IceRun:floor", 5.f, "IceRun", "the ice at " + ItoLog::Location(Point.Location) + " is gone (" + Why + ")");
			return false;
		}
		if (!Send(Companion, Point.Location, Point.Velocity, Why))
			return false;
		State.Recoveries += 1;
		State.Cursor = Index;
		BestAlong = Point.Along;
		StuckFor = 0.f;
		return true;
	}

	bool Send(AHazePlayerCharacter Companion, FVector Spot, FVector Velocity, FString Why)
	{
		FString Refusal;
		if (!ItoAuthority::AllowsCompanionAt(MoveOwner, Spot, Refusal))
			return false;
		ItoCompanionMove::Release(MoveOwner, Why);
		const FVector Facing = Math::ConstrainVectorToPlane(Velocity, FVector::UpVector).GetSafeNormal();
		Companion.TeleportActor(Spot, Facing.Rotation());
		Companion.CleanupCurrentMovementTrail();
		Companion.MeshOffsetComponent.ResetRotationWithTime(0.f);
		ForceEnterIceSkating(Companion);
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Companion);
		Movement.Velocity = Velocity;
		ItoLog::MarkTeleport(Companion);
		const FString Recovery = ItoLog::PlayerName(Companion) + " placed at " + ItoLog::Location(Spot) + ": " + Why;
		ItoAuthority::NoteRecovery(Recovery);
		ItoLog::Info("IceRun", Recovery);
		return true;
	}

	// ------------------------------------------------------------------ the hole

	// The original needs each character through the volume once, in either order. Whoever is down stays down.
	void Finish(UItoIceRunState State, AHazePlayerCharacter Companion, float DeltaTime)
	{
		State.bFinishing = true;
		Engage(State, Companion);
		if (!Claims(State, "goes through the hole after the human", false))
			return;
		const bool bDown = ItoIceRun::HasArrived(State, Companion);
		if (bDown || ItoIceRun::IsJumpingIn(State, Companion))
		{
			ItoCompanionMove::Release(MoveOwner, "through the hole");
			const bool bBoth = ItoIceRun::HasArrived(State, Player) || ItoIceRun::IsJumpingIn(State, Player);
			SetStep(State, Companion, bDown && !bBoth ? "Waiting for Partner" : "Entering Ice Cave", bDown ? "down the hole" : "jumping in");
			return;
		}
		ArrivedFor += DeltaTime;
		if (ItoConfig::IsOn(ItoConfig::AutoCompanion))
			SetStep(State, Companion, "Entering Ice Cave", "the human waits in black for it");
		else if (ArrivedFor < OffPatience)
		{
			SetStep(State, Companion, "Waiting for Partner", "Automatic Companion is off");
			return;
		}
		if (Player.IsMay())
			Bring(State, State.MayTrail, Companion, DeltaTime);
		else
			Bring(State, State.CodyTrail, Companion, DeltaTime);
	}

	void Bring(UItoIceRunState State, TArray<FItoRunPoint>& Trail, AHazePlayerCharacter Companion, float DeltaTime)
	{
		const int Approach = Trail.Num() > 1 ? ItoIceRun::LastStretch(Trail, BeforeVolume, LastMost) : -1;
		const bool bFar = State.Behind > CallFrom || Companion.ActorLocation.Distance(State.Volume.ActorLocation) > CallFrom + State.Behind;
		if (Approach < 0 || ArrivedFor > ApproachFor)
		{
			Enter(State, Companion);
			return;
		}
		if (!bBrought && bFar)
		{
			bBrought = PutOnLine(State, Trail, Companion, Approach, "the human is already down the hole");
			return;
		}
		if (State.Cursor < Trail.Num() - 2)
		{
			Chase(State, Trail, Companion, DeltaTime);
			return;
		}
		const FVector Here = Companion.ActorLocation;
		ItoCompanionMove::MoveToward(MoveOwner, "into the hole", State.Volume.ActorLocation, true, 60.f);
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Companion);
		Movement.Velocity = ItoIceRun::SteerToLine(Movement.Velocity, Here, State.Volume.ActorLocation, ItoIceRun::Slowest * 1.5f, false, DeltaTime);
	}

	// The companion goes through the original volume, never past it: its own overlap starts the original jump.
	void Enter(UItoIceRunState State, AHazePlayerCharacter Companion)
	{
		if (State.Entries >= EntriesMost || Time::GetGameTimeSeconds() - ResetAt < PlaceEvery)
			return;
		ResetAt = Time::GetGameTimeSeconds();
		const FVector Goal = State.Volume.ActorLocation;
		if (Send(Companion, Goal, FVector::UpVector * -200.f, "last resort: into " + ItoIceRun::VolumeName + ", where the human already went through"))
			State.Entries += 1;
	}

	// ------------------------------------------------------------------ bookkeeping

	void SetStep(UItoIceRunState State, AHazePlayerCharacter Companion, FString Step, FString Detail)
	{
		ItoAssist::NoteActivity(Step);
		if (State.Step == Step)
			return;
		State.Step = Step;
		ItoLog::Info("IceRun", ItoLog::PlayerName(Companion) + ": " + Step + " (" + Detail + ")");
	}

	void End(UItoIceRunState State, FString Why)
	{
		SkatesFor = 0.f;
		RestsFor = 0.f;
		State.bFinishing = false;
		if (!State.bEngaged)
			return;
		State.bEngaged = false;
		State.Step = "";
		State.Behind = 0.f;
		State.Entries = 0;
		State.Outcome = Why;
		Forget();
		ItoLog::Info("IceRun", "ends: " + Why);
		ItoCompanionMove::Release(MoveOwner, Why);
		ItoAuthority::ReleaseGeneration(MoveOwner, Generation, Why);
	}
}
