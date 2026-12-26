#pragma once

#include <filesystem>

#include <trg/launcher.h>

namespace ito {

// The system's fonts on Windows; the package's own on Linux, where no font is sure to be there.
trg::Fonts LoadFonts(const std::filesystem::path& resources);

}  // namespace ito
