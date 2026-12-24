<#
.SYNOPSIS
  Prepares or updates the It Takes One game folder without starting the game; the same as build.ps1 -Prepare.
.EXAMPLE
  .\tools\prepare.ps1 -Character cody -Scope 0
#>
[CmdletBinding()]
param(
    [string]$Game,
    [string]$Out,
    [ValidateSet('none', 'may', 'cody')][string]$Character,
    [ValidateSet(0, 1, 2)][int]$Solo = -1,
    [ValidateSet(0, 1)][int]$Scope = -1,
    [ValidateSet(0, 1)][int]$CutsceneSkip = -1,
    [int]$Follow = -1,
    [switch]$CopyAll
)

$forward = @{ Prepare = $true }
foreach ($pair in $PSBoundParameters.GetEnumerator()) { $forward[$(if ($pair.Key -eq 'Out') { 'Prepared' } else { $pair.Key })] = $pair.Value }
& (Join-Path $PSScriptRoot 'build.ps1') @forward
exit $LASTEXITCODE
