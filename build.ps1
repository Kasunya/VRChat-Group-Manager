<#
  VRChat Group Manager – kompletter Build mit einem Befehl:

      powershell -ExecutionPolicy Bypass -File .\build.ps1

  1. Python-Umgebung (.venv) anlegen      5. Inno Setup bei Bedarf per winget installieren
  2. Abhängigkeiten installieren           6. Installer erzeugen
  3. Tests ausführen                       7. Pfad zur fertigen Setup-Datei ausgeben
  4. App bauen (PyInstaller, onedir) + Smoke-Test der gebauten App

  Optionen:  -SkipTests   Tests überspringen (nicht empfohlen)
             -Clean       .venv, build und dist vorher löschen
#>
[CmdletBinding()]
param([switch]$SkipTests, [switch]$Clean)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$Root = $PSScriptRoot
$Total = 7

function Step([int]$n, [string]$text) { Write-Host "`n[$n/$Total] $text" -ForegroundColor Cyan }
function Info([string]$text) { Write-Host "      $text" -ForegroundColor DarkGray }
function Fail([string]$text) {
    Write-Host "`nFEHLER: $text" -ForegroundColor Red
    Write-Host "Bitte einen Screenshot dieser Ausgabe schicken." -ForegroundColor Red
    exit 1
}
function Invoke-Checked([string]$exe, [string[]]$arguments, [string]$what) {
    & $exe @arguments
    if ($LASTEXITCODE -ne 0) { Fail "$what fehlgeschlagen (Exit-Code $LASTEXITCODE)." }
}
function Write-Utf8([string]$path, [string]$text) {
    [IO.File]::WriteAllText($path, $text, (New-Object Text.UTF8Encoding($false)))
}
function Refresh-Path {
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
}

# ---------------------------------------------------------------- Version (zentrale Quelle: pyproject.toml)
$pyproject = Get-Content -LiteralPath (Join-Path $Root 'pyproject.toml') -Raw
$Version = [regex]::Match($pyproject, '(?m)^version\s*=\s*"([^"]+)"').Groups[1].Value
$Publisher = [regex]::Match($pyproject, '(?m)^publisher\s*=\s*"([^"]+)"').Groups[1].Value
if (-not $Version) { Fail 'Keine Version in pyproject.toml gefunden.' }
Write-Host "VRChat Group Manager $Version – Build startet" -ForegroundColor White

if ($Clean) {
    foreach ($d in '.venv', 'build', 'dist') {
        if (Test-Path $d) { Remove-Item -Recurse -Force $d }
    }
}

# ---------------------------------------------------------------- 1. Python + venv
Step 1 'Python-Umgebung (.venv)'
function Find-Python {
    $candidates = @()
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($v in '-3.13', '-3.14', '-3.12') { $candidates += , @('py', $v) }
    }
    if (Get-Command python -ErrorAction SilentlyContinue) { $candidates += , @('python') }
    foreach ($c in $candidates) {
        $exe = $c[0]
        $pre = @($c | Select-Object -Skip 1)
        try {
            $out = & $exe @pre -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
            if ($LASTEXITCODE -eq 0 -and $out) {
                $parts = "$out".Trim().Split('.')
                if ([int]$parts[0] -eq 3 -and [int]$parts[1] -ge 12) { return , $c }
            }
        } catch { }
    }
    return $null
}

$VenvPy = Join-Path $Root '.venv\Scripts\python.exe'
if (Test-Path $VenvPy) {
    & $VenvPy -c "import sys" 2>$null
    if ($LASTEXITCODE -ne 0) { Info 'Vorhandene .venv ist defekt – wird neu angelegt.'; Remove-Item -Recurse -Force '.venv' }
}
if (-not (Test-Path $VenvPy)) {
    $py = Find-Python
    if (-not $py) {
        Info 'Kein Python >= 3.12 gefunden – installiere Python 3.13 per winget …'
        winget install --id Python.Python.3.13 -e --scope user --silent --accept-package-agreements --accept-source-agreements
        Refresh-Path
        $py = Find-Python
        if (-not $py) { Fail 'Python konnte nicht installiert werden.' }
    }
    $pyExe = $py[0]
    $pyPre = @($py | Select-Object -Skip 1)
    Info ("Verwende: " + ($py -join ' '))
    Invoke-Checked $pyExe ($pyPre + @('-m', 'venv', '.venv')) 'Anlegen der .venv'
}
Info ((& $VenvPy --version) -join ' ')

# ---------------------------------------------------------------- 2. Abhängigkeiten
Step 2 'Abhängigkeiten installieren'
Invoke-Checked $VenvPy @('-m', 'pip', 'install', '--disable-pip-version-check', '--quiet', '--upgrade', 'pip') 'pip-Update'
Invoke-Checked $VenvPy @('-m', 'pip', 'install', '--disable-pip-version-check', '--quiet', '-r', 'requirements.txt') 'Installation der Abhängigkeiten'

# Version in App, EXE-Ressource und Installer aus pyproject.toml übernehmen
Write-Utf8 (Join-Path $Root 'src\vrcgm\_version.py') "__version__ = `"$Version`"`n"
New-Item -ItemType Directory -Force (Join-Path $Root 'build') | Out-Null
$nums = ($Version -split '[^0-9]+' | Where-Object { $_ -ne '' } | Select-Object -First 4)
while ($nums.Count -lt 4) { $nums += '0' }
$tuple = ($nums -join ', ')
$versionInfo = @"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($tuple), prodvers=($tuple), mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040704B0', [
      StringStruct('CompanyName', '$Publisher'),
      StringStruct('FileDescription', 'VRChat Group Manager'),
      StringStruct('FileVersion', '$Version'),
      StringStruct('InternalName', 'VRChatGroupManager'),
      StringStruct('OriginalFilename', 'VRChatGroupManager.exe'),
      StringStruct('ProductName', 'VRChat Group Manager'),
      StringStruct('ProductVersion', '$Version')])]),
    VarFileInfo([VarStruct('Translation', [0x0407, 1200])])
  ]
)
"@
Write-Utf8 (Join-Path $Root 'build\version_info.txt') $versionInfo
if (-not (Test-Path (Join-Path $Root 'src\vrcgm\assets\app.ico'))) {
    Invoke-Checked $VenvPy @('tools\make_icon.py') 'Erzeugen des App-Icons'
}

# ---------------------------------------------------------------- 3. Tests
Step 3 'Tests ausführen'
if ($SkipTests) {
    Info 'Übersprungen (-SkipTests).'
} else {
    $env:QT_QPA_PLATFORM = 'offscreen'
    try {
        Invoke-Checked $VenvPy @('-m', 'pytest', '-q', '-p', 'no:cacheprovider') 'Tests'
    } finally {
        Remove-Item Env:\QT_QPA_PLATFORM -ErrorAction SilentlyContinue
    }
}

# ---------------------------------------------------------------- 4. App bauen
Step 4 'App bauen (PyInstaller, onedir)'
Get-Process -Name 'VRChatGroupManager' -ErrorAction SilentlyContinue |
    Where-Object { $_.Path -and $_.Path.StartsWith((Join-Path $Root 'dist')) } |
    ForEach-Object { Info 'Beende laufende Test-Instanz aus dist\ …'; $_.CloseMainWindow() | Out-Null; Start-Sleep 2; if (-not $_.HasExited) { $_.Kill() } }
Invoke-Checked $VenvPy @('-m', 'PyInstaller', '--noconfirm', '--clean', '--log-level', 'WARN',
    '--distpath', 'dist', '--workpath', 'build\pyinstaller', 'vrcgm.spec') 'PyInstaller-Build'
$AppDir = Join-Path $Root 'dist\VRChatGroupManager'
$AppExe = Join-Path $AppDir 'VRChatGroupManager.exe'
if (-not (Test-Path $AppExe)) { Fail "Gebaute App nicht gefunden: $AppExe" }
$pyFiles = @(Get-ChildItem -LiteralPath $AppDir -Recurse -File | Where-Object { $_.Extension -in '.py', '.bat', '.cmd', '.ps1' })
if ($pyFiles.Count -gt 0) { Fail ("Im Build liegen Skriptdateien: " + (($pyFiles | Select-Object -First 5 | ForEach-Object Name) -join ', ')) }
Info "App: $AppExe"

Info 'Smoke-Test: gebaute App starten …'
$smokeDir = Join-Path ([IO.Path]::GetTempPath()) ('vrcgm-smoke-' + [Guid]::NewGuid().ToString('N'))
$proc = Start-Process -FilePath $AppExe -ArgumentList @('--smoke-test', '--data-dir', "`"$smokeDir`"") -PassThru
if (-not $proc.WaitForExit(90000)) { $proc.Kill(); Fail 'Smoke-Test: App hat sich nicht beendet.' }
$smokeLog = Join-Path $smokeDir 'local\logs\vrcgm.log'
if ($proc.ExitCode -ne 0 -or -not (Test-Path $smokeLog) -or -not (Select-String -LiteralPath $smokeLog -Pattern 'Smoke-Test erfolgreich' -Quiet)) {
    if (Test-Path $smokeLog) { Get-Content $smokeLog -Tail 30 }
    Fail "Smoke-Test der gebauten App fehlgeschlagen (Exit-Code $($proc.ExitCode))."
}
Remove-Item -Recurse -Force $smokeDir -ErrorAction SilentlyContinue
Info 'Smoke-Test bestanden: die gebaute App startet.'

# ---------------------------------------------------------------- 5. Inno Setup
Step 5 'Inno Setup prüfen'
function Find-ISCC {
    $paths = @(
        (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'),
        (Join-Path $env:ProgramFiles 'Inno Setup 6\ISCC.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe')
    )
    foreach ($key in 'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 6_is1',
                     'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 6_is1',
                     'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 6_is1') {
        try {
            $loc = (Get-ItemProperty -LiteralPath $key -ErrorAction Stop).InstallLocation
            if ($loc) { $paths += (Join-Path $loc 'ISCC.exe') }
        } catch { }
    }
    $cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($cmd) { $paths += $cmd.Source }
    foreach ($p in $paths) { if ($p -and (Test-Path -LiteralPath $p)) { return $p } }
    return $null
}
$Iscc = Find-ISCC
if (-not $Iscc) {
    Info 'Inno Setup nicht gefunden – installiere per winget (JRSoftware.InnoSetup) …'
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { Fail 'winget ist nicht verfügbar. Bitte "App-Installer" aus dem Microsoft Store installieren.' }
    winget install --id JRSoftware.InnoSetup -e --silent --accept-package-agreements --accept-source-agreements
    Refresh-Path
    $Iscc = Find-ISCC
    if (-not $Iscc) { Fail 'Inno Setup konnte nicht installiert werden.' }
}
Info "ISCC: $Iscc"

# ---------------------------------------------------------------- 6. Installer
Step 6 'Installer erzeugen'
Invoke-Checked $Iscc @('/Q', "/DAppVersion=$Version", "/DAppPublisher=$Publisher", "/DSourceDir=$AppDir",
    "/O$(Join-Path $Root 'dist')", (Join-Path $Root 'installer\vrcgm.iss')) 'Inno Setup'
$Setup = Join-Path $Root "dist\VRChatGroupManager-Setup-$Version.exe"
if (-not (Test-Path $Setup)) { Fail "Setup-Datei nicht gefunden: $Setup" }

# ---------------------------------------------------------------- 7. Ergebnis
Step 7 'Fertig'
$size = '{0:N1} MB' -f ((Get-Item $Setup).Length / 1MB)
Write-Host ''
Write-Host "Installer: $Setup  ($size)" -ForegroundColor Green
Write-Host ''
