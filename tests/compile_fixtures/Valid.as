// Control: compiles; proves the fixture folder is compiled without blanket errors.
event void FItoFixtureValidSignal(int Value);

class UItoFixtureValid : UObject
{
	AActor Fan;
	FItoFixtureValidSignal Signal;

	void Collect(TSubclassOf<AActor> Class) {}
	void Fill(int& Out) { Out = 1; }

	void Run(AHazePlayerCharacter Player, AActor Target, int Count)
	{
		AHazeActor Haze = Cast<AHazeActor>(Target);
		bool bDisabled = Haze != nullptr && Haze.IsActorDisabled();
		AActor Picked = Count > 0 ? Target : Player;
		Collect(TSubclassOf<AActor>(AActor::StaticClass()));
		int Free = 0;
		Fill(Free);
		Signal.Broadcast(Free);
		if (System::IsValid(Picked) && !bDisabled)
			Fan = Picked;
	}
}
