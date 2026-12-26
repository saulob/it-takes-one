// The launcher's main loop, from the window opening to its end.
#pragma once

#include <filesystem>
#include <functional>
#include <memory>
#include <optional>
#include <string>

#include "bug_report.h"
#include "handover.h"
#include "host.h"
#include "model.h"
#include "updater/update_controller.h"
#include "window_log.h"

namespace trg {
class Launcher;
struct LauncherConfig;
}

namespace ito {

struct AppOptions {
    std::filesystem::path root;       // the folder of the player's files: user and logs
    std::filesystem::path resources;  // the folder of the program's own files: app and runtime; the same one on Windows
    std::string version;         // of the mod and of this launcher
    std::unique_ptr<trg::update::UpdateController> updater;  // none: no update banner and no check
    std::unique_ptr<Backend> backend;
    std::unique_ptr<Backend> report_backend;  // of the Bug Report page, which works beside a running game
    std::function<void(Host&)> opened;
    std::function<void()> before_play;
    std::function<bool()> show_requested;                 // whether another start of the launcher asks for this window
    std::function<void(const std::string& path)> reveal;  // default: the file manager
    std::unique_ptr<Desktop> desktop;                     // default: the system's
    // For the tests, which run without a real window: called after every frame, true closes the launcher.
    std::function<bool(Host&, Model&, BugReport&, trg::Launcher&)> after_frame;
    bool software_renderer = false;
    bool gaming_mode = false;  // Steam's Gaming Mode: the window fills the screen and stays, and folders are chosen in it
    WindowLog* log = nullptr;
};

// Where TRG's header text ends (Launcher::DrawHeader's layout), so the update banner leaves it uncovered.
float HeaderTextRight(const trg::LauncherConfig& config);

// False with `error` set when no window could be opened.
bool RunApp(AppOptions options, std::string* error);

}  // namespace ito
