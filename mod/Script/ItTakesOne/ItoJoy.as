import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import Cake.LevelSpecific.Garden.Greenhouse.Joy;
import Cake.LevelSpecific.Garden.Greenhouse.JoyButtonMashBlob;
import Cake.LevelSpecific.Garden.Greenhouse.BossRoomSubmersibleSoil;
import Vino.Movement.Grinding.GrindSpline;
import Vino.Movement.Grinding.UserGrindComponent;

enum EItoJoyStep
{
	Combat,
	WaterSoil,
	EnterSoil,
	TakeControl,
	Mash,
	Exposed
}

class UItoJoyState : UObjectTickable
{
	AJoy Joy;
	ABossRoomSubmersibleSoil Soil;
	AGrindspline Rail;
	TArray<AJoyButtonMashBlob> Blobs;
	float ScanAt = -100.f;
	float SeenAt = -100.f;
	EItoJoyStep Step = EItoJoyStep::Combat;
	AJoyButtonMashBlob Watched;
	int WatchedHealth = 0;
	int Swings = 0;
	int Hits = 0;
	int Damage = 0;
	FString Action = "";
	FString Waiting = "";
	FString Logged = "";
	FString LoggedWaiting = "";
};

namespace UItoJoyState
{
	UItoJoyState Get()
	{
		return Cast<UItoJoyState>(Game::GetSingleton(UItoJoyState::StaticClass()));
	}
};

// The fight against Joy as its own actors report it: which step it is in, what each character owes it and where the blob can be cut from.
namespace ItoJoy
{
	const float ScanEvery = 1.f;
	const float Lapse = 1.f;
	const float Arena = 9000.f;
	const float BenchAbove = 1000.f;
	const float FloorSpan = 500.f;
	const float PrepareAt = 0.5f;
	const float KeepAt = 0.6f;
	const float FacingLimit = 0.2f;
	const float EasyRise = 900.f;
	const float ReachMargin = 50.f;
	const float StandOff = 350.f;
	const int StandPlaces = 10;
	const float RailEndReach = 3000.f;
	const float Grapple = 400.f;

	bool IsAlive(AActor Actor)
	{
		return System::IsValid(Actor) && !Actor.IsActorBeingDestroyed();
	}

	void Scan(UItoJoyState State)
	{
		const float Now = Time::GetRealTimeSeconds();
		if (Now - State.ScanAt < ScanEvery)
			return;
		State.ScanAt = Now;
		State.Blobs.Empty();
		TArray<AActor> Found;
		if (!IsAlive(State.Joy))
		{
			Gameplay::GetAllActorsOfClass(AJoy::StaticClass(), Found);
			State.Joy = Found.Num() > 0 ? Cast<AJoy>(Found[0]) : nullptr;
			State.Soil = nullptr;
			State.Rail = nullptr;
			State.Watched = nullptr;
			State.Swings = 0;
			State.Hits = 0;
			State.Damage = 0;
		}
		if (State.Joy == nullptr)
			return;
		Found.Empty();
		Gameplay::GetAllActorsOfClass(AJoyButtonMashBlob::StaticClass(), Found);
		for (AActor Actor : Found)
		{
			AJoyButtonMashBlob Blob = Cast<AJoyButtonMashBlob>(Actor);
			if (IsAlive(Blob) && !Blob.SickleHealthComponent.bOwnerIsDead)
				State.Blobs.Add(Blob);
		}
		if (!IsAlive(State.Soil))
		{
			Found.Empty();
			Gameplay::GetAllActorsOfClass(ABossRoomSubmersibleSoil::StaticClass(), Found);
			State.Soil = Found.Num() > 0 ? Cast<ABossRoomSubmersibleSoil>(Found[0]) : nullptr;
		}
	}

	bool IsFight()
	{
		UItoJoyState State = UItoJoyState::Get();
		return State != nullptr && Time::GetRealTimeSeconds() - State.SeenAt < Lapse;
	}

	bool IsInside(AHazePlayerCharacter Player)
	{
		return Player != nullptr && Player.IsCody() && Player.Tags.Contains(n"ControllingJoy");
	}

	// Called every tick by the companion's Garden capability.
	void Update(AHazePlayerCharacter Companion)
	{
		UItoJoyState State = UItoJoyState::Get();
		if (State == nullptr || Companion == nullptr)
			return;
		Scan(State);
		if (!IsAlive(State.Joy) || !IsAlive(State.Soil) || State.Soil.ExitLocation == nullptr)
			return;
		TrackBlob(State, CurrentBlob(State));
		if (State.Blobs.Num() == 0
			|| FMath::Min(State.Joy.GetDistanceTo(Companion), State.Joy.GetDistanceTo(Companion.OtherPlayer)) > Arena)
			return;
		State.SeenAt = Time::GetRealTimeSeconds();
		State.Step = StepOf(State);
		if (State.Step != EItoJoyStep::Mash && State.Step != EItoJoyStep::Exposed)
			State.Action = "";
		// Both characters are free in this arena; a place kept from a switch would hold the companion back from the fight.
		if (ItoAssist::HasStation() && ItoAssist::SeparatedPuzzle() == nullptr)
			ItoAssist::LeavePosition("the fight against Joy needs the companion");
		const FString Line = "phase " + State.Joy.Phase + ", " + StepName(State.Step) + "; May " + JoyRole(State, Game::GetMay()) + ", Cody " + JoyRole(State, Game::GetCody());
		if (Line != State.Logged)
		{
			State.Logged = Line;
			ItoLog::Info("Joy", Line + "; advances with " + Condition(State));
		}
	}

	EItoJoyStep StepOf(UItoJoyState State)
	{
		if (IsInside(Game::GetCody()))
		{
			if (!State.Joy.bButtonMashActive)
				return EItoJoyStep::TakeControl;
			AJoyButtonMashBlob Current = CurrentBlob(State);
			return Current != nullptr && IsExposed(Current) ? EItoJoyStep::Exposed : EItoJoyStep::Mash;
		}
		if (State.Soil.bIsUsable)
			return EItoJoyStep::EnterSoil;
		return WantsWater(State) ? EItoJoyStep::WaterSoil : EItoJoyStep::Combat;
	}

	bool WantsWater(UItoJoyState State)
	{
		return !State.Soil.bIsUsable && !State.Soil.WaterHoseImpactComp.bFullyWatered && State.Soil.WaterHoseImpactComp.PlayerCanValidate(Game::GetMay());
	}

	bool SoilWantsWater()
	{
		return IsFight() && UItoJoyState::Get().Step == EItoJoyStep::WaterSoil;
	}

	bool SoilIsReady()
	{
		return IsFight() && UItoJoyState::Get().Step == EItoJoyStep::EnterSoil;
	}

	AJoyButtonMashBlob CurrentBlob(UItoJoyState State)
	{
		for (AJoyButtonMashBlob Candidate : State.Blobs)
		{
			if (IsAlive(Candidate) && Candidate.ThisPodsButtonMashPhase == State.Joy.Phase && !Candidate.SickleHealthComponent.bOwnerIsDead)
				return Candidate;
		}
		return nullptr;
	}

	bool IsExposed(AJoyButtonMashBlob Target)
	{
		UJoyBlobSickleCuttableComponent Part = Target.SickleHealthComponent;
		return Part.Health > 0 && !Part.bOwnerIsDead && !Part.bOwnerForcesDeactivation && !Part.bInvulnerable;
	}

	// The blob May has to be at now. An activated one outranks everything; before that she only gets ready while no enemy is left to fight.
	AJoyButtonMashBlob WantedBlob(bool bEnemies, AActor Held)
	{
		if (!IsFight())
			return nullptr;
		UItoJoyState State = UItoJoyState::Get();
		if (!IsInside(Game::GetCody()) || !State.Joy.bButtonMashActive)
			return nullptr;
		AJoyButtonMashBlob Target = CurrentBlob(State);
		if (Target == nullptr || Target.SickleHealthComponent.Health <= 0)
			return nullptr;
		if (!Target.SickleHealthComponent.bOwnerForcesDeactivation)
			return Target;
		if (State.Joy.fInterpFloat < PrepareAt || (bEnemies && (Held != Target || State.Joy.fInterpFloat < KeepAt)))
			return nullptr;
		return Target;
	}

	// ------------------------------------------------------------------ places

	float ArenaFloor()
	{
		UItoJoyState State = UItoJoyState::Get();
		return State.Soil.ExitLocation.ActorLocation.Z;
	}

	bool IsOnBench(FVector Location)
	{
		return Location.Z > ArenaFloor() + BenchAbove;
	}

	bool NeedsClimb(AJoyButtonMashBlob Target, FVector From)
	{
		return Target.BlobLocation == EBlobLocations::Back && !IsOnBench(From);
	}

	TArray<AActor> Characters()
	{
		UItoJoyState State = UItoJoyState::Get();
		TArray<AActor> Ignore;
		Ignore.Add(Game::GetMay());
		Ignore.Add(Game::GetCody());
		Ignore.Add(State.Joy);
		for (AJoyButtonMashBlob Each : State.Blobs)
			Ignore.Add(Each);
		return Ignore;
	}

	bool SolidUnder(FVector Top, float Depth, FVector& OutFloor)
	{
		TArray<AActor> Ignore = Characters();
		for (int Try = 0; Try < 4; ++Try)
		{
			FHitResult Hit;
			if (!System::LineTraceSingle(Top, Top - FVector::UpVector * Depth, ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Hit, true) || !Hit.bBlockingHit)
				return false;
			if (Cast<AHazeCharacter>(Hit.Actor) != nullptr)
			{
				Ignore.Add(Hit.Actor);
				continue;
			}
			OutFloor = Hit.ImpactPoint;
			return Hit.ImpactNormal.Z > 0.7f;
		}
		return false;
	}

	// Where the game shows its own ground pound prompt: the pivot of the soil lies buried under Joy.
	FVector PoundPlace(ABossRoomSubmersibleSoil Soil)
	{
		const FVector Prompt = Soil.GroundPoundWidgetLocation.WorldLocation;
		FVector Floor;
		if (SolidUnder(Prompt, FloorSpan, Floor))
			return Floor;
		return Soil.ExitLocation.ActorLocation;
	}

	// The blob refuses the sickle from behind (UJoyBlobSickleCuttableComponent::SetupActivationStatus).
	bool IsInFront(AJoyButtonMashBlob Target, FVector From)
	{
		const FVector Facing = Target.SickleHealthComponent.ForwardVector.ConstrainToPlane(FVector::UpVector).GetSafeNormal();
		FVector Toward = Target.SickleHealthComponent.WorldLocation - From;
		Toward = Toward.ConstrainToPlane(FVector::UpVector).GetSafeNormal();
		return Facing.DotProduct(Toward) < FacingLimit;
	}

	bool IsInReach(AJoyButtonMashBlob Target, FVector From)
	{
		const float Reach = Target.SickleHealthComponent.GetDistance(EHazeActivationPointDistanceType::Selectable);
		return Target.SickleHealthComponent.WorldLocation.Distance(From) < Reach && IsInFront(Target, From);
	}

	// A floor to swing from in front of the blob; every failed try skips one more place.
	bool FindStand(AJoyButtonMashBlob Target, FVector From, int Skip, FVector& OutStand)
	{
		const FVector Point = Target.SickleHealthComponent.WorldLocation;
		const FVector Facing = Target.SickleHealthComponent.ForwardVector.ConstrainToPlane(FVector::UpVector).GetSafeNormal();
		FVector Own = From - Point;
		Own = Own.ConstrainToPlane(FVector::UpVector).GetSafeNormal();
		FVector First = Facing;
		if (!Own.IsNearlyZero() && IsInFront(Target, From))
			First = Own;
		if (First.IsNearlyZero())
			First = FVector::ForwardVector;
		const bool bBench = Target.BlobLocation == EBlobLocations::Back;
		const float Depth = bBench ? 2.f * BenchAbove : Point.Z - ArenaFloor() + FloorSpan;
		TArray<FVector> Places;
		for (int Index = 0; Index < StandPlaces; ++Index)
		{
			const int Turn = (Index % 5 + 1) / 2;
			const float Side = Index % 5 % 2 == 0 ? -35.f : 35.f;
			const FVector Place = Point + First.RotateAngleAxis(Turn * Side, FVector::UpVector) * (Index < 5 ? StandOff : StandOff * 2.f);
			FVector Floor;
			if (!IsInFront(Target, Place) || !SolidUnder(Place + FVector::UpVector * 100.f, Depth, Floor))
				continue;
			if (IsOnBench(Floor) == bBench)
				Places.Add(Floor);
		}
		if (Places.Num() == 0)
			return false;
		OutStand = Places[Skip % Places.Num()];
		return true;
	}

	// ------------------------------------------------------------------ the rail to the back

	FVector RailPoint(AGrindspline Rail, float Along)
	{
		return Rail.Spline.GetLocationAtDistanceAlongSpline(Along, ESplineCoordinateSpace::World);
	}

	// The rail that leaves the arena floor and ends above, behind Joy. Its own region throws the rider over to the bench.
	AGrindspline RailTo(AJoyButtonMashBlob Target)
	{
		UItoJoyState State = UItoJoyState::Get();
		if (IsAlive(State.Rail))
			return State.Rail;
		TArray<AActor> Found;
		Gameplay::GetAllActorsOfClass(AGrindspline::StaticClass(), Found);
		for (AActor Actor : Found)
		{
			AGrindspline Rail = Cast<AGrindspline>(Actor);
			if (!IsAlive(Rail))
				continue;
			const FVector End = RailPoint(Rail, Rail.Spline.GetSplineLength());
			if (!IsOnBench(RailPoint(Rail, 0.f)) && IsOnBench(End) && End.Dist2D(Target.ActorLocation) < RailEndReach)
			{
				State.Rail = Rail;
				return Rail;
			}
		}
		return nullptr;
	}

	bool IsRiding(AHazePlayerCharacter Player)
	{
		UUserGrindComponent Grind = UUserGrindComponent::Get(Player);
		return Grind != nullptr && (Grind.HasActiveGrindSpline() || Grind.HasTargetGrindSpline());
	}

	// ------------------------------------------------------------------ diagnostics

	// Damage is read from the blob itself, so only what the original attack really took off counts.
	void TrackBlob(UItoJoyState State, AJoyButtonMashBlob Target)
	{
		if (State.Watched != Target)
		{
			if (IsAlive(State.Watched) && State.Watched.SickleHealthComponent.Health <= 0)
				Count(State, State.WatchedHealth);
			State.Watched = Target;
			State.WatchedHealth = Target != nullptr ? Target.SickleHealthComponent.Health : 0;
			State.Swings = 0;
			State.Hits = 0;
			State.Damage = 0;
			return;
		}
		if (Target == nullptr)
			return;
		const int Health = Target.SickleHealthComponent.Health;
		if (Health < State.WatchedHealth)
			Count(State, State.WatchedHealth - Health);
		State.WatchedHealth = Health;
	}

	void Count(UItoJoyState State, int Taken)
	{
		State.Hits += 1;
		State.Damage += Taken;
		const int Left = State.Watched.SickleHealthComponent.Health;
		if (State.Hits == 1 || Left <= 0)
			ItoLog::Info("Joy", BlobName(State.Watched) + (Left <= 0 ? " destroyed: " : " hit: ") + Tally(State));
	}

	void NoteSwing()
	{
		UItoJoyState State = UItoJoyState::Get();
		if (State != nullptr)
			State.Swings += 1;
	}

	void NoteJoy(FString Action, FString Waiting)
	{
		UItoJoyState State = UItoJoyState::Get();
		if (State == nullptr)
			return;
		State.Action = Action;
		State.Waiting = Waiting;
		if (Waiting == State.LoggedWaiting)
			return;
		State.LoggedWaiting = Waiting;
		if (!Waiting.IsEmpty())
			ItoLog::Limited("joy:" + Waiting, 5.f, "Joy", "companion " + Action + "; waits for " + Waiting);
	}

	FString Tally(UItoJoyState State)
	{
		return "swings requested by the companion " + State.Swings + ", hits confirmed " + State.Hits + ", damage dealt " + State.Damage;
	}

	FString BlobName(AJoyButtonMashBlob Target)
	{
		if (Target.BlobLocation == EBlobLocations::Back)
			return "back blob";
		return Target.BlobLocation == EBlobLocations::Head ? "head blob" : "right hand blob";
	}

	FString StepName(EItoJoyStep Step)
	{
		if (Step == EItoJoyStep::WaterSoil)
			return "soil dry";
		if (Step == EItoJoyStep::EnterSoil)
			return "soil ready";
		if (Step == EItoJoyStep::TakeControl)
			return "Cody takes control";
		if (Step == EItoJoyStep::Mash)
			return "Cody forces the blob out";
		return Step == EItoJoyStep::Exposed ? "blob open" : "combat";
	}

	FString JoyRole(UItoJoyState State, AHazePlayerCharacter Player)
	{
		const FString Who = ItoSolo::IsCompanion(Player) ? "(companion) " : "(human) ";
		if (State.Step == EItoJoyStep::WaterSoil)
			return Who + (Player.IsMay() ? "waters the soil" : "waits to pound in");
		if (State.Step == EItoJoyStep::EnterSoil)
			return Who + (Player.IsMay() ? "holds off the enemies" : "ground pounds into the soil");
		if (State.Step == EItoJoyStep::TakeControl)
			return Who + (Player.IsMay() ? "holds off the enemies" : "takes control of Joy");
		if (State.Step == EItoJoyStep::Mash)
			return Who + (Player.IsMay() ? "holds off the enemies and gets to the blob" : "mashes");
		if (State.Step == EItoJoyStep::Exposed)
			return Who + (Player.IsMay() ? "cuts the blob with the sickle" : "keeps mashing");
		return Who + (Player.IsMay() ? "cuts enemies and washes the goo" : "dashes into the goo plants");
	}

	FString Condition(UItoJoyState State)
	{
		if (State.Step == EItoJoyStep::WaterSoil)
			return "the soil fully watered by May";
		if (State.Step == EItoJoyStep::EnterSoil)
			return "Cody's ground pound into the soil";
		if (State.Step == EItoJoyStep::TakeControl)
			return "the end of the original sequence";
		if (State.Step == EItoJoyStep::Mash)
			return "enough mashing to activate the blob";
		if (State.Step == EItoJoyStep::Exposed)
			return "the blob's sickle health at 0";
		return "the plants and enemies of the phase defeated and the original sequences over";
	}

	// The F5 line.
	FString Describe()
	{
		UItoJoyState State = UItoJoyState::Get();
		if (!IsFight() || !IsAlive(State.Joy) || !IsAlive(State.Soil))
			return "";
		FString Line = "phase " + State.Joy.Phase + " of 3, " + StepName(State.Step) + "; May " + JoyRole(State, Game::GetMay()) + "; Cody " + JoyRole(State, Game::GetCody());
		AJoyButtonMashBlob Target = CurrentBlob(State);
		if (Target != nullptr)
		{
			UJoyBlobSickleCuttableComponent Part = Target.SickleHealthComponent;
			Line += "; target " + BlobName(Target) + (Part.bOwnerForcesDeactivation ? " not activated" : (Part.bInvulnerable ? " activated but invulnerable" : " open"))
				+ ", health " + Part.Health + " of " + Part.MaxHealth + " at " + ItoLog::Location(Part.WorldLocation);
		}
		Line += "; mash " + State.Joy.IntButtonMash + (State.Joy.bButtonMashActive ? " active" : " off") + ", body " + int(State.Joy.fInterpFloat * 100.f) + "%, blob "
			+ int(State.Joy.fInterpFloatBlob * 100.f) + "%; " + Tally(State);
		if (!State.Action.IsEmpty())
			Line += "; companion " + State.Action + (State.Waiting.IsEmpty() ? "" : ", waits for " + State.Waiting);
		return Line + "; advances with " + Condition(State);
	}
}
