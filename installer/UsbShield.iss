#define MyAppName "Sentinel Guard USB Shield"
#ifndef MyAppVersion
#define MyAppVersion "0.1.10"
#endif

[Setup]
AppId={{7B0E5C4A-2D61-4F7E-9A38-5C1D8E2F6B94}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName=Sentinel Guard USB Shield v{#MyAppVersion}
AppPublisher=Sentinel Guard
DefaultDirName={commonpf}\SentinelGuard\UsbShield
UsePreviousAppDir=no
DefaultGroupName=Sentinel Guard
DisableDirPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
OutputDir=..\build\usbshield
OutputBaseFilename=UsbShieldInstaller
Compression=lzma2
SolidCompression=yes

[Files]
Source: "usbshield\usbshield.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "usbshield\emergency.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "usbshield\setup-lease.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "usbshield\UsbShield-Loop.xml"; DestDir: "{app}"; Flags: ignoreversion
Source: "usbshield\UsbShield-Once.xml"; DestDir: "{app}"; Flags: ignoreversion

[InstallDelete]
; Eski grup adi "SentinelGuard": guncellemede eski kisayollar kalmasin.
Type: files; Name: "{commonprograms}\SentinelGuard\USB Shield - *.lnk"
Type: dirifempty; Name: "{commonprograms}\SentinelGuard"

[Icons]
Name: "{group}\USB Shield - Emergency unblock"; Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -Command ""Start-Process '{sys}\WindowsPowerShell\v1.0\powershell.exe' -Verb RunAs -ArgumentList '-NoExit -NoProfile -ExecutionPolicy Bypass -File \""{app}\emergency.ps1\"" -Action Disable'"""
Name: "{group}\USB Shield - Re-enable"; Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -Command ""Start-Process '{sys}\WindowsPowerShell\v1.0\powershell.exe' -Verb RunAs -ArgumentList '-NoExit -NoProfile -ExecutionPolicy Bypass -File \""{app}\emergency.ps1\"" -Action Enable'"""

[Code]
const
  LoopTask = 'SentinelGuard\UsbShield Loop';
  OnceTask = 'SentinelGuard\UsbShield Once';

var
  LoopStopped, LoopStarted: Boolean;

function Run(const FileName, Params: String): Integer;
begin
  if not Exec(FileName, Params, '', SW_HIDE, ewWaitUntilTerminated, Result) then Result := -1;
end;

procedure Check(Code: Integer; const What: String);
begin
  if Code <> 0 then RaiseException(What + ' failed (' + IntToStr(Code) + ')');
end;

function RunPs(const Script, Args: String): Integer;
begin
  Result := Run(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\' + Script) + '" ' + Args);
end;

// Runs schtasks via cmd.exe so stdout+stderr land in a log; failure message carries exit code and text.
function Schtasks(const Params: String; out Output: String): Integer;
var
  Log: String;
  Raw: AnsiString;
begin
  Log := ExpandConstant('{tmp}\schtasks.log');
  DeleteFile(Log);
  Result := Run(ExpandConstant('{cmd}'), '/D /C ""' + ExpandConstant('{sys}\schtasks.exe') + '" ' + Params + ' >"' + Log + '" 2>&1"');
  if LoadStringFromFile(Log, Raw) then Output := Trim(String(Raw)) else Output := '(no schtasks output)';
end;

procedure InstallTask(const Name, XmlFile: String);
var
  Code: Integer;
  Output: String;
begin
  Code := Schtasks('/Create /TN "' + Name + '" /XML "' + ExpandConstant('{app}\' + XmlFile) + '" /F', Output);
  if Code <> 0 then RaiseException('schtasks /Create "' + Name + '" failed (' + IntToStr(Code) + '): ' + Output);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Ignored, Output: String;
  Code: Integer;
begin
  // Otherwise SYSTEM would run scripts from a user-writable folder (/DIR= override).
  if (CurStep = ssInstall) and (CompareText(ExpandConstant('{app}'), ExpandConstant('{commonpf}\SentinelGuard\UsbShield')) <> 0) then
    RaiseException('USB Shield must be installed to ' + ExpandConstant('{commonpf}\SentinelGuard\UsbShield'));
  // Upgrade: stop the running SYSTEM loop so it releases usbshield.ps1 and the task can be replaced (absent task: ignored).
  if CurStep = ssInstall then
  begin
    LoopStopped := Schtasks('/End /TN "' + LoopTask + '"', Ignored) = 0;
    Log('schtasks /End Loop: stopped=' + IntToStr(Ord(LoopStopped)) + ' ' + Ignored);
    Log('schtasks /End Once: code=' + IntToStr(Schtasks('/End /TN "' + OnceTask + '"', Ignored)) + ' ' + Ignored);
  end;
  if CurStep <> ssPostInstall then Exit;
  Check(RunPs('setup-lease.ps1', '-Action Create'), 'setup-lease Create');
  InstallTask(LoopTask, 'UsbShield-Loop.xml');
  InstallTask(OnceTask, 'UsbShield-Once.xml');
  Code := Schtasks('/Run /TN "' + LoopTask + '"', Output);
  LoopStarted := Code = 0;
  Log('schtasks /Run Loop: code=' + IntToStr(Code) + ' ' + Output);
end;

// Setup failed or was cancelled after we stopped the Loop task: restart it so the USB block loop is not left down.
procedure DeinitializeSetup;
var
  Output: String;
begin
  if LoopStopped and not LoopStarted then
    Log('restart Loop after aborted setup: code=' + IntToStr(Schtasks('/Run /TN "' + LoopTask + '"', Output)) + ' ' + Output);
end;

// Disable first and abort the whole uninstall on failure: tasks and recovery files stay.
function InitializeUninstall: Boolean;
begin
  Result := RunPs('emergency.ps1', '-Action Disable') = 0;
  if not Result then
    SuppressibleMsgBox('The USB block could not be lifted safely. Uninstall was cancelled; use the "USB Shield - Emergency unblock" shortcut and try again.', mbError, MB_OK, IDOK);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  LoopCode, OnceCode: Integer;
begin
  if CurUninstallStep <> usUninstall then Exit;
  LoopCode := Run(ExpandConstant('{sys}\schtasks.exe'), '/Delete /TN "' + LoopTask + '" /F');
  OnceCode := Run(ExpandConstant('{sys}\schtasks.exe'), '/Delete /TN "' + OnceTask + '" /F');
  if (LoopCode <> 0) or (OnceCode <> 0) then
  begin
    SuppressibleMsgBox('Task deletion failed. Registry keys were retained.', mbError, MB_OK, IDOK);
    Exit;
  end;
  if RunPs('setup-lease.ps1', '-Action Remove') <> 0 then
    SuppressibleMsgBox('USB Shield registry cleanup failed.', mbError, MB_OK, IDOK);
end;
