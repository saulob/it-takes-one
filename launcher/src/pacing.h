// When the window draws: at the display's pace while something happens, almost never at rest. The cap comes from the frame
// pacer of dragons-crown-pro-pc, which draws all the time.
#pragma once

#include <algorithm>
#include <cstdint>

namespace ito {

class FramePacer {
public:
    static constexpr uint64_t kMs = 1'000'000;
    static constexpr uint64_t kFrame = 1'000 * kMs / 60;
    static constexpr uint64_t kRunningFrame = 1'000 * kMs / 30;  // a spinner and a progress bar
    static constexpr uint64_t kIdleFrame = 500 * kMs;            // the text cursor, and a game that ends
    static constexpr uint64_t kAwake = 500 * kMs;                // after input: hover, tooltips, focus
    static constexpr uint64_t kMinimizedRunning = 250 * kMs;
    static constexpr uint64_t kMinimizedIdle = 1'000 * kMs;

    void Wake(uint64_t now) { awake_until_ = std::max(awake_until_, now + kAwake); }
    void Drawn(uint64_t now) { last_ = now, drawn_ = true; }

    // Nanoseconds until the next frame is due; 0 means now.
    uint64_t Wait(uint64_t now, bool running, bool minimized) const {
        if (!drawn_) return 0;
        const uint64_t interval = minimized ? (running ? kMinimizedRunning : kMinimizedIdle) : now < awake_until_ ? kFrame : running ? kRunningFrame : kIdleFrame;
        const uint64_t passed = now - last_;
        return passed >= interval ? 0 : interval - passed;
    }

private:
    uint64_t last_ = 0, awake_until_ = 0;
    bool drawn_ = false;
};

}  // namespace ito
