#include "updater/update_ui.h"

#include <algorithm>
#include <cfloat>
#include <cmath>
#include <string>
#include <vector>

#include <imgui.h>

#include "trg/platform.h"

namespace trg::update {

namespace {

void Text(const char* text, float size, ImFont* font, const ImVec4& color) {
  ImGui::PushFont(font, size);
  ImGui::PushStyleColor(ImGuiCol_Text, color);
  ImGui::TextUnformatted(text);
  ImGui::PopStyleColor();
  ImGui::PopFont();
}

void WrappedText(const std::string& text, float size, ImFont* font, const ImVec4& color, float width) {
  ImGui::PushFont(font, size);
  ImGui::PushStyleColor(ImGuiCol_Text, color);
  ImGui::PushTextWrapPos(width);
  ImGui::TextUnformatted(text.c_str());
  ImGui::PopTextWrapPos();
  ImGui::PopStyleColor();
  ImGui::PopFont();
}

bool AccentButton(const char* label, const trg::Theme& theme, const ImVec2& size) {
  ImGui::PushStyleColor(ImGuiCol_Button, theme.accent);
  ImGui::PushStyleColor(ImGuiCol_ButtonHovered, theme.accent_hot);
  ImGui::PushStyleColor(ImGuiCol_ButtonActive, ImVec4(theme.accent.x * 0.85f, theme.accent.y * 0.85f,
                                                      theme.accent.z * 0.85f, 1.0f));
  ImGui::PushStyleColor(ImGuiCol_Text, theme.on_accent);
  const bool clicked = ImGui::Button(label, size);
  ImGui::PopStyleColor(4);
  return clicked;
}

struct Banner {
  std::string title;
  std::string notice;
  std::vector<std::string> details;
  std::string button;
  UpdateUiAction action = UpdateUiAction::kNone;
  bool progress = false;
  bool release_notes = false;
};

Banner Compose(const UpdateSnapshot& snapshot) {
  Banner banner;
  if (snapshot.state != UpdateState::kFailed) {
    banner.notice = snapshot.notice;
  }
  switch (snapshot.state) {
    case UpdateState::kChecking:
      banner.title = "Checking for updates";
      banner.details = {"Contacting GitHub..."};
      break;
    case UpdateState::kAvailable:
      banner.title = "Update available";
      banner.release_notes = !snapshot.release_url.empty();
      banner.details = {"Version " + snapshot.latest_version + " is available",
                        "You are using " + snapshot.current_version};
      if (snapshot.install_supported) {
        banner.button = "UPDATE NOW";
        banner.action = UpdateUiAction::kDownload;
      } else {
        banner.details.push_back(snapshot.install_unsupported_reason.empty() ? "Automatic installation is not available."
                                                                             : snapshot.install_unsupported_reason);
      }
      break;
    case UpdateState::kDownloading:
      banner.title = "Downloading update";
      banner.details = {snapshot.progress >= 0.0f
                            ? "Downloading update " +
                                  std::to_string(int(std::clamp(snapshot.progress, 0.0f, 1.0f) * 100.0f + 0.5f)) + "%"
                            : "Downloading update"};
      banner.progress = true;
      break;
    case UpdateState::kVerifying:
      banner.title = "Verifying update";
      banner.details = {"Checking the download and preparing the files."};
      break;
    case UpdateState::kReadyToRestart:
      banner.title = "Update ready";
      banner.details = {"Version " + snapshot.latest_version + " is ready. The launcher will restart."};
      banner.button = "RESTART TO UPDATE";
      banner.action = UpdateUiAction::kRestart;
      break;
    case UpdateState::kFailed:
      banner.title = snapshot.retry_check ? "Update check failed" : "Update failed";
      banner.details = {snapshot.retry_check ? "Check your connection and try again." : snapshot.error};
      if (snapshot.retry_available) {
        banner.button = "RETRY";
        banner.action = UpdateUiAction::kRetry;
      }
      break;
    default:
      break;
  }
  return banner;
}

float TextHeight(const std::string& text, float size, ImFont* font, float width) {
  ImGui::PushFont(font, size);
  const float height = ImGui::CalcTextSize(text.c_str(), nullptr, false, width).y;
  ImGui::PopFont();
  return height;
}

}  // namespace

UpdateUiAction DrawUpdateBanner(const UpdateSnapshot& snapshot, const trg::Theme& theme, const trg::Fonts& fonts,
                                float reserved_left) {
  if (!ShowsUpdateBanner(snapshot)) {
    return UpdateUiAction::kNone;
  }

  const float base_size = fonts.size > 0.0f ? fonts.size : trg::layout::kTextBody;
  ImFont* base = fonts.regular ? fonts.regular : ImGui::GetFont();
  ImGui::PushFont(base, base_size);
  const float s = std::max(0.75f, ImGui::GetFontSize() / base_size);
  const ImGuiViewport* viewport = ImGui::GetMainViewport();
  const float header = trg::layout::HeaderHeight(viewport->Size.y, s);
  const float touch = trg::TouchHeight();
  const float right_margin = 22.0f * s;
  const float width = std::max(std::min({std::max(viewport->Size.x * 0.42f, 260.0f * s), 400.0f * s,
                                         viewport->Size.x - right_margin - reserved_left}),
                               220.0f * s);
  // ImGui cuts a window to whole pixels: a padding with a fraction leaves it short of its content, and it scrolls.
  const float padding = std::floor(14.0f * s);
  const float stacked_padding = std::floor(8.0f * s);
  const Banner banner = Compose(snapshot);
  ImFont* semibold = fonts.semibold ? fonts.semibold : base;
  ImFont* regular = fonts.regular ? fonts.regular : base;
  const float title_size = 16.0f;
  const float body_size = touch > 0.0f ? 14.0f : 13.0f;
  const float button_height = touch > 0.0f ? touch : 28.0f * s;
  const float spacing = 2.0f * s;
  const float gap = 4.0f * s;

  const auto column_height = [&](const std::vector<std::string>& details, float wrap, float notice_gap) {
    float height = TextHeight(banner.title, title_size, semibold, -1.0f);
    if (!banner.notice.empty()) {
      height += spacing + TextHeight(banner.notice, body_size, regular, wrap) + notice_gap;
    }
    for (const std::string& detail : details) {
      height += spacing + TextHeight(detail, body_size, regular, wrap);
    }
    return banner.progress ? height + spacing + 6.0f * s : height;
  };
  const float stacked_height = stacked_padding * 2.0f +
                               column_height(banner.details, width - padding * 3.0f, spacing + gap) +
                               (banner.button.empty() ? 0.0f : spacing * 2.0f + gap + button_height);

  // Dragon's stacked banner covers the page when the header is short: the button then stands beside the text.
  const float tallest = header - 2.0f * s;
  const bool compact = stacked_height > tallest;
  std::vector<std::string> details = banner.details;
  float banner_width = width;
  float column_width = width - padding * 2.0f;
  float button_width = -FLT_MIN;
  const float padding_y = compact ? std::floor(5.0f * s) : stacked_padding;
  const float column_gap = 12.0f * s;
  float y = std::min(std::max(8.0f * s, (header - 104.0f * s) * 0.5f), header - stacked_height - s);
  if (compact) {
    for (size_t index = 1; index < banner.details.size(); ++index) {
      std::string& joined = details.front();
      joined += (joined.ends_with('.') ? " " : ". ") + banner.details[index];
    }
    details.resize(std::min<size_t>(details.size(), 1));
    banner_width = std::max(std::min(640.0f * s, viewport->Size.x - right_margin - reserved_left), width);
    button_width = banner.button.empty() ? 0.0f : ImGui::CalcTextSize(banner.button.c_str()).x + 24.0f * s;
    column_width = banner_width - padding * 2.0f - (banner.button.empty() ? 0.0f : button_width + column_gap);
    float height = column_height(details, column_width, 0.0f);
    if (!banner.button.empty()) {
      height = std::max(height, button_height);
    }
    if (height + padding_y * 2.0f > tallest) {
      column_width -= std::ceil(ImGui::GetStyle().ScrollbarSize);
    }
    y = std::max(s, (header - height - padding_y * 2.0f) * 0.5f);
  }
  const ImVec2 position(viewport->Pos.x + viewport->Size.x - banner_width - right_margin, viewport->Pos.y + y);

  ImGui::PushStyleVar(ImGuiStyleVar_WindowPadding, ImVec2(padding, padding_y));
  ImGui::PushStyleVar(ImGuiStyleVar_ChildRounding, 10.0f * s);
  ImGui::PushStyleVar(ImGuiStyleVar_ChildBorderSize, 1.0f * s);
  ImGui::PushStyleVar(ImGuiStyleVar_FrameRounding, 7.0f * s);
  ImGui::PushStyleVar(ImGuiStyleVar_ItemSpacing, ImVec2(6.0f * s, spacing));
  ImGui::PushStyleColor(ImGuiCol_ChildBg, ImVec4(theme.panel.x, theme.panel.y, theme.panel.z, 0.96f));
  ImGui::PushStyleColor(ImGuiCol_Border, ImVec4(theme.accent.x, theme.accent.y, theme.accent.z, 0.55f));
  ImGui::PushStyleColor(ImGuiCol_Text, theme.text);
  ImGui::PushStyleColor(ImGuiCol_TextLink, theme.accent);
  // Inside the launcher's own window, so that the keyboard and a controller reach its buttons.
  ImGui::Begin("##trg_launcher");
  ImGui::SetCursorScreenPos(position);
  if (compact) {
    // An error longer than the header holds scrolls instead of covering the page.
    ImGui::SetNextWindowSizeConstraints(ImVec2(banner_width, 0.0f), ImVec2(banner_width, tallest));
  }
  ImGui::BeginChild("##update_banner", ImVec2(banner_width, 0.0f),
                    ImGuiChildFlags_Borders | ImGuiChildFlags_AutoResizeY | ImGuiChildFlags_NavFlattened |
                        ImGuiChildFlags_AlwaysUseWindowPadding,
                    compact ? ImGuiWindowFlags_None
                            : ImGuiWindowFlags_NoScrollbar | ImGuiWindowFlags_NoScrollWithMouse);

  const float text_edge = compact ? padding + column_width : width - padding;
  const float wrap_edge = compact ? padding + column_width : width - padding * 2.0f;
  const float top = ImGui::GetCursorPosY();
  UpdateUiAction action = UpdateUiAction::kNone;
  ImGui::BeginGroup();
  if (banner.release_notes) {
    ImGui::PushFont(semibold, title_size);
    ImGui::TextUnformatted(banner.title.c_str());
    ImGui::PopFont();
    ImGui::PushFont(regular, touch > 0.0f ? body_size : 11.5f);
    const char* notes = "Release notes";
    const float link_width = ImGui::CalcTextSize(notes).x;
    ImGui::SameLine();
    ImGui::SetCursorPosX(std::max(padding, text_edge - link_width));
    if (ImGui::TextLink(notes)) {
      trg::OpenUrl(snapshot.release_url);
    }
    ImGui::PopFont();
  } else {
    Text(banner.title.c_str(), title_size, semibold, theme.text);
  }
  if (!banner.notice.empty()) {
    WrappedText(banner.notice, body_size, regular, theme.dim, wrap_edge);
    if (!compact) {
      ImGui::Dummy(ImVec2(0.0f, gap));
    }
  }
  for (const std::string& detail : details) {
    WrappedText(detail, body_size, regular, theme.dim, wrap_edge);
  }
  if (banner.progress) {
    ImGui::PushStyleColor(ImGuiCol_PlotHistogram, theme.accent);
    ImGui::ProgressBar(std::clamp(snapshot.progress, 0.0f, 1.0f), ImVec2(compact ? column_width : -FLT_MIN, 6.0f * s),
                       "");
    ImGui::PopStyleColor();
  }
  ImGui::EndGroup();
  if (!banner.button.empty()) {
    if (compact) {
      const float text_height = ImGui::GetItemRectSize().y;
      ImGui::SameLine(padding + column_width + column_gap);
      ImGui::SetCursorPosY(top + std::max(0.0f, (text_height - button_height) * 0.5f));
    } else {
      ImGui::Dummy(ImVec2(0.0f, gap));
    }
    if (AccentButton(banner.button.c_str(), theme, ImVec2(button_width, button_height))) {
      action = banner.action;
    }
  }

  ImGui::EndChild();
  ImGui::End();
  ImGui::PopStyleColor(4);
  ImGui::PopStyleVar(5);
  ImGui::PopFont();
  return action;
}

}  // namespace trg::update
