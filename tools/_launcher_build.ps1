# The launcher's build, dot-sourced by build.ps1 and test.ps1 after _common.ps1: MSYS2 CLANG64, CMake and Ninja, the pinned
# sources of launcher\deps.txt with launcher\patches, and the pinned Python of launcher\python-runtime.txt.

$script:ItoDeps = Join-Path $script:RepoRoot 'build\deps'
$script:ItoLauncherBuild = Join-Path $script:RepoRoot 'build\cmake\launcher'
$script:ItoLauncherPackages = 'mingw-w64-clang-x86_64-{toolchain,cmake,ninja,sdl3}'
$script:ItoStamp = '.ito_commit'

function Get-ItoToolchain {
    foreach ($root in @($env:MSYS2_ROOT, 'C:\msys64', 'D:\msys64') | Where-Object { $_ }) {
        $clang = Join-Path $root 'clang64'
        $missing = @('bin\clang++.exe', 'bin\cmake.exe', 'bin\ninja.exe', 'bin\windres.exe', 'lib\libSDL3.a' | Where-Object { -not (Test-Path -LiteralPath (Join-Path $clang $_)) })
        if (-not $missing.Count) { return $clang }
        if (Test-Path -LiteralPath $clang) { throw "MSYS2 CLANG64 in $root lacks $($missing -join ', '); in its CLANG64 shell run: pacman -S --needed $script:ItoLauncherPackages" }
    }
    throw "MSYS2 was not found; install it from https://www.msys2.org and run in its CLANG64 shell: pacman -S --needed $script:ItoLauncherPackages"
}

# The commit and, for a patched source, one hash over its patches.
function Get-ItoDependencyStamp([string]$Name, [string]$Commit) {
    $patches = @(Get-ChildItem -LiteralPath (Join-Path $script:RepoRoot "launcher\patches\$Name") -Filter '*.patch' -File -ErrorAction SilentlyContinue | Sort-Object Name)
    if (-not $patches.Count) { return [pscustomobject]@{ Text = $Commit; Patches = $patches } }
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        $lines = foreach ($patch in $patches) { "$($patch.Name):$([BitConverter]::ToString($sha.ComputeHash([IO.File]::ReadAllBytes($patch.FullName))).Replace('-', ''))" }
        $hash = [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($lines -join "`n"))).Replace('-', '')
    } finally { $sha.Dispose() }
    return [pscustomobject]@{ Text = "$Commit`n$hash"; Patches = $patches }
}

function Read-ItoDependencies {
    foreach ($line in Get-Content -LiteralPath (Join-Path $script:RepoRoot 'launcher\deps.txt')) {
        if ($line -match '^\s*(#|$)') { continue }
        $name, $url, $commit = -split $line
        if ($name -notmatch '^[a-z0-9-]+$' -or $url -notmatch '^https://' -or $commit -notmatch '^[0-9a-f]{40}$') { throw "invalid line in launcher\deps.txt: $line" }
        [pscustomobject]@{ Name = $name; Url = $url; Commit = $commit; Folder = Join-Path $script:ItoDeps $name; Stamp = Get-ItoDependencyStamp $name $commit }
    }
}

function Test-ItoDependency($Dependency) {
    $stamp = Join-Path $Dependency.Folder $script:ItoStamp
    return (Test-Path -LiteralPath $stamp) -and (Get-Content -LiteralPath $stamp -Raw).Trim() -eq $Dependency.Stamp.Text
}

# Fetches the sources that are missing, at another commit or with other patches.
function Sync-ItoDependencies {
    foreach ($dependency in Read-ItoDependencies) {
        if (Test-ItoDependency $dependency) { continue }
        if (-not (Get-Command git -ErrorAction SilentlyContinue)) { throw 'git is needed to fetch the sources of launcher\deps.txt' }
        Write-Step "Fetching $($dependency.Name) ($($dependency.Commit.Substring(0, 7)))"
        $folder = $dependency.Folder
        if (Test-Path -LiteralPath $folder) {
            $found = Get-ItoCanonicalDirectory $folder
            if ($found.Parent.FullName -ne (Get-ItoCanonicalDirectory $script:ItoDeps).FullName) { throw "unexpected folder: $folder" }
            Remove-Item -LiteralPath $found.FullName -Recurse -Force
        }
        New-Item -ItemType Directory -Force -Path $folder | Out-Null
        & git -C $folder init --quiet
        & git -C $folder fetch --quiet --depth 1 $dependency.Url $dependency.Commit
        if ($LASTEXITCODE -ne 0) { throw "git could not fetch $($dependency.Url)" }
        & git -C $folder -c advice.detachedHead=false -c core.autocrlf=false checkout --quiet FETCH_HEAD
        if ($LASTEXITCODE -ne 0) { throw "git could not check out $($dependency.Name)" }
        foreach ($patch in $dependency.Stamp.Patches) {
            & git -C $folder -c core.autocrlf=false apply $patch.FullName
            if ($LASTEXITCODE -ne 0) { throw "$($patch.Name) does not apply to $($dependency.Name)" }
        }
        [IO.File]::WriteAllText((Join-Path $folder $script:ItoStamp), $dependency.Stamp.Text, [Text.Encoding]::ASCII)
    }
}

function Read-ItoPythonPin {
    $pin = @{}
    foreach ($line in Get-Content -LiteralPath (Join-Path $script:RepoRoot 'launcher\python-runtime.txt')) {
        if ($line -match '^\s*(\w+)\s*=\s*(\S+)\s*$') { $pin[$Matches[1]] = $Matches[2] }
    }
    if ($pin.url -notmatch '^https://www\.python\.org/' -or $pin.sha256 -notmatch '^[0-9a-f]{64}$') { throw 'invalid launcher\python-runtime.txt' }
    return [pscustomobject]@{ Url = $pin.url; Sha256 = $pin.sha256; File = Join-Path $script:ItoDeps ([IO.Path]::GetFileName($pin.url)) }
}

# The pinned package, downloaded once; a file with another hash is never used.
function Sync-ItoPythonRuntime {
    $pin = Read-ItoPythonPin
    if ((Test-Path -LiteralPath $pin.File) -and (Get-FileHash -LiteralPath $pin.File -Algorithm SHA256).Hash -eq $pin.Sha256) { return $pin }
    Write-Step "Downloading $([IO.Path]::GetFileName($pin.File))"
    New-Item -ItemType Directory -Force -Path $script:ItoDeps | Out-Null
    $partial = "$($pin.File).part"
    $savedProgress = $ProgressPreference
    $ProgressPreference = 'SilentlyContinue'
    try { Invoke-WebRequest -Uri $pin.Url -OutFile $partial -UseBasicParsing -TimeoutSec 120 } finally { $ProgressPreference = $savedProgress }
    if ((Get-FileHash -LiteralPath $partial -Algorithm SHA256).Hash -ne $pin.Sha256) { throw "$($pin.Url) does not have the pinned SHA-256; nothing was used" }
    Move-Item -LiteralPath $partial -Destination $pin.File -Force
    return $pin
}

function Get-ItoModVersion {
    $line = Select-String -LiteralPath (Join-Path $script:RepoRoot 'tools\common.py') -Pattern '^MOD_VERSION = "([^"]+)"' | Select-Object -First 1
    if (-not $line) { throw 'MOD_VERSION was not found in tools\common.py' }
    return $line.Matches[0].Groups[1].Value
}

# Configures when needed and builds the named targets with a limited number of jobs. Returns the folder of the programs.
function Invoke-ItoLauncherBuild([string]$Toolchain, [string[]]$Targets, [int]$Jobs = 4) {
    $savedPath = $env:PATH
    $savedPreference = $ErrorActionPreference
    $env:PATH = "$Toolchain\bin;$env:PATH"
    $ErrorActionPreference = 'Continue'
    try {
        & cmake -S (Join-Path $script:RepoRoot 'launcher') -B $script:ItoLauncherBuild -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++ `
            "-DITO_MOD_VERSION=$(Get-ItoModVersion)" "-DITO_DEPS_DIR=$($script:ItoDeps.Replace('\', '/'))" 2>&1 | ForEach-Object { Write-Host "$_" }
        if ($LASTEXITCODE -ne 0) { throw 'the CMake configuration failed' }
        & ninja -C $script:ItoLauncherBuild -j $Jobs @Targets 2>&1 | ForEach-Object { Write-Host "$_" }
        if ($LASTEXITCODE -ne 0) { throw 'the launcher does not compile' }
    } finally {
        $env:PATH = $savedPath
        $ErrorActionPreference = $savedPreference
    }
    return Join-Path $script:ItoLauncherBuild 'bin'
}

function Get-ItoLauncherLicenses([string]$Toolchain) {
    $licenses = [ordered]@{ 'sources' = Join-Path $script:RepoRoot 'launcher\deps.txt'; 'Dear ImGui' = Join-Path $script:ItoDeps 'imgui\LICENSE.txt' }
    $licenses['GPL-2.0'] = Join-Path $script:RepoRoot 'LICENSE'
    foreach ($text in Get-ChildItem -LiteralPath (Join-Path $script:RepoRoot 'launcher\licenses') -Filter '*.txt' -File | Sort-Object Name) { $licenses[$text.BaseName] = $text.FullName }
    $files = [ordered]@{ 'SDL3' = 'SDL3\LICENSE.txt'; 'LLVM libc++' = 'libc++\LICENSE'; 'LLVM libunwind' = 'libunwind\LICENSE'
        'LLVM compiler-rt' = 'compiler-rt\LICENSE'; 'mingw-w64' = 'crt\COPYING.MinGW-w64-runtime.txt'; 'winpthreads' = 'winpthreads\COPYING' }
    foreach ($name in $files.Keys) {
        $licenses[$name] = Join-Path $Toolchain "share\licenses\$($files[$name])"
        if (-not (Test-Path -LiteralPath $licenses[$name])) { throw "no license text for $name at $($licenses[$name])" }
    }
    return $licenses
}

# One line about the run of the launcher, shown and appended to every log of the run. The launcher writes to its window log at the same time.
function Write-ItoRunLine([string[]]$Logs, [string]$Text) {
    $Text = Hide-ItoUserName $Text
    Write-Host $Text
    $bytes = [Text.Encoding]::UTF8.GetBytes("$((Get-Date).ToString('yyyy-MM-dd HH:mm:ss.fff')) build.ps1: $Text`r`n")
    foreach ($log in $Logs) {
        try {
            New-Item -ItemType Directory -Force -Path (Split-Path $log -Parent) | Out-Null
            $stream = New-Object IO.FileStream($log, [IO.FileMode]::Append, [IO.FileAccess]::Write, [IO.FileShare]::ReadWrite)
            try { $stream.Write($bytes, 0, $bytes.Length) } finally { $stream.Dispose() }
        } catch { Write-Warn "The run is not in $(Hide-ItoUserName $log): $(Hide-ItoUserName $_.Exception.Message)" }
    }
}

# "name (PID n)" of what the process started and is still open, also after its own end; nothing is stopped.
function Get-ItoOpenDescendants([int]$Id, [DateTime]$Started) {
    try { $all = @(Get-CimInstance Win32_Process -Property ProcessId, ParentProcessId, Name, CreationDate -OperationTimeoutSec 5 -ErrorAction Stop) }
    catch { return @('not known: ' + $_.Exception.Message) }
    $found = @()
    $parents = @([pscustomobject]@{ Id = $Id; Since = $Started })
    while ($parents.Count) {
        # A process id is used again after its owner ended: only what was created after the parent is its child.
        $children = @(foreach ($parent in $parents) {
            $all | Where-Object { $_.ParentProcessId -eq $parent.Id -and $_.ProcessId -ne $parent.Id -and $_.CreationDate -ge $parent.Since } |
                ForEach-Object { [pscustomobject]@{ Id = $_.ProcessId; Since = $_.CreationDate; Name = $_.Name } }
        })
        $found += $children | ForEach-Object { "$($_.Name) (PID $($_.Id))" }
        $parents = $children
    }
    return $found
}

# Opens the launcher, waits for that process alone and returns its exit code. Start-Process -Wait would also wait for every program
# the launcher leaves open: the game goes on by itself, and so does the helper that keeps its log.
function Start-ItoLauncher([string]$Launcher, [string[]]$Logs = @(), [string[]]$Arguments = @()) {
    $folder = Split-Path $Launcher -Parent
    $Logs = @($Logs) + (Join-Path $folder 'logs\launcher_window.log')
    $start = @{ FilePath = $Launcher; WorkingDirectory = [Management.Automation.WildcardPattern]::Escape($folder); NoNewWindow = $true; PassThru = $true }
    if ($Arguments.Count) { $start.ArgumentList = $Arguments }
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $began = Get-Date
    try { $process = Start-Process @start }
    catch {
        Write-ItoRunLine $Logs "run: the launcher did not start: $($_.Exception.Message)"
        throw
    }
    $null = $process.Handle # keeps the exit code readable after the process ends
    Write-ItoRunLine $Logs "run: launcher opened, PID $($process.Id)"
    $ended = $false
    try {
        while (-not $process.WaitForExit(500)) { } # in steps, so Ctrl+C is answered
        $ended = $true
        $seconds = $clock.Elapsed.TotalSeconds.ToString('0.0', [Globalization.CultureInfo]::InvariantCulture)
        Write-ItoRunLine $Logs "run: launcher closed after $seconds s, exit code $($process.ExitCode)"
        $open = @(Get-ItoOpenDescendants $process.Id $began.AddSeconds(-1))
        if ($open.Count) { Write-ItoRunLine $Logs "run: still open and not waited for: $($open -join ', ')" }
        return $process.ExitCode
    } finally {
        if (-not $ended) { Write-ItoRunLine $Logs "run: the wait was interrupted; the launcher (PID $($process.Id)) was not stopped" }
    }
}

# Builds it_takes_one.exe and its updater and puts them with the tools, the mod and Python into $Output. The game is not needed or read.
function Build-ItoLauncher([string]$Output, [int]$Jobs = 4) {
    $toolchain = Get-ItoToolchain
    Sync-ItoDependencies
    $python = Sync-ItoPythonRuntime
    Write-Step 'Building the launcher'
    $bin = Invoke-ItoLauncherBuild $toolchain @('it_takes_one', 'trg-updater') $Jobs
    Write-Step "Putting the launcher together in $Output"
    $licenses = Get-ItoLauncherLicenses $toolchain
    $arguments = @((Join-Path $script:RepoRoot 'tools\package_launcher.py'), '--out', $Output, '--exe', (Join-Path $bin 'it_takes_one.exe'),
        '--updater', (Join-Path $bin 'trg-updater.exe'), '--runtime', $python.File, '--runtime-sha256', $python.Sha256)
    foreach ($name in $licenses.Keys) { $arguments += @('--license', "$name=$($licenses[$name])") }
    & (Get-ItoPython) -I -B @arguments | ForEach-Object { Write-Host (Hide-ItoUserName "$_") }
    if ($LASTEXITCODE -ne 0) { throw 'the launcher folder could not be put together' }
}
