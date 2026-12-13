Describe 'USB Shield startup' {
    BeforeAll {
        . "$PSScriptRoot\..\..\installer\usbshield\usbshield.ps1"
        $script:OwnRoot = 'TestRegistry:\owner'
        $script:PolicyRoot = 'TestRegistry:\policy'
        $script:MutexName = "Local\UsbShield-$([guid]::NewGuid())"
    }
    It 'continues forced unblock after startup ACL access is denied' {
        Mock Get-Item { throw 'ACL denied' } -ParameterFilter { $LiteralPath -eq 'TestRegistry:\' }
        Mock Write-LastError {}
        Mock Invoke-Unblock {}
        Reconcile -ForceOff
        Reconcile -ForceOff
        Should -Invoke Write-LastError -Exactly -Times 1 -ParameterFilter { $Message -like '*ACL denied*' }
        Should -Invoke Invoke-Unblock -Exactly -Times 2
    }
}

Describe 'USB Shield reconciliation' {
    BeforeAll {
        $script:shieldFile = (Resolve-Path "$PSScriptRoot\..\..\installer\usbshield\usbshield.ps1").Path
        . $script:shieldFile
        $script:realWrite = (Get-Command Write-Registry).ScriptBlock
        function Read-Fields($path) { Get-ItemProperty -LiteralPath $path -ErrorAction Stop }
        function Assert-Unblocked {
            (Read-Fields $script:OwnRoot).State | Should -Be unblocked
            (Read-Fields $script:OwnRoot).Owned | Should -BeNullOrEmpty
            (Read-Fields $script:OwnRoot).Snapshot | Should -BeNullOrEmpty
            (Read-Fields $script:PolicyRoot).DenyUnspecified | Should -BeNullOrEmpty
        }
    }
    BeforeEach {
        $testId = [guid]::NewGuid().ToString()
        $script:PolicyRoot = "TestRegistry:\policy-$testId"
        $script:OwnRoot = "TestRegistry:\owner-$testId"
        $script:OwnerAclChecked = $false
        Mock Set-ShieldSecurity {}
        $script:MutexName = "Local\UsbShield-$testId"
        $script:Lease = "TestRegistry:\lease-$testId"
        $script:LeaseRoot = $script:Lease
        Write-Registry $script:Lease Heartbeat ([datetime]::UtcNow.ToFileTimeUtc()) QWord
        $script:devices = @([pscustomobject]@{InstanceId='USB\OLD'; ConfigManagerErrorCode=28})
        Mock Get-PnpDevice { $script:devices }
        Mock Invoke-Pnputil { 0 }
    }

    It 'repairs on creation and once on restart with an existing key' {
        Reconcile
        Should -Invoke Set-ShieldSecurity -Exactly -Times 1
        $script:OwnerAclChecked = $false
        Reconcile
        Reconcile
        Should -Invoke Set-ShieldSecurity -Exactly -Times 2
    }

    It 'logs an ACL failure and still unblocks' {
        Reconcile
        $script:OwnerAclChecked = $false
        Mock Set-ShieldSecurity { throw 'ACL denied' }
        Reconcile -ForceOff
        Assert-Unblocked
        (Read-Fields $script:OwnRoot).LastError | Should -Match 'ACL denied'
    }

    It 'writes and verifies the snapshot, ownership and deny in order' {
        $script:verified = [Collections.Generic.List[string]]::new()
        $line = (Select-String -LiteralPath $script:shieldFile -SimpleMatch 'Write-Registry $Path $Name $Value $Kind').LineNumber
        $bp = Set-PSBreakpoint -Script $script:shieldFile -Line $line -Action { $script:verified.Add($Name) }
        try { Reconcile } finally { Remove-PSBreakpoint $bp }
        ($script:verified -join ',') | Should -Be 'Snapshot,Owned,DenyUnspecified'
        (Read-Fields $script:OwnRoot).Snapshot | Should -Contain 'USB\OLD'
        (Read-Fields $script:OwnRoot).Owned | Should -Be 1
        (Read-Fields $script:PolicyRoot).DenyUnspecified | Should -Be 1
        (Read-Fields $script:OwnRoot).State | Should -Be blocked
    }

    It 'accepts a fresh QWord' {
        Test-LeaseFresh | Should -BeTrue
    }

    It 'unblocks for a <signal> lease' -ForEach @('old','future','missing','empty','string','negative','huge' | ForEach-Object { @{signal=$_} }) {
        Reconcile
        switch ($signal) {
            old { Write-Registry $script:Lease Heartbeat ([datetime]::UtcNow.AddMinutes(-1).ToFileTimeUtc()) QWord }
            future { Write-Registry $script:Lease Heartbeat ([datetime]::UtcNow.AddMinutes(2).ToFileTimeUtc()) QWord }
            missing { Remove-Item $script:Lease }
            empty { Remove-ItemProperty $script:Lease Heartbeat }
            string { Write-Registry $script:Lease Heartbeat ([datetime]::UtcNow.ToFileTimeUtc().ToString()) String }
            negative { Write-Registry $script:Lease Heartbeat ([long]-1) QWord }
            huge { Write-Registry $script:Lease Heartbeat ([long]::MaxValue) QWord }
        }
        Reconcile
        Assert-Unblocked
    }

    It 'preserves a foreign <kind>' -ForEach @(@{kind='value'},@{kind='subkey'}) {
        New-Item $script:PolicyRoot | Out-Null
        if ($kind -eq 'value') { New-ItemProperty $script:PolicyRoot Foreign -Value 7 -PropertyType DWord | Out-Null }
        else { New-Item "$script:PolicyRoot\Foreign" | Out-Null }
        Reconcile
        Reconcile -ForceOff
        (Read-Fields $script:OwnRoot).State | Should -Be foreign
        if ($kind -eq 'value') { (Read-Fields $script:PolicyRoot).Foreign | Should -Be 7 }
        else { Test-Path "$script:PolicyRoot\Foreign" | Should -BeTrue }
    }

    It 'retries after an unknown deny verification read' {
        Reconcile
        $script:realRead = (Get-Command Read-Registry).ScriptBlock
        $script:failRead = $true
        Mock Read-Registry {
            $r = & $script:realRead $Path $Name
            if ($script:failRead -and $Name -eq 'DenyUnspecified' -and $r.Result -eq 'Absent') {
                $script:failRead = $false
                return @{Result='Unknown'; Error='unknown'}
            }
            $r
        }
        { Reconcile -ForceOff } | Should -Throw '*unknown*'
        (Read-Fields $script:OwnRoot).Owned | Should -Be 1
        (Read-Fields $script:OwnRoot).Snapshot | Should -Contain 'USB\OLD'
        Reconcile -ForceOff
        Assert-Unblocked
    }

    It 'takes the arm-time snapshot of present devices only' {
        Reconcile
        Should -Invoke Get-PnpDevice -ParameterFilter { $PresentOnly } -Times 1 -Exactly
    }

    It 'leaves devices that were present at arm untouched, even with problem 28' {
        Reconcile
        Reconcile -ForceOff
        Assert-Unblocked
        Should -Invoke Invoke-Pnputil -Times 0 -Exactly
    }

    It 'removes a problem-28 USB/HID device new since arm with one scan, once' {
        Reconcile
        $script:devices += [pscustomobject]@{InstanceId='hid\new'; ConfigManagerErrorCode=28}
        $script:commands = @()
        Mock Invoke-Pnputil { $script:commands += ($args -join ' '); 0 }
        Reconcile -ForceOff
        Reconcile -ForceOff
        Assert-Unblocked
        ($script:commands -join ',') | Should -Be '/remove-device hid\new,/scan-devices'
        Should -Invoke Get-PnpDevice -ParameterFilter { $PresentOnly } -Times 2 -Exactly
    }

    It 'leaves new non-USB/HID devices and other problem codes untouched' {
        Reconcile
        $script:devices += [pscustomobject]@{InstanceId='PCI\X'; ConfigManagerErrorCode=28}
        $script:devices += [pscustomobject]@{InstanceId='USB\Y'; ConfigManagerErrorCode=10}
        Reconcile -ForceOff
        Assert-Unblocked
        Should -Invoke Invoke-Pnputil -Times 0 -Exactly
    }

    It 'does nothing while merely armed (no transition)' {
        Reconcile
        Reconcile
        Should -Invoke Invoke-Pnputil -Times 0 -Exactly
    }

    It 'treats pnputil 3010 as success and notes the reboot' {
        Reconcile
        $script:devices += [pscustomobject]@{InstanceId='USB\NEW'; ConfigManagerErrorCode=28}
        Mock Invoke-Pnputil { 3010 }
        Reconcile -ForceOff
        Assert-Unblocked
        (Read-Fields $script:OwnRoot).LastError | Should -Match 'Reboot required'
    }

    It 'keeps the snapshot after a failed removal, reports both errors and retries on the next Off' {
        Reconcile
        $script:devices += [pscustomobject]@{InstanceId='USB\NEW'; ConfigManagerErrorCode=28}
        Mock Invoke-Pnputil { 1 }
        Reconcile -ForceOff
        (Get-CheckedRegistry $script:PolicyRoot DenyUnspecified).Result | Should -Be Absent
        (Read-Fields $script:OwnRoot).Snapshot | Should -Contain 'USB\OLD'
        (Read-Fields $script:OwnRoot).LastError | Should -Match 'Removal failed for USB\\NEW.*Device scan failed'
        Mock Invoke-Pnputil { 0 }
        Reconcile -ForceOff
        Assert-Unblocked
        Should -Invoke Invoke-Pnputil -ParameterFilter { $args[0] -eq '/remove-device' } -Times 1 -Exactly
    }

    It 'keeps deny when ownership disappears' {
        Reconcile
        Remove-ItemProperty $script:OwnRoot Owned
        Reconcile -ForceOff
        (Read-Fields $script:PolicyRoot).DenyUnspecified | Should -Be 1
        (Read-Fields $script:OwnRoot).State | Should -Be foreign
    }

    It 'unblocks without removing devices for a scalar snapshot' {
        Reconcile
        New-ItemProperty $script:OwnRoot Snapshot -Value wrong -PropertyType String -Force | Out-Null
        Reconcile -ForceOff
        Assert-Unblocked
        Should -Invoke Invoke-Pnputil -Times 0 -Exactly
    }

    It 'handles a contended mutex with ForceOff=<off> and pending arm=<arm>' -ForEach @(
        @{off=$false; arm=$false}, @{off=$true; arm=$false}, @{off=$true; arm=$true}
    ) {
        $script:OffMutexTimeoutSeconds = 1
        if ($off) {
            Reconcile
            $script:devices += [pscustomobject]@{InstanceId='USB\NEW'; ConfigManagerErrorCode=28}
        }
        $holder = [powershell]::Create()
        $ready = [Threading.ManualResetEventSlim]::new()
        $done = [Threading.ManualResetEventSlim]::new()
        $null = $holder.AddScript({
            param($name,$ready,$done)
            $m = [Threading.Mutex]::new($true,$name)
            try { $ready.Set(); $done.Wait() } finally { $m.ReleaseMutex(); $m.Dispose() }
        }).AddArgument($script:MutexName).AddArgument($ready).AddArgument($done)
        $job = $holder.BeginInvoke()
        try {
            $ready.Wait(5000) | Should -BeTrue
            if ($off) {
                Invoke-Off | Should -Be 0
                (Get-CheckedRegistry $script:PolicyRoot DenyUnspecified).Result | Should -Be Absent
                (Read-Fields $script:OwnRoot).Owned | Should -Be 1
                (Read-Fields $script:OwnRoot).Snapshot | Should -Contain 'USB\OLD'
                Should -Invoke Get-PnpDevice -Times 2 -Exactly
                Should -Invoke Invoke-Pnputil -Times 2 -Exactly
                if ($arm) {
                    # Model the mutex holder finishing its pending deny write after Off returns.
                    Write-Verified $script:PolicyRoot DenyUnspecified 1 DWord
                    (Read-Fields $script:OwnRoot).Owned | Should -Be 1
                }
            } else {
                Reconcile
                Test-Path $script:PolicyRoot | Should -BeFalse
                Test-Path $script:OwnRoot | Should -BeFalse
            }
        } finally { $done.Set(); $holder.EndInvoke($job); $holder.Dispose(); $ready.Dispose(); $done.Dispose() }
        if ($off) {
            Remove-Item $script:Lease
            Invoke-Iteration
            Assert-Unblocked
            Should -Invoke Invoke-Pnputil -Times 4 -Exactly
        }
    }

    It 'recovers from a failed <field> write while arming' -ForEach @(@{field='Owned'},@{field='DenyUnspecified'}) {
        $script:failedField = $field
        Mock Write-Registry { & $script:realWrite $Path $Name $Value $Kind }
        Mock Write-Registry { throw 'write failed' } -ParameterFilter { $Name -eq $script:failedField }
        { Reconcile } | Should -Throw '*write failed*'
        (Read-Fields $script:OwnRoot).Snapshot | Should -Contain 'USB\OLD'
        (Get-CheckedRegistry $script:PolicyRoot DenyUnspecified).Result | Should -Be Absent
        if ($field -eq 'Owned') {
            (Get-CheckedRegistry $script:OwnRoot Owned).Result | Should -Be Absent
        } else {
            (Read-Fields $script:OwnRoot).Owned | Should -Be 1
            Remove-Item $script:Lease
            Reconcile
            (Get-CheckedRegistry $script:OwnRoot Owned).Result | Should -Be Absent
            (Get-CheckedRegistry $script:OwnRoot Snapshot).Result | Should -Be Absent
            (Get-CheckedRegistry $script:PolicyRoot DenyUnspecified).Result | Should -Be Absent
            (Read-Fields $script:OwnRoot).State | Should -Be unblocked
        }
    }

    It 'removes the deny it just wrote when ownership disappears during arming' {
        Mock Write-Registry {
            & $script:realWrite $Path $Name $Value $Kind
            if ($Name -eq 'DenyUnspecified') {
                Remove-ItemProperty -LiteralPath $script:OwnRoot -Name Owned -ErrorAction Stop
            }
        }
        $script:calls = 0
        Mock Get-PnpDevice { $script:calls++; if ($script:calls -eq 1) { $script:devices } else { $script:devices + [pscustomobject]@{InstanceId='USB\NEW'; ConfigManagerErrorCode=28} } }
        Reconcile
        (Get-CheckedRegistry $script:PolicyRoot DenyUnspecified).Result | Should -Be Absent
        (Read-Fields $script:OwnRoot).LastError | Should -Match 'Rolled back DenyUnspecified'
        Should -Invoke Invoke-Pnputil -ParameterFilter { $args[0] -eq '/remove-device' } -Times 1 -Exactly
    }

    It 'returns success when status writing fails after unblock' {
        Reconcile
        Mock Write-Status { throw 'status failed' }
        Invoke-Off | Should -Be 0
        (Read-Fields $script:OwnRoot).LastError | Should -Be 'status failed'
        (Get-CheckedRegistry $script:PolicyRoot DenyUnspecified).Result | Should -Be Absent
    }

    It 'continues after an iteration exception' {
        $script:first = $true
        Mock Get-PnpDevice {
            if ($script:first) { $script:first = $false; throw 'enumeration failed' }
            $script:devices
        }
        Invoke-Iteration
        (Read-Fields $script:OwnRoot).LastError | Should -Match 'enumeration failed'
        Invoke-Iteration
        (Read-Fields $script:OwnRoot).State | Should -Be blocked
    }
}
