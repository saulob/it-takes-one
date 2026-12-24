import ItTakesOne.ItoGardenPlant;
import ItTakesOne.ItoFrogPond;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoMechanisms;
import ItTakesOne.ItoContext;
import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoPistonHold;
import ItTakesOne.ItoHammerNail;
import ItTakesOne.ItoCircus;
import ItTakesOne.ItoAttic;
import Vino.Buttons.GroundPoundButton;
import Vino.Movement.Components.MovementComponent;
import Cake.LevelSpecific.Shed.Vacuum.PistonLauncher;
import Cake.LevelSpecific.Shed.Vacuum.VacuumHoseActor;
import Cake.LevelSpecific.Shed.Vacuum.VacuumChandelier;

enum EItoPuzzleEvidence
{
	None,
	Task,
	Held,
	Interaction,
	Nearby,
	Step,
	Station
};

struct FItoPuzzle
{
	EItoPuzzleEvidence Evidence = EItoPuzzleEvidence::None;
	FString Name = "";
	AActor Mechanism;
	AActor Used;
	FString Reason = "";
	FString Adapter = "";
};

struct FItoProgress
{
	FString Chapter = "";
	FString Section = "";
	FString Checkpoint = "";
	FString Level = "";
};

// Which puzzle the human is on, from evidence in this order: the companion's active task, a mechanism the mod holds for
// the human, the human's last interaction and its catalog relations, then a catalog mechanism nearby (reported as nearby,
// never as identified). Distance alone never identifies a puzzle.
namespace ItoPuzzle
{
	const float InteractionWindow = 60.f;
	const float InteractionReach = 5000.f;
	const float NearbyReach = 2500.f;
	const float NearbyHeight = 900.f;

	FString EvidenceName(EItoPuzzleEvidence Evidence)
	{
		if (Evidence == EItoPuzzleEvidence::Task)
			return "active task";
		if (Evidence == EItoPuzzleEvidence::Held)
			return "held for the human";
		if (Evidence == EItoPuzzleEvidence::Interaction)
			return "human interaction";
		if (Evidence == EItoPuzzleEvidence::Nearby)
			return "nearby only, not used";
		if (Evidence == EItoPuzzleEvidence::Step)
			return "step being worked";
		if (Evidence == EItoPuzzleEvidence::Station)
			return "the companion's position";
		return "none";
	}

	// A nearby catalog actor is only a candidate, so it never counts as an identified puzzle.
	FString Classification(bool bFound, EItoPuzzleEvidence Evidence, FString Adapter)
	{
		if (!bFound)
			return "no cooperative mechanism present near the human";
		if (Evidence == EItoPuzzleEvidence::Nearby)
			return "not identified: the nearest catalog mechanism is a candidate the human has not used";
		if (Adapter.IsEmpty() || Adapter.StartsWith("none"))
			return "identified, no adaptation";
		if (Adapter.StartsWith("partial"))
			return "identified, partial adaptation";
		return "identified and adapted";
	}

	const FString Digits = "0123456789";
	const FString Capitals = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";

	bool IsDigits(FString Text)
	{
		if (Text.IsEmpty())
			return false;
		for (int Index = 0; Index < Text.Len(); ++Index)
		{
			if (!Digits.Contains(Text.Mid(Index, 1)))
				return false;
		}
		return true;
	}

	// "BP_PistonLauncher_2" -> "Piston Launcher", "BP_VacuumHose_PistonLauncher" -> "Piston Launcher": the level designers'
	// own actor names, split into words.
	FString Readable(FString ActorName)
	{
		TArray<FString> Parts;
		ActorName.ParseIntoArray(Parts, "_", true);
		TArray<FString> Words;
		for (const FString& Part : Parts)
		{
			if (Part != "BP" && Part != "C" && !IsDigits(Part))
				Words.Add(Part);
		}
		if (Words.Num() == 0)
			return ActorName;
		FString Core = Words[Words.Num() - 1];
		while (Core.Len() > 1 && Digits.Contains(Core.Mid(Core.Len() - 1, 1)))
			Core = Core.LeftChop(1);
		FString Text = "";
		for (int Index = 0; Index < Core.Len(); ++Index)
		{
			const FString Character = Core.Mid(Index, 1);
			if (Index > 0 && Capitals.Contains(Character) && !Capitals.Contains(Core.Mid(Index - 1, 1)))
				Text += " ";
			Text += Character;
		}
		return Text;
	}

	FString NameOf(AActor Actor)
	{
		if (Actor == nullptr)
			return "";
		if (Cast<AVacuumChandelier>(Actor) != nullptr || Actor.Name.ToString().Contains("WeatherVane"))
			return "Weather Vane / Rotating Chandelier";
		FItoGrindPairRow Grind;
		if (ItoMechanisms::GrindRowOf(Actor, Grind))
			return "Vent Fan (both cords)";
		if (ItoFrogPond::IsFrog(Actor))
			return ItoFrogPond::PuzzleName();
		AActor Context = ItoGardenPlant::ContextOf(Actor);
		AControllablePlant Plant = Cast<AControllablePlant>(Actor);
		if (Plant != nullptr)
			return ItoGardenPlant::FormName(Plant);
		return Readable(Context.Name.ToString());
	}

	// The mechanism a button acts on, from the catalog's button actions.
	AActor CatalogTarget(AActor Button, FString& OutMethod)
	{
		UItoMechanismCatalogState Catalog = ItoMechanisms::Catalog();
		if (Catalog == nullptr || Button == nullptr)
			return nullptr;
		const FString Level = ItoMechanisms::PackageOf(Button);
		for (const FItoButtonActionRow& Row : Catalog.Actions)
		{
			if (Row.Level != Level || Row.Button != Button.Name.ToString())
				continue;
			AActor Target = ItoMechanisms::LevelActor(Button, Row.Target);
			if (Target != nullptr)
			{
				OutMethod = Row.Method;
				return Target;
			}
		}
		return nullptr;
	}

	// "Circus_Start" -> "Circus": checkpoints are named after the sub-level of their section.
	FString SectionHint(FString Checkpoint)
	{
		const int Split = Checkpoint.Find("_");
		if (Split <= 0)
			return Checkpoint;
		return Checkpoint.Left(Split);
	}

	FString AdapterOf(AActor Mechanism)
	{
		if (Mechanism == nullptr)
			return "";
		FItoGrindPairRow Grind;
		if (ItoMechanisms::GrindRowOf(Mechanism, Grind))
			return "SimultaneousInteraction: one Y activates both vent cords";
		const FString Weapon = ItoHammerNail::AdapterOf(Mechanism);
		if (!Weapon.IsEmpty())
			return Weapon;
		if (Cast<APistonLauncher>(Mechanism) != nullptr)
			return "PistonHold + HoseAssist ride";
		if (Cast<AVacuumChandelier>(Mechanism) != nullptr)
			return "HoseAssist WeatherVane + ChandelierSpeed 60%";
		AVacuumHoseActor Hose = Cast<AVacuumHoseActor>(Mechanism);
		if (Hose != nullptr)
			return ItoMechanisms::HasStages(ItoMechanisms::PackageOf(Hose), Hose.Name.ToString()) ? "HoseAssist (catalog stages)" : "none: no catalog stage";
		const FString Reported = ItoAssist::ReportedAdapter(Mechanism);
		FItoCoopClassRow Coop;
		if (Reported.IsEmpty() && ItoMechanisms::CoopOf(Mechanism, Coop))
			return Coop.Adaptation;
		return Reported;
	}

	bool Identify(AHazePlayerCharacter Human, FItoPuzzle& Out)
	{
		Out = FItoPuzzle();
		if (Human == nullptr)
			return false;
		AActor Task = Cast<AActor>(ItoAssist::CurrentMechanism());
		if (ItoAssist::IsBusy() && Task != nullptr)
		{
			Out.Evidence = EItoPuzzleEvidence::Task;
			Out.Mechanism = Task;
			Out.Reason = "the companion's task " + ItoAssist::CurrentFamily();
			Out.Adapter = ItoAssist::CurrentFamily();
		}
		FString PostedFamily = "";
		AActor Posted = Cast<AActor>(ItoCoopTask::PostedMechanism(PostedFamily));
		if (Out.Mechanism == nullptr && Posted != nullptr)
		{
			Out.Evidence = EItoPuzzleEvidence::Task;
			Out.Mechanism = Posted;
			Out.Reason = "the companion's part of " + PostedFamily + ": " + ItoCoopTask::CompanionGoal();
			Out.Adapter = PostedFamily;
		}
		AActor Worked = Cast<AActor>(ItoAttic::StepMechanism());
		if (Worked != nullptr && (Out.Mechanism == nullptr || Out.Mechanism == Worked))
		{
			if (Out.Mechanism == nullptr)
			{
				Out.Evidence = EItoPuzzleEvidence::Step;
				Out.Mechanism = Worked;
				Out.Reason = "no task held right now; the companion " + ItoAttic::StepGoal();
				Out.Adapter = "Attic";
			}
			Out.Name = ItoAttic::StepName();
		}
		FString CircusReason = "";
		AActor Circus = ItoCircus::ActiveMechanism(Human, CircusReason);
		if (Out.Mechanism == nullptr && Circus != nullptr && Circus.ActorLocation.Distance(Human.ActorLocation) < InteractionReach)
		{
			AActor Carried;
			Out.Evidence = ItoCircus::CarriesPickup(Human, Carried) ? EItoPuzzleEvidence::Held : EItoPuzzleEvidence::Task;
			Out.Mechanism = Circus;
			Out.Reason = CircusReason;
			Out.Adapter = "Circus: " + ItoCircus::Describe();
		}
		APistonLauncher Held = ItoPistonHold::Active();
		if (Held != nullptr && (Out.Mechanism == nullptr || Out.Mechanism == ItoPistonHold::RideHose()))
		{
			if (Out.Mechanism == nullptr)
			{
				Out.Evidence = EItoPuzzleEvidence::Held;
				Out.Mechanism = Held;
			}
			Out.Name = NameOf(Held);
			Out.Reason += (Out.Reason.IsEmpty() ? "" : "; ") + Held.Name.ToString() + " held raised after the human's ground pound";
			Out.Adapter = AdapterOf(Held);
		}
		UItoContextState Context = UItoContextState::Get();
		if (Context != nullptr && Context.CrossingPlatform != nullptr && !Context.CrossingPlatform.IsActorBeingDestroyed()
			&& (Context.bPlatformMoving || Context.CrossingPlatform.ActorLocation.Distance(Human.ActorLocation) < 1800.f))
		{
			Out.Mechanism = Context.CrossingPlatform;
			Out.Evidence = EItoPuzzleEvidence::Task;
			Out.Name = "Side-scroller platform";
			Out.Adapter = "SpaceSideScrollerPlatform";
			Out.Reason = Context.CrossingState;
			return true;
		}
		if (Context != nullptr && Context.Interaction != nullptr && Time::GetRealTimeSeconds() - Context.InteractionTime < InteractionWindow
			&& Context.Interaction.ActorLocation.Distance(Human.ActorLocation) < InteractionReach)
		{
			Out.Used = Context.Interaction;
			if (Out.Mechanism == nullptr)
			{
				FString Method = "";
				AActor Target = CatalogTarget(Context.Interaction, Method);
				Out.Evidence = EItoPuzzleEvidence::Interaction;
				if (Target != nullptr)
					Out.Mechanism = Target;
				else
					Out.Mechanism = Context.Interaction;
				Out.Reason = "human " + Context.InteractionKind + " on " + Context.Interaction.Name.ToString()
					+ (Target != nullptr ? ", whose events call " + Method + " on " + Target.Name.ToString() : "");
				Out.Adapter = AdapterOf(Out.Mechanism);
			}
		}
		FItoWeaponMechanism Weapon;
		if (Out.Mechanism == nullptr && ItoHammerNail::Nearest(Human, NearbyReach, Weapon) && Weapon.bHeld)
		{
			Out.Evidence = EItoPuzzleEvidence::Held;
			Out.Mechanism = Weapon.Actor;
			Out.Reason = Weapon.Row.Actor + " held by a virtual nail: " + Weapon.Why;
			Out.Adapter = AdapterOf(Weapon.Actor);
		}
		if (Out.Mechanism == nullptr && ItoCircus::Started())
		{
			TArray<FString> Ahead;
			ItoCircus::ClassesAhead(Ahead);
			FItoCoopClassRow Next;
			AActor Pending = ItoMechanisms::NearestCoopOfClasses(Human.ActorLocation, InteractionReach, Ahead, Next);
			if (Pending != nullptr)
			{
				Out.Evidence = EItoPuzzleEvidence::Nearby;
				Out.Mechanism = Pending;
				Out.Reason = "nearest circus mechanism still ahead of the marble, " + Next.Class + ", " + int(Pending.ActorLocation.Distance(Human.ActorLocation)) + " uu away";
				Out.Adapter = AdapterOf(Pending);
			}
		}
		if (Out.Mechanism == nullptr)
		{
			AActor Kept = Cast<AActor>(ItoAssist::StationAnchor());
			if (Kept != nullptr && System::IsValid(Kept))
			{
				Out.Evidence = EItoPuzzleEvidence::Station;
				Out.Mechanism = Kept;
				Out.Reason = ItoAssist::StationReason() + (ItoAssist::IsFinished(Kept) ? "; already finished" : "; not finished");
				Out.Adapter = AdapterOf(Kept);
			}
		}
		if (Out.Mechanism == nullptr)
		{
			AActor Near = Nearby(Human);
			FItoCoopClassRow Coop;
			if (Near == nullptr)
				Near = ItoMechanisms::NearestCoop(Human.ActorLocation, NearbyReach, NearbyHeight, Coop, SectionHint(CurrentProgress().Checkpoint));
			if (Near != nullptr)
			{
				Out.Evidence = EItoPuzzleEvidence::Nearby;
				Out.Mechanism = Near;
				Out.Reason = (Coop.Class.IsEmpty() ? "nearest catalog mechanism, " : "known cooperative mechanism " + Coop.Class + " (needs " + Coop.Dependency + "), ")
					+ int(Near.ActorLocation.Distance(Human.ActorLocation)) + " uu away";
				Out.Adapter = AdapterOf(Near);
			}
		}
		if (Out.Mechanism == nullptr)
			return false;
		if (Out.Name.IsEmpty())
			Out.Name = NameOf(Out.Mechanism);
		return true;
	}

	// Catalog mechanisms only: staged hoses, pistons with a catalog button, chandeliers and hammer and nail mechanisms.
	AActor Nearby(AHazePlayerCharacter Human)
	{
		TArray<AActor> Found;
		AActor Best;
		float BestDistance = NearbyReach;
		Gameplay::GetAllActorsOfClass(AVacuumHoseActor::StaticClass(), Found);
		TArray<AActor> More;
		TArray<AActor> Found2;
		Gameplay::GetAllActorsOfClass(AVacuumChandelier::StaticClass(), More);
		Gameplay::GetAllActorsOfClass(APistonLauncher::StaticClass(), Found2);
		for (AActor Actor : More)
			Found.Add(Actor);
		for (AActor Actor : Found2)
			Found.Add(Actor);
		for (AActor Actor : Found)
		{
			if (Actor == nullptr || FMath::Abs(Actor.ActorLocation.Z - Human.ActorLocation.Z) > NearbyHeight)
				continue;
			AVacuumHoseActor Hose = Cast<AVacuumHoseActor>(Actor);
			if (Hose != nullptr && !ItoMechanisms::HasStages(ItoMechanisms::PackageOf(Hose), Hose.Name.ToString()))
				continue;
			const float Distance = Actor.ActorLocation.Distance(Human.ActorLocation);
			if (Distance < BestDistance)
			{
				Best = Actor;
				BestDistance = Distance;
			}
		}
		FItoGrindPairRow Grind;
		AActor GrindActor;
		if (ItoMechanisms::NearestGrindMechanism(Human, BestDistance, Grind, GrindActor))
		{
			Best = GrindActor;
			BestDistance = GrindActor.ActorLocation.Distance(Human.ActorLocation);
		}
		FItoWeaponMechanism Weapon;
		if (ItoHammerNail::Nearest(Human, BestDistance, Weapon))
			Best = Weapon.Actor;
		return Best;
	}

	// The same lookup as the pause menu's Continue entry: the chapter database by the current progress.
	FItoProgress CurrentProgress()
	{
		FItoProgress Result;
		Result.Level = Gameplay::GetCurrentLevelName(true);
		Result.Checkpoint = Progress::DebugGetActiveProgressPoint();
		FHazeProgressPointRef ChapterPoint;
		FHazeProgressPointRef Point;
		if (Save::GetContinueProgress(ChapterPoint, Point))
		{
			UHazeChapterDatabase Database = UHazeChapterDatabase::GetChapterDatabase();
			if (Database != nullptr)
			{
				FHazeChapter Chapter = Database.GetChapterByProgressPoint(ChapterPoint);
				Result.Section = Chapter.Name.ToString();
				Result.Chapter = Database.GetChapterGroup(Chapter).GroupName.ToString();
			}
			if (Result.Checkpoint.IsEmpty())
				Result.Checkpoint = Point.Name;
		}
		if (Result.Chapter.IsEmpty())
			Result.Chapter = Result.Level;
		return Result;
	}

	FString TaskState()
	{
		UObject Mechanism = ItoAssist::CurrentMechanism();
		if (!ItoAssist::IsBusy() || Mechanism == nullptr)
			return "idle (following)";
		return ItoAssist::PhaseName(ItoAssist::PhaseOf(Mechanism)) + " for " + int(ItoAssist::PhaseTime(Mechanism)) + " s";
	}

	FString FollowState()
	{
		if (ItoAssist::IsBusy())
			return "suspended by " + ItoAssist::CurrentFamily();
		return ItoConfig::IsOn(ItoConfig::SmartFollow) ? "active" : "off";
	}

	// One status for the HUD, most specific first.
	FString Status(FItoPuzzle Puzzle)
	{
		const FString Stuck = ItoContext::RecentStuck(5.f);
		if (!Stuck.IsEmpty())
			return "companion stuck: " + Stuck;
		UItoContextState Context = UItoContextState::Get();
		if (Context != nullptr && !Context.CrossingState.IsEmpty() && ItoPistonHold::Active() != nullptr)
			return Context.CrossingState;
		if (Puzzle.Evidence == EItoPuzzleEvidence::Nearby && Puzzle.Adapter.StartsWith("none"))
			return "mechanism without adapter";
		if (Puzzle.Evidence == EItoPuzzleEvidence::Nearby)
			return "nearby mechanism, not used yet";
		if (Context != nullptr && Context.Rejections.Num() > 0 && !ItoAssist::IsBusy())
			return "adaptation rejected: " + Context.Rejections[Context.Rejections.Num() - 1];
		if (ItoAssist::IsBusy())
			return "adaptation active";
		if (Context != nullptr && !Context.LastCompleted.IsEmpty())
			return "adaptation completed: " + Context.LastCompleted;
		return "";
	}

	FString Short(FString Text, int Limit)
	{
		return Text.Len() <= Limit ? Text : Text.Left(Limit - 3) + "...";
	}
}
