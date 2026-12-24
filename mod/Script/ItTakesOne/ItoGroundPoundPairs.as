import ItTakesOne.ItoMechanisms;

namespace ItoGroundPoundPairs
{
	const float MaxPairDistance = 1000.f;

	// Path of the button that the same level-script event tests together with this one (IsButtonGroundPounded on both),
	// or "" for a button that works alone and is never pressed for the companion.
	FString PartnerPath(FString Path, FString ActorName)
	{
		const FString Level = ItoMechanisms::LevelPrefix(Path, ActorName);
		if (Level.IsEmpty())
			return "";
		const FString Partner = ItoMechanisms::GroundPoundPartner(ItoMechanisms::PackageOfPath(Path), ActorName);
		return Partner.IsEmpty() ? "" : Level + Partner;
	}

	FString Mechanism()
	{
		return "ground pound pair the level script checks together";
	}
}
