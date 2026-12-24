import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoStation;
import ItTakesOne.ItoRecall;
import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoSnowGlobe;
import ItTakesOne.ItoMagnetCoop;
import ItTakesOne.ItoPerch;
import ItTakesOne.ItoSnowCannon;
import ItTakesOne.ItoBigWheel;
import ItTakesOne.ItoPadRoute;
import ItTakesOne.ItoStageCapability;

// Runs on the human: the companion turns the flipping pads for a human on or under them, rides them when the human turns, and
// crosses by the other pads of the route before Smart Follow regroups it.
class UItoPadRouteCapability : UItoStageCapability
{
	const float StandArrive = 80.f;
	const float PerchRest = 0.6f;
	const float TurnerSlow = 15.f;
	const float StillFor = 1.5f;
	const float RideLimit = 12.f;
	const float CrossLimit = 14.f;
	const float FlightLimit = 4.f;
	const float WaitDwell = 1.f;
	const float LeaveReach = 5000.f;
	const float TurnerBelow = 1800.f;
	const float TurnerReach = 2600.f;
	const int StandProbes = 12;
	const float StandRadius = 900.f;
	const int MaxTries = 2;

	float WaitFor = 0.f;
	float ReadyFor = 0.f;
	float PerchedAt = -100.f;
	float FirstLeft = 0.f;
	float NearestLeft = 0.f;
	float LeaptAt = -100.f;
	float StoodAt = -100.f;
	FVector OperatorSpot;
	bool bHasSpot = false;
	bool bNeedsTurn = false;
	int Tries = 0;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
		MoveOwner = "PadRoute";
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		WaitFor = 0.f;
		ReadyFor = 0.f;
		PerchedAt = -100.f;
		LeaptAt = -100.f;
		PressedAt = -100.f;
		bHasSpot = false;
		Tries = 0;
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		UItoPadRouteState State = UItoPadRouteState::Get();
		if (State != nullptr)
			End(State, Player, "the human switched characters");
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UItoPadRouteState State = UItoPadRouteState::Get();
		AHazePlayerCharacter Companion = Player.OtherPlayer;
		if (State == nullptr || Companion == nullptr)
			return;
		if (Game::IsInLoadingScreen() || Player.bIsControlledByCutscene || Companion.bIsControlledByCutscene || ItoSnowCannon::IsEngaged() || ItoBigWheel::IsEngaged())
		{
			End(State, Companion, "a cutscene, a level load or another pad puzzle");
			return;
		}
		if (!ItoConfig::IsOn(ItoConfig::AutoCompanion) || ItoRecall::IsPending() || !ItoCoopTask::Ready(Player) || !ItoCoopTask::Ready(Companion))
		{
			End(State, Companion, "the companion is not free for it");
			return;
		}
		if (StepTurner(State, Companion, DeltaTime))
			return;
		StepCrossing(State, Companion, DeltaTime);
	}

	void End(UItoPadRouteState State, AHazePlayerCharacter Companion, FString Why)
	{
		if (!State.bCrossing && !State.bTurning)
			return;
		State.Outcome = Why;
		State.Step = "";
		State.bCrossing = false;
		State.bTurning = false;
		State.AskedAt = -100.f;
		PerchedAt = -100.f;
		LeaptAt = -100.f;
		Tries = 0;
		ItoLog::Info("PadRoute", "ends: " + Why);
		ItoCompanionMove::Release(MoveOwner, Why);
		Unaim();
		if (System::IsValid(State.Turner) && ItoSnowGlobe::MagnetOf(Companion) == State.Turner && ItoSolo::IsCompanion(Companion))
			ItoAssist::RequestLetGo(Companion);
		ItoAssist::EndSeparation(Anchor(State), Why);
		State.Turner = nullptr;
		State.Pad = nullptr;
	}

	AActor Anchor(UItoPadRouteState State) const
	{
		if (System::IsValid(State.Turner))
			return State.Turner;
		return State.Pad;
	}

	void SetStep(UItoPadRouteState State, AHazePlayerCharacter Companion, FString Step, FString Detail)
	{
		ItoAssist::NoteActivity(Step);
		if (State.Step == Step)
			return;
		State.Step = Step;
		ItoLog::Info("PadRoute", ItoLog::PlayerName(Companion) + ": " + Step + " (" + Detail + ")");
	}

	void Keep(UItoPadRouteState State, AHazePlayerCharacter Companion, FString Why)
	{
		ItoAssist::NoteSeparation(Anchor(State), "magnet pads");
		ItoAssist::HoldPosition(Companion, Anchor(State), Why, false, ItoStation::SeparatedKind);
		ItoPerch::Hold(Companion);
	}

	// ------------------------------------------------------------------ turning the pads for the human

	// Hanging on one, standing over it, or waiting under the pair for the one that pulls this character in.
	AActor TurnerFor(UItoPadRouteState State, float DeltaTime)
	{
		AMagnetBasePad Pad = ItoPerch::PadOf(Player);
		if (Pad != nullptr)
			return ItoPadRoute::TurnerOf(Pad);
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		if (IsStanding(Player) && ItoPadRoute::TurnerOf(Movement.DownHit.Actor) != nullptr)
			return ItoPadRoute::TurnerOf(Movement.DownHit.Actor);
		for (AMagnetBasePad Candidate : ItoPadRoute::Pads(State))
		{
			if (!System::IsValid(Candidate) || ItoPadRoute::IsOwnPole(Candidate, Player))
				continue;
			const FVector Gap = Candidate.ActorLocation - Player.ActorLocation;
			if (Gap.Size2D() > ItoPadRoute::WaitsUnder || Gap.Z < 0.f || Gap.Z > TurnerBelow)
				continue;
			AActor Turner = ItoPadRoute::TurnerOf(Candidate);
			if (Turner == nullptr)
				continue;
			WaitFor += DeltaTime;
			return WaitFor > WaitDwell ? Turner : nullptr;
		}
		WaitFor = 0.f;
		return nullptr;
	}

	bool StepTurner(UItoPadRouteState State, AHazePlayerCharacter Companion, float DeltaTime)
	{
		AMagnetBasePad Ridden = ItoPerch::PadOf(Companion);
		const bool bRides = Ridden != nullptr && ItoPadRoute::TurnerOf(Ridden) != nullptr;
		AActor Turner = bRides || ItoSnowGlobe::MagnetOf(Player) != nullptr ? nullptr : TurnerFor(State, DeltaTime);
		if (Turner == nullptr)
		{
			if (State.bTurning)
				End(State, Companion, "the human is off the pads");
			return false;
		}
		AMagnetBasePad Pad = ItoPadRoute::PerchOn(State, Turner, Player);
		USnowGlobeMagnetRotatingComponent Rotor = USnowGlobeMagnetRotatingComponent::Get(Turner);
		if (Pad == nullptr || Rotor == nullptr || Rotor.InfluenceMagnets.Num() == 0)
			return false;
		if (State.bCrossing)
			End(State, Companion, "the human needs the pads");
		const bool bStarts = !State.bTurning;
		if (bStarts)
		{
			State.bTurning = true;
			bHasSpot = false;
			ItoLog::Info("PadRoute", "the companion turns " + ItoLog::Describe(Turner) + " for " + ItoLog::PlayerName(Player));
		}
		State.Turner = Turner;
		State.Pad = Pad;
		Keep(State, Companion, "turns the magnet pads for " + ItoLog::PlayerName(Player));
		const bool bWantUp = ItoPerch::PadOf(Player) != nullptr || IsStanding(Player) && Player.ActorLocation.Z > Turner.ActorLocation.Z;
		const float Share = Rotor.Rotation.UpperBound > 1.f ? Rotor.Rotation.Value / Rotor.Rotation.UpperBound : 0.f;
		// Halfway round a pad faces neither way, so the choice made at either end stands.
		if (bStarts || FMath::Abs(Share - 0.5f) > 0.25f)
			bNeedsTurn = ItoPadRoute::NeedsTurn(bWantUp, ItoPadRoute::FacingOf(Pad) > 0.f, Share > 0.5f);
		if (!bNeedsTurn)
		{
			if (ItoSnowGlobe::MagnetOf(Companion) == Turner)
				ItoAssist::RequestLetGo(Companion);
			ItoCompanionMove::Release(MoveOwner, "the pads rest where the human needs them");
			SetStep(State, Companion, "Waiting for Partner", "the pads rest where they are needed");
			return true;
		}
		HoldTurned(State, Companion, Turner, Rotor);
		return true;
	}

	void HoldTurned(UItoPadRouteState State, AHazePlayerCharacter Companion, AActor Turner, USnowGlobeMagnetRotatingComponent Rotor)
	{
		UMagnetGenericComponent Magnet = Rotor.InfluenceMagnets[0];
		const bool bHolds = ItoSnowGlobe::MagnetOf(Companion) == Turner;
		if (bHolds || (ItoMagnetCoop::Reaches(Magnet, Companion) && Turns(Rotor, Magnet, Companion, Companion.ActorLocation)))
		{
			ItoCompanionMove::Release(MoveOwner, "at the magnet of the pads");
			SetStep(State, Companion, "Holding Wheel", "keeps the pads turned");
			ItoMagnetCoop::Want(Companion, Magnet);
			return;
		}
		if (!bHasSpot && !FindSpot(Rotor, Magnet, Companion))
		{
			SetStep(State, Companion, "Waiting for Partner", "no place in reach turns the pads");
			return;
		}
		State.Goal = OperatorSpot;
		SetStep(State, Companion, "Approaching Wheel", "to the magnet of the pads");
		const float Left = FlatDistance(Companion.ActorLocation, OperatorSpot);
		if (Left < StandArrive)
			bHasSpot = false;
		WalkTo(Companion, OperatorSpot, OperatorSpot, "to the magnet of the pads", StandArrive * 0.5f, Left);
	}

	// From there the character's pole drives the magnet away from its rest.
	bool Turns(USnowGlobeMagnetRotatingComponent Rotor, UMagnetGenericComponent Magnet, AHazePlayerCharacter Companion, FVector From) const
	{
		const FVector Axis = ItoMagnetCoop::RotorAxis(Rotor);
		const FVector Reach = Magnet.WorldLocation - Rotor.WorldLocation;
		const FVector Arm = Reach.ConstrainToPlane(Axis);
		const FVector Motion = Axis.CrossProduct(Arm).GetSafeNormal();
		const FVector Way = From + FVector::UpVector * 90.f - Magnet.WorldLocation;
		const FVector Toward = Way.GetSafeNormal();
		return ItoMagnetCoop::Push(Magnet.HasOppositePolarity(UMagneticPlayerComponent::Get(Companion)), Toward.DotProduct(Motion)) > ItoMagnetCoop::WeakPush;
	}

	bool FindSpot(USnowGlobeMagnetRotatingComponent Rotor, UMagnetGenericComponent Magnet, AHazePlayerCharacter Companion)
	{
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Companion);
		float Best = BIG_NUMBER;
		for (int Index = 0; Index < StandProbes; ++Index)
		{
			const FVector Ring = FVector(StandRadius, 0.f, 0.f).RotateAngleAxis(360.f / StandProbes * Index, FVector::UpVector);
			const FVector Over = FVector(Magnet.WorldLocation.X, Magnet.WorldLocation.Y, Companion.ActorLocation.Z) + Ring;
			FHitResult Floor;
			if (!System::LineTraceSingle(Over + FVector::UpVector * 300.f, Over - FVector::UpVector * 400.f, ETraceTypeQuery::Visibility, false, Ignore,
				EDrawDebugTrace::None, Floor, true) || Floor.ImpactNormal.Z < ItoRecall::WalkableNormal)
				continue;
			const float Away = Floor.ImpactPoint.Distance(Companion.ActorLocation);
			if (Away >= Best || !Turns(Rotor, Magnet, Companion, Floor.ImpactPoint))
				continue;
			Best = Away;
			OperatorSpot = Floor.ImpactPoint;
			bHasSpot = true;
		}
		return bHasSpot;
	}

	// ------------------------------------------------------------------ the companion's own crossing

	void StepCrossing(UItoPadRouteState State, AHazePlayerCharacter Companion, float DeltaTime)
	{
		const float Now = Time::GetGameTimeSeconds();
		if (!State.bCrossing && !Starts(State, Companion, Now))
			return;
		AMagnetBasePad Perched = ItoPerch::PadOf(Companion);
		if (Perched != nullptr)
			State.Pad = Perched;
		if (!System::IsValid(State.Pad))
		{
			End(State, Companion, "its pad was unloaded");
			return;
		}
		const bool bTurned = System::IsValid(State.Turner);
		if (IsStanding(Player) && FlatDistance(Player.ActorLocation, State.Pad.ActorLocation) > LeaveReach)
		{
			GiveUp(State, Companion, "the human went on", Now);
			return;
		}
		Keep(State, Companion, "crosses by the magnet pads");
		if (Perched != nullptr)
		{
			StepPerched(State, Companion, Now, DeltaTime);
			return;
		}
		PerchedAt = -100.f;
		if (!IsStanding(Companion))
		{
			StepAir(State, Companion, Now);
			return;
		}
		if (LeaptAt > 0.f && Now - LeaptAt > PerchRest)
		{
			End(State, Companion, "the companion landed at " + ItoLog::Location(Companion.ActorLocation));
			return;
		}
		const float Limit = bTurned ? CrossLimit * 2.f : CrossLimit;
		if (Tries > MaxTries || Now - State.StartedAt > Limit)
		{
			GiveUp(State, Companion, "the pads did not take it along", Now);
			return;
		}
		StepGround(State, Companion);
	}

	// A human at the turner's magnet offers the companion the ride; elsewhere Smart Follow asks before it regroups.
	bool Starts(UItoPadRouteState State, AHazePlayerCharacter Companion, float Now)
	{
		AMagnetBasePad Perched = ItoPerch::PadOf(Companion);
		AActor Turner = Perched != nullptr ? ItoPadRoute::TurnerOf(Perched) : nullptr;
		if (Turner == nullptr && Now - State.FailedAt > ItoPadRoute::RetryAfter && IsStanding(Companion))
		{
			AActor Held = ItoPadRoute::TurnerOf(ItoSnowGlobe::MagnetOf(Player));
			AMagnetBasePad Offered = Held != nullptr ? ItoPadRoute::PerchOn(State, Held, Companion) : nullptr;
			const bool bBelow = Offered != nullptr && Offered.ActorLocation.Z > Companion.ActorLocation.Z
				&& FlatDistance(Offered.ActorLocation, Companion.ActorLocation) < TurnerReach;
			if (bBelow)
			{
				Turner = Held;
				Perched = Offered;
			}
		}
		if (Turner == nullptr && Now - State.AskedAt < ItoPadRoute::AskedFor)
			Perched = ItoPadRoute::PadToward(State, Companion, Player.ActorLocation);
		else if (Turner == nullptr)
			return false;
		if (Perched == nullptr || !ItoSolo::ShouldAdapt(Perched, "PadRoute"))
			return false;
		State.Pad = Perched;
		State.Turner = Turner;
		State.bCrossing = true;
		State.StartedAt = Now;
		Tries = 0;
		LeaptAt = -100.f;
		PressedAt = -100.f;
		ItoLog::Info("PadRoute", ItoLog::PlayerName(Companion) + " crosses by " + ItoLog::Describe(Perched));
		return true;
	}

	void GiveUp(UItoPadRouteState State, AHazePlayerCharacter Companion, FString Why, float Now)
	{
		State.FailedAt = Now;
		ItoPerch::LeavePad(Companion);
		End(State, Companion, Why);
	}

	FVector LandingFor(UItoPadRouteState State) const
	{
		return IsStanding(Player) && Player.ActorLocation.Z > State.Pad.ActorLocation.Z - 400.f ? Player.ActorLocation : State.Pad.ActorLocation + State.Pad.ActorForwardVector * 3000.f;
	}

	void StepGround(UItoPadRouteState State, AHazePlayerCharacter Companion)
	{
		const bool bLaunch = ItoPadRoute::IsOwnPole(State.Pad, Companion);
		const FVector Under = State.Pad.ActorLocation;
		const float Left = FlatDistance(Companion.ActorLocation, Under);
		const bool bTurned = System::IsValid(State.Turner);
		State.Goal = Under;
		if ((bLaunch && Left > StandArrive) || (bTurned && Left > ItoPadRoute::WaitsUnder))
		{
			Unaim();
			SetStep(State, Companion, "Approaching Pad", ItoLog::Describe(State.Pad));
			WalkTo(Companion, Under, Companion.ActorLocation, "to its pad", StandArrive * 0.5f, Left);
			return;
		}
		ItoCompanionMove::MoveToward(MoveOwner, "at its pad", Companion.ActorLocation, false, StandArrive);
		if (bTurned && ItoPadRoute::FacingOf(State.Pad) > ItoPadRoute::FacesDown)
		{
			Unaim();
			SetStep(State, Companion, "Waiting for Wheel", "its pad has to face down");
			return;
		}
		SetStep(State, Companion, bLaunch ? "Magnetic Launch" : "Boarding Wheel", ItoLog::Describe(State.Pad));
		if (!UsePad(Companion, State.Pad, bLaunch))
			return;
		Tries += 1;
		State.LastMove = ItoLog::PlayerName(Companion) + (bLaunch ? " is launched by " : " is pulled by ") + ItoLog::Describe(State.Pad);
	}

	void StepPerched(UItoPadRouteState State, AHazePlayerCharacter Companion, float Now, float DeltaTime)
	{
		Unaim();
		ItoCompanionMove::Release(MoveOwner, "on a pad");
		const float Left = Companion.ActorLocation.Distance(Player.ActorLocation);
		if (PerchedAt < 0.f)
		{
			PerchedAt = Now;
			ReadyFor = 0.f;
			FirstLeft = Left;
			NearestLeft = Left;
			StoodAt = Now;
		}
		if (Left < NearestLeft - 10.f)
			StoodAt = Now;
		NearestLeft = FMath::Min(NearestLeft, Left);
		const bool bTurned = System::IsValid(State.Turner);
		bool bExit = false;
		if (bTurned)
		{
			USnowGlobeMagnetRotatingComponent Rotor = USnowGlobeMagnetRotatingComponent::Get(State.Turner);
			const bool bUp = ItoPadRoute::FacingOf(State.Pad) > ItoPadRoute::FacesUp && Rotor != nullptr && FMath::Abs(Rotor.Rotation.Velocity) < TurnerSlow;
			ReadyFor = bUp ? ReadyFor + DeltaTime : 0.f;
			bExit = ReadyFor > PerchRest;
		}
		else
			bExit = Now - PerchedAt > PerchRest && (ItoPadRoute::LeavesMoving(Left, NearestLeft, FirstLeft) || Now - StoodAt > StillFor || Now - PerchedAt > RideLimit);
		SetStep(State, Companion, bExit ? "Disembarking" : (bTurned ? "Riding Wheel" : "Crossing: on a pad"), ItoLog::Describe(State.Pad));
		if (!bExit)
			return;
		LeaptAt = Now;
		State.Goal = LandingFor(State);
		State.LastMove = ItoLog::PlayerName(Companion) + " leaves " + ItoLog::Describe(State.Pad);
		ItoPerch::LeavePad(Companion);
	}

	void StepAir(UItoPadRouteState State, AHazePlayerCharacter Companion, float Now)
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Companion);
		if (LeaptAt < 0.f)
		{
			if (!ItoPadRoute::IsOwnPole(State.Pad, Companion) || Movement.Velocity.Z < 600.f)
				return;
			LeaptAt = Now;
		}
		Unaim();
		if (Now - LeaptAt > FlightLimit && Companion.ActorLocation.Z < State.Pad.ActorLocation.Z - 1500.f)
		{
			GiveUp(State, Companion, "it fell past the pads", Now);
			return;
		}
		State.Goal = LandingFor(State);
		SetStep(State, Companion, "Disembarking", "glides to " + ItoLog::Location(State.Goal));
		ItoCompanionMove::Glide(MoveOwner, "off the pads", State.Goal);
	}
}
