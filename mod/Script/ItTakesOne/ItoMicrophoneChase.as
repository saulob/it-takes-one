import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoChaseRestart;
import Cake.LevelSpecific.Music.LevelMechanics.Backstage.SilentRoom.MicrophoneChase.CharacterMicrophoneChaseComponent;
import Cake.LevelSpecific.Music.LevelMechanics.Backstage.SilentRoom.MicrophoneChase.MicrophoneChaseBrokenTrussComponent;
import Cake.LevelSpecific.Music.LevelMechanics.Backstage.SilentRoom.MicrophoneChase.MicrophoneChaseManager;
import Vino.Movement.Grinding.GrindStatics;
import Vino.PlayerHealth.PlayerHealthStatics;
import Vino.PlayerHealth.PlayerRespawnComponent;

class UItoMicrophoneChaseState : UObjectTickable
{
	UPROPERTY()
	UActorComponent HookSource;

	float LastStep = -100.f;
	bool bHumanDead = false;
	int Deaths = 0;
	FString Cause = "";
	FString Section = "";

	bool bHookOpen = false;
	bool bHumanHook = false;
	bool bCompanionHook = false;
	int HooksAsked = 0;
	int HooksHelped = 0;
	float HumanHookAt = -1.f;

	float OffRailSince = -1.f;
	float RailAt = -100.f;
	int RailGrapples = 0;
};

namespace UItoMicrophoneChaseState
{
	UItoMicrophoneChaseState Get()
	{
		return Cast<UItoMicrophoneChaseState>(Game::GetSingleton(UItoMicrophoneChaseState::StaticClass()));
	}
};

// The Attic microphone chase: the human's death restarts it through ItoChaseRestart, and the companion takes every grapple and rail
// the human takes. The respawn capability of the chase sheet steps this, so it lives exactly as long as the chase.
namespace ItoMicrophoneChase
{
	const float StepFresh = 0.5f;
	const float HookGrace = 0.1f;
	const float RailGrace = 0.3f;
	const float RailRetry = 1.f;
	const float RailBehind = 500.f;
	const float ElectricityReach = 10.f;

	bool IsStepping()
	{
		UItoMicrophoneChaseState State = UItoMicrophoneChaseState::Get();
		return State != nullptr && Time::GetRealTimeSeconds() - State.LastStep < StepFresh;
	}

	void StepChase(AHazePlayerCharacter Human, AMicrophoneChaseManager Manager, float DeltaTime)
	{
		if (Manager == nullptr || !ItoSolo::IsHuman(Human) || !ItoSolo::ShouldAdapt(Manager, ItoChaseRestart::MicrophoneFamily))
			return;
		UItoMicrophoneChaseState State = UItoMicrophoneChaseState::Get();
		UCharacterMicrophoneChaseComponent Chase = UCharacterMicrophoneChaseComponent::Get(Human);
		if (State == nullptr || Chase == nullptr || Chase.bMicrophoneChaseDone)
			return;
		State.LastStep = Time::GetRealTimeSeconds();
		State.Section = SectionOf(Human, Chase, Manager);
		NoteLife(State, Human, Chase);
		if (!State.bHumanDead)
		{
			WatchHooks(State, Human);
			KeepOnRail(State, Human);
		}
		ItoChaseRestart::UpdateFamily(Manager, ItoChaseRestart::MicrophoneFamily, DeltaTime);
	}

	AGrindspline RailOf(AHazePlayerCharacter Player)
	{
		UUserGrindComponent Grind = UUserGrindComponent::Get(Player);
		if (Grind == nullptr || !Grind.HasActiveGrindSpline())
			return nullptr;
		return Grind.GetActiveGrindSpline();
	}

	// On a rail, or on the grapple that leads to it.
	bool RidesRail(AHazePlayerCharacter Player)
	{
		if (!IsStepping())
			return false;
		UUserGrindComponent Grind = UUserGrindComponent::Get(Player);
		return Grind != nullptr && Grind.IsGrindingActive();
	}

	FString SectionOf(AHazePlayerCharacter Human, UCharacterMicrophoneChaseComponent Chase, AMicrophoneChaseManager Manager)
	{
		if (Chase.bQuicktimeEvent)
			return "grapple fall";
		AGrindspline Rail = RailOf(Human);
		if (Rail != nullptr)
			return "rail " + Rail.Name.ToString();
		if (Manager.bStartedApproachingDoors || Chase.Door != nullptr)
			return "closing the doors";
		return Chase.bLastGrind ? "after the last rails" : "running";
	}

	// ------------------------------------------------------------------ deaths

	FString DeathCause(bool bHookMissed, bool bElectricity, float Offset, bool bInFrontOfCamera)
	{
		if (bHookMissed)
			return "the grapple was missed";
		if (bElectricity && Offset < ElectricityReach)
			return "caught by the electricity (" + int(Offset) + " uu)";
		if (!bInFrontOfCamera)
			return "left behind by the camera";
		return "a fall or a hazard of the level";
	}

	void NoteLife(UItoMicrophoneChaseState State, AHazePlayerCharacter Human, UCharacterMicrophoneChaseComponent Chase)
	{
		const bool bDead = IsPlayerDead(Human);
		if (bDead == State.bHumanDead)
			return;
		State.bHumanDead = bDead;
		if (!bDead)
			return;
		AMicrophoneChaseElectricity Electricity = ElectricityOf(Human);
		FVector2D Screen;
		State.Deaths += 1;
		State.Cause = DeathCause(State.bHookOpen && !State.bHumanHook, Electricity != nullptr && !Chase.bQuicktimeEvent,
			Electricity != nullptr ? Electricity.CurrentElectricityOffset : 0.f, SceneView::ProjectWorldToScreenPosition(Human, Human.ActorLocation, Screen));
		State.bHookOpen = false;
		State.OffRailSince = -1.f;
		ItoLog::Info("Chase", ItoLog::PlayerName(Human) + " died in the microphone chase (" + State.Section + "): " + State.Cause);
	}

	AMicrophoneChaseElectricity ElectricityOf(AHazePlayerCharacter Player)
	{
		UMicrophoneChaseElectricityContainerComponent Container = UMicrophoneChaseElectricityContainerComponent::Get(Player);
		if (Container == nullptr)
			return nullptr;
		return Container.Electricity;
	}

	// ------------------------------------------------------------------ the two grapple falls

	// A grapple takes the fall spline away from whoever used it. The companion's own fall answers in the same slow motion; this covers a
	// human who grapples as that fall ends, when the level would kill the companion and stop the chase.
	void WatchHooks(UItoMicrophoneChaseState State, AHazePlayerCharacter Human)
	{
		UMicrophoneChaseBrokenTrussComponent Theirs = UMicrophoneChaseBrokenTrussComponent::Get(Human);
		UMicrophoneChaseBrokenTrussComponent Mine = UMicrophoneChaseBrokenTrussComponent::Get(Human.OtherPlayer);
		if (Theirs == nullptr || Mine == nullptr)
			return;
		if (State.HookSource != Theirs)
		{
			State.HookSource = Theirs;
			State.bHookOpen = false;
		}
		const float Now = Time::GetGameTimeSeconds();
		if (Theirs.SplineComp != nullptr && !State.bHookOpen)
		{
			State.bHookOpen = true;
			State.bHumanHook = false;
			State.bCompanionHook = false;
			State.HooksAsked += 1;
			return;
		}
		if (!State.bHookOpen)
			return;
		if (Theirs.SplineComp == nullptr && !State.bHumanHook)
		{
			State.bHumanHook = true;
			State.HumanHookAt = Now;
		}
		if (!State.bHumanHook)
			return;
		if (Mine.SplineComp != nullptr)
		{
			if (Now - State.HumanHookAt < HookGrace)
				return;
			State.HooksHelped += 1;
			Mine.PlayerUsedGrappleDuringBrokenTruss(Human.OtherPlayer);
		}
		State.bCompanionHook = true;
		State.bHookOpen = false;
		ItoLog::Info("Chase", "both characters grappled in the fall");
	}

	// ------------------------------------------------------------------ the rails

	// The last rails are joined by jumps; a companion that misses one is taken to the human's rail by the level's own grapple.
	void KeepOnRail(UItoMicrophoneChaseState State, AHazePlayerCharacter Human)
	{
		AHazePlayerCharacter Companion = Human.OtherPlayer;
		AGrindspline Rail = RailOf(Human);
		if (Rail == nullptr || RidesRail(Companion) || State.bHookOpen || Companion.GetActiveLevelSequenceActor() != nullptr)
		{
			State.OffRailSince = -1.f;
			return;
		}
		const float Now = Time::GetGameTimeSeconds();
		if (State.OffRailSince < 0.f)
			State.OffRailSince = Now;
		if (Now - State.OffRailSince < RailGrace || Now - State.RailAt < RailRetry)
			return;
		State.RailAt = Now;
		State.RailGrapples += 1;
		const float Along = FMath::Max(Rail.Spline.GetDistanceAlongSplineAtWorldLocation(Human.ActorLocation) - RailBehind, 0.f);
		ForceGrappleToDistanceAlongGrindSpline(Companion, Rail, Along);
		ItoLog::Info("Chase", ItoLog::PlayerName(Companion) + " grapples the human's rail " + Rail.Name.ToString() + " at " + int(Along) + " uu");
	}

	// ------------------------------------------------------------------ report

	FString LifeInChase(AHazePlayerCharacter Player)
	{
		return ItoLog::PlayerName(Player) + (IsPlayerDead(Player) ? " dead" : " alive");
	}

	FString DescribeHooks(UItoMicrophoneChaseState State)
	{
		if (State.HooksAsked == 0)
			return "not requested";
		return "requested " + State.HooksAsked + " time(s), human " + (State.bHumanHook ? "confirmed" : "not confirmed") + ", companion "
			+ (State.bCompanionHook ? "confirmed" : "not confirmed") + ", helped " + State.HooksHelped + ", rail grapples " + State.RailGrapples;
	}

	FString Describe()
	{
		UItoMicrophoneChaseState State = UItoMicrophoneChaseState::Get();
		AHazePlayerCharacter Human = ItoSolo::GetHuman();
		if (State == nullptr || Human == nullptr || State.LastStep < 0.f)
			return "";
		AMicrophoneChaseElectricity Electricity = ElectricityOf(Human);
		FHazeProgressPointRef ChapterPoint;
		FHazeProgressPointRef Point;
		FString Saved = "none";
		if (Save::GetContinueProgress(ChapterPoint, Point))
			Saved = Point.Name;
		const bool bBothDead = IsPlayerDead(Human) && IsPlayerDead(Human.OtherPlayer);
		FString Line = "chase " + (IsStepping() ? "running" : "not running") + "; section " + State.Section + "; human " + LifeInChase(Human)
			+ ", companion " + LifeInChase(Human.OtherPlayer) + "; deaths " + State.Deaths + ", last " + (State.Cause.IsEmpty() ? "none" : State.Cause);
		Line += "; grapple " + DescribeHooks(State);
		Line += "; original game over (both dead) " + (bBothDead ? "met" : "not met") + ", trigger "
			+ ItoLog::YesNo(UPlayerRespawnComponent::Get(Game::GetMay()).bManualGameOverTrigger);
		if (Electricity != nullptr)
			Line += "; electricity " + int(Electricity.CurrentElectricityOffset) + " uu behind";
		Line += "; checkpoint " + Progress::DebugGetActiveProgressPoint() + ", saved " + Saved;
		if (ItoChaseRestart::ServesChase(ItoChaseRestart::MicrophoneFamily))
			Line += "; recovery " + ItoChaseRestart::Describe() + "; held by " + ItoChaseRestart::HeldBy();
		return Line;
	}
}
