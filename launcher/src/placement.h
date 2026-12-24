// Where the window was left, so it opens there again. From the launcher of dragons-crown-pro-pc.
#pragma once

#include <algorithm>
#include <optional>
#include <span>

#include <trg/settings.h>

namespace ito {

struct Rect {
    int left = 0, top = 0, right = 0, bottom = 0;

    int width() const { return right - left; }
    int height() const { return bottom - top; }
    bool operator==(const Rect&) const = default;
};

struct WindowPlacement {
    Rect normal;  // the restored rectangle
    bool maximized = false;
    bool operator==(const WindowPlacement&) const = default;
};

struct WindowState {
    Rect rect;  // means nothing while minimized
    bool maximized = false, minimized = false;
};

// At 96 DPI.
inline constexpr int kDefaultWidth = 1080, kDefaultHeight = 730, kMinWidth = 900, kMinHeight = 560;
inline constexpr int kFormerWidth = 820, kFormerHeight = 490;  // what the launcher opened with, and saved, when it had one page

inline constexpr int kMinPlacementWidth = 320, kMinPlacementHeight = 240;
inline constexpr int kMinVisibleWidth = 100, kMinVisibleHeight = 50;

// A saved window is only restored if enough of it lies on a display to be grabbed.
inline bool PlacementIsVisible(const WindowPlacement& placement, std::span<const Rect> work_areas) {
    if (placement.normal.width() < kMinPlacementWidth || placement.normal.height() < kMinPlacementHeight) return false;
    return std::any_of(work_areas.begin(), work_areas.end(), [&](const Rect& area) {
        return std::min(placement.normal.right, area.right) - std::max(placement.normal.left, area.left) >= kMinVisibleWidth &&
               std::min(placement.normal.bottom, area.bottom) - std::max(placement.normal.top, area.top) >= kMinVisibleHeight;
    });
}

// A size nobody chose: the former default at any usual display scale.
inline bool IsFormerDefault(const WindowPlacement& placement) {
    for (int percent = 100; percent <= 300; percent += 25) {
        if (placement.normal.width() == kFormerWidth * percent / 100 && placement.normal.height() == kFormerHeight * percent / 100) return !placement.maximized;
    }
    return false;
}

// The window's default size, kept within a work area smaller than it.
inline Rect DefaultPlacement(const Rect& area, int width, int height) {
    width = std::min(width, area.width());
    height = std::min(height, area.height());
    const int left = area.left + (area.width() - width) / 2, top = area.top + (area.height() - height) / 2;
    return {left, top, left + width, top + height};
}

inline WindowPlacement ReadPlacement(const trg::SettingsStore& settings) {
    WindowPlacement placement;
    placement.normal.left = settings.GetInt("window_x", 0);
    placement.normal.top = settings.GetInt("window_y", 0);
    placement.normal.right = placement.normal.left + settings.GetInt("window_width", 0);
    placement.normal.bottom = placement.normal.top + settings.GetInt("window_height", 0);
    placement.maximized = settings.GetBool("window_maximized", false);
    return placement;
}

inline void WritePlacement(trg::SettingsStore& settings, const WindowPlacement& placement) {
    settings.SetInt("window_x", placement.normal.left);
    settings.SetInt("window_y", placement.normal.top);
    settings.SetInt("window_width", placement.normal.width());
    settings.SetInt("window_height", placement.normal.height());
    settings.SetBool("window_maximized", placement.maximized);
}

// A maximized or minimized window keeps the rectangle it goes back to.
inline void ObservePlacement(WindowPlacement& placement, const WindowState& state) {
    if (state.minimized) return;
    placement.maximized = state.maximized;
    if (!state.maximized) placement.normal = state.rect;
}

}  // namespace ito
