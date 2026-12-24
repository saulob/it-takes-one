import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoVehicles;
import ItTakesOne.ItoVehicleAssist;
import Cake.LevelSpecific.Tree.BeetleRiding.TreeBeetleRidingBeetle;
import Cake.LevelSpecific.Tree.BeetleRiding.TreeBeetleRidingComponent;
import Cake.LevelSpecific.Tree.BeetleRiding.TreeBeetleRidingObstacle;
import Cake.LevelSpecific.Tree.Boat.TreeWaterLarva;
import Cake.LevelSpecific.SnowGlobe.Snowfolk.ConnectedHeightSplineComponent;

namespace ItoBeetleDrive
{
	const float LookAhead = 4000.f;
	const float ObstacleHalfWidth = 650.f;
	const float SideStep = 950.f;
	const float EdgeMargin = 0.8f;
	const float OffsetFullInput = 500.f;
	const float MinJumpLead = 250.f;
	// TreeBeetleRidingBeetle: ForwardForce 3000 against drag 1, so cruising speed ~3000; the lead is ~0.12 s of it.
	const float JumpLeadSeconds = 0.12f;

	bool CanDrive(AHazePlayerCharacter Player, ATreeBeetleRidingBeetle& OutBeetle)
	{
		if (!ItoSolo::IsCompanion(Player) || !ItoConfig::IsOn(ItoConfig::AutoCompanion) || Game::IsInLoadingScreen() || Player.bIsControlledByCutscene)
			return false;
		AActor Vehicle;
		if (ItoVehicles::Seat(Player, Vehicle) != ItoVehicles::Driver)
			return false;
		OutBeetle = Cast<ATreeBeetleRidingBeetle>(Vehicle);
		return OutBeetle != nullptr && OutBeetle.bIsRunning && !OutBeetle.bIsDead && OutBeetle.bCanBeControlled;
	}
}

// On the companion Cody when the human May rides the beetle as its gunner: steers with the beetle's own Turn and jumps
// with its own Jump, as the original turn and jump capabilities do from the stick and the jump button. The beetle keeps
// running on its spline: gaps are read from the next connected spline, obstacles and larvae from the lane ahead.
class UItoBeetleDriveCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::AfterGamePlay;
	default TickGroupOrder = 10;

	AHazePlayerCharacter Player;
	ATreeBeetleRidingBeetle Beetle;
	float ScanAt = -100.f;
	TArray<AActor> Hazards;
	UConnectedHeightSplineComponent JumpedFrom;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkActivation ShouldActivate() const
	{
		ATreeBeetleRidingBeetle Found;
		if (!ItoBeetleDrive::CanDrive(Player, Found))
			return EHazeNetworkActivation::DontActivate;
		return EHazeNetworkActivation::ActivateLocal;
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkDeactivation ShouldDeactivate() const
	{
		ATreeBeetleRidingBeetle Found;
		if (!ItoBeetleDrive::CanDrive(Player, Found))
			return EHazeNetworkDeactivation::DeactivateLocal;
		return EHazeNetworkDeactivation::DontDeactivate;
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		ItoBeetleDrive::CanDrive(Player, Beetle);
		JumpedFrom = nullptr;
		ItoLog::Info("Beetle", ItoLog::PlayerName(Player) + " drives " + ItoLog::Describe(Beetle) + " automatically (steering, gap jumps, obstacle avoidance)");
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		if (Beetle != nullptr)
			Beetle.Turn(FVector::ZeroVector);
		ItoVehicleAssist::Set(ItoVehicleAssist::Autopilot, "beetle driver off");
		ItoLog::Info("Beetle", "automatic beetle driving stopped for " + ItoLog::PlayerName(Player));
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UConnectedHeightSplineFollowerComponent Follower = Beetle.SplineFollowerComponent;
		UConnectedHeightSplineComponent Spline = Follower.Spline;
		if (Spline == nullptr)
		{
			ItoVehicleAssist::Fail("beetle driver: the beetle has no spline");
			return;
		}
		if (Time::GetRealTimeSeconds() - ScanAt > 0.5f)
		{
			ScanAt = Time::GetRealTimeSeconds();
			FindHazards();
		}
		JumpGaps(Follower, Spline);
		const FTransform Lane = Follower.GetSplineTransform(false);
		const float HalfWidth = FMath::Max(Lane.Scale3D.Y * Spline.BaseWidth * ItoBeetleDrive::EdgeMargin, 1.f);
		const float Target = FMath::Clamp(AvoidOffset(Lane, Follower.Offset), -HalfWidth, HalfWidth);
		const float Input = FMath::Clamp((Target - Follower.Offset) / ItoBeetleDrive::OffsetFullInput, -1.f, 1.f);
		Beetle.Turn(FVector(Input, 0.f, 0.f));
		ItoVehicleAssist::Set(ItoVehicleAssist::Autopilot, "beetle driver on, lane offset " + int(Follower.Offset / 100.f) * 100 + " -> " + int(Target / 100.f) * 100
			+ (Spline.bIsGap ? ", over a gap" : ""));
	}

	void FindHazards()
	{
		Hazards.Empty();
		TArray<AActor> Found;
		Gameplay::GetAllActorsOfClass(ATreeBeetleRidingObstacle::StaticClass(), Found);
		for (AActor Actor : Found)
			Hazards.Add(Actor);
		Found.Empty();
		Gameplay::GetAllActorsOfClass(ATreeWaterLarva::StaticClass(), Found);
		for (AActor Actor : Found)
			Hazards.Add(Actor);
	}

	// The nearest hazard in the lane ahead decides the side: around it on the side with more room.
	float AvoidOffset(FTransform Lane, float Offset)
	{
		float Nearest = ItoBeetleDrive::LookAhead;
		float Target = 0.f;
		AActor Avoided;
		for (AActor Hazard : Hazards)
		{
			if (Hazard == nullptr || Hazard.IsActorBeingDestroyed())
				continue;
			AHazeActor HazeHazard = Cast<AHazeActor>(Hazard);
			if (HazeHazard != nullptr && HazeHazard.IsActorDisabled())
				continue;
			const FVector Local = Lane.InverseTransformPositionNoScale(Hazard.ActorLocation);
			const float Ahead = Beetle.SplineFollowerComponent.bForwardDirection ? Local.X : -Local.X;
			if (Ahead <= 0.f || Ahead >= Nearest || FMath::Abs(Local.Y - Offset) > ItoBeetleDrive::ObstacleHalfWidth)
				continue;
			Nearest = Ahead;
			Avoided = Hazard;
			Target = Local.Y >= Offset ? Local.Y - ItoBeetleDrive::SideStep : Local.Y + ItoBeetleDrive::SideStep;
		}
		if (Avoided != nullptr)
			ItoVehicleAssist::Set(ItoVehicleAssist::Obstacle, ItoLog::Describe(Avoided) + " " + int(Nearest / 250.f) * 250 + " uu ahead, steering "
				+ (Target > Offset ? "right" : "left"));
		else
			ItoVehicleAssist::Set(ItoVehicleAssist::Obstacle, "lane clear");
		return Avoided != nullptr ? Target : 0.f;
	}

	// A gap without auto jump has to be jumped before its edge; a late entry still has the beetle's coyote time.
	void JumpGaps(UConnectedHeightSplineFollowerComponent Follower, UConnectedHeightSplineComponent Spline)
	{
		if (Beetle.bIsJumping || (!Follower.bIsGrounded && Beetle.CoyoteTimer <= 0.f))
			return;
		FString Why = "";
		if (Spline.bIsGap && !Spline.bAutoJump && Spline != JumpedFrom)
			Why = "late gap entry, within the coyote time";
		else if (!Spline.bIsGap)
		{
			const float Remaining = Follower.bForwardDirection ? Spline.SplineLength - Follower.DistanceOnSpline : Follower.DistanceOnSpline;
			float NextOffset = Follower.Offset;
			UConnectedHeightSplineComponent Next = Spline.GetNextSpline(NextOffset, Follower.bForwardDirection);
			const float Lead = FMath::Max(ItoBeetleDrive::MinJumpLead, Beetle.Velocity.X * ItoBeetleDrive::JumpLeadSeconds);
			if (Next != nullptr && Next.bIsGap && !Next.bAutoJump && Remaining < Lead)
				Why = "gap in " + int(Remaining) + " uu";
		}
		if (Why.IsEmpty())
			return;
		JumpedFrom = Spline;
		Beetle.Jump();
		ItoVehicleAssist::Count("jump");
		ItoVehicleAssist::Set(ItoVehicleAssist::Attack, "beetle jump: " + Why);
		ItoLog::Limited("beetle:jump", 1.f, "Beetle", ItoLog::PlayerName(Player) + " jumps the beetle: " + Why);
	}
}
