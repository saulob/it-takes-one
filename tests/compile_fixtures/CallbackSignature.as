// A broadcast must match the event's declared signature.
event void FItoFixtureSignal(int Value);

class UItoFixtureCallbackSignature : UObject
{
	FItoFixtureSignal Signal;

	void Run(AActor Target)
	{
		Signal.Broadcast(Target); // EXPECT-ERROR
	}
}
