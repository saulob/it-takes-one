// What only the Linux launcher has: the AppImage as the unit of an update, the player's folder, one launcher at a time and the
// environment of the programs it starts. No window and no network but this program's own server.
#include <fcntl.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

#include <algorithm>
#include <chrono>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iterator>
#include <string>
#include <utility>
#include <vector>

#include "data_root.h"
#include "environment_linux.h"
#include "folder_browser.h"
#include "gaming_mode.h"
#include "process.h"
#include "python_backend.h"
#include "single_instance.h"
#include "support/checks.h"
#include "support/loopback_server.h"
#include "support/loopback_url.h"
#include "support/test_isolation.h"
#include "update_config.h"
#include "updater/sha256.h"
#include "updater/update_paths.h"
#include "updater/update_platform.h"

namespace {

namespace fs = std::filesystem;
using trg::update::UpdateState;

fs::path temp;

std::string Read(const fs::path& path) {
    std::ifstream file(path, std::ios::binary);
    return {std::istreambuf_iterator<char>(file), std::istreambuf_iterator<char>()};
}

void Write(const fs::path& path, const std::string& content) {
    fs::create_directories(path.parent_path());
    std::ofstream(path, std::ios::binary | std::ios::trunc) << content;
}

fs::path Fresh(const std::string& name) {
    static int number = 0;
    const fs::path folder = temp / (std::to_string(++number) + " " + name);
    fs::create_directories(folder);
    return folder;
}

// A program that runs and whose header says AppImage, told apart from others by `tail`.
std::string AppImage(const std::string& tail) {
    std::string image = Read(ITO_MARKER_EXE);
    image.replace(8, 3, "AI\x02");
    return image + tail;
}

bool Wait(const std::function<bool()>& done, int milliseconds = 10000) {
    for (const auto end = platform::Ticks() + static_cast<unsigned long long>(milliseconds); platform::Ticks() < end; platform::Pause(10)) {
        if (done()) return true;
    }
    return done();
}

std::vector<std::string> Names(const fs::path& folder) {
    std::vector<std::string> names;
    for (const auto& entry : fs::directory_iterator(folder)) names.push_back(entry.path().filename().string());
    std::sort(names.begin(), names.end());
    return names;
}

struct Variable {
    Variable(const char* name, const char* value) : name_(name) {
        if (const char* old = std::getenv(name)) old_ = old, had_ = true;
        value ? setenv(name, value, 1) : unsetenv(name);
    }
    ~Variable() { had_ ? setenv(name_, old_.c_str(), 1) : unsetenv(name_); }
    Variable(const Variable&) = delete;
    Variable& operator=(const Variable&) = delete;

private:
    const char* name_;
    std::string old_;
    bool had_ = false;
};

// A small file system of its own inside the temporary folder; ub-run gives this program a private set of mounts.
struct Disk {
    explicit Disk(const std::string& name, const char* options = "size=16m,mode=755") : path(Fresh(name)) {
        mounted = mount("tmpfs", path.c_str(), "tmpfs", 0, options) == 0;
        CHECK_SAYING(mounted, "this check needs the private mounts of ub-run");
    }
    ~Disk() {
        if (mounted) umount2(path.c_str(), 0);
    }
    bool ReadOnly() const { return mount(nullptr, path.c_str(), nullptr, MS_REMOUNT | MS_RDONLY, nullptr) == 0; }
    fs::path path;
    bool mounted = false;
};

// What `act` says when run by an account without rights, from inside `folder`.
std::string AsNobody(const fs::path& folder, const std::function<std::string()>& act) {
    int ends[2];
    if (pipe(ends) != 0) return "no pipe";
    const pid_t child = fork();
    if (child == 0) {
        std::string said = "the account could not be left";
        if (chdir(folder.c_str()) == 0 && (geteuid() != 0 || (setresgid(65534, 65534, 65534) == 0 && setresuid(65534, 65534, 65534) == 0))) said = act();
        const ssize_t written = write(ends[1], said.data(), said.size());
        _exit(written == static_cast<ssize_t>(said.size()) ? 0 : 1);
    }
    close(ends[1]);
    std::string said;
    char buffer[512];
    for (ssize_t count; (count = read(ends[0], buffer, sizeof buffer)) > 0;) said.append(buffer, static_cast<size_t>(count));
    close(ends[0]);
    waitpid(child, nullptr, 0);
    return said;
}

struct Release {
    LoopbackServer server;
    std::string package = AppImage("version 9");
    std::string name = "ItTakesOne-v9.0.0-x86_64.AppImage";
    std::string others;  // more assets, before this system's
    std::string hash;    // of the checksum file; the right one when empty
    bool checksum = true;

    std::string Asset(const std::string& asset, size_t size) {
        return R"({"name":")" + asset + R"(","browser_download_url":")" + server.Url(asset) + R"(","size":)" + std::to_string(size) + "}";
    }
    trg::update::UpdateConfig Publish(const fs::path& appimage, const std::vector<std::string>& arguments) {
        const std::string sum = (hash.empty() ? trg::update::Sha256Hex(package) : hash) + "  " + name + "\n";
        std::string assets = others + Asset(name, package.size());
        if (checksum) assets += "," + Asset(name + ".sha256", sum.size());
        server.Set("latest", {R"({"tag_name":"v9.0.0","html_url":")" + server.Url("release") + R"(","draft":false,"prerelease":false,"assets":[)" + assets + "]}"});
        server.Set(name, {package});
        server.Set(name + ".sha256", {sum});

        trg::update::UpdateConfig config = ito::MakeUpdateConfig(appimage.parent_path(), nullptr);
        config.releases_url = server.Url("latest");
        config.download_url_prefix = server.Url("");
        config.url_filter = [](const std::string& url) { return IsLoopbackUrl(url); };
        config.workspace_cleanup = [] {};
        config.appimage_path = appimage;
        config.install_unsupported_reason = trg::update::AppImageFolderProblem(appimage);
        config.install_supported = config.install_unsupported_reason.empty();
        config.restart_arguments = arguments;
        return config;
    }
};

void Settle(trg::update::UpdateController& updates) {
    CHECK(Wait([&] { return updates.Poll(), !updates.Busy(); }, 20000));
    updates.Poll();
}

void Download(trg::update::UpdateController& updates) {
    updates.StartCheck(true);
    Settle(updates);
    updates.StartDownload();
    Settle(updates);
}

void TestConfiguration() {
    const trg::update::UpdateConfig config = ito::MakeUpdateConfig(temp, nullptr);
    CHECK(config.releases_url == "https://api.github.com/repos/saulob/it-takes-one/releases/latest");
    CHECK(config.download_url_prefix == "https://github.com/saulob/it-takes-one/releases/download/");
    CHECK(!config.url_filter && !config.release_json_override && !config.sha256_override);
    CHECK(config.package_kind == trg::update::UpdatePackageKind::kAppImage);
    const auto version = trg::update::ParseVersion("1.2.3");
    CHECK_SAYING(config.asset_name(*version) == "ItTakesOne-v1.2.3-x86_64.AppImage", config.asset_name(*version));
    CHECK_SAYING(config.checksum_asset_name(*version) == "ItTakesOne-v1.2.3-x86_64.AppImage.sha256", config.checksum_asset_name(*version));
    CHECK(!config.install_supported && config.install_unsupported_reason.find("development build") != std::string::npos);
}

void TestAppImageFacts() {
    const fs::path folder = Fresh("facts");
    const fs::path image = folder / "Meu jogo \u00e9.AppImage", mount = "/tmp/.mount_ItTake123";
    Write(image, AppImage(""));
    CHECK(trg::update::IsAppImageFile(image));
    CHECK(!trg::update::IsAppImageFile(ITO_MARKER_EXE));
    Write(folder / "windows.AppImage", std::string("PK\x03\x04", 4) + std::string(64, '\0'));
    CHECK(!trg::update::IsAppImageFile(folder / "windows.AppImage"));
    std::string arm = AppImage("");
    arm[18] = '\xb7';
    Write(folder / "arm.AppImage", arm);
    CHECK(!trg::update::IsAppImageFile(folder / "arm.AppImage"));
    CHECK(!trg::update::IsAppImageFile(folder / "none"));

    CHECK(trg::update::IsRunningAppImage(image, mount, mount / "usr/bin/it_takes_one"));
    CHECK(!trg::update::IsRunningAppImage(image, mount, "/usr/bin/it_takes_one"));
    CHECK(!trg::update::IsRunningAppImage(mount / "AppRun", mount, mount / "usr/bin/it_takes_one"));
    CHECK(!trg::update::IsRunningAppImage("relative.AppImage", mount, mount / "usr/bin/it_takes_one"));
    CHECK(!trg::update::IsRunningAppImage(folder / "none", mount, mount / "usr/bin/it_takes_one"));
    // Another AppImage that started this program from outside its mount says nothing about this one.
    fs::path found;
    const Variable appimage("APPIMAGE", image.c_str()), appdir("APPDIR", mount.c_str());
    CHECK(!trg::update::HasOriginalAppImage(found));
}

void TestDataRoot() {
    const fs::path base = Fresh("Dados do jogador \u65e5");
    ito::DataRootFacts facts;
    facts.appimage = base / "apps" / "It Takes One.AppImage";
    facts.appdir = base / ".mount_x";
    facts.executable = facts.appdir / "usr/bin/it_takes_one";
    facts.home = (base / "home").string();
    Write(facts.appimage, "x");
    Write(facts.executable, "x");
    std::string error;
    auto root = ito::FindDataRoot(facts, &error);
    CHECK(root && root->path == base / "apps" / "ItTakesOne" && fs::is_directory(root->path));

    // Never inside the mount: what is written there is lost or refused.
    ito::DataRootFacts inside = facts;
    inside.appimage = facts.appdir / "odd.AppImage";
    root = ito::FindDataRoot(inside, &error);
    CHECK(root && root->path == base / "home/.local/share/ItTakesOne");
    inside.chosen = (facts.appdir / "data").string();
    CHECK(!ito::FindDataRoot(inside, &error) && error.find("ITO_DATA_DIR") != std::string::npos);
    CHECK(Names(facts.appdir) == std::vector<std::string>{"usr"});

    facts.chosen = (base / "chosen").string();
    root = ito::FindDataRoot(facts, &error);
    CHECK(root && root->path == base / "chosen");
    facts.chosen = "relative";
    CHECK(!ito::FindDataRoot(facts, &error));
    facts.chosen.clear();

    Disk disk("read only");
    facts.appimage = disk.path / "It Takes One.AppImage";
    Write(facts.appimage, "x");
    CHECK(disk.ReadOnly());
    facts.xdg_data_home = "relative";
    root = ito::FindDataRoot(facts, &error);
    CHECK(root && root->path == base / "home/.local/share/ItTakesOne");
    facts.xdg_data_home = (base / "xdg").string();
    root = ito::FindDataRoot(facts, &error);
    CHECK(root && root->path == base / "xdg/ItTakesOne");
    facts.xdg_data_home = (disk.path / "xdg").string();
    CHECK(!ito::FindDataRoot(facts, &error) && error.find("Move the AppImage") != std::string::npos);

    fs::create_directories(facts.appdir / "usr/share/it-takes-one");
    CHECK(ito::ResourcesOf(facts.executable) == facts.appdir / "usr/share/it-takes-one");
    CHECK(ito::ResourcesOf(base / "plain/it_takes_one") == base / "plain");
}

void TestSingleInstance() {
    using Start = ito::SingleInstance::Start;
    const fs::path folder = Fresh("instance"), other = Fresh("other instance");
    std::atomic<int> woken = 0;
    ito::SingleInstance first(folder);
    CHECK(first.Begin(std::chrono::milliseconds(0)) == Start::kFirst);
    first.SetWake([&] { ++woken; });
    CHECK(!first.TakeShowRequest());
    ito::SingleInstance second(folder);
    CHECK(second.Begin(std::chrono::milliseconds(500)) == Start::kShown);
    CHECK(Wait([&] { return woken == 1; }));
    CHECK(first.TakeShowRequest() && !first.TakeShowRequest());
    ito::SingleInstance elsewhere(other);
    CHECK(elsewhere.Begin(std::chrono::milliseconds(0)) == Start::kFirst);
    // An update gives the place up for the new version and takes it back when that one does not start.
    first.Leave();
    CHECK(second.Begin(std::chrono::milliseconds(0)) == Start::kFirst);
    second.Leave();
    CHECK(first.Begin(std::chrono::milliseconds(0)) == Start::kFirst);
    first.Leave();
    first.Leave();
}

void TestEnvironment() {
    CHECK(ito::WithoutFolder("/a:/tmp/.mount_x/usr/lib:/b", "/tmp/.mount_x") == "/a:/b");
    CHECK(ito::WithoutFolder("/tmp/.mount_x", "/tmp/.mount_x").empty());
    CHECK(ito::WithoutFolder("/tmp/.mount_xy/lib", "/tmp/.mount_x") == "/tmp/.mount_xy/lib");
    const Variable home("PYTHONHOME", "/usr"), path("PYTHONPATH", "/usr/lib"), appdir("APPDIR", "/tmp/.mount_x");
    const Variable libraries("LD_LIBRARY_PATH", "/tmp/.mount_x/usr/lib/compat:/steam/lib"), preload("LD_PRELOAD", "/tmp/.mount_x/usr/lib/a.so");
    ito::CleanEnvironment();
    CHECK(!std::getenv("PYTHONHOME") && !std::getenv("PYTHONPATH") && !std::getenv("LD_PRELOAD"));
    CHECK(std::string(std::getenv("LD_LIBRARY_PATH")) == "/steam/lib");

    CHECK(ito::UnderGamescope("gamescope-0", nullptr) && ito::UnderGamescope("", "gamescope") && !ito::UnderGamescope("", "KDE") && !ito::UnderGamescope(nullptr, nullptr));
}

void TestFolders() {
    const fs::path home = Fresh("casa"), card = Fresh("card");
    for (const char* name : {"beta", "Alpha", "\u00c1rvore", ".hidden", ".local/share/Steam/steamapps/common"}) fs::create_directories(home / name);
    fs::create_directories(home / ".steam");
    fs::create_directory_symlink(home / ".local/share/Steam", home / ".steam/steam");
    fs::create_directories(card / "deck" / "steamapps" / "common");
    Write(home / "file", "x");
    const ito::FolderListing listing = ito::ListFolders(home);
    CHECK(listing.readable && listing.folders == std::vector<std::string>({"Alpha", "beta", "\u00c1rvore"}));
    CHECK(!ito::ListFolders(home / "missing").readable);
    const std::vector<ito::Place> places = ito::UsualPlaces(home, {card});
    CHECK(std::count_if(places.begin(), places.end(), [&](const ito::Place& place) { return place.path == home / ".local/share/Steam/steamapps/common"; }) == 1);
    CHECK(std::any_of(places.begin(), places.end(), [&](const ito::Place& place) { return trg::update::PathIsWithin(place.path, card); }));
}

// The launcher's Python: the one of the package, whatever the system has.
void TestBundledPython() {
    const fs::path resources = Fresh("recursos do launcher"), root = Fresh("dados");
    const fs::path python = resources / "runtime/bin/python3", output = root / "started.txt";
    Write(resources / "app/tools/launcher_backend.py", "");
    ito::PythonBackend backend(root, resources);
    std::string error;
    CHECK(!backend.Start({"status"}, &error) && error.find("runtime/bin/python3") != std::string::npos);
    Write(python, "#!/bin/sh\nprintf '%s\\n' \"$0\" \"$PWD\" \"$@\"\n");
    chmod(python.c_str(), 0755);
    CHECK_SAYING(backend.Start({"status", "a b", "\u00e7"}, &error), error);
    int code = -1;
    std::vector<std::string> lines;
    CHECK(Wait([&] {
        for (std::string& line : backend.TakeLines()) lines.push_back(std::move(line));
        return backend.TakeExit(&code);
    }));
    const std::vector<std::string> expected{python.string(), root.string(), "-I", "-B", "-u", (resources / "app/tools/launcher_backend.py").string(), "status", "a b", "\u00e7", "--root", root.string()};
    CHECK(code == 0 && lines == expected);
}

void TestUpdate() {
    const fs::path folder = Fresh("Jogos \u00e9");
    const fs::path image = folder / "My renamed launcher.AppImage", save = folder / "ItTakesOne/user/save.Nuts", mark = folder / "marca d'\u00e1gua.txt";
    Write(image, AppImage("version 1"));
    Write(save, "a save");
    chmod(image.c_str(), 0750);
    Release release;
    release.others = release.Asset("ItTakesOne-v9.0.0-windows-x64.zip", 10) + "," + release.Asset("ItTakesOne-v9.0.0-windows-x64.zip.sha256", 10) + ",";
    trg::update::UpdateConfig config = release.Publish(image, {mark.string(), "with space", ""});
    std::vector<bool> leaving;
    config.before_restart = [&](bool now) { leaving.push_back(now); };
    // What the AppImage runtime sets and holds open belongs to the old mount.
    const Variable appimage("APPIMAGE", image.c_str()), appdir("APPDIR", "/tmp/.mount_old"), argv0("ARGV0", "old"), owd("OWD", "/");
    const int kept = open("/dev/null", O_RDONLY);
    {
        trg::update::UpdateController updates(config);
        Download(updates);
        CHECK_SAYING(updates.snapshot().state == UpdateState::kReadyToRestart, updates.snapshot().error);
        CHECK(updates.snapshot().asset_name == release.name && updates.snapshot().latest_version == "9.0.0");
        CHECK_SAYING(updates.BeginInstall(), updates.snapshot().error);
    }
    close(kept);
    CHECK(leaving == std::vector<bool>{true});
    CHECK(Read(image) == release.package && Read(save) == "a save");
    struct stat status {};
    CHECK(stat(image.c_str(), &status) == 0 && (status.st_mode & 0777) == 0750);
    CHECK(Wait([&] { return Read(mark).ends_with("done=1\n"); }));
    CHECK(Names(folder) == std::vector<std::string>({"ItTakesOne", image.filename().string(), mark.filename().string()}));
    const std::string said = Read(mark);
    for (const std::string& line : {"self=" + image.string(), std::string("argc=4"), std::string("arg2=with space\narg3=\n"), std::string("APPIMAGE=\n"), std::string("APPDIR=\n"),
                                    std::string("ARGV0=\n"), std::string("OWD=\n"), std::string("descriptors=0\n")}) {
        CHECK_SAYING(said.find(line) != std::string::npos, line + " in " + said);
    }
    for (const std::string& path : release.server.Requests()) CHECK_SAYING(path.find("windows") == std::string::npos, path);
}

struct Refused {
    const char* name;
    std::function<void(Release&)> change;
    const char* says;
};

void TestRefusedDownloads() {
    const Refused cases[] = {
        {"only the Windows package", [](Release& r) { r.name = "ItTakesOne-v9.0.0-windows-x64.zip"; }, "does not include ItTakesOne-v9.0.0-x86_64.AppImage"},
        {"another hash", [](Release& r) { r.hash = std::string(64, 'a'); }, "does not match its SHA-256"},
        {"no hash", [](Release& r) { r.checksum = false; }, "trusted SHA-256"},
        {"a hash that is none", [](Release& r) { r.hash = "sorry"; }, "checksum file is not valid"},
        {"not an AppImage", [](Release& r) { r.package = "PK\x03\x04 a Windows archive"; }, "not an AppImage"},
        {"a program that is no AppImage", [](Release& r) { r.package = Read(ITO_MARKER_EXE); }, "not an AppImage"},
        {"cut short", [](Release&) {}, ""},
    };
    for (const Refused& refused : cases) {
        checks::scenario = refused.name;
        const fs::path folder = Fresh("refused"), image = folder / "It Takes One.AppImage", mark = folder / "started.txt";
        Write(image, AppImage("version 1"));
        Release release;
        refused.change(release);
        trg::update::UpdateController updates(release.Publish(image, {mark.string()}));
        if (!*refused.says) release.server.Set(release.name, {release.package, release.package.size() / 2});
        Download(updates);
        CHECK(updates.snapshot().state == UpdateState::kFailed || updates.snapshot().state == UpdateState::kIdle);
        CHECK_SAYING(!updates.snapshot().error.empty() && updates.snapshot().error.find(refused.says) != std::string::npos, updates.snapshot().error);
        CHECK(!updates.BeginInstall());
        CHECK(Read(image) == AppImage("version 1") && Names(folder) == std::vector<std::string>{"It Takes One.AppImage"});
    }
}

void TestFailedStart() {
    const fs::path folder = Fresh("rollback"), image = folder / "It Takes One.AppImage", mark = folder / "started.txt";
    Write(image, AppImage("version 1"));
    chmod(image.c_str(), 0755);
    Release release;
    trg::update::UpdateConfig config = release.Publish(image, {mark.string()});
    std::vector<bool> leaving;
    config.before_restart = [&](bool now) { leaving.push_back(now); };
    trg::update::UpdateController updates(config);
    Download(updates);
    {
        const Variable fails("ITO_MARKER_FAILS", "127");
        CHECK(!updates.BeginInstall());
    }
    CHECK_SAYING(updates.snapshot().error.find("could not be started. The previous version was kept.") != std::string::npos, updates.snapshot().error);
    CHECK(leaving == std::vector<bool>({true, false}));
    CHECK(Read(image) == AppImage("version 1") && Names(folder) == std::vector<std::string>{"It Takes One.AppImage"});
    CHECK(updates.RetryNeedsInstall() && updates.Retry());
    CHECK(Read(image) == release.package && Wait([&] { return Read(mark).ends_with("done=1\n"); }));
}

void TestDisks() {
    std::string error;
    const fs::path downloaded = Fresh("download") / "update.AppImage";
    Write(downloaded, AppImage("version 9"));
    {
        // The download lies on another file system, from which nothing can be renamed.
        checks::scenario = "another file system";
        Disk disk("card");
        const fs::path image = disk.path / "It Takes One.AppImage", mark = disk.path / "started.txt";
        Write(image, AppImage("version 1"));
        CHECK_SAYING(trg::update::ApplyAppImageUpdate(downloaded, image, {mark.string()}, error), error);
        CHECK(Read(image) == Read(downloaded) && Wait([&] { return Read(mark).ends_with("done=1\n"); }));
        platform::Pause(100);
    }
    {
        checks::scenario = "full disk";
        const std::string size = "size=" + std::to_string((AppImage("").size() * 3 / 2 + 4096) / 4096 * 4) + "k,mode=755";
        Disk disk("full", size.c_str());
        const fs::path image = disk.path / "It Takes One.AppImage";
        Write(image, AppImage("version 1"));
        CHECK(!trg::update::ApplyAppImageUpdate(downloaded, image, {}, error));
        CHECK_SAYING(error.find("disk is full") != std::string::npos, error);
        CHECK(Read(image) == AppImage("version 1") && Names(disk.path) == std::vector<std::string>{"It Takes One.AppImage"});
    }
    {
        checks::scenario = "read-only disk";
        Disk disk("locked");
        const fs::path image = disk.path / "It Takes One.AppImage";
        Write(image, AppImage("version 1"));
        CHECK(disk.ReadOnly());
        CHECK(trg::update::AppImageFolderProblem(image).find("read-only disk") != std::string::npos);
        CHECK(!trg::update::ApplyAppImageUpdate(downloaded, image, {}, error) && error.find("read-only disk") != std::string::npos);
        Release release;
        trg::update::UpdateController updates(release.Publish(image, {}));
        Download(updates);
        CHECK_SAYING(updates.snapshot().error.find("read-only disk") != std::string::npos, updates.snapshot().error);
        CHECK(release.server.Requests() == std::vector<std::string>{"/latest"});
    }
    {
        checks::scenario = "a folder of somebody else";
        const fs::path folder = Fresh("other owner");
        Write(folder / "It Takes One.AppImage", AppImage("version 1"));
        Write(folder / "new", AppImage("version 9"));
        chmod(folder.c_str(), 0555);
        CHECK(AsNobody(folder, [] { return trg::update::AppImageFolderProblem("./It Takes One.AppImage"); }).find("cannot be written to") != std::string::npos);
        const std::string said = AsNobody(folder, [] {
            std::string problem;
            return trg::update::ApplyAppImageUpdate("./new", "./It Takes One.AppImage", {}, problem) ? std::string("replaced") : problem;
        });
        CHECK_SAYING(said.find("cannot be written to") != std::string::npos, said);
        chmod(folder.c_str(), 0755);
        CHECK(Read(folder / "It Takes One.AppImage") == AppImage("version 1"));
    }
}

void TestLeftovers() {
    const fs::path folder = Fresh("leftovers"), image = folder / "It Takes One.AppImage";
    Write(image, AppImage(""));
    const std::string mark = image.filename().string() + ".trg-update-";
    const std::string running = mark + std::to_string(getppid()) + "-0.tmp";
    for (const std::string& name : {mark + "2147483600-0.tmp", mark + "2147483600-0.backup", running, std::string("Other.AppImage.trg-update-2147483600-0.tmp"), mark + "notes.txt"}) Write(folder / name, "x");
    trg::update::CleanAppImageLeftovers(image);
    std::vector<std::string> kept{"It Takes One.AppImage", running, "Other.AppImage.trg-update-2147483600-0.tmp", mark + "notes.txt"};
    std::sort(kept.begin(), kept.end());
    CHECK(Names(folder) == kept);
}

}  // namespace

int main(int argc, char** argv) {
    std::setvbuf(stdout, nullptr, _IONBF, 0);
    isolation::TestTemporaryRoot temporary("ito-linux", ITO_SOURCE_DIR);
    temp = temporary.path();
    for (const char* name : {"APPIMAGE", "APPDIR", "ARGV0", "OWD"}) unsetenv(name);
    const std::string part = argc > 1 ? argv[1] : "";
    const std::pair<const char*, void (*)()> tests[] = {
        {"update: the released launcher's configuration", TestConfiguration},
        {"update: what is an AppImage and which one runs", TestAppImageFacts},
        {"launcher: the folder of the player's files", TestDataRoot},
        {"launcher: one launcher for each folder", TestSingleInstance},
        {"launcher: the environment and Gaming Mode", TestEnvironment},
        {"launcher: folders and places of the folder window", TestFolders},
        {"launcher: the package's own Python", TestBundledPython},
        {"update: check, download, replace, restart", TestUpdate},
        {"update: downloads that are refused", TestRefusedDownloads},
        {"update: a new version that does not start", TestFailedStart},
        {"update: disks and permissions", TestDisks},
        {"update: what an interrupted update left", TestLeftovers},
    };
    for (const auto& [name, test] : tests) {
        if (part.empty() || (part == "--updates") == (std::string(name).rfind("update:", 0) == 0)) checks::Run(name, test);
    }
    // Links would stop the removal of the temporary folder.
    for (const auto& entry : fs::recursive_directory_iterator(temp)) {
        if (entry.is_symlink()) fs::remove(entry.path());
    }
    if (!temporary.Cleanup()) checks::Fail(__FILE_NAME__, __LINE__, "cannot clean the temporary folder");
    return checks::Report();
}
