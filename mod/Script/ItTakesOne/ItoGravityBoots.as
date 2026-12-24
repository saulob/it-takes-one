import ItTakesOne.ItoGravity;
import Cake.LevelSpecific.PlayRoom.SpaceStation.GravityBoots.GravityBootsComponent;

// Import only where the boots' own imports never lead (tools/import_graph.py): through the footstep audio they reach ItoCoopTask.
namespace ItoGravityBoots
{
	void Track(AHazePlayerCharacter Player)
	{
		if (Player != nullptr && Player.IsMay())
			ItoGravity::NoteBoots(Player, UGravityBootsComponent::Get(Player) != nullptr);
	}
};
