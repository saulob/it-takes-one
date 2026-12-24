# Shared helpers, dot-sourced by the other tools. Works in Windows PowerShell 5.1 and PowerShell 7.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$script:RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$script:ProjectSlug = 'it_takes_one'

# 8.3 short names (TMP is often one) are not matched by .NET directory enumeration.
function Get-ItoLongPath([string]$Path) {
    if ($PSVersionTable.PSVersion.Major -ge 6 -and -not $IsWindows) { return $Path }
    if (-not ('ItoLongPath' -as [type])) {
        Add-Type -TypeDefinition @'
using System.Runtime.InteropServices;
using System.Text;
public static class ItoLongPath {
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern uint GetLongPathNameW(string shortPath, StringBuilder longPath, uint size);
    public static string Expand(string path) {
        var buffer = new StringBuilder(32768);
        uint length = GetLongPathNameW(path, buffer, (uint)buffer.Capacity);
        return length == 0 || length >= buffer.Capacity ? null : buffer.ToString();
    }
}
'@
    }
    $long = [ItoLongPath]::Expand($Path)
    if (-not $long) { throw "cannot resolve the long form of $Path" }
    return $long
}

# The canonical directory of an existing absolute path: every segment resolved from the drive root (long names, real
# case), refusing ".", "..", .git, .claude, wildcards and reparse points anywhere on the way.
function Get-ItoCanonicalDirectory([string]$Path) {
    if ([string]::IsNullOrWhiteSpace($Path) -or -not [IO.Path]::IsPathRooted($Path) -or
        $Path -match '(^|[\\/])(\.{1,2}|\.git|\.claude)([\\/]|$)') {
        throw "unsafe directory path: '$Path'"
    }
    $absolute = [IO.Path]::GetFullPath($Path)
    if ($absolute.Contains('~')) { $absolute = Get-ItoLongPath $absolute }
    $anchor = [IO.Path]::GetPathRoot($absolute)
    $item = Get-Item -Force -LiteralPath $anchor -ErrorAction Stop
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "reparse point in directory path: $anchor" }
    foreach ($part in ($absolute.Substring($anchor.Length).TrimEnd('\', '/') -split '[\\/]')) {
        if (-not $part) { continue }
        if ($part -match '[*?]|[. ]$') { throw "unsafe directory path segment: $part" }
        $children = @($item.GetDirectories($part))
        if ($children.Count -ne 1) { throw "cannot resolve directory: $Path" }
        $item = $children[0]
        if ($item.Name -in '.git', '.claude' -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "unsafe directory entry: $($item.FullName)"
        }
    }
    return $item
}

function Test-ItoRepositoryOverlap([string]$Path) {
    $repo = $script:RepoRoot.TrimEnd('\') + '\'
    $dir = $Path.TrimEnd('\') + '\'
    return $dir.StartsWith($repo, [StringComparison]::OrdinalIgnoreCase) -or $repo.StartsWith($dir, [StringComparison]::OrdinalIgnoreCase)
}

function Get-ItoTestTempBase {
    $base = (Get-ItoCanonicalDirectory ([IO.Path]::GetTempPath())).FullName.TrimEnd('\')
    if ((Test-ItoRepositoryOverlap $base) -or $null -eq [IO.Path]::GetDirectoryName($base)) {
        throw "unsafe test temp directory: $base"
    }
    return $base
}

# Each directory remembers the canonical base it was created in; cleanup checks against that captured base.
$script:ItoTestDirectories = [Collections.Generic.Dictionary[string, string]]::new([StringComparer]::OrdinalIgnoreCase)

function New-ItoTestDirectory([string]$Name) {
    if ($Name -notmatch '^[a-z0-9_]+$') { throw 'invalid test directory name' }
    $base = Get-ItoTestTempBase
    $path = Join-Path $base ("ito_${Name}_test_" + [guid]::NewGuid().ToString('N').Substring(0, 12))
    $created = New-Item -ItemType Directory -Path $path -ErrorAction Stop
    $canonical = (Get-ItoCanonicalDirectory $created.FullName).FullName
    $script:ItoTestDirectories[$canonical] = $base
    return $canonical
}

function Remove-ItoTestDirectory([string]$Path) {
    $dir = Get-ItoCanonicalDirectory $Path
    $base = $null
    if (-not $script:ItoTestDirectories.TryGetValue($dir.FullName, [ref]$base)) {
        throw "refusing to remove a directory this run did not create: $Path"
    }
    if ($dir -isnot [IO.DirectoryInfo] -or ($dir.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
        $null -eq $dir.Parent -or $dir.Parent.FullName.TrimEnd('\') -ne $base -or
        $dir.Name -notmatch '^ito_[a-z0-9_]+_test_[0-9a-f]{12}$' -or (Test-ItoRepositoryOverlap $dir.FullName)) {
        throw "refusing to remove test directory: $Path"
    }
    $entries = @(Get-ChildItem -LiteralPath $dir.FullName -Force)
    if ($entries.Count) { throw "test directory is not empty: $($dir.FullName)" }
    [IO.Directory]::Delete($dir.FullName)
    [void]$script:ItoTestDirectories.Remove($dir.FullName)
}

# Runs $Body with TMP and TEMP pointing at a fresh owned directory. Anything a test leaves behind stops the run instead
# of being deleted, so residue is reported exactly as found.
function Invoke-ItoIsolatedTemp([string]$Name, [scriptblock]$Body) {
    $owned = New-ItoTestDirectory $Name
    $savedTmp = [Environment]::GetEnvironmentVariable('TMP', 'Process')
    $savedTemp = [Environment]::GetEnvironmentVariable('TEMP', 'Process')
    try {
        [Environment]::SetEnvironmentVariable('TMP', $owned, 'Process')
        [Environment]::SetEnvironmentVariable('TEMP', $owned, 'Process')
        & $Body $owned
    } finally {
        [Environment]::SetEnvironmentVariable('TMP', $savedTmp, 'Process')
        [Environment]::SetEnvironmentVariable('TEMP', $savedTemp, 'Process')
        $residue = @(Get-ChildItem -LiteralPath $owned -Force | ForEach-Object FullName)
        if ($residue.Count) { throw "test residue left in ${owned}: $($residue -join ', ')" }
        Remove-ItoTestDirectory $owned
    }
}

function Get-ItoPython {
    foreach ($name in 'python', 'py') {
        $command = Get-Command $name -ErrorAction SilentlyContinue
        if ($command) { return $command.Source }
    }
    throw 'Python 3.10 or newer is required (python or py on PATH)'
}

# Settings of config\profiles.json with the folders of this PC: config\local.json, or what tools\local_folders.py finds.
function Get-ItoDefaults {
    $defaults = (Get-Content -LiteralPath (Join-Path $script:RepoRoot 'config\profiles.json') -Raw | ConvertFrom-Json).defaults
    $local = Join-Path $script:RepoRoot 'config\local.json'
    $sources = @(if (Test-Path -LiteralPath $local) { Get-Content -LiteralPath $local -Raw | ConvertFrom-Json })
    foreach ($attempt in 1, 2) {
        foreach ($source in $sources) {
            foreach ($entry in $source.PSObject.Properties) { $defaults | Add-Member -NotePropertyName $entry.Name -NotePropertyValue $entry.Value -Force }
        }
        if (-not @('game', 'prepared', 'logs' | Where-Object { $_ -notin $defaults.PSObject.Properties.Name }).Count) { break }
        $found = & (Get-ItoPython) -I -B (Join-Path $script:RepoRoot 'tools\local_folders.py')
        if ($LASTEXITCODE) { throw 'the folders of this PC could not be read (tools\local_folders.py)' }
        $sources = @($found | ConvertFrom-Json)
    }
    return $defaults
}

# Reserves <Name>_NNN.log with an exclusive create, numbered past both the folder contents and a sequence file, so a
# number is never reused even after logs are deleted.
function New-ItoNumberedLog([string]$Directory, [string]$Name = $script:ProjectSlug) {
    New-Item -ItemType Directory -Force -Path $Directory | Out-Null
    $pattern = '^' + [regex]::Escape($Name) + '_(\d+)\.log$'
    $sequenceFile = Join-Path $Directory ".${Name}_log_sequence"
    for ($attempt = 0; $attempt -lt 1000; $attempt++) {
        $last = [int64]0
        foreach ($file in [IO.Directory]::GetFiles($Directory)) {
            if ([IO.Path]::GetFileName($file) -match $pattern) {
                $found = [int64]$Matches[1]
                if ($found -gt $last) { $last = $found }
            }
        }
        if (Test-Path -LiteralPath $sequenceFile) {
            $stored = [int64]0
            if ([int64]::TryParse((Get-Content -LiteralPath $sequenceFile -Raw).Trim(), [ref]$stored) -and $stored -gt $last) { $last = $stored }
        }
        $number = $last + 1
        $path = Join-Path $Directory ('{0}_{1:D3}.log' -f $Name, $number)
        try {
            $stream = New-Object IO.FileStream($path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read)
        } catch [IO.IOException] { continue }
        [IO.File]::WriteAllText($sequenceFile, "$number", (New-Object Text.UTF8Encoding($false)))
        $writer = New-Object IO.StreamWriter($stream, (New-Object Text.UTF8Encoding($false)))
        $writer.AutoFlush = $true
        return [pscustomobject]@{ Path = $path; Number = $number; Writer = $writer }
    }
    throw "could not reserve a log in $Directory"
}

function Write-Step([string]$Text) { Write-Host "==> $Text" -ForegroundColor Cyan }
function Write-Warn([string]$Text) { Write-Host "  [warn] $Text" -ForegroundColor Yellow }

$script:BuildLogPath = $null
$script:BuildTranscript = $null

# <logs>\build\build_NNN.log, numbered by New-ItoNumberedLog and never reused; the transcript appends to it.
function Start-ItoBuildLog([string]$Directory, [string]$Mode) {
    $log = New-ItoNumberedLog (Join-Path $Directory 'build') 'build'
    $log.Writer.Dispose()
    # The full header records the user, the machine and the host command line, and Windows PowerShell 5.1 has no shorter one:
    # there the transcript stays in the user's own temp folder until Stop-ItoBuildLog moves it into the log without them.
    $header = @{}
    $transcript = $log.Path
    if ((Get-Command Start-Transcript).Parameters.ContainsKey('UseMinimalHeader')) { $header.UseMinimalHeader = $true }
    else { $transcript = Join-Path ([IO.Path]::GetTempPath()) "ito_build_$([guid]::NewGuid().ToString('N')).log" }
    try { Start-Transcript -LiteralPath $transcript -Append -Force @header | Out-Null }
    catch { Write-Warn "Build log unavailable: $(Hide-ItoUserName $_.Exception.Message)"; return }
    $script:BuildLogPath = $log.Path
    $script:BuildTranscript = $transcript
    Write-Host "Build log: $($log.Path)"
    Write-Host "Project:   It Takes One"
    Write-Host "Mode:      $Mode"
    Write-Host "Started:   $((Get-Date).ToString('yyyy-MM-dd HH:mm:ss'))"
}

function Stop-ItoBuildLog([int]$ExitCode) {
    if (-not $script:BuildLogPath) { return }
    $path = $script:BuildLogPath
    $script:BuildLogPath = $null
    Write-Host "Finished:  $((Get-Date).ToString('yyyy-MM-dd HH:mm:ss'))"
    Write-Host "Result:    $(if ($ExitCode -eq 0) { 'success' } else { 'failure' }), exit code $ExitCode"
    try { Stop-Transcript | Out-Null } catch { }
    try {
        $text = [IO.File]::ReadAllText($script:BuildTranscript)
        $clean = Hide-ItoTranscript $text
        if ($script:BuildTranscript -ne $path -or $clean -cne $text) { [IO.File]::WriteAllText($path, $clean, (New-Object Text.UTF8Encoding($false))) }
        if ($script:BuildTranscript -ne $path) { [IO.File]::Delete($script:BuildTranscript) }
    } catch { Write-Warn "Build log not completed: $(Hide-ItoUserName $_.Exception.Message)" }
    Write-Host "Build log: $path"
}

# The transcript without a full header (its labels are translated, so it is known by its length) and without account names.
function Hide-ItoTranscript([string]$Text) {
    $full = [regex]::Match($Text, '\A\s*\*{10,}\r?\n(?<body>(?:(?!\*{10,})[^\n]*\n)*)\*{10,}\r?\n')
    if ($full.Success -and ($full.Groups['body'].Value.TrimEnd() -split '\n').Count -gt 3) { $Text = $Text.Substring($full.Length) }
    if ($env:USERDOMAIN -and $env:USERNAME) {
        $Text = $Text -replace ('(?i)(?<!\w)' + [regex]::Escape("$env:USERDOMAIN\$env:USERNAME") + '(?!\w)'), '<user>'
    }
    return Hide-ItoUserName $Text
}

# The Windows user name in a path never reaches a log; tools\session.py hides it the same way.
function Hide-ItoUserName([string]$Text) {
    return $Text -replace '(?i)([\\/]Users[\\/]+)[^\\/:*?"<>|\r\n]+', '$1<user>'
}

# Processes whose executable lives inside the prepared folder; the caller decides what to do, nothing is stopped here.
function Get-ItoRunningGame([string]$Prepared) {
    $prefix = ([IO.Path]::GetFullPath($Prepared)).TrimEnd('\') + '\'
    return @(Get-Process -ErrorAction SilentlyContinue | Where-Object {
        try { $_.Path -and $_.Path.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase) } catch { $false }
    })
}
