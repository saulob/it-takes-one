import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import Cake.LevelSpecific.SnowGlobe.Magnetic.Launching.MagnetBasePad;

struct FItoPerch
{
	AMagnetBasePad Pad;
	float HeldAt = -100.f;
	float ReleasedAt = -100.f;
	bool bKept = false;
};

class UItoPerchState : UObjectTickable
{
	FItoPerch May;
	FItoPerch Cody;
};

namespace UItoPerchState
{
	UItoPerchState Get()
	{
		return Cast<UItoPerchState>(Game::GetSingleton(UItoPerchState::StaticClass()));
	}
};

// Who hangs on which magnet pad. The original perch lasts only while its button is held; a character the human does not control has
// no finger on it, so it stays until the puzzle or the companion's own position lets it go.
namespace ItoPerch
{
	const float Grace = 0.6f;

	FItoPerch SideOf(AHazePlayerCharacter Player)
	{
		UItoPerchState State = UItoPerchState::Get();
		if (State == nullptr || Player == nullptr)
			return FItoPerch();
		return Player.IsMay() ? State.May : State.Cody;
	}

	void SetSide(AHazePlayerCharacter Player, FItoPerch Side)
	{
		UItoPerchState State = UItoPerchState::Get();
		if (State == nullptr || Player == nullptr)
			return;
		if (Player.IsMay())
			State.May = Side;
		else
			State.Cody = Side;
	}

	AMagnetBasePad PadOf(AHazePlayerCharacter Player)
	{
		FItoPerch Side = SideOf(Player);
		return System::IsValid(Side.Pad) ? Side.Pad : nullptr;
	}

	void NoteOn(AHazePlayerCharacter Player, AMagnetBasePad Pad)
	{
		FItoPerch Side = SideOf(Player);
		Side.Pad = Pad;
		Side.HeldAt = Time::GetGameTimeSeconds();
		Side.ReleasedAt = -100.f;
		Side.bKept = false;
		SetSide(Player, Side);
	}

	void NoteOff(AHazePlayerCharacter Player)
	{
		FItoPerch Side = SideOf(Player);
		Side.Pad = nullptr;
		Side.bKept = false;
		SetSide(Player, Side);
	}

	// A puzzle step needs this character where it hangs; refreshed every tick.
	void Hold(AHazePlayerCharacter Player)
	{
		FItoPerch Side = SideOf(Player);
		if (Side.Pad == nullptr)
			return;
		Side.HeldAt = Time::GetGameTimeSeconds();
		SetSide(Player, Side);
	}

	// The same as letting go of the button: off a wall pad the original jump follows.
	void LeavePad(AHazePlayerCharacter Player)
	{
		FItoPerch Side = SideOf(Player);
		if (Side.Pad == nullptr)
			return;
		Side.ReleasedAt = Time::GetGameTimeSeconds();
		Side.bKept = false;
		SetSide(Player, Side);
	}

	bool IsLetGo(AHazePlayerCharacter Player)
	{
		return Time::GetGameTimeSeconds() - SideOf(Player).ReleasedAt < Grace;
	}

	bool Stays(bool bCompanion, bool bHeld, bool bReleased, bool bKept, bool bPresses)
	{
		if (bReleased)
			return false;
		return bCompanion ? bHeld : bKept && !bPresses;
	}

	// Asked by the original perch on every tick its own button is up or down. After a switch the human's own press takes over.
	bool Keeps(AHazePlayerCharacter Player, bool bPresses)
	{
		if (!ItoSolo::IsSessionActive())
			return false;
		FItoPerch Side = SideOf(Player);
		if (Side.Pad == nullptr)
			return false;
		const float Now = Time::GetGameTimeSeconds();
		const bool bCompanion = ItoSolo::IsCompanion(Player);
		const bool bReleased = IsLetGo(Player);
		const bool bHeld = Now - Side.HeldAt < Grace || ItoAssist::HoldsPosition(Player);
		const bool bStays = Stays(bCompanion, bHeld, bReleased, Side.bKept, bPresses);
		if (bCompanion)
			Side.bKept = bStays;
		else if (bPresses)
		{
			Side.bKept = false;
			Side.HeldAt = Now;
		}
		SetSide(Player, Side);
		return bStays;
	}

	FString Describe()
	{
		AMagnetBasePad MayPad = PadOf(Game::GetMay());
		AMagnetBasePad CodyPad = PadOf(Game::GetCody());
		return "May on " + (MayPad != nullptr ? ItoLog::Describe(MayPad) : "no pad") + ", Cody on " + (CodyPad != nullptr ? ItoLog::Describe(CodyPad) : "no pad");
	}
}
