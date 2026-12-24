#include "model.h"

#include <algorithm>
#include <cstdio>
#include <utility>

namespace ito {
namespace {

constexpr size_t kKeptLines = 20;
constexpr std::string_view kNothingToDo = "Already up to date";

bool InsideCharacter(char byte) { return (static_cast<unsigned char>(byte) & 0xC0) == 0x80; }

std::vector<std::string> Concat(std::vector<std::string> arguments, const std::string& log) {
    if (!log.empty()) arguments.insert(arguments.end(), {"--log", log});
    return arguments;
}

}  // namespace

float Progress::Fraction() const {
    if (size > 0) return static_cast<float>(std::clamp(static_cast<double>(bytes) / static_cast<double>(size), 0.0, 1.0));
    if (total > 0) return static_cast<float>(std::clamp(static_cast<double>(done) / static_cast<double>(total), 0.0, 1.0));
    return -1.0f;
}

std::string GameVersion(const std::string& label) {
    constexpr std::string_view kWord = "Version ";
    const bool numbered = label.starts_with(kWord) && label.size() > kWord.size() && label[kWord.size()] >= '0' && label[kWord.size()] <= '9';
    return numbered ? label.substr(kWord.size()) : label;
}

std::string Shortened(const std::string& text, float width, const std::function<float(const std::string&)>& measure) {
    if (measure(text) <= width) return text;
    const auto keep = [&](size_t bytes) {
        size_t head = bytes / 3, tail = text.size() - (bytes - head);
        while (head > 0 && InsideCharacter(text[head])) --head;
        while (tail < text.size() && InsideCharacter(text[tail])) ++tail;
        return text.substr(0, head) + "\xE2\x80\xA6" + text.substr(tail);
    };
    size_t fits = 0, most = text.empty() ? 0 : text.size() - 1;
    while (fits < most) {
        const size_t middle = (fits + most + 1) / 2;
        if (measure(keep(middle)) <= width) fits = middle;
        else most = middle - 1;
    }
    return keep(fits);
}

std::string FormatSize(long long bytes) {
    char text[32];
    constexpr double kGb = 1024.0 * 1024.0 * 1024.0;
    const double value = static_cast<double>(std::max(bytes, 0LL));
    if (value >= kGb) std::snprintf(text, sizeof text, "%.1f GB", value / kGb);
    else std::snprintf(text, sizeof text, value < 100.0 * 1024.0 * 1024.0 ? "%.1f MB" : "%.0f MB", value / (1024.0 * 1024.0));
    return text;
}

std::string FormatCount(long long value) {
    std::string text = std::to_string(value);
    for (size_t at = text.size(); at > 3 && text[at - 4] != '-'; at -= 3) text.insert(at - 3, ",");
    return text;
}

std::string ProgressText(const Progress& progress) {
    std::string text;
    if (progress.size > 0) text = FormatSize(progress.bytes) + " of " + FormatSize(progress.size);
    else if (progress.total > 0) text = FormatCount(progress.done) + " of " + FormatCount(progress.total);
    else if (progress.done > 0) text = FormatCount(progress.done);
    if (const float fraction = progress.Fraction(); fraction >= 0.0f) text += "     " + std::to_string(static_cast<int>(fraction * 100.0f)) + "%";
    return text;
}

Model::Model(std::unique_ptr<Backend> backend, std::chrono::milliseconds patience) : backend_(std::move(backend)), patience_(patience) {}

const char* Model::operation() const {
    switch (command_) {
    case Command::kNone: return "none";
    case Command::kStatus: return "status";
    case Command::kDetect: return "detect";
    case Command::kFindSteam: return "detect Steam";
    case Command::kInstall: return "install";
    case Command::kUpdate: return "update";
    case Command::kUninstall: return "uninstall";
    case Command::kPlay: return "play";
    }
    return "unknown";
}

void Model::Fail(Command command, Failure failure) {
    failed_ = command;
    failure_ = std::move(failure);
}

void Model::Run(Command command, std::vector<std::string> arguments) {
    result_.reset();
    output_.clear();
    progress_ = {};
    work_reason_.clear();
    cancelling_ = optimizing_ = scripts_ready_ = false;
    std::string error;
    if (!backend_->Start(Concat(std::move(arguments), log_), &error)) {
        Fail(command, {"helper", "The launcher's files are incomplete. Extract or build it again.", error});
        play_next_ = false;
        Settle();
        return;
    }
    command_ = command;
}

void Model::Begin() {
    if (busy()) return;
    phase_ = Phase::kLoading;
    installed_.reset();
    steam_.reset();
    steam_offer_ = steam_missing_ = false;
    Run(Command::kStatus, {"status"});
}

void Model::Locate() {
    if (busy()) return;
    failure_.reset();
    notice_.clear();
    asked_.clear();
    phase_ = Phase::kDetecting;
    Run(Command::kDetect, {"detect"});
}

void Model::Select(size_t candidate) {
    if (busy() || candidate >= candidates_.size() || !candidates_[candidate].problem.empty()) return;
    failure_.reset();
    chosen_ = candidates_[candidate];
    from_steam_ = !listed_from_folder_;
    Settle();
}

void Model::ChooseFolder(const std::string& path) {
    if (busy() || path.empty()) return;
    failure_.reset();
    notice_.clear();
    asked_ = path;
    phase_ = Phase::kDetecting;
    Run(Command::kDetect, {"detect", "--game", path});
}

void Model::Back() {
    if (busy()) return;
    const bool failed = failure_.has_value();
    failure_.reset();
    notice_.clear();
    if (!failed || installed_) {
        chosen_.reset();
        candidates_.clear();
    }
    Settle();
}

void Model::Install(const std::string& path, bool steam, bool again) {
    failure_.reset();
    notice_.clear();
    target_ = path;
    target_steam_ = steam;
    target_again_ = again;
    phase_ = Phase::kInstalling;
    std::vector<std::string> arguments{"install", "--game", path};
    if (steam) arguments.push_back("--steam");
    if (again) arguments.push_back("--reinstall");
    Run(Command::kInstall, std::move(arguments));
}

void Model::DetectSteam() {
    if (busy()) return;
    notice_.clear();
    steam_offer_ = steam_missing_ = false;
    found_.clear();
    Run(Command::kFindSteam, {"detect"});
}

void Model::UseSteam() {
    if (busy() || !steam_) return;
    steam_offer_ = false;
    chosen_.reset();
    candidates_.clear();
    Install(std::string(steam_->path), true);
}

void Model::DeclineSteam() { steam_offer_ = false; }

void Model::Install() {
    if (can_install()) Install(std::string(chosen_->path));
}

void Model::Reinstall() {
    if (!busy() && installed_ && !source_.empty()) Install(std::string(source_), false, true);
}

void Model::Uninstall() {
    if (busy() || !installed_) return;
    failure_.reset();
    notice_.clear();
    phase_ = Phase::kInstalling;
    Run(Command::kUninstall, {"uninstall"});
}

void Model::Cancel() {
    if (can_cancel()) {
        cancelling_ = true;
        cancelled_at_ = std::chrono::steady_clock::now();
        play_next_ = false;
        backend_->Cancel();
    } else if (command_ == Command::kDetect && !asked_.empty() && !cancelling_) {
        cancelling_ = true;  // the search writes down that it was stopped
        backend_->Cancel();
    } else if (command_ == Command::kFindSteam) {
        backend_->Kill();
        command_ = Command::kNone;
        found_.clear();
    } else if (command_ == Command::kDetect) {
        backend_->Kill();
        cancelling_ = false;
        command_ = Command::kNone;
        found_.clear();
        Settle();
    }
}

void Model::Play() {
    if (!can_play()) return;
    notice_.clear();
    repaired_ = false;
    if (installed_->mod_outdated) {
        play_next_ = true;
        phase_ = Phase::kInstalling;
        Run(Command::kUpdate, {"update"});
        return;
    }
    StartGame();
}

void Model::StartGame(bool now) {
    game_started_ = false;
    play_stage_ = PlayStage::kStarting;
    phase_ = Phase::kPlaying;
    std::vector<std::string> arguments{"play"};
    if (now) arguments.push_back("--now");
    Run(Command::kPlay, std::move(arguments));
}

void Model::Retry() {
    if (busy() || !failure_) return;
    const bool steam_gone = failure_->kind == "steam_moved";
    failure_.reset();
    switch (failed_) {
    case Command::kDetect:
        if (asked_.empty()) Locate();
        else ChooseFolder(std::string(asked_));
        break;
    case Command::kFindSteam:
        DetectSteam();
        break;
    case Command::kInstall:
        if (steam_gone) DetectSteam();
        else Install(std::string(target_), target_steam_, target_again_);
        break;
    case Command::kUninstall:
        Uninstall();
        break;
    case Command::kUpdate:
    case Command::kPlay:
        Play();
        break;
    default:
        Begin();
        break;
    }
}

bool Model::RequestClose() {
    switch (command_) {
    case Command::kInstall:
    case Command::kUpdate:
        closing_ = true;
        Cancel();  // the backend undoes its work before it ends
        if (std::chrono::steady_clock::now() - cancelled_at_ < patience_) return false;
        backend_->Detach();
        command_ = Command::kNone;
        return true;
    case Command::kUninstall:
        if (!std::exchange(closing_, true)) cancelled_at_ = std::chrono::steady_clock::now();
        if (std::chrono::steady_clock::now() - cancelled_at_ < patience_) return false;
        [[fallthrough]];
    case Command::kPlay:
        backend_->Detach();
        command_ = Command::kNone;
        return true;
    case Command::kNone:
        return true;
    default:
        backend_->Kill();
        command_ = Command::kNone;
        return true;
    }
}

std::optional<bool> Model::TakeGameChange() { return std::exchange(game_change_, std::nullopt); }

void Model::Update() {
    if (!busy()) return;
    for (const std::string& line : backend_->TakeLines()) {
        if (const std::optional<Event> event = ParseEvent(line)) {
            Handle(*event);
        } else if (!line.empty()) {
            if (output_.size() == kKeptLines) output_.erase(output_.begin());
            output_.push_back(line);
        }
    }
    int code = 0;
    if (backend_->TakeExit(&code)) Finish(code);
}

void Model::Handle(const Event& event) {
    if (event.name == "progress") {
        progress_ = {event.Text("stage"), event.Number("done"), event.Number("total"), event.Number("bytes"), event.Number("size")};
    } else if (event.name == "log") {
        log_ = event.Text("path");
    } else if (event.name == "candidate") {
        found_.push_back({event.Text("path"), event.Text("buildid"), event.Text("version"), event.Text("problem"), event.Number("in_use") != 0});
    } else if (event.name == "steam") {
        steam_ = Candidate{event.Text("path"), event.Text("buildid"), "", "", event.Number("in_use") != 0};
    } else if (event.name == "game") {
        play_stage_ = event.Text("stage") == "running" ? PlayStage::kRunning : PlayStage::kScripts;
    } else if (event.name == "source") {
        source_ = event.Text("path");
        source_version_ = event.Text("version");
        if (event.Number("busy") || event.Number("running")) notice_ = "The game is running.";
    } else if (event.name == "scripts") {
        scripts_ready_ = event.Number("ready") != 0;
    } else if (event.name == "optimizing") {
        optimizing_ = true;
    } else if (event.name == "folders") {
        folders_ = {event.Text("mod"), event.Text("saves"), event.Text("logs")};
    } else if (event.name == "preparing") {
        work_reason_ = event.Text("reason") == kNothingToDo ? "" : event.Text("reason");
    } else if (event.name == "installed") {
        installed_ = Installed{event.Text("mod"), event.Text("version"), event.Text("buildid"), event.Number("mod_outdated") != 0};
    } else if (event.name == "started") {
        game_started_ = true;
        game_pid_ = event.Number("pid");
        game_change_ = true;
    } else if (event.name == "result") {
        result_ = event;
    }
}

void Model::Finish(int code) {
    const Command command = std::exchange(command_, Command::kNone);
    const bool ok = code == 0 && result_ && result_->Number("ok") == 1;
    const bool cancelled = result_ && result_->Text("kind") == "cancelled";
    cancelling_ = false;
    const std::string kind = result_ ? result_->Text("kind") : "";
    if (!ok && command == Command::kPlay && !repaired_ && (kind == "game_changed" || kind == "damaged" || kind == "unprepared")) {
        repaired_ = play_next_ = true;  // once for each press of PLAY
        phase_ = Phase::kInstalling;
        Run(Command::kUpdate, {"update"});
        return;
    }
    if (!ok && !cancelled) {
        std::string lines;
        for (const std::string& line : output_) lines += line + "\n";
        Fail(command, result_ ? Failure{result_->Text("kind"), result_->Text("message"), result_->Text("details")}
                     : Failure{"helper", "The launcher's helper stopped unexpectedly.", "exit code " + std::to_string(code) + "\n" + lines});
        if (result_) {
            failure_->path = result_->Text("path");
            failure_->all_users = result_->Number("all_users") != 0;
        }
    }
    if (game_started_) {
        game_started_ = false;
        game_change_ = false;
    }
    const auto usable = [](const Candidate& candidate) { return candidate.problem.empty(); };
    if (command == Command::kFindSteam) {
        const std::vector<Candidate> found = std::exchange(found_, {});
        if (!ok) return;  // the page keeps what it showed, with the failure
        const auto first = std::find_if(found.begin(), found.end(), usable);
        if (first == found.end()) {
            steam_.reset();
            steam_missing_ = true;
        } else {
            steam_ = *first;
            steam_offer_ = !steam_in_use();
        }
        return;
    }
    if (command == Command::kDetect) {
        std::vector<Candidate> found = std::exchange(found_, {});
        const auto count = std::count_if(found.begin(), found.end(), usable);
        if (ok && count == 0) {
            std::string details;
            for (const Candidate& candidate : found) details += candidate.path + "\n" + candidate.problem + "\n";
            if (asked_.empty()) Fail(command, {"no_steam", "It Takes Two was not found in Steam.", details});
            else Fail(command, {"incomplete", found.empty() ? "Game executable not found." : found.front().problem, details});
        } else if (ok) {
            candidates_ = std::move(found);
            listed_from_folder_ = !asked_.empty();
            chosen_.reset();
            if (!listed_from_folder_) steam_ = *std::find_if(candidates_.begin(), candidates_.end(), usable);
            if (count == 1) Select(static_cast<size_t>(std::find_if(candidates_.begin(), candidates_.end(), usable) - candidates_.begin()));
        }
    } else if (command == Command::kUpdate && ok && std::exchange(play_next_, false) && !closing_) {
        installed_->mod_outdated = false;
        StartGame(true);
        return;
    } else if ((command == Command::kInstall || command == Command::kUpdate || command == Command::kUninstall) && !closing_) {
        play_next_ = false;
        if (command != Command::kUpdate && ok) {
            chosen_.reset();
            candidates_.clear();
        }
        Begin();  // whatever happened, the backend says what is installed now
        return;
    } else if (command == Command::kStatus && !installed_ && !chosen_ && !source_.empty()) {
        chosen_.emplace();  // the folder of an earlier installation; only the player installs
        chosen_->path = source_;
        chosen_->version = source_version_;
        from_steam_ = false;
    }
    Settle();
}

Help Model::help() const {
    if (phase_ == Phase::kLoading || (failure_ && installed_) || finding_steam() || steam_offer_) return Help::kNone;
    return !failure_ && (phase_ == Phase::kInstalled || phase_ == Phase::kPlaying) ? Help::kPlay : Help::kInstall;
}

void Model::Settle() {
    if (chosen_) phase_ = Phase::kReady;
    else if (!candidates_.empty()) phase_ = Phase::kChoose;
    else if (installed_) phase_ = Phase::kInstalled;
    else phase_ = Phase::kStart;
}

}  // namespace ito
