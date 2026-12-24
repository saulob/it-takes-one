// Haze characters are not pawns: GetController is bound only on APawn.
class UItoFixtureGetController : UObject
{
	void Run(AHazePlayerCharacter Player)
	{
		AController Controller = Player.GetController(); // EXPECT-ERROR
	}
}
