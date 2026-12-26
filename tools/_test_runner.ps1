# Runs test suites as child processes, up to -Jobs at a time, each with its own temp folder, log and time limit, in one
# numbered validation run. Adapted from the validation runner of dragons-crown-pro-pc. Needs _common.ps1, _progress.ps1,
# _test_groups.ps1, _test_history.ps1 and _test_report.ps1. Works in Windows PowerShell 5.1 and PowerShell 7.

$script:ItoStates = 'PASS', 'FAIL', 'SKIPPED', 'BLOCKED', 'TIMEOUT', 'CRASHED', 'NOT RUN', 'CANCELLED'
$script:ItoBadStates = 'FAIL', 'TIMEOUT', 'CRASHED', 'CANCELLED'

# A job object ends a suite's whole process tree, also the grandchildren it left behind, and Windows closes it (killing
# them) when the runner itself is ended.
function Initialize-ItoJobType {
    if ('ItoJobObject' -as [type]) { return }
    Add-Type -TypeDefinition @'
using System;
using System.ComponentModel;
using System.Runtime.InteropServices;
public static class ItoJobObject {
    [DllImport("kernel32.dll", SetLastError = true)] static extern IntPtr CreateJobObjectW(IntPtr security, IntPtr name);
    [DllImport("kernel32.dll", SetLastError = true)] static extern bool SetInformationJobObject(IntPtr job, int kind, IntPtr data, int size);
    [DllImport("kernel32.dll", SetLastError = true)] static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
    [DllImport("kernel32.dll")] public static extern bool TerminateJobObject(IntPtr job, int code);
    [DllImport("kernel32.dll")] public static extern bool CloseHandle(IntPtr handle);
    public static IntPtr Attach(IntPtr process) {
        IntPtr job = CreateJobObjectW(IntPtr.Zero, IntPtr.Zero);
        if (job == IntPtr.Zero) throw new Win32Exception();
        int size = IntPtr.Size == 8 ? 144 : 112;
        IntPtr limits = Marshal.AllocHGlobal(size);
        try {
            for (int i = 0; i < size; i++) Marshal.WriteByte(limits, i, 0);
            Marshal.WriteInt32(limits, 16, 0x2000);
            if (!SetInformationJobObject(job, 9, limits, size) || !AssignProcessToJobObject(job, process)) {
                int error = Marshal.GetLastWin32Error();
                CloseHandle(job);
                throw new Win32Exception(error);
            }
        } finally { Marshal.FreeHGlobal(limits); }
        return job;
    }
}
'@
}

function ConvertTo-ItoArgumentString([string[]]$Arguments) {
    ($Arguments | ForEach-Object { if ($_ -match '[\s"]' -or $_ -eq '') { '"' + ($_ -replace '(\\*)"', '$1$1\"' -replace '(\\+)$', '$1$1') + '"' } else { $_ } }) -join ' '
}

function New-ItoSuite([string]$Name, [string]$Group, [string]$Version, [string]$Stage, $Command, [hashtable]$Environment = @{},
    [string]$WorkingDirectory = '', [int]$TimeoutSeconds = 900, [bool]$Alone = $false, [bool]$Gate = $false) {
    return [pscustomobject]@{
        Name = $Name; Group = $Group; Version = $Version; Stage = $Stage; Platform = $(if ($Group -like 'linux-*') { 'Linux' } else { 'Windows' }); Command = $Command; Environment = $Environment
        WorkingDirectory = $WorkingDirectory; TimeoutSeconds = $TimeoutSeconds; Alone = $Alone; Gate = $Gate
        State = 'PENDING'; Seconds = 0.0; Code = $null; Reason = ''; Failures = @(); Log = ''; Ran = 0; Skipped = 0; Skips = @()
        Estimate = $null; Folders = @(); Counterproofs = $null
    }
}

function New-ItoRunDirectory([string]$Root) {
    New-Item -ItemType Directory -Force -Path $Root | Out-Null
    $last = 0
    foreach ($directory in @(Get-ChildItem -LiteralPath $Root -Directory -Filter 'run_*')) {
        if ($directory.Name -match '^run_(\d+)$') { $last = [Math]::Max($last, [int]$Matches[1]) }
    }
    for ($number = $last + 1; $number -lt $last + 1000; $number++) {
        $path = Join-Path $Root ('run_{0:D3}' -f $number)
        try {
            New-Item -ItemType Directory -Path $path -ErrorAction Stop | Out-Null
            return $path
        } catch { if (-not (Test-Path -LiteralPath $path)) { throw } }
    }
    throw "no free run folder under $Root"
}

function Open-ItoRunLog([string]$Path) {
    $stream = New-Object IO.FileStream($Path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::ReadWrite)
    $writer = New-Object IO.StreamWriter($stream, (New-Object Text.UTF8Encoding($false)))
    $writer.AutoFlush = $true
    return $writer
}

function Format-ItoTime([double]$Seconds) {
    $span = [TimeSpan]::FromSeconds([Math]::Floor([Math]::Max(0, $Seconds)))
    if ($span.TotalHours -ge 1) { return '{0}:{1:00}:{2:00}' -f [int][Math]::Floor($span.TotalHours), $span.Minutes, $span.Seconds }
    return '{0:00}:{1:00}' -f $span.Minutes, $span.Seconds
}

function Get-ItoSuiteLabel($Suite) { if ($Suite.Version) { "$($Suite.Group) [$($Suite.Version)]" } else { $Suite.Group } }

function Add-ItoRunLine($Run, $Job, [string]$Line) {
    $Line = Hide-ItoUserName ($Line -replace "$([char]27)\[[0-9;?]*[A-Za-z]", '')
    $Job.Writer.WriteLine($Line)
    $Run.Log.WriteLine("[$($Job.Suite.Name)] $Line")
}

function Start-ItoSuite($Run, $Suite) {
    $file = ($Suite.Name -replace '[^A-Za-z0-9._-]+', '_')
    if ($Suite.Version) { $file += '_' + ($Suite.Version -replace '[^A-Za-z0-9._-]+', '_').Trim('_') }
    $Suite.Log = Join-Path $Run.Directory "suites\$file.log"
    $job = @{ Suite = $Suite; Writer = (Open-ItoRunLog $Suite.Log); Lines = (New-Object System.Collections.Generic.List[string])
              Clock = [Diagnostics.Stopwatch]::StartNew(); Process = $null; Handle = [IntPtr]::Zero; Temp = ''; TimedOut = $false; ExitedAt = $null
              Readers = @(); Pending = @($null, $null); Step = $null; Activity = '' }
    $command = $Suite.Command
    if ($command.Blocked) {
        Add-ItoRunLine $Run $job "BLOCKED: $($command.Blocked)"
        Complete-ItoSuite $Run $job 'BLOCKED' $command.Blocked
        return $null
    }
    try {
        $job.Temp = New-ItoTestDirectory ($Suite.Name.ToLowerInvariant() -replace '[^a-z0-9]', '_')
        $info = New-Object Diagnostics.ProcessStartInfo
        $info.FileName = $command.File
        $info.Arguments = ConvertTo-ItoArgumentString $command.Arguments
        $info.UseShellExecute = $false
        $info.CreateNoWindow = $true
        $info.RedirectStandardInput = $true
        $info.RedirectStandardOutput = $true
        $info.RedirectStandardError = $true
        $info.StandardOutputEncoding = New-Object Text.UTF8Encoding($false)
        $info.StandardErrorEncoding = New-Object Text.UTF8Encoding($false)
        if ($Suite.WorkingDirectory) { $info.WorkingDirectory = $Suite.WorkingDirectory }
        foreach ($name in $Suite.Environment.Keys) { $info.EnvironmentVariables[$name] = [string]$Suite.Environment[$name] }
        $info.EnvironmentVariables['TMP'] = $job.Temp
        $info.EnvironmentVariables['TEMP'] = $job.Temp
        $info.EnvironmentVariables['ITO_TEST_STEPS'] = '1'
        if ($command.PathPrefix) { $info.EnvironmentVariables['PATH'] = "$($command.PathPrefix);$env:PATH" }
        Add-ItoRunLine $Run $job "> $($command.File) $($info.Arguments)"
        foreach ($name in @($Suite.Environment.Keys | Sort-Object)) { Add-ItoRunLine $Run $job "  $name=$($Suite.Environment[$name])" }
        Add-ItoRunLine $Run $job "  time limit $($Suite.TimeoutSeconds) s"
        $job.Process = [Diagnostics.Process]::Start($info)
        $Run.Running.Add($job)
        $job.Handle = [ItoJobObject]::Attach($job.Process.Handle)
        $job.Process.StandardInput.Close()
        $job.Readers = @($job.Process.StandardOutput, $job.Process.StandardError)
        $job.Pending = @($job.Readers[0].ReadLineAsync(), $job.Readers[1].ReadLineAsync())
        $Suite.State = 'RUNNING'
    } catch {
        Add-ItoRunLine $Run $job "ERROR: could not start: $($_.Exception.Message)"
        Stop-ItoSuiteProcess $job
        [void]$Run.Running.Remove($job)
        Complete-ItoSuite $Run $job 'BLOCKED' "could not start: $($_.Exception.Message)"
        return $null
    }
    return $job
}

function Stop-ItoSuiteProcess($Job) {
    if ($Job.Handle -ne [IntPtr]::Zero) { [void][ItoJobObject]::TerminateJobObject($Job.Handle, 1) }
    if ($Job.Process) {
        try {
            if (-not $Job.Process.HasExited) { $Job.Process.Kill() }
            [void]$Job.Process.WaitForExit(10000)
        } catch { Write-Verbose "stop: $($_.Exception.Message)" }
    }
}

function Read-ItoSuiteOutput($Run, $Job) {
    foreach ($slot in 0, 1) {
        for ($count = 0; $count -lt 500 -and $Job.Pending[$slot] -and $Job.Pending[$slot].IsCompleted; $count++) {
            $line = $Job.Pending[$slot].Result
            if ($null -eq $line) { $Job.Pending[$slot] = $null; break }
            $Job.Pending[$slot] = $Job.Readers[$slot].ReadLineAsync()
            # What a long test is at belongs to the panel only.
            if ($line -cmatch '^(.*?)@@ito-now (.*)$') {
                $line = $Matches[1]
                $Job.Activity = Hide-ItoUserName $Matches[2]
                if (-not $line.Trim()) { continue }
                $Job.Lines.Add($line)
                Add-ItoRunLine $Run $Job $line
                continue
            }
            $Job.Lines.Add($line)
            Add-ItoRunLine $Run $Job $line
            Set-ItoActivity $Job $line
        }
    }
}

# What the panel says a suite is doing: the step it announced and the last line it printed.
function Set-ItoActivity($Job, [string]$Line) {
    if ($Line -cmatch '^@@ito-step done=(\d+) total=([1-9]\d*) label=(.*)$') {
        $Job.Step = @{ Done = [int]$Matches[1]; Total = [int]$Matches[2]; Label = $Matches[3] }
        $Job.Activity = ''
    } elseif ($Line.Trim()) { $Job.Activity = Hide-ItoUserName ($Line.Trim() -replace ' \([\w.]+\)', '') }
}

# How far a running suite is: its time against earlier runs, kept inside the step it says it is in. Never complete while it runs.
function Get-ItoSuiteFraction($Job) {
    $fraction = if ($Job.Suite.Estimate) { $Job.Clock.Elapsed.TotalSeconds / $Job.Suite.Estimate } else { 0.0 }
    if ($Job.Step) { $fraction = [Math]::Max($Job.Step.Done / $Job.Step.Total, [Math]::Min($fraction, ($Job.Step.Done + 1) / $Job.Step.Total)) }
    return [Math]::Min($fraction, 0.99)
}

# Suites weigh what they took before; one that never ran weighs as a typical one.
function Get-ItoRunPercent($Run) {
    $known = @($Run.Suites | Where-Object { $_.Estimate })
    $typical = if ($known.Count) { ($known | ForEach-Object { $_.Estimate } | Measure-Object -Average).Average } else { 1.0 }
    $total = 0.0
    $done = 0.0
    foreach ($suite in $Run.Suites) {
        $weight = if ($suite.Estimate) { $suite.Estimate } else { $typical }
        $total += $weight
        if ($suite.State -in $script:ItoStates) { $done += $weight }
    }
    foreach ($job in $Run.Running.ToArray()) { $done += (Get-ItoSuiteFraction $job) * $(if ($job.Suite.Estimate) { $job.Suite.Estimate } else { $typical }) }
    if ($total -le 0) { return 0 }
    return [int][Math]::Floor([Math]::Min(100.0, 100.0 * $done / $total))
}

# False once the suite has ended and its output was read.
function Step-ItoSuite($Run, $Job) {
    Read-ItoSuiteOutput $Run $Job
    if ($Job.Process.HasExited) {
        if (-not ($Job.Pending[0] -or $Job.Pending[1])) { return $false }
        if ($null -eq $Job.ExitedAt) { $Job.ExitedAt = $Job.Clock.Elapsed.TotalSeconds }
        # A child it left behind holds the pipes open.
        if ($Job.Clock.Elapsed.TotalSeconds - $Job.ExitedAt -ge 5) { [void][ItoJobObject]::TerminateJobObject($Job.Handle, 1) }
        return $Job.Clock.Elapsed.TotalSeconds - $Job.ExitedAt -lt 10
    }
    if ($Job.Clock.Elapsed.TotalSeconds -ge $Job.Suite.TimeoutSeconds) {
        $Job.TimedOut = $true
        Stop-ItoSuiteProcess $Job
        Read-ItoSuiteOutput $Run $Job
        return $false
    }
    return $true
}

function Resolve-ItoSuite($Run, $Job) {
    $suite = $Job.Suite
    $lines = @($Job.Lines)
    $code = $null
    if ($Job.TimedOut) {
        $state = 'TIMEOUT'
        $reason = "no result within $($suite.TimeoutSeconds) s; the suite and its processes were stopped"
        Add-ItoRunLine $Run $Job "TIMEOUT: $reason"
        $lines += "TIMEOUT: $reason"
    } else {
        $Job.Process.WaitForExit()
        $code = $Job.Process.ExitCode
        $unsigned = [uint32]($code -band 0xFFFFFFFFL)
        $result = Get-ItoGroupResult $lines $code
        $suite.Ran = [int]$result.Ran
        $suite.Skipped = [int]$result.Skipped
        $suite.Skips = @($result.Skips)
        $suite.Folders = @(Get-ItoFolderResults $lines)
        $suite.Counterproofs = Get-ItoCounterproofs $lines
        $reason = "exit code $code"
        if ($unsigned -ge [uint32]3221225472 -or $unsigned -eq [uint32]2147483651) { $state = 'CRASHED'; $reason = 'exit code 0x{0:X8}' -f $unsigned }
        elseif ($result.Status -eq 'fail') { $state = 'FAIL' }
        elseif ($result.Status -eq 'skip') { $state = 'SKIPPED'; $reason = @($suite.Skips | ForEach-Object Reason | Select-Object -Unique) -join '; ' }
        else { $state = 'PASS' }
        $blocked = @($lines | Where-Object { $_ -cmatch '^BLOCKED: ' } | Select-Object -First 1)
        if ($code -eq 3 -and $blocked.Count) { $state = 'BLOCKED'; $reason = $blocked[0].Substring(9) }
    }
    # Also ends anything the suite left running, so its temp folder is at rest.
    [void][ItoJobObject]::TerminateJobObject($Job.Handle, 1)
    $suite.Code = $code
    Complete-ItoSuite $Run $Job $state $reason $lines
}

# The suite's temp folder is removed only when empty: what a test leaves behind is reported, never deleted.
function Remove-ItoSuiteTemp($Run, $Job) {
    if (-not $Job.Temp) { return '' }
    try {
        $residue = @(Get-ChildItem -LiteralPath $Job.Temp -Force | ForEach-Object FullName)
        if ($residue.Count) { return "test residue left in $($Job.Temp): $($residue.Count) item(s)" }
        Remove-ItoTestDirectory $Job.Temp
    } catch { return "temp folder not removed: $($_.Exception.Message)" }
    return ''
}

function Complete-ItoSuite($Run, $Job, [string]$State, [string]$Reason = '', [string[]]$Lines = @()) {
    $suite = $Job.Suite
    $suite.Seconds = [Math]::Round($Job.Clock.Elapsed.TotalSeconds, 2)
    $residue = Remove-ItoSuiteTemp $Run $Job
    if ($residue) {
        Add-ItoRunLine $Run $Job $residue
        $Lines += $residue
        if ($State -in 'PASS', 'SKIPPED') { $State = 'FAIL'; $Reason = $residue }
    }
    $suite.State = $State
    $suite.Reason = Hide-ItoUserName $Reason
    if ($State -in $script:ItoBadStates) { $suite.Failures = @(Get-ItoFailures $Lines) }
    Add-ItoRunLine $Run $Job "$State after $($suite.Seconds) s$(if ($Reason) { ", $Reason" })"
    $Job.Writer.Dispose()
    if ($Job.Handle -ne [IntPtr]::Zero) { [void][ItoJobObject]::CloseHandle($Job.Handle); $Job.Handle = [IntPtr]::Zero }
    if ($Job.Process) { $Job.Process.Dispose() }
    if ($State -eq 'PASS') { Save-ItoSample $Run.HistoryPath (Get-ItoHistoryKey $Run.Jobs $suite.Group $suite.Version) $suite.Seconds }
    Write-ItoFinishedSuite $Run $suite $Lines
    Write-ItoSummaryFiles $Run 'RUNNING'
}

# Seconds left when each of $Jobs lanes takes the next suite as it frees up; $null while too few suites have a history.
function Get-ItoEta($Run) {
    $pending = @($Run.Suites | Where-Object { $_.State -eq 'PENDING' })
    $running = $Run.Running.ToArray()
    $left = @($pending) + @($running | ForEach-Object { $_.Suite })
    if (-not $left.Count) { return 0.0 }
    $known = @($left | Where-Object { $null -ne $_.Estimate })
    if ($known.Count -lt 0.75 * $left.Count -or -not $known.Count) { return $null }
    $typical = ($known | ForEach-Object { $_.Estimate } | Measure-Object -Average).Average
    $lanes = New-Object double[] $Run.Jobs
    $index = 0
    foreach ($job in $running) {
        $expected = if ($null -ne $job.Suite.Estimate) { $job.Suite.Estimate } else { $typical }
        $lanes[$index++] = [Math]::Max($expected - $job.Clock.Elapsed.TotalSeconds, 0.15 * $expected)
    }
    $serial = 0.0
    foreach ($suite in $pending) {
        $expected = if ($null -ne $suite.Estimate) { $suite.Estimate } else { $typical }
        if ($Run.Jobs -gt 1 -and ($suite.Alone -or $suite.Gate)) { $serial += $expected; continue }
        $free = 0
        for ($lane = 1; $lane -lt $lanes.Count; $lane++) { if ($lanes[$lane] -lt $lanes[$free]) { $free = $lane } }
        $lanes[$free] += $expected
    }
    return ($lanes | Measure-Object -Maximum).Maximum + $serial
}

function Get-ItoCount($Suites, [string[]]$States) { return @($Suites | Where-Object { $_.State -in $States }).Count }

function Get-ItoDoneCount($Run) { return Get-ItoCount $Run.Suites $script:ItoStates }

function Get-ItoProgressLines($Run) {
    $total = @($Run.Suites).Count
    $done = Get-ItoDoneCount $Run
    $running = $Run.Running.ToArray()
    $eta = Get-ItoEta $Run
    $counts = 'Passed: {0} | Failed: {1} | Skipped: {2}' -f (Get-ItoCount $Run.Suites 'PASS'), (Get-ItoCount $Run.Suites 'FAIL', 'TIMEOUT', 'CRASHED'), (Get-ItoCount $Run.Suites 'SKIPPED')
    $blocked = Get-ItoCount $Run.Suites 'BLOCKED'
    if ($blocked) { $counts += " | Blocked: $blocked" }
    $counts += " | Not run: $($total - $done)"
    $percent = Get-ItoRunPercent $Run
    $doing = @(foreach ($job in $running) {
            $parts = @(if ($job.Step) { "step $($job.Step.Done + 1)/$($job.Step.Total) $($job.Step.Label)" }) + @($job.Activity | Where-Object { $_ })
            if ($parts.Count) { "Now: $($job.Suite.Name): $($parts -join ' | ')" }
        })
    return @(
        '{0} {1}%' -f (Format-ProgressBar $percent 100 40), $percent
        "Platform: $(@($running | ForEach-Object { $_.Suite.Platform } | Sort-Object -Unique) -join ', ') | Stage: $(@($running | ForEach-Object { $_.Suite.Stage } | Select-Object -Unique) -join ', ')"
        "Running: $(@($running | ForEach-Object { '{0} ({1})' -f $_.Suite.Name, (Format-ItoTime $_.Clock.Elapsed.TotalSeconds) }) -join ', ')"
        "Version: $(@($running | ForEach-Object { $_.Suite.Version } | Where-Object { $_ } | Select-Object -Unique) -join ', ')"
        "Completed: $done/$total"
        $counts
        "Elapsed: $(Format-ItoTime $Run.Clock.Elapsed.TotalSeconds)"
        "ETA: $(if ($null -eq $eta) { 'Calculating' } else { Format-ItoTime $eta })") + $doing
}

function Clear-ItoPanel($Run) {
    if (-not $Run.Drawn) { return }
    [Console]::Out.Write("$([char]27)[$($Run.Drawn)A`r$([char]27)[0J")
    $Run.Drawn = 0
}

# An interactive terminal redraws one panel in place; other outputs get a line per finished suite and one a minute.
function Write-ItoProgress($Run, [switch]$Force) {
    $now = $Run.Clock.Elapsed.TotalSeconds
    if ($Run.Interactive) {
        if (-not $Force -and $now - $Run.LastDraw -lt 0.5) { return }
        $width = Get-ConsoleWidth
        $escape = [char]27
        $text = if ($Run.Drawn) { "$escape[$($Run.Drawn)A`r" } else { '' }
        $lines = @(Get-ItoProgressLines $Run)
        foreach ($line in $lines) {
            if ($line.Length -gt $width) { $line = $line.Substring(0, $width - 3) + '...' }
            $text += "$escape[2K$line`n"
        }
        [Console]::Out.Write("$text$escape[0J")
        $Run.Drawn = $lines.Count
    } elseif ($now - $Run.LastDraw -ge 60 -and $Run.Running.ToArray().Count) {
        $lines = @(Get-ItoProgressLines $Run)
        [Console]::WriteLine("   $(@($lines[0], $lines[2], $lines[4], $lines[6], $lines[7]) + @($lines | Select-Object -Skip 8) -join ' | ')")
    } else { return }
    $Run.LastDraw = $now
}

function Write-ItoFinishedSuite($Run, $Suite, [string[]]$Lines) {
    $bad = $Suite.State -in $script:ItoBadStates -or $Suite.State -eq 'BLOCKED'
    if ($Run.Interactive -and -not $bad -and -not $Run.Detail) { return }
    Clear-ItoPanel $Run
    if ($Run.Detail) { foreach ($line in $Lines) { [Console]::WriteLine("    $(Hide-ItoUserName $line)") } }
    [Console]::WriteLine(('[{0}/{1}] {2,-9} {3} ({4}){5}' -f (Get-ItoDoneCount $Run), @($Run.Suites).Count, $Suite.State, (Get-ItoSuiteLabel $Suite),
            (Format-ItoTime $Suite.Seconds), $(if ($bad) { " - $(Limit-ItoText $Suite.Reason)" })))
}

function Get-ItoVerdict($Suites) {
    if (Get-ItoCount $Suites 'CANCELLED') { return 'CANCELLED' }
    if (Get-ItoCount $Suites $script:ItoBadStates) { return 'FAILED' }
    if ((Get-ItoCount $Suites 'BLOCKED', 'NOT RUN') -or -not (Get-ItoCount $Suites 'PASS')) { return 'INCOMPLETE' }
    return 'PASSED'
}

function Write-ItoSummaryFiles($Run, [string]$State) {
    $utf8 = New-Object Text.UTF8Encoding($false)
    $report = @(Get-ItoReport $Run $State)
    if ($State -ne 'RUNNING') { $report += @('', 'DURATIONS') + @($Run.Suites | Sort-Object Seconds -Descending | ForEach-Object { '  {0,8}  {1,-9} {2}' -f (Format-ItoTime $_.Seconds), $_.State, (Get-ItoSuiteLabel $_) }) }
    [IO.File]::WriteAllLines((Join-Path $Run.Directory 'summary.txt'), [string[]]$report, $utf8)
    $json = [ordered]@{
        result = $State; command = $Run.Command; jobs = $Run.Jobs; started = $Run.Started
        seconds = [Math]::Round($Run.Clock.Elapsed.TotalSeconds, 1); error = $Run.Error
        versions = @($Run.Versions | ForEach-Object { [ordered]@{ name = $_.Name; info = @($_.Info); results = @(Get-ItoInstallationLines $Run.Suites $_['Folder']) } })
        missingVersions = @($Run.Missing); compilation = @(Get-ItoCompileLines $Run.Suites)
        suites = @($Run.Suites | ForEach-Object {
            [ordered]@{ name = $_.Name; group = $_.Group; platform = $_.Platform; version = $_.Version; status = $_.State; exitCode = $_.Code; seconds = $_.Seconds
                        tests = $_.Ran; skipped = $_.Skipped; reason = $_.Reason; log = $_.Log
                        failures = @($_.Failures | ForEach-Object { [ordered]@{ test = $_.Test; reason = $_.Reason; cases = @($_.Cases) } }) } })
    }
    [IO.File]::WriteAllText((Join-Path $Run.Directory 'summary.json'), (ConvertTo-Json $json -Depth 6), $utf8)
}

function Add-ItoRunError($Run, $Record) {
    $message = Hide-ItoUserName "$($Record.Exception.Message)"
    $Run.Error = @($Run.Error, $message | Where-Object { $_ }) -join '; '
    try {
        $Run.Log.WriteLine("RUNNER ERROR: $message")
        $Run.Log.WriteLine((Hide-ItoUserName "$($Record.ScriptStackTrace)"))
    } catch { [Console]::WriteLine("RUNNER ERROR, not logged: $(Limit-ItoText $message)") }
}

# Ends what is still running, also from the finally block after Ctrl+C, and writes the final or partial result.
function Complete-ItoRun($Run) {
    foreach ($job in $Run.Running.ToArray()) {
        try {
            Stop-ItoSuiteProcess $job
            try { Read-ItoSuiteOutput $Run $job } catch { Write-Verbose "output: $($_.Exception.Message)" }
            [void]$Run.Running.Remove($job)
            Complete-ItoSuite $Run $job 'CANCELLED' $(if ($Run.Error) { 'the runner failed' } else { 'the run was stopped before the suite ended' }) @($job.Lines)
        } catch { Add-ItoRunError $Run $_ }
    }
    $stopped = @($Run.Suites | Where-Object { $_.State -eq 'PENDING' })
    foreach ($suite in $stopped) { $suite.State = 'NOT RUN'; $suite.Reason = 'the run was stopped first' }
    $state = if ($Run.Error) { 'FAILED' } elseif ($stopped.Count) { 'CANCELLED' } else { Get-ItoVerdict $Run.Suites }
    $shown = @()
    try {
        Clear-ItoPanel $Run
        Write-ItoSummaryFiles $Run $state
        foreach ($line in Get-ItoReport $Run $state) { $Run.Log.WriteLine($line) }
        $shown = @(Get-ItoReport $Run $state -Terminal)
    } catch {
        Add-ItoRunError $Run $_
        $state = 'FAILED'
        $shown = @('VALIDATION FAILED', '', "Runner error: $(Limit-ItoText $Run.Error)", '', 'FULL LOG', (Join-Path $Run.Directory 'validation.log'))
    }
    $Run.Log.Dispose()
    [Console]::WriteLine('')
    foreach ($line in $shown) { [Console]::WriteLine($line) }
    $Run.State = $state
    $Run.ExitCode = if ($Run.Error) { 1 } else { Get-ItoTestExitCode @($Run.Suites | ForEach-Object { [pscustomobject]@{ Status = $(if ($_.State -eq 'SKIPPED') { 'skip' } else { $_.State }) } }) }
}

# $Versions: @{ Name; Info } of each game folder. Returns the run with State and ExitCode (0 passed, 1 failed or
# cancelled, 3 incomplete).
function Invoke-ItoTestRun([object[]]$Suites, [string]$Root, [int]$Jobs = 1, [object[]]$Versions = @(), [string]$Command = '',
    [string]$Title = 'Validation', [bool]$Interactive = $false, [bool]$Detail = $false, [string[]]$Missing = @()) {
    Initialize-ItoJobType
    $directory = New-ItoRunDirectory $Root
    New-Item -ItemType Directory -Path (Join-Path $directory 'suites') | Out-Null
    $run = [pscustomobject]@{
        Suites = @($Suites); Jobs = $Jobs; Versions = @($Versions); Missing = @($Missing); Command = (Hide-ItoUserName $Command); Directory = $directory
        HistoryPath = (Join-Path $Root 'timings.json'); Started = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')
        Running = (New-Object System.Collections.Generic.List[object]); Clock = [Diagnostics.Stopwatch]::StartNew()
        Interactive = ($Interactive -and -not $Detail); Detail = $Detail; Drawn = 0; LastDraw = 0.0; Error = ''
        State = 'RUNNING'; ExitCode = 1; Log = (Open-ItoRunLog (Join-Path $directory 'validation.log'))
    }
    try {
        $history = Read-ItoHistory $run.HistoryPath
        foreach ($suite in $run.Suites) {
            $suite.Estimate = Get-ItoEstimate $history $Jobs $suite.Group $suite.Version
            if ($null -ne $suite.Estimate) { $suite.TimeoutSeconds = [int][Math]::Max($suite.TimeoutSeconds, [Math]::Min(3600, 4 * $suite.Estimate)) }
        }
        $run.Log.WriteLine("$Title started $($run.Started)")
        $run.Log.WriteLine("Command: $($run.Command)")
        $run.Log.WriteLine("Jobs: $Jobs | suites: $(@($run.Suites).Count) | PowerShell $($PSVersionTable.PSVersion)")
        foreach ($version in $run.Versions) { $run.Log.WriteLine("Version $($version.Name): $(@($version.Info) -join ' | ')") }
        [Console]::WriteLine("$Title - logs: $directory")
        Write-ItoSummaryFiles $run 'RUNNING'

        $order = @($run.Suites)
        if ($Jobs -gt 1) {
            # Longest first keeps the lanes busy; suites that must run alone go last.
            $pool = @($order | Where-Object { -not $_.Gate -and -not $_.Alone })
            $position = 0
            $sorted = @($pool | ForEach-Object { [pscustomobject]@{ Suite = $_; Position = $position++; Length = $(if ($null -eq $_.Estimate) { [double]::MaxValue } else { $_.Estimate }) } } |
                    Sort-Object @{ Expression = 'Length'; Descending = $true }, @{ Expression = 'Position'; Descending = $false } | ForEach-Object { $_.Suite })
            $order = @($order | Where-Object { $_.Gate }) + $sorted + @($order | Where-Object { $_.Alone -and -not $_.Gate })
        }
        $queue = New-Object System.Collections.Generic.Queue[object]
        foreach ($suite in $order) { $queue.Enqueue($suite) }
        $blocked = ''
        while ($queue.Count -or $run.Running.Count) {
            while ($queue.Count -and $run.Running.Count -lt $Jobs) {
                $next = $queue.Peek()
                $exclusive = $next.Alone -or $next.Gate -or @($run.Running.ToArray() | Where-Object { $_.Suite.Alone -or $_.Suite.Gate }).Count
                if ($exclusive -and $run.Running.Count) { break }
                $suite = $queue.Dequeue()
                if ($blocked) { $suite.Command = [pscustomobject]@{ Blocked = $blocked } }
                $null = Start-ItoSuite $run $suite
                if ($suite.Gate -and $suite.State -eq 'BLOCKED') { $blocked = "$($suite.Name) did not pass" }
            }
            foreach ($job in $run.Running.ToArray()) {
                if (Step-ItoSuite $run $job) { continue }
                Resolve-ItoSuite $run $job
                [void]$run.Running.Remove($job)
                if ($job.Suite.Gate -and $job.Suite.State -ne 'PASS') { $blocked = "$($job.Suite.Name) did not pass" }
            }
            Write-ItoProgress $run
            if ($run.Running.Count) { Start-Sleep -Milliseconds 50 }
        }
    } catch {
        Add-ItoRunError $run $_
    } finally {
        Complete-ItoRun $run
    }
    return $run
}
