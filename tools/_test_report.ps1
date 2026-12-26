# What the terminal and summary.txt say about a run. Suite logs and validation.log keep every line; these cut them short.
# Needs _common.ps1, _test_groups.ps1 and _test_runner.ps1.

$script:ItoTextLimit = 200
$script:ItoShownFailures = 15
$script:ItoShownBuildLines = 80

function Limit-ItoText([string]$Text, [int]$Length = $script:ItoTextLimit) {
    $long = $Text.Length -gt 4 * $Length
    if ($long) { $Text = $Text.Substring(0, 4 * $Length) }
    $Text = ($Text -replace '[\x00-\x1F\x7F]+', ' ').Trim()
    if (-not $long -and $Text.Length -le $Length) { return $Text }
    $cut = [Math]::Min($Text.Length, $Length - 3)
    if ($cut -and [char]::IsHighSurrogate($Text[$cut - 1])) { $cut-- }
    return $Text.Substring(0, $cut) + '...'
}

function Get-ItoShortReason([string]$Line) {
    $found = [regex]::Match($Line, '^(.{0,160}?\b(?:not found in|unexpectedly found in))\s.{60}')
    if ($found.Success) { return "$($found.Groups[1].Value) (long value, see the log)" }
    return Limit-ItoText $Line
}

function New-ItoFailure([string]$Test, [string]$Reason, [string[]]$Cases = @()) {
    return [pscustomobject]@{ Test = Hide-ItoUserName (Limit-ItoText $Test); Reason = Hide-ItoUserName (Get-ItoShortReason $Reason)
        Cases = @($Cases | ForEach-Object { Hide-ItoUserName (Limit-ItoText $_) }) }
}

# The C++ tests name a test, print "  FAILED file:line: what [case]" for each failed check and end it with "... FAIL (n ms)".
function Get-ItoCheckFailures([string[]]$Lines) {
    $groups = New-Object System.Collections.Specialized.OrderedDictionary([StringComparer]::Ordinal)
    $test = ''
    $open = $false
    $results = 0
    $checks = 0
    foreach ($line in $Lines) {
        if ($line -cmatch '^  (?:FAILED |FAIL (?=\S+:\d+ ))(.+?)(?: \[([^\[\]]+)\])?$') {
            $reason = $Matches[1]
            $case = $Matches[2]
            $key = "$test`n$reason"
            if (-not $groups.Contains($key)) { $groups.Add($key, [pscustomobject]@{ Test = $test; Reason = $reason; Count = 0; Cases = (New-Object System.Collections.Generic.List[string]) }) }
            $groups[$key].Count++
            if ($case -and -not $groups[$key].Cases.Contains($case)) { $groups[$key].Cases.Add($case) }
            $checks++
        } elseif ($line -cmatch '^\S.* \.\.\. (ok|FAIL) \(\d+ ms\)$') {
            $results++
            if ($Matches[1] -ceq 'FAIL' -and -not $checks) { New-ItoFailure $test 'the test failed without saying which check' }
            $open = $false
        } elseif ($line -match '^\S' -and $line -notmatch '^(Ran \d+ |FAILED|OK|TIMEOUT: |test residue left)') {
            $test = $line
            $open = $true
            $checks = 0
        }
    }
    if ($open -and $results -and -not @($Lines -cmatch '^Ran \d+ ').Count) { New-ItoFailure $test 'the output ends during this test' }
    foreach ($group in $groups.Values) {
        $name = if ($group.Count -gt 1) { "$($group.Test) ($($group.Count) failed checks)" } else { $group.Test }
        New-ItoFailure $name $group.Reason $group.Cases.ToArray()
    }
}

# The compile tools' own verdicts. A run without one comes first; the planted and fixture errors a passing tool expects are
# left out by taking its summary line before single verdicts.
function Get-ItoVerdictLines([string[]]$Lines) {
    foreach ($pattern in '^result( [^:]*)?: (no verdict|STOP)', '^(regression|overlay): .*(FAILED|no verdict)', '^result( [^:]*)?: compile failed') {
        $found = @($Lines -cmatch $pattern | Select-Object -Unique -First 3)
        if ($found.Count) { return $found }
    }
}

# One entry for each FAIL or ERROR block of a unittest output; other output gives its error lines or its last ones.
function Get-ItoFailures([string[]]$Lines) {
    $separated = @($Lines -match '^={60,}$').Count -gt 0
    $found = New-Object System.Collections.Generic.List[object]
    $test = ''
    $reason = ''
    $state = ''
    $previous = ''
    foreach ($line in $Lines) {
        $header = ''
        if ($line -cmatch '^(?:FAIL|ERROR): (.+)$') {
            $name = $Matches[1]
            if (-not $separated -or $previous -match '^={60,}$') { $header = $name }
        }
        if ($state -and ($header -or $line -match '^Ran \d+ tests? in ')) {
            $found.Add((New-ItoFailure $test $(if ($reason) { $reason } else { 'no error line, see the log' })))
            $state = ''
        }
        if ($header) {
            $test = if ($header -match '^(test\w*) \([\w.]+\)(.*)$') { $Matches[1] + $Matches[2] } else { $header }
            $reason = ''
            $state = 'header'
        } elseif ($state -in 'header', 'chain' -and $line -ceq 'Traceback (most recent call last):') { $state = 'trace' }
        elseif (($state -eq 'trace' -and $line -match '^\S') -or ($state -eq 'header' -and $line -match '^[\w.]*(Error|Exception|Interrupt|Exit|Expired)(:|$)')) {
            $reason = $line
            $state = if ($line -match '^[\w.]+:\s*$') { 'message' } else { 'done' }
        } elseif ($state -eq 'message' -and $line.Trim()) {
            $reason = "$reason $line"
            $state = 'done'
        } elseif ($state -eq 'done' -and $line -match '^(During handling of the above exception|The above exception was the direct cause)') { $state = 'chain' }
        $previous = $line
    }
    if ($state) { $found.Add((New-ItoFailure $test $(if ($reason) { $reason } else { 'no error line, see the log' }))) }
    if (-not $separated) { foreach ($failure in @(Get-ItoCheckFailures $Lines)) { $found.Add($failure) } }
    foreach ($line in @($Lines -cmatch '^(TIMEOUT: |test residue left)' | Select-Object -Unique)) { $found.Add((New-ItoFailure '' $line)) }
    if (-not $found.Count) {
        $other = @(Get-ItoVerdictLines $Lines)
        if (-not $other.Count) { $other = @($Lines | Where-Object { $_ -cmatch '^(FAIL|ERROR):|^\s*[\w.]*(Error|Exception):' } | Select-Object -Unique -First 3) }
        # Step headings are never a cause; without an error line only the last line says where the output ended.
        if (-not $other.Count) {
            $other = @($Lines | Where-Object { $_.Trim() -and $_ -notmatch '^== ' } | Select-Object -Last 1 | ForEach-Object { "no error line, the output ends with: $_" })
        }
        foreach ($line in $other) { $found.Add((New-ItoFailure '' $line)) }
    }
    return $found.ToArray()
}

# The same test failing the same way is one group, whatever the version.
function Get-ItoFailureGroups($Suites) {
    $groups = New-Object System.Collections.Specialized.OrderedDictionary([StringComparer]::Ordinal)
    foreach ($suite in $Suites) {
        foreach ($failure in $suite.Failures) {
            $key = $suite.Group, $suite.State, $suite.Code, $failure.Test, ($failure.Reason -replace 'ito_\w+', 'ito_*') -join "`n"
            if (-not $groups.Contains($key)) {
                $groups.Add($key, [pscustomobject]@{ Group = $suite.Group; State = $suite.State; Code = $suite.Code; Test = $failure.Test; Reason = $failure.Reason; Cases = $failure.Cases
                        Suites = (New-Object System.Collections.Generic.List[object]) })
            }
            if (-not $groups[$key].Suites.Contains($suite)) { $groups[$key].Suites.Add($suite) }
        }
    }
    return @($groups.Values)
}

function Get-ItoFailureLines($Suites, [int]$Shown) {
    $groups = @(Get-ItoFailureGroups @($Suites | Where-Object { $_.State -in $script:ItoBadStates }))
    if (-not $groups.Count) { return }
    ''
    'FAILURES'
    foreach ($group in @($groups | Select-Object -First $Shown)) {
        $versions = @($group.Suites | ForEach-Object { $_.Version } | Where-Object { $_ } | Select-Object -Unique)
        ''
        $group.Group
        "  Affected versions: $(if ($versions.Count) { $versions.Count } else { '- (not tied to one version)' })"
        if ($group.Test) { "  Test: $($group.Test)" }
        "  Reason: $($group.Reason)"
        if ($group.Cases.Count) {
            $cases = "  Cases ($($group.Cases.Count)): $($group.Cases -join '; ')"
            if ($Shown -lt [int]::MaxValue) { Limit-ItoText $cases } else { $cases }
        }
        if ($group.State -ne 'FAIL') { "  Status: $($group.State)" }
        "  Exit code: $(if ($null -eq $group.Code) { '-' } else { $group.Code })"
        foreach ($suite in $group.Suites) { "  Log$(if ($suite.Version) { " ($($suite.Version))" }): $($suite.Log)" }
    }
    if ($groups.Count -gt $Shown) {
        ''
        "... $($groups.Count - $Shown) more failure(s), listed in summary.txt"
    }
}

# A suite about several folders says "result of <folder>: <WORD> <detail>" for each of them.
function Get-ItoFolderResults([string[]]$Lines) {
    foreach ($line in $Lines) {
        if ($line -cmatch '^result of (.+?): (INSTALLED|COMPILED|FAILED|NOT SUPPORTED|INCONCLUSIVE)(?: (.+))?$') {
            [pscustomobject]@{ Folder = $Matches[1]; Result = $Matches[2]; Detail = "$($Matches[3])" }
        }
    }
}

function Get-ItoInstallationLines([object[]]$Suites, [string]$Folder) {
    if (-not $Folder) { return }
    foreach ($suite in $Suites) {
        foreach ($result in @($suite.Folders | Where-Object { $_.Folder -eq $Folder })) { "$($suite.Group): $(Limit-ItoText "$($result.Result) $($result.Detail)")" }
    }
}

# What the game's compiler said: a run without a verdict is never told as a failed or a passed compile.
function Get-ItoCompileWord($Suite) {
    if ($Suite.State -eq 'PASS') { return $(if (@($Suite.Folders | Where-Object { $_.Result -eq 'NOT SUPPORTED' }).Count) { 'COMPILED where supported' } else { 'COMPILED' }) }
    if ($Suite.State -in 'PENDING', 'RUNNING') { return $Suite.State }
    if ($Suite.State -in 'BLOCKED', 'NOT RUN', 'SKIPPED') { return 'NOT EXECUTED' }
    if ($Suite.State -ne 'FAIL' -or $Suite.Code -eq 3 -or @($Suite.Failures | Where-Object { $_.Reason -cmatch 'no verdict|STOP' -and $_.Reason -cnotmatch 'FAILED' }).Count) { return 'INCONCLUSIVE' }
    if (@($Suite.Folders).Count -and -not @($Suite.Folders | Where-Object { $_.Result -eq 'FAILED' }).Count) { return 'INCONCLUSIVE' }
    return 'FAILED'
}

function Get-ItoCompileLines([object[]]$Suites) {
    foreach ($suite in @($Suites | Where-Object { $_.Group -in $script:ItoCompileGroups })) { "$(Get-ItoSuiteLabel $suite): $(Get-ItoCompileWord $suite)" }
}

function Get-ItoCompileState([object[]]$Suites, [string]$Version, [bool]$Main) {
    $compile = @($Suites | Where-Object { if ($Main) { $_.Group -eq 'real-compile' } else { $_.Group -eq 'version-compile' -and $_.Version -eq $Version } })
    if (-not $compile.Count) { return 'engine compile: not run (-RealCompile)' }
    $engine = if ($Main) { "this version's own engine" } else { "the main version's engine and bindings; this version's executable was not started" }
    return "engine compile: $(Get-ItoCompileWord $compile[0]), by $engine"
}

function Get-ItoVersionLines($Run, [switch]$Brief) {
    if (-not @($Run.Versions).Count) { return }
    $suites = @($Run.Suites)
    'VERSIONS (headless checks; gameplay is never part of them)'
    foreach ($version in $Run.Versions) {
        $checked = if ($version['SameAs']) { $version.SameAs } else { $version.Name }
        $own = @($suites | Where-Object { $_.Version -eq $checked })
        $result = if (-not $own.Count) { 'no suite of its own' } elseif (Get-ItoCount $own 'PENDING', 'RUNNING') { 'RUNNING' } else { Get-ItoVerdict $own }
        "  $($version.Name): $result ($(Get-ItoCount $own 'PASS') of $($own.Count) suites passed$(if ($version['SameAs']) { ", on $checked" }))"
        if ($Brief) { continue }
        foreach ($line in $version.Info) { "      $line" }
        if ($version['SameAs']) { "      same scripts, bindings and paks as $checked, checked once" }
        if ($version.Contains('Main')) { "      $(Get-ItoCompileState $suites $checked $version.Main)" }
        foreach ($line in @(Get-ItoInstallationLines $suites $version['Folder'])) { "      $line" }
    }
}

# The terminal's report is cut short; both end with where the whole of it is.
function Get-ItoReport($Run, [string]$State, [switch]$Terminal) {
    $suites = @($Run.Suites)
    if ($Terminal) {
        Get-ItoVersionLines $Run -Brief
        ''
    }
    "VALIDATION $State"
    ''
    "Versions: $(@($Run.Versions | Where-Object { -not $_['SameAs'] }).Count)"
    "Installations: $(@($Run.Versions).Count)"
    if (@($Run.Versions).Count -and $Run.Missing.Count) { "Supported versions not in this run: $($Run.Missing -join ', ')" }
    "Test suites: $($suites.Count)"
    "Passed: $(Get-ItoCount $suites 'PASS')"
    "Failed: $(Get-ItoCount $suites 'FAIL')"
    "Crashed: $(Get-ItoCount $suites 'CRASHED')"
    "Timed out: $(Get-ItoCount $suites 'TIMEOUT')"
    "Blocked: $(Get-ItoCount $suites 'BLOCKED')"
    "Cancelled: $(Get-ItoCount $suites 'CANCELLED')"
    "Not run: $(Get-ItoCount $suites 'NOT RUN')"
    "Skipped: $(Get-ItoCount $suites 'SKIPPED')"
    "Tests: $([int]($suites | Measure-Object Ran -Sum).Sum) run, $([int]($suites | Measure-Object Skipped -Sum).Sum) of them skipped (a skipped test proves nothing)"
    $proofs = @($suites | ForEach-Object { $_.Counterproofs } | Where-Object { $_ })
    if ($proofs.Count) { "Counterproofs: $(($proofs | Measure-Object Detected -Sum).Sum) of $(($proofs | Measure-Object Total -Sum).Sum) detected" }
    "Duration: $(Format-ItoTime $Run.Clock.Elapsed.TotalSeconds)"
    if (@($suites | Where-Object { $_.Platform -eq 'Linux' }).Count) {
        ''
        foreach ($platform in 'Windows', 'Linux') {
            $own = @($suites | Where-Object { $_.Platform -eq $platform })
            if (-not $own.Count) { continue }
            "${platform}: $(Get-ItoCount $own 'PASS') passed, $(Get-ItoCount $own $script:ItoBadStates) failed, $(Get-ItoCount $own 'BLOCKED') blocked, $(Get-ItoCount $own 'SKIPPED') skipped, $(Get-ItoCount $own 'NOT RUN') not run, $([int]($own | Measure-Object Ran -Sum).Sum) tests"
        }
    }
    if (@($suites | Where-Object { $_.Group -in $script:ItoProtonGroups }).Count) {
        ''
        Get-ItoEvidenceLines $suites
    }
    if ($Run.Error) { "Runner error: $(Limit-ItoText $Run.Error)" }
    if (-not $Terminal -and @($Run.Versions).Count) {
        ''
        Get-ItoVersionLines $Run
    }
    Get-ItoFailureLines $suites $(if ($Terminal) { $script:ItoShownFailures } else { [int]::MaxValue })
    $compiled = @(Get-ItoCompileLines $suites)
    if ($compiled.Count) {
        ''
        'COMPILATION BY THE GAME''S ENGINE'
        foreach ($line in $compiled) { "  $line" }
    }
    $notRun = @($suites | Where-Object { $_.State -in 'BLOCKED', 'NOT RUN' })
    if ($notRun.Count) {
        ''
        'NOT EXECUTED'
        foreach ($group in @($notRun | Group-Object { "[$($_.State)] $($_.Reason)" })) {
            $names = @($group.Group | ForEach-Object { Get-ItoSuiteLabel $_ }) -join ', '
            "  $(Limit-ItoText $group.Name) - $($group.Count) suite(s)"
            "    $(if ($Terminal) { Limit-ItoText $names } else { $names })"
        }
    }
    $missing = @(Get-ItoMissing @($suites | Where-Object { $_.Skips }))
    if ($missing.Count) {
        ''
        'MISSING (skipped, not verified)'
        foreach ($line in $missing) { "  $(Hide-ItoUserName $(if ($Terminal) { Limit-ItoText $line } else { $line }))" }
    }
    ''
    'Not covered here (manual, in game): gameplay, UI, controller, audio'
    if (-not @($suites | Where-Object { $_.Group -in $script:ItoCompileGroups }).Count) {
        'AngelScript compilation by the engine: not run (.\tools\build.ps1 -CompileOnly or .\tools\test.ps1 -RealCompile)'
    }
    ''
    'SUMMARY'
    Join-Path $Run.Directory 'summary.txt'
    ''
    'FULL LOG'
    Join-Path $Run.Directory 'validation.log'
}

# The terminal gets the start of a build's output, cut short; $Output keeps all of it, also when the build throws.
function Invoke-ItoLoggedBuild([scriptblock]$Build, [System.Collections.Generic.List[string]]$Output) {
    & $Build 6>&1 | Where-Object { $_ -is [Management.Automation.InformationRecord] } | ForEach-Object {
        $Output.Add("$_")
        if ($Output.Count -le $script:ItoShownBuildLines) { Write-Host (Limit-ItoText "$_" 300) }
    }
    if ($Output.Count -gt $script:ItoShownBuildLines) { Write-Host '... the rest of the build output is in the logs of this run' }
}

# An error of the runner itself, outside any suite, kept in a numbered run of its own.
function Write-ItoRunnerError($Record, [string]$Root, [string[]]$Output = @()) {
    $message = Hide-ItoUserName "$($Record.Exception.Message)"
    $short = @('VALIDATION FAILED', '', "Runner error: $(Limit-ItoText $message)")
    $short += @($Output | Where-Object { $_ -match '\berror\b' } | Select-Object -First 5 | ForEach-Object { "  $(Hide-ItoUserName (Limit-ItoText $_))" })
    $paths = @()
    $log = @()
    try {
        $directory = New-ItoRunDirectory $Root
        $log = @('', "Log: $(Join-Path $directory 'validation.log')")
        $paths = @('', 'SUMMARY', (Join-Path $directory 'summary.txt'), '', 'FULL LOG', (Join-Path $directory 'validation.log'))
        $all = @("RUNNER ERROR: $message", (Hide-ItoUserName "$($Record.InvocationInfo.PositionMessage)"), (Hide-ItoUserName "$($Record.ScriptStackTrace)"))
        $all += @($Output | ForEach-Object { Hide-ItoUserName $_ })
        $utf8 = New-Object Text.UTF8Encoding($false)
        [IO.File]::WriteAllLines((Join-Path $directory 'validation.log'), [string[]]$all, $utf8)
        [IO.File]::WriteAllLines((Join-Path $directory 'summary.txt'), [string[]]($short + $paths), $utf8)
    } catch { $paths = @('', "the error could not be written under ${Root}: $(Limit-ItoText $_.Exception.Message)") }
    foreach ($line in $short + $paths + $log) { [Console]::WriteLine($line) }
}
