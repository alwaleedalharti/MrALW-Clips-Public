# Only on a fresh GitHub-hosted Windows runner after verify_packaged.py.
$ErrorActionPreference = 'Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted') {
    throw 'Requires a disposable hosted runner'
}
Set-Location $PSScriptRoot
$app = "$env:LOCALAPPDATA\Programs\MrALW Clip"
$exe = "$app\MrALWClip.exe"
$data = "$env:LOCALAPPDATA\MrALWClip"
$desktop = [Environment]::GetFolderPath('DesktopDirectory') + '\MrALW Clip.lnk'
$menu = [Environment]::GetFolderPath('Programs') + '\MrALW Clip.lnk'
$run = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
function Read-ClipStartup {
    (Get-ItemProperty -LiteralPath $run -Name MrALWClip -ErrorAction SilentlyContinue).MrALWClip
}
function Get-ClipProfile {
    (Get-FileHash "$data\settings.json","$data\identity.dpapi").Hash -join ':'
}
function Invoke-ClipInstaller($path, $extra = '') {
    $arguments = "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /RESTARTEXITCODE=42 /LOG=`"$env:RUNNER_TEMP\clip-setup.log`" $extra"
    $process = Start-Process $path -ArgumentList $arguments -PassThru -Wait
    if ($process.ExitCode -ne 0) {
        Get-Content "$env:RUNNER_TEMP\clip-setup.log" -Tail 16
        throw "Installer returned $($process.ExitCode)"
    }
}
if ((Test-Path $app) -or (Read-ClipStartup) -or (Test-Path $desktop)) { throw 'Not a clean profile' }
$profileBefore = Get-ClipProfile
# Real installer with lower version metadata and an extra dependency.
# The binary is the current build, not a previously distributed installer.
$fixture = "$env:RUNNER_TEMP\fixture"
New-Item $fixture -ItemType Directory | Out-Null
Copy-Item installer.iss,build_installer.ps1,app.ico,settings.py $fixture
New-Item "$fixture\dist" -ItemType Directory | Out-Null
Copy-Item dist\MrALWClip "$fixture\dist" -Recurse
'retired' | Set-Content "$fixture\dist\MrALWClip\_internal\old.fixture"
'plain' | Set-Content "$fixture\dist\MrALWClip\_internal\changed.fixture"
& "$fixture\build_installer.ps1" -PriorFixture
Invoke-ClipInstaller "$fixture\dist\UpgradeFixture.exe" '/TASKS="desktopicon,startup"'
if (!(Test-Path $exe) -or !(Test-Path $desktop) -or !(Test-Path $menu)) { throw 'Install or shortcuts failed' }
if ((Read-ClipStartup) -ne ('"' + $exe + '" --startup')) { throw 'Missing startup' }
if (!(Test-Path "$app\_internal\old.fixture")) { throw 'Test file missing' }
'modified' | Set-Content "$app\_internal\changed.fixture"
'personal' | Set-Content "$app\personal.fixture"
Write-Output 'SETUP first install, shortcuts and optional startup OK'
Invoke-ClipInstaller 'dist\MrALWClip-Setup.exe'
python distribution.py --compare $app
if ($LASTEXITCODE -ne 0) { throw 'Installed files differ from portable archive' }
if ((Get-ClipProfile) -ne $profileBefore) { throw 'Profile changed during upgrade' }
if ((Read-ClipStartup) -ne ('"' + $exe + '" --startup')) { throw 'Lost startup on upgrade' }
if ((Test-Path "$app\_internal\old.fixture") -or !(Test-Path "$app\_internal\changed.fixture")) { throw 'Retirement failed' }
if (!(Test-Path $desktop) -or !(Test-Path $menu)) { throw 'Upgrade lost shortcuts' }
$entries = @(Get-ChildItem HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall | Where-Object PSChildName -eq 'MrALWClip.Windows_is1')
$version = (Select-String -Path settings.py -Pattern '^VERSION = "([0-9.]+)"$').Matches[0].Groups[1].Value
if ($entries.Count -ne 1 -or $entries[0].GetValue('Publisher') -ne 'MrALW Clip' -or $entries[0].GetValue('DisplayVersion') -ne $version) { throw 'Upgrade registration failed' }
$env:QT_QPA_PLATFORM = 'offscreen'
$smoke = Start-Process $exe -ArgumentList '--smoke-test' -Wait -PassThru
if ($smoke.ExitCode -ne 0) { throw 'Installed binary failed' }
Write-Output 'SETUP upgrade, unchanged settings and DPAPI file, obsolete-file cleanup, installed EXE OK'
Invoke-ClipInstaller "$app\unins000.exe"
if ((Test-Path $exe) -or (Test-Path $desktop) -or (Test-Path $menu) -or (Read-ClipStartup)) { throw 'Incomplete uninstall' }
if (!(Test-Path "$app\personal.fixture") -or (Get-ClipProfile) -ne $profileBefore) { throw 'User data lost' }
Write-Output 'SETUP uninstall and retention OK'
Invoke-ClipInstaller 'dist\MrALWClip-Setup.exe'
if ((Read-ClipStartup) -or (Test-Path $desktop)) { throw 'Unexpected opt-in' }
Invoke-ClipInstaller "$app\unins000.exe"
Write-Output 'SETUP default opt-out OK'
# Mimic a user who already enabled startup in the portable build.
$portable = '"' + (Resolve-Path 'dist\MrALWClip\MrALWClip.exe').Path + '" --startup'
Set-ItemProperty -LiteralPath $run -Name MrALWClip -Value $portable
Invoke-ClipInstaller 'dist\MrALWClip-Setup.exe'
if ((Read-ClipStartup) -ne ('"' + $exe + '" --startup')) { throw 'Portable migration failed' }
# Uninstall should respect a later switch back to the portable version.
Set-ItemProperty -LiteralPath $run -Name MrALWClip -Value $portable
Invoke-ClipInstaller "$app\unins000.exe"
if ((Read-ClipStartup) -ne $portable) { throw 'Portable startup lost' }
Remove-ItemProperty -LiteralPath $run -Name MrALWClip
Write-Output 'SETUP portable startup migration and subsequent portable preference OK'
foreach ($file in @('dist\MrALWClip-Setup.exe', 'dist\MrALWClip\MrALWClip.exe')) {
    $signature = Get-AuthenticodeSignature -FilePath $file
    Write-Output "AUTHENTICODE $file $($signature.Status)"
}
