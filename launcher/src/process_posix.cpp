#include "process.h"

#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <spawn.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>

#include <cerrno>
#include <chrono>
#include <iterator>
#include <system_error>
#include <utility>

extern char** environ;

namespace ito {
namespace {

constexpr int kPollMs = 50, kLastPollMs = 10, kLastPolls = 25;  // how often the end of the process is looked for, and how long the output is read after it
constexpr std::chrono::seconds kKillWait{5};

struct Descriptor {
    int value = -1;
    ~Descriptor() {
        if (value >= 0) close(value);
    }
    int Release() { return std::exchange(value, -1); }
};

// Looks without collecting the exit code, which is left for TakeExit.
bool Ended(unsigned long pid) {
    siginfo_t info{};
    return waitid(P_PID, static_cast<id_t>(pid), &info, WEXITED | WNOHANG | WNOWAIT) != 0 || info.si_pid != 0;
}

}  // namespace

Argument ArgumentOf(std::string_view utf8) { return Argument(utf8); }

ChildProcess::~ChildProcess() { Detach(); }

bool ChildProcess::Start(const std::filesystem::path& program, const std::vector<Argument>& arguments, const std::filesystem::path& folder, std::string* error) {
    Close();
    const auto fail = [&](int code) {
        if (error) *error = "error " + std::to_string(code) + ": " + std::generic_category().message(code);
        return false;
    };
    // The input is a socket, so that writing to a process that is gone is an error and not a signal.
    int input[2], output[2];
    if (socketpair(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0, input) != 0) return fail(errno);
    Descriptor own_input{input[0]}, child_input{input[1]};
    if (pipe2(output, O_CLOEXEC) != 0) return fail(errno);
    Descriptor own_output{output[0]}, child_output{output[1]};

    // Other inherited descriptors stay open: one of them keeps the AppImage mounted while a helper outlives the launcher.
    posix_spawn_file_actions_t actions;
    posix_spawnattr_t attributes;
    posix_spawn_file_actions_init(&actions);
    posix_spawnattr_init(&attributes);
    posix_spawn_file_actions_adddup2(&actions, child_input.value, STDIN_FILENO);
    posix_spawn_file_actions_adddup2(&actions, child_output.value, STDOUT_FILENO);
    posix_spawn_file_actions_adddup2(&actions, child_output.value, STDERR_FILENO);
    posix_spawn_file_actions_addchdir_np(&actions, folder.c_str());
    sigset_t none;
    sigemptyset(&none);
    posix_spawnattr_setsigmask(&attributes, &none);
    posix_spawnattr_setflags(&attributes, POSIX_SPAWN_SETSIGMASK);

    std::vector<Argument> all{program.native()};
    all.insert(all.end(), arguments.begin(), arguments.end());
    std::vector<char*> list;
    for (Argument& argument : all) list.push_back(argument.data());
    list.push_back(nullptr);
    pid_t created = 0;
    const int code = posix_spawn(&created, program.c_str(), &actions, &attributes, list.data(), environ);
    posix_spawnattr_destroy(&attributes);
    posix_spawn_file_actions_destroy(&actions);
    if (code != 0) return fail(code);
    pid_ = static_cast<unsigned long>(created);
    input_ = own_input.Release();
    output_ = own_output.Release();
    finished_ = false;
    stop_ = false;
    lines_.clear();
    reader_ = std::thread(&ChildProcess::Read, this);
    return true;
}

void ChildProcess::Read() {
    std::string pending;
    char buffer[4096];
    int ended = 0;
    // Polled, not blocked: the child may outlive the launcher and keep its end of the pipe open.
    while (!stop_) {
        pollfd ready{output_, POLLIN, 0};
        const int found = poll(&ready, 1, ended ? kLastPollMs : kPollMs);
        if (found < 0 && errno != EINTR) break;
        if (found <= 0) {
            if (Ended(pid_) && ++ended > kLastPolls) break;
            continue;
        }
        const ssize_t count = read(output_, buffer, sizeof buffer);
        if (count < 0 && errno == EINTR) continue;
        if (count <= 0) break;
        pending.append(buffer, static_cast<size_t>(count));
        size_t begin = 0;
        std::vector<std::string> complete;
        for (size_t end; (end = pending.find('\n', begin)) != std::string::npos; begin = end + 1) {
            complete.push_back(pending.substr(begin, end - begin));
            if (complete.back().ends_with('\r')) complete.back().pop_back();
        }
        pending.erase(0, begin);
        const std::lock_guard lock(mutex_);
        lines_.insert(lines_.end(), std::make_move_iterator(complete.begin()), std::make_move_iterator(complete.end()));
    }
    const std::lock_guard lock(mutex_);
    if (!pending.empty()) lines_.push_back(std::move(pending));
    finished_ = true;
}

bool ChildProcess::Send(std::string_view text) {
    return input_ >= 0 && send(input_, text.data(), text.size(), MSG_NOSIGNAL) == static_cast<ssize_t>(text.size());
}

std::vector<std::string> ChildProcess::TakeLines() {
    const std::lock_guard lock(mutex_);
    return std::exchange(lines_, {});
}

bool ChildProcess::TakeExit(int* code) {
    if (!pid_) return false;
    {
        const std::lock_guard lock(mutex_);
        if (!finished_ || !lines_.empty()) return false;
    }
    int status = 0;
    const pid_t taken = waitpid(static_cast<pid_t>(pid_), &status, WNOHANG);
    if (taken == 0 || (taken < 0 && errno == EINTR)) return false;
    if (code) *code = taken < 0 ? 1 : WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
    Close();
    return true;
}

void ChildProcess::Kill() {
    if (!pid_) return;
    kill(static_cast<pid_t>(pid_), SIGKILL);
    const auto until = std::chrono::steady_clock::now() + kKillWait;
    while (waitpid(static_cast<pid_t>(pid_), nullptr, WNOHANG) == 0 && std::chrono::steady_clock::now() < until) std::this_thread::sleep_for(std::chrono::milliseconds(5));
    Close();
}

void ChildProcess::Detach() { Close(); }

void ChildProcess::Close() {
    if (input_ >= 0) close(std::exchange(input_, -1));
    stop_ = true;
    if (reader_.joinable()) reader_.join();
    if (output_ >= 0) close(std::exchange(output_, -1));
    pid_ = 0;
}

}  // namespace ito
