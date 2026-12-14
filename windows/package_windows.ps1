# Shared by the local build and the hosted Windows job.
param(
    [string]$Python = 'python',
    [switch]$Installer,
    [string]$CertificateThumbprint,
    [string]$TimestampUrl
)
$ErrorActionPreference = 'Stop'
function Invoke-ClipPython {
    & $Python @args
    if ($LASTEXITCODE -ne 0) { throw "Build step failed: $($args[0])" }
}
function Confirm-ClipBinary([string]$Path, [string]$Version) {
    $binary = (Get-Item -LiteralPath $Path).FullName
    $info = [Diagnostics.FileVersionInfo]::GetVersionInfo($binary)
    # Inno Setup pads its fixed-size version strings with trailing spaces.
    $company = ([string]$info.CompanyName).TrimEnd(' ')
    $product = ([string]$info.ProductName).TrimEnd(' ')
    if ($company -cne 'MrALW Clip' -or $product -cne 'MrALW Clip' -or
        [version]"$($info.FileMajorPart).$($info.FileMinorPart).$($info.FileBuildPart).$($info.FilePrivatePart)" -ne [version]$Version) {
        throw "Unexpected version resource: $Path company=[$company] product=[$product] file=$($info.FileVersion)"
    }
    if ($CertificateThumbprint) {
        & $signTool sign /s My /sha1 $CertificateThumbprint /fd SHA256 /tr $TimestampUrl /td SHA256 $binary
        if ($LASTEXITCODE -ne 0) { throw "Signing failed: $Path" }
        & $signTool verify /pa /all /v $binary
        if ($LASTEXITCODE -ne 0) { throw "Signature verification failed: $Path" }
    }
    $signature = Get-AuthenticodeSignature -FilePath $binary
    if ($CertificateThumbprint -and ($signature.Status -ne 'Valid' -or
        $signature.SignerCertificate.Thumbprint -ne $CertificateThumbprint -or
        !$signature.TimeStamperCertificate)) { throw "Missing or unexpected signature: $Path" }
    if (!$CertificateThumbprint -and $signature.Status -ne 'NotSigned') {
        throw "Unexpected signature status: $Path"
    }
    Write-Output "METADATA $Path $product $Version Authenticode=$($signature.Status)"
}
Push-Location $PSScriptRoot
try {
    if ($CertificateThumbprint -or $TimestampUrl) {
        if ($CertificateThumbprint -notmatch '^[a-fA-F0-9]{40}$' -or $TimestampUrl -notmatch '^https://[^\s]+$') {
            throw 'Signing requires a certificate thumbprint and an HTTPS timestamp URL'
        }
        $signTool = (Get-Command signtool.exe -CommandType Application -ErrorAction Stop).Source
        $certificate = Get-Item "Cert:\CurrentUser\My\$CertificateThumbprint" -ErrorAction Stop
        if (!$certificate.HasPrivateKey -or $certificate.NotAfter -lt (Get-Date) -or
            $certificate.NotBefore -gt (Get-Date) -or
            '1.3.6.1.5.5.7.3.3' -notin $certificate.EnhancedKeyUsageList.ObjectId.Value) {
            throw 'A current code signing certificate with a private key is required'
        }
    }
    Invoke-ClipPython -m pip check
    Invoke-ClipPython distribution.py
    $version = Invoke-ClipPython -c "import distribution as d; print('.'.join(map(str,d.numeric_version(d.settings.VERSION))))"
    $env:QT_QPA_PLATFORM = 'offscreen'
    Invoke-ClipPython build_assets.py
    Invoke-ClipPython -m PyInstaller --noconfirm --clean --onedir --windowed --name MrALWClip --icon app.ico --version-file build/version.txt --add-data "assets;assets" launcher.py
    Confirm-ClipBinary 'dist\MrALWClip\MrALWClip.exe' $version
    Get-Content Start-Diagnostic.cmd | Set-Content -Encoding ascii dist\MrALWClip\Start-Diagnostic.cmd
    Invoke-ClipPython -m zipfile -c dist\MrALWClip-Windows.zip dist\MrALWClip
    Invoke-ClipPython distribution.py --compare dist\MrALWClip
    $outputs = @('MrALWClip-Windows.zip', 'dependencies.txt')
    if ($Installer) {
        & .\build_installer.ps1
        Confirm-ClipBinary 'dist\MrALWClip-Setup.exe' $version
        $outputs += 'MrALWClip-Setup.exe'
    }
    $outputs | ForEach-Object {
        (Get-FileHash "dist\$_" -Algorithm SHA256).Hash.ToLowerInvariant() + "  $_"
    } | Set-Content -Encoding ascii dist\SHA256SUMS.txt
} finally { Pop-Location }
