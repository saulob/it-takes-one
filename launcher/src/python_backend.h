// The real backend: the bundled Python running app/tools/launcher_backend.py for the player's files in another folder or the same one.
#pragma once

#include <filesystem>

#include "model.h"
#include "process.h"
#include "updater/update_paths.h"

namespace ito {

class PythonBackend : public Backend {
public:
    PythonBackend(std::filesystem::path root, std::filesystem::path resources) : root_(std::move(root)), resources_(std::move(resources)) {}

    bool Start(const std::vector<std::string>& arguments, std::string* error) override {
#ifdef _WIN32
        const std::filesystem::path python = resources_ / L"runtime" / L"python.exe";
#else
        const std::filesystem::path python = resources_ / "runtime" / "bin" / "python3";
#endif
        const std::filesystem::path script = resources_ / L"app" / L"tools" / L"launcher_backend.py";
        for (const std::filesystem::path& needed : {python, script}) {
            std::error_code ignored;
            if (!std::filesystem::is_regular_file(needed, ignored)) {
                *error = "missing " + trg::update::Utf8Path(needed);
                return false;
            }
        }
        std::vector<Argument> all{ArgumentOf("-I"), ArgumentOf("-B"), ArgumentOf("-u"), script.native()};
        for (const std::string& argument : arguments) all.push_back(ArgumentOf(argument));
        all.insert(all.end(), {ArgumentOf("--root"), root_.native()});
        return child_.Start(python, all, root_, error);
    }
    std::vector<std::string> TakeLines() override { return child_.TakeLines(); }
    bool TakeExit(int* code) override { return child_.TakeExit(code); }
    void Cancel() override { child_.Send("cancel\n"); }
    void Kill() override { child_.Kill(); }
    void Detach() override { child_.Detach(); }
    unsigned long pid() const override { return child_.pid(); }

private:
    std::filesystem::path root_, resources_;
    ChildProcess child_;
};

}  // namespace ito
