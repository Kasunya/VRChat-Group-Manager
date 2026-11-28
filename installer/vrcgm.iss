; Inno-Setup-Skript fuer den VRChat Group Manager.
; Wird von build.ps1 mit /DAppVersion=... /DSourceDir=... aufgerufen.
; Installation ohne Adminrechte, standardmaessig nach %LOCALAPPDATA%\Programs\VRChat Group Manager.
; Neuinstallation: Zielordner frei waehlbar. Ist schon eine Version installiert, wird sie an ihrem Ort aktualisiert.

; Zwei voneinander unabhaengige Kanaele: normal und Beta (/DBeta). Die Beta hat eigenen AppId,
; eigenen Ordner, eigene EXE, eigene Daten und eigenen Mutex – sie beruehrt die normale Version nie.
#ifdef Beta
  #define AppName "VRChat Group Manager Beta"
  #define AppBaseName "VRChatGroupManagerBeta"
  #define AppIdGuid "{9C41E7A2-5B3D-4F18-8E6A-1D2C3B4A5F70}"
  #define SetupBaseName "VRChatGroupManager-Beta-Setup-"
#else
  #define AppName "VRChat Group Manager"
  #define AppBaseName "VRChatGroupManager"
  #define AppIdGuid "{6F2D8B1E-7C4A-4E5B-9A3D-2B1C0E9F7A61}"
  #define SetupBaseName "VRChatGroupManager-Setup-"
#endif
#define AppExe AppBaseName + ".exe"
#define AppMutexName AppBaseName + "_Mutex"
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef AppPublisher
  #define AppPublisher "Kasuna"
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\VRChatGroupManager"
#endif

[Setup]
; Fester AppId: niemals aendern, sonst funktionieren Update-Installationen nicht.
AppId={{#AppIdGuid}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
VersionInfoVersion={#AppVersion}
VersionInfoProductName={#AppName}
VersionInfoCompany={#AppPublisher}
; Vorhandene Installation (Registry oder Standardordner) -> dort aktualisieren, sonst Ordner waehlen lassen
DefaultDirName={code:DefaultInstallDir}
DisableDirPage=no
UsePreviousAppDir=no
AppendDefaultDirName=yes
DirExistsWarning=no
DisableWelcomePage=no
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=Output
OutputBaseFilename={#SetupBaseName}{#AppVersion}
SetupIconFile=..\src\vrcgm\assets\app.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ShowLanguageDialog=no
; Laufende App vor dem Ersetzen der Dateien sauber schliessen (Windows Restart Manager)
CloseApplications=force
CloseApplicationsFilter=*.exe,*.dll,*.pyd
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; Bei Updates alte Bibliotheken entfernen (Benutzerdaten liegen woanders und bleiben erhalten)
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
; Automatisches Update aus der App: still installieren und danach neu starten
Filename: "{app}\{#AppExe}"; Flags: nowait; Check: LaunchAfterUpdate

[UninstallDelete]
; Nur eigene Reste entfernen – nie den ganzen (frei gewaehlten) Ordner
Type: filesandordirs; Name: "{app}\_internal"
Type: dirifempty; Name: "{app}"

[Code]
const
  UninstKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{#AppIdGuid}_is1';

var
  ExistingDir, ExistingVersion: String;

{ Vorhandene Installation suchen: Uninstall-Eintrag (HKCU, dann HKLM), sonst Standardordner mit EXE }
procedure FindExisting();
var
  Dir: String;
begin
  ExistingDir := '';
  ExistingVersion := '';
  if RegQueryStringValue(HKCU, UninstKey, 'Inno Setup: App Path', Dir) or
     RegQueryStringValue(HKLM, UninstKey, 'Inno Setup: App Path', Dir) or
     RegQueryStringValue(HKCU, UninstKey, 'InstallLocation', Dir) or
     RegQueryStringValue(HKLM, UninstKey, 'InstallLocation', Dir) then
  begin
    Dir := RemoveBackslashUnlessRoot(Dir);
    if FileExists(AddBackslash(Dir) + '{#AppExe}') then
      ExistingDir := Dir;
  end;
  if ExistingDir = '' then
  begin
    Dir := ExpandConstant('{localappdata}\Programs\{#AppName}');
    if FileExists(AddBackslash(Dir) + '{#AppExe}') then
      ExistingDir := Dir;
  end;
  if ExistingDir <> '' then
    if not (RegQueryStringValue(HKCU, UninstKey, 'DisplayVersion', ExistingVersion) or
            RegQueryStringValue(HKLM, UninstKey, 'DisplayVersion', ExistingVersion)) then
      ExistingVersion := 'unknown version';
end;

function InitializeSetup(): Boolean;
begin
  FindExisting();
  Result := True;
end;

function DefaultInstallDir(Param: String): String;
begin
  if ExistingDir <> '' then
    Result := ExistingDir
  else
    Result := ExpandConstant('{localappdata}\Programs\{#AppName}');
end;

{ Update: keine Ordnerwahl, es wird an Ort und Stelle aktualisiert }
function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := (PageID = wpSelectDir) and (ExistingDir <> '');
end;

procedure InitializeWizard();
begin
  if ExistingDir <> '' then
    WizardForm.WelcomeLabel2.Caption :=
      'An installed version (' + ExistingVersion + ') was found in:' + #13#10 + ExistingDir + #13#10 + #13#10 +
      'It will be updated to version {#AppVersion}. Your data and settings are kept.' + #13#10 + #13#10 +
      'Close the program before continuing (Setup will also close it for you).'
  else
    WizardForm.WelcomeLabel2.Caption :=
      'This will install {#AppName} {#AppVersion} on your computer.' + #13#10 + #13#10 +
      'On the next page you can choose where to install it. No administrator rights are required.';
end;

function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo, MemoTypeInfo, MemoComponentsInfo,
  MemoGroupInfo, MemoTasksInfo: String): String;
begin
  if ExistingDir <> '' then
    Result := 'Update: ' + ExistingVersion + ' -> {#AppVersion}' + NewLine + NewLine
  else
    Result := 'New installation: {#AppVersion}' + NewLine + NewLine;
  Result := Result + MemoDirInfo;
  if MemoTasksInfo <> '' then
    Result := Result + NewLine + NewLine + MemoTasksInfo;
end;

{ Ordner enthaelt fremde Dateien? }
function HasOtherFiles(Dir: String): Boolean;
var
  FindRec: TFindRec;
begin
  Result := False;
  if FindFirst(AddBackslash(Dir) + '*', FindRec) then
  try
    repeat
      if (FindRec.Name <> '.') and (FindRec.Name <> '..') then
        Result := True;
    until Result or not FindNext(FindRec);
  finally
    FindClose(FindRec);
  end;
end;

{ Zielordner pruefen: kein Laufwerksstamm, fremde Ordner nur nach Rueckfrage, Schreibrechte vorhanden }
function NextButtonClick(CurPageID: Integer): Boolean;
var
  Dir, Probe: String;
begin
  Result := True;
  if CurPageID <> wpSelectDir then
    exit;
  Dir := RemoveBackslashUnlessRoot(WizardDirValue());
  if Length(Dir) <= 3 then
  begin
    MsgBox('Please choose a folder, not the root of a drive (for example D:\Programs\{#AppName}).', mbError, MB_OK);
    Result := False;
    exit;
  end;
  if DirExists(Dir) and not FileExists(AddBackslash(Dir) + '{#AppExe}') and HasOtherFiles(Dir) then
    if MsgBox('This folder already contains other files:' + #13#10 + Dir + #13#10 + #13#10 +
              'An empty folder or a new subfolder is recommended. Install here anyway?',
              mbConfirmation, MB_YESNO or MB_DEFBUTTON2) <> IDYES then
    begin
      Result := False;
      exit;
    end;
  { Schreibrechte pruefen (ohne Adminrechte z. B. nicht in "C:\Program Files") }
  Probe := AddBackslash(Dir) + '~vrcgm-write-test.tmp';
  if not (ForceDirectories(Dir) and SaveStringToFile(Probe, 'x', False)) then
  begin
    MsgBox('Setup cannot write to this folder without administrator rights:' + #13#10 + Dir + #13#10 + #13#10 +
           'Please choose a folder in your user profile or on another drive.', mbError, MB_OK);
    Result := False;
    exit;
  end;
  DeleteFile(Probe);
end;

{ Aufruf aus dem App-Updater: /SILENT /LAUNCH=1 -> App nach der Installation wieder starten }
function LaunchAfterUpdate(): Boolean;
begin
  Result := WizardSilent() and (ExpandConstant('{param:LAUNCH|0}') = '1');
end;

function AppRunning(): Boolean;
begin
  Result := CheckForMutexes('{#AppMutexName}');
end;

{ App sauber beenden: zuerst normales Schliessen (WM_CLOSE ueber taskkill ohne /F),
  erst nach Wartezeit hart beenden. }
procedure CloseRunningApp();
var
  ResultCode, I: Integer;
begin
  if not AppRunning() then
    exit;
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/IM {#AppExe}', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  for I := 1 to 50 do
  begin
    if not AppRunning() then
      exit;
    Sleep(200);
  end;
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM {#AppExe}', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Sleep(500);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  CloseRunningApp();
  Result := '';
end;

function InitializeUninstall(): Boolean;
begin
  CloseRunningApp();
  Result := True;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir, LocalDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{userappdata}\{#AppBaseName}');
    LocalDir := ExpandConstant('{localappdata}\{#AppBaseName}');
    if UninstallSilent() then
      exit;  { stille Deinstallation: persoenliche Daten immer behalten }
    if not (DirExists(DataDir) or DirExists(LocalDir)) then
      exit;
    if MsgBox('Do you also want to delete your personal data?' + #13#10 + #13#10 +
              '• saved logins' + #13#10 +
              '• moderation history and local ban reasons' + #13#10 +
              '• settings and custom themes' + #13#10 +
              '• cache, logs, crash reports and automatic backups' + #13#10 + #13#10 +
              'Tip: choose "No" to keep the data for a later reinstallation.',
              mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
    begin
      DelTree(DataDir, True, True, True);
      DelTree(LocalDir, True, True, True);
    end;
  end;
end;
