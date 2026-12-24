import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoStation;
import ItTakesOne.ItoMechanisms;
import Vino.Movement.Capabilities.WallSlide.CharacterWallSlideComponent;
import Vino.Movement.Components.WallSlideCallbackComponent;
import Vino.Movement.Components.MovementComponent;

class UItoClockGateState : UObjectTickable
{
	AActor Gate;
	TArray<AActor> Walls;
	float ResolvedAt = -100.f;
	AActor OpenedGate;
	bool bEngaged = false;
	int HumanSide = -1;
	bool bHumanSliding = false;
	AHazePlayerCharacter MirrorPlayer;
	AActor MirrorWall;
	AActor DrivenWall;
	float HoppedAt = -100.f;
	int Mirrors = 0;
	int Milestone = 0;
	FString Released = "";
};

namespace UItoClockGateState
{
	UItoClockGateState Get()
	{
		return Cast<UItoClockGateState>(Game::GetSingleton(UItoClockGateState::StaticClass()));
	}
};

// The courtyard clock tower gate (BP_ClocktowerGate): each side's lock rises while the walls of its narrow shaft spin, and
// the walls spin only while someone wall-slides on them (BP_ClockGateMechanic), so each player climbs one shaft.
namespace ItoClockGate
{
	const FString Level = "/Game/Maps/Clockwork/Outside/Clockwork_ClockTowerCourtyard_BP";
	const FString Family = "ClockTowerGate";
	const FString MoveOwner = "ClockGate";
	const float ShaftReach = 450.f;
	const float ShaftHeight = 3000.f;
	const float AreaReach = 5000.f;
	const float StationArrive = 200.f;
	const float HopInterval = 1.2f;
	// The gate raises LeftLockPos/RightLockPos 400 uu as its side's progress goes from 0 to 1; both at 1 open it.
	const float LockRise = 400.f;
	const float FullLock = 0.995f;

	// Index 0 and 1 are the left shaft, 2 and 3 the right; the first of each pair is the wall the gate reads.
	TArray<FString> WallNames()
	{
		TArray<FString> Names;
		Names.Add("BP_LeftClockMechanic2");
		Names.Add("BP_LeftClockGateMechanic");
		Names.Add("BP_RightClockMechanic");
		Names.Add("BP_RightClockMechanic2");
		return Names;
	}

	FString SideName(int Side)
	{
		return Side == 0 ? "left" : "right";
	}

	AActor Placed(FString ActorName)
	{
		return Cast<AActor>(FindObject(nullptr, ItoMechanisms::PlacedPath(Level, ActorName)));
	}

	bool Resolve(UItoClockGateState State)
	{
		if (System::IsValid(State.Gate) && State.Walls.Num() == 4)
			return true;
		const float Now = Time::GetRealTimeSeconds();
		if (Now - State.ResolvedAt < 2.f)
			return false;
		State.ResolvedAt = Now;
		State.Gate = Placed("ClocktowerGate");
		State.Walls.Empty();
		for (FString WallName : WallNames())
		{
			AActor Wall = Placed(WallName);
			if (Wall != nullptr)
				State.Walls.Add(Wall);
		}
		return System::IsValid(State.Gate) && State.Walls.Num() == 4;
	}

	float Progress(AActor Gate, FName Lock)
	{
		USceneComponent Comp = USceneComponent::Get(Gate, Lock);
		if (Comp == nullptr)
			return 0.f;
		return FMath::Clamp(Comp.RelativeLocation.Z / LockRise, 0.f, 1.f);
	}

	FVector ShaftCenter(UItoClockGateState State, int Side)
	{
		return (State.Walls[Side * 2].ActorLocation + State.Walls[Side * 2 + 1].ActorLocation) * 0.5f;
	}

	bool InShaft(UItoClockGateState State, AHazePlayerCharacter Player, int Side)
	{
		const FVector Center = ShaftCenter(State, Side);
		const float Rise = Player.ActorLocation.Z - Center.Z;
		return ItoStation::Flat(Player, Center) < ShaftReach && Rise > -300.f && Rise < ShaftHeight;
	}

	// The shaft whose wall the player slides on, else the shaft it stands in; -1 for neither.
	int SideOf(UItoClockGateState State, AHazePlayerCharacter Player, bool& bOutSliding)
	{
		bOutSliding = false;
		UCharacterWallSlideComponent Slide = UCharacterWallSlideComponent::Get(Player);
		if (Slide != nullptr && Slide.IsSliding() && Slide.PrimitiveSlidingOn != nullptr)
		{
			const int Index = State.Walls.FindIndex(Slide.PrimitiveSlidingOn.Owner);
			if (Index >= 0)
			{
				bOutSliding = true;
				return Index / 2;
			}
		}
		for (int Side = 0; Side < 2; Side++)
		{
			if (InShaft(State, Player, Side))
				return Side;
		}
		return -1;
	}

	FString Describe()
	{
		UItoClockGateState State = UItoClockGateState::Get();
		if (State == nullptr || !System::IsValid(State.Gate))
			return "not loaded";
		const FString Locks = "locks left " + int(Progress(State.Gate, n"LeftLockPos") * 100.f) + "%, right " + int(Progress(State.Gate, n"RightLockPos") * 100.f) + "%";
		if (State.OpenedGate == State.Gate)
			return "open (" + Locks + ")";
		if (!State.bEngaged)
			return "idle, " + Locks + (State.Released.IsEmpty() ? "" : "; last release: " + State.Released);
		return "human in the " + SideName(State.HumanSide) + " shaft (sliding " + ItoLog::YesNo(State.bHumanSliding) + "), companion's walls "
			+ (State.MirrorWall != nullptr ? State.MirrorWall.Name.ToString() + " spinning" : "idle") + ", " + State.Mirrors + " mirrored slides, " + Locks;
	}
}

// Runs on the human: the companion climbs the other shaft as a co-op task, and its walls spin through their own callbacks
// exactly while the human's do, so both locks rise together and only the human's climbing opens the gate.
class UItoClockGateCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::GamePlay;

	AHazePlayerCharacter Player;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
	}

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

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		UItoClockGateState State = UItoClockGateState::Get();
		if (State != nullptr)
			StopCompanion(State, "the human switched characters");
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UItoClockGateState State = UItoClockGateState::Get();
		if (State == nullptr)
			return;
		if (!ItoClockGate::Resolve(State))
		{
			Disengage(State, "the courtyard is not loaded");
			return;
		}
		if (State.OpenedGate == State.Gate)
			return;
		const float Left = ItoClockGate::Progress(State.Gate, n"LeftLockPos");
		const float Right = ItoClockGate::Progress(State.Gate, n"RightLockPos");
		if (Left >= ItoClockGate::FullLock && Right >= ItoClockGate::FullLock)
		{
			Open(State);
			return;
		}
		bool bSliding = false;
		const int Side = ItoClockGate::SideOf(State, Player, bSliding);
		if (!State.bEngaged && (Side < 0 || !ItoSolo::ShouldAdapt(State.Gate, ItoClockGate::Family)))
			return;
		if (ItoStation::Flat(Player, State.Gate.ActorLocation) > ItoClockGate::AreaReach)
		{
			Disengage(State, "the human left the clock tower gate");
			return;
		}
		if (!State.bEngaged)
			Engage(State, Side);
		else if (Side >= 0 && Side != State.HumanSide)
		{
			StopCompanion(State, "the human moved to the " + ItoClockGate::SideName(Side) + " shaft");
			State.HumanSide = Side;
		}
		State.bHumanSliding = bSliding && Side == State.HumanSide;
		NoteProgress(State, Left, Right);
		ItoAssist::NoteSeparation(State.Gate, "clock tower gate shafts (" + State.Gate.Name.ToString() + ")");
		Operate(State);
	}

	void Engage(UItoClockGateState State, int Side)
	{
		State.bEngaged = true;
		State.HumanSide = Side;
		State.Milestone = 0;
		State.Released = "";
		const int Other = 1 - Side;
		ItoAssist::ReportMechanism(State.Gate, ItoClockGate::Family, ItoClockGate::Family, "each shaft's walls spin while wall-slid; the companion climbs the other shaft");
		ItoLog::Info("ClockGate", ItoLog::PlayerName(Player) + " starts the " + ItoClockGate::SideName(Side) + " shaft of " + State.Gate.Name.ToString()
			+ "; companion role: the " + ItoClockGate::SideName(Other) + " shaft (" + State.Walls[Other * 2].Name.ToString() + ", "
			+ State.Walls[Other * 2 + 1].Name.ToString() + ") at " + ItoLog::Location(ItoClockGate::ShaftCenter(State, Other)));
	}

	void Operate(UItoClockGateState State)
	{
		AHazePlayerCharacter Companion = ItoSolo::GetCompanion();
		if (Companion == nullptr || !ItoCoopTask::Ready(Companion))
		{
			StopCompanion(State, "the companion is dead, respawning or in a cutscene");
			return;
		}
		const int Side = 1 - State.HumanSide;
		const FString Shaft = ItoClockGate::SideName(Side) + " shaft";
		AActor Wall = State.Walls[Side * 2];
		if ((State.MirrorWall != nullptr && State.MirrorWall != Wall) || (State.DrivenWall != nullptr && State.DrivenWall != Wall))
			StopCompanion(State, "the companion's shaft changed");
		const bool bInShaft = ItoClockGate::InShaft(State, Companion, Side);
		if (bInShaft)
			ItoAssist::HoldPosition(Companion, State.Gate, "Waiting in the " + Shaft + ": the human climbs the " + ItoClockGate::SideName(State.HumanSide)
				+ " shaft (" + State.Gate.Name.ToString() + ")", false, ItoStation::SeparatedKind);
		if (ItoConfig::IsOn(ItoConfig::AutoCompanion))
			Climb(State, Companion, Wall, Side, bInShaft);
		else if (State.DrivenWall != nullptr)
		{
			State.DrivenWall = nullptr;
			ItoCompanionMove::Release(ItoClockGate::MoveOwner, "Automatic Companion is off");
		}
		// A character left in the other shaft does its part with Automatic Companion off too; one player alone cannot keep both locks rising.
		if (bInShaft)
			Mirror(State, Companion, Wall);
		else
			StopMirror(State);
	}

	void Climb(UItoClockGateState State, AHazePlayerCharacter Companion, AActor Wall, int Side, bool bInShaft)
	{
		const FString Shaft = ItoClockGate::SideName(Side) + " shaft";
		const FVector Station = ItoClockGate::ShaftCenter(State, Side);
		const bool bDriven = State.DrivenWall == Wall;
		const bool bAt = ItoCoopTask::Post(Wall, ItoClockGate::Family, "wall-jump the " + ItoClockGate::SideName(State.HumanSide) + " shaft",
			"Operating Mechanism: wall-jump the " + Shaft, "both gate locks are full", Station, ItoClockGate::StationArrive, true, 20, bDriven);
		if (!bAt || !ItoCoopTask::CanAct(Wall))
		{
			if (bDriven && !ItoCoopTask::IsActive(Wall))
			{
				State.DrivenWall = nullptr;
				ItoCompanionMove::Release(ItoClockGate::MoveOwner, "the co-op task ended");
			}
			return;
		}
		if (!bDriven && !bInShaft)
			return;
		if (!bDriven)
		{
			State.DrivenWall = Wall;
			ItoLog::Info("ClockGate", ItoLog::PlayerName(Companion) + " reached the " + Shaft + " at " + ItoLog::Location(Companion.ActorLocation)
				+ "; its walls follow the human's wall slides");
		}
		ItoCompanionMove::MoveToward(ItoClockGate::MoveOwner, "wall-jump the " + Shaft, Station, !bInShaft, 60.f);
		if (bInShaft)
			Hop(State, Companion, Shaft);
	}

	// The walls' own callback component starts and stops them, so the gate Blueprint counts the companion's shaft as climbed.
	void Mirror(UItoClockGateState State, AHazePlayerCharacter Companion, AActor Wall)
	{
		const bool bSpinning = State.MirrorWall != nullptr;
		if (State.bHumanSliding == bSpinning)
			return;
		UPlayerWallSlidingOnCallbackComponent Callback = UPlayerWallSlidingOnCallbackComponent::Get(Wall);
		if (Callback == nullptr)
			return;
		if (State.bHumanSliding)
		{
			State.MirrorWall = Wall;
			State.MirrorPlayer = Companion;
			State.Mirrors += 1;
			Callback.PlayerStartedSlidingOnActor(Companion, UPrimitiveComponent::Get(Wall));
		}
		else
			StopMirror(State);
		ItoLog::Limited("clockgate:mirror", 10.f, "ClockGate", Wall.Name.ToString() + (State.bHumanSliding ? " spins with " : " stops with ")
			+ "the human's wall slide (" + State.Mirrors + " so far)");
	}

	void StopMirror(UItoClockGateState State)
	{
		if (State.MirrorWall == nullptr)
			return;
		UPlayerWallSlidingOnCallbackComponent Callback = UPlayerWallSlidingOnCallbackComponent::Get(State.MirrorWall);
		if (Callback != nullptr && State.MirrorPlayer != nullptr)
			Callback.PlayerStoppedSlidingOnActor(State.MirrorPlayer, UPrimitiveComponent::Get(State.MirrorWall), true);
		State.MirrorWall = nullptr;
		State.MirrorPlayer = nullptr;
	}

	void Hop(UItoClockGateState State, AHazePlayerCharacter Companion, FString Shaft)
	{
		const float Now = Time::GetRealTimeSeconds();
		UHazeMovementComponent Move = UHazeMovementComponent::Get(Companion);
		if (State.MirrorWall == nullptr || Move == nullptr || !Move.IsGrounded() || Now - State.HoppedAt < ItoClockGate::HopInterval)
			return;
		State.HoppedAt = Now;
		ItoCompanionMove::Jump(ItoClockGate::MoveOwner, false, "climbing the " + Shaft + " with the human");
	}

	void NoteProgress(UItoClockGateState State, float Left, float Right)
	{
		const int Step = int(FMath::Min(Left, Right) * 4.f);
		if (Step <= State.Milestone)
			return;
		State.Milestone = Step;
		ItoLog::Info("ClockGate", State.Gate.Name.ToString() + " locks: left " + int(Left * 100.f) + "%, right " + int(Right * 100.f) + "%");
	}

	void StopCompanion(UItoClockGateState State, FString Why)
	{
		if (State.MirrorWall == nullptr && State.DrivenWall == nullptr)
			return;
		StopMirror(State);
		State.DrivenWall = nullptr;
		ItoCompanionMove::Release(ItoClockGate::MoveOwner, Why);
		ItoLog::Info("ClockGate", "companion pauses its shaft: " + Why);
	}

	void Open(UItoClockGateState State)
	{
		const FString Why = "both locks of " + State.Gate.Name.ToString() + " are full: the gate opens";
		if (State.DrivenWall != nullptr)
			ItoCoopTask::Confirm(State.DrivenWall, Why);
		StopCompanion(State, Why);
		ItoAssist::EndSeparation(State.Gate, Why);
		State.OpenedGate = State.Gate;
		State.bEngaged = false;
		State.Released = Why;
		ItoLog::Info("ClockGate", Why + "; Smart Follow resumes");
	}

	void Disengage(UItoClockGateState State, FString Why)
	{
		if (!State.bEngaged)
			return;
		StopCompanion(State, Why);
		if (System::IsValid(State.Gate))
			ItoAssist::EndSeparation(State.Gate, Why);
		State.bEngaged = false;
		State.HumanSide = -1;
		State.bHumanSliding = false;
		State.Released = Why;
		ItoLog::Info("ClockGate", "released: " + Why);
	}
}
