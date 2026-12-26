// logs\launcher_window.log: what the launcher's window did from its opening to its end, one line per fact, written at once.
#pragma once

#include <chrono>
#include <condition_variable>
#include <filesystem>
#include <mutex>
#include <string>
#include <string_view>
#include <thread>

namespace ito {

class WindowLog {
public:
    explicit WindowLog(const std::filesystem::path& folder, std::chrono::milliseconds late = std::chrono::seconds(2));
    ~WindowLog();
    WindowLog(const WindowLog&) = delete;
    WindowLog& operator=(const WindowLog&) = delete;

    void Write(std::string_view text);
    // The step of the shutdown that runs now. One that takes longer than `late` is written down while it still runs.
    void Step(std::string_view name);
    void EndStep();

private:
    using Clock = std::chrono::steady_clock;

    void Append(std::string_view text);
    void FinishStep();
    void Watch();

#ifdef _WIN32
    void* file_ = nullptr;
#else
    int file_ = -1;
#endif
    const std::chrono::milliseconds late_;
    std::mutex mutex_;
    std::condition_variable changed_;
    std::thread watcher_;  // only from the first step on
    std::string step_;
    Clock::time_point began_, next_;
    bool stop_ = false;
};

}  // namespace ito
