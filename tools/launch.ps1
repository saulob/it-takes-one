<#
.SYNOPSIS
  Starts the prepared game for a manual test session and collects its diagnostics into one numbered log.
.DESCRIPTION
  Run by hand only. Verifies the prepared folder, reserves <logs>\it_takes_one_NNN.log, writes the session header and
  backs up the save files (shared with the original game); tools\session.py then starts the prepared executable and
  appends to that one file its stdout and stderr, the mod's events, any engine log and new UE crash report, and the
  exit code. No other log file is left behind.
.EXAMPLE
  .\tools\launch.ps1
#>
[CmdletBinding()]
param([string]$Prepared, [string]$Game, [string]$LogDirectory, [string[]]$GameArguments = @(), [string]$Executable, [string[]]$EngineArguments)

. (Join-Path $PSScriptRoot '_common.ps1')
$defaults = Get-ItoDefaults
if (-not $Prepared) { $Prepared = $defaults.prepared }
if (-not $Game) { $Game = $defaults.game }
if (-not $LogDirectory) { $LogDirectory = $defaults.logs }

$python = Get-ItoPython
$env:PYTHONDONTWRITEBYTECODE = '1'
$status = & $python -I -B (Join-Path $PSScriptRoot 'prepare_game.py') status --quick --json --game $Game --out $Prepared | Out-String
$state = $status | ConvertFrom-Json
if (-not $state.ok) { Write-Host $status; throw "the prepared folder does not verify; run tools\build.ps1 -Prepare first" }
$marker = Get-Content -LiteralPath (Join-Path $Prepared '.ito_view.json') -Raw | ConvertFrom-Json

$open = @(Get-ItoRunningGame $Prepared)
if ($open.Count) { throw "the prepared game is already running (PID $($open.Id -join ', '))" }

$log = New-ItoNumberedLog $LogDirectory
function Write-SessionLine([string]$Line) { $log.Writer.WriteLine($Line); Write-Host $Line }

$saveDir = if ($env:ITO_SAVE_DIR) { $env:ITO_SAVE_DIR } else { Join-Path $env:LOCALAPPDATA 'ItTakesTwo' }
try {
    Write-SessionLine "[session] It Takes One $($marker.mod_version), profile $($marker.profile), Steam build $($marker.steam_buildid)"
    Write-SessionLine "[session] started $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')"
    Write-SessionLine "[session] prepared $(Hide-ItoUserName $Prepared) ($($marker.prepared_at))"
    foreach ($entry in $marker.fingerprints.PSObject.Properties) { Write-SessionLine "[session] fingerprint $($entry.Name) $($entry.Value)" }
    Write-SessionLine "[session] settings $($marker.settings | ConvertTo-Json -Compress)"

    $backup = Join-Path $LogDirectory ('save_backups\it_takes_one_{0:D3}' -f $log.Number)
    $saves = @(Get-ChildItem -LiteralPath $saveDir -Filter '*.Nuts' -File -ErrorAction SilentlyContinue)
    if ($saves.Count) {
        # A restarted log sequence reuses numbers; an earlier backup is never written over.
        $numbered = $backup
        for ($copy = 2; Test-Path -LiteralPath $backup; $copy++) { $backup = "${numbered}_$copy" }
        New-Item -ItemType Directory -Force -Path $backup | Out-Null
        foreach ($save in $saves) { Copy-Item -LiteralPath $save.FullName -Destination $backup }
        Write-SessionLine "[session] backed up $($saves.Count) save file(s) to $(Hide-ItoUserName $backup)"
    } else {
        Write-SessionLine "[session] no save files found in $(Hide-ItoUserName $saveDir)"
    }
} finally {
    $log.Writer.Dispose()
}

# From here session.py appends to the same file: process output, mod events, staged engine log, crash reports, exit code.
$exe = if ($Executable) { $Executable } else { Join-Path $Prepared 'Nuts\Binaries\Win64\ItTakesTwo.exe' }
$sessionArguments = @((Join-Path $PSScriptRoot 'session.py'), 'run', '--log', $log.Path, '--save-dir', $saveDir, '--exe', $exe)
if (-not $PSBoundParameters.ContainsKey('EngineArguments')) { $sessionArguments += '--abslog'; $EngineArguments = @() }
$sessionArguments += '--'
$sessionArguments += @($EngineArguments) + @($GameArguments)
& $python -I -B -u @sessionArguments
$code = $LASTEXITCODE
Write-Host "session log: $($log.Path)"
exit $code
