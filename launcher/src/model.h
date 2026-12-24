// What the window shows and which backend command runs, without any drawing: everything here is tested headless.
#pragma once

#include <chrono>
#include <functional>
#include <memory>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

#include "protocol.h"

namespace ito {

// Runs one backend command at a time.
class Backend {
public:
    virtual ~Backend() = default;
    virtual bool Start(const std::vector<std::string>& arguments, std::string* error) = 0;
    virtual std::vector<std::string> TakeLines() = 0;
    virtual bool TakeExit(int* code) = 0;
    virtual void Cancel() = 0;  // asks an installation to stop
    virtual void Kill() = 0;    // only for commands that change nothing
    virtual void Detach() = 0;  // the command goes on without the launcher
    virtual unsigned long pid() const { return 0; }  // of the running command
};

enum class Phase {
    kLoading,     // reading the launcher's own state
    kStart,       // nothing chosen: Steam is only asked when the player says so
    kDetecting,   // reading Steam's lists, or the chosen folder's version
    kChoose,      // several copies of the game
    kReady,       // a folder is chosen, nothing is installed for it yet
    kInstalling,  // or updating, or removing the mod
    kInstalled,
    kPlaying,
};

enum class PlayStage {
    kStarting,  // no sign of the engine yet
    kScripts,   // the engine runs, the mod has not spoken yet
    kRunning,
};

enum class Help { kNone, kInstall, kPlay };

struct Candidate {
    std::string path, buildid, version, problem;  // a problem: the copy is not complete
    bool in_use = false;                          // the installation the mod is installed for
};

struct Installed {
    std::string mod, version, buildid;
    bool mod_outdated = false;
};

// What the launcher keeps on this PC; empty while a folder does not exist.
struct Folders {
    std::string mod, saves, logs;
};

struct Progress {
    std::string stage;
    long long done = 0, total = 0, bytes = 0, size = 0;

    float Fraction() const;  // of the current stage; negative while its size is unknown
};

struct Failure {
    std::string kind, message, details;  // the details are for the logs, not for the page
    std::string path{};                  // the executable Windows did not start
    bool all_users = false;              // the administrator setting is also set for every user
};

class Model {
public:
    // `patience`: how long a closing window waits for a cancelled installation to undo its work.
    explicit Model(std::unique_ptr<Backend> backend, std::chrono::milliseconds patience = std::chrono::seconds(15));

    void Begin();   // reads the launcher's state; starts nothing else
    void Update();  // once per frame

    void Locate();
    void Select(size_t candidate);
    void ChooseFolder(const std::string& path);
    void Back();  // drops a new choice or a failure: what was valid before it stays
    void Install();
    void Reinstall();
    void Uninstall();
    void Cancel();
    void DetectSteam();   // looks for the Steam copy; what is on the page stays
    void UseSteam();      // installs the mod for the copy found
    void DeclineSteam();
    void Play();
    void Retry();

    // True when the window may close now. A running game goes on by itself. An installation is asked to stop first; one that needs longer
    // than the patience finishes undoing its work without the window.
    bool RequestClose();
    // Whether the game started (true) or ended (false) since the last call.
    std::optional<bool> TakeGameChange();

    Phase phase() const { return phase_; }
    bool busy() const { return command_ != Command::kNone; }
    bool can_play() const { return phase_ == Phase::kInstalled && !busy() && !failure_ && !steam_offer_; }
    bool can_cancel() const { return (command_ == Command::kInstall || command_ == Command::kUpdate) && !cancelling_; }
    bool cancelling() const { return cancelling_; }
    bool updating() const { return command_ == Command::kUpdate; }
    bool uninstalling() const { return command_ == Command::kUninstall; }
    bool optimizing() const { return optimizing_; }        // the mod is in place, the game prepares its scripts for every later start
    bool scripts_ready() const { return scripts_ready_; }  // for the running start
    // Why the mod is being made again; empty until that is known, and when nothing has to be made.
    const std::string& work_reason() const { return work_reason_; }
    bool game_running() const { return game_started_; }
    const char* operation() const;  // the running command, "none" at rest
    unsigned long helper_pid() const { return busy() ? backend_->pid() : 0; }
    long long game_pid() const { return game_started_ ? game_pid_ : 0; }
    PlayStage play_stage() const { return play_stage_; }
    bool finding_steam() const { return command_ == Command::kFindSteam; }
    bool steam_offer() const { return steam_offer_; }
    bool steam_missing() const { return steam_missing_; }
    bool steam_in_use() const { return installed_ && (steam_ ? steam_->in_use : !installed_->buildid.empty()); }
    const std::optional<Candidate>& steam() const { return steam_; }  // found now or earlier
    bool can_install() const { return chosen_ && !busy(); }
    // Whether another folder, and not another try, is what the failure asks for.
    bool needs_folder() const { return failure_ && ((failed_ == Command::kDetect && !asked_.empty()) || failure_->kind == "missing_game"); }
    Help help() const;
    bool asking_steam() const { return command_ == Command::kDetect && asked_.empty(); }
    bool from_steam() const { return from_steam_; }
    bool listed_from_folder() const { return listed_from_folder_; }
    const std::vector<Candidate>& candidates() const { return candidates_; }
    const std::optional<Candidate>& chosen() const { return chosen_; }
    const std::optional<Installed>& installed() const { return installed_; }
    const std::optional<Failure>& failure() const { return failure_; }
    const Progress& progress() const { return progress_; }
    const std::string& source() const { return source_; }
    const std::string& notice() const { return notice_; }
    const Folders& folders() const { return folders_; }
    const std::string& log() const { return log_; }

private:
    enum class Command { kNone, kStatus, kDetect, kFindSteam, kInstall, kUpdate, kUninstall, kPlay };

    void Run(Command command, std::vector<std::string> arguments);
    void Install(const std::string& path, bool steam = false, bool again = false);
    void StartGame(bool now = false);  // `now`: whatever could still be prepared
    void Handle(const Event& event);
    void Finish(int code);
    void Settle();  // the resting phase that fits what is known
    void Fail(Command command, Failure failure);

    std::unique_ptr<Backend> backend_;
    const std::chrono::milliseconds patience_;
    std::chrono::steady_clock::time_point cancelled_at_;
    long long game_pid_ = 0;
    Phase phase_ = Phase::kLoading;
    Command command_ = Command::kNone, failed_ = Command::kNone;
    std::vector<Candidate> candidates_, found_;
    std::optional<Candidate> chosen_, steam_;
    std::optional<Installed> installed_;
    std::optional<Failure> failure_;
    std::optional<Event> result_;
    std::vector<std::string> output_;  // the last lines that are no events, for a backend that dies
    Progress progress_;
    Folders folders_;
    std::string source_, source_version_, notice_, log_, asked_, target_, work_reason_;
    std::optional<bool> game_change_;
    bool from_steam_ = false, listed_from_folder_ = false, cancelling_ = false, closing_ = false, game_started_ = false, play_next_ = false, repaired_ = false;
    bool target_steam_ = false, target_again_ = false, steam_offer_ = false, steam_missing_ = false;
    bool optimizing_ = false, scripts_ready_ = false;
    PlayStage play_stage_ = PlayStage::kStarting;
};

std::string GameVersion(const std::string& label);  // "Version 1.0.0.4" without the word the page already says
// The text without its middle when it is wider than `width`, as `measure` tells.
std::string Shortened(const std::string& text, float width, const std::function<float(const std::string&)>& measure);
std::string FormatSize(long long bytes);           // "48.2 GB"
std::string FormatCount(long long value);          // "5,617"
std::string ProgressText(const Progress& progress);  // "120 of 289     41%"

}  // namespace ito
