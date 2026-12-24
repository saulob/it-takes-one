# Progress bar for build.ps1, fed by the @@ito-progress lines of tools\progress.py. Works in Windows PowerShell 5.1 and 7.
# The bar goes to the console only (never the transcript); the log gets one plain line per finished stage.

$script:ItoProgressPrefix = '@@ito-progress '
$script:ItoBarWidth = 24
$script:ItoRedrawSeconds = 0.05

function Format-Count([double]$Value) { ([long][Math]::Max(0, [Math]::Floor($Value))).ToString('N0', [cultureinfo]::InvariantCulture) }

function Get-ProgressPercent([long]$Done, [long]$Total) {
    if ($Total -le 0) { return 0 }
    return [int][Math]::Floor([Math]::Max(0, [Math]::Min($Done, $Total)) * 100.0 / $Total)
}

# ITO_PROGRESS_ANIMATE=1 or 0 forces the choice.
function Test-InteractiveConsole {
    switch ($env:ITO_PROGRESS_ANIMATE) { '1' { return $true } '0' { return $false } }
    if ($Host.Name -in 'Windows PowerShell ISE Host', 'ServerRemoteHost') { return $false }
    try { if ([Console]::IsOutputRedirected) { return $false } } catch { return $false }
    try { return $Host.UI.RawUI.WindowSize.Width -gt 0 } catch { return $false }
}

function Get-ConsoleWidth {
    try { $width = $Host.UI.RawUI.WindowSize.Width; if ($width -gt 20) { return $width - 1 } } catch { $null = $_ }
    return 100
}

function Format-ProgressBar([long]$Done, [long]$Total, [int]$Width = $script:ItoBarWidth) {
    $filled = if ($Total -gt 0) { [int][Math]::Floor([Math]::Max(0, [Math]::Min($Done, $Total)) * $Width / $Total) } else { 0 }
    return '[' + ('#' * $filled) + ('-' * ($Width - $filled)) + ']'
}

function Format-ProgressLine($State, [int]$Width) {
    if ($null -ne $State.Total) {
        $text = '  {0} {1,3}%  {2} / {3}  {4}' -f (Format-ProgressBar $State.Done $State.Total), (Get-ProgressPercent $State.Done $State.Total),
            (Format-Count $State.Done), (Format-Count $State.Total), $State.Label
    } else {
        $text = '  [{0}] {1} files  {2}' -f '|/-\'[[int]($State.Done % 4)], (Format-Count $State.Done), $State.Label
    }
    if ($Width -gt 0 -and $text.Length -gt $Width) { $text = $text.Substring(0, $Width - 3) + '...' }
    return $text
}

function New-ItoProgress([bool]$Interactive, [scriptblock]$Console, [scriptblock]$Log) {
    [pscustomobject]@{ Interactive = $Interactive; Console = $Console; Log = $Log; Clock = [Diagnostics.Stopwatch]::StartNew()
                       Label = ''; Total = $null; Done = 0L; Open = $false; Dirty = $false; LastDraw = -1.0; StageStart = 0.0 }
}

function Clear-ItoProgressLine($P) {
    if (-not $P.Dirty) { return }
    & $P.Console ("`r" + (' ' * (Get-ConsoleWidth)) + "`r")
    $P.Dirty = $false
}

function Write-ItoProgressLine($P, [bool]$Force) {
    $now = $P.Clock.Elapsed.TotalSeconds
    if (-not $Force -and ($now - $P.LastDraw) -lt $script:ItoRedrawSeconds) { return }
    $P.LastDraw = $now
    $width = Get-ConsoleWidth
    & $P.Console ("`r" + (Format-ProgressLine $P ($width)).PadRight($width))
    $P.Dirty = $true
}

function Format-StageSummary($P) {
    $seconds = ($P.Clock.Elapsed.TotalSeconds - $P.StageStart).ToString('0.0', [cultureinfo]::InvariantCulture)
    $count = if ($null -ne $P.Total) { '{0} / {1}' -f (Format-Count $P.Done), (Format-Count $P.Total) } else { (Format-Count $P.Done) + ' files' }
    return '    {0}: {1} in {2}s' -f $P.Label, $count, $seconds
}

# True when the line was a progress event and has been consumed.
function Receive-ItoProgress($P, [string]$Line) {
    if (-not $Line.StartsWith($script:ItoProgressPrefix)) { return $false }
    if ($Line -match '^@@ito-progress stage total=(\d+|-) label=(.*)$') {
        $P.Label = $Matches[2]
        $P.Total = if ($Matches[1] -eq '-') { $null } else { [long]$Matches[1] }
        $P.Done = 0L
        $P.Open = $true
        $P.StageStart = $P.Clock.Elapsed.TotalSeconds
        if ($P.Interactive) { Write-ItoProgressLine $P $true }
        else { & $P.Log ('    {0}{1}' -f $P.Label, $(if ($null -ne $P.Total) { ' (' + (Format-Count $P.Total) + $(if ($P.Total -eq 1) { ' item)' } else { ' items)' }) } else { '' })) }
    } elseif ($Line -match '^@@ito-progress tick done=(\d+)$') {
        $P.Done = [long]$Matches[1]
        if ($P.Interactive -and $P.Open) { Write-ItoProgressLine $P $false }
    } elseif ($Line -match '^@@ito-progress end done=(\d+)$') {
        if (-not $P.Open) { return $true }
        $P.Done = [long]$Matches[1]
        $P.Open = $false
        Clear-ItoProgressLine $P
        & $P.Log (Format-StageSummary $P)
    }
    return $true
}
