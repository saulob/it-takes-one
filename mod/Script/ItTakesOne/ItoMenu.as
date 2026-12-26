import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoControl;
import ItTakesOne.ItoText;
import ItTakesOne.ItoVehicles;
import ItTakesOne.ItoContext;
import Vino.PlayerHealth.PlayerHealthStatics;

enum EItoMenuRow
{
	Header,
	Option,
	Action,
	Info
};

enum EItoMenuAction
{
	Nothing,
	Recall,
	Switch,
	Assist,
	Report,
	Reset,
	Close
};

struct FItoMenuRow
{
	EItoMenuRow Kind = EItoMenuRow::Header;
	FString Text;
	FString Key;
	EItoMenuAction Action = EItoMenuAction::Nothing;
	FString Shortcut;
};

class UItoMenuState : UObjectTickable
{
	UItoMenuWidget Menu;
	FString OpenKey = "";
	float OpenedAt = -100.f;
	bool bOpeningHeld = false;
	float FocusReturnedAt = -100.f;
	bool bOverPause = false;
};

namespace UItoMenuState
{
	UItoMenuState Get()
	{
		return Cast<UItoMenuState>(Game::GetSingleton(UItoMenuState::StaticClass()));
	}
};

namespace ItoMenu
{
	const float ChordHold = 0.6f;
	// The stick chord leaves the left stick tilted for a moment; its direction keys must not change the first option.
	const float StickGuard = 0.5f;
	// The key that opened the menu can reach the menu widget again once it holds the focus; its release, or this long,
	// separates it from a new press.
	const float SamePress = 0.25f;
	const float OpeningPressLimit = 1.f;
	const float FocusReturnLimit = 1.f;

	bool DiscardsMenuKey(bool bOpenedByKey, bool bOpeningHeld, float SinceOpen)
	{
		if (!bOpenedByKey)
			return false;
		if (SinceOpen < SamePress)
			return true;
		return bOpeningHeld && SinceOpen < OpeningPressLimit;
	}

	// True when a key down in the open menu is still the press that opened it.
	bool IsOpeningPress(FString Key)
	{
		UItoMenuState State = UItoMenuState::Get();
		if (State == nullptr || State.OpenKey.IsEmpty() || State.OpenKey != Key)
			return false;
		return DiscardsMenuKey(true, State.bOpeningHeld, Time::GetRealTimeSeconds() - State.OpenedAt);
	}

	void KeyReleased(FString Key)
	{
		UItoMenuState State = UItoMenuState::Get();
		if (State != nullptr && State.bOpeningHeld && State.OpenKey == Key)
			State.bOpeningHeld = false;
	}

	void NoteDiscard(FString Key, FString Why)
	{
		ItoLog::Limited("menu-discard:" + Key, 2.f, "Input", Key + " ignored by the F10 menu: " + Why);
	}

	// After the menu closed the HUD takes the keyboard back at once instead of at its next periodic check.
	bool FocusReturnPending()
	{
		UItoMenuState State = UItoMenuState::Get();
		return State != nullptr && Time::GetRealTimeSeconds() - State.FocusReturnedAt < FocusReturnLimit;
	}

	void ClearFocusReturn()
	{
		UItoMenuState State = UItoMenuState::Get();
		if (State != nullptr)
			State.FocusReturnedAt = -100.f;
	}

	float OpenedAt()
	{
		UItoMenuState State = UItoMenuState::Get();
		return State != nullptr ? State.OpenedAt : -100.f;
	}

	bool IsOpen()
	{
		UItoMenuState State = UItoMenuState::Get();
		return State != nullptr && State.Menu != nullptr;
	}

	// bOverPause: opened from the game's own pause menu, which keeps the game paused under the F10 menu.
	FString Refusal(AHazePlayerCharacter Human, bool bOverPause = false)
	{
		if (!ItoSolo::IsSessionActive())
			return "not a local solo session";
		if (Human == nullptr)
			return "no controlled character";
		if (Game::IsInLoadingScreen())
			return "loading screen";
		if (Gameplay::IsGamePaused() && !bOverPause)
			return "the game is paused or another menu is open";
		if (ItoVehicles::IsCutscene(Human))
			return "a cutscene controls the player";
		if (IsPlayerDead(Human))
			return "the player is dead or respawning";
		if (ItoContext::IsCapturing())
			return "a bug report is being captured";
		return "";
	}

	// Key: the keyboard key whose press opens the menu, empty for the stick chord.
	void Open(FString Source, FString Key = "", bool bOverPause = false)
	{
		UItoMenuState State = UItoMenuState::Get();
		if (State == nullptr || State.Menu != nullptr)
			return;
		AHazePlayerCharacter Human = ItoSolo::GetHuman();
		const FString Why = Refusal(Human, bOverPause);
		if (!Why.IsEmpty())
		{
			ItoLog::Info("Menu", "F10 menu not opened by " + Source + ": " + Why);
			ItoContext::ShowToast("Mod Menu unavailable: " + Why, 2.f);
			return;
		}
		ItoLog::Info("Menu", "F10 menu opened by " + Source + " while controlling " + ItoLog::PlayerName(Human) + "; " + ItoControl::Routing() + "; " + ItoConfig::Summary());
		State.OpenKey = Key;
		State.OpenedAt = Time::GetRealTimeSeconds();
		State.bOpeningHeld = !Key.IsEmpty();
		State.bOverPause = bOverPause;
		State.Menu = Cast<UItoMenuWidget>(Widget::AddFullscreenWidget(UItoMenuWidget::StaticClass(), EHazeWidgetLayer::Menu));
		if (State.Menu == nullptr)
			ItoLog::Warning("Menu", "F10 menu widget could not be created");
	}

	bool IsOverPause()
	{
		UItoMenuState State = UItoMenuState::Get();
		return State != nullptr && State.bOverPause;
	}

	bool IsSelectable(EItoMenuRow Kind)
	{
		return Kind == EItoMenuRow::Option || Kind == EItoMenuRow::Action;
	}

	// True for the left stick's direction keys right after the menu opened.
	bool IgnoresStick(FString KeyName, float SinceOpen)
	{
		return KeyName.StartsWith("Gamepad_LeftStick_") && SinceOpen < StickGuard;
	}

	// A row keeps its place across a rebuild by its option key, or its text for actions.
	FString Identity(FItoMenuRow Row)
	{
		return Row.Key.IsEmpty() ? Row.Text : Row.Key;
	}

	int IndexOfIdentity(TArray<FItoMenuRow>& Rows, FString Wanted)
	{
		for (int Index = 0; Index < Rows.Num(); ++Index)
		{
			if (IsSelectable(Rows[Index].Kind) && ItoMenu::Identity(Rows[Index]) == Wanted)
				return Index;
		}
		return -1;
	}

	void AddRow(TArray<FItoMenuRow>& Rows, EItoMenuRow Kind, FString Text, FString Key = "", EItoMenuAction Action = EItoMenuAction::Nothing)
	{
		FItoMenuRow Row;
		Row.Kind = Kind;
		Row.Text = Text;
		Row.Key = Key;
		Row.Action = Action;
		Rows.Add(Row);
	}

	// Informational row: it names a gameplay shortcut and is never selected, hovered or activated. A shortcut the mod does not
	// read on this device leaves no row.
	void AddShortcut(TArray<FItoMenuRow>& Rows, FString Label, EItoMenuAction Action, bool bGamepad, int Slot, bool bViewSwitches)
	{
		const FString Binding = Shortcut(Action, bGamepad, Slot, bViewSwitches);
		if (Binding.IsEmpty())
			return;
		AddRow(Rows, EItoMenuRow::Info, Label, "", Action);
		Rows[Rows.Num() - 1].Shortcut = Binding;
	}

	// ACTION SHORTCUTS lists the gameplay shortcuts, GENERAL the executable rows; every other section lists the options of its category.
	void AddSection(TArray<FItoMenuRow>& Rows, TArray<FItoOption>& Options, FString Section, bool bGamepad, int Slot, bool bViewSwitches)
	{
		AddRow(Rows, EItoMenuRow::Header, Section);
		if (Section == "ACTION SHORTCUTS")
		{
			AddShortcut(Rows, "Recall Companion", EItoMenuAction::Recall, bGamepad, Slot, bViewSwitches);
			AddShortcut(Rows, "Switch Character", EItoMenuAction::Switch, bGamepad, Slot, bViewSwitches);
			AddShortcut(Rows, "Assist Puzzle", EItoMenuAction::Assist, bGamepad, Slot, bViewSwitches);
			AddRow(Rows, EItoMenuRow::Action, "Capture Bug Report", "", EItoMenuAction::Report);
			return;
		}
		if (Section == "GENERAL")
		{
			AddRow(Rows, EItoMenuRow::Action, "Reset to Defaults", "", EItoMenuAction::Reset);
			AddRow(Rows, EItoMenuRow::Action, "Close Menu", "", EItoMenuAction::Close);
			return;
		}
		for (const FItoOption& Option : Options)
		{
			if (Option.Category == Section)
				AddRow(Rows, EItoMenuRow::Option, Option.Label, Option.Key);
		}
	}

	TArray<FItoMenuRow> Layout(TArray<FItoOption>& Options, bool bGamepad, int Slot, bool bViewSwitches)
	{
		TArray<FItoMenuRow> Rows;
		AddSection(Rows, Options, "ACTION SHORTCUTS", bGamepad, Slot, bViewSwitches);
		AddSection(Rows, Options, "MOVEMENT", bGamepad, Slot, bViewSwitches);
		AddSection(Rows, Options, "PLAYER", bGamepad, Slot, bViewSwitches);
		AddSection(Rows, Options, "GENERAL", bGamepad, Slot, bViewSwitches);
		return Rows;
	}

	// The first option, so a confirm right after opening never captures a report.
	int FirstSelectable(TArray<FItoMenuRow>& Rows)
	{
		for (int Index = 0; Index < Rows.Num(); ++Index)
		{
			if (Rows[Index].Kind == EItoMenuRow::Option)
				return Index;
		}
		for (int Index = 0; Index < Rows.Num(); ++Index)
		{
			if (IsSelectable(Rows[Index].Kind))
				return Index;
		}
		return 0;
	}

	// The next row in the direction, headers and informational rows skipped, wrapping around.
	int NextSelectable(TArray<FItoMenuRow>& Rows, int Selected, int Direction)
	{
		int Next = Selected;
		for (int Step = 0; Step < Rows.Num(); ++Step)
		{
			Next = (Next + Direction + Rows.Num()) % Rows.Num();
			if (IsSelectable(Rows[Next].Kind))
				return Next;
		}
		return Selected;
	}

	FString CommandXbox(int Slot)
	{
		if (Slot == 1)
			return "LB";
		if (Slot == 2)
			return "RB";
		return Slot == 3 ? "LS" : "";
	}

	FString CommandPlayStation(int Slot)
	{
		if (Slot == 1)
			return "L1";
		if (Slot == 2)
			return "R1";
		return Slot == 3 ? "L3" : "";
	}

	// Only bindings the mod really reads. With any gamepad connected both button families are named, since the pad is not identified.
	// Assist Puzzle is a controller chord only. Slot: the companion command button, 0 off.
	FString Shortcut(EItoMenuAction Action, bool bGamepad, int Slot, bool bViewSwitches)
	{
		if (Action == EItoMenuAction::Recall)
			return bGamepad && Slot > 0 ? "F6 / " + CommandXbox(Slot) + " / " + CommandPlayStation(Slot) : "F6";
		if (Action == EItoMenuAction::Switch)
			return bGamepad && bViewSwitches ? "F7 / View / Touchpad" : "F7";
		if (Action == EItoMenuAction::Assist)
			return bGamepad && Slot > 0 ? CommandXbox(Slot) + " + View / " + CommandPlayStation(Slot) + " + Touchpad" : "";
		if (Action == EItoMenuAction::Report)
			return "F5";
		if (Action == EItoMenuAction::Close)
			return bGamepad ? "F10 / Esc / B / Circle" : "F10 / Esc";
		return "";
	}

	void Footer(bool bGamepad, TArray<FString>& Lines)
	{
		Lines.Add(bGamepad ? "Arrows / D-pad / mouse: select and change" : "Arrows / mouse: select and change");
		Lines.Add(bGamepad ? "Enter / A / Cross / click: confirm" : "Enter / click: confirm");
		Lines.Add(bGamepad ? "F10 / Esc / B / Circle: close" : "F10 / Esc: close");
		Lines.Add("");
		Lines.Add(bGamepad ? "Open: F10 or hold L3 + R3" : "Open: F10");
	}
}

// Opens the menu from both stick buttons; only the character that receives the controller listens. F10 comes through ItoHotkeys.
class UItoMenuCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::Input;
	default TickGroupOrder = 2;

	AHazePlayerCharacter Player;
	float ChordSince = -1.f;
	bool bChordUsed = false;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkActivation ShouldActivate() const
	{
		if (!ItoSolo::IsSessionActive())
			return EHazeNetworkActivation::DontActivate;
		return EHazeNetworkActivation::ActivateLocal;
	}

	UFUNCTION(BlueprintOverride)
	EHazeNetworkDeactivation ShouldDeactivate() const
	{
		if (!ItoSolo::IsSessionActive())
			return EHazeNetworkDeactivation::DeactivateLocal;
		return EHazeNetworkDeactivation::DontDeactivate;
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		if (!ItoControl::ReceivesPhysicalInput(Player))
		{
			ChordSince = -1.f;
			return;
		}
		if (!IsActioning(n"ItoMenuChordLeft") || !IsActioning(n"ItoMenuChordRight"))
		{
			ChordSince = -1.f;
			bChordUsed = false;
			return;
		}
		if (ChordSince < 0.f)
			ChordSince = Time::GetRealTimeSeconds();
		if (!bChordUsed && Time::GetRealTimeSeconds() - ChordSince >= ItoMenu::ChordHold)
		{
			bChordUsed = true;
			ItoMenu::Open("both stick buttons (controller)");
		}
	}
}

// Drawn and driven entirely here: capabilities do not tick while the game is paused. Text goes to a layer above the shapes.
class UItoMenuWidget : UItoPainter
{
	default bIsFocusable = true;
	default Visibility = ESlateVisibility::Visible;

	TArray<FItoMenuRow> Rows;
	int Selected = 0;
	bool bClosed = false;
	bool bAcceptDown = false;
	bool bBackDown = false;
	bool bReportDown = false;
	FString Notice = "";
	int ClickRow = -1;
	bool bCloseHover = false;
	bool bCloseDown = false;
	bool bOverPause = false;
	bool bGamepad = false;
	float NextPadCheck = 0.f;

	void BuildRows()
	{
		UItoConfigState Config = ItoConfig::State();
		bGamepad = ItoControl::GamepadConnected();
		Rows.Empty();
		if (Config != nullptr)
			Rows = ItoMenu::Layout(Config.Options, bGamepad, ItoControl::CommandSlot(), ItoControl::ViewSwitches());
		int Listed = 0;
		for (FItoMenuRow& Row : Rows)
		{
			Row.Shortcut = ItoMenu::Shortcut(Row.Action, bGamepad, ItoControl::CommandSlot(), ItoControl::ViewSwitches());
			if (Row.Kind == EItoMenuRow::Option)
				++Listed;
		}
		if (Config != nullptr && Listed != Config.Options.Num())
			ItoLog::Warning("Menu", "F10 menu lists " + Listed + " of " + Config.Options.Num() + " options: one has a category without a section");
		Selected = ItoMenu::FirstSelectable(Rows);
	}

	UFUNCTION(BlueprintOverride)
	void OnAdded()
	{
		BuildRows();
		SetWidgetZOrderInLayer(200);
		AddTextLayer(EHazeWidgetLayer::Menu, 201);
		if (!ItoText::HasFont())
			ItoLog::Warning("Menu", "F10 menu has no font; its shapes draw without text");
		bOverPause = ItoMenu::IsOverPause();
		Game::SetGamePaused(this, true);
		Widget::SetAllPlayerUIFocus(this);
		Widget::SetUseMouseCursor(true);
		ItoLog::Info("Menu", "input captured: game paused, UI focus and mouse cursor on the F10 menu" + (bOverPause ? " (over the pause menu)" : ""));
	}

	UFUNCTION(BlueprintOverride)
	void OnRemoved()
	{
		Restore("removed by the game");
	}

	void Restore(FString Why)
	{
		if (bClosed)
			return;
		bClosed = true;
		RemoveTextLayer();
		Game::SetGamePaused(this, false);
		Widget::ClearAllPlayerUIFocus();
		// The pause menu stays paused under its own instigator, keeps its cursor and refocuses its first entry by itself.
		if (!bOverPause)
			Widget::SetUseMouseCursor(false);
		UItoMenuState State = UItoMenuState::Get();
		if (State != nullptr && State.Menu == this)
		{
			State.Menu = nullptr;
			State.OpenKey = "";
			State.bOpeningHeld = false;
			State.bOverPause = false;
			State.FocusReturnedAt = Time::GetRealTimeSeconds();
		}
		if (bOverPause)
			ItoLog::Info("Menu", "F10 menu closed (" + Why + "); back to the pause menu, the game stays paused");
		else
			ItoLog::Info("Menu", "F10 menu closed (" + Why + "); input restored to the game, the HUD takes F5-F10 back");
	}

	void CloseMenu(FString Why)
	{
		if (bClosed)
			return;
		Restore(Why);
		Widget::RemoveFullscreenWidget(this);
	}

	UFUNCTION(BlueprintOverride)
	void Tick(FGeometry MyGeometry, float InDeltaTime)
	{
		Size = MyGeometry.GetLocalSize();
		if (bClosed)
			return;
		if (Game::IsInLoadingScreen() || !ItoSolo::IsSessionActive())
			CloseMenu("the level or session changed");
		else if (!HasAnyUserFocus())
			Widget::SetAllPlayerUIFocus(this);
		RefreshShortcuts();
	}

	// Plugging or unplugging a pad updates the shortcuts while the menu is open; checked twice a second, not per frame.
	void RefreshShortcuts()
	{
		if (Time::GetRealTimeSeconds() < NextPadCheck)
			return;
		NextPadCheck = Time::GetRealTimeSeconds() + PadCheckInterval;
		const bool bConnected = ItoControl::GamepadConnected();
		if (bConnected == bGamepad)
			return;
		FString Keep = "";
		if (Selected >= 0 && Selected < Rows.Num())
			Keep = ItoMenu::Identity(Rows[Selected]);
		BuildRows();
		const int Kept = ItoMenu::IndexOfIdentity(Rows, Keep);
		if (Kept >= 0)
			Selected = Kept;
	}

	const float PadCheckInterval = 0.5f;
	const float HeaderTop = 112.f;
	const float FooterGap = 22.f;
	const float FooterLine = 22.f;
	const float BottomMargin = 26.f;
	const float ScreenFill = 0.94f;

	TArray<FString> FooterLines() const
	{
		TArray<FString> Lines;
		ItoMenu::Footer(bGamepad, Lines);
		if (!Notice.IsEmpty())
			Lines[Lines.Num() - 2] = Notice;
		return Lines;
	}

	float BaseRowHeight(int Index) const
	{
		if (Rows[Index].Kind == EItoMenuRow::Header)
			return 40.f;
		return Rows[Index].Kind == EItoMenuRow::Info ? 30.f : 37.f;
	}

	// Panel height in layout units, from its content: title, rows, footer lines and margins.
	float BaseHeight() const
	{
		float Height = HeaderTop + FooterGap + FooterLines().Num() * FooterLine + BottomMargin;
		for (int Index = 0; Index < Rows.Num(); ++Index)
			Height += BaseRowHeight(Index);
		return Height;
	}

	// The DPI-independent unit, reduced when the content would not fit the screen's height.
	float LayoutUnit() const
	{
		return FMath::Min(ItoText::Unit(Size), Size.Y * ScreenFill / BaseHeight());
	}

	float RowHeight(int Index) const
	{
		return BaseRowHeight(Index) * LayoutUnit();
	}

	// Name, shortcut and value columns side by side at full text size; ItoText::Unit keeps it inside 4:3 screens.
	const float PanelBaseWidth = 940.f;

	float PanelWidth() const
	{
		return PanelBaseWidth * LayoutUnit();
	}

	float PanelHeight() const
	{
		return BaseHeight() * LayoutUnit();
	}

	FVector2D PanelOrigin() const
	{
		return FVector2D((Size.X - PanelWidth()) * 0.5f, (Size.Y - PanelHeight()) * 0.5f);
	}

	float RowTop(int Index) const
	{
		float Top = PanelOrigin().Y + HeaderTop * LayoutUnit();
		for (int Previous = 0; Previous < Index; ++Previous)
			Top += RowHeight(Previous);
		return Top;
	}

	// Wide enough for "Close (Default)" at 17 pt between the arrows.
	const float ValueColumn = 330.f;
	const float ValueTextOffset = 36.f;
	const float RightArrowOffset = 290.f;
	const float ShortcutGap = 24.f;
	const float ShortcutPoints = 12.f;
	const float CloseSize = 36.f;
	const float CloseInset = 16.f;

	float ValueLeft() const
	{
		return PanelOrigin().X + PanelWidth() - ValueColumn * LayoutUnit();
	}

	float ShortcutRight() const
	{
		return ValueLeft() - ShortcutGap * LayoutUnit();
	}

	// Every shortcut starts where the one of Close Menu does.
	float ShortcutLeft() const
	{
		FString Close = "";
		for (const FItoMenuRow& Row : Rows)
		{
			if (Row.Action == EItoMenuAction::Close)
				Close = Row.Shortcut;
		}
		return ShortcutRight() - ItoText::EstimateWidth(Close, ItoText::PointSize(ShortcutPoints, LayoutUnit()));
	}

	FVector2D CloseOrigin() const
	{
		const float U = LayoutUnit();
		return FVector2D(PanelOrigin().X + PanelWidth() - (CloseInset + CloseSize) * U, PanelOrigin().Y + CloseInset * U);
	}

	bool IsOnClose(FVector2D Position) const
	{
		const FVector2D Corner = CloseOrigin();
		const float Side = CloseSize * LayoutUnit();
		return Position.X >= Corner.X && Position.X < Corner.X + Side && Position.Y >= Corner.Y && Position.Y < Corner.Y + Side;
	}

	int RowAt(FVector2D Position) const
	{
		if (Position.X < PanelOrigin().X || Position.X > PanelOrigin().X + PanelWidth())
			return -1;
		for (int Index = 0; Index < Rows.Num(); ++Index)
		{
			if (ItoMenu::IsSelectable(Rows[Index].Kind) && Position.Y >= RowTop(Index) && Position.Y < RowTop(Index) + RowHeight(Index))
				return Index;
		}
		return -1;
	}

	void Box(FPaintContext& Context, float X, float Y, float Width, float Height, FLinearColor Color) const
	{
		ItoText::Box(Context, X, Y, Width, Height, Color);
	}

	void Write(FPaintContext& Context, FString Value, float X, float Y, float Points, FLinearColor Color) const
	{
		ItoText::Draw(Context, Value, FVector2D(X, Y), ItoText::PointSize(Points, LayoutUnit()), Color);
	}

	UFUNCTION(BlueprintOverride)
	void OnPaint(FPaintContext& Context) const
	{
		if (Size.X <= 0.f)
			return;
		const float U = LayoutUnit();
		const FVector2D Origin = PanelOrigin();
		const FLinearColor Accent = FLinearColor(0.85f, 0.45f, 0.06f, 1.f);
		const FLinearColor Gray = FLinearColor(0.22f, 0.23f, 0.27f, 1.f);
		Box(Context, 0.f, 0.f, Size.X, Size.Y, FLinearColor(0.f, 0.f, 0.f, 0.45f));
		Box(Context, Origin.X - 2.f * U, Origin.Y - 2.f * U, PanelWidth() + 4.f * U, PanelHeight() + 4.f * U, Accent);
		Box(Context, Origin.X, Origin.Y, PanelWidth(), PanelHeight(), FLinearColor(0.004f, 0.005f, 0.012f, 0.96f));
		for (int Index = 0; Index < Rows.Num(); ++Index)
		{
			const float Top = RowTop(Index);
			if (Rows[Index].Kind == EItoMenuRow::Header)
				Box(Context, Origin.X + 28.f * U, Top + 36.f * U, PanelWidth() - 56.f * U, 1.f * U, Gray);
			else if (Index == Selected && ItoMenu::IsSelectable(Rows[Index].Kind))
				Box(Context, Origin.X + 16.f * U, Top + 2.f * U, PanelWidth() - 32.f * U, RowHeight(Index) - 4.f * U, FLinearColor(0.85f, 0.45f, 0.06f, 0.3f));
		}
		const FVector2D Close = CloseOrigin();
		const float Side = CloseSize * U;
		FLinearColor Edge = Gray;
		FLinearColor Fill = FLinearColor(0.004f, 0.005f, 0.012f, 0.96f);
		if (bCloseHover)
		{
			Edge = Accent;
			Fill = FLinearColor(0.85f, 0.45f, 0.06f, 0.3f);
		}
		Box(Context, Close.X - 1.f * U, Close.Y - 1.f * U, Side + 2.f * U, Side + 2.f * U, Edge);
		Box(Context, Close.X, Close.Y, Side, Side, Fill);
	}

	FLinearColor CloseColor(FLinearColor Hover, FLinearColor Normal) const
	{
		if (bCloseHover)
			return Hover;
		return Normal;
	}

	void PaintText(FPaintContext& Context) const override
	{
		const float U = LayoutUnit();
		const FVector2D Origin = PanelOrigin();
		const FLinearColor Accent = FLinearColor(0.85f, 0.45f, 0.06f, 1.f);
		const FLinearColor White = FLinearColor(0.85f, 0.86f, 0.9f, 1.f);
		const FLinearColor Dim = FLinearColor(0.5f, 0.52f, 0.62f, 1.f);
		const FLinearColor Info = FLinearColor(0.66f, 0.7f, 0.8f, 1.f);
		const FLinearColor Green = FLinearColor(0.1f, 0.75f, 0.2f, 1.f);
		const FLinearColor Off = FLinearColor(0.8f, 0.35f, 0.3f, 1.f);
		Write(Context, "IT TAKES ONE", Origin.X + 28.f * U, Origin.Y + 18.f * U, 34.f, White);
		Write(Context, "MOD MENU", Origin.X + 30.f * U, Origin.Y + 70.f * U, 15.f, Accent);
		Write(Context, "X", CloseOrigin().X + 11.f * U, CloseOrigin().Y + 5.f * U, 20.f, CloseColor(White, Dim));

		for (int Index = 0; Index < Rows.Num(); ++Index)
		{
			const FItoMenuRow Row = Rows[Index];
			const float Top = RowTop(Index);
			if (Row.Kind == EItoMenuRow::Header)
			{
				Write(Context, Row.Text, Origin.X + 28.f * U, Top + 14.f * U, 13.f, Dim);
				continue;
			}
			if (Row.Kind == EItoMenuRow::Info)
			{
				Write(Context, Row.Text, Origin.X + 40.f * U, Top + 6.f * U, 15.f, Info);
				Write(Context, Row.Shortcut, ShortcutLeft(), Top + 8.f * U, ShortcutPoints, Info);
				continue;
			}
			Write(Context, Row.Text, Origin.X + 40.f * U, Top + 7.f * U, 17.f, White);
			if (!Row.Shortcut.IsEmpty())
				Write(Context, Row.Shortcut, ShortcutLeft(), Top + 10.f * U, ShortcutPoints, Dim);
			FItoOption Option;
			if (Row.Kind != EItoMenuRow::Option || !ItoConfig::Find(Row.Key, Option))
				continue;
			const int Value = ItoConfig::Get(Row.Key);
			FLinearColor ValueColor = White;
			if (Option.bToggle)
				ValueColor = Value != 0 ? Green : Off;
			Write(Context, "<", ValueLeft(), Top + 7.f * U, 17.f, Dim);
			Write(Context, ItoConfig::ValueLabel(Option, Value), ValueLeft() + ValueTextOffset * U, Top + 7.f * U, 17.f, ValueColor);
			Write(Context, ">", ValueLeft() + RightArrowOffset * U, Top + 7.f * U, 17.f, Dim);
		}

		TArray<FString> Footer = FooterLines();
		const float FooterTop = RowTop(Rows.Num()) + FooterGap * U;
		for (int Line = 0; Line < Footer.Num(); ++Line)
		{
			if (!Footer[Line].IsEmpty())
				Write(Context, Footer[Line], Origin.X + 28.f * U, FooterTop + Line * FooterLine * U, 12.f, Dim);
		}
	}

	void Move(int Direction)
	{
		Selected = ItoMenu::NextSelectable(Rows, Selected, Direction);
	}

	FString ChangeSource() const
	{
		return "F10 menu, for " + ItoLog::PlayerName(ItoSolo::GetHuman());
	}

	void Change(int Direction)
	{
		if (Selected >= 0 && Selected < Rows.Num() && Rows[Selected].Kind == EItoMenuRow::Option)
			ItoConfig::Cycle(Rows[Selected].Key, Direction, ChangeSource());
	}

	// The menu closes first, so neither it nor its pause is in the report.
	void CaptureReport(FString Device)
	{
		if (bOverPause)
		{
			Notice = "Bug report: close the pause menu first";
			ItoLog::Info("Menu", "Capture Bug Report not started: the pause menu is open under the F10 menu");
			return;
		}
		ItoContext::NoteButton("Capture Bug Report", Device);
		CloseMenu("Capture Bug Report");
		ItoContext::RequestCapture("Mod Menu (" + Device + ")");
	}

	void Activate(FString Device)
	{
		if (Selected < 0 || Selected >= Rows.Num() || !ItoMenu::IsSelectable(Rows[Selected].Kind))
			return;
		const FItoMenuRow Row = Rows[Selected];
		if (Row.Kind == EItoMenuRow::Option)
			Change(1);
		else if (Row.Action == EItoMenuAction::Reset)
		{
			ItoLog::Info("Menu", "Reset to Defaults");
			ItoConfig::ResetToDefaults(ChangeSource());
		}
		else if (Row.Action == EItoMenuAction::Report)
			CaptureReport(Device);
		else if (Row.Action == EItoMenuAction::Close)
			CloseMenu(Row.Text);
	}

	bool IsAccept(FKey Key) const
	{
		return Key == EKeys::Enter || Key == EKeys::Virtual_Accept || Key == EKeys::Gamepad_FaceButton_Bottom;
	}

	bool IsBack(FKey Key) const
	{
		return Key == EKeys::Escape || Key.ToString() == "F10" || Key == EKeys::Virtual_Back || Key == EKeys::Gamepad_FaceButton_Right || Key == EKeys::Gamepad_Special_Right;
	}

	// Every key is consumed, so nothing reaches gameplay or the pause menu underneath.
	UFUNCTION(BlueprintOverride)
	FEventReply OnKeyDown(FGeometry MyGeometry, FKeyEvent Event)
	{
		const FKey Key = Event.Key;
		const FString KeyName = Key.ToString();
		if (Event.IsRepeat() && (IsAccept(Key) || IsBack(Key) || KeyName == "F5"))
			return FEventReply::Handled();
		if (ItoMenu::IsOpeningPress(KeyName))
		{
			ItoMenu::NoteDiscard(KeyName, "the same press opened it (duplicate key down)");
			return FEventReply::Handled();
		}
		if (ItoMenu::IgnoresStick(KeyName, Time::GetRealTimeSeconds() - ItoMenu::OpenedAt()))
			return FEventReply::Handled();
		if (Key == EKeys::Up || Key == EKeys::Gamepad_DPad_Up || KeyName == "Gamepad_LeftStick_Up")
			Move(-1);
		else if (Key == EKeys::Down || Key == EKeys::Gamepad_DPad_Down || KeyName == "Gamepad_LeftStick_Down")
			Move(1);
		else if (Key == EKeys::Left || Key == EKeys::Gamepad_DPad_Left || KeyName == "Gamepad_LeftStick_Left")
			Change(-1);
		else if (Key == EKeys::Right || Key == EKeys::Gamepad_DPad_Right || KeyName == "Gamepad_LeftStick_Right")
			Change(1);
		else if (IsAccept(Key))
			bAcceptDown = true;
		else if (IsBack(Key))
			bBackDown = true;
		else if (KeyName == "F5")
			bReportDown = true;
		return FEventReply::Handled();
	}

	// Confirming and closing act on release, so the game never sees the tail of the press. A release without its press
	// belongs to the game, or the key that opened the menu would stay held there.
	UFUNCTION(BlueprintOverride)
	FEventReply OnKeyUp(FGeometry MyGeometry, FKeyEvent Event)
	{
		const FKey Key = Event.Key;
		if (IsAccept(Key) && bAcceptDown)
		{
			bAcceptDown = false;
			Activate(Key.ToString());
		}
		else if (IsBack(Key) && bBackDown)
		{
			bBackDown = false;
			CloseMenu(Key.ToString());
		}
		else if (Key.ToString() == "F5" && bReportDown)
		{
			bReportDown = false;
			CaptureReport("F5");
		}
		else
		{
			ItoMenu::KeyReleased(Key.ToString());
			return FEventReply::Unhandled();
		}
		return FEventReply::Handled();
	}

	UFUNCTION(BlueprintOverride)
	FEventReply OnAnalogValueChanged(FGeometry MyGeometry, FAnalogInputEvent Event)
	{
		return FEventReply::Handled();
	}

	FVector2D MousePosition(FGeometry MyGeometry, FPointerEvent MouseEvent) const
	{
		return MyGeometry.AbsoluteToLocal(Input::PointerEvent_GetScreenSpacePosition(MouseEvent));
	}

	UFUNCTION(BlueprintOverride)
	FEventReply OnMouseMove(FGeometry MyGeometry, FPointerEvent MouseEvent)
	{
		const FVector2D Position = MousePosition(MyGeometry, MouseEvent);
		bCloseHover = IsOnClose(Position);
		const int Row = RowAt(Position);
		if (Row >= 0)
			Selected = Row;
		return FEventReply::Handled();
	}

	UFUNCTION(BlueprintOverride)
	FEventReply OnMouseButtonDown(FGeometry MyGeometry, FPointerEvent MouseEvent)
	{
		const bool bLeft = MouseEvent.GetEffectingButton() == EKeys::LeftMouseButton;
		const FVector2D Position = MousePosition(MyGeometry, MouseEvent);
		bCloseDown = bLeft && IsOnClose(Position);
		ClickRow = bLeft ? RowAt(Position) : -1;
		return FEventReply::Handled();
	}

	UFUNCTION(BlueprintOverride)
	FEventReply OnMouseButtonUp(FGeometry MyGeometry, FPointerEvent MouseEvent)
	{
		const FVector2D Position = MousePosition(MyGeometry, MouseEvent);
		const bool bLeft = MouseEvent.GetEffectingButton() == EKeys::LeftMouseButton;
		if (bLeft && bCloseDown)
		{
			bCloseDown = false;
			if (IsOnClose(Position))
				CloseMenu("X button");
			return FEventReply::Handled();
		}
		const int Row = RowAt(Position);
		if (!bLeft || Row < 0 || Row != ClickRow)
			return FEventReply::Handled();
		ClickRow = -1;
		Selected = Row;
		if (Rows[Row].Kind == EItoMenuRow::Option && Position.X >= ValueLeft() && Position.X < ValueLeft() + 60.f * LayoutUnit())
			Change(-1);
		else
			Activate("mouse");
		return FEventReply::Handled();
	}
}
