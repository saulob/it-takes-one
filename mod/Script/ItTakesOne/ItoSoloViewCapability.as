import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoVehicles;
import ItTakesOne.ItoInteractiveSequence;
import ItTakesOne.ItoSharedCamera;
import ItTakesOne.ItoAttic;

namespace ItoView
{
	const float RestoreDelay = 0.15f;
	const float RetryInterval = 0.75f;

	// Level scripts and camera volumes request at Gameplay; sequences request at Cutscene and must still win.
	EHazeViewPointPriority GameplayPriority()
	{
		return EHazeViewPointPriority::High;
	}

	// Equal priorities go to the newest request, so a later cutscene still wins over this one.
	EHazeViewPointPriority RestorePriority()
	{
		return EHazeViewPointPriority::Cutscene;
	}

	// Repeated while gameplay stays split: a later split request (vehicle sequence, fade) is countered again, never once only.
	bool ShouldRestore(bool bHumanFullscreen, bool bInCutscene, bool bLoading, float SinceRequest, float NotFullscreenTime)
	{
		return !bHumanFullscreen && !bInCutscene && !bLoading && SinceRequest >= RetryInterval && NotFullscreenTime >= RestoreDelay;
	}

	// A plane fight is framed by the pilot's view (the level asks Fullscreen for it); the human fighter keeps that framing.
	bool YieldsToFight(FString HumanSeat, FString CompanionSeat)
	{
		return HumanSeat == ItoVehicles::Fighter && CompanionSeat == ItoVehicles::Pilot;
	}

	FString PriorityName(EHazeViewPointPriority Priority)
	{
		return Priority == EHazeViewPointPriority::Cutscene ? "Cutscene" : "High";
	}

	FString Percent(float Fraction)
	{
		return "" + int(Fraction * 100.f + 0.5f) + "%";
	}
}

class UItoSoloViewCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::GamePlay;

	AHazePlayerCharacter Player;
	EHazeViewPointPriority RequestedPriority = EHazeViewPointPriority::High;
	FString LastLayout = "";
	bool bWasInCutscene = false;
	bool bYielded = false;
	bool bWatching = false;
	float RequestedAt = -100.f;
	float NotFullscreenTime = 0.f;
	AHazePlayerCharacter HiddenCompanion;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkActivation ShouldActivate() const
	{
		if (!ItoSolo::IsHuman(Player))
			return EHazeNetworkActivation::DontActivate;
		return EHazeNetworkActivation::ActivateLocal;
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkDeactivation ShouldDeactivate() const
	{
		if (!ItoSolo::IsHuman(Player))
			return EHazeNetworkDeactivation::DeactivateLocal;
		return EHazeNetworkDeactivation::DontDeactivate;
	}

	UFUNCTION(BlueprintOverride)
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		LastLayout = "";
		bYielded = false;
		bWatching = false;
		NotFullscreenTime = 0.f;
		bWasInCutscene = IsInCutscene();
		ItoSharedCamera::NewSharedView();
		Request(ItoView::GameplayPriority(), "solo human " + ItoLog::PlayerName(Player));
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		Player.ClearViewSizeOverride(this, EHazeViewPointBlendSpeed::Instant);
		ShowCompanion("solo human changed");
		ItoSharedCamera::GiveBackShared(Player, this, "solo human changed");
		ItoLog::Info("View", "fullscreen request cleared for " + ItoLog::PlayerName(Player) + " (no longer the solo human); the game's own layout applies");
	}

	// A Fullscreen request the level gives the companion (a seat, a ride camera) sits on the companion's own stack, where the
	// human's request cannot beat it; hiding the companion at the same priority does, as the game's camera volumes do.
	void HideCompanion(EHazeViewPointPriority Priority)
	{
		AHazePlayerCharacter Companion = Player.OtherPlayer;
		if (Companion == nullptr)
			return;
		HiddenCompanion = Companion;
		Companion.ClearViewSizeOverride(this, EHazeViewPointBlendSpeed::Instant);
		Companion.ApplyViewSizeOverride(this, EHazeViewPointSize::Hide, EHazeViewPointBlendSpeed::Instant, Priority);
		ItoLog::Limited("view:hide", 10.f, "View", "the companion " + ItoLog::PlayerName(Companion) + " had the fullscreen during gameplay; its view is hidden at "
			+ ItoView::PriorityName(Priority));
	}

	// Only the companion moves and the level frames it: the human sees what it does.
	bool WatchCompanion(bool bInCutscene)
	{
		const bool bWatch = !bInCutscene && ItoAttic::WatchesCompanion();
		if (bWatch == bWatching)
			return bWatch;
		bWatching = bWatch;
		ShowCompanion(bWatch ? "the companion's part begins" : "the companion's part ended");
		if (!bWatch)
		{
			Request(ItoView::GameplayPriority(), "the companion's part ended");
			return false;
		}
		HiddenCompanion = Player.OtherPlayer;
		Player.ClearViewSizeOverride(this, EHazeViewPointBlendSpeed::Instant);
		HiddenCompanion.ApplyViewSizeOverride(this, EHazeViewPointSize::Fullscreen, EHazeViewPointBlendSpeed::Instant, ItoView::GameplayPriority());
		ItoLog::Info("View", "the screen shows the companion " + ItoLog::PlayerName(HiddenCompanion) + ": only its part moves now");
		return true;
	}

	void ShowCompanion(FString Why)
	{
		if (HiddenCompanion == nullptr)
			return;
		HiddenCompanion.ClearViewSizeOverride(this, EHazeViewPointBlendSpeed::Instant);
		ItoLog::Info("View", "companion view request cleared: " + Why);
		HiddenCompanion = nullptr;
	}

	void Request(EHazeViewPointPriority Priority, FString Reason)
	{
		RequestedPriority = Priority;
		RequestedAt = Time::GetRealTimeSeconds();
		Player.ClearViewSizeOverride(this, EHazeViewPointBlendSpeed::Instant);
		Player.ApplyViewSizeOverride(this, EHazeViewPointSize::Fullscreen, EHazeViewPointBlendSpeed::Instant, Priority);
		ItoLog::Limited("view:request:" + ItoView::PriorityName(Priority), 10.f, "View", "requested Fullscreen at " + ItoView::PriorityName(Priority) + " for "
			+ ItoLog::PlayerName(Player) + ": " + Reason);
	}

	// A level sequence that plays while the players still drive a vehicle (a flight's scenery or camera track) is gameplay.
	bool IsInCutscene() const
	{
		AHazePlayerCharacter Other = Player.OtherPlayer;
		if (ItoInteractiveSequence::IsPlayable(Player) && ItoInteractiveSequence::IsPlayable(Other))
			return ItoInteractiveSequence::FramesBoth();
		if (ItoInteractiveSequence::LeavesFree(Player))
			return false;
		if (Player.bIsControlledByCutscene || (Other != nullptr && Other.bIsControlledByCutscene))
			return true;
		const bool bSequence = Player.GetActiveLevelSequenceActor() != nullptr || (Other != nullptr && Other.GetActiveLevelSequenceActor() != nullptr);
		return bSequence && !ItoVehicles::IsSeated(Player);
	}

	bool IsHumanFullscreen() const
	{
		return SceneView::IsFullScreen() && SceneView::GetFullScreenPlayer() == Player;
	}

	FString CurrentLayout() const
	{
		if (IsHumanFullscreen())
			return "human fullscreen";
		if (SceneView::IsFullScreen())
			return "companion fullscreen";
		return "split";
	}

	// The stack itself is not readable from script; the cause follows from which side lost.
	FString Cause(FString Shown) const
	{
		if (Shown == "human fullscreen")
			return "the request is on top";
		if (Shown == "companion fullscreen")
			return "the companion has a Fullscreen request at " + ItoView::PriorityName(RequestedPriority) + " or above (sequence, event or level script)";
		return "the human's view has a non-Fullscreen request above " + ItoView::PriorityName(RequestedPriority) + " (sequence view-size track, fade or debug override)";
	}

	void ReportLayout(bool bInCutscene)
	{
		const FString Shown = CurrentLayout();
		if (Shown == LastLayout)
			return;
		LastLayout = Shown;
		AHazePlayerCharacter Companion = Player.OtherPlayer;
		ItoLog::Info("View", Shown + " (" + (bInCutscene ? "cutscene" : "gameplay") + "): " + ItoLog::PlayerName(Player) + " "
			+ ItoView::Percent(SceneView::GetPlayerViewSizePercentage(Player)) + ", companion "
			+ ItoView::Percent(Companion != nullptr ? SceneView::GetPlayerViewSizePercentage(Companion) : 0.f)
			+ ", requested Fullscreen at " + ItoView::PriorityName(RequestedPriority) + "; " + Cause(Shown));
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		const bool bInCutscene = IsInCutscene();
		if (bInCutscene != bWasInCutscene)
		{
			bWasInCutscene = bInCutscene;
			ItoLog::Info("View", bInCutscene ? "cutscene started: sequence view requests take over" : "back to gameplay: fullscreen expected for " + ItoLog::PlayerName(Player));
			if (bInCutscene && RequestedPriority != ItoView::GameplayPriority())
				Request(ItoView::GameplayPriority(), "cutscene started, restore request lowered");
			if (bInCutscene)
				ShowCompanion("cutscene started");
			NotFullscreenTime = 0.f;
		}
		ReportLayout(bInCutscene);
		ItoSharedCamera::Update(Player, this);

		if (WatchCompanion(bInCutscene))
			return;

		AActor Vehicle;
		const bool bYield = ItoView::YieldsToFight(ItoVehicles::Seat(Player, Vehicle), ItoVehicles::Seat(Player.OtherPlayer, Vehicle));
		if (bYield != bYielded)
		{
			bYielded = bYield;
			if (bYield)
			{
				Player.ClearViewSizeOverride(this, EHazeViewPointBlendSpeed::Instant);
				ShowCompanion("plane fight framing");
				ItoLog::Info("View", ItoLog::PlayerName(Player) + " fights on the plane: the pilot's fight framing keeps the screen");
			}
			else
				Request(ItoView::GameplayPriority(), "the plane fight ended");
		}
		if (bYield)
			return;

		const bool bHumanFullscreen = IsHumanFullscreen();
		NotFullscreenTime = bHumanFullscreen || bInCutscene || Game::IsInLoadingScreen() ? 0.f : NotFullscreenTime + DeltaTime;
		if (ItoView::ShouldRestore(bHumanFullscreen, bInCutscene, Game::IsInLoadingScreen(), Time::GetRealTimeSeconds() - RequestedAt, NotFullscreenTime))
		{
			const FString Layout = CurrentLayout();
			Request(ItoView::RestorePriority(), Layout + " for " + NotFullscreenTime + " s of gameplay (" + ItoVehicles::Describe(Player) + "); "
				+ Cause(Layout));
			if (Layout == "companion fullscreen")
				HideCompanion(ItoView::RestorePriority());
		}
	}
}
