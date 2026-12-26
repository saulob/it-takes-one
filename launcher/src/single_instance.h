// One launcher for each data folder on Linux: a second start shows the window of the first and ends.
#pragma once

#include <atomic>
#include <chrono>
#include <filesystem>
#include <functional>
#include <mutex>
#include <string>
#include <thread>

namespace ito {

class SingleInstance {
public:
    enum class Start {
        kFirst,
        kShown,  // another launcher answered and shows itself
        kFailed,
    };

    explicit SingleInstance(const std::filesystem::path& folder);
    ~SingleInstance() { Leave(); }
    SingleInstance(const SingleInstance&) = delete;
    SingleInstance& operator=(const SingleInstance&) = delete;

    // Waits up to `patience` for a launcher that is closing.
    Start Begin(std::chrono::milliseconds patience);
    void Leave();  // the next start becomes the first
    bool TakeShowRequest() { return show_.exchange(false); }
    void SetWake(std::function<void()> wake);  // called on another thread after a request

private:
    bool Listen();
    bool AskOther();
    void Serve();

    std::string name_;
    int listener_ = -1, stop_ = -1;
    std::thread server_;
    std::atomic<bool> show_{false};
    std::mutex mutex_;
    std::function<void()> wake_;
};

}  // namespace ito
