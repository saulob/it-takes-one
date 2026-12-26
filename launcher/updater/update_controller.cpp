#include "updater/update_controller.h"

#include <cctype>
#include <chrono>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <iterator>
#include <sstream>
#include <system_error>
#include <thread>
#include <utility>

#include <trg/download.h>

#include "updater/sha256.h"
#include "updater/update_job.h"
#include "updater/update_paths.h"
#include "updater/update_platform.h"
#include "updater/update_zip.h"

namespace trg::update {

struct UpdateController::CheckOutcome {
  std::optional<Release> release;
  std::optional<ReleaseAsset> asset;
  std::optional<ReleaseAsset> checksum_asset;
  bool ignored = false;
  bool up_to_date = false;
  bool available = false;
  bool no_release = false;
};

namespace {

constexpr long long kMaxDownloadBytes = 1ll << 30;
constexpr int kCheckTimeoutMs = 30000;
constexpr int kDownloadTimeoutMs = 30 * 60 * 1000;
constexpr long long kMaxReleaseJsonBytes = 4ll << 20;

bool IsAllowedHost(const UpdateConfig& config, std::string_view url) {
  return config.url_filter ? config.url_filter(std::string(url)) : UrlHostAllowed(url, config.allowed_hosts);
}

bool IsAllowedDownload(const UpdateConfig& config, std::string_view url) {
  return config.url_filter ? config.url_filter(std::string(url))
                           : UrlAllowed(url, config.allowed_hosts, config.download_url_prefix);
}

trg::HttpOptions HttpOptionsFor(const UpdateConfig& config, const char* operation, int total_timeout_ms,
                                long long max_bytes) {
  trg::HttpOptions options;
  options.user_agent = config.user_agent;
  options.operation = operation;
  options.log = [log = config.log](const std::string& text) {
    if (log) {
      log(text);
    }
  };
  options.allow_url = [hosts = config.allowed_hosts, filter = config.url_filter](const std::string& url) {
    return filter ? filter(url) : UrlHostAllowed(url, hosts);
  };
  options.connect_timeout_ms = config.connect_timeout_ms;
  options.receive_timeout_ms = config.receive_timeout_ms;
  options.total_timeout_ms = total_timeout_ms;
  options.max_bytes = max_bytes;
  options.headers = {
      {"Accept", "application/vnd.github+json"},
      {"X-GitHub-Api-Version", "2022-11-28"},
  };
  return options;
}

bool ReadTextFile(const std::filesystem::path& path, std::string& text, std::string& error) {
  std::ifstream file(path, std::ios::binary);
  if (!file) {
    error = "Cannot read the release fixture.";
    return false;
  }
  std::ostringstream stream;
  stream << file.rdbuf();
  text = stream.str();
  if (text.size() > size_t(kMaxReleaseJsonBytes)) {
    error = "The release response is too large.";
    return false;
  }
  return true;
}

void Log(const UpdateConfig& config, std::string_view text) {
  if (config.log) {
    config.log(text);
  }
}

std::string DownloadExtension(const std::string& asset_name) {
  const size_t dot = asset_name.rfind('.');
  if (dot == std::string::npos || asset_name.size() - dot > 12) {
    return ".bin";
  }
  const std::string extension = asset_name.substr(dot);
  for (const char c : extension) {
    if (!std::isalnum(static_cast<unsigned char>(c)) && c != '.') {
      return ".bin";
    }
  }
  return extension;
}

constexpr char kHelperLog[] = "trg-updater.log";
constexpr char kReportedMarker[] = "reported";
// helper_main.cpp's kUpdateInProgress: a second helper turned away, which says nothing of the update at work.
constexpr char kRefusedEnd[] = "\nexit code: 10\n";

constexpr char kParentNote[] = "The last update did not start: the launcher did not close in time. Nothing was changed.";
constexpr char kUndoneNote[] =
    "The last update was undone: a program file could not be replaced. Close every copy of the launcher and the game, "
    "then update again.";
constexpr char kRestartNote[] =
    "The last update was undone: the new version could not be started. The previous version was kept.";
constexpr char kDiskFullNote[] = "The last update did not start: the disk is full. Free some space, then update again.";
constexpr char kRollbackNote[] =
    "The last update failed and the previous files could not be restored. Download the current release and extract it "
    "over the launcher folder.";
constexpr char kNotFinishedNote[] = "The last update did not finish. The Bug Report page can send the details.";
constexpr char kFailedNote[] = "The last update failed. The Bug Report page can send the details.";

std::string HelperLog(const std::filesystem::path& workspace) {
  std::ifstream log(workspace / kHelperLog, std::ios::binary);
  return std::string((std::istreambuf_iterator<char>(log)), std::istreambuf_iterator<char>());
}

bool UpdateSucceeded(const std::string& log) {
  return log.find("install result: success\n") != std::string::npos && log.ends_with("exit code: 0\n");
}

// The exit codes are those of helper_main.cpp.
const char* PreviousUpdateNotice(const std::string& log) {
  constexpr std::string_view kField = "\nexit code: ";
  const size_t at = log.rfind(kField);
  if (at == std::string::npos) {
    return kNotFinishedNote;
  }
  switch (std::atoi(log.c_str() + at + kField.size())) {
    case 3: return kParentNote;
    case 6: return kUndoneNote;
    case 7: return kRestartNote;
    case 11: return kDiskFullNote;
    case 8:
    case 9:
    case 12: return kRollbackNote;
    default: return kFailedNote;
  }
}

}  // namespace

bool ShowsUpdateBanner(const UpdateSnapshot& snapshot) {
  return !snapshot.notice.empty() || snapshot.state == UpdateState::kAvailable ||
         snapshot.state == UpdateState::kDownloading || snapshot.state == UpdateState::kVerifying ||
         snapshot.state == UpdateState::kReadyToRestart || snapshot.state == UpdateState::kFailed ||
         (snapshot.state == UpdateState::kChecking && snapshot.manual_check);
}

UpdateController::WorkspaceCleanup::~WorkspaceCleanup() {
  if (enabled && !path.empty()) {
    RemoveUpdateFolder(path);
  }
}

// The helper that failed restarted this launcher; its log is kept with the launcher's own.
void UpdateController::ReportPreviousUpdates() {
  std::error_code ec;
  const std::filesystem::path root = std::filesystem::temp_directory_path(ec);
  if (ec || root.empty() || config_.install_dir.empty()) {
    return;
  }
  const std::string this_install = "\ninstall root: " + Utf8Path(config_.install_dir) + "\n";
  std::filesystem::file_time_type newest{};
  for (std::filesystem::directory_iterator it(root, ec), end; !ec && it != end; it.increment(ec)) {
    if (!Utf8Path(it->path().filename()).starts_with(kWorkspacePrefix) || !IsUpdateWorkspace(it->path())) {
      continue;
    }
    const std::filesystem::path workspace = it->path();
    // Asked before the log is read: a helper that has ended wrote all of it.
    const bool helper_running = IsProgramRunning(workspace / "trg-updater.exe");
    const std::string log = HelperLog(workspace);
    std::error_code entry;
    if (log.find(this_install) == std::string::npos || UpdateSucceeded(log) || log.ends_with(kRefusedEnd) ||
        (helper_running && log.find("\nexit code: ") == std::string::npos) ||
        std::filesystem::exists(workspace / kReportedMarker, entry)) {
      continue;
    }
    std::istringstream lines(log);
    for (std::string line; std::getline(lines, line);) {
      Log(config_, "previous update: " + line);
    }
    std::ofstream(workspace / kReportedMarker, std::ios::binary) << "reported\n";
    const std::filesystem::file_time_type written = std::filesystem::last_write_time(workspace / kHelperLog, entry);
    if (snapshot_.notice.empty() || written > newest) {
      newest = written;
      snapshot_.notice = PreviousUpdateNotice(log);
    }
  }
}

UpdateController::UpdateController(UpdateConfig config) : config_(std::move(config)) {
  ReportPreviousUpdates();
  // It lists the whole temporary folder: on the UI thread its size would delay the launcher's first frame. Nothing it
  // throws may end the process.
  stale_cleanup_ = std::thread([this, hook = config_.workspace_cleanup] {
    try {
      if (hook) {
        hook();
      } else {
        RemoveStaleUpdateWorkspaces(std::filesystem::file_time_type::clock::now() - std::chrono::hours(24),
                                    &stale_cleanup_stop_);
      }
    } catch (...) {
    }
  });
  snapshot_.current_version = config_.current_version;
  snapshot_.install_supported = config_.install_supported;
  snapshot_.install_unsupported_reason = config_.install_unsupported_reason;
  current_version_ = ParseVersion(config_.current_version);
  if (!current_version_) {
    snapshot_.state = UpdateState::kFailed;
    snapshot_.error = "This build's version could not be read.";
    Log(config_, "Update check disabled: invalid local version");
  }
}

UpdateController::~UpdateController() {
  stale_cleanup_stop_ = true;
  task_.Cancel();
  if (stale_cleanup_.joinable()) {
    stale_cleanup_.join();
  }
}

void UpdateController::StartCheck(bool manual) {
  if (!current_version_ || task_kind_ != TaskKind::kNone) {
    return;
  }
  if (snapshot_.state == UpdateState::kAvailable || snapshot_.state == UpdateState::kDownloading ||
      snapshot_.state == UpdateState::kVerifying || snapshot_.state == UpdateState::kReadyToRestart ||
      snapshot_.state == UpdateState::kNoUpdate) {
    return;
  }
  if (snapshot_.state == UpdateState::kChecking) {
    return;
  }

  snapshot_.state = UpdateState::kChecking;
  snapshot_.manual_check = manual;
  snapshot_.error.clear();
  snapshot_.progress = -1.0f;
  snapshot_.retry_available = false;
  snapshot_.retry_check = false;
  retry_kind_ = RetryKind::kCheck;
  check_outcome_ = std::make_shared<CheckOutcome>();
  task_kind_ = TaskKind::kCheck;

  const UpdateConfig config = config_;
  const SemanticVersion current = *current_version_;
  const std::shared_ptr<CheckOutcome> outcome = check_outcome_;
  const bool started = task_.Start("Checking for updates...", [config, current, outcome](trg::Task& task) {
    std::string json;
    std::string error;
    if (config.release_json_override) {
      if (!ReadTextFile(*config.release_json_override, json, error)) {
        return error;
      }
    } else {
      if (!IsAllowedHost(config, config.releases_url)) {
        return std::string("The update address is not secure.");
      }
      trg::HttpReport report;
      std::vector<std::string> diagnostics;
      trg::HttpOptions options = HttpOptionsFor(config, "release metadata", kCheckTimeoutMs, kMaxReleaseJsonBytes);
      options.report = &report;
      options.log = [&diagnostics](const std::string& text) { diagnostics.push_back(text); };
      error = trg::HttpGet(config.releases_url, json, &task, options);
      // GitHub answers 404 for "latest" while a repository has no published release (or is not public yet).
      if (!error.empty() && report.status == 404) {
        outcome->no_release = true;
        return std::string();
      }
      for (const std::string& line : diagnostics) {
        Log(config, line);
      }
      if (!error.empty()) {
        return error;
      }
    }

    const std::optional<Release> release = ParseRelease(json, &error);
    if (!release) {
      return error.empty() ? std::string("The update response could not be read.") : error;
    }
    outcome->release = *release;
    if (!IsInstallableRelease(*release)) {
      outcome->ignored = true;
      return std::string();
    }
    if (SemanticVersion::Compare(release->version, current) <= 0) {
      outcome->up_to_date = true;
      return std::string();
    }
    if (!config.asset_name) {
      return std::string("The updater has no package name for this build.");
    }
    const std::string name = config.asset_name(release->version);
    if (name.empty()) {
      return std::string("The updater has no package name for this build.");
    }
    const ReleaseAsset* asset = FindAsset(*release, name);
    if (!asset) {
      return "The latest release does not include " + name + ".";
    }
    if (!IsAllowedDownload(config, asset->download_url)) {
      return std::string("The update package address is not secure.");
    }
    if (asset->size == 0 || asset->size > std::uint64_t(kMaxDownloadBytes)) {
      return std::string("The update package has an invalid size.");
    }
    outcome->asset = *asset;
    if (config.checksum_asset_name) {
      const std::string checksum_name = config.checksum_asset_name(release->version);
      if (!checksum_name.empty()) {
        if (const ReleaseAsset* found = FindAsset(*release, checksum_name); found) {
          if (!IsAllowedDownload(config, found->download_url)) {
            return std::string("The checksum address is not secure.");
          }
          outcome->checksum_asset = *found;
        }
      }
    }
    outcome->available = true;
    return std::string();
  });
  if (!started) {
    task_kind_ = TaskKind::kNone;
    snapshot_.manual_check = false;
    FailCheck("The update check could not start.", manual);
  }
}

// The startup check fails quietly (offline, rate limited, assets not uploaded yet); only a requested one shows it.
void UpdateController::FailCheck(std::string error, bool manual) {
  if (manual) {
    Fail(std::move(error), RetryKind::kCheck, true);
    return;
  }
  snapshot_.state = UpdateState::kIdle;
  Log(config_, "Update check failed: " + error);
}

void UpdateController::FinishCheck(trg::Task::State state, const std::string& error) {
  const bool manual = snapshot_.manual_check;
  snapshot_.manual_check = false;
  const std::shared_ptr<CheckOutcome> outcome = std::move(check_outcome_);
  if (state == trg::Task::State::kFailed || state == trg::Task::State::kCancelled || !outcome) {
    FailCheck(error.empty() ? "The update check failed." : error, manual);
    return;
  }
  if (outcome->no_release) {
    release_.reset();
    asset_.reset();
    checksum_asset_.reset();
    snapshot_.state = UpdateState::kNoUpdate;
    snapshot_.no_release = true;
    snapshot_.progress = -1.0f;
    snapshot_.error.clear();
    snapshot_.retry_available = false;
    Log(config_, "No release has been published yet; " + snapshot_.current_version + " is the newest version");
    return;
  }
  if (!outcome->release) {
    FailCheck("The update check failed.", manual);
    return;
  }

  release_ = std::move(outcome->release);
  if (outcome->ignored || outcome->up_to_date || !outcome->available) {
    asset_.reset();
    checksum_asset_.reset();
    snapshot_.state = UpdateState::kNoUpdate;
    snapshot_.progress = -1.0f;
    snapshot_.error.clear();
    snapshot_.retry_available = false;
    Log(config_, "No update available");
    return;
  }

  asset_ = std::move(outcome->asset);
  checksum_asset_ = std::move(outcome->checksum_asset);
  snapshot_.state = UpdateState::kAvailable;
  snapshot_.latest_version = release_->version.ToString();
  snapshot_.release_url =
      IsAllowedHost(config_, release_->html_url) ? release_->html_url : std::string();
  snapshot_.asset_name = asset_->name;
  snapshot_.progress = -1.0f;
  snapshot_.error.clear();
  snapshot_.retry_available = false;
  Log(config_, "Update available: " + snapshot_.latest_version + " (current " + snapshot_.current_version + ")");
}

void UpdateController::StartDownload() {
  if (task_kind_ != TaskKind::kNone || !release_ || !asset_) {
    return;
  }
  if (!config_.install_supported) {
    Fail(config_.install_unsupported_reason.empty() ? "Automatic installation is not available in this build."
                                                    : config_.install_unsupported_reason,
         RetryKind::kCheck, false);
    return;
  }

  std::string error;
  if (!MakeWorkspace(error)) {
    Fail(error, RetryKind::kDownload, false);
    return;
  }
  snapshot_.notice.clear();
  download_path_ = workspace_ / ("update" + DownloadExtension(asset_->name));
  staging_path_ = workspace_ / "staging";
  backup_path_ = workspace_ / "backup";
  manifest_path_ = workspace_ / "manifest.txt";
  staging_root_ = std::make_shared<std::filesystem::path>();
  worker_phase_ = 0;
  snapshot_.state = UpdateState::kDownloading;
  snapshot_.progress = 0.0f;
  snapshot_.error.clear();
  snapshot_.retry_available = false;
  task_kind_ = TaskKind::kDownload;

  const UpdateConfig config = config_;
  const ReleaseAsset asset = *asset_;
  const std::optional<ReleaseAsset> checksum_asset = checksum_asset_;
  const std::filesystem::path download_path = download_path_;
  const std::filesystem::path staging_path = staging_path_;
  const std::filesystem::path manifest_path = manifest_path_;
  const std::shared_ptr<std::filesystem::path> staging_root = staging_root_;

  const bool started = task_.Start("Downloading update...", [this, config, asset, checksum_asset, download_path,
                                                               staging_path, manifest_path, staging_root](trg::Task& task) {
    std::string expected;
    if (config.sha256_override && !config.sha256_override->empty()) {
      if (!IsValidSha256(*config.sha256_override)) {
        return std::string("The update test checksum is not valid.");
      }
      expected = NormalizeSha256(*config.sha256_override);
    } else if (const std::optional<std::string> digest = asset.sha256(); digest) {
      expected = *digest;
    } else if (checksum_asset) {
      std::string checksum;
      std::string error = trg::HttpGet(checksum_asset->download_url, checksum, &task,
                                       HttpOptionsFor(config, "checksum", 20000, 64ll << 10));
      if (!error.empty()) {
        return error;
      }
      if (const std::optional<std::string> checksum_digest = checksum_asset->sha256(); checksum_digest) {
        if (Sha256Hex(checksum) != *checksum_digest) {
          return std::string("The published checksum file does not match its own digest.");
        }
      }
      const std::optional<std::string> parsed = ParseSha256File(checksum);
      if (!parsed) {
        return std::string("The published checksum file is not valid.");
      }
      expected = *parsed;
    } else {
      return std::string("The release does not provide a trusted SHA-256 checksum.");
    }

    trg::HttpOptions download_options = HttpOptionsFor(config, "update package", kDownloadTimeoutMs, kMaxDownloadBytes);
    download_options.progress_total = static_cast<long long>(asset.size);
    download_options.max_bytes = static_cast<long long>(asset.size) + (1ll << 20);
    std::string error = trg::DownloadFile(task, asset.download_url, Utf8Path(download_path), download_options);
    if (!error.empty()) {
      return error;
    }

    std::error_code ec;
    const std::uintmax_t size = std::filesystem::file_size(download_path, ec);
    if (ec || size != asset.size) {
      return std::string("The update download is incomplete.");
    }
    std::string hash_error;
    const std::string actual = Sha256FileHex(download_path, hash_error);
    if (actual.empty()) {
      return hash_error;
    }
    if (actual != expected) {
      return std::string("The downloaded update does not match its SHA-256 checksum.");
    }

    worker_phase_ = 1;
    if (config.package_kind == UpdatePackageKind::kAppImage) {
      return IsAppImageFile(download_path) ? std::string() : std::string("The downloaded update is not an AppImage for this system.");
    }
    ZipLimits limits;
    if (!ExtractZip(download_path, staging_path, limits, error)) {
      return error;
    }
    std::filesystem::path content_root;
    if (!ResolveStagingRoot(staging_path, config.required_staged_files, content_root, error)) {
      return error;
    }
    if (!ValidateStaging(content_root, config.required_staged_files, error)) {
      return error;
    }
    const std::vector<std::string> files = ListStagingFiles(content_root, error);
    if (!error.empty()) {
      return error;
    }
    *staging_root = content_root;
    std::ofstream manifest(manifest_path, std::ios::binary | std::ios::trunc);
    if (!manifest) {
      return std::string("Cannot write the update manifest.");
    }
    for (const std::string& file : files) {
      manifest << file << '\n';
    }
    manifest.close();
    if (!manifest) {
      return std::string("Cannot write the update manifest.");
    }
    return std::string();
  });
  if (!started) {
    task_kind_ = TaskKind::kNone;
    CleanupWorkspace();
    Fail("The update download could not start.", RetryKind::kDownload, false);
  }
}

void UpdateController::FinishDownload(trg::Task::State state, const std::string& error) {
  snapshot_.manual_check = false;
  if (state != trg::Task::State::kDone || !error.empty()) {
    CleanupWorkspace();
    Fail(error.empty() ? "The update download failed." : error, RetryKind::kDownload, false);
    return;
  }
  if (staging_root_ && !staging_root_->empty()) {
    staging_path_ = *staging_root_;
  }
  snapshot_.state = UpdateState::kReadyToRestart;
  snapshot_.progress = 1.0f;
  snapshot_.error.clear();
  snapshot_.retry_available = false;
  Log(config_, "Update downloaded and verified: " + snapshot_.latest_version);
}

bool UpdateController::Retry() {
  if (snapshot_.state != UpdateState::kFailed) {
    return false;
  }
  switch (retry_kind_) {
    case RetryKind::kCheck:
      StartCheck(true);
      return false;
    case RetryKind::kDownload:
      StartDownload();
      return false;
    case RetryKind::kInstall:
      return BeginInstall();
  }
  return false;
}

bool UpdateController::BeginInstall() {
  if (snapshot_.state != UpdateState::kReadyToRestart &&
      !(snapshot_.state == UpdateState::kFailed && retry_kind_ == RetryKind::kInstall)) {
    return false;
  }
  if (!config_.install_supported) {
    snapshot_.state = UpdateState::kFailed;
    snapshot_.error = config_.install_unsupported_reason.empty()
                          ? "Automatic installation is not available in this build."
                          : config_.install_unsupported_reason;
    snapshot_.retry_available = false;
    return false;
  }

  std::string error;
  if (config_.package_kind == UpdatePackageKind::kAppImage) {
    if (config_.before_restart) {
      config_.before_restart(true);
    }
    if (!ApplyAppImageUpdate(download_path_, config_.appimage_path, config_.restart_arguments, error)) {
      if (config_.before_restart) {
        config_.before_restart(false);
      }
      Fail(error, RetryKind::kInstall, false);
      return false;
    }
    Log(config_, "The new AppImage is in place and was started");
    return true;
  }
  const std::filesystem::path helper_source = config_.install_dir / "trg-updater.exe";
  const std::filesystem::path helper = workspace_ / "trg-updater.exe";
  std::error_code ec;
  std::filesystem::copy_file(helper_source, helper, std::filesystem::copy_options::overwrite_existing, ec);
  if (ec) {
    Fail("The update helper is missing from this installation.", RetryKind::kInstall, false);
    return false;
  }
  UpdateJob job;
  job.parent_pid = CurrentProcessId();
  job.install_dir = config_.install_dir;
  job.staging_dir = staging_path_;
  job.backup_dir = backup_path_;
  job.manifest_file = manifest_path_;
  job.restart_executable = config_.restart_executable;
  job.restart_arguments = config_.restart_arguments;
  job.log_file = workspace_ / "trg-updater.log";
  const std::filesystem::path job_file = workspace_ / "job.txt";
  cleanup_.enabled = false;
  if (!WriteUpdateJob(job_file, job, error)) {
    Fail(error, RetryKind::kInstall, false);
    return false;
  }
  if (!LaunchUpdateHelper(helper, job_file, error)) {
    Fail(error, RetryKind::kInstall, false);
    return false;
  }
  install_started_ = true;
  Log(config_, "Update helper started");
  return true;
}

void UpdateController::Cancel() {
  task_.Cancel();
}

void UpdateController::Poll() {
  if (task_kind_ == TaskKind::kNone) {
    return;
  }
  if (task_.running()) {
    if (task_kind_ == TaskKind::kCheck) {
      snapshot_.state = UpdateState::kChecking;
      snapshot_.progress = task_.fraction();
    } else {
      snapshot_.state = worker_phase_.load(std::memory_order_acquire) == 0 ? UpdateState::kDownloading
                                                                            : UpdateState::kVerifying;
      snapshot_.progress = task_.fraction();
    }
    return;
  }

  const TaskKind kind = task_kind_;
  task_kind_ = TaskKind::kNone;
  std::string error;
  const trg::Task::State state = task_.Finish(&error);
  if (kind == TaskKind::kCheck) {
    FinishCheck(state, error);
  } else {
    FinishDownload(state, error);
  }
}

void UpdateController::Fail(std::string error, RetryKind retry, bool check_failure) {
  snapshot_.state = UpdateState::kFailed;
  snapshot_.manual_check = false;
  snapshot_.error = std::move(error);
  snapshot_.progress = -1.0f;
  snapshot_.retry_available = true;
  snapshot_.retry_check = check_failure;
  retry_kind_ = retry;
  Log(config_, "Update error: " + snapshot_.error);
}

bool UpdateController::MakeWorkspace(std::string& error) {
  CleanupWorkspace();
  std::error_code ec;
  const std::filesystem::path root = std::filesystem::temp_directory_path(ec);
  if (ec || root.empty()) {
    error = "Cannot find a temporary folder for the update.";
    return false;
  }
  const auto now = std::chrono::duration_cast<std::chrono::milliseconds>(
                       std::chrono::system_clock::now().time_since_epoch())
                       .count();
  std::filesystem::path workspace;
  bool created = false;
  for (int attempt = 0; attempt < 1000 && !created; ++attempt) {
    workspace = root / (std::string(kWorkspacePrefix) + std::to_string(CurrentProcessId()) + "-" + std::to_string(now) +
                        (attempt == 0 ? std::string() : "-" + std::to_string(attempt)));
    if (PathIsWithin(workspace, config_.install_dir) || PathIsWithin(config_.install_dir, workspace)) {
      error = "The update workspace cannot be inside the installation.";
      return false;
    }
    // Created here, never reused: in a shared temporary folder another account could have prepared that name.
    created = std::filesystem::create_directory(workspace, ec) && !ec;
    ec.clear();
  }
  if (!created) {
    error = "Cannot find a free temporary folder for the update.";
    return false;
  }
  if (ec || !MarkUpdateWorkspace(workspace) || !std::filesystem::create_directory(workspace / "staging", ec) ||
      !std::filesystem::create_directory(workspace / "backup", ec)) {
    if (!RemoveUpdateFolder(workspace)) {
      std::filesystem::remove(workspace, ec);
    }
    error = "Cannot create the update workspace.";
    return false;
  }
  workspace_ = workspace;
  cleanup_.path = workspace;
  cleanup_.enabled = true;
  return true;
}

void UpdateController::CleanupWorkspace() {
  if (install_started_) {
    return;
  }
  if (!workspace_.empty()) {
    RemoveUpdateFolder(workspace_);
  }
  workspace_.clear();
  download_path_.clear();
  staging_path_.clear();
  backup_path_.clear();
  manifest_path_.clear();
  staging_root_.reset();
  cleanup_.path.clear();
  cleanup_.enabled = false;
}

}  // namespace trg::update
