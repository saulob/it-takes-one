import ItTakesOne.ItoBuildConfig;
import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoChaseRestart;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoRecall;
import ItTakesOne.ItoContext;
import ItTakesOne.ItoPuzzle;
import ItTakesOne.ItoVehicles;
import ItTakesOne.ItoGardenPlant;
import ItTakesOne.ItoSnowGlobe;
import ItTakesOne.ItoGravity;
import ItTakesOne.ItoInteractiveSequence;
import ItTakesOne.ItoGravityBoots;
import ItTakesOne.ItoHopscotch;
import ItTakesOne.ItoStation;
import ItTakesOne.ItoAttic;
import Cake.LevelSpecific.Music.MusicalFlying.MusicalFlyingComponent;
import Cake.LevelSpecific.Clockwork.TimeControlMechanic.TimeControlComponent;
import Vino.Interactions.DoubleInteractionActor;
import Vino.PlayerHealth.PlayerHealthStatics;

class UItoControlState : UObjectTickable
{
	bool bSwitchPending = false;
	EHazePlayer SwitchFrom = EHazePlayer::MAX;
	EHazePlayer SwitchTo = EHazePlayer::MAX;
	int SwitchAttempt = 0;
	float SwitchRequested = -100.f;
	float LastSwitch = -100.f;
	int Switches = 0;
	int CodyMod = 0;
	int CodyNative = 0;
	int MayMod = 0;
	int MayNative = 0;
	float CodyInput = -100.f;
	float MayInput = -100.f;
	int Down = 0;
	int ModSeen = 0;
	int NativeSeen = 0;
	TArray<float> PressedAt;
	bool bMappingsReported = false;
	int MissingMappings = 0;
	float HumanSince = -1.f;
	bool bAnyButton = false;
	bool bSilenceReported = false;
	bool bViewLatched = false;
	int StaleMask = 0;
	float ControllerSearched = -100.f;
	int CodyKey = 0;
	int MayKey = 0;
};

namespace UItoControlState
{
	UItoControlState Get()
	{
		return Cast<UItoControlState>(Game::GetSingleton(UItoControlState::StaticClass()));
	}
};

namespace ItoControl
{
	const float SwitchCooldown = 0.3f;
		const float ControllerSearchInterval = 1.f;
	// Hazelight numbers the keyboard as controller -1; NoController means no device was found.
	const int KeyboardId = -1;
	const int NoController = -2;
	const float VerifyWindow = 2.f;
	const float FailureEvidenceDelay = 0.15f;
	const float CommandHoldTime = 1.f;
	const float ValveTurnRate = 6.f;
	const float SilenceReport = 120.f;

	const int ButtonView = 0;
	const int ButtonUp = 1;
	const int ButtonDown = 2;
	const int ButtonLeft = 3;
	const int ButtonRight = 4;
	const int ButtonCommand = 5;
	const int ButtonGravity = 6;
	const int ButtonCount = 7;

	float Now()
	{
		return Time::GetRealTimeSeconds();
	}

	int Bit(int Button)
	{
		return 1 << Button;
	}

	bool Has(int Mask, int Button)
	{
		return (Mask & Bit(Button)) != 0;
	}

	EHazePlayer CharacterOf(AHazePlayerCharacter Player)
	{
		return Player.IsMay() ? EHazePlayer::May : EHazePlayer::Cody;
	}

	AHazePlayerCharacter PlayerOf(EHazePlayer Character)
	{
		if (Character == EHazePlayer::May)
			return Game::GetMay();
		if (Character == EHazePlayer::Cody)
			return Game::GetCody();
		return nullptr;
	}

	FString CommandKeyName()
	{
		const int Key = CVar_ItoCompanionCommandKey.GetInt();
		if (Key == 2)
			return "RB";
		if (Key == 3)
			return "left stick click";
		return "LB";
	}

	// 0 off, 1 left bumper, 2 right bumper, 3 left stick click.
	int CommandSlot()
	{
		return CVar_ItoCompanionCommandKey.GetInt();
	}

	bool ViewSwitches()
	{
		return CVar_ItoSwitchCharacter.GetInt() != 0;
	}

	FString ButtonName(int Button)
	{
		if (Button == ButtonView)
			return "View";
		if (Button == ButtonUp)
			return "D-pad up";
		if (Button == ButtonDown)
			return "D-pad down";
		if (Button == ButtonLeft)
			return "D-pad left";
		if (Button == ButtonRight)
			return "D-pad right";
		if (Button == ButtonGravity)
			return "RT";
		return CommandKeyName();
	}

	// The companion command has no controller mapping of its own: LB is the game's action and F6 is a key.
	// Nuts/Config/Windows/WindowsInput.ini, which only the prepared install's ItTakesOne_100_P.pak carries, maps these actions. The engine
	// builds its action mappings from the config hierarchy before any player exists; mappings added later never reach Haze.
	bool ModAction(int Button, FName& OutAction)
	{
		if (Button == ButtonView)
			OutAction = n"ItoView";
		else if (Button == ButtonUp)
			OutAction = n"ItoDPadUp";
		else if (Button == ButtonDown)
			OutAction = n"ItoDPadDown";
		else if (Button == ButtonLeft)
			OutAction = n"ItoDPadLeft";
		else if (Button == ButtonRight)
			OutAction = n"ItoDPadRight";
		else
			return false;
		return true;
	}

	// The keyboard keys have their own actions, so the log can name the device behind a press.
	bool KeyAction(int Button, FName& OutAction)
	{
		if (Button == ButtonView)
			OutAction = n"ItoViewKey";
		else if (Button == ButtonUp)
			OutAction = n"ItoDPadUpKey";
		else if (Button == ButtonDown)
			OutAction = n"ItoDPadDownKey";
		else if (Button == ButtonLeft)
			OutAction = n"ItoDPadLeftKey";
		else if (Button == ButtonRight)
			OutAction = n"ItoDPadRightKey";
		else if (Button == ButtonCommand)
			OutAction = n"ItoRecallKey";
		else
			return false;
		return true;
	}

	// The game's DefaultInput.ini already maps these keys to an action; View and D-pad up/left/right have none.
	bool NativeAction(int Button, FName& OutAction)
	{
		if (Button == ButtonDown)
			OutAction = ActionNames::MovementStrafeTurnAround;
		else if (Button == ButtonGravity)
			OutAction = ActionNames::PrimaryLevelAbility;
		else if (Button != ButtonCommand || CVar_ItoCompanionCommandKey.GetInt() <= 0)
			return false;
		else if (CVar_ItoCompanionCommandKey.GetInt() == 2)
			OutAction = ActionNames::MusicFlyingTightTurnRight;
		else if (CVar_ItoCompanionCommandKey.GetInt() == 3)
			OutAction = ActionNames::MovementSprintToggle;
		else
			OutAction = ActionNames::MusicFlyingTightTurnLeft;
		return true;
	}

	FString NativeActionNames()
	{
		FString Names = "MovementStrafeTurnAround (D-pad down)";
		FName Action;
		if (NativeAction(ButtonCommand, Action))
			Names += ", " + Action.ToString() + " (" + CommandKeyName() + ")";
		return Names;
	}

	// The mappings the engine actually loaded, keyed by the action names the mod reads.
	FString MappingReport(int& OutMissing)
	{
		OutMissing = 0;
		UInputSettings Settings = UInputSettings::GetInputSettings();
		FString Report = "";
		TArray<FName> Actions;
		FName Action;
		for (int Button = 0; Button < ButtonCount; ++Button)
		{
			if (ModAction(Button, Action))
				Actions.Add(Action);
			if (KeyAction(Button, Action))
				Actions.Add(Action);
		}
		Actions.Add(n"ItoMenuKey");
		Actions.Add(n"ItoReportKey");
		Actions.Add(n"ItoMenuChordLeft");
		Actions.Add(n"ItoMenuChordRight");
		for (FName Name : Actions)
		{
			TArray<FInputActionKeyMapping> Mappings;
			if (Settings != nullptr)
				Settings.GetActionMappingByName(Name, Mappings);
			FString Keys = "";
			for (const FInputActionKeyMapping& Mapping : Mappings)
				Keys += (Keys.IsEmpty() ? "" : "/") + Mapping.Key.ToString();
			if (Keys.IsEmpty())
			{
				OutMissing += 1;
				Keys = "MISSING";
			}
			Report += (Report.IsEmpty() ? "" : ", ") + Name.ToString() + "=" + Keys;
		}
		return Report;
	}

	int GamepadIdOf(UHazePlayerIdentity Human)
	{
		for (int ControllerId = 0; ControllerId <= 7; ++ControllerId)
		{
			if (Human.TakesInputFromControllerId(ControllerId))
				return ControllerId;
		}
		return NoController;
	}

	// Whether the game has a gamepad assigned to the human, not which device spoke last: the mouse changes nothing.
	bool GamepadConnected()
	{
		UHazePlayerIdentity Human = ItoLobby::FindHumanForGameplay(Lobby::GetLobby());
		return Human != nullptr && GamepadIdOf(Human) != NoController;
	}

	// The device the human joined with; the companion identity sits on an unused id, so only this one is physical.
	int PhysicalControllerId()
	{
		UItoSoloState State = UItoSoloState::Get();
		UItoControlState Control = UItoControlState::Get();
		if (State == nullptr || Control == nullptr)
			return NoController;
		if (State.PhysicalControllerId != NoController)
			return State.PhysicalControllerId;
		if (Now() - Control.ControllerSearched < ControllerSearchInterval)
			return NoController;
		Control.ControllerSearched = Now();
		UHazePlayerIdentity Human = ItoLobby::FindHumanForGameplay(Lobby::GetLobby());
		if (Human == nullptr)
			return NoController;
		const int PadId = GamepadIdOf(Human);
		if (PadId != NoController)
		{
			State.PhysicalControllerId = PadId;
			return PadId;
		}
		if (!Human.TakesInputFromControllerId(KeyboardId))
			return NoController;
		State.PhysicalControllerId = KeyboardId;
		return KeyboardId;
	}

	AHazePlayerCharacter RoutedPlayer()
	{
		const int ControllerId = PhysicalControllerId();
		return ControllerId != NoController ? Lobby::GetPlayerForInput(ControllerId) : nullptr;
	}

	FString ControllerReport()
	{
		const int ControllerId = PhysicalControllerId();
		if (ControllerId == NoController)
			return "no input device found for the human";
		return (ControllerId == KeyboardId ? "keyboard" : "gamepad " + ControllerId) + " reaches the controlled character "
			+ ItoLog::YesNo(RoutedPlayer() != nullptr && RoutedPlayer() == ItoSolo::GetHuman());
	}

	FString Routing()
	{
		return "controller " + PhysicalControllerId() + " routed to " + ItoLog::PlayerName(RoutedPlayer());
	}

	void PublishActions(AHazePlayerCharacter Player, int ModMask, int NativeMask, int KeyMask, bool bGameplay)
	{
		UItoControlState State = UItoControlState::Get();
		if (State == nullptr)
			return;
		if (Player.IsMay())
			State.MayKey = KeyMask;
		else
			State.CodyKey = KeyMask;
		if (Player.IsMay())
		{
			State.MayMod = ModMask;
			State.MayNative = NativeMask;
			if (bGameplay)
				State.MayInput = Now();
		}
		else
		{
			State.CodyMod = ModMask;
			State.CodyNative = NativeMask;
			if (bGameplay)
				State.CodyInput = Now();
		}
	}

	float InputSeen(UItoControlState State, EHazePlayer Character)
	{
		return Character == EHazePlayer::May ? State.MayInput : State.CodyInput;
	}

	// The device belongs to the routing, not to a character: the one the game routes it to is the only source of its buttons.
	// A character that lost the routing keeps its last IsActioning values and never reports a release.
	AHazePlayerCharacter InputSource(AHazePlayerCharacter Controlled)
	{
		AHazePlayerCharacter Routed = RoutedPlayer();
		return Routed != nullptr ? Routed : Controlled;
	}

	bool ReceivesPhysicalInput(AHazePlayerCharacter Player)
	{
		AHazePlayerCharacter Routed = RoutedPlayer();
		return Routed == nullptr || Routed == Player;
	}

	int ModMaskOf(UItoControlState State, EHazePlayer Character)
	{
		return Character == EHazePlayer::May ? State.MayMod : State.CodyMod;
	}

	int NativeMaskOf(UItoControlState State, EHazePlayer Character)
	{
		return Character == EHazePlayer::May ? State.MayNative : State.CodyNative;
	}

	bool OriginalActionInUse(AHazePlayerCharacter Player, int Button)
	{
		if (Button != ButtonCommand)
			return false;
		UMusicalFlyingComponent Flying = UMusicalFlyingComponent::Get(Player);
		return Flying != nullptr && Flying.bFlyingValid;
	}

	// RT stays the original action while May holds or rides something (the pinball spring launch, levers, seats).
	bool GravityTakesRT(AHazePlayerCharacter May)
	{
		return ItoGravity::HasBoots(May) && May.GetAttachParentActor() == nullptr && !May.bIsControlledByCutscene;
	}

	// D-pad up toggles the companion May's boots instead of reaching the D-pad remote, unless a mechanism is under remote control.
	bool GravityTakesDPadUp(AHazePlayerCharacter Companion)
	{
		return ItoGravity::HasBoots(Companion) && ItoSolo::IsCompanion(Companion) && !ItoAssist::HasRemoteTarget();
	}

	FString ActionReceivers(UItoControlState State, int Button)
	{
		FString Names = "";
		if (Has(State.CodyMod | State.CodyNative, Button))
			Names = "Cody";
		if (Has(State.MayMod | State.MayNative, Button))
			Names += (Names.IsEmpty() ? "" : "+") + "May";
		return Names.IsEmpty() ? "none" : Names;
	}

	FString SourceName(int Button, int Mod, int Native)
	{
		FName Action;
		FString Sources = "";
		if (Has(Mod, Button) && ModAction(Button, Action))
			Sources = "mod action " + Action.ToString() + " (prepared input config)";
		if (Has(Native, Button) && NativeAction(Button, Action))
			Sources += (Sources.IsEmpty() ? "" : " + ") + "game action " + Action.ToString();
		return Sources;
	}

	FVector2D PadOf(int Mask)
	{
		FVector2D Pad = FVector2D::ZeroVector;
		if (Has(Mask, ButtonRight))
			Pad.X += 1.f;
		if (Has(Mask, ButtonLeft))
			Pad.X -= 1.f;
		if (Has(Mask, ButtonUp))
			Pad.Y += 1.f;
		if (Has(Mask, ButtonDown))
			Pad.Y -= 1.f;
		return Pad;
	}

	FString DirectionName(FVector2D Pad)
	{
		FString Name = "";
		if (Pad.Y > 0.5f)
			Name += "up";
		if (Pad.Y < -0.5f)
			Name += "down";
		if (Pad.X > 0.5f)
			Name += (Name.IsEmpty() ? "" : "+") + "right";
		if (Pad.X < -0.5f)
			Name += (Name.IsEmpty() ? "" : "+") + "left";
		return Name.IsEmpty() ? "released" : Name;
	}

	// Each source is reported the first time it delivers a button, so the log separates a dead input path from a dead feature.
	void ReportButtons(UItoControlState State, AHazePlayerCharacter Human, AHazePlayerCharacter Source, int Mod, int Native)
	{
		while (State.PressedAt.Num() < ButtonCount)
			State.PressedAt.Add(-1.f);
		const int Combined = Mod | Native;
		for (int Button = 0; Button < ButtonCount; ++Button)
		{
			const bool bNow = Has(Combined, Button);
			if (bNow == Has(State.Down, Button))
				continue;
			if (!bNow)
			{
				ItoLog::Info("Input", ButtonName(Button) + " released after " + int((Now() - State.PressedAt[Button]) * 1000.f) + " ms, read from " + ItoLog::PlayerName(Source));
				State.PressedAt[Button] = -1.f;
				continue;
			}
			State.bAnyButton = true;
			State.PressedAt[Button] = Now();
			const int KeyMask = Source.IsMay() ? State.MayKey : State.CodyKey;
			ItoContext::NoteButton(ButtonName(Button), Has(KeyMask, Button) ? "keyboard" : "controller");
			ItoLog::Info("Input", ButtonName(Button) + " pressed on the " + (Has(KeyMask, Button) ? "keyboard" : "controller") + " while controlling " + ItoLog::PlayerName(Human) + ": " + SourceName(Button, Mod, Native) + " read from "
				+ ItoLog::PlayerName(Source) + "; companion task: " + ItoAssist::Describe());
			if (Has(Mod, Button) && !Has(State.ModSeen, Button))
				ItoLog::Info("Input", "first " + ButtonName(Button) + " read from the mod's input mapping");
			if (Has(Native, Button) && !Has(State.NativeSeen, Button))
				ItoLog::Info("Input", "first " + ButtonName(Button) + " read from the game's own action");
			State.ModSeen = State.ModSeen | (Mod & Bit(Button));
			State.NativeSeen = State.NativeSeen | (Native & Bit(Button));
		}

		const EHazePlayer Other = CharacterOf(Source.OtherPlayer);
		const int Stale = (ModMaskOf(State, Other) | NativeMaskOf(State, Other)) & ~(Mod | Native);
		if (Stale != State.StaleMask)
		{
			State.StaleMask = Stale;
			if (Stale != 0)
				ItoLog::Info("Input", "held state reported by " + ItoLog::PlayerName(Source.OtherPlayer) + " ignored: " + ButtonNames(Stale) + " not reported by "
					+ ItoLog::PlayerName(Source) + ", which receives the device; " + Routing());
		}
		State.Down = Combined;
	}

	FString ButtonNames(int Mask)
	{
		FString Names = "";
		for (int Button = 0; Button < ButtonCount; ++Button)
		{
			if (Has(Mask, Button))
				Names += (Names.IsEmpty() ? "" : ", ") + ButtonName(Button);
		}
		return Names;
	}

	// "keyboard" or "controller", from the input device the human's character reports.
	FString DeviceName(AHazePlayerCharacter Human)
	{
		UHazeInputComponent Input = UHazeInputComponent::Get(Human);
		if (Input != nullptr && Input.GetControllerType() == EHazePlayerControllerType::Keyboard)
			return "keyboard";
		return "controller";
	}

	void ReportSilence(UItoControlState State)
	{
		if (State.bAnyButton || State.bSilenceReported || State.HumanSince < 0.f || Now() - State.HumanSince < SilenceReport)
			return;
		State.bSilenceReported = true;
		ItoLog::Warning("Input", "no View, D-pad or " + CommandKeyName() + " press received in " + int(SilenceReport) + " s; " + ControllerReport() + "; " + Routing()
			+ "; mod mappings missing: " + State.MissingMappings);
	}

	FString SwitchRefusal(AHazePlayerCharacter From)
	{
		AHazePlayerCharacter To = From.OtherPlayer;
		if (ItoContext::CarriedByPlatform(To))
			return "the companion is seated on the crossing platform";
		UItoControlState State = UItoControlState::Get();
		if (To == nullptr)
			return "the other character is not spawned";
		if (State == nullptr)
			return "no control state";
		if (!From.HasControl())
			return "this machine has no control of " + ItoLog::PlayerName(From);
		if (State.bSwitchPending)
			return "the previous switch is still being verified";
		if (Now() - State.LastSwitch < SwitchCooldown)
			return "pressed again within " + SwitchCooldown + " s";
		if (Game::IsInLoadingScreen())
			return "loading screen";
		if (Gameplay::IsGamePaused())
			return "the game is paused";
		const bool bPlayable = ItoInteractiveSequence::IsPlayable(From) && ItoInteractiveSequence::IsPlayable(To);
		if (!bPlayable && (From.bIsControlledByCutscene || To.bIsControlledByCutscene || From.GetActiveLevelSequenceActor() != nullptr || To.GetActiveLevelSequenceActor() != nullptr))
			return "a cutscene controls the players";
		if (IsPlayerDead(From) || IsPlayerDead(To) || ItoChaseRestart::Pending())
			return "a character is dead or respawning";
		if (ItoAssist::CurrentFamily().StartsWith("Hose") && ItoAssist::IsBusy() && ItoAssist::Describe().Contains("(completing"))
			return "the human is in the middle of a hose launch";
		return ItoAttic::SwitchRefusal(From);
	}

	void Commit(UItoControlState State, EHazePlayer Character, FString Evidence)
	{
		UItoSoloState Solo = UItoSoloState::Get();
		if (Solo == nullptr)
			return;
		Solo.ControlledCharacter = Character;
		AHazePlayerCharacter Controlled = PlayerOf(Character);
		ItoLog::Info("Control", "now controlling " + ItoLog::PlayerName(Controlled) + ", companion " + ItoLog::PlayerName(Controlled != nullptr ? Controlled.OtherPlayer : nullptr)
			+ " (" + Evidence + "); fullscreen view, companion role and assists follow the controlled character; " + Routing());
	}

	// The companion does its part of the puzzle in context now; the family adapters answer within half a second.
	void RequestAssistPuzzle(AHazePlayerCharacter Human, FString Source)
	{
		FItoPuzzle Puzzle;
		const bool bKnown = Human != nullptr && ItoPuzzle::Identify(Human, Puzzle);
		const FString Name = bKnown ? Puzzle.Name + " (" + ItoPuzzle::EvidenceName(Puzzle.Evidence) + ")" : "no identified puzzle";
		ItoLog::Info("Assist", "Assist Puzzle requested by " + Source + " while controlling " + ItoLog::PlayerName(Human) + ": puzzle " + Name
			+ (bKnown ? ", " + Puzzle.Reason + ", adapter " + Puzzle.Adapter : "") + "; companion task " + ItoAssist::Describe());
		ItoAssist::RequestAssist(Source, Name);
	}

	// DebugControllerSwapCapability.SwapController, minus its debug menu: the native console command moves the controller.
	void RequestSwitch(AHazePlayerCharacter From)
	{
		UItoControlState State = UItoControlState::Get();
		const FString Refusal = SwitchRefusal(From);
		ItoLog::Info("Control", "switch requested by " + DeviceName(From) + " while controlling " + ItoLog::PlayerName(From) + "; " + Routing() + "; View held on "
			+ ActionReceivers(State, ButtonView) + "; companion task: " + ItoAssist::Describe() + " (owner " + ItoAssist::OwnerName() + ")");
		if (!Refusal.IsEmpty())
		{
			ItoLog::Warning("Control", "switch refused: " + Refusal);
			return;
		}
		State.bSwitchPending = true;
		State.SwitchFrom = CharacterOf(From);
		State.SwitchTo = CharacterOf(From.OtherPlayer);
		State.SwitchAttempt = 1;
		State.SwitchRequested = Now();
		State.LastSwitch = State.SwitchRequested;
		State.bViewLatched = true;
		KeepTimeControl(From);
		ItoStation::LeaveBehind(From);
		System::ExecuteConsoleCommand("Haze.SwapControllers");
		ItoLog::Info("Control", "switch " + ItoLog::PlayerName(From) + " -> " + ItoLog::PlayerName(From.OtherPlayer) + " sent through Haze.SwapControllers; " + Routing());
		Commit(State, State.SwitchTo, "switch requested, waiting for input to reach " + ItoLog::PlayerName(From.OtherPlayer));
	}

	// Must run before the swap: without input the original capability would release the object.
	void KeepTimeControl(AHazePlayerCharacter From)
	{
		if (!From.IsCody())
			return;
		UTimeControlComponent TimeComp = UTimeControlComponent::Get(From);
		if (TimeComp != nullptr && TimeComp.IsTimeControlActive())
			TimeComp.ItoKeepForSwitch();
	}

	// Which character's capabilities receive the human's game actions is the proof the native swap happened.
	void VerifySwitch()
	{
		UItoControlState State = UItoControlState::Get();
		if (State == nullptr || !State.bSwitchPending)
			return;
		AHazePlayerCharacter From = PlayerOf(State.SwitchFrom);
		AHazePlayerCharacter To = PlayerOf(State.SwitchTo);
		const float Elapsed = Now() - State.SwitchRequested;
		if (From == nullptr || To == nullptr)
		{
			State.bSwitchPending = false;
			ItoLog::Warning("Control", "switch abandoned: a character was unloaded");
			return;
		}
		AHazePlayerCharacter Routed = RoutedPlayer();
		if (Routed == To || InputSeen(State, State.SwitchTo) > State.SwitchRequested)
		{
			State.bSwitchPending = false;
			State.Switches += 1;
			ItoLog::Info("Control", "switch confirmed by " + (Routed == To ? "the lobby routing" : "game input") + " after " + int(Elapsed * 1000.f) + " ms: " + ItoLog::PlayerName(To)
				+ " receives the device (switch " + State.Switches + "); " + Routing());
			return;
		}
		const bool bStayed = Routed != nullptr ? Routed == From : InputSeen(State, State.SwitchFrom) > State.SwitchRequested + FailureEvidenceDelay;
		if (Elapsed > FailureEvidenceDelay && bStayed)
		{
			UHazeLobby GameLobby = Lobby::GetLobby();
			if (State.SwitchAttempt == 1 && GameLobby != nullptr)
			{
				State.SwitchAttempt = 2;
				State.SwitchRequested = Now();
				GameLobby.Debug_SwapControllers();
				ItoLog::Warning("Control", "the device still reaches " + ItoLog::PlayerName(From) + " after Haze.SwapControllers; retrying with UHazeLobby.Debug_SwapControllers; "
					+ Routing());
				return;
			}
			State.bSwitchPending = false;
			Commit(State, State.SwitchFrom, "switch reverted: the device stayed on " + ItoLog::PlayerName(From));
			ItoLog::Warning("Control", "switch failed: neither swap path moved the controller in this build; " + Routing());
			return;
		}
		if (Elapsed < VerifyWindow)
			return;
		State.bSwitchPending = false;
		State.Switches += 1;
		ItoLog::Info("Control", "switch to " + ItoLog::PlayerName(To) + " kept without game input to confirm it; " + Routing()
			+ "; the next input on the other character re-syncs it (switch " + State.Switches + ")");
	}

	// Game input on the character believed to be the companion: follow the game's routing.
	void ResyncFromInput()
	{
		UItoControlState State = UItoControlState::Get();
		if (State == nullptr || State.bSwitchPending)
			return;
		AHazePlayerCharacter Human = ItoSolo::GetHuman();
		if (Human == nullptr || Human.OtherPlayer == nullptr)
			return;
		AHazePlayerCharacter Other = Human.OtherPlayer;
		AHazePlayerCharacter Routed = RoutedPlayer();
		if (Routed != nullptr)
		{
			if (Routed == Other)
				Commit(State, CharacterOf(Other), "input conflict: the lobby routes the device to " + ItoLog::PlayerName(Other) + " while " + ItoLog::PlayerName(Human)
					+ " was the controlled character; re-synced to the routing");
			return;
		}
		const float OtherSeen = InputSeen(State, CharacterOf(Other));
		if (Now() - OtherSeen > 0.1f || OtherSeen <= InputSeen(State, CharacterOf(Human)))
			return;
		Commit(State, CharacterOf(Other), "input conflict: game input reached " + ItoLog::PlayerName(Other) + " while " + ItoLog::PlayerName(Human)
			+ " was the controlled character; re-synced to the game's routing");
	}

	// A task belongs to the companion that started it. After a switch the old companion is the human, whose interaction is
	// its own again: the task ends without cancelling anything physical.
	void ReconcileTask(AHazePlayerCharacter Human)
	{
		if (!ItoAssist::IsBusy())
			return;
		AHazePlayerCharacter Owner = ItoAssist::OwnerPlayer();
		if (Owner == nullptr || Owner == Human.OtherPlayer)
			return;
		ItoAssist::ForceClear("its owner " + ItoLog::PlayerName(Owner) + " is the controlled character now and the companion is " + ItoLog::PlayerName(Human.OtherPlayer));
		ItoAssist::ClearRemote();
	}

	// What a character keeps holding without input: a double interaction or any actor it is attached to. A vehicle seat is
	// not a hold: the vehicle adapters drive it and releasing it would eject the character. The classroom pen is held by its
	// own desk task, which keeps the character on its handle.
	UObject HeldMechanism(AHazePlayerCharacter Player, UObject DoubleInteraction)
	{
		if (DoubleInteraction != nullptr)
			return DoubleInteraction;
		if (ItoVehicles::IsSeated(Player) || ItoGardenPlant::IsTransformed(Player))
			return nullptr;
		if (ItoHopscotch::DeskHolds(Player.GetAttachParentActor()))
			return nullptr;
		UObject Magnet = ItoSnowGlobe::HeldMagnet(Player);
		if (Magnet != nullptr)
			return Magnet;
		return Player.GetAttachParentActor();
	}

	FVector2D Stick(AHazePlayerCharacter Player, UObject Mechanism, FString Family, FVector2D Original)
	{
		if (!ItoSolo::IsCompanion(Player) || CVar_ItoRemoteControl.GetInt() == 0)
			return Original;
		ItoAssist::NoteRemoteTarget(Mechanism, Family);
		const FVector2D Pad = ItoAssist::RemoteInput();
		if (Pad.Size() < 0.1f)
			return Original;
		ItoAssist::NoteManual(Mechanism, Family, "D-pad drives the companion's stick, the mechanism keeps its own speed and limits");
		return Pad;
	}

	// Valves read a turning stick; left/right become a stick turning counter-clockwise/clockwise at a steady rate,
	// or the keyboard's direction when the companion's input reports a keyboard.
	void ValveInput(AHazePlayerCharacter Player, UObject Valve, bool bRotating, float DeltaTime, FVector& InputDir)
	{
		if (!ItoSolo::IsCompanion(Player) || CVar_ItoRemoteControl.GetInt() == 0)
			return;
		ItoAssist::NoteRemoteTarget(Valve, "Valve");
		const FVector2D Pad = ItoAssist::RemoteInput();
		if (FMath::Abs(Pad.X) < 0.5f && (bRotating || Pad.Size() < 0.1f))
			return;
		UItoAssistState State = UItoAssistState::Get();
		if (State == nullptr)
			return;
		ItoAssist::NoteManual(Valve, "Valve", bRotating ? "D-pad left/right turns it counter-clockwise/clockwise" : "D-pad gives the direction");
		const float Turn = Pad.X > 0.f ? 1.f : -1.f;
		UHazeInputComponent Input = UHazeInputComponent::Get(Player);
		if (!bRotating)
			InputDir = FVector(Pad.X, Pad.Y, 0.f);
		else if (Input != nullptr && Input.GetControllerType() == EHazePlayerControllerType::Keyboard)
			InputDir = FVector(Turn, 0.f, 0.f);
		else
		{
			State.ValveAngle -= Turn * ValveTurnRate * DeltaTime;
			InputDir = FVector(FMath::Cos(State.ValveAngle), FMath::Sin(State.ValveAngle), 0.f);
		}
	}
}

// Both characters: each reports the game actions it receives; the controlled one reads View, D-pad and the companion
// command, the other keeps what it holds.
class UItoControlCapability : UHazeCapability
{
	default CapabilityTags.Add(n"ItTakesOne");
	default TickGroup = ECapabilityTickGroups::Input;
	default TickGroupOrder = 1;

	const float HoldAbandonDistance = 12000.f;
	const float HoldAbandonTime = 15.f;
	const float ReleaseCheckDelay = 1.5f;

	AHazePlayerCharacter Player;
	FVector2D LastPad;
	float CommandPressed = -1.f;
	bool bCommandHandled = false;
	bool bWasHuman = false;
	const float LetGoRetryWindow = 5.f;

	UObject Kept;
	bool bKeptLeased = false;
	float LostSince = -1.f;
	float LastLetGo = -100.f;
	bool bLostReported = false;
	float FarTime = 0.f;
	float ReleaseAttempted = -1.f;

	UFUNCTION(BlueprintOverride)
	void Setup(FCapabilitySetupParams SetupParams)
	{
		Player = Cast<AHazePlayerCharacter>(Owner);
		if (ItoSolo::IsEnabled())
			ItoLog::Info("Control", "control capability set up on " + ItoLog::PlayerName(Player) + "; it activates once the solo session is active");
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
	void OnActivated(FCapabilityActivationParams ActivationParams)
	{
		UItoControlState State = UItoControlState::Get();
		ItoLog::Info("Control", "control capability active on " + ItoLog::PlayerName(Player) + " (" + (ItoSolo::IsHuman(Player) ? "controlled" : "companion") + "); "
			+ ItoControl::Routing() + "; " + ItoControl::ControllerReport() + "; View switch " + ItoLog::YesNo(CVar_ItoSwitchCharacter.GetInt() != 0) + ", D-pad remote "
			+ ItoLog::YesNo(CVar_ItoRemoteControl.GetInt() != 0) + ", command " + (CVar_ItoCompanionCommandKey.GetInt() > 0 ? ItoControl::CommandKeyName() : "off"));
		if (State == nullptr || State.bMappingsReported)
			return;
		State.bMappingsReported = true;
		const FString Mappings = ItoControl::MappingReport(State.MissingMappings);
		if (State.MissingMappings == 0)
			ItoLog::Info("Input", "effective input mappings: " + Mappings + "; game actions " + ItoControl::NativeActionNames());
		else
			ItoLog::Warning("Input", "effective input mappings: " + Mappings + "; " + State.MissingMappings + " missing, so ItTakesOne_100_P.pak was not mounted in this install"
				+ " and only the game actions " + ItoControl::NativeActionNames() + " reach the mod");
	}

	UFUNCTION(BlueprintOverride)
	void OnDeactivated(FCapabilityDeactivationParams DeactivationParams)
	{
		if (ItoSolo::IsHuman(Player))
			ItoAssist::SetRemoteInput(FVector2D::ZeroVector);
		ItoLog::Info("Control", "control capability inactive on " + ItoLog::PlayerName(Player));
	}

	UFUNCTION(BlueprintOverride)
	void TickActive(float DeltaTime)
	{
		ItoRecall::EndForcedLetGo();
		ItoGravityBoots::Track(Player);
		ReportActions();
		if (Player.IsMay())
			ItoGravity::WatchMay(Player, DeltaTime);
		ItoGravity::NoteReached(Player);
		ItoGravity::WatchVoid(Player, DeltaTime);
		if (ItoSolo::IsHuman(Player))
		{
			TickControlled(DeltaTime);
			return;
		}
		UObject Held = ItoControl::HeldMechanism(Player, GetAttributeObject(n"DoubleInteraction"));
		if (bWasHuman)
		{
			bWasHuman = false;
			Kept = Held;
			bKeptLeased = false;
			LostSince = -1.f;
			bLostReported = false;
			FarTime = 0.f;
			ReleaseAttempted = -1.f;
			if (Kept != nullptr)
				ItoLog::Info("Hold", ItoLog::PlayerName(Player) + " keeps holding " + ItoLog::Describe(Kept) + " after the switch; follow suspended; hold the companion command to release it");
			else if (ItoVehicles::IsSeated(Player))
				ItoLog::Info("Vehicle", ItoVehicles::Describe(Player) + " after the switch; the vehicle adapter takes the role, no Hold task");
			else if (ItoGardenPlant::IsTransformed(Player))
				ItoLog::Info("Garden", ItoGardenPlant::Describe() + " after the switch; the plant operator takes the role, no Hold task");
		}
		KeepHolding(Held, DeltaTime);
	}

	// View is left out of the routing evidence: the press that asks for a switch is still held when the switch is verified.
	void ReportActions()
	{
		int ModMask = 0;
		int NativeMask = 0;
		int KeyMask = 0;
		FName Action;
		for (int Button = 0; Button < ItoControl::ButtonCount; ++Button)
		{
			if (ItoControl::KeyAction(Button, Action) && IsActioning(Action))
				KeyMask = KeyMask | ItoControl::Bit(Button);
			if (ItoControl::ModAction(Button, Action) && IsActioning(Action))
				ModMask = ModMask | ItoControl::Bit(Button);
			// Both stick buttons open the menu; the left one is not also the companion command then.
			if (Button == ItoControl::ButtonCommand && CVar_ItoCompanionCommandKey.GetInt() == 3 && IsActioning(n"ItoMenuChordRight"))
				continue;
			// RT keeps its original meaning everywhere but on May wearing the gravity boots.
			if (Button == ItoControl::ButtonGravity && !ItoGravity::HasBoots(Player))
				continue;
			if (ItoControl::NativeAction(Button, Action) && IsActioning(Action) && !ItoControl::OriginalActionInUse(Player, Button))
				NativeMask = NativeMask | ItoControl::Bit(Button);
		}
		ModMask = ModMask | KeyMask;
		const bool bGameplay = ((ModMask | NativeMask) & ~ItoControl::Bit(ItoControl::ButtonView)) != 0 || IsActioning(ActionNames::MovementJump)
			|| IsActioning(ActionNames::MovementDash) || IsActioning(ActionNames::InteractionTrigger) || IsActioning(ActionNames::Cancel)
			|| IsActioning(ActionNames::MovementCrouch) || IsActioning(ActionNames::WeaponAim) || IsActioning(ActionNames::WeaponFire)
			|| IsActioning(ActionNames::FindOtherPlayer);
		ItoControl::PublishActions(Player, ModMask, NativeMask, KeyMask, bGameplay && ItoControl::ReceivesPhysicalInput(Player));
	}

	void TickControlled(float DeltaTime)
	{
		UItoControlState State = UItoControlState::Get();
		if (State == nullptr)
			return;
		if (!bWasHuman)
		{
			bWasHuman = true;
			State.HumanSince = ItoControl::Now();
		}
		Kept = nullptr;
		const int Previous = State.Down;
		AHazePlayerCharacter Source = ItoControl::InputSource(Player);
		const EHazePlayer SourceCharacter = ItoControl::CharacterOf(Source);
		ItoControl::ReportButtons(State, Player, Source, ItoControl::ModMaskOf(State, SourceCharacter), ItoControl::NativeMaskOf(State, SourceCharacter));
		ItoControl::ReportSilence(State);
		ItoControl::VerifySwitch();
		ItoControl::ResyncFromInput();
		if (!ItoSolo::IsHuman(Player))
			return;
		ItoControl::ReconcileTask(Player);
		if (!ItoControl::Has(State.Down, ItoControl::ButtonView))
			State.bViewLatched = false;
		if (ItoControl::Has(State.Down, ItoControl::ButtonView) && !ItoControl::Has(Previous, ItoControl::ButtonView))
		{
			if (ItoControl::Has(State.Down, ItoControl::ButtonCommand) && CVar_ItoCompanionCommandKey.GetInt() > 0)
				AssistChord(State);
			else if (State.bViewLatched)
				ItoLog::Limited("control:viewlatched", 5.f, "Control", "View press ignored: the press that asked for the last switch has not been released");
			else if (CVar_ItoSwitchCharacter.GetInt() != 0)
				ItoControl::RequestSwitch(Player);
			else
				ItoLog::Info("Control", "View pressed; switching is off (ItTakesOne.SwitchCharacter 0)");
		}
		if (!ItoSolo::IsHuman(Player))
			return;
		int Remote = State.Down;
		if (Player.IsCody() && ItoControl::GravityTakesDPadUp(Player.OtherPlayer))
		{
			if (ItoControl::Has(State.Down, ItoControl::ButtonUp) && !ItoControl::Has(Previous, ItoControl::ButtonUp))
				ItoGravity::Toggle(Player.OtherPlayer, "D-pad up while controlling Cody");
			Remote = Remote & ~ItoControl::Bit(ItoControl::ButtonUp);
		}
		if (Player.IsMay() && ItoControl::Has(State.Down, ItoControl::ButtonGravity) && !ItoControl::Has(Previous, ItoControl::ButtonGravity)
			&& ItoControl::GravityTakesRT(Player))
			ItoGravity::Toggle(Player, "RT while controlling May");
		PublishRemote(Remote);
		HandleCommand(CVar_ItoCompanionCommandKey.GetInt() > 0 && ItoControl::Has(State.Down, ItoControl::ButtonCommand));
	}

	// Without a mechanism under remote control, a press asks the family adapters to put the companion on one; the game keeps the input.
	void PublishRemote(int Down)
	{
		const bool bEnabled = CVar_ItoRemoteControl.GetInt() != 0;
		const FVector2D Pad = bEnabled && !Player.bIsControlledByCutscene ? ItoControl::PadOf(Down) : FVector2D::ZeroVector;
		ItoAssist::SetRemoteInput(Pad);
		const FString Unanswered = ItoAssist::ExpireManualRequest();
		if (!Unanswered.IsEmpty())
			ItoLog::Info("Remote", "D-pad left to the game: " + Unanswered);
		const FString Unassisted = ItoAssist::ExpireAssistRequest();
		if (!Unassisted.IsEmpty())
			ItoLog::Warning("Assist", "Assist Puzzle found no compatible adapter: " + Unassisted);
		if (Pad.X == LastPad.X && Pad.Y == LastPad.Y)
			return;
		const bool bWasReleased = LastPad.Size() < 0.1f;
		LastPad = Pad;
		if (Pad.Size() < 0.1f)
		{
			if (ItoAssist::HasRemoteTarget())
				ItoLog::Info("Remote", "D-pad released; " + ItoAssist::RemoteTargetName() + " keeps its position");
			return;
		}
		if (ItoAssist::HasRemoteTarget())
			ItoLog::Info("Remote", "D-pad " + ItoControl::DirectionName(Pad) + " -> " + ItoAssist::RemoteTargetName());
		else if (bWasReleased)
		{
			ItoAssist::RequestManual(ItoControl::DirectionName(Pad));
			ItoLog::Info("Remote", "D-pad " + ItoControl::DirectionName(Pad) + ": the companion operates nothing under remote control (task: " + ItoAssist::Describe()
				+ "); asking the adapters for a mechanism near " + ItoLog::PlayerName(Player));
		}
	}

	// Hold the companion command, then press View: one Assist Puzzle per chord. The chord consumes both presses, so neither
	// the switch nor the recall or release of the command happens, and View stays latched until it is released.
	void AssistChord(UItoControlState State)
	{
		State.bViewLatched = true;
		if (CommandPressed < 0.f)
			CommandPressed = ItoControl::Now();
		bCommandHandled = true;
		ItoContext::NoteButton(ItoControl::CommandKeyName() + " + View", "controller");
		ItoLog::Info("Input", ItoControl::CommandKeyName() + " + View pressed on the " + ItoControl::DeviceName(Player) + ": Assist Puzzle");
		ItoControl::RequestAssistPuzzle(Player, ItoControl::CommandKeyName() + " + View (" + ItoControl::DeviceName(Player) + ")");
	}

	// One command per press: released before CommandHoldTime it recalls the companion, held that long it only releases it.
	void HandleCommand(bool bDown)
	{
		const float Now = ItoControl::Now();
		if (bDown)
		{
			if (CommandPressed < 0.f)
			{
				CommandPressed = Now;
				bCommandHandled = false;
			}
			if (bCommandHandled || Now - CommandPressed < ItoControl::CommandHoldTime)
				return;
			bCommandHandled = true;
			ItoLog::Info("Recall", "release requested by " + ItoControl::DeviceName(Player) + " (held " + int(ItoControl::CommandHoldTime * 1000.f) + " ms); companion task: " + ItoAssist::Describe());
			ItoRecall::Request(ItoControl::DeviceName(Player), false);
			return;
		}
		if (CommandPressed < 0.f)
			return;
		const int Held = int((Now - CommandPressed) * 1000.f);
		CommandPressed = -1.f;
		if (bCommandHandled)
			return;
		AHazePlayerCharacter Companion = Player.OtherPlayer;
		ItoLog::Info("Recall", "recall requested by " + ItoControl::DeviceName(Player) + " (released after " + Held + " ms); companion " + ItoLog::PlayerName(Companion) + " at "
			+ (Companion != nullptr ? ItoLog::Location(Companion.ActorLocation) : "unknown") + ", human at " + ItoLog::Location(Player.ActorLocation) + "; companion task: " + ItoAssist::Describe());
		ItoRecall::Request(ItoControl::DeviceName(Player), true);
	}

	// Only what the character held when it became the companion: without input it simply stays in that interaction,
	// and the lease keeps follow and automatic tasks away from it. Family adapters may take the lease over.
	void KeepHolding(UObject Held, float DeltaTime)
	{
		if (Kept == nullptr || !ItoAssist::Owns(Kept))
		{
			if (ItoAssist::CurrentFamily() == "Hold" && ItoAssist::OwnerPlayer() == Player && (Kept == nullptr || Held != Kept))
				ItoAssist::ForceClear(ItoLog::PlayerName(Player) + " no longer holds it");
		}
		if (Kept == nullptr)
			return;
		if (Held != Kept)
		{
			if (ItoAssist::Owns(Kept) && ItoAssist::CurrentFamily() == "Hold")
				ItoAssist::Release(Kept, "the companion no longer holds it");
			Kept = nullptr;
			bKeptLeased = false;
			LostSince = -1.f;
			bLostReported = false;
			ReleaseAttempted = -1.f;
			return;
		}
		const bool bMagnet = Held == ItoSnowGlobe::HeldMagnet(Player);
		if (bMagnet && ItoAssist::IsBusy() && !ItoAssist::Owns(Held) && !ItoAssist::IsUserTask())
			ItoAssist::ForceClear("the companion holds " + ItoLog::Describe(Held) + " for the human; a held magnet keeps the companion");
		if (!ItoAssist::IsBusy())
		{
			if (bKeptLeased || ItoRecall::IsPending())
			{
				LetGoOfLostHold(Held);
				return;
			}
			bKeptLeased = ItoAssist::Acquire(Held, "Hold", "keeps holding without input", ItoLog::PlayerName(Player) + " held it when control moved to "
				+ ItoLog::PlayerName(Player.OtherPlayer), nullptr, EItoAssistMode::Hold);
			ItoAssist::SetPhase(Held, EItoAssistPhase::Holding, "holding");
		}
		if (!ItoAssist::Owns(Held) || ItoAssist::CurrentFamily() != "Hold")
			return;
		if (ItoAssist::TakeReleaseRequest(Held))
			Release(Held, "the human asked for it");
		AHazePlayerCharacter Human = Player.OtherPlayer;
		// A magnet task can need the players far apart; only the companion command ends it.
		FarTime = !bMagnet && Human != nullptr && Human.ActorLocation.Distance(Player.ActorLocation) > HoldAbandonDistance ? FarTime + DeltaTime : 0.f;
		if (FarTime > HoldAbandonTime)
		{
			FarTime = 0.f;
			Release(Held, "the human moved on, " + int(HoldAbandonDistance) + " uu away for " + int(HoldAbandonTime) + " s");
		}
		if (ReleaseAttempted >= 0.f && ItoControl::Now() - ReleaseAttempted > ReleaseCheckDelay)
		{
			ReleaseAttempted = -1.f;
			ItoRecall::ForceLetGo(Player, Held, "the release request was not answered in " + ReleaseCheckDelay + " s");
		}
	}

	// A recall or release ended the lease while the companion is still in the interaction: the lease is never taken again
	// for it, which would loop; the companion keeps asking to let go for a while, then reports once.
	void LetGoOfLostHold(UObject Held)
	{
		if (LostSince < 0.f)
		{
			LostSince = ItoControl::Now();
			LastLetGo = -100.f;
			ItoLog::Info("Hold", "lease on " + ItoLog::Describe(Held) + " ended while " + ItoLog::PlayerName(Player) + " is still in it; it is not taken again, the companion lets go");
		}
		const float Elapsed = ItoControl::Now() - LostSince;
		if (Elapsed < LetGoRetryWindow && ItoControl::Now() - LastLetGo > 1.f)
		{
			LastLetGo = ItoControl::Now();
			ItoAssist::RequestLetGo(Player);
		}
		else if (Elapsed >= LetGoRetryWindow && !bLostReported)
		{
			bLostReported = true;
			ItoRecall::ForceLetGo(Player, Held, "it kept " + ItoLog::PlayerName(Player) + " after " + int(LetGoRetryWindow) + " s of let-go requests");
		}
	}

	void Release(UObject Held, FString Why)
	{
		if (ItoRecall::LeaveInteraction(Player, Held, Why) && Cast<ADoubleInteractionActor>(Held) == nullptr)
			ReleaseAttempted = ItoControl::Now();
	}
}
