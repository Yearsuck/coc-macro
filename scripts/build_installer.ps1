# Builds dist\CoCMacro-Setup.exe from dist\CoCMacro.exe. Run from the repo root after build_exe.ps1.
# Needs Inno Setup 6:  winget install JRSoftware.InnoSetup
$version = (Select-String -Path cocmacro\__init__.py -Pattern '__version__ = "([^"]+)"').Matches[0].Groups[1].Value
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
          "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { Write-Error "Inno Setup 6 not found (winget install JRSoftware.InnoSetup)"; exit 1 }
if (-not (Test-Path dist\CoCMacro.exe)) { Write-Error "dist\CoCMacro.exe missing: run scripts\build_exe.ps1 first"; exit 1 }
& $iscc "/DVersion=$version" installer\CoCMacro.iss
exit $LASTEXITCODE
