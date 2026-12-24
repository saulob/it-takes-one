// IsValid lives in the System namespace.
class UItoFixtureIsValidNamespace : UObject
{
	void Run(AActor Target)
	{
		bool bValid = IsValid(Target); // EXPECT-ERROR
	}
}
