param([switch]$Installer)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    py -3.12 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Install Python 3.12 for Windows first.' }
    & .\.venv\Scripts\python.exe -m pip install -r requirements.txt 'pyinstaller>=6.16,<7'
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
    & .\.venv\Scripts\python.exe build_assets.py
    if ($LASTEXITCODE -ne 0) { throw 'Icon generation failed.' }
    & .\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onedir --windowed --name MrALWClip --icon app.ico --add-data "assets;assets" launcher.py
    if ($LASTEXITCODE -ne 0) { throw 'EXE build failed.' }
    & .\.venv\Scripts\python.exe -m pip freeze | Set-Content dist\dependencies.txt
    Get-Content Start-Diagnostic.cmd | Set-Content -Encoding ascii dist\MrALWClip\Start-Diagnostic.cmd
    & .\.venv\Scripts\python.exe -m zipfile -c dist\MrALWClip-Windows.zip dist\MrALWClip
    if ($LASTEXITCODE -ne 0) { throw 'Packaging failed.' }
    Write-Host 'Built: windows\dist\MrALWClip-Windows.zip'
    if ($Installer) { .\build_installer.ps1 }
} finally {
    Pop-Location
}
