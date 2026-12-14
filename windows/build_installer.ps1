param([switch]$PriorFixture)
$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $compiler = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
    if (!(Test-Path $compiler)) { $compiler = (Get-Command ISCC.exe -ErrorAction Stop).Source }
    $version = (Select-String -Path settings.py -Pattern '^VERSION = "([0-9.]+)"$').Matches[0].Groups[1].Value
    $options = @('/Qp')
    if ($PriorFixture) {
        if ($env:GITHUB_ACTIONS -ne 'true') { throw 'Fixture is for disposable CI only' }
        $version = '0.3.5.2'
        $options += '/DPriorFixture'
    }
    $root = (Resolve-Path dist\MrALWClip).Path
    $inventory = Get-ChildItem "$root\_internal" -Recurse -File | Sort-Object FullName | ForEach-Object {
        $hash = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        "$hash  " + $_.FullName.Substring($root.Length + 1)
    }
    if (!$inventory) { throw 'Missing application files' }
    [IO.File]::WriteAllLines("$PSScriptRoot\dist\installed.sha256", [string[]]$inventory, [Text.UTF8Encoding]::new($true))
    & $compiler @options "/DAppVersion=$version" installer.iss
    if ($LASTEXITCODE -ne 0) { throw 'Inno Setup compilation failed' }
} finally { Pop-Location }
