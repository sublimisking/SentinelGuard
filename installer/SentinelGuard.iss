
#define MyAppName "SentinelGuard"
#ifndef MyAppVersion
#define MyAppVersion "0.1.7"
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
Name: "german"; MessagesFile: "compiler:Languages\German.isl"
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"

[CustomMessages]
english.DesktopIcon=Create a desktop shortcut
english.AdditionalShortcuts=Additional shortcuts:
english.LaunchApp=Launch SentinelGuard
german.DesktopIcon=Desktopverknüpfung erstellen
german.AdditionalShortcuts=Zusätzliche Verknüpfungen:
german.LaunchApp=SentinelGuard starten
turkish.DesktopIcon=Masaüstü kısayolu oluştur
turkish.AdditionalShortcuts=Ek kısayollar:
turkish.LaunchApp=SentinelGuard'ı başlat

[Tasks]
Name: "desktopicon"; Description: "{cm:DesktopIcon}"; GroupDescription: "{cm:AdditionalShortcuts}"; Flags: unchecked

[Files]
Source: "..\dist\SentinelGuard\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\SentinelGuard"; Filename: "{app}\{#MyAppExeName}"
Name: "{userdesktop}\SentinelGuard"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchApp}"; Flags: nowait postinstall skipifsilent
; Otomatik guncelleme sessiz kurar; bitince uygulamayi tekrar ac.
Filename: "{app}\{#MyAppExeName}"; Flags: nowait; Check: WizardSilent
