import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoCoop;
import ItTakesOne.ItoRecall;
import Vino.PlayerHealth.PlayerHealthStatics;

// The Dungeon giant doll chase: the crusher posts its roller front every tick while it runs.
class UItoCastleChaseState : UObjectTickable
{
	AActor Crusher;
	FVector Front;
	FVector Forward;
	float Posted = -100.f;
	float LastRescueMay = -100.f;
	float LastRescueCody = -100.f;
	int Rescues = 0;
	int Deaths = 0;
	FString LastEvent = "";
	bool bLoggedStart = false;
};

namespace UItoCastleChaseState
{
	UItoCastleChaseState Get()
	{
		return Cast<UItoCastleChaseState>(Game::GetSingleton(UItoCastleChaseState::StaticClass()));
	}
};

namespace ItoCastleChase
{
	const float PostLapse = 0.5f;
	const float RescueInterval = 0.3f;
	// The companion keeps this far ahead of the roller front; closer counts as danger and starts the regroup.
	const float DangerMargin = 400.f;

	float Now()
	{
		return Time::GetGameTimeSeconds();
	}

	void NoteCrusher(AActor Crusher, FVector Front, FVector Forward)
	{
		UItoCastleChaseState State = UItoCastleChaseState::Get();
		if (State == nullptr || !ItoSolo::IsSessionActive())
			return;
		if (!State.bLoggedStart || Now() - State.Posted > 5.f)
		{
			State.bLoggedStart = true;
			ItoLog::Info("CastleChase", "giant doll chase running (" + ItoLog::Describe(Crusher) + "): close follow, survival first; Infinite Health "
				+ (ItoConfig::IsOn(ItoConfig::InfiniteHealth) ? "protects both characters from the doll" : "off, the original death and respawn apply"));
		}
		State.Crusher = Crusher;
		State.Front = Front;
		State.Forward = Forward;
		State.Posted = Now();
	}

	bool IsActive()
	{
		UItoCastleChaseState State = UItoCastleChaseState::Get();
		return State != nullptr && ItoSolo::IsSessionActive() && State.Crusher != nullptr && Now() - State.Posted < PostLapse;
	}

	// Distance ahead of the roller front along the chase direction; negative is inside the roller's reach.
	float Lead(FVector Location)
	{
		UItoCastleChaseState State = UItoCastleChaseState::Get();
		if (State == nullptr)
			return 0.f;
		FVector Offset = Location - State.Front;
		Offset.Z = 0.f;
		return Offset.DotProduct(State.Forward);
	}

	// The companion is about to be caught while the human is safely ahead: the regroup moves it to the human.
	bool CompanionInDanger(AHazePlayerCharacter Companion)
	{
		if (!IsActive() || Companion == nullptr || Companion.OtherPlayer == nullptr || IsPlayerDead(Companion) || IsPlayerDead(Companion.OtherPlayer))
			return false;
		return Lead(Companion.ActorLocation) < DangerMargin && Lead(Companion.OtherPlayer.ActorLocation) > DangerMargin;
	}

	// The doors the human passed close behind the chase, so a destination needs a clear
	// line to the human and must lie ahead of the roller.
	bool IsSafeDestination(AHazePlayerCharacter Companion, FVector Location, FVector& OutSpot, FString& OutWhy)
	{
		AHazePlayerCharacter Human = Companion.OtherPlayer;
		if (Human == nullptr)
		{
			OutWhy = "no human";
			return false;
		}
		if (Lead(Location) < DangerMargin)
		{
			OutWhy = "within the giant doll's reach";
			return false;
		}
		return ItoRecall::ValidateSpot(Companion, Companion.MovementWorldUp, Human.ActorLocation, Location, "", true, OutSpot, OutWhy);
	}

	bool SpotBesideHuman(AHazePlayerCharacter Companion, FVector& OutSpot, FString& OutWhy)
	{
		UItoCastleChaseState State = UItoCastleChaseState::Get();
		if (!IsActive() || Companion == nullptr || Companion.OtherPlayer == nullptr)
		{
			OutWhy = "no chase";
			return false;
		}
		const FVector Side = Companion.MovementWorldUp.CrossProduct(State.Forward).GetSafeNormal();
		TArray<FVector> Offsets;
		Offsets.Add(Side * 200.f);
		Offsets.Add(Side * -200.f);
		Offsets.Add(State.Forward * 200.f);
		Offsets.Add(State.Forward * 200.f + Side * 200.f);
		Offsets.Add(State.Forward * 200.f - Side * 200.f);
		Offsets.Add(State.Forward * -150.f);
		for (const FVector& Offset : Offsets)
		{
			if (IsSafeDestination(Companion, Companion.OtherPlayer.ActorLocation + Offset, OutSpot, OutWhy))
				return true;
		}
		return false;
	}

	// The roller's kill box asks before each KillPlayer. True: the kill is replaced (rescue with Infinite Health, or the
	// companion's original death crumb, which its blocked death would otherwise ignore). False: the original kill runs.
	bool ReplacesKill(AHazePlayerCharacter Player, AActor Crusher)
	{
		if (Player == nullptr || !ItoSolo::IsSessionActive() || IsPlayerDead(Player))
			return false;
		UItoCastleChaseState State = UItoCastleChaseState::Get();
		if (State == nullptr)
			return false;
		if (ItoConfig::IsOn(ItoConfig::InfiniteHealth))
		{
			Rescue(Player, State);
			return true;
		}
		if (!ItoSolo::IsCompanion(Player))
		{
			NoteDeath(Player, State, "caught by the giant doll");
			return false;
		}
		if (ItoCoop::TakeOriginalDeath(Player, Crusher, "caught by the giant doll with Infinite Health off"))
			NoteDeath(Player, State, "caught by the giant doll (original death)");
		return true;
	}

	void NoteDeath(AHazePlayerCharacter Player, UItoCastleChaseState State, FString Why)
	{
		State.Deaths += 1;
		State.LastEvent = ItoLog::PlayerName(Player) + " " + Why;
		ItoLog::Info("CastleChase", State.LastEvent + "; the game's death and respawn run");
	}

	// Infinite Health: the caught character lands ahead of the roller on validated floor with no wall (a closed door) on the way.
	void Rescue(AHazePlayerCharacter Player, UItoCastleChaseState State)
	{
		const float Last = Player.IsMay() ? State.LastRescueMay : State.LastRescueCody;
		if (Now() - Last < RescueInterval)
			return;
		if (Player.IsMay())
			State.LastRescueMay = Now();
		else
			State.LastRescueCody = Now();
		const FVector Up = Player.MovementWorldUp;
		const FVector Side = Up.CrossProduct(State.Forward).GetSafeNormal();
		const FVector Anchor = FVector(State.Front.X, State.Front.Y, Player.ActorLocation.Z);
		TArray<float> Ahead;
		Ahead.Add(350.f);
		Ahead.Add(600.f);
		Ahead.Add(900.f);
		TArray<float> Across;
		Across.Add(0.f);
		Across.Add(300.f);
		Across.Add(-300.f);
		FString Why = "";
		for (float Distance : Ahead)
		{
			for (float Offset : Across)
			{
				FVector Spot;
				if (!ItoRecall::ValidateSpot(Player, Up, Anchor, Anchor + State.Forward * Distance + Side * Offset, "", true, Spot, Why))
					continue;
				Player.TeleportActor(Spot, State.Forward.Rotation());
				State.Rescues += 1;
				State.LastEvent = ItoLog::PlayerName(Player) + " rescued ahead of the roller (Infinite Health)";
				ItoLog::Info("CastleChase", State.LastEvent + " at " + ItoLog::Location(Spot) + "; rescue " + State.Rescues);
				return;
			}
		}
		ItoLog::Limited("castle-rescue:" + ItoLog::PlayerName(Player), 5.f, "CastleChase", ItoLog::PlayerName(Player)
			+ " spared by Infinite Health but no safe floor ahead of the roller yet (" + Why + "); retrying");
	}

	FString Describe()
	{
		UItoCastleChaseState State = UItoCastleChaseState::Get();
		if (State == nullptr || State.Crusher == nullptr)
			return "";
		return (IsActive() ? "running" : "idle") + ", rescues " + State.Rescues + ", deaths " + State.Deaths
			+ (State.LastEvent.IsEmpty() ? "" : ", last: " + State.LastEvent);
	}
}
