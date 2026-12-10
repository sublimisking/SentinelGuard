
#define MyAppName "SentinelGuard"
#ifndef MyAppVersion
#define MyAppVersion "0.1.6"
#endif
#define MyAppExeName "SentinelGuard.exe"

[Setup]
AppId={{3183D1E2-9B8E-456F-A935-606D0FD0EEC1}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName=SentinelGuard v{#MyAppVersion}
AppPublisher=SentinelGuard

DefaultDirName={localappdata}\Programs\SentinelGuard
DefaultGroupName=SentinelGuard

PrivilegesRequired=lowest
WizardStyle=modern

OutputDir=..\release
OutputBaseFilename=SentinelGuard-v{#MyAppVersion}-Setup

Compression=lzma2
SolidCompression=yes

SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "..\dist\SentinelGuard\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\SentinelGuard"; Filename: "{app}\{#MyAppExeName}"
Name: "{userdesktop}\SentinelGuard"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch SentinelGuard"; Flags: nowait postinstall skipifsilent
; Otomatik guncelleme sessiz kurar; bitince uygulamayi tekrar ac.
Filename: "{app}\{#MyAppExeName}"; Flags: nowait; Check: WizardSilent
