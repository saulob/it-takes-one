#pragma once

#include <filesystem>
#include <string>
#include <vector>

namespace trg::update {

unsigned long CurrentProcessId();
std::vector<std::string> CurrentProcessArguments();
std::filesystem::path CurrentExecutablePath();
// Windows refuses write access to the file of a running program. Always false elsewhere, where no helper program is used.
bool IsProgramRunning(const std::filesystem::path& executable);

bool LaunchApplication(const std::filesystem::path& executable, const std::vector<std::string>& arguments,
                       const std::filesystem::path& working_directory, std::string& error);
bool LaunchUpdateHelper(const std::filesystem::path& helper, const std::filesystem::path& job_file,
                        std::string& error);
// True when an interrupted update was handed to the installation's helper; the launcher must then exit.
bool StartInterruptedInstallRecovery(const std::filesystem::path& install_dir, std::string& error);
// The file this program was started from, when that is an AppImage.
bool HasOriginalAppImage(std::filesystem::path& path);
// Why the folder of the AppImage does not allow a new file to take its place; empty when it does.
std::string AppImageFolderProblem(const std::filesystem::path& appimage);
// Puts the verified download in the place of `appimage`, keeping its name and permissions, and starts it. A new version that
// cannot be started is taken back.
bool ApplyAppImageUpdate(const std::filesystem::path& downloaded, const std::filesystem::path& appimage,
                         const std::vector<std::string>& arguments, std::string& error);
// Removes what an interrupted replacement left beside the AppImage. The copies of an update still running are kept.
void CleanAppImageLeftovers(const std::filesystem::path& appimage);
bool WaitForProcess(unsigned long pid, int timeout_ms, std::string& error);

}  // namespace trg::update
