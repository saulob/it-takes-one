#include "folder_browser.h"

#include <algorithm>
#include <cctype>
#include <cstdlib>
#include <iterator>
#include <system_error>
#include <utility>

#include "updater/update_paths.h"

namespace fs = std::filesystem;

namespace ito {
namespace {

using trg::update::PathFromUtf8;
using trg::update::Utf8Path;

constexpr char kTitle[] = "Select the It Takes Two folder";

fs::path HomeFolder() {
    for (const char* name : {"HOME", "USERPROFILE"}) {
        if (const char* value = std::getenv(name); value && *value) return PathFromUtf8(value);
    }
    return {};
}

std::vector<fs::path> MountFolders() {
#ifdef _WIN32
    return {};
#else
    std::vector<fs::path> mounts{"/run/media", "/media", "/mnt"};
    if (const char* user = std::getenv("USER"); user && *user) mounts.insert(mounts.end(), {fs::path("/run/media") / user, fs::path("/media") / user});
    return mounts;
#endif
}

std::string Lower(std::string text) {
    std::transform(text.begin(), text.end(), text.begin(), [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
    return text;
}

}  // namespace

FolderListing ListFolders(const fs::path& folder) {
    FolderListing listing;
    std::error_code failed;
    fs::directory_iterator entry(folder, failed);
    if (failed) return listing;
    listing.readable = true;
    for (; !failed && entry != fs::directory_iterator(); entry.increment(failed)) {
        std::error_code ignored;
        const std::string name = Utf8Path(entry->path().filename());
        if (!name.starts_with('.') && entry->is_directory(ignored)) listing.folders.push_back(name);
    }
    std::sort(listing.folders.begin(), listing.folders.end(), [](const std::string& a, const std::string& b) {
        const std::string left = Lower(a), right = Lower(b);
        return left != right ? left < right : a < b;
    });
    return listing;
}

std::vector<Place> UsualPlaces(const fs::path& home, const std::vector<fs::path>& mounts) {
    std::vector<Place> places;
    const auto add = [&](std::string label, const fs::path& path) {
        std::error_code ignored;
        const fs::path real = fs::weakly_canonical(path, ignored);
        const bool known = std::any_of(places.begin(), places.end(), [&](const Place& place) { return place.path == real; });
        if (!known && fs::is_directory(real, ignored)) places.push_back({std::move(label), real});
    };
    if (!home.empty()) {
        // Folders whose name starts with a dot are not listed, so Steam's own are offered here.
        add("Steam games", home / ".local/share/Steam/steamapps/common");
        add("Steam games", home / ".steam/steam/steamapps/common");
        add("Steam games (Flatpak)", home / ".var/app/com.valvesoftware.Steam/data/Steam/steamapps/common");
        add("Home", home);
        add("Downloads", home / "Downloads");
    }
    for (const fs::path& mount : mounts) {
        for (const std::string& name : ListFolders(mount).folders) {
            const fs::path disk = mount / PathFromUtf8(name);
            add(name + " (Steam games)", disk / "steamapps/common");
            add(name + " (Steam games)", disk / "SteamLibrary/steamapps/common");
            if (std::find(mounts.begin(), mounts.end(), disk) == mounts.end()) add(name, disk);
        }
    }
#ifndef _WIN32
    add("Computer", "/");
#endif
    return places;
}

void FolderBrowser::Open(const std::string& start) {
    places_ = UsualPlaces(HomeFolder(), MountFolders());
    active_ = true;
    open_ = false;
    std::error_code ignored;
    const fs::path wanted = PathFromUtf8(start);
    if (!start.empty() && fs::is_directory(wanted, ignored)) Go(wanted);
    else Go(places_.empty() ? fs::current_path(ignored) : places_.front().path);
}

void FolderBrowser::Go(const fs::path& folder) {
    folder_ = folder;
    listing_ = ListFolders(folder);
    focus_ = true;
}

std::optional<std::string> FolderBrowser::Draw(const trg::Fonts& fonts, const trg::Theme& theme, float scale) {
    if (!active_) return std::nullopt;
    const std::pair<ImGuiCol, ImVec4> colors[] = {
        {ImGuiCol_PopupBg, theme.popup},           {ImGuiCol_TitleBg, theme.panel},          {ImGuiCol_TitleBgActive, theme.panel},
        {ImGuiCol_ChildBg, theme.panel},           {ImGuiCol_Button, theme.frame},           {ImGuiCol_ButtonHovered, theme.frame_hot},
        {ImGuiCol_ButtonActive, theme.frame_active}, {ImGuiCol_Header, theme.frame},         {ImGuiCol_HeaderHovered, theme.frame_hot},
        {ImGuiCol_HeaderActive, theme.frame_active}, {ImGuiCol_NavCursor, theme.accent},     {ImGuiCol_Text, theme.text},
        {ImGuiCol_TextDisabled, theme.dim}};
    if (!std::exchange(open_, true)) ImGui::OpenPopup(kTitle);
    const ImGuiViewport* view = ImGui::GetMainViewport();
    ImGui::SetNextWindowPos(view->GetCenter(), ImGuiCond_Always, ImVec2(0.5f, 0.5f));
    ImGui::SetNextWindowSize(ImVec2(view->Size.x * 0.88f, view->Size.y * 0.86f), ImGuiCond_Always);
    ImGui::PushFont(fonts.regular, trg::layout::kTextBody);
    for (const auto& [slot, color] : colors) ImGui::PushStyleColor(slot, color);
    std::optional<std::string> answer;
    bool keep = true;
    if (ImGui::BeginPopupModal(kTitle, &keep, ImGuiWindowFlags_NoResize | ImGuiWindowFlags_NoMove | ImGuiWindowFlags_NoCollapse | ImGuiWindowFlags_NoSavedSettings)) {
        const fs::path parent = folder_.parent_path();
        const bool top = parent.empty() || parent == folder_;
        fs::path enter;
        ImGui::BeginDisabled(top);
        if (ImGui::Button("Up")) enter = parent;
        ImGui::EndDisabled();
        ImGui::SameLine();
        ImGui::TextDisabled("%s", Utf8Path(folder_).c_str());

        const float footer = ImGui::GetFrameHeightWithSpacing() + ImGui::GetTextLineHeightWithSpacing() + ImGui::GetStyle().ItemSpacing.y;
        if (ImGui::BeginChild("places", ImVec2(ImGui::GetContentRegionAvail().x * 0.28f, -footer), ImGuiChildFlags_Borders | ImGuiChildFlags_NavFlattened)) {
            for (size_t i = 0; i < places_.size(); ++i) {
                ImGui::PushID(static_cast<int>(i));
                if (ImGui::Selectable(places_[i].label.c_str(), places_[i].path == folder_)) enter = places_[i].path;
                ImGui::PopID();
            }
        }
        ImGui::EndChild();
        ImGui::SameLine();
        if (ImGui::BeginChild("folders", ImVec2(0.0f, -footer), ImGuiChildFlags_Borders | ImGuiChildFlags_NavFlattened)) {
            if (!listing_.readable) ImGui::TextDisabled("This folder cannot be read.");
            else if (listing_.folders.empty()) ImGui::TextDisabled("There are no folders here.");
            for (size_t i = 0; i < listing_.folders.size(); ++i) {
                if (std::exchange(focus_, false)) ImGui::SetKeyboardFocusHere();
                ImGui::PushID(static_cast<int>(i));
                if (ImGui::Selectable(listing_.folders[i].c_str())) enter = folder_ / PathFromUtf8(listing_.folders[i]);
                ImGui::PopID();
            }
        }
        ImGui::EndChild();

        const ImVec2 button(190.0f * scale, 0.0f);
        if (ImGui::Button("Select this folder", button)) answer = Utf8Path(folder_);
        ImGui::SameLine();
        if (ImGui::Button("Cancel", button)) keep = false;
        ImGui::TextDisabled("Open the folder the game is in, then select it. Controller: A opens, B goes up, Start selects.");
        if (ImGui::IsKeyPressed(ImGuiKey_GamepadStart, false)) answer = Utf8Path(folder_);
        if (!top && ImGui::IsKeyPressed(ImGuiKey_GamepadFaceRight, false)) enter = parent;
        if (ImGui::IsKeyPressed(ImGuiKey_Escape, false)) keep = false;
        if (!enter.empty()) Go(enter);
        if (!keep && !answer) answer = "";
        if (answer) ImGui::CloseCurrentPopup();
        ImGui::EndPopup();
    } else {
        answer = "";
    }
    active_ = !answer;
    ImGui::PopStyleColor(static_cast<int>(std::size(colors)));
    ImGui::PopFont();
    return answer;
}

}  // namespace ito
