#include "bug_report.h"

#include <algorithm>
#include <cstdio>
#include <iterator>

#include "updater/update_paths.h"

namespace ito {
namespace {

constexpr auto kCheckAgain = std::chrono::minutes(2);  // opening the page asks the service at most this often
constexpr const char* kNoAnswer = "The launcher's helper stopped without an answer. Try again.";

bool Lead(char byte) { return (static_cast<unsigned char>(byte) & 0xC0) != 0x80; }

std::string_view Trimmed(std::string_view text) {
    constexpr std::string_view kSpace = " \t\r\n";
    const size_t first = text.find_first_not_of(kSpace);
    return first == std::string_view::npos ? std::string_view() : text.substr(first, text.find_last_not_of(kSpace) - first + 1);
}

SentReport ReadSent(const Event& event) {
    SentReport report;
    const std::pair<const char*, std::string*> texts[] = {
        {"ticket", &report.ticket}, {"submitted", &report.submitted}, {"updated", &report.updated}, {"description", &report.description}, {"log", &report.log},
        {"mod", &report.mod}, {"game", &report.game}, {"f5", &report.f5}, {"status", &report.status}, {"status_text", &report.status_text}, {"fixed", &report.fixed},
        {"message", &report.message}, {"feedback", &report.feedback}};
    for (const auto& [name, text] : texts) *text = event.Text(name);
    report.unseen = event.Number("unseen") == 1;
    report.new_message = event.Number("new_message") == 1;
    report.unavailable = event.Number("unavailable") == 1;
    report.dump = event.Number("dump") == 1;
    return report;
}

}  // namespace

size_t Characters(std::string_view text) { return static_cast<size_t>(std::count_if(text.begin(), text.end(), Lead)); }

size_t BytesOf(std::string_view text, size_t characters) {
    for (size_t i = 0; i < text.size(); ++i) {
        if (Lead(text[i]) && characters-- == 0) return i;
    }
    return text.size();
}

BugReport::~BugReport() {
    if (!job_) return;
    // A report on its way arrives without the window; the next launcher finds it in My reports.
    if (Running(Command::kSend) || Running(Command::kDump)) backend_->Detach();
    else backend_->Kill();
}

void BugReport::Open() {
    open_ = true;
    Queue({Command::kSources, {"report-sources"}});
    const auto now = std::chrono::steady_clock::now();
    if (!checked_ || now - *checked_ > kCheckAgain) Refresh();
}

void BugReport::LogsChanged() {
    if (open_) Queue({Command::kSources, {"report-sources"}});
}

std::string BugReport::log_path() const { return log() ? trg::update::Utf8Path(root_ / L"logs" / trg::update::PathFromUtf8(log()->name)) : std::string(); }

std::vector<GameplayReport> BugReport::gameplays() const {
    std::vector<GameplayReport> found;
    if (log()) std::copy_if(gameplays_.begin(), gameplays_.end(), std::back_inserter(found), [&](const GameplayReport& report) { return report.session == log()->name; });
    return found;
}

void BugReport::ChooseLog(size_t index) {
    if (locked() || index >= logs_.size()) return;
    chosen_ = true;
    if (index == selected_) return;
    selected_ = index;
    attach_ = false;
    const std::vector<GameplayReport> own = gameplays();
    gameplay_ = own.empty() ? "" : own.front().id;
}

void BugReport::ChooseGameplay(int index) {
    if (locked()) return;
    chosen_ = true;
    const std::vector<GameplayReport> own = gameplays();
    gameplay_ = index >= 0 && index < static_cast<int>(own.size()) ? own[static_cast<size_t>(index)].id : "";
}

BugReport::Inputs BugReport::Current() const { return {description, log() ? log()->name : "", gameplay_, attach_}; }

bool BugReport::Accept() {
    problem_.clear();
    too_short_ = Characters(Trimmed(description)) < kShortestDescription;
    if (too_short_) spot_ = Spot::kDescription;
    else if (logs_.empty()) spot_ = Spot::kLogs;
    return !too_short_ && !logs_.empty();
}

void BugReport::Prepare() {
    preparing_ = Current();
    std::vector<std::string> arguments{"report-prepare", "--source=" + preparing_.log, "--text=" + preparing_.description};
    if (!preparing_.gameplay.empty()) arguments.push_back("--f5=" + preparing_.gameplay);
    if (preparing_.dump) arguments.push_back("--dump");
    // Only the description or the attachment changed: the log stays as it was read.
    if (prepared_ && prepared_->inputs.log == preparing_.log && prepared_->inputs.gameplay == preparing_.gameplay) arguments.push_back("--keep=" + prepared_->digest);
    Hurry({Command::kPrepare, std::move(arguments)});
}

void BugReport::TogglePreview() {
    if (locked()) return;
    if (preview()) {
        preview_open_ = false;
        return;
    }
    if (!Accept()) return;
    if (stage_ == Stage::kFailed) stage_ = Stage::kNone;
    preview_open_ = true;
    if (Prepared()) return;
    previewing_ = true;
    Prepare();
}

void BugReport::Send() {
    if (locked() || !Accept()) return;
    note_.clear();
    dump_problem_.clear();
    ticket_.clear();
    upload_ = 0.0f;
    stage_ = Stage::kPreparing;
    spot_ = Spot::kResult;
    if (Prepared()) SendPrepared();
    else Prepare();
}

void BugReport::SendPrepared() {
    stage_ = Stage::kSending;
    Hurry({Command::kSend, {"report-send", "--digest=" + prepared_->digest}});
}

void BugReport::CancelSending() {
    if (!sending() || stage_ == Stage::kCancelling) return;
    if (job_ && job_->command == Command::kSend) {
        stage_ = Stage::kCancelling;
        backend_->Cancel();
        return;
    }
    // Nothing has left this PC yet.
    if (job_ && job_->command == Command::kPrepare) {
        backend_->Kill();
        job_.reset();
    }
    std::erase_if(queue_, [](const Job& job) { return job.command == Command::kPrepare || job.command == Command::kSend; });
    stage_ = Stage::kNone;
}

void BugReport::RetryDump(const std::string& ticket) {
    if (locked() || uploading(ticket)) return;
    dump_problem_.clear();
    Hurry({Command::kDump, {"report-dump", "--ticket=" + ticket}, ticket});
}

void BugReport::StartOver() {
    if (!sending()) stage_ = Stage::kNone;
    spot_ = Spot::kDescription;
}

void BugReport::Refresh() { Queue({Command::kRefresh, {"report-refresh"}}); }

bool BugReport::has_news() const {
    return std::any_of(sent_.begin(), sent_.end(), [](const SentReport& report) { return report.unseen || report.new_message; });
}

bool BugReport::has_reply() const {
    return std::any_of(sent_.begin(), sent_.end(), [](const SentReport& report) { return report.new_message; });
}

void BugReport::ShowNews() {
    for (const SentReport& report : sent_) {
        if (!report.unseen && !report.new_message) continue;
        const std::string ticket = report.ticket;
        if (details_ == ticket) details_.clear();
        ToggleDetails(ticket);
        return;
    }
}

void BugReport::ToggleDetails(const std::string& ticket) {
    const bool close = details_ == ticket;
    details_ = close ? "" : ticket;
    fresh_reply_.clear();
    answer_problem_.clear();
    content_.clear();
    content_problem_.clear();
    if (close) return;
    spot_ = Spot::kDetails;
    for (SentReport& report : sent_) {
        if (report.ticket != ticket || (!report.unseen && !report.new_message)) continue;
        if (report.new_message) fresh_reply_ = ticket;
        report.unseen = report.new_message = false;
        Queue({Command::kSeen, {"report-seen", "--ticket=" + ticket}, ticket});
    }
}

void BugReport::Answer(const std::string& ticket, bool fixed) {
    answer_problem_.clear();
    Queue({Command::kFeedback, {"report-feedback", "--ticket=" + ticket, fixed ? "--answer=fixed" : "--answer=not_fixed"}, ticket});
}

void BugReport::ToggleContent(const std::string& ticket) {
    content_problem_.clear();
    if (!content_.empty()) content_.clear();
    else Queue({Command::kRead, {"report-read", "--ticket=" + ticket}, ticket});
}

void BugReport::Forget(const std::string& ticket) { Queue({Command::kForget, {"report-forget", "--ticket=" + ticket}, ticket}); }

bool BugReport::Running(Command command, std::string_view ticket) const {
    const auto same = [&](const Job& job) { return job.command == command && (ticket.empty() || job.ticket == ticket); };
    return (job_ && same(*job_)) || std::any_of(queue_.begin(), queue_.end(), same);
}

void BugReport::Start(Job job) {
    job_ = std::move(job);
    received_ = {};
    std::string ignored;
    if (!backend_->Start(job_->arguments, &ignored)) Finish(false);
}

void BugReport::Queue(Job job) {
    if (std::any_of(queue_.begin(), queue_.end(), [&](const Job& other) { return other.command == job.command && other.ticket == job.ticket; })) return;
    queue_.push_back(std::move(job));
}

void BugReport::Hurry(Job job) {
    if (job_ && (job_->command == Command::kSources || job_->command == Command::kRefresh || job_->command == Command::kRead)) {
        backend_->Kill();
        queue_.push_front(std::move(*job_));
        job_.reset();
    }
    queue_.push_front(std::move(job));
}

void BugReport::Update() {
    if (preview_open_ && !previewing_ && !Prepared()) preview_open_ = false;
    if (too_short_ && Characters(Trimmed(description)) >= kShortestDescription) too_short_ = false;
    if (!job_ && !queue_.empty()) {
        Job next = std::move(queue_.front());
        queue_.pop_front();
        Start(std::move(next));
    }
    if (!job_) return;
    for (const std::string& line : backend_->TakeLines()) {
        if (const std::optional<Event> event = ParseEvent(line)) Take(*event);
    }
    int code = 0;
    if (backend_->TakeExit(&code)) Finish(code == 0 && received_.result && received_.result->Number("ok") == 1);
}

void BugReport::Take(const Event& event) {
    if (event.name == "log") {
        received_.logs.push_back({event.Text("name"), event.Text("written"), event.Text("size"), event.Text("marker"), event.Text("dump"), event.Text("dump_size"),
                                  event.Number("game") == 1, event.Number("crash") == 1});
    } else if (event.name == "f5") {
        received_.gameplays.push_back({event.Text("id"), event.Text("session"), event.Text("written"), event.Text("chapter"), event.Text("checkpoint")});
    } else if (event.name == "sent") {
        received_.sent.push_back(ReadSent(event));
    } else if (event.name == "sending") {
        if (event.Text("phase") != "dump") return;
        if (stage_ == Stage::kSending) stage_ = Stage::kUploading;
        if (const long long total = event.Number("total"); total > 0) upload_ = static_cast<float>(event.Number("done")) / static_cast<float>(total);
    } else if (event.name == "filed") {
        received_.filed = event.Text("ticket");
    } else if (event.name == "note") {
        received_.note = event.Text("text");
    } else {
        const std::pair<const char*, std::optional<Event>*> single[] = {
            {"result", &received_.result}, {"draft", &received_.draft}, {"prepared", &received_.prepared}, {"content", &received_.content}, {"dump", &received_.dump}};
        for (const auto& [name, kept] : single) {
            if (event.name == name) *kept = event;
        }
    }
}

std::string BugReport::Reason() const {
    const std::string message = received_.result ? received_.result->Text("message") : std::string();
    return message.empty() ? kNoAnswer : message;
}

void BugReport::Finish(bool ok) {
    const Job job = *std::exchange(job_, std::nullopt);
    const std::string kind = received_.result ? received_.result->Text("kind") : std::string();
    const bool mine = details_ == job.ticket;
    // Every successful command but these two ends with the whole list of reports sent.
    if (ok && job.command != Command::kPrepare && job.command != Command::kRead) sent_ = received_.sent;
    switch (job.command) {
        case Command::kSources:
            TakeSources(ok);
            break;
        case Command::kRefresh:
            check_failed_ = !ok;
            if (ok) checked_ = std::chrono::steady_clock::now();
            else if (!received_.filed.empty()) LogsChanged();
            break;
        case Command::kPrepare: {
            const bool preview = std::exchange(previewing_, false);
            if (ok && received_.prepared) {
                prepared_ = Preparation{std::move(preparing_), received_.prepared->Text("digest"), received_.prepared->Text("text"), received_.prepared->Number("clipped") == 1};
                if (!preview) SendPrepared();
                break;
            }
            problem_ = Reason();
            preview_open_ = false;
            if (!preview) {
                stage_ = Stage::kFailed;
                spot_ = Spot::kResult;
            }
            LogsChanged();
            break;
        }
        case Command::kSend:
            TakeSending(ok);
            break;
        case Command::kDump:
            dump_problem_ = !ok ? Reason() : received_.dump && received_.dump->Number("ok") != 1 ? received_.dump->Text("message") : "";
            break;
        case Command::kFeedback:
            if (!ok && mine) answer_problem_ = Reason();
            if (kind == "stale_request" || kind == "already_answered") Refresh();
            break;
        case Command::kRead:
            if (!mine) break;
            if (ok && received_.content) content_ = received_.content->Text("text");
            else content_problem_ = Reason();
            break;
        case Command::kForget:
            if (ok && mine) details_.clear();
            break;
        case Command::kSeen:
            break;
    }
}

void BugReport::TakeSources(bool ok) {
    listed_ = true;
    list_problem_ = ok ? "" : "The logs could not be listed.";
    if (!ok) return;
    const std::optional<GameLog> before = log() ? std::optional(*log()) : std::nullopt;
    logs_ = std::move(received_.logs);
    gameplays_ = std::move(received_.gameplays);
    const auto find = [&](const std::string& name) {
        return static_cast<size_t>(std::find_if(logs_.begin(), logs_.end(), [&](const GameLog& entry) { return entry.name == name; }) - logs_.begin());
    };
    const size_t same = before ? find(before->name) : logs_.size();
    if (same < logs_.size() && (chosen_ || locked() || prepared_)) {
        selected_ = same;
        // The log went on since it was read. A new preview shows it as it is now.
        if (logs_[same].size != before->size && !locked()) prepared_.reset();
        if (logs_[same].dump.empty()) attach_ = false;
        const std::vector<GameplayReport> own = gameplays();
        if (std::none_of(own.begin(), own.end(), [&](const GameplayReport& report) { return report.id == gameplay_; })) gameplay_.clear();
    } else {
        SelectNewest();
    }
    if (std::exchange(restored_, true) || !received_.draft || *description) return;
    // What an earlier launcher could not send.
    const Event& draft = *received_.draft;
    const std::string text = draft.Text("description");
    std::snprintf(description, sizeof description, "%s", text.substr(0, BytesOf(text, kLongestDescription)).c_str());
    if (const size_t index = find(draft.Text("log")); index < logs_.size()) {
        selected_ = index;
        chosen_ = true;
        const std::vector<GameplayReport> own = gameplays();
        gameplay_ = std::any_of(own.begin(), own.end(), [&](const GameplayReport& report) { return report.id == draft.Text("f5"); }) ? draft.Text("f5") : "";
    }
}

void BugReport::SelectNewest() {
    selected_ = 0;
    chosen_ = attach_ = false;
    const std::vector<GameplayReport> own = gameplays();
    gameplay_ = own.empty() ? "" : own.front().id;
}

void BugReport::TakeSending(bool ok) {
    spot_ = Spot::kResult;
    if (received_.filed.empty()) {
        stage_ = Stage::kFailed;
        problem_ = ok ? kNoAnswer : Reason();
        // The draft is not there any more, so the next try makes another one.
        if (received_.result && received_.result->Text("kind") == "report") prepared_.reset();
        return;
    }
    stage_ = Stage::kSent;
    ticket_ = received_.filed;
    note_ = received_.note;
    if (!ok) dump_problem_ = Reason();
    else if (received_.dump && received_.dump->Number("ok") != 1) dump_problem_ = received_.dump->Text("message");
    description[0] = '\0';
    prepared_.reset();
    preview_open_ = attach_ = chosen_ = false;
    LogsChanged();
}

}  // namespace ito
