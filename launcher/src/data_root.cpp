#include "data_root.h"

#include <cstdlib>
#include <system_error>
#include <unistd.h>

#include "updater/update_paths.h"
#include "updater/update_platform.h"

namespace ito {
namespace {

namespace fs = std::filesystem;

constexpr char kFolder[] = "ItTakesOne";

std::string Variable(const char* name) {
    const char* value = std::getenv(name);
    return value ? value : "";
}

bool Usable(const fs::path& folder, const fs::path& appdir) {
    if (!appdir.empty() && trg::update::PathIsWithin(folder, appdir)) return false;
    std::error_code failed;
    fs::create_directories(folder, failed);
    return !failed && access(folder.c_str(), R_OK | W_OK | X_OK) == 0;
}

}  // namespace

DataRootFacts SystemDataRootFacts() {
    DataRootFacts facts;
    facts.chosen = Variable("ITO_DATA_DIR");
    trg::update::HasOriginalAppImage(facts.appimage);
    facts.executable = trg::update::CurrentExecutablePath();
    // An AppImage that started this program from outside leaves its own APPDIR behind.
    if (const fs::path appdir = Variable("APPDIR"); !appdir.empty() && trg::update::PathIsWithin(facts.executable, appdir)) facts.appdir = appdir;
    facts.xdg_data_home = Variable("XDG_DATA_HOME");
    facts.home = Variable("HOME");
    return facts;
}

std::optional<DataRoot> FindDataRoot(const DataRootFacts& facts, std::string* error) {
    if (!facts.chosen.empty()) {
        const fs::path chosen(facts.chosen);
        if (chosen.is_absolute() && Usable(chosen, facts.appdir)) return DataRoot{chosen, "ITO_DATA_DIR"};
        *error = "The folder named by ITO_DATA_DIR cannot be used: " + facts.chosen;
        return std::nullopt;
    }
    if (!facts.appimage.empty()) {
        if (const fs::path beside = facts.appimage.parent_path() / kFolder; Usable(beside, facts.appdir)) return DataRoot{beside, "beside the AppImage"};
    } else if (const fs::path own = facts.executable.parent_path() / kFolder; Usable(own, facts.appdir)) {
        return DataRoot{own, "beside the program"};
    }
    // A relative XDG_DATA_HOME is to be ignored, as its specification says.
    fs::path data(facts.xdg_data_home);
    if (!data.is_absolute()) data = facts.home.empty() ? fs::path() : fs::path(facts.home) / ".local" / "share";
    if (data.is_absolute() && Usable(data / kFolder, facts.appdir)) return DataRoot{data / kFolder, "the user's data folder"};
    *error = "No folder for the saves and settings could be written. Move the AppImage to a folder of your own.";
    return std::nullopt;
}

std::filesystem::path ResourcesOf(const std::filesystem::path& executable) {
    const fs::path packaged = (executable.parent_path() / ".." / "share" / "it-takes-one").lexically_normal();
    std::error_code ignored;
    return fs::is_directory(packaged, ignored) ? packaged : executable.parent_path();
}

}  // namespace ito
