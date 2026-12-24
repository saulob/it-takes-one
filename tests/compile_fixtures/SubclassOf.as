// StaticClass() is a UClass and does not convert to TSubclassOf<AActor>.
class UItoFixtureSubclassOf : UObject
{
	void Collect(TSubclassOf<AActor> Class) {}

	void Run()
	{
		Collect(AActor::StaticClass()); // EXPECT-ERROR
	}
}
