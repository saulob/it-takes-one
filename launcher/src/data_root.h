// Where the Linux launcher keeps the player's files. The AppImage itself is mounted read-only.
#pragma once

#include <filesystem>
#include <optional>
#include <string>

namespace ito {

struct DataRootFacts {
    std::string chosen;                // ITO_DATA_DIR
    std::filesystem::path appimage;    // empty outside an AppImage
    std::filesystem::path appdir;      // its mount
    std::filesystem::path executable;
    std::string xdg_data_home, home;
};

struct DataRoot {
    std::filesystem::path path;
    std::string reason;  // for the window log
};

DataRootFacts SystemDataRootFacts();
// The folder, made and writable; nothing with `error` set when there is none.
std::optional<DataRoot> FindDataRoot(const DataRootFacts& facts, std::string* error);
// The program's own files, beside the executable's folder in the package.
std::filesystem::path ResourcesOf(const std::filesystem::path& executable);

}  // namespace ito
