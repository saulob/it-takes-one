// A local variable that hides a property of its class compiles with a warning.
class UItoFixtureShadowedProperty : UObject
{
	AActor Fan;

	void Run(AActor Held)
	{
		AActor Fan = Held; // EXPECT-WARNING
	}
}
