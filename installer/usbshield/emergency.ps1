#Requires -RunAsAdministrator
# Fixed actions only, fixed paths relative to this file, no other input.
param([ValidateSet('Disable', 'Enable')][string]$Action)

$script:Shield = Join-Path $PSScriptRoot 'usbshield.ps1'
$script:Loop = 'SentinelGuard\UsbShield Loop'
$script:Once = 'SentinelGuard\UsbShield Once'
$script:WaitSeconds = 30

function Invoke-Schtasks { & "$env:SystemRoot\System32\schtasks.exe" @args | Out-Null; $LASTEXITCODE }
function Get-TaskState($Name) {
    try {
        [string](Get-ScheduledTask -TaskPath '\SentinelGuard\' -TaskName $Name.Split('\')[1] -ErrorAction Stop).State
    } catch {
        # ObjectNotFound alone can also mean the cmdlet itself is unavailable.
        if ($_.CategoryInfo.Category -eq 'ObjectNotFound' -and
            $_.FullyQualifiedErrorId -like 'CmdletizationQuery_NotFound*,Get-ScheduledTask') {
            return 'Absent'
        }
        throw
    }
}
function Invoke-ShieldOff {
    & "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File $script:Shield -Mode Off | Out-Null
    $LASTEXITCODE
}
# Fresh read: Absent, Ours (deny set and we own it) or Foreign (deny set by someone else).
function Get-DenyState {
    $base = [Microsoft.Win32.RegistryKey]::OpenBaseKey('LocalMachine', 'Registry64')
    $policy = $owner = $null
    try {
        $policy = $base.OpenSubKey('SOFTWARE\Policies\Microsoft\Windows\DeviceInstall\Restrictions', $false)
        if (!$policy -or $policy.GetValueNames() -notcontains 'DenyUnspecified') { return 'Absent' }
        $owner = $base.OpenSubKey('SOFTWARE\SentinelGuard\UsbShield', $false)
        if (!$owner -or $owner.GetValueNames() -notcontains 'Owned') { return 'Foreign' }
        if ($owner.GetValueKind('Owned') -ne 'DWord') { throw 'Invalid ownership marker.' }
        $owned = $owner.GetValue('Owned')
        if ($owned -isnot [int]) { throw 'Cannot verify ownership.' }
        if ($owned -eq 1) { return 'Ours' }
        if ($owned -eq 0) { return 'Foreign' }
        throw 'Unknown ownership marker.'
    } finally {
        if ($owner) { $owner.Dispose() }
        if ($policy) { $policy.Dispose() }
        $base.Dispose()
    }
}

function Invoke-Emergency($Name) {
    $ErrorActionPreference = 'Stop'
    $failed = 0
    if ($Name -eq 'Disable') {
        try {
            foreach ($t in $script:Loop, $script:Once) {
                if ((Invoke-Schtasks /Change /TN $t /DISABLE) -ne 0 -and
                    (Get-TaskState $t) -ne 'Absent') { $failed++ }
            }
            if ($failed) { return 1 }
            # /End can report an idle task. Verify both states independently.
            foreach ($t in $script:Loop, $script:Once) { Invoke-Schtasks /End /TN $t | Out-Null }
            $timer = [Diagnostics.Stopwatch]::StartNew()
            for ($i = 0; $i -le $script:WaitSeconds; $i++) {
                $stopped = $true
                foreach ($t in $script:Loop, $script:Once) {
                    $state = Get-TaskState $t
                    if ($state -in 'Disabled','Ready','Absent') { continue }
                    if ($state -notin 'Running','Queued') { return 1 }
                    $stopped = $false
                }
                if ($timer.Elapsed.TotalSeconds -gt $script:WaitSeconds) { return 1 }
                if ($stopped) { break }
                if ($i -eq $script:WaitSeconds) { return 1 }
                Start-Sleep -Seconds 1
            }
            if ((Invoke-ShieldOff) -ne 0) { return 1 }
            switch (Get-DenyState) {
                'Absent' { Write-Host 'DenyUnspecified is absent.'; return 0 }
                'Foreign' { Write-Host 'Another policy controls DenyUnspecified. It remains in place.'; return 0 }
                default { return 1 }
            }
        } catch { Write-Warning $_; return 1 }
    } else {
        foreach ($t in $script:Loop, $script:Once) { if ((Invoke-Schtasks /Change /TN $t /ENABLE) -ne 0) { $failed++ } }
        if ((Invoke-Schtasks /Run /TN $script:Loop) -ne 0) { $failed++ }
    }
    return $failed
}

if ($MyInvocation.InvocationName -ne '.') {
    if (!$Action) { throw 'Specify -Action Disable or Enable.' }
    $failed = Invoke-Emergency $Action
    if ($failed) { Write-Host "$Action finished with $failed error(s)." -ForegroundColor Red } else { Write-Host "$Action OK." -ForegroundColor Green }
    exit ([int][bool]$failed)
}
