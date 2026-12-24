// The real backend: the bundled Python running app/tools/launcher_backend.py.
#pragma once

#include <filesystem>

#include "model.h"
#include "process.h"

namespace ito {

class PythonBackend : public Backend {
public:
    explicit PythonBackend(std::filesystem::path root) : root_(std::move(root)) {}

    bool Start(const std::vector<std::string>& arguments, std::string* error) override {
        const std::filesystem::path python = root_ / L"runtime" / L"python.exe", script = root_ / L"app" / L"tools" / L"launcher_backend.py";
        for (const std::filesystem::path& needed : {python, script}) {
            std::error_code ignored;
            if (!std::filesystem::is_regular_file(needed, ignored)) {
                *error = "missing " + Narrow(needed.wstring());
                return false;
            }
        }
        std::vector<std::wstring> all{L"-I", L"-B", L"-u", script.wstring()};
        for (const std::string& argument : arguments) all.push_back(Widen(argument));
        return child_.Start(python, all, root_, error);
    }
    std::vector<std::string> TakeLines() override { return child_.TakeLines(); }
    bool TakeExit(int* code) override { return child_.TakeExit(code); }
    void Cancel() override { child_.Send("cancel\n"); }
    void Kill() override { child_.Kill(); }
    void Detach() override { child_.Detach(); }
    unsigned long pid() const override { return child_.pid(); }

private:
    std::filesystem::path root_;
    ChildProcess child_;
};

}  // namespace ito
