// The Bug Report page's work, without drawing. The backend lists the logs, makes a report, sends it and follows the reports sent. A report is
// sent exactly as it was prepared, named by its digest.
#pragma once

#include <chrono>
#include <deque>
#include <filesystem>
#include <memory>
#include <optional>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

#include "model.h"

namespace ito {

// In characters. The same limits as tools/bug_report.py.
inline constexpr size_t kShortestDescription = 10, kLongestDescription = 500;

struct GameLog {
    std::string name, written, size, marker;
    std::string dump, dump_size;  // the crash report that can go with it
    bool game = false, crash = false;
};

// Made with F5 in the game.
struct GameplayReport {
    std::string id, session, written, chapter, checkpoint;
};

struct SentReport {
    std::string ticket, submitted, updated, description, log, mod, game, f5, status, status_text, fixed, message, feedback;
    bool unseen = false, new_message = false, unavailable = false;
    bool dump = false;  // its crash report still waits to be sent
};

size_t Characters(std::string_view text);
size_t BytesOf(std::string_view text, size_t characters);  // of the first `characters`

class BugReport {
public:
    enum class Stage { kNone, kPreparing, kSending, kUploading, kCancelling, kSent, kFailed };
    enum class Spot { kNone, kDescription, kLogs, kResult, kDetails };  // what the page has to bring into view

    BugReport(std::unique_ptr<Backend> backend, std::filesystem::path root) : backend_(std::move(backend)), root_(std::move(root)) {}
    ~BugReport();

    void Open();         // the page is shown
    void Leave() { open_ = false; }
    void LogsChanged();  // a game started or ended, or something failed
    void Update();       // once per frame

    void ChooseLog(size_t index);
    void ChooseGameplay(int index);  // of gameplays(); -1: none
    void AttachDump(bool attach) { attach_ = attach, chosen_ = true; }
    void TogglePreview();
    void Send();
    void CancelSending();
    void RetryDump(const std::string& ticket);
    void StartOver();  // a new report about a problem that was not fixed

    void Refresh();
    void ShowNews();
    void ToggleDetails(const std::string& ticket);
    void Answer(const std::string& ticket, bool fixed);
    void ToggleContent(const std::string& ticket);  // what was sent
    void Forget(const std::string& ticket);

    bool busy() const { return job_ || !queue_.empty(); }
    bool loading() const { return !listed_; }
    bool locked() const { return previewing_ || sending(); }  // the form waits
    bool sending() const { return stage_ == Stage::kPreparing || stage_ == Stage::kSending || stage_ == Stage::kUploading || stage_ == Stage::kCancelling; }
    bool previewing() const { return previewing_; }
    bool TakeSpot(Spot spot) { return spot_ == spot && std::exchange(spot_, Spot::kNone) == spot; }

    const std::vector<GameLog>& logs() const { return logs_; }
    const GameLog* log() const { return logs_.empty() ? nullptr : &logs_[selected_]; }
    std::string log_path() const;
    std::vector<GameplayReport> gameplays() const;  // of the chosen log
    const std::string& gameplay() const { return gameplay_; }
    bool attached() const { return attach_; }
    const std::string* preview() const { return preview_open_ && Prepared() ? &prepared_->text : nullptr; }
    bool preview_clipped() const { return prepared_ && prepared_->clipped; }
    bool too_short() const { return too_short_; }
    const std::string& list_problem() const { return list_problem_; }
    const std::string& problem() const { return problem_; }  // of the preview or of sending
    const std::string& note() const { return note_; }
    const std::string& dump_problem() const { return dump_problem_; }
    Stage stage() const { return stage_; }
    float upload() const { return upload_; }
    const std::string& ticket() const { return ticket_; }

    const std::vector<SentReport>& sent() const { return sent_; }
    bool checking() const { return Running(Command::kRefresh); }
    bool check_failed() const { return check_failed_; }
    bool has_news() const;
    bool has_reply() const;
    const std::string& details() const { return details_; }        // the report that is open
    const std::string& fresh_reply() const { return fresh_reply_; }  // its message was new when it was opened
    bool answering() const { return Running(Command::kFeedback); }
    const std::string& answer_problem() const { return answer_problem_; }
    bool reading() const { return Running(Command::kRead); }
    const std::string& content() const { return content_; }
    const std::string& content_problem() const { return content_problem_; }
    bool uploading(const std::string& ticket) const { return Running(Command::kDump, ticket); }

    char description[kLongestDescription * 4 + 1] = "";

private:
    enum class Command { kSources, kRefresh, kPrepare, kSend, kDump, kSeen, kForget, kFeedback, kRead };
    struct Job {
        Command command;
        std::vector<std::string> arguments;
        std::string ticket{};
    };
    struct Inputs {
        std::string description, log, gameplay;
        bool dump = false;

        bool operator==(const Inputs&) const = default;
    };
    struct Preparation {
        Inputs inputs;
        std::string digest, text;
        bool clipped = false;
    };
    struct Received {
        std::optional<Event> result, draft, prepared, content, dump;
        std::vector<GameLog> logs;
        std::vector<GameplayReport> gameplays;
        std::vector<SentReport> sent;
        std::string filed, note;
    };

    Inputs Current() const;
    bool Prepared() const { return prepared_ && prepared_->inputs == Current(); }
    bool Accept();  // what the player gave is enough for a report
    bool Running(Command command, std::string_view ticket = {}) const;
    void Prepare();
    void SendPrepared();
    void Start(Job job);
    void Queue(Job job);
    void Hurry(Job job);  // before anything that waits; a check in the background is stopped and done again later
    void Take(const Event& event);
    void Finish(bool ok);
    void TakeSources(bool ok);
    void TakeSending(bool ok);
    void SelectNewest();
    std::string Reason() const;

    std::unique_ptr<Backend> backend_;
    std::filesystem::path root_;
    std::optional<Job> job_;
    std::deque<Job> queue_;
    Received received_;

    std::vector<GameLog> logs_;
    std::vector<GameplayReport> gameplays_;
    size_t selected_ = 0;
    std::string gameplay_, list_problem_;
    bool open_ = false, listed_ = false, chosen_ = false, attach_ = false, restored_ = false;

    std::optional<Preparation> prepared_;
    Inputs preparing_;
    Stage stage_ = Stage::kNone;
    Spot spot_ = Spot::kNone;
    std::string problem_, note_, dump_problem_, ticket_;
    float upload_ = 0.0f;
    bool previewing_ = false, preview_open_ = false, too_short_ = false;

    std::vector<SentReport> sent_;
    std::optional<std::chrono::steady_clock::time_point> checked_;
    std::string details_, fresh_reply_, answer_problem_, content_, content_problem_;
    bool check_failed_ = false;
};

}  // namespace ito
