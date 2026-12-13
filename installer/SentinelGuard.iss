
#define MyAppName "SentinelGuard"
#ifndef MyAppVersion
#define MyAppVersion "0.1.9"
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
Name: "usbshield"; Description: "USB Shield (optional, asks for administrator approval)"; GroupDescription: "{cm:AdditionalShortcuts}"; Flags: unchecked

[Files]
Source: "..\dist\SentinelGuard\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; USB Shield: secildiyse ya da zaten kuruluysa (otomatik guncelleme dahil) yuklenir.
Source: "..\build\usbshield\UsbShieldInstaller.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: ShieldWanted

[Icons]
Name: "{group}\SentinelGuard"; Filename: "{app}\{#MyAppExeName}"
Name: "{userdesktop}\SentinelGuard"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchApp}"; Flags: nowait postinstall skipifsilent
; Otomatik guncelleme sessiz kurar; bitince uygulamayi tekrar ac.
Filename: "{app}\{#MyAppExeName}"; Flags: nowait; Check: WizardSilent
; Yonetici onayi (UAC) ister; 64-bit Program Files'a yazdigi icin ayri, yukseltilmis surec.
Filename: "{tmp}\UsbShieldInstaller.exe"; Parameters: "/SILENT /SUPPRESSMSGBOXES"; Verb: runas; Flags: shellexec waituntilterminated; Check: ShieldWanted; StatusMsg: "Installing USB Shield..."

[Code]
function ShieldInstalled: Boolean;
begin
  Result := FileExists(GetEnv('ProgramW6432') + '\SentinelGuard\UsbShield\usbshield.ps1');
end;

function ShieldWanted: Boolean;
begin
  Result := WizardIsTaskSelected('usbshield') or ShieldInstalled;
end;
