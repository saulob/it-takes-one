import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAuthority;
import ItTakesOne.ItoRecall;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoCrane;
import ItTakesOne.ItoSwingAssist;
import Vino.Movement.Swinging.SwingPoint;
import Vino.Movement.Swinging.SwingComponent;
import Cake.LevelSpecific.SnowGlobe.Magnetic.Launching.MagnetBasePad;
import Vino.Movement.Components.MovementComponent;

namespace ItoStage
{
	const float RingStep = 30.f;
	const float RingLead = 1.155f;

	// Around a machine, never through it: a point ahead on the ring toward Goal, or Goal itself once it is close.
	FVector Around(FVector Offset, FVector Goal, float Radius)
	{
		const float Here = ItoCrane::BearingOf(Offset);
		const float Turn = FMath::FindDeltaAngleDegrees(Here, ItoCrane::BearingOf(Goal));
		if (FMath::Abs(Turn) <= RingStep)
			return Goal;
		return ItoCrane::Polar(Here + FMath::Clamp(Turn, -RingStep, RingStep), Radius * RingLead, Offset.Z);
	}

	float AroundLeft(FVector Offset, FVector Goal)
	{
		const float Turn = FMath::FindDeltaAngleDegrees(ItoCrane::BearingOf(Offset), ItoCrane::BearingOf(Goal));
		if (FMath::Abs(Turn) <= RingStep)
			return FVector(Goal.X - Offset.X, Goal.Y - Offset.Y, 0.f).Size();
		return FMath::DegreesToRadians(FMath::Abs(Turn)) * Goal.Size2D() + FMath::Abs(Goal.Size2D() - Offset.Size2D());
	}
}

// What the two-character stages share: runs on the human, walks the companion to a spot, takes its aim and, as the last resort,
// places it on a validated floor of the same stage.
class UItoStageCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::GamePlay;

	const float SprintOver = 900.f;
	const float Progress = 40.f;
	const float JumpAfter = 1.5f;
	const float JumpEvery = 1.2f;
	const float PlaceAfter = 6.f;
	const float PlaceRetry = 1.f;
	const float WalkPause = 0.5f;
	const float PadAimSettle = 0.2f;
	const float PadPressTime = 0.9f;
	const float PadPressEvery = 2.2f;

	AHazePlayerCharacter Player;
	FString MoveOwner = "Stage";
	FString WalkPurpose = "";
	float BestLeft = 0.f;
	float ProgressAt = 0.f;
	float WalkedAt = -100.f;
	float JumpedAt = -100.f;
	float PlacedAt = -100.f;
	UHazeActivationPoint Aimed;
	AHazePlayerCharacter AimedBy;
	float AimedAt = -100.f;
	float PressedAt = -100.f;
	const float GrappleEvery = 0.4f;
	const float GrapplePress = 0.1f;
	const float HangFirst = 1.f;
	const float WideSwing = 0.65f;
	const float WideSwingFor = 12.f;
	USwingingComponent Grappler;
	float SwungOffAt = -100.f;
	float GrappledAt = -100.f;

	UFUNCTION(BlueprintOverride)
	EHazeNetworkActivation ShouldActivate() const
	{
		if (!ItoSolo::IsHuman(Player))
			return EHazeNetworkActivation::DontActivate;
		return EHazeNetworkActivation::ActivateLocal;
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkDeactivation ShouldDeactivate() const
	{
		if (!ItoSolo::IsHuman(Player))
			return EHazeNetworkDeactivation::DeactivateLocal;
		return EHazeNetworkDeactivation::DontDeactivate;
	}

	float FlatDistance(FVector A, FVector B) const
	{
		return FVector(A.X - B.X, A.Y - B.Y, 0.f).Size();
	}

	bool IsStanding(AHazePlayerCharacter Character) const
	{
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Character);
		return Movement != nullptr && Movement.IsGrounded();
	}

	void AimAt(AHazePlayerCharacter Character, UHazeActivationPoint Point)
	{
		if (Aimed == Point && AimedBy == Character)
			return;
		Unaim();
		Character.SetPreActivatePoint(Point, this);
		Aimed = Point;
		AimedBy = Character;
		AimedAt = Time::GetGameTimeSeconds();
	}

	void Unaim()
	{
		if (AimedBy != nullptr)
			AimedBy.RemovePreActivatePoint(this);
		Aimed = nullptr;
		AimedBy = nullptr;
	}

	// The original pad use: aimed, then one press long enough to charge. True when a new press starts.
	bool UsePad(AHazePlayerCharacter Character, AMagnetBasePad Pad, bool bBoost)
	{
		const float Now = Time::GetGameTimeSeconds();
		Pad.ItoServe(Character, bBoost);
		AimAt(Character, Character.IsMay() ? Pad.MagneticCompMay : Pad.MagneticCompCody);
		if (Now - AimedAt < PadAimSettle || Now - PressedAt < PadPressEvery)
			return false;
		PressedAt = Now;
		ItoCompanionMove::Press(MoveOwner, ActionNames::PrimaryLevelAbility, PadPressTime);
		return true;
	}

	// The original grapple on one given point, pressed only while the character can take it.
	bool Grapple(AHazePlayerCharacter Character, USwingPointComponent Point)
	{
		const float Now = Time::GetGameTimeSeconds();
		USwingingComponent Swinging = USwingingComponent::Get(Character);
		FString Why;
		if (Swinging == nullptr || Now - GrappledAt < GrappleEvery || !ItoSwingAssist::CanTake(Character, Point, Why))
			return false;
		GrappledAt = Now;
		Swinging.ItoAssignedPoint = Point;
		Grappler = Swinging;
		ItoCompanionMove::Press(MoveOwner, n"SwingAttach", GrapplePress);
		return true;
	}

	void EndGrapple()
	{
		if (Grappler != nullptr)
			Grappler.ItoAssignedPoint = nullptr;
		Grappler = nullptr;
	}

	// The original swing jump, on a wide swing that carries the character toward Goal.
	bool SwingOff(AHazePlayerCharacter Character, FVector Goal, float HangsSince)
	{
		const float Now = Time::GetGameTimeSeconds();
		if (Now - HangsSince < HangFirst || Now - SwungOffAt < JumpEvery)
			return false;
		const FVector ToGoal = FVector(Goal.X - Character.ActorLocation.X, Goal.Y - Character.ActorLocation.Y, 0.f);
		const float Swung = USwingingComponent::Get(Character).GetSwingAnglePercentage();
		if (Swung < WideSwing && Now - HangsSince < WideSwingFor)
			return false;
		if (!ItoSwingAssist::JumpsWell(UHazeMovementComponent::Get(Character).Velocity, FVector::UpVector, ToGoal, Swung))
			return false;
		SwungOffAt = Now;
		ItoCompanionMove::Press(MoveOwner, ActionNames::SwingJump, 0.1f);
		return true;
	}

	void WalkTo(AHazePlayerCharacter Character, FVector Next, FVector Final, FString Purpose, float Arrive, float Left)
	{
		const float Now = Time::GetGameTimeSeconds();
		const bool bResumed = Now - WalkedAt > WalkPause;
		WalkedAt = Now;
		if (bResumed || Purpose != WalkPurpose || Left < BestLeft - Progress)
		{
			WalkPurpose = Purpose;
			BestLeft = Left;
			ProgressAt = Now;
		}
		if (Now - ProgressAt > PlaceAfter)
		{
			ProgressAt = Now;
			Place(Character, Final, Next, "no way " + Purpose);
			return;
		}
		ItoCompanionMove::MoveToward(MoveOwner, Purpose, Next, Left > SprintOver, Arrive, 1.f, Left);
		if (Now - ProgressAt < JumpAfter || Now - JumpedAt < JumpEvery)
			return;
		JumpedAt = Now;
		ItoCompanionMove::Jump(MoveOwner, false, "over what stops it on the way " + Purpose);
	}

	bool Place(AHazePlayerCharacter Character, FVector Spot, FVector Toward, FString Why)
	{
		const float Now = Time::GetGameTimeSeconds();
		if (Now - PlacedAt < PlaceRetry)
			return false;
		PlacedAt = Now;
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Player.OtherPlayer);
		FHitResult Floor;
		if (!System::LineTraceSingle(Spot + FVector::UpVector * 250.f, Spot - FVector::UpVector * 450.f, ETraceTypeQuery::Visibility, false, Ignore,
			EDrawDebugTrace::None, Floor, true) || !Floor.bBlockingHit || Floor.ImpactNormal.Z < ItoRecall::WalkableNormal)
		{
			ItoLog::Limited(MoveOwner + ":floor", 10.f, MoveOwner, "no floor at " + ItoLog::Location(Spot) + " (" + Why + ")");
			return false;
		}
		FString Refusal;
		if (!ItoAuthority::AllowsCompanionAt(MoveOwner, Floor.ImpactPoint, Refusal))
			return false;
		ItoCompanionMove::Release(MoveOwner, Why);
		const FVector Facing = Math::ConstrainVectorToPlane(Toward - Spot, FVector::UpVector).GetSafeNormal();
		Character.TeleportActor(Floor.ImpactPoint, Facing.Rotation());
		UHazeMovementComponent::Get(Character).StopMovement();
		Character.CleanupCurrentMovementTrail();
		Character.MeshOffsetComponent.ResetRotationWithTime(0.f);
		ItoLog::MarkTeleport(Character);
		const FString Recovery = ItoLog::PlayerName(Character) + " placed on " + ItoLog::Location(Floor.ImpactPoint) + ": " + Why;
		ItoAuthority::NoteRecovery(Recovery);
		ItoLog::Info(MoveOwner, Recovery);
		return true;
	}
}
