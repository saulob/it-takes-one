<#
.SYNOPSIS
  Builds the launcher and makes the archive of a release: build\release\ItTakesOne-v<version>-windows-x64.zip and its .sha256.
.DESCRIPTION
  The version is MOD_VERSION in tools\common.py. The archive holds only what app\files.txt names: it_takes_one.exe, trg-updater.exe,
  app\ and runtime\, and is then checked by tools\package_release.py. Nothing is published and nothing is opened. Both files
  belong to the release v<version> on GitHub, with these names.
.PARAMETER Jobs
  Compiler processes, 4 by default.
.PARAMETER Check
  Checks an existing archive and its .sha256 beside it. Nothing is built.
.EXAMPLE
  .\tools\package-release.ps1
.EXAMPLE
  .\tools\package-release.ps1 -Check build\release\ItTakesOne-v0.1.0-windows-x64.zip
#>
[CmdletBinding()]
param([ValidateRange(1, 32)][int]$Jobs = 4, [string]$Check = '')

. (Join-Path $PSScriptRoot '_common.ps1')
. (Join-Path $PSScriptRoot '_launcher_build.ps1')
trap { Write-Host "error: $(Hide-ItoUserName $_.Exception.Message)" -ForegroundColor Red; exit 1 }

$python = Get-ItoPython
$tool = Join-Path $script:RepoRoot 'tools\package_release.py'
$version = Get-ItoModVersion
$release = Join-Path $script:RepoRoot 'build\release'
$archive = Join-Path $release "ItTakesOne-v$version-windows-x64.zip"

if ($Check) {
    $archive = (Resolve-Path -LiteralPath $Check -ErrorAction Stop).ProviderPath
    $expected = @((Get-Content -LiteralPath "$archive.sha256" -ErrorAction Stop) -split '\s+')[0]
    if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $expected) { throw 'the archive does not match its .sha256' }
    & $python -I -B $tool check $archive | ForEach-Object { Write-Host (Hide-ItoUserName "$_") }
} else {
    # The program and the list in this folder are the ones of the archive; an installation is never used as its source.
    $staging = Join-Path $release 'folder'
    Build-ItoLauncher $staging $Jobs
    Write-Step 'Making the archive'
    & $python -I -B $tool build --folder $staging --out $release | ForEach-Object { Write-Host (Hide-ItoUserName "$_") }
}
if ($LASTEXITCODE -ne 0) { throw 'the archive is not a valid release' }

Write-Host "Release archive checked: $(Hide-ItoUserName $archive)" -ForegroundColor Green
exit 0
