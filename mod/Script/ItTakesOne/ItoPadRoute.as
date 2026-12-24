import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoPerch;
import ItTakesOne.ItoMagnetCoop;
import ItTakesOne.ItoSnowCannon;
import ItTakesOne.ItoBigWheel;
import Cake.LevelSpecific.SnowGlobe.Magnetic.Launching.MagnetBasePad;
import Vino.LevelSpecific.Snowglobe.SnowGlobeMagnetRotatingComponent;

class UItoPadRouteState : UObjectTickable
{
	TArray<AMagnetBasePad> Pads;
	float ListedAt = -100.f;

	AMagnetBasePad Pad;
	AActor Turner;
	bool bCrossing = false;
	bool bTurning = false;
	float AskedAt = -100.f;
	float StartedAt = -100.f;
	float FailedAt = -100.f;

	FString Step = "";
	FVector Goal;
	FString LastMove = "none";
	FString Outcome = "none";
};

namespace UItoPadRouteState
{
	UItoPadRouteState Get()
	{
		return Cast<UItoPadRouteState>(Game::GetSingleton(UItoPadRouteState::StaticClass()));
	}
};

// Magnet pads away from the wheel and the ice wall: the flipping pads of the forest, where one character turns them for the other,
// and the pads a companion can take by itself before it is regrouped.
namespace ItoPadRoute
{
	const FString TurnerClass = "BP_SnowGlobe_Forest_MagnetFlipper_C";
	const float FacesUp = 0.7f;
	const float FacesDown = -0.5f;
	const float ListEvery = 3.f;
	const float PadReach = 2300.f;
	const float WalkReach = 1200.f;
	const float LevelSlack = 260.f;
	const float MinGain = 300.f;
	const float LaunchGain = 600.f;
	const float LaunchClimb = 250.f;
	const float RetryAfter = 20.f;
	const float AskedFor = 1.f;
	const float WaitsUnder = 600.f;
	const float StandsOver = 450.f;

	// ------------------------------------------------------------------ rules

	// A pad of the character's own color lies on the ground and throws it up; worth it only for a human higher up and not next to it.
	bool Launches(bool bSamePole, float FacingZ, float WalkTo, float Level, float ToHuman, float HumanAbove)
	{
		return bSamePole && FacingZ > 0.85f && WalkTo < WalkReach && FMath::Abs(Level) < LevelSlack && ToHuman < PadReach * 2.f && HumanAbove > LaunchClimb;
	}

	// One of the other color pulls the character in from its front side.
	bool Pulls(bool bSamePole, float InFront, float Reach, float Gain)
	{
		return !bSamePole && InFront > 0.f && Reach < PadReach && Gain > MinGain;
	}

	// The turned position is the one the pad does not rest in.
	bool NeedsTurn(bool bWantUp, bool bUpNow, bool bTurnedNow)
	{
		const bool bUpAtRest = bUpNow != bTurnedNow;
		return bWantUp != bUpAtRest;
	}

	// Hanging on a pad that moves: off as soon as it starts to carry the character away from where it wants to go.
	bool LeavesMoving(float Now, float Nearest, float First)
	{
		return Nearest < First - MinGain && Now > Nearest + 100.f;
	}

	// ------------------------------------------------------------------ live pads

	const TArray<AMagnetBasePad>& Pads(UItoPadRouteState State)
	{
		if (Time::GetRealTimeSeconds() - State.ListedAt < ListEvery)
			return State.Pads;
		State.ListedAt = Time::GetRealTimeSeconds();
		State.Pads.Empty();
		TArray<AActor> Actors;
		Gameplay::GetAllActorsOfClass(AMagnetBasePad::StaticClass(), Actors);
		for (AActor Actor : Actors)
		{
			AMagnetBasePad Pad = Cast<AMagnetBasePad>(Actor);
			if (Pad != nullptr && !Pad.IsShotByCannon())
				State.Pads.Add(Pad);
		}
		return State.Pads;
	}

	float FacingOf(AMagnetBasePad Pad)
	{
		return Pad.ActorForwardVector.Z;
	}

	bool IsOwnPole(AMagnetBasePad Pad, AHazePlayerCharacter Player)
	{
		return (Pad.Polarity == EMagnetPolarity::Plus_Red) == Player.IsCody();
	}

	AActor TurnerOf(AActor Part)
	{
		AActor Actor = Part;
		for (int Depth = 0; Actor != nullptr && Depth < 4; Depth++)
		{
			if (ItoMagnetCoop::ClassNameOf(Actor) == TurnerClass)
				return Actor;
			Actor = Actor.GetAttachParentActor();
		}
		return nullptr;
	}

	// The turner's pad that pulls this character in.
	AMagnetBasePad PerchOn(UItoPadRouteState State, AActor Turner, AHazePlayerCharacter Player)
	{
		for (AMagnetBasePad Pad : Pads(State))
		{
			if (System::IsValid(Pad) && !IsOwnPole(Pad, Player) && TurnerOf(Pad) == Turner)
				return Pad;
		}
		return nullptr;
	}

	// The best pad from where the companion stands, or nothing: pads the wheel, the wall or a turner work are left to those puzzles.
	AMagnetBasePad PadToward(UItoPadRouteState State, AHazePlayerCharacter Companion, FVector Human)
	{
		const FVector At = Companion.ActorLocation;
		const float Left = At.Distance(Human);
		AMagnetBasePad Best = nullptr;
		float BestScore = 0.f;
		for (AMagnetBasePad Pad : Pads(State))
		{
			if (!System::IsValid(Pad) || Pad.bHidden || Pad == ItoPerch::PadOf(Companion.OtherPlayer))
				continue;
			const FVector Gap = At - Pad.ActorLocation;
			const float Gain = Left - Pad.ActorLocation.Distance(Human);
			const bool bOwn = IsOwnPole(Pad, Companion);
			const bool bLaunch = Launches(bOwn, FacingOf(Pad), Gap.Size2D(), Gap.Z, Pad.ActorLocation.Distance(Human), Human.Z - Pad.ActorLocation.Z);
			if (!bLaunch && !Pulls(bOwn, Gap.DotProduct(Pad.ActorForwardVector), Gap.Size(), Gain))
				continue;
			const float Score = bLaunch ? LaunchGain + FMath::Max(Gain, 0.f) : Gain;
			if (Score <= BestScore)
				continue;
			Best = Pad;
			BestScore = Score;
		}
		return Best;
	}

	bool IsRunning()
	{
		UItoPadRouteState State = UItoPadRouteState::Get();
		return State != nullptr && (State.bCrossing || State.bTurning);
	}

	// Asked by Smart Follow before it regroups a companion without a walkable way: true while the pads still have a try for it.
	bool Takes(AHazePlayerCharacter Companion, AHazePlayerCharacter Human)
	{
		UItoPadRouteState State = UItoPadRouteState::Get();
		if (State == nullptr || ItoSnowCannon::IsEngaged() || ItoBigWheel::IsEngaged())
			return false;
		if (State.bCrossing)
			return true;
		const float Now = Time::GetGameTimeSeconds();
		if (Now - State.FailedAt < RetryAfter || PadToward(State, Companion, Human.ActorLocation) == nullptr)
			return false;
		State.AskedAt = Now;
		return true;
	}

	bool CarriesRider(AHazePlayerCharacter Player)
	{
		UItoPadRouteState State = UItoPadRouteState::Get();
		return State != nullptr && State.bCrossing && ItoSolo::IsCompanion(Player);
	}

	FString Describe()
	{
		UItoPadRouteState State = UItoPadRouteState::Get();
		if (State == nullptr)
			return "none";
		const FString Last = "; last move: " + State.LastMove + "; last outcome: " + State.Outcome;
		if (!IsRunning())
			return "idle; " + ItoPerch::Describe() + Last;
		FString Line = (State.Step.IsEmpty() ? "active" : State.Step) + "; " + (State.bCrossing ? "the companion crosses" : "the companion turns the pads");
		if (System::IsValid(State.Pad))
			Line += " by " + ItoLog::Describe(State.Pad) + ", facing " + FacingOf(State.Pad);
		if (System::IsValid(State.Turner))
			Line += "; turner " + ItoLog::Describe(State.Turner);
		return Line + "; next point " + ItoLog::Location(State.Goal) + "; " + ItoPerch::Describe() + Last;
	}
}
