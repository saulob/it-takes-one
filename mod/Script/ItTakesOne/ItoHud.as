import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoControl;
import ItTakesOne.ItoRecall;
import ItTakesOne.ItoContext;
import ItTakesOne.ItoPuzzle;
import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoReport;
import ItTakesOne.ItoText;
import ItTakesOne.ItoMenu;
import ItTakesOne.ItoVehicleAssist;
import ItTakesOne.ItoAuthority;
import ItTakesOne.ItoVehicles;
import Vino.PlayerHealth.PlayerHealthStatics;

class UItoHudState : UObjectTickable
{
	UItoHudWidget Hud;
	TMap<FString, float> Pressed;
};

namespace UItoHudState
{
	UItoHudState Get()
	{
		return Cast<UItoHudState>(Game::GetSingleton(UItoHudState::StaticClass()));
	}
};

// F5 report, F6 recall, F7 switch, F10 menu: the same actions whichever path delivered the key.
namespace ItoHotkeys
{
	// Both paths can see one press when the routing changes under it; the second sighting is dropped.
	const float SamePress = 0.25f;

	bool IsHotkey(FString Key)
	{
		return Key == "F5" || Key == "F6" || Key == "F7" || Key == "F10";
	}

	FString ActionOf(FString Key)
	{
		if (Key == "F5")
			return "Capture Bug Report";
		if (Key == "F6")
			return "Recall Companion";
		if (Key == "F7")
			return "Switch Character";
		if (Key == "F10")
			return "menu";
		return "";
	}

	bool Press(FString Key, FString Device, FString Path)
	{
		UItoHudState State = UItoHudState::Get();
		if (State == nullptr || !IsHotkey(Key) || !ItoSolo::IsSessionActive())
			return false;
		const float Now = Time::GetRealTimeSeconds();
		float Last = -100.f;
		if (State.Pressed.Find(Key, Last) && Now - Last < SamePress)
		{
			ItoLog::Limited("hotkey-dup:" + Key, 2.f, "Input", Key + " seen again via " + Path + " within " + int(SamePress * 1000.f) + " ms: the same press, ignored");
			return true;
		}
		State.Pressed.Add(Key, Now);
		AHazePlayerCharacter Human = ItoSolo::GetHuman();
		ItoLog::Info("Input", Key + " (" + ActionOf(Key) + ") pressed on the " + Device + " via " + Path + " while controlling " + ItoLog::PlayerName(Human) + "; "
			+ ItoControl::Routing());
		ItoContext::NoteButton(Key, Device);
		if (Key == "F5")
			ItoReport::Request(Key + " (" + Device + ")");
		else if (Key == "F6")
			ItoRecall::Request(Device, true);
		else if (Key == "F7" && Human != nullptr)
			ItoControl::RequestSwitch(Human);
		else if (Key == "F10")
			ItoMenu::Open(Key + " (" + Device + ")", Key);
		return true;
	}
}

namespace ItoHud
{
	const float RebuildInterval = 0.5f;
	const float FocusInterval = 0.5f;

	const float Points = 12.f;
	const int Width = 56;

	FString PlaceLine(FString Checkpoint, FString Section)
	{
		if (Checkpoint.IsEmpty() && Section.IsEmpty())
			return "unknown place";
		if (Checkpoint.IsEmpty() || Section.IsEmpty() || Checkpoint == Section)
			return Checkpoint.IsEmpty() ? Section : Checkpoint;
		return ItoPuzzle::Short(Checkpoint, 28) + " | " + ItoPuzzle::Short(Section, 28);
	}

	FString PuzzleName(bool bPuzzle, FString Name)
	{
		const FString Shown = bPuzzle ? Name : ItoAssist::SeparationName();
		return Shown.IsEmpty() ? "none" : ItoPuzzle::Short(Shown, Width);
	}

	// The family name alone: adapters describe themselves as "Family: details" or "Family (details)".
	FString AdapterName(FString Adapter)
	{
		FString Name = Adapter;
		for (FString Mark : AdapterMarks())
		{
			const int At = Name.Find(Mark);
			if (At > 0)
				Name = Name.Left(At);
		}
		return ItoPuzzle::Short(Name, Width);
	}

	TArray<FString> AdapterMarks()
	{
		TArray<FString> Marks;
		Marks.Add(":");
		Marks.Add(";");
		Marks.Add(" (");
		Marks.Add(",");
		return Marks;
	}

	// The step the companion is on: its co-op goal, why it holds its position, or the action it is running.
	FString Action(UItoContextState Context)
	{
		const FString Goal = ItoCoopTask::CompanionGoal();
		if (!Goal.IsEmpty())
			return Goal;
		if (ItoAssist::HasStation())
			return ItoAssist::StationReason();
		return Context != nullptr ? Context.CurrentAction : "";
	}

	UItoHudWidget Ensure()
	{
		UItoHudState State = UItoHudState::Get();
		if (State == nullptr)
			return nullptr;
		if (State.Hud == nullptr)
		{
			State.Hud = Cast<UItoHudWidget>(Widget::AddFullscreenWidget(UItoHudWidget::StaticClass(), EHazeWidgetLayer::Gameplay));
			if (State.Hud == nullptr)
				ItoLog::Warning("Hud", "debug HUD widget could not be created; F5-F10 rely on the input mappings only");
		}
		return State.Hud;
	}

	void Remove(FString Why)
	{
		UItoHudState State = UItoHudState::Get();
		if (State == nullptr || State.Hud == nullptr)
			return;
		UItoHudWidget Hud = State.Hud;
		State.Hud = nullptr;
		Hud.Retire(Why);
		Widget::RemoveFullscreenWidget(Hud);
	}

	// Hidden whenever the game shows its own screens or a cutscene owns the players.
	FString HiddenReason()
	{
		AHazePlayerCharacter Human = ItoSolo::GetHuman();
		if (!ItoSolo::IsSessionActive() || Human == nullptr)
			return "no solo session";
		if (Game::IsInLoadingScreen())
			return "loading screen";
		if (Gameplay::IsGamePaused())
			return "paused or a menu is open";
		if (ItoMenu::IsOpen())
			return "F10 menu open";
		if (ItoVehicles::IsCutscene(Human))
			return "cutscene";
		return "";
	}
}

// Debug HUD at the top left, and the keyboard's way in while a gamepad drives the human: the lobby routes the keyboard
// (controller id -1) to no character then, so Slate key events are the only path. The widget takes the keyboard user's
// focus only in that case and only for F5-F10; every other key bubbles on to the game viewport unhandled.
class UItoHudWidget : UItoPainter
{
	default bIsFocusable = true;
	default Visibility = ESlateVisibility::SelfHitTestInvisible;

	TArray<FString> Lines;
	int BuiltRevision = -1;
	float BuiltAt = -100.f;
	bool bShown = false;
	bool bEnabled = false;
	FString HiddenWhy = "";
	float PlaceChecked = -100.f;
	float FocusChecked = -100.f;
	FString FocusReport = "";
	bool bClosed = false;

	UFUNCTION(BlueprintOverride)
	void OnAdded()
	{
		SetWidgetZOrderInLayer(50);
		AddTextLayer(EHazeWidgetLayer::Gameplay, 51);
		ItoText::Resolve();
		ItoLog::Info("Hud", "debug HUD added (top left, " + (ItoConfig::IsOn(ItoConfig::DebugHud) ? "on" : "off") + "); keyboard sink for F5-F10 ready");
	}

	UFUNCTION(BlueprintOverride)
	void OnRemoved()
	{
		Retire("removed by the game");
	}

	void Retire(FString Why)
	{
		if (bClosed)
			return;
		bClosed = true;
		RemoveTextLayer();
		UItoHudState State = UItoHudState::Get();
		if (State != nullptr && State.Hud == this)
			State.Hud = nullptr;
		ItoLog::Info("Hud", "debug HUD removed (" + Why + ")");
	}

	UFUNCTION(BlueprintOverride)
	void Tick(FGeometry MyGeometry, float InDeltaTime)
	{
		Size = MyGeometry.GetLocalSize();
		if (bClosed)
			return;
		TrackPlace();
		const FString Asked = ItoContext::TakeCaptureRequest();
		if (!Asked.IsEmpty())
			ItoReport::Request(Asked, true);
		ItoReport::Tick();
		const FString Why = ItoHud::HiddenReason();
		const bool bEnable = ItoConfig::IsOn(ItoConfig::DebugHud);
		// A report's screenshot always carries the HUD and its id, whatever the option says.
		const bool bShow = (bEnable || ItoReport::IsBusy()) && Why.IsEmpty();
		if (bShow != bShown || bEnable != bEnabled)
			ItoLog::Info("Hud", "debug HUD " + (bShow ? (bEnable ? "shown" : "shown for a report") : "hidden (" + (bEnable ? Why : "Debug HUD off") + ")"));
		bShown = bShow;
		bEnabled = bEnable;
		HiddenWhy = Why;
		if (bShown && (ItoContext::Revision() != BuiltRevision || Time::GetRealTimeSeconds() - BuiltAt >= ItoHud::RebuildInterval))
			Rebuild();
		UpdateFocus(Why);
	}

	// Whether or not the HUD is drawn: a report describes the section the game is in.
	void TrackPlace()
	{
		const float Now = Time::GetRealTimeSeconds();
		if (Now - PlaceChecked < ItoHud::RebuildInterval)
			return;
		PlaceChecked = Now;
		const FItoProgress Where = ItoPuzzle::CurrentProgress();
		ItoContext::EnterSection(Where.Section);
	}

	void Rebuild()
	{
		BuiltRevision = ItoContext::Revision();
		BuiltAt = Time::GetRealTimeSeconds();
		Lines = BuildLines();
	}

	// Compact: where, who, which puzzle and who drives the companion. Everything else is in the F5 report.
	TArray<FString> BuildLines() const
	{
		TArray<FString> Result;
		AHazePlayerCharacter Human = ItoSolo::GetHuman();
		AHazePlayerCharacter Companion = ItoSolo::GetCompanion();
		const FItoProgress Where = ItoPuzzle::CurrentProgress();
		FItoPuzzle Puzzle;
		const bool bPuzzle = ItoPuzzle::Identify(Human, Puzzle) && Puzzle.Evidence != EItoPuzzleEvidence::Nearby;
		UItoContextState Context = UItoContextState::Get();
		Result.Add(ItoHud::PlaceLine(Where.Checkpoint, Where.Section));
		Result.Add("Human: " + ItoLog::PlayerName(Human) + " | Companion: " + ItoLog::PlayerName(Companion));
		Result.Add("Puzzle: " + ItoHud::PuzzleName(bPuzzle, Puzzle.Name));
		if (bPuzzle && Puzzle.Mechanism != nullptr)
			Result.Add("Mechanism: " + ItoPuzzle::Short(Puzzle.Mechanism.Name.ToString(), ItoHud::Width));
		if (bPuzzle && !Puzzle.Adapter.IsEmpty())
			Result.Add("Adapter: " + ItoHud::AdapterName(Puzzle.Adapter));
		Result.Add("Mode: " + ItoPuzzle::Short(ItoAssist::Activity(ItoContext::RidingPlatform()), 36) + " | Owner: "
			+ ItoAuthority::ModeName(ItoAuthority::PublishedMode()));
		const FString Action = ItoHud::Action(Context);
		if (!Action.IsEmpty())
			Result.Add("Action: " + ItoPuzzle::Short(Action, ItoHud::Width));
		if (Context != nullptr && !Context.CombatState.IsEmpty())
			Result.Add("Combat: " + ItoPuzzle::Short(Context.CombatState, ItoHud::Width));
		const FString Vehicle = ItoVehicleAssist::Value(ItoVehicleAssist::Vehicle);
		if (!Vehicle.IsEmpty())
			Result.Add("Vehicle: " + ItoPuzzle::Short(Vehicle, ItoHud::Width));
		if (Context != nullptr)
			ItoContext::ExpireAssistFailure();
		const FString Failure = Context != nullptr && !Context.AssistFailure.IsEmpty() ? Context.AssistFailure : ItoCoopTask::Failure();
		if (!Failure.IsEmpty())
			Result.Add("Failure: " + ItoPuzzle::Short(Failure, ItoHud::Width));
		if (Context != nullptr && !Context.LastReportId.IsEmpty())
			Result.Add("Report: " + Context.LastReportId);
		return Result;
	}

	float LineHeight() const
	{
		return 15.f * ItoText::Unit(Size);
	}

	bool ShowsMessages() const
	{
		return !ItoReport::IsBusy() && (HiddenWhy.IsEmpty() || (HiddenWhy == "cutscene" && ItoReport::HasNotice()));
	}

	const float NoticeTop = 60.f;
	const float NoticePad = 24.f;
	const float NoticeMargin = 16.f;
	// Hinted glyphs of the smallest font run wider than their advances.
	const float NoticeMinimumPad = 12.f;
	const float NoticeTitlePoints = 20.f;
	const float NoticePoints = 16.f;

	float NoticeInset(float U) const
	{
		return FMath::Max(NoticePad * U, NoticeMinimumPad);
	}

	float NoticeWidth(UItoReportState Report, float U) const
	{
		const int Body = ItoText::PointSize(NoticePoints, U);
		float Widest = ItoText::MeasureWidth(Report.NoticeTitle, ItoText::PointSize(NoticeTitlePoints, U));
		Widest = FMath::Max(Widest, ItoText::MeasureWidth(Report.NoticeText, Body));
		Widest = FMath::Max(Widest, ItoText::MeasureWidth(Report.NoticeId, Body));
		return FMath::Min(Widest + 2.f * NoticeInset(U), Size.X - 2.f * NoticeMargin * U);
	}

	// The half unit keeps a box cut to its text from wrapping it by rounding.
	void NoticeLines(FString Text, float Points, float U, TArray<FString>& Lines, UItoReportState Report) const
	{
		ItoText::Wrap(Text, ItoText::PointSize(Points, U), NoticeWidth(Report, U) - 2.f * NoticeInset(U) + 0.5f, Lines);
	}

	float NoticeStep(float Step, float Points, float U) const
	{
		return FMath::Max(Step * U, ItoText::LineHeight(ItoText::PointSize(Points, U)));
	}

	float NoticeHeight(UItoReportState Report, float U) const
	{
		TArray<FString> Title;
		TArray<FString> Body;
		NoticeLines(Report.NoticeTitle, NoticeTitlePoints, U, Title, Report);
		NoticeLines(Report.NoticeText, NoticePoints, U, Body, Report);
		NoticeLines(Report.NoticeId, NoticePoints, U, Body, Report);
		return 22.f * U + Title.Num() * NoticeStep(36.f, NoticeTitlePoints, U) + Body.Num() * NoticeStep(30.f, NoticePoints, U);
	}

	// The Mod Menu's colors, where the short messages of the mod already appear.
	void PaintNotice(FPaintContext& Context, UItoReportState Report, float U) const
	{
		const float Width = NoticeWidth(Report, U);
		const float Left = (Size.X - Width) * 0.5f;
		const float Height = NoticeHeight(Report, U);
		ItoText::Box(Context, Left - 2.f * U, (NoticeTop - 2.f) * U, Width + 4.f * U, Height + 4.f * U, FLinearColor(0.85f, 0.45f, 0.06f, 1.f));
		ItoText::Box(Context, Left, NoticeTop * U, Width, Height, FLinearColor(0.004f, 0.005f, 0.012f, 0.96f));
	}

	void PaintNoticeText(FPaintContext& Context, UItoReportState Report, float U) const
	{
		const float Left = (Size.X - NoticeWidth(Report, U)) * 0.5f + NoticeInset(U);
		float Y = (NoticeTop + 14.f) * U;
		TArray<FString> Title;
		TArray<FString> Body;
		TArray<FString> Id;
		NoticeLines(Report.NoticeTitle, NoticeTitlePoints, U, Title, Report);
		NoticeLines(Report.NoticeText, NoticePoints, U, Body, Report);
		NoticeLines(Report.NoticeId, NoticePoints, U, Id, Report);
		for (const FString& Line : Title)
		{
			ItoText::Draw(Context, Line, FVector2D(Left, Y), ItoText::PointSize(NoticeTitlePoints, U), FLinearColor(0.85f, 0.86f, 0.9f, 1.f));
			Y += NoticeStep(36.f, NoticeTitlePoints, U);
		}
		for (const FString& Line : Body)
		{
			ItoText::Draw(Context, Line, FVector2D(Left, Y), ItoText::PointSize(NoticePoints, U), FLinearColor(0.66f, 0.7f, 0.8f, 1.f));
			Y += NoticeStep(30.f, NoticePoints, U);
		}
		for (const FString& Line : Id)
		{
			ItoText::Draw(Context, Line, FVector2D(Left, Y), ItoText::PointSize(NoticePoints, U), FLinearColor(0.85f, 0.45f, 0.06f, 1.f));
			Y += NoticeStep(30.f, NoticePoints, U);
		}
	}

	UFUNCTION(BlueprintOverride)
	void OnPaint(FPaintContext& Context) const
	{
		if (Size.X <= 0.f)
			return;
		const float U = ItoText::Unit(Size);
		if (bShown && Lines.Num() > 0)
		{
			float Width = 0.f;
			for (const FString& Line : Lines)
				Width = FMath::Max(Width, ItoText::EstimateWidth(Line, ItoText::PointSize(ItoHud::Points, U)));
			ItoText::Box(Context, 10.f * U, 10.f * U, Width + 16.f * U, Lines.Num() * LineHeight() + 10.f * U, FLinearColor(0.f, 0.f, 0.f, 0.55f));
		}
		if (!ShowsMessages())
			return;
		if (ItoReport::HasNotice())
		{
			PaintNotice(Context, UItoReportState::Get(), U);
			return;
		}
		const FString Toast = ItoContext::Toast();
		if (!Toast.IsEmpty())
		{
			const float Width = ItoText::EstimateWidth(Toast, ItoText::PointSize(16.f, U)) + 32.f * U;
			ItoText::Box(Context, (Size.X - Width) * 0.5f, 60.f * U, Width, 36.f * U, FLinearColor(0.f, 0.f, 0.f, 0.7f));
		}
	}

	void PaintText(FPaintContext& Context) const override
	{
		const float U = ItoText::Unit(Size);
		if (bShown)
		{
			for (int Index = 0; Index < Lines.Num(); ++Index)
			{
				const FLinearColor Color = Index == 0 ? FLinearColor(1.f, 0.62f, 0.15f, 1.f) : FLinearColor(1.f, 1.f, 1.f, 1.f);
				ItoText::Draw(Context, Lines[Index], FVector2D(18.f * U, 14.f * U + Index * LineHeight()), ItoText::PointSize(ItoHud::Points, U), Color);
			}
		}
		if (!ShowsMessages())
			return;
		if (ItoReport::HasNotice())
		{
			PaintNoticeText(Context, UItoReportState::Get(), U);
			return;
		}
		const FString Toast = ItoContext::Toast();
		if (!Toast.IsEmpty())
		{
			const float Width = ItoText::EstimateWidth(Toast, ItoText::PointSize(16.f, U)) + 32.f * U;
			ItoText::Draw(Context, Toast, FVector2D((Size.X - Width) * 0.5f + 16.f * U, 66.f * U), ItoText::PointSize(16.f, U), FLinearColor(1.f, 1.f, 1.f, 1.f));
		}
	}

	bool KeyboardReachesHuman() const
	{
		AHazePlayerCharacter Human = ItoSolo::GetHuman();
		return Human != nullptr && Lobby::GetPlayerForInput(ItoControl::KeyboardId) == Human;
	}

	void UpdateFocus(FString HiddenBecause)
	{
		const float Now = Time::GetRealTimeSeconds();
		const bool bMenuClosed = ItoMenu::FocusReturnPending();
		if (!bMenuClosed && Now - FocusChecked < ItoHud::FocusInterval)
			return;
		FocusChecked = Now;
		UHazePlayerIdentity Keyboard = Online::GetLocalIdentityAssociatedWithInputDevice(ItoControl::KeyboardId);
		FString Report = "";
		const bool bRouted = KeyboardReachesHuman();
		// A pause menu, the F10 menu or a loading screen own the keyboard; so does the game when the keyboard drives the human.
		const bool bWanted = !bRouted && Keyboard != nullptr && (HiddenBecause.IsEmpty() || HiddenBecause == "cutscene")
			&& (HasAnyUserFocus() || Widget::IsAnyUserFocusGameViewportOrNone());
		if (bWanted && !HasKeyboardFocus() && !HasAnyUserFocus())
		{
			Widget::SetPlayerUIFocus(Keyboard, this);
			Report = "keyboard focus taken for F5-F10 (keyboard routed to " + ItoLog::PlayerName(Lobby::GetPlayerForInput(ItoControl::KeyboardId)) + ", human "
				+ ItoLog::PlayerName(ItoSolo::GetHuman()) + " on " + ItoControl::Routing() + "); focus held now " + ItoLog::YesNo(HasAnyUserFocus());
		}
		else if (bWanted)
			Report = "keyboard focus held for F5-F10";
		else
		{
			if (Keyboard != nullptr && HasAnyUserFocus() && bRouted)
				Widget::ClearPlayerUIFocus(Keyboard);
			Report = bRouted ? "keyboard routed to the human: F5-F10 read from the input mappings" : (Keyboard == nullptr ? "no identity owns the keyboard device"
				: "keyboard focus left to " + (HiddenBecause.IsEmpty() ? "another widget" : HiddenBecause));
		}
		if (bMenuClosed && (bWanted || bRouted))
		{
			ItoMenu::ClearFocusReturn();
			Report += " (back from the F10 menu)";
		}
		if (Report != FocusReport)
		{
			FocusReport = Report;
			ItoLog::Info("Input", Report);
		}
	}

	UFUNCTION(BlueprintOverride)
	FEventReply OnKeyDown(FGeometry MyGeometry, FKeyEvent Event)
	{
		const FKey Pressed = Event.Key;
		const FString Key = Pressed.ToString();
		if (!ItoHotkeys::IsHotkey(Key))
			return FEventReply::Unhandled();
		if (!Event.IsRepeat())
			ItoHotkeys::Press(Key, "keyboard (controller id " + Event.GetControllerId() + ")", "the HUD's keyboard focus");
		return FEventReply::Handled();
	}

	UFUNCTION(BlueprintOverride)
	FEventReply OnKeyUp(FGeometry MyGeometry, FKeyEvent Event)
	{
		const FKey Released = Event.Key;
		const FString Key = Released.ToString();
		if (!ItoHotkeys::IsHotkey(Key))
			return FEventReply::Unhandled();
		ItoMenu::KeyReleased(Key);
		return FEventReply::Handled();
	}
}

// Keeps the HUD present during solo gameplay; it removes itself with the session.
class UItoHudCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::Input;
	default TickGroupOrder = 3;

	AHazePlayerCharacter Player;
	bool bMenuKey = false;
	bool bReportKey = false;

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
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		if (!ItoSolo::IsSessionActive())
			ItoHud::Remove("the solo session ended");
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		ItoHud::Ensure();
		bMenuKey = ReadKey(n"ItoMenuKey", "F10", bMenuKey);
		bReportKey = ReadKey(n"ItoReportKey", "F5", bReportKey);
	}

	// The keyboard routed to the human: its keys arrive as the mod's input mappings instead of Slate key events.
	bool ReadKey(FName Action, FString Key, bool bWasDown)
	{
		const bool bDown = IsActioning(Action);
		if (bDown && !bWasDown)
			ItoHotkeys::Press(Key, "keyboard", "input mapping " + Action.ToString());
		else if (!bDown && bWasDown)
			ItoMenu::KeyReleased(Key);
		return bDown;
	}
}
