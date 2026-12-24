import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;

// Breakable dungeon doors the solo human attacks; the companion helps until the door reports its own death.
class UItoCastleDoorState : UObjectTickable
{
	AActor Door;
	float LastHit = -100.f;
	bool bDestroyed = false;
	int Destroyed = 0;
};

namespace UItoCastleDoorState
{
	UItoCastleDoorState Get()
	{
		return Cast<UItoCastleDoorState>(Game::GetSingleton(UItoCastleDoorState::StaticClass()));
	}
};

namespace ItoCastleDoors
{
	// The companion keeps attacking this long after the human's last hit, so a pause to dodge does not end the help.
	const float HitMemory = 4.f;

	bool IsDoor(AActor Enemy)
	{
		return Enemy != nullptr && System::GetPathName(Enemy.Class).Contains("BreakableWall");
	}

	void NoteHit(AActor Enemy, AActor Source)
	{
		UItoCastleDoorState State = UItoCastleDoorState::Get();
		if (State == nullptr || !ItoSolo::IsSessionActive() || !IsDoor(Enemy) || !ItoSolo::IsHuman(Cast<AHazePlayerCharacter>(Source)))
			return;
		if (State.Door != Enemy)
		{
			State.Door = Enemy;
			State.bDestroyed = false;
			ItoLog::Info("CastleDoor", "human attacks " + ItoLog::Describe(Enemy) + "; the companion helps until it breaks");
		}
		State.LastHit = Time::GetGameTimeSeconds();
	}

	void NoteKilled(AActor Enemy)
	{
		UItoCastleDoorState State = UItoCastleDoorState::Get();
		if (State == nullptr || State.Door != Enemy || State.bDestroyed)
			return;
		State.bDestroyed = true;
		State.Destroyed += 1;
		ItoLog::Info("CastleDoor", ItoLog::Describe(Enemy) + " destroyed; the companion stops attacking and follows");
	}

	AActor Target()
	{
		UItoCastleDoorState State = UItoCastleDoorState::Get();
		if (State == nullptr || State.Door == nullptr || State.bDestroyed || State.Door.IsActorBeingDestroyed() || State.Door.bHidden
			|| Time::GetGameTimeSeconds() - State.LastHit > HitMemory || !ItoSolo::IsSessionActive())
			return nullptr;
		return State.Door;
	}

	const FString DungeonActors = "/Game/Maps/PlayRoom/Dungeon/Castle_Dungeon_BP.Castle_Dungeon_BP:PersistentLevel.";
	const FString BlinkDoorName = "BP_CastleDoor15";
	const float RoomHeight = 300.f;

	// BP_PressurePlate_CodyBlinkDoor, reached only through Cody's blink across the bars, opens BP_CastleDoor15 and turns off
	// BlockingVolume_CodyBlinkDoor in the west doorway: both are read here, so only that plate's own event opens the way.
	AActor OpenBlinkDoor()
	{
		AActor Door = DungeonActor(BlinkDoorName);
		ABlockingVolume Blocker = Cast<ABlockingVolume>(DungeonActor("BlockingVolume_CodyBlinkDoor"));
		if (Door == nullptr || Blocker == nullptr || Blocker.BrushComponent == nullptr)
			return nullptr;
		return Blocker.BrushComponent.GetCollisionEnabled() == ECollisionEnabled::NoCollision ? Door : nullptr;
	}

	AActor DungeonActor(FString ActorName)
	{
		return Cast<AActor>(FindObject(nullptr, DungeonActors + ActorName));
	}

	// Offsets from the door's pivot (cooked Castle_Dungeon_BP and _Geo): the bars run 177-230 uu south of it from its x to
	// 870 uu east; the barred room lies north of them, the plate room south.
	bool InBarredRoom(FVector Offset)
	{
		return Offset.X > 30.f && Offset.X < 900.f && Offset.Y > -170.f && Offset.Y < 430.f && FMath::Abs(Offset.Z) < RoomHeight;
	}

	bool InPlateRoom(FVector Offset)
	{
		return Offset.X > 0.f && Offset.X < 1700.f && Offset.Y < -240.f && Offset.Y > -1000.f && FMath::Abs(Offset.Z) < RoomHeight;
	}

	// West through the opened door, south along the corridor, east through the doorway in line with the plate.
	bool BlinkDoorRoute(AHazePlayerCharacter Companion, AHazePlayerCharacter Human, TArray<FVector>& OutRoute)
	{
		OutRoute.Empty();
		AActor Door = OpenBlinkDoor();
		if (Door == nullptr || Companion == nullptr || Human == nullptr || !ItoSolo::IsSessionActive())
			return false;
		const FVector Origin = Door.ActorLocation;
		if (!InBarredRoom(Companion.ActorLocation - Origin) || !InPlateRoom(Human.ActorLocation - Origin))
			return false;
		const float Height = Companion.ActorLocation.Z;
		AddWaypoint(OutRoute, Origin, 437.f, 173.f, Height);
		AddWaypoint(OutRoute, Origin, 187.f, 148.f, Height);
		AddWaypoint(OutRoute, Origin, -63.f, 148.f, Height);
		AddWaypoint(OutRoute, Origin, -313.f, 148.f, Height);
		AddWaypoint(OutRoute, Origin, -313.f, -702.f, Height);
		AddWaypoint(OutRoute, Origin, -113.f, -702.f, Height);
		AddWaypoint(OutRoute, Origin, 187.f, -702.f, Height);
		return true;
	}

	void AddWaypoint(TArray<FVector>& Route, FVector Origin, float X, float Y, float Height)
	{
		Route.Add(FVector(Origin.X + X, Origin.Y + Y, Height));
	}

	bool BlinkDoorHolds(AHazePlayerCharacter Human)
	{
		AActor Door = OpenBlinkDoor();
		return Door != nullptr && Human != nullptr && InPlateRoom(Human.ActorLocation - Door.ActorLocation);
	}

	FString Describe()
	{
		UItoCastleDoorState State = UItoCastleDoorState::Get();
		if (State == nullptr || State.Door == nullptr)
			return "";
		return (Target() != nullptr ? "assisting " : "last ") + State.Door.Name.ToString() + (State.bDestroyed ? " (destroyed)" : "")
			+ ", doors destroyed " + State.Destroyed;
	}
}
