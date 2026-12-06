$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

# Surum tek kaynaktan: version_manager.py icindeki APP_VERSION
$vm = Get-Content (Join-Path $root 'src\sentinelguard\updates\version_manager.py') -Raw
if ($vm -notmatch '(?m)^APP_VERSION\s*=\s*"([^"]+)"') { throw 'APP_VERSION version_manager.py icinde bulunamadi.' }
$version = $Matches[1]
Write-Host "Surum: $version"

$python = Join-Path $root '.venv\Scripts\python.exe'
$iscc = Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe'
if (-not (Test-Path $python)) { throw "Python bulunamadi: $python" }
if (-not (Test-Path $iscc)) { throw "ISCC bulunamadi: $iscc" }

& $python -m PyInstaller SentinelGuard.spec --noconfirm --clean
if ($LASTEXITCODE -ne 0) { throw "PyInstaller basarisiz (cikis kodu $LASTEXITCODE)." }

& $iscc "/DMyAppVersion=$version" (Join-Path $root 'installer\SentinelGuard.iss')
if ($LASTEXITCODE -ne 0) { throw "ISCC basarisiz (cikis kodu $LASTEXITCODE)." }

Write-Host "Tamam: release\SentinelGuard-v$version-Setup.exe"
