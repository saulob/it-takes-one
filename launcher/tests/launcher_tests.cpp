// Headless: the protocol, child processes, the state machine, and the page drawn without a window (SDL's dummy video
// driver and software renderer). The backend is a scripted stand-in or this program itself; no game is started.
#include "support/platform.h"

#ifdef _WIN32
#include <shellapi.h>
#else
#include <spawn.h>
#endif

#include <SDL3/SDL.h>
#include <imgui_internal.h>

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <deque>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iostream>
#include <map>
#include <memory>
#include <set>
#include <string>
#include <thread>
#include <vector>

#include <trg/launcher.h>
#include <trg/platform.h>

#include "app.h"
#include "art.h"
#include "graphics.h"
#include "handover.h"
#include "header_art.h"
#include "info.h"
#include "pacing.h"
#include "page.h"
#include "placement.h"
#include "process.h"
#include "protocol.h"
#include "python_backend.h"
#include "window_log.h"
#include "updater/update_ui.h"

namespace ito {
extern const uint8_t kHeaderArtPng[];
extern const size_t kHeaderArtPngSize;
}  // namespace ito

namespace {

int failures = 0;
bool verbose = false;
std::string context;  // the case a loop is on: page, window size and scale

// tools\_test_report.ps1 reads this line: the case goes in brackets at the end.
void Fail(const char* file, int line, const std::string& what) {
    ++failures;
    std::printf("  FAILED %s:%d: %s%s\n", file, line, what.c_str(), context.empty() ? "" : (" [" + context + "]").c_str());
}

struct Case {
    explicit Case(std::string name) { context = std::move(name); }
    ~Case() { context.clear(); }
};

#define CHECK(condition)                                               \
    do {                                                               \
        if (!(condition)) Fail(__FILE_NAME__, __LINE__, #condition);   \
    } while (false)

using ito::Phase;
using Lines = std::vector<std::string>;

using platform::Self;

#ifdef _WIN32
constexpr const char *kInterpreter = "python.exe", *kFirstRenderer = "direct3d11", *kModFolder = "D:\\Games\\It Takes One";
#else
constexpr const char *kInterpreter = "python3", *kFirstRenderer = "opengl", *kModFolder = "/home/player/It Takes One";
#endif

std::vector<ito::Argument> Arguments(std::initializer_list<std::string_view> texts) {
    std::vector<ito::Argument> made;
    for (const std::string_view text : texts) made.push_back(ito::ArgumentOf(text));
    return made;
}

// What each command answers, in order; the test ends a command itself when `hold` is set.
struct Script {
    struct Answer {
        Lines lines;
        int code = 0;
        bool hold = false;
    };
    std::deque<Answer> answers;
    std::vector<Lines> commands;
    int cancelled = 0, killed = 0, detached = 0;
    std::string start_error;
    bool deaf = false;  // goes on after a cancel
};

class ScriptedBackend : public ito::Backend {
public:
    explicit ScriptedBackend(Script& script) : script_(script) {}

    bool Start(const std::vector<std::string>& arguments, std::string* error) override {
        script_.commands.push_back(arguments);
        if (!script_.start_error.empty()) {
            *error = script_.start_error;
            return false;
        }
        current_ = script_.answers.empty() ? Script::Answer{{"@ito\tresult\tok=1"}, 0, false} : script_.answers.front();
        if (!script_.answers.empty()) script_.answers.pop_front();
        return true;
    }
    Lines TakeLines() override { return std::exchange(current_.lines, {}); }
    bool TakeExit(int* code) override {
        if (current_.hold) return false;
        *code = current_.code;
        return true;
    }
    void Cancel() override {
        ++script_.cancelled;
        if (script_.deaf) return;
        current_ = {{"@ito\tresult\tok=0\tkind=cancelled\tmessage=Installation cancelled."}, 4, false};
    }
    void Kill() override { ++script_.killed; }
    void Detach() override { ++script_.detached; }
    unsigned long pid() const override { return 4321; }
    void End(Lines lines, int code) { current_ = {std::move(lines), code, false}; }
    void Say(Lines lines) { current_.lines = std::move(lines); }

private:
    Script& script_;
    Script::Answer current_;
};

// The windows of a game that is never started.
struct Screens {
    std::vector<ito::GameWindow> windows{{1, "UnrealWindow", 1280, 720}};
    ito::InFront front = ito::InFront::kLauncher;
    std::vector<std::uintptr_t> brought;
    int allowed = 0;
    bool refuses = false;
};

class ScriptedDesktop : public ito::Desktop {
public:
    explicit ScriptedDesktop(Screens& screens) : screens_(screens) {}
    std::vector<ito::GameWindow> Windows(unsigned long) override { return screens_.windows; }
    ito::InFront Front(unsigned long) override { return screens_.front; }
    void LetComeForward(unsigned long) override { ++screens_.allowed; }
    bool BringForward(const ito::GameWindow& window) override {
        screens_.brought.push_back(window.handle);
        return !screens_.refuses;
    }

private:
    Screens& screens_;
};

const std::string kOk = "@ito\tresult\tok=1";
const std::string kGame = "D:\\Steam\\steamapps\\common\\ItTakesTwo";
const std::string kCandidate = "@ito\tcandidate\tpath=" + kGame + "\tbuildid=26237470\tversion=Steam build 26237470\tproblem=";
const std::string kOther = "@ito\tcandidate\tpath=D:\\Steam Library\\steamapps\\common\\ItTakesTwo\tbuildid=24799639\tversion=Steam build 24799639\tproblem=";
const std::string kBroken = "@ito\tcandidate\tpath=F:\\S\\steamapps\\common\\ItTakesTwo\tbuildid=1\tversion=Steam build 1\tproblem=Required game files are missing.";
const std::string kFolder = "@ito\tcandidate\tpath=D:\\Games\\ItTakesTwo\tbuildid=\tversion=Version 1.0.0.4\tproblem=";
const std::string kOlder = "@ito\tcandidate\tpath=D:\\Games\\Copy B\tbuildid=\tversion=Version of 2021-02-19\tproblem=";
const std::string kSource = "@ito\tsource\tpath=" + kGame + "\tbusy=0\trunning=0";
const std::string kUnprepared = "@ito\tresult\tok=0\tkind=unprepared\tmessage=The game has to be prepared first.";
const std::string kNoSource = "@ito\tsource\tpath=\tbusy=0\trunning=0";
const std::string kInstalledLine = "@ito\tinstalled\tmod=0.1.0\tversion=Steam build 26237470\tbuildid=26237470\tmod_outdated=0";
const std::string kOlderInstalled = "@ito\tinstalled\tmod=0.1.0\tversion=Version 1.0.0.4\tbuildid=\tmod_outdated=0";
const std::string kOutdatedLine = "@ito\tinstalled\tmod=0.1.0\tversion=Steam build 26237470\tbuildid=26237470\tmod_outdated=1";
const std::string kIncompatible = "@ito\tresult\tok=0\tkind=unknown\tmessage=Could not install the mod. A.as and 1 more changed in this version of the game.\t"
                                  "details=patch does not fit: a.as%0Apatch does not fit: b.as";
const std::string kNotGame = "@ito\tresult\tok=0\tkind=not_game\tmessage=Game executable not found.";
const std::string kFolders = "@ito\tfolders\tmod=C:\\Games\\It Takes One\\user\\AppData\\Local\\ItTakesTwo\\Saved\\Paks\tsaves=C:\\Games\\It Takes One\\user\\AppData\\Local\\ItTakesTwo\tlogs=C:\\Games\\It Takes One\\logs";
const std::string kRemoved = "@ito\tfolders\tmod=\tsaves=\tlogs=C:\\Games\\It Takes One\\logs";
const std::string kManual = "D:\\Games\\ItTakesTwo";
const std::string kManualExe = kManual + "\\Nuts\\Binaries\\Win64\\ItTakesTwo.exe";
const std::string kManualSource = "@ito\tsource\tpath=" + kManual + "\tbusy=0\trunning=0";
const std::string kSteamCopy = kCandidate + "\tin_use=0";
const std::string kKnownSteam = "@ito\tsteam\tpath=" + kGame + "\tbuildid=26237470\tin_use=0";
const std::string kSteamInUse = "@ito\tsteam\tpath=" + kGame + "\tbuildid=26237470\tin_use=1";
const std::string kAdminSetting = "@ito\tresult\tok=0\tkind=admin_setting\tmessage=Administrator permission required. This game is configured to run as administrator. "
                                  "To keep your mod saves separate, disable this setting.\tpath=" + kManualExe;

struct Fixture {
    Script script;
    ScriptedBackend* backend;
    ito::Model model;

    explicit Fixture(std::deque<Script::Answer> answers) : script{std::move(answers), {}, 0, 0, 0, {}}, backend(new ScriptedBackend(script)), model(std::unique_ptr<ito::Backend>(backend)) {}
    void Settle() {
        for (int i = 0; i < 10; ++i) model.Update();
    }
    void Open() {
        model.Begin();
        Settle();
    }
    void Answer(Lines lines, int code = 0, bool hold = false) { script.answers.push_back({std::move(lines), code, hold}); }
    std::string Command(size_t index) const { return index < script.commands.size() ? script.commands[index][0] : std::string(); }
};

void ProtocolTest() {
    const auto event = ito::ParseEvent("@ito\tversion\tpath=C:\\Jogos \xC3\xA7\\50%25\tdetails=a%0Ab%09c%0D\tempty=\tnumber=48306095150\todd\tx=a=b\r\n");
    CHECK(event && event->name == "version");
    CHECK(event->Text("path") == "C:\\Jogos \xC3\xA7\\50%");
    CHECK(event->Text("details") == "a\nb\tc\r");
    CHECK(event->Text("empty").empty() && event->Text("missing").empty());
    CHECK(event->Number("number") == 48306095150LL && event->Number("path") == 0 && event->Number("missing") == 0);
    CHECK(event->Text("x") == "a=b");
    for (const char* line : {"", "@ito", "@ito\t", "building E:\\x", " @ito\tresult\tok=1", "@itox\tresult"}) CHECK(!ito::ParseEvent(line));
    CHECK(ito::Unescape("%2") == "%2" && ito::Unescape("%") == "%" && ito::Unescape("%41") == "%41" && ito::Unescape("%250A") == "%0A");
}

void FormatTest() {
    CHECK(ito::FormatCount(0) == "0" && ito::FormatCount(999) == "999" && ito::FormatCount(5617) == "5,617" && ito::FormatCount(1234567) == "1,234,567");
    CHECK(ito::FormatSize(48306095150LL) == "45.0 GB" && ito::FormatSize(512LL << 20) == "512 MB" && ito::FormatSize(5512882) == "5.3 MB" && ito::FormatSize(-1) == "0.0 MB");
    ito::Progress progress{"Writing the mod files", 1234, 5617, 1LL << 20, 4LL << 20};
    CHECK(ito::ProgressText(progress) == "1.0 MB of 4.0 MB     25%");
    progress.size = 0;
    CHECK(ito::ProgressText(progress) == "1,234 of 5,617     21%");
    progress.total = 0;
    CHECK(progress.Fraction() < 0 && ito::ProgressText(progress) == "1,234");
    CHECK((ito::Progress{"x", 9, 3, 0, 0}.Fraction() == 1.0f));
    CHECK(ito::GameVersion("Version 1.0.0.1 (March 2021)") == "1.0.0.1 (March 2021)" && ito::GameVersion("Steam build 26237470") == "Steam build 26237470");
    CHECK(ito::GameVersion("Version of 2021-02-19") == "Version of 2021-02-19" && ito::GameVersion("Version ").size() == 8);
}

void PlacementTest() {
    using ito::Rect;
    const Rect areas[] = {{0, 0, 2560, 1400}, {2560, 0, 4480, 1040}};
    CHECK(ito::PlacementIsVisible({{100, 100, 1180, 780}, false}, areas));
    CHECK(ito::PlacementIsVisible({{4300, 900, 5380, 1580}, false}, areas));
    CHECK(!ito::PlacementIsVisible({{6000, 100, 7080, 780}, false}, areas));
    CHECK(!ito::PlacementIsVisible({}, areas));
    CHECK((ito::DefaultPlacement(areas[0], 1080, 680) == Rect{740, 360, 1820, 1040}));
    CHECK((ito::DefaultPlacement({0, 0, 800, 560}, 1080, 680) == Rect{0, 0, 800, 560}));
    trg::MemorySettings settings;
    const ito::WindowPlacement placement{{-1500, 20, -420, 700}, true};
    ito::WritePlacement(settings, placement);
    CHECK(ito::ReadPlacement(settings) == placement);
    ito::WindowPlacement seen{{10, 10, 1090, 690}, false};
    ito::ObservePlacement(seen, {{0, 0, 2560, 1400}, true, false});
    CHECK(seen.maximized && seen.normal.right == 1090);
    ito::ObservePlacement(seen, {{-32000, -32000, -31000, -31000}, false, true});
    CHECK(seen.maximized && seen.normal.left == 10);
    // The size the launcher used to open with was nobody's choice; every other one stays.
    CHECK(ito::IsFormerDefault({{10, 10, 830, 500}, false}) && ito::IsFormerDefault({{0, 0, 1230, 735}, false}) && ito::IsFormerDefault({{0, 0, 1845, 1102}, false}));
    CHECK(!ito::IsFormerDefault({{0, 0, 1230, 735}, true}) && !ito::IsFormerDefault({{268, 98, 1618, 948}, false}) && !ito::IsFormerDefault({{0, 0, 821, 490}, false}));
}

void PacerTest() {
    using P = ito::FramePacer;
    // Frames drawn in ten seconds without input.
    const auto frames = [](bool running, bool minimized, bool woken) {
        P pacer;
        uint64_t now = 5 * P::kMs;
        int count = 0;
        if (woken) pacer.Wake(now);
        for (const uint64_t end = now + 10'000 * P::kMs; now < end;) {
            const uint64_t wait = pacer.Wait(now, running, minimized);
            if (wait) now += wait;
            else pacer.Drawn(now), ++count;
        }
        return count;
    };
    CHECK(frames(false, false, false) == 20 && frames(true, false, false) >= 299 && frames(true, false, false) <= 301);
    CHECK(frames(false, true, false) == 10 && frames(false, true, true) == 10 && frames(true, true, false) == 40);
    const int woken = frames(false, false, true);
    CHECK(woken >= 45 && woken <= 52);

    // Never above 60 frames a second, however many events come.
    P pacer;
    int drawn = 0;
    for (uint64_t now = 0; now < 1'000 * P::kMs; now += P::kMs / 4) {
        pacer.Wake(now);
        if (pacer.Wait(now, true, false) == 0) pacer.Drawn(now), ++drawn;
    }
    CHECK(drawn >= 55 && drawn <= 61);
    // Input at rest is answered at once.
    P idle;
    idle.Drawn(0);
    CHECK(idle.Wait(100 * P::kMs, false, false) == 400 * P::kMs);
    idle.Wake(100 * P::kMs);
    CHECK(idle.Wait(100 * P::kMs, false, false) == 0);

    const auto wakes = [](Uint32 type, Sint16 axis = 0) {
        SDL_Event event{};
        event.type = type;
        if (type == SDL_EVENT_GAMEPAD_AXIS_MOTION) event.gaxis.value = axis;
        return ito::WakesWindow(event);
    };
    CHECK(wakes(SDL_EVENT_MOUSE_MOTION) && wakes(SDL_EVENT_KEY_DOWN) && wakes(SDL_EVENT_WINDOW_RESTORED) && wakes(SDL_EVENT_GAMEPAD_BUTTON_DOWN) && wakes(SDL_EVENT_USER));
    CHECK(wakes(SDL_EVENT_GAMEPAD_AXIS_MOTION, 20000) && wakes(SDL_EVENT_GAMEPAD_AXIS_MOTION, -32768) && !wakes(SDL_EVENT_GAMEPAD_AXIS_MOTION, 900));
    CHECK(!wakes(SDL_EVENT_JOYSTICK_AXIS_MOTION) && !wakes(SDL_EVENT_JOYSTICK_UPDATE_COMPLETE) && !wakes(SDL_EVENT_GAMEPAD_UPDATE_COMPLETE) && !wakes(SDL_EVENT_GAMEPAD_SENSOR_UPDATE));
}

float Luminance(const ImVec4& color) {
    const auto linear = [](float c) { return c <= 0.03928f ? c / 12.92f : std::pow((c + 0.055f) / 1.055f, 2.4f); };
    return 0.2126f * linear(color.x) + 0.7152f * linear(color.y) + 0.0722f * linear(color.z);
}

void ContrastTest() {
    const trg::Theme t = ito::LauncherTheme();
    const auto check = [](const char* what, const ImVec4& ink, const ImVec4& paper, float least) {
        const float a = Luminance(ink), b = Luminance(paper), ratio = (std::max(a, b) + 0.05f) / (std::min(a, b) + 0.05f);
        if (ratio >= least) return;
        char found[160];
        std::snprintf(found, sizeof found, "contrast of %s: expected at least %.1f, found %.2f", what, least, ratio);
        Fail(__FILE_NAME__, __LINE__, found);
    };
    for (const ImVec4& paper : {t.bg, t.panel, t.frame, t.frame_hot, t.good, t.warn}) check("text", t.text, paper, 4.5f);
    check("text on a pressed button", t.text, t.frame_active, 4.5f);
    for (const ImVec4& paper : {t.bg, t.panel, t.popup}) check("help text", t.dim, paper, 4.5f);
    for (const ImVec4& paper : {t.accent, t.accent_hot, *t.accent_active}) check("the main button", t.on_accent, paper, 4.5f);
    check("the subtitle", ito::SubtitleColor(), t.frame_hot, 4.5f);
    check("the title", ito::TitleColor(), t.frame_hot, 4.5f);
    for (const ImVec4& paper : {t.bg, t.panel, t.frame}) check("the focus frame", *t.focus, paper, 3.0f);
}

const std::string kLog3 = "@ito\tlog\tname=it_takes_one_003.log\twritten=2026-12-23 10:00\tsize=130 KB\tmarker=Last gameplay\tgame=1\tcrash=0\tdump=\tdump_size=";
const std::string kLog2 = "@ito\tlog\tname=it_takes_one_002.log\twritten=2026-12-22 10:00\tsize=90 KB\tmarker=Gameplay session\tgame=1\tcrash=1\tdump=it_takes_one_002.dmp\tdump_size=1.2 MB";
const std::string kAttempt = "@ito\tlog\tname=launcher_009.log\twritten=2026-12-24 10:00\tsize=4 KB\tmarker=Problem before the game started\tgame=0\tcrash=0\tdump=\tdump_size=";
const std::string kPlace2 = "@ito\tf5\tid=ITO-BBBBBB\tsession=it_takes_one_002.log\twritten=2026-12-22 10:05\tchapter=The Tree\tcheckpoint=Wasp nest";
const std::string kPlace1 = "@ito\tf5\tid=ITO-AAAAAA\tsession=it_takes_one_002.log\twritten=2026-12-22 10:01\tchapter=The Shed\tcheckpoint=Fuse boxes";
const std::string kPrepared = "@ito\tprepared\tdigest=d1\ttext=DESCRIPTION%0Aall that is sent, 100%25\tlog=it_takes_one_003.log\tclipped=0";
const std::string kFiled = "@ito\tfiled\tticket=ITB-AAAAAA";
const std::string kSentRow = "@ito\tsent\tticket=ITB-AAAAAA\tsubmitted=2026-12-23 11:00\tupdated=2026-12-23 11:00\tdescription=The companion stopped.%0ASecond line.\tlog=it_takes_one_003.log\t"
                             "mod=0.1.0\tgame=Version 1.0.0.1\tf5=\tstatus=new\tstatus_text=New\tfixed=\tmessage=\tfeedback=\tunseen=0\tnew_message=0\tunavailable=0\tdump=0";
const std::string kReplied = "@ito\tsent\tticket=ITB-BBBBBB\tsubmitted=2026-12-22 11:00\tupdated=2026-12-23 09:00\tdescription=The door stays shut.\tlog=it_takes_one_002.log\tmod=0.1.0\t"
                             "game=Version 1.0.0.1\tf5=ITO-BBBBBB\tstatus=awaiting_player_test\tstatus_text=Awaiting your test\tfixed=\tmessage=Please try it again.\tfeedback=pending\tunseen=1\t"
                             "new_message=1\tunavailable=0\tdump=1";
// The same report once the player has opened it, as report-seen answers.
const std::string kRepliedSeen = std::string(kReplied).replace(kReplied.find("unseen=1\tnew_message=1"), 22, "unseen=0\tnew_message=0");
const std::string kOffline = "@ito\tresult\tok=0\tkind=offline\tmessage=Cannot reach the online service.";

// The page's work on a scripted backend. `Open` lists the logs and checks the reports sent.
struct Reporter {
    Script script;
    ScriptedBackend* backend = nullptr;
    std::unique_ptr<ito::BugReport> report;

    explicit Reporter(std::deque<Script::Answer> answers) {
        script.answers = std::move(answers);
        auto made = std::make_unique<ScriptedBackend>(script);
        backend = made.get();
        report = std::make_unique<ito::BugReport>(std::move(made), kModFolder);
    }
    void Settle() {
        for (int i = 0; i < 20; ++i) report->Update();
    }
    void Open() {
        report->Open();
        Settle();
    }
    void Describe(const char* text) { std::snprintf(report->description, sizeof report->description, "%s", text); }
    std::string Commands() const {
        std::string names;
        for (const Lines& command : script.commands) names += (names.empty() ? "" : " ") + command.front().substr(7);
        return names;
    }
};

void BugReportLogsTest() {
    Reporter idle({});
    for (int i = 0; i < 100; ++i) idle.report->Update();
    CHECK(idle.script.commands.empty() && idle.report->loading() && !idle.report->busy());
    idle.report->LogsChanged();
    idle.Settle();
    CHECK(idle.script.commands.empty());

    Reporter r({{{kLog3, kLog2, kPlace2, kPlace1, kOk}}, {{kOk}}});
    r.Open();
    CHECK(r.Commands() == "sources refresh" && !r.report->loading() && r.report->logs().size() == 2);
    CHECK(r.report->log()->name == "it_takes_one_003.log" && r.report->gameplays().empty() && r.report->gameplay().empty() && !r.report->attached());
    CHECK(r.report->log_path() == platform::Utf8(std::filesystem::path(kModFolder) / "logs" / "it_takes_one_003.log"));

    // A log brings the newest F5 report of its own session, and its crash report only when asked.
    r.report->ChooseLog(1);
    CHECK(r.report->log()->crash && r.report->gameplays().size() == 2 && r.report->gameplay() == "ITO-BBBBBB" && !r.report->attached());
    r.report->ChooseGameplay(1);
    CHECK(r.report->gameplay() == "ITO-AAAAAA");
    r.report->ChooseGameplay(-1);
    CHECK(r.report->gameplay().empty());
    r.report->AttachDump(true);

    // The player's choice stays when newer logs appear; coming back does not ask the service again so soon.
    r.script.answers = {{{kAttempt, kLog3, kLog2, kPlace2, kPlace1, kOk}}};
    r.report->Leave();
    r.Open();
    CHECK(r.Commands() == "sources refresh sources" && r.report->logs().size() == 3 && r.report->log()->name == "it_takes_one_002.log");
    CHECK(r.report->gameplay().empty() && r.report->attached());
    r.report->ChooseLog(0);
    CHECK(!r.report->attached() && !r.report->log()->game);

    // Without a choice the newest one is taken.
    Reporter newest({{{kLog3, kOk}}, {{kOk}}, {{kAttempt, kLog3, kOk}}});
    newest.Open();
    newest.report->LogsChanged();
    newest.Settle();
    CHECK(newest.report->log()->name == "launcher_009.log");

    // No logs, and a helper that fails.
    Reporter none({{{kOk}}, {{kOk}}});
    none.Open();
    none.Describe("The game does not start at all.");
    none.report->Send();
    CHECK(!none.report->loading() && !none.report->log() && none.report->log_path().empty() && none.Commands() == "sources refresh" && !none.report->sending());
    Reporter broken({});
    broken.script.start_error = "missing C:\\Users\\someone\\python.exe";
    broken.Open();
    CHECK(!broken.report->loading() && !broken.report->busy() && !broken.report->list_problem().empty() && broken.report->list_problem().find("someone") == std::string::npos);
}

void BugReportTextTest() {
    CHECK(ito::Characters("") == 0 && ito::Characters("abc") == 3 && ito::Characters("\xC3\xA7\xC3\xA3o \xE2\x9C\x93 \xF0\x9F\x98\x80") == 7);
    CHECK(ito::BytesOf("\xC3\xA7\xC3\xA3o", 1) == 2 && ito::BytesOf("\xC3\xA7\xC3\xA3o", 2) == 4 && ito::BytesOf("abc", 9) == 3 && ito::BytesOf("abc", 0) == 0);

    Reporter r({{{kLog3, kOk}}, {{kOk}}});
    r.Open();
    for (const char* text : {"", "         \n         ", "too short"}) {
        r.Describe(text);
        r.report->Send();
        CHECK(r.report->too_short() && !r.report->sending() && r.report->TakeSpot(ito::BugReport::Spot::kDescription));
        r.report->TogglePreview();
        CHECK(!r.report->previewing());
    }
    CHECK(r.Commands() == "sources refresh");
    r.Describe("long enough");
    r.Settle();
    CHECK(!r.report->too_short());
}

void BugReportPreviewTest() {
    Reporter r({{{kLog3, kLog2, kPlace2, kOk}}, {{kOk}}, {{kPrepared, kOk}}});
    r.Open();
    r.Describe("--root x\nsecond \"line\"");
    r.report->TogglePreview();
    CHECK(r.report->previewing() && r.report->locked() && !r.report->sending());
    r.report->ChooseLog(1);
    CHECK(r.report->log()->name == "it_takes_one_003.log");
    r.Settle();
    CHECK((r.script.commands[2] == Lines{"report-prepare", "--source=it_takes_one_003.log", "--text=--root x\nsecond \"line\""}));
    CHECK(r.report->preview() && *r.report->preview() == "DESCRIPTION\nall that is sent, 100%" && !r.report->preview_clipped());

    // Closing and opening it again reads nothing, and sending takes exactly what was shown.
    r.report->TogglePreview();
    CHECK(!r.report->preview() && *r.report->description);
    r.report->TogglePreview();
    CHECK(r.report->preview() && r.Commands() == "sources refresh prepare");

    // An edit closes it; the next one keeps the log as it was read.
    r.Describe("another description");
    r.Settle();
    CHECK(!r.report->preview());
    r.script.answers = {{{"@ito\tprepared\tdigest=d2\ttext=other\tclipped=1", kOk}}, {{kFiled, kSentRow, kOk}}, {{kLog3, kSentRow, kOk}}};
    r.report->TogglePreview();
    r.Settle();
    CHECK(r.script.commands[3].back() == "--keep=d1" && r.report->preview_clipped());
    r.report->Send();
    r.Settle();
    CHECK((r.script.commands[4] == Lines{"report-send", "--digest=d2"}) && r.report->stage() == ito::BugReport::Stage::kSent);

    // Another log, F5 report or attachment is another report.
    Reporter other({{{kLog3, kLog2, kPlace2, kOk}}, {{kOk}}, {{kPrepared, kOk}}, {{kPrepared, kOk}}});
    other.Open();
    other.Describe("The companion stopped.");
    other.report->TogglePreview();
    other.Settle();
    other.report->ChooseLog(1);
    other.report->AttachDump(true);
    other.Settle();
    CHECK(!other.report->preview());
    other.report->TogglePreview();
    other.Settle();
    CHECK((other.script.commands[3] == Lines{"report-prepare", "--source=it_takes_one_002.log", "--text=The companion stopped.", "--f5=ITO-BBBBBB", "--dump"}));

    // A log that went on is read again, but never while the old one is still shown.
    std::string grown = kLog2;
    grown.replace(grown.find("90 KB"), 5, "95 KB");
    other.script.answers = {{{kLog3, grown, kPlace2, kOk}}};
    other.report->LogsChanged();
    other.Settle();
    CHECK(!other.report->preview() && other.report->log()->size == "95 KB");

    // A failure is told and the text stays.
    Reporter failing({{{kLog3, kOk}}, {{kOk}}, {{"@ito\tresult\tok=0\tkind=report\tmessage=This log is not available any more."}, 1}, {{kLog3, kOk}}});
    failing.Open();
    failing.Describe("The companion stopped.");
    failing.report->TogglePreview();
    failing.Settle();
    CHECK(!failing.report->preview() && failing.report->problem() == "This log is not available any more." && std::string_view(failing.report->description) == "The companion stopped.");
}

void BugReportSendTest() {
    using Stage = ito::BugReport::Stage;
    Reporter r({{{kLog3, kOk}}, {{kOk}}, {{kPrepared, kOk}}, {{}, 0, true}});
    r.Open();
    r.Describe("The companion stopped.");
    r.report->Send();
    r.report->Send();
    CHECK(r.report->stage() == Stage::kPreparing);
    r.Settle();
    r.report->Send();
    r.report->TogglePreview();
    CHECK(r.report->stage() == Stage::kSending && r.Commands() == "sources refresh prepare send");
    r.backend->Say({"@ito\tsending\tphase=dump\tdone=1\ttotal=4"});
    r.Settle();
    CHECK(r.report->stage() == Stage::kUploading && r.report->upload() == 0.25f);

    // The answer was lost: text and log stay, and the next try sends the same report.
    r.backend->End({kOffline}, 1);
    r.Settle();
    CHECK(r.report->stage() == Stage::kFailed && r.report->problem() == "Cannot reach the online service." && std::string_view(r.report->description) == "The companion stopped.");
    CHECK(r.report->log()->name == "it_takes_one_003.log" && r.report->sent().empty());
    r.script.answers = {{{"@ito\tnote\ttext=It had arrived.", kFiled, kSentRow, kOk}}, {{kLog3, kSentRow, kOk}}};
    r.report->Send();
    r.Settle();
    CHECK(r.script.commands[4] == r.script.commands[3] && r.Commands() == "sources refresh prepare send send sources");
    CHECK(r.report->stage() == Stage::kSent && r.report->ticket() == "ITB-AAAAAA" && r.report->note() == "It had arrived." && !*r.report->description && r.report->sent().size() == 1);

    // Sent, but its crash report could not follow.
    Reporter crash({{{kLog2, kOk}}, {{kOk}}, {{kPrepared, kOk}}, {{kFiled, "@ito\tdump\tok=0\tmessage=No answer.", kReplied, kOk}}});
    crash.Open();
    crash.Describe("The game closed by itself.");
    crash.report->AttachDump(true);
    crash.report->Send();
    crash.Settle();
    CHECK(crash.script.commands[2].back() == "--dump" && crash.report->stage() == Stage::kSent && crash.report->dump_problem() == "No answer.");
    crash.script.answers = {{{"@ito\tdump\tok=1", kSentRow, kOk}}};
    crash.report->RetryDump("ITB-BBBBBB");
    CHECK(crash.report->uploading("ITB-BBBBBB"));
    crash.Settle();
    CHECK((crash.script.commands.back() == Lines{"report-dump", "--ticket=ITB-BBBBBB"}) && crash.report->dump_problem().empty() && !crash.report->sent()[0].dump);

    // Cancelling before anything left, and on the way.
    Reporter cancelled({{{kLog3, kOk}}, {{kOk}}, {{}, 0, true}, {{kPrepared, kOk}}, {{}, 0, true}});
    cancelled.Open();
    cancelled.Describe("The companion stopped.");
    cancelled.report->Send();
    cancelled.Settle();
    cancelled.report->CancelSending();
    CHECK(cancelled.report->stage() == Stage::kNone && cancelled.script.killed == 1 && cancelled.script.cancelled == 0 && !cancelled.report->busy());
    cancelled.report->Send();
    cancelled.Settle();
    cancelled.report->CancelSending();
    cancelled.report->CancelSending();
    cancelled.Settle();
    CHECK(cancelled.report->stage() == Stage::kFailed && cancelled.script.cancelled == 1 && *cancelled.report->description);

    // Sending does not wait for a check in the background, which is done afterwards.
    Reporter busy({{{kLog3, kOk}}, {{}, 0, true}, {{kPrepared, kOk}}, {{kFiled, kSentRow, kOk}}});
    busy.Open();
    busy.Describe("The companion stopped.");
    busy.report->Send();
    busy.Settle();
    CHECK(busy.script.killed == 1 && busy.report->stage() == Stage::kSent && busy.Commands().starts_with("sources refresh prepare send refresh"));

    // Closing the launcher leaves a report on its way alone, and stops anything else.
    for (const bool sending : {true, false}) {
        Reporter closed({{{kLog3, kOk}}, {{kOk}}, {{kPrepared, kOk}, 0, !sending}, {{}, 0, true}});
        closed.Open();
        closed.Describe("The companion stopped.");
        closed.report->Send();
        closed.Settle();
        closed.report.reset();
        CHECK(closed.script.detached == (sending ? 1 : 0) && closed.script.killed == (sending ? 0 : 1));
    }

    // What an earlier launcher could not send comes back once.
    const std::string draft = "@ito\tdraft\tdescription=Kept text of before.\tlog=it_takes_one_002.log\tf5=ITO-AAAAAA\tdump=0\tunconfirmed=1";
    Reporter again({{{kLog3, kLog2, kPlace2, kPlace1, draft, kOk}}, {{kOk}}, {{kLog3, kLog2, kPlace2, kPlace1, draft, kOk}}});
    again.Open();
    CHECK(std::string_view(again.report->description) == "Kept text of before." && again.report->log()->name == "it_takes_one_002.log" && again.report->gameplay() == "ITO-AAAAAA");
    again.Describe("");
    again.report->LogsChanged();
    again.Settle();
    CHECK(!*again.report->description);
}

void MyReportsTest() {
    Reporter r({{{kLog3, kSentRow, kReplied, kOk}}, {{kSentRow, kReplied, kOk}}, {{}, 0, true}});
    r.Open();
    CHECK(r.report->sent().size() == 2 && r.report->sent()[0].description == "The companion stopped.\nSecond line." && r.report->has_news() && r.report->has_reply());

    // Opening the news marks it as read; the reply stays marked while it is open.
    r.report->ShowNews();
    CHECK(r.report->details() == "ITB-BBBBBB" && r.report->fresh_reply() == "ITB-BBBBBB" && !r.report->has_news() && r.report->TakeSpot(ito::BugReport::Spot::kDetails));
    r.report->Update();
    CHECK((r.script.commands.back() == Lines{"report-seen", "--ticket=ITB-BBBBBB"}));
    r.backend->End({kSentRow, kReplied, kOk}, 0);
    r.Settle();

    r.script.answers = {{{kOffline}, 1}};
    r.report->Answer("ITB-BBBBBB", false);
    CHECK(r.report->answering());
    r.Settle();
    CHECK((r.script.commands.back() == Lines{"report-feedback", "--ticket=ITB-BBBBBB", "--answer=not_fixed"}) && !r.report->answer_problem().empty() && r.report->sent()[1].feedback == "pending");
    std::string answered = kReplied;
    answered.replace(answered.find("pending"), 7, "fixed");
    r.script.answers = {{{kSentRow, answered, kOk}}};
    r.report->Answer("ITB-BBBBBB", true);
    r.Settle();
    CHECK(r.script.commands.back().back() == "--answer=fixed" && r.report->answer_problem().empty() && r.report->sent()[1].feedback == "fixed");

    r.script.answers = {{{"@ito\tcontent\tticket=ITB-BBBBBB\ttext=what was sent", kOk}}};
    r.report->ToggleContent("ITB-BBBBBB");
    r.Settle();
    CHECK(r.report->content() == "what was sent" && r.report->sent().size() == 2);
    r.report->ToggleDetails("ITB-AAAAAA");
    CHECK(r.report->content().empty() && r.report->details() == "ITB-AAAAAA" && r.report->fresh_reply().empty());

    // An outage keeps the list.
    r.script.answers = {{{kOffline}, 1}};
    r.report->Refresh();
    CHECK(r.report->checking());
    r.Settle();
    CHECK(r.report->check_failed() && r.report->sent().size() == 2);

    r.script.answers = {{{answered, kOk}}};
    r.report->Forget("ITB-AAAAAA");
    r.Settle();
    CHECK(r.report->sent().size() == 1 && r.report->details().empty());
}

// Opening reads the launcher's own state and nothing else, however long the window stays open.
void OpeningTest() {
    Fixture first({{{"@ito\tlog\tpath=E:\\x\\logs\\launcher_001.log", kNoSource, kOk}}});
    first.Open();
    for (int i = 0; i < 1000; ++i) first.model.Update();
    CHECK(first.model.phase() == Phase::kStart && first.script.commands == std::vector<Lines>{{"status"}});
    CHECK(!first.model.can_play() && !first.model.chosen() && !first.model.failure());
    first.model.Install();
    first.model.Reinstall();
    first.model.Play();
    CHECK(first.script.commands.size() == 1);

    Fixture installed({{{kInstalledLine, kSource, kOk}}});
    installed.Open();
    for (int i = 0; i < 1000; ++i) installed.model.Update();
    CHECK(installed.model.phase() == Phase::kInstalled && installed.model.can_play() && installed.model.source() == kGame && installed.script.commands.size() == 1);

    // Newer mod files wait for the player as well.
    Fixture outdated({{{kOutdatedLine, kSource, kOk}}});
    outdated.Open();
    CHECK(outdated.model.phase() == Phase::kInstalled && outdated.script.commands.size() == 1);

    // Only the folder of an earlier launcher is known.
    Fixture earlier({{{kSource, kOk}}});
    earlier.Open();
    CHECK(earlier.model.phase() == Phase::kReady && earlier.model.chosen()->path == kGame && !earlier.model.from_steam());
    CHECK(earlier.script.commands.size() == 1);
}

void InstallTest() {
    Fixture f({{{"@ito\tlog\tpath=E:\\x\\logs\\launcher_001.log", kNoSource, kOk}},
               {{kCandidate, kOk}},
               {{"@ito\tprogress\tstage=Applying patches\tdone=10\ttotal=40\tbytes=0\tsize=0"}, 0, true}});
    f.Open();
    f.model.Locate();
    CHECK(f.model.phase() == Phase::kDetecting && f.model.asking_steam());
    f.Settle();
    CHECK((f.script.commands[1] == Lines{"detect", "--log", "E:\\x\\logs\\launcher_001.log"}));
    CHECK(f.model.phase() == Phase::kReady && f.model.from_steam() && f.model.chosen()->version == "Steam build 26237470");
    CHECK(f.script.commands.size() == 2 && !f.model.can_play());
    f.model.Install();
    f.Settle();
    CHECK((f.script.commands[2] == Lines{"install", "--game", kGame, "--log", "E:\\x\\logs\\launcher_001.log"}));
    CHECK(f.model.phase() == Phase::kInstalling && f.model.can_cancel() && f.model.progress().done == 10 && f.model.progress().Fraction() == 0.25f);
    f.model.Install();
    f.model.Play();
    f.model.Locate();
    CHECK(f.script.commands.size() == 3);
    f.Answer({kInstalledLine, kSource, kOk});
    f.backend->End({kOk}, 0);
    f.Settle();
    CHECK(f.model.phase() == Phase::kInstalled && f.model.can_play() && !f.model.failure() && !f.model.chosen());
    CHECK(f.script.commands.size() == 4 && f.Command(3) == "status");
}

void ChoosingTest() {
    Fixture none({{{kNoSource, kOk}}, {{kOk}}});
    none.Open();
    none.model.Locate();
    none.Settle();
    CHECK(none.model.phase() == Phase::kStart && none.model.failure() && none.model.failure()->kind == "no_steam");
    none.Answer({kFolder, kOk});
    none.model.ChooseFolder("D:\\Games\\ItTakesTwo");
    CHECK(none.model.phase() == Phase::kDetecting && !none.model.asking_steam());
    none.Settle();
    CHECK((none.script.commands[2] == Lines{"detect", "--game", "D:\\Games\\ItTakesTwo"}));
    CHECK(none.model.phase() == Phase::kReady && !none.model.from_steam() && none.model.can_install() && !none.model.failure());
    none.Answer({kNotGame}, 1);
    none.model.ChooseFolder("D:\\Music");
    none.Settle();
    CHECK(none.model.failure()->kind == "not_game" && none.model.needs_folder() && none.model.chosen()->path == "D:\\Games\\ItTakesTwo");
    none.model.Back();
    CHECK(none.model.phase() == Phase::kReady && !none.model.failure() && none.model.chosen()->path == "D:\\Games\\ItTakesTwo" && none.script.commands.size() == 4);

    // A folder whose only copy is not complete is a failure as well.
    none.Answer({kBroken, kOk});
    none.model.ChooseFolder("F:\\S");
    none.Settle();
    CHECK(none.model.failure()->kind == "incomplete" && none.model.failure()->message == "Required game files are missing.");

    Fixture many({{{kNoSource, kOk}}, {{kCandidate, kOther, kBroken, kOk}}});
    many.Open();
    many.model.Locate();
    many.Settle();
    CHECK(many.model.phase() == Phase::kChoose && many.model.candidates().size() == 3);
    many.model.Select(2);
    many.model.Select(3);
    CHECK(many.model.phase() == Phase::kChoose);
    many.model.Select(1);
    CHECK(many.model.phase() == Phase::kReady && many.model.chosen()->buildid == "24799639" && many.script.commands.size() == 2);
    many.Answer({}, 0, true);
    many.model.Install();
    CHECK(many.script.commands[2][2] == "D:\\Steam Library\\steamapps\\common\\ItTakesTwo");

    // One usable installation among broken ones needs no choice.
    Fixture one({{{kNoSource, kOk}}, {{kBroken, kCandidate, kOk}}});
    one.Open();
    one.model.Locate();
    one.Settle();
    CHECK(one.model.phase() == Phase::kReady && one.model.chosen()->path == kGame);
}

void FolderSearchTest() {
    // One copy is taken as it is, whatever its version.
    Fixture single({{{kNoSource, kOk}}, {{kOlder, kOk}}});
    single.Open();
    single.model.ChooseFolder("D:\\Games");
    single.Settle();
    CHECK(single.model.phase() == Phase::kReady && single.model.chosen()->path == "D:\\Games\\Copy B" && !single.model.from_steam() && single.model.can_install());
    CHECK(single.script.commands.size() == 2);

    // Several are listed, also over a folder chosen before, and nothing is installed by choosing.
    Fixture several({{{kSource, kOk}}, {{kFolder, kOlder, kBroken, kOk}}});
    several.Open();
    several.model.ChooseFolder("D:\\Games");
    several.Settle();
    CHECK(several.model.phase() == Phase::kChoose && several.model.candidates().size() == 3 && several.model.listed_from_folder());
    several.model.Select(2);
    CHECK(several.model.phase() == Phase::kChoose);
    several.model.Select(1);
    CHECK(several.model.phase() == Phase::kReady && !several.model.failure() && !several.model.from_steam() && several.script.commands.size() == 2);

    // A stopped search leaves the installed mod as it was; a second press ends a search that does not answer.
    Fixture stopped({{{kInstalledLine, kSource, kOk}}, {{}, 0, true}});
    stopped.Open();
    stopped.model.ChooseFolder("D:\\");
    stopped.model.Cancel();
    CHECK(stopped.script.cancelled == 1 && stopped.script.killed == 0 && stopped.model.cancelling());
    stopped.Settle();
    CHECK(stopped.model.phase() == Phase::kInstalled && stopped.model.can_play() && !stopped.model.failure() && stopped.model.notice().empty());
    stopped.Answer({}, 0, true);
    stopped.model.ChooseFolder("D:\\");
    stopped.model.Cancel();
    stopped.model.Cancel();
    CHECK(stopped.script.killed == 1 && !stopped.model.busy() && stopped.model.phase() == Phase::kInstalled);
}

// Any version the mod was installed for plays, whatever platform it comes from and with nothing said about it.
void AnyVersionTest() {
    Fixture f({{{kNoSource, kOk}}, {{kFolder, kOk}}, {{kOk}}, {{kOlderInstalled, kSource, kOk}}, {{}, 0, true}});
    f.Open();
    f.model.ChooseFolder("D:\\Games\\ItTakesTwo");
    f.Settle();
    f.model.Install();
    f.Settle();
    CHECK(f.model.phase() == Phase::kInstalled && f.model.can_play() && f.model.installed()->buildid.empty() && f.model.notice().empty() && !f.model.failure());
    f.model.Play();
    CHECK(f.model.phase() == Phase::kPlaying && f.script.commands.size() == 5 && f.Command(4) == "play");

    // The state an earlier launcher reports has more fields; none of them stops the game.
    Fixture earlier({{{kOlderInstalled + "\tstatus=READY\tintegrity=Not verified\tstartable=0", kSource, kOk}}});
    earlier.Open();
    CHECK(earlier.model.can_play());
}

void IncompatibleVersionTest() {
    Fixture f({{{kInstalledLine, kSource, kOk}}, {{kOther, kOk}}, {{kIncompatible}, 1}, {{kInstalledLine, kSource, kOk}}});
    f.Open();
    f.model.Locate();
    f.Settle();
    f.model.Install();
    f.Settle();
    CHECK(f.model.failure() && f.model.failure()->message == "Could not install the mod. A.as and 1 more changed in this version of the game.");
    CHECK(f.model.failure()->details.find("b.as") != std::string::npos && !f.model.needs_folder() && !f.model.can_play());

    // Cancel goes back to the installation that still works.
    f.model.Back();
    CHECK(f.model.phase() == Phase::kInstalled && f.model.can_play() && f.script.commands.size() == 4);
}

void CancelAndFailureTest() {
    Fixture f({{{kNoSource, kOk}}, {{kCandidate, kOk}}, {{}, 0, true}, {{kNoSource, kOk}}});
    f.Open();
    f.model.Locate();
    f.Settle();
    f.model.Install();
    f.model.Cancel();
    f.model.Cancel();
    CHECK(f.model.cancelling() && f.script.cancelled == 1 && f.script.killed == 0);
    f.Settle();
    CHECK(f.model.phase() == Phase::kReady && !f.model.failure() && f.model.notice().empty() && f.model.can_install());

    f.Answer({"@ito\tresult\tok=0\tkind=space\tmessage=Not enough free space.\tdetails=x"}, 1);
    f.Answer({kNoSource, kOk});
    f.model.Install();
    f.Settle();
    CHECK(f.model.phase() == Phase::kReady && f.model.failure() && f.model.failure()->kind == "space");
    const size_t before = f.script.commands.size();
    f.model.Retry();
    CHECK(f.Command(before) == "install");

    Fixture dead({{{"Traceback (most recent call last):", "ImportError: x"}, 1}});
    dead.Open();
    CHECK(dead.model.phase() == Phase::kStart && dead.model.failure()->kind == "helper" && dead.model.failure()->details.find("ImportError") != std::string::npos);
    dead.model.Retry();
    CHECK(dead.Command(1) == "status");
    // An exit code of 0 without a result is no success.
    Fixture silent({{{}, 0}});
    silent.Open();
    CHECK(silent.model.failure().has_value());
    Fixture missing({});
    missing.script.start_error = "missing runtime\\python.exe";
    missing.Open();
    CHECK(missing.model.failure()->kind == "helper" && !missing.model.busy() && missing.model.phase() == Phase::kStart);
}

void InstalledTest() {
    Fixture f({{{kInstalledLine, kSource, kOk}}});
    f.Open();
    f.Answer({kNotGame}, 1);
    f.model.ChooseFolder("D:\\old");
    f.Settle();
    CHECK(f.model.phase() == Phase::kInstalled && f.model.failure() && f.model.needs_folder() && f.model.source() == kGame && !f.model.can_play());
    f.model.Back();
    CHECK(!f.model.failure() && f.model.can_play());

    // A new folder changes nothing until the player installs.
    f.Answer({kFolder, kOk});
    f.model.ChooseFolder("D:\\Games\\ItTakesTwo");
    f.Settle();
    CHECK(f.model.phase() == Phase::kReady && !f.model.failure() && f.model.source() == kGame && f.model.installed());
    f.model.Back();
    CHECK(f.model.phase() == Phase::kInstalled && f.model.can_play() && f.script.commands.size() == 3);

    f.Answer({"@ito\tresult\tok=0\tkind=failed\tmessage=Writing failed.\tdetails="}, 1);
    f.Answer({kInstalledLine, kSource, kOk});
    f.model.Reinstall();
    CHECK(f.model.phase() == Phase::kInstalling && (f.script.commands[3] == Lines{"install", "--game", kGame, "--reinstall"}));
    f.Settle();
    CHECK(f.model.phase() == Phase::kInstalled && f.model.failure()->message == "Writing failed." && !f.model.can_play());
    f.model.Back();
    CHECK(f.model.can_play());

    Fixture orphan({{{kInstalledLine, kNoSource, kOk}}});
    orphan.Open();
    orphan.model.Reinstall();
    CHECK(orphan.script.commands.size() == 1);
}

void RemovalTest() {
    Fixture f({{{kInstalledLine, kFolders, kSource, kOk}}, {{}, 0, true}});
    f.Open();
    CHECK(f.model.folders().mod.ends_with("Paks") && f.model.folders().logs.ends_with("logs"));
    f.model.Uninstall();
    CHECK(f.model.phase() == Phase::kInstalling && f.model.uninstalling() && !f.model.can_cancel() && !f.model.can_play() && (f.script.commands[1] == Lines{"uninstall"}));
    f.model.Uninstall();
    f.model.Cancel();
    CHECK(f.script.commands.size() == 2 && f.script.cancelled == 0);
    f.Answer({kRemoved, kSource, kOk});
    f.backend->End({kOk}, 0);
    f.Settle();
    // Back to the page before an installation, with the last folder as a suggestion.
    CHECK(f.model.phase() == Phase::kReady && !f.model.installed() && f.model.chosen()->path == kGame && f.model.can_install() && f.model.folders().mod.empty());
    CHECK(f.model.help() == ito::Help::kInstall && f.script.commands.size() == 3);
    f.model.Uninstall();
    CHECK(f.script.commands.size() == 3);
    f.model.Install();
    CHECK((f.script.commands[3] == Lines{"install", "--game", kGame}));

    // A refused removal leaves the mod installed; trying again asks for the same.
    Fixture used({{{kInstalledLine, kSource, kOk}}, {{"@ito\tresult\tok=0\tkind=running\tmessage=The mod is in use. Close the game first."}, 1}, {{kInstalledLine, kSource, kOk}}, {{}, 0, true}});
    used.Open();
    used.model.Uninstall();
    used.Settle();
    CHECK(used.model.installed() && used.model.failure()->kind == "running" && used.model.phase() == Phase::kInstalled);
    used.model.Retry();
    CHECK(used.Command(3) == "uninstall");

    // A window that closes waits for the removal, which is never cut short.
    CHECK(!used.model.RequestClose() && used.script.cancelled == 0 && used.script.killed == 0);
    used.backend->End({kOk}, 0);
    used.Settle();
    CHECK(used.model.RequestClose() && used.script.detached == 0 && used.script.commands.size() == 4);
}

void WorkReasonTest() {
    Fixture f({{{kOutdatedLine, kSource, kOk}}, {{}, 0, true}, {{}, 0, true}});
    f.Open();
    f.model.Play();
    CHECK(f.model.updating() && f.model.work_reason().empty());
    f.backend->Say({"@ito\tpreparing\treason=Mod content changed"});
    f.model.Update();
    CHECK(f.model.work_reason() == "Mod content changed");
    f.backend->Say({"@ito\tpreparing\treason=Already up to date"});
    f.model.Update();
    CHECK(f.model.work_reason().empty());
    f.backend->End({kOk}, 0);
    f.model.Update();
    CHECK(f.model.phase() == Phase::kPlaying && f.model.work_reason().empty());

    // The next PLAY has nothing to prepare.
    f.backend->End({"@ito\tstarted\tpid=1", kOk}, 0);
    f.model.Update();
    f.model.Play();
    CHECK(f.script.commands.size() == 4 && f.Command(3) == "play");
}

void ShortenedTest() {
    const auto letters = [](const std::string& text) {
        return static_cast<float>(std::count_if(text.begin(), text.end(), [](char c) { return (static_cast<unsigned char>(c) & 0xC0) != 0x80; }));
    };
    const std::string path = "D:\\Jogos \xC3\xA7\xC3\xA3o\\It Takes One \xE6\x97\xA5\xE6\x9C\xAC\\user\\Paks";
    CHECK(ito::Shortened(path, 100.0f, letters) == path && ito::Shortened("", 0.0f, letters).empty());
    for (float width = 1.0f; width < letters(path); ++width) {
        const std::string text = ito::Shortened(path, width, letters);
        CHECK(letters(text) <= width && text.find("\xE2\x80\xA6") != std::string::npos);
        CHECK(!text.empty() && platform::Utf8(ito::ArgumentOf(text)) == text);
    }
    CHECK(ito::Shortened(path, 20.0f, letters).ends_with("Paks"));
}

void HandoverTest() {
    using Clock = ito::Handover::Clock;
    const ito::GameWindow game{5, "UnrealWindow", 1296, 759}, splash{6, "SplashScreenClass", 600, 340}, box{7, "#32770", 500, 300}, tiny{8, "Helper", 100, 40}, other{9, "Other", 1920, 1080};
    CHECK(!ito::MainWindow({}) && !ito::MainWindow({splash, box, tiny}));
    CHECK(ito::MainWindow({other, splash, game})->handle == 5 && ito::MainWindow({tiny, other})->handle == 9);
    CHECK(ito::MainWindow({{5, "UnrealWindow", 160, 28, true}})->minimized);

    struct Run {
        Screens screens;
        ScriptedDesktop desktop{screens};
        Lines notes;
        ito::Handover handover{desktop, [this](std::string_view text) { notes.emplace_back(text); }};
        Clock::time_point now{};
        int stepped_aside = 0;

        void For(int milliseconds) {
            for (int i = 0; i < milliseconds; i += 50) {
                now += std::chrono::milliseconds(50);
                if (handover.Update(now)) ++stepped_aside;
            }
        }
    };

    // The launcher waits for the game's own window, brings it forward once and never touches the focus again.
    Run usual;
    usual.screens.windows.clear();
    usual.handover.Start(77, usual.now);
    usual.For(3000);
    usual.screens.windows = {splash};
    usual.For(1000);
    CHECK(usual.stepped_aside == 0 && usual.handover.eager() && usual.screens.brought.empty() && usual.screens.allowed == 1);
    usual.screens.windows = {splash, game};
    usual.For(1000);
    CHECK(usual.stepped_aside == 1 && usual.screens.brought == std::vector<std::uintptr_t>{5} && !usual.handover.waiting());
    usual.screens.windows = {{5, "UnrealWindow", 160, 28, true}};  // the player minimizes it later
    usual.For(60'000);
    CHECK(usual.stepped_aside == 1 && usual.screens.brought.size() == 1);

    // One that is there only once passes by; one that takes its place counts from then on.
    Run passing;
    passing.screens.windows = {other};
    passing.handover.Start(77, passing.now);
    passing.For(150);
    passing.screens.windows = {game};
    passing.For(1000);
    CHECK(passing.stepped_aside == 1 && passing.screens.brought == std::vector<std::uintptr_t>{5});

    // A window that starts minimized is brought back while the launcher is still in front.
    Run minimized;
    minimized.screens.windows = {{5, "UnrealWindow", 160, 28, true}};
    minimized.handover.Start(77, minimized.now);
    minimized.For(1000);
    CHECK(minimized.stepped_aside == 1 && minimized.screens.brought.size() == 1 && minimized.notes.back().find("minimized") != std::string::npos);

    // The player went to another window, or the game is in front already: the focus stays where it is.
    for (const ito::InFront front : {ito::InFront::kOther, ito::InFront::kGame}) {
        Run away;
        away.screens.front = front;
        away.handover.Start(77, away.now);
        away.For(1000);
        CHECK(away.stepped_aside == 1 && away.screens.brought.empty());
    }

    // Without a window the launcher stays and rests; a game that ends stops the wait.
    Run never;
    never.screens.windows.clear();
    never.handover.Start(77, never.now);
    never.For(61'000);
    CHECK(never.stepped_aside == 0 && !never.handover.eager() && never.handover.waiting() && never.notes.size() == 2);
    never.handover.Stop();
    never.screens.windows = {game};
    never.For(1000);
    CHECK(never.stepped_aside == 0 && never.screens.brought.empty());
}

void GraphicsTest() {
    ito::Graphics graphics{"direct3d11", "direct3d11", "Some GPU", "", true, 1};
    CHECK(ito::Describe(graphics) == "2D interface: renderer requested direct3d11, selected direct3d11, hardware acceleration yes, GPU Some GPU, VSync on, software fallback no");
    CHECK(ito::RendererName(graphics) == "Direct3D 11");
    CHECK(ito::RendererName({"software", "software", "", "", false, 0}) == "Software (CPU)");
    graphics = {"direct3d11", "software", "", "direct3d11 cannot start: no device", false, 0};
    CHECK(ito::RendererName(graphics) == "Software (CPU fallback)");
    CHECK(ito::Describe(graphics) == "2D interface: renderer requested direct3d11, selected software, hardware acceleration no, GPU none, VSync off, software fallback yes: direct3d11 cannot start: no device");

    SDL_SetHint(SDL_HINT_VIDEO_DRIVER, "dummy");
    ito::Host host;
    std::string error;
    CHECK(host.Open("test", std::nullopt, true, &error) && std::string_view(SDL_GetCurrentVideoDriver()) == "dummy");
    const ito::Graphics& chosen = host.graphics();
    CHECK(chosen.requested == "software" && chosen.selected == "software" && !chosen.accelerated && chosen.adapter.empty() && chosen.fallback.empty() && chosen.vsync == 0);
    CHECK(!host.TakeDeviceReset());
    SDL_Event event{};
    event.type = SDL_EVENT_RENDER_DEVICE_RESET;
    SDL_PushEvent(&event);
    host.NextFrame(false);
    CHECK(host.TakeDeviceReset() && !host.TakeDeviceReset());
    host.Close({});

    // The dummy driver has no window for Direct3D, as a PC without a usable graphics driver.
    SDL_SetHint(SDL_HINT_VIDEO_DRIVER, "dummy");
    ito::Host fallback;
    CHECK(fallback.Open("test", std::nullopt, false, &error) && fallback.graphics().requested == kFirstRenderer);
    CHECK(fallback.graphics().selected == "software" ? fallback.graphics().fallback.starts_with(std::string(kFirstRenderer) + " cannot ") : fallback.graphics().fallback.empty());
}

void PlayTest() {
    Fixture f({{{kInstalledLine, kSource, kOk}}, {{}, 0, true}});
    f.Open();
    f.model.Play();
    f.model.Play();
    CHECK(f.model.phase() == Phase::kPlaying && !f.model.can_play() && f.script.commands.size() == 2 && f.Command(1) == "play");
    CHECK(!f.model.TakeGameChange());
    f.backend->End({"[session] noise", "@ito\tstarted\tpid=1234", kOk}, 0);
    f.model.Update();
    CHECK(f.model.phase() == Phase::kInstalled && f.model.TakeGameChange() == false && !f.model.TakeGameChange() && !f.model.failure());

    // A game that does not start stays installed; trying again starts it, not an installation.
    f.Answer({"@ito\tresult\tok=0\tkind=start\tmessage=Could not start the game."}, 1);
    f.model.Play();
    f.Settle();
    CHECK(f.model.phase() == Phase::kInstalled && f.model.failure()->kind == "start" && !f.model.TakeGameChange() && !f.model.can_play());
    size_t before = f.script.commands.size();
    f.Answer({"@ito\tresult\tok=0\tkind=missing_game\tmessage=Game executable not found."}, 1);
    f.model.Retry();
    f.Settle();
    CHECK(f.Command(before) == "play" && f.model.needs_folder());
    f.model.Back();

    // A game update or damaged mod files are repaired without a question, once for each press.
    before = f.script.commands.size();
    f.Answer({"@ito\tresult\tok=0\tkind=damaged\tmessage=The mod files are damaged."}, 1);
    f.Answer({kOk});
    f.Answer({"@ito\tresult\tok=0\tkind=game_changed\tmessage=The game was updated."}, 1);
    f.model.Play();
    f.Settle();
    CHECK(f.script.commands.size() == before + 3 && f.Command(before) == "play" && f.Command(before + 1) == "update" && f.Command(before + 2) == "play");
    CHECK(f.model.phase() == Phase::kInstalled && f.model.failure()->kind == "game_changed");
}

void UpdateThenPlayTest() {
    Fixture f({{{kOutdatedLine, kSource, kOk}}, {{kOk}}, {{}, 0, true}});
    f.Open();
    f.model.Play();
    CHECK(f.model.phase() == Phase::kInstalling && f.model.updating() && f.Command(1) == "update");
    f.model.Update();
    CHECK(f.model.phase() == Phase::kPlaying && f.script.commands.size() == 3 && f.Command(2) == "play");

    // Neither a failed nor a cancelled update starts the game.
    Fixture failed({{{kOutdatedLine, kSource, kOk}}, {{"@ito\tresult\tok=0\tkind=unknown\tmessage=Could not install the mod."}, 1}, {{kOutdatedLine, kSource, kOk}}});
    failed.Open();
    failed.model.Play();
    failed.Settle();
    CHECK(failed.model.phase() == Phase::kInstalled && failed.model.failure()->kind == "unknown" && failed.script.commands.size() == 3);
    failed.model.Retry();
    CHECK(failed.Command(3) == "update");

    Fixture cancelled({{{kOutdatedLine, kSource, kOk}}, {{}, 0, true}, {{kOutdatedLine, kSource, kOk}}});
    cancelled.Open();
    cancelled.model.Play();
    cancelled.model.Cancel();
    cancelled.Settle();
    CHECK(cancelled.model.can_play() && !cancelled.model.failure() && cancelled.script.commands.size() == 3 && cancelled.Command(2) == "status");
}

void CloseTest() {
    Fixture playing({{{kInstalledLine, kSource, kOk}}, {{}, 0, true}});
    playing.Open();
    CHECK(playing.model.RequestClose());
    playing.model.Play();
    CHECK(playing.model.RequestClose() && playing.script.detached == 1 && playing.script.killed == 0);

    Fixture installing({{{kNoSource, kOk}}, {{kCandidate, kOk}}, {{}, 0, true}});
    installing.Open();
    installing.model.Locate();
    installing.Settle();
    installing.model.Install();
    CHECK(!installing.model.RequestClose() && installing.script.cancelled == 1 && installing.script.killed == 0);
    installing.Settle();
    CHECK(installing.model.RequestClose() && installing.script.commands.size() == 3);

    Fixture updating({{{kOutdatedLine, kSource, kOk}}, {{}, 0, true}});
    updating.Open();
    updating.model.Play();
    CHECK(!updating.model.RequestClose());
    updating.backend->End({kOk}, 0);  // it finished before the cancel arrived
    updating.Settle();
    CHECK(updating.script.commands.size() == 2 && updating.model.RequestClose());

    // A helper that does not answer the cancel holds the window for a limited time, and is never killed in the middle of its work.
    Script script{{{{kSource, kOk}}, {{}, 0, true}}, {}, 0, 0, 0, {}, true};
    ito::Model stuck(std::make_unique<ScriptedBackend>(script), std::chrono::milliseconds(100));
    stuck.Begin();
    stuck.Update();
    stuck.Install();
    CHECK(stuck.operation() == std::string_view("install") && stuck.helper_pid() == 4321);
    CHECK(!stuck.RequestClose() && stuck.cancelling());
    std::this_thread::sleep_for(std::chrono::milliseconds(150));
    CHECK(stuck.RequestClose() && script.cancelled == 1 && script.detached == 1 && script.killed == 0 && !stuck.busy() && stuck.helper_pid() == 0);

    Fixture detecting({{{kNoSource, kOk}}, {{}, 0, true}});
    detecting.Open();
    detecting.model.Locate();
    detecting.model.Cancel();
    CHECK(detecting.script.killed == 1 && !detecting.model.busy() && detecting.model.phase() == Phase::kStart);
}

void SteamSwitchTest() {
    Fixture f({{{kOlderInstalled, kManualSource, kOk}}, {{kSteamCopy, kOk}}});
    f.Open();
    CHECK(f.script.commands.size() == 1 && !f.model.steam() && !f.model.steam_in_use());
    f.model.DetectSteam();
    CHECK(f.model.finding_steam() && f.model.help() == ito::Help::kNone);
    f.Settle();
    CHECK(f.Command(1) == "detect" && f.model.steam_offer() && !f.model.can_play() && f.model.steam()->path == kGame);
    f.model.DeclineSteam();
    CHECK(f.model.can_play() && f.model.source() == kManual && f.script.commands.size() == 2);

    // A switch that fails leaves the installation and the offer as they were; trying again is the same switch.
    f.Answer({"@ito\tresult\tok=0\tkind=failed\tmessage=Writing failed."}, 1);
    f.Answer({kOlderInstalled, kManualSource, kKnownSteam, kOk});
    f.model.UseSteam();
    CHECK(f.model.phase() == Phase::kInstalling && (f.script.commands[2] == Lines{"install", "--game", kGame, "--steam"}));
    f.Settle();
    CHECK(f.model.failure()->message == "Writing failed." && f.model.installed()->version == "Version 1.0.0.4" && f.model.source() == kManual && !f.model.steam_in_use());
    f.Answer({kOk});
    f.Answer({kInstalledLine, kSource, kSteamInUse, kOk});
    size_t before = f.script.commands.size();
    f.model.Retry();
    CHECK((f.script.commands[before] == Lines{"install", "--game", kGame, "--steam"}));
    f.Settle();
    CHECK(f.model.can_play() && f.model.steam_in_use() && !f.model.failure() && !f.model.chosen() && f.script.commands.size() == before + 2);

    // A copy Steam moved since it was found is looked for again.
    Fixture moved({{{kOlderInstalled, kManualSource, kKnownSteam, kOk}}, {{"@ito\tresult\tok=0\tkind=steam_moved\tmessage=Steam installation not found."}, 1},
                   {{kOlderInstalled, kManualSource, kOk}}});
    moved.Open();
    CHECK(moved.model.steam() && !moved.model.steam_in_use() && moved.script.commands.size() == 1);
    moved.model.UseSteam();
    moved.Settle();
    CHECK(!moved.model.steam() && moved.model.failure()->kind == "steam_moved");
    before = moved.script.commands.size();
    moved.model.Retry();
    CHECK(moved.Command(before) == "detect");

    Fixture none({{{kOlderInstalled, kManualSource, kOk}}, {{kOk}}, {{}, 0, true}});
    none.Open();
    none.model.DetectSteam();
    none.Settle();
    CHECK(none.model.steam_missing() && !none.model.steam() && !none.model.failure() && none.model.can_play());
    none.model.DetectSteam();
    none.model.Cancel();
    CHECK(none.script.killed == 1 && !none.model.busy() && !none.model.steam_offer() && none.model.can_play());
}

// Another installation can be taken from the alert itself.
void StartRefusedTest() {
    Fixture f({{{kOlderInstalled, kManualSource, kOk}}, {{kAdminSetting}, 1}, {{kSteamCopy, kOk}}, {{}, 0, true}});
    f.Open();
    f.model.Play();
    f.Settle();
    CHECK(f.model.failure()->kind == "admin_setting" && f.model.failure()->path == kManualExe && !f.model.failure()->all_users && !f.model.needs_folder());
    f.model.DetectSteam();
    f.Settle();
    CHECK(f.model.steam_offer() && f.model.failure());
    f.model.DeclineSteam();
    CHECK(f.model.failure()->path == kManualExe);
    f.model.Retry();
    CHECK(f.Command(3) == "play" && !f.model.failure() && f.model.play_stage() == ito::PlayStage::kStarting && !f.model.game_running());
    f.backend->Say({"@ito\tstarted\tpid=1"});
    f.model.Update();
    CHECK(f.model.game_running() && f.model.play_stage() == ito::PlayStage::kStarting);
    f.backend->Say({"@ito\tgame\tstage=scripts"});
    f.model.Update();
    CHECK(f.model.play_stage() == ito::PlayStage::kScripts);
    f.backend->Say({"@ito\tgame\tstage=running"});
    f.model.Update();
    CHECK(f.model.play_stage() == ito::PlayStage::kRunning);
}

// The version of a folder chosen earlier is known before the mod is installed for it.
void RememberedVersionTest() {
    Fixture f({{{"@ito\tsource\tpath=" + kManual + "\tversion=Version 1.0.0.4 (December 2022)\tbusy=0\trunning=0", kOk}}});
    f.Open();
    CHECK(f.model.phase() == Phase::kReady && f.model.chosen()->path == kManual && f.model.chosen()->version == "Version 1.0.0.4 (December 2022)");
}

// Preparing the scripts is a part of installing and of PLAY. The player is asked nothing and has nothing to choose.
void AutomaticPreparationTest() {
    using Arguments = std::vector<std::string>;
    Fixture f({{{kFolder, kOk}}, {{}, 0, true}});
    f.model.ChooseFolder(kManual);
    f.Settle();
    f.model.Install();
    f.backend->Say({"@ito\tprogress\tstage=Installing the mod\tdone=0\ttotal=0\tbytes=0\tsize=0"});
    f.model.Update();
    CHECK(!f.model.optimizing());
    f.backend->Say({"@ito\toptimizing"});
    f.model.Update();
    CHECK(f.model.optimizing() && f.model.can_cancel() && f.model.phase() == Phase::kInstalling);
    f.Answer({kInstalledLine, kSource, kOk});
    f.backend->End({kOk}, 0);
    f.Settle();
    CHECK(f.model.phase() == Phase::kInstalled && f.model.can_play() && !f.model.optimizing() && f.script.commands.size() == 3);

    // An installation of an earlier launcher: one press of PLAY prepares it and starts the game.
    Fixture first({{{kInstalledLine, kSource, kOk}}, {{kUnprepared}, 1}, {{"@ito\toptimizing", kOk}}, {{}, 0, true}});
    first.Open();
    first.model.Play();
    first.Settle();
    CHECK(first.script.commands.size() == 4 && first.script.commands[1] == Arguments({"play"}) && first.Command(2) == "update" && first.script.commands[3] == Arguments({"play", "--now"}));
    CHECK(first.model.phase() == Phase::kPlaying && !first.model.failure() && !first.model.scripts_ready());
    first.backend->Say({"@ito\tscripts\tready=1"});
    first.model.Update();
    CHECK(first.model.scripts_ready());

    // The next one starts it directly.
    first.backend->End({"@ito\tstarted\tpid=1", kOk}, 0);
    first.model.Update();
    first.Answer({}, 0, true);
    first.model.Play();
    CHECK(first.script.commands.size() == 5 && first.script.commands[4] == Arguments({"play"}) && !first.model.scripts_ready());

    // Cancelling it starts nothing and leaves an installation that can be played.
    Fixture cancelled({{{kInstalledLine, kSource, kOk}}, {{kUnprepared}, 1}, {{}, 0, true}, {{kInstalledLine, kSource, kOk}}});
    cancelled.Open();
    cancelled.model.Play();
    cancelled.Settle();
    cancelled.backend->Say({"@ito\toptimizing"});
    cancelled.model.Update();
    cancelled.model.Cancel();
    cancelled.backend->End({kOk}, 0);
    cancelled.Settle();
    CHECK(cancelled.Command(3) == "status" && cancelled.script.commands.size() == 4 && cancelled.model.can_play());

    // A helper that keeps asking does not make a loop.
    Fixture loop({{{kInstalledLine, kSource, kOk}}, {{kUnprepared}, 1}, {{kOk}}, {{kUnprepared}, 1}});
    loop.Open();
    loop.model.Play();
    loop.Settle();
    CHECK(loop.script.commands.size() == 4 && loop.model.failure());
}

#ifdef _WIN32
void CommandLineTest() {
    const std::vector<std::wstring> arguments{L"plain", L"", L"with space", L"E:\\ends with\\", L"quote\"inside", L"back\\\\\"slash", L"a\\b", L"tab\there", L"caf\u00e9 \u65e5"};
    std::vector<std::wstring> all{L"x.exe"};
    all.insert(all.end(), arguments.begin(), arguments.end());
    int count = 0;
    wchar_t** parsed = CommandLineToArgvW(ito::CommandLine(all).c_str(), &count);
    CHECK(count == static_cast<int>(all.size()));
    for (int i = 0; i < count && i < static_cast<int>(all.size()); ++i) CHECK(all[static_cast<size_t>(i)] == parsed[i]);
    LocalFree(parsed);
}
#endif

bool WaitExit(ito::ChildProcess& child, Lines& lines, int* code) {
    for (int i = 0; i < 1000; ++i) {
        for (std::string& line : child.TakeLines()) lines.push_back(std::move(line));
        if (child.TakeExit(code)) return true;
        std::this_thread::sleep_for(std::chrono::milliseconds(10));
    }
    return false;
}

void ProcessTest() {
    std::string error;
    int code = 0;
    Lines lines;
    ito::ChildProcess child;
    CHECK(child.Start(Self(), Arguments({"--child", "echo", "a b", "\u00e7\\"}), Self().parent_path(), &error));
    CHECK(WaitExit(child, lines, &code) && code == 7);
    CHECK(lines.size() == 3 && lines[0] == "a b" && lines[1] == "\xC3\xA7\\" && lines[2] == "no newline at the end");
    CHECK(!child.TakeExit(&code) && !child.started());

    lines.clear();
    CHECK(child.Start(Self(), Arguments({"--child", "wait"}), Self().parent_path(), &error));
    CHECK(child.Send("cancel\n"));
    CHECK(WaitExit(child, lines, &code) && code == 4 && lines.size() == 1 && lines[0] == "cancel");

    CHECK(child.Start(Self(), Arguments({"--child", "wait"}), Self().parent_path(), &error));
    child.Kill();
    CHECK(!child.started());

    // Closing the launcher ends an installation through its input, without killing it.
    CHECK(child.Start(Self(), Arguments({"--child", "wait"}), Self().parent_path(), &error));
    child.Detach();
    CHECK(!child.started() && !child.Send("x"));

    // What the child leaves open neither hides its end nor holds back the launcher, though it still has the output.
    for (int i = 0; i < 3; ++i) {
        lines.clear();
        const unsigned long long began = platform::Ticks();
        CHECK(child.Start(Self(), Arguments({"--child", "leave"}), Self().parent_path(), &error) && child.pid() != 0);
        CHECK(WaitExit(child, lines, &code) && code == 5 && lines.size() == 1 && lines[0] == "left" && child.pid() == 0);
        CHECK(child.Start(Self(), Arguments({"--child", "leave"}), Self().parent_path(), &error));
        child.Detach();
        CHECK(platform::Ticks() - began < 2000);
    }

    CHECK(!child.Start(Self().parent_path() / "missing" / "python", {}, Self().parent_path(), &error) && !error.empty());
    ito::PythonBackend backend(Self().parent_path(), Self().parent_path() / "nothing here");
    CHECK(!backend.Start({"status"}, &error) && error.find(kInterpreter) != std::string::npos);
}

// Starts this program again so that it keeps the output open after its parent has ended.
bool LeaveSleeper() {
#ifdef _WIN32
    std::wstring command = ito::CommandLine({Self().wstring(), L"--child", L"sleep"});
    STARTUPINFOW startup{};
    startup.cb = sizeof startup;
    startup.dwFlags = STARTF_USESTDHANDLES;
    startup.hStdOutput = startup.hStdError = GetStdHandle(STD_OUTPUT_HANDLE);
    PROCESS_INFORMATION created{};
    if (!CreateProcessW(nullptr, command.data(), nullptr, nullptr, TRUE, CREATE_NO_WINDOW, nullptr, nullptr, &startup, &created)) return false;
    CloseHandle(created.hThread);
    CloseHandle(created.hProcess);
    return true;
#else
    std::string program = Self().string(), child = "--child", mode = "sleep";
    char* arguments[] = {program.data(), child.data(), mode.data(), nullptr};
    pid_t pid = 0;
    return posix_spawn(&pid, program.c_str(), nullptr, nullptr, arguments, environ) == 0;
#endif
}

int Child(const Lines& arguments) {
    const std::string mode = arguments.size() > 1 ? arguments[1] : std::string();
    if (mode == "echo") {
        for (size_t i = 2; i < arguments.size(); ++i) std::printf("%s\n", arguments[i].c_str());
        std::printf("no newline at the end");
        std::fflush(stdout);
        return 7;
    }
    if (mode == "sleep") {
        platform::Pause(3000);
        return 0;
    }
    if (mode == "leave") {
        std::printf("left\n");
        std::fflush(stdout);
        return LeaveSleeper() ? 5 : 1;
    }
    std::string line;
    std::getline(std::cin, line);
    std::printf("%s\n", line.c_str());
    return 4;
}

std::filesystem::path LogFolder() { return std::filesystem::temp_directory_path() / ("ito_window_log_test_" + std::to_string(platform::ProcessId())); }

// The lines of the window log without their time and process; the files are removed.
Lines TakeWindowLog() {
    Lines lines;
    std::ifstream file(LogFolder() / "launcher_window.log", std::ios::binary);
    for (std::string line; std::getline(file, line);) {
        const size_t text = line.find(": ");
        lines.push_back(text == std::string::npos ? line : line.substr(text + 2));
        if (lines.back().ends_with('\r')) lines.back().pop_back();
    }
    file.close();
    std::error_code ignored;
    for (const char* name : {"launcher_window.log", "launcher_window.old.log"}) std::filesystem::remove(LogFolder() / name, ignored);
    std::filesystem::remove(LogFolder(), ignored);
    return lines;
}

// The position of the first line that starts so, or -1.
int Find(const Lines& lines, std::string_view start) {
    const auto found = std::find_if(lines.begin(), lines.end(), [&](const std::string& line) { return line.starts_with(start); });
    return found == lines.end() ? -1 : static_cast<int>(found - lines.begin());
}

void WindowLogTest() {
    {
        ito::WindowLog log(LogFolder(), std::chrono::milliseconds(60));
        log.Write("opened");
        log.Step("fast");
        log.Step("slow");
        std::this_thread::sleep_for(std::chrono::milliseconds(300));
        log.EndStep();
        std::this_thread::sleep_for(std::chrono::milliseconds(150));
        // build.ps1 -Run writes to the file while the launcher has it open.
        std::ofstream(LogFolder() / "launcher_window.log", std::ios::binary | std::ios::app) << "x: from outside\r\n";
        log.Step("last");
    }
    const Lines lines = TakeWindowLog();
    CHECK(Find(lines, "opened") == 0 && Find(lines, "fast: done after ") == 1 && Find(lines, "slow: still running after ") == 2);
    const auto late = std::count_if(lines.begin(), lines.end(), [](const std::string& line) { return line.find("still running") != std::string::npos; });
    CHECK(late >= 1 && late <= 4);
    CHECK(Find(lines, "slow: done after ") == 2 + static_cast<int>(late) && Find(lines, "from outside") == 3 + static_cast<int>(late));
    CHECK(lines.back().starts_with("last: done after "));

    std::error_code ignored;
    std::filesystem::create_directories(LogFolder(), ignored);
    std::ofstream(LogFolder() / "launcher_window.log", std::ios::binary) << std::string(600 * 1024, 'x');
    { ito::WindowLog(LogFolder()).Write("after a full log"); }
    CHECK(std::filesystem::file_size(LogFolder() / "launcher_window.old.log", ignored) == 600 * 1024);
    CHECK(TakeWindowLog() == Lines{"after a full log"});
    { ito::WindowLog(Self() / "logs").Write("nowhere"); }  // below a file, so there is no such folder
}

struct Scene {
    const char* name;
    std::deque<Script::Answer> answers;
    Phase phase;
    std::function<void(ito::Model&)> act;
    int page = 0;
    std::function<void(ito::BugReport&)> report = {};
    std::deque<Script::Answer> reports = {};
};

std::vector<Scene> Scenes() {
    const std::string busy = "@ito\tprogress\tstage=Applying patches\tdone=120\ttotal=289\tbytes=0\tsize=0";
    const auto locate = [](ito::Model& model) { model.Locate(); };
    const auto browse = [](ito::Model& model) { model.ChooseFolder("D:\\Games"); };
    return {
        {"loading", {{{}, 0, true}}, Phase::kLoading, {}},
        {"start", {{{kNoSource, kOk}}}, Phase::kStart, {}},
        {"detecting", {{{kNoSource, kOk}}, {{}, 0, true}}, Phase::kDetecting, locate},
        {"searching", {{{kNoSource, kOk}}, {{"@ito\tprogress\tstage=Searching folders\tdone=1240\ttotal=0\tbytes=0\tsize=0"}, 0, true}}, Phase::kDetecting, browse},
        {"folder-choose", {{{kInstalledLine, kSource, kOk}}, {{kFolder, kOlder, kBroken, kOk}}}, Phase::kChoose, browse},
        {"folder-failed", {{{kInstalledLine, kSource, kOk}}, {{kNotGame}, 1}}, Phase::kInstalled, browse},
        {"no-steam", {{{kNoSource, kOk}}, {{kOk}}}, Phase::kStart, locate},
        {"choose", {{{kInstalledLine, kSource, kOk}}, {{kCandidate, kOther, kBroken, kOk}}}, Phase::kChoose, locate},
        {"ready", {{{kNoSource, kOk}}, {{kCandidate, kOk}}}, Phase::kReady, locate},
        {"ready-changing", {{{kInstalledLine, kSource, kOk}}, {{kOther, kOk}}}, Phase::kReady, locate},
        {"incompatible", {{{kSource, kOk}}, {{kIncompatible}, 1}, {{kSource, kOk}}}, Phase::kReady, [](ito::Model& model) { model.Install(); }},
        {"installing", {{{kSource, kOk}}, {{busy}, 0, true}}, Phase::kInstalling, [](ito::Model& model) { model.Install(); }},
        {"installed", {{{kInstalledLine, kSource, kOk}}}, Phase::kInstalled, {}},
        {"installed-outdated", {{{kOutdatedLine, kSource, kOk}}}, Phase::kInstalled, {}},
        {"installed-folders", {{{kOutdatedLine, kFolders, kSource, kOk}}}, Phase::kInstalled, {}},
        {"optimizing", {{{kInstalledLine, kFolders, kSource, kOk}}, {{"@ito\toptimizing", "@ito\tprogress\tstage=Preparing game scripts\tdone=0\ttotal=0\tbytes=0\tsize=0"}, 0, true}},
         Phase::kInstalling, [](ito::Model& model) { model.Reinstall(); }},
        {"preparing", {{{kOutdatedLine, kFolders, kSource, kOk}}, {{"@ito\tpreparing\treason=Mod content changed", busy}, 0, true}}, Phase::kInstalling, [](ito::Model& model) { model.Play(); }},
        {"removing", {{{kInstalledLine, kFolders, kSource, kOk}}, {{}, 0, true}}, Phase::kInstalling, [](ito::Model& model) { model.Uninstall(); }},
        {"playing", {{{kInstalledLine, kSource, kOk}}, {{}, 0, true}}, Phase::kPlaying, [](ito::Model& model) { model.Play(); }},
        {"play-failed",
         {{{kInstalledLine, kSource, kOk}},
          {{"@ito\tresult\tok=0\tkind=start\tmessage=Could not start the game.\tdetails=WinError 5%0ASee it_takes_one_001.log in the logs folder."}, 1}},
         Phase::kInstalled,
         [](ito::Model& model) { model.Play(); }},
        {"game-running", {{{kInstalledLine, kSource, kOk}}, {{"@ito\tstarted\tpid=1"}, 0, true}}, Phase::kPlaying, [](ito::Model& model) { model.Play(); }},
        {"report-empty", {{{kNoSource, kOk}}}, Phase::kStart, {}, 1},
        {"report-loading", {{{kInstalledLine, kSource, kOk}}}, Phase::kInstalled, {}, 1, {}, {{{}, 0, true}}},
        {"report", {{{kInstalledLine, kSource, kOk}}}, Phase::kInstalled, {}, 1, {}, {{{kLog3, kLog2, kSentRow, kReplied, kOk}}, {{kSentRow, kReplied, kOk}}}},
        {"report-crash", {{{kInstalledLine, kSource, kOk}}}, Phase::kInstalled, {}, 1, {}, {{{kLog2, kAttempt, kPlace2, kPlace1, kOk}}}},
        {"report-preview", {{{kInstalledLine, kSource, kOk}}}, Phase::kInstalled, {}, 1,
         [](ito::BugReport& report) {
             std::snprintf(report.description, sizeof report.description, "The companion stopped at the second fuse box.");
             report.TogglePreview();
         },
         {{{kLog3, kOk}}, {{kOk}}, {{kPrepared, kOk}}}},
        {"report-failed", {{{kInstalledLine, kSource, kOk}}}, Phase::kInstalled, {}, 1,
         [](ito::BugReport& report) {
             std::snprintf(report.description, sizeof report.description, "The companion stopped at the second fuse box.");
             report.Send();
         },
         {{{kLog3, kOk}}, {{kOk}}, {{kPrepared, kOk}}, {{kOffline}, 1}}},
        {"report-reply", {{{kInstalledLine, kSource, kOk}}}, Phase::kInstalled, {}, 1, [](ito::BugReport& report) { report.ShowNews(); },
         {{{kLog3, kSentRow, kReplied, kOk}}, {{kSentRow, kReplied, kOk}}, {{kSentRow, kRepliedSeen, kOk}}}},
        {"about", {{{kNoSource, kOk}}}, Phase::kStart, {}, 2},
        {"about-folders", {{{kInstalledLine, kFolders, kSource, kOk}}}, Phase::kInstalled, {}, 2},
        {"about-other-version", {{{kOlderInstalled, kFolders, kManualSource, kKnownSteam, kOk}}}, Phase::kInstalled, {}, 2},
        {"steam-searching", {{{kOlderInstalled, kManualSource, kOk}}, {{}, 0, true}}, Phase::kInstalled, [](ito::Model& model) { model.DetectSteam(); }},
        {"steam-found", {{{kOlderInstalled, kManualSource, kOk}}, {{kSteamCopy, kOk}}}, Phase::kInstalled, [](ito::Model& model) { model.DetectSteam(); }},
        {"steam-known", {{{kOlderInstalled, kManualSource, kKnownSteam, kOk}}}, Phase::kInstalled, {}},
        {"admin-setting", {{{kOlderInstalled, kManualSource, kOk}}, {{kAdminSetting}, 1}}, Phase::kInstalled, [](ito::Model& model) { model.Play(); }},
        {"admin-setting-all-users", {{{kOlderInstalled, kManualSource, kKnownSteam, kOk}}, {{kAdminSetting + "\tall_users=1"}, 1}}, Phase::kInstalled,
         [](ito::Model& model) { model.Play(); }},
    };
}

// The overflow of the page's scrolling body, in pixels.
ImVec2 BodyOverflow() {
    ImVec2 overflow;
    for (const ImGuiWindow* window : ImGui::GetCurrentContext()->Windows) {
        if (window->Active && std::string_view(window->Name).find("##page_body") != std::string_view::npos)
            overflow = ImVec2(std::max(overflow.x, window->ScrollMax.x), std::max(overflow.y, window->ScrollMax.y));
    }
    return overflow;
}

struct Screen {
    int width, height;  // pixels
    float scale;
};

std::string Named(const std::string& name, const Screen& screen) {
    return name + " " + std::to_string(screen.width) + "x" + std::to_string(screen.height) + " at " + std::to_string(static_cast<int>(std::lround(screen.scale * 100))) + "%";
}

struct Stage {
    int frame;  // from 1
    ito::Host& host;
    ito::Model& model;
    ito::BugReport& report;
    trg::Launcher& launcher;
};

// The whole launcher in a hidden window of the dummy driver, until `step` answers true.
struct Session {
    Script script, reports;
    Screens screens;
    std::vector<std::string> urls, revealed;
    Screen screen{1080, 730, 1.0f};
    bool rasterize = false, rest = false;  // rest: drawn at the launcher's own pace
    std::string settings;  // launcher.ini before and after
    ito::WindowLog* log = nullptr;
    std::function<std::unique_ptr<trg::update::UpdateController>()> updates;
    bool gaming_mode = false;
    std::function<void(ito::Host&)> opened;

    void Run(const std::function<bool(Stage&)>& step) {
        SDL_SetHint(SDL_HINT_VIDEO_DRIVER, "dummy");
        const std::filesystem::path root = std::filesystem::temp_directory_path() / ("ito_page_test_" + std::to_string(platform::ProcessId())), ini = root / "user" / "launcher.ini";
        std::error_code ignored;
        std::filesystem::create_directories(root / "user", ignored);
        if (!settings.empty()) std::ofstream(ini, std::ios::binary) << settings;
        trg::SetUrlOpener([this](const std::string& url) { urls.push_back(url); });
        ito::AppOptions options;
        options.root = root;
        auto commands = std::make_unique<ScriptedBackend>(script);
        ScriptedBackend* const backend = commands.get();
        options.backend = std::move(commands);
        options.report_backend = std::make_unique<ScriptedBackend>(reports);
        options.desktop = std::make_unique<ScriptedDesktop>(screens);
        options.software_renderer = true;
        options.log = log;
        options.version = "0.1.0";
        options.gaming_mode = gaming_mode;
        if (updates) options.updater = updates();
        options.reveal = [this](const std::string& path) { revealed.push_back(path); };
        int frame = 0;
        options.opened = [&](ito::Host& host) {
            // Still hidden here: a real window must never be shown by a test.
            if (std::string_view(SDL_GetCurrentVideoDriver()) != "dummy") {
                Fail(__FILE_NAME__, __LINE__, "the dummy video driver is not in use");
                std::exit(1);
            }
            host.rasterize = rasterize;
            host.unhurried = rest;
            // No test may show the system's folder window.
            host.show_dialog = [](void (*chosen)(void*, const char* const*, int), void* self, SDL_Window*, const char*) { chosen(self, nullptr, 0); };
            if (opened) opened(host);
            if (screen.width) SDL_SetWindowSize(SDL_GetRenderWindow(host.renderer()), screen.width, screen.height);
        };
        options.after_frame = [&](ito::Host& host, ito::Model& model, ito::BugReport& report, trg::Launcher& launcher) {
            // The dummy display reports a scale of 1; the page scales with the fonts alone.
            ImGui::GetStyle().FontScaleMain = screen.scale;
            Stage stage{++frame, host, model, report, launcher};
            if (!rest) host.Wake();
            const bool done = step(stage) || frame >= 2500;
            CHECK(frame < 2500);
            // A running installation would ask before closing.
            if (done && model.phase() == Phase::kInstalling) model.Cancel();
            if (done && model.uninstalling()) backend->End({kOk}, 0);
            return done;
        };
        std::string error;
        const bool opened = ito::RunApp(std::move(options), &error);
        CHECK(opened);
        if (!opened) std::printf("  %s\n", error.c_str());
        trg::SetUrlOpener({});
        std::ifstream left(ini, std::ios::binary);
        settings.assign(std::istreambuf_iterator<char>(left), {});
        left.close();
        std::filesystem::remove(ini, ignored);
        std::filesystem::remove(root / "user", ignored);
        std::filesystem::remove(root, ignored);
    }
};

void Press(ito::Host& host, SDL_Keycode key) {
    for (const bool down : {true, false}) {
        SDL_Event event{};
        event.type = down ? SDL_EVENT_KEY_DOWN : SDL_EVENT_KEY_UP;
        event.key.windowID = SDL_GetWindowID(SDL_GetRenderWindow(host.renderer()));
        event.key.key = key;
        event.key.scancode = SDL_GetScancodeFromKey(key, nullptr);
        event.key.down = down;
        SDL_PushEvent(&event);
    }
}

std::string FocusedWindow() {
    const ImGuiContext& g = *ImGui::GetCurrentContext();
    return g.NavWindow ? g.NavWindow->Name : "";
}

ImRect FocusedRect() {
    const ImGuiContext& g = *ImGui::GetCurrentContext();
    return g.NavWindow ? ImGui::WindowRectRelToAbs(g.NavWindow, g.NavWindow->NavRectRel[0]) : ImRect();
}

const ImGuiWindow* ShownWindow(std::string_view name) {
    for (const ImGuiWindow* window : ImGui::GetCurrentContext()->Windows) {
        const std::string_view path = window->Name;
        if (window->Active && path.substr(path.rfind('/') + 1).starts_with(name)) return window;
    }
    return nullptr;
}

// Nothing scrolls sideways or is drawn past the right edge of the page or of an open report.
void CheckWidth() {
    for (const auto& [name, what] : {std::pair("##page_body", "the page"), std::pair("##details", "the open report")}) {
        const ImGuiWindow* const window = ShownWindow(name);
        if (!window) continue;
        char found[160];
        if (window->ScrollMax.x > 0.0f) {
            std::snprintf(found, sizeof found, "%s scrolls sideways: expected 0 px, found %.1f px", what, window->ScrollMax.x);
            Fail(__FILE_NAME__, __LINE__, found);
        }
        if (window->DC.CursorMaxPos.x > window->InnerRect.Max.x + 0.5f) {
            std::snprintf(found, sizeof found, "%s is cut on the right: expected content up to x=%.1f, found x=%.1f", what, window->InnerRect.Max.x, window->DC.CursorMaxPos.x);
            Fail(__FILE_NAME__, __LINE__, found);
        }
    }
}

// Each scene has to have reached what its name says, or its layout was never checked.
void CheckReportScene(std::string_view scene, const ito::BugReport& report) {
    CHECK(report.loading() == (scene == "report-loading"));
    if (scene == "report") CHECK(report.logs().size() == 2 && report.sent().size() == 2);
    if (scene == "report-crash") CHECK(report.log() && report.log()->crash);
    if (scene == "report-preview") CHECK(report.preview() != nullptr);
    if (scene == "report-failed") CHECK(report.stage() == ito::BugReport::Stage::kFailed);
    if (scene != "report-reply") return;
    CHECK(report.details() == "ITB-BBBBBB" && report.sent().size() == 2);
    const ImGuiWindow* const page = ShownWindow("##page_body");
    const ImGuiWindow* const card = ShownWindow("##details");
    CHECK(page && card);
    if (page && card && (card->Pos.y < page->InnerRect.Min.y - 1.0f || card->Pos.y >= page->InnerRect.Max.y)) {
        char found[160];
        std::snprintf(found, sizeof found, "the open report is not in view: expected its top from y=%.0f to y=%.0f, found y=%.0f", page->InnerRect.Min.y, page->InnerRect.Max.y, card->Pos.y);
        Fail(__FILE_NAME__, __LINE__, found);
    }
}

// Above the smallest window every page fits; the first screens are the default size at 100, 150 and 225 percent.
const std::vector<Screen> kWindows = {{1080, 730, 1.0f}, {1620, 1095, 1.5f}, {2430, 1643, 2.25f}, {900, 560, 1.0f}, {1350, 850, 1.5f}, {2560, 1400, 1.0f}, {2025, 1260, 2.25f}};
// Whole screens: the Steam Deck's, its external displays and common monitors.
const std::vector<Screen> kDisplays = {{1280, 800, 1.0f}, {1280, 720, 1.0f}, {1366, 768, 1.0f}, {1920, 1080, 1.0f}, {1920, 1080, 1.5f}, {2560, 1440, 1.5f}, {3840, 2160, 2.25f}, {3440, 1440, 1.0f}, {2560, 1080, 1.0f}};

// The Bug Report page is longer than the window and scrolls; it is drawn by a test of its own.
void PageTest(const std::filesystem::path& images, bool reports, const std::vector<Screen>& screens) {
    for (const Screen& screen : screens) {
        const bool small = static_cast<float>(screen.width) < 1080.0f * screen.scale || static_cast<float>(screen.height) < 730.0f * screen.scale;
        for (Scene& scene : Scenes()) {
            if ((scene.page == 1) != reports) continue;
            const unsigned long long began = platform::Ticks();
            const Case scoped(Named(std::string("page ") + scene.name, screen));
            Session session;
            session.script.answers = scene.answers;
            session.reports.answers = scene.reports;
            session.screen = screen;
            session.rasterize = !images.empty() || screen.width <= 1080;
            session.Run([&](Stage& stage) {
                if (stage.frame == 1) stage.launcher.GoToPage(scene.page);
                if (stage.frame == 3 && scene.act) scene.act(stage.model);
                if (stage.frame == 6 && scene.report) scene.report(stage.report);
                if (stage.frame < (reports ? 12 : 7)) return false;
                CHECK(stage.model.phase() == scene.phase);
                CHECK(stage.launcher.page() == scene.page);
                CHECK(stage.launcher.config().sponsor.icon != ImTextureID{});
                CheckWidth();
                if (reports) CheckReportScene(scene.name, stage.report);
                const float overflow = BodyOverflow().y / screen.scale, allowed = small ? 170.0f : 0.0f;
                if (!reports && scene.page != 2 && overflow > allowed) {  // About scrolls by design
                    char found[160];
                    std::snprintf(found, sizeof found, "the page is too tall: expected at most %.0f units to scroll, found %.0f", allowed, overflow);
                    Fail(__FILE_NAME__, __LINE__, found);
                }
                if (!images.empty()) {
                    if (SDL_Surface* surface = SDL_GetWindowSurface(SDL_GetRenderWindow(stage.host.renderer()))) {
                        const std::string file = std::string(scene.name) + "_" + std::to_string(screen.width) + "x" + std::to_string(screen.height) + ".bmp";
                        SDL_SaveBMP(surface, platform::Utf8(images / file).c_str());
                    }
                }
                return true;
            });
            if (verbose) std::printf("  %s %dx%d: %llu ms\n", scene.name, screen.width, screen.height, platform::Ticks() - began);
            CHECK(session.urls.empty());
        }
    }
}

// Tab goes through the sidebar, the page and the footer; Enter presses what is focused.
void KeyboardTest() {
    for (const Screen& screen : {Screen{1080, 730, 1.0f}, Screen{1350, 850, 1.5f}}) {
        const Case scoped(Named("Tab order", screen));
        Session session;
        session.script.answers = {{{kNoSource, kOk}}, {{kCandidate, kOk}}, {{}, 0, true}};
        session.screen = screen;
        std::vector<std::string> order;
        std::vector<ImRect> rects;
        session.Run([&](Stage& stage) {
            if (stage.frame < 8 || stage.frame % 4) return false;
            if (!order.empty() || stage.frame > 8) {
                order.push_back(FocusedWindow());
                rects.push_back(FocusedRect());
            }
            if (order.size() == 8) return true;
            Press(stage.host, SDLK_TAB);
            return false;
        });
        int sidebar = 0, body = 0, footer = 0;
        for (const std::string& name : order) {
            if (name.find("##sidebar") != std::string::npos) ++sidebar;
            else if (name.find("##page_body") != std::string::npos) ++body;
            else ++footer;
        }
        CHECK(sidebar == 3 && body >= 2 && footer >= 2);
        if (sidebar != 3 || body < 2 || footer < 2) {
            for (size_t i = 0; i < order.size(); ++i) std::printf("  %s %.0f,%.0f\n", order[i].c_str(), rects[i].Min.x, rects[i].Min.y);
        }
        for (const ImRect& rect : rects) CHECK(rect.Min.x >= 0 && rect.Min.y >= 0 && rect.Max.x <= static_cast<float>(screen.width) && rect.Max.y <= static_cast<float>(screen.height));
        CHECK(session.script.commands.size() == 1 && session.urls.empty());
    }

    // The sponsor button is in the footer of every page and opens its page only when pressed.
    for (const int page : {0, 1, 2}) {
        const Case scoped("sponsor button on page " + std::to_string(page));
        Session session;
        session.script.answers = {{{kInstalledLine, kSource, kOk}}};
        int tabs = 0;
        bool pressed = false;
        session.Run([&](Stage& stage) {
            if (stage.frame == 1) stage.launcher.GoToPage(page);
            if (stage.frame < 8 || stage.frame % 4) return false;
            if (pressed) return true;
            if (tabs > 0 && FocusedWindow() == "##trg_launcher") {
                CHECK(session.urls.empty());
                pressed = true;
                Press(stage.host, SDLK_RETURN);
                return false;
            }
            if (++tabs > 30) return true;
            Press(stage.host, SDLK_TAB);
            return false;
        });
        CHECK(session.urls == std::vector<std::string>{ito::kSponsorUrl} && session.script.commands.size() == 1);
    }

    // Enter plays on the Play page only; Escape goes back to it from the others, and quits there.
    Session keys;
    keys.script.answers = {{{kInstalledLine, kSource, kOk}}, {{}, 0, true}};
    keys.Run([&](Stage& stage) {
        if (stage.frame == 2) stage.launcher.GoToPage(2);
        if (stage.frame == 6) Press(stage.host, SDLK_RETURN);
        if (stage.frame == 10) {
            CHECK(keys.script.commands.size() == 1 && stage.launcher.page() == 2);
            Press(stage.host, SDLK_ESCAPE);
        }
        if (stage.frame == 14) {
            CHECK(stage.launcher.page() == 0 && keys.script.commands.size() == 1);
            Press(stage.host, SDLK_RETURN);
        }
        if (stage.frame == 18) {
            CHECK(keys.script.commands.size() == 2 && stage.model.phase() == Phase::kPlaying);
            Press(stage.host, SDLK_ESCAPE);
        }
        CHECK(stage.frame < 40);
        return stage.frame >= 40;
    });
    CHECK(keys.script.detached == 1);

    // Before an installation Enter presses the page's main button, without looking for it with Tab.
    Session first;
    first.script.answers = {{{kNoSource, kOk}}, {{}, 0, true}};
    first.Run([&](Stage& stage) {
        if (stage.frame == 6) Press(stage.host, SDLK_RETURN);
        return stage.frame == 14;
    });
    CHECK((first.script.commands == std::vector<Lines>{{"status"}, {"detect"}}));
}

// A controller of SDL's own making: its buttons take the same way as those of a real one.
class Controller {
public:
    Controller() {
        SDL_VirtualJoystickDesc desc;
        SDL_INIT_INTERFACE(&desc);
        desc.type = SDL_JOYSTICK_TYPE_GAMEPAD;
        desc.naxes = SDL_GAMEPAD_AXIS_COUNT;
        desc.nbuttons = SDL_GAMEPAD_BUTTON_COUNT;
        desc.name = "Test controller";
        id_ = SDL_AttachVirtualJoystick(&desc);
        joystick_ = id_ ? SDL_OpenJoystick(id_) : nullptr;
        if (!joystick_) Fail(__FILE_NAME__, __LINE__, std::string("no virtual controller: ") + SDL_GetError());
    }
    Controller(const Controller&) = delete;
    Controller& operator=(const Controller&) = delete;
    void Set(SDL_GamepadButton button, bool down) { SDL_SetJoystickVirtualButton(joystick_, button, down); }

private:
    SDL_JoystickID id_ = 0;
    SDL_Joystick* joystick_ = nullptr;  // SDL closes it with the window
};

// Presses one button for two frames and lets go for two; `Step` once each frame.
class Presses {
public:
    void Push(SDL_GamepadButton button) { button_ = button, left_ = 4; }
    bool Step(Controller& controller) {  // true when nothing is pressed any more
        if (!left_) return true;
        if (left_ == 4) controller.Set(button_, true);
        if (left_ == 2) controller.Set(button_, false);
        return --left_ == 0;
    }

private:
    SDL_GamepadButton button_ = SDL_GAMEPAD_BUTTON_INVALID;
    int left_ = 0;
};

bool FocusedLabel(const char* label) {
    ImGuiWindow* const window = ImGui::GetCurrentContext()->NavWindow;
    return window && ImGui::GetCurrentContext()->NavId == ImHashStr(label, 0, window->ID);
}

ImGuiID FocusedItem() {
    const ImGuiContext& g = *ImGui::GetCurrentContext();
    return g.NavId;
}

// Everything Tab stops at must be within reach of the D-pad, wherever it starts.
void ControllerReachTest() {
    const std::set<std::string_view> shown = {"start", "choose", "ready", "installed", "installed-folders", "play-failed", "steam-known", "admin-setting", "report", "report-failed", "report-reply", "about", "about-folders", "about-other-version"};
    constexpr SDL_GamepadButton kWays[] = {SDL_GAMEPAD_BUTTON_DPAD_DOWN, SDL_GAMEPAD_BUTTON_DPAD_RIGHT, SDL_GAMEPAD_BUTTON_DPAD_UP, SDL_GAMEPAD_BUTTON_DPAD_LEFT};
    for (Scene& scene : Scenes()) {
        if (!shown.contains(scene.name)) continue;
        const Case scoped(std::string("controller on ") + scene.name);
        Session session;
        session.script.answers = scene.answers;
        session.reports.answers = scene.reports;
        session.screen = {1280, 800, 1.0f};
        std::unique_ptr<Controller> controller;
        Presses presses;
        std::map<ImGuiID, std::string> tabs;
        const auto where = [] {
            const ImRect at = FocusedRect();
            char text[80];
            std::snprintf(text, sizeof text, " at %.0f,%.0f to %.0f,%.0f", at.Min.x, at.Min.y, at.Max.x, at.Max.y);
            return FocusedWindow() + text;
        };
        std::map<ImGuiID, std::array<ImGuiID, 4>> found;  // where each way leads; 0: not tried
        ImGuiID from = 0;
        int way = -1, repeated = 0, pressed = 0, tabbed = 0;
        session.opened = [&](ito::Host&) { controller = std::make_unique<Controller>(); };
        session.Run([&](Stage& stage) {
            if (stage.frame == 1) stage.launcher.GoToPage(scene.page);
            if (stage.frame == 3 && scene.act) scene.act(stage.model);
            if (stage.frame == 6 && scene.report) scene.report(stage.report);
            if (stage.frame < 16) return false;
            if (repeated < 3) {
                if (stage.frame % 3) return false;
                if (const ImGuiID item = stage.frame > 18 ? FocusedItem() : 0; item && !tabs.emplace(item, where()).second) ++repeated;
                Press(stage.host, SDLK_TAB);
                tabbed = stage.frame;
                return false;
            }
            if (!presses.Step(*controller) || stage.frame < tabbed + 4) return false;
            if (ImGui::IsAnyItemActive()) return presses.Push(SDL_GAMEPAD_BUTTON_EAST), false;  // Tab began to write in a text box
            const ImGuiID now = FocusedItem();
            if (!now) return presses.Push(kWays[0]), ++pressed > 400;
            if (from && way >= 0) found[from][static_cast<size_t>(way)] = now;
            // The nearest item with a way that was not tried yet.
            std::map<ImGuiID, int> first{{now, -1}};
            std::deque<ImGuiID> queue{now};
            int next = -1;
            while (!queue.empty() && next < 0) {
                const ImGuiID item = queue.front();
                queue.pop_front();
                std::array<ImGuiID, 4>& ways = found[item];
                for (int i = 0; i < 4 && next < 0; ++i) {
                    const ImGuiID there = ways[static_cast<size_t>(i)];
                    if (!there) next = item == now ? i : first[item];
                    else if (first.emplace(there, item == now ? i : first[item]).second) queue.push_back(there);
                }
            }
            if (next < 0 || ++pressed > 400) return true;
            from = now, way = next;
            presses.Push(kWays[next]);
            return false;
        });
        CHECK(tabs.size() >= 4 && pressed <= 400);
        for (const auto& [item, window] : tabs) {
            if (!found.contains(item)) Fail(__FILE_NAME__, __LINE__, "the D-pad cannot reach an item that Tab reaches, in " + window);
        }
    }
}

// A closes nothing by itself: it presses what is focused. Start plays.
void ControllerActionTest() {
    {
        const Case scoped("the first installation");
        Session session;
        session.script.answers = {{{kNoSource, kOk}}, {{kCandidate, kOk}}, {{}, 0, true}};
        session.screen = {1280, 800, 1.0f};
        std::unique_ptr<Controller> controller;
        Presses presses;
        session.opened = [&](ito::Host&) { controller = std::make_unique<Controller>(); };
        session.Run([&](Stage& stage) {
            presses.Step(*controller);
            if (stage.frame == 10 || stage.frame == 30) presses.Push(SDL_GAMEPAD_BUTTON_SOUTH);
            return stage.frame == 50;
        });
        CHECK(session.script.commands.size() >= 3 && session.script.commands[1] == Lines{"detect"} && session.script.commands[2].front() == "install");
    }
    {
        const Case scoped("Start presses the main button while something else is focused");
        Session session;
        session.script.answers = {{{kNoSource, kOk}}, {{kCandidate, kOk}}};
        session.screen = {1280, 800, 1.0f};
        std::unique_ptr<Controller> controller;
        Presses presses;
        session.opened = [&](ito::Host&) { controller = std::make_unique<Controller>(); };
        session.Run([&](Stage& stage) {
            presses.Step(*controller);
            if (stage.frame == 10) presses.Push(SDL_GAMEPAD_BUTTON_DPAD_UP);
            if (stage.frame == 20) {
                CHECK(FocusedItem() != 0 && ImGui::GetIO().NavVisible);
                presses.Push(SDL_GAMEPAD_BUTTON_START);
            }
            return stage.frame == 30;
        });
        CHECK(session.script.commands.size() == 2 && session.script.commands.back() == Lines{"detect"});
    }
    {
        const Case scoped("Start plays, and a question is answered");
        Session session;
        session.script.answers = {{{kInstalledLine, kSource, kOk}}, {{"@ito\tpreparing\treason=Mod content changed"}, 0, true}};
        session.screen = {1280, 800, 1.0f};
        std::unique_ptr<Controller> controller;
        Presses presses;
        session.opened = [&](ito::Host&) { controller = std::make_unique<Controller>(); };
        session.Run([&](Stage& stage) {
            presses.Step(*controller);
            if (stage.frame == 10) presses.Push(SDL_GAMEPAD_BUTTON_START);
            if (stage.frame == 20) {
                CHECK(session.script.commands.size() == 2 && session.script.commands.back().front() == "play");
                SDL_Event close{};
                close.type = SDL_EVENT_WINDOW_CLOSE_REQUESTED;
                close.window.windowID = SDL_GetWindowID(SDL_GetRenderWindow(stage.host.renderer()));
                SDL_PushEvent(&close);
            }
            if (stage.frame == 30) {
                CHECK(ImGui::IsPopupOpen(nullptr, ImGuiPopupFlags_AnyPopupId | ImGuiPopupFlags_AnyPopupLevel));
                presses.Push(SDL_GAMEPAD_BUTTON_SOUTH);  // Keep Installing
            }
            if (stage.frame == 40) CHECK(!ImGui::IsPopupOpen(nullptr, ImGuiPopupFlags_AnyPopupId | ImGuiPopupFlags_AnyPopupLevel) && stage.model.phase() == Phase::kInstalling);
            return stage.frame == 40;
        });
    }
}

void GamingModeTest() {
    for (const bool gaming : {true, false}) {
        const Case scoped(gaming ? "Gaming Mode" : "desktop");
        Session session;
        session.gaming_mode = gaming;
        session.script.answers = {{{kInstalledLine, kSource, kOk}}, {{"@ito\tstarted\tpid=77"}, 0, true}};
        if (!gaming) session.screens.windows.clear();  // the window would be minimized, and no frame drawn
        const std::string settings = session.settings = "sound=1\n";
        std::unique_ptr<Controller> controller;
        Presses presses;
        session.opened = [&](ito::Host& host) {
            controller = std::make_unique<Controller>();
            CHECK(((SDL_GetWindowFlags(SDL_GetRenderWindow(host.renderer())) & SDL_WINDOW_FULLSCREEN) != 0) == gaming);
        };
        int page = -1;
        session.Run([&](Stage& stage) {
            presses.Step(*controller);
            if (stage.frame == 5) stage.model.Play();
            if (stage.frame == 12) {
                CHECK(stage.model.game_running());
                page = stage.launcher.page();
                Press(stage.host, SDLK_ESCAPE);
            }
            if (stage.frame == 16) presses.Push(SDL_GAMEPAD_BUTTON_SOUTH);
            if (stage.frame == 24 && gaming) {
                // The buttons belong to the game: nothing was pressed or closed here, and the window is still there for its return.
                CHECK(stage.launcher.page() == page && session.script.commands.size() == 2 && !stage.host.State().minimized);
            }
            return stage.frame >= 26 && (!gaming || !session.screens.brought.empty()) && stage.frame % 10 == 0;
        });
        CHECK(session.script.commands.size() == 2);
        if (gaming) CHECK(session.settings == settings && !session.screens.brought.empty());
    }
}

// Where the desktop has no folder window, and always in Gaming Mode, the launcher shows its own.
void FolderWindowTest() {
    const std::filesystem::path home = std::filesystem::temp_directory_path() / ("ito_folder_test_" + std::to_string(platform::ProcessId()));
    std::error_code ignored;
    std::filesystem::create_directories(home / "Games" / "It Takes Two", ignored);
    const char* const old = std::getenv("HOME");
    const std::string kept = old ? old : "";
    platform::SetVariable("HOME", platform::Utf8(home).c_str());
    for (const bool gaming : {true, false}) {
        const Case scoped(gaming ? "Gaming Mode" : "a desktop without a folder window");
        Session session;
        session.gaming_mode = gaming;
        session.screen = {1280, 800, 1.0f};
        session.script.answers = {{{kNoSource, kOk}}, {{kCandidate, kOk}}};
        std::unique_ptr<Controller> controller;
        Presses presses;
        session.opened = [&](ito::Host&) { controller = std::make_unique<Controller>(); };
        const auto popup = [] {
            const ImGuiContext& g = *ImGui::GetCurrentContext();
            return g.OpenPopupStack.Size ? g.OpenPopupStack[0].Window : nullptr;
        };
        bool browsed = false, sent = false;
        int answered = 0;
        session.Run([&](Stage& stage) {
            const bool still = presses.Step(*controller);
            if (stage.frame < 8 || !still) return false;
            if (answered) return stage.frame > answered + 8;
            if (!browsed) {
                // "Browse Game Folder" stands beside the main button of the first page.
                browsed = FocusedLabel("Browse Game Folder");
                presses.Push(browsed ? SDL_GAMEPAD_BUTTON_SOUTH : SDL_GAMEPAD_BUTTON_DPAD_RIGHT);
                return stage.frame > 200;
            }
            const ImGuiWindow* const window = popup();
            if (!window) return stage.frame > 400;
            const ImRect area = window->Rect();
            CHECK(area.Min.x >= 0.0f && area.Min.y >= 0.0f && area.Max.x <= 1280.0f && area.Max.y <= 800.0f);
            if (!sent) {
                // Up and down stay in the lists; the button lies below them.
                sent = FocusedLabel("Select this folder");
                presses.Push(sent ? SDL_GAMEPAD_BUTTON_SOUTH : SDL_GAMEPAD_BUTTON_DPAD_DOWN);
                return stage.frame > 400;
            }
            answered = stage.frame;
            return false;
        });
        CHECK(sent && session.script.commands.size() == 2);
        CHECK((session.script.commands.back() == Lines{"detect", "--game", platform::Utf8(std::filesystem::weakly_canonical(home))}));
    }
    {
        const Case scoped("A opens, B goes up, Start selects");
        Session session;
        session.gaming_mode = true;
        session.screen = {1280, 720, 1.0f};
        session.script.answers = {{{kNoSource, kOk}}, {{kCandidate, kOk}}, {{kCandidate, kOk}}};
        std::unique_ptr<Controller> controller;
        Presses presses;
        session.opened = [&](ito::Host&) { controller = std::make_unique<Controller>(); };
        const SDL_GamepadButton buttons[] = {SDL_GAMEPAD_BUTTON_DPAD_RIGHT, SDL_GAMEPAD_BUTTON_SOUTH, SDL_GAMEPAD_BUTTON_SOUTH, SDL_GAMEPAD_BUTTON_SOUTH, SDL_GAMEPAD_BUTTON_EAST, SDL_GAMEPAD_BUTTON_START};
        size_t next = 0;
        session.Run([&](Stage& stage) {
            const bool still = presses.Step(*controller);
            if (stage.frame < 8 || !still || stage.frame % 8) return false;
            if (next == std::size(buttons)) return true;
            presses.Push(buttons[next++]);
            return false;
        });
        CHECK(session.script.commands.size() == 2 && (session.script.commands.back() == Lines{"detect", "--game", platform::Utf8(std::filesystem::weakly_canonical(home) / "Games")}));
    }
    platform::SetVariable("HOME", kept.c_str());
    std::filesystem::remove_all(home, ignored);
}

// Installation help until the mod is there, playing help from then on, never both.
void HelpTest() {
    for (Scene& scene : Scenes()) {
        const Case scoped(std::string("page ") + scene.name);
        Fixture f(scene.answers);
        f.Open();
        if (scene.act) scene.act(f.model);
        f.Settle();
        const bool ready = (f.model.phase() == Phase::kInstalled || f.model.phase() == Phase::kPlaying) && !f.model.failure();
        const bool nothing = f.model.phase() == Phase::kLoading || (f.model.failure() && f.model.installed()) || f.model.finding_steam() || f.model.steam_offer();
        const ito::Help expected = nothing ? ito::Help::kNone : ready ? ito::Help::kPlay : ito::Help::kInstall;
        CHECK(f.model.help() == expected);
        CHECK(!f.model.can_play() || f.model.help() == ito::Help::kPlay);
    }
}

// Enter on the alert shows the executable's folder; the recorder stands in for Explorer.
void RevealTest() {
    Session session;
    session.script.answers = {{{kOlderInstalled, kManualSource, kOk}}, {{kAdminSetting}, 1}};
    session.Run([&](Stage& stage) {
        if (stage.frame == 3) stage.model.Play();
        if (stage.frame == 10) Press(stage.host, SDLK_RETURN);
        return stage.frame == 18;
    });
    CHECK(session.revealed == std::vector<std::string>{kManualExe} && session.script.commands.size() == 2);
}

// The page reads the logs when it is shown, and again after a failure while it is in view; a lasting failure does not repeat it.
void ReportFromFailureTest() {
    Session session;
    session.script.answers = {{{kNoSource, kOk}}, {{kOk}}};
    session.reports.answers = {{{kLog3, kOk}}, {{kOk}}, {{kAttempt, kLog3, kOk}}};
    session.Run([&](Stage& stage) {
        if (stage.frame == 2) {
            CHECK(session.reports.commands.empty());
            stage.launcher.GoToPage(1);
        }
        if (stage.frame == 10) {
            CHECK((session.reports.commands == std::vector<Lines>{{"report-sources"}, {"report-refresh"}}) && stage.report.log()->name == "it_takes_one_003.log");
            stage.model.Locate();
        }
        if (stage.frame == 26) CHECK(stage.model.failure().has_value() && stage.report.log()->name == "launcher_009.log");
        return stage.frame == 26;
    });
    CHECK(session.reports.commands.size() == 3 && session.reports.commands.back() == Lines{"report-sources"});
}

// Whether the button of a trg row has the focus: its ID is made of its table's, the row's and its own label.
bool RowButtonFocused(const char* row, const char* button) {
    ImGuiContext& g = *ImGui::GetCurrentContext();
    for (int i = 0; i < g.Tables.GetMapSize(); ++i) {
        const ImGuiTable* const table = g.Tables.TryGetMapData(i);
        if (table && g.NavId == ImHashStr(button, 0, ImHashStr(row, 0, table->ID))) return true;
    }
    return false;
}

// Typing, Tab, Escape and the draft across pages, with the keyboard alone.
void ReportKeyboardTest() {
    const auto type = [](ito::Host& host, const char* text) {
        SDL_Event event{};
        event.type = SDL_EVENT_TEXT_INPUT;
        event.text.windowID = SDL_GetWindowID(SDL_GetRenderWindow(host.renderer()));
        event.text.text = text;
        SDL_PushEvent(&event);
    };
    Session session;
    session.script.answers = {{{kInstalledLine, kSource, kOk}}};
    session.reports.answers = {{{kLog3, kLog2, kOk}}, {{kOk}}, {{kLog3, kLog2, kOk}}, {{kPrepared, kOk}}, {{kFiled, kSentRow, kOk}}};
    int tabs = 0;
    session.Run([&](Stage& stage) {
        ito::BugReport& report = stage.report;
        const std::string_view text = report.description;
        if (stage.frame == 1) stage.launcher.GoToPage(1);
        if (stage.frame == 8) report.Send();  // an empty report takes the player to the description
        if (stage.frame == 12) {
            CHECK(report.too_short() && !report.sending() && ImGui::GetIO().WantTextInput);
            type(stage.host, "A caixa de fus\xC3\xADveis");
        }
        if (stage.frame == 14) Press(stage.host, SDLK_RETURN);
        if (stage.frame == 16) type(stage.host, "n\xC3\xA3o liga");
        if (stage.frame == 20) {
            CHECK(text == "A caixa de fus\xC3\xADveis\nn\xC3\xA3o liga" && !report.too_short());
            Press(stage.host, SDLK_ESCAPE);
        }
        if (stage.frame == 24) {
            CHECK(text == "A caixa de fus\xC3\xADveis\nn\xC3\xA3o liga" && stage.launcher.page() == 1 && !ImGui::GetIO().WantTextInput);
            stage.launcher.GoToPage(2);
        }
        if (stage.frame == 28) stage.launcher.GoToPage(1);
        if (stage.frame == 34) CHECK(text.ends_with("liga") && report.log()->name == "it_takes_one_003.log");
        if (stage.frame < 40 || stage.frame % 4) return false;
        if (report.stage() == ito::BugReport::Stage::kSent) return true;
        // Tab goes through every control to the button that sends.
        if (++tabs > 40) return true;
        Press(stage.host, RowButtonFocused("Send report", "Send report") ? SDLK_RETURN : SDLK_TAB);
        return false;
    });
    CHECK(tabs > 4 && tabs < 40 && session.reports.commands.size() >= 5 && session.reports.commands[4] == (Lines{"report-send", "--digest=d1"}));
}

struct Usage {
    int frames = 0;
    double cpu_ms = 0.0;
};

// One second at rest after the launcher opened; `continuous` draws all the time, as it did before.
Usage Rest(bool continuous) {
    Session session;
    session.script.answers = {{{kInstalledLine, kSource, kOk}}};
    session.rasterize = session.rest = true;
    Usage usage;
    unsigned long long from = 0, start = platform::Ticks();
    double before = 0.0;
    session.Run([&](Stage& stage) {
        if (continuous) stage.host.Wake();
        const unsigned long long now = platform::Ticks();
        if (!from) {
            if (now - start > 1300) from = now, before = platform::ThreadCpuMs();
            return false;
        }
        ++usage.frames;
        if (now - from < 2000) return false;
        usage.cpu_ms = platform::ThreadCpuMs() - before;
        return true;
    });
    CHECK(session.script.commands == std::vector<Lines>{{"status"}} && session.reports.commands.empty() && session.urls.empty());
    return usage;
}

void RestTest() {
    const Usage before = Rest(true), after = Rest(false);
    std::printf("  two seconds at rest, software renderer, 1080x730: %d frames and %.0f ms of CPU drawing all the time, %d frames and %.0f ms now\n", before.frames, before.cpu_ms,
                after.frames, after.cpu_ms);
    // How often it draws all the time depends on what the processor has left, so that only has to be far beyond the limit at rest.
    constexpr int kMostAtRest = 6;
    CHECK(after.frames >= 3 && after.frames <= kMostAtRest);
    CHECK(before.frames > kMostAtRest * 2 && before.frames <= 125 && before.cpu_ms > after.cpu_ms * 2.0);

    // A running command keeps its progress moving; a game that runs does not.
    for (const bool game : {false, true}) {
        Session session;
        session.script.answers = game ? std::deque<Script::Answer>{{{kInstalledLine, kSource, kOk}}, {{"@ito\tstarted\tpid=1"}, 0, true}}
                                      : std::deque<Script::Answer>{{{kSource, kOk}}, {{"@ito\tprogress\tstage=x\tdone=1\ttotal=2\tbytes=0\tsize=0"}, 0, true}};
        session.rest = true;
        unsigned long long from = 0;
        int frames = 0;
        session.Run([&](Stage& stage) {
            if (stage.frame == 3) game ? stage.model.Play() : stage.model.Install();
            if (stage.frame < 4) return false;
            const unsigned long long now = platform::Ticks();
            if (!from) from = now;
            if (now - from > 700) ++frames;
            return now - from > 1700;
        });
        CHECK(game ? frames <= 5 : frames >= 15 && frames <= 40);
    }
}

// Windows holds the loop while the window is moved or resized; it is drawn from the event then.
void LiveResizeTest() {
    SDL_SetHint(SDL_HINT_VIDEO_DRIVER, "dummy");
    ito::Host host;
    std::string error;
    CHECK(host.Open("test", std::nullopt, true, &error) && std::string_view(SDL_GetCurrentVideoDriver()) == "dummy");
    int drawn = 0;
    host.SetLiveDraw([&] { ++drawn; });
    SDL_Event event{};
    event.type = SDL_EVENT_WINDOW_EXPOSED;
    SDL_PushEvent(&event);
    CHECK(drawn == 0);
    event.window.data1 = 1;
    for (int i = 0; i < 50; ++i) SDL_PushEvent(&event);
    CHECK(drawn >= 1 && drawn <= 3);
}

// The window's size and place are written only after the player changed them.
void SavedWindowTest() {
    const std::string chosen = "window_x=100\nwindow_y=50\nwindow_width=1000\nwindow_height=640\nwindow_maximized=0\n";
    Session kept;
    kept.script.answers = {{{kNoSource, kOk}}};
    kept.screen = {0, 0, 1.0f};
    kept.settings = chosen;
    kept.Run([&](Stage& stage) {
        if (stage.frame == 2) CHECK(stage.host.State().rect.width() == 1000 && stage.host.State().rect.height() == 640);
        return stage.frame == 4;
    });
    CHECK(kept.settings == chosen);
    kept.Run([&](Stage& stage) {
        if (stage.frame == 2) SDL_SetWindowSize(SDL_GetRenderWindow(stage.host.renderer()), 950, 600);
        return stage.frame == 6;
    });
    CHECK(kept.settings.find("950") != std::string::npos && kept.settings.find("600") != std::string::npos);

    Session former;
    former.script.answers = {{{kNoSource, kOk}}};
    former.screen = {0, 0, 1.0f};
    former.settings = "window_x=100\nwindow_y=50\nwindow_width=820\nwindow_height=490\nwindow_maximized=0\n";
    former.Run([&](Stage& stage) {
        CHECK(stage.host.State().rect.width() > 820);
        return stage.frame == 3;
    });
}

// However the window is closed, every part of it ends and is written down, and a running game stays.
void ShutdownTest() {
    const auto close = [](Stage& stage) {
        SDL_Event event{};
        event.type = SDL_EVENT_WINDOW_CLOSE_REQUESTED;
        event.window.windowID = SDL_GetWindowID(SDL_GetRenderWindow(stage.host.renderer()));
        SDL_PushEvent(&event);
    };
    const auto escape = [](Stage& stage) { Press(stage.host, SDLK_ESCAPE); };
    struct Way {
        std::deque<Script::Answer> answers;
        std::function<void(ito::Model&)> act;
        std::function<void(Stage&)> leave;
        const char* requested;
        const char* helper;
        int killed, detached;
    };
    const Script::Answer installed{{kInstalledLine, kSource, kOk}}, hold{{}, 0, true}, game{{"@ito\tstarted\tpid=77"}, 0, true};
    const Way ways[] = {
        {{installed}, {}, close, "close requested: the window's close button; operation none", nullptr, 0, 0},
        {{installed}, {}, escape, "close requested: Escape; operation none", nullptr, 0, 0},
        {{hold}, {}, close, "close requested: the window's close button; operation status, helper PID 4321", "stopped: operation status", 1, 0},
        {{installed, hold}, [](ito::Model& model) { model.DetectSteam(); }, close, "close requested: the window's close button; operation detect Steam", "stopped: operation detect Steam", 1, 0},
        {{installed, hold}, [](ito::Model& model) { model.Play(); }, close, "close requested: the window's close button; operation play, helper PID 4321",
         "left to go on without the window: operation play, helper PID 4321", 0, 1},
        {{installed, game}, [](ito::Model& model) { model.Play(); }, close, "close requested: the window's close button; operation play, helper PID 4321, game PID 77",
         "left to go on without the window: operation play, helper PID 4321, game PID 77", 0, 1},
        {{installed, {{kAdminSetting}, 1}}, [](ito::Model& model) { model.Play(); }, close, "close requested: the window's close button; operation none", nullptr, 0, 0},
    };
    for (const Way& way : ways) {
        const Case scoped(way.requested);
        const int before = failures;
        unsigned long long asked = 0;
        Session session;
        session.script.answers = way.answers;
        {
            ito::WindowLog log(LogFolder());
            session.log = &log;
            session.Run([&](Stage& stage) {
                if (stage.frame == 3 && way.act) way.act(stage.model);
                if (stage.frame == 8) {
                    way.leave(stage);
                    asked = platform::Ticks();
                }
                return false;
            });
        }
        CHECK(asked && platform::Ticks() - asked < 2000);
        const Lines lines = TakeWindowLog();
        int last = Find(lines, "opening, mod ");
        CHECK(last == 0);
        for (const char* next : {"window open, renderer software", "2D interface: renderer requested software", "window 1", way.requested, "page and helpers: done", "interface: done", "renderer: done", "window: done", "SDL: done"}) {
            const int at = Find(lines, next);
            CHECK(at > last);
            last = at;
        }
        CHECK(!way.helper || Find(lines, way.helper) > 0);
        CHECK(session.script.killed == way.killed && session.script.detached == way.detached);
        if (failures != before) {
            for (const std::string& line : lines) std::printf("    %s\n", line.c_str());
        }
    }
}

}  // namespace

namespace {

constexpr std::string_view kBanner = "##update_banner";

struct UpdateFolder {
    const std::filesystem::path path = std::filesystem::temp_directory_path() / ("ito_update_ui_" + std::to_string(platform::ProcessId()));
    UpdateFolder() { std::filesystem::create_directories(path); }
    ~UpdateFolder() {
        std::error_code ignored;
        std::filesystem::remove_all(path, ignored);
    }
};

// The real controller on a release read from a file. Its package is on a port of this PC where nothing listens.
std::unique_ptr<trg::update::UpdateController> TestUpdater(const std::filesystem::path& folder, const std::string& tag, std::vector<std::string>& log) {
    const std::filesystem::path release = folder / ("release-" + tag + ".json");
    std::ofstream(release, std::ios::binary) << "{\"tag_name\":\"" << tag << "\",\"draft\":false,\"prerelease\":false,\"assets\":["
                                             << "{\"name\":\"package.zip\",\"browser_download_url\":\"http://127.0.0.1:1/package.zip\",\"size\":10},"
                                             << "{\"name\":\"package.zip.sha256\",\"browser_download_url\":\"http://127.0.0.1:1/package.zip.sha256\",\"size\":80}]}";
    trg::update::UpdateConfig config;
    config.current_version = "0.1.0";
    config.download_url_prefix = "http://127.0.0.1:1/";
    config.url_filter = [](const std::string& url) { return url.starts_with("http://127.0.0.1:1/"); };
    config.connect_timeout_ms = 200;
    config.receive_timeout_ms = 200;
    config.release_json_override = release;
    config.asset_name = [](const trg::update::SemanticVersion&) { return std::string("package.zip"); };
    config.checksum_asset_name = [](const trg::update::SemanticVersion&) { return std::string("package.zip.sha256"); };
    config.install_dir = folder;
    config.install_supported = true;
    config.workspace_cleanup = [] {};
    config.log = [&log](std::string_view text) { log.emplace_back(text); };
    return std::make_unique<trg::update::UpdateController>(std::move(config));
}

bool Logged(const std::vector<std::string>& log, std::string_view start) {
    for (const std::string& line : log)
        if (line.starts_with(start)) return true;
    return false;
}

struct BannerState {
    const char* name;
    trg::update::UpdateSnapshot snapshot;
};

// Every state the banner can show, with the longest of the texts that reach it.
std::vector<BannerState> BannerStates() {
    using trg::update::UpdateState;
    const auto in = [](UpdateState state) {
        trg::update::UpdateSnapshot snapshot;
        snapshot.state = state;
        snapshot.current_version = "0.1.0";
        snapshot.latest_version = "0.2.0";
        snapshot.release_url = "https://github.com/saulob/it-takes-one/releases/tag/v0.2.0";
        snapshot.install_supported = true;
        return snapshot;
    };
    std::vector<BannerState> states = {{"checking", in(UpdateState::kChecking)}, {"available", in(UpdateState::kAvailable)},
                                       {"available after a failed update", in(UpdateState::kAvailable)},
                                       {"failed update, nothing newer", in(UpdateState::kNoUpdate)},
                                       {"downloading", in(UpdateState::kDownloading)}, {"verifying", in(UpdateState::kVerifying)},
                                       {"ready", in(UpdateState::kReadyToRestart)}, {"update failed", in(UpdateState::kFailed)},
                                       {"check failed", in(UpdateState::kFailed)}};
    const std::string note = "The last update failed and the previous files could not be restored. Download the current release and "
                             "extract it over the launcher folder.";
    states[0].snapshot.manual_check = true;
    states[2].snapshot.notice = note;
    states[3].snapshot.notice = note;
    states[4].snapshot.progress = 0.45f;
    states[7].snapshot.error = "Cannot write the update file app/mod/patches/Cake/LevelSpecific/PlayRoom/GoldBerg/RailCart/User/Cart.as.diff.";
    states[7].snapshot.retry_available = states[8].snapshot.retry_available = true;
    states[8].snapshot.retry_check = true;
    return states;
}

// The banner stays in the header, right of the name, and shows all it holds; only a message taller than the header scrolls.
void CheckBanner(const Screen& screen, const ImGuiWindow& banner, float name_right, bool scrolls = false) {
    const float header = trg::layout::HeaderHeight(static_cast<float>(screen.height), screen.scale);
    const ImRect box = banner.Rect();
    const bool inside_header = box.Min.y >= 0.0f && box.Max.y <= header;
    const bool right_of_name = box.Min.x >= name_right - 0.5f && box.Max.x <= static_cast<float>(screen.width);
    const bool fits_width = banner.ScrollMax.x <= 0.0f && banner.DC.CursorMaxPos.x <= banner.InnerRect.Max.x + 0.5f;
    const bool fits_height = banner.ScrollMax.y <= 0.0f && banner.DC.CursorMaxPos.y <= banner.InnerRect.Max.y + 0.5f;
    const char* const cause = banner.ScrollbarY ? " (the vertical scrollbar takes width)"
                              : banner.ScrollMax.x > 0.0f ? " (the content is too wide)" : "";
    char found[320];
    std::snprintf(found, sizeof found, "room %.1fx%.1f, needs %.1fx%.1f, over %.1fx%.1f%s; banner x %.1f..%.1f y %.1f..%.1f, header %.1f, name ends %.1f",
                  banner.InnerRect.GetWidth(), banner.InnerRect.GetHeight(),
                  banner.DC.CursorMaxPos.x - banner.DC.CursorStartPos.x + banner.WindowPadding.x * 2.0f,
                  banner.DC.CursorMaxPos.y - banner.DC.CursorStartPos.y + banner.WindowPadding.y * 2.0f, banner.ScrollMax.x,
                  banner.ScrollMax.y, cause, box.Min.x, box.Max.x, box.Min.y, box.Max.y, header, name_right);
    const std::string outer = context;
    context += ": " + std::string(found);
    CHECK(inside_header);
    CHECK(right_of_name);
    CHECK(fits_width);
    if (scrolls) {
        CHECK(banner.ScrollMax.y > 0.0f);
    } else {
        CHECK(fits_height);
    }
    context = outer;
}

void SaveBanner(Stage& stage, const std::filesystem::path& images, const std::string& name, const Screen& screen) {
    if (images.empty()) return;
    if (SDL_Surface* surface = SDL_GetWindowSurface(SDL_GetRenderWindow(stage.host.renderer())))
        SDL_SaveBMP(surface, platform::Utf8(images / ("update-" + name + "_" + std::to_string(screen.width) + "x" + std::to_string(screen.height) + ".bmp")).c_str());
}

// The launcher's own page with `state` in the banner, for as many frames as its height takes to settle.
float DrawBanner(Stage& stage, const trg::update::UpdateSnapshot& state) {
    float name_right = 0.0f;
    for (int frame = 0; frame < 3; ++frame) {
        stage.host.BeginFrame();
        stage.launcher.Frame();
        const trg::LauncherConfig& config = stage.launcher.config();
        name_right = ito::HeaderTextRight(config);
        trg::update::DrawUpdateBanner(state, config.theme, config.fonts, name_right);
        stage.host.EndFrame(config.theme.bg);
    }
    return name_right;
}

// At every size and scale: the banner of a newer release, none without one, and every state it can take.
void UpdateBannerTest(const std::filesystem::path& images) {
    const Screen screens[] = {{1080, 730, 1.0f}, {1620, 1095, 1.5f}, {2430, 1643, 2.25f}, {900, 560, 1.0f}, {1350, 850, 1.5f}, {2560, 1400, 1.0f}, {2025, 1260, 2.25f},
                              {1350, 912, 1.25f}, {1890, 1278, 1.75f}};
    for (const Screen& screen : screens) {
        for (const std::string tag : {"v0.2.0", "v0.1.0"}) {
            const Case scoped(Named("update banner " + tag, screen));
            const UpdateFolder folder;
            std::vector<std::string> log;
            Session session;
            session.updates = [&] { return TestUpdater(folder.path, tag, log); };
            session.script.answers = {{{kInstalledLine, kSource, kOk}}};
            session.screen = screen;
            session.rasterize = !images.empty();
            int settled = 0;
            session.Run([&](Stage& stage) {
                platform::Pause(2);  // the check reads its release on a thread
                if (!Logged(log, tag == "v0.2.0" ? "Update available" : "No update available")) return false;
                if (++settled < 6) return false;
                const ImGuiWindow* const banner = ShownWindow(kBanner);
                CHECK((banner != nullptr) == (tag == "v0.2.0"));
                SaveBanner(stage, images, tag, screen);
                if (banner) {
                    stage.host.BeginFrame();
                    const float name_right = ito::HeaderTextRight(stage.launcher.config());
                    stage.host.EndFrame(stage.launcher.config().theme.bg);
                    CheckBanner(screen, *banner, name_right);
                    return true;
                }
                for (const BannerState& state : BannerStates()) {
                    const Case in_state(Named("update banner, " + std::string(state.name), screen));
                    const float name_right = DrawBanner(stage, state.snapshot);
                    const ImGuiWindow* const drawn = ShownWindow(kBanner);
                    CHECK(drawn != nullptr);
                    if (drawn) CheckBanner(screen, *drawn, name_right);
                    SaveBanner(stage, images, state.name, screen);
                }
                const Case very_long(Named("update banner, very long message", screen));
                trg::update::UpdateSnapshot snapshot = BannerStates().back().snapshot;
                snapshot.retry_check = false;
                for (int sentence = 0; sentence < 60; ++sentence) snapshot.error += "An unusually long error message. ";
                const float name_right = DrawBanner(stage, snapshot);
                const ImGuiWindow* const drawn = ShownWindow(kBanner);
                CHECK(drawn != nullptr);
                if (drawn) CheckBanner(screen, *drawn, name_right, true);
                return true;
            });
            CHECK(session.urls.empty());
        }
    }
}

// Tab reaches UPDATE NOW and Enter presses it, without starting the game; the download fails and the banner stays with RETRY.
void UpdateByKeyboard(const Screen& screen) {
    const UpdateFolder folder;
    std::vector<std::string> log;
    Session session;
    session.screen = screen;
    session.updates = [&] { return TestUpdater(folder.path, "v0.2.0", log); };
    session.script.answers = {{{kInstalledLine, kSource, kOk}}};
    int tabs = 0;
    bool pressed = false;
    session.Run([&](Stage& stage) {
        platform::Pause(10);  // the refused connection takes a moment, and a session has a limit of frames
        if (Logged(log, "Update error: ")) return ShownWindow(kBanner) != nullptr;
        if (pressed || !Logged(log, "Update available") || stage.frame % 4) return false;
        if (tabs > 0 && FocusedWindow().find(kBanner) != std::string::npos) {
            pressed = true;
            Press(stage.host, SDLK_RETURN);
            return false;
        }
        if (++tabs > 40) {
            Fail(__FILE_NAME__, __LINE__, "the banner was not reached with Tab");
            return true;
        }
        Press(stage.host, SDLK_TAB);
        return false;
    });
    CHECK(pressed && Logged(log, "Update error: "));
    CHECK(session.script.commands.size() == 1 && session.urls.empty());
}

void UpdateKeyboardTest() {
    for (const Screen& screen : {Screen{1080, 730, 1.0f}, Screen{900, 560, 1.0f}}) {
        const Case scoped(Named("update keyboard", screen));
        UpdateByKeyboard(screen);
    }
}

// The embedded picture is the asset, clear under the name, and placed without stretching.
void HeaderArtTest() {
    std::ifstream file(platform::FromUtf8(ITO_SOURCE_DIR) / "assets" / "launcher" / "header-art.png", std::ios::binary);
    const std::string asset((std::istreambuf_iterator<char>(file)), {});
    CHECK(!asset.empty() && asset == std::string(reinterpret_cast<const char*>(ito::kHeaderArtPng), ito::kHeaderArtPngSize));

    SDL_Surface* const decoded = SDL_LoadPNG_IO(SDL_IOFromConstMem(ito::kHeaderArtPng, ito::kHeaderArtPngSize), true);
    SDL_Surface* const surface = decoded ? SDL_ConvertSurface(decoded, SDL_PIXELFORMAT_RGBA32) : nullptr;
    SDL_DestroySurface(decoded);
    CHECK(surface != nullptr);
    if (surface) {
        CHECK(surface->w == 3840 && surface->h == 432);
        const auto alpha = [&](int x, int y) { return static_cast<const uint8_t*>(surface->pixels)[y * surface->pitch + x * 4 + 3]; };
        const int clear = static_cast<int>(static_cast<float>(surface->w) * ito::kHeaderArtFadeStart);
        int under_name = 0, faded = 0;
        for (int y = 0; y < surface->h; y += 8) {
            for (int x = 0; x < clear; x += 8) under_name = std::max(under_name, static_cast<int>(alpha(x, y)));
            for (int x = surface->w * 6 / 10; x < surface->w; x += 8) faded += alpha(x, y) != 255;
        }
        CHECK(under_name == 0 && faded == 0);
        SDL_DestroySurface(surface);
    }

    for (const float height : {88.0f, 105.85f, 132.0f, 198.0f, 315.0f}) {
        const ito::HeaderArtRect rect = ito::PlaceHeaderArt(0.0f, 1080.0f, height, ito::kHeaderArtAspect);
        CHECK(rect.max_x == 1080.0f && rect.min_y == 0.0f && rect.max_y == std::ceil(height));
        CHECK(std::abs((rect.max_x - rect.min_x) - (rect.max_y - rect.min_y) * ito::kHeaderArtAspect) <= 0.5f);
        const std::vector<ito::HeaderArtStrip> strips = ito::SplitHeaderArt(rect);
        CHECK(!strips.empty() && strips.front().min_x == rect.min_x && strips.front().min_u == 0.0f);
        CHECK(!strips.empty() && strips.back().max_x == rect.max_x && strips.back().max_u == 1.0f);
        for (size_t i = 0; i < strips.size(); ++i) {
            CHECK(strips[i].max_x - strips[i].min_x <= static_cast<float>(ito::kHeaderArtStripWidth));
            if (i) CHECK(strips[i].min_x == strips[i - 1].max_x && strips[i].min_u == strips[i - 1].max_u);
        }
    }

    const std::vector<uint8_t> flat(64 * 8 * 4, 200);
    const std::vector<uint8_t> scaled = ito::ScaleArtRgba(flat.data(), 64, 8, 16, 2);
    CHECK(scaled == std::vector<uint8_t>(16 * 2 * 4, 200));
    CHECK(ito::ScaleArtRgba(nullptr, 64, 8, 16, 2).empty() && ito::ScaleArtRgba(flat.data(), 64, 8, 0, 2).empty());

    const std::vector<trg::SubtitleSegment> subtitle = ito::HeaderSubtitle("9.8.7");
    CHECK(subtitle.size() == 3);
    if (subtitle.size() == 3) {
        CHECK(subtitle[0].text.starts_with("SOLO CAMPAIGN MOD") && subtitle[1].text.starts_with("v9.8.7") && subtitle[2].text == "BY SAULOB");
        CHECK(subtitle[0].url.empty() && subtitle[1].url.empty() && subtitle[2].url == ito::kDeveloperUrl);
    }
}

// What a header painter draws with a texture of its own, and the vertices it draws at all.
struct Painted {
    ImRect art;
    int pictures = 0, vertices = 0;
};

Painted Paint(const trg::HeaderPainter& painter, const Screen& screen, const trg::Theme& theme) {
    Painted out{ImRect(FLT_MAX, FLT_MAX, -FLT_MAX, -FLT_MAX)};
    const float width = static_cast<float>(screen.width);
    const ImVec2 max(width, trg::layout::HeaderHeight(static_cast<float>(screen.height), screen.scale));
    ImDrawList list(ImGui::GetDrawListSharedData());
    list._ResetForNewFrame();
    list.PushTexture(ImGui::GetIO().Fonts->TexRef);
    list.PushClipRect(ImVec2(0.0f, 0.0f), max);
    painter({&list, ImVec2(0.0f, 0.0f), max, 0.0f, screen.scale, theme});
    for (const ImDrawCmd& command : list.CmdBuffer) {
        if (command.TexRef._TexData || command.TexRef._TexID == ImTextureID{} || !command.ElemCount) continue;
        ++out.pictures;
        for (unsigned int i = 0; i < command.ElemCount; ++i)
            out.art.Add(list.VtxBuffer[static_cast<int>(list.IdxBuffer[static_cast<int>(command.IdxOffset + i)] + command.VtxOffset)].pos);
    }
    out.vertices = list.VtxBuffer.Size;
    return out;
}

// The title, the version and the author, the picture at every size, the header without it, and the author's link.
void HeaderPageTest(const std::filesystem::path& images) {
    const Screen screens[] = {{1080, 730, 1.0f}, {900, 560, 1.0f}, {1350, 912, 1.25f}, {1350, 850, 1.5f}, {1890, 1278, 1.75f}, {2430, 1643, 2.25f}, {2025, 1260, 2.25f}};
    for (const Screen& screen : screens) {
        const Case scoped(Named("header", screen));
        Session session;
        session.script.answers = {{{kInstalledLine, kSource, kOk}}};
        session.screen = screen;
        session.rasterize = !images.empty();
        ImVec2 link;
        float link_right = 0.0f, name_right = 0.0f;
        session.Run([&](Stage& stage) {
            const trg::LauncherConfig& config = stage.launcher.config();
            const float s = screen.scale;
            if (stage.frame == 6) {
                CHECK(config.branding.title == ito::kHeaderTitle && config.branding.icon == ImTextureID{});
                CHECK(config.branding.subtitle_segments.size() == 3 && config.branding.subtitle_segments[1].text.starts_with("v0.1.0"));
                stage.host.BeginFrame();
                name_right = ito::HeaderTextRight(config);
                const Painted with = Paint(config.branding.background, screen, config.theme);
                const Painted without = Paint(ito::LauncherHeader([](int, int) { return ImTextureID{}; }), screen, config.theme);
                const float header = trg::layout::HeaderHeight(static_cast<float>(screen.height), s);
                float x = 26.0f * s;
                for (size_t i = 0; i < 3 && i < config.branding.subtitle_segments.size(); ++i) {
                    const float width = config.fonts.semibold->CalcTextSizeA(15.0f * s, FLT_MAX, 0.0f, config.branding.subtitle_segments[i].text.c_str()).x;
                    if (i < 2) {
                        x += width;
                        continue;
                    }
                    link.x = x + width * 0.5f;
                    link_right = x + width;
                }
                const float title_size = std::clamp(header * 0.34f, 30.0f * s, 44.0f * s);
                link.y = header * 0.5f - title_size * 0.85f + title_size * 1.15f + 7.5f * s;
                stage.host.EndFrame(config.theme.bg);
                CHECK(with.pictures > 0);
                CHECK(std::abs(with.art.Max.x - static_cast<float>(screen.width)) < 0.5f && with.art.Min.y == 0.0f && with.art.Max.y == std::ceil(header));
                CHECK(std::abs(with.art.GetWidth() - with.art.GetHeight() * ito::kHeaderArtAspect) <= 0.5f);
                // The name and the line below it stay on the clear part of the picture.
                CHECK(with.art.Min.x + with.art.GetWidth() * ito::kHeaderArtFadeStart >= name_right - 26.0f * s);
                CHECK(without.pictures == 0 && without.vertices >= 8);
                CHECK(link_right <= name_right);
                if (!images.empty()) {
                    if (SDL_Surface* surface = SDL_GetWindowSurface(SDL_GetRenderWindow(stage.host.renderer())))
                        SDL_SaveBMP(surface, platform::Utf8(images / ("header_" + std::to_string(screen.width) + "x" + std::to_string(screen.height) + ".bmp")).c_str());
                }
            }
            if (stage.frame == 8) ImGui::GetIO().AddMousePosEvent(link.x, link.y);
            if (stage.frame == 10) ImGui::GetIO().AddMouseButtonEvent(ImGuiMouseButton_Left, true);
            if (stage.frame == 12) ImGui::GetIO().AddMouseButtonEvent(ImGuiMouseButton_Left, false);
            return stage.frame == 16;
        });
        CHECK(session.urls == std::vector<std::string>{ito::kDeveloperUrl});
    }
}

// The version shown is the one PLAY starts, never another copy that is merely known.
void AboutFactsTest() {
    const ito::Graphics software{"software", "software", "", "", false, 0};
    Fixture other({{{kOlderInstalled, kManualSource, kKnownSteam, kOk}}});
    other.Open();
    const ito::AboutFacts facts = ito::AboutFactsOf("0.1.0", other.model, software);
    CHECK(facts.version == "0.1.0" && facts.game == ito::GameVersion("Version 1.0.0.4") && facts.game_folder == kManual && facts.renderer == "Software (CPU)");
    Fixture none({{{kNoSource, kOk}}});
    none.Open();
    const ito::AboutFacts empty = ito::AboutFactsOf("0.1.0", none.model, software);
    CHECK(empty.game.empty() && empty.game_folder.empty());
}

// Tab reaches every button and link of About and Enter presses it; a folder that is not there cannot be opened.
void AboutActionsTest() {
    const std::string mod = "C:\\Games\\It Takes One\\user\\AppData\\Local\\ItTakesTwo\\Saved\\Paks", saves = "C:\\Games\\It Takes One\\user\\AppData\\Local\\ItTakesTwo",
                      logs = "C:\\Games\\It Takes One\\logs";
    for (const bool installed : {true, false}) {
        for (const Screen& screen : {Screen{1080, 730, 1.0f}, Screen{900, 560, 1.0f}, Screen{2430, 1643, 2.25f}}) {
            const Case scoped(Named(installed ? "about, installed" : "about, nothing installed", screen));
            Session session;
            session.script.answers = {installed ? Script::Answer{{kInstalledLine, kFolders, kSource, kOk}} : Script::Answer{{kNoSource, kOk}}};
            session.screen = screen;
            int tabs = 0;
            std::set<ImGuiID> pressed;
            float scroll = 0.0f, sideways = 0.0f;
            session.Run([&](Stage& stage) {
                if (stage.frame == 1) stage.launcher.GoToPage(2);
                if (stage.frame < 8 || stage.frame % 4) return false;
                CheckWidth();
                scroll = std::max(scroll, BodyOverflow().y);
                sideways = std::max(sideways, BodyOverflow().x);
                const bool press = stage.frame % 8 == 4;
                if (press && FocusedWindow().find("##page_body") != std::string::npos && pressed.insert(ImGui::GetCurrentContext()->NavId).second) {
                    const ImRect focused = FocusedRect();
                    CHECK(focused.Min.x >= 0.0f && focused.Max.x <= static_cast<float>(screen.width));
                    Press(stage.host, SDLK_RETURN);
                } else if (!press) {
                    if (++tabs > 30) return true;  // more than a whole round, from wherever the focus began
                    Press(stage.host, SDLK_TAB);
                }
                return false;
            });
            CHECK(scroll > 0.0f && sideways == 0.0f);
            std::vector<std::string> urls = {ito::kSponsorUrl, ito::kProjectUrl, ito::kDeveloperUrl};
            std::sort(urls.begin(), urls.end());
            std::sort(session.urls.begin(), session.urls.end());
            CHECK(session.urls == urls);
            const std::vector<std::string> folders = installed ? std::vector<std::string>{mod, saves, kGame, logs} : std::vector<std::string>{};
            CHECK(session.revealed.size() == folders.size() + 1);
            for (const std::string& folder : folders) CHECK(std::count(session.revealed.begin(), session.revealed.end(), folder) == 1);
            CHECK(std::count_if(session.revealed.begin(), session.revealed.end(), [](const std::string& path) { return path.ends_with("licenses"); }) == 1);
            CHECK(session.script.commands.size() == 1);
        }
    }
}

}  // namespace

#ifdef _WIN32
int wmain(int argc, wchar_t** argv) {
#else
int main(int argc, char** argv) {
#endif
    Lines arguments;
    for (int i = 1; i < argc; ++i) arguments.push_back(platform::Utf8(argv[i]));
    // tools/test.ps1 runs the tests of the bug report and of the update banner as groups of their own.
    const std::string part = arguments.empty() ? std::string() : arguments[0];
    if (part == "--child") return Child(arguments);
    const std::filesystem::path images = arguments.size() > 1 && part == "--images" ? platform::FromUtf8(arguments[1]) : std::filesystem::path();
    const std::pair<const char*, std::function<void()>> tests[] = {
        {"protocol", ProtocolTest},
        {"numbers and progress text", FormatTest},
        {"window placement", PlacementTest},
        {"opening starts nothing", OpeningTest},
        {"locate, then install", InstallTest},
        {"no Steam, a folder by hand, several installations", ChoosingTest},
        {"a folder searched for the game", FolderSearchTest},
        {"any version plays once installed", AnyVersionTest},
        {"a version that needs an adaptation", IncompatibleVersionTest},
        {"cancel, failures, a helper that dies", CancelAndFailureTest},
        {"installed: change folder, reinstall, original gone", InstalledTest},
        {"removing the mod, refused or not, and installing it again", RemovalTest},
        {"why the mod is made again, and a second play without it", WorkReasonTest},
        {"a path that does not fit", ShortenedTest},
        {"from the launcher to the game's window, once", HandoverTest},
        {"what draws the window, and its fallback", GraphicsTest},
        {"play, errors, return to the launcher", PlayTest},
        {"newer mod files, then the game", UpdateThenPlayTest},
        {"closing in every state", CloseTest},
        {"the Steam copy: found, declined, taken, moved", SteamSwitchTest},
        {"a game Windows did not start, and its stages", StartRefusedTest},
        {"the version of a folder chosen earlier", RememberedVersionTest},
        {"scripts prepared by installing and by PLAY, without a question", AutomaticPreparationTest},
#ifdef _WIN32
        {"command line quoting", CommandLineTest},
#endif
        {"child processes", ProcessTest},
        {"frames only when they are needed", PacerTest},
        {"colours that can be read", ContrastTest},
        {"bug report: logs, sessions, F5 reports", BugReportLogsTest},
        {"bug report: the description", BugReportTextTest},
        {"bug report: the preview is what is sent", BugReportPreviewTest},
        {"bug report: sending, failures, cancel, closing", BugReportSendTest},
        {"bug report: my reports, replies, answers", MyReportsTest},
        {"bug report: the page at 100, 150 and 225 percent without a window", [&] { PageTest(images, true, kWindows); }},
        {"bug report: keyboard only", ReportKeyboardTest},
        {"bug report: after a failure", ReportFromFailureTest},
        {"every other page at 100, 150 and 225 percent without a window", [&] { PageTest(images, false, kWindows); }},
        {"help before and after the installation", HelpTest},
        {"Tab order, Enter, Escape and the sponsor button", KeyboardTest},
        {"the folder of a refused executable", RevealTest},
        {"at rest nothing is drawn or started", RestTest},
        {"drawing while the window is moved", LiveResizeTest},
        {"the saved window", SavedWindowTest},
        {"header art: the asset, its place and the name's room", HeaderArtTest},
        {"header: title, version, author and picture from 100 to 225 percent", [&] { HeaderPageTest(images); }},
        {"about: the game PLAY starts and the renderer of the window", AboutFactsTest},
        {"about: every button and link by keyboard, installed or not", AboutActionsTest},
        {"the window log and its late steps", WindowLogTest},
        {"closing the window ends every part of it", ShutdownTest},
        {"deck: every page on whole screens from 1280x720 to 3840x2160 and ultrawide", [&] { PageTest(images, false, kDisplays); }},
        {"deck: the bug report page on the same screens", [&] { PageTest(images, true, kDisplays); }},
        {"deck: a controller reaches everything on every page", ControllerReachTest},
        {"deck: a controller plays, scrolls and answers questions", ControllerActionTest},
        {"deck: Gaming Mode keeps its window and leaves the input to the game", GamingModeTest},
        {"deck: the launcher's own folder window", FolderWindowTest},
        {"update: the banner from 100 to 225 percent without a window", [&] { UpdateBannerTest(images); }},
        {"update: by keyboard, and a download that fails", UpdateKeyboardTest},
    };
    verbose = !images.empty();
    // The environment too: SDL forgets its hints when a launcher closes.
    platform::SetVariable("SDL_VIDEO_DRIVER", "dummy");
#ifdef _WIN32
    for (const char* off : {"SDL_JOYSTICK_HIDAPI", "SDL_JOYSTICK_RAWINPUT", "SDL_JOYSTICK_WGI", "SDL_JOYSTICK_GAMEINPUT", "SDL_JOYSTICK_DIRECTINPUT", "SDL_XINPUT_ENABLED"}) platform::SetVariable(off, "0");
#else
    for (const char* off : {"SDL_JOYSTICK_HIDAPI", "SDL_HIDAPI_UDEV", "SDL_JOYSTICK_LINUX_DEFLECTION"}) platform::SetVariable(off, "0");
#endif
    int ran = 0;
    for (const auto& [name, test] : tests) {
        const bool report = std::string_view(name).starts_with("bug report"), update = std::string_view(name).starts_with("update:"), deck = std::string_view(name).starts_with("deck:");
        if ((part == "--bug-report" && !report) || (part == "--updates" && !update) || (part == "--deck" && !deck) || (part == "--launcher" && (report || update || deck))) continue;
        const unsigned long long began = platform::Ticks();
        const int before = failures;
        std::printf("%s\n", name);
        test();
        std::printf("%s ... %s (%llu ms)\n", name, failures == before ? "ok" : "FAIL", platform::Ticks() - began);
        std::fflush(stdout);
        ++ran;
    }
    std::printf("Ran %d tests\n%s\n", ran, failures ? "FAILED" : "OK");
    return failures ? 1 : 0;
}
