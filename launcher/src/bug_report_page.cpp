#include <cmath>
#include <cstdio>
#include <string>
#include <vector>

#include <imgui_internal.h>

#include "page.h"

namespace ito {
namespace {

constexpr float kDescriptionHeight = 112.0f, kPreviewHeight = 300.0f;

// ImGui rebuilds these rectangles every frame, so nothing has to be put back.
void KeepClearOfScrollbar(float margin) {
    ImGuiWindow* window = ImGui::GetCurrentWindow();
    window->WorkRect.Max.x -= margin;
    window->ContentRegionRect.Max.x -= margin;
}

int KeepShort(ImGuiInputTextCallbackData* data) {
    const size_t used = static_cast<size_t>(data->BufTextLen), keep = BytesOf(std::string_view(data->Buf, used), kLongestDescription);
    if (keep < used) data->DeleteChars(static_cast<int>(keep), static_cast<int>(used - keep));
    return 0;
}

void DrawDescription(trg::Ui& ui, BugReport& report) {
    ui.Heading("1. Report the problem");
    if (report.TakeSpot(BugReport::Spot::kDescription)) ImGui::SetKeyboardFocusHere();
    const std::string before = report.description;
    ImGui::BeginDisabled(report.locked());
    ImGui::PushStyleColor(ImGuiCol_FrameBg, report.too_short() ? ui.theme().warn : ui.theme().frame);
    ImGui::InputTextMultiline("##description", report.description, sizeof report.description, ImVec2(-FLT_MIN, kDescriptionHeight * ui.scale()),
                              ImGuiInputTextFlags_WordWrap | ImGuiInputTextFlags_CallbackEdit, KeepShort);
    ImGui::PopStyleColor();
    ImGui::EndDisabled();
    // Escape and the controller's B leave the field; ImGui would also bring back the text it had before.
    if (ImGui::IsKeyPressed(ImGuiKey_Escape, false) || ImGui::IsKeyPressed(ImGuiKey_GamepadFaceRight, false))
        std::snprintf(report.description, sizeof report.description, "%s", before.c_str());
    const size_t used = Characters(report.description);
    ImGui::PushFont(nullptr, trg::layout::kTextHelp);
    ImGui::TextColored(used >= kLongestDescription ? ui.theme().warn_dot : ui.theme().dim, "%d / %d", static_cast<int>(used), static_cast<int>(kLongestDescription));
    if (report.too_short()) {
        ImGui::SameLine();
        ImGui::TextColored(ui.theme().warn_dot, "Please describe the problem, minimum %d characters", static_cast<int>(kShortestDescription));
    }
    ImGui::PopFont();
    ui.Help("What were you doing, what went wrong, and does it happen every time?");
}

void DrawGameplay(trg::Ui& ui, BugReport& report) {
    const std::vector<GameplayReport> own = report.gameplays();
    if (own.empty()) return;
    ui.RowLeft("Without a gameplay report", "This session has reports made with F5 in the game.");
    ui.RowControl();
    ImGui::BeginDisabled(report.locked());
    ImGui::AlignTextToFramePadding();
    if (ImGui::RadioButton("Do not include##f5", report.gameplay().empty())) report.ChooseGameplay(-1);
    ImGui::EndDisabled();
    for (size_t i = 0; i < own.size(); ++i) {
        std::string facts;
        if (!own[i].chapter.empty()) facts += "Chapter: " + own[i].chapter + "\n";
        if (!own[i].checkpoint.empty()) facts += "Checkpoint: " + own[i].checkpoint + "\n";
        facts += "Captured with F5, " + own[i].written;
        ui.RowLeft("Gameplay report", facts.c_str());
        ui.RowControl();
        ImGui::PushID(own[i].id.c_str());
        ImGui::BeginDisabled(report.locked());
        ImGui::AlignTextToFramePadding();
        if (ImGui::RadioButton("Include it", report.gameplay() == own[i].id)) report.ChooseGameplay(static_cast<int>(i));
        ImGui::EndDisabled();
        ImGui::PopID();
    }
    ui.EndRows();
}

void DrawCrash(trg::Ui& ui, BugReport& report) {
    const GameLog& log = *report.log();
    if (!log.crash) return;
    bool attach = report.attached();
    ImGui::BeginDisabled(report.locked() || log.dump.empty());
    if (ImGui::Checkbox("Attach crash report", &attach)) report.AttachDump(attach);
    ImGui::EndDisabled();
    if (log.dump.empty()) {
        ui.Help("The crash file of this session cannot be sent, so only the log is.");
        return;
    }
    ui.Help((log.dump + ", " + log.dump_size + ". A binary file that may hold parts of the game's memory from the moment of the crash. The privacy filter cannot "
             "clean it: attach it only if you agree to send it as it is.").c_str());
}

void DrawLogs(trg::Ui& ui, BugReport& report, const PageActions& actions) {
    ui.Heading("2. Choose one game log");
    if (report.TakeSpot(BugReport::Spot::kLogs)) ImGui::SetScrollHereY();
    if (report.loading()) {
        ui.Help("Looking for the newest logs...");
        return;
    }
    if (!report.list_problem().empty()) {
        HelpLine(ui.theme().warn_dot, report.list_problem());
        if (ImGui::Button("Look Again")) report.LogsChanged();
    }
    if (report.logs().empty()) {
        ui.Paragraph("No log is available yet, so a report cannot be sent. Press PLAY once and come back.");
        return;
    }
    ui.Help("The newest logs, most recent first. Only the one you choose is sent, with the diagnostics of the same session.");
    for (size_t i = 0; i < report.logs().size(); ++i) {
        const GameLog& log = report.logs()[i];
        ui.RowLeft(log.name.c_str(), (log.written + "     " + log.size).c_str());
        HelpLine(ui.theme().accent, log.crash ? log.marker + "     Crash detected" : log.marker);
        ui.RowControl();
        ImGui::PushID(static_cast<int>(i));
        ImGui::BeginDisabled(report.locked());
        ImGui::AlignTextToFramePadding();
        if (ImGui::RadioButton("Send this log", &log == report.log())) report.ChooseLog(i);
        ImGui::EndDisabled();
        ImGui::PopID();
    }
    ui.EndRows();
    const GameLog& log = *report.log();
    ui.InfoGrid({{"Selected log", log.name}, {"Last written", log.written}, {"Size", log.size}});
    if (ImGui::Button("View selected log")) actions.open(report.log_path());
    if (!log.game) ui.Help("The game did not start in this one. For a problem in the game, choose the session you played.");
    DrawGameplay(ui, report);
    DrawCrash(ui, report);
}

void DrawPreview(trg::Ui& ui, BugReport& report) {
    ui.Heading("3. Preview what will be sent");
    const std::string* shown = report.preview();
    ImGui::BeginDisabled(report.locked() || report.loading());
    if (ui.ButtonRow("Preview", "Shows exactly what will be sent, after the privacy filter.", report.previewing() ? "Preparing..." : shown ? "Close preview" : "Open preview"))
        report.TogglePreview();
    ImGui::EndDisabled();
    ui.EndRows();
    if (report.stage() != BugReport::Stage::kFailed && !report.problem().empty()) HelpLine(ui.theme().warn_dot, report.problem(), true);
    shown = report.preview();
    if (!shown) return;
    if (report.preview_clipped()) ui.Help("The log is long: its middle is left out, and the preview shows where.");
    // Never written to: the field is read-only.
    ImGui::InputTextMultiline("##preview", const_cast<char*>(shown->c_str()), shown->size() + 1, ImVec2(-FLT_MIN, kPreviewHeight * ui.scale()),
                              ImGuiInputTextFlags_ReadOnly | ImGuiInputTextFlags_WordWrap);
}

void DrawResult(trg::Ui& ui, BugReport& report) {
    using Stage = BugReport::Stage;
    ui.Spacer(4.0f);
    switch (report.stage()) {
        case Stage::kNone:
            return;
        case Stage::kPreparing:
            ui.StatusCard(trg::Status::kBusy, "Preparing report", "The privacy filter is applied on this PC.");
            break;
        case Stage::kSending:
            ui.StatusCard(trg::Status::kBusy, "Sending report", "This takes a few seconds.");
            break;
        case Stage::kUploading:
            ui.StatusCard(trg::Status::kBusy, "Sending the crash report", "", report.upload());
            break;
        case Stage::kCancelling:
            ui.StatusCard(trg::Status::kBusy, "Cancelling", "");
            return;
        case Stage::kFailed:
            ui.StatusCard(trg::Status::kAttention, "Could not send report", (report.problem() + "\nYour description and the selected log are kept.").c_str());
            return;
        case Stage::kSent:
            ui.StatusCard(trg::Status::kReady, "Report sent", ("Report ID: " + report.ticket()).c_str());
            if (ImGui::Button("Copy report ID")) {
                ImGui::SetClipboardText(report.ticket().c_str());
                ui.SetStatus("Report ID copied");
            }
            if (!report.note().empty()) ui.Help(report.note().c_str());
            if (!report.dump_problem().empty()) HelpLine(ui.theme().warn_dot, "The crash report could not be sent. " + report.dump_problem() + " My reports offers it again.", true);
            return;
    }
    if (ImGui::Button("Cancel##sending", ImVec2(130.0f * ui.scale(), 0.0f))) report.CancelSending();
}

const char* SendLabel(BugReport::Stage stage) {
    switch (stage) {
        case BugReport::Stage::kPreparing: return "Preparing report...";
        case BugReport::Stage::kSending:
        case BugReport::Stage::kUploading: return "Sending report...";
        case BugReport::Stage::kCancelling: return "Cancelling...";
        case BugReport::Stage::kFailed: return "Try Again";
        default: return "Send report";
    }
}

void DrawSend(trg::Ui& ui, BugReport& report) {
    ui.Heading("4. Send");
    ImGui::BeginDisabled(report.locked() || report.loading());
    const bool pressed = ui.ButtonRow("Send report", "Sends the description and the selected log, after the privacy filter.", SendLabel(report.stage()), true);
    ImGui::EndDisabled();
    ui.EndRows();
    if (pressed) report.Send();
    DrawResult(ui, report);
    if (report.TakeSpot(BugReport::Spot::kResult)) ImGui::SetScrollHereY(1.0f);
}

}  // namespace

void HelpLine(const ImVec4& color, const std::string& text, bool wrap) {
    ImGui::PushFont(nullptr, trg::layout::kTextHelp);
    ImGui::PushStyleColor(ImGuiCol_Text, color);
    if (wrap) ImGui::PushTextWrapPos(0.0f);
    ImGui::TextUnformatted(text.c_str());
    if (wrap) ImGui::PopTextWrapPos();
    ImGui::PopStyleColor();
    ImGui::PopFont();
}

void DrawBugReportPage(trg::Ui& ui, BugReport& report, const PageActions& actions) {
    KeepClearOfScrollbar(std::floor(trg::layout::kContentPadding * ui.scale()));
    ImGui::PushStyleColor(ImGuiCol_Text, ui.theme().accent);
    ImGui::TextUnformatted("No personal user data is intentionally included.");
    ImGui::PopStyleColor();
    ui.Paragraph("Before anything is sent, the launcher takes addresses, user and computer names, private folders and passwords out of the selected log. Automatic "
                 "filtering cannot promise to catch everything, so open the preview if you want to check what goes out.");
    if (report.has_news()) {
        const bool reply = report.has_reply();
        if (ui.ButtonRow(reply ? "A report has a new reply" : "A report has an update",
                         reply ? "The developer replied to one of your reports." : "Its status changed since you last looked.", "Show"))
            report.ShowNews();
        ui.EndRows();
    }
    DrawDescription(ui, report);
    DrawLogs(ui, report, actions);
    DrawPreview(ui, report);
    DrawSend(ui, report);
    DrawMyReports(ui, report);
}

}  // namespace ito
