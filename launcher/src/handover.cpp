#include "handover.h"

#include <windows.h>

#include <utility>

#include "process.h"

namespace ito {
namespace {

constexpr int kLeastWidth = 320, kLeastHeight = 240;
constexpr std::string_view kGameClass = "UnrealWindow";
constexpr std::string_view kPassingClasses[] = {"SplashScreenClass", "#32770", "ConsoleWindowClass"};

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

std::unique_ptr<Desktop> WindowsDesktop() { return std::make_unique<RealDesktop>(); }

std::optional<GameWindow> MainWindow(const std::vector<GameWindow>& windows) {
    const auto passing = [](const GameWindow& window) {
        for (const std::string_view kind : kPassingClasses) {
            if (window.kind == kind) return true;
        }
        return !window.minimized && (window.width < kLeastWidth || window.height < kLeastHeight);
    };
    const auto rank = [](const GameWindow& window) { return std::pair(window.kind == kGameClass, static_cast<long long>(window.width) * window.height); };
    std::optional<GameWindow> best;
    for (const GameWindow& window : windows) {
        if (!passing(window) && (!best || rank(window) > rank(*best))) best = window;
    }
    return best;
}

void Handover::Start(unsigned long pid, Clock::time_point now) {
    pid_ = pid;
    seen_ = 0;
    late_ = false;
    began_ = next_ = now;
    if (!pid) return;
    desktop_.LetComeForward(pid);
    note_("the launcher stays open until the game shows its window, game PID " + std::to_string(pid));
}

bool Handover::Update(Clock::time_point now) {
    if (!pid_ || now < next_) return false;
    next_ = now + kInterval;
    const std::optional<GameWindow> window = MainWindow(desktop_.Windows(pid_));
    if (!window) {
        seen_ = 0;
        if (!late_ && now - began_ >= kLate) {
            late_ = true;
            note_("the game has shown no window for " + std::to_string(kLate.count()) + " s; the launcher stays open");
        }
        return false;
    }
    // A window that only passes by is gone at the next look.
    if (std::exchange(seen_, window->handle) != window->handle) return false;

    std::string text = "game window " + window->kind + (window->minimized ? ", minimized," : " " + std::to_string(window->width) + "x" + std::to_string(window->height));
    text += " after " + std::to_string(std::chrono::duration_cast<std::chrono::milliseconds>(now - began_).count()) + " ms: ";
    switch (desktop_.Front(pid_)) {
    case InFront::kLauncher: text += desktop_.BringForward(*window) ? "brought to the front" : "Windows did not bring it to the front"; break;
    case InFront::kGame: text += "already in front"; break;
    case InFront::kOther: text += "the player is in another window, the focus was left alone"; break;
    }
    note_(text + "; the launcher minimizes");
    pid_ = 0;
    return true;
}

}  // namespace ito
