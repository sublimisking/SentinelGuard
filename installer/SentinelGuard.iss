
#define MyAppName "Sentinel Guard"
#ifndef MyAppVersion
#define MyAppVersion "0.1.10"
#endif
#define MyAppExeName "SentinelGuard.exe"

[Setup]
AppId={{3183D1E2-9B8E-456F-A935-606D0FD0EEC1}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName=Sentinel Guard v{#MyAppVersion}
AppPublisher=Sentinel Guard

DefaultDirName={localappdata}\Programs\SentinelGuard
DefaultGroupName=Sentinel Guard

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
english.UsbShieldGroup=USB protection:
english.UsbShieldTask=Install USB Shield (blocks new USB devices while armed; asks for administrator approval)
german.UsbShieldGroup=USB-Schutz:
german.UsbShieldTask=USB Shield installieren (sperrt neue USB-Geräte bei aktivem Schutz; erfordert Administratorbestätigung)
turkish.UsbShieldGroup=USB koruması:
turkish.UsbShieldTask=USB Shield'i kur (koruma açıkken yeni USB aygıtlarını engeller; yönetici onayı ister)
english.LaunchApp=Launch Sentinel Guard
german.DesktopIcon=Desktopverknüpfung erstellen
german.AdditionalShortcuts=Zusätzliche Verknüpfungen:
german.LaunchApp=Sentinel Guard starten
turkish.DesktopIcon=Masaüstü kısayolu oluştur
turkish.AdditionalShortcuts=Ek kısayollar:
turkish.LaunchApp=Sentinel Guard'ı başlat

[Tasks]
Name: "desktopicon"; Description: "{cm:DesktopIcon}"; GroupDescription: "{cm:AdditionalShortcuts}"; Flags: unchecked
Name: "usbshield"; Description: "{cm:UsbShieldTask}"; GroupDescription: "{cm:UsbShieldGroup}"

[Files]
Source: "..\dist\SentinelGuard\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; USB Shield: secildiyse ya da zaten kuruluysa (otomatik guncelleme dahil) yuklenir.
Source: "..\build\usbshield\UsbShieldInstaller.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: ShieldWanted

[InstallDelete]
; Eski "SentinelGuard" kisayollari (ad bosluklu hale geldi); guncellemede kopya kalmasin.
Type: files; Name: "{userprograms}\SentinelGuard\SentinelGuard.lnk"
Type: dirifempty; Name: "{userprograms}\SentinelGuard"
Type: files; Name: "{userdesktop}\SentinelGuard.lnk"; Tasks: desktopicon

[Icons]
Name: "{group}\Sentinel Guard"; Filename: "{app}\{#MyAppExeName}"
Name: "{userdesktop}\Sentinel Guard"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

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
  // Sessiz (otomatik) guncelleme varsayilan secili gorevle UAC acmasin: yalniz zaten kuruluysa.
  Result := (WizardIsTaskSelected('usbshield') and not WizardSilent) or ShieldInstalled;
end;

// Kalkan kuruluysa kendi kaldiricisini sessiz calistir (UAC ister: ana kaldirici yukseltilmemis).
// Kalkan yoksa hicbir sey yapmaz; reddedilirse/basarisiz olursa ana kaldirma devam eder.
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Cmd: String;
  Code: Integer;
begin
  if CurUninstallStep <> usUninstall then Exit;
  if not RegQueryStringValue(HKLM64, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{7B0E5C4A-2D61-4F7E-9A38-5C1D8E2F6B94}_is1', 'UninstallString', Cmd) then Exit;
  Cmd := RemoveQuotes(Cmd);
  if FileExists(Cmd) then
    ShellExec('runas', Cmd, '/SILENT /SUPPRESSMSGBOXES', '', SW_HIDE, ewWaitUntilTerminated, Code);
end;
