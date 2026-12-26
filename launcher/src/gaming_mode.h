// Steam's Gaming Mode: Gamescope shows one program at a time, without a desktop around it.
#pragma once

#include <cstdlib>
#include <cstring>

namespace ito {

inline bool UnderGamescope(const char* gamescope_display, const char* current_desktop) {
    return (gamescope_display && *gamescope_display) || (current_desktop && std::strstr(current_desktop, "gamescope"));
}

inline bool UnderGamescope() { return UnderGamescope(std::getenv("GAMESCOPE_WAYLAND_DISPLAY"), std::getenv("XDG_CURRENT_DESKTOP")); }

}  // namespace ito
