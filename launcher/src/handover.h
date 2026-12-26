// From the launcher to the game: the launcher stays until the game has a window of its own, brings it forward once and makes room.
#pragma once

#include <chrono>
#include <cstdint>
#include <functional>
#include <memory>
#include <optional>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace ito {

struct GameWindow {
    std::uintptr_t handle = 0;
    std::string kind;  // its class
    int width = 0, height = 0;
    bool minimized = false;
};

enum class InFront { kLauncher, kGame, kOther };

// What the handover asks the system for.
class Desktop {
public:
    virtual ~Desktop() = default;
    // Without it the engine's own signs of life take the place of the game's window.
    virtual bool sees_windows() const { return true; }
    virtual std::vector<GameWindow> Windows(unsigned long pid) = 0;  // visible, top level, without an owner
    virtual InFront Front(unsigned long pid) = 0;
    virtual void LetComeForward(unsigned long pid) = 0;
    virtual bool BringForward(const GameWindow& window) = 0;  // restores a minimized one
};

std::unique_ptr<Desktop> SystemDesktop();

// The game's own window among the splash screens, message boxes and helpers of its start.
std::optional<GameWindow> MainWindow(const std::vector<GameWindow>& windows);

class Handover {
public:
    using Clock = std::chrono::steady_clock;
    static constexpr std::chrono::milliseconds kInterval{200};
    static constexpr std::chrono::seconds kLate{60};  // from here on it only looks when the launcher draws anyway

    Handover(Desktop& desktop, std::function<void(std::string_view)> note) : desktop_(desktop), note_(std::move(note)) {}

    void Start(unsigned long pid, Clock::time_point now);
    void Stop() { pid_ = 0; }
    // Whether the launcher has to keep its pace to notice the window.
    bool eager() const { return pid_ != 0 && !late_; }
    bool waiting() const { return pid_ != 0; }
    // True once for each start: the launcher has to minimize now. Nothing touches the focus after that.
    bool Update(Clock::time_point now);
    // The same, for a desktop that sees no windows: true once, when the engine shows that it runs.
    bool EngineRuns(Clock::time_point now);

private:
    Desktop& desktop_;
    std::function<void(std::string_view)> note_;
    unsigned long pid_ = 0;
    std::uintptr_t seen_ = 0;
    bool late_ = false;
    Clock::time_point began_{}, next_{};
};

}  // namespace ito
