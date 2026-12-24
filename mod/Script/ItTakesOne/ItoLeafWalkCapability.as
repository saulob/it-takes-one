import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoStation;
import ItTakesOne.ItoRecall;
import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoMechanisms;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoGardenPlant;
import ItTakesOne.ItoLeafWalk;
import ItTakesOne.ItoStageCapability;
import Cake.LevelSpecific.Garden.ControllablePlants.ControllablePlant;
import Cake.LevelSpecific.Garden.ControllablePlants.Beanstalk.Beanstalk;
import Cake.LevelSpecific.Garden.ControllablePlants.Beanstalk.BeanstalkLeafPair;
import Vino.Movement.Swinging.SwingPoint;
import Vino.Movement.Swinging.SwingComponent;
import Vino.Movement.Components.MovementComponent;
import Vino.PlayerHealth.PlayerHealthStatics;

// Runs on the human Cody: May waits for a solid leaf, crosses with her own jumps and stays on the far side until Cody joins her.
class UItoLeafWalkCapability : UItoStageCapability
{
	const FString HookName = "HookFlower_2";
	const float EdgeProbe = 130.f;
	const float DashOver = 350.f;

	USwingPointComponent Hook;
	float HookAt = -100.f;
	float HangsSince = 0.f;
	float DashedAt = -100.f;
	bool bHanging = false;
	bool bWasDead = false;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
		MoveOwner = "LeafWalk";
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkActivation ShouldActivate() const
	{
		if (!Player.IsCody() || !ItoSolo::IsHuman(Player))
			return EHazeNetworkActivation::DontActivate;
		return EHazeNetworkActivation::ActivateLocal;
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		UItoLeafWalkState State = UItoLeafWalkState::Get();
		if (State != nullptr)
			End(State, "the human switched characters");
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UItoLeafWalkState State = UItoLeafWalkState::Get();
		AHazePlayerCharacter May = Player.OtherPlayer;
		if (State == nullptr || May == nullptr)
			return;
		AControllablePlant Plant = ItoGardenPlant::PlantOf(Player);
		ABeanstalk Stalk = Cast<ABeanstalk>(Plant);
		FVector Shift;
		if ((Stalk == nullptr && !State.bEngaged) || Game::IsInLoadingScreen() || !ItoGardenPlant::Frame(Shift))
		{
			End(State, "the garden level was unloaded");
			return;
		}
		const bool bDead = IsPlayerDead(May);
		if (bDead && !bWasDead && State.bEngaged && State.Leaf >= 0)
			State.Falls += 1;
		bWasDead = bDead;
		if (!ItoConfig::IsOn(ItoConfig::AutoCompanion) || (ItoRecall::IsPending() && !UItoRecallState::Get().bAutomatic))
		{
			End(State, "the player took the companion back");
			return;
		}
		if (Stalk != nullptr && Plant.ActivatingSoil != nullptr)
			State.Soil = Plant.ActivatingSoil;
		if (!System::IsValid(State.Soil) || !ItoCoopTask::Ready(May) || !ItoCoopTask::Ready(Player))
		{
			ItoCompanionMove::Release(MoveOwner, "paused");
			return;
		}
		UHazeMovementComponent Move = UHazeMovementComponent::Get(May);
		const bool bGrounded = Move != nullptr && Move.IsGrounded();
		ABeanstalkLeafPair Under = ItoGardenPlant::LeafUnder(May);
		const int Trip = ItoGardenPlant::LegOf(State.Soil, May);
		if (bGrounded && Under == nullptr)
		{
			State.bAcross = Trip < 0;
			State.Leaf = -1;
		}
		if (Trip >= 0)
			State.Leg = Trip;
		const bool bCodyAcross = Stalk == nullptr && ItoGardenPlant::LegOf(State.Soil, Player) < 0;
		if (Stalk == nullptr && !ItoLeafWalk::IsApart(State.bAcross, bCodyAcross, May.ActorLocation.Distance(Player.ActorLocation)))
		{
			End(State, "Cody and May are on the same side");
			return;
		}
		if (!Engage(State, May))
			return;
		ItoAssist::NoteSeparation(State.Soil, "crosses on Cody's leaves");
		ItoAssist::HoldPosition(May, State.Soil, "crosses on Cody's leaves", false, ItoStation::SeparatedKind);
		if (ItoAssist::IsBusy())
		{
			ItoCompanionMove::Release(MoveOwner, "another task moves her");
			return;
		}
		if (State.bAcross)
		{
			SetStep(State, "Waiting for Cody", "she is across");
			ItoCompanionMove::Release(MoveOwner, "across");
			return;
		}
		if (Stalk != nullptr)
			Cross(State, May, Stalk, Under, bGrounded, Shift);
	}

	bool Engage(UItoLeafWalkState State, AHazePlayerCharacter May)
	{
		if (State.bEngaged)
			return true;
		if (!ItoSolo::ShouldAdapt(State.Soil, "GardenLeaves"))
			return false;
		State.bEngaged = true;
		State.Falls = 0;
		State.Leaf = -1;
		ItoLog::Info("LeafWalk", "May follows the leaves of " + ItoLog::Describe(State.Soil));
		return true;
	}

	void End(UItoLeafWalkState State, FString Why)
	{
		EndGrapple();
		bHanging = false;
		if (!State.bEngaged)
			return;
		State.bEngaged = false;
		State.bAcross = false;
		State.Step = "";
		State.Outcome = Why;
		ItoLog::Info("LeafWalk", "ends: " + Why);
		ItoCompanionMove::Release(MoveOwner, Why);
		ItoAssist::EndSeparation(State.Soil, Why);
	}

	void SetStep(UItoLeafWalkState State, FString Step, FString Detail)
	{
		ItoAssist::NoteActivity(Step);
		if (State.Step == Step)
			return;
		State.Step = Step;
		ItoLog::Info("LeafWalk", "May: " + Step + " (" + Detail + ")");
	}

	void Cross(UItoLeafWalkState State, AHazePlayerCharacter May, ABeanstalk Stalk, ABeanstalkLeafPair Under, bool bGrounded, FVector Shift)
	{
		const FVector Here = May.ActorLocation;
		USwingingComponent Swinging = USwingingComponent::Get(May);
		if (Swinging != nullptr && Swinging.GetActiveSwingPoint() != nullptr)
		{
			SwingToLeaf(State, May, Stalk);
			return;
		}
		bHanging = false;
		if (!bGrounded)
		{
			Steer(State, May);
			return;
		}
		State.Leaf = ItoGardenPlant::LeafIndex(Stalk, May, -1);
		TArray<float> Distances;
		TArray<bool> Usable;
		for (ABeanstalkLeafPair Leaf : Stalk.LeafPairCollection)
		{
			const bool bUsable = ItoGardenPlant::IsUsable(Leaf);
			Usable.Add(bUsable);
			float Away = 100000.f;
			if (bUsable)
			{
				const FVector Side = ItoLeafWalk::SideOf(Leaf, Here);
				Away = FlatDistance(Side, Here);
			}
			Distances.Add(Away);
		}
		TArray<AActor> Ignore;
		Ignore.Add(May);
		Ignore.Add(Player);
		const bool bOnLast = State.Leaf >= 0 && State.Leaf == Stalk.LeafPairCollection.Num() - 1;
		if (bOnLast && ItoLeafWalk::FindShore(State.Leg, Here, Shift, Ignore, State.Target))
		{
			SetStep(State, "Crossing Leaves", "onto the far side");
			JumpTo(State, May, "onto the far side");
			return;
		}
		const int Next = ItoLeafWalk::NextLeaf(State.Leaf, Distances, Usable);
		if (Next < 0)
		{
			if (State.Leg == 1 && State.Leaf < 0 && GoToHook(State, May, Shift))
				return;
			SetStep(State, "Waiting for Landing", "no solid leaf within a jump");
			ItoCompanionMove::Release(MoveOwner, "waits for a leaf");
			return;
		}
		State.Target = ItoLeafWalk::SideOf(Stalk.LeafPairCollection[Next], Here);
		SetStep(State, "Crossing Leaves", "to pair " + Next);
		if (State.Falls >= ItoLeafWalk::FallsBeforePlacing && Place(May, State.Target, State.Target + (State.Target - Here), "fell off the leaves " + State.Falls + " times"))
		{
			State.Falls = 0;
			return;
		}
		JumpTo(State, May, "to the next leaf");
	}

	bool FloorAhead(AHazePlayerCharacter May, FVector Direction) const
	{
		const FVector Probe = May.ActorLocation + Direction * EdgeProbe;
		TArray<AActor> Ignore;
		Ignore.Add(May);
		Ignore.Add(Player);
		FHitResult Floor;
		return System::LineTraceSingle(Probe + FVector::UpVector * 100.f, Probe - FVector::UpVector * 150.f, ETraceTypeQuery::Visibility, false, Ignore,
			EDrawDebugTrace::None, Floor, true) && Floor.bBlockingHit;
	}

	// To the edge on foot, then the original double jump toward the point.
	void JumpTo(UItoLeafWalkState State, AHazePlayerCharacter May, FString Purpose)
	{
		const float Now = Time::GetGameTimeSeconds();
		const FVector Direction = FVector(State.Target.X - May.ActorLocation.X, State.Target.Y - May.ActorLocation.Y, 0.f).GetSafeNormal();
		ItoCompanionMove::MoveToward(MoveOwner, Purpose, State.Target, true, 40.f);
		if (Now - JumpedAt < JumpEvery || FloorAhead(May, Direction))
			return;
		JumpedAt = Now;
		ItoCompanionMove::Jump(MoveOwner, true, Purpose);
	}

	void Steer(UItoLeafWalkState State, AHazePlayerCharacter May)
	{
		const float Now = Time::GetGameTimeSeconds();
		ItoCompanionMove::MoveToward(MoveOwner, "lands on the leaf", State.Target, false, 40.f);
		if (May.GetActualVelocity().Z > 0.f || Now - DashedAt < JumpEvery || Now - JumpedAt < 0.6f || FlatDistance(State.Target, May.ActorLocation) < DashOver)
			return;
		DashedAt = Now;
		ItoCompanionMove::Press(MoveOwner, ActionNames::MovementDash, 0.1f);
	}

	USwingPointComponent FindHook()
	{
		const float Now = Time::GetGameTimeSeconds();
		if (!System::IsValid(Hook) && Now - HookAt > 3.f)
		{
			HookAt = Now;
			AActor Flower = Cast<AActor>(FindObject(nullptr, ItoMechanisms::PlacedPath(ItoGardenPlant::Patch, HookName)));
			if (System::IsValid(Flower))
				Hook = USwingPointComponent::Get(Flower);
		}
		return System::IsValid(Hook) ? Hook : nullptr;
	}

	bool GoToHook(UItoLeafWalkState State, AHazePlayerCharacter May, FVector Shift)
	{
		USwingPointComponent Point = FindHook();
		if (Point == nullptr || !ItoGardenPlant::OnLanding(0, May.ActorLocation - Shift))
			return false;
		SetStep(State, "Swinging", "to the hook over the water");
		const FVector Under = FVector(Point.WorldLocation.X, Point.WorldLocation.Y, May.ActorLocation.Z);
		if (Grapple(May, Point))
			return true;
		const FVector ToHook = Under - May.ActorLocation;
		if (FloorAhead(May, ToHook.GetSafeNormal()))
			ItoCompanionMove::MoveToward(MoveOwner, "to the hook", Under, false, 100.f);
		else
			ItoCompanionMove::Release(MoveOwner, "at the edge below the hook");
		return true;
	}

	void SwingToLeaf(UItoLeafWalkState State, AHazePlayerCharacter May, ABeanstalk Stalk)
	{
		const float Now = Time::GetGameTimeSeconds();
		if (!bHanging)
		{
			bHanging = true;
			HangsSince = Now;
			EndGrapple();
		}
		float Best = SwingReach;
		bool bFound = false;
		for (ABeanstalkLeafPair Leaf : Stalk.LeafPairCollection)
		{
			if (!ItoGardenPlant::IsUsable(Leaf))
				continue;
			const FVector Side = ItoLeafWalk::SideOf(Leaf, May.ActorLocation);
			if (FlatDistance(Side, May.ActorLocation) >= Best)
				continue;
			Best = FlatDistance(Side, May.ActorLocation);
			State.Target = Side;
			bFound = true;
		}
		SetStep(State, "Swinging", bFound ? "to the leaves" : "waits on the hook for leaves");
		const FVector Goal = bFound ? State.Target : Stalk.HeadRotationNode.WorldLocation;
		ItoCompanionMove::MoveToward(MoveOwner, "swings toward the leaves", Goal, false, 40.f);
		if (bFound && SwingOff(May, Goal, HangsSince))
			JumpedAt = Now;
	}

	const float SwingReach = 2600.f;
}
