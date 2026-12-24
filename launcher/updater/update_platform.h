#pragma once

#include <filesystem>
#include <string>
#include <vector>

namespace trg::update {

unsigned long CurrentProcessId();
std::vector<std::string> CurrentProcessArguments();
std::filesystem::path CurrentExecutablePath();
// Windows refuses write access to the file of a running program.
bool IsProgramRunning(const std::filesystem::path& executable);

bool LaunchApplication(const std::filesystem::path& executable, const std::vector<std::string>& arguments,
                       const std::filesystem::path& working_directory, std::string& error);
bool LaunchUpdateHelper(const std::filesystem::path& helper, const std::filesystem::path& job_file,
                        std::string& error);
// True when an interrupted update was handed to the installation's helper; the launcher must then exit.
bool StartInterruptedInstallRecovery(const std::filesystem::path& install_dir, std::string& error);
bool WaitForProcess(unsigned long pid, int timeout_ms, std::string& error);

}  // namespace trg::update
