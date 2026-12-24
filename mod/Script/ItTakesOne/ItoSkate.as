import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoConfig;
import Vino.Movement.Components.MovementComponent;
import Cake.LevelSpecific.SnowGlobe.IceSkating.IceSkatingComponent;

class UItoSkateState : UObjectTickable
{
	int Jumps = 0;
	int Extra = 0;
	float JumpedAt = -100.f;
	FString Refused = "none";
};

namespace UItoSkateState
{
	UItoSkateState Get()
	{
		return Cast<UItoSkateState>(Game::GetSingleton(UItoSkateState::StaticClass()));
	}
};

// Skating replaces the normal jumps with its own two; the jump options reach the human through them.
namespace ItoSkate
{
	bool IsSkating(AHazePlayerCharacter Player)
	{
		UIceSkatingComponent Skates = UIceSkatingComponent::Get(Player);
		return Skates != nullptr && Skates.bIsIceSkating;
	}

	// The original gives one jump in the air until the next landing.
	bool JumpsAgain(AHazePlayerCharacter Player)
	{
		return ItoSolo::IsHuman(Player) && ItoConfig::IsOn(ItoConfig::InfiniteJump);
	}

	// Height grows with the square of the impulse.
	float ExtraImpulse(AHazePlayerCharacter Player, float Original)
	{
		if (!ItoSolo::IsHuman(Player))
			return 0.f;
		return Original * (FMath::Sqrt(ItoConfig::Factor(ItoConfig::JumpHeight)) - 1.f);
	}

	void NoteJump(AHazePlayerCharacter Player, bool bInAir, bool bAgain)
	{
		UItoSkateState State = UItoSkateState::Get();
		if (State == nullptr || !ItoSolo::IsHuman(Player))
			return;
		if (!bInAir)
		{
			State.Jumps = 0;
			State.Extra = 0;
		}
		State.Jumps += 1;
		State.Extra += bAgain ? 1 : 0;
		State.JumpedAt = Time::GetGameTimeSeconds();
		State.Refused = "none";
		if (bAgain && State.Extra == 1)
			ItoLog::Info("Jump", ItoLog::PlayerName(Player) + " jumps again in the air on skates: Infinite Jump");
	}

	// Why the original skating jumps do not answer now, in the order they ask.
	FString Refusal(AHazePlayerCharacter Player)
	{
		UIceSkatingComponent Skates = UIceSkatingComponent::Get(Player);
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		if (Skates == nullptr || Movement == nullptr || !Skates.bIsIceSkating)
			return "not skating";
		if (!Skates.IsAbleToJump())
			return "right after the last jump";
		if (!Movement.CanCalculateMovement())
			return "a scripted or special movement holds the character";
		return Skates.IsInputPaused() ? "a boost launch holds the input" : "none";
	}

	// Called on a press, before the skating jumps of the same frame answer it.
	void NotePress(AHazePlayerCharacter Player)
	{
		UItoSkateState State = UItoSkateState::Get();
		const FString Why = Refusal(Player);
		if (State == nullptr || State.Refused == Why)
			return;
		State.Refused = Why;
		if (Why != "none")
			ItoLog::Info("Jump", "skating jump not taken: " + Why);
	}

	FString Counts()
	{
		UItoSkateState State = UItoSkateState::Get();
		if (State == nullptr)
			return "none";
		return "" + State.Jumps + " skating jump(s), " + State.Extra + " extra" + (State.Refused == "none" ? "" : ", last refusal: " + State.Refused);
	}

	FString Describe(AHazePlayerCharacter Player)
	{
		if (Player == nullptr || !IsSkating(Player))
			return "not skating";
		return "skating at " + int(UHazeMovementComponent::Get(Player).Velocity.Size()) + " uu/s; " + Counts() + "; jump block: " + Refusal(Player);
	}
}
