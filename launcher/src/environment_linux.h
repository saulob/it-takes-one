#pragma once

#include <string>

namespace ito {

// The entries of a PATH-like list that do not lie in `folder`.
std::string WithoutFolder(const std::string& list, const std::string& folder);
// Takes back what AppRun set for this process alone: the loader has read it, and no other program may inherit it.
void CleanEnvironment();

}  // namespace ito
