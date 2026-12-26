// Run in place of a restarted launcher: writes down what it was started with.
#include "support/platform.h"

#ifdef _WIN32
#include <shellapi.h>
#endif

#include <cstdio>
#include <fstream>
#include <vector>

namespace {

std::vector<std::string> Arguments(int argc, char** argv) {
  std::vector<std::string> arguments;
#ifdef _WIN32
  (void)argc, (void)argv;
  int count = 0;
  wchar_t** wide = CommandLineToArgvW(GetCommandLineW(), &count);
  for (int i = 0; wide && i < count; ++i) {
    arguments.push_back(platform::Utf8(wide[i]));
  }
  LocalFree(wide);
#else
  arguments.assign(argv, argv + argc);
#endif
  return arguments;
}

std::string Variable(const char* name) {
#ifdef _WIN32
  wchar_t value[32768];
  const std::string text(name);
  const DWORD length = GetEnvironmentVariableW(std::wstring(text.begin(), text.end()).c_str(), value, DWORD(std::size(value)));
  return length ? platform::Utf8(std::wstring(value, length)) : std::string();
#else
  const char* value = std::getenv(name);
  return value ? value : "";
#endif
}

int Mark(const std::vector<std::string>& arguments) {
#ifndef _WIN32
  if (const char* code = std::getenv("ITO_MARKER_FAILS")) {
    return std::atoi(code);
  }
#endif
  const bool hold = arguments.size() >= 4 && arguments[1] == "--hold";
  if (arguments.size() < 2) {
    return 2;
  }
  std::ofstream out(platform::FromUtf8(arguments[hold ? 3 : 1]), std::ios::binary | std::ios::trunc);
  if (!out) {
    return 3;
  }
  out << "argc=" << arguments.size() << '\n';
  for (size_t i = 1; i < arguments.size(); ++i) {
    out << "arg" << i << '=' << arguments[i] << '\n';
  }
  out << "temp=" << Variable("TMP") << '\n';
#ifndef _WIN32
  out << "self=" << platform::Utf8(platform::Self()) << '\n';
  for (const char* name : {"APPIMAGE", "APPDIR", "ARGV0", "OWD", "LD_LIBRARY_PATH"}) {
    out << name << '=' << Variable(name) << '\n';
  }
  std::error_code ec;
  int open = 0;
  for (const auto& entry : std::filesystem::directory_iterator("/proc/self/fd", ec)) {
    if (std::atoi(entry.path().filename().c_str()) > 2) {
      ++open;
    }
  }
  out << "descriptors=" << open - 2 << '\n';  // this file and the listing itself
#endif
  out << "done=1\n";
  out.close();
  if (hold) {
    platform::Pause(std::atoi(arguments[2].c_str()));
  }
  return 0;
}

}  // namespace

#ifdef _WIN32
int WINAPI WinMain(HINSTANCE, HINSTANCE, LPSTR, int) { return Mark(Arguments(0, nullptr)); }
#else
int main(int argc, char** argv) { return Mark(Arguments(argc, argv)); }
#endif
