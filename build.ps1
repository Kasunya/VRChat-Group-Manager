<#
  VRChat Group Manager – kompletter Build mit einem Befehl:

      powershell -ExecutionPolicy Bypass -File .\build.ps1

  1. Python-Umgebung (.venv) anlegen      5. Inno Setup bei Bedarf per winget installieren
  2. Abhängigkeiten installieren           6. Installer erzeugen
  3. Tests ausführen                       7. Pfad zur fertigen Setup-Datei ausgeben
  4. App bauen (PyInstaller, onedir) + Smoke-Test der gebauten App

  Optionen:  -SkipTests   Tests überspringen (nicht empfohlen)
             -Clean       .venv, build und dist vorher löschen
             -Beta        separate Beta-Version bauen (eigener Name, eigene Daten, eigener AppId)
                          -> dist-beta\VRChatGroupManager-Beta-<version>.zip zum Verschicken.
             -Publish    nach dem Build auf GitHub veröffentlichen: Code pushen, Release anlegen,
                         Installer hochladen (Beta = Vorabversion). Die Apps finden das Update dann selbst.
                         Braucht die GitHub CLI (gh) mit Anmeldung: gh auth login
                         Liegt die Android-APK derselben Version vor, wird sie mit angehängt (-NoApk: nicht).
                          Die normale Version (dist\, Installation, Daten) wird dabei nicht angefasst.
#>
[CmdletBinding()]
param([switch]$SkipTests, [switch]$Clean, [switch]$Beta, [switch]$Publish, [switch]$NoApk)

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
function Clear-Dir([string]$path) {
    if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Recurse -Force }
}
function Refresh-Path {
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
}

# ---------------------------------------------------------------- Version (zentrale Quelle: pyproject.toml)
$pyproject = Get-Content -LiteralPath (Join-Path $Root 'pyproject.toml') -Raw
$Version = [regex]::Match($pyproject, '(?m)^version\s*=\s*"([^"]+)"').Groups[1].Value
$Publisher = [regex]::Match($pyproject, '(?m)^publisher\s*=\s*"([^"]+)"').Groups[1].Value
if (-not $Version) { Fail 'Keine Version in pyproject.toml gefunden.' }

# Kanal: normale Version oder vollständig getrennte Beta
if ($Beta) {
    $Channel = 'beta'; $ExeName = 'VRChatGroupManagerBeta'; $ProductName = 'VRChat Group Manager Beta'
    $DistName = 'dist-beta'; $SetupName = "VRChatGroupManager-Beta-Setup-$Version.exe"
} else {
    $Channel = 'stable'; $ExeName = 'VRChatGroupManager'; $ProductName = 'VRChat Group Manager'
    $DistName = 'dist'; $SetupName = "VRChatGroupManager-Setup-$Version.exe"
}
$DistDir = Join-Path $Root $DistName
$BuildDir = Join-Path $Root "build\$Channel"
Write-Host "$ProductName $Version – Build startet" -ForegroundColor White

if ($Clean) {
    foreach ($d in '.venv', 'build', $DistName) { Clear-Dir (Join-Path $Root $d) }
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
    if ($LASTEXITCODE -ne 0) { Info 'Vorhandene .venv ist defekt – wird neu angelegt.'; Clear-Dir (Join-Path $Root '.venv') }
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

# Version und Kanal in App, EXE-Ressource und Installer übernehmen (werden bei jedem Build neu geschrieben)
Write-Utf8 (Join-Path $Root 'src\vrcgm\_version.py') "__version__ = `"$Version`"`n"
Write-Utf8 (Join-Path $Root 'src\vrcgm\_build.py') "CHANNEL = `"$Channel`"`n"
New-Item -ItemType Directory -Force $BuildDir | Out-Null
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
      StringStruct('FileDescription', '$ProductName'),
      StringStruct('FileVersion', '$Version'),
      StringStruct('InternalName', '$ExeName'),
      StringStruct('OriginalFilename', '$ExeName.exe'),
      StringStruct('ProductName', '$ProductName'),
      StringStruct('ProductVersion', '$Version')])]),
    VarFileInfo([VarStruct('Translation', [0x0407, 1200])])
  ]
)
"@
$VersionFile = Join-Path $BuildDir 'version_info.txt'
Write-Utf8 $VersionFile $versionInfo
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
Step 4 "App bauen (PyInstaller, onedir, Kanal: $Channel)"
Get-Process -Name $ExeName -ErrorAction SilentlyContinue |
    Where-Object { $_.Path -and $_.Path.StartsWith($DistDir + '\') } |
    ForEach-Object { Info "Beende laufende Test-Instanz aus $DistName\ …"; $_.CloseMainWindow() | Out-Null; Start-Sleep 2; if (-not $_.HasExited) { $_.Kill() } }
$env:VRCGM_EXE_NAME = $ExeName
$env:VRCGM_VERSION_FILE = $VersionFile
try {
    Invoke-Checked $VenvPy @('-m', 'PyInstaller', '--noconfirm', '--clean', '--log-level', 'WARN',
        '--distpath', $DistDir, '--workpath', (Join-Path $BuildDir 'pyinstaller'), 'vrcgm.spec') 'PyInstaller-Build'
} finally {
    Remove-Item Env:\VRCGM_EXE_NAME, Env:\VRCGM_VERSION_FILE -ErrorAction SilentlyContinue
    # Der Kanal steckt jetzt in der gebauten App; der Quellcode bleibt immer "stable"
    Write-Utf8 (Join-Path $Root 'src\vrcgm\_build.py') "CHANNEL = `"stable`"`n"
}
$AppDir = Join-Path $DistDir $ExeName
$AppExe = Join-Path $AppDir "$ExeName.exe"
if (-not (Test-Path $AppExe)) { Fail "Gebaute App nicht gefunden: $AppExe" }
$pyFiles = @(Get-ChildItem -LiteralPath $AppDir -Recurse -File | Where-Object { $_.Extension -in '.py', '.bat', '.cmd', '.ps1' })
if ($pyFiles.Count -gt 0) { Fail ("Im Build liegen Skriptdateien: " + (($pyFiles | Select-Object -First 5 | ForEach-Object Name) -join ', ')) }
Info "App: $AppExe"

Info 'Smoke-Test: gebaute App starten …'
$smokeDir = Join-Path ([IO.Path]::GetTempPath()) ('vrcgm-smoke-' + [Guid]::NewGuid().ToString('N'))
$proc = Start-Process -FilePath $AppExe -ArgumentList @('--smoke-test', '--data-dir', "`"$smokeDir`"") -PassThru
if (-not $proc.WaitForExit(90000)) { $proc.Kill(); Fail 'Smoke-Test: App hat sich nicht beendet.' }
$smokeLog = Join-Path $smokeDir 'local\logs\vrcgm.log'
if ($proc.ExitCode -ne 0 -or -not (Test-Path $smokeLog) -or -not (Select-String -LiteralPath $smokeLog -Pattern 'Smoke test passed' -Quiet)) {
    if (Test-Path $smokeLog) { Get-Content $smokeLog -Tail 30 }
    Fail "Smoke-Test der gebauten App fehlgeschlagen (Exit-Code $($proc.ExitCode))."
}
if (-not (Select-String -LiteralPath $smokeLog -Pattern "channel $Channel" -Quiet)) {
    Fail "Die gebaute App meldet nicht den erwarteten Kanal '$Channel'."
}
Clear-Dir $smokeDir
Info "Smoke-Test bestanden: die gebaute App startet (Kanal: $Channel)."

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

# ---------------------------------------------------------------- 6. Installer (+ Beta-ZIP)
Step 6 'Installer erzeugen'
$isccArgs = @('/Q', "/DAppVersion=$Version", "/DAppPublisher=$Publisher", "/DSourceDir=$AppDir", "/O$DistDir")
if ($Beta) { $isccArgs += '/DBeta' }
Invoke-Checked $Iscc ($isccArgs + @((Join-Path $Root 'installer\vrcgm.iss'))) 'Inno Setup'
$Setup = Join-Path $DistDir $SetupName
if (-not (Test-Path $Setup)) { Fail "Setup-Datei nicht gefunden: $Setup" }
$Result = $Setup

if ($Beta) {
    Info 'Beta-ZIP zum Verschicken erstellen …'
    $zipRoot = Join-Path $BuildDir 'zip'
    Clear-Dir $zipRoot
    New-Item -ItemType Directory -Force $zipRoot | Out-Null
    Copy-Item -LiteralPath $Setup -Destination $zipRoot
    $readme = (Get-Content -LiteralPath (Join-Path $Root 'installer\BETA-README.txt') -Raw -Encoding UTF8).Replace('{VERSION}', $Version)
    [IO.File]::WriteAllText((Join-Path $zipRoot 'README.txt'), $readme, (New-Object Text.UTF8Encoding($true)))
    $Zip = Join-Path $DistDir "VRChatGroupManager-Beta-$Version.zip"
    if (Test-Path -LiteralPath $Zip) { Remove-Item -LiteralPath $Zip -Force }
    Compress-Archive -Path (Join-Path $zipRoot '*') -DestinationPath $Zip
    $Result = $Zip
}

# ---------------------------------------------------------------- Alte Versionen wegräumen
# Ältere Installer/ZIPs nach "Old Versions" verschieben – oben liegt immer nur die aktuelle Version.
$OldDir = Join-Path $DistDir 'Old Versions'
$keep = @((Split-Path -Leaf $Setup))
if ($Beta) { $keep += (Split-Path -Leaf $Zip) }
$old = Get-ChildItem -LiteralPath $DistDir -File | Where-Object {
    ($_.Name -like '*-Setup-*.exe' -or $_.Name -like '*.zip') -and ($keep -notcontains $_.Name)
}
if ($old) {
    New-Item -ItemType Directory -Force $OldDir | Out-Null
    foreach ($f in $old) { Move-Item -LiteralPath $f.FullName -Destination (Join-Path $OldDir $f.Name) -Force }
    Info ("{0} alte Version(en) nach 'Old Versions' verschoben" -f @($old).Count)
}

# ---------------------------------------------------------------- GitHub-Release (optional)
if ($Publish) {
    Info 'Auf GitHub veröffentlichen …'
    $gh = Get-Command gh.exe -ErrorAction SilentlyContinue
    if (-not $gh) {
        foreach ($c in @((Join-Path $env:ProgramFiles 'GitHub CLI\gh.exe'), (Join-Path $env:LOCALAPPDATA 'Programs\GitHub CLI\gh.exe'))) {
            if (Test-Path -LiteralPath $c) { $gh = Get-Item -LiteralPath $c; break }
        }
    }
    if (-not $gh) { Fail 'GitHub CLI (gh) nicht gefunden. Installieren: winget install GitHub.cli – danach: gh auth login' }
    $ghExe = if ($gh.Source) { $gh.Source } else { $gh.FullName }
    # Nur Prüfungen: Fehlerausgabe von gh darf hier nicht abbrechen (PowerShell 5.1 + ErrorAction Stop)
    function Test-Gh([string[]]$ghArgs) {
        $prev = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
        try { & $ghExe @ghArgs *> $null; return ($LASTEXITCODE -eq 0) } catch { return $false }
        finally { $ErrorActionPreference = $prev }
    }
    if (-not (Test-Gh @('auth', 'status'))) { Fail 'Nicht bei GitHub angemeldet. Bitte einmal ausführen: gh auth login' }
    $git = Get-Command git.exe -ErrorAction SilentlyContinue
    if (-not $git) { $git = Get-Item -LiteralPath (Join-Path $env:ProgramFiles 'Git\cmd\git.exe') }
    $gitExe = if ($git.Source) { $git.Source } else { $git.FullName }
    $dirty = & $gitExe -C $Root status --porcelain --untracked-files=no
    if ($dirty) { Fail 'Es gibt nicht committete Änderungen – bitte erst committen, dann veröffentlichen.' }
    Invoke-Checked $gitExe @('-C', $Root, 'push', 'origin', 'HEAD') 'git push'

    # Release-Text: Abschnitt dieser Version aus dem CHANGELOG
    $log = Get-Content -LiteralPath (Join-Path $Root 'CHANGELOG.md') -Raw -Encoding UTF8
    $m = [regex]::Match($log, '(?ms)^## ' + [regex]::Escape($Version) + '\b[^\n]*\n(.*?)(?=^## |\z)')
    $notes = if ($m.Success) { $m.Groups[1].Value.Trim() } else { "Version $Version" }
    $notesFile = Join-Path $BuildDir 'release-notes.md'
    [IO.File]::WriteAllText($notesFile, $notes, (New-Object Text.UTF8Encoding($false)))

    $tag = if ($Beta) { "v$Version-beta" } else { "v$Version" }
    $title = if ($Beta) { "VRChat Group Manager Beta $Version" } else { "VRChat Group Manager $Version" }
    # Android-APK derselben Version mit anhängen (Android-Projekt liegt in Desktop\Projekte\Group Manager Android)
    $assets = @($Setup)
    if (-not $NoApk) {
        $apk = Join-Path (Split-Path $Root -Parent) "Projekte\Group Manager Android\dist\VRChatGroupManager-$Version.apk"
        if (Test-Path -LiteralPath $apk) { $assets += $apk; Info "Android-APK wird angehängt: $(Split-Path -Leaf $apk)" }
        else { Info "Keine Android-APK $Version gefunden – Release nur mit Windows-Installer." }
    }
    if (Test-Gh @('release', 'view', $tag)) {
        Invoke-Checked $ghExe (@('release', 'upload', $tag) + $assets + @('--clobber')) 'gh release upload'
    } else {
        $relArgs = @('release', 'create', $tag) + $assets + @('--title', $title, '--notes-file', $notesFile)
        if ($Beta) { $relArgs += '--prerelease' } else { $relArgs += '--latest' }
        Invoke-Checked $ghExe $relArgs 'gh release create'
    }
    Info "Veröffentlicht: $tag"
}

# ---------------------------------------------------------------- 7. Ergebnis
Step 7 'Fertig'
$size = '{0:N1} MB' -f ((Get-Item $Result).Length / 1MB)
$label = if ($Beta) { 'Beta-ZIP' } else { 'Installer' }
Write-Host ''
Write-Host "${label}: $Result  ($size)" -ForegroundColor Green
Write-Host ''
