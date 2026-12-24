import ItTakesOne.ItoBuildConfig;
import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoConfig;
import ItTakesOne.ItoControl;
import ItTakesOne.ItoMechanisms;
import ItTakesOne.ItoContext;
import ItTakesOne.ItoPuzzle;
import ItTakesOne.ItoCoopTask;
import ItTakesOne.ItoHammerNail;
import ItTakesOne.ItoSapMatch;
import ItTakesOne.ItoVehicles;
import ItTakesOne.ItoVehicleAssist;
import ItTakesOne.ItoCircus;
import ItTakesOne.ItoMinigames;
import ItTakesOne.ItoCastleChase;
import ItTakesOne.ItoCastleDoors;
import ItTakesOne.ItoCastleCombat;
import ItTakesOne.ItoClockGate;
import ItTakesOne.ItoMagnetCoop;
import ItTakesOne.ItoCrane;
import ItTakesOne.ItoSnowCannon;
import ItTakesOne.ItoBigWheel;
import ItTakesOne.ItoPadRoute;
import ItTakesOne.ItoSecondHand;
import ItTakesOne.ItoSaw;
import ItTakesOne.ItoWallClimb;
import ItTakesOne.ItoVortex;
import ItTakesOne.ItoRailHooks;
import ItTakesOne.ItoPassage;
import ItTakesOne.ItoSnowGlobe;
import ItTakesOne.ItoIceMeet;
import ItTakesOne.ItoGardenForms;
import ItTakesOne.ItoJoy;
import ItTakesOne.ItoAttic;
import ItTakesOne.ItoMicrophoneChase;
import ItTakesOne.ItoLeafWalk;
import ItTakesOne.ItoWindWalk;
import ItTakesOne.ItoIceRun;
import ItTakesOne.ItoSkate;
import ItTakesOne.ItoCabin;
import ItTakesOne.ItoStation;
import ItTakesOne.ItoSwimFollow;
import ItTakesOne.ItoSwingAssist;
import ItTakesOne.ItoClockBoss;
import ItTakesOne.ItoInteractiveSequence;
import ItTakesOne.ItoAuthority;
import ItTakesOne.ItoGravity;
import ItTakesOne.ItoSharedCamera;
import Cake.LevelSpecific.Clockwork.TimeControlMechanic.TimeControlComponent;
import Vino.Buttons.GroundPoundButton;
import Vino.Movement.Components.MovementComponent;
import Vino.PlayerHealth.PlayerHealthStatics;
import Cake.LevelSpecific.Shed.Vacuum.PistonLauncher;
import Cake.LevelSpecific.Shed.Vacuum.VacuumHoseActor;
import Cake.LevelSpecific.Shed.Vacuum.VacuumChandelier;

enum EItoReportStage
{
	Idle,
	WaitingForHud,
	Capturing
};

class UItoReportState : UObjectTickable
{
	EItoReportStage Stage = EItoReportStage::Idle;
	FString Id = "";
	FString Source = "";
	float RequestedAt = 0.f;
	int RequestFrame = 0;
	float ShotAt = 0.f;
	int SavedDelegate = -1;
	TArray<FString> Ids;
};

namespace UItoReportState
{
	UItoReportState Get()
	{
		return Cast<UItoReportState>(Game::GetSingleton(UItoReportState::StaticClass()));
	}
};

// A puzzle report: the game writes its context as "Report" telemetry events and a screenshot of the game window through the
// engine's own Shot command; tools/session.py turns them into puzzle_reports/<id>/<id>.{png,json,txt}. Nothing leaves the PC.
namespace ItoReport
{
	// The ticket alphabet of the Alienation PC bug reports: no 0/O or 1/I to misread.
	const FString Alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
	const FString Prefix = "ITO-";
	const int IdLength = 6;
	const float HudSettle = 0.15f;
	const int HudFrames = 2;
	const float ShotTimeout = 6.f;
	const float NearbyReach = 4000.f;
	const int ValueLimit = 600;
	const FString DelegateVariable = "r.ScreenshotDelegate";

	FString NewId(UItoReportState State)
	{
		for (int Attempt = 0; Attempt < 16; ++Attempt)
		{
			FString Id = Prefix;
			for (int Index = 0; Index < IdLength; ++Index)
				Id += Alphabet.Mid(FMath::RandRange(0, Alphabet.Len() - 1), 1);
			if (!State.Ids.Contains(Id))
				return Id;
		}
		FString Fallback = Prefix;
		int Frame = int(Time::GetFrameNumber());
		for (int Index = 0; Index < IdLength; ++Index)
		{
			Fallback += Alphabet.Mid(Frame % Alphabet.Len(), 1);
			Frame /= Alphabet.Len();
		}
		return Fallback;
	}

	bool IsBusy()
	{
		UItoReportState State = UItoReportState::Get();
		return State != nullptr && State.Stage != EItoReportStage::Idle;
	}

	FString Refusal()
	{
		AHazePlayerCharacter Human = ItoSolo::GetHuman();
		if (!ItoSolo::IsSessionActive())
			return "not a local solo session";
		if (Human == nullptr)
			return "no controlled character";
		if (Game::IsInLoadingScreen())
			return "loading screen";
		if (Gameplay::IsGamePaused())
			return "the game is paused or a menu is open";
		return "";
	}

	// One report per request: a request while one is being captured is refused, never queued.
	bool Request(FString Source)
	{
		UItoReportState State = UItoReportState::Get();
		if (State == nullptr)
			return false;
		if (State.Stage != EItoReportStage::Idle)
		{
			ItoLog::Info("Report", "report request from " + Source + " ignored: " + State.Id + " is still being captured");
			return false;
		}
		const FString Why = Refusal();
		if (!Why.IsEmpty())
		{
			ItoLog::Info("Report", "report request from " + Source + " refused: " + Why);
			ItoContext::ShowToast("Report not taken: " + Why, 3.f);
			return false;
		}
		State.Id = NewId(State);
		State.Ids.Add(State.Id);
		State.Source = Source;
		State.RequestedAt = Time::GetRealTimeSeconds();
		State.RequestFrame = int(Time::GetFrameNumber());
		State.Stage = EItoReportStage::WaitingForHud;
		ItoContext::SetReport(State.Id, "capturing");
		ItoContext::ShowToast("Puzzle report " + State.Id + ": capturing...", 4.f);
		ItoContext::NoteEvent("report " + State.Id + " requested by " + Source);
		ItoLog::Info("Report", State.Id + " requested by " + Source + "; the HUD shows the id before the screenshot");
		return true;
	}

	void Field(FString Id, FString Key, FString Value)
	{
		FString Text = Value.Replace("\r", " ").Replace("\n", " | ");
		if (Text.Len() > ValueLimit)
			Text = Text.Left(ValueLimit) + "...";
		ItoLog::Info("Report", Id + " " + Key + "=" + Text);
	}

	FString Rotation(FRotator Value)
	{
		return "(" + int(Value.Pitch) + ", " + int(Value.Yaw) + ", " + int(Value.Roll) + ")";
	}

	FString PlayerFacts(AHazePlayerCharacter Player)
	{
		if (Player == nullptr)
			return "none";
		UHazeMovementComponent Movement = UHazeMovementComponent::Get(Player);
		FString Text = ItoLog::PlayerName(Player) + " at " + ItoLog::Location(Player.ActorLocation) + " rotation " + Rotation(Player.ActorRotation) + ", speed "
			+ int(Player.ActorVelocity.Size()) + ", grounded " + ItoLog::YesNo(Movement != nullptr && Movement.IsGrounded());
		if (Movement != nullptr && Movement.IsGrounded() && Movement.DownHit.Actor != nullptr)
			Text += ", floor " + Movement.DownHit.Actor.Name.ToString();
		Text += ", dead " + ItoLog::YesNo(IsPlayerDead(Player)) + ", cutscene " + ItoLog::YesNo(Player.bIsControlledByCutscene);
		AActor Parent = Player.GetAttachParentActor();
		Text += ", holds/attached " + (Parent != nullptr ? ItoLog::Describe(Parent) : "nothing");
		AActor Carried;
		if (ItoCircus::CarriesPickup(Player, Carried))
			Text += ", carries " + ItoLog::Describe(Carried);
		return Text;
	}

	FString MechanismState(AActor Actor)
	{
		APistonLauncher Piston = Cast<APistonLauncher>(Actor);
		if (Piston != nullptr)
			return "height " + int(Piston.ItoHeight()) + ", timeline playing " + ItoLog::YesNo(Piston.LaunchTimeLike.IsPlaying()) + ", hold requested "
				+ ItoLog::YesNo(Piston.bItoHoldRaised) + ", held " + ItoLog::YesNo(Piston.bItoHeld);
		AVacuumHoseActor Hose = Cast<AVacuumHoseActor>(Actor);
		if (Hose != nullptr)
			return "front " + (Hose.FrontVacuumMode == EVacuumMode::Blow ? "blows" : "sucks") + ", front rider " + ItoLog::PlayerName(Hose.FrontPlayer)
				+ ", back rider " + ItoLog::PlayerName(Hose.BackPlayer) + ", catalog stages " + ItoLog::YesNo(ItoMechanisms::HasStages(ItoMechanisms::PackageOf(Hose), Hose.Name.ToString()));
		AVacuumChandelier Chandelier = Cast<AVacuumChandelier>(Actor);
		if (Chandelier != nullptr)
			return "rotation rate " + Chandelier.CurrentRotationRate + " (desired " + Chandelier.DesiredRotationRate + "), solo scale " + Chandelier.ItoScale;
		AGroundPoundButton Button = Cast<AGroundPoundButton>(Actor);
		if (Button != nullptr)
			return Button.ItoState();
		return "";
	}

	void Collect(TArray<AActor>& Into, TSubclassOf<AActor> Class, FVector Around)
	{
		TArray<AActor> Found;
		Gameplay::GetAllActorsOfClass(Class, Found);
		for (AActor Actor : Found)
		{
			AHazeActor Haze = Cast<AHazeActor>(Actor);
			if (Actor != nullptr && (Haze == nullptr || !Haze.IsActorDisabled()) && Actor.ActorLocation.Distance(Around) < NearbyReach)
				Into.Add(Actor);
		}
	}

	FString Dependencies(AActor Actor)
	{
		UItoMechanismCatalogState Catalog = ItoMechanisms::Catalog();
		if (Catalog == nullptr)
			return "";
		const FString Level = ItoMechanisms::PackageOf(Actor);
		const FString ActorName = Actor.Name.ToString();
		FString Text = "";
		for (const FItoButtonActionRow& Row : Catalog.Actions)
		{
			if (Row.Level == Level && (Row.Button == ActorName || Row.Target == ActorName))
				Text += (Text.IsEmpty() ? "" : "; ") + Row.Button + " -> " + Row.Target + "." + Row.Method;
		}
		for (const FItoHoseStageRow& Row : Catalog.Stages)
		{
			if (Row.Level == Level && (Row.Hose == ActorName || Row.Target == ActorName))
				Text += (Text.IsEmpty() ? "" : "; ") + Row.Hose + " stage " + Row.Order + (Row.bFrontBlows ? " (front blows)" : " (back blows)") + " -> " + Row.Target + " (" + Row.Source + ")";
		}
		for (const FItoStageEffectRow& Row : Catalog.Effects)
		{
			if (Row.Level == Level && (Row.Hose == ActorName || Row.Target == ActorName))
				Text += (Text.IsEmpty() ? "" : "; ") + Row.Target + " " + Row.Kind + " " + Row.Hose;
		}
		const FString Partner = ItoMechanisms::GroundPoundPartner(Level, ActorName);
		if (!Partner.IsEmpty())
			Text += (Text.IsEmpty() ? "" : "; ") + "ground pound pair with " + Partner;
		FItoGrindPairRow Grind;
		if (ItoMechanisms::GrindRowOf(Actor, Grind))
			Text += (Text.IsEmpty() ? "" : "; ") + "simultaneous cords " + Grind.FirstCord + " (" + Grind.FirstSpline + "." + Grind.FirstIndex + ") and "
				+ Grind.SecondCord + " (" + Grind.SecondSpline + "." + Grind.SecondIndex + "); one Y activates both";
		return Text;
	}

	FString CompanionGoal()
	{
		const FString Task = ItoCoopTask::CompanionGoal();
		if (!Task.IsEmpty())
			return Task + ", waits for " + ItoCoopTask::Awaited();
		if (ItoAttic::IsBusy())
			return ItoAttic::StepGoal();
		if (ItoAssist::HasStation())
			return "keeps its position, then follows the human";
		return "follows the human";
	}

	void WriteContext(UItoReportState State)
	{
		const FString Id = State.Id;
		AHazePlayerCharacter Human = ItoSolo::GetHuman();
		AHazePlayerCharacter Companion = ItoSolo::GetCompanion();
		Field(Id, "begin", "source " + State.Source + ", mod " + ItoBuildConfig::ModVersion() + ", profile " + ItoBuildConfig::GameProfile());
		Field(Id, "clock", "real " + int(Time::GetRealTimeSeconds()) + " s, game " + int(Time::GetGameTimeSeconds()) + " s, frame " + int(Time::GetFrameNumber()));
		const FItoProgress Where = ItoPuzzle::CurrentProgress();
		ItoContext::EnterSection(Where.Section);
		Field(Id, "chapter", Where.Chapter);
		Field(Id, "section", Where.Section);
		Field(Id, "checkpoint", Where.Checkpoint);
		Field(Id, "level", Where.Level);
		Field(Id, "active_levels", ItoContext::Join(Progress::GetActiveLevels(), ", "));
		Field(Id, "human", PlayerFacts(Human));
		Field(Id, "companion", PlayerFacts(Companion));
		Field(Id, "routing", ItoControl::Routing() + ", " + ItoControl::ControllerReport());
		FItoPuzzle Puzzle;
		const bool bIdentified = ItoPuzzle::Identify(Human, Puzzle);
		if (bIdentified)
		{
			Field(Id, "puzzle", Puzzle.Name + " (" + ItoPuzzle::EvidenceName(Puzzle.Evidence) + ": " + Puzzle.Reason + ")");
			Field(Id, "mechanism", ItoLog::Describe(Puzzle.Mechanism));
			Field(Id, "adapter", Puzzle.Adapter);
		}
		else
			Field(Id, "puzzle", "none identified");
		Field(Id, "identification", ItoPuzzle::Classification(bIdentified, Puzzle.Evidence, Puzzle.Adapter));
		Field(Id, "status", ItoPuzzle::Status(Puzzle));
		Field(Id, "used", Puzzle.Used != nullptr ? ItoLog::Describe(Puzzle.Used) : "");
		UItoContextState Context = UItoContextState::Get();
		if (Context != nullptr)
		{
			Field(Id, "last_interaction", Context.Interaction != nullptr ? Context.InteractionPlayer + " " + Context.InteractionKind + " on " + ItoLog::Describe(Context.Interaction)
				+ ", " + int(Time::GetRealTimeSeconds() - Context.InteractionTime) + " s ago" : "none");
			Field(Id, "buttons", ItoContext::Join(Context.Buttons, "; "));
			Field(Id, "rejected", ItoContext::Join(Context.Rejections, "; "));
			Field(Id, "last_completed", Context.LastCompleted);
			Field(Id, "piston", Context.PistonState);
			Field(Id, "hose", Context.HoseState);
			Field(Id, "crossing", Context.CrossingState);
			Field(Id, "recovery", Context.Recovery);
			Field(Id, "history", ItoContext::Join(Context.History, " || "));
			Field(Id, "combat_events", ItoContext::Join(Context.CombatEvents, " || "));
			Field(Id, "requested_action", Context.RequestedAction);
			Field(Id, "current_action", Context.CurrentAction);
			Field(Id, "interaction_state", Context.CompanionInteraction);
			Field(Id, "target", Context.ActionTarget);
			Field(Id, "aim", "requested " + Context.RequestedAim + ", actual " + Context.ActualAim);
			Field(Id, "assist_result", Context.AssistResult);
			Field(Id, "assist_failure", Context.AssistFailure);
			Field(Id, "jumps", Context.JumpState);
			Field(Id, "health", Context.HealthState);
			Field(Id, "spinner", Context.SpinnerState);
			Field(Id, "combat_state", Context.CombatState);
		}
		TArray<FString> Authority;
		ItoAuthority::Describe(Authority);
		Field(Id, "authority", ItoContext::Join(Authority, "; "));
		TArray<FString> Gravity;
		ItoGravity::Lines(Gravity);
		Field(Id, "gravity", ItoContext::Join(Gravity, "; "));
		Field(Id, "station_kind", ItoAssist::StationKind());
		Field(Id, "separated_puzzle", ItoAssist::SeparationName());
		Field(Id, "task", ItoAssist::Describe() + ", " + ItoPuzzle::TaskState());
		Field(Id, "companion state", ItoAssist::Activity(ItoContext::RidingPlatform()));
		Field(Id, "station", ItoAssist::DescribeStation());
		Field(Id, "station_held_by", ItoStation::HeldBy(Companion));
		Field(Id, "station_release", ItoAssist::LastStationRelease());
		Field(Id, "companion_goal", CompanionGoal());
		Field(Id, "puzzle_context", ItoStation::DescribePlace(Game::GetMay()) + "; " + ItoStation::DescribePlace(Game::GetCody()));
		Field(Id, "coop_task", ItoCoopTask::Summary());
		Field(Id, "circus", ItoCircus::Describe());
		Field(Id, "minigame", ItoMinigames::Describe());
		Field(Id, "castle_chase", ItoCastleChase::Describe());
		Field(Id, "castle_door", ItoCastleDoors::Describe());
		Field(Id, "castle_combat", ItoCastleCombat::Describe());
		Field(Id, "clock_gate", ItoClockGate::Describe());
		Field(Id, "magnet_coop", ItoMagnetCoop::Describe());
		Field(Id, "crane", ItoCrane::Describe());
		Field(Id, "snow_cannon", ItoSnowCannon::Describe());
		Field(Id, "big_wheel", ItoBigWheel::Describe());
		Field(Id, "magnet_pads", ItoPadRoute::Describe());
		Field(Id, "second_hand", ItoSecondHand::Describe());
		Field(Id, "timber_saw", ItoSaw::Describe());
		Field(Id, "wall_climb", ItoWallClimb::Describe());
		Field(Id, "vortex_pillars", ItoVortex::Describe());
		Field(Id, "rail_hooks", ItoRailHooks::Describe());
		Field(Id, "forest_passages", ItoPassage::Describe());
		Field(Id, "garden", ItoGardenForms::Report());
		Field(Id, "joy_boss", ItoJoy::Describe());
		Field(Id, "attic", ItoAttic::Describe());
		Field(Id, "nightclub", ItoAttic::DescribeClub());
		Field(Id, "grand_finale", ItoAttic::DescribeShow());
		Field(Id, "microphone_chase", ItoMicrophoneChase::Describe());
		Field(Id, "mole_tunnels", ItoGardenForms::CoverReport());
		Field(Id, "mole_chase", ItoGardenForms::ChaseReport());
		Field(Id, "camera", ItoSharedCamera::Describe(Human));
		Field(Id, "shortcuts", ItoControl::GamepadConnected() ? "F-keys with Xbox and PlayStation buttons (a gamepad is assigned to the human)" : "keyboard only");
		Field(Id, "leaf_walk", ItoLeafWalk::Describe());
		Field(Id, "ice_meet", ItoIceMeet::Describe());
		Field(Id, "wind_walk", ItoWindWalk::Describe());
		Field(Id, "player_attraction", "May " + ItoSnowGlobe::AttractionOf(Game::GetMay()) + ", Cody " + ItoSnowGlobe::AttractionOf(Game::GetCody()));
		Field(Id, "regroup_block", ItoAssist::SeparationName().IsEmpty() ? ItoContext::RegroupBlock() : "the pair is apart on purpose: " + ItoAssist::SeparationName());
		Field(Id, "ice_slope", ItoIceRun::Describe());
		Field(Id, "skating", ItoSkate::Describe(Human));
		Field(Id, "cabin", ItoCabin::Describe());
		Field(Id, "swimming", ItoSwim::Describe());
		Field(Id, "moving_walls", ItoDescribeMovingWalls());
		Field(Id, "swing", ItoSwingAssist::Describe());
		Field(Id, "clock_boss", ItoClockBoss::Describe());
		Field(Id, "sequence", ItoInteractiveSequence::Describe());
		Field(Id, "switch_refusal", Human != nullptr ? ItoControl::SwitchRefusal(Human) : "no human character");
		Field(Id, "castle_cheats", "No Spell Cooldown " + (ItoConfig::IsOn(ItoConfig::NoSpellCooldown) ? "on" : "off") + ", Fast Ultimate Recharge "
			+ (ItoConfig::IsOn(ItoConfig::FastUltimateRecharge) ? "on" : "off"));
		Field(Id, "coop_task_result", ItoCoopTask::Result());
		Field(Id, "coop_task_failure", ItoCoopTask::Failure());
		Field(Id, "smart_follow", ItoPuzzle::FollowState());
		Field(Id, "config", ItoConfig::Summary());
		Field(Id, "adapters", "PistonHold, HoseAssist (stages, piston ride, weather vane, manual), ChandelierSpeed 60%, PistonLift, GroundPoundButton pairs, "
			+ "SimultaneousInteraction (a human interaction confirms its two-region partner), HammerNail (virtual nail holds at the motion peak, switches and "
			+ "machines for a human May, May hammers what the human Cody stands on or waits at), ToolboxBoss (phase state machine with confirmed nail impacts, "
			+ "one open padlock per swing and spade placement), SapMatch (May ignites sap a human Cody put on Tree enemies, Cody saps what a human May aims at; "
			+ "confirmed by the batch explosion and the enemy's own damage; orange balls on the boat, ride wasps, lanterns and beetle arena grates), "
			+ "VehicleHealth (Infinite Health absorbs damage on the Tree boat, beetle mount, flying machine and wheel boat, and prevents their crash "
			+ "destructions with a return to the last safe position), Flight (turret gunner and autopilot of the escape plane), Melee (plane fight "
			+ "fighter, fight Infinite Health and Damage Multiplier), BeetleDrive (beetle steering and gap jumps)");
		Field(Id, "combat", ItoSapMatch::Report());
		Field(Id, "combat_context", ItoSapMatch::Context(Human));
		Field(Id, "vehicle", ItoVehicles::Report());
		Field(Id, "vehicle_seats", ItoVehicles::Describe(Human) + "; " + (Human != nullptr ? ItoVehicles::Describe(Human.OtherPlayer) : "no companion"));
		Field(Id, "vehicle_assist", ItoVehicleAssist::Report());
		Field(Id, "hammer_nail", ItoHammerNail::Describe(Human) + "; held " + ItoHammerNail::HeldCount());
		if (Human != nullptr)
		{
			FItoGrindPairRow Grind;
			AActor GrindActor;
			if (ItoMechanisms::NearestGrindMechanism(Human, NearbyReach, Grind, GrindActor))
				Field(Id, "simultaneous_mechanism", ItoLog::Describe(GrindActor) + " at " + ItoLog::Location(GrindActor.ActorLocation) + "; cords "
					+ Grind.FirstCord + " (" + Grind.FirstSpline + "." + Grind.FirstIndex + ") and " + Grind.SecondCord + " (" + Grind.SecondSpline + "."
					+ Grind.SecondIndex + "); one Y activates both through their own region events");
		}
		if (Human != nullptr)
		{
			TArray<FString> Cooperative;
			ItoAssist::ReportedAround(Human.ActorLocation, NearbyReach, Cooperative);
			FString Unsupported = "";
			for (int Index = 0; Index < Cooperative.Num() && Index < 16; ++Index)
			{
				Field(Id, "coop_mechanism", Cooperative[Index]);
				if (Cooperative[Index].Contains(": none: "))
					Unsupported += (Unsupported.IsEmpty() ? "" : " | ") + Cooperative[Index];
			}
			TArray<FString> Known;
			ItoMechanisms::CoopAround(Human.ActorLocation, NearbyReach, Known);
			for (const FString& Line : Known)
			{
				Field(Id, "known_mechanism", Line);
				if (Line.Contains("; solo: none"))
					Unsupported += (Unsupported.IsEmpty() ? "" : " | ") + Line;
			}
			Field(Id, "unsupported_mechanisms", Unsupported.IsEmpty() ? (Known.Num() > 0 ? "none among the catalog mechanisms listed; an actor the catalog does not list is not covered"
				: "none reported near the human") : Unsupported);
		}
		TArray<FString> Weapons;
		ItoHammerNail::Around(Human, NearbyReach, Weapons);
		for (const FString& Line : Weapons)
			Field(Id, "weapon_mechanism", Line);
		if (Human != nullptr)
		{
			TArray<AActor> Near;
			Collect(Near, TSubclassOf<AActor>(APistonLauncher::StaticClass()), Human.ActorLocation);
			Collect(Near, TSubclassOf<AActor>(AVacuumHoseActor::StaticClass()), Human.ActorLocation);
			Collect(Near, TSubclassOf<AActor>(AVacuumChandelier::StaticClass()), Human.ActorLocation);
			Collect(Near, TSubclassOf<AActor>(AGroundPoundButton::StaticClass()), Human.ActorLocation);
			FItoGrindPairRow Grind;
			AActor GrindActor;
			if (ItoMechanisms::NearestGrindMechanism(Human, NearbyReach, Grind, GrindActor))
				Near.AddUnique(GrindActor);
			FString Unadapted = "";
			for (int Index = 0; Index < Near.Num() && Index < 12; ++Index)
			{
				AActor Actor = Near[Index];
				const FString Adapter = ItoPuzzle::AdapterOf(Actor);
				Field(Id, "nearby", ItoLog::Describe(Actor) + " class " + System::GetPathName(Actor.Class) + " at " + ItoLog::Location(Actor.ActorLocation) + ", "
					+ int(Actor.ActorLocation.Distance(Human.ActorLocation)) + " uu; state: " + MechanismState(Actor) + "; adapter: " + (Adapter.IsEmpty() ? "none" : Adapter)
					+ "; catalog: " + Dependencies(Actor));
				if (Adapter.IsEmpty() || Adapter.StartsWith("none"))
					Unadapted += (Unadapted.IsEmpty() ? "" : ", ") + Actor.Name.ToString();
			}
			Field(Id, "without_adapter", Unadapted);
		}
		if (Context != nullptr)
			Field(Id, "events", ItoContext::Join(Context.Events, " || "));
	}

	void StartCapture(UItoReportState State)
	{
		WriteContext(State);
		State.SavedDelegate = System::GetConsoleVariableIntValue(DelegateVariable);
		// A bound screenshot delegate takes the image instead of the file writer when this variable is on.
		if (State.SavedDelegate != 0)
			Console::SetConsoleVariableInt(DelegateVariable, 0);
		const FString Command = "Shot -showui -nosuffix filename=" + State.Id;
		System::ExecuteConsoleCommand(Command);
		State.ShotAt = Time::GetRealTimeSeconds();
		State.Stage = EItoReportStage::Capturing;
		ItoLog::Info("Report", State.Id + " screenshot requested with \"" + Command + "\" (game window with UI, into the game's screenshot folder); " + DelegateVariable + " was " + State.SavedDelegate);
	}

	// Only the name: the folder holds the Windows user name, and the launcher knows it.
	FString ShotFile(FString Id)
	{
		const FString Directory = Paths::ScreenShotDir();
		if (Paths::FileExists(Directory + Id + ".png"))
			return Id + ".png";
		if (Paths::FileExists(Directory + Id + "00000.png"))
			return Id + "00000.png";
		return "";
	}

	void Finish(UItoReportState State, bool bShot, FString Detail)
	{
		if (State.SavedDelegate > 0)
			Console::SetConsoleVariableInt(DelegateVariable, State.SavedDelegate);
		const FString Id = State.Id;
		State.Stage = EItoReportStage::Idle;
		if (bShot)
		{
			Field(Id, "end", "screenshot ok " + Detail);
			ItoContext::SetReport(Id, "saved");
			ItoContext::ShowToast("Puzzle report " + Id + " saved", 4.f);
		}
		else
		{
			Field(Id, "end", "screenshot failed " + Detail);
			ItoLog::Warning("Report", Id + " has no screenshot: " + Detail + "; the text report is kept");
			ItoContext::SetReport(Id, "saved without screenshot");
			ItoContext::ShowToast("Puzzle report " + Id + " saved without screenshot", 5.f);
		}
	}

	// Driven by the HUD widget's tick, which keeps running while the report waits for frames.
	void Tick()
	{
		UItoReportState State = UItoReportState::Get();
		if (State == nullptr || State.Stage == EItoReportStage::Idle)
			return;
		const float Now = Time::GetRealTimeSeconds();
		if (State.Stage == EItoReportStage::WaitingForHud)
		{
			if (Now - State.RequestedAt >= HudSettle && int(Time::GetFrameNumber()) - State.RequestFrame >= HudFrames)
				StartCapture(State);
			return;
		}
		const FString File = ShotFile(State.Id);
		if (!File.IsEmpty())
			Finish(State, true, File);
		else if (Now - State.ShotAt > ShotTimeout)
			Finish(State, false, "no file in the game's screenshot folder after " + int(ShotTimeout) + " s");
	}
}
