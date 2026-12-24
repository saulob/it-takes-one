import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import Cake.LevelSpecific.SnowGlobe.Magnetic.Magnets.MagnetGenericComponent;
import Cake.LevelSpecific.SnowGlobe.Magnetic.Magnets.MagneticPlayerComponent;
import Vino.LevelSpecific.Snowglobe.SnowGlobeMagnetRotatingComponent;
import Vino.LevelSpecific.Snowglobe.SnowGlobeMagnetSplineComponent;
import Vino.Movement.Components.MovementComponent;

enum EItoMagnetUse
{
	None,
	Ride,
	Passage,
	Launch,
	Climb,
	Gate,
	Pair
}

enum EItoMagnetRole
{
	None,
	Operator,
	Holding,
	Passenger,
	Boarding,
	Disembarking,
	WaitingAtOrigin,
	WaitingAtDestination
}

// A puzzle is open from Recognized until Complete, Abandoned or Restarted; in between a step can end or pause any number of times.
enum EItoMagnetPhase
{
	Idle,
	Recognized,
	Active,
	Interrupted,
	StepDone,
	Complete,
	Abandoned,
	Restarted
}

// Where one character is in the crossing: its bank, whether it rides, and the last ground it can be put back on.
struct FItoMagnetSide
{
	bool bRiding = false;
	bool bAcross = false;
	bool bBoardedAcross = false;
	bool bServed = false;
	bool bGrounded = false;
	bool bHasSafe = false;
	FVector Safe;
	AActor SafeFloor;
};

class UItoMagnetCoopState : UObjectTickable
{
	AActor Mechanism;
	AActor Platform;
	EItoMagnetUse Use = EItoMagnetUse::None;
	UMagnetGenericComponent Magnet;
	TArray<UMagnetGenericComponent> Magnets;
	USnowGlobeMagnetRotatingComponent Rotor;
	USnowGlobeMagnetSplineComponent Rail;
	FItoMagnetSide May;
	FItoMagnetSide Cody;
	FVector Bank;
	FVector Toward;
	float Travel = 0.f;
	bool bFarIsHigh = true;
	bool bAsked = false;
	bool bHasLanding = false;
	FVector Landing;
	USceneComponent RideComponent;
	FVector RideLocal;
	EItoMagnetRole Role = EItoMagnetRole::None;
	FString Reason = "";

	AHazePlayerCharacter WantedBy;
	UMagnetGenericComponent Wanted;
	float WantedAt = -100.f;

	AHazePlayerCharacter KeptBy;
	FString HoldEnd = "";
	float HoldEndAt = -100.f;

	EItoMagnetPhase Phase = EItoMagnetPhase::Idle;
	FString PhaseWhy = "";
	float PhaseAt = -100.f;

	AActor Gone;
	FVector GoneAt;
	float GoneReach = 0.f;

	FString Released = "";
	FString LastRecovery = "none";
};

namespace UItoMagnetCoopState
{
	UItoMagnetCoopState Get()
	{
		return Cast<UItoMagnetCoopState>(Game::GetSingleton(UItoMagnetCoopState::StaticClass()));
	}
};

// Two characters, one magnetic mechanism: who pushes, who rides, who has crossed. The force is always the original one, of a
// magnet the character really holds; this module only knows which polarity and which bank push the right way.
namespace ItoMagnetCoop
{
	const FString Family = "MagnetCoop";
	const float Fresh = 0.5f;
	const float CrossedShare = 0.6f;
	const float ReturnedShare = 0.25f;
	const float ArrivedShare = 0.85f;
	const float SettledShare = 0.6f;
	const float SettledSpeed = 0.04f;
	const float WeakPush = 0.15f;
	const float StrongPush = 0.6f;
	const float StatueHeight = 4600.f;
	const float LiftHeight = 2800.f;
	const float ShortestWay = 400.f;
	const float GateReach = 3000.f;
	const float GatePassed = 400.f;
	const float CoreReach = 7500.f;

	EItoMagnetUse UseOf(FString ClassName)
	{
		if (ClassName == "BP_SnowGlobe_Forest_LogSwing_C" || ClassName == "BP_SnowGlobe_Forest_MagnetCart_C" || ClassName == "BP_SnowGlobe_StatuePulley_C"
			|| ClassName == "BP_SnowGlobe_LiftPulley_C" || ClassName == "BP_SwingPulley_C")
			return EItoMagnetUse::Ride;
		if (ClassName == "BP_SnowGlobe_Forest_Door_C" || ClassName == "BP_SnowGlobe_Forest_FlipPlatform_C" || ClassName == "BP_SnowGlobe_Forest_FlipDoor_C"
			|| ClassName == "BP_SnowGlobe_Forest_Bridge_C" || ClassName == "BP_SnowGlobe_Forest_MagnetFlipper_C" || ClassName == "BP_SnowGlobe_Forest_LogRotate_C")
			return EItoMagnetUse::Passage;
		if (ClassName == "BP_SnowGlobeForestCatapult_C")
			return EItoMagnetUse::Launch;
		if (ClassName == "BP_SnowGlobe_Crane_C")
			return EItoMagnetUse::Climb;
		if (ClassName == "BP_SnowGlobe_GyroGate_C")
			return EItoMagnetUse::Gate;
		if (ClassName == "BP_FallingMountainHouse_C")
			return EItoMagnetUse::Pair;
		return EItoMagnetUse::None;
	}

	// The gyro core under the lake is full of air: one character works inside it, the other at the magnets in the water around it.
	bool InsideCore(bool bInWater, float FromCore)
	{
		return !bInWater && FromCore < CoreReach;
	}

	// How far past its gate a character is on the way to the core; the gate springs shut as soon as its magnet is free.
	float PastGate(FVector At, FVector Gate, FVector Core)
	{
		FVector Way = Core - Gate;
		Way.Z = 0.f;
		const FVector Offset = At - Gate;
		return Offset.DotProduct(Way.GetSafeNormal());
	}

	bool NeedsGate(float FromGate, float Past)
	{
		return FromGate < GateReach && Past < GatePassed;
	}

	EItoMagnetRole GateRole(bool bOperates, bool bHolds, bool bApart, bool bInside)
	{
		if (bOperates)
			return EItoMagnetRole::Operator;
		if (bHolds)
			return EItoMagnetRole::Holding;
		if (!bApart)
			return EItoMagnetRole::None;
		return bInside ? EItoMagnetRole::WaitingAtDestination : EItoMagnetRole::WaitingAtOrigin;
	}

	// Both characters have to cross; the lifts and the cave hooks carry one while the other stays at the magnet.
	bool CarriesBoth(FString ClassName)
	{
		return ClassName == "BP_SnowGlobe_Forest_LogSwing_C" || ClassName == "BP_SnowGlobe_Forest_MagnetCart_C";
	}

	// The lift floors are moved by a magnet cart that is another actor of the same level.
	FString PulleyOf(FString FloorName)
	{
		if (FloorName == "BP_SnowGlobe_HangingStatue_2")
			return "BP_SnowGlobe_StatuePulley_2";
		if (FloorName == "BP_SnowGlobe_LiftPlatform_2")
			return "BP_SnowGlobe_LiftPulley_2";
		return "";
	}

	FString FloorOf(FString PulleyName)
	{
		if (PulleyName == "BP_SnowGlobe_StatuePulley_2")
			return "BP_SnowGlobe_HangingStatue_2";
		if (PulleyName == "BP_SnowGlobe_LiftPulley_2")
			return "BP_SnowGlobe_LiftPlatform_2";
		return "";
	}

	float HeightOf(FString ClassName)
	{
		if (ClassName == "BP_SnowGlobe_StatuePulley_C")
			return StatueHeight;
		if (ClassName == "BP_SnowGlobe_LiftPulley_C")
			return LiftHeight;
		return 0.f;
	}

	// Share of the magnet's force along the mechanism's rising direction: opposite poles pull it to the player, equal ones push it away.
	float Push(bool bOpposite, float Along)
	{
		return bOpposite ? Along : -Along;
	}

	// The spring the push has to beat; a one-dimensional mechanism only reads the sign of the force.
	float NeededPush(float MagnetForce, float SpringForce, bool bConstantSpring, bool bOnlySign)
	{
		if (bOnlySign || !bConstantSpring || MagnetForce <= 0.f)
			return WeakPush;
		return FMath::Clamp(SpringForce / MagnetForce, WeakPush, StrongPush);
	}

	bool Useful(float Force, bool bGoalHigh, float Needed)
	{
		const float Toward = bGoalHigh ? Force : -Force;
		return Toward >= Needed;
	}

	bool Opposes(float Mine, float Theirs)
	{
		return Mine * Theirs < 0.f;
	}

	// 0 at the end the trip starts from (the rest position when it lies between the ends), 1 at the goal.
	float Progress(float Value, float Rest, float Goal, float Other)
	{
		const float Range = FMath::Abs(Goal - Other);
		if (Range < 0.01f)
			return 0.f;
		const bool bRestsAtGoal = FMath::Abs(Goal - Rest) < Range * 0.05f;
		const float Base = bRestsAtGoal ? Other : Rest;
		return FMath::Clamp((Value - Base) / (Goal - Base), 0.f, 1.f);
	}

	// At its end, or held still by the magnet just short of it; Speed is in shares of the whole way per second.
	bool Arrived(float Share, float Speed)
	{
		if (Share >= ArrivedShare)
			return true;
		return Share >= SettledShare && FMath::Abs(Speed) < SettledSpeed;
	}

	// Judged only on the ground off the platform. Between the two limits the character keeps its bank; a respawn puts it back.
	bool Across(bool bWas, float Along, float Travel)
	{
		if (Along >= Travel * CrossedShare)
			return true;
		if (Along < Travel * ReturnedShare)
			return false;
		return bWas;
	}

	// The end a character on this bank travels to.
	bool GoalIsHigh(bool bFarIsHigh, bool bAcross)
	{
		return bFarIsHigh != bAcross;
	}

	// The side the mechanism opens to: the longer way from its rest, or where it stands when both ways are as long.
	float OpenSign(float Value, float Rest, float Low, float High)
	{
		const float Up = High - Rest;
		const float Down = Rest - Low;
		if (Up > Down * 1.5f)
			return 1.f;
		if (Down > Up * 1.5f)
			return -1.f;
		if (FMath::Abs(Value - Rest) < 1.f)
			return 0.f;
		return Value > Rest ? 1.f : -1.f;
	}

	EItoMagnetRole RoleFor(bool bAuto, bool bRiding, bool bHumanRiding, bool bAtGoal, bool bHolds, bool bUseful, bool bBoard, bool bAcross, bool bHumanAcross)
	{
		if (bRiding && bAuto && (bAtGoal || bHumanRiding))
			return EItoMagnetRole::Disembarking;
		if (bRiding)
			return EItoMagnetRole::Passenger;
		if (bHumanRiding && bAuto && bUseful)
			return EItoMagnetRole::Operator;
		if (bHolds)
			return EItoMagnetRole::Holding;
		if (bBoard && bAuto && !bHumanRiding)
			return EItoMagnetRole::Boarding;
		if (bHumanRiding || bAcross != bHumanAcross)
			return bAcross ? EItoMagnetRole::WaitingAtDestination : EItoMagnetRole::WaitingAtOrigin;
		return EItoMagnetRole::None;
	}

	// Why a held magnet has done its work; empty while the mechanism still needs it. Time and distance never end it.
	FString HoldEndFor(EItoMagnetUse Use, bool bRequested, bool bRequestOver, bool bServed, bool bConflict, bool bTakenOver)
	{
		if (bRequested && bRequestOver)
			return "the operation the companion was asked for is over";
		if (Use == EItoMagnetUse::Ride && bServed)
			return "the passenger landed on the other side";
		if (Use == EItoMagnetUse::Launch && bServed)
			return "the catapult is cocked: letting go launches the passenger";
		if (Use == EItoMagnetUse::Gate && bServed)
			return "the human is through the gate";
		if (bConflict)
			return "its force would fight the human's magnet";
		if (Use == EItoMagnetUse::Passage && bTakenOver)
			return "the human holds the same mechanism from the other side";
		return "";
	}

	// A free magnet or an empty platform only interrupts a puzzle. It is over once the companion command freed the mechanism, the
	// human went on past it, or a mechanism that needs both magnets at once (Grace) got neither back.
	FString PauseEnd(bool bCalledOff, bool bGoneOn, float Paused, float Grace)
	{
		if (bCalledOff)
			return "the companion command let its magnet go";
		if (bGoneOn)
			return "the human went on past it";
		if (Grace > 0.f && Paused > Grace)
			return "both of its magnets stayed free";
		return "";
	}

	FString PhaseName(EItoMagnetPhase Phase)
	{
		if (Phase == EItoMagnetPhase::Recognized)
			return "recognized";
		if (Phase == EItoMagnetPhase::Active)
			return "active";
		if (Phase == EItoMagnetPhase::Interrupted)
			return "interrupted";
		if (Phase == EItoMagnetPhase::StepDone)
			return "step done";
		if (Phase == EItoMagnetPhase::Complete)
			return "complete";
		if (Phase == EItoMagnetPhase::Abandoned)
			return "abandoned";
		if (Phase == EItoMagnetPhase::Restarted)
			return "restarted";
		return "idle";
	}

	FString RoleName(EItoMagnetRole Role)
	{
		if (Role == EItoMagnetRole::Operator)
			return "operator";
		if (Role == EItoMagnetRole::Holding)
			return "holding the mechanism";
		if (Role == EItoMagnetRole::Passenger)
			return "passenger";
		if (Role == EItoMagnetRole::Boarding)
			return "boarding";
		if (Role == EItoMagnetRole::Disembarking)
			return "disembarking";
		if (Role == EItoMagnetRole::WaitingAtOrigin)
			return "waiting at the origin";
		if (Role == EItoMagnetRole::WaitingAtDestination)
			return "waiting at the destination";
		return "free";
	}

	FString UseName(EItoMagnetUse Use)
	{
		if (Use == EItoMagnetUse::Ride)
			return "transport";
		if (Use == EItoMagnetUse::Passage)
			return "passage";
		if (Use == EItoMagnetUse::Launch)
			return "catapult";
		if (Use == EItoMagnetUse::Climb)
			return "crane wall";
		if (Use == EItoMagnetUse::Gate)
			return "gyro gate";
		if (Use == EItoMagnetUse::Pair)
			return "double lock";
		return "none";
	}

	FString ActivityFor(EItoMagnetRole Role, EItoMagnetUse Use)
	{
		if (Role == EItoMagnetRole::Operator)
			return Use == EItoMagnetUse::Climb ? "Operating Crane" : "Operating Magnet";
		if (Role == EItoMagnetRole::Holding)
			return "Holding Magnet";
		if (Role == EItoMagnetRole::Passenger)
			return Use == EItoMagnetUse::Launch ? "Waiting for Launch" : "Riding Platform";
		if (Role == EItoMagnetRole::Boarding)
			return "Crossing: boarding";
		if (Role == EItoMagnetRole::Disembarking)
			return "Disembarking";
		if (Role == EItoMagnetRole::WaitingAtOrigin || Role == EItoMagnetRole::WaitingAtDestination)
			return "Waiting for Partner";
		return "";
	}

	FString ClassNameOf(AActor Actor)
	{
		return Actor != nullptr ? System::GetDisplayName(Actor.Class) : "";
	}

	AActor Sibling(AActor Actor, FString SiblingName)
	{
		if (Actor == nullptr || SiblingName.IsEmpty())
			return nullptr;
		const FString Path = System::GetPathName(Actor);
		const FString ActorName = Actor.Name.ToString();
		const FString Level = Path.LeftChop(ActorName.Len());
		return Cast<AActor>(FindObject(nullptr, Level + SiblingName));
	}

	// The mechanism that moves what the character stands on, through up to four attachments.
	AActor MechanismOf(AActor Floor)
	{
		AActor Actor = Floor;
		for (int Depth = 0; Actor != nullptr && Depth < 4; Depth++)
		{
			if (UseOf(ClassNameOf(Actor)) != EItoMagnetUse::None)
				return Actor;
			AActor Pulley = Sibling(Actor, PulleyOf(Actor.Name.ToString()));
			if (Pulley != nullptr)
				return Pulley;
			Actor = Actor.GetAttachParentActor();
		}
		return nullptr;
	}

	// The big wheel turns with the character on it but is no magnet of its own; it counts only as a floor to wait on.
	AActor CarrierOf(AActor Floor)
	{
		AActor Mechanism = MechanismOf(Floor);
		if (Mechanism != nullptr)
			return Mechanism;
		return ClassNameOf(Floor) == "BP_SnowGlobe_BigWheel_Wheel_C" ? Floor : nullptr;
	}

	bool IsOpen()
	{
		UItoMagnetCoopState State = UItoMagnetCoopState::Get();
		return State != nullptr && System::IsValid(State.Mechanism) && State.Use != EItoMagnetUse::None;
	}

	// The magnet the companion is asked to take through the original capability.
	UMagnetGenericComponent WantedMagnet(AHazePlayerCharacter Player)
	{
		UItoMagnetCoopState State = UItoMagnetCoopState::Get();
		if (State == nullptr || State.WantedBy != Player || !ItoSolo::IsCompanion(Player) || !System::IsValid(State.Wanted)
			|| Time::GetGameTimeSeconds() - State.WantedAt > Fresh || ItoAssist::ShouldLetGo(Player))
			return nullptr;
		return State.Wanted;
	}

	// Any puzzle module can ask for a magnet; the companion takes it through the original capability while the request is fresh.
	void Want(AHazePlayerCharacter Player, UMagnetGenericComponent Magnet)
	{
		UItoMagnetCoopState State = UItoMagnetCoopState::Get();
		if (State == nullptr)
			return;
		State.WantedBy = Player;
		State.Wanted = Magnet;
		State.WantedAt = Time::GetGameTimeSeconds();
	}

	// Inside the gyro core the companion falls onto its own side, however high above it the human swims.
	bool KeepsOwnSide()
	{
		UItoMagnetCoopState State = UItoMagnetCoopState::Get();
		return IsOpen() && State.Use == EItoMagnetUse::Gate && ItoAssist::SeparatedPuzzle() == State.Mechanism;
	}

	FString HoldEnded(AActor Mechanism)
	{
		UItoMagnetCoopState State = UItoMagnetCoopState::Get();
		if (State == nullptr || State.Mechanism != Mechanism || Time::GetGameTimeSeconds() - State.HoldEndAt > Fresh)
			return "";
		return State.HoldEnd;
	}

	void NoteKept(AHazePlayerCharacter Player, AActor Mechanism)
	{
		UItoMagnetCoopState State = UItoMagnetCoopState::Get();
		if (State != nullptr && State.Mechanism == Mechanism)
			State.KeptBy = Player;
	}

	// Control moved to the character that was holding: its magnet stays on until the human presses a button of its own.
	bool CarriesOver(AHazePlayerCharacter Player, AActor Mechanism)
	{
		UItoMagnetCoopState State = UItoMagnetCoopState::Get();
		if (State == nullptr || State.KeptBy != Player || State.Mechanism != Mechanism || !ItoSolo::IsSessionActive())
			return false;
		return HoldEnded(Mechanism).IsEmpty();
	}

	// ------------------------------------------------------------------ live mechanism

	bool Resolve(UItoMagnetCoopState State, AActor Mechanism)
	{
		State.Magnet = nullptr;
		State.Rotor = nullptr;
		State.Rail = RailOf(Mechanism);
		TArray<USnowGlobeMagnetRotatingComponent> Rotors;
		Mechanism.GetComponentsByClass(Rotors);
		for (USnowGlobeMagnetRotatingComponent Rotor : Rotors)
		{
			if (Rotor.InfluenceMagnets.Num() > 0 && (State.Rotor == nullptr || Rotor.MagnetForce > State.Rotor.MagnetForce))
				State.Rotor = Rotor;
		}
		if (State.Rail != nullptr)
			State.Rotor = nullptr;
		State.Magnets.Empty();
		if (State.Rail != nullptr && State.Rail.InfluenceMagnets.Num() > 0)
			State.Magnets = State.Rail.InfluenceMagnets;
		else if (State.Rotor != nullptr)
			State.Magnets = State.Rotor.InfluenceMagnets;
		else if (UMagnetGenericComponent::Get(Mechanism) != nullptr)
			State.Magnets.Add(UMagnetGenericComponent::Get(Mechanism));
		if (State.Magnets.Num() > 0)
			State.Magnet = State.Magnets[0];
		return State.Magnet != nullptr;
	}

	UMagnetGenericComponent HeldBy(UItoMagnetCoopState State, AHazePlayerCharacter Player)
	{
		for (UMagnetGenericComponent Held : State.Magnets)
		{
			if (Held != nullptr && Held.IsInfluencedBy(Player))
				return Held;
		}
		return nullptr;
	}

	// A gate with one lever per color: the magnet the character holds, else the one its pole works best toward Open (0: the nearest).
	UMagnetGenericComponent MagnetFor(UItoMagnetCoopState State, AHazePlayerCharacter Player, float Open)
	{
		UMagnetGenericComponent Held = HeldBy(State, Player);
		if (Held != nullptr || State.Magnets.Num() < 2)
			return Held != nullptr ? Held : State.Magnet;
		UMagnetGenericComponent Before = State.Magnet;
		UMagnetGenericComponent Best = State.Magnet;
		float BestScore = 0.f;
		bool bFound = false;
		for (UMagnetGenericComponent Candidate : State.Magnets)
		{
			if (!Accepts(Candidate, Player))
				continue;
			State.Magnet = Candidate;
			const float Score = Open != 0.f ? PushOf(State, Player) * Open : -Candidate.WorldLocation.Distance(Player.ActorLocation);
			if (bFound && Score <= BestScore)
				continue;
			bFound = true;
			Best = Candidate;
			BestScore = Score;
		}
		State.Magnet = Before;
		return Best;
	}

	// The magnet of a double lock that only this character can take.
	UMagnetGenericComponent OwnMagnet(AActor Mechanism, AHazePlayerCharacter Player)
	{
		TArray<UMagnetGenericComponent> Magnets;
		Mechanism.GetComponentsByClass(Magnets);
		const EHazeActivationPointActivatorType Wanted = Player.IsMay() ? EHazeActivationPointActivatorType::May : EHazeActivationPointActivatorType::Cody;
		for (UMagnetGenericComponent Magnet : Magnets)
		{
			if (Magnet.ValidationType == Wanted)
				return Magnet;
		}
		return nullptr;
	}

	USnowGlobeMagnetSplineComponent RailOf(AActor Mechanism)
	{
		USnowGlobeMagnetSplineComponent Rail = USnowGlobeMagnetSplineComponent::Get(Mechanism);
		return Rail != nullptr && Rail.SplineComp != nullptr && Rail.InfluenceMagnets.Num() > 0 ? Rail : nullptr;
	}

	float Value(UItoMagnetCoopState State)
	{
		if (State.Rail != nullptr)
			return State.Rail.Distance.Value;
		return State.Rotor != nullptr ? State.Rotor.Rotation.Value : 0.f;
	}

	float Velocity(UItoMagnetCoopState State)
	{
		if (State.Rail != nullptr)
			return State.Rail.Distance.Velocity;
		return State.Rotor != nullptr ? State.Rotor.Rotation.Velocity : 0.f;
	}

	float Rest(UItoMagnetCoopState State)
	{
		if (State.Rail != nullptr)
			return State.Rail.SpringDistance;
		return State.Rotor != nullptr ? State.Rotor.TargetRotation : 0.f;
	}

	float EndValue(UItoMagnetCoopState State, bool bHigh)
	{
		if (State.Rail != nullptr)
			return bHigh ? State.Rail.Distance.UpperBound : State.Rail.Distance.LowerBound;
		if (State.Rotor == nullptr)
			return 0.f;
		return bHigh ? State.Rotor.Rotation.UpperBound : State.Rotor.Rotation.LowerBound;
	}

	FVector RotorAxis(USnowGlobeMagnetRotatingComponent Rotor)
	{
		FVector Axis = Rotor.WorldTransform.TransformVector(Rotor.LocalRotationAxis);
		Axis.Normalize();
		return Axis;
	}

	FVector RotorArm(UItoMagnetCoopState State)
	{
		const FVector Arm = State.Magnet.WorldLocation - State.Rotor.WorldLocation;
		return Arm.ConstrainToPlane(RotorAxis(State.Rotor));
	}

	// The way the magnet moves while the mechanism's value rises.
	FVector Motion(UItoMagnetCoopState State)
	{
		if (State.Rail != nullptr)
			return State.Rail.ForwardVector;
		if (State.Rotor == nullptr)
			return FVector::ZeroVector;
		const FVector Axis = RotorAxis(State.Rotor);
		return Axis.CrossProduct(RotorArm(State)).GetSafeNormal();
	}

	// Where the platform is at one end of its way.
	FVector EndLocation(UItoMagnetCoopState State, bool bHigh)
	{
		const float Height = HeightOf(ClassNameOf(State.Mechanism));
		if (Height > 0.f && State.Platform != nullptr)
			return State.Platform.ActorLocation + FVector::UpVector * (bHigh ? Height : 0.f);
		if (State.Rail != nullptr)
			return State.Rail.SplineComp.GetLocationAtDistanceAlongSpline(EndValue(State, bHigh), ESplineCoordinateSpace::World);
		if (State.Rotor == nullptr)
			return State.Mechanism.ActorLocation;
		const FVector Arm = RotorArm(State);
		return State.Rotor.WorldLocation + Arm.RotateAngleAxis(EndValue(State, bHigh) - Value(State), RotorAxis(State.Rotor));
	}

	void SetBanks(UItoMagnetCoopState State, FVector Bank)
	{
		const FVector Low = EndLocation(State, false);
		const FVector High = EndLocation(State, true);
		State.Bank = Bank;
		State.bFarIsHigh = High.Distance(Bank) > Low.Distance(Bank);
		const FVector Far = State.bFarIsHigh ? High : Low;
		const bool bLift = HeightOf(ClassNameOf(State.Mechanism)) > 0.f;
		FVector Way = Far - Bank;
		if (bLift)
			Way = FVector(0.f, 0.f, Way.Z);
		else
			Way.Z = 0.f;
		State.Travel = FMath::Max(Way.Size(), ShortestWay);
		State.Toward = Way.GetSafeNormal();
	}

	float PushOf(UItoMagnetCoopState State, AHazePlayerCharacter Player)
	{
		return State.Magnet != nullptr ? PushAt(State, Player, State.Magnet.WorldLocation) : 0.f;
	}

	// The same push once the mechanism has carried its magnet to MagnetAt.
	float PushAt(UItoMagnetCoopState State, AHazePlayerCharacter Player, FVector MagnetAt)
	{
		UMagneticPlayerComponent Mine = UMagneticPlayerComponent::Get(Player);
		if (Mine == nullptr)
			return 0.f;
		const FVector Offset = Mine.WorldLocation - MagnetAt;
		const FVector ToPlayer = Offset.GetSafeNormal();
		return Push(State.Magnet.HasOppositePolarity(Mine), ToPlayer.DotProduct(Motion(State)));
	}

	float Needed(UItoMagnetCoopState State)
	{
		if (State.Rail != nullptr)
			return NeededPush(State.Rail.MagnetForce, State.Rail.SpringForce, State.Rail.SpringType == ESnowGlobeMagnetRotatingSpringType::Constant,
				State.Rail.ForceType == ESnowGlobeMagnetForceType::OneDimensional);
		if (State.Rotor == nullptr)
			return 0.f;
		return NeededPush(State.Rotor.MagnetForce, State.Rotor.SpringForce, State.Rotor.SpringType == ESnowGlobeMagnetRotatingSpringType::Constant,
			State.Rotor.ForceType == ESnowGlobeMagnetForceType::OneDimensional);
	}

	bool Reaches(UMagnetGenericComponent Candidate, AHazePlayerCharacter Player)
	{
		UMagneticPlayerComponent Mine = UMagneticPlayerComponent::Get(Player);
		return Mine != nullptr && Candidate != nullptr && !Candidate.bIsDisabled && !Candidate.DisabledForObjects.Contains(Player)
			&& Mine.WorldLocation.Distance(Candidate.WorldLocation) < Candidate.GetDistance(EHazeActivationPointDistanceType::Selectable);
	}

	bool InRange(UItoMagnetCoopState State, AHazePlayerCharacter Player)
	{
		return Reaches(State.Magnet, Player);
	}

	bool Accepts(UMagnetGenericComponent Candidate, AHazePlayerCharacter Player)
	{
		if (Candidate == nullptr)
			return false;
		if (Candidate.ValidationType == EHazeActivationPointActivatorType::May)
			return Player.IsMay();
		if (Candidate.ValidationType == EHazeActivationPointActivatorType::Cody)
			return Player.IsCody();
		return Candidate.ValidationType != EHazeActivationPointActivatorType::None;
	}

	bool Serves(UItoMagnetCoopState State, AHazePlayerCharacter Player)
	{
		return Accepts(State.Magnet, Player);
	}

	float ShareTo(UItoMagnetCoopState State, bool bHigh)
	{
		return Progress(Value(State), Rest(State), EndValue(State, bHigh), EndValue(State, !bHigh));
	}

	float ShareSpeed(UItoMagnetCoopState State)
	{
		const float Range = FMath::Abs(EndValue(State, true) - EndValue(State, false));
		return Range > 0.01f ? Velocity(State) / Range : 0.f;
	}

	FString PolarityName(AHazePlayerCharacter Player)
	{
		return Player.IsMay() ? "May blue" : "Cody red";
	}

	FString DescribeSide(FString Who, FItoMagnetSide Side)
	{
		return Who + (Side.bRiding ? " riding" : (Side.bAcross ? " across" : " at the origin")) + (Side.bServed ? " (landed)" : "");
	}

	FString Describe()
	{
		UItoMagnetCoopState State = UItoMagnetCoopState::Get();
		if (State == nullptr)
			return "none";
		const FString Last = (IsOpen() ? "; phase " : "; last puzzle ended ") + PhaseName(State.Phase) + (State.PhaseWhy.IsEmpty() ? "" : " (" + State.PhaseWhy + ")") + "; last release: "
			+ (State.Released.IsEmpty() ? "none" : State.Released) + "; last recovery: " + State.LastRecovery;
		if (!IsOpen() || State.Magnet == nullptr)
			return "idle" + Last;
		AHazePlayerCharacter Human = ItoSolo::GetHuman();
		FString Text = UseName(State.Use) + " " + ItoLog::Describe(State.Mechanism) + "; companion " + RoleName(State.Role) + ": " + State.Reason;
		Text += "; " + DescribeSide("May", State.May) + ", " + DescribeSide("Cody", State.Cody);
		Text += "; magnet " + (State.Magnet.Polarity == EMagnetPolarity::Plus_Red ? "red" : "blue") + " (of " + State.Magnets.Num() + "), held by May "
			+ ItoLog::YesNo(HeldBy(State, Game::GetMay()) != nullptr) + ", by Cody " + ItoLog::YesNo(HeldBy(State, Game::GetCody()) != nullptr);
		Text += "; position " + int(Value(State)) + " of " + int(EndValue(State, false)) + ".." + int(EndValue(State, true)) + ", speed " + int(Velocity(State))
			+ ", to the far side " + int(ShareTo(State, State.bFarIsHigh) * 100.f) + "%";
		if (Human != nullptr)
			Text += "; push May " + int(PushOf(State, Game::GetMay()) * 100.f) + "%, Cody " + int(PushOf(State, Game::GetCody()) * 100.f) + "%, needed "
				+ int(Needed(State) * 100.f) + "%";
		return Text + "; ends when " + Completion(State) + Last;
	}

	FString Completion(UItoMagnetCoopState State)
	{
		if (State.Use == EItoMagnetUse::Launch)
			return "the launched character lands";
		if (State.Use == EItoMagnetUse::Climb)
			return "the crane's own bell chimes";
		if (State.Use == EItoMagnetUse::Passage)
			return "the human takes it from the other side or the magnet is called off";
		if (State.Use == EItoMagnetUse::Gate)
			return "Cody ground-pounds the core's button";
		if (State.Use == EItoMagnetUse::Pair)
			return "both magnets are held until the lock breaks";
		return CarriesBoth(ClassNameOf(State.Mechanism)) ? "both characters stand on the far side" : "the passenger stands on the far side";
	}
}
