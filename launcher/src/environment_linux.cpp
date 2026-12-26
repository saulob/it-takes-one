#include "environment_linux.h"

#include <cstdlib>
#include <sstream>

namespace ito {

std::string WithoutFolder(const std::string& list, const std::string& folder) {
    std::string kept;
    std::istringstream entries(list);
    for (std::string entry; std::getline(entries, entry, ':');) {
        const bool inside = entry == folder || entry.starts_with(folder + "/");
        if (entry.empty() || inside) continue;
        kept += (kept.empty() ? "" : ":") + entry;
    }
    return kept;
}

void CleanEnvironment() {
    for (const char* name : {"PYTHONHOME", "PYTHONPATH"}) unsetenv(name);
    const char* appdir = std::getenv("APPDIR");
    if (!appdir || !*appdir) return;
    for (const char* name : {"LD_LIBRARY_PATH", "LD_PRELOAD"}) {
        const char* value = std::getenv(name);
        if (!value) continue;
        const std::string kept = WithoutFolder(value, appdir);
        if (kept == value) continue;
        if (kept.empty()) unsetenv(name);
        else setenv(name, kept.c_str(), 1);
    }
}

}  // namespace ito
