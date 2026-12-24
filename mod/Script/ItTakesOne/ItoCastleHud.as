import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;
import Peanuts.Health.HealthBarWidget;

namespace ItoCastleHud
{
	// The largest wobble the original bar gets from one burst (an ultimate hit of 25 on a 100-health creep is 2.5).
	const float MaxWobble = 3.f;

	// The recent-health trail a bar may lag behind its new health before the hit, so its wobble stays within MaxWobble.
	float RecentHealthLimit(float Recent, float NewHealth, float MaxHealth, float Threshold)
	{
		if (MaxHealth <= 0.f || Threshold <= 0.f)
			return Recent;
		const float Limit = NewHealth + MaxWobble * Threshold * MaxHealth;
		if (Recent > Limit)
			return Limit;
		return Recent;
	}

	// SetHealthAsDamage wobbles the bar by the whole lag of its recent-health trail, which only starts to follow 0.5 s after a
	// hit; hits faster than that (No Spell Cooldown) grow the wobble until the bar covers the screen.
	void LimitWobble(UHealthBarWidget Widget, AActor Enemy, float NewHealth)
	{
		if (Widget == nullptr || !ItoSolo::IsSessionActive() || NewHealth >= Widget.Health)
			return;
		const float Limit = RecentHealthLimit(Widget.RecentHealth, NewHealth, Widget.MaxHealth, Widget.WobbleDamageThreshold);
		if (Limit >= Widget.RecentHealth)
			return;
		ItoLog::Limited("castle-hud:" + ItoLog::Describe(Enemy), 10.f, "CastleHud", System::GetDisplayName(Widget.Class) + " over " + ItoLog::Describe(Enemy)
			+ ": recent health " + int(Widget.RecentHealth) + " -> " + int(Limit) + " for health " + int(NewHealth) + " of " + int(Widget.MaxHealth)
			+ " (wobble capped at " + MaxWobble + ")");
		Widget.RecentHealth = Limit;
	}
}
