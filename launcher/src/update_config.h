// Where updates come from. The program for trying the update banner by hand (tests/update_ui_config.cpp) has its own.
#pragma once

#include <filesystem>

#include "updater/update_controller.h"
#include "window_log.h"

namespace ito {

trg::update::UpdateConfig MakeUpdateConfig(const std::filesystem::path& install_dir, WindowLog* log);

// A repository checkout or its build folder, never a release folder: it is not updated in place.
bool IsDevelopmentInstallDir(const std::filesystem::path& install_dir);

}  // namespace ito
