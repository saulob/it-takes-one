import ItTakesOne.ItoBuildConfig;

// SaveGameToSlot writes <Saved>/SaveGames/<slot>.sav, the only file API this build binds. The event travels in the slot name.
class UItoEventSave : USaveGame
{
};

class UItoTelemetry : UObjectTickable
{
	int MaxEvents = 8000;
	// Puzzle reports keep their own room past the cap, so a report taken late in a long session is still complete.
	int ReportReserve = 2000;
	int MaxParts = 12;
	int PartLength = 110;
	FString Letters = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ";
	FString Allowed = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.=,()";
	// Pairs of (character, code): "-" + code stands for the character, so "_" and "-" stay distinguishable in slot names.
	FString Escapes = "-d_u:c/s'q\"Q[b]B#h!e?x+p*a<l>g|v%r;m&n@t{o}C\\k$D~w^y`G";

	TMap<FString, float> LastEmitted;
	TMap<FString, float> RepeatStart;
	TMap<FString, int> RepeatCount;
	int RepeatLimit = 4;
	float RepeatTime = 30.f;
	TMap<FString, float> ModTeleports;
	int Sequence = 0;
	bool bCapReported = false;
	bool bOriginReported = false;

	FString EscapeCharacter(FString Character)
	{
		if (Character == " ")
			return "_";
		if (Allowed.Contains(Character))
			return Character;
		for (int i = 0; i + 1 < Escapes.Len(); i += 2)
		{
			if (Escapes.Mid(i, 1) == Character)
				return "-" + Escapes.Mid(i + 1, 1);
		}
		return "-z";
	}

	FString Encode(FString Text)
	{
		FString Result = "";
		for (int i = 0; i < Text.Len(); ++i)
			Result += EscapeCharacter(Text.Mid(i, 1));
		return Result;
	}

	FString Category(FString Text)
	{
		FString Result = "";
		for (int i = 0; i < Text.Len() && Result.Len() < 16; ++i)
		{
			FString Character = Text.Mid(i, 1);
			if (Letters.Contains(Character))
				Result += Character;
		}
		return Result.IsEmpty() ? "Event" : Result;
	}

	// A part never ends inside an escape, so each slot name decodes on its own.
	int PartEnd(FString Encoded, int Start)
	{
		int End = FMath::Min(Start + PartLength, Encoded.Len());
		if (End < Encoded.Len() && End > Start + 1 && Encoded.Mid(End - 1, 1) == "-")
			--End;
		return End;
	}

	// Slot itp_<seq5>_<part2>_<parts2>_<Category>_<encoded text>: long messages span several slots instead of being cut.
	void Export(FString CategoryName, FString Message)
	{
		if (!bOriginReported)
		{
			bOriginReported = true;
			Export("Startup", "It Takes One " + ItoBuildConfig::ModVersion() + " loaded; scripts: " + ItoBuildConfig::ScriptOrigin());
		}
		if (Sequence >= MaxEvents + (CategoryName == "Report" ? ReportReserve : 0))
		{
			if (!bCapReported)
			{
				bCapReported = true;
				Log("[ItTakesOne] [WARN] [Telemetry] event cap reached, later events are not exported");
			}
			return;
		}
		++Sequence;
		const FString Encoded = Encode(Message);
		TArray<FString> Parts;
		int Start = 0;
		while (Start < Encoded.Len() && Parts.Num() < MaxParts)
		{
			const int End = PartEnd(Encoded, Start);
			Parts.Add(Encoded.Mid(Start, End - Start));
			Start = End;
		}
		if (Parts.Num() == 0)
			Parts.Add("");
		const FString Prefix = "itp_" + ("00000" + Sequence).Right(5) + "_";
		const FString Total = ("00" + Parts.Num()).Right(2);
		for (int Part = 0; Part < Parts.Num(); ++Part)
		{
			FString Slot = Prefix + ("00" + (Part + 1)).Right(2) + "_" + Total + "_" + Category(CategoryName) + "_" + Parts[Part];
			USaveGame Event = Gameplay::CreateSaveGameObject(UItoEventSave::StaticClass());
			if (Event != nullptr)
				Gameplay::SaveGameToSlot(Event, Slot, 0);
		}
	}

	bool ShouldEmit(FString Key, float IntervalSeconds)
	{
		const float Now = Time::GetRealTimeSeconds();
		float Last = 0.f;
		if (LastEmitted.Find(Key, Last) && Now - Last < IntervalSeconds)
			return false;
		LastEmitted.Add(Key, Now);
		return true;
	}

	// RepeatLimit lines of one key in RepeatTime: -1 leaves this one out, else how many were left out before it.
	int RepeatsLeftOut(FString Key)
	{
		const float Now = Time::GetRealTimeSeconds();
		float Start = -100.f;
		int Count = 0;
		RepeatStart.Find(Key, Start);
		RepeatCount.Find(Key, Count);
		const bool bFresh = Now < Start || Now - Start >= RepeatTime;
		if (bFresh)
			RepeatStart.Add(Key, Now);
		RepeatCount.Add(Key, bFresh ? 1 : Count + 1);
		if (bFresh)
			return FMath::Max(0, Count - RepeatLimit);
		return Count < RepeatLimit ? 0 : -1;
	}
};

namespace UItoTelemetry
{
	UItoTelemetry Get()
	{
		return Cast<UItoTelemetry>(Game::GetSingleton(UItoTelemetry::StaticClass()));
	}
};

namespace ItoLog
{
	void Emit(FString Category, FString Message)
	{
		UItoTelemetry Telemetry = UItoTelemetry::Get();
		if (Telemetry != nullptr)
			Telemetry.Export(Category, Message);
	}

	void Info(FString Category, FString Message)
	{
		Log("[ItTakesOne] [" + Category + "] " + Message);
		Emit(Category, Message);
	}

	void Warning(FString Category, FString Message)
	{
		Log("[ItTakesOne] [WARN] [" + Category + "] " + Message);
		Emit(Category, "WARN " + Message);
	}

	void Verbose(FString Category, FString Message)
	{
		if (CVar_ItoVerbose.GetInt() != 0)
			Info(Category, Message);
	}

	// Gameplay callbacks can fire every frame; one line per key and interval keeps the log readable.
	void Limited(FString Key, float IntervalSeconds, FString Category, FString Message)
	{
		UItoTelemetry Telemetry = UItoTelemetry::Get();
		if (Telemetry != nullptr && !Telemetry.ShouldEmit(Key, IntervalSeconds))
			return;
		Info(Category, Message);
	}

	// A change of state that can swing back and forth: the first ones in full, then only their number.
	void Repeated(FString Key, FString Category, FString Message)
	{
		UItoTelemetry Telemetry = UItoTelemetry::Get();
		const int LeftOut = Telemetry != nullptr ? Telemetry.RepeatsLeftOut(Key) : 0;
		if (LeftOut < 0)
			return;
		Info(Category, Message + (LeftOut > 0 ? " (" + LeftOut + " more of this change left out)" : ""));
	}

	// The mod logs its own teleports with their reason; the generic jump monitor skips them so each move appears once.
	void MarkTeleport(AHazePlayerCharacter Player)
	{
		UItoTelemetry Telemetry = UItoTelemetry::Get();
		if (Telemetry != nullptr)
			Telemetry.ModTeleports.Add(PlayerName(Player), Time::GetRealTimeSeconds());
	}

	bool WasModTeleport(AHazePlayerCharacter Player, float WithinSeconds)
	{
		UItoTelemetry Telemetry = UItoTelemetry::Get();
		float When = 0.f;
		return Telemetry != nullptr && Telemetry.ModTeleports.Find(PlayerName(Player), When) && Time::GetRealTimeSeconds() - When < WithinSeconds;
	}

	FString Describe(UObject Object)
	{
		if (Object == nullptr)
			return "None";
		return System::GetDisplayName(Object.Class) + " '" + Object.Name + "' " + System::GetPathName(Object);
	}

	FString YesNo(bool bValue)
	{
		if (bValue)
			return "yes";
		return "no";
	}

	FString PlayerName(AHazePlayerCharacter Player)
	{
		if (Player == nullptr)
			return "None";
		return Player.IsCody() ? "Cody" : "May";
	}

	FString Location(FVector Value)
	{
		return "(" + int(Value.X) + ", " + int(Value.Y) + ", " + int(Value.Z) + ")";
	}
}
