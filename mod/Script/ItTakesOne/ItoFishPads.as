import ItTakesOne.ItoLog;
import ItTakesOne.ItoFountain;

class UItoFishPadsState : UObjectTickable
{
	TArray<AActor> Pads;
	float ScanAt = -100.f;
	int HumanPad = -1;
	int HumanLane = 1;
	bool bHumanPast = false;
	bool bDone = false;
	float DoneAt = -100.f;
	float BlockedAt = -1.f;
	float RanAt = -100.f;
	FVector Goal;
	int Standing = -1;
	int Target = -1;
	int Confirmed = -1;
	FString Step = "";
};

namespace UItoFishPadsState
{
	UItoFishPadsState Get()
	{
		return Cast<UItoFishPadsState>(Game::GetSingleton(UItoFishPadsState::StaticClass()));
	}
};

// The pond of the fish fountains: a frog on one plate washes the next one, which lies in the other row, and it silts up again soon
// after the frog leaves. The pads are kept in the order they wash each other, even ones in the near row, so the two frogs take a row each.
namespace ItoFishPads
{
	const float ScanEvery = 2.f;
	const float PadReach = 1100.f;
	const float Shore = -2500.f;
	const float Before = -8500.f;
	const float Past = 11300.f;
	const float LeftSide = -3500.f;
	const float RightSide = 13500.f;
	const float Height = 3000.f;
	const float LaneMargin = 1000.f;
	const float AtEntry = 400.f;
	const float BlockedFor = 5.f;
	const float DoneSettles = 6.f;
	const float Middle = 250.f;
	const float ButtonDown = -219.f;

	FVector Offset(FVector At)
	{
		return At - UItoFishPadsState::Get().Pads[0].ActorLocation;
	}

	// Along the rows, toward the far shore.
	float Along(FVector At)
	{
		const FVector Away = Offset(At);
		return Away.X * -0.9235f + Away.Y * 0.3837f;
	}

	float Across(FVector At)
	{
		const FVector Away = Offset(At);
		return Away.X * 0.3837f + Away.Y * 0.9235f;
	}

	FVector Entry(int Lane)
	{
		const FVector First = UItoFishPadsState::Get().Pads[0].ActorLocation;
		return Lane == 0 ? First + FVector(4336.f, -1183.f, 515.f) : First + FVector(7364.f, 4718.f, 515.f);
	}

	FVector Exit(int Lane)
	{
		const FVector First = UItoFishPadsState::Get().Pads[0].ActorLocation;
		return Lane == 0 ? First + FVector(-12256.f, 5436.f, 800.f) : First + FVector(-8809.f, 12704.f, 800.f);
	}

	// The order of washing: both rows advance together, the near one first.
	void SortPads(TArray<AActor>& Pads)
	{
		const FVector Way = FVector(-0.9235f + 0.3837f * 0.2f, 0.3837f + 0.9235f * 0.2f, 0.f);
		for (int Index = 1; Index < Pads.Num(); ++Index)
		{
			for (int At = Index; At > 0 && Pads[At].ActorLocation.DotProduct(Way) < Pads[At - 1].ActorLocation.DotProduct(Way); --At)
				Pads.Swap(At, At - 1);
		}
	}

	bool Find()
	{
		UItoFishPadsState State = UItoFishPadsState::Get();
		if (State == nullptr)
			return false;
		const bool bKnown = State.Pads.Num() == 6 && System::IsValid(State.Pads[0]);
		if (!bKnown && Time::GetRealTimeSeconds() - State.ScanAt > ScanEvery)
		{
			State.ScanAt = Time::GetRealTimeSeconds();
			State.Pads.Empty();
			State.HumanPad = -1;
			State.bDone = false;
			TArray<AActor> Found;
			Gameplay::GetAllActorsOfClass(AHazeActor::StaticClass(), Found);
			for (AActor Actor : Found)
			{
				if (ItoFountain::IsNamed(Actor, "ButtonActivatedFountain"))
					State.Pads.Add(Actor);
			}
			SortPads(State.Pads);
		}
		return State.Pads.Num() == 6 && System::IsValid(State.Pads[0]);
	}

	int PadUnder(FVector At)
	{
		UItoFishPadsState State = UItoFishPadsState::Get();
		for (int Index = 0; Index < State.Pads.Num(); ++Index)
		{
			if (State.Pads[Index].ActorLocation.Dist2D(At) < PadReach)
				return Index;
		}
		return -1;
	}

	// The Blueprint acts when the button reaches the end of its way, from -170 down to -220; a frog that leaves earlier has pressed nothing.
	bool IsPressed(int Pad)
	{
		TArray<UStaticMeshComponent> Parts;
		UItoFishPadsState::Get().Pads[Pad].GetComponentsByClass(Parts);
		for (UStaticMeshComponent Part : Parts)
		{
			if (Part.Name == n"Button")
				return Part.RelativeLocation.Z < ButtonDown;
		}
		return false;
	}

	bool IsClean(int Pad)
	{
		TArray<UStaticMeshComponent> Parts;
		UItoFishPadsState::Get().Pads[Pad].GetComponentsByClass(Parts);
		for (UStaticMeshComponent Part : Parts)
		{
			if (Part.HasTag(n"Slime"))
				return false;
		}
		return true;
	}

	// Called every tick of the human's ride; true while the companion's frog works the pads instead of following.
	bool Runs(FVector HumanAt, bool bHumanGrounded, FVector CompanionAt)
	{
		if (!Find())
			return false;
		UItoFishPadsState State = UItoFishPadsState::Get();
		const float Way = Along(HumanAt);
		const float Side = Across(HumanAt);
		const float Up = Offset(HumanAt).Z;
		if (Way < Before || Side < LeftSide || Side > RightSide || Up > Height || Up < -Height)
		{
			State.HumanPad = -1;
			State.Confirmed = -1;
			return false;
		}
		State.bHumanPast = Way > Past;
		if (State.bHumanPast && (Along(CompanionAt) > Past || Along(CompanionAt) < Before))
			return false;
		State.RanAt = Time::GetGameTimeSeconds();
		if (!bHumanGrounded)
			return true;
		State.HumanPad = PadUnder(HumanAt);
		if (State.HumanPad >= 0)
			State.HumanLane = State.HumanPad % 2;
		else if (Way < Shore)
		{
			const float Other = HumanAt.Dist2D(Entry(1 - State.HumanLane));
			if (Other + LaneMargin < HumanAt.Dist2D(Entry(State.HumanLane)))
				State.HumanLane = 1 - State.HumanLane;
		}
		return true;
	}

	void UpdateDone(UItoFishPadsState State, int Pad)
	{
		const float Now = Time::GetGameTimeSeconds();
		if (!State.bDone && (Pad == 5 || State.HumanPad == 5) && IsPressed(5))
		{
			State.bDone = true;
			State.DoneAt = Now;
			ItoLog::Info("Garden", "the last plate of the fish fountains is pressed");
		}
		else if (State.bDone && Now - State.DoneAt > DoneSettles && !IsClean(1) && !IsClean(3))
			State.bDone = false;
	}

	void NotePressed(UItoFishPadsState State, int Pad)
	{
		State.Standing = Pad;
		if (Pad < 0)
			State.Confirmed = -1;
		else if (State.Confirmed != Pad && IsPressed(Pad))
		{
			State.Confirmed = Pad;
			ItoLog::Info("Garden", "plate " + (Pad + 1) + " is down under the companion's frog; the human is on plate " + (State.HumanPad + 1));
		}
	}

	// Waits for the mud to be washed off; a plate that stays covered puts the frog back on the shore, as the original does after a fall.
	bool HopToPad(UItoFishPadsState State, int Pad, bool bBack, FVector Return, bool& bOutLeap, bool& bOutPlace)
	{
		State.Target = Pad;
		if (IsClean(Pad))
		{
			State.BlockedAt = -1.f;
			State.Goal = State.Pads[Pad].ActorLocation;
			State.Step = "Jumping to plate " + (Pad + 1);
			bOutLeap = true;
			return true;
		}
		const float Now = Time::GetGameTimeSeconds();
		if (State.BlockedAt < 0.f)
			State.BlockedAt = Now;
		State.Step = "Waiting for plate " + (Pad + 1) + " to be washed";
		if (State.HumanPad >= 0 && State.HumanPad == Pad - 1 && !IsPressed(State.HumanPad))
			State.Step = "Waiting for the human to press plate " + Pad;
		if (bBack && Now - State.BlockedAt > BlockedFor)
		{
			State.BlockedAt = -1.f;
			State.Goal = Return;
			bOutPlace = true;
		}
		return false;
	}

	// Where the companion's frog goes from the ground it stands on: State.Goal, by a jump or on foot.
	bool Next(FVector Here, bool& bOutLeap, bool& bOutPlace)
	{
		bOutLeap = false;
		bOutPlace = false;
		UItoFishPadsState State = UItoFishPadsState::Get();
		const int Pad = PadUnder(Here);
		UpdateDone(State, Pad);
		NotePressed(State, Pad);
		State.Target = -1;
		if (Along(Here) > Past)
		{
			State.Step = "Waiting on the far shore";
			return false;
		}
		if (State.bDone || State.bHumanPast)
		{
			const int Row = Pad >= 0 ? Pad % 2 : 1 - State.HumanLane;
			if (Pad >= 4)
			{
				State.Goal = Exit(Row);
				State.Step = "Jumping to the far shore";
				bOutLeap = true;
				return true;
			}
			if (Pad < 0 && Here.Dist2D(Entry(Row)) > AtEntry)
			{
				State.Goal = Entry(Row);
				State.Step = "Riding to its row";
				return true;
			}
			const int Ahead = Pad >= 0 ? Pad + 2 : Row;
			return HopToPad(State, Ahead, State.bHumanPast, Exit(Row), bOutLeap, bOutPlace);
		}
		const int Lane = 1 - State.HumanLane;
		if (Pad >= 0 && Pad % 2 != Lane)
		{
			State.Goal = Pad < 2 ? Entry(Pad % 2) : Entry(Lane);
			State.Step = "Back to the shore for the other row";
			bOutLeap = Pad < 2;
			bOutPlace = !bOutLeap;
			return bOutLeap;
		}
		if (Pad < 0 && Here.Dist2D(Entry(Lane)) > AtEntry)
		{
			State.Goal = Entry(Lane);
			State.Step = "Riding to its row";
			return true;
		}
		int Want = FMath::Min(State.HumanPad + 1, 4 + Lane);
		if (State.HumanPad < 0 && Lane == 1)
			Want = -1;
		if (Want < 0 && Pad == 1)
		{
			State.Goal = Entry(1);
			State.Step = "Back to the shore until the human is on the first plate";
			bOutLeap = true;
			return true;
		}
		if (Pad == Want || (Want < 0 && Pad < 0))
		{
			State.BlockedAt = -1.f;
			State.Target = Pad;
			if (Pad >= 0 && !IsPressed(Pad) && State.Pads[Pad].ActorLocation.Dist2D(Here) > Middle)
			{
				State.Goal = State.Pads[Pad].ActorLocation;
				State.Step = "Moving onto the middle of plate " + (Pad + 1);
				return true;
			}
			if (Pad < 0)
				State.Step = "Waiting for the human's first plate";
			else
				State.Step = (IsPressed(Pad) ? "Holding plate " : "Waiting for the button of plate ") + (Pad + 1);
			return false;
		}
		if (Pad < 0)
			return HopToPad(State, Lane, false, Entry(Lane), bOutLeap, bOutPlace);
		const bool bBack = Want < Pad;
		const int Toward = bBack ? Pad - 2 : Pad + 2;
		return HopToPad(State, Toward, bBack, Entry(Lane), bOutLeap, bOutPlace);
	}

	// A plate that silted up is no place to come back to.
	FVector FallPlace(FVector Safe)
	{
		const int Pad = PadUnder(Safe);
		if (Pad >= 0 && !IsClean(Pad))
			return Entry(Pad % 2);
		return Safe;
	}

	bool IsRunning()
	{
		UItoFishPadsState State = UItoFishPadsState::Get();
		return State != nullptr && Time::GetGameTimeSeconds() - State.RanAt < 2.f;
	}

	bool HoldsPressed()
	{
		UItoFishPadsState State = UItoFishPadsState::Get();
		return State.Standing >= 0 && State.Standing == State.Confirmed && State.Standing == State.Target;
	}

	FString PlateName(int Pad)
	{
		if (Pad < 0)
			return "none";
		return "" + (Pad + 1);
	}

	FString Rows()
	{
		return UItoFishPadsState::Get().HumanLane == 0 ? "companion plates 2, 4, 6; human plates 1, 3, 5" : "companion plates 1, 3, 5; human plates 2, 4, 6";
	}

	FString Plates()
	{
		UItoFishPadsState State = UItoFishPadsState::Get();
		FString Clean = "";
		for (int Index = 0; Index < State.Pads.Num(); ++Index)
		{
			if (IsClean(Index))
				Clean += (Clean.IsEmpty() ? "" : ", ") + (Index + 1);
		}
		return "on plate " + PlateName(State.Standing) + ", target " + PlateName(State.Target) + ", confirmed down " + PlateName(State.Confirmed)
			+ "; human on plate " + PlateName(State.HumanPad) + (State.HumanPad >= 0 ? (IsPressed(State.HumanPad) ? " (down)" : " (not down)") : "") + "; washed " + Clean;
	}

	FString Describe()
	{
		UItoFishPadsState State = UItoFishPadsState::Get();
		if (!IsRunning() || !System::IsValid(State.Pads[0]))
			return "";
		return "fish fountains: " + State.Step + "; " + Rows() + "; " + Plates() + (State.bDone ? "; all washed" : "");
	}
}
