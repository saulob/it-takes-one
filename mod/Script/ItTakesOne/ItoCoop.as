import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoContext;
import ItTakesOne.ItoInteractiveSequence;
import Vino.PlayerHealth.PlayerHealthStatics;
import Vino.PlayerHealth.PlayerHealthComponent;

class UItoCoopState : UObjectTickable
{
	AHazePlayerCharacter GliderHuman;
	AActor SharedGlider;
	float GliderInput = 0.f;
	int GliderFrame = -2;
	bool bGliderMirrorNoted = false;
	AActor CodyVehicle;
	AActor MayVehicle;
	FString CodyRole = "";
	FString MayRole = "";
	bool bCodyAttached = false;
	bool bMayAttached = false;
	UObject LastNoted;
	float LastNotedTime = -100.f;
};

enum EItoRetiredSeat
{
	Keep,
	OriginalJumpOff,
	Detach
}

namespace UItoCoopState
{
	UItoCoopState Get()
	{
		return Cast<UItoCoopState>(Game::GetSingleton(UItoCoopState::StaticClass()));
	}
};

// Shared gate of the cooperative families: the human's own action on an original mechanism also performs the companion's
// part through the same original path, or counts for both players.
namespace ItoCoop
{
	const FString FrogRider = "frog rider";

	bool IsAvailable(AHazePlayerCharacter Player)
	{
		return Player != nullptr && !IsPlayerDead(Player) && (!Player.bIsControlledByCutscene || ItoInteractiveSequence::IsPlayable(Player));
	}

	// A direct simplification of a mechanism holds with Automatic Companion off: the companion neither walks nor decides.
	bool Simplifies(UObject Mechanism, FString Family)
	{
		return Mechanism != nullptr && !Game::IsInLoadingScreen() && ItoSolo::ShouldAdapt(Mechanism, Family);
	}

	// The companion's CanDie block keeps hazards off it, but a mechanism whose only exit is death (the pinball ball) must still
	// end for it through the same death crumb and respawn.
	bool TakeOriginalDeath(AHazePlayerCharacter Player, UObject Mechanism, FString Why)
	{
		if (Player == nullptr || !Player.HasControl() || IsPlayerDead(Player) || !ItoSolo::IsCompanion(Player))
			return false;
		UPlayerHealthComponent Health = UPlayerHealthComponent::Get(Player);
		if (Health == nullptr)
			return false;
		ItoLog::Info("Coop", ItoLog::PlayerName(Player) + " leaves " + ItoLog::Describe(Mechanism) + " through its original death and respawn: " + Why);
		Health.LeaveDeathCrumb(TSubclassOf<UPlayerDeathEffect>());
		return true;
	}

	// The companion can still carry out its part of a mechanism's rule (see CompanionPartFor).
	bool CanDoPart(AHazePlayerCharacter Player, UObject Mechanism, FString Family)
	{
		return ItoSolo::IsCompanion(Player) && Mechanism != nullptr && !Game::IsInLoadingScreen()
			&& IsAvailable(Player) && IsAvailable(Player.OtherPlayer) && ItoSolo::ShouldAdapt(Mechanism, Family);
	}

	bool CanDrive(AHazePlayerCharacter Player, UObject Mechanism, FString Family)
	{
		return CanDoPart(Player, Mechanism, Family) && (ItoConfig::IsOn(ItoConfig::AutoCompanion) || ItoAssist::IsAssistWindowOpen());
	}

	void EndGlider(AHazePlayerCharacter Player)
	{
		UItoCoopState State = UItoCoopState::Get();
		if (State == nullptr || State.GliderHuman != Player)
			return;
		State.GliderHuman = nullptr;
		State.SharedGlider = nullptr;
		State.GliderInput = 0.f;
		State.GliderFrame = -2;
		State.bGliderMirrorNoted = false;
	}

	// The two user capabilities can tick in either order.
	float GliderAxis(AHazePlayerCharacter Player, AActor Vehicle, float Original)
	{
		UItoCoopState State = UItoCoopState::Get();
		if (State == nullptr || Vehicle == nullptr || Player == nullptr || Player.OtherPlayer == nullptr
			|| Player.GetAttachParentActor() != Vehicle || Player.OtherPlayer.GetAttachParentActor() != Vehicle)
			return Original;
		const int Frame = int(Time::GetFrameNumber());
		if (ItoSolo::IsHuman(Player))
		{
			State.GliderHuman = Player;
			State.SharedGlider = Vehicle;
			State.GliderFrame = Frame;
			State.GliderInput = Original;
			return Original;
		}
		if (!CanDrive(Player, Vehicle, "Glider"))
			return Original;
		if (State.SharedGlider != Vehicle || State.GliderHuman != Player.OtherPlayer
			|| State.GliderFrame > Frame || Frame - State.GliderFrame > 1)
			return 0.f;
		if (ItoAssist::PendingAssist() != 0 && State.GliderInput != 0.f)
			ItoAssist::AcceptAssist("Glider", Vehicle, "sharing lateral input");
		if (!State.bGliderMirrorNoted && State.GliderInput != 0.f)
		{
			State.bGliderMirrorNoted = true;
			ItoLog::Info("Glider", "companion " + ItoLog::PlayerName(Player) + " shifts its weight with the human's stick on " + ItoLog::Describe(Vehicle)
				+ " (roll follows the average of both hanging positions)");
		}
		return State.GliderInput;
	}

	// The companion when the human's action should also be done for it; null otherwise. bActs marks a companion action
	// (seating, pressing, firing): with Automatic Companion off it runs only in the Assist Puzzle window; a rule change only
	// needs the solo gates.
	AHazePlayerCharacter CompanionFor(UObject Mechanism, AHazePlayerCharacter Player, FString Family, FString Note, bool bActs = true)
	{
		if (!ItoSolo::IsHuman(Player) || !ItoSolo::ShouldAdapt(Mechanism, Family))
			return nullptr;
		const bool bRequested = bActs && !ItoConfig::IsOn(ItoConfig::AutoCompanion);
		if (bRequested && !ItoAssist::IsAssistWindowOpen())
			return nullptr;
		AHazePlayerCharacter Companion = Player.OtherPlayer;
		if (Mechanism == nullptr || Game::IsInLoadingScreen() || !IsAvailable(Companion) || !IsAvailable(Player))
			return nullptr;
		if (bActs && ItoAssist::IsBusy() && !ItoAssist::Owns(Mechanism))
			return nullptr;
		ItoAssist::ReportMechanism(Mechanism, Family, Family, Note);
		if (bRequested)
			ItoAssist::AcceptAssist(Family, Mechanism, Note);
		NoteHumanAction(Player, Mechanism, Family);
		return Companion;
	}

	// The companion's part in a mechanism's own single-player rule (a seat taken or a press made through the original
	// interaction) belongs to the rule, so it holds with Automatic Companion off and without Assist Puzzle.
	AHazePlayerCharacter CompanionPartFor(UObject Mechanism, AHazePlayerCharacter Player, FString Family, FString Note)
	{
		if (ItoAssist::IsBusy() && !ItoAssist::Owns(Mechanism))
			return nullptr;
		AHazePlayerCharacter Companion = CompanionFor(Mechanism, Player, Family, Note, false);
		if (Companion != nullptr && !ItoConfig::IsOn(ItoConfig::AutoCompanion) && ItoAssist::IsAssistWindowOpen())
			ItoAssist::AcceptAssist(Family, Mechanism, Note);
		return Companion;
	}

	// Per-tick callers would flood the context, so a mechanism is noted again only after a pause.
	void NoteHumanAction(AHazePlayerCharacter Player, UObject Mechanism, FString Family)
	{
		UItoCoopState State = UItoCoopState::Get();
		const float Now = Time::GetRealTimeSeconds();
		if (State == nullptr || (State.LastNoted == Mechanism && Now - State.LastNotedTime < 5.f))
		{
			if (State != nullptr)
				State.LastNotedTime = Now;
			return;
		}
		State.LastNoted = Mechanism;
		State.LastNotedTime = Now;
		ItoContext::NoteInteraction(Player, Cast<AActor>(Mechanism), Family);
	}

	// A rule that waits for both players counts the human alone; no companion action is involved.
	bool HumanCountsForBoth(UObject Mechanism, AHazePlayerCharacter Player, FString Family)
	{
		if (!ItoSolo::IsHuman(Player) || !ItoSolo::ShouldAdapt(Mechanism, Family))
			return false;
		if (!IsAvailable(Player) || Game::IsInLoadingScreen())
			return false;
		ItoAssist::ReportMechanism(Mechanism, Family, Family, "the human counts as both players");
		return true;
	}

	// The human of a solo session, when one of the two given players is it and the family is adapted here.
	AHazePlayerCharacter HumanOf(UObject Mechanism, FString Family)
	{
		AHazePlayerCharacter Human = ItoSolo::GetHuman();
		if (!IsAvailable(Human) || Game::IsInLoadingScreen() || !ItoSolo::IsHuman(Human) || !ItoSolo::ShouldAdapt(Mechanism, Family))
			return nullptr;
		return Human;
	}

	// Seats taken in vehicles and rides the solo adapters put a character in, so Recall, Hold and Smart Follow leave it there.
	// bAttached: the seat lasts while the character stays attached to the vehicle, so a seat left by any path clears itself.
	void EnterSeat(AHazePlayerCharacter Player, AActor Vehicle, FString Role, bool bAttached = false)
	{
		UItoCoopState State = UItoCoopState::Get();
		if (State == nullptr || Player == nullptr || !ItoSolo::IsSessionActive())
			return;
		if (Player.IsCody())
		{
			State.CodyVehicle = Vehicle;
			State.CodyRole = Role;
			State.bCodyAttached = bAttached;
		}
		else
		{
			State.MayVehicle = Vehicle;
			State.MayRole = Role;
			State.bMayAttached = bAttached;
		}
		ItoLog::Info("Seat", ItoLog::PlayerName(Player) + " " + Role + " of " + ItoLog::Describe(Vehicle));
	}

	// Vehicle: clear the seat only while it still belongs to that vehicle.
	void LeaveSeat(AHazePlayerCharacter Player, AActor Vehicle = nullptr)
	{
		UItoCoopState State = UItoCoopState::Get();
		if (State == nullptr || Player == nullptr)
			return;
		const FString Role = Player.IsCody() ? State.CodyRole : State.MayRole;
		if (Role.IsEmpty())
			return;
		if (Vehicle != nullptr && Vehicle != (Player.IsCody() ? State.CodyVehicle : State.MayVehicle))
			return;
		if (Player.IsCody())
		{
			State.CodyVehicle = nullptr;
			State.CodyRole = "";
		}
		else
		{
			State.MayVehicle = nullptr;
			State.MayRole = "";
		}
		ItoLog::Info("Seat", ItoLog::PlayerName(Player) + " left the " + Role + " seat");
	}

	FString SeatOf(AHazePlayerCharacter Player, AActor& OutVehicle)
	{
		OutVehicle = nullptr;
		UItoCoopState State = UItoCoopState::Get();
		if (State == nullptr || Player == nullptr)
			return "";
		AActor Vehicle = Player.IsCody() ? State.CodyVehicle : State.MayVehicle;
		FString Role = Player.IsCody() ? State.CodyRole : State.MayRole;
		if (Role.IsEmpty() || Vehicle == nullptr || Vehicle.IsActorBeingDestroyed())
			return "";
		const bool bAttached = Player.IsCody() ? State.bCodyAttached : State.bMayAttached;
		if (bAttached && Player.GetAttachParentActor() != Vehicle)
			return "";
		OutVehicle = Vehicle;
		return Role;
	}

	// A level hides the vehicle it retires; an attachment that outlives it is stale, not a ride.
	bool IsRetired(AActor Vehicle)
	{
		return Vehicle != nullptr && Vehicle.bHidden;
	}

	// The level releases a rider through the rider's own capability; without that capability the original detach is the only path left.
	EItoRetiredSeat RetiredSeatStep(bool bSolo, bool bRetired, bool bAttached, bool bControllerActive)
	{
		if (!bSolo || !bRetired || !bAttached)
			return EItoRetiredSeat::Keep;
		return bControllerActive ? EItoRetiredSeat::OriginalJumpOff : EItoRetiredSeat::Detach;
	}
}
