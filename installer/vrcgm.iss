; Inno-Setup-Skript fuer den VRChat Group Manager.
; Wird von build.ps1 mit /DAppVersion=... /DSourceDir=... aufgerufen.
; Installation ohne Adminrechte nach %LOCALAPPDATA%\Programs\VRChat Group Manager.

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
DefaultDirName={localappdata}\Programs\{#AppName}
DisableDirPage=yes
UsePreviousAppDir=yes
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

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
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
