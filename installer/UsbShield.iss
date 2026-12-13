#define MyAppName "SentinelGuard USB Shield"
#ifndef MyAppVersion
#define MyAppVersion "0.1.7"
#endif

[Setup]
AppId={{7B0E5C4A-2D61-4F7E-9A38-5C1D8E2F6B94}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName=SentinelGuard USB Shield v{#MyAppVersion}
AppPublisher=SentinelGuard
DefaultDirName={commonpf}\SentinelGuard\UsbShield
UsePreviousAppDir=no
DefaultGroupName=SentinelGuard
DisableDirPage=yes
PrivilegesRequired=admin
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
OutputDir=..\release
OutputBaseFilename=SentinelGuard-UsbShield-v{#MyAppVersion}-Setup
Compression=lzma2
SolidCompression=yes

[Files]
Source: "usbshield\usbshield.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "usbshield\emergency.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "usbshield\setup-lease.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "usbshield\UsbShield-Loop.xml"; DestDir: "{app}"; Flags: ignoreversion
Source: "usbshield\UsbShield-Once.xml"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\USB Shield - Emergency unblock"; Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -Command ""Start-Process '{sys}\WindowsPowerShell\v1.0\powershell.exe' -Verb RunAs -ArgumentList '-NoExit -NoProfile -ExecutionPolicy Bypass -File \""{app}\emergency.ps1\"" -Action Disable'"""
Name: "{group}\USB Shield - Re-enable"; Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -Command ""Start-Process '{sys}\WindowsPowerShell\v1.0\powershell.exe' -Verb RunAs -ArgumentList '-NoExit -NoProfile -ExecutionPolicy Bypass -File \""{app}\emergency.ps1\"" -Action Enable'"""

[Code]
const
  LoopTask = 'SentinelGuard\UsbShield Loop';
  OnceTask = 'SentinelGuard\UsbShield Once';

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

procedure InstallTask(const Name, Template: String);
var
  A: AnsiString;
  S, T, Tmp: String;
begin
  if not LoadStringFromFile(ExpandConstant('{app}\' + Template), A) then RaiseException('Cannot read ' + Template);
  S := ExpandConstant('{app}\usbshield.ps1');
  StringChangeEx(S, '&', '&amp;', True);
  StringChangeEx(S, '<', '&lt;', True);
  StringChangeEx(S, '>', '&gt;', True);
  T := String(A);
  StringChangeEx(T, '@@SHIELD@@', S, True);
  Tmp := ExpandConstant('{app}\' + Template);
  if not SaveStringsToUTF8File(Tmp, [T], False) then RaiseException('Cannot write ' + Tmp);
  Check(Run(ExpandConstant('{sys}\schtasks.exe'), '/Create /TN "' + Name + '" /XML "' + Tmp + '" /F'), 'schtasks /Create');
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  // Otherwise SYSTEM would run scripts from a user-writable folder (/DIR= override).
  if (CurStep = ssInstall) and (CompareText(ExpandConstant('{app}'), ExpandConstant('{commonpf}\SentinelGuard\UsbShield')) <> 0) then
    RaiseException('USB Shield must be installed to ' + ExpandConstant('{commonpf}\SentinelGuard\UsbShield'));
  if CurStep <> ssPostInstall then Exit;
  Check(RunPs('setup-lease.ps1', '-Action Create'), 'setup-lease Create');
  InstallTask(LoopTask, 'UsbShield-Loop.xml');
  InstallTask(OnceTask, 'UsbShield-Once.xml');
  Run(ExpandConstant('{sys}\schtasks.exe'), '/Run /TN "' + LoopTask + '"');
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
