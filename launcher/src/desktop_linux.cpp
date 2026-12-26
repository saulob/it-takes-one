#include "handover.h"

namespace ito {
namespace {

// Wayland shows no program the windows of another one, and the window manager or Gamescope puts a new window in front by itself.
class QuietDesktop : public Desktop {
public:
    bool sees_windows() const override { return false; }
    std::vector<GameWindow> Windows(unsigned long) override { return {}; }
    InFront Front(unsigned long) override { return InFront::kOther; }
    void LetComeForward(unsigned long) override {}
    bool BringForward(const GameWindow&) override { return false; }
};

}  // namespace

std::unique_ptr<Desktop> SystemDesktop() { return std::make_unique<QuietDesktop>(); }

}  // namespace ito
