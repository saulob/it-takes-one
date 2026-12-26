#include "update_config.h"

#include <string>
#include <string_view>
#include <system_error>

#include "updater/update_platform.h"

namespace ito {
namespace {

constexpr const char* kReleasesUrl = "https://api.github.com/repos/saulob/it-takes-one/releases/latest";
constexpr const char* kDownloadUrlPrefix = "https://github.com/saulob/it-takes-one/releases/download/";
constexpr const char* kReleaseExecutable = "it_takes_one.exe";
#ifdef _WIN32

// tools/package_release.py builds the archive under this name.
std::string ReleasePackageName(const std::string& core_version) { return "ItTakesOne-v" + core_version + "-windows-x64.zip"; }
#else
// tools/package-linux.sh writes the AppImage under this name.
std::string ReleasePackageName(const std::string& core_version) { return "ItTakesOne-v" + core_version + "-x86_64.AppImage"; }
#endif

}  // namespace

bool IsDevelopmentInstallDir(const std::filesystem::path& install_dir) {
    std::error_code ignored;
    // tools/build.ps1 puts the launcher in build\launcher, inside the checkout.
    for (std::filesystem::path folder = install_dir;; folder = folder.parent_path()) {
        if (std::filesystem::exists(folder / L".git", ignored) && std::filesystem::exists(folder / L"tools" / L"build.ps1", ignored)) return true;
        if (folder == folder.parent_path()) return false;
    }
}

trg::update::UpdateConfig MakeUpdateConfig(const std::filesystem::path& install_dir, WindowLog* log) {
    using trg::update::SemanticVersion;

    trg::update::UpdateConfig config;
    config.current_version = ITO_MOD_VERSION;
    config.releases_url = kReleasesUrl;
    config.download_url_prefix = kDownloadUrlPrefix;
    config.user_agent = std::string("ItTakesOne-Updater/") + ITO_MOD_VERSION;
    config.install_dir = install_dir;
    config.restart_executable = install_dir / kReleaseExecutable;
    config.restart_arguments = trg::update::CurrentProcessArguments();
    config.asset_name = [](const SemanticVersion& version) { return ReleasePackageName(version.CoreString()); };
    config.checksum_asset_name = [](const SemanticVersion& version) { return ReleasePackageName(version.CoreString()) + ".sha256"; };
    // tools/package_release.py reads this list, so that no archive without these files is released.
    config.required_staged_files = {kReleaseExecutable, "trg-updater.exe", "app/files.txt", "app/tools/launcher_backend.py", "app/config/profiles.json",
                                    "app/config/mod.json", "app/mod/manifest.json", "runtime/python.exe"};
#ifdef _WIN32
    std::error_code ignored;
    if (IsDevelopmentInstallDir(install_dir)) {
        config.install_unsupported_reason = "This development build is not updated automatically. Use a release package.";
    } else if (!std::filesystem::exists(install_dir / L"trg-updater.exe", ignored)) {
        config.install_unsupported_reason = "The update helper is missing from this installation. Reinstall this release to enable automatic updates.";
    } else {
        config.install_supported = true;
    }
#else
    config.package_kind = trg::update::UpdatePackageKind::kAppImage;
    if (!trg::update::HasOriginalAppImage(config.appimage_path)) {
        config.install_unsupported_reason = "This development build is not updated automatically. Use a release package.";
    } else {
        trg::update::CleanAppImageLeftovers(config.appimage_path);
        config.install_unsupported_reason = trg::update::AppImageFolderProblem(config.appimage_path);
        config.install_supported = config.install_unsupported_reason.empty();
    }
#endif
    config.log = [log](std::string_view text) {
        if (log) log->Write(text);
    };
    return config;
}

}  // namespace ito
