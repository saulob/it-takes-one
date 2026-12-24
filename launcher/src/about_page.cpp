#include <cmath>
#include <string>
#include <vector>

#include <trg/platform.h>

#include "info.h"
#include "page.h"

namespace ito {
namespace {

// Opens a folder; without one the button is off and the row says why.
void OpenRow(trg::Ui& ui, const char* label, const char* help, const char* missing, const char* button, const std::string& folder,
             const PageActions& actions) {
    ImGui::BeginDisabled(folder.empty());
    if (ui.ButtonRow(label, folder.empty() ? missing : help, button)) actions.reveal(folder);
    ImGui::EndDisabled();
}

void WebLink(trg::Ui& ui, const char* url) {
    ImGui::PushStyleColor(ImGuiCol_TextLink, ui.theme().dim);
    ImGui::PushFont(nullptr, trg::layout::kTextHelp);
    if (ImGui::TextLink(url + sizeof("https://") - 1)) trg::OpenUrl(url);
    ImGui::PopFont();
    ImGui::PopStyleColor();
}

void Credits(trg::Ui& ui) {
    std::vector<float> lines;
    const float left = ImGui::GetCursorScreenPos().x, right = left + ImGui::GetContentRegionAvail().x;
    ImGui::PushStyleVar(ImGuiStyleVar_CellPadding, ImVec2(0.0f, 4.0f * ui.scale()));
    if (ImGui::BeginTable("##credits", 3, ImGuiTableFlags_NoSavedSettings)) {
        for (const float weight : {1.1f, 1.0f, 1.1f}) ImGui::TableSetupColumn("", ImGuiTableColumnFlags_WidthStretch, weight);
        for (const char* name : {"Component", "Author", "License"}) {
            ImGui::TableNextColumn();
            ImGui::PushFont(ui.fonts().semibold, trg::layout::kTextHelp);
            ImGui::TextUnformatted(name);
            ImGui::PopFont();
        }
        for (const Credit& credit : kCredits) {
            for (const char* text : {credit.name, credit.author, credit.license}) {
                ImGui::TableNextColumn();
                if (text == credit.name) lines.push_back(ImGui::GetCursorScreenPos().y - ImGui::GetStyle().CellPadding.y);
                ui.Help(text);
            }
        }
        ImGui::EndTable();
    }
    ImGui::PopStyleVar();
    // Filled after the table, as the toolkit's rows are: SDL's software renderer breaks long thin strokes.
    for (const float line : lines) {
        const float top = std::floor(line);
        ImGui::GetWindowDrawList()->AddRectFilled(ImVec2(left, top), ImVec2(right, top + 1.0f), trg::Col(ui.theme().border_row));
    }
}

}  // namespace

AboutFacts AboutFactsOf(const std::string& version, const Model& model, const Graphics& graphics) {
    const std::optional<Installed>& installed = model.installed();
    return {version, installed ? GameVersion(installed->version) : "", installed ? model.source() : "", RendererName(graphics)};
}

void DrawAboutPage(trg::Ui& ui, const AboutFacts& facts, const std::string& licenses, const Folders& folders, const PageActions& actions) {
    ui.SponsorCard(
        "This free solo campaign mod is developed in my spare time. If you enjoy It Takes One and would like to support its "
        "continued development, you can sponsor my work on GitHub.",
        "Support is completely optional and helps fund ongoing improvements and future projects.");
    ui.Paragraph("It Takes One is a solo campaign mod for It Takes Two on PC. Play as May or Cody while your companion helps you "
                 "explore, solve puzzles and progress through the story.");
    ui.Paragraph("It Takes Two must be installed separately. No game files are included.");

    ui.Heading("Local Data");
    OpenRow(ui, "Mod files", "Open the folder containing the installed mod files.", "There once the mod is installed.", "Open Mod Folder",
            folders.mod, actions);
    OpenRow(ui, "Saves and settings", "Access your saved progress and local settings.", "There once the mod is installed.",
            "Open Save Folder", folders.saves, actions);
    OpenRow(ui, "Game installation", "Open the currently selected It Takes Two installation.", "There once the mod is installed.",
            "Open Game Folder", facts.game_folder, actions);

    ui.Heading("Diagnostics");
    OpenRow(ui, "Logs folder", "Open the folder containing launcher, game and update logs.", "There once something is logged.",
            "Open Logs Folder", folders.logs, actions);

    ui.Heading("Project information");
    ui.InfoGrid({{"Mod version", facts.version},
                 {"Game version", facts.game.empty() ? "Mod not installed" : facts.game},
                 {"Developer", kDeveloper},
                 {"Platform", "Windows x64"},
                 {"Launcher renderer", facts.renderer},
                 {"Project", "GitHub"}});
    WebLink(ui, kProjectUrl);
    ImGui::SameLine(0.0f, 24.0f * ui.scale());
    WebLink(ui, kDeveloperUrl);

    ui.Heading("Credits and licenses");
    Credits(ui);
    if (ui.ButtonRow("License texts", "The full licenses of what is shipped with the launcher.", "Open Licenses Folder")) actions.reveal(licenses);

    ui.EndRows();
    ui.Spacer(10.0f);
    ui.Help("It Takes One is an independent fan-made mod and is not affiliated with or endorsed by Hazelight Studios or Electronic "
            "Arts. It Takes Two and its characters belong to their respective owners.");
}

}  // namespace ito
