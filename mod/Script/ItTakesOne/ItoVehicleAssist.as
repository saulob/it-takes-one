import ItTakesOne.ItoLog;
import ItTakesOne.ItoContext;

class UItoVehicleAssistState : UObjectTickable
{
	TMap<FString, FString> Values;
	TMap<FString, FString> Logged;
	int Shots = 0;
	int Impacts = 0;
	int Destroyed = 0;
	int Attacks = 0;
	int Landed = 0;
	int Dodges = 0;
	int Jumps = 0;
	int Recoveries = 0;
};

namespace UItoVehicleAssistState
{
	UItoVehicleAssistState Get()
	{
		return Cast<UItoVehicleAssistState>(Game::GetSingleton(UItoVehicleAssistState::StaticClass()));
	}
};

// Shared telemetry of the cooperative vehicle adapters, shown on the debug HUD and in puzzle reports. A field is logged
// when it changes (rate limited per field), never per frame.
namespace ItoVehicleAssist
{
	const FString Vehicle = "Vehicle";
	const FString Pilot = "Pilot";
	const FString Gunner = "Gunner";
	const FString Camera = "Camera";
	const FString Autopilot = "Autopilot";
	const FString Objective = "Next Objective";
	const FString Obstacle = "Obstacle";
	const FString Target = "Target";
	const FString Fight = "Fight";
	const FString Attack = "Attack";
	const FString Impact = "Impact";
	const FString Health = "Health";
	const FString FightHealth = "Fight Health";
	const FString Failure = "Assist Failure";

	TArray<FString> Fields()
	{
		TArray<FString> Out;
		Out.Add(Vehicle);
		Out.Add(Pilot);
		Out.Add(Gunner);
		Out.Add(Camera);
		Out.Add(Autopilot);
		Out.Add(Objective);
		Out.Add(Obstacle);
		Out.Add(Target);
		Out.Add(Fight);
		Out.Add(Attack);
		Out.Add(Impact);
		Out.Add(Health);
		Out.Add(FightHealth);
		Out.Add(Failure);
		return Out;
	}

	void Set(FString Field, FString Value)
	{
		UItoVehicleAssistState State = UItoVehicleAssistState::Get();
		if (State == nullptr)
			return;
		FString Old;
		if (State.Values.Find(Field, Old) && Old == Value)
			return;
		State.Values.Add(Field, Value);
		UItoContextState Context = UItoContextState::Get();
		if (Context != nullptr)
			ItoContext::Changed(Context);
		const FString Shape = WithoutNumbers(Value);
		FString LoggedShape;
		if (Value.IsEmpty() || (State.Logged.Find(Field, LoggedShape) && LoggedShape == Shape))
			return;
		State.Logged.Add(Field, Shape);
		ItoLog::Limited("vehicle-assist:" + Field, 1.f, "VehicleAssist", Field + ": " + Value);
	}

	// Distances, speeds and angles change every frame; the log follows the state, not the numbers.
	FString WithoutNumbers(FString Value)
	{
		const FString Digits = "0123456789";
		FString Out = "";
		for (int Index = 0; Index < Value.Len(); Index++)
		{
			const FString Char = Value.Mid(Index, 1);
			if (!Digits.Contains(Char))
				Out += Char;
		}
		return Out;
	}

	FString Value(FString Field)
	{
		UItoVehicleAssistState State = UItoVehicleAssistState::Get();
		FString Found;
		if (State != nullptr && State.Values.Find(Field, Found))
			return Found;
		return "";
	}

	void Fail(FString Why)
	{
		Set(Failure, Why);
	}

	void Clear(FString Field)
	{
		Set(Field, "");
	}

	void Count(FString Counter)
	{
		UItoVehicleAssistState State = UItoVehicleAssistState::Get();
		if (State == nullptr)
			return;
		if (Counter == "shot")
			State.Shots += 1;
		else if (Counter == "impact")
			State.Impacts += 1;
		else if (Counter == "destroyed")
			State.Destroyed += 1;
		else if (Counter == "attack")
			State.Attacks += 1;
		else if (Counter == "landed")
			State.Landed += 1;
		else if (Counter == "dodge")
			State.Dodges += 1;
		else if (Counter == "jump")
			State.Jumps += 1;
		else if (Counter == "recovery")
			State.Recoveries += 1;
	}

	FString Counters()
	{
		UItoVehicleAssistState State = UItoVehicleAssistState::Get();
		if (State == nullptr)
			return "";
		return "shots " + State.Shots + ", impacts " + State.Impacts + ", destroyed " + State.Destroyed + ", attacks " + State.Attacks + ", landed "
			+ State.Landed + ", dodges " + State.Dodges + ", jumps " + State.Jumps + ", recoveries " + State.Recoveries;
	}

	// Lines for the HUD: only while a vehicle is in use, only the fields that have a value.
	void Lines(TArray<FString>& Out)
	{
		if (Value(Vehicle).IsEmpty())
			return;
		for (FString Field : Fields())
		{
			const FString Text = Value(Field);
			if (!Text.IsEmpty())
				Out.Add(Field + ": " + Text);
		}
	}

	FString Report()
	{
		FString Text = "";
		for (FString Field : Fields())
		{
			const FString Entry = Value(Field);
			if (!Entry.IsEmpty())
				Text += Field + " = " + Entry + "; ";
		}
		return Text + Counters();
	}
}
