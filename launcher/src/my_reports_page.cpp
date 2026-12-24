#include <string>

#include "page.h"

namespace ito {
namespace {

constexpr float kContentHeight = 300.0f;

std::string FirstLine(const std::string& text) {
    constexpr size_t kMost = 80;
    std::string line = text.substr(0, text.find('\n'));
    const size_t keep = BytesOf(line, kMost);
    if (keep < line.size() || line.size() < text.size()) line = line.substr(0, keep) + "...";
    return line;
}

std::string StatusLine(const SentReport& report) {
    std::string line = report.status_text;
    if (report.status == "fixed" && !report.fixed.empty()) line += " in " + report.fixed;
    if (report.unavailable) line += "     No longer available";
    else if (report.unseen) line += "     Updated";
    return line;
}

void Label(trg::Ui& ui, const char* text, const ImVec4& color) {
    ImGui::PushFont(ui.fonts().semibold, trg::layout::kTextLabel);
    ImGui::TextColored(color, "%s", text);
    ImGui::PopFont();
}

void Fact(trg::Ui& ui, const char* label, const std::string& value) {
    if (value.empty()) return;
    ImGui::TableNextColumn();
    ImGui::PushFont(ui.fonts().semibold, trg::layout::kTextHelp);
    ImGui::TextUnformatted(label);
    ImGui::PopFont();
    ImGui::TableNextColumn();
    HelpLine(ui.theme().text, value, true);
}

void DrawFacts(trg::Ui& ui, const SentReport& report) {
    if (!ImGui::BeginTable("##facts", 2, ImGuiTableFlags_NoSavedSettings)) return;
    ImGui::TableSetupColumn("", ImGuiTableColumnFlags_WidthFixed, 150.0f * ui.scale());
    ImGui::TableSetupColumn("", ImGuiTableColumnFlags_WidthStretch);
    Fact(ui, "Status", report.status_text);
    Fact(ui, "Fixed in version", report.fixed);
    Fact(ui, "Last update", report.updated);
    Fact(ui, "Sent", report.submitted);
    Fact(ui, "Description", report.description);
    Fact(ui, "Selected log", report.log);
    Fact(ui, "Gameplay report", report.f5);
    Fact(ui, "Mod version", report.mod);
    Fact(ui, "Game version", report.game);
    ImGui::EndTable();
}

void DrawMessage(trg::Ui& ui, const std::string& message, bool fresh) {
    Label(ui, fresh ? "Message from developer     New reply" : "Message from developer", ui.theme().accent);
    ImGui::PushTextWrapPos(0.0f);
    ImGui::TextUnformatted(message.c_str());
    ImGui::PopTextWrapPos();
    ui.Spacer(4.0f);
}

void DrawFeedback(trg::Ui& ui, BugReport& report, const SentReport& sent) {
    if (sent.feedback.empty()) return;
    if (sent.feedback == "fixed") {
        HelpLine(ui.theme().accent, "You confirmed that this issue is fixed", true);
    } else if (sent.feedback == "not_fixed") {
        Label(ui, "The issue is still happening", ui.theme().text);
        HelpLine(ui.theme().dim, "A new report brings the developer fresh logs.", true);
        if (ImGui::Button("Send a new report")) report.StartOver();
    } else {
        Label(ui, "Did this fix the issue?", ui.theme().text);
        ImGui::BeginDisabled(report.answering() || sent.unavailable);
        if (ImGui::Button("Yes, fixed")) report.Answer(sent.ticket, true);
        ImGui::SameLine();
        if (ImGui::Button("No, still happening")) report.Answer(sent.ticket, false);
        ImGui::EndDisabled();
        if (report.answering()) HelpLine(ui.theme().dim, "Sending your answer...");
        else if (!report.answer_problem().empty()) HelpLine(ui.theme().warn_dot, "Your answer was not sent. " + report.answer_problem(), true);
    }
    ui.Spacer(4.0f);
}

bool ConfirmRemoval(trg::Ui& ui) {
    const float s = ui.scale();
    if (ImGui::Button("Remove from this PC")) ImGui::OpenPopup("##remove");
    ImGui::PushStyleVar(ImGuiStyleVar_WindowPadding, ImVec2(24.0f * s, 20.0f * s));
    const bool open = ImGui::BeginPopupModal("##remove", nullptr, ImGuiWindowFlags_AlwaysAutoResize | ImGuiWindowFlags_NoTitleBar | ImGuiWindowFlags_NoSavedSettings);
    ImGui::PopStyleVar();
    if (!open) return false;
    Label(ui, "Remove this report from this PC?", ui.theme().text);
    HelpLine(ui.theme().dim, "It leaves this list only. The report stays with the developer.");
    ImGui::Dummy(ImVec2(320.0f * s, 6.0f * s));
    const bool confirmed = ui.AccentButton("Remove", ImVec2(150.0f * s, 0.0f));
    ImGui::SameLine();
    const bool cancelled = ImGui::Button("Cancel", ImVec2(150.0f * s, 0.0f)) || ImGui::IsKeyPressed(ImGuiKey_Escape, false);
    if (confirmed || cancelled) ImGui::CloseCurrentPopup();
    ImGui::EndPopup();
    return confirmed;
}

void DrawDetails(trg::Ui& ui, BugReport& report, const SentReport& sent) {
    if (sent.unavailable) HelpLine(ui.theme().warn_dot, "This report was removed from the online service. The last known status is shown.", true);
    if (!sent.message.empty()) DrawMessage(ui, sent.message, report.fresh_reply() == sent.ticket);
    DrawFeedback(ui, report, sent);
    DrawFacts(ui, sent);
    if (sent.dump) {
        HelpLine(ui.theme().dim, "The crash report of this one could not be sent.", true);
        ImGui::BeginDisabled(report.locked() || report.uploading(sent.ticket));
        if (ImGui::Button(report.uploading(sent.ticket) ? "Sending...###dump" : "Retry crash report upload###dump")) report.RetryDump(sent.ticket);
        ImGui::EndDisabled();
        if (!report.dump_problem().empty()) HelpLine(ui.theme().warn_dot, report.dump_problem(), true);
    }
    ui.Spacer(4.0f);
    ImGui::BeginDisabled(report.reading() || sent.unavailable);
    if (ImGui::Button(report.reading() ? "Loading...###content" : report.content().empty() ? "What was sent###content" : "Hide report###content")) report.ToggleContent(sent.ticket);
    ImGui::EndDisabled();
    ImGui::SameLine();
    if (ConfirmRemoval(ui)) report.Forget(sent.ticket);
    if (!report.content_problem().empty()) HelpLine(ui.theme().warn_dot, report.content_problem(), true);
    if (report.content().empty()) return;
    // Never written to: the field is read-only.
    ImGui::InputTextMultiline("##content", const_cast<char*>(report.content().c_str()), report.content().size() + 1, ImVec2(-FLT_MIN, kContentHeight * ui.scale()),
                              ImGuiInputTextFlags_ReadOnly | ImGuiInputTextFlags_WordWrap);
}

void DrawOpenReport(trg::Ui& ui, BugReport& report, const SentReport& sent) {
    const float s = ui.scale();
    ImGui::PushStyleColor(ImGuiCol_ChildBg, ui.theme().bg);
    ImGui::PushStyleColor(ImGuiCol_Border, ui.theme().border_panel);
    ImGui::PushStyleVar(ImGuiStyleVar_ChildRounding, 12.0f * s);
    ImGui::PushStyleVar(ImGuiStyleVar_WindowPadding, ImVec2(12.0f * s, 12.0f * s));
    ImGui::BeginChild("##details", ImVec2(0.0f, 0.0f), ImGuiChildFlags_Borders | ImGuiChildFlags_AutoResizeY | ImGuiChildFlags_NavFlattened, ImGuiWindowFlags_NoSavedSettings);
    ImGui::PopStyleVar(2);
    ImGui::PopStyleColor(2);
    // A card that grows to its content has no height on its first frame, and a scroll asked for then falls short.
    const bool settled = !ImGui::IsWindowAppearing();
    DrawDetails(ui, report, sent);
    ImGui::EndChild();
    if (settled && report.TakeSpot(BugReport::Spot::kDetails)) ImGui::SetScrollFromPosY(ImGui::GetItemRectMin().y - ImGui::GetWindowPos().y, 0.1f);
}

}  // namespace

void DrawMyReports(trg::Ui& ui, BugReport& report) {
    ui.Heading("My reports");
    ui.Help("Only reports sent from this PC are listed here.");
    if (report.sent().empty()) {
        ui.Paragraph(report.loading() ? "Reading the list..." : "No reports sent from this PC");
        return;
    }
    ImGui::BeginDisabled(report.checking());
    if (ImGui::Button(report.checking() ? "Checking...###refresh" : "Refresh###refresh", ImVec2(130.0f * ui.scale(), 0.0f))) report.Refresh();
    ImGui::EndDisabled();
    if (report.check_failed()) HelpLine(ui.theme().warn_dot, "Could not check for updates. The last known status is shown.", true);
    // The buttons below only queue work, so the list stays as it is while it is drawn.
    std::string toggled;
    for (const SentReport& sent : report.sent()) {
        const bool open = report.details() == sent.ticket;
        ui.RowLeft(sent.ticket.c_str(), FirstLine(sent.description).c_str());
        HelpLine(ui.theme().accent, StatusLine(sent));
        if (sent.new_message) HelpLine(ui.theme().accent, "New reply");
        HelpLine(ui.theme().dim, sent.submitted);
        ui.RowControl();
        ImGui::PushID(sent.ticket.c_str());
        if (ImGui::Button(open ? "Close details###details" : "View details###details", ImVec2(-FLT_MIN, 0.0f))) toggled = sent.ticket;
        ImGui::PopID();
        if (!open) continue;
        ui.EndRows();
        ImGui::PushID(sent.ticket.c_str());
        DrawOpenReport(ui, report, sent);
        ImGui::PopID();
    }
    ui.EndRows();
    if (!toggled.empty()) report.ToggleDetails(toggled);
}

}  // namespace ito
