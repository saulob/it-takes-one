// A console program of Windows that behaves towards the launcher as the game with the mod does, without a window, sound or anything of the game.
// It writes down what Windows, or Wine in its place, tells it. Only the tests build and start it.
#include <windows.h>
#include <knownfolders.h>
#include <shellapi.h>
#include <shlobj.h>
#include <tlhelp32.h>

#include <algorithm>
#include <cstdio>
#include <cwchar>
#include <map>
#include <string>
#include <string_view>
#include <vector>

namespace {

using Plan = std::map<std::wstring, std::wstring>;

std::string utf8(std::wstring_view text) {
    if (text.empty()) return {};
    std::string out(static_cast<size_t>(WideCharToMultiByte(CP_UTF8, 0, text.data(), static_cast<int>(text.size()), nullptr, 0, nullptr, nullptr)), '\0');
    WideCharToMultiByte(CP_UTF8, 0, text.data(), static_cast<int>(text.size()), out.data(), static_cast<int>(out.size()), nullptr, nullptr);
    return out;
}

std::string quoted(std::string_view text) {
    std::string out = "\"";
    for (const char c : text) {
        if (c == '"' || c == '\\') (out += '\\') += c;
        else if (static_cast<unsigned char>(c) < 0x20) {
            char code[8];
            snprintf(code, sizeof code, "\\u%04x", c);
            out += code;
        } else out += c;
    }
    return out + '"';
}
std::string quoted(const std::wstring& text) { return quoted(utf8(text)); }

std::wstring variable(const wchar_t* name) {
    std::wstring value(32767, L'\0');
    value.resize(GetEnvironmentVariableW(name, value.data(), static_cast<DWORD>(value.size())));
    return value;
}

double now() {
    LARGE_INTEGER ticks, frequency;
    QueryPerformanceCounter(&ticks);
    QueryPerformanceFrequency(&frequency);
    return static_cast<double>(ticks.QuadPart) / static_cast<double>(frequency.QuadPart);
}

// The Linux name of a path, which only Wine can tell.
std::string linux_name(const std::wstring& path) {
    using Convert = char*(CDECL*)(const wchar_t*);
    static const auto convert = reinterpret_cast<Convert>(reinterpret_cast<void*>(GetProcAddress(GetModuleHandleW(L"kernel32.dll"), "wine_get_unix_file_name")));
    char* found = convert ? convert(path.c_str()) : nullptr;
    if (!found) return {};
    std::string name = found;
    HeapFree(GetProcessHeap(), 0, found);
    return name;
}

std::string wine_version() {
    using Version = const char*(CDECL*)();
    const auto version = reinterpret_cast<Version>(reinterpret_cast<void*>(GetProcAddress(GetModuleHandleW(L"ntdll.dll"), "wine_get_version")));
    return version ? version() : "";
}

std::wstring known_folder(REFKNOWNFOLDERID id) {
    PWSTR found = nullptr;
    std::wstring path;
    if (SUCCEEDED(SHGetKnownFolderPath(id, KF_FLAG_DONT_VERIFY, nullptr, &found))) path = found;
    CoTaskMemFree(found);
    return path;
}

DWORD parent() {
    const HANDLE snapshot = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    PROCESSENTRY32W entry{};
    entry.dwSize = sizeof entry;
    DWORD found = 0;
    for (BOOL more = Process32FirstW(snapshot, &entry); more; more = Process32NextW(snapshot, &entry))
        if (entry.th32ProcessID == GetCurrentProcessId()) found = entry.th32ParentProcessID;
    CloseHandle(snapshot);
    return found;
}

DWORD write_file(const std::wstring& path, std::string_view data, DWORD how = CREATE_ALWAYS) {
    const HANDLE file = CreateFileW(path.c_str(), GENERIC_WRITE, FILE_SHARE_READ, nullptr, how, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (file == INVALID_HANDLE_VALUE) return GetLastError();
    DWORD written = 0;
    const BOOL done = WriteFile(file, data.data(), static_cast<DWORD>(data.size()), &written, nullptr);
    const DWORD error = done && written == data.size() ? 0 : GetLastError();
    CloseHandle(file);
    return error;
}

bool read_file(const std::wstring& path, std::string& data) {
    const HANDLE file = CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr, OPEN_EXISTING, 0, nullptr);
    if (file == INVALID_HANDLE_VALUE) return false;
    char buffer[4096];
    DWORD got = 0;
    data.clear();
    while (ReadFile(file, buffer, sizeof buffer, &got, nullptr) && got) data.append(buffer, got);
    CloseHandle(file);
    return true;
}

bool exists(const std::wstring& path) { return GetFileAttributesW(path.c_str()) != INVALID_FILE_ATTRIBUTES; }

void make_folders(const std::wstring& path) {
    for (size_t at = path.find(L'\\', 3); at != std::wstring::npos; at = path.find(L'\\', at + 1)) CreateDirectoryW(path.substr(0, at).c_str(), nullptr);
    CreateDirectoryW(path.c_str(), nullptr);
}

bool same_file(const std::wstring& first, const std::wstring& second) {
    BY_HANDLE_FILE_INFORMATION info[2]{};
    const std::wstring* paths[] = {&first, &second};
    for (int i = 0; i < 2; ++i) {
        const HANDLE file = CreateFileW(paths[i]->c_str(), 0, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr, OPEN_EXISTING, 0, nullptr);
        if (file == INVALID_HANDLE_VALUE) return false;
        GetFileInformationByHandle(file, &info[i]);
        CloseHandle(file);
    }
    return info[0].nFileIndexLow == info[1].nFileIndexLow && info[0].nFileIndexHigh == info[1].nFileIndexHigh && info[0].dwVolumeSerialNumber == info[1].dwVolumeSerialNumber;
}

class Probe {
public:
    Probe() {
        read_plan(variable(L"ITO_PROBE_PLAN"));
        if (const std::wstring path = variable(L"ITO_PROBE_RECORD"); !path.empty())
            record_ = CreateFileW(path.c_str(), FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    }

    int run() {
        const std::wstring role = text(L"role", L"main");
        introduce(role);
        if (role == L"helper") return wait_and_end(number(L"helper", 2), 0);
        if (role == L"bootstrap") {
            start(text(L"program", L""), L"main");
            return wait_and_end(number(L"bootstrap", 1), static_cast<DWORD>(number(L"bootstrap_code", 0)));
        }
        return play();
    }

private:
    struct Step {
        const wchar_t* name;
        void (Probe::*act)();
        bool done = false;
    };

    void read_plan(const std::wstring& line) {
        size_t from = 0;
        while (from < line.size()) {
            const size_t to = std::min(line.find(L';', from), line.size()), equals = line.find(L'=', from);
            if (equals < to) plan_[line.substr(from, equals - from)] = line.substr(equals + 1, to - equals - 1);
            from = to + 1;
        }
    }
    std::wstring text(const wchar_t* name, const wchar_t* otherwise) const {
        const auto found = plan_.find(name);
        return found == plan_.end() ? otherwise : found->second;
    }
    double number(const wchar_t* name, double otherwise) const {
        const auto found = plan_.find(name);
        return found == plan_.end() ? otherwise : std::wcstod(found->second.c_str(), nullptr);
    }

    void write(const char* event, const std::string& more = {}) const {
        char head[160];
        snprintf(head, sizeof head, "{\"event\": \"%s\", \"seconds\": %.3f, \"tick\": %llu, \"pid\": %lu", event, now() - began_, GetTickCount64(), GetCurrentProcessId());
        const std::string line = head + (more.empty() ? "" : ", " + more) + "}\n";
        DWORD written = 0;
        if (record_ != INVALID_HANDLE_VALUE) WriteFile(record_, line.data(), static_cast<DWORD>(line.size()), &written, nullptr);
    }

    void introduce(const std::wstring& role) {
        int count = 0;
        LPWSTR* words = CommandLineToArgvW(GetCommandLineW(), &count);
        std::string arguments;
        for (int i = 1; i < count; ++i) {
            const std::wstring word = words[i];
            arguments += (i > 1 ? ", " : "") + quoted(word);
            if (_wcsnicmp(word.c_str(), L"-UserDir=", 9) == 0) user_ = word.substr(9);
            if (_wcsnicmp(word.c_str(), L"-ABSLOG=", 8) == 0) engine_log_ = word.substr(8);
        }
        LocalFree(words);
        std::wstring folder(32767, L'\0'), program(32767, L'\0'), temp(MAX_PATH + 1, L'\0');
        folder.resize(GetCurrentDirectoryW(static_cast<DWORD>(folder.size()), folder.data()));
        program.resize(GetModuleFileNameW(nullptr, program.data(), static_cast<DWORD>(program.size())));
        temp.resize(GetTempPathW(static_cast<DWORD>(temp.size()), temp.data()));
        program_ = program;
        temp_ = temp;
        local_ = known_folder(FOLDERID_LocalAppData);

        std::string variables, folders;
        const std::wstring names = text(L"names", L"");
        for (size_t from = 0; from < names.size();) {
            const size_t to = std::min(names.find(L',', from), names.size());
            const std::wstring name = names.substr(from, to - from);
            SetLastError(0);
            const std::wstring value = variable(name.c_str());
            if (!value.empty() || GetLastError() != ERROR_ENVVAR_NOT_FOUND) variables += (variables.empty() ? "" : ", ") + quoted(name) + ": " + quoted(value);
            from = to + 1;
        }
        const std::pair<const char*, std::wstring> places[] = {
            {"LocalAppData", local_}, {"RoamingAppData", known_folder(FOLDERID_RoamingAppData)}, {"LocalAppDataLow", known_folder(FOLDERID_LocalAppDataLow)},
            {"Documents", known_folder(FOLDERID_Documents)}, {"SavedGames", known_folder(FOLDERID_SavedGames)}, {"Profile", known_folder(FOLDERID_Profile)},
            {"Temp", temp}, {"UserDir", user_}, {"Working", folder}, {"Program", program}};
        for (const auto& [name, path] : places)
            folders += (folders.empty() ? "" : ", ") + quoted(name) + ": {\"windows\": " + quoted(path) + ", \"linux\": " + quoted(path.empty() ? std::string{} : linux_name(path)) + "}";
        write("start", "\"role\": " + quoted(role) + ", \"wine\": " + quoted(wine_version()) + ", \"parent\": " + std::to_string(parent()) + ", \"line\": " + quoted(std::wstring(GetCommandLineW())) +
                           ", \"arguments\": [" + arguments + "], \"variables\": {" + variables + "}, \"folders\": {" + folders + "}");
    }

    int play() {
        const double seconds = number(L"seconds", 1), beat = number(L"beat", 1), silent = number(L"silent", 1e9);
        Step steps[] = {{L"config", &Probe::configure}, {L"mod", &Probe::load_mod}, {L"confirm", &Probe::confirm}, {L"check", &Probe::check},
                        {L"save", &Probe::save}, {L"update", &Probe::update}, {L"child", &Probe::child}, {L"tear", &Probe::tear}, {L"deny", &Probe::deny}};
        double next = 0;
        int beats = 0;
        for (double at = 0; (at = now() - began_) < seconds; Sleep(20)) {
            for (Step& step : steps) {
                if (const double when = number(step.name, -1); step.done || when < 0 || at < when) continue;
                step.done = true;
                (this->*step.act)();
            }
            if (at >= next && at < silent) {
                write("beat", "\"number\": " + std::to_string(++beats));
                next += beat;
            }
        }
        return finish();
    }

    int wait_and_end(double seconds, DWORD code) {
        while (now() - began_ < seconds) Sleep(20);
        write("end", "\"code\": " + std::to_string(code));
        return static_cast<int>(code);
    }

    int finish() {
        const std::wstring how = text(L"end", L"0");
        if (how == L"exception") {
            write("end", "\"code\": " + std::to_string(EXCEPTION_ACCESS_VIOLATION));
            RaiseException(EXCEPTION_ACCESS_VIOLATION, EXCEPTION_NONCONTINUABLE, 0, nullptr);
        }
        const DWORD code = std::wcstoul(how.c_str(), nullptr, 0);
        const bool kept = exists(saves() + L"\\ProbeSlot.sav");
        write("end", "\"code\": " + std::to_string(code) + ", \"save_kept\": " + (kept ? "true" : "false"));
        TerminateProcess(GetCurrentProcess(), code);
        return static_cast<int>(code);
    }

    std::wstring saves() const { return user_ + L"\\Saved\\SaveGames"; }

    void configure() {
        std::string previous, back;
        const std::wstring folder = user_ + L"\\Saved\\Config\\WindowsNoEditor", settings = folder + L"\\GameUserSettings.ini", temporary = temp_ + L"ito-probe.tmp";
        make_folders(folder);
        const bool had = read_file(settings, previous);
        const DWORD error = write_file(settings, "[Probe]\r\nRuns=" + std::to_string(std::count(previous.begin(), previous.end(), 'x') + 1) + "\r\n;" + std::string(std::count(previous.begin(), previous.end(), 'x') + 1, 'x') + "\r\n");
        const DWORD other = write_file(temporary, "temporary");
        read_file(temporary, back);
        DeleteFileW(temporary.c_str());
        if (!engine_log_.empty()) write_file(engine_log_, "LogInit: Display: the probe writes in place of the engine\r\n");
        // What an interrupted write of the last session left is taken away and the last whole save stays.
        const bool torn = exists(saves() + L"\\ProbeSlot.sav.tmp") && DeleteFileW((saves() + L"\\ProbeSlot.sav.tmp").c_str());
        std::string slot;
        read_file(saves() + L"\\ProbeSlot.sav", slot);
        settings_ = settings;
        std::wstring upper = settings;
        CharUpperBuffW(upper.data(), static_cast<DWORD>(upper.size()));
        write("config", std::string("\"any_case\": ") + (same_file(settings, upper) ? "true" : "false") + ", \"existed\": " + std::string(had ? "true" : "false") + ", \"error\": " + std::to_string(error) + ", \"temp_error\": " + std::to_string(other) + ", \"temp\": " + quoted(back) +
                            ", \"torn\": " + (torn ? "true" : "false") + ", \"slot\": " + quoted(slot));
    }

    void event(const std::wstring& category, const std::wstring& encoded) {
        make_folders(saves());
        wchar_t head[64];
        swprintf(head, 64, L"\\itp_%05d_01_01_", ++events_);
        const std::wstring name = saves() + head + category + L"_" + encoded + L".sav";
        const DWORD error = write_file(name, "event");
        last_event_ = name;
        write("mod_event", "\"name\": " + quoted(category + L" " + encoded) + ", \"error\": " + std::to_string(error));
    }

    void load_mod() { event(L"Startup", L"probe_initialised"); }

    void confirm() {
        const bool taken = !last_event_.empty() && !exists(last_event_);
        event(L"Startup", L"It_Takes_One_probe-m_scripts-c_source");
        event(L"Menu", L"main_menu");
        write("confirmed", std::string("\"backend_took_the_first_event\": ") + (taken ? "true" : "false"));
    }

    void check() {
        std::string settings;
        const bool whole = read_file(settings_, settings) && settings.starts_with("[Probe]\r\nRuns=");
        write("check", std::string("\"settings_whole\": ") + (whole ? "true" : "false") + ", \"backend_took_the_events\": " + (!exists(last_event_) ? "true" : "false"));
    }

    void save() {
        make_folders(saves());
        const std::wstring slot = saves() + L"\\ProbeSlot.sav";
        const DWORD error = write_file(slot, "first"), campaign = write_file(user_ + L"\\SaveData.Nuts", "campaign of the probe");
        event(L"View", L"saved");
        write("save", "\"error\": " + std::to_string(error) + ", \"campaign_error\": " + std::to_string(campaign) + ", \"same_through_known_folder\": " +
                          (same_file(slot, local_ + L"\\ItTakesTwo\\Saved\\SaveGames\\ProbeSlot.sav") ? "true" : "false"));
    }

    void update() {
        const std::wstring slot = saves() + L"\\ProbeSlot.sav", part = slot + L".tmp";
        std::string first, second;
        read_file(slot, first);
        write_file(part, "second");
        const BOOL moved = MoveFileExW(part.c_str(), slot.c_str(), MOVEFILE_REPLACE_EXISTING);
        read_file(slot, second);
        const std::wstring pictures = user_ + L"\\Saved\\Screenshots\\WindowsNoEditor";
        make_folders(pictures);
        write_file(pictures + L"\\ITO-PRBE23.png", "not a picture, a file of the probe");
        event(L"Report", L"ITO-dPRBE23_place=probe");
        event(L"Report", L"ITO-dPRBE23_end=1_ok_probe");
        write("update", "\"first\": " + quoted(first) + ", \"second\": " + quoted(second) + ", \"moved\": " + (moved ? "true" : "false"));
    }

    void child() { start(L"", L"helper"); }

    void tear() {
        make_folders(saves());
        write("tear", "\"error\": " + std::to_string(write_file(saves() + L"\\ProbeSlot.sav.tmp", "sec")));
    }

    void deny() {
        write("deny", "\"missing_folder\": " + std::to_string(write_file(user_ + L"\\no such folder\\file", "x")) + ", \"existing_file\": " + std::to_string(write_file(settings_, "x", CREATE_NEW)));
    }

    // Another process of this program, or of a copy of it under another name in the same folder.
    void start(const std::wstring& name, const wchar_t* role) {
        const std::wstring program = name.empty() ? program_ : program_.substr(0, program_.rfind(L'\\') + 1) + name;
        std::wstring line = GetCommandLineW(), plan = variable(L"ITO_PROBE_PLAN") + L";role=" + role;
        SetEnvironmentVariableW(L"ITO_PROBE_PLAN", plan.c_str());
        STARTUPINFOW startup{};
        startup.cb = sizeof startup;
        PROCESS_INFORMATION process{};
        const BOOL made = CreateProcessW(program.c_str(), line.data(), nullptr, nullptr, FALSE, CREATE_NO_WINDOW, nullptr, nullptr, &startup, &process);
        write("child", "\"role\": " + quoted(std::wstring(role)) + ", \"child\": " + std::to_string(process.dwProcessId) + ", \"error\": " + std::to_string(made ? 0 : GetLastError()));
        if (made) {
            CloseHandle(process.hThread);
            CloseHandle(process.hProcess);
        }
    }

    double began_ = now();
    HANDLE record_ = INVALID_HANDLE_VALUE;
    Plan plan_;
    std::wstring user_, engine_log_, local_, program_, temp_, settings_, last_event_;
    int events_ = 0;
};

}  // namespace

int wmain() {
    // Neither Windows nor Wine may show anything when the exception scenario ends the program.
    SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX | SEM_NOOPENFILEERRORBOX);
    return Probe().run();
}
