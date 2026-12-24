#include "window_log.h"

#include <windows.h>

#include <cstdio>
#include <system_error>
#include <utility>

namespace ito {
namespace {

constexpr unsigned long long kMostBytes = 512 * 1024;

long long Milliseconds(std::chrono::steady_clock::duration time) { return std::chrono::duration_cast<std::chrono::milliseconds>(time).count(); }

}  // namespace

WindowLog::WindowLog(const std::filesystem::path& folder, std::chrono::milliseconds late) : late_(late) {
    std::error_code ignored;
    std::filesystem::create_directories(folder, ignored);
    const std::filesystem::path path = folder / L"launcher_window.log";
    if (const auto size = std::filesystem::file_size(path, ignored); !ignored && size > kMostBytes)
        MoveFileExW(path.c_str(), (folder / L"launcher_window.old.log").c_str(), MOVEFILE_REPLACE_EXISTING);
    // build.ps1 -Run writes to the same file while the launcher is open.
    const HANDLE file = CreateFileW(path.c_str(), FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (file != INVALID_HANDLE_VALUE) file_ = file;
}

WindowLog::~WindowLog() {
    {
        const std::lock_guard lock(mutex_);
        FinishStep();
        stop_ = true;
    }
    changed_.notify_all();
    if (watcher_.joinable()) watcher_.join();
    if (file_) CloseHandle(file_);
}

void WindowLog::Append(std::string_view text) {
    if (!file_) return;
    SYSTEMTIME now;
    GetLocalTime(&now);
    char head[64];
    std::snprintf(head, sizeof head, "%04u-%02u-%02u %02u:%02u:%02u.%03u window %lu: ", now.wYear, now.wMonth, now.wDay, now.wHour, now.wMinute, now.wSecond, now.wMilliseconds,
                  GetCurrentProcessId());
    const std::string line = head + std::string(text) + "\r\n";
    DWORD written = 0;
    WriteFile(file_, line.data(), static_cast<DWORD>(line.size()), &written, nullptr);
}

void WindowLog::Write(std::string_view text) {
    const std::lock_guard lock(mutex_);
    Append(text);
}

void WindowLog::FinishStep() {
    if (step_.empty()) return;
    Append(std::exchange(step_, {}) + ": done after " + std::to_string(Milliseconds(Clock::now() - began_)) + " ms");
}

void WindowLog::Step(std::string_view name) {
    {
        const std::lock_guard lock(mutex_);
        FinishStep();
        step_ = name;
        began_ = Clock::now();
        next_ = began_ + late_;
        if (!watcher_.joinable()) watcher_ = std::thread(&WindowLog::Watch, this);
    }
    changed_.notify_all();
}

void WindowLog::EndStep() {
    const std::lock_guard lock(mutex_);
    FinishStep();
}

void WindowLog::Watch() {
    std::unique_lock lock(mutex_);
    while (!stop_) {
        if (step_.empty()) {
            changed_.wait(lock);
            continue;
        }
        const Clock::time_point due = next_;
        changed_.wait_until(lock, due);
        const Clock::time_point now = Clock::now();
        if (stop_ || step_.empty() || now < next_) continue;
        Append(step_ + ": still running after " + std::to_string(Milliseconds(now - began_)) + " ms");
        next_ = now + (now - began_);  // each wait twice as long as the one before
    }
}

}  // namespace ito
