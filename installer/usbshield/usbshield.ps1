param([ValidateSet('Loop', 'Once', 'Off')][string]$Mode = 'Loop')

$script:PolicyRoot = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\DeviceInstall\Restrictions'
$script:OwnRoot = 'HKLM:\SOFTWARE\SentinelGuard\UsbShield'
$script:LeaseRoot = 'HKLM:\SOFTWARE\SentinelGuard\UsbShieldLease'
$script:MutexName = 'Global\SentinelGuardUsbShield'
$script:OffMutexTimeoutSeconds = 60
$script:OwnerAclChecked = $false

function Set-ShieldSecurity($Key) {
    $acl = [Security.AccessControl.RegistrySecurity]::new()
    $acl.SetSecurityDescriptorSddlForm('O:BAD:P(A;;KA;;;SY)(A;;KA;;;BA)(A;;KR;;;BU)',
        [Security.AccessControl.AccessControlSections]'Owner, Access')
    $Key.SetAccessControl($acl)
}

function Repair-ShieldSecurity {
    $key = $null
    try {
        $drive, $relative = $script:OwnRoot -split ':\\', 2
        $base = Get-Item -LiteralPath ("${drive}:\") -ErrorAction Stop
        $key = $base.OpenSubKey($relative, 'ReadWriteSubTree', [Security.AccessControl.RegistryRights]'ChangePermissions, TakeOwnership')
        if ($key) { Set-ShieldSecurity $key }
    } catch {
        try { Write-LastError "UsbShield ACL repair failed: $($_.Exception.Message)" } catch {}
    } finally { if ($key) { $key.Dispose() } }
}

function Test-LeaseFresh {
    try {
        $base = $key = $null
        if ($script:LeaseRoot -like 'TestRegistry:\*') {
            $key = Get-Item -LiteralPath $script:LeaseRoot -ErrorAction Stop
        } else {
            $base = [Microsoft.Win32.RegistryKey]::OpenBaseKey('LocalMachine', 'Registry64')
            $key = $base.OpenSubKey($script:LeaseRoot.Substring(6), $false)
        }
        if (!$key -or $key.GetValueKind('Heartbeat') -ne 'QWord') { return $false }
        $ticks = $key.GetValue('Heartbeat', $null, 'DoNotExpandEnvironmentNames')
        if ($ticks -isnot [long]) { return $false }
        $time = [datetime]::FromFileTimeUtc($ticks)
        return [math]::Abs(([datetime]::UtcNow - $time).TotalSeconds) -le 30
    } catch { return $false }
    finally {
        if ($key) { $key.Dispose() }
        if ($base) { $base.Dispose() }
    }
}

# OpenSubKey returns null for a missing key and throws on access errors.
function Read-Registry($Path, $Name) {
    $key = $null
    try {
        $drive, $relative = $Path -split ':\\', 2
        $baseKey = Get-Item -LiteralPath ("${drive}:\") -ErrorAction Stop
        $key = $baseKey.OpenSubKey($relative)
        if ($null -eq $key) { return @{Result='Absent'} }
        if (!$Name) {
            return @{Result='Present'; HasPolicy=($key.ValueCount -gt 0 -or $key.SubKeyCount -gt 0)}
        }
        if ($key.GetValueNames() -notcontains $Name) { return @{Result='Absent'} }
        $value = $key.GetValue($Name, $null, 'DoNotExpandEnvironmentNames')
        if ($null -eq $value) { throw "Value disappeared: $Name" }
        return @{Result='Present'; Value=$value; Kind=$key.GetValueKind($Name)}
    } catch { return @{Result='Unknown'; Error=$_.Exception.Message} }
    finally { if ($key) { $key.Dispose() } }
}

function Get-CheckedRegistry($Path, $Name) {
    $read = Read-Registry $Path $Name
    if ($read.Result -eq 'Unknown') { throw $read.Error }
    return $read
}

function Write-Registry($Path, $Name, $Value, $Kind) {
    $drive, $relative = $Path -split ':\\', 2
    $baseKey = Get-Item -LiteralPath ("${drive}:\") -ErrorAction Stop
    # Provider handles may be read-only. Resolve the test drive's real prefix
    # and create through the writable hive without replacing an existing key.
    $hive, $prefix = $baseKey.Name -split '\\', 2
    $writableHive = switch ($hive) {
        HKEY_LOCAL_MACHINE { [Microsoft.Win32.Registry]::LocalMachine }
        HKEY_CURRENT_USER { [Microsoft.Win32.Registry]::CurrentUser }
        default { throw "Unsupported registry hive $hive" }
    }
    $subkey = if ($prefix) { "$prefix\$relative" } else { $relative }
    if ($Path -eq $script:OwnRoot) {
        $key = $writableHive.OpenSubKey($subkey, $true)
        if (!$key) {
            $key = $writableHive.CreateSubKey($subkey)
            Repair-ShieldSecurity
        }
    } else {
        $key = $writableHive.CreateSubKey($subkey)
    }
    try { $key.SetValue($Name, $Value, $Kind) } finally { $key.Dispose() }
}

function Write-Verified($Path, $Name, $Value, $Kind) {
    Write-Registry $Path $Name $Value $Kind
    $read = Get-CheckedRegistry $Path $Name
    if ($read.Result -ne 'Present' -or $read.Kind -ne $Kind -or
        ![Collections.StructuralComparisons]::StructuralEqualityComparer.Equals($read.Value, $Value)) {
        throw "Verification failed for $Name"
    }
}

function Write-Status($State) {
    Write-Registry $script:OwnRoot StateTime ([datetime]::UtcNow.ToString('o')) String
    Write-Registry $script:OwnRoot State $State String
}

function Write-LastError($Message) {
    try { Write-Registry $script:OwnRoot LastError $Message String } catch { Write-Warning $_ }
}

function Test-Owned {
    $read = Get-CheckedRegistry $script:OwnRoot Owned
    return $read.Kind -eq 'DWord' -and $read.Value -eq 1
}

function Invoke-Pnputil { & "$env:SystemRoot\System32\pnputil.exe" @args | Out-Null; $LASTEXITCODE }

# Devices that appeared while blocked and failed install (problem 28) stay broken after the policy is lifted.
# Only USB/HID devices present now but absent at arm time are touched. Never throws; $false = retry later.
function Restore-BlockedDevices {
    try {
        $snap = Get-CheckedRegistry $script:OwnRoot Snapshot
        if ($snap.Value -isnot [string[]] -or !$snap.Value.Count) { return $true }
        if ((Get-CheckedRegistry $script:PolicyRoot DenyUnspecified).Result -ne 'Absent') { return $true }
        $ok = $true; $errors = @(); $removed = $false
        foreach ($device in (Get-PnpDevice -PresentOnly -ErrorAction Stop)) {
            if (($device.Problem -eq 'CM_PROB_FAILED_INSTALL' -or $device.ConfigManagerErrorCode -eq 28) -and
                $device.InstanceId -match '^(USB|HID)\\' -and $snap.Value -notcontains $device.InstanceId) {
                $removed = $true
                $code = Invoke-Pnputil /remove-device $device.InstanceId
                if ($code -eq 3010) { $errors += "Reboot required after removing $($device.InstanceId)" }
                elseif ($code -ne 0) { $ok = $false; $errors += "Removal failed for $($device.InstanceId) ($code)" }
            }
        }
        if ($removed) {
            $code = Invoke-Pnputil /scan-devices
            if ($code -eq 3010) { $errors += 'Reboot required after device scan' }
            elseif ($code -ne 0) { $ok = $false; $errors += "Device scan failed ($code)" }
        }
        if ($errors) { Write-LastError ($errors -join '; ') }
        return $ok
    } catch { Write-LastError $_.Exception.Message; return $false }
}

function Invoke-Unblock([switch]$Unlocked) {
    $owned = Test-Owned
    if ($owned) {
        $deny = Get-CheckedRegistry $script:PolicyRoot DenyUnspecified
        if ($deny.Result -eq 'Present' -and (Test-Owned)) {
            Remove-ItemProperty -LiteralPath $script:PolicyRoot -Name DenyUnspecified -ErrorAction Stop
        }
        if ((Get-CheckedRegistry $script:PolicyRoot DenyUnspecified).Result -ne 'Absent') {
            throw 'DenyUnspecified still present'
        }
    }
    $recovered = Restore-BlockedDevices
    # Unlocked Off leaves Owned for the locked iteration that may still be arming.
    if ($Unlocked) { return }
    # A failed recovery keeps the snapshot (without Owned) so the next unblock retries; the next arm replaces it.
    if ($recovered -and (Get-CheckedRegistry $script:OwnRoot Snapshot).Result -eq 'Present') {
        Remove-ItemProperty -LiteralPath $script:OwnRoot -Name Snapshot -ErrorAction Stop
    }
    if ($owned) {
        Remove-ItemProperty -LiteralPath $script:OwnRoot -Name Owned -ErrorAction Stop
    }
    if ((Get-CheckedRegistry $script:PolicyRoot).HasPolicy) { Write-Status foreign } else { Write-Status unblocked }
}

function Reconcile([switch]$ForceOff) {
    if (!$script:OwnerAclChecked) {
        $script:OwnerAclChecked = $true
        Repair-ShieldSecurity
    }
    $mutex = [Threading.Mutex]::new($false, $script:MutexName)
    $held = $false
    try {
        $seconds = if ($ForceOff) { $script:OffMutexTimeoutSeconds } else { 10 }
        try { $held = $mutex.WaitOne([timespan]::FromSeconds($seconds)) }
        catch [Threading.AbandonedMutexException] { $held = $true }
        if (!$held -and !$ForceOff) {
            Write-Warning 'USB Shield mutex busy, skipping iteration'
            return
        }
        # A human-requested emergency unblock must remain available when another process holds the mutex.
        if (!$held) {
            Write-Warning 'mutex unavailable, proceeding unlocked'
            try { Invoke-Unblock -Unlocked; return 0 }
            catch {
                Write-Warning $_
                if ((Read-Registry $script:PolicyRoot DenyUnspecified).Result -eq 'Absent') { return 0 }
                try { if (!(Test-Owned)) { return 0 } } catch { Write-Warning $_ }
                return 1
            }
        }
        if ($ForceOff -or !(Test-LeaseFresh)) { Invoke-Unblock; return }
        if (!(Test-Owned)) {
            if ((Get-CheckedRegistry $script:PolicyRoot).HasPolicy) { Write-Status foreign; return }
            [string[]]$ids = @(Get-PnpDevice -PresentOnly -ErrorAction Stop | ForEach-Object InstanceId)
            if (!$ids.Count) { throw 'No device IDs in snapshot' }
            Write-Verified $script:OwnRoot Snapshot $ids MultiString
            if ((Get-CheckedRegistry $script:PolicyRoot).HasPolicy) { Write-Status foreign; return }
            Write-Verified $script:OwnRoot Owned 1 DWord
        }
        $deny = Get-CheckedRegistry $script:PolicyRoot DenyUnspecified
        if (!(Test-Owned)) { Invoke-Unblock; return }
        if (!(Test-LeaseFresh)) { Invoke-Unblock; return }
        if ($deny.Kind -ne 'DWord' -or $deny.Value -ne 1) {
            Write-Verified $script:PolicyRoot DenyUnspecified 1 DWord
            $owner = Read-Registry $script:OwnRoot Owned
            if ($owner.Result -in 'Absent', 'Unknown') {
                Remove-ItemProperty -LiteralPath $script:PolicyRoot -Name DenyUnspecified -ErrorAction SilentlyContinue
                if ((Get-CheckedRegistry $script:PolicyRoot DenyUnspecified).Result -ne 'Absent') {
                    throw "DenyUnspecified still present after Owned read returned $($owner.Result)"
                }
                Write-LastError "Rolled back DenyUnspecified after Owned read returned $($owner.Result)"
                Restore-BlockedDevices | Out-Null
                return
            }
        }
        Write-Status blocked
    } finally {
        try { if ($held) { $mutex.ReleaseMutex() } } finally { $mutex.Dispose() }
    }
}

function Invoke-Iteration { try { Reconcile } catch { Write-LastError $_.Exception.Message } }
function Invoke-Off {
    try {
        $result = Reconcile -ForceOff
        if ($null -ne $result) { return $result }
    } catch { Write-LastError $_.Exception.Message }
    try {
        if ((Read-Registry $script:PolicyRoot DenyUnspecified).Result -eq 'Absent' -or !(Test-Owned)) { return 0 }
    } catch { Write-LastError $_.Exception.Message }
    return 1
}
if ($MyInvocation.InvocationName -ne '.') {
    if ($Mode -eq 'Off') { exit (Invoke-Off) }
    elseif ($Mode -eq 'Once') { Invoke-Iteration }
    else { while ($true) { Invoke-Iteration; Start-Sleep -Seconds 2 } }
}
