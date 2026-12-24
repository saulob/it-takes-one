// The output tools/_test_report.ps1 reads: the test's name, "  FAILED file:line: what [case]" for each failed check, then
// "<name> ... ok (n ms)".
#pragma once

#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>

#include <cstdio>
#include <string>

namespace checks {

inline int failures = 0;
inline int ran = 0;
inline std::string scenario;  // part of the case of every failed check while set

inline void Fail(const char* file, int line, const std::string& what, const std::string& found = {}) {
  ++failures;
  std::string detail = scenario;
  if (!found.empty()) {
    detail += (detail.empty() ? "" : ": ") + found;
  }
  for (char& c : detail) {
    if (c == '[') c = '(';
    if (c == ']') c = ')';
  }
  std::printf("  FAILED %s:%d: %s%s\n", file, line, what.c_str(), detail.empty() ? "" : (" [" + detail + "]").c_str());
}

template <typename Test>
void Run(const char* name, Test test) {
  const int before = failures;
  const ULONGLONG began = GetTickCount64();
  scenario.clear();
  std::printf("%s\n", name);
  test();
  scenario.clear();
  std::printf("%s ... %s (%llu ms)\n", name, failures == before ? "ok" : "FAIL", GetTickCount64() - began);
  ++ran;
}

inline int Report() {
  std::printf("Ran %d tests\n%s\n", ran, failures ? "FAILED" : "OK");
  return failures ? 1 : 0;
}

}  // namespace checks

// `found` is read only when the check fails.
#define CHECK_SAYING(cond, found)                          \
  do {                                                     \
    if (!(cond)) {                                         \
      checks::Fail(__FILE_NAME__, __LINE__, #cond, found); \
    }                                                      \
  } while (0)

// Not through CHECK_SAYING, so that macros in the condition are printed as written.
#define CHECK(cond)                                 \
  do {                                              \
    if (!(cond)) {                                  \
      checks::Fail(__FILE_NAME__, __LINE__, #cond); \
    }                                               \
  } while (0)

// For a condition whose failure leaves a Windows error code behind.
#define CHECK_WIN(cond)                                                                             \
  do {                                                                                              \
    if (!(cond)) {                                                                                  \
      const DWORD check_error = GetLastError();                                                     \
      checks::Fail(__FILE_NAME__, __LINE__, #cond, "Windows error " + std::to_string(check_error)); \
    }                                                                                               \
  } while (0)
