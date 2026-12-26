#include "process.h"

#include <windows.h>

#include <cstddef>
#include <memory>
#include <utility>

namespace ito {
namespace {

constexpr int kQuietPolls = 100, kLastPolls = 25;  // when the output is looked at less often, and how long after the end of the process

struct Handle {
    HANDLE value = nullptr;
    ~Handle() {
        if (value) CloseHandle(value);
    }
    HANDLE Release() { return std::exchange(value, nullptr); }
};

std::string SystemError(DWORD code) {
    wchar_t* text = nullptr;
    const DWORD length = FormatMessageW(FORMAT_MESSAGE_ALLOCATE_BUFFER | FORMAT_MESSAGE_FROM_SYSTEM | FORMAT_MESSAGE_IGNORE_INSERTS, nullptr, code, 0,
                                        reinterpret_cast<wchar_t*>(&text), 0, nullptr);
    std::string result = "error " + std::to_string(code);
    if (length) result += ": " + Narrow(std::wstring_view(text, length));
    LocalFree(text);
    while (!result.empty() && (result.back() == '\n' || result.back() == '\r')) result.pop_back();
    return result;
}

}  // namespace

std::wstring Widen(std::string_view utf8) {
    const int size = MultiByteToWideChar(CP_UTF8, 0, utf8.data(), static_cast<int>(utf8.size()), nullptr, 0);
    std::wstring wide(static_cast<size_t>(size), L'\0');
    MultiByteToWideChar(CP_UTF8, 0, utf8.data(), static_cast<int>(utf8.size()), wide.data(), size);
    return wide;
}

std::string Narrow(std::wstring_view wide) {
    const int size = WideCharToMultiByte(CP_UTF8, 0, wide.data(), static_cast<int>(wide.size()), nullptr, 0, nullptr, nullptr);
    std::string text(static_cast<size_t>(size), '\0');
    WideCharToMultiByte(CP_UTF8, 0, wide.data(), static_cast<int>(wide.size()), text.data(), size, nullptr, nullptr);
    return text;
}

Argument ArgumentOf(std::string_view utf8) { return Widen(utf8); }

std::wstring CommandLine(const std::vector<std::wstring>& arguments) {
    std::wstring line;
    for (const std::wstring& argument : arguments) {
        if (!line.empty()) line += L' ';
        if (!argument.empty() && argument.find_first_of(L" \t\n\v\"") == std::wstring::npos) {
            line += argument;
            continue;
        }
        line += L'"';
        size_t slashes = 0;
        for (const wchar_t c : argument) {
            if (c == L'\\') {
                ++slashes;
                continue;
            }
            line.append(c == L'"' ? slashes * 2 + 1 : slashes, L'\\');
            slashes = 0;
            line += c;
        }
        line.append(slashes * 2, L'\\');
        line += L'"';
    }
    return line;
}

ChildProcess::~ChildProcess() { Detach(); }

bool ChildProcess::Start(const std::filesystem::path& program, const std::vector<Argument>& arguments, const std::filesystem::path& folder, std::string* error) {
    Close();
    SECURITY_ATTRIBUTES inherit{sizeof inherit, nullptr, TRUE};
    Handle child_input, own_input, own_output, child_output;
    const auto fail = [&](DWORD code) {
        if (error) *error = SystemError(code);
        return false;
    };
    if (!CreatePipe(&child_input.value, &own_input.value, &inherit, 0) || !CreatePipe(&own_output.value, &child_output.value, &inherit, 0)) return fail(GetLastError());
    SetHandleInformation(own_input.value, HANDLE_FLAG_INHERIT, 0);
    SetHandleInformation(own_output.value, HANDLE_FLAG_INHERIT, 0);

    // Only the two pipe ends are inherited, never another handle of the launcher.
    HANDLE inherited[] = {child_input.value, child_output.value};
    SIZE_T size = 0;
    InitializeProcThreadAttributeList(nullptr, 1, 0, &size);
    const auto storage = std::make_unique<std::byte[]>(size);
    STARTUPINFOEXW startup{};
    startup.StartupInfo.cb = sizeof startup;
    startup.lpAttributeList = reinterpret_cast<LPPROC_THREAD_ATTRIBUTE_LIST>(storage.get());
    if (!InitializeProcThreadAttributeList(startup.lpAttributeList, 1, 0, &size)) return fail(GetLastError());
    const bool listed = UpdateProcThreadAttribute(startup.lpAttributeList, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST, inherited, sizeof inherited, nullptr, nullptr) != 0;
    startup.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
    startup.StartupInfo.hStdInput = child_input.value;
    startup.StartupInfo.hStdOutput = child_output.value;
    startup.StartupInfo.hStdError = child_output.value;

    std::vector<std::wstring> all{program.wstring()};
    all.insert(all.end(), arguments.begin(), arguments.end());
    std::wstring line = CommandLine(all);
    PROCESS_INFORMATION created{};
    const bool ok = listed && CreateProcessW(program.c_str(), line.data(), nullptr, nullptr, TRUE, CREATE_NO_WINDOW | EXTENDED_STARTUPINFO_PRESENT, nullptr, folder.c_str(),
                                             &startup.StartupInfo, &created);
    const DWORD code = GetLastError();
    DeleteProcThreadAttributeList(startup.lpAttributeList);
    if (!ok) return fail(code);
    CloseHandle(created.hThread);
    process_ = created.hProcess;
    pid_ = created.dwProcessId;
    input_ = own_input.Release();
    output_ = own_output.Release();
    finished_ = false;
    stop_ = false;
    lines_.clear();
    reader_ = std::thread(&ChildProcess::Read, this);
    return true;
}

void ChildProcess::Read() {
    std::string pending;
    char buffer[4096];
    DWORD count = 0;
    int quiet = 0, ended = 0;
    // Polled, not blocked: the child may outlive the launcher and keep its end of the pipe open.
    while (!stop_ && PeekNamedPipe(output_, nullptr, 0, nullptr, &count, nullptr)) {
        if (count == 0) {
            if (WaitForSingleObject(process_, 0) == WAIT_OBJECT_0 && ++ended > kLastPolls) break;
            Sleep(++quiet < kQuietPolls || ended ? 10 : 50);
            continue;
        }
        quiet = 0;
        if (!ReadFile(output_, buffer, sizeof buffer, &count, nullptr) || count == 0) break;
        pending.append(buffer, count);
        size_t begin = 0;
        std::vector<std::string> complete;
        for (size_t end; (end = pending.find('\n', begin)) != std::string::npos; begin = end + 1) {
            complete.push_back(pending.substr(begin, end - begin));
            if (complete.back().ends_with('\r')) complete.back().pop_back();
        }
        pending.erase(0, begin);
        const std::lock_guard lock(mutex_);
        lines_.insert(lines_.end(), std::make_move_iterator(complete.begin()), std::make_move_iterator(complete.end()));
    }
    const std::lock_guard lock(mutex_);
    if (!pending.empty()) lines_.push_back(std::move(pending));
    finished_ = true;
}

bool ChildProcess::Send(std::string_view text) {
    DWORD written = 0;
    return input_ && WriteFile(input_, text.data(), static_cast<DWORD>(text.size()), &written, nullptr) && written == text.size();
}

std::vector<std::string> ChildProcess::TakeLines() {
    const std::lock_guard lock(mutex_);
    return std::exchange(lines_, {});
}

bool ChildProcess::TakeExit(int* code) {
    if (!process_) return false;
    {
        const std::lock_guard lock(mutex_);
        if (!finished_ || !lines_.empty()) return false;
    }
    if (WaitForSingleObject(process_, 0) != WAIT_OBJECT_0) return false;
    DWORD exit = 0;
    GetExitCodeProcess(process_, &exit);
    if (code) *code = static_cast<int>(exit);
    Close();
    return true;
}

void ChildProcess::Kill() {
    if (!process_) return;
    TerminateProcess(process_, 1);
    WaitForSingleObject(process_, 5000);
    Close();
}

void ChildProcess::Detach() { Close(); }

void ChildProcess::Close() {
    if (input_) CloseHandle(std::exchange(input_, nullptr));
    stop_ = true;
    if (reader_.joinable()) reader_.join();
    if (output_) CloseHandle(std::exchange(output_, nullptr));
    if (process_) CloseHandle(std::exchange(process_, nullptr));
    pid_ = 0;
}

}  // namespace ito
