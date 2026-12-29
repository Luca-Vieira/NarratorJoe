# Builds the player-ready jar: standalone bridge (no Python needed by players) embedded in the mod.
# Needs Python 3.11+ and JDK 25 on the machine that builds. PyInstaller cannot cross-compile, so
# each platform's bridge must be built on that platform (see README for Linux/macOS commands).
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$bridge = Join-Path $root 'bridge'
$python = Join-Path $bridge '.venv-build\Scripts\python.exe'

function Invoke-Step([string]$Name, [scriptblock]$Command) {
    Write-Host "== $Name"
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "$Name failed (exit code $LASTEXITCODE)" }
}

if (-not (Test-Path $python)) {
    Invoke-Step 'Creating build environment' { python -m venv (Join-Path $bridge '.venv-build') }
}
Push-Location $bridge
try {
    Invoke-Step 'Installing build dependencies' { & $python -m pip install --quiet -e '.[bundle]' }
    Invoke-Step 'Building and testing the bridge' { & $python 'packaging\build_bundle.py' }
} finally { Pop-Location }

Push-Location (Join-Path $root 'mod')
try {
    Invoke-Step 'Building the mod' { & '.\gradlew.bat' build --quiet }
} finally { Pop-Location }

$version = (Select-String -Path (Join-Path $root 'mod\gradle.properties') -Pattern '^mod_version=(.+)$').Matches[0].Groups[1].Value.Trim()
Get-ChildItem (Join-Path $root "mod\build\libs\narratorjoe-$version-windows-*.jar") |
    ForEach-Object { Write-Host "Ready: $($_.FullName)" }
