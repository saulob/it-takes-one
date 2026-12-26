#include "app.h"

#include <algorithm>
#include <cfloat>
#include <cmath>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <optional>
#include <string>
#include <string_view>
#include <tuple>
#include <utility>

#include <SDL3/SDL.h>
#include <trg/launcher.h>
#include <trg/platform.h>
#include <trg/settings.h>

#include "art.h"
#include "folder_browser.h"
#include "fonts.h"
#include "icons.h"
#include "info.h"
#include "page.h"
#include "updater/update_paths.h"
#include "updater/update_ui.h"

namespace ito {

float HeaderTextRight(const trg::LauncherConfig& config) {
    ImGui::PushFont(config.fonts.regular, config.fonts.size);
    const float s = ImGui::GetFontSize() / config.fonts.size;
    ImGui::PopFont();
    const float header = trg::layout::HeaderHeight(ImGui::GetMainViewport()->Size.y, s);
    const float title_size = std::clamp(header * 0.34f, 30 * s, 44 * s);
    ImFont* bold = config.fonts.bold ? config.fonts.bold : config.fonts.semibold ? config.fonts.semibold : config.fonts.regular;
    ImFont* semibold = config.fonts.semibold ? config.fonts.semibold : bold;
    const float title = bold->CalcTextSizeA(title_size, FLT_MAX, 0.0f, config.branding.title.c_str()).x;
    float subtitle = 0.0f;
    for (const trg::SubtitleSegment& segment : config.branding.subtitle_segments) subtitle += semibold->CalcTextSizeA(15 * s, FLT_MAX, 0.0f, segment.text.c_str()).x;
    // ImGui truncates a window's position: a fraction would let the banner start left of this edge.
    return std::ceil(26 * s + std::max(title, subtitle) + 26 * s);
}

namespace {

constexpr int kPlayPage = 0, kReportPage = 1;
constexpr float kNoteWidth = 1000.0f;  // a narrower footer keeps its room for the sponsor button

// The helper writes every other failure down itself.
void KeepHelperError(const std::filesystem::path& root, const std::string& details) {
    std::error_code ignored;
    std::filesystem::create_directories(root / L"logs", ignored);
    std::ofstream(root / L"logs" / L"launcher_helper.log", std::ios::binary) << details << "\n";
}

void Note(const AppOptions& options, std::string_view text) {
    if (options.log) options.log->Write(text);
}

void Leave(const AppOptions& options, std::string_view step) {
    if (options.log) options.log->Step(step);
}

std::string Activity(const Model& model) {
    std::string text = std::string("operation ") + model.operation();
    if (const unsigned long pid = model.helper_pid()) text += ", helper PID " + std::to_string(pid);
    if (const long long pid = model.game_pid()) text += ", game PID " + std::to_string(pid);
    return text;
}

// Which game PLAY starts, for the pages that do not say it.
std::string PlayNote(const Model& model) {
    const ImGuiViewport* view = ImGui::GetMainViewport();
    if (!model.can_play() || view->Size.x < kNoteWidth * ImGui::GetStyle().FontScaleDpi * ImGui::GetStyle().FontScaleMain) return "";
    return "Plays " + GameVersion(model.installed()->version);
}

// Why the launcher cannot restart now, as far as the window knows without asking the system.
std::string RestartBlocked(const Model& model, const BugReport& report) {
    if (model.game_running() || model.phase() == Phase::kPlaying) return "Close the game first. The update waits.";
    if (model.busy()) return "The mod is being changed. The update waits.";
    if (report.sending()) return "A bug report is being sent. The update waits.";
    return "";
}

// The window from its first frame to the end of its loop. Everything drawn with the renderer ends here, before the renderer.
void RunWindow(Host& host, AppOptions& options, trg::TextFileSettings& settings, WindowPlacement placement) {
    Model model(std::move(options.backend));
    BugReport report(std::move(options.report_backend), options.root);
    trg::update::UpdateController* const updater = options.updater.get();
    Icons icons(host.renderer());
    const std::string licenses = trg::update::Utf8Path(options.resources / L"app" / L"licenses");

    trg::LauncherConfig config;
    config.branding.title = kHeaderTitle;
    config.branding.subtitle_segments = HeaderSubtitle(options.version);
    config.branding.background = LauncherHeader([&icons](int width, int height) { return icons.HeaderArt(width, height); });
    config.branding.title_color = TitleColor();
    config.branding.subtitle_color = SubtitleColor();
    config.branding.title_shadow = IM_COL32(255, 252, 223, 255);
    config.branding.shade_title_side = false;
    config.branding.fade_into_page = false;
    config.theme = LauncherTheme();
    config.fonts = LoadFonts(options.resources);
    config.settings = &settings;
    config.sponsor = {"Sponsor on GitHub", kSponsorUrl, icons.Heart()};
    PageActions actions;
    const auto page = [&](const char* name, const char* blurb, PageIcon icon, std::function<void(trg::Ui&)> draw) {
        config.pages.push_back({name, blurb, std::move(draw), nullptr, nullptr, [&icons, icon](int pixels) { return icons.Page(icon, pixels); }});
    };
    constexpr const char* kPlayBlurb = "Install the mod and start the game.";
    page("Play", kPlayBlurb, PageIcon::kPlay, [&](trg::Ui& ui) { DrawPlayPage(ui, model, actions); });
    page("Bug Report", "Report a problem and send it with one game log.", PageIcon::kBug, [&](trg::Ui& ui) { DrawBugReportPage(ui, report, actions); });
    config.pages.back().needs_attention = [&] { return report.has_news(); };
    page("About", "The mod, your files and project information.", PageIcon::kAbout, [&](trg::Ui& ui) {
        DrawAboutPage(ui, AboutFactsOf(options.version, model, host.graphics()), licenses, model.folders(), actions);
    });
    config.show_play = [&] {
        return !model.failure() && !model.finding_steam() && !model.steam_offer() && (model.phase() == Phase::kInstalled || model.phase() == Phase::kPlaying);
    };
    config.can_play = [&] { return trg::PlayCheck{model.can_play(), "The game is running.", -1}; };
    config.save_button = false;
    config.save_on_play = false;
    config.play_pulse = false;
    config.note = "";
    trg::Launcher launcher(std::move(config));
    FolderBrowser folders;
    actions.browse = [&] {
        if (options.gaming_mode) folders.Open(model.source());
        else host.BrowseFolder(model.source());
    };
    actions.reveal = options.reveal ? std::move(options.reveal) : [](const std::string& path) { trg::OpenInFileManager(path); };
    actions.open = [](const std::string& path) { trg::OpenUrl(path); };

    model.Begin();
    std::optional<WindowPlacement> opened;
    bool shown = false, on_report = false, failed = false, closing = false, quit_after_cancel = false, finished = false;
    Handover handover(*options.desktop, [&](std::string_view text) { Note(options, text); });
    const auto running = [&] { return (model.busy() && !model.game_running()) || report.busy() || handover.eager() || (updater && updater->Busy()); };
    const auto state_shown = [&] {
        return std::tuple(model.phase(), model.game_running(), running(), model.failure().has_value(), model.play_stage(), model.steam_offer(),
                          updater ? updater->snapshot().state : trg::update::UpdateState::kIdle);
    };
    auto last_shown = state_shown();
    std::string activity, close_origin;
    const auto close = [&](const char* origin) {
        closing = true;
        if (close_origin.empty()) Note(options, "close requested: " + (close_origin = origin) + "; " + Activity(model) + (report.sending() ? ", a bug report is being sent" : ""));
    };
    const auto update_action = [&](trg::update::UpdateUiAction action) {
        using trg::update::UpdateUiAction;
        // Installing closes the launcher, so it waits for whatever closing would interrupt.
        const auto ready_to_leave = [&] {
            const std::string blocked = RestartBlocked(model, report);
            if (!blocked.empty()) launcher.SetStatus(blocked, 6.0);
            return blocked.empty();
        };
        bool leave = false;
        switch (action) {
            case UpdateUiAction::kDownload: updater->StartDownload(); break;
            case UpdateUiAction::kRetry:
                if (!updater->RetryNeedsInstall()) updater->Retry();
                else leave = ready_to_leave() && updater->Retry();
                break;
            case UpdateUiAction::kRestart: leave = ready_to_leave() && updater->BeginInstall(); break;
            case UpdateUiAction::kNone: break;
        }
        if (leave) close("the update");
    };
    const auto step = [&] {
        if (const std::optional<std::string> folder = host.TakeFolder(); folder && !closing) model.ChooseFolder(*folder);
        model.Update();
        if (const bool there = launcher.page() == kReportPage; std::exchange(on_report, there) != there) {
            if (there) report.Open();
            else report.Leave();
        }
        report.Update();
        if (updater) updater->Poll();
        if (const auto now = state_shown(); std::exchange(last_shown, now) != now) {
            host.Wake();
            if (model.failure()) {
                if (!failed) report.LogsChanged();
                if (model.failure()->kind == "helper") KeepHelperError(options.root, model.failure()->details);
            }
            failed = model.failure().has_value();
            if (updater && updater->snapshot().state == trg::update::UpdateState::kFailed) report.LogsChanged();
        }
        if (std::string now = Activity(model); now != activity) Note(options, activity = std::move(now));
        if (const std::optional<bool> game = model.TakeGameChange()) {
            report.LogsChanged();
            if (*game) {
                handover.Start(static_cast<unsigned long>(model.game_pid()), Handover::Clock::now());
            } else {
                handover.Stop();
                host.Restore();
            }
        }
        if (handover.Update(Handover::Clock::now()) || (model.play_stage() != PlayStage::kStarting && handover.EngineRuns(Handover::Clock::now()))) {
            if (!options.gaming_mode) host.Minimize();
        }
        if (options.show_requested && options.show_requested()) host.Restore();
        if (host.TakeBrowseFailure()) {
            Note(options, "the system has no folder window; the launcher shows its own");
            folders.Open(model.source());
        }
        if (host.TakeDeviceReset()) {
            Note(options, "the graphics device started over; the textures are made again");
            icons.Forget();
            launcher.config().sponsor.icon = icons.Heart();
        }
        if (closing && model.can_cancel()) {
            closing = false;
            close_origin.clear();
            Note(options, "an installation is running: asking whether to cancel it");
            launcher.ShowPrompt({"Installation in progress",
                                 {"Quitting now cancels it. An earlier installation stays as it was."},
                                 {},
                                 {{"Keep Installing", true, false, {}}, {"Cancel and Quit", false, false, [&] {
                                       quit_after_cancel = true;
                                       model.Cancel();
                                       Leave(options, "cancelling the installation");
                                   }}}});
            host.Restore();
        }
        if (closing || quit_after_cancel) {
            const std::string open = Activity(model);
            const bool playing = model.phase() == Phase::kPlaying, installing = model.cancelling();
            if (model.RequestClose()) {
                Leave(options, "page and helpers");
                if (playing) Note(options, "left to go on without the window: " + open);
                else if (installing) Note(options, "still undoing its work, left to finish without the window: " + open);
                else if (!open.ends_with("none")) Note(options, "stopped: " + open);
                finished = true;
                return;
            }
        }
        const WindowState state = host.State();
        if (!options.gaming_mode) ObservePlacement(placement, state);
        if (!opened) opened = placement;
        if (state.minimized) return;

        const bool play_page = launcher.page() == kPlayPage;
        launcher.config().pages[kPlayPage].blurb = model.installed() ? "" : kPlayBlurb;
        launcher.config().note = play_page ? "" : PlayNote(model);
        launcher.config().hints = !play_page ? "Enter  Select        Esc  Back" : model.can_play() ? "Enter  Play        Esc  Quit" : "Enter  Select        Esc  Quit";
        if (options.gaming_mode) launcher.config().hints = play_page && model.can_play() ? "Start  Play        A  Select" : "A  Select";
        host.BeginFrame();
        // The controller plays the game now, though this window may still hear it.
        const bool deaf = options.gaming_mode && model.game_running();
        if (deaf) ImGui::GetIO().ClearInputKeys();
        // The folder picker owns the input until it closes.
        ImGui::BeginDisabled(host.browsing() || deaf);
        const bool choosing = folders.active();
        trg::Result result = launcher.Frame();
        if (updater) {
            update_action(trg::update::DrawUpdateBanner(updater->snapshot(), launcher.config().theme, launcher.config().fonts, HeaderTextRight(launcher.config())));
        }
        ImGui::EndDisabled();
        if (const std::optional<std::string> folder = folders.Draw(launcher.config().fonts, launcher.config().theme, ImGui::GetStyle().FontScaleDpi * ImGui::GetStyle().FontScaleMain); folder && !closing) model.ChooseFolder(*folder);
        if (choosing || deaf) result = trg::Result::kNone;
        // On the other pages Escape goes back and Enter only presses what is focused.
        if (!play_page && result == trg::Result::kQuit && ImGui::IsKeyPressed(ImGuiKey_Escape, false)) {
            launcher.GoToPage(kPlayPage);
            result = trg::Result::kNone;
        }
        if (!play_page && result == trg::Result::kPlay && (ImGui::IsKeyPressed(ImGuiKey_Enter, false) || ImGui::IsKeyPressed(ImGuiKey_KeypadEnter, false)))
            result = trg::Result::kNone;
        host.EndFrame(launcher.config().theme.bg);
        if (!std::exchange(shown, true)) {
            host.Show();
            if (updater) updater->StartCheck();
        }
        if (options.after_frame && options.after_frame(host, model, report, launcher)) close("after_frame");
        if (host.browsing()) return;
        if (result == trg::Result::kQuit) close(ImGui::IsKeyPressed(ImGuiKey_Escape, false) ? "Escape" : "the Quit button");
        if (result == trg::Result::kPlay) {
            if (options.before_play) options.before_play();
            model.Play();
        }
        if (closing) host.Wake();
    };
    bool stepping = false;
    host.SetLiveDraw([&] {
        if (!stepping) step();
    });
    while (!finished) {
        if (!host.NextFrame(running())) {
            host.ClearCloseRequest();
            close(host.close_origin());
        }
        stepping = true;
        step();
        stepping = false;
    }
    host.SetLiveDraw(nullptr);
    // Its thread is joined after the window is gone, when the options end.
    if (updater) updater->Cancel();
    if (opened && placement != *opened) {
        WritePlacement(settings, placement);
        settings.Save();
    }
}

}  // namespace

bool RunApp(AppOptions options, std::string* error) {
    std::error_code ignored;
    std::filesystem::create_directories(options.root / L"user", ignored);
    trg::TextFileSettings settings(trg::update::Utf8Path(options.root / L"user" / L"launcher.ini"));
    const WindowPlacement placement = ReadPlacement(settings);

    Note(options, "opening, mod " + options.version);
    Host host;
    host.gaming_mode = options.gaming_mode;
    if (!host.Open("It Takes One", placement, options.software_renderer, error)) {
        Note(options, "no window: " + *error);
        return false;
    }
    if (options.opened) options.opened(host);
    if (!options.desktop) options.desktop = SystemDesktop();
    Note(options, "window open, renderer " + host.graphics().selected);
    Note(options, Describe(host.graphics()));
    const WindowState state = host.State();
    char size[96];
    std::snprintf(size, sizeof size, "window %dx%d, display scale %.2f (%.0f DPI)", state.rect.width(), state.rect.height(), host.display_scale(), host.display_scale() * 96.0f);
    Note(options, size);
    RunWindow(host, options, settings, placement);
    host.Close([&](std::string_view part) { Leave(options, part); });
    if (options.log) options.log->EndStep();
    return true;
}

}  // namespace ito
