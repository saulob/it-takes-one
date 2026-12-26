import ItTakesOne.ItoLog;

// Fonts are referenced the way the game's own classes do it, by an Asset() property initializer resolved with the class
// defaults; DrawTextFormatted draws nothing without a font.
class UItoTextState : UObjectTickable
{
	UFont GameFont = Asset("/Game/GUI/Fonts/Poppins.Poppins");
	UFont EngineFont = Asset("/Engine/EngineFonts/Roboto.Roboto");

	bool bResolved = false;
	UFont Font;
	FName Typeface = NAME_None;
	FString Source = "";
};

namespace UItoTextState
{
	UItoTextState Get()
	{
		return Cast<UItoTextState>(Game::GetSingleton(UItoTextState::StaticClass()));
	}
};

namespace ItoText
{
	const float ReferenceHeight = 1080.f;
	const float ReferenceWidth = 1280.f;
	const int MinimumSize = 8;

	// UMG's own default font, which every text widget created without a font uses; its class defaults load it at startup.
	UFont DefaultWidgetFont(FName& OutTypeface, FString& OutSource)
	{
		USpinBox Spin = Cast<USpinBox>(USpinBox::StaticClass().DefaultObject);
		if (Spin != nullptr && Cast<UFont>(Spin.Font.FontObject) != nullptr)
		{
			OutTypeface = Spin.Font.TypefaceFontName;
			OutSource = "UMG default font from the USpinBox class defaults";
			return Cast<UFont>(Spin.Font.FontObject);
		}
		UComboBoxString Combo = Cast<UComboBoxString>(UComboBoxString::StaticClass().DefaultObject);
		if (Combo != nullptr && Cast<UFont>(Combo.Font.FontObject) != nullptr)
		{
			OutTypeface = Combo.Font.TypefaceFontName;
			OutSource = "UMG default font from the UComboBoxString class defaults";
			return Cast<UFont>(Combo.Font.FontObject);
		}
		return nullptr;
	}

	UItoTextState Resolve()
	{
		UItoTextState State = UItoTextState::Get();
		if (State == nullptr || State.bResolved)
			return State;
		State.bResolved = true;
		if (State.GameFont != nullptr)
		{
			State.Font = State.GameFont;
			State.Typeface = n"Default";
			State.Source = "game UI font (asset reference)";
		}
		else if (State.EngineFont != nullptr)
		{
			State.Font = State.EngineFont;
			State.Typeface = n"Regular";
			State.Source = "engine font (asset reference)";
		}
		else
			State.Font = DefaultWidgetFont(State.Typeface, State.Source);
		if (State.Font == nullptr)
			ItoLog::Warning("Text", "no font could be resolved: game font, engine font and UMG class defaults are all missing; text is not drawn");
		else
			ItoLog::Info("Text", "font " + System::GetPathName(State.Font) + " typeface " + State.Typeface.ToString() + " from the " + State.Source
				+ " (game font " + ItoLog::YesNo(State.GameFont != nullptr) + ", engine font " + ItoLog::YesNo(State.EngineFont != nullptr)
				+ "); render path: WidgetBlueprint::DrawTextFormatted in a text layer widget painted above its shape layer");
		return State;
	}

	bool HasFont()
	{
		UItoTextState State = Resolve();
		return State != nullptr && State.Font != nullptr;
	}

	// One layout unit at 1280x1080 or larger; both the size and the text are in Slate units, so DPI scaling keeps them in step.
	float Unit(FVector2D Size)
	{
		return FMath::Min(Size.Y / ReferenceHeight, Size.X / ReferenceWidth);
	}

	int PointSize(float Points, float Unit)
	{
		return FMath::Max(FMath::RoundToInt(Points * Unit), MinimumSize);
	}

	void Draw(FPaintContext& Context, FString Text, FVector2D Position, int Size, FLinearColor Color, bool bShadow = true)
	{
		UItoTextState State = Resolve();
		if (State == nullptr || State.Font == nullptr || Text.IsEmpty())
			return;
		const FText Value = FText::FromString(Text);
		if (bShadow)
		{
			const float Offset = FMath::Max(1.f, Size / 14.f);
			WidgetBlueprint::DrawTextFormatted(Context, Value, Position + FVector2D(Offset, Offset), State.Font, Size, State.Typeface, FLinearColor(0.f, 0.f, 0.f, 0.85f * Color.A));
		}
		WidgetBlueprint::DrawTextFormatted(Context, Value, Position, State.Font, Size, State.Typeface, Color);
	}

	void Box(FPaintContext& Context, float X, float Y, float Width, float Height, FLinearColor Color)
	{
		TArray<FVector2D> Corners;
		Corners.Add(FVector2D(X, Y));
		Corners.Add(FVector2D(X + Width, Y));
		Corners.Add(FVector2D(X + Width, Y + Height));
		Corners.Add(FVector2D(X, Y + Height));
		WidgetBlueprint::DrawCustomShape(Context, Corners, Color);
	}

	// Advance widths of the printable ASCII characters in Roboto Bold, the font the engine resolves, in thousandths of the em.
	const FString Advances = "249272406595594739657216347348418545258436291403574574574574574574574574574574284274509577517499887636637636662556556666706293555637556870706688637704637618574687636881636636568278421278438446331537564516564523349564564267265536267865564564564564352516348564511736511511511330253330648";
	const int WidestAdvance = 887;

	// Slate font sizes are points at 96 DPI.
	float MeasureWidth(FString Text, int Size)
	{
		int Total = 0;
		for (int Index = 0; Index < Text.Len(); ++Index)
		{
			const int Glyph = String::GetCharacterAsNumber(Text, Index) - 32;
			int Advance = WidestAdvance;
			if (Glyph >= 0 && Glyph * 3 < Advances.Len())
			{
				Advance = 0;
				for (int Digit = 0; Digit < 3; ++Digit)
					Advance = Advance * 10 + String::GetCharacterAsNumber(Advances, Glyph * 3 + Digit) - 48;
			}
			Total += Advance;
		}
		return Total * Size / 750.f;
	}

	float LineHeight(int Size)
	{
		return Size * 1.6f;
	}

	void Wrap(FString Text, int Size, float MaxWidth, TArray<FString>& Lines)
	{
		FString Line = "";
		FString Word = "";
		for (int Index = 0; Index <= Text.Len(); ++Index)
		{
			const FString Letter = Index < Text.Len() ? Text.Mid(Index, 1) : " ";
			if (Letter != " ")
			{
				if (!Word.IsEmpty() && MeasureWidth(Word + Letter, Size) > MaxWidth)
				{
					if (!Line.IsEmpty())
						Lines.Add(Line);
					Lines.Add(Word);
					Line = "";
					Word = "";
				}
				Word += Letter;
				continue;
			}
			if (Word.IsEmpty())
				continue;
			if (!Line.IsEmpty() && MeasureWidth(Line + " " + Word, Size) > MaxWidth)
			{
				Lines.Add(Line);
				Line = "";
			}
			Line = Line.IsEmpty() ? Word : Line + " " + Word;
			Word = "";
		}
		if (!Line.IsEmpty())
			Lines.Add(Line);
	}

	// Width estimate for left-aligned layout; DrawTextFormatted does not measure.
	float EstimateWidth(FString Text, int Size)
	{
		return Text.Len() * Size * 0.55f;
	}
}

// Shapes are painted by the owner widget and text by a separate layer above it, so no draw element of the shapes can
// cover the text whatever layer ids the shape drawing uses.
class UItoPainter : UHazeUserWidget
{
	FVector2D Size;
	UItoTextLayer TextLayer;

	void PaintText(FPaintContext& Context) const
	{
	}

	void AddTextLayer(EHazeWidgetLayer Layer, int ZOrder)
	{
		if (TextLayer != nullptr)
			return;
		TextLayer = Cast<UItoTextLayer>(Widget::AddFullscreenWidget(UItoTextLayer::StaticClass(), Layer));
		if (TextLayer == nullptr)
		{
			ItoLog::Warning("Text", "text layer widget could not be created for " + ItoLog::Describe(this));
			return;
		}
		TextLayer.Source = this;
		TextLayer.SetWidgetZOrderInLayer(ZOrder);
	}

	void RemoveTextLayer()
	{
		if (TextLayer == nullptr)
			return;
		TextLayer.Source = nullptr;
		Widget::RemoveFullscreenWidget(TextLayer);
		TextLayer = nullptr;
	}
}

class UItoTextLayer : UHazeUserWidget
{
	default bIsFocusable = false;
	default Visibility = ESlateVisibility::HitTestInvisible;

	UItoPainter Source;

	UFUNCTION(BlueprintOverride)
	void OnPaint(FPaintContext& Context) const
	{
		if (Source != nullptr && Source.Size.X > 0.f)
			Source.PaintText(Context);
	}
}
