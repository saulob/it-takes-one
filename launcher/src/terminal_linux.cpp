#include "terminal_linux.h"

#include <chrono>
#include <cstdio>
#include <string>
#include <string_view>
#include <thread>

#include "data_root.h"
#include "environment_linux.h"
#include "python_backend.h"
#include "updater/update_platform.h"

namespace ito {
namespace {

int RunHelper(const DataRoot& root, const std::filesystem::path& resources, const std::vector<std::string>& arguments) {
    PythonBackend helper(root.path, resources);
    std::string error;
    if (!helper.Start(arguments, &error)) {
        std::fprintf(stderr, "%s\n", error.c_str());
        return 1;
    }
    for (int code = 1;;) {
        const bool ended = helper.TakeExit(&code);
        for (const std::string& line : helper.TakeLines()) std::printf("%s\n", line.c_str());
        if (ended) return code;
        std::this_thread::sleep_for(std::chrono::milliseconds(20));
    }
}

}  // namespace

std::optional<int> RunInTerminal(int argc, char** argv, const char* title, const char* version) {
    const std::string_view mode = argc > 1 ? argv[1] : "";
    if (mode == "--version") {
        std::printf("%s %s\n", title, version);
        return 0;
    }
    if (mode != "--check") return std::nullopt;
    CleanEnvironment();
    std::string error;
    const std::optional<DataRoot> root = FindDataRoot(SystemDataRootFacts(), &error);
    if (!root) {
        std::fprintf(stderr, "%s\n", error.c_str());
        return 1;
    }
    return RunHelper(*root, ResourcesOf(trg::update::CurrentExecutablePath()), {"check"});
}

}  // namespace ito
