// A const value cannot bind to a non-const reference parameter.
class UItoFixtureConstReference : UObject
{
	void Fill(int& Out) { Out = 1; }

	void Run()
	{
		const int Fixed = 1;
		Fill(Fixed); // EXPECT-ERROR
	}
}
