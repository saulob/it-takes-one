# Group sets, selection and results of tools\test.ps1.

# The native Linux launcher and its tools, run in the WSL distribution UbuntuBuild through tools\test-linux.sh; linux-parity compares both systems.
$script:ItoLinuxGroups = @('linux-launcher', 'linux-ui', 'linux-steam-deck', 'linux-bug-report-ui', 'linux-updater-ui', 'linux-updater', 'linux-python-runtime', 'linux-backend',
    'linux-steam-discovery', 'linux-proton', 'linux-game-launch', 'linux-save-isolation', 'linux-install', 'linux-patches', 'linux-faster-start', 'linux-bug-report', 'linux-appimage',
    'linux-parity', 'linux-mutations', 'linux-mutations-native', 'linux-itb-ne4nad')

# A real program of Windows in the game's place, started by the launcher directly and through a real GE-Proton in the real Steam Linux Runtime.
$script:ItoProtonGroups = @('linux-proton-setup', 'proton-probe-windows', 'linux-proton-runtime-60s', 'linux-proton-startup-20s-crash', 'linux-proton-processes', 'linux-proton-isolation',
    'linux-proton-counterproofs-start', 'linux-proton-counterproofs-session')

# The launcher's start with stand-ins for Steam, its container, Proton and the game.
$script:ItoStandInGroups = @('linux-proton', 'linux-game-launch', 'linux-save-isolation', 'linux-install', 'linux-faster-start', 'linux-bug-report')

# They need what no other test makes, a finished AppImage or a downloaded Proton, or read whole games through a slow mount. Only their exact name or set selects them.
$script:ItoNamedGroups = @('linux-appimage-final', 'linux-real-installs') + $script:ItoProtonGroups

$script:ItoToolGroups = $script:ItoLinuxGroups + $script:ItoNamedGroups + @('python-version', 'api-check', 'import-graph', 'check-cache', 'compile-harness', 'crash-report', 'patcher', 'prepare',
    'incremental', 'original-safety', 'progress', 'build-cli', 'session-log', 'log-privacy', 'runner-groups', 'real-compile', 'overlay-compile',
    'launcher', 'title-screen', 'launcher-build', 'launcher-run', 'start-watch', 'launcher-ui', 'launcher-deck', 'launcher-info', 'bug-report-ui', 'bug-report', 'bug-report-privacy', 'bug-report-client', 'bug-report-history', 'bug-report-feedback', 'bug-report-f5', 'bug-report-crash',
    'bug-report-integration', 'bug-report-mutations', 'issue-2-mutations', 'itb-ne4nad-windows', 'itb-ne4nad-mutations', 'worker', 'worker-api', 'worker-admin', 'worker-storage', 'worker-security', 'worker-ps1',
    'updater', 'updater-ui', 'updater-config', 'updater-install', 'updater-package', 'updater-mod', 'release-dist', 'release-metadata',
    'steam-detection', 'game-discovery', 'version-detection', 'installation', 'install-safety', 'mod-management', 'script-cache', 'fast-start', 'start-times', 'engine-prepare', 'multiversion', 'real-installs', 'patch-compatibility', 'title-screen-parity')

# They start the game's executable without a window, so they exist only with -RealCompile.
$script:ItoCompileGroups = @('real-compile', 'overlay-compile', 'version-compile', 'engine-prepare')

# A set names groups; it never repeats a test, because several sets select one list of groups.
$script:ItoGroupSets = [ordered]@{
    'campaign-smoke'      = @{ Title = 'Fast check of the shared rules and one group per chapter, no game needed for most of it'; Groups = @(
            'python-version', 'script-lint', 'patcher', 'runner-groups', 'campaign-matrix', 'companion-rules', 'coop-tasks', 'toolbox-boss', 'coop-tree',
            'coop-playroom-a', 'coop-clockwork', 'coop-snowglobe', 'coop-garden', 'coop-music', 'attic-finale-control') }
    'campaign-regression' = @{ Title = 'Every group about the game itself, all seven chapters; leaves out only the tools'; Except = $script:ItoToolGroups + 'version-compile' }
    'companion-core'      = @{ Title = 'Lease, tasks, authority, positions, recall, movement and switches of the companion'; Groups = @(
            'companion-rules', 'control', 'recall', 'companion-autonomy', 'task-coordination', 'assist-puzzle', 'coop-assist', 'coop-shared', 'coop-tasks',
            'coop-integration', 'transitions', 'c9f582', 'j8e364', 'f6c2a9', 'e9b4d7', 'a8d6f3') }
    'checkpoint-recovery' = @{ Title = 'Deaths, respawns, restarts, checkpoint loads and regroups'; Groups = @(
            'companion-rules', 'transitions', 'softlock', 'coop-tree', 'coop-campaign', 'c9f582', 'j8e364', 'd8f629', 'f8c4a7', 'c7e9b4', 'a6d8f3', 'attic-chase', 'attic-finale-control') }
    'camera-control'      = @{ Title = 'Shared cameras, fullscreen, cutscenes, input routing and who the human controls'; Groups = @(
            'fullscreen', 'garden-camera', 'cutscene-skip', 'control', 'recall', 'menu', 'attic-chase', 'attic-finale-control') }
    'patch-integrity'     = @{ Title = 'Patches, manifest, import graph and the prepared folder, on synthetic installs and read-only checks'; Groups = @(
            'python-version', 'script-lint', 'patcher', 'import-graph', 'prepare', 'incremental', 'original-safety', 'family-patches', 'scripts', 'version-detection') }
    'save-safety'         = @{ Title = 'Saves only read and backed up, private data out of logs, links and updates that cannot damage the original install'; Groups = @(
            'session-log', 'log-privacy', 'puzzle-report', 'bug-report', 'bug-report-privacy', 'prepare', 'incremental', 'original-safety', 'installation', 'install-safety', 'mod-management', 'launcher', 'updater-install') }
    'versions'            = @{ Title = 'Every game version at hand (-Game): identification, patches, APIs, chapters, title screen and saves'; Groups = @(
            'version-detection', 'multiversion', 'real-installs', 'patch-compatibility', 'api-compatibility', 'campaign-parity', 'title-screen-parity') }
    'launcher-all'        = @{ Title = 'The Windows launcher: pages, opening and closing, start of the game, bug report, Steam and version detection, installation, safety, Play and its package'; Groups = @(
            'launcher', 'title-screen', 'launcher-build', 'launcher-run', 'start-watch', 'launcher-ui', 'launcher-deck', 'launcher-info', 'bug-report-ui', 'bug-report', 'bug-report-privacy', 'bug-report-client', 'bug-report-history', 'bug-report-feedback', 'bug-report-f5', 'bug-report-crash',
            'steam-detection', 'game-discovery', 'version-detection', 'multiversion', 'real-installs', 'installation', 'install-safety', 'mod-management', 'script-cache', 'fast-start', 'start-times') }
    'bug-report-all'      = @{ Title = 'The whole bug report system: page, privacy, sending, My reports, F5 and crash reports, the service, its dashboard and tools\worker.ps1'; Groups = @(
            'bug-report-ui', 'bug-report', 'bug-report-privacy', 'bug-report-client', 'bug-report-history', 'bug-report-feedback', 'bug-report-f5', 'bug-report-crash',
            'bug-report-integration', 'bug-report-mutations', 'worker', 'worker-api', 'worker-admin', 'worker-storage', 'worker-security', 'worker-ps1', 'puzzle-report', 'log-privacy') }
    'updater-all'         = @{ Title = 'The update of the launcher: its configuration, installation and recovery, what is kept, its banner, its package and the mod after it'; Groups = @(
            'updater', 'updater-ui', 'updater-config', 'updater-install', 'updater-package', 'updater-mod') }
    'itb-ne4nad'          = @{ Title = 'Report ITB-NE4NAD, the installation that failed on Linux and Steam Deck: its tests and counterproofs on Windows and on a case-sensitive file system in UbuntuBuild'; Groups = @(
            'itb-ne4nad-windows', 'itb-ne4nad-mutations', 'linux-itb-ne4nad') }
    'linux-all'           = @{ Title = 'The native Linux launcher: pages, controller, its own Python, Steam, Proton, start, saves, installation, prepared scripts, update, reports, package and parity; needs UbuntuBuild'; Groups = $script:ItoLinuxGroups }
    'linux-proton-real'   = @{ Title = 'The launcher''s start through a real GE-Proton in the real Steam Linux Runtime, with a program of Windows in the game''s place: 60 seconds, errors after 20 seconds, processes, paths, saves, the environment of an AppImage and 22 counter-proofs; needs UbuntuBuild'; Groups = $script:ItoProtonGroups }
    'release-all'         = @{ Title = 'Everything a release needs but the game''s own compiler; refuses to start without a folder of every supported version'; Except = $script:ItoCompileGroups + $script:ItoNamedGroups; EveryVersion = $true }
    'release-compile'     = @{ Title = 'Everything the game''s own compiler says, every supported version; needs -RealCompile'; Groups = $script:ItoCompileGroups; EveryVersion = $true }
}

# The groups that prove the correction of one issue, by its number on GitHub; only those of PerVersion repeat for each game folder. Build
# compiles the test programs first, as -BuildLauncherTests does.
$script:ItoIssues = @{
    1 = @{ Title = 'Linux and Steam Deck: the native launcher, Proton, the AppImage and the same results as on Windows'; Groups = @(
            'python-version', 'launcher', 'launcher-build', 'launcher-run', 'start-watch', 'launcher-ui', 'launcher-deck', 'launcher-info', 'bug-report-ui', 'bug-report', 'bug-report-privacy', 'bug-report-client',
            'updater', 'updater-ui', 'updater-config', 'updater-install', 'updater-package', 'updater-mod', 'steam-detection', 'game-discovery', 'version-detection', 'installation', 'install-safety',
            'mod-management', 'script-cache', 'fast-start', 'start-times', 'session-log', 'log-privacy', 'multiversion', 'runner-groups', 'itb-ne4nad-windows', 'itb-ne4nad-mutations') + $script:ItoLinuxGroups; PerVersion = @(); Build = $true }
    2 = @{ Title = 'Vacuum platform and hose, bug report facts and Capture Bug Report in the menu'; Groups = @(
            'issue-2', 'issue-2-mutations', 'report-toast', 'piston-hold', 'control', 'companion-autonomy', 'menu', 'debug-hud', 'puzzle-report', 'bug-report-f5', 'launcher-info',
            'script-lint', 'import-graph', 'patch-compatibility', 'api-compatibility'); PerVersion = @('api-compatibility') }
}

# powershell -File hands over 2,5 as one text.
function Get-ItoIssueNumbers([string[]]$Issue) {
    $numbers = @(foreach ($part in @(Split-ItoFilter $Issue)) {
            if ($part -notmatch '^[1-9]\d{0,5}$') { throw "-Issue takes issue numbers separated by commas, not '$part'" }
            $number = [int]$part
            if (-not $script:ItoIssues.ContainsKey($number)) { throw "issue $number has no tests of its own; known: $(@($script:ItoIssues.Keys | Sort-Object) -join ', ')" }
            $number
        })
    return @($numbers | Sort-Object -Unique)
}

function Split-ItoFilter([string[]]$Filter) { return @($Filter -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ }) }

# The supported versions that no folder of the run has, and the folders whose version the mod does not fit.
function Get-ItoVersionGaps([object[]]$Versions, [object[]]$Profiles) {
    $present = @($Versions | Where-Object { $_['Compatible'] } | ForEach-Object { $_['Profile'] })
    return [pscustomobject]@{ Missing = @($Profiles | Where-Object { $_.id -notin $present } | ForEach-Object { $_.label })
        Refused = @($Versions | Where-Object { -not $_['Compatible'] } | ForEach-Object { "$($_.Folder): $(@($_.Info)[-1])" }) }
}

function Get-ItoSetGroups([string]$Name, [string[]]$Known) {
    $set = $script:ItoGroupSets[$Name]
    if ($set.ContainsKey('Except')) { return @($Known | Where-Object { $_ -notin $set.Except }) }
    $missing = @($set.Groups | Where-Object { $_ -notin $Known })
    if ($missing.Count) { throw "set $Name names unknown groups: $($missing -join ', ')" }
    return $set.Groups
}

# Names of the selected groups in the order of the runner, each once; a pattern that selects nothing is an error, not an omission.
# A set needs its exact name: a wildcard like patch* keeps selecting groups only.
function Select-ItoGroups([string[]]$Known, [string[]]$Filter) {
    $patterns = @(Split-ItoFilter $Filter)
    if (-not $patterns.Count) { return [pscustomobject]@{ Names = $Known; Unmatched = @() } }
    $chosen = @{}
    $unmatched = @()
    foreach ($pattern in $patterns) {
        $names = @($Known | Where-Object { $_ -like $pattern })
        if ($script:ItoGroupSets.Contains($pattern)) { $names += Get-ItoSetGroups $pattern $Known }
        if (-not $names.Count) { $unmatched += $pattern }
        foreach ($name in $names) { $chosen[$name] = $true }
    }
    return [pscustomobject]@{ Names = @($Known | Where-Object { $chosen[$_] }); Unmatched = $unmatched }
}

# Folders with the same scripts, bindings and paks are one version: its checks run on the first of them and count for the others.
function Join-ItoVersions([object[]]$Versions) {
    $checked = @{}
    foreach ($version in $Versions) {
        $content = $version['Content']
        $version.SameAs = if ($content) { $checked[$content] }
        if ($content -and -not $version.SameAs) { $checked[$content] = $version }
    }
    $names = @{}
    foreach ($version in @($Versions | Where-Object { -not $_.SameAs }) + @($Versions | Where-Object { $_.SameAs })) {
        $name = $version.Name
        $names[$name] = 1 + [int]$names[$name]
        if ($names[$name] -gt 1) { $version.Name = "$name #$($names[$name])" }
    }
    foreach ($version in $Versions) { $version.SameAs = if ($version.SameAs) { $version.SameAs.Name } else { '' } }
    return $Versions
}

# With several game folders a group about the game itself runs once for each; a tool group runs once and sees them all.
function Expand-ItoGames([object[]]$Steps, [string[]]$Games, [string[]]$Once = $script:ItoToolGroups) {
    foreach ($step in $Steps) {
        if (-not $Games.Count) { $step; continue }
        $folders = @(if ($Games.Count -eq 1 -or $step.Name -in $Once) { $Games[0] } else { $Games })
        $number = 0
        foreach ($folder in $folders) {
            $number++
            $name = if ($folders.Count -gt 1) { "$($step.Name)@$number" } else { $step.Name }
            @{ Name = $name; Title = $(if ($folders.Count -gt 1) { "$folder - $($step.Title)" } else { $step.Title }); Run = $step.Run; Game = $folder }
        }
    }
}

# What a run proved about each way of starting the game. The groups of the real Proton are the only evidence for it, and nothing here can speak for
# what needs a Steam account, the game or a Steam Deck.
function Get-ItoEvidenceLines([object[]]$Suites) {
    $real = @($script:ItoProtonGroups | Where-Object { $_ -like 'linux-*' -and $_ -ne 'linux-proton-setup' })
    $kinds = [ordered]@{
        'Windows native'          = @($Suites | Where-Object { $_.Platform -eq 'Windows' })
        'Linux native'            = @($Suites | Where-Object { $_.Platform -eq 'Linux' -and $_.Group -notin $script:ItoProtonGroups + $script:ItoStandInGroups })
        'Proton, stand-in'        = @($Suites | Where-Object { $_.Group -in $script:ItoStandInGroups })
        'GE-Proton, real'         = @($Suites | Where-Object { $_.Group -in $real })
        'Steam Linux Runtime, real' = @($Suites | Where-Object { $_.Group -in $real })
    }
    foreach ($kind in $kinds.Keys) {
        $own = $kinds[$kind]
        $bad = @($own | Where-Object { $_.State -ne 'PASS' })
        $word = if (-not $own.Count) { 'not in this run' } elseif ($bad.Count) { "$($own.Count - $bad.Count) of $($own.Count) suites passed; $(@($bad | ForEach-Object { "$($_.Group) $($_.State)" }) -join ', ')" } else { "passed, $($own.Count) suite(s)" }
        '{0,-27}{1}' -f "${kind}:", $word
    }
    '{0,-27}{1}' -f 'Official Proton, real:', 'not executed, Valve hands it out through Steam only'
    '{0,-27}{1}' -f 'Steam client, real:', 'not executed'
    '{0,-27}{1}' -f 'Steam Deck hardware:', 'not executed'
}

# One group's output: Status is pass, fail or skip (nothing in it ran). Skips are counted apart and keep their reasons.
function Get-ItoGroupResult([string[]]$Lines, [int]$Code) {
    $text = $Lines -join "`n"
    $ran = if ($text -match '(?m)^Ran (\d+) tests?') { [int]$Matches[1] } else { $null }
    $skips = @([regex]::Matches($text, "(?m)^(.+?) \.\.\. skipped (['""])(.*)\2\s*$") | ForEach-Object {
            [pscustomobject]@{ Test = $_.Groups[1].Value; Reason = $_.Groups[3].Value } })
    $skipped = if ($text -match '(?m)^(?:OK|FAILED|NO TESTS RAN) \(.*?skipped=(\d+)') { [int]$Matches[1] } else { 0 }
    $status = 'pass'
    if ($Code -ne 0 -or -not $text.Trim()) { $status = 'fail' }
    elseif ($null -ne $ran -and ($ran -eq 0 -or $ran -le $skipped) -and $text -notmatch '(?m)\.\.\. ok$') { $status = if ($skipped) { 'skip' } else { 'fail' } }
    return [pscustomobject]@{ Status = $status; Ran = $ran; Skipped = $skipped; Skips = $skips }
}

# The tests that break a correction on purpose say how many of the breaks were noticed.
function Get-ItoCounterproofs([string[]]$Lines) {
    foreach ($line in $Lines) {
        if ($line -cmatch '^counterproofs: (\d+) of (\d+) detected$') { return [pscustomobject]@{ Detected = [int]$Matches[1]; Total = [int]$Matches[2] } }
    }
}

# One line per reason: what was missing, how many tests it kept from running and in which groups.
function Get-ItoMissing([object[]]$Results) {
    $reasons = [ordered]@{}
    foreach ($result in $Results) {
        foreach ($skip in $result.Skips) {
            if (-not $reasons.Contains($skip.Reason)) { $reasons[$skip.Reason] = @() }
            $reasons[$skip.Reason] += $result.Name
        }
    }
    foreach ($reason in $reasons.Keys) { "$reason ($($reasons[$reason].Count) skipped in $(@($reasons[$reason] | Select-Object -Unique) -join ', '))" }
}

# 0 passed, 1 a suite failed, 3 nothing failed but something required did not run or nothing was verified.
function Get-ItoTestExitCode([object[]]$Results) {
    if (@($Results | Where-Object { $_.Status -in 'fail', 'timeout', 'crashed', 'cancelled' }).Count) { return 1 }
    if (@($Results | Where-Object { $_.Status -in 'blocked', 'not run' }).Count) { return 3 }
    if (-not @($Results | Where-Object { $_.Status -eq 'pass' }).Count) { return 3 }
    return 0
}
