import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoMechanisms;

class UItoWindWalkState : UObjectTickable
{
	AActor Goal;
	FVector Frame;
	float ResolvedAt = -100.f;

	bool bEngaged = false;
	bool bCarrying = false;
	int Post = 0;

	FString Step = "";
	FString Outcome = "none";
};

namespace UItoWindWalkState
{
	UItoWindWalkState Get()
	{
		return Cast<UItoWindWalkState>(Game::GetSingleton(UItoWindWalkState::StaticClass()));
	}
};

// The climb to the tower: the wind blows back whoever holds no sign and stands behind no cover, so one goes ahead and the other
// launches to them or rides on their back. The companion feels no wind and always takes the next post.
namespace ItoWindWalk
{
	const FString Climb = "/Game/Maps/SnowGlobe/Mountain/SnowGlobe_Mountain_WindWalk_BP";
	const FString StartName = "Checkpoint_WindWalk_2";
	const float ResolveEvery = 3.f;
	const int Posts = 18;
	const float ReachedShare = 0.12f;
	const float OffCourse = 3500.f;
	const float KeepWithin = 5500.f;
	const float ByPost = 450.f;

	// ------------------------------------------------------------------ rules

	FVector Frame()
	{
		UItoWindWalkState State = UItoWindWalkState::Get();
		return State == nullptr ? FVector::ZeroVector : State.Frame;
	}

	// Beside each sign, behind each cover and the turns between them, from the foot of the hill to the cover past the narrow ledge.
	FVector PostPlace(int Index)
	{
		if (Index <= 0)
			return FVector(-13400.f, -97500.f, 13450.f);
		if (Index == 1)
			return FVector(-13450.f, -91900.f, 13800.f);
		if (Index == 2)
			return FVector(-12119.f, -90000.f, 14600.f);
		if (Index == 3)
			return FVector(-14700.f, -86500.f, 15750.f);
		if (Index == 4)
			return FVector(-11868.f, -84300.f, 16700.f);
		if (Index == 5)
			return FVector(-8750.f, -84250.f, 17100.f);
		if (Index == 6)
			return FVector(-9800.f, -80450.f, 18550.f);
		if (Index == 7)
			return FVector(-6250.f, -78950.f, 19300.f);
		if (Index == 8)
			return FVector(-5786.f, -75161.f, 20850.f);
		if (Index == 9)
			return FVector(-6450.f, -74850.f, 20860.f);
		if (Index == 10)
			return FVector(-6800.f, -74300.f, 21050.f);
		if (Index == 11)
			return FVector(-9500.f, -73900.f, 21030.f);
		if (Index == 12)
			return FVector(-9850.f, -74000.f, 20870.f);
		if (Index == 13)
			return FVector(-9500.f, -73600.f, 21060.f);
		if (Index == 14)
			return FVector(-9900.f, -73250.f, 21340.f);
		if (Index == 15)
			return FVector(-11700.f, -73000.f, 21320.f);
		if (Index == 16)
			return FVector(-12150.f, -73500.f, 20900.f);
		return Index == 17 ? FVector(-12700.f, -74200.f, 20560.f) : FVector(-13100.f, -74250.f, 20580.f);
	}

	FVector Post(int Index)
	{
		return PostPlace(Index) + Frame();
	}

	float Along(FVector At)
	{
		float Best = -1.f;
		float Nearest = OffCourse;
		for (int Index = 0; Index < Posts; ++Index)
		{
			const FVector From = Post(Index);
			const FVector Leg = Post(Index + 1) - From;
			const FVector Offset = At - From;
			const float Share = FMath::Clamp(Offset.DotProduct(Leg) / Leg.DotProduct(Leg), 0.f, 1.f);
			const FVector Off = Offset - Leg * Share;
			const float Away = Off.Size();
			if (Away >= Nearest)
				continue;
			Nearest = Away;
			Best = float(Index) + Share;
		}
		return Best;
	}

	// The climb ends where the last cover begins; from there the pair walks on and the two ledges take over.
	bool OnClimb(float Progress)
	{
		return Progress > 0.f && Progress < float(Posts) - ReachedShare;
	}

	// A turn of the way offers neither a sign nor a cover.
	bool IsTurn(int Index)
	{
		return (Index >= 9 && Index <= 11) || (Index >= 13 && Index <= 17);
	}

	int NextPost(float Progress)
	{
		const int First = FMath::FloorToInt(Progress + ReachedShare) + 1;
		for (int Index = First; Index < Posts; ++Index)
		{
			if (!IsTurn(Index))
				return Index;
		}
		return Posts;
	}

	// The next point of the way for a character at Progress who is headed for a post.
	int NextStep(float Progress, int Goal)
	{
		if (Progress < float(Goal))
			return FMath::Min(FMath::FloorToInt(Progress + ReachedShare) + 1, Goal);
		return FMath::Max(FMath::CeilToInt(Progress - ReachedShare) - 1, Goal);
	}

	// Standing beside the post counts as having reached it, on whatever side of it.
	float Reached(int Held, float Progress, FVector At)
	{
		return At.Distance(Post(Held)) < ByPost ? FMath::Max(Progress, float(Held)) : Progress;
	}

	// Ahead it stays as long as the human can still launch there; a human blown back far gets it back within reach.
	int PostFor(int Held, float Progress, float Apart)
	{
		const int Next = NextPost(Progress);
		return Held > Next && Apart < KeepWithin ? Held : Next;
	}

	// On its back the human is carried on, one post after the other.
	int CarriesTo(int Held, float Companion)
	{
		return FMath::Max(Held, NextPost(Companion));
	}

	// Steps too high to walk and the gap at the end of the narrow ledge.
	bool JumpsTo(int Next)
	{
		return Next == 10 || Next == 13 || Next == 14 || Next == 17;
	}

	// ------------------------------------------------------------------ live climb

	bool Resolve(UItoWindWalkState State)
	{
		if (System::IsValid(State.Goal))
			return true;
		if (Time::GetRealTimeSeconds() - State.ResolvedAt < ResolveEvery)
			return false;
		State.ResolvedAt = Time::GetRealTimeSeconds();
		State.Goal = Cast<AActor>(FindObject(nullptr, ItoMechanisms::PlacedPath(Climb, StartName)));
		return System::IsValid(State.Goal) && ItoMechanisms::FrameOf(Climb, StartName, FVector(-9949.f, -73981.f, 20929.f), State.Frame);
	}

	bool CarriesRider(AHazePlayerCharacter Player)
	{
		UItoWindWalkState State = UItoWindWalkState::Get();
		return State != nullptr && State.bEngaged && ItoSolo::IsCompanion(Player);
	}

	FString Describe()
	{
		UItoWindWalkState State = UItoWindWalkState::Get();
		if (State == nullptr)
			return "none";
		if (!State.bEngaged)
			return "idle; last outcome: " + State.Outcome;
		return State.Step + "; companion to post " + State.Post + " of " + Posts + " at " + ItoLog::Location(Post(State.Post)) + (State.bCarrying ? ", the human on its back" : "")
			+ "; last outcome: " + State.Outcome;
	}
}
