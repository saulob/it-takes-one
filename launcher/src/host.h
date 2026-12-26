// The launcher's window: SDL3, an SDL renderer and Dear ImGui. Adapted from the host of dragons-crown-pro-pc.
#pragma once

#include <functional>
#include <mutex>
#include <optional>
#include <string>
#include <string_view>
#include <utility>

#include <imgui.h>

#include "graphics.h"
#include "pacing.h"
#include "placement.h"

union SDL_Event;
struct SDL_Renderer;
struct SDL_Window;

namespace ito {

// False for what a resting controller or sensor keeps sending.
bool WakesWindow(const SDL_Event& event);

class Host {
public:
    Host();
    ~Host() { Close({}); }

    bool Open(const char* title, const std::optional<WindowPlacement>& restore, bool software, std::string* error);
    void Show();
    // Waits until a frame is due, asleep; `running`: a command is being followed. False once the window was asked to close.
    bool NextFrame(bool running);
    void Wake();  // something on the page changed without input
    // Draws while Windows holds the loop during a move or resize of the window.
    void SetLiveDraw(std::function<void()> draw) { live_draw_ = std::move(draw); }
    void ClearCloseRequest() { close_requested_ = false; }
    const char* close_origin() const { return close_origin_; }  // of the last request
    // Ends the interface, the renderer and the window; `step` is told each part before it is closed.
    void Close(const std::function<void(std::string_view)>& step);
    void BeginFrame();
    void EndFrame(const ImVec4& clear);

    void Minimize();
    void Restore();
    void BrowseFolder(const std::string& start);  // the answer arrives through TakeFolder
    std::optional<std::string> TakeFolder();
    bool browsing() const { return browsing_; }
    bool TakeBrowseFailure();  // true once, when the system showed no folder window
    WindowState State() const;
    void* native_window() const;
    SDL_Renderer* renderer() const { return renderer_; }
    const Graphics& graphics() const { return graphics_; }
    float display_scale() const;
    // Whether the graphics device started over since the last call, which leaves every texture empty.
    bool TakeDeviceReset() { return std::exchange(device_reset_, false); }

    bool gaming_mode = false;  // set before Open
    // Shows the system's folder window, or answers without a list when there is none.
    void (*show_dialog)(void (*chosen)(void* self, const char* const* files, int filter), void* self, SDL_Window* window, const char* start);
    bool unhurried = true;  // off for the tests that only count frames
    bool rasterize = true;  // off for the tests that only measure the layout

private:
    static bool LiveEvent(void* self, SDL_Event* event);
    void WaitForEvent(unsigned long long ns, bool minimized);
    static void FolderChosen(void* self, const char* const* files, int filter);

    SDL_Window* window_ = nullptr;
    SDL_Renderer* renderer_ = nullptr;
    bool started_ = false, context_ = false, sdl_backend_ = false, renderer_backend_ = false;
    bool close_requested_ = false, browsing_ = false, browse_failed_ = false, device_reset_ = false;
    const char* close_origin_ = "";
    const void* focused_ = nullptr;  // the part of the page that had the focus last
    Graphics graphics_;
    FramePacer pacer_;
    std::function<void()> live_draw_;
    std::mutex mutex_;
    std::optional<std::string> folder_;
};

}  // namespace ito
