import ItTakesOne.ItoCoop;
import ItTakesOne.ItoCoopTask;
import Cake.LevelSpecific.SnowGlobe.Magnetic.PlayerAttraction.MagneticPlayerAttractionComponent;
import Vino.Movement.Components.MovementComponent;
import Vino.Checkpoints.Checkpoint;
import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoMagnetCoop;
import ItTakesOne.ItoIceMeet;
import ItTakesOne.ItoWindWalk;

class UItoSnowGlobeState : UObjectTickable
{
	AActor CodyMagnet;
	AActor MayMagnet;
	ACheckpoint Cave;
	float NextProbe = 0.f;
	float LastProbe = -100.f;
	FVector Shelf;
	FVector Bank;
	AHazePlayerCharacter Anchor;
	bool bCrossing = false;
	float FoundAt = -100.f;
	float FoundSince = 0.f;
};

namespace UItoSnowGlobeState
{
	UItoSnowGlobeState Get()
	{
		return Cast<UItoSnowGlobeState>(Game::GetSingleton(UItoSnowGlobeState::StaticClass()));
	}
};

// Magnet Hold-on-switch: a generic magnet (crane, wheel, gyro, wrench, counterweight) the character held when control moved
// to the other character stays held without input, until the companion command lets it go.
namespace ItoSnowGlobe
{
	void NoteMagnet(AHazePlayerCharacter Player, AActor Mechanism)
	{
		UItoSnowGlobeState State = UItoSnowGlobeState::Get();
		if (State == nullptr || Player == nullptr)
			return;
		if (Player.IsCody())
			State.CodyMagnet = Mechanism;
		else
			State.MayMagnet = Mechanism;
	}

	// Asked only while the magnet capability is active without input: the companion held it when it was the human, or was asked to
	// take it; a human keeps the one its character was holding as the companion.
	bool KeepsMagnet(AHazePlayerCharacter Player, AActor Mechanism)
	{
		if (Mechanism == nullptr || ItoAssist::ShouldLetGo(Player))
			return false;
		if (!ItoSolo::IsCompanion(Player))
			return ItoMagnetCoop::CarriesOver(Player, Mechanism);
		if (!ItoSolo::ShouldAdapt(Mechanism, "MagnetHold"))
			return false;
		const FString Ended = ItoMagnetCoop::HoldEnded(Mechanism);
		if (!Ended.IsEmpty())
		{
			ItoLog::Info("Hold", ItoLog::PlayerName(Player) + " lets go of " + ItoLog::Describe(Mechanism) + ": " + Ended);
			return false;
		}
		ItoMagnetCoop::NoteKept(Player, Mechanism);
		ItoAssist::ReportMechanism(Mechanism, "MagnetHold", "MagnetHold", "the companion keeps the magnet it held when control moved to the other character");
		ItoLog::Limited("magnethold:" + ItoLog::PlayerName(Player), 30.f, "Hold", ItoLog::PlayerName(Player) + " keeps its magnet on " + ItoLog::Describe(Mechanism));
		return true;
	}

	// The mechanism whose magnet either character has on now.
	AActor MagnetOf(AHazePlayerCharacter Player)
	{
		UItoSnowGlobeState State = UItoSnowGlobeState::Get();
		if (State == nullptr || Player == nullptr)
			return nullptr;
		AActor Magnet = Player.IsCody() ? State.CodyMagnet : State.MayMagnet;
		if (!System::IsValid(Magnet) || Magnet.IsActorBeingDestroyed())
			return nullptr;
		return Magnet;
	}

	UMagnetGenericComponent WantedMagnet(AHazePlayerCharacter Player)
	{
		return ItoMagnetCoop::WantedMagnet(Player);
	}

	// For ItoControl::HeldMechanism: the magnet a companion keeps holding, so follow and recall leave it there.
	UObject HeldMagnet(AHazePlayerCharacter Player)
	{
		if (!ItoSolo::IsCompanion(Player))
			return nullptr;
		return MagnetOf(Player);
	}

	bool ClearGap(AHazePlayerCharacter Human, FVector Destination, TArray<AActor> Ignore)
	{
		FHitResult Hit;
		const FVector Up = FVector::UpVector;
		const FVector Mid = (Destination + Human.ActorLocation) * 0.5f;
		if (System::LineTraceSingle(Mid + Up * 120.f, Mid - Up * 450.f, ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Hit, true))
			return false;
		return !System::LineTraceSingle(Human.ActorCenterLocation, Destination + Up * 100.f, ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Hit, true);
	}

	bool FindShelf(AHazePlayerCharacter Human, float Reach, FVector& Out)
	{
		TArray<AActor> Ignore;
		Ignore.Add(Human);
		Ignore.Add(Human.OtherPlayer);
		const FVector Forward = Human.GetViewRotation().Vector().GetSafeNormal2D();
		for (int Index = 0; Index < 9; ++Index)
		{
			const float Angle = Index < 3 ? 0.f : (Index < 6 ? 18.f : -18.f);
			const FVector Ray = Forward.RotateAngleAxis(Angle, FVector::UpVector);
			const FVector Test = Human.ActorLocation + Ray * (Reach - 150.f - float(Index % 3) * 480.f);
			FHitResult Ground;
			if (!System::LineTraceSingle(Test + FVector::UpVector * 750.f, Test - FVector::UpVector * 700.f,
				ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Ground, true) || !Ground.bBlockingHit
				|| Ground.Actor == nullptr || Ground.ImpactNormal.Z < 0.8f || Ground.ImpactPoint.Distance(Human.ActorLocation) >= Reach)
				continue;
			const FString Path = System::GetPathName(Ground.Actor);
			if (Path.Contains("Death") || Path.Contains("Kill") || Path.Contains("Water") || !ClearGap(Human, Ground.ImpactPoint, Ignore))
				continue;
			Out = Ground.ImpactPoint;
			return true;
		}
		return false;
	}

	// The companion crosses by the pads itself; a human who keeps looking across without it gets it placed there.
	const float AnchorPatience = 6.f;
	const float CrossedWithin = 1500.f;
	const float LandsWithin = 5.f;

	FString AttractionOf(AHazePlayerCharacter Launcher)
	{
		UMagneticPlayerAttractionComponent Magnet = Launcher != nullptr ? UMagneticPlayerAttractionComponent::Get(Launcher.OtherPlayer) : nullptr;
		if (Magnet == nullptr)
			return "none";
		switch (Magnet.AttractionState)
		{
			case EMagneticPlayerAttractionState::Inactive: return "none";
			case EMagneticPlayerAttractionState::Charging: return "charging";
			case EMagneticPlayerAttractionState::Launching: return "flying";
			case EMagneticPlayerAttractionState::Perching: return "on the partner";
			case EMagneticPlayerAttractionState::LeavingPerch: return "jumping off";
		}
		return "met in the air";
	}

	// What the anchor waits for next; the launch is over only after the landing.
	FString AnchorStage(bool bCharging, bool bPerched)
	{
		ItoAssist::NoteActivity(bCharging ? "Preparing Attraction" : "Magnetic Launch");
		if (bPerched)
			return "the human to let go";
		return bCharging ? "the human's charge" : "the human's flight";
	}

	// A launch counts once the human stands by its anchor, after a start too far away to be there already.
	bool Crossed(FVector Start, FVector Landed, FVector Anchor)
	{
		return Start.Distance(Anchor) > CrossedWithin && Landed.Distance(Anchor) <= CrossedWithin;
	}

	void ProbeGap(AHazePlayerCharacter Human)
	{
		if (!ItoSolo::IsHuman(Human) || !ItoCoopTask::Ready(Human) || !ItoCoopTask::Ready(Human.OtherPlayer))
			return;
		AHazePlayerCharacter Other = Human.OtherPlayer;
		const EItoIceSide Ledge = ItoIceMeet::LedgeAt(Human.ActorLocation);
		if (Ledge != EItoIceSide::None || ItoIceMeet::CarriesRider(Other) || ItoWindWalk::CarriesRider(Other))
			return;
		UItoSnowGlobeState State = UItoSnowGlobeState::Get();
		if (State == nullptr || HeldMagnet(Other) != nullptr || !ItoCoop::CanDrive(Other, Other, "MagnetAnchor")
			|| (ItoAssist::IsBusy() && !ItoCoopTask::IsActive(Other)))
			return;
		const float Now = Time::GetGameTimeSeconds();
		if (State.Anchor != Other || Now < State.LastProbe)
		{
			State.Anchor = Other;
			State.bCrossing = false;
			State.NextProbe = Now;
		}
		if (Now < State.NextProbe)
			return;
		State.NextProbe = Now + 0.2f;
		State.LastProbe = Now;
		UMagneticPlayerAttractionComponent Magnet = UMagneticPlayerAttractionComponent::Get(Other);
		if (Magnet == nullptr || Magnet.bIsDisabled || Magnet.DisabledForObjects.Contains(Human)
			|| Magnet.AttractionState != EMagneticPlayerAttractionState::Inactive || Other.GetAttachParentActor() != nullptr)
			return;
		if (!System::IsValid(State.Cave))
		{
			TArray<AActor> Points;
			Gameplay::GetAllActorsOfClass(ACheckpoint::StaticClass(), Points);
			for (AActor Found : Points)
			{
				ACheckpoint Point = Cast<ACheckpoint>(Found);
				if (System::GetPathName(Point).Contains("SnowGlobe_Mountain_PlayerAttraction_BP") && System::GetPathName(Point).Contains(".Checkpoint_PlayerAttractionCave"))
				{
					State.Cave = Point;
					break;
				}
			}
			if (State.Cave == nullptr)
			{
				State.NextProbe = Now + 2.f;
				return;
			}
		}
		UHazeMovementComponent Move = UHazeMovementComponent::Get(Human);
		if (Move == nullptr || !Move.IsGrounded() || Human.ActorLocation.Distance(State.Cave.ActorLocation) > 23000.f)
			return;
		const float Reach = Magnet.GetDistance(EHazeActivationPointDistanceType::Selectable);
		const FVector ToShelf = State.Shelf - Human.ActorLocation;
		if (State.bCrossing && (Human.ActorLocation.Distance(State.Bank) > 850.f || Human.ActorLocation.Distance(State.Shelf) >= Reach
			|| Human.GetViewRotation().Vector().DotProduct(ToShelf.GetSafeNormal()) < 0.35f))
			State.bCrossing = false;
		if (!State.bCrossing)
		{
			FVector Goal;
			if (!FindShelf(Human, Reach, Goal))
				return;
			if (Now - State.FoundAt > 1.f)
				State.FoundSince = Now;
			State.FoundAt = Now;
			if (Now - State.FoundSince < AnchorPatience)
				return;
			State.Bank = Human.ActorLocation;
			State.Shelf = Goal;
			State.bCrossing = true;
		}
		ItoCoopTask::Post(Other, "MagnetAnchor", "crosses the gap by attraction", "anchors the opposite bank",
			"single launch and perch", State.Shelf, 100.f, true, 55);
	}
}
