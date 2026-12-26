#include <windows.h>

#include <utility>

#include "handover.h"
#include "process.h"

namespace ito {
namespace {

struct Search {
    DWORD pid;
    std::vector<GameWindow> found;
};

DWORD OwnerOf(HWND window) {
    DWORD pid = 0;
    GetWindowThreadProcessId(window, &pid);
    return pid;
}

BOOL CALLBACK Collect(HWND window, LPARAM parameter) {
    Search& search = *reinterpret_cast<Search*>(parameter);
    if (OwnerOf(window) != search.pid || !IsWindowVisible(window) || GetWindow(window, GW_OWNER)) return TRUE;
    if (GetWindowLongPtrW(window, GWL_EXSTYLE) & WS_EX_TOOLWINDOW) return TRUE;
    wchar_t kind[128] = L"";
    GetClassNameW(window, kind, static_cast<int>(sizeof kind / sizeof *kind));
    RECT rect{};
    GetWindowRect(window, &rect);
    search.found.push_back({reinterpret_cast<std::uintptr_t>(window), Narrow(kind), static_cast<int>(rect.right - rect.left), static_cast<int>(rect.bottom - rect.top),
                            IsIconic(window) != FALSE});
    return TRUE;
}

class RealDesktop : public Desktop {
public:
    std::vector<GameWindow> Windows(unsigned long pid) override {
        Search search{pid, {}};
        EnumWindows(Collect, reinterpret_cast<LPARAM>(&search));
        return std::move(search.found);
    }
    InFront Front(unsigned long pid) override {
        const HWND window = GetForegroundWindow();
        const DWORD owner = window ? OwnerOf(window) : 0;
        return owner == GetCurrentProcessId() ? InFront::kLauncher : owner && owner == pid ? InFront::kGame : InFront::kOther;
    }
    void LetComeForward(unsigned long pid) override { AllowSetForegroundWindow(pid); }
    // Asynchronous: the game does not answer messages while it compiles scripts.
    bool BringForward(const GameWindow& window) override {
        const HWND handle = reinterpret_cast<HWND>(window.handle);
        if (window.minimized) ShowWindowAsync(handle, SW_RESTORE);
        return SetForegroundWindow(handle) != FALSE;
    }
};

}  // namespace

std::unique_ptr<Desktop> SystemDesktop() { return std::make_unique<RealDesktop>(); }

}  // namespace ito
