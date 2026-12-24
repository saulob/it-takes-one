// The second branch of a ternary must convert to the type of the first.
class UItoFixtureTernary : UObject
{
	void Run(AHazePlayerCharacter Player, AActor Target, int Count)
	{
		AActor Picked = Count > 0 ? Player : Target; // EXPECT-ERROR
	}
}
