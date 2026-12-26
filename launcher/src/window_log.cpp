#include "window_log.h"

#ifdef _WIN32
#include <windows.h>
#else
#include <fcntl.h>
#include <sys/time.h>
#include <unistd.h>
#endif

#include <cstdio>
#include <ctime>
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
        std::filesystem::rename(path, folder / L"launcher_window.old.log", ignored);
#ifdef _WIN32
    // build.ps1 -Run writes to the same file while the launcher is open.
    const HANDLE file = CreateFileW(path.c_str(), FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (file != INVALID_HANDLE_VALUE) file_ = file;
#else
    file_ = open(path.c_str(), O_WRONLY | O_APPEND | O_CREAT | O_CLOEXEC, 0644);
#endif
}

WindowLog::~WindowLog() {
    {
        const std::lock_guard lock(mutex_);
        FinishStep();
        stop_ = true;
    }
    changed_.notify_all();
    if (watcher_.joinable()) watcher_.join();
#ifdef _WIN32
    if (file_) CloseHandle(file_);
#else
    if (file_ >= 0) close(file_);
#endif
}

void WindowLog::Append(std::string_view text) {
    char head[64];
#ifdef _WIN32
    if (!file_) return;
    SYSTEMTIME now;
    GetLocalTime(&now);
    std::snprintf(head, sizeof head, "%04u-%02u-%02u %02u:%02u:%02u.%03u window %lu: ", now.wYear, now.wMonth, now.wDay, now.wHour, now.wMinute, now.wSecond, now.wMilliseconds,
                  GetCurrentProcessId());
#else
    if (file_ < 0) return;
    timeval now{};
    gettimeofday(&now, nullptr);
    tm local{};
    localtime_r(&now.tv_sec, &local);
    const size_t length = std::strftime(head, sizeof head, "%Y-%m-%d %H:%M:%S", &local);
    std::snprintf(head + length, sizeof head - length, ".%03d window %ld: ", static_cast<int>(now.tv_usec / 1000), static_cast<long>(getpid()));
#endif
    const std::string line = head + std::string(text) + "\r\n";
#ifdef _WIN32
    DWORD written = 0;
    WriteFile(file_, line.data(), static_cast<DWORD>(line.size()), &written, nullptr);
#else
    [[maybe_unused]] const ssize_t written = write(file_, line.data(), line.size());
#endif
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
