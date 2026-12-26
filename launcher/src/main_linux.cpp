#include <chrono>
#include <cstdio>
#include <filesystem>
#include <memory>
#include <optional>
#include <string>
#include <utility>

#include <SDL3/SDL.h>

#include "app.h"
#include "data_root.h"
#include "environment_linux.h"
#include "gaming_mode.h"
#include "python_backend.h"
#include "single_instance.h"
#include "terminal_linux.h"
#include "update_config.h"
#include "updater/update_platform.h"

namespace {

constexpr char kTitle[] = "It Takes One";
// As long as an updated launcher may need to close.
constexpr std::chrono::seconds kPatience(15);

int Fail(const std::string& text) {
    std::fprintf(stderr, "%s: %s\n", kTitle, text.c_str());
    SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_ERROR, kTitle, text.c_str(), nullptr);
    return 1;
}

}  // namespace

int main(int argc, char** argv) {
    if (const std::optional<int> code = ito::RunInTerminal(argc, argv, kTitle, ITO_MOD_VERSION)) return *code;
    ito::CleanEnvironment();
    const std::filesystem::path resources = ito::ResourcesOf(trg::update::CurrentExecutablePath());
    std::string error;
    const std::optional<ito::DataRoot> root = ito::FindDataRoot(ito::SystemDataRootFacts(), &error);
    if (!root) return Fail(error);

    ito::WindowLog log(root->path / "logs");
    log.Write("the files of the player are kept " + root->reason);
    ito::SingleInstance instance(root->path);
    switch (instance.Begin(kPatience)) {
        case ito::SingleInstance::Start::kShown:
            log.Write("another launcher of this folder is open; it is shown and this one ends");
            return 0;
        case ito::SingleInstance::Start::kFailed:
            log.Write("another launcher of this folder does not answer; this one ends");
            return Fail("Another launcher is open and does not answer. Close it, then try again.");
        case ito::SingleInstance::Start::kFirst: break;
    }

    ito::AppOptions options;
    options.root = root->path;
    options.resources = resources;
    options.version = ITO_MOD_VERSION;
    options.gaming_mode = ito::UnderGamescope();
    trg::update::UpdateConfig updates = ito::MakeUpdateConfig(resources, &log);
    updates.before_restart = [&instance](bool leaving) {
        if (leaving) instance.Leave();
        else instance.Begin(std::chrono::seconds(1));
    };
    options.updater = std::make_unique<trg::update::UpdateController>(std::move(updates));
    options.log = &log;
    options.backend = std::make_unique<ito::PythonBackend>(root->path, resources);
    options.report_backend = std::make_unique<ito::PythonBackend>(root->path, resources);
    options.show_requested = [&instance] { return instance.TakeShowRequest(); };
    options.opened = [&instance](ito::Host&) {
        instance.SetWake([] {
            SDL_Event event{};
            event.type = SDL_EVENT_USER;
            SDL_PushEvent(&event);
        });
    };
    const bool opened = ito::RunApp(std::move(options), &error);
    instance.SetWake(nullptr);
    if (opened) {
        log.Write("ends with exit code 0");
        return 0;
    }
    log.Write("the error is shown to the player; ends with exit code 1");
    return Fail("The launcher window could not be opened.\n" + error);
}
