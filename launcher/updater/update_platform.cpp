#include "updater/update_platform.h"

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cwchar>
#include <fstream>
#include <iterator>
#include <string>
#include <string_view>
#include <system_error>
#include <thread>
#include <utility>
#include <vector>

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <shellapi.h>
#else
#include <cerrno>
#include <csignal>
#include <fcntl.h>
#include <spawn.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

extern char** environ;
#endif

#include "updater/sha256.h"
#include "updater/update_paths.h"

namespace trg::update {

#ifdef _WIN32

unsigned long CurrentProcessId() {
  return GetCurrentProcessId();
}

std::vector<std::string> CurrentProcessArguments() {
  int count = 0;
  wchar_t** arguments = CommandLineToArgvW(GetCommandLineW(), &count);
  if (!arguments) {
    return {};
  }
  std::vector<std::string> result;
  for (int i = 1; i < count; ++i) {
    const int length = WideCharToMultiByte(CP_UTF8, 0, arguments[i], -1, nullptr, 0, nullptr, nullptr);
    if (length <= 1) {
      result.emplace_back();
      continue;
    }
    std::string text(size_t(length), '\0');
    WideCharToMultiByte(CP_UTF8, 0, arguments[i], -1, text.data(), length, nullptr, nullptr);
    text.resize(size_t(length - 1));
    result.push_back(std::move(text));
  }
  LocalFree(arguments);
  return result;
}

bool IsProgramRunning(const std::filesystem::path& executable) {
  const HANDLE file = CreateFileW(executable.c_str(), GENERIC_WRITE,
                                  FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr, OPEN_EXISTING, 0,
                                  nullptr);
  if (file == INVALID_HANDLE_VALUE) {
    return GetLastError() == ERROR_SHARING_VIOLATION;
  }
  CloseHandle(file);
  return false;
}

std::filesystem::path CurrentExecutablePath() {
  std::vector<wchar_t> buffer(1024);
  for (;;) {
    const DWORD length = GetModuleFileNameW(nullptr, buffer.data(), DWORD(buffer.size()));
    if (length == 0) {
      return {};
    }
    if (length < buffer.size()) {
      return std::filesystem::path(std::wstring(buffer.data(), length));
    }
    buffer.resize(buffer.size() * 2);
  }
}

bool LaunchApplication(const std::filesystem::path& executable, const std::vector<std::string>& arguments,
                       const std::filesystem::path& working_directory, std::string& error) {
  auto quote = [](const std::wstring& argument) {
    if (argument.find_first_of(L" \t\n\v\"") == std::wstring::npos) {
      return argument;
    }
    std::wstring quoted = L"\"";
    size_t backslashes = 0;
    for (const wchar_t c : argument) {
      if (c == L'\\') {
        ++backslashes;
      } else if (c == L'"') {
        quoted.append(backslashes * 2 + 1, L'\\');
        quoted += L'"';
        backslashes = 0;
      } else {
        quoted.append(backslashes, L'\\');
        backslashes = 0;
        quoted += c;
      }
    }
    quoted.append(backslashes * 2, L'\\');
    quoted += L'"';
    return quoted;
  };

  std::wstring command_line = quote(executable.wstring());
  for (const std::string& argument : arguments) {
    const int length = MultiByteToWideChar(CP_UTF8, 0, argument.c_str(), int(argument.size()), nullptr, 0);
    std::wstring wide(size_t(std::max(length, 0)), L'\0');
    if (length > 0) {
      MultiByteToWideChar(CP_UTF8, 0, argument.c_str(), int(argument.size()), wide.data(), length);
    }
    command_line += L' ';
    command_line += wide.empty() ? L"\"\"" : quote(wide);
  }

  STARTUPINFOW startup{};
  startup.cb = sizeof(startup);
  PROCESS_INFORMATION process{};
  if (!CreateProcessW(executable.c_str(), command_line.data(), nullptr, nullptr, FALSE, 0,
                      nullptr, working_directory.c_str(), &startup, &process)) {
    error = "Could not start the program (" + std::to_string(GetLastError()) + ").";
    return false;
  }
  CloseHandle(process.hThread);
  CloseHandle(process.hProcess);
  return true;
}

bool LaunchUpdateHelper(const std::filesystem::path& helper, const std::filesystem::path& job_file,
                        std::string& error) {
  if (!IsRegularFile(helper) || !IsRegularFile(job_file)) {
    error = "The update helper is missing from this installation.";
    return false;
  }
  return LaunchApplication(helper, {"--job", Utf8Path(job_file)}, job_file.parent_path(), error);
}

bool StartInterruptedInstallRecovery(const std::filesystem::path& install_dir, std::string& error) {
  const std::filesystem::path journal = install_dir / PathFromUtf8(kInstallJournalName);
  if (!IsRegularFile(journal)) {
    return false;
  }
  std::ifstream in(journal, std::ios::binary);
  const std::string text((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
  if (text.find("recovery_failed=1") != std::string::npos) {
    error = "An interrupted update could not be undone. Reinstall the release; player data was not touched.";
    return false;
  }
  const std::filesystem::path helper = install_dir / "trg-updater.exe";
  if (!IsRegularFile(helper)) {
    error = "An interrupted update needs the update helper, which is missing from this installation.";
    return false;
  }
  return LaunchApplication(helper, {"--recover", Utf8Path(install_dir), "--parent", std::to_string(CurrentProcessId())},
                           install_dir, error);
}

bool WaitForProcess(unsigned long pid, int timeout_ms, std::string& error) {
  HANDLE process = OpenProcess(SYNCHRONIZE, FALSE, DWORD(pid));
  if (!process) {
    if (GetLastError() == ERROR_INVALID_PARAMETER) {
      return true;
    }
    error = "The launcher process could not be opened.";
    return false;
  }
  const DWORD result = WaitForSingleObject(process, DWORD(timeout_ms));
  CloseHandle(process);
  if (result == WAIT_OBJECT_0) {
    return true;
  }
  error = result == WAIT_TIMEOUT ? "The launcher did not exit in time." : "Waiting for the launcher failed.";
  return false;
}

bool HasOriginalAppImage(std::filesystem::path&) {
  return false;
}

std::string AppImageFolderProblem(const std::filesystem::path&) {
  return "Only the Linux package is an AppImage.";
}

bool ApplyAppImageUpdate(const std::filesystem::path&, const std::filesystem::path&, const std::vector<std::string>&,
                         std::string& error) {
  error = "Only the Linux package is an AppImage.";
  return false;
}

void CleanAppImageLeftovers(const std::filesystem::path&) {}

#else

namespace {

constexpr std::string_view kUpdateMark = ".trg-update-";
constexpr std::string_view kNewSuffix = ".tmp";
constexpr std::string_view kOldSuffix = ".backup";
// A new version that cannot run ends at once; one that opens its window does not.
constexpr int kStartWatchMs = 1500;

// The names the AppImage runtime sets describe this mount, not the one of the program that is started.
bool KeptForAnotherProgram(std::string_view entry) {
  const std::string_view name = entry.substr(0, entry.find('='));
  return name != "APPIMAGE" && name != "APPDIR" && name != "ARGV0" && name != "OWD";
}

std::vector<int> OpenDescriptors() {
  std::vector<int> open;
  std::error_code ec;
  for (std::filesystem::directory_iterator it("/proc/self/fd", ec), end; !ec && it != end; it.increment(ec)) {
    if (const int descriptor = std::atoi(it->path().filename().c_str()); descriptor > 2) {
      open.push_back(descriptor);
    }
  }
  return open;
}

pid_t Spawn(const std::filesystem::path& executable, const std::vector<std::string>& arguments,
            const std::filesystem::path& working_directory, std::string& error) {
  std::vector<std::string> storage{executable.string()};
  storage.insert(storage.end(), arguments.begin(), arguments.end());
  std::vector<char*> argv;
  for (std::string& argument : storage) {
    argv.push_back(argument.data());
  }
  argv.push_back(nullptr);
  std::vector<char*> envp;
  for (char** entry = environ; entry && *entry; ++entry) {
    if (KeptForAnotherProgram(*entry)) {
      envp.push_back(*entry);
    }
  }
  envp.push_back(nullptr);
  posix_spawn_file_actions_t actions;
  posix_spawn_file_actions_init(&actions);
  // An inherited descriptor of the AppImage runtime would keep the old mount alive.
  for (const int descriptor : OpenDescriptors()) {
    posix_spawn_file_actions_addclose(&actions, descriptor);
  }
  posix_spawn_file_actions_addchdir_np(&actions, working_directory.c_str());
  pid_t pid = 0;
  const int result = posix_spawn(&pid, storage.front().c_str(), &actions, nullptr, argv.data(), envp.data());
  posix_spawn_file_actions_destroy(&actions);
  if (result != 0) {
    error = "Could not start the program: " + std::generic_category().message(result) + ".";
    return 0;
  }
  return pid;
}

void SyncFile(const std::filesystem::path& path, int flags) {
  if (const int descriptor = open(path.c_str(), flags | O_CLOEXEC); descriptor >= 0) {
    fsync(descriptor);
    close(descriptor);
  }
}

std::string WriteProblem(const std::error_code& ec) {
  if (ec == std::errc::no_space_on_device) {
    return "The disk is full. Free some space, then update again.";
  }
  if (ec == std::errc::read_only_file_system) {
    return "The AppImage is on a read-only disk. Move it to a folder you can write to, then update again.";
  }
  if (ec == std::errc::permission_denied || ec == std::errc::operation_not_permitted) {
    return "The folder of the AppImage cannot be written to. Move the AppImage to a folder of your own, then update again.";
  }
  return "Cannot write the new AppImage beside the installed one: " + ec.message() + ".";
}

}  // namespace

unsigned long CurrentProcessId() {
  return static_cast<unsigned long>(getpid());
}

std::vector<std::string> CurrentProcessArguments() {
  std::ifstream in("/proc/self/cmdline", std::ios::binary);
  std::vector<std::string> result;
  for (std::string argument; std::getline(in, argument, '\0');) {
    result.push_back(std::move(argument));
  }
  if (!result.empty()) {
    result.erase(result.begin());
  }
  return result;
}

bool IsProgramRunning(const std::filesystem::path&) {
  return false;
}

std::filesystem::path CurrentExecutablePath() {
  std::error_code ec;
  return std::filesystem::read_symlink("/proc/self/exe", ec);
}

bool LaunchApplication(const std::filesystem::path& executable, const std::vector<std::string>& arguments,
                       const std::filesystem::path& working_directory, std::string& error) {
  return Spawn(executable, arguments, working_directory, error) != 0;
}

bool LaunchUpdateHelper(const std::filesystem::path&, const std::filesystem::path&, std::string& error) {
  error = "The update helper is only used on Windows.";
  return false;
}

// The AppImage is one file replaced in one step; there is no journal to undo.
bool StartInterruptedInstallRecovery(const std::filesystem::path&, std::string&) {
  return false;
}

bool WaitForProcess(unsigned long pid, int timeout_ms, std::string& error) {
  const auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(timeout_ms);
  while (std::chrono::steady_clock::now() < deadline) {
    if (kill(pid_t(pid), 0) != 0 && errno == ESRCH) {
      return true;
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(50));
  }
  error = "The launcher did not exit in time.";
  return false;
}

bool HasOriginalAppImage(std::filesystem::path& path) {
  const char* appimage = std::getenv("APPIMAGE");
  const char* appdir = std::getenv("APPDIR");
  if (!appimage || !appdir || !IsRunningAppImage(appimage, appdir, CurrentExecutablePath())) {
    return false;
  }
  std::error_code ec;
  path = std::filesystem::weakly_canonical(appimage, ec);
  return !ec;
}

std::string AppImageFolderProblem(const std::filesystem::path& appimage) {
  if (access(appimage.parent_path().c_str(), W_OK | X_OK) == 0) {
    return {};
  }
  return WriteProblem(std::error_code(errno, std::generic_category()));
}

bool ApplyAppImageUpdate(const std::filesystem::path& downloaded, const std::filesystem::path& appimage,
                         const std::vector<std::string>& arguments, std::string& error) {
  error.clear();
  std::error_code ec;
  if (!IsRegularFile(downloaded) || !IsRegularFile(appimage)) {
    error = "The downloaded AppImage or the installed one is missing.";
    return false;
  }
  if (std::filesystem::equivalent(downloaded, appimage, ec)) {
    error = "The update was downloaded over the installed AppImage.";
    return false;
  }
  if (!IsAppImageFile(downloaded)) {
    error = "The downloaded update is not an AppImage for this system.";
    return false;
  }
  struct stat status {};
  if (stat(appimage.c_str(), &status) != 0) {
    error = "Cannot read the installed AppImage.";
    return false;
  }

  std::filesystem::path fresh, old;
  for (int attempt = 0;; ++attempt) {
    if (attempt == 100) {
      error = "Cannot find a free temporary name beside the installed AppImage.";
      return false;
    }
    const std::string name = appimage.string() + std::string(kUpdateMark) + std::to_string(CurrentProcessId()) + "-" +
                             std::to_string(attempt);
    fresh = name + std::string(kNewSuffix);
    old = name + std::string(kOldSuffix);
    if (!std::filesystem::exists(std::filesystem::symlink_status(fresh, ec)) &&
        !std::filesystem::exists(std::filesystem::symlink_status(old, ec))) {
      break;
    }
  }
  const auto give_up = [&](std::string text) {
    std::error_code ignored;
    std::filesystem::remove(fresh, ignored);
    std::filesystem::remove(old, ignored);
    error = std::move(text);
    return false;
  };

  if (!std::filesystem::copy_file(downloaded, fresh, ec)) {
    return give_up(WriteProblem(ec));
  }
  if (chmod(fresh.c_str(), (status.st_mode & 07777) | S_IXUSR) != 0) {
    return give_up("Cannot make the new AppImage executable.");
  }
  SyncFile(fresh, O_RDONLY);
  std::string hash_error;
  const std::string wanted = Sha256FileHex(downloaded, hash_error);
  if (wanted.empty() || wanted != Sha256FileHex(fresh, hash_error)) {
    return give_up("The new AppImage could not be verified.");
  }
  if (link(appimage.c_str(), old.c_str()) != 0 && !std::filesystem::copy_file(appimage, old, ec)) {
    return give_up(WriteProblem(ec));
  }
  if (rename(fresh.c_str(), appimage.c_str()) != 0) {
    return give_up("Cannot replace the installed AppImage.");
  }
  SyncFile(appimage.parent_path(), O_RDONLY | O_DIRECTORY);

  const pid_t child = Spawn(appimage, arguments, appimage.parent_path(), error);
  if (child != 0) {
    const auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(kStartWatchMs);
    for (int result = 0; std::chrono::steady_clock::now() < deadline;) {
      if (waitpid(child, &result, WNOHANG) == child) {
        if (!WIFEXITED(result) || WEXITSTATUS(result) != 0) {
          error = "The new version could not be started.";
        }
        break;
      }
      std::this_thread::sleep_for(std::chrono::milliseconds(20));
    }
  }
  if (!error.empty()) {
    error += rename(old.c_str(), appimage.c_str()) == 0 ? " The previous version was kept."
                                                        : " The previous version is beside it, ending in " + old.extension().string() + ".";
    return false;
  }
  std::filesystem::remove(old, ec);
  return true;
}

void CleanAppImageLeftovers(const std::filesystem::path& appimage) {
  if (!IsRegularFile(appimage)) {
    return;
  }
  const std::string prefix = appimage.filename().string() + std::string(kUpdateMark);
  std::vector<std::filesystem::path> leftovers;
  std::error_code ec;
  for (std::filesystem::directory_iterator it(appimage.parent_path(), ec), end; !ec && it != end; it.increment(ec)) {
    const std::string name = it->path().filename().string();
    if (!name.starts_with(prefix) || (!name.ends_with(kNewSuffix) && !name.ends_with(kOldSuffix))) {
      continue;
    }
    const long pid = std::strtol(name.c_str() + prefix.size(), nullptr, 10);
    const bool working = pid > 0 && pid != getpid() && (kill(pid_t(pid), 0) == 0 || errno != ESRCH);
    if (!working && IsRegularFile(it->path())) {
      leftovers.push_back(it->path());
    }
  }
  for (const std::filesystem::path& leftover : leftovers) {
    std::filesystem::remove(leftover, ec);
  }
}

#endif

}  // namespace trg::update
