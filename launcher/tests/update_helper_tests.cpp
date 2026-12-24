// The production trg-updater.exe against isolated installations (from catherine-full-body-pc, adapted to this package).
// Opens no window.

#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <optional>
#include <sstream>
#include <string>
#include <thread>
#include <utility>
#include <vector>

#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>

#include "support/checks.h"
#include "support/test_isolation.h"

namespace {

class TempDir {
 public:
  TempDir() : dir_("ITO Update Test", ITO_SOURCE_DIR) {
    if (!dir_.ok()) {
      std::printf("BLOCKED: cannot create an isolated test folder\n");
      std::exit(isolation::kBlockedExitCode);
    }
    path = dir_.path();
  }
  std::filesystem::path path;

 private:
  isolation::IsolatedTempDir dir_;
};

void WriteFile(const std::filesystem::path& path, const std::string& content) {
  std::error_code ec;
  std::filesystem::create_directories(path.parent_path(), ec);
  std::ofstream file(path, std::ios::binary | std::ios::trunc);
  file.write(content.data(), std::streamsize(content.size()));
}

std::string ReadFile(const std::filesystem::path& path) {
  std::ifstream file(path, std::ios::binary);
  return std::string(std::istreambuf_iterator<char>(file), std::istreambuf_iterator<char>());
}

std::wstring Quote(const std::wstring& argument) {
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
}

// Waits for a started process and ends one that does not finish, so a failed test leaves none behind.
bool Finished(HANDLE process, DWORD limit_ms) {
  if (WaitForSingleObject(process, limit_ms) == WAIT_OBJECT_0) {
    return true;
  }
  TerminateProcess(process, 124);
  WaitForSingleObject(process, 5000);
  return false;
}

bool RunHelper(const std::filesystem::path& helper, const std::filesystem::path& job,
               const std::filesystem::path& working_directory, DWORD& exit_code, std::string& error) {
  std::wstring command = Quote(helper.wstring()) + L" --job " + Quote(job.wstring());
  STARTUPINFOW startup{};
  startup.cb = sizeof(startup);
  PROCESS_INFORMATION process{};
  if (!CreateProcessW(helper.c_str(), command.data(), nullptr, nullptr, FALSE, CREATE_NO_WINDOW, nullptr,
                      working_directory.c_str(), &startup, &process)) {
    error = "CreateProcessW: Windows error " + std::to_string(GetLastError());
    return false;
  }
  const bool finished = Finished(process.hProcess, 30000);
  GetExitCodeProcess(process.hProcess, &exit_code);
  CloseHandle(process.hThread);
  CloseHandle(process.hProcess);
  if (!finished) {
    error = "the helper did not end within 30 s";
  }
  return finished;
}

bool WaitForMarker(const std::filesystem::path& path) {
  for (int attempt = 0; attempt < 200; ++attempt) {
    if (std::filesystem::exists(path)) {
      const std::string text = ReadFile(path);
      if (text.find("done=1") != std::string::npos) {
        return true;
      }
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(50));
  }
  return false;
}

using Files = std::vector<std::pair<std::string, std::string>>;

std::string Hash(const std::string& bytes) {
  std::uint64_t hash = 14695981039346656037ull;
  for (const unsigned char c : bytes) {
    hash ^= c;
    hash *= 1099511628211ull;
  }
  char text[17];
  std::snprintf(text, sizeof(text), "%016llx", static_cast<unsigned long long>(hash));
  return text;
}

// Everything the launcher keeps for the player under its folder, and a file of the player's beside the package's own.
const Files& PlayerData() {
  static const Files files = {
      {"user/launcher.ini", "window settings"},
      {"user/bug_reports.json", "bug report receipts"},
      {"user/bug_report_pending.json", "pending bug reports"},
      {"user/bug_report_pending.lock", "report lock"},
      {"logs/launcher_window.log", "window log"},
      {"logs/launcher_helper.log", "helper log"},
      {"trg-updater.log", "updater log"},
      {"app/mod/Script/ItTakesOne/Mine.as", "a script the player added"},
  };
  return files;
}

// The package's own files; a version tag in each tells the releases apart. The last one is the one the tests lock.
Files ReleaseFiles(const std::string& tag, const std::string& launcher, const std::string& helper, const char* python_dll) {
  Files files = {
      {"it_takes_one.exe", launcher},
      {"trg-updater.exe", helper},
      {"app/config/mod.json", "mod " + tag},
      {"app/mod/manifest.json", "manifest " + tag},
      {"app/tools/launcher_backend.py", "backend " + tag},
      {"runtime/python.exe", "python " + tag},
      {std::string(python_dll), "python dll " + tag},
      {"app/licenses/THIRD-PARTY-LICENSES.txt", "licenses " + tag},
      {"runtime/vcruntime140.dll", "vcruntime " + tag},
  };
  return files;
}

// app/files.txt as tools/package_launcher.py writes it, itself included.
void AddFileList(Files& files) {
  std::string list = "app/files.txt\n";
  for (const auto& entry : files) {
    list += entry.first + "\n";
  }
  files.insert(files.begin(), {"app/files.txt", list});
}

void WriteAll(const std::filesystem::path& root, const Files& files) {
  for (const auto& [name, content] : files) {
    WriteFile(root / std::filesystem::path(name), content);
  }
}

bool AllIntact(const std::filesystem::path& root, const Files& files) {
  for (const auto& [name, content] : files) {
    const std::string now = ReadFile(root / std::filesystem::path(name));
    if (now != content || Hash(now) != Hash(content)) {
      return false;
    }
  }
  return true;
}

std::string ManifestOf(const Files& files) {
  std::string text;
  for (const auto& entry : files) {
    text += entry.first + "\n";
  }
  return text;
}

bool HasLeftovers(const std::filesystem::path& install) {
  std::error_code ec;
  for (const auto& entry : std::filesystem::recursive_directory_iterator(install, ec)) {
    if (entry.path().filename().string().rfind(".trg-update-", 0) == 0) {
      return true;
    }
  }
  return false;
}

struct Scenario {
  TempDir temp;
  // The helpers inherit this, so their workspace and recovery copies are looked for inside the scenario.
  isolation::ScopedTemporaryFolder temporary{temp.path};
  std::filesystem::path install = temp.path / "install";
  std::filesystem::path workspace = temp.path / "ito-update-helper";
  std::filesystem::path staging = workspace / "staging";
  std::filesystem::path backup = workspace / "backup";
  std::filesystem::path manifest = workspace / "manifest.txt";
  std::filesystem::path job = workspace / "job.txt";
  std::filesystem::path log = workspace / "trg-updater.log";
  std::filesystem::path helper = workspace / "trg-updater.exe";
  std::filesystem::path marker_output = temp.path / "marker output.txt";
  std::filesystem::path parent_output = temp.path / "parent output.txt";
  std::string old_launcher;
  std::string new_launcher;
  std::string old_helper;
  std::string new_helper;
  Files old_release;
  Files new_release;
  PROCESS_INFORMATION parent{};

  Scenario() {
    const std::filesystem::path marker = ITO_MARKER_EXE;
    const std::filesystem::path production = ITO_UPDATER_EXE;
    old_launcher = ReadFile(marker);
    new_launcher = old_launcher + std::string("\0ito 0.1.1", 10);
    old_helper = ReadFile(production);
    new_helper = old_helper + std::string("\0ito helper 0.1.1", 17);
    old_release = ReleaseFiles("0.1.0", old_launcher, old_helper, "runtime/python313.dll");
    old_release.insert(old_release.end() - 1, {"app/mod/Script/ItTakesOne/Old.as", "a script 0.1.1 no longer has"});
    AddFileList(old_release);
    new_release = ReleaseFiles("0.1.1", new_launcher, new_helper, "runtime/python314.dll");
    new_release.insert(new_release.begin() + 2, {"app/mod/Script/ItTakesOne/New.as", "a new script 0.1.1"});
    AddFileList(new_release);
    std::filesystem::create_directories(install);
    std::filesystem::create_directories(staging);
    std::filesystem::create_directories(backup);
    WriteFile(workspace / "owner.txt", "it-takes-one");
    WriteAll(install, old_release);
    WriteAll(install, PlayerData());
    WriteAll(staging, new_release);
    WriteFile(manifest, ManifestOf(new_release));
    WriteFile(helper, old_helper);
  }

  void WriteJob(const std::filesystem::path& restart, const std::string& manifest_text = {}) {
    if (!manifest_text.empty()) {
      WriteFile(manifest, manifest_text);
    }
    std::string text = "format=1\n";
    text += "parent_pid=" + std::to_string(parent.dwProcessId) + "\n";
    text += "install_dir=" + install.string() + "\n";
    text += "staging_dir=" + staging.string() + "\n";
    text += "backup_dir=" + backup.string() + "\n";
    text += "manifest=" + manifest.string() + "\n";
    text += "restart=" + restart.string() + "\n";
    text += "log=" + log.string() + "\n";
    text += "arg=" + marker_output.string() + "\n";
    text += "arg=--flag=with space\n";
    text += "arg=--launcher\n";
    WriteFile(job, text);
  }

  bool StartParent(int hold_ms) {
    const std::filesystem::path marker = ITO_MARKER_EXE;
    std::wstring command = Quote(marker.wstring()) + L" --hold " + std::to_wstring(hold_ms) + L" " +
                           Quote(parent_output.wstring());
    STARTUPINFOW startup{};
    startup.cb = sizeof(startup);
    return CreateProcessW(marker.c_str(), command.data(), nullptr, nullptr, FALSE, CREATE_NO_WINDOW, nullptr,
                          temp.path.c_str(), &startup, &parent) != FALSE;
  }

  ~Scenario() {
    if (parent.hProcess) {
      Finished(parent.hProcess, 5000);
      CloseHandle(parent.hThread);
      CloseHandle(parent.hProcess);
    }
  }
};

bool StartHold(int hold_ms, const std::filesystem::path& output, const std::filesystem::path& folder,
               PROCESS_INFORMATION& process) {
  const std::filesystem::path marker = ITO_MARKER_EXE;
  std::wstring command = Quote(marker.wstring()) + L" --hold " + std::to_wstring(hold_ms) + L" " + Quote(output.wstring());
  STARTUPINFOW startup{};
  startup.cb = sizeof(startup);
  return CreateProcessW(marker.c_str(), command.data(), nullptr, nullptr, FALSE, CREATE_NO_WINDOW, nullptr,
                        folder.c_str(), &startup, &process) != FALSE;
}

std::string LogOf(const Scenario& scenario) {
  return ReadFile(scenario.log);
}

void CheckRestartMarker(const Scenario& scenario) {
  CHECK(WaitForMarker(scenario.marker_output));
  const std::string text = ReadFile(scenario.marker_output);
  CHECK(text.find("arg1=" + scenario.marker_output.string()) != std::string::npos);
  CHECK(text.find("arg2=--flag=with space") != std::string::npos);
  CHECK(text.find("arg3=--launcher") != std::string::npos);
  CHECK(text.find("temp=" + scenario.temp.path.string() + "\n") != std::string::npos);
}

// The helper's own lines tell why a code is not the expected one.
void CheckExit(int line, DWORD found, DWORD expected, const std::string& log) {
  if (found == expected) {
    return;
  }
  checks::Fail(__FILE_NAME__, line, "the helper's exit code",
               "expected " + std::to_string(expected) + ", found " + std::to_string(found));
  std::istringstream lines(log);
  for (std::string text; std::getline(lines, text);) {
    std::printf("    helper log: %s\n", text.c_str());
  }
}

#define CHECK_EXIT(found, expected, log) CheckExit(__LINE__, found, expected, log)

DWORD RunToEnd(Scenario& scenario) {
  DWORD exit_code = 1;
  std::string error;
  CHECK_SAYING(RunHelper(scenario.helper, scenario.job, scenario.workspace, exit_code, error), error);
  return exit_code;
}

// The 0.1.0 helper installs a 0.1.1 package: the launcher, the helper itself, a renamed runtime DLL, a new script and one
// that is gone.
void TestUpdateTo011() {
  Scenario s;
  CHECK_WIN(s.StartParent(750));
  s.WriteJob(s.install / "it_takes_one.exe");
  const DWORD exit_code = RunToEnd(s);
  CHECK_EXIT(exit_code, 0, LogOf(s));
  CheckRestartMarker(s);

  CHECK(AllIntact(s.install, s.new_release));
  CHECK(ReadFile(s.install / "trg-updater.exe") == s.new_helper);
  CHECK(ReadFile(s.install / "trg-updater.exe") != s.old_helper);
  CHECK(AllIntact(s.install, PlayerData()));
  CHECK(!std::filesystem::exists(s.install / "runtime" / "python313.dll"));
  CHECK(!std::filesystem::exists(s.install / "app" / "mod" / "Script" / "ItTakesOne" / "Old.as"));
  CHECK(!HasLeftovers(s.install));
  CHECK(!std::filesystem::exists(s.staging) && !std::filesystem::exists(s.backup));
  CHECK(!std::filesystem::exists(s.job));

  const std::string log = LogOf(s);
  CHECK(log.find("install root: " + s.install.string()) != std::string::npos);
  CHECK(log.find("parent exited") != std::string::npos);
  CHECK(log.find("manifest entries: " + std::to_string(s.new_release.size())) != std::string::npos);
  CHECK(log.find("obsolete files: 2") != std::string::npos);
  CHECK(log.find("backup complete") != std::string::npos);
  CHECK(log.find("replacement complete") != std::string::npos);
  CHECK(log.find("verification complete") != std::string::npos);
  CHECK(log.find("restart complete") != std::string::npos);
  CHECK(log.find("backup time: ") != std::string::npos && log.find("replacement time: ") != std::string::npos);
  CHECK(log.find("cleanup time: ") != std::string::npos);
  CHECK(log.find("exit code: 0") != std::string::npos);
}

// A file that cannot be replaced after others were: every file comes back and the previous launcher restarts.
void TestLockedFileRollsBack() {
  Scenario s;
  CHECK_WIN(s.StartParent(300));
  s.WriteJob(s.install / "it_takes_one.exe");
  const std::filesystem::path locked = s.install / "runtime" / "vcruntime140.dll";
  HANDLE hold = CreateFileW(locked.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING,
                            FILE_ATTRIBUTE_NORMAL, nullptr);
  CHECK_WIN(hold != INVALID_HANDLE_VALUE);
  const DWORD exit_code = RunToEnd(s);
  if (hold != INVALID_HANDLE_VALUE) {
    CloseHandle(hold);
  }
  CHECK_EXIT(exit_code, 6, LogOf(s));
  CHECK(AllIntact(s.install, s.old_release));
  CHECK(AllIntact(s.install, PlayerData()));
  CHECK(!std::filesystem::exists(s.install / "app" / "mod" / "Script" / "ItTakesOne" / "New.as"));
  CHECK(!std::filesystem::exists(s.install / "runtime" / "python314.dll"));
  CHECK(!HasLeftovers(s.install));
  CHECK(!std::filesystem::exists(s.staging) && !std::filesystem::exists(s.backup));
  const std::string log = LogOf(s);
  CHECK(log.find("install failed") != std::string::npos);
  CHECK(log.find("rollback complete") != std::string::npos);
  CHECK(log.find("previous launcher restarted") != std::string::npos);
  CHECK(log.find("exit code: 6") < log.find("previous launcher restarted"));
  CheckRestartMarker(s);
}

// An obsolete file that cannot be removed: what was replaced and what was already removed come back.
void TestLockedObsoleteFileRollsBack() {
  Scenario s;
  CHECK_WIN(s.StartParent(300));
  s.WriteJob(s.install / "it_takes_one.exe");
  const std::filesystem::path locked = s.install / "app" / "mod" / "Script" / "ItTakesOne" / "Old.as";
  HANDLE hold = CreateFileW(locked.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING,
                            FILE_ATTRIBUTE_NORMAL, nullptr);
  CHECK_WIN(hold != INVALID_HANDLE_VALUE);
  const DWORD exit_code = RunToEnd(s);
  if (hold != INVALID_HANDLE_VALUE) {
    CloseHandle(hold);
  }
  CHECK_EXIT(exit_code, 6, LogOf(s));
  CHECK(AllIntact(s.install, s.old_release));
  CHECK(AllIntact(s.install, PlayerData()));
  CHECK(!std::filesystem::exists(s.install / "app" / "mod" / "Script" / "ItTakesOne" / "New.as"));
  CHECK(!HasLeftovers(s.install));
  CHECK(LogOf(s).find("rollback complete") != std::string::npos);
}

// Jobs that would touch player data, leave the installation or place the folders badly change nothing.
void TestRefusedJobs() {
  struct Case {
    const char* name;
    std::string manifest;
    bool restart_outside;
  };
  const std::vector<Case> cases = {
      {"player settings", "it_takes_one.exe\nuser/launcher.ini\n", false},
      {"logs", "it_takes_one.exe\nlogs/launcher_window.log\n", false},
      {"bug report receipts", "it_takes_one.exe\nbug_reports.json\n", false},
      {"a mod pak", "it_takes_one.exe\napp/ItTakesOne_P.pak\n", false},
      {"parent folder", "it_takes_one.exe\n../outside.txt\n", false},
      {"absolute path", "it_takes_one.exe\nC:/outside.txt\n", false},
      {"launcher missing from the manifest", "app/config/mod.json\n", false},
      {"restart outside the installation", "it_takes_one.exe\n", true},
  };
  for (const Case& test : cases) {
    std::printf("  %s\n", test.name);
    checks::scenario = test.name;
    Scenario s;
    WriteFile(s.staging / "user" / "launcher.ini", "replacement settings");
    WriteFile(s.staging / "logs" / "launcher_window.log", "replacement log");
    WriteFile(s.staging / "bug_reports.json", "replacement receipts");
    WriteFile(s.staging / "app" / "ItTakesOne_P.pak", "replacement pak");
    WriteFile(s.temp.path / "outside.txt", "outside");
    const std::filesystem::path outside_program = s.temp.path / "outside.exe";
    if (test.restart_outside) {
      WriteFile(outside_program, s.old_launcher);
    }
    CHECK_WIN(s.StartParent(200));
    s.WriteJob(test.restart_outside ? outside_program : s.install / "it_takes_one.exe", test.manifest);
    const DWORD exit_code = RunToEnd(s);
    CHECK_EXIT(exit_code, 4, LogOf(s));
    CHECK(AllIntact(s.install, s.old_release));
    CHECK(AllIntact(s.install, PlayerData()));
    CHECK(ReadFile(s.temp.path / "outside.txt") == "outside");
    CHECK(!HasLeftovers(s.install));
    const std::string log = LogOf(s);
    CHECK(log.find("exit code: 4") != std::string::npos);
    CHECK(log.find("backup start") == std::string::npos);
    if (test.restart_outside) {
      CHECK(log.find("restart refused") != std::string::npos);
      CHECK(log.find("previous launcher restarted") == std::string::npos);
      CHECK(!std::filesystem::exists(s.marker_output));
    }
  }
}

// The helper runs from a temporary folder, so DLL lookups must be limited before anything else happens.
void TestDllSearchRestricted() {
  const std::string source = ReadFile(std::filesystem::path(ITO_SOURCE_DIR) / "launcher/updater/helper_main.cpp");
  const size_t entry = source.find("WinMain(");
  const size_t limited = source.find("SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_SYSTEM32);", entry);
  const size_t first_call = source.find("CommandLineToArgvW(", entry);
  CHECK(entry != std::string::npos && limited != std::string::npos && limited < first_call);
}

// Why the call above matters. Last: it changes this process's DLL search path for good.
void TestCurrentDirectoryDll() {
  TempDir temp;
  wchar_t system_folder[MAX_PATH] = L"";
  CHECK_WIN(GetSystemDirectoryW(system_folder, MAX_PATH) != 0);
  std::error_code ec;
  std::filesystem::copy_file(std::filesystem::path(system_folder) / "version.dll", temp.path / "ito-cwd-probe.dll", ec);
  CHECK(!ec);
  const std::filesystem::path previous = std::filesystem::current_path();
  std::filesystem::current_path(temp.path);
  HMODULE module = LoadLibraryW(L"ito-cwd-probe.dll");
  CHECK(module != nullptr);
  if (module) {
    FreeLibrary(module);
  }
  CHECK_WIN(SetDllDirectoryW(L""));
  module = LoadLibraryW(L"ito-cwd-probe.dll");
  CHECK(module == nullptr);
  if (module) {
    FreeLibrary(module);
  }
  std::filesystem::current_path(previous);
}

// A second helper for the same installation stops at once while the first waits; the first still installs.
void TestSecondHelperRefused() {
  Scenario s;
  CHECK_WIN(s.StartParent(2500));
  s.WriteJob(s.install / "it_takes_one.exe");

  std::wstring command = Quote(s.helper.wstring()) + L" --job " + Quote(s.job.wstring());
  STARTUPINFOW startup{};
  startup.cb = sizeof(startup);
  PROCESS_INFORMATION first{};
  CHECK_WIN(CreateProcessW(s.helper.c_str(), command.data(), nullptr, nullptr, FALSE, CREATE_NO_WINDOW, nullptr,
                       s.workspace.c_str(), &startup, &first));
  bool waiting = false;
  for (int attempt = 0; attempt < 100 && !waiting; ++attempt) {
    waiting = ReadFile(s.log).find("waiting for parent pid") != std::string::npos;
    if (!waiting) {
      std::this_thread::sleep_for(std::chrono::milliseconds(50));
    }
  }
  CHECK(waiting);

  const std::filesystem::path second_job = s.workspace / "second-job.txt";
  const std::filesystem::path second_log = s.workspace / "second.log";
  std::string text = ReadFile(s.job);
  const size_t at = text.find("log=" + s.log.string());
  CHECK(at != std::string::npos);
  if (at != std::string::npos) {
    text.replace(at, ("log=" + s.log.string()).size(), "log=" + second_log.string());
  }
  WriteFile(second_job, text);
  std::wstring second_command = Quote(s.helper.wstring()) + L" --job " + Quote(second_job.wstring());
  PROCESS_INFORMATION second{};
  CHECK_WIN(CreateProcessW(s.helper.c_str(), second_command.data(), nullptr, nullptr, FALSE, CREATE_NO_WINDOW, nullptr,
                       s.workspace.c_str(), &startup, &second));
  DWORD second_code = 0;
  CHECK(Finished(second.hProcess, 1500));
  GetExitCodeProcess(second.hProcess, &second_code);
  CloseHandle(second.hThread);
  CloseHandle(second.hProcess);
  CHECK_EXIT(second_code, 10, ReadFile(second_log));
  CHECK(ReadFile(second_log).find("another update of this installation is running") != std::string::npos);
  CHECK(AllIntact(s.install, s.old_release));

  DWORD first_code = 1;
  CHECK(Finished(first.hProcess, 20000));
  GetExitCodeProcess(first.hProcess, &first_code);
  CloseHandle(first.hThread);
  CloseHandle(first.hProcess);
  CHECK_EXIT(first_code, 0, LogOf(s));
  CHECK(AllIntact(s.install, s.new_release));
  CHECK(AllIntact(s.install, PlayerData()));
}

template <typename Condition>
bool WaitFor(Condition condition, int limit_ms) {
  for (int waited = 0; waited < limit_ms; waited += 50) {
    if (condition()) {
      return true;
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(50));
  }
  return condition();
}

// The helper killed while files are half replaced, itself and the launcher included: the installation's own (new)
// helper undoes the update from a copy outside the installation and restarts the previous launcher.
void TestAbruptTerminationRecovered() {
  Scenario s;
  CHECK_WIN(s.StartParent(200));
  s.WriteJob(s.install / "it_takes_one.exe");
  HANDLE hold = CreateFileW((s.install / "runtime" / "vcruntime140.dll").c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING,
                            FILE_ATTRIBUTE_NORMAL, nullptr);
  CHECK_WIN(hold != INVALID_HANDLE_VALUE);

  std::wstring command = Quote(s.helper.wstring()) + L" --job " + Quote(s.job.wstring());
  STARTUPINFOW startup{};
  startup.cb = sizeof(startup);
  PROCESS_INFORMATION helper{};
  CHECK_WIN(CreateProcessW(s.helper.c_str(), command.data(), nullptr, nullptr, FALSE, CREATE_NO_WINDOW, nullptr,
                       s.workspace.c_str(), &startup, &helper));
  // vcruntime140.dll comes after every other file in the manifest; the helper retries it for two seconds.
  CHECK(WaitFor([&] { return ReadFile(s.install / "app" / "licenses" / "THIRD-PARTY-LICENSES.txt") == "licenses 0.1.1"; },
                10000));
  CHECK(WaitForSingleObject(helper.hProcess, 0) == WAIT_TIMEOUT);
  TerminateProcess(helper.hProcess, 99);
  CHECK(Finished(helper.hProcess, 5000));
  CloseHandle(helper.hThread);
  CloseHandle(helper.hProcess);
  if (hold != INVALID_HANDLE_VALUE) {
    CloseHandle(hold);
  }

  const std::filesystem::path journal = s.install / "trg-updater.pending";
  CHECK(LogOf(s).find("rollback start") == std::string::npos);
  CHECK(std::filesystem::exists(journal));
  CHECK(ReadFile(s.install / "it_takes_one.exe") == s.new_launcher);
  CHECK(ReadFile(s.install / "trg-updater.exe") == s.new_helper);
  CHECK(AllIntact(s.install, PlayerData()));

  DWORD code = 1;
  // The arguments the launcher hands over, while that launcher is still exiting.
  PROCESS_INFORMATION launcher{};
  CHECK_WIN(StartHold(500, s.temp.path / "launcher output.txt", s.temp.path, launcher));
  std::wstring recover = Quote((s.install / "trg-updater.exe").wstring()) + L" --recover " + Quote(s.install.wstring()) +
                        L" --parent " + std::to_wstring(launcher.dwProcessId);
  PROCESS_INFORMATION process{};
  CHECK_WIN(CreateProcessW((s.install / "trg-updater.exe").c_str(), recover.data(), nullptr, nullptr, FALSE,
                       CREATE_NO_WINDOW, nullptr, s.install.c_str(), &startup, &process));
  CHECK(Finished(process.hProcess, 10000));
  GetExitCodeProcess(process.hProcess, &code);
  CloseHandle(process.hThread);
  CloseHandle(process.hProcess);
  CHECK_EXIT(code, 0, "");
  CHECK(Finished(launcher.hProcess, 5000));
  CloseHandle(launcher.hThread);
  CloseHandle(launcher.hProcess);

  std::filesystem::path copy_log;
  CHECK(WaitFor([&] {
    std::error_code ec;
    for (const auto& entry : std::filesystem::directory_iterator(s.temp.path, ec)) {
      if (entry.path().filename().string().rfind("ito-update-recover-", 0) == 0) {
        copy_log = entry.path() / "trg-updater.log";
      }
    }
    return !copy_log.empty() && ReadFile(copy_log).find("exit code: ") != std::string::npos;
  }, 15000));
  const std::string log = ReadFile(copy_log);
  CHECK(log.find("recovery complete") != std::string::npos);
  CHECK(log.find("exit code: 0") != std::string::npos);
  CHECK(log.find("exit code: 0") < log.find("previous launcher restarted"));
  CHECK(ReadFile(copy_log.parent_path() / "owner.txt") == "it-takes-one");
  CheckRestartMarker(s);
  CHECK(!std::filesystem::exists(journal));
  CHECK(AllIntact(s.install, s.old_release));
  CHECK(!std::filesystem::exists(s.install / "app" / "mod" / "Script" / "ItTakesOne" / "New.as"));
  CHECK(!std::filesystem::exists(s.install / "runtime" / "python314.dll"));
  CHECK(AllIntact(s.install, PlayerData()));
  CHECK(!HasLeftovers(s.install));
  CHECK(!std::filesystem::exists(s.backup));
}

// A recovery that cannot even leave the installation is marked, so the program does not hand over on every start.
void TestRecoveryHandOverFailureMarked() {
  Scenario s;
  const std::filesystem::path journal = s.install / "trg-updater.pending";
  WriteFile(journal, "format=1\nstate=replace\n");
  const std::filesystem::path helper = s.install / "trg-updater.exe";
  std::wstring command = Quote(helper.wstring()) + L" --recover " + Quote(s.install.wstring());
  STARTUPINFOW startup{};
  startup.cb = sizeof(startup);
  PROCESS_INFORMATION process{};
  {
    isolation::ScopedTemporaryFolder missing(s.temp.path / "missing");
    CHECK_WIN(CreateProcessW(helper.c_str(), command.data(), nullptr, nullptr, FALSE, CREATE_NO_WINDOW, nullptr,
                         s.install.c_str(), &startup, &process));
  }
  DWORD code = 0;
  CHECK(Finished(process.hProcess, 10000));
  GetExitCodeProcess(process.hProcess, &code);
  CloseHandle(process.hThread);
  CloseHandle(process.hProcess);
  CHECK_EXIT(code, 12, "");
  CHECK(ReadFile(journal).find("recovery_failed=1") != std::string::npos);
  CHECK(AllIntact(s.install, s.old_release));
  CHECK(AllIntact(s.install, PlayerData()));
}

// Recovery of an installation waits its turn like an update: the helper already working on it keeps it.
void TestRecoveryRefusedDuringUpdate() {
  Scenario s;
  CHECK_WIN(s.StartParent(2500));
  s.WriteJob(s.install / "it_takes_one.exe");
  std::wstring command = Quote(s.helper.wstring()) + L" --job " + Quote(s.job.wstring());
  STARTUPINFOW startup{};
  startup.cb = sizeof(startup);
  PROCESS_INFORMATION first{};
  CHECK_WIN(CreateProcessW(s.helper.c_str(), command.data(), nullptr, nullptr, FALSE, CREATE_NO_WINDOW, nullptr,
                       s.workspace.c_str(), &startup, &first));
  CHECK(WaitFor([&] { return LogOf(s).find("waiting for parent pid") != std::string::npos; }, 5000));

  const std::filesystem::path journal = s.install / "trg-updater.pending";
  const std::string record = "format=1\nstate=backup\nbackup_dir=" + s.backup.string() + "\nrestart=" +
                             (s.install / "it_takes_one.exe").string() + "\nold=app/config/mod.json\n";
  WriteFile(journal, record);
  std::wstring recover = Quote(s.helper.wstring()) + L" --recover " + Quote(s.install.wstring());
  PROCESS_INFORMATION second{};
  CHECK_WIN(CreateProcessW(s.helper.c_str(), recover.data(), nullptr, nullptr, FALSE, CREATE_NO_WINDOW, nullptr,
                       s.workspace.c_str(), &startup, &second));
  DWORD second_code = 0;
  CHECK(Finished(second.hProcess, 5000));
  GetExitCodeProcess(second.hProcess, &second_code);
  CloseHandle(second.hThread);
  CloseHandle(second.hProcess);
  CHECK_EXIT(second_code, 10, LogOf(s));
  CHECK(ReadFile(journal) == record);
  CHECK(AllIntact(s.install, s.old_release));

  DWORD first_code = 1;
  CHECK(Finished(first.hProcess, 20000));
  GetExitCodeProcess(first.hProcess, &first_code);
  CloseHandle(first.hThread);
  CloseHandle(first.hProcess);
  CHECK_EXIT(first_code, 0, LogOf(s));
  CHECK(LogOf(s).find("recovering interrupted update (backup)") != std::string::npos);
  CHECK(!std::filesystem::exists(journal));
  CHECK(AllIntact(s.install, s.new_release));
  CHECK(AllIntact(s.install, PlayerData()));
  CheckRestartMarker(s);
}

// The launcher and the helper are shipped together; each option the launcher passes must be one the helper reads.
void TestLauncherHelperArguments() {
  const std::filesystem::path root = ITO_SOURCE_DIR;
  const std::string platform = ReadFile(root / "launcher/updater/update_platform.cpp");
  const std::string helper = ReadFile(root / "launcher/updater/helper_main.cpp");
  CHECK(platform.find("{\"--job\", Utf8Path(job_file)}") != std::string::npos);
  CHECK(platform.find("{\"--recover\", Utf8Path(install_dir), \"--parent\", std::to_string(CurrentProcessId())}") !=
        std::string::npos);
  for (const char* option : {"L\"--job\"", "L\"--recover\"", "L\"--parent\""}) {
    CHECK(helper.find(option) != std::string::npos);
  }
  // Without it Windows takes a program named "updater" for an installer and asks for administrator rights.
  CHECK(ReadFile(root / "launcher/updater/trg-updater.manifest").find("level=\"asInvoker\"") != std::string::npos);

  // Nothing pending: the hand-over returns at once and changes nothing.
  Scenario s;
  CHECK_WIN(s.StartParent(100));
  std::wstring command = Quote(s.helper.wstring()) + L" --recover " + Quote(s.install.wstring()) + L" --parent " +
                         std::to_wstring(s.parent.dwProcessId);
  STARTUPINFOW startup{};
  startup.cb = sizeof(startup);
  PROCESS_INFORMATION process{};
  CHECK_WIN(CreateProcessW(s.helper.c_str(), command.data(), nullptr, nullptr, FALSE, CREATE_NO_WINDOW, nullptr,
                       s.workspace.c_str(), &startup, &process));
  DWORD code = 1;
  CHECK(Finished(process.hProcess, 5000));
  GetExitCodeProcess(process.hProcess, &code);
  CloseHandle(process.hThread);
  CloseHandle(process.hProcess);
  CHECK_EXIT(code, 0, "");
  CHECK(AllIntact(s.install, s.old_release));
  CHECK(AllIntact(s.install, PlayerData()));
}

}  // namespace

int main() {
  std::setvbuf(stdout, nullptr, _IONBF, 0);
  isolation::TestTemporaryRoot temporary("ito-helper", ITO_SOURCE_DIR);
  checks::Run("update from 0.1.0 to 0.1.1", TestUpdateTo011);
  checks::Run("locked file: complete rollback", TestLockedFileRollsBack);
  checks::Run("locked obsolete file: complete rollback", TestLockedObsoleteFileRollsBack);
  checks::Run("refused jobs", TestRefusedJobs);
  checks::Run("concurrent update refused", TestSecondHelperRefused);
  checks::Run("helper killed during replacement: recovery from the installation", TestAbruptTerminationRecovered);
  checks::Run("recovery that cannot be handed over", TestRecoveryHandOverFailureMarked);
  checks::Run("recovery refused while the installation is being updated", TestRecoveryRefusedDuringUpdate);
  checks::Run("launcher and helper agree on their arguments", TestLauncherHelperArguments);
  checks::Run("helper DLL search", TestDllSearchRestricted);
  checks::Run("current directory leaves the DLL search", TestCurrentDirectoryDll);
  const std::string temporary_folder = temporary.path().string();
  if (!temporary.Cleanup()) {
    checks::Fail(__FILE_NAME__, __LINE__, "cannot clean the temporary folder", temporary_folder);
  }
  return checks::Report();
}
