// IsActorDisabled is a mixin of AHazeActor, not of AActor.
class UItoFixtureIsActorDisabled : UObject
{
	void Run(AActor Target)
	{
		bool bDisabled = Target.IsActorDisabled(); // EXPECT-ERROR
	}
}
