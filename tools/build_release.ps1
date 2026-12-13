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

# USB Shield kurulumu ana kurulumun icine gomulur (PyInstaller --clean build\ klasorunu sildigi icin ondan sonra).
& $iscc "/DMyAppVersion=$version" (Join-Path $root 'installer\UsbShield.iss')
if ($LASTEXITCODE -ne 0) { throw "ISCC (UsbShield) basarisiz (cikis kodu $LASTEXITCODE)." }

& $iscc "/DMyAppVersion=$version" (Join-Path $root 'installer\SentinelGuard.iss')
if ($LASTEXITCODE -ne 0) { throw "ISCC basarisiz (cikis kodu $LASTEXITCODE)." }

$setup = Join-Path $root "release\SentinelGuard-v$version-Setup.exe"
$keyPath = Join-Path $env:USERPROFILE '.sentinelguard-signing\update_ed25519.key'
if (-not (Test-Path $keyPath)) { throw "Imzalama anahtari yok: $keyPath. Yedekten geri yukleyin (docs/RELEASE-SIGNING.md); keygen ile yeni anahtar uretmek eski istemcileri bozar." }
& $python (Join-Path $root 'tools\sign_release.py') sign $setup --version "v$version"
if ($LASTEXITCODE -ne 0) { throw "Imzalama basarisiz (cikis kodu $LASTEXITCODE)." }

Write-Host "Release'e hem Setup.exe hem Setup.exe.sig yukleyin."
Write-Host "Tamam: release\SentinelGuard-v$version-Setup.exe"
