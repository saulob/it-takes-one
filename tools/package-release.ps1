<#
.SYNOPSIS
  Prepares a release in dist\: the Windows x64 zip and the Linux x86_64 AppImage, each with its .sha256. Local only: nothing is
  published or opened.
.DESCRIPTION
  The version is MOD_VERSION in tools\common.py. The zip is built here and checked by tools\package_release.py; the AppImage is
  built by tools\package-linux.sh in the WSL distribution UbuntuBuild. Both run even if the first fails, and the release counts
  as prepared only when every package asked for matches its .sha256. The packages of other versions are left as they are.
.PARAMETER Jobs
  Compiler processes, 4 by default; the Linux build takes at most 4.
.PARAMETER Platform
  all (default), windows or linux.
.PARAMETER Check
  Checks an existing zip and its .sha256 beside it. Nothing is built.
.EXAMPLE
  .\tools\package-release.ps1 -Jobs 4
.EXAMPLE
  .\tools\package-release.ps1 -Platform windows
.EXAMPLE
  .\tools\package-release.ps1 -Check dist\ItTakesOne-v0.2.0-windows-x64.zip
#>
[CmdletBinding()]
param([ValidateRange(1, 32)][int]$Jobs = 4, [ValidateSet('all', 'windows', 'linux')][string]$Platform = 'all', [string]$Check = '')

. (Join-Path $PSScriptRoot '_common.ps1')
. (Join-Path $PSScriptRoot '_launcher_build.ps1')
. (Join-Path $PSScriptRoot '_linux.ps1')
trap { Write-Host "error: $(Hide-ItoUserName $_.Exception.Message)" -ForegroundColor Red; exit 1 }

$python = Get-ItoPython
$tool = Join-Path $script:RepoRoot 'tools\package_release.py'
$version = Get-ItoModVersion
$dist = Join-Path $script:RepoRoot 'dist'
$staging = Join-Path $script:RepoRoot 'build\release'

function Invoke-PackageTool([string[]]$Arguments) {
    & $python -I -B $tool @Arguments | ForEach-Object { Write-Host (Hide-ItoUserName "$_") }
    if ($LASTEXITCODE -ne 0) { throw 'the archive is not a valid release' }
}

function Test-Checksum([string]$Artifact) {
    if (-not (Test-Path -LiteralPath $Artifact -PathType Leaf)) { throw "missing: $(Split-Path -Leaf $Artifact)" }
    if (-not (Test-Path -LiteralPath "$Artifact.sha256" -PathType Leaf)) { throw "missing: $(Split-Path -Leaf $Artifact).sha256" }
    $expected = "$((Get-FileHash -LiteralPath $Artifact -Algorithm SHA256).Hash.ToLowerInvariant())  $(Split-Path -Leaf $Artifact)"
    if ((Get-Content -LiteralPath "$Artifact.sha256" -TotalCount 1) -cne $expected) { throw "$(Split-Path -Leaf $Artifact) does not match its .sha256" }
}

if ($Check) {
    $archive = (Resolve-Path -LiteralPath $Check -ErrorAction Stop).ProviderPath
    Test-Checksum $archive
    Invoke-PackageTool @('check', $archive)
    Write-Host "Release archive checked: $(Hide-ItoUserName $archive)" -ForegroundColor Green
    exit 0
}

$packages = [ordered]@{
    windows = @{ File = "ItTakesOne-v$version-windows-x64.zip"; Build = {
            # The program and the list in this folder are the ones of the archive; an installation is never used as its source.
            $folder = Join-Path $staging 'folder'
            Build-ItoLauncher $folder $Jobs
            Write-Step 'Making the archive'
            Invoke-PackageTool @('build', '--folder', $folder, '--out', $dist)
        }
    }
    linux   = @{ File = "ItTakesOne-v$version-x86_64.AppImage"; Build = {
            $code = Invoke-ItoLinuxScript 'package-linux.sh' @('--jobs', "$([Math]::Min($Jobs, 4))")
            if ($code) { throw "tools/package-linux.sh failed (exit code $code)" }
        }
    }
}

$problems = [ordered]@{}
foreach ($name in @($packages.Keys | Where-Object { $Platform -in 'all', $_ })) {
    $artifact = Join-Path $dist $packages[$name].File
    Write-Step "$($packages[$name].File)"
    # An earlier build of this version must not pass for the result of this one.
    Remove-Item -LiteralPath $artifact, "$artifact.sha256" -ErrorAction SilentlyContinue
    try {
        & $packages[$name].Build | Out-Host
        Test-Checksum $artifact
        $problems[$name] = ''
    } catch {
        $problems[$name] = Hide-ItoUserName $_.Exception.Message
        Remove-Item -LiteralPath $artifact, "$artifact.sha256" -ErrorAction SilentlyContinue
    }
}

Write-Host ''
foreach ($name in $problems.Keys) {
    if ($problems[$name]) { Write-Host "$($packages[$name].File): FAILED - $($problems[$name])" -ForegroundColor Red }
    else { Write-Host "$($packages[$name].File): OK" -ForegroundColor Green }
}
if (@($problems.Values | Where-Object { $_ }).Count) { Write-Host 'RELEASE NOT PREPARED' -ForegroundColor Red; exit 1 }
Write-Host "RELEASE PREPARED in $(Hide-ItoUserName $dist) (nothing was published)" -ForegroundColor Green
exit 0
