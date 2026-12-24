import ItTakesOne.ItoGardenAim;
import ItTakesOne.ItoLog;
import Cake.Environment.GPUSimulations.PurpleGuckCleanableByWater;

class UItoSapWallState : UObjectTickable
{
	ACleanableSurface Wall;
	float ScanAt = -100.f;
	int Stage = 0;
	FVector Goal;
	float Nearest = -1.f;
	float NearestAt = -100.f;
	float WashAt = -100.f;
	int WashStep = 0;
	bool bWashing = false;
	FString Step = "";
};

namespace UItoSapWallState
{
	UItoSapWallState Get()
	{
		return Cast<UItoSapWallState>(Game::GetSingleton(UItoSapWallState::StaticClass()));
	}
};

// The sap wall: May's water opens a strip that flows back, and Cody's spider crosses on it. Places are relative to the wall's curve.
namespace ItoSapWall
{
	const float ScanEvery = 3.f;
	const float WallReach = 16000.f;
	const float MaySide = 4500.f;
	const float NearWall = 500.f;
	const float AheadSteps = 5.f;
	const float StepAlong = 0.05f;
	const float WashAhead = 0.07f;
	const float WashReach = 5500.f;
	const float WashEvery = 0.35f;
	const float StallTime = 15.f;
	const float Arrive = 450.f;
	const int AtWheel = 5;
	const int Finished = 6;

	FVector MayPlace(FVector Curve)
	{
		return Curve + FVector(-8045.f, 218.f, -630.f);
	}

	// Cody's checkpoint before the wall, its far end, and the bank from which his vine reaches the wheel.
	FVector CodyPlace(FVector Curve, int Stage)
	{
		if (Stage == 1)
			return Curve + FVector(-12713.f, -453.f, 671.f);
		if (Stage == 3)
			return Curve + FVector(-4073.f, -13802.f, 900.f);
		return Curve + FVector(411.f, -11778.f, 828.f);
	}

	ACleanableSurface Find(FVector Near)
	{
		UItoSapWallState State = UItoSapWallState::Get();
		if (State == nullptr)
			return nullptr;
		if (!System::IsValid(State.Wall) && Time::GetRealTimeSeconds() - State.ScanAt > ScanEvery)
		{
			State.ScanAt = Time::GetRealTimeSeconds();
			State.Stage = 0;
			TArray<AActor> Found;
			Gameplay::GetAllActorsOfClass(ACleanableSurface::StaticClass(), Found);
			State.Wall = Found.Num() > 0 ? Cast<ACleanableSurface>(Found[0]) : nullptr;
		}
		if (!System::IsValid(State.Wall) || State.Wall.CurveSystem == nullptr || State.Wall.CurveSystem.ActorLocation.Dist2D(Near) > WallReach)
			return nullptr;
		return State.Wall;
	}

	bool IsOnWall(ACleanableSurface Wall, FVector Here)
	{
		const FVector Inside = Wall.CurveSystem.WorldLocationToTextureLocation(Here);
		return Inside.Z < 0.5f && Wall.CurveSystem.TextureLocationToWorldLocation(Inside).Distance(Here) < NearWall;
	}

	// The next washed place further along, at the height closest to where the spider is.
	bool NextWashed(ACleanableSurface Wall, FVector Here, FVector& OutPlace)
	{
		const FVector Inside = Wall.CurveSystem.WorldLocationToTextureLocation(Here);
		const float Along = FMath::Min(Inside.X + StepAlong, 0.995f);
		float Best = 100.f;
		for (int Row = 1; Row <= 16; ++Row)
		{
			const float Height = Row * 0.05f;
			const FVector Place = Wall.CurveSystem.TextureLocationToWorldLocation(FVector(Along, Height, 0.f));
			const float Turn = FMath::Abs(Height - Inside.Y);
			if (Turn < Best && Turn < 0.25f && Wall.CanStandOn(Place))
			{
				Best = Turn;
				OutPlace = Place;
			}
		}
		return Best < 100.f;
	}

	// The companion Cody's own way while the human May washes from her side; true while this wall is his task.
	bool CrossSap(FVector Here, FVector Up, FVector MayAt, FVector& OutWay, bool& bOutPlace, FVector& OutPlace)
	{
		OutWay = FVector::ZeroVector;
		bOutPlace = false;
		UItoSapWallState State = UItoSapWallState::Get();
		ACleanableSurface Wall = Find(MayAt);
		if (State == nullptr || Wall == nullptr || State.Stage >= Finished)
			return false;
		const FVector Curve = Wall.CurveSystem.ActorLocation;
		const float Now = Time::GetGameTimeSeconds();
		if (State.Stage == 0)
		{
			if (MayPlace(Curve).Distance(MayAt) > MaySide)
				return false;
			State.Stage = 1;
			State.Nearest = -1.f;
			ItoLog::Info("Garden", "the companion Cody takes his side of the sap wall");
			if (CodyPlace(Curve, 1).Distance(Here) > MaySide && !IsOnWall(Wall, Here))
			{
				OutPlace = CodyPlace(Curve, 1);
				bOutPlace = true;
				return true;
			}
		}
		if (State.Stage == AtWheel)
		{
			State.Step = "On the bank by the wheel";
			if (Here.Distance(MayAt) < MaySide * 0.6f)
				State.Stage = Finished;
			return true;
		}
		const FVector Inside = Wall.CurveSystem.WorldLocationToTextureLocation(Here);
		const bool bOn = IsOnWall(Wall, Here);
		if (State.Stage == 1 && bOn)
			State.Stage = 2;
		if (State.Stage == 2 && bOn && Inside.X > 0.96f)
			State.Stage = 3;
		if (State.Stage == 1)
		{
			State.Goal = Wall.CurveSystem.TextureLocationToWorldLocation(FVector(0.01f, FMath::Clamp(Inside.Y, 0.1f, 0.3f), 0.f));
			State.Step = "Going to the sap wall";
		}
		else if (State.Stage == 2)
		{
			if (!NextWashed(Wall, Here, State.Goal))
			{
				State.Step = "Waiting for May's water on the wall";
				State.NearestAt = Now;
				return true;
			}
			State.Step = "Crossing the washed wall";
		}
		else
		{
			State.Goal = CodyPlace(Curve, State.Stage);
			State.Step = "Going round to the wheel";
			if (Here.Distance(State.Goal) < Arrive)
			{
				State.Stage += 1;
				State.Nearest = -1.f;
				return true;
			}
		}
		const float Away = Here.Distance(State.Goal);
		if (State.Nearest < 0.f || Away < State.Nearest - 60.f || State.Stage == 2)
		{
			State.Nearest = Away;
			State.NearestAt = Now;
		}
		else if (Now - State.NearestAt > StallTime)
		{
			State.Nearest = -1.f;
			OutPlace = State.Goal;
			bOutPlace = true;
			return true;
		}
		const FVector Whole = State.Goal - Here;
		const FVector Flat = Whole.ConstrainToPlane(Up);
		OutWay = Flat.GetSafeNormal();
		return true;
	}

	// The companion May washes in front of the spiders on the wall: the human's way first, then her own. False lowers the hose.
	bool Wash(AHazePlayerCharacter May, FVector Here, FVector CodyAt)
	{
		UItoSapWallState State = UItoSapWallState::Get();
		ACleanableSurface Wall = Find(Here);
		if (State == nullptr || Wall == nullptr)
			return false;
		const bool bCody = IsNearWall(Wall, CodyAt);
		const FVector From = bCody ? CodyAt : Here;
		if ((!bCody && !IsNearWall(Wall, Here)) || Here.Distance(From) > WashReach)
		{
			StopWash(May);
			return false;
		}
		const float Now = Time::GetGameTimeSeconds();
		if (Now - State.WashAt > WashEvery)
		{
			State.WashAt = Now;
			State.WashStep = (State.WashStep + 1) % 3;
		}
		const FVector Inside = Wall.CurveSystem.WorldLocationToTextureLocation(From);
		// The sap flows down, so the strip is kept open from a little above.
		const float Along = FMath::Clamp(Inside.X + WashAhead * State.WashStep, 0.01f, 0.99f);
		const FVector Point = Wall.CurveSystem.TextureLocationToWorldLocation(FVector(Along, FMath::Clamp(Inside.Y + 0.05f, 0.08f, 0.9f), 0.f));
		ItoGardenAim::Aim(EItoGardenTool::Hose, Wall.WaterImpact, Point, true);
		May.SetCapabilityActionState(ActionNames::WeaponAim, EHazeActionState::Active);
		May.SetCapabilityActionState(ActionNames::WeaponFire, EHazeActionState::Active);
		if (!State.bWashing)
			ItoLog::Info("Garden", "the companion May washes the sap wall");
		State.bWashing = true;
		State.Step = bCody ? "Washing the wall ahead of Cody" : "Washing her own way along the wall";
		return true;
	}

	void StopWash(AHazePlayerCharacter May)
	{
		UItoSapWallState State = UItoSapWallState::Get();
		if (State == nullptr || !State.bWashing)
			return;
		State.bWashing = false;
		ItoGardenAim::Lower();
		May.SetCapabilityActionState(ActionNames::WeaponFire, EHazeActionState::Inactive);
		May.SetCapabilityActionState(ActionNames::WeaponAim, EHazeActionState::Inactive);
	}

	bool IsNearWall(ACleanableSurface Wall, FVector Here)
	{
		const FVector Inside = Wall.CurveSystem.WorldLocationToTextureLocation(Here);
		return Wall.CurveSystem.TextureLocationToWorldLocation(Inside).Distance(Here) < NearWall * 3.f;
	}

	bool IsWashing()
	{
		UItoSapWallState State = UItoSapWallState::Get();
		return State != nullptr && State.bWashing;
	}

	// The spider waits in front of sap that is not washed yet.
	bool IsSap(FVector Here, FVector Way)
	{
		ACleanableSurface Wall = Find(Here);
		return Wall != nullptr && IsOnWall(Wall, Here + Way * 250.f) && !Wall.CanStandOn(Here + Way * 250.f);
	}

	FString Describe()
	{
		UItoSapWallState State = UItoSapWallState::Get();
		return State != nullptr && (State.bWashing || (State.Stage > 0 && State.Stage < Finished)) ? State.Step : "";
	}
}
