import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoCoop;
import ItTakesOne.ItoAuthority;
import Cake.LevelSpecific.PlayRoom.SpaceStation.MoonBaboonFight.SpaceRocketImpactComponent;

class UItoRocketAssistState : UObjectTickable
{
	int CompanionHits = 0;
	bool bSteeringLogged = false;
};

namespace UItoRocketAssistState
{
	UItoRocketAssistState Get()
	{
		return Cast<UItoRocketAssistState>(Game::GetSingleton(UItoRocketAssistState::StaticClass()));
	}
};

// The companion's rocket is credited through the real impact component, so HitByRocket still raises RocketsPhaseFinished.
namespace ItoRocketAssist
{
	const FString Family = "MoonBaboonRockets";
	const int CompanionShare = 3;
	const float SteerStrength = 0.6f;
	const float SteerAngle = 25.f;

	bool CompanionRedirects(AActor Rocket, AHazePlayerCharacter Touched, USpaceRocketImpactComponent Impact)
	{
		if (Impact == nullptr || Touched == nullptr || !ItoSolo::IsCompanion(Touched))
			return false;
		UItoRocketAssistState State = UItoRocketAssistState::Get();
		if (State == nullptr || State.CompanionHits >= CompanionShare)
			return false;
		if (ItoCoop::CompanionPartFor(Rocket, Touched.OtherPlayer, Family, "companion " + ItoLog::PlayerName(Touched) + " rides its rocket into the UFO") == nullptr)
			return false;
		State.CompanionHits += 1;
		Impact.HitByRocket();
		ItoAuthority::Confirm("companion rocket hit the UFO (" + State.CompanionHits + " of " + CompanionShare + " companion hits)");
		ItoLog::Info("MoonBaboon", "companion " + ItoLog::PlayerName(Touched) + "'s rocket credited to the UFO through its impact component ("
			+ State.CompanionHits + " of " + CompanionShare + "); the remaining hits are the human's rides");
		return true;
	}

	int CompanionHits()
	{
		UItoRocketAssistState State = UItoRocketAssistState::Get();
		return State != nullptr ? State.CompanionHits : 0;
	}

	FVector2D SteerRide(AActor Rocket, AHazePlayerCharacter Rider, USceneComponent Target, FVector2D Input)
	{
		if (Rider == nullptr || Target == nullptr || !ItoSolo::IsHuman(Rider) || !ItoSolo::ShouldAdapt(Rocket, Family))
			return Input;
		const FVector ToTarget = Target.WorldLocation - Rocket.ActorLocation;
		const FRotator Wanted = ToTarget.Rotation();
		const float Yaw = FMath::FindDeltaAngleDegrees(Rocket.ActorRotation.Yaw, Wanted.Yaw);
		const float Pitch = FMath::FindDeltaAngleDegrees(Rocket.ActorRotation.Pitch, Wanted.Pitch);
		FVector2D Out = Input;
		Out.X = FMath::Clamp(Input.X + FMath::Clamp(Yaw / SteerAngle, -1.f, 1.f) * SteerStrength, -1.f, 1.f);
		Out.Y = FMath::Clamp(Input.Y + FMath::Clamp(Pitch / SteerAngle, -1.f, 1.f) * SteerStrength, -1.f, 1.f);
		UItoRocketAssistState State = UItoRocketAssistState::Get();
		if (State != nullptr && !State.bSteeringLogged)
		{
			State.bSteeringLogged = true;
			ItoLog::Info("MoonBaboon", ItoLog::PlayerName(Rider) + " rides a rocket: steering toward the UFO assisted (strength "
				+ FMath::RoundToInt(SteerStrength * 100.f) + "%); the stick still steers");
		}
		return Out;
	}

	void Reset()
	{
		UItoRocketAssistState State = UItoRocketAssistState::Get();
		if (State != nullptr)
			State.CompanionHits = 0;
	}
}
