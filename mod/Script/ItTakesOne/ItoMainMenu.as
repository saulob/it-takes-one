import ItTakesOne.ItoLog;
import ItTakesOne.ItoSolo;

namespace ItoMainMenu
{
	const FString OnlineRow = "PlayOnline";

	// Collapsed instead of removed: the layout closes the gap and neither focus, mouse nor navigation reaches the row.
	void HideOnlinePlay(UUserWidget Row)
	{
		if (!ItoSolo::IsEnabled() || Row.GetName() != OnlineRow)
			return;
		Row.SetVisibility(ESlateVisibility::Collapsed);
		ItoLog::Repeated("online row", "Menu", "online play row hidden");
	}
}
