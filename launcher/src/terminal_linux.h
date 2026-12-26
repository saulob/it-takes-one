// What the Linux launcher does in a terminal, without a window.
#pragma once

#include <optional>

namespace ito {

// `--version` and `--check`: the exit code, or nothing for the window.
std::optional<int> RunInTerminal(int argc, char** argv, const char* title, const char* version);

}  // namespace ito
