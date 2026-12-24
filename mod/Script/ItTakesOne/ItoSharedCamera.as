import ItTakesOne.ItoLog;
import Vino.Camera.Components.CameraUserComponent;

enum EItoSharedCameraStep
{
	Keep,
	Take,
	Release
};

class UItoSharedCameraState : UObjectTickable
{
	UPROPERTY()
	AHazeCameraActor Taken;

	UPROPERTY()
	AActor LastOwner;

	AHazePlayerCharacter LastHuman;
	float TakenAt = -100.f;
	bool bFresh = true;
	int Takes = 0;
	FString LastName = "";
	TArray<FString> History;
};

namespace UItoSharedCameraState
{
	UItoSharedCameraState Get()
	{
		return Cast<UItoSharedCameraState>(Game::GetSingleton(UItoSharedCameraState::StaticClass()));
	}
};

// The mole chase gives its cameras to May only and the microphone chase to Cody only, each showing that screen to both players;
// the human who is the other character plays through the same ones.
namespace ItoSharedCamera
{
	const FString MayCameraLevel = "Garden_MoleTunnels_Chase_BP";
	const FString CodyCameraLevel = "Music_Backstage_MicrophoneChase_BP";
	const float RetryInterval = 0.5f;
	const float DefaultBlend = 2.f;
	const int HistorySize = 8;

	// A sequence or a camera volume on the companion is neither shared nor its own: what the human has stays.
	EItoSharedCameraStep Decide(bool bShared, bool bCompanionOnOwn, bool bTaken, bool bSame, bool bHumanOnOwn, float SinceTaken)
	{
		if (bCompanionOnOwn)
			return bTaken ? EItoSharedCameraStep::Release : EItoSharedCameraStep::Keep;
		if (!bShared)
			return EItoSharedCameraStep::Keep;
		if (!bTaken || !bSame)
			return EItoSharedCameraStep::Take;
		// A restart resets the human's cameras under the same level camera.
		if (bHumanOnOwn && SinceTaken >= RetryInterval)
			return EItoSharedCameraStep::Take;
		return EItoSharedCameraStep::Keep;
	}

	// The level's own blend, except where the human has just appeared in the middle of the stretch.
	float BlendFor(bool bFresh, bool bSame, float LevelBlend)
	{
		if (bFresh || bSame)
			return 0.f;
		return LevelBlend >= 0.f ? LevelBlend : DefaultBlend;
	}

	AActor OwnerOf(AHazePlayerCharacter Player)
	{
		if (Player == nullptr)
			return nullptr;
		UHazeCameraComponent Camera = Player.GetCurrentlyUsedCamera();
		if (Camera == nullptr)
			return nullptr;
		return Camera.Owner;
	}

	AHazeCameraActor SharedBy(AActor CameraOwner, FString Level)
	{
		AHazeCameraActor Camera = Cast<AHazeCameraActor>(CameraOwner);
		if (Camera == nullptr || !System::GetPathName(Camera).Contains(Level))
			return nullptr;
		return Camera;
	}

	void NewSharedView()
	{
		UItoSharedCameraState State = UItoSharedCameraState::Get();
		if (State == nullptr)
			return;
		State.Taken = nullptr;
		State.TakenAt = -100.f;
		State.bFresh = true;
	}

	void GiveBackShared(AHazePlayerCharacter Human, UObject Instigator, FString Why)
	{
		UItoSharedCameraState State = UItoSharedCameraState::Get();
		if (State == nullptr || State.Taken == nullptr)
			return;
		State.Taken = nullptr;
		Human.DeactivateCameraByInstigator(Instigator, 0.f);
		ItoLog::Info("Camera", ItoLog::PlayerName(Human) + " gives the level's shared camera back: " + Why);
	}

	void Update(AHazePlayerCharacter Human, UObject Instigator)
	{
		UItoSharedCameraState State = UItoSharedCameraState::Get();
		if (State == nullptr || Human.OtherPlayer == nullptr || Game::IsInLoadingScreen())
			return;
		AActor HumanOwner = OwnerOf(Human);
		NoteViewCamera(State, Human, HumanOwner);
		AActor CompanionOwner = OwnerOf(Human.OtherPlayer);
		AHazeCameraActor Shared = SharedBy(CompanionOwner, Human.IsCody() ? MayCameraLevel : CodyCameraLevel);
		const bool bSame = State.Taken == Shared;
		const EItoSharedCameraStep Step = Decide(Shared != nullptr, CompanionOwner == Human.OtherPlayer, State.Taken != nullptr, bSame,
			HumanOwner == Human, Time::GetRealTimeSeconds() - State.TakenAt);
		if (Step == EItoSharedCameraStep::Take)
			TakeShared(State, Human, Instigator, Shared, HumanOwner, BlendFor(State.bFresh, bSame, Human.OtherPlayer.GetCurrentlyUsedCamera().LastActivationBlend.BlendTime));
		else if (Step == EItoSharedCameraStep::Release)
		{
			State.Taken = nullptr;
			Human.DeactivateCameraByInstigator(Instigator);
			ItoLog::Info("Camera", ItoLog::PlayerName(Human) + " returns to its own camera: the level ended the shared one");
		}
		State.bFresh = false;
	}

	void TakeShared(UItoSharedCameraState State, AHazePlayerCharacter Human, UObject Instigator, AHazeCameraActor Camera, AActor HumanOwner, float BlendTime)
	{
		State.Taken = Camera;
		State.TakenAt = Time::GetRealTimeSeconds();
		State.Takes += 1;
		Human.DeactivateCameraByInstigator(Instigator);
		if (HumanOwner == Camera)
			return;
		FHazeCameraBlendSettings Blend;
		Blend.BlendTime = BlendTime;
		Camera.ActivateCamera(Human, Blend, Instigator);
		ItoLog::Limited("camera:take:" + Camera.Name.ToString(), 5.f, "Camera", ItoLog::PlayerName(Human) + " takes the level's shared camera "
			+ Camera.Name.ToString() + ", blend " + BlendTime + " s: the level gives it to " + ItoLog::PlayerName(Human.OtherPlayer) + " only");
	}

	// ------------------------------------------------------------------ report

	FString NameOf(AHazePlayerCharacter Player, AActor CameraOwner)
	{
		if (CameraOwner == nullptr)
			return "no camera";
		if (CameraOwner == Player)
			return "own camera";
		return CameraOwner.Name.ToString();
	}

	void NoteViewCamera(UItoSharedCameraState State, AHazePlayerCharacter Human, AActor HumanOwner)
	{
		if (State.LastHuman == Human && State.LastOwner == HumanOwner)
			return;
		State.LastHuman = Human;
		State.LastOwner = HumanOwner;
		const FString Now = ItoLog::PlayerName(Human) + " " + NameOf(Human, HumanOwner);
		State.History.Add("[" + int(Time::GetRealTimeSeconds()) + " s] " + (State.LastName.IsEmpty() ? "" : State.LastName + " -> ") + Now);
		State.LastName = Now;
		if (State.History.Num() > HistorySize)
			State.History.RemoveAt(0);
	}

	FString PriorityName(EHazeCameraPriority Priority)
	{
		if (Priority == EHazeCameraPriority::Minimum)
			return "Minimum";
		if (Priority == EHazeCameraPriority::Low)
			return "Low";
		if (Priority == EHazeCameraPriority::Medium)
			return "Medium";
		if (Priority == EHazeCameraPriority::High)
			return "High";
		if (Priority == EHazeCameraPriority::Script)
			return "Script";
		if (Priority == EHazeCameraPriority::Cutscene)
			return "Cutscene";
		return Priority == EHazeCameraPriority::Maximum ? "Maximum" : "other";
	}

	// Behind or across, by the angle between the view and where the character faces.
	FString Orientation(float Along)
	{
		if (Along > 0.7f)
			return "behind the character";
		return Along < -0.7f ? "in front of the character" : "across the character's path";
	}

	FString DescribePlayer(AHazePlayerCharacter Player)
	{
		if (Player == nullptr)
			return "none";
		UHazeCameraComponent Camera = Player.GetCurrentlyUsedCamera();
		if (Camera == nullptr)
			return ItoLog::PlayerName(Player) + " no camera";
		const FRotator View = Player.GetPlayerViewRotation();
		return ItoLog::PlayerName(Player) + " " + NameOf(Player, Camera.Owner) + ", pitch " + int(View.Pitch) + " yaw " + int(View.Yaw) + " ("
			+ Orientation(View.Vector().DotProduct(Player.ActorForwardVector)) + "), priority " + PriorityName(Player.GetActivationPriority(Camera));
	}

	FString Describe(AHazePlayerCharacter Human)
	{
		UItoSharedCameraState State = UItoSharedCameraState::Get();
		if (State == nullptr || Human == nullptr)
			return "";
		FString Changes = "";
		for (const FString& Change : State.History)
			Changes += (Changes.IsEmpty() ? "" : " | ") + Change;
		return "human " + DescribePlayer(Human) + "; companion " + DescribePlayer(Human.OtherPlayer) + "; shared camera "
			+ (State.Taken != nullptr ? "taken from the companion" : "not taken") + ", takes " + State.Takes + "; transitions " + Changes;
	}
}
