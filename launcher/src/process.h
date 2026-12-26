// One child process without a window whose output is read line by line on a thread of its own.
#pragma once

#include <atomic>
#include <filesystem>
#include <mutex>
#include <string>
#include <string_view>
#include <thread>
#include <vector>

namespace ito {

// The text a program of this system takes as an argument.
using Argument = std::filesystem::path::string_type;
Argument ArgumentOf(std::string_view utf8);

#ifdef _WIN32
std::wstring Widen(std::string_view utf8);
std::string Narrow(std::wstring_view wide);
// The command line a program reads back as exactly these arguments.
std::wstring CommandLine(const std::vector<std::wstring>& arguments);
#endif

class ChildProcess {
public:
    ChildProcess() = default;
    ~ChildProcess();
    ChildProcess(const ChildProcess&) = delete;
    ChildProcess& operator=(const ChildProcess&) = delete;

    // False with `error` set when the system cannot start it.
    bool Start(const std::filesystem::path& program, const std::vector<Argument>& arguments, const std::filesystem::path& folder, std::string* error);
    bool Send(std::string_view text);  // to its standard input
    std::vector<std::string> TakeLines();
    // True once, after the process has ended and every line was handed out by TakeLines. Another program that still has the output
    // open does not hold it back.
    bool TakeExit(int* code);
    bool started() const { return pid_ != 0; }
    unsigned long pid() const { return pid_; }
    void Kill();
    // Lets it go on alone; closing its input tells a cancellable command to stop.
    void Detach();

private:
    void Read();
    void Close();

    unsigned long pid_ = 0;
#ifdef _WIN32
    void* process_ = nullptr;
    void* input_ = nullptr;
    void* output_ = nullptr;
#else
    int input_ = -1;
    int output_ = -1;
#endif
    std::thread reader_;
    std::mutex mutex_;
    std::vector<std::string> lines_;
    bool finished_ = false;
    std::atomic<bool> stop_{false};
};

}  // namespace ito
