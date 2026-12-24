import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import ItTakesOne.ItoAssist;
import ItTakesOne.ItoCoop;
import ItTakesOne.ItoMechanisms;
import ItTakesOne.ItoSnowGlobe;
import ItTakesOne.ItoMagnetCoop;
import ItTakesOne.ItoPerch;
import ItTakesOne.ItoGardenPlant;
import ItTakesOne.ItoJoy;
import ItTakesOne.ItoAttic;
import Cake.LevelSpecific.Clockwork.TimeControlMechanic.TimeControlComponent;
import Cake.LevelSpecific.Clockwork.TimeControlMechanic.TimeControlLinkedActor;
import Cake.LevelSpecific.Clockwork.LeaveCloneMechanic.PlayerTimeSequenceComponent;
import Vino.PressurePlate.PressurePlate;
import Vino.Buttons.GroundPoundButton;
import Vino.Movement.Components.MovementComponent;
import Vino.PlayerHealth.PlayerHealthStatics;

namespace ItoStation
{
	const float CoopReach = 1200.f;
	const float CoopHeight = 400.f;
	const float TargetReach = 2500.f;
	const float AreaReach = 3000.f;
	const float AreaHeight = 1500.f;
	const int PlaceDepth = 4;
	const float FinishedSettle = 3.f;
	const FString ContextKind = "Context";
	const FString CoopKind = "Coop";
	const FString AreaKind = "PuzzleArea";
	const FString SeparatedKind = "Separated";
	const FString MagnetKind = "MagnetHold";
	const FString RideKind = "Ride";
	const FString PerchKind = "Perch";
	const FString WaitingInside = "Waiting Inside";
	const FString WaitingOutside = "Waiting Outside";

	float Flat(AHazePlayerCharacter Player, FVector Center)
	{
		return Math::ConstrainVectorToPlane(Player.ActorLocation - Center, FVector::UpVector).Size();
	}

	// A puzzle worked from two places at once (one reads, the other acts), reported by its own actor while it is unsolved.
	// Whoever is inside the region stays inside and whoever is outside stays outside: the companion never crosses on its own.
	void Separate(UObject Puzzle, FString Family, FString Name, FVector Center, float Inside, float Area)
	{
		AHazePlayerCharacter Human = ItoSolo::GetHuman();
		AHazePlayerCharacter Companion = ItoSolo::GetCompanion();
		if (Human == nullptr || Companion == nullptr || !ItoSolo::ShouldAdapt(Puzzle, Family))
			return;
		const float HumanAt = Flat(Human, Center);
		const float CompanionAt = Flat(Companion, Center);
		if (HumanAt > Area && CompanionAt > Area)
			return;
		ItoAssist::NoteSeparation(Puzzle, Name);
		const bool bCompanionInside = CompanionAt < Inside;
		if (bCompanionInside == (HumanAt < Inside) || IsPlayerDead(Companion))
			return;
		// The same anchor only refreshes the reason (a switch left a generic one); a new holder takes the position.
		ItoAssist::HoldPosition(Companion, Puzzle, (bCompanionInside ? WaitingInside + ": the human works the buttons outside" : WaitingOutside
			+ ": the human reads the clocks inside") + " (" + Name + ")", false, SeparatedKind);
	}

	// The puzzle's own completion, or a restart: the pair is free to regroup.
	void EndSeparate(UObject Puzzle, FString Why)
	{
		ItoAssist::EndSeparation(Puzzle, Why);
	}

	// The character the human leaves at a puzzle step keeps that spot as the companion; anywhere else it follows as before.
	void LeaveBehind(AHazePlayerCharacter Left)
	{
		if (Left == nullptr || !ItoSolo::IsSessionActive() || IsPlayerDead(Left))
			return;
		UObject Anchor;
		FString Kind = "";
		const FString Why = PuzzleStep(Left, Anchor, Kind);
		if (Why.IsEmpty())
		{
			ItoAssist::LeavePosition("the human switched characters away from any puzzle step");
			ItoLog::Info("Station", ItoLog::PlayerName(Left) + " left at " + ItoLog::Location(Left.ActorLocation) + " with no puzzle step in reach; it follows");
			return;
		}
		ItoAssist::HoldPosition(Left, Anchor, Why, true, Kind);
	}

	FString PuzzleStep(AHazePlayerCharacter Left, UObject& OutAnchor, FString& OutKind)
	{
		if (ItoGardenPlant::IsSneakyBush(Left.OtherPlayer) || ItoJoy::IsFight() || ItoAttic::IsBusy())
			return "";
		// A rider's place is on its own frog, which its adapter drives on; the partner's frog is no position to keep.
		AActor Mount;
		if (ItoCoop::SeatOf(Left, Mount) == ItoCoop::FrogRider)
			return "";
		UObject Apart = ItoAssist::SeparatedPuzzle();
		if (Apart != nullptr)
		{
			OutAnchor = Apart;
			OutKind = SeparatedKind;
			return "kept apart for the separated puzzle " + ItoAssist::SeparationName();
		}
		UHazeMovementComponent Move = UHazeMovementComponent::Get(Left);
		AActor Floor = Move != nullptr && Move.IsGrounded() ? Move.DownHit.Actor : nullptr;
		AActor Support = TimeSupport(Floor);
		if (Support != nullptr)
		{
			OutAnchor = Support;
			OutKind = "TimeSupport";
			return "standing on the time-controlled " + ItoLog::Describe(Support) + " (lift, platform or launch pad)";
		}
		AActor Magnet = ItoSnowGlobe::MagnetOf(Left);
		if (Magnet != nullptr)
		{
			OutAnchor = Magnet;
			OutKind = MagnetKind;
			return "holding the magnet of " + ItoLog::Describe(Magnet);
		}
		AActor Pad = ItoPerch::PadOf(Left);
		if (Pad != nullptr)
		{
			OutAnchor = Pad;
			OutKind = PerchKind;
			return "hanging on the magnet pad " + ItoLog::Describe(Pad);
		}
		AActor Carrier = ItoMagnetCoop::CarrierOf(Floor);
		if (Carrier != nullptr)
		{
			OutAnchor = Carrier;
			OutKind = RideKind;
			return "riding " + ItoLog::Describe(Carrier);
		}
		if (Cast<APressurePlate>(Floor) != nullptr)
		{
			OutAnchor = Floor;
			OutKind = "Plate";
			return "standing on the pressure plate " + ItoLog::Describe(Floor);
		}
		if (Cast<AGroundPoundButton>(Floor) != nullptr)
		{
			OutAnchor = Floor;
			OutKind = "Button";
			return "standing on the button " + ItoLog::Describe(Floor);
		}
		if (Left.IsCody())
		{
			UTimeControlComponent TimeComp = UTimeControlComponent::Get(Left);
			UTimeControlActorComponent Target = TimeComp != nullptr ? TimeComp.GetLockedOnComponent() : nullptr;
			if (Target == nullptr && TimeComp != nullptr)
				Target = TimeComp.GetCurrentTargetComponent();
			if (Target != nullptr && Target.Owner != nullptr && Target.Owner.ActorLocation.Distance(Left.ActorLocation) < TargetReach)
			{
				OutAnchor = Target.Owner;
				OutKind = "TimeTarget";
				return "at the time-control station of " + ItoLog::Describe(Target.Owner);
			}
		}
		else
		{
			UTimeControlSequenceComponent Sequence = UTimeControlSequenceComponent::Get(Left);
			if (Sequence != nullptr && Sequence.IsCloneActive())
			{
				OutKind = "Clone";
				return "May's clone is placed for this step";
			}
		}
		const FString Shared = SharedContext(Left, OutAnchor, OutKind);
		if (!Shared.IsEmpty())
			return Shared;
		AActor Piece;
		AActor Area = TimePuzzleArea(Left.ActorLocation, Piece);
		if (Area != nullptr)
		{
			OutAnchor = Area;
			OutKind = AreaKind;
			return "in the time puzzle of " + ItoLog::Describe(Area) + " (" + Piece.Name.ToString() + " still runs on Cody's time control)";
		}
		FItoCoopClassRow Row;
		AActor Coop = ItoMechanisms::NearestCoop(Left.ActorLocation, CoopReach, CoopHeight, Row);
		if (ItoAssist::IsFinished(Coop))
			Coop = nullptr;
		if (Coop != nullptr)
		{
			OutAnchor = Coop;
			OutKind = CoopKind;
			return "next to the co-op mechanism " + ItoLog::Describe(Coop) + " (" + Row.Dependency + ")";
		}
		return "";
	}

	// The real end of the step a station serves; empty while it is still needed. Distance is never such an end.
	FString Ended(AHazePlayerCharacter Holder)
	{
		const FString Kind = ItoAssist::StationKind();
		UObject Anchor = ItoAssist::StationAnchor();
		if (Kind == "Clone" && !CloneActive(Holder))
			return "May's clone was used or removed";
		if (Kind == SeparatedKind && ItoAssist::SeparatedPuzzle() != Anchor)
			return "the separated puzzle is complete or no longer loaded";
		if (Kind == MagnetKind && ItoSnowGlobe::MagnetOf(Holder) != Anchor)
			return "its magnet let go of the mechanism";
		if (Kind == PerchKind && ItoPerch::PadOf(Holder) != Anchor)
			return "it left the magnet pad";
		APressurePlate Plate = Cast<APressurePlate>(Anchor);
		if (Plate != nullptr && Plate.ItoPuzzleSolved())
			return "the plate puzzle of " + Plate.Name.ToString() + " is solved";
		AActor Actor = Cast<AActor>(Anchor);
		UTimeControlActorComponent Time = Actor != nullptr ? UTimeControlActorComponent::Get(Actor) : nullptr;
		if (Time != nullptr && (Kind == "TimeTarget" || Kind == "TimeStep" || Kind == ContextKind || Kind == AreaKind) && Time.IsTimeControlDisabled())
			return "the time object " + Actor.Name.ToString() + " is done";
		if (FollowsMechanism(Kind))
		{
			const FString Result = ItoAssist::FinishedResult(Anchor, FinishedSettle);
			if (!Result.IsEmpty())
				return ItoAssist::StationShortName() + " is done: " + Result;
		}
		if (FollowsMechanism(Kind) || Kind == AreaKind || Kind == RideKind || Kind == PerchKind)
			return MovedOn(Holder, Actor);
		return "";
	}

	// Kept for a mechanism's sake alone: nothing under the holder or in its hands keeps the puzzle going.
	bool FollowsMechanism(FString Kind)
	{
		return Kind == ContextKind || Kind == CoopKind;
	}

	// What still keeps the station, for the report.
	FString HeldBy(AHazePlayerCharacter Holder)
	{
		if (!ItoAssist::HasStation())
			return "";
		const FString Kind = ItoAssist::StationKind();
		const FString Place = ItoAssist::StationShortName();
		if (Kind == "Clone")
			return "May's clone is still placed; ends when it is used or removed";
		if (Kind == SeparatedKind)
			return "the separated puzzle " + ItoAssist::SeparationName() + " is still unsolved; ends with its own completion";
		if (Kind == MagnetKind)
			return "the magnet still holds " + Place + "; ends when it lets go";
		if (Kind == "Plate")
			return Place + " still needs the weight; ends when the plate puzzle is solved";
		if (Kind == "TimeTarget" || Kind == "TimeSupport" || Kind == AreaKind)
			return Place + " still answers to the time control; ends when the level switches it off";
		if (Kind == RideKind || Kind == PerchKind)
			return "still on " + Place + "; ends when it leaves it or the human reaches another room";
		if (!FollowsMechanism(Kind))
			return "ends with the puzzle, a launch or the companion command";
		if (ItoAssist::Owns(ItoAssist::StationAnchor()))
			return Place + " is being worked (" + ItoAssist::CurrentFamily() + "); ends when the task confirms";
		if (ItoAssist::IsFinished(ItoAssist::StationAnchor()))
			return Place + " is finished; ends in a moment";
		return Place + " has not confirmed its end and the human is still in its room; ends with either";
	}

	// The other character's task or position belongs to the puzzle the human is working, so the one left behind shares it.
	FString SharedContext(AHazePlayerCharacter Left, UObject& OutAnchor, FString& OutKind)
	{
		AHazePlayerCharacter Partner = Left.OtherPlayer;
		UObject Task = ItoAssist::CurrentMechanism();
		if (ItoAssist::IsBusy() && ItoAssist::OwnerPlayer() == Partner && Task != nullptr && !ItoAssist::IsFinished(Task))
		{
			OutAnchor = Task;
			OutKind = ContextKind;
			return "the human works " + ItoLog::Describe(Task) + " with " + ItoLog::PlayerName(Partner) + " (" + ItoAssist::CurrentFamily() + ")";
		}
		if (!ItoAssist::HoldsPosition(Partner) || !SharesPuzzle(ItoAssist::StationKind()) || ItoAssist::IsFinished(ItoAssist::StationAnchor()))
			return "";
		OutAnchor = ItoAssist::StationAnchor();
		OutKind = ContextKind;
		return "same puzzle as " + ItoLog::PlayerName(Partner) + "'s position at " + ItoAssist::StationShortName() + " (" + ItoAssist::StationKind() + ")";
	}

	// A position near a co-op mechanism only is no puzzle of its own; every other kind comes from a real puzzle step.
	bool SharesPuzzle(FString Kind)
	{
		return !Kind.IsEmpty() && Kind != "Coop" && Kind != "Spot";
	}

	// Clockwork time puzzles: the nearest object Cody can still drive; its linked volume, when it has one, is the puzzle.
	AActor TimePuzzleArea(FVector Location, AActor& OutPiece)
	{
		OutPiece = nullptr;
		TArray<AActor> Actors;
		Gameplay::GetAllActorsOfClass(AHazeActor::StaticClass(), Actors);
		float Best = AreaReach;
		for (AActor Actor : Actors)
		{
			if (!System::IsValid(Actor) || FMath::Abs(Actor.ActorLocation.Z - Location.Z) > AreaHeight || Cast<ATimeControlLinkedActorsVolume>(Actor) != nullptr)
				continue;
			const float Flat = Math::ConstrainVectorToPlane(Actor.ActorLocation - Location, FVector::UpVector).Size();
			if (Flat >= Best)
				continue;
			UTimeControlActorComponent Time = UTimeControlActorComponent::Get(Actor);
			if (Time == nullptr || Time.IsTimeControlDisabled())
				continue;
			Best = Flat;
			OutPiece = Actor;
		}
		if (OutPiece == nullptr)
			return nullptr;
		AHazeActor Master = UTimeControlActorComponent::Get(OutPiece).LinkedMaster;
		if (Master != nullptr)
			return Master;
		return OutPiece;
	}

	// The human reaching another room is a real move to the next step; distance alone never is.
	FString MovedOn(AHazePlayerCharacter Holder, AActor Anchor)
	{
		AHazePlayerCharacter Human = Holder.OtherPlayer;
		UHazeMovementComponent Move = UHazeMovementComponent::Get(Human);
		AActor Floor = Move != nullptr && Move.IsGrounded() ? Move.DownHit.Actor : nullptr;
		const FString There = RoomOf(Anchor);
		const FString Here = RoomOf(Floor);
		if (There.IsEmpty() || Here.IsEmpty() || There == Here || Human.ActorLocation.Distance(Holder.ActorLocation) < AreaReach)
			return "";
		if (SamePlace(There, Here))
			return "";
		return "the human moved on to " + Here;
	}

	// Two sublevels can be one place: the town's backdrop, its crane package and the town itself are loaded and played together.
	bool SamePlace(FString There, FString Here)
	{
		return There == Here || PlaceOf(There) == PlaceOf(Here);
	}

	// A room with both gameplay and geometry loaded is a place of its own; a package or a backdrop has only one of them and belongs to
	// the place it is named after.
	FString PlaceOf(FString Room)
	{
		FString Place = Room;
		for (int Depth = 0; Depth < PlaceDepth; ++Depth)
		{
			if (IsLevelLoaded(Place + "_BP") && IsLevelLoaded(Place + "_Geo"))
				return Place;
			const int Cut = Place.Find("_", SearchDir = ESearchDir::FromEnd);
			if (Cut < 0 || Cut < Place.Find("/", SearchDir = ESearchDir::FromEnd))
				return Room;
			Place = Place.Left(Cut);
		}
		return Room;
	}

	bool IsLevelLoaded(FString Package)
	{
		const int Slash = Package.Find("/", SearchDir = ESearchDir::FromEnd);
		return Slash >= 0 && FindObject(nullptr, Package + "." + Package.RightChop(Slash + 1)) != nullptr;
	}

	FString DescribePlace(AHazePlayerCharacter Character)
	{
		UHazeMovementComponent Move = UHazeMovementComponent::Get(Character);
		AActor Floor = Move != nullptr && Move.IsGrounded() ? Move.DownHit.Actor : nullptr;
		if (Floor == nullptr)
			return ItoLog::PlayerName(Character) + " off the ground";
		const FString Room = RoomOf(Floor);
		return ItoLog::PlayerName(Character) + " in " + (Room.IsEmpty() ? "a shared sublevel" : PlaceOf(Room)) + " (floor of " + ItoMechanisms::PackageOf(Floor) + ")";
	}

	// One room of a section: its gameplay and geometry sublevels share a name ("SpaceStation_Bowl" for _BP and _Geo). The shared
	// collision, lighting and audio sublevels span every room of a section and name none.
	FString RoomOfPath(FString Path)
	{
		if (!Path.StartsWith("/Game/Maps/"))
			return "";
		const int Dot = Path.Find(".");
		const FString Package = Dot < 0 ? Path : Path.Left(Dot);
		if (Package.EndsWith("_BP"))
			return Package.LeftChop(3);
		if (Package.EndsWith("_Geo"))
			return Package.LeftChop(4);
		return "";
	}

	FString RoomOf(AActor Actor)
	{
		return Actor != nullptr ? RoomOfPath(System::GetPathName(Actor)) : "";
	}

	bool CloneActive(AHazePlayerCharacter Holder)
	{
		AHazePlayerCharacter May = Holder.IsMay() ? Holder : Holder.OtherPlayer;
		UTimeControlSequenceComponent Sequence = UTimeControlSequenceComponent::Get(May);
		return Sequence != nullptr && Sequence.IsCloneActive();
	}

	// A lift or platform under the character, or the actor it is attached to, moved by a time component.
	AActor TimeSupport(AActor Floor)
	{
		AActor Actor = Floor;
		for (int Depth = 0; Actor != nullptr && Depth < 4; Depth++)
		{
			if (UTimeControlActorComponent::Get(Actor) != nullptr)
				return Actor;
			Actor = Actor.GetAttachParentActor();
		}
		return nullptr;
	}
}
