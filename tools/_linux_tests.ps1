# The Linux suites of tools\test.ps1: one host in the WSL distribution UbuntuBuild (tools\test-linux.sh) builds and prepares, and each suite asks it
# for its command. Adapted from tools\_linux_tests.ps1 of alienation-pc. Needs _common.ps1 and _test_runner.ps1.

. (Join-Path $PSScriptRoot '_linux.ps1')

$script:ItoLinuxHost = $null
$script:ItoLinuxProblem = 'the Linux host was not started'
$script:ItoLinuxFolder = ''

function Get-ItoLinuxArguments([string[]]$Words) {
    return Get-ItoLinuxScript 'test-linux.sh' $Words
}

function New-ItoLinuxStart([string[]]$Words) {
    $info = New-Object Diagnostics.ProcessStartInfo 'wsl.exe'
    $info.Arguments = ConvertTo-ItoArgumentString (Get-ItoLinuxArguments $Words)
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardInput = $true
    $info.RedirectStandardOutput = $true
    $info.StandardOutputEncoding = New-Object Text.UTF8Encoding($false)
    return $info
}

# Waits until the host serves or says why it cannot. Its output goes through $Say, line by line.
function Start-ItoLinuxHost([bool]$Compile, [int]$Jobs, [scriptblock]$Say, [int]$Seconds = 900) {
    $script:ItoLinuxProblem = Get-ItoLinuxProblem
    if ($script:ItoLinuxProblem) { return }
    $process = [Diagnostics.Process]::Start((New-ItoLinuxStart @('host', $(if ($Compile) { 'build' } else { 'current' }), "$Jobs")))
    $script:ItoLinuxHost = $process
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $script:ItoLinuxProblem = 'the Linux host ended before it was ready'
    while ($true) {
        $line = $process.StandardOutput.ReadLineAsync()
        while (-not $line.Wait(200)) {
            if ($clock.Elapsed.TotalSeconds -lt $Seconds) { continue }
            $script:ItoLinuxProblem = "the Linux host was not ready within $Seconds s"
            Stop-ItoLinuxHost
            return
        }
        if ($null -eq $line.Result) { break }
        if ($line.Result -match '^@@ito-linux ready (/\S+)$') { $script:ItoLinuxFolder = $Matches[1]; $script:ItoLinuxProblem = ''; return }
        if ($line.Result -match '^@@ito-linux blocked (.+)$') { $script:ItoLinuxProblem = $Matches[1] } else { & $Say $line.Result }
    }
    Stop-ItoLinuxHost
}

# The host ends its own programs when its input closes; only the wsl.exe started here is ever ended by force.
function Stop-ItoLinuxHost {
    $process = $script:ItoLinuxHost
    $script:ItoLinuxHost = $null
    if (-not $process) { return }
    try {
        $process.StandardInput.Close()
        if (-not $process.WaitForExit(30000)) { $process.Kill() }
    } catch { Write-Verbose "Linux host: $($_.Exception.Message)" } finally { $process.Dispose() }
}

# The command of one suite: what comes after its name in tools\test-linux.sh.
function Get-ItoLinuxWords([string]$Suite, [int]$Seconds, [string[]]$Words) {
    return Get-ItoLinuxArguments (@('run', $script:ItoLinuxFolder, $Suite, "$Seconds") + $Words)
}
