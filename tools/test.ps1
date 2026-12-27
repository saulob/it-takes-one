<#
.SYNOPSIS
  Headless validation: script lint, patcher, prepared-folder build/verify/rollback on a synthetic install, cutscene
  skip and co-op preservation rules, and read-only checks against the real install when it is present.
  No game, launcher, window or audio device is started, and nothing is built unless -BuildLauncherTests asks for it.
.DESCRIPTION
  Every group is a suite in its own process, once per game folder where it is about the game, with TMP and TEMP pointing at
  its own fresh folder, its own log and a time limit; a suite that leaves anything behind fails and the residue is
  reported, not deleted. A run writes validation.log, summary.txt, summary.json and suites\*.log while it goes, also when
  cancelled. The terminal shows each failure once, cut short, with the versions it affects; the logs keep every line.
  Gameplay, UI, controller and audio are validated manually in game.
  The linux-* groups run the native Linux launcher's tests in the WSL distribution UbuntuBuild, which this script starts by itself;
  without it, or with test programs older than their sources, they are blocked and say why.
  linux-proton-setup downloads a pinned GE-Proton and Steam Linux Runtime into this project's folder of UbuntuBuild, about 0.8 GB, and keeps them;
  linux-proton-real starts a small program of Windows with them, compiled by this script, in the game's place.
.PARAMETER Filter
  Runs only the groups whose name matches one of these wildcard patterns, or the groups of a set by its exact name: campaign-smoke,
  campaign-regression, companion-core, checkpoint-recovery, camera-control, patch-integrity, save-safety, versions, launcher-all,
  bug-report-all, updater-all, linux-all, linux-proton-real, release-all, release-compile. A group in several sets runs once. A pattern that matches nothing ends the
  run before any test. release-all and release-compile need a folder of every supported version in -Game and run nothing without it.
.PARAMETER Issue
  Runs only the groups that prove the correction of one or more issues, by number: -Issue 2 or -Issue 2,5. An unknown number ends the
  run before any test. It cannot be combined with -Filter. The version groups compare every folder of -Game. -Issue 1 compiles the test
  programs of both systems first, as -BuildLauncherTests does.
.PARAMETER Platform
  all (the default), windows or linux: which part of the selected groups runs.
.PARAMETER List
  Lists the groups, the sets and the issues and exits.
.PARAMETER Detail
  Prints the whole output of every suite instead of the progress panel.
.PARAMETER BuildLauncherTests
  Compiles the launcher's test programs (ito-launcher-tests, ito-update-tests and ito-update-helper-tests, not the launcher) before the
  groups run, and the ones for Linux when a linux-* group is selected. Without it launcher-ui, launcher-deck, bug-report-ui, updater-ui, updater-config and updater-install are blocked when they are missing or
  older than their sources.
.PARAMETER UpdaterUI
  Manual test, run by a person: it OPENS THE LAUNCHER. Builds ito-updater-ui and trg-updater and updates a throwaway launcher folder under
  the temporary folder from a pretended newer release served on 127.0.0.1, then checks what the update left. Nothing else runs.
.PARAMETER Game
  Game folders to test against; they are only read and nothing in them is started. The groups about the game itself run once for each
  version, and the version groups compare all of them. Folders with the same scripts, bindings and paks are one version, checked
  once and listed each with its result. Without it the folder of ITO_GAME or the default one is used.
.PARAMETER Jobs
  Suites running at the same time, 1 to 4; 1 (the default) runs them one after the other in the order of -List. Suites
  that measure time, compile or start build scripts still run alone.
.PARAMETER LogDirectory
  Log folder instead of the configured one (config\local.json, build\logs without it); each run writes <logs>\validation\run_NNN.
.PARAMETER RealCompile
  Adds the groups that compile with the game's own compiler. real-compile: the original scripts, the last confirmed revision,
  the current sources and the invalid fixtures. overlay-compile: the launcher's pak over the originals. version-compile: the
  scripts of every other version of -Game with the mod, by the main version's engine and bindings. They start the main version's
  executable from the prepared folder, headless (commandlet, no window, rendering or audio), and no other one. engine-prepare: installs
  the mod for each version and each different executable of -Game as a player does, in a temporary launcher folder; it starts a copy of
  each executable, headless.
.EXAMPLE
  .\tools\test.ps1
.EXAMPLE
  .\tools\test.ps1 -Filter cutscene-*
.EXAMPLE
  .\tools\test.ps1 -Filter campaign-smoke
.EXAMPLE
  .\tools\test.ps1 -Issue 2 -Jobs 4
.EXAMPLE
  .\tools\test.ps1 -Issue 1 -Jobs 4
.EXAMPLE
  .\tools\test.ps1 -Filter linux-proton, linux-game-launch -Jobs 2
.EXAMPLE
  .\tools\test.ps1 -Game 'D:\Steam\steamapps\common\ItTakesTwo', 'D:\EA Games\It Takes Two' -Filter versions, campaign-regression
.EXAMPLE
  .\tools\test.ps1 -RealCompile -Filter real-compile
.EXAMPLE
  .\tools\test.ps1 -RealCompile -Filter engine-prepare -Detail
.EXAMPLE
  .\tools\test.ps1 -Game 'D:\Steam\steamapps\common\ItTakesTwo', 'D:\EA Games\It Takes Two' -RealCompile -BuildLauncherTests -Jobs 4
.EXAMPLE
  .\tools\test.ps1 -Filter campaign-regression -Jobs 4
.EXAMPLE
  .\tools\test.ps1 -Game '<folder of version A>', '<folder of version B>', '...' -Filter release-all -BuildLauncherTests -Jobs 4
.EXAMPLE
  .\tools\test.ps1 -Game '<folder of version A>', '<folder of version B>', '...' -RealCompile -Filter release-compile
.EXAMPLE
  .\tools\test.ps1 -UpdaterUI
.NOTES
  Exit code: 0 passed, 1 a suite failed, crashed, timed out or was cancelled, 2 the filter matches nothing or a folder is
  not the game, 3 incomplete (a suite was blocked or did not run, a supported version is missing for a release set, or nothing was verified).
#>
[CmdletBinding()]
param([string[]]$Filter = @(), [string[]]$Issue = @(), [switch]$List, [switch]$Detail, [switch]$RealCompile, [switch]$BuildLauncherTests, [switch]$UpdaterUI, [string[]]$Game = @(),
    [ValidateRange(1, 4)][int]$Jobs = 1, [ValidateSet('all', 'windows', 'linux')][string]$Platform = 'all', [string]$LogDirectory = '')

. (Join-Path $PSScriptRoot '_common.ps1')
. (Join-Path $PSScriptRoot '_test_groups.ps1')
. (Join-Path $PSScriptRoot '_launcher_build.ps1')
. (Join-Path $PSScriptRoot '_progress.ps1')
. (Join-Path $PSScriptRoot '_test_history.ps1')
. (Join-Path $PSScriptRoot '_test_runner.ps1')
. (Join-Path $PSScriptRoot '_test_report.ps1')
. (Join-Path $PSScriptRoot '_linux_tests.ps1')
$root = $script:RepoRoot
$buildOutput = New-Object System.Collections.Generic.List[string]
trap {
    $known = Get-Variable validation -ValueOnly -ErrorAction Ignore
    if (-not $known) { $known = if ($LogDirectory) { Join-Path $LogDirectory 'validation' } else { Join-Path $root 'build\logs\validation' } }
    if (Get-Command Stop-ItoLinuxHost -ErrorAction Ignore) { Stop-ItoLinuxHost }
    Write-ItoRunnerError $_ $known $buildOutput.ToArray()
    exit 1
}
$python = Get-ItoPython

if ($UpdaterUI) {
    if ($Filter.Count -or $Issue.Count -or $List -or $RealCompile -or $BuildLauncherTests -or $Game.Count) { Write-Host '-UpdaterUI cannot be combined with another mode.'; exit 2 }
    . (Join-Path $PSScriptRoot '_updater_ui.ps1')
    exit (Invoke-ItoUpdaterUi $Jobs)
}

function New-Command([string]$File, [string[]]$Arguments = @(), [string]$PathPrefix = '', [string]$Blocked = '') {
    return [pscustomobject]@{ File = $File; Arguments = $Arguments; PathPrefix = $PathPrefix; Blocked = $Blocked }
}

function Invoke-Python([string[]]$Arguments) { return New-Command $python (@('-I', '-B', '-u') + $Arguments) }

function Invoke-UnitModule([string]$Module) {
    return Invoke-Python @((Join-Path $root 'tests\run.py'), $Module)
}

# A compiled test program of the launcher, blocked when it is missing or older than its sources.
function Invoke-CompiledTests([string]$Target, [string]$Part) {
    $program = Join-Path $script:ItoLauncherBuild "bin\$Target.exe"
    if (-not (Test-Path -LiteralPath $program)) { return New-Command '' -Blocked "$Target is not compiled: tools\test.ps1 -BuildLauncherTests" }
    try { $toolchain = Get-ItoToolchain } catch { return New-Command '' -Blocked "MSYS2 CLANG64 is needed to know whether $Target is current" }
    $ErrorActionPreference = 'Continue'
    $savedPath = $env:PATH
    $env:PATH = "$toolchain\bin;$env:PATH"
    try {
        $plan = (& ninja -C $script:ItoLauncherBuild -n $Target 2>&1 | ForEach-Object { "$_" }) -join "`n"
        if ($LASTEXITCODE -ne 0 -or $plan -notmatch 'no work to do') { return New-Command '' -Blocked "$Target is older than its sources: tools\test.ps1 -BuildLauncherTests" }
    } finally { $env:PATH = $savedPath }
    return New-Command $program @($Part | Where-Object { $_ }) -PathPrefix "$toolchain\bin"
}

# The page tests draw on SDL's dummy driver: no window, sound or real child process of the game.
function Invoke-LauncherPageTests([string]$Part) { return Invoke-CompiledTests 'ito-launcher-tests' $Part }

# One command of tools\test-linux.sh, blocked with the reason when its host is not there. The host ends the command first.
function Invoke-Linux([string]$Group, [string[]]$Words, [string[]]$More = @()) {
    if ($script:ItoLinuxProblem) { return New-Command '' -Blocked $script:ItoLinuxProblem }
    return New-Command 'wsl.exe' (Get-ItoLinuxWords $Group $(if ($linuxLimits.ContainsKey($Group)) { $linuxLimits[$Group] } else { $linuxSeconds }) ($Words + $More))
}

# What the version checks of the launcher say about one folder; static identification, not an engine or gameplay check.
function Get-ItoGameVersion([string]$Folder, [int]$Seconds = 120) {
    $code = 'import json,sys; sys.path.insert(0, sys.argv[1]); from pathlib import Path; import game_versions as g; r = g.inspect(Path(sys.argv[2])); ' +
        'print(json.dumps({"main": r["profile"] == g.pg.load_manifest()["profile"], ' +
        '**{k: r.get(k) for k in ("version", "profile", "steam_buildid", "ea_version", "compatible", "reason", "content", "exe_size", "exe_linked")}}))'
    $info = New-Object Diagnostics.ProcessStartInfo($python)
    $info.Arguments = ConvertTo-ItoArgumentString @('-I', '-B', '-c', $code, (Join-Path $root 'tools'), $Folder)
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $process = [Diagnostics.Process]::Start($info)
    $output = $process.StandardOutput.ReadToEndAsync()
    $errors = $process.StandardError.ReadToEndAsync()
    if (-not $process.WaitForExit($Seconds * 1000)) { $process.Kill(); return @{ Name = 'unidentified'; Info = @("folder $Folder", "identification took over $Seconds s") } }
    try {
        if ($process.ExitCode) { throw ($errors.Result.Trim() -split "`n")[-1] }
        $report = $output.Result | ConvertFrom-Json
        $name = if ($report.version) { $report.version } elseif ($report.profile) { $report.profile } else { 'unknown version' }
        $build = if ($report.steam_buildid) { $report.steam_buildid } else { 'none' }
        $installer = if ($report.ea_version) { $report.ea_version } else { 'none' }
        return @{ Name = $name; Content = $report.content; Main = $report.main; Profile = $report.profile; Compatible = $report.compatible; Info = @("folder $Folder",
                "profile $($report.profile) | Steam build $build | EA version $installer",
                "executable $($report.exe_size) bytes, linked $($report.exe_linked)",
                "mod: $(if ($report.compatible) { 'compatible' } else { "needs an adaptation - $($report.reason)" })") }
    } catch { return @{ Name = 'unidentified'; Info = @("folder $Folder", "identification failed: $($_.Exception.Message)") } }
}

$steps = @(
    @{ Name = 'python-version'; Title = 'Python 3.10+ is available'; Run = {
        Invoke-Python @('-c', 'import sys; print(sys.version); sys.exit(0 if sys.version_info >= (3, 10) else 1)') } },
    @{ Name = 'script-lint'; Title = 'Mod scripts and patches: braces, gates, extension-only patches'; Run = {
        Invoke-Python @((Join-Path $root 'tools\script_lint.py')) } },
    @{ Name = 'api-check'; Title = 'Imports, identifiers, receiver hierarchy, member verdicts, every call resolved by scope, argument types, references and const, and reviews against the shipping bindings and original scripts, calibrated on the originals, for the mod, patches and generated modules (staged when the prepared folder is stale; not a compiler; what it derives from the originals is cached by fingerprint)'; Run = {
        Invoke-UnitModule 'test_api_check' } },
    @{ Name = 'import-graph'; Title = 'Import cycles of the scripts as the engine compiles them (originals, patched originals, mod modules) that the game and the known good revision lack, with the full chain; the build 038 cycle reproduced'; Run = {
        Invoke-UnitModule 'test_import_graph' } },
    @{ Name = 'check-cache'; Title = 'API checker cache: exact keys (bindings, originals, patch lines, mod declarations but not bodies), fresh copies, unreadable entries rebuilt, disabled or repository folders refused, stale test groups dropped, cached and computed verdicts equal'; Run = {
        Invoke-UnitModule 'test_check_cache' } },
    @{ Name = 'compile-harness'; Title = 'Real compile harness without the game: probe signatures in the shipping executable (read only), hardware breakpoint debugger on this Python (hit, exit code, timeout kill), UE container reads with freed slots and implausible data, verdicts that need every mod module compiled, warnings shown and judged apart from errors, approval cache (reused only for unchanged scripts, bindings, executable and profile; never after errors or a missing verdict), staging links and copies with marker-checked cleanup, refusals, personal folder snapshot, fixtures, pinned known good revision, revision composition, no launch without a probe'; Run = {
        Invoke-UnitModule 'test_as_compile' } },
    @{ Name = 'crash-report'; Title = 'UE crash context parsing used by launch.ps1'; Run = { Invoke-UnitModule 'test_crash_report' } },
    @{ Name = 'patcher'; Title = 'Strict unified diff application'; Run = { Invoke-UnitModule 'test_patcher' } },
    @{ Name = 'prepare'; Title = 'Prepared folder on a synthetic install: integrity, links, idempotency, rollback, refusals'; Run = {
        Invoke-UnitModule 'test_prepare' } },
    @{ Name = 'incremental'; Title = 'Incremental update: single-file changes, restore, removal, game updates, failure and rollback, links, input mapping pak (prepared folder only, an ini change touches only the pak)'; Run = {
        Invoke-UnitModule 'test_incremental' } },
    @{ Name = 'original-safety'; Title = 'The Steam install stays untouched: real hard links and junctions in isolated folders, bytes, times and attributes compared through prepare, update, rollback, reinstall, removal, read-only files and a failure or kill at every step'; Run = {
        Invoke-UnitModule 'test_original_safety' } },
    @{ Name = 'progress'; Title = 'Build progress: real totals, throttled events, bar and plain output, real-time streaming, clean numbered logs'; Run = {
        Invoke-UnitModule 'test_progress' } },
    @{ Name = 'build-cli'; Title = 'build.ps1 on a synthetic install with a harmless executable: no -RunGame, exit codes, -RunGame blocked by compile errors or a missing verdict with diagnostics in the build log, approval reuse, open game, event import'; Run = {
        Invoke-UnitModule 'test_build_cli' } },
    @{ Name = 'runner-groups'; Title = 'This runner: sets without repeated groups, unknown patterns refused, failures, skipped tests and missing dependencies counted apart, numbered run logs, progress, ETA, time limits, cancellation, parallel suites with their own temp folders'; Run = {
        Invoke-UnitModule 'test_runner_groups' } },
    @{ Name = 'campaign-matrix'; Title = 'docs\CAMPAIGN_MATRIX.md: the seven chapters, with mechanisms, implementations and tests that exist'; Run = {
        Invoke-UnitModule 'test_campaign_matrix' } },
    @{ Name = 'companion-rules'; Title = 'The shipped lease, task, authority, recall and held-death functions together, with May and Cody as human and in both tick orders: waits, switches, deaths, cutscenes, loads, unloaded mechanisms, one mover at a time'; Run = {
        Invoke-UnitModule 'test_companion_core' } },
    @{ Name = 'transitions'; Title = 'Main menu and chapter changes in one process: clock jumps, a clock that starts over, destroyed actors, repeated log lines counted instead of written, small state guards'; Run = {
        Invoke-UnitModule 'test_transitions' } },
    @{ Name = 'cutscene-skip'; Title = 'Solo cutscene skip: single confirmation, co-op unchanged, no automatic skip'; Run = {
        Invoke-UnitModule 'test_cutscene_skip' } },
    @{ Name = 'character-select'; Title = 'Solo character select: Cody/May selection, companion auto-confirmation, transition, co-op unchanged, telemetry export'; Run = {
        Invoke-UnitModule 'test_character_select' } },
    @{ Name = 'launcher'; Title = 'Launcher Play: the original executable with isolated folders and the mod pak, newer mod files, saves, debug HUD off by default, second start, game updates, refusals, Windows errors without a process, evidence and result of each session, no other program started, event protocol'; Run = {
        Invoke-UnitModule 'test_launcher_play' } },
    @{ Name = 'title-screen'; Title = 'Title screen logo: images against the supplied artwork (format, alpha, proportions, colours through the material, no halo), cooked textures, mod pak and incremental update, original untouched, and the installed game''s widget, materials and layout at 720p to 4K, 21:9 and 32:9, read only'; Run = {
        Invoke-UnitModule 'test_title_screen' } },
    @{ Name = 'launcher-build'; Title = 'Launcher folder and build.ps1 options on fake programs: game, saves and logs kept across rebuilds, failed or killed builds, refused outputs, shipped Python running the shipped tools, -Run opening only the launcher with its exit code, options of the development copy'; Run = {
        Invoke-UnitModule 'test_launcher_package' } },
    @{ Name = 'launcher-run'; Title = 'build.ps1 -Run on fake launchers in both PowerShells: waits for the launcher alone and not for the game or a program it opened, returns its exit code, records PID, times and what stayed open, stops nothing when the wait is interrupted'; Run = {
        Invoke-UnitModule 'test_launcher_run' } },
    @{ Name = 'start-watch'; Title = 'Start and end of the game on fake processes: timeline of proven steps, slow or hung starts, error windows, complete private environment, NVIDIA runtime log, programs that outlive the game or keep its output open, cancelled starts, no handle or process left'; Run = {
        Invoke-UnitModule 'test_start_watch' } },
    @{ Name = 'launcher-ui'; Title = 'Launcher pages without a window (SDL dummy driver): protocol, opening that runs only status, Steam asked on request, installation after the click, any version playable once installed, failures with Try Again and Cancel, automatic repair, help before and after the installation, Play and About at 100/150/225% and small sizes, header art, title and author link from 100 to 225%, About buttons and links, contrast, Tab order, Enter and Escape, sponsor link only when pressed, frames at rest, running, minimized and during a move, saved window, simulated backend process'; Run = {
        Invoke-LauncherPageTests '--launcher' } },
    @{ Name = 'launcher-deck'; Title = 'The launcher on whole screens from 1280x720 to 3840x2160 and ultrawide, and with a controller alone, without a window'; Run = {
        Invoke-LauncherPageTests '--deck' } },
    @{ Name = 'bug-report-ui'; Title = 'Bug Report page without a window (SDL dummy driver): log list and choice, description limits and Unicode, preview, sending, failures, cancel, closing, My reports, replies and answers, at 100/150/225%, by keyboard alone'; Run = {
        Invoke-LauncherPageTests '--bug-report' } },
    @{ Name = 'updater'; Title = 'What the shipped updater can do, read from its sources and its build: the releases of this project only, no way to point it elsewhere, no administrator rights, nothing ended by force, test programs never shipped, one version number; the manual simulation waits for the helper, keeps its server and names wrong files'; Run = {
        Invoke-UnitModule 'test_updater' } },
    @{ Name = 'updater-ui'; Title = 'Update banner without a window (SDL dummy driver): inside the header at 100/150/225%, reached by keyboard, a failed download offering to retry'; Run = {
        Invoke-LauncherPageTests '--updates' } },
    @{ Name = 'updater-config'; Title = 'The released update configuration, the package and player paths, a release archive as the launcher reads it, a failed update reported once'; Run = {
        Invoke-CompiledTests 'ito-update-tests' '' } },
    @{ Name = 'updater-install'; Title = 'The production helper on isolated folders: two versions, obsolete files, the helper replacing itself, rollback, refused jobs, a second helper, recovery, the player''s files'; Run = {
        Invoke-CompiledTests 'ito-update-helper-tests' '' } },
    @{ Name = 'updater-package'; Title = 'The archive of a release: its list, name and checksum, nothing of an installation or the game in it, the same rules on both sides'; Run = {
        Invoke-UnitModule 'test_updater_package' } },
    @{ Name = 'updater-mod'; Title = 'The installed mod after an update of the launcher: pak and prepared scripts kept when the mod is the same, the usual update when it is not, other versions of the game, no mod installed'; Run = {
        Invoke-UnitModule 'test_launcher_update' } },
    @{ Name = 'release-dist'; Title = 'tools\package-release.ps1 with stand-ins for both builds: the four files in dist and nothing final in the staging folder, checksums, earlier versions, partial failures, -Check and the move from the old folder'; Run = {
        Invoke-UnitModule 'test_release_dist' } },
    @{ Name = 'release-metadata'; Title = 'The release: one version, newer than the earlier ones, the four file names the updaters ask for, release notes and README, the packages in dist against their checksums and the notes'; Run = {
        Invoke-UnitModule 'test_release_metadata' } },
    @{ Name = 'launcher-info'; Title = 'What the launcher says: shortcuts against the menu, the input file and the default settings, links, credits against the shipped licenses, the bug report service and nothing else on the network, no message about where a copy comes from'; Run = {
        Invoke-UnitModule 'test_launcher_info' } },
    @{ Name = 'bug-report'; Title = 'Bug report: the newest logs, one per session, diagnostics of the same session only, technical details, the preview is exactly what is sent'; Run = {
        Invoke-UnitModule 'test_bug_report' } },
    @{ Name = 'bug-report-privacy'; Title = 'Bug report: names, folders, addresses, account ids and secrets taken out, useful parts kept, saves and pictures never read'; Run = {
        Invoke-UnitModule 'test_report_privacy' } },
    @{ Name = 'bug-report-client'; Title = 'Bug report: requests, limits, timeouts, refusals, cancel, lost answers and one report per sending, on a server of this PC'; Run = {
        Invoke-UnitModule 'test_report_client' } },
    @{ Name = 'bug-report-history'; Title = 'My reports: kept on this PC, statuses and replies, damaged list, unavailable service, two launchers at once'; Run = {
        Invoke-UnitModule 'test_report_history' } },
    @{ Name = 'bug-report-feedback'; Title = 'My reports: Yes, fixed or No, still happening, for the status it answers'; Run = {
        Invoke-UnitModule 'test_report_feedback' } },
    @{ Name = 'bug-report-f5'; Title = 'F5 reports in a bug report: named by place, tied to their session, only the chosen one'; Run = {
        Invoke-UnitModule 'test_report_f5' } },
    @{ Name = 'bug-report-crash'; Title = 'Crash reports: offered for their session, sent only when asked, in pieces, whole or not at all'; Run = {
        Invoke-UnitModule 'test_report_crash' } },
    @{ Name = 'bug-report-integration'; Title = 'The real backend against the real service on this PC: sending, dashboard, reply, answer, removal, restarts of both sides'; Run = {
        Invoke-UnitModule 'test_report_integration' } },
    @{ Name = 'bug-report-mutations'; Title = 'Breaks the bug report system on purpose in a copy and expects its tests to notice'; Run = {
        Invoke-UnitModule 'test_report_mutations' } },
    @{ Name = 'worker'; Title = 'The bug report service: configuration, valid modules, no secret, nothing of it in the launcher, its local server'; Run = {
        Invoke-UnitModule 'test_worker' } },
    @{ Name = 'worker-api'; Title = 'The service: filing, repeated requests, answers, crash report upload'; Run = {
        Invoke-UnitModule 'test_worker_api' } },
    @{ Name = 'worker-admin'; Title = 'The dashboard: token, list, details, statuses, removal, counts'; Run = {
        Invoke-UnitModule 'test_worker_admin' } },
    @{ Name = 'worker-storage'; Title = 'The service: how much is kept, removal, restarts, older tables'; Run = {
        Invoke-UnitModule 'test_worker_storage' } },
    @{ Name = 'worker-security'; Title = 'The service: receipts, web pages, limits, errors that tell nothing'; Run = {
        Invoke-UnitModule 'test_worker_security' } },
    @{ Name = 'worker-ps1'; Title = 'tools\worker.ps1 on a copy with a stand-in for npx: what each option runs, refused configurations'; Run = {
        Invoke-UnitModule 'test_worker_ps1' } },
    @{ Name = 'steam-detection'; Title = 'Steam detection on synthetic libraries: registry views, old and new libraryfolders.vdf, several libraries and installs, broken or missing manifests, spaces and Unicode, no fixed drive or folder name'; Run = {
        Invoke-UnitModule 'test_steam_detection' } },
    @{ Name = 'game-discovery'; Title = 'Browse Game Folder: the game at the chosen folder, below it or around it, several copies, incomplete ones beside a complete one, loose executables, installers and archives, links and junctions, limits, cancel, one file hashed for each copy, a log line for every refusal, the installed mod kept'; Run = {
        Invoke-UnitModule 'test_game_discovery' } },
    @{ Name = 'version-detection'; Title = 'Game versions: structure, name by the native bindings, few files read, any executable, unknown versions that fit, patches placed by context or refused, missing APIs and members, diagnostic without personal data'; Run = {
        Invoke-UnitModule 'test_version_detection' } },
    @{ Name = 'multiversion'; Title = 'Game versions: the registry, automatic choice, a corrected copy read again, one installation and save folder for every version, save backup before a session, the same direct start, no platform program, restart without the mod'; Run = {
        Invoke-UnitModule 'test_multiversion' } },
    @{ Name = 'real-installs'; Title = 'Every game folder of -Game, also equal ones: found, named, installed into a temporary launcher and prepared for Play with a simulated process, few files read, nothing written to the game'; Run = {
        Invoke-UnitModule 'test_real_installs' } },
    @{ Name = 'patch-compatibility'; Title = 'Every patch on every version at hand (-Game): form chosen by the original, recorded results, the same result from the context alone, same additions in every form, original code kept, imports and script lint'; Run = {
        Invoke-UnitModule 'test_patch_compatibility' } },
    @{ Name = 'api-compatibility'; Title = 'Every API, call, type and import of the mod on the bindings and scripts of every version at hand (-Game), the signatures that differ between versions, the surface the launcher checks'; Run = {
        Invoke-UnitModule 'test_api_compatibility' } },
    @{ Name = 'campaign-parity'; Title = 'The seven chapters on every version at hand (-Game): mechanism catalog of all levels, the same rows as the validated build, unpatched campaign scripts that differ between versions'; Run = {
        Invoke-UnitModule 'test_campaign_parity' } },
    @{ Name = 'title-screen-parity'; Title = 'Title screen logo on every version at hand (-Game): the same six original textures, the same result, and a complete mod pak made without writing to the game'; Run = {
        Invoke-UnitModule 'test_title_screen_parity' } },
    @{ Name = 'installation'; Title = 'Installation on a synthetic Steam game: opening and detection without side effects, one pak with the mod and the scripts of the game and no other game file, the version named before installing, originals read from the source, shipped catalogs, update, game updates, states of earlier launchers, reinstall, change of source, real space, progress, saves kept'; Run = {
        Invoke-UnitModule 'test_launcher_install' } },
    @{ Name = 'install-safety'; Title = 'Installation safety: game files and original saves byte for byte, writes to the source denied, no links to the original, junctions and overlapping folders refused, cancel, failure or kill at each stage, rollback, concurrent launchers'; Run = {
        Invoke-UnitModule 'test_install_safety' } },
    @{ Name = 'mod-management'; Title = 'The mod after its installation: the reason of every preparation, scripts and pak reused when nothing changed, a second Play without work, uninstalling at every interruption with the game, saves, logs and other mods kept, a launcher folder that moves, that cannot be written or that starts elsewhere'; Run = {
        Invoke-UnitModule 'test_launcher_mod' } },
    @{ Name = 'script-cache'; Title = 'Precompiled scripts: the whole format, damaged and foreign files, native references of a program, a completed cache without native functions of the original, originals never taken for the mod''s, and the scripts and program of every version at hand (-Game)'; Run = {
        Invoke-UnitModule 'test_script_cache' } },
    @{ Name = 'fast-start'; Title = 'Scripts prepared once, by a simulated engine: made by the installation or the first PLAY after an update, reused by every later start, made anew when scripts, settings, program or version change, no room, cancellation, interruption, damaged results, no loop, failed starts followed by the normal one, uninstall, saves kept, no option or question in the launcher'; Run = {
        Invoke-UnitModule 'test_fast_start' } },
    @{ Name = 'start-times'; Title = 'Start times read from session logs, those of earlier launchers too, and compared only with starts of the same version that reached the menu'; Run = {
        Invoke-UnitModule 'test_start_times' } },
    @{ Name = 'session-log'; Title = 'One session log: stdout, stderr, telemetry, staging, crash report, exit codes, numbering, recovery, paths beyond the Windows limit'; Run = {
        Invoke-UnitModule 'test_session_log' } },
    @{ Name = 'log-privacy'; Title = 'Build log in Windows PowerShell 5.1 and PowerShell 7 without user, machine or command line, also when cut short; mod events without full paths'; Run = {
        Invoke-UnitModule 'test_log_privacy' } },
    @{ Name = 'fullscreen'; Title = 'Solo fullscreen: Cody/May, gameplay overrides, cutscenes, restore, map change, respawn, co-op unchanged'; Run = {
        Invoke-UnitModule 'test_fullscreen' } },
    @{ Name = 'ground-pound'; Title = 'Ground pound pair: partner from the catalog, both buttons, no auto reset needed, independent buttons untouched, co-op unchanged'; Run = {
        Invoke-UnitModule 'test_ground_pound' } },
    @{ Name = 'coop-assist'; Title = 'Solo assist: trail invalidation, recovery, exclusive lease, hose aim and selection, frayed cable bridge, bypass refusal, tiers, inventory'; Run = {
        Invoke-UnitModule 'test_coop_assist' } },
    @{ Name = 'simultaneous'; Title = 'One human Y confirms the partner simultaneous interaction: Wired Up vent-fan cords from the cooked level, both roles, distant companion, custom double interactions and their cancel, minigames left alone, puzzle identification and report'; Run = {
        Invoke-UnitModule 'test_simultaneous' } },
    @{ Name = 'mechanism-catalog'; Title = 'Mechanism catalog from the cooked levels; hose stages, selection, trajectories, multi-stage flow, hand-off, cache'; Run = {
        Invoke-UnitModule 'test_mechanism_catalog' } },
    @{ Name = 'control'; Title = 'Solo control: input mappings from the prepared pak (game ini lacks them, path hashes match the game paks, no runtime mappings or raw keys), press source and duration before gates, LB one command per press (516-933 ms tap, 1 s hold), View switch both ways, refusals, re-sync, D-pad manual acquisition without auto, manual aim (4 directions, past 60 degrees, limit found once, release keeps reached pitch), stale remote cleared, manual over auto, kept interactions, valve rotation, landing planner (grate, walk round a fence, touchdown short of a fence, capsule flight, pitch ceiling), BehindBossBottom stage 1 on the real level geometry (deck arrival, walk round ChickenWire_47), stage 0 and OilPit1 kept, co-op gates'; Run = {
        Invoke-UnitModule 'test_control' } },
    @{ Name = 'recall'; Title = 'Solo recall: View read from the routed device (stale state ignored, one switch per press, routing confirmation), task ownership across switches, Companion Recall (far, near, vertical, hold, manual, no trail, no floor, loading, cutscene, respawn, pending), LB tap and hold, keyboard equivalence, original input and hose planner preserved'; Run = {
        Invoke-UnitModule 'test_recall' } },
    @{ Name = 'fan-row'; Title = 'Vacuum fan lever rows: the stomach row of three and the alternating weather vane pair keep blowing for the solo human (sessions 017/018 deaths over fan 4), green indicators, lift and kill trigger untouched, levers ignored, restored outside solo, unrelated fans unchanged'; Run = {
        Invoke-UnitModule 'test_fan_row' } },
    @{ Name = 'companion-autonomy'; Title = 'Companion autonomy: walking follow (near distance and hysteresis, the human''s path, purposeful jumps and double jumps, sprint, stuck jump then regroup, idle without a task, original input paths), piston launcher button from the level events pressed through its pound path while the human waits on the piston, weather vane blown on valid vanes while the human crosses, one lease and one movement owner'; Run = {
        Invoke-UnitModule 'test_companion_autonomy' } },
    @{ Name = 'cheats'; Title = 'Movement options of the solo human: Infinite Jump ON (one real air jump per new press through the game''s capability, held button, buffered fast presses, ordinary falls are not special movement, impulse logged) and OFF (the game''s own jumps untouched), Multi Jump and Infinite Air Dash removed, Infinite Health (original damage path, keep-alive, heal, designed deaths), cutscenes and special movement), Jump Height, Air Dash and Movement Speed multipliers on the settings layer (apply, restore, level layers, no compounding, character switch), option registry with ON/OFF and multiplier steps (Damage Multiplier, no DEBUG section), settings plumbing, no Infinite Jump hotkey and F10 free in the game'; Run = {
        Invoke-UnitModule 'test_cheats' } },
    @{ Name = 'menu'; Title = 'F10 menu and keyboard: options and actions, one footer instruction per line with the panel height computed so it fits every resolution and scale, keyboard, mouse and controller navigation, input capture and restore, keyboard routed with a gamepad, solo only'; Run = {
        Invoke-UnitModule 'test_menu' } },
    @{ Name = 'main-menu'; Title = 'Main menu with the mod on every version at hand: the online row found by its internal name and collapsed after the game set the menu up, the other rows kept, the original menu without the mod'; Run = {
        Invoke-UnitModule 'test_main_menu' } },
    @{ Name = 'task-coordination'; Title = 'Companion tasks: a hold cleared by recall is not re-acquired (log 016 piston loop), let-go hooks on hold capabilities, re-acquire backoff with strikes, preparing watchdog, manual exempt'; Run = {
        Invoke-UnitModule 'test_task_coordination' } },
    @{ Name = 'weapon-assist'; Title = 'Nail mine weapon service: companion May hammers the floor the human Cody waits on or what the human looks at, companion Cody throws or recalls a nail for the human May, through the original hammer and nail paths'; Run = {
        Invoke-UnitModule 'test_weapon_assist' } },
    @{ Name = 'hammer-nail'; Title = 'Hammer and nail section of The Shed: catalog rows from the cooked levels (bellows lifts of report 6VV4QP at their own +1340/+750 peaks, swivel plank of report G6TRC7 and its nail window, switches, levers, machines, drawbridge), virtual nail held at the motion peak through the mechanism''s own Pierced event and released through Unpierced, released lifts never re-holding on their descent, switches and machines for a human May, May hammers for a waiting human Cody, Assist Puzzle on the catalog before the camera, HUD, report and section history'; Run = {
        Invoke-UnitModule 'test_hammer_nail' } },
    @{ Name = 'toolbox-boss'; Title = 'Toolbox boss state machine: component purposes from the level, Cody nails Box with AutoAimTargetComponent1 and confirms the pierce, recalls a missed nail, no repeated throws, May hammers one open padlock at a time, spade trigger placement, boss Hammered/Pierced events, Assist Puzzle recovery, phases and health untouched'; Run = {
        Invoke-UnitModule 'test_toolbox_boss' } },
    @{ Name = 'sap-match'; Title = 'Sap and match in The Tree and the Damage Multiplier: every Tree enemy team scanned, sapped enemies found from the batches (beetle by floor sap), May ignites with the crossbow''s own homing shot and reload after the human Cody stops spraying, chain targets first, impact confirmed by the explosion or a scaled hit, Cody saps what the human May aims at with the sap gun''s own projectile, nothing in cutscenes, menus or death, cancel on switch, lease loss, unload and Automatic Companion off, Assist Puzzle one shot and mechanisms only on request, telemetry; Damage Multiplier 1x original, once per hit after the wasp, beetle and Queen armor gates, never on the player, patches pinned, no assignment to a value parameter and the scaled local applied once (build_028 l-value errors), no local shadowing GetName'; Run = {
        Invoke-UnitModule 'test_sap_match' } },
    @{ Name = 'sap-mechanisms'; Title = 'Sap and match on Tree mechanisms and rides: orange balls nearest the boat struck with a leading homing match, ride wasps from the mount, the water never a target, the companion never leaves the boat or mount and is never switched, lanterns lit only after the human filled them and stopped, grates lit when the beetle boss will stand on them, sap weights never lit or fed, shield wasp rules, one miss log per shot, defeated/unloaded/disabled, Automatic Companion off stops only the assist, report context'; Run = {
        Invoke-UnitModule 'test_sap_mechanisms' } },
    @{ Name = 'vehicles'; Title = 'Infinite Health for the players vehicles and mounts: boat, beetle mount, flying machine and wheel boat absorb each hit before the death test, fatal damage prevented, bars refilled, OFF and co-op original, only allied vehicles patched (beetle boss, enemies and Hazeboy untouched), designed crashes kept, patches pinned and gated, follows the human through switches and checkpoints, no log spam, report fields'; Run = {
        Invoke-UnitModule 'test_vehicles' } },
    @{ Name = 'vehicle-assist'; Title = 'Cooperative vehicles: seats (pilot, gunner, plane fighter, beetle driver and gunner, boat, glider, wheel boat) are never a Hold and never left by Recall or Smart Follow, Debug HUD on by default and not in F10, fullscreen kept in flight and after a switch with the pilot framing in the plane fight, turret gunner (near threats and path obstacles first, lead, original fire, flak impacts and destructions confirmed, no endless fire), plane autopilot (original steering attribute, probes round walls and ceilings, next flight trigger, no teleport or collision change), plane fight (approach, combos, dodges, finish through the fight input paths, Infinite Health restores the player after the original hit, Damage Multiplier calibrated on the dealt damage and given up when it does not act), beetle driver (gap jumps, coyote rescue, lane avoidance), crash prevention with Infinite Health (head-on plane and glider impacts, beetle air crash and fall, boat crash destroy; off and cutscenes original; only the players vehicles; safe point from before the crash, progress kept), telemetry on change'; Run = {
        Invoke-UnitModule 'test_vehicle_assist' } },
    @{ Name = 'family-patches'; Title = 'Families outside The Shed (Scope gate): double ground pound mirrored for the companion, windup free handle follows the human, wheel boat single input; original checks and completions kept'; Run = {
        Invoke-UnitModule 'test_family_patches' } },
    @{ Name = 'debug-hud'; Title = 'Text and debug HUD: fonts from property initializers with a UMG fallback, text layer above the shapes, menu content (Debug HUD internal and off by default, no DEBUG section), Assist Puzzle and Report Puzzle, HUD lines from real data, F5-F10 focus kept and the HUD shown in reports while it is off, hidden in cutscenes and menus, F5-F10 on any device (keyboard focus only for the keyboard user, other keys pass through, one press once), LB + View Assist Puzzle chord (no recall, switch or report from it), contextual puzzle identification (never by distance alone)'; Run = {
        Invoke-UnitModule 'test_debug_hud' } },
    @{ Name = 'assist-puzzle'; Title = 'Assist Puzzle: grant once with Automatic Companion off, backoff ignored but never a busy companion, one answer per request, reasons on expiry, evidence order (held hose, raised piston, double interaction, paired button, nearby stage, weapon), wrong task replaced, stuck task recovered, complementary hose roles (boss, shooting, feed, hand-off)'; Run = {
        Invoke-UnitModule 'test_assist_puzzle' } },
    @{ Name = 'puzzle-report'; Title = 'Puzzle reports: ITO ids, one report per request, HUD and id on screen before the Shot command, screenshot failure keeps the report, json/txt/png under puzzle_reports in isolated temp folders, private lines left out, nothing overwritten'; Run = {
        Invoke-UnitModule 'test_puzzle_report' } },
    @{ Name = 'piston-hold'; Title = 'Piston launcher held at a height below its top taken from the hose suction geometry after the human''s ground pound (frame rates, report ITO-RM66JP geometry, reverse descent, second pound, release descent, exits, respawn), companion hose ride with planned or direct aim and crossing, rotating chandelier at 60% in solo without compounding'; Run = {
        Invoke-UnitModule 'test_piston_hold' } },
    @{ Name = 'issue-2'; Title = 'Issue 2: the vacuum platform stops where an ordinary double jump reaches it and completes its rise under a standing human, hose planning at the observed pitch limit, bug report facts, Capture Bug Report from the menu and its confirmation; the scripts'' own functions'; Run = {
        Invoke-UnitModule 'test_issue_2' } },
    @{ Name = 'issue-2-mutations'; Title = 'Breaks the corrections of issue 2 on purpose in a copy and expects their tests to notice'; Run = {
        Invoke-UnitModule 'test_issue_2_mutations' } },
    @{ Name = 'report-toast'; Title = 'Bug report notice: the shipped layout against the font''s own advance widths, margins, wrapping, screens and DPI scales, the old overflow as counterproof'; Run = {
        Invoke-UnitModule 'test_report_toast' } },
    @{ Name = 'coop-shared'; Title = 'Shared cooperative families: ItoCoop gate and assist window, seats for Hold/Recall/Follow, rail pump cart, pressure plates kept for the solo human, companion button mash at the human''s rate, default scope 1, generic tiers, companion hidden when it took the screen, fall and at-rest fixes, unsupported mechanisms in reports, event budget, no patch assigns a value parameter, original imbalances not blamed on patches'; Run = {
        Invoke-UnitModule 'test_coop_shared' } },
    @{ Name = 'coop-shed-gaps'; Title = 'The Shed gaps: drill exit for the companion rider, spray can nails for a human May inside the boss''s own window, mash escapes through the shared rule, padlock tick unreachable'; Run = {
        Invoke-UnitModule 'test_coop_shed_gaps' } },
    @{ Name = 'coordinated-input'; Title = 'Glider steering and seat transitions, boats, sled, dungeon levers, pressure plate bindings and patch invariants'; Run = {
        Invoke-UnitModule 'test_coordinated_input' } },
    @{ Name = 'coop-tree'; Title = 'The Tree: match-only mechanisms and water gates, ovens, bottle-room progress point regroup, catfish ride seat and fall rescue, glider squirrel and wasp spawner damage multiplier'; Run = {
        Invoke-UnitModule 'test_coop_tree' } },
    @{ Name = 'coop-playroom-a'; Title = 'Rose''s Room A: TV hacking seats and cursors, space generator, flip board, two-sided hook, launch board, portals, Moon Baboon phases, Hopscotch seats, number platforms, homework desks, Cutie grabs and drag, wrecking ball, castle enemy damage'; Run = {
        Invoke-UnitModule 'test_coop_playroom_a' } },
    @{ Name = 'coop-playroom-b'; Title = 'Rose''s Room B: dino mounts, chimney teleporter, cannonball damage, slingshot, trapeze relay, circus cannon, balance board controller, hamster wheels, rail cart pins'; Run = {
        Invoke-UnitModule 'test_coop_playroom_b' } },
    @{ Name = 'coop-clockwork'; Title = 'Cuckoo Clock: time-control holds by companion Cody, final scrub, explosion walk, three-shot lever, push box, bucket, draw bridge, last boss overlap and grind jump, bull boss bait, retracting lever'; Run = {
        Invoke-UnitModule 'test_coop_clockwork' } },
    @{ Name = 'coop-snowglobe'; Title = 'Snow Globe: magnetic wrench, generic double pull, ski lift, cable car, moving ice, bobsled, ice walls, door lock, counterweight, magnet hold on switch, wind and angler fish ignore the companion'; Run = {
        Invoke-UnitModule 'test_coop_snowglobe' } },
    @{ Name = 'coop-garden'; Title = 'Garden: watering, seed sprayer, sickle damage multiplier, vines, mole stealth and chase, Joy mash, root barrier, boss soil, tomato targets'; Run = {
        Invoke-UnitModule 'test_coop_garden' } },
    @{ Name = 'coop-music'; Title = 'The Attic and The Ending: power switch, song and cymbal cross mirrors, Song of Life, chase doors, smooch hold, shields, murder microphone core, light room panels, cassette hatches, bass drop meter'; Run = {
        Invoke-UnitModule 'test_coop_music' } },
    @{ Name = 'coop-campaign'; Title = 'Campaign audit: Spaced Out balance scale counterweight (both humans, Automatic Companion on and off, death, jump-off hold), size-based valve and spring board for a human May, swap pillows, Moon Baboon UFO pilot, massive speaker volume, studio hazards, placed cooperative mechanism catalog for the HUD and reports, F10 without checkpoint restart, recovery after the pause menu restart'; Run = {
        Invoke-UnitModule 'test_coop_campaign' } },
    @{ Name = 'spaced-out-side'; Title = 'Spaced Out from the Chapter 3 walkthrough: accordion platforms for both humans and the cage, companion regroup on its own gravity side at placed checkpoints, valve launch tension short of the death volume under the inverted spring board, plasma ball door button and space cube lift for a human Cody'; Run = {
        Invoke-UnitModule 'test_spaced_out_sidescroller' } },
    @{ Name = 'spaced-out-gravity'; Title = 'Spaced Out gravity (logs 036 and 037, report ITO-9M3XEY): RT for a human May, D-pad up for the companion May while controlling Cody, binding conflicts, one decision for both characters from manual command, task station and own checkpoints, Smart Follow and Recall on the companion''s own surface, no backward regroup, Recall lifecycle without penalties, recovery at a reached checkpoint, original death out of bounds, valve station on the inverted spring board with launch and arrival'; Run = {
        Invoke-UnitModule 'test_gravity_control' } },
    @{ Name = 'rose-room-solo'; Title = "Rose's Room from the Chapter 3 walkthrough: plasma ball ride and Moon Baboon lift, UFO entry and eject for a human May, Dungeon blink/dash plates, fire platforms and drawbridge, planets station drawers and dangling planet, weight button and platform"; Run = {
        Invoke-UnitModule 'test_rose_room_solo' } },
    @{ Name = 'coop-tasks'; Title = 'Goal-driven companion tasks: posted needs, shared lease, approach and safe companion placement, confirmed effects, lapse, Automatic Companion off and Assist Puzzle, role switch; valve and scale stations for both humans, magnet anchor and Magnet Hold ownership, task telemetry, tilting plank, end plank lock, lone crane rider'; Run = {
        Invoke-UnitModule 'test_coop_tasks' } },
    @{ Name = 'coop-integration'; Title = 'Task selection across concurrent adapters (priority, stability, no alternation, driven and delegated tasks, death pause, unloaded mechanisms, role switch, Automatic Companion off); Garden plants for a human May, frogs, frog scale, spider, sinking log flower, sneaky bush cover, Snow Globe magnet gap anchor, Attic tech knobs for both humans'; Run = {
        Invoke-UnitModule 'test_coop_integration' } },
    @{ Name = 'softlock'; Title = 'Softlock prevention: Spaced Out platform returns on the human''s death, companion seat and gravity, Smart Follow, recall and switch suspension, held-death guard, gravity regroup, glider mirror, self-operating tractor beam and its laser walls, automatic pinball run, reset and release, Automatic Companion off'; Run = {
        Invoke-UnitModule 'test_softlock' } },
    @{ Name = 'single-player'; Title = 'Single-player simplification (P9D643): hub field valve pairs from the cooked hub (mutual pairs, shared progress, one finish), automatic pinball (receiver and toggle walls from the Bowl level, steering, original reset and release, log 038 #03814, reports ITO-FEPL43 and ITO-Z657JZ), self-operating tractor beam and the laser walls of its plate, Recall failures of log 038 gone, regroup after transitions, recovery guards, jump log level, kept Hold yield, expiring failures, solo gates and documented philosophy'; Run = {
        Invoke-UnitModule 'test_single_player' } },
    @{ Name = 'campaign-simplification'; Title = 'Campaign simplification (K7E482): Cuckoo Clock tutorial timing door: the companion pulls the other lever and May''s crossing press stays the player''s (cooked door, levers and button), Clock Town draw bridge lock closed through its original path once one player lowered both bridges, clock hands within 30 degrees for 1.35 s from the cooked Blueprint, Clockwork forest plates held while the human crosses the far track, Moon Baboon pipe plates that latch and switch, Snow Globe paired magnet levers that stay at their bound, drawing toy, radio and Shed grind wheel without a cooperative dependency'; Run = {
        Invoke-UnitModule 'test_campaign_simplification' } },
    @{ Name = 'solo-completion'; Title = 'Solo completion (V8C396): Cuckoo Clock crusher room facts with the button left to May (no solo press), guardian statue windup locks from the cooked Blueprint turned by one player through the windup mirror, Snow Globe super magnet pads serving one character as boost and perch without touching its polarity or cannon pads, Shed drill jump counted for both, Rose''s Room seats taken and released through their original interactions without Assist Puzzle, hamster wheel holding the human''s angle'; Run = {
        Invoke-UnitModule 'test_solo_completion' } },
    @{ Name = 'w9f273'; Title = 'Fixes W9F273: Walk Through Walls (No Clip) solver mirror (walls passed, floors, ceilings, ramps, stairs, jumps, lateral and inverted gravity, Movement Speed, void refused), safe deactivation and recovery, no flight residue; fixed umbrella beam between the two cooked umbrella platforms (capture, Bezier transport, release, regroup); pinball success sequence from the cooked Bowl Blueprint and log 039, distinct pinball events; room-aware regroup, switch and portal waits, confirmed Recall arrival'; Run = {
        Invoke-UnitModule 'test_w9f273' } },
    @{ Name = 'm8f427'; Title = 'Fixes M8F427: per-query Walk Through Walls solver (launch board pillow wall, floor probe apart from lateral overlap, transition-only log); pinball seat waits for a confirmed Small Cody and restores the size; Infinite Health combat or structural classification (log 040 rocket deaths, full-bar hits, designed deaths kept, vehicles); full Moon Baboon fight for a human Cody or May (phase resolution from the boss state, real rocket impacts, UFO interior checkpoints, eject); companion authority (claims, pending recall, room hysteresis, HUD fields); documentation rules'; Run = {
        Invoke-UnitModule 'test_m8f427' } },
    @{ Name = 'c9f582'; Title = 'Fixes C9F582 (log 041 crash): the shipped arbitration rules run as AngelScript (one owner per update, a valid claim never replaced by Smart Follow, claims in any order stable over 5000 updates, lapse and release); Moon Baboon phase rebuilt from the restored progress point at every checkpoint (interior points never set the boss flags), restoration gate, death, character switch and victory release; companion areas (May never recalled into the UFO, companion Cody kept inside); first-tick gravity seed and restore hold; no companion placed on the human spot (null GetClosestPlayer on a distance tie); every companion teleport asks the authority; gameplay crash report with frames and no compile hint'; Run = {
        Invoke-UnitModule 'test_c9f582' } },
    @{ Name = 'j8e364'; Title = 'Fixes J8E364 (logs 042/043 crashes): both minidumps fault on the same allocator read at the first companion teleport of each session (fault read from the dumps, shared frames, no companion teleport ever completed); MoveTo and the claim reads take no struct temporary inside ?:, && or ||, and the lint rule catches the crashing line; regroup waits while the human is airborne in a jump chain or inside a wall, wall crossings cut the path and regroup at a validated spot past the wall, capsule checks on trail and fallback destinations, authority first, bracketed teleport diagnostics'; Run = {
        Invoke-UnitModule 'test_j8e364' } },
    @{ Name = 'h8k526'; Title = 'Hopscotch solo H8K526: number platforms hold what they raised for the attempt (cumulative, whoever leaves, rebuilt after a checkpoint reload through the original net calls, confirmed at the original final position with collision); one colored button lays the whole board set through each button''s own pound and nothing resets or reverses it (real Hopscotch_BP pairs, co-op unchanged); every crushing cube of the grind sequence lifts when the human starts the attempt, the three no tile lists included (VC2VPR; log 045 cube 19); the companion waits on stable ground during crossings and long jumps near the pieces, never lands or regroups on a moving piece, and joins at a validated spot after the crossing (log 044 falls)'; Run = {
        Invoke-UnitModule 'test_h8k526' } },
    @{ Name = 'g6bs8w'; Title = 'Rose''s Room solo G6BS8W/YX78A9/T8F392: the ropeway restores the level chain GrindSectionDone -> Coathanger Ropeway -> HomeWorkSection prepared before the companion boards, with no retried activation (log 045: grind end skipped, still Grind Section, respawn at Checkpoint16), the companion drops the pre-ride trail; the math desk reads the human box without the companion body for every question 5..17 with either human, the memory desk turns the true match after any shuffle, the pen lends the free handle to the human, the marble mazes keep the original axis signs without the companion weight, the dungeon platform lever is held until the human takes a door lever and the companion trades it for the partner door lever, the air pumps launch the settled human with the companion off the cushion, the kaleidoscope towers stay where the human left them, the elevators and HUD name the real task (real Hopscotch levels, original scripts)'; Run = {
        Invoke-UnitModule 'test_g6bs8w' } },
    @{ Name = 'vc2vpr'; Title = 'Hopscotch grind sequence ITO-VC2VPR/4JPX6P: all 19 crushing cubes of Hopscotch_BP (X stoppers, the cows 9 and 15 and the bear 17 no tile lists, cube 19 at the second station exit) held open from the first animal tile or rail and never lowered by a tile, lever or CrushCube; the second station exit (BP_GrindSpline6 grinding, CowHoleBlocking, GameplayTrigger_GrindSectionDone) opened only by the level''s own cow trigger run for the companion; stages not started/crossing/failed/respawned/intermediate station/final/confirmed, so the four log 046 deaths and the second station are never a completed section; the exit confirmed by GrindSectionDone and the active Closet point (real level, original scripts, log 046, reports)'; Run = {
        Invoke-UnitModule 'test_vc2vpr' } },
    @{ Name = 'zwaujue'; Title = 'Classroom challenges ITO-ZWAUJE: the math desk walks the companion to the box that completes the human''s number and the original loop confirms it by where both stand (no virtual ring, a box held at the question start is not a choice, a new choice recomputes the destination), the memory desk walks it to the true match and turns it through the card''s own interaction with no timer of the desk touched (the original counts tries, it has no countdown), the pen desk takes the free handle through its own interaction so two characters are attached and the human''s stick drives each axis once (cancel, switch, death and completion, no generic Hold), recovery only after a stalled walk, independent of the cheats, Automatic Companion and Smart Follow (original scripts, log 047, reports)'; Run = {
        Invoke-UnitModule 'test_zwaujue' } },
    @{ Name = 'd8f629'; Title = 'Dino Land and Infinite Spinner Flight D8F629: a rider still attached to the slam dino the Pteranodon trigger stopped and hid is released through the original JumpOffHeadbuttingDino action or JumpOff, also dead or respawning, so the respawn at Checkpoint_1 no longer snaps back (log 048, cooked Dinoland, co-op unchanged); Recall tells one shared vehicle from separate seats and waits out a retired seat; Infinite Spinner Flight holds, climbs with jump and descends with crouch for the solo human only, extension-only patch after the launch with collisions, landing and exit original; the companion waits on stable ground during the flight and regroups after the landing (report ITO-4B7SPY)'; Run = {
        Invoke-UnitModule 'test_d8f629' } },
    @{ Name = 'c7a482'; Title = 'Dino Land platform section C7A482 and E9C731 (no Automatic Companion dependency, the crossing companion carried on the platforms to their goal ends, a platform counted only when crossed): the companion works the long-neck dino crane for the human who crosses on foot (head walked to the platform, grabbed through the original interaction, platform pushed to its other end with the crane inputs the original reads, held until the human stands clear, released through the original path) or crosses the platforms itself while the human works the crane; roles from who rides and who is spline-locked, boarding end from the real spline ends and checkpoints of the cooked level, contextual claim, death, respawn, checkpoint and character switch, no timers; spinner jump and crouch read by the cheats capability'; Run = {
        Invoke-UnitModule 'test_c7a482' } },
    @{ Name = 'b8e472'; Title = 'Dino Land, Hopscotch grind, drawing board and F10 menu B8E472 (log 049, ITO-3DVCVK/3ETYYZ/PMFSCC/S9V4XT): a character switch only transfers control (no drop, no reset, claim generation so a stale capability never frees the new owner), every platform planned from the level (deck traced on its own bounds, ends, continuation and ride checked against the death volumes, platform 9 a bridge at its top, 9 -> 10 -> 6 -> 15), the checkpoint start keeps the companion under a claim; only DeathVolume_GrindSectionFailSafe disabled through its own function and route 2 finishing the section; the companion holds the other drawing board control and draws ONE once, cancelled by the human stick, then one stick drives both axes; F10 shortcuts from the real bindings in a right-aligned column and an X button that closes like Close Menu; Infinite Spinner Flight (Hopscotch) label'; Run = {
        Invoke-UnitModule 'test_b8e472' } },
    @{ Name = 'f9a627'; Title = 'Rose''s Room F9A627 (log 050, ITO-6PMFUD/PTQRWZ/2VJXCE): swivel doors keep the original forward run without the speed cheat and the companion is not re-seated after the trigger on every placed door, the drawing board walk jumps onto the toy frame and the claim owner authorises a capsule-checked placement, F10 is one toggle per press and works on a vehicle during a level sequence, the circus double marble ramp gets the companion on its other handle pushing with the human, the puzzle report ranks the checkpoint''s own sub-level first and names five identification states (real circus and Hopscotch levels, original scripts)'; Run = {
        Invoke-UnitModule 'test_f9a627' } },
    @{ Name = 'k8f392'; Title = 'The Greatest Show K8F392 (log 051, ITO-VVPBPZ): the whole marble chain for a human Cody or May (double ramp, hamster wheels with the companion in the other wheel through the original interaction and marble button, cannon fuse and balloon pop, monowheel rider seat and board release, 12-step trapeze relay caught through the original catch, slingshot), circus step, marble holder, roles and three attempts per point, identification by the circus step and the mechanisms still ahead at any height (real circus level, original scripts)'; Run = {
        Invoke-UnitModule 'test_k8f392' } },
    @{ Name = 'e7c521'; Title = 'The Greatest Show E7C521 (ITO-VVPBPZ): the companion rides the monowheel to the original end while the human balances (original rider input and balance physics at 30-144 fps), a switch swaps the riders without leaving the seats, and on the catching trapeze the companion fetches or grabs the original marble, mirrors the swing, throws through the original throw capability in phase above the 35 degree short-throw limit and the human catches through the original window; death, Automatic Companion OFF, Smart Follow OFF and co-op keep the original paths (real circus level, original scripts)'; Run = {
        Invoke-UnitModule 'test_e7c521' } },
    @{ Name = 'a7f3c9'; Title = 'Castle co-op recovery A7F3C9 (ITO-4NUVXL, ITO-UNJTSC, ITO-HEW3WN, crusher reports): minigame starts seat the companion on the second seat and confirm the tutorial while the human can still cancel, orphaned pairs are seated or released, the companion waits for the minigame end; the companion takes the free wrecking ball handle and lets go with the human; No Spell Cooldown and Fast Ultimate Recharge for the solo human only, off at start; the crusher plate pair; the giant doll kill box rescues both with Infinite Health and keeps original deaths without it; close follow, danger regroup and door assist; stale recovery reasons read as past'; Run = {
        Invoke-UnitModule 'test_a7f3c9' } },
    @{ Name = 'b4e8d2'; Title = 'Castle follow, combat and HUD B4E8D2 (ITO-J2CXVN, ITO-ZUNLBY, ITO-8REH88, ITO-YJ5LVR): the wrecking ball seats the companion from the riders it watches and logs refusals; the F10 menu is about 20% wider without Report Puzzle and opens from the pause menu, which stays paused; no F8 hotkey; cheats start OFF or 1x; the Dungeon Crawler companion fights nearby live enemies with its basic attack after survival, the chase, tasks and doors; chase recovery lands beside the human with a clear line; a respawn is recovery, not a portal; enemy health bar wobble capped'; Run = {
        Invoke-UnitModule 'test_b4e8d2' } },
    @{ Name = 'c9f2a6'; Title = 'Build 060 property name conflict and the audited shortcut set'; Run = {
        Invoke-UnitModule 'test_c9f2a6' } },
    @{ Name = 'd8f4b2'; Title = 'Clockwork solo puzzles D8F4B2 (ITO-YFUTZV): the wrecking ball companion swings with the human''s push; the Dungeon drawbridge plate stays down once pressed'; Run = {
        Invoke-UnitModule 'test_d8f4b2' } },
    @{ Name = 'f6c2a9'; Title = 'Clockwork co-op ownership F6C2A9 (ITO-6N2NQ9, ITO-HNNKAA): Cody keeps the time hold through a switch to May; the tutorial levers are pulled together; May walks through the blink door'; Run = {
        Invoke-UnitModule 'test_f6c2a9' } },
    @{ Name = 'e9b4d7'; Title = 'Clockwork full chapter E9B4D7 (ITO-8EWQ9D, ITO-NFG3S7, ITO-BVWF8G): HoldPosition, release apart from recall, launch pad, clone steps, lamp plates'; Run = {
        Invoke-UnitModule 'test_e9b4d7' } },
    @{ Name = 'c7e4b9'; Title = 'Clockwork puzzle autonomy C7E4B9 (log 058): strategic HoldPosition, lamp plates, symbol buttons, compact overlay'; Run = {
        Invoke-UnitModule 'test_c7e4b9' } },
    @{ Name = 'a8d6f3'; Title = 'Clockwork separated puzzle A8D6F3 (log 059, ITO-ZADQ74): clock symbols kept apart, automatic recall never outranks a position, clone teleport'; Run = {
        Invoke-UnitModule 'test_a8d6f3' } },
    @{ Name = 'b8f4e2'; Title = 'Clockwork co-op audit B8F4E2 (log 060, ITO-D36CTY): clock symbols pounded about 3 s apart through the original ground pound and confirmed by the manager, the courtyard clock tower gate climbed from both shafts with the companion''s walls following the human, the lower tower elevator walk-in'; Run = {
        Invoke-UnitModule 'test_b8f4e2' } },
    @{ Name = 'f4c8a2'; Title = 'Clockwork natural co-op F4C8A2 (log 061, ITO-XPSL3V): windup key companion on the other handle through the original interaction (walk near, placed far, mirrored direction, lets go with the human, switches), no solo press for the crusher room or the tutorial timing door, HoldPosition kept by puzzle context and the log 061 switches'; Run = {
        Invoke-UnitModule 'test_f4c8a2' } },
    @{ Name = 'e7b3a9'; Title = 'Clockwork moving-wall wall jump E7B3A9 (log 063, ITO-B69757): Cody brings the wall May jumps to toward her, waits for her wall slide, stops before pushing her, keeps the climb through misses, deaths and switches, and ends only on the upper floor'; Run = {
        Invoke-UnitModule 'test_e7b3a9' } },
    @{ Name = 'd9e7b3'; Title = 'Clockwork moving walls D9E7B3 (logs 063, 065): with a human Cody the companion May answers his walls with her own wall jumps, waits for each push, walks round the pit and pushes the box lift down; the human May climb, misses, deaths, switches, recall and unloads'; Run = {
        Invoke-UnitModule 'test_d9e7b3' } },
    @{ Name = 'a8f3c6'; Title = 'Clockwork Evil Bird escape A8F3C6 (log 065, ITO-4ZEDM3, ITO-RHGXGM): the companion grapples its own point through the original action, swings, lets go and lands with the human; preventive recovery before the fall trigger, which only the human can spring'; Run = {
        Invoke-UnitModule 'test_a8f3c6' } },
    @{ Name = 'c9e4b7'; Title = 'Clockwork final boss C9E4B7 (log 066, ITO-SYCRH4, ITO-ADU9RU, ITO-6NSQKJ, ITO-Q5SDZF): adaptive companion speed, temporary platforms, its own Rewind Smasher clocks, pendulums, switching inside the interactive explosion, Cody rebuilds the way for May and May crosses for Cody, the couple'; Run = {
        Invoke-UnitModule 'test_c9e4b7' } },
    @{ Name = 'd8b4f1'; Title = 'Clockwork explosion route D8B4F1 (log 067, ITO-H9ZS9Q, ITO-9FXZX5): the nine platforms in the game''s own order with measured positions and jumps, the exit after Debris7_5, steady time through waits, jumps, floor flickers and deaths, May handed to the human'; Run = {
        Invoke-UnitModule 'test_d8b4f1' } },
    @{ Name = 'b7e4d9'; Title = 'Clockwork final run B7E4D9 (log 068, ITO-6PSXBM, ITO-GP4VYJ): own lane, original grapple and grind, original ending trigger of each character, recovery on the lane only, the human or the companion first, switch, restart, the 24 s limit and the chapter''s own ending'; Run = {
        Invoke-UnitModule 'test_b7e4d9' } },
    @{ Name = 'f8c2d6'; Title = 'Snow Globe solo co-op F8C2D6 (log 069, ITO-RFMWFL): the suspended platform both ways with the companion as operator and as passenger, the catapult, held passages, the gyro core, the cabin lock, two-player progress points, magnet hold and release by function, switch, recall, death, swimming after the human'; Run = {
        Invoke-UnitModule 'test_f8c2d6' } },
    @{ Name = 'a9d4e7'; Title = 'Snow Globe autonomous co-op A9D4E7 (log 070, ITO-LWXM9N, ITO-G2R978): Cody climbs the Winter Village crane to its bell, May turns the crane for him, switches, falls, deaths and recalls in the middle of it, the saw drawn in turns with its solo fallback, interrupted magnets and platforms, sublevels of one place (#06816, #06826)'; Run = {
        Invoke-UnitModule 'test_a9d4e7' } },
    @{ Name = 'e8a4f2'; Title = 'Snow Globe full autonomy E8A4F2 (logs 069 to 071): the companion works the ice wall cannon or climbs it, turns or rides the big wheel and the flipping pads, perches survive a switch, finished puzzles leave nothing behind'; Run = {
        Invoke-UnitModule 'test_e8a4f2' } },
    @{ Name = 'b6e9c4'; Title = 'Snow Globe closure B6E9C4: the companion keeps the forest gates, platform, bridges and log open and crosses them, holds the second lever of the gates, breaks the ice wall, meets the human over the ice cave island, wall jumps up the forest shaft, crosses the vortex pillars, works both sides of the rail hooks, holds its side of the ski-lift bar and rides the cable car and the lake lift, at 1x and 3x, across switch, death, unload and the option'; Run = {
        Invoke-UnitModule 'test_b6e9c4' } },
    @{ Name = 'f7c3b9'; Title = 'Snow Globe final stretch F7C3B9 (log 073, ITO-7U3ATA, ITO-T86NLK, ITO-GZ48WD): Infinite Jump on skates, the ice slope chased on the human line, both entries of the final hole with their fades, cues that hold nobody, the ice wall and its anchor, the paired ledges and shelves of the ice cave, the climb against the wind and the double launch before the tower, at 1x and 2x, across switch, recall, death, unload, the option and co-op'; Run = {
        Invoke-UnitModule 'test_f7c3b9' } },
    @{ Name = 'c8f5d2'; Title = 'Garden full chapter C8F5D2 (log 074, ITO-PEV6SL): the beanstalk grown in its separate trips on the real geometry, leaves only where they fit and never taken from under May, crossings, falls, switch, recall and level offsets; jobs, aim, seeds, tomato, mushroom, flight, frogs and spiders on their own trail, sap wall, main fountain, fish fountains, checkpoints that wait for both, minigames'; Run = {
        Invoke-UnitModule 'test_c8f5d2' } },
    @{ Name = 'f6b8d3'; Title = 'Garden mole tunnels and companion UX F6B8D3 (ITO-9MK8ZC): the shipped IncreaseMayVolume, IncreaseCodyVolume and KilledByMole run headless (the human makes the original noise, the companion is silent and cannot cause a defeat, a character switch swaps who is heard, a checkpoint restart empties the meter, co-op keeps both players loud, Infinite Health leaves the meter alone), Automatic Companion and Smart Follow are permanent (an old OFF is ignored, multiplayer untouched, strategic positions stay first), and the F10 menu order, selection, navigation and actions (real ItoMenu functions)'; Run = {
        Invoke-UnitModule 'test_f6b8d3' } },
    @{ Name = 'd9f7a3'; Title = 'Garden Sneaky Bush follow and menu UX D9F7A3 (ITO-S3WVL8, log 076): the shipped PuzzleStep and CoverBush with the log positions (May keeps no station while Cody is the bush and follows its live position, the inverse case unchanged), Disable Mole Detection through the real noise functions and the meter drain, the noise bar render translation in solo only, the removed Companion section and fixed 450 uu distance, and the menu shortcuts and footer with keyboard only or any gamepad connected (Xbox and PlayStation names together)'; Run = {
        Invoke-UnitModule 'test_d9f7a3' } },
    @{ Name = 'f8c4a7'; Title = 'Garden mole chase restart and informational menu rows F8C4A7 (ITO-TXL8SY, log 077): the shipped ItoChaseRestart decision and per-frame update for May or Cody as the human with the immortal companion (one original game over per death, no request while loading, in a cutscene, respawning or when the game already started it, one retry and one report for a stuck request, several consecutive deaths, a switch mid-chase, a companion-only failure, solo gate), the manager patch, and the ACTION SHORTCUTS info rows (never selected, hovered, clicked or confirmed, Infinite Jump first, circular navigation over the two executable rows, stick guard)'; Run = {
        Invoke-UnitModule 'test_f8c4a7' } },
    @{ Name = 'c7e9b4'; Title = 'Garden mole chase final audit C7E9B4: a refused game over ends in one restart from the latest save, a lone respawn is never taken for a chase restart and withdraws the pending trigger, the restart keeps working while the level has the chase manager stopped (and only at a mole chase save point), death with May or Cody, and the chase end events (both-player ending trigger, double ground pound) satisfied without advancing the campaign'; Run = {
        Invoke-UnitModule 'test_c7e9b4' } },
    @{ Name = 'a6d8f3'; Title = 'Garden mole chase companion A6D8F3: the shipped scripts on the level''s own geometry, triggers and script bytecode: wall jump shaft whose far wall starts above the floor, bouncing and pounding on the stuck mole with the last pounds left to the human, side view plane after a regroup, long gaps and air dash, original pace, physical double ground pound with the mirrored pound only as recovery, the end trigger held for the human (and after a switch), one restart per attempt when a game over arrives late, and every trigger of the level classified'; Run = {
        Invoke-UnitModule 'test_a6d8f3' } },
    @{ Name = 'b7e4c9'; Title = 'Garden Frog Pond autonomy B7E4C9 (log 079, ITO-3CAX9R): the shipped steering, trail and plate rules on the placed plates with the original frog''s numbers, May and Cody as human and every tick order of the two frogs; presses confirmed by the button, falls, slow human and switch on the plates; sinking, streaming and turning platforms, the scale, seats without a station after a switch, dismount, F5 names, and the level''s own progress points and triggers'; Run = {
        Invoke-UnitModule 'test_b7e4c9' } },
    @{ Name = 'garden-camera'; Title = 'Garden chase cameras, menu column and docs F4C8A2: the level''s bytecode gives its cameras to May only; the shipped sharing gives a human Cody the same ones on entry, restart, switch, chapter load and return to his own camera, below cutscenes; F5 camera field, one shortcut column, companion described as autonomous'; Run = {
        Invoke-UnitModule 'test_garden_camera' } },
    @{ Name = 'joy-boss'; Title = 'Garden boss Joy E8C4F2 (log 083): the shipped rules on the measured arena with May and Cody as human in all three phases: soil watered, pounded into and mashed, right hand, back (original rail) and head cut by original swings only, goo and enemies giving way to the open blob, death, respawn, restart, cutscene and switch in a window, no direct damage, F5 line and quiet log'; Run = {
        Invoke-UnitModule 'test_e8c4f2' } },
    @{ Name = 'attic-puzzles'; Title = 'The Attic C9A6F3 (log 084): the shipped rules on the cooked coordinates with May and Cody as human: rehearsal hatch, launch pads, portable speaker, Studio A platform, flute and rope, shout door, trumpet bridge; death, switch, cutscene, missed shots, original abilities only, F5 line and quiet log'; Run = {
        Invoke-UnitModule 'test_c9a6f3' } },
    @{ Name = 'attic-passages'; Title = 'The Attic D7A3F8 (log 085, report ITO-7EAKZ4): the shipped rules on the cooked coordinates with May and Cody as human: a station leaves with the finished puzzle and stays with an unfinished one, chime bridge, light room, the three walks before the show; switch, death, recovery, F5 lines'; Run = {
        Invoke-UnitModule 'test_d7a3f8' } },
    @{ Name = 'attic-chase'; Title = 'The Attic microphone chase recovery F6B9D2 (log 086, report ITO-2837RJ): the original electricity reproduces the endless death with a living companion; the shipped restart, grapple, rail, camera and report rules with May and Cody as human: human, companion and simultaneous deaths, individual respawn, missed and last-moment grapple, load at the ending, switch, end of the chase, Garden chase kept apart'; Run = {
        Invoke-UnitModule 'test_f6b9d2' } },
    @{ Name = 'attic-finale'; Title = 'The Attic Turn Up and A Grand Finale B8F3D6 (log 087, report ITO-TGANWW): the original pendulum, turntable, light table, notes and meter driven by the shipped companion with May and Cody as human: own station, own dance platform, contribution of each, no night without the human, real pounds on the disco ball; the three walks, a recall pending from the club, a misplaced companion, checkpoint load, switch, F5 lines'; Run = {
        Invoke-UnitModule 'test_b8f3d6' } },
    @{ Name = 'attic-finale-control'; Title = 'A Grand Finale E5C9A7 (log 088, reports ITO-N5TG6D, ITO-Q37X53, ITO-4J7UYK): the shipped hand-over and switch give the human each of the three walks once, from every checkpoint, with May and Cody as human; no change inside a sequence, no way back to the held character, a controller that does not move, screen and HUD; the original kiss finished by one controller with a leftover task, early release, no hold without the human, two players unchanged, F5 line; the ending loaded directly before a camera exists (log 089)'; Run = {
        Invoke-UnitModule 'test_e5c9a7' } },
    @{ Name = 'scripts'; Title = 'Script checks (script-lint, including ternaries that mix GetName() FName with FString literals, rejected by the game compiler at build 041, number casts that start a concatenation and a parameter named Name in a capability class, both rejected at build 043), manifest, and read-only checks of the real install when present'; Run = {
        Invoke-UnitModule 'test_scripts' } },
    @{ Name = 'linux-launcher'; Title = 'Native Linux launcher: the folder of the player''s files outside the AppImage, one launcher for each folder, its environment, Gaming Mode, folders of the folder window, the package''s own Python'; Run = {
        Invoke-Linux 'linux-launcher' @('program', 'ito-linux-tests', '--launcher') } },
    @{ Name = 'linux-ui'; Title = 'The launcher pages on Linux without a window: the tests of launcher-ui, with the player''s own fonts'; Run = {
        Invoke-Linux 'linux-ui' @('program', 'ito-launcher-tests', '--launcher') } },
    @{ Name = 'linux-steam-deck'; Title = 'Steam Deck: every page from 1280x720 to 3840x2160 and ultrawide, everything reached and used with a controller, Gaming Mode, on real ImGui frames without a window'; Run = {
        Invoke-Linux 'linux-steam-deck' @('program', 'ito-launcher-tests', '--deck') } },
    @{ Name = 'linux-bug-report-ui'; Title = 'The Bug Report page on Linux without a window: the tests of bug-report-ui'; Run = {
        Invoke-Linux 'linux-bug-report-ui' @('program', 'ito-launcher-tests', '--bug-report') } },
    @{ Name = 'linux-updater-ui'; Title = 'The update banner on Linux without a window: the tests of updater-ui'; Run = {
        Invoke-Linux 'linux-updater-ui' @('program', 'ito-launcher-tests', '--updates') } },
    @{ Name = 'linux-updater'; Title = 'The update of an AppImage from a server of this PC: the right file, size, SHA-256, replacement, restart from the new file, the old version kept when the new one does not start, read-only and full disks, an interrupted update'; Run = {
        Invoke-Linux 'linux-updater' @('program', 'ito-linux-tests', '--updates') } },
    @{ Name = 'linux-python-runtime'; Title = 'The Python of the package: every tool imported without a Python of the system, a foreign one in the environment, a read-only folder, a secure connection, names in the right case, its pinned origin'; Run = {
        Invoke-Linux 'linux-python-runtime' @('python', 'test_linux_python') } },
    @{ Name = 'linux-backend'; Title = 'The launcher backend on Linux: start timeline, slow and hung starts, session log, start times, crash reports'; Run = {
        Invoke-Linux 'linux-backend' @('python', 'test_start_watch', 'test_start_times', 'test_session_log', 'test_crash_report') } },
    @{ Name = 'linux-steam-discovery'; Title = 'Steam on Linux: installed, SteamOS and Flatpak, more libraries, a card, spaces and Unicode, damaged files, a library that is not connected, a folder chosen by hand'; Run = {
        Invoke-Linux 'linux-steam-discovery' @('python', 'test_linux_steam.DetectionTests', 'test_steam_detection', 'test_game_discovery') } },
    @{ Name = 'linux-proton'; Title = 'The compatibility tool: the one chosen in Steam and never another, official, Experimental and GE-Proton, its container, Flatpak, paths by the drives of the prefix, every refusal'; Run = {
        Invoke-Linux 'linux-proton' @('python', 'test_linux_steam.SelectionTests', 'test_linux_steam.FlatpakCommandTests', 'test_linux_launch.RefusalTests', 'test_linux_launch.PathTests') } },
    @{ Name = 'linux-game-launch'; Title = 'The start through Proton with stand-ins for Steam, its container, Proton and the game: every argument, a clean environment, the game followed after its starter ended, early ends, other games untouched, two starts at once'; Run = {
        Invoke-Linux 'linux-game-launch' @('python', 'test_linux_launch.StartTests', 'test_linux_launch.FollowTests', 'test_linux_launch.SessionTests', 'test_linux_launch.CheckTests') } },
    @{ Name = 'linux-save-isolation'; Title = 'Saves on Linux: written to the launcher''s folder only, the original ones byte for byte, a start refused when they could mix, kept after a reinstallation and a moved folder'; Run = {
        Invoke-Linux 'linux-save-isolation' @('python', 'test_linux_launch.SaveTests') } },
    @{ Name = 'linux-install'; Title = 'Installation on Linux: the tests of installation, install-safety and mod-management, links, names in another case, full and read-only disks, the lock'; Run = {
        Invoke-Linux 'linux-install' @('python', 'test_linux_install.FileTests', 'test_linux_install.CommandTests', 'test_launcher_install', 'test_install_safety', 'test_launcher_mod') } },
    @{ Name = 'linux-patches'; Title = 'Patches and versions of the game on Linux: the tests of patcher, script-cache, version-detection, multiversion, prepare and incremental'; Run = {
        Invoke-Linux 'linux-patches' @('python', 'test_patcher', 'test_script_cache', 'test_version_detection', 'test_multiversion', 'test_prepare', 'test_incremental') } },
    @{ Name = 'linux-real-installs'; Title = 'Every game folder of -Game read by the Linux launcher where UbuntuBuild mounts it: found, named, every patch, the order of the paks and the command Proton would get; read only, no process for the game'; Run = {
        Invoke-Linux 'linux-real-installs' @('games', 'test_linux_installs') @(@("$($folders.Count)") + @(@($folders) + @($everyFolder | Where-Object { $_ -notin $folders }) | ForEach-Object { ConvertTo-ItoWslPath $_ })) } },
    @{ Name = 'linux-faster-start'; Title = 'Scripts prepared through Proton by a stand-in for the engine: away from every save, reused, made again when something changed, dropped when the game did not load them; the tests of fast-start. The real engine is not started'; Run = {
        Invoke-Linux 'linux-faster-start' @('python', 'test_linux_install.PreparationTests', 'test_fast_start') } },
    @{ Name = 'linux-bug-report'; Title = 'Bug reports on Linux: facts of the system, Proton and Steam Deck, every way a start ends told apart, nothing private; the tests of bug-report, privacy, client, history, feedback, F5 and crash reports'; Run = {
        Invoke-Linux 'linux-bug-report' @('python', 'test_linux_facts', 'test_bug_report', 'test_report_privacy', 'test_report_client', 'test_report_history', 'test_report_feedback', 'test_report_f5', 'test_report_crash', 'test_log_privacy') } },
    @{ Name = 'linux-appimage'; Title = 'An AppDir put together by the release script with a stand-in for the launcher: contents, libraries, glibc, licenses, no private path, every planted fault refused, AppRun from an odd folder; not the finished AppImage'; Run = {
        Invoke-Linux 'linux-appimage' @('python', 'test_linux_package') } },
    @{ Name = 'linux-parity'; Title = 'The same input on Windows and Linux: detection, installation, the same pak byte for byte, arguments, saves, removal, results of a session, reports, commands and the files of both packages'; Run = {
        $facts = Invoke-Linux 'linux-parity' @('facts')
        if ($facts.Blocked) { return $facts }
        $script:linuxFacts = ConvertTo-Json -Compress @($facts.Arguments)
        Invoke-UnitModule 'test_linux_parity' } },
    @{ Name = 'linux-mutations'; Title = 'Breaks the Linux support on purpose in a copy and expects its tests to notice for the right reason'; Run = {
        Invoke-Linux 'linux-mutations' @('python', 'test_linux_mutations') } },
    @{ Name = 'linux-mutations-native'; Title = 'Breaks the native launcher and its update on purpose, compiles the broken part and expects its tests to notice'; Run = {
        Invoke-Linux 'linux-mutations-native' @('python', 'test_linux_mutations_native') } },
    @{ Name = 'itb-ne4nad-windows'; Title = 'Report ITB-NE4NAD: script names in another case, the catalog and its generator, 0.2.0 refusing and the current installation completing on every version of -Game'; Run = {
        Invoke-UnitModule 'test_itb_ne4nad' } },
    @{ Name = 'itb-ne4nad-mutations'; Title = 'Brings report ITB-NE4NAD back on purpose in a copy and expects its tests to notice for the right reason'; Run = {
        Invoke-UnitModule 'test_itb_ne4nad_mutations' } },
    @{ Name = 'linux-itb-ne4nad'; Title = 'Report ITB-NE4NAD on a case-sensitive file system: the same tests and counterproofs over replicas of every version of -Game with the names of the real files'; Run = {
        $ask = Invoke-Linux 'linux-itb-ne4nad' @('bundle', 'test_itb_ne4nad', 'test_itb_ne4nad_mutations')
        if ($ask.Blocked) { return $ask }
        $script:linuxBundle = ConvertTo-Json -Compress @($ask.Arguments)
        Invoke-UnitModule 'test_itb_ne4nad_linux' } },
    @{ Name = 'linux-appimage-final'; Title = 'The finished AppImage of dist: its runtime, checksum, contents and start, with and without FUSE; only by this name, after tools\package-linux.sh'; Run = {
        $image = Join-Path $root "dist\ItTakesOne-v$(Get-ItoModVersion)-x86_64.AppImage"
        if (-not (Test-Path -LiteralPath $image)) { return New-Command '' -Blocked "$(Split-Path -Leaf $image) is not in dist: tools\build.ps1 -LinuxPackage" }
        Invoke-Linux 'linux-appimage-final' @('image', (ConvertTo-ItoWslPath $image)) } },
    @{ Name = 'linux-proton-setup'; Title = 'The real Proton of these tests: pinned downloads kept in this project''s folder of UbuntuBuild, hashes, unpacking that never leaves its folder, interrupted downloads, repair, nothing of it in the packages; downloads what is missing'; Run = {
        Invoke-Linux 'linux-proton-setup' @('proton-setup', 'test_linux_proton_setup') } },
    @{ Name = 'proton-probe-windows'; Title = 'The program of the Proton tests run by the launcher on Windows itself: 60 seconds, errors after 20 seconds, a process that makes the game and ends, saves, arguments, the next start'; Run = {
        if (Test-Path -LiteralPath $protonProbe) { Invoke-UnitModule 'test_probe_windows' } else { New-Command '' -Blocked 'ito-proton-probe is not compiled' } } },
    @{ Name = 'linux-proton-runtime-60s'; Title = 'The same program for 60 seconds through the launcher, the real GE-Proton and the real Steam Linux Runtime: a sign of life every second, the mod''s answer, saves, log and a normal end'; Run = {
        Invoke-Linux 'linux-proton-runtime-60s' @('proton', 'test_linux_proton_real.RuntimeTests') } },
    @{ Name = 'linux-proton-startup-20s-crash'; Title = 'An error and a Windows exception after 20 seconds through the real Proton, before and after the mod answered: told as what they are, nothing left running, the next start works'; Run = {
        Invoke-Linux 'linux-proton-startup-20s-crash' @('proton', 'test_linux_proton_real.CrashTests') } },
    @{ Name = 'linux-proton-processes'; Title = 'Processes through the real Proton: one that makes the game and ends, helpers, a start that never becomes the game, a silent one, programs of others untouched'; Run = {
        Invoke-Linux 'linux-proton-processes' @('proton', 'test_linux_proton_real.ProcessTests') } },
    @{ Name = 'linux-proton-isolation'; Title = 'Paths with spaces, accents and signs, links, a card, saves by the known folders of Windows, refused writes and the environment of an AppImage, through the real Proton'; Run = {
        Invoke-Linux 'linux-proton-isolation' @('proton', 'test_linux_proton_real.PathTests', 'test_linux_proton_real.IsolationTests') } },
    @{ Name = 'linux-proton-counterproofs-start'; Title = 'Breaks the real start on purpose, first half: another Proton, Wine alone, another prefix, lost and invented exit codes, the wrong process, no next start'; Run = {
        Invoke-Linux 'linux-proton-counterproofs-start' @('proton', 'test_linux_proton_counterproofs.ToolTests', 'test_linux_proton_counterproofs.EndTests', 'test_linux_proton_counterproofs.CountTests') } },
    @{ Name = 'linux-proton-counterproofs-session'; Title = 'Breaks the real session on purpose, second half: early ends, no signs of life, processes left, ignored limits, lost arguments and lines, other save folders'; Run = {
        Invoke-Linux 'linux-proton-counterproofs-session' @('proton', 'test_linux_proton_counterproofs.TimeTests', 'test_linux_proton_counterproofs.FileTests') } }
)

if ($RealCompile) {
    $steps += @{ Name = 'real-compile'; Title = "Game's own AngelScript compiler, headless: A originals compile, B confirmed revision bbc3bbe compiles, C current sources compile, D every fixture gets its error or warning"; Run = {
        Invoke-Python @((Join-Path $root 'tools\as_compile.py'), 'regression') } }
    $steps += @{ Name = 'overlay-compile'; Title = "Game's own AngelScript compiler, headless, with the launcher's pak over untouched originals: every module compiles, the pak's version wins, an error planted in the pak is reported, nothing is written beside the originals"; Run = {
        Invoke-Python @((Join-Path $root 'tools\overlay_compile.py')) } }
    $steps += @{ Name = 'engine-prepare'; Title = "The game's own engine, headless, prepares the scripts while the mod is installed in a temporary launcher folder, for every version of -Game: complete result or the reason, times, nothing written to the game"; Run = {
        Invoke-UnitModule 'test_engine_prepare' } }
    $steps += @{ Name = 'version-compile'; Title = "The main version's AngelScript compiler and bindings, headless, over another version's scripts with the mod: every mod and patched module compiles without errors; not a verdict of that version's own engine, whose executable is never started"; Run = { param([string]$Folder)
        Invoke-Python @((Join-Path $root 'tools\as_compile.py'), 'version', '--game', $Folder) } }
}

$protonProbe = Join-Path $script:ItoLauncherBuild 'bin\ito-proton-probe.exe'
$known = @($steps | ForEach-Object { $_.Name } | Where-Object { $_ -notin $script:ItoNamedGroups })
if ($List) {
    foreach ($step in $steps) { '{0,-16} {1}' -f $step.Name, $step.Title }
    ''
    'sets (-Filter <set>):'
    foreach ($set in $script:ItoGroupSets.Keys) { '{0,-20} {1} ({2} groups)' -f $set, $script:ItoGroupSets[$set].Title, @(Get-ItoSetGroups $set @($known + $script:ItoCompileGroups + $script:ItoNamedGroups | Select-Object -Unique)).Count }
    ''
    'issues (-Issue <number>):'
    foreach ($number in @($script:ItoIssues.Keys | Sort-Object)) { '{0,-20} {1} ({2} groups)' -f $number, $script:ItoIssues[$number].Title, $script:ItoIssues[$number].Groups.Count }
    exit 0
}

$issues = @()
if ($Issue.Count) {
    if ($Filter.Count) { Write-Host '-Issue cannot be combined with -Filter.'; exit 2 }
    try { $issues = @(Get-ItoIssueNumbers $Issue) } catch { Write-Host $_.Exception.Message; exit 2 }
    if (-not $issues.Count) { Write-Host '-Issue needs a number.'; exit 2 }
    $Filter = @($issues | ForEach-Object { $script:ItoIssues[$_].Groups } | Select-Object -Unique)
}
$asked = @(Split-ItoFilter $Filter)
$named = @($asked) + @($asked | Where-Object { $_ -eq 'linux-proton-real' } | ForEach-Object { $script:ItoProtonGroups })
$known = @($steps | ForEach-Object { $_.Name } | Where-Object { $_ -in $known -or $_ -in $named })
$needEngine = @($asked | Where-Object { $_ -in $script:ItoCompileGroups + 'release-compile' })
if ($needEngine.Count -and -not $RealCompile) { Write-Host "$($needEngine -join ', ') starts the game's executable without a window: add -RealCompile"; exit 2 }

$selection = Select-ItoGroups $known $Filter
if ($selection.Unmatched.Count) { Write-Host "no group matches: $($selection.Unmatched -join ', ')"; exit 2 }
$selected = @($steps | Where-Object { $_.Name -in $selection.Names })
if ($Platform -ne 'all') {
    $selected = @($selected | Where-Object { ($_.Name -like 'linux-*') -eq ($Platform -eq 'linux') })
    if (-not $selected.Count) { Write-Host "nothing of this selection runs on $Platform"; exit 2 }
}

$games = @($Game | ForEach-Object { $_ -split ';' } | Where-Object { $_ } | ForEach-Object { (Resolve-Path -LiteralPath $_).ProviderPath } | Select-Object -Unique)
foreach ($folder in $games) {
    if (-not (Test-Path -LiteralPath (Join-Path $folder 'Nuts\Script\Binds.Cache'))) { Write-Host "not a game folder: $folder"; exit 2 }
}

$everyVersion = @($asked | Where-Object { $script:ItoGroupSets.Contains($_) -and $script:ItoGroupSets[$_]['EveryVersion'] })
if (-not $LogDirectory) { $LogDirectory = (Get-ItoDefaults).logs }
$validation = Join-Path $LogDirectory 'validation'
try { New-Item -ItemType Directory -Force -Path $validation | Out-Null }
catch {
    $validation = Join-Path $root 'build\logs\validation'
    New-Item -ItemType Directory -Force -Path $validation | Out-Null
    Write-Warn "log folder $LogDirectory is not available; using $validation"
}

$folders = @($games)
if (-not $folders.Count) {
    $fallback = if ($env:ITO_GAME) { $env:ITO_GAME } else { (Get-ItoDefaults).game }
    if ($fallback -and (Test-Path -LiteralPath (Join-Path $fallback 'Nuts\Script\Binds.Cache'))) { $folders = @($fallback) }
}
$versions = @(Join-ItoVersions @(foreach ($folder in $folders) {
            Write-Host "Identifying $folder"
            $version = Get-ItoGameVersion $folder
            $version.Folder = $folder
            $version
        }))
$gaps = Get-ItoVersionGaps $versions @((Get-Content -LiteralPath (Join-Path $root 'config\profiles.json') -Raw -Encoding UTF8 | ConvertFrom-Json).profiles)
if ($everyVersion.Count -and ($gaps.Missing.Count -or $gaps.Refused.Count)) {
    Write-Host "$($everyVersion -join ', '): nothing was run. -Game needs a folder of every supported version."
    foreach ($label in $gaps.Missing) { Write-Host "  missing: $label" }
    foreach ($folder in $gaps.Refused) { Write-Host "  not usable: $folder" }
    exit 3
}
$everyFolder = @($folders)
$labels = @{}
foreach ($version in $versions) { $labels[$version.Folder] = $version.Name }
$distinct = @($versions | Where-Object { -not $_.SameAs })
$distinct = @($distinct | Where-Object { $_['Main'] }) + @($distinct | Where-Object { -not $_['Main'] })
if ($games.Count) { $games = @($distinct | ForEach-Object { $_.Folder }) }
$folders = @($distinct | ForEach-Object { $_.Folder })
$others = @($distinct | Where-Object { $games.Count -and $_.Contains('Main') -and -not $_.Main } | ForEach-Object { $_.Folder })
$once = if ($issues.Count) { @($known | Where-Object { $_ -notin @($issues | ForEach-Object { $script:ItoIssues[$_].PerVersion }) }) } else { $script:ItoToolGroups }
$selected = @(Expand-ItoGames $selected $games $once | Where-Object { $_.Name -notlike 'version-compile*' -or ($others.Count -and $_.Game -in $others) })
if (-not $selected.Count) { Write-Host 'version-compile needs the folder of another version: -Game'; exit 2 }

$gameSets = @{ 'Version compatibility' = @(Get-ItoSetGroups 'versions' $known); 'Tools and launcher' = $script:ItoToolGroups }
$alone = 'linux-ui', 'linux-mutations-native', 'launcher-deck', 'real-compile', 'overlay-compile', 'engine-prepare', 'version-compile', 'fast-start', 'compile-harness', 'progress', 'session-log', 'build-cli', 'launcher-build', 'launcher-run', 'start-watch', 'launcher-ui', 'bug-report-ui', 'updater-ui', 'updater-config', 'updater-install', 'bug-report-mutations', 'runner-groups'
$limits = @{ 'real-compile' = 1800; 'overlay-compile' = 1800; 'version-compile' = 1800; 'api-check' = 1800; 'real-installs' = 1800; 'engine-prepare' = 7200; 'itb-ne4nad-windows' = 900; 'linux-itb-ne4nad' = 1200 }
$linux = @($selected | Where-Object { $_.Name -like 'linux-*' })
$build = $BuildLauncherTests -or @($issues | Where-Object { $script:ItoIssues[$_]['Build'] }).Count
if ($build -and $Platform -ne 'linux') {
    $toolchain = Get-ItoToolchain
    Sync-ItoDependencies
    Invoke-ItoLoggedBuild { Invoke-ItoLauncherBuild $toolchain @('ito-launcher-tests', 'ito-update-tests', 'ito-update-helper-tests') } $buildOutput
}
if (@($selected | Where-Object { $_.Name -in $script:ItoProtonGroups -and $_.Name -ne 'linux-proton-setup' }).Count) {
    Invoke-ItoLoggedBuild { Invoke-ItoLauncherBuild (Get-ItoToolchain) @('ito-proton-probe') } $buildOutput
    $build = $true
}
$linuxSeconds = 420
# A download of some hundred megabytes, and thousands of scripts of each version through the mount of a Windows drive.
$linuxLimits = @{ 'linux-proton-setup' = 1500; 'linux-real-installs' = 1500; 'linux-itb-ne4nad' = 900 }
if ($linux.Count) {
    Write-Host "$(if ($build) { 'Building and preparing' } else { 'Preparing' }) the Linux tests in $script:ItoLinuxDistro"
    $said = New-Object System.Collections.Generic.List[string]
    Start-ItoLinuxHost ([bool]$build) 4 { param([string]$Line) $said.Add($Line) }
    $buildOutput.AddRange($said)
    if ($script:ItoLinuxProblem) {
        Write-Host "The Linux suites are blocked: $script:ItoLinuxProblem"
        foreach ($line in @($said | Where-Object { $_ -match '\berror\b' } | Select-Object -First 5)) { Write-Host "  $(Limit-ItoText $line)" }
    }
}
$suites = @(foreach ($step in $selected) {
        $group = $step.Name -replace '@\d+$', ''
        $folder = if ($games.Count) { $step.Game } elseif ($folders.Count) { $folders[0] } else { '' }
        # A tool group sees every folder at once; its result belongs to no single version.
        $version = if (-not $folder -or ($group -in $script:ItoToolGroups -and $folders.Count -gt 1) -or $group -eq 'python-version') { '' } else { $labels[$folder] }
        $environment = @{}
        if ($games.Count) { $environment['ITO_GAME'] = $step.Game; $environment['ITO_GAMES'] = $games -join ';'; $environment['ITO_FOLDERS'] = $everyFolder -join ';' }
        if ($group -eq 'engine-prepare') { $environment['ITO_ENGINE_PREPARE'] = '1' }
        $own = & $step.Run $folder
        if ($group -eq 'proton-probe-windows') { $environment['ITO_PROTON_PROBE'] = $protonProbe }
        if ($group -eq 'linux-parity' -and -not $own.Blocked) { $environment['ITO_LINUX_FACTS'] = $script:linuxFacts }
        if ($group -eq 'linux-itb-ne4nad' -and -not $own.Blocked) { $environment['ITO_LINUX_BUNDLE'] = $script:linuxBundle }
        $stage = 'Campaign regression'
        foreach ($name in $gameSets.Keys) { if ($group -in $gameSets[$name]) { $stage = $name } }
        if ($group -like 'linux-*') { $version = '' }
        $limit = if ($limits.ContainsKey($group)) { $limits[$group] } elseif ($linuxLimits.ContainsKey($group)) { $linuxLimits[$group] + 30 } elseif ($group -like 'linux-*') { $linuxSeconds + 30 } else { 900 }
        New-ItoSuite $step.Name $group $version $stage $own $environment (Join-Path $root 'tests') $limit ($group -in $alone) ($group -in 'python-version', 'linux-proton-setup')
    })

$command = @('.\tools\test.ps1')
foreach ($key in $PSBoundParameters.Keys) {
    $value = $PSBoundParameters[$key]
    if ($value -is [switch]) { if ($value) { $command += "-$key" } }
    else { $command += "-$key"; $command += (@($value) | ForEach-Object { "'$_'" }) -join ',' }
}
$interactive = (Test-InteractiveConsole) -and ($env:ITO_PROGRESS_ANIMATE -eq '1' -or [bool]$Host.UI.SupportsVirtualTerminal)
$title = if ($issues.Count) { "Validation of issue $($issues -join ', ')" } elseif ($Filter.Count) { "Validation of $($Filter -join ',')" } else { 'Full validation' }
try { $run = Invoke-ItoTestRun $suites $validation $Jobs $versions ($command -join ' ') $title $interactive $Detail.IsPresent $gaps.Missing }
finally { Stop-ItoLinuxHost }
if ($buildOutput.Count) { [IO.File]::WriteAllLines((Join-Path $run.Directory 'build.log'), [string[]]@($buildOutput | ForEach-Object { Hide-ItoUserName $_ })) }
[Console]::WriteLine("Log: $(Join-Path $run.Directory 'validation.log')")
exit $run.ExitCode
