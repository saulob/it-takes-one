import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoContext;
import ItTakesOne.ItoMechanisms;
import Vino.Pierceables.PierceableComponent;
import Peanuts.Aiming.AutoAimTarget;
import Vino.Movement.Components.MovementComponent;

// A hammer and nail mechanism of the catalog, loaded in the world, with the pose it rests in.
struct FItoWeaponMechanism
{
	UPROPERTY()
	AActor Actor;
	UPROPERTY()
	FItoWeaponRow Row;
	UPROPERTY()
	USceneComponent Part;
	UPROPERTY()
	FVector RestLocation;
	UPROPERTY()
	FVector RestForward;
	UPROPERTY()
	FVector RestUp;
	UPROPERTY()
	float Peak = 0.f;
	UPROPERTY()
	float LastOffset = 0.f;
	UPROPERTY()
	bool bRising = false;
	UPROPERTY()
	bool bReleased = false;
	UPROPERTY()
	bool bHeld = false;
	UPROPERTY()
	float HeldAt = 0.f;
	UPROPERTY()
	float Away = 0.f;
	UPROPERTY()
	FString Why = "";
};

class UItoHammerNailState : UObjectTickable
{
	TArray<FItoWeaponMechanism> Mechanisms;
	float NextScan = -100.f;
	int Holds = 0;
};

namespace UItoHammerNailState
{
	UItoHammerNailState Get()
	{
		return Cast<UItoHammerNailState>(Game::GetSingleton(UItoHammerNailState::StaticClass()));
	}
};

// Solo: a hammer and nail mechanism that needs Cody's nail to stay where May's hammer put it is held through its own
// Pierced event, with the mechanism itself as the piercer (a virtual nail). The Blueprint then runs its original nailed
// branch (hold the timeline, stop the machine, run the linked sinker, fire LastBridgeNailed) and its Unpierced branch on
// release. Real nails stack on the same component without changing that: Pierced and Unpierced fire only for the first
// and the last piercer.
namespace ItoHammerNail
{
	const float ScanInterval = 1.f;
	// A degree of rotation weighs like ten units of lift: the swivel plank turns 180 degrees, the bellows lift 750-1340 uu.
	const float DegreeWeight = 10.f;
	const float MinDeviation = 30.f;
	const float PeakDrop = 0.02f;
	const float RideLeaveDepth = 250.f;
	const float RideLeaveRadius = 1500.f;
	const float RideLeaveTime = 4.f;
	const float FarDistance = 6000.f;
	const float FarTime = 10.f;
	const float SwitchReach = 1800.f;
	const float SwitchLeave = 4000.f;
	const float SwitchLeaveTime = 10.f;
	const float MachineReach = 1500.f;
	const float MachineLeave = 3000.f;
	const float MachineLeaveTime = 3.f;
	const float AssistReach = 3500.f;

	float Now()
	{
		return Time::GetGameTimeSeconds();
	}

	bool IsLift(FItoWeaponRow Row)
	{
		return Row.Family == "HammerHold" || Row.Family == "NailHold";
	}

	bool IsNailOnly(FItoWeaponRow Row)
	{
		return Row.Family == "NailSwitch" || Row.Family == "NailStop";
	}

	bool IsHammerTarget(FItoWeaponRow Row)
	{
		return Row.Family == "HammerHold" || Row.Family == "HammerLever" || Row.Family == "HammerBoost";
	}

	USceneComponent PartNamed(AActor Actor, FString Name)
	{
		if (Name.IsEmpty())
			return Actor.RootComponent;
		TArray<USceneComponent> Parts;
		Actor.GetComponentsByClass(Parts);
		for (USceneComponent Part : Parts)
		{
			if (Part != nullptr && Part.GetName() == Name)
				return Part;
		}
		return nullptr;
	}

	UPrimitiveComponent PrimitiveOf(FItoWeaponMechanism Mechanism)
	{
		UPrimitiveComponent Prim = Cast<UPrimitiveComponent>(Mechanism.Part);
		if (Prim != nullptr)
			return Prim;
		TArray<UPrimitiveComponent> Prims;
		Mechanism.Actor.GetComponentsByClass(Prims);
		return Prims.Num() > 0 ? Prims[0] : nullptr;
	}

	void Rest(FItoWeaponMechanism& Mechanism)
	{
		Mechanism.RestLocation = Mechanism.Part.WorldLocation;
		Mechanism.RestForward = Mechanism.Part.ForwardVector;
		Mechanism.RestUp = Mechanism.Part.UpVector;
		Mechanism.Peak = 0.f;
		Mechanism.LastOffset = 0.f;
		Mechanism.bRising = false;
		Mechanism.bReleased = false;
	}

	float Deviation(FItoWeaponMechanism Mechanism)
	{
		if (Mechanism.Part == nullptr)
			return 0.f;
		const float Turn = FMath::Max(Math::DotToDegrees(Mechanism.Part.ForwardVector.DotProduct(Mechanism.RestForward)),
			Math::DotToDegrees(Mechanism.Part.UpVector.DotProduct(Mechanism.RestUp)));
		return Mechanism.Part.WorldLocation.Distance(Mechanism.RestLocation) + Turn * DegreeWeight;
	}

	// The swivel plank enables its auto-aim targets only inside its nail window; a mechanism without them is always open.
	bool IsNailWindowOpen(AActor Actor)
	{
		TArray<UAutoAimTargetComponent> Targets;
		Actor.GetComponentsByClass(Targets);
		if (Targets.Num() == 0)
			return true;
		for (UAutoAimTargetComponent Target : Targets)
		{
			if (Target != nullptr && Target.bIsAutoAimEnabled)
				return true;
		}
		return false;
	}

	bool IsPiercedByOthers(AActor Actor)
	{
		UPierceableComponent Pierceable = UPierceableComponent::Get(Actor);
		return Pierceable != nullptr && Pierceable.IsPierced() && !Pierceable.IsPiercedBy(Actor);
	}

	FString Name(FItoWeaponMechanism Mechanism)
	{
		return Mechanism.Row.Actor + " (" + Mechanism.Row.Family + " " + Mechanism.Row.Role + ")";
	}

	void Scan(UItoHammerNailState State)
	{
		State.NextScan = Now() + ScanInterval;
		UItoMechanismCatalogState Catalog = ItoMechanisms::Catalog();
		if (Catalog == nullptr)
			return;
		for (int Index = State.Mechanisms.Num() - 1; Index >= 0; --Index)
		{
			AActor Actor = State.Mechanisms[Index].Actor;
			if (!System::IsValid(Actor) || Actor.IsActorBeingDestroyed())
			{
				ItoLog::Info("HammerNail", State.Mechanisms[Index].Row.Actor + " unloaded" + (State.Mechanisms[Index].bHeld ? " while held" : ""));
				State.Mechanisms.RemoveAt(Index);
			}
		}
		for (const FItoWeaponRow& Row : Catalog.Weapons)
		{
			AActor Actor = Cast<AActor>(FindObject(nullptr, ItoMechanisms::PlacedPath(Row.Level, Row.Actor)));
			if (Actor == nullptr || Actor.IsActorBeingDestroyed() || Find(Actor) >= 0)
				continue;
			FItoWeaponMechanism Mechanism;
			Mechanism.Actor = Actor;
			Mechanism.Row = Row;
			Mechanism.Part = PartNamed(Actor, Row.Moving);
			if (Mechanism.Part == nullptr)
			{
				ItoLog::Limited("hammernail:part:" + Row.Actor, 60.f, "HammerNail", Row.Actor + " has no component " + Row.Moving + "; left unadapted");
				continue;
			}
			Rest(Mechanism);
			State.Mechanisms.Add(Mechanism);
			ItoLog::Info("HammerNail", "loaded " + Name(Mechanism) + " at " + ItoLog::Location(Actor.ActorLocation) + ", useful pose: "
				+ (Row.Useful.IsEmpty() ? "none" : Row.Useful) + "; " + Row.Adaptation);
		}
	}

	int Find(AActor Actor)
	{
		UItoHammerNailState State = UItoHammerNailState::Get();
		if (State == nullptr || Actor == nullptr)
			return -1;
		for (int Index = 0; Index < State.Mechanisms.Num(); ++Index)
		{
			if (State.Mechanisms[Index].Actor == Actor)
				return Index;
		}
		return -1;
	}

	bool Hold(FItoWeaponMechanism& Mechanism, FString Why)
	{
		UPierceableComponent Pierceable = UPierceableComponent::Get(Mechanism.Actor);
		if (Pierceable == nullptr || Pierceable.IsPierced())
			return false;
		FHitResult Hit;
		Pierceable.PushPiercingEvent(Mechanism.Actor, Mechanism.Actor, PrimitiveOf(Mechanism), Hit);
		Mechanism.Peak = FMath::Max(Mechanism.Peak, Deviation(Mechanism));
		Mechanism.bHeld = true;
		Mechanism.bReleased = false;
		Mechanism.bRising = false;
		Mechanism.HeldAt = Now();
		Mechanism.Away = 0.f;
		Mechanism.Why = Why;
		UItoHammerNailState State = UItoHammerNailState::Get();
		if (State != nullptr)
			State.Holds += 1;
		ItoLog::Info("HammerNail", "hold " + Name(Mechanism) + " through its Pierced event: " + Why);
		ItoContext::NoteCompleted(Mechanism.Row.Actor + " held: " + Why);
		return true;
	}

	void Release(FItoWeaponMechanism& Mechanism, FString Why)
	{
		if (!Mechanism.bHeld)
			return;
		Mechanism.bHeld = false;
		Mechanism.Away = 0.f;
		Mechanism.bReleased = true;
		Mechanism.bRising = false;
		Mechanism.LastOffset = Mechanism.Peak;
		UPierceableComponent Pierceable = System::IsValid(Mechanism.Actor) ? UPierceableComponent::Get(Mechanism.Actor) : nullptr;
		if (Pierceable != nullptr)
			Pierceable.PushUnpiercingEvent(Mechanism.Actor);
		ItoLog::Info("HammerNail", "release " + Name(Mechanism) + " through its Unpierced event after " + int(Now() - Mechanism.HeldAt) + " s: " + Why);
	}

	void ReleaseAll(FString Why)
	{
		UItoHammerNailState State = UItoHammerNailState::Get();
		if (State == nullptr)
			return;
		for (FItoWeaponMechanism& Mechanism : State.Mechanisms)
			Release(Mechanism, Why);
	}

	bool IsHeld(AActor Actor)
	{
		UItoHammerNailState State = UItoHammerNailState::Get();
		const int Index = Find(Actor);
		return Index >= 0 && State.Mechanisms[Index].bHeld;
	}

	// The human is still on, above or level with the held part, or near enough to come back to it.
	bool StillNeeded(FItoWeaponMechanism Mechanism, AHazePlayerCharacter Human)
	{
		const FVector Part = Mechanism.Part.WorldLocation;
		const float Horizontal = Math::ConstrainVectorToPlane(Human.ActorLocation - Part, FVector::UpVector).Size();
		if (Human.ActorLocation.Distance(Part) > FarDistance)
			return false;
		if (Mechanism.Row.Role == "Ride")
		{
			UHazeMovementComponent Movement = UHazeMovementComponent::Get(Human);
			const bool bGrounded = Movement != nullptr && Movement.IsGrounded();
			return !(bGrounded && Horizontal < RideLeaveRadius && Human.ActorLocation.Z < Part.Z - RideLeaveDepth);
		}
		return true;
	}

	void UpdateLift(FItoWeaponMechanism& Mechanism, AHazePlayerCharacter Human, float DeltaTime)
	{
		if (Mechanism.bHeld)
		{
			Mechanism.LastOffset = Deviation(Mechanism);
			const bool bFar = Human.ActorLocation.Distance(Mechanism.Part.WorldLocation) > FarDistance;
			Mechanism.Away = StillNeeded(Mechanism, Human) ? 0.f : Mechanism.Away + DeltaTime;
			if (Mechanism.Away >= (bFar ? FarTime : RideLeaveTime))
				Release(Mechanism, bFar ? "the human is more than " + int(FarDistance) + " uu away" : "the human went back down below it");
			return;
		}
		if (IsPiercedByOthers(Mechanism.Actor))
			return;
		const float Offset = Deviation(Mechanism);
		if (Offset > Mechanism.LastOffset + 1.f)
			Mechanism.bRising = true;
		else if (Offset < Mechanism.LastOffset - 1.f)
			Mechanism.bRising = false;
		Mechanism.LastOffset = Offset;
		if (Mechanism.bReleased)
		{
			// After Unpierced the mechanism descends from the peak; that descent is not a new rise. Rearm only once it
			// returned below the useful part of the peak or started a new rise from there.
			const float Rearm = Mechanism.Peak > 0.f ? Mechanism.Peak * 0.8f : MinDeviation;
			if (Offset >= Rearm && !Mechanism.bRising)
				return;
			Mechanism.bReleased = false;
			if (!Mechanism.bRising)
				return;
		}
		if (Offset < MinDeviation)
		{
			Mechanism.bRising = false;
			return;
		}
		if (Mechanism.bRising)
		{
			if (Offset > Mechanism.Peak)
				Mechanism.Peak = Offset;
			return;
		}
		if (Mechanism.Peak <= 0.f || Offset > Mechanism.Peak - FMath::Max(3.f, Mechanism.Peak * PeakDrop)
			|| !IsNailWindowOpen(Mechanism.Actor))
			return;
		Hold(Mechanism, "its original motion peaked (" + int(Mechanism.Peak) + " units from rest)");
	}

	float NearestLinked(FItoWeaponMechanism Mechanism, AHazePlayerCharacter Human)
	{
		float Best = Human.ActorLocation.Distance(Mechanism.Actor.ActorLocation);
		FString Rest = Mechanism.Row.Links;
		FString Head = "";
		FString Tail = "";
		while (!Rest.IsEmpty())
		{
			FString Link = Rest;
			Rest = "";
			if (Link.Split(",", Head, Tail))
			{
				Link = Head;
				Rest = Tail;
			}
			AActor Linked = ItoMechanisms::LevelActor(Mechanism.Actor, Link);
			if (Linked != nullptr)
				Best = FMath::Min(Best, Human.ActorLocation.Distance(Linked.ActorLocation));
		}
		return Best;
	}

	// Nail-only mechanisms: the human May cannot nail, so the one she is at is held while she needs it.
	void UpdateNailOnly(FItoWeaponMechanism& Mechanism, AHazePlayerCharacter Human, float DeltaTime)
	{
		const bool bSwitch = Mechanism.Row.Family == "NailSwitch";
		const float Distance = NearestLinked(Mechanism, Human);
		if (Mechanism.bHeld)
		{
			Mechanism.Away = Distance > (bSwitch ? SwitchLeave : MachineLeave) ? Mechanism.Away + DeltaTime : 0.f;
			if (Mechanism.Away >= (bSwitch ? SwitchLeaveTime : MachineLeaveTime))
				Release(Mechanism, "the human May left it");
			return;
		}
		if (Human.IsMay() && Distance <= (bSwitch ? SwitchReach : MachineReach) && !IsPiercedByOthers(Mechanism.Actor))
			Hold(Mechanism, "the human May is " + int(Distance) + " uu from it or its linked platform; companion Cody's nail is virtual");
	}

	void Update(AHazePlayerCharacter Human, float DeltaTime)
	{
		UItoHammerNailState State = UItoHammerNailState::Get();
		if (State == nullptr)
			return;
		if (Human == nullptr || !ItoSolo::IsSessionActive())
		{
			ReleaseAll("the solo session ended");
			return;
		}
		if (Now() >= State.NextScan)
			Scan(State);
		for (FItoWeaponMechanism& Mechanism : State.Mechanisms)
		{
			if (!System::IsValid(Mechanism.Actor) || Mechanism.Part == nullptr)
				continue;
			if (!ItoSolo::ShouldAdapt(Mechanism.Actor, "HammerNail"))
			{
				Release(Mechanism, "adaptation HammerNail is off");
				continue;
			}
			if (IsLift(Mechanism.Row))
				UpdateLift(Mechanism, Human, DeltaTime);
			else if (IsNailOnly(Mechanism.Row))
				UpdateNailOnly(Mechanism, Human, DeltaTime);
		}
	}

	// Assist Puzzle and the companion's own initiative: Cody's part of a mechanism, done now without a thrown nail.
	bool NailNow(AActor Actor, FString Why, FString& OutReason)
	{
		UItoHammerNailState State = UItoHammerNailState::Get();
		const int Index = Find(Actor);
		if (State == nullptr || Index < 0)
		{
			OutReason = "not a loaded hammer and nail mechanism";
			return false;
		}
		FItoWeaponMechanism& Mechanism = State.Mechanisms[Index];
		if (Mechanism.bHeld)
		{
			OutReason = Mechanism.Row.Actor + " is already held";
			return false;
		}
		if (IsLift(Mechanism.Row) && Deviation(Mechanism) < MinDeviation)
		{
			OutReason = Mechanism.Row.Actor + " rests in place; it is held at the peak after it is hammered";
			return false;
		}
		if (!IsNailWindowOpen(Actor))
		{
			OutReason = Mechanism.Row.Actor + " is outside its nail window";
			return false;
		}
		if (!Hold(Mechanism, Why))
		{
			OutReason = Mechanism.Row.Actor + " is already pierced or has no pierceable component";
			return false;
		}
		return true;
	}

	// The loaded mechanism nearest the human, for Assist Puzzle, the HUD and the puzzle report.
	bool Nearest(AHazePlayerCharacter Human, float Reach, FItoWeaponMechanism& Out)
	{
		UItoHammerNailState State = UItoHammerNailState::Get();
		if (State == nullptr || Human == nullptr)
			return false;
		float Best = Reach;
		bool bFound = false;
		for (const FItoWeaponMechanism& Mechanism : State.Mechanisms)
		{
			if (!System::IsValid(Mechanism.Actor))
				continue;
			const float Distance = NearestLinked(Mechanism, Human);
			if (Distance < Best)
			{
				Best = Distance;
				Out = Mechanism;
				bFound = true;
			}
		}
		return bFound;
	}

	bool NearestRole(AHazePlayerCharacter Human, FString Role, float Reach, FItoWeaponMechanism& Out)
	{
		UItoHammerNailState State = UItoHammerNailState::Get();
		if (State == nullptr || Human == nullptr)
			return false;
		float Best = Reach;
		bool bFound = false;
		for (const FItoWeaponMechanism& Mechanism : State.Mechanisms)
		{
			if (!System::IsValid(Mechanism.Actor) || Mechanism.Row.Role != Role)
				continue;
			const float Distance = Human.ActorLocation.Distance(Mechanism.Actor.ActorLocation);
			if (Distance < Best)
			{
				Best = Distance;
				Out = Mechanism;
				bFound = true;
			}
		}
		return bFound;
	}

	bool IsBoss(AActor Actor)
	{
		UItoHammerNailState State = UItoHammerNailState::Get();
		const int Index = Find(Actor);
		return Index >= 0 && State.Mechanisms[Index].Row.Role == "Boss";
	}

	UPrimitiveComponent PrimitiveNamed(AActor Actor, FString Name)
	{
		return Actor != nullptr ? Cast<UPrimitiveComponent>(PartNamed(Actor, Name)) : nullptr;
	}

	bool IsAtRest(FItoWeaponMechanism Mechanism)
	{
		if (Mechanism.bHeld || IsPiercedByOthers(Mechanism.Actor))
			return false;
		return !IsLift(Mechanism.Row) || Deviation(Mechanism) < MinDeviation;
	}

	FString StateOf(FItoWeaponMechanism Mechanism)
	{
		if (Mechanism.bHeld)
			return "held " + int(Now() - Mechanism.HeldAt) + " s (" + Mechanism.Why + ")";
		if (IsPiercedByOthers(Mechanism.Actor))
			return "nailed by Cody";
		if (IsLift(Mechanism.Row))
			return Deviation(Mechanism) < MinDeviation ? "at rest" : "moving (" + int(Deviation(Mechanism)) + " from rest)";
		return "idle";
	}

	FString Describe(AHazePlayerCharacter Human)
	{
		FItoWeaponMechanism Mechanism;
		if (!Nearest(Human, AssistReach, Mechanism))
			return "";
		return Name(Mechanism) + ": " + StateOf(Mechanism) + (Mechanism.Row.Links.IsEmpty() ? "" : ", drives " + Mechanism.Row.Links);
	}

	// One line per loaded mechanism within Reach of the human, nearest first, for the puzzle report.
	void Around(AHazePlayerCharacter Human, float Reach, TArray<FString>& Out)
	{
		UItoHammerNailState State = UItoHammerNailState::Get();
		if (State == nullptr || Human == nullptr)
			return;
		TArray<float> Distances;
		for (const FItoWeaponMechanism& Mechanism : State.Mechanisms)
		{
			if (!System::IsValid(Mechanism.Actor))
				continue;
			const float Distance = NearestLinked(Mechanism, Human);
			if (Distance > Reach)
				continue;
			int At = 0;
			while (At < Distances.Num() && Distances[At] <= Distance)
				At += 1;
			Distances.Insert(Distance, At);
			Out.Insert(ItoLog::Describe(Mechanism.Actor) + " class " + Mechanism.Row.Class + " at " + ItoLog::Location(Mechanism.Actor.ActorLocation) + ", "
				+ int(Distance) + " uu; family " + Mechanism.Row.Family + " " + Mechanism.Row.Role + "; state: " + StateOf(Mechanism) + "; useful: "
				+ (Mechanism.Row.Useful.IsEmpty() ? "n/a" : Mechanism.Row.Useful) + "; drives: " + (Mechanism.Row.Links.IsEmpty() ? "none" : Mechanism.Row.Links)
				+ "; coop: " + Mechanism.Row.Dependency + "; solo: " + Mechanism.Row.Adaptation + "; companion: " + Mechanism.Row.Companion, At);
		}
	}

	FString AdapterOf(AActor Actor)
	{
		UItoHammerNailState State = UItoHammerNailState::Get();
		const int Index = Find(Actor);
		if (Index < 0)
			return "";
		return "HammerNail " + State.Mechanisms[Index].Row.Family + ": " + State.Mechanisms[Index].Row.Adaptation;
	}

	int HeldCount()
	{
		UItoHammerNailState State = UItoHammerNailState::Get();
		int Count = 0;
		if (State != nullptr)
		{
			for (const FItoWeaponMechanism& Mechanism : State.Mechanisms)
				Count += Mechanism.bHeld ? 1 : 0;
		}
		return Count;
	}
}
