import ItTakesOne.ItoBuildConfig;
import ItTakesOne.ItoLog;

struct FItoOption
{
	FString Key;
	FString Category;
	FString Label;
	FString Variable;
	TArray<int> Steps;
	int Default = 0;
	bool bToggle = false;
	int Scale = 1;
	FString Unit = "";
	// Menu text of each step, in step order; empty shows the number.
	TArray<FString> StepLabels;
};

class UItoConfigState : UObjectTickable
{
	TArray<FItoOption> Options;
	TMap<FString, int> Applied;
};

namespace UItoConfigState
{
	UItoConfigState Get()
	{
		return Cast<UItoConfigState>(Game::GetSingleton(UItoConfigState::StaticClass()));
	}
};

// Central registry of the settings that can change while the game runs, shared by the settings files, shortcuts and menu.
namespace ItoConfig
{
	const FString InfiniteJump = "InfiniteJump";
	const FString JumpHeight = "JumpHeight";
	const FString AirDash = "AirDash";
	const FString MoveSpeed = "MoveSpeed";
	const FString Noclip = "Noclip";
	const FString InfiniteSpinnerFlight = "InfiniteSpinnerFlight";
	const FString InfiniteHealth = "InfiniteHealth";
	const FString DamageMultiplier = "DamageMultiplier";
	const FString NoSpellCooldown = "NoSpellCooldown";
	const FString FastUltimateRecharge = "FastUltimateRecharge";
	const FString AutoCompanion = "AutoCompanion";
	const FString SmartFollow = "SmartFollow";
	const FString DisableMoleDetection = "DisableMoleDetection";
	// The exploration reference of the walking follow; not an option, so no stored value can move it.
	const int AwayDistanceReference = 450;
	const FString DebugHud = "DebugHud";

	FItoOption Toggle(FString Category, FString Key, FString Label, int Default)
	{
		FItoOption Option;
		Option.Category = Category;
		Option.Key = Key;
		Option.Label = Label;
		Option.Variable = "ItTakesOne." + Key;
		Option.Steps.Add(0);
		Option.Steps.Add(1);
		Option.Default = Default;
		Option.bToggle = true;
		return Option;
	}

	FItoOption Choice(FString Category, FString Key, FString Label, TArray<int> Steps, int Default, FString Unit, int Scale = 1)
	{
		FItoOption Option;
		Option.Category = Category;
		Option.Key = Key;
		Option.Label = Label;
		Option.Variable = "ItTakesOne." + Key;
		Option.Steps = Steps;
		Option.Default = Default;
		Option.Unit = Unit;
		Option.Scale = Scale;
		return Option;
	}

	TArray<int> Range(int First, int Last)
	{
		TArray<int> Steps;
		for (int Value = First; Value <= Last; ++Value)
			Steps.Add(Value);
		return Steps;
	}

	TArray<int> Values(int A, int B, int C, int D)
	{
		TArray<int> Steps;
		Steps.Add(A);
		Steps.Add(B);
		Steps.Add(C);
		Steps.Add(D);
		return Steps;
	}

	UItoConfigState State()
	{
		UItoConfigState Config = UItoConfigState::Get();
		if (Config == nullptr || Config.Options.Num() > 0)
			return Config;
		Config.Options.Add(Toggle("MOVEMENT", InfiniteJump, "Infinite Jump", 0));
		Config.Options.Add(Choice("MOVEMENT", JumpHeight, "Jump Height", Range(1, 5), 1, "x"));
		Config.Options.Add(Choice("MOVEMENT", AirDash, "Air Dash Multiplier", Range(1, 4), 1, "x"));
		Config.Options.Add(Choice("MOVEMENT", MoveSpeed, "Movement Speed", Values(100, 150, 200, 300), 100, "x", 100));
		Config.Options.Add(Toggle("MOVEMENT", Noclip, "Walk Through Walls (No Clip)", 0));
		Config.Options.Add(Toggle("MOVEMENT", InfiniteSpinnerFlight, "Infinite Spinner Flight (Hopscotch)", 0));
		Config.Options.Add(Toggle("MOVEMENT", DisableMoleDetection, "Disable Mole Detection (Garden)", 0));
		Config.Options.Add(Toggle("PLAYER", InfiniteHealth, "Infinite Health", 0));
		Config.Options.Add(DamageFactor());
		Config.Options.Add(Toggle("PLAYER", NoSpellCooldown, "No Spell Cooldown (Dungeon Crawler)", 0));
		Config.Options.Add(Toggle("PLAYER", FastUltimateRecharge, "Fast Ultimate Recharge (Dungeon Crawler)", 0));
		return Config;
	}

	FItoOption DamageFactor()
	{
		TArray<int> Factors = Values(1, 2, 3, 5);
		Factors.Add(10);
		Factors.Add(20);
		Factors.Add(50);
		Factors.Add(100);
		FItoOption Damage = Choice("PLAYER", DamageMultiplier, "Damage Multiplier", Factors, 1, "x");
		for (int Factor : Factors)
			Damage.StepLabels.Add("" + Factor + "x" + (Factor == 1 ? " (Default)" : ""));
		return Damage;
	}

	bool Find(FString Key, FItoOption& OutOption)
	{
		UItoConfigState Config = State();
		if (Config == nullptr)
			return false;
		for (const FItoOption& Option : Config.Options)
		{
			if (Option.Key == Key)
			{
				OutOption = Option;
				return true;
			}
		}
		return false;
	}

	int RawValue(FString Key)
	{
		if (Key == InfiniteJump)
			return CVar_ItoInfiniteJump.GetInt();
		if (Key == JumpHeight)
			return CVar_ItoJumpHeight.GetInt();
		if (Key == AirDash)
			return CVar_ItoAirDash.GetInt();
		if (Key == MoveSpeed)
			return CVar_ItoMoveSpeed.GetInt();
		if (Key == Noclip)
			return CVar_ItoNoclip.GetInt();
		if (Key == InfiniteSpinnerFlight)
			return CVar_ItoInfiniteSpinnerFlight.GetInt();
		if (Key == InfiniteHealth)
			return CVar_ItoInfiniteHealth.GetInt();
		if (Key == DamageMultiplier)
			return CVar_ItoDamageMultiplier.GetInt();
		if (Key == NoSpellCooldown)
			return CVar_ItoNoSpellCooldown.GetInt();
		if (Key == FastUltimateRecharge)
			return CVar_ItoFastUltimateRecharge.GetInt();
		if (Key == AutoCompanion)
			return CVar_ItoAutoCompanion.GetInt();
		if (Key == SmartFollow)
			return CVar_ItoSmartFollow.GetInt();
		if (Key == DisableMoleDetection)
			return CVar_ItoDisableMoleDetection.GetInt();
		if (Key == DebugHud)
			return CVar_ItoDebugHud.GetInt();
		return 0;
	}

	bool IsAutomation(FString Key)
	{
		return Key == AutoCompanion || Key == SmartFollow;
	}

	// Automatic Companion and Smart Follow belong to the solo mode and are not options. Their variables count only under the
	// development switch, so a stored 0 from an older setup never turns the companion off.
	bool AutomationOn(int Stored, bool bDevelopment)
	{
		return !bDevelopment || Stored != 0;
	}

	bool DevelopmentOverride()
	{
		return CVar_ItoDevAutomation.GetInt() != 0;
	}

	// The nearest allowed step, so a hand-edited value never reaches gameplay unchecked.
	int Get(FString Key)
	{
		if (IsAutomation(Key))
			return AutomationOn(RawValue(Key), DevelopmentOverride()) ? 1 : 0;
		const int Raw = RawValue(Key);
		FItoOption Option;
		if (!Find(Key, Option) || Option.Steps.Num() == 0)
			return Raw;
		int Best = Option.Steps[0];
		for (int Step : Option.Steps)
		{
			if (FMath::Abs(Step - Raw) < FMath::Abs(Best - Raw))
				Best = Step;
		}
		return Best;
	}

	bool IsOn(FString Key)
	{
		return Get(Key) != 0;
	}

	float Factor(FString Key)
	{
		FItoOption Option;
		if (!Find(Key, Option))
			return 1.f;
		return float(Get(Key)) / float(Option.Scale);
	}

	FString ValueLabel(FItoOption Option, int Value)
	{
		if (Option.StepLabels.Num() == Option.Steps.Num() && Option.StepLabels.Num() > 0)
		{
			const int Index = Option.Steps.FindIndex(Value);
			return Index >= 0 ? Option.StepLabels[Index] : "Custom";
		}
		if (Option.bToggle)
			return Value != 0 ? "ON" : "OFF";
		if (Value % Option.Scale == 0)
			return "" + (Value / Option.Scale) + Option.Unit;
		return "" + (Value / Option.Scale) + "." + ((Value % Option.Scale) * 10 / Option.Scale) + Option.Unit;
	}

	FString Describe(FString Key)
	{
		FItoOption Option;
		if (!Find(Key, Option))
			return Key;
		return Option.Label + " " + LogLabel(Option, Get(Key));
	}

	// Named steps keep their number in logs and reports.
	FString LogLabel(FItoOption Option, int Value)
	{
		if (Option.StepLabels.Num() == 0)
			return ValueLabel(Option, Value);
		return ValueLabel(Option, Value) + " (" + Value + ")";
	}

	void SetValue(FString Key, int Value, FString Source)
	{
		FItoOption Option;
		if (!Find(Key, Option) || !Option.Steps.Contains(Value))
		{
			ItoLog::Warning("Config", "refused " + Key + " = " + Value + " from " + Source + ": not one of its steps");
			return;
		}
		const int Previous = Get(Key);
		if (Previous == Value)
			return;
		Console::SetConsoleVariableInt(Option.Variable, Value);
		ItoLog::Info("Config", Option.Label + " " + LogLabel(Option, Previous) + " -> " + LogLabel(Option, Value) + " (" + Source + ")");
	}

	void Cycle(FString Key, int Direction, FString Source)
	{
		FItoOption Option;
		if (!Find(Key, Option) || Option.Steps.Num() == 0)
			return;
		const int Current = Get(Key);
		const int Count = Option.Steps.Num();
		int Next = Direction >= 0 ? Option.Steps[0] : Option.Steps[Count - 1];
		for (int Index = 0; Index < Count; ++Index)
		{
			const int Step = Option.Steps[Direction >= 0 ? Index : Count - 1 - Index];
			if (Direction >= 0 ? Step > Current : Step < Current)
			{
				Next = Step;
				break;
			}
		}
		SetValue(Key, Next, Source);
	}

	void ResetToDefaults(FString Source)
	{
		UItoConfigState Config = State();
		if (Config == nullptr)
			return;
		for (const FItoOption& Option : Config.Options)
			SetValue(Option.Key, Option.Default, Source);
	}

	bool Changed(FString Consumer, FString Key)
	{
		UItoConfigState Config = State();
		if (Config == nullptr)
			return false;
		const FString Slot = Consumer + ":" + Key;
		const int Value = Get(Key);
		int Previous = 0;
		if (Config.Applied.Find(Slot, Previous) && Previous == Value)
			return false;
		Config.Applied.Add(Slot, Value);
		return true;
	}

	void Forget(FString Consumer)
	{
		UItoConfigState Config = State();
		if (Config == nullptr)
			return;
		for (const FItoOption& Option : Config.Options)
			Config.Applied.Remove(Consumer + ":" + Option.Key);
	}

	FString AutomationSummary()
	{
		if (!DevelopmentOverride())
			return "";
		return "development override: Automatic Companion " + (IsOn(AutoCompanion) ? "ON" : "OFF") + ", Smart Follow " + (IsOn(SmartFollow) ? "ON" : "OFF");
	}

	FString Summary()
	{
		UItoConfigState Config = State();
		if (Config == nullptr)
			return "";
		FString Text = "";
		for (const FItoOption& Option : Config.Options)
			Text += (Text.IsEmpty() ? "" : ", ") + Option.Label + " " + LogLabel(Option, Get(Option.Key));
		const FString Override = AutomationSummary();
		return Override.IsEmpty() ? Text : Text + ", " + Override;
	}
}
