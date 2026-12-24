import Vino.PlayerHealth.PlayerRespawnComponent;
import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoContext;
import ItTakesOne.ItoCompanionMove;
import ItTakesOne.ItoGravity;
import ItTakesOne.ItoAuthority;
import ItTakesOne.ItoInteractiveSequence;
import Vino.Movement.Components.MovementComponent;
import Vino.PlayerHealth.PlayerHealthStatics;

struct FItoCoopNeed
{
	UObject Mechanism;
	FString Family = "";
	FString HumanGoal = "";
	FString CompanionGoal = "";
	FString Awaited = "";
	FVector Station;
	FVector StationUp;
	float Arrive = 150.f;
	bool bPlace = true;
	float Posted = -100.f;
	int Priority = 0;
	int FirstFrame = -1;
	bool bDriven = false;
	bool bDelegated = false;
	AHazePlayerCharacter Companion;
};

class UItoCoopTaskState : UObjectTickable
{
	FItoCoopNeed Need;
	FItoCoopNeed Active;
	int Lease = -1;
	bool bArrived = false;
	bool bConfirmed = false;
	FString Effect = "";
	float ConfirmedAt = -100.f;
	FString Result = "";
	FString Failure = "";
	float FailedAt = -100.f;
	FString LastFamily = "";
};

namespace UItoCoopTaskState
{
	UItoCoopTaskState Get()
	{
		return Cast<UItoCoopTaskState>(Game::GetSingleton(UItoCoopTaskState::StaticClass()));
	}
};

// A need lives only while its adapter keeps posting it every tick; a lapse ends the task without a confirmed effect.
namespace ItoCoopTask
{
	const float Lapse = 1.f;
	const FString MoveOwner = "CoopTask";

	float Now()
	{
		return Time::GetRealTimeSeconds();
	}

	bool IsFresh(FItoCoopNeed Need)
	{
		return System::IsValid(Need.Mechanism) && Need.Companion == ItoSolo::GetCompanion()
			&& Now() >= Need.Posted && Now() - Need.Posted < Lapse;
	}

	// Returns true while the companion stands at this mechanism's station for it.
	bool Post(UObject Mechanism, FString Family, FString HumanGoal, FString CompanionGoal, FString Awaited, FVector Station, float Arrive = 150.f, bool bPlace = true, int Priority = 10, bool bDriven = false, FVector StationUp = FVector::ZeroVector)
	{
		UItoCoopTaskState State = UItoCoopTaskState::Get();
		if (State == nullptr || Mechanism == nullptr || !ItoSolo::IsSessionActive() || !ItoSolo::ShouldAdapt(Mechanism, Family))
			return false;
		const float Stamp = Now();
		if (!System::IsValid(Mechanism) || (IsFresh(State.Active) && State.Active.Mechanism != Mechanism))
			return false;
		if (IsActive(Mechanism))
		{
			if (State.Active.Family != Family || State.bConfirmed || State.Active.bDelegated)
				return false;
			State.Active.Posted = Stamp;
			State.Active.Station = Station;
			State.Active.StationUp = StationUp;
			State.Active.Arrive = Arrive;
			State.Active.bPlace = bPlace;
			if (bDriven && !State.Active.bDriven)
			{
				State.Active.bDriven = true;
				ItoCompanionMove::Release(MoveOwner, "interaction started");
				ItoAssist::SetPhase(Mechanism, EItoAssistPhase::Engaging, Awaited);
			}
			State.Active.Awaited = Awaited;
			State.Active.HumanGoal = HumanGoal;
			State.Active.CompanionGoal = CompanionGoal;
		}
		else
		{
			const bool bCandidate = IsFresh(State.Need);
			if (bCandidate && State.Need.Mechanism != Mechanism && Priority <= State.Need.Priority)
				return false;
			if (!bCandidate)
				State.Need.FirstFrame = int(Time::GetFrameNumber());
			State.Need.Mechanism = Mechanism;
			State.Need.Family = Family;
			State.Need.HumanGoal = HumanGoal;
			State.Need.CompanionGoal = CompanionGoal;
			State.Need.Awaited = Awaited;
			State.Need.Station = Station;
			State.Need.StationUp = StationUp;
			State.Need.Arrive = Arrive;
			State.Need.bPlace = bPlace;
			State.Need.bDriven = bDriven;
			State.Need.Priority = Priority;
			State.Need.Posted = Stamp;
			State.Need.Companion = ItoSolo::GetCompanion();
		}
		if (!bDriven && IsAtStation(Mechanism))
		{
			const FVector Error = Station - State.Active.Companion.ActorLocation;
			if (Error.Size() > Arrive + 250.f)
				return false;
		}
		return IsAtStation(Mechanism);
	}

	bool IsActive(UObject Mechanism)
	{
		UItoCoopTaskState State = UItoCoopTaskState::Get();
		return State != nullptr && System::IsValid(Mechanism) && State.Active.Mechanism == Mechanism
			&& ItoAssist::Owns(Mechanism) && State.Lease == UItoAssistState::Get().Serial
			&& State.Active.Companion == ItoSolo::GetCompanion() && ItoAssist::OwnerPlayer() == State.Active.Companion;
	}

	bool Ready(AHazePlayerCharacter Player)
	{
		if (Player == nullptr || IsPlayerDead(Player))
			return false;
		if ((Player.bIsControlledByCutscene || Player.GetActiveLevelSequenceActor() != nullptr) && !ItoInteractiveSequence::IsPlayable(Player))
			return false;
		UPlayerRespawnComponent Respawn = UPlayerRespawnComponent::Get(Player);
		return Respawn == nullptr || !Respawn.bIsRespawning;
	}

	bool CanAct(UObject Mechanism)
	{
		return IsActive(Mechanism) && !UItoCoopTaskState::Get().bConfirmed && !Game::IsInLoadingScreen()
			&& Ready(Game::GetMay()) && Ready(Game::GetCody()) && !ItoAssist::IsUserTask()
			&& (ItoConfig::IsOn(ItoConfig::AutoCompanion) || ItoAssist::IsAssistTask());
	}

	bool Drive(AActor Actor, FString Family, FString Human, FString Role, FString Awaited, int Priority = 30)
	{
		if (!System::IsValid(Actor) || Actor.IsActorBeingDestroyed())
			return false;
		Post(Actor, Family, Human, Role, Awaited, Actor.ActorLocation, 150.f, false, Priority, true);
		return CanAct(Actor) && UItoCoopTaskState::Get().Active.Family == Family;
	}

	// These adapters already select, move and release through ItoAssist. Keep that exact lease.
	void Adopt(UObject Mechanism, FString Human, FString Awaited)
	{
		UItoCoopTaskState State = UItoCoopTaskState::Get();
		UItoAssistState Assist = UItoAssistState::Get();
		if (State == nullptr || Assist == nullptr || !System::IsValid(Mechanism) || !ItoAssist::Owns(Mechanism)
			|| Assist.Mode != EItoAssistMode::Auto || !ItoSolo::IsCompanion(ItoAssist::OwnerPlayer()))
			return;
		if (State.Lease != Assist.Serial)
		{
			State.Active = FItoCoopNeed();
			State.Need = FItoCoopNeed();
			State.Lease = Assist.Serial;
			State.Active.Mechanism = Mechanism;
			State.Active.Companion = ItoAssist::OwnerPlayer();
			State.Active.Family = Assist.Family;
			State.Active.HumanGoal = Human;
			State.Active.CompanionGoal = Assist.Role;
			State.Active.Awaited = Awaited;
			State.Active.bDelegated = true;
			State.bArrived = true;
			State.bConfirmed = false;
			State.Failure = "";
			State.Effect = "";
			State.Result = "";
			ItoCompanionMove::Release(MoveOwner, "adapter owns movement");
		}
		State.Active.Posted = Now();
	}

	bool IsAtStation(UObject Mechanism)
	{
		UItoCoopTaskState State = UItoCoopTaskState::Get();
		return IsActive(Mechanism) && State.bArrived;
	}

	// The effect the task exists for was observed on the mechanism itself.
	void Observe(UObject Mechanism, FString Effect)
	{
		UItoCoopTaskState State = UItoCoopTaskState::Get();
		if (IsActive(Mechanism) && !State.bConfirmed && State.Effect != Effect)
		{
			State.Effect = Effect;
			ItoAssist::SetPhase(Mechanism, EItoAssistPhase::Holding, Effect);
		}
	}

	void Confirm(UObject Mechanism, FString Result)
	{
		UItoCoopTaskState State = UItoCoopTaskState::Get();
		if (State == nullptr || State.bConfirmed)
			return;
		if (!IsActive(Mechanism))
		{
			// The effect can land while a level sequence holds the task.
			if (System::IsValid(Mechanism) && State.Active.Mechanism == Mechanism)
			{
				State.Result = Result;
				ItoAssist::NoteFinished(Mechanism, Result);
			}
			return;
		}
		State.bConfirmed = true;
		State.ConfirmedAt = Now();
		State.Result = Result;
		State.Failure = "";
		ItoAssist::SetPhase(Mechanism, EItoAssistPhase::Completing, "confirmed: " + Result);
		ItoContext::NoteCompleted(State.Active.Family + ": " + Result);
		ItoAssist::NoteFinished(Mechanism, Result);
	}

	// A more urgent job of the same adapter takes over now: the lease does not wait for the need to lapse.
	void Yield(UObject Mechanism, FString Why)
	{
		UItoCoopTaskState State = UItoCoopTaskState::Get();
		if (!IsActive(Mechanism) || State.Active.bDelegated)
			return;
		ItoLog::Info("CoopTask", State.Active.Family + " on " + ItoLog::Describe(Mechanism) + " gives way: " + Why);
		ItoCompanionMove::Release(MoveOwner, Why);
		ItoAssist::Release(Mechanism, Why);
		State.Active = FItoCoopNeed();
		State.Need = FItoCoopNeed();
		State.Lease = -1;
		State.bArrived = false;
		State.bConfirmed = false;
	}

	void Fail(FString Why)
	{
		UItoCoopTaskState State = UItoCoopTaskState::Get();
		if (State != nullptr && State.Failure != Why)
		{
			State.Failure = Why;
			State.FailedAt = Now();
			ItoLog::Info("CoopTask", "failure: " + Why);
		}
	}

	FString HumanGoal()
	{
		UItoCoopTaskState State = UItoCoopTaskState::Get();
		if (State == nullptr)
			return "";
		return IsFresh(State.Active) ? State.Active.HumanGoal : (IsFresh(State.Need) ? State.Need.HumanGoal : "");
	}

	FString CompanionGoal()
	{
		UItoCoopTaskState State = UItoCoopTaskState::Get();
		if (State == nullptr)
			return "";
		return IsFresh(State.Active) ? State.Active.CompanionGoal : (IsFresh(State.Need) ? State.Need.CompanionGoal : "");
	}

	FString Awaited()
	{
		UItoCoopTaskState State = UItoCoopTaskState::Get();
		if (State == nullptr || !IsFresh(State.Active))
			return "";
		return State.bArrived ? State.Active.Awaited : "the companion reaching " + ItoLog::Describe(State.Active.Mechanism);
	}

	FString Result()
	{
		UItoCoopTaskState State = UItoCoopTaskState::Get();
		return State != nullptr ? State.Result : "";
	}

	FString Failure()
	{
		UItoCoopTaskState State = UItoCoopTaskState::Get();
		return State != nullptr && Now() - State.FailedAt < ItoContext::FailureShown ? State.Failure : "";
	}

	UObject PostedMechanism(FString& OutFamily)
	{
		UItoCoopTaskState State = UItoCoopTaskState::Get();
		OutFamily = "";
		if (State == nullptr)
			return nullptr;
		FItoCoopNeed Need = State.Need;
		if (IsFresh(State.Active))
			Need = State.Active;
		if (!IsFresh(Need))
			return nullptr;
		OutFamily = Need.Family;
		return Need.Mechanism;
	}

	FString Summary()
	{
		const FString Companion = CompanionGoal();
		if (Companion.IsEmpty())
			return "none";
		return "human: " + HumanGoal() + "; companion: " + Companion + "; waiting for " + Awaited();
	}
}

// Takes the shared lease for the freshest posted need; follow, recall recovery and gravity regroup stay out while it is held.
class UItoCoopTaskCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::GamePlay;

	const float WalkBudget = 8.f;
	const float StallTime = 3.f;
	const float StallProgress = 100.f;
	const float ClimbHeight = 250.f;
	const float LingerAfterConfirm = 0.75f;
	const float StationSearch = 250.f;
	const float GravityFall = 5.f;
	const int RejectionsBeforeGivingUp = 2;

	AHazePlayerCharacter Player;
	float BestDistance = -1.f;
	float BestAt = 0.f;
	float WalkStart = 0.f;
	bool bPlaced = false;
	float GravityAsked = -1.f;
	int SeenEpoch = 0;
	FString Rejected = "";
	int Rejections = 0;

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
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		UItoCoopTaskState State = UItoCoopTaskState::Get();
		if (State != nullptr && State.Active.Companion == Player)
		{
			if (ItoAssist::OwnerPlayer() == Player && ItoAssist::Owns(State.Active.Mechanism) && State.Lease == UItoAssistState::Get().Serial)
				ItoAssist::Release(State.Active.Mechanism, "role changed");
			Finish(State, "the companion role moved to the other character");
		}
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		UItoCoopTaskState State = UItoCoopTaskState::Get();
		if (State == nullptr)
			return;
		if (State.Lease >= 0)
		{
			Step(State);
			return;
		}
		if (!ItoCoopTask::IsFresh(State.Need) || Game::IsInLoadingScreen() || !ItoCoopTask::Ready(Player)
			|| !ItoCoopTask::Ready(Player.OtherPlayer) || int(Time::GetFrameNumber()) == State.Need.FirstFrame)
			return;
		if (!ItoConfig::IsOn(ItoConfig::AutoCompanion) && ItoAssist::PendingAssist() == 0)
		{
			ItoCoopTask::Fail("Automatic Companion is off: " + State.Need.CompanionGoal + " waits for Assist Puzzle or manual control");
			return;
		}
		if (ItoAssist::IsUserTask() && ItoAssist::CurrentFamily() == "Hold" && ItoAssist::CurrentMechanism() != State.Need.Mechanism)
		{
			// A hold kept from a switch never blocks the puzzle the human works on now.
			ItoAssist::RequestRelease();
			ItoCoopTask::Fail(State.Need.Family + " waits: the companion lets go of " + ItoAssist::Describe() + " first");
			return;
		}
		if (ItoAssist::IsUserTask())
		{
			ItoCoopTask::Fail(State.Need.Family + " waits: the companion keeps " + ItoAssist::Describe());
			return;
		}
		Start(State);
	}

	void Start(UItoCoopTaskState State)
	{
		if (ItoAssist::IsBusy())
		{
			ItoCoopTask::Fail(State.Need.Family + " waits: the companion is busy with " + ItoAssist::Describe());
			return;
		}
		const bool bAssist = ItoAssist::PendingAssist() != 0;
		if (bAssist)
			ItoAssist::GrantAssist();
		if (!ItoAssist::Owns(State.Need.Mechanism)
			&& !ItoAssist::Acquire(State.Need.Mechanism, State.Need.Family, State.Need.CompanionGoal, "the human " + State.Need.HumanGoal))
			return;
		if (bAssist)
			ItoAssist::AcceptAssist(State.Need.Family, State.Need.Mechanism, State.Need.CompanionGoal);
		State.Active = State.Need;
		State.Need = FItoCoopNeed();
		State.Lease = UItoAssistState::Get().Serial;
		if (State.Active.bDriven)
			ItoAssist::SetPhase(State.Active.Mechanism, EItoAssistPhase::Engaging, State.Active.Awaited);
		State.bArrived = false;
		State.bConfirmed = false;
		State.Effect = "";
		State.Result = "";
		State.Failure = "";
		State.LastFamily = State.Active.Family;
		ItoAssist::NoteRestarted(State.Active.Mechanism);
		BestDistance = -1.f;
		WalkStart = ItoCoopTask::Now();
		bPlaced = false;
		GravityAsked = -1.f;
		SeenEpoch = ItoGravity::Epoch();
		ItoLog::Info("CoopTask", State.Active.Family + ": human " + State.Active.HumanGoal + "; companion " + ItoLog::PlayerName(Player) + " "
			+ State.Active.CompanionGoal + " at " + ItoLog::Location(State.Active.Station)
			+ (State.Active.StationUp.IsNearlyZero() ? "" : " (station gravity " + ItoGravity::Name(State.Active.StationUp) + ")") + "; Smart Follow suspended");
	}

	void Step(UItoCoopTaskState State)
	{
		UObject Mechanism = State.Active.Mechanism;
		if (!ItoAssist::IsBusy() || !ItoCoopTask::IsActive(Mechanism) || ItoAssist::IsUserTask())
		{
			Finish(State, "the lease ended (" + (ItoAssist::IsBusy() ? "taken by " + ItoAssist::Describe() : "recall, release or Automatic Companion off") + ")");
			return;
		}
		if (State.Active.bDelegated)
		{
			if (!ItoCoopTask::IsFresh(State.Active))
				Release(State, "adapter stopped driving");
			return;
		}
		if (State.bConfirmed)
		{
			Rejected = "";
			Rejections = 0;
			if (ItoCoopTask::Now() - State.ConfirmedAt >= LingerAfterConfirm)
				Release(State, "done: " + State.Result);
			return;
		}
		if (IsPlayerDead(Player) || IsPlayerDead(Player.OtherPlayer) || !ItoCoopTask::Ready(Player)
			|| !ItoCoopTask::Ready(Player.OtherPlayer) || Game::IsInLoadingScreen())
		{
			ItoCompanionMove::Release(ItoCoopTask::MoveOwner, "paused");
			BestDistance = -1.f;
			bPlaced = false;
			return;
		}
		if (!ItoCoopTask::IsFresh(State.Active))
		{
			if (!State.Effect.IsEmpty() && ItoCoopTask::CanAct(Mechanism))
			{
				ItoCoopTask::Confirm(Mechanism, State.Effect);
				return;
			}
			Release(State, State.Result.IsEmpty() ? "no longer needed (the human left or finished the puzzle; no effect was confirmed)" : "done: " + State.Result);
			return;
		}
		if (State.Active.bDriven)
		{
			State.bArrived = true;
			return;
		}
		if (SeenEpoch != ItoGravity::Epoch())
			Reevaluate(State);
		if (!AlignGravity(State))
			return;
		Approach(State);
	}

	// A manual gravity command changes what the companion can reach: the approach starts over from its new surface.
	void Reevaluate(UItoCoopTaskState State)
	{
		SeenEpoch = ItoGravity::Epoch();
		BestDistance = -1.f;
		bPlaced = false;
		GravityAsked = -1.f;
		WalkStart = ItoCoopTask::Now();
		Rejected = "";
		Rejections = 0;
		State.bArrived = false;
		ItoLog::Info("CoopTask", State.Active.Family + ": re-evaluated with " + ItoLog::PlayerName(Player) + "'s gravity " + ItoGravity::Name(Player.MovementWorldUp)
			+ (ItoGravity::IsManual() ? " (manual command)" : ""));
	}

	// A station on an inverted surface needs the companion's boots on that orientation first; the original boots carry it there.
	bool AlignGravity(UItoCoopTaskState State)
	{
		const FVector Up = State.Active.StationUp;
		if (Up.IsNearlyZero() || !ItoGravity::HasBoots(Player))
			return true;
		const FString Station = State.Active.Family + " station on " + ItoLog::Describe(State.Active.Mechanism);
		if (Player.MovementWorldUp.DotProduct(Up) > 0.98f)
		{
			ItoGravity::RequireForTask(Player, Up, Station);
			return true;
		}
		FString Source;
		const FVector Required = ItoGravity::Required(Player, Source);
		if (ItoGravity::IsManual() && Required.DotProduct(Up) < 0.98f)
		{
			ItoCompanionMove::Release(ItoCoopTask::MoveOwner, "manual gravity differs from the station");
			ItoCoopTask::Fail(State.Active.Family + ": the station needs " + ItoGravity::Name(Up) + " gravity; the " + Source + " keeps " + ItoGravity::Name(Required));
			return false;
		}
		ItoGravity::RequireForTask(Player, Up, Station);
		const float Now = ItoCoopTask::Now();
		if (GravityAsked < 0.f)
		{
			FHitResult Surface;
			const FString Refusal = ItoGravity::SurfaceToward(Player, Up, Surface);
			if (!Refusal.IsEmpty())
			{
				GravityAsked = Now - GravityFall;
				ItoLog::Info("Gravity", State.Active.Family + ": " + ItoLog::PlayerName(Player) + " cannot fall to the " + ItoGravity::Name(Up) + " station surface from here (" + Refusal + "); placement sets it at the station");
				return true;
			}
			ItoCompanionMove::Release(ItoCoopTask::MoveOwner, "gravity changes for the station");
			ItoGravity::Apply(Player, Up, "CoopTask " + State.Active.Family, "the station faces " + ItoGravity::Name(Up) + "; surface " + int(Surface.Distance) + " uu away");
			GravityAsked = Now;
			WalkStart = Now;
			return false;
		}
		if (Now - GravityAsked < GravityFall)
			return false;
		return true;
	}

	void Approach(UItoCoopTaskState State)
	{
		const FVector Offset = State.Active.Station - Player.ActorLocation;
		const float Flat = Math::ConstrainVectorToPlane(Offset, Player.MovementWorldUp).Size();
		const float Rise = Offset.DotProduct(Player.MovementWorldUp);
		const float Now = ItoCoopTask::Now();
		if (Flat <= State.Active.Arrive && FMath::Abs(Rise) < ClimbHeight)
		{
			if (!State.bArrived)
			{
				State.bArrived = true;
				ItoCompanionMove::Release(ItoCoopTask::MoveOwner, "at the station of " + ItoLog::Describe(State.Active.Mechanism));
				ItoAssist::SetPhase(State.Active.Mechanism, EItoAssistPhase::Holding, "at the station; waiting for " + State.Active.Awaited);
			}
			return;
		}
		if (State.bArrived)
		{
			State.bArrived = false;
			BestDistance = -1.f;
			bPlaced = false;
			WalkStart = Now;
			ItoAssist::SetPhase(State.Active.Mechanism, EItoAssistPhase::Preparing, "left the station; going back");
		}
		if (BestDistance < 0.f || Flat < BestDistance - StallProgress)
		{
			BestDistance = Flat;
			BestAt = Now;
		}
		const bool bStalled = Now - BestAt > StallTime;
		const bool bClimb = FMath::Abs(Rise) >= ClimbHeight;
		if (State.Active.Family == "MagnetAnchor" && State.Active.bPlace)
		{
			if (!bPlaced)
				Place(State, "opposite bank in magnet range");
			else if (Now - WalkStart > StallTime)
			{
				ItoAssist::ForceClear("the magnet shelf is no longer safe", 1.f);
				Finish(State, "lost the opposite bank");
			}
			return;
		}
		if (State.Active.bPlace && !bPlaced && (bStalled || bClimb || Now - WalkStart > WalkBudget))
		{
			Place(State, bClimb ? "the station is " + int(Rise) + " uu above or below" : (bStalled ? "no walking progress for " + int(StallTime) + " s" : "walk budget spent"));
			return;
		}
		if (bStalled && bPlaced && Now - WalkStart > WalkBudget)
		{
			ItoAssist::ForceClear("unreachable task station", 2.f);
			Finish(State, "cannot reach the station");
			return;
		}
		ItoCompanionMove::MoveToward(ItoCoopTask::MoveOwner, State.Active.CompanionGoal, State.Active.Station, Flat > 600.f, State.Active.Arrive * 0.6f);
	}

	// Contextual placement of the companion only, never the human; the floor at the station must be walkable and clear.
	void Place(UItoCoopTaskState State, FString Why)
	{
		bPlaced = true;
		const FVector Up = StationUpFor(State);
		const FString Key = ItoLog::Describe(State.Active.Mechanism) + "|" + ItoGravity::Name(Up);
		if (Key == Rejected && Rejections >= RejectionsBeforeGivingUp)
		{
			ItoCoopTask::Fail(State.Active.Family + ": placement not retried; rejected " + Rejections + " times with " + ItoGravity::Name(Up) + " gravity at this station");
			return;
		}
		FVector Spot;
		FString Reason = "";
		if (!StationSpot(State.Active.Station, Up, Spot, Reason) || (State.Active.Family == "MagnetAnchor" && Spot.Distance(State.Active.Station) > 100.f))
		{
			Rejections = Key == Rejected ? Rejections + 1 : 1;
			Rejected = Key;
			ItoCoopTask::Fail(State.Active.Family + ": no safe spot at the station (" + Reason + ", " + ItoGravity::Name(Up) + " gravity)");
			return;
		}
		FString Refusal;
		if (!ItoAuthority::AllowsCompanionAt("Coop task " + State.Active.Family, Spot, Refusal))
		{
			ItoCoopTask::Fail(State.Active.Family + ": placement refused (" + Refusal + ")");
			return;
		}
		Rejected = "";
		Rejections = 0;
		ItoCompanionMove::Release(ItoCoopTask::MoveOwner, "placed at the station");
		const FVector From = Player.ActorLocation;
		const FVector Facing = Math::ConstrainVectorToPlane(State.Active.Station - From, Up).GetSafeNormal();
		Player.TeleportActor(Spot, Facing.IsNearlyZero() ? Player.ActorRotation : Facing.Rotation());
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		if (Movement != nullptr)
			Movement.StopMovement();
		Player.CleanupCurrentMovementTrail();
		Player.MeshOffsetComponent.ResetRotationWithTime(0.f);
		ItoLog::MarkTeleport(Player);
		BestDistance = -1.f;
		ItoLog::Info("Teleport", "companion " + ItoLog::PlayerName(Player) + " placed from " + ItoLog::Location(From) + " at the station " + ItoLog::Location(Spot)
			+ " of " + ItoLog::Describe(State.Active.Mechanism) + " for " + State.Active.Family + ": " + Why + "; capsule clear with " + ItoGravity::Name(Up) + " gravity");
		if (Player.MovementWorldUp.DotProduct(Up) < 0.98f)
			ItoGravity::Apply(Player, Up, "CoopTask " + State.Active.Family, "placed on the " + ItoGravity::Name(Up) + " station surface");
	}

	FVector StationUpFor(UItoCoopTaskState State) const
	{
		return State.Active.StationUp.IsNearlyZero() ? Player.MovementWorldUp : State.Active.StationUp;
	}

	bool StationSpot(FVector Station, FVector Up, FVector& OutSpot, FString& OutWhy) const
	{
		TArray<AActor> Ignore;
		Ignore.Add(Player);
		Ignore.Add(Player.OtherPlayer);
		const float HalfHeight = Player.CapsuleComponent.GetScaledCapsuleHalfHeight();
		const float Radius = Player.CapsuleComponent.GetScaledCapsuleRadius();
		const FVector Span = Up * FMath::Max(0.f, HalfHeight - Radius);
		const FVector Right = Up.CrossProduct(FVector::ForwardVector).GetSafeNormal();
		const FVector Forward = Right.CrossProduct(Up).GetSafeNormal();
		TArray<FVector> Candidates;
		Candidates.Add(Station);
		Candidates.Add(Station + Right * StationSearch);
		Candidates.Add(Station - Right * StationSearch);
		Candidates.Add(Station + Forward * StationSearch);
		Candidates.Add(Station - Forward * StationSearch);
		OutWhy = "no candidate";
		for (FVector Candidate : Candidates)
		{
			FHitResult Ground;
			if (!System::LineTraceSingle(Candidate + Up * 300.f, Candidate - Up * 600.f, ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Ground, true)
				|| !Ground.bBlockingHit)
			{
				OutWhy = "no floor under the station";
				continue;
			}
			if (Ground.ImpactNormal.DotProduct(Up) < 0.7f)
			{
				OutWhy = "the floor at the station is not walkable";
				continue;
			}
			const FString FloorPath = System::GetPathName(Ground.Actor);
			if (FloorPath.Contains("Death") || FloorPath.Contains("Kill"))
			{
				OutWhy = "the floor at the station belongs to a hazard";
				continue;
			}
			const FVector Centre = Ground.ImpactPoint + Up * (HalfHeight + 5.f);
			FHitResult Blocked;
			if (System::SphereTraceSingle(Centre - Span, Centre + Span, Radius, ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Blocked, true)
				&& Blocked.bBlockingHit)
			{
				OutWhy = "the capsule does not fit at the station";
				continue;
			}
			OutSpot = Ground.ImpactPoint;
			return true;
		}
		return false;
	}

	void Release(UItoCoopTaskState State, FString Outcome)
	{
		ItoAssist::Release(State.Active.Mechanism, Outcome);
		Finish(State, Outcome);
	}

	void Finish(UItoCoopTaskState State, FString Outcome)
	{
		ItoCompanionMove::Release(ItoCoopTask::MoveOwner, Outcome);
		ItoLog::Info("CoopTask", State.Active.Family + " on " + ItoLog::Describe(State.Active.Mechanism) + " ended: " + Outcome + "; follow resumes");
		if (State.Result.IsEmpty() && !Outcome.StartsWith("done"))
		{
			State.Failure = Outcome;
			State.FailedAt = ItoCoopTask::Now();
		}
		State.Active = FItoCoopNeed();
		State.Lease = -1;
		State.bArrived = false;
		State.bConfirmed = false;
	}
}
