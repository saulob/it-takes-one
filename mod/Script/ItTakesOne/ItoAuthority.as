import ItTakesOne.ItoLog;

enum EItoCompanionMode
{
	Exploration,
	Dialogue,
	Puzzle,
	IndependentRoute,
	Combat,
	BossSequence,
	Vehicle,
	ScriptedTransport,
	PortalTransition,
	Cutscene,
	Recovery,
	Regroup
}

// A contextual responsibility for the companion, posted every tick by the system that owns it (a boss sequence, a
// separate route, a scripted transport). It lapses on its own when its owner stops posting, so nothing stays locked.
struct FItoClaim
{
	FString Owner = "";
	FString Sequence = "";
	EItoCompanionMode Mode = EItoCompanionMode::IndependentRoute;
	FString Boss = "";
	FString Phase = "";
	FString Step = "";
	FString HumanRole = "";
	FString CompanionRole = "";
	FString Objective = "";
	FString AutomaticAction = "";
	FString Expected = "";
	FString Completion = "";
	bool bFollowAllowed = false;
	bool bRegroupAllowed = false;
	FString RecoveryContext = "";
	bool bHasSafeSpot = false;
	FVector SafeSpot;
	FRotator SafeRotation;
	// The owner already knows the companion is lost: the safe spot is taken now, before the fall distances and the cooldown.
	bool bRecoverNow = false;
	// Where the companion's character belongs while the claim holds: inside or outside a sphere.
	bool bHasArea = false;
	FString AreaName = "";
	FVector AreaCenter;
	float AreaRadius = 0.f;
	bool bCompanionInside = false;
}

// What owns the companion in one update. Owner is the responsibility; Activity is what the companion does for it.
struct FItoDecision
{
	EItoCompanionMode Mode = EItoCompanionMode::Exploration;
	FString Owner = "";
	FString Activity = "";
	bool bFollow = true;
	bool bRegroup = true;
	int Rank = -1;
	uint Frame = 0;
}

class UItoAuthorityState : UObjectTickable
{
	FItoClaim Claim;
	float Posted = -100.f;
	FString LastConfirmed = "";
	FItoDecision Decision;
	FString RecoveryReason = "";
	float RecoveryAt = -100.f;
	int Rejections = 0;
	FString LastRejection = "";
	int Overrides = 0;
	FString LastOverride = "";
	FString LastRefusedClaim = "";
	FString LastAreaRefusal = "";
	FString Poster = "";
	int Generation = 0;

	FString LoggedClaim = "";
	FString LoggedPhase = "";
	FString LoggedOwner = "";
	bool bLoggedFollow = true;
};

namespace UItoAuthorityState
{
	UItoAuthorityState Get()
	{
		return Cast<UItoAuthorityState>(Game::GetSingleton(UItoAuthorityState::StaticClass()));
	}
};

// While a claim holds, its owner also owns recovery, at its own safe spot.
namespace ItoAuthority
{
	const float Lapse = 1.f;
	const int ClaimRank = 3;

	float Now()
	{
		return Time::GetGameTimeSeconds();
	}

	FString ModeName(EItoCompanionMode Mode)
	{
		if (Mode == EItoCompanionMode::Exploration)
			return "Exploration";
		if (Mode == EItoCompanionMode::Dialogue)
			return "Dialogue";
		if (Mode == EItoCompanionMode::Puzzle)
			return "Puzzle";
		if (Mode == EItoCompanionMode::IndependentRoute)
			return "Independent Route";
		if (Mode == EItoCompanionMode::Combat)
			return "Combat";
		if (Mode == EItoCompanionMode::BossSequence)
			return "Boss Sequence";
		if (Mode == EItoCompanionMode::Vehicle)
			return "Vehicle";
		if (Mode == EItoCompanionMode::ScriptedTransport)
			return "Scripted Transport";
		if (Mode == EItoCompanionMode::PortalTransition)
			return "Portal Transition";
		if (Mode == EItoCompanionMode::Cutscene)
			return "Cutscene";
		if (Mode == EItoCompanionMode::Recovery)
			return "Recovery";
		return "Regroup";
	}

	// A claim is held by one owner at a time; another owner waits until it is released or lapses.
	bool Accepts(bool bHeld, FItoClaim Held, FItoClaim Incoming)
	{
		return !bHeld || Held.Owner == Incoming.Owner;
	}

	bool Holds(float Posted, float At)
	{
		return At - Posted <= Lapse;
	}

	// A new poster of the same owner (the other character's capability after a switch) starts a new generation, so a late
	// release by the previous poster cannot end the claim its successor holds.
	bool NewGeneration(bool bHeld, FString HeldPoster, FString Poster)
	{
		return !bHeld || HeldPoster != Poster;
	}

	bool ReleasesGeneration(FString HeldOwner, int HeldGeneration, FString Owner, int Generation)
	{
		return !HeldOwner.IsEmpty() && HeldOwner == Owner && HeldGeneration == Generation;
	}

	void Post(FItoClaim Claim)
	{
		PostAs(Claim, Claim.Owner);
	}

	// Returns the generation of the claim this poster holds, or 0 when another owner holds the companion.
	int PostAs(FItoClaim Claim, FString Poster)
	{
		UItoAuthorityState State = UItoAuthorityState::Get();
		if (State == nullptr || Claim.Owner.IsEmpty())
			return 0;
		const bool bHeld = HasClaim();
		if (!Accepts(bHeld, State.Claim, Claim))
		{
			if (State.LastRefusedClaim != Claim.Owner)
			{
				State.LastRefusedClaim = Claim.Owner;
				ItoLog::Info("Authority", Claim.Owner + " refused: " + State.Claim.Owner + " holds the companion (" + State.Claim.Sequence + ")");
			}
			return 0;
		}
		if (NewGeneration(bHeld, State.Poster, Poster))
		{
			State.Generation += 1;
			ItoLog::Info("Authority", Claim.Owner + " claim generation " + State.Generation + " posted by " + Poster);
		}
		State.Poster = Poster;
		State.LastRefusedClaim = "";
		State.Claim = Claim;
		State.Posted = Now();
		const FString Key = Claim.Owner + "|" + Claim.Sequence + "|" + ModeName(Claim.Mode) + "|" + (Claim.bFollowAllowed ? "F" : "-")
			+ (Claim.bRegroupAllowed ? "R" : "-") + "|" + Claim.HumanRole + "|" + Claim.CompanionRole + "|" + Claim.AreaName;
		if (Key != State.LoggedClaim)
		{
			State.LoggedClaim = Key;
			ItoLog::Info("Authority", Claim.Owner + " takes the companion: " + ModeName(Claim.Mode) + " " + Claim.Sequence
				+ " (human " + Claim.HumanRole + ", companion " + Claim.CompanionRole + "; follow " + (Claim.bFollowAllowed ? "allowed" : "suspended")
				+ ", regroup " + (Claim.bRegroupAllowed ? "allowed" : "suspended")
				+ (Claim.bHasArea ? "; companion kept " + (Claim.bCompanionInside ? "inside " : "outside ") + Claim.AreaName : "") + ")");
		}
		const FString Phase = Claim.Phase + " / " + Claim.Step;
		if (Phase != State.LoggedPhase)
		{
			State.LoggedPhase = Phase;
			ItoLog::Info("Authority", Claim.Sequence + " phase " + Claim.Phase + ", step " + Claim.Step + ": " + Claim.Objective
				+ (Claim.Expected.IsEmpty() ? "" : "; expects " + Claim.Expected));
		}
		return State.Generation;
	}

	void Forget(UItoAuthorityState State, FString Why)
	{
		ItoLog::Info("Authority", State.Claim.Owner + " released the companion (" + Why + ")");
		State.Claim = FItoClaim();
		State.Poster = "";
		State.LoggedClaim = "";
		State.LoggedPhase = "";
		State.LastAreaRefusal = "";
	}

	// The owner ends its responsibility at once (victory, the fight's actors gone) instead of waiting for the lapse.
	void Release(FString Owner, FString Why)
	{
		UItoAuthorityState State = UItoAuthorityState::Get();
		if (State == nullptr || State.Claim.Owner.IsEmpty() || State.Claim.Owner != Owner)
			return;
		Forget(State, Why);
	}

	void ReleaseGeneration(FString Owner, int Generation, FString Why)
	{
		UItoAuthorityState State = UItoAuthorityState::Get();
		if (State == nullptr || State.Claim.Owner != Owner)
			return;
		if (!ReleasesGeneration(State.Claim.Owner, State.Generation, Owner, Generation))
		{
			ItoLog::Limited("authority-stale:" + Owner, 5.f, "Authority", Owner + " release by generation " + Generation + " ignored (" + Why
				+ "): generation " + State.Generation + " of " + State.Poster + " holds the companion");
			return;
		}
		Forget(State, Why);
	}

	bool HasClaim()
	{
		UItoAuthorityState State = UItoAuthorityState::Get();
		if (State == nullptr || State.Claim.Owner.IsEmpty())
			return false;
		if (Holds(State.Posted, Now()))
			return true;
		Forget(State, State.Claim.Sequence + " no longer posted");
		return false;
	}

	FItoClaim Current()
	{
		UItoAuthorityState State = UItoAuthorityState::Get();
		if (State == nullptr || !HasClaim())
			return FItoClaim();
		return State.Claim;
	}

	// Never through a Current() temporary: the engine can destroy a struct temporary of a skipped ?:, && or || branch unconstructed.
	FString ClaimOwner()
	{
		if (!HasClaim())
			return "";
		return UItoAuthorityState::Get().Claim.Owner;
	}

	bool FollowAllowed()
	{
		if (!HasClaim())
			return true;
		return UItoAuthorityState::Get().Claim.bFollowAllowed;
	}

	bool RegroupAllowed()
	{
		if (!HasClaim())
			return true;
		return UItoAuthorityState::Get().Claim.bRegroupAllowed;
	}

	FString Holder()
	{
		if (!HasClaim())
			return "";
		const FItoClaim Claim = Current();
		return Claim.Owner + " (" + ModeName(Claim.Mode) + " " + Claim.Sequence + ", step " + Claim.Step + ")";
	}

	// A generic recovery, regroup or recall that the claim forbids; logged once per distinct reason.
	bool Rejects(FString Kind, FString Detail)
	{
		if (RegroupAllowed())
			return false;
		UItoAuthorityState State = UItoAuthorityState::Get();
		const FString Text = Kind + " rejected: " + Holder() + " owns the companion" + (Detail.IsEmpty() ? "" : " (" + Detail + ")");
		if (State != nullptr)
		{
			State.Rejections += 1;
			SetRecovery(State, Text);
			if (State.LastRejection != Kind)
			{
				State.LastRejection = Kind;
				ItoLog::Info("Authority", Text);
			}
		}
		return true;
	}

	void Confirm(FString Action)
	{
		UItoAuthorityState State = UItoAuthorityState::Get();
		if (State == nullptr || State.LastConfirmed == Action)
			return;
		State.LastConfirmed = Action;
		ItoLog::Info("Authority", "confirmed: " + Action);
	}

	// A geometrically valid spot can still be the wrong place for the companion's character in the claimed sequence.
	FString AreaRefusal(FItoClaim Claim, FVector Location)
	{
		if (!Claim.bHasArea)
			return "";
		const bool bInside = Location.Distance(Claim.AreaCenter) <= Claim.AreaRadius;
		if (bInside == Claim.bCompanionInside)
			return "";
		return Claim.bCompanionInside ? "outside " + Claim.AreaName : "inside " + Claim.AreaName;
	}

	// Every system that moves the companion asks here first; the claim's owner moves it inside its own area.
	bool AllowsCompanionAt(FString Mover, FVector Location, FString& OutWhy)
	{
		if (!HasClaim())
			return true;
		UItoAuthorityState State = UItoAuthorityState::Get();
		const FItoClaim Claim = State.Claim;
		if (Mover != Claim.Owner && !Claim.bRegroupAllowed)
			OutWhy = Claim.Owner + " owns the companion (" + Claim.Sequence + ", step " + Claim.Step + ")";
		else
		{
			const FString Area = AreaRefusal(Claim, Location);
			if (Area.IsEmpty())
				return true;
			OutWhy = ItoLog::Location(Location) + " is " + Area + ", where " + Claim.CompanionRole + " does not belong";
		}
		State.Rejections += 1;
		const FString Text = Mover + " move refused: " + OutWhy;
		SetRecovery(State, Text);
		if (State.LastAreaRefusal != Mover + OutWhy)
		{
			State.LastAreaRefusal = Mover + OutWhy;
			ItoLog::Info("Authority", Text);
		}
		return false;
	}

	// Cutscenes, rides and level transitions are the game's and suspend every mod movement; a valid claim outranks tasks,
	// recovery and the Smart Follow fallback.
	int Rank(EItoCompanionMode Mode, bool bClaimOwner)
	{
		if (Mode == EItoCompanionMode::Cutscene || Mode == EItoCompanionMode::ScriptedTransport || Mode == EItoCompanionMode::PortalTransition)
			return 4;
		if (bClaimOwner)
			return ClaimRank;
		if (Mode == EItoCompanionMode::Exploration)
			return 0;
		return 1;
	}

	// The arbitration rule. Under a valid claim a lower behavior only becomes the claim's activity; the first decision of an
	// update stands unless a higher rank replaces it, so the order of the publishers never alternates the owner.
	FItoDecision Arbitrate(FItoDecision Current, FItoDecision Candidate, bool bClaim, FItoClaim Claim)
	{
		FItoDecision Result = Candidate;
		Result.Activity = Candidate.Owner;
		Result.Rank = Rank(Candidate.Mode, bClaim && Candidate.Owner == Claim.Owner);
		if (bClaim && Result.Rank < ClaimRank)
		{
			Result.Mode = Claim.Mode;
			Result.Owner = Claim.Owner;
			Result.bFollow = Claim.bFollowAllowed;
			Result.bRegroup = Claim.bRegroupAllowed;
			Result.Rank = ClaimRank;
		}
		if (Current.Frame == Candidate.Frame && Result.Rank <= Current.Rank)
		{
			FItoDecision Kept = Current;
			if (Result.Owner == Current.Owner)
				Kept.Activity = Candidate.Owner;
			return Kept;
		}
		return Result;
	}

	// The companion capability reports what it would do; the arbitration decides who owns the companion this update.
	void PublishOwner(EItoCompanionMode Mode, FString Owner, bool bFollow, bool bRegroup, FString Recovery)
	{
		UItoAuthorityState State = UItoAuthorityState::Get();
		if (State == nullptr)
			return;
		FItoDecision Candidate;
		Candidate.Mode = Mode;
		Candidate.Owner = Owner;
		Candidate.bFollow = bFollow;
		Candidate.bRegroup = bRegroup;
		Candidate.Frame = Time::GetFrameNumber();
		const bool bClaim = HasClaim();
		const FItoDecision Decided = Arbitrate(State.Decision, Candidate, bClaim, State.Claim);
		if (Decided.Owner != Owner)
		{
			State.Overrides += 1;
			const FString Kept = "|" + Owner + "|";
			if (!State.LastOverride.Contains(Kept))
			{
				State.LastOverride += Kept;
				ItoLog::Info("Authority", Owner + " (" + ModeName(Mode) + ") does not take the companion: " + Decided.Owner + " owns it"
					+ (Decided.Owner == State.Claim.Owner ? " and " + Owner + " only acts for it" : " this update"));
			}
		}
		State.Decision = Decided;
		if (!Recovery.IsEmpty())
			SetRecovery(State, Recovery);
		if (Decided.Owner != State.LoggedOwner)
		{
			ItoLog::Repeated("owner:" + State.LoggedOwner + ">" + Decided.Owner, "Authority", "companion behavior owner " + (State.LoggedOwner.IsEmpty() ? "none" : State.LoggedOwner) + " -> " + Decided.Owner
				+ " (" + ModeName(Decided.Mode) + ")");
			State.LoggedOwner = Decided.Owner;
			State.LastOverride = "";
		}
		if (Decided.bFollow != State.bLoggedFollow)
		{
			State.bLoggedFollow = Decided.bFollow;
			ItoLog::Repeated("follow:" + (Decided.bFollow ? "" : Decided.Owner), "Authority", Decided.bFollow ? "companion follow restored" : "companion follow suspended by " + Decided.Owner);
		}
	}

	void SetRecovery(UItoAuthorityState State, FString Reason)
	{
		State.RecoveryReason = Reason;
		State.RecoveryAt = Time::GetGameTimeSeconds();
	}

	void NoteRecovery(FString Reason)
	{
		UItoAuthorityState State = UItoAuthorityState::Get();
		if (State != nullptr)
			SetRecovery(State, Reason);
	}

	EItoCompanionMode PublishedMode()
	{
		UItoAuthorityState State = UItoAuthorityState::Get();
		return State != nullptr ? State.Decision.Mode : EItoCompanionMode::Exploration;
	}

	// HUD lines: empty strings are left out by the caller.
	void Describe(TArray<FString>& OutLines)
	{
		UItoAuthorityState State = UItoAuthorityState::Get();
		if (State == nullptr)
			return;
		const FItoDecision Decision = State.Decision;
		OutLines.Add("Companion Mode: " + ModeName(Decision.Mode));
		OutLines.Add("Behavior Owner: " + (Decision.Owner.IsEmpty() ? "none" : Decision.Owner)
			+ (Decision.Activity.IsEmpty() || Decision.Activity == Decision.Owner ? "" : ", Activity: " + Decision.Activity));
		OutLines.Add("Follow Allowed: " + (Decision.bFollow ? "yes" : "no") + ", Regroup Allowed: " + (Decision.bRegroup ? "yes" : "no"));
		if (HasClaim())
		{
			const FItoClaim Claim = State.Claim;
			if (!Claim.Boss.IsEmpty())
				OutLines.Add("Boss: " + Claim.Boss + ", Phase: " + Claim.Phase);
			OutLines.Add("Current Sequence: " + Claim.Sequence + ", Current Step: " + Claim.Step);
			OutLines.Add("Human Role: " + Claim.HumanRole + ", Companion Role: " + Claim.CompanionRole);
			OutLines.Add("Current Objective: " + Claim.Objective);
			if (!Claim.AutomaticAction.IsEmpty())
				OutLines.Add("Automatic Action: " + Claim.AutomaticAction);
			if (!Claim.Expected.IsEmpty())
				OutLines.Add("Expected Condition: " + Claim.Expected);
			if (!Claim.Completion.IsEmpty())
				OutLines.Add("Completion Condition: " + Claim.Completion);
			if (!Claim.RecoveryContext.IsEmpty())
				OutLines.Add("Recovery Context: " + Claim.RecoveryContext);
			if (Claim.bHasArea)
				OutLines.Add("Companion Area: " + (Claim.bCompanionInside ? "inside " : "outside ") + Claim.AreaName);
		}
		OutLines.Add("Companion Follow Suspended: " + (Decision.bFollow ? "no" : "yes"));
		// A reason from an older recovery (another area, an earlier fall) must not read as the current state.
		const float RecoveryAge = Time::GetGameTimeSeconds() - State.RecoveryAt;
		if (!State.RecoveryReason.IsEmpty() && (Decision.Mode == EItoCompanionMode::Recovery || RecoveryAge < 10.f))
			OutLines.Add("Recovery Reason: " + State.RecoveryReason);
		else if (!State.RecoveryReason.IsEmpty())
			OutLines.Add("Last Recovery: " + State.RecoveryReason + " (" + int(RecoveryAge) + " s ago)");
		if (!State.LastConfirmed.IsEmpty())
			OutLines.Add("Last Confirmed Action: " + State.LastConfirmed);
	}
}
