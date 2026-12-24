# Suite durations of earlier runs, for the ETA and the time limits. Only passing runs are remembered.

$script:ItoHistorySamples = 8

function Read-ItoHistory([string]$Path) {
    $history = @{}
    try {
        if (Test-Path -LiteralPath $Path -PathType Leaf) {
            $json = [IO.File]::ReadAllText($Path) | ConvertFrom-Json
            foreach ($property in $json.PSObject.Properties) { $history[$property.Name] = @($property.Value | ForEach-Object { [double]$_ }) }
        }
    } catch { $history = @{} }
    return $history
}

function Get-ItoHistoryKey([int]$Jobs, [string]$Group, [string]$Version) {
    return '{0}|{1}|{2}' -f $(if ($Jobs -gt 1) { 'parallel' } else { 'sequential' }), $Group, $Version
}

# Median of the same suite and version, in the same mode when there is one. $null when it never ran: no guess is made up.
function Get-ItoEstimate([hashtable]$History, [int]$Jobs, [string]$Group, [string]$Version) {
    $own = Get-ItoHistoryKey $Jobs $Group $Version
    $samples = @()
    if ($History.ContainsKey($own)) { $samples = @($History[$own]) }
    else { foreach ($key in @($History.Keys)) { if ($key.EndsWith("|$Group|$Version")) { $samples += @($History[$key]) } } }
    if (-not $samples.Count) { return $null }
    $sorted = @($samples | Sort-Object)
    $middle = [int][Math]::Floor($sorted.Count / 2)
    if ($sorted.Count % 2) { return [double]$sorted[$middle] }
    return ([double]$sorted[$middle - 1] + [double]$sorted[$middle]) / 2
}

# Merged with what the file holds now, then replaced whole, so another run's samples survive.
function Save-ItoSample([string]$Path, [string]$Key, [double]$Seconds) {
    $partial = "$Path.$PID.tmp"
    try {
        $history = Read-ItoHistory $Path
        $samples = @(if ($history.ContainsKey($Key)) { $history[$Key] }) + [Math]::Round($Seconds, 2)
        $history[$Key] = @($samples | Select-Object -Last $script:ItoHistorySamples)
        $body = [ordered]@{}
        foreach ($name in @($history.Keys | Sort-Object)) { $body[$name] = @($history[$name]) }
        [IO.File]::WriteAllText($partial, ($body | ConvertTo-Json -Depth 4), (New-Object Text.UTF8Encoding($false)))
        if (Test-Path -LiteralPath $Path) { [IO.File]::Replace($partial, $Path, [NullString]::Value) } else { [IO.File]::Move($partial, $Path) }
    } catch {
        Write-Verbose "duration history not saved: $($_.Exception.Message)"
    } finally {
        if (Test-Path -LiteralPath $partial) { Remove-Item -LiteralPath $partial -Force -ErrorAction SilentlyContinue }
    }
}
