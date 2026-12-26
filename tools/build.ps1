<#
.SYNOPSIS
  Builds the launcher; -Run also opens it. With -Prepare, -CompileOnly, -RunGame or an option of the game folder it works
  on the development copy of the game instead.
.DESCRIPTION
  Without those options: compiles it_takes_one.exe (MSYS2 CLANG64) and puts it with the tools, the mod and a Python runtime
  into build\launcher. The first build fetches the pinned sources of launcher\deps.txt and Python. The game is not read,
  copied or started. An installation, saves and settings already in that folder are kept; the launcher's PLAY brings newer
  mod files into the installation, copying only what changed. Without -Run the launcher is not opened.

  The development copy is the preparation of the AngelScript scripts and patches in a separate copy of the Steam
  install (see docs\ARCHITECTURE.md). The first run prepares the whole folder; later runs change only what differs: mod
  scripts, templates, patches, the manifest, the settings and files the Steam install itself changed. The Steam install
  is only read. Each run writes <logs>\build\build_NNN.log; -RunGame then writes the session log it_takes_one_NNN.log.
  The game is never started when the preparation fails, when the scripts do not compile or the compiler gives no
  verdict, and never while an instance from the prepared folder is open.
.PARAMETER LauncherOutput
  Where the launcher is put, build\launcher by default. An installed game, saves and logs already there are kept.
.PARAMETER Jobs
  Compiler processes for the launcher, 4 by default.
.PARAMETER Linux
  Builds the native Linux launcher instead, in the WSL distribution UbuntuBuild (tools\build.sh). Nothing is packaged or opened.
.PARAMETER LinuxPackage
  Builds it and makes its AppImage and checksum in dist (tools\package-linux.sh). Both combine only with -Jobs and -LogDirectory.
.PARAMETER Prepare
  Updates the development copy of the game and nothing else.
.PARAMETER Run
  Opens the launcher that was just built, stays attached until it is closed and exits with its exit code. The game is
  installed and started from the launcher; a game left open goes on and is not waited for. The run is written to the build
  log after the result of the build, and to logs\launcher_window.log beside the launcher. Combines only with
  -LauncherOutput, -Jobs and -LogDirectory.
.PARAMETER RunGame
  Development only: starts the prepared game after the update and an approved compile, and waits for it to exit. Exits with the game's
  exit code. The approval of unchanged scripts, bindings, executable and compiler profile is reused.
.PARAMETER CompileOnly
  After the update, refuses import cycles the game's own scripts do not have (tools\import_graph.py), then
  compiles the prepared scripts with the game's compiler, headless (tools\as_compile.py check): the
  executable runs from a staging folder as a commandlet without window, rendering or audio, and is stopped at the end
  of its initial compile. Always compiles, ignoring a recorded approval. Prints every compiler error and warning with
  file, line and column. Exit code 0 compiled, 1 compile errors, 3 no verdict. Not combinable with -RunGame.
.PARAMETER Character
  none, may or cody (stored as ItTakesOne.PreferredCharacter).
.PARAMETER Executable
  Diagnostic for automated tests only: starts this program instead of the game executable.
.PARAMETER EngineArguments
  Diagnostic for automated tests only: replaces the arguments tools\launch.ps1 gives the executable.
.PARAMETER Compiler
  Diagnostic for automated tests only: runs this script instead of tools\as_compile.py. With -RunGame it needs -Executable,
  so a stand-in compiler never approves the real game.
.PARAMETER GameArguments
  Extra arguments for the game (with -RunGame).
.EXAMPLE
  .\tools\build.ps1
  .\tools\build.ps1 -Run
  .\tools\build.ps1 -LauncherOutput "D:\Games\It Takes One"
  .\tools\build.ps1 -LinuxPackage
  .\tools\build.ps1 -Prepare
  .\tools\build.ps1 -CompileOnly
  .\tools\build.ps1 -RunGame -Scope 0 -Solo 1
#>
[CmdletBinding()]
param(
    [switch]$Prepare,
    [switch]$Run,
    [switch]$Linux,
    [switch]$LinuxPackage,
    [switch]$RunGame,
    [switch]$CompileOnly,
    [string]$Game,
    [string]$Prepared,
    [string]$LogDirectory,
    [ValidateSet('none', 'may', 'cody')][string]$Character,
    [ValidateSet(0, 1, 2)][int]$Solo = -1,
    [ValidateSet(0, 1)][int]$Scope = -1,
    [ValidateSet(0, 1)][int]$CutsceneSkip = -1,
    [int]$Follow = -1,
    [ValidateSet(0, 1)][int]$InfiniteJump = -1,
    [ValidateSet(1, 2, 3, 4, 5)][int]$JumpHeight = -1,
    [ValidateSet(1, 2, 3, 4)][int]$AirDash = -1,
    [ValidateSet(100, 150, 200, 300)][int]$MoveSpeed = -1,
    [ValidateSet(0, 1)][int]$InfiniteHealth = -1,
    [ValidateSet(1, 2, 3, 5, 10, 20, 50, 100)][int]$DamageMultiplier = -1,
    [ValidateSet(0, 1)][int]$DebugHud = -1,
    [switch]$CopyAll,
    [string]$Executable,
    [string[]]$EngineArguments,
    [string]$Compiler,
    [string]$LauncherOutput,
    [ValidateRange(1, 32)][int]$Jobs = 4,
    [Parameter(ValueFromRemainingArguments = $true)][string[]]$GameArguments = @()
)

. (Join-Path $PSScriptRoot '_common.ps1')
. (Join-Path $PSScriptRoot '_progress.ps1')
$defaults = Get-ItoDefaults
if (-not $Game) { $Game = $defaults.game }
if (-not $Prepared) { $Prepared = $defaults.prepared }
if (-not $LogDirectory) { $LogDirectory = $defaults.logs }

trap {
    Write-Host "error: $(Hide-ItoUserName $_.Exception.Message)" -ForegroundColor Red
    Stop-ItoBuildLog 1
    exit 1
}
function Stop-Build([string]$Text, [int]$Code = 1) {
    Write-Host "error: $(Hide-ItoUserName $Text)" -ForegroundColor Red
    Stop-ItoBuildLog $Code
    exit $Code
}

if ($RunGame -and $CompileOnly) { Write-Host 'error: -RunGame and -CompileOnly cannot be combined' -ForegroundColor Red; exit 2 }
if ($RunGame -and $Compiler -and -not $Executable) { Write-Host 'error: -Compiler needs -Executable with -RunGame' -ForegroundColor Red; exit 2 }
$launcherOptions = @('Run', 'LauncherOutput', 'Jobs', 'Linux', 'LinuxPackage')
$neutralOptions = @('LogDirectory') + $launcherOptions + [Management.Automation.PSCmdlet]::CommonParameters
$gameOptions = @($PSBoundParameters.Keys | Where-Object { $_ -notin $neutralOptions })
if ($gameOptions.Count -and @($launcherOptions | Where-Object { $PSBoundParameters.ContainsKey($_) }).Count) {
    $hint = if ($Run) { '; -RunGame starts the development copy of the game' } else { '' }
    Write-Host "error: -Run, -LauncherOutput, -Linux, -LinuxPackage and -Jobs belong to the launcher and cannot be combined with -$($gameOptions[0])$hint" -ForegroundColor Red
    exit 2
}
if (($Linux -or $LinuxPackage) -and ($Run -or $LauncherOutput)) { Write-Host 'error: -Linux and -LinuxPackage combine only with -Jobs and -LogDirectory' -ForegroundColor Red; exit 2 }
if ($Linux -or $LinuxPackage) {
    . (Join-Path $PSScriptRoot '_linux.ps1')
    Start-ItoBuildLog $LogDirectory $(if ($LinuxPackage) { 'Linux package' } else { 'Linux launcher' })
    $code = Invoke-ItoLinuxScript $(if ($LinuxPackage) { 'package-linux.sh' } else { 'build.sh' }) @('--jobs', "$([Math]::Min($Jobs, 4))")
    if ($code) { Stop-Build "$(if ($LinuxPackage) { 'the Linux package was not made' } else { 'the Linux launcher does not compile' }) (exit code $code)" $code }
    Stop-ItoBuildLog 0
    exit 0
}
if (-not $gameOptions.Count) {
    . (Join-Path $PSScriptRoot '_launcher_build.ps1')
    Start-ItoBuildLog $LogDirectory 'launcher'
    if (-not $LauncherOutput) { $LauncherOutput = Join-Path $script:RepoRoot 'build\launcher' }
    $LauncherOutput = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($LauncherOutput)
    Build-ItoLauncher $LauncherOutput $Jobs
    $launcher = Join-Path $LauncherOutput 'it_takes_one.exe'
    Write-Host "Built $(Hide-ItoUserName $launcher)" -ForegroundColor Green
    $buildLog = @($script:BuildLogPath | Where-Object { $_ })
    Stop-ItoBuildLog 0
    if (-not $Run) { exit 0 }
    Write-Step 'Opening the launcher'
    exit (Start-ItoLauncher $launcher $buildLog)
}
Start-ItoBuildLog $LogDirectory $(if ($RunGame) { 'update and run' } elseif ($CompileOnly) { 'update and compile' } else { 'update' })
$python = Get-ItoPython
$env:PYTHONDONTWRITEBYTECODE = '1'
$tool = Join-Path $PSScriptRoot 'prepare_game.py'

Write-Step 'Checking for a running game'
$open = @(Get-ItoRunningGame $Prepared)
if ($open.Count) { Stop-Build "the prepared game is already running (PID $($open.Id -join ', ')); close it first, nothing was changed" }

$arguments = @($tool, 'update', '--game', $Game, '--out', $Prepared)
if ($Character) { $arguments += @('--character', $Character) }
if ($Solo -ge 0) { $arguments += @('--solo', "$Solo") }
if ($Scope -ge 0) { $arguments += @('--scope', "$Scope") }
if ($CutsceneSkip -ge 0) { $arguments += @('--cutscene-skip', "$CutsceneSkip") }
if ($Follow -ge 0) { $arguments += @('--follow', "$Follow") }
if ($InfiniteJump -ge 0) { $arguments += @('--infinite-jump', "$InfiniteJump") }
if ($JumpHeight -ge 0) { $arguments += @('--jump-height', "$JumpHeight") }
if ($AirDash -ge 0) { $arguments += @('--air-dash', "$AirDash") }
if ($MoveSpeed -ge 0) { $arguments += @('--move-speed', "$MoveSpeed") }
if ($InfiniteHealth -ge 0) { $arguments += @('--infinite-health', "$InfiniteHealth") }
if ($DamageMultiplier -ge 0) { $arguments += @('--damage-multiplier', "$DamageMultiplier") }
if ($DebugHud -ge 0) { $arguments += @('--debug-hud', "$DebugHud") }
if ($CopyAll) { $arguments += '--copy-all' }

$progress = New-ItoProgress (Test-InteractiveConsole) { param([string]$Text) [Console]::Write($Text) } { param([string]$Text) Write-Host $Text }

# Streams the tool's output as it is produced: -u keeps Python from buffering the pipe, and -I would ignore
# PYTHONUNBUFFERED. Progress events drive the bar; every other line is kept, and shown at once with -Echo.
function Invoke-PreparationTool([string[]]$ToolArguments, [switch]$Echo) {
    $lines = New-Object Collections.Generic.List[string]
    $savedPreference = $ErrorActionPreference
    $savedProgress = $env:ITO_PROGRESS
    $ErrorActionPreference = 'Continue'
    $env:ITO_PROGRESS = '1'
    try {
        & $python -I -B -u @ToolArguments 2>&1 | ForEach-Object {
            $text = "$_"
            if (Receive-ItoProgress $progress $text) { return }
            Clear-ItoProgressLine $progress
            $lines.Add($text)
            if ($Echo -and $text -notlike 'summary *') { Write-Host (Hide-ItoUserName $text) }
        }
        $code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $savedPreference
        $env:ITO_PROGRESS = $savedProgress
        Clear-ItoProgressLine $progress
    }
    return [pscustomobject]@{ Lines = @($lines); Code = $code }
}

$update = Invoke-PreparationTool $arguments -Echo
$summaryLine = @($update.Lines | Where-Object { $_ -like 'summary *' }) | Select-Object -Last 1
$summary = if ($summaryLine) { $summaryLine.Substring(8) | ConvertFrom-Json } else { $null }
$code = $update.Code
if ($code -ne 0 -or -not $summary) { Stop-Build "the preparation failed (exit code $code); the game was not started" $(if ($code) { $code } else { 1 }) }

$verify = Invoke-PreparationTool @($tool, 'verify', '--quick', '--game', $Game, '--out', $Prepared)
if ($verify.Code -ne 0) {
    foreach ($line in $verify.Lines) { Write-Host "  $(Hide-ItoUserName $line)" }
    Stop-Build 'the prepared folder does not verify; the game was not started'
}
if ($summary.mode -eq 'full') { Write-Step "Prepared game: complete ($($summary.added) files)" }
Write-Host "Files: $($summary.added) added, $($summary.updated) updated, $($summary.restored) restored, $($summary.removed) removed, $($summary.reused) reused; $($summary.copied) copied from the game, $($summary.hashed) hashed"
if ($CompileOnly -or $RunGame) {
    Write-Step 'Checking the imports of the prepared scripts for cycles'
    $graph = Invoke-PreparationTool @((Join-Path $PSScriptRoot 'import_graph.py'), '--game', $Game, '--prepared', $Prepared) -Echo
    if ($graph.Code -ne 0) { Stop-Build "the prepared scripts import each other in a cycle the compiler refuses (exit code $($graph.Code)); the game was not started" 1 }
    Write-Step "Compiling the scripts with the game's AngelScript compiler (headless)"
    if (-not $Compiler) { $Compiler = Join-Path $PSScriptRoot 'as_compile.py' }
    $compileArguments = @($Compiler, 'check', '--prepared', $Prepared, '--game', $Game)
    if ($RunGame) { $compileArguments += '--reuse' }
    $compile = Invoke-PreparationTool $compileArguments -Echo
    # An exit code of 0 without the verdict line approves nothing.
    $approved = $compile.Code -eq 0 -and @($compile.Lines | Where-Object { $_ -like 'result: compiled*' }).Count -gt 0
    $compileCode = if ($approved) { 0 } elseif ($compile.Code) { $compile.Code } else { 3 }
    if ($CompileOnly) {
        Stop-ItoBuildLog $compileCode
        exit $compileCode
    }
    if (-not $approved) { Stop-Build "the scripts were not approved by the compiler (exit code $compileCode); the game was not started" $compileCode }
}
Stop-ItoBuildLog 0
if (-not $RunGame) { return }

Write-Step 'Launching It Takes One'
$launch = @{ Prepared = $Prepared; Game = $Game; LogDirectory = $LogDirectory; GameArguments = $GameArguments }
if ($Executable) { $launch.Executable = $Executable }
if ($PSBoundParameters.ContainsKey('EngineArguments')) { $launch.EngineArguments = $EngineArguments }
& (Join-Path $PSScriptRoot 'launch.ps1') @launch
exit $LASTEXITCODE
