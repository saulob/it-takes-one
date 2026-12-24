import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoGardenPlant;
import ItTakesOne.ItoGardenAim;
import ItTakesOne.ItoMountTrail;
import ItTakesOne.ItoSapWall;
import ItTakesOne.ItoFountain;
import ItTakesOne.ItoFishPads;
import ItTakesOne.ItoFrogPond;
import ItTakesOne.ItoAuthority;
import ItTakesOne.ItoChaseRestart;
import ItTakesOne.ItoMoleChase;
import Cake.LevelSpecific.Garden.ControllablePlants.Seeds.SeedSprayerPlant;
import Cake.LevelSpecific.Garden.ControllablePlants.Seeds.SeedSprayerSystem;
import Cake.LevelSpecific.Garden.ControllablePlants.Soil.SubmersibleSoil;
import Cake.LevelSpecific.Garden.ControllablePlants.SneakyBush.SneakyBush;
import Cake.LevelSpecific.Garden.MoleStealth.MoleStealthSystem;
import Cake.LevelSpecific.Garden.ControllablePlants.Tomato.Tomato;
import Cake.LevelSpecific.Garden.ControllablePlants.Tomato.TomatoDashTargetComponent;
import Cake.LevelSpecific.Garden.ControllablePlants.BouncyPlant.BouncyPlant;
import Cake.LevelSpecific.Garden.Greenhouse.BossDestroyableBeamPlant;
import Cake.LevelSpecific.Garden.Greenhouse.JoyBlobTomatoDamagerActor;
import Cake.LevelSpecific.Garden.Greenhouse.BossGroundPaintable;
import Cake.LevelSpecific.Garden.Sickle.Enemy.SickleEnemy;
import Vino.Movement.Components.MovementComponent;

class UItoGardenFormState : UObjectTickable
{
	FString Step = "";
	FVector Goal;
	bool bGoal = false;
	float ScanAt = -100.f;
	float Nearest = 0.f;
	float NearestAt = -100.f;
	TArray<FVector> Blocked;
	float BlockedAt = -100.f;
	AHazeActor Target;
	ABossGroundPaintable Ground;
	float GroundAt = -100.f;
	float JumpAt = -100.f;
	float DashAt = -100.f;
	float ReleaseAt = -100.f;
	float AboveSince = -1.f;
	float Side = 1.f;
	FVector Footing;
	bool bFooting = false;
	float FootingAt = -100.f;
};

namespace UItoGardenFormState
{
	UItoGardenFormState Get()
	{
		return Cast<UItoGardenFormState>(Game::GetSingleton(UItoGardenFormState::StaticClass()));
	}
};

// The stick and the buttons of the plants without a fixed route: the seed sprayer, the tomato family of the final fight and the
// bouncy mushroom.
namespace ItoGardenForms
{
	const float ScanEvery = 0.2f;
	const float StuckAfter = 1.5f;
	const float ForgetBlocked = 4.f;
	const float BlockedRadius = 250.f;
	const float SurfaceProbe = 60.f;
	const float SunkBy = 150.f;

	const float GooLevel = 0.375f;
	const float GroundScan = 5.f;
	const float TargetReach = 7000.f;
	const float DashRange = 1900.f;
	const float DashClear = 600.f;
	const float DashEvery = 0.6f;
	const float JumpLead = 0.15f;
	const float StayBy = 900.f;

	const float ReleaseHold = 0.5f;
	const float MayAbove = 900.f;
	const float LeaveAfter = 1.f;

	// ------------------------------------------------------------------ seed sprayer

	bool IsUnsown(FWitherSimulationArrayData Cell)
	{
		return Cell.Color.B < 1.f && !Cell.bHasBeenPainted;
	}

	bool IsBlocked(UItoGardenFormState State, FVector Point)
	{
		for (FVector Place : State.Blocked)
		{
			if (Place.DistSquared2D(Point) < BlockedRadius * BlockedRadius)
				return true;
		}
		return false;
	}

	// The nearest washed place of the soil without flowers; the plant cannot leave washed ground.
	bool NextUnsown(UItoGardenFormState State, ASeedSprayerWitherSimulation Plane, ASubmersibleSoilPlantSprayer Soil, FVector From, FVector& OutPoint)
	{
		const TArray<int>& Cells = Soil.GetRectArea(Plane);
		float Best = 100000.f;
		for (int Cell : Cells)
		{
			if (!IsUnsown(Plane.CPUSideData[Cell]))
				continue;
			const FVector Point = Plane.ArrayLocationToWorldLocation(Cell);
			const float Away = Point.Dist2D(From);
			if (Away >= Best || IsBlocked(State, Point))
				continue;
			Best = Away;
			OutPoint = Point;
		}
		return Best < 100000.f;
	}

	// The earth lies well above the pivot of the soil mesh, and paving or props cover part of it.
	bool SoilSurface(ASubmersibleSoil Soil, AActor Plant, FVector Point, FVector& OutTop)
	{
		FVector Origin;
		FVector Extent;
		float Radius = 0.f;
		System::GetComponentBounds(Soil.SoilMesh, Origin, Extent, Radius);
		TArray<AActor> Ignore;
		Ignore.Add(Game::GetMay());
		Ignore.Add(Game::GetCody());
		if (Plant != nullptr)
			Ignore.Add(Plant);
		FHitResult Hit;
		if (!System::LineTraceSingle(FVector(Point.X, Point.Y, Origin.Z + Extent.Z + SurfaceProbe), FVector(Point.X, Point.Y, Origin.Z - Extent.Z - SurfaceProbe),
			ETraceTypeQuery::Visibility, false, Ignore, EDrawDebugTrace::None, Hit, true) || !Hit.bBlockingHit || Hit.Component != Soil.SoilMesh)
			return false;
		OutTop = Hit.ImpactPoint;
		return true;
	}

	// A sprayer that slipped under the earth would fall for ever: it goes back to where it last stood on it.
	void KeepOnSoil(UItoGardenFormState State, ASeedSprayerPlant Plant, ASubmersibleSoil Soil, float Now)
	{
		if (State.bFooting && Now - State.FootingAt < ScanEvery)
			return;
		if (Now - State.FootingAt > ForgetBlocked)
			State.bFooting = false;
		State.FootingAt = Now;
		const FVector Here = Plant.ActorLocation;
		FVector Top;
		const bool bOver = SoilSurface(Soil, Plant, Here, Top);
		if (bOver && Here.Z > Top.Z - SunkBy)
		{
			State.Footing = Here;
			State.bFooting = true;
			return;
		}
		if (bOver)
			State.Footing = Top;
		else if (!State.bFooting || Here.Z > State.Footing.Z - SunkBy)
			return;
		ItoLog::Warning("Garden", "the seed sprayer was under the soil at " + ItoLog::Location(Here) + "; back on it at " + ItoLog::Location(State.Footing));
		Plant.SetActorLocation(State.Footing);
		Plant.MovementComp.StopMovement();
	}

	bool SteerSeeds(AHazePlayerCharacter Cody, ASeedSprayerPlant Plant, FVector& OutInput)
	{
		OutInput = FVector::ZeroVector;
		UItoGardenFormState State = UItoGardenFormState::Get();
		USeedSprayerWitherSimulationContainerComponent Colors = USeedSprayerWitherSimulationContainerComponent::Get(Cody);
		if (State == nullptr || !ItoSolo::IsCompanion(Cody) || Colors == nullptr || Colors.ActiveSoil == nullptr || Colors.ColorSystem == nullptr
			|| !ItoCoopTask::CanAct(Colors.ActiveSoil))
			return false;
		const float Now = Time::GetGameTimeSeconds();
		const FVector Here = Plant.ActorLocation;
		if (Colors.ActiveSoil.bHasBeenFullyPlanted)
		{
			ItoCoopTask::Confirm(Colors.ActiveSoil, "the soil is fully planted");
			return true;
		}
		KeepOnSoil(State, Plant, Colors.ActiveSoil, Now);
		if (Now - State.BlockedAt > ForgetBlocked)
			State.Blocked.Empty();
		if (Now - State.ScanAt > ScanEvery || !State.bGoal)
		{
			State.ScanAt = Now;
			const FVector Before = State.Goal;
			State.bGoal = NextUnsown(State, Colors.ColorSystem, Colors.ActiveSoil, Here, State.Goal);
			if (State.bGoal && Before.Dist2D(State.Goal) > 1.f)
			{
				State.Nearest = Here.Dist2D(State.Goal);
				State.NearestAt = Now;
			}
		}
		if (!State.bGoal)
		{
			State.Step = "Waiting for washed soil";
			return true;
		}
		State.Step = "Planting Flowers";
		const float Away = Here.Dist2D(State.Goal);
		if (Away < State.Nearest - 50.f)
		{
			State.Nearest = Away;
			State.NearestAt = Now;
		}
		else if (Now - State.NearestAt > StuckAfter)
		{
			State.Blocked.Add(State.Goal);
			State.BlockedAt = Now;
			State.bGoal = false;
			return true;
		}
		FVector Way = State.Goal - Here;
		Way.Z = 0.f;
		OutInput = Way.GetSafeNormal();
		return true;
	}

	// ------------------------------------------------------------------ tomato, potato and lime

	ABossGroundPaintable GooFloor()
	{
		UItoGardenFormState State = UItoGardenFormState::Get();
		if (State == nullptr)
			return nullptr;
		if (!System::IsValid(State.Ground) && Time::GetRealTimeSeconds() - State.GroundAt > GroundScan)
		{
			State.GroundAt = Time::GetRealTimeSeconds();
			TArray<AActor> Found;
			Gameplay::GetAllActorsOfClass(ABossGroundPaintable::StaticClass(), Found);
			State.Ground = Found.Num() > 0 ? Cast<ABossGroundPaintable>(Found[0]) : nullptr;
		}
		return System::IsValid(State.Ground) && State.Ground.Active && State.Ground.PaintablePlane != nullptr ? State.Ground : nullptr;
	}

	bool IsGoo(ABossGroundPaintable Floor, FVector Point)
	{
		return Floor != nullptr && Floor.PaintablePlane.QueryData(Point).Color.B >= GooLevel;
	}

	// The goo closest to where the rolling Cody is; the hose clears a wide patch around the point it hits.
	bool NearestGoo(ABossGroundPaintable Floor, FVector From, FVector& OutPoint)
	{
		if (IsGoo(Floor, From))
		{
			OutPoint = FVector(From.X, From.Y, Floor.ActorLocation.Z);
			return true;
		}
		for (int Ring = 1; Ring <= 4; ++Ring)
		{
			for (int Side = 0; Side < 12; ++Side)
			{
				const FVector Ahead = FVector::ForwardVector;
				const FVector Way = Ahead.RotateAngleAxis(Side * 30.f, FVector::UpVector);
				const FVector Point = From + Way * Ring * 350.f;
				if (!IsGoo(Floor, Point))
					continue;
				OutPoint = FVector(Point.X, Point.Y, Floor.ActorLocation.Z);
				return true;
			}
		}
		return false;
	}

	bool IsDashable(AActor Actor)
	{
		if (!System::IsValid(Actor) || Actor.IsActorBeingDestroyed())
			return false;
		AHazeActor Haze = Cast<AHazeActor>(Actor);
		UTomatoDashTargetComponent Part = UTomatoDashTargetComponent::Get(Actor);
		if (Haze == nullptr || Haze.IsActorDisabled() || Part == nullptr || Part.bDead || !Part.bValidTarget)
			return false;
		// A blob out of its phase is parked far from its own actor.
		return Part.WorldLocation.Distance(Actor.ActorLocation) < 3000.f;
	}

	void NearestDashable(TArray<AActor> Found, FVector From, AHazeActor& OutBest, float& OutAway)
	{
		for (AActor Actor : Found)
		{
			const float Away = Actor.ActorLocation.Dist2D(From);
			if (Away < OutAway && IsDashable(Actor))
			{
				OutAway = Away;
				OutBest = Cast<AHazeActor>(Actor);
			}
		}
	}

	AHazeActor NextDashTarget(FVector From)
	{
		AHazeActor Best;
		float Away = TargetReach;
		TArray<AActor> Plants;
		TArray<AActor> Blobs;
		TArray<AActor> Enemies;
		Gameplay::GetAllActorsOfClass(ABossDestroyableBeamPlant::StaticClass(), Plants);
		Gameplay::GetAllActorsOfClass(AJoyBlobTomatoDamageActor::StaticClass(), Blobs);
		NearestDashable(Plants, From, Best, Away);
		NearestDashable(Blobs, From, Best, Away);
		if (Best == nullptr)
		{
			Gameplay::GetAllActorsOfClass(ASickleEnemy::StaticClass(), Enemies);
			NearestDashable(Enemies, From, Best, Away);
		}
		return Best;
	}

	bool IsCleanWay(ABossGroundPaintable Floor, FVector From, FVector Way)
	{
		return !IsGoo(Floor, From + Way * 40.f) && !IsGoo(Floor, From + Way * 120.f) && !IsGoo(Floor, From + Way * 300.f) && !IsGoo(Floor, From + Way * 600.f);
	}

	// The smallest turn off the straight way that stays on clean floor. The side once taken is kept around the whole patch.
	FVector CleanWay(ABossGroundPaintable Floor, FVector From, FVector Direct)
	{
		UItoGardenFormState State = UItoGardenFormState::Get();
		if (IsCleanWay(Floor, From, Direct))
			return Direct;
		for (int Try = 0; Try < 2; ++Try)
		{
			for (int Turn = 1; Turn <= 4; ++Turn)
			{
				const FVector Way = Direct.RotateAngleAxis(State.Side * Turn * 30.f, FVector::UpVector);
				if (IsCleanWay(Floor, From, Way))
					return Way;
			}
			State.Side = -State.Side;
		}
		return Direct;
	}

	FVector NearestClean(ABossGroundPaintable Floor, FVector From, FVector Direct)
	{
		UItoGardenFormState State = UItoGardenFormState::Get();
		for (int Ring = 1; Ring <= 4; ++Ring)
		{
			for (int Turn = 0; Turn < 8; ++Turn)
			{
				const FVector Way = Direct.RotateAngleAxis(State.Side * Turn * 45.f, FVector::UpVector);
				if (!IsGoo(Floor, From + Way * Ring * 250.f))
					return Way;
			}
		}
		return Direct;
	}

	bool DriveTomato(AHazePlayerCharacter Cody, ATomato Tomato, FVector& OutInput, bool& bOutJump, bool& bOutDash)
	{
		OutInput = FVector::ZeroVector;
		bOutJump = false;
		bOutDash = false;
		UItoGardenFormState State = UItoGardenFormState::Get();
		if (State == nullptr || Tomato == nullptr || !ItoSolo::IsCompanion(Cody))
			return false;
		if (!ItoCoopTask::Drive(Tomato, "GardenAbilityTomato", "fights as May", "dashes into the goo plants", "the targets destroyed", 45))
			return false;
		const float Now = Time::GetGameTimeSeconds();
		const FVector Here = Tomato.ActorLocation;
		if (Now - State.ScanAt > ScanEvery || !IsDashable(State.Target))
		{
			State.ScanAt = Now;
			State.Target = NextDashTarget(Here);
		}
		if (!Tomato.bFinishedSpawning || Tomato.IsInputBlocked())
			return true;
		ABossGroundPaintable Floor = GooFloor();
		const bool bTarget = State.Target != nullptr;
		const FVector Toward = bTarget ? State.Target.ActorLocation : Cody.OtherPlayer.ActorLocation;
		FVector Direct = Toward - Here;
		Direct.Z = 0.f;
		const float Away = Direct.Size();
		Direct = Direct.GetSafeNormal();
		if (!bTarget && Away < StayBy)
		{
			State.Step = "Waiting for a target";
			return true;
		}
		const bool bGoo = IsGoo(Floor, Here);
		if (bGoo && !Tomato.bIsJumping)
		{
			State.Step = "Leaving the Goo";
			OutInput = NearestClean(Floor, Here, Direct);
			return true;
		}
		if (bTarget && Away < DashRange)
		{
			State.Step = "Dashing at the Target";
			OutInput = Direct;
			const bool bDirty = IsGoo(Floor, Here + Direct * FMath::Min(Away * 0.5f, DashClear));
			// The goo takes the dash away from whatever rolls in it, so it is crossed in the air.
			if (bDirty && !Tomato.bIsJumping && Now - State.JumpAt > DashEvery)
			{
				State.JumpAt = Now;
				bOutJump = true;
				return true;
			}
			if (Now - State.DashAt > DashEvery && Now - State.JumpAt > JumpLead)
			{
				State.DashAt = Now;
				bOutDash = true;
			}
			return true;
		}
		State.Step = bTarget ? "Rolling to the Target" : "Staying by May";
		OutInput = CleanWay(Floor, Here, Direct);
		return true;
	}

	// ------------------------------------------------------------------ bouncy mushroom

	// Holds the charge and lets go as May lands on it; once she stands far above, her climb is done.
	bool DriveBounce(AHazePlayerCharacter Cody, ABouncyPlant Plant, float& OutFire)
	{
		OutFire = 0.f;
		UItoGardenFormState State = UItoGardenFormState::Get();
		if (State == nullptr || Plant == nullptr || !ItoSolo::IsCompanion(Cody))
			return false;
		AActor Soil = Plant.ActivatingSoil;
		if (Soil == nullptr || !ItoCoopTask::CanAct(Soil))
			return false;
		const float Now = Time::GetGameTimeSeconds();
		AHazePlayerCharacter May = Cody.OtherPlayer;
		UHazeMovementComponent MayMove = UHazeMovementComponent::Get(May);
		const bool bUp = MayMove != nullptr && MayMove.IsGrounded() && May.ActorLocation.Z > Plant.ActorLocation.Z + MayAbove;
		if (!bUp)
			State.AboveSince = -1.f;
		else if (State.AboveSince < 0.f)
			State.AboveSince = Now;
		if (bUp && Now - State.AboveSince > LeaveAfter)
		{
			State.Step = "Leaving the Mushroom";
			if (Plant.CanExitPlant() && !Plant.IsDeactivating())
			{
				ItoCoopTask::Confirm(Soil, "May was thrown up and stands above");
				Plant.ExitPlant();
			}
			return true;
		}
		if (Plant.TimeLeftForSuperBounce > 0.f)
			State.ReleaseAt = Now;
		const bool bReleased = Now - State.ReleaseAt < ReleaseHold;
		State.Step = bReleased ? "Throwing May up" : "Charging the Bounce";
		OutFire = bReleased ? 0.f : 1.f;
		return true;
	}

	// What the companion Cody does as a plant, in a few words for the overlay.
	FString ActionOf(AControllablePlant Plant)
	{
		const FString Form = ItoGardenPlant::FormName(Plant);
		UItoGardenFormState State = UItoGardenFormState::Get();
		if (Form == "Beanstalk" && UItoGardenPlantState::Get() != nullptr)
			return ItoGardenPlant::StepName(UItoGardenPlantState::Get().Step);
		if (Form == "Cactus")
			return "Cactus Combat";
		if (Form == "Sneaky Bush")
			return "Stealth: covering May";
		if (Form == "Dandelion")
			return "Flying to the Landing";
		if (State != nullptr && !State.Step.IsEmpty())
			return State.Step;
		return "Operating the " + Form;
	}

	// The F5 line for the mole tunnels: stealth state, the meter, and where May is against the bush that Cody is.
	FString CoverReport()
	{
		auto Stealth = UMoleStealthPlayerComponent::Get(Game::GetCody());
		AMoleStealthManager Manager = Stealth != nullptr ? Stealth.CurrentManager : nullptr;
		ASneakyBush Bush = Cast<ASneakyBush>(ItoGardenPlant::PlantOf(Game::GetCody()));
		if (Manager == nullptr && Bush == nullptr)
			return "";
		FString Line = Manager != nullptr ? "stealth meter " + int(Manager.CurrentVolume) + " + " + int(Manager.CurrentSecondLifeVolume) + (Manager.bHasBeenDetected ? ", detected" : "") : "no stealth zone";
		Line += "; Disable Mole Detection " + ItoLog::YesNo(ItoConfig::IsOn(ItoConfig::DisableMoleDetection));
		AActor Soil = Bush != nullptr ? Bush.ActivatingSoil : nullptr;
		if (Soil == nullptr)
			return Line;
		AHazePlayerCharacter May = Game::GetMay();
		const float Distance = May.GetDistanceTo(Bush);
		Line += "; bush " + ItoLog::Location(Bush.ActorLocation) + " grown from " + ItoLog::Describe(Soil) + ", " + int(Soil.GetDistanceTo(Bush))
			+ " uu from it; May " + ItoLog::Location(May.ActorLocation) + ", " + int(Distance) + " uu from the bush, cover radius " + int(Bush.InsideBushSphereRadius)
			+ (Distance < Bush.InsideBushSphereRadius ? " (inside)" : " (outside)");
		return Line;
	}

	// The F5 line for the mole chase: the restart state, the checkpoint the original game restarts from, and what the companion is doing.
	FString ChaseReport()
	{
		FString Restart = ItoChaseRestart::Describe();
		if (Restart.IsEmpty() || !ItoChaseRestart::ServesChase(ItoChaseRestart::MoleFamily))
			return "";
		Restart += "; " + ItoMoleChase::Describe();
		FString Saved = "none";
		FHazeProgressPointRef ChapterPoint;
		FHazeProgressPointRef Point;
		if (Save::GetContinueProgress(ChapterPoint, Point))
			Saved = Point.Name;
		AHazePlayerCharacter Human = ItoSolo::GetHuman();
		AHazePlayerCharacter Companion = ItoSolo::GetCompanion();
		FString Line = Restart + "; checkpoint " + Progress::DebugGetActiveProgressPoint() + ", saved " + Saved;
		if (Human != nullptr && Companion != nullptr)
			Line += "; human " + ItoLog::PlayerName(Human) + (IsPlayerDead(Human) ? " dead" : " alive") + ", companion " + ItoLog::PlayerName(Companion)
				+ (IsPlayerDead(Companion) ? " dead" : " alive") + ", " + int(Human.GetDistanceTo(Companion)) + " uu apart";
		Line += "; companion owner " + ItoAuthority::Holder() + ", follow " + (ItoAuthority::FollowAllowed() ? "allowed" : "suspended")
			+ ", regroup " + (ItoAuthority::RegroupAllowed() ? "allowed" : "suspended");
		return Line;
	}

	FString Report()
	{
		FString Line = ItoGardenPlant::Describe();
		TArray<FString> Parts;
		Parts.Add(Describe());
		Parts.Add(ItoGardenAim::Describe());
		Parts.Add(ItoFrogPond::Describe());
		Parts.Add(ItoMountTrail::Describe());
		Parts.Add(ItoSapWall::Describe());
		Parts.Add(ItoFountain::Describe());
		Parts.Add(ItoFishPads::Describe());
		for (const FString& Part : Parts)
		{
			if (!Part.IsEmpty())
				Line += "; " + Part;
		}
		return Line;
	}

	FString Describe()
	{
		AControllablePlant Plant = ItoGardenPlant::PlantOf(Game::GetCody());
		UItoGardenFormState State = UItoGardenFormState::Get();
		if (Plant == nullptr || State == nullptr || !ItoSolo::IsCompanion(Game::GetCody()))
			return "";
		if (Cast<ATomato>(Plant) != nullptr)
			return State.Step + (State.Target != nullptr ? ": " + ItoLog::Describe(State.Target) : "");
		if (Cast<ASeedSprayerPlant>(Plant) != nullptr)
			return State.Step + (State.bGoal ? " at " + ItoLog::Location(State.Goal) : "") + ", " + State.Blocked.Num() + " places out of reach";
		if (Cast<ABouncyPlant>(Plant) != nullptr)
			return State.Step;
		return "";
	}
}
