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

std::wstring Widen(std::string_view utf8);
std::string Narrow(std::wstring_view wide);
// The command line a program reads back as exactly these arguments.
std::wstring CommandLine(const std::vector<std::wstring>& arguments);

class ChildProcess {
public:
    ChildProcess() = default;
    ~ChildProcess();
    ChildProcess(const ChildProcess&) = delete;
    ChildProcess& operator=(const ChildProcess&) = delete;

    // False with `error` set when Windows cannot start it.
    bool Start(const std::filesystem::path& program, const std::vector<std::wstring>& arguments, const std::filesystem::path& folder, std::string* error);
    bool Send(std::string_view text);  // to its standard input
    std::vector<std::string> TakeLines();
    // True once, after the process has ended and every line was handed out by TakeLines. Another program that still has the output
    // open does not hold it back.
    bool TakeExit(int* code);
    bool started() const { return process_ != nullptr; }
    unsigned long pid() const { return process_ ? pid_ : 0; }
    void Kill();
    // Lets it go on alone; closing its input tells a cancellable command to stop.
    void Detach();

private:
    void Read();
    void Close();

    void* process_ = nullptr;
    unsigned long pid_ = 0;
    void* input_ = nullptr;
    void* output_ = nullptr;
    std::thread reader_;
    std::mutex mutex_;
    std::vector<std::string> lines_;
    bool finished_ = false;
    std::atomic<bool> stop_{false};
};

}  // namespace ito
