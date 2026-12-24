import ItTakesOne.ItoLog;
import ItTakesOne.ItoMechanismCatalog;

class UItoMechanismCatalogState : UObjectTickable
{
	bool bLoaded = false;
	TArray<FItoHoseRow> Hoses;
	TArray<FItoHoseStageRow> Stages;
	TArray<FItoStageEffectRow> Effects;
	TArray<FItoGroundPoundPairRow> Pairs;
	TArray<FItoButtonActionRow> Actions;
	TArray<FItoWeaponRow> Weapons;
	TArray<FItoGrindPairRow> Grinds;
	TArray<FItoCoopClassRow> CoopClasses;
	TArray<FItoCoopRow> Coops;
	TArray<AActor> CoopActors;
	TArray<int> CoopActorRows;
	float CoopResolvedAt = -100.f;
};

// Relations between cooperative mechanisms, read from the cooked levels when the game folder was prepared.
namespace ItoMechanisms
{
	UItoMechanismCatalogState Catalog()
	{
		UItoMechanismCatalogState State = Cast<UItoMechanismCatalogState>(Game::GetSingleton(UItoMechanismCatalogState::StaticClass()));
		if (State == nullptr || State.bLoaded)
			return State;
		State.bLoaded = true;
		ItoMechanismCatalog::Hoses(State.Hoses);
		ItoMechanismCatalog::HoseStages(State.Stages);
		ItoMechanismCatalog::StageEffects(State.Effects);
		ItoMechanismCatalog::GroundPoundPairs(State.Pairs);
		ItoMechanismCatalog::ButtonActions(State.Actions);
		ItoMechanismCatalog::Weapons(State.Weapons);
		ItoMechanismCatalog::GrindPairs(State.Grinds);
		ItoMechanismCatalog::CoopClasses(State.CoopClasses);
		ItoMechanismCatalog::CoopMechanisms(State.Coops);
		ItoLog::Info("Mechanisms", "catalog " + ItoMechanismCatalog::Fingerprint() + ": " + State.Hoses.Num() + " hoses, " + State.Stages.Num()
			+ " hose stage targets, " + State.Pairs.Num() + " ground pound pairs, " + State.Actions.Num() + " button actions, " + State.Weapons.Num()
			+ " hammer and nail mechanisms, " + State.Grinds.Num() + " two-region simultaneous mechanisms, " + State.Coops.Num() + " placed cooperative mechanisms");
		return State;
	}

	FString PackageOfPath(FString Path)
	{
		const int Dot = Path.Find(".");
		return Dot < 0 ? Path : Path.Left(Dot);
	}

	FString PackageOf(UObject Object)
	{
		return PackageOfPath(System::GetPathName(Object));
	}

	// "<package>.<map>:PersistentLevel." for an actor placed in a level, "" otherwise.
	FString LevelPrefix(FString Path, FString ActorName)
	{
		if (ActorName.IsEmpty() || !Path.EndsWith(":PersistentLevel." + ActorName))
			return "";
		return Path.LeftChop(ActorName.Len());
	}

	// Another actor placed in the same level as Anchor.
	AActor LevelActor(AActor Anchor, FString Name)
	{
		if (Anchor == nullptr || Name.IsEmpty())
			return nullptr;
		const FString Prefix = LevelPrefix(System::GetPathName(Anchor), Anchor.Name.ToString());
		if (Prefix.IsEmpty())
			return nullptr;
		return Cast<AActor>(FindObject(nullptr, Prefix + Name));
	}

	// Path of an actor placed in Level, a package such as "/Game/Maps/Shed/Main/Main_Hammernails_BP".
	FString PlacedPath(FString Level, FString ActorName)
	{
		FString Map = Level;
		FString Head = "";
		FString Tail = "";
		while (Map.Split("/", Head, Tail))
			Map = Tail;
		return Map.IsEmpty() ? "" : Level + "." + Map + ":PersistentLevel." + ActorName;
	}

	// Levels stream in moved as a whole. Placed is where Level's own file puts an actor that never moves.
	bool FrameOf(FString Level, FString ActorName, FVector Placed, FVector& OutFrame)
	{
		AActor Anchor = Cast<AActor>(FindObject(nullptr, PlacedPath(Level, ActorName)));
		if (!System::IsValid(Anchor))
			return false;
		OutFrame = Anchor.ActorLocation - Placed;
		return true;
	}

	// Placed cooperative mechanisms of the levels loaded now; levels stream, so the lookup is redone every few seconds.
	void ResolveCoops(UItoMechanismCatalogState State)
	{
		const float Now = Time::GetRealTimeSeconds();
		if (Now - State.CoopResolvedAt < 3.f)
			return;
		State.CoopResolvedAt = Now;
		State.CoopActors.Empty();
		State.CoopActorRows.Empty();
		for (int Index = 0; Index < State.Coops.Num(); ++Index)
		{
			const FItoCoopRow& Row = State.Coops[Index];
			AActor Actor = Cast<AActor>(FindObject(nullptr, PlacedPath(Row.Level, Row.Actor)));
			if (System::IsValid(Actor) && !Actor.IsActorBeingDestroyed())
			{
				State.CoopActors.Add(Actor);
				State.CoopActorRows.Add(Index);
			}
		}
	}

	bool CoopClass(UItoMechanismCatalogState State, FString Class, FItoCoopClassRow& OutClass)
	{
		for (const FItoCoopClassRow& Row : State.CoopClasses)
		{
			if (Row.Class == Class)
			{
				OutClass = Row;
				return true;
			}
		}
		return false;
	}

	bool CoopOf(AActor Actor, FItoCoopClassRow& OutClass)
	{
		UItoMechanismCatalogState State = Catalog();
		if (State == nullptr || Actor == nullptr)
			return false;
		ResolveCoops(State);
		const int Index = State.CoopActors.FindIndex(Actor);
		return Index >= 0 && CoopClass(State, State.Coops[State.CoopActorRows[Index]].Class, OutClass);
	}

	// Streamed sub-levels of an earlier section stay loaded, so a
	// mechanism of the checkpoint's own sub-level ranks before any other one in reach.
	float CoopRank(float Distance, float Reach, bool bSameSection)
	{
		if (bSameSection)
			return Distance;
		return Distance + Reach;
	}

	bool InSection(AActor Actor, FString Section)
	{
		return Section.Len() >= 4 && PackageOf(Actor).Contains(Section);
	}

	// A trigger that only starts music, voice, sound or a hint; nobody has to stay at it.
	bool IsCueOnly(FString Label)
	{
		const FString Low = Label.ToLower();
		return Low.StartsWith("vo_") || Low.EndsWith("vo") || Low.Contains("_vo_") || Low.Contains("vobark") || Low.Contains("musictrigger")
			|| Low.Contains("music_trigger") || Low.Contains("_audio_") || Low.EndsWith("bark") || Low.EndsWith("hint");
	}

	AActor NearestCoop(FVector Location, float Reach, float Height, FItoCoopClassRow& OutClass, FString Section = "")
	{
		UItoMechanismCatalogState State = Catalog();
		if (State == nullptr)
			return nullptr;
		ResolveCoops(State);
		AActor Best;
		float BestDistance = Reach * 2.f;
		for (AActor Actor : State.CoopActors)
		{
			if (!System::IsValid(Actor) || FMath::Abs(Actor.ActorLocation.Z - Location.Z) > Height || IsCueOnly(Actor.Name.ToString()))
				continue;
			const float Range = Actor.ActorLocation.Distance(Location);
			if (Range > Reach)
				continue;
			const float Distance = CoopRank(Range, Reach, InSection(Actor, Section));
			if (Distance < BestDistance)
			{
				Best = Actor;
				BestDistance = Distance;
			}
		}
		return Best != nullptr && CoopOf(Best, OutClass) ? Best : nullptr;
	}

	// The circus stacks its mechanisms (the trapezes hang high above the wheels), so this search has no height limit.
	AActor NearestCoopOfClasses(FVector Location, float Reach, TArray<FString> Classes, FItoCoopClassRow& OutClass)
	{
		UItoMechanismCatalogState State = Catalog();
		if (State == nullptr || Classes.Num() == 0)
			return nullptr;
		ResolveCoops(State);
		AActor Best;
		float BestDistance = Reach;
		for (int Index = 0; Index < State.CoopActors.Num(); ++Index)
		{
			AActor Actor = State.CoopActors[Index];
			if (!System::IsValid(Actor) || !Classes.Contains(State.Coops[State.CoopActorRows[Index]].Class))
				continue;
			const float Distance = Actor.ActorLocation.Distance(Location);
			if (Distance < BestDistance)
			{
				Best = Actor;
				BestDistance = Distance;
			}
		}
		return Best != nullptr && CoopOf(Best, OutClass) ? Best : nullptr;
	}

	void CoopAround(FVector Location, float Reach, TArray<FString>& Out)
	{
		UItoMechanismCatalogState State = Catalog();
		if (State == nullptr)
			return;
		ResolveCoops(State);
		for (int Index = 0; Index < State.CoopActors.Num() && Out.Num() < 8; ++Index)
		{
			AActor Actor = State.CoopActors[Index];
			FItoCoopClassRow Class;
			if (!System::IsValid(Actor) || Actor.ActorLocation.Distance(Location) > Reach
				|| !CoopClass(State, State.Coops[State.CoopActorRows[Index]].Class, Class))
				continue;
			Out.Add(Actor.Name.ToString() + " (" + Class.Class + ", " + int(Actor.ActorLocation.Distance(Location)) + " uu): needs " + Class.Dependency
				+ "; solo: " + Class.Adaptation);
		}
	}

	bool FindHose(FString Level, FString Hose, FItoHoseRow& OutRow)
	{
		UItoMechanismCatalogState State = Catalog();
		if (State == nullptr)
			return false;
		for (const FItoHoseRow& Row : State.Hoses)
		{
			if (Row.Level == Level && Row.Hose == Hose)
			{
				OutRow = Row;
				return true;
			}
		}
		return false;
	}

	// Targets of one hose in one flow direction, best first.
	void StagesOf(FString Level, FString Hose, bool bFrontBlows, TArray<FItoHoseStageRow>& OutRows)
	{
		UItoMechanismCatalogState State = Catalog();
		if (State == nullptr)
			return;
		for (const FItoHoseStageRow& Row : State.Stages)
		{
			if (Row.Level == Level && Row.Hose == Hose && Row.bFrontBlows == bFrontBlows)
				OutRows.Add(Row);
		}
	}

	bool HasStages(FString Level, FString Hose)
	{
		UItoMechanismCatalogState State = Catalog();
		if (State == nullptr)
			return false;
		for (const FItoHoseStageRow& Row : State.Stages)
		{
			if (Row.Level == Level && Row.Hose == Hose)
				return true;
		}
		return false;
	}

	void EffectsOf(FString Level, FString Target, TArray<FItoStageEffectRow>& OutRows)
	{
		UItoMechanismCatalogState State = Catalog();
		if (State == nullptr)
			return;
		for (const FItoStageEffectRow& Row : State.Effects)
		{
			if (Row.Level == Level && Row.Target == Target)
				OutRows.Add(Row);
		}
	}

	FString GroundPoundPartner(FString Level, FString Button)
	{
		UItoMechanismCatalogState State = Catalog();
		if (State == nullptr)
			return "";
		for (const FItoGroundPoundPairRow& Row : State.Pairs)
		{
			if (Row.Level != Level)
				continue;
			if (Row.First == Button)
				return Row.Second;
			if (Row.Second == Button)
				return Row.First;
		}
		return "";
	}

	// The ground pound button whose events call Method on Target.
	FString ButtonCalling(FString Level, FString Target, FString Method)
	{
		UItoMechanismCatalogState State = Catalog();
		if (State == nullptr)
			return "";
		for (const FItoButtonActionRow& Row : State.Actions)
		{
			if (Row.Level == Level && Row.Target == Target && Row.Method == Method)
				return Row.Button;
		}
		return "";
	}

	// The placed actor on which the events of Button call Method.
	AActor TargetCalledBy(AActor Button, FString Method)
	{
		UItoMechanismCatalogState State = Catalog();
		if (State == nullptr || Button == nullptr)
			return nullptr;
		const FString Level = PackageOf(Button);
		const FString Name = Button.Name.ToString();
		for (const FItoButtonActionRow& Row : State.Actions)
		{
			if (Row.Level == Level && Row.Button == Name && Row.Method == Method)
				return LevelActor(Button, Row.Target);
		}
		return nullptr;
	}

	// The other interaction region of a two-cord mechanism: the same Level, the partner spline and component index.
	bool GrindPartner(FString Level, FString Spline, int Index, FItoGrindPairRow& OutRow, FString& OutSpline, int& OutIndex)
	{
		UItoMechanismCatalogState State = Catalog();
		if (State == nullptr)
			return false;
		for (const FItoGrindPairRow& Row : State.Grinds)
		{
			if (Row.Level != Level)
				continue;
			if (Row.FirstSpline == Spline && Row.FirstIndex == Index)
			{
				OutRow = Row;
				OutSpline = Row.SecondSpline;
				OutIndex = Row.SecondIndex;
				return true;
			}
			if (Row.SecondSpline == Spline && Row.SecondIndex == Index)
			{
				OutRow = Row;
				OutSpline = Row.FirstSpline;
				OutIndex = Row.FirstIndex;
				return true;
			}
		}
		return false;
	}

	AActor GrindMechanismActor(FItoGrindPairRow Row)
	{
		return Cast<AActor>(FindObject(nullptr, PlacedPath(Row.Level, Row.Mechanism)));
	}

	bool GrindRowOf(AActor Actor, FItoGrindPairRow& OutRow)
	{
		UItoMechanismCatalogState State = Catalog();
		if (State == nullptr || Actor == nullptr)
			return false;
		const FString Level = PackageOf(Actor);
		const FString Name = Actor.Name.ToString();
		for (const FItoGrindPairRow& Row : State.Grinds)
		{
			if (Row.Level == Level && Row.Mechanism == Name)
			{
				OutRow = Row;
				return true;
			}
		}
		return false;
	}

	// The loaded two-cord mechanism nearest the human, for the HUD, the report and the adapter answer.
	bool NearestGrindMechanism(AHazePlayerCharacter Human, float Reach, FItoGrindPairRow& OutRow, AActor& OutActor)
	{
		UItoMechanismCatalogState State = Catalog();
		if (State == nullptr || Human == nullptr)
			return false;
		float Best = Reach;
		bool bFound = false;
		for (const FItoGrindPairRow& Row : State.Grinds)
		{
			AActor Actor = GrindMechanismActor(Row);
			if (Actor == nullptr || Actor.IsActorBeingDestroyed())
				continue;
			const float Distance = Actor.ActorLocation.Distance(Human.ActorLocation);
			if (Distance < Best)
			{
				Best = Distance;
				OutRow = Row;
				OutActor = Actor;
				bFound = true;
			}
		}
		return bFound;
	}
}
