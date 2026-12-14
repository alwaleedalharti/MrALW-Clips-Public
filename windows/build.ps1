param([switch]$Installer, [string]$CertificateThumbprint, [string]$TimestampUrl)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    py -3.12 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.12 for Windows first.' }
    & .\.venv\Scripts\python.exe -m pip install --require-hashes --only-binary=:all: -r requirements-win.lock
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
    & .\.venv\Scripts\python.exe -m unittest discover -s ..\tests -v
    if ($LASTEXITCODE -ne 0) { throw 'Tests failed.' }
    $env:QT_QPA_PLATFORM = 'windows'
    & .\.venv\Scripts\python.exe verify_ui.py --output build/previews
    if ($LASTEXITCODE -ne 0) { throw 'UI interaction checks failed.' }
    & .\.venv\Scripts\python.exe verify_motion.py --output build/previews/micro-interactions
    if ($LASTEXITCODE -ne 0) { throw 'Motion interaction checks failed.' }
    $env:QT_QPA_PLATFORM = 'offscreen'
    & .\.venv\Scripts\python.exe launcher.py --smoke-test
    if ($LASTEXITCODE -ne 0) { throw 'Desktop smoke check failed.' }
    & .\package_windows.ps1 -Python "$PSScriptRoot\.venv\Scripts\python.exe" -Installer:$Installer `
        -CertificateThumbprint $CertificateThumbprint -TimestampUrl $TimestampUrl
    Write-Host 'Built Windows artifacts in windows\dist'
} finally {
    Pop-Location
}
