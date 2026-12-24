// The update configuration of ito-updater-ui (tools\test.ps1 -UpdaterUI): the release's own, except that everything comes
// from this PC and that only the folder that command prepares is updated. Never linked into a release.

#define MakeUpdateConfig MakeReleaseUpdateConfig
#include "../src/update_config.cpp"
#undef MakeUpdateConfig

#include <cstdlib>
#include <string>

#include "support/loopback_url.h"

namespace ito {

trg::update::UpdateConfig MakeUpdateConfig(const std::filesystem::path& install_dir, WindowLog* log) {
    trg::update::UpdateConfig config = MakeReleaseUpdateConfig(install_dir, log);
    const char* port = std::getenv("ITO_UPDATE_TEST_PORT");
    const std::string server = std::string("http://127.0.0.1:") + (port ? port : "0") + "/";
    config.releases_url = server + "latest";
    config.download_url_prefix = server;
    config.url_filter = [](const std::string& url) { return IsLoopbackUrl(url); };
    std::error_code ignored;
    if (!std::filesystem::is_regular_file(install_dir / L"updater-ui-test.txt", ignored)) {
        config.install_supported = false;
        config.install_unsupported_reason = "This test launcher updates only the folder prepared by its test command.";
    }
    return config;
}

}  // namespace ito
