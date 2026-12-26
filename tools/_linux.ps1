# The scripts of tools\*.sh from Windows, in the WSL distribution UbuntuBuild. No other distribution is tried, and none is changed, stopped or
# created. Needs _common.ps1.

$script:ItoLinuxDistro = 'UbuntuBuild'

function ConvertTo-ItoWslPath([string]$Path) {
    $full = [IO.Path]::GetFullPath($Path)
    if ($full -notmatch '^([A-Za-z]):\\(.*)$') { throw "only a folder on a local drive can be used from ${script:ItoLinuxDistro}: $full" }
    return "/mnt/$($Matches[1].ToLowerInvariant())/$($Matches[2].Replace('\', '/'))"
}

function Get-ItoLinuxProblem {
    if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) { return 'WSL is not installed: wsl.exe was not found' }
    $names = @((& wsl.exe --list --quiet 2>$null) -replace "`0", '' | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    if ($script:ItoLinuxDistro -notin $names) { return "the WSL distribution $script:ItoLinuxDistro is not installed (docs\LINUX.md)" }
    return ''
}

# The arguments of wsl.exe for a script of tools.
function Get-ItoLinuxScript([string]$Name, [string[]]$Arguments) {
    return @('-d', $script:ItoLinuxDistro, '--exec', '/bin/bash', (ConvertTo-ItoWslPath (Join-Path $script:RepoRoot "tools\$Name"))) + $Arguments
}

# Runs one and shows what it says; returns its exit code.
function Invoke-ItoLinuxScript([string]$Name, [string[]]$Arguments) {
    $problem = Get-ItoLinuxProblem
    if ($problem) { throw $problem }
    $encoding = [Console]::OutputEncoding
    try {
        [Console]::OutputEncoding = New-Object Text.UTF8Encoding($false)
        & wsl.exe @(Get-ItoLinuxScript $Name $Arguments) 2>&1 | ForEach-Object { Write-Host "$_" }
        return $LASTEXITCODE
    } finally { [Console]::OutputEncoding = $encoding }
}
