// The launcher's own folder window, for mouse, keyboard and controller. It stands in for the desktop's where there is none. Adapted
// from file_browser and package_browser of alienation-pc.
#pragma once

#include <filesystem>
#include <optional>
#include <string>
#include <vector>

#include <trg/launcher.h>

namespace ito {

struct FolderListing {
    std::vector<std::string> folders;  // UTF-8, sorted without regard to case
    bool readable = false;
};

struct Place {
    std::string label;
    std::filesystem::path path;
};

FolderListing ListFolders(const std::filesystem::path& folder);
// The folders worth jumping to that exist under `home` and the usual places of mounted disks.
std::vector<Place> UsualPlaces(const std::filesystem::path& home, const std::vector<std::filesystem::path>& mounts);

class FolderBrowser {
public:
    void Open(const std::string& start);
    bool active() const { return active_; }
    // The chosen folder, or an empty text when the player closed the window.
    std::optional<std::string> Draw(const trg::Fonts& fonts, const trg::Theme& theme, float scale);

private:
    void Go(const std::filesystem::path& folder);

    bool active_ = false, open_ = false, focus_ = false;
    std::filesystem::path folder_;
    std::vector<Place> places_;
    FolderListing listing_;
};

}  // namespace ito
