# tools\test.ps1 -UpdaterUI: a manual look at the self-update in a throwaway launcher folder under the temporary folder, with a
# pretended release served on 127.0.0.1. It opens the launcher, so only a person runs it. Dot-sourced by test.ps1.

function Invoke-ItoUpdaterUi([int]$Jobs) {
    $toolchain = Get-ItoToolchain
    Sync-ItoDependencies
    $runtime = Sync-ItoPythonRuntime
    Write-Step 'Building trg-updater and ito-updater-ui'
    $bin = Invoke-ItoLauncherBuild $toolchain @('trg-updater', 'ito-updater-ui') $Jobs
    $licenses = Get-ItoLauncherLicenses $toolchain
    $arguments = @((Join-Path $script:RepoRoot 'tools\try_update.py'), '--programs', $bin, '--runtime', $runtime.File, '--runtime-sha256', $runtime.Sha256)
    foreach ($name in $licenses.Keys) { $arguments += @('--license', "$name=$($licenses[$name])") }
    & (Get-ItoPython) -I -B -u @arguments | Out-Host
    return $LASTEXITCODE
}
