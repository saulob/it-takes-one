import ItTakesOne.ItoBuildConfig;
import ItTakesOne.ItoLog;
import ItTakesOne.ItoConfig;

enum EItoAdapterTier
{
	Generic,
	Family,
	Puzzle
};

enum EItoSelectStage
{
	WaitingForHuman,
	ConfiguringCompanion,
	ConfirmingCompanion,
	Ready
};

class UItoSoloState : UObjectTickable
{
	UHazeLobby TrackedLobby;
	UHazePlayerIdentity CompanionIdentity;
	bool bCompanionAddFailed = false;
	bool bReAddRequested = false;
	int MembershipTicks = 0;
	int LoggedSession = -1;
	FString LoggedCharacterSelect = "";
	FString LoggedMembers = "";
	FString LoggedStartBlock = "";
	EItoSelectStage Stage = EItoSelectStage::WaitingForHuman;
	int StageTicks = 0;
	UWidget HiddenCard;
	ESlateVisibility HiddenCardVisibility = ESlateVisibility::Visible;
	EHazePlayer ControlledCharacter = EHazePlayer::MAX;
	int PhysicalControllerId = -2;

	// The companion identity outlives a lobby: the game keeps it after it leaves, and it is added back on re-entry.
	void TrackLobby(UHazeLobby Lobby)
	{
		if (Lobby == TrackedLobby)
			return;
		TrackedLobby = Lobby;
		ItoLog::Info("Menu", "lobby entered (slots " + Lobby.LobbyMembers.Num() + ", identities " + Lobby.NumIdentitiesInLobby() + ", local " + (Lobby.Network == EHazeLobbyNetwork::Local ? "yes" : "no") + ", solo " + (ItoSolo::IsEnabled() ? "on" : "off") + ")");
		bCompanionAddFailed = false;
		bReAddRequested = false;
		MembershipTicks = 0;
		LoggedCharacterSelect = "";
		LoggedMembers = "";
		LoggedStartBlock = "";
		Stage = EItoSelectStage::WaitingForHuman;
		StageTicks = 0;
		ControlledCharacter = EHazePlayer::MAX;
		PhysicalControllerId = -2;
	}
};

namespace UItoSoloState
{
	UItoSoloState Get()
	{
		return Cast<UItoSoloState>(Game::GetSingleton(UItoSoloState::StaticClass()));
	}
};

namespace ItoSolo
{
	bool IsEnabled()
	{
		return CVar_ItoSolo.GetInt() != 0;
	}

	bool IsForced()
	{
		return CVar_ItoSolo.GetInt() >= 2;
	}

	// Online sessions never run the solo adaptations, whatever the settings say.
	bool IsSessionActive()
	{
		if (!IsEnabled() || Network::IsNetworked())
			return false;
		UHazeLobby Lobby = Lobby::GetLobby();
		if (Lobby != nullptr && Lobby.Network != EHazeLobbyNetwork::Local)
			return false;
		return IsForced() || CVar_ItoSession.GetInt() != 0;
	}

	// The character the physical controller drives after a View switch; null until the first switch of the lobby.
	AHazePlayerCharacter ControlledCharacter()
	{
		UItoSoloState State = UItoSoloState::Get();
		if (State == nullptr || State.ControlledCharacter == EHazePlayer::MAX)
			return nullptr;
		return State.ControlledCharacter == EHazePlayer::May ? Game::GetMay() : Game::GetCody();
	}

	AHazePlayerCharacter GetHuman()
	{
		AHazePlayerCharacter Controlled = ControlledCharacter();
		if (Controlled != nullptr)
			return Controlled;
		return GetIdentityHuman();
	}

	// The character of the identity that joined as the human; it does not follow View switches.
	AHazePlayerCharacter GetIdentityHuman()
	{
		UHazeLobby Lobby = Lobby::GetLobby();
		UHazePlayerIdentity Human = ItoLobby::FindHumanForGameplay(Lobby);
		if (Human != nullptr)
		{
			AHazePlayerCharacter Player = Lobby.GetPlayerCharacter(Human);
			if (Player != nullptr)
				return Player;
		}
		if (Lobby != nullptr && Lobby.LobbyOwner != nullptr)
		{
			AHazePlayerCharacter Owner = Lobby.GetPlayerCharacter(Lobby.LobbyOwner);
			if (Owner != nullptr)
				return Owner;
		}
		return Game::FirstLocalPlayer;
	}

	AHazePlayerCharacter GetCompanion()
	{
		AHazePlayerCharacter Human = GetHuman();
		return Human != nullptr ? Human.OtherPlayer : nullptr;
	}

	bool IsHuman(AHazePlayerCharacter Player)
	{
		return Player != nullptr && IsSessionActive() && Player == GetHuman();
	}

	bool IsCompanion(AHazePlayerCharacter Player)
	{
		return Player != nullptr && IsSessionActive() && Player == GetCompanion();
	}

	bool IsInScope(UObject Object)
	{
		if (CVar_ItoScope.GetInt() != 0)
			return true;
		return System::GetPathName(Object).Contains("/Maps/Shed/");
	}

	// Generic adapters run everywhere; family and puzzle adapters follow ItTakesOne.Scope (1, every level, by default; 0 keeps
	// them to The Shed for comparison runs).
	EItoAdapterTier TierOf(FString Adaptation)
	{
		if (Adaptation == "DoubleInteraction" || Adaptation == "BothPlayerTrigger" || Adaptation == "CompanionHazardGuard"
			|| Adaptation == "SimultaneousInteraction" || Adaptation == "SapMatch")
			return EItoAdapterTier::Generic;
		// Shared engine components and hazards that ignore the companion, used the same way in every chapter.
		if (Adaptation == "ButtonMash" || Adaptation == "PressurePlateLatch" || Adaptation == "DoublePull" || Adaptation == "WindWalkCompanion"
			|| Adaptation == "AnglerFishCompanion")
			return EItoAdapterTier::Generic;
		if (Adaptation == "HoseAssist" || Adaptation == "FrayedCableBridge" || Adaptation == "GroundPoundButton" || Adaptation == "VerticalVacuumRow"
			|| Adaptation == "WeaponAssist" || Adaptation == "HammerNail" || Adaptation == "PistonLift" || Adaptation == "WeatherVane")
			return EItoAdapterTier::Family;
		if (Adaptation == "PistonHold" || Adaptation == "ChandelierSpeed")
			return EItoAdapterTier::Family;
		return EItoAdapterTier::Puzzle;
	}

	FString TierName(EItoAdapterTier Tier)
	{
		if (Tier == EItoAdapterTier::Generic)
			return "generic";
		if (Tier == EItoAdapterTier::Family)
			return "family";
		return "puzzle";
	}

	// Single entry point for every puzzle adaptation, so scope and online checks cannot be skipped.
	bool ShouldAdapt(UObject Object, FString Adaptation)
	{
		if (!IsSessionActive())
			return false;
		// These make the companion act on its own; the other adaptations only remove the need for a second player.
		if ((Adaptation == "GroundPoundButton" || Adaptation == "DoubleGroundPound" || Adaptation == "NailPullOut") && !ItoConfig::IsOn(ItoConfig::AutoCompanion))
			return false;
		return ShouldAdaptOnRequest(Object, Adaptation);
	}

	// The human's explicit Assist Puzzle request: every check except the Automatic Companion switch.
	bool ShouldAdaptOnRequest(UObject Object, FString Adaptation)
	{
		if (!IsSessionActive())
			return false;
		if (TierOf(Adaptation) == EItoAdapterTier::Generic || IsInScope(Object))
			return true;
		ItoLog::Limited("scope:" + Adaptation + ":" + System::GetPathName(Object), 30.f, "Pending",
			Adaptation + " outside the adaptation scope waits for both players: " + ItoLog::Describe(Object));
		return false;
	}

	void ReportPending(UObject Object, FString Condition)
	{
		if (IsSessionActive())
			ItoLog::Limited("pending:" + Condition + ":" + System::GetPathName(Object), 20.f, "Pending", Condition + " at " + ItoLog::Describe(Object));
	}
}

namespace ItoLobby
{
	bool IsSoloLobby(UHazeLobby Lobby)
	{
		return Lobby != nullptr && Lobby.Network == EHazeLobbyNetwork::Local && ItoSolo::IsEnabled();
	}

	// Only the identity the mod created is the companion: the lobby owner and the slot order are not reliable on PC.
	UHazePlayerIdentity FindCompanion(UHazeLobby Lobby)
	{
		if (!IsSoloLobby(Lobby))
			return nullptr;
		UItoSoloState State = UItoSoloState::Get();
		if (State == nullptr || State.CompanionIdentity == nullptr || !Lobby.IsMember(State.CompanionIdentity))
			return nullptr;
		return State.CompanionIdentity;
	}

	int SlotOf(UHazeLobby Lobby, UHazePlayerIdentity Identity)
	{
		for (int Slot = 0; Slot < Lobby.LobbyMembers.Num(); ++Slot)
		{
			if (Identity != nullptr && Lobby.LobbyMembers[Slot].Identity == Identity)
				return Slot;
		}
		return -1;
	}

	UHazePlayerIdentity OtherMember(UHazeLobby Lobby, UHazePlayerIdentity Companion)
	{
		for (auto& Member : Lobby.LobbyMembers)
		{
			if (Member.Identity != nullptr && Member.Identity != Companion)
				return Member.Identity;
		}
		return nullptr;
	}

	UHazePlayerIdentity FindHuman(UHazeLobby Lobby)
	{
		UHazePlayerIdentity Companion = FindCompanion(Lobby);
		return Companion == nullptr ? nullptr : OtherMember(Lobby, Companion);
	}

	// Gameplay may run without the menu state, so the companion's slot is also kept in a console variable.
	UHazePlayerIdentity FindHumanForGameplay(UHazeLobby Lobby)
	{
		if (!IsSoloLobby(Lobby))
			return nullptr;
		UHazePlayerIdentity Human = FindHuman(Lobby);
		if (Human != nullptr)
			return Human;
		const int Slot = CVar_ItoCompanionSlot.GetInt();
		if (Slot < 0 || Slot >= Lobby.LobbyMembers.Num() || Lobby.LobbyMembers[Slot].Identity == nullptr)
			return nullptr;
		return OtherMember(Lobby, Lobby.LobbyMembers[Slot].Identity);
	}

	bool IsSoloCompanionIdentity(UHazeLobby Lobby, UHazePlayerIdentity Identity)
	{
		return Identity != nullptr && FindCompanion(Lobby) == Identity;
	}

	// In a solo lobby every local input belongs to the one human, whichever identity the platform associates it with.
	bool IsSoloInput(UHazeLobby Lobby)
	{
		return FindHuman(Lobby) != nullptr;
	}

	FString ChoiceName(EHazePlayer Player)
	{
		if (Player == EHazePlayer::May)
			return "May";
		if (Player == EHazePlayer::Cody)
			return "Cody";
		return "none";
	}

	FString IdentityName(UHazePlayerIdentity Identity)
	{
		if (Identity == nullptr)
			return "null";
		return Identity.Name.ToString();
	}

	FString InputMask(UHazePlayerIdentity Identity)
	{
		FString Mask = "";
		for (int ControllerId = -1; ControllerId <= 7; ++ControllerId)
			Mask += Identity.TakesInputFromControllerId(ControllerId) ? "1" : "0";
		return Mask;
	}

	FString Role(UHazeLobby Lobby, UHazePlayerIdentity Identity)
	{
		if (Identity == nullptr)
			return "empty";
		if (IsSoloCompanionIdentity(Lobby, Identity))
			return "companion";
		if (FindHuman(Lobby) == Identity)
			return "human";
		return "member";
	}

	// One event per slot keeps each line short enough for a slot name; input mask covers controllers -1..7.
	void LogMembers(UHazeLobby Lobby, FString Reason)
	{
		UItoSoloState State = UItoSoloState::Get();
		FString Key = Reason;
		for (auto& Member : Lobby.LobbyMembers)
			Key += IdentityName(Member.Identity);
		Key += IdentityName(Lobby.LobbyOwner) + IdentityName(State == nullptr ? nullptr : State.CompanionIdentity);
		if (State == nullptr || State.LoggedMembers == Key)
			return;
		State.LoggedMembers = Key;
		ItoLog::Info("Identity", Reason + ": owner " + IdentityName(Lobby.LobbyOwner) + " member " + (Lobby.IsMember(Lobby.LobbyOwner) ? "yes" : "no")
			+ ", primary " + IdentityName(Online::PrimaryIdentity) + ", stored companion " + IdentityName(State.CompanionIdentity));
		for (int Slot = 0; Slot < Lobby.LobbyMembers.Num(); ++Slot)
		{
			UHazePlayerIdentity Identity = Lobby.LobbyMembers[Slot].Identity;
			if (Identity == nullptr)
			{
				ItoLog::Info("Identity", "slot " + Slot + " empty");
				continue;
			}
			ItoLog::Info("Identity", "slot " + Slot + " " + IdentityName(Identity) + " " + Role(Lobby, Identity) + " local " + (Identity.IsLocal() ? "yes" : "no")
				+ " input " + InputMask(Identity) + " chose " + ChoiceName(Lobby.LobbyMembers[Slot].ChosenPlayer) + " ready " + (Lobby.LobbyMembers[Slot].bReady ? "yes" : "no"));
		}
	}

	void SetSession(bool bActive, FString Reason)
	{
		const int Value = bActive ? 1 : 0;
		if (CVar_ItoSession.GetInt() != Value)
			Console::SetConsoleVariableInt("ItTakesOne.Session", Value);
		UItoSoloState State = UItoSoloState::Get();
		if (State != nullptr && State.LoggedSession != Value)
		{
			State.LoggedSession = Value;
			ItoLog::Info("Session", (bActive ? "solo session armed: " : "solo session off: ") + Reason);
		}
	}

	int FindFreeControllerId(UHazeLobby Lobby)
	{
		for (int ControllerId = 7; ControllerId >= 1; --ControllerId)
		{
			bool bTaken = false;
			for (auto& Member : Lobby.LobbyMembers)
			{
				if (Member.Identity != nullptr && Member.Identity.TakesInputFromControllerId(ControllerId))
					bTaken = true;
			}
			if (!bTaken)
				return ControllerId;
		}
		return -1;
	}

	void AddCompanion(UItoSoloState State, UHazeLobby Lobby)
	{
		if (State.CompanionIdentity != nullptr && !State.bReAddRequested)
		{
			State.bReAddRequested = true;
			State.MembershipTicks = 0;
			Lobby::Menu_AddLocalIdentityToLobby(State.CompanionIdentity);
			ItoLog::Info("Lobby", "adding the existing companion identity " + IdentityName(State.CompanionIdentity) + " back to the lobby");
			return;
		}
		if (State.CompanionIdentity != nullptr && ++State.MembershipTicks < 60)
			return;
		if (State.CompanionIdentity != nullptr)
			ItoLog::Warning("Lobby", "companion identity " + IdentityName(State.CompanionIdentity) + " did not join within 60 ticks; creating another");

		const int ControllerId = FindFreeControllerId(Lobby);
		if (ControllerId < 0)
		{
			State.bCompanionAddFailed = true;
			ItoLog::Warning("Lobby", "no controller id is free for the companion identity; solo stays off");
			return;
		}
		UHazePlayerIdentity Companion = Lobby::Menu_AddLocalPlayerToLobby(ControllerId);
		if (Companion == nullptr)
		{
			State.bCompanionAddFailed = true;
			ItoLog::Warning("Lobby", "the lobby refused a companion identity on controller " + ControllerId + "; solo stays off for this lobby");
			return;
		}
		State.CompanionIdentity = Companion;
		State.bReAddRequested = true;
		ItoLog::Info("Lobby", "companion identity " + IdentityName(Companion) + " created on controller " + ControllerId);
	}

	void UpdateChapterSelect(UHazeLobby Lobby, bool bJoinInProgress)
	{
		UItoSoloState State = UItoSoloState::Get();
		if (Lobby == nullptr || State == nullptr)
			return;
		State.TrackLobby(Lobby);

		if (!ItoSolo::IsEnabled())
		{
			SetSession(false, "ItTakesOne.Solo is 0");
			return;
		}
		if (Lobby.Network != EHazeLobbyNetwork::Local)
		{
			SetSession(false, "online lobby");
			return;
		}

		if (FindCompanion(Lobby) == nullptr && !State.bCompanionAddFailed && !bJoinInProgress && Lobby.NumIdentitiesInLobby() == 1)
			AddCompanion(State, Lobby);

		LogMembers(Lobby, "chapter select");
		if (FindCompanion(Lobby) != nullptr)
		{
			Console::SetConsoleVariableInt("ItTakesOne.CompanionSlot", SlotOf(Lobby, FindCompanion(Lobby)));
			SetSession(true, "companion in the lobby");
		}
		else if (ItoSolo::IsForced())
			SetSession(true, "forced by ItTakesOne.Solo 2");
		else
			SetSession(false, State.bCompanionAddFailed ? "the companion could not be added" : (bJoinInProgress ? "a join is in progress" : "no companion in the lobby yet"));
	}

	EHazePlayer Opposite(EHazePlayer Player)
	{
		if (Player == EHazePlayer::May)
			return EHazePlayer::Cody;
		if (Player == EHazePlayer::Cody)
			return EHazePlayer::May;
		return EHazePlayer::MAX;
	}

	EHazePlayer NextSelection(EHazePlayer Current, bool bMoveLeft)
	{
		if (bMoveLeft)
			return Current == EHazePlayer::Cody ? EHazePlayer::MAX : EHazePlayer::May;
		return Current == EHazePlayer::May ? EHazePlayer::MAX : EHazePlayer::Cody;
	}

	// Solo replacement for CharacterSelectWidget.MoveSelection: same slider and native calls, applied to the human only.
	bool MoveSolo(UHazeLobby Lobby, int ControllerId, bool bMoveLeft)
	{
		UHazePlayerIdentity Human = FindHuman(Lobby);
		if (Human == nullptr)
			return false;
		UHazePlayerIdentity Companion = FindCompanion(Lobby);
		const EHazePlayer Before = Lobby.GetPlayerChosen(Human);
		const EHazePlayer After = NextSelection(Before, bMoveLeft);
		ItoLog::Info("Input", "move " + (bMoveLeft ? "left" : "right") + " controller " + ControllerId + " for " + IdentityName(Lobby.GetIdentityForInput(ControllerId))
			+ ", takes human " + (Human.TakesInputFromControllerId(ControllerId) ? 1 : 0) + " companion " + (Companion.TakesInputFromControllerId(ControllerId) ? 1 : 0)
			+ ", " + ChoiceName(Before) + " to " + ChoiceName(After));
		if (After != Before)
		{
			Lobby::Menu_LobbySetReady(Human, false);
			Lobby::Menu_LobbySelectPlayer(Human, After);
		}
		return true;
	}

	UHazePlayerIdentity InputIdentity(UHazeLobby Lobby, UHazePlayerIdentity Identity, int ControllerId, FString Action)
	{
		UHazePlayerIdentity Human = FindHuman(Lobby);
		if (Human == nullptr)
			return Identity;
		if (Action != "")
			ItoLog::Info("Input", Action + " controller " + ControllerId + " for " + IdentityName(Identity) + " (" + Role(Lobby, Identity) + "), applied to the human "
				+ IdentityName(Human) + " chose " + ChoiceName(Lobby.GetPlayerChosen(Human)) + " ready " + (Lobby.IsPlayerReady(Human) ? "yes" : "no"));
		return Human;
	}

	void ReportCharacterSelect(UItoSoloState State, FString Key, FString Message)
	{
		if (State.LoggedCharacterSelect != Key)
		{
			State.LoggedCharacterSelect = Key;
			ItoLog::Info("CharacterSelect", Message);
		}
	}

	void ShowCard(UItoSoloState State)
	{
		if (State.HiddenCard != nullptr)
			State.HiddenCard.Visibility = State.HiddenCardVisibility;
		State.HiddenCard = nullptr;
	}

	void HideCard(UItoSoloState State, UWidget Card)
	{
		if (Card == nullptr || State.HiddenCard == Card)
			return;
		ShowCard(State);
		State.HiddenCard = Card;
		State.HiddenCardVisibility = Card.Visibility;
		Card.Visibility = ESlateVisibility::Collapsed;
	}

	// The owner card shows slot 0 and the joiner card slot 1. The companion's card is hidden, or the empty slot before it exists;
	// when the companion cannot be added both stay visible so a second player can still join.
	void UpdateCards(UHazeLobby Lobby, UWidget OwnerCard, UWidget JoinerCard)
	{
		UItoSoloState State = UItoSoloState::Get();
		if (State == nullptr)
			return;
		if (!IsSoloLobby(Lobby) || (State.bCompanionAddFailed && FindCompanion(Lobby) == nullptr))
		{
			ShowCard(State);
			return;
		}
		const int Slot = SlotOf(Lobby, FindCompanion(Lobby));
		HideCard(State, Slot == 0 ? OwnerCard : JoinerCard);
		if (State.HiddenCard != nullptr && State.HiddenCard.Visibility != ESlateVisibility::Collapsed)
			State.HiddenCard.Visibility = ESlateVisibility::Collapsed;
	}

	void SetStage(UItoSoloState State, EItoSelectStage Stage, FString Message)
	{
		State.Stage = Stage;
		State.StageTicks = 0;
		ItoLog::Info("CharacterSelect", Message);
	}

	void ReleaseCompanion(UItoSoloState State, UHazeLobby Lobby, UHazePlayerIdentity Companion, FString Reason)
	{
		if (Lobby.IsPlayerReady(Companion))
			Lobby::Menu_LobbySetReady(Companion, false);
		if (Lobby.GetPlayerChosen(Companion) != EHazePlayer::MAX)
			Lobby::Menu_LobbySelectPlayer(Companion, EHazePlayer::MAX);
		SetStage(State, EItoSelectStage::WaitingForHuman, Reason + ": companion released, waiting for the human");
	}

	// The native setters are asynchronous; a call is only repeated after the lobby has had time to apply it.
	bool ShouldRetry(UItoSoloState State, FString What)
	{
		++State.StageTicks;
		if (State.StageTicks % 90 != 0)
			return false;
		ItoLog::Warning("CharacterSelect", "blocked: " + What + " was not applied by the lobby after " + State.StageTicks + " ticks");
		return true;
	}

	void ReportStartBlock(UItoSoloState State, UHazeLobby Lobby)
	{
		bool bAllReady = Lobby.LobbyMembers.Num() == 2;
		for (auto& Member : Lobby.LobbyMembers)
			bAllReady = bAllReady && Member.bReady;
		FString Key = "okay " + (Lobby.IsOkayToStartGame() ? "yes" : "no") + ", all ready " + (bAllReady ? "yes" : "no") + ", slots " + Lobby.LobbyMembers.Num()
			+ ", started " + (Lobby.HasGameStarted() ? "yes" : "no") + ", owner local " + (Lobby.LobbyOwner != nullptr && Lobby.LobbyOwner.IsLocal() ? "yes" : "no");
		if (State.LoggedStartBlock != Key)
		{
			State.LoggedStartBlock = Key;
			ItoLog::Info("CharacterSelect", "start conditions: " + Key);
		}
	}

	void UpdateCharacterSelect(UHazeLobby Lobby, UWidget OwnerCard, UWidget JoinerCard)
	{
		UItoSoloState State = UItoSoloState::Get();
		if (Lobby == nullptr || State == nullptr)
			return;
		State.TrackLobby(Lobby);
		UpdateCards(Lobby, OwnerCard, JoinerCard);
		LogMembers(Lobby, "character select");

		UHazePlayerIdentity Companion = FindCompanion(Lobby);
		UHazePlayerIdentity Human = FindHuman(Lobby);
		if (Companion == nullptr || Human == nullptr)
		{
			ReportCharacterSelect(State, "nocompanion" + Lobby.NumIdentitiesInLobby() + IdentityName(State.CompanionIdentity),
				"blocked: no solo pair in the lobby (identities " + Lobby.NumIdentitiesInLobby() + ", stored companion " + IdentityName(State.CompanionIdentity)
				+ ", solo lobby " + (IsSoloLobby(Lobby) ? "yes" : "no") + ")");
			return;
		}
		Console::SetConsoleVariableInt("ItTakesOne.CompanionSlot", SlotOf(Lobby, Companion));

		const EHazePlayer HumanChoice = Lobby.GetPlayerChosen(Human);
		const EHazePlayer CompanionChoice = Lobby.GetPlayerChosen(Companion);
		const bool bHumanReady = Lobby.IsPlayerReady(Human);
		const bool bCompanionReady = Lobby.IsPlayerReady(Companion);
		const EHazePlayer Wanted = Opposite(HumanChoice);

		ReportCharacterSelect(State, "state" + ChoiceName(HumanChoice) + "/" + ChoiceName(CompanionChoice) + "/" + (bHumanReady ? 1 : 0) + "/" + (bCompanionReady ? 1 : 0) + "/" + int(State.Stage),
			"human " + ChoiceName(HumanChoice) + " ready " + (bHumanReady ? "yes" : "no") + ", companion " + ChoiceName(CompanionChoice) + " ready " + (bCompanionReady ? "yes" : "no")
			+ ", stage " + int(State.Stage));

		if (State.Stage != EItoSelectStage::WaitingForHuman && (!bHumanReady || HumanChoice == EHazePlayer::MAX))
		{
			ReleaseCompanion(State, Lobby, Companion, "human cancelled");
			return;
		}

		switch (State.Stage)
		{
			case EItoSelectStage::WaitingForHuman:
				if (!bHumanReady || HumanChoice == EHazePlayer::MAX)
					return;
				Lobby::Menu_LobbySelectPlayer(Companion, Wanted);
				SetStage(State, EItoSelectStage::ConfiguringCompanion, "human confirmed " + ChoiceName(HumanChoice) + ", companion is taking " + ChoiceName(Wanted));
			break;
			case EItoSelectStage::ConfiguringCompanion:
				if (CompanionChoice == Wanted)
				{
					Lobby::Menu_LobbySetReady(Companion, true);
					SetStage(State, EItoSelectStage::ConfirmingCompanion, "companion confirmation requested as " + ChoiceName(Wanted));
				}
				else if (ShouldRetry(State, "companion character"))
					Lobby::Menu_LobbySelectPlayer(Companion, Wanted);
			break;
			case EItoSelectStage::ConfirmingCompanion:
				if (bCompanionReady)
					SetStage(State, EItoSelectStage::Ready, "companion confirmed automatically, both characters are ready");
				else if (ShouldRetry(State, "companion confirmation"))
					Lobby::Menu_LobbySetReady(Companion, true);
			break;
			case EItoSelectStage::Ready:
				ReportStartBlock(State, Lobby);
			break;
		}
	}

	void LogLevelLoadStart(UHazeLobby Lobby)
	{
		UHazePlayerIdentity Human = FindHuman(Lobby);
		UHazePlayerIdentity Companion = FindCompanion(Lobby);
		ItoLog::Info("CharacterSelect", "level load start: human " + (Human == nullptr ? "none" : ChoiceName(Lobby.GetPlayerChosen(Human)))
			+ ", companion " + (Companion == nullptr ? "none" : ChoiceName(Lobby.GetPlayerChosen(Companion))) + ", companion slot " + SlotOf(Lobby, Companion));
	}

	void UpdateChapterSelectCard(UHazeLobby Lobby, UWidget OwnerCard, UWidget JoinerCard)
	{
		UpdateCards(Lobby, OwnerCard, JoinerCard);
	}
}
