// What differs from the reference updater in this program: its release, its package and the player's files under its folder.
// No network and no window.

#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <string>
#include <vector>

#include <miniz.h>

#include "support/checks.h"
#include "support/test_isolation.h"
#include "update_config.h"
#include "updater/update_paths.h"
#include "updater/update_zip.h"

namespace {

void WriteFile(const std::filesystem::path& path, const std::string& content) {
    std::error_code ec;
    std::filesystem::create_directories(path.parent_path(), ec);
    std::ofstream(path, std::ios::binary | std::ios::trunc) << content;
}

bool MakeZip(const std::filesystem::path& archive, const std::vector<std::string>& names) {
    mz_zip_archive zip{};
    if (!mz_zip_writer_init_heap(&zip, 0, 0)) return false;
    bool ok = true;
    for (const std::string& name : names) ok = ok && mz_zip_writer_add_mem(&zip, name.c_str(), name.data(), name.size(), MZ_DEFAULT_COMPRESSION);
    void* data = nullptr;
    size_t size = 0;
    ok = ok && mz_zip_writer_finalize_heap_archive(&zip, &data, &size);
    if (ok) WriteFile(archive, std::string(static_cast<const char*>(data), size));
    mz_free(data);
    mz_zip_writer_end(&zip);
    return ok;
}

void TestProductionConfiguration(const std::filesystem::path& temp) {
    const std::filesystem::path install = temp / "It Takes One";
    std::filesystem::create_directories(install);
    trg::update::UpdateConfig config = ito::MakeUpdateConfig(install, nullptr);
    CHECK_SAYING(config.current_version == ITO_MOD_VERSION, "found " + config.current_version);
    CHECK_SAYING(config.releases_url == "https://api.github.com/repos/saulob/it-takes-one/releases/latest", "found " + config.releases_url);
    CHECK_SAYING(config.download_url_prefix == "https://github.com/saulob/it-takes-one/releases/download/", "found " + config.download_url_prefix);
    CHECK(!config.url_filter && !config.release_json_override && !config.sha256_override);
    const auto version = trg::update::ParseVersion("1.2.3");
    CHECK(version.has_value());
    if (version) {
        CHECK_SAYING(config.asset_name(*version) == "ItTakesOne-v1.2.3-windows-x64.zip", "found " + config.asset_name(*version));
        CHECK_SAYING(config.checksum_asset_name(*version) == "ItTakesOne-v1.2.3-windows-x64.zip.sha256", "found " + config.checksum_asset_name(*version));
    }
    CHECK(config.restart_executable == install / "it_takes_one.exe");
    CHECK(!config.install_supported && config.install_unsupported_reason.find("helper is missing") != std::string::npos);
    WriteFile(install / "trg-updater.exe", "helper");
    CHECK(ito::MakeUpdateConfig(install, nullptr).install_supported);

    const std::filesystem::path checkout = temp / "checkout";
    WriteFile(checkout / ".git" / "HEAD", "ref");
    WriteFile(checkout / "tools" / "build.ps1", "script");
    WriteFile(checkout / "build" / "launcher" / "trg-updater.exe", "helper");
    config = ito::MakeUpdateConfig(checkout / "build" / "launcher", nullptr);
    CHECK(!config.install_supported && config.install_unsupported_reason.find("development build") != std::string::npos);
}

void TestPackageAndPlayerPaths() {
    for (const char* path : {"it_takes_one.exe", "trg-updater.exe", "app/files.txt", "app/config/profiles.json", "app/mod/input/WindowsInput.ini",
                             "app/mod/patches/Cake/LevelSpecific/PlayRoom/GoldBerg/RailCart/User/Cart.as.diff", "runtime/python313.zip", "runtime/python313._pth"}) {
        CHECK_SAYING(!trg::update::IsProtectedRelativePath(path), path);
    }
    for (const char* path : {"user/launcher.ini", "User/anything.bin", "logs/launcher_window.log", "saves/slot.bin", "bug_reports.json", "app/bug_report_pending.json",
                             "app/ItTakesOne_P.pak", "app/tools/common.pyc", "trg-updater.pending"}) {
        CHECK_SAYING(trg::update::IsProtectedRelativePath(path), path);
    }
}

void TestPackageArchive(const std::filesystem::path& temp) {
    const trg::update::UpdateConfig config = ito::MakeUpdateConfig(temp, nullptr);
    std::vector<std::string> names = config.required_staged_files;
    names.push_back("app/mod/patches/Cake/LevelSpecific/PlayRoom/GoldBerg/RailCart/User/Cart.as.diff");
    std::string error;

    const std::filesystem::path good = temp / "good.zip", good_staging = temp / "good";
    CHECK(MakeZip(good, names));
    std::filesystem::create_directories(good_staging);
    CHECK_SAYING(trg::update::ExtractZip(good, good_staging, {}, error), error);
    std::filesystem::path root;
    CHECK_SAYING(trg::update::ResolveStagingRoot(good_staging, config.required_staged_files, root, error), error);
    CHECK_SAYING(trg::update::ListStagingFiles(root, error).size() == names.size(), error);

    names.push_back("user/launcher.ini");
    const std::filesystem::path bad = temp / "bad.zip", bad_staging = temp / "bad";
    CHECK(MakeZip(bad, names));
    std::filesystem::create_directories(bad_staging);
    const bool extracted = trg::update::ExtractZip(bad, bad_staging, {}, error);
    CHECK(!extracted || trg::update::ListStagingFiles(bad_staging, error).empty());
}

// The helper that failed restarted the launcher, which tells what became of the update and keeps the helper's log.
void TestPreviousUpdateReported(const std::filesystem::path& temp) {
    const std::filesystem::path install = temp / "reported";
    std::filesystem::create_directories(install);
    const std::filesystem::path workspace = temp / (std::string(trg::update::kWorkspacePrefix) + "old");
    std::filesystem::create_directories(workspace);
    CHECK(trg::update::MarkUpdateWorkspace(workspace));
    WriteFile(workspace / "trg-updater.log", "start\n" + std::string("install root: ") + trg::update::Utf8Path(install) + "\nexit code: 6\n");

    std::vector<std::string> lines;
    trg::update::UpdateConfig config = ito::MakeUpdateConfig(install, nullptr);
    config.log = [&lines](std::string_view text) { lines.emplace_back(text); };
    config.workspace_cleanup = [] {};
    {
        const trg::update::UpdateController controller(config);
        CHECK(controller.snapshot().notice.find("was undone") != std::string::npos);
        CHECK(trg::update::ShowsUpdateBanner(controller.snapshot()));
    }
    CHECK(!lines.empty() && lines.front() == "previous update: start");
    const trg::update::UpdateController again(config);
    CHECK(again.snapshot().notice.empty());
}

// The new launcher opens while its helper still cleans up: a log without its exit code is not a failure yet.
void TestUpdateStillBeingRecorded(const std::filesystem::path& temp) {
    const std::filesystem::path install = temp / "recording";
    std::filesystem::create_directories(install);
    const std::filesystem::path workspace = temp / (std::string(trg::update::kWorkspacePrefix) + "recording");
    std::filesystem::create_directories(workspace);
    CHECK(trg::update::MarkUpdateWorkspace(workspace));
    const std::filesystem::path helper = workspace / "trg-updater.exe", log = workspace / "trg-updater.log";
    CHECK(std::filesystem::copy_file(ITO_MARKER_EXE, helper));
    std::wstring command = L"\"" + helper.wstring() + L"\" --hold 30000 \"" + (workspace / "held.txt").wstring() + L"\"";
    STARTUPINFOW startup{};
    startup.cb = sizeof startup;
    PROCESS_INFORMATION running{};
    CHECK_WIN(CreateProcessW(helper.c_str(), command.data(), nullptr, nullptr, FALSE, CREATE_NO_WINDOW, nullptr, workspace.c_str(),
                             &startup, &running));

    const std::string started = "start\ninstall root: " + trg::update::Utf8Path(install) + "\nreplacement complete\n";
    const std::string restarted = started + "restart start\nrestart complete\n";
    trg::update::UpdateConfig config = ito::MakeUpdateConfig(install, nullptr);
    config.workspace_cleanup = [] {};
    const auto notice = [&] { return trg::update::UpdateController(config).snapshot().notice; };

    WriteFile(log, restarted);
    std::string said = notice();
    CHECK_SAYING(said.empty(), "unfinished log, helper running: " + said);
    CHECK(!std::filesystem::exists(workspace / "reported"));
    WriteFile(log, restarted + "install result: success\nupdate installed and restarted\nexit code: 0\n");
    said = notice();
    CHECK_SAYING(said.empty(), "finished update: " + said);

    WriteFile(log, started + "install result: could not replace a file\nexit code: 6\n");
    CHECK(notice().find("was undone") != std::string::npos);
    CHECK(std::filesystem::remove(workspace / "reported"));

    CHECK(TerminateProcess(running.hProcess, 0) && WaitForSingleObject(running.hProcess, 10000) == WAIT_OBJECT_0);
    CloseHandle(running.hThread);
    CloseHandle(running.hProcess);
    // A launcher opened during the replacement starts a second helper, which is refused: that is no failed update.
    WriteFile(log, started + "another update of this installation is running\nexit code: 10\n");
    said = notice();
    CHECK_SAYING(said.empty(), "refused second helper: " + said);
    WriteFile(log, restarted);
    CHECK(notice().find("did not finish") != std::string::npos);
}

}  // namespace

int main() {
    std::setvbuf(stdout, nullptr, _IONBF, 0);
    isolation::TestTemporaryRoot temporary("ito-update", ITO_SOURCE_DIR);
    checks::Run("the released launcher's update configuration", [&] { TestProductionConfiguration(temporary.path()); });
    checks::Run("the package's paths and the player's", TestPackageAndPlayerPaths);
    checks::Run("a package as tools/package_release.py lays it out", [&] { TestPackageArchive(temporary.path()); });
    checks::Run("a failed update is reported once", [&] { TestPreviousUpdateReported(temporary.path()); });
    checks::Run("an update still being recorded is not a failure", [&] { TestUpdateStillBeingRecorded(temporary.path()); });
    if (!temporary.Cleanup()) {
        checks::Fail(__FILE_NAME__, __LINE__, "cannot clean the temporary folder");
    }
    return checks::Report();
}
