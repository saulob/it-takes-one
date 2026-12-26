#include "host.h"

#include <SDL3/SDL.h>
#include <imgui_internal.h>

#include <algorithm>
#include <cstdlib>
#include <string_view>
#include <utility>
#include <vector>

#include "backends/imgui_impl_sdl3.h"
#include "backends/imgui_impl_sdlrenderer3.h"

namespace ito {
namespace {

// In the order they are tried. The last one needs no graphics driver.
#ifdef _WIN32
constexpr const char* kRenderers[] = {"direct3d11", SDL_SOFTWARE_RENDERER};
#else
constexpr const char* kRenderers[] = {"opengl", "opengles2", SDL_SOFTWARE_RENDERER};
#endif
constexpr int kStickNoise = 8000;
constexpr Uint64 kPadPoll = 16 * FramePacer::kMs, kMinimizedPadPoll = 50 * FramePacer::kMs;

// Whether the renderer can do what the first frame needs, a texture of the size of the font atlas included.
bool Draws(SDL_Renderer* renderer) {
    constexpr int kSize = 512;
    const std::vector<unsigned char> pixels(static_cast<size_t>(kSize) * kSize * 4, 255);
    SDL_Texture* texture = SDL_CreateTexture(renderer, SDL_PIXELFORMAT_RGBA32, SDL_TEXTUREACCESS_STATIC, kSize, kSize);
    const bool drawn = texture && SDL_UpdateTexture(texture, nullptr, pixels.data(), kSize * 4) && SDL_SetRenderDrawColor(renderer, 0, 0, 0, 255) &&
                       SDL_RenderClear(renderer) && SDL_RenderTexture(renderer, texture, nullptr, nullptr) && SDL_RenderPresent(renderer);
    if (texture) {
        const std::string reason = SDL_GetError();
        SDL_DestroyTexture(texture);
        if (!drawn) SDL_SetError("%s", reason.c_str());
    }
    return drawn;
}

bool AnyKeyDown() {
    for (int key = ImGuiKey_NamedKey_BEGIN; key < ImGuiKey_NamedKey_END; ++key) {
        if (ImGui::IsKeyDown(static_cast<ImGuiKey>(key))) return true;
    }
    return false;
}

}  // namespace

bool WakesWindow(const SDL_Event& event) {
    if (event.type == SDL_EVENT_GAMEPAD_AXIS_MOTION) return std::abs(static_cast<int>(event.gaxis.value)) > kStickNoise;
    if (event.type >= SDL_EVENT_JOYSTICK_AXIS_MOTION && event.type <= SDL_EVENT_JOYSTICK_UPDATE_COMPLETE) return false;  // the gamepad events say it again
    return event.type != SDL_EVENT_GAMEPAD_UPDATE_COMPLETE && event.type != SDL_EVENT_GAMEPAD_SENSOR_UPDATE && event.type != SDL_EVENT_SENSOR_UPDATE;
}

void Host::Close(const std::function<void(std::string_view)>& step) {
    const auto closing = [&](const char* part) {
        if (step) step(part);
    };
    if (started_) SDL_RemoveEventWatch(LiveEvent, this);
    closing("interface");
    if (std::exchange(renderer_backend_, false)) ImGui_ImplSDLRenderer3_Shutdown();
    if (std::exchange(sdl_backend_, false)) ImGui_ImplSDL3_Shutdown();
    if (std::exchange(context_, false)) ImGui::DestroyContext();
    closing("renderer");
    if (renderer_) SDL_DestroyRenderer(std::exchange(renderer_, nullptr));
    closing("window");
    if (window_) SDL_DestroyWindow(std::exchange(window_, nullptr));
    closing("SDL");
    if (std::exchange(started_, false)) SDL_Quit();
}

Host::Host()
    : show_dialog([](void (*chosen)(void*, const char* const*, int), void* self, SDL_Window* window, const char* start) {
          SDL_ShowOpenFolderDialog(chosen, self, window, start, false);
      }) {}

bool Host::Open(const char* title, const std::optional<WindowPlacement>& restore, bool software, std::string* error) {
    const auto fail = [&](const char* what) {
        *error = std::string(what) + ": " + SDL_GetError();
        return false;
    };
    // Under Gamescope the window may not hold the focus, and SDL would drop the controller's buttons.
    if (gaming_mode) SDL_SetHint(SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS, "1");
    if (!SDL_Init(SDL_INIT_VIDEO | SDL_INIT_GAMEPAD) && !SDL_Init(SDL_INIT_VIDEO)) return fail("video");
    started_ = true;

    std::vector<Rect> areas;
    int count = 0;
    SDL_DisplayID* displays = SDL_GetDisplays(&count);
    for (int i = 0; displays && i < count; ++i) {
        SDL_Rect usable;
        if (SDL_GetDisplayUsableBounds(displays[i], &usable)) areas.push_back({usable.x, usable.y, usable.x + usable.w, usable.y + usable.h});
    }
    SDL_free(displays);
    if (areas.empty()) return fail("display");
    const float scale = std::max(SDL_GetDisplayContentScale(SDL_GetPrimaryDisplay()), 1.0f);
    const bool saved = !gaming_mode && restore && PlacementIsVisible(*restore, areas) && !IsFormerDefault(*restore);
    const Rect rect = saved ? restore->normal : gaming_mode ? areas.front() : DefaultPlacement(areas.front(), static_cast<int>(kDefaultWidth * scale), static_cast<int>(kDefaultHeight * scale));

    graphics_ = {};
    graphics_.requested = software ? SDL_SOFTWARE_RENDERER : kRenderers[0];
    for (const char* name : kRenderers) {
        if (software && name != std::string_view(SDL_SOFTWARE_RENDERER)) continue;
        const SDL_PropertiesID props = SDL_CreateProperties();
        SDL_SetStringProperty(props, SDL_PROP_WINDOW_CREATE_TITLE_STRING, title);
        SDL_SetNumberProperty(props, SDL_PROP_WINDOW_CREATE_X_NUMBER, rect.left);
        SDL_SetNumberProperty(props, SDL_PROP_WINDOW_CREATE_Y_NUMBER, rect.top);
        SDL_SetNumberProperty(props, SDL_PROP_WINDOW_CREATE_WIDTH_NUMBER, rect.width());
        SDL_SetNumberProperty(props, SDL_PROP_WINDOW_CREATE_HEIGHT_NUMBER, rect.height());
        SDL_SetBooleanProperty(props, SDL_PROP_WINDOW_CREATE_RESIZABLE_BOOLEAN, true);
        SDL_SetBooleanProperty(props, SDL_PROP_WINDOW_CREATE_HIDDEN_BOOLEAN, true);
        SDL_SetBooleanProperty(props, SDL_PROP_WINDOW_CREATE_FULLSCREEN_BOOLEAN, gaming_mode);
        SDL_SetBooleanProperty(props, SDL_PROP_WINDOW_CREATE_HIGH_PIXEL_DENSITY_BOOLEAN, true);
        window_ = SDL_CreateWindowWithProperties(props);
        SDL_DestroyProperties(props);
        if (!window_) return fail("window");
        renderer_ = SDL_CreateRenderer(window_, name);
        if (renderer_ && Draws(renderer_)) break;
        if (!graphics_.fallback.empty()) graphics_.fallback += "; ";
        graphics_.fallback += std::string(name) + (renderer_ ? " cannot draw: " : " cannot start: ") + SDL_GetError();
        if (renderer_) SDL_DestroyRenderer(std::exchange(renderer_, nullptr));
        SDL_DestroyWindow(std::exchange(window_, nullptr));
    }
    if (!renderer_) return fail("renderer");
    SDL_SetWindowMinimumSize(window_, std::min(static_cast<int>(kMinWidth * scale), rect.width()), std::min(static_cast<int>(kMinHeight * scale), rect.height()));
    graphics_.selected = SDL_GetRendererName(renderer_);
    // SDL only simulates it for the software renderer; there the frame cap alone paces the loop.
    SDL_SetRenderVSync(renderer_, graphics_.selected == SDL_SOFTWARE_RENDERER ? 0 : 1);
    SDL_GetRenderVSync(renderer_, &graphics_.vsync);
    graphics_.accelerated = ReadAdapter(renderer_, &graphics_.adapter);

    IMGUI_CHECKVERSION();
    ImGui::CreateContext();
    context_ = true;
    ImGuiIO& io = ImGui::GetIO();
    io.IniFilename = nullptr;
    io.LogFilename = nullptr;
    io.ConfigFlags |= ImGuiConfigFlags_NavEnableKeyboard | ImGuiConfigFlags_NavEnableGamepad;
    sdl_backend_ = ImGui_ImplSDL3_InitForSDLRenderer(window_, renderer_);
    renderer_backend_ = sdl_backend_ && ImGui_ImplSDLRenderer3_Init(renderer_);
    if (!renderer_backend_) return fail("interface");
    if (saved && restore->maximized) SDL_MaximizeWindow(window_);
    SDL_AddEventWatch(LiveEvent, this);
    Wake();
    return true;
}

void Host::Show() {
    SDL_ShowWindow(window_);
    SDL_RaiseWindow(window_);
}

void Host::Wake() { pacer_.Wake(SDL_GetTicksNS()); }

bool Host::NextFrame(bool running) {
    for (;;) {
        SDL_Event event;
        while (SDL_PollEvent(&event)) {
            ImGui_ImplSDL3_ProcessEvent(&event);
            const bool window = event.type == SDL_EVENT_WINDOW_CLOSE_REQUESTED && event.window.windowID == SDL_GetWindowID(window_);
            if (event.type == SDL_EVENT_QUIT || window) {
                if (!close_requested_) close_origin_ = !window ? "a quit request of the system" : (SDL_GetModState() & SDL_KMOD_ALT) ? "Alt+F4" : "the window's close button";
                close_requested_ = true;
            }
            if (event.type == SDL_EVENT_RENDER_DEVICE_RESET) {
                ImGui_ImplSDLRenderer3_DestroyDeviceObjects();
                device_reset_ = true;
            }
            if (WakesWindow(event)) Wake();
        }
        if (close_requested_) return false;
        const bool minimized = (SDL_GetWindowFlags(window_) & SDL_WINDOW_MINIMIZED) != 0;
        const Uint64 now = SDL_GetTicksNS(), wait = pacer_.Wait(now, running, minimized);
        if (wait == 0 || !unhurried) {
            pacer_.Drawn(now);
            return true;
        }
        WaitForEvent(wait, minimized);
    }
}

void Host::WaitForEvent(unsigned long long ns, bool minimized) {
    if (ns <= FramePacer::kFrame) SDL_DelayNS(ns);
    // With a controller connected SDL would look for events every millisecond.
    else if (SDL_HasJoystick()) SDL_DelayNS(std::min<Uint64>(ns, minimized ? kMinimizedPadPoll : kPadPoll));
    else SDL_WaitEventTimeout(nullptr, static_cast<Sint32>((ns + FramePacer::kMs - 1) / FramePacer::kMs));
}

bool Host::LiveEvent(void* self, SDL_Event* event) {
    Host& host = *static_cast<Host*>(self);
    if (event->type != SDL_EVENT_WINDOW_EXPOSED || event->window.data1 != 1 || !host.live_draw_) return true;
    const Uint64 now = SDL_GetTicksNS();
    host.pacer_.Wake(now);
    if (host.pacer_.Wait(now, true, false) == 0) {
        host.pacer_.Drawn(now);
        host.live_draw_();
    }
    return true;
}

void Host::BeginFrame() {
    ImGui_ImplSDLRenderer3_NewFrame();
    ImGui_ImplSDL3_NewFrame();
    const float scale = SDL_GetWindowDisplayScale(window_);
    ImGui::GetStyle().FontScaleDpi = scale > 0.0f ? scale : 1.0f;
    ImGui::NewFrame();
    // ImGui keeps the height the focus had in the sidebar, from which left and right miss the buttons of the page.
    if (const ImGuiWindow* focused = ImGui::GetCurrentContext()->NavWindow; std::exchange(focused_, focused) != focused && focused) ImGui::NavClearPreferredPosForAxis(ImGuiAxis_Y);
    if (AnyKeyDown()) Wake();  // a held key or stick repeats without events
}

void Host::EndFrame(const ImVec4& clear) {
    ImGui::Render();
    if (SDL_GetWindowFlags(window_) & SDL_WINDOW_MINIMIZED) return;
    const ImGuiIO& io = ImGui::GetIO();
    SDL_SetRenderScale(renderer_, io.DisplayFramebufferScale.x, io.DisplayFramebufferScale.y);
    SDL_SetRenderDrawColorFloat(renderer_, clear.x, clear.y, clear.z, 1.0f);
    SDL_RenderClear(renderer_);
    if (rasterize) ImGui_ImplSDLRenderer3_RenderDrawData(ImGui::GetDrawData(), renderer_);
    SDL_RenderPresent(renderer_);
}

float Host::display_scale() const { return SDL_GetWindowDisplayScale(window_); }

void Host::Minimize() { SDL_MinimizeWindow(window_); }

void Host::Restore() {
    if (SDL_GetWindowFlags(window_) & SDL_WINDOW_MINIMIZED) SDL_RestoreWindow(window_);
    SDL_RaiseWindow(window_);
}

void Host::FolderChosen(void* self, const char* const* files, int) {
    Host& host = *static_cast<Host*>(self);
    const std::lock_guard lock(host.mutex_);
    host.folder_ = files && *files ? *files : "";
    host.browse_failed_ = !files;
    SDL_Event event{};
    event.type = SDL_EVENT_USER;
    SDL_PushEvent(&event);
}

void Host::BrowseFolder(const std::string& start) {
    if (std::exchange(browsing_, true)) return;
    show_dialog(FolderChosen, this, window_, start.empty() ? nullptr : start.c_str());
}

std::optional<std::string> Host::TakeFolder() {
    const std::lock_guard lock(mutex_);
    std::optional<std::string> folder = std::exchange(folder_, std::nullopt);
    if (folder) browsing_ = false;
    return folder;
}

bool Host::TakeBrowseFailure() {
    const std::lock_guard lock(mutex_);
    return std::exchange(browse_failed_, false);
}

WindowState Host::State() const {
    int x = 0, y = 0, width = 0, height = 0;
    SDL_GetWindowPosition(window_, &x, &y);
    SDL_GetWindowSize(window_, &width, &height);
    const SDL_WindowFlags flags = SDL_GetWindowFlags(window_);
    return {{x, y, x + width, y + height}, (flags & SDL_WINDOW_MAXIMIZED) != 0, (flags & SDL_WINDOW_MINIMIZED) != 0};
}

void* Host::native_window() const {
#ifdef _WIN32
    return SDL_GetPointerProperty(SDL_GetWindowProperties(window_), SDL_PROP_WINDOW_WIN32_HWND_POINTER, nullptr);
#else
    return nullptr;
#endif
}

}  // namespace ito
