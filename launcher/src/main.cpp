#include <windows.h>

#include <shellapi.h>

#include <cwctype>
#include <filesystem>
#include <memory>
#include <string>
#include <utility>

#include "app.h"
#include "process.h"
#include "python_backend.h"
#include "update_config.h"
#include "updater/update_platform.h"

namespace {

constexpr wchar_t kWindowProperty[] = L"ItTakesOneLauncher";

std::filesystem::path OwnFolder() {
    std::wstring path(32768, L'\0');
    path.resize(GetModuleFileNameW(nullptr, path.data(), static_cast<DWORD>(path.size())));
    return std::filesystem::path(path).parent_path();
}

// The same for every spelling of one folder; two launchers in two folders may run together.
std::wstring FolderKey(const std::filesystem::path& folder) {
    std::error_code ignored;
    std::wstring text = std::filesystem::weakly_canonical(folder, ignored).wstring();
    unsigned long long hash = 1469598103934665603ULL;
    for (const wchar_t c : text) hash = (hash ^ static_cast<unsigned long long>(std::towlower(c))) * 1099511628211ULL;
    return std::to_wstring(hash);
}

ATOM WindowMark(const std::wstring& key) { return GlobalAddAtomW((L"ito" + key).c_str()); }

BOOL CALLBACK ShowIfMarked(HWND window, LPARAM mark) {
    if (reinterpret_cast<LPARAM>(GetPropW(window, kWindowProperty)) != mark) return TRUE;
    if (IsIconic(window)) ShowWindow(window, SW_RESTORE);
    SetForegroundWindow(window);
    return FALSE;
}

int Run() {
    const std::filesystem::path root = OwnFolder();
    const std::wstring key = FolderKey(root);
    const HANDLE instance = CreateMutexW(nullptr, FALSE, (L"Local\\ItTakesOneLauncher_" + key).c_str());
    const bool open_already = instance && GetLastError() == ERROR_ALREADY_EXISTS;
    ito::WindowLog log(root / L"logs");
    if (open_already) {
        log.Write("another launcher of this folder is open; it is shown and this one ends");
        EnumWindows(ShowIfMarked, static_cast<LPARAM>(WindowMark(key)));
        return 0;
    }

    std::string recovery_error;
    if (trg::update::StartInterruptedInstallRecovery(root, recovery_error)) {
        log.Write("an interrupted update is being undone; the launcher restarts after it");
        return 0;
    }
    if (!recovery_error.empty()) log.Write(recovery_error);

    ito::AppOptions options;
    options.root = options.resources = root;
    options.version = ITO_MOD_VERSION;
    options.updater = std::make_unique<trg::update::UpdateController>(ito::MakeUpdateConfig(root, &log));
    options.log = &log;
    options.backend = std::make_unique<ito::PythonBackend>(root, root);
    options.report_backend = std::make_unique<ito::PythonBackend>(root, root);
    // Goes away with the window.
    options.opened = [&](ito::Host& host) {
        SetPropW(static_cast<HWND>(host.native_window()), kWindowProperty, reinterpret_cast<HANDLE>(static_cast<ULONG_PTR>(WindowMark(key))));
    };
    options.before_play = [] { AllowSetForegroundWindow(ASFW_ANY); };
    std::string error;
    if (ito::RunApp(std::move(options), &error)) {
        log.Write("ends with exit code 0");
        return 0;
    }
    log.Write("the error is shown to the player; ends with exit code 1");
    MessageBoxW(nullptr, ito::Widen("The launcher window could not be opened.\n" + error).c_str(), L"It Takes One", MB_OK | MB_ICONERROR);
    return 1;
}

}  // namespace

int WINAPI wWinMain(HINSTANCE, HINSTANCE, PWSTR, int) { return Run(); }
