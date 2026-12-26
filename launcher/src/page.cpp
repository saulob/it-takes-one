#include "page.h"

#include <algorithm>
#include <cmath>
#include <iterator>
#include <vector>

#include "info.h"

namespace ito {
namespace {

constexpr float kActionWidth = 250.0f;
constexpr float kActionHeight = 46.0f;
constexpr float kSecondWidth = 200.0f;
constexpr const char* kTryAgain = "Try Again";
constexpr const char* kChangeFolder = "Change Game Folder";
constexpr const char* kDetectSteam = "Detect Steam";
constexpr const char* kUseSteam = "Use Steam Version";
constexpr const char* kSteamFound = "Steam Installation Found";
constexpr const char* kActiveGame = "Active Game Installation";
constexpr float kPad = 12.0f, kLineGap = 4.0f, kButtonGap = 8.0f;
constexpr float kSteamShare = 0.42f;  // of the row it shares with the mod, the same as the guide's columns below

bool SecondButton(trg::Ui& ui, const char* label, float width = kSecondWidth) {
    return ImGui::Button(label, ImVec2(width * ui.scale(), kActionHeight * ui.scale()));
}

bool MainButton(trg::Ui& ui, const char* label) {
    ui.EndRows();
    ui.Spacer(6.0f);
    const bool pressed = ui.ActionButton(label, ImVec2(kActionWidth * ui.scale(), kActionHeight * ui.scale()));
    ImGui::SetItemDefaultFocus();
    // As with PLAY, Enter and A need no focus first; while something is focused they press that. Start always means the main button.
    const auto down = [](ImGuiKey key) { return ImGui::IsKeyPressed(key, false); };
    const bool page = !ImGui::IsAnyItemActive() && !ImGui::IsPopupOpen("", ImGuiPopupFlags_AnyPopupId | ImGuiPopupFlags_AnyPopupLevel);
    const bool free = page && !ImGui::GetIO().NavVisible;
    return pressed || (free && (down(ImGuiKey_Enter) || down(ImGuiKey_KeypadEnter) || down(ImGuiKey_GamepadFaceDown))) || (page && down(ImGuiKey_GamepadStart));
}

void SameLine(trg::Ui& ui) { ImGui::SameLine(0.0f, 12.0f * ui.scale()); }

void CancelButton(trg::Ui& ui, Model& model) {
    if (SecondButton(ui, "Cancel", 130.0f)) model.Back();
}

// A yellow card with a shield, for what the player can settle in the system.
void AlertCard(trg::Ui& ui, const char* title, const char* text) {
    ui.EndRows();
    const float scale = ui.scale(), pad = 12.0f * scale, left = 52.0f * scale;
    const ImVec2 at = ImGui::GetCursorScreenPos();
    const float width = ImGui::GetContentRegionAvail().x;
    ImDrawList* draw = ImGui::GetWindowDrawList();
    draw->ChannelsSplit(2);
    draw->ChannelsSetCurrent(1);
    ImGui::SetCursorScreenPos(ImVec2(at.x + left, at.y + pad));
    ImGui::BeginGroup();
    ImGui::PushFont(ui.fonts().semibold, trg::layout::kTextLabel);
    ImGui::TextUnformatted(title);
    ImGui::PopFont();
    ImGui::PushFont(nullptr, trg::layout::kTextHelp);
    ImGui::PushTextWrapPos(ImGui::GetCursorPosX() + width - left - pad);
    ImGui::TextUnformatted(text);
    ImGui::PopTextWrapPos();
    ImGui::PopFont();
    ImGui::EndGroup();
    const float bottom = ImGui::GetItemRectMax().y + pad;
    draw->ChannelsSetCurrent(0);
    draw->AddRectFilled(at, ImVec2(at.x + width, bottom), trg::Col(ui.theme().frame), 12.0f * scale);
    const float x = at.x + 26.0f * scale, y = (at.y + bottom) * 0.5f;
    const ImVec2 shield[] = {{x, y - 13 * scale}, {x + 11 * scale, y - 9 * scale}, {x + 9 * scale, y + 4 * scale}, {x, y + 13 * scale}, {x - 9 * scale, y + 4 * scale}, {x - 11 * scale, y - 9 * scale}};
    draw->AddConvexPolyFilled(shield, static_cast<int>(std::size(shield)), trg::Col(ui.theme().text));
    draw->ChannelsMerge();
    ImGui::SetCursorScreenPos(ImVec2(at.x, bottom + trg::layout::kItemGap * scale));
    ImGui::Dummy(ImVec2(0.0f, 0.0f));
}

void DrawAdminSteps(bool all_users) {
    std::vector<const char*> steps(std::begin(kAdminSteps), std::end(kAdminSteps));
    if (all_users) steps.insert(steps.end() - 1, kAllUsersStep);
    for (size_t i = 0; i < steps.size(); ++i) ImGui::Text("%d.  %s", static_cast<int>(i + 1), steps[i]);
}

// Offers the Steam copy that is known, or looks for one.
void SteamButton(trg::Ui& ui, Model& model) {
    if (model.steam() && !model.steam()->in_use) {
        if (SecondButton(ui, kUseSteam)) model.UseSteam();
    } else if (SecondButton(ui, kDetectSteam)) {
        model.DetectSteam();
    }
}

// The installation it is about stays in view, and another one can be taken without leaving. Cancel brings back what was there before.
void DrawFailure(trg::Ui& ui, Model& model, const PageActions& actions) {
    const Failure failure = *model.failure();  // the buttons below drop it
    const bool admin = failure.kind == "admin_setting";
    // The first sentence is the title, the rest explains it; only the second part wraps.
    const size_t end = failure.message.find(". ");
    std::string title = failure.message.substr(0, end);
    if (title.ends_with('.')) title.pop_back();
    const char* text = end == std::string::npos ? "" : failure.message.c_str() + end + 2;
    if (admin) {
        AlertCard(ui, title.c_str(), text);
        DrawAdminSteps(failure.all_users);
    } else {
        ui.StatusCard(trg::Status::kAttention, title.c_str(), text);
    }
    if (model.installed()) {
        const std::string& where = failure.path.empty() ? model.source() : failure.path;
        ui.Paragraph((std::string(kActiveGame) + ": " + GameVersion(model.installed()->version) + "     " + where).c_str());
    }
    if (admin) {
        if (MainButton(ui, "Open Game Folder")) {
            actions.reveal(failure.path);
            return;
        }
        SameLine(ui);
        if (SecondButton(ui, kTryAgain)) {
            model.Retry();
            return;
        }
    } else if (MainButton(ui, kTryAgain)) {
        model.needs_folder() ? actions.browse() : model.Retry();
        return;
    }
    SameLine(ui);
    CancelButton(ui, model);
    if (!model.installed() || !model.failure()) return;
    const bool steam = !model.steam_in_use() || failure.kind == "missing_game";
    if (steam) SteamButton(ui, model);
    if (!model.needs_folder()) {
        if (steam) SameLine(ui);
        if (SecondButton(ui, kChangeFolder)) actions.browse();
    }
    if (model.steam_missing()) ui.Paragraph("Steam installation not found");
}

std::string SteamBuild(const Candidate& steam) { return "Steam build " + (steam.buildid.empty() ? std::string("unknown") : steam.buildid); }

// The search for the Steam copy and its answer, over whatever the page showed.
void DrawSteam(trg::Ui& ui, Model& model) {
    if (model.finding_steam()) {
        ui.StatusCard(trg::Status::kBusy, "Looking for It Takes Two", "Reading the lists of games Steam keeps on this PC.");
        ui.EndRows();
        ui.Spacer(6.0f);
        if (SecondButton(ui, "Cancel", 130.0f)) model.Cancel();
        return;
    }
    const Candidate steam = *model.steam();
    ui.StatusCard(trg::Status::kReady, kSteamFound, ("It Takes Two\n" + SteamBuild(steam)).c_str());
    ui.Paragraph(steam.path.c_str());
    if (MainButton(ui, kUseSteam)) {
        model.UseSteam();
        return;
    }
    SameLine(ui);
    if (SecondButton(ui, "Cancel", 130.0f)) model.DeclineSteam();
}

void DrawBusy(trg::Ui& ui, const Model& model, const char* title) {
    const Progress& progress = model.progress();
    ImGui::PushStyleColor(ImGuiCol_FrameBg, ui.theme().bg);
    ui.StatusCard(trg::Status::kBusy, title, model.optimizing() && !model.cancelling() ? "This may take a few minutes." : "", std::max(progress.Fraction(), 0.0f));
    ImGui::PopStyleColor();
    std::string line = progress.stage;
    if (const std::string text = ProgressText(progress); !text.empty()) line += "     " + text;
    if (!line.empty()) ui.Paragraph(line.c_str());
    if (!model.work_reason().empty() && model.installed() && !model.optimizing()) ui.Paragraph(("Reason: " + model.work_reason()).c_str());
}

// Says that the mod is being made only while it is.
const char* WorkTitle(const Model& model) {
    if (model.cancelling()) return "Cancelling";
    if (model.uninstalling()) return "Removing the mod";
    if (model.optimizing()) return "Optimizing your game for faster startup";
    if (!model.installed()) return "Installing the mod";
    return model.work_reason().empty() ? "Checking the installation" : "Preparing the mod";
}

void DrawStart(trg::Ui& ui, Model& model, const PageActions& actions) {
    if (MainButton(ui, "Locate Steam Installation")) {
        model.Locate();
        return;
    }
    SameLine(ui);
    if (SecondButton(ui, "Browse Game Folder")) actions.browse();
}

void DrawChoose(trg::Ui& ui, Model& model, const PageActions& actions) {
    ui.Heading(model.listed_from_folder() ? "Copies of the game in this folder" : "Steam installations");
    for (size_t i = 0; i < model.candidates().size(); ++i) {
        const Candidate& candidate = model.candidates()[i];
        const bool usable = candidate.problem.empty();
        ImGui::BeginDisabled(!usable);
        const bool chosen = ui.ButtonRow(candidate.path.c_str(), usable ? candidate.version.c_str() : candidate.problem.c_str(), "Select", usable);
        ImGui::EndDisabled();
        if (chosen) {
            model.Select(i);
            return;
        }
    }
    ui.EndRows();
    ui.Spacer(6.0f);
    if (SecondButton(ui, "Browse Game Folder")) actions.browse();
    SameLine(ui);
    CancelButton(ui, model);
}

void DrawReady(trg::Ui& ui, Model& model, const PageActions& actions) {
    const Candidate& chosen = *model.chosen();
    ui.StatusCard(trg::Status::kReady, model.from_steam() ? "Steam installation detected" : "Game folder selected", chosen.path.c_str());
    if (!chosen.version.empty()) ui.InfoGrid({{"Detected Game Version", GameVersion(chosen.version)}});
    if (MainButton(ui, "Install Mod")) {
        model.Install();
        return;
    }
    SameLine(ui);
    if (SecondButton(ui, "Browse Game Folder")) actions.browse();
    SameLine(ui);
    CancelButton(ui, model);
}

// One line. A longer text loses its middle and is whole while the pointer rests on it.
void Line(const std::string& text, float width) {
    const std::string shown = Shortened(text, width, [](const std::string& part) { return ImGui::CalcTextSize(part.c_str()).x; });
    ImGui::TextUnformatted(shown.c_str());
    if (shown != text) ImGui::SetItemTooltip("%s", text.c_str());
}

// The first of the page's three areas: the game PLAY starts, and nothing else.
void DrawActiveGame(trg::Ui& ui, Model& model, const PageActions& actions) {
    using namespace trg::layout;
    ui.EndRows();
    const float s = ui.scale(), pad = kPad * s, left = 48.0f * s, button = 130.0f * s;
    const float height = pad * 2 + (kTextLabel + kTextHelp * 2 + kTextSection + kLineGap * 3) * s;
    const ImVec2 at = ImGui::GetCursorScreenPos();
    const float width = ImGui::GetContentRegionAvail().x, room = width - left - button - pad * 2;
    ImDrawList* draw = ImGui::GetWindowDrawList();
    draw->AddRectFilled(at, ImVec2(at.x + width, at.y + height), trg::Col(ui.theme().good), 12.0f * s);
    draw->AddCircleFilled(ImVec2(at.x + left * 0.5f, at.y + pad + kTextLabel * s * 0.5f), 8.0f * s, trg::Col(ui.theme().good_dot), 24);
    ImGui::SetCursorScreenPos(ImVec2(at.x + left, at.y + pad));
    ImGui::BeginGroup();
    ImGui::PushStyleVar(ImGuiStyleVar_ItemSpacing, ImVec2(ImGui::GetStyle().ItemSpacing.x, kLineGap * s));
    ImGui::PushFont(ui.fonts().semibold, kTextLabel);
    ImGui::TextUnformatted("Ready to play");
    ImGui::PopFont();
    ImGui::PushFont(nullptr, kTextHelp);
    ImGui::TextUnformatted(kActiveGame);
    ImGui::PopFont();
    ImGui::PushFont(ui.fonts().semibold, kTextSection);
    Line(GameVersion(model.installed()->version), room);
    ImGui::PopFont();
    ImGui::PushFont(nullptr, kTextHelp);
    Line("Game Folder   " + model.source(), room);
    ImGui::PopFont();
    ImGui::PopStyleVar();
    ImGui::EndGroup();
    ImGui::SetCursorScreenPos(ImVec2(at.x + width - pad - button, at.y + (height - kControlHeight * s) * 0.5f));
    ImGui::PushStyleColor(ImGuiCol_Button, ui.theme().bg);  // the card has the colour of a button
    if (ImGui::Button("Change...", ImVec2(button, kControlHeight * s))) actions.browse();
    ImGui::PopStyleColor();
    ImGui::SetCursorScreenPos(ImVec2(at.x, at.y + height + kItemGap * s));
    ImGui::Dummy(ImVec2(0.0f, 0.0f));
}

constexpr float kPanelHeight = kPad * 2 + trg::layout::kTextLabel + trg::layout::kTextHelp * 2 + kLineGap * 2 + kButtonGap + trg::layout::kControlHeight;

// An outlined box with a title and two lines; the cursor ends at its row of buttons.
void Panel(trg::Ui& ui, ImVec2 at, float width, const char* title, const std::string& first, const std::string& second) {
    using namespace trg::layout;
    const float s = ui.scale(), pad = kPad * s, line = PanelBorderWidth(s), height = kPanelHeight * s;
    // Filled twice, as the toolkit's cards are: SDL's software renderer loses sides of a stroked rounded box.
    ImDrawList* draw = ImGui::GetWindowDrawList();
    draw->AddRectFilled(at, ImVec2(at.x + width, at.y + height), trg::Col(ui.theme().border_panel), 12.0f * s);
    draw->AddRectFilled(ImVec2(at.x + line, at.y + line), ImVec2(at.x + width - line, at.y + height - line), trg::Col(ui.theme().bg), 12.0f * s - line);
    ImGui::SetCursorScreenPos(ImVec2(at.x + pad, at.y + pad));
    ImGui::BeginGroup();
    ImGui::PushStyleVar(ImGuiStyleVar_ItemSpacing, ImVec2(ImGui::GetStyle().ItemSpacing.x, kLineGap * s));
    ImGui::PushFont(ui.fonts().semibold, kTextLabel);
    Line(title, width - pad * 2);
    ImGui::PopFont();
    ImGui::PushFont(nullptr, kTextHelp);
    ImGui::PushStyleColor(ImGuiCol_Text, ui.theme().dim);
    for (const std::string* text : {&first, &second}) {
        if (!text->empty()) Line(*text, width - pad * 2);
    }
    ImGui::PopStyleColor();
    ImGui::PopFont();
    ImGui::PopStyleVar();
    ImGui::EndGroup();
    ImGui::SetCursorScreenPos(ImVec2(at.x + pad, at.y + height - pad - kControlHeight * s));
}

void DrawSteamPanel(trg::Ui& ui, Model& model, ImVec2 at, float width) {
    const ImVec2 button(width - kPad * 2 * ui.scale(), trg::layout::kControlHeight * ui.scale());
    constexpr const char* kTitle = "Steam Installation";
    if (model.steam_in_use()) {
        Panel(ui, at, width, kTitle, "In use", "");
    } else if (model.steam()) {
        Panel(ui, at, width, kSteamFound, SteamBuild(*model.steam()), model.steam()->path);
        if (ImGui::Button(kUseSteam, button)) model.UseSteam();
    } else {
        Panel(ui, at, width, kTitle, model.steam_missing() ? "Steam installation not found" : "", "");
        if (ImGui::Button(kDetectSteam, button)) model.DetectSteam();
    }
}

void DrawModPanel(trg::Ui& ui, Model& model, const PageActions& actions, ImVec2 at, float width) {
    const float s = ui.scale(), gap = trg::layout::kItemGap * s;
    const ImVec2 button(std::floor((width - kPad * 2 * s - gap * 2) / 3.0f), trg::layout::kControlHeight * s);
    const std::string& folder = model.folders().mod;
    const std::string version = "It Takes One   \xC2\xB7   Version " + model.installed()->mod + (model.installed()->mod_outdated ? "   \xC2\xB7   updated at the next PLAY" : "");
    Panel(ui, at, width, "Mod Installation", version, folder.empty() ? "" : "Installed Folder   " + folder);
    ImGui::PushStyleVar(ImGuiStyleVar_FramePadding, ImVec2(4.0f * s, ImGui::GetStyle().FramePadding.y));
    ImGui::BeginDisabled(folder.empty());
    if (ImGui::Button("Open Folder", button)) actions.reveal(folder);
    ImGui::EndDisabled();
    ImGui::SameLine(0.0f, gap);
    if (ImGui::Button("Reinstall...", button))
        ui.launcher().ShowPrompt({"Reinstall Mod", {"Make every file of the mod again? Your saves and settings are kept."}, {}, {{"Cancel", true, false, {}}, {"Reinstall", false, false, [&model] { model.Reinstall(); }}}});
    ImGui::SameLine(0.0f, gap);
    if (ImGui::Button("Uninstall...", button))
        ui.launcher().ShowPrompt({"Remove It Takes One?",
                                  {"The mod files will be removed. Your game files, saves and settings will be kept."},
                                  {},
                                  {{"Cancel", true, false, {}}, {"Uninstall", false, false, [&model] { model.Uninstall(); }}}});
    ImGui::PopStyleVar();
}

void DrawInstalled(trg::Ui& ui, Model& model, const PageActions& actions) {
    DrawActiveGame(ui, model, actions);
    const float s = ui.scale(), gap = 10.0f * s, height = kPanelHeight * s;
    const ImVec2 at = ImGui::GetCursorScreenPos();
    const float width = ImGui::GetContentRegionAvail().x, steam = std::floor((width - gap) * kSteamShare);
    DrawSteamPanel(ui, model, at, steam);
    // The switch to Steam or a removal began above: the page shows it from the next frame.
    if (!model.busy()) DrawModPanel(ui, model, actions, ImVec2(at.x + steam + gap, at.y), width - steam - gap);
    ImGui::SetCursorScreenPos(ImVec2(at.x, at.y + height));
    ImGui::Dummy(ImVec2(0.0f, 0.0f));
}

// Wrapped help text after a dot.
void Point(trg::Ui& ui, const char* text) {
    const float size = trg::layout::kTextHelp * ui.scale(), indent = 16.0f * ui.scale();
    const ImVec2 at = ImGui::GetCursorScreenPos();
    ImGui::GetWindowDrawList()->AddCircleFilled(ImVec2(at.x + 4.0f * ui.scale(), at.y + size * 0.62f), 3.0f * ui.scale(), trg::Col(ui.theme().accent));
    ImGui::Indent(indent);
    ui.Help(text);
    ImGui::Unindent(indent);
}

void DrawHowToPlay(trg::Ui& ui, float roomy) {
    ui.Heading("How to Play");
    ImGui::PushStyleVar(ImGuiStyleVar_ItemSpacing, ImVec2(0.0f, (6.0f + roomy) * ui.scale()));
    Point(ui, "Play the campaign alone, as May or Cody.");
    Point(ui, "The other one is your companion: it follows you and helps with puzzles, fights and jumps.");
    ImGui::PopStyleVar();
}

void DrawControls(trg::Ui& ui, float roomy) {
    ui.Heading("Controls");
    ImGui::PushStyleVar(ImGuiStyleVar_CellPadding, ImVec2(6.0f * ui.scale(), (2.0f + roomy) * ui.scale()));
    ImGui::PushFont(nullptr, trg::layout::kTextHelp);
    if (ImGui::BeginTable("##controls", 4, ImGuiTableFlags_NoSavedSettings | ImGuiTableFlags_NoPadOuterX)) {
        for (const float weight : {1.35f, 0.8f, 1.05f, 1.1f}) ImGui::TableSetupColumn("", ImGuiTableColumnFlags_WidthStretch, weight);
        for (const char* name : {"", "Keyboard", "Xbox", "PlayStation"}) {
            ImGui::TableNextColumn();
            ImGui::TextDisabled("%s", name);
        }
        for (const Shortcut& shortcut : kShortcuts) {
            ImGui::TableNextColumn();
            ImGui::TextUnformatted(shortcut.action);
            ImGui::PushFont(ui.fonts().semibold, trg::layout::kTextHelp);
            for (const char* keys : {shortcut.keyboard, shortcut.xbox, shortcut.playstation}) {
                ImGui::TableNextColumn();
                if (*keys) ImGui::TextUnformatted(keys);
                else ImGui::TextDisabled("-");
            }
            ImGui::PopFont();
        }
        ImGui::EndTable();
    }
    ImGui::PopFont();
    ImGui::PopStyleVar();
    ui.Help("Tap LB / L1 to recall; hold it for Assist Puzzle.");
}

void DrawHowToInstall(trg::Ui& ui) {
    ui.EndRows();
    ui.Heading("How to Install");
    ImGui::PushStyleVar(ImGuiStyleVar_ItemSpacing, ImVec2(0.0f, 6.0f * ui.scale()));
    for (const char* step : kInstallSteps) ImGui::TextUnformatted(step);
    ImGui::PopStyleVar();
    ui.Heading("Additional information");
    ImGui::PushStyleVar(ImGuiStyleVar_ItemSpacing, ImVec2(0.0f, 4.0f * ui.scale()));
    for (const char* fact : kInstallFacts) Point(ui, fact);
    ImGui::PopStyleVar();
}

void DrawGuide(trg::Ui& ui) {
    ui.EndRows();
    const ImVec2 at = ImGui::GetCursorScreenPos(), room = ImGui::GetContentRegionAvail();
    const float roomy = std::clamp((room.y / ui.scale() - 210.0f) / 16.0f, 0.0f, 7.0f);  // a tall page spreads the lines
    float split = 0.0f;
    ImGui::PushStyleVar(ImGuiStyleVar_CellPadding, ImVec2(14.0f * ui.scale(), 0.0f));
    if (ImGui::BeginTable("##guide", 2, ImGuiTableFlags_NoSavedSettings | ImGuiTableFlags_NoPadOuterX)) {
        ImGui::TableSetupColumn("", ImGuiTableColumnFlags_WidthStretch, 0.42f);
        ImGui::TableSetupColumn("", ImGuiTableColumnFlags_WidthStretch, 0.58f);
        ImGui::TableNextColumn();
        DrawHowToPlay(ui, roomy);
        ImGui::TableNextColumn();
        split = std::floor(ImGui::GetCursorScreenPos().x - 14.0f * ui.scale());
        DrawControls(ui, roomy);
        ImGui::EndTable();
        const float top = at.y + 14.0f * ui.scale(), bottom = ImGui::GetItemRectMax().y;
        ImGui::GetWindowDrawList()->AddLine(ImVec2(split, top), ImVec2(split, bottom), trg::Col(ui.theme().border_row), trg::layout::PassiveLineThickness(ui.scale()));
    }
    ImGui::PopStyleVar();
}

}  // namespace

void DrawPlayPage(trg::Ui& ui, Model& model, const PageActions& actions) {
    if (model.finding_steam() || model.steam_offer()) {
        DrawSteam(ui, model);
        return;
    }
    if (model.failure() && !model.busy()) {
        DrawFailure(ui, model, actions);
        if (model.help() == Help::kInstall) DrawHowToInstall(ui);
        return;
    }
    if (!model.notice().empty() && !model.busy()) ui.Paragraph(model.notice().c_str());
    switch (model.phase()) {
    case Phase::kLoading:
        break;  // a moment; a message would only flash
    case Phase::kStart:
        DrawStart(ui, model, actions);
        break;
    case Phase::kDetecting:
        if (model.asking_steam()) ui.StatusCard(trg::Status::kBusy, "Looking for It Takes Two", "Reading the lists of games Steam keeps on this PC.");
        else DrawBusy(ui, model, model.cancelling() ? "Cancelling" : "Looking for the game in this folder");
        ui.EndRows();
        ui.Spacer(6.0f);
        if (SecondButton(ui, "Cancel", 130.0f)) model.Cancel();
        break;
    case Phase::kChoose:
        DrawChoose(ui, model, actions);
        break;
    case Phase::kReady:
        DrawReady(ui, model, actions);
        break;
    case Phase::kInstalling:
        DrawBusy(ui, model, WorkTitle(model));
        if (model.uninstalling()) break;
        ui.Spacer(6.0f);
        ImGui::BeginDisabled(model.cancelling());
        if (SecondButton(ui, "Cancel", 130.0f)) model.Cancel();
        ImGui::EndDisabled();
        break;
    case Phase::kInstalled:
        DrawInstalled(ui, model, actions);
        break;
    case Phase::kPlaying:
        // Still while the game is open, so the window can rest.
        if (!model.game_running()) ui.StatusCard(trg::Status::kBusy, "Starting the game", kWaitingForStart);
        else if (model.play_stage() == PlayStage::kScripts && model.scripts_ready()) ui.StatusCard(trg::Status::kReady, "Starting the game", "");
        else if (model.play_stage() == PlayStage::kScripts)
            ui.StatusCard(trg::Status::kReady, "Preparing game scripts", "The game is preparing the mod. This may take a moment.");
        else if (model.play_stage() == PlayStage::kStarting) ui.StatusCard(trg::Status::kReady, "The game is opening", "Its window comes to the front as soon as it is there.");
        else ui.StatusCard(trg::Status::kReady, "The game is running", "The launcher comes back when it ends.");
        break;
    }
    if (model.help() == Help::kPlay) DrawGuide(ui);
    else if (model.help() == Help::kInstall) DrawHowToInstall(ui);
}

}  // namespace ito
