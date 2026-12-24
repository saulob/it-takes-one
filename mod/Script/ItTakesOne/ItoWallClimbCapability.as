import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoStation;
import ItTakesOne.ItoRecall;
import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoCrane;
import ItTakesOne.ItoWallClimb;
import ItTakesOne.ItoStageCapability;
import Vino.Movement.Components.MovementComponent;
import Vino.Movement.Components.LedgeGrab.LedgeGrabComponent;
import Vino.Movement.Capabilities.WallSlide.CharacterWallSlideComponent;
import Vino.Movement.Capabilities.WallSlide.CharacterWallSlideSettings;

settings ItoShaftSlideSettings for UWallSlideDynamicSettings
{
	ItoShaftSlideSettings.WallSlideSpeed = 10.f;
}

// Runs on the human: follows the human up a wall jump shaft with the companion's own wall jumps before Smart Follow regroups it.
class UItoWallClimbCapability : UItoStageCapability
{
	const float FootArrive = 80.f;
	const float WallPause = 0.2f;
	const float WallRetry = 0.5f;
	const float HangRetry = 0.8f;
	const float ProbeReach = 700.f;
	const float ProbeHeight = 180.f;
	const float ProbeStep = 300.f;
	const int ProbeLevels = 3;
	const int Probes = 16;
	const int MaxFalls = 3;
	const float StallLimit = 12.f;
	const float LeaveReach = 5000.f;
	const float LandFor = 0.15f;

	FVector LastStand;
	bool bStood = false;
	bool bSlow = false;
	float ContactAt = -1.f;
	float WallJumpAt = -100.f;
	float StoodFor = 0.f;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
		MoveOwner = "WallClimb";
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		bStood = false;
		ContactAt = -1.f;
		WallJumpAt = -100.f;
		JumpedAt = -100.f;
		StoodFor = 0.f;
		UItoWallClimbState State = UItoWallClimbState::Get();
		if (State != nullptr)
			State.bHumanClimbs = false;
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		UItoWallClimbState State = UItoWallClimbState::Get();
		if (State != nullptr)
			End(State, Player, "the human switched characters");
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UItoWallClimbState State = UItoWallClimbState::Get();
		AHazePlayerCharacter Companion = Player.OtherPlayer;
		if (State == nullptr || Companion == nullptr)
			return;
		if (Game::IsInLoadingScreen() || Player.bIsControlledByCutscene || Companion.bIsControlledByCutscene || ItoCrane::IsEngaged())
		{
			ForgetClimb(State, Companion, "a cutscene, a level load or the crane's own climb");
			return;
		}
		if (!ItoCoopTask::Ready(Player))
		{
			ForgetClimb(State, Companion, "the human died");
			return;
		}
		Watch(State);
		if (!ItoConfig::IsOn(ItoConfig::AutoCompanion) || ItoRecall::IsPending() || ItoAssist::IsBusy() || !ItoCoopTask::Ready(Companion))
		{
			End(State, Companion, "the companion is not free for it");
			return;
		}
		if (State.Volume != nullptr && !System::IsValid(State.Volume))
		{
			ForgetClimb(State, Companion, "the shaft was unloaded");
			return;
		}
		if (!State.bClimbing && !Begins(State, Companion))
			return;
		Climb(State, Companion, DeltaTime);
	}

	// ------------------------------------------------------------------ the human's climb

	void Watch(UItoWallClimbState State)
	{
		UCharacterWallSlideComponent Slide = UCharacterWallSlideComponent::Get(Player);
		if (Slide == nullptr)
			return;
		if (!State.bHumanClimbs && bStood && Slide.IsSliding() && Slide.ActiveWallJumpVolumes.Num() > 0)
		{
			State.bHumanClimbs = true;
			State.Volume = Slide.ActiveWallJumpVolumes[0];
			State.Foot = LastStand;
			State.bHasFoot = true;
			State.bHasLedge = false;
			State.bHasWalls = false;
			State.Falls = 0;
			ItoLog::Info("WallClimb", "the human climbs the shaft from " + ItoLog::Location(State.Foot));
		}
		if (!IsStanding(Player))
			return;
		if (State.bHumanClimbs)
		{
			State.bHumanClimbs = false;
			if (ItoWallClimb::IsClimb(State.Foot, Player.ActorLocation))
			{
				State.Ledge = Player.ActorLocation;
				State.bHasLedge = true;
				ItoLog::Info("WallClimb", "the human stands on the ledge at " + ItoLog::Location(State.Ledge));
			}
			else
				State.bHasFoot = false;
		}
		LastStand = Player.ActorLocation;
		bStood = true;
	}

	bool Begins(UItoWallClimbState State, AHazePlayerCharacter Companion)
	{
		if (!State.bHasFoot || State.Falls >= MaxFalls || !(State.bHumanClimbs || State.bHasLedge) || !IsStanding(Companion) || !ItoAssist::SeparationName().IsEmpty())
			return false;
		const float Height = State.bHasLedge ? State.Ledge.Z : Player.ActorLocation.Z;
		if (!ItoWallClimb::StartsClimb(Companion.ActorLocation, State.Foot, Height) || !ItoSolo::ShouldAdapt(State.Volume, "WallClimb"))
			return false;
		State.bClimbing = true;
		State.Jumps = 0;
		State.Best = Companion.ActorLocation.Z;
		State.BestAt = Time::GetGameTimeSeconds();
		ContactAt = -1.f;
		StoodFor = 0.f;
		ItoLog::Info("WallClimb", ItoLog::PlayerName(Companion) + " climbs after " + ItoLog::PlayerName(Player));
		return true;
	}

	void ForgetClimb(UItoWallClimbState State, AHazePlayerCharacter Companion, FString Why)
	{
		End(State, Companion, Why);
		State.bHumanClimbs = false;
		State.bHasFoot = false;
		State.bHasLedge = false;
		State.Volume = nullptr;
		bStood = false;
	}

	void End(UItoWallClimbState State, AHazePlayerCharacter Companion, FString Why)
	{
		SetSlowSlide(Player.OtherPlayer, false);
		if (!State.bClimbing)
			return;
		State.bClimbing = false;
		State.Step = "";
		State.Outcome = Why;
		ItoLog::Info("WallClimb", "ends: " + Why);
		ItoCompanionMove::Release(MoveOwner, Why);
		ItoAssist::EndSeparation(State.Volume, Why);
	}

	void SetStep(UItoWallClimbState State, AHazePlayerCharacter Companion, FString Step, FString Detail)
	{
		ItoAssist::NoteActivity(Step);
		if (State.Step == Step)
			return;
		State.Step = Step;
		ItoLog::Info("WallClimb", ItoLog::PlayerName(Companion) + ": " + Step + " (" + Detail + ")");
	}

	// ------------------------------------------------------------------ the companion's climb

	void Climb(UItoWallClimbState State, AHazePlayerCharacter Companion, float DeltaTime)
	{
		const float Now = Time::GetGameTimeSeconds();
		const bool bStanding = IsStanding(Companion);
		ItoAssist::NoteSeparation(State.Volume, "wall jump shaft");
		ItoAssist::HoldPosition(Companion, State.Volume, "climbs the shaft with its own wall jumps", false, ItoStation::SeparatedKind);
		StoodFor = bStanding ? StoodFor + DeltaTime : 0.f;
		if (Companion.ActorLocation.Z > State.Best + Progress)
		{
			State.Best = Companion.ActorLocation.Z;
			State.BestAt = Now;
		}
		if (State.bHasLedge && bStanding && ItoWallClimb::IsUp(Companion.ActorLocation, State.Ledge))
		{
			End(State, Companion, "the companion stands on the ledge");
			return;
		}
		if (!State.bHasLedge && !State.bHumanClimbs)
		{
			End(State, Companion, "the human came back down");
			return;
		}
		if (State.bHasLedge && IsStanding(Player) && FlatDistance(Player.ActorLocation, State.Ledge) > LeaveReach)
		{
			End(State, Companion, "the human went on");
			return;
		}
		if (State.Falls >= MaxFalls || (State.bHasLedge && Now - State.BestAt > StallLimit))
		{
			State.Falls = MaxFalls;
			if (State.bHasLedge && !Place(Companion, State.Ledge, Player.ActorLocation, "the climb kept failing") && Now - State.BestAt < StallLimit * 1.5f)
				return;
			End(State, Companion, "recovered after " + State.Jumps + " wall jumps");
			return;
		}
		if (bStanding)
			StepFoot(State, Companion, Now);
		else
			StepShaft(State, Companion, Now);
	}

	void StepFoot(UItoWallClimbState State, AHazePlayerCharacter Companion, float Now)
	{
		SetSlowSlide(Companion, false);
		ContactAt = -1.f;
		if (State.Jumps > 0 && StoodFor > LandFor)
		{
			State.Falls += 1;
			State.Jumps = 0;
			State.Best = Companion.ActorLocation.Z;
			State.BestAt = Now;
			ItoLog::Info("WallClimb", ItoLog::PlayerName(Companion) + " fell back to the foot, fall " + State.Falls);
		}
		State.Goal = State.Foot;
		const float Left = FlatDistance(Companion.ActorLocation, State.Foot);
		if (Left > FootArrive)
		{
			SetStep(State, Companion, "Approaching Wall", "to the foot of the shaft");
			WalkTo(Companion, State.Foot, State.Foot, "to the foot of the shaft", FootArrive * 0.5f, Left);
			if (State.Jumps == 0)
				State.BestAt = Now;
			return;
		}
		if (!State.bHasWalls && !FindWalls(State, Companion))
		{
			SetStep(State, Companion, "Waiting for Partner", "no two facing walls at the foot");
			return;
		}
		State.Goal = State.NearWall - State.NearOut * 300.f;
		SetStep(State, Companion, "Wall Jumping", "onto the first wall");
		ItoCompanionMove::MoveToward(MoveOwner, "into the first wall", State.Goal, false, 20.f);
		if (Now - JumpedAt < JumpEvery)
			return;
		JumpedAt = Now;
		ItoCompanionMove::Jump(MoveOwner, State.NearWall.Z > State.Foot.Z + ProbeStep, "onto the first wall");
	}

	void StepShaft(UItoWallClimbState State, AHazePlayerCharacter Companion, float Now)
	{
		UCharacterWallSlideComponent Slide = UCharacterWallSlideComponent::Get(Companion);
		ULedgeGrabComponent Ledge = ULedgeGrabComponent::Get(Companion);
		SetSlowSlide(Companion, State.bHasWalls);
		if (Ledge != nullptr && Ledge.IsCurrentState(ELedgeGrabStates::Hang))
		{
			StepHang(State, Companion, Now);
			return;
		}
		if (Slide == nullptr || !Slide.IsSliding())
		{
			ContactAt = -1.f;
			if (State.Step.IsEmpty() || !State.bHasWalls)
				return;
			ItoCompanionMove::MoveToward(MoveOwner, "across the shaft", State.Goal, false, 20.f);
			return;
		}
		const FVector Out = Slide.NormalPointingAwayFromWall;
		if (ContactAt < 0.f)
			ContactAt = Now;
		const bool bLast = State.bHasLedge && ItoWallClimb::ReachesLedge(Companion.ActorLocation, Out, State.Ledge);
		State.Goal = bLast ? State.Ledge : Across(State, Companion, Out);
		SetStep(State, Companion, bLast ? "Jumping to Ledge" : "Wall Jumping", "from " + ItoLog::Location(Companion.ActorLocation));
		ItoCompanionMove::MoveToward(MoveOwner, "across the shaft", State.Goal, false, 20.f);
		if (Now - ContactAt < WallPause || Now - WallJumpAt < WallRetry)
			return;
		WallJumpAt = Now;
		State.Jumps += 1;
		ItoCompanionMove::WallJump(MoveOwner, bLast ? "onto the ledge" : "to the facing wall");
	}

	// The stick points into the wall, so the jump climbs over the lip instead of letting go.
	void StepHang(UItoWallClimbState State, AHazePlayerCharacter Companion, float Now)
	{
		const FVector Over = State.bHasLedge ? State.Ledge : Companion.ActorLocation + Companion.ActorForwardVector * 300.f;
		State.Goal = Over;
		SetStep(State, Companion, "Climbing Ledge", "over the lip");
		ItoCompanionMove::MoveToward(MoveOwner, "over the lip", Over, false, 20.f);
		if (Now - WallJumpAt < HangRetry)
			return;
		WallJumpAt = Now;
		ItoCompanionMove::Press(MoveOwner, ActionNames::MovementJump, 0.1f);
	}

	// A point behind the facing wall at the companion's own height, so the stick stays full until contact.
	FVector Across(UItoWallClimbState State, AHazePlayerCharacter Companion, FVector Out) const
	{
		const FVector Gap = State.FarWall - State.NearWall;
		FVector Point = Companion.ActorLocation + Out * (Gap.Size2D() + 200.f);
		Point.Z = Companion.ActorLocation.Z;
		return Point;
	}

	// A shaft over an open passage has one wall down to the floor and the other only above the passage.
	bool FindWalls(UItoWallClimbState State, AHazePlayerCharacter Companion)
	{
		for (int Index = 0; Index < ProbeLevels; ++Index)
		{
			if (FindWallsFrom(State, Companion, State.Foot + FVector::UpVector * (ProbeHeight + ProbeStep * Index)))
			{
				if (Index > 0 && !StandsAtFoot(State, Companion, State.NearOut) && StandsAtFoot(State, Companion, State.NearOut * -1.f))
				{
					const FVector Near = State.NearWall;
					State.NearWall = State.FarWall;
					State.FarWall = Near;
					State.NearOut = State.NearOut * -1.f;
				}
				return true;
			}
		}
		return false;
	}

	bool StandsAtFoot(UItoWallClimbState State, AHazePlayerCharacter Companion, FVector Out) const
	{
		const FVector From = State.Foot + FVector::UpVector * ProbeHeight;
		FHitResult Wall;
		return Probe(Companion, From, From - Out * ProbeReach, Wall) && Wall.ImpactNormal.DotProduct(Out) > 0.9f;
	}

	// The nearest wall around a point over the foot that has another one facing it across the shaft.
	bool FindWallsFrom(UItoWallClimbState State, AHazePlayerCharacter Companion, FVector From)
	{
		float Best = BIG_NUMBER;
		for (int Index = 0; Index < Probes; ++Index)
		{
			const FVector Ray = FVector(ProbeReach, 0.f, 0.f).RotateAngleAxis(360.f / Probes * Index, FVector::UpVector);
			FHitResult Wall;
			if (!Probe(Companion, From, From + Ray, Wall) || FMath::Abs(Wall.ImpactNormal.Z) > 0.2f)
				continue;
			const FVector Out = Wall.ImpactNormal;
			FHitResult Facing;
			if (!Probe(Companion, Wall.ImpactPoint + Out * 30.f, Wall.ImpactPoint + Out * ItoWallClimb::WideShaft, Facing))
				continue;
			const float Gap = Facing.ImpactPoint.Distance(Wall.ImpactPoint);
			if (!ItoWallClimb::IsWallPair(Out, Facing.ImpactNormal, Gap))
				continue;
			const float Score = Gap + Wall.ImpactPoint.Distance(From);
			if (Score >= Best)
				continue;
			Best = Score;
			State.NearWall = Wall.ImpactPoint;
			State.NearOut = Out;
			State.FarWall = Facing.ImpactPoint;
			State.bHasWalls = true;
		}
		if (State.bHasWalls)
			ItoLog::Info("WallClimb", "walls at " + ItoLog::Location(State.NearWall) + " and " + ItoLog::Location(State.FarWall));
		return State.bHasWalls;
	}

	bool Probe(AHazePlayerCharacter Companion, FVector From, FVector To, FHitResult& OutHit) const
	{
		TArray<AActor> Ignore;
		Ignore.Add(Companion);
		Ignore.Add(Player);
		return System::LineTraceSingle(From, To, ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, OutHit, true) && OutHit.bBlockingHit;
	}

	void SetSlowSlide(AHazePlayerCharacter Character, bool bWanted)
	{
		if (bWanted == bSlow)
			return;
		bSlow = bWanted;
		if (bWanted)
			Character.ApplySettings(ItoShaftSlideSettings, this);
		else
			Character.ClearSettingsByInstigator(this);
	}
}
