import ItTakesOne.ItoLog;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoAuthority;
import ItTakesOne.ItoHopscotch;
import Vino.Pickups.PlayerPickupComponent;

// The Greatest Show carries one marble through its mechanisms in this order.
enum EItoCircusStep
{
	None,
	DoubleRamp,
	HamsterWheels,
	Cannon,
	Monowheel,
	TrapezeRelay,
	Slingshot,
	Done
}

enum EItoWheelStep
{
	Idle,
	EnterWheel,
	RaiseWheel,
	PoundButton,
	HoldTop,
	TurnDown,
	Wait,
	Released
}

enum EItoTrapezeStep
{
	Idle,
	MarbleReady,
	HumanCarries,
	HumanOnThrower,
	CompanionSeated,
	BothSwinging,
	PhaseLocked,
	HumanThrew,
	Catching,
	CompanionHolds,
	DispenserThrow,
	Receptacle,
	Cleared
}

// The section's state outlives the character capabilities, so a character switch keeps the step, the marble and the roles.
class UItoCircusState : UObjectTickable
{
	EItoCircusStep Step = EItoCircusStep::None;
	FString SubStep = "";
	AActor Mechanism;
	FString HumanRole = "";
	FString CompanionRole = "";
	FString Marble = "";
	FString MarbleHolder = "";
	FString LastConfirmed = "";
	FString LastBlock = "";
	FString AttemptKey = "";
	int Attempts = 0;
	int BalloonPops = 0;
	int CannonFlights = 0;
	TArray<FString> Done;
	float StepAt = -100.f;
};

namespace UItoCircusState
{
	UItoCircusState Get()
	{
		return Cast<UItoCircusState>(Game::GetSingleton(UItoCircusState::StaticClass()));
	}
};

namespace ItoCircus
{
	const FString Owner = "Circus";
	// The wheel Blueprint locks or releases the marble within 5 degrees of either end.
	const float EndTolerance = 5.f;
	const float WheelSettle = 1.5f;
	const float BucketReach = 170.f;
	const float ButtonReach = 110.f;
	const float WheelReach = 120.f;
	const int MaxAttempts = 3;
	// The original catch is 140 uu from the hands; the companion's swing follows the human's by phase, not by a stick, so its
	// press comes inside a wider window and the original catch capability still pulls the marble in at its closest point.
	const float CatchReach = 320.f;
	const float SwingPosGain = 0.006f;
	const float SwingVelGain = 0.004f;
	const float PumpDead = 40.f;
	const float PhaseLock = 120.f;
	const float FuseReach = 160.f;
	// The original IsShitThrow: a throw from below 35 degrees of forward swing falls short.
	const float ThrowAmplitude = 35.f;
	// The monowheel's balance gains MovementInput per second and loses 0.45 per second, plus 1.3 times its own lean when it
	// leans forward (SlackLineMonoWheel.UpdateBalanceLevel).
	const float RideHold = 0.45f;
	const float RideLift = 1.3f;
	const float RideGain = 2.5f;

	FString StepName(EItoCircusStep Step)
	{
		if (Step == EItoCircusStep::DoubleRamp)
			return "Double marble ramp";
		if (Step == EItoCircusStep::HamsterWheels)
			return "Hamster wheels";
		if (Step == EItoCircusStep::Cannon)
			return "Circus cannon";
		if (Step == EItoCircusStep::Monowheel)
			return "Slackline monowheel";
		if (Step == EItoCircusStep::TrapezeRelay)
			return "Trapeze relay";
		if (Step == EItoCircusStep::Slingshot)
			return "Slingshot";
		if (Step == EItoCircusStep::Done)
			return "The Greatest Show complete";
		return "none";
	}

	FString WheelStepName(EItoWheelStep Step)
	{
		if (Step == EItoWheelStep::EnterWheel)
			return "enter wheel";
		if (Step == EItoWheelStep::RaiseWheel)
			return "raise wheel";
		if (Step == EItoWheelStep::PoundButton)
			return "pound button";
		if (Step == EItoWheelStep::HoldTop)
			return "hold top";
		if (Step == EItoWheelStep::TurnDown)
			return "turn down";
		if (Step == EItoWheelStep::Wait)
			return "wait for the human's wheel";
		if (Step == EItoWheelStep::Released)
			return "marble passed";
		return "idle";
	}

	FString TrapezeStepName(EItoTrapezeStep Step)
	{
		if (Step == EItoTrapezeStep::MarbleReady)
			return "1 marble on the throwing platform";
		if (Step == EItoTrapezeStep::HumanCarries)
			return "2 human carries the marble";
		if (Step == EItoTrapezeStep::HumanOnThrower)
			return "3 human on the throwing trapeze";
		if (Step == EItoTrapezeStep::CompanionSeated)
			return "4 companion on the catching trapeze";
		if (Step == EItoTrapezeStep::BothSwinging)
			return "5 both swinging";
		if (Step == EItoTrapezeStep::PhaseLocked)
			return "6 swings in phase";
		if (Step == EItoTrapezeStep::HumanThrew)
			return "7 human threw";
		if (Step == EItoTrapezeStep::Catching)
			return "8 companion catching";
		if (Step == EItoTrapezeStep::CompanionHolds)
			return "9 companion holds the marble";
		if (Step == EItoTrapezeStep::DispenserThrow)
			return "10 thrown to the dispenser";
		if (Step == EItoTrapezeStep::Receptacle)
			return "11 marble in the receptacle";
		if (Step == EItoTrapezeStep::Cleared)
			return "12 trapeze section cleared";
		return "0 idle";
	}

	bool AtEnd(float Angle, float End)
	{
		return Angle - End < EndTolerance && End - Angle < EndTolerance;
	}

	// Sign of the companion's push on its wheel: UpdateMoveDirection raises the angle along the wheel's right vector.
	float WheelPush(float Angle, float Target)
	{
		if (Angle < Target - WheelSettle)
			return 1.f;
		if (Angle > Target + WheelSettle)
			return -1.f;
		return 0.f;
	}

	// The companion's wheel is the one the human is not in. The entry wheel takes the marble from the clown tube at its top
	// end and hands it to the exit wheel at its bottom end; the exit wheel takes it at its top and releases it at its bottom.
	EItoWheelStep WheelStep(bool bInWheel, bool bOwnAtTop, bool bOwnIsEntry, bool bMarbleInOwn, bool bMarbleInOther, bool bOtherAtTop, bool bNeedsPound, bool bEntryAtTop, bool bPassed)
	{
		if (bPassed)
			return EItoWheelStep::Released;
		if (bMarbleInOwn)
		{
			if (!bInWheel)
				return EItoWheelStep::EnterWheel;
			if (bOwnIsEntry && !bOtherAtTop)
				return EItoWheelStep::HoldTop;
			return EItoWheelStep::TurnDown;
		}
		if (bMarbleInOther && bOwnIsEntry)
			return EItoWheelStep::Wait;
		if (!bOwnAtTop)
		{
			if (!bInWheel)
				return EItoWheelStep::EnterWheel;
			return EItoWheelStep::RaiseWheel;
		}
		if (bNeedsPound && !bMarbleInOther)
		{
			if (!bEntryAtTop)
				return EItoWheelStep::HoldTop;
			return EItoWheelStep::PoundButton;
		}
		if (!bInWheel)
			return EItoWheelStep::EnterWheel;
		return EItoWheelStep::HoldTop;
	}

	// The sequence from the original events of one throw: the first condition that holds names the step.
	EItoTrapezeStep TrapezeStep(bool bCleared, bool bEntered, bool bAirborne, bool bTowardDispenser, bool bCompanionHolds, bool bCatching, bool bLocked, bool bBothSwinging, bool bCompanionSeated, bool bHumanOnThrower, bool bHumanCarries, bool bReady)
	{
		if (bCleared)
			return EItoTrapezeStep::Cleared;
		if (bEntered)
			return EItoTrapezeStep::Receptacle;
		if (bAirborne && bTowardDispenser)
			return EItoTrapezeStep::DispenserThrow;
		if (bCompanionHolds)
			return EItoTrapezeStep::CompanionHolds;
		if (bCatching)
			return EItoTrapezeStep::Catching;
		if (bAirborne)
			return EItoTrapezeStep::HumanThrew;
		if (bBothSwinging && bLocked)
			return EItoTrapezeStep::PhaseLocked;
		if (bBothSwinging)
			return EItoTrapezeStep::BothSwinging;
		if (bCompanionSeated)
			return EItoTrapezeStep::CompanionSeated;
		if (bHumanOnThrower)
			return EItoTrapezeStep::HumanOnThrower;
		if (bHumanCarries)
			return EItoTrapezeStep::HumanCarries;
		if (bReady)
			return EItoTrapezeStep::MarbleReady;
		return EItoTrapezeStep::Idle;
	}

	// The reverse relay, the companion throwing to the human catcher, read in the same order.
	EItoTrapezeStep ThrowerRelayStep(bool bCleared, bool bEntered, bool bAirborne, bool bTowardDispenser, bool bHumanHolds, bool bHumanCatching, bool bLocked, bool bBothSwinging, bool bCompanionHolds, bool bCompanionOnThrower, bool bHumanOnCatcher, bool bReady)
	{
		if (bCleared)
			return EItoTrapezeStep::Cleared;
		if (bEntered)
			return EItoTrapezeStep::Receptacle;
		if (bAirborne && bTowardDispenser)
			return EItoTrapezeStep::DispenserThrow;
		if (bHumanHolds)
			return EItoTrapezeStep::CompanionHolds;
		if (bHumanCatching)
			return EItoTrapezeStep::Catching;
		if (bAirborne)
			return EItoTrapezeStep::HumanThrew;
		if (bCompanionHolds && bBothSwinging && bLocked)
			return EItoTrapezeStep::PhaseLocked;
		if (bCompanionHolds && bBothSwinging)
			return EItoTrapezeStep::BothSwinging;
		if (bCompanionHolds)
			return EItoTrapezeStep::CompanionSeated;
		if (bCompanionOnThrower)
			return EItoTrapezeStep::HumanOnThrower;
		if (bHumanOnCatcher)
			return EItoTrapezeStep::HumanCarries;
		if (bReady)
			return EItoTrapezeStep::MarbleReady;
		return EItoTrapezeStep::Idle;
	}

	FString TrapezeStepNameFor(EItoTrapezeStep Step, bool bCompanionThrows)
	{
		if (!bCompanionThrows)
			return TrapezeStepName(Step);
		if (Step == EItoTrapezeStep::HumanCarries)
			return "2 human on the catching trapeze";
		if (Step == EItoTrapezeStep::HumanOnThrower)
			return "3 companion on the throwing trapeze";
		if (Step == EItoTrapezeStep::CompanionSeated)
			return "4 companion holds the marble";
		if (Step == EItoTrapezeStep::HumanThrew)
			return "7 companion threw";
		if (Step == EItoTrapezeStep::Catching)
			return "8 human catching";
		if (Step == EItoTrapezeStep::CompanionHolds)
			return "9 human holds the marble";
		if (Step == EItoTrapezeStep::DispenserThrow)
			return "10 human threw to the dispenser";
		return TrapezeStepName(Step);
	}

	// The catcher without the marble and the thrower holding it follow the human's mirror; otherwise the companion pumps (the
	// catcher toward the dispenser, the thrower toward the marble on its platform).
	bool MirrorSwing(bool bCatchingEnd, bool bHolds, bool bHumanOnPartner)
	{
		if (!bHumanOnPartner)
			return false;
		if (bCatchingEnd)
			return !bHolds;
		return bHolds;
	}

	bool ThrowDue(float Amplitude, bool bInPhase, bool bHumanSwinging)
	{
		return bHumanSwinging && bInPhase && Amplitude >= ThrowAmplitude;
	}

	// The thrower takes the resting marble from its platform inside the original resting reach.
	bool GrabDue(bool bAirborne, bool bReady, bool bPickedUp, bool bWithinReach, bool bStarted)
	{
		return !bAirborne && bReady && !bPickedUp && bWithinReach && !bStarted;
	}

	// The companion rider's input: forward drive that holds the bike's balance level at upright.
	float RideInput(float Balance)
	{
		float Lift = 0.f;
		if (Balance > 0.f)
			Lift = Balance * RideLift;
		const float Raw = RideHold - Lift - Balance * RideGain;
		if (Raw > 1.f)
			return 1.f;
		if (Raw < -1.f)
			return -1.f;
		return Raw;
	}

	// The catcher's stick: it drives its trapeze toward the mirror of the human's (both swing toward each other together).
	float SwingInput(float Disp, float Vel, float TargetDisp, float TargetVel)
	{
		const float Raw = (TargetDisp - Disp) * SwingPosGain + (TargetVel - Vel) * SwingVelGain;
		if (Raw > 1.f)
			return 1.f;
		if (Raw < -1.f)
			return -1.f;
		return Raw;
	}

	// Pumping alone, in the direction of travel: from rest the first push is forward.
	float PumpInput(float Vel)
	{
		if (Vel < -PumpDead)
			return -1.f;
		return 1.f;
	}

	bool InPhase(float Disp, float TargetDisp)
	{
		return Disp - TargetDisp < PhaseLock && TargetDisp - Disp < PhaseLock;
	}

	// The thrown marble is caught on its way in, while it still approaches the catcher's hands.
	bool CatchDue(bool bAirborne, bool bTowardDispenser, bool bPickedUp, bool bStarted, float Distance, float Previous)
	{
		return bAirborne && !bTowardDispenser && !bPickedUp && !bStarted && Distance <= CatchReach && Distance < Previous;
	}

	// Identification: a carried marble names the step, then the mechanism the human sits in, then the current circus step.
	int EvidenceRank(bool bCarriesMarble, bool bInMechanism, bool bCurrentStep)
	{
		if (bCarriesMarble)
			return 3;
		if (bInMechanism)
			return 2;
		if (bCurrentStep)
			return 1;
		return 0;
	}

	// The mechanism catalog's cooperative class of each step.
	FString ClassOfStep(EItoCircusStep Step)
	{
		if (Step == EItoCircusStep::DoubleRamp)
			return "PushableAndPullableDoubleMarbleRamp";
		if (Step == EItoCircusStep::HamsterWheels)
			return "HamsterWheelActor";
		if (Step == EItoCircusStep::Cannon)
			return "CannonToShootMarbleActor";
		if (Step == EItoCircusStep::Monowheel)
			return "SlackLineWheel";
		if (Step == EItoCircusStep::TrapezeRelay)
			return "TrapezeActor";
		if (Step == EItoCircusStep::Slingshot)
			return "SlingShotActor";
		return "";
	}

	// The marble only moves forward: a step before the current one or already finished is no longer a candidate.
	bool StillAhead(EItoCircusStep Step, EItoCircusStep Current, bool bDone)
	{
		return Step != EItoCircusStep::None && Step != EItoCircusStep::Done && !bDone && int(Step) >= int(Current);
	}

	bool RetryAllowed(int Attempts)
	{
		return Attempts < MaxAttempts;
	}

	float Now()
	{
		return Time::GetGameTimeSeconds();
	}

	// One line per change: the step, the mechanism and both roles.
	void Assign(EItoCircusStep Step, AActor Mechanism, FString HumanRole, FString CompanionRole)
	{
		UItoCircusState State = UItoCircusState::Get();
		if (State == nullptr)
			return;
		const bool bChanged = State.Step != Step || State.Mechanism != Mechanism || State.CompanionRole != CompanionRole;
		if (State.Step != Step)
		{
			if (State.Step != EItoCircusStep::None)
				ItoLog::Info(Owner, "next step: " + StepName(State.Step) + " -> " + StepName(Step));
			State.Step = Step;
			State.SubStep = "";
			State.StepAt = Now();
			State.LastBlock = "";
			State.AttemptKey = "";
			State.Attempts = 0;
		}
		State.Mechanism = Mechanism;
		State.HumanRole = HumanRole;
		State.CompanionRole = CompanionRole;
		if (bChanged)
			ItoLog::Info(Owner, StepName(Step) + " assigned on " + ItoLog::Describe(Mechanism) + ": human " + HumanRole + ", companion " + CompanionRole);
	}

	// Posts the companion's part as a claim (Smart Follow and regroup suspended) and answers a pending Assist Puzzle with it.
	void Task(FString SubStep, FString Objective, FString Expected, FString Completion)
	{
		UItoCircusState State = UItoCircusState::Get();
		if (State == nullptr || State.Step == EItoCircusStep::None)
			return;
		if (State.SubStep != SubStep)
		{
			State.SubStep = SubStep;
			ItoLog::Info(Owner, StepName(State.Step) + " started " + SubStep + ": " + Objective);
		}
		ItoHopscotch::PostTask(StepName(State.Step), SubStep, State.HumanRole, State.CompanionRole, Objective, Expected, Completion,
			EItoCompanionMode::Puzzle, Owner);
		if (ItoAssist::PendingAssist() != 0)
		{
			State.Attempts = 0;
			ItoAssist::AcceptAssist(Owner, State.Mechanism, StepName(State.Step) + ", " + SubStep);
		}
	}

	void Confirm(FString What)
	{
		UItoCircusState State = UItoCircusState::Get();
		if (State == nullptr || State.LastConfirmed == What)
			return;
		State.LastConfirmed = What;
		State.LastBlock = "";
		ItoLog::Info(Owner, "confirmed: " + What);
		ItoAuthority::Confirm(What);
	}

	void Transfer(FString Marble, FString Holder, FString How)
	{
		UItoCircusState State = UItoCircusState::Get();
		if (State == nullptr || (State.Marble == Marble && State.MarbleHolder == Holder))
			return;
		State.Marble = Marble;
		State.MarbleHolder = Holder;
		ItoLog::Info(Owner, "transfer: " + Marble + " -> " + Holder + " (" + How + ")");
	}

	void Block(FString Why)
	{
		UItoCircusState State = UItoCircusState::Get();
		if (State == nullptr || State.LastBlock == Why)
			return;
		State.LastBlock = Why;
		ItoLog::Warning(Owner, StepName(State.Step) + " blocked: " + Why);
	}

	// A recovery or retry of the same point is allowed MaxAttempts times; the next attempt needs a new step or an Assist Puzzle.
	bool Attempt(FString Key, FString What)
	{
		UItoCircusState State = UItoCircusState::Get();
		if (State == nullptr)
			return false;
		if (State.AttemptKey != Key)
		{
			State.AttemptKey = Key;
			State.Attempts = 0;
		}
		if (!RetryAllowed(State.Attempts))
		{
			Block(What + ": " + State.Attempts + " attempts at the same point; waiting for the human or Assist Puzzle");
			return false;
		}
		State.Attempts += 1;
		ItoLog::Info(Owner, StepName(State.Step) + " attempt " + State.Attempts + "/" + MaxAttempts + ": " + What);
		return true;
	}

	void Finish(FString Result)
	{
		UItoCircusState State = UItoCircusState::Get();
		if (State == nullptr || State.Step == EItoCircusStep::None)
			return;
		Confirm(StepName(State.Step) + ": " + Result);
		ItoHopscotch::EndTask(StepName(State.Step), Result);
		State.SubStep = "";
		if (!State.Done.Contains(StepName(State.Step)))
			State.Done.Add(StepName(State.Step));
	}

	// Ends the step only while it is the current one, so a late event of an earlier mechanism cannot end a later step.
	void FinishStep(EItoCircusStep Step, FString Result)
	{
		UItoCircusState State = UItoCircusState::Get();
		if (State != nullptr && State.Step == Step)
			Finish(Result);
	}

	bool IsDone(EItoCircusStep Step)
	{
		UItoCircusState State = UItoCircusState::Get();
		return State != nullptr && State.Done.Contains(StepName(Step));
	}

	// The human leaves the step's mechanism with nothing confirmed: the claim ends and Smart Follow resumes.
	void Leave(EItoCircusStep Step, FString Why)
	{
		UItoCircusState State = UItoCircusState::Get();
		if (State == nullptr || State.Step != Step || State.SubStep.IsEmpty())
			return;
		ItoLog::Info(Owner, StepName(Step) + " paused at " + State.SubStep + ": " + Why);
		ItoHopscotch::EndTask(StepName(Step), "paused (" + Why + ")");
		State.SubStep = "";
	}

	void NoteBalloon(AActor Target)
	{
		UItoCircusState State = UItoCircusState::Get();
		if (State == nullptr)
			return;
		State.BalloonPops += 1;
		Confirm("balloon " + Target.Name.ToString() + " popped (pop " + State.BalloonPops + "): scoreboard, strongman and monowheel checkpoint");
		FinishStep(EItoCircusStep::Cannon, "balloon " + Target.Name.ToString() + " popped");
	}

	void NoteFlight(AHazePlayerCharacter Player, FVector At, bool bHit)
	{
		UItoCircusState State = UItoCircusState::Get();
		if (State == nullptr)
			return;
		State.CannonFlights += 1;
		ItoLog::Info(Owner, "cannon flight " + State.CannonFlights + " of " + ItoLog::PlayerName(Player) + " ended at " + ItoLog::Location(At)
			+ (bHit ? ": balloon hit" : ": no balloon hit; the original flight ends in a death and the cannon checkpoint respawn"));
	}

	bool CarriesPickup(AHazePlayerCharacter Player, AActor& OutPickup)
	{
		OutPickup = nullptr;
		UPlayerPickupComponent Pickup = Player != nullptr ? UPlayerPickupComponent::Get(Player) : nullptr;
		if (Pickup == nullptr || Pickup.CurrentPickup == nullptr)
			return false;
		OutPickup = Pickup.CurrentPickup;
		return true;
	}

	// The circus mechanism the evidence names, for the puzzle report and Assist Puzzle; null outside the circus.
	AActor ActiveMechanism(AHazePlayerCharacter Human, FString& OutReason)
	{
		UItoCircusState State = UItoCircusState::Get();
		OutReason = "";
		if (State == nullptr || State.Step == EItoCircusStep::None || State.Mechanism == nullptr || State.Mechanism.IsActorBeingDestroyed()
			|| IsDone(State.Step))
			return nullptr;
		AActor Carried;
		const bool bCarries = CarriesPickup(Human, Carried);
		const bool bInStep = !State.SubStep.IsEmpty();
		const int Rank = EvidenceRank(bCarries && State.Step == EItoCircusStep::TrapezeRelay, bInStep, true);
		if (Rank >= 3)
			OutReason = "the human carries " + Carried.Name.ToString() + " for the " + StepName(State.Step);
		else if (Rank == 2)
			OutReason = "circus step " + StepName(State.Step) + " at " + State.SubStep;
		else
			OutReason = "current circus step " + StepName(State.Step);
		return State.Mechanism;
	}

	bool Started()
	{
		UItoCircusState State = UItoCircusState::Get();
		return State != nullptr && State.Step != EItoCircusStep::None;
	}

	void AddAhead(TArray<FString>& Classes, EItoCircusStep Step)
	{
		UItoCircusState State = UItoCircusState::Get();
		if (State != nullptr && StillAhead(Step, State.Step, IsDone(Step)))
			Classes.Add(ClassOfStep(Step));
	}

	void ClassesAhead(TArray<FString>& Classes)
	{
		AddAhead(Classes, EItoCircusStep::DoubleRamp);
		AddAhead(Classes, EItoCircusStep::HamsterWheels);
		AddAhead(Classes, EItoCircusStep::Cannon);
		AddAhead(Classes, EItoCircusStep::Monowheel);
		AddAhead(Classes, EItoCircusStep::TrapezeRelay);
		AddAhead(Classes, EItoCircusStep::Slingshot);
	}

	FString Describe()
	{
		UItoCircusState State = UItoCircusState::Get();
		if (State == nullptr || State.Step == EItoCircusStep::None)
			return "";
		return StepName(State.Step) + (State.SubStep.IsEmpty() ? "" : " / " + State.SubStep) + " on " + ItoLog::Describe(State.Mechanism)
			+ "; human " + State.HumanRole + ", companion " + State.CompanionRole + "; marble " + (State.Marble.IsEmpty() ? "-" : State.Marble + " with " + State.MarbleHolder)
			+ "; pops " + State.BalloonPops + ", flights " + State.CannonFlights + (State.LastBlock.IsEmpty() ? "" : "; blocked: " + State.LastBlock);
	}
}
